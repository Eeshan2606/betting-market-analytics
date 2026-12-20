"""End-to-end pipeline tests on recorded API responses (no network)."""

from datetime import datetime

import duckdb
import pytest


@pytest.fixture(scope="module")
def con(fixture_warehouse):
    with duckdb.connect(str(fixture_warehouse), read_only=True) as c:
        yield c


def test_every_fixture_game_is_matched(con):
    assert con.execute("select count(*) from gold.mart_games").fetchone()[0] == 17


def test_nickname_and_full_name_match_with_correct_sides(con):
    # Polymarket says "Raptors vs. Thunder" at 0.35 / 0.65; the bookmakers list
    # Oklahoma City Thunder at home. Home must be Thunder at 0.65.
    row = con.execute(
        "select home_team, polymarket_home from gold.mart_games where game_id = 'nba:1477085'"
    ).fetchone()
    assert row[0] == "Oklahoma City Thunder"
    assert row[1] == pytest.approx(0.65, abs=1e-6)


def test_both_sources_are_judged_from_the_same_run(con):
    # A later Polymarket-only snapshot moved Thunder to 0.80. There was no
    # bookmaker price at that time, so the comparison must keep the pair from
    # the 12:00 run (0.65), taken seconds apart.
    row = con.execute(
        "select polymarket_home, pairing_gap_seconds, polymarket_snapshot_ts = bookmakers_snapshot_ts "
        "from gold.mart_games where game_id = 'nba:1477085'"
    ).fetchone()
    assert row[0] == pytest.approx(0.65, abs=1e-6)
    assert row[1] < 60
    history = con.execute(
        "select count(distinct snapshot_ts) from gold.mart_game_probabilities "
        "where game_id = 'nba:1477085' and source = 'Polymarket'"
    ).fetchone()[0]
    assert history == 2  # the extra run still feeds the chart


def test_override_model_matches_renamed_club(con):
    assert con.execute(
        "select count(*) from gold.mart_games where game = 'Sevilla vs Racing Santander'"
    ).fetchone()[0] == 1


def test_results_come_from_resolved_markets(con):
    results = dict(
        con.execute("select game_id, result from gold.mart_games where status = 'final'").fetchall()
    )
    assert results == {
        "nba:1477085": "Oklahoma City Thunder",
        "nba:1477086": "Indiana Pacers",
        "nfl:1477107": "Los Angeles Chargers",
        "nfl:1477108": "Cincinnati Bengals",
        "epl:1519251": "Hull City",
        "laliga:1519099": "Draw",
    }


def test_bookmaker_margin_is_removed(con):
    totals = con.execute(
        "select sum(probability) from gold.mart_game_probabilities "
        "where source = 'Bookmakers' group by game_id, snapshot_ts"
    ).fetchall()
    assert all(t[0] == pytest.approx(1, abs=1e-9) for t in totals)


def test_brier_score_by_hand(con):
    # Espanyol vs Celta ended in a draw. Polymarket pre-game: 0.38 / 0.30 / 0.34,
    # rescaled to sum to 1.
    raw = [0.38, 0.30, 0.34]
    p_home, p_draw, p_away = (x / sum(raw) for x in raw)
    expected = p_home**2 + (p_draw - 1) ** 2 + p_away**2
    got = con.execute(
        "select brier_polymarket from gold.mart_games where game_id = 'laliga:1519099'"
    ).fetchone()[0]
    assert got == pytest.approx(expected, abs=1e-9)


def test_accuracy_counts_only_finished_games(con):
    row = con.execute(
        "select games_scored from gold.mart_accuracy where league_name = 'All leagues'"
    ).fetchone()
    assert row[0] == 6


def test_unmatched_games_are_reported(con):
    rows = {
        r[0]: r[1:]
        for r in con.execute(
            "select league, unmatched_bookmaker_games, matched_games, polymarket_games from gold.mart_match_quality"
        ).fetchall()
    }
    assert rows["nba"][0] == "Brooklyn Nets vs Boston Celtics"
    assert rows["nfl"][0] is None
    # Every Polymarket game in the window was matched.
    assert all(matched == poly for _, matched, poly in rows.values())


def test_missing_odds_key_skips_bookmakers_without_failing(monkeypatch):
    import ingestion.odds_api as odds_api

    monkeypatch.delenv("ODDS_API_KEY", raising=False)
    assert list(odds_api.bookmaker_odds()) == []


def test_quota_exhausted_stops_cleanly(monkeypatch):
    import ingestion.odds_api as odds_api

    class Resp:
        status_code = 429
        headers = {}

    monkeypatch.setenv("ODDS_API_KEY", "k")
    monkeypatch.setattr(odds_api, "get_odds", lambda sport, key: Resp())
    rows = list(odds_api.bookmaker_odds(db_path="/nonexistent/warehouse.duckdb"))
    assert len(rows) == 1  # only the fetch log entry, then it stops


def _dbt_parse():
    import os
    import subprocess
    import sys

    from pipeline_fixtures import ROOT

    project = ROOT / "dbt_project"
    subprocess.run(
        [sys.executable, "-m", "dbt.cli.main", "parse", "--project-dir", str(project), "--profiles-dir", str(project)],
        check=True, capture_output=True, env={**os.environ, "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"},
    )


def test_dagster_job_runs_the_whole_pipeline(tmp_path, monkeypatch):
    """The same Dagster job the scheduled GitHub Action runs, on recorded data."""
    from pipeline_fixtures import SNAPSHOT_B, fake_odds, fake_polymarket

    _dbt_parse()
    db = tmp_path / "warehouse.duckdb"
    monkeypatch.setenv("WAREHOUSE_PATH", str(db))
    monkeypatch.setenv("ODDS_API_KEY", "fixture-key")

    import ingestion.odds_api as odds_api
    import ingestion.polymarket as polymarket
    import orchestration.definitions as d

    monkeypatch.setattr(polymarket, "DB_PATH", db)
    monkeypatch.setattr(odds_api, "DB_PATH", db)
    monkeypatch.setattr(polymarket, "get_json", fake_polymarket(SNAPSHOT_B))
    monkeypatch.setattr(odds_api, "get_odds", fake_odds(SNAPSHOT_B))

    # The job reads the real clock, but the recorded data belongs to SNAPSHOT_B.
    # Freeze "now" at that moment so this test gives the same result on any date.
    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return SNAPSHOT_B if tz is not None else SNAPSHOT_B.replace(tzinfo=None)

    monkeypatch.setattr(polymarket, "datetime", FrozenDatetime)
    monkeypatch.setattr(odds_api, "datetime", FrozenDatetime)

    result = d.defs.get_job_def("market_refresh").execute_in_process(
        run_config={}, raise_on_error=True
    )
    assert result.success
    with duckdb.connect(str(db), read_only=True) as c:
        assert c.execute("select count(*) from gold.mart_games").fetchone()[0] == 11
