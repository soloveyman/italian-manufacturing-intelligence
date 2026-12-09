"""Единый справочник отраслей и мост «код источника -> общий ключ».

Общий ключ = код NACE Rev. 2 в стиле Eurostat (C10, C101, B-E, MIG_ING, TOTAL).
Класс ATECO 2007 совпадает с NACE Rev. 2. Movimprese с 2026-Q1 переходит на
ATECO 2025: буквы секций сдвигаются, двузначные дивизионы привязываем по цифрам.
Пишет data/processed/dim_industry_unified.parquet, bridge_industry_source.parquet,
reconciliation__dim_industry_unified.json. Непривязанный код = ошибка (exit 1).
"""

import json
import re
import sys
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
con = duckdb.connect(str(ROOT / "data/imi.duckdb"), read_only=True)

# NACE Rev. 2 / ATECO 2007: секция -> дивизионы
SECTIONS = {
    "A": (1, 3), "B": (5, 9), "C": (10, 33), "D": (35, 35), "E": (36, 39),
    "F": (41, 43), "G": (45, 47), "H": (49, 53), "I": (55, 56), "J": (58, 63),
    "K": (64, 66), "L": (68, 68), "M": (69, 75), "N": (77, 82), "O": (84, 84),
    "P": (85, 85), "Q": (86, 88), "R": (90, 93), "S": (94, 96), "T": (97, 98),
    "U": (99, 99),
}  # fmt: skip
DIV2SEC = {d: s for s, (a, b) in SECTIONS.items() for d in range(a, b + 1)}
ISTAT_ONLY_AGG = {  # группировки ISTAT без прямого аналога в справочнике Eurostat
    "0021": "B-E_X_MIG_NRG",
}
ISTAT_GROUPING = {
    "0010": "TOTAL", "0020": "B-E", "0040": "MIG_ING", "0050": "MIG_CAG",
    "0060": "MIG_DCOG", "0070": "MIG_NDCOG", "0080": "MIG_COG", "0090": "MIG_NRG",
}  # fmt: skip
SUBSECTION = {  # подсекции ISTAT внутри C -> дивизионы
    "CA": (10, 12), "CB": (13, 15), "CC": (16, 18), "CD": (19, 19), "CE": (20, 20),
    "CF": (21, 21), "CG": (22, 23), "CH": (24, 25), "CI": (26, 26), "CJ": (27, 27),
    "CK": (28, 28), "CL": (29, 30), "CM": (31, 33),
}  # fmt: skip


def divs(a, b):
    return ",".join(f"{d:02d}" for d in range(a, b + 1))


def div_key(d):
    return f"{DIV2SEC[int(d)]}{int(d):02d}"


nace = con.sql("select nace_code, label_en from core.dim_nace_r2").df()
nace_set = set(nace.nace_code)
istat_act = con.sql(
    "select activity_code, level, label_en from core.dim_activity_istat"
).df()
istat_lab = dict(zip(istat_act.activity_code, istat_act.label_en))
mov_dim = con.sql("select * from core.dim_division_infocamere_movimprese").df()

# --- справочник
rows = []
for k, lab in zip(nace.nace_code, nace.label_en):
    if k in SECTIONS:
        lv, sec, cov = "section", k, divs(*SECTIONS[k])
    elif re.fullmatch(r"[A-U]\d{2}", k):
        lv, sec, cov = "division", k[0], k[1:]
    elif re.fullmatch(r"[A-U]\d{3,4}", k):
        lv, sec, cov = "group_class", k[0], k[1:3]
    else:
        lv, sec, cov = "aggregate", None, None
    rows.append((k, lv, sec, cov, lab))
dim = pd.DataFrame(
    rows, columns=["industry_key", "level", "section", "covers_divisions", "label_en"]
)
have = set(dim.industry_key)
extra = []
for d, sec in DIV2SEC.items():  # дивизионы, которых нет у Eurostat (услуги и др.)
    k = div_key(d)
    if k not in have:
        extra.append((k, "division", sec, f"{d:02d}", istat_lab.get(f"{d:02d}")))
