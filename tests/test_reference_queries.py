"""Every reference query in eval/questions.json must pass the guard and return
rows on the fixture warehouse. This checks the answer key itself, no model call."""

import json
from pathlib import Path

import pytest

import ask_data

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = json.loads((ROOT / "eval" / "questions.json").read_text())
ANSWERABLE = [q for q in QUESTIONS if q.get("reference_sql")]


@pytest.mark.parametrize("item", ANSWERABLE, ids=[q["id"] for q in ANSWERABLE])
def test_reference_sql_runs(item, fixture_warehouse):
    df = ask_data.run_query(fixture_warehouse, item["reference_sql"])
    assert len(df) >= 1


def test_schema_prompt_lists_gold_not_bronze(fixture_warehouse):
    text = ask_data.schema_text(fixture_warehouse)
    tables = text.split("Tables:")[1].split("The data compares")[0]
    assert "gold.mart_games" in tables
    assert "bronze." not in tables
