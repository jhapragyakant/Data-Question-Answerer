"""Read-only access to the database.

The connection is opened in SQLite's read-only mode, so nothing the app runs can change the data.
Two limits are enforced here by the app itself, not just asked for in a prompt:
  - at most MAX_ROWS rows are fetched from any result,
  - any query running longer than TIMEOUT_SECONDS is stopped.
"""

import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

MAX_ROWS = 500
TIMEOUT_SECONDS = 10.0


@dataclass
class QueryResult:
    columns: list[str] = field(default_factory=list)
    rows: list[list] = field(default_factory=list)
    truncated: bool = False  # True when the result had more than MAX_ROWS rows
    error: str | None = None
    seconds: float = 0.0


def open_readonly(db_path: Path) -> sqlite3.Connection:
    """Open the database file read-only. Fails if the file does not exist (it is never created)."""
    db_path = Path(db_path).resolve()
    if not db_path.exists():
        raise FileNotFoundError(f"No database at {db_path}. Run python db/build_db.py first.")
    return sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True, check_same_thread=False)


def run_query(conn: sqlite3.Connection, sql: str,
              max_rows: int = MAX_ROWS, timeout_seconds: float = TIMEOUT_SECONDS) -> QueryResult:
    """Run one query and return its columns and up to max_rows rows. Errors are returned, not raised."""
    started = time.monotonic()
    deadline = started + timeout_seconds
    # SQLite calls this every 10,000 steps of work; returning True stops the query.
    conn.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)
    result = QueryResult()
    try:
        cursor = conn.execute(sql)
        result.columns = [d[0] for d in cursor.description or []]
        rows = cursor.fetchmany(max_rows + 1)  # one extra row tells us whether there were more
        result.truncated = len(rows) > max_rows
        result.rows = [list(r) for r in rows[:max_rows]]
    except sqlite3.OperationalError as err:
        timed_out = time.monotonic() > deadline
        result.error = f"Query stopped after {timeout_seconds:g} seconds" if timed_out else str(err)
    except sqlite3.Error as err:
        result.error = str(err)
    finally:
        conn.set_progress_handler(None, 0)
        result.seconds = time.monotonic() - started
    return result
