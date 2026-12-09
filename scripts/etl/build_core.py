"""Строит общее ядро (core.dim_series, core.fact_obs) из текущих таблиц фактов и сверяет суммы.
Запуск после load_duckdb.py: uv run python scripts/etl/build_core.py
Расхождение любой проверки останавливает сборку (ядро не остаётся наполовину собранным)."""
from pathlib import Path
import sys
import duckdb

ROOT = Path(__file__).resolve().parents[2]
con = duckdb.connect(str(ROOT / "data/imi.duckdb"))
con.execute("drop table if exists core.fact_obs; drop table if exists core.dim_series; "
            "drop table if exists core.load_log; drop table if exists core.check_log; "
            "drop table if exists core.dim_period; drop table if exists core.coverage_plan;")
con.execute((ROOT / "sql/core_model.sql").read_text())

LEGACY = ["fact_monthly", "fact_quarterly", "fact_annual", "fact_movimprese"]
ATTRS = ["source", "dataset", "indicator", "unit", "adjustment", "base_year", "freq", "market", "sex", "age",
         "emp_status", "size_class", "legal_form", "with_employees", "valuation", "price_basis",
         "nonfin_assets", "employment_type", "search_type", "series_detail"]
ctx = {}
for t in LEGACY:
    have = {r[0] for r in con.execute(f"describe core.{t}").fetchall()}
    def col(a):
        typ = "integer" if a == "base_year" else "varchar"
        return f"cast({a} as {typ}) as {a}" if a in have else f"cast(null as {typ}) as {a}"
    sel = ", ".join(col(a) for a in ATTRS)
    extra = ", ".join(f"{c} as {c}" if c in have else f"null as {c}" for c in ["edition", "source_updated"])
    ctx[t] = (sel, extra)
union = " union all ".join(
    f"select '{t}' as legacy, {ctx[t][0]}, geo, nace_code, classification, period, period_label, {ctx[t][1]}, "
    f"coalesce(try_strptime(cast(dl_date as varchar), '%Y%m%d')::date, try_cast(dl_date as date)) as dl_date, cast(value as double) as value, status as status_src, "
    f"try_cast(substr(cast({'edition' if 'edition' in ctx[t][1] and t == 'fact_annual' else 'null'} as varchar), 6) as integer) as edition_rank from core.{t}" for t in LEGACY)
con.execute(f"create temp table stg as {union}")

# --- Наборы, которых нет в старых таблицах фактов: добавляются в тот же stg ---
def null_attrs(**given):
    return ", ".join((f"{given[a]} as {a}" if a in given else f"cast(null as {'integer' if a == 'base_year' else 'varchar'}) as {a}") for a in ATTRS)
TAIL = "period, period_label, edition, source_updated, dl_date, value, status_src, edition_rank"
EXTRA = {}  # имя -> (select в схему stg, select для подсчёта в источнике)
PROC = ROOT / "data/processed"
INTERIM = ROOT / "data/interim"
have_ds = {r[0] for r in con.execute("select distinct dataset from stg").fetchall()}
f = PROC / "fact_quarterly__istat_COE_PROV.parquet"
if f.exists() and "COE_PROV" not in have_ds:
    src = f"read_parquet('{f}')"
    EXTRA["COE_PROV"] = (
        f"select 'COE_PROV' as legacy, {null_attrs(source='source', dataset='dataset', indicator='indicator', unit='unit', adjustment='adjustment', freq='freq')}, "
        f"geo, nace_code, classification, period, period_label, cast(null as varchar) as edition, cast(null as varchar) as source_updated, "
        f"strptime(cast(dl_date as varchar), '%Y%m%d')::date as dl_date, cast(value as double) as value, status as status_src, cast(null as integer) as edition_rank from {src}",
        f"select count(*), count(value), coalesce(sum(value),0) from {src}")
