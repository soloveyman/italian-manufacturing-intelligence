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
    search_type varchar               -- Movimprese: Totale imprese / Artigiane
);
create table if not exists core.fact_obs (
    series_key varchar not null,
    geo varchar, nace_code varchar,
    classification varchar,           -- NACE_R2 / ATECO_2007 / ATECO_2025 (меняется по времени)
    period date not null, period_label varchar,
    edition varchar,                  -- метка редакции источника (если есть)
    edition_rank integer,             -- порядок редакций: больше = новее
    dl_date date,                     -- дата выгрузки
    source_updated varchar,
    value double,                     -- пусто = значения нет (см. value_status)
    status_src varchar,               -- флаг источника как есть
    value_status varchar,             -- provisional | estimate | low_reliability | confidential | unflagged | final
    load_id integer
);
create table if not exists core.load_log (
    load_id integer, loaded_at timestamp, source varchar, dataset varchar, dl_date date,
    n_rows bigint, n_values bigint, sum_value double, note varchar);
create table if not exists core.check_log (
    run_at timestamp, check_name varchar, scope varchar, expected double, actual double, passed boolean);
