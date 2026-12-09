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
         "nonfin_assets", "employment_type", "search_type"]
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
    f"cast(dl_date as date) as dl_date, cast(value as double) as value, status as status_src from core.{t}" for t in LEGACY)
con.execute(f"create temp table stg as {union}")
key = "md5(" + " || '|' || ".join(f"coalesce(cast({a} as varchar),'')" for a in ATTRS) + ")"
con.execute(f"insert into core.dim_series select distinct {key}, {', '.join(ATTRS)} from stg")
con.execute(f"""insert into core.fact_obs
select {key}, geo, nace_code, classification, period,
  date_trunc(case freq when 'M' then 'month' when 'Q' then 'quarter' else 'year' end, period)::date, period_label, cast(edition as varchar),
  try_cast(substr(cast(edition as varchar), 6) as integer), dl_date, cast(source_updated as varchar), value, status_src,
  case status_src when 'p' then 'provisional' when 'e' then 'estimate' when 'i' then 'estimate'
       when 'u' then 'low_reliability' when '|C' then 'confidential' when 'b' then 'break' when 'c' then 'confidential'
       when null then 'unflagged' else coalesce('other:' || status_src, 'unflagged') end, 1
from stg""")
con.execute("""insert into core.load_log select 1, now(), source, dataset, dl_date, count(*), count(value), sum(value),
  'перенос из старых таблиц фактов' from stg group by source, dataset, dl_date""")

con.execute("""insert into core.dim_period
select 'M', d::date, year(d), quarter(d), month(d), strftime(d, '%Y-%m') from generate_series(date '2022-01-01', date '2027-12-01', interval 1 month) t(d)
union all select 'Q', d::date, year(d), quarter(d), null, year(d) || '-Q' || quarter(d) from generate_series(date '2022-01-01', date '2027-10-01', interval 3 month) t(d)
union all select 'A', d::date, year(d), null, null, cast(year(d) as varchar) from generate_series(date '2022-01-01', date '2027-01-01', interval 1 year) t(d)""")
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
 ("istat", "COE_PROV", None, "Q", "2022-01-01", "2026-04-01", False, "экспорт по провинциям: в этой базе нет, сырьё на Маке; импорт по провинциям не загружен"),
 ("unioncamere", "UCER_PROV_SURVEY", None, "Q", "2022-01-01", "2025-10-01", False, "опрос; лежит отдельной таблицей, в ядро не перенесён"),
 ("bancaditalia", "BDI_ER_TRADE", None, "A", "2022-01-01", "2025-01-01", False, "отраслевой экспорт ER; отдельная таблица, в ядро не перенесён"),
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
      float(con.execute("""select count(*) from (select 1 from core.fact_obs o join core.dim_series s using(series_key) where s.freq='A' and s.source<>'infocamere'
        qualify row_number() over (partition by series_key, geo, nace_code, period_label order by edition_rank desc nulls last)=1)""").fetchone()[0]))
check("наблюдения без периода шкалы", "fact_obs", 0.0, float(con.execute(
    "select count(*) from core.fact_obs o join core.dim_series s using(series_key) left join core.dim_period d on d.freq=s.freq and d.period_start=o.period_start where d.period_start is null").fetchone()[0]))
print("\nПокрытие (чего не хватает):")
for r in con.execute("select dataset, coalesce(search_type,''), freq, expected_periods, missing_periods, in_core from core.v_coverage_summary where missing_periods>0 order by 1").fetchall(): print("  ", r)
print("ИТОГ:", "всё сошлось" if ok else "ЕСТЬ РАСХОЖДЕНИЯ")
sys.exit(0 if ok else 1)
