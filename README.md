# Italian Manufacturing Intelligence

Research into changes in Italian manufacturing since 2022, with a focus on Emilia-Romagna.

## Current stage — Data discovery and source audit

Research questions, sector coverage and analysis periods will be finalized after checking data availability and comparability.

## Roadmap

1. Audit official data sources.
2. Define the research question and evaluation criteria.
3. Acquire and document source data.
4. Profile data quality.
5. Clean and standardize data.
6. Build and validate the SQL database.
7. Perform exploratory analysis.
8. Evaluate the research question.
9. Compare findings with external assessments.
10. Build the Tableau dashboard and publish the case study.

Each stage requires a documented output and verification against its acceptance criteria before completion.

## Данные

Сырые данные (`data/raw/`) не хранятся в git. Воспроизведение:

```
uv sync
uv run python scripts/download_raw.py
```

Список файлов, URL, даты выгрузки и SHA-256 — в [`data/raw/MANIFEST.md`](data/raw/MANIFEST.md).

## Подготовка данных (raw → interim → processed → DuckDB)

Слои, схема и решения: [`docs/data_dictionary.md`](docs/data_dictionary.md) и [`docs/decisions.md`](docs/decisions.md). Сборка: скрипты в `scripts/etl/`, порядок запуска описан в словаре данных. Результат — `data/imi.duckdb` и Parquet/CSV в `data/processed/` (в git не хранятся).
