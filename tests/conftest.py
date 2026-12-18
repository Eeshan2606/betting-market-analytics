import sys
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))


@pytest.fixture(scope="session")
def fixture_warehouse(tmp_path_factory):
    """Warehouse built by the real ingestion code and dbt from recorded responses."""
    from pipeline_fixtures import build_fixture_warehouse

    path = tmp_path_factory.mktemp("warehouse") / "warehouse.duckdb"
    with pytest.MonkeyPatch.context() as mp:
        build_fixture_warehouse(path, mp)
    return path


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
        "create table gold.mart_games as "
        "select * from (values ('nba:1', 'NBA', 0.6, 0.55)) t(game_id, league_name, bookmakers_home, polymarket_home)"
    )
    con.close()
    return path
