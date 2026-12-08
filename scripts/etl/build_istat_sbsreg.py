"""ISTAT SBS по регионам и отраслям (161_268_DF_DCSP_SBSREG_1, годовой): interim -> processed + сверка.

Единицы: 11210, 16110, 16130 — штуки; 12110, 12150, 13110, 13320 — тыс. евро (по названиям показателей в справочнике ISTAT).
Отрасль: ISTAT-коды (0010 итог, буквы-разделы, 2-значные подразделения, 3-значные группы торговли).
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PREFIX, NAME = "161_268_DF_DCSP_SBSREG_1", "SBSREG_1"
allcl = json.loads(next((ROOT / "data/raw/istat/codelists").glob("istat_codelists__*.json")).read_text())
cl, areas, ateco = allcl["sbsreg"], allcl["coe"]["ref_area"], allcl["ateco_2007"]
df = pd.read_parquet(ROOT / f"data/interim/istat__{PREFIX}.parquet")
assert df["data_type"].isin(cl["data_type"]).all() and df["ref_area"].isin(areas).all()
UNIT = {"11210": "COUNT", "16110": "COUNT", "16130": "COUNT"}  # остальные — KEUR
value = pd.to_numeric(df["obs_value"].replace("", None), errors="raise")
status = df["obs_status"].replace({"": None, "c": "|C"})
assert set(status.dropna()) <= {"|C"}
proc = pd.DataFrame({
    "source": "istat", "dataset": NAME, "geo": df["ref_area"], "nace_code": df["econ_activity_nace_2007"],
    "classification": "ATECO_2007_ISTAT", "freq": df["freq"],
    "period": pd.to_datetime(df["time_period"] + "-01-01").dt.date, "period_label": df["time_period"],
    "indicator": df["data_type"], "unit": df["data_type"].map(lambda t: UNIT.get(t, "KEUR")),
    "base_year": pd.array([pd.NA] * len(df), dtype="Int64"), "adjustment": None, "sex": None, "age": None, "emp_status": None, "market": None,
    "value": value, "status": status, "dl_date": df["_dl_date"], "source_updated": None,
})
OUT = ROOT / "data/processed"
proc.to_parquet(OUT / f"fact_annual__istat_{NAME}.parquet", index=False)
proc.to_csv(OUT / f"fact_annual__istat_{NAME}.csv", index=False)
pd.DataFrame([{"indicator": k, "label_en": v} for k, v in cl["data_type"].items()]).to_parquet(OUT / f"dim_indicator__istat_{NAME}.parquet", index=False)

def level(c):
    if c.startswith("00"): return "grouping"
    if c.isalpha(): return "section"
    return {2: "division", 3: "group", 4: "class"}[len(c)]
def eurostat_div(c):
    if not c.isdigit() or c.startswith("00"): return None
    d = c[:2]
    return ("C" + d) if "10" <= d <= "33" else (("B" + d) if d in ("05", "06", "07", "08", "09") else ("D" + d if d == "35" else d))
dim = pd.DataFrame({"activity_code": sorted(df["econ_activity_nace_2007"].unique())})
dim["level"] = dim["activity_code"].map(level)
dim["eurostat_division_code"] = dim["activity_code"].map(eurostat_div)
dim["label_en"] = dim["activity_code"].map(lambda c: ateco.get(c))
dim["label_note"] = dim["label_en"].map(lambda x: None if x else "название не загружено")
dim.to_parquet(OUT / f"dim_activity_istat__{NAME}.parquet", index=False)

chk = pd.read_parquet(OUT / f"fact_annual__istat_{NAME}.parquet")
key = ["geo", "nace_code", "indicator", "period_label"]
mfg = dim[(dim.level == "division") & dim.eurostat_division_code.str.startswith("C", na=False)]
checks = {
    "rows_interim_vs_processed": (len(df), len(chk)),
    "value_count": (int((df["obs_value"] != "").sum()), int(chk["value"].notna().sum())),
    "value_sum": (round(float(pd.to_numeric(df["obs_value"], errors="coerce").sum()), 2), round(float(chk["value"].sum()), 2)),
    "unique_key_dupes": (0, int(chk.duplicated(key).sum())),
    "flag_rows_preserved": (int((df["obs_status"] == "c").sum()), int((chk["status"] == "|C").sum())),
    "manufacturing_divisions_labelled": (0, int(mfg["label_en"].isna().sum())),
}
report = {"rows": len(chk), "period_range": [chk["period_label"].min(), chk["period_label"].max()], "n_activity_codes": len(dim),
          "levels": dim["level"].value_counts().to_dict(),
          "checks": {k: {"expected": a, "actual": b, "ok": a == b} for k, (a, b) in checks.items()}}
(OUT / f"reconciliation__istat_{NAME}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(json.dumps(report, ensure_ascii=False, indent=1))
if not all(c["ok"] for c in report["checks"].values()):
    sys.exit("СВЕРКА НЕ СОШЛАСЬ")
