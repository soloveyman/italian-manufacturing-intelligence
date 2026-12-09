"""Английская версия таблиц Tableau: читает русские файлы из tableau/ru, пишет английские CSV и Parquet в tableau/.
Подписи, названия колонок и пометки переводятся по словарям; неизвестное значение останавливает запуск.
Числа не меняются: скрипт сверяет число строк и значения колонки Value с русской версией.
Запуск (после scripts/tableau/*.py): uv run python scripts/tableau/translate_en.py
"""

from pathlib import Path

import duckdb
import pandas as pd

root = Path(__file__).resolve().parents[2]
RU = root / "tableau" / "ru"
EN = root / "tableau"
con = duckdb.connect()
db = duckdb.connect(str(root / "data" / "imi.duckdb"), read_only=True)

COLS = {
    "Период": "Period",
    "Год": "Year",
    "Квартал": "Quarter",
    "Частота": "Frequency",
    "Территория": "Territory",
    "Уровень территории": "Territory level",
    "Отрасль / сегмент": "Industry / segment",
    "Тип разреза": "Breakdown type",
    "Показатель": "Indicator",
    "Значение": "Value",
    "Единица": "Unit",
    "Происхождение значения": "Value origin",
    "Тип значения": "Value type",
    "Поправка": "Adjustment",
    "Источник": "Source",
    "Статус данных": "Data status",
    "Примечание": "Note",
    "Группа ISTAT": "ISTAT group",
    "Отрасль": "Industry",
    "Код дивизиона": "Division code",
    "Классификация": "Classification",
    "Пара": "Pair",
    "Сдвиг, кварталов": "Lag (quarters)",
    "Период опроса": "Survey period",
    "Период данных": "Hard-data period",
    "Год опроса": "Survey year",
    "Значение опроса": "Survey value",
    "Значение жёстких данных": "Hard-data value",
    "Разность опрос минус данные (расчётная)": "Survey minus hard data (derived)",
    "Знаки совпали (расчётная)": "Signs agree (derived)",
    "Окно": "Window",
    "Число кварталов": "Number of quarters",
    "Корреляция": "Correlation",
    "Совпало знаков (кварталов)": "Quarters with the same sign",
    "Средняя разность опрос минус данные": "Average survey minus hard data (pp)",
}
TERR = {
    "Болонья": "Bologna",
    "Италия": "Italy",
    "Модена": "Modena",
    "Парма": "Parma",
    "Пьяченца": "Piacenza",
    "Равенна": "Ravenna",
    "Реджо-нель-Эмилия": "Reggio nell'Emilia",
    "Римини": "Rimini",
    "Феррара": "Ferrara",
    "Форли-Чезена": "Forlì-Cesena",
    "Эмилия-Романья": "Emilia-Romagna",
}
LEVEL = {"Провинция": "Province", "Регион": "Region", "Страна": "Country"}
FREQ = {"год": "Annual", "квартал": "Quarterly", "месяц": "Monthly"}
ORIGIN = {"исходная": "Raw", "расчётная": "Derived"}
ADJ = {
    "без поправки": "Not adjusted",
    "нет": "n/a",
    "сезонно скорректированный": "Seasonally adjusted",
}
STATUS = {"окончательные": "Final", "предварительные": "Preliminary"}
VTYPE = {
    "доля ответов, %": "Survey response share, %",
    "изменение г/г, %": "Year-on-year change, %",
    "индекс": "Index",
    "индекс, 2022=100": "Index, 2022=100",
    "номинал": "Nominal (current prices)",
    "опрос": "Survey",
    "разность": "Difference",
    "реальные цены": "Real (constant prices)",
    "реестр: состояние на конец квартала": "Register stock at quarter end",
    "часы": "Hours",
    "человек": "Persons",
}
UNIT = {
    "%": "%",
    "евро": "EUR",
    "индекс, 2021=100": "index, 2021=100",
    "индекс, 2022-Q1=100": "index, 2022-Q1=100",
    "индекс, 2022=100": "index, 2022=100",
    "млн евро": "EUR million",
    "п.п.": "pp",
    "тыс.": "thousand",
    "тыс. евро": "EUR thousand",
    "тыс. часов": "thousand hours",
    "тыс. человек": "thousand persons",
    "фирм": "firms",
    "человек": "persons",
}
BREAK = {"всего": "Total", "отрасль": "Industry", "размер": "Size class"}
CLS = {"ATECO_2007": "ATECO 2007", "ATECO_2025": "ATECO 2025"}
YN = {"да": "Yes", "нет": "No"}
WIN = {
    "2022–2024 (как в расчётах)": "2022–2024 (as in the main calculations)",
    "все доступные кварталы": "all available quarters",
}
PAIR = {
    "Иностранный оборот: опрос (г/г) против экспорта обработки ER (г/г)": "Foreign turnover: survey (y/y) vs Emilia-Romagna manufacturing exports (y/y)",
    "Производство: баланс опроса (кв/кв) против выпуска Италии без поправки (кв/кв)": "Production: survey balance (q/q) vs Italy output, not seasonally adjusted (q/q)",
    "Производство: опрос (г/г) против выпуска Италии (г/г)": "Production: survey (y/y) vs Italy output (y/y)",
    "Справочно: баланс опроса (кв/кв) против выпуска Италии с поправкой (кв/кв)": "Reference: survey balance (q/q) vs Italy output, seasonally adjusted (q/q)",
}
IND = {
    "Автомобили и прицепы": "Motor vehicles and trailers",
    "Бумага": "Paper",
    "Все отрасли": "All industries",
    "Все отрасли, не классифицировано": "All industries, unclassified",
    "Дерево": "Wood products",
    "Кожа и обувь": "Leather and footwear",
    "Кокс и нефтепродукты": "Coke and refined petroleum",
    "Компьютеры, электроника, оптика": "Computers, electronics, optics",
    "Машины и оборудование": "Machinery and equipment",
    "Мебель": "Furniture",
    "Металлоизделия": "Fabricated metal products",
    "Напитки": "Beverages",
    "Неметаллические минералы (в т.ч. керамика)": "Non-metallic minerals (incl. ceramics)",
    "Обрабатывающая промышленность, всего": "Manufacturing, total",
    "Одежда": "Wearing apparel",
    "Основные металлы": "Basic metals",
    "Печать": "Printing",
    "Пищевая": "Food products",
    "Прочая обработка": "Other manufacturing",
    "Прочий транспорт": "Other transport equipment",
    "Резина и пластик": "Rubber and plastics",
    "Ремонт и монтаж машин": "Repair and installation of machinery",
    "Табак": "Tobacco",
    "Текстиль": "Textiles",
    "Фармацевтика": "Pharmaceuticals",
    "Химия": "Chemicals",
    "Электрооборудование": "Electrical equipment",
    "Все секторы (итого)": "All sectors (total)",
    "Все товары": "All goods",
    "Вся промышленность (узко)": "Industry, narrow definition (survey)",
    "Дерево и мебель": "Wood and furniture",
    "Дерево, бумага, печать": "Wood, paper, printing",
    "Добыча": "Mining and quarrying",
    "Кожа, аксессуары, обувь": "Leather, accessories, footwear",
    "Малые 1–9 занятых": "Micro firms (1–9 employees)",
    "Машины, электротехника, транспорт": "Machinery, electrical and transport equipment",
    "Металлы и металлоизделия": "Metals and metal products",
    "Металлы и минералы": "Metals and minerals",
    "Обработка (C)": "Manufacturing (C)",
    "Обработка без фармацевтики": "Manufacturing excl. pharmaceuticals",
    "Пищевая и напитки": "Food and beverages",
    "Пищевая, напитки, табак": "Food, beverages, tobacco",
    "Промышленность B–E (включает обработку)": "Industry B–E (incl. manufacturing)",
    "Прочая обработка и ремонт": "Other manufacturing and repair",
    "Прочие виды деятельности": "Other activities",
    "Резина, пластик, неметаллические минералы": "Rubber, plastics, non-metallic minerals",
    "Сельское хозяйство, лес, рыба": "Agriculture, forestry, fishing",
    "Средне-малые 10–49 занятых": "Small firms (10–49 employees)",
    "Средние 50–499 занятых": "Medium firms (50–499 employees)",
    "Текстиль и одежда": "Textiles and apparel",
    "Текстиль, одежда, кожа, обувь": "Textiles, apparel, leather, footwear",
    "Транспортные средства": "Transport equipment",
    "Энергия, отходы": "Energy and waste",
    "в т.ч. керамика (входит в резину, пластик, минералы)": "o/w ceramics (included in rubber, plastics, minerals)",
}
INDIC = {
    "Вклад в годовой рост экспорта Эмилии-Романьи": "Contribution to Emilia-Romagna annual export growth",
    "Вклад в рост экспорта Эмилии-Романьи к тому же кварталу прошлого года": "Contribution to Emilia-Romagna export growth, y/y",
    "Вклад в рост экспорта обработки к тому же кварталу прошлого года": "Contribution to manufacturing export growth, y/y",
    "Выпуск, изменение к прошлому кварталу, без поправки": "Output, change vs previous quarter, not seasonally adjusted",
    "Выпуск, изменение к прошлому кварталу, с поправкой": "Output, change vs previous quarter, seasonally adjusted",
    "Выпуск, изменение к тому же кварталу прошлого года": "Output, change vs same quarter of previous year",
    "Выработка (текущие цены) на занятого, рост к прошлому году, %": "Labour productivity per person (current prices), growth vs previous year",
    "Выработка за час, цены 2020, евро": "Labour productivity per hour worked, 2020 prices",
    "Выработка на занятого, текущие цены, тыс. евро": "Labour productivity per person, current prices",
    "Выработка на занятого, цены 2020, тыс. евро": "Labour productivity per person, 2020 prices",
    "Действующие фирмы, рост к тому же кварталу прошлого года": "Active firms, change vs same quarter of previous year",
    "Добавленная стоимость, в ценах предыдущего года": "Value added, previous-year prices",
    "Добавленная стоимость, текущие цены": "Value added, current prices",
    "Добавленная стоимость, цены 2020 года": "Value added, 2020 prices",
    "Доля в экспорте Эмилии-Романьи": "Share of Emilia-Romagna exports",
    "Доля в экспорте обработки, %": "Share of manufacturing exports",
    "Доля в экспорте региона, %": "Share of regional exports",
    "Доля дивизиона в действующих фирмах обработки, %": "Division share of active manufacturing firms",
    "Доля неклассифицированных в действующих, %": "Share of unclassified firms among active firms",
    "Доля промышленности (B–E) в занятости, %": "Industry (B–E) share of total employment",
    "Доля ремесленных в действующих, %": "Artisan firms share of active firms",
    "Занятые в промышленности (B–E), рост к прошлому году, %": "Persons employed in industry (B–E), growth vs previous year",
    "Занятые в промышленности (B–E), тыс. человек": "Persons employed in industry (B–E)",
    "Занятые во всех отраслях, тыс. человек": "Persons employed, all industries",
    "Занятые, рост к прошлому году, %": "Persons employed, growth vs previous year",
    "Занятые, тыс. человек": "Persons employed",
    "Занятые, человек": "Persons employed (enterprise statistics)",
    "Изменение доли к 2022 году, п.п.": "Change in share vs 2022",
    "Индекс выпуска (2021=100)": "Output index (2021=100)",
    "Индекс выпуска, 2022=100 (среднее за квартал)": "Output index, 2022=100 (quarterly average)",
    "Индекс структурных сдвигов к 2022 году, п.п.": "Structural change index vs 2022",
    "Индекс цен производителей, обработка (2021=100)": "Producer price index, manufacturing (2021=100)",
    "Индекс: действующие фирмы (2022-Q1 = 100)": "Index: active firms (2022-Q1 = 100)",
    "Индекс: занятые (2022 = 100)": "Index: persons employed (2022 = 100)",
    "Индекс: занятые в промышленности B–E (2022 = 100)": "Index: persons employed in industry B–E (2022 = 100)",
    "Индекс: зарегистрированные фирмы (2022-Q1 = 100)": "Index: registered firms (2022-Q1 = 100)",
    "Индекс: отработанные часы (2022 = 100)": "Index: hours worked (2022 = 100)",
    "Индекс: реальная выработка на занятого (2022 = 100)": "Index: real labour productivity per person (2022 = 100)",
    "Индекс: реальная добавленная стоимость (2022 = 100)": "Index: real value added (2022 = 100)",
    "Опрос: баланс производства (рост минус спад)": "Survey: production balance (increase minus decrease)",
    "Опрос: доля предприятий, отметивших рост производства (к прошлому кварталу)": "Survey: share of firms reporting higher production (vs previous quarter)",
    "Опрос: доля предприятий, отметивших спад производства (к прошлому кварталу)": "Survey: share of firms reporting lower production (vs previous quarter)",
    "Опрос: иностранный оборот, изменение к тому же кварталу прошлого года": "Survey: foreign turnover, change vs same quarter of previous year",
    "Опрос: производство, изменение к тому же кварталу прошлого года": "Survey: production, change vs same quarter of previous year",
    "Отработанные часы, тыс.": "Hours worked",
    "Производство, изменение к тому же кварталу прошлого года (опрос)": "Production, change vs same quarter of previous year (survey)",
    "Рабочие места, тыс.": "Jobs",
    "Разрыв: Эмилия-Романья (опрос) минус Италия (выпуск)": "Gap: Emilia-Romagna (survey) minus Italy (output)",
    "Рост экспорта к прошлому году, % (тот же доклад)": "Export growth vs previous year (same report)",
    "Число фирм: действующие": "Number of firms: active",
    "Число фирм: действующие ремесленные": "Number of firms: active artisan",
    "Число фирм: действующие, все отрасли": "Number of firms: active, all industries",
    "Число фирм: действующие, отрасль не указана": "Number of firms: active, industry not specified",
    "Число фирм: зарегистрированные": "Number of firms: registered",
    "Эквивалент полной занятости, тыс.": "Full-time equivalent employment",
    "Экспорт": "Exports",
    "Экспорт за год (сумма 4 кварталов)": "Exports, annual (sum of 4 quarters)",
    "Экспорт за год в ценах 2021 года": "Exports, annual, 2021 prices",
    "Экспорт за год в ценах 2021 года, рост к прошлому году": "Exports, annual, 2021 prices, growth vs previous year",
    "Экспорт за год, рост к прошлому году": "Exports, annual, growth vs previous year",
    "Экспорт к 2022 году, %": "Exports, growth vs 2022",
    "Экспорт, евро": "Exports",
    "Экспорт, изменение к тому же кварталу прошлого года": "Exports, change vs same quarter of previous year",
    "Экспорт, млн евро (итоговая оценка)": "Exports, final estimate",
    "Экспорт, млн евро (первая оценка доклада)": "Exports, first estimate (report)",
    "Экспорт, рост к тому же кварталу прошлого года": "Exports, change vs same quarter of previous year",
}
PFX_RU = "С 2026-Q1 новая классификация, сопоставимость с 2025 не проверена. "
PFX_EN = (
    "From 2026-Q1 a new classification applies; comparability with 2025 not checked. "
)
NOTE = {
    "": "",
    "(экспорт группы − год назад) / экспорт обработки год назад; скрытые группы (CD, CJ) в сумму не входят": "(group exports − year-ago) / year-ago manufacturing exports; suppressed groups (CD, CJ) are not in the sum",
    "(экспорт провинции − год назад) / экспорт региона год назад; сумма по провинциям = рост региона": "(province exports − year-ago) / year-ago regional exports; the sum over provinces = regional growth",
    "(экспорт провинции − прошлый год) / экспорт региона в прошлом году": "(province exports − previous year) / regional exports in previous year",
    "В текущих ценах; округлено до 0,1": "Current prices; rounded to 0.1",
    "Выработка года / выработка 2022 × 100": "Productivity of the year / productivity of 2022 × 100",
    "Год / 2022 × 100": "Year / 2022 × 100",
    "Год / прошлый год − 1": "Year / previous year − 1",
    "ДС в текущих ценах / занятые": "Value added at current prices / persons employed",
    "ДС в ценах 2020 / занятые": "Value added at 2020 prices / persons employed",
    "ДС в ценах 2020 / отработанные часы": "Value added at 2020 prices / hours worked",
    "ДС года / ДС 2022 × 100": "Value added of the year / value added of 2022 × 100",
    "Действующие дивизиона / действующие обработки (C)": "Active firms in the division / active firms in manufacturing (C)",
    "Действующие ремесленные / действующие": "Active artisan firms / active firms",
    "Доля «рост» минус доля «спад»": "Share of 'increase' minus share of 'decrease'",
    "Доля года − доля 2022": "Share of the year − share of 2022",
    "Другое определение занятости: сравнивать изменения, не уровни": "Different employment definition: compare changes, not levels",
    "Занятые / занятые прошлого года − 1": "Persons employed / persons employed in previous year − 1",
    "Занятые B–E / занятые всего": "Persons employed in B–E / total persons employed",
    "Занятые года / занятые 2022 × 100": "Persons employed in the year / persons employed in 2022 × 100",
    "Индекс квартала / индекс того же квартала год назад − 1": "Index of the quarter / index of the same quarter a year earlier − 1",
    "Исходный месячный индекс": "Original monthly index",
    "Итоговая оценка года / итоговая оценка 2022 − 1": "Final estimate of the year / final estimate of 2022 − 1",
    "Итоговая оценка сектора / итоговая оценка «Все секторы»": "Final estimate of the sector / final estimate of 'All sectors'",
    "Квартал / тот же квартал годом ранее − 1": "Quarter / same quarter a year earlier − 1",
    "Квартальная сумма": "Quarterly total",
    "Квартальная сумма, без сезонной поправки": "Quarterly total, not seasonally adjusted",
    "Квартальная сумма, номинал. Нет значения = данные скрыты ISTAT (конфиденциальность)": "Quarterly total, nominal. Missing value = suppressed by ISTAT (confidentiality)",
    "Национальный индекс (проверка: годовое среднее по месяцам)": "National index (annual average of monthly values)",
    "Не входят в обработку; рост этой группы занижает отраслевые счётчики": "Not part of manufacturing; growth of this group understates industry counts",
    "Неклассифицированные / действующие всех отраслей": "Unclassified / active firms in all industries",
    "Номинальная выработка / выработка прошлого года − 1": "Nominal productivity / previous-year productivity − 1",
    "Обработка (C) минус фармацевтика (CF)": "Manufacturing (C) minus pharmaceuticals (CF)",
    "Опрос предприятий: «узкая» промышленность, не чистая обработка (C); уровня нет, публикуется сразу г/г": "Business survey: narrowly defined industry, not pure manufacturing (C); no level, published directly as y/y",
    "Опрос против индекса: сопоставляй знак и динамику, не уровни": "Survey vs index: compare sign and direction, not levels",
    "Опрос тоже без поправки, поэтому кв/кв сравнивается с рядом без поправки": "The survey is not seasonally adjusted either, so q/q is compared with the unadjusted series",
    "Оценка по опросу": "Survey estimate",
    "Оценка по опросу, для региона с погрешностью; не чистая обработка": "Survey estimate with sampling error for the region; not pure manufacturing",
    "Первая оценка, пересмотра ещё нет": "First estimate, not yet revised",
    "Реальный экспорт / реальный экспорт прошлого года − 1": "Real exports / previous-year real exports − 1",
    "Рост за год из доклада следующего года": "Growth for the year from the next year's report",
    "Состояние на конец квартала": "Stock at the end of the quarter",
    "Справочно": "For reference",
    "Среднее по ответам предприятий; в сводке округлено до 0,1": "Average of firms' answers; rounded to 0.1 in the summary",
    "Среднее трёх месяцев / среднее за 2022 год × 100": "Average of three months / average of 2022 × 100",
    "Среднее трёх месяцев квартала / то же год назад − 1": "Average of the quarter's three months / same a year earlier − 1",
    "Сумма |доля − доля 2022| по 18 секторам / 2": "Sum of |share − share in 2022| over 18 sectors / 2",
    "Сумма дивизионов C10–C33; итоговой строки в источнике нет": "Sum of divisions C10–C33; the source has no total row",
    "Сумма по всем отраслям": "Sum over all industries",
    "Таблица по провинциям; до 2025-Q4": "Provincial table; up to 2025-Q4",
    "Только 2022–2023": "2022–2023 only",
    "Только полные годы": "Full years only",
    "Только полные годы с данными за все 4 квартала": "Full years only, with data for all 4 quarters",
    "Только регион и Италия": "Region and Italy only",
    "Уровень Y+1 из доклада Y+2 / (1 + рост Y+1 / 100); пересмотр уровня": "Level of year Y+1 from report Y+2 / (1 + growth of Y+1 / 100); revised level",
    "Уровень года из доклада следующего года; 2025 — из доклада 2026": "Level of the year from the next year's report; 2025 from the 2026 report",
    "Фирмы квартала / фирмы 2022-Q1 × 100": "Firms in the quarter / firms in 2022-Q1 × 100",
    "Часы года / часы 2022 × 100": "Hours of the year / hours of 2022 × 100",
    "Человек, не рабочие места": "Persons, not jobs",
    "Экспорт / индекс цен производителей Италии (C, 2021=100) × 100; национальный индекс как прокси": "Exports / Italian producer price index (C, 2021=100) × 100; national index used as a proxy",
    "Экспорт группы / экспорт обработки (C); без скрытых групп сумма долей меньше 100%": "Group exports / manufacturing exports (C); with suppressed groups the shares sum to less than 100%",
    "Экспорт провинции / экспорт региона": "Province exports / regional exports",
    "Опрос предприятий: «узкая» промышленность, не чистая обработка (C); уровня нет, публикуется сразу г/г ": "",
}
# источник: (базовое имя, детали)
SRC = {
    "Banca d'Italia": ("Banca d'Italia", ""),
    "Банка Италии": ("Banca d'Italia", ""),
    "Eurostat": ("Eurostat", ""),
    "Eurostat, опрос рабочей силы": ("Eurostat", "Labour force survey"),
    "Eurostat: занятые в местных единицах (не предприятия)": (
        "Eurostat",
        "Structural business statistics: persons employed in local units (not enterprises)",
    ),
    "ISTAT": ("ISTAT", ""),
    "ISTAT + Eurostat": ("ISTAT + Eurostat", ""),
    "ISTAT ASIA: занятые в предприятиях": (
        "ISTAT",
        "ASIA business register: persons employed in enterprises",
    ),
    "ISTAT, региональные счета": ("ISTAT", "Regional accounts"),
    "Movimprese (палаты, InfoCamere)": (
        "InfoCamere (Movimprese)",
        "Chambers of commerce business register",
    ),
    "Unioncamere + Eurostat": ("Unioncamere + Eurostat", ""),
    "Unioncamere Эмилия-Романья": ("Unioncamere Emilia-Romagna", ""),
}
# итальянские оригиналы названий
IT_BDI = {
    "Пищевая, напитки, табак": "Prodotti alimentari, bevande e tabacco",
    "Текстиль и одежда": "Prodotti tessili e dell’abbigliamento",
    "Кожа, аксессуары, обувь": "Pelli, accessori e calzature",
    "Дерево, бумага, печать": "Legno e prodotti in legno; carta e stampa",
    "Кокс и нефтепродукты": "Coke e prodotti petroliferi raffinati",
    "Химия": "Sostanze e prodotti chimici",
    "Фармацевтика": "Articoli farm., chimico-medicinali e botanici",
    "Резина, пластик, неметаллические минералы": "Gomma, materie plast., minerali non metal.",
    "Металлы и металлоизделия": "Metalli di base e prodotti in metallo",
    "Компьютеры, электроника, оптика": "Computer, apparecchi elettronici e ottici",
    "Электрооборудование": "Apparecchi elettrici",
    "Машины и оборудование": "Macchinari e apparecchi n.c.a.",
    "Транспортные средства": "Mezzi di trasporto",
    "Прочая обработка и ремонт": "Prodotti delle altre attività manifatturiere",
    "Сельское хозяйство, лес, рыба": "Prodotti dell’agricoltura, silvicoltura e pesca",
    "Добыча": "Prodotti dell’estrazione di minerali da cave e miniere",
    "Энергия, отходы": "Energia, trattamento dei rifiuti e risanamento",
    "Прочие виды деятельности": "Prodotti delle altre attività",
    "Все секторы (итого)": "Totale",
    "в т.ч. керамика (входит в резину, пластик, минералы)": "di cui: materiali da costruzione in terracotta",
}
IT_UCER = {
    "Вся промышленность (узко)": "Emilia-Romagna (totale industria in senso stretto)",
    "Пищевая и напитки": "Industrie alimentari e delle bevande",
    "Дерево и мебель": "Industrie del legno e del mobile",
    "Машины, электротехника, транспорт": "Industrie meccaniche, elettriche e mezzi di trasporto",
    "Текстиль, одежда, кожа, обувь": "Industrie tessili, abbigliamento, cuoio, calzature",
    "Металлы и минералы": "Industrie trattamento metalli e minerali metalliferi",
    "Прочая обработка": "Altre industrie manifatturiere",
    "Малые 1–9 занятых": "Imprese minori (1-9 dipendenti)",
    "Средне-малые 10–49 занятых": "Imprese piccole (10-49 dipendenti)",
    "Средние 50–499 занятых": "Imprese medie (50-499 dipendenti)",
}


