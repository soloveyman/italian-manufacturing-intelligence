"""Q3: структура экспорта ER по секторам. Считает таблицы, пишет CSV и Parquet в outputs/q3_export_structure."""

from pathlib import Path

import duckdb

root = Path(__file__).resolve().parents[2]
out = root / "outputs" / "q3_export_structure"
out.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(root / "data" / "imi.duckdb"), read_only=True)
con.execute((root / "sql" / "analysis" / "q3_export_structure.sql").read_text())

tables = {
    "q3_shares": "export_sector_shares",
    "q3_crosscheck": "export_sector_crosscheck",
    "q3_totals": "export_sector_totals",
    "q3_revisions": "export_sector_revisions_2024",
    "q3_ceramics": "export_ceramics",
}
for view, name in tables.items():
    con.execute(
        f"COPY (SELECT * FROM {view} ORDER BY ALL) TO '{out}/{name}.csv' (HEADER)"
    )
    con.execute(
        f"COPY (SELECT * FROM {view} ORDER BY ALL) TO '{out}/{name}.parquet' (FORMAT parquet)"
    )
    print(name, con.execute(f"SELECT count(*) FROM {view}").fetchone()[0], "строк")
