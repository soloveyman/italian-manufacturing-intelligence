"""Пересобирает все таблицы для Tableau из data/imi.duckdb: русские версии (tableau/ru), английские (tableau/) и образцы (tableau/samples).
Запуск: uv run python scripts/tableau/build_all.py
Каждый шаг сам сверяет результат с расчётами в outputs/ и останавливается при расхождении.
"""

import subprocess
import sys
from pathlib import Path

import duckdb

here = Path(__file__).resolve().parent
root = here.parents[1]
steps = [
    "build_reference.py",
    "q1_production.py",
    "q2_export.py",
    "q3_export_structure.py",
    "q4_firms.py",
    "q5_productivity.py",
    "q6_survey.py",
    "translate_en.py",
]
for s in steps:
    print(f"== {s}", flush=True)
    subprocess.run([sys.executable, str(here / s)], check=True, cwd=root)

# образцы: первые 10 строк каждой таблицы с данными и справочники целиком
samples = root / "tableau" / "samples"
samples.mkdir(exist_ok=True)
con = duckdb.connect()
for f in sorted((root / "tableau").glob("*.csv")):
    limit = "" if f.name.startswith("00_") else " limit 10"
    con.execute(
        f"copy (select * from read_csv('{f}', header=true){limit}) to '{samples / f.name}' (header)"
    )
print("образцы:", sorted(p.name for p in samples.glob("*.csv")))
