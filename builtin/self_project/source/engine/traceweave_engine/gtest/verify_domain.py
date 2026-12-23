"""Integrity verification for the optional Google Test domain of a v1 model.

``verify_model`` calls :func:`verify_tests_domain` only when at least one of the
optional top-level keys ``tests`` / ``testCases`` / ``testRuns`` is present.
The verifier re-derives every projection and statistic from the stored primary
arrays and never trusts stored derived values.  It is written defensively: any
malformed value produces error strings, never an exception.
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .common import (
    HEX40_OR_64,
    HEX64,
    MEANING_NOTE,
    OUTCOMES,
    REQUIREMENT_STATES,
    SHA256_PREFIXED,
    TEMPLATE_KEY,
    is_int,
    is_number,
    parse_tz_datetime,
    parse_utc_seconds,
    safe_relative,
)
from .domain import compute_projection, compute_stats_tests, derive_orphan_links, derive_unmapped_templates
from .registry import match_template_to_registered
from .scan import MAPPING_STATUS, REGISTRATIONS, template_key
from .xmlimport import _command_gtest_filter, parse_command_repeat

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def _nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _check_issue_list(errors: List[str], where: str, value: Any) -> bool:
    """Validate a structured issue array (code, severity, message, optional subject).

    @satisfies TW-LLR-168
    """
    if not isinstance(value, list):
        errors.append(f"{where}: expected an array")
        return False
    ok = True
    for index, item in enumerate(value):
        label = f"{where}[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{label}: expected an object")
            ok = False
            continue
        if not _nonempty_str(item.get("code")):
            errors.append(f"{label}.code: expected a non-empty string")
            ok = False
        if item.get("severity") not in ("info", "warning", "error"):
            errors.append(f"{label}.severity: expected 'info', 'warning' or 'error'")
            ok = False
        if not _nonempty_str(item.get("message")):
            errors.append(f"{label}.message: expected a non-empty string")
            ok = False
        if "subject" in item and not isinstance(item["subject"], dict):
            errors.append(f"{label}.subject: expected an object when present")
            ok = False
    return ok


def _check_collection(errors: List[str], collection: Any) -> bool:
    """Validate the collection block, including the not-collected verification-case state.

    @satisfies TW-LLR-163
    @satisfies TW-LLR-168
    """
    if not isinstance(collection, dict):
        errors.append("tests.collection: expected an object")
        return False
    ok = True
    for key in ("status", "snapshotId", "repoKey", "commit", "collectedAt", "scope", "verificationCases"):
        if key not in collection:
            errors.append(f"tests.collection.{key}: missing required key")
            ok = False
    if not ok:
        return False
    if collection["status"] not in ("complete", "partial"):
        errors.append("tests.collection.status: expected 'complete' or 'partial'")
        ok = False
    if collection["snapshotId"] is not None and not isinstance(collection["snapshotId"], str):
        errors.append("tests.collection.snapshotId: expected null or a string")
        ok = False
    if not _nonempty_str(collection["repoKey"]):
        errors.append("tests.collection.repoKey: expected a non-empty string")
        ok = False
    if not isinstance(collection["commit"], str) or not HEX40_OR_64.fullmatch(collection["commit"]):
        errors.append("tests.collection.commit: expected a full lower-case 40- or 64-hex commit hash")
        ok = False
    if parse_utc_seconds(collection["collectedAt"]) is None:
        errors.append("tests.collection.collectedAt: expected an ISO-8601 UTC timestamp ending in Z")
        ok = False
    if not isinstance(collection["scope"], str):
        errors.append("tests.collection.scope: expected a string")
        ok = False
    if collection["verificationCases"] != "not_collected":
        errors.append("tests.collection.verificationCases: expected 'not_collected' (controlled test-case spec import is not implemented)")
        ok = False
    return ok


def _check_source_files(errors: List[str], files: Any) -> Tuple[bool, Dict[str, str]]:
    """Validate canonical source-file entries and return their digest map.

    @satisfies TW-LLR-168
    """
    if not isinstance(files, list):
        errors.append("tests.sourceFiles: expected an array")
        return False, {}
    ok = True
    mapping: Dict[str, str] = {}
    previous = None
    for index, item in enumerate(files):
        where = f"tests.sourceFiles[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{where}: expected an object")
            ok = False
            continue
        missing = [key for key in ("file", "sha256", "bytes") if key not in item]
        if missing:
            errors.append(f"{where}: missing required key(s): {', '.join(missing)}")
            ok = False
            continue
        path = item["file"]
        if not safe_relative(path):
            errors.append(f"{where}.file: expected a relative POSIX path")
            ok = False
            continue
        if path in mapping:
            errors.append(f"{where}.file: duplicate source file {path!r}")
            ok = False
        if previous is not None and path < previous:
            errors.append("tests.sourceFiles: entries are not in canonical sorted order by file")
            ok = False
        previous = path
        digest = item["sha256"]
        if not isinstance(digest, str) or not HEX64.fullmatch(digest):
            errors.append(f"{where}.sha256: expected 64 lower-case hex characters")
            ok = False
        else:
            mapping[path] = digest
        if not is_int(item["bytes"]) or item["bytes"] < 0:
            errors.append(f"{where}.bytes: expected a non-negative integer")
            ok = False
    return ok, mapping


def _check_templates(
    errors: List[str], templates: Any, collection: Optional[Dict[str, Any]], source_files: Optional[Dict[str, str]]
) -> bool:
    """Validate template identity, candidate status, verification declarations and source binding.

    @satisfies TW-LLR-163
    @satisfies TW-LLR-168
    @satisfies TW-LLR-169
    """
    required = (
        "templateKey",
        "registration",
        "suite",
        "name",
        "gtestName",
        "parameterized",
        "kind",
        "file",
        "line",
        "sourceSha256",
        "scanner",
        "mappingStatus",
        "verifies",
        "requirementIds",
    )
    if not isinstance(templates, list):
        errors.append("tests.sourceTemplates: expected an array")
        return False
    ok = True
    seen_keys: set = set()
    repo_key = collection.get("repoKey") if isinstance(collection, dict) and isinstance(collection.get("repoKey"), str) else None
    previous_key: Optional[Tuple[Any, ...]] = None
    for index, template in enumerate(templates):
        where = f"tests.sourceTemplates[{index}]"
        if not isinstance(template, dict):
            errors.append(f"{where}: expected an object")
            ok = False
            continue
        missing = [key for key in required if key not in template]
        if missing:
            errors.append(f"{where}: missing required key(s): {', '.join(missing)}")
            ok = False
            continue
        key = template["templateKey"]
        if not isinstance(key, str) or not TEMPLATE_KEY.fullmatch(key):
            errors.append(f"{where}.templateKey: expected a twtc_<24 lower-case hex> identifier")
            ok = False
        elif key in seen_keys:
            errors.append(f"{where}.templateKey: duplicate templateKey {key!r}")
            ok = False
        else:
            seen_keys.add(key)
        registration = template["registration"]
        if registration not in REGISTRATIONS:
            errors.append(f"{where}.registration: expected one of TEST, TEST_F, TEST_P")
            ok = False
        suite, name = template["suite"], template["name"]
        if not isinstance(suite, str) or not _IDENT_RE.fullmatch(suite):
            errors.append(f"{where}.suite: expected a C++ identifier")
            ok = False
        if not isinstance(name, str) or not _IDENT_RE.fullmatch(name):
            errors.append(f"{where}.name: expected a C++ identifier")
            ok = False
        expected_gtest_name = None if registration == "TEST_P" else f"{suite}.{name}"
        if template["gtestName"] != expected_gtest_name:
            errors.append(f"{where}.gtestName: expected {expected_gtest_name!r} for registration {registration!r}")
            ok = False
        if template["parameterized"] is not (registration == "TEST_P"):
            errors.append(f"{where}.parameterized: expected {registration == 'TEST_P'!r} for registration {registration!r}")
            ok = False
        if not _nonempty_str(template["kind"]):
            errors.append(f"{where}.kind: expected a non-empty string")
            ok = False
        path = template["file"]
        if not safe_relative(path):
            errors.append(f"{where}.file: expected a relative POSIX path")
            ok = False
        elif source_files is not None:
            if path not in source_files:
                errors.append(f"{where}.file: {path!r} is not listed in tests.sourceFiles")
                ok = False
            elif isinstance(template["sourceSha256"], str) and template["sourceSha256"] != "sha256:" + source_files[path]:
                errors.append(f"{where}.sourceSha256: does not match tests.sourceFiles entry for {path!r}")
                ok = False
        if not isinstance(template["sourceSha256"], str) or not SHA256_PREFIXED.fullmatch(template["sourceSha256"]):
            errors.append(f"{where}.sourceSha256: expected 'sha256:<64 lower-case hex>'")
            ok = False
        if not is_int(template["line"]) or template["line"] < 1:
            errors.append(f"{where}.line: expected a positive 1-based integer")
            ok = False
        if not _nonempty_str(template["scanner"]):
            errors.append(f"{where}.scanner: expected a non-empty string")
            ok = False
        if template["mappingStatus"] != MAPPING_STATUS:
            errors.append(f"{where}.mappingStatus: expected {MAPPING_STATUS!r} (no approval workflow exists)")
            ok = False
        if repo_key is not None and isinstance(suite, str) and isinstance(name, str) and isinstance(path, str):
            expected_key = template_key(repo_key, path, suite, name)
            if key != expected_key:
                errors.append(f"{where}.templateKey: stored {key!r}, recomputed {expected_key!r}")
                ok = False
        verifies = template["verifies"]
        if not isinstance(verifies, list):
            errors.append(f"{where}.verifies: expected an array")
            ok = False
            verifies = []
        seen_rids: List[str] = []
        for v_index, verify in enumerate(verifies):
            v_where = f"{where}.verifies[{v_index}]"
            if not isinstance(verify, dict):
                errors.append(f"{v_where}: expected an object")
                ok = False
                continue
            v_missing = [k for k in ("requirementId", "raw", "line", "tag", "reviewStatus", "source", "verificationCaseRefs") if k not in verify]
            if v_missing:
                errors.append(f"{v_where}: missing required key(s): {', '.join(v_missing)}")
                ok = False
                continue
            rid = verify["requirementId"]
            if not isinstance(rid, str) or not _ID_RE.fullmatch(rid):
                errors.append(f"{v_where}.requirementId: expected an identifier-shaped non-empty string")
                ok = False
            elif rid in seen_rids:
                errors.append(f"{v_where}.requirementId: duplicate requirementId {rid!r} on one template")
                ok = False
            else:
                seen_rids.append(rid)
            if not _nonempty_str(verify["raw"]):
                errors.append(f"{v_where}.raw: expected a non-empty string")
                ok = False
            if not is_int(verify["line"]) or verify["line"] < 1:
                errors.append(f"{v_where}.line: expected a positive 1-based integer")
                ok = False
            elif is_int(template["line"]) and verify["line"] > template["line"]:
                errors.append(f"{v_where}.line: annotation line is after its template line")
                ok = False
            if verify["tag"] not in ("@verifies", "\\verifies"):
                errors.append(f"{v_where}.tag: expected '@verifies' or '\\\\verifies'")
                ok = False
            if verify["reviewStatus"] != "candidate":
                errors.append(f"{v_where}.reviewStatus: expected 'candidate' (no approval workflow exists)")
                ok = False
            if verify["source"] != "sourceAnnotation":
                errors.append(f"{v_where}.source: expected 'sourceAnnotation'")
                ok = False
            if not isinstance(verify["verificationCaseRefs"], list) or not all(isinstance(x, str) for x in verify["verificationCaseRefs"]):
                errors.append(f"{v_where}.verificationCaseRefs: expected an array of strings")
                ok = False
        declared_ids = template["requirementIds"]
        if not isinstance(declared_ids, list) or not all(isinstance(x, str) for x in declared_ids):
            errors.append(f"{where}.requirementIds: expected an array of strings")
            ok = False
        elif declared_ids != list(dict.fromkeys(seen_rids)):
            errors.append(f"{where}.requirementIds: expected ordered unique requirementIds derived from verifies")
            ok = False
        sort_key = (str(path), template["line"] if is_int(template["line"]) else 0, str(suite), str(name), str(key))
        if previous_key is not None and sort_key < previous_key:
            errors.append("tests.sourceTemplates: entries are not in canonical sorted order by (file, line, suite, name, templateKey)")
            ok = False
        previous_key = sort_key
    return ok


def _check_test_cases(
    errors: List[str], test_cases: Any, templates: Optional[Dict[str, Dict[str, Any]]]
) -> bool:
    """Validate registered-instance identity and the join to its source template.

    @satisfies TW-LLR-163
    @satisfies TW-LLR-168
    """
    required = ("binarySha256", "fullName", "suite", "name", "valueParam", "templateKey", "registration", "listComment")
    if not isinstance(test_cases, list):
        errors.append("testCases: expected an array")
        return False
    ok = True
    seen: set = set()
    previous: Optional[Tuple[str, str]] = None
    for index, case in enumerate(test_cases):
        where = f"testCases[{index}]"
        if not isinstance(case, dict):
            errors.append(f"{where}: expected an object")
            ok = False
            continue
        missing = [key for key in required if key not in case]
        if missing:
            errors.append(f"{where}: missing required key(s): {', '.join(missing)}")
            ok = False
            continue
        binary = case["binarySha256"]
        if not isinstance(binary, str) or not SHA256_PREFIXED.fullmatch(binary):
            errors.append(f"{where}.binarySha256: expected 'sha256:<64 lower-case hex>'")
            ok = False
        suite, name, full_name = case["suite"], case["name"], case["fullName"]
        if not (_nonempty_str(suite) and _nonempty_str(name) and _nonempty_str(full_name)):
            errors.append(f"{where}: suite, name and fullName must be non-empty strings")
            ok = False
        elif full_name != f"{suite}.{name}":
            errors.append(f"{where}.fullName: expected '{suite}.{name}'")
            ok = False
        if not _nonempty_str(case["name"]) or not isinstance(full_name, str) or not isinstance(suite, str):
            pass
        if case["valueParam"] is not None and not isinstance(case["valueParam"], str):
            errors.append(f"{where}.valueParam: expected null or a string")
            ok = False
        if case["listComment"] is not None and not isinstance(case["listComment"], str):
            errors.append(f"{where}.listComment: expected null or a string")
            ok = False
        key = case["templateKey"]
        registration = case["registration"]
        if key is None:
            if registration is not None:
                errors.append(f"{where}.registration: expected null when templateKey is null")
                ok = False
        else:
            if not isinstance(key, str) or not TEMPLATE_KEY.fullmatch(key):
                errors.append(f"{where}.templateKey: expected null or a twtc_<24 lower-case hex> identifier")
                ok = False
            elif registration not in REGISTRATIONS:
                errors.append(f"{where}.registration: expected one of TEST, TEST_F, TEST_P")
                ok = False
            elif templates is not None:
                template = templates.get(key)
                if template is None:
                    errors.append(f"{where}.templateKey: {key!r} is not listed in tests.sourceTemplates")
                    ok = False
                else:
                    if registration != template.get("registration"):
                        errors.append(f"{where}.registration: does not match the template's registration")
                        ok = False
                    candidates = match_template_to_registered(full_name if isinstance(full_name, str) else "", [template])
                    if not candidates:
                        errors.append(f"{where}.fullName: does not match template {key!r} under the TEST/TEST_F/TEST_P join rule")
                        ok = False
        if isinstance(binary, str) and isinstance(full_name, str):
            pair = (binary, full_name)
            if pair in seen:
                errors.append(f"{where}: duplicate (binarySha256, fullName) join key")
                ok = False
            seen.add(pair)
            if previous is not None and pair < previous:
                errors.append("testCases: entries are not in canonical sorted order by (binarySha256, fullName)")
                ok = False
            previous = pair
    return ok


def _check_results(
    errors: List[str], where: str, results: Any, accepted: bool, binary_sha: Optional[str]
) -> Optional[Dict[str, int]]:
    """Validate canonical run outcomes, failure digests and per-run result counters.

    @satisfies TW-LLR-164
    @satisfies TW-LLR-165
    @satisfies TW-LLR-168
    """
    if not isinstance(results, list):
        errors.append(f"{where}.results: expected an array")
        return None
    if not accepted:
        if results != []:
            errors.append(f"{where}.results: must be empty when accepted is false (rejected evidence yields no outcomes)")
        return None
    ok = True
    counts = {key: 0 for key in OUTCOMES}
    seen_names: set = set()
    for index, result in enumerate(results):
        label = f"{where}.results[{index}]"
        if not isinstance(result, dict):
            errors.append(f"{label}: expected an object")
            ok = False
            continue
        required = ("binarySha256", "fullName", "outcome", "durationSeconds", "failureCount", "failureMessageDigests", "compatibilityWarnings")
        missing = [key for key in required if key not in result]
        if missing:
            errors.append(f"{label}: missing required key(s): {', '.join(missing)}")
            ok = False
            continue
        if not isinstance(result["binarySha256"], str) or not SHA256_PREFIXED.fullmatch(result["binarySha256"]):
            errors.append(f"{label}.binarySha256: expected 'sha256:<64 lower-case hex>'")
            ok = False
        elif binary_sha is not None and result["binarySha256"] != binary_sha:
            errors.append(f"{label}.binarySha256: does not equal the run binding binarySha256")
            ok = False
        if not _nonempty_str(result["fullName"]):
            errors.append(f"{label}.fullName: expected a non-empty string")
            ok = False
        elif result["fullName"] in seen_names:
            errors.append(f"{label}.fullName: duplicate fullName in one accepted run")
            ok = False
        else:
            seen_names.add(result["fullName"])
        outcome = result["outcome"]
        if outcome not in OUTCOMES:
            errors.append(f"{label}.outcome: expected one of {', '.join(OUTCOMES)}")
            ok = False
        else:
            counts[outcome] += 1
        duration = result["durationSeconds"]
        if duration is not None and (not is_number(duration) or not math.isfinite(float(duration)) or float(duration) < 0):
            errors.append(f"{label}.durationSeconds: expected null or a finite non-negative number")
            ok = False
        failure_count = result["failureCount"]
        if not is_int(failure_count) or failure_count < 0:
            errors.append(f"{label}.failureCount: expected a non-negative integer")
            ok = False
        digests = result["failureMessageDigests"]
        if not isinstance(digests, list) or not all(isinstance(x, str) and SHA256_PREFIXED.fullmatch(x) for x in digests):
            errors.append(f"{label}.failureMessageDigests: expected an array of 'sha256:<64 lower-case hex>' digests")
            ok = False
        else:
            if is_int(failure_count) and len(digests) != failure_count:
                errors.append(f"{label}.failureMessageDigests: length must equal failureCount")
                ok = False
            if outcome == "failed" and is_int(failure_count) and failure_count < 1:
                errors.append(f"{label}.failureCount: a failed result must have at least one failure")
                ok = False
            if outcome != "failed" and failure_count != 0:
                errors.append(f"{label}.failureCount: a non-failed result must have failureCount 0")
                ok = False
        compat = result["compatibilityWarnings"]
        if not isinstance(compat, list) or not all(isinstance(x, str) for x in compat):
            errors.append(f"{label}.compatibilityWarnings: expected an array of strings")
            ok = False
    return counts if ok else None


def _check_run(
    errors: List[str], where: str, run: Any, collection_commit: Optional[str]
) -> bool:
    """Validate one stored test run: manifest binding, freshness, filter, repeat and summary.

    @satisfies TW-LLR-165
    @satisfies TW-LLR-168
    """
    required = (
        "runId", "accepted", "binding", "framework", "compiler", "command", "filter", "repeat", "exitCode",
        "startedAt", "finishedAt", "rawEvidence", "results", "summary", "issues",
    )
    if not isinstance(run, dict):
        errors.append(f"{where}: expected an object")
        return False
    missing = [key for key in required if key not in run]
    if missing:
        errors.append(f"{where}: missing required key(s): {', '.join(missing)}")
        return False
    ok = True
    if not _nonempty_str(run["runId"]):
        errors.append(f"{where}.runId: expected a non-empty string")
        ok = False
    accepted = run["accepted"]
    if not isinstance(accepted, bool):
        errors.append(f"{where}.accepted: expected a boolean")
        return False
    issues_ok = _check_issue_list(errors, f"{where}.issues", run["issues"])
    if issues_ok:
        if accepted and any(item.get("severity") == "error" for item in run["issues"]):
            errors.append(f"{where}.issues: an accepted run must not carry error-severity issues")
            ok = False
        if not accepted and not any(item.get("severity") == "error" for item in run["issues"]):
            errors.append(f"{where}.issues: a rejected run must carry at least one error-severity issue")
            ok = False

    binding = run["binding"]
    binary_sha: Optional[str] = None
    if not isinstance(binding, dict):
        errors.append(f"{where}.binding: expected an object")
        ok = False
    else:
        b_missing = [k for k in ("repoKey", "commit", "binarySha256", "sourceSnapshotId", "freshness") if k not in binding]
        if b_missing:
            errors.append(f"{where}.binding: missing required key(s): {', '.join(b_missing)}")
            ok = False
        else:
            if binding["repoKey"] is not None and not _nonempty_str(binding["repoKey"]):
                errors.append(f"{where}.binding.repoKey: expected null or a non-empty string")
                ok = False
            commit = binding["commit"]
            if commit is not None and (not isinstance(commit, str) or not HEX40_OR_64.fullmatch(commit)):
                errors.append(f"{where}.binding.commit: expected null or a full lower-case 40/64-hex commit")
                ok = False
            if binding["binarySha256"] is not None:
                if not isinstance(binding["binarySha256"], str) or not SHA256_PREFIXED.fullmatch(binding["binarySha256"]):
                    errors.append(f"{where}.binding.binarySha256: expected null or 'sha256:<64 lower-case hex>'")
                    ok = False
                else:
                    binary_sha = binding["binarySha256"]
            if binding["sourceSnapshotId"] is not None and not isinstance(binding["sourceSnapshotId"], str):
                errors.append(f"{where}.binding.sourceSnapshotId: expected null or a string")
                ok = False
            freshness = binding["freshness"]
            if freshness not in ("current", "stale", "unknown"):
                errors.append(f"{where}.binding.freshness: expected 'current', 'stale' or 'unknown'")
                ok = False
            else:
                if commit is None or collection_commit is None:
                    expected_freshness = "unknown"
                else:
                    expected_freshness = "current" if commit == collection_commit else "stale"
                if freshness != expected_freshness:
                    errors.append(f"{where}.binding.freshness: stored {freshness!r}, expected {expected_freshness!r} from binding.commit vs tests.collection.commit")
                    ok = False
            if accepted:
                if not _nonempty_str(binding.get("repoKey")):
                    errors.append(f"{where}.binding.repoKey: must be a non-empty string for an accepted run")
                    ok = False
                if commit is None:
                    errors.append(f"{where}.binding.commit: must be a valid commit hash for an accepted run")
                    ok = False
                if binary_sha is None:
                    errors.append(f"{where}.binding.binarySha256: must be 'sha256:<hex>' for an accepted run")
                    ok = False

    framework = run["framework"]
    if accepted:
        if not (
            isinstance(framework, dict)
            and framework.get("name") == "GoogleTest"
            and _nonempty_str(framework.get("version"))
        ):
            errors.append(f"{where}.framework: expected {{name:'GoogleTest', version:<non-empty>}} for an accepted run")
            ok = False
    elif framework is not None and not isinstance(framework, dict):
        errors.append(f"{where}.framework: expected null or an object")
        ok = False

    if accepted and not _nonempty_str(run["compiler"]):
        errors.append(f"{where}.compiler: expected a non-empty string for an accepted run")
        ok = False
    if run["compiler"] is not None and not isinstance(run["compiler"], str):
        errors.append(f"{where}.compiler: expected null or a string")
        ok = False

    command = run["command"]
    command_ok = isinstance(command, list) and all(isinstance(x, str) for x in command)
    if not command_ok:
        errors.append(f"{where}.command: expected an array of strings")
        ok = False
        command = []
    if accepted and not command:
        errors.append(f"{where}.command: must be non-empty for an accepted run")
        ok = False

    if run["filter"] is not None and not _nonempty_str(run["filter"]):
        errors.append(f"{where}.filter: expected null or a non-empty string")
        ok = False

    repeat = run["repeat"]
    if not is_int(repeat) or repeat < 1:
        errors.append(f"{where}.repeat: expected a positive integer")
        ok = False
    elif accepted and command_ok:
        expected_repeat, repeat_problem = parse_command_repeat(command)
        if repeat_problem is not None:
            errors.append(f"{where}.command: {repeat_problem}")
            ok = False
        elif repeat != expected_repeat:
            errors.append(f"{where}.repeat: stored {repeat!r}, but command implies {expected_repeat!r}")
            ok = False

    if run["exitCode"] is not None and not is_int(run["exitCode"]):
        errors.append(f"{where}.exitCode: expected null or an integer")
        ok = False
    if accepted and not is_int(run["exitCode"]):
        errors.append(f"{where}.exitCode: expected an integer for an accepted run")
        ok = False

    started = run["startedAt"]
    started_dt = parse_tz_datetime(started) if started is not None else None
    if started is not None and started_dt is None:
        errors.append(f"{where}.startedAt: expected null or an ISO-8601 timestamp with timezone")
        ok = False
    if accepted and started_dt is None:
        errors.append(f"{where}.startedAt: must carry a timezone-qualified timestamp for an accepted run")
        ok = False
    finished = run["finishedAt"]
    finished_dt = parse_tz_datetime(finished) if finished is not None else None
    if finished is not None and finished_dt is None:
        errors.append(f"{where}.finishedAt: expected null or an ISO-8601 timestamp with timezone")
        ok = False
    if finished_dt is not None and started_dt is not None and finished_dt < started_dt:
        errors.append(f"{where}.finishedAt: earlier than startedAt")
        ok = False

    raw_evidence = run["rawEvidence"]
    if not isinstance(raw_evidence, dict):
        errors.append(f"{where}.rawEvidence: expected an object")
        ok = False
    else:
        r_missing = [k for k in ("xmlPath", "xmlSha256", "stdoutSha256", "sizeBytes") if k not in raw_evidence]
        if r_missing:
            errors.append(f"{where}.rawEvidence: missing required key(s): {', '.join(r_missing)}")
            ok = False
        else:
            xml_path = raw_evidence["xmlPath"]
            if xml_path is not None and not safe_relative(xml_path):
                errors.append(f"{where}.rawEvidence.xmlPath: expected null or a relative POSIX path")
                ok = False
            if not isinstance(raw_evidence["xmlSha256"], str) or not SHA256_PREFIXED.fullmatch(raw_evidence["xmlSha256"]):
                errors.append(f"{where}.rawEvidence.xmlSha256: expected 'sha256:<64 lower-case hex>'")
                ok = False
            stdout_sha = raw_evidence["stdoutSha256"]
            if stdout_sha is not None and (not isinstance(stdout_sha, str) or not SHA256_PREFIXED.fullmatch(stdout_sha)):
                errors.append(f"{where}.rawEvidence.stdoutSha256: expected null or 'sha256:<64 lower-case hex>'")
                ok = False
            if not is_int(raw_evidence["sizeBytes"]) or raw_evidence["sizeBytes"] < 0:
                errors.append(f"{where}.rawEvidence.sizeBytes: expected a non-negative integer")
                ok = False

    counts = _check_results(errors, where, run["results"], accepted, binary_sha)
    if accepted and counts is None:
        ok = False
    summary = run["summary"]
    if accepted:
        if not isinstance(summary, dict):
            errors.append(f"{where}.summary: expected an object for an accepted run")
            ok = False
        else:
            s_required = ["passed", "failed", "skipped", "disabled", "notrun", "error", "testcaseEntriesInXml", "compatibilityWarnings"]
            s_missing = [k for k in s_required if k not in summary]
            if s_missing:
                errors.append(f"{where}.summary: missing required key(s): {', '.join(s_missing)}")
                ok = False
            else:
                for key in OUTCOMES:
                    value = summary[key]
                    if not is_int(value) or value < 0:
                        errors.append(f"{where}.summary.{key}: expected a non-negative integer")
                        ok = False
                    elif counts is not None and value != counts[key]:
                        errors.append(f"{where}.summary.{key}: stored {value!r}, recomputed {counts[key]!r}")
                        ok = False
                if not is_int(summary["testcaseEntriesInXml"]) or (counts is not None and summary["testcaseEntriesInXml"] != sum(counts.values())):
                    errors.append(f"{where}.summary.testcaseEntriesInXml: expected {sum(counts.values()) if counts is not None else 'the'} parsed testcase entry count")
                    ok = False
                if not isinstance(summary["compatibilityWarnings"], list) or not all(isinstance(x, str) for x in summary["compatibilityWarnings"]):
                    errors.append(f"{where}.summary.compatibilityWarnings: expected an array of strings")
                    ok = False
                if counts is not None and is_int(run["exitCode"]):
                    has_bad = counts["failed"] > 0 or counts["error"] > 0
                    if run["exitCode"] == 0 and has_bad:
                        errors.append(f"{where}.exitCode: 0 contradicts failed/error outcomes in the XML")
                        ok = False
                    if run["exitCode"] != 0 and not has_bad:
                        errors.append(f"{where}.exitCode: non-zero with no failed/error outcome (possible crash/truncation) is not accepted evidence")
                        ok = False
    elif summary is not None:
        errors.append(f"{where}.summary: must be null when accepted is false")
        ok = False

    if accepted and command_ok:
        declared, command_filter, conflict = _command_gtest_filter(command)
        if declared and conflict is None:
            expected_filter = command_filter if command_filter else None
            if run["filter"] != expected_filter:
                errors.append(f"{where}.filter: stored {run['filter']!r}, but command implies {expected_filter!r}")
                ok = False
        elif not declared and run["filter"] is not None:
            errors.append(f"{where}.filter: must be null when command has no --gtest_filter")
            ok = False

    if accepted and is_int(repeat) and issues_ok:
        has_repeat_warning = any(
            isinstance(item, dict) and item.get("code") == "TW-RUN-REPEAT-GT1" for item in run["issues"]
        )
        if repeat > 1 and not has_repeat_warning:
            errors.append(f"{where}.issues: a repeat > 1 accepted run must carry the TW-RUN-REPEAT-GT1 warning")
            ok = False
        if repeat == 1 and has_repeat_warning:
            errors.append(f"{where}.issues: TW-RUN-REPEAT-GT1 is inconsistent with repeat == 1")
            ok = False
    return ok


def verify_tests_domain(model: Dict[str, Any], errors: List[str]) -> None:
    """Append test-domain consistency problems to ``errors`` (empty means consistent).

    @satisfies TW-LLR-166
    @satisfies TW-LLR-167
    @satisfies TW-LLR-168
    """
    keys = ("tests", "testCases", "testRuns")
    present = [key for key in keys if key in model]
    if not present:
        return
    if len(present) != len(keys):
        errors.append(
            "test domain: optional top-level keys tests, testCases, testRuns must be present together (missing: "
            + ", ".join(key for key in keys if key not in model)
            + ")"
        )
        return
    tests = model.get("tests")
    test_cases = model.get("testCases")
    test_runs = model.get("testRuns")
    if not isinstance(tests, dict):
        errors.append("tests: expected an object")
        return
    t_required = (
        "collection", "sourceFiles", "sourceTemplates", "verificationCases", "unmappedTemplates",
        "orphanVerificationLinks", "projection", "requirementStates", "issues",
    )
    missing = [key for key in t_required if key not in tests]
    if missing:
        errors.append(f"tests: missing required key(s): {', '.join(missing)}")
        return

    collection = tests["collection"]
    coll_ok = _check_collection(errors, collection)
    files_ok, source_files = _check_source_files(errors, tests["sourceFiles"])
    templates_ok = _check_templates(errors, tests["sourceTemplates"], collection if isinstance(collection, dict) else None, source_files if files_ok else None)
    issues_ok = _check_issue_list(errors, "tests.issues", tests["issues"])

    template_map: Optional[Dict[str, Dict[str, Any]]] = None
    if templates_ok and isinstance(tests["sourceTemplates"], list):
        template_map = {t["templateKey"]: t for t in tests["sourceTemplates"]}

    cases_ok = _check_test_cases(errors, test_cases, template_map)
    if not isinstance(test_runs, list):
        errors.append("testRuns: expected an array")
        runs_ok = False
    else:
        runs_ok = True
        collection_commit = collection.get("commit") if isinstance(collection, dict) and isinstance(collection.get("commit"), str) else None
        prev_key = None
        for index, run in enumerate(test_runs):
            if not _check_run(errors, f"testRuns[{index}]", run, collection_commit):
                runs_ok = False
            if isinstance(run, dict):
                from .domain import _run_sort_key

                try:
                    key = _run_sort_key(run)
                except Exception:
                    key = None
                if key is not None:
                    if prev_key is not None and key < prev_key:
                        errors.append("testRuns: entries are not in canonical sorted order by (startedAt, runId)")
                        runs_ok = False
                    prev_key = key

    requirement_ids: List[str] = []
    raw_requirements = model.get("requirements")
    if isinstance(raw_requirements, list):
        for item in raw_requirements:
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                requirement_ids.append(item["id"])

    derived_ok = coll_ok and files_ok and templates_ok
    if derived_ok:
        expected_unmapped = derive_unmapped_templates(tests["sourceTemplates"])
        if tests["unmappedTemplates"] != expected_unmapped:
            errors.append("tests.unmappedTemplates: does not match sourceTemplates without verifies annotations")
        expected_orphans = derive_orphan_links(tests["sourceTemplates"], requirement_ids)
        if tests["orphanVerificationLinks"] != expected_orphans:
            errors.append("tests.orphanVerificationLinks: does not match verification declarations pointing outside the requirement snapshot")
        if tests["verificationCases"] != []:
            errors.append("tests.verificationCases: expected an empty array while collection.verificationCases is 'not_collected'")
        expected_status = "partial" if any(isinstance(i, dict) and i.get("severity") == "error" for i in tests["issues"]) else "complete"
        if collection["status"] != expected_status:
            errors.append(f"tests.collection.status: stored {collection['status']!r}, expected {expected_status!r} from issue severities")

    projection_ok = False
    if coll_ok and templates_ok and cases_ok and runs_ok and isinstance(tests["projection"], dict) and isinstance(tests["requirementStates"], list):
        projection_ok = True
        try:
            stored_projection = tests["projection"]
            stored_states = tests["requirementStates"]
            accepted_runs = [run for run in test_runs if run.get("accepted") is True]
            if not accepted_runs:
                expected = compute_projection(requirement_ids, tests["sourceTemplates"], test_cases, test_runs, collection, None)
                if stored_projection != expected["projection"]:
                    errors.append("tests.projection: does not match the derived no_accepted_run projection")
                if stored_states != expected["requirementStates"]:
                    errors.append("tests.requirementStates: expected an empty array when no accepted run exists")
            else:
                rule = stored_projection.get("selectionRule")
                selected_id = stored_projection.get("selectedRunId")
                if stored_projection.get("status") != "available":
                    errors.append("tests.projection.status: expected 'available' when an accepted run exists")
                expected = None
                if rule == "explicit-primary-run":
                    accepted_ids = {run["runId"] for run in accepted_runs}
                    if not isinstance(selected_id, str) or selected_id not in accepted_ids:
                        errors.append("tests.projection.selectedRunId: must name an accepted run when selectionRule is 'explicit-primary-run'")
                        projection_ok = False
                    else:
                        expected = compute_projection(requirement_ids, tests["sourceTemplates"], test_cases, test_runs, collection, selected_id)
                elif rule == "latest-startedAt-among-accepted":
                    expected = compute_projection(requirement_ids, tests["sourceTemplates"], test_cases, test_runs, collection, None)
                else:
                    errors.append("tests.projection.selectionRule: expected 'explicit-primary-run' or 'latest-startedAt-among-accepted'")
                    projection_ok = False
                if expected is not None:
                    if stored_projection != expected["projection"]:
                        errors.append("tests.projection: does not match the projection recomputed from the selected run")
                    if stored_states != expected["requirementStates"]:
                        errors.append("tests.requirementStates: does not match the per-requirement execution states recomputed from templates, testCases and the selected run")
        except Exception as exc:  # defensive: malformed optional data must never crash verify
            errors.append(f"test domain: projection could not be verified ({type(exc).__name__})")
            projection_ok = False
    elif coll_ok and templates_ok and cases_ok and runs_ok:
        errors.append("tests.projection / tests.requirementStates: expected an object / array")

    stats = model.get("stats")
    if isinstance(stats, dict):
        if "tests" not in stats:
            errors.append("stats.tests: missing required nested test-domain summary")
        elif coll_ok and templates_ok and cases_ok and runs_ok and issues_ok and projection_ok:
            try:
                expected_stats = compute_stats_tests(tests, test_cases, test_runs)
                if stats["tests"] != expected_stats:
                    errors.append("stats.tests: does not match the summary recomputed from tests/testCases/testRuns")
            except Exception as exc:
                errors.append(f"stats.tests: could not be verified ({type(exc).__name__})")
        elif not isinstance(stats["tests"], dict):
            errors.append("stats.tests: expected an object")
    else:
        errors.append("stats: expected an object to carry the optional tests summary")
