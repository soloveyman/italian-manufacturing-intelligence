# Tableau data pack: Emilia-Romagna vs Italy manufacturing

Flat tables built from the project database (`data/imi.duckdb`) for Tableau. Each table was reconciled with the calculations in the main analysis before export. The same tables with Russian labels are in `ru/`.

## Files

| File | Content | Latest period |
|---|---|---|
| `01_Production` | Output index (Italy), production survey (Emilia-Romagna), value added | 2026-09 (index), 2026-Q1 (survey) |
| `02_Exports` | Exports by quarter and year, Italy / Emilia-Romagna / 9 provinces, growth and contributions, real exports | 2026-Q2 |
| `03_Export_structure` | Export sectors: Banca d'Italia (annual, 2022–2025) and ISTAT (quarterly, 13 industry groups) | 2025 / 2026-Q2 |
| `04_Firms` | Active, registered and artisan firms in manufacturing by 24 divisions | 2026-Q3 |
| `05_Employment_productivity` | Value added, employment, productivity; labour force survey for industry B–E | 2023 (accounts), 2024 (enterprise stats), 2025 (survey) |
| `06_Survey_vs_hard_data` | All survey and hard-data series for Question 6 | 2026-Q1 survey |
| `06_Survey_vs_hard_data_pairs` | Survey in quarter t paired with hard data in t+lag (for scatter plots) | |
| `06_Survey_vs_hard_data_correlations` | Our correlations, to check Tableau's own | |
| `00_Ref_*` | Lookup tables: territories, industries, sources, data status, value types | |

CSV files are UTF-8; Parquet copies are provided for tools that read them.

## Rebuild

The data files are not stored in git (the project keeps data out of the repository). They are rebuilt from the project database:

```bash
uv run python scripts/tableau/build_all.py
```

The script writes the English tables to `tableau/`, the Russian versions to `tableau/ru/` and 10-row samples to `tableau/samples/`. Every step reconciles its table with the calculations in `outputs/` and stops on any difference.

## Common columns

- **Period** (date, start of the quarter / year / month), **Year**, **Quarter**, **Frequency**.
- **Territory**, **Territory level** (Country / Region / Province), **Industry / segment**.
- **Indicator** (what the row measures), **Value**, **Unit**.
- **Value origin**: `Raw` = value taken from the source; `Derived` = calculated by us (growth rates, shares, indices). Recalculate Derived rows from Raw rows in Tableau to check them.
- **Value type**: Nominal / Real / Index / Survey / Persons, etc. (see `00_Ref_Value_types`). **Adjustment**: Seasonally adjusted / Not adjusted / n/a.
- **Source** (base name, join key to `00_Ref_Sources`), **Source detail**, **Data status** (Final / Preliminary: all of 2025–2026 is Preliminary).
- **Original name (Italian)** in `01` and `03`: the official Italian name of the survey segment or Banca d'Italia sector.
- **Classification** in `04`: ATECO 2007 up to 2025-Q4, ATECO 2025 from 2026-Q1 (comparability with 2025 not checked).

## Connect to Tableau

1. Tableau Desktop → Connect → **Text file** → open the CSV. Choose **Extract**.
2. Add each of the six topics (`01`–`06`) as a **separate data source**. Do not join them together: they have different grain and a join creates duplicates. For `06`, use the main series file; `pairs` is only for the scatter plot and `correlations` only for checking.
3. Attach lookups with **Relationships** (not Join) on the Data Source tab: `Territory` → `00_Ref_Territories.Territory`. This adds region, level and comparison group. Attach `00_Ref_Industries` by `Industry` only in `04_Firms`, and on the total rows elsewhere: industry labels in `03` follow other classifications (Banca d'Italia sectors, ISTAT groups).
4. Field types: `Period` as Date; `Territory`, `Indicator`, `Industry`, `Source`, `Data status` as dimensions; `Value` as a measure. `Value` mixes units, so **always filter by `Indicator`** on every sheet.
5. Check a number: rebuild an indicator from the Raw rows in a calculated field and compare with the Derived row of the same indicator (formulas are in the project report for each table).

## Dashboards for the portfolio

Colour code: Emilia-Romagna in the accent colour, Italy in grey; Preliminary data lighter or hatched.

1. **Exports: region vs Italy.** Lines of year-on-year export growth by quarter, 2022–2026, for the region and Italy. Industry filter: All goods / Manufacturing / Manufacturing excl. pharmaceuticals. Below: bars of each province's contribution to regional growth. Filters: industry, year, data status. At a glance: in 2025 the region lagged (+0.72% vs +3.22% for Italy) and in 2026-Q2 nearly caught up.
2. **Export structure by industry.** 100% stacked bars of sector shares 2022–2025 and diverging bars of the change in share (pp). Filters: source (Banca d'Italia or ISTAT), territory for ISTAT. At a glance: food, transport and machinery gained share; metals, pharmaceuticals and ceramics lost it.
3. **Firms.** Index lines of the number of active firms (2022-Q1 = 100), region vs Italy, to 2026-Q3, plus a heat map of 24 divisions × quarters with year-on-year change. Filters: industry, indicator (active / registered). Mark the 2026-Q1 classification change with a reference line. At a glance: about −10% in both, with leather and footwear, pharmaceuticals and apparel falling fastest.
4. **Survey vs hard data.** Top: dual-axis chart of the survey production change and the Italian output change by quarter. Bottom: scatter plot from the pairs file with a parameter for the lag (0, 1, 2 quarters) and a trend line. Filters: pair, lag, survey year (≤ 2024 reproduces our reference window). At a glance: the link is strong within the same quarter (about 0.9) and weakens with a lag, so the survey reflects the present rather than predicting the next quarters.

Employment and productivity (`05`) is not a dashboard: there is no 2025–2026 data for manufacturing, and two years do not make a trend. It can be a single card on dashboard 2.

## Caveats

- The Emilia-Romagna survey covers narrowly defined industry, not pure manufacturing (C); compare direction, not levels.
- Italian names of ATECO divisions in `00_Ref_Industries` are as published by the source; some are truncated there.
- In `03`, suppressed ISTAT groups (coke, electrical equipment in 2024–2025) are left empty, not zero.
- ISTAT's final 2025–2026 trade data are expected on 2026-12-11; export figures may shift.
