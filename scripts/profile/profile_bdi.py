"""Профилирование качества: Banca d'Italia, доклады об экономике Эмилии-Романьи (2022–2026).

Запуск: uv run python scripts/profile/profile_bdi.py [каталог data]   (по умолчанию <репозиторий>/data)
Входы: data/interim/bdi_er_trade.csv (внешняя торговля ЭР), data/interim/bdi_er_tables.csv (все таблицы приложения),
для сверки с ISTAT COE_REG нужна data/imi.duckdb (необязательно).
Результат: печать + docs/profile/bdi.json. Только чтение.
Проверки торговли: структура и ключ, суммы секторов и групп стран против `Totale`, ревизии темпов между докладами,
согласие уровней и темпов, сверка с ISTAT COE_REG (ЭР, ALL).
Проверки таблиц: покрытие докладов, разбор «сырого» значения заново, пропуски, ключ, форма строк.
"""

import json
import re
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data"
t = pd.read_csv(DATA / "interim/bdi_er_trade.csv")
b = pd.read_csv(DATA / "interim/bdi_er_tables.csv")
out = {}

# ---------- Торговля ----------
o = {"rows": len(t), "editions": sorted(t.edition.unique().tolist())}
k = ["edition", "table", "segment", "flow", "metric", "year"]
o["dup_keys"] = int(t.duplicated(k).sum())
o["null_values"] = int(t.value.isna().sum())
o["rows_by_edition"] = t.groupby("edition").size().to_dict()
o["years_by_edition_level"] = {
    int(e): sorted(g[g.metric == "level_meur"].year.unique().tolist())
    for e, g in t.groupby("edition")
}

# суммы секторов против Totale: берём «чистые» сектора без строк «di cui»
sec = t[(t.table == "sector") & (t.metric == "level_meur")]
parts = sec[(sec.segment != "Totale") & ~sec.segment.str.startswith("di cui")]
sp = parts.groupby(["edition", "flow", "year"]).value.sum().rename("s").reset_index()
tot = sec[sec.segment == "Totale"][["edition", "flow", "year", "value"]]
m = sp.merge(tot, on=["edition", "flow", "year"])
m["diff"] = m.s - m.value
o["sectors_sum_vs_total"] = {
    "pairs": len(m),
    "max_abs_diff_meur": float(m["diff"].abs().max()),
    "diffs": m.round(1).to_dict("records"),
}

# группы стран: Паесе UE + Паесе extra UE = Totale
ar = t[(t.table == "area") & (t.metric == "level_meur")].pivot_table(
    index=["edition", "flow", "year"], columns="segment", values="value"
)
c = ar["Paesi UE (1)"] + ar["Paesi extra UE"] - ar["Totale"]
o["area_UE_plus_extraUE_vs_total_max_abs"] = float(c.abs().max())
c2 = ar["Area dell’euro"] + ar["Altri paesi UE"] - ar["Paesi UE (1)"]
o["area_euro_plus_otherUE_vs_UE_max_abs"] = float(c2.abs().max())
# Согласие уровня и темпа внутри пар докладов: уровень (N-1) против темпа ed.N+1 для года N
lv = t[(t.metric == "level_meur")].set_index(["table", "segment", "flow", "year"]).value
yo = t[(t.metric == "var_yoy_pct")]
rows = []
for r in yo.itertuples():
    prev = (r.table, r.segment, r.flow, r.year - 1)
    cur = (r.table, r.segment, r.flow, r.year)
    if prev in lv.index and cur in lv.index:
        impl = (lv[cur] / lv[prev] - 1) * 100
        rows.append((r.edition, r.table, r.segment, r.flow, r.year, impl, r.value))
d = pd.DataFrame(
    rows, columns=["edition", "table", "segment", "flow", "year", "implied", "reported"]
)
d["diff"] = d.implied - d.reported
o["implied_vs_reported_yoy"] = {
    "pairs": len(d),
    "abs_diff_pp_quantiles_50_90_100": [
        round(float(x), 2) for x in d["diff"].abs().quantile([0.5, 0.9, 1])
    ],
    "pairs_gt_1pp": int((d["diff"].abs() > 1).sum()),
    "worst": d.reindex(d["diff"].abs().sort_values(ascending=False).index)
    .head(6)
    .round(1)
    .to_dict("records"),
}
# Ревизии темпов между соседними докладами (год N-1 есть в ed.N и в ed.N+1)
y = yo.pivot_table(
    index=["table", "segment", "flow", "year"], columns="edition", values="value"
)
rv = []
for e in sorted(t.edition.unique())[:-1]:
    if e in y and e + 1 in y:
        z = y[[e, e + 1]].dropna()
        rv.append(
            {
                "editions": f"{e}->{e + 1}",
                "pairs": len(z),
                "changed": int((z[e] != z[e + 1]).sum()),
                "max_abs_change_pp": round(float((z[e + 1] - z[e]).abs().max()), 1),
            }
        )