for sec, (a0, b0) in SECTIONS.items():  # секции, которых нет у Eurostat
    if sec not in have:
        extra.append((sec, "section", sec, divs(a0, b0), istat_lab.get(sec)))
for k in ("TOTAL", "B-E_X_MIG_NRG"):
    if k not in have:
        extra.append(
            (
                k,
                "aggregate",
                None,
                None,
                istat_lab.get("0021" if k != "TOTAL" else "0010"),
            )
        )
for sub, (a, b) in SUBSECTION.items():
    extra.append(
        (f"ISTAT:{sub}", "istat_subsection", "C", divs(a, b), istat_lab.get(sub))
    )
dim = pd.concat([dim, pd.DataFrame(extra, columns=dim.columns)], ignore_index=True)
dim["is_manufacturing"] = dim.section.eq("C")
keys = set(dim.industry_key)

# --- мост
bridge = []


def add(clf, code, key, mtype, covers=None, note=None):
    bridge.append((clf, code, key, mtype, covers, note))


def codes(sql):
    return [r[0] for r in con.sql(sql).fetchall()]


fact_union = """select classification, nace_code from core.fact_monthly union all
 select classification, nace_code from core.fact_quarterly union all
 select classification, nace_code from core.fact_annual union all
 select classification, nace_code from core.fact_movimprese"""
used = con.sql(f"select distinct classification, nace_code from ({fact_union})").df()


extra_keys = {}


def istat_map(code):
    if code in ISTAT_GROUPING:
        return ISTAT_GROUPING[code], "exact", None, "группировка ISTAT"
    if code in ISTAT_ONLY_AGG:
        return ISTAT_ONLY_AGG[code], "exact", None, "агрегат только у ISTAT"
    if code in SUBSECTION:
        return f"ISTAT:{code}", "range", divs(*SUBSECTION[code]), "подсекция ISTAT"
    if re.fullmatch(r"[A-U]", code):
        return code, "exact", None, None
    if re.fullmatch(r"\d{2}", code):
        return div_key(code), "exact", None, None
    if code == "ALL":
        return "TOTAL", "exact", None, "COE: все товары (CPA), не отрасль"
    if re.fullmatch(r"\d{3,4}", code):
        pre = div_key(code[:2])
        if code[2:].strip("0") == "":  # 120, 1200, 900: то же, что дивизион
            return pre, "exact", None, "группа/класс совпадает с дивизионом"
        cand = [pre[0] + code, pre[0] + code[:3]] if len(code) == 4 else [pre[0] + code]
        # класс XX.Y0 = группа: у Eurostat остаётся только 3-значный код
        cand = [c for c in cand if c in keys]
        if cand:
            return cand[0], "exact", None, None
        # группа/класс вне справочника Eurostat (в основном услуги): свой ключ
        own = pre[0] + code
        if len(code) == 4 and code.endswith("0"):
            own = pre[0] + code[:3]
        if own not in keys:
            extra_keys[own] = ("group_class", pre[0], code[:2])
        return own, "exact", None, "уровень детальнее справочника Eurostat"
    return None, "unmapped", None, None


def a64_cover(code):
    if code == "_T":
        return "TOTAL", None
    m = re.fullmatch(r"([A-U])T([A-U])", code)
    if m:
        a, b = SECTIONS[m[1]][0], SECTIONS[m[2]][1]
        return None, divs(a, b)
    m = re.fullmatch(r"([A-U])(\d{2})T(\d{2})", code)
    if m:
        return None, divs(int(m[2]), int(m[3]))
    parts = re.split(r"_", code)
    ds = []
    for p in parts:
        m = re.fullmatch(r"[A-U]?(\d{2})", p)
        if m:
            ds.append(int(m[1]))
        elif p in SECTIONS or (len(p) == 1 and p in SECTIONS):
            ds += list(range(SECTIONS[p][0], SECTIONS[p][1] + 1))
        else:
            return None, None
    return None, ",".join(f"{d:02d}" for d in sorted(set(ds)))


