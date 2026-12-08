"""Загрузка processed/interim Parquet в data/imi.duckdb (пересобирается целиком)."""
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[2]
con = duckdb.connect(str(ROOT / "data/imi.duckdb"))
con.execute("create schema if not exists interim; create schema if not exists core;")
con.execute(f"create or replace table interim.eurostat_sts_inpr_m as select * from read_parquet('{ROOT}/data/interim/eurostat__sts_inpr_m.parquet')")
con.execute(f"create or replace table core.fact_monthly as select * from read_parquet('{ROOT}/data/processed/fact_monthly__eurostat_sts_inpr_m.parquet')")
con.execute(f"create or replace table core.dim_nace_r2 as select * from read_parquet('{ROOT}/data/processed/dim_nace_r2__eurostat_sts_inpr_m.parquet')")
print(con.sql("select count(*) n, count(value) n_val from core.fact_monthly").fetchall())
print(con.sql("""select period_label, value, status from core.fact_monthly
 where nace_code='C' and adjustment='SCA' and period_label in ('2022-01','2023-01','2024-01','2025-01','2026-01','2026-09') order by period""").fetchall())
print(con.sql("select count(*) from core.fact_monthly where nace_code='C' and adjustment='SCA'").fetchall())
print(con.sql("select period_label from core.fact_monthly where nace_code='C' and adjustment='SCA' order by period desc limit 1").fetchall())
