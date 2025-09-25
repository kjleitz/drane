"""Prompt templates for Goose agent roles."""

from __future__ import annotations

import json
from textwrap import dedent
from typing import Sequence

from .persistence import TaskRecord


def _serialize_task(task: TaskRecord) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "kind": task.kind,
        "status": task.status,
        "priority": task.priority,
        "description": task.description,
        "metadata": task.metadata,
        "parent_task_id": task.parent_task_id,
    }


def render_planner_prompt(planning_task: TaskRecord, backlog: Sequence[TaskRecord]) -> str:
    """Render a planner prompt guiding Goose to produce microtasks."""

    backlog_payload = json.dumps([_serialize_task(task) for task in backlog], indent=2)
    planning_payload = json.dumps(_serialize_task(planning_task), indent=2)

    prompt = dedent(
        f"""
        You are Drane's planning specialist. Your job is to inspect the current planning task and
        create the next set of highly-focused microtasks for downstream implementation agents.

        Instructions:
        - Keep each microtask laser-focused on a single deliverable.
        - Microtasks must be independent when possible and include clear outcomes.
        - Prefer creating 1-3 tasks. If additional clarification is needed, include a task asking for it.
        - Respond with a single JSON object using the schema:
          {{
            "microtasks": [
              {{
                "title": str,
                "kind": str,
                "description": str,
                "priority": int
              }}
            ]
          }}
        - Priorities are integers from 1 (lowest) to 10 (highest).
        - Refrain from repeating tasks already present in the backlog.

        Current planning task:
        {planning_payload}

        Existing backlog overview:
        {backlog_payload}

        Produce the JSON object now.
        """
    ).strip()
    return prompt


def render_testing_prompt(task: TaskRecord) -> str:
    """Render a testing prompt for Goose."""

    task_payload = json.dumps(_serialize_task(task), indent=2)

    prompt = dedent(
        f"""
        You are Drane's QA specialist. Given the implementation task below, execute the relevant
        tests and report back results.

        Requirements:
        - Respond with a JSON object of the form {{"result": {{"success": bool, "notes": str, "failures": list[str] }} }}
        - If success is false, include failure diagnostics (e.g., failing test names, traceback snippets).
        - Suggest targeted follow-up steps in the notes field when failures occur.

        Task under validation:
        {task_payload}

        Produce the JSON object now.
        """
    ).strip()
    return prompt


def render_implementation_prompt(
    implementation_task: TaskRecord,
    related_tasks: Sequence[TaskRecord],
) -> str:
    """Render an implementation prompt for Goose."""

    related_payload = json.dumps([_serialize_task(task) for task in related_tasks], indent=2)
    task_payload = json.dumps(_serialize_task(implementation_task), indent=2)

    prompt = dedent(
        f"""
        You are Drane's implementation specialist. Given the current implementation task and
        related backlog context, produce a concrete plan that a coding agent can execute.

        Output requirements:
        - Respond with a JSON object containing a top-level "plan" object.
        - The plan must include:
          * "summary": one sentence describing the intended change.
          * "steps": an ordered list of actionable steps (strings) that a coding agent can follow.
          * Optional "notes" for warnings, prerequisites, or test considerations.
        - Steps should reference files or modules explicitly when possible.
        - Do not propose edits outside the task's scope.

        Current implementation task:
        {task_payload}

        Related backlog context:
        {related_payload}

        Produce the JSON object now.
        """
    ).strip()
    return prompt
