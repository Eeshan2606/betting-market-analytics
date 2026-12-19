# Bookmakers vs Polymarket

**An automated, daily comparison of the two main ways the world puts a price on sporting outcomes, and a running scorecard of which one forecasts better.**

**Live app:** https://eeshan-market-intelligence.streamlit.app

---

## In plain terms

Before every game, two very different systems publish a view on who will win.

- **Sportsbooks** (DraftKings, FanDuel, BetMGM and others) set odds using professional traders and models. Their odds include a built-in margin, which is how they make money.
- **Polymarket** is a prediction market. People buy and sell shares in each outcome, and the share price works as the crowd's estimate of the probability. A price of 0.62 means the market gives that team a 62 percent chance.

Both are forecasts of the same event, but they are built in completely different ways. This project collects both, several times a day, for the **NBA, NFL, Premier League and La Liga**, puts them on the same scale, and after each game checks how close each one was to what actually happened. Over hundreds of games, that answers a simple question with data instead of opinion: **who is the better forecaster, the professionals or the crowd?**

## Why it matters

- **The question is real and largely unanswered.** Prediction markets have grown quickly and now handle very large volumes on sport. Media, analysts, traders and regulators increasingly quote their prices as if they were reliable probabilities. Whether they are more or less accurate than established sportsbooks is not something most people can check.
- **The raw numbers cannot be compared directly.** Sportsbook odds include a margin, so their implied probabilities add up to more than 100 percent. The two sources use different team names, list games in different formats and update at different times. Putting the two side by side without correcting for this gives a misleading answer.
- **A fair comparison needs time and discipline.** One game proves nothing. The only meaningful answer comes from scoring both sources the same way, on the same games, over a long period. That requires a system that runs reliably every day without anyone pressing a button.

## What makes it different

1. **Like for like.** The bookmaker margin is removed, the same game is identified across both sources, and each source is judged only on the price it gave **before kickoff**, never on prices that moved once the game started.
2. **Scored, not just displayed.** Most odds sites show today's numbers. This project keeps a history and grades every finished game with a standard accuracy measure (the Brier score), building a track record per league.
3. **Self-running and free.** The pipeline runs on a schedule in the cloud, timed around each day's kickoffs, with no laptop or paid service needed. Data quality is checked on every run.
4. **Questions in plain English.** Anyone can ask the data a question without knowing SQL. The answer is drafted by an AI model, but a person reviews and approves the query before anything runs (see below).

## What the app shows

| Section | What it answers |
|---|---|
| Headline figures | How many games are being tracked, the biggest current disagreement, and which source has been more accurate so far |
| Where they disagree | Upcoming games ranked by how far apart the two sources are |
| Who forecasts better | Accuracy per league for each source, with a clear warning while the sample is still small |
| One game over time | How each source's view of a game moved in the days before kickoff |
| Recent results | What happened, and what probability each source had given that outcome |
| Ask the data | Plain-English questions answered from the data, with human approval |
| Pipeline health | When the data was last refreshed and how well games matched across sources |

## How it works

```
Polymarket ───┐                                                  ┌─ Dashboard
              ├─> Collect ─> Clean ─> Match games ─> Score ──────┤
Sportsbooks ──┘   (raw)     (standard  (same game in   (accuracy) └─ Ask the data
                             format)    both sources)

Runs automatically in the cloud every hour; sportsbook odds are collected just before kickoffs.
```

1. **Collect.** Every hourly run takes a snapshot of each upcoming game from both sources, plus recently finished games. Snapshots are kept, so the history grows with every run. *(dlt, into a DuckDB warehouse)*
2. **Clean into one format.** Polymarket lists basketball and American football games as one two-team market, but football as three separate Yes/No markets (home win, draw, away win). Both are converted into one standard shape: one row per possible outcome. *(dbt, silver layer)*
3. **Remove the margin.** Each sportsbook's probabilities are scaled so they add up to exactly 100 percent, then averaged across sportsbooks into a single consensus. Polymarket prices are treated the same way, so both sources are compared on equal terms.
4. **Match the same game.** The two sources name teams differently, for example "Thunder" and "Oklahoma City Thunder", or "RCD Espanyol de Barcelona" and "Espanyol". Games are paired when they are in the same league, kick off within three hours of each other and have matching team names. Names are standardised first, compared as whole words (so "Nets" can never match "Hornets"), then scored for similarity. Rare cases are handled in a small overrides list (`models/intermediate/team_name_overrides.sql`). Anything that cannot be matched is listed for review, and an automatic check raises a warning if matching quality drops. *(entity resolution in `int_game_matches`)*
5. **Find the result.** When a game is settled, the winning outcome's Polymarket price goes to 1. That provides the result without a separate, paid results feed. A game only counts when exactly one outcome settled.
6. **Score accuracy.** Each finished game is scored for both sources with the **Brier score**: the squared difference between the probabilities given before kickoff and what actually happened. 0 is a perfect forecast, and lower is better. Scores are averaged per league and overall. *(dbt, gold layer)*
7. **Orchestrate and serve.** All steps run as one Dagster job. The dashboard reads the finished tables in read-only mode, so it can never interfere with the pipeline.

## Ask the data

Type a question such as *"Which upcoming NBA games do the two sources disagree on most?"*.

An AI model can write a database query that runs without errors but answers the wrong question. So the model is only allowed to **draft** the query:

1. The model reads the table descriptions and proposes **one** read-only query. It cannot do anything else.
2. The app shows the query and a one-line explanation of what it will do. The user can edit it.
3. Nothing runs until the user clicks **Approve and run**. The query is then checked again and run.
4. The model writes a short plain-English answer from the results.