def tr(d, name, v):
    if v is None:
        return None
    s = str(v)
    if s not in d:
        raise SystemExit(f"нет перевода для {name}: {s!r}")
    return d[s]


def note(v):
    if v is None:
        return None
    s = str(v)
    pre = ""
    if s.startswith(PFX_RU):
        pre, s = PFX_EN, s[len(PFX_RU) :]
    if s not in NOTE:
        raise SystemExit(f"нет перевода примечания: {s!r}")
    return pre + NOTE[s]


FILES = {
    "01_Производство": "01_Production",
    "02_Экспорт": "02_Exports",
    "03_Структура_экспорта": "03_Export_structure",
    "04_Предприятия": "04_Firms",
    "05_Занятость_и_производительность": "05_Employment_productivity",
    "06_Опрос_и_данные": "06_Survey_vs_hard_data",
    "06_Опрос_и_данные_пары": "06_Survey_vs_hard_data_pairs",
    "06_Опрос_и_данные_корреляции": "06_Survey_vs_hard_data_correlations",
}
VALCOL = {
    "06_Опрос_и_данные_пары": [
        "Значение опроса",
        "Значение жёстких данных",
        "Разность опрос минус данные (расчётная)",
    ],
    "06_Опрос_и_данные_корреляции": [
        "Корреляция",
        "Средняя разность опрос минус данные",
    ],
}
CATS = {
    "Территория": TERR,
    "Уровень территории": LEVEL,
    "Частота": FREQ,
    "Происхождение значения": ORIGIN,
    "Поправка": ADJ,
    "Статус данных": STATUS,
    "Тип значения": VTYPE,
    "Единица": UNIT,
    "Тип разреза": BREAK,
    "Классификация": CLS,
    "Знаки совпали (расчётная)": YN,
    "Окно": WIN,
    "Пара": PAIR,
    "Отрасль / сегмент": IND,
    "Отрасль": IND,
    "Показатель": INDIC,
}

