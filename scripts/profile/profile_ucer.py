"""Профилирование качества: Unioncamere Emilia-Romagna — квартальная сводка и провинциальный опрос.

Запуск: uv run python scripts/profile/profile_ucer.py [каталог data]   (по умолчанию <репозиторий>/data)
Входы: data/interim/ucer_congiuntura_summary.csv (сводка из PDF), data/processed/ucer_prov_survey.csv (таблицы из Excel),
data/interim/ucer_prov_stray.csv; для сверки с ISTAT нужна data/imi.duckdb (необязательно).
Результат: печать + docs/profile/ucer.json. Только чтение.
Проверки: структура, сетка, диапазоны, ЭР внутри диапазона секторов/классов размера, сводка = таблицы Excel,
дубли ключа и потеря измерения «сектор» в таблицах 26–28, полнота провинций и таблиц по кварталам,
сумма долей = 100, согласованность знака и динамики с индексом производства ISTAT.
"""

import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data"
s = pd.read_csv(DATA / "interim/ucer_congiuntura_summary.csv")
p = pd.read_csv(DATA / "processed/ucer_prov_survey.csv")
stray = pd.read_csv(DATA / "interim/ucer_prov_stray.csv")
out = {}

# ---------- Сводка из PDF ----------
o = {
    "rows": len(s),
    "quarters": [s.quarter.min(), s.quarter.max(), s.quarter.nunique()],
    "segments": s.segment.nunique(),
    "indicators": sorted(s.indicator.unique().tolist()),
}
o["grid_expected"] = s.quarter.nunique() * s.segment.nunique() * s.indicator.nunique()
o["dup_keys"] = int(s.duplicated(["quarter", "segment", "indicator"]).sum())
o["null_values"] = int(s.value.isna().sum())
o["range_by_indicator"] = (
    s.groupby("indicator")
    .value.agg(["min", "max"])
    .round(1)
    .reset_index()
    .to_dict("records")
)
o["grado_utilizzo_outside_0_100"] = int(
    ((s.indicator == "grado_utilizzo_pct") & ((s.value < 0) | (s.value > 100))).sum()
)
o["settimane_nonpositive"] = int(
    ((s.indicator == "settimane_produzione") & (s.value <= 0)).sum()
)
SECT = [x for x in s.segment.unique() if x.startswith(("Industrie", "Altre"))]
SIZE = [x for x in s.segment.unique() if x.startswith("Imprese")]
pv = s.pivot_table(index=["quarter", "indicator"], columns="segment", values="value")
for name, cols in (("sectors", SECT), ("size_classes", SIZE)):
    lo, hi = pv[cols].min(axis=1), pv[cols].max(axis=1)
    v = pv["Emilia-Romagna"]
    o[f"ER_outside_range_of_{name}"] = int(((v < lo - 0.05) | (v > hi + 0.05)).sum())
    o[f"ER_cells_checked_{name}"] = len(v)
# качественное поведение: частота резких скачков квартал к кварталу по ЭР
er = s[s.segment == "Emilia-Romagna"].pivot(
    index="quarter", columns="indicator", values="value"
)
o["ER_by_quarter"] = er.round(1).reset_index().to_dict("records")
o["ER_abs_qoq_change_max"] = er.diff().abs().max().round(1).to_dict()
out["summary_pdf"] = o

# ---------- Сводка против таблиц Excel ----------
MAP = {
    "produzione_yoy": "2",
    "fatturato_yoy": "4",
    "fatturato_estero_yoy": "5",
    "ordini_yoy": "7",
    "ordini_esteri_yoy": "8",
}
cmp_rows = []
tot = p[(p.row_label == "TOTALE INDUSTRIA IN SENSO STRETTO") & (p.segment == "totale")]
for ind, tb in MAP.items():
    x = tot[(tot.table == tb) & tot.column.str.endswith("var.%")][
        ["period", "value"]
    ].rename(columns={"value": "xls"})
    y = s[(s.segment == "Emilia-Romagna") & (s.indicator == ind)][
        ["quarter", "value"]
    ].rename(columns={"quarter": "period", "value": "pdf"})
    m = x.merge(y, on="period")
    cmp_rows.append((ind, len(m), float((m.xls - m.pdf).abs().max())))
x = tot[(tot.table == "14")][["period", "value"]].rename(columns={"value": "xls"})
y = s[(s.segment == "Emilia-Romagna") & (s.indicator == "grado_utilizzo_pct")][
    ["quarter", "value"]
].rename(columns={"quarter": "period", "value": "pdf"})
m = x.merge(y, on="period")
cmp_rows.append(("grado_utilizzo_pct", len(m), float((m.xls - m.pdf).abs().max())))
x = tot[(tot.table == "9")][["period", "value"]].rename(columns={"value": "xls"})
y = s[(s.segment == "Emilia-Romagna") & (s.indicator == "settimane_produzione")][
    ["quarter", "value"]
].rename(columns={"quarter": "period", "value": "pdf"})
m = x.merge(y, on="period")
cmp_rows.append(("settimane_produzione", len(m), float((m.xls - m.pdf).abs().max())))
out["summary_vs_excel"] = [
    {"indicator": a, "quarters": b, "max_abs_diff_pp": round(c, 3)}
    for a, b, c in cmp_rows
]

