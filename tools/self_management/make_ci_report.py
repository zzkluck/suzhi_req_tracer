#!/usr/bin/env python3
"""Merge raw unittest JUnit reports and emit CI provenance metadata.

The Python test steps write one JUnit XML file per suite to
``<workflow-dir>/raw/<label>.xml``.  This script combines whichever raw
reports exist into one ``<testsuites name="traceweave-ci-python">`` document
and writes ``verification-metadata.json`` next to it.

Metadata is bound to the exact bytes of the merged JUnit file (SHA-256) and to
the repository's self-management inputs (``sourceDigest`` computed by
``traceweave_engine.self_digest.source_digest(repo_root)``).  It is
self-reported provenance from the CI run, not a signature or attestation.

Usage (CI and local):

    python3 tools/self_management/make_ci_report.py \
        --repo-root . --workflow-dir artifacts/ci --output artifacts/ci

The script is meant to run with ``if: always()`` after the test steps: when an
early suite fails, the remaining raw files may be absent and the merged report
contains only the suites that actually completed (``suites`` lists them).
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import sys
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Sequence
from xml.etree import ElementTree as ET

try:  # imported as tools.self_management.make_ci_report
    from .common import (
        RepoRootError,
        atomic_write_bytes,
        resolve_repo_root,
        sha256_bytes,
        utc_now_iso,
        xml_safe,
    )
except ImportError:  # executed directly as tools/self_management/make_ci_report.py
    from common import (  # type: ignore[no-redef]
        RepoRootError,
        atomic_write_bytes,
        resolve_repo_root,
        sha256_bytes,
        utc_now_iso,
        xml_safe,
    )


SCHEMA_VERSION = "traceweave.ci-verification-metadata/v1"
MERGED_ROOT_NAME = "traceweave-ci-python"
XML_DECLARATION = '<?xml version="1.0" encoding="utf-8"?>\n'

REPOSITORY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
COMMIT_RE = re.compile(r"^[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?$")
REF_RE = re.compile(r"^refs/[A-Za-z0-9._/-]{1,250}$")
WORKFLOW_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
PRODUCER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
RUNNER_OS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._()/-]{0,63}$")
PYTHON_VERSION_RE = re.compile(r"^[0-9][0-9A-Za-z._+-]{0,31}$")
JOB_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._:/()\[\],+-]{0,159}$")
RUN_NUMBER_RE = re.compile(r"^[0-9]{1,32}$")
GENERATED_AT_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})$"
)
SOURCE_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

MAX_NAME_LEN = 512
MAX_CLASSNAME_LEN = 768
MAX_METADATA_BYTES = 256 * 1024
MAX_JUNIT_BYTES = 8 * 1024 * 1024
MAX_CASES = 20000
_FORBIDDEN_MARKUP_RE = re.compile(
    r"<!\s*(?:DOCTYPE|ENTITY|ELEMENT|ATTLIST|NOTATION)\b", re.IGNORECASE
)
_FORBIDDEN_TESTCASE_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


class ReportError(RuntimeError):
    """A report could not be produced or failed self-validation."""


# ---------------------------------------------------------------------------
# Source digest (single source of truth: the engine)
# ---------------------------------------------------------------------------


def compute_source_digest(repo_root: str | os.PathLike[str]) -> str:
    """Return ``traceweave_engine.self_digest.source_digest(repo_root)``.

    The engine implementation is the only authority for this value.  If it is
    unavailable or returns an unexpected shape, fail loudly instead of
    inventing a different digest algorithm.
    """

    root = Path(repo_root).resolve()
    engine_dir = root / "engine"
    module_path = engine_dir / "traceweave_engine" / "self_digest.py"
    if not module_path.is_file():
        raise ReportError(
            "cannot compute sourceDigest: engine/traceweave_engine/self_digest.py "
            f"was not found under {root}; refusing to invent a digest"
        )
    engine_text = str(engine_dir)
    inserted = False
    if engine_text not in sys.path:
        sys.path.insert(0, engine_text)
        inserted = True
    try:
        from traceweave_engine.self_digest import source_digest as _engine_source_digest
    except Exception as exc:
        raise ReportError(
            "cannot import traceweave_engine.self_digest from "
            f"{module_path}: {type(exc).__name__}: {exc}"
        ) from exc
    try:
        digest = _engine_source_digest(root)
    except Exception as exc:
        raise ReportError(
            f"traceweave_engine.self_digest.source_digest failed: "
            f"{type(exc).__name__}: {exc}"
        ) from exc
    finally:
        if inserted:
            try:
                sys.path.remove(engine_text)
            except ValueError:
                pass
    if not isinstance(digest, str) or SOURCE_DIGEST_RE.fullmatch(digest) is None:
        raise ReportError(
            "traceweave_engine.self_digest.source_digest returned an invalid "
            f"digest (expected 'sha256:<64 lower-case hex>'): {digest!r}"
        )
    return digest


# ---------------------------------------------------------------------------
# Raw suite parsing and validation
# ---------------------------------------------------------------------------


def _local_tag(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _parse_decimal(value: Any) -> Decimal | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > 32:
        return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    if not number.is_finite() or number < 0:
        return None
    return number


def _testcase_status(testcase: ET.Element) -> str:
    """Resolve a testcase's status the same way the platform importer does."""

    status = "passed"
    has_outcome = False
    for child in list(testcase):
        tag = _local_tag(child.tag)
        if tag == "error":
            return "error"
        if tag == "failure":
            status = "failure"
            has_outcome = True
        elif tag == "skipped" and not has_outcome:
            status = "skipped"
    return status


