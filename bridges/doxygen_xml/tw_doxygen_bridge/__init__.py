"""tw-doxygen-bridge: offline Doxygen 1.18 native requirements XML -> traceweave/v1.

Pure Python standard library.  This package is an *adapter*, not a second source
scanner: every implementation edge comes from Doxygen's structured XML
(``requirements.xml`` aggregate ``satisfiedby`` and member ``satisfies``).
Controlled requirement title/text/source metadata always comes from the DOORS
CSV snapshot.  Exact comment/tag line numbers are not present in Doxygen XML
and are emitted as ``null`` rather than invented.

Public API::

    from tw_doxygen_bridge import build_model, compare_models, verify_model
    model = build_model(snapshot_path, xml_dir, code_root=None, ...)
    report = compare_models(native_model, direct_model)
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

ADAPTER_NAME = "tw-doxygen-bridge"
ADAPTER_VERSION = "1.0.0"
SCHEMA_VERSION = "traceweave/v1"
MODEL_PROFILE = "traceweave/v1+doxygen-native-xml"
RECONCILIATION_SCHEMA = "traceweave.doxygen-reconciliation/v1"
ENGINE_TOOL_NAME = "TraceWeave Engine"
ENGINE_TOOL_VERSION = "0.1.0+doxygen-xml-bridge"
DEFAULT_GENERATED_AT = "1970-01-01T00:00:00Z"

DEFAULT_MAX_XML_BYTES = 8 * 1024 * 1024
DEFAULT_MAX_XML_FILES = 5000
MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024

SNAPSHOT_HEADER = [
    "ID", "Title", "Text", "Module", "Module Version",
    "Absolute Number", "Object ID", "Status", "Modified",
]
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_DTD_RE = re.compile(rb"<!\s*(DOCTYPE|ENTITY)\b", re.IGNORECASE)
_ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")
_SUPPORTED_DOXYGEN_MAJOR_MINOR = "1.18."
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


class BridgeError(Exception):
    """A fail-closed input/configuration error with a stable short code."""

    def __init__(self, code: str, message: str, *, file: Optional[str] = None,
                 line: Optional[int] = None):
        self.code = code
        self.message = message
        self.file = file
        self.line = line
        where = ""
        if file:
            where += f"{file}"
            if line is not None:
                where += f":{line}"
            where += ": "
        super().__init__(f"{where}[{code}] {message}")


# --------------------------------------------------------------------------- helpers


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _local(tag: str) -> str:
    """Strip an XML namespace prefix if one is present."""
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _child_text(elem: ET.Element, name: str) -> str:
    child = elem.find(name)
    if child is None:
        return ""
    return "".join(child.itertext()).strip()


def _parse_int(value: Optional[str], where: str) -> Optional[int]:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        number = int(text)
    except ValueError as exc:
        raise BridgeError("XML_BAD_INTEGER", f"{where} is not an integer: {value!r}") from exc
    return number


def _safe_relative_posix(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    if value.startswith("/") or "\\" in value or "\x00" in value:
        return False
    if re.match(r"^[A-Za-z]:", value):
        return False
    return all(part not in ("", ".", "..") for part in value.split("/"))


def _normalise_xml_file(value: str, where: str, *, code_root: Optional[Path] = None) -> str:
    text = (value or "").replace("\\", "/").strip()
    if text.startswith("/") or re.match(r"^[A-Za-z]:", text):
        # Doxygen writes absolute <location file> paths when INPUT entries are
        # relative paths containing "..".  Rebase only against an explicit
        # --code-root; never guess from the host path.
        if code_root is None:
            raise BridgeError(
                "UNSAFE_MEMBER_FILE",
                f"{where} is an absolute path {value!r}; pass --code-root so it can be rebased to a relative member path",
            )
        try:
            text = os.path.relpath(Path(text).resolve(), Path(code_root).resolve()).replace(os.sep, "/")
        except OSError as exc:
            raise BridgeError("UNSAFE_MEMBER_FILE", f"{where} absolute path {value!r} cannot be rebased: {exc}") from exc
        if text == ".." or text.startswith("../") or text.startswith("/"):
            raise BridgeError(
                "UNSAFE_MEMBER_FILE",
                f"{where} absolute path {value!r} is outside --code-root {str(code_root)!r}",
            )
    while text.startswith("./"):
        text = text[2:]
    if not _safe_relative_posix(text):
        raise BridgeError("UNSAFE_MEMBER_FILE", f"{where} is not a safe relative POSIX path: {value!r}")
    return text


def _coverage_percentage(covered: int, total: int) -> float:
    if total <= 0:
        return 0.0
    value = (Decimal(covered) * Decimal(100) / Decimal(total)).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )
    return float(value)


def _validate_generated_at(value: str) -> str:
    if not isinstance(value, str) or not _ISO_UTC_RE.match(value):
        raise BridgeError("BAD_GENERATED_AT", f"generatedAt must look like 2026-01-01T00:00:00Z, got {value!r}")
    try:
        datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise BridgeError("BAD_GENERATED_AT", f"generatedAt is not a valid UTC timestamp: {value!r}") from exc
    return value


def _write_text_atomic(path: Path, text: str) -> None:
    """Atomic write via a sibling temporary file; never leaves a partial target."""
    path = Path(path)
    if path.exists() and path.is_dir():
        raise BridgeError("OUTPUT_IS_DIRECTORY", f"output path is a directory: {path}")
    parent = path.parent if str(path.parent) else Path(".")
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BridgeError("OUTPUT_UNWRITABLE", f"cannot create output directory {parent}: {exc}") from exc
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temporary, str(path))
    except BaseException as exc:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        if isinstance(exc, BridgeError):
            raise
        if isinstance(exc, OSError):
            raise BridgeError("OUTPUT_UNWRITABLE", f"cannot write {path}: {exc}") from exc
        raise


def dump_json_text(obj: Any) -> str:
    """Deterministic UTF-8 pretty JSON with a final newline."""
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


# --------------------------------------------------------------------------- snapshot


@dataclass(frozen=True)
class SnapshotRequirement:
    id: str
    title: str
    text: str
    source: Dict[str, Any]


@dataclass
class Snapshot:
    requirements: List[SnapshotRequirement]
    sha256: str
    label: str
    module: str
    module_version: str
    rows: int


def load_doors_snapshot(path: Path | str, *, label: Optional[str] = None) -> Snapshot:
    """Read the controlled nine-column DOORS CSV snapshot without modifying it.

    Title/text/source metadata are carried verbatim (no Doxygen normalisation).
    Header and ID rules match the verified converter in doxygen/tools.
    """
    snapshot_path = Path(path)
    try:
        raw = snapshot_path.read_bytes()
    except OSError as exc:
        raise BridgeError("SNAPSHOT_UNREADABLE", f"cannot read DOORS snapshot {snapshot_path}: {exc}") from exc
    if len(raw) > MAX_SNAPSHOT_BYTES:
        raise BridgeError("SNAPSHOT_TOO_LARGE", f"DOORS snapshot {snapshot_path} exceeds {MAX_SNAPSHOT_BYTES} bytes")
    if not raw:
        raise BridgeError("SNAPSHOT_EMPTY", f"DOORS snapshot {snapshot_path} is empty")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise BridgeError("SNAPSHOT_NOT_UTF8", f"DOORS snapshot {snapshot_path} is not UTF-8: {exc}") from exc

    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = next(reader)
    except StopIteration as exc:
        raise BridgeError("SNAPSHOT_EMPTY", f"DOORS snapshot {snapshot_path} has no header") from exc
    except csv.Error as exc:
        raise BridgeError("SNAPSHOT_MALFORMED", f"cannot parse DOORS snapshot header: {exc}") from exc
    if header != SNAPSHOT_HEADER:
        raise BridgeError(
            "SNAPSHOT_HEADER",
            "DOORS snapshot header must be exactly: " + ",".join(SNAPSHOT_HEADER) +
            f" (got {','.join(header)})",
        )

    requirements: List[SnapshotRequirement] = []
    seen: Dict[str, str] = {}
    module = ""
    module_version = ""
    try:
        for row in reader:
            row_number = reader.line_num
            if not row:
                continue
            if len(row) != len(SNAPSHOT_HEADER):
                raise BridgeError(
                    "SNAPSHOT_COLUMNS",
                    f"DOORS row has {len(row)} columns, expected {len(SNAPSHOT_HEADER)}",
                    line=row_number,
                )
            rid, title, body, mod, mod_ver, abs_no, obj_id, status, modified = row
            if not rid or not _ID_RE.match(rid):
                raise BridgeError(
                    "SNAPSHOT_BAD_ID",
                    f"invalid requirement ID {rid!r} (allowed: {_ID_RE.pattern})",
                    line=row_number,
                )
            folded = rid.casefold()
            if folded in seen:
                raise BridgeError(
                    "SNAPSHOT_DUPLICATE_ID",
                    f"duplicate requirement ID {rid!r} (first at row {seen[folded]})",
                    line=row_number,
                )
            seen[folded] = rid
            # Snapshot-level metadata is the first non-empty value in source
            # order (same rule as the existing engine snapshot adapter);
            # individual rows keep their own Module / Module Version verbatim.
            if module == "" and mod:
                module = mod
            if module_version == "" and mod_ver:
                module_version = mod_ver
            source = {
                "kind": "doors",
                "module": mod,
                "moduleVersion": mod_ver,
                "absoluteNumber": abs_no,
                "objectId": obj_id,
                "status": status,
                "modified": modified,
                "file": "",  # filled by caller once label is known
                "row": row_number,
            }
            requirements.append(SnapshotRequirement(rid, title, body, source))
    except csv.Error as exc:
        raise BridgeError("SNAPSHOT_MALFORMED", f"cannot parse DOORS snapshot: {exc}") from exc

    if not requirements:
        raise BridgeError("SNAPSHOT_NO_REQUIREMENTS", f"DOORS snapshot {snapshot_path} has a header but no requirement rows")

    if label is None:
        try:
            rel = os.path.relpath(snapshot_path.resolve(), Path.cwd().resolve()).replace(os.sep, "/")
        except OSError:
            rel = snapshot_path.name
        label = rel if not rel.startswith("../") and rel != ".." else snapshot_path.name
    label = str(label).replace("\\", "/")
    while label.startswith("./"):
        label = label[2:]
    if not _safe_relative_posix(label):
        raise BridgeError("SNAPSHOT_LABEL", f"snapshot label must be a safe relative POSIX path, got {label!r}")
    fixed: List[SnapshotRequirement] = []
    for req in requirements:
        src = dict(req.source)
        src["file"] = label
        fixed.append(SnapshotRequirement(req.id, req.title, req.text, src))
    # Deterministic presentation order independent of CSV row permutation.
    # source.row still records the original physical line.
    fixed.sort(key=lambda r: (r.id.casefold(), r.id))
    return Snapshot(fixed, _sha256_bytes(raw), label, module, module_version, len(fixed))


# --------------------------------------------------------------------------- Doxygen XML


@dataclass
class XmlFileRecord:
    file: str
    sha256: str
    bytes: int
    version: Optional[str]
    role: str


@dataclass
class RequirementEdge:
    kind: str              # satisfies | verifies
    raw_refid: str         # requirement refid as written in the XML
    description: str       # optional Doxygen link description / symbol text
    member_refid: str
    side: str              # aggregate | member


@dataclass
class MemberRecord:
    refid: str
    name: str
    kind: str
    definition: str
    argsstring: str
    signature: str
    file: Optional[str]
    line: Optional[int]
    column: Optional[int]
    bodyfile: Optional[str]
    bodystart: Optional[int]
    bodyend: Optional[int]
    compound_refid: str
    compound_name: str
    satisfies: List[RequirementEdge] = field(default_factory=list)
    verifies: List[RequirementEdge] = field(default_factory=list)


@dataclass
class CatalogEntry:
    list_refid: str
    canonical_id: str
    doxygen_title: str
    location_file: Optional[str]
    location_line: Optional[int]
    satisfiedby: List[RequirementEdge] = field(default_factory=list)
    verifiedby: List[RequirementEdge] = field(default_factory=list)
    compound_refid: Optional[str] = None
    compound_name: Optional[str] = None
    compound_title: str = ""
    compound_location_file: Optional[str] = None
    compound_location_line: Optional[int] = None
    compound_found: bool = False
    detailed_text: str = ""


@dataclass
class ParsedXml:
    version: str
    files: List[XmlFileRecord]
    catalog_entries: List[CatalogEntry]
    requirement_compounds: List[Dict[str, Any]]
    members: Dict[str, MemberRecord]
    internal_to_business: Dict[str, str]


def _parse_one_xml(path: Path, xml_dir: Path, max_bytes: int) -> Tuple[ET.Element, XmlFileRecord, str]:
    name = path.name
    try:
        st = path.lstat()
    except OSError as exc:
        raise BridgeError("XML_UNREADABLE", f"cannot stat XML file {path}: {exc}") from exc
    import stat as _stat
    if _stat.S_ISLNK(st.st_mode):
        raise BridgeError("XML_SYMLINK_UNSUPPORTED", f"XML file is a symlink (refused): {name}")
    if not _stat.S_ISREG(st.st_mode):
        raise BridgeError("XML_NOT_REGULAR", f"XML path is not a regular file: {name}")
    if st.st_size > max_bytes:
        raise BridgeError("XML_TOO_LARGE", f"XML file {name} is {st.st_size} bytes, over limit {max_bytes}")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise BridgeError("XML_UNREADABLE", f"cannot read XML file {name}: {exc}") from exc
    if len(raw) > max_bytes:
        raise BridgeError("XML_TOO_LARGE", f"XML file {name} exceeds limit {max_bytes} bytes")
    if _DTD_RE.search(raw):
        raise BridgeError(
            "XML_DTD_FORBIDDEN",
            f"XML file {name} contains a DOCTYPE/ENTITY declaration; DTDs and entity expansion are refused "
            "(Doxygen output never needs them)",
        )
    if b"\x00" in raw[:1024]:
        raise BridgeError("MALFORMED_XML", f"XML file {name} contains NUL bytes / is not text")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        line, col = getattr(exc, "position", (None, None))
        raise BridgeError("MALFORMED_XML", f"cannot parse XML file {name}: {exc}", line=line) from exc
    root_name = _local(root.tag)
    # The generated configuration dump uses <doxyfile>; every other Doxygen XML
    # document uses <doxygen>.
    if root_name == "doxyfile" and name.lower() == "doxyfile.xml":
        pass
    elif root_name == "doxygenindex" and name == "index.xml":
        pass
    elif root_name != "doxygen":
        raise BridgeError("XML_BAD_ROOT", f"XML file {name} root element is <{root_name}>, expected <doxygen>")
    version = root.attrib.get("version")
    if version is None or not version.strip():
        raise BridgeError(
            "MISSING_XML_VERSION",
            f"XML file {name} has no <doxygen version=\"...\"> attribute; cannot establish Doxygen version",
        )
    version = version.strip()
    if not version.startswith(_SUPPORTED_DOXYGEN_MAJOR_MINOR):
        raise BridgeError(
            "UNSUPPORTED_DOXYGEN_VERSION",
            f"XML file {name} declares Doxygen {version!r}; this bridge requires native requirements XML from 1.18.x "
            "(1.9.8 and older do not produce it)",
        )
    rec = XmlFileRecord(name, _sha256_bytes(raw), len(raw), version, "unknown")
    return root, rec, raw.decode("utf-8", errors="replace")


def _parse_requirement_compound(compounddef: ET.Element, file_name: str) -> Dict[str, Any]:
    internal_id = (compounddef.attrib.get("id") or "").strip()
    compound_name = _child_text(compounddef, "compoundname")
    if not internal_id:
        raise BridgeError("REQUIREMENT_COMPOUND_MISSING_ID", f"requirement compound in {file_name} has no id")
    if not compound_name:
        raise BridgeError(
            "REQUIREMENT_COMPOUND_MISSING_NAME",
            f"requirement compound {internal_id!r} in {file_name} has an empty <compoundname> "
            "(Doxygen warning: malformed/empty requirement ID declaration?)",
        )
    loc = compounddef.find("location")
    detailed = _child_text(compounddef, "detaileddescription")
    return {
        "compound_refid": internal_id,
        "compound_name": compound_name,
        "doxygen_title": _child_text(compounddef, "title"),
        "location_file": loc.attrib.get("file") if loc is not None else None,
        "location_line": _parse_int(loc.attrib.get("line"), f"{file_name}: requirement compound location line")
        if loc is not None else None,
        "detailed_text": detailed,
    }


def _parse_member(memberdef: ET.Element, compound_id: str, compound_name: str, file_name: str,
                  *, code_root: Optional[Path] = None) -> MemberRecord:
    refid = (memberdef.attrib.get("id") or "").strip()
    if not refid:
        raise BridgeError("MEMBER_MISSING_ID", f"memberdef without id in {file_name}")
    name = _child_text(memberdef, "name")
    if not name:
        raise BridgeError("MEMBER_MISSING_NAME", f"memberdef {refid!r} in {file_name} has no name")
    definition = _child_text(memberdef, "definition")
    argsstring = _child_text(memberdef, "argsstring")
    if definition:
        signature = definition + (argsstring if argsstring and not definition.endswith(argsstring) else "")
    else:
        signature = name + argsstring
    loc = memberdef.find("location")
    loc_file: Optional[str] = None
    line: Optional[int] = None
    column: Optional[int] = None
    bodyfile: Optional[str] = None
    bodystart: Optional[int] = None
    bodyend: Optional[int] = None
    if loc is not None:
        raw_file = loc.attrib.get("file")
        if raw_file:
            loc_file = _normalise_xml_file(raw_file, f"member {refid} location/@file", code_root=code_root)
        line = _parse_int(loc.attrib.get("line"), f"member {refid} location/@line")
        column = _parse_int(loc.attrib.get("column"), f"member {refid} location/@column")
        raw_bodyfile = loc.attrib.get("bodyfile")
        if raw_bodyfile:
            bodyfile = _normalise_xml_file(raw_bodyfile, f"member {refid} location/@bodyfile", code_root=code_root)
        bodystart = _parse_int(loc.attrib.get("bodystart"), f"member {refid} location/@bodystart")
        bodyend = _parse_int(loc.attrib.get("bodyend"), f"member {refid} location/@bodyend")
    record = MemberRecord(
        refid=refid, name=name, kind=memberdef.attrib.get("kind", ""), definition=definition,
        argsstring=argsstring, signature=signature, file=loc_file, line=line, column=column,
        bodyfile=bodyfile, bodystart=bodystart, bodyend=bodyend,
        compound_refid=compound_id, compound_name=compound_name,
    )
    for wrapper_name, kind, target in (
        ("satisfies", "satisfies", record.satisfies),
        ("verifies", "verifies", record.verifies),
    ):
        for wrapper in memberdef.findall(wrapper_name):
            for requirement in wrapper.findall("requirement"):
                raw_ref = (requirement.attrib.get("refid") or "").strip()
                if not raw_ref:
                    raise BridgeError(
                        "EMPTY_SATISFIES_REFID",
                        f"member {refid!r} has a <{wrapper_name}><requirement> without refid in {file_name}",
                    )
                desc = "".join(requirement.itertext()).strip()
                target.append(RequirementEdge(kind, raw_ref, desc, refid, "member"))
    return record


def parse_doxygen_xml(xml_dir: Path | str, *, max_xml_bytes: int = DEFAULT_MAX_XML_BYTES,
                      max_xml_files: int = DEFAULT_MAX_XML_FILES,
                      code_root: Optional[Path | str] = None) -> ParsedXml:
    """Parse a Doxygen 1.18 ``XML_OUTPUT`` directory fail-closed.

    Rejects DTD/ENTITY declarations, oversized files, symlinked XML files and
    malformed XML with explicit errors.  ``requirements.xml`` is mandatory:
    without it there is no native requirement catalog (e.g. Doxygen 1.9.8 or an
    ALIASES-only run silently produces none).
    """
    directory = Path(xml_dir)
    if not directory.exists():
        raise BridgeError("XML_DIR_MISSING", f"Doxygen XML directory does not exist: {directory}")
    if not directory.is_dir():
        raise BridgeError("XML_DIR_NOT_DIRECTORY", f"Doxygen XML path is not a directory: {directory}")
    if max_xml_bytes < 1024:
        raise BridgeError("BAD_LIMIT", "max_xml_bytes must be >= 1024")
    if max_xml_files < 1:
        raise BridgeError("BAD_LIMIT", "max_xml_files must be >= 1")
    requirements_path = directory / "requirements.xml"
    if not requirements_path.exists():
        raise BridgeError(
            "MISSING_REQUIREMENTS_XML",
            f"{requirements_path} is absent: no Doxygen 1.18 native requirement catalog was produced "
            "(wrong XML dir, GENERATE_REQUIREMENTS disabled, or legacy 1.9.x/ALIASES run)",
        )
    try:
        xml_paths = sorted(
            (p for p in directory.iterdir() if p.name.endswith(".xml")),
            key=lambda p: p.name,
        )
    except OSError as exc:
        raise BridgeError("XML_DIR_UNREADABLE", f"cannot list Doxygen XML directory {directory}: {exc}") from exc
    if len(xml_paths) > max_xml_files:
        raise BridgeError("TOO_MANY_XML_FILES", f"XML directory has {len(xml_paths)} .xml files, over limit {max_xml_files}")

    records: List[XmlFileRecord] = []
    requirements_root = None
    other_roots: List[Tuple[Path, ET.Element, XmlFileRecord]] = []
    for path in xml_paths:
        root, rec, _text = _parse_one_xml(path, directory, max_xml_bytes)
        if path.name == "requirements.xml":
            rec.role = "requirements"
            requirements_root = root
        elif path.name == "index.xml":
            rec.role = "index"
        elif path.name.lower() == "doxyfile.xml":
            rec.role = "doxyfile"
        else:
            rec.role = "compound"
            other_roots.append((path, root, rec))
        records.append(rec)

    assert requirements_root is not None
    versions = sorted({r.version for r in records if r.version})
    if len(versions) != 1:
        raise BridgeError("MIXED_XML_VERSIONS", f"XML files declare inconsistent Doxygen versions: {versions}")
    version = versions[0]

    # Requirement compounds first, so internal refids -> business IDs are known
    # before member <satisfies> edges are interpreted.
    requirement_compounds: List[Dict[str, Any]] = []
    internal_to_business: Dict[str, str] = {}
    members: Dict[str, MemberRecord] = {}
    for path, root, rec in other_roots:
        for compounddef in root.iter("compounddef"):
            kind = compounddef.attrib.get("kind", "")
            if kind == "requirement":
                info = _parse_requirement_compound(compounddef, path.name)
                internal_id = info["compound_refid"]
                name = info["compound_name"]
                if internal_id in internal_to_business:
                    raise BridgeError("DUPLICATE_REQUIREMENT_COMPOUND", f"duplicate requirement compound refid {internal_id!r}")
                if name in internal_to_business.values():
                    raise BridgeError("DUPLICATE_REQUIREMENT_NAME", f"duplicate requirement compound name {name!r}")
                internal_to_business[internal_id] = name
                requirement_compounds.append(info)
                continue
            if kind == "requirements":
                # Normally only in requirements.xml; ignore a stray aggregate here.
                continue
            cid = (compounddef.attrib.get("id") or "").strip()
            cname = _child_text(compounddef, "compoundname")
            for memberdef in compounddef.iter("memberdef"):
                member = _parse_member(memberdef, cid, cname, path.name,
                                       code_root=Path(code_root) if code_root is not None else None)
                if member.refid in members:
                    raise BridgeError(
                        "DUPLICATE_MEMBER_REFID",
                        f"member refid {member.refid!r} appears in both {members[member.refid].compound_name!r} and {path.name}",
                    )
                members[member.refid] = member

    # Aggregate requirements.xml: original requirement IDs live here in refid
    # (observed 1.18.0: refid="SSY-LLR-001").  Some Doxygen versions may put the
    # derived compound refid here; resolve either spelling through
    # internal_to_business, preferring the compound name as the business ID.
    req_list = None
    for compounddef in requirements_root.iter("compounddef"):
        if compounddef.attrib.get("kind") == "requirements":
            req_list = compounddef.find("requirementslist")
            break
    if req_list is None:
        req_list = next(requirements_root.iter("requirementslist"), None)
    if req_list is None:
        raise BridgeError(
            "REQUIREMENTS_XML_MALFORMED",
            "requirements.xml has no <requirementslist> (GENERATE_REQUIREMENTS / REQ_TRACEABILITY_INFO not enabled?)",
        )
    raw_entries: List[Tuple[str, str, str, Optional[str], Optional[int], List[RequirementEdge], List[RequirementEdge]]] = []
    for entry in req_list.findall("requirement"):
        list_refid = (entry.attrib.get("refid") or "").strip()
        if not list_refid:
            raise BridgeError("REQUIREMENTS_XML_MALFORMED", "requirements.xml <requirement> without refid")
        title = _child_text(entry, "title")
        loc = entry.find("location")
        loc_file = loc.attrib.get("file") if loc is not None else None
        loc_line = _parse_int(loc.attrib.get("line"), "requirements.xml location/@line") if loc is not None else None
        satisfied: List[RequirementEdge] = []
        verified: List[RequirementEdge] = []
        for child in list(entry):
            cname = _local(child.tag)
            if cname in ("satisfiedby", "satisfiedBy"):
                target = satisfied
                kind = "satisfies"
            elif cname in ("verifiedby", "verifiedBy", "verifies"):
                target = verified
                kind = "verifies"
            else:
                continue
            member_refid = (child.attrib.get("refid") or "").strip()
            if not member_refid:
                raise BridgeError("REQUIREMENTS_XML_MALFORMED", f"<{cname}> without member refid under requirement {list_refid!r}")
            target.append(RequirementEdge(kind, list_refid, "".join(child.itertext()).strip(), member_refid, "aggregate"))
        raw_entries.append((list_refid, title, "", loc_file, loc_line, satisfied, verified))

    compounds_by_name: Dict[str, Dict[str, Any]] = {}
    for info in requirement_compounds:
        compounds_by_name[info["compound_name"]] = info

    by_canonical: Dict[str, CatalogEntry] = {}
    for list_refid, title, _unused, loc_file, loc_line, satisfied, verified in raw_entries:
        if list_refid in internal_to_business:
            canonical = internal_to_business[list_refid]
        else:
            canonical = list_refid
        if canonical in by_canonical:
            raise BridgeError("DUPLICATE_REQUIREMENT_ENTRY", f"duplicate requirement entry {canonical!r} in requirements.xml")
        info = compounds_by_name.get(canonical)
        entry = CatalogEntry(
            list_refid=list_refid, canonical_id=canonical, doxygen_title=title,
            location_file=loc_file, location_line=loc_line, satisfiedby=satisfied, verifiedby=verified,
        )
        if info is not None:
            entry.compound_refid = info["compound_refid"]
            entry.compound_name = info["compound_name"]
            entry.compound_title = info["doxygen_title"]
            entry.compound_location_file = info["location_file"]
            entry.compound_location_line = info["location_line"]
            entry.compound_found = True
            entry.detailed_text = info["detailed_text"]
        by_canonical[canonical] = entry
    # Any requirement compound not present in the aggregate list is a structural
    # inconsistency: Doxygen always lists declared requirements.
    for info in requirement_compounds:
        if info["compound_name"] not in by_canonical:
            raise BridgeError(
                "REQUIREMENT_COMPOUND_NOT_LISTED",
                f"requirement compound {info['compound_name']!r} ({info['compound_refid']}) exists but is absent from requirements.xml",
            )

    catalog_entries = [by_canonical[k] for k in sorted(by_canonical, key=lambda s: (s.casefold(), s))]
    return ParsedXml(
        version=version, files=sorted(records, key=lambda r: r.file),
        catalog_entries=catalog_entries, requirement_compounds=requirement_compounds,
        members=members, internal_to_business=internal_to_business,
    )


# --------------------------------------------------------------------------- model build


@dataclass
class _EdgeAccum:
    requirement_id: str
    raw_refid: str
    member_refid: str
    relation: str
    from_aggregate: bool = False
    from_member: bool = False
    aggregate_symbol_text: str = ""
    description: str = ""


def _load_project(project_json: Optional[str]) -> Dict[str, Any]:
    if not project_json:
        return {
            "name": "Doxygen XML bridge project",
            "description": "Requirements traceability model built by tw-doxygen-bridge from Doxygen 1.18 native XML.",
            "baseline": "doxygen-xml-bridge",
        }
    p = Path(project_json)
    try:
        raw = p.read_text(encoding="utf-8-sig")
        data = json.loads(raw)
    except (OSError, ValueError) as exc:
        raise BridgeError("PROJECT_JSON_INVALID", f"cannot read project JSON {p}: {exc}") from exc
    if isinstance(data, dict) and isinstance(data.get("project"), dict):
        data = data["project"]
    if not isinstance(data, dict):
        raise BridgeError("PROJECT_JSON_INVALID", "project JSON must be an object or an object with a project member")
    project = dict(data)
    for key in ("name", "description", "baseline"):
        if not isinstance(project.get(key), str):
            raise BridgeError("PROJECT_JSON_INVALID", f"project.{key} must be a string")
    return project


def _read_warning_log(path: Optional[str]) -> Optional[Dict[str, Any]]:
    if not path:
        return None
    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise BridgeError("WARNING_LOG_UNREADABLE", f"cannot read Doxygen warning log {p}: {exc}") from exc
    if len(raw) > 16 * 1024 * 1024:
        raise BridgeError("WARNING_LOG_TOO_LARGE", f"warning log {p} exceeds 16 MiB")
    text = raw.decode("utf-8", errors="replace")
    unknown_ids: List[str] = []
    warning_lines = 0
    error_lines = 0
    for line in text.splitlines():
        if "warning:" in line:
            warning_lines += 1
        if "error:" in line:
            error_lines += 1
        m = re.search(r"Reference to unknown requirement '([^']+)' found", line)
        if m:
            unknown_ids.append(m.group(1))
    return {
        "file": p.name,
        "sha256": _sha256_bytes(raw),
        "bytes": len(raw),
        "warningLines": warning_lines,
        "errorLines": error_lines,
        "unknownRequirementWarnings": sorted(set(unknown_ids)),
    }


def _sig_hash(data: Any) -> str:
    return _sha256_bytes(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def build_model(snapshot_path: Path | str, xml_dir: Path | str, *, code_root: Optional[Path | str] = None,
                project_json: Optional[str] = None, snapshot_label: Optional[str] = None,
                generated_at: Optional[str] = None, warning_log: Optional[str] = None,
                max_xml_bytes: int = DEFAULT_MAX_XML_BYTES, max_xml_files: int = DEFAULT_MAX_XML_FILES) -> Dict[str, Any]:
    """Build a self-describing canonical traceweave/v1 JSON model (pure, no I/O writes)."""
    snapshot = load_doors_snapshot(snapshot_path, label=snapshot_label)
    parsed = parse_doxygen_xml(xml_dir, max_xml_bytes=max_xml_bytes, max_xml_files=max_xml_files, code_root=code_root)
    project = _load_project(project_json)

    if generated_at is None:
        epoch = os.environ.get("SOURCE_DATE_EPOCH")
        if epoch:
            try:
                generated_at = datetime.fromtimestamp(int(epoch), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            except (ValueError, OSError, OverflowError) as exc:
                raise BridgeError("BAD_GENERATED_AT", f"invalid SOURCE_DATE_EPOCH={epoch!r}") from exc
        else:
            generated_at = DEFAULT_GENERATED_AT
    generated_at = _validate_generated_at(generated_at)

    snapshot_ids = {r.id for r in snapshot.requirements}
    catalog_ids = {e.canonical_id for e in parsed.catalog_entries}
    catalog_by_id = {e.canonical_id: e for e in parsed.catalog_entries}
    warnings: List[Dict[str, Any]] = []

    def warn(code: str, message: str, *, file: Optional[str] = None, line: Optional[int] = None,
             requirement_id: Optional[str] = None, severity: str = "warning") -> None:
        warnings.append({
            "severity": severity, "code": code, "message": message,
            "file": file, "line": line, "requirementId": requirement_id,
        })

    # Requirements always come from the controlled DOORS snapshot.  Doxygen is
    # allowed to shape implementation edges only; its normalized titles/text are
    # kept separately in provenance and never overwrite snapshot text.
    for req in snapshot.requirements:
        if req.id not in catalog_by_id:
            warn(
                "DOXYGEN_REQUIREMENT_NOT_IN_CATALOG",
                f"Controlled requirement {req.id} is absent from Doxygen requirements.xml; it is reported as a gap",
                file=req.source["file"], requirement_id=req.id,
            )
    for entry in parsed.catalog_entries:
        if entry.canonical_id not in snapshot_ids:
            warn(
                "DOXYGEN_CATALOG_REQUIREMENT_NOT_IN_SNAPSHOT",
                f"Doxygen catalog declares requirement {entry.canonical_id} which is not in the imported DOORS snapshot; "
                "edges to it are treated as orphan references and it is not added to requirements[]",
                file=entry.location_file, line=entry.location_line, requirement_id=entry.canonical_id,
            )
        if not entry.compound_found:
            warn(
                "DOXYGEN_REQUIREMENT_COMPOUND_MISSING",
                f"requirements.xml lists {entry.canonical_id} but its single-requirement compound XML was not found",
                file=entry.location_file, line=entry.location_line, requirement_id=entry.canonical_id,
            )

    accum: Dict[Tuple[str, str, str], _EdgeAccum] = {}

    def add_edge(req_id: str, raw_refid: str, member_refid: str, relation: str, side: str,
                 description: str = "") -> _EdgeAccum:
        key = (req_id, member_refid, relation)
        item = accum.get(key)
        if item is None:
            item = _EdgeAccum(req_id, raw_refid, member_refid, relation)
            accum[key] = item
        if side == "aggregate":
            item.from_aggregate = True
            if description:
                item.aggregate_symbol_text = description
        else:
            item.from_member = True
            if description:
                item.description = description
        return item

    # 1) aggregate requirements.xml satisfiedby / verifiedby edges
    for entry in parsed.catalog_entries:
        for edge in entry.satisfiedby:
            member = parsed.members.get(edge.member_refid)
            if member is None:
                raise BridgeError(
                    "UNRESOLVED_SATISFIEDBY_MEMBER",
                    f"requirements.xml {entry.canonical_id} has <satisfiedby refid={edge.member_refid!r}> "
                    "but no memberdef with that refid exists in the XML directory (incomplete XML set?)",
                )
            add_edge(entry.canonical_id, entry.list_refid, edge.member_refid, "satisfies", "aggregate", edge.description)
        for edge in entry.verifiedby:
            member = parsed.members.get(edge.member_refid)
            if member is None:
                raise BridgeError(
                    "UNRESOLVED_VERIFIEDBY_MEMBER",
                    f"requirements.xml {entry.canonical_id} has <verifiedby/verifies refid={edge.member_refid!r}> "
                    "but no memberdef with that refid exists in the XML directory (incomplete XML set?)",
                )
            add_edge(entry.canonical_id, entry.list_refid, edge.member_refid, "verifies", "aggregate", edge.description)

    # 2) member-side <satisfies>/<verifies><requirement refid=internal> edges
    unresolved_member_refs: List[Dict[str, Any]] = []
    for member_refid in sorted(parsed.members):
        member = parsed.members[member_refid]
        for edge in list(member.satisfies) + list(member.verifies):
            resolved = parsed.internal_to_business.get(edge.raw_refid)
            if resolved is None:
                # Could be a raw/business ID directly or a dangling derived refid.
                if edge.raw_refid in catalog_ids:
                    resolved = edge.raw_refid
                else:
                    unresolved_member_refs.append({
                        "memberRefid": member.refid,
                        "symbol": member.name,
                        "file": member.file,
                        "line": member.line,
                        "rawRequirementRefid": edge.raw_refid,
                        "relation": edge.kind,
                        "description": edge.description or None,
                    })
                    continue
            add_edge(resolved, edge.raw_refid, member.refid, edge.kind, "member", edge.description)
    unresolved_member_refs.sort(key=lambda r: (r["rawRequirementRefid"], r["memberRefid"], r["relation"]))

    # 3) Validate edges, emit asymmetric-side warnings, build codeLocations for
    #    implementation (satisfies) edges.  verifies edges stay in provenance.
    code_locations: List[Dict[str, Any]] = []
    verification_edges: List[Dict[str, Any]] = []
    edge_provenance: List[Dict[str, Any]] = []

    # We need deterministic order independent of XML ordering.
    def edge_sort_key(item: Tuple[Tuple[str, str, str], _EdgeAccum]) -> Tuple[Any, ...]:
        (req_id, member_id, relation), acc = item
        member = parsed.members[member_id]
        return (req_id.casefold(), req_id, member_id, relation)

    for (req_id, member_refid, relation), acc in sorted(accum.items(), key=edge_sort_key):
        member = parsed.members[member_refid]
        if not member.file or member.line is None or member.line < 1:
            raise BridgeError(
                "MEMBER_LOCATION_MISSING",
                f"member {member.name!r} ({member_refid}) related to {req_id} has no usable <location file line> in XML; "
                "cannot emit a canonical code location without inventing lines",
            )
        if not member.signature:
            raise BridgeError("MEMBER_SIGNATURE_MISSING", f"member {member.name!r} ({member_refid}) has an empty signature")
        if acc.from_aggregate != acc.from_member:
            side = "requirements.xml satisfiedby" if acc.from_aggregate else "member XML satisfies/verifies"
            warn(
                "DOXYGEN_EDGE_ASYMMETRY",
                f"Doxygen edge {relation} {req_id} <-> {member.name} ({member_refid}) exists only on the {side} side; "
                "the reverse side does not list it in this XML directory",
                file=member.file, line=member.line, requirement_id=req_id,
            )
        rec_edge = {
            "requirementId": req_id,
            "memberRefid": member_refid,
            "symbol": member.name,
            "relation": relation,
            "inRequirementsXml": acc.from_aggregate,
            "inMemberXml": acc.from_member,
            "rawRequirementRefid": acc.raw_refid,
        }
        edge_provenance.append(rec_edge)
        if relation == "verifies":
            verification_edges.append({
                "requirementId": req_id, "memberRefid": member_refid, "symbol": member.name,
                "file": member.file, "anchorLine": member.line,
                "inRequirementsXml": acc.from_aggregate, "inMemberXml": acc.from_member,
                "rawRequirementRefid": acc.raw_refid,
            })
            continue
        status = "linked" if req_id in snapshot_ids else "orphan"
        if status == "linked" and req_id not in catalog_ids:
            # Edges can only resolve to catalog IDs, so this is defensive.
            raise BridgeError("INTERNAL_INCONSISTENT_EDGE", f"linked edge {req_id} is not in Doxygen catalog")
        evidence_parts: List[str] = []
        if acc.from_member:
            member_raw_ref = next(
                (e.raw_refid for e in member.satisfies if e.kind == "satisfies" and
                 parsed.internal_to_business.get(e.raw_refid) == req_id),
                catalog_by_id[req_id].compound_refid if req_id in catalog_by_id else acc.raw_refid,
            )
            evidence_parts.append(
                f'<satisfies><requirement refid="{member_raw_ref}"></requirement></satisfies>'
                f' on member {member_refid} ({member.name})'
            )
        else:
            member_raw_ref = catalog_by_id[req_id].compound_refid if req_id in catalog_by_id else acc.raw_refid
        if acc.from_aggregate:
            evidence_parts.append(
                f'<satisfiedby refid="{member_refid}">{acc.aggregate_symbol_text or member.name}</satisfiedby>'
                f' for {acc.raw_refid}'
            )
        evidence = " + ".join(evidence_parts)
        end_line = member.bodyend if member.bodyend is not None and member.bodyend >= member.line else member.line
        code_locations.append({
            "uid": "",  # assigned after deterministic sort
            "requirementId": req_id,
            "file": member.file,
            "symbol": member.name,
            "signature": member.signature,
            "anchorLine": member.line,
            "commentStartLine": None,
            "commentEndLine": None,
            "endLine": end_line,
            "tag": "doxygen:satisfies",
            "tagLine": None,
            "rawValue": req_id,
            "evidence": evidence,
            "status": status,
            "doxygen": {
                "memberRefid": member_refid,
                "compoundRefid": member.compound_refid,
                # Doxygen's derived compound refid (requirement__...); the
                # aggregate requirements.xml refid is the business ID and is
                # recorded separately.
                "requirementRefid": member_raw_ref,
                "requirementsXmlRefid": catalog_by_id[req_id].list_refid if req_id in catalog_by_id else None,
                "requirementCompoundRefid": catalog_by_id[req_id].compound_refid if req_id in catalog_by_id else None,
                "functionKind": member.kind,
                "definition": member.definition,
                "argsstring": member.argsstring,
                "locationLine": member.line,
                "locationColumn": member.column,
                "bodyStartLine": member.bodystart,
                "bodyEndLine": member.bodyend,
                "bodyFile": member.bodyfile,
                "inRequirementsXml": acc.from_aggregate,
                "inMemberXml": acc.from_member,
                "linkDescription": (acc.description or acc.aggregate_symbol_text or None),
            },
        })

    code_locations.sort(key=lambda loc: (
        loc["requirementId"].casefold(), loc["requirementId"], loc["file"], loc["anchorLine"],
        loc["symbol"], loc["doxygen"]["memberRefid"],
    ))
    for index, loc in enumerate(code_locations, start=1):
        loc["uid"] = f"loc-{index:04d}"

    # Unresolved member-side references become orphan codeLocations keyed by
    # their raw Doxygen refid: we never decode/guess a business ID from a
    # derived internal refid.  The original human ID may be available in the
    # optional Doxygen warning log (captured in provenance).
    for unknown in unresolved_member_refs:
        if unknown["relation"] != "satisfies":
            # Unknown verifies edge: keep as provenance only, not coverage/orphan.
            verification_edges.append({
                "requirementId": None, "rawRequirementRefid": unknown["rawRequirementRefid"],
                "memberRefid": unknown["memberRefid"], "symbol": unknown["symbol"],
                "file": unknown["file"], "anchorLine": unknown["line"],
                "unresolved": True,
            })
            continue
        member = parsed.members[unknown["memberRefid"]]
        if not member.file or member.line is None or member.line < 1:
            raise BridgeError(
                "MEMBER_LOCATION_MISSING",
                f"member {member.name!r} ({member.refid}) has an unresolved satisfies reference but no usable location",
            )
        end_line = member.bodyend if member.bodyend is not None and member.bodyend >= member.line else member.line
        code_locations.append({
            "uid": "",
            "requirementId": unknown["rawRequirementRefid"],  # raw internal refid, deliberately NOT decoded
            "file": member.file,
            "symbol": member.name,
            "signature": member.signature,
            "anchorLine": member.line,
            "commentStartLine": None,
            "commentEndLine": None,
            "endLine": end_line,
            "tag": "doxygen:satisfies",
            "tagLine": None,
            "rawValue": unknown["rawRequirementRefid"],
            "evidence": (
                f'<satisfies><requirement refid="{unknown["rawRequirementRefid"]}">'
                f'{unknown["description"] or ""}</requirement></satisfies>'
                f' on member {member.refid} ({member.name})'
            ),
            "status": "orphan",
            "doxygen": {
                "memberRefid": member.refid,
                "compoundRefid": member.compound_refid,
                "requirementRefid": unknown["rawRequirementRefid"],
                "requirementCompoundRefid": None,
                "functionKind": member.kind,
                "definition": member.definition,
                "argsstring": member.argsstring,
                "locationLine": member.line,
                "locationColumn": member.column,
                "bodyStartLine": member.bodystart,
                "bodyEndLine": member.bodyend,
                "bodyFile": member.bodyfile,
                "inRequirementsXml": False,
                "inMemberXml": True,
                "unresolvedRequirementRefid": True,
                "linkDescription": unknown["description"] or None,
            },
        })
    # Re-sort after appending orphans; reassign canonical uid sequence.
    code_locations.sort(key=lambda loc: (
        loc["requirementId"].casefold(), loc["requirementId"], loc["file"], loc["anchorLine"],
        loc["symbol"], loc["doxygen"]["memberRefid"],
    ))
    for index, loc in enumerate(code_locations, start=1):
        loc["uid"] = f"loc-{index:04d}"

    # Derived views, exactly matching engine's definitions.
    covered_ids = {loc["requirementId"] for loc in code_locations if loc["status"] == "linked"}
    gaps = [
        {"requirementId": req.id, "title": req.title, "reason": "no-code-anchor"}
        for req in snapshot.requirements if req.id not in covered_ids
    ]
    orphans = [
        {"requirementId": loc["requirementId"], "file": loc["file"], "line": loc["tagLine"],
         "symbol": loc["symbol"], "uid": loc["uid"], "evidence": loc["evidence"]}
        for loc in code_locations if loc["status"] == "orphan"
    ]
    issues: List[Dict[str, Any]] = []
    for orphan in orphans:
        issues.append({
            "severity": "warning", "code": "ORPHAN_REFERENCE",
            "message": (
                f"Doxygen native reference {orphan['requirementId']} from symbol {orphan['symbol']} "
                f"at {orphan['file']} is not declared in the imported DOORS snapshot"
            ),
            "file": orphan["file"], "line": orphan["line"], "requirementId": orphan["requirementId"],
        })
    for w in warnings:
        issues.append({
            "severity": w["severity"], "code": w["code"], "message": w["message"],
            "file": w["file"], "line": w["line"], "requirementId": w["requirementId"],
        })
    for index, issue in enumerate(issues, start=1):
        issue_with_id = {"id": f"ISSUE-{index:04d}"}
        issue_with_id.update(issue)
        issues[index - 1] = issue_with_id

    # Code file digest support.  Doxygen XML has no source bytes, so without a
    # --code-root we honestly emit null (engine verify's sha256 check will ask
    # for 64 hex; that is an adaptation gap, not something to fabricate).
    code_files: List[Dict[str, Any]] = []
    code_root_path = Path(code_root) if code_root else None
    for rel_file in sorted({loc["file"] for loc in code_locations}, key=lambda s: s.casefold()):
        digest: Optional[str] = None
        size: Optional[int] = None
        if code_root_path is not None:
            candidate = code_root_path / rel_file
            try:
                candidate.resolve().relative_to(code_root_path.resolve())
            except (ValueError, OSError):
                raise BridgeError("CODE_ROOT_ESCAPE", f"member file {rel_file!r} escapes --code-root {code_root_path}")
            try:
                if candidate.is_file():
                    digest = _sha256_file(candidate)
                    size = candidate.stat().st_size
            except OSError as exc:
                raise BridgeError("CODE_FILE_UNREADABLE", f"cannot hash {candidate}: {exc}") from exc
            if digest is None:
                warn(
                    "DOXYGEN_CODE_FILE_UNAVAILABLE",
                    f"code file {rel_file} referenced by Doxygen XML was not found under --code-root; sha256 is null",
                    file=rel_file,
                )
        ext = rel_file.rsplit(".", 1)[-1].lower() if "." in rel_file else ""
        language = "c" if ext in ("c", "h") else "cpp" if ext in ("cpp", "cc", "cxx", "hpp", "hh", "hxx") else "unknown"
        entry: Dict[str, Any] = {"file": rel_file, "sha256": digest, "language": language}
        if size is not None:
            entry["bytes"] = size
        entry["digestState"] = "sha256-code-root-snapshot" if digest else "unavailable-doxygen-xml-only"
        code_files.append(entry)
    if code_root_path is None:
        # Rebuild with warning entries appended (warnings list changed after issues assembly).
        for rel_file in sorted({loc["file"] for loc in code_locations}, key=lambda s: s.casefold()):
            warn(
                "DOXYGEN_CODE_HASH_UNAVAILABLE",
                f"no --code-root supplied: sources.codeFiles sha256 for {rel_file} is null (Doxygen XML carries no source bytes)",
                file=rel_file,
            )

    # Warnings introduced during code-file hashing need to be reflected in
    # issues.  Rebuild issues from the final warning list if necessary.
    if len(issues) != len(orphans) + len(warnings):
        issues = []
        for orphan in orphans:
            issues.append({
                "severity": "warning", "code": "ORPHAN_REFERENCE",
                "message": (
                    f"Doxygen native reference {orphan['requirementId']} from symbol {orphan['symbol']} "
                    f"at {orphan['file']} is not declared in the imported DOORS snapshot"
                ),
                "file": orphan["file"], "line": orphan["line"], "requirementId": orphan["requirementId"],
            })
        for w in warnings:
            issues.append({
                "severity": w["severity"], "code": w["code"], "message": w["message"],
                "file": w["file"], "line": w["line"], "requirementId": w["requirementId"],
            })
        issues = [dict({"id": f"ISSUE-{i:04d}"}, **issue) for i, issue in enumerate(issues, start=1)]

    valid_locations = sum(1 for loc in code_locations if loc["status"] == "linked")
    covered = len(snapshot.requirements) - len(gaps)
    stats = {
        "requirements": len(snapshot.requirements),
        "covered": covered,
        "gaps": len(gaps),
        "coveragePct": _coverage_percentage(covered, len(snapshot.requirements)),
        "validLocations": valid_locations,
        "orphanReferences": len(orphans),
        "totalAnnotations": len(code_locations),
        "issues": len(issues),
    }

    warning_info = _read_warning_log(warning_log)
    catalog_prov = []
    for entry in parsed.catalog_entries:
        catalog_prov.append({
            "id": entry.canonical_id,
            "requirementsXmlRefid": entry.list_refid,
            "compoundRefid": entry.compound_refid,
            "compoundFound": entry.compound_found,
            "doxygenTitle": entry.compound_title or entry.doxygen_title,
            "requirementsXmlTitle": entry.doxygen_title,
            "location": {
                "file": entry.compound_location_file or entry.location_file,
                "line": entry.compound_location_line if entry.compound_location_line is not None else entry.location_line,
            },
            "satisfiedby": [
                {"memberRefid": e.member_refid, "symbolText": e.description, "description": e.description or None}
                for e in entry.satisfiedby
            ],
            "verifiedby": [
                {"memberRefid": e.member_refid, "symbolText": e.description}
                for e in entry.verifiedby
            ],
            "listedInDoorsSnapshot": entry.canonical_id in snapshot_ids,
            "normalizedTextSha256": _sha256_bytes(entry.detailed_text.encode("utf-8")) if entry.compound_found else None,
        })

    doxygen_prov: Dict[str, Any] = {
        "schema": "traceweave.doxygen-bridge/v1",
        "adapter": {"name": ADAPTER_NAME, "version": ADAPTER_VERSION},
        "extractorMode": "doxygen-native-xml",
        "authority": "Doxygen 1.18.0 native requirements XML (<satisfiedby>/<satisfies>); not direct annotation scanning",
        "doxygenVersion": parsed.version,
        "xmlDirectoryLabel": Path(xml_dir).name,
        "xmlFiles": [
            {"file": r.file, "sha256": r.sha256, "bytes": r.bytes, "version": r.version, "role": r.role}
            for r in parsed.files
        ],
        "requirementsXmlSha256": next(r.sha256 for r in parsed.files if r.file == "requirements.xml"),
        "snapshotSha256": snapshot.sha256,
        "requirementCatalog": catalog_prov,
        "edges": edge_provenance,
        "verificationEdges": verification_edges,
        "unresolvedMemberReferences": unresolved_member_refs,
        "unresolvedRequirementWarnings": warning_info["unknownRequirementWarnings"] if warning_info else [],
        "lineSemantics": {
            "anchorLine": "memberdef/location/@line from Doxygen XML (definition/declaration anchor, not the @satisfies tag line)",
            "endLine": "memberdef/location/@bodyend when >= anchorLine, otherwise anchorLine",
            "commentStartLine": None,
            "commentEndLine": None,
            "tagLine": None,
            "tag": "doxygen:satisfies (Doxygen structured relation; original @satisfies vs \\satisfies spelling is not exposed by XML)",
            "note": (
                "Doxygen XML does not expose exact comment span or annotation tag lines "
                "(programlisting omits comment-only lines). Those fields are null by design; "
                "a source scanner cross-check is required to fill them. Do not infer them from anchorLine."
            ),
        },
        "tag": "doxygen:satisfies",
        "relations": {
            "implementationEdges": sum(1 for e in edge_provenance if e["relation"] == "satisfies"),
            "verificationEdges": len(verification_edges),
        },
        "warningLog": warning_info,
        "modelGeneration": {
            "generatedAtPolicy": "explicit --generated-at / SOURCE_DATE_EPOCH, else deterministic epoch default",
            "generatedAtIsWallClock": False,
        },
        "engineAdapterNotes": [
            "traceweave_engine.verify requires positive integer commentStartLine/commentEndLine/tagLine and tag in {@satisfies, \\satisfies, at satisfies}; this model intentionally emits null lines and tag doxygen:satisfies rather than fabricating them.",
            "Doxygen XML carries no source bytes: sources.codeFiles[].sha256 is null unless --code-root is provided.",
        ],
    }

    model: Dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        "profile": MODEL_PROFILE,
        "project": project,
        "generatedAt": generated_at,
        "tool": {
            "name": ENGINE_TOOL_NAME,
            "version": ENGINE_TOOL_VERSION,
            "adapter": {"name": ADAPTER_NAME, "version": ADAPTER_VERSION},
        },
        "sources": {
            "doorsSnapshots": [{
                "file": snapshot.label, "sha256": snapshot.sha256,
                "module": snapshot.module, "moduleVersion": snapshot.module_version,
            }],
            "codeFiles": code_files,
            "doxygenXml": [
                {"file": r.file, "sha256": r.sha256, "bytes": r.bytes, "version": r.version}
                for r in parsed.files
            ],
        },
        "requirements": [
            {"id": r.id, "title": r.title, "text": r.text, "source": dict(r.source)}
            for r in snapshot.requirements
        ],
        "codeLocations": code_locations,
        "issues": issues,
        "gaps": gaps,
        "orphans": orphans,
        "stats": stats,
        "doxygen": doxygen_prov,
    }
    errors = verify_model(model)
    if errors:
        raise BridgeError("INTERNAL_MODEL_INVALID", "built model failed internal verification: " + "; ".join(errors[:5]))
    return model


# --------------------------------------------------------------------------- native model verification


def verify_model(model: Any) -> List[str]:
    """Verify the bridge's native profile (superset of traceweave/v1 shapes).

    This does not pretend to be the engine verifier: native line fields may be
    null.  It re-derives gaps/orphans/stats and checks all bridge invariants.
    """
    errors: List[str] = []
    if not isinstance(model, dict):
        return ["model: top level must be a JSON object"]
    required = ("schemaVersion", "project", "generatedAt", "tool", "sources", "requirements",
                "codeLocations", "issues", "gaps", "orphans", "stats", "doxygen", "profile")
    for key in required:
        if key not in model:
            errors.append(f"model: missing top-level key {key!r}")
    if errors:
        return errors
    if model["schemaVersion"] != SCHEMA_VERSION:
        errors.append(f"schemaVersion: expected {SCHEMA_VERSION!r}")
    if model["profile"] != MODEL_PROFILE:
        errors.append(f"profile: expected {MODEL_PROFILE!r}")
    if not isinstance(model["generatedAt"], str) or not _ISO_UTC_RE.match(model["generatedAt"]):
        errors.append("generatedAt: expected UTC ISO-8601 Z timestamp")
    project = model["project"]
    if not isinstance(project, dict):
        errors.append("project: expected object")
    else:
        for key in ("name", "description", "baseline"):
            if not isinstance(project.get(key), str):
                errors.append(f"project.{key}: expected string")
    tool = model["tool"]
    if not isinstance(tool, dict) or tool.get("name") != ENGINE_TOOL_NAME or not isinstance(tool.get("version"), str):
        errors.append("tool: expected TraceWeave Engine name and version string")
    if not isinstance(model["doxygen"], dict) or model["doxygen"].get("extractorMode") != "doxygen-native-xml":
        errors.append("doxygen.extractorMode: expected 'doxygen-native-xml'")

    sources = model["sources"]
    if not isinstance(sources, dict):
        errors.append("sources: expected object")
        return errors
    snaps = sources.get("doorsSnapshots")
    if not isinstance(snaps, list) or len(snaps) != 1:
        errors.append("sources.doorsSnapshots: expected exactly one snapshot entry")
    else:
        snap = snaps[0]
        if not _safe_relative_posix(snap.get("file")):
            errors.append("sources.doorsSnapshots[0].file: expected safe relative POSIX path")
        if not isinstance(snap.get("sha256"), str) or not _HEX64_RE.match(snap["sha256"]):
            errors.append("sources.doorsSnapshots[0].sha256: expected 64 lower hex")
        for key in ("module", "moduleVersion"):
            if not isinstance(snap.get(key), str):
                errors.append(f"sources.doorsSnapshots[0].{key}: expected string")
    code_files = sources.get("codeFiles")
    declared_files = set()
    if not isinstance(code_files, list):
        errors.append("sources.codeFiles: expected array")
        code_files = []
    for i, cf in enumerate(code_files):
        where = f"sources.codeFiles[{i}]"
        if not isinstance(cf, dict):
            errors.append(f"{where}: expected object"); continue
        if not _safe_relative_posix(cf.get("file")):
            errors.append(f"{where}.file: expected safe relative POSIX path")
        else:
            if cf["file"] in declared_files:
                errors.append(f"{where}.file: duplicate {cf['file']!r}")
            declared_files.add(cf["file"])
        digest = cf.get("sha256")
        if digest is not None and (not isinstance(digest, str) or not _HEX64_RE.match(digest)):
            errors.append(f"{where}.sha256: expected null or 64 lower hex")
        if not isinstance(cf.get("language"), str) or not cf.get("language"):
            errors.append(f"{where}.language: expected non-empty string")
    xml_entries = sources.get("doxygenXml")
    if not isinstance(xml_entries, list) or not any(isinstance(x, dict) and x.get("file") == "requirements.xml" for x in xml_entries):
        errors.append("sources.doxygenXml: expected array including requirements.xml")
    else:
        for i, x in enumerate(xml_entries):
            if not isinstance(x, dict) or not _safe_relative_posix(x.get("file")):
                errors.append(f"sources.doxygenXml[{i}].file: expected safe relative POSIX path")
            elif not isinstance(x.get("sha256"), str) or not _HEX64_RE.match(x["sha256"]):
                errors.append(f"sources.doxygenXml[{i}].sha256: expected 64 lower hex")

    requirements = model["requirements"]
    req_ids: List[str] = []
    if not isinstance(requirements, list):
        errors.append("requirements: expected array")
        requirements = []
    for i, req in enumerate(requirements):
        where = f"requirements[{i}]"
        if not isinstance(req, dict):
            errors.append(f"{where}: expected object"); continue
        for key in ("id", "title", "text", "source"):
            if key not in req:
                errors.append(f"{where}: missing {key!r}")
        if not isinstance(req.get("id"), str) or not req.get("id"):
            errors.append(f"{where}.id: expected non-empty string")
        else:
            if req["id"] in req_ids:
                errors.append(f"{where}.id: duplicate {req['id']!r}")
            req_ids.append(req["id"])
        for key in ("title", "text"):
            if not isinstance(req.get(key), str):
                errors.append(f"{where}.{key}: expected string")
        src = req.get("source")
        if not isinstance(src, dict):
            errors.append(f"{where}.source: expected object")
        else:
            for key in ("kind", "module", "moduleVersion", "absoluteNumber", "objectId", "status", "modified", "file"):
                if not isinstance(src.get(key), str):
                    errors.append(f"{where}.source.{key}: expected string")
            if src.get("kind") != "doors":
                errors.append(f"{where}.source.kind: expected 'doors'")
            if not _safe_relative_posix(src.get("file")):
                errors.append(f"{where}.source.file: expected safe relative POSIX path")
            row = src.get("row")
            if not isinstance(row, int) or isinstance(row, bool) or row < 1:
                errors.append(f"{where}.source.row: expected positive integer")
    req_set = set(req_ids)

    locations = model["codeLocations"]
    if not isinstance(locations, list):
        errors.append("codeLocations: expected array")
        locations = []
    base_fields = ("uid", "requirementId", "file", "symbol", "signature", "anchorLine", "commentStartLine",
                   "commentEndLine", "endLine", "tag", "tagLine", "rawValue", "evidence", "status", "doxygen")
    seen_uids = set()
    for i, loc in enumerate(locations):
        where = f"codeLocations[{i}]"
        if not isinstance(loc, dict):
            errors.append(f"{where}: expected object"); continue
        for key in base_fields:
            if key not in loc:
                errors.append(f"{where}: missing {key!r}")
        uid = loc.get("uid")
        if uid != f"loc-{i + 1:04d}":
            errors.append(f"{where}.uid: expected sequential loc-{i + 1:04d}, got {uid!r}")
        if uid in seen_uids:
            errors.append(f"{where}.uid: duplicate {uid!r}")
        seen_uids.add(uid)
        for key in ("requirementId", "symbol", "signature", "rawValue", "evidence"):
            if not isinstance(loc.get(key), str) or not loc.get(key):
                errors.append(f"{where}.{key}: expected non-empty string")
        if not _safe_relative_posix(loc.get("file")):
            errors.append(f"{where}.file: expected safe relative POSIX path")
        elif loc.get("file") not in declared_files:
            errors.append(f"{where}.file: not listed in sources.codeFiles")
        if loc.get("status") not in ("linked", "orphan"):
            errors.append(f"{where}.status: expected linked/orphan")
        else:
            expected_status = "linked" if loc.get("requirementId") in req_set else "orphan"
            if loc.get("status") != expected_status:
                errors.append(f"{where}.status: inconsistent with requirementId")
        for key in ("commentStartLine", "commentEndLine", "tagLine"):
            if loc.get(key) is not None:
                errors.append(f"{where}.{key}: Doxygen native profile must keep unknown comment/tag lines null")
        for key in ("anchorLine", "endLine"):
            value = loc.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                errors.append(f"{where}.{key}: expected positive integer")
        if isinstance(loc.get("anchorLine"), int) and isinstance(loc.get("endLine"), int):
            if loc["anchorLine"] > loc["endLine"]:
                errors.append(f"{where}: anchorLine > endLine")
        if loc.get("tag") != "doxygen:satisfies":
            errors.append(f"{where}.tag: expected 'doxygen:satisfies'")

    covered = {loc.get("requirementId") for loc in locations if isinstance(loc, dict) and loc.get("status") == "linked"}
    expected_gaps = [{"requirementId": r["id"], "title": r["title"], "reason": "no-code-anchor"}
                     for r in requirements if isinstance(r, dict) and r.get("id") not in covered]
    if model["gaps"] != expected_gaps:
        errors.append("gaps: does not match requirements without linked code location")
    expected_orphans = [
        {"requirementId": loc["requirementId"], "file": loc["file"], "line": loc["tagLine"],
         "symbol": loc["symbol"], "uid": loc["uid"], "evidence": loc["evidence"]}
        for loc in locations if isinstance(loc, dict) and loc.get("status") == "orphan"
    ]
    if model["orphans"] != expected_orphans:
        errors.append("orphans: does not match orphan codeLocations")
    issues = model["issues"]
    if not isinstance(issues, list):
        errors.append("issues: expected array"); issues = []
    for i, issue in enumerate(issues):
        if not isinstance(issue, dict) or issue.get("id") != f"ISSUE-{i + 1:04d}":
            errors.append(f"issues[{i}].id: expected ISSUE-{i + 1:04d}")
        elif issue.get("severity") not in ("info", "warning", "error") or not isinstance(issue.get("message"), str):
            errors.append(f"issues[{i}]: invalid severity/message")
    orphan_issues = [x for x in issues if isinstance(x, dict) and x.get("code") == "ORPHAN_REFERENCE"]
    if [(x.get("file"), x.get("line"), x.get("requirementId")) for x in orphan_issues] != [
        (o["file"], o["line"], o["requirementId"]) for o in expected_orphans
    ]:
        errors.append("issues: ORPHAN_REFERENCE diagnostics do not correspond one-to-one with orphan codeLocations")
    valid_locations = sum(1 for loc in locations if isinstance(loc, dict) and loc.get("status") == "linked")
    n = len(requirements)
    expected_stats = {
        "requirements": n,
        "covered": n - len(expected_gaps),
        "gaps": len(expected_gaps),
        "coveragePct": _coverage_percentage(n - len(expected_gaps), n),
        "validLocations": valid_locations,
        "orphanReferences": len(expected_orphans),
        "totalAnnotations": len(locations),
        "issues": len(issues),
    }
    stats = model["stats"]
    if not isinstance(stats, dict):
        errors.append("stats: expected object")
    else:
        for key, expected in expected_stats.items():
            actual = stats.get(key)
            if key == "coveragePct":
                if not isinstance(actual, (int, float)) or isinstance(actual, bool) or abs(float(actual) - float(expected)) > 1e-9:
                    errors.append(f"stats.{key}: expected {expected!r}, got {actual!r}")
            elif not isinstance(actual, int) or isinstance(actual, bool) or actual != expected:
                errors.append(f"stats.{key}: expected {expected!r}, got {actual!r}")
    return list(dict.fromkeys(errors))


# --------------------------------------------------------------------------- reconciliation report


def _load_model_json(path: Path | str, label: str) -> Tuple[Dict[str, Any], str]:
    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise BridgeError("MODEL_UNREADABLE", f"cannot read {label} model {p}: {exc}") from exc
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise BridgeError("MODEL_INVALID_JSON", f"{label} model {p} is not valid UTF-8 JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("requirements"), list) or not isinstance(data.get("codeLocations"), list):
        raise BridgeError("MODEL_INVALID", f"{label} model {p} is not a traceweave-like object with requirements/codeLocations")
    return data, _sha256_bytes(raw)


def _implementation_map(model: Dict[str, Any], *, linked: bool) -> Dict[str, List[Tuple[str, str]]]:
    result: Dict[str, List[Tuple[str, str]]] = {}
    status = "linked" if linked else "orphan"
    for loc in model.get("codeLocations", []):
        if not isinstance(loc, dict) or loc.get("status") != status:
            continue
        rid = str(loc.get("requirementId", ""))
        result.setdefault(rid, []).append((str(loc.get("symbol", "")), str(loc.get("file", ""))))
    for rid in result:
        result[rid].sort()
    return result


def _counter_diff(a: List[Tuple[str, str]], b: List[Tuple[str, str]]) -> List[Dict[str, Any]]:
    """Items in a not covered by b (multiset)."""
    remaining = Counter(b)
    out: List[Dict[str, Any]] = []
    for item in a:
        if remaining[item] > 0:
            remaining[item] -= 1
        else:
            out.append({"symbol": item[0], "file": item[1]})
    return out


def _stats_view(model: Dict[str, Any]) -> Dict[str, Any]:
    stats = model.get("stats") if isinstance(model.get("stats"), dict) else {}
    keys = ("requirements", "covered", "gaps", "coveragePct", "validLocations", "orphanReferences",
            "totalAnnotations", "issues")
    return {k: stats.get(k) for k in keys}


def compare_models(native_model: Dict[str, Any], direct_model: Dict[str, Any],
                   *, native_sha256: Optional[str] = None, direct_sha256: Optional[str] = None) -> Dict[str, Any]:
    """Compare native Doxygen-derived model with a direct-scanner traceweave model.

    Pure function; produces a deterministic JSON-serialisable reconciliation
    report.  It never changes either model and never asserts that a difference
    is a Doxygen bug: it names counts, missing symbols and a classification.
    """
    native_name = native_model.get("doxygen", {}).get("extractorMode") if isinstance(native_model.get("doxygen"), dict) else None
    if native_name != "doxygen-native-xml":
        raise BridgeError("NATIVE_MODEL_NOT_DOXYGEN", "left/native model has no doxygen.extractorMode == 'doxygen-native-xml'")
    native_reqs = {str(r.get("id")): r for r in native_model.get("requirements", []) if isinstance(r, dict)}
    direct_reqs = {str(r.get("id")): r for r in direct_model.get("requirements", []) if isinstance(r, dict)}
    all_ids = sorted(set(native_reqs) | set(direct_reqs), key=lambda s: (s.casefold(), s))
    native_impl = _implementation_map(native_model, linked=True)
    direct_impl = _implementation_map(direct_model, linked=True)
    rows: List[Dict[str, Any]] = []
    mismatch_count = 0
    native_fewer_count = 0
    for rid in all_ids:
        n_list = native_impl.get(rid, [])
        d_list = direct_impl.get(rid, [])
        missing_native = _counter_diff(d_list, n_list)
        extra_native = _counter_diff(n_list, d_list)
        if n_list == d_list:
            status = "match"
            classification = "match"
            warning = None
        else:
            mismatch_count += 1
            if len(n_list) < len(d_list) and missing_native:
                status = "mismatch"
                classification = "native_fewer_than_direct"
                native_fewer_count += 1
                lost = ", ".join(f"{x['symbol']} ({x['file']})" for x in missing_native)
                warning = (
                    f"Doxygen native reports {len(n_list)} implementation location(s) for {rid} "
                    f"vs {len(d_list)} by direct scanner; missing in native: {lost}. "
                    "Check for unsupported multi-ID tags (Doxygen 1.18 native keeps only the first ID per @satisfies line) "
                    "or native/toolchain differences."
                )
            else:
                status = "mismatch"
                classification = "count_or_symbol_difference"
                warning = (
                    f"Doxygen native reports {len(n_list)} implementation location(s) for {rid} "
                    f"vs {len(d_list)} by direct scanner; missing in native: {len(missing_native)}, extra in native: {len(extra_native)}."
                )
        rows.append({
            "requirementId": rid,
            "title": direct_reqs.get(rid, native_reqs.get(rid, {})).get("title"),
            "nativeFound": rid in native_reqs,
            "directFound": rid in direct_reqs,
            "nativeValidLocations": len(n_list),
            "directValidLocations": len(d_list),
            "deltaValidLocations": len(n_list) - len(d_list),
            "nativeSymbols": [x[0] for x in n_list],
            "directSymbols": [x[0] for x in d_list],
            "missingInNative": missing_native,
            "extraInNative": extra_native,
            "nativeIsGap": len(n_list) == 0,
            "directIsGap": len(d_list) == 0,
            "status": status,
            "classification": classification,
            "warning": warning,
        })

    native_orphans = [o for o in native_model.get("orphans", []) if isinstance(o, dict)]
    direct_orphans = [o for o in direct_model.get("orphans", []) if isinstance(o, dict)]
    n_orph_pairs = [(str(o.get("symbol", "")), str(o.get("file", ""))) for o in native_orphans]
    d_orph_pairs = [(str(o.get("symbol", "")), str(o.get("file", ""))) for o in direct_orphans]

    ns = _stats_view(native_model)
    ds = _stats_view(direct_model)
    delta_stats = {k: (ns[k] - ds[k]) if isinstance(ns.get(k), (int, float)) and isinstance(ds.get(k), (int, float)) else None
                   for k in ns}
    total_warnings = sum(1 for r in rows if r["warning"])
    report = {
        "schemaVersion": RECONCILIATION_SCHEMA,
        "purpose": "Differential reconciliation: native Doxygen 1.18 XML bridge vs direct annotation scanner traceweave/v1 model",
        "inputs": {
            "nativeModelSha256": native_sha256,
            "directModelSha256": direct_sha256,
            "nativeDoxygenVersion": native_model.get("doxygen", {}).get("doxygenVersion"),
            "nativeExtractorMode": native_name,
            "directExtractorMode": "direct-annotation-scanner" if not direct_model.get("doxygen") else "unknown-or-doxygen",
        },
        "summary": {
            "requirementsCompared": len(all_ids),
            "matchedRequirements": len(all_ids) - mismatch_count,
            "mismatchedRequirements": mismatch_count,
            "nativeFewerThanDirect": native_fewer_count,
            "warnings": total_warnings,
            "nativeValidLocations": ns.get("validLocations"),
            "directValidLocations": ds.get("validLocations"),
            "deltaValidLocations": (ns.get("validLocations") - ds.get("validLocations"))
            if isinstance(ns.get("validLocations"), int) and isinstance(ds.get("validLocations"), int) else None,
            "nativeOrphanReferences": ns.get("orphanReferences"),
            "directOrphanReferences": ds.get("orphanReferences"),
            "orphanReferencesMatchBySymbolAndFile": sorted(n_orph_pairs) == sorted(d_orph_pairs),
        },
        "stats": {"native": ns, "direct": ds, "deltaNativeMinusDirect": delta_stats},
        "requirements": rows,
        "orphanReferences": {
            "native": [
                {"requirementId": o.get("requirementId"), "symbol": o.get("symbol"), "file": o.get("file"), "uid": o.get("uid")}
                for o in native_orphans
            ],
            "direct": [
                {"requirementId": o.get("requirementId"), "symbol": o.get("symbol"), "file": o.get("file"), "uid": o.get("uid")}
                for o in direct_orphans
            ],
            "matchedBySymbolAndFile": sorted(set(n_orph_pairs) & set(d_orph_pairs)),
            "nativeOnlyBySymbolAndFile": sorted(Counter(n_orph_pairs) - Counter(d_orph_pairs)),
            "directOnlyBySymbolAndFile": sorted(Counter(d_orph_pairs) - Counter(n_orph_pairs)),
            "note": (
                "An undeclared requirement has no Doxygen requirement compound, so native orphan requirementId is the raw "
                "derived refid from member XML (e.g. requirement__...); it is not decoded. The optional Doxygen warning log "
                "may name the original ID."
            ),
        },
        "missingInNativeSummary": [
            {"requirementId": r["requirementId"], "missing": r["missingInNative"], "warning": r["warning"]}
            for r in rows if r["missingInNative"]
        ],
        "knownNativeSemantics": [
            "Doxygen 1.18 native @satisfies accepts one requirement ID per command; a comma/space separated second ID is treated as link description text and produces no second structured edge.",
            "Doxygen XML lacks exact @satisfies tag line and comment span; native model emits null for tagLine/commentStartLine/commentEndLine.",
            "Doxygen warns 'Reference to unknown requirement ... found' but default WARN_AS_ERROR=NO keeps rc=0; native XML still stores the dangling <requirement refid> in the member.",
        ],
        "informationalOnly": True,
    }
    return report


# --------------------------------------------------------------------------- CLI


def _cmd_build(args: argparse.Namespace) -> int:
    snap_label = args.snapshot_label
    model = build_model(
        args.snapshot, args.doxygen_xml, code_root=args.code_root, project_json=args.project_json,
        snapshot_label=snap_label, generated_at=args.generated_at, warning_log=args.warning_log,
        max_xml_bytes=args.max_xml_bytes, max_xml_files=args.max_xml_files,
    )
    text = dump_json_text(model)
    _write_text_atomic(Path(args.out), text)
    sha = _sha256_bytes(text.encode("utf-8"))
    print(
        f"built {len(model['requirements'])} requirement(s), {model['stats']['validLocations']} linked location(s), "
        f"{model['stats']['gaps']} gap(s), {model['stats']['orphanReferences']} orphan reference(s) -> {args.out} "
        f"(sha256 {sha})"
    )
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    native, nsha = _load_model_json(args.native, "native")
    direct, dsha = _load_model_json(args.direct, "direct")
    report = compare_models(native, direct, native_sha256=nsha, direct_sha256=dsha)
    text = dump_json_text(report)
    _write_text_atomic(Path(args.out), text)
    summary = report["summary"]
    print(
        f"compared {summary['requirementsCompared']} requirements: {summary['matchedRequirements']} match, "
        f"{summary['mismatchedRequirements']} mismatch; native valid {summary['nativeValidLocations']} vs direct "
        f"{summary['directValidLocations']}; native orphans {summary['nativeOrphanReferences']} vs direct "
        f"{summary['directOrphanReferences']} -> {args.out}"
    )
    if args.strict:
        failed = (
            summary["mismatchedRequirements"] > 0
            or summary["nativeValidLocations"] != summary["directValidLocations"]
            or summary["nativeOrphanReferences"] != summary["directOrphanReferences"]
            or not summary["orphanReferencesMatchBySymbolAndFile"]
        )
        return 1 if failed else 0
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    model, _sha = _load_model_json(args.model, "model")
    errors = verify_model(model)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        print(f"FAILED: {len(errors)} problem(s) in {args.model}", file=sys.stderr)
        return 1
    print(
        f"OK: {args.model} (native Doxygen profile: {len(model['requirements'])} requirements, "
        f"{model['stats']['validLocations']} linked locations, {model['stats']['gaps']} gaps, "
        f"{model['stats']['orphanReferences']} orphan references; comment/tag lines intentionally null)"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tw-doxygen-bridge",
        description="Offline adapter: DOORS CSV snapshot + Doxygen 1.18 native requirements XML -> traceweave/v1 JSON.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {ADAPTER_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    b = sub.add_parser("build", help="build canonical traceweave/v1-like model from DOORS CSV + Doxygen XML")
    b.add_argument("--snapshot", required=True, metavar="CSV", help="controlled DOORS nine-column CSV snapshot")
    b.add_argument("--doxygen-xml", required=True, metavar="DIR", help="Doxygen XML_OUTPUT directory containing requirements.xml")
    b.add_argument("--out", required=True, metavar="MODEL.json", help="output model path (atomic; not overwritten on failure)")
    b.add_argument("--code-root", default=None, metavar="DIR", help="optional source root used only to compute SHA-256 of member files")
    b.add_argument("--project-json", default=None, metavar="FILE", help="optional project metadata JSON (object or {project:{...}})")
    b.add_argument("--snapshot-label", default=None, metavar="REL", help="sources entry label for snapshot (default: relative to CWD or basename)")
    b.add_argument("--generated-at", default=None, metavar="UTC", help="override deterministic generatedAt (default SOURCE_DATE_EPOCH or epoch)")
    b.add_argument("--warning-log", default=None, metavar="FILE", help="optional Doxygen warning log to hash/capture unknown-reference warnings")
    b.add_argument("--max-xml-bytes", type=int, default=DEFAULT_MAX_XML_BYTES, metavar="N", help="per-XML-file size limit (default 8388608)")
    b.add_argument("--max-xml-files", type=int, default=DEFAULT_MAX_XML_FILES, metavar="N", help="max .xml files in directory (default 5000)")
    b.set_defaults(func=_cmd_build)

    c = sub.add_parser("compare", help="reconcile native Doxygen model vs direct-scanner traceweave/v1 model")
    c.add_argument("--native", required=True, metavar="MODEL.json", help="model built by this bridge (doxygen.extractorMode present)")
    c.add_argument("--direct", required=True, metavar="MODEL.json", help="direct-scanner traceweave/v1 model (e.g. engine build/demo)")
    c.add_argument("--out", required=True, metavar="REPORT.json", help="reconciliation report output path")
    c.add_argument("--strict", action="store_true", help="exit 1 if any requirement/location/orphan count differs (CI gate)")
    c.set_defaults(func=_cmd_compare)

    v = sub.add_parser("verify", help="verify bridge-native model invariants (null tag lines allowed)")
    v.add_argument("--model", required=True, metavar="MODEL.json")
    v.set_defaults(func=_cmd_verify)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except BridgeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: [OS_ERROR] {exc}", file=sys.stderr)
        return 2


__all__ = [
    "ADAPTER_NAME", "ADAPTER_VERSION", "BridgeError", "build_model", "compare_models",
    "dump_json_text", "load_doors_snapshot", "main", "parse_doxygen_xml", "verify_model",
]
