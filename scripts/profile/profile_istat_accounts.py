"""Профилирование качества: ISTAT территориальные счета и занятость (TNA1_1/2/5, OCCTSEC2010_1/2) из core.fact_annual.

Запуск: uv run python scripts/profile/profile_istat_accounts.py
Результат: печать + docs/profile/istat_accounts.json. Только чтение базы.
Особенность наборов: несколько редакций (2025M1, 2025M6, 2025M12) одного значения, поэтому
главная проверка — ревизии между редакциями; остальные проверки делаются на последней редакции
(`core.v_latest_edition`, решение D6).
Проверки: ключ и сетка, покрытие редакций и лет, ревизии, провинции = регион, регионы = макрорегион/Италия,
подотрасли C = C, D1 = D11 + D12, изменение год к году.
"""

import json
from pathlib import Path

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
con = duckdb.connect(str(ROOT / "data/imi.duckdb"), read_only=True)
DS = ["TNA1_1", "TNA1_2", "TNA1_5", "OCCTSEC2010_1", "OCCTSEC2010_2"]
KEY = [
    "dataset",
    "geo",
    "nace_code",
    "indicator",
    "unit",
    "valuation",
    "price_basis",
    "nonfin_assets",
    "employment_type",
    "emp_status",
    "y",
]
df = con.execute(
    "select dataset, geo, nace_code, indicator, unit, valuation, price_basis, nonfin_assets, employment_type, emp_status, "
    "year(period) y, edition, value from core.fact_annual where dataset in ("
    + ",".join(f"'{d}'" for d in DS)
    + ")"
).df()
df["ed"] = df.edition.str.slice(5).astype(int)  # 2025M12 -> 12: порядок редакций
for c in ("valuation", "price_basis", "nonfin_assets", "employment_type", "emp_status"):
    df[c] = df[c].fillna("")
# Уровни территорий: макрорегионы, регионы (ITD1/ITD2 = автономные провинции Больцано/Тренто, ITDA = Трентино-Альто-Адидже), провинции
MACRO = {"ITC", "ITD", "ITE", "ITF", "ITG", "ITCDE", "ITFG", "ITCD", "IT", "ITZ"}
# Новые провинции с кодами IT108…IT111 относятся к регионам по справочнику ISTAT (Монца-Брианца, Фермо, БАТ, Южная Сардиния)
PROV_PARENT = {"IT108": "ITC4", "IT109": "ITE3", "IT110": "ITF4", "IT111": "ITG2"}
REGIONS = {g for g in df.geo.unique() if len(g) == 4 and g not in MACRO}
out = {"datasets": {}}

for ds, g in df.groupby("dataset"):
    r = {
        "rows": len(g),
        "geos": g.geo.nunique(),
        "codes": g.nace_code.nunique(),
        "editions": sorted(g.edition.unique().tolist()),
    }
    r["dup_keys_with_edition"] = int(g.duplicated(KEY + ["edition"]).sum())
    r["null_values"] = int(g.value.isna().sum())
    r["zero_values"] = int((g.value == 0).sum())
    r["negative_values"] = int((g.value < 0).sum())
    r["rows_by_year_edition"] = (
        g.groupby(["y", "edition"]).size().rename("n").reset_index().to_dict("records")
    )
    # покрытие редакций: ключи ранних редакций, которых нет в последней, и ключи только в последней
    last = g.loc[g.ed.idxmax(), "edition"]
    kl = set(map(tuple, g[g.edition == last][KEY].values))
    ke = set(map(tuple, g[g.edition != last][KEY].values))
    r["latest_edition"] = last
    r["keys_in_earlier_not_in_latest"] = len(ke - kl)
    r["keys_only_in_latest"] = len(kl - ke)
    # ревизии: значения одного ключа в разных редакциях
    p = g.pivot_table(index=KEY, columns="edition", values="value", aggfunc="first")
    rev = {}
    for a, b in (("2025M1", "2025M6"), ("2025M6", "2025M12"), ("2025M1", "2025M12")):
        if a in p and b in p:
            m = p[[a, b]].dropna()
            m = m[m[a] != 0]
            d = (m[b] - m[a]).abs() / m[a].abs()
            rev[f"{a}->{b}"] = {
                "pairs": len(m),
                "changed": int((d > 0).sum()),
                "gt_0.1pct": int((d > 0.001).sum()),
                "gt_1pct": int((d > 0.01).sum()),
                "gt_5pct": int((d > 0.05).sum()),
                "max_rel": round(float(d.max()), 4),
                "median_rel_changed": round(float(d[d > 0].median()), 5)
                if (d > 0).any()
                else None,
            }
    r["revisions"] = rev
    # ревизии для Эмилии-Романьи, C
    sel = p.reset_index()
    sel = sel[(sel.geo == "ITD5") & (sel.nace_code == "C")]
    r["ER_C_by_edition"] = (
        sel.drop(columns=["dataset", "geo", "nace_code"]).round(2).to_dict("records")
    )
    out["datasets"][ds] = r