def _validate_testcase_shape(testcase: ET.Element, source: str) -> tuple[str, str]:
    name = testcase.attrib.get("name")
    classname = testcase.attrib.get("classname")
    if not isinstance(name, str) or not name.strip():
        raise ReportError(f"{source}: testcase is missing a non-empty name attribute")
    if not isinstance(classname, str) or not classname.strip():
        raise ReportError(f"{source}: testcase is missing a non-empty classname attribute")
    if len(name) > MAX_NAME_LEN:
        raise ReportError(f"{source}: testcase name exceeds {MAX_NAME_LEN} characters")
    if len(classname) > MAX_CLASSNAME_LEN:
        raise ReportError(
            f"{source}: testcase classname exceeds {MAX_CLASSNAME_LEN} characters"
        )
    if _FORBIDDEN_TESTCASE_CHARS_RE.search(name) or _FORBIDDEN_TESTCASE_CHARS_RE.search(
        classname
    ):
        raise ReportError(f"{source}: testcase name/classname contains control characters")
    if (
        classname.startswith(("/", "\\", "~"))
        or "\\" in classname
        or re.match(r"^[A-Za-z]:", classname) is not None
        or ".." in classname.split("/")
    ):
        raise ReportError(
            f"{source}: testcase classname is not repository-relative: {classname!r}"
        )
    return classname, name


