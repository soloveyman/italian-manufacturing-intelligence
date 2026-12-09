"""Eurostat (JSON-stat): raw -> interim Parquet -> processed Parquet/CSV + сверка.

Работает для месячных, квартальных и годовых наборов с измерениями freq, geo, time,
nace_r2, indic_bt|indic_sbs (+ необязательные s_adj, unit).
Запуск: uv run python scripts/etl/build_eurostat.py <набор>   (например sts_inpr_m, sbs_r_nuts2021)
"""
import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from jsonstat import read_jsonstat

ROOT = Path(__file__).resolve().parents[2]
DS = sys.argv[1]
RAW = next((ROOT / "data/raw/eurostat").glob(f"{DS}__*__dl*.json"))
DL_DATE = re.search(r"__dl(\d{8})", RAW.name).group(1)

df, meta = read_jsonstat(RAW)
FREQ = df["freq"].iloc[0]
assert df["freq"].nunique() == 1
FREQ_NAME = {"M": "monthly", "Q": "quarterly", "A": "annual"}[FREQ]
IND = next((c for c in ("indic_bt", "indic_sbs") if c in df), None)
# В наборах без измерения «показатель» он один и задаётся здесь (решение, не из источника)
DEFAULT_IND = {
    "lfst_r_lfe2en2": ("EMP_LFS", "Employed persons (Labour Force Survey)"),
    "nama_10r_3empers": ("EMP_NA", "Employment (national accounts concept)"),
    "nama_10r_3gva": ("GVA", "Gross value added"),
}
if IND is None:
    code, label = DEFAULT_IND[DS]
    df["indicator_"] = code
    IND = "indicator_"
    meta["labels"][IND] = {code: label}

INTERIM = ROOT / f"data/interim/eurostat__{DS}.parquet"
PROC = ROOT / f"data/processed/fact_{FREQ_NAME}__eurostat_{DS}.parquet"
DIM = ROOT / f"data/processed/dim_nace_r2__eurostat_{DS}.parquet"
DIMG = ROOT / f"data/processed/dim_geo__eurostat_{DS}.parquet"
DIMI = ROOT / f"data/processed/dim_indicator__eurostat_{DS}.parquet"
REPORT = ROOT / f"data/processed/reconciliation__eurostat_{DS}.json"

# --- interim: как в источнике, все коды и флаги, плюс происхождение
interim = df.copy()
interim["_source_file"] = RAW.name
interim["_dl_date"] = pd.to_datetime(DL_DATE).date()
interim["_source_updated"] = meta["updated"]
interim.to_parquet(INTERIM, index=False)

# --- processed: единая схема
if FREQ == "M":
    periods = pd.to_datetime(df["time"] + "-01").dt.date
elif FREQ == "Q":
    periods = pd.PeriodIndex(df["time"].str.replace("-", ""), freq="Q").to_timestamp().date
else:
    periods = pd.to_datetime(df["time"] + "-01-01").dt.date
unit = df["unit"] if "unit" in df else pd.Series(None, index=df.index, dtype="object")
base = unit.str.extract(r"^I(\d{2})$")[0]
proc = pd.DataFrame({
    "source": "eurostat",
    "dataset": DS,
    "geo": df["geo"],
    "nace_code": df["nace_r2"],
    "classification": "NACE_R2",
    "freq": df["freq"],
    "period": periods,
    "period_label": df["time"],
    "indicator": df[IND],
    "unit": unit,
    "base_year": ("20" + base).astype("Int64"),
    "adjustment": df["s_adj"] if "s_adj" in df else None,
    "sex": df["sex"] if "sex" in df else None,
    "age": df["age"] if "age" in df else None,
    "emp_status": df["wstatus"] if "wstatus" in df else None,
    "value": df["value"],
    "status": df["status"],
    "dl_date": interim["_dl_date"],
    "source_updated": meta["updated"],
})
proc.to_parquet(PROC, index=False)
proc.to_csv(PROC.with_suffix(".csv"), index=False)

dim = pd.DataFrame([{"nace_code": k, "label_en": v} for k, v in meta["labels"]["nace_r2"].items()])
dim.to_parquet(DIM, index=False)
pd.DataFrame([{"geo": k, "label_en": v} for k, v in meta["labels"]["geo"].items()]).to_parquet(DIMG, index=False)
dimi = pd.DataFrame([{"indicator": k, "label_en": v} for k, v in meta["labels"][IND].items()])
dimi.to_parquet(DIMI, index=False)

# --- сверка: перечитываем файлы с диска и сравниваем с источником
chk_i = pd.read_parquet(INTERIM)
chk_p = pd.read_parquet(PROC)
key = ["geo", "nace_code", "indicator", "unit", "adjustment", "sex", "age", "emp_status", "period"]
checks = {
    "rows_source_vs_interim": (meta["n_rows"], len(chk_i)),
    "rows_source_vs_processed": (meta["n_rows"], len(chk_p)),
    "value_count": (meta["n_values"], int(chk_p["value"].notna().sum())),
    "value_sum": (round(meta["value_sum"], 6), round(float(chk_p["value"].sum()), 6)),
    "unique_key_dupes": (0, int(chk_p.duplicated(key).sum())),
    "nace_codes_without_label": (0, int((~chk_p["nace_code"].isin(dim["nace_code"])).sum())),
    "indicators_without_label": (0, int((~chk_p["indicator"].isin(dimi["indicator"])).sum())),
}
report = {
    "raw_file": RAW.name,
    "source_updated": meta["updated"],
    "total_cells_in_source": meta["total_cells"],
    "cells_without_value_or_flag": meta["empty_cells"],
    "rows_with_flag_but_no_value": meta["n_status_only"],
    "status_counts": chk_p["status"].value_counts(dropna=True).to_dict(),
    "status_labels": meta["status_labels"],
    "period_range": [str(chk_p["period"].min()), str(chk_p["period"].max())],
    "checks": {k: {"expected": a, "actual": b, "ok": a == b} for k, (a, b) in checks.items()},
}
REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str))
print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
if not all(c["ok"] for c in report["checks"].values()):
    sys.exit("СВЕРКА НЕ СОШЛАСЬ")
