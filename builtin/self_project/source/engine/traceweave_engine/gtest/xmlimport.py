"""Strict GoogleTest XML report + CI run-manifest importer.

``parse_gtest_xml`` implements a strict subset of the JUnit-like report written
by GoogleTest (root ``<testsuites>`` / ``<testsuite>`` / ``<testcase>``).  It
never accepts DTDs, never guesses a passing outcome from a missing/inconsistent
``status``/``result``, and never copies raw failure/skip messages into the
normalised result: only SHA-256 digests of failure messages are retained.

``import_gtest_run`` turns XML bytes plus a manifest object into one canonical
``testRuns`` entry.  ``accepted`` only means the evidence is internally
consistent (hashes, argv filter, exit code vs outcomes, XML structure); it does
not authenticate the manifest, prove the binary hash or establish freshness.
"""

from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..errors import InputError
from .common import (
    HEX40_OR_64,
    HEX64,
    OUTCOMES,
    has_error,
    is_int,
    issue,
    parse_tz_datetime,
    safe_relative,
    sha256_hex,
    sha_prefixed,
)

MAX_XML_BYTES = 32 * 1024 * 1024
MAX_MANIFEST_BYTES = 1 * 1024 * 1024
MAX_REGISTRY_BYTES = 4 * 1024 * 1024
IMPORTER_ID = "traceweave_engine.gtest.import/1.0.0"


class GTestImportError(ValueError):
    """The XML cannot be interpreted safely; callers must never turn this into a pass.

    @satisfies TW-LLR-164
    """


def read_bounded_bytes(path: Path | str, limit: int, what: str) -> bytes:
    """Read a regular input file with a hard byte limit (raises ``InputError``)."""
    target = Path(path)
    try:
        stat = target.stat()
    except OSError as exc:
        raise InputError(f"cannot read {what} {target}: {exc.strerror or exc}") from exc
    if not target.is_file():
        raise InputError(f"{what} is not a regular file: {target}")
    if stat.st_size > limit:
        raise InputError(f"{what} {target} exceeds the {limit}-byte limit ({stat.st_size} bytes)")
    try:
        raw = target.read_bytes()
    except OSError as exc:
        raise InputError(f"cannot read {what} {target}: {exc.strerror or exc}") from exc
    if len(raw) > limit:
        raise InputError(f"{what} {target} exceeds the {limit}-byte limit ({len(raw)} bytes)")
    return raw


def load_manifest_file(path: Path | str) -> Any:
    """Read a CI run manifest JSON file (UTF-8, optional BOM) within the size limit.

    @satisfies TW-LLR-165
    """
    raw = read_bounded_bytes(path, MAX_MANIFEST_BYTES, "run manifest")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputError(f"run manifest {path} is not valid UTF-8") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"run manifest {path} is not valid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})") from exc


# --------------------------------------------------------------------------- manifest
def _command_gtest_filter(command: List[str]) -> Tuple[bool, Optional[str], Optional[str]]:
    """Return ``(declared, value, conflict)`` for ``--gtest_filter`` in a recorded argv.

    @satisfies TW-LLR-165
    """
    values: List[str] = []
    index = 0
    while index < len(command):
        token = command[index]
        if token.startswith("--gtest_filter="):
            values.append(token.split("=", 1)[1])
        elif token == "--gtest_filter":
            if index + 1 >= len(command):
                return True, None, "missing value after --gtest_filter"
            values.append(command[index + 1])
            index += 1
        index += 1
    if not values:
        return False, None, None
    if any(value != values[0] for value in values[1:]):
        return True, None, "conflicting --gtest_filter values in command"
    return True, values[0], None


def parse_command_repeat(command: Any) -> Tuple[int, Optional[str]]:
    """Return ``(repeat, problem)`` parsed from ``--gtest_repeat`` in argv (default 1).

    @satisfies TW-LLR-165
    """
    if not isinstance(command, list) or not all(isinstance(x, str) for x in command):
        return 1, None
    values: List[str] = []
    index = 0
    while index < len(command):
        token = command[index]
        if token.startswith("--gtest_repeat="):
            values.append(token.split("=", 1)[1])
        elif token == "--gtest_repeat":
            if index + 1 >= len(command):
                return 1, "missing value after --gtest_repeat"
            values.append(command[index + 1])
            index += 1
        index += 1
    if not values:
        return 1, None
    if any(value != values[0] for value in values[1:]):
        return 1, "conflicting --gtest_repeat values in command"
    try:
        repeat = int(values[0], 10)
    except ValueError:
        return 1, "--gtest_repeat value is not an integer"
    if repeat < 1:
        return 1, "--gtest_repeat value must be >= 1 for a bounded run"
    return repeat, None


