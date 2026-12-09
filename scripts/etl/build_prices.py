"""Потребительские цены (HICP Eurostat, NIC ISTAT): raw -> interim -> processed + справочник рядов цен + сверка.

Запуск (после download_raw): uv run python scripts/etl/build_prices.py
Цены производителей (sts_inpp_m) собираются общим скриптом: uv run python scripts/etl/build_eurostat.py sts_inpp_m

Решения (D58):
- NIC сохраняется как в источнике: база 2015 до 2025-12 и база 2025 с 2026-01 лежат раздельными наборами, склейка делается
  только в представлении базы (core.v_price_index_monthly), исходные ряды не меняются.
- Коэффициент склейки = среднее 2025 года ряда базы 2015 / 100. Для Эмилии-Романьи сверяется с официальным коэффициентом ISTAT.
- Сверка склейки: годовое изменение, пересчитанное из склеенного ряда, против годового изменения, которое публикует ISTAT.
"""

import datetime as dt
import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from jsonstat import read_jsonstat

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data/raw"
INTERIM = ROOT / "data/interim"
OUT = ROOT / "data/processed"


def latest(folder: str, pattern: str) -> Path:
    return max((RAW / folder).glob(pattern))


def dl_date(path: Path) -> dt.date:
    return dt.datetime.strptime(re.search(r"__dl(\d{8})", path.name).group(1), "%Y%m%d").date()


SCHEMA = ["source", "dataset", "geo", "nace_code", "classification", "freq", "period", "period_label", "indicator", "unit",
          "base_year", "adjustment", "sex", "age", "emp_status", "market", "value", "status", "dl_date", "source_updated"]
report = {"checks": {}}


def check(name, expected, actual):
    report["checks"][name] = {"expected": expected, "actual": actual, "ok": expected == actual}


# ---------- Eurostat HICP ----------
HICP = {"prc_hicp_midx": "coicop", "prc_hicp_minr": "coicop18"}
hicp_proc = []
for ds, coicop_dim in HICP.items():
    f = latest("eurostat", f"{ds}__*__dl*.json")
    df, meta = read_jsonstat(f)
    assert df["freq"].nunique() == 1 and df["geo"].unique().tolist() == ["IT"]
    assert df[coicop_dim].nunique() == 1 and df["unit"].nunique() == 1
    interim = df.copy()
    interim["_source_file"], interim["_dl_date"], interim["_source_updated"] = f.name, dl_date(f), meta["updated"]
    interim.to_parquet(INTERIM / f"eurostat__{ds}.parquet", index=False)
    proc = pd.DataFrame({
        "source": "eurostat", "dataset": ds, "geo": df["geo"], "nace_code": None,
        "classification": "COICOP_ALL_ITEMS_ECOICOP2" if coicop_dim == "coicop18" else "COICOP_ALL_ITEMS_ECOICOP1",
        "freq": "M", "period": pd.to_datetime(df["time"] + "-01").dt.date, "period_label": df["time"],
        "indicator": "HICP_ALL_ITEMS", "unit": df["unit"], "base_year": 2015, "adjustment": "NSA",
        "sex": None, "age": None, "emp_status": None, "market": None,
        "value": df["value"], "status": df["status"], "dl_date": dl_date(f), "source_updated": meta["updated"],
    })[SCHEMA]
    proc.to_parquet(OUT / f"fact_monthly__eurostat_{ds}.parquet", index=False)
    key = ["geo", "indicator", "unit", "period"]
    check(f"{ds}: строки источник = processed", meta["n_rows"], len(proc))
    check(f"{ds}: число значений", meta["n_values"], int(proc["value"].notna().sum()))
    check(f"{ds}: сумма значений", round(meta["value_sum"], 6), round(float(proc["value"].sum()), 6))
    check(f"{ds}: дубли ключа", 0, int(proc.duplicated(key).sum()))
    hicp_proc.append(proc)

