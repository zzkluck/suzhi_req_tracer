"""Simplified CSV normalization for early manual requirement import.

TOP/HLR/LLR accept an ``ID,Content`` table (UTF-8, BOM optional, RFC 4180,
LF or CRLF).  Any subset of the four roles may be provided.  Simplified rows
are normalized into the legacy nine-column DOORS snapshot shape expected by
the frozen engine/hierarchy readers; omitted roles become canonical
header-only snapshots, never invented requirement rows.

Links are not guessed: when provided they must already be ``doors-trace-links-v1``
with at least SourceID,TargetID,Relation.  When omitted, an empty links table
is synthesized and no trace-link edges are created.
"""

from __future__ import annotations

import csv
import io
from typing import Any, Dict, List, Mapping, Tuple

from .errors import IngestionError

BOM = b"\xef\xbb\xbf"
CANONICAL_ROLES = ("top", "high", "low", "links")
SIMPLIFIED_ROLES = ("top", "high", "low")
SNAPSHOT_HEADER = (
    "ID", "Title", "Text", "Module", "Module Version", "Absolute Number",
    "Object ID", "Status", "Modified",
)
LINK_HEADER = ("SourceID", "TargetID", "Relation")


def canonical_empty_files() -> Dict[str, bytes]:
    """Return canonical header-only snapshots for all four requirement roles.

    @satisfies TW-LLR-056
    """

    snap = BOM + (",".join(SNAPSHOT_HEADER) + "\r\n").encode("utf-8")
    links = BOM + (",".join(LINK_HEADER) + "\r\n").encode("utf-8")
    return {"top": snap, "high": snap, "low": snap, "links": links}


def _error(role: str, reason: str, *, row: int | None = None, column: str | None = None, code: str = "INVALID_SIMPLIFIED_CSV", **extra: Any) -> IngestionError:
    details: Dict[str, Any] = {"role": role, "reason": reason}
    if row is not None:
        details["row"] = row
    if column is not None:
        details["column"] = column
    details.update(extra)
    return IngestionError(code, f"{role} requirements CSV is invalid: {reason}", details)


def _decode_simplified(raw: bytes, role: str) -> List[Tuple[str, str, int]]:
    """Decode one simplified ``ID,Content`` role into trimmed records.

    @satisfies TW-LLR-051
    @satisfies TW-LLR-052
    """

    if raw.startswith(BOM):
        raw = raw[len(BOM):]
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise _error(role, "invalid UTF-8", row=1, column="header") from None
    if "\x00" in text:
        nul_line = text.count("\n", 0, text.index("\x00")) + 1
        raise _error(role, "NUL is not allowed", row=nul_line, column="raw")
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        rows = list(reader)
    except csv.Error as exc:
        raise _error(role, f"malformed CSV: {exc}", row=max(1, reader.line_num), column="raw") from None
    # Ignore blank records before/after the table (common with spreadsheet exports).
    nonblank = [(index, row) for index, row in enumerate(rows, start=1) if row and any(cell.strip() for cell in row)]
    if not nonblank:
        raise _error(role, "file is empty; expected header ID,Content", row=1, column="header")
    header_index, header = nonblank[0]
    normalized_header = [cell.replace("\ufeff", "").strip().lower() for cell in header]
    lookup: Dict[str, int] = {}
    for i, name in enumerate(normalized_header):
        if name and name not in lookup:
            lookup[name] = i
    id_index = lookup.get("id")
    content_index = lookup.get("content")
    missing_cols = [name for name, idx in (("ID", id_index), ("Content", content_index)) if idx is None]
    if missing_cols:
        raise _error(
            role,
            "header must contain ID and Content columns (simplified format)",
            row=header_index, column="header", missingColumns=missing_cols,
        )
    assert id_index is not None and content_index is not None
    records: List[Tuple[str, str, int]] = []
    seen: Dict[str, int] = {}
    for record_no, row in nonblank[1:]:
        needed = max(id_index, content_index) + 1
        if len(row) < needed:
            raise _error(role, f"record {record_no} has too few fields for ID,Content", row=record_no, column="Content")
        rid = row[id_index].strip()
        content = row[content_index].strip()
        if not rid:
            raise _error(role, "ID must be non-empty", row=record_no, column="ID")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in rid):
            raise _error(role, "ID contains control characters", row=record_no, column="ID")
        if not content:
            raise _error(role, "Content must be non-empty", row=record_no, column="Content")
        if rid in seen:
            raise IngestionError(
                "DUPLICATE_REQUIREMENT_ID",
                f"duplicate requirement ID in {role} at row {record_no} (first at row {seen[rid]})",
                {"role": role, "row": record_no, "column": "ID", "firstRow": seen[rid], "requirementId": rid},
            )
        seen[rid] = record_no
        records.append((rid, content, record_no))
    return records


