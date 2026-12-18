"""Snapshot Polymarket game markets (moneyline) for the tracked leagues.

Each run stores one row per market: upcoming games with their current prices,
and recently finished games, whose winning side resolves to a price of 1.
Those resolved prices are the results used to score accuracy, so no extra
results feed is needed.
"""

from datetime import datetime, timedelta, timezone

from pathlib import Path

import dlt
import requests

from ingestion.config import DB_PATH, LEAGUES, LOOKAHEAD_DAYS, RESULTS_LOOKBACK_DAYS

EVENTS_URL = "https://gamma-api.polymarket.com/events"
PAGE_SIZE = 100
MAX_PAGES = 5


def get_json(url: str, params: dict) -> list:
    """Single place that touches the network, so tests can replace it."""
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    return resp.json()


def _is_game(event: dict) -> bool:
    return any(m.get("sportsMarketType") == "moneyline" for m in event.get("markets") or [])


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def fetch_league_events(series_id: int, now: datetime) -> list[dict]:
    """Upcoming games in the lookahead window plus recently resolved games."""
    upcoming: list[dict] = []
    for page in range(MAX_PAGES):
        batch = get_json(
            EVENTS_URL,
            {"series_id": series_id, "closed": "false", "limit": PAGE_SIZE, "offset": page * PAGE_SIZE},
        )
        upcoming.extend(batch)
        if len(batch) < PAGE_SIZE:
            break

    window_start = now - timedelta(days=1)
    window_end = now + timedelta(days=LOOKAHEAD_DAYS)
    keep = []
    for event in upcoming:
        start = _parse_ts(event.get("startTime"))
        if _is_game(event) and start and window_start <= start <= window_end:
            keep.append(event)

    resolved = get_json(
        EVENTS_URL,
        {
            "series_id": series_id,
            "closed": "true",
            "end_date_min": (now - timedelta(days=RESULTS_LOOKBACK_DAYS)).isoformat(),
            "limit": PAGE_SIZE,
        },
    )
    keep.extend(e for e in resolved if _is_game(e))

    seen, unique = set(), []
    for event in keep:
        if event["id"] not in seen:
            seen.add(event["id"])
            unique.append(event)
    return unique


def market_rows(league: str, event: dict, snapshot_ts: str) -> list[dict]:
    """Flatten one event into one row per moneyline market."""
    rows = []
    for market in event.get("markets") or []:
        if market.get("sportsMarketType") != "moneyline":
            continue
        rows.append(
            {
                "snapshot_ts": snapshot_ts,
                "league": league,
                "event_id": str(event["id"]),
                "event_slug": event.get("slug"),
                "title": event.get("title"),
                "start_time": event.get("startTime"),
                "event_ended": bool(event.get("ended", False)),
                "event_closed": bool(event.get("closed", False)),
                "score": event.get("score"),
                "market_id": str(market["id"]),
                "question": market.get("question"),
                "group_item_title": market.get("groupItemTitle"),
                "outcomes": market.get("outcomes"),
                "outcome_prices": market.get("outcomePrices"),
                "volume": market.get("volumeNum"),
                "market_closed": bool(market.get("closed", False)),
            }
        )
    return rows


@dlt.resource(
    name="polymarket_game_markets",
    write_disposition="append",
    columns={
        "score": {"data_type": "text"},
        "group_item_title": {"data_type": "text"},
        "start_time": {"data_type": "timestamp"},
        "snapshot_ts": {"data_type": "timestamp"},
    },
)
def polymarket_game_markets(now: datetime | None = None):
    now = now or datetime.now(timezone.utc)
    snapshot_ts = now.isoformat()
    for league, cfg in LEAGUES.items():
        events = fetch_league_events(cfg["polymarket_series"], now)
        print(f"[polymarket] {league}: {len(events)} games")
        for event in events:
            yield from market_rows(league, event, snapshot_ts)


def run(now: datetime | None = None, db_path=None) -> None:
    db_path = Path(db_path or DB_PATH)
    pipeline = dlt.pipeline(
        pipeline_name="betting_markets",
        destination=dlt.destinations.duckdb(str(db_path)),
        dataset_name="bronze",
        pipelines_dir=str(db_path.parent / ".dlt_pipelines"),
    )
    print(pipeline.run(polymarket_game_markets(now)))


if __name__ == "__main__":
    run()
