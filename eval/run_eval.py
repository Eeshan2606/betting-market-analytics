"""Live check of the model against the answer key. Needs LLM_API_KEY (free
Groq key) or ANTHROPIC_API_KEY.

    python eval/run_eval.py

Runs on the same data the app reads (see dashboard/data_source.py).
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

import ask_data  # noqa: E402

import data_source  # noqa: E402

DB, _ = data_source.resolve()


def flat(df):
    values = []
    for v in df.to_numpy().ravel().tolist():
        values.append(round(v, 3) if isinstance(v, float) else str(v))
    return sorted(values, key=str)


def main() -> int:
    assistant = ask_data.build_assistant(os.environ.get)
    if assistant is None:
        print("Set LLM_API_KEY (free Groq key) or ANTHROPIC_API_KEY first.")
        return 2
    schema = ask_data.schema_text(DB)
    items = json.loads((ROOT / "eval" / "questions.json").read_text())
    passed = 0
    for item in items:
        proposal = assistant.propose(item["question"], schema)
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
