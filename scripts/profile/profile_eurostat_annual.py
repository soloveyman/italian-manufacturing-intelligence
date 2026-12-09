"""Профилирование качества: Eurostat годовые региональные наборы из core.fact_annual.

Запуск: uv run python scripts/profile/profile_eurostat_annual.py <набор>
Наборы: sbs_r_nuts2021, lfst_r_lfe2en2, nama_10r_3gva, nama_10r_3empers.
Результат: печать + docs/profile/eurostat_<набор>.json. Только чтение базы.
Проверки: структура и ключ, сетка (ряд × год), пропуски и флаги по годам,
покрытие по территориям и годам, выбросы год к году, согласованность внутри набора
(провинции = регион, части = целое), доля региона в Италии.
"""

import json
import sys
from pathlib import Path

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DS = sys.argv[1]
con = duckdb.connect(str(ROOT / "data/imi.duckdb"), read_only=True)
df = con.execute(
    "select geo, nace_code, indicator, unit, sex, age, emp_status, period, value, status "
    "from core.fact_annual where dataset = ?",
    [DS],
).df()
df["year"] = df.period.dt.year
key = ["geo", "nace_code", "indicator", "unit", "sex", "age", "emp_status"]
dims = [c for c in key if df[c].notna().any()]
out = {"dataset": DS, "rows": len(df), "key_dims": dims}

# 1. Структура и ключ
out["geos"] = sorted(df.geo.unique().tolist())
out["indicators"] = sorted(df.indicator.dropna().unique().tolist())
out["units"] = sorted(df.unit.dropna().unique().tolist())
out["years"] = sorted(df.year.unique().tolist())
out["dup_keys"] = int(df.duplicated(dims + ["year"]).sum())
n_series = df[dims].drop_duplicates().shape[0]
out["series"] = n_series
out["grid_expected"] = n_series * df.year.nunique()
out["grid_actual"] = len(df)

# 2. Пропуски и флаги
out["null_values"] = int(df.value.isna().sum())
out["status_counts"] = df.status.fillna("none").value_counts().to_dict()
out["null_without_flag"] = int((df.value.isna() & df.status.isna()).sum())
out["null_by_year_status"] = (
    df[df.value.isna()]
    .groupby(["year", df.status.fillna("none")])
    .size()
    .rename("n")
    .reset_index()
    .to_dict("records")
)
out["status_by_year"] = (
    df.groupby(["year", df.status.fillna("none")])
    .size()
    .rename("n")
    .reset_index()
    .to_dict("records")
)
cov = df.groupby("year").agg(rows=("value", "size"), values=("value", "count"))
cov["share"] = (cov["values"] / cov["rows"]).round(3)
out["coverage_by_year"] = cov.reset_index().to_dict("records")
cg = df.groupby(["geo", "year"]).value.count().unstack("year")
out["values_by_geo_year"] = cg.reset_index().to_dict("records")

# 3. Глубина: ряды, у которых нет значения хотя бы в одном году
d = df.dropna(subset=["value"]).groupby(dims).year.nunique()
out["series_with_all_years"] = int((d == df.year.nunique()).sum())
out["series_with_fewer_years"] = int((d < df.year.nunique()).sum())
out["series_without_any_value"] = n_series - len(d)

# 4. Выбросы: |ln(value_t / value_{t-1})| > 0.5 внутри ряда, только положительные
v = df.dropna(subset=["value"]).sort_values(dims + ["year"]).copy()
pos = v[v.value > 0].copy()
pos["dlog"] = pos.groupby(dims).value.transform(lambda x: np.log(x).diff())
big = pos[pos.dlog.abs() > 0.5]
out["yoy_abs_dlog_gt_0.5"] = len(big)
out["yoy_big_examples"] = (
    big.reindex(big.dlog.abs().sort_values(ascending=False).index)
    .head(10)[["geo", "nace_code", "indicator", "unit", "year", "value", "dlog"]]
    .round(3)
    .to_dict("records")
)
out["zero_or_negative"] = int((v.value <= 0).sum())
out["value_min_max"] = [float(v.value.min()), float(v.value.max())]

# 5. Согласованность
checks = {}
ER = "ITH5"
PROV = [f"ITH5{i}" for i in range(1, 10)]


def rel(a, b):
    m = a.merge(
        b,
        on=[c for c in a.columns if c not in ("value", "value_b")],
        suffixes=("", "_b"),
    )
    m = m[m.value_b.abs() > 0]
    r = (m.value - m.value_b).abs() / m.value_b.abs()
    return {
        "pairs": len(m),
        "max_rel_diff": float(r.max()) if len(m) else None,
        "pairs_diff_gt_0.5pct": int((r > 0.005).sum()),
    }


