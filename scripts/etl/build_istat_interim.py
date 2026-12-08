"""ISTAT SDMX-CSV: raw -> interim Parquet (без потерь, все колонки строками как в файле) + сверка.

Запуск: uv run python scripts/etl/build_istat_interim.py <префикс файла, напр. 115_333_DF_DCSC_INDXPRODIND_1_6>
Слой processed для ISTAT ждёт справочников кодов (в CSV только коды, без названий).
"""
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PREFIX = sys.argv[1]
RAW = next((ROOT / "data/raw/istat").glob(f"{PREFIX}__*__dl*.csv"))
DL_DATE = re.search(r"__dl(\d{8})", RAW.name).group(1)

df = pd.read_csv(RAW, dtype=str, keep_default_na=False, encoding="utf-8-sig")
n_raw_lines = sum(1 for _ in open(RAW, encoding="utf-8-sig")) - 1
out = df.copy()
out.columns = [c.lower() for c in out.columns]
out["_source_file"] = RAW.name
out["_dl_date"] = pd.to_datetime(DL_DATE).date()
INTERIM = ROOT / f"data/interim/istat__{PREFIX}.parquet"
out.to_parquet(INTERIM, index=False)

chk = pd.read_parquet(INTERIM)
num = lambda s: pd.to_numeric(s, errors="coerce")
ATTR = ("DATAFLOW", "OBS_VALUE", "OBS_STATUS", "BASE_PER", "UNIT_MEAS", "UNIT_MULT")
dims = [c for c in df.columns if c not in ATTR and not c.startswith(("NOTE_", "MOTE_"))]
checks = {
    "rows_source_vs_interim": (n_raw_lines, len(chk)),
    "value_count": (int(num(df["OBS_VALUE"]).notna().sum()), int(num(chk["obs_value"]).notna().sum())),
    "value_sum": (round(float(num(df["OBS_VALUE"]).sum()), 6), round(float(num(chk["obs_value"]).sum()), 6)),
    "unique_key_dupes": (0, int(chk.duplicated([c.lower() for c in dims]).sum())),
    "nonnumeric_values_nonempty": (0, int(((df["OBS_VALUE"] != "") & num(df["OBS_VALUE"]).isna()).sum())),
}
report = {
    "raw_file": RAW.name,
    "rows": len(chk),
    "obs_status_counts": chk["obs_status"].value_counts().to_dict(),
    "dimension_columns": [c.lower() for c in dims],
    "attribute_distinct": {c.lower(): chk[c.lower()].replace("", None).dropna().unique().tolist()[:10] for c in ("UNIT_MEAS", "UNIT_MULT", "BASE_PER") if c.lower() in chk},
    "empty_values": int((df["OBS_VALUE"] == "").sum()),
    "period_range": [chk["time_period"].min(), chk["time_period"].max()],
    "nonempty_columns": [c for c in chk.columns if (chk[c] != "").any()],
    "distinct": {c.lower(): int(df[c].nunique()) for c in dims},
    "checks": {k: {"expected": a, "actual": b, "ok": a == b} for k, (a, b) in checks.items()},
}
(ROOT / f"data/interim/reconciliation__istat_{PREFIX}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(json.dumps(report, ensure_ascii=False, indent=2))
if not all(c["ok"] for c in report["checks"].values()):
    sys.exit("СВЕРКА НЕ СОШЛАСЬ")
