"""Movimprese (InfoCamere): демография предприятий по провинциям/секторам ATECO, кварталы 2022-Q1…2026-Q3 + 2025 год.

raw (CSV с «;», UTF-8 BOM) -> interim (Parquet, без потерь, как в источнике + имя файла) -> processed (длинный формат).
Показатели: registered (Registrate), active (Attive), registrations (Iscrizioni), cessations (Cessazioni non d'ufficio), balance (Saldo).
Версия ATECO: до 2025-Q4 включительно ATECO 2007, с 2026-Q1 ATECO 2025 (InfoCamere предупреждает о разрыве).
Сверка: строки, суммы по каждому показателю, дубли ключа, Saldo = Iscrizioni − Cessazioni, число файлов и периодов. Расхождение → код выхода ≠ 0.
"""
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data/raw/movimprese"
NUM = {"Registrate": "registered", "Attive": "active", "Iscrizioni": "registrations", "Cessazioni non d ufficio": "cessations", "Saldo": "balance"}
KEY = ["Anno", "Trimestre", "Divisione", "Regione", "Provincia", "Forma giuridica", "Tipo ricerca"]
UNIT = {"registered": "enterprises", "active": "enterprises", "registrations": "enterprises", "cessations": "enterprises", "balance": "enterprises"}

files = sorted(RAW.glob("movimprese__*.csv"))
assert files, "нет файлов Movimprese"
frames, raw_sums, raw_rows = [], {c: 0 for c in NUM}, 0
for f in files:
    d = pd.read_csv(f, sep=";", encoding="utf-8-sig", dtype=str, keep_default_na=False)
    assert list(d.columns[:8]) == ["Anno", "Trimestre", "Settore", "Divisione", "Regione", "Provincia", "Forma giuridica", "Tipo ricerca"], f.name
    for c in NUM:
        d[c] = pd.to_numeric(d[c], errors="raise").astype("int64")
        raw_sums[c] += int(d[c].sum())
    raw_rows += len(d)
    d["source_file"] = f.name
    frames.append(d)
df = pd.concat(frames, ignore_index=True)
OUT_I, OUT_P = ROOT / "data/interim", ROOT / "data/processed"
df.to_parquet(OUT_I / "movimprese__all.parquet", index=False)

df["year"] = df["Anno"].astype(int)
df["q"] = df["Trimestre"].astype(int)
df["freq"] = df["q"].map(lambda q: "A" if q == 0 else "Q")
df["period_label"] = df.apply(lambda r: str(r["year"]) if r["q"] == 0 else f"{r['year']}-Q{r['q']}", axis=1)
df["period"] = df.apply(lambda r: pd.Timestamp(r["year"], 12, 31).date() if r["q"] == 0 else (pd.Period(f"{r['year']}Q{r['q']}").end_time.normalize().date()), axis=1)
div = df["Divisione"].str.extract(r"^(\S+)\s+(\S+)\s+(.*)$")  # «C 29 Fabbricazione…» -> секция, дивизион, название
df["section_code"], df["division_code"], df["division_label"] = div[0], div[1], div[2]
assert df["section_code"].notna().all() and df["division_code"].notna().all(), "дивизион не разобран"
df["nace_code"] = df["section_code"] + df["division_code"]
df["classification"] = df["year"].map(lambda y: "ATECO_2007" if y < 2026 else "ATECO_2025")
base = df[["source_file", "year", "q", "freq", "period", "period_label", "classification", "nace_code", "Regione", "Provincia", "Forma giuridica", "Tipo ricerca"] + list(NUM)]
long = base.melt(id_vars=[c for c in base.columns if c not in NUM], value_vars=list(NUM), var_name="ind_src", value_name="value")
long["indicator"] = long["ind_src"].map(NUM)
fact = pd.DataFrame({
    "source": "infocamere", "dataset": "MOVIMPRESE", "geo": long["Provincia"], "region": long["Regione"], "nace_code": long["nace_code"],
    "classification": long["classification"], "freq": long["freq"], "period": long["period"], "period_label": long["period_label"],
    "indicator": long["indicator"], "unit": long["indicator"].map(UNIT), "legal_form": long["Forma giuridica"],
    "search_type": long["Tipo ricerca"], "value": long["value"], "status": None, "dl_date": "2026-12-09", "source_updated": None})
