# Словарь данных

База `data/imi.duckdb` (DuckDB) собирается командой `uv run python scripts/etl/load_duckdb.py` из Parquet-файлов слоёв `interim` и `processed`. Решения, на которых стоит схема, — в `decisions.md`.

## Как пересобрать с нуля

```
uv sync
uv run python scripts/download_raw.py                 # data/raw (файлы + MANIFEST)
for d in sts_inpr_m sts_intv_m sts_inpp_m sts_inlb_q sbs_r_nuts2021 lfst_r_lfe2en2 nama_10r_3empers nama_10r_3gva; do
  uv run python scripts/etl/build_eurostat.py $d      # Eurostat JSON-stat -> interim + processed
done
for f in $(ls data/raw/istat/*.csv | xargs -n1 basename | sed 's/__.*//'); do
  uv run python scripts/etl/build_istat_interim.py $f # ISTAT CSV -> interim
done
uv run python scripts/etl/build_istat_monthly.py 115_333_DF_DCSC_INDXPRODIND_1_6 INDXPRODIND_1_6
uv run python scripts/etl/build_istat_monthly.py 114_191_DF_DCSC_ORDFATT_9 ORDFATT_9
uv run python scripts/etl/build_istat_monthly.py 114_191_DF_DCSC_ORDFATT_10 ORDFATT_10
uv run python scripts/etl/build_istat_coe.py
uv run python scripts/etl/build_istat_sbsreg.py
uv run python scripts/etl/build_istat_asia.py
uv run python scripts/etl/build_istat_accounts.py
uv run python scripts/etl/build_prices.py            # HICP, NIC, склейка NIC, справочник рядов цен (D58)
uv run python scripts/etl/load_duckdb.py              # база + печать кросс-проверок
```

Справочники кодов ISTAT (`data/raw/istat/codelists/istat_codelists__dl20261208.json`) в CSV не входят и получены отдельно (решение D16); при пересборке с нуля этот файл нужно сохранить.

## Таблицы базы

| Схема.таблица | Что это | Строк |
|---|---|---:|
| `interim.*` (19 таблиц) | Данные «как в источнике», по одной таблице на файл; `eurostat_<набор>`, `istat_<префикс файла>` | — |
| `core.fact_monthly` | Месячные ряды: Eurostat `sts_inpr_m`, `sts_intv_m`; ISTAT `INDXPRODIND_1_6`, `ORDFATT_9`, `ORDFATT_10` | 161 934 |
| `core.fact_quarterly` | Квартальные: Eurostat `sts_inlb_q`; ISTAT `COE_REG` (экспорт/импорт) | 11 876 |
| `core.fact_annual` | Годовые: Eurostat `sbs_r_nuts2021`, `lfst_r_lfe2en2`, `nama_10r_3empers`, `nama_10r_3gva`; ISTAT `COE_REG`, `SBSREG_1`, `ASIAUE1P_4`, `ASIAULP_6`, `TNA1_1/2/5`, `OCCTSEC2010_1/2` | 609 734 |
| `core.v_latest_edition` | `fact_annual` с последней редакцией по каждому ряду (D6) | 504 652 |
| `core.v_price_index_monthly`, `core.v_price_index_annual` | Индексы цен: цены производителей Италии по NACE (2021=100), HICP Италии (2015=100), NIC Италии и ER (склеен к 2025=100). Годовой — среднее при 12 месяцах и пересчёт к 2021=100 (D58) | — |
| `core.v_turnover_real_annual` | Оборот SBSREG_1 (тыс. евро, регионы, 2022–2023) в ценах 2021: номинал ÷ индекс цен производителей; в колонке `ppi_applied` назван применённый индекс (для регионов — национальный прокси) | 1 100 |
| `core.v_turnover_index_real_monthly` | Индекс оборота ISTAT (ORDFATT_9, NSA, T) ÷ индекс цен производителей; рядом объёмный индекс ISTAT (ORDFATT_10) там, где он есть | 1 482 |
| `core.dim_price_index`, `core.price_splice` | Источник, база, качество и применение каждого ряда цен; коэффициенты склейки NIC (расчётный и официальный ISTAT) | 3 / 2 |
| `core.dim_nace_r2`, `core.dim_indicator`, `core.dim_geo` | Справочники Eurostat (отрасли, показатели, территории) | 441 / 15 / 11 |
| `core.dim_activity_istat` | Отрасли ISTAT: уровень, код Eurostat, название | 559 |
| `core.dim_industry_istat_a64` | Отрасли территориальных счетов ISTAT, код Eurostat A*10 | 42 |
| `core.dim_geo_istat` | Территории ISTAT (139): название, NUTS 2021, родитель | 139 |
| `core.dim_indicator_istat`, `dim_section_istat`, `dim_legal_form_istat`, `dim_size_class_istat`, `dim_edition_istat` | Прочие справочники ISTAT | — |

