"""Shared, dependency-free helpers for the optional Google Test traceability domain.

The Google Test domain is an additive extension of the canonical
``traceweave/v1`` model.  It never changes the v1 implementation-annotation
counters (``covered`` / ``gaps`` / ``coveragePct`` ...).  A test result is an
execution observation, not a verification conclusion.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional

# --------------------------------------------------------------------------- formats
HEX40_OR_64 = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
SHA256_PREFIXED = re.compile(r"^sha256:[0-9a-f]{64}$")
ISO_UTC_SECONDS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")
TEMPLATE_KEY = re.compile(r"^twtc_[0-9a-f]{24}$")

OUTCOMES = ("passed", "failed", "skipped", "disabled", "notrun", "error")
REQUIREMENT_STATES = (
    "all_passed",
    "failed",
    "error",
    "incomplete",
    "notrun",
    "no_tests",
    "stale",
)
SEVERITIES = ("info", "warning", "error")

#: Field names that make up the additive test domain at the top level.
TEST_DOMAIN_KEYS = ("tests", "testCases", "testRuns")

MEANING_NOTE = (
    "GTest execution facts only: all_passed means every expected registered instance passed in the selected run; "
    "it is not verification sufficiency, approval or certification."
)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_prefixed(hex_digest: str) -> str:
    return "sha256:" + hex_digest


def is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def safe_relative(value: object) -> bool:
    """True for a non-empty relative POSIX path without '.'/'..'/backslash/NUL/drive prefix."""
    if not isinstance(value, str) or not value:
        return False
    if value.startswith("/") or "\\" in value or "\x00" in value:
        return False
    if re.match(r"^[A-Za-z]:", value):
        return False
    parts = value.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def parse_utc_seconds(value: object) -> Optional[datetime]:
    """Parse an ISO-8601 UTC timestamp ending in Z; return ``None`` when invalid."""
    if not isinstance(value, str) or not ISO_UTC_SECONDS.match(value):
        return None
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00").astimezone(timezone.utc)
    except ValueError:
        return None


def parse_tz_datetime(value: object) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp that MUST carry a timezone; return aware UTC datetime or None."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def issue(code: str, severity: str, message: str, **subject: Any) -> Dict[str, Any]:
    """Build one test-domain diagnostic.  ``subject`` is an optional flat context object."""
    out: Dict[str, Any] = {"code": code, "severity": severity, "message": message}
    if subject:
        out["subject"] = subject
    return out


def has_error(issues: Any) -> bool:
    return isinstance(issues, list) and any(
        isinstance(item, dict) and item.get("severity") == "error" for item in issues
    )
