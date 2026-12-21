#!/usr/bin/env python3
"""Strict, dependency-free validator for TraceWeave's synthetic DOORS CSV contract.

This checks the format produced by export_llr_csv.dxl. It does not connect to
DOORS and does not prove that a real DOORS client produced the file.

Exit status: 0 = valid (warnings allowed), 1 = invalid CSV/contract, 2 = I/O.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple


SCHEMA = "doors-csv-v1"
BOM = b"\xef\xbb\xbf"
HEADER: Tuple[str, ...] = (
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
HEADER_BYTES = ",".join(HEADER).encode("ascii")


class CsvSyntaxError(ValueError):
    pass


@dataclass
class Report:
    schema: str
    path: Optional[str]
    valid: bool = False
    bytes: int = 0
    sha256: str = ""
    row_count: int = 0
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def parse_strict_csv(text: str) -> List[List[str]]:
    """Parse RFC-4180-style fields with CRLF records; reject lenient variants.

    Quoted fields may contain commas, quotes (doubled), CR, and LF. Unquoted
    fields may not contain quotes. Records must end in CRLF (the final record
    is checked separately for the terminating CRLF).
    """
    rows: List[List[str]] = []
    i = 0
    n = len(text)
    while i < n:
        row: List[str] = []
        while True:
            if i < n and text[i] == '"':
                i += 1
                chars: List[str] = []
                closed = False
                while i < n:
                    ch = text[i]
                    if ch == '"':
                        if i + 1 < n and text[i + 1] == '"':
                            chars.append('"')
                            i += 2
                        else:
                            i += 1
                            closed = True
                            break
                    else:
                        chars.append(ch)
                        i += 1
                if not closed:
                    raise CsvSyntaxError(
                        f"unterminated quoted field near record {len(rows) + 1}"
                    )
                row.append("".join(chars))
                if i >= n:
                    rows.append(row)
                    return rows
                if text[i] == ",":
                    i += 1
                    continue
                if text.startswith("\r\n", i):
                    i += 2
                    rows.append(row)
                    break
                if text[i] == "\r":
                    raise CsvSyntaxError(
                        f"bare CR after closing quote in record {len(rows) + 1}"
                    )
                if text[i] == "\n":
                    raise CsvSyntaxError(
                        f"bare LF after closing quote in record {len(rows) + 1}"
                    )
                raise CsvSyntaxError(
                    f"unexpected character after closing quote in record {len(rows) + 1}: "
                    f"{text[i]!r}"
                )

            chars = []
            while i < n and text[i] not in ",\r\n":
                if text[i] == '"':
                    raise CsvSyntaxError(
                        f"quote inside unquoted field in record {len(rows) + 1}"
                    )
                chars.append(text[i])
                i += 1
            row.append("".join(chars))
            if i >= n:
                rows.append(row)
                return rows
            if text[i] == ",":
                i += 1
                continue
            if text.startswith("\r\n", i):
                i += 2
                rows.append(row)
                break
            if text[i] == "\r":
                raise CsvSyntaxError(
                    f"bare CR not followed by LF in record {len(rows) + 1}"
                )
            raise CsvSyntaxError(
                f"bare LF; records must use CRLF, in record {len(rows) + 1}"
            )
    return rows


def _has_control(value: str, allow_whitespace: bool = False) -> bool:
    for ch in value:
        code = ord(ch)
        if code < 32 or code == 127:
            if allow_whitespace and ch in "\t\n\r":
                continue
            return True
    return False


def validate_bytes(data: bytes, path: Optional[str] = None) -> Report:
    report = Report(schema=SCHEMA, path=path, bytes=len(data))
    report.sha256 = hashlib.sha256(data).hexdigest()

    # Integrity/layout checks happen before semantic checks.
    if not data.startswith(BOM):
        report.errors.append("E_BOM: file must start with UTF-8 BOM EF BB BF")
        return report
    try:
        text = data[len(BOM) :].decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        report.errors.append(f"E_UTF8: payload is not valid UTF-8: {exc}")
        return report
    if "\x00" in text:
        report.errors.append("E_NUL: NUL is not allowed in this text contract")
        return report
    if not text.startswith(HEADER_BYTES.decode("ascii") + "\r\n"):
        report.errors.append(
            "E_HEADER: unquoted header must exactly equal "
            + ",".join(HEADER)
            + " followed by CRLF"
        )
        return report
    if not text.endswith("\r\n"):
        report.errors.append("E_FINAL_CRLF: final record must end with CRLF")

    try:
        rows = parse_strict_csv(text)
    except CsvSyntaxError as exc:
        report.errors.append(f"E_CSV_SYNTAX: {exc}")
        return report
    if not rows or tuple(rows[0]) != HEADER:
        report.errors.append("E_HEADER: parsed header does not match the schema")
        return report
    data_rows = rows[1:]
    report.row_count = len(data_rows)
    if not data_rows:
        report.errors.append("E_EMPTY: file contains no LLR data rows")
        return report

    seen_ids = {}
    seen_positions = {}
    seen_object_ids = {}
    for index, row in enumerate(data_rows, start=2):
        where = f"record {index}"
        if len(row) != len(HEADER):
            report.errors.append(
                f"E_COLUMNS: {where} has {len(row)} fields; expected {len(HEADER)}"
            )
            continue
        rid, title, body, module, version, absno, objid, status, modified = row

        if not rid or rid != rid.strip():
            report.errors.append(
                f"E_ID: {where} ID must be non-empty with no leading/trailing whitespace"
            )
        elif _has_control(rid):
            report.errors.append(f"E_ID_CONTROL: {where} ID contains control characters")
        elif rid in seen_ids:
            report.errors.append(
                f"E_DUPLICATE_ID: {where} ID {rid!r} duplicates record {seen_ids[rid]}"
            )
        else:
            seen_ids[rid] = index

        if not module or not module.startswith("/"):
            report.errors.append(
                f"E_MODULE: {where} Module must be an absolute DOORS path beginning with /"
            )
        elif _has_control(module):
            report.errors.append(
                f"E_MODULE_CONTROL: {where} Module contains control characters"
            )

        if not version or version != version.strip() or _has_control(version):
            report.errors.append(
                f"E_VERSION: {where} Module Version must be non-empty without controls or surrounding whitespace"
            )

        absno_canonical = (
            absno.isascii()
            and absno.isdigit()
            and absno[0] != "0"
        )
        if not absno_canonical:
            report.errors.append(
                f"E_ABSNO: {where} Absolute Number must be a positive decimal integer"
            )
        else:
            position = (module, version, absno)
            if position in seen_positions:
                report.errors.append(
                    f"E_DUPLICATE_POSITION: {where} (Module, Module Version, Absolute Number) "
                    f"duplicates record {seen_positions[position]}"
                )
            else:
                seen_positions[position] = index

        if not objid or not objid.strip() or _has_control(objid):
            report.errors.append(
                f"E_OBJECT_ID: {where} Object ID must be non-empty without controls"
            )
        elif objid in seen_object_ids:
            report.warnings.append(
                f"W_DUPLICATE_OBJECT_ID: {where} Object ID {objid!r} also appears in record "
                f"{seen_object_ids[objid]}; confirm the prefix/identity namespace"
            )
        else:
            seen_object_ids[objid] = index

        if _has_control(status, allow_whitespace=True):
            report.errors.append(f"E_STATUS_CONTROL: {where} Status contains controls")
        if not status.strip():
            report.warnings.append(f"W_EMPTY_STATUS: {where} Status is empty")
        if not title.strip():
            report.warnings.append(f"W_EMPTY_TITLE: {where} Title is empty")
        if not body.strip():
            report.warnings.append(f"W_EMPTY_TEXT: {where} Text is empty")

        modified_digits = modified[1:] if modified.startswith("-") else modified
        modified_canonical = (
            modified_digits.isascii()
            and modified_digits.isdigit()
            and (modified_digits == "0" or not modified_digits.startswith("0"))
            and (not modified.startswith("-") or modified == "-1")
        )
        if not modified_canonical:
            report.errors.append(
                f"E_MODIFIED: {where} Modified must be decimal Unix seconds (or -1)"
            )
        elif modified == "-1":
            report.warnings.append(
                f"W_MODIFIED_UNREPRESENTABLE: {where} DOORS returned -1 (outside epoch range)"
            )
        elif len(modified) > 10 or (
            len(modified) == 10 and modified > "2147483647"
        ):
            report.errors.append(
                f"E_MODIFIED_RANGE: {where} Modified exceeds the documented DXL Date int range"
            )

    report.valid = not report.errors
    return report


def validate_file(path: Path) -> Report:
    return validate_bytes(path.read_bytes(), str(path))


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate a TraceWeave .doors.csv artifact (doors-csv-v1)."
    )
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--json", action="store_true", help="emit one JSON object")
    args = parser.parse_args(argv)
    try:
        report = validate_file(args.csv_file)
    except OSError as exc:
        print(f"I/O error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
    else:
        state = "VALID" if report.valid else "INVALID"
        print(
            f"{state}: schema={report.schema} rows={report.row_count} "
            f"bytes={report.bytes} sha256={report.sha256}"
        )
        for warning in report.warnings:
            print(f"WARN  {warning}")
        for error in report.errors:
            print(f"ERROR {error}")
    return 0 if report.valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
