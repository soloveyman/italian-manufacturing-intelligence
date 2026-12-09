"""Q6: опрос бизнеса против жёстких данных. Считает таблицы, пишет CSV и Parquet в outputs/q6_survey."""

from pathlib import Path

import duckdb

root = Path(__file__).resolve().parents[2]
out = root / "outputs" / "q6_survey"
out.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(root / "data" / "imi.duckdb"), read_only=True)
con.execute((root / "sql" / "analysis" / "q6_survey.sql").read_text())

tables = {
    "q6_series": "survey_vs_hard_quarterly",
    "q6_lags": "survey_vs_hard_lags",
    "q6_lags_export_2023": "survey_vs_export_2023_2024",
}
for view, name in tables.items():
    con.execute(
        f"COPY (SELECT * FROM {view} ORDER BY ALL) TO '{out}/{name}.csv' (HEADER)"
    )
    con.execute(
        f"COPY (SELECT * FROM {view} ORDER BY ALL) TO '{out}/{name}.parquet' (FORMAT parquet)"
    )
    print(name, con.execute(f"SELECT count(*) FROM {view}").fetchone()[0], "строк")
