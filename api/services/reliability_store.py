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
            "RELIABILITY_DATABASE_PATH",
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


def init_reliability_store() -> None:
    with _database() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS reliability_model_versions (
                version_id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                created_by TEXT NOT NULL,
                method TEXT NOT NULL,
                evidence_count INTEGER NOT NULL,
                supported_rows INTEGER NOT NULL,
                note TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS reliability_weights (
                version_id INTEGER NOT NULL
                    REFERENCES reliability_model_versions(version_id) ON DELETE CASCADE,
                cadre TEXT NOT NULL,
                domain TEXT NOT NULL,
                prior_weight REAL NOT NULL,
                learned_weight REAL NOT NULL,
                successes INTEGER NOT NULL,
                failures INTEGER NOT NULL,
                evidence_count INTEGER NOT NULL,
                supported INTEGER NOT NULL,
                confidence TEXT NOT NULL,
                PRIMARY KEY (version_id, cadre, domain)
            );
            """
        )


def _version_rows(connection: sqlite3.Connection, version_id: int) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT cadre, domain, prior_weight, learned_weight, successes, failures,
               evidence_count, supported, confidence
        FROM reliability_weights
        WHERE version_id = ?
        ORDER BY domain, cadre
        """,
        (version_id,),
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["supported"] = bool(item["supported"])
        result.append(item)
    return result


def _version_dict(connection: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    result["rows"] = _version_rows(connection, result["version_id"])
    return result


def create_version(
    created_by: str,
    method: str,
    rows: list[dict[str, Any]],
    evidence_count: int,
    supported_rows: int,
    note: str = "",
) -> dict[str, Any]:
    created_at = datetime.now(timezone.utc).isoformat()
    with _database() as connection:
        cursor = connection.execute(
            """
            INSERT INTO reliability_model_versions (
                created_at, created_by, method, evidence_count, supported_rows, note
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (created_at, created_by, method, evidence_count, supported_rows, note),
        )
        version_id = int(cursor.lastrowid)
        for item in rows:
            connection.execute(
                """
                INSERT INTO reliability_weights (
                    version_id, cadre, domain, prior_weight, learned_weight,
                    successes, failures, evidence_count, supported, confidence
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    version_id,
                    item["cadre"],
                    item["domain"],
                    item["prior_weight"],
                    item["learned_weight"],
                    item["successes"],
                    item["failures"],
                    item["evidence_count"],
                    1 if item["supported"] else 0,
                    item["confidence"],
                ),
            )
        stored = connection.execute(
            "SELECT * FROM reliability_model_versions WHERE version_id = ?",
            (version_id,),
        ).fetchone()
        return _version_dict(connection, stored)


def get_latest_version() -> dict[str, Any] | None:
    with _database() as connection:
        row = connection.execute(
            "SELECT * FROM reliability_model_versions ORDER BY version_id DESC LIMIT 1"
        ).fetchone()
        return _version_dict(connection, row) if row is not None else None


def list_versions(limit: int = 20) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit), 100))
    with _database() as connection:
        rows = connection.execute(
            "SELECT * FROM reliability_model_versions ORDER BY version_id DESC LIMIT ?",
            (safe_limit,),
        ).fetchall()
        return [_version_dict(connection, row) for row in rows]
