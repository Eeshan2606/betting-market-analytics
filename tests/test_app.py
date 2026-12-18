"""Start the real Streamlit app on the fixture warehouse and click through it."""

import json
import types
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "dashboard" / "app.py")


@pytest.fixture()
def app_env(monkeypatch, fixture_warehouse):
    monkeypatch.setenv("BETTING_DB_PATH", str(fixture_warehouse))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)


def run_app():
    return AppTest.from_file(APP, default_timeout=90).run()


def test_dashboard_renders_every_section(app_env):
    at = run_app()
    assert not at.exception
    headers = [h.value for h in at.subheader]
    for name in ["Where they disagree", "Who forecasts better", "One game over time",
                 "Recent results", "Ask the data", "Pipeline health"]:
        assert name in headers
    assert any("needs an LLM_API_KEY" in i.value for i in at.info)
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Upcoming games tracked"] == "11"
    assert metrics["Finished games scored"] == "6"
    # Times must be UTC whatever the machine's zone: snapshot B was 18 Dec 23:00 UTC.
    assert any("Data as of 18 Dec 2026, 23:00 UTC" in c.value for c in at.caption)


def test_game_picker_switches_game(app_env):
    at = run_app()
    at.selectbox[0].set_value("nba:1477085").run()
    assert not at.exception
    assert any("Result: Oklahoma City Thunder (110-116)" in c.value for c in at.caption)


class FakeOpenAI:
    sql = "select game, max_abs_gap from gold.mart_games where status = 'upcoming' order by max_abs_gap desc limit 3"

    def __init__(self, **kwargs):
        self.chat = types.SimpleNamespace(completions=self)

    def create(self, **kwargs):
        if "tools" in kwargs:
            call = types.SimpleNamespace(
                function=types.SimpleNamespace(
                    name="run_sql", arguments=json.dumps({"sql": self.sql, "explanation": "Top gaps."})
                )
            )
            msg = types.SimpleNamespace(tool_calls=[call], content=None)
        else:
            msg = types.SimpleNamespace(tool_calls=None, content="Three games listed.")
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])


def test_ask_approve_answer_flow(app_env, monkeypatch):
    import openai

    monkeypatch.setattr(openai, "OpenAI", FakeOpenAI)
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    at = run_app()
    at.text_input(key="ask_question").set_value("biggest gaps?").run()
    [b for b in at.button if b.label == "Write the SQL"][0].click().run()
    assert "limit 3" in at.text_area(key="sql_editor").value
    [b for b in at.button if b.label == "Approve and run"][0].click().run()
    assert not at.exception
    assert any("Three games listed." in s.value for s in at.success)


def test_unsafe_edit_is_blocked(app_env, monkeypatch):
    import openai

    monkeypatch.setattr(openai, "OpenAI", FakeOpenAI)
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    at = run_app()
    at.text_input(key="ask_question").set_value("hi").run()
    [b for b in at.button if b.label == "Write the SQL"][0].click().run()
    at.text_area(key="sql_editor").set_value("drop table gold.mart_games").run()
    [b for b in at.button if b.label == "Approve and run"][0].click().run()
    assert any("Blocked" in e.value for e in at.error)


def test_no_data_yet_shows_message(monkeypatch, tmp_path):
    import data_source

    monkeypatch.delenv("BETTING_DB_PATH", raising=False)
    monkeypatch.setattr(data_source, "ROOT", tmp_path)
    monkeypatch.setattr(data_source, "CACHE_PATH", tmp_path / "missing.duckdb")
    monkeypatch.setattr(data_source, "DEFAULT_DATA_URL", "http://127.0.0.1:9/none")
    with pytest.raises(data_source.NoData):
        data_source.resolve()
