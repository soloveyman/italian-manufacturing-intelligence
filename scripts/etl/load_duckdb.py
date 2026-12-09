"""Загрузка processed/interim Parquet в data/imi.duckdb (пересобирается целиком)."""
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[2]
(ROOT / "data/imi.duckdb").unlink(missing_ok=True)  # база пересобирается целиком
con = duckdb.connect(str(ROOT / "data/imi.duckdb"))
con.execute("create schema if not exists interim; create schema if not exists core;")
DS = {"monthly": ["sts_inpr_m", "sts_intv_m", "sts_inpp_m"], "quarterly": ["sts_inlb_q"], "annual": ["sbs_r_nuts2021", "lfst_r_lfe2en2", "nama_10r_3empers", "nama_10r_3gva"]}
ALL = [d for v in DS.values() for d in v]
for ds in ALL:
    con.execute(f"create or replace table interim.eurostat_{ds} as select * from read_parquet('{ROOT}/data/interim/eurostat__{ds}.parquet')")
ISTAT = {"monthly": ["istat_INDXPRODIND_1_6", "istat_ORDFATT_9", "istat_ORDFATT_10", "eurostat_prc_hicp_midx", "eurostat_prc_hicp_minr", "istat_NIC_B2015", "istat_NIC_B2025"], "annual": ["istat_COE_REG", "istat_SBSREG_1", "istat_ASIAUE1P_4", "istat_ASIAULP_6", "istat_TNA1_1", "istat_TNA1_2", "istat_TNA1_5", "istat_OCCTSEC2010_1", "istat_OCCTSEC2010_2"], "quarterly": ["istat_COE_REG", "istat_COE_PROV"]}  # файлы processed вида fact_<freq>__<имя>.parquet
for fr, lst in DS.items():
    files = [f"fact_{fr}__eurostat_{ds}.parquet" for ds in lst] + [f"fact_{fr}__{n}.parquet" for n in ISTAT.get(fr, [])]
    con.execute(f"create or replace table core.fact_{fr} as select * replace (cast(market as varchar) as market) from (" + " union all by name ".join(
        f"select * from read_parquet('{ROOT}/data/processed/{f}')" for f in files) + ")")
con.execute("create or replace table core.dim_activity_istat as select activity_code, any_value(level) level, any_value(eurostat_division_code) eurostat_division_code, max(label_en) label_en, case when max(label_en) is null then 'название не загружено' end label_note from (" + " union all ".join(
    f"select * from read_parquet('{ROOT}/data/processed/dim_activity_istat__{n[6:]}.parquet')" for n in ["istat_INDXPRODIND_1_6", "istat_ORDFATT_9", "istat_ORDFATT_10", "istat_SBSREG_1", "istat_ASIAUE1P_4", "istat_ASIAULP_6"]) + ") group by 1")
con.execute(f"""create or replace table core.dim_geo_istat as select distinct * from (
 select * from read_parquet('{ROOT}/data/processed/dim_geo_istat__COE_REG.parquet')
 union all select * from read_parquet('{ROOT}/data/processed/dim_geo_istat__ASIA.parquet')
 union all select * from read_parquet('{ROOT}/data/processed/dim_geo_istat__COE_PROV.parquet'))""")
con.execute(f"""create or replace table core.dim_geo_istat as select geo, any_value(label_en) label_en, max(nuts2021) nuts2021, max(parent_geo) parent_geo from (
 select geo, label_en, nuts2021, parent_geo from core.dim_geo_istat
 union all select geo, label_en, nuts2021, null from read_parquet('{ROOT}/data/processed/dim_geo_istat__ACCOUNTS.parquet')) group by geo""")
for t, f in (("dim_industry_istat_a64", "dim_industry_istat_a64"), ("dim_edition_istat", "dim_edition_istat")):
    con.execute(f"create or replace table core.{t} as select * from read_parquet('{ROOT}/data/processed/{f}.parquet')")
con.execute("""create or replace view core.v_latest_edition as
select * exclude (rn) from (select *, row_number() over (partition by dataset, geo, nace_code, indicator, period_label, unit, valuation, price_basis, nonfin_assets, employment_type, emp_status, size_class, legal_form, with_employees, sex, age
   order by try_cast(substr(edition, 6) as int) desc nulls last) rn from core.fact_annual) where rn = 1""")
