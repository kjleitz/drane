"""Tests for implementation scaffolding."""

from __future__ import annotations

from pathlib import Path

import pytest

from drane.exceptions import AgentInvocationError
from drane.implementation import (
    ImplementationContext,
    ImplementationPlan,
    request_implementation_plan,
    select_next_implementation_task,
)
from drane.persistence import StateStore


class StubGooseClient:
    def __init__(self, output: str) -> None:
        self._output = output

    def implement_task(self, prompt: str, **_: object) -> str:
        _ = prompt
        return self._output


@pytest.fixture
def store(tmp_path: Path) -> StateStore:
    state = StateStore(tmp_path / "state.sqlite")
    state.initialize()
    return state


def seed_tasks(state: StateStore, run_id: int) -> tuple[int, int]:
    planning_id = state.create_task(
        run_id,
        title="Planning",
        kind="planning",
        status="completed",
    )
    implementation_id = state.create_task(
        run_id,
        title="Implement CLI command",
        kind="implementation",
        status="pending",
        priority=8,
    )
    state.create_task(
        run_id,
        title="Other implementation",
        kind="implementation",
        status="pending",
        priority=5,
    )
    state.create_task(
        run_id,
        title="Completed implementation",
        kind="implementation",
        status="completed",
        priority=10,
    )
    return planning_id, implementation_id


def test_select_next_implementation_task_returns_highest_priority(store: StateStore) -> None:
    run_id = store.create_run("INITIALIZING")
    _, implementation_id = seed_tasks(store, run_id)

    task = select_next_implementation_task(store, run_id)
    assert task is not None
    assert task.id == implementation_id


def test_request_implementation_plan_parses_response(store: StateStore) -> None:
    run_id = store.create_run("INITIALIZING")
    planning_id, implementation_id = seed_tasks(store, run_id)

    task = store.fetch_task(implementation_id)
    assert task is not None
    related = store.list_tasks(run_id)

    context = ImplementationContext(run_id=run_id, task=task, related_tasks=related)
    client = StubGooseClient(
        "{\n"
        "  \"plan\": {\n"
        "    \"summary\": \"Add new CLI command for status reporting.\",\n"
        "    \"steps\": [\n"
        "      \"Create src/drane/status.py with data models.\",\n"
        "      \"Wire command into drane/cli.py.\",\n"
        "      \"Add tests under tests/test_status.py.\"\n"
        "    ],\n"
        "    \"notes\": \"Ensure tests cover edge cases.\"\n"
        "  }\n"
        "}\n"
    )

    plan = request_implementation_plan(store, context, goose_client=client)

    assert isinstance(plan, ImplementationPlan)
    assert plan.summary.startswith("Add new CLI command")
    assert len(plan.steps) == 3
    assert plan.steps[0] == "Create src/drane/status.py with data models."
    assert plan.notes == "Ensure tests cover edge cases."


def test_request_implementation_plan_errors_on_invalid_payload(store: StateStore) -> None:
    run_id = store.create_run("INITIALIZING")
    _, implementation_id = seed_tasks(store, run_id)
    task = store.fetch_task(implementation_id)
    assert task is not None
    related = store.list_tasks(run_id)

    context = ImplementationContext(run_id=run_id, task=task, related_tasks=related)
    client = StubGooseClient("assistant: no plan")

    with pytest.raises(AgentInvocationError):
        request_implementation_plan(store, context, goose_client=client)