o["yoy_revisions_between_editions"] = rv

# Сверка с ISTAT COE_REG (ЭР, ALL, годовой)
db = DATA / "imi.duckdb"
if db.exists():
    con = duckdb.connect(str(db), read_only=True)
    c0 = con.execute(
        "select year(period) y, indicator, value/1e6 v from core.fact_annual where dataset = 'COE_REG' and geo = 'ITD5' and nace_code = 'ALL'"
    ).df()
    bt = t[
        (t.table == "sector") & (t.segment == "Totale") & (t.metric == "level_meur")
    ].assign(indicator=lambda x: x.flow.map({"export": "EV", "import": "IV"}))
    mm = bt.merge(c0, left_on=["year", "indicator"], right_on=["y", "indicator"])
    mm["diff_pct"] = (mm.value - mm.v) / mm.v * 100
    o["vs_istat_coe_reg_total"] = (
        mm[["edition", "year", "flow", "value", "v", "diff_pct"]]
        .round(2)
        .to_dict("records")
    )
out["trade"] = o

# ---------- Таблицы приложения ----------
q = {
    "rows": len(b),
    "editions": b.edition.nunique(),
    "tables_total": int(b.groupby(["edition", "table"]).ngroups),
}
q["tables_by_edition"] = b.groupby("edition").table.nunique().to_dict()
q["values_by_edition"] = b.groupby("edition").size().to_dict()
q["null_values"] = int(b.value.isna().sum())
q["null_raw_tokens"] = b[b.value.isna()].raw.value_counts().head(8).to_dict()


def parse(raw):
    if not isinstance(raw, str):
        return np.nan
    s = raw.strip().replace("−", "-")
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", s):
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d+(,\d+)?", s):
        s = s.replace(",", ".")
    else:
        return np.nan
    return float(s)


rp = b.raw.map(parse)
both = b.value.notna() & rp.notna()
q["reparse_pairs"] = int(both.sum())
q["reparse_mismatch"] = int((both & ((b.value - rp).abs() > 1e-9)).sum())
q["value_present_raw_not_parsed"] = int((b.value.notna() & rp.isna()).sum())
q["value_null_raw_numeric"] = int((b.value.isna() & rp.notna()).sum())
key = ["edition", "table", "header", "row_label", "col", "context"]
q["dup_keys"] = int(b.duplicated(key).sum())
dg = b[b.duplicated(key, keep=False)].groupby(key, dropna=False).value.nunique()
q["dup_key_groups"] = len(dg)
q["dup_key_groups_with_different_values"] = int((dg > 1).sum())
q["tables_with_dups_top"] = (
    b[b.duplicated(key, keep=False)]
    .groupby("table")
    .size()
    .sort_values(ascending=False)
    .head(5)
    .to_dict()
)
q["has_row_index_column"] = "row_idx" in b.columns
q["dup_keys_by_edition"] = (
    b[b.duplicated(key, keep=False)].groupby("edition").size().to_dict()
)
q["titles_missing_share"] = round(
    float(b.drop_duplicates(["edition", "table"]).title.isna().mean()), 3
)
q["units_missing_share"] = round(
    float(b.drop_duplicates(["edition", "table"]).unit.isna().mean()), 3
)
nc = b.groupby(["edition", "table", "row_label"]).ncols.first().reset_index()
q["rows_total"] = len(nc)
cnt = b.groupby(["edition", "table", "row_label"]).col.nunique().reset_index()
mg = nc.merge(cnt, on=["edition", "table", "row_label"])
q["rows_with_ncols_diff_from_declared"] = int((mg.ncols != mg.col).sum())
out["tables"] = q

(ROOT / "docs/profile").mkdir(exist_ok=True)
(ROOT / "docs/profile/bdi.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=1, default=str)
)
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
