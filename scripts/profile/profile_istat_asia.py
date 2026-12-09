"""Профилирование качества: ISTAT ASIA (ASIAUE1P_4 предприятия по форме собственности, ASIAULP_6 местные единицы по размеру).

Запуск: uv run python scripts/profile/profile_istat_asia.py
Результат: печать + docs/profile/istat_ASIA.json. Только чтение базы.
Территории: Эмилия-Романья (ITD5) и 9 провинций (ITD51…ITD59), годы 2022–2024.
Проверки: структура и ключ, сетка и нули, тождества измерений (с работниками + без = всего,
формы собственности = TOT, классы размера = TOTAL), провинции = ЭР, дивизионы = C,
изменение год к году, сверка с SBSREG_1 (ЭР, C) за 2022–2023.
"""

import json
from pathlib import Path

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
con = duckdb.connect(str(ROOT / "data/imi.duckdb"), read_only=True)
u = con.execute(
    "select geo, nace_code, indicator, year(period) y, legal_form lf, with_employees we, value "
    "from core.fact_annual where dataset = 'ASIAUE1P_4'"
).df()
lu = con.execute(
    "select geo, nace_code, indicator, year(period) y, size_class sc, value "
    "from core.fact_annual where dataset = 'ASIAULP_6'"
).df()
PROV = [f"ITD5{i}" for i in range(1, 10)]
out = {"rows_UE": len(u), "rows_UL": len(lu), "years": sorted(u.y.unique().tolist())}
out["geos"] = sorted(u.geo.unique().tolist())
out["codes"] = [u.nace_code.nunique(), lu.nace_code.nunique()]
out["dup_keys"] = [
    int(u.duplicated(["geo", "nace_code", "indicator", "y", "lf", "we"]).sum()),
    int(lu.duplicated(["geo", "nace_code", "indicator", "y", "sc"]).sum()),
]
out["null_values"] = [int(u.value.isna().sum()), int(lu.value.isna().sum())]
out["zero_values"] = [int((u.value == 0).sum()), int((lu.value == 0).sum())]
out["negative_values"] = [int((u.value < 0).sum()), int((lu.value < 0).sum())]
nu = (
    u.geo.nunique()
    * u.nace_code.nunique()
    * u.indicator.nunique()
    * u.y.nunique()
    * u.lf.nunique()
    * u.we.nunique()
)
nl = (
    lu.geo.nunique()
    * lu.nace_code.nunique()
    * lu.indicator.nunique()
    * lu.y.nunique()
    * lu.sc.nunique()
)
out["grid_UE_expected_actual"] = [nu, len(u)]
out["grid_UL_expected_actual"] = [nl, len(lu)]


def rel(a, b):
    m = a.merge(b, on=[c for c in a.columns if c != "value"], suffixes=("", "_b"))
    m = m[m.value_b != 0]
    r = (m.value - m.value_b).abs() / m.value_b
    return {
        "pairs": len(m),
        "max_rel": round(float(r.max()), 6) if len(m) else None,
        "pairs_gt_0.1pct": int((r > 0.001).sum()),
    }


