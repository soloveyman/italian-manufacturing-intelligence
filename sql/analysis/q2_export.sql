-- Q2. Экспорт Эмилии-Романьи против Италии, 2022-2024 (полные годы, без предварительных 2025-2026).
-- Источник: core.fact_obs, ISTAT COE_PROV (провинции, ER, Италия) и COE_REG (регионы), номинал, EUR, без сезонной поправки.
-- Главный ряд: обрабатывающая промышленность (C, CPA Ateco 2007). Рядом: все товары (ALL) и C без фармацевтики (C - CF).
-- Италия = ITTOT, ER = ITD5, провинции ER = ITD51..ITD59.
-- ITTOT = сумма регионов + «регион не указан» (ITNI1). В COE_REG Трентино-Альто-Адидже есть и регионом (ITDA),
-- и двумя провинциями (ITD10, ITD20): в сумму регионов берётся только ITDA (D66).
-- C берётся с 2021 года, чтобы был рост 2022 к 2021; ALL в базе начинается с 2022.

CREATE OR REPLACE TEMP VIEW q2_obs AS
SELECT s.dataset, o.geo, o.nace_code, o.period,
       extract(year FROM o.period)::INT AS year, extract(quarter FROM o.period)::INT AS quarter, o.value
FROM core.fact_obs o JOIN core.dim_series s USING (series_key)
WHERE s.dataset IN ('COE_PROV', 'COE_REG') AND s.indicator = 'EV' AND s.freq = 'Q'
  AND o.period >= DATE '2021-01-01' AND o.period < DATE '2025-01-01';

-- Ряды ER и Италии: все товары, обработка, обработка без фармацевтики
CREATE OR REPLACE TEMP VIEW q2_base AS
WITH p AS (
  SELECT geo, period, year, quarter,
         max(value) FILTER (WHERE nace_code = 'ALL') AS v_all,
         max(value) FILTER (WHERE nace_code = 'C') AS v_c,
         max(value) FILTER (WHERE nace_code = 'CF') AS v_cf
  FROM q2_obs WHERE dataset = 'COE_PROV' AND geo IN ('ITD5', 'ITTOT') GROUP BY ALL
)
SELECT CASE geo WHEN 'ITD5' THEN 'Эмилия-Романья' ELSE 'Италия' END AS territory, s.series, period, year, quarter, s.v AS export_eur
FROM p, LATERAL (VALUES ('все товары', v_all), ('обработка (C)', v_c), ('обработка без фармацевтики (C без CF)', v_c - v_cf)) s(series, v)
WHERE s.v IS NOT NULL;

-- Таблица 1: квартальный экспорт ER и Италии, рост к тому же кварталу прошлого года
CREATE OR REPLACE TEMP VIEW q2_quarterly AS
SELECT territory, series, year, quarter, year || '-Q' || quarter AS period_label, period, round(export_eur) AS export_eur,
       round((export_eur / lag(export_eur, 4) OVER w - 1) * 100, 2) AS yoy_pct
FROM q2_base
WINDOW w AS (PARTITION BY territory, series ORDER BY period)
QUALIFY year >= 2022;

-- Таблица 2: годовой экспорт ER и Италии, рост, плюс Италия как сумма регионов и экспорт без региона.
-- Реальный вариант для C: деление на годовой индекс цен производителей Италии, C (2021 = 100), национальный индекс как прокси.
CREATE OR REPLACE TEMP VIEW q2_annual AS
WITH a AS (
  SELECT territory, series, year, sum(export_eur) AS export_eur, count(*) AS quarters FROM q2_base GROUP BY ALL
  UNION ALL
  SELECT 'Италия, сумма регионов', CASE nace_code WHEN 'ALL' THEN 'все товары' ELSE 'обработка (C)' END,
         year, sum(value), count(DISTINCT period)
  FROM q2_obs WHERE dataset = 'COE_REG' AND nace_code IN ('ALL', 'C') AND geo NOT IN ('ITD10', 'ITD20')
  GROUP BY ALL
  UNION ALL
  SELECT 'Италия, регион не указан', CASE nace_code WHEN 'ALL' THEN 'все товары' ELSE 'обработка (C)' END,
         year, sum(value), count(DISTINCT period)
  FROM q2_obs WHERE dataset = 'COE_PROV' AND geo = 'ITNI1' AND nace_code IN ('ALL', 'C') GROUP BY ALL
), ppi AS (
  SELECT year, index_2021_100 FROM core.v_price_index_annual WHERE price_series = 'PPI_IT_NACE' AND nace_code = 'C'
)
SELECT a.territory, a.series, a.year, round(a.export_eur) AS export_eur, a.quarters,
       round((a.export_eur / lag(a.export_eur) OVER w - 1) * 100, 2) AS growth_pct_vs_prev_year,
       round((a.export_eur / max(a.export_eur) FILTER (WHERE a.year = 2022) OVER w2 - 1) * 100, 2) AS growth_pct_vs_2022,
       CASE WHEN a.series LIKE 'обработка%' THEN round(a.export_eur / p.index_2021_100 * 100) END AS export_eur_2021_prices,
       CASE WHEN a.series LIKE 'обработка%' THEN round((a.export_eur / p.index_2021_100 / lag(a.export_eur / p.index_2021_100) OVER w - 1) * 100, 2) END AS real_growth_pct_vs_prev_year,
       CASE WHEN a.series LIKE 'обработка%' THEN round(((a.export_eur / p.index_2021_100) / max(a.export_eur / p.index_2021_100) FILTER (WHERE a.year = 2022) OVER w2 - 1) * 100, 2) END AS real_growth_pct_vs_2022
