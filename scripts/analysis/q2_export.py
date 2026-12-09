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
    "q2_subsector": "export_subsectors",
}

# Сверка: Италия = сумма регионов (Трентино один раз) + «регион не указан», все товары, по кварталам
bad = con.execute("""
    WITH r AS (SELECT period, sum(value) v FROM q2_obs WHERE dataset = 'COE_REG' AND nace_code = 'ALL'
               AND geo NOT IN ('ITD10', 'ITD20') AND year >= 2022 GROUP BY 1),
         p AS (SELECT period, sum(value) FILTER (WHERE geo = 'ITNI1') ni, max(value) FILTER (WHERE geo = 'ITTOT') tot
               FROM q2_obs WHERE dataset = 'COE_PROV' AND nace_code = 'ALL' AND year >= 2022 GROUP BY 1)
    SELECT count(*), count(*) FILTER (WHERE abs(r.v + p.ni - p.tot) > 1) FROM r JOIN p USING (period)
""").fetchone()
print(f"сверка Италия = регионы + не указан: {bad[0]} кварталов, расхождений {bad[1]}")
assert bad[0] == 12 and bad[1] == 0, "сумма регионов не сходится с итогом Италии"
for view, name in tables.items():
    con.execute(
        f"COPY (SELECT * FROM {view} ORDER BY ALL) TO '{out}/{name}.csv' (HEADER)"
    )
    con.execute(
        f"COPY (SELECT * FROM {view} ORDER BY ALL) TO '{out}/{name}.parquet' (FORMAT parquet)"
    )
    print(name, con.execute(f"SELECT count(*) FROM {view}").fetchone()[0], "строк")