for f in sorted(PROC.glob("fact_quarterly__istat_COE_PROV_*.parquet")):  # куски таблицы с сайта (build_istat_coe_paste.py)
    src = f"read_parquet('{f}')"
    EXTRA[f.stem.split("istat_")[1]] = (
        f"select '{f.stem.split('istat_')[1]}' as legacy, {null_attrs(source='source', dataset='dataset', indicator='indicator', unit='unit', adjustment='adjustment', freq='freq')}, "
        f"geo, nace_code, classification, period, period_label, cast(null as varchar) as edition, cast(null as varchar) as source_updated, "
        f"strptime(cast(dl_date as varchar), '%Y%m%d')::date as dl_date, cast(value as double) as value, status as status_src, cast(null as integer) as edition_rank from {src}",
        f"select count(*), count(value), coalesce(sum(value),0) from {src}")
f = PROC / "ucer_prov_survey.parquet"
if f.exists():
    src = f"read_parquet('{f}')"
    det = """"table" || '|' || coalesce(block,'') || '|' || coalesce(sector,'') || '|' || coalesce("column",'') || '|' || coalesce(segment,'') || case when geo_istat is null then '|' || row_label else '' end"""
    attrs = null_attrs(source="'unioncamere'", dataset="'UCER_PROV_SURVEY'", indicator="title", unit="'survey'", freq="'Q'", series_detail=det)
    EXTRA["UCER_PROV_SURVEY"] = (
        f"select 'UCER_PROV_SURVEY' as legacy, {attrs}, geo_istat as geo, cast(null as varchar) as nace_code, cast(null as varchar) as classification, "
        f"make_date(cast(substr(period,1,4) as integer), 3*cast(substr(period,7,1) as integer)-2, 1) as period, period as period_label, "
        f"cast(null as varchar) as edition, cast(null as varchar) as source_updated, cast(null as date) as dl_date, value, nullif(quality_flag,'') as status_src, cast(null as integer) as edition_rank from {src}",
        f"select count(*), count(value), coalesce(sum(value),0) from {src}")
f = INTERIM / "ucer_congiuntura_summary.csv"  # сводная таблица квартала по региону из PDF (extract_ucer_summary.py), D72
if f.exists():
    src = f"read_csv_auto('{f}')"
    attrs = null_attrs(source="'unioncamere'", dataset="'UCER_SUMMARY'", indicator="indicator", unit="'survey'", freq="'Q'", series_detail="segment")
    EXTRA["UCER_SUMMARY"] = (
        f"select 'UCER_SUMMARY' as legacy, {attrs}, 'ITD5' as geo, cast(null as varchar) as nace_code, cast(null as varchar) as classification, "
        f"make_date(cast(substr(quarter,1,4) as integer), 3*cast(substr(quarter,7,1) as integer)-2, 1) as period, quarter as period_label, "
        f"cast(null as varchar) as edition, cast(null as varchar) as source_updated, cast(null as date) as dl_date, cast(value as double) as value, "
        f"case when quarter = '2026-Q1' then 'p' end as status_src, cast(null as integer) as edition_rank from {src}",
        f"select count(*), count(value), coalesce(sum(value),0) from {src}")
f = INTERIM / "bdi_er_trade.csv"
if f.exists():
    src = f"read_csv_auto('{f}')"
    unit = "case metric when 'level_meur' then 'MEUR' else 'PCT' end"
    det = """"table" || '|' || segment || '|' || flow"""
    attrs = null_attrs(source="'bancaditalia'", dataset="'BDI_ER_TRADE'", indicator="metric", unit=unit, freq="'A'", series_detail=det)
    EXTRA["BDI_ER_TRADE"] = (
        f"select 'BDI_ER_TRADE' as legacy, {attrs}, 'ITH5' as geo, cast(null as varchar) as nace_code, cast(null as varchar) as classification, "
        f"make_date(year, 1, 1) as period, cast(year as varchar) as period_label, cast(edition as varchar) as edition, cast(null as varchar) as source_updated, "
        f"cast(null as date) as dl_date, cast(value as double) as value, cast(null as varchar) as status_src, cast(edition as integer) as edition_rank from {src}",
        f"select count(*), count(value), coalesce(sum(value),0) from {src}")
for name, (sel, _) in EXTRA.items():
    con.execute(f"insert into stg {sel}")
    print("добавлен набор:", name)
