-- Q1. Производство обрабатывающей промышленности: Эмилия-Романья против Италии, 2022-2024.
-- Италия: Eurostat sts_inpr_m, NACE C, SCA (индекс 2021=100), месячный -> среднее за квартал.
-- ER: опрос Unioncamere, таблица 2 (производство к тому же кварталу прошлого года), «промышленность в узком смысле»
--     (без строительства; включает не только C, чистого C по ER в опросе нет). Месячного объёма по ER нет.
-- Окно: 2022-2024; 2025-2026 предварительные и не берутся.

CREATE OR REPLACE TEMP VIEW q1_it_q AS
WITH m AS (
  SELECT period, value FROM core.fact_monthly
  WHERE dataset = 'sts_inpr_m' AND geo = 'IT' AND nace_code = 'C' AND adjustment = 'SCA' AND period < DATE '2025-01-01'
), base AS (SELECT avg(value) AS b FROM m WHERE period < DATE '2023-01-01'),
qq AS (
  SELECT extract(year FROM period)::INT AS year, extract(quarter FROM period)::INT AS quarter, avg(value) AS idx, count(*) AS months
  FROM m GROUP BY ALL
)
SELECT year, quarter, months, round(idx / b * 100, 2) AS italy_index_2022_100,
       round((idx / lag(idx, 4) OVER (ORDER BY year, quarter) - 1) * 100, 2) AS italy_yoy_pct
FROM qq, base;

CREATE OR REPLACE TEMP VIEW q1_er_survey AS
SELECT left(period, 4)::INT AS year, right(period, 1)::INT AS quarter,
       max(value) FILTER (WHERE "column" = 'Totale imprese / var.%') AS er_survey_yoy_pct,
       max(value) FILTER (WHERE "column" = 'Totale imprese / aumento') AS er_share_increase_pct,
       max(value) FILTER (WHERE "column" = 'Totale imprese / diminuzione') AS er_share_decrease_pct,
       max(value) FILTER (WHERE "column" = 'Totale imprese / stabilità') AS er_share_stable_pct
FROM read_parquet('data/processed/ucer_prov_survey.parquet')
WHERE "table" = '2' AND row_label = 'TOTALE INDUSTRIA IN SENSO STRETTO' AND geo_istat = 'ITD5' AND left(period, 4)::INT <= 2024
GROUP BY ALL;

-- Таблица 1: по кварталам
CREATE OR REPLACE TEMP VIEW q1_quarterly AS
SELECT s.year, s.quarter, s.year || '-Q' || s.quarter AS period_label,
       round(s.er_survey_yoy_pct, 2) AS er_survey_yoy_pct,
       round(s.er_share_increase_pct, 1) AS er_share_increase_pct,
       round(s.er_share_decrease_pct, 1) AS er_share_decrease_pct,
       round(s.er_share_increase_pct - s.er_share_decrease_pct, 1) AS er_balance_pp,
       i.italy_index_2022_100, i.italy_yoy_pct,
       round(s.er_survey_yoy_pct - i.italy_yoy_pct, 2) AS gap_er_minus_italy_pp
FROM q1_er_survey s LEFT JOIN q1_it_q i USING (year, quarter);

-- Таблица 2: годовые средние
CREATE OR REPLACE TEMP VIEW q1_annual_summary AS
WITH it AS (
  SELECT year, avg(italy_index_2022_100) AS idx FROM q1_it_q GROUP BY year
)
SELECT s.year,
       round(avg(s.er_survey_yoy_pct), 2) AS er_survey_yoy_avg_pct,
       round((i.idx / lag(i.idx) OVER (ORDER BY s.year) - 1) * 100, 2) AS italy_yoy_annual_pct,
       round(i.idx, 2) AS italy_index_2022_100
FROM q1_er_survey s JOIN it i USING (year) GROUP BY s.year, i.idx ORDER BY s.year;

-- Таблица 3: добавленная стоимость C, 2023 к 2022. Объём (цены прошлого года) только для ER и Италии; провинции только номинал.
CREATE OR REPLACE TEMP VIEW q1_gva AS
WITH g AS (
  SELECT geo, unit, extract(year FROM period)::INT AS year, value FROM core.v_latest_edition
  WHERE dataset = 'nama_10r_3gva' AND nace_code = 'C' AND unit IN ('CP_MEUR', 'PYP_MEUR') AND period >= DATE '2022-01-01'
), p AS (
  SELECT geo,
         max(value) FILTER (WHERE unit = 'CP_MEUR' AND year = 2022) AS gva_2022_nominal_meur,
         max(value) FILTER (WHERE unit = 'CP_MEUR' AND year = 2023) AS gva_2023_nominal_meur,
         max(value) FILTER (WHERE unit = 'PYP_MEUR' AND year = 2023) AS gva_2023_at_2022_prices_meur
  FROM g GROUP BY geo
)
SELECT CASE WHEN p.geo = 'IT' THEN 'Италия' WHEN p.geo = 'ITH5' THEN 'Эмилия-Романья' ELSE d.label_en END AS area, p.geo AS area_code_eurostat,
       gva_2022_nominal_meur, gva_2023_nominal_meur,
       round((gva_2023_nominal_meur / gva_2022_nominal_meur - 1) * 100, 2) AS nominal_growth_pct,
       gva_2023_at_2022_prices_meur,
       round((gva_2023_at_2022_prices_meur / gva_2022_nominal_meur - 1) * 100, 2) AS volume_growth_pct
FROM p LEFT JOIN core.dim_geo_istat d ON d.nuts2021 = p.geo
WHERE p.geo IN ('IT', 'ITH5') OR p.geo BETWEEN 'ITH51' AND 'ITH59';
