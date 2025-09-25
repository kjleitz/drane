"""Command-line interface for the Drane orchestrator."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from . import __version__
from .config import load_runtime_config
from .exceptions import AgentInvocationError, ConfigError, PersistenceError
from .persistence import StateStore
from .runtime import execute_run

console = Console()
app = typer.Typer(help="Drane orchestrates small LLM agents for complex builds.")


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    config: Optional[Path] = typer.Option(
        None,
        "--config",
        "-c",
        exists=False,
        dir_okay=False,
        readable=True,
        help="Path to a drane.yaml configuration file.",
    ),
) -> None:
    """Entry point for the CLI."""

    ctx.obj = {"config_path": config}

    if ctx.invoked_subcommand is not None:
        return

    try:
        cfg, cfg_path = load_runtime_config(config)
    except ConfigError as exc:
        console.print(f"[bold red]Configuration error:[/] {exc}")
        console.print("Create a drane.yaml file or supply one with --config.")
        raise typer.Exit(code=1)

    console.print(f"[green]Loaded configuration from[/] {cfg_path}")
    console.print(f"Primary model: [cyan]{cfg.primary_model}[/]")
    console.print(f"State directory: {cfg.resolved_state_dir(cfg_path)}")
    console.print(
        "Orchestrator phases are not wired yet—follow PLAN.md for the implementation roadmap."
    )


@app.command()
def version() -> None:
    """Display the current Drane version."""
    console.print(f"Drane version: {__version__}")


config_app = typer.Typer(help="Configuration helpers.")
app.add_typer(config_app, name="config")


@app.command()
def status(ctx: typer.Context) -> None:
    """Show summary of the most recent run."""

    config_path: Optional[Path] = ctx.obj.get("config_path") if ctx.obj else None

    try:
        cfg, cfg_path = load_runtime_config(config_path)
    except ConfigError as exc:
        console.print(f"[bold red]Configuration error:[/] {exc}")
        raise typer.Exit(code=1)

    store = StateStore(cfg.resolved_storage_path(cfg_path))
    store.initialize()

    run_id = store.find_run_with_open_tasks()
    if run_id is None:
        console.print("No active run with pending tasks.")
        return

    tasks = store.list_tasks(run_id)
    counts = {}
    for task in tasks:
        counts.setdefault(task.status, 0)
        counts[task.status] += 1

    console.print(f"[cyan]Run {run_id} status overview[/]")
    for status, count in sorted(counts.items()):
        console.print(f" - {status}: {count}")

    pending_tasks = [t for t in tasks if t.status in {"pending", "pending_review", "in_progress"}]
    if pending_tasks:
        console.print("Pending tasks (top 3 by priority):")
        for task in sorted(pending_tasks, key=lambda t: (-t.priority, t.created_at))[:3]:
            console.print(f"   • [{task.kind}] {task.title} (priority {task.priority})")

    failed_tasks = [t for t in tasks if t.status in {"failed", "testing_failed"}]
    if failed_tasks:
        console.print("Most recent failure:")
        failed = sorted(failed_tasks, key=lambda t: t.created_at)[-1]
        console.print(f"   • Task {failed.id}: {failed.title}")
        if failed.metadata:
            console.print(f"     metadata: {failed.metadata}")

    metrics = store.list_stage_metrics(run_id)
    if metrics:
        console.print("Stage metrics:")
        for metric in metrics:
            console.print(
                f"   * {metric.stage}: {metric.count} cycles,"
                f" {metric.success_count}✓/{metric.failure_count}✗,"
                f" {metric.duration_seconds:.2f}s"
            )


@config_app.command("show")
def config_show(
    ctx: typer.Context,
    json_output: bool = typer.Option(False, "--json", help="Emit the config as JSON."),
) -> None:
    """Display the loaded configuration."""

    config_path: Optional[Path] = ctx.obj.get("config_path") if ctx.obj else None

    try:
        cfg, cfg_path = load_runtime_config(config_path)
    except ConfigError as exc:
        console.print(f"[bold red]Configuration error:[/] {exc}")
        raise typer.Exit(code=1)

    console.print(f"[green]Loaded configuration from[/] {cfg_path}")
    if json_output:
        console.print(cfg.json())
    else:
        console.print(f"Primary model: [cyan]{cfg.primary_model}[/]")
        console.print(f"Available models: {[model.name for model in cfg.models]}")
        console.print(f"State directory: {cfg.resolved_state_dir(cfg_path)}")


@app.command()
def run(ctx: typer.Context) -> None:
    """Execute the orchestrator run loop (placeholder implementation)."""

    config_path: Optional[Path] = ctx.obj.get("config_path") if ctx.obj else None

    try:
        cfg, cfg_path = load_runtime_config(config_path)
    except ConfigError as exc:
        console.print(f"[bold red]Configuration error:[/] {exc}")
        raise typer.Exit(code=1)

    try:
        result = execute_run(cfg, cfg_path, console=console)
    except PersistenceError as exc:
        console.print(f"[bold red]Persistence error:[/] {exc}")
        raise typer.Exit(code=1)
    except AgentInvocationError as exc:
        console.print(f"[bold red]Planner failure:[/] {exc}")
        raise typer.Exit(code=1)

    console.print(f"[bold]Run {result.run_id} completed with status[/] {result.status}")


if __name__ == "__main__":  # pragma: no cover
    app()


@app.command()
def pause(ctx: typer.Context) -> None:
    """Mark the current run as paused."""

    config_path: Optional[Path] = ctx.obj.get("config_path") if ctx.obj else None

    try:
        cfg, cfg_path = load_runtime_config(config_path)
    except ConfigError as exc:
        console.print(f"[bold red]Configuration error:[/] {exc}")
        raise typer.Exit(code=1)

    store = StateStore(cfg.resolved_storage_path(cfg_path))
    store.initialize()

    run_id = store.find_run_with_open_tasks()
    if run_id is None:
        console.print("No active run to pause.")
        raise typer.Exit()

    store.update_run_status(run_id, "PAUSED")
    store.append_event(run_id, "info", "Run manually paused via CLI")
    console.print(f"[yellow]Run {run_id} marked as PAUSED.[/]")


@app.command()
def resume(ctx: typer.Context) -> None:
    """Resume the current run."""

    config_path: Optional[Path] = ctx.obj.get("config_path") if ctx.obj else None

    try:
        cfg, cfg_path = load_runtime_config(config_path)
    except ConfigError as exc:
        console.print(f"[bold red]Configuration error:[/] {exc}")
        raise typer.Exit(code=1)

    store = StateStore(cfg.resolved_storage_path(cfg_path))
    store.initialize()

    run_id = store.find_run_with_open_tasks()
    if run_id is None:
        console.print("No run with pending tasks to resume.")
        raise typer.Exit()

    store.update_run_status(run_id, "IN_PROGRESS")
    store.append_event(run_id, "info", "Run manually resumed via CLI")

    result = execute_run(cfg, cfg_path, console)
    console.print(f"Resume completed with status {result.status} (run {result.run_id}).")
