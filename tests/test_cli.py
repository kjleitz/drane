"""Smoke tests for the Drane CLI."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from typer.testing import CliRunner

from drane.cli import app


class FakeGooseClient:
    """Simple stub that returns deterministic planner output."""

    def plan_microtasks(self, prompt: str, **_: object) -> str:
        _ = prompt  # unused; keep signature compatibility
        return (
            "Assistant: here is the plan\n"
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

    def implement_task(self, prompt: str, **_: object) -> str:
        _ = prompt
        return (
            "Assistant: implementation plan\n"
            "{\n"
            "  \"plan\": {\n"
            "    \"summary\": \"Implement the selected microtask.\",\n"
            "    \"steps\": [\n"
            "      \"Edit src/example.py to add feature.\",\n"
            "      \"Update tests/example_test.py accordingly.\"\n"
            "    ],\n"
            "    \"notes\": \"Run make test after changes.\"\n"
            "  }\n"
            "}\n"
        )

    def run_tests(self, prompt: str, **_: object) -> str:
        _ = prompt
        return (
            "Testing results\n"
            "{\n"
            "  \"result\": {\n"
            "    \"success\": true,\n"
            "    \"notes\": \"All tests passed.\",\n"
            "    \"failures\": []\n"
            "  }\n"
            "}\n"
        )


def write_minimal_config(path: Path) -> None:
    path.write_text(
        """
primary_model: tiny-dev
project_root: .
models:
  - name: tiny-dev
    provider: ollama
    model: tiny-dev
