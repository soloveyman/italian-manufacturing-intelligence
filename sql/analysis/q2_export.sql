-- Q2. Экспорт Эмилии-Романьи против Италии, 2022-2024 (полные годы, без предварительных 2025-2026).
-- Источник: core.fact_quarterly, ISTAT COE_PROV, экспорт «всего» (ALL), номинал, EUR, без сезонной поправки.
-- Италия = ITTOT, ER = ITD5, провинции ER = ITD51..ITD59.

CREATE OR REPLACE TEMP VIEW q2_base AS
SELECT geo, period, extract(year FROM period)::INT AS year, extract(quarter FROM period)::INT AS quarter,
       value AS export_eur
FROM core.fact_quarterly
WHERE dataset = 'COE_PROV' AND indicator = 'EV' AND nace_code = 'ALL'
  AND period < DATE '2025-01-01';

-- Таблица 1: квартальный экспорт ER и Италии, рост к тому же кварталу прошлого года, индекс (тот же квартал 2022 = 100)
CREATE OR REPLACE TEMP VIEW q2_quarterly AS
WITH t AS (
  SELECT CASE geo WHEN 'ITD5' THEN 'Эмилия-Романья' ELSE 'Италия' END AS territory,
         period, year, quarter, export_eur
  FROM q2_base WHERE geo IN ('ITD5', 'ITTOT')
)
SELECT territory, year, quarter, year || '-Q' || quarter AS period_label, period,
       export_eur,
       round((export_eur / lag(export_eur, 4) OVER w - 1) * 100, 2) AS yoy_pct,
       round(export_eur / first_value(export_eur) OVER (PARTITION BY territory, quarter ORDER BY year) * 100, 2) AS index_same_quarter_2022
FROM t WINDOW w AS (PARTITION BY territory ORDER BY period);

-- Таблица 2: годовой экспорт ER и Италии, рост, доля ER в Италии
CREATE OR REPLACE TEMP VIEW q2_annual AS
WITH a AS (
  SELECT CASE geo WHEN 'ITD5' THEN 'Эмилия-Романья' ELSE 'Италия' END AS territory, year, sum(export_eur) AS export_eur, count(*) AS quarters
  FROM q2_base WHERE geo IN ('ITD5', 'ITTOT') GROUP BY ALL
  UNION ALL
  -- сверочный ряд: Италия как сумма регионов из COE_REG (отличается от ITTOT на 0,2-0,3% по годам)
  SELECT 'Италия (сумма регионов, для сверки)', extract(year FROM period)::INT, sum(value), count(DISTINCT period)
  FROM core.fact_quarterly
  WHERE dataset = 'COE_REG' AND indicator = 'EV' AND nace_code = 'ALL' AND period < DATE '2025-01-01'
  GROUP BY ALL
)
SELECT territory, year, export_eur, quarters,
       round((export_eur / lag(export_eur) OVER w - 1) * 100, 2) AS growth_pct_vs_prev_year,
       round((export_eur / first_value(export_eur) OVER w2 - 1) * 100, 2) AS growth_pct_vs_2022,
       round(export_eur / first_value(export_eur) OVER w2 * 100, 2) AS index_2022
FROM a WINDOW w AS (PARTITION BY territory ORDER BY year),
              w2 AS (PARTITION BY territory ORDER BY year ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING);

-- Таблица 3: вклад провинций в рост экспорта ER. Вклад (п.п.) = изменение экспорта провинции / экспорт ER в начале сравнения
CREATE OR REPLACE TEMP VIEW q2_province AS
WITH y AS (
  SELECT g.label_en AS province, b.geo, b.year, sum(b.export_eur) AS export_eur
  FROM q2_base b JOIN core.dim_geo_istat g ON g.geo = b.geo
  WHERE b.geo BETWEEN 'ITD51' AND 'ITD59' GROUP BY ALL
), cmp(comparison, y0, y1) AS (VALUES ('2023 к 2022', 2022, 2023), ('2024 к 2023', 2023, 2024), ('2024 к 2022', 2022, 2024)),
er AS (SELECT year, sum(export_eur) AS export_eur FROM y GROUP BY year)
SELECT c.comparison, a.province, a.geo AS province_code,
       a.export_eur AS export_start_eur, b.export_eur AS export_end_eur,
       b.export_eur - a.export_eur AS change_eur,
       round((b.export_eur / a.export_eur - 1) * 100, 2) AS growth_pct,
       round((b.export_eur - a.export_eur) / e0.export_eur * 100, 2) AS contribution_pp,
       round(a.export_eur / e0.export_eur * 100, 2) AS share_start_pct,
       round(b.export_eur / e1.export_eur * 100, 2) AS share_end_pct
FROM cmp c
JOIN y a ON a.year = c.y0 JOIN y b ON b.geo = a.geo AND b.year = c.y1
JOIN er e0 ON e0.year = c.y0 JOIN er e1 ON e1.year = c.y1;