def _load_raw_suite(path: Path, output_dir: Path) -> dict[str, Any]:
    """Read, validate and summarize one raw ``<testsuite>`` XML file."""

    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ReportError(f"cannot read raw JUnit report {path}: {exc}") from exc
    if len(data) > MAX_JUNIT_BYTES:
        raise ReportError(
            f"raw JUnit report {path.name} exceeds {MAX_JUNIT_BYTES} bytes"
        )
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ReportError(f"raw JUnit report {path.name} is not valid UTF-8") from exc
    if _FORBIDDEN_MARKUP_RE.search(text):
        raise ReportError(
            f"raw JUnit report {path.name} contains forbidden DTD/entity markup"
        )
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ReportError(f"raw JUnit report {path.name} is not well-formed XML: {exc}") from exc
    root_tag = _local_tag(root.tag)
    if root_tag == "testsuite":
        suites = [root]
    elif root_tag == "testsuites":
        suites = [child for child in list(root) if _local_tag(child.tag) == "testsuite"]
        if len(suites) != 1:
            raise ReportError(
                f"raw JUnit report {path.name} must contain exactly one testsuite "
                f"(found {len(suites)})"
            )
    else:
        raise ReportError(
            f"raw JUnit report {path.name} has unexpected root element <{root_tag}>"
        )
    suite = suites[0]
    raw_name = suite.attrib.get("name")
    suite_name = (raw_name or path.stem).strip() or path.stem
    cases = [child for child in list(suite) if _local_tag(child.tag) == "testcase"]
    if len(cases) > MAX_CASES:
        raise ReportError(
            f"raw JUnit report {path.name} contains more than {MAX_CASES} testcases"
        )
    failures = errors = skipped = passed = 0
    case_ids: list[str] = []
    seen_local: set[str] = set()
    for case in cases:
        classname, name = _validate_testcase_shape(case, path.name)
        case_id = f"{classname}::{name}"
        if case_id in seen_local:
            raise ReportError(
                f"raw JUnit report {path.name} contains duplicate testId {case_id!r}"
            )
        seen_local.add(case_id)
        case_ids.append(case_id)
        status = _testcase_status(case)
        if status == "error":
            errors += 1
        elif status == "failure":
            failures += 1
        elif status == "skipped":
            skipped += 1
        else:
            passed += 1

    def declared_int(attribute: str, actual: int) -> int:
        raw_value = suite.attrib.get(attribute)
        if raw_value is None:
            return actual
        try:
            value = int(raw_value)
        except (TypeError, ValueError):
            raise ReportError(
                f"raw JUnit report {path.name}: testsuite {attribute}={raw_value!r} is not an integer"
            ) from exc
        if value < 0:
            raise ReportError(
                f"raw JUnit report {path.name}: testsuite {attribute} is negative"
            )
        if value != actual:
            raise ReportError(
                f"raw JUnit report {path.name}: testsuite {attribute}={value} does not "
                f"match its {actual} testcase(s)"
            )
        return value

    declared_int("tests", len(cases))
    declared_int("failures", failures)
    declared_int("errors", errors)
    declared_int("skipped", skipped)
    suite_time = _parse_decimal(suite.attrib.get("time"))
    if suite_time is None:
        suite_time = sum(
            (_parse_decimal(case.attrib.get("time")) or Decimal("0") for case in cases),
            Decimal("0"),
        )
    try:
        suite_file = path.relative_to(output_dir).as_posix()
    except ValueError:
        try:
            suite_file = Path(os.path.relpath(path, output_dir)).as_posix()
        except ValueError:
            suite_file = path.name
    return {
        "path": path,
        "name": suite_name,
        "file": suite_file,
        "sha256": sha256_bytes(data),
        "suite": suite,
        "bytes": len(data),
        "tests": len(cases),
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "passed": passed,
        "time": suite_time,
        "case_ids": case_ids,
    }


# ---------------------------------------------------------------------------
# Metadata field validation
# ---------------------------------------------------------------------------


def _require_text(
    value: Any,
    label: str,
    *,
    pattern: re.Pattern[str] | None = None,
    max_len: int = 200,
) -> str:
    if not isinstance(value, str) or not value:
        raise ReportError(f"metadata.{label} is required (pass the CLI flag or set CI env)")
    if value != value.strip():
        raise ReportError(f"metadata.{label} must not have leading/trailing whitespace")
    if len(value) > max_len:
        raise ReportError(f"metadata.{label} exceeds {max_len} characters")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ReportError(f"metadata.{label} contains control characters")
    if pattern is not None and pattern.fullmatch(value) is None:
        raise ReportError(f"metadata.{label} has an invalid value: {value!r}")
    return value


def _positive_run_number(value: Any, label: str) -> str:
    text = str(value) if value is not None else ""
    if RUN_NUMBER_RE.fullmatch(text) is None or int(text) <= 0:
        raise ReportError(
            f"metadata.{label} is required and must be a positive integer "
            f"(1-32 digits); got {value!r}"
        )
    return text


