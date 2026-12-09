-- Q3. Структура экспорта Эмилии-Романьи по секторам, 2022-2024.
-- Главный источник: Банка Италии (bdi_er_trade.csv, таблица «секторы», экспорт, млн EUR). Доклад N содержит уровень года N-1
--   и рост за годы N-2 и N-1. Поэтому уровень года Y есть дважды: предварительный (доклад Y+1) и пересмотренный,
--   восстановленный из доклада Y+2 как уровень(Y+1) / (1 + рост(Y+1)/100) (D67). Рост округлён до 0,1%,
--   поэтому у восстановленного уровня погрешность до ~0,05%, и сумма секторов отличается от итога на несколько млн.
--   Анализ берёт пересмотренный уровень; предварительный лежит рядом.
--   Строка «di cui: materiali da costruzione in terracotta» входит в «Gomma, plastica, неметаллические минералы» и в суммы не включается.
-- Источник для сверки: ISTAT COE_PROV, экспорт ER по подотраслям C (CA…CM; восстановлено из вставок, D59). CD и CJ за 2024 отсутствуют,
--   их сумма берётся остатком: итог C минус остальные 11 подотраслей.
-- 2025+ не берутся (предварительные).

CREATE OR REPLACE TEMP VIEW q3_map AS
SELECT * FROM (VALUES
  ('Prodotti alimentari, bevande e tabacco', 'Пищевая, напитки, табак', 'CA'),
  ('Prodotti tessili e dell’abbigliamento', 'Текстиль, одежда, кожа и обувь', 'CB'),
  ('Pelli, accessori e calzature', 'Текстиль, одежда, кожа и обувь', 'CB'),
  ('Legno e prodotti in legno; carta e stampa', 'Дерево, бумага, печать', 'CC'),
  ('Coke e prodotti petroliferi raffinati', 'Кокс и нефтепродукты', 'CD'),
  ('Sostanze e prodotti chimici', 'Химия', 'CE'),
  ('Articoli farm., chimico-medicinali e botanici', 'Фармацевтика', 'CF'),
  ('Gomma, materie plast., minerali non metal.', 'Резина, пластик, неметаллические минералы (в т.ч. керамика)', 'CG'),
  ('Metalli di base e prodotti in metallo', 'Металлы и металлоизделия', 'CH'),
  ('Computer, apparecchi elettronici e ottici', 'Компьютеры, электроника, оптика', 'CI'),
  ('Apparecchi elettrici', 'Электрооборудование', 'CJ'),
  ('Macchinari e apparecchi n.c.a.', 'Машины и оборудование', 'CK'),
  ('Mezzi di trasporto', 'Транспортные средства', 'CL'),
  ('Prodotti delle altre attività manifatturiere', 'Прочая обработка и ремонт', 'CM'),
  ('Prodotti dell’agricoltura, silvicoltura e pesca', 'Сельское хозяйство, лес, рыба', NULL),
  ('Prodotti dell’estrazione di minerali da cave e miniere', 'Добыча', NULL),
  ('Energia, trattamento dei rifiuti e risanamento', 'Энергия, отходы', NULL),
  ('Prodotti delle altre attività', 'Прочие виды деятельности', NULL)
) AS m(segment, sector_ru, istat_group);

CREATE OR REPLACE TEMP VIEW q3_bdi_raw AS
SELECT segment, edition::INT AS edition, year::INT AS year, metric, value
FROM read_csv_auto('data/interim/bdi_er_trade.csv')
WHERE "table" = 'sector' AND flow = 'export' AND metric IN ('level_meur', 'var_yoy_pct');

CREATE OR REPLACE TEMP VIEW q3_bdi AS
WITH pre AS (SELECT segment, year, value AS v FROM q3_bdi_raw WHERE metric = 'level_meur' AND edition = year + 1),
rev AS (
  SELECT l.segment, l.year - 1 AS year, l.value / (1 + g.value / 100) AS v
  FROM q3_bdi_raw l JOIN q3_bdi_raw g ON g.segment = l.segment AND g.edition = l.edition AND g.year = l.year AND g.metric = 'var_yoy_pct'
  WHERE l.metric = 'level_meur' AND l.edition = l.year + 1
)
SELECT p.segment, p.year, round(coalesce(r.v, p.v), 1) AS export_meur, p.v AS export_meur_preliminary,
       r.v IS NOT NULL AS revised
FROM pre p LEFT JOIN rev r USING (segment, year)
WHERE p.year BETWEEN 2022 AND 2024;

-- Керамика (строка «в т.ч. терракота» внутри «резина, пластик, минералы»): не входит в суммы, показывается отдельно
CREATE OR REPLACE TEMP VIEW q3_ceramics AS
WITH t AS (SELECT year, export_meur AS total FROM q3_bdi WHERE segment = 'Totale'),
g AS (SELECT year, export_meur AS grp FROM q3_bdi WHERE segment = 'Gomma, materie plast., minerali non metal.')
SELECT b.year, b.export_meur AS ceramics_meur, round(b.export_meur * 100 / t.total, 2) AS share_total_pct,
       round(b.export_meur * 100 / g.grp, 1) AS share_of_group_pct,
       round((b.export_meur / first_value(b.export_meur) OVER (ORDER BY b.year) - 1) * 100, 1) AS growth_pct_vs_2022
FROM q3_bdi b JOIN t USING (year) JOIN g USING (year)
WHERE b.segment LIKE 'di cui%';

