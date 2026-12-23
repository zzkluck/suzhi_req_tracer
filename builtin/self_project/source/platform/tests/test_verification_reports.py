"""Tests for self-reported CI verification artifacts and the single verification model.

Covers the pure parser/validator (``traceweave_platform.verification``), the
coverage/review-package projections and the service/HTTP flow:
import -> immutable storage -> evidence build passthrough -> model -> workbench.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from typing import Any, Mapping, Optional

try:  # `-t platform` discovery
    from .fakes import CMAKE_SOURCE, FakePipeline, make_zip, requirement_contents
    from .test_platform import PlatformCase
except ImportError:  # `-s platform/tests` discovery
    from fakes import CMAKE_SOURCE, FakePipeline, make_zip, requirement_contents  # type: ignore[no-redef]
    from test_platform import PlatformCase  # type: ignore[no-redef]

from traceweave_platform import verification as V
from traceweave_platform.coverage import derive_coverage_workbench
from traceweave_platform.errors import ValidationError
from traceweave_platform.review_package import verify_review_package
from traceweave_platform.verification import (
    MAX_CASES,
    MAX_JUNIT_BYTES,
    MAX_METADATA_BYTES,
    TRUST,
    TRUST_STATEMENT,
    VerificationError,
    build_verification_run,
    parse_junit_xml,
    sanitize_message,
    snapshot_source_digest,
    summarize_model_verification,
)

COMMIT = "a" * 40
SOURCE_DIGEST = "sha256:" + "b" * 64


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

DEFAULT_CLASSNAME = "platform/tests/test_sample.py::TestCase"


def make_junit(cases: list[tuple[str, str, dict[str, Any]]], *, root: str = "testsuites") -> str:
    """Build JUnit XML text from ``(name, inner_xml, attrs)`` triples."""

    body: list[str] = []
    for name, inner, attrs in cases:
        parts = [f'name="{name}"']
        if "classname" not in attrs:
            attrs = {**attrs, "classname": DEFAULT_CLASSNAME}
        for key, value in attrs.items():
            parts.append(f'{key}="{value}"')
        if inner:
            body.append(f"<testcase {' '.join(parts)}>{inner}</testcase>")
        else:
            body.append(f"<testcase {' '.join(parts)}/>")
    suites = "".join(f'<testsuite name="suite-{index}">{"".join(body[index:index + 1])}</testsuite>' for index in range(len(body)))
    if root == "testsuites":
        return f'<?xml version="1.0" encoding="utf-8"?><testsuites name="traceweave-ci-python">{suites}</testsuites>'
    return f'<?xml version="1.0" encoding="utf-8"?><testsuite name="pytest">{ "".join(body) }</testsuite>'


def make_metadata(junit_bytes: bytes, source_digest: str = SOURCE_DIGEST, **overrides: Any) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "schemaVersion": V.VERIFICATION_METADATA_SCHEMA,
        "repository": "zzkluck/suzhi_req_tracer",
        "commit": COMMIT,
        "ref": "refs/heads/main",
        "workflow": "ci.yml",
        "runId": "12345678901",
        "runAttempt": "1",
        "job": "python-core (3.12)",
        "producer": "github-actions",
        "generatedAt": "2026-12-22T12:00:00Z",
        "runnerOs": "Linux",
        "pythonVersion": "3.12.7",
        "sourceDigest": source_digest,
        "junit": {"filename": "junit-python.xml", "sha256": hashlib.sha256(junit_bytes).hexdigest()},
        "workflowFile": ".github/workflows/ci.yml",
        "suites": [{"name": "pytest", "file": "junit-python.xml", "sha256": "c" * 64}],
    }
    metadata.update(overrides)
    return metadata


def basic_junit() -> str:
    return make_junit(
        [
            ("test_ok", "", {"time": "0.125"}),
            ("test_fail", '<failure message="assert 1 == 2">boom</failure>', {"time": "0.5"}),
            ("test_err", '<error message="setup error" type="RuntimeError">trace</error>', {"time": "0.01"}),
            ("test_skip", '<skipped message="not supported" type="pytest.skip"/>', {"time": "0.0"}),
        ]
    )


def model_with_verification(verification: Optional[dict[str, Any]], *, extra_requirement: bool = True) -> dict[str, Any]:
    req_ids = [f"REQ-{i:03d}" for i in range(1, 8)]
    requirements = [{"id": rid, "title": f"Title {rid}", "text": f"Text {rid}", "status": "approved", "module": "core", "source": {"file": "requirements/LLR.doors.csv"}} for rid in req_ids]
    model: dict[str, Any] = {
        "schemaVersion": "traceweave/v1",
        "demo": False,
        "project": {"name": "Verification Model", "baseline": "BL-1", "idPattern": r"REQ-\d+"},
        "generatedAt": "2026-12-22T12:00:00Z",
        "stats": {
            "requirements": len(req_ids), "covered": 1, "gaps": len(req_ids) - 1, "coveragePct": round(100.0 / len(req_ids), 1),
            "validLocations": 1, "orphanReferences": 0, "totalAnnotations": 1, "issues": 0,
        },
        "sources": {"codeFiles": ["src/a.c"]},
        "codeContents": {"src/a.c": "int a(void) { return 0; } /* @satisfies REQ-001 */"},
        "requirements": requirements,
        "codeLocations": [
            {"requirementId": "REQ-001", "file": "src/a.c", "symbol": "a", "line": 1, "tagLine": 1, "tag": "@satisfies", "status": "linked", "uid": "loc-1", "evidence": "@satisfies REQ-001"}
        ],
        "issues": [],
        "gaps": [{"requirementId": f"REQ-{i:03d}"} for i in range(2, 8)],
        "orphans": [],
    }
    if verification is not None:
        model["verification"] = verification
    return model


def sample_verification() -> dict[str, Any]:
    return {
        "schemaVersion": "traceweave.verification/v1",
        "status": "collected",
        "links": [
            {"requirementId": "REQ-001", "file": "platform/tests/test_sample.py", "symbol": "test_alpha", "signature": "test_alpha", "anchorLine": None, "tagLine": None, "testId": "platform/tests/test_sample.py::TC::test_alpha", "tag": "@verifies"},
            {"requirementId": "REQ-002", "file": "platform/tests/test_sample.py", "symbol": "test_beta", "signature": "test_beta", "anchorLine": None, "tagLine": None, "testId": "platform/tests/test_sample.py::TC::test_beta", "tag": "@verifies"},
            {"requirementId": "REQ-003", "file": "platform/tests/test_sample.py", "symbol": "test_gamma", "signature": "test_gamma", "anchorLine": None, "tagLine": None, "testId": "platform/tests/test_sample.py::TC::test_gamma", "tag": "@verifies"},
            {"requirementId": "REQ-004", "file": "platform/tests/test_sample.py", "symbol": "test_skip", "signature": "test_skip", "anchorLine": None, "tagLine": None, "testId": "platform/tests/test_sample.py::TC::test_skip", "tag": "@verifies"},
            {"requirementId": "REQ-005", "file": "platform/tests/test_sample.py", "symbol": "test_missing", "signature": "test_missing", "anchorLine": None, "tagLine": None, "testId": "platform/tests/test_sample.py::TC::test_missing", "tag": "@verifies"},
            {"requirementId": "REQ-006", "file": "platform/tests/test_sample.py", "symbol": "test_skip", "signature": "test_skip", "anchorLine": None, "tagLine": None, "testId": "platform/tests/test_sample.py::TC::test_skip", "tag": "@verifies"},
            {"requirementId": "REQ-006", "file": "platform/tests/test_sample.py", "symbol": "test_alpha", "signature": "test_alpha", "anchorLine": None, "tagLine": None, "testId": "platform/tests/test_sample.py::TC::test_alpha", "tag": "@verifies"},
        ],
        "cases": [
            {"testId": "platform/tests/test_sample.py::TC::test_alpha", "suite": "", "classname": "platform/tests/test_sample.py::TC", "name": "test_alpha", "status": "passed", "durationSeconds": 0.1, "message": "", "requirementIds": ["REQ-001"]},
            {"testId": "platform/tests/test_sample.py::TC::test_beta", "suite": "", "classname": "platform/tests/test_sample.py::TC", "name": "test_beta", "status": "failed", "durationSeconds": 0.2, "message": "assert failed at <path>", "requirementIds": ["REQ-002"]},
            {"testId": "platform/tests/test_sample.py::TC::test_gamma", "suite": "", "classname": "platform/tests/test_sample.py::TC", "name": "test_gamma", "status": "error", "durationSeconds": 0.3, "message": "", "requirementIds": ["REQ-003"]},
            {"testId": "platform/tests/test_sample.py::TC::test_skip", "suite": "", "classname": "platform/tests/test_sample.py::TC", "name": "test_skip", "status": "skipped", "durationSeconds": 0.0, "message": "", "requirementIds": ["REQ-004", "REQ-006"]},
            {"testId": "platform/tests/test_sample.py::TC::test_alpha", "suite": "", "classname": "platform/tests/test_sample.py::TC", "name": "test_alpha", "status": "passed", "durationSeconds": 0.1, "message": "", "requirementIds": ["REQ-006"]},
            {"testId": "platform/tests/test_sample.py::TC::test_unmapped", "suite": "", "classname": "platform/tests/test_sample.py::TC", "name": "test_unmapped", "status": "passed", "durationSeconds": 0.1, "message": "", "requirementIds": []},
        ],
        "run": {
            "schemaVersion": "traceweave.verification-run/v1",
            "reportSha256": "d" * 64,
            "metadataSha256": "e" * 64,
            "sourceDigest": "sha256:" + "f" * 64,
            "commit": COMMIT,
            "producer": "github-actions",
            "workflow": "ci.yml",
            "runId": "123",
            "runAttempt": "1",
            "job": "python-core",
            "runnerOs": "Linux",
            "pythonVersion": "3.12.7",
            "generatedAt": "2026-12-22T12:00:00Z",
        },
        "summary": {
            "status": "failed",
            "mappedRequirements": ["REQ-001", "REQ-002", "REQ-003", "REQ-004", "REQ-005", "REQ-006"],
            "passedRequirements": ["REQ-001"],
            "failedRequirements": ["REQ-002", "REQ-003"],
            "pendingRequirements": ["REQ-004", "REQ-005", "REQ-006"],
            "testCasesTotal": 6,
            "passed": 3,
            "failed": 1,
            "error": 1,
            "skipped": 1,
            "mappedCases": 5,
            "unmappedCases": 1,
        },
    }


# ---------------------------------------------------------------------------
# Pure parser / validator tests
# ---------------------------------------------------------------------------


class VerificationParserTests(unittest.TestCase):
    maxDiff = None

    def test_valid_artifacts_map_statuses_and_redact_messages(self) -> None:
        xml = make_junit(
            [
                ("test_pass", "", {"time": "1.25"}),
                (
                    "test_fail",
                    '<failure message="AssertionError: boom at C:\\Users\\alice\\proj\\test_x.py:12">'
                    "assert 1 == 1 in /home/alice/secret/test_x.py\nsee file:///home/alice/out.txt"
                    "</failure>",
                    {"time": "0.5"},
                ),
                ("test_err", '<error message="setup failed">traceback body</error>', {"time": "bad"}),
                ("test_skip", '<skipped message="xfail: not ready" type="pytest.xfail"/>', {"time": "0.0"}),
            ]
        )
        xml = xml.replace(
            "</testsuites>",
            "<system-out>SECRET_RAW_STDOUT_SHOULD_NOT_BE_STORED</system-out>"
            "<system-err>SECRET_RAW_STDERR_SHOULD_NOT_BE_STORED</system-err></testsuites>",
        )
        raw = xml.encode("utf-8")
        metadata = make_metadata(raw)
        result = build_verification_run(raw, metadata)
        run = result["run"]
        self.assertEqual(run["schemaVersion"], "traceweave.verification-run/v1")
        self.assertEqual(run["reportSha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(run["junitSha256"], run["reportSha256"])
        self.assertEqual(run["metadataSha256"], result["metadataSha256"])
        self.assertEqual(len(run["metadataSha256"]), 64)
        self.assertEqual(run["sourceDigest"], SOURCE_DIGEST)
        self.assertEqual(run["commit"], COMMIT)
        self.assertEqual(run["producer"], "github-actions")
        self.assertEqual(run["workflow"], "ci.yml")
        self.assertEqual(run["runId"], "12345678901")
        self.assertEqual(run["runAttempt"], "1")
        self.assertEqual(run["job"], "python-core (3.12)")
        self.assertEqual(run["runnerOs"], "Linux")
        self.assertEqual(run["pythonVersion"], "3.12.7")
        self.assertEqual(run["generatedAt"], "2026-12-22T12:00:00Z")
        # The normalized run object contains ONLY the agreed engine input keys
        # (trust/counts are public projections, not engine input fields).
        self.assertEqual(
            set(run.keys()),
            {
                "schemaVersion", "reportSha256", "junitSha256", "metadataSha256", "sourceDigest", "repository", "ref",
                "commit", "producer", "workflow", "runId", "runAttempt", "job", "runnerOs", "pythonVersion", "generatedAt", "cases",
            },
        )
        cases = run["cases"]
        self.assertEqual([c["status"] for c in cases], ["passed", "failed", "error", "skipped"])
        self.assertEqual([c["name"] for c in cases], ["test_pass", "test_fail", "test_err", "test_skip"])
        self.assertTrue(cases[0]["testId"].startswith("platform/tests/test_sample.py::TestCase::test_pass"))
        self.assertEqual(cases[0]["testId"], "platform/tests/test_sample.py::TestCase::test_pass")
        self.assertEqual(cases[0]["durationSeconds"], 1.25)
        self.assertIsNone(cases[2]["durationSeconds"])  # invalid time -> null
        self.assertEqual(cases[3]["durationSeconds"], 0.0)
        self.assertEqual(cases[0]["message"], "")
        self.assertTrue(cases[0]["suite"].startswith("suite-0"))
        failed = cases[1]
        self.assertNotIn("\x1b", failed["message"])
        self.assertNotIn("alice", failed["message"])
        self.assertIn("<path>", failed["message"])
        self.assertLessEqual(len(failed["message"]), V.MAX_MESSAGE_LEN)
        self.assertIn("setup failed", cases[2]["message"])
        self.assertIn("xfail", cases[3]["message"])
        serialized = json.dumps(result["normalizedBytes"].decode("utf-8"))
        self.assertNotIn("SECRET_RAW_STDOUT", serialized)
        self.assertNotIn("SECRET_RAW_STDERR", serialized)
        # Counts / status / canonical bytes.
        self.assertEqual(result["counts"], {"total": 4, "passed": 1, "failed": 1, "error": 1, "skipped": 1})
        self.assertEqual(result["status"], "failed")
        self.assertEqual(hashlib.sha256(result["metadataBytes"]).hexdigest(), result["metadataSha256"])
        self.assertEqual(json.loads(result["normalizedBytes"].decode("utf-8"))["reportSha256"], run["reportSha256"])

    def test_passed_skip_empty_and_overall_status(self) -> None:
        xml = make_junit([("test_a", "", {"time": "0.1"}), ("test_b", "", {"time": "0.2"})]).encode("utf-8")
        ok = build_verification_run(xml, make_metadata(xml))
        self.assertEqual(ok["status"], "passed")
        self.assertEqual(ok["counts"]["passed"], 2)
        xml = make_junit([("test_a", '<skipped message="skip"/>', {})]).encode("utf-8")
        skipped = build_verification_run(xml, make_metadata(xml))
        self.assertEqual(skipped["status"], "skipped")
        empty = '<testsuites><testsuite name="empty"/></testsuites>'.encode("utf-8")
        empty_result = build_verification_run(empty, make_metadata(empty))
        self.assertEqual(empty_result["counts"]["total"], 0)
        self.assertEqual(empty_result["status"], "empty")  # never "passed"

    def test_error_wins_over_failure_and_subtest_children_aggregate(self) -> None:
        xml = (
            '<testsuite name="s">'
            '<testcase classname="platform/tests/test_sub.py::T" name="test_both" time="0.1">'
            '<failure message="first">f1</failure><error message="second">e1</error><failure message="third">f3</failure>'
            "</testcase>"
            '<testcase classname="platform/tests/test_sub.py::T" name="test_fail_skip" time="0.1">'
            '<skipped message="sk"/><failure message="real failure">body</failure>'
            "</testcase>"
            '<testcase classname="platform/tests/test_sub.py::T" name="test_subtests" time="0.2">'
            '<failure message="subtest 1 failed">a</failure><failure message="subtest 2 failed">b</failure>'
            "</testcase>"
            '<testcase classname="platform/tests/test_sub.py::T" name="test_only_unknown">'
            '<system-out>hello</system-out><rerun message="x"/>'
            "</testcase>"
            "</testsuite>"
        ).encode("utf-8")
        cases = parse_junit_xml(xml)
        by_name = {case["name"]: case for case in cases}
        self.assertEqual(by_name["test_both"]["status"], "error")
        self.assertEqual(by_name["test_fail_skip"]["status"], "failed")
        self.assertEqual(by_name["test_subtests"]["status"], "failed")
        self.assertIn("subtest 1 failed", by_name["test_subtests"]["message"])
        self.assertIn("subtest 2 failed", by_name["test_subtests"]["message"])
        self.assertEqual(by_name["test_only_unknown"]["status"], "passed")
        self.assertEqual(len(cases), 4)

    def test_sanitize_message_bounds_and_redacts(self) -> None:
        raw = "\x1b[31mFAIL\x1b[0m at /Users/bob/x.py and C:\\Users\\bob\\y.py and file:///bob/z\n" + ("x" * 2000)
        cleaned = sanitize_message(raw)
        self.assertNotIn("bob", cleaned)
        self.assertNotIn("\x1b", cleaned)
        self.assertLessEqual(len(cleaned), V.MAX_MESSAGE_LEN)
        self.assertTrue(cleaned.endswith("…"))
        self.assertEqual(sanitize_message(None), "")

    def test_duplicate_test_id_rejected(self) -> None:
        xml = make_junit([("test_same", "", {}), ("test_same", "", {})]).encode("utf-8")
        with self.assertRaises(VerificationError) as ctx:
            build_verification_run(xml, make_metadata(xml))
        self.assertEqual(ctx.exception.code, "VERIFICATION_DUPLICATE_TEST_ID")
        self.assertEqual(ctx.exception.status, 422)
        # Identical method name in a different class is NOT a duplicate.
        xml = make_junit([("test_x", "", {"classname": "platform/tests/test_a.py::A"}), ("test_x", "", {"classname": "platform/tests/test_a.py::B"})]).encode("utf-8")
        self.assertEqual(len(parse_junit_xml(xml)), 2)

    def test_bad_xml_and_unsafe_testcase_shapes_rejected(self) -> None:
        bad_inputs = [
            b"",
            b"not xml at all",
            b"<testsuites><testsuite><testcase></testsuite>",
            b"<report><testcase name='a' classname='b'/></report>",
            b"<testsuites><testsuite><testcase name='' classname='platform/tests/x.py'/></testsuite></testsuites>",
            b"<testsuites><testsuite><testcase name='a' classname=''/></testsuite></testsuites>",
            b"<testsuites><testsuite><testcase name='a'/></testsuite></testsuites>",
            b"<testsuites><testsuite><testcase name='a' classname='/abs/test_x.py'/></testsuite></testsuites>",
            b"<testsuites><testsuite><testcase name='a' classname='C:\\\\abs\\\\test_x.py'/></suite></testsuites>",
            b"<testsuites><testsuite><testcase name='a' classname='platform/tests/../../etc/x.py'/></suite></testsuites>",
            b"<testsuites><testsuite><testcase name='a' classname='platform\\\\tests\\\\test_x.py'/></suite></testsuites>",
            "<testsuites><testsuite><testcase name='bad\x01name' classname='platform/tests/x.py'/></suite></testsuites>".encode("utf-8"),
            "<testsuites><testsuite><testcase name='bad\u202ename' classname='platform/tests/x.py'/></suite></testsuites>".encode("utf-8"),
            b"<testsuites><testsuite><testcase name='a' classname='platform/tests/x.py'><failure></testsuite></testsuites>",
            b"\xff\xfe<testsuite/>",
            '<testsuite><testcase name="a" classname="platform/tests/x.py" time="1"/></testsuite>'.replace('time="1"', 'time="1" encoding="utf-16"').encode("utf-16"),
        ]
        for raw in bad_inputs:
            with self.subTest(raw=raw[:80]):
                with self.assertRaises((VerificationError, ValidationError)) as ctx:
                    parse_junit_xml(raw)
                if isinstance(ctx.exception, VerificationError):
                    self.assertEqual(ctx.exception.code, "VERIFICATION_JUNIT_INVALID")

    def test_dtd_entity_xxe_and_processing_instructions_rejected(self) -> None:
        xxe = (
            '<?xml version="1.0"?><!DOCTYPE testsuites [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
            '<testsuites><testsuite name="s"><testcase name="a" classname="platform/tests/x.py"><failure message="&xxe;"/></testcase></testsuite></testsuites>'
        )
        billion = (
            '<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;">]>'
            '<testsuites><testsuite><testcase name="a" classname="platform/tests/x.py"/></testsuite></testsuites>'
        )
        for payload in (
            xxe,
            billion,
            '<!doctype testsuite><testsuite/>',
            '<?xml version="1.0"?><?xml-stylesheet href="http://evil/x.xsl"?><testsuite/>',
            '<testsuite><!ELEMENT x ANY></testsuite>',
            '<testsuite>&xxe;</testsuite>',
        ):
            with self.subTest(payload=payload[:60]):
                with self.assertRaises((VerificationError, ValidationError)) as ctx:
                    parse_junit_xml(payload.encode("utf-8"))
                if isinstance(ctx.exception, VerificationError):
                    self.assertEqual(ctx.exception.code, "VERIFICATION_JUNIT_INVALID")
        # A message that merely spells DOCTYPE in text content is harmless and accepted.
        harmless = (
            '<testsuite><testcase name="a" classname="platform/tests/x.py">'
            '<failure message="parser rejects &lt;!DOCTYPE and &lt;!ENTITY">&lt;!DOCTYPE x&gt;</failure>'
            "</testcase></testsuite>"
        )
        cases = parse_junit_xml(harmless.encode("utf-8"))
        self.assertEqual(cases[0]["status"], "failed")
        self.assertIn("DOCTYPE", cases[0]["message"])
        # Literal DTD-looking text inside a comment or CDATA is data, not markup
        # (e.g. a failing test whose assertion output mentions DOCTYPE/ENTITY).
        benign = (
            "<testsuite><!-- <!DOCTYPE harmless> -->"
            '<testcase name="a" classname="platform/tests/x.py"><failure message="parser test">'
            "<![CDATA[rejects <!DOCTYPE x> and <!ENTITY y>]]></failure></testcase></testsuite>"
        )
        cases = parse_junit_xml(benign.encode("utf-8"))
        self.assertEqual(cases[0]["status"], "failed")
        self.assertIn("DOCTYPE", cases[0]["message"])
        self.assertIn("ENTITY", cases[0]["message"])

    def test_suite_nesting_and_namespaces(self) -> None:
        deep = (
            "<testsuites><testsuite name='l1'><testsuite name='l2'><testsuite name='l3'><testsuite name='l4'>"
            "<testsuite name='l5'><testcase name='a' classname='platform/tests/x.py'/></testsuite>"
            "</testsuite></testsuite></testsuite></testsuite></testsuites>"
        )
        with self.assertRaises(VerificationError) as ctx:
            parse_junit_xml(deep.encode("utf-8"))
        self.assertEqual(ctx.exception.code, "VERIFICATION_JUNIT_INVALID")
        ok = (
            "<testsuites><testsuite name='outer'><testsuite name='inner'>"
            "<testcase name='a' classname='platform/tests/x.py'/></testcase></testsuite></testsuite></testsuites>"
        )
        # malformed on purpose in the middle: build the valid nested form
        ok = (
            "<testsuites><testsuite name='outer'><testsuite name='inner'>"
            "<testcase name='a' classname='platform/tests/x.py'/></testsuite></testsuite></testsuites>"
        )
        cases = parse_junit_xml(ok.encode("utf-8"))
        self.assertEqual(cases[0]["suite"], "outer / inner")
        ns = (
            '<testsuites xmlns="urn:junit"><testsuite name="ns"><testcase name="a" classname="platform/tests/x.py" time="0.1">'
            "<failure message='x'>y</failure></testcase></testsuite></testsuites>"
        )
        cases = parse_junit_xml(ns.encode("utf-8"))
        self.assertEqual(cases[0]["status"], "failed")
        self.assertEqual(cases[0]["name"], "a")

    def test_size_and_case_limits(self) -> None:
        raw = b"<testsuite>" + b" " * (MAX_JUNIT_BYTES + 10) + b"</testsuite>"
        with self.assertRaises(VerificationError) as ctx:
            parse_junit_xml(raw)
        self.assertEqual(ctx.exception.code, "VERIFICATION_JUNIT_TOO_LARGE")
        self.assertEqual(ctx.exception.status, 413)
        many = "<testsuite>" + "".join(f'<testcase name="t{i}" classname="platform/tests/x.py"/>' for i in range(11)) + "</testsuite>"
        with self.assertRaises(VerificationError) as ctx:
            parse_junit_xml(many.encode("utf-8"), max_cases=10)
        self.assertEqual(ctx.exception.code, "VERIFICATION_TOO_MANY_CASES")
        self.assertEqual(ctx.exception.status, 413)
        # Exactly at the limit is accepted; default cap is the documented 20000.
        self.assertEqual(MAX_CASES, 20000)
        ten = "<testsuite>" + "".join(f'<testcase name="t{i}" classname="platform/tests/x.py"/>' for i in range(10)) + "</testsuite>"
        self.assertEqual(len(parse_junit_xml(ten.encode("utf-8"), max_cases=10)), 10)
        huge_meta = make_metadata(b"<testsuite/>", extra=("x" * (MAX_METADATA_BYTES + 100)))
        with self.assertRaises(VerificationError) as ctx:
            build_verification_run(b"<testsuite/>", huge_meta)
        self.assertEqual(ctx.exception.code, "VERIFICATION_METADATA_TOO_LARGE")
        self.assertEqual(ctx.exception.status, 413)

    def test_metadata_validation_codes(self) -> None:
        raw = basic_junit().encode("utf-8")

        def expect(meta: Any, code: str, status: int = 422) -> VerificationError:
            with self.assertRaises(VerificationError) as ctx:
                build_verification_run(raw, meta)
            self.assertEqual(ctx.exception.code, code, ctx.exception.message)
            self.assertEqual(ctx.exception.status, status)
            return ctx.exception

        valid = make_metadata(raw)
        self.assertEqual(build_verification_run(raw, valid)["run"]["reportSha256"], hashlib.sha256(raw).hexdigest())
        for missing in ("schemaVersion", "repository", "commit", "ref", "workflow", "runId", "runAttempt", "job", "producer", "generatedAt", "runnerOs", "pythonVersion", "sourceDigest", "junit"):
            meta = dict(valid)
            meta.pop(missing)
            with self.subTest(missing=missing):
                expect(meta, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "schemaVersion": "traceweave.ci-verification-metadata/v2"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "commit": "abc123"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "commit": "g" * 40}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "repository": "not-a-repo"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "ref": "main"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "ref": "refs/heads/../main"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "generatedAt": "2026-12-22 12:00:00"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "generatedAt": "2026-02-30T12:00:00Z"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "generatedAt": "2026-12-22T12:00:00+08:00"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "generatedAt": "2026-12-22T12:00:00"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "runId": "12a"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "runId": 0}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "runId": True}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "runAttempt": -1}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "job": "bad\njob"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "job": "<script>"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "producer": "github actions"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "runnerOs": "Linux; rm -rf /"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "pythonVersion": "3.12; drop"}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "sourceDigest": "b" * 64}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "sourceDigest": "sha256:" + "B" * 64}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "junit": {"filename": "../junit.xml", "sha256": hashlib.sha256(raw).hexdigest()}}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "junit": {"filename": "junit.xml", "sha256": "0" * 64}}, "VERIFICATION_JUNIT_HASH_MISMATCH")
        expect({**valid, "junit": {"filename": "junit.txt", "sha256": hashlib.sha256(raw).hexdigest()}}, "VERIFICATION_METADATA_INVALID")
        expect({**valid, "junit": "x"}, "VERIFICATION_METADATA_INVALID")
        with self.assertRaises(ValidationError):
            build_verification_run(raw, {**valid, "extra": float("nan")})
        # ints for runId/runAttempt are accepted and normalized to strings.
        coerced = build_verification_run(raw, {**valid, "runId": 987654, "runAttempt": 2, "commit": "A" * 40})
        self.assertEqual(coerced["run"]["runId"], "987654")
        self.assertEqual(coerced["run"]["runAttempt"], "2")
        self.assertEqual(coerced["run"]["commit"], "a" * 40)
        # Non-object metadata is a shape error (400 ValidationError).
        with self.assertRaises(ValidationError):
            build_verification_run(raw, ["not", "an", "object"])
        # generatedAt with +00:00 is accepted too.
        ok_plus = build_verification_run(raw, {**valid, "generatedAt": "2026-12-22T12:00:00+00:00"})
        self.assertEqual(ok_plus["run"]["generatedAt"], "2026-12-22T12:00:00+00:00")

    def test_build_verification_run_size_checks_happen_before_parse(self) -> None:
        meta = make_metadata(b"x")
        with self.assertRaises(VerificationError) as ctx:
            build_verification_run(b"<testsuite/>", meta, max_junit_bytes=4)
        self.assertEqual(ctx.exception.code, "VERIFICATION_JUNIT_TOO_LARGE")
        self.assertEqual(ctx.exception.status, 413)

    def test_summarize_model_verification_trust_projection(self) -> None:
        self.assertIsNone(summarize_model_verification(None))
        self.assertIsNone(summarize_model_verification("nope"))
        summary = summarize_model_verification(sample_verification())
        assert summary is not None
        self.assertIs(summary["present"], True)
        self.assertEqual(summary["status"], "collected")
        self.assertEqual(summary["overallStatus"], "failed")
        self.assertEqual(summary["trust"], TRUST)
        self.assertIs(summary["signatureVerified"], False)
        self.assertEqual(summary["trustStatement"], TRUST_STATEMENT)
        self.assertEqual(summary["reportSha256"], "d" * 64)
        self.assertEqual(summary["metadataSha256"], "e" * 64)
        self.assertEqual(summary["run"]["generatedAt"], "2026-12-22T12:00:00Z")
        self.assertEqual(summary["summary"]["failedRequirements"], ["REQ-002", "REQ-003"])
        self.assertNotIn("links", summary)
        self.assertNotIn("cases", summary)
        # Not-collected / missing run never invents a pass.
        not_collected = summarize_model_verification({"schemaVersion": "traceweave.verification/v1", "status": "not-collected", "links": [], "cases": [], "run": None, "summary": {"status": "not-collected", "mappedRequirements": []}})
        assert not_collected is not None
        self.assertEqual(not_collected["status"], "not-collected")
        self.assertEqual(not_collected["overallStatus"], "not-collected")
        self.assertIs(not_collected["collected"], False)
        unknown = summarize_model_verification({"summary": {"passed": 5, "testCasesTotal": 5}})
        assert unknown is not None
        self.assertNotEqual(unknown["overallStatus"], "passed")

    def test_snapshot_digest_adapter_matches_engine_and_fallback(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tw-digest-") as tmp:
            root = Path(tmp)
            (root / "a.py").write_bytes(b"print('a')\n")
            (root / "sub").mkdir()
            (root / "sub" / "b.txt").write_bytes(b"bee")
            ours = V._fallback_tree_digest(root)
            self.assertRegex(ours, r"^sha256:[0-9a-f]{64}$")
            self.assertEqual(snapshot_source_digest(root), ours)
            try:
                from traceweave_engine.self_digest import snapshot_digest  # type: ignore[import-not-found]
            except Exception:
                snapshot_digest = None
            if snapshot_digest is not None:
                self.assertEqual(snapshot_digest(root), ours)
            # Content sensitivity: same paths, one changed byte -> different digest.
            (root / "a.py").write_bytes(b"print('b')\n")
            self.assertNotEqual(snapshot_source_digest(root), ours)
# ---------------------------------------------------------------------------
# Coverage / review-package projections
# ---------------------------------------------------------------------------


class VerificationCoverageProjectionTests(unittest.TestCase):
    maxDiff = None

    def test_rows_and_summary_statuses(self) -> None:
        result = derive_coverage_workbench(model_with_verification(sample_verification()))
        top = result["verification"]
        self.assertIs(top["present"], True)
        self.assertEqual(top["trust"], TRUST)
        self.assertIs(top["signatureVerified"], False)
        self.assertEqual(top["overallStatus"], "failed")
        self.assertEqual(top["reportSha256"], "d" * 64)
        self.assertEqual(top["sourceDigest"], "sha256:" + "f" * 64)
        self.assertIn("requirements", top)
        statuses = {rid: item["status"] for rid, item in top["requirements"].items()}
        self.assertEqual(
            statuses,
            {
                "REQ-001": "passed",
                "REQ-002": "failed",
                "REQ-003": "failed",
                "REQ-004": "pending",   # only skipped
                "REQ-005": "pending",   # static link, no mapped case
                "REQ-006": "pending",   # skipped + passed
                "REQ-007": "unmapped",  # tests exist, no link
            },
        )
        # Row projection is attached and consistent with top.requirements.
        rows = {row["id"]: row for row in result["rows"]}
        for rid, row in rows.items():
            self.assertEqual(row["verification"], top["requirements"][rid])
        self.assertEqual([t["testId"].rsplit("::", 1)[1] for t in rows["REQ-001"]["verification"]["tests"]], ["test_alpha"])
        self.assertEqual(rows["REQ-001"]["verification"]["testIds"], ["platform/tests/test_sample.py::TC::test_alpha"])
        self.assertEqual(rows["REQ-002"]["verification"]["tests"][0]["status"], "failed")
        self.assertEqual(rows["REQ-002"]["verification"]["tests"][0]["durationSeconds"], 0.2)
        self.assertNotIn("message", rows["REQ-002"]["verification"]["tests"][0])
        self.assertEqual(rows["REQ-005"]["verification"]["linked"], True)
        self.assertEqual(rows["REQ-005"]["verification"]["mapped"], False)
        self.assertEqual(rows["REQ-005"]["verification"]["tests"], [])
        self.assertEqual(rows["REQ-006"]["verification"]["tests"][0]["status"], "skipped")
        self.assertEqual(rows["REQ-006"]["verification"]["tests"][1]["status"], "passed")
        self.assertEqual(rows["REQ-007"]["verification"]["linked"], False)
        self.assertEqual(rows["REQ-007"]["verification"]["mapped"], False)
        self.assertEqual(rows["REQ-007"]["verification"]["tests"], [])
        counts = top["counts"]
        self.assertEqual(counts["requirements"], {"total": 7, "passed": 1, "failed": 2, "pending": 3, "unmapped": 1, "no-tests": 0, "not-collected": 0})
        self.assertEqual(counts["testCases"], {"total": 6, "passed": 3, "failed": 1, "error": 1, "skipped": 1, "mapped": 5, "unmapped": 1})
        self.assertEqual(result["summary"]["verification"]["overallStatus"], "failed")
        self.assertIn("trust", result["summary"]["verification"])
        self.assertNotIn("requirements", result["summary"]["verification"])
        # A–E annotation coverage is completely unchanged by verification.
        baseline = derive_coverage_workbench(model_with_verification(None))
        self.assertNotIn("verification", baseline)
        self.assertNotIn("verification", baseline["summary"])
        self.assertNotIn("verification", baseline["rows"][0])
        for key in ("totalRequirements", "byLevel", "lowLevel", "validLocations", "totalAnnotations", "orphanReferences", "orphanIds", "issues", "hierarchy", "testEvidence", "counts"):
            self.assertEqual(result["summary"][key], baseline["summary"][key], key)
        self.assertEqual([(r["id"], r["annotated"], r["hasGap"], r["codeAnchorCount"]) for r in result["rows"]], [(r["id"], r["annotated"], r["hasGap"], r["codeAnchorCount"]) for r in baseline["rows"]])

    def test_not_collected_no_tests_and_unknown_statuses_never_pass(self) -> None:
        raw = sample_verification()
        raw["status"] = "not-collected"
        raw["run"] = None
        raw["cases"] = []
        raw["summary"] = {"status": "not-collected", "mappedRequirements": ["REQ-001"], "passedRequirements": [], "failedRequirements": [], "pendingRequirements": ["REQ-001"], "testCasesTotal": 0, "passed": 0, "failed": 0, "error": 0, "skipped": 0, "mappedCases": 0, "unmappedCases": 0}
        result = derive_coverage_workbench(model_with_verification(raw))
        top = result["verification"]
        self.assertEqual(top["status"], "not-collected")
        self.assertEqual(top["overallStatus"], "not-collected")
        self.assertEqual({item["status"] for item in top["requirements"].values()}, {"not-collected"})
        self.assertIsNone(top["run"])
        self.assertEqual(top["counts"]["requirements"]["not-collected"], 7)

        raw2 = {"schemaVersion": "traceweave.verification/v1", "status": "collected", "links": [], "cases": [], "run": sample_verification()["run"], "summary": {"status": "no-tests", "mappedRequirements": [], "passedRequirements": [], "failedRequirements": [], "pendingRequirements": [], "testCasesTotal": 0, "passed": 0, "failed": 0, "error": 0, "skipped": 0, "mappedCases": 0, "unmappedCases": 0}}
        result2 = derive_coverage_workbench(model_with_verification(raw2))
        self.assertEqual({item["status"] for item in result2["verification"]["requirements"].values()}, {"no-tests"})
        self.assertEqual(result2["verification"]["overallStatus"], "no-tests")

        # Unknown case status is counted as error, never passed.
        raw3 = sample_verification()
        for case in raw3["cases"]:
            case["requirementIds"] = []
        raw3["links"] = [{"requirementId": "REQ-001", "testId": "x::y"}]
        raw3["cases"].append({"testId": "x::y", "suite": "", "classname": "x", "name": "y", "status": "weird-status", "durationSeconds": None, "message": "", "requirementIds": ["REQ-001"]})
        raw3["summary"]["status"] = "failed"
        result3 = derive_coverage_workbench(model_with_verification(raw3))
        self.assertEqual(result3["verification"]["requirements"]["REQ-001"]["status"], "failed")
        self.assertEqual(result3["verification"]["requirements"]["REQ-002"]["status"], "pending")  # statically linked, no mapped case
        self.assertEqual(result3["verification"]["counts"]["testCases"]["error"], 2)  # original error + unknown -> error

    def test_legacy_model_output_has_no_verification_keys(self) -> None:
        result = derive_coverage_workbench(model_with_verification(None))
        self.assertEqual(
            set(result.keys()),
            {"schemaVersion", "sourceModel", "summary", "filters", "rows", "page", "orphanReferences", "traceabilityGaps", "notes", "limitations"},
        )
        for row in result["rows"]:
            self.assertNotIn("verification", row)
        self.assertNotIn("verification", result["summary"])
        # Unrelated model without hierarchy still produces the standard disclaimer.
        self.assertEqual(len(result["notes"]), 6)


# ---------------------------------------------------------------------------
# Service / HTTP integration with a fake pipeline that emits verification
# ---------------------------------------------------------------------------

MAPPED_TESTS: dict[str, list[str]] = {
    "test_alpha": ["FAKE-LLR-001"],
    "test_beta": ["FAKE-LLR-002"],
    "test_gamma": ["FAKE-LLR-003"],
    "test_delta": ["FAKE-LLR-004"],
    "test_epsilon": ["FAKE-LLR-004"],
    "test_zeta": ["FAKE-LLR-005"],
    "test_omega": [],
}
STATIC_ONLY_LINK = ("FAKE-LLR-006", "platform/tests/test_sample.py::TestCase::test_missing")
ALL_TEST_REQS = [f"FAKE-LLR-{i:03d}" for i in range(1, 8)]


def project_verification(run: Mapping[str, Any]) -> dict[str, Any]:
    """Engine-like projection of a normalized run into the model verification object."""

    links: list[dict[str, Any]] = []
    cases: list[dict[str, Any]] = []
    for case in run["cases"]:
        test_id = case["testId"]
        req_ids = [rid for rid in MAPPED_TESTS.get(case["name"], []) if rid in ALL_TEST_REQS]
        cases.append(
            {
                "testId": test_id,
                "suite": case.get("suite", ""),
                "classname": case["classname"],
                "name": case["name"],
                "status": case["status"],
                "durationSeconds": case.get("durationSeconds"),
                "message": case.get("message", ""),
                "requirementIds": req_ids,
            }
        )
        for rid in req_ids:
            links.append(
                {
                    "requirementId": rid,
                    "file": case["classname"].split("::")[0],
                    "symbol": case["name"],
                    "signature": case["name"],
                    "anchorLine": None,
                    "tagLine": None,
                    "testId": test_id,
                    "tag": "@verifies",
                }
            )
    links.append(
        {
            "requirementId": STATIC_ONLY_LINK[0],
            "file": "platform/tests/test_sample.py",
            "symbol": "test_missing",
            "signature": "test_missing",
            "anchorLine": None,
            "tagLine": None,
            "testId": STATIC_ONLY_LINK[1],
            "tag": "@verifies",
        }
    )
    mapped = sorted({link["requirementId"] for link in links if link["requirementId"] in ALL_TEST_REQS})
    by_req: dict[str, list[str]] = {rid: [] for rid in ALL_TEST_REQS}
    for case in cases:
        for rid in case["requirementIds"]:
            by_req[rid].append(case["status"])
    passed = sorted(rid for rid in mapped if by_req[rid] and all(s == "passed" for s in by_req[rid]))
    failed = sorted(rid for rid in mapped if any(s in ("failed", "error") for s in by_req[rid]))
    pending = sorted(rid for rid in mapped if rid not in passed and rid not in failed)
    any_failed = any(c["status"] in ("failed", "error") for c in cases)
    if any_failed:
        overall = "failed"
    elif mapped and not pending:
        overall = "passed"
    elif not mapped:
        overall = "no-tests"
    else:
        overall = "incomplete"
    run_subset = {
        key: run.get(key)
        for key in (
            "schemaVersion", "reportSha256", "junitSha256", "metadataSha256", "sourceDigest", "commit", "repository", "ref",
            "producer", "workflow", "runId", "runAttempt", "job", "runnerOs", "pythonVersion", "generatedAt",
        )
        if run.get(key) is not None
    }
    return {
        "schemaVersion": "traceweave.verification/v1",
        "status": "collected",
        "links": links,
        "cases": cases,
        "run": run_subset,
        "summary": {
            "status": overall,
            "mappedRequirements": mapped,
            "passedRequirements": passed,
            "failedRequirements": failed,
            "pendingRequirements": pending,
            "testCasesTotal": len(cases),
            "passed": sum(1 for c in cases if c["status"] == "passed"),
            "failed": sum(1 for c in cases if c["status"] == "failed"),
            "error": sum(1 for c in cases if c["status"] == "error"),
            "skipped": sum(1 for c in cases if c["status"] == "skipped"),
            "mappedCases": sum(1 for c in cases if c["requirementIds"]),
            "unmappedCases": sum(1 for c in cases if not c["requirementIds"]),
        },
    }


class VerificationFakePipeline(FakePipeline):
    """FakePipeline that accepts ``verification_run`` and emits a model projection."""

    def __init__(self) -> None:
        super().__init__()
        self.verification_runs: list[Optional[dict[str, Any]]] = []

    def build_evidence_bundle(self, *, verification_run: Optional[Mapping[str, Any]] = None, **kwargs: Any) -> dict[str, Any]:
        self.verification_runs.append(dict(verification_run) if verification_run is not None else None)
        summary = super().build_evidence_bundle(**kwargs)
        out_dir = Path(kwargs["out_dir"])
        base = json.loads((out_dir / "trace-model.json").read_text(encoding="utf-8"))
        overlay = json.loads((out_dir / "hierarchy-overlay.json").read_text(encoding="utf-8"))
        extra = dict(kwargs.get("scan") or {}).get("verificationRequirements")
        requirements = [{"id": rid, "title": f"Title {rid}", "text": f"Text {rid}", "status": "approved", "module": "core", "source": {"file": "requirements/LLR.doors.csv"}} for rid in ALL_TEST_REQS]
        base["requirements"] = requirements
        base["codeLocations"] = [
            {"requirementId": "FAKE-LLR-001", "file": "src/main.c", "symbol": "main", "line": 1, "tagLine": 1, "tag": "@satisfies", "status": "linked", "uid": "loc-1", "evidence": "@satisfies FAKE-LLR-001"}
        ]
        base["gaps"] = [{"requirementId": rid} for rid in ALL_TEST_REQS[1:]]
        stats = base["stats"]
        stats.update({"requirements": len(ALL_TEST_REQS), "covered": 1, "gaps": len(ALL_TEST_REQS) - 1, "coveragePct": round(100.0 / len(ALL_TEST_REQS), 1), "validLocations": 1, "totalAnnotations": 1, "orphanReferences": 0, "issues": 0})
        if verification_run is not None:
            base["verification"] = project_verification(verification_run)
        else:
            base.pop("verification", None)
        extended = dict(base)
        extended["hierarchy"] = overlay
        (out_dir / "trace-model.json").write_text(json.dumps(base, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "trace-model.extended.json").write_text(json.dumps(extended, ensure_ascii=False, indent=2), encoding="utf-8")
        return summary


class DroppingVerificationPipeline(FakePipeline):
    """Accepts ``verification_run`` but ignores it (simulates a broken engine)."""

    def build_evidence_bundle(self, *, verification_run: Optional[Mapping[str, Any]] = None, **kwargs: Any) -> dict[str, Any]:
        return super().build_evidence_bundle(**kwargs)


COMPLETE_JUNIT_CASES = [
    ("test_alpha", "", {"time": "0.10"}),
    ("test_beta", '<failure message="assertion failed at /home/alice/proj/test_sample.py:42">assert 1 == 2</failure>', {"time": "0.20"}),
    ("test_gamma", '<error message="fixture error">trace</error>', {"time": "0.30"}),
    ("test_delta", '<skipped message="not supported" type="pytest.skip"/>', {"time": "0.0"}),
    ("test_epsilon", "", {"time": "0.05"}),
    ("test_zeta", '<skipped message="xfail" type="pytest.xfail"/>', {"time": "0.0"}),
    ("test_omega", "", {"time": "0.01"}),
]


def complete_junit() -> str:
    xml = make_junit(COMPLETE_JUNIT_CASES)
    return xml.replace("</testsuites>", "<system-out>RAW_STDOUT_MARKER_SHOULD_NOT_LEAK</system-out><system-err>RAW_STDERR_MARKER_SHOULD_NOT_LEAK</system-err></testsuites>")


class VerificationServiceTests(PlatformCase):
    """End-to-end: HTTP import -> immutable files -> build -> model -> coverage/review."""

    def setUp(self) -> None:
        super().setUp()
        self.fake = VerificationFakePipeline()
        self.pipeline = self.fake

    def start_service(self, **kwargs: Any) -> Any:
        return self.start(**kwargs)

    def prepare_project(self, name: str = "Verification Project") -> dict[str, Any]:
        self.start()
        return self.add_project_with_inputs(name)

    def add_project_with_inputs(self, name: str = "Verification Project") -> dict[str, Any]:
        project = self.create_project(name)
        pid = project["id"]
        src = self.import_source_ok(pid)
        snap = self.import_snapshot_ok(pid)
        return {"pid": pid, "sourceRevisionId": src["sourceRevision"]["id"], "requirementSnapshotId": snap["id"], "project": project}

    def snapshot_dir(self, pid: str, sid: str) -> Path:
        return self.data_dir / "projects" / pid / "source-revisions" / sid / "snapshot"

    def artifacts(self, pid: str, sid: str, *, xml: Optional[str] = None, **meta_overrides: Any) -> tuple[str, dict[str, Any]]:
        xml_text = complete_junit() if xml is None else xml
        digest = snapshot_source_digest(self.snapshot_dir(pid, sid))
        raw = xml_text.encode("utf-8")
        return xml_text, make_metadata(raw, digest, **meta_overrides)

    def import_ok(self, pid: str, sid: str, **extra: Any) -> tuple[dict[str, Any], str, bytes]:
        xml_text, metadata = self.artifacts(pid, sid)
        body: dict[str, Any] = {"junitXml": xml_text, "metadata": metadata}
        body.update(extra)
        resp = self.request("POST", f"/api/projects/{pid}/verification-reports", body)
        self.assertEqual(resp.status, 201, resp.text[:800])
        report = resp.json()["verificationReport"]
        return report, xml_text, xml_text.encode("utf-8")

    def build_ok(self, pid: str, **body: Any) -> tuple[dict[str, Any], str]:
        resp = self.request("POST", f"/api/projects/{pid}/evidence-builds", body)
        self.assertEqual(resp.status, 202, resp.text[:500])
        payload = resp.json()
        job = self.wait_job(payload["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        return payload["evidenceRevision"], payload["job"]["id"]

    # -- import / storage / listing -----------------------------------------

    def test_import_valid_report_list_detail_and_audit(self) -> None:
        ctx = self.prepare_project()
        pid, sid = ctx["pid"], ctx["sourceRevisionId"]
        xml_text, metadata = self.artifacts(pid, sid)
        resp = self.request("POST", f"/api/projects/{pid}/verification-reports", {"junitXml": xml_text, "metadata": metadata, "actor": "ci-bot"})
        self.assertEqual(resp.status, 201, resp.text[:800])
        report = resp.json()["verificationReport"]
        self.assertTrue(report["id"].startswith("ver_"))
        self.assertEqual(report["projectId"], pid)
        self.assertEqual(report["sourceRevisionId"], sid)
        self.assertEqual(report["reportSha256"], hashlib.sha256(xml_text.encode("utf-8")).hexdigest())
        self.assertEqual(report["junitSha256"], report["reportSha256"])
        self.assertEqual(report["metadataSha256"], hashlib.sha256((V.build_verification_run(xml_text.encode("utf-8"), metadata)["metadataBytes"])).hexdigest())
        self.assertEqual(report["sourceDigest"], snapshot_source_digest(self.snapshot_dir(pid, sid)))
        self.assertEqual(report["commit"], COMMIT)
        self.assertEqual(report["repository"], "zzkluck/suzhi_req_tracer")
        self.assertEqual(report["ref"], "refs/heads/main")
        self.assertEqual(report["producer"], "github-actions")
        self.assertEqual(report["workflow"], "ci.yml")
        self.assertEqual(report["runId"], "12345678901")
        self.assertEqual(report["runAttempt"], "1")
        self.assertEqual(report["job"], "python-core (3.12)")
        self.assertEqual(report["runnerOs"], "Linux")
        self.assertEqual(report["pythonVersion"], "3.12.7")
        self.assertEqual(report["generatedAt"], "2026-12-22T12:00:00Z")
        self.assertEqual(report["counts"], {"total": 7, "passed": 3, "failed": 1, "error": 1, "skipped": 2})
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["createdBy"], "ci-bot")
        self.assertEqual(report["trust"], TRUST)
        self.assertIs(report["signatureVerified"], False)
        self.assertEqual(report["trustStatement"], TRUST_STATEMENT)
        self.assertEqual(len(report["cases"]), 7)
        self.assertEqual([c["status"] for c in report["cases"]], ["passed", "failed", "error", "skipped", "passed", "skipped", "passed"])
        self.assertEqual(report["cases"][1]["testId"], "platform/tests/test_sample.py::TestCase::test_beta")
        self.assertNotIn("alice", report["cases"][1]["message"])
        self.assertIn("<path>", report["cases"][1]["message"])
        # Raw stdout/stderr and private filesystem paths never appear in API output.
        self.assertNotIn("RAW_STDOUT_MARKER", resp.text)
        self.assertNotIn("RAW_STDERR_MARKER", resp.text)
        self.assertNotIn(str(self.data_dir), resp.text)
        vid = report["id"]

        # Immutable on-disk artifacts with exact bytes and matching hashes.
        report_dir = self.data_dir / "projects" / pid / "verification-reports" / vid
        self.assertEqual((report_dir / "junit.xml").read_bytes(), xml_text.encode("utf-8"))
        metadata_bytes = (report_dir / "metadata.json").read_bytes()
        self.assertEqual(hashlib.sha256(metadata_bytes).hexdigest(), report["metadataSha256"])
        normalized = json.loads((report_dir / "normalized.json").read_text(encoding="utf-8"))
        self.assertEqual(normalized["reportSha256"], report["reportSha256"])
        self.assertEqual(normalized["metadataSha256"], report["metadataSha256"])
        self.assertEqual(normalized["sourceDigest"], report["sourceDigest"])
        self.assertEqual(len(normalized["cases"]), 7)
        self.assertIsInstance(normalized["cases"][0]["durationSeconds"], float)
        self.assertEqual(json.loads(metadata_bytes.decode("utf-8"))["sourceDigest"], report["sourceDigest"])

        # List -> summaries only; detail -> same summary + normalized cases.
        listed = self.request("GET", f"/api/projects/{pid}/verification-reports")
        self.assertEqual(listed.status, 200)
        items = listed.json()["verificationReports"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], vid)
        self.assertNotIn("cases", items[0])
        self.assertEqual(items[0]["trust"], TRUST)
        self.assertIs(items[0]["signatureVerified"], False)
        self.assertEqual(listed.text.count("RAW_STDOUT_MARKER"), 0)
        detail_resp = self.request("GET", f"/api/projects/{pid}/verification-reports/{vid}")
        self.assertEqual(detail_resp.status, 200)
        self.assertEqual(detail_resp.json()["verificationReport"]["cases"], report["cases"])

        # Project detail exposes the summary list and read/write flags.
        detail = self.detail(pid)
        self.assertIs(detail["project"]["builtin"], False)
        self.assertIs(detail["project"]["readOnly"], False)
        self.assertIsNone(detail["project"]["builtinKey"])
        self.assertEqual([r["id"] for r in detail["verificationReports"]], [vid])
        self.assertNotIn("cases", detail["verificationReports"][0])

        # Audit: action recorded, no artifact body or raw log text.
        audit = self.request("GET", f"/api/projects/{pid}/audit").json()["audit"]
        imported = [entry for entry in audit if entry["action"] == "verification_report_imported"]
        self.assertEqual(len(imported), 1)
        entry = imported[0]
        self.assertEqual(entry["actor"], "ci-bot")
        self.assertEqual(entry["detail"]["verificationReportId"], vid)
        self.assertEqual(entry["detail"]["trust"], TRUST)
        self.assertIs(entry["detail"]["signatureVerified"], False)
        self.assertEqual(entry["detail"]["counts"]["total"], 7)
        serialized_audit = json.dumps(audit, ensure_ascii=False)
        self.assertNotIn("RAW_STDOUT_MARKER", serialized_audit)
        self.assertNotIn("junitXml", serialized_audit)
        self.assertNotIn("<testcase", serialized_audit)
        self.assertLess(len(json.dumps(entry["detail"])), 2000)

    def test_import_base64_multiple_reports_are_immutable_and_distinct(self) -> None:
        ctx = self.prepare_project()
        pid, sid = ctx["pid"], ctx["sourceRevisionId"]
        xml_text, metadata = self.artifacts(pid, sid)
        body = {"junitBase64": base64.b64encode(xml_text.encode("utf-8")).decode("ascii"), "metadata": metadata}
        resp = self.request("POST", f"/api/projects/{pid}/verification-reports", body)
        self.assertEqual(resp.status, 201, resp.text[:500])
        first = resp.json()["verificationReport"]
        first_dir = self.data_dir / "projects" / pid / "verification-reports" / first["id"]
        first_bytes = {name: (first_dir / name).read_bytes() for name in ("junit.xml", "metadata.json", "normalized.json")}
        # Import the identical artifact again: a second immutable record/directory,
        # never an overwrite/merge of the first one.
        second = self.request("POST", f"/api/projects/{pid}/verification-reports", {"junitXml": xml_text, "metadata": metadata}).json()["verificationReport"]
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["reportSha256"], second["reportSha256"])
        second_dir = self.data_dir / "projects" / pid / "verification-reports" / second["id"]
        self.assertNotEqual(first_dir, second_dir)
        for name, data in first_bytes.items():
            self.assertEqual((first_dir / name).read_bytes(), data)
        # No mutation endpoints exist for reports.
        for method in ("PUT", "PATCH", "DELETE"):
            r = self.request(method, f"/api/projects/{pid}/verification-reports/{first['id']}", {})
            self.assertIn(r.status, (404, 405), r.text[:200])
        self.assertEqual((first_dir / "junit.xml").read_bytes(), xml_text.encode("utf-8"))
        listed = self.request("GET", f"/api/projects/{pid}/verification-reports").json()["verificationReports"]
        self.assertEqual({item["id"] for item in listed}, {first["id"], second["id"]})
        # Unknown report id / cross-project lookup -> 404.
        self.assert_error(self.request("GET", f"/api/projects/{pid}/verification-reports/ver_doesnotexist"), 404, "NOT_FOUND")
        other = self.create_project("Other Project")
        self.assert_error(self.request("GET", f"/api/projects/{other['id']}/verification-reports/{first['id']}"), 404, "NOT_FOUND")
        self.assertEqual(self.request("GET", f"/api/projects/{other['id']}/verification-reports").json(), {"verificationReports": []})
        self.assert_error(self.request("POST", f"/api/projects/{other['id']}/verification-reports", {"junitXml": xml_text, "metadata": metadata, "sourceRevisionId": sid}), 404, "NOT_FOUND")
        self.assert_error(self.request("POST", "/api/projects/prj_missing/verification-reports", {"junitXml": xml_text, "metadata": metadata}), 404, "NOT_FOUND")

    # -- targeting / digest mismatch / rejection without writes -------------

    def test_source_revision_targeting_and_digest_mismatch_leaves_no_state(self) -> None:
        ctx = self.prepare_project()
        pid, sid = ctx["pid"], ctx["sourceRevisionId"]
        xml_text, good_meta = self.artifacts(pid, sid)
        bad_digest = "sha256:" + "0" * 64
        bad_meta = {**good_meta, "sourceDigest": bad_digest}
        resp = self.request("POST", f"/api/projects/{pid}/verification-reports", {"junitXml": xml_text, "metadata": bad_meta})
        err = self.assert_error(resp, 422, "SOURCE_DIGEST_MISMATCH")
        self.assertEqual(err["details"]["declaredSourceDigest"], bad_digest)
        self.assertEqual(err["details"]["snapshotSourceDigest"], snapshot_source_digest(self.snapshot_dir(pid, sid)))
        self.assertEqual(err["details"]["sourceRevisionId"], sid)
        # Nothing was persisted, no half-written directory, audit untouched.
        self.assertEqual(self.request("GET", f"/api/projects/{pid}/verification-reports").json()["verificationReports"], [])
        self.assertFalse((self.data_dir / "projects" / pid / "verification-reports").exists())
        audit_actions = [e["action"] for e in self.detail(pid)["audit"]]
        self.assertNotIn("verification_report_imported", audit_actions)
        # Unknown source revision -> 404; a failed (not ready) source -> 409.
        self.assert_error(self.request("POST", f"/api/projects/{pid}/verification-reports", {"junitXml": xml_text, "metadata": good_meta, "sourceRevisionId": "src_unknown"}), 404, "NOT_FOUND")
        self.fake.scan_error = RuntimeError("boom")
        failed_upload = self.upload_archive(pid, make_zip(CMAKE_SOURCE))
        self.assertEqual(failed_upload[0].status, 202, failed_upload[0].text[:300])
        failed_payload = failed_upload[0].json()
        failed_src = failed_payload["sourceRevision"]
        self.assertEqual(failed_src["status"], "queued")
        failed_job = self.wait_job(failed_payload["job"]["id"])
        self.assertEqual(failed_job["status"], "failed")
        self.assertEqual(self.request("GET", f"/api/projects/{pid}/source-revisions/{failed_src['id']}").json()["sourceRevision"]["status"], "failed")
        r = self.request("POST", f"/api/projects/{pid}/verification-reports", {"junitXml": xml_text, "metadata": good_meta, "sourceRevisionId": failed_src["id"]})
        self.assert_error(r, 409, "SOURCE_REVISION_NOT_READY")
        self.fake.scan_error = None
        # Omitting sourceRevisionId targets the latest ready revision (the original sid).
        good = self.request("POST", f"/api/projects/{pid}/verification-reports", {"junitXml": xml_text, "metadata": good_meta})
        self.assertEqual(good.status, 201, good.text[:500])
        self.assertEqual(good.json()["verificationReport"]["sourceRevisionId"], sid)
        # Explicit sourceRevisionId and service-level expected_source_digest both work.
        r = self.request("POST", f"/api/projects/{pid}/verification-reports", {"junitXml": xml_text, "metadata": good_meta, "sourceRevisionId": sid})
        self.assertEqual(r.status, 201, r.text[:500])
        self.assertEqual(r.json()["verificationReport"]["sourceRevisionId"], sid)
        with self.assertRaises(VerificationError) as ectx:
            self.service.import_verification_report(pid, {"junitXml": xml_text, "metadata": good_meta}, expected_source_digest="sha256:" + "1" * 64)
        self.assertEqual(ectx.exception.code, "SOURCE_DIGEST_MISMATCH")
        imported = self.service.import_verification_report(pid, {"junitXml": xml_text, "metadata": good_meta}, expected_source_digest=good_meta["sourceDigest"], actor="svc")
        self.assertEqual(imported["verificationReport"]["createdBy"], "svc")
        self.assertEqual(len(self.request("GET", f"/api/projects/{pid}/verification-reports").json()["verificationReports"]), 3)

    def test_no_ready_source_revision(self) -> None:
        self.start()
        pid = self.create_project("No source")["id"]
        xml_text = complete_junit()
        metadata = make_metadata(xml_text.encode("utf-8"))
        resp = self.request("POST", f"/api/projects/{pid}/verification-reports", {"junitXml": xml_text, "metadata": metadata})
        self.assert_error(resp, 409, "NO_READY_SOURCE_REVISION")
        self.assertEqual(self.request("GET", f"/api/projects/{pid}/verification-reports").json()["verificationReports"], [])

    def test_validation_errors_http_mapping_and_no_partial_writes(self) -> None:
        ctx = self.prepare_project()
        pid, sid = ctx["pid"], ctx["sourceRevisionId"]
        xml_text, metadata = self.artifacts(pid, sid)
        url = f"/api/projects/{pid}/verification-reports"

        def expect(body: Any, status: int, code: str) -> None:
            r = self.request("POST", url, body)
            self.assert_error(r, status, code)

        expect({"junitXml": xml_text, "metadata": metadata, "unknownField": 1}, 400, "VALIDATION_ERROR")
        expect({"junitXml": xml_text}, 400, "VALIDATION_ERROR")
        expect({"junitXml": xml_text, "junitBase64": "AA==", "metadata": metadata}, 400, "VALIDATION_ERROR")
        expect({"metadata": metadata}, 400, "VALIDATION_ERROR")
        expect({"junitXml": 123, "metadata": metadata}, 400, "VALIDATION_ERROR")
        expect({"junitXml": xml_text, "metadata": metadata, "sourceRevisionId": ""}, 400, "VALIDATION_ERROR")
        expect({"junitXml": xml_text, "metadata": metadata, "actor": "bad\nactor"}, 400, "VALIDATION_ERROR")
        expect({"junitXml": xml_text, "metadata": "not-object"}, 400, "VALIDATION_ERROR")
        expect({"junitXml": xml_text, "metadata": {**metadata, "commit": "xyz"}}, 422, "VERIFICATION_METADATA_INVALID")
        expect({"junitXml": xml_text, "metadata": {**metadata, "schemaVersion": "v0"}}, 422, "VERIFICATION_METADATA_INVALID")
        expect({"junitXml": xml_text, "metadata": {**metadata, "junit": {"filename": "junit-python.xml", "sha256": "0" * 64}}}, 422, "VERIFICATION_JUNIT_HASH_MISMATCH")
        expect({"junitXml": xml_text + " ", "metadata": metadata}, 422, "VERIFICATION_JUNIT_HASH_MISMATCH")
        expect({"junitXml": "<testsuites><testsuite><testcase", "metadata": metadata}, 422, "VERIFICATION_JUNIT_HASH_MISMATCH")
        bad_xml = '<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><testsuites/>'
        expect({"junitXml": bad_xml, "metadata": make_metadata(bad_xml.encode("utf-8"), metadata["sourceDigest"])}, 422, "VERIFICATION_JUNIT_INVALID")
        dup_xml = '<testsuites><testsuite name="s"><testcase classname="platform/tests/x.py::T" name="t"/><testcase classname="platform/tests/x.py::T" name="t"/></testsuite></testsuites>'
        expect({"junitXml": dup_xml, "metadata": make_metadata(dup_xml.encode("utf-8"), metadata["sourceDigest"])}, 422, "VERIFICATION_DUPLICATE_TEST_ID")
        huge_xml = "<testsuites>" + " " * (8 * 1024 * 1024) + "</testsuites>"
        # The HTTP JSON body limit is 32 MiB, so the JUnit-specific 8 MiB cap applies.
        r = self.request("POST", url, {"junitXml": huge_xml, "metadata": make_metadata(huge_xml.encode("utf-8"), metadata["sourceDigest"])})
        self.assert_error(r, 413, "VERIFICATION_JUNIT_TOO_LARGE")
        # Query parameters / unknown GET routes.
        self.assert_error(self.request("GET", f"{url}/ver_unknown"), 404, "NOT_FOUND")
        # Nothing persisted by any of the rejected requests.
        self.assertEqual(self.request("GET", url).json()["verificationReports"], [])
        self.assertFalse((self.data_dir / "projects" / pid / "verification-reports").exists())
        self.assertEqual(self.service.builtin_status.get("reason"), "not_bundled")

    def test_small_configured_limits_return_413_without_writes(self) -> None:
        from traceweave_platform.config import Limits

        limits = Limits(max_verification_report_bytes=512, max_verification_cases=3, max_verification_metadata_bytes=1024)
        self.start(limits=limits)
        pid = self.create_project("Small limits")["id"]
        src = self.import_source_ok(pid)
        snap = self.import_snapshot_ok(pid)
        sid = src["sourceRevision"]["id"]
        digest = snapshot_source_digest(self.snapshot_dir(pid, sid))
        url = f"/api/projects/{pid}/verification-reports"
        # Oversized JUnit XML -> 413 VERIFICATION_JUNIT_TOO_LARGE.
        big_xml = "<testsuites>" + " " * 600 + "</testsuites>"
        r = self.request("POST", url, {"junitXml": big_xml, "metadata": make_metadata(big_xml.encode("utf-8"), digest)})
        self.assert_error(r, 413, "VERIFICATION_JUNIT_TOO_LARGE")
        # Too many cases -> 413 VERIFICATION_TOO_MANY_CASES.
        many_xml = "<testsuite>" + "".join(f'<testcase name="t{i}" classname="platform/tests/x.py::T"/>' for i in range(5)) + "</testsuite>"
        r = self.request("POST", url, {"junitXml": many_xml, "metadata": make_metadata(many_xml.encode("utf-8"), digest)})
        self.assert_error(r, 413, "VERIFICATION_TOO_MANY_CASES")
        # Oversized metadata -> 413 VERIFICATION_METADATA_TOO_LARGE.
        tiny_xml = '<testsuite><testcase name="t" classname="platform/tests/x.py::T"/></testsuite>'
        meta = make_metadata(tiny_xml.encode("utf-8"), digest, padding="p" * 2000)
        r = self.request("POST", url, {"junitXml": tiny_xml, "metadata": meta})
        self.assert_error(r, 413, "VERIFICATION_METADATA_TOO_LARGE")
        self.assertEqual(self.request("GET", url).json()["verificationReports"], [])
        self.assertFalse((self.data_dir / "projects" / pid / "verification-reports").exists())
        # Within the configured limits it succeeds.
        ok_xml = '<testsuite><testcase name="t1" classname="platform/tests/x.py::T" time="0.1"/><testcase name="t2" classname="platform/tests/x.py::T"><skipped message="skip"/></testcase></testsuite>'
        r = self.request("POST", url, {"junitXml": ok_xml, "metadata": make_metadata(ok_xml.encode("utf-8"), digest)})
        self.assertEqual(r.status, 201, r.text[:500])
        report = r.json()["verificationReport"]
        self.assertEqual(report["counts"], {"total": 2, "passed": 1, "failed": 0, "error": 0, "skipped": 1})
        self.assertEqual(report["status"], "incomplete")

    # -- build passthrough / single model / coverage / review ----------------

    def test_evidence_build_without_report_keeps_legacy_shape(self) -> None:
        ctx = self.prepare_project()
        pid = ctx["pid"]
        ev, _ = self.build_ok(pid)
        ready = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}").json()["evidenceRevision"]
        self.assertEqual(ready["status"], "ready")
        self.assertIsNone(ready["verificationReportId"])
        self.assertIsNotNone(ready["summary"])
        self.assertNotIn("verification", ready["summary"])
        self.assertIsNone(self.fake.verification_runs[-1])
        model = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}/model").json()
        self.assertNotIn("verification", model)
        cov = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}/coverage").json()
        self.assertNotIn("verification", cov)
        self.assertNotIn("verification", cov["summary"])
        for row in cov["rows"]:
            self.assertNotIn("verification", row)
        zip_resp = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}/review-package")
        self.assertEqual(zip_resp.status, 200)
        with zipfile.ZipFile(io.BytesIO(zip_resp.raw)) as archive:
            manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
            self.assertNotIn("verification", manifest)
            self.assertNotIn("verification", manifest["statistics"])
            html_text = archive.read("summary.html").decode("utf-8")
            self.assertNotIn('id="verification-title"', html_text)

    def test_build_with_verification_report_passes_normalized_run_and_projects_everywhere(self) -> None:
        ctx = self.prepare_project()
        pid, sid = ctx["pid"], ctx["sourceRevisionId"]
        report, _, raw = self.import_ok(pid, sid)
        vid = report["id"]
        ev, job_id = self.build_ok(pid, verificationReportId=vid)
        # The build response and normalized payload carry the verification link.
        self.assertEqual(ev["verificationReportId"], vid)
        ready_ev = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}").json()["evidenceRevision"]
        self.assertEqual(ready_ev["status"], "ready")
        self.assertEqual(ready_ev["verificationReportId"], vid)
        self.assertIn("verification", ready_ev["summary"])
        vs = ready_ev["summary"]["verification"]
        self.assertIs(vs["present"], True)
        self.assertEqual(vs["overallStatus"], "failed")
        self.assertEqual(vs["trust"], TRUST)
        self.assertIs(vs["signatureVerified"], False)
        self.assertEqual(vs["reportSha256"], report["reportSha256"])
        self.assertEqual(vs["metadataSha256"], report["metadataSha256"])
        self.assertEqual(vs["sourceDigest"], report["sourceDigest"])
        self.assertEqual(vs["summary"]["passedRequirements"], ["FAKE-LLR-001"])
        self.assertEqual(vs["summary"]["failedRequirements"], ["FAKE-LLR-002", "FAKE-LLR-003"])
        self.assertEqual(vs["summary"]["pendingRequirements"], ["FAKE-LLR-004", "FAKE-LLR-005", "FAKE-LLR-006"])
        self.assertEqual(vs["summary"]["mappedRequirements"], [f"FAKE-LLR-{i:03d}" for i in range(1, 7)])
        self.assertEqual(vs["summary"]["testCasesTotal"], 7)
        self.assertEqual(vs["summary"]["passed"], 3)
        self.assertEqual(vs["summary"]["failed"], 1)
        self.assertEqual(vs["summary"]["error"], 1)
        self.assertEqual(vs["summary"]["skipped"], 2)
        self.assertEqual(vs["summary"]["mappedCases"], 6)
        self.assertEqual(vs["summary"]["unmappedCases"], 1)
        # The fake pipeline received exactly the immutable normalized run object.
        normalized = json.loads((self.data_dir / "projects" / pid / "verification-reports" / vid / "normalized.json").read_text(encoding="utf-8"))
        self.assertEqual(self.fake.verification_runs[-1], normalized)
        self.assertEqual(self.fake.verification_runs[-1]["reportSha256"], report["reportSha256"])
        self.assertEqual(len(self.fake.verification_runs[-1]["cases"]), 7)
        # Job / evidence detail expose the link and summary.
        job = self.request("GET", f"/api/jobs/{job_id}").json()
        self.assertEqual(job["status"], "succeeded")
        ev_detail = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}").json()["evidenceRevision"]
        self.assertEqual(ev_detail["verificationReportId"], vid)
        self.assertEqual(ev_detail["summary"]["verification"]["overallStatus"], "failed")
        self.assertNotIn("links", ev_detail["summary"]["verification"])
        # Raw failure marker is sanitized; stdout/stderr never reached the model.
        model_resp = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}/model")
        self.assertEqual(model_resp.status, 200)
        self.assertIn("verification", model_resp.json())
        self.assertNotIn("RAW_STDOUT_MARKER", model_resp.text)
        self.assertNotIn("RAW_STDERR_MARKER", model_resp.text)
        self.assertNotIn("alice", model_resp.text)
        # Coverage workbench project is attached and consistent with the model.
        cov_resp = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}/coverage")
        self.assertEqual(cov_resp.status, 200, cov_resp.text[:500])
        cov = cov_resp.json()
        top = cov["verification"]
        self.assertEqual(top["trust"], TRUST)
        self.assertIs(top["signatureVerified"], False)
        self.assertEqual(top["overallStatus"], "failed")
        self.assertEqual(top["reportSha256"], report["reportSha256"])
        self.assertEqual(top["metadataSha256"], report["metadataSha256"])
        self.assertEqual(top["summary"]["status"], "failed")
        rows = {row["id"]: row for row in cov["rows"]}
        self.assertEqual(rows["FAKE-LLR-001"]["verification"]["status"], "passed")
        self.assertEqual(rows["FAKE-LLR-002"]["verification"]["status"], "failed")
        self.assertEqual(rows["FAKE-LLR-003"]["verification"]["status"], "failed")
        self.assertEqual(rows["FAKE-LLR-004"]["verification"]["status"], "pending")
        self.assertEqual(rows["FAKE-LLR-005"]["verification"]["status"], "pending")
        self.assertEqual(rows["FAKE-LLR-006"]["verification"]["status"], "pending")
        self.assertEqual(rows["FAKE-LLR-007"]["verification"]["status"], "unmapped")
        for rid in ("FAKE-LLR-002", "FAKE-LLR-003", "FAKE-LLR-004", "FAKE-LLR-005", "FAKE-LLR-006", "FAKE-LLR-007"):
            self.assertNotEqual(rows[rid]["verification"]["status"], "passed", rid)
        self.assertEqual(rows["FAKE-LLR-002"]["verification"]["tests"][0]["status"], "failed")
        self.assertEqual(rows["FAKE-LLR-001"]["verification"]["testIds"], ["platform/tests/test_sample.py::TestCase::test_alpha"])
        self.assertEqual([t["status"] for t in rows["FAKE-LLR-004"]["verification"]["tests"]], ["skipped", "passed"])
        self.assertEqual(rows["FAKE-LLR-006"]["verification"]["tests"], [])
        # Filtered views (gaps / level / paging) keep the same row projection.
        filtered = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}/coverage?view=gaps&limit=2&offset=0").json()
        self.assertEqual(len(filtered["rows"]), 2)
        self.assertEqual(filtered["rows"][0]["verification"], top["requirements"][filtered["rows"][0]["id"]])
        self.assertIn("verification", filtered["summary"])
        self.assertEqual(filtered["verification"]["requirements"]["FAKE-LLR-001"]["status"], "passed")  # global, not filtered
        # A–E annotation coverage is independent of verification.
        self.assertEqual(cov["summary"]["lowLevel"]["annotated"], 1)
        self.assertEqual(cov["summary"]["lowLevel"]["gaps"], len(ALL_TEST_REQS) - 1)
        self.assertEqual(cov["summary"]["validLocations"], 1)
        # Review package: manifest + HTML carry self-reported verification + trust.
        zip_resp = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}/review-package")
        self.assertEqual(zip_resp.status, 200, zip_resp.text[:300])
        self.assertEqual(zip_resp.headers.get("Content-Type"), "application/zip")
        verified = verify_review_package(zip_resp.raw)
        self.assertIs(verified["ok"], True)
        with zipfile.ZipFile(io.BytesIO(zip_resp.raw)) as archive:
            manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
            html_text = archive.read("summary.html").decode("utf-8")
        mv = manifest["verification"]
        self.assertEqual(mv["trust"], TRUST)
        self.assertIs(mv["signatureVerified"], False)
        self.assertIs(mv["present"], True)
        self.assertEqual(mv["overallStatus"], "failed")
        self.assertEqual(mv["reportSha256"], report["reportSha256"])
        self.assertEqual(mv["metadataSha256"], report["metadataSha256"])
        self.assertEqual(mv["sourceDigest"], report["sourceDigest"])
        self.assertIs(mv["rawJunitIncluded"], False)
        self.assertIs(mv["rawLogsIncluded"], False)
        self.assertEqual(mv["summary"]["failedRequirements"], ["FAKE-LLR-002", "FAKE-LLR-003"])
        self.assertEqual(manifest["evidence"]["verificationReportId"], vid)
        self.assertEqual(manifest["statistics"]["verification"]["overallStatus"], "failed")
        self.assertIs(manifest["statistics"]["verification"]["signatureVerified"], False)
        self.assertEqual(manifest["statistics"]["verification"]["reportSha256"], report["reportSha256"])
        self.assertTrue(any("self-reported-ci-artifact" in item for item in manifest["limitations"]))
        self.assertIn('id="verification-title"', html_text)
        self.assertIn("自报", html_text)
        self.assertIn("self-reported-ci-artifact", html_text)
        self.assertIn("signatureVerified = <code>false</code>", html_text)
        self.assertIn(report["reportSha256"], html_text)
        self.assertIn("FAKE-LLR-002", html_text)
        self.assertIn("不代表", html_text)
        # Raw failure/stdout markers never enter the package; failure message stays sanitized.
        with zipfile.ZipFile(io.BytesIO(zip_resp.raw)) as archive:
            for info in archive.infolist():
                data = archive.read(info)
                self.assertNotIn(b"RAW_STDOUT_MARKER", data, info.filename)
                self.assertNotIn(b"RAW_STDERR_MARKER", data, info.filename)
                self.assertNotIn(b"alice", data, info.filename)
            packaged_ext = json.loads(archive.read("trace-model.extended.json").decode("utf-8"))
            self.assertEqual(packaged_ext["codeContents"], {})
            self.assertEqual(packaged_ext["verification"]["trust"] if "trust" in packaged_ext["verification"] else TRUST, TRUST)

    def test_build_rejects_unknown_cross_project_report_and_source_mismatch(self) -> None:
        ctx = self.prepare_project()
        pid, sid = ctx["pid"], ctx["sourceRevisionId"]
        report, _, _ = self.import_ok(pid, sid)
        other = self.add_project_with_inputs("Other")["pid"]
        r = self.request("POST", f"/api/projects/{pid}/evidence-builds", {"verificationReportId": "ver_unknown"})
        self.assert_error(r, 404, "NOT_FOUND")
        r = self.request("POST", f"/api/projects/{other}/evidence-builds", {"verificationReportId": report["id"]})
        self.assert_error(r, 404, "NOT_FOUND")
        r = self.request("POST", f"/api/projects/{pid}/evidence-builds", {"verificationReportId": 12})
        self.assert_error(r, 400, "VALIDATION_ERROR")
        r = self.request("POST", f"/api/projects/{pid}/evidence-builds", {"verificationReportId": "   "})
        self.assert_error(r, 400, "VALIDATION_ERROR")
        # A second ready source with different content cannot use the first source's report.
        self.fake.scan_error = None
        entries = dict(CMAKE_SOURCE)
        entries["src/extra.c"] = "int extra(void) { return 1; }\n"
        src2 = self.import_source_ok(pid, entries)
        sid2 = src2["sourceRevision"]["id"]
        self.assertNotEqual(sid, sid2)
        r = self.request("POST", f"/api/projects/{pid}/evidence-builds", {"sourceRevisionId": sid2, "verificationReportId": report["id"]})
        self.assert_error(r, 409, "VERIFICATION_SOURCE_MISMATCH")
        # No evidence row was created by any rejected request.
        self.assertEqual(self.detail(pid)["evidenceRevisions"], [])
        # Building against the matching source works.
        ev, _ = self.build_ok(pid, sourceRevisionId=sid, verificationReportId=report["id"])
        self.assertEqual(ev["verificationReportId"], report["id"])

    def test_tampered_normalized_artifact_is_rejected_before_build(self) -> None:
        ctx = self.prepare_project()
        pid, sid = ctx["pid"], ctx["sourceRevisionId"]
        report, _, _ = self.import_ok(pid, sid)
        normalized_path = self.data_dir / "projects" / pid / "verification-reports" / report["id"] / "normalized.json"
        original = normalized_path.read_bytes()
        tampered = json.loads(original.decode("utf-8"))
        tampered["cases"][0]["status"] = "passed"
        tampered["cases"][1]["status"] = "passed"
        normalized_path.write_text(json.dumps(tampered), encoding="utf-8")
        r = self.request("POST", f"/api/projects/{pid}/evidence-builds", {"verificationReportId": report["id"]})
        self.assert_error(r, 409, "CONFLICT")
        self.assertIn("integrity_mismatch", json.dumps(r.json(), ensure_ascii=False))
        self.assertEqual(self.detail(pid)["evidenceRevisions"], [])
        # Restoring the immutable bytes makes the same report usable again.
        normalized_path.write_bytes(original)
        ev, _ = self.build_ok(pid, verificationReportId=report["id"])
        self.assertEqual(ev["verificationReportId"], report["id"])

    def test_build_with_report_but_pipeline_drops_verification_fails(self) -> None:
        ctx = self.prepare_project()
        pid, sid = ctx["pid"], ctx["sourceRevisionId"]
        report, _, _ = self.import_ok(pid, sid)
        # Swap in a pipeline that ignores verification_run -> projection missing.
        self.service.pipeline = DroppingVerificationPipeline()
        r = self.request("POST", f"/api/projects/{pid}/evidence-builds", {"verificationReportId": report["id"]})
        self.assertEqual(r.status, 202)
        job = self.wait_job(r.json()["job"]["id"])
        self.assertEqual(job["status"], "failed")
        self.assertIn("验证投影缺失", job["error"])
        detail = self.detail(pid)
        self.assertEqual(detail["evidenceRevisions"][0]["status"], "failed")
        # Failed build did not publish an evidence artifact directory.
        self.assertFalse((self.data_dir / "projects" / pid / "evidence-revisions" / r.json()["evidenceRevision"]["id"]).exists())

    def test_audit_has_no_report_body_and_project_isolation(self) -> None:
        ctx = self.prepare_project()
        pid, sid = ctx["pid"], ctx["sourceRevisionId"]
        report, xml_text, _ = self.import_ok(pid, sid)
        audit = self.detail(pid)["audit"]
        imported = [e for e in audit if e["action"] == "verification_report_imported"][0]
        self.assertEqual(imported["detail"]["counts"], {"total": 7, "passed": 3, "failed": 1, "error": 1, "skipped": 2})
        self.assertNotIn("cases", imported["detail"])
        self.assertNotIn("<testcase", json.dumps(imported, ensure_ascii=False))
        self.assertEqual(imported["actor"], "local-user")
        # A second project never sees the first project's reports or files.
        other = self.create_project("Isolated")["id"]
        self.assertEqual(self.request("GET", f"/api/projects/{other}/verification-reports").json(), {"verificationReports": []})
        self.assertEqual(self.detail(other)["verificationReports"], [])
        self.assert_error(self.request("GET", f"/api/projects/{other}/verification-reports/{report['id']}"), 404, "NOT_FOUND")
        # Audit entries of the other project contain only its own creation.
        self.assertEqual([e["action"] for e in self.detail(other)["audit"]], ["create_project"])

    def test_storage_failure_rolls_back_published_report_directory(self) -> None:
        ctx = self.prepare_project()
        pid, sid = ctx["pid"], ctx["sourceRevisionId"]
        xml_text, metadata = self.artifacts(pid, sid)
        original_audit = self.service._audit

        def failing_audit(*args: Any, **kwargs: Any) -> None:
            raise RuntimeError("simulated audit failure")

        self.service._audit = failing_audit  # type: ignore[method-assign]
        try:
            with self.assertRaises(RuntimeError):
                self.service.import_verification_report(pid, {"junitXml": xml_text, "metadata": metadata})
        finally:
            self.service._audit = original_audit  # type: ignore[method-assign]
        # The already-published directory is rolled back, the DB row rolled
        # back with the audit insert, and no staging temp remains.
        self.assertEqual(self.service.storage.query_all("SELECT id FROM verification_reports WHERE project_id=?", (pid,)), [])
        report_root = self.data_dir / "projects" / pid / "verification-reports"
        self.assertFalse(report_root.exists())
        self.assertEqual(list((self.data_dir / "tmp").iterdir()), [])
        self.assertEqual(self.request("GET", f"/api/projects/{pid}/verification-reports").json()["verificationReports"], [])
        self.assertNotIn("verification_report_imported", [e["action"] for e in self.detail(pid)["audit"]])
        # The same request succeeds after the fault is cleared.
        resp = self.request("POST", f"/api/projects/{pid}/verification-reports", {"junitXml": xml_text, "metadata": metadata})
        self.assertEqual(resp.status, 201, resp.text[:400])
        report = resp.json()["verificationReport"]
        self.assertEqual((report_root / report["id"] / "junit.xml").read_bytes(), xml_text.encode("utf-8"))
        self.assertEqual(len(self.request("GET", f"/api/projects/{pid}/verification-reports").json()["verificationReports"]), 1)

    def test_concurrent_imports_produce_distinct_complete_records(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        ctx = self.prepare_project()
        pid, sid = ctx["pid"], ctx["sourceRevisionId"]
        xml_text, metadata = self.artifacts(pid, sid)
        body = {"junitXml": xml_text, "metadata": metadata}
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(lambda _: self.request("POST", f"/api/projects/{pid}/verification-reports", body), range(4)))
        for response in responses:
            self.assertEqual(response.status, 201, response.text[:400])
        reports = [response.json()["verificationReport"] for response in responses]
        ids = [report["id"] for report in reports]
        self.assertEqual(len(set(ids)), 4)
        report_root = self.data_dir / "projects" / pid / "verification-reports"
        for vid in ids:
            for name in ("junit.xml", "metadata.json", "normalized.json"):
                self.assertTrue((report_root / vid / name).is_file(), f"{vid}/{name}")
            self.assertEqual((report_root / vid / "junit.xml").read_bytes(), xml_text.encode("utf-8"))
        listed = self.request("GET", f"/api/projects/{pid}/verification-reports").json()["verificationReports"]
        self.assertEqual({item["id"] for item in listed}, set(ids))
        audit = [e for e in self.detail(pid)["audit"] if e["action"] == "verification_report_imported"]
        self.assertEqual(len(audit), 4)
        self.assertEqual(list((self.data_dir / "tmp").iterdir()), [])
        # Every stored normalized artifact is complete and self-consistent.
        for vid in ids:
            normalized = json.loads((report_root / vid / "normalized.json").read_text(encoding="utf-8"))
            self.assertEqual(len(normalized["cases"]), 7)
            self.assertEqual(normalized["reportSha256"], reports[0]["reportSha256"])


class RealEngineVerificationIntegrationTests(unittest.TestCase):
    """Exercise the real ingestion -> engine CLI ``--verification-run`` path.

    Skipped automatically when the engine/hierarchy packages are not importable
    (e.g. an isolated platform-only checkout).  No CMake configure is needed:
    the scan document and source tree are immutable fixtures.
    """

    @classmethod
    def setUpClass(cls) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        cls.repo_root = repo_root
        for name in ("platform", "engine", "hierarchy", "project_import"):
            candidate = str(repo_root / name)
            if candidate not in sys.path:
                sys.path.insert(0, candidate)
        try:
            from traceweave_platform.ingestion import build_evidence_bundle as real_build
            from traceweave_engine.self_digest import snapshot_digest
        except Exception as exc:  # pragma: no cover - optional in sparse checkouts
            raise unittest.SkipTest(f"real engine/ingestion not importable: {type(exc).__name__}")
        cls.real_build = staticmethod(real_build)
        cls.engine_snapshot_digest = staticmethod(snapshot_digest)

    def test_real_build_joins_static_verifies_links_without_polluting_coverage(self) -> None:
        repo = self.repo_root
        with tempfile.TemporaryDirectory(prefix="tw-real-verify-") as tmp:
            root = Path(tmp)
            source = root / "source"
            shutil.copytree(repo / "examples" / "cmake-adm", source)
            (source / "tests").mkdir(exist_ok=True)
            (source / "tests" / "test_adm_verify.py").write_text(
                "class TestAdm:\n"
                "    def test_alpha(self):\n"
                '        """@verifies SSY-LLR-001"""\n'
                "        assert True\n"
                "\n"
                "    def test_unmapped(self):\n"
                '        """no verification annotation"""\n'
                "        assert True\n",
                encoding="utf-8",
            )
            scan = copy.deepcopy(json.loads((repo / "project_import/build/demo/scan-adm-core.json").read_text(encoding="utf-8")))
            scan.setdefault("sources", []).append(
                {"file": "tests/test_adm_verify.py", "included": False, "scope": "test", "reason": "excluded:test-target"}
            )
            requirement_files = {
                "top": repo / "examples/multi-level-adm/requirements/TOP_Snapshot.doors.csv",
                "high": repo / "examples/multi-level-adm/requirements/HLR_Snapshot.doors.csv",
                "low": repo / "examples/cmake-adm/requirements/LLR_Snapshot.doors.csv",
                "links": repo / "examples/multi-level-adm/requirements/TRACE_LINKS.doors.csv",
            }
            digest = self.engine_snapshot_digest(source)
            xml_bytes = make_junit(
                [
                    ("test_alpha", "", {"classname": "tests/test_adm_verify.py::TestAdm", "time": "0.12"}),
                    ("test_unmapped", "", {"classname": "tests/test_adm_verify.py::TestAdm", "time": "0.01"}),
                ],
                root="testsuite",
            ).encode("utf-8")
            built = build_verification_run(xml_bytes, make_metadata(xml_bytes, digest))
            out = root / "out"
            out.mkdir()
            summary = self.real_build(
                source_dir=source,
                scan=scan,
                requirement_files=requirement_files,
                out_dir=out,
                project_name="ADM Verification Integration",
                baseline="BL-REAL",
                generated_at="2026-12-22T12:00:00Z",
                verification_run=built["run"],
            )
            self.assertEqual(summary["requirements"], 12)
            extended = json.loads((out / "trace-model.extended.json").read_text(encoding="utf-8"))
            verification = extended["verification"]
            self.assertEqual(verification["status"], "collected")
            self.assertEqual(len(verification["links"]), 1)
            self.assertEqual(verification["links"][0]["requirementId"], "SSY-LLR-001")
            self.assertEqual(verification["links"][0]["testId"], "tests/test_adm_verify.py::TestAdm::test_alpha")
            self.assertEqual(verification["summary"]["mappedRequirements"], ["SSY-LLR-001"])
            self.assertEqual(verification["summary"]["passedRequirements"], ["SSY-LLR-001"])
            self.assertEqual(verification["summary"]["failedRequirements"], [])
            self.assertEqual(verification["summary"]["testCasesTotal"], 2)
            self.assertEqual(verification["summary"]["passed"], 2)
            self.assertEqual(verification["summary"]["mappedCases"], 1)
            self.assertEqual(verification["summary"]["unmappedCases"], 1)
            self.assertEqual(verification["summary"]["status"], "passed")
            self.assertEqual(verification["run"]["reportSha256"], built["run"]["reportSha256"])
            self.assertEqual(verification["run"]["metadataSha256"], built["run"]["metadataSha256"])
            self.assertEqual(verification["run"]["sourceDigest"], digest)
            # Test files are scanned only for @verifies: never codeContents /
            # codeLocations / @satisfies coverage.
            self.assertNotIn("tests/test_adm_verify.py", extended["codeContents"])
            code_files = extended["sources"].get("codeFiles", [])
            self.assertNotIn(
                "tests/test_adm_verify.py",
                [entry.get("file") if isinstance(entry, dict) else entry for entry in code_files],
            )
            verification_files = extended["sources"].get("verificationFiles", [])
            self.assertIn(
                "tests/test_adm_verify.py",
                [entry.get("file") if isinstance(entry, dict) else entry for entry in verification_files],
            )
            self.assertTrue(all(loc["file"] != "tests/test_adm_verify.py" for loc in extended["codeLocations"]))
            # Coverage projection on the real model: only the mapped passing
            # requirement is 'passed'; everything else is non-passed.
            from traceweave_platform.service import normalize_evidence_summary

            evidence_summary = normalize_evidence_summary({}, extended)
            self.assertEqual(evidence_summary["verification"]["overallStatus"], "passed")
            self.assertEqual(evidence_summary["verification"]["reportSha256"], built["run"]["reportSha256"])
            cov = derive_coverage_workbench(extended)
            rows = {row["id"]: row for row in cov["rows"]}
            self.assertEqual(rows["SSY-LLR-001"]["verification"]["status"], "passed")
            self.assertEqual(rows["SSY-LLR-001"]["verification"]["testIds"], ["tests/test_adm_verify.py::TestAdm::test_alpha"])
            self.assertEqual(rows["SSY-LLR-002"]["verification"]["status"], "unmapped")
            self.assertEqual(cov["verification"]["overallStatus"], "passed")
            self.assertEqual(cov["verification"]["trust"], TRUST)
            self.assertIs(cov["verification"]["signatureVerified"], False)
            # A–E annotation coverage is exactly the same as without any run.
            out_plain = root / "out-plain"
            out_plain.mkdir()
            self.real_build(
                source_dir=source,
                scan=scan,
                requirement_files=requirement_files,
                out_dir=out_plain,
                project_name="ADM Verification Integration",
                baseline="BL-REAL",
                generated_at="2026-12-22T12:00:00Z",
            )
            plain_extended = json.loads((out_plain / "trace-model.extended.json").read_text(encoding="utf-8"))
            self.assertNotIn("verification", plain_extended)
            plain_cov = derive_coverage_workbench(plain_extended)
            self.assertNotIn("verification", plain_cov)
            for key in ("totalRequirements", "byLevel", "lowLevel", "validLocations", "totalAnnotations", "orphanReferences", "orphanIds", "issues"):
                self.assertEqual(cov["summary"][key], plain_cov["summary"][key], key)
            self.assertEqual(extended["codeLocations"], plain_extended["codeLocations"])
            self.assertEqual(extended["codeContents"], plain_extended["codeContents"])


REAL_SCAN_DOC = {
    "schemaVersion": "traceweave.project-scan/v1",
    "project": {"name": "Real Integration", "sourceDir": "."},
    "cmake": {"version": "3.28.3", "generator": "Ninja", "buildType": "Debug", "preset": None},
    "summary": {
        "targetsTotal": 1, "targetsIncluded": 1, "translationUnits": 1, "headers": 0, "generated": 0,
        "excluded": 0, "uniqueSourceFiles": 3, "includedSourceFiles": 1, "excludedSourceFiles": 2,
    },
    "sources": [
        {"file": "CMakeLists.txt", "included": False, "scope": "build", "reason": "excluded:build-file"},
        {"file": "src/main.c", "included": True, "scope": "production", "reason": "production-source"},
        {"file": "tests/test_app.py", "included": False, "scope": "test", "reason": "excluded:test-target"},
    ],
}


class _HybridRealPipeline:
    """Deterministic scan fixture + the real ingestion validate/build functions."""

    def __init__(self) -> None:
        from traceweave_platform.ingestion import build_evidence_bundle, validate_requirements

        self._build = build_evidence_bundle
        self._validate = validate_requirements

    def scan_source(self, source_dir: Path, **kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        return copy.deepcopy(REAL_SCAN_DOC), {"generator": "Ninja", "cmakeVersion": "3.28.3", "buildType": "Debug"}

    def validate_requirements(self, files: Mapping[str, bytes]) -> dict[str, Any]:
        return self._validate(dict(files))

    def build_evidence_bundle(self, **kwargs: Any) -> dict[str, Any]:
        return self._build(**kwargs)


class RealServiceVerificationFlowTests(PlatformCase):
    """HTTP import -> real ingestion/engine build -> real model -> coverage/review.

    Uses a deterministic scan document to avoid depending on a local CMake
    toolchain, while every artifact after the scan is produced by the real
    ingestion -> engine CLI path.
    """

    def setUp(self) -> None:
        super().setUp()
        try:
            from traceweave_platform.ingestion import build_evidence_bundle  # noqa: F401
            from traceweave_engine.self_digest import snapshot_digest  # noqa: F401
        except Exception as exc:  # pragma: no cover - optional in sparse checkouts
            self.skipTest(f"real engine/ingestion not importable: {type(exc).__name__}")
        self.fake = _HybridRealPipeline()

    def test_http_import_real_build_real_model_and_review(self) -> None:
        self.start(start_workers=True)
        project = self.create_project("Real Verification Flow", description="real engine integration")
        pid = project["id"]
        entries = {
            "CMakeLists.txt": "cmake_minimum_required(VERSION 3.16)\nproject(real_verify C)\nadd_executable(app src/main.c)\n",
            "src/main.c": (
                "#include <stdio.h>\n"
                "/**\n"
                " * @brief First low-level requirement implementation.\n"
                " * @satisfies SSY-LLR-001\n"
                " */\n"
                "int real_verify_entry(void) { return 0; }\n"
                "int main(void) { return real_verify_entry(); }\n"
            ),
            "tests/test_app.py": (
                "class TestApp:\n"
                "    def test_alpha_passes(self):\n"
                '        """@verifies SSY-LLR-001"""\n'
                "        assert True\n"
                "\n"
                "    def test_beta_fails(self):\n"
                '        """@verifies SSY-LLR-002"""\n'
                "        raise AssertionError('assert 1 == 2')\n"
            ),
        }
        upload = self.upload_archive(pid, make_zip(entries))
        self.assertEqual(upload[0].status, 202, upload[0].text[:400])
        payload = upload[0].json()
        job = self.wait_job(payload["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        sid = payload["sourceRevision"]["id"]
        req_payload = {
            "label": "real verification requirements",
            "baseline": "BL-REAL-1",
            "files": {
                "top": {"content": "ID,Content\nSSY-TOP-001,Top level requirement text\n"},
                "high": {"content": "ID,Content\nSSY-HLR-001,High level requirement text\n"},
                "low": {"content": "ID,Content\nSSY-LLR-001,First low level requirement\nSSY-LLR-002,Second low level requirement\n"},
                "links": {
                    "content": (
                        "SourceID,TargetID,Relation\r\n"
                        "SSY-TOP-001,SSY-HLR-001,derives\r\n"
                        "SSY-HLR-001,SSY-LLR-001,refines\r\n"
                        "SSY-HLR-001,SSY-LLR-002,refines\r\n"
                    )
                },
            },
        }
        snap_resp = self.request("POST", f"/api/projects/{pid}/requirement-snapshots", req_payload)
        self.assertEqual(snap_resp.status, 201, snap_resp.text[:600])
        snapshot_dir = self.data_dir / "projects" / pid / "source-revisions" / sid / "snapshot"
        digest = snapshot_source_digest(snapshot_dir)
        junit_xml = make_junit(
            [
                ("test_alpha_passes", "", {"classname": "tests/test_app.py::TestApp", "time": "0.12"}),
                (
                    "test_beta_fails",
                    '<failure message="AssertionError: assert 1 == 2 at /home/alice/real/test_app.py:6">assert 1 == 2</failure>',
                    {"classname": "tests/test_app.py::TestApp", "time": "0.34"},
                ),
            ],
            root="testsuite",
        ).replace(
            "</testsuite>",
            "<system-out>RAW_STDOUT_MARKER_REAL_SHOULD_NOT_LEAK</system-out><system-err>RAW_STDERR_MARKER_REAL_SHOULD_NOT_LEAK</system-err></testsuite>",
        )
        metadata = make_metadata(junit_xml.encode("utf-8"), digest)
        imported = self.request("POST", f"/api/projects/{pid}/verification-reports", {"junitXml": junit_xml, "metadata": metadata, "actor": "ci-real"})
        self.assertEqual(imported.status, 201, imported.text[:800])
        report = imported.json()["verificationReport"]
        self.assertEqual(report["counts"], {"total": 2, "passed": 1, "failed": 1, "error": 0, "skipped": 0})
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["trust"], TRUST)
        self.assertNotIn("RAW_STDOUT_MARKER_REAL", imported.text)
        self.assertNotIn("alice", imported.text)
        vid = report["id"]
        # Build with the real engine via the linked report.
        build = self.request("POST", f"/api/projects/{pid}/evidence-builds", {"verificationReportId": vid})
        self.assertEqual(build.status, 202, build.text[:500])
        build_payload = build.json()
        build_job = self.wait_job(build_payload["job"]["id"])
        self.assertEqual(build_job["status"], "succeeded", build_job)
        eid = build_payload["evidenceRevision"]["id"]
        ready = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}").json()["evidenceRevision"]
        self.assertEqual(ready["status"], "ready")
        self.assertEqual(ready["verificationReportId"], vid)
        vs = ready["summary"]["verification"]
        self.assertEqual(vs["overallStatus"], "failed")
        self.assertEqual(vs["trust"], TRUST)
        self.assertIs(vs["signatureVerified"], False)
        self.assertEqual(vs["reportSha256"], report["reportSha256"])
        self.assertEqual(vs["metadataSha256"], report["metadataSha256"])
        self.assertEqual(vs["sourceDigest"], digest)
        self.assertEqual(vs["summary"]["mappedRequirements"], ["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual(vs["summary"]["passedRequirements"], ["SSY-LLR-001"])
        self.assertEqual(vs["summary"]["failedRequirements"], ["SSY-LLR-002"])
        self.assertEqual(vs["summary"]["pendingRequirements"], [])
        self.assertEqual(vs["summary"]["testCasesTotal"], 2)
        self.assertEqual(vs["summary"]["passed"], 1)
        self.assertEqual(vs["summary"]["failed"], 1)
        self.assertEqual(vs["summary"]["mappedCases"], 2)
        self.assertEqual(vs["summary"]["unmappedCases"], 0)
        # Real model: verification lives at top-level, test files only in verificationFiles.
        model_resp = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/model")
        self.assertEqual(model_resp.status, 200, model_resp.text[:300])
        model = model_resp.json()
        self.assertNotIn("tests/test_app.py", model["codeContents"])
        self.assertEqual(model["verification"]["summary"]["passedRequirements"], ["SSY-LLR-001"])
        self.assertEqual(len(model["verification"]["links"]), 2)
        self.assertNotIn("RAW_STDOUT_MARKER_REAL", model_resp.text)
        self.assertNotIn("alice", model_resp.text)
        # Real coverage projection.
        cov_resp = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/coverage")
        self.assertEqual(cov_resp.status, 200, cov_resp.text[:600])
        cov = cov_resp.json()
        top = cov["verification"]
        self.assertEqual(top["overallStatus"], "failed")
        self.assertEqual(top["trust"], TRUST)
        self.assertIs(top["signatureVerified"], False)
        self.assertEqual(top["reportSha256"], report["reportSha256"])
        rows = {row["id"]: row for row in cov["rows"]}
        self.assertEqual(rows["SSY-LLR-001"]["verification"]["status"], "passed")
        self.assertEqual(rows["SSY-LLR-002"]["verification"]["status"], "failed")
        self.assertEqual(rows["SSY-LLR-001"]["verification"]["testIds"], ["tests/test_app.py::TestApp::test_alpha_passes"])
        self.assertEqual(rows["SSY-LLR-002"]["verification"]["testIds"], ["tests/test_app.py::TestApp::test_beta_fails"])
        self.assertEqual(rows["SSY-LLR-002"]["verification"]["tests"][0]["status"], "failed")
        self.assertEqual(rows["SSY-TOP-001"]["verification"]["status"], "unmapped")
        self.assertEqual(rows["SSY-HLR-001"]["verification"]["status"], "unmapped")
        # A–E annotation coverage on the real model.
        low = cov["summary"]["lowLevel"]
        self.assertEqual(low["total"], 2)
        self.assertEqual(low["annotated"], 1)
        self.assertEqual(low["gaps"], 1)
        self.assertEqual(low["coveragePct"], 50.0)
        # Real review package carries the self-reported verification + trust declaration.
        review = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/review-package")
        self.assertEqual(review.status, 200, review.text[:400])
        verified = verify_review_package(review.raw)
        self.assertIs(verified["ok"], True)
        manifest = verified["manifest"]
        self.assertEqual(manifest["verification"]["trust"], TRUST)
        self.assertIs(manifest["verification"]["signatureVerified"], False)
        self.assertEqual(manifest["verification"]["overallStatus"], "failed")
        self.assertEqual(manifest["verification"]["reportSha256"], report["reportSha256"])
        self.assertEqual(manifest["verification"]["summary"]["passedRequirements"], ["SSY-LLR-001"])
        self.assertEqual(manifest["verification"]["summary"]["failedRequirements"], ["SSY-LLR-002"])
        self.assertIs(manifest["verification"]["rawJunitIncluded"], False)
        self.assertEqual(manifest["evidence"]["verificationReportId"], vid)
        with zipfile.ZipFile(io.BytesIO(review.raw)) as archive:
            html_text = archive.read("summary.html").decode("utf-8")
            for info in archive.infolist():
                blob = archive.read(info)
                self.assertNotIn(b"RAW_STDOUT_MARKER_REAL", blob, info.filename)
                self.assertNotIn(b"RAW_STDERR_MARKER_REAL", blob, info.filename)
                self.assertNotIn(b"alice", blob, info.filename)
        self.assertIn("self-reported-ci-artifact", html_text)
        self.assertIn(report["reportSha256"], html_text)
        self.assertIn("SSY-LLR-002", html_text)
        self.assertIn("非认证", html_text)  # existing read-only / non-certification notice retained


if __name__ == "__main__":
    unittest.main()
