"""Ask questions about the data: python -m app

Prompts for a question, shows the query, the result and a plain explanation, with cost and time,
then asks for the next one. Type quit (or press Enter on an empty line) to stop.
"""

import sys

from app.llm import make_model
from app.pipeline import Answer, Answerer

ROWS_SHOWN = 20


def show_table(columns: list[str], rows: list[list], max_rows: int = ROWS_SHOWN) -> str:
    shown = [["NULL" if v is None else str(v) for v in row] for row in rows[:max_rows]]
    widths = [max([len(c)] + [len(r[i]) for r in shown]) for i, c in enumerate(columns)]
    line = lambda values: "  ".join(v.ljust(w) for v, w in zip(values, widths))
    out = [line(columns), line(["-" * w for w in widths])] + [line(r) for r in shown]
    return "\n".join(out)


def show(ans: Answer) -> None:
    print()
    if ans.declined:
        print(ans.explanation or "(no answer)")
    else:
        print("Query:")
        print("  " + ans.sql.replace("\n", "\n  "))
        print()
        result = ans.result
        if result.error:
            print(f"The query failed: {result.error}")
        elif not result.rows:
            print("The query returned no rows.")
        else:
            print(show_table(result.columns, result.rows))
            more = len(result.rows) - ROWS_SHOWN
            if result.truncated:
                print(f"... only the first {len(result.rows)} rows were fetched (row limit).")
            elif more > 0:
                print(f"... and {more} more rows.")
        print()
        print(ans.explanation)
    tokens_in = sum(u.input_tokens for u in ans.usage)
    tokens_out = sum(u.output_tokens for u in ans.usage)
    print(f"\n[cost ${ans.cost_usd:.4f} · {tokens_in:,} tokens in, {tokens_out:,} out · {ans.seconds:.1f} s]")


def main() -> int:
    try:
        answerer = Answerer(make_model())
    except (FileNotFoundError, RuntimeError) as err:
        print(err)
        return 1
    print("Ask a question about the Olist e-commerce data. Type quit to stop.")
    while True:
        try:
            question = input("\nWhat's your question? ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not question or question.lower() in {"quit", "exit", "q"}:
            break
        try:
            show(answerer.answer(question))
        except Exception as err:  # keep the session going if one question fails
            print(f"Sorry, something went wrong: {err}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