con.execute(f"create or replace table core.dim_legal_form_istat as select * from read_parquet('{ROOT}/data/processed/dim_legal_form_istat.parquet')")
con.execute(f"create or replace table core.dim_size_class_istat as select * from read_parquet('{ROOT}/data/processed/dim_size_class_istat.parquet')")
con.execute(f"create or replace table core.dim_section_istat as select * from read_parquet('{ROOT}/data/processed/dim_section_istat__COE_REG.parquet')")
import glob
for f in sorted(glob.glob(str(ROOT / "data/interim/istat__*.parquet"))):
    n = Path(f).stem.replace("istat__", "")
    con.execute(f"create or replace table interim.istat_{n} as select * from read_parquet('{f}')")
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
print("cross-check turnover ISTAT (T, SCA) vs Eurostat NETTUR, C:", con.sql("""
select count(*), round(max(abs(i.value-e.value)),2), round(avg(abs(i.value-e.value)),3)
from core.fact_monthly i join core.fact_monthly e on i.period=e.period and i.adjustment=e.adjustment
where i.dataset='ORDFATT_9' and i.market='T' and i.indicator='IND_TURN_21' and i.nace_code='C' and e.dataset='sts_intv_m' and e.nace_code='C' and i.adjustment='SCA'""").fetchall())
print("cross-check SBSREG (ER, C-divisions, 2022-23) vs Eurostat sbs_r_nuts2021:", con.sql("""
with i as (select a.eurostat_division_code nace, f.period_label p, f.indicator ind, f.value v from core.fact_annual f join core.dim_activity_istat a on a.activity_code=f.nace_code
           where f.dataset='SBSREG_1' and f.geo='ITD5' and a.eurostat_division_code like 'C%' and f.value is not null),
e as (select nace_code nace, period_label p, indicator ind, value v from core.fact_annual where dataset='sbs_r_nuts2021' and geo='ITH5' and value is not null)
select i.ind, count(*) n, round(max(abs(i.v-(case i.ind when '13320' then e.v*1000 else e.v end))/nullif(i.v,0)),4) max_rel_diff
from i join e on i.nace=e.nace and i.p=e.p and e.ind = case i.ind when '11210' then 'LOC_NR' when '16110' then 'EMP_LOC_NR' when '13320' then 'WAGE_LOC_MEUR' end
group by 1 order by 1""").fetchall())
print("cross-check TNA1_1 B1G (V, latest edition) vs Eurostat nama_10r_3gva CP_MEUR (C, ER+prov):", con.sql("""
select count(*) n, round(max(abs(i.value-e.value)),2) max_abs, round(max(abs(i.value-e.value)/e.value),5) max_rel
from core.v_latest_edition i join core.dim_geo_istat g on g.geo=i.geo join core.fact_annual e on e.dataset='nama_10r_3gva' and e.geo=g.nuts2021 and e.nace_code=i.nace_code and e.period_label=i.period_label and e.unit='CP_MEUR'
where i.dataset='TNA1_1' and i.valuation='V' and i.indicator='B1G_B_W2_S1' and i.nace_code='C' and e.value is not null""").fetchall())
print("cross-check OCCT_2 PS total vs Eurostat nama_10r_3empers EMP (C):", con.sql("""
select count(*) n, round(max(abs(i.value-e.value)),3) max_abs
from core.v_latest_edition i join core.dim_geo_istat g on g.geo=i.geo join core.fact_annual e on e.dataset='nama_10r_3empers' and e.geo=g.nuts2021 and e.nace_code=i.nace_code and e.period_label=i.period_label and e.emp_status=i.emp_status
where i.dataset='OCCTSEC2010_2' and i.indicator='PS' and i.nace_code='C' and e.value is not null""").fetchall())
import glob as _g
con.execute("create or replace table core.dim_indicator_istat as select distinct * from (" + " union all ".join(
    f"select '{Path(f).stem.split('__')[1]}' as source_file, indicator, label_en from read_parquet('{f}')" for f in sorted(_g.glob(str(ROOT / "data/processed/dim_indicator__istat_*.parquet")))) + ")")