key = "md5(" + " || '|' || ".join(f"coalesce(cast({a} as varchar),'')" for a in ATTRS) + ")"
con.execute(f"insert into core.dim_series select distinct {key}, {', '.join(ATTRS)} from stg")
con.execute(f"""insert into core.fact_obs
select {key}, geo, nace_code, classification, period,
  date_trunc(case freq when 'M' then 'month' when 'Q' then 'quarter' else 'year' end, period)::date, period_label, cast(edition as varchar),
  edition_rank, dl_date, cast(source_updated as varchar), value, status_src,
  case status_src when 'p' then 'provisional' when 'e' then 'estimate' when 'i' then 'estimate'
       when 'u' then 'low_reliability' when '|C' then 'confidential' when 'b' then 'break' when 'c' then 'confidential' when 'outlier' then 'outlier' when 'affected_by_outlier' then 'outlier'
       when null then 'unflagged' else coalesce('other:' || status_src, 'unflagged') end, 1
from stg""")
con.execute("""insert into core.load_log select 1, now(), source, dataset, dl_date, count(*), count(value), sum(value),
  'перенос из старых таблиц фактов' from stg group by source, dataset, dl_date""")

con.execute("""insert into core.dim_period
select 'M', d::date, year(d), quarter(d), month(d), strftime(d, '%Y-%m') from generate_series(date '2010-01-01', date '2027-12-01', interval 1 month) t(d)
union all select 'Q', d::date, year(d), quarter(d), null, year(d) || '-Q' || quarter(d) from generate_series(date '2010-01-01', date '2027-10-01', interval 3 month) t(d)
union all select 'A', d::date, year(d), null, null, cast(year(d) as varchar) from generate_series(date '2010-01-01', date '2027-01-01', interval 1 year) t(d)""")
D = lambda s: f"date '{s}'"
PLAN = [  # source, dataset, search_type, freq, from, to, in_core, note
 ("eurostat", "sts_inpr_m", None, "M", "2022-01-01", "2026-09-01", True, ""),
 ("eurostat", "sts_intv_m", None, "M", "2022-01-01", "2026-09-01", True, ""),
 ("eurostat", "sts_inlb_q", None, "Q", "2022-01-01", "2026-07-01", True, "окна показателей разные (D28)"),
 ("eurostat", "sbs_r_nuts2021", None, "A", "2022-01-01", "2024-01-01", True, "2024 оценка"),
 ("eurostat", "lfst_r_lfe2en2", None, "A", "2022-01-01", "2025-01-01", True, ""),
 ("eurostat", "nama_10r_3gva", None, "A", "2022-01-01", "2024-01-01", True, "2024 по отраслям почти пусто"),
 ("eurostat", "nama_10r_3empers", None, "A", "2022-01-01", "2024-01-01", True, "2024 по отраслям почти пусто"),
 ("istat", "INDXPRODIND_1_6", None, "M", "2022-01-01", "2026-09-01", True, ""),
 ("istat", "ORDFATT_9", None, "M", "2022-01-01", "2026-09-01", True, ""),
 ("istat", "ORDFATT_10", None, "M", "2022-01-01", "2026-09-01", True, ""),
 ("istat", "COE_REG", None, "Q", "2022-01-01", "2026-04-01", True, "регионы; экспорт и импорт"),
 ("istat", "COE_REG", None, "A", "2022-01-01", "2025-01-01", True, "2025 предварительный, финал ISTAT 11.12.2026"),
 ("istat", "SBSREG_1", None, "A", "2022-01-01", "2023-01-01", True, ""),
 ("istat", "ASIAUE1P_4", None, "A", "2022-01-01", "2024-01-01", True, ""),
 ("istat", "ASIAULP_6", None, "A", "2022-01-01", "2024-01-01", True, ""),
 ("istat", "TNA1_1", None, "A", "2022-01-01", "2024-01-01", True, ""),
 ("istat", "OCCTSEC2010_1", None, "A", "2022-01-01", "2024-01-01", True, ""),
 ("infocamere", "MOVIMPRESE", "Totale imprese", "Q", "2022-01-01", "2026-07-01", True, ""),
 ("infocamere", "MOVIMPRESE", "Artigiane", "Q", "2022-01-01", "2026-07-01", True, "докачка отложена (решение владельца)"),
 ("istat", "COE_PROV", None, "Q", "2022-01-01", "2026-04-01", True, "экспорт «всего» по провинциям; импорт по провинциям не загружен"),
 ("unioncamere", "UCER_PROV_SURVEY", None, "Q", "2022-01-01", "2025-10-01", True, "опрос, доли ответов; 2025-Q4 — отдельный выпуск"),
 ("unioncamere", "UCER_SUMMARY", None, "Q", "2022-01-01", "2026-01-01", True, "сводка квартала по региону из PDF; 2026-Q1 предварительный (D72)"),
 ("eurostat", "sts_inpp_m", None, "M", "2020-01-01", "2026-10-01", True, "цены производителей, дефлятор (D58)"),
 ("eurostat", "prc_hicp_midx", None, "M", "2020-01-01", "2025-12-01", True, "HICP Италия, до 2025-12"),
 ("eurostat", "prc_hicp_minr", None, "M", "2026-01-01", "2026-10-01", True, "HICP Италия, с 2026-01 (ноябрь пока без значения)"),
 ("istat", "NIC_B2015", None, "M", "2020-01-01", "2025-12-01", True, "NIC Италия и ER, база 2015"),
 ("istat", "NIC_B2025", None, "M", "2026-01-01", "2026-11-01", True, "NIC Италия и ER, база 2025; ноябрь предварительный; у ER ноября нет"),
 ("bancaditalia", "BDI_ER_TRADE", None, "A", "2022-01-01", "2025-01-01", True, "отраслевой экспорт ER, ключ целый (D41); в данных есть и годы до 2022, не удалены"),
]
for r in PLAN:
    con.execute("insert into core.coverage_plan values (?,?,?,?,?::date,?::date,?,?)", list(r))