# ---------- ISTAT NIC ----------
NIC = {
    "NIC_B2015": ("167_744_DF_DCSP_NIC1B2015_1__*__dl*.csv", 2015, "I15", "E_COICOP_REV_ISTAT"),
    "NIC_B2025": ("167_745_DF_DCSP_NIC1B2025_1__*__dl*.csv", 2025, "I25", "ECOICOP_2"),
}
MEASURE = {"4": ("NIC_INDEX", None), "7": ("NIC_YOY_PCT", "PCH_SM")}
nic = {}
for name, (pat, base, unit, coicop_col) in NIC.items():
    f = latest("istat", pat)
    raw = pd.read_csv(f, dtype=str, keep_default_na=False)
    assert set(raw["REF_AREA"]) == {"IT", "ITD5"} and set(raw["MEASURE"]) == {"4", "7"} and set(raw["FREQ"]) == {"M"}
    assert set(raw[coicop_col]) == {"00"}, "ожидается только общий индекс (код 00)"
    interim = raw.copy()
    interim.columns = [c.lower() for c in interim.columns]
    interim["_source_file"], interim["_dl_date"] = f.name, dl_date(f)
    interim.to_parquet(INTERIM / f"istat__{f.name.split('__')[0]}.parquet", index=False)
    value = pd.to_numeric(raw["OBS_VALUE"].replace("", None), errors="raise")
    proc = pd.DataFrame({
        "source": "istat", "dataset": name, "geo": raw["REF_AREA"], "nace_code": None,
        "classification": "COICOP_ALL_ITEMS_ECOICOP2" if base == 2025 else "COICOP_ALL_ITEMS_ISTAT",
        "freq": "M", "period": pd.to_datetime(raw["TIME_PERIOD"] + "-01").dt.date, "period_label": raw["TIME_PERIOD"],
        "indicator": raw["MEASURE"].map(lambda m: MEASURE[m][0]),
        "unit": raw["MEASURE"].map(lambda m, unit=unit: unit if m == "4" else MEASURE[m][1]),
        "base_year": base, "adjustment": "NSA", "sex": None, "age": None, "emp_status": None, "market": None,
        "value": value, "status": raw["OBS_STATUS"].replace("", None), "dl_date": dl_date(f), "source_updated": None,
    })[SCHEMA]
    proc.to_parquet(OUT / f"fact_monthly__istat_{name}.parquet", index=False)
    key = ["geo", "indicator", "period"]
    check(f"{name}: строки CSV = processed", len(raw), len(proc))
    check(f"{name}: число значений", int((raw["OBS_VALUE"] != "").sum()), int(proc["value"].notna().sum()))
    check(f"{name}: сумма значений", round(float(pd.to_numeric(raw["OBS_VALUE"], errors="coerce").sum()), 6), round(float(proc["value"].sum()), 6))
    check(f"{name}: дубли ключа", 0, int(proc.duplicated(key).sum()))
    nic[name] = proc

# ---------- склейка NIC: коэффициенты и сверка ----------
old = nic["NIC_B2015"].query("indicator == 'NIC_INDEX'")
new = nic["NIC_B2025"].query("indicator == 'NIC_INDEX'")
official = pd.read_excel(latest("istat", "NIC_splicing_coefficient_b15_b25__dl*.xlsx"), sheet_name="IT", header=4, dtype={"COICOP Rev. Istat": str})
official = official[official["COICOP Rev. Istat"] == "00"].set_index("Codice NUTS").iloc[:, -1].astype(float)
rows = []
for geo in ("IT", "ITD5"):
    s = old[(old["geo"] == geo) & (old["period_label"].str.startswith("2025"))]
    assert len(s) == 12, f"{geo}: в 2025 году {len(s)} месяцев базы 2015"
    coef = float(s["value"].mean() / 100)
    off = float(official[geo]) if geo in official.index else None
    rows.append({"geo": geo, "coef_computed": coef, "coef_official_istat": off,
                 "coef_note": "среднее 2025 ряда базы 2015 / 100" + ("; официальный коэффициент ISTAT дан для региона" if off else "; для Италии в целом официального коэффициента нет")})
splice = pd.DataFrame(rows)
splice.to_parquet(OUT / "dim_price_splice__NIC.parquet", index=False)
er = splice.set_index("geo").loc["ITD5"]
check("NIC склейка: коэффициент ER, расчёт против официального ISTAT (округление до 0.001)", round(float(er["coef_official_istat"]), 3), round(float(er["coef_computed"]), 3))

