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
ISTAT = {"monthly": ["istat_INDXPRODIND_1_6"]}  # файлы processed вида fact_<freq>__<имя>.parquet
for fr, lst in DS.items():
    files = [f"fact_{fr}__eurostat_{ds}.parquet" for ds in lst] + [f"fact_{fr}__{n}.parquet" for n in ISTAT.get(fr, [])]
    con.execute(f"create or replace table core.fact_{fr} as " + " union all by name ".join(
        f"select * from read_parquet('{ROOT}/data/processed/{f}')" for f in files))
con.execute(f"create or replace table core.dim_activity_istat as select * from read_parquet('{ROOT}/data/processed/dim_activity_istat__INDXPRODIND_1_6.parquet')")
con.execute(f"create or replace table interim.istat_INDXPRODIND_1_6 as select * from read_parquet('{ROOT}/data/interim/istat__115_333_DF_DCSC_INDXPRODIND_1_6.parquet')")
con.execute("create or replace table core.dim_nace_r2 as select distinct * from (" + " union all ".join(
    f"select * from read_parquet('{ROOT}/data/processed/dim_nace_r2__eurostat_{ds}.parquet')" for ds in ALL) + ")")
con.execute("create or replace table core.dim_indicator as select * from (" + " union all ".join(
    f"select '{ds}' as dataset, * from read_parquet('{ROOT}/data/processed/dim_indicator__eurostat_{ds}.parquet')" for ds in ALL if (ROOT / f"data/processed/dim_indicator__eurostat_{ds}.parquet").exists()) + ")")
con.execute("create or replace table core.dim_geo as select distinct * from (" + " union all ".join(
    f"select * from read_parquet('{ROOT}/data/processed/dim_geo__eurostat_{ds}.parquet')" for ds in ALL) + ")")
for fr in DS:
    print(fr, con.sql(f"select dataset, count(*) n, count(value) n_val, min(period_label), max(period_label) from core.fact_{fr} group by 1").fetchall())
print("dim dupes:", con.sql("select count(*) - count(distinct nace_code) from core.dim_nace_r2").fetchall(), con.sql("select count(*) - count(distinct geo) from core.dim_geo").fetchall())
print("cross-check ISTAT vs Eurostat, C, SCA:", con.sql("""
select count(*) n, round(max(abs(i.value-e.value)),2) max_abs_diff, round(avg(abs(i.value-e.value)),3) mean_abs_diff
from core.fact_monthly i join core.fact_monthly e on i.period=e.period and i.adjustment=e.adjustment
where i.dataset='INDXPRODIND_1_6' and e.dataset='sts_inpr_m' and i.nace_code='C' and e.nace_code='C' and i.adjustment='SCA'""").fetchall())
print("by adjustment:", con.sql("select adjustment,count(*) from core.fact_monthly where dataset='INDXPRODIND_1_6' group by 1").fetchall())
