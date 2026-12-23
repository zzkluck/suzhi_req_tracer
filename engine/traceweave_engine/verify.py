"""Integrity verifier for canonical ``traceweave/v1`` models.

``verify_model`` re-derives every statistic and every derived view from the
primary arrays instead of trusting the stored values.  It checks shape, types,
line-number sanity, linked/orphan status, gap and orphan projections, issue-id
and uid sequencing, optional ``codeContents`` coverage, and the optional
``demo`` marker.  It does not re-read the original sources: source hashes are
format-checked here and can be compared by downstream tools.
"""

from __future__ import annotations

import re
import math
from datetime import datetime
from typing import Any, Dict, List, Optional

from . import SCHEMA_VERSION, TOOL_NAME
from .models import coverage_percentage

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_ISO_UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")
_LOC_UID = re.compile(r"^loc-\d{4,}$")
_ISSUE_ID = re.compile(r"^ISSUE-\d{4,}$")

_TOP_REQUIRED = (
    "schemaVersion",
    "project",
    "generatedAt",
    "tool",
    "sources",
    "requirements",
    "codeLocations",
    "issues",
    "gaps",
    "orphans",
    "stats",
)
_STAT_KEYS = (
    "requirements",
    "covered",
    "gaps",
    "coveragePct",
    "validLocations",
    "orphanReferences",
    "totalAnnotations",
    "issues",
)
_SEVERITIES = {"info", "warning", "error"}
_TAG_VALUES = {"@satisfies", "\\satisfies", "at satisfies"}


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    return not isinstance(value, float) or math.isfinite(value)


