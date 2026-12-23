"""Static ``@verifies`` links plus a normalized verification run -> model block.

The optional top-level ``verification`` object of a ``traceweave/v1`` model is
built here and strictly re-derived by :func:`verify_verification` (called from
:func:`traceweave_engine.verify.verify_model`).  It never contributes to
``codeLocations``, ``gaps``, ``orphans``, ``stats`` or annotation coverage.

Schema (``traceweave.verification/v1``)
---------------------------------------

``verification`` (omitted when there are no ``@verifies`` annotations at all
and no verification run was supplied)::

    {
      "schemaVersion": "traceweave.verification/v1",
      "status": "collected" | "not-collected",
      "links": [
        {
          "requirementId": str, "file": str, "symbol": str, "signature": str,
          "anchorLine": int, "tagLine": int, "testId": str, "tag": "@verifies"
        }
      ],
      "cases": [
        {
          "testId": str, "suite": str, "classname": str, "name": str,
          "status": "passed" | "failed" | "error" | "skipped",
          "durationSeconds": number | null, "message": str,
          "requirementIds": [str, ...]
        }
      ],
      "run": null | {
        "schemaVersion": "traceweave.verification-run/v1",
        "reportSha256": "<64 lowercase hex>",
        "junitSha256": "<64 lowercase hex>",        # optional passthrough
        "metadataSha256": "<64 lowercase hex>",
        "sourceDigest": "sha256:<64 lowercase hex>",
        "commit": str,
        "repository": str,                          # optional passthrough
        "ref": str,                                 # optional passthrough
        "producer": str, "workflow": str, "runId": str, "runAttempt": str,
        "job": str, "runnerOs": str, "pythonVersion": str,
        "generatedAt": "<ISO-8601 UTC ...Z>"
      },
      "summary": {
        "status": "passed" | "failed" | "incomplete" | "not-collected" | "no-tests",
        "mappedRequirements": [str, ...], "passedRequirements": [str, ...],
        "failedRequirements": [str, ...], "pendingRequirements": [str, ...],
        "testCasesTotal": int, "passed": int, "failed": int, "error": int,
        "skipped": int, "mappedCases": int, "unmappedCases": int
      }
    }

Semantics
---------

* ``links`` are valid static ``@verifies`` annotations pointing at declared
  requirement IDs and recognised test targets.  ``testId`` joins links to
  cases by exact string equality.
* ``cases`` contains every case of the supplied run in input order.  Each
  case's ``requirementIds`` is the sorted list of requirement IDs linked to
  its ``testId`` (empty for an unmapped case).
* A requirement with at least one link is *mapped*.  It is ``passed`` only
  when every static link to it has a corresponding case result, at least one
  result exists, and every linked case result is ``passed``.  Any mapped
  ``failed``/``error`` case makes it ``failed`` (even if another linked test
  is missing).  A linked requirement with no mapped case, a static link whose
  testId has no case result, or only ``skipped`` mapped cases (or a mix of
  skipped and passed), is ``pending``.
* ``mappedRequirements`` = mapped requirements (sorted);
  ``passedRequirements`` / ``failedRequirements`` / ``pendingRequirements``
  partition it and are sorted.  Requirements without links are unmapped and
  never appear in these arrays, even if unrelated tests passed.
* ``mappedCases`` counts cases with a non-empty ``requirementIds``;
  ``unmappedCases = testCasesTotal - mappedCases``.  Status counts are over
  all cases of the run.
* Overall ``summary.status``:

  - ``not-collected`` when no run was supplied (``run`` is null);
  - ``failed`` when any case is ``failed``/``error`` or any requirement failed;
  - ``passed`` when no failures, at least one mapped requirement and no
    pending requirement;
  - ``no-tests`` when a run was supplied, there are no failures and no mapped
    requirements (even if the run contains unmapped passing tests);
  - ``incomplete`` otherwise (some mapped requirements are pending).

Run normalization
-----------------

:func:`build_model` takes ``verification_run=`` as a normalized dictionary
with schema ``traceweave.verification-run/v1``.  Run/attempt identifiers may
be strings or integers (normalized to strings).  Messages longer than
:data:`MAX_MESSAGE_CHARS` are truncated; over-long identifiers are rejected.
"""

from __future__ import annotations

import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .errors import InputError
from .modelio import strict_json_loads

