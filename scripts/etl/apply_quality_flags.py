"""Создаёт core.v_fact_flagged (sql/quality_flags.sql) и сверяет с таблицами фактов.

Строки не удаляются: число строк в представлении = сумма строк в таблицах фактов,
сумма значений совпадает. Расхождение = ошибка (exit 1).
"""

import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
con = duckdb.connect(str(ROOT / "data/imi.duckdb"))
con.execute((ROOT / "sql/quality_flags.sql").read_text())

src = con.sql(
    "select count(*), count(value), sum(value) from ("
    "select value from core.fact_monthly union all select value from core.fact_quarterly "
    "union all select value from core.fact_annual union all select value from core.fact_movimprese)"
).fetchall()[0]
dst = con.sql(
    "select count(*), count(value), sum(value) from core.v_fact_flagged"
).fetchall()[0]
print("фактов / значений / сумма: ", src, "->", dst)
print("пропуски по причине:")
for r in con.sql(
    "select dataset, missing_reason, count(*) from core.v_fact_flagged where is_missing group by all order by 1, 2"
).fetchall():
    print("  ", r)
print(
    "статусы:",
    con.sql(
        "select status_note, count(*) from core.v_fact_flagged group by 1 order by 1"
    ).fetchall(),
)
print(
    "предварительные периоды (2025+):",
    con.sql(
        "select count(*) from core.v_fact_flagged where is_preliminary_period"
    ).fetchall(),
)
print(
    "граница ATECO 2025:",
    con.sql(
        "select count(*) from core.v_fact_flagged where is_classification_break"
    ).fetchall(),
)

ok = (
    src[0] == dst[0]
    and src[1] == dst[1]
    and abs((src[2] or 0) - (dst[2] or 0)) < 1e-6 * max(1, abs(src[2] or 1))
)
print("сверка:", "ок" if ok else "РАСХОЖДЕНИЕ")
sys.exit(0 if ok else 1)
