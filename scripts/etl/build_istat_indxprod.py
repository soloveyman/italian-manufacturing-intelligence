"""ISTAT INDXPRODIND_1_6 (индекс пром. производства, месячный): interim -> processed в единой схеме + сверка.

Требует: data/interim/istat__115_333_...parquet (build_istat_interim.py) и справочник кодов
data/raw/istat/codelists/INDXPRODIND_1_6__codelists__dl20261208.json.
Решения (см. docs/decisions): коды ISTAT остаются как есть в nace_code; соответствие кодам Eurostat — через dim_activity_istat.
Поправка: N->NSA, W->CA, Y->SCA (как у Eurostat); S в этом наборе не встречается. Флаг c -> '|C' (как у Eurostat).
"""
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
NAME = "115_333_DF_DCSC_INDXPRODIND_1_6"
cl = json.loads(next((ROOT / "data/raw/istat/codelists").glob("INDXPRODIND_1_6__codelists__*.json")).read_text())
df = pd.read_parquet(ROOT / f"data/interim/istat__{NAME}.parquet")

ADJ = {"N": "NSA", "W": "CA", "Y": "SCA"}
assert set(df["adjustment"]) <= set(ADJ), set(df["adjustment"]) - set(ADJ)
value = pd.to_numeric(df["obs_value"].replace("", None), errors="raise")
status = df["obs_status"].replace({"": None, "c": "|C"})
assert set(status.dropna()) <= {"|C"}
base = df["data_type"].str.extract(r"_(\d{2})$")[0]
proc = pd.DataFrame({
    "source": "istat", "dataset": "INDXPRODIND_1_6", "geo": df["ref_area"],
    "nace_code": df["econ_activity_nace_2007"], "classification": "ATECO_2007_ISTAT", "freq": df["freq"],
    "period": pd.to_datetime(df["time_period"] + "-01").dt.date, "period_label": df["time_period"],
    "indicator": df["data_type"], "unit": None, "base_year": ("20" + base).astype("Int64"),
    "adjustment": df["adjustment"].map(ADJ), "sex": None, "age": None, "emp_status": None,
    "value": value, "status": status, "dl_date": df["_dl_date"], "source_updated": None,
})
OUT = ROOT / "data/processed"
proc.to_parquet(OUT / "fact_monthly__istat_INDXPRODIND_1_6.parquet", index=False)
proc.to_csv(OUT / "fact_monthly__istat_INDXPRODIND_1_6.csv", index=False)

def level(c):
    if c.startswith("00"): return "grouping"
    if c.isalpha(): return "section" if len(c) == 1 else "subsection"
    return {2: "division", 3: "group", 4: "class"}[len(c)]
def eurostat_div(c):
    if not c.isdigit(): return None
    d = c[:2]
    return ("C" + d) if "10" <= d <= "33" else (("B" + d) if d in ("06", "08") else ("D" + d if d == "35" else d))
codes = sorted(df["econ_activity_nace_2007"].unique())
dim = pd.DataFrame({"activity_code": codes})
dim["level"] = dim["activity_code"].map(level)
dim["eurostat_division_code"] = dim["activity_code"].map(lambda c: eurostat_div(c) if not c.startswith("00") else None)
dim["label_en"] = dim["activity_code"].map(lambda c: cl["ateco_2007"].get(c) or cl["ateco_2007"].get(c[:2]) if level(c) in ("grouping", "section", "subsection", "division") else None)
dim["label_note"] = dim["level"].map(lambda l: None if l in ("grouping", "section", "subsection", "division") else "название группы/класса не загружено; см. родительское подразделение")
dim.to_parquet(OUT / "dim_activity_istat__INDXPRODIND_1_6.parquet", index=False)

chk = pd.read_parquet(OUT / "fact_monthly__istat_INDXPRODIND_1_6.parquet")
key = ["geo", "nace_code", "indicator", "adjustment", "period"]
checks = {
    "rows_interim_vs_processed": (len(df), len(chk)),
    "value_count": (int((df["obs_value"] != "").sum()), int(chk["value"].notna().sum())),
    "value_sum": (round(float(pd.to_numeric(df["obs_value"], errors="coerce").sum()), 6), round(float(chk["value"].sum()), 6)),
    "unique_key_dupes": (0, int(chk.duplicated(key).sum())),
    "flag_rows_preserved": (int((df["obs_status"] == "c").sum()), int((chk["status"] == "|C").sum())),
    "levels_cover_all_codes": (0, int(dim["level"].isna().sum())),
    "division_labels_missing": (0, int(dim[dim.level.isin(["section", "subsection", "division", "grouping"])]["label_en"].isna().sum())),
}
report = {"rows": len(chk), "period_range": [str(chk["period"].min()), str(chk["period"].max())],
          "levels": dim["level"].value_counts().to_dict(),
          "checks": {k: {"expected": a, "actual": b, "ok": a == b} for k, (a, b) in checks.items()}}
(OUT / "reconciliation__istat_INDXPRODIND_1_6.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(json.dumps(report, ensure_ascii=False, indent=2))
if not all(c["ok"] for c in report["checks"].values()):
    sys.exit("СВЕРКА НЕ СОШЛАСЬ")
