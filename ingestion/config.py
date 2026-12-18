"""Shared settings for the ingestion jobs.

One place lists the leagues, so Polymarket and the bookmaker feed always
cover the same games. Odds API cost: 1 credit per league per run (one market,
one region), so 4 leagues x 3 runs a day stays inside the 500 credit free plan.
"""

import os

# No usage telemetry from dlt or dbt.
os.environ.setdefault("RUNTIME__DLTHUB_TELEMETRY", "false")
os.environ.setdefault("DBT_SEND_ANONYMOUS_USAGE_STATS", "false")
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.environ.get("WAREHOUSE_PATH", ROOT / "data" / "warehouse.duckdb"))

# league code -> Polymarket series id and The Odds API sport key
LEAGUES = {
    "nba": {"name": "NBA", "polymarket_series": 10345, "odds_sport": "basketball_nba"},
    "nfl": {"name": "NFL", "polymarket_series": 12185, "odds_sport": "americanfootball_nfl"},
    "epl": {"name": "Premier League", "polymarket_series": 10188, "odds_sport": "soccer_epl"},
    "laliga": {"name": "La Liga", "polymarket_series": 10193, "odds_sport": "soccer_spain_la_liga"},
}

# Games starting within this window are snapshotted on every run.
LOOKAHEAD_DAYS = 4
# Resolved games are re-read for this long so late results are not missed.
RESULTS_LOOKBACK_DAYS = 5
