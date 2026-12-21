"""Turn the descriptions file (and the database's own column list) into text the model reads.

Nothing here is specific to Olist: any SQLite database plus a descriptions file in the same shape works.
"""

import sqlite3
from pathlib import Path

import yaml


def load_descriptions(path: Path) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def schema_text(conn: sqlite3.Connection, descriptions: dict) -> str:
    """Describe the dataset, its notes, and every table and column with its type and description."""
    lines = []
    dataset = descriptions.get("dataset", {})
    if dataset:
        lines.append(f"Dataset: {dataset.get('name', '')}")
        for key in ("description", "currency", "dates"):
            if dataset.get(key):
                lines.append(f"{key.capitalize()}: {dataset[key]}")
        lines.append("")

    notes = descriptions.get("notes", [])
    if notes:
        lines.append("Important notes about this data:")
        lines += [f"- {note}" for note in notes]
        lines.append("")

    tables = descriptions.get("tables", {})
    for table, info in tables.items():
        lines.append(f"Table {table}: {info.get('description', '')}")
        described = info.get("columns", {})
        # Column names and types come from the database itself, so the model never sees a column
        # that does not exist.
        for _, name, col_type, *_ in conn.execute(f'PRAGMA table_info("{table}")'):
            lines.append(f"  - {name} ({col_type or 'any'}): {described.get(name, '')}")
        lines.append("")
    return "\n".join(lines).strip()