-- Пересмотры: рост 2024 к 2023 в докладе 2025 и в докладе 2026 (последний). Справочно: анализ уже берёт пересмотренные уровни.
CREATE OR REPLACE TEMP VIEW q3_revisions AS
SELECT m.sector_ru, v.segment AS sector_it,
       max(v.value) FILTER (WHERE v.edition = 2025) AS growth_2024_report_2025_pct,
       max(v.value) FILTER (WHERE v.edition = 2026) AS growth_2024_report_2026_pct,
       round(max(v.value) FILTER (WHERE v.edition = 2026) - max(v.value) FILTER (WHERE v.edition = 2025), 1) AS revision_pp
FROM read_csv_auto('data/interim/bdi_er_trade.csv') v JOIN q3_map m USING (segment)
WHERE v."table" = 'sector' AND v.flow = 'export' AND v.metric = 'var_yoy_pct' AND v.year = 2024
GROUP BY ALL;

-- Таблица 1: доли секторов (Банка Италии)
CREATE OR REPLACE TEMP VIEW q3_shares AS
WITH tot AS (SELECT year, export_meur AS total_meur FROM q3_bdi WHERE segment = 'Totale'),
s AS (
  SELECT m.sector_ru, m.istat_group, b.segment AS sector_it, b.year, b.export_meur, b.export_meur_preliminary, b.revised, round(b.export_meur * 100.0 / t.total_meur, 2) AS share_pct
  FROM q3_bdi b JOIN q3_map m USING (segment) JOIN tot t USING (year)
)
SELECT sector_ru, sector_it, istat_group, year, export_meur, export_meur_preliminary, revised, share_pct,
       round(share_pct - first_value(share_pct) OVER w, 2) AS share_change_vs_2022_pp,
       round((export_meur / first_value(export_meur) OVER w - 1) * 100, 2) AS growth_pct_vs_2022,
       (year = 2024 AND abs(coalesce(r.revision_pp, 0)) >= 2) AS growth_2024_revised_2pp_or_more
FROM s LEFT JOIN q3_revisions r USING (sector_it, sector_ru) WINDOW w AS (PARTITION BY sector_it ORDER BY year);

-- Таблица 2: сверка Банки Италии с ISTAT по группам подотраслей
CREATE OR REPLACE TEMP VIEW q3_crosscheck AS
WITH istat AS (
  SELECT nace_code, extract(year FROM period)::INT AS year, sum(value) / 1e6 AS meur, count(*) AS quarters
  FROM read_parquet('data/processed/fact_quarterly__istat_COE_PROV_EV_C*.parquet')
  WHERE geo = 'ITD5' AND period BETWEEN DATE '2022-01-01' AND DATE '2024-12-31' GROUP BY ALL
), istat_all AS (
  SELECT extract(year FROM period)::INT AS year, sum(value) / 1e6 AS meur FROM core.fact_quarterly
  WHERE dataset = 'COE_PROV' AND geo = 'ITD5' AND indicator = 'EV' AND nace_code = 'ALL' AND period < DATE '2025-01-01' GROUP BY year
), grp AS (
  SELECT year, CASE WHEN istat_group IN ('CD', 'CJ') THEN 'CD+CJ' ELSE istat_group END AS g, sum(export_meur) AS bdi_meur
  FROM q3_bdi JOIN q3_map USING (segment) WHERE istat_group IS NOT NULL GROUP BY ALL
), ist AS (
  SELECT year, nace_code AS g, meur FROM istat WHERE nace_code NOT IN ('C', 'CD', 'CJ')
  UNION ALL
  -- CD+CJ: сумма там, где обе есть; в 2024 остаток итога C
  SELECT c.year, 'CD+CJ', c.meur - (SELECT sum(meur) FROM istat i WHERE i.year = c.year AND i.nace_code NOT IN ('C', 'CD', 'CJ'))
  FROM istat c WHERE c.nace_code = 'C'
)
SELECT g.year, g.g AS istat_group, round(g.bdi_meur, 0) AS bdi_meur, round(i.meur, 0) AS istat_meur,
       round((i.meur / g.bdi_meur - 1) * 100, 2) AS istat_vs_bdi_pct,
       round(g.bdi_meur * 100.0 / (SELECT export_meur FROM q3_bdi WHERE segment = 'Totale' AND year = g.year), 2) AS bdi_share_pct,
       round(i.meur * 100.0 / a.meur, 2) AS istat_share_pct,
       CASE WHEN g.g = 'CD+CJ' AND g.year = 2024 THEN 'ISTAT: CD и CJ отсутствуют, взят остаток итога C' END AS note
FROM grp g JOIN ist i ON i.g = g.g AND i.year = g.year JOIN istat_all a ON a.year = g.year;

-- Таблица 3: сумма секторов против итога у Банки; индекс структурных сдвигов
CREATE OR REPLACE TEMP VIEW q3_totals AS
WITH tot AS (SELECT year, export_meur AS total_meur FROM q3_bdi WHERE segment = 'Totale'),
s AS (SELECT b.year, sum(b.export_meur) AS sum_sectors_meur FROM q3_bdi b JOIN q3_map USING (segment) GROUP BY b.year),
sh AS (SELECT year, sector_it, share_pct, first_value(share_pct) OVER (PARTITION BY sector_it ORDER BY year) AS share_2022 FROM q3_shares)
SELECT t.year, t.total_meur, s.sum_sectors_meur, round(s.sum_sectors_meur - t.total_meur, 0) AS sum_minus_total_meur,
       round((SELECT sum(abs(share_pct - share_2022)) / 2 FROM sh WHERE sh.year = t.year), 2) AS structural_change_index_vs_2022_pp
FROM tot t JOIN s USING (year);