FROM a LEFT JOIN ppi p USING (year)
WHERE a.quarters = 4
WINDOW w AS (PARTITION BY a.territory, a.series ORDER BY a.year),
       w2 AS (PARTITION BY a.territory, a.series ORDER BY a.year ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING);

-- Таблица 3: вклад провинций в рост экспорта ER (обработка и все товары).
-- Вклад (п.п.) = изменение экспорта провинции / экспорт ER в начале сравнения
CREATE OR REPLACE TEMP VIEW q2_province AS
WITH y AS (
  SELECT CASE b.nace_code WHEN 'ALL' THEN 'все товары' ELSE 'обработка (C)' END AS series,
         g.label_en AS province, b.geo, b.year, sum(b.value) AS export_eur
  FROM q2_obs b JOIN core.dim_geo_istat g ON g.geo = b.geo
  WHERE b.dataset = 'COE_PROV' AND b.nace_code IN ('ALL', 'C') AND b.geo BETWEEN 'ITD51' AND 'ITD59' AND b.year >= 2022
  GROUP BY ALL
), cmp(comparison, y0, y1) AS (VALUES ('2023 к 2022', 2022, 2023), ('2024 к 2023', 2023, 2024), ('2024 к 2022', 2022, 2024)),
er AS (SELECT series, year, sum(export_eur) AS export_eur FROM y GROUP BY ALL)
SELECT a.series, c.comparison, a.province, a.geo AS province_code,
       a.export_eur AS export_start_eur, b.export_eur AS export_end_eur,
       b.export_eur - a.export_eur AS change_eur,
       round((b.export_eur / a.export_eur - 1) * 100, 2) AS growth_pct,
       round((b.export_eur - a.export_eur) / e0.export_eur * 100, 2) AS contribution_pp,
       round(a.export_eur / e0.export_eur * 100, 2) AS share_start_pct,
       round(b.export_eur / e1.export_eur * 100, 2) AS share_end_pct
FROM cmp c
JOIN y a ON a.year = c.y0 JOIN y b ON b.geo = a.geo AND b.series = a.series AND b.year = c.y1
JOIN er e0 ON e0.series = a.series AND e0.year = c.y0 JOIN er e1 ON e1.series = a.series AND e1.year = c.y1;

-- Таблица 4: подотрасли обработки (CA..CM), ER и Италия, 2022 и 2024 (CD и CJ за 2024 во вставке нет, D59).
-- Вклад (п.п.) = изменение подотрасли / экспорт C территории в 2022
CREATE OR REPLACE TEMP VIEW q2_subsector AS
WITH y AS (
  SELECT geo, nace_code, year, sum(value) AS v, count(*) AS q
  FROM q2_obs WHERE dataset = 'COE_PROV' AND geo IN ('ITD5', 'ITTOT') AND nace_code LIKE 'C_' AND year IN (2022, 2024)
  GROUP BY ALL
), c AS (
  SELECT geo, year, sum(value) AS v FROM q2_obs WHERE dataset = 'COE_PROV' AND geo IN ('ITD5', 'ITTOT') AND nace_code = 'C' GROUP BY ALL
)
SELECT CASE a.geo WHEN 'ITD5' THEN 'Эмилия-Романья' ELSE 'Италия' END AS territory, a.nace_code,
       round(a.v) AS export_2022_eur, round(b.v) AS export_2024_eur,
       round((b.v / a.v - 1) * 100, 1) AS growth_pct_2024_vs_2022,
       round((b.v - a.v) / c0.v * 100, 2) AS contribution_pp,
       round(a.v / c0.v * 100, 2) AS share_c_2022_pct, round(b.v / c1.v * 100, 2) AS share_c_2024_pct
FROM y a LEFT JOIN y b ON b.geo = a.geo AND b.nace_code = a.nace_code AND b.year = 2024 AND b.q = 4
JOIN c c0 ON c0.geo = a.geo AND c0.year = 2022 JOIN c c1 ON c1.geo = a.geo AND c1.year = 2024
WHERE a.year = 2022;