def _simplified_header(raw: bytes) -> bool:
    """Detect a simplified ID,Content header without accepting malformed bytes.

    @satisfies TW-LLR-051
    """

    if raw.startswith(BOM):
        raw = raw[len(BOM):]
    try:
        first_line = raw.split(b"\n", 1)[0].rstrip(b"\r").decode("utf-8", "strict")
    except UnicodeDecodeError:
        return False
    try:
        cells = next(csv.reader([first_line], strict=True))
    except (csv.Error, StopIteration):
        return False
    lowered = {cell.replace("\ufeff", "").strip().lower() for cell in cells}
    return "id" in lowered and "content" in lowered


def _canonical_snapshot(role: str, records: List[Tuple[str, str, int]]) -> bytes:
    """Render simplified records as a canonical nine-column DOORS snapshot.

    @satisfies TW-LLR-053
    """

    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(SNAPSHOT_HEADER)
    module = f"/SimplifiedImport/{role.upper()}"
    for index, (rid, content, _row) in enumerate(records, start=1):
        first_line = next((line.strip() for line in content.splitlines() if line.strip()), content[:160])
        title = first_line[:160]
        writer.writerow((
            rid, title, content, module, "simplified-1", str(index),
            f"SIM-{role.upper()}-{index:06d}", "Imported", "-1",
        ))
    return BOM + buf.getvalue().encode("utf-8")


def normalize_requirement_inputs(files: Mapping[str, bytes]) -> Dict[str, Any]:
    """Return canonical four-role bytes plus format metadata.

    Legacy nine-column snapshots and three-column trace-link files pass through
    byte-for-byte.  Simplified ID,Content rows in TOP/HLR/LLR are converted;
    omitted roles receive canonical header-only placeholders.

    @satisfies TW-LLR-051
    @satisfies TW-LLR-056
    """

    if not isinstance(files, Mapping):
        raise IngestionError("INVALID_ARGUMENT", "requirement files must be a mapping of role -> bytes")
    unknown = [role for role in files.keys() if role not in CANONICAL_ROLES]
    if unknown:
        raise IngestionError(
            "REQUIREMENTS_UNKNOWN_ROLE", "unknown requirement snapshot role(s)", {"roles": [str(role) for role in unknown]}
        )
    provided = [role for role in CANONICAL_ROLES if role in files]
    if not provided:
        raise IngestionError(
            "REQUIREMENTS_EMPTY_INPUT",
            "at least one requirement file is required: top, high, low or links",
            {"roles": []},
        )
    raw_by_role: Dict[str, bytes] = {}
    for role in provided:
        value = files[role]
        if not isinstance(value, (bytes, bytearray, memoryview)):
            raise IngestionError(
                "INVALID_REQUIREMENTS_INPUT", f"{role} requirements content must be raw bytes", {"role": role}
            )
        raw_by_role[role] = bytes(value)

    canonical = canonical_empty_files()
    formats: Dict[str, str] = {role: "omitted" for role in CANONICAL_ROLES}
    for role in provided:
        raw = raw_by_role[role]
        if role in SIMPLIFIED_ROLES and _simplified_header(raw):
            records = _decode_simplified(raw, role)
            canonical[role] = _canonical_snapshot(role, records)
            formats[role] = "simplified"
        else:
            canonical[role] = raw
            formats[role] = "doors" if role in SIMPLIFIED_ROLES else "trace-links"
    return {
        "files": canonical,
        "formats": formats,
        "original": raw_by_role,
        "providedRoles": provided,
        "omittedRoles": [role for role in CANONICAL_ROLES if role not in raw_by_role],
    }