for fr, name in (("A", "annual"), ("Q", "quarterly")):
    part = fact[fact["freq"] == fr]
    part.to_parquet(OUT_P / f"fact_{name}__infocamere_MOVIMPRESE.parquet", index=False)
    # CSV не пишем: квартальный CSV ~400 МБ, источник истины — Parquet
dim = df[["section_code", "division_code", "nace_code", "division_label", "classification"]].drop_duplicates().sort_values(["classification", "nace_code"])
dim.to_parquet(OUT_P / "dim_division_infocamere__MOVIMPRESE.parquet", index=False)
# коды ISTAT (NUTS 2016) для провинций берём из JSON-stat провинциального экспорта (он содержит названия и коды), сопоставление по нормализованному имени + явные алиасы
import unicodedata
norm = lambda x: re.sub(r"[^A-Z]", "", unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().upper())
labels = json.loads(next((ROOT / "data/raw/istat").glob("COE_PROV__QEV__*.json")).read_text())["dimension"]["REF_AREA"]["category"]["label"]
istat = {norm(v): k for k, v in labels.items() if len(k) == 5 and k != "ITC20"}
ALIAS = {"FORLICESENA": "ITD58", "REGGIOEMILIA": "ITD53", "MONZAEBRIANZA": "IT108", "VERBANIA": "ITC14", "BOLZANO": "ITD10", "AOSTA": "ITC20"}
geo = df[["Regione", "Provincia"]].drop_duplicates().sort_values(["Regione", "Provincia"]).rename(columns={"Regione": "region", "Provincia": "province"})
geo["geo_istat"] = geo["province"].map(lambda x: ALIAS.get(norm(x)) or istat.get(norm(x)))
geo["nuts2021"] = geo["geo_istat"].map(lambda c: None if c is None else {"ITD": "ITH", "ITE": "ITI"}.get(c[:3], c[:3]) + c[3:])
unmatched = geo[geo["geo_istat"].isna()]["province"].tolist()
geo.to_parquet(OUT_P / "dim_geo_infocamere__MOVIMPRESE.parquet", index=False)
df[["Forma giuridica"]].drop_duplicates().rename(columns={"Forma giuridica": "legal_form"}).to_parquet(OUT_P / "dim_legal_form_infocamere__MOVIMPRESE.parquet", index=False)

chk = pd.concat([pd.read_parquet(OUT_P / f"fact_{n}__infocamere_MOVIMPRESE.parquet") for n in ("annual", "quarterly")])
proc_sums = chk.groupby("indicator")["value"].sum().to_dict()
dupes = int(df.duplicated(KEY).sum())
saldo_bad = int(((df["Iscrizioni"] - df["Cessazioni non d ufficio"]) != df["Saldo"]).sum())
checks = {
    "files": (len(files), df["source_file"].nunique()),
    "rows_raw_vs_interim": (raw_rows, len(df)),
    "rows_interim_x5_vs_processed": (len(df) * 5, len(chk)),
    "unique_key_dupes": (0, dupes),
    "saldo_eq_isc_minus_cess": (0, saldo_bad),
    **{f"sum_{NUM_k}": (raw_sums[src], int(proc_sums[NUM_k])) for src, NUM_k in NUM.items()},
}
report = {"provinces_without_istat_code": unmatched, "rows_interim": len(df), "periods": sorted(df["period_label"].unique()), "provinces": int(df["Provincia"].nunique()),
          "checks": {k: {"expected": a, "actual": b, "ok": a == b} for k, (a, b) in checks.items()}}
(OUT_P / "reconciliation__infocamere_MOVIMPRESE.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(json.dumps(report, ensure_ascii=False, indent=1))
if not all(c["ok"] for c in report["checks"].values()):
    sys.exit("СВЕРКА НЕ СОШЛАСЬ")
