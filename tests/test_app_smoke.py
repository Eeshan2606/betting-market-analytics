"""Starts the real Streamlit app in-process and checks it renders."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "dashboard" / "app.py")
pytestmark = pytest.mark.skipif(
    not (ROOT / "snapshot" / "warehouse.duckdb").exists(), reason="no snapshot"
)


def test_app_renders_without_a_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert any("needs an LLM_API_KEY" in i.value for i in at.info)


def test_full_flow_with_fake_model(monkeypatch):
    import types

    import anthropic

    def tool_block():
        return types.SimpleNamespace(
            type="tool_use",
            name="run_sql",
            input={
                "sql": "select team, abs_divergence from gold.mart_world_cup_divergence "
                "order by abs_divergence desc limit 3",
                "explanation": "Top three teams by gap.",
            },
        )

    class FakeAnthropic:
        def __init__(self, **kwargs):
            self.messages = self

        def create(self, **kwargs):
            if "tools" in kwargs:
                return types.SimpleNamespace(content=[tool_block()])
            return types.SimpleNamespace(
                content=[types.SimpleNamespace(type="text", text="Three teams listed.")]
            )

    monkeypatch.setattr(anthropic, "Anthropic", FakeAnthropic)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input(key="ask_question").set_value("biggest gaps?").run()
    at.button[0].click().run()
    assert not at.exception
    assert "limit 3" in at.text_area(key="sql_editor").value

    approve = [b for b in at.button if b.label == "Approve and run"][0]
    approve.click().run()
    assert not at.exception
    assert any("Three teams listed." in s.value for s in at.success)
    assert len(at.dataframe) >= 1


def test_unsafe_edit_is_blocked(monkeypatch):
    import types

    import anthropic

    class FakeAnthropic:
        def __init__(self, **kwargs):
            self.messages = self

        def create(self, **kwargs):
            block = types.SimpleNamespace(
                type="tool_use", name="run_sql", input={"sql": "select 1", "explanation": "x"}
            )
            return types.SimpleNamespace(content=[block])

    monkeypatch.setattr(anthropic, "Anthropic", FakeAnthropic)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input(key="ask_question").set_value("hi").run()
    at.button[0].click().run()
    at.text_area(key="sql_editor").set_value("drop table gold.mart_world_cup_divergence").run()
    [b for b in at.button if b.label == "Approve and run"][0].click().run()
    assert any("Blocked" in e.value for e in at.error)


def test_full_flow_with_free_openai_compatible_provider(monkeypatch):
    import json
    import types

    import openai

    class FakeOpenAI:
        def __init__(self, **kwargs):
            assert kwargs["base_url"].startswith("https://api.groq.com")
            self.chat = types.SimpleNamespace(completions=self)

        def create(self, **kwargs):
            if "tools" in kwargs:
                call = types.SimpleNamespace(
                    function=types.SimpleNamespace(
                        name="run_sql",
                        arguments=json.dumps(
                            {
                                "sql": "select team from gold.mart_world_cup_divergence "
                                "order by polymarket_prob desc limit 1",
                                "explanation": "Top team.",
                            }
                        ),
                    )
                )
                msg = types.SimpleNamespace(tool_calls=[call], content=None)
            else:
                msg = types.SimpleNamespace(tool_calls=None, content="Free model answer.")
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])

    monkeypatch.setattr(openai, "OpenAI", FakeOpenAI)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "free-test-key")
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input(key="ask_question").set_value("who leads?").run()
    at.button[0].click().run()
    assert "limit 1" in at.text_area(key="sql_editor").value
    [b for b in at.button if b.label == "Approve and run"][0].click().run()
    assert not at.exception
    assert any("Free model answer." in s.value for s in at.success)
