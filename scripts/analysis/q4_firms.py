"""Q4: база предприятий C, ER против Италии. Считает таблицы, пишет CSV и Parquet в outputs/q4_firms."""

from pathlib import Path

import duckdb

root = Path(__file__).resolve().parents[2]
out = root / "outputs" / "q4_firms"
out.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(root / "data" / "imi.duckdb"), read_only=True)
con.execute((root / "sql" / "analysis" / "q4_firms.sql").read_text())

tables = {
    "q4_quarterly": "firms_quarterly",
    "q4_divisions": "firms_divisions",
    "q4_crosscheck": "firms_crosscheck",
}
for view, name in tables.items():
    con.execute(
        f"COPY (SELECT * FROM {view} ORDER BY ALL) TO '{out}/{name}.csv' (HEADER)"
    )
    con.execute(
        f"COPY (SELECT * FROM {view} ORDER BY ALL) TO '{out}/{name}.parquet' (FORMAT parquet)"
    )
    print(name, con.execute(f"SELECT count(*) FROM {view}").fetchone()[0], "строк")
