"""Configuration models and loaders for Drane."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Optional

import yaml
from pydantic import BaseModel, Field, model_validator

from .exceptions import ConfigError

CONFIG_FILENAMES: tuple[str, ...] = ("drane.yaml", "drane.yml")


def _model_validate(model: type[BaseModel], data: dict | None) -> BaseModel:
    """Support both Pydantic v1 and v2 validation entrypoints."""
    if data is None:
        data = {}
    if hasattr(model, "model_validate"):
        return getattr(model, "model_validate")(data)  # type: ignore[attr-defined]
    return model.parse_obj(data)  # type: ignore[call-arg]


def _model_dump(instance: BaseModel) -> dict:
    """Return a dictionary representation compatible across Pydantic versions."""
    if hasattr(instance, "model_dump"):
        return instance.model_dump()  # type: ignore[attr-defined]
    return instance.dict()  # type: ignore[attr-defined]


class ModelConfig(BaseModel):
    """Configuration describing a single LLM model available to Drane."""

    name: str = Field(..., description="Identifier for referencing the model in tasks.")
    provider: str = Field(..., description="Provider or adapter used by Goose (e.g. ollama, openai).")
    model: str = Field(..., description="Model identifier understood by the provider.")
    max_context_tokens: Optional[int] = Field(
        default=None,
        description="Maximum context window tokens advertised by the model, if known.",
    )


class LimitsConfig(BaseModel):
    """Operational guardrails for orchestrating unreliable small models."""

    max_task_tokens: int = Field(2048, description="Soft token budget per microtask invocation.")
    max_files_per_task: int = Field(3, description="Upper bound of files an agent may modify in a task.")
    max_diff_bytes: int = Field(4096, description="Maximum diff size before the task is rejected.")
    planner_retry_limit: int = Field(3, description="How many times to ask the planner to rescope a task.")


class StorageConfig(BaseModel):
    """Describe persistence settings for orchestrator state."""

    kind: str = Field("sqlite", description="Storage backend identifier.")
    path: Path = Field(Path(".drane/state.sqlite"), description="Path to the SQLite database file.")

    @model_validator(mode="after")
    def _validate_kind(self) -> "StorageConfig":
        if self.kind != "sqlite":
            raise ValueError("Only the 'sqlite' storage backend is supported at this time.")
        return self

    def resolved_path(self, project_root: Path) -> Path:
        """Resolve the configured path relative to the project root."""
        db_path = self.path
        if not db_path.is_absolute():
            db_path = project_root / db_path
        return db_path.resolve()


class DraneConfig(BaseModel):
    """Top-level configuration for the Drane orchestrator."""

    project_root: Path = Field(default_factory=lambda: Path.cwd())
    state_dir: Path = Field(Path(".drane"), description="Directory used for state and run artifacts.")
    primary_model: str = Field(..., description="Name of the default model used for implementation tasks.")
    models: list[ModelConfig] = Field(default_factory=list, description="Catalog of available models.")
    storage: StorageConfig = Field(default_factory=StorageConfig)
    limits: LimitsConfig = Field(default_factory=LimitsConfig)

    @model_validator(mode="after")
    def _ensure_primary_model_exists(self) -> "DraneConfig":
        if self.models and self.primary_model:
            if not any(model.name == self.primary_model for model in self.models):
                raise ValueError(
                    f"Primary model '{self.primary_model}' is not defined in the model catalog."
                )
        return self

    def resolved_project_root(self, config_path: Path | None = None) -> Path:
        """Resolve the project root using the location of the config file if needed."""
        if self.project_root.is_absolute():
            return self.project_root
        if config_path is None:
            return (Path.cwd() / self.project_root).resolve()
        return (config_path.parent / self.project_root).resolve()

    def resolved_state_dir(self, config_path: Path | None = None) -> Path:
        """Resolve the state directory relative to the project root."""
        project_root = self.resolved_project_root(config_path)
        state_dir = self.state_dir
        if not state_dir.is_absolute():
            state_dir = project_root / state_dir
        return state_dir.resolve()

    def resolved_storage_path(self, config_path: Path | None = None) -> Path:
        """Resolve the storage path respecting the resolved project root."""
        project_root = self.resolved_project_root(config_path)
        return self.storage.resolved_path(project_root)

    def as_dict(self) -> dict:
        """Return the configuration as a plain dictionary."""
        return _model_dump(self)

    def json(self) -> str:
        """Render the configuration as formatted JSON."""
        data = self.as_dict()
        return json.dumps(data, indent=2, sort_keys=True, default=str)


def find_config(start_path: Path | None = None, filenames: Iterable[str] = CONFIG_FILENAMES) -> Path:
    """Search upwards from *start_path* for a configuration file."""
    if start_path is None:
        start_path = Path.cwd()
    start_path = start_path.resolve()

    for directory in [start_path, *start_path.parents]:
        for name in filenames:
            candidate = directory / name
            if candidate.is_file():
                return candidate
    raise ConfigError("No Drane configuration file found. Create drane.yaml to proceed.")


def load_config_from_path(config_path: Path) -> DraneConfig:
    """Read and validate configuration from *config_path*."""
    if not config_path.is_file():
        raise ConfigError(f"Configuration file not found: {config_path}")

    try:
        raw_data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:  # pragma: no cover - depends on PyYAML internals
        raise ConfigError(f"Invalid YAML in configuration file {config_path}") from exc

    config = _model_validate(DraneConfig, raw_data)
    if not isinstance(config, DraneConfig):  # pragma: no cover - defensive
        raise ConfigError("Failed to parse configuration file.")
    return config


def load_runtime_config(explicit_path: Optional[Path] = None) -> tuple[DraneConfig, Path]:
    """Resolve and load the Drane configuration, returning both the config and source path."""
    path = explicit_path
    if path is None:
        path = find_config(Path.cwd())
    else:
        path = path.expanduser().resolve()
    config = load_config_from_path(path)
    return config, path