# Последняя редакция: тождества
L = df.sort_values("ed").groupby(KEY).tail(1)
chk = {}
for ds, valu in (("TNA1_1", "V"), ("TNA1_2", "V")):
    b = L[(L.dataset == ds) & (L.valuation == valu)]
    ind = b.indicator.iloc[0]
    b = b[b.indicator == ind]
    reg = b[b.geo.isin(REGIONS)]
    prov = b[b.geo.str.len().eq(5) & ~b.geo.isin(MACRO)]
    k = ["nace_code", "y"]
    ps = (
        prov.assign(reg=prov.geo.map(PROV_PARENT).fillna(prov.geo.str[:4]))
        .groupby(["reg"] + k)
        .value.sum()
        .rename("s")
        .reset_index()
    )
    mm = ps.merge(
        reg.rename(columns={"geo": "reg"})[["reg"] + k + ["value"]], on=["reg"] + k
    )
    if len(mm):
        rr = (mm.s - mm.value).abs() / mm.value
        chk[f"{ds}_provinces_vs_region"] = {
            "pairs": len(mm),
            "max_rel": round(float(rr.max()), 6),
            "gt_0.1pct": int((rr > 0.001).sum()),
        }
    ma = (
        reg[~reg.geo.isin(["ITD1", "ITD2"])]
        .assign(ma=reg.geo.str[:3])
        .groupby(["ma"] + k)
        .value.sum()
        .rename("s")
        .reset_index()
    )
    macro = b[b.geo.isin(["ITC", "ITD", "ITE", "ITF", "ITG"])].rename(
        columns={"geo": "ma"}
    )[["ma"] + k + ["value"]]
    mm = ma.merge(macro, on=["ma"] + k)
    if len(mm):
        rr = (mm.s - mm.value).abs() / mm.value
        chk[f"{ds}_regions_vs_macroarea"] = {
            "pairs": len(mm),
            "max_rel": round(float(rr.max()), 6),
            "gt_0.1pct": int((rr > 0.001).sum()),
        }
    it = b[b.geo == "IT"][k + ["value"]]
    mz = b[b.geo.isin(["ITC", "ITD", "ITE", "ITF", "ITG", "ITZ"])]  # ITZ = Extra-Regio
    mm = mz.groupby(k).value.sum().rename("s").reset_index().merge(it, on=k)
    if len(mm):
        rr = (mm.s - mm.value).abs() / mm.value
        chk[f"{ds}_macroareas_vs_IT"] = {
            "pairs": len(mm),
            "max_rel": round(float(rr.max()), 6),
            "gt_0.1pct": int((rr > 0.001).sum()),
        }
    # подотрасли C
    sub = b[
        b.nace_code.isin(
            [
                "C10T12",
                "C13T15",
                "C16T18",
                "C19T21",
                "C22_23",
                "C24_25",
                "C26T28",
                "C29_30",
                "C31T33",
            ]
        )
    ]
    sc = (
        sub.groupby(["geo", "y"])
        .agg(s=("value", "sum"), n=("nace_code", "nunique"))
        .reset_index()
    )
    mm = sc.merge(b[b.nace_code == "C"][["geo", "y", "value"]], on=["geo", "y"])
    full = mm[mm.n == 9]
    if len(full):
        rr = (full.s - full.value).abs() / full.value
        chk[f"{ds}_C_subsectors_vs_C"] = {
            "pairs": len(full),
            "max_rel": round(float(rr.max()), 6),
            "gt_0.1pct": int((rr > 0.001).sum()),
        }
b = (
    L[(L.dataset == "TNA1_2") & (L.valuation == "V")]
    .pivot_table(index=["geo", "nace_code", "y"], columns="indicator", values="value")
    .dropna()
)
d = (b["D11_D_W2_S1"] + b["D12_D_W2_S1"] - b["D1_D_W2_S1"]).abs() / b["D1_D_W2_S1"]
chk["TNA1_2_D11_plus_D12_max_abs_diff_MEUR"] = round(
    float((b["D11_D_W2_S1"] + b["D12_D_W2_S1"] - b["D1_D_W2_S1"]).abs().max()), 2
)
chk["TNA1_2_D11_plus_D12_vs_D1"] = {
    "pairs": len(b),
    "max_rel": round(float(d.max()), 6),
    "gt_0.1pct": int((d > 0.001).sum()),
}
out["checks_latest_edition"] = chk

# Покрытие 2024 в последней редакции
last24 = L[L.y == 2024]
out["year_2024_latest"] = {
    ds: {
        "rows": len(g),
        "codes": sorted(g.nace_code.unique().tolist()),
        "geos": g.geo.nunique(),
    }
    for ds, g in last24.groupby("dataset")
}

# Год к году на дивизионах C (текущие цены, последняя редакция, провинции)
b = L[
    (L.dataset == "TNA1_1")
    & (L.valuation == "V")
    & (L.geo.str.len() == 5)
    & L.nace_code.str.startswith("C")
    & (L.nace_code != "C")
]
p = b.pivot_table(index=["geo", "nace_code"], columns="y", values="value")
r = np.log(p[2023] / p[2022]).replace([np.inf, -np.inf], np.nan).dropna()
out["VA_C_subsectors_provinces_yoy_2022_2023"] = {
    "pairs": len(r),
    "abs_dlog_gt_0.5": int((r.abs() > 0.5).sum()),
    "median": round(float(r.median()), 3),
}

# Все ли серии есть в v_latest_edition
v = con.execute(
    "select count(*) from core.v_latest_edition where dataset in ("
    + ",".join(f"'{d}'" for d in DS)
    + ")"
).fetchone()[0]
out["v_latest_edition_rows"] = v
out["latest_rows_by_my_logic"] = len(L)

(ROOT / "docs/profile").mkdir(exist_ok=True)
(ROOT / "docs/profile/istat_accounts.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=1, default=str)
)
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