ok = True
def check(name, scope, exp, act):
    global ok
    passed = (exp == act) if not isinstance(exp, float) else abs(exp - act) <= 1e-6 * max(1, abs(exp))
    ok &= passed
    con.execute("insert into core.check_log values (now(), ?, ?, ?, ?, ?)", [name, scope, exp, act, passed])
    print(("OK   " if passed else "FAIL ") + f"{name} [{scope}]: было {exp}, стало {act}")

for t in LEGACY:
    e = con.execute(f"select count(*), count(value), coalesce(sum(value),0) from core.{t}").fetchone()
    a = con.execute("select count(*), count(value), coalesce(sum(value),0) from stg where legacy=?", [t]).fetchone()
    for n, x, y in zip(["строки", "значения", "сумма"], e, a):
        check(n, t + " → stg", float(x), float(y))
for t, (_, q) in EXTRA.items():
    e = con.execute(q).fetchone()
    a = con.execute("select count(*), count(value), coalesce(sum(value),0) from stg where legacy=?", [t]).fetchone()
    for n, x, y in zip(["строки", "значения", "сумма"], e, a):
        check(n, t + " → stg", float(x), float(y))
e = con.execute("select count(*), count(value), coalesce(sum(value),0) from stg").fetchone()
a = con.execute("select count(*), count(value), coalesce(sum(value),0) from core.fact_obs").fetchone()
for n, x, y in zip(["строки", "значения", "сумма"], e, a):
    check(n, "всё → fact_obs", float(x), float(y))
check("дубли ключа", "fact_obs", 0.0, float(con.execute("""select count(*) from (select 1 from core.fact_obs
  group by series_key, geo, nace_code, classification, period, coalesce(edition,''), dl_date having count(*)>1)""").fetchone()[0]))
check("наблюдения без ряда", "fact_obs", 0.0, float(con.execute(
    "select count(*) from core.fact_obs o left join core.dim_series s using(series_key) where s.series_key is null").fetchone()[0]))
check("неизвестные статусы", "fact_obs", 0.0, float(con.execute(
    "select count(*) from core.fact_obs where value_status like 'other:%'").fetchone()[0]))
# последняя редакция: то же число рядов, что у старого представления
check("последняя редакция (годовые)", "fact_obs vs v_latest_edition", float(con.execute("select count(*) from core.v_latest_edition").fetchone()[0]),
      float(con.execute("""select count(*) from (select 1 from core.fact_obs o join core.dim_series s using(series_key) where s.freq='A' and s.source in ('eurostat','istat')
        qualify row_number() over (partition by series_key, geo, nace_code, period_label order by edition_rank desc nulls last)=1)""").fetchone()[0]))
