"""Which bookmaker leagues get fetched on an hourly run, and the quota guard."""

from datetime import datetime, timedelta, timezone

import duckdb
import pytest

import ingestion.odds_api as odds_api

NOW = datetime(2026, 12, 19, 11, 7, tzinfo=timezone.utc)


def make_db(tmp_path, fetches=(), kickoffs=()):
    """fetches: (league, hours_ago, status, credits_left); kickoffs: (league, hours_from_now)."""
    path = tmp_path / "warehouse.duckdb"
    con = duckdb.connect(str(path))
    con.execute("set TimeZone = 'UTC'")
    con.execute("create schema bronze")
    con.execute(
        "create table bronze.odds_fetch_log (fetched_at timestamptz, league varchar, status varchar, "
        "credits_remaining bigint)"
    )
    for league, hours_ago, status, left in fetches:
        con.execute(
            "insert into bronze.odds_fetch_log values (?, ?, ?, ?)",
            [NOW - timedelta(hours=hours_ago), league, status, left],
        )
    con.execute(
        "create table bronze.polymarket_game_markets (snapshot_ts timestamptz, league varchar, "
        "start_time timestamptz, market_closed boolean)"
    )
    for league, hours in kickoffs:
        con.execute(
            "insert into bronze.polymarket_game_markets values (?, ?, ?, false)",
            [NOW - timedelta(minutes=5), league, NOW + timedelta(hours=hours)],
        )
    con.close()
    return path


def recent_for_all(hours_ago=1, left=400):
    return [(lg, hours_ago, "ok", left) for lg in ("nba", "nfl", "epl", "laliga")]


def test_fresh_warehouse_fetches_every_league_once(tmp_path):
    plan, _ = odds_api.plan_fetches(tmp_path / "missing.duckdb", NOW)
    assert set(plan) == {"nba", "nfl", "epl", "laliga"}


def test_only_leagues_with_kickoffs_soon_are_fetched(tmp_path):
    db = make_db(tmp_path, fetches=recent_for_all(hours_ago=2), kickoffs=[("epl", 1.4), ("nba", 13)])
    plan, _ = odds_api.plan_fetches(db, NOW)
    assert plan == {"epl": "kickoff soon"}


def test_kickoff_fetches_are_spaced_out(tmp_path):
    db = make_db(tmp_path, fetches=recent_for_all(hours_ago=1), kickoffs=[("epl", 1)])
    plan, _ = odds_api.plan_fetches(db, NOW)
    assert plan == {}  # fetched an hour ago, within the 100 minute gap


def test_daily_baseline(tmp_path):
    fetches = [("nba", 25, "ok", 400), ("nfl", 3, "ok", 400), ("epl", 3, "ok", 400), ("laliga", 3, "ok", 400)]
    plan, _ = odds_api.plan_fetches(make_db(tmp_path, fetches=fetches), NOW)
    assert plan == {"nba": "daily baseline"}


def test_monthly_budget_stops_fetching(tmp_path, monkeypatch):
    monkeypatch.setattr(odds_api, "MONTHLY_BUDGET", 4)
    db = make_db(tmp_path, fetches=recent_for_all(hours_ago=30), kickoffs=[("epl", 1)])
    plan, summary = odds_api.plan_fetches(db, NOW)
    assert plan == {}
    assert "used this month=4/4" in summary


def test_low_api_credits_keep_a_reserve(tmp_path):
    db = make_db(tmp_path, fetches=recent_for_all(hours_ago=30, left=odds_api.RESERVE + 1), kickoffs=[("epl", 1)])
    plan, _ = odds_api.plan_fetches(db, NOW)
    assert plan == {"epl": "kickoff soon"}  # one credit above the reserve: kickoff first


def test_empty_fetch_still_counts_as_fetched(tmp_path):
    # A league with no games (off-season) returns zero events; it must not be
    # re-fetched every hour.
    db = make_db(tmp_path, fetches=recent_for_all(hours_ago=3))
    assert odds_api.plan_fetches(db, NOW)[0] == {}


@pytest.mark.parametrize("hours", [24 * 31])
def test_hourly_runs_for_a_month_stay_inside_the_free_plan(tmp_path, monkeypatch, hours):
    """Simulate a month of hourly runs with a busy fixture list."""
    db = tmp_path / "warehouse.duckdb"
    con = duckdb.connect(str(db))
    con.execute("set TimeZone = 'UTC'")
    con.execute("create schema bronze")
    con.execute(
        "create table bronze.odds_fetch_log (fetched_at timestamptz, league varchar, status varchar, credits_remaining bigint)"
    )
    con.execute(
        "create table bronze.polymarket_game_markets (snapshot_ts timestamptz, league varchar, start_time timestamptz, market_closed boolean)"
    )
    start = datetime(2026, 12, 1, 0, 7, tzinfo=timezone.utc)
    # Games every day: NBA 00:00-03:00, football 12:30-20:00, NFL 18:00-01:15.
    for day in range(32):
        base = datetime(2026, 12, 1, tzinfo=timezone.utc) + timedelta(days=day)
        for league, h in [("nba", 0), ("nba", 1.5), ("nba", 3), ("epl", 12.5), ("epl", 15), ("epl", 17.5),
                          ("epl", 20), ("laliga", 13), ("laliga", 15.25), ("laliga", 17.5), ("laliga", 20),
                          ("nfl", 18), ("nfl", 21.1), ("nfl", 25.25)]:
            con.execute("insert into bronze.polymarket_game_markets values (?, ?, ?, false)",
                        [start, league, base + timedelta(hours=h)])
    con.close()

    used = 0
    for hour in range(hours):
        now = start + timedelta(hours=hour)
        with duckdb.connect(str(db)) as c:  # keep "latest snapshot" equal to now
            c.execute("update bronze.polymarket_game_markets set snapshot_ts = ?", [now])
        plan, _ = odds_api.plan_fetches(db, now)
        with duckdb.connect(str(db)) as c:
            for league in plan:
                c.execute("insert into bronze.odds_fetch_log values (?, ?, 'ok', ?)", [now, league, 500 - used - 1])
                used += 1
    assert used <= odds_api.MONTHLY_BUDGET
    assert used > 200  # and it is actually fetching before games
