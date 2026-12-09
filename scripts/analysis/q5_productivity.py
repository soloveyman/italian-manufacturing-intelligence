"""Q5: занятость и выработка C, ER против Италии. Считает таблицы, пишет CSV и Parquet в outputs/q5_productivity."""

from pathlib import Path

import duckdb

root = Path(__file__).resolve().parents[2]
out = root / "outputs" / "q5_productivity"
out.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(root / "data" / "imi.duckdb"), read_only=True)
con.execute((root / "sql" / "analysis" / "q5_productivity.sql").read_text())

tables = {
    "q5_productivity": "productivity_er_vs_italy",
    "q5_provinces": "productivity_provinces",
    "q5_crosscheck": "productivity_crosscheck",
    "q5_employment_sbs": "employment_enterprise_stats",
}
for view, name in tables.items():
    con.execute(
        f"COPY (SELECT * FROM {view} ORDER BY ALL) TO '{out}/{name}.csv' (HEADER)"
    )
    con.execute(
        f"COPY (SELECT * FROM {view} ORDER BY ALL) TO '{out}/{name}.parquet' (FORMAT parquet)"
    )
    print(name, con.execute(f"SELECT count(*) FROM {view}").fetchone()[0], "строк")
