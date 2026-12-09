"""ISTAT Coeweb: квартальный экспорт по провинциям (COE_PROV QEV), JSON-stat -> processed + сверка.

В файле одна ячейка по отраслям (ALL), только экспорт EV, партнёр WORLD, без поправки (N).
Единица: EUR. Территории: ITTOT, макрозоны, регионы, ripartizioni, провинции и коды-исключения (ITDA, ITNI1 и т.п.).
Строка отсутствует, если источник не дал значения: число пропущенного пишется в сверку.
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
NAME = "COE_PROV"
SRC = next((ROOT / "data/raw/istat").glob("COE_PROV__QEV__ALL__WORLD__dl*.json"))
d = json.loads(SRC.read_text())
dl_date = SRC.stem.rsplit("__dl", 1)[1]
dims, sizes = d["id"], d["size"]
codes = {k: list(d["dimension"][k]["category"]["index"]) for k in dims}
def fix(t):  # в JSON названия в UTF-8, прочитанном как latin-1 («ForlÃ¬» -> «Forlì»)
    try:
        return t.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return t
labels = {k: fix(v) for k, v in d["dimension"]["REF_AREA"]["category"]["label"].items()}
assert all(len(codes[k]) == 1 for k in ("FREQ", "DATA_TYPE", "ADJUSTMENT", "CPA_ATECO2007_COE", "PARTNER_COUNTRY"))
assert codes["DATA_TYPE"] == ["EV"] and codes["ADJUSTMENT"] == ["N"] and codes["CPA_ATECO2007_COE"] == ["ALL"]
vals = d["value"]
if isinstance(vals, list):
    vals = {str(i): v for i, v in enumerate(vals) if v is not None}
areas, times = codes["REF_AREA"], codes["TIME_PERIOD"]
assert dims.index("REF_AREA") < dims.index("TIME_PERIOD") and dims[-1] == "TIME_PERIOD"
rows = []
for pos, v in vals.items():
    pos = int(pos)
    rows.append((areas[(pos // len(times)) % len(areas)], times[pos % len(times)], v))
df = pd.DataFrame(rows, columns=["geo", "period_label", "value"]).sort_values(["geo", "period_label"])
proc = pd.DataFrame({
    "source": "istat", "dataset": NAME, "geo": df["geo"], "nace_code": "ALL", "classification": "ATECO_2007_COE_SECTION",
    "freq": "Q", "period": pd.PeriodIndex(df["period_label"].str.replace("-", ""), freq="Q").to_timestamp().date,
    "period_label": df["period_label"], "indicator": "EV", "unit": "EUR", "base_year": pd.array([pd.NA] * len(df), dtype="Int64"),
    "adjustment": "NSA", "sex": None, "age": None, "emp_status": None, "market": None,
    "value": df["value"].astype(float), "status": None, "dl_date": dl_date, "source_updated": None,
})
OUT = ROOT / "data/processed"
proc.to_parquet(OUT / f"fact_quarterly__istat_{NAME}.parquet", index=False)
proc.to_csv(OUT / f"fact_quarterly__istat_{NAME}.csv", index=False)
parent = {c: p for p, cs in d["dimension"]["REF_AREA"]["category"]["child"].items() for c in cs}
def nuts21(c):
    return {"ITD": "ITH", "ITE": "ITI"}.get(c[:3], c[:3]) + c[3:]
geo = pd.DataFrame([{"geo": k, "label_en": labels[k], "nuts2021": nuts21(k), "parent_geo": parent.get(k)} for k in areas])
geo.to_parquet(OUT / f"dim_geo_istat__{NAME}.parquet", index=False)

chk = pd.read_parquet(OUT / f"fact_quarterly__istat_{NAME}.parquet")
checks = {
    "rows_json_vs_processed": (len(vals), len(chk)),
    "value_sum": (round(float(sum(vals.values())), 2), round(float(chk["value"].sum()), 2)),
    "unique_key_dupes": (0, int(chk.duplicated(["geo", "period_label"]).sum())),
    "geo_all_labelled": (0, int((~chk["geo"].isin(geo["geo"])).sum())),
    "cells_total_vs_rows_plus_missing": (len(areas) * len(times), len(chk) + (len(areas) * len(times) - len(vals))),
}
report = {"rows": len(chk), "missing_cells": len(areas) * len(times) - len(vals), "periods": [times[0], times[-1]],
          "checks": {k: {"expected": a, "actual": b, "ok": a == b} for k, (a, b) in checks.items()}}
(OUT / f"reconciliation__istat_{NAME}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(json.dumps(report, ensure_ascii=False, indent=1))
if not all(c["ok"] for c in report["checks"].values()):
    sys.exit("СВЕРКА НЕ СОШЛАСЬ")