## Колонки таблиц фактов

| Колонка | Смысл |
|---|---|
| `source`, `dataset` | `eurostat` / `istat` и имя набора |
| `geo` | Код территории: Eurostat NUTS 2021 (`IT`, `ITH5`), ISTAT собственные (`ITD5`); соответствие в `dim_geo_istat.nuts2021` |
| `nace_code`, `classification` | Код отрасли и какая это классификация (D7) |
| `freq`, `period`, `period_label` | Частота (`M`/`Q`/`A`), дата начала периода, исходная метка периода |
| `indicator`, `unit`, `base_year` | Показатель (расшифровка в `dim_indicator*`), единица, базовый год индекса (2021 для индексов, 2020 для цепных объёмов) |
| `adjustment` | `NSA` (сырые), `CA` (календарь), `SCA` (сезонность и календарь) (D8) |
| `sex`, `age`, `emp_status` | Разбивки LFS и занятости (`EMP`, `SAL`, `SELF`) |
| `market` | Рынок оборота ISTAT: `T` всего, `D` внутренний, `E` внешний, `Z` еврозона без Италии, `X` вне еврозоны |
| `size_class`, `legal_form`, `with_employees` | Разбивки ASIA |
| `edition`, `valuation`, `price_basis`, `nonfin_assets`, `employment_type` | Измерения территориальных счетов и занятости ISTAT |
| `value`, `status` | Значение; флаг (`|C` конфиденциально, `i` оценка Eurostat, `p` предварительное, `e` оценка, `u` низкая надёжность) |
| `dl_date`, `source_updated` | Дата выгрузки и метка обновления источника (где есть) |

Колонки, не применимые к набору, пустые. Ключ строки внутри набора: `geo, nace_code, indicator, unit, adjustment, period` + разбивки набора (проверяется на дубли при сборке).

## Покрытие наборов

| Набор | Период | Территория | Отрасль |
|---|---|---|---|
| Eurostat `sts_inpr_m`, `sts_intv_m` | 2022-01…2026-09 | Италия | NACE C и подразделения (оборот: меньше позиций) |
| Eurostat `sts_inpp_m` | 2020-01…2026-10 | Италия | NACE B-E, C и подотрасли, MIG |
| Eurostat `prc_hicp_midx`, `prc_hicp_minr` | 2020-01…2025-12; 2026-01…2026-10 | Италия | общий индекс |
| ISTAT `NIC_B2015`, `NIC_B2025` | 2020-01…2025-12; 2026-01…2026-11 | Италия, Эмилия-Романья (`ITD5`) | общий индекс |
| Eurostat `sts_inlb_q` | 2022-Q1…2026-Q3 | Италия | 60 позиций NACE |
| Eurostat `sbs_r_nuts2021` | 2022–2024 (2024 оценка) | Италия, ЭР | C10…C33 |
| Eurostat `lfst_r_lfe2en2` | 2022–2025 | Италия, ЭР | 12 разделов (C отдельно нет, только B-E) |
| Eurostat `nama_10r_3gva`, `nama_10r_3empers` | 2022–2024 (2024 почти пусто) | Италия, ЭР, 9 провинций | A*10, C отдельно |
| ISTAT `INDXPRODIND_1_6` | 2022-01…2026-09 | Италия | 347 кодов ATECO (до классов) |
| ISTAT `ORDFATT_9/10` | 2022-01…2026-09 | Италия | 150 кодов, рынки D/E/T |
| ISTAT `COE_REG` | 2022…2026-Q2 | 22 региона | только разделы ATECO |
| ISTAT `SBSREG_1` | 2022–2023 | 22 региона | 115 кодов (до C10…C33, торговля по группам) |
| ISTAT `ASIAUE1P_4`, `ASIAULP_6` | 2022–2024 | ЭР и 9 провинций | 329–333 кода, размер и правовая форма |
| ISTAT `TNA1_1/2/5`, `OCCTSEC2010_1/2` | 2022–2024 (отрасли до 2023) | 139 территорий (регионы, провинции) | A*64 (C делится на 9 групп) |

