-- Общее ядро наблюдений (этап 6). Новые данные добавляются строками, схема не меняется.
-- dim_series: постоянные свойства ряда. fact_obs: одно наблюдение = ряд + территория + отрасль + период + редакция.
create table if not exists core.dim_series (
    series_key varchar primary key,   -- md5 от свойств ниже (стабильный при пересборке)
    source varchar, dataset varchar, indicator varchar, unit varchar,
    adjustment varchar,               -- NSA / CA / SCA
    base_year integer,                -- база индекса (2021=100), если есть
    freq varchar,                     -- M / Q / A
    market varchar, sex varchar, age varchar, emp_status varchar, size_class varchar,
    legal_form varchar, with_employees varchar, valuation varchar, price_basis varchar,
    nonfin_assets varchar, employment_type varchar,
    search_type varchar,              -- Movimprese: Totale imprese / Artigiane
    series_detail varchar             -- прочие различия рядов текстом (опрос Unioncamere, таблицы Банки Италии)
);
create table if not exists core.fact_obs (
    series_key varchar not null,
    geo varchar, nace_code varchar,
    classification varchar,           -- NACE_R2 / ATECO_2007 / ATECO_2025 (меняется по времени)
    period date not null,             -- как в источнике (у Movimprese конец периода)
    period_start date,                -- единая шкала: первый день месяца/квартала/года
    period_label varchar,
    edition varchar,                  -- метка редакции источника (если есть)
    edition_rank integer,             -- порядок редакций: больше = новее
    dl_date date,                     -- дата выгрузки
    source_updated varchar,
    value double,                     -- пусто = значения нет (см. value_status)
    status_src varchar,               -- флаг источника как есть
    value_status varchar,             -- provisional | estimate | low_reliability | confidential | outlier | unflagged | final
    load_id integer
);
create table if not exists core.load_log (
    load_id integer, loaded_at timestamp, source varchar, dataset varchar, dl_date date,
    n_rows bigint, n_values bigint, sum_value double, note varchar);
create table if not exists core.check_log (
    run_at timestamp, check_name varchar, scope varchar, expected double, actual double, passed boolean);

-- Единая шкала периодов (месяц / квартал / год), общая для всех источников.
create table if not exists core.dim_period (
    freq varchar, period_start date, year integer, quarter integer, month integer, label varchar,
    primary key (freq, period_start));
-- Что ожидается в базе. Строка = набор + частота + окно периодов. Пополнять при появлении источников.
create table if not exists core.coverage_plan (
    source varchar, dataset varchar, search_type varchar, freq varchar,
    expected_from date, expected_to date, in_core boolean, note varchar);
-- Каких периодов нет (по набору целиком: период считается присутствующим, если есть хоть одно наблюдение).
create or replace view core.v_coverage_gaps as
with present as (
  select distinct s.source, s.dataset, coalesce(s.search_type,'') st, s.freq, o.period_start
  from core.fact_obs o join core.dim_series s using(series_key))
select p.source, p.dataset, p.search_type, p.freq, d.label as missing_period, d.period_start, p.expected_from, p.in_core, p.note
from core.coverage_plan p
join core.dim_period d on d.freq = p.freq and d.period_start between p.expected_from and p.expected_to
left join present x on x.source=p.source and x.dataset=p.dataset and x.st=coalesce(p.search_type,'')
  and x.freq=p.freq and x.period_start=d.period_start
where x.period_start is null;
-- Сводка покрытия по набору.
create or replace view core.v_coverage_summary as
select p.source, p.dataset, p.search_type, p.freq, p.expected_from, p.expected_to,
  (select count(*) from core.dim_period d where d.freq=p.freq and d.period_start between p.expected_from and p.expected_to) as expected_periods,
  (select count(*) from core.v_coverage_gaps g where g.source=p.source and g.dataset=p.dataset
     and coalesce(g.search_type,'')=coalesce(p.search_type,'') and g.freq=p.freq and g.expected_from=p.expected_from) as missing_periods,
  p.in_core, p.note from core.coverage_plan p;
