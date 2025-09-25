"""Testing loop integration for Drane."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .exceptions import AgentInvocationError
from .goose import GooseClient, extract_last_json_block
from .persistence import StateStore, TaskRecord
from .prompts import render_testing_prompt


@dataclass
class TestResult:
    """Structured representation of a testing phase result."""

    __test__ = False

    success: bool
    notes: str
    failures: list[str]


def select_task_for_testing(store: StateStore, run_id: int) -> Optional[TaskRecord]:
    """Select a task that is ready for validation."""

    tasks = store.list_tasks(run_id)
    candidates = [task for task in tasks if task.status == "pending_review"]
    if not candidates:
        return None
    candidates.sort(key=lambda task: task.created_at)
    return candidates[0]


def run_tests(
    store: StateStore,
    run_id: int,
    task: TaskRecord,
    goose_client: GooseClient,
) -> TestResult:
    """Request testing from Goose and parse the response."""

    prompt = render_testing_prompt(task)
    raw_output = goose_client.run_tests(prompt)
    payload = extract_last_json_block(raw_output)

    result = payload.get("result")
    if not isinstance(result, dict):
        raise AgentInvocationError("Testing response missing 'result' object")

    success = bool(result.get("success"))
    notes = str(result.get("notes", "")).strip()
    failures_raw = result.get("failures", [])
    if not isinstance(failures_raw, list):
        raise AgentInvocationError("Testing response 'failures' must be a list")
    failures = [str(item).strip() for item in failures_raw]

    return TestResult(success=success, notes=notes, failures=failures)
