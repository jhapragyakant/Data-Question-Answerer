"""Score the app on the known-answer test set.

Sends every question in evals/known_answers.yaml through the app, checks each answer against the
expected rows, and records the score, cost and response time:

    python evals/run_known_answers.py --label baseline
    python evals/run_known_answers.py --only AG01 JO02     # just some questions (not added to the history)

Writes the full details to evals/results/<date>-<label>.json and adds one line to
evals/score_history.md. Only this script reads evals/; the app itself never does.

How an answer is scored (the rules at the top of known_answers.yaml):
  - Each expected row must appear in the app's result, its values in the same order within the row.
    Column names don't matter and extra columns are allowed. score_only limits which values count.
  - Numbers match within the question's tolerance. A share in percent also matches as a fraction.
  - A month such as '2017-11' also matches '2017-11-01' or 'November 2017'.
  - ordered: true means the expected rows must be the first rows of the result, in that order.
  - Any also_accept reading counts as a pass too.
  - A can't-answer question passes only if the app wrote no query.
"""

import argparse
import calendar
import json
import statistics
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import yaml

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))

from app.llm import make_model  # noqa: E402
from app.pipeline import Answerer  # noqa: E402

TESTS = Path(__file__).resolve().parent / "known_answers.yaml"
RESULTS_DIR = Path(__file__).resolve().parent / "results"
HISTORY = Path(__file__).resolve().parent / "score_history.md"
GROUPS = ("aggregation", "filter", "join", "cant_answer")
STOP_AFTER_FAILED_CALLS = 3  # stop early if the model can't be reached this many times in a row


# ---------------------------------------------------------------- matching one value, row, result

def as_number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).replace(",", "").strip())
    except ValueError:
        return None


def month_forms(text: str) -> set[str]:
    """'2017-11' -> the ways the month may be written."""
    year, month = text.split("-")
    name = calendar.month_name[int(month)].lower()
    return {text, f"{name} {year}", f"{name[:3]} {year}"}


def value_matches(expected, actual, tolerance: float, is_share: bool) -> bool:
    exp_num = as_number(expected)
    if exp_num is not None and not isinstance(expected, str):
        act_num = as_number(actual)
        if act_num is None:
            return False
        if abs(exp_num - act_num) <= tolerance + 1e-9:
            return True
        return is_share and abs(exp_num - 100 * act_num) <= tolerance + 1e-9
    exp_text = str(expected).strip().lower()
    act_text = "" if actual is None else str(actual).strip().lower()
    if len(exp_text) == 7 and exp_text[4] == "-" and exp_text.replace("-", "").isdigit():
        return act_text.startswith(exp_text) or act_text in month_forms(exp_text)
    return exp_text == act_text


def row_matches(expected_values, actual_row, tolerance, shares) -> bool:
    """The expected values appear in the actual row in the same order (other values may sit between)."""
    position = 0
    for value, is_share in zip(expected_values, shares):
        while position < len(actual_row) and not value_matches(value, actual_row[position], tolerance, is_share):
            position += 1
        if position == len(actual_row):
            return False
        position += 1
    return True


def rows_match(expected_rows, actual_rows, tolerance, ordered, shares) -> bool:
    if len(actual_rows) < len(expected_rows):
        return False
    if ordered:
        return all(row_matches(e, a, tolerance, shares) for e, a in zip(expected_rows, actual_rows))
    # Any order: give every expected row its own matching actual row (a small matching search).
    candidates = [[i for i, a in enumerate(actual_rows) if row_matches(e, a, tolerance, shares)]
                  for e in expected_rows]
    owner: dict[int, int] = {}

    def assign(e: int, seen: set) -> bool:
        for a in candidates[e]:
            if a not in seen:
                seen.add(a)
                if a not in owner or assign(owner[a], seen):
                    owner[a] = e
                    return True
        return False

    return all(assign(e, set()) for e in range(len(expected_rows)))


def score(q: dict, answer) -> tuple[bool, str]:
    """Return (passed, which reading matched or why it failed)."""
    if q["group"] == "cant_answer":
        return (True, "declined") if answer.declined else (False, "wrote a query")
    if answer.declined:
        return False, "wrote no query"
    if answer.result.error:
        return False, f"query error: {answer.result.error}"

    columns = q["expected"]["columns"]
    keep = [i for i, c in enumerate(columns) if c in q.get("score_only", columns)]
    shares = [("pct" in columns[i] or "share" in columns[i]) for i in keep]
    pick = lambda rows: [[row[i] for i in keep] for row in rows]
    readings = [("expected", q["expected"]["rows"])]
    readings += [(f"also_accept: {a['reading']}", a["rows"]) for a in q.get("also_accept", [])]
    for label, rows in readings:
        if rows_match(pick(rows), answer.result.rows, float(q["tolerance"]), bool(q["ordered"]), shares):
            return True, label
    return False, "wrong result"


# ---------------------------------------------------------------- running and recording

