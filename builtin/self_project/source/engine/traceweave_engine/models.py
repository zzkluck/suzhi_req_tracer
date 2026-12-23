"""Small internal data types shared by the adapters, scanner and builder."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class Requirement:
    """One requirement imported read-only from a snapshot or Markdown document."""

    id: str
    title: str
    text: str
    source: Dict[str, Any]


@dataclass(frozen=True)
class IssueDraft:
    """An issue before the builder assigns its stable ``ISSUE-NNNN`` id.

    ``origin`` and ``sequence`` are internal ordering hints (never serialized):
    issues are emitted in source-file, line, origin, insertion order.
    """

    severity: str
    code: str
    message: str
    file: Optional[str] = None
    line: Optional[int] = None
    requirement_id: Optional[str] = None
    origin: int = 0


@dataclass
class DoorsReadResult:
    requirements: List[Requirement] = field(default_factory=list)
    issues: List[IssueDraft] = field(default_factory=list)
    module: str = ""
    module_version: str = ""
    sha256: str = ""


def coverage_percentage(covered: int, total: int) -> float:
    """Coverage percentage rounded half-up to one decimal; 0.0 when there are no requirements.

    @satisfies TW-LLR-153
    """
    if total <= 0:
        return 0.0
    value = (Decimal(covered) * Decimal(100) / Decimal(total)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return float(value)