check("наблюдения без периода шкалы", "fact_obs", 0.0, float(con.execute(
    "select count(*) from core.fact_obs o join core.dim_series s using(series_key) left join core.dim_period d on d.freq=s.freq and d.period_start=o.period_start where d.period_start is null").fetchone()[0]))
prov = con.execute("""select count(*) from (
  select p.indicator, p.nace_code, p.period_start, p.v - r.v as d from
   (select s.indicator, o.nace_code, period_start, sum(value) v, count(distinct geo) n from core.fact_obs o join core.dim_series s using(series_key)
     where s.dataset='COE_PROV' and length(geo)=5 and geo like 'ITD5_' group by 1,2,3 having count(distinct geo)=9) p
   join (select s.indicator, o.nace_code, period_start, value v from core.fact_obs o join core.dim_series s using(series_key)
     where s.dataset='COE_PROV' and geo='ITD5') r using(indicator, nace_code, period_start)) where abs(d) > 1""").fetchone()
check("сумма 9 провинций = итог ER (период×показатель×товар с расхождением)", "COE_PROV", 0.0, float(prov[0]))
part = con.execute("""select s.indicator, o.nace_code, count(distinct geo) from core.fact_obs o join core.dim_series s using(series_key)
  where s.dataset='COE_PROV' and length(geo)=5 and geo like 'ITD5_' group by 1,2 having count(distinct geo)<9""").fetchall()
print("INFO провинции ER: ряды с неполным набором провинций (сверка суммы пропущена):", part)

# --- справочник соответствия отраслей Банка Италии и подотраслей CPA (раздел C) ---
con.execute("drop table if exists core.map_industry_bdi")
con.execute("create table core.map_industry_bdi (bdi_label varchar, cpa_code varchar, match varchar, note varchar)")
_MAP = [
 ("Prodotti alimentari, bevande e tabacco", "CA", "exact", ""),
 ("Prodotti tessili e dell’abbigliamento", "CB", "partial", "CB = текстиль+одежда+кожа; у Банка Италии кожа отдельной строкой"),
 ("Pelli, accessori e calzature", "CB", "partial", "см. текстиль"),
 ("Legno e prodotti in legno; carta e stampa", "CC", "exact", ""),
 ("Coke e prodotti petroliferi raffinati", "CD", "exact", ""),
 ("Sostanze e prodotti chimici", "CE", "exact", ""),
 ("Articoli farm., chimico-medicinali e botanici", "CF", "exact", ""),
 ("Gomma, materie plast., minerali non metal.", "CG", "exact", ""),
 ("Metalli di base e prodotti in metallo", "CH", "exact", ""),
 ("Computer, apparecchi elettronici e ottici", "CI", "exact", ""),
 ("Apparecchi elettrici", "CJ", "exact", ""),
 ("Macchinari e apparecchi n.c.a.", "CK", "exact", ""),
 ("Mezzi di trasporto", "CL", "exact", ""),
 ("Prodotti delle altre attività manifatturiere", "CM", "exact", ""),
]
con.executemany("insert into core.map_industry_bdi values (?,?,?,?)", _MAP)
_unm = con.execute("""select distinct split_part(series_detail,'|',2) from core.dim_series
  where dataset='BDI_ER_TRADE' and series_detail like 'sector|%'
  and split_part(series_detail,'|',2) not in (select bdi_label from core.map_industry_bdi)""").fetchall()
print("Отрасли Банка Италии без пары в разделе C (не промышленность или итоги):", sorted(x[0] for x in _unm))
print("\nПокрытие (чего не хватает):")
for r in con.execute("select dataset, coalesce(search_type,''), freq, expected_periods, missing_periods, in_core from core.v_coverage_summary where missing_periods>0 order by 1").fetchall(): print("  ", r)
print("ИТОГ:", "всё сошлось" if ok else "ЕСТЬ РАСХОЖДЕНИЯ")
sys.exit(0 if ok else 1)
