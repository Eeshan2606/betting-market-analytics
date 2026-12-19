"""Bookmakers vs Polymarket: a daily comparison of two ways of pricing the same games.

Reads the gold layer of the warehouse with read-only connections, so it never
blocks the pipeline. See README.md for how the data is built.
"""

import os

import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st

import ask_data
import data_source

st.set_page_config(page_title="Bookmakers vs Polymarket", page_icon="📊", layout="wide")

SOURCE_COLORS = {"Bookmakers": "#4dabf7", "Polymarket": "#e8590c"}


@st.cache_resource(ttl=600)
def warehouse() -> tuple[str, str]:
    path, origin = data_source.resolve()
    return str(path), origin


try:
    DB_PATH, DB_ORIGIN = warehouse()
except data_source.NoData:
    st.title("Bookmakers vs Polymarket")
    st.info("The first scheduled data refresh has not finished yet. Check back in a few minutes.")
    st.stop()


@st.cache_data(ttl=600)
def query(sql: str, path: str, mtime: float) -> pd.DataFrame:
    with duckdb.connect(path, read_only=True) as con:
        con.execute("set TimeZone = 'UTC'")  # never the server's local zone
        return con.sql(sql).df()


def q(sql: str) -> pd.DataFrame:
    return query(sql, DB_PATH, os.path.getmtime(DB_PATH))


def pct(x) -> str:
    return "" if pd.isna(x) else f"{x * 100:.0f}%"


def three_way(row, prefix: str) -> str:
    parts = [pct(row[f"{prefix}_home"])]
    if not pd.isna(row[f"{prefix}_draw"]):
        parts.append(pct(row[f"{prefix}_draw"]))
    parts.append(pct(row[f"{prefix}_away"]))
    return " / ".join(parts)


games = q("select * from gold.mart_games")
accuracy = q(
    "select * from gold.mart_accuracy order by "
    "list_position(['NBA', 'NFL', 'Premier League', 'La Liga', 'All leagues'], league_name)"
)
if games.empty:
    st.title("Bookmakers vs Polymarket")
    st.info("No matched games yet. The pipeline needs one or two refreshes to collect data.")
    st.stop()

data_as_of = pd.Timestamp(games["data_as_of"].max())
upcoming = games[games["status"] == "upcoming"].copy()
finished = games[games["status"] == "final"].copy()
overall = accuracy[accuracy["league_name"] == "All leagues"]

# ---------- header ----------

st.title("Bookmakers vs Polymarket")
st.caption(
    "Sportsbooks and Polymarket price the same games every day. This app collects both "
    "several times a day for the NBA, NFL, Premier League and La Liga, removes the bookmaker "
    "margin so the numbers compare fairly, and scores which one forecast better once results "
    f"are in. Data as of {data_as_of:%d %b %Y, %H:%M} UTC."
)

age_hours = (pd.Timestamp.now(tz="UTC") - data_as_of.tz_convert("UTC")).total_seconds() / 3600
if age_hours > 3:
    st.warning(
        f"The latest data is {age_hours:.0f} hours old. The pipeline normally refreshes every hour, "
        "so a run may have been delayed or failed."
    )

k1, k2, k3, k4 = st.columns(4)
k1.metric("Upcoming games tracked", f"{len(upcoming)}")
if not upcoming.empty:
    top = upcoming.loc[upcoming["max_abs_gap"].idxmax()]
    k2.metric("Biggest disagreement now", f"{top['max_abs_gap'] * 100:.1f} pts", help=top["game"])
else:
    k2.metric("Biggest disagreement now", "n/a")
scored = int(overall["games_scored"].iloc[0]) if not overall.empty else 0
k3.metric("Finished games scored", f"{scored}")
if scored:
    row = overall.iloc[0]
    k4.metric(
        "More accurate so far",
        row["more_accurate"],
        help=f"Brier score, lower is better. Bookmakers {row['brier_bookmakers']:.3f}, "
        f"Polymarket {row['brier_polymarket']:.3f}",
    )
else:
    k4.metric("More accurate so far", "n/a")

st.divider()

# ---------- where they disagree ----------

st.subheader("Where they disagree")
st.caption(
    "Upcoming games, sorted by the largest gap between the two sources on any outcome. "
    "Probabilities are shown as home / draw / away (no draw for NBA and NFL)."
)
leagues = sorted(games["league_name"].dropna().unique())
chosen = st.multiselect("Leagues", leagues, default=leagues)
view = upcoming[upcoming["league_name"].isin(chosen)].sort_values("max_abs_gap", ascending=False)
if view.empty:
    st.info("No upcoming matched games for these leagues right now.")
