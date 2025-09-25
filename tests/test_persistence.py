"""Tests for the persistence layer."""

from __future__ import annotations

from pathlib import Path

import pytest

from drane.exceptions import PersistenceError
from drane.persistence import StateStore


def test_state_store_lifecycle(tmp_path: Path) -> None:
    db_path = tmp_path / "state.sqlite"
    store = StateStore(db_path)

    with pytest.raises(PersistenceError):
        store.create_run("initialized")

    store.initialize()
    run_id = store.create_run("initialized")
    assert run_id > 0

    record = store.fetch_run(run_id)
    assert record is not None
    assert record.status == "initialized"

    store.update_run_status(run_id, "completed")
    updated = store.fetch_run(run_id)
    assert updated is not None
    assert updated.status == "completed"

    store.append_event(run_id, "info", "Test event", payload="{}")
    events = store.iter_events(run_id)
    assert len(events) == 1
    assert events[0]["message"] == "Test event"

    snapshot_dir = tmp_path / "snapshots"
    snapshot_path = store.create_snapshot(snapshot_dir)
    assert snapshot_path.exists()


def test_task_crud_and_logs(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.sqlite")
    store.initialize()

    run_id = store.create_run("initialized")

    task_id = store.create_task(
        run_id,
        title="Draft plan",
        kind="planning",
        priority=5,
        metadata="{}",
    )

    task = store.fetch_task(task_id)
    assert task is not None
    assert task.title == "Draft plan"
    assert task.priority == 5
    assert task.status == "pending"
    assert task.metadata == "{}"

    store.update_task_status(task_id, "in_progress")
    store.update_task_details(task_id, description="Break down epics", priority=7)

    updated_task = store.fetch_task(task_id)
    assert updated_task is not None
    assert updated_task.status == "in_progress"
    assert updated_task.description == "Break down epics"
    assert updated_task.priority == 7

    log_id = store.append_task_log(task_id, "info", "Task picked up", payload="{}")
    assert log_id > 0
    logs = store.task_logs(task_id)
    assert len(logs) == 1
    assert logs[0].message == "Task picked up"

    tasks = store.list_tasks(run_id)
    assert len(tasks) == 1
    assert tasks[0].id == task_id
    assert store.list_tasks(run_id, status="done") == []

    artifact_id = store.add_task_artifact(task_id, "plan", "{}")
    assert artifact_id > 0
    artifacts = store.list_task_artifacts(task_id)
    assert len(artifacts) == 1
    assert artifacts[0].kind == "plan"
