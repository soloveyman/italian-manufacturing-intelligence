-- Q4. База предприятий обрабатывающей промышленности (C), Эмилия-Романья против Италии, 2022-Q1 … 2024-Q4.
-- Источник: Movimprese (реестр палат), core.fact_movimprese, ATECO 2007, дивизионы C10…C33.
-- C = сумма дивизионов C10…C33 (итоговой строки C в источнике нет). Строка XImprese (отрасль не указана) в C не входит, её доля показана рядом.
-- «Италия» = 105 провинций; ER = 9 провинций ER. Показатели: active (действующие), registered (зарегистрированные). balance не используется.
-- 2025 и позже не берутся; граница ATECO 2025 с 2026-Q1 в окно не попадает.

CREATE OR REPLACE TEMP VIEW q4_base AS
SELECT CASE WHEN region = 'EMILIA ROMAGNA' THEN 'Эмилия-Романья' ELSE 'Италия (только вне ER)' END AS grp,
       region, geo, nace_code, period_label, left(period_label, 4)::INT AS year, right(period_label, 1)::INT AS quarter,
       indicator, search_type, value
FROM core.fact_movimprese
WHERE classification = 'ATECO_2007' AND freq = 'Q' AND period < DATE '2025-01-01'
  AND indicator IN ('active', 'registered');

-- Территории: ER и Италия целиком (включая ER)
CREATE OR REPLACE TEMP VIEW q4_terr AS
SELECT 'Эмилия-Романья' AS territory, * FROM q4_base WHERE region = 'EMILIA ROMAGNA'
UNION ALL
SELECT 'Италия', * FROM q4_base;

-- Таблица 1: по кварталам
CREATE OR REPLACE TEMP VIEW q4_quarterly AS
WITH t AS (
  SELECT territory, period_label, year, quarter,
         sum(value) FILTER (WHERE search_type = 'Totale imprese' AND indicator = 'active' AND nace_code LIKE 'C%' AND nace_code <> 'XImprese') AS active_firms,
         sum(value) FILTER (WHERE search_type = 'Totale imprese' AND indicator = 'registered' AND nace_code LIKE 'C%' AND nace_code <> 'XImprese') AS registered_firms,
         sum(value) FILTER (WHERE search_type = 'Artigiane' AND indicator = 'active' AND nace_code LIKE 'C%' AND nace_code <> 'XImprese') AS artisan_active_firms,
         sum(value) FILTER (WHERE search_type = 'Totale imprese' AND indicator = 'active' AND nace_code = 'XImprese') AS unclassified_active_firms,
         sum(value) FILTER (WHERE search_type = 'Totale imprese' AND indicator = 'active') AS all_sectors_active_firms
  FROM q4_terr GROUP BY ALL
)
SELECT territory, period_label, year, quarter, active_firms, registered_firms,
       round(active_firms / first_value(active_firms) OVER w * 100, 2) AS active_index_2022q1_100,
       round(registered_firms / first_value(registered_firms) OVER w * 100, 2) AS registered_index_2022q1_100,
       round((active_firms / lag(active_firms, 4) OVER w - 1) * 100, 2) AS active_yoy_pct,
       artisan_active_firms,
       round(artisan_active_firms * 100.0 / active_firms, 2) AS artisan_share_of_active_pct,
       unclassified_active_firms AS unclassified_active_firms_all_sectors,
       round(unclassified_active_firms * 100.0 / all_sectors_active_firms, 3) AS unclassified_share_of_all_sectors_pct
FROM t WINDOW w AS (PARTITION BY territory ORDER BY year, quarter);

-- Таблица 2: дивизионы, действующие, 2022-Q1 → 2024-Q4 и (сопоставимо по сезону) 2022-Q4 → 2024-Q4 (D70)
CREATE OR REPLACE TEMP VIEW q4_divisions AS
WITH d AS (
  SELECT territory, nace_code,
         sum(value) FILTER (WHERE period_label = '2022-Q1') AS active_2022q1,
         sum(value) FILTER (WHERE period_label = '2022-Q4') AS active_2022q4,
         sum(value) FILTER (WHERE period_label = '2024-Q4') AS active_2024q4
  FROM q4_terr WHERE search_type = 'Totale imprese' AND indicator = 'active' AND nace_code <> 'XImprese' AND nace_code LIKE 'C%'
  GROUP BY ALL
)
SELECT d.territory, d.nace_code AS division_code, l.division_label, active_2022q1, active_2024q4,
       active_2024q4 - active_2022q1 AS change_firms,
       round((active_2024q4 / active_2022q1 - 1) * 100, 2) AS change_pct,
       active_2022q4, round((active_2024q4 / active_2022q4 - 1) * 100, 2) AS change_pct_q4_to_q4,
       round(active_2022q1 * 100.0 / sum(active_2022q1) OVER (PARTITION BY d.territory), 2) AS share_of_c_2022q1_pct
FROM d LEFT JOIN core.dim_division_infocamere_movimprese l ON l.nace_code = d.nace_code AND l.classification = 'ATECO_2007';

-- Таблица 3: сверка направления с другими источниками (годовые, 2022-2024). Уровни не сопоставимы между источниками.
CREATE OR REPLACE TEMP VIEW q4_crosscheck AS
WITH r AS (
  SELECT 'Реестр палат (Movimprese), действующие на конец года' AS source, territory, year AS year, active_firms AS value
  FROM q4_quarterly WHERE quarter = 4
  UNION ALL
  SELECT 'ISTAT ASIA, предприятия C', 'Эмилия-Романья', extract(year FROM period)::INT, value
  FROM core.v_latest_edition
  WHERE dataset = 'ASIAUE1P_4' AND indicator = 'AENTN' AND legal_form = 'TOT' AND with_employees = '9'
    AND size_class = 'TOTAL' AND nace_code = 'C' AND geo = 'ITD5' AND period < DATE '2025-01-01'
  UNION ALL
  SELECT 'Eurostat SBS, местные единицы C (не предприятия)', CASE geo WHEN 'ITH5' THEN 'Эмилия-Романья' ELSE 'Италия' END,
         extract(year FROM period)::INT, value
  FROM core.v_latest_edition
  WHERE dataset = 'sbs_r_nuts2021' AND indicator = 'LOC_NR' AND nace_code = 'C' AND geo IN ('IT', 'ITH5') AND period < DATE '2025-01-01'
)
SELECT source, territory, year, value,
       round(value / first_value(value) OVER (PARTITION BY source, territory ORDER BY year) * 100, 2) AS index_2022_100
FROM r;
