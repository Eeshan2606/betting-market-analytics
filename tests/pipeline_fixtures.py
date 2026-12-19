"""Build a small warehouse from recorded API responses, using the real
ingestion code and the real dbt project. No network.

Polymarket responses are real (recorded 19 Dec 2026). Bookmaker odds are
synthetic but use The Odds API's real response shape and team naming.

Three snapshots are loaded:
  A   13 Dec 12:00 UTC  before six games, with pre-game prices from both sources
  A2  13 Dec 15:00 UTC  Polymarket only, with a moved price for Raptors vs Thunder;
                        the comparison must ignore it (no bookmaker price then)
  B   18 Dec 23:00 UTC  those six games resolved, plus upcoming games
"""

import copy
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "tests" / "fixtures" / "polymarket_events.json").read_text())
SNAPSHOT_A = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
SNAPSHOT_A2 = datetime(2026, 12, 13, 15, 0, tzinfo=timezone.utc)  # Polymarket-only run
SNAPSHOT_B = datetime(2026, 12, 18, 23, 0, tzinfo=timezone.utc)

SERIES_TO_LEAGUE = {10345: "nba", 12185: "nfl", 10188: "epl", 10193: "laliga"}
FIXTURE_KEY = {"nba": "nba", "nfl": "nfl", "epl": "epl", "laliga": "lal"}

# Pre-game Polymarket prices for the six games that later resolved.
PREGAME_PRICES = {
    "1477085": ["0.35", "0.65"],   # Raptors vs Thunder        (Thunder won)
    "1477086": ["0.55", "0.45"],   # Pistons vs Pacers         (Pacers won)
    "1477107": ["0.62", "0.38"],   # Chargers vs Raiders       (Chargers won)
    "1477108": ["0.60", "0.40"],   # Chiefs vs Bengals         (Bengals won)
    "1519251": ["0.22", "0.26", "0.54"],  # Hull, draw, Tottenham (Hull won)
    "1519099": ["0.38", "0.30", "0.34"],  # Espanyol, draw, Celta (draw)
}


# Prices in the later Polymarket-only snapshot.
PREGAME_PRICES_A2 = {**PREGAME_PRICES, "1477085": ["0.20", "0.80"]}


def _reopen(event: dict, prices_by_id=None) -> dict:
    """Turn a resolved event back into its pre-game state."""
    prices_by_id = prices_by_id or PREGAME_PRICES
    e = copy.deepcopy(event)
    e["closed"] = False
    e.pop("ended", None)
    e.pop("score", None)
    prices = prices_by_id[e["id"]]
    for i, m in enumerate(e["markets"]):
        m["closed"] = False
        if json.loads(m["outcomes"]) == ["Yes", "No"]:
            yes = float(prices[i])
            m["outcomePrices"] = json.dumps([prices[i], f"{1 - yes:.2f}"])
        else:
            m["outcomePrices"] = json.dumps(prices)
    return e


def fake_polymarket(snapshot: datetime):
    def get_json(url, params):
        league = SERIES_TO_LEAGUE[params["series_id"]]
        events = FIXTURE[FIXTURE_KEY[league]]
        resolved = [e for e in events if e.get("closed")]
        upcoming = [e for e in events if not e.get("closed")]
        if snapshot in (SNAPSHOT_A, SNAPSHOT_A2):
            prices = PREGAME_PRICES if snapshot == SNAPSHOT_A else PREGAME_PRICES_A2
            return [] if params["closed"] == "true" else [_reopen(e, prices) for e in resolved]
        if params["closed"] == "true":
            return resolved
        return upcoming if params.get("offset", 0) == 0 else []

    return get_json


def _event(eid, sport, commence, home, away, books):
    return {
        "id": eid,
        "sport_key": sport,
        "commence_time": commence,
        "home_team": home,
        "away_team": away,
        "bookmakers": [
            {
                "key": key,
                "title": key,
                "markets": [
                    {"key": "h2h", "outcomes": [{"name": n, "price": p} for n, p in prices.items()]}
                ],
            }
            for key, prices in books.items()
        ],
    }


def _two(home, away, h1, a1, h2, a2):
    return {"draftkings": {home: h1, away: a1}, "fanduel": {home: h2, away: a2}}


def _three(home, away, h, d, a):
    return {
        "draftkings": {home: h, "Draw": d, away: a},
        "betmgm": {home: h + 0.05, "Draw": d - 0.1, away: a + 0.05},
    }


