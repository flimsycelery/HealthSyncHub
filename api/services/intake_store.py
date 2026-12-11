import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _database_path() -> Path:
    configured = Path(
        os.environ.get(
            "INTAKE_DATABASE_PATH",
            os.environ.get("AUTH_DATABASE_PATH", "data/auth.sqlite3"),
        )
    )
    return configured if configured.is_absolute() else PROJECT_ROOT / configured


@contextmanager
def _database() -> Iterator[sqlite3.Connection]:
    path = _database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    for key in ("columns", "mapping", "validation", "results", "steps"):
        raw = result.pop(f"{key}_json", None)
        if raw is None:
            continue
        try:
            result[key] = json.loads(raw)
        except (TypeError, ValueError):
            result[key] = {} if key != "columns" and key != "steps" else []
    return result


def init_intake_store() -> None:
    with _database() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS intake_uploads (
                upload_id TEXT PRIMARY KEY,
                original_filename TEXT NOT NULL,
                status TEXT NOT NULL,
                step TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                workspace_path TEXT NOT NULL,
                columns_json TEXT NOT NULL DEFAULT '[]',
                row_count INTEGER NOT NULL DEFAULT 0,
                mapping_json TEXT NOT NULL DEFAULT '{}',
                validation_json TEXT NOT NULL DEFAULT '{}',
                results_json TEXT NOT NULL DEFAULT '{}',
                steps_json TEXT NOT NULL DEFAULT '[]',
                error_message TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS intake_uploads_created_at_idx
                ON intake_uploads(created_at);
            """
        )


def create_upload(
    upload_id: str,
    original_filename: str,
    created_by: str,
    workspace_path: str,
    columns: list[str],
    row_count: int,
    validation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = _now()
    with _database() as connection:
        connection.execute(
            """
            INSERT INTO intake_uploads (
                upload_id, original_filename, status, step, created_by,
                created_at, updated_at, workspace_path, columns_json,
                row_count, mapping_json, validation_json, results_json,
                steps_json, error_message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                upload_id,
                original_filename,
                "awaiting_mapping",
                "awaiting_mapping",
                created_by,
                now,
                now,
                workspace_path,
                json.dumps(columns),
                row_count,
                "{}",
                json.dumps(validation or {}),
                "{}",
                "[]",
                "",
            ),
        )
    return get_upload(upload_id)


def get_upload(upload_id: str) -> dict[str, Any] | None:
    with _database() as connection:
        row = connection.execute(
            "SELECT * FROM intake_uploads WHERE upload_id = ?", (upload_id,)
        ).fetchone()
    return _row_to_dict(row) if row is not None else None


def list_uploads(limit: int = 50) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit), 200))
    with _database() as connection:
        rows = connection.execute(
            "SELECT * FROM intake_uploads ORDER BY created_at DESC LIMIT ?",
            (safe_limit,),
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


def update_upload(upload_id: str, **fields: Any) -> dict[str, Any] | None:
    json_fields = {"columns", "mapping", "validation", "results", "steps"}
    allowed = {
        "status",
        "step",
        "columns",
        "row_count",
        "mapping",
        "validation",
        "results",
        "steps",
        "error_message",
    }
    assignments: list[str] = []
    values: list[Any] = []
    for key, value in fields.items():
        if key not in allowed:
            continue
        column = f"{key}_json" if key in json_fields else key
        assignments.append(f"{column} = ?")
        values.append(json.dumps(value) if key in json_fields else value)
    if not assignments:
        return get_upload(upload_id)
    assignments.append("updated_at = ?")
    values.append(_now())
    values.append(upload_id)
    with _database() as connection:
        connection.execute(
            f"UPDATE intake_uploads SET {', '.join(assignments)} WHERE upload_id = ?",
            tuple(values),
        )
    return get_upload(upload_id)