coef = splice.set_index("geo")["coef_computed"]
sp = pd.concat([
    old.assign(v=lambda d: d["value"] / d["geo"].map(coef))[["geo", "period_label", "v"]],
    new[["geo", "period_label", "value"]].rename(columns={"value": "v"}),
]).set_index(["geo", "period_label"])["v"]
yoy_pub = nic["NIC_B2025"].query("indicator == 'NIC_YOY_PCT'").set_index(["geo", "period_label"])["value"]
diffs = []
for (geo, p), pub in yoy_pub.items():
    prev = f"{int(p[:4]) - 1}{p[4:]}"
    diffs.append((geo, p, round((sp[(geo, p)] / sp[(geo, prev)] - 1) * 100 - pub, 3)))
max_diff = max(abs(d[2]) for d in diffs)
report["splice_yoy_check"] = {"n_months": len(diffs), "max_abs_diff_pp": max_diff, "tolerance_pp": 0.15,
                              "by_month": [{"geo": g, "period": p, "diff_pp": d} for g, p, d in diffs]}
check("NIC склейка: годовое изменение из склеенного ряда против опубликованного ISTAT (максимум, п.п., допуск 0.15)", True, max_diff <= 0.15)

# ---------- справочник рядов цен (источник, база, качество) ----------
dim = pd.DataFrame([
    {"price_series": "PPI_IT_NACE", "dataset": "sts_inpp_m", "indicator": "PRC_PRR", "geo_scope": "IT", "source": "eurostat",
     "classification": "NACE_R2", "source_base": "2021=100", "presented_base": "2021=100", "adjustment": "NSA", "freq": "M",
     "quality": "official", "used_for": "главный дефлятор оборота обрабатывающей промышленности",
     "note": "цены производителей, внутренний и внешний рынок вместе; региональных индексов цен производителей нет — для регионов применяется итальянский индекс (национальный прокси)"},
    {"price_series": "HICP_IT", "dataset": "prc_hicp_midx+prc_hicp_minr", "indicator": "HICP_ALL_ITEMS", "geo_scope": "IT", "source": "eurostat",
     "classification": "COICOP", "source_base": "2015=100", "presented_base": "2015=100", "adjustment": "NSA", "freq": "M",
     "quality": "official", "used_for": "сверка потребительских цен Италии",
     "note": "до 2025-12 набор на ECOICOP 1, с 2026-01 новый набор на ECOICOP 2; общий индекс непрерывен по базе 2015=100, стык отдельно не проверялся (нет общих месяцев)"},
    {"price_series": "NIC_IT_ER", "dataset": "NIC_B2015+NIC_B2025", "indicator": "NIC_INDEX", "geo_scope": "IT, ITD5", "source": "istat",
     "classification": "COICOP", "source_base": "2015=100 до 2025-12; 2025=100 с 2026-01", "presented_base": "2025=100", "adjustment": "NSA", "freq": "M",
     "quality": "official, склеено (коэффициент = среднее 2025 ряда базы 2015)", "used_for": "потребительский дефлятор, Эмилия-Романья отдельно",
     "note": "ITD5 — региональный индекс ISTAT; склейка сверена с официальным коэффициентом (ER) и с опубликованным годовым изменением"},
])
dim.to_parquet(OUT / "dim_price_index.parquet", index=False)

report["period_range"] = {n: [str(p["period"].min()), str(p["period"].max())] for n, p in {**{d: h for d, h in zip(HICP, hicp_proc)}, **nic}.items()}
(OUT / "reconciliation__prices.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str))
bad = {k: v for k, v in report["checks"].items() if not v["ok"]}
print("Цены: OK" if not bad else f"СВЕРКА НЕ СОШЛАСЬ: {bad}")
print("коэффициенты склейки:\n", splice.to_string(index=False))
print("годовое изменение, максимальное расхождение с ISTAT, п.п.:", max_diff)
sys.exit(1 if bad else 0)
