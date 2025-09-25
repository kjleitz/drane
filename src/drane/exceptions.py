"""Custom exception hierarchy for Drane."""

from __future__ import annotations


class DraneError(Exception):
    """Base exception for all Drane-specific errors."""


class ConfigError(DraneError):
    """Raised when configuration loading or validation fails."""


class PersistenceError(DraneError):
    """Raised when the persistence layer encounters an unrecoverable error."""


class AgentInvocationError(DraneError):
    """Raised when invoking an external coding agent fails."""


class TestFailureError(DraneError):
    """Raised when automated validation fails irrecoverably."""
