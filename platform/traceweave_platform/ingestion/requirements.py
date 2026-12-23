"""Validate three-level DOORS requirement snapshots (raw bytes, read-only).

Structural validation reuses the frozen ``tw_hierarchy.csvio`` validators:

* ``top`` / ``high``: strict ``doors-csv-v1`` nine-column snapshots
  (UTF-8 BOM, CRLF, exact header, value rules, unique IDs);
* ``low``: nine-column DOORS LLR snapshots as consumed by the frozen engine.
  The historical R4 LLR snapshot uses display values for Module/Modified, so
  the low-level check enforces the nine-column layout and unique non-empty IDs
  without the newer strict TOP/HLR value rules;
* ``links``: ``doors-trace-links-v1`` with required
  ``SourceID,TargetID,Relation`` columns (BOM optional, CRLF).

Validation only proves structural importability.  It does NOT approve or
verify any requirement, and it does not close semantic link diagnostics:
unknown endpoints / same-level links remain row-level ``hierarchy.issues`` in
the built extended model, exactly as the frozen hierarchy module defines.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from . import _frozen  # noqa: F401
from .errors import IngestionError, fail
from .simplified import normalize_requirement_inputs

from tw_hierarchy.csvio import (  # type: ignore  # noqa: E402
    BOM,
    SNAPSHOT_HEADER,
    CsvContractError,
    parse_doors_snapshot,
    parse_rfc4180_crlf,
    parse_trace_links,
)

REQUIRED_ROLES: Tuple[str, ...] = ("top", "high", "low", "links")
TWO_LEVEL_ROLES: Tuple[str, ...] = ("top", "high", "low")

_ROW_RE = re.compile(r"(?:record|row)\s+(\d+)", re.IGNORECASE)
_REGEX_META = set("\\.^$*+?{}[]|()")
_TRAILING_DIGITS_RE = re.compile(r"^(.*?)(\d+)$", re.DOTALL)


def _literal(text: str) -> str:
    return "".join("\\" + ch if ch in _REGEX_META else ch for ch in text)


def _derive_with_warnings(ids: Iterable[str]) -> Tuple[str, List[str]]:
    """Derive a safe regex from actual low-level IDs (never from naming conventions).

    Each ID is turned into its literal prefix + ``\\d+`` for its trailing digit
    run.  All IDs sharing one template give that single template; differing
    templates become an alternation of the observed families.  IDs without a
    usable numeric suffix fall back to escaped literals so the pattern cannot
    accidentally match unrelated comment tokens.

    @satisfies TW-LLR-055
    """

    identifier_list = [str(value) for value in ids]
    if not identifier_list:
        raise fail("EMPTY_REQUIREMENTS", "the low-level requirements snapshot contains no IDs", role="low")
    templates: List[str] = []
    literal_fallback = False
    for identifier in identifier_list:
        match = _TRAILING_DIGITS_RE.match(identifier)
        if match is not None and match.group(1):
            template = _literal(match.group(1)) + r"\d+"
        else:
            template = _literal(identifier)
            literal_fallback = True
        if template not in templates:
            templates.append(template)
    if len(templates) == 1:
        pattern = templates[0]
        warnings: List[str] = []
        if literal_fallback:
            warnings.append("id-pattern-literal-fallback")
    else:
        pattern = "(?:" + "|".join(templates) + ")"
        warnings = ["id-pattern-alternation"]
        if literal_fallback:
            warnings.append("id-pattern-literal-fallback")
    try:
        compiled = re.compile(pattern)
    except re.error as exc:  # defensive: _literal should always be valid
        raise fail("INVALID_ID_PATTERN", "could not derive a valid requirement ID pattern", reason=exc.msg) from None
    for identifier in identifier_list:
        if compiled.fullmatch(identifier) is None:
            raise fail("INVALID_ID_PATTERN", "derived requirement ID pattern does not cover an imported ID")
    return pattern, warnings


def derive_id_pattern(requirement_ids: Iterable[str]) -> str:
    """Public helper: return a regex that matches the supplied low-level IDs.

    Example: ``["ACME-SRS-001", "ACME-SRS-002"]`` -> ``"ACME-SRS-\\d+"``.

    @satisfies TW-LLR-055
    """

    pattern, _warnings = _derive_with_warnings(requirement_ids)
    return pattern


def _csv_error(code: str, role: str, reason: str, row: Optional[int] = None, column: Optional[Any] = None, **extra: Any) -> IngestionError:
    details: Dict[str, Any] = {"role": role, "reason": reason}
    if row is not None:
        details["row"] = row
    if column is not None:
        details["column"] = column
    for key, value in extra.items():
        if value is not None:
            details[key] = value
    return IngestionError(code, f"{role} requirements CSV is invalid: {reason}", details)


def _validate_strict_snapshot(raw: bytes, role: str, level: str) -> List[Tuple[str, int]]:
    """Validate legacy strict nine-column TOP/HLR snapshots via the frozen parser.

    @satisfies TW-LLR-054
    """

    code = "INVALID_TOP_CSV" if role == "top" else "INVALID_HIGH_CSV"
    display = f"{role}.doors.csv"
    try:
        parsed = parse_doors_snapshot(raw, display, level=level, allow_empty=True)
    except CsvContractError as exc:
        reason = str(exc)
        # Strip the internal label prefix for a readable, value-free reason.
        reason = reason.replace(f"{level} snapshot {display}: ", "")
        row_match = _ROW_RE.search(reason)
        row = int(row_match.group(1)) if row_match else (1 if "header" in reason.lower() or "BOM" in reason or "empty" in reason.lower() else None)
        column: Optional[Any] = None
        if "header" in reason.lower() or "BOM" in reason:
            column = "header"
        elif "final record must end with CRLF" in reason:
            column = "final-record"
        raise _csv_error(code, role, reason, row=row, column=column) from None
    return [(str(item["id"]), int(item["source"]["row"])) for item in parsed["requirements"]]


def _validate_low(raw: bytes) -> List[Tuple[str, int]]:
    """Nine-column DOORS LLR snapshot with the relaxed legacy value rules.

    @satisfies TW-LLR-054
    """

    role = "low"
    code = "INVALID_LOW_CSV"
    if not raw.startswith(BOM):
        raise _csv_error(code, role, "missing UTF-8 BOM (EF BB BF)", row=1, column="header")
    body = raw[len(BOM):]
    try:
        text = body.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise _csv_error(code, role, "invalid UTF-8", row=1, column="header") from None
    if "\x00" in text:
        raise _csv_error(code, role, "NUL is not allowed", row=None)
    if text == "":
        raise fail("EMPTY_REQUIREMENTS", "the low-level requirements snapshot is empty", role="low")
    header_line = ",".join(SNAPSHOT_HEADER) + "\r\n"
    if not text.endswith("\r\n"):
        raise _csv_error(code, role, "final record must end with CRLF", column="final-record")
    if not text.startswith(header_line):
        first = text.split("\r\n", 1)[0]
        fields = first.split(",") if first else []
        if tuple(fields) != SNAPSHOT_HEADER:
            raise _csv_error(
                code,
                role,
                "header must be the unquoted nine doors-csv-v1 columns followed by CRLF",
                row=1,
                column="header",
                expected=len(SNAPSHOT_HEADER),
                actual=len(fields),
            )
        raise _csv_error(code, role, "header line must end with CRLF", row=1, column="header")
    try:
        rows = parse_rfc4180_crlf(text, f"LLR snapshot {role}.doors.csv")
    except CsvContractError as exc:
        reason = str(exc)
        prefix = f"LLR snapshot {role}.doors.csv: "
        if reason.startswith(prefix):
            reason = reason[len(prefix):]
        row_match = _ROW_RE.search(reason)
        row = int(row_match.group(1)) if row_match else None
        raise _csv_error(code, role, reason, row=row) from None
    if not rows or tuple(rows[0]) != SNAPSHOT_HEADER:
        raise _csv_error(code, role, "header does not match doors-csv-v1 columns", row=1, column="header")
    data_rows = rows[1:]
    if not data_rows:
        return []
    seen: Dict[str, int] = {}
    result: List[Tuple[str, int]] = []
    for record_no, row in enumerate(data_rows, start=2):
        if len(row) != len(SNAPSHOT_HEADER):
            raise _csv_error(
                code, role, f"record {record_no} has {len(row)} fields; expected 9", row=record_no, expected=9, actual=len(row)
            )
        rid = row[0]
        if not rid or rid != rid.strip():
            raise _csv_error(code, role, "ID must be non-empty without surrounding whitespace", row=record_no, column="ID")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in rid):
            raise _csv_error(code, role, "ID contains control characters", row=record_no, column="ID")
        if rid in seen:
            raise IngestionError(
                "DUPLICATE_REQUIREMENT_ID",
                f"duplicate requirement ID in low snapshot at row {record_no} (first at row {seen[rid]})",
                {"role": role, "row": record_no, "column": "ID", "firstRow": seen[rid], "requirementId": rid},
            )
        seen[rid] = record_no
        result.append((rid, record_no))
    return result


def _validate_links(raw: bytes) -> int:
    """Validate legacy ``doors-trace-links-v1`` bytes through the frozen parser.

    @satisfies TW-LLR-054
    """

    role = "links"
    code = "INVALID_LINKS_CSV"
    display = "links.doors.csv"
    try:
        parsed = parse_trace_links(raw, display)
    except CsvContractError as exc:
        reason = str(exc)
        prefix = f"links CSV {display}: "
        if reason.startswith(prefix):
            reason = reason[len(prefix):]
        row_match = _ROW_RE.search(reason)
        header_problem = any(
            token in reason.lower()
            for token in ("header", "missing required column", "empty", "bom", "final record", "invalid utf-8", "nul")
        )
        row = int(row_match.group(1)) if row_match else (1 if header_problem else None)
        column: Optional[Any] = "header" if header_problem else None
        extra: Dict[str, Any] = {}
        missing_match = re.search(r"missing required column\(s\):\s*(.+)$", reason)
        if missing_match:
            missing = [part.strip() for part in missing_match.group(1).split(",") if part.strip()]
            extra["missingColumns"] = missing
            if missing:
                column = missing[0]
        raise _csv_error(code, role, reason, row=row, column=column, **extra) from None
    return len(parsed["records"])


def validate_requirements(files: Mapping[str, bytes]) -> Dict[str, Any]:
    """Validate raw requirement snapshot bytes for roles ``top/high/low/links``.

    ``files`` maps each role to the exact original file bytes (BOM/CRLF kept).
    Returns ``{"counts": {"top","high","low","links"}, "warnings": [...],
    "idPattern": "<derived regex>", "idPatternSource": "derived"}``.

    Invalid input raises :class:`IngestionError` with ``role`` and, where
    applicable, ``row`` (1-based CSV record, header=1) / ``column`` in
    ``details``.  Messages never echo raw CSV cell values.  Success proves
    only structural importability; it is not approval or verification.

    @satisfies TW-LLR-052
    @satisfies TW-LLR-055
    @satisfies TW-LLR-056
    """

    # Simplified early import: any subset of roles, and TOP/HLR/LLR may use a
    # two-column ID,Content table.  Canonical legacy bytes pass through.
    raw_by_role = normalize_requirement_inputs(files)["files"]

    top_ids = _validate_strict_snapshot(raw_by_role["top"], "top", "TOP")
    high_ids = _validate_strict_snapshot(raw_by_role["high"], "high", "HLR")
    low_ids = _validate_low(raw_by_role["low"])
    links_count = _validate_links(raw_by_role["links"])

    # Cross-layer global uniqueness (within each file already checked above).
    owners: Dict[str, Tuple[str, int]] = {}
    for role, entries in (("low", low_ids), ("top", top_ids), ("high", high_ids)):
        for identifier, row in entries:
            if identifier in owners:
                first_role, first_row = owners[identifier]
                raise IngestionError(
                    "DUPLICATE_REQUIREMENT_ID",
                    f"requirement ID in {role} at row {row} collides with {first_role} row {first_row}; "
                    "requirement IDs must be globally unique across TOP/HLR/LLR",
                    {
                        "role": role,
                        "row": row,
                        "column": "ID",
                        "firstRole": first_role,
                        "firstRow": first_row,
                        "requirementId": identifier,
                    },
                )
            owners[identifier] = (role, row)

    pattern_ids = [identifier for identifier, _row in low_ids]
    if not pattern_ids:
        pattern_ids = [identifier for identifier, _row in (*top_ids, *high_ids)]
    if pattern_ids:
        pattern, warnings = _derive_with_warnings(pattern_ids)
        pattern_source = "derived"
    else:
        # Links-only / header-only snapshots: a regex that matches no identifier.
        pattern, warnings, pattern_source = "(?!)", ["no-requirement-ids"], "empty"
    return {
        "counts": {"top": len(top_ids), "high": len(high_ids), "low": len(low_ids), "links": links_count},
        "warnings": warnings,
        "idPattern": pattern,
        "idPatternSource": pattern_source,
    }
