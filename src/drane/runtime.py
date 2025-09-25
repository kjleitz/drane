"""Runtime primitives for executing orchestrator runs."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Optional

from rich.console import Console

from .config import DraneConfig
from .exceptions import AgentInvocationError, PersistenceError
from .goose import create_goose_client
from .implementation import (
    ImplementationContext,
    request_implementation_plan,
    select_next_implementation_task,
)
from .testing import run_tests
from .persistence import StateStore, TaskRecord
from .logging import RunLogger
from .planner import PlannerContext, PlannerOutput, generate_microtasks
from .workspace import WorkspaceManager


@dataclass
class RunResult:
    """Outcome of an orchestrator run."""

    run_id: int
    status: str


def _create_state_store(config: DraneConfig, config_path: Path) -> StateStore:
    storage_path = config.resolved_storage_path(config_path)
    store = StateStore(storage_path)
    store.initialize()
    return store


def execute_run(
    config: DraneConfig,
    config_path: Path,
    console: Optional[Console] = None,
) -> RunResult:
    """Initialise persistence and record a placeholder run lifecycle."""

    console = console or Console()

    store = _create_state_store(config, config_path)
    state_dir = config.resolved_state_dir(config_path)
    workspace_manager = WorkspaceManager(state_dir=state_dir, git_root=config.resolved_project_root(config_path))
    logs_dir = state_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    run_logger: RunLogger | None = None

    goose_client = create_goose_client()
    metrics_counts = {"planning": 0, "implementation": 0, "testing": 0}
    metrics_success = {"planning": 0, "implementation": 0, "testing": 0}
    metrics_failure = {"planning": 0, "implementation": 0, "testing": 0}
    metrics_duration = {"planning": 0.0, "implementation": 0.0, "testing": 0.0}
    resume_run_id = store.find_run_with_open_tasks()
    if resume_run_id is not None:
        run_id = resume_run_id
        run_logger = RunLogger(logs_dir / f"run-{run_id}.jsonl")
        console.print(f"[yellow]Resuming run[/] {run_id}")
        store.append_event(run_id, "info", "Resuming run with pending tasks")
        run_logger.log("run.resume", run_id=run_id)
    else:
        run_id = store.create_run("INITIALIZING", config_path=config_path)
        store.append_event(run_id, "info", "Run initialised")
        console.print(f"[green]Started run[/] {run_id} using primary model [cyan]{config.primary_model}[/]")
        run_logger = RunLogger(logs_dir / f"run-{run_id}.jsonl")
        run_logger.log("run.start", run_id=run_id)

        planning_task_id = _seed_initial_backlog(store, run_id)
        run_logger.log("planning.seed", run_id=run_id, planning_task_id=planning_task_id)

        planning_task = store.fetch_task(planning_task_id)
        if planning_task is None:  # pragma: no cover - defensive
            raise PersistenceError("Failed to retrieve planning task after seeding backlog.")

        backlog = store.list_tasks(run_id)
        start_planning = perf_counter()
        try:
            planner_output = _run_planner_phase(
                store,
                run_id,
                goose_client,
                planning_task,
                backlog,
            )
            metrics_counts["planning"] += 1
            metrics_success["planning"] += 1
            metrics_duration["planning"] += perf_counter() - start_planning
            run_logger.log(
                "planning.complete",
                run_id=run_id,
                created_tasks=planner_output.created_task_ids,
            )
        except AgentInvocationError as exc:
            store.append_task_log(planning_task_id, "error", f"Planner failed: {exc}")
            store.update_task_status(planning_task_id, "blocked")
            store.append_event(run_id, "error", f"Planner invocation failed: {exc}")
            run_logger.log("planning.error", run_id=run_id, error=str(exc))
            raise
    while True:
        start_impl = perf_counter()
        implementation_task = _run_implementation_phase(
            store, run_id, goose_client, console, workspace_manager
        )
        if implementation_task is None:
            run_logger.log("implementation.none_pending", run_id=run_id)
            break
        metrics_counts["implementation"] += 1
        metrics_duration["implementation"] += perf_counter() - start_impl
        refreshed_task = store.fetch_task(implementation_task.id)
        if refreshed_task is None:
            break
        run_logger.log("implementation.executed", run_id=run_id, task_id=implementation_task.id)
        start_test = perf_counter()
        success = _run_testing_phase(
            store,
            run_id,
            goose_client,
            console,
            refreshed_task,
            run_logger,
        )
        metrics_duration["testing"] += perf_counter() - start_test
        if success:
            metrics_success["testing"] += 1
            metrics_success["implementation"] += 1
        else:
            metrics_failure["testing"] += 1
            metrics_failure["implementation"] += 1
            run_logger.log("testing.failed", run_id=run_id, task_id=refreshed_task.id)
            break
        run_logger.log("testing.passed", run_id=run_id, task_id=refreshed_task.id)

    if metrics_counts["planning"]:
        store.record_stage_metric(
            run_id,
            "planning",
            metrics_counts["planning"],
            metrics_success["planning"],
            metrics_failure["planning"],
            metrics_duration["planning"],
        )
    if metrics_counts["implementation"]:
        store.record_stage_metric(
            run_id,
            "implementation",
            metrics_counts["implementation"],
            metrics_success["implementation"],
            metrics_failure["implementation"],
            metrics_duration["implementation"],
        )
    if metrics_counts["testing"]:
        store.record_stage_metric(
            run_id,
            "testing",
            metrics_counts["testing"],
            metrics_success["testing"],
            metrics_failure["testing"],
            metrics_duration["testing"],
        )

    open_tasks_remain = store.has_open_tasks(run_id)
    final_status = "IN_PROGRESS" if open_tasks_remain else "COMPLETED"
    store.update_run_status(run_id, final_status)
    store.append_event(run_id, "info", f"Run completed with status {final_status}")
    if open_tasks_remain:
        console.print(f"[yellow]Run {run_id} paused with pending tasks.[/]")
        run_logger.log("run.paused", run_id=run_id)
    else:
        console.print(f"[green]Run {run_id} finished with status[/] {final_status}")
        run_logger.log("run.finished", run_id=run_id)
    return RunResult(run_id=run_id, status=final_status)


def _seed_initial_backlog(store: StateStore, run_id: int) -> int:
    """Create initial backlog tasks for the run and return the planning task id."""

    planning_metadata = json.dumps(
        {
            "kind": "planning",
            "description": "Top-level planning backlog seeded by orchestrator.",
            "acceptance_criteria": [
                "Draft initial project plan",
                "Identify first executable microtasks",
            ],
        }
    )

    planning_task_id = store.create_task(
        run_id,
        title="Establish project plan",
        kind="planning",
        status="pending",
        priority=10,
        metadata=planning_metadata,
    )
    store.append_task_log(planning_task_id, "info", "Initial planning task created")
    store.update_task_status(planning_task_id, "in_progress")
    store.append_task_log(planning_task_id, "info", "Planning task marked in_progress")

    implementation_metadata = json.dumps(
        {
            "kind": "implementation",
            "description": "Placeholder implementation task awaiting planner output.",
            "dependencies": [planning_task_id],
        }
    )
    implementation_task_id = store.create_task(
        run_id,
        title="Select next implementation task",
        kind="implementation",
        status="blocked",
        priority=5,
        metadata=implementation_metadata,
        parent_task_id=planning_task_id,
    )
    store.append_task_log(
        implementation_task_id,
        "info",
        "Implementation task created and blocked pending planner output",
    )

    store.append_event(run_id, "info", "Seeded initial backlog tasks")
    return planning_task_id


def _run_planner_phase(
    store: StateStore,
    run_id: int,
    goose_client,
    planning_task,
    backlog,
) -> PlannerOutput:
    planner_context = PlannerContext(run_id=run_id, planning_task=planning_task, backlog=backlog)
    planner_output = generate_microtasks(store, planner_context, goose_client=goose_client)
    store.append_event(run_id, "info", planner_output.notes)

    if planner_output.created_task_ids:
        store.update_task_status(planning_task.id, "completed")
        store.append_task_log(
            planning_task.id,
            "info",
            "Planning task completed after generating microtasks",
        )
    else:
        store.append_task_log(planning_task.id, "warning", "Planner produced no microtasks")

    return planner_output


def _run_implementation_phase(
    store: StateStore,
    run_id: int,
    goose_client,
    console: Console,
    workspace_manager: WorkspaceManager,
) -> Optional[TaskRecord]:
    implementation_task = select_next_implementation_task(store, run_id)
    if implementation_task is None:
        store.append_event(run_id, "warning", "No implementation tasks available after planning phase")
        return None

    console.print(f"[blue]Selected implementation task:[/] {implementation_task.title}")

    context = ImplementationContext(
        run_id=run_id,
        task=implementation_task,
        related_tasks=store.list_tasks(run_id),
    )

    try:
        plan = request_implementation_plan(store, context, goose_client=goose_client)
    except AgentInvocationError as exc:
        store.append_task_log(implementation_task.id, "error", f"Implementation planning failed: {exc}")
        store.update_task_status(implementation_task.id, "blocked")
        store.append_event(
            run_id,
            "error",
            f"Implementation plan generation failed for task {implementation_task.id}: {exc}",
        )
        raise

    artifact_content = json.dumps(
        {
            "summary": plan.summary,
            "steps": plan.steps,
            "notes": plan.notes,
        },
        indent=2,
    )
    store.add_task_artifact(
        implementation_task.id,
        kind="implementation_plan",
        content=artifact_content,
    )
    store.update_task_status(implementation_task.id, "in_progress")
    store.append_task_log(
        implementation_task.id,
        "info",
        "Implementation plan recorded and task marked in_progress",
    )
    store.append_event(
        run_id,
        "info",
        f"Implementation plan captured for task {implementation_task.id}",
    )

    exec_result = workspace_manager.apply_plan(
        implementation_task.id,
        summary=plan.summary,
        steps=plan.steps,
    )
    execution_artifact = json.dumps(
        {
            "applied": exec_result.applied,
            "notes": exec_result.notes,
            "steps": exec_result.steps,
        },
        indent=2,
    )
    store.add_task_artifact(
        implementation_task.id,
        kind="implementation_execution",
        content=execution_artifact,
    )
    new_status = "pending_review" if exec_result.applied else "blocked"
    store.update_task_status(implementation_task.id, new_status)
    store.append_task_log(
        implementation_task.id,
        "info",
        "Implementation execution stub recorded results",
    )
    store.append_event(
        run_id,
        "info",
        f"Implementation execution completed with status {new_status} for task {implementation_task.id}",
    )

    return implementation_task


def _run_testing_phase(
    store: StateStore,
    run_id: int,
    goose_client,
    console: Console,
    task: TaskRecord,
    run_logger: RunLogger,
) -> bool:
    console.print(f"[magenta]Running tests for task[/] {task.id}: {task.title}")

    try:
        result = run_tests(store, run_id, task, goose_client)
    except AgentInvocationError as exc:
        store.append_task_log(task.id, "error", f"Testing invocation failed: {exc}")
        store.append_event(run_id, "error", f"Testing invocation failed for task {task.id}: {exc}")
        store.update_task_status(task.id, "testing_failed")
        run_logger.log("testing.error", run_id=run_id, task_id=task.id, error=str(exc))
        raise

    status = "verified" if result.success else "failed"
    store.update_task_status(task.id, status)
    store.append_task_log(
        task.id,
        "info" if result.success else "warning",
        f"Testing result: {status}. Notes: {result.notes}",
    )
    store.add_task_artifact(
        task.id,
        kind="testing_result",
        content=json.dumps(
            {
                "success": result.success,
                "notes": result.notes,
                "failures": result.failures,
            },
            indent=2,
        ),
    )
    store.append_event(
        run_id,
        "info" if result.success else "warning",
        f"Testing completed for task {task.id} with status {status}",
    )

    if not result.success:
        fixer_priority = min(10, task.priority + 5)
        fixer_metadata = json.dumps(
            {
                "failures": result.failures,
                "notes": result.notes,
                "source_task_id": task.id,
            },
            indent=2,
        )
        fixer_id = store.create_task(
            run_id,
            title=f"Fix testing failures for task {task.id}",
            kind="fix",
            status="pending",
            priority=fixer_priority,
            parent_task_id=task.id,
            metadata=fixer_metadata,
        )
        store.append_task_log(
            fixer_id,
            "info",
            "Fixer task created to address testing failures.",
        )
        store.append_event(
            run_id,
            "warning",
            f"Fixer task {fixer_id} created for failing task {task.id}",
        )
        run_logger.log("fixer.created", run_id=run_id, task_id=task.id, fixer_id=fixer_id)

    return result.success