ODDS = {
    SNAPSHOT_A: {
        "basketball_nba": [
            _event("o-nba-1", "basketball_nba", "2026-12-13T20:30:00Z", "Oklahoma City Thunder", "Toronto Raptors",
                   _two("Oklahoma City Thunder", "Toronto Raptors", 1.50, 2.70, 1.53, 2.60)),
            _event("o-nba-2", "basketball_nba", "2026-12-13T22:00:00Z", "Indiana Pacers", "Detroit Pistons",
                   _two("Indiana Pacers", "Detroit Pistons", 2.00, 1.85, 2.05, 1.80)),
        ],
        "americanfootball_nfl": [
            _event("o-nfl-1", "americanfootball_nfl", "2026-12-13T21:05:00Z", "Las Vegas Raiders", "Los Angeles Chargers",
                   _two("Las Vegas Raiders", "Los Angeles Chargers", 2.90, 1.45, 2.80, 1.47)),
            _event("o-nfl-2", "americanfootball_nfl", "2026-12-13T18:00:00Z", "Cincinnati Bengals", "Kansas City Chiefs",
                   _two("Cincinnati Bengals", "Kansas City Chiefs", 2.20, 1.70, 2.25, 1.68)),
        ],
        "soccer_epl": [
            _event("o-epl-1", "soccer_epl", "2026-12-14T20:00:00Z", "Hull City", "Tottenham Hotspur",
                   _three("Hull City", "Tottenham Hotspur", 4.5, 3.9, 1.75)),
        ],
        "soccer_spain_la_liga": [
            _event("o-lal-1", "soccer_spain_la_liga", "2026-12-14T20:00:00Z", "Espanyol", "Celta Vigo",
                   _three("Espanyol", "Celta Vigo", 2.5, 3.2, 2.9)),
        ],
    },
    SNAPSHOT_B: {
        "basketball_nba": [
            _event("o-nba-3", "basketball_nba", "2026-12-19T00:00:00Z", "Charlotte Hornets", "Oklahoma City Thunder",
                   _two("Charlotte Hornets", "Oklahoma City Thunder", 2.40, 1.62, 2.45, 1.60)),
            _event("o-nba-4", "basketball_nba", "2026-12-19T01:00:00Z", "Miami Heat", "Los Angeles Clippers",
                   _two("Miami Heat", "Los Angeles Clippers", 1.30, 3.60, 1.28, 3.80)),
            _event("o-nba-5", "basketball_nba", "2026-12-19T00:00:00Z", "Washington Wizards", "New York Knicks",
                   _two("Washington Wizards", "New York Knicks", 3.10, 1.40, 3.00, 1.42)),
            # Listed by bookmakers only: must show up as unmatched.
            _event("o-nba-6", "basketball_nba", "2026-12-19T00:30:00Z", "Brooklyn Nets", "Boston Celtics",
                   _two("Brooklyn Nets", "Boston Celtics", 4.00, 1.25, 4.10, 1.24)),
        ],
        "americanfootball_nfl": [
            _event("o-nfl-3", "americanfootball_nfl", "2026-12-19T22:00:00Z", "Philadelphia Eagles", "Seattle Seahawks",
                   _two("Philadelphia Eagles", "Seattle Seahawks", 4.80, 1.20, 4.60, 1.21)),
            _event("o-nfl-4", "americanfootball_nfl", "2026-12-20T01:20:00Z", "Buffalo Bills", "Chicago Bears",
                   _two("Buffalo Bills", "Chicago Bears", 1.60, 2.45, 1.62, 2.40)),
            _event("o-nfl-5", "americanfootball_nfl", "2026-12-20T18:00:00Z", "Houston Texans", "Jacksonville Jaguars",
                   _two("Houston Texans", "Jacksonville Jaguars", 1.55, 2.55, 1.57, 2.50)),
        ],
        "soccer_epl": [
            _event("o-epl-2", "soccer_epl", "2026-12-19T12:30:00Z", "Brentford", "Newcastle United",
                   _three("Brentford", "Newcastle United", 2.05, 3.8, 3.6)),
            _event("o-epl-3", "soccer_epl", "2026-12-19T15:00:00Z", "Manchester City", "Hull City",
                   _three("Manchester City", "Hull City", 1.25, 6.5, 11.0)),
            _event("o-epl-4", "soccer_epl", "2026-12-19T15:00:00Z", "Leeds United", "Fulham",
                   _three("Leeds United", "Fulham", 1.90, 3.6, 4.2)),
        ],
        "soccer_spain_la_liga": [
            _event("o-lal-2", "soccer_spain_la_liga", "2026-12-19T13:00:00Z", "Sevilla", "Racing Santander",
                   _three("Sevilla", "Racing Santander", 1.55, 4.2, 6.0)),
            _event("o-lal-3", "soccer_spain_la_liga", "2026-12-19T15:15:00Z", "Valencia", "Espanyol",
                   _three("Valencia", "Espanyol", 2.30, 3.3, 3.4)),
            _event("o-lal-4", "soccer_spain_la_liga", "2026-12-19T17:30:00Z", "Osasuna", "Villarreal",
                   _three("Osasuna", "Villarreal", 3.3, 3.4, 2.2)),
        ],
    },
}


class FakeResponse:
    status_code = 200
    headers = {"x-requests-used": "4", "x-requests-remaining": "496"}

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return copy.deepcopy(self._payload)

    def raise_for_status(self):
        pass


def fake_odds(snapshot: datetime):
    def get_odds(sport, api_key):
        return FakeResponse(ODDS[snapshot].get(sport, []))

    return get_odds


def run_dbt(db_path: Path) -> None:
    """dbt runs in its own process so it releases the database file."""
    import subprocess
    import sys

    project = ROOT / "dbt_project"
    env = {**os.environ, "WAREHOUSE_PATH": str(db_path), "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    result = subprocess.run(
        [sys.executable, "-m", "dbt.cli.main", "build", "--project-dir", str(project),
         "--profiles-dir", str(project), "--target-path", str(db_path.parent / "dbt_target"),
         "--log-path", str(db_path.parent / "dbt_logs")],
        env=env, capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError("dbt build failed:\n" + result.stdout[-4000:] + result.stderr[-2000:])


def build_fixture_warehouse(db_path: Path, monkeypatch) -> Path:
    import ingestion.odds_api as odds_api
    import ingestion.polymarket as polymarket

    monkeypatch.setenv("ODDS_API_KEY", "fixture-key")
    for snapshot in (SNAPSHOT_A, SNAPSHOT_A2, SNAPSHOT_B):
        monkeypatch.setattr(polymarket, "get_json", fake_polymarket(snapshot))
        monkeypatch.setattr(odds_api, "get_odds", fake_odds(snapshot))
        polymarket.run(now=snapshot, db_path=db_path)
        if snapshot != SNAPSHOT_A2:  # A2 is a Polymarket-only run
            odds_api.run(now=snapshot, db_path=db_path)
    run_dbt(db_path)
    return db_path
