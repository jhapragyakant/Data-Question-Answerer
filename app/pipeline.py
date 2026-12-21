"""Question in; query, result and explanation out.

    1. The model reads the database description and the question and writes one SQL query.
    2. The query runs on the database, opened read-only, with the row cap and time limit in db.py.
    3. The model explains the result in plain words.

Baseline (plan step 4): no query checking, no retries and no "can't answer" handling yet; those are step 5.
The app reads only the database and the descriptions file, never anything in evals/.
"""

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from app import db, prompts
from app.llm import Model, Usage
from app.schema import load_descriptions, schema_text

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB = PROJECT_DIR / "data" / "olist.db"
DEFAULT_DESCRIPTIONS = PROJECT_DIR / "db" / "descriptions.yaml"

ROWS_SHOWN_TO_EXPLAINER = 50
SQL_BLOCK = re.compile(r"```sql\s*(.*?)```", re.DOTALL | re.IGNORECASE)


@dataclass
class Answer:
    question: str
    sql: str | None = None
    model_text: str = ""  # what the model wrote when asked for the query
    result: db.QueryResult | None = None
    explanation: str = ""
    usage: list[Usage] = field(default_factory=list)  # one entry per model call
    seconds: float = 0.0

    @property
    def declined(self) -> bool:
        """True when the model wrote no query at all."""
        return self.sql is None

    @property
    def cost_usd(self) -> float:
        return sum(u.cost_usd for u in self.usage)


def format_result(result: db.QueryResult, max_rows: int = ROWS_SHOWN_TO_EXPLAINER) -> str:
    if result.error:
        return f"The query failed: {result.error}"
    lines = [" | ".join(result.columns)]
    lines += [" | ".join("NULL" if v is None else str(v) for v in row) for row in result.rows[:max_rows]]
    shown = min(len(result.rows), max_rows)
    if result.truncated or len(result.rows) > shown:
        lines.append(f"(showing the first {shown} rows; the result has more)")
    elif not result.rows:
        lines.append("(no rows)")
    return "\n".join(lines)


class Answerer:
    def __init__(self, model: Model, db_path: Path = DEFAULT_DB,
                 descriptions_path: Path = DEFAULT_DESCRIPTIONS):
        self.model = model
        self.conn = db.open_readonly(db_path)
        self.schema = schema_text(self.conn, load_descriptions(descriptions_path))

    def answer(self, question: str) -> Answer:
        started = time.monotonic()
        ans = Answer(question=question)

        # 1. Write the query.
        reply = self.model.complete(
            system=prompts.SQL_SYSTEM.format(schema=self.schema),
            user=prompts.SQL_USER.format(question=question),
        )
        ans.usage.append(reply.usage)
        ans.model_text = reply.text
        match = SQL_BLOCK.search(reply.text)
        if match and match.group(1).strip():
            ans.sql = match.group(1).strip()

        # 2. Run it, and 3. explain the result.
        if ans.sql:
            ans.result = db.run_query(self.conn, ans.sql)
            reply = self.model.complete(
                system=prompts.EXPLAIN_SYSTEM,
                user=prompts.EXPLAIN_USER.format(question=question, sql=ans.sql,
                                                 result=format_result(ans.result)),
            )
            ans.usage.append(reply.usage)
            ans.explanation = reply.text.strip()
        else:
            ans.explanation = reply.text.strip()

        ans.seconds = time.monotonic() - started
        return ans
