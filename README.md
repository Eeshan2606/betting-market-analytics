# Bookmakers vs Polymarket

Every day, sportsbooks and Polymarket (a prediction market) put a price on the same games. This project collects both, three times a day, for the **NBA, NFL, Premier League and La Liga**, puts them on the same scale, matches the same game across the two sources, and once results are in, scores **which one forecast better**.

**Live app:** https://eeshan-market-intelligence.streamlit.app

The data refreshes itself on GitHub's servers, with no laptop needed: full runs at 11:17, 17:17 and 23:17 UTC, timed just before each day's kickoff clusters, plus three free Polymarket-only runs. The app picks up each new warehouse.

## Why compare them

Both are forecasts of the same event, built in different ways. Bookmakers set prices with traders and models and add a margin (the vig), so their raw probabilities add up to more than 100 percent. Polymarket prices come from people trading against each other. Which is closer to reality is an open question, and with a game almost every day across four leagues, enough results pile up to start answering it.

## How it works

```
Polymarket API ─┐                                         ┌─ Streamlit app
                ├─ dlt ─> DuckDB bronze ─> dbt silver ─> gold ─┤
The Odds API ───┘         (raw, append)   (clean, match)  (marts)└─ Ask the data (AI)

Dagster job, run by GitHub Actions 3x a day. Warehouse stored as a release asset.
```

1. **Ingest (dlt).** `ingestion/polymarket.py` snapshots every game market in the next four days plus games finished in the last five. `ingestion/odds_api.py` snapshots match odds from US sportsbooks. Both append, so every run adds a point of history. One shared league list (`ingestion/config.py`) keeps both sources on the same games.
2. **Clean (dbt, silver).** Polymarket lists NBA and NFL games as one market with two teams, but football as three Yes/No markets (home, draw, away); the staging model turns both shapes into one row per outcome. Bookmaker odds are flattened from dlt's nested tables.
3. **Remove the margin.** Each bookmaker's implied probabilities are scaled to sum to 1, then averaged across bookmakers. Polymarket prices are rescaled the same way, so both sources are compared like for like.
4. **Match the same game (entity resolution).** The sources name teams differently ("Thunder" vs "Oklahoma City Thunder", "RCD Espanyol de Barcelona" vs "Espanyol"). `int_game_matches` pairs games in the same league with kickoffs within three hours, using normalized names, whole-word matching (so "Nets" never matches "Hornets") and Jaro-Winkler similarity. Odd cases go in `models/intermediate/team_name_overrides.sql`. Games that cannot be matched are listed in `mart_match_quality`, and a dbt test warns if a league's match rate drops below 70 percent.
5. **Results and scoring.** When a game settles, the winning side's Polymarket price goes to 1, so results come for free. Each finished game is scored with the **Brier score** (squared error between the last pre-kickoff probabilities and what happened; lower is better), for both sources, in `mart_games` and `mart_accuracy`.
6. **Serve.** The Streamlit app reads the gold tables with read-only connections, in UTC.

## Ask the data (AI feature)

Type a question such as "Which upcoming NBA games do the two sources disagree on most?". AI can write SQL that runs fine but answers the wrong question, so the model only drafts the query:

1. An LLM reads the table definitions and proposes **one** read-only SQL query, through a single forced tool call. Nothing runs yet.
2. The app shows the SQL and a one-line explanation. You can edit it.
3. On **Approve and run**, a guard checks it and DuckDB runs it.
4. The model writes a short answer from the returned rows. This call has no tools.

