"""Input loading and normalization for the onboarding handoff generator.

Three inputs are accepted:

* a ``traceweave.project-scan/v1`` CMake project scan (see ``project_import/README.md``);
* a canonical ``traceweave/v1`` evidence model produced by the frozen engine;
* optionally, an explicit human review-decisions file (JSON or CSV).

All three are parsed as *data*. Nothing here executes a configured build, calls
DOORS, or trusts annotations from excluded sources as evidence.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import stat
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import (
    ALL_DISPOSITIONS,
    DECISIONS_SCHEMA,
    DISP_UNREVIEWED,
    EVIDENCE_SCHEMA,
    KNOWN_DISPOSITIONS,
    SCAN_SCHEMA,
)
from .errors import OnboardingError

MAX_SCAN_BYTES = 64 * 1024 * 1024
MAX_EVIDENCE_BYTES = 256 * 1024 * 1024
MAX_DECISIONS_BYTES = 4 * 1024 * 1024
MAX_ID_LEN = 256
MAX_PATH_LEN = 1024
MAX_NOTE_LEN = 2000
MAX_REVIEWER_LEN = 200

_ID_CTRL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")


# ---------------------------------------------------------------------------
# low-level safe readers
# ---------------------------------------------------------------------------


def read_regular_file(path: str, label: str, max_bytes: int) -> bytes:
    """Read a regular file (symlinks allowed for explicit input paths) with a cap."""
    if not isinstance(path, str) or not path or "\x00" in path:
        raise OnboardingError("E_INPUT_PATH", f"{label}: invalid input path")
    try:
        st = os.stat(path)
    except OSError as exc:
        raise OnboardingError("E_INPUT_UNREADABLE", f"{label}: cannot stat {path!r}: {exc.strerror}") from None
    if not stat.S_ISREG(st.st_mode):
        raise OnboardingError("E_INPUT_NOT_REGULAR", f"{label}: not a regular file: {path!r}")
    if st.st_size > max_bytes:
        raise OnboardingError("E_INPUT_TOO_LARGE", f"{label}: file is {st.st_size} bytes; limit is {max_bytes}")
    try:
        with open(path, "rb") as fh:
            raw = fh.read(max_bytes + 1)
    except OSError as exc:
        raise OnboardingError("E_INPUT_UNREADABLE", f"{label}: cannot read {path!r}: {exc.strerror}") from None
    if len(raw) > max_bytes:
        raise OnboardingError("E_INPUT_TOO_LARGE", f"{label}: exceeds {max_bytes} bytes")
    return raw


def _reject_constant(token: str) -> Any:
    raise ValueError(f"non-finite JSON constant {token!r} is not allowed")


def strict_json_loads(text: str, label: str) -> Any:
    try:
        return json.loads(text, parse_constant=_reject_constant)
    except OnboardingError:
        raise
    except (ValueError, RecursionError) as exc:
        raise OnboardingError("E_JSON_INVALID", f"{label}: not valid strict JSON: {str(exc)[:160]}") from None


def strict_json_bytes(raw: bytes, label: str) -> Any:
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    try:
        text = raw.decode("utf-8", "strict")
    except UnicodeDecodeError as exc:
        raise OnboardingError("E_ENCODING", f"{label}: not UTF-8: {exc.reason} at byte {exc.start}") from None
    if "\x00" in text:
        raise OnboardingError("E_NUL_BYTE", f"{label}: contains a NUL character")
    return strict_json_loads(text, label)


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _short(value: Any, limit: int = 80) -> str:
    text = repr(value)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _require_dict(value: Any, label: str, code: str = "E_FIELD_TYPE") -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise OnboardingError(code, f"{label}: expected an object")
    return value


def _require_list(value: Any, label: str, code: str = "E_FIELD_TYPE") -> List[Any]:
    if not isinstance(value, list):
        raise OnboardingError(code, f"{label}: expected an array")
    return value


def _optional_str(obj: Dict[str, Any], key: str, label: str, default: str = "") -> str:
    value = obj.get(key, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise OnboardingError("E_FIELD_TYPE", f"{label}.{key}: expected a string")
    return value


def _has_ctrl(text: str) -> bool:
    return bool(_ID_CTRL_RE.search(text))


def _check_requirement_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OnboardingError("E_ID_INVALID", f"{label}: requirement/reference ID must be a non-empty string")
    if len(value) > MAX_ID_LEN:
        raise OnboardingError("E_ID_INVALID", f"{label}: ID longer than {MAX_ID_LEN} characters")
    if _has_ctrl(value) or value != value.strip():
        raise OnboardingError("E_ID_INVALID", f"{label}: ID contains control characters or surrounding whitespace")
    return value


def _clean_text(value: Any, label: str, limit: int = MAX_NOTE_LEN) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise OnboardingError("E_FIELD_TYPE", f"{label}: expected a string")
    if _has_ctrl(value.replace("\n", "").replace("\r", "").replace("\t", "")):
        raise OnboardingError("E_TEXT_INVALID", f"{label}: contains disallowed control characters")
    return value[:limit]


# ---------------------------------------------------------------------------
# CMake project scan (project_import)
# ---------------------------------------------------------------------------


def _reason_label(reason: str, scope: str) -> str:
    """Human-readable Chinese gloss for a stable scan reason code (best effort)."""
    r = (reason or "").lower()
    s = (scope or "").lower()
    if "test" in r or s == "test":
        return "测试源码：未纳入当前配置的追溯证据"
    if "generated" in r or s == "generated":
        return "生成源码：不作为人工追溯证据"
    if "toolchain" in r or s == "toolchain":
        return "工具链/系统源码：不纳入追溯证据"
    if any(tok in r for tok in ("not-in", "not_in", "not-compiled", "not_compiled", "not-selected", "outside", "inactive", "excluded")):
        return "不在当前编译配置的编译数据库中（未编译或属于非激活配置）"
    if "header" in r or "unused" in r:
        return "未被当前配置的编译目标引用（未纳入证据）"
    return "被当前编译配置排除，不计入证据"


def _norm_source_entry(entry: Any, label: str, *, included: bool) -> Dict[str, Any]:
    obj = _require_dict(entry, label, "E_SCAN_SOURCE_INVALID")
    file_value = obj.get("file", obj.get("path"))
    if not isinstance(file_value, str) or not file_value.strip() or len(file_value) > MAX_PATH_LEN or _has_ctrl(file_value):
        raise OnboardingError("E_SCAN_SOURCE_INVALID", f"{label}.file: expected a non-empty relative path string")
    ann = obj.get("annotations", [])
    if ann is None:
        ann = []
    if not isinstance(ann, list):
        raise OnboardingError("E_SCAN_SOURCE_INVALID", f"{label}.annotations: expected an array")
    hint_ids: List[str] = []
    for k, a in enumerate(ann):
        if not isinstance(a, dict):
            continue
        ids = a.get("llrIds", [])
        if isinstance(ids, list):
            for i in ids:
                if isinstance(i, str) and i and not _has_ctrl(i) and len(i) <= MAX_ID_LEN and i not in hint_ids:
                    hint_ids.append(i)
    targets = obj.get("targets", [])
    roles = obj.get("roles", [])
    langs = obj.get("languages", obj.get("language", []))
    if isinstance(langs, str):
        langs = [langs]
    out = {
        "file": file_value,
        "roles": [str(x) for x in roles if isinstance(x, str)] if isinstance(roles, list) else [],
        "languages": [str(x) for x in langs if isinstance(x, str)] if isinstance(langs, list) else [],
        "targets": [str(x) for x in targets if isinstance(x, str)] if isinstance(targets, list) else [],
        "scope": obj.get("scope") if isinstance(obj.get("scope"), str) else "",
        "included": included,
        "reason": obj.get("reason") if isinstance(obj.get("reason"), str) else ("included" if included else "excluded"),
        "annotationHintCount": len(ann),
        "annotationHintIds": sorted(hint_ids),
    }
    return out


def normalize_scan(root: Any, raw: bytes) -> Dict[str, Any]:
    """Normalize the subset of a project scan that the handoff needs.

    Shape follows ``traceweave.project-scan/v1`` from ``project_import/README.md``:
    top-level ``includedSources[]`` / ``excludedSources[]`` are the authoritative
    groups; each entry is the same object as in ``sources[]``.
    """
    if not isinstance(root, dict):
        raise OnboardingError("E_SCAN_INVALID", "scan: top-level JSON value must be an object")
    schema = root.get("schemaVersion")
    if schema != SCAN_SCHEMA:
        raise OnboardingError("E_SCAN_SCHEMA", f"scan.schemaVersion: expected {SCAN_SCHEMA!r}, got {_short(schema)}")

    project_raw = root.get("project", {})
    project_raw = _require_dict(project_raw, "scan.project", "E_SCAN_INVALID")
    project_name = project_raw.get("name") if isinstance(project_raw.get("name"), str) else ""
    project_desc = project_raw.get("description") if isinstance(project_raw.get("description"), str) else ""

    inc_raw = root.get("includedSources")
    exc_raw = root.get("excludedSources")
    if inc_raw is None and exc_raw is None:
        sources = _require_list(root.get("sources"), "scan.sources", "E_SCAN_INVALID")
        inc_raw = [s for s in sources if isinstance(s, dict) and s.get("included") is True]
        exc_raw = [s for s in sources if isinstance(s, dict) and s.get("included") is False]
    if inc_raw is None or exc_raw is None:
        raise OnboardingError("E_SCAN_INVALID", "scan: includedSources and excludedSources must both be present")
    inc_raw = _require_list(inc_raw, "scan.includedSources", "E_SCAN_INVALID")
    exc_raw = _require_list(exc_raw, "scan.excludedSources", "E_SCAN_INVALID")

    included: Dict[str, Dict[str, Any]] = {}
    for i, entry in enumerate(inc_raw):
        norm = _norm_source_entry(entry, f"scan.includedSources[{i}]", included=True)
        if norm["file"] in included:
            continue  # identical duplicate listing: de-duplicate by file
        included[norm["file"]] = norm
    excluded: Dict[str, Dict[str, Any]] = {}
    for i, entry in enumerate(exc_raw):
        norm = _norm_source_entry(entry, f"scan.excludedSources[{i}]", included=False)
        if norm["file"] in excluded:
            continue
        excluded[norm["file"]] = norm
    overlap = sorted(set(included) & set(excluded))
    if overlap:
        raise OnboardingError("E_SCAN_INCONSISTENT", f"scan: source listed as both included and excluded: {_short(overlap[0])}")

    cfg_raw = root.get("config", {})
    cfg = cfg_raw if isinstance(cfg_raw, dict) else {}
    cmake_raw = root.get("cmake", {})
    cmake = cmake_raw if isinstance(cmake_raw, dict) else {}
    config_name = ""
    # The preset identifies the build configuration (e.g. adm-ext-diag); configName
    # in a real scan is only the multi-config build type (Release/Debug).
    for key in ("preset", "name", "configName"):
        v = cfg.get(key)
        if isinstance(v, str) and v.strip():
            config_name = v.strip()
            break
    if not config_name:
        for key in ("preset", "configName", "name", "buildType", "build_type"):
            v = cmake.get(key)
            if isinstance(v, str) and v.strip():
                config_name = v.strip()
                break
    if not config_name:
        config_name = "default"

    def _str_or_none(v: Any) -> Optional[str]:
        return v if isinstance(v, str) else None

    defines_raw = cfg.get("defines")
    config_detail: Dict[str, Any] = {
        "preset": _str_or_none(cfg.get("preset")) or _str_or_none(cmake.get("preset")),
        "configName": _str_or_none(cfg.get("configName")),
        "buildType": _str_or_none(cfg.get("buildType")) or _str_or_none(cmake.get("buildType")) or _str_or_none(cmake.get("build_type")),
        "generator": _str_or_none(cmake.get("generator")),
        "compiler": _str_or_none(cfg.get("compiler")),
        "defines": defines_raw if isinstance(defines_raw, (list, dict)) else [],
        "binaryDir": _str_or_none(cmake.get("binaryDir")) or _str_or_none(cmake.get("binary_dir")),
        "cmakeVersion": _str_or_none(cmake.get("version")),
        "system": _str_or_none(cmake.get("system")),
    }

    targets_raw = root.get("targets", [])
    targets_all: List[Dict[str, Any]] = []
    if isinstance(targets_raw, list):
        for t in targets_raw:
            if not isinstance(t, dict):
                continue
            name = t.get("name")
            if not isinstance(name, str) or not name:
                continue
            inc = t.get("included")
            if not isinstance(inc, bool):
                inc = not str(t.get("reason", "")).lower().startswith(("excluded", "not-", "not_"))
            targets_all.append(
                {
                    "name": name,
                    "type": _str_or_none(t.get("type")),
                    "scope": _str_or_none(t.get("scope")),
                    "included": inc,
                    "reason": _str_or_none(t.get("reason")) or ("included" if inc else "excluded"),
                }
            )
    included_targets = sorted({t["name"] for t in targets_all if t["included"]}, key=_natural_key)
    excluded_targets = sorted(
        (
            {
                "name": t["name"],
                "type": t["type"],
                "scope": t["scope"],
                "reason": t["reason"],
                "reasonLabel": _reason_label(t["reason"], t.get("scope") or ""),
            }
            for t in targets_all
            if not t["included"]
        ),
        key=lambda t: _natural_key(t["name"]),
    )

    inc_sorted = sorted(included.values(), key=lambda s: _natural_key(s["file"]))
    exc_sorted = sorted(excluded.values(), key=lambda s: _natural_key(s["file"]))
    return {
        "sha256": _sha256(raw),
        "project": {"name": project_name, "description": project_desc, "sourceDir": project_raw.get("sourceDir")},
        "generatedAt": root.get("generatedAt") if isinstance(root.get("generatedAt"), str) else None,
        "config": config_name,
        "configDetail": config_detail,
        "includedSources": [s["file"] for s in inc_sorted],
        "includedSourceDetails": inc_sorted,
        "excludedSources": [
            {k: v for k, v in s.items() if k not in ("reasonLabel",)}
            | {"reasonLabel": _reason_label(s["reason"], s["scope"])}
            for s in exc_sorted
        ],
        "targets": included_targets,
        "excludedTargets": excluded_targets,
    }


def natural_key(value: Any) -> Tuple[Any, ...]:
    return _natural_key(value)


def _natural_key(value: Any) -> Tuple[Any, ...]:
    text = str(value)
    parts = re.split(r"(\d+)", text)
    out: List[Tuple[int, Any]] = []
    for p in parts:
        if p == "":
            continue
        if p.isdigit():
            out.append((0, int(p)))
        else:
            out.append((1, p))
    return tuple(out)


# ---------------------------------------------------------------------------
# canonical evidence model (engine traceweave/v1)
# ---------------------------------------------------------------------------


def normalize_evidence(root: Any, raw: bytes, filename: str = "") -> Dict[str, Any]:
    if not isinstance(root, dict):
        raise OnboardingError("E_EVIDENCE_INVALID", "evidence: top-level JSON value must be an object")
    schema = root.get("schemaVersion")
    if schema != EVIDENCE_SCHEMA:
        raise OnboardingError("E_EVIDENCE_SCHEMA", f"evidence.schemaVersion: expected {EVIDENCE_SCHEMA!r}, got {_short(schema)}")

    project_raw = root.get("project", {})
    if not isinstance(project_raw, dict):
        raise OnboardingError("E_EVIDENCE_INVALID", "evidence.project: expected an object")
    project: Dict[str, Any] = {}
    for key in ("id", "name", "englishName", "description", "baseline", "snapshotDate", "targetStandardProfile"):
        v = project_raw.get(key)
        if isinstance(v, str):
            project[key] = v
    if not project.get("name"):
        project["name"] = project.get("id") or "未命名项目"

    req_raw = _require_list(root.get("requirements"), "evidence.requirements", "E_EVIDENCE_INVALID")
    requirements: Dict[str, Dict[str, Any]] = {}
    for i, r in enumerate(req_raw):
        label = f"evidence.requirements[{i}]"
        if not isinstance(r, dict):
            raise OnboardingError("E_EVIDENCE_INVALID", f"{label}: expected an object")
        rid = _check_requirement_id(r.get("id"), label + ".id")
        if rid in requirements:
            raise OnboardingError("E_EVIDENCE_INCONSISTENT", f"{label}: duplicate requirement ID {_short(rid)}")
        title_raw = r.get("title", "")
        title = title_raw if isinstance(title_raw, str) else ""
        src_raw = r.get("source", {})
        src = src_raw if isinstance(src_raw, dict) else {}
        status = src.get("status") if isinstance(src.get("status"), str) else ""
        module = src.get("module") if isinstance(src.get("module"), str) else ""
        module_version = src.get("moduleVersion") if isinstance(src.get("moduleVersion"), str) else ""
        requirements[rid] = {
            "id": rid,
            "title": title,
            "doorsStatus": status,
            "module": module,
            "moduleVersion": module_version,
            "absoluteNumber": src.get("absoluteNumber") if isinstance(src.get("absoluteNumber"), str) else "",
            "objectId": src.get("objectId") if isinstance(src.get("objectId"), str) else "",
            "sourceKind": src.get("kind") if isinstance(src.get("kind"), str) else "",
            "sourceFile": src.get("file") if isinstance(src.get("file"), str) else "",
            "sourceRow": src.get("row") if isinstance(src.get("row"), int) and not isinstance(src.get("row"), bool) else None,
        }

    loc_raw = _require_list(root.get("codeLocations"), "evidence.codeLocations", "E_EVIDENCE_INVALID")
    locations: List[Dict[str, Any]] = []
    seen_sites: set = set()
    duplicates_removed = 0
    for i, loc in enumerate(loc_raw):
        label = f"evidence.codeLocations[{i}]"
        if not isinstance(loc, dict):
            raise OnboardingError("E_EVIDENCE_INVALID", f"{label}: expected an object")
        rid = _check_requirement_id(loc.get("requirementId"), label + ".requirementId")
        status = loc.get("status")
        if status not in ("linked", "orphan"):
            raise OnboardingError("E_EVIDENCE_INVALID", f"{label}.status: expected 'linked' or 'orphan', got {_short(status)}")
        file_value = loc.get("file")
        if not isinstance(file_value, str) or not file_value or len(file_value) > MAX_PATH_LEN or _has_ctrl(file_value):
            raise OnboardingError("E_EVIDENCE_INVALID", f"{label}.file: expected a non-empty path string")
        tag_line = loc.get("tagLine", loc.get("line"))
        if not isinstance(tag_line, int) or isinstance(tag_line, bool) or tag_line < 1:
            raise OnboardingError("E_EVIDENCE_INVALID", f"{label}.tagLine: expected a positive integer")
        anchor_line = loc.get("anchorLine", tag_line)
        if not isinstance(anchor_line, int) or isinstance(anchor_line, bool) or anchor_line < 1:
            raise OnboardingError("E_EVIDENCE_INVALID", f"{label}.anchorLine: expected a positive integer")
        symbol = loc.get("symbol", "")
        if symbol is None:
            symbol = ""
        if not isinstance(symbol, str):
            raise OnboardingError("E_EVIDENCE_INVALID", f"{label}.symbol: expected a string")
        evidence = loc.get("evidence", "")
        if evidence is None:
            evidence = ""
        if not isinstance(evidence, str):
            raise OnboardingError("E_EVIDENCE_INVALID", f"{label}.evidence: expected a string")
        uid_raw = loc.get("uid")
        uid = uid_raw if isinstance(uid_raw, str) and uid_raw else f"loc-auto-{i + 1:04d}"
        tag = loc.get("tag") if isinstance(loc.get("tag"), str) else ""
        raw_value = loc.get("rawValue") if isinstance(loc.get("rawValue"), str) else rid

        if status == "linked" and rid not in requirements:
            raise OnboardingError("E_EVIDENCE_INCONSISTENT", f"{label}: linked location references unknown requirement {_short(rid)}")
        if status == "orphan" and rid in requirements:
            raise OnboardingError(
                "E_EVIDENCE_INCONSISTENT",
                f"{label}: orphan status but {_short(rid)} exists in requirements; rebuild/verify the evidence model",
            )
        key = (rid, status, file_value, tag_line, anchor_line, symbol, evidence)
        if key in seen_sites:
            duplicates_removed += 1
            continue
        seen_sites.add(key)
        locations.append(
            {
                "uid": uid,
                "requirementId": rid,
                "file": file_value,
                "symbol": symbol,
                "anchorLine": anchor_line,
                "tagLine": tag_line,
                "evidence": evidence,
                "tag": tag,
                "rawValue": raw_value,
                "status": status,
            }
        )

    code_contents_raw = root.get("codeContents", {})
    code_contents: Dict[str, str] = {}
    if isinstance(code_contents_raw, dict):
        for k, v in code_contents_raw.items():
            if isinstance(k, str) and isinstance(v, str) and len(code_contents) < 5000:
                code_contents[k] = v

    snapshots: List[Dict[str, Any]] = []
    sources_raw = root.get("sources", {})
    if isinstance(sources_raw, dict) and isinstance(sources_raw.get("doorsSnapshots"), list):
        for s in sources_raw["doorsSnapshots"]:
            if not isinstance(s, dict):
                continue
            snapshots.append(
                {
                    "file": s.get("file") if isinstance(s.get("file"), str) else "",
                    "module": s.get("module") if isinstance(s.get("module"), str) else "",
                    "moduleVersion": s.get("moduleVersion") if isinstance(s.get("moduleVersion"), str) else "",
                    "sha256": s.get("sha256") if isinstance(s.get("sha256"), str) else None,
                }
            )
    return {
        "sha256": _sha256(raw),
        "filename": filename,
        "project": project,
        "requirements": requirements,
        "locations": locations,
        "codeContents": code_contents,
        "snapshots": snapshots,
        "duplicateSitesRemoved": duplicates_removed,
        "demo": root.get("demo") if isinstance(root.get("demo"), bool) else None,
        "generatedAt": root.get("generatedAt") if isinstance(root.get("generatedAt"), str) else None,
    }


# ---------------------------------------------------------------------------
# explicit human review decisions (optional)
# ---------------------------------------------------------------------------


def _normalize_header(name: str) -> str:
    return re.sub(r"[\s_\-]+", "", name.strip().lower())


def _parse_disposition(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OnboardingError("E_DECISION_INVALID", f"{label}: disposition must be a non-empty string")
    d = value.strip().lower()
    if d not in ALL_DISPOSITIONS:
        allowed = ", ".join(ALL_DISPOSITIONS)
        raise OnboardingError("E_DECISION_INVALID", f"{label}: unknown disposition {_short(value)}; allowed: {allowed}")
    return d


def _norm_decision(raw: Any, label: str) -> Dict[str, str]:
    if not isinstance(raw, dict):
        raise OnboardingError("E_DECISION_INVALID", f"{label}: expected an object or a disposition string")
    if "disposition" in raw or "decision" in raw:
        disposition_raw = raw.get("disposition", raw.get("decision"))
    else:
        disposition_raw = raw.get("Disposition", raw.get("Decision"))
    disposition = _parse_disposition(disposition_raw, label)
    note = _clean_text(raw.get("note", raw.get("Note", "")), label + ".note")
    reviewer = _clean_text(raw.get("reviewer", raw.get("Reviewer", "")), label + ".reviewer", MAX_REVIEWER_LEN)
    return {"disposition": disposition, "note": note, "reviewer": reviewer}


def parse_decisions(raw: bytes, suffix: str) -> Tuple[Dict[str, Dict[str, str]], str]:
    """Parse JSON or CSV decisions. Returns (sorted-by-ID dict, sha256 of raw bytes)."""
    suffix = (suffix or "").lower()
    records: Dict[str, Dict[str, str]] = {}
    if suffix == ".json":
        root = strict_json_bytes(raw, "review decisions")
        meta_keys = {"schema", "generatedAt", "reviewer", "reviewedBy", "note", "description"}
        inner: Any = root
        if isinstance(root, dict):
            if "schema" in root and root.get("schema") not in (None, DECISIONS_SCHEMA):
                raise OnboardingError("E_DECISIONS_SCHEMA", f"decisions.schema: expected {DECISIONS_SCHEMA!r}, got {_short(root.get('schema'))}")
            if "decisions" in root:
                inner = root["decisions"]
            else:
                inner = {k: v for k, v in root.items() if k not in meta_keys}
        if isinstance(inner, dict):
            pairs: Iterable[Tuple[Any, Any]] = inner.items()
            for k, v in pairs:
                rid = _check_requirement_id(k, "decisions key")
                if rid in records:
                    raise OnboardingError("E_DUPLICATE_DECISION", f"decisions: duplicate entry for {_short(rid)}")
                if isinstance(v, str):
                    rec = {"disposition": _parse_disposition(v, f"decisions[{rid}]"), "note": "", "reviewer": ""}
                else:
                    rec = _norm_decision(v, f"decisions[{rid}]")
                rec["requirementId"] = rid
                records[rid] = rec
        elif isinstance(inner, list):
            for i, item in enumerate(inner):
                label = f"decisions[{i}]"
                if not isinstance(item, dict):
                    raise OnboardingError("E_DECISION_INVALID", f"{label}: expected an object")
                rid_raw = None
                for id_key in ("observedLLRID", "requirementId", "llrId", "id"):
                    if id_key in item:
                        rid_raw = item[id_key]
                        break
                rid = _check_requirement_id(rid_raw, label + ".requirementId")
                if rid in records:
                    raise OnboardingError("E_DUPLICATE_DECISION", f"{label}: duplicate entry for {_short(rid)}")
                rec = _norm_decision(item, label)
                rec["requirementId"] = rid
                records[rid] = rec
        else:
            raise OnboardingError("E_DECISION_INVALID", "decisions: expected a map, an array, or an object with 'decisions'")
    elif suffix == ".csv":
        try:
            text = raw.decode("utf-8-sig", "strict")
        except UnicodeDecodeError as exc:
            raise OnboardingError("E_ENCODING", f"decisions: not UTF-8: {exc.reason}") from None
        if "\x00" in text:
            raise OnboardingError("E_NUL_BYTE", "decisions: contains a NUL character")
        try:
            rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
        except csv.Error as exc:
            raise OnboardingError("E_DECISIONS_CSV", f"decisions: malformed CSV: {str(exc)[:120]}") from None
        if not rows:
            raise OnboardingError("E_DECISIONS_CSV", "decisions: empty CSV (a header row is required)")
        header = [_normalize_header(h) for h in rows[0]]
        id_candidates = ("observedllrid", "llrid", "requirementid", "observedrequirementid", "id")
        disp_candidates = ("disposition", "decision")
        note_candidates = ("note", "notes", "reason", "comment")
        reviewer_candidates = ("reviewer", "reviewedby", "author")

        def _find(cands: Tuple[str, ...]) -> Optional[int]:
            for c in cands:
                if c in header:
                    return header.index(c)
            return None

        id_idx = _find(id_candidates)
        disp_idx = _find(disp_candidates)
        if id_idx is None or disp_idx is None:
            raise OnboardingError(
                "E_DECISIONS_CSV",
                "decisions CSV header must include ObservedLLRID and Disposition columns (optional Note, Reviewer)",
            )
        note_idx = _find(note_candidates)
        reviewer_idx = _find(reviewer_candidates)

        def _cell(row: List[str], idx: Optional[int]) -> str:
            if idx is None or idx >= len(row):
                return ""
            return row[idx]

        for line_no, row in enumerate(rows[1:], start=2):
            if not row or all(not c.strip() for c in row):
                continue
            label = f"decisions CSV line {line_no}"
            rid = _check_requirement_id(_cell(row, id_idx).strip(), label + ".ObservedLLRID")
            if rid in records:
                raise OnboardingError("E_DUPLICATE_DECISION", f"{label}: duplicate entry for {_short(rid)}")
            disposition = _parse_disposition(_cell(row, disp_idx), label + ".Disposition")
            note = _clean_text(_cell(row, note_idx), label + ".Note")
            reviewer = _clean_text(_cell(row, reviewer_idx), label + ".Reviewer", MAX_REVIEWER_LEN)
            records[rid] = {"requirementId": rid, "disposition": disposition, "note": note, "reviewer": reviewer}
    else:
        raise OnboardingError("E_DECISIONS_FORMAT", "decisions: file extension must be .json or .csv")
    return dict(sorted(records.items(), key=lambda kv: _natural_key(kv[0]))), _sha256(raw)
