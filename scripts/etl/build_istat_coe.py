"""ISTAT экспорт/импорт по регионам и секциям ATECO (COE, A+Q): interim -> processed + сверка.

Годовые и квартальные ряды из одного файла кладутся в разные таблицы (fact_annual / fact_quarterly).
Коды регионов ISTAT (ITD5 и т.д.) остаются в geo как есть; соответствие NUTS 2021 (ITD5 -> ITH5) — в dim_geo_istat.
Единица: EUR (в источнике «euro», UNIT_MULT пуст). Отрасль только на уровне секций ATECO (A…S) и ALL.
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PREFIX, NAME = "DF_DCSE_CPA_ATECO2007_COE_A_Q_CONJ_REG", "COE_REG"
cl = json.loads(next((ROOT / "data/raw/istat/codelists").glob("istat_codelists__*.json")).read_text())["coe"]
df = pd.read_parquet(ROOT / f"data/interim/istat__{PREFIX}.parquet")
assert df["adjustment"].eq("N").all() and df["partner_country"].eq("WORLD").all()
assert df["ref_area"].isin(cl["ref_area"]).all() and df["cpa_ateco2007_coe"].isin(cl["section"]).all()

value = pd.to_numeric(df["obs_value"].replace("", None), errors="raise")
is_q = df["freq"] == "Q"
period = pd.Series(pd.NaT, index=df.index, dtype="object")
period[is_q] = pd.PeriodIndex(df.loc[is_q, "time_period"].str.replace("-", ""), freq="Q").to_timestamp().date
period[~is_q] = pd.to_datetime(df.loc[~is_q, "time_period"] + "-01-01").dt.date
proc = pd.DataFrame({
    "source": "istat", "dataset": NAME, "geo": df["ref_area"], "nace_code": df["cpa_ateco2007_coe"],
    "classification": "ATECO_2007_COE_SECTION", "freq": df["freq"], "period": period, "period_label": df["time_period"],
    "indicator": df["data_type"], "unit": "EUR", "base_year": pd.array([pd.NA] * len(df), dtype="Int64"),
    "adjustment": "NSA", "sex": None, "age": None, "emp_status": None, "market": None,
    "value": value, "status": df["obs_status"].replace("", None), "dl_date": df["_dl_date"], "source_updated": None,
})
OUT = ROOT / "data/processed"
for fr, name in (("A", "annual"), ("Q", "quarterly")):
    part = proc[proc["freq"] == fr]
    part.to_parquet(OUT / f"fact_{name}__istat_{NAME}.parquet", index=False)
    part.to_csv(OUT / f"fact_{name}__istat_{NAME}.csv", index=False)

# соответствие NUTS 2016 (коды ISTAT) -> NUTS 2021 (Eurostat): ITD->ITH, ITE->ITI, остальные без изменений
def nuts21(c):
    return {"ITD": "ITH", "ITE": "ITI"}.get(c[:3], c[:3]) + c[3:]
geo = pd.DataFrame([{"geo": k, "label_en": v, "nuts2021": nuts21(k),
                     "parent_geo": "ITDA" if k in ("ITD10", "ITD20", "ITD1", "ITD2") else None} for k, v in cl["ref_area"].items()])
geo.to_parquet(OUT / f"dim_geo_istat__{NAME}.parquet", index=False)
pd.DataFrame([{"indicator": k, "label_en": v} for k, v in cl["data_type"].items()]).to_parquet(OUT / f"dim_indicator__istat_{NAME}.parquet", index=False)
pd.DataFrame([{"nace_code": k, "label_en": v} for k, v in cl["section"].items()]).to_parquet(OUT / f"dim_section_istat__{NAME}.parquet", index=False)

chk = pd.concat([pd.read_parquet(OUT / f"fact_{n}__istat_{NAME}.parquet") for n in ("annual", "quarterly")])
key = ["geo", "nace_code", "indicator", "period_label"]
checks = {
    "rows_interim_vs_processed": (len(df), len(chk)),
    "value_count": (int((df["obs_value"] != "").sum()), int(chk["value"].notna().sum())),
    "value_sum": (round(float(pd.to_numeric(df["obs_value"]).sum()), 2), round(float(chk["value"].sum()), 2)),
    "unique_key_dupes": (0, int(chk.duplicated(key).sum())),
    "geo_all_labelled": (0, int((~chk["geo"].isin(geo["geo"])).sum())),
}
# самопроверка: сумма регионов (без ITDA, чтобы не считать дважды) по годам/секциям против ALL внутри региона
flat = chk[(chk["freq"] == "A") & (chk["indicator"] == "EV") & (chk["geo"] != "ITDA")]
tot = flat[flat.nace_code == "ALL"].set_index(["geo", "period_label"])["value"]
parts = flat[flat.nace_code != "ALL"].groupby(["geo", "period_label"])["value"].sum()
diff = (tot - parts).dropna()
rel = (diff.abs() / tot.reindex(diff.index)).max()
report = {"rows": len(chk), "period_range": sorted(chk["period_label"].unique())[:1] + sorted(chk["period_label"].unique())[-1:],
          "section_sum_vs_ALL_max_relative_diff_export_annual": float(rel),
          "checks": {k: {"expected": a, "actual": b, "ok": a == b} for k, (a, b) in checks.items()}}
(OUT / f"reconciliation__istat_{NAME}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(json.dumps(report, ensure_ascii=False, indent=1))
if not all(c["ok"] for c in report["checks"].values()):
    sys.exit("СВЕРКА НЕ СОШЛАСЬ")
