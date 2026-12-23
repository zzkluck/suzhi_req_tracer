"""Structured, fail-closed errors for the TraceWeave ingestion layer.

Every expected failure is raised as :class:`IngestionError` with a stable
``code``, a short human ``message`` and optional structured ``details``.  The
details never carry CSV cell contents or source text; they only name the
role/file, row/column coordinates and stable reasons.
"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional

# Readable error categories.  Codes are grouped by prefix below and an
# explicit category can always be supplied by the raiser.
CATEGORIES: Dict[str, str] = {
    "input": "invalid-input",
    "source": "invalid-source",
    "cmake": "cmake-configure",
    "requirements": "invalid-requirements",
    "build": "model-build",
    "hierarchy": "hierarchy-overlay",
    "output": "output",
    "timeout": "timeout",
    "internal": "internal",
}

_CATEGORY_PREFIXES = (
    ("CONFIGURE_TIMEOUT", "timeout"),
    ("ENGINE_TIMEOUT", "timeout"),
    ("HIERARCHY_TIMEOUT", "timeout"),
    ("SCAN_TIMEOUT", "timeout"),
    ("CONFIGURE_", "cmake"),
    ("CMAKE_", "cmake"),
    ("FILE_API_", "cmake"),
    ("MULTI_CONFIG_", "cmake"),
    ("UNKNOWN_CONFIG", "cmake"),
    ("PRESET_", "cmake"),
    ("ENGINE_", "build"),
    ("HIERARCHY_", "hierarchy"),
    ("OUTPUT_", "output"),
    ("REQUIREMENTS_", "requirements"),
    ("REQUIREMENT_", "requirements"),
    ("DUPLICATE_REQUIREMENT_ID", "requirements"),
    ("INVALID_TOP_CSV", "requirements"),
    ("INVALID_HIGH_CSV", "requirements"),
    ("INVALID_LOW_CSV", "requirements"),
    ("INVALID_LINKS_CSV", "requirements"),
    ("INVALID_REQUIREMENTS_", "requirements"),
    ("INVALID_LOW_HEADER", "requirements"),
    ("INVALID_CSV_", "requirements"),
    ("INVALID_SIMPLIFIED_", "requirements"),
    ("EMPTY_REQUIREMENTS", "requirements"),
    ("INVALID_ID_PATTERN", "requirements"),
    ("SOURCE_", "source"),
    ("INCLUDED_SOURCE_", "source"),
    ("SCAN_", "input"),
    ("INVALID_ARGUMENT", "input"),
    ("INVALID_GENERATED_AT", "input"),
    ("INVALID_PROJECT_NAME", "input"),
    ("INVALID_BASELINE", "input"),
    ("INTERNAL_ERROR", "internal"),
)


def classify_code(code: str) -> str:
    """Return a readable category token for a stable error code."""

    for prefix, category in _CATEGORY_PREFIXES:
        if code == prefix or code.startswith(prefix):
            return CATEGORIES.get(category, category)
    return "internal"


class IngestionError(Exception):
    """Expected ingestion failure; callers map it to a 4xx/422 response.

    Attributes
    ----------
    code:
        Stable upper-snake-case token (for example ``REQUIREMENTS_WRONG_COLUMNS``).
    message:
        Short, user-readable explanation (never includes raw CSV cells or source).
    details:
        Optional JSON-serialisable structured context (role, row, column, ...).
    category:
        Readable classification derived from ``code`` (``invalid-requirements``,
        ``cmake-configure``, ``model-build``, ``output`` ...).
    """

    def __init__(self, code: str, message: str, details: Optional[Mapping[str, Any]] = None):
        if not isinstance(code, str) or not code:
            code = "INTERNAL_ERROR"
        if details is not None and not isinstance(details, Mapping):
            details = {"value": str(details)}
        super().__init__(str(message))
        self.code: str = code
        self.message: str = str(message)
        self.details: Optional[Dict[str, Any]] = dict(details) if details is not None else None
        self.category: str = classify_code(code)

    def to_dict(self) -> Dict[str, Any]:
        """JSON-safe representation (matches the platform API error envelope)."""

        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "category": self.category,
                "details": self.details,
            }
        }

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"IngestionError(code={self.code!r}, message={self.message!r}, details={self.details!r})"


def fail(code: str, message: str, **details: Any) -> IngestionError:
    """Build an :class:`IngestionError`; empty details become ``None``."""

    return IngestionError(code, message, details or None)