summary = []
for ru_name, en_name in FILES.items():
    f = f"{RU}/{ru_name}.parquet"
    df = con.execute(f"select * from '{f}'").fetchdf()
    rows_n = len(df)
    ru_cols = list(df.columns)
    out = df.copy()
    for c in ru_cols:
        if c in CATS:
            out[c] = [tr(CATS[c], c, v) if pd.notna(v) else None for v in df[c]]
    if "Примечание" in ru_cols:
        out["Примечание"] = [note(v) if pd.notna(v) else None for v in df["Примечание"]]
    if "Источник" in ru_cols:
        det = []
        src = []
        for v in df["Источник"]:
            b, d = SRC[v]
            src.append(b)
            det.append(d or None)
        out["Источник"] = src
        out.insert(ru_cols.index("Источник") + 1, "Source detail", det)
    if ru_name in ("01_Производство", "03_Структура_экспорта"):
        m = IT_UCER if ru_name == "01_Производство" else IT_BDI
        orig = []
        for sec, s in zip(df["Отрасль / сегмент"], df["Источник"]):
            keep = (
                (s == "Unioncamere Эмилия-Романья")
                if ru_name == "01_Производство"
                else (s == "Банка Италии")
            )
            orig.append(m[sec] if keep else None)
        out.insert(
            ru_cols.index("Отрасль / сегмент") + 1, "Original name (Italian)", orig
        )
    out = out.rename(columns=COLS)
    con.register("o", out)
    dcols = [
        c for c in ("Period", "Survey period", "Hard-data period") if c in out.columns
    ]
    sel = (
        "select * replace ("
        + ", ".join(f'cast("{c}" as date) as "{c}"' for c in dcols)
        + ") from o"
        if dcols
        else "select * from o"
    )
    con.execute(f"copy ({sel}) to '{EN}/{en_name}.csv' (header)")
    con.execute(f"copy ({sel}) to '{EN}/{en_name}.parquet' (format parquet)")
    # сверка чисел и строк с русской версией
    chk = []
    cols = VALCOL.get(ru_name, ["Значение"])
    for c in cols:
        a = con.execute(
            f'select count(*), count("{c}"), coalesce(sum("{c}"),0) from \'{f}\''
        ).fetchone()
        b = con.execute(
            f'select count(*), count("{COLS[c]}"), coalesce(sum("{COLS[c]}"),0) from \'{EN}/{en_name}.parquet\''
        ).fetchone()
        assert a == b, f"{en_name}: {c} {a} != {b}"
        chk.append((c, a[0], a[1], round(a[2], 4)))
    # построчное совпадение значений (порядок сохранён)
    for c in cols:
        r = con.execute(f"""select count(*) from (select row_number() over () rn, "{c}" v from '{f}') a
            join (select row_number() over () rn, "{COLS[c]}" v from '{EN}/{en_name}.parquet') b using (rn)
            where a.v is distinct from b.v""").fetchone()[0]
        assert r == 0, f"{en_name}: {c}: {r} строк различаются"
    summary.append((en_name, rows_n, chk[0][2], chk[0][3]))

