"""Visit the hosted dashboard in a real browser so Streamlit Community Cloud
does not put it to sleep (free apps sleep after 12 hours without visitors, and
plain HTTP pings do not count as visits). If the app is already asleep, click
its wake-up button and wait for the dashboard to load.

    python scripts/keep_app_awake.py [URL]

Exit code 0 when the dashboard loaded, 1 otherwise.
"""

import os
import sys

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

DEFAULT_URL = "https://eeshan-market-intelligence.streamlit.app"
WAKE_BUTTON = "text=Yes, get this app back up"
LOADED_MARKER = "Bookmakers vs Polymarket"


def dashboard_loaded(page, timeout_ms: int) -> bool:
    """The dashboard renders inside an iframe on Community Cloud, or directly when run locally."""
    try:
        page.wait_for_function(
            """marker => {
                const docs = [document];
                for (const f of document.querySelectorAll('iframe')) {
                    try { if (f.contentDocument) docs.push(f.contentDocument); } catch (e) {}
                }
                return docs.some(d => d.body && d.body.innerText.includes(marker) &&
                                      d.body.innerText.includes('Upcoming games tracked'));
            }""",
            arg=LOADED_MARKER,
            timeout=timeout_ms,
        )
        return True
    except PlaywrightTimeout:
        return False


def visit(url: str) -> bool:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None)
        page = browser.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(5_000)
        woke = False
        if page.locator(WAKE_BUTTON).count():
            print("App was asleep: clicking the wake-up button")
            page.locator(WAKE_BUTTON).first.click()
            woke = True
        ok = dashboard_loaded(page, 240_000 if woke else 90_000)
        browser.close()
    return ok


def main(url: str) -> int:
    for attempt in (1, 2):  # one retry: waking a sleeping app can be slow
        try:
            if visit(url):
                print("Dashboard loaded")
                return 0
            print(f"Attempt {attempt}: dashboard did not load in time")
        except Exception as exc:  # network hiccup, page error
            print(f"Attempt {attempt}: {type(exc).__name__}: {exc}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL))
