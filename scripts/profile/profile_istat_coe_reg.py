"""Профилирование качества: ISTAT COE_REG (экспорт/импорт по регионам, EUR) из core.fact_quarterly и fact_annual.

Запуск: uv run python scripts/profile/profile_istat_coe_reg.py
Результат: печать + docs/profile/istat_COE_REG.json. Только чтение базы.
Проверки: структура и ключ, сетка (регион × раздел × период), нули/малые значения,
год = сумма кварталов, сумма разделов против `ALL`, выбросы год к году на C и ALL,
ряд Эмилии-Романьи (ITD5).
"""

import json
from pathlib import Path

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
con = duckdb.connect(str(ROOT / "data/imi.duckdb"), read_only=True)
cols = "geo, nace_code, indicator, period, value"
Q = con.execute(
    f"select {cols} from core.fact_quarterly where dataset = 'COE_REG'"
).df()
A = con.execute(f"select {cols} from core.fact_annual where dataset = 'COE_REG'").df()
k = ["geo", "nace_code", "indicator", "period"]
out = {"rows_quarterly": len(Q), "rows_annual": len(A)}
out["geos"] = sorted(Q.geo.unique().tolist())
out["sections"] = sorted(Q.nace_code.unique().tolist())
out["quarters"] = [
    str(Q.period.min().date()),
    str(Q.period.max().date()),
    int(Q.period.nunique()),
]
out["years"] = sorted(A.period.dt.year.unique().tolist())
out["dup_keys"] = [int(Q.duplicated(k).sum()), int(A.duplicated(k).sum())]
out["null_values"] = [int(Q.value.isna().sum()), int(A.value.isna().sum())]
out["zero_or_negative"] = [int((Q.value <= 0).sum()), int((A.value <= 0).sum())]
out["min_value_eur"] = [float(Q.value.min()), float(A.value.min())]
out["values_lt_1000_eur"] = [int((Q.value < 1000).sum()), int((A.value < 1000).sum())]

# Сетка: строки есть только там, где торговля была (нулей в источнике нет)
n_g, n_s, n_q, n_y = (
    Q.geo.nunique(),
    Q.nace_code.nunique(),
    Q.period.nunique(),
    A.period.nunique(),
)
out["grid_quarterly_expected_per_indicator"] = n_g * n_s * n_q
out["grid_quarterly_actual"] = Q.groupby("indicator").size().to_dict()
out["grid_annual_expected_per_indicator"] = n_g * n_s * n_y
out["grid_annual_actual"] = A.groupby("indicator").size().to_dict()
out["share_of_periods_present_by_section_EV"] = (
    (Q[Q.indicator == "EV"].groupby("nace_code").size() / (n_g * n_q))
    .round(2)
    .to_dict()
)

# Год = сумма кварталов
Q["y"] = Q.period.dt.year
A["y"] = A.period.dt.year
sq = (
    Q.groupby(["geo", "nace_code", "indicator", "y"])
    .agg(s=("value", "sum"), n=("period", "nunique"))
    .reset_index()
)
m = A.merge(sq, on=["geo", "nace_code", "indicator", "y"], how="left")
out["annual_without_quarters"] = int(m.n.isna().sum())
out["annual_vs_sum_quarters_max_abs_diff"] = float((m.value - m.s).abs().max())
out["annual_rows_with_lt4_quarters"] = int((m.n < 4).sum())

# Сумма разделов против ALL
chk = {}
for name, T in (("annual", A), ("quarterly", Q)):
    kk = ["geo", "indicator", "period"]
    sec = T[T.nace_code != "ALL"].groupby(kk).value.sum().rename("s").reset_index()
    al = T[T.nace_code == "ALL"][kk + ["value"]]
    mm = sec.merge(al, on=kk)
    d = (mm.value - mm.s) / mm.value
    er = mm[mm.geo == "ITD5"]
    chk[name] = {
        "pairs": len(mm),
        "sections_sum_gt_ALL": int((mm.s > mm.value * 1.0000001).sum()),
        "sections_sum_lt_ALL": int((mm.s < mm.value * 0.9999999).sum()),
        "shortfall_quantiles_50_90_99_100": [
            round(float(x), 4) for x in d.quantile([0.5, 0.9, 0.99, 1])
        ],
        "ER_shortfall_max": round(float(((er.value - er.s) / er.value).max()), 4),
    }
out["sum_sections_vs_ALL"] = chk

# Выбросы год к году (тот же квартал прошлого года) на C и ALL
Qs = Q.sort_values(["geo", "nace_code", "indicator", "period"])
x = Qs[Qs.nace_code.isin(["C", "ALL"])].copy()
x["yoy"] = x.groupby(["geo", "nace_code", "indicator"]).value.transform(
    lambda s: np.log(s).diff(4)
)
out["yoy_pairs_C_ALL"] = int(x.yoy.notna().sum())
out["yoy_abs_dlog_gt_0.5"] = int((x.yoy.abs() > 0.5).sum())
big = x[x.yoy.abs() > 0.5]
out["yoy_big_geos"] = big.geo.value_counts().to_dict()

# Эмилия-Романья, C, млрд EUR по кварталам
er = (
    Qs[(Qs.geo == "ITD5") & (Qs.nace_code == "C")].pivot(
        index="period", columns="indicator", values="value"
    )
    / 1e9
)
out["ER_C_bn_eur_quarterly"] = {
    str(p.date()): {c: round(float(v), 2) for c, v in r.items()}
    for p, r in er.iterrows()
}
ery = (
    A[(A.geo == "ITD5") & (A.nace_code == "C")].pivot(
        index="y", columns="indicator", values="value"
    )
    / 1e9
)
out["ER_C_bn_eur_annual"] = {
    int(y): {c: round(float(v), 2) for c, v in r.items()} for y, r in ery.iterrows()
}

(ROOT / "docs/profile").mkdir(exist_ok=True)
(ROOT / "docs/profile/istat_COE_REG.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=1, default=str)
)
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
