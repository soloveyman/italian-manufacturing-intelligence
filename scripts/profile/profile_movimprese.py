"""Профилирование качества: Movimprese (InfoCamere) из core.fact_movimprese.

Запуск: uv run python scripts/profile/profile_movimprese.py
Результат: печать + docs/profile/movimprese.json. Только чтение базы.
Проверяется срез `search_type = 'Totale imprese'` (Artigiane — подмножество, D25; в базе профилируемой выгрузки их нет).
Проверки: структура и ключ, сетка и нули, тождества (сальдо = регистрации - прекращения, активные <= зарегистрированные),
согласованность запасов и потоков между кварталами, год = кварталы, разрыв ATECO 2007/2025 на 2026-Q1.
"""

import json
from pathlib import Path

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
con = duckdb.connect(str(ROOT / "data/imi.duckdb"), read_only=True)
d = con.execute(
    "select geo, region, nace_code, classification, freq, period, period_label, indicator, legal_form, search_type, value "
    "from core.fact_movimprese"
).df()
out = {"rows": len(d), "search_types": d.search_type.value_counts().to_dict()}
d = d[d.search_type == "Totale imprese"]
out["rows_total_imprese"] = len(d)
out["freq_rows"] = (
    d.groupby(["freq", "classification"])
    .size()
    .rename("n")
    .reset_index()
    .to_dict("records")
)
out["periods_Q"] = sorted(d[d.freq == "Q"].period_label.unique().tolist())
out["geos"] = d.geo.nunique()
out["regions"] = d.region.nunique()
out["codes_by_classification"] = (
    d.groupby("classification").nace_code.nunique().to_dict()
)
out["legal_forms"] = sorted(d.legal_form.unique().tolist())
out["null_values"] = int(d.value.isna().sum())
out["negative_values_by_indicator"] = (
    d[d.value < 0].groupby("indicator").size().to_dict()
)
out["zero_values_by_indicator"] = d[d.value == 0].groupby("indicator").size().to_dict()
k = ["geo", "nace_code", "legal_form", "freq", "period_label", "indicator"]
out["dup_keys"] = int(d.duplicated(k).sum())
# Сетка: ожидаемое число строк на показатель (провинции × коды × формы × кварталы), по классификации
Q = d[d.freq == "Q"]
grid = {}
for cl, g in Q.groupby("classification"):
    exp = (
        g.geo.nunique()
        * g.nace_code.nunique()
        * g.legal_form.nunique()
        * g.period_label.nunique()
    )
    act = g.groupby("indicator").size().to_dict()
    grid[cl] = {"expected_per_indicator": exp, "actual": act}
out["grid_Q"] = grid
out["nace_code_samples"] = (
    sorted(Q.nace_code.unique().tolist())[:12]
    + ["..."]
    + sorted(Q.nace_code.unique().tolist())[-8:]
)

# Тождества на уровне ячейки
w = Q.pivot_table(
    index=["geo", "nace_code", "legal_form", "period_label", "classification"],
    columns="indicator",
    values="value",
    aggfunc="first",
).reset_index()
out["cells"] = len(w)
out["balance_ne_reg_minus_cess"] = int(
    (w.balance != w.registrations - w.cessations).sum()
)
out["active_gt_registered"] = int((w.active > w.registered).sum())
out["registered_zero_active_pos"] = int(((w.registered == 0) & (w.active > 0)).sum())

# Запасы: registered_t - registered_{t-1} против сальдо (по ячейке)
w = w.sort_values(["geo", "nace_code", "legal_form", "classification", "period_label"])
w["prev_reg"] = w.groupby(["geo", "nace_code", "legal_form"]).registered.shift(1)
w["prev_label"] = w.groupby(["geo", "nace_code", "legal_form"]).period_label.shift(1)
mm = w.dropna(subset=["prev_reg"])
mm = mm[mm.classification == "ATECO_2007"]
gap = (mm.registered - mm.prev_reg) - mm.balance
out["stock_flow_ATECO2007"] = {
    "cells": len(mm),
    "diff_zero": int((gap == 0).sum()),
    "diff_nonzero": int((gap != 0).sum()),
    "diff_quantiles_1_50_99": [float(x) for x in gap.quantile([0.01, 0.5, 0.99])],
}
# То же в агрегате (вся Италия)
tot = (
    Q[Q.classification == "ATECO_2007"]
    .groupby(["period_label", "indicator"])
    .value.sum()
    .unstack()
)
tot["stock_change"] = tot.registered.diff()
tot["gap"] = tot.stock_change - tot.balance
out["italy_total_by_quarter_ATECO2007"] = tot.reset_index().round(0).to_dict("records")

