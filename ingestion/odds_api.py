"""Snapshot bookmaker match odds (h2h) from The Odds API, only when useful.

The pipeline runs every hour, but the free plan has 500 credits a month (one
credit per league per fetch). So each league is fetched only when it matters:

  - before kickoff: a game in that league starts within KICKOFF_WINDOW and the
    league was not fetched in the last MIN_GAP; this captures the closing line
  - baseline: at least once every BASELINE_EVERY, so upcoming games always have
    a recent price
  - never above the monthly budget (MONTHLY_BUDGET credits), and never when the
    API reports fewer than RESERVE credits left

Every fetch is recorded in bronze.odds_fetch_log (league, time, status, credits
left), including fetches that return no games, so the decisions above are
based on what actually happened. If the key is missing or the quota is used
up, the run logs it and carries on, so Polymarket data still refreshes.
"""

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import dlt
import duckdb
import requests
from dotenv import load_dotenv

from ingestion.config import DB_PATH, LEAGUES

load_dotenv()

BASE_URL = "https://api.the-odds-api.com/v4/sports"
REGIONS = "us"
MARKET = "h2h"

KICKOFF_WINDOW = timedelta(hours=2)
MIN_GAP = timedelta(minutes=100)
BASELINE_EVERY = timedelta(hours=24)
MONTHLY_BUDGET = 470
RESERVE = 20


def get_odds(sport: str, api_key: str) -> requests.Response:
    """Single place that touches the network, so tests can replace it."""
    return requests.get(
        f"{BASE_URL}/{sport}/odds",
        params={"apiKey": api_key, "regions": REGIONS, "markets": MARKET, "oddsFormat": "decimal"},
        timeout=30,
    )


def _query(con, sql: str, params=None):
    try:
        return con.execute(sql, params or []).fetchall()
    except (duckdb.CatalogException, duckdb.BinderException):  # not created yet on a fresh warehouse
        return []


def plan_fetches(db_path, now: datetime) -> tuple[dict[str, str], str]:
    """Decide which leagues to fetch now. Returns ({league: reason}, summary)."""
    db_path = Path(db_path)
    last_fetch: dict[str, datetime] = {}
    imminent: set[str] = set()
    used_this_month = 0
    remaining = None

    if db_path.exists():
        with duckdb.connect(str(db_path), read_only=True) as con:
            con.execute("set TimeZone = 'UTC'")
            month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            for league, ts in _query(
                con, "select league, max(fetched_at) from bronze.odds_fetch_log group by league"
            ):
                last_fetch[league] = ts
            rows = _query(
                con,
                "select count(*) from bronze.odds_fetch_log where status = 'ok' and fetched_at >= ?",
                [month_start],
            )
            used_this_month = rows[0][0] if rows else 0
            rows = _query(
                con,
                "select credits_remaining from bronze.odds_fetch_log "
                "where credits_remaining >= 0 order by fetched_at desc limit 1",
            )
            remaining = rows[0][0] if rows else None
            for (league,) in _query(
                con,
                "select distinct league from bronze.polymarket_game_markets "
                "where snapshot_ts = (select max(snapshot_ts) from bronze.polymarket_game_markets) "
                "and not market_closed and start_time > ? and start_time <= ?",
                [now, now + KICKOFF_WINDOW],
            ):
                imminent.add(league)

    budget_left = MONTHLY_BUDGET - used_this_month
    if remaining is not None:
        budget_left = min(budget_left, remaining - RESERVE)

    plan: dict[str, str] = {}
    for league in LEAGUES:
        last = last_fetch.get(league)
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        since = None if last is None else now - last
        if league in imminent and (since is None or since >= MIN_GAP):
            plan[league] = "kickoff soon"
        elif since is None or since >= BASELINE_EVERY:
            plan[league] = "daily baseline"

    # Kickoff fetches first if the budget is tight.
    ordered = sorted(plan.items(), key=lambda kv: kv[1] != "kickoff soon")
    allowed = dict(ordered[: max(budget_left, 0)])
    summary = (
        f"credits used this month={used_this_month}/{MONTHLY_BUDGET}, api remaining={remaining}, "
        f"imminent={sorted(imminent)}, fetching={allowed or 'nothing'}"
    )
    return allowed, summary


@dlt.resource(name="bookmaker_odds", write_disposition="append")
def bookmaker_odds(now: datetime | None = None, db_path=None):
    api_key = os.environ.get("ODDS_API_KEY")
    if not api_key:
        print("[odds_api] ODDS_API_KEY not set, skipping bookmaker odds")
        return
    now = now or datetime.now(timezone.utc)
    snapshot_ts = now.isoformat()
    plan, summary = plan_fetches(db_path or DB_PATH, now)
    print(f"[odds_api] {summary}")

    for league, reason in plan.items():
        sport = LEAGUES[league]["odds_sport"]
        resp = get_odds(sport, api_key)
        log = {
            "fetched_at": snapshot_ts,
            "league": league,
            "reason": reason,
            "http_status": resp.status_code,
            "credits_remaining": -1,  # -1 = not reported
            "events": 0,
            "status": "ok",
        }
        if resp.status_code in (401, 429):
            log["status"] = "quota_or_key"
            print(f"[odds_api] stopping: {resp.status_code} (key invalid or quota used up)")
            yield dlt.mark.with_table_name(log, "odds_fetch_log")
            return
        if resp.status_code in (404, 422):
            log["status"] = "skipped"
            print(f"[odds_api] skipping {sport}: {resp.status_code}")
            yield dlt.mark.with_table_name(log, "odds_fetch_log")
            continue
        resp.raise_for_status()
        remaining = resp.headers.get("x-requests-remaining")
        log["credits_remaining"] = int(float(remaining)) if remaining not in (None, "") else -1
        events = resp.json()
        log["events"] = len(events)
        print(f"[odds_api] {league} ({reason}): {len(events)} events, credits remaining={remaining}")
        for event in events:
            event["snapshot_ts"] = snapshot_ts
            event["league"] = league
            event["sport_key_requested"] = sport
            event["market_requested"] = MARKET
            yield event
        yield dlt.mark.with_table_name(log, "odds_fetch_log")


def run(now: datetime | None = None, db_path=None) -> None:
    db_path = Path(db_path or DB_PATH)
    pipeline = dlt.pipeline(
        pipeline_name="betting_markets",
        destination=dlt.destinations.duckdb(str(db_path)),
        dataset_name="bronze",
        pipelines_dir=str(db_path.parent / ".dlt_pipelines"),
    )
    print(pipeline.run(bookmaker_odds(now, db_path)))


if __name__ == "__main__":
    run()
