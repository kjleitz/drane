"""Persistence utilities for orchestrator state management."""

from __future__ import annotations

import shutil
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator, Iterable, List, Optional

from .exceptions import PersistenceError

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    config_path TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS run_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    payload TEXT,
    FOREIGN KEY(run_id) REFERENCES runs(id)
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    parent_task_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    priority INTEGER DEFAULT 0,
    metadata TEXT,
    FOREIGN KEY(run_id) REFERENCES runs(id),
    FOREIGN KEY(parent_task_id) REFERENCES tasks(id)
);

CREATE TABLE IF NOT EXISTS task_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    payload TEXT,
    FOREIGN KEY(task_id) REFERENCES tasks(id)
);

CREATE TABLE IF NOT EXISTS task_artifacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    kind TEXT NOT NULL,
    content TEXT NOT NULL,
    FOREIGN KEY(task_id) REFERENCES tasks(id)
);

CREATE TABLE IF NOT EXISTS run_stage_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    stage TEXT NOT NULL,
    count INTEGER NOT NULL,
    success_count INTEGER NOT NULL DEFAULT 0,
    failure_count INTEGER NOT NULL DEFAULT 0,
    duration_seconds REAL NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(run_id, stage),
    FOREIGN KEY(run_id) REFERENCES runs(id)
);
"""


@dataclass
class RunRecord:
    """Lightweight representation of a run stored in SQLite."""

    id: int
    created_at: datetime
    status: str
    config_path: Optional[str]
    notes: Optional[str]


@dataclass
class TaskRecord:
    """Representation of a backlog task."""

    id: int
    run_id: int
    parent_task_id: Optional[int]
    created_at: datetime
    updated_at: datetime
    status: str
    kind: str
    title: str
    description: Optional[str]
    priority: int
    metadata: Optional[str]


@dataclass
class TaskLogRecord:
    """Row describing an event linked to a task."""

    id: int
    task_id: int
    created_at: datetime
    level: str
    message: str
    payload: Optional[str]


@dataclass
class TaskArtifactRecord:
    """Representation of stored task artifacts (plans, diffs, etc.)."""

    id: int
    task_id: int
    created_at: datetime
    kind: str
    content: str


@dataclass
class StageMetricRecord:
    """Metrics captured for a particular stage of a run."""

    run_id: int
    stage: str
    count: int
    success_count: int
    failure_count: int
    duration_seconds: float
    updated_at: datetime


class StateStore:
    """Thin wrapper around SQLite state storage."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def initialize(self) -> None:
        """Ensure the database exists with the expected schema."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connection(self) -> Generator[sqlite3.Connection, None, None]:
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            yield conn
            conn.commit()
        except sqlite3.Error as exc:  # pragma: no cover - defensive
            raise PersistenceError(f"SQLite operation failed: {exc}") from exc
        finally:
            conn.close()

    def _require_db(self) -> None:
        if not self.db_path.exists():
            raise PersistenceError("State store not initialised. Call initialize() first.")

    @staticmethod
    def _row_to_task(row: sqlite3.Row) -> TaskRecord:
        return TaskRecord(
            id=row["id"],
            run_id=row["run_id"],
            parent_task_id=row["parent_task_id"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            status=row["status"],
            kind=row["kind"],
            title=row["title"],
            description=row["description"],
            priority=row["priority"],
            metadata=row["metadata"],
        )

    @staticmethod
    def _row_to_task_log(row: sqlite3.Row) -> TaskLogRecord:
        return TaskLogRecord(
            id=row["id"],
            task_id=row["task_id"],
            created_at=datetime.fromisoformat(row["created_at"]),
            level=row["level"],
            message=row["message"],
            payload=row["payload"],
        )

    @staticmethod
    def _row_to_task_artifact(row: sqlite3.Row) -> TaskArtifactRecord:
        return TaskArtifactRecord(
            id=row["id"],
            task_id=row["task_id"],
            created_at=datetime.fromisoformat(row["created_at"]),
            kind=row["kind"],
            content=row["content"],
        )

    def create_run(self, status: str, config_path: Optional[Path] = None, notes: str | None = None) -> int:
        """Insert a new run record and return its identifier."""
        self._require_db()
        now = datetime.now(timezone.utc).isoformat()
        with self._connection() as conn:
            cursor = conn.execute(
                "INSERT INTO runs (created_at, status, config_path, notes) VALUES (?, ?, ?, ?)",
                (now, status, str(config_path) if config_path else None, notes),
            )
            return int(cursor.lastrowid)

    def update_run_status(self, run_id: int, status: str) -> None:
        """Update the stored status for a run."""
        self._require_db()
        with self._connection() as conn:
            conn.execute("UPDATE runs SET status = ? WHERE id = ?", (status, run_id))

    def append_event(
        self,
        run_id: int,
        level: str,
        message: str,
        payload: Optional[str] = None,
    ) -> None:
        """Persist an event associated with a run."""
        self._require_db()
        now = datetime.now(timezone.utc).isoformat()
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO run_events (run_id, created_at, level, message, payload)
                VALUES (?, ?, ?, ?, ?)
                """,
                (run_id, now, level.upper(), message, payload),
            )

    def fetch_run(self, run_id: int) -> Optional[RunRecord]:
        """Retrieve a run by id."""
        self._require_db()
        with self._connection() as conn:
            cursor = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,))
            row = cursor.fetchone()
        if row is None:
            return None
        return RunRecord(
            id=row["id"],
            created_at=datetime.fromisoformat(row["created_at"]),
            status=row["status"],
            config_path=row["config_path"],
            notes=row["notes"],
        )

    def iter_events(self, run_id: int) -> Iterable[sqlite3.Row]:
        """Yield events associated with a run in chronological order."""
        self._require_db()
        with self._connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM run_events WHERE run_id = ? ORDER BY created_at ASC", (run_id,)
            )
            return cursor.fetchall()

    def create_task(
        self,
        run_id: int,
        title: str,
        kind: str,
        status: str = "pending",
        description: Optional[str] = None,
        priority: int = 0,
        parent_task_id: Optional[int] = None,
        metadata: Optional[str] = None,
    ) -> int:
        """Insert a new task into the backlog and return its id."""

        self._require_db()
        now = datetime.now(timezone.utc).isoformat()
        with self._connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO tasks (
                    run_id, parent_task_id, created_at, updated_at, status,
                    kind, title, description, priority, metadata
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    parent_task_id,
                    now,
                    now,
                    status,
                    kind,
                    title,
                    description,
                    priority,
                    metadata,
                ),
            )
            return int(cursor.lastrowid)
    
    def update_task_parent(self, task_id: int, parent_task_id: Optional[int]) -> None:
        """Update the parent task relationship."""

        self._require_db()
        with self._connection() as conn:
            conn.execute(
                "UPDATE tasks SET parent_task_id = ?, updated_at = ? WHERE id = ?",
                (parent_task_id, datetime.now(timezone.utc).isoformat(), task_id),
            )

    def update_task_status(self, task_id: int, status: str) -> None:
        """Update the status of a task."""

        self._require_db()
        updated = datetime.now(timezone.utc).isoformat()
        with self._connection() as conn:
            conn.execute(
                "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
                (status, updated, task_id),
            )

    def update_task_details(
        self,
        task_id: int,
        *,
        title: Optional[str] = None,
        description: Optional[str] = None,
        priority: Optional[int] = None,
        metadata: Optional[str] = None,
    ) -> None:
        """Update mutable fields on a task."""

        self._require_db()
        fields = []
        values = []
        if title is not None:
            fields.append("title = ?")
            values.append(title)
        if description is not None:
            fields.append("description = ?")
            values.append(description)
        if priority is not None:
            fields.append("priority = ?")
            values.append(priority)
        if metadata is not None:
            fields.append("metadata = ?")
            values.append(metadata)

        if not fields:
            return

        fields.append("updated_at = ?")
        values.append(datetime.now(timezone.utc).isoformat())
        values.append(task_id)

        query = f"UPDATE tasks SET {', '.join(fields)} WHERE id = ?"

        with self._connection() as conn:
            conn.execute(query, tuple(values))

    def fetch_task(self, task_id: int) -> Optional[TaskRecord]:
        """Fetch a single task by id."""

        self._require_db()
        with self._connection() as conn:
            cursor = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
            row = cursor.fetchone()
        if row is None:
            return None
        return self._row_to_task(row)

    def list_tasks(self, run_id: int, status: Optional[str] = None) -> List[TaskRecord]:
        """List tasks for a given run, optionally filtered by status."""

        self._require_db()
        query = "SELECT * FROM tasks WHERE run_id = ?"
        params: list[object] = [run_id]
        if status is not None:
            query += " AND status = ?"
            params.append(status)
        query += " ORDER BY priority DESC, created_at ASC"

        with self._connection() as conn:
            cursor = conn.execute(query, tuple(params))
            rows = cursor.fetchall()

        return [self._row_to_task(row) for row in rows]

    def append_task_log(
        self,
        task_id: int,
        level: str,
        message: str,
        payload: Optional[str] = None,
    ) -> int:
        """Persist a task log entry and return its identifier."""

        self._require_db()
        now = datetime.now(timezone.utc).isoformat()
        with self._connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO task_logs (task_id, created_at, level, message, payload)
                VALUES (?, ?, ?, ?, ?)
                """,
                (task_id, now, level.upper(), message, payload),
            )
            return int(cursor.lastrowid)

    def task_logs(self, task_id: int) -> List[TaskLogRecord]:
        """Return all log entries for a task."""

        self._require_db()
        with self._connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM task_logs WHERE task_id = ? ORDER BY created_at ASC",
                (task_id,),
            )
            rows = cursor.fetchall()
        return [self._row_to_task_log(row) for row in rows]

    def add_task_artifact(self, task_id: int, kind: str, content: str) -> int:
        """Persist a task artifact (e.g., planner plan, diff) and return its id."""

        self._require_db()
        now = datetime.now(timezone.utc).isoformat()
        with self._connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO task_artifacts (task_id, created_at, kind, content)
                VALUES (?, ?, ?, ?)
                """,
                (task_id, now, kind, content),
            )
            return int(cursor.lastrowid)

    def list_task_artifacts(self, task_id: int) -> List[TaskArtifactRecord]:
        """Return stored artifacts for a task."""

        self._require_db()
        with self._connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM task_artifacts WHERE task_id = ? ORDER BY created_at ASC",
                (task_id,),
            )
            rows = cursor.fetchall()
        return [self._row_to_task_artifact(row) for row in rows]

    def record_stage_metric(
        self,
        run_id: int,
        stage: str,
        count: int,
        success_count: int,
        failure_count: int,
        duration_seconds: float,
    ) -> None:
        """Upsert metrics for a given run stage."""

        self._require_db()
        now = datetime.now(timezone.utc).isoformat()
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO run_stage_metrics (run_id, stage, count, success_count, failure_count, duration_seconds, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, stage)
                DO UPDATE SET count = excluded.count,
                               success_count = excluded.success_count,
                               failure_count = excluded.failure_count,
                               duration_seconds = excluded.duration_seconds,
                               updated_at = excluded.updated_at
                """,
                (run_id, stage, count, success_count, failure_count, duration_seconds, now),
            )

    def list_stage_metrics(self, run_id: int) -> List[StageMetricRecord]:
        """Fetch metrics for all stages of the run."""

        self._require_db()
        with self._connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM run_stage_metrics WHERE run_id = ?",
                (run_id,),
            )
            rows = cursor.fetchall()
        return [
            StageMetricRecord(
                run_id=row["run_id"],
                stage=row["stage"],
                count=row["count"],
                duration_seconds=row["duration_seconds"],
                updated_at=datetime.fromisoformat(row["updated_at"]),
                success_count=row["success_count"],
                failure_count=row["failure_count"],
            )
            for row in rows
        ]

    def create_snapshot(self, destination_dir: Optional[Path] = None) -> Path:
        """Create a timestamped snapshot of the state database."""
        self._require_db()
        if destination_dir is None:
            destination_dir = self.db_path.parent
        destination_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        snapshot_path = destination_dir / f"{self.db_path.stem}-{timestamp}{self.db_path.suffix}"
        shutil.copy2(self.db_path, snapshot_path)
        return snapshot_path

    def find_run_with_open_tasks(self) -> Optional[int]:
        """Return the earliest run id that still has open tasks."""

        self._require_db()
        with self._connection() as conn:
            cursor = conn.execute(
                """
                SELECT run_id FROM tasks
                WHERE status IN ('pending', 'pending_review', 'in_progress', 'testing_failed')
                ORDER BY run_id ASC
                LIMIT 1
                """
            )
            row = cursor.fetchone()
        return row[0] if row else None

    def has_open_tasks(self, run_id: int) -> bool:
        """Return True if the run has any unfinished tasks."""

        self._require_db()
        with self._connection() as conn:
            cursor = conn.execute(
                """
                SELECT 1 FROM tasks
                WHERE run_id = ? AND status IN ('pending', 'pending_review', 'in_progress', 'testing_failed')
                LIMIT 1
                """,
                (run_id,),
            )
            return cursor.fetchone() is not None