VERIFICATION_SCHEMA_VERSION = "traceweave.verification/v1"
RUN_SCHEMA_VERSION = "traceweave.verification-run/v1"

#: Bounds enforced by normalization and by the model verifier.
MAX_TEST_ID_CHARS = 512
MAX_CASE_FIELD_CHARS = 512
MAX_MESSAGE_CHARS = 2000
MAX_RUN_FIELD_CHARS = 2048
MAX_LINKS = 200_000
MAX_CASES = 200_000

CASE_STATUSES = ("passed", "failed", "error", "skipped")
SUMMARY_STATUSES = ("passed", "failed", "incomplete", "not-collected", "no-tests")

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_SOURCE_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
_ISO_UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")

_RUN_REQUIRED = (
    "schemaVersion",
    "reportSha256",
    "metadataSha256",
    "sourceDigest",
    "commit",
    "producer",
    "workflow",
    "runId",
    "runAttempt",
    "job",
    "runnerOs",
    "pythonVersion",
    "generatedAt",
)
_RUN_OPTIONAL = ("junitSha256", "repository", "ref")
_RUN_KEYS = _RUN_REQUIRED + _RUN_OPTIONAL

_LINK_KEYS = (
    "requirementId",
    "file",
    "symbol",
    "signature",
    "anchorLine",
    "tagLine",
    "testId",
    "tag",
)
_CASE_KEYS = (
    "testId",
    "suite",
    "classname",
    "name",
    "status",
    "durationSeconds",
    "message",
    "requirementIds",
)
_SUMMARY_KEYS = (
    "status",
    "mappedRequirements",
    "passedRequirements",
    "failedRequirements",
    "pendingRequirements",
    "testCasesTotal",
    "passed",
    "failed",
    "error",
    "skipped",
    "mappedCases",
    "unmappedCases",
)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    return math.isfinite(float(value))


def _valid_iso_utc(value: object) -> bool:
    if not isinstance(value, str) or not _ISO_UTC.match(value):
        return False
    try:
        datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        return False
    return True


