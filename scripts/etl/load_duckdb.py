"""Загрузка processed/interim Parquet в data/imi.duckdb (пересобирается целиком)."""
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[2]
con = duckdb.connect(str(ROOT / "data/imi.duckdb"))
con.execute("create schema if not exists interim; create schema if not exists core;")
DS = {"monthly": ["sts_inpr_m", "sts_intv_m"], "quarterly": ["sts_inlb_q"], "annual": ["sbs_r_nuts2021", "lfst_r_lfe2en2", "nama_10r_3empers", "nama_10r_3gva"]}
ALL = [d for v in DS.values() for d in v]
for ds in ALL:
    con.execute(f"create or replace table interim.eurostat_{ds} as select * from read_parquet('{ROOT}/data/interim/eurostat__{ds}.parquet')")
for fr, lst in DS.items():
    con.execute(f"create or replace table core.fact_{fr} as " + " union all ".join(
        f"select * from read_parquet('{ROOT}/data/processed/fact_{fr}__eurostat_{ds}.parquet')" for ds in lst))
con.execute("create or replace table core.dim_nace_r2 as select distinct * from (" + " union all ".join(
    f"select * from read_parquet('{ROOT}/data/processed/dim_nace_r2__eurostat_{ds}.parquet')" for ds in ALL) + ")")
con.execute("create or replace table core.dim_indicator as select * from (" + " union all ".join(
    f"select '{ds}' as dataset, * from read_parquet('{ROOT}/data/processed/dim_indicator__eurostat_{ds}.parquet')" for ds in ALL if (ROOT / f"data/processed/dim_indicator__eurostat_{ds}.parquet").exists()) + ")")
con.execute("create or replace table core.dim_geo as select distinct * from (" + " union all ".join(
    f"select * from read_parquet('{ROOT}/data/processed/dim_geo__eurostat_{ds}.parquet')" for ds in ALL) + ")")
for fr in DS:
    print(fr, con.sql(f"select dataset, count(*) n, count(value) n_val, min(period_label), max(period_label) from core.fact_{fr} group by 1").fetchall())
print("dim dupes:", con.sql("select count(*) - count(distinct nace_code) from core.dim_nace_r2").fetchall(), con.sql("select count(*) - count(distinct geo) from core.dim_geo").fetchall())
