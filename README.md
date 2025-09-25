# Drane

Drane is a coding agent which uses `goose` (another coding agent) under the hood to repeatedly run a language model of your choosing on a long-form task (like building an entire product) until it is finished, typically after a very long time, using a lot of tokens.

Drane is designed to break up units of work into smaller, single-purpose pieces of code. It forces a highly modular design on your end result. This is necessary so that smaller models will do better on your task, so you can run them locally to avoid the high cost you would incur for your hobby project if you used one of the big flagship models.

Drane is essentially an orchestrator; you tell it what you want it to accomplish, then it uses `goose` to get an LLM to write (and keep track of) an implementation plan, a task list, and anything else the LLM will need in order to take one arbitrary task off the top of the stack and complete it.

The process is essentially:

- Drane starts up.
- Drane goes into a planning and implementation phase where it runs `goose` with whatever model the user wants (use Ollama to serve a local one) with a prompt to read all the stuff, then take one task off the stack and complete it, then update all the stuff so that the next agent can do the same thing, and the next one, and so on.
- Drane goes into a testing phase where it runs `goose` again with a prompt to test and validate what it just added, which will be made easier by the fact that it has already instructed the LLM to write highly testable code.
- After every file edit, it does a commit and a push, so that rollback is always possible.
- Drane checks to see if the project is complete. If it's not, it starts this process again. If it is thoroughly and totally complete, and there's no way to improve it, it stops.
- If an error occurs in this process of running `goose` repeatedly, it will gracefully recover and keep going.

Drane basically acts like a human engineer expertly controlling an AI coding agent to complete an entire project.

It's optimized for small models, which have smaller context windows (lower max token count per "conversation"), smaller parameter counts, and potentially quantized weights ("full" 32- or 16-bit weights are reduced in precision to fit in 8, 4, or even 2 bits, so that the model can become smaller). These cause issues which make small models difficult to use for coding projects.

Small models need very focused, very short tasks. That means it has to use them intelligently: we don't necessarily have access to a flagship model for Drane to use in the orchestration of smaller ones. Drane mostly just has to make the smaller ones more effective through good design and direction.

Small models have the following main problems in coding tasks:

- They get things wrong. A LOT.
    - That's why Drane constantly tests against it and fixes problems ASAP
- They lose track of complex projects with lots of files
    - That's why each part of the project has to be made small and modular, so that the fewest things have to be understood by the model at any given time to accomplish a directed task; this way, a small model can be run with a fresh new context window for each incremental microtask that needs to be accomplished
- There are more, but let's start with those and we'll update this README as we come across them

## Repository Structure

```
.
├── AGENTS.md
├── README.md
├── PLAN.md
├── pyproject.toml
├── src/
│   └── drane/
│       ├── __init__.py
│       ├── __main__.py
│       ├── cli.py
│       ├── config.py
│       ├── goose.py
│       ├── exceptions.py
│       ├── implementation.py
│       ├── planner.py
│       ├── persistence.py
│       ├── prompts.py
│       ├── workspace.py
│       └── runtime.py
└── tests/
    ├── test_cli.py
    ├── test_config.py
    ├── test_implementation.py
    ├── test_planner.py
    ├── test_persistence.py
    └── test_workspace.py
```

The `src/drane` package currently exposes a Typer-based CLI placeholder. As the orchestrator grows, subpackages will follow the architecture captured in `PLAN.md`.

## Getting Started

Create a virtual environment targeting Python 3.10 or newer, then install Drane in editable mode:

```
python -m pip install -e .[dev]
```

Run the CLI to verify the installation:

```
python -m drane --help
```

### Create a Configuration File

Drane expects a `drane.yaml` file in your project (or accept one via `--config`). A minimal example:

```
primary_model: tiny-dev
project_root: .
state_dir: .drane
models:
  - name: tiny-dev
    provider: ollama
    model: tiny-dev
```

Display the resolved configuration:

```
drane --config path/to/drane.yaml config show
```

Kick off a placeholder run (initialises the SQLite state store and records a stub lifecycle):

