"""ISTAT Coeweb (провинции): разбор таблицы, скопированной с сайта текстом (Ctrl+A, Ctrl+C) -> processed + сверка.

Нужен потому, что сервер ISTAT отдаёт импорт по провинциям в таблицу на сайте, но не через API и не файлом (D50).
Формат: шапка «Periodo<TAB>2020-Q1<TAB>...», строки «[КОД] Название<TAB>значение<TAB>...», точка = разделитель тысяч.
Запуск: uv run python scripts/etl/build_istat_coe_paste.py <файл.txt> <EV|IV|ENW|INW> <ALL|раздел CPA> <YYYYMMDD дата выгрузки> [единица: EUR|KG|TONNES, по умолчанию EUR]
Результат: data/processed/fact_quarterly__istat_COE_PROV_<IND>_<CPA>.parquet (схема как у fact_quarterly) и сверка в консоль.
Сверка: число значений = строки × периоды, пустые не считаются нулём, дубли ключа, сумма провинций ER = итог ER (где есть все 9).
"""
import html
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
src, ind, cpa, dl = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
unit = sys.argv[5] if len(sys.argv) > 5 else "EUR"
assert ind in ("EV", "IV", "ENW", "INW")  # ENW/INW = вес экспорта/импорта
assert unit in ("EUR", "KG", "TONNES")
assert (ind in ("EV", "IV")) == (unit == "EUR"), "массы — не в EUR, стоимость — в EUR"
text = html.unescape(src.read_text(encoding="utf-8")).replace("\r", "")
lines = [ln for ln in text.split("\n") if "\t" in ln]
head = next(ln for ln in lines if ln.startswith("Periodo"))
periods = [p.strip() for p in head.split("\t")[1:] if p.strip()]
assert all(re.fullmatch(r"\d{4}-Q[1-4]", p) for p in periods), periods
rows, n_cells, n_empty = [], 0, 0
for ln in lines:
    m = re.match(r"\[([A-Z0-9]+)\]\s*(.*?)\t(.*)", ln)
    if not m:
        continue
    geo, name, rest = m.group(1), m.group(2).strip(), m.group(3).split("\t")
    vals = [v.strip() for v in rest]
    vals = vals[: len(periods)] + [""] * (len(periods) - len(vals))
    for p, v in zip(periods, vals):
        n_cells += 1
        if v == "":
            n_empty += 1
            continue
        rows.append((geo, name, p, float(v.replace(".", "").replace(",", "."))))
df = pd.DataFrame(rows, columns=["geo", "name", "period_label", "value"])
dup = int(df.duplicated(["geo", "period_label"]).sum())
out = pd.DataFrame({
    "source": "istat", "dataset": "COE_PROV", "geo": df["geo"], "nace_code": cpa, "classification": "CPA_ATECO2007_COE",
    "freq": "Q", "period": pd.PeriodIndex(df["period_label"].str.replace("-", ""), freq="Q").to_timestamp().date,
    "period_label": df["period_label"], "indicator": ind, "unit": unit, "base_year": pd.array([pd.NA] * len(df), dtype="Int64"),
    "adjustment": "NSA", "sex": None, "age": None, "emp_status": None, "market": None,
    "value": df["value"], "status": None, "dl_date": dl, "source_updated": None,
})
dst = ROOT / "data/processed" / f"fact_quarterly__istat_COE_PROV_{ind}_{cpa}.parquet"
dst.parent.mkdir(parents=True, exist_ok=True)
out.to_parquet(dst, index=False)
geos = df["geo"].nunique()
print(f"территорий {geos}, периодов {len(periods)} ({periods[0]}…{periods[-1]}), ячеек {n_cells}, значений {len(df)}, пустых {n_empty}, дублей {dup}")
assert len(df) + n_empty == n_cells and dup == 0
prov = [f"ITD5{i}" for i in range(1, 10)]
have = sorted(set(prov) & set(df["geo"]))
if "ITD5" in set(df["geo"]) and len(have) == 9:
    p = df[df["geo"].isin(prov)].groupby("period_label")["value"].sum()
    e = df[df["geo"] == "ITD5"].set_index("period_label")["value"]
    diff = (p - e).abs().max()
    print("сумма 9 провинций = ER, макс. разница:", diff)
    assert diff <= 1
else:
    print(f"сверка провинций ER пропущена: из 9 есть {len(have)} ({', '.join(have)})")
print("записано:", dst)
