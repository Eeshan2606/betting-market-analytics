"""Every reference query in eval/questions.json must pass the guard and run on
the committed snapshot. This checks the answer key itself, with no model call."""

import json
from pathlib import Path

import pytest

import ask_data

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "snapshot" / "warehouse.duckdb"
QUESTIONS = json.loads((ROOT / "eval" / "questions.json").read_text())
ANSWERABLE = [q for q in QUESTIONS if q.get("reference_sql")]

pytestmark = pytest.mark.skipif(not SNAPSHOT.exists(), reason="no snapshot")


@pytest.mark.parametrize("item", ANSWERABLE, ids=[q["id"] for q in ANSWERABLE])
def test_reference_sql_runs(item):
    df = ask_data.run_query(SNAPSHOT, item["reference_sql"])
    assert len(df) >= 1


def test_schema_prompt_builds_from_snapshot():
    text = ask_data.schema_text(SNAPSHOT)
    assert "gold.mart_world_cup_divergence" in text
    assert "bronze" not in text.split("Tables:")[1].split("The data compares")[0]
