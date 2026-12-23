"""Optional generator: DOORS CSV snapshot -> Doxygen 1.18+ native requirement catalogue.

The output is a standalone ``.dox`` file of Doxygen comment blocks (no C code,
no executable declaration).  Its format is aligned byte-for-byte with the
independently verified ``doxygen/tools/doors_csv_to_requirement_catalog.py``
generator (Doxygen 1.18.0 native ``@requirement ID (title)`` support):

* every snapshot row becomes one ``/// @requirement ID ...`` declaration;
* all rows are emitted, including requirements that have no code anchor (gaps);
* output order is deterministic: ``(ID.casefold(), ID)``;
* titles are placed in the parenthesised native title slot only when they use
  a conservative character allow-list; otherwise the title is carried as
  escaped plain text in the detailed body;
* requirement text is escaped against Doxygen commands and HTML markup.

The command fails closed (nonzero, no output) for an empty/malformed snapshot,
an empty or syntactically unsafe ID, a duplicate ID (including a case-folded
collision), or a disallowed control character.  Existing input files are never
modified.  This module only uses the Python standard library.
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import List, Sequence

from .errors import TraceWeaveError
from .modelio import write_text_atomic

#: The verified native catalogue input is strict about its nine-column shape.
CATALOG_HEADER = (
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

#: Conservative ASCII identifier contract required for Doxygen native anchors.
CATALOG_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
SAFE_INLINE_TITLE_PUNCTUATION = frozenset(" .,:;_-+/#'")
MAX_CSV_FIELD_CHARS = 10_000_000


class CatalogError(TraceWeaveError):
    """A validation error for the optional Doxygen catalogue generator (exit code 2)."""


@dataclass(frozen=True)
class CatalogRequirement:
    identifier: str
    title: str
    text: str


def _check_field_text(value: str, *, row: int, column: str) -> str:
    for ch in value:
        if ch in "\n\r\t":
            continue
        if ch == "\x00" or unicodedata.category(ch) == "Cc":
            raise CatalogError(f"row {row}: {column} contains disallowed control character U+{ord(ch):04X}")
    return value


def _normalize_newlines(value: str) -> str:
    return value.replace("\r\n", "\n").replace("\r", "\n")


def _normalize_title(title: str) -> str:
    return " ".join(_normalize_newlines(title).split())


def _safe_inline_title(title: str) -> bool:
    """Only a conservative allow-list goes into Doxygen's markup-parsed ``(title)`` slot."""
    return bool(title) and all(ch.isalnum() or ch in SAFE_INLINE_TITLE_PUNCTUATION for ch in title)


def _escape_body_plain_text(text: str) -> str:
    """Neutralise Doxygen commands / HTML markup in generated ``///`` body lines.

    @satisfies TW-LLR-160
    """
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = text.replace("@", "@@").replace("\\", "\\\\")
    return text


def _body_lines(text: str) -> List[str]:
    normalized = _normalize_newlines(text)
    raw_lines = normalized.split("\n")
    while raw_lines and raw_lines[-1] == "":
        raw_lines.pop()
    escaped: List[str] = []
    for line in raw_lines:
        escaped.append(("/// " + _escape_body_plain_text(line)).rstrip())
    return escaped


def read_catalog_snapshot(raw: bytes) -> List[CatalogRequirement]:
    """Validate and normalise snapshot bytes for catalogue generation (fail closed).

    @satisfies TW-LLR-160
    """
    csv.field_size_limit(MAX_CSV_FIELD_CHARS)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CatalogError(f"CSV is not valid UTF-8: {exc}") from exc

    requirements: List[CatalogRequirement] = []
    seen: dict[str, tuple[str, int]] = {}
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        try:
            header = next(reader)
        except StopIteration as exc:
            raise CatalogError("CSV is empty; expected the nine-column header") from exc
        if not header:
            raise CatalogError("CSV header row is empty")
        if tuple(header) != CATALOG_HEADER:
            raise CatalogError("unexpected CSV header; expected exactly: " + ",".join(CATALOG_HEADER))
        for row in reader:
            if not row or all(cell == "" for cell in row):
                continue
            row_number = reader.line_num
            if len(row) != len(CATALOG_HEADER):
                raise CatalogError(f"row {row_number}: expected {len(CATALOG_HEADER)} columns, got {len(row)}")
            raw_id, raw_title, raw_text = row[0], row[1], row[2]
            if raw_id == "":
                raise CatalogError(f"row {row_number}: ID is empty")
            if raw_id != raw_id.strip() or any(ch.isspace() for ch in raw_id):
                raise CatalogError(f"row {row_number}: ID {raw_id!r} contains leading/trailing or embedded whitespace")
            if not CATALOG_ID_RE.fullmatch(raw_id):
                raise CatalogError(
                    f"row {row_number}: invalid ID {raw_id!r}; expected ^[A-Za-z0-9][A-Za-z0-9._-]{{0,127}}$"
                )
            for column_name, value in (("Title", raw_title), ("Text", raw_text)):
                _check_field_text(value, row=row_number, column=column_name)
            folded = raw_id.casefold()
            if folded in seen:
                old_id, old_row = seen[folded]
                if old_id == raw_id:
                    detail = f"duplicate ID {raw_id!r} at row {old_row} and row {row_number}"
                else:
                    detail = (
                        f"ID {raw_id!r} collides case-insensitively with {old_id!r} at row {old_row} and row {row_number}"
                    )
                raise CatalogError(detail)
            seen[folded] = (raw_id, row_number)
            requirements.append(CatalogRequirement(identifier=raw_id, title=_normalize_title(raw_title), text=raw_text))
    except csv.Error as exc:
        raise CatalogError(f"malformed CSV near line {reader.line_num}: {exc}") from exc

    if not requirements:
        raise CatalogError("CSV contains no requirement rows")
    requirements.sort(key=lambda item: (item.identifier.casefold(), item.identifier))
    return requirements


