"""ISTAT территориальные счета (TNA1_1/2/5) и занятость по отраслям (OCCTSEC2010_1/2): interim -> processed + сверка.

Важно: в файлах несколько РЕДАКЦИЙ (EDITION = 2025M1/2025M6/2025M12) — все строки сохранены, редакция в колонке `edition`.
Для анализа брать последнюю доступную редакцию по каждому периоду (см. core.v_latest_edition).
Единицы: TNA — млн евро (MEUR) для всех показателей (в источнике UNIT_MEAS заполнено не во всех строках; решение, см. docs);
OCCT — тысячи (персоны / рабочие места / FTE / часы).
Занятость: статус 1->SAL, 2->SELF, 9->EMP (как у Eurostat nama_10r_3empers). Отрасли — классификация A*64 ISTAT (_T, A, BTE, C10T12…).
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/processed"
SETS = {"93_1227_DF_DCCN_TNA1_1": "TNA1_1", "93_1227_DF_DCCN_TNA1_2": "TNA1_2", "93_1227_DF_DCCN_TNA1_5": "TNA1_5",
        "93_379_DF_DCCN_OCCTSEC2010_1": "OCCTSEC2010_1", "93_379_DF_DCCN_OCCTSEC2010_2": "OCCTSEC2010_2"}
cl = json.loads(next((ROOT / "data/raw/istat/codelists").glob("istat_codelists__*.json")).read_text())["tna_occt"]
EURO_IND = {"_T": "TOTAL", "A": "A", "BTE": "B-E", "C": "C", "F": "F", "GTJ": "G-J", "K": "K", "L": "L", "M_N": "M_N", "OTU": "O-U"}
UNIT_OCC = {"FT": "THS_FTE", "HW": "THS_HOURS", "JB": "THS_JOBS", "PS": "THS_PERSONS"}
EMPST = {"1": "SAL", "2": "SELF", "9": "EMP"}
CONST = {"adjustment": {"N"}, "expend_purpose_coicopcofog": {"Z"}, "institutional_sector": {"S1"}}

ok_all = True
for prefix, name in SETS.items():
    df = pd.read_parquet(ROOT / f"data/interim/istat__{prefix}.parquet")
    for c, allowed in CONST.items():
        if c in df: assert set(df[c]) <= allowed, (name, c, set(df[c]))
    assert df["ref_area"].isin(cl["ref_area"]).all() and df["brkdw_industry_nace_rev2"].isin(cl["industry"]).all()
    assert df["edition"].isin(cl["edition"]).all() and df["data_type_aggr"].isin(cl["data_type"]).all()
    assert df["obs_status"].eq("").all() and df["obs_value"].ne("").all()
    value = pd.to_numeric(df["obs_value"], errors="raise")
    is_occ = name.startswith("OCCT")
    proc = pd.DataFrame({
        "source": "istat", "dataset": name, "geo": df["ref_area"], "nace_code": df["brkdw_industry_nace_rev2"],
        "classification": "NACE_R2_A64_ISTAT", "freq": df["freq"],
        "period": pd.to_datetime(df["time_period"] + "-01-01").dt.date, "period_label": df["time_period"],
        "indicator": df["data_type_aggr"],
        "unit": df["data_type_aggr"].map(UNIT_OCC) if is_occ else "MEUR",
        "base_year": pd.array([2020 if v == "L_2020" else pd.NA for v in df.get("valuation", pd.Series("", index=df.index))], dtype="Int64"),
        "adjustment": "NSA", "sex": None, "age": None,
        "emp_status": df["employment_status"].map(EMPST) if is_occ else None, "market": None,
        "edition": df["edition"], "valuation": df["valuation"] if "valuation" in df else None,
        "price_basis": df["price"] if "price" in df else None,
        "nonfin_assets": df["nonfin_assets"] if "nonfin_assets" in df else None,
        "employment_type": df["type_employment"] if "type_employment" in df else None,
        "value": value, "status": None, "dl_date": df["_dl_date"], "source_updated": None,
    })
    proc.to_parquet(OUT / f"fact_annual__istat_{name}.parquet", index=False)
    proc.to_csv(OUT / f"fact_annual__istat_{name}.csv", index=False)
    chk = pd.read_parquet(OUT / f"fact_annual__istat_{name}.parquet")
    key = ["geo", "nace_code", "indicator", "period_label", "edition", "valuation", "price_basis", "nonfin_assets", "employment_type", "emp_status"]
    checks = {
        "rows_interim_vs_processed": (len(df), len(chk)),
        "value_count": (len(df), int(chk["value"].notna().sum())),
        "value_sum": (round(float(value.sum()), 3), round(float(chk["value"].sum()), 3)),
        "unique_key_dupes": (0, int(chk[key].fillna("-").duplicated().sum())),
        "editions_found": (3, chk["edition"].nunique()),
    }
    report = {"rows": len(chk), "periods": sorted(chk["period_label"].unique()), "editions": sorted(chk["edition"].unique()),
              "checks": {k: {"expected": a, "actual": b, "ok": a == b} for k, (a, b) in checks.items()}}
    (OUT / f"reconciliation__istat_{name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    good = all(c["ok"] for c in report["checks"].values())
    print(name, "OK" if good else "СВЕРКА НЕ СОШЛАСЬ", len(chk), {k: v for k, v in report["checks"].items() if not v["ok"]})
    ok_all &= good

pd.DataFrame([{"nace_code": k, "label_en": v, "eurostat_a10_code": EURO_IND.get(k)} for k, v in cl["industry"].items()]).to_parquet(OUT / "dim_industry_istat_a64.parquet", index=False)
pd.DataFrame([{"indicator": k, "label_en": v} for k, v in cl["data_type"].items()]).to_parquet(OUT / "dim_indicator__istat_ACCOUNTS.parquet", index=False)
pd.DataFrame([{"code": k, "label_en": v} for k, v in cl["edition"].items()]).to_parquet(OUT / "dim_edition_istat.parquet", index=False)
geo = pd.DataFrame([{"geo": k, "label_en": v, "nuts2021": {"ITD": "ITH", "ITE": "ITI"}.get(k[:3], k[:3]) + k[3:] if k.startswith("IT") and len(k) >= 4 and k[:3] in ("ITD", "ITE") else None} for k, v in cl["ref_area"].items()])
geo.to_parquet(OUT / "dim_geo_istat__ACCOUNTS.parquet", index=False)
if not ok_all:
    sys.exit(1)
