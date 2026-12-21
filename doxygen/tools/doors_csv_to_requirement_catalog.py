#!/usr/bin/env python3
"""Generate a Doxygen 1.18+ native requirement catalog from a DOORS CSV snapshot.

This program uses only the Python standard library, performs no network access,
and is deterministic: the same CSV bytes produce the same .dox bytes.

The input is an offline, read-only export. This tool does not connect to DOORS.
Output is a build artifact containing Doxygen comment blocks, not source code;
there is no executable declaration in the generated catalog.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence


EXPECTED_HEADER = (
    "ID",
    "Title",
    "Text",
    "Module",
    "Module Version",
    "Absolute Number",
    "Object ID",
    "Status",
    "Modified",
)

# Deliberately conservative ASCII IDs. If the real DOORS ID convention differs,
# change this expression and extend the tests before changing the generator.
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
SAFE_INLINE_TITLE_PUNCTUATION = frozenset(" .,:;_-+/#'")
MAX_CSV_FIELD_CHARS = 10_000_000


class CatalogError(Exception):
    """A validation error that must make the command fail closed."""


@dataclass(frozen=True)
class Requirement:
    identifier: str
    title: str
    text: str


def _check_field_text(value: str, *, row: int, column: str) -> str:
    """Reject NUL/control characters that cannot be represented safely."""
    for ch in value:
        if ch in "\n\r\t":
            continue
        if ch == "\x00" or unicodedata.category(ch) == "Cc":
            raise CatalogError(
                f"row {row}: {column} contains disallowed control character U+{ord(ch):04X}"
            )
    return value


def _normalize_newlines(value: str) -> str:
    return value.replace("\r\n", "\n").replace("\r", "\n")


def _normalize_title(title: str) -> str:
    """Collapse whitespace for the single-line native title syntax."""
    return " ".join(_normalize_newlines(title).split())


def _safe_inline_title(title: str) -> bool:
    """Only feed a conservative allow-list into Doxygen's ``(title)`` parser.

    Doxygen also parses commands/markup inside the parenthesized title. Anything
    outside letters, digits, whitespace and harmless punctuation is rendered in
    the detailed body instead; this avoids turning a DOORS title into a command,
    HTML tag, or markup warning.
    """
    return bool(title) and all(
        ch.isalnum() or ch in SAFE_INLINE_TITLE_PUNCTUATION for ch in title
    )


def _escape_body_plain_text(text: str) -> str:
    """Neutralize Doxygen commands and HTML markup in generated line comments.

    The generated file uses ``///`` line comments, so a literal ``*/`` in data
    cannot terminate a block comment. Doxygen still recognizes its own commands
    and HTML tags inside line comments. ``@@`` renders as a literal @ and ``\\\\``
    renders as a literal backslash (both verified against Doxygen 1.18.0).
    Named entities keep angle brackets/ampersands as text rather than markup.
    """
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = text.replace("@", "@@").replace("\\", "\\\\")
    return text


def _body_lines(text: str) -> list[str]:
    """Return escaped, comment-prefixed lines for a detailed requirement body."""
    normalized = _normalize_newlines(text)
    # split('\n') (rather than splitlines) avoids interpreting form-feed etc. as
    # line separators; those control characters were already rejected.
    raw_lines = normalized.split("\n")
    while raw_lines and raw_lines[-1] == "":
        raw_lines.pop()
    escaped: list[str] = []
    for line in raw_lines:
        # A single trailing backslash is doubled by the escape function and the
        # trailing spaces keep generated line comments tidy without editing the
        # original CSV. Whitespace is not semantic for Doxygen plain paragraphs.
        escaped.append(("/// " + _escape_body_plain_text(line)).rstrip())
    return escaped


def read_snapshot(path: Path) -> list[Requirement]:
    """Read and validate every row; no output is produced from invalid input."""
    csv.field_size_limit(MAX_CSV_FIELD_CHARS)
    try:
        stream = path.open("r", encoding="utf-8-sig", newline="")
    except OSError as exc:
        raise CatalogError(f"cannot open CSV: {exc}") from exc

    requirements: list[Requirement] = []
    seen: dict[str, tuple[str, int]] = {}
    try:
        with stream:
            reader = csv.reader(stream, strict=True)
            try:
                header = next(reader)
            except StopIteration as exc:
                raise CatalogError("CSV is empty; expected the nine-column header") from exc
            if not header:
                raise CatalogError("CSV header row is empty")
            if tuple(header) != EXPECTED_HEADER:
                raise CatalogError(
                    "unexpected CSV header; expected exactly: " + ",".join(EXPECTED_HEADER)
                )
            for row in reader:
                if not row or all(cell == "" for cell in row):
                    continue  # tolerate empty physical lines, but not partial rows
                row_number = reader.line_num
                if len(row) != len(EXPECTED_HEADER):
                    raise CatalogError(
                        f"row {row_number}: expected {len(EXPECTED_HEADER)} columns, got {len(row)}"
                    )
                raw_id, raw_title, raw_text = row[0], row[1], row[2]
                if raw_id == "":
                    raise CatalogError(f"row {row_number}: ID is empty")
                if raw_id != raw_id.strip() or any(ch.isspace() for ch in raw_id):
                    raise CatalogError(
                        f"row {row_number}: ID {raw_id!r} contains leading/trailing or embedded whitespace"
                    )
                if not ID_RE.fullmatch(raw_id):
                    raise CatalogError(
                        f"row {row_number}: invalid ID {raw_id!r}; "
                        "expected ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"
                    )
                for column_name, value in (("Title", raw_title), ("Text", raw_text)):
                    _check_field_text(value, row=row_number, column=column_name)
                # Doxygen derives internal anchors from IDs. Reject case-folded
                # collisions up front rather than emit two ambiguous declarations.
                folded = raw_id.casefold()
                if folded in seen:
                    old_id, old_row = seen[folded]
                    if old_id == raw_id:
                        detail = f"duplicate ID {raw_id!r} at row {old_row} and row {row_number}"
                    else:
                        detail = (
                            f"ID {raw_id!r} collides case-insensitively with "
                            f"{old_id!r} at row {old_row} and row {row_number}"
                        )
                    raise CatalogError(detail)
                seen[folded] = (raw_id, row_number)
                requirements.append(
                    Requirement(
                        identifier=raw_id,
                        title=_normalize_title(raw_title),
                        text=raw_text,
                    )
                )
    except csv.Error as exc:
        raise CatalogError(f"malformed CSV near line {reader.line_num}: {exc}") from exc
    except UnicodeError as exc:
        raise CatalogError(f"CSV is not valid UTF-8: {exc}") from exc

    if not requirements:
        raise CatalogError("CSV contains no requirement rows")
    # Stable total order independent of input row order. A true duplicate was
    # already rejected; sort key alone leaves no ties except identical IDs.
    requirements.sort(key=lambda item: (item.identifier.casefold(), item.identifier))
    return requirements


def render_catalog(requirements: Sequence[Requirement], *, ids_only: bool = False) -> str:
    """Render deterministic Doxygen comment blocks for the native requirement."""
    lines: list[str] = [
        "// SSY TraceWeave generated requirement catalog - DO NOT HAND EDIT.",
        f"// Requirements: {len(requirements)}. Regenerate from the controlled DOORS CSV snapshot.",
        "// File extension is .dox. Doxygen 1.18+ must parse this as documentation input.",
        "",
    ]
    for req in requirements:
        title = "" if ids_only else req.title
        if _safe_inline_title(title):
            lines.append(f"/// @requirement {req.identifier} ({title})")
        else:
            lines.append(f"/// @requirement {req.identifier}")
        if not ids_only:
            body: list[str] = []
            if title and not _safe_inline_title(title):
                # Keep the title data, but outside Doxygen's command-parsing title
                # slot. This is the safe fallback for markup-like titles.
                body.append("/// Title: " + _escape_body_plain_text(title))
                body.append("///")
            body.extend(_body_lines(req.text))
            if body:
                lines.append("///")
                lines.extend(body)
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def write_atomic(output: Path, data: str) -> None:
    """Write UTF-8 with LF newlines via a same-directory temporary file."""
    output_parent = output.parent
    output_parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{output.name}.", suffix=".tmp", dir=str(output_parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, output)
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Generate a Doxygen 1.18+ native requirement catalog (.dox, comments only) "
            "from an offline DOORS CSV snapshot. Validation failures return nonzero."
        )
    )
    parser.add_argument("input", type=Path, help="DOORS snapshot CSV with the nine-column header")
    parser.add_argument("-o", "--output", required=True, type=Path, help="generated .dox path")
    parser.add_argument(
        "--ids-only",
        action="store_true",
        help="emit only @requirement ID declarations (omit Title/Text from Doxygen)",
    )
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.output.suffix.lower() != ".dox":
            raise CatalogError("output must use the .dox extension (verified Doxygen requirement catalog input)")
        if args.input.resolve() == args.output.resolve():
            raise CatalogError("input and output must be different files")
        requirements = read_snapshot(args.input)
        data = render_catalog(requirements, ids_only=args.ids_only)
        write_atomic(args.output, data)
    except CatalogError as exc:
        print(f"doors_csv_to_requirement_catalog: error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"doors_csv_to_requirement_catalog: error: {exc}", file=sys.stderr)
        return 2
    print(f"generated {len(requirements)} requirement declarations -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
