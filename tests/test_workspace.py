"""Tests for workspace execution utilities."""

from __future__ import annotations

from pathlib import Path

from drane.workspace import ExecutionResult, WorkspaceManager


def test_workspace_manager_writes_artifact(tmp_path: Path, monkeypatch) -> None:
    state_dir = tmp_path / ".drane"
    manager = WorkspaceManager(state_dir=state_dir, git_root=tmp_path)

    steps = ["Edit file", "Run tests"]
    result = manager.apply_plan(task_id=42, summary="Summ", steps=steps)

    assert isinstance(result, ExecutionResult)
    assert result.applied is True
    assert result.steps == steps
    assert result.artifact_path is not None
    assert result.artifact_path.exists()
    content = result.artifact_path.read_text()
    assert "Task 42" in content
    assert "Run tests" in content


def test_workspace_manager_handles_git_errors(tmp_path: Path, monkeypatch) -> None:
    state_dir = tmp_path / ".drane"
    manager = WorkspaceManager(state_dir=state_dir, git_root=tmp_path)

    # Simulate git not being available by monkeypatching subprocess.run to raise
    import subprocess

    def raise_error(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "run", raise_error)

    result = manager.apply_plan(task_id=1, summary="Test", steps=["Step"])
    assert result.applied is True
    assert "Git staging skipped" in result.notes
