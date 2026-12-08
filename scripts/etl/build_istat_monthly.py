"""ISTAT месячные национальные ряды (SDMX-CSV): interim -> processed в единой схеме + сверка.

Запуск: uv run python scripts/etl/build_istat_monthly.py <префикс> <короткое имя>
  115_333_DF_DCSC_INDXPRODIND_1_6 INDXPRODIND_1_6
  114_191_DF_DCSC_ORDFATT_9 ORDFATT_9
  114_191_DF_DCSC_ORDFATT_10 ORDFATT_10
Требует interim (build_istat_interim.py) и data/raw/istat/codelists/istat_codelists__*.json.
Решения: коды ISTAT остаются в nace_code как есть; соответствие Eurostat даёт dim_activity_istat.
Поправка N->NSA, W->CA, Y->SCA (как у Eurostat). Флаг c -> '|C' (как у Eurostat). Рынок (MARKET) — отдельная колонка `market`.
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PREFIX, NAME = sys.argv[1], sys.argv[2]
cl = json.loads(next((ROOT / "data/raw/istat/codelists").glob("istat_codelists__*.json")).read_text())
df = pd.read_parquet(ROOT / f"data/interim/istat__{PREFIX}.parquet")

ADJ = {"N": "NSA", "W": "CA", "Y": "SCA"}
assert set(df["adjustment"]) <= set(ADJ), set(df["adjustment"]) - set(ADJ)
value = pd.to_numeric(df["obs_value"].replace("", None), errors="raise")
status = df["obs_status"].replace({"": None, "c": "|C"})
assert set(status.dropna()) <= {"|C"}
assert df["data_type"].isin(cl["data_type"]).all()
if "market" in df:
    assert df["market"].isin(cl["market"]).all()
base = df["data_type"].str.extract(r"_(\d{2})$")[0]
proc = pd.DataFrame({
    "source": "istat", "dataset": NAME, "geo": df["ref_area"],
    "nace_code": df["econ_activity_nace_2007"], "classification": "ATECO_2007_ISTAT", "freq": df["freq"],
    "period": pd.to_datetime(df["time_period"] + "-01").dt.date, "period_label": df["time_period"],
    "indicator": df["data_type"], "unit": None, "base_year": ("20" + base).astype("Int64"),
    "adjustment": df["adjustment"].map(ADJ), "sex": None, "age": None, "emp_status": None,
    "market": df["market"] if "market" in df else None,
    "value": value, "status": status, "dl_date": df["_dl_date"], "source_updated": None,
})
OUT = ROOT / "data/processed"
proc.to_parquet(OUT / f"fact_monthly__istat_{NAME}.parquet", index=False)
proc.to_csv(OUT / f"fact_monthly__istat_{NAME}.csv", index=False)

pd.DataFrame([{"indicator": k, "label_en": v} for k, v in cl["data_type"].items() if k in set(df["data_type"])]).to_parquet(OUT / f"dim_indicator__istat_{NAME}.parquet", index=False)

def level(c):
    if c.startswith("00"): return "grouping"
    if c.isalpha(): return "section" if len(c) == 1 else "subsection"
    return {2: "division", 3: "group", 4: "class"}[len(c)]
def eurostat_div(c):
    if not c.isdigit() or c.startswith("00"): return None
    d = c[:2]
    return ("C" + d) if "10" <= d <= "33" else (("B" + d) if d in ("06", "08", "09") else ("D" + d if d == "35" else d))
LABELLED = ("grouping", "section", "subsection", "division")
dim = pd.DataFrame({"activity_code": sorted(df["econ_activity_nace_2007"].unique())})
dim["level"] = dim["activity_code"].map(level)
dim["eurostat_division_code"] = dim["activity_code"].map(eurostat_div)
dim["label_en"] = dim.apply(lambda r: cl["ateco_2007"].get(r["activity_code"]) if r["level"] in LABELLED else None, axis=1)
dim["label_note"] = dim["level"].map(lambda l: None if l in LABELLED else "название группы/класса не загружено")
dim.to_parquet(OUT / f"dim_activity_istat__{NAME}.parquet", index=False)

chk = pd.read_parquet(OUT / f"fact_monthly__istat_{NAME}.parquet")
key = ["geo", "nace_code", "indicator", "adjustment", "market", "period"]
checks = {
    "rows_interim_vs_processed": (len(df), len(chk)),
    "value_count": (int((df["obs_value"] != "").sum()), int(chk["value"].notna().sum())),
    "value_sum": (round(float(pd.to_numeric(df["obs_value"], errors="coerce").sum()), 6), round(float(chk["value"].sum()), 6)),
    "unique_key_dupes": (0, int(chk.fillna({"market": "-"}).duplicated(key).sum())),
    "flag_rows_preserved": (int((df["obs_status"] == "c").sum()), int((chk["status"] == "|C").sum())),
    "division_labels_missing": (0, int(dim[dim.level.isin(LABELLED)]["label_en"].isna().sum())),
}
report = {"rows": len(chk), "period_range": [str(chk["period"].min()), str(chk["period"].max())],
          "levels": dim["level"].value_counts().to_dict(),
          "checks": {k: {"expected": a, "actual": b, "ok": a == b} for k, (a, b) in checks.items()}}
(OUT / f"reconciliation__istat_{NAME}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(NAME, "OK" if all(c["ok"] for c in report["checks"].values()) else "СВЕРКА НЕ СОШЛАСЬ", {k: v for k, v in report["checks"].items() if not v["ok"]})
if not all(c["ok"] for c in report["checks"].values()):
    sys.exit(1)
