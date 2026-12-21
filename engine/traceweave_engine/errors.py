"""Exception types used by the TraceWeave engine."""

from __future__ import annotations


class TraceWeaveError(Exception):
    """Base class for errors that should be shown to a CLI user without a traceback."""

    exit_code = 2


class ConfigError(TraceWeaveError):
    """Invalid CLI arguments, config file, or workspace layout."""


class InputError(TraceWeaveError):
    """A required input file could not be read."""


class ModelError(TraceWeaveError):
    """A serialized trace model is missing, unreadable, or malformed."""
