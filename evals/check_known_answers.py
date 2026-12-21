"""Check the known-answer test set against the database.

Reruns the reference_sql of every question in evals/known_answers.yaml on data/olist.db (opened
read-only) and confirms it still gives the expected answer, including every also_accept reading.
Also checks the file's shape: unique ids, known groups, and the fields each kind of question needs.

This checks the test set itself, not the app. Run it after rebuilding the database or editing the file:

    python evals/check_known_answers.py

Exits with status 1 if anything fails.
"""

import argparse
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import yaml

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_TESTS = Path(__file__).resolve().parent / "known_answers.yaml"
DEFAULT_DB = PROJECT_DIR / "data" / "olist.db"

GROUPS = ("aggregation", "filter", "join", "cant_answer")
MIN_QUESTIONS = 30


def values_match(expected, actual, tolerance: float) -> bool:
    """Numbers match within the tolerance; anything else must be equal as text."""
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return abs(expected - actual) <= tolerance + 1e-9
    return str(expected) == str(actual)


def rows_match(expected_rows, actual_rows, tolerance: float, ordered: bool) -> bool:
    if len(expected_rows) != len(actual_rows):
        return False
    if not ordered:
        key = lambda row: [str(v) for v in row]
        expected_rows = sorted(expected_rows, key=key)
        actual_rows = sorted(actual_rows, key=key)
    for exp_row, act_row in zip(expected_rows, actual_rows):
        if len(exp_row) != len(act_row):
            return False
        if not all(values_match(e, a, tolerance) for e, a in zip(exp_row, act_row)):
            return False
    return True


def shape_problems(q: dict) -> list[str]:
    """Return what is missing or inconsistent in one question entry."""
    problems = []
    for field in ("id", "group", "question", "expected"):
        if not q.get(field):
            problems.append(f"missing {field}")
    if q.get("group") not in GROUPS:
        problems.append(f"unknown group {q.get('group')!r}")
    if q.get("group") == "cant_answer":
        if q.get("expected") != "cant_answer":
            problems.append("cant_answer question must have expected: cant_answer")
        if not q.get("reason"):
            problems.append("cant_answer question needs a reason")
        return problems

    expected = q.get("expected")
    if not isinstance(expected, dict) or not expected.get("columns") or not expected.get("rows"):
        problems.append("expected needs columns and rows")
        return problems
    width = len(expected["columns"])
    if any(len(row) != width for row in expected["rows"]):
        problems.append("a row has a different number of values than columns")
    for field in ("tolerance", "ordered", "reference_sql"):
        if field not in q:
            problems.append(f"missing {field}")
    unknown = set(q.get("score_only", [])) - set(expected["columns"])
    if unknown:
        problems.append(f"score_only names unknown columns {sorted(unknown)}")
    for alt in q.get("also_accept", []):
        if not alt.get("reading") or not alt.get("rows") or not alt.get("reference_sql"):
            problems.append("each also_accept needs reading, rows and reference_sql")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tests", type=Path, default=DEFAULT_TESTS, help="known-answer YAML file")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="database file")
    args = parser.parse_args()

    if not args.db.exists():
        print(f"No database at {args.db}. Run python db/build_db.py first.")
        return 1

    questions = yaml.safe_load(args.tests.read_text(encoding="utf-8"))["questions"]
    # Read-only connection: the checks can never change the database.
    conn = sqlite3.connect(f"{args.db.resolve().as_uri()}?mode=ro", uri=True)

    failures = 0
    ids = Counter(q.get("id") for q in questions)
    for qid, n in ids.items():
        if n > 1:
            print(f"FAIL  id {qid} is used {n} times")
            failures += 1

    for q in questions:
        qid = q.get("id", "?")
        problems = shape_problems(q)
        if problems:
            print(f"FAIL  {qid:5}  " + "; ".join(problems))
            failures += 1
            continue
        if q["group"] == "cant_answer":
            print(f"  ok  {qid:5}  can't answer: {q['question']}")
            continue

        checks = [("expected", q["expected"]["rows"], q["reference_sql"])]
        checks += [(f"also_accept: {a['reading']}", a["rows"], a["reference_sql"]) for a in q.get("also_accept", [])]
        for label, rows, sql in checks:
            try:
                actual = [list(r) for r in conn.execute(sql).fetchall()]
            except sqlite3.Error as err:
                print(f"FAIL  {qid:5}  {label}: SQL error: {err}")
                failures += 1
                continue
            if rows_match(rows, actual, float(q["tolerance"]), bool(q["ordered"])):
                print(f"  ok  {qid:5}  {label}")
            else:
                print(f"FAIL  {qid:5}  {label}: expected {rows}, got {actual}")
                failures += 1

    groups = Counter(q.get("group") for q in questions)
    print("\n" + ", ".join(f"{groups[g]} {g}" for g in GROUPS) + f" = {len(questions)} questions")
    for g in GROUPS:
        if groups[g] == 0:
            print(f"FAIL  no {g} questions")
            failures += 1
    if len(questions) < MIN_QUESTIONS:
        print(f"FAIL  fewer than {MIN_QUESTIONS} questions")
        failures += 1

    print("All checks passed." if failures == 0 else f"{failures} check(s) failed.")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
