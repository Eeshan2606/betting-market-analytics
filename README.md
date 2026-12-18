# Betting Market Intelligence

A small data platform that compares what a bookmaker (DraftKings) and a prediction market (Polymarket) think about the same question: who wins the FIFA World Cup 2026. It collects prices twice a day, cleans them with dbt, and shows where the two sources disagree. A plain English "Ask the data" box lets you query the results with an AI model, with a human approving every query.

**Live demo:** https://eeshan-market-intelligence.streamlit.app

The hosted demo runs on a frozen snapshot of the data (8 July 2026), so the numbers do not update. The pipeline code that produced it is in this repo.

## The problem

Bookmaker odds include a margin (the vig), so their raw probabilities add up to more than 100 percent. Polymarket prices do not. To compare the two fairly you have to remove the margin first, line up the team names, and keep a history so you can see who moves first. Doing that by hand in a spreadsheet does not scale to twice daily snapshots, so I built it as a pipeline.

## How it works

```
Polymarket API ─┐                                   ┌─ Streamlit dashboard
                ├─ dlt ─> DuckDB bronze ─> dbt ─> silver ─> gold ─┤
Odds API ───────┘          (raw)                (clean)  (marts)  └─ Ask the data (AI)
                         Dagster runs it all twice a day (08:00 and 20:00 London)
```

1. **Ingest (dlt):** `ingestion/polymarket.py` and `ingestion/odds_api.py` load raw JSON into the bronze layer of a DuckDB file. The odds fetch is quota aware because the free API tier is small.
2. **Clean (dbt, silver):** staging models parse Polymarket's JSON price arrays, keep valid prices only, and extract the team name from the market question. Tests check price validity.
3. **Model (dbt, gold):** `mart_world_cup_divergence` removes the bookmaker margin by normalising probabilities to sum to 1 inside each snapshot, joins the two sources by team and day, and reports the divergence and the margin removed.
4. **Orchestrate (Dagster):** the dlt loads and dbt models are Dagster assets with a twice daily schedule, run one at a time because DuckDB allows a single writer.
5. **Serve (Streamlit):** the dashboard opens the database read only, so it never blocks the pipeline.

## Ask the data (AI feature)

Type a question such as "Which three teams have the biggest gap between DraftKings and Polymarket?". The flow keeps a person in control:

1. An LLM reads the table definitions and proposes **one** read only SQL query. It is forced to answer through a single tool call, so it cannot do anything else. Nothing runs yet.
2. The app shows the SQL and a one line explanation. You can edit the query.
3. When you click **Approve and run**, a guard checks the query, then DuckDB runs it.
4. The model writes a short answer from the returned rows. This second call has no tools.

Safety choices, all in `dashboard/ask_data.py` and covered by tests:

- Only a single `SELECT` statement is accepted. The statement type is read by DuckDB's own parser, with a word blocklist as a second layer.
- The query runs on a read only connection with external file and network access switched off, a 200 row limit and a 10 second timeout.
- Only the gold and silver schemas are shown to the model. Raw bronze tables are blocked.
- The model runs on Groq's free plan by default (`openai/gpt-oss-120b` writes the SQL, `openai/gpt-oss-20b` writes the summary, so each has its own free quota). Any OpenAI compatible API works, including Gemini's free tier, and Anthropic Claude is supported as a paid option. No card or billing is needed for the hosted demo.
- The API key is read from environment or Streamlit secrets and is never in the repo.
- A per session limit (10 model calls) and a daily cap (180 calls) keep the demo inside the free quota.
- Prompt injection: the model that writes SQL only sees the user's question and table definitions. The model that summarises sees returned rows, but has no tools and is told to treat them as data. A malicious cell could at worst change the wording of a summary, not run anything.

Known limits: it only knows this one dataset, it can write a wrong but valid query (which is why the SQL is shown first), and the daily cap is held in memory so it resets if the app restarts.

## Tests

```
pip install -r dashboard/requirements.txt pytest
pytest -q tests
```

- `tests/test_ask_data.py`: the SQL guard (allowed and blocked queries), read only and no file access, row limit, the model calls with a fake client, and the usage cap.
- `tests/test_app_smoke.py`: starts the real Streamlit app in process and runs the full ask, approve, answer flow with a fake model, plus a blocked edit.
- `tests/test_reference_queries.py`: checks the answer key below runs on the snapshot.
- `eval/questions.json` and `eval/run_eval.py`: 11 questions with reference SQL, including an unanswerable one and a prompt injection attempt. Run `python eval/run_eval.py` with `LLM_API_KEY` set to score the live model against the answer key.

## Run it locally

```
pip install -r dashboard/requirements.txt
export LLM_API_KEY=your_free_groq_key   # optional, only for Ask the data
streamlit run dashboard/app.py
```

The app uses `data/warehouse.duckdb` if you have run the pipeline, otherwise the committed `snapshot/warehouse.duckdb`.

To run the full pipeline, install `requirements.txt`, copy `.env.example` to `.env`, add an Odds API key, and start Dagster with `dagster dev -m orchestration.definitions`.

## Deploy (Streamlit Community Cloud)

1. Push this repo to GitHub (public).
2. On share.streamlit.io choose the repo, branch `main`, main file `dashboard/app.py`, Python 3.12.
3. In Advanced settings, add `LLM_API_KEY = "..."` to Secrets, using a free key from console.groq.com/keys. No card is needed.

## Project layout

```
ingestion/       dlt sources for Polymarket and the Odds API
dbt_project/     silver staging models, gold mart, tests
orchestration/   Dagster assets and schedule
dashboard/       Streamlit app and the Ask the data module
snapshot/        frozen DuckDB file used by the hosted demo
tests/ eval/     pytest suite and the model answer key
docs/backlog.md  what I plan to build next
```

## What I would do next

See `docs/backlog.md`. The main items are Brier score calibration once markets resolve, divergence alerts, and a Dockerfile.