else:
    table = pd.DataFrame(
        {
            "Kickoff (UTC)": pd.to_datetime(view["kickoff"]).dt.strftime("%a %d %b %H:%M"),
            "League": view["league_name"],
            "Game (home vs away)": view["game"],
            "Bookmakers": view.apply(three_way, axis=1, prefix="bookmakers"),
            "Polymarket": view.apply(three_way, axis=1, prefix="polymarket"),
            "Biggest gap (pts)": (view["max_abs_gap"] * 100).round(1),
        }
    )
    st.dataframe(table, width="stretch", hide_index=True)

# ---------- who forecasts better ----------

st.subheader("Who forecasts better")
st.caption(
    "Each finished game is scored with the Brier score: the squared error between each "
    "source's last pre-kickoff probabilities and what actually happened (0 is perfect, "
    "lower is better). Only games priced by both sources before kickoff count."
)
if not scored:
    st.info("No finished games scored yet. Results arrive a few hours after each game.")
else:
    if scored < 100:
        st.warning(
            f"Early days: {scored} games scored so far. With this few games the ranking can "
            "still flip; it becomes meaningful after a few hundred."
        )
    by_league = accuracy.melt(
        id_vars=["league_name", "games_scored"],
        value_vars=["brier_bookmakers", "brier_polymarket"],
        var_name="source",
        value_name="brier",
    )
    by_league["source"] = by_league["source"].map(
        {"brier_bookmakers": "Bookmakers", "brier_polymarket": "Polymarket"}
    )
    c1, c2 = st.columns([3, 2])
    fig = px.bar(
        by_league,
        x="league_name",
        y="brier",
        color="source",
        barmode="group",
        color_discrete_map=SOURCE_COLORS,
        labels={"league_name": "", "brier": "Average Brier score (lower is better)"},
    )
    fig.update_layout(legend_title="")
    c1.plotly_chart(fig, width="stretch")
    c2.dataframe(
        accuracy.rename(
            columns={
                "league_name": "League",
                "games_scored": "Games",
                "brier_bookmakers": "Brier: bookmakers",
                "brier_polymarket": "Brier: Polymarket",
                "favourite_won_bookmakers": "Favourite won: bookmakers",
                "favourite_won_polymarket": "Favourite won: Polymarket",
                "more_accurate": "More accurate",
            }
        ),
        width="stretch",
        hide_index=True,
    )

# ---------- one game ----------

st.subheader("One game over time")
ordered = pd.concat(
    [upcoming.sort_values("kickoff"), games[games["status"] != "upcoming"].sort_values("kickoff", ascending=False)]
)
labels = {
    r.game_id: f"{r.league_name}: {r.game} ({pd.Timestamp(r.kickoff):%d %b}, {r.status})"
    for r in ordered.itertuples()
}
game_id = st.selectbox("Game", list(labels), format_func=labels.get)
history = q(
    "select snapshot_ts, source, outcome, probability from gold.mart_game_probabilities "
    f"where game_id = '{game_id.replace(chr(39), '')}' order by snapshot_ts"
)
picked = games[games["game_id"] == game_id].iloc[0]
if history.empty:
    st.info("No snapshots for this game yet.")
else:
    fig2 = px.line(
        history,
        x="snapshot_ts",
        y="probability",
        color="outcome",
        line_dash="source",
        markers=True,
        labels={"snapshot_ts": "", "probability": "Probability (margin removed)"},
    )
    fig2.add_vline(x=pd.Timestamp(picked["kickoff"]), line_dash="dot", line_color="grey")
    fig2.update_layout(yaxis_tickformat=".0%", legend_title="")
    st.plotly_chart(fig2, width="stretch")
    note = "Dotted line: kickoff. Solid and dashed lines are the two sources."
    if picked["status"] == "final":
        note += f" Result: {picked['result']} ({picked['score']})."
    st.caption(note)

# ---------- recent results ----------

st.subheader("Recent results")
if finished.empty:
    st.info("No results yet.")
else:
    recent = finished.sort_values("kickoff", ascending=False).head(30)

    def prob_of_result(row, prefix):
        return row[f"{prefix}_{row['result_side']}"]

    st.dataframe(
        pd.DataFrame(
            {
                "Kickoff (UTC)": pd.to_datetime(recent["kickoff"]).dt.strftime("%d %b %H:%M"),
                "League": recent["league_name"],
                "Game": recent["game"],
                "Result": recent["result"] + " (" + recent["score"].fillna("") + ")",
                "Bookmakers gave it": recent.apply(prob_of_result, axis=1, prefix="bookmakers").map(pct),
                "Polymarket gave it": recent.apply(prob_of_result, axis=1, prefix="polymarket").map(pct),
            }
        ),
        width="stretch",
        hide_index=True,
    )