def _safe_relative(value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False
    if value.startswith("/") or "\\" in value or "\x00" in value:
        return False
    if re.match(r"^[A-Za-z]:", value):
        return False
    parts = value.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def _check_keys(errors: List[str], where: str, obj: object, required: tuple) -> bool:
    if not isinstance(obj, dict):
        errors.append(f"{where}: expected an object, got {type(obj).__name__}")
        return False
    missing = [key for key in required if key not in obj]
    if missing:
        errors.append(f"{where}: missing required key(s): {', '.join(missing)}")
        return False
    return True


def _verify_optional_test_domain(model: Dict[str, Any], errors: List[str]) -> None:
    """Check the optional Google Test domain (no-op when tests/testCases/testRuns are absent)."""
    if not any(key in model for key in ("tests", "testCases", "testRuns")):
        return
    try:
        from .gtest.verify_domain import verify_tests_domain

        verify_tests_domain(model, errors)
    except Exception as exc:  # defensive: malformed optional data must never crash verify
        errors.append(f"test domain: verifier could not complete ({type(exc).__name__})")


def _verify_optional_verification(model: Dict[str, Any], errors: List[str]) -> None:
    """Check the optional ``verification`` block (no-op when it is absent)."""
    if "verification" not in model:
        return
    try:
        from .verification import verify_verification

        verify_verification(model, errors)
    except Exception as exc:  # defensive: malformed optional data must never crash verify
        errors.append(f"verification: verifier could not complete ({type(exc).__name__})")


def verify_model(model: Any) -> List[str]:
    """Return a list of human-readable problems; an empty list means the model is consistent.

    Re-derives gaps, orphans and every statistic from the primary arrays, checks
    line/uid/status invariants, strict numeric values, and delegates to the
    optional test/verification domain verifiers when present.

    @satisfies TW-LLR-149
    @satisfies TW-LLR-153
    @satisfies TW-LLR-155
    @satisfies TW-LLR-156
    @satisfies TW-LLR-161
    """
    errors: List[str] = []
    if not isinstance(model, dict):
        return ["model: top level must be a JSON object"]

    missing_top = [key for key in _TOP_REQUIRED if key not in model]
    if missing_top:
        return [f"model: missing required top-level key(s): {', '.join(missing_top)}"]

    if model["schemaVersion"] != SCHEMA_VERSION:
        errors.append(f"schemaVersion: expected {SCHEMA_VERSION!r}, got {model['schemaVersion']!r}")

    # ------------------------------------------------------------------ header objects
    project = model["project"]
    if _check_keys(errors, "project", project, ("name", "description", "baseline")):
        for key in ("name", "description", "baseline"):
            if not isinstance(project[key], str):
                errors.append(f"project.{key}: expected a string")

    generated_at = model["generatedAt"]
    if not isinstance(generated_at, str) or not _ISO_UTC.match(generated_at):
        errors.append("generatedAt: expected an ISO-8601 UTC timestamp ending in 'Z', e.g. 2026-01-01T00:00:00Z")
    else:
        try:
            datetime.fromisoformat(generated_at[:-1] + "+00:00")
        except ValueError:
            errors.append(f"generatedAt: {generated_at!r} is not a valid date/time")

    tool = model["tool"]
    if _check_keys(errors, "tool", tool, ("name", "version")):
        if tool["name"] != TOOL_NAME:
            errors.append(f"tool.name: expected {TOOL_NAME!r}, got {tool['name']!r}")
        if not isinstance(tool["version"], str) or not tool["version"]:
            errors.append("tool.version: expected a non-empty string")

    sources = model["sources"]
    if _check_keys(errors, "sources", sources, ("doorsSnapshots", "codeFiles")):
        seen_snapshot_files = set()
        snapshots = sources["doorsSnapshots"]
        if not isinstance(snapshots, list):
            errors.append("sources.doorsSnapshots: expected an array")
        else:
            for index, entry in enumerate(snapshots):
                where = f"sources.doorsSnapshots[{index}]"
                if not _check_keys(errors, where, entry, ("file", "sha256", "module", "moduleVersion")):
                    continue
                if not _safe_relative(entry["file"]):
                    errors.append(f"{where}.file: expected a relative POSIX path")
                if isinstance(entry["file"], str):
                    if entry["file"] in seen_snapshot_files:
                        errors.append(f"{where}.file: duplicate snapshot file {entry['file']!r}")
                    seen_snapshot_files.add(entry["file"])
                if not isinstance(entry["sha256"], str) or not _HEX64.match(entry["sha256"]):
                    errors.append(f"{where}.sha256: expected 64 lower-case hex characters")
                for key in ("module", "moduleVersion"):
                    if not isinstance(entry[key], str):
                        errors.append(f"{where}.{key}: expected a string")

        code_files = sources["codeFiles"]
        seen_code_files = set()
        if not isinstance(code_files, list):
            errors.append("sources.codeFiles: expected an array")
        else:
            for index, entry in enumerate(code_files):
                where = f"sources.codeFiles[{index}]"
                if not _check_keys(errors, where, entry, ("file", "sha256", "language")):
                    continue
                if not _safe_relative(entry["file"]):
                    errors.append(f"{where}.file: expected a relative POSIX path")
                if isinstance(entry["file"], str):
                    if entry["file"] in seen_code_files:
                        errors.append(f"{where}.file: duplicate code file {entry['file']!r}")
                    seen_code_files.add(entry["file"])
                if not isinstance(entry["sha256"], str) or not _HEX64.match(entry["sha256"]):
                    errors.append(f"{where}.sha256: expected 64 lower-case hex characters")
                if not isinstance(entry["language"], str) or not entry["language"]:
                    errors.append(f"{where}.language: expected a non-empty string")
        if "markdownDocuments" in sources:
            docs = sources["markdownDocuments"]
            if not isinstance(docs, list):
                errors.append("sources.markdownDocuments: expected an array")
            else:
                for index, entry in enumerate(docs):
                    where = f"sources.markdownDocuments[{index}]"
                    if not _check_keys(errors, where, entry, ("file", "sha256")):
                        continue
                    if not _safe_relative(entry["file"]):
                        errors.append(f"{where}.file: expected a relative POSIX path")
                    if not isinstance(entry["sha256"], str) or not _HEX64.match(entry["sha256"]):
                        errors.append(f"{where}.sha256: expected 64 lower-case hex characters")
        if "verificationFiles" in sources:
            extra_files = sources["verificationFiles"]
            if not isinstance(extra_files, list):
                errors.append("sources.verificationFiles: expected an array")
            else:
                seen_verification_files = set()
                for index, entry in enumerate(extra_files):
                    where = f"sources.verificationFiles[{index}]"
                    if not _check_keys(errors, where, entry, ("file", "sha256", "language")):
                        continue
                    if not _safe_relative(entry["file"]):
                        errors.append(f"{where}.file: expected a relative POSIX path")
                    if isinstance(entry["file"], str):
                        if entry["file"] in seen_verification_files:
                            errors.append(f"{where}.file: duplicate verification file {entry['file']!r}")
                        if entry["file"] in seen_code_files:
                            errors.append(
                                f"{where}.file: {entry['file']!r} is already listed in sources.codeFiles"
                            )
                        seen_verification_files.add(entry["file"])
                    if not isinstance(entry["sha256"], str) or not _HEX64.match(entry["sha256"]):
                        errors.append(f"{where}.sha256: expected 64 lower-case hex characters")
                    if not isinstance(entry["language"], str) or not entry["language"]:
                        errors.append(f"{where}.language: expected a non-empty string")

    # ------------------------------------------------------------------ optional top-level fields
    if "demo" in model and not isinstance(model["demo"], bool):
        errors.append("demo: optional field must be a boolean when present")
    if "codeContents" in model:
        contents = model["codeContents"]
        if not isinstance(contents, dict):
            errors.append("codeContents: optional field must be an object mapping file path to source text")
        else:
            listed = set()
            if isinstance(sources, dict) and isinstance(sources.get("codeFiles"), list):
                for entry in sources["codeFiles"]:
                    if isinstance(entry, dict) and isinstance(entry.get("file"), str):
                        listed.add(entry["file"])
            for key, value in contents.items():
                if not isinstance(key, str) or not _safe_relative(key):
                    errors.append(f"codeContents: key {key!r} is not a relative POSIX path")
                if not isinstance(value, str):
                    errors.append(f"codeContents[{key!r}]: expected the decoded source string")
            missing_contents = sorted(listed - set(contents))
            extra_contents = sorted(set(contents) - listed)
            if missing_contents:
                errors.append(f"codeContents: missing scanned code file(s): {', '.join(missing_contents)}")
            if extra_contents:
                errors.append(f"codeContents: key(s) not listed in sources.codeFiles: {', '.join(extra_contents)}")

    # ------------------------------------------------------------------ requirements
    requirements = model["requirements"]
    requirement_ids: List[str] = []
    if not isinstance(requirements, list):
        errors.append("requirements: expected an array")
        requirements = []
    else:
        for index, requirement in enumerate(requirements):
            where = f"requirements[{index}]"
            if not _check_keys(errors, where, requirement, ("id", "title", "text", "source")):
                continue
            rid = requirement["id"]
            if not isinstance(rid, str) or not rid:
                errors.append(f"{where}.id: expected a non-empty string")
            else:
                if rid in requirement_ids:
                    errors.append(f"{where}.id: duplicate requirement id {rid!r}")
                requirement_ids.append(rid)
            for key in ("title", "text"):
                if not isinstance(requirement[key], str):
                    errors.append(f"{where}.{key}: expected a string")
            source = requirement["source"]
            if not _check_keys(
                errors,
                f"{where}.source",
                source,
                (
                    "kind",
                    "module",
                    "moduleVersion",
                    "absoluteNumber",
                    "objectId",
                    "status",
                    "modified",
                    "file",
                    "row",
                ),
            ):
                continue
            if source["kind"] not in ("doors", "markdown"):
                errors.append(f"{where}.source.kind: expected 'doors' or 'markdown', got {source['kind']!r}")
            for key in ("module", "moduleVersion", "absoluteNumber", "objectId", "status", "modified"):
                if not isinstance(source[key], str):
                    errors.append(f"{where}.source.{key}: expected a string")
            if not _safe_relative(source["file"]):
                errors.append(f"{where}.source.file: expected a relative POSIX path")
            if not _is_int(source["row"]) or source["row"] < 1:
                errors.append(f"{where}.source.row: expected a 1-based integer row/line")
    if len(requirement_ids) != len(set(requirement_ids)):
        errors = list(dict.fromkeys(errors))
    requirement_id_set = set(requirement_ids)

    # ------------------------------------------------------------------ codeLocations (shape)
    locations = model["codeLocations"]
    locations_ok = isinstance(locations, list)
    if not locations_ok:
        errors.append("codeLocations: expected an array")
        locations = []
    loc_required = (
        "uid",
        "requirementId",
        "file",
        "symbol",
        "signature",
        "anchorLine",
        "commentStartLine",
        "commentEndLine",
        "endLine",
        "tag",
        "tagLine",
        "rawValue",
        "evidence",
        "status",
    )
    seen_uids = set()
    language_by_file: Dict[str, str] = {}
    if isinstance(sources, dict) and isinstance(sources.get("codeFiles"), list):
        for entry in sources["codeFiles"]:
            if isinstance(entry, dict) and isinstance(entry.get("file"), str) and isinstance(entry.get("language"), str):
                language_by_file[entry["file"]] = entry["language"].strip().lower()
    for index, location in enumerate(locations):
        where = f"codeLocations[{index}]"
        if not _check_keys(errors, where, location, loc_required):
            locations_ok = False
            continue
        uid = location["uid"]
        if not isinstance(uid, str) or not _LOC_UID.match(uid):
            errors.append(f"{where}.uid: expected a loc-NNNN identifier")
            locations_ok = False
        else:
            if uid in seen_uids:
                errors.append(f"{where}.uid: duplicate uid {uid!r}")
            seen_uids.add(uid)
            if uid != f"loc-{index + 1:04d}":
                errors.append(f"{where}.uid: expected sequential canonical id loc-{index + 1:04d}, got {uid!r}")
        for key in ("requirementId", "symbol", "signature", "rawValue", "evidence"):
            if not isinstance(location[key], str) or not location[key]:
                errors.append(f"{where}.{key}: expected a non-empty string")
                locations_ok = False
        if not _safe_relative(location["file"]):
            errors.append(f"{where}.file: expected a relative POSIX path")
            locations_ok = False
        if not isinstance(location["tag"], str) or location["tag"] not in _TAG_VALUES:
            errors.append(f"{where}.tag: expected one of {sorted(_TAG_VALUES)}, got {location['tag']!r}")
        if location["status"] not in ("linked", "orphan"):
            errors.append(f"{where}.status: expected 'linked' or 'orphan', got {location['status']!r}")
            locations_ok = False
        line_keys = ("anchorLine", "commentStartLine", "commentEndLine", "endLine", "tagLine")
        lines_ok = True
        for key in line_keys:
            if not _is_int(location[key]) or location[key] < 1:
                errors.append(f"{where}.{key}: expected a positive 1-based integer line number")
                lines_ok = False
                locations_ok = False
        if lines_ok:
            cs, ce, tl, al, el = (
                location["commentStartLine"],
                location["commentEndLine"],
                location["tagLine"],
                location["anchorLine"],
                location["endLine"],
            )
            if cs > ce:
                errors.append(f"{where}: commentStartLine {cs} is after commentEndLine {ce}")
            if not (cs <= tl <= ce):
                errors.append(f"{where}: tagLine {tl} is outside comment range {cs}..{ce}")
            python_like = language_by_file.get(str(location.get("file")), "") in ("python", "py")
            if python_like:
                # Python annotations live inside a declaration's docstring
                # (declaration header first, docstring inside the body) or in
                # a leading `#` comment block just before the declaration.
                if el < al:
                    errors.append(f"{where}: endLine {el} is before anchorLine {al}")
                if not (al <= cs or al >= ce):
                    errors.append(
                        f"{where}: anchorLine {al} falls inside comment range {cs}..{ce}; expected a leading comment or an in-body docstring"
                    )
                if al <= cs and ce > el:
                    errors.append(
                        f"{where}: docstring commentEndLine {ce} is after declaration endLine {el}"
                    )
            else:
                if al < ce:
                    errors.append(f"{where}: anchorLine {al} is before commentEndLine {ce}")
                if el < al:
                    errors.append(f"{where}: endLine {el} is before anchorLine {al}")
        if locations_ok:
            rid = location["requirementId"]
            if not isinstance(rid, str) or not rid:
                pass
            else:
                expected_status = "linked" if rid in requirement_id_set else "orphan"
                if location["status"] != expected_status:
                    errors.append(
                        f"{where}.status: {location['status']!r} is inconsistent with requirementId {rid!r} (expected {expected_status!r})"
                    )
                    locations_ok = False
                if expected_status == "linked":
                    pass

    # Ensure every location's file is declared in sources.codeFiles.
    declared_verification_files: set[str] = set()
    if isinstance(sources, dict) and isinstance(sources.get("verificationFiles"), list):
        for entry in sources["verificationFiles"]:
            if isinstance(entry, dict) and isinstance(entry.get("file"), str):
                declared_verification_files.add(entry["file"])
    if isinstance(sources, dict) and isinstance(sources.get("codeFiles"), list):
        declared_files = {
            entry.get("file") for entry in sources["codeFiles"] if isinstance(entry, dict) and isinstance(entry.get("file"), str)
        }
        declared_files |= declared_verification_files
        for index, location in enumerate(locations):
            if isinstance(location, dict) and isinstance(location.get("file"), str) and location["file"] not in declared_files:
                errors.append(f"codeLocations[{index}].file: {location['file']!r} is not listed in sources.codeFiles")

    # ------------------------------------------------------------------ issues shape
    issues = model["issues"]
    issues_ok = isinstance(issues, list)
    if not issues_ok:
        errors.append("issues: expected an array")
        issues = []
    for index, issue in enumerate(issues):
        where = f"issues[{index}]"
        if not _check_keys(errors, where, issue, ("id", "severity", "code", "message", "file", "line", "requirementId")):
            issues_ok = False
            continue
        if issue["id"] != f"ISSUE-{index + 1:04d}" or not isinstance(issue["id"], str):
            errors.append(f"{where}.id: expected sequential canonical id ISSUE-{index + 1:04d}, got {issue['id']!r}")
            issues_ok = False
        if not isinstance(issue["severity"], str) or issue["severity"] not in _SEVERITIES:
            errors.append(f"{where}.severity: expected one of {sorted(_SEVERITIES)}")
        for key in ("code", "message"):
            if not isinstance(issue[key], str) or not issue[key]:
                errors.append(f"{where}.{key}: expected a non-empty string")
                issues_ok = False
        if issue["file"] is not None and not _safe_relative(issue["file"]):
            errors.append(f"{where}.file: expected null or a relative POSIX path")
        if issue["line"] is not None and (not _is_int(issue["line"]) or issue["line"] < 1):
            errors.append(f"{where}.line: expected null or a positive 1-based integer")
        if issue["requirementId"] is not None and not isinstance(issue["requirementId"], str):
            errors.append(f"{where}.requirementId: expected null or a string")

    if not locations_ok:
        # Derived comparisons below rely on well-formed locations; surface the
        # structural diagnostics already collected rather than cascading.
        _verify_optional_test_domain(model, errors)
        _verify_optional_verification(model, errors)
        return errors

    # ------------------------------------------------------------------ derived views and stats
    covered_ids = {loc["requirementId"] for loc in locations if loc["status"] == "linked"}
    expected_gaps = [
        {"requirementId": req["id"], "title": req.get("title"), "reason": "no-code-anchor"}
        for req in requirements
        if isinstance(req, dict) and isinstance(req.get("id"), str) and req["id"] not in covered_ids
    ]
    if model["gaps"] != expected_gaps:
        errors.append(
            f"gaps: does not match requirements without a linked code location (expected {len(expected_gaps)} gap(s))"
        )

    expected_orphans = [
        {
            "requirementId": loc["requirementId"],
            "file": loc["file"],
            "line": loc["tagLine"],
            "symbol": loc["symbol"],
            "uid": loc["uid"],
            "evidence": loc["evidence"],
        }
        for loc in locations
        if loc["status"] == "orphan"
    ]
    if model["orphans"] != expected_orphans:
        errors.append(
            f"orphans: does not match codeLocations with status 'orphan' (expected {len(expected_orphans)} orphan reference(s))"
        )

    covered = len(requirements) - len(expected_gaps)
    expected_stats: Dict[str, Any] = {
        "requirements": len(requirements),
        "covered": covered,
        "gaps": len(expected_gaps),
        "coveragePct": coverage_percentage(covered, len(requirements)),
        "validLocations": sum(1 for loc in locations if loc["status"] == "linked"),
        "orphanReferences": len(expected_orphans),
        "totalAnnotations": len(locations),
        "issues": len(issues),
    }
    stats = model["stats"]
    if not isinstance(stats, dict):
        errors.append("stats: expected an object")
    else:
        for key in _STAT_KEYS:
            if key not in stats:
                errors.append(f"stats.{key}: missing required statistic")
                continue
            value = stats[key]
            expected_value = expected_stats[key]
            if key == "coveragePct":
                if not _is_number(value) or abs(float(value) - float(expected_value)) > 1e-9:
                    errors.append(f"stats.{key}: stored {value!r}, recomputed {expected_value!r}")
            elif not _is_int(value) or value != expected_value:
                errors.append(f"stats.{key}: stored {value!r}, recomputed {expected_value!r}")
        if expected_stats["totalAnnotations"] != expected_stats["validLocations"] + expected_stats["orphanReferences"]:
            errors.append("stats: internal invariant totalAnnotations == validLocations + orphanReferences failed")

    # Cross-check the one diagnostic family with a precise array projection.
    if issues_ok:
        orphan_issues = [issue for issue in issues if issue["code"] == "ORPHAN_REFERENCE"]
        expected_orphan_keys = [(loc["file"], loc["line"], loc["requirementId"]) for loc in expected_orphans]
        actual_orphan_keys = [(issue["file"], issue["line"], issue["requirementId"]) for issue in orphan_issues]
        if actual_orphan_keys != expected_orphan_keys:
            errors.append(
                "issues: ORPHAN_REFERENCE diagnostics must correspond one-to-one, in order, with orphan codeLocations"
            )

    _verify_optional_test_domain(model, errors)
    _verify_optional_verification(model, errors)

    # De-duplicate while preserving order (some checks can fire twice).
    return list(dict.fromkeys(errors))