ok = v[
    [
        "geo",
        "nace_code",
        "indicator",
        "unit",
        "sex",
        "age",
        "emp_status",
        "year",
        "value",
    ]
].copy()
base = ["nace_code", "indicator", "unit", "sex", "age", "emp_status", "year"]
if DS in ("nama_10r_3gva", "nama_10r_3empers"):
    prov = (
        ok[ok.geo.isin(PROV)]
        .groupby(base, dropna=False)
        .agg(value=("value", "sum"), n=("geo", "nunique"))
        .reset_index()
    )
    prov = prov[prov.n == 9].drop(columns="n")
    er = ok[ok.geo == ER].drop(columns="geo")
    checks["sum_9_provinces_vs_ITH5"] = rel(
        prov.fillna({"sex": "", "age": "", "emp_status": ""}),
        er.rename(columns={"value": "value_b"}).fillna(
            {"sex": "", "age": "", "emp_status": ""}
        ),
    )
    it = ok[ok.geo == "IT"].drop(columns="geo")
    share = er.merge(it, on=base, suffixes=("", "_it"))
    share["s"] = share.value / share.value_it
    ex = share[
        (share.nace_code == "C")
        & (share.unit.isin(["CP_MEUR", "THS"]) | share.unit.isna())
    ]
    checks["ER_share_of_IT_C"] = (
        ex.groupby(["indicator", "emp_status", "year"], dropna=False)
        .s.mean()
        .round(4)
        .reset_index()
        .to_dict("records")
    )
if DS == "nama_10r_3empers":
    p = ok.pivot_table(
        index=["geo", "nace_code", "year"], columns="emp_status", values="value"
    ).dropna()
    checks["SAL_plus_SELF_vs_EMP"] = {
        "pairs": len(p),
        "max_abs_diff_ths": float((p.SAL + p.SELF - p.EMP).abs().max()),
    }
if DS == "nama_10r_3gva":
    p = ok.pivot_table(
        index=["geo", "nace_code", "year"], columns="unit", values="value"
    )
    checks["units"] = {c: int(p[c].count()) for c in p.columns}
    t = ok[(ok.unit == "CP_MEUR")].pivot_table(
        index=["geo", "year"], columns="nace_code", values="value"
    )
    checks["C_le_B-E_le_TOTAL"] = {
        "C_gt_B-E": int((t["C"] > t["B-E"]).sum()),
        "B-E_gt_TOTAL": int((t["B-E"] > t["TOTAL"]).sum()),
        "pairs": int(t[["C", "B-E", "TOTAL"]].dropna().shape[0]),
    }
if DS == "sbs_r_nuts2021":
    it = ok[ok.geo == "IT"].drop(columns="geo")
    er = ok[ok.geo == ER].drop(columns="geo")
    m = er.merge(it, on=base, suffixes=("", "_it"))
    add = ["LOC_NR", "EMP_LOC_NR", "WAGE_LOC_MEUR"]
    mm = m[m.indicator.isin(add)]
    checks["ER_gt_IT_additive_indicators"] = {
        "pairs": len(mm),
        "violations": int((mm.value > mm.value_it).sum()),
    }
    div = (
        ok[ok.nace_code.str.fullmatch(r"C\d\d") & ok.indicator.isin(add)]
        .groupby(["geo", "indicator", "year"])
        .agg(value=("value", "sum"), n=("nace_code", "nunique"))
        .reset_index()
    )
    tot = ok[(ok.nace_code == "C") & ok.indicator.isin(add)].rename(
        columns={"value": "value_b"}
    )[["geo", "indicator", "year", "value_b"]]
    mg = div.merge(tot, on=["geo", "indicator", "year"])
    mg["rel"] = (mg.value - mg.value_b).abs() / mg.value_b
    checks["sum_C10_C33_vs_C"] = {
        "pairs": len(mg),
        "max_rel_diff": float(mg.rel.max()),
        "rows": mg.assign(rel=mg.rel.round(4))[
            ["geo", "indicator", "year", "n", "value", "value_b", "rel"]
        ].to_dict("records"),
    }
    out["ER_confidential_codes_by_year"] = (
        df[(df.geo == ER) & (df.status == "|C")]
        .groupby("year")
        .nace_code.nunique()
        .to_dict()
    )
if DS == "lfst_r_lfe2en2":
    p = (
        ok[(ok.age == "Y15-64") | ok.age.notna()]
        .pivot_table(
            index=["geo", "nace_code", "age", "year"], columns="sex", values="value"
        )
        .dropna()
    )
    checks["M_plus_F_vs_T"] = {
        "pairs": len(p),
        "max_abs_diff_ths": float((p.M + p.F - p["T"]).abs().max()),
    }
    a = ok[ok.sex == "T"].pivot_table(
        index=["geo", "nace_code", "year"], columns="age", values="value"
    )
    parts = a[["Y15-24", "Y25-64", "Y65-74"]].sum(axis=1, min_count=3)
    checks["15-24+25-64+65-74_vs_15-74"] = {
        "pairs": int(parts.notna().sum()),
        "max_abs_diff_ths": float((parts - a["Y15-74"]).abs().max()),
    }
    out["u_flag_share_of_rows"] = round(float((df.status == "u").mean()), 3)
    out["u_flag_null_values"] = int(((df.status == "u") & df.value.isna()).sum())
out["checks"] = checks

(ROOT / "docs/profile").mkdir(exist_ok=True)
(ROOT / f"docs/profile/eurostat_{DS}.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=1, default=str)
)
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