def _validate_manifest(manifest: Any) -> List[Dict[str, Any]]:
    """Validate manifest shape, repository/commit/hash formats, times, command/filter and paths.

    @satisfies TW-LLR-165
    """
    issues: List[Dict[str, Any]] = []
    if not isinstance(manifest, dict):
        return [issue("TW-RUN-MANIFEST-SHAPE", "error", "run manifest is not a JSON object")]

    def require_string(key: str) -> Optional[str]:
        value = manifest.get(key)
        if not isinstance(value, str) or not value.strip():
            issues.append(issue("TW-RUN-MANIFEST-FIELD", "error", f"run manifest is missing non-empty string field {key}", field=key))
            return None
        return value

    for key in ("runId", "repoKey", "commit", "startedAt", "binarySha256", "xmlSha256"):
        require_string(key)

    commit = manifest.get("commit")
    if isinstance(commit, str) and not HEX40_OR_64.fullmatch(commit):
        issues.append(
            issue("TW-RUN-COMMIT-FORMAT", "error", "commit must be a full lower-case Git object hash (40 or 64 hex)", field="commit")
        )
    for key in ("binarySha256", "xmlSha256"):
        value = manifest.get(key)
        if isinstance(value, str) and not HEX64.fullmatch(value):
            issues.append(issue("TW-RUN-HASH-FORMAT", "error", f"{key} must be 64 lower-case hex characters", field=key))

    started_at = manifest.get("startedAt")
    started_dt: Optional[datetime] = None
    if isinstance(started_at, str) and started_at.strip():
        started_dt = parse_tz_datetime(started_at)
        if started_dt is None:
            issues.append(issue("TW-RUN-TIME-FORMAT", "error", "startedAt must be an ISO-8601 timestamp with a timezone", field="startedAt"))
    finished_raw = manifest.get("finishedAt")
    if finished_raw is not None:
        finished_dt = parse_tz_datetime(finished_raw) if isinstance(finished_raw, str) else None
        if finished_dt is None:
            issues.append(issue("TW-RUN-TIME-FORMAT", "error", "finishedAt must be an ISO-8601 timestamp with a timezone", field="finishedAt"))
        elif started_dt is not None and finished_dt < started_dt:
            issues.append(issue("TW-RUN-TIME-ORDER", "error", "finishedAt is earlier than startedAt", field="finishedAt"))

    framework = manifest.get("framework")
    if (
        not isinstance(framework, dict)
        or framework.get("name") != "GoogleTest"
        or not isinstance(framework.get("version"), str)
        or not framework.get("version", "").strip()
    ):
        issues.append(
            issue("TW-RUN-FRAMEWORK", "error", "framework must be {name:'GoogleTest', version:'<non-empty>'}; other frameworks need separate adapters", field="framework")
        )

    if not is_int(manifest.get("exitCode")):
        issues.append(issue("TW-RUN-EXITCODE", "error", "exitCode must be an integer recorded by the CI wrapper", field="exitCode"))

    command = manifest.get("command")
    command_ok = isinstance(command, list) and bool(command) and all(isinstance(x, str) for x in command)
    if not command_ok:
        issues.append(issue("TW-RUN-COMMAND", "error", "command must be a non-empty array of strings recording the actual argv", field="command"))
    if "filter" in manifest and manifest["filter"] is not None and not isinstance(manifest["filter"], str):
        issues.append(issue("TW-RUN-FILTER", "error", "filter must be a string or null", field="filter"))
    if command_ok:
        declared_filter, command_filter, conflict = _command_gtest_filter(command)
        manifest_filter = manifest.get("filter")
        if declared_filter and conflict:
            issues.append(
                issue(
                    "TW-RUN-FILTER-COMMAND-CONFLICT",
                    "error",
                    "--gtest_filter inside command is conflicting or has no value; the executed test scope is unknown",
                    conflict=conflict,
                )
            )
        elif declared_filter:
            if manifest_filter != command_filter:
                issues.append(
                    issue(
                        "TW-RUN-FILTER-MISMATCH",
                        "error",
                        "manifest.filter does not equal the --gtest_filter value in command; normalised metadata would contradict the recorded argv",
                        filter=manifest_filter,
                        commandFilter=command_filter,
                    )
                )
        elif manifest_filter not in (None, ""):
            issues.append(
                issue(
                    "TW-RUN-FILTER-MISMATCH",
                    "error",
                    "manifest.filter is non-empty but command has no --gtest_filter; the filter cannot be confirmed",
                    filter=manifest_filter,
                )
            )
        _repeat, repeat_problem = parse_command_repeat(command)
        if repeat_problem:
            issues.append(issue("TW-RUN-REPEAT-INVALID", "error", repeat_problem, field="command"))

    if not isinstance(manifest.get("compiler"), str) or not manifest.get("compiler", "").strip():
        issues.append(issue("TW-RUN-COMPILER", "error", "compiler must be a non-empty string", field="compiler"))

    # Optional path fields must be workspace/evidence-relative POSIX paths; an
    # absolute host path is never copied into the canonical model.
    if "xmlPath" in manifest and manifest["xmlPath"] is not None:
        if not safe_relative(manifest["xmlPath"]):
            issues.append(issue("TW-RUN-PATH-UNSAFE", "error", "xmlPath must be null or a relative POSIX path without '..'", field="xmlPath"))
    log_ref = manifest.get("logRef")
    if log_ref is not None:
        if not isinstance(log_ref, dict):
            issues.append(issue("TW-RUN-LOGREF", "error", "logRef must be an object when present", field="logRef"))
        else:
            if "sha256" in log_ref and log_ref["sha256"] is not None:
                value = log_ref["sha256"]
                if not isinstance(value, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
                    issues.append(issue("TW-RUN-LOGREF", "error", "logRef.sha256 must be 'sha256:<64 lower-case hex>'", field="logRef.sha256"))
            if "path" in log_ref and log_ref["path"] is not None and not safe_relative(log_ref["path"]):
                issues.append(issue("TW-RUN-PATH-UNSAFE", "error", "logRef.path must be null or a relative POSIX path without '..'", field="logRef.path"))
    return issues


# --------------------------------------------------------------------------- XML
def parse_gtest_xml(data: bytes) -> Dict[str, Any]:
    """Parse one captured GoogleTest XML report.  Never accepts DTD/ENTITY.

    @satisfies TW-LLR-164
    """
    if len(data) > MAX_XML_BYTES:
        raise GTestImportError(f"XML exceeds size limit ({MAX_XML_BYTES} bytes)")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise GTestImportError("XML is not UTF-8") from exc
    if re.search(r"<!\s*(DOCTYPE|ENTITY)\b", text, flags=re.IGNORECASE):
        raise GTestImportError("DTD/ENTITY declarations are not accepted")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise GTestImportError(f"XML parse error: {exc}") from exc
    if root.tag != "testsuites":
        raise GTestImportError("root element is not <testsuites>")

    results: List[Dict[str, Any]] = []
    issues: List[Dict[str, Any]] = []
    compat_warnings: List[str] = []
    declared: Dict[str, Any] = {
        key: root.get(key) for key in ("tests", "failures", "disabled", "errors", "time", "timestamp", "name")
    }

    for suite_idx, suite in enumerate(root):
        if suite.tag != "testsuite":
            issues.append(
                issue("TW-GTEST-UNEXPECTED-ELEMENT", "warning", "unknown child of <testsuites> ignored", element=suite.tag, index=suite_idx)
            )
            continue
        suite_name_raw = suite.get("name")
        suite_name = suite_name_raw.strip() if suite_name_raw and suite_name_raw.strip() else ""
        if not suite_name:
            issues.append(
                issue("TW-GTEST-MISSING-SUITE-NAME", "error", "testsuite lacks a name; its testcases cannot be joined by name", index=suite_idx)
            )
        for case_idx, case in enumerate(suite):
            if case.tag != "testcase":
                if case.tag == "testsuite":
                    issues.append(
                        issue("TW-GTEST-NESTED-SUITE-UNSUPPORTED", "error", "nested testsuite is not supported; the report is incomplete", suite=suite_name)
                    )
                continue
            name = (case.get("name") or "").strip()
            classname = (case.get("classname") or "").strip()
            use_classname = classname or suite_name
            compat: List[str] = []
            if not suite_name or not name or not use_classname:
                issues.append(
                    issue(
                        "TW-GTEST-MISSING-TEST-NAME",
                        "error",
                        "testcase lacks a usable classname/testsuite name or test name; no unique join is possible",
                        suite=suite_name,
                        index=case_idx,
                    )
                )
                results.append(
                    {
                        "fullName": f"<malformed:{suite_idx}:{case_idx}>",
                        "suite": suite_name,
                        "name": name,
                        "outcome": "error",
                        "durationSeconds": None,
                        "failureCount": 0,
                        "failureMessageDigests": [],
                        "compatibilityWarnings": compat,
                        "reason": "missing_name_or_suite",
                    }
                )
                continue
            full_name = f"{use_classname}.{name}"
            if not classname:
                compat.append("classname_filled_from_testsuite")
            status = case.get("status")
            result = case.get("result")
            failures = list(case.findall("failure"))
            errors = list(case.findall("error"))
            skipped_nodes = list(case.findall("skipped"))
            # Only SHA-256 digests of failure messages are retained; raw text never is.
            failure_digests: List[str] = []
            for failure in failures:
                message = failure.get("message")
                if message is None:
                    message = failure.text or ""
                failure_digests.append("sha256:" + sha256_hex(message.encode("utf-8")))
            if failures:
                outcome = "failed"
            elif errors:
                outcome = "error"
            elif skipped_nodes or result == "skipped":
                outcome = "skipped"
            elif status is None:
                outcome = "error"
                issues.append(
                    issue(
                        "TW-GTEST-MISSING-STATUS",
                        "error",
                        "testcase lacks a status attribute; a passing outcome cannot be inferred",
                        test=full_name,
                        result=result,
                    )
                )
            elif status == "notrun":
                if result == "suppressed" and (
                    name.startswith("DISABLED_") or use_classname.startswith("DISABLED_") or "/DISABLED_" in use_classname
                ):
                    outcome = "disabled"
                elif result == "suppressed":
                    outcome = "notrun"
                else:
                    outcome = "error"
                    issues.append(
                        issue(
                            "TW-GTEST-INCONSISTENT-OUTCOME",
                            "error",
                            "status=notrun with an unsupported result shape; not guessed as passed",
                            test=full_name,
                            result=result,
                        )
                    )
            elif status == "run":
                if result == "completed":
                    outcome = "passed"
                elif result is None:
                    outcome = "passed"
                    compat.append("legacy_run_without_result")
                    if "legacy_run_without_result" not in compat_warnings:
                        compat_warnings.append("legacy_run_without_result")
                else:
                    outcome = "error"
                    issues.append(
                        issue(
                            "TW-GTEST-UNKNOWN-RESULT",
                            "error",
                            "status=run with an unknown result value; not guessed as passed",
                            test=full_name,
                            result=result,
                        )
                    )
            else:
                outcome = "error"
                issues.append(
                    issue(
                        "TW-GTEST-UNKNOWN-STATUS",
                        "error",
                        "unknown status/result combination; not guessed as passed",
                        test=full_name,
                        status=status,
                        result=result,
                    )
                )
            duration: Optional[float]
            raw_time = case.get("time")
            try:
                duration = float(raw_time) if raw_time is not None else None
                if duration is not None and (not math.isfinite(duration) or duration < 0):
                    duration = None
            except (TypeError, ValueError):
                duration = None
            if duration is None and raw_time is not None:
                issues.append(
                    issue(
                        "TW-GTEST-INVALID-DURATION",
                        "warning",
                        "testcase time is not a finite non-negative number; durationSeconds is null",
                        test=full_name,
                    )
                )
            results.append(
                {
                    "fullName": full_name,
                    "suite": use_classname,
                    "name": name,
                    "outcome": outcome,
                    "durationSeconds": duration,
                    "failureCount": len(failures),
                    "failureMessageDigests": failure_digests,
                    "compatibilityWarnings": compat,
                }
            )

    # Duplicate result names are ambiguous: poison every duplicate, never pick one.
    seen_names: Dict[str, int] = {}
    for item in results:
        seen_names[item["fullName"]] = seen_names.get(item["fullName"], 0) + 1
    for item in results:
        if seen_names.get(item["fullName"], 0) > 1:
            item["outcome"] = "error"
            item["reason"] = "duplicate_fullname_in_one_xml"
            issues.append(
                issue(
                    "TW-GTEST-DUPLICATE-RESULT",
                    "error",
                    "the same fullName occurs more than once in one XML; every duplicate is marked error",
                    test=item["fullName"],
                    occurrences=seen_names[item["fullName"]],
                )
            )

    counts = {key: 0 for key in OUTCOMES}
    for item in results:
        if item["outcome"] in counts:
            counts[item["outcome"]] += 1
    total = len(results)

    for attr in ("tests", "failures", "disabled", "errors"):
        raw = declared.get(attr)
        if raw is None:
            issues.append(
                issue("TW-GTEST-ROOT-COUNT-MISSING", "warning", f"testsuites is missing counter attribute {attr}", attribute=attr)
            )
            continue
        try:
            value = int(raw)
            if value < 0:
                raise ValueError
            declared[attr] = value
        except (TypeError, ValueError):
            issues.append(
                issue("TW-GTEST-ROOT-COUNT-INVALID", "error", f"testsuites.{attr} is not a non-negative integer", attribute=attr, value=raw)
            )
    if is_int(declared.get("tests")) and declared["tests"] != total:
        issues.append(
            issue(
                "TW-GTEST-COUNT-MISMATCH",
                "error",
                "testsuites tests counter does not equal the parsed testcase entry count; report may be incomplete",
                declared=declared["tests"],
                parsed=total,
            )
        )
    if is_int(declared.get("failures")) and declared["failures"] != counts["failed"]:
        issues.append(
            issue(
                "TW-GTEST-COUNT-MISMATCH",
                "error",
                "testsuites failures counter does not equal the parsed failed testcase count",
                declared=declared["failures"],
                parsed=counts["failed"],
            )
        )
    if is_int(declared.get("errors")) and declared["errors"] > 0:
        issues.append(
            issue(
                "TW-GTEST-REPORT-DECLARES-ERRORS",
                "error",
                "testsuites errors > 0; this run cannot be used as all-passed evidence",
                declared=declared["errors"],
            )
        )
    declared_disabled_by_name = sum(
        1
        for item in results
        if item["name"].startswith("DISABLED_") or item["suite"].startswith("DISABLED_") or "/DISABLED_" in item["suite"]
    )
    if is_int(declared.get("disabled")) and declared["disabled"] != declared_disabled_by_name:
        issues.append(
            issue(
                "TW-GTEST-DISABLED-COUNT-MISMATCH",
                "warning",
                "testsuites disabled counter does not equal the number of DISABLED_-named entries; original value kept for review",
                declared=declared["disabled"],
                parsed=declared_disabled_by_name,
            )
        )
    return {
        "results": results,
        "issues": issues,
        "declared": declared,
        "compatibilityWarnings": compat_warnings,
        "counts": counts,
    }


# --------------------------------------------------------------------------- run
def _nonempty_str(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value.strip() else None


def import_gtest_run(
    xml_bytes: bytes,
    manifest: Any,
    *,
    collection_commit: Optional[str] = None,
    source_snapshot_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Return one canonical ``testRuns`` entry from raw XML bytes and a manifest object.

    @satisfies TW-LLR-164
    @satisfies TW-LLR-165
    """
    issues: List[Dict[str, Any]] = list(_validate_manifest(manifest))
    manifest_dict: Dict[str, Any] = manifest if isinstance(manifest, dict) else {}
    computed_xml = sha256_hex(xml_bytes)

    if isinstance(manifest, dict) and manifest.get("xmlSha256") != computed_xml:
        issues.append(
            issue(
                "TW-RUN-XML-HASH-MISMATCH",
                "error",
                "actual SHA-256 of the GTest XML differs from the run manifest xmlSha256",
                expected=manifest.get("xmlSha256"),
                actual=computed_xml,
            )
        )
    parsed: Optional[Dict[str, Any]] = None
    try:
        parsed = parse_gtest_xml(xml_bytes)
        issues.extend(parsed["issues"])
    except GTestImportError as exc:
        issues.append(issue("TW-GTEST-XML-REJECTED", "error", f"GTest XML rejected: {exc}"))

    if parsed is not None and isinstance(manifest, dict):
        exit_code = manifest.get("exitCode")
        counts = parsed["counts"]
        has_bad = counts["failed"] > 0 or counts["error"] > 0
        if is_int(exit_code) and exit_code == 0 and has_bad:
            issues.append(
                issue(
                    "TW-GTEST-EXIT0-WITH-BAD-OUTCOMES",
                    "error",
                    "CI exitCode=0 but the XML contains failed/error outcomes; evidence contradicts itself",
                    exitCode=exit_code,
                    counts=counts,
                )
            )
        if is_int(exit_code) and exit_code != 0 and not has_bad:
            issues.append(
                issue(
                    "TW-GTEST-NONZERO-EXIT-UNEXPLAINED",
                    "error",
                    "CI exitCode is non-zero but the XML has no failed/error outcomes; possible crash or truncation",
                    exitCode=exit_code,
                    counts=counts,
                )
            )

    command = manifest_dict.get("command")
    repeat, _repeat_problem = parse_command_repeat(command)
    if repeat > 1:
        issues.append(
            issue(
                "TW-RUN-REPEAT-GT1",
                "warning",
                "command used --gtest_repeat > 1; the XML holds one testcase per test and does not prove every iteration, so results are single-round outcomes only (no retry aggregation)",
                repeat=repeat,
            )
        )

    accepted = parsed is not None and isinstance(manifest, dict) and not has_error(issues)

    commit = _nonempty_str(manifest_dict.get("commit"))
    commit_ok = commit if isinstance(commit, str) and HEX40_OR_64.fullmatch(commit) else None
    binary_raw = _nonempty_str(manifest_dict.get("binarySha256"))
    binary_ok = binary_raw if isinstance(binary_raw, str) and HEX64.fullmatch(binary_raw) else None
    if collection_commit is None or commit_ok is None:
        freshness = "unknown"
    elif commit_ok == collection_commit:
        freshness = "current"
    else:
        freshness = "stale"

    framework_raw = manifest_dict.get("framework")
    framework: Optional[Dict[str, str]] = None
    if isinstance(framework_raw, dict) and isinstance(framework_raw.get("name"), str) and isinstance(framework_raw.get("version"), str):
        framework = {"name": framework_raw["name"], "version": framework_raw["version"]}

    started_raw = manifest_dict.get("startedAt")
    finished_raw = manifest_dict.get("finishedAt")
    started = started_raw if parse_tz_datetime(started_raw) is not None else None
    finished = finished_raw if parse_tz_datetime(finished_raw) is not None else None

    xml_path_raw = manifest_dict.get("xmlPath")
    xml_path = xml_path_raw if safe_relative(xml_path_raw) else None
    stdout_sha: Optional[str] = None
    log_ref = manifest_dict.get("logRef")
    if isinstance(log_ref, dict):
        log_sha = log_ref.get("sha256")
        if isinstance(log_sha, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", log_sha):
            stdout_sha = log_sha

    filter_raw = manifest_dict.get("filter")
    canonical_filter = filter_raw if isinstance(filter_raw, str) and filter_raw != "" else None

    run_id = _nonempty_str(manifest_dict.get("runId"))
    if run_id is None:
        run_id = "rejected-run"

    if accepted and parsed is not None and binary_ok is not None:
        results: List[Dict[str, Any]] = [
            {
                "binarySha256": sha_prefixed(binary_ok),
                "fullName": item["fullName"],
                "outcome": item["outcome"],
                "durationSeconds": item["durationSeconds"],
                "failureCount": item["failureCount"],
                "failureMessageDigests": list(item["failureMessageDigests"]),
                "compatibilityWarnings": list(item["compatibilityWarnings"]),
            }
            for item in parsed["results"]
        ]
        summary: Optional[Dict[str, Any]] = {
            "passed": parsed["counts"]["passed"],
            "failed": parsed["counts"]["failed"],
            "skipped": parsed["counts"]["skipped"],
            "disabled": parsed["counts"]["disabled"],
            "notrun": parsed["counts"]["notrun"],
            "error": parsed["counts"]["error"],
            "testcaseEntriesInXml": len(parsed["results"]),
            "compatibilityWarnings": list(parsed["compatibilityWarnings"]),
        }
    else:
        results = []
        summary = None

    return {
        "runId": run_id,
        "accepted": bool(accepted),
        "binding": {
            "repoKey": _nonempty_str(manifest_dict.get("repoKey")),
            "commit": commit_ok,
            "binarySha256": sha_prefixed(binary_ok) if binary_ok is not None else None,
            "sourceSnapshotId": source_snapshot_id,
            "freshness": freshness,
        },
        "framework": framework,
        "compiler": _nonempty_str(manifest_dict.get("compiler")),
        "command": [x for x in command if isinstance(x, str)] if isinstance(command, list) else [],
        "filter": canonical_filter,
        "repeat": repeat,
        "exitCode": manifest_dict.get("exitCode") if is_int(manifest_dict.get("exitCode")) else None,
        "startedAt": started,
        "finishedAt": finished,
        "rawEvidence": {
            "xmlPath": xml_path,
            "xmlSha256": sha_prefixed(computed_xml),
            "stdoutSha256": stdout_sha,
            "sizeBytes": len(xml_bytes),
        },
        "results": results,
        "summary": summary,
        "issues": issues,
    }