## Movimprese (InfoCamere)

Таблицы DuckDB: `interim.movimprese` (как в источнике), `core.fact_movimprese` (длинный формат: source, dataset, geo = провинция, region, nace_code = секция+дивизион (например C29), classification = ATECO_2007 до 2025 и ATECO_2025 с 2026, freq A/Q, period, period_label, indicator = registered / active / registrations / cessations / balance, unit, legal_form, search_type, value), справочники `core.dim_geo_infocamere_movimprese` (регион, провинция, код ISTAT, NUTS 2021), `core.dim_division_infocamere_movimprese`, `core.dim_legal_form_infocamere_movimprese`. Покрытие: кварталы 2022-Q1…2026-Q3 и 2025 год (Trimestre = 0), `search_type = 'Totale imprese'`; плюс `search_type = 'Artigiane'` на 12 точках (2022-Q1…2023-Q4, 2024-Q1, 2024-Q4, 2025-Q4, 2026-Q3). Artigiane — подмножество Totale: суммировать без фильтра по `search_type` нельзя. Пересборка: `uv run python scripts/etl/build_movimprese.py`, затем `load_duckdb.py`.

## Unioncamere ER: сводка квартала по региону (`UCER_SUMMARY`, D72)

Набор в ядре: `data/interim/ucer_congiuntura_summary.csv` → `core.fact_obs` (`dataset = 'UCER_SUMMARY'`, `geo = 'ITD5'`, `indicator` = один из 7 показателей, `series_detail` = сегмент: регион, 6 секторов, 3 класса размера). 2022-Q1…2026-Q1, 1190 значений; 2026-Q1 — `provisional`. Показатели: `fatturato_yoy`, `fatturato_estero_yoy`, `produzione_yoy`, `ordini_yoy`, `ordini_esteri_yoy` (изменение к тому же кварталу прошлого года, %), `grado_utilizzo_pct` (%), `settimane_produzione` (недели). Пересборка: `extract_ucer_summary.py` (нужен pdftotext), затем `build_core.py`.

## Unioncamere ER: провинциальный опрос (`ucer_prov_survey`)

Файл `data/processed/ucer_prov_survey.csv` (пересборка: `python scripts/etl/extract_ucer_prov.py`, нужен xlrd). Поля: file, file_period, period (YYYY-Qn), table (номер таблицы листа), title, scope (ER), block (пусто = всего, «di cui: ARTIGIANATO» = ремесленные, «SETTORI DI ATTIVITA'» для таблиц 26–28), row_label (название строки как в источнике), column (подпись столбца как в источнике, например «Totale imprese / aumento»), value, sheet, xl_row, xl_col, geo_istat (NUTS 2016: ITD51–ITD59 провинции, ITD5 итог ER; для Romagna и сочетаний пусто), segment. Данные: доли ответов предприятий (%), изменения (%), недели, загрузка мощностей.

## Banca d'Italia: таблицы приложения (`bdi_er_tables`)

Файл `data/interim/bdi_er_tables.csv` (пересборка: `python scripts/etl/extract_bdi_tables.py`). Поля: edition (год доклада), table (aX.Y), title, unit, header (шапка столбцов, сырой текст), context (секция/перенос подписи), row_label, col (порядковый номер столбца), ncols, raw (число как в PDF), value (число; None для «….», «-», «n.d.»). Ключ таблицы: edition + table + title.