Safety, all in `dashboard/ask_data.py` and covered by tests: only a single `SELECT` (checked with DuckDB's own parser plus a blocklist); read-only connection with file and network access switched off, a 200 row limit and a 10 second timeout; raw bronze tables are hidden; the summary model sees rows as fenced data and has no tools, so a malicious cell cannot make it act. It runs on Groq's free plan by default (`openai/gpt-oss-120b` writes SQL, `openai/gpt-oss-20b` summarises, so each has its own quota), with Gemini's free tier or Anthropic Claude as alternatives. A per-session limit and a daily cap keep it inside the free quota.

## Tests

```
pip install -r requirements.txt
pytest -q tests
```

The suite runs without any network:

- `tests/test_pipeline.py` runs the **real ingestion code and the real dbt project** on recorded Polymarket responses (and synthetic bookmaker odds in The Odds API's format), in two snapshots: before six games and after they finished. It checks matching (including nickname to full name and the override model), home and away sides, margin removal, results, Brier scores worked out by hand, the unmatched report, and that a missing key or used-up quota does not break the run. It also runs the **Dagster job end to end**, the same job the scheduled Action runs.
- `tests/test_app.py` starts the real Streamlit app on that warehouse and clicks through it, including the ask, approve and answer flow with a fake model and a blocked unsafe edit.
- `tests/test_ask_data.py` covers the SQL guard, read-only access, row limit, prompts and usage caps.
- `eval/questions.json` and `eval/run_eval.py` are an 11 question answer key, including an unanswerable question and a prompt injection attempt. `python eval/run_eval.py` with `LLM_API_KEY` set scores the live model.

## Run it locally

```
pip install -r requirements.txt
cp .env.example .env            # add ODDS_API_KEY (free at the-odds-api.com)
dagster dev -m orchestration.definitions     # or run the job once:
dagster job execute -m orchestration.definitions -j market_refresh
streamlit run dashboard/app.py
```

Without a local warehouse the app downloads the latest published one. `dagster dev` also runs the job on the same full-run schedule while it is open.

## Hosting, for free

- **Pipeline:** `.github/workflows/refresh.yml` restores the last warehouse from the `data` release, runs the Dagster job, prints a summary and uploads the new file. It needs one repository secret, `ODDS_API_KEY`.
- **Timing:** neither source has a daily update; prices move continuously and the price just before kickoff is the most informative. Full runs (both sources) sit before European football (12:30 UTC onwards), NFL Sundays and evening football (18:00 to 20:00) and NBA tip-offs (from 00:00). Minutes avoid the top of the hour, when GitHub delays scheduled runs most; a late run is harmless because games are judged on each source's last snapshot before kickoff.
- **Quota:** 4 leagues x 1 credit x 3 full runs a day is about 370 Odds API credits a month, inside the 500 free. Polymarket-only runs cost nothing.
- **Staying on:** GitHub switches off schedules in public repos after 60 days without activity, so every Monday the workflow commits `docs/pipeline_status.md`, a short status page with the latest accuracy numbers.
- **App:** Streamlit Community Cloud, main file `dashboard/app.py`, with `LLM_API_KEY` (free Groq key) in Secrets for the AI feature.

## Design decisions

- **DuckDB file, not a database server.** One file holds everything, works the same locally and in CI, and costs nothing. The trade-off is a single writer, which is why the job runs steps one at a time and the app only reads.
- **Warehouse as a release asset, not committed.** Committing a binary file three times a day would bloat git history. A release asset is overwritten in place.
- **Last pre-kickoff snapshot.** Finished games are judged on what each source said before the game, never on prices that moved after it started. With three runs a day that can be some hours before kickoff for both sources, which keeps the comparison fair but not perfectly timed.
- **Results from Polymarket.** It avoids a paid results feed. The risk is a disputed settlement; a game only counts when exactly one outcome settled at 1.
- **Approval step for AI queries.** It costs one click and is what makes the pattern safe to use on real business data.

## Project history

- **v1** compared the World Cup 2026 winner market on a single day of data (see git history).
- **v2** (December 2026) moved to daily games across four leagues, added game matching, accuracy scoring, the scheduled refresh and the Ask the data feature.

**What I built vs what AI helped with:** I built v1 (ingestion, dbt layers, Dagster, dashboard) myself. For v2 I chose the direction (daily games, which leagues, accuracy scoring, a free hosted setup) and an AI coding assistant (Claude) wrote much of the code and tests, which I reviewed, ran and checked against live data.

## What I would do next

See `docs/backlog.md`: more pre-kickoff snapshots for fairer timing, calibration charts (do 70 percent favourites win 70 percent of the time?), alerts on large disagreements, and an AI written daily briefing.
