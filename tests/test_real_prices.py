"""Цены и оборот в реальных ценах (D58): проверки на собранной базе data/imi.duckdb."""
import json
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data/imi.duckdb"
pytestmark = pytest.mark.skipif(not DB.exists(), reason="база не собрана")


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect(str(DB), read_only=True)
    yield c
    c.close()


def test_reconciliation_report_ok():
    rep = json.loads((ROOT / "data/processed/reconciliation__prices.json").read_text())
    assert all(c["ok"] for c in rep["checks"].values())
    assert rep["splice_yoy_check"]["max_abs_diff_pp"] <= 0.15


def test_ppi_covers_all_manufacturing_divisions(con):
    n = con.sql("select count(distinct nace_code) from core.v_price_index_annual where price_series='PPI_IT_NACE' and nace_code like 'C__' and year=2022 and index_2021_100 is not null").fetchall()[0][0]
    assert n >= 23  # C10…C33 без объединённых позиций; у части подотраслей ряд неполный


def test_ppi_2021_is_100(con):
    bad = con.sql("select count(*) from core.v_price_index_annual where price_series='PPI_IT_NACE' and year=2021 and index_2021_100 is not null and abs(index_2021_100-100)>1e-9").fetchall()[0][0]
    assert bad == 0


def test_turnover_real_is_nominal_over_index(con):
    bad = con.sql("select count(*) from core.v_turnover_real_annual where deflator_status='ok' and abs(turnover_real_ppi_keur_2021*ppi_index_2021_100/100 - turnover_nominal_keur) > 1e-6*turnover_nominal_keur").fetchall()[0][0]
    assert bad == 0


def test_every_applied_index_is_named(con):
    assert con.sql("select count(*) from core.v_turnover_real_annual where deflator_status='ok' and ppi_applied is null").fetchall()[0][0] == 0
    assert con.sql("select count(*) from core.v_turnover_index_real_monthly where ppi_applied is null").fetchall()[0][0] == 0


def test_nic_spliced_is_continuous(con):
    # скачок декабрь 2025 -> январь 2026 в склеенном ряду не больше 1.5%
    rows = con.sql("select geo, period, index_value from core.v_price_index_monthly where price_series='NIC_IT_ER' and period in ('2025-12-01','2026-01-01') order by geo, period").fetchall()
    for i in range(0, len(rows), 2):
        assert abs(rows[i + 1][2] / rows[i][2] - 1) < 0.015