# ---------- ask the data ----------

MAX_SESSION_CALLS = 10


@st.cache_resource
def usage_cap() -> ask_data.UsageCap:
    return ask_data.UsageCap(per_day=180)


@st.cache_resource(ttl=3600)
def schema_for_prompt(path: str) -> str:
    return ask_data.schema_text(path)


def setting(name: str):
    value = os.environ.get(name)
    if value:
        return value
    try:
        return st.secrets[name]
    except Exception:
        return None


def get_assistant():
    return ask_data.build_assistant(setting)


def take_call() -> bool:
    """One model call, counted against the session limit and the daily cap."""
    if st.session_state.get("calls", 0) >= MAX_SESSION_CALLS:
        st.warning("Session limit reached. Reload the page to start again.")
        return False
    if not usage_cap().take():
        st.warning("The daily limit for this demo has been reached. Try again tomorrow.")
        return False
    st.session_state["calls"] = st.session_state.get("calls", 0) + 1
    return True


st.divider()
st.subheader("Ask the data")
st.caption(
    "AI can write SQL that runs fine but answers the wrong question, so here it only drafts "
    "the query. You read it, edit it if needed, and nothing runs until you approve. Access is "
    "read only, so even a bad query cannot change the data. Try: Which upcoming NBA games do "
    "the two sources disagree on most?"
)

assistant = get_assistant()
if assistant is None:
    st.info(
        "This feature needs an LLM_API_KEY (free Groq key) or an ANTHROPIC_API_KEY. "
        "The rest of the dashboard works without it."
    )
else:
    question = st.text_input("Your question", max_chars=300, key="ask_question")
    if st.button("Write the SQL") and question.strip():
        st.session_state.pop("result", None)
        if take_call():
            try:
                with st.spinner("Writing the query..."):
                    proposal = assistant.propose(question, schema_for_prompt(DB_PATH))
                st.session_state["proposal"] = proposal
                st.session_state["question_asked"] = question
                st.session_state["sql_editor"] = proposal.sql
            except Exception as exc:  # network, quota or key problems
                st.error(f"Could not reach the AI model: {type(exc).__name__}")

    proposal = st.session_state.get("proposal")
    if proposal:
        st.markdown(f"**What it will do:** {proposal.explanation}")
        if not proposal.sql:
            st.warning("The model could not answer this from the available tables.")
        else:
            sql_text = st.text_area("SQL (you can edit it)", key="sql_editor", height=180)
            if st.button("Approve and run"):
                try:
                    df = ask_data.run_query(DB_PATH, sql_text)
                except ask_data.UnsafeSQL as exc:
                    st.error(f"Blocked: {exc}")
                except duckdb.Error as exc:
                    st.error(f"The query failed: {exc}")
                else:
                    answer = ""
                    if take_call():
                        try:
                            answer = assistant.summarise(st.session_state["question_asked"], sql_text, df)
                        except Exception as exc:
                            answer = f"(Could not write a summary: {type(exc).__name__})"
                    st.session_state["result"] = (df, answer)

    if "result" in st.session_state:
        df, answer = st.session_state["result"]
        if answer:
            st.success(answer)
        st.dataframe(df, width="stretch", hide_index=True)
        if len(df) >= ask_data.MAX_ROWS:
            st.caption(f"Showing the first {ask_data.MAX_ROWS} rows.")

# ---------- pipeline health ----------

st.divider()
st.subheader("Pipeline health")
quality = q("select * from gold.mart_match_quality order by league")
snapshots = q(
    "select 'Polymarket' as source, count(distinct snapshot_ts) as snapshots, max(snapshot_ts) as latest "
    "from silver.stg_polymarket_outcomes "
    "union all select 'Bookmakers', count(distinct snapshot_ts), max(snapshot_ts) from silver.stg_bookmaker_odds"
)
h1, h2 = st.columns(2)
h1.dataframe(snapshots, width="stretch", hide_index=True)
h2.dataframe(
    quality.rename(
        columns={
            "league": "League",
            "bookmaker_games": "Bookmaker games",
            "polymarket_games": "Polymarket games",
            "matched_games": "Matched",
            "unmatched_bookmaker_games": "Bookmakers only (for review)",
            "unmatched_polymarket_games": "Polymarket only (for review)",
        }
    ),
    width="stretch",
    hide_index=True,
)
st.caption(
    "Refreshed every hour on GitHub's servers. Polymarket is collected every run; bookmaker odds are "
    "collected for a league when it has a kickoff in the next two hours, and at least once a day. "
    f"Reading: {DB_ORIGIN}. "
    "Counts cover games in the next four days, the window both sources are collected for. "
    "Games listed by one source only are shown for review; a real miss needs a team name override."
)
