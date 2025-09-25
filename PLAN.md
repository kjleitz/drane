# Drane Implementation Plan

## Vision
Drane orchestrates small LLMs through tightly scoped planning, implementation, and testing loops so that many unreliable agents can cooperatively deliver production-ready software. The orchestrator emphasizes modular work units, deterministic validation, automatic recovery, and relentless quality controls.

## Architectural Overview
1. **CLI & Lifecycle Manager**
   - Entry command `drane` handles configuration, workspace prep, backlog seeding, and state transitions.
   - Implements state machine for lifecycle phases with clean shutdown and resume capabilities.
2. **Config & Bootstrapping**
   - Central `drane.yaml` for model catalog, token budgets, repo paths, limits, credentials.
   - Validation via schema (Pydantic) with sensible defaults and layered overrides (CLI/env).
3. **Persistent State Layer**
   - Lightweight database (SQLite or append-only JSONL) records backlog, artifacts, model outcomes, commit history, test runs, checkpoints.
   - Provides atomic snapshot/restore to resume after failures.
4. **Task Graph & Planning Engine**
   - Maintains hierarchical plan (epics → tasks → microtasks) with metadata, dependencies, acceptance criteria.
   - Planner agent generates tasks under strict validators (scope, file limits, required outputs).
5. **Agent Runner Abstraction**
   - Unified wrapper around Goose invocations for planner, implementer, tester, fixer roles.
   - Handles prompt templating, context assembly, streaming logs, retries, and telemetry.
6. **Workspace & VCS Operations**
   - Scratch workspace for agent edits, diff merge rules, formatting/lint hooks, selective context packaging.
   - Git integration for status/add/commit/push with semantic messages and per-edit commits.
7. **Testing & Quality Loop**
   - Test harness discovery, execution, and reporting; orchestrates model-generated tests when missing.
   - Enforces gating (lint, type-check, unit/integration tests) before code lands in main workspace.
8. **Observability & Controls**
   - Structured logging, Rich-based TUI/dashboard, progress metrics, resource watchdogs, manual interventions.
9. **Resilience & Recovery**
   - Monotonic checkpoints, error classification, retry/backoff policies, auto rollback, and human escalation hooks.

## Resilience Against Low-Quality Models
1. **Task Validation & Gating**
   - Rule-based validators reject over-scoped tasks, large diffs, missing acceptance criteria.
   - Automatic task shrinking; escalate to human if unsatisfied after configurable retries.
2. **Deterministic Scaffolding**
   - Generate interface stubs, templates, and specs before handing work to implementer agents.
   - Provide targeted context snippets, explicit function signatures, and expected outputs.
3. **Guided Editing**
   - Prefer patch-format instructions; include canonical file contents with chunk hashes to detect drift.
   - Enforce modifications only within declared regions unless planner pre-approves expansion.
4. **Sandboxed Workspace Writes**
   - Perform edits in scratch copy; run semantic diff checks before merging into authoritative repo.
   - Reject diffs that delete unrelated regions or exceed safe thresholds; queue fixer tasks instead.
5. **Automated Quality Gates**
   - Mandatory lint/type/test passes; static analyzers catch obvious breakages.
   - Structured self-review prompts (checklists) before external validation.
6. **Rollback & Patch Queue**
   - Failed commits revert immediately; maintain patch queue with metadata for follow-up fixer tasks.
   - Never push broken state; track offending commits for audit.
7. **Adaptive Prompting**
   - Log per-invocation outcomes; adjust prompt templates, reduce scope, or switch models as failure rate rises.
   - Embed explicit corrective instructions and encourage TODOs over guesses when uncertain.
8. **Redundant Verification**
   - Dual confirmation for critical files: model self-review and deterministic validators; optional dual implementation diffing.
9. **Persistence Safeguards**
   - Checkpoint backlog/plan/workspace pre- and post-task; resume from last good state after crash.
   - Mark problematic tasks for replanning with extra guardrails.

## Module Build Roadmap
1. **Phase 0 – Scaffold & Tooling**
   - Project structure (`src/drane`, `tests`), packaging, logging utilities, CI skeleton, Makefile.
2. **Phase 1 – Config & Persistence**
   - Implement config loader/validator, database schema, snapshot utilities, and CLI init flow.
3. **Phase 2 – Planning Engine**
   - Planner prompts, validators, task graph management, priority heuristics, modularity enforcement.
4. **Phase 3 – Agent Runner & Workspace Ops**
   - Goose adapter, context builder, scratch workspace manager, diff sanity checks, Git helpers.
5. **Phase 4 – Implementation & Testing Loops**
   - Implementer/tester/fixer workflows, quality gates, automated test harness, failure triage with automatic fixer task generation, resumable runs, manual pause/resume controls, and stage metrics/logging.
6. **Phase 5 – Resilience & Observability**
   - Checkpointing, recovery flows, telemetry dashboard, adaptive prompting, manual controls.
7. **Phase 6 – End-to-End Validation**
   - Simulated project run with mocked Goose responses, performance tuning, documentation, operator handbook.

## Tooling & Quality Practices
- Language: Python 3; Typer CLI, Pydantic configs, Rich TUI, GitPython/subprocess, pytest/pytest-mock, ruff/black/mypy.
- Testing: unit tests per module, integration harness simulating orchestrator loop, contract tests for prompt templates.
- Automation: pre-commit hooks, GitHub Actions (lint, tests, simulated run), Make targets (`lint`, `test`, `run-sim`).
- Documentation: architecture doc, prompt catalog, troubleshooting guide, operational playbook.

## Next Actions
1. Replace the execution stub with real workspace diff application and VCS staging.
2. Implement tester/fixer loops that validate implementation output and feed remediation tasks.
3. Introduce runtime controls (pause/resume), richer logging dashboards, and operator overrides.
