"""Tests for the planner scaffold."""

from __future__ import annotations

from pathlib import Path

import pytest

from drane.persistence import StateStore
from drane.planner import PlannerContext, generate_microtasks
from drane.exceptions import AgentInvocationError


class StubGooseClient:
    def __init__(self, output: str) -> None:
        self._output = output

    def plan_microtasks(self, prompt: str, **_: object) -> str:
        _ = prompt
        return self._output


def create_store(tmp_path: Path) -> StateStore:
    store = StateStore(tmp_path / "state.sqlite")
    store.initialize()
    return store


def test_generate_microtasks_creates_expected_tasks(tmp_path: Path) -> None:
    store = create_store(tmp_path)
    run_id = store.create_run("INITIALIZING")
    planning_task_id = store.create_task(
        run_id,
        title="Establish project plan",
        kind="planning",
        status="in_progress",
    )

    planning_task = store.fetch_task(planning_task_id)
    assert planning_task is not None
    backlog = store.list_tasks(run_id)
    context = PlannerContext(run_id=run_id, planning_task=planning_task, backlog=backlog)

    goose = StubGooseClient(
        "{\n"
        "  \"microtasks\": [\n"
        "    {\n"
        "      \"title\": \"Audit initial plan\",\n"
        "      \"kind\": \"planning\",\n"
        "      \"description\": \"Review PLAN.md and expand with actionable epics.\",\n"
        "      \"priority\": 8\n"
        "    },\n"
        "    {\n"
        "      \"title\": \"Draft orchestrator state machine design\",\n"
        "      \"kind\": \"design\",\n"
        "      \"description\": \"Outline lifecycle states and transitions for run loop.\",\n"
        "      \"priority\": 7\n"
        "    },\n"
        "    {\n"
        "      \"title\": \"Identify first implementation task\",\n"
        "      \"kind\": \"implementation\",\n"
        "      \"description\": \"Select a concrete microtask from the plan to implement next.\",\n"
        "      \"priority\": 6\n"
        "    }\n"
        "  ]\n"
        "}\n"
    )

    output = generate_microtasks(store, context, goose_client=goose)

    assert len(output.created_task_ids) == 3
    assert "Planner created" in output.notes

    tasks = store.list_tasks(run_id)
    titles = {task.title for task in tasks}
    assert {
        "Establish project plan",
        "Audit initial plan",
        "Draft orchestrator state machine design",
        "Identify first implementation task",
    } <= titles


def test_generate_microtasks_deduplicates(tmp_path: Path) -> None:
    store = create_store(tmp_path)
    run_id = store.create_run("INITIALIZING")
    planning_task_id = store.create_task(run_id, "Plan", "planning")
    store.create_task(run_id, "Audit initial plan", "planning", parent_task_id=planning_task_id)

    planning_task = store.fetch_task(planning_task_id)
    assert planning_task is not None
    backlog = store.list_tasks(run_id)
    context = PlannerContext(run_id=run_id, planning_task=planning_task, backlog=backlog)

    goose = StubGooseClient(
        "{\n"
        "  \"microtasks\": [\n"
        "    {\n"
        "      \"title\": \"Audit initial plan\",\n"
        "      \"kind\": \"planning\",\n"
        "      \"description\": \"Review PLAN.md and expand with actionable epics.\",\n"
        "      \"priority\": 8\n"
        "    },\n"
        "    {\n"
        "      \"title\": \"Draft orchestrator state machine design\",\n"
        "      \"kind\": \"design\",\n"
        "      \"description\": \"Outline lifecycle states and transitions for run loop.\",\n"
        "      \"priority\": 7\n"
        "    },\n"
        "    {\n"
        "      \"title\": \"Identify first implementation task\",\n"
        "      \"kind\": \"implementation\",\n"
        "      \"description\": \"Select a concrete microtask from the plan to implement next.\",\n"
        "      \"priority\": 6\n"
        "    }\n"
        "  ]\n"
        "}\n"
    )

    output = generate_microtasks(store, context, goose_client=goose)

    assert len(output.created_task_ids) == 2
    titles = {task.title for task in store.list_tasks(run_id)}
    assert "Audit initial plan" in titles
    assert "Draft orchestrator state machine design" in titles
    assert "Identify first implementation task" in titles


def test_generate_microtasks_errors_on_invalid_output(tmp_path: Path) -> None:
    store = create_store(tmp_path)
    run_id = store.create_run("INITIALIZING")
    planning_task_id = store.create_task(run_id, "Plan", "planning")
    planning_task = store.fetch_task(planning_task_id)
    assert planning_task is not None
    backlog = store.list_tasks(run_id)
    context = PlannerContext(run_id=run_id, planning_task=planning_task, backlog=backlog)

    goose = StubGooseClient("assistant: no json here")

    with pytest.raises(AgentInvocationError):
        generate_microtasks(store, context, goose_client=goose)