# ---------- справочники ----------
ref = {}
ter = con.execute(f"select * from '{RU}/00_Справочник_Территории.parquet'").fetchdf()
ITN = {"Italy": "Italia", "Forlì-Cesena": "Forlì-Cesena"}
ref["00_Ref_Territories"] = con.execute("select 1").fetchdf()
rows = []
for _, r in ter.iterrows():
    en = TERR[r["Территория"]]
    rows.append(
        (
            en,
            ITN.get(en, en),
            TERR[r["Регион"]],
            LEVEL[r["Уровень"]],
            TERR[r["Группа для сравнения"]],
        )
    )
ref["00_Ref_Territories"] = (
    "Territory,Italian name,Region,Level,Comparison group",
    rows,
)
ind = con.execute(f"select * from '{RU}/00_Справочник_Отрасли.parquet'").fetchdf()
it_lab = dict(
    db.execute(
        "select nace_code, division_label from core.dim_division_infocamere_movimprese where classification='ATECO_2007' and nace_code like 'C%'"
    ).fetchall()
)
nace = dict(
    db.execute(
        "select nace_code, label_en from core.dim_nace_r2 where nace_code like 'C%' and length(nace_code)<=3"
    ).fetchall()
)
rows = [
    (
        r["Код отрасли"],
        IND[r["Отрасль"]],
        nace[r["Код отрасли"]],
        it_lab.get(r["Код отрасли"]) or "",
    )
    for _, r in ind.iterrows()
]
ref["00_Ref_Industries"] = (
    "Industry code,Industry,Official name (NACE Rev. 2),Italian name (ATECO 2007; as published, some names are truncated in the source)",
    rows,
)
ref["00_Ref_Sources"] = (
    "Source,What it provides,Frequency,Official name",
    [
        (
            "Eurostat",
            "EU statistics: output index, value added, employment, producer prices",
            "Annual and monthly",
            "Eurostat",
        ),
        (
            "ISTAT",
            "Italian national statistics: exports by region and province, regional accounts, enterprise statistics",
            "Quarterly and annual",
            "Istituto nazionale di statistica",
        ),
        (
            "Banca d'Italia",
            "Emilia-Romagna exports by sector (annual regional report)",
            "Annual",
            "Banca d'Italia",
        ),
        (
            "InfoCamere (Movimprese)",
            "Chambers of commerce business register: active and registered firms",
            "Quarterly",
            "InfoCamere — Movimprese",
        ),
        (
            "Unioncamere Emilia-Romagna",
            "Quarterly business survey: production and turnover, y/y",
            "Quarterly",
            "Unioncamere Emilia-Romagna — Indagine congiunturale",
        ),
    ],
)
ref["00_Ref_Data_status"] = (
    "Data status,Explanation",
    [
        ("Final", "Not expected to be revised in the current cycle"),
        ("Preliminary", "2025–2026: may be revised, interpret with caution"),
    ],
)
VEXP = {
    "Survey response share, %": "Survey: share of firms giving an answer, not a volume",
    "Year-on-year change, %": "Survey: average change vs the same quarter of the previous year",
    "Index": "Index with the base shown in the Unit column",
    "Index, 2022=100": "Index, base year 2022",
    "Nominal (current prices)": "Current prices, no inflation adjustment",
    "Survey": "Business survey answers",
    "Difference": "Difference between two series",
    "Real (constant prices)": "Converted to constant prices",
    "Register stock at quarter end": "Number of firms in the register at quarter end",
    "Hours": "Hours worked",
    "Persons": "Number of persons",
}
ref["00_Ref_Value_types"] = (
    "Value type,Explanation",
    [(k, v) for k, v in VEXP.items()],
)
used = set()
for name in [n for n in FILES.values() if "pairs" not in n and "correlations" not in n]:
    used.update(
        x[0]
        for x in con.execute(
            f"select distinct \"Value type\" from '{EN}/{name}.parquet'"
        ).fetchall()
    )
assert used <= set(VEXP), f"Value type без пояснения: {used - set(VEXP)}"
for name, (hdr, rows) in ref.items():
    cols = hdr.split(",") if isinstance(hdr, str) and "(" not in hdr else None
    cols = (
        [
            c.strip()
            for c in hdr.replace(
                "; as published, some names are truncated in the source)", ")"
            ).split(",")
        ]
        if cols is None
        else cols
    )
    con.execute("drop table if exists rt")
    con.execute("create table rt(" + ", ".join(f'"{c}" varchar' for c in cols) + ")")
    con.executemany("insert into rt values (" + ",".join("?" * len(cols)) + ")", rows)
    con.execute(f"copy rt to '{EN}/{name}.csv' (header)")
    con.execute(f"copy rt to '{EN}/{name}.parquet' (format parquet)")
    summary.append((name, len(rows), None, None))
for s in summary:
    print(s)