def _safe_relative(value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False
    if value.startswith("/") or "\\" in value or "\x00" in value:
        return False
    if re.match(r"^[A-Za-z]:", value):
        return False
    parts = value.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def _bounded_str(
    value: object,
    *,
    where: str,
    errors: List[str],
    max_chars: int = MAX_RUN_FIELD_CHARS,
    allow_empty: bool = False,
) -> Optional[str]:
    if not isinstance(value, str):
        errors.append(f"{where}: expected a string")
        return None
    if not value.strip() and not allow_empty:
        errors.append(f"{where}: expected a non-empty string")
        return None
    if len(value) > max_chars:
        errors.append(f"{where}: exceeds maximum length {max_chars} characters")
        return None
    return value


def _normalize_run(run: Any) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Validate a ``traceweave.verification-run/v1`` mapping.

    Returns ``(run_block, cases)``; raises :class:`InputError` with every
    structural problem found (field paths included) on invalid input.
    """
    if not isinstance(run, Mapping):
        raise InputError("verification run: expected a JSON object")
    errors: List[str] = []

    def fail() -> None:
        raise InputError("invalid verification run: " + "; ".join(errors[:24]))

    schema = run.get("schemaVersion")
    if schema != RUN_SCHEMA_VERSION:
        errors.append(
            f"schemaVersion: expected {RUN_SCHEMA_VERSION!r}, got {schema!r}"
        )
    for key in ("reportSha256", "metadataSha256"):
        value = run.get(key)
        if not isinstance(value, str) or not _HEX64.match(value):
            errors.append(f"{key}: expected 64 lower-case hex characters")
    source_digest = run.get("sourceDigest")
    if not isinstance(source_digest, str) or not _SOURCE_DIGEST.match(source_digest):
        errors.append("sourceDigest: expected 'sha256:' followed by 64 lower-case hex characters")
    if "junitSha256" in run:
        value = run.get("junitSha256")
        if not isinstance(value, str) or not _HEX64.match(value):
            errors.append("junitSha256: expected 64 lower-case hex characters")
    generated_at = run.get("generatedAt")
    if not _valid_iso_utc(generated_at):
        errors.append("generatedAt: expected an ISO-8601 UTC timestamp ending in 'Z'")

    normalized: Dict[str, Any] = {"schemaVersion": RUN_SCHEMA_VERSION}
    normalized["reportSha256"] = run.get("reportSha256")
    if "junitSha256" in run:
        normalized["junitSha256"] = run.get("junitSha256")
    normalized["metadataSha256"] = run.get("metadataSha256")
    normalized["sourceDigest"] = source_digest

    # commit and free-form CI provenance strings.
    commit = _bounded_str(run.get("commit"), where="commit", errors=errors)
    if commit is not None:
        normalized["commit"] = commit
    if "repository" in run:
        repo = _bounded_str(run.get("repository"), where="repository", errors=errors, max_chars=MAX_TEST_ID_CHARS)
        if repo is not None:
            normalized["repository"] = repo
    if "ref" in run:
        ref = _bounded_str(run.get("ref"), where="ref", errors=errors, max_chars=MAX_TEST_ID_CHARS)
        if ref is not None:
            normalized["ref"] = ref
    for key in ("producer", "workflow", "job", "runnerOs", "pythonVersion"):
        value = _bounded_str(run.get(key), where=key, errors=errors)
        if value is not None:
            normalized[key] = value
    for key in ("runId", "runAttempt"):
        value = run.get(key)
        if _is_int(value):
            value = str(value)
        value = _bounded_str(
            value, where=key, errors=errors, max_chars=MAX_CASE_FIELD_CHARS
        )
        if value is not None:
            normalized[key] = value
    if _valid_iso_utc(generated_at):
        normalized["generatedAt"] = generated_at

    raw_cases = run.get("cases")
    cases: List[Dict[str, Any]] = []
    if not isinstance(raw_cases, list):
        errors.append("cases: expected an array")
        fail()
    if len(raw_cases) > MAX_CASES:
        errors.append(f"cases: too many cases ({len(raw_cases)} > {MAX_CASES})")
        fail()
    seen_test_ids: Dict[str, int] = {}
    for index, raw in enumerate(raw_cases):
        where = f"cases[{index}]"
        if not isinstance(raw, Mapping):
            errors.append(f"{where}: expected an object")
            continue
        test_id = raw.get("testId")
        if not isinstance(test_id, str) or not test_id.strip():
            errors.append(f"{where}.testId: expected a non-empty string")
            continue
        if len(test_id) > MAX_TEST_ID_CHARS:
            errors.append(
                f"{where}.testId: exceeds maximum length {MAX_TEST_ID_CHARS} characters"
            )
            continue
        if test_id in seen_test_ids:
            errors.append(
                f"{where}.testId: duplicate testId {test_id!r} (first at cases[{seen_test_ids[test_id]}])"
            )
            continue
        seen_test_ids[test_id] = index

        status = raw.get("status")
        if status not in CASE_STATUSES:
            errors.append(
                f"{where}.status: expected one of {list(CASE_STATUSES)}, got {status!r}"
            )
        default_class, _, default_name = test_id.rpartition("::")
        raw_suite = raw.get("suite", "")
        suite = "" if raw_suite is None else raw_suite
        if not isinstance(suite, str):
            errors.append(f"{where}.suite: expected a string")
            suite = ""
        elif len(suite) > MAX_CASE_FIELD_CHARS:
            errors.append(
                f"{where}.suite: exceeds maximum length {MAX_CASE_FIELD_CHARS} characters"
            )
        raw_classname = raw.get("classname")
        if raw_classname is None:
            classname = default_class
        else:
            classname = raw_classname
        if not isinstance(classname, str):
            errors.append(f"{where}.classname: expected a string")
            classname = ""
        elif len(classname) > MAX_CASE_FIELD_CHARS:
            errors.append(
                f"{where}.classname: exceeds maximum length {MAX_CASE_FIELD_CHARS} characters"
            )
        raw_name = raw.get("name")
        if raw_name is None:
            name = default_name if default_class else test_id
        else:
            name = raw_name
        if not isinstance(name, str) or not name:
            errors.append(f"{where}.name: expected a non-empty string")
            name = ""
        elif len(name) > MAX_CASE_FIELD_CHARS:
            errors.append(
                f"{where}.name: exceeds maximum length {MAX_CASE_FIELD_CHARS} characters"
            )

        if "durationSeconds" not in raw or raw.get("durationSeconds") is None:
            duration: Optional[float] = None
        else:
            raw_duration = raw.get("durationSeconds")
            if not _is_number(raw_duration) or float(raw_duration) < 0:
                errors.append(
                    f"{where}.durationSeconds: expected null or a finite non-negative number"
                )
                duration = None
            else:
                duration = raw_duration
        raw_message = raw.get("message", "")
        if raw_message is None:
            raw_message = ""
        if not isinstance(raw_message, str):
            errors.append(f"{where}.message: expected a string")
            raw_message = ""
        message = raw_message[:MAX_MESSAGE_CHARS]

        if status not in CASE_STATUSES or test_id not in seen_test_ids or seen_test_ids[test_id] != index:
            continue
        if (
            errors
            and any(err.startswith(where) for err in errors)
        ):
            # Keep the case only when every field normalized cleanly.
            continue
        cases.append(
            {
                "testId": test_id,
                "suite": suite,
                "classname": classname,
                "name": name,
                "status": status,
                "durationSeconds": duration,
                "message": message,
                "requirementIds": [],
            }
        )
    if errors:
        # Cases skipped because of earlier errors are irrelevant; report all
        # diagnostics together.
        fail()
    return normalized, cases


def _canonical_links(links: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Copy, sort and de-duplicate static verification links."""
    if len(links) > MAX_LINKS:
        raise InputError(f"too many @verifies links ({len(links)} > {MAX_LINKS})")
    canonical: List[Dict[str, Any]] = []
    for raw in links:
        canonical.append(
            {
                "requirementId": raw["requirementId"],
                "file": raw["file"],
                "symbol": raw["symbol"],
                "signature": raw["signature"],
                "anchorLine": int(raw["anchorLine"]),
                "tagLine": int(raw["tagLine"]),
                "testId": raw["testId"],
                "tag": raw["tag"],
            }
        )
    canonical.sort(
        key=lambda item: (
            item["file"],
            item["anchorLine"],
            item["tagLine"],
            item["requirementId"],
            item["testId"],
            item["symbol"],
        )
    )
    deduped: List[Dict[str, Any]] = []
    seen: set[Tuple[str, str]] = set()
    for link in canonical:
        key = (link["requirementId"], link["testId"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(link)
    return deduped


def summarize_verification(
    links: Sequence[Mapping[str, Any]],
    cases: Sequence[Mapping[str, Any]],
    run: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Recompute the ``verification.summary`` block from links, cases and run."""
    mapped_set = sorted({link["requirementId"] for link in links})
    test_ids_by_requirement: Dict[str, set[str]] = {}
    for link in links:
        test_ids_by_requirement.setdefault(link["requirementId"], set()).add(link["testId"])
    case_by_test_id = {case["testId"]: case for case in cases}
    passed_requirements: List[str] = []
    failed_requirements: List[str] = []
    pending_requirements: List[str] = []
    for rid in mapped_set:
        linked_test_ids = test_ids_by_requirement.get(rid, set())
        linked_cases = [
            case_by_test_id[test_id]
            for test_id in linked_test_ids
            if test_id in case_by_test_id
        ]
        statuses = [case["status"] for case in linked_cases]
        has_missing_result = any(test_id not in case_by_test_id for test_id in linked_test_ids)
        if any(status in ("failed", "error") for status in statuses):
            failed_requirements.append(rid)
        elif statuses and not has_missing_result and all(status == "passed" for status in statuses):
            passed_requirements.append(rid)
        else:
            pending_requirements.append(rid)

    counts = {status: 0 for status in CASE_STATUSES}
    mapped_cases = 0
    for case in cases:
        counts[case["status"]] = counts.get(case["status"], 0) + 1
        if case.get("requirementIds"):
            mapped_cases += 1
    total = len(cases)
    if run is None:
        overall = "not-collected"
    elif counts["failed"] > 0 or counts["error"] > 0 or failed_requirements:
        overall = "failed"
    elif mapped_set and not pending_requirements:
        overall = "passed"
    elif not mapped_set:
        overall = "no-tests"
    else:
        overall = "incomplete"
    return {
        "status": overall,
        "mappedRequirements": mapped_set,
        "passedRequirements": passed_requirements,
        "failedRequirements": failed_requirements,
        "pendingRequirements": pending_requirements,
        "testCasesTotal": total,
        "passed": counts["passed"],
        "failed": counts["failed"],
        "error": counts["error"],
        "skipped": counts["skipped"],
        "mappedCases": mapped_cases,
        "unmappedCases": total - mapped_cases,
    }


def build_verification(
    links: Sequence[Mapping[str, Any]],
    verification_run: Optional[Mapping[str, Any]] = None,
    *,
    saw_verifies: bool = False,
) -> Optional[Dict[str, Any]]:
    """Build the optional ``verification`` model block.

    Returns ``None`` when there are no static links, no run and no
    ``@verifies`` annotation was seen anywhere (the block is then omitted).
    Raises :class:`InputError` for a malformed normalized run.
    """
    canonical_links = _canonical_links(links)
    if verification_run is None:
        run_block: Optional[Dict[str, Any]] = None
        raw_cases: List[Dict[str, Any]] = []
        status = "not-collected"
    else:
        run_block, raw_cases = _normalize_run(verification_run)
        status = "collected"

    requirements_by_test: Dict[str, set[str]] = {}
    for link in canonical_links:
        requirements_by_test.setdefault(link["testId"], set()).add(link["requirementId"])
    cases: List[Dict[str, Any]] = []
    for raw in raw_cases:
        case = dict(raw)
        case["requirementIds"] = sorted(requirements_by_test.get(raw["testId"], set()))
        cases.append(case)

    if not canonical_links and run_block is None and not saw_verifies:
        return None
    summary = summarize_verification(canonical_links, cases, run_block)
    return {
        "schemaVersion": VERIFICATION_SCHEMA_VERSION,
        "status": status,
        "links": canonical_links,
        "cases": cases,
        "run": run_block,
        "summary": summary,
    }


def load_verification_run(path: Any) -> Dict[str, Any]:
    """Read a normalized ``verification-run/v1`` JSON object for CLI/ingestion.

    The returned dictionary is not yet normalized; pass it as
    ``build_model(..., verification_run=...)``.  Raises :class:`InputError`
    with an actionable message for missing, non-UTF-8, non-strict or
    non-object input.
    """
    target = Path(path)
    try:
        raw = target.read_bytes()
    except OSError as exc:
        raise InputError(
            f"cannot read verification run {target}: {exc.strerror or exc}"
        ) from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputError(f"verification run {target} is not valid UTF-8: {exc}") from exc
    try:
        data = strict_json_loads(text)
    except Exception as exc:
        raise InputError(f"verification run {target} is not valid strict JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise InputError(f"verification run {target} must contain a JSON object at the top level")
    return data


# ---------------------------------------------------------------------------
# Model verification
# ---------------------------------------------------------------------------


def _exact_keys(
    errors: List[str], where: str, obj: Mapping[str, Any], allowed: Sequence[str], required: Sequence[str]
) -> bool:
    ok = True
    missing = [key for key in required if key not in obj]
    if missing:
        errors.append(f"{where}: missing required key(s): {', '.join(missing)}")
        ok = False
    unknown = sorted(str(key) for key in obj if key not in allowed)
    if unknown:
        errors.append(f"{where}: unexpected key(s): {', '.join(unknown)}")
        ok = False
    return ok


def verify_verification(model: Mapping[str, Any], errors: List[str]) -> None:
    """Report structural and derived-summary problems of ``model.verification``.

    A model without a ``verification`` key is valid (old models unchanged).
    """
    if "verification" not in model:
        return
    block = model.get("verification")
    if not isinstance(block, dict):
        errors.append("verification: optional field must be an object when present")
        return
    if not _exact_keys(errors, "verification", block, ("schemaVersion", "status", "links", "cases", "run", "summary"), ("schemaVersion", "status", "links", "cases", "run", "summary")):
        # Still check schema/status when those keys exist.
        pass
    if block.get("schemaVersion") != VERIFICATION_SCHEMA_VERSION:
        errors.append(
            f"verification.schemaVersion: expected {VERIFICATION_SCHEMA_VERSION!r}, got {block.get('schemaVersion')!r}"
        )
    status = block.get("status")
    if status not in ("collected", "not-collected"):
        errors.append(
            f"verification.status: expected 'collected' or 'not-collected', got {status!r}"
        )

    # Declared requirement IDs / code files from the rest of the model.
    requirement_ids = set()
    raw_requirements = model.get("requirements")
    if isinstance(raw_requirements, list):
        for req in raw_requirements:
            if isinstance(req, dict) and isinstance(req.get("id"), str):
                requirement_ids.add(req["id"])
    declared_files = set()
    raw_sources = model.get("sources")
    if isinstance(raw_sources, dict) and isinstance(raw_sources.get("codeFiles"), list):
        for entry in raw_sources["codeFiles"]:
            if isinstance(entry, dict) and isinstance(entry.get("file"), str):
                declared_files.add(entry["file"])
    if isinstance(raw_sources, dict) and isinstance(raw_sources.get("verificationFiles"), list):
        for entry in raw_sources["verificationFiles"]:
            if isinstance(entry, dict) and isinstance(entry.get("file"), str):
                declared_files.add(entry["file"])

    # ------------------------------------------------------------------ links
    links_ok = True
    links: List[Dict[str, Any]] = []
    raw_links = block.get("links")
    seen_link_keys: set[Tuple[str, str]] = set()
    if not isinstance(raw_links, list):
        errors.append("verification.links: expected an array")
        links_ok = False
        raw_links = []
    elif len(raw_links) > MAX_LINKS:
        errors.append(f"verification.links: too many links ({len(raw_links)} > {MAX_LINKS})")
        links_ok = False
    for index, link in enumerate(raw_links):
        where = f"verification.links[{index}]"
        if not isinstance(link, dict):
            errors.append(f"{where}: expected an object")
            links_ok = False
            continue
        keys_ok = _exact_keys(errors, where, link, _LINK_KEYS, _LINK_KEYS)
        if not keys_ok:
            links_ok = False
            if any(key not in link for key in _LINK_KEYS):
                continue
        rid = link.get("requirementId")
        if not isinstance(rid, str) or not rid:
            errors.append(f"{where}.requirementId: expected a non-empty string")
            links_ok = False
        elif rid not in requirement_ids:
            errors.append(
                f"{where}.requirementId: {rid!r} is not declared by any requirement in this model"
            )
            links_ok = False
        file_value = link.get("file")
        if not _safe_relative(file_value):
            errors.append(f"{where}.file: expected a relative POSIX path")
            links_ok = False
        elif file_value not in declared_files:
            errors.append(
                f"{where}.file: {file_value!r} is not listed in sources.codeFiles or sources.verificationFiles"
            )
            links_ok = False
        for key in ("symbol", "signature"):
            value = link.get(key)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"{where}.{key}: expected a non-empty string")
                links_ok = False
        test_id = link.get("testId")
        if not isinstance(test_id, str) or not test_id.strip():
            errors.append(f"{where}.testId: expected a non-empty string")
            links_ok = False
        elif len(test_id) > MAX_TEST_ID_CHARS:
            errors.append(
                f"{where}.testId: exceeds maximum length {MAX_TEST_ID_CHARS} characters"
            )
            links_ok = False
        if link.get("tag") != "@verifies":
            errors.append(f"{where}.tag: expected '@verifies', got {link.get('tag')!r}")
            links_ok = False
        lines_ok = True
        for key in ("anchorLine", "tagLine"):
            value = link.get(key)
            if not _is_int(value) or value < 1:
                errors.append(f"{where}.{key}: expected a positive 1-based integer line number")
                lines_ok = False
                links_ok = False
        if isinstance(rid, str) and isinstance(test_id, str) and test_id:
            pair = (rid, test_id)
            if pair in seen_link_keys:
                errors.append(
                    f"{where}: duplicate verification link for requirement {rid!r} and testId {test_id!r}"
                )
                links_ok = False
            seen_link_keys.add(pair)
        if keys_ok and lines_ok and isinstance(rid, str) and isinstance(test_id, str):
            links.append(link)

    # ------------------------------------------------------------------ cases
    cases_ok = True
    cases: List[Dict[str, Any]] = []
    raw_cases = block.get("cases")
    seen_test_ids: set[str] = set()
    if not isinstance(raw_cases, list):
        errors.append("verification.cases: expected an array")
        cases_ok = False
        raw_cases = []
    elif len(raw_cases) > MAX_CASES:
        errors.append(f"verification.cases: too many cases ({len(raw_cases)} > {MAX_CASES})")
        cases_ok = False
    for index, case in enumerate(raw_cases):
        where = f"verification.cases[{index}]"
        if not isinstance(case, dict):
            errors.append(f"{where}: expected an object")
            cases_ok = False
            continue
        keys_ok = _exact_keys(errors, where, case, _CASE_KEYS, _CASE_KEYS)
        if not keys_ok:
            cases_ok = False
            if any(key not in case for key in _CASE_KEYS):
                continue
        test_id = case.get("testId")
        if not isinstance(test_id, str) or not test_id.strip():
            errors.append(f"{where}.testId: expected a non-empty string")
            cases_ok = False
        else:
            if len(test_id) > MAX_TEST_ID_CHARS:
                errors.append(
                    f"{where}.testId: exceeds maximum length {MAX_TEST_ID_CHARS} characters"
                )
                cases_ok = False
            if test_id in seen_test_ids:
                errors.append(f"{where}.testId: duplicate testId {test_id!r}")
                cases_ok = False
            seen_test_ids.add(test_id)
        for key in ("suite", "classname", "name"):
            value = case.get(key)
            if not isinstance(value, str):
                errors.append(f"{where}.{key}: expected a string")
                cases_ok = False
            elif len(value) > MAX_CASE_FIELD_CHARS:
                errors.append(
                    f"{where}.{key}: exceeds maximum length {MAX_CASE_FIELD_CHARS} characters"
                )
                cases_ok = False
            elif key == "name" and not value:
                errors.append(f"{where}.name: expected a non-empty string")
                cases_ok = False
        if case.get("status") not in CASE_STATUSES:
            errors.append(
                f"{where}.status: expected one of {list(CASE_STATUSES)}, got {case.get('status')!r}"
            )
            cases_ok = False
        duration = case.get("durationSeconds")
        if duration is not None and (not _is_number(duration) or float(duration) < 0):
            errors.append(
                f"{where}.durationSeconds: expected null or a finite non-negative number"
            )
            cases_ok = False
        message = case.get("message")
        if not isinstance(message, str):
            errors.append(f"{where}.message: expected a string")
            cases_ok = False
        elif len(message) > MAX_MESSAGE_CHARS:
            errors.append(
                f"{where}.message: exceeds maximum length {MAX_MESSAGE_CHARS} characters"
            )
            cases_ok = False
        req_ids = case.get("requirementIds")
        if not isinstance(req_ids, list) or not all(isinstance(item, str) for item in req_ids):
            errors.append(f"{where}.requirementIds: expected an array of requirement IDs")
            cases_ok = False
        else:
            if len(set(req_ids)) != len(req_ids):
                errors.append(f"{where}.requirementIds: duplicate requirement ID")
                cases_ok = False
            if req_ids != sorted(req_ids):
                errors.append(f"{where}.requirementIds: expected sorted unique requirement IDs")
                cases_ok = False
        if keys_ok and isinstance(test_id, str) and isinstance(case.get("status"), str):
            cases.append(case)

    if status == "not-collected" and isinstance(raw_cases, list) and raw_cases:
        errors.append(
            "verification.cases: must be empty when verification.status is 'not-collected'"
        )
        cases_ok = False

    if links_ok and cases_ok:
        expected_by_test: Dict[str, List[str]] = {}
        for link in links:
            expected_by_test.setdefault(link["testId"], []).append(link["requirementId"])
        for index, case in enumerate(cases):
            expected_ids = sorted(set(expected_by_test.get(case["testId"], [])))
            if case.get("requirementIds") != expected_ids:
                errors.append(
                    f"verification.cases[{index}].requirementIds: stored {case.get('requirementIds')!r}, "
                    f"derived from verification.links {expected_ids!r}"
                )
                cases_ok = False
        if cases_ok:
            # Re-read requirementIds from cases (they now equal the derivation).
            pass

    # ------------------------------------------------------------------ run
    run_ok = True
    run = block.get("run")
    run_valid_object = False
    if status == "not-collected":
        if run is not None:
            errors.append("verification.run: must be null when verification.status is 'not-collected'")
            run_ok = False
    elif status == "collected":
        if not isinstance(run, dict):
            errors.append("verification.run: expected an object when verification.status is 'collected'")
            run_ok = False
        else:
            run_valid_object = True
    if run is not None and not run_valid_object and isinstance(run, dict):
        # status was invalid (neither collected nor not-collected); still shape-check.
        run_valid_object = True
        run_ok = False
    if isinstance(run, dict):
        where = "verification.run"
        if not _exact_keys(
            errors,
            where,
            run,
            _RUN_KEYS,
            tuple(key for key in _RUN_REQUIRED if key != "schemaVersion") + ("schemaVersion",),
        ):
            run_ok = False
        if run.get("schemaVersion") != RUN_SCHEMA_VERSION:
            errors.append(
                f"{where}.schemaVersion: expected {RUN_SCHEMA_VERSION!r}, got {run.get('schemaVersion')!r}"
            )
            run_ok = False
        for key in ("reportSha256", "metadataSha256"):
            value = run.get(key)
            if not isinstance(value, str) or not _HEX64.match(value):
                errors.append(f"{where}.{key}: expected 64 lower-case hex characters")
                run_ok = False
        if "junitSha256" in run:
            value = run.get("junitSha256")
            if not isinstance(value, str) or not _HEX64.match(value):
                errors.append(f"{where}.junitSha256: expected 64 lower-case hex characters")
                run_ok = False
        source_digest = run.get("sourceDigest")
        if not isinstance(source_digest, str) or not _SOURCE_DIGEST.match(source_digest):
            errors.append(
                f"{where}.sourceDigest: expected 'sha256:' followed by 64 lower-case hex characters"
            )
            run_ok = False
        for key in ("commit", "producer", "workflow", "runId", "runAttempt", "job", "runnerOs", "pythonVersion"):
            value = run.get(key)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"{where}.{key}: expected a non-empty string")
                run_ok = False
            elif len(value) > MAX_RUN_FIELD_CHARS:
                errors.append(f"{where}.{key}: exceeds maximum length {MAX_RUN_FIELD_CHARS} characters")
                run_ok = False
        for key in ("repository", "ref"):
            if key in run:
                value = run.get(key)
                if not isinstance(value, str) or not value.strip():
                    errors.append(f"{where}.{key}: expected a non-empty string")
                    run_ok = False
                elif len(value) > MAX_CASE_FIELD_CHARS:
                    errors.append(
                        f"{where}.{key}: exceeds maximum length {MAX_CASE_FIELD_CHARS} characters"
                    )
                    run_ok = False
        if not _valid_iso_utc(run.get("generatedAt")):
            errors.append(f"{where}.generatedAt: expected an ISO-8601 UTC timestamp ending in 'Z'")
            run_ok = False

    # ------------------------------------------------------------------ summary
    summary = block.get("summary")
    summary_ok = True
    if not isinstance(summary, dict):
        errors.append("verification.summary: expected an object")
        summary_ok = False
        summary = {}
    else:
        if not _exact_keys(errors, "verification.summary", summary, _SUMMARY_KEYS, _SUMMARY_KEYS):
            summary_ok = False
    if summary_ok:
        if summary.get("status") not in SUMMARY_STATUSES:
            errors.append(
                f"verification.summary.status: expected one of {list(SUMMARY_STATUSES)}, got {summary.get('status')!r}"
            )
            summary_ok = False
        for key in ("mappedRequirements", "passedRequirements", "failedRequirements", "pendingRequirements"):
            value = summary.get(key)
            if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                errors.append(f"verification.summary.{key}: expected an array of requirement IDs")
                summary_ok = False
        for key in ("testCasesTotal", "passed", "failed", "error", "skipped", "mappedCases", "unmappedCases"):
            value = summary.get(key)
            if not _is_int(value) or value < 0:
                errors.append(f"verification.summary.{key}: expected a non-negative integer")
                summary_ok = False

    # Derived comparison only when all three primary structures are usable.
    if links_ok and cases_ok and run_ok and summary_ok and status in ("collected", "not-collected"):
        expected_summary = summarize_verification(links, cases, run if isinstance(run, dict) else None)
        for key in _SUMMARY_KEYS:
            stored = summary.get(key)
            expected = expected_summary[key]
            if stored != expected:
                errors.append(
                    f"verification.summary.{key}: stored {stored!r}, recomputed {expected!r}"
                )
        # The summary status enum's independent recomputation is above.


__all__ = [
    "CASE_STATUSES",
    "MAX_CASES",
    "MAX_CASE_FIELD_CHARS",
    "MAX_LINKS",
    "MAX_MESSAGE_CHARS",
    "MAX_RUN_FIELD_CHARS",
    "MAX_TEST_ID_CHARS",
    "RUN_SCHEMA_VERSION",
    "SUMMARY_STATUSES",
    "VERIFICATION_SCHEMA_VERSION",
    "build_verification",
    "load_verification_run",
    "summarize_verification",
    "verify_verification",
]
