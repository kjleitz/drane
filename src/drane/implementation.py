"""Implementation agent scaffolding."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from .exceptions import AgentInvocationError
from .goose import GooseClient, extract_last_json_block
from .persistence import StateStore, TaskRecord
from .prompts import render_implementation_prompt


@dataclass
class ImplementationContext:
    """Input payload for the implementation agent."""

    run_id: int
    task: TaskRecord
    related_tasks: Sequence[TaskRecord]


@dataclass
class ImplementationPlan:
    """Parsed implementation plan returned by Goose."""

    summary: str
    steps: list[str]
    notes: Optional[str] = None


def select_next_implementation_task(store: StateStore, run_id: int) -> Optional[TaskRecord]:
    """Pick the highest priority pending implementation task."""

    tasks = store.list_tasks(run_id)
    fix_candidates = [task for task in tasks if task.kind == "fix" and task.status == "pending"]
    if fix_candidates:
        fix_candidates.sort(key=lambda task: (-task.priority, task.created_at))
        return fix_candidates[0]

    candidates = [task for task in tasks if task.kind == "implementation" and task.status == "pending"]
    if not candidates:
        return None
    candidates.sort(key=lambda task: (-task.priority, task.created_at))
    return candidates[0]


def request_implementation_plan(
    store: StateStore,
    context: ImplementationContext,
    *,
    goose_client: GooseClient,
) -> ImplementationPlan:
    """Request an implementation plan from Goose and parse the response."""

    prompt = render_implementation_prompt(context.task, context.related_tasks)
    raw_output = goose_client.implement_task(prompt)
    payload = extract_last_json_block(raw_output)

    plan = payload.get("plan")
    if not isinstance(plan, dict):
        raise AgentInvocationError("Goose implementation response missing 'plan' object")

    summary = plan.get("summary")
    steps = plan.get("steps")
    notes = plan.get("notes")
    if not isinstance(summary, str) or not isinstance(steps, list):
        raise AgentInvocationError("Goose implementation response missing summary or steps")

    normalized_steps: list[str] = []
    for step in steps:
        if not isinstance(step, str):
            raise AgentInvocationError("Implementation steps must be strings")
        normalized_steps.append(step.strip())

    return ImplementationPlan(summary=summary.strip(), steps=normalized_steps, notes=notes)
