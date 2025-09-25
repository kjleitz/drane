"""Workspace execution utilities."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional
import subprocess


@dataclass
class ExecutionResult:
    """Represents the outcome of an execution attempt."""

    applied: bool
    notes: str
    steps: List[str]
    artifact_path: Optional[Path] = None


class WorkspaceManager:
    """Handles applying implementation plans to the local workspace."""

    def __init__(self, state_dir: Path, git_root: Optional[Path] = None) -> None:
        self.state_dir = state_dir
        self.workspace_dir = state_dir / "workspace"
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self.git_root = git_root or Path.cwd()

    def apply_plan(self, task_id: int, summary: str, steps: List[str]) -> ExecutionResult:
        """Persist the execution plan to disk and stage it with Git."""

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        filename = f"task-{task_id}-{timestamp}.md"
        artifact_path = self.workspace_dir / filename

        content_lines = [
            f"# Task {task_id} Execution Plan",
            "",
            f"**Summary:** {summary}",
            "",
            "## Steps",
        ]
        content_lines.extend([f"- {step}" for step in steps])
        content_lines.append("")
        content = "\n".join(content_lines)
        artifact_path.write_text(content, encoding="utf-8")

        git_notes = self._git_add(artifact_path)
        notes = "Execution plan captured and staged." + (f" {git_notes}" if git_notes else "")
        return ExecutionResult(applied=True, notes=notes, steps=list(steps), artifact_path=artifact_path)

    def _git_add(self, path: Path) -> str:
        try:
            result = subprocess.run(
                ["git", "add", str(path.relative_to(self.git_root))],
                cwd=str(self.git_root),
                capture_output=True,
                check=False,
                text=True,
            )
        except Exception:
            return "Git staging skipped (command unavailable)."

        if result.returncode != 0:
            return f"Git staging failed: {result.stderr.strip()}"
        return "Git staging succeeded."
