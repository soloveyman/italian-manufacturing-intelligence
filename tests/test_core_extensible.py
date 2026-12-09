"""Тест на искусственных строках: новый период и новый источник добавляются без смены схемы."""
import shutil
from pathlib import Path

import duckdb
import pytest

DB = Path("data/imi.duckdb")


@pytest.mark.skipif(not DB.exists(), reason="нет базы")
def test_new_period_and_source(tmp_path):
    tmp = tmp_path / "t.duckdb"
    shutil.copy(DB, tmp)
    c = duckdb.connect(str(tmp))
    cols_before = c.execute("describe core.fact_obs").fetchall()
    n0 = c.execute("select count(*) from core.fact_obs").fetchone()[0]
    sk = c.execute("select series_key from core.dim_series limit 1").fetchone()[0]
    # новая серия нового источника
    dim_cols = [r[0] for r in c.execute("describe core.dim_series").fetchall()]
    row = c.execute("select * from core.dim_series where series_key=?", [sk]).fetchdf()
    row["series_key"] = "TEST_NEW_SOURCE"
    if "source" in dim_cols:
        row["source"] = "TEST_SRC"
    c.register("r", row)
    c.execute("insert into core.dim_series select * from r")
    # новая наблюдение: период 2027-Q1, финальный статус, новая редакция
    obs = c.execute("select * from core.fact_obs limit 1").fetchdf()
    obs["series_key"] = "TEST_NEW_SOURCE"
    obs["period_start"] = __import__("pandas").Timestamp("2027-01-01").date()
    obs["period"] = obs["period_start"]
    obs["period_label"] = "2027-Q1"
    obs["value_status"] = "final"
    obs["value"] = 123.0
    c.register("o", obs)
    c.execute("insert into core.fact_obs select * from o")
    assert c.execute("describe core.fact_obs").fetchall() == cols_before
    assert c.execute("select count(*) from core.fact_obs").fetchone()[0] == n0 + 1
    got = c.execute(
        "select value, value_status from core.fact_obs where series_key='TEST_NEW_SOURCE'"
    ).fetchall()
    assert got == [(123.0, "final")]
    # связка со шкалой периодов и без дублей
    assert c.execute(
        "select count(*) from core.fact_obs f left join core.dim_period p using(period_start) "
        "where f.series_key='TEST_NEW_SOURCE' and p.period_start is null"
    ).fetchone()[0] == 0
    dup = c.execute(
        "select count(*) from (select series_key,geo,nace_code,period_start,edition,count(*) n "
        "from core.fact_obs group by all having n>1)"
    ).fetchone()[0]
    assert dup == 0
    c.execute("select * from core.v_coverage_summary").fetchall()
