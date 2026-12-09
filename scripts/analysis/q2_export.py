"""Q2: считает таблицы экспорта ER против Италии, сверяет и пишет CSV и Parquet в outputs/q2_export."""

from pathlib import Path

import duckdb

root = Path(__file__).resolve().parents[2]
out = root / "outputs" / "q2_export"
out.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(root / "data" / "imi.duckdb"), read_only=True)
con.execute((root / "sql" / "analysis" / "q2_export.sql").read_text())

tables = {
    "q2_quarterly": "export_quarterly",
    "q2_annual": "export_annual",
    "q2_province": "export_provinces",
}
for view, name in tables.items():
    con.execute(
        f"COPY (SELECT * FROM {view} ORDER BY ALL) TO '{out}/{name}.csv' (HEADER)"
    )
    con.execute(
        f"COPY (SELECT * FROM {view} ORDER BY ALL) TO '{out}/{name}.parquet' (FORMAT parquet)"
    )
    print(name, con.execute(f"SELECT count(*) FROM {view}").fetchone()[0], "строк")
