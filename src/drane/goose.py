"""Goose client abstractions for interacting with external coding agents."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Optional, Sequence

from .exceptions import AgentInvocationError

DEFAULT_COMMAND: tuple[str, ...] = ("goose",)


@dataclass
class GooseInvocation:
    """Parameters for invoking Goose."""

    prompt: str
    command: Sequence[str] = DEFAULT_COMMAND
    working_dir: Optional[Path] = None
    env: Optional[Mapping[str, str]] = None
    timeout: float = 120.0


@dataclass
class GooseResponse:
    """Raw Goose response."""

    stdout: str
    stderr: str
    returncode: int

    def ensure_success(self) -> None:
        if self.returncode != 0:
            raise AgentInvocationError(
                f"Goose command failed with exit code {self.returncode}: {self.stderr.strip()}"
            )


class GooseClient:
    """Thin wrapper around the Goose CLI or API."""

    def __init__(self, default_command: Sequence[str] | None = None) -> None:
        self._default_command = tuple(default_command) if default_command else DEFAULT_COMMAND

    def invoke(self, prompt: str, **kwargs) -> GooseResponse:
        """Execute Goose with the given prompt and return the raw response."""

        invocation = GooseInvocation(prompt=prompt, command=self._default_command, **kwargs)
        command = list(invocation.command)

        working_dir = invocation.working_dir or Path.cwd()
        env = os.environ.copy()
        if invocation.env:
            env.update(invocation.env)

        try:
            result = subprocess.run(  # noqa: S603, S607 - deliberate subprocess use
                command,
                input=invocation.prompt.encode("utf-8"),
                capture_output=True,
                check=False,
                cwd=str(working_dir),
                env=env,
                timeout=invocation.timeout,
            )
        except FileNotFoundError as exc:
            raise AgentInvocationError(
                f"Goose executable not found: {shlex.join(command)}"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise AgentInvocationError("Goose invocation timed out") from exc

        response = GooseResponse(
            stdout=result.stdout.decode("utf-8", errors="replace"),
            stderr=result.stderr.decode("utf-8", errors="replace"),
            returncode=result.returncode,
        )
        response.ensure_success()
        return response

    def plan_microtasks(self, prompt: str, **kwargs) -> str:
        """Invoke Goose with a planning prompt and return trimmed stdout."""
        response = self.invoke(prompt, **kwargs)
        return response.stdout.strip()

    def implement_task(self, prompt: str, **kwargs) -> str:
        """Invoke Goose for an implementation prompt and return trimmed stdout."""
        response = self.invoke(prompt, **kwargs)
        return response.stdout.strip()

    def run_tests(self, prompt: str, **kwargs) -> str:
        """Invoke Goose for a testing prompt and return trimmed stdout."""
        response = self.invoke(prompt, **kwargs)
        return response.stdout.strip()


def extract_last_json_block(output: str) -> dict:
    """Extract the last JSON object within the Goose output."""

    start = output.find("{")
    end = output.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise AgentInvocationError("Goose output did not contain a JSON object")

    candidate = output[start : end + 1]
    try:
        return json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise AgentInvocationError("Failed to parse JSON from Goose output") from exc


def create_goose_client(command: Optional[Iterable[str]] = None) -> GooseClient:
    """Factory for GooseClient allowing dependency injection in tests."""

    if command is None:
        command = DEFAULT_COMMAND
    return GooseClient(tuple(command))
