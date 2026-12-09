import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _database_path() -> Path:
    configured = Path(
        os.environ.get(
            "FOLLOW_UP_DATABASE_PATH",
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


def init_follow_up_store() -> None:
    with _database() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS follow_up_tasks (
                task_id TEXT PRIMARY KEY,
                patient_id TEXT NOT NULL,
                domain TEXT NOT NULL,
                patient_name TEXT NOT NULL DEFAULT '',
                district TEXT NOT NULL DEFAULT '',
                village TEXT NOT NULL DEFAULT '',
                assigned_to TEXT NOT NULL,
                due_date TEXT NOT NULL,
                priority TEXT NOT NULL,
                reason TEXT NOT NULL,
                status TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT,
                version INTEGER NOT NULL DEFAULT 1
            );
            CREATE INDEX IF NOT EXISTS follow_up_tasks_assigned_idx
                ON follow_up_tasks(assigned_to, status);
            CREATE INDEX IF NOT EXISTS follow_up_tasks_due_idx
                ON follow_up_tasks(due_date, status);
            CREATE INDEX IF NOT EXISTS follow_up_tasks_patient_idx
                ON follow_up_tasks(patient_id);
            CREATE TABLE IF NOT EXISTS follow_up_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL,
                actor_email TEXT NOT NULL,
                event_type TEXT NOT NULL,
                from_status TEXT,
                to_status TEXT,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS follow_up_events_task_idx
                ON follow_up_events(task_id, event_id);
            """
        )


def create_task(task: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
    with _database() as connection:
        connection.execute(
            """
            INSERT INTO follow_up_tasks (
                task_id, patient_id, domain, patient_name, district, village,
                assigned_to, due_date, priority, reason, status, notes,
                created_by, created_at, updated_at, completed_at, version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task["task_id"],
                task["patient_id"],
                task["domain"],
                task.get("patient_name", ""),
                task.get("district", ""),
                task.get("village", ""),
                task["assigned_to"],
                task["due_date"],
                task["priority"],
                task["reason"],
                task["status"],
                task.get("notes", ""),
                task["created_by"],
                task["created_at"],
                task["updated_at"],
                task.get("completed_at"),
                task.get("version", 1),
            ),
        )
        _insert_event(connection, event)
        row = connection.execute(
            "SELECT * FROM follow_up_tasks WHERE task_id = ?", (task["task_id"],)
        ).fetchone()
        return dict(row)


def _insert_event(connection: sqlite3.Connection, event: dict[str, Any]) -> None:
    connection.execute(
        """
        INSERT INTO follow_up_events (
            task_id, actor_email, event_type, from_status, to_status, notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event["task_id"],
            event["actor_email"],
            event["event_type"],
            event.get("from_status"),
            event.get("to_status"),
            event.get("notes", ""),
            event["created_at"],
        ),
    )


def get_task(task_id: str) -> dict[str, Any] | None:
    with _database() as connection:
        row = connection.execute(
            "SELECT * FROM follow_up_tasks WHERE task_id = ?", (task_id,)
        ).fetchone()
    return dict(row) if row is not None else None


def get_events(task_id: str) -> list[dict[str, Any]]:
    with _database() as connection:
        rows = connection.execute(
            "SELECT * FROM follow_up_events WHERE task_id = ? ORDER BY event_id ASC",
            (task_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def update_task(
    task_id: str,
    expected_version: int,
    updates: dict[str, Any],
    event: dict[str, Any],
) -> dict[str, Any] | None:
    allowed = {
        "status",
        "assigned_to",
        "due_date",
        "priority",
        "reason",
        "notes",
        "completed_at",
    }
    assignments = []
    values = []
    for key, value in updates.items():
        if key not in allowed:
            continue
        assignments.append(f"{key} = ?")
        values.append(value)
    if not assignments:
        return get_task(task_id)
    assignments.extend(["updated_at = ?", "version = version + 1"])
    values.extend([_now(), task_id, expected_version])
    with _database() as connection:
        cursor = connection.execute(
            f"UPDATE follow_up_tasks SET {', '.join(assignments)} "
            "WHERE task_id = ? AND version = ?",
            tuple(values),
        )
        if cursor.rowcount == 0:
            return None
        _insert_event(connection, event)
        row = connection.execute(
            "SELECT * FROM follow_up_tasks WHERE task_id = ?", (task_id,)
        ).fetchone()
        return dict(row)


def append_note(
    task_id: str,
    expected_version: int,
    event: dict[str, Any],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    with _database() as connection:
        cursor = connection.execute(
            "UPDATE follow_up_tasks SET updated_at = ?, version = version + 1 "
            "WHERE task_id = ? AND version = ?",
            (_now(), task_id, expected_version),
        )
        if cursor.rowcount == 0:
            return None, None
        _insert_event(connection, event)
        row = connection.execute(
            "SELECT * FROM follow_up_tasks WHERE task_id = ?", (task_id,)
        ).fetchone()
        event_row = connection.execute(
            "SELECT * FROM follow_up_events WHERE task_id = ? ORDER BY event_id DESC LIMIT 1",
            (task_id,),
        ).fetchone()
        return dict(row), dict(event_row)


def list_tasks(
    *,
    status: str | None = None,
    assigned_to: str | None = None,
    patient_id: str | None = None,
    priority: str | None = None,
    district: str | None = None,
    overdue: bool | None = None,
    scoped_email: str | None = None,
    page: int = 1,
    limit: int = 50,
) -> tuple[list[dict[str, Any]], int]:
    clauses: list[str] = []
    params: list[Any] = []
    if scoped_email:
        clauses.append("assigned_to = ?")
        params.append(scoped_email)
    elif assigned_to:
        clauses.append("assigned_to = ?")
        params.append(assigned_to)
    if status:
        clauses.append("status = ?")
        params.append(status)
    if patient_id:
        clauses.append("patient_id = ?")
        params.append(patient_id)
    if priority:
        clauses.append("priority = ?")
        params.append(priority)
    if district:
        clauses.append("district = ?")
        params.append(district)

    today = date.today().isoformat()
    if overdue is True:
        clauses.append("due_date < ? AND status IN ('open', 'in_progress')")
        params.append(today)
    elif overdue is False:
        clauses.append("(due_date >= ? OR status NOT IN ('open', 'in_progress'))")
        params.append(today)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    offset = (max(1, page) - 1) * limit
    with _database() as connection:
        total = connection.execute(
            f"SELECT COUNT(*) FROM follow_up_tasks {where}", tuple(params)
        ).fetchone()[0]
        rows = connection.execute(
            f"SELECT * FROM follow_up_tasks {where} "
            "ORDER BY due_date ASC, created_at DESC LIMIT ? OFFSET ?",
            tuple(params) + (limit, offset),
        ).fetchall()
    return [dict(row) for row in rows], int(total)


def summary_counts(scoped_email: str | None = None) -> dict[str, int]:
    today = date.today()
    week_end = (today + timedelta(days=7)).isoformat()
    clauses = []
    params: list[Any] = []
    if scoped_email:
        clauses.append("assigned_to = ?")
        params.append(scoped_email)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with _database() as connection:
        status_rows = connection.execute(
            f"SELECT status, COUNT(*) AS count FROM follow_up_tasks {where} GROUP BY status",
            tuple(params),
        ).fetchall()
        counts = {str(row["status"]): int(row["count"]) for row in status_rows}
        overdue = connection.execute(
            f"SELECT COUNT(*) FROM follow_up_tasks {where} "
            f"{'AND' if where else 'WHERE'} due_date < ? "
            "AND status IN ('open', 'in_progress')",
            tuple(params) + (today.isoformat(),),
        ).fetchone()[0]
        due_this_week = connection.execute(
            f"SELECT COUNT(*) FROM follow_up_tasks {where} "
            f"{'AND' if where else 'WHERE'} due_date >= ? AND due_date <= ? "
            "AND status IN ('open', 'in_progress')",
            tuple(params) + (today.isoformat(), week_end),
        ).fetchone()[0]
    counts["overdue"] = int(overdue)
    counts["due_this_week"] = int(due_this_week)
    return counts
