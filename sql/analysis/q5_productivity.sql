-- Q5. Занятость и выработка обрабатывающей промышленности (C): Эмилия-Романья против Италии, 2022-2023.
-- Источник: ISTAT региональные счета, TNA1_1 (добавленная стоимость, MEUR: V = текущие цены, L_2020 = объёмы в ценах 2020)
--           и OCCTSEC2010_1/2 (занятые: PS человек, JB рабочих мест, HW отработанные часы, FT эквивалент полной занятости), EMP = всего занятых.
-- Для C в базе только 2022 и 2023; за 2024 нет ни добавленной стоимости, ни занятых (проверено). Брать последнюю редакцию (core.v_latest_edition).
-- Выработка = объём добавленной стоимости (цены 2020) / занятые. Для провинций только номинал (объёмов по провинциям нет).

CREATE OR REPLACE TEMP VIEW q5_gva AS
SELECT geo, extract(year FROM period)::INT AS year,
       max(value) FILTER (WHERE valuation = 'V') AS gva_nominal_meur,
       max(value) FILTER (WHERE valuation = 'L_2020') AS gva_real_2020_meur
FROM core.v_latest_edition
WHERE dataset = 'TNA1_1' AND nace_code = 'C' AND (geo LIKE 'ITD5%' OR geo = 'IT')
GROUP BY ALL;

CREATE OR REPLACE TEMP VIEW q5_emp AS
SELECT geo, extract(year FROM period)::INT AS year,
       max(value) FILTER (WHERE indicator = 'PS') AS persons_ths,
       max(value) FILTER (WHERE indicator = 'JB') AS jobs_ths,
       max(value) FILTER (WHERE indicator = 'HW') AS hours_ths,
       max(value) FILTER (WHERE indicator = 'FT') AS fte_ths
FROM core.v_latest_edition
WHERE dataset = 'OCCTSEC2010_1' AND nace_code = 'C' AND emp_status = 'EMP' AND employment_type = 'TOT' AND geo IN ('IT', 'ITD5')
GROUP BY ALL;

-- Таблица 1: ER и Италия, выработка в ценах 2020 и индекс 2022 = 100
CREATE OR REPLACE TEMP VIEW q5_productivity AS
WITH x AS (
  SELECT CASE g.geo WHEN 'IT' THEN 'Италия' ELSE 'Эмилия-Романья' END AS territory, g.year,
         g.gva_nominal_meur, g.gva_real_2020_meur, e.persons_ths, e.jobs_ths, e.hours_ths, e.fte_ths
  FROM q5_gva g JOIN q5_emp e ON e.geo = g.geo AND e.year = g.year
)
SELECT territory, year, gva_nominal_meur, gva_real_2020_meur, persons_ths, jobs_ths, round(hours_ths / 1000, 1) AS hours_million, fte_ths,
       round(gva_real_2020_meur / persons_ths, 2) AS real_gva_per_person_keur,
       round(gva_real_2020_meur * 1000 / hours_ths, 2) AS real_gva_per_hour_eur,
       round(gva_nominal_meur / persons_ths, 2) AS nominal_gva_per_person_keur,
       round(gva_real_2020_meur / persons_ths / first_value(gva_real_2020_meur / persons_ths) OVER w * 100, 2) AS real_productivity_index_2022_100,
       round(persons_ths / first_value(persons_ths) OVER w * 100, 2) AS persons_index_2022_100,
       round(hours_ths / first_value(hours_ths) OVER w * 100, 2) AS hours_index_2022_100,
       round(gva_real_2020_meur / first_value(gva_real_2020_meur) OVER w * 100, 2) AS real_gva_index_2022_100
FROM x WINDOW w AS (PARTITION BY territory ORDER BY year);

-- Таблица 2: провинции ER, только номинал
CREATE OR REPLACE TEMP VIEW q5_provinces AS
WITH e AS (
  SELECT geo, extract(year FROM period)::INT AS year, value AS persons_ths
  FROM core.v_latest_edition
  WHERE dataset = 'OCCTSEC2010_2' AND nace_code = 'C' AND indicator = 'PS' AND emp_status = 'EMP' AND geo BETWEEN 'ITD51' AND 'ITD59'
), j AS (
  SELECT g.geo, g.year, g.gva_nominal_meur, e.persons_ths FROM q5_gva g JOIN e USING (geo, year) WHERE g.geo BETWEEN 'ITD51' AND 'ITD59'
), p AS (
  SELECT geo,
         max(gva_nominal_meur) FILTER (WHERE year = 2022) AS gva_2022, max(gva_nominal_meur) FILTER (WHERE year = 2023) AS gva_2023,
         max(persons_ths) FILTER (WHERE year = 2022) AS persons_2022, max(persons_ths) FILTER (WHERE year = 2023) AS persons_2023
  FROM j GROUP BY geo
)
SELECT d.label_en AS province, p.geo AS province_code_istat, gva_2022 AS gva_nominal_2022_meur, gva_2023 AS gva_nominal_2023_meur,
       persons_2022 AS persons_2022_ths, persons_2023 AS persons_2023_ths,
       round(gva_2022 / persons_2022, 2) AS nominal_gva_per_person_2022_keur,
       round(gva_2023 / persons_2023, 2) AS nominal_gva_per_person_2023_keur,
       round((gva_2023 / persons_2023) / (gva_2022 / persons_2022) * 100 - 100, 2) AS nominal_productivity_growth_pct,
       round((persons_2023 / persons_2022 - 1) * 100, 2) AS persons_growth_pct
FROM p JOIN core.dim_geo_istat d ON d.geo = p.geo;

-- Таблица 3: сверка с Eurostat (тот же показатель у другого издателя)
CREATE OR REPLACE TEMP VIEW q5_crosscheck AS
SELECT 'добавленная стоимость, текущие цены, MEUR' AS measure, s.geo AS eurostat_geo, extract(year FROM s.period)::INT AS year,
       s.value AS eurostat, g.gva_nominal_meur AS istat, round(s.value - g.gva_nominal_meur, 2) AS diff
FROM core.v_latest_edition s JOIN q5_gva g ON g.year = extract(year FROM s.period) AND g.geo = CASE s.geo WHEN 'ITH5' THEN 'ITD5' ELSE s.geo END
WHERE s.dataset = 'nama_10r_3gva' AND s.nace_code = 'C' AND s.unit = 'CP_MEUR' AND s.geo IN ('IT', 'ITH5')
UNION ALL
SELECT 'добавленная стоимость, цены предыдущего года, MEUR', s.geo, extract(year FROM s.period)::INT, s.value, NULL, NULL
FROM core.v_latest_edition s WHERE s.dataset = 'nama_10r_3gva' AND s.nace_code = 'C' AND s.unit = 'PYP_MEUR' AND s.geo IN ('IT', 'ITH5')
UNION ALL
SELECT 'занятые, всего, тыс. человек', s.geo, extract(year FROM s.period)::INT, s.value, e.persons_ths, round(s.value - e.persons_ths, 2)
FROM core.v_latest_edition s JOIN q5_emp e ON e.year = extract(year FROM s.period) AND e.geo = CASE s.geo WHEN 'ITH5' THEN 'ITD5' ELSE s.geo END
WHERE s.dataset = 'nama_10r_3empers' AND s.nace_code = 'C' AND s.emp_status = 'EMP' AND s.geo IN ('IT', 'ITH5');
