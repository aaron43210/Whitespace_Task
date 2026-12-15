# Eval runner: drafts levels for every golden goal and checks them with the output guard.
# Run inside the gateway container: python -m evals.run_evals  (exit 1 below the 90% bar)
import json
import os
import sys

from app.main import draft_levels

PASS_BAR = 0.90
EVAL_FILE = os.path.join(os.path.dirname(__file__), "gas_levels.jsonl")


def run():
    passed = 0
    total = 0
    with open(EVAL_FILE) as eval_file:   # with closes the file automatically
        for line in eval_file:
            if line.strip() == "":
                continue
            case = json.loads(line)
            total = total + 1
            result = draft_levels(case)
            ok = result["outcome"] == "ok"
            if ok:
                passed = passed + 1
            print("PASS" if ok else "FAIL", case["competency"], "-", result.get("detail", ""))
    rate = passed / total
    print("Pass rate:", passed, "/", total, "=", format(100 * rate, ".0f") + "%")
    return rate


if __name__ == "__main__":
    sys.exit(0 if run() >= PASS_BAR else 1)
