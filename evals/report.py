"""Turn a scoring run's results file into a readable report of every answer.

    python evals/report.py evals/results/2026-12-22-0003-baseline.json

Writes a Markdown file next to the results file (same name, .md) with, for every question: whether it
passed and why, the query the app wrote, the first rows of its result and its explanation.
"""

import argparse
import json
import sys
from pathlib import Path

ROWS_SHOWN = 10
READABLE = {"expected": "matched the expected answer", "declined": "declined to answer"}
GROUP_NAMES = {"aggregation": "Totals and other aggregations", "filter": "Filters",
               "join": "Joins across tables", "cant_answer": "Questions the data can't answer"}


def cell(value) -> str:
    text = "NULL" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def table(columns, rows) -> list[str]:
    if not columns:
        return []
    lines = ["| " + " | ".join(cell(c) for c in columns) + " |", "|" + "---|" * len(columns)]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows[:ROWS_SHOWN]]
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("results", type=Path, help="a results .json file from run_known_answers.py")
    args = parser.parse_args()
    run = json.loads(args.results.read_text(encoding="utf-8"))
    s = run["summary"]

    out = [f"# Answers: {run['label']} run, {run['date']}", "",
           f"Model: {run['model']}. Score: **{s['passed']}/{s['total']}**. "
           f"Cost at paid prices: ${s['cost_usd']:.4f} (${s['cost_per_question_usd']:.5f} per question). "
           f"Median time {s['median_seconds']} s, slowest {s['slowest_seconds']} s.", "",
           "| Group | Score |", "|---|---|"]
    out += [f"| {GROUP_NAMES.get(g, g)} | {v[0]}/{v[1]} |" for g, v in s["by_group"].items()]

    group = None
    for r in run["records"]:
        if r["group"] != group:
            group = r["group"]
            out += ["", f"## {GROUP_NAMES.get(group, group)}"]
        mark = "PASS" if r["passed"] else "FAIL"
        out += ["", f"### {r['id']} · {mark} · {r['question'].strip()}", "", f"Scoring: {READABLE.get(r['reason'], r['reason'])}."]
        if r.get("seconds") is not None:
            out[-1] += f" Time {r['seconds']} s, cost ${r.get('cost_usd', 0):.5f}."
        if r.get("sql"):
            out += ["", "```sql", r["sql"], "```"]
        if r.get("query_error"):
            out += ["", f"Query error: {r['query_error']}"]
        elif r.get("columns"):
            out += [""] + table(r["columns"], r.get("rows") or [])
            count = r.get("row_count") or 0
            if count > ROWS_SHOWN:
                out.append(f"\n({count} rows{', cut off at the row limit' if r.get('truncated') else ''}; "
                           f"first {ROWS_SHOWN} shown)")
            elif count == 0:
                out.append("\n(no rows)")
        if r.get("explanation"):
            out += ["", "> " + r["explanation"].strip().replace("\n", "\n> ")]

    report = args.results.with_suffix(".md")
    report.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"Wrote {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
