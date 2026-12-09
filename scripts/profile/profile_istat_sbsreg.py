"""Профилирование качества: ISTAT SBSREG_1 (структурная статистика предприятий по регионам и отраслям) из core.fact_annual.

Запуск: uv run python scripts/profile/profile_istat_sbsreg.py
Результат: печать + docs/profile/istat_SBSREG_1.json. Только чтение базы.
Проверки: структура и ключ, сетка, пропуски и флаги, нули и отрицательные значения,
логические связи показателей, сумма дивизионов C10…C33 против C, сумма разделов против итога `0010`,
изменение 2023/2022.
"""

import json
from pathlib import Path

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
con = duckdb.connect(str(ROOT / "data/imi.duckdb"), read_only=True)
d = con.execute(
    "select geo, nace_code, indicator, unit, year(period) y, value, status "
    "from core.fact_annual where dataset = 'SBSREG_1'"
).df()
NAMES = {
    "11210": "lu",
    "12110": "turn",
    "12150": "va",
    "13110": "purch",
    "13320": "wages",
    "16110": "emp",
    "16130": "sal",
}
out = {
    "rows": len(d),
    "geos": d.geo.nunique(),
    "codes": d.nace_code.nunique(),
    "years": sorted(d.y.unique().tolist()),
}
out["indicators"] = {
    i: u for i, u in d[["indicator", "unit"]].drop_duplicates().itertuples(index=False)
}
out["dup_keys"] = int(d.duplicated(["geo", "nace_code", "indicator", "y"]).sum())
out["grid_expected"] = (
    d.geo.nunique() * d.nace_code.nunique() * d.indicator.nunique() * d.y.nunique()
)

# Пропуски и флаги
n = d[d.value.isna()]
out["null_values"] = len(n)
out["null_by_year_indicator_status"] = (
    n.groupby(["y", "indicator", n.status.fillna("none")])
    .size()
    .rename("n")
    .reset_index()
    .to_dict("records")
)
out["null_without_flag"] = int(n.status.isna().sum())
out["flag_with_value"] = int(((d.status == "|C") & d.value.notna()).sum())
out["null_codes_top"] = n.groupby("nace_code").size().sort_values().tail(10).to_dict()

w = d.pivot_table(
    index=["geo", "nace_code", "y"],
    columns="indicator",
    values="value",
    aggfunc="first",
    dropna=False,
).reset_index()
w = w.rename(columns=NAMES)
nn = w[list(NAMES.values())].isna()
fin = ["lu", "turn", "va", "purch", "wages"]
out["cells_all_fin_null"] = int(nn[fin].all(axis=1).sum())
out["cells_fin_null_emp_present"] = int(
    (nn[["turn"]].any(axis=1) & ~nn[["emp"]].any(axis=1)).sum()
)
out["cells_emp_null_fin_present"] = int(
    (nn[["emp"]].any(axis=1) & ~nn[["turn"]].any(axis=1)).sum()
)

# Нули, отрицательные, логика
f = w.dropna(subset=["turn"])
out["cells_with_values"] = len(f)
out["zero_turnover_cells"] = int((f.turn == 0).sum())
out["negative_VA_cells"] = int((f.va < 0).sum())
out["VA_gt_turnover"] = int((f.va > f.turn).sum())
out["wages_gt_VA"] = int((f.wages > f.va).sum())
out["employees_gt_persons"] = int((f.sal > f.emp).sum())
out["persons_zero_turnover_pos"] = int(((f.emp == 0) & (f.turn > 0)).sum())
out["local_units_zero_persons_pos"] = int(((f.lu == 0) & (f.emp > 0)).sum())

# Сумма дивизионов C10..C33 против C
mask = w.nace_code.str.fullmatch(r"(1\d|2\d|3[0-3])")
cols = ["lu", "turn", "va", "wages", "emp", "sal"]
div = (
    w[mask].groupby(["geo", "y"])[cols].agg(lambda s: s.sum(min_count=1)).reset_index()
)
cnt = w[mask].groupby(["geo", "y"]).turn.count().rename("n_div").reset_index()
m = div.merge(w[w.nace_code == "C"], on=["geo", "y"], suffixes=("_d", "")).merge(
    cnt, on=["geo", "y"]
)
full = m[m.n_div == 24]
out["geo_years_with_all_24_divisions"] = [len(full), len(m)]
out["sum_divisions_vs_C_all24_max_rel"] = {
    c: float(((full[c + "_d"] - full[c]).abs() / full[c]).max()) for c in cols
}
part = m[m.n_div < 24]
out["sum_divisions_vs_C_partial_max_rel"] = {
    c: round(float(((part[c + "_d"] - part[c]).abs() / part[c]).max()), 3) for c in cols
}

# Разделы против итога 0010
sec = (
    w[w.nace_code.isin(list("BCDEFGHIJLMNPQRS"))]
    .groupby(["geo", "y"])[["turn", "emp"]]
    .sum(min_count=1)
    .reset_index()
)
mm = sec.merge(
    w[w.nace_code == "0010"][["geo", "y", "turn", "emp"]],
    on=["geo", "y"],
    suffixes=("_s", ""),
)
out["sections_vs_total_0010_max_rel"] = {
    c: round(float(((mm[c + "_s"] - mm[c]).abs() / mm[c]).max()), 4)
    for c in ("turn", "emp")
}

# Изменение 2023/2022
p = w.pivot_table(index=["geo", "nace_code"], columns="y", values=["turn", "emp"])
for c in ("turn", "emp"):
    r = np.log(p[(c, 2023)] / p[(c, 2022)]).replace([np.inf, -np.inf], np.nan).dropna()
    out[f"yoy_{c}"] = {
        "pairs": len(r),
        "abs_dlog_gt_0.5": int((r.abs() > 0.5).sum()),
        "median": round(float(r.median()), 3),
    }

er = w[(w.geo == "ITD5") & (w.nace_code == "C")].set_index("y")[
    ["lu", "turn", "va", "wages", "emp", "sal"]
]
out["ER_C"] = {int(y): {c: float(v) for c, v in r.items()} for y, r in er.iterrows()}
out["geo_codes_Bolzano_Trento"] = sorted(
    g
    for g in d.geo.unique()
    if g.startswith("ITD") and g not in ("ITD3", "ITD4", "ITD5")
)

(ROOT / "docs/profile").mkdir(exist_ok=True)
(ROOT / "docs/profile/istat_SBSREG_1.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=1, default=str)
)
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