# ---------- Провинциальный опрос ----------
q = {
    "rows": len(p),
    "quarters": p.period.nunique(),
    "null_values": int(p.value.isna().sum()),
}
q["rows_tables_by_quarter"] = (
    p.groupby("period")
    .agg(rows=("value", "size"), tables=("table", "nunique"))
    .reset_index()
    .to_dict("records")
)
q["value_min_max"] = [float(p.value.min()), float(p.value.max())]
q["values_lt_0_by_table"] = p[p.value < 0].groupby("table").size().to_dict()
q["values_gt_100"] = int((p.value > 100).sum())
k = ["period", "table", "block", "row_label", "column", "segment"]
d = p[p.duplicated(k, keep=False)]
q["dup_keys"] = int(p.duplicated(k).sum())
q["dup_keys_by_table"] = d.groupby("table").size().to_dict()
q["dup_keys_outside_tables_26_28"] = int(d[~d.table.str.match(r"2[678]")].shape[0])
q["dup_key_periods"] = sorted(d.period.unique().tolist())
q["dup_xl_cell"] = int(p.duplicated(["period", "sheet", "xl_row", "xl_col"]).sum())
# территории
q["geo_missing_labels"] = p[p.geo_istat.isna()].row_label.value_counts().to_dict()
q["rows_without_geo"] = int(p.geo_istat.isna().sum())
provs = [
    "Bologna",
    "Ferrara",
    "Forlì",
    "Modena",
    "Parma",
    "Piacenza",
    "Ravenna",
    "Reggio nell'Emilia",
    "Rimini",
]
t1 = p[(p.table == "1") & p.row_label.isin(provs + ["Romagna"])]
q["table1_provinces_per_quarter_min_max"] = [
    int(t1.groupby("period").row_label.nunique().min()),
    int(t1.groupby("period").row_label.nunique().max()),
]
q["table_set_changes"] = {
    per: sorted(g.table.unique().tolist())
    for per, g in p.groupby("period")
    if g.table.nunique() != 25
}
q["tables_present_in_all_16_quarters"] = sorted(
    p.groupby("table")
    .period.nunique()
    .loc[lambda x: x == p.period.nunique()]
    .index.tolist()
)
# суммы долей (aumento + stabilità + diminuzione = 100), в ячейках, где все три есть
sh = p[
    p.column.str.contains(r"/ (aumento|stabilit|diminuzione)", regex=True, na=False)
].copy()
sh["kind"] = sh.column.str.extract(r"/ (aumento|stabilit|diminuzione)")
sg = sh.pivot_table(
    index=["period", "table", "block", "row_label", "segment", "sheet", "xl_row"],
    columns="kind",
    values="value",
    aggfunc="first",
).dropna()
tot3 = sg.sum(axis=1)
q["share_groups"] = len(sg)
q["share_groups_sum_ne_100_gt_0.1"] = int(((tot3 - 100).abs() > 0.1).sum())
# stray
q["stray_values"] = len(stray)
out["provincial_survey"] = q

# ---------- ISTAT: согласованность динамики ----------
db = DATA / "imi.duckdb"
if db.exists():
    con = duckdb.connect(str(db), read_only=True)
    i = con.execute(
        "select period, value from core.fact_monthly where dataset = 'INDXPRODIND_1_6' and nace_code = 'C' and adjustment = 'NSA'"
    ).df()
    i["quarter"] = i.period.dt.to_period("Q").astype(str).str.replace("Q", "-Q")
    qm = i.groupby("quarter").value.mean()
    yoy = (qm / qm.shift(4) - 1) * 100
    u = er["produzione_yoy"]
    j = pd.concat([u.rename("ucer"), yoy.rename("istat_italy")], axis=1).dropna()
    out["vs_istat_italy_production_yoy"] = {
        "quarters": len(j),
        "correlation": round(float(j.corr().iloc[0, 1]), 3),
        "same_sign": int((np.sign(j.ucer) == np.sign(j.istat_italy)).sum()),
        "ucer_minus_istat_mean_pp": round(float((j.ucer - j.istat_italy).mean()), 2),
        "series": j.round(1)
        .reset_index()
        .rename(columns={"index": "quarter"})
        .to_dict("records"),
    }

(ROOT / "docs/profile").mkdir(exist_ok=True)
(ROOT / "docs/profile/ucer.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=1, default=str)
)
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
