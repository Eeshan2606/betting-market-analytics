import sys
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))


@pytest.fixture()
def tiny_db(tmp_path):
    """Small database with the same three layers as the real warehouse."""
    path = tmp_path / "tiny.duckdb"
    con = duckdb.connect(str(path))
    con.execute("create schema bronze; create schema silver; create schema gold;")
    con.execute("create table bronze.secret_raw (token varchar)")
    con.execute("insert into bronze.secret_raw values ('do-not-leak')")
    con.execute("create view silver.stg_demo as select token as t from bronze.secret_raw")
    con.execute(
        "create table gold.mart_world_cup_divergence as "
        "select * from (values "
        "(date '2026-07-08', 'Spain', 0.19, 0.18, 0.01, 0.01, 0.02), "
        "(date '2026-07-08', 'France', 0.17, 0.20, -0.03, 0.03, 0.02)"
        ") t(snapshot_date, team, draftkings_prob, polymarket_prob, divergence, abs_divergence, vig_share)"
    )
    con.close()
    return path