print("geo dim dupes:", con.sql("select count(*)-count(distinct geo) from core.dim_geo_istat").fetchall())
print("cross-check ASIA local units/employed (ER, C divisions, total size) vs SBSREG:", con.sql("""
with a as (select nace_code n, period_label p, indicator ind, value v from core.fact_annual where dataset='ASIAULP_6' and geo='ITD5' and size_class='TOTAL' and value is not null),
s as (select nace_code n, period_label p, indicator ind, value v from core.fact_annual where dataset='SBSREG_1' and geo='ITD5' and value is not null)
select a.ind, a.p, count(*) n, round(avg(abs(a.v-s.v)/nullif(s.v,0)),4) mean_rel, round(max(abs(a.v-s.v)/nullif(s.v,0)),4) max_rel
from a join s on a.n=s.n and a.p=s.p and s.ind=case a.ind when 'LU' then '11210' else '16110' end where a.n in ('C') or (length(a.n)=2 and a.n between '10' and '33')
group by 1,2 order by 1,2""").fetchall())
print("activity dim:", con.sql("select count(*), count(distinct activity_code), count(label_en) from core.dim_activity_istat").fetchall(), "conflicting level/division:", con.sql("""select count(*) from (select activity_code from (select activity_code, level, eurostat_division_code from (select * from read_parquet('%s/data/processed/dim_activity_istat__ASIAULP_6.parquet') union select * from read_parquet('%s/data/processed/dim_activity_istat__SBSREG_1.parquet')) ) group by 1 having count(distinct level||coalesce(eurostat_division_code,''))>1)""" % (ROOT, ROOT)).fetchall())
print("by adjustment:", con.sql("select adjustment,count(*) from core.fact_monthly where dataset='INDXPRODIND_1_6' group by 1").fetchall())

# --- Movimprese (InfoCamere): отдельная таблица (свои измерения: регион, форма собственности, тип поиска), не смешиваем с общими фактами ---
con.execute(f"create or replace table interim.movimprese as select * from read_parquet('{ROOT}/data/interim/movimprese__all.parquet')")
con.execute(f"""create or replace table core.fact_movimprese as
 select * from read_parquet('{ROOT}/data/processed/fact_quarterly__infocamere_MOVIMPRESE.parquet')
 union all by name select * from read_parquet('{ROOT}/data/processed/fact_annual__infocamere_MOVIMPRESE.parquet')""")
for n in ("dim_division_infocamere", "dim_geo_infocamere", "dim_legal_form_infocamere"):
    con.execute(f"create or replace table core.{n}_movimprese as select * from read_parquet('{ROOT}/data/processed/{n}__MOVIMPRESE.parquet')")
print("movimprese:", con.sql("select count(*), count(distinct period_label), count(distinct geo), sum(case when indicator='balance' then value end) from core.fact_movimprese").fetchall(),
      "interim rows:", con.sql("select count(*) from interim.movimprese").fetchall(),
      "provinces without ISTAT code:", con.sql("select count(*) from core.dim_geo_infocamere_movimprese where geo_istat is null").fetchall(),
      "ER 2026-Q3 active (Totale imprese, все секции):", con.sql("select sum(value) from core.fact_movimprese where region='EMILIA ROMAGNA' and period_label='2026-Q3' and indicator='active' and search_type='Totale imprese'").fetchall())

# --- пометки качества (после сборки всех фактов): uv run python scripts/etl/apply_quality_flags.py

# --- цены и оборот в реальных ценах (D58): справочники, затем представления из sql/real_prices.sql ---
for ds in ("prc_hicp_midx", "prc_hicp_minr"):
    con.execute(f"create or replace table interim.eurostat_{ds} as select * from read_parquet('{ROOT}/data/interim/eurostat__{ds}.parquet')")
con.execute(f"create or replace table core.dim_price_index as select * from read_parquet('{ROOT}/data/processed/dim_price_index.parquet')")
con.execute(f"create or replace table core.price_splice as select * from read_parquet('{ROOT}/data/processed/dim_price_splice__NIC.parquet')")
con.execute((ROOT / "sql/real_prices.sql").read_text())
print("цены (месячные ряды, строк / значений):", con.sql("select dataset, count(*), count(value), min(period_label), max(period_label) from core.fact_monthly where dataset in ('sts_inpp_m','prc_hicp_midx','prc_hicp_minr','NIC_B2015','NIC_B2025') group by 1 order by 1").fetchall())
print("реальный оборот, годовой (строк по статусу дефлятора):", con.sql("select deflator_status, count(*) from core.v_turnover_real_annual group by 1").fetchall())
print("реальный оборот, месячный (строк / с объёмным индексом ISTAT):", con.sql("select count(*), count(turnover_index_volume_istat) from core.v_turnover_index_real_monthly").fetchall())
