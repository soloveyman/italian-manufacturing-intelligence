"""Banca d'Italia, «L'economia dell'Emilia-Romagna» (годовые доклады): таблицы внешней торговли региона из PDF.

Таблицы «Commercio estero FOB-CIF per settore» и «... per area geografica» (источник Istat, млн EUR).
Колонки: экспорт уровень года Y, изменения Y-1 и Y в %, затем то же для импорта.
Запуск (нужен pdftotext): python3 scripts/etl/extract_bdi_trade.py
Выход: data/interim/bdi_er_trade.csv; не распознанные строки и сверка сумм печатаются, ничего не отбрасывается молча.
"""
import csv, re, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
N = r"-?\d{1,3}(?:\.\d{3})*(?:,\d+)?"
ROW = re.compile(rf"^\s*(.*?)\s+({N})\s+({N})\s+({N})\s+({N})\s+({N})\s+({N})\s*$")
num = lambda s: float(s.replace(".", "").replace(",", "."))
TABLES = {"sector": "Commercio estero FOB-CIF per settore", "area": "Commercio estero FOB-CIF per area geografica"}
out_rows, problems, checks = [], [], []
for pdf in sorted((ROOT / "data/raw/bancaditalia").glob("economia_ER_*-0008*.pdf")):
    edition = re.search(r"economia_ER_(\d{4})", pdf.name).group(1)
    txt = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    lines = txt.splitlines()
    for kind, title in TABLES.items():
        starts = [i for i, l in enumerate(lines) if title in l and i > 0 and "Tavola" in " ".join(lines[max(0, i - 3):i])]
        if not starts: problems.append((edition, kind, "таблица не найдена")); continue
        i = starts[-1]
        year = None
        pending, rows = "", []
        for l in lines[i:i + 60]:
            if year is None:
                m = re.match(r"^\s*(20\d\d)\s+(20\d\d)\s*$", l)
                if m: year = int(m.group(1))
                continue
            if re.match(r"^\s*Fonte", l): break
            m = ROW.match(l)
            if m:
                label = m.group(1).strip()
                if not label or label.startswith(("(", "-")): label = pending
                elif pending and label.startswith(" ") is False and len(label) < 3: label = pending
                rows.append((label, [num(g) for g in m.groups()[1:]])); pending = ""
            elif l.strip() and not re.match(r"^\s*(\d+|miniere|BANCA|Economie|Tavola)", l.strip()) and not l.strip().startswith("("):
                pending = l.strip()
        if year is None or not rows: problems.append((edition, kind, "год или строки не найдены")); continue
        rows = [(l.replace("cave e", "cave e miniere") if l.endswith("cave e") else l, v) for l, v in rows]
        for label, v in rows:
            for flow, (lv, v1, v2) in (("export", v[0:3]), ("import", v[3:6])):
                for metric, yr, val in (("level_meur", year, lv), ("var_yoy_pct", year - 1, v1), ("var_yoy_pct", year, v2)):
                    out_rows.append({"edition": edition, "table": kind, "segment": label, "flow": flow, "metric": metric, "year": yr, "value": val})
        tot = [v for l, v in rows if l.startswith("Totale")]
        if kind == "sector":
            parts = sum(v[0] for l, v in rows if not l.startswith(("Totale", "di cui")) and "di cui" not in l)
            checks.append((edition, "sum_sectors_vs_total_export", round(parts), tot[0][0] if tot else None))
out = ROOT / "data/interim/bdi_er_trade.csv"
with out.open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["edition", "table", "segment", "flow", "metric", "year", "value"]); w.writeheader(); w.writerows(out_rows)
print("rows", len(out_rows), "editions", sorted({r["edition"] for r in out_rows}))
for c in checks: print("CHECK", *c)
for p in problems: print("PROBLEM", *p)
