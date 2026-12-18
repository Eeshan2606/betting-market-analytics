"""Snapshot bookmaker match odds (h2h) from The Odds API for the tracked leagues.

Quota: one market and one region per league, so each run costs one credit per
league. Remaining quota is printed on every call. If the key is missing or the
quota is used up, the run logs it and carries on, so Polymarket data and the
rest of the pipeline still refresh.
"""

import os
from datetime import datetime, timezone

from pathlib import Path

import dlt
import requests
from dotenv import load_dotenv

from ingestion.config import DB_PATH, LEAGUES

load_dotenv()

BASE_URL = "https://api.the-odds-api.com/v4/sports"
REGIONS = "us"
MARKET = "h2h"


def get_odds(sport: str, api_key: str) -> requests.Response:
    """Single place that touches the network, so tests can replace it."""
    return requests.get(
        f"{BASE_URL}/{sport}/odds",
        params={"apiKey": api_key, "regions": REGIONS, "markets": MARKET, "oddsFormat": "decimal"},
        timeout=30,
    )


@dlt.resource(name="bookmaker_odds", write_disposition="append")
def bookmaker_odds(now: datetime | None = None):
    api_key = os.environ.get("ODDS_API_KEY")
    if not api_key:
        print("[odds_api] ODDS_API_KEY not set, skipping bookmaker odds")
        return
    snapshot_ts = (now or datetime.now(timezone.utc)).isoformat()

    for league, cfg in LEAGUES.items():
        sport = cfg["odds_sport"]
        resp = get_odds(sport, api_key)
        if resp.status_code in (401, 429):
            print(f"[odds_api] stopping: {resp.status_code} (key invalid or quota used up)")
            return
        if resp.status_code in (404, 422):
            print(f"[odds_api] skipping {sport}: {resp.status_code}")
            continue
        resp.raise_for_status()
        print(
            f"[odds_api] {league}: quota used={resp.headers.get('x-requests-used', '?')}, "
            f"remaining={resp.headers.get('x-requests-remaining', '?')}"
        )
        for event in resp.json():
            event["snapshot_ts"] = snapshot_ts
            event["league"] = league
            event["sport_key_requested"] = sport
            event["market_requested"] = MARKET
            yield event


def run(now: datetime | None = None, db_path=None) -> None:
    db_path = Path(db_path or DB_PATH)
    pipeline = dlt.pipeline(
        pipeline_name="betting_markets",
        destination=dlt.destinations.duckdb(str(db_path)),
        dataset_name="bronze",
        pipelines_dir=str(db_path.parent / ".dlt_pipelines"),
    )
    print(pipeline.run(bookmaker_odds(now)))


if __name__ == "__main__":
    run()