Safeguards, all tested: only a single read-only `SELECT` statement is accepted; the database connection cannot change data, read files or reach the internet; results are capped at 200 rows and 10 seconds; raw data tables are hidden; and the step that summarises results has no ability to act, so text inside the data cannot be used to trick it. A per-session limit and a daily cap keep usage inside a free plan. The feature runs on Groq's free tier by default, and Gemini or Anthropic models can be used instead.

## Schedule and running cost

Neither source has a fixed daily update: prices move continuously, and the most informative price is the one just before kickoff (the closing line). So the pipeline runs **every hour** and decides on each run what is worth collecting:

- **Polymarket** is collected on every run. It is free, and the hourly history feeds the movement chart and picks up results quickly.
- **Sportsbook odds** are collected for a league only when one of its games kicks off within the next two hours (at most once every 100 minutes), plus at least once a day as a baseline. Every fetch is logged with the reason and the credits left.
- **Fair timing.** Both sources are always judged on prices taken in the same run, seconds apart, so neither side gets a fresher price.

| | |
|---|---|
| Trigger | An external scheduler (cron-job.org) starts the workflow at :07 every hour through the GitHub API. GitHub's own scheduler, which can start small repositories' runs hours late, is kept only as a backup every three hours. |
| Quota | A simulated month of hourly runs uses about 245 of the 500 free Odds API credits, and about 435 in a worst case with games every day in every league. A guard stops sportsbook fetches at 470 credits a month, or when fewer than 20 remain. Polymarket, GitHub Actions, storage and hosting are free. |
| Always available | Free Streamlit apps sleep after 12 hours without visitors, so every third hour the workflow opens the dashboard in a headless browser (`scripts/keep_app_awake.py`), clicking the wake-up button if needed. |
| Monitoring | GitHub emails on any failed run. The dashboard shows a warning if the data is more than three hours old. Every Monday the pipeline publishes `docs/pipeline_status.md`, a short status page that also keeps the repository active. |
| Storage | The warehouse is a single DuckDB file published as a release asset (not committed to git); the dashboard downloads the latest copy. |

## Testing and data quality

```
pip install -r requirements.txt
pytest -q tests
```

The test suite runs without any network connection, on recorded real Polymarket responses and sample sportsbook data in The Odds API's format, in two snapshots: before six games, and after they finished. It checks:

- game matching across naming styles, including nickname to full name and the overrides list
- that home and away are assigned correctly on both sides
- that the margin is removed (each source sums to exactly 100 percent)
- that results are read correctly, including a draw
- that Brier scores match values calculated by hand
- that unmatched games are reported
- that a missing key or an exhausted quota does not break a run
- the full Dagster job end to end, as run in production
- the dashboard itself, including the ask, approve and answer flow and a blocked unsafe query
- times always shown in UTC, whatever the server's time zone

In production, dbt checks on every run that probabilities are valid, that each game sums to 100 percent, and that matching quality has not dropped. An answer key of 11 questions (`eval/questions.json`), including an unanswerable one and an attempt to manipulate the model, measures the quality of Ask the data.

## Design decisions

- **One DuckDB file instead of a database server.** It works the same on a laptop and in the cloud and costs nothing. The trade-off is one writer at a time, so pipeline steps run in sequence and the dashboard only reads.
- **Judge both sources from the same run, just before kickoff.** Prices are paired from the same hourly run, so neither source benefits from fresher information. With kickoff-aware fetching this is usually within two hours of the start.
- **Results from settled markets.** This avoids a paid results feed. Games with an unclear settlement are excluded rather than guessed.
- **Human approval for AI-written queries.** It costs one click and is what makes the pattern safe to use on real business data.
- **Warnings rather than failures for matching quality.** A new team name should not stop the whole pipeline. It should be flagged and fixed.

## Limitations

- **Early sample.** Accuracy rankings become meaningful after a few hundred games. The dashboard says so until then.
- **Snapshot timing.** Prices are captured up to two hours before kickoff, not at the exact moment of kickoff.
- **US sportsbooks only.** The free data plan covers one region, so the consensus reflects US sportsbooks.
- **Settlement risk.** Results rely on Polymarket's settlement, which is rarely but occasionally disputed.

## Roadmap

See `docs/backlog.md`. Next steps: a calibration chart (when a source says 70 percent, does it happen 70 percent of the time?), alerts when the two sources disagree sharply, and a short daily written briefing.

## Project history

- **v1** compared a single market, the 2026 World Cup winner, on one day of data.
- **v2** (December 2026) turned it into a continuous system: daily games across four leagues, matching across sources, accuracy scoring, a cloud schedule and the Ask the data feature.

## Run it locally

```
pip install -r requirements.txt
cp .env.example .env            # add ODDS_API_KEY (free at the-odds-api.com)
dagster job execute -m orchestration.definitions -j market_refresh
streamlit run dashboard/app.py
```

Without a local warehouse, the dashboard downloads the latest published one. `dagster dev` runs the same job on the same schedule while it is open.

## Project layout

```
ingestion/        collection from Polymarket and The Odds API
dbt_project/      cleaning, margin removal, game matching, results and scoring
orchestration/    Dagster job and schedule
dashboard/        Streamlit app and the Ask the data module
.github/workflows scheduled refresh and tests
tests/ eval/      test suite and the Ask the data answer key
docs/             backlog and weekly pipeline status
```