def _validate_generated_at(value: str) -> str:
    if len(value) > 40 or GENERATED_AT_RE.fullmatch(value) is None:
        raise ReportError(
            f"metadata.generatedAt must be ISO-8601 UTC (e.g. 2026-01-01T00:00:00Z); got {value!r}"
        )
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ReportError(f"metadata.generatedAt is not a valid date-time: {value!r}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ReportError(f"metadata.generatedAt must be UTC (Z or +00:00): {value!r}")
    return value


def _pick(cli_value: Any, env_name: str) -> Any:
    if cli_value is not None:
        return cli_value
    return os.environ.get(env_name)


# ---------------------------------------------------------------------------
# Report generation
# ---------------------------------------------------------------------------


def build_report(
    *,
    repo_root: Path,
    workflow_dir: Path,
    output_dir: Path,
    metadata_filename: str = "verification-metadata.json",
    junit_filename: str = "junit-python.xml",
    metadata_fields: dict[str, Any],
) -> dict[str, Any]:
    """Merge raw suites and write the JUnit + metadata files.

    Returns a summary dictionary (also suitable for tests/logging).
    """

    raw_dir = workflow_dir / "raw"
    raw_paths: list[Path] = []
    if raw_dir.is_dir():
        raw_paths = sorted(
            (path for path in raw_dir.glob("*.xml") if path.is_file()),
            key=lambda path: path.name,
        )
    output_dir.mkdir(parents=True, exist_ok=True)

    raw_summaries: list[dict[str, Any]] = []
    seen_ids: dict[str, str] = {}
    for raw_path in raw_paths:
        summary = _load_raw_suite(raw_path, output_dir)
        duplicates: list[str] = []
        for case_id in summary["case_ids"]:
            if case_id in seen_ids:
                duplicates.append(case_id)
            else:
                seen_ids[case_id] = summary["path"].name
        if duplicates:
            raise ReportError(
                "duplicate testId across raw suites (the platform rejects the whole "
                "report rather than silently merging duplicates): "
                + ", ".join(
                    f"{case_id!r} in {summary['path'].name} and {seen_ids[case_id]}"
                    for case_id in duplicates[:5]
                )
                + (" ..." if len(duplicates) > 5 else "")
            )
        raw_summaries.append(summary)

    total_tests = sum(item["tests"] for item in raw_summaries)
    total_failures = sum(item["failures"] for item in raw_summaries)
    total_errors = sum(item["errors"] for item in raw_summaries)
    total_skipped = sum(item["skipped"] for item in raw_summaries)
    if total_tests > MAX_CASES:
        raise ReportError(
            f"merged report would contain {total_tests} testcases (limit {MAX_CASES})"
        )
    total_time = sum((item["time"] for item in raw_summaries), Decimal("0"))
    if not total_time.is_finite() or total_time < 0:
        total_time = Decimal("0")

    timestamp = metadata_fields["generatedAt"]
    merged = ET.Element(
        "testsuites",
        {
            "name": MERGED_ROOT_NAME,
            "tests": str(total_tests),
            "failures": str(total_failures),
            "errors": str(total_errors),
            "skipped": str(total_skipped),
            "time": f"{total_time:.6f}",
            "timestamp": xml_safe(timestamp),
        },
    )
    for item in raw_summaries:
        merged.append(item["suite"])
    ET.indent(merged, space="  ", level=0)
    xml_text = XML_DECLARATION + ET.tostring(merged, encoding="unicode") + "\n"
    junit_bytes = xml_text.encode("utf-8")
    if len(junit_bytes) > MAX_JUNIT_BYTES:
        raise ReportError(
            f"merged JUnit XML would be {len(junit_bytes)} bytes (limit {MAX_JUNIT_BYTES})"
        )
    if _FORBIDDEN_MARKUP_RE.search(xml_text):
        raise ReportError("merged JUnit XML unexpectedly contains DTD/entity markup")

    junit_path = output_dir / junit_filename
    metadata_path = output_dir / metadata_filename
    atomic_write_bytes(junit_path, junit_bytes)
    junit_sha = sha256_bytes(junit_bytes)

    metadata = {
        "schemaVersion": SCHEMA_VERSION,
        "repository": metadata_fields["repository"],
        "commit": metadata_fields["commit"],
        "ref": metadata_fields["ref"],
        "workflow": metadata_fields["workflow"],
        "runId": metadata_fields["runId"],
        "runAttempt": metadata_fields["runAttempt"],
        "job": metadata_fields["job"],
        "producer": metadata_fields["producer"],
        "generatedAt": timestamp,
        "runnerOs": metadata_fields["runnerOs"],
        "pythonVersion": metadata_fields["pythonVersion"],
        "workflowFile": metadata_fields["workflowFile"],
        "sourceDigest": metadata_fields["sourceDigest"],
        "junit": {"filename": junit_filename, "sha256": junit_sha},
        "suites": [
            {"name": item["name"], "file": item["file"], "sha256": item["sha256"]}
            for item in raw_summaries
        ],
    }
    metadata_text = json.dumps(metadata, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    metadata_bytes = metadata_text.encode("utf-8")
    if len(metadata_bytes) > MAX_METADATA_BYTES:
        raise ReportError(
            f"metadata would be {len(metadata_bytes)} bytes (limit {MAX_METADATA_BYTES})"
        )
    # Verify the metadata hashes match the bytes actually on disk before
    # publishing it; a partial/stale write must never leave matching metadata.
    written_junit = junit_path.read_bytes()
    if sha256_bytes(written_junit) != junit_sha or written_junit != junit_bytes:
        raise ReportError(f"JUnit file {junit_path} changed while the report was being written")
    atomic_write_bytes(metadata_path, metadata_bytes)
    return {
        "junitPath": junit_path,
        "metadataPath": metadata_path,
        "junitSha256": junit_sha,
        "metadataSha256": sha256_bytes(metadata_bytes),
        "junitBytes": len(junit_bytes),
        "metadataBytes": len(metadata_bytes),
        "tests": total_tests,
        "failures": total_failures,
        "errors": total_errors,
        "skipped": total_skipped,
        "passed": sum(item["passed"] for item in raw_summaries),
        "suites": raw_summaries,
        "metadata": metadata,
    }
def _validate_output_filename(value: str, label: str) -> str:
    if (
        not value
        or value != value.strip()
        or "/" in value
        or "\\" in value
        or value in (".", "..")
        or any(ord(ch) < 32 for ch in value)
    ):
        raise ReportError(f"{label} must be a plain file name without path separators")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="make_ci_report.py",
        description=(
            "Merge raw unittest JUnit reports into one testsuites document and "
            "write hash-bound CI verification metadata."
        ),
    )
    parser.add_argument(
        "--repo-root",
        default=None,
        help="Repository root (default: TW_CI_REPO_ROOT or upward .git/pyproject.toml search).",
    )
    parser.add_argument(
        "--workflow-dir",
        default="artifacts/ci",
        help="Directory containing raw/<suite>.xml (default: artifacts/ci, relative to invocation cwd).",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Directory for junit-python.xml and verification-metadata.json (default: --workflow-dir).",
    )
    parser.add_argument("--junit-name", default="junit-python.xml", help="Merged JUnit file name.")
    parser.add_argument(
        "--metadata-name",
        default="verification-metadata.json",
        help="Metadata file name written next to the merged JUnit file.",
    )
    parser.add_argument("--repository", default=None, help="owner/name (default: GITHUB_REPOSITORY).")
    parser.add_argument("--commit", default=None, help="40/64-hex commit SHA (default: GITHUB_SHA).")
    parser.add_argument("--ref", default=None, help="Full refs/... ref (default: GITHUB_REF).")
    parser.add_argument("--workflow", default=None, help="Workflow name (default: GITHUB_WORKFLOW).")
    parser.add_argument("--run-id", default=None, help="Positive CI run id (default: GITHUB_RUN_ID).")
    parser.add_argument(
        "--run-attempt", default=None, help="Positive CI run attempt (default: GITHUB_RUN_ATTEMPT)."
    )
    parser.add_argument("--job", default=None, help="CI job name/id (default: GITHUB_JOB).")
    parser.add_argument(
        "--producer",
        default=None,
        help="Producer identifier (default: github-actions when GITHUB_ACTIONS=true, else local).",
    )
    parser.add_argument("--runner-os", default=None, help="Runner OS (default: RUNNER_OS or platform.system()).")
    parser.add_argument(
        "--python-version", default=None, help="Python version (default: current interpreter version)."
    )
    parser.add_argument("--workflow-file", default="ci.yml", help="Workflow definition file name.")
    parser.add_argument(
        "--timestamp",
        default=None,
        help=(
            "Override generatedAt/testsuites timestamp (ISO-8601 UTC) for reproducible "
            "reports; CI uses the real generation time."
        ),
    )
    return parser


def _run(args: argparse.Namespace) -> int:
    invocation_cwd = Path.cwd()
    try:
        repo_root = resolve_repo_root(args.repo_root, cwd=invocation_cwd)
    except RepoRootError as exc:
        print(f"make_ci_report: error: {exc}", file=sys.stderr)
        return 2

    workflow_dir = Path(args.workflow_dir)
    if not workflow_dir.is_absolute():
        workflow_dir = invocation_cwd / workflow_dir
    workflow_dir = workflow_dir.resolve()
    if args.output is None:
        output_dir = workflow_dir
    else:
        output_dir = Path(args.output)
        if not output_dir.is_absolute():
            output_dir = invocation_cwd / output_dir
        output_dir = output_dir.resolve()

    try:
        junit_filename = _validate_output_filename(args.junit_name, "--junit-name")
        if not junit_filename.lower().endswith(".xml"):
            raise ReportError("--junit-name must end with .xml")
        metadata_filename = _validate_output_filename(args.metadata_name, "--metadata-name")
        metadata_filename = _require_text(
            metadata_filename, "metadata filename", max_len=255
        )

        generated_at = args.timestamp if args.timestamp is not None else utc_now_iso()
        generated_at = _validate_generated_at(generated_at)
        repository = _require_text(
            _pick(args.repository, "GITHUB_REPOSITORY"), "repository", pattern=REPOSITORY_RE
        )
        commit = _require_text(_pick(args.commit, "GITHUB_SHA"), "commit", pattern=COMMIT_RE)
        ref = _require_text(_pick(args.ref, "GITHUB_REF"), "ref", pattern=REF_RE, max_len=256)
        if ".." in ref.split("/"):
            raise ReportError(f"metadata.ref must not contain '..' segments: {ref!r}")
        workflow = _require_text(
            _pick(args.workflow, "GITHUB_WORKFLOW"), "workflow", pattern=WORKFLOW_RE, max_len=128
        )
        run_id = _positive_run_number(_pick(args.run_id, "GITHUB_RUN_ID"), "runId")
        run_attempt = _positive_run_number(
            _pick(args.run_attempt, "GITHUB_RUN_ATTEMPT"), "runAttempt"
        )
        job = _require_text(_pick(args.job, "GITHUB_JOB"), "job", pattern=JOB_RE, max_len=160)
        producer_default = "github-actions" if os.environ.get("GITHUB_ACTIONS") == "true" else "local"
        producer = _require_text(
            args.producer if args.producer is not None else producer_default,
            "producer",
            pattern=PRODUCER_RE,
            max_len=64,
        )
        runner_os = _require_text(
            _pick(args.runner_os, "RUNNER_OS") or platform.system(),
            "runnerOs",
            pattern=RUNNER_OS_RE,
            max_len=64,
        )
        python_version = _require_text(
            args.python_version if args.python_version is not None else platform.python_version(),
            "pythonVersion",
            pattern=PYTHON_VERSION_RE,
            max_len=32,
        )
        workflow_file = _require_text(args.workflow_file, "workflowFile", max_len=200)
        source_digest = compute_source_digest(repo_root)
        metadata_fields = {
            "repository": repository,
            "commit": commit,
            "ref": ref,
            "workflow": workflow,
            "runId": run_id,
            "runAttempt": run_attempt,
            "job": job,
            "producer": producer,
            "generatedAt": generated_at,
            "runnerOs": runner_os,
            "pythonVersion": python_version,
            "workflowFile": workflow_file,
            "sourceDigest": source_digest,
        }
        summary = build_report(
            repo_root=repo_root,
            workflow_dir=workflow_dir,
            output_dir=output_dir,
            metadata_filename=metadata_filename,
            junit_filename=junit_filename,
            metadata_fields=metadata_fields,
        )
    except ReportError as exc:
        print(f"make_ci_report: error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"make_ci_report: error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    try:
        junit_display = summary["junitPath"].relative_to(invocation_cwd).as_posix()
    except ValueError:
        junit_display = summary["junitPath"].as_posix()
    try:
        metadata_display = summary["metadataPath"].relative_to(invocation_cwd).as_posix()
    except ValueError:
        metadata_display = summary["metadataPath"].as_posix()
    print(
        f"make_ci_report: merged {len(summary['suites'])} raw suite(s): "
        f"tests={summary['tests']} failures={summary['failures']} "
        f"errors={summary['errors']} skipped={summary['skipped']} -> {junit_display}"
    )
    print(
        f"make_ci_report: wrote {metadata_display} "
        f"(sourceDigest={summary['metadata']['sourceDigest']})"
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return _run(args)


if __name__ == "__main__":
    raise SystemExit(main())