def summarise(records: list[dict], questions: list[dict]) -> dict:
    times = [r["seconds"] for r in records if r.get("seconds") is not None]
    by_group = {g: [sum(r["passed"] for r in records if r["group"] == g),
                    sum(1 for q in questions if q["group"] == g)] for g in GROUPS}
    cost = sum(r.get("cost_usd", 0.0) for r in records)
    return {
        "passed": sum(r["passed"] for r in records),
        "total": len(questions),
        "answered": len(records),
        "by_group": by_group,
        "cost_usd": round(cost, 4),
        "cost_per_question_usd": round(cost / len(records), 5) if records else 0,
        "median_seconds": round(statistics.median(times), 1) if times else None,
        "slowest_seconds": round(max(times), 1) if times else None,
    }


def add_to_history(run: dict) -> None:
    if not HISTORY.exists():
        HISTORY.write_text(
            "# Score history\n\n"
            "Known-answer test set (evals/known_answers.yaml), one line per full run of "
            "`python evals/run_known_answers.py`.\n"
            "Cost is what the run would cost at the model's paid prices, even when a free tier was used.\n\n"
            "| Date | Label | Model | Aggregation | Filter | Join | Can't answer | Total | Cost (run / per question) "
            "| Median time | Slowest | Notes |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|\n",
            encoding="utf-8",
        )
    s = run["summary"]
    g = s["by_group"]
    pct = 100 * s["passed"] / s["total"]
    note = "" if s["answered"] == s["total"] else f"incomplete: {s['answered']} of {s['total']} asked"
    line = (f"| {run['date']} | {run['label']} | {run['model']} | "
            + " | ".join(f"{g[k][0]}/{g[k][1]}" for k in GROUPS)
            + f" | **{s['passed']}/{s['total']} ({pct:.0f}%)** | ${s['cost_usd']:.4f} / ${s['cost_per_question_usd']:.5f}"
            + f" | {s['median_seconds']} s | {s['slowest_seconds']} s | {note} |\n")
    with HISTORY.open("a", encoding="utf-8") as f:
        f.write(line)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--label", default="run", help="short name for this run, e.g. baseline")
    parser.add_argument("--only", nargs="*", help="ask only these question ids")
    parser.add_argument("--pause", type=float, default=0.0, help="seconds to wait between questions")
    args = parser.parse_args()

    questions = yaml.safe_load(TESTS.read_text(encoding="utf-8"))["questions"]
    if args.only:
        questions = [q for q in questions if q["id"] in set(args.only)]

    model = make_model()
    answerer = Answerer(model)
    records, failed_in_a_row = [], 0
    for n, q in enumerate(questions, 1):
        if n > 1 and args.pause:
            time.sleep(args.pause)
        try:
            answer = answerer.answer(q["question"])
        except Exception as err:  # the model could not be reached (for example the daily limit)
            failed_in_a_row += 1
            print(f"ERROR {q['id']:5} {type(err).__name__}: {err}")
            records.append({"id": q["id"], "group": q["group"], "question": q["question"], "passed": False,
                            "reason": f"app error: {type(err).__name__}: {err}", "seconds": None})
            if failed_in_a_row >= STOP_AFTER_FAILED_CALLS:
                print(f"Stopping: {failed_in_a_row} questions in a row could not reach the model.")
                break
            continue
        failed_in_a_row = 0
        passed, reason = score(q, answer)
        result = answer.result
        records.append({
            "id": q["id"], "group": q["group"], "question": q["question"],
            "passed": passed, "reason": reason,
            "sql": answer.sql, "declined": answer.declined,
            "query_error": result.error if result else None,
            "columns": result.columns if result else None,
            "rows": result.rows[:20] if result else None,
            "row_count": len(result.rows) if result else None,
            "truncated": result.truncated if result else None,
            "explanation": answer.explanation,
            "input_tokens": sum(u.input_tokens for u in answer.usage),
            "output_tokens": sum(u.output_tokens for u in answer.usage),
            "cost_usd": answer.cost_usd,
            "seconds": round(answer.seconds, 2),
        })
        print(f"{'pass' if passed else 'FAIL':5} {q['id']:5} {answer.seconds:5.1f} s  {reason}")

    run = {
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "label": args.label,
        "model": model.name,
        "questions": [q["id"] for q in questions],
        "summary": summarise(records, questions),
        "records": records,
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"{datetime.now():%Y-%m-%d-%H%M}-{args.label}.json"
    out.write_text(json.dumps(run, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    if not args.only:
        add_to_history(run)

    s = run["summary"]
    print(f"\nScore: {s['passed']}/{s['total']}  "
          + ", ".join(f"{g} {v[0]}/{v[1]}" for g, v in s["by_group"].items()))
    print(f"Cost: ${s['cost_usd']:.4f} (${s['cost_per_question_usd']:.5f} per question)  "
          f"Median time: {s['median_seconds']} s  Slowest: {s['slowest_seconds']} s")
    print(f"Details: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
