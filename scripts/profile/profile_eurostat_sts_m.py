"""Профилирование качества: Месячные и квартальные ряды: Eurostat STS (sts_*_m, sts_*_q) и ISTAT (INDXPRODIND_1_6, ORDFATT_9/10) из core.fact_monthly / fact_quarterly.

Запуск: uv run python scripts/profile/profile_eurostat_sts_m.py sts_inpr_m
Результат: печать + docs/profile/eurostat_<набор>.json. Только чтение базы.
Проверки: структура и ключ, сетка (ряд × месяц), пропуски и флаги, глубина рядов,
выбросы (робастный z изменения м/м внутри ряда), согласованность NSA/CA/SCA,
уровень иерархии NACE и граница классификаций.
"""

import json
import sys
from pathlib import Path

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DS = sys.argv[1]
FREQ = "q" if DS.endswith("_q") else "m"
TABLE = {"m": "monthly", "q": "quarterly"}[FREQ]
GAP = {"m": 31, "q": 93}[FREQ]
con = duckdb.connect(str(ROOT / "data/imi.duckdb"), read_only=True)
df = con.execute(
    "select nace_code, classification, indicator, unit, market, base_year, adjustment, period, value, status "
    f"from core.fact_{TABLE} where dataset = ? and geo = 'IT'",
    [DS],
).df()
# ISTAT: единицы нет, рынок — измерение ряда; пустые значения заменяем, иначе groupby их теряет
df["unit"] = df.unit.fillna("")
df["market"] = df.market.fillna("")
out = {"dataset": DS, "rows": len(df)}
key = ["nace_code", "indicator", "unit", "market", "adjustment"]

# 1. Структура и ключ
out["dims"] = {
    c: sorted(df[c].dropna().unique().tolist())
    for c in ("classification", "indicator", "unit", "market", "adjustment")
}
out["base_year"] = sorted(df.base_year.dropna().unique().tolist())
out["period"] = [str(df.period.min().date()), str(df.period.max().date())]
out["dup_keys"] = int(df.duplicated(key + ["period"]).sum())
n_series = df[key].drop_duplicates().shape[0]
n_per = df.period.nunique()
out["series"] = n_series
out["months"] = n_per
out["grid_expected"] = n_series * n_per
out["grid_actual"] = len(df)  # равенство = сетка полная, строк-«дыр» нет

# 2. Пропуски и флаги
out["null_values"] = int(df.value.isna().sum())
out["status_counts"] = df.status.fillna("none").value_counts().to_dict()
out["null_without_flag"] = int((df.value.isna() & df.status.isna()).sum())
out["value_with_C_flag"] = int(((df.status == "|C") & df.value.notna()).sum())
s = df.groupby(key).agg(
    nn=("value", "count"), conf=("status", lambda x: (x == "|C").sum())
)
whole = s[s.nn == 0]
partial = s[(s.nn > 0) & (s.nn < n_per)]
out["series_fully_empty"] = (
    len(whole) // df.adjustment.nunique()
)  # коды, пустые целиком
out["series_partial"] = len(partial)
out["empty_codes"] = sorted(whole.reset_index().nace_code.unique().tolist())
out["partial_codes"] = [
    "/".join(map(str, r)) for r in partial.reset_index()[key].itertuples(index=False)
]
est = df[df.status == "i"].nace_code.unique().tolist()
out["flag_i_codes"] = sorted(est)

# 3. Глубина рядов
v = df.dropna(subset=["value"]).sort_values(key + ["period"]).copy()
d = v.groupby(key).period.agg(["min", "max", "count"])
out["depth_months_min_max"] = [int(d["count"].min()), int(d["count"].max())]
out["series_shorter_than_full"] = int((d["count"] < n_per).sum())
v["gap_days"] = v.groupby(key).period.diff().dt.days
out["internal_gaps"] = int((v.gap_days > GAP).sum())

out["last_period_by_indicator"] = {
    k: str(x.date())
    for k, x in df.dropna(subset=["value"]).groupby("indicator").period.max().items()
}

# 4. Выбросы: |робастный z| > 6 изменения log(value) м/м внутри ряда (MAD)
v["dlog"] = v.groupby(key).value.transform(lambda x: np.log(x).diff())
med = v.groupby(key).dlog.transform("median")
mad = v.assign(a=(v.dlog - med).abs()).groupby(key).a.transform("median")
v["rz"] = (v.dlog - med) / (1.4826 * mad.replace(0, np.nan))
v["len"] = v.nace_code.str.len()
v["level"] = np.where(
    v.nace_code.str.fullmatch(r"C?\d\d"),
    "div2",
    np.where(
        v.nace_code.str.fullmatch(r"C?\d{3}"),
        "grp3",
        np.where(v.nace_code.str.fullmatch(r"C?(?!00)\d{4}"), "cls4", "agg/other"),
    ),
)
o = v[v.rz.abs() > 6]
out["outliers_rz6_by_adj_level"] = (
    o.groupby(["indicator", "adjustment", "level"])
    .size()
    .rename("n")
    .reset_index()
    .to_dict("records")
)
out["rows_by_level_SCA"] = v[v.adjustment == "SCA"].groupby("level").size().to_dict()
out["max_abs_dlog_by_adj_level"] = (
    v.groupby(["indicator", "adjustment", "level"])
    .dlog.apply(lambda x: round(float(x.abs().max()), 2))
    .reset_index()
    .to_dict("records")
)
out["value_le_1"] = (
    v[v.value <= 1]
    .groupby(["indicator", "nace_code", "adjustment"])
    .size()
    .rename("n")
    .reset_index()
    .to_dict("records")
)
out["value_ge_250"] = (
    v[v.value >= 250]
    .groupby(["indicator", "nace_code", "adjustment"])
    .size()
    .rename("n")
    .reset_index()
    .to_dict("records")
)
out["value_min_max"] = [float(v.value.min()), float(v.value.max())]

# 5. Согласованность корректировок на агрегате C
c = (
    v[v.nace_code == "C"]
    .assign(year=lambda x: x.period.dt.year)
    .pivot_table(
        index=["indicator", "year"],
        columns="adjustment",
        values="value",
        aggfunc="mean",
    )
    .round(2)
)
out["C_year_mean_by_adjustment"] = c.reset_index().to_dict("records")
piv = v[v.nace_code == "C"].pivot_table(
    index=["indicator", "period"], columns="adjustment", values="value"
)
out["C_std_by_adjustment"] = (
    piv.groupby("indicator").std().round(2).reset_index().to_dict("records")
)
# сглаженность SCA против NSA на всех рядах: отношение std(dlog)
sd = (
    v.groupby(["indicator", "adjustment", "level"])
    .dlog.std()
    .unstack("adjustment")
    .round(3)
)
out["std_dlog_by_level_adj"] = sd.reset_index().to_dict("records")

# 6. Иерархия и классификация
out["codes_by_level"] = (
    v[v.adjustment == "SCA"]
    .drop_duplicates("nace_code")
    .groupby("level")
    .size()
    .to_dict()
)
dom = v.drop_duplicates("nace_code").nace_code
out["non_C_codes"] = sorted([x for x in dom if not x.startswith("C")])

(ROOT / "docs/profile").mkdir(exist_ok=True)
(ROOT / f"docs/profile/eurostat_{DS}.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=1, default=str)
)
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