```
drane --config path/to/drane.yaml run
```

The run command seeds initial backlog tasks (planning and implementation placeholders) and records lifecycle events inside `.drane/state.sqlite` for future recovery and inspection.
It then invokes the Goose-driven planner scaffold to expand the backlog with JSON-defined microtasks, follows with an implementation-planning pass that writes execution plans into `.drane/workspace/`, and finally runs an automated testing phase that records results, marks tasks `verified` or `failed`, and spawns follow-up fixer tasks when tests fail.
Subsequent `drane run` invocations resume any run that still has open work (e.g., a fixer task), so you can iterate until all pending items are cleared.

View the latest run summary at any time:

```
drane --config path/to/drane.yaml status
```

This command prints outstanding task counts plus per-stage metrics (cycles, pass/fail counts, cumulative duration). Detailed JSONL logs live under `.drane/logs/` for deeper inspection.

Status output also highlights the highest-priority pending tasks and the most recent failure, so you can decide whether to resume Drane or inspect a fixer task manually.

Temporarily pause an in-progress orchestrator:

```
drane --config path/to/drane.yaml pause
```

Then resume work explicitly (equivalent to rerunning `drane run` but recorded as a manual resume):

```
drane --config path/to/drane.yaml resume
```

### Operator Workflow Cheat Sheet

1. `drane run` – start or continue the orchestrator loop. Logs stream to `.drane/logs/run-<id>.jsonl`.
2. `drane status` – inspect outstanding tasks, stage metrics, and the most recent failure.
3. `drane pause` – halt the loop when you want to inspect or adjust the repo manually.
4. `drane resume` – re-enter the loop (equivalent to `drane run`, but recorded explicitly).

### Quick Script When Using Goose + Ollama

The repository ships with `scripts/run_drane_with_goose.sh`, which sets up the common environment variables (`HOME`, `PATH`, and `GOOSE_LOG_DIR`) before running Drane:

```
scripts/run_drane_with_goose.sh [path/to/drane.yaml]
```

It assumes `goose` lives in `~/.local/bin` (or `.local/bin` inside the repo) and that you have already configured Goose to speak to Ollama (for example via `goose configure`, or by exporting `GOOSE_PROVIDER=ollama` and `GOOSE_MODEL=qwen3` before invoking the script). Feel free to extend the script if you need to set additional provider-specific variables.
## Development Workflow

- `make lint` – run Ruff linting (including import sorting).
- `make format` – apply Black formatting and Ruff auto-fixes.
- `make typecheck` – execute MyPy in strict mode against the source package.
- `make test` – run the pytest suite.

Refer to `PLAN.md` for the staged implementation roadmap and resilience strategies.

## Try It With Goose

To run Drane against a real (or stubbed) Goose agent:

1. Install or stub a `goose` executable on your `PATH`. For quick validation you can drop a script that ignores stdin and emits a JSON payload:
   ```bash
   cat <<'EOF' > /usr/local/bin/goose
   #!/usr/bin/env bash
   cat >/dev/null
   cat <<'JSON'
   {
     "microtasks": [
       {
         "title": "Audit initial plan",
         "kind": "planning",
         "description": "Review PLAN.md and expand with actionable epics.",
         "priority": 8
       },
       {
         "title": "Draft orchestrator state machine design",
         "kind": "design",
         "description": "Outline lifecycle states and transitions for run loop.",
         "priority": 7
       }
     ]
   }
   JSON
   EOF
   chmod +x /usr/local/bin/goose
   ```
2. Create a minimal `drane.yaml` alongside the repo:
   ```yaml
   primary_model: tiny-dev
   project_root: .
   state_dir: .drane
   models:
     - name: tiny-dev
       provider: stub
       model: local
   ```
3. Run the orchestrator:
   ```bash
   python3.11 -m drane --config drane.yaml run
   ```

Drane will invoke Goose, persist the returned microtasks, and log the lifecycle into `.drane/state.sqlite`. Replace the stub with a real Goose setup when ready; non-zero exits or malformed JSON will surface as planner failures with the planning task remaining `blocked`.
