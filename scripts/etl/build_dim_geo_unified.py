"""Единый справочник территорий: ключ = код NUTS 2021 (как у Eurostat, ITH*).

ISTAT использует свои коды ITD*, Movimprese — названия провинций.
Читает core.dim_geo_istat, core.dim_geo_infocamere_movimprese, core.dim_geo и
ищет все геокоды в фактах. Пишет data/processed/dim_geo_unified.parquet и
data/processed/reconciliation__dim_geo_unified.json. Расхождение = ошибка (exit 1).
"""

import json
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
con = duckdb.connect(str(ROOT / "data/imi.duckdb"), read_only=True)

# уровень по длине кода NUTS 2021 (ITH5 = регион, ITH55 = провинция)
base = con.sql("""
    select g.geo as istat_code, g.label_en as name, g.nuts2021 as geo_key,
           g.parent_geo as istat_parent
    from core.dim_geo_istat g
""").df()


def level(k):
    if k in ("IT", "ITZ"):
        return "country" if k == "IT" else "extra"
    if not isinstance(k, str):
        return None
    n = len(k)
    return {3: "macroarea", 4: "region", 5: "province"}.get(n, "other")


# где nuts2021 пуст, код ISTAT совпадает с NUTS (ITC*, ITF*, ITG*, ...)
base["geo_key"] = base["geo_key"].fillna(base["istat_code"])
base.loc[base.istat_code == "ITD", "geo_key"] = (
    "ITH"  # Nord-est: NUTS1 у Eurostat = ITH
)
base["level"] = base["geo_key"].map(level)
base["name"] = base["name"].str.replace("’", "'")
mov = con.sql("select * from core.dim_geo_infocamere_movimprese").df()
mov = mov.rename(
    columns={
        "province": "movimprese_name",
        "geo_istat": "istat_code",
        "region": "movimprese_region",
    }
)
uni = base.merge(
    mov[["istat_code", "movimprese_name", "movimprese_region"]],
    on="istat_code",
    how="left",
)
# пометка: Больцано и Тренто — одновременно регион NUTS2 (ITH1/ITH2) и провинция
# (ITH10/ITH20); ISTAT в COE_REG/SBSREG берёт провинцию как «регион» (ITD10/ITD20)
uni["note"] = None
uni.loc[uni.geo_key.isin(["ITH1", "ITH10", "ITH2", "ITH20"]), "note"] = (
    "Больцано/Тренто: регион и провинция совпадают по территории"
)
uni.loc[uni.geo_key == "ITHA", "note"] = "Трентино-Альто-Адидже = Больцано + Тренто"
uni["in_er"] = uni.geo_key.fillna("").str.startswith("ITH5")
uni = uni[
    [
        "geo_key",
        "istat_code",
        "name",
        "level",
        "istat_parent",
        "movimprese_name",
        "movimprese_region",
        "in_er",
        "note",
    ]
]

# проверки
facts = con.sql("""
  select distinct source, geo from (
    select source, geo from core.fact_monthly union all
    select source, geo from core.fact_quarterly union all
    select source, geo from core.fact_annual) """).df()
known = set(uni.istat_code) | set(uni.geo_key.dropna())
unmapped = facts[~facts.geo.isin(known)]
mov_names = set(con.sql("select distinct geo from core.fact_movimprese").df().geo)
mov_unmapped = sorted(mov_names - set(uni.movimprese_name.dropna()))
dup_key = int(uni.geo_key.dropna().duplicated().sum())
dup_istat = int(uni.istat_code.duplicated().sum())
no_key = uni[uni.geo_key.isna()].istat_code.tolist()
rep = {
    "rows": len(uni),
    "dup_geo_key": dup_key,
    "dup_istat_code": dup_istat,
    "rows_without_geo_key": no_key,
    "fact_geo_unmapped": unmapped.to_dict("records"),
    "movimprese_names_unmapped": mov_unmapped,
    "movimprese_provinces_mapped": int(uni.movimprese_name.notna().sum()),
    "er_provinces": uni[(uni.level == "province") & uni.in_er].geo_key.tolist(),
}
out = ROOT / "data/processed"
out.mkdir(parents=True, exist_ok=True)
uni.to_parquet(out / "dim_geo_unified.parquet", index=False)
(out / "reconciliation__dim_geo_unified.json").write_text(
    json.dumps(rep, ensure_ascii=False, indent=1)
)
print(json.dumps(rep, ensure_ascii=False, indent=1))
bad = dup_key or dup_istat or len(unmapped) or mov_unmapped
sys.exit(1 if bad else 0)
