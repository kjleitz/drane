"""Tests for the testing loop."""

from __future__ import annotations

from pathlib import Path

import pytest

from drane.persistence import StateStore
from drane.testing import TestResult, run_tests, select_task_for_testing


class StubGooseClient:
    def __init__(self, output: str) -> None:
        self._output = output

    def run_tests(self, prompt: str, **_: object) -> str:
        _ = prompt
        return self._output


@pytest.fixture
def store(tmp_path: Path) -> StateStore:
    state = StateStore(tmp_path / "state.sqlite")
    state.initialize()
    return state


def seed_task(store: StateStore, run_id: int, status: str = "pending_review") -> int:
    return store.create_task(
        run_id,
        title="Implement feature",
        kind="implementation",
        status=status,
        priority=5,
    )


def test_select_task_for_testing_returns_pending_review(store: StateStore) -> None:
    run_id = store.create_run("INIT")
    seed_task(store, run_id, status="pending_review")
    seed_task(store, run_id, status="blocked")

    task = select_task_for_testing(store, run_id)
    assert task is not None
    assert task.status == "pending_review"


def test_run_tests_success(store: StateStore) -> None:
    run_id = store.create_run("INIT")
    task_id = seed_task(store, run_id)
    task = store.fetch_task(task_id)
    assert task is not None

    client = StubGooseClient(
        "{\n"
        "  \"result\": {\n"
        "    \"success\": true,\n"
        "    \"notes\": \"All good\",\n"
        "    \"failures\": []\n"
        "  }\n"
        "}\n"
    )

    result = run_tests(store, run_id, task, client)
    assert isinstance(result, TestResult)
    assert result.success is True
    assert result.failures == []


def test_run_tests_failure(store: StateStore) -> None:
    run_id = store.create_run("INIT")
    task_id = seed_task(store, run_id)
    task = store.fetch_task(task_id)
    assert task is not None

    client = StubGooseClient(
        "{\n"
        "  \"result\": {\n"
        "    \"success\": false,\n"
        "    \"notes\": \"Tests failed\",\n"
        "    \"failures\": [\"pytest::test_example\"]\n"
        "  }\n"
        "}\n"
    )

    result = run_tests(store, run_id, task, client)
    assert result.success is False
    assert result.failures == ["pytest::test_example"]
