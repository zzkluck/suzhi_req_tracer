"""Strict, dependency-free CSV checks for the snapshot artifacts.

The requirement-module contract follows ``doors-csv-v1`` from
``doors/validate_doors_csv.py``.  The link contract follows the
``doors-trace-links-v1`` header supplied by the DXL template owner
(``LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,
LinkType,Status``); the optional ``LinkType`` column may be omitted.

These checks only prove that bytes conform to a local schema.  They do not
prove that DOORS produced them and do not establish approval.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .constants import LINK_HEADER, LINK_HEADER_NO_TYPE, REQ_CSV_SCHEMA, REQ_HEADER, SUPPORTED_CSV_SCHEMAS

BOM = b"\xef\xbb\xbf"
REQ_HEADER_BYTES = ",".join(REQ_HEADER).encode("ascii")


class CsvSyntaxError(ValueError):
    pass


@dataclass
class CsvReport:
    schema: str
    valid: bool = False
    sha256: str = ""
    byte_count: int = 0
    row_count: int = 0
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    rows: List[List[str]] = field(default_factory=list)
    header: Tuple[str, ...] = ()


def parse_strict_csv(text: str) -> List[List[str]]:
    """RFC-4180-style parser that insists on CRLF record separators."""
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
                    raise CsvSyntaxError(f"unterminated quoted field near record {len(rows) + 1}")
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
                    raise CsvSyntaxError(f"bare CR after closing quote in record {len(rows) + 1}")
                if text[i] == "\n":
                    raise CsvSyntaxError(f"bare LF after closing quote in record {len(rows) + 1}")
                raise CsvSyntaxError(f"unexpected character after closing quote in record {len(rows) + 1}: {text[i]!r}")
            chars = []
            while i < n and text[i] not in ",\r\n":
                if text[i] == '"':
                    raise CsvSyntaxError(f"quote inside unquoted field in record {len(rows) + 1}")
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
                raise CsvSyntaxError(f"bare CR not followed by LF in record {len(rows) + 1}")
            raise CsvSyntaxError(f"bare LF; records must use CRLF, in record {len(rows) + 1}")
    return rows


def _has_control(value: str, allow_whitespace: bool = False) -> bool:
    for ch in value:
        code = ord(ch)
        if code < 32 or code == 127:
            if allow_whitespace and ch in "\t\n\r":
                continue
            return True
    return False


def _canonical_int(value: str, *, allow_negative_one: bool = False) -> bool:
    if allow_negative_one and value == "-1":
        return True
    return value.isascii() and value.isdigit() and (value == "0" or not value.startswith("0"))


def _common_decode(schema: str, data: bytes, header: Tuple[str, ...]) -> CsvReport:
    report = CsvReport(schema=schema, sha256=hashlib.sha256(data).hexdigest(), byte_count=len(data), header=header)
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
    header_text = ",".join(header)
    if not text.startswith(header_text + "\r\n"):
        report.errors.append("E_HEADER: unquoted header must exactly equal " + header_text + " followed by CRLF")
        return report
    if not text.endswith("\r\n"):
        report.errors.append("E_FINAL_CRLF: final record must end with CRLF")
    try:
        rows = parse_strict_csv(text)
    except CsvSyntaxError as exc:
        report.errors.append(f"E_CSV_SYNTAX: {exc}")
        return report
    if not rows or tuple(rows[0]) != header:
        report.errors.append("E_HEADER: parsed header does not match the schema")
        return report
    report.rows = rows[1:]
    report.row_count = len(report.rows)
    report.valid = not report.errors
    return report


def validate_requirements_bytes(data: bytes, schema: str = REQ_CSV_SCHEMA) -> CsvReport:
    report = _common_decode(schema, data, REQ_HEADER)
    if report.errors:
        report.valid = False
        return report
    if not report.rows:
        report.errors.append("E_EMPTY: file contains no requirement data rows")
        report.valid = False
        return report
    seen_ids: dict[str, int] = {}
    seen_positions: dict[tuple[str, str, str], int] = {}
    seen_object_ids: dict[str, int] = {}
    for index, row in enumerate(report.rows, start=2):
        where = f"record {index}"
        if len(row) != len(REQ_HEADER):
            report.errors.append(f"E_COLUMNS: {where} has {len(row)} fields; expected {len(REQ_HEADER)}")
            continue
        rid, title, body, module, version, absno, objid, status, modified = row
        if not rid or rid != rid.strip():
            report.errors.append(f"E_ID: {where} ID must be non-empty with no surrounding whitespace")
        elif _has_control(rid):
            report.errors.append(f"E_ID_CONTROL: {where} ID contains control characters")
        elif rid in seen_ids:
            report.errors.append(f"E_DUPLICATE_ID: {where} ID {rid!r} duplicates record {seen_ids[rid]}")
        else:
            seen_ids[rid] = index
        if not module or not module.startswith("/"):
            report.errors.append(f"E_MODULE: {where} Module must be an absolute DOORS path beginning with /")
        elif _has_control(module):
            report.errors.append(f"E_MODULE_CONTROL: {where} Module contains control characters")
        if not version or version != version.strip() or _has_control(version):
            report.errors.append(f"E_VERSION: {where} Module Version must be non-empty without controls or surrounding whitespace")
        if not _canonical_int(absno) or absno == "0":
            report.errors.append(f"E_ABSNO: {where} Absolute Number must be a positive decimal integer")
        else:
            position = (module, version, absno)
            if position in seen_positions:
                report.errors.append(
                    f"E_DUPLICATE_POSITION: {where} (Module, Module Version, Absolute Number) duplicates record {seen_positions[position]}"
                )
            else:
                seen_positions[position] = index
        if not objid or not objid.strip() or _has_control(objid):
            report.errors.append(f"E_OBJECT_ID: {where} Object ID must be non-empty without controls")
        elif objid in seen_object_ids:
            report.warnings.append(
                f"W_DUPLICATE_OBJECT_ID: {where} Object ID {objid!r} also appears in record {seen_object_ids[objid]}"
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
        if not _canonical_int(modified, allow_negative_one=True) or modified == "-0":
            report.errors.append(f"E_MODIFIED: {where} Modified must be decimal Unix seconds (or -1)")
        elif modified == "-1":
            report.warnings.append(f"W_MODIFIED_UNREPRESENTABLE: {where} DOORS returned -1 (outside epoch range)")
        elif len(modified) > 10 or (len(modified) == 10 and modified > "2147483647"):
            report.errors.append(f"E_MODIFIED_RANGE: {where} Modified exceeds the documented DXL Date int range")
    report.valid = not report.errors
    return report


def validate_links_bytes(data: bytes, schema: str) -> CsvReport:
    """Validate doors-trace-links-v1; returns normalized rows always 9 columns."""
    # Detect 8-col alias from the header; otherwise use the canonical header.
    stripped = data[len(BOM) :] if data.startswith(BOM) else data
    hdr8 = (",".join(LINK_HEADER_NO_TYPE) + "\r\n").encode("ascii")
    hdr9 = (",".join(LINK_HEADER) + "\r\n").encode("ascii")
    if stripped.startswith(hdr8) and not stripped.startswith(hdr9):
        report = _common_decode(schema, data, LINK_HEADER_NO_TYPE)
        no_type = True
    else:
        report = _common_decode(schema, data, LINK_HEADER)
        no_type = False
    if report.errors:
        report.valid = False
        return report
    if report.row_count == 0:
        report.warnings.append("W_EMPTY_LINKS: zero link rows (valid but confirm the export was not truncated)")
    seen_links: dict[str, int] = {}
    normalized: List[List[str]] = []
    for index, raw_row in enumerate(report.rows, start=2):
        where = f"record {index}"
        if len(raw_row) != len(report.header):
            report.errors.append(f"E_COLUMNS: {where} has {len(raw_row)} fields; expected {len(report.header)}")
            continue
        if no_type:
            row = raw_row[:7] + [""] + raw_row[7:]
        else:
            row = raw_row
        normalized.append(row)
        link_id, source_id, target_id, relation, src_mod, tgt_mod, link_mod, link_type, status = row
        if not link_id or link_id != link_id.strip() or _has_control(link_id):
            report.errors.append(f"E_LINK_ID: {where} LinkID must be non-empty without controls or surrounding whitespace")
        elif link_id in seen_links:
            report.errors.append(f"E_DUPLICATE_LINK_ID: {where} LinkID {link_id!r} duplicates record {seen_links[link_id]}")
        else:
            seen_links[link_id] = index
        for label, value in (("SOURCE_ID", source_id), ("TARGET_ID", target_id)):
            if not value or not value.strip() or _has_control(value):
                report.errors.append(f"E_LINK_{label}: {where} {label} must be non-empty without controls")
        if not relation or not relation.strip() or _has_control(relation):
            report.errors.append(f"E_LINK_RELATION: {where} Relation must be non-empty without controls")
        for label, value in (("SOURCE_MODULE", src_mod), ("TARGET_MODULE", tgt_mod), ("LINK_MODULE", link_mod)):
            if not value or not value.startswith("/") or _has_control(value):
                report.errors.append(f"E_LINK_{label}: {where} {label} must be an absolute DOORS path")
        if _has_control(link_type):
            report.errors.append(f"E_LINK_TYPE: {where} LinkType contains controls")
        if _has_control(status, allow_whitespace=True):
            report.errors.append(f"E_LINK_STATUS: {where} LinkStatus contains controls")
    report.rows = normalized
    report.valid = not report.errors
    return report


def validate_csv_bytes(schema: str, data: bytes) -> Optional[CsvReport]:
    """Dispatch on a registry of known schemas; ``None`` means unknown schema."""
    if schema == REQ_CSV_SCHEMA:
        return validate_requirements_bytes(data, schema)
    if schema == "doors-trace-links-v1":
        return validate_links_bytes(data, schema)
    return None