chk = {}
k = ["geo", "nace_code", "indicator", "y"]
# с работниками (1) + без (0) = всего (9), по TOT
t = u[u.lf == "TOT"]
a = t[t.we.isin(["0", "1"])].groupby(k).value.sum().rename("value").reset_index()
chk["we1_plus_we0_vs_we9"] = rel(
    a, t[t.we == "9"][k + ["value"]].rename(columns={"value": "value"})
)
# формы собственности = TOT (для we=9)
t9 = u[u.we == "9"]
a = t9[t9.lf != "TOT"].groupby(k).value.sum().rename("value").reset_index()
chk["legal_forms_sum_vs_TOT"] = rel(a, t9[t9.lf == "TOT"][k + ["value"]])
# провинции = ЭР (we=9, TOT)
base = u[(u.we == "9") & (u.lf == "TOT")]
a = (
    base[base.geo.isin(PROV)]
    .groupby(["nace_code", "indicator", "y"])
    .value.sum()
    .rename("value")
    .reset_index()
)
chk["provinces_sum_vs_ER_UE"] = rel(
    a, base[base.geo == "ITD5"][["nace_code", "indicator", "y", "value"]]
)
# дивизионы C10…C33 = C
mask = base.nace_code.str.fullmatch(r"(1\d|2\d|3[0-3])")
a = (
    base[mask]
    .groupby(["geo", "indicator", "y"])
    .value.sum()
    .rename("value")
    .reset_index()
)
chk["divisions_sum_vs_C_UE"] = rel(
    a, base[base.nace_code == "C"][["geo", "indicator", "y", "value"]]
)
# классы размера = TOTAL (местные единицы)
kl = ["geo", "nace_code", "indicator", "y"]
a = lu[lu.sc != "TOTAL"].groupby(kl).value.sum().rename("value").reset_index()
chk["size_classes_sum_vs_TOTAL_UL"] = rel(a, lu[lu.sc == "TOTAL"][kl + ["value"]])
b = lu[lu.sc == "TOTAL"]
a = (
    b[b.geo.isin(PROV)]
    .groupby(["nace_code", "indicator", "y"])
    .value.sum()
    .rename("value")
    .reset_index()
)
chk["provinces_sum_vs_ER_UL"] = rel(
    a, b[b.geo == "ITD5"][["nace_code", "indicator", "y", "value"]]
)
out["checks"] = chk

# Логика: занятые >= предприятий с работниками (we=1) и местные единицы >= предприятий (ER, C)
p = base.pivot_table(
    index=["geo", "nace_code", "y"], columns="indicator", values="value"
).reset_index()
out["UE_persons_lt_enterprises"] = int((p.AENTEMPDAA < p.AENTN).sum())
w1 = (
    u[(u.lf == "TOT") & (u.we == "1")]
    .pivot_table(index=k[:2] + ["y"], columns="indicator", values="value")
    .reset_index()
)
out["UE_persons_lt_enterprises_with_employees"] = int((w1.AENTEMPDAA < w1.AENTN).sum())

# Год к году на C и ER (дивизионы C10…C33, TOT, we=9)
pe = base[base.indicator == "AENTEMPDAA"].pivot_table(
    index=["geo", "nace_code"], columns="y", values="value"
)
for y0, y1 in ((2022, 2023), (2023, 2024)):
    r = np.log(pe[y1] / pe[y0]).replace([np.inf, -np.inf], np.nan).dropna()
    out[f"persons_yoy_{y0}_{y1}"] = {
        "pairs": len(r),
        "abs_dlog_gt_0.3": int((r.abs() > 0.3).sum()),
        "median": round(float(r.median()), 3),
    }

# Сверка с SBSREG_1 (ЭР, C)
s = con.execute(
    "select year(period) y, indicator, value from core.fact_annual where dataset = 'SBSREG_1' and geo = 'ITD5' and nace_code = 'C' and indicator in ('11210','16110')"
).df()
sb = s.pivot(index="y", columns="indicator", values="value")
ul = lu[(lu.geo == "ITD5") & (lu.nace_code == "C") & (lu.sc == "TOTAL")].pivot(
    index="y", columns="indicator", values="value"
)
out["ER_C_ASIA_vs_SBSREG"] = {
    int(y): {
        "LU_asia": float(ul.loc[y, "LU"]),
        "LU_sbs": float(sb.loc[y, "11210"]),
        "persons_asia": float(ul.loc[y, "LUEMPDAA"]),
        "persons_sbs": float(sb.loc[y, "16110"]),
    }
    for y in sb.index
}
cu = base[(base.geo == "ITD5") & (base.nace_code == "C")].pivot(
    index="y", columns="indicator", values="value"
)
out["ER_C_enterprises_persons"] = {
    int(y): {c: float(v) for c, v in r.items()} for y, r in cu.iterrows()
}

(ROOT / "docs/profile").mkdir(exist_ok=True)
(ROOT / "docs/profile/istat_ASIA.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=1, default=str)
)
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
