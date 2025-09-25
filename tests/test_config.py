"""Tests for configuration loading and resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from drane.config import CONFIG_FILENAMES, DraneConfig, find_config, load_runtime_config
from drane.exceptions import ConfigError


def create_config(tmp_path: Path) -> Path:
    config_path = tmp_path / CONFIG_FILENAMES[0]
    config_path.write_text(
        """
primary_model: tiny-dev
project_root: .
state_dir: .drane
models:
  - name: tiny-dev
    provider: ollama
    model: tiny-dev
"""
    )
    return config_path


def test_find_config_searches_upwards(tmp_path: Path) -> None:
    config_path = create_config(tmp_path)
    nested = tmp_path / "nested" / "deeper"
    nested.mkdir(parents=True)

    found = find_config(nested)
    assert found == config_path


def test_load_runtime_config_returns_config_and_path(tmp_path: Path) -> None:
    config_path = create_config(tmp_path)
    config, path = load_runtime_config(config_path)

    assert path == config_path
    assert isinstance(config, DraneConfig)
    assert config.primary_model == "tiny-dev"
    assert config.resolved_state_dir(config_path).is_absolute()


def test_load_runtime_config_errors_when_missing(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        load_runtime_config(tmp_path / "missing.yaml")