"""
    )


def test_cli_invocation_without_config_errors(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app)
    assert result.exit_code == 1
    assert "Configuration error" in result.stdout


def test_cli_invocation_with_config_succeeds(tmp_path, monkeypatch) -> None:
    config_path = tmp_path / "drane.yaml"
    write_minimal_config(config_path)

    monkeypatch.setattr("drane.runtime.create_goose_client", lambda: FakeGooseClient())

    runner = CliRunner()
    result = runner.invoke(app, ["--config", str(config_path)])
    assert result.exit_code == 0
    assert "Loaded configuration" in result.stdout
    assert "tiny-dev" in result.stdout


def test_cli_version_command() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "Drane version:" in result.stdout


def test_cli_config_show_json(tmp_path) -> None:
    config_path = tmp_path / "drane.yaml"
    write_minimal_config(config_path)

    runner = CliRunner()
    result = runner.invoke(app, ["--config", str(config_path), "config", "show", "--json"])
    assert result.exit_code == 0
    assert "\"primary_model\"" in result.stdout


def test_cli_status_reports_run(tmp_path, monkeypatch) -> None:
    config_path = tmp_path / "drane.yaml"
    write_minimal_config(config_path)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("drane.runtime.create_goose_client", lambda: FakeGooseClient())

    runner = CliRunner()
    runner.invoke(app, ["--config", str(config_path), "run"])

    status_result = runner.invoke(app, ["--config", str(config_path), "status"])
    assert status_result.exit_code == 0
    assert "Run" in status_result.stdout
    assert "Stage metrics" in status_result.stdout
    assert "implementation" in status_result.stdout


def test_cli_run_command_creates_run_record(tmp_path, monkeypatch) -> None:
    config_path = tmp_path / "drane.yaml"
    write_minimal_config(config_path)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("drane.runtime.create_goose_client", lambda: FakeGooseClient())

    runner = CliRunner()
    result = runner.invoke(app, ["--config", str(config_path), "run"])

    assert result.exit_code == 0
    db_path = tmp_path / ".drane/state.sqlite"
    assert db_path.exists()

    with sqlite3.connect(db_path) as conn:
        run_row = conn.execute("SELECT status FROM runs WHERE id = 1").fetchone()
        assert run_row is not None
        assert run_row[0] in {"COMPLETED", "IN_PROGRESS"}

        tasks = conn.execute(
            "SELECT title, status, metadata FROM tasks ORDER BY id"
        ).fetchall()
        assert len(tasks) == 5

        planning_task = tasks[0]
        implementation_task = tasks[1]
        microtasks = tasks[2:]

        assert planning_task[0] == "Establish project plan"
        assert planning_task[1] == "completed"
        planning_metadata = json.loads(planning_task[2])
        assert planning_metadata["kind"] == "planning"

        assert implementation_task[0] == "Select next implementation task"
        assert implementation_task[1] == "blocked"
        implementation_metadata = json.loads(implementation_task[2])
        assert implementation_metadata["dependencies"]

        microtask_by_title = {row[0]: row for row in microtasks}
        assert set(microtask_by_title) >= {
            "Audit initial plan",
            "Draft orchestrator state machine design",
            "Identify first implementation task",
        }
        assert microtask_by_title["Audit initial plan"][1] == "pending"
        assert microtask_by_title["Draft orchestrator state machine design"][1] == "pending"
        assert microtask_by_title["Identify first implementation task"][1] == "verified"

        planner_event_count = conn.execute(
            "SELECT COUNT(*) FROM run_events WHERE message LIKE '%Planner created%'"
        ).fetchone()[0]
        assert planner_event_count >= 1

        backlog_event_count = conn.execute(
            "SELECT COUNT(*) FROM run_events WHERE message LIKE '%Seeded initial backlog%'"
        ).fetchone()[0]
        assert backlog_event_count >= 1

        artifact_rows = conn.execute(
            "SELECT task_id, kind, content FROM task_artifacts ORDER BY id"
        ).fetchall()
        assert len(artifact_rows) == 3

        plan_artifact = artifact_rows[0]
        assert plan_artifact[1] == "implementation_plan"
        plan_content = json.loads(plan_artifact[2])
        assert plan_content["summary"] == "Implement the selected microtask."

        execution_artifact = artifact_rows[1]
        assert execution_artifact[1] == "implementation_execution"
        execution_content = json.loads(execution_artifact[2])
        assert execution_content["applied"] is True

        testing_artifact = artifact_rows[2]
        assert testing_artifact[1] == "testing_result"
        testing_content = json.loads(testing_artifact[2])
        assert testing_content["success"] is True

        kind_counts = conn.execute("SELECT kind, COUNT(*) FROM tasks GROUP BY kind").fetchall()
        kinds = {row[0]: row[1] for row in kind_counts}
        assert "fix" not in kinds


class FailingGooseClient(FakeGooseClient):
    def run_tests(self, prompt: str, **_: object) -> str:  # type: ignore[override]
        _ = prompt
        return (
            "Testing results\n"
            "{\n"
            "  \"result\": {\n"
            "    \"success\": false,\n"
            "    \"notes\": \"pytest::test_example failed\",\n"
            "    \"failures\": [\"pytest::test_example\"]\n"
            "  }\n"
            "}\n"
        )


def test_cli_run_creates_fixer_task_on_failure(tmp_path, monkeypatch) -> None:
    config_path = tmp_path / "drane.yaml"
    write_minimal_config(config_path)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("drane.runtime.create_goose_client", lambda: FailingGooseClient())

    runner = CliRunner()
    result = runner.invoke(app, ["--config", str(config_path), "run"])
    assert result.exit_code == 0

    db_path = tmp_path / ".drane/state.sqlite"
    with sqlite3.connect(db_path) as conn:
        tasks = conn.execute(
            "SELECT id, title, kind, status FROM tasks ORDER BY id"
        ).fetchall()

        fix_tasks = [row for row in tasks if row[2] == "fix"]
        assert len(fix_tasks) == 1
        fixer = fix_tasks[0]
        assert fixer[3] == "pending"

        testing_artifact = conn.execute(
            "SELECT content FROM task_artifacts WHERE kind = 'testing_result'"
        ).fetchone()
        assert testing_artifact is not None
        payload = json.loads(testing_artifact[0])
        assert payload["success"] is False

        metadata = conn.execute(
            "SELECT metadata FROM tasks WHERE id = ?",
            (fixer[0],),
        ).fetchone()[0]
        assert "pytest::test_example" in metadata


class SequencedGooseFactory:
    def __init__(self, clients):
        self._clients = list(clients)

    def __call__(self):
        return self._clients.pop(0)


def test_cli_run_processes_fixer_task_on_second_pass(tmp_path, monkeypatch) -> None:
    config_path = tmp_path / "drane.yaml"
    write_minimal_config(config_path)

    failing_client = FailingGooseClient()
    succeeding_client = FakeGooseClient()
    factory = SequencedGooseFactory([failing_client, succeeding_client])

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("drane.runtime.create_goose_client", factory)

    runner = CliRunner()
    # First run creates fixer task
    result_first = runner.invoke(app, ["--config", str(config_path), "run"])
    assert result_first.exit_code == 0

    # Second run consumes fixer task using succeeding client
    result_second = runner.invoke(app, ["--config", str(config_path), "run"])
    assert result_second.exit_code == 0

    db_path = tmp_path / ".drane/state.sqlite"
    with sqlite3.connect(db_path) as conn:
        tasks = conn.execute(
            "SELECT id, kind, status FROM tasks ORDER BY id"
        ).fetchall()

        fixer_tasks = [row for row in tasks if row[1] == "fix"]
        assert len(fixer_tasks) >= 1
        last_fixer = fixer_tasks[-1]
        assert last_fixer[2] == "verified", tasks

        testing_results = conn.execute(
            "SELECT content FROM task_artifacts WHERE kind = 'testing_result' ORDER BY id"
        ).fetchall()
        assert len(testing_results) >= 2
        final_payload = json.loads(testing_results[-1][0])
    assert final_payload["success"] is True

    workspace_files = sorted((tmp_path / ".drane" / "workspace").glob("*.md"))
    assert len(workspace_files) >= 2
    file_content = workspace_files[-1].read_text()
    assert f"Task {last_fixer[0]}" in file_content
    assert "## Steps" in file_content


def test_cli_pause_and_resume(tmp_path, monkeypatch) -> None:
    config_path = tmp_path / "drane.yaml"
    write_minimal_config(config_path)

    failing_client = FailingGooseClient()
    succeeding_client = FakeGooseClient()
    factory = SequencedGooseFactory([failing_client, succeeding_client])

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("drane.runtime.create_goose_client", factory)

    runner = CliRunner()
    runner.invoke(app, ["--config", str(config_path), "run"])

    pause_result = runner.invoke(app, ["--config", str(config_path), "pause"])
    assert pause_result.exit_code == 0

    db_path = tmp_path / ".drane/state.sqlite"
    with sqlite3.connect(db_path) as conn:
        status = conn.execute("SELECT status FROM runs WHERE id = 1").fetchone()[0]
        assert status == "PAUSED"

    resume_result = runner.invoke(app, ["--config", str(config_path), "resume"])
    assert resume_result.exit_code == 0

    status_result = runner.invoke(app, ["--config", str(config_path), "status"])
    assert status_result.exit_code == 0
    with sqlite3.connect(db_path) as conn:
        final_status = conn.execute("SELECT status FROM runs WHERE id = 1").fetchone()[0]
        assert final_status in {"COMPLETED", "IN_PROGRESS"}