def render_catalog(requirements: Sequence[CatalogRequirement], *, ids_only: bool = False) -> str:
    """Render deterministic Doxygen comment blocks for the native requirement command.

    Every requirement is emitted exactly once, including gaps; the output is a
    standalone pure-comment ``.dox`` document and never creates ``@satisfies``.

    @satisfies TW-LLR-160
    """
    lines: List[str] = [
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
            body: List[str] = []
            if title and not _safe_inline_title(title):
                body.append("/// Title: " + _escape_body_plain_text(title))
                body.append("///")
            body.extend(_body_lines(req.text))
            if body:
                lines.append("///")
                lines.extend(body)
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def generate_catalog(snapshot_path: Path | str, output_path: Path | str, *, ids_only: bool = False) -> int:
    """Generate a ``.dox`` catalogue atomically; return the number of declarations written.

    @satisfies TW-LLR-160
    """
    source = Path(snapshot_path)
    output = Path(output_path)
    if output.suffix.lower() != ".dox":
        raise CatalogError("output must use the .dox extension (verified Doxygen requirement catalog input)")
    if output.exists() and source.exists() and source.resolve() == output.resolve():
        raise CatalogError("input and output must be different files")
    try:
        raw = source.read_bytes()
    except OSError as exc:
        raise CatalogError(f"cannot open CSV: {exc.strerror or exc}") from exc
    requirements = read_catalog_snapshot(raw)
    data = render_catalog(requirements, ids_only=ids_only)
    try:
        write_text_atomic(output, data, encoding="utf-8")
    except OSError as exc:
        raise CatalogError(f"cannot write output {output}: {exc.strerror or exc}") from exc
    return len(requirements)


def command_generate_doxygen_catalog(args: argparse.Namespace) -> int:
    """CLI entry point for ``generate-doxygen-catalog`` (snapshot -> ``.dox``).

    @satisfies TW-LLR-160
    """
    count = generate_catalog(args.snapshot, args.out, ids_only=bool(args.ids_only))
    print(f"generated {count} requirement declarations -> {args.out}")
    return 0


def register_catalog_command(subparsers: argparse._SubParsersAction) -> None:
    """Register ``generate-doxygen-catalog`` on the main CLI parser.

    @satisfies TW-LLR-160
    """
    command = subparsers.add_parser(
        "generate-doxygen-catalog",
        help="generate a Doxygen 1.18+ native @requirement catalogue (.dox) from a DOORS snapshot",
        description=(
            "Generate a standalone Doxygen 1.18+ native requirement catalogue (.dox, comments only) from an offline "
            "DOORS CSV snapshot. Every snapshot requirement, including gaps, is declared. Fails closed (exit 2) on "
            "empty/malformed snapshots, invalid or duplicate IDs, or unsafe control characters."
        ),
    )
    command.add_argument("--snapshot", required=True, metavar="CSV", help="DOORS snapshot (nine-column header, UTF-8 or UTF-8 with BOM)")
    command.add_argument("--out", required=True, metavar="FILE", help="generated .dox path (must be a different file from the snapshot)")
    command.add_argument("--ids-only", action="store_true", help="emit only @requirement ID declarations (omit Title/Text from Doxygen)")
    command.set_defaults(func=command_generate_doxygen_catalog)


__all__ = [
    "CATALOG_HEADER",
    "CATALOG_ID_RE",
    "CatalogError",
    "CatalogRequirement",
    "command_generate_doxygen_catalog",
    "generate_catalog",
    "read_catalog_snapshot",
    "register_catalog_command",
    "render_catalog",
]
