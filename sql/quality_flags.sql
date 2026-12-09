-- Пометки качества. Данные не меняются и не удаляются: к каждой строке фактов
-- добавляются признаки. Для анализа фильтровать по ним явно.
--   is_missing           value пуст (причина в missing_reason)
--   missing_reason       confidential (флаг |C) | low_reliability (u) | no_flag (пуст без флага)
--   status_note          estimate (e, i) | provisional (p) | low_reliability (u) | NULL
--   is_preliminary_period период 2025 года и позже: значения могут быть пересмотрены
--   is_classification_break строка Movimprese по ATECO 2025 (с 2026-Q1; до этого ATECO 2007)
create or replace view core.v_fact_flagged as
with u as (
    select 'monthly' as fact_table, source, dataset, geo, nace_code, classification, freq,
           period_label, indicator, value, status from core.fact_monthly
    union all by name
    select 'quarterly', source, dataset, geo, nace_code, classification, freq,
           period_label, indicator, value, status from core.fact_quarterly
    union all by name
    select 'annual', source, dataset, geo, nace_code, classification, freq,
           period_label, indicator, value, status from core.fact_annual
    union all by name
    select 'movimprese', source, dataset, geo, nace_code, classification, freq,
           period_label, indicator, value, status from core.fact_movimprese
)
select u.*,
    cast(left(period_label, 4) as integer) as year,
    value is null as is_missing,
    case when value is not null then null
         when status = '|C' then 'confidential'
         when status = 'u' then 'low_reliability'
         else 'no_flag' end as missing_reason,
    case when status in ('e', 'i') then 'estimate'
         when status = 'p' then 'provisional'
         when status = 'u' then 'low_reliability' end as status_note,
    cast(left(period_label, 4) as integer) >= 2025 as is_preliminary_period,
    classification = 'ATECO_2025' as is_classification_break
from u;
