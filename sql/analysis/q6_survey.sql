-- Q6. Опрос бизнеса (Unioncamere, Эмилия-Романья) против жёстких данных, 2022-Q1 … 2024-Q4.
-- Опрос: «промышленность в узком смысле» (без строительства), все предприятия.
--   survey_prod_yoy_pct       таблица 2, изменение производства к тому же кварталу прошлого года (среднее по ответам, %)
--   survey_prod_balance_pp    таблица 1, доля «рост» минус доля «спад» относительно предыдущего квартала
--   survey_foreign_sales_yoy  таблица 5, иностранный оборот в текущих ценах к тому же кварталу прошлого года (%; в таблице звёздочка у «Totale imprese*»)
-- Жёсткие данные:
--   italy_prod_yoy_pct / italy_prod_qoq_pct  индекс выпуска C Италии (Eurostat, SCA), среднее за квартал
--   er_export_yoy_pct                        экспорт «всего» ER, ISTAT, номинал, к тому же кварталу прошлого года
-- Сдвиг k = 0, 1, 2: значение опроса в квартале t сравнивается с жёсткими данными в квартале t+k. Данные 2025+ не берутся.

CREATE OR REPLACE TEMP VIEW q6_survey AS
SELECT left(period, 4)::INT AS year, right(period, 1)::INT AS quarter,
       max(value) FILTER (WHERE "table" = '2' AND "column" = 'Totale imprese / var.%') AS survey_prod_yoy_pct,
       max(value) FILTER (WHERE "table" = '1' AND "column" = 'Totale imprese / aumento')
         - max(value) FILTER (WHERE "table" = '1' AND "column" = 'Totale imprese / diminuzione') AS survey_prod_balance_pp,
       max(value) FILTER (WHERE "table" = '5' AND "column" = 'Totale imprese* / var.%') AS survey_foreign_sales_yoy_pct
FROM read_parquet('data/processed/ucer_prov_survey.parquet')
WHERE "table" IN ('1', '2', '5') AND row_label = 'TOTALE INDUSTRIA IN SENSO STRETTO' AND geo_istat = 'ITD5'
  AND left(period, 4)::INT <= 2024
GROUP BY ALL;

CREATE OR REPLACE TEMP VIEW q6_italy AS
WITH qq AS (
  SELECT extract(year FROM period)::INT AS year, extract(quarter FROM period)::INT AS quarter, avg(value) AS idx
  FROM core.fact_monthly
  WHERE dataset = 'sts_inpr_m' AND geo = 'IT' AND nace_code = 'C' AND adjustment = 'SCA' AND period < DATE '2025-01-01'
  GROUP BY ALL
)
SELECT year, quarter,
       round((idx / lag(idx, 4) OVER w - 1) * 100, 2) AS italy_prod_yoy_pct,
       round((idx / lag(idx, 1) OVER w - 1) * 100, 2) AS italy_prod_qoq_pct
FROM qq WINDOW w AS (ORDER BY year, quarter);

CREATE OR REPLACE TEMP VIEW q6_export AS
WITH e AS (
  SELECT extract(year FROM period)::INT AS year, extract(quarter FROM period)::INT AS quarter, value
  FROM core.fact_quarterly
  WHERE dataset = 'COE_PROV' AND geo = 'ITD5' AND indicator = 'EV' AND nace_code = 'ALL' AND period < DATE '2025-01-01'
)
SELECT year, quarter, round((value / lag(value, 4) OVER (ORDER BY year, quarter) - 1) * 100, 2) AS er_export_yoy_pct FROM e;

-- Таблица 1: все ряды по кварталам
CREATE OR REPLACE TEMP VIEW q6_series AS
SELECT s.year, s.quarter, s.year || '-Q' || s.quarter AS period_label, s.year * 4 + s.quarter AS t,
       round(s.survey_prod_yoy_pct, 2) AS survey_prod_yoy_pct,
       round(s.survey_prod_balance_pp, 1) AS survey_prod_balance_pp,
       round(s.survey_foreign_sales_yoy_pct, 2) AS survey_foreign_sales_yoy_pct,
       i.italy_prod_yoy_pct, i.italy_prod_qoq_pct, e.er_export_yoy_pct
FROM q6_survey s LEFT JOIN q6_italy i USING (year, quarter) LEFT JOIN q6_export e USING (year, quarter);

-- Таблица 2: корреляции и совпадение знака по сдвигам
CREATE OR REPLACE TEMP VIEW q6_pairs AS
SELECT * FROM (VALUES
  ('Производство: опрос (г/г) против выпуска Италии (г/г)', 'survey_prod_yoy_pct', 'italy_prod_yoy_pct'),
  ('Производство: баланс опроса (кв/кв) против выпуска Италии (кв/кв)', 'survey_prod_balance_pp', 'italy_prod_qoq_pct'),
  ('Иностранный оборот: опрос (г/г) против экспорта ER (г/г)', 'survey_foreign_sales_yoy_pct', 'er_export_yoy_pct')
) AS v(pair, survey_series, hard_series);

CREATE OR REPLACE TEMP VIEW q6_long AS
SELECT t, 'survey_prod_yoy_pct' AS series, survey_prod_yoy_pct AS v FROM q6_series
UNION ALL SELECT t, 'survey_prod_balance_pp', survey_prod_balance_pp FROM q6_series
UNION ALL SELECT t, 'survey_foreign_sales_yoy_pct', survey_foreign_sales_yoy_pct FROM q6_series
UNION ALL SELECT t, 'italy_prod_yoy_pct', italy_prod_yoy_pct FROM q6_series
UNION ALL SELECT t, 'italy_prod_qoq_pct', italy_prod_qoq_pct FROM q6_series
UNION ALL SELECT t, 'er_export_yoy_pct', er_export_yoy_pct FROM q6_series;

CREATE OR REPLACE TEMP VIEW q6_lags AS
WITH j AS (
  SELECT p.pair, k.lag_quarters, s.t AS t_survey, s.v AS survey_v, h.v AS hard_v
  FROM q6_pairs p CROSS JOIN (VALUES (0), (1), (2)) AS k(lag_quarters)
  JOIN q6_long s ON s.series = p.survey_series
  JOIN q6_long h ON h.series = p.hard_series AND h.t = s.t + k.lag_quarters
  WHERE s.v IS NOT NULL AND h.v IS NOT NULL
)
SELECT pair, lag_quarters, count(*) AS n_quarters,
       round(corr(survey_v, hard_v), 2) AS correlation,
       count(*) FILTER (WHERE sign(survey_v) = sign(hard_v)) AS sign_agree_quarters,
       round(avg(survey_v - hard_v) FILTER (WHERE pair NOT LIKE '%баланс%'), 2) AS avg_survey_minus_hard_pp,
       min(t_survey) AS first_t, max(t_survey) AS last_t
FROM j GROUP BY pair, lag_quarters;
