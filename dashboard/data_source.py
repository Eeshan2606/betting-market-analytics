"""Find the warehouse the dashboard should read.

Order: BETTING_DB_PATH (tests, local override), then a local pipeline run
(data/warehouse.duckdb), then the copy the scheduled GitHub Action publishes
on the "data" release, downloaded and cached for a while.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_URL = (
    "https://github.com/Eeshan2606/betting-market-analytics/releases/download/data/warehouse.duckdb"
)
# The file must be called warehouse.duckdb: dbt-duckdb writes views that name
# the database by its file stem ("warehouse"), so a renamed copy breaks them.
CACHE_PATH = Path(tempfile.gettempdir()) / "betting_market" / "warehouse.duckdb"
MAX_AGE_SECONDS = 30 * 60


class NoData(RuntimeError):
    """No warehouse is available yet."""


def _download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    with urllib.request.urlopen(url, timeout=60) as resp, open(tmp, "wb") as out:
        shutil.copyfileobj(resp, out)
    os.replace(tmp, dest)  # atomic, so readers never see half a file


def resolve(data_url: str | None = None, now: float | None = None) -> tuple[Path, str]:
    """Return (path, where it came from)."""
    override = os.environ.get("BETTING_DB_PATH")
    if override:
        return Path(override), "local override"

    local = ROOT / "data" / "warehouse.duckdb"
    if local.exists():
        return local, "local pipeline run"

    now = now or time.time()
    fresh = CACHE_PATH.exists() and now - CACHE_PATH.stat().st_mtime < MAX_AGE_SECONDS
    if not fresh:
        try:
            _download(data_url or DEFAULT_DATA_URL, CACHE_PATH)
        except Exception as exc:  # keep serving a stale copy if there is one
            if not CACHE_PATH.exists():
                raise NoData(f"Could not download the latest data: {exc}") from exc
    return CACHE_PATH, "latest scheduled refresh"
