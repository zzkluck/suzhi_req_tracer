"""Structured errors surfaced by the importer CLI as one JSON line on stderr."""

from __future__ import annotations

from typing import Any, Dict, Optional


class TraceWeaveImportError(Exception):
    """An expected, user-actionable import failure.

    ``code`` is a stable upper-snake-case token; ``message`` is a short human
    explanation; ``details`` holds optional structured context.  The CLI maps
    every instance to a non-zero exit and never prints a Python traceback.
    """

    def __init__(self, code: str, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
            }
        }
