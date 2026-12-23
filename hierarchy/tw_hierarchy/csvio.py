"""Strict CSV readers for doors-csv-v1 snapshots and trace-link exports."""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Tuple


class CsvContractError(ValueError):
    """Fatal input-format problem: the build must fail without writing output."""


SNAPSHOT_HEADER: Tuple[str, ...] = (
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
REQUIRED_LINK_COLUMNS: Tuple[str, ...] = ("SourceID", "TargetID", "Relation")
OPTIONAL_LINK_COLUMNS: Tuple[str, ...] = (
    "LinkID",
    "SourceModule",
    "TargetModule",
    "LinkModule",
    "Status",
    "LinkType",
)
BOM = b"\xef\xbb\xbf"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _has_control(value: str, allow_whitespace: bool = False) -> bool:
    for ch in value:
        code = ord(ch)
        if code < 32 or code == 127:
            if allow_whitespace and ch in "\t\n\r":
                continue
            return True
    return False


def parse_rfc4180_crlf(text: str, label: str) -> List[List[str]]:
    """Parse RFC-4180-style records that must terminate in CRLF.

    Quoted fields may contain commas, doubled quotes, CR and LF.  A bare CR or
    LF outside quotes, an unterminated quote, or text after a closing quote is
    a hard syntax error (never silently repaired).
    @satisfies TW-LLR-065
    """
    rows: List[List[str]] = []
    i = 0
    n = len(text)
    while i < n:
        row: List[str] = []
        while True:
            record_no = len(rows) + 1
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
                    raise CsvContractError(
                        f"{label}: unterminated quoted field in record {record_no}"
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
                    raise CsvContractError(
                        f"{label}: bare CR after closing quote in record {record_no}"
                    )
                if text[i] == "\n":
                    raise CsvContractError(
                        f"{label}: bare LF after closing quote in record {record_no}"
                    )
                raise CsvContractError(
                    f"{label}: unexpected character after closing quote in record "
                    f"{record_no}: {text[i]!r}"
                )

            chars = []
            while i < n and text[i] not in ",\r\n":
                if text[i] == '"':
                    raise CsvContractError(
                        f"{label}: quote inside unquoted field in record {record_no}"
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
                raise CsvContractError(
                    f"{label}: bare CR not followed by LF in record {record_no}"
                )
            raise CsvContractError(
                f"{label}: bare LF; records must end with CRLF, in record {record_no}"
            )
    return rows


def _decode_utf8(data: bytes, label: str, *, strip_bom: bool) -> Tuple[str, bool]:
    """
    @satisfies TW-LLR-065
    """
    had_bom = data.startswith(BOM)
    if strip_bom:
        if not had_bom:
            raise CsvContractError(f"{label}: missing UTF-8 BOM (EF BB BF)")
        data = data[len(BOM) :]
    elif had_bom:
        data = data[len(BOM) :]
    try:
        text = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise CsvContractError(f"{label}: invalid UTF-8: {exc}") from exc
    if "\x00" in text:
        raise CsvContractError(f"{label}: NUL is not allowed")
    return text, had_bom


def parse_doors_snapshot(
    data: bytes, display_file: str, *, level: str, allow_empty: bool = False
) -> Dict[str, Any]:
    """Parse one strict doors-csv-v1 TOP or HLR snapshot.

    Rules mirror doors/validate_doors_csv.py: UTF-8 BOM, CRLF, exact header,
    all-or-nothing rejection.  The legacy R4 LLR snapshot is not re-parsed
    here; LLR nodes come verbatim from the base model.
    @satisfies TW-LLR-065
    @satisfies TW-LLR-066
    """
    label = f"{level} snapshot {display_file}"
    text, _ = _decode_utf8(data, label, strip_bom=True)
    header_line = ",".join(SNAPSHOT_HEADER) + "\r\n"
    if not text.startswith(header_line):
        raise CsvContractError(
            label + ": header must be unquoted " + ",".join(SNAPSHOT_HEADER) + " followed by CRLF"
        )
    if not text.endswith("\r\n"):
        raise CsvContractError(label + ": final record must end with CRLF")
    rows = parse_rfc4180_crlf(text, label)
    if not rows or tuple(rows[0]) != SNAPSHOT_HEADER:
        raise CsvContractError(label + ": header does not match doors-csv-v1 columns")
    data_rows = rows[1:]
    if not data_rows and not allow_empty:
        raise CsvContractError(label + ": snapshot contains no data rows")

    seen_ids: Dict[str, int] = {}
    seen_positions: Dict[Tuple[str, str, str], int] = {}
    parsed: List[Dict[str, Any]] = []
    for index, row in enumerate(data_rows, start=2):
        where = f"{label}: record {index}"
        if len(row) != len(SNAPSHOT_HEADER):
            raise CsvContractError(
                f"{where}: has {len(row)} fields; expected {len(SNAPSHOT_HEADER)}"
            )
        rid, title, body, module, version, absno, objid, status, modified = row

        if not rid or rid != rid.strip():
            raise CsvContractError(f"{where}: ID must be non-empty without surrounding whitespace")
        if _has_control(rid):
            raise CsvContractError(f"{where}: ID contains control characters")
        if rid in seen_ids:
            raise CsvContractError(
                f"{where}: duplicate ID {rid!r} (first at record {seen_ids[rid]})"
            )
        seen_ids[rid] = index
        if not title.strip():
            raise CsvContractError(f"{where}: Title must be non-empty")
        if not body.strip():
            raise CsvContractError(f"{where}: Text must be non-empty")
        if not module or not module.startswith("/") or _has_control(module):
            raise CsvContractError(
                f"{where}: Module must be a non-empty absolute DOORS path beginning with /"
            )
        if not version or version != version.strip() or _has_control(version):
            raise CsvContractError(
                f"{where}: Module Version must be non-empty without controls or surrounding whitespace"
            )
        if not (absno.isascii() and absno.isdigit() and absno[0] != "0"):
            raise CsvContractError(f"{where}: Absolute Number must be a positive decimal integer")
        position = (module, version, absno)
        if position in seen_positions:
            raise CsvContractError(
                f"{where}: duplicate (Module, Module Version, Absolute Number) position "
                f"(first at record {seen_positions[position]})"
            )
        seen_positions[position] = index
        if not objid or not objid.strip() or _has_control(objid):
            raise CsvContractError(f"{where}: Object ID must be non-empty without controls")
        if _has_control(status, allow_whitespace=True):
            raise CsvContractError(f"{where}: Status contains control characters")
        digits = modified[1:] if modified.startswith("-") else modified
        modified_ok = (
            digits.isascii()
            and digits.isdigit()
            and (digits == "0" or not digits.startswith("0"))
            and (not modified.startswith("-") or modified == "-1")
        )
        if not modified_ok:
            raise CsvContractError(
                f"{where}: Modified must be decimal Unix seconds (or -1)"
            )
        parsed.append(
            {
                "id": rid,
                "title": title,
                "text": body,
                "source": {
                    "kind": "doors",
                    "module": module,
                    "moduleVersion": version,
                    "absoluteNumber": absno,
                    "objectId": objid,
                    "status": status,
                    "modified": modified,
                    "file": display_file,
                    "row": index,
                },
            }
        )
    return {
        "file": display_file,
        "sha256": sha256_hex(data),
        "rows": len(parsed),
        "recordCount": len(data_rows),
        "requirements": parsed,
    }


def parse_trace_links(data: bytes, display_file: str) -> Dict[str, Any]:
    """Parse one UTF-8 trace-link export.

    BOM optional; CRLF required; header order arbitrary; required columns
    SourceID, TargetID, Relation; known optional columns preserved; unknown
    extra columns accepted and ignored.  Any malformed structure is fatal.
    Returned ``rows`` keep the original CSV row number (header = 1) and one
    ``cells`` mapping per data row, including rows that later fail semantic
    validation (those become explicit diagnostics, never silent drops).
    @satisfies TW-LLR-065
    @satisfies TW-LLR-066
    """
    label = f"links CSV {display_file}"
    text, _ = _decode_utf8(data, label, strip_bom=False)
    if not text.endswith("\r\n"):
        raise CsvContractError(label + ": final record must end with CRLF")
    rows = parse_rfc4180_crlf(text, label)
    if not rows:
        raise CsvContractError(label + ": file is empty")
    header = rows[0]
    if len(header) == 0 or all(not cell.strip() for cell in header):
        raise CsvContractError(label + ": header row is empty")
    header = [cell.strip() for cell in header]
    if any(not cell for cell in header):
        raise CsvContractError(label + ": header contains an empty column name")
    if len(set(header)) != len(header):
        dupes = sorted({name for name in header if header.count(name) > 1})
        raise CsvContractError(label + f": duplicate header column(s): {', '.join(dupes)}")
    missing = [name for name in REQUIRED_LINK_COLUMNS if name not in header]
    if missing:
        raise CsvContractError(
            label + f": missing required column(s): {', '.join(missing)}"
        )
    parsed_rows: List[Dict[str, Any]] = []
    for index, row in enumerate(rows[1:], start=2):
        where = f"{label}: record {index}"
        if len(row) != len(header):
            raise CsvContractError(
                f"{where}: has {len(row)} fields; expected {len(header)}"
            )
        raw = dict(zip(header, row))
        for column in REQUIRED_LINK_COLUMNS:
            value = raw[column]
            if not value.strip():
                raise CsvContractError(f"{where}: required column {column} is empty")
            if _has_control(value.strip()):
                raise CsvContractError(f"{where}: {column} contains control characters")
        for column, value in raw.items():
            if _has_control(value, allow_whitespace=True):
                raise CsvContractError(
                    f"{where}: column {column} contains disallowed control characters"
                )
        parsed_rows.append({"row": index, "raw": raw})
    return {
        "file": display_file,
        "sha256": sha256_hex(data),
        "rows": len(parsed_rows),
        "header": header,
        "extraColumns": [name for name in header if name not in REQUIRED_LINK_COLUMNS + OPTIONAL_LINK_COLUMNS],
        "records": parsed_rows,
    }


def csv_field(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def render_doors_snapshot(header: List[str], rows: List[List[str]]) -> bytes:
    """Render a quoted-field CRLF doors CSV with BOM (used by tests/tools)."""
    lines = [",".join(header)]
    lines.extend(",".join(csv_field(cell) for cell in row) for row in rows)
    return BOM + ("\r\n".join(lines) + "\r\n").encode("utf-8")
