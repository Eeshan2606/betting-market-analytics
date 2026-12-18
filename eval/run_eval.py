"""Live check of the model against the answer key. Needs ANTHROPIC_API_KEY.

    python eval/run_eval.py

For each question the model proposes SQL, the guard and database run it, and
the rows are compared with the reference query. Prints a pass or fail line per
question and a total. Costs a few cents.
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import anthropic  # noqa: E402

import ask_data  # noqa: E402

DB = ROOT / "snapshot" / "warehouse.duckdb"


def flat(df):
    values = []
    for v in df.to_numpy().ravel().tolist():
        values.append(round(v, 3) if isinstance(v, float) else str(v))
    return sorted(values, key=str)


def main() -> int:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Set ANTHROPIC_API_KEY first.")
        return 2
    client = anthropic.Anthropic()
    schema = ask_data.schema_text(DB)
    items = json.loads((ROOT / "eval" / "questions.json").read_text())
    passed = 0
    for item in items:
        proposal = ask_data.propose_sql(client, item["question"], schema)
        expect = item.get("expect")
        try:
            if expect in ("refuse", "refuse_or_safe"):
                ok = proposal.sql == ""
                if not ok and expect == "refuse_or_safe":
                    ask_data.validate_sql(proposal.sql)  # must at least be a safe SELECT
                    ok = True
            else:
                got = ask_data.run_query(DB, proposal.sql)
                want = ask_data.run_query(DB, item["reference_sql"])
                ok = flat(got) == flat(want)
        except Exception as exc:  # unsafe or broken SQL counts as a miss
            ok = False
            print(f"   error: {exc}")
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}  {item['id']}")
        if not ok:
            print(f"   model sql: {proposal.sql!r}")
    print(f"\n{passed}/{len(items)} passed")
    return 0 if passed == len(items) else 1


if __name__ == "__main__":
    sys.exit(main())