# Годовой срез (Trimestre = 0): запасы = 4-й квартал, потоки = сумма четырёх кварталов (2025)
A = d[d.freq == "A"]
q25 = Q[Q.period_label.str.startswith("2025")]
cmp_ = {}
for ind in ("registered", "active", "registrations", "cessations", "balance"):
    a = A[A.indicator == ind].groupby("geo").value.sum()
    q = q25[q25.indicator == ind]
    qq = (
        q[q.period_label == "2025-Q4"].groupby("geo").value.sum()
        if ind in ("registered", "active")
        else q.groupby("geo").value.sum()
    )
    cmp_[ind] = {
        "annual_total": int(a.sum()),
        "from_quarters": int(qq.sum()),
        "geos_with_diff": int((a.sub(qq, fill_value=0) != 0).sum()),
    }
out["annual_vs_quarters_2025"] = cmp_


# Разрыв ATECO 2007 -> 2025: сумма по Италии и по ЭР на 2025-Q4 и 2026-Q1, обрабатывающая (C10..C33)
def agg(geo_filter=None, mask=None):
    x = Q[Q.indicator == "active"]
    if geo_filter is not None:
        x = x[geo_filter(x)]
    if mask is not None:
        x = x[mask(x)]
    return x.groupby("period_label").value.sum()


ER = [
    "Bologna",
    "Ferrara",
    "Forli'-Cesena",
    "Modena",
    "Parma",
    "Piacenza",
    "Ravenna",
    "Reggio nell'Emilia",
    "Rimini",
]
er_geo = d[d.region.str.contains("EMILIA", case=False, na=False)].geo.unique().tolist()
out["ER_provinces_in_data"] = sorted(er_geo)
tot_active = agg()
out["active_Italy_total_by_quarter"] = {k: int(v) for k, v in tot_active.items()}
is_c = lambda x: x.nace_code.str.fullmatch(r"C(1\d|2\d|3[0-3])")
out["active_Italy_C_by_quarter"] = {k: int(v) for k, v in agg(mask=is_c).items()}
out["active_ER_total_by_quarter"] = {
    k: int(v) for k, v in agg(lambda x: x.geo.isin(er_geo)).items()
}
out["active_ER_C_by_quarter"] = {
    k: int(v) for k, v in agg(lambda x: x.geo.isin(er_geo), is_c).items()
}

# Скачок 2025-Q4 -> 2026-Q1 по дивизионам C (Италия) против типичного квартального изменения
div = (
    Q[(Q.indicator == "active") & is_c(Q)]
    .groupby(["nace_code", "period_label"])
    .value.sum()
    .unstack()
)
chg = np.log(div.replace(0, np.nan)).diff(axis=1)
base = chg.drop(columns=["2026-Q1"]).abs().median(axis=1)
jump = chg["2026-Q1"]
r = (jump.abs() / base.replace(0, np.nan)).sort_values(ascending=False)
out["C_divisions_Q4_2025_to_Q1_2026_log_change"] = {
    c: round(float(jump[c]), 4)
    for c in jump.abs().sort_values(ascending=False).index[:8]
}
out["C_divisions_typical_abs_log_change_median"] = round(float(base.median()), 4)
out["C_divisions_with_jump_gt_5x_typical"] = [c for c, v in r.items() if v > 5]
# Коды, которых нет в одной из классификаций
c07 = set(Q[Q.classification == "ATECO_2007"].nace_code)
c25 = set(Q[Q.classification == "ATECO_2025"].nace_code)
out["codes_only_2007"] = sorted(c07 - c25)
out["codes_only_2025"] = sorted(c25 - c07)

(ROOT / "docs/profile").mkdir(exist_ok=True)
(ROOT / "docs/profile/movimprese.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=1, default=str)
)
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
