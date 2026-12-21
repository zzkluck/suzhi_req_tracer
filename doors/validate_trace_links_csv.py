#!/usr/bin/env python3
"""Strict, dependency-free validator for doors-trace-links-v1 artifacts.

This validates the synthetic CSV contract emitted by export_trace_links_csv.dxl.
It never contacts DOORS and does not prove that a real DOORS client produced
the file. Exit status: 0 = valid (warnings allowed), 1 = invalid, 2 = I/O.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

try:
    from validate_doors_csv import BOM, CsvSyntaxError, parse_strict_csv
except ModuleNotFoundError:  # imported via an explicit path outside doors/
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from validate_doors_csv import BOM, CsvSyntaxError, parse_strict_csv


SCHEMA = "doors-trace-links-v1"
HEADER: Tuple[str, ...] = (
    "LinkID",
    "SourceID",
    "TargetID",
    "Relation",
    "SourceModule",
    "TargetModule",
    "LinkModule",
    "LinkType",
    "Status",
)
HEADER_BYTES = ",".join(HEADER).encode("ascii")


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


def _has_control(value: str, allow_space: bool = False) -> bool:
    for ch in value:
        code = ord(ch)
        if code < 32 or code == 127:
            if allow_space and ch == " ":
                continue
            return True
    return False


def validate_bytes(data: bytes, path: Optional[str] = None) -> Report:
    report = Report(schema=SCHEMA, path=path, bytes=len(data))
    report.sha256 = hashlib.sha256(data).hexdigest()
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

    seen_link_ids = {}
    seen_edges = {}
    for index, row in enumerate(data_rows, start=2):
        where = f"record {index}"
        if len(row) != len(HEADER):
            report.errors.append(
                f"E_COLUMNS: {where} has {len(row)} fields; expected {len(HEADER)}"
            )
            continue
        link_id, source_id, target_id, relation, source_mod, target_mod, link_mod, link_type, status = row

        if (
            not link_id
            or link_id != link_id.strip()
            or any(ch.isspace() for ch in link_id)
            or _has_control(link_id)
        ):
            report.errors.append(
                f"E_LINK_ID: {where} LinkID must be non-empty with no controls or surrounding whitespace"
            )
        elif link_id in seen_link_ids:
            report.errors.append(
                f"E_DUPLICATE_LINK_ID: {where} LinkID {link_id!r} duplicates record {seen_link_ids[link_id]}"
            )
        else:
            seen_link_ids[link_id] = index

        for label, value in (("SourceID", source_id), ("TargetID", target_id), ("Relation", relation)):
            if not value or value != value.strip() or _has_control(value):
                report.errors.append(
                    f"E_{label.upper()}: {where} {label} must be non-empty with no controls or surrounding whitespace"
                )

        for label, value in (
            ("SourceModule", source_mod),
            ("TargetModule", target_mod),
            ("LinkModule", link_mod),
        ):
            if not value.startswith("/") or not value.strip() or _has_control(value):
                report.errors.append(
                    f"E_{label.upper()}: {where} {label} must be an absolute DOORS path beginning with / without controls"
                )

        if _has_control(link_type, allow_space=True):
            report.errors.append(f"E_LINK_TYPE: {where} LinkType contains controls")
        if not link_type.strip():
            report.warnings.append(
                f"W_EMPTY_LINK_TYPE: {where} LinkType is empty; importer will have no classification label"
            )

        if _has_control(status, allow_space=True):
            report.errors.append(f"E_STATUS: {where} Status contains controls")
        if not status.strip():
            report.warnings.append(
                f"W_EMPTY_STATUS: {where} Status is empty; hierarchy importer defaults it to active"
            )
        elif status != status.strip():
            report.warnings.append(
                f"W_STATUS_WHITESPACE: {where} Status has surrounding whitespace; importer trims it"
            )

        if source_id and target_id and relation and source_id == target_id:
            report.warnings.append(
                f"W_SELF_LOOP: {where} SourceID equals TargetID ({source_id!r}); importer diagnoses SELF_LOOP"
            )
        if source_id and target_id and relation:
            edge = (source_id, target_id, relation)
            if edge in seen_edges:
                report.warnings.append(
                    f"W_DUPLICATE_EDGE: {where} same (SourceID, TargetID, Relation) as record "
                    f"{seen_edges[edge]}; importer will emit DUPLICATE_LINK"
                )
            else:
                seen_edges[edge] = index

    # An empty link export is meaningful: the configured pairs currently have
    # no matching links. The header-only artifact is accepted with row_count 0.
    report.valid = not report.errors
    return report


def validate_file(path: Path) -> Report:
    return validate_bytes(path.read_bytes(), str(path))


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate a TraceWeave .doors.csv trace-links artifact (doors-trace-links-v1)."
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