for clf, code in used.itertuples(index=False):
    if clf == "NACE_R2":
        add(
            clf,
            code,
            code if code in keys else None,
            "exact" if code in keys else "unmapped",
        )
    elif clf in ("ATECO_2007_ISTAT", "ATECO_2007_COE_SECTION"):
        key, mt, cov, note = istat_map(code)
        add(clf, code, key, mt, cov, note)
    elif clf == "NACE_R2_A64_ISTAT":
        exact, cov = a64_cover(code)
        if code in keys:
            add(clf, code, code, "exact")
        elif exact:
            add(clf, code, exact, "exact")
        elif code in ("A01_02", "A03"):
            add(
                clf,
                code,
                None if code == "A01_02" else "A03",
                "range" if code == "A01_02" else "exact",
                cov,
            )
        elif cov:
            add(
                clf,
                code,
                None,
                "range",
                cov,
                "блок A64: свой ключ не нужен, покрытие в covers_divisions",
            )
        else:
            add(clf, code, None, "unmapped")
    elif clf == "ATECO_2007":
        if code == "XImprese":
            add(clf, code, "TOTAL", "exact", None, "всего по провинции")
        else:
            add(
                clf,
                code,
                code if code in keys else None,
                "exact" if code in keys else "unmapped",
            )
    elif clf == "ATECO_2025":
        if code == "XImprese":
            add(clf, code, "TOTAL", "exact", None, "всего по провинции")
        else:
            d = int(code[1:])
            k = div_key(d)
            changed = k != code
            add(
                clf,
                code,
                k,
                "by_division_digits",
                f"{d:02d}",
                "ATECO 2025: буква секции сдвинута, привязка по цифрам"
                if changed
                else None,
            )
    else:
        add(clf, code, None, "unmapped")

if extra_keys:
    add_dim = pd.DataFrame(
        [
            (k, v[0], v[1], v[2], istat_lab.get(k[1:]), v[1] == "C")
            for k, v in extra_keys.items()
        ],
        columns=dim.columns,
    )
    dim = pd.concat([dim, add_dim], ignore_index=True)
    keys |= set(extra_keys)
br = pd.DataFrame(
    bridge,
    columns=[
        "classification",
        "source_code",
        "industry_key",
        "map_type",
        "covers_divisions",
        "note",
    ],
)
br.loc[br.industry_key.notna() & ~br.industry_key.isin(keys), "map_type"] = "unmapped"
unm = br[br.map_type == "unmapped"]
# блоки A64/подсекции: хотя бы покрытие должно быть
rep = {
    "dim_rows": len(dim),
    "dup_industry_key": int(dim.industry_key.duplicated().sum()),
    "bridge_rows": len(br),
    "bridge_dup": int(br.duplicated(["classification", "source_code"]).sum()),
    "by_map_type": br.map_type.value_counts().to_dict(),
    "unmapped": unm[["classification", "source_code"]].values.tolist(),
    "ateco2025_section_letter_changed": br[
        br.note.fillna("").str.contains("сдвинута")
    ].source_code.tolist(),
    "ateco2007_divisions_missing_in_2025": sorted(
        set(br[br.classification == "ATECO_2007"].source_code)
        - {
            div_key(int(c[1:]))
            for c in br[br.classification == "ATECO_2025"].source_code
            if c != "XImprese"
        }
        - {"XImprese"}
    ),
}
out = ROOT / "data/processed"
out.mkdir(parents=True, exist_ok=True)
dim.to_parquet(out / "dim_industry_unified.parquet", index=False)
br.to_parquet(out / "bridge_industry_source.parquet", index=False)
(out / "reconciliation__dim_industry_unified.json").write_text(
    json.dumps(rep, ensure_ascii=False, indent=1)
)
print(json.dumps(rep, ensure_ascii=False, indent=1))
sys.exit(1 if (rep["dup_industry_key"] or rep["bridge_dup"] or len(unm)) else 0)
