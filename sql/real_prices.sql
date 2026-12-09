-- Цены и оборот в реальных ценах (D58). Запускается в конце load_duckdb.py.
-- Опирается на: core.fact_monthly (sts_inpp_m, prc_hicp_*, NIC_*, ORDFATT_*), core.fact_annual (SBSREG_1),
-- core.v_latest_edition, core.dim_activity_istat, core.dim_geo_istat, core.price_splice, core.dim_price_index.

-- 1. Единая шкала индексов цен, месячная. Исходные ряды не меняются; NIC базы 2015 приводится к базе 2025 здесь.
create or replace view core.v_price_index_monthly as
select 'PPI_IT_NACE' as price_series, f.geo, f.nace_code, f.period, f.value as index_value, '2021=100' as index_base,
       f.dataset as source_dataset, 'native' as method, f.status
from core.fact_monthly f
where f.dataset = 'sts_inpp_m' and f.indicator = 'PRC_PRR' and f.unit = 'I21'
union all
select 'HICP_IT', f.geo, null, f.period, f.value, '2015=100', f.dataset, 'native', f.status
from core.fact_monthly f
where f.dataset in ('prc_hicp_midx', 'prc_hicp_minr') and f.indicator = 'HICP_ALL_ITEMS'
union all
select 'NIC_IT_ER', f.geo, null, f.period,
       case f.dataset when 'NIC_B2015' then f.value / s.coef_computed else f.value end, '2025=100', f.dataset,
       case f.dataset when 'NIC_B2015' then 'rebased: база 2015 / коэффициент склейки' else 'native' end, f.status
from core.fact_monthly f left join core.price_splice s on s.geo = f.geo
where f.dataset in ('NIC_B2015', 'NIC_B2025') and f.indicator = 'NIC_INDEX';

-- 2. Годовые средние индексов цен и пересчёт к 2021=100 (среднее 2021 года = 100). Год считается только при полных 12 месяцах.
create or replace view core.v_price_index_annual as
with a as (
  select price_series, geo, coalesce(nace_code, '') as nace_code, year(period) as year,
         count(index_value) as n_months, avg(index_value) as avg_index
  from core.v_price_index_monthly group by 1, 2, 3, 4)
select a.price_series, a.geo, nullif(a.nace_code, '') as nace_code, a.year, a.n_months,
       case when a.n_months = 12 then a.avg_index end as avg_index,
       case when a.n_months = 12 and b.n_months = 12 then a.avg_index / b.avg_index * 100 end as index_2021_100
from a left join a b on b.price_series = a.price_series and b.geo = a.geo and b.nace_code = a.nace_code and b.year = 2021;

-- 3. Оборот предприятий в постоянных ценах 2021 года, годовой, регионы ISTAT (SBSREG_1, показатель 12110, тыс. евро).
--    Дефлятор 1 (основной): цены производителей Италии по той же отрасли (региональных индексов цен производителей нет —
--    для всех регионов это национальный прокси). Дефлятор 2 (справочный): потребительские цены NIC; региональный есть
--    только для Эмилии-Романьи (ITD5), у остальных регионов не загружен.
--    Отрасли: раздел C и дивизионы C10…C33. Суммы дивизионов не равны разделу C: у них разные дефляторы.
create or replace view core.v_turnover_real_annual as
with t as (
  select f.geo, f.nace_code as nace_istat,
         case when f.nace_code = 'C' then 'C' when a.level = 'division' and a.eurostat_division_code like 'C__' then a.eurostat_division_code end as nace_price,
         cast(f.period_label as integer) as year, f.value as turnover_nominal_keur, f.status as source_status
  from core.v_latest_edition f left join core.dim_activity_istat a on a.activity_code = f.nace_code
  where f.dataset = 'SBSREG_1' and f.indicator = '12110')
select t.geo, g.label_en as geo_label, t.nace_istat, t.nace_price, t.year, t.turnover_nominal_keur, t.source_status,
       p.index_2021_100 as ppi_index_2021_100,
       t.turnover_nominal_keur / (p.index_2021_100 / 100) as turnover_real_ppi_keur_2021,
       'цены производителей, Италия, NACE ' || t.nace_price || case when t.geo = 'IT' then ' (национальный)' else ' (национальный индекс как прокси региона)' end as ppi_applied,
       c.index_2021_100 as cpi_index_2021_100,
       t.turnover_nominal_keur / (c.index_2021_100 / 100) as turnover_real_cpi_keur_2021,
       case when c.index_2021_100 is not null then 'NIC, региональный индекс ' || t.geo end as cpi_applied,
       case when t.nace_price is null then 'нет индекса цен для этой отрасли'
            when p.index_2021_100 is null then 'нет полного года индекса цен (или значение скрыто)' else 'ok' end as deflator_status
from t
left join core.dim_geo_istat g on g.geo = t.geo
left join core.v_price_index_annual p on p.price_series = 'PPI_IT_NACE' and p.geo = 'IT' and p.nace_code = t.nace_price and p.year = t.year
left join core.v_price_index_annual c on c.price_series = 'NIC_IT_ER' and c.geo = t.geo and c.year = t.year
where t.nace_price is not null;

-- 4. Месячный индекс оборота промышленности (ISTAT ORDFATT_9, стоимость, без поправки, внутренний+внешний рынок), пересчитанный
--    в реальные цены делением на индекс цен производителей (оба 2021=100), рядом официальный объёмный индекс ISTAT (ORDFATT_10),
--    где он есть (только C, B-E, B). Разница = различие методики дефлятирования, не ошибка.
create or replace view core.v_turnover_index_real_monthly as
with n as (
  select f.nace_code as nace_istat,
         case when f.nace_code = 'C' then 'C' when f.nace_code = '0020' then 'B-E36'
              when a.level = 'division' and a.eurostat_division_code like 'C__' then a.eurostat_division_code end as nace_price,
         f.period, f.value as turnover_index_nominal
  from core.fact_monthly f left join core.dim_activity_istat a on a.activity_code = f.nace_code
  where f.dataset = 'ORDFATT_9' and f.indicator = 'IND_TURN_21' and f.adjustment = 'NSA' and f.market = 'T' and f.geo = 'IT')
select n.nace_istat, n.nace_price, n.period, n.turnover_index_nominal,
       p.index_value as ppi_index,
       n.turnover_index_nominal / (p.index_value / 100) as turnover_index_real_ppi,
       v.value as turnover_index_volume_istat,
       n.turnover_index_nominal / (p.index_value / 100) - v.value as diff_vs_istat_volume,
       'цены производителей, Италия, NACE ' || n.nace_price || ', 2021=100' as ppi_applied
from n
join core.v_price_index_monthly p on p.price_series = 'PPI_IT_NACE' and p.nace_code = n.nace_price and p.period = n.period
left join core.fact_monthly v on v.dataset = 'ORDFATT_10' and v.indicator = 'IND_DEFLTURN_21' and v.adjustment = 'NSA' and v.market = 'T'
     and v.geo = 'IT' and v.nace_code = n.nace_istat and v.period = n.period
where n.nace_price is not null;
