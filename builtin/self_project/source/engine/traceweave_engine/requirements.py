"""Read-only requirement adapters.

Two local formats are supported:

* DOORS CSV snapshots (``*.doors.csv``) -- RFC 4180, UTF-8 with optional BOM.
  The engine only reads exported snapshots; it never writes back to DOORS and
  never opens a network connection.
* Markdown requirement documents (``requirements/**/*.md``) -- every heading
  that contains a requirement ID opens one LLR; deeper sub-headings belong to
  that requirement's body; headings inside fenced code blocks are ignored.

Both adapters share the same requirement dataclass, stable ordering and the
"keep the first, report the duplicate" policy.  The duplicate policy across
files is enforced by the builder.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .models import DoorsReadResult, IssueDraft, Requirement

# Normalized header key -> canonical column name.
DOORS_COLUMNS = {
    "id": "id",
    "title": "title",
    "text": "text",
    "module": "module",
    "moduleversion": "moduleVersion",
    "absolutenumber": "absoluteNumber",
    "objectid": "objectId",
    "status": "status",
    "modified": "modified",
}

OPTIONAL_DOORS_COLUMNS = (
    "title",
    "text",
    "module",
    "moduleVersion",
    "absoluteNumber",
    "objectId",
    "status",
    "modified",
)

_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def sha256_bytes(raw: bytes) -> str:
    """Lower-case hex SHA-256 of the exact original file bytes (BOM included)."""
    return hashlib.sha256(raw).hexdigest()


def _normalize_header(name: str) -> str:
    return re.sub(r"[\s_-]+", "", name.replace("\ufeff", "").strip().lower())


def _clean_cell(value: Optional[str]) -> str:
    """Trim transport whitespace while preserving inner text and leading zeros."""
    if value is None:
        return ""
    return value.strip()


def _bounded_finder(pattern: re.Pattern[str]) -> re.Pattern[str]:
    """The configured token pattern with identifier boundaries for use in prose/headings."""
    return re.compile(r"(?<![A-Za-z0-9_-])(?:" + pattern.pattern + r")(?![A-Za-z0-9_-])")


def parse_doors_csv(raw: bytes, rel_file: str, id_pattern: re.Pattern[str]) -> DoorsReadResult:
    """Parse one ``*.doors.csv`` byte string into requirements and diagnostics.

    @satisfies TW-LLR-150
    """
    result = DoorsReadResult(sha256=sha256_bytes(raw))
    csv.field_size_limit(10_000_000)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        result.issues.append(
            IssueDraft(
                severity="error",
                code="INPUT_DECODE_ERROR",
                message=f"DOORS snapshot {rel_file} is not valid UTF-8: {exc}",
                file=rel_file,
                line=None,
                origin=10,
            )
        )
        return result

    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    columns: Optional[Dict[str, int]] = None
    id_column: Optional[int] = None
    previous_line = 0
    try:
        for record in reader:
            start_line = previous_line + 1
            previous_line = reader.line_num
            if columns is None:
                if not record or all(not cell.strip() for cell in record):
                    continue  # tolerate blank lines before the header
                columns = {}
                for index, cell in enumerate(record):
                    canonical = DOORS_COLUMNS.get(_normalize_header(cell))
                    if canonical and canonical not in columns:
                        columns[canonical] = index
                if "id" not in columns:
                    result.issues.append(
                        IssueDraft(
                            severity="error",
                            code="MISSING_ID_COLUMN",
                            message=(
                                f"DOORS snapshot {rel_file} has no 'ID' column in its header "
                                f"(line {start_line}); file skipped"
                            ),
                            file=rel_file,
                            line=start_line,
                            origin=11,
                        )
                    )
                    return result
                id_column = columns["id"]
                continue

            if not record or all(not cell.strip() for cell in record):
                continue

            def cell(name: str) -> str:
                index = columns.get(name)
                if index is None or index >= len(record):
                    return ""
                return _clean_cell(record[index])

            raw_id = record[id_column] if id_column is not None and id_column < len(record) else ""
            requirement_id = _clean_cell(raw_id)
            if not requirement_id:
                result.issues.append(
                    IssueDraft(
                        severity="warning",
                        code="MISSING_REQUIREMENT_ID",
                        message=f"DOORS snapshot row at {rel_file}:{start_line} has no ID; row skipped",
                        file=rel_file,
                        line=start_line,
                        origin=20,
                    )
                )
                continue
            if not id_pattern.fullmatch(requirement_id):
                # The snapshot is authoritative: an ID outside the configured
                # pattern is still imported, so a link to it is not misreported
                # as an orphan.  The warning makes the mismatch visible.
                result.issues.append(
                    IssueDraft(
                        severity="warning",
                        code="NONCONFORMING_REQUIREMENT_ID",
                        message=(
                            f"Requirement ID {requirement_id!r} at {rel_file}:{start_line} does not match "
                            f"the configured ID pattern {id_pattern.pattern!r}; imported as written"
                        ),
                        file=rel_file,
                        line=start_line,
                        requirement_id=requirement_id,
                        origin=25,
                    )
                )

            source = {
                "kind": "doors",
                "module": cell("module"),
                "moduleVersion": cell("moduleVersion"),
                "absoluteNumber": cell("absoluteNumber"),
                "objectId": cell("objectId"),
                "status": cell("status"),
                "modified": cell("modified"),
                "file": rel_file,
                "row": start_line,
            }
            result.requirements.append(
                Requirement(
                    id=requirement_id,
                    title=cell("title"),
                    text=cell("text"),
                    source=source,
                )
            )
    except csv.Error as exc:
        result.issues.append(
            IssueDraft(
                severity="error",
                code="INVALID_CSV",
                message=f"DOORS snapshot {rel_file} is malformed CSV near line {reader.line_num}: {exc}; rows after this point were not imported",
                file=rel_file,
                line=reader.line_num or None,
                origin=12,
            )
        )
        return result

    if columns is None:
        result.issues.append(
            IssueDraft(
                severity="error",
                code="MISSING_ID_COLUMN",
                message=f"DOORS snapshot {rel_file} is empty or has no header row; file skipped",
                file=rel_file,
                line=None,
                origin=11,
            )
        )
        return result

    # Snapshot-level module metadata: first non-empty value in source order.
    for requirement in result.requirements:
        if not result.module and requirement.source.get("module"):
            result.module = str(requirement.source["module"])
        if not result.module_version and requirement.source.get("moduleVersion"):
            result.module_version = str(requirement.source["moduleVersion"])
        if result.module and result.module_version:
            break
    return result


# ---------------------------------------------------------------------------
# Markdown adapter
# ---------------------------------------------------------------------------

_ATX_HEADING = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
_OPEN_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_CLOSING_BACKTICKS = re.compile(r"`+")


def _heading_text(raw_line: str) -> Optional[Tuple[int, str]]:
    """Return ``(level, text)`` for an ATX heading outside a code fence, else None."""
    match = _ATX_HEADING.match(raw_line)
    if not match:
        return None
    level = len(match.group(1))
    text = (match.group(2) or "").strip()
    # Optional closing sequence of '#' preceded by whitespace (CommonMark ATX).
    text = re.sub(r"[ \t]+#+[ \t]*$", "", text).strip()
    if text and set(text) == {"#"}:
        text = ""
    return level, text


def _strip_id_from_title(text: str, spans: List[Tuple[int, int]]) -> str:
    """Remove matched IDs and decorative separators around them from a heading."""
    pieces: List[str] = []
    cursor = 0
    for start, end in spans:
        pieces.append(text[cursor:start])
        cursor = end
    pieces.append(text[cursor:])
    title = "".join(pieces)
    # Drop common decoration around IDs: brackets, backticks, emphasis, list-like separators.
    title = re.sub(r"[`*_~]+", " ", title)
    title = title.strip()
    title = re.sub(r"^[\[\](){}<>:：\-–—.,，;；/|]+\s*", "", title)
    title = re.sub(r"\s*[\[\](){}<>:：\-–—.,，;；/|]+$", "", title)
    title = re.sub(r"\s+", " ", title).strip()
    if not title:
        return re.sub(r"\s+", " ", " ".join(part.strip() for part in pieces if part.strip())).strip() or "Untitled requirement"
    return title


def parse_markdown_requirements(raw: bytes, rel_file: str, id_pattern: re.Pattern[str]) -> Tuple[List[Requirement], List[IssueDraft]]:
    """Parse one ``requirements/**/*.md`` document into requirements.

    Only ATX headings (``#``..``######``) outside fenced code blocks are candidates.
    Every ID match inside such a heading yields one LLR.  The requirement body is
    the text up to the next heading whose level is less than or equal to the LLR
    heading's level; deeper headings (including fenced blocks inside the body) are
    kept verbatim as part of the body.

    @satisfies TW-LLR-150
    """
    issues: List[IssueDraft] = []
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        issues.append(
            IssueDraft(
                severity="error",
                code="INPUT_DECODE_ERROR",
                message=f"Markdown document {rel_file} is not valid UTF-8: {exc}; file skipped",
                file=rel_file,
                origin=30,
            )
        )
        return [], issues

    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")

    # First pass: classify every line as heading / code-fence / content.
    headings: List[Tuple[int, int, str]] = []  # (line_number, level, text)
    in_fence = False
    fence_char = ""
    fence_len = 0
    for index, raw_line in enumerate(lines, start=1):
        if not in_fence:
            opener = _OPEN_FENCE.match(raw_line)
            if opener:
                marker = opener.group(1)
                info = opener.group(2)
                # A backtick fence's info string may not contain a backtick.
                if marker[0] == "`" and "`" in info:
                    pass  # not a fence opener; treat as ordinary content
                else:
                    in_fence = True
                    fence_char = marker[0]
                    fence_len = len(marker)
                    continue
            heading = _heading_text(raw_line)
            if heading is not None:
                headings.append((index, heading[0], heading[1]))
        else:
            candidate = raw_line.strip()
            if (
                candidate
                and set(candidate) == {fence_char}
                and len(candidate) >= fence_len
                and len(raw_line) - len(raw_line.lstrip(" ")) <= 3
            ):
                in_fence = False
                fence_char = ""
                fence_len = 0

    finder = _bounded_finder(id_pattern)
    requirement_headings = []  # list of (line_no, level, heading_text, matches)
    for line_no, level, heading_text in headings:
        matches = list(finder.finditer(heading_text))
        if not matches:
            continue
        requirement_headings.append((line_no, level, heading_text, matches))

    requirements: List[Requirement] = []
    for ordinal, (line_no, level, heading_text, matches) in enumerate(requirement_headings):
        # The body ends at the next heading (whether or not it contains an ID)
        # whose level is <= this heading's level.  Deeper headings are body.
        end_line = len(lines) + 1
        for next_line, next_level, _next_text in headings:
            if next_line > line_no and next_level <= level:
                end_line = next_line
                break
        body_lines = lines[line_no:end_line - 1]  # lines after the heading, up to the boundary
        # Trim leading/trailing blank lines while preserving internal structure.
        while body_lines and not body_lines[0].strip():
            body_lines.pop(0)
        while body_lines and not body_lines[-1].strip():
            body_lines.pop()
        body_text = "\n".join(body_lines)
        spans = [match.span() for match in matches]
        title = _strip_id_from_title(heading_text, spans)
        seen_in_heading: List[str] = []
        for match in matches:
            requirement_id = match.group(0)
            if requirement_id in seen_in_heading:
                issues.append(
                    IssueDraft(
                        severity="warning",
                        code="DUPLICATE_REQUIREMENT_ID",
                        message=(
                            f"Requirement ID {requirement_id} repeats inside heading {rel_file}:{line_no}; "
                            "only its first occurrence is kept"
                        ),
                        file=rel_file,
                        line=line_no,
                        requirement_id=requirement_id,
                        origin=32,
                    )
                )
                continue
            seen_in_heading.append(requirement_id)
            source = {
                "kind": "markdown",
                "module": "",
                "moduleVersion": "",
                "absoluteNumber": "",
                "objectId": "",
                "status": "",
                "modified": "",
                "file": rel_file,
                "row": line_no,
            }
            requirements.append(Requirement(id=requirement_id, title=title, text=body_text, source=source))
    return requirements, issues


def parse_doors_csv_file(path: Path, rel_file: str, id_pattern: re.Pattern[str]) -> DoorsReadResult:
    """Convenience file wrapper used by tests and small tools."""
    raw = path.read_bytes()
    return parse_doors_csv(raw, rel_file, id_pattern)


def parse_markdown_file(path: Path, rel_file: str, id_pattern: re.Pattern[str]) -> Tuple[List[Requirement], List[IssueDraft]]:
    raw = path.read_bytes()
    return parse_markdown_requirements(raw, rel_file, id_pattern)
