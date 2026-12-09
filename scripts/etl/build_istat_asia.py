"""ISTAT ASIA по Эмилии-Романье и провинциям (предприятия и локальные единицы): interim -> processed + сверка.

Запуск: uv run python scripts/etl/build_istat_asia.py   (обрабатывает оба набора)
Новые колонки схемы: size_class, legal_form, with_employees (признак «есть наёмные», 0/1/9=всего). Y_CRAFTMEN везде '9' (всего) — остаётся в interim.
Значения — штуки / среднегодовое число занятых (дробные).
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SETS = {"183_277_DF_DICA_ASIAUE1P_4": "ASIAUE1P_4", "183_285_DF_DICA_ASIAULP_6": "ASIAULP_6"}
allcl = json.loads(next((ROOT / "data/raw/istat/codelists").glob("istat_codelists__*.json")).read_text())
cl, ateco = allcl["asia"], allcl["ateco_2007"]
OUT = ROOT / "data/processed"

def level(c):
    if c.startswith("00"): return "grouping"
    if c.isalpha(): return "section"
    return {2: "division", 3: "group", 4: "class"}[len(c)]
def eurostat_div(c):
    if not c.isdigit() or c.startswith("00"): return None
    d = c[:2]
    return ("C" + d) if "10" <= d <= "33" else (("B" + d) if d in ("05", "06", "07", "08", "09") else ("D" + d if d == "35" else d))

ok_all = True
for prefix, name in SETS.items():
    df = pd.read_parquet(ROOT / f"data/interim/istat__{prefix}.parquet")
    assert df["data_type"].isin(cl["data_type"]).all() and df["ref_area"].isin(cl["ref_area"]).all()
    assert df["pers_empl_size_class"].isin(cl["size_class"]).all()
    if "legal_form" in df: assert df["legal_form"].isin(cl["legal_form"]).all()
    assert df["obs_status"].eq("").all()
    value = pd.to_numeric(df["obs_value"].replace("", None), errors="raise")
    proc = pd.DataFrame({
        "source": "istat", "dataset": name, "geo": df["ref_area"], "nace_code": df["econ_activity_nace_2007"],
        "classification": "ATECO_2007_ISTAT", "freq": df["freq"],
        "period": pd.to_datetime(df["time_period"] + "-01-01").dt.date, "period_label": df["time_period"],
        "indicator": df["data_type"], "unit": df["data_type"].map(lambda t: "COUNT" if t in ("AENTN", "LU") else "PERSONS_AVG"),
        "base_year": pd.array([pd.NA] * len(df), dtype="Int64"), "adjustment": None, "sex": None, "age": None, "emp_status": None, "market": None,
        "size_class": df["pers_empl_size_class"],
        "legal_form": df["legal_form"] if "legal_form" in df else None,
        "with_employees": df["y_enter_with_employees"] if "y_enter_with_employees" in df else None,
        "value": value, "status": None, "dl_date": df["_dl_date"], "source_updated": None,
    })
    proc.to_parquet(OUT / f"fact_annual__istat_{name}.parquet", index=False)
    proc.to_csv(OUT / f"fact_annual__istat_{name}.csv", index=False)
    dim = pd.DataFrame({"activity_code": sorted(df["econ_activity_nace_2007"].unique())})
    dim["level"] = dim["activity_code"].map(level)
    dim["eurostat_division_code"] = dim["activity_code"].map(eurostat_div)
    dim["label_en"] = dim["activity_code"].map(lambda c: ateco.get(c))
    dim["label_note"] = dim["label_en"].map(lambda x: None if x else "название не загружено")
    dim.to_parquet(OUT / f"dim_activity_istat__{name}.parquet", index=False)

    chk = pd.read_parquet(OUT / f"fact_annual__istat_{name}.parquet")
    key = ["geo", "nace_code", "indicator", "period_label", "size_class", "legal_form", "with_employees"]
    mfg = dim[(dim.level == "division") & dim.eurostat_division_code.str.startswith("C", na=False)]
    checks = {
        "rows_interim_vs_processed": (len(df), len(chk)),
        "value_count": (int((df["obs_value"] != "").sum()), int(chk["value"].notna().sum())),
        "value_sum": (round(float(value.sum()), 2), round(float(chk["value"].sum()), 2)),
        "unique_key_dupes": (0, int(chk[key].fillna("-").duplicated().sum())),
        "manufacturing_divisions_labelled": (0, int(mfg["label_en"].isna().sum())),
    }
    report = {"rows": len(chk), "period_range": [chk["period_label"].min(), chk["period_label"].max()],
              "checks": {k: {"expected": a, "actual": b, "ok": a == b} for k, (a, b) in checks.items()}}
    (OUT / f"reconciliation__istat_{name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    good = all(c["ok"] for c in report["checks"].values())
    print(name, "OK" if good else "СВЕРКА НЕ СОШЛАСЬ", len(chk), {k: v for k, v in report["checks"].items() if not v["ok"]})
    ok_all &= good
pd.DataFrame([{"indicator": k, "label_en": v} for k, v in cl["data_type"].items()]).to_parquet(OUT / "dim_indicator__istat_ASIA.parquet", index=False)
pd.DataFrame([{"geo": k, "label_en": v, "nuts2021": k.replace("ITD", "ITH", 1), "parent_geo": None if k == "ITD5" else "ITD5"} for k, v in cl["ref_area"].items()]).to_parquet(OUT / "dim_geo_istat__ASIA.parquet", index=False)
pd.DataFrame([{"code": k, "label": v} for k, v in cl["legal_form"].items()]).to_parquet(OUT / "dim_legal_form_istat.parquet", index=False)
pd.DataFrame([{"code": k, "label": v} for k, v in cl["size_class"].items()]).to_parquet(OUT / "dim_size_class_istat.parquet", index=False)
if not ok_all:
    sys.exit(1)
