"""Unioncamere ER, конъюнктура: сводная таблица квартала (7 показателей × сектора и классы размера) из PDF.

Запуск (нужен pdftotext): python3 scripts/etl/extract_ucer_summary.py
Вход: data/raw/unioncamere_er/congiuntura_industria_*.pdf; выход: data/interim/ucer_congiuntura_summary.csv.
Строки без парсинга (не 7 чисел) попадают в лог как ошибки: ничего не отбрасывается молча.
"""
import csv, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COLS = ["fatturato_yoy", "fatturato_estero_yoy", "produzione_yoy", "grado_utilizzo_pct", "ordini_yoy", "ordini_esteri_yoy", "settimane_produzione"]
LABELS = ["Emilia-Romagna", "Industrie alimentari e delle bevande", "Industrie tessili, abbigliamento, cuoio, calzature",
          "Industrie del legno e del mobile", "Industrie trattamento metalli e minerali metalliferi",
          "Industrie meccaniche, elettriche e mezzi di trasporto", "Altre industrie manifatturiere",
          "Imprese minori (1-9 dipendenti)", "Imprese piccole (10-49 dipendenti)", "Imprese medie (50-499 dipendenti)"]
NUM = r"-?\d+,\d"
rows, problems = [], []
for pdf in sorted((ROOT / "data/raw/unioncamere_er").glob("congiuntura_industria_*.pdf")):
    q = re.search(r"(\d{4}-Q\d)", pdf.name).group(1)
    txt = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    page = next((p for p in txt.split("\f") if "Congiuntura industriale nel trimestre in Emilia-Romagna" in p and "Settimane di" in p and "Grado di" in p), None)
    if page is None:
        problems.append((q, "страница сводной таблицы не найдена")); continue
    for lab in LABELS:
        m = re.search(r"^\s*" + re.escape(lab) + r"\s+(.*)$", page, re.M)
        if not m: problems.append((q, f"нет строки {lab}")); continue
        nums = re.findall(NUM, m.group(1))
        # у агрегатов «Industrie»/«Classe dimensionale» чисел нет: строки ищем только по меткам из LABELS
        if len(nums) == 7: vals = nums
        elif len(nums) == 3 and lab == "Emilia-Romagna": problems.append((q, f"{lab}: {len(nums)} чисел")); continue
        else: problems.append((q, f"{lab}: {len(nums)} чисел в строке: {m.group(1).strip()}")); continue
        for c, v in zip(COLS, vals):
            rows.append({"quarter": q, "segment": lab, "indicator": c, "value": float(v.replace(",", "."))})
out = ROOT / "data/interim/ucer_congiuntura_summary.csv"
with out.open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["quarter", "segment", "indicator", "value"]); w.writeheader(); w.writerows(rows)
print(f"rows={len(rows)} quarters={len({r['quarter'] for r in rows})} problems={len(problems)}")
for p in problems: print("PROBLEM", *p)
