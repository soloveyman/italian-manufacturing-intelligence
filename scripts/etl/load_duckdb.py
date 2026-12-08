"""Загрузка processed/interim Parquet в data/imi.duckdb (пересобирается целиком)."""
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[2]
con = duckdb.connect(str(ROOT / "data/imi.duckdb"))
con.execute("create schema if not exists interim; create schema if not exists core;")
DS = {"monthly": ["sts_inpr_m", "sts_intv_m"], "quarterly": ["sts_inlb_q"]}
ALL = [d for v in DS.values() for d in v]
for ds in ALL:
    con.execute(f"create or replace table interim.eurostat_{ds} as select * from read_parquet('{ROOT}/data/interim/eurostat__{ds}.parquet')")
for fr, lst in DS.items():
    con.execute(f"create or replace table core.fact_{fr} as " + " union all ".join(
        f"select * from read_parquet('{ROOT}/data/processed/fact_{fr}__eurostat_{ds}.parquet')" for ds in lst))
con.execute("create or replace table core.dim_nace_r2 as select distinct * from (" + " union all ".join(
    f"select * from read_parquet('{ROOT}/data/processed/dim_nace_r2__eurostat_{ds}.parquet')" for ds in ALL) + ")")
for fr in DS:
    print(fr, con.sql(f"select dataset, count(*) n, count(value) n_val, min(period_label), max(period_label) from core.fact_{fr} group by 1").fetchall())
print("dim dupes:", con.sql("select count(*) - count(distinct nace_code) from core.dim_nace_r2").fetchall())
print(con.sql("""select period_label, value, status from core.fact_monthly
 where nace_code='C' and adjustment='SCA' and period_label in ('2022-01','2023-01','2024-01','2025-01','2026-01','2026-09') order by period""").fetchall())
print(con.sql("select count(*) from core.fact_monthly where nace_code='C' and adjustment='SCA'").fetchall())
print(con.sql("select period_label from core.fact_monthly where nace_code='C' and adjustment='SCA' order by period desc limit 1").fetchall())
