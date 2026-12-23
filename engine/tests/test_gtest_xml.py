"""Strict GoogleTest XML + CI manifest importer tests (optional test domain)."""

from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from support_gtest import (
    COMMIT,
    DEMO_INPUT,
    import_real_run,
    load_demo_manifest,
    make_manifest,
    make_xml_report,
    sha256_hex,
)

from traceweave_engine.errors import InputError
from traceweave_engine.gtest.common import OUTCOMES
from traceweave_engine.gtest.xmlimport import (
    GTestImportError,
    import_gtest_run,
    parse_gtest_xml,
    read_bounded_bytes,
)


def codes(issues):
    return [item["code"] for item in issues]


class RealXmlParseTests(unittest.TestCase):
    def setUp(self):
        self.xml_bytes = (DEMO_INPUT / "basic_run.xml").read_bytes()
        self.parsed = parse_gtest_xml(self.xml_bytes)
        self.by_name = {item["fullName"]: item for item in self.parsed["results"]}

    def test_basic_run_nine_entries_and_counts(self):
        """GTest XML and run-manifest import: Basic run has nine entries and expected counts.

        @verifies TW-LLR-164
        """
        self.assertEqual(len(self.parsed["results"]), 9)
        self.assertEqual(self.parsed["counts"], {"passed": 6, "failed": 1, "skipped": 1, "disabled": 1, "notrun": 0, "error": 0})
        self.assertEqual(self.parsed["declared"]["tests"], 9)
        self.assertEqual(self.parsed["declared"]["failures"], 1)
        self.assertEqual(self.parsed["declared"]["disabled"], 1)
        self.assertEqual(self.parsed["issues"], [])

    def test_failure_child_wins_over_completed_result(self):
        """GTest XML and run-manifest import: Failure child wins over completed result.

        @verifies TW-LLR-164
        """
        failed = self.by_name["AlertTest.RaisesAtThreshold"]
        self.assertEqual(failed["outcome"], "failed")
        self.assertEqual(failed["failureCount"], 1)
        self.assertEqual(len(failed["failureMessageDigests"]), 1)
        self.assertTrue(failed["failureMessageDigests"][0].startswith("sha256:"))
        self.assertEqual(len(failed["failureMessageDigests"][0]), len("sha256:") + 64)

    def test_raw_failure_message_is_never_in_parsed_result(self):
        """GTest XML and run-manifest import: Raw failure message is never present in the parsed result.

        @verifies TW-LLR-164
        """
        serialized = json.dumps(self.parsed, ensure_ascii=False)
        self.assertNotIn("Expected equality of these values", serialized)
        self.assertNotIn("Which is: 50000", serialized)
        self.assertNotIn("synthetic runtime skip", serialized)
        self.assertNotIn("research/gtest/fixtures/gtest_real/sample_tests.cpp:32", serialized)

    def test_failure_digest_is_sha256_of_message_attribute(self):
        """GTest XML and run-manifest import: Failure digest is SHA-256 of the message attribute.

        @verifies TW-LLR-164
        """
        import xml.etree.ElementTree as ET

        root = ET.fromstring(self.xml_bytes.decode("utf-8"))
        elem = root.find(".//testcase[@name='RaisesAtThreshold']/failure")
        expected = "sha256:" + hashlib.sha256(elem.get("message").encode("utf-8")).hexdigest()
        self.assertEqual(self.by_name["AlertTest.RaisesAtThreshold"]["failureMessageDigests"], [expected])

    def test_skipped_and_disabled_and_passed(self):
        """GTest XML and run-manifest import: Skipped, disabled and passed outcomes.

        @verifies TW-LLR-164
        """
        self.assertEqual(self.by_name["AlertTest.SkippedCase"]["outcome"], "skipped")
        self.assertEqual(self.by_name["AlertTest.SkippedCase"]["failureCount"], 0)
        self.assertEqual(self.by_name["AlertTest.DISABLED_DisabledCase"]["outcome"], "disabled")
        self.assertEqual(self.by_name["AltitudeTest.StepWithinRange"]["outcome"], "passed")
        self.assertEqual(self.by_name["BoundaryValues/ParamAltitude.ClampHonorsBoundaries/Bound0"]["outcome"], "passed")
        self.assertEqual(self.by_name["AlertFixture.DoesNotRaiseBelowThreshold"]["outcome"], "passed")

    def test_duration_parsed_as_zero_float(self):
        """GTest XML and run-manifest import: Zero duration is parsed as a float.

        @verifies TW-LLR-164
        """
        self.assertEqual(self.by_name["AltitudeTest.StepWithinRange"]["durationSeconds"], 0.0)

    def test_filtered_run_has_only_two_entries(self):
        """GTest XML and run-manifest import: Filtered run has only two entries.

        @verifies TW-LLR-164
        """
        parsed = parse_gtest_xml((DEMO_INPUT / "filtered_run.xml").read_bytes())
        self.assertEqual(sorted(item["fullName"] for item in parsed["results"]), ["AltitudeTest.BoundaryAndRobustness", "AltitudeTest.StepWithinRange"])
        self.assertEqual(parsed["counts"]["passed"], 2)

    def test_repeat_run_xml_holds_only_one_testcase(self):
        """GTest XML and run-manifest import: Repeat run XML holds only one testcase.

        @verifies TW-LLR-164
        """
        parsed = parse_gtest_xml((DEMO_INPUT / "repeat_run.xml").read_bytes())
        self.assertEqual(len(parsed["results"]), 1)
        self.assertEqual(parsed["counts"]["passed"], 1)
        self.assertEqual(parsed["declared"]["tests"], 1)

    def test_disabled_enabled_run_marks_disabled_case_passed(self):
        """GTest XML and run-manifest import: Disabled-enabled run marks the disabled case as actually passed.

        @verifies TW-LLR-164
        """
        parsed = parse_gtest_xml((DEMO_INPUT / "disabled_enabled_run.xml").read_bytes())
        by_name = {item["fullName"]: item for item in parsed["results"]}
        self.assertEqual(by_name["AlertTest.DISABLED_DisabledCase"]["outcome"], "passed")
        self.assertEqual(parsed["counts"], {"passed": 7, "failed": 1, "skipped": 1, "disabled": 0, "notrun": 0, "error": 0})
        # Root disabled counter still says 1 in real GTest output (it counts DISABLED_-named entries);
        # the per-testcase outcome is passed, so the derived disabled count is 0.
        self.assertEqual(parsed["declared"]["disabled"], 1)
        self.assertEqual(parsed["issues"], [])
        self.assertTrue(import_real_run("disabled_enabled_run")["accepted"])


class RealImportTests(unittest.TestCase):
    def test_basic_import_accepted_and_metadata(self):
        """GTest XML and run-manifest import: Basic import is accepted with canonical metadata.

        @verifies TW-LLR-164
        @verifies TW-LLR-165
        """
        run = import_real_run("basic_run")
        self.assertTrue(run["accepted"])
        self.assertEqual(run["runId"], "research-fixture-basic_run-20261217")
        self.assertEqual(run["framework"], {"name": "GoogleTest", "version": "1.18.0"})
        self.assertIsNone(run["filter"])
        self.assertEqual(run["repeat"], 1)
        self.assertEqual(run["exitCode"], 1)
        self.assertEqual(run["binding"]["commit"], COMMIT)
        self.assertEqual(run["binding"]["freshness"], "current")
        self.assertEqual(run["binding"]["binarySha256"], "sha256:4ce2ddfc3b0f9986da462e9aaf7a1ef5e1c4faeef2a69d7cc2ce121691bf233b")
        self.assertEqual(run["binding"]["sourceSnapshotId"], "s")
        self.assertEqual(len(run["results"]), 9)
        self.assertEqual(run["summary"]["passed"], 6)
        self.assertEqual(run["summary"]["failed"], 1)
        self.assertEqual(run["summary"]["skipped"], 1)
        self.assertEqual(run["summary"]["disabled"], 1)
        self.assertEqual(run["summary"]["testcaseEntriesInXml"], 9)
        self.assertEqual(run["issues"], [])
        xml_bytes = (DEMO_INPUT / "basic_run.xml").read_bytes()
        self.assertEqual(run["rawEvidence"]["xmlSha256"], "sha256:" + sha256_hex(xml_bytes))
        self.assertEqual(run["rawEvidence"]["sizeBytes"], len(xml_bytes))
        self.assertEqual(run["rawEvidence"]["xmlPath"], "real_output/basic_run.xml")
        self.assertTrue(run["rawEvidence"]["stdoutSha256"].startswith("sha256:"))

    def test_all_results_include_binary_and_allowed_outcomes(self):
        """GTest XML and run-manifest import: All results carry the binary binding and allowed outcomes.

        @verifies TW-LLR-164
        @verifies TW-LLR-165
        """
        run = import_real_run("basic_run")
        self.assertTrue(all(item["binarySha256"].startswith("sha256:") for item in run["results"]))
        self.assertTrue(all(item["outcome"] in OUTCOMES for item in run["results"]))
        serialized = json.dumps(run, ensure_ascii=False)
        for secret in ("Expected equality of these values", "Which is: 50000", "synthetic runtime skip", "Expected equality"):
            self.assertNotIn(secret, serialized)

    def test_filtered_import_accepts_filter_and_two_results(self):
        """GTest XML and run-manifest import: Filtered import accepts the filter and returns two results.

        @verifies TW-LLR-165
        """
        run = import_real_run("filtered_run")
        self.assertTrue(run["accepted"])
        self.assertEqual(run["filter"], "AltitudeTest.*")
        self.assertEqual(len(run["results"]), 2)
        self.assertEqual(run["summary"]["passed"], 2)
        self.assertEqual(run["exitCode"], 0)
        self.assertEqual(run["issues"], [])

    def test_repeat_import_single_result_with_warning(self):
        """GTest XML and run-manifest import: Repeat import returns one result with a warning.

        @verifies TW-LLR-165
        """
        run = import_real_run("repeat_run")
        self.assertTrue(run["accepted"])
        self.assertEqual(run["repeat"], 2)
        self.assertEqual(run["filter"], "AltitudeTest.StepWithinRange")
        self.assertEqual(len(run["results"]), 1)
        self.assertEqual(run["summary"]["passed"], 1)
        self.assertEqual(run["summary"]["testcaseEntriesInXml"], 1)
        warnings = [i for i in run["issues"] if i["code"] == "TW-RUN-REPEAT-GT1"]
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["severity"], "warning")
        self.assertEqual(warnings[0]["subject"]["repeat"], 2)
        # there is no second result and no claim of two executions
        self.assertEqual(sum(run["summary"][key] for key in ("passed", "failed", "skipped", "disabled", "notrun", "error")), 1)

    def test_disabled_enabled_import_accepted(self):
        """GTest XML and run-manifest import: Disabled-enabled import is accepted.

        @verifies TW-LLR-164
        @verifies TW-LLR-165
        """
        run = import_real_run("disabled_enabled_run")
        self.assertTrue(run["accepted"])
        self.assertEqual(run["summary"]["passed"], 7)
        self.assertEqual(run["summary"]["disabled"], 0)
        self.assertEqual(run["issues"], [])

    def test_stale_binding_when_collection_commit_differs(self):
        """GTest XML and run-manifest import: Stale binding when the collection commit differs.

        @verifies TW-LLR-166
        """
        xml_bytes = (DEMO_INPUT / "basic_run.xml").read_bytes()
        manifest = load_demo_manifest("basic_run")
        run = import_gtest_run(xml_bytes, manifest, collection_commit="1" * 40)
        self.assertTrue(run["accepted"])
        self.assertEqual(run["binding"]["freshness"], "stale")

    def test_unknown_freshness_when_collection_commit_missing(self):
        """GTest XML and run-manifest import: Unknown freshness when the collection commit is missing.

        @verifies TW-LLR-166
        """
        run = import_gtest_run((DEMO_INPUT / "basic_run.xml").read_bytes(), load_demo_manifest("basic_run"))
        self.assertEqual(run["binding"]["freshness"], "unknown")


class ManifestValidationTests(unittest.TestCase):
    def setUp(self):
        self.xml_bytes = (DEMO_INPUT / "filtered_run.xml").read_bytes()
        self.manifest = load_demo_manifest("filtered_run")

    def _run(self, manifest):
        return import_gtest_run(self.xml_bytes, manifest, collection_commit=COMMIT)

    def test_manifest_filter_mismatch_rejected(self):
        """GTest XML and run-manifest import: Manifest filter mismatch rejected.

        @verifies TW-LLR-165
        """
        m = copy.deepcopy(self.manifest)
        m["filter"] = "Other.*"
        run = self._run(m)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-RUN-FILTER-MISMATCH", codes(run["issues"]))
        self.assertEqual(run["results"], [])
        self.assertIsNone(run["summary"])

    def test_manifest_null_filter_with_command_filter_rejected(self):
        """GTest XML and run-manifest import: Manifest null filter with command filter rejected.

        @verifies TW-LLR-165
        """
        m = copy.deepcopy(self.manifest)
        m["filter"] = None
        run = self._run(m)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-RUN-FILTER-MISMATCH", codes(run["issues"]))

    def test_manifest_filter_without_command_filter_rejected(self):
        """GTest XML and run-manifest import: Manifest filter without command filter rejected.

        @verifies TW-LLR-165
        """
        m = copy.deepcopy(self.manifest)
        m["command"] = ["./tests", "--gtest_output=xml:out.xml"]
        run = self._run(m)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-RUN-FILTER-MISMATCH", codes(run["issues"]))

    def test_filter_two_token_form_matches(self):
        """GTest XML and run-manifest import: Filter two token form matches.

        @verifies TW-LLR-165
        """
        m = copy.deepcopy(self.manifest)
        m["command"] = ["./tests", "--gtest_filter", "AltitudeTest.*", "--gtest_output=xml:out.xml"]
        run = self._run(m)
        self.assertTrue(run["accepted"])
        self.assertEqual(run["filter"], "AltitudeTest.*")

    def test_conflicting_filters_in_command_rejected(self):
        """GTest XML and run-manifest import: Conflicting filters in command rejected.

        @verifies TW-LLR-165
        """
        m = copy.deepcopy(self.manifest)
        m["command"] = ["./tests", "--gtest_filter=A.*", "--gtest_filter=B.*"]
        run = self._run(m)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-RUN-FILTER-COMMAND-CONFLICT", codes(run["issues"]))

    def test_filter_without_value_rejected(self):
        """GTest XML and run-manifest import: Filter without value rejected.

        @verifies TW-LLR-165
        """
        m = copy.deepcopy(self.manifest)
        m["command"] = ["./tests", "--gtest_filter"]
        run = self._run(m)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-RUN-FILTER-COMMAND-CONFLICT", codes(run["issues"]))

    def test_xml_sha256_mismatch_rejected(self):
        """GTest XML and run-manifest import: XML SHA-256 mismatch is rejected.

        @verifies TW-LLR-165
        """
        m = copy.deepcopy(self.manifest)
        m["xmlSha256"] = "0" * 64
        run = self._run(m)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-RUN-XML-HASH-MISMATCH", codes(run["issues"]))

    def test_binary_sha_format_mismatch_rejected(self):
        """GTest XML and run-manifest import: Binary SHA format mismatch is rejected.

        @verifies TW-LLR-165
        """
        m = copy.deepcopy(self.manifest)
        m["binarySha256"] = "xyz"
        run = self._run(m)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-RUN-HASH-FORMAT", codes(run["issues"]))
        m["binarySha256"] = "AB" * 32
        run = self._run(m)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-RUN-HASH-FORMAT", codes(run["issues"]))

    def test_commit_short_or_uppercase_rejected(self):
        """GTest XML and run-manifest import: Short or uppercase commit is rejected.

        @verifies TW-LLR-165
        """
        for bad in ("abc123", "A" * 40, "0" * 39, "0" * 41):
            m = copy.deepcopy(self.manifest)
            m["commit"] = bad
            run = self._run(m)
            self.assertFalse(run["accepted"])
            self.assertIn("TW-RUN-COMMIT-FORMAT", codes(run["issues"]))

    def test_commit_64_hex_accepted(self):
        """GTest XML and run-manifest import: 64-hex commit is accepted.

        @verifies TW-LLR-165
        """
        m = copy.deepcopy(self.manifest)
        m["commit"] = "a" * 64
        run = import_gtest_run(self.xml_bytes, m, collection_commit="a" * 64)
        self.assertTrue(run["accepted"])
        self.assertEqual(run["binding"]["freshness"], "current")

    def test_missing_required_fields_rejected(self):
        """GTest XML and run-manifest import: Missing required fields are rejected.

        @verifies TW-LLR-165
        """
        for key in ("runId", "repoKey", "commit", "startedAt", "binarySha256", "xmlSha256"):
            with self.subTest(key=key):
                m = copy.deepcopy(self.manifest)
                del m[key]
                run = self._run(m)
                self.assertFalse(run["accepted"])
                self.assertIn("TW-RUN-MANIFEST-FIELD", codes(run["issues"]))
                self.assertEqual(run["results"], [])

    def test_wrong_framework_rejected(self):
        """GTest XML and run-manifest import: Wrong framework is rejected.

        @verifies TW-LLR-165
        """
        for framework in (None, {"name": "Catch2", "version": "1"}, {"name": "GoogleTest", "version": ""}, {"name": "GoogleTest"}):
            m = copy.deepcopy(self.manifest)
            m["framework"] = framework
            run = self._run(m)
            self.assertFalse(run["accepted"])
            self.assertIn("TW-RUN-FRAMEWORK", codes(run["issues"]))

    def test_exitcode_must_be_integer(self):
        """GTest XML and run-manifest import: exitCode must be an integer.

        @verifies TW-LLR-165
        """
        for bad in ("0", None, True, 0.0):
            m = copy.deepcopy(self.manifest)
            m["exitCode"] = bad
            run = self._run(m)
            self.assertFalse(run["accepted"])
            self.assertIn("TW-RUN-EXITCODE", codes(run["issues"]))

    def test_command_must_be_non_empty_string_list(self):
        """GTest XML and run-manifest import: Command must be non empty string list.

        @verifies TW-LLR-165
        """
        for bad in ([], "cmd", [1, 2], None):
            m = copy.deepcopy(self.manifest)
            m["command"] = bad
            run = self._run(m)
            self.assertFalse(run["accepted"])
            self.assertIn("TW-RUN-COMMAND", codes(run["issues"]))

    def test_filter_wrong_type_rejected(self):
        """GTest XML and run-manifest import: Filter of the wrong type is rejected.

        @verifies TW-LLR-165
        """
        m = copy.deepcopy(self.manifest)
        m["filter"] = 123
        run = self._run(m)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-RUN-FILTER", codes(run["issues"]))

    def test_started_at_requires_timezone(self):
        """GTest XML and run-manifest import: startedAt requires a timezone.

        @verifies TW-LLR-165
        """
        m = copy.deepcopy(self.manifest)
        m["startedAt"] = "2026-12-17T10:00:00"
        run = self._run(m)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-RUN-TIME-FORMAT", codes(run["issues"]))

    def test_finished_at_before_started_at_rejected(self):
        """GTest XML and run-manifest import: finishedAt before startedAt is rejected.

        @verifies TW-LLR-165
        """
        m = copy.deepcopy(self.manifest)
        m["finishedAt"] = "2026-12-17T01:00:00.000Z"
        run = self._run(m)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-RUN-TIME-ORDER", codes(run["issues"]))

    def test_manifest_not_object_rejected(self):
        """GTest XML and run-manifest import: Non-object manifest is rejected.

        @verifies TW-LLR-165
        """
        for bad in (None, [], "x"):
            run = import_gtest_run(self.xml_bytes, bad, collection_commit=COMMIT)
            self.assertFalse(run["accepted"])
            self.assertIn("TW-RUN-MANIFEST-SHAPE", codes(run["issues"]))

    def test_repeat_invalid_or_conflicting_rejected(self):
        """GTest XML and run-manifest import: Repeat invalid or conflicting rejected.

        @verifies TW-LLR-165
        """
        for command in (["./tests", "--gtest_repeat=0"], ["./tests", "--gtest_repeat=abc"], ["./tests", "--gtest_repeat=2", "--gtest_repeat=3"], ["./tests", "--gtest_repeat"]):
            m = copy.deepcopy(self.manifest)
            m["command"] = command
            m["filter"] = None
            m["command"] = ["./tests"] + command[1:]
            # ensure no filter mismatch is introduced by the replaced command
            for token in list(m["command"]):
                if token.startswith("--gtest_filter"):
                    m["command"].remove(token)
            run = self._run(m)
            self.assertFalse(run["accepted"])
            self.assertIn("TW-RUN-REPEAT-INVALID", codes(run["issues"]))

    def test_unsafe_manifest_paths_rejected_and_not_copied(self):
        """GTest XML and run-manifest import: Unsafe manifest paths rejected and not copied.

        @verifies TW-LLR-165
        """
        for key, value in (("xmlPath", "/etc/passwd"), ("xmlPath", "../secret.xml"), ("xmlPath", "a\\b.xml")):
            m = copy.deepcopy(self.manifest)
            m[key] = value
            run = self._run(m)
            self.assertFalse(run["accepted"])
            self.assertIn("TW-RUN-PATH-UNSAFE", codes(run["issues"]))
            self.assertIsNone(run["rawEvidence"]["xmlPath"])
            self.assertNotIn(value, json.dumps(run, ensure_ascii=False))
        m = copy.deepcopy(self.manifest)
        m["logRef"] = {"path": "/abs/log.txt", "sha256": "sha256:" + "a" * 64}
        run = self._run(m)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-RUN-PATH-UNSAFE", codes(run["issues"]))
        self.assertEqual(run["rawEvidence"]["stdoutSha256"], "sha256:" + "a" * 64)

    def test_optional_absolute_path_none_is_fine(self):
        """GTest XML and run-manifest import: Optional paths set to null are accepted.

        @verifies TW-LLR-165
        """
        m = copy.deepcopy(self.manifest)
        m["xmlPath"] = None
        m["logRef"] = None
        run = self._run(m)
        self.assertTrue(run["accepted"])
        self.assertIsNone(run["rawEvidence"]["xmlPath"])
        self.assertIsNone(run["rawEvidence"]["stdoutSha256"])


class CustomXmlSemanticsTests(unittest.TestCase):
    def _import(self, xml: str, **manifest_overrides):
        data = xml.encode("utf-8")
        manifest = make_manifest(data, **manifest_overrides)
        return import_gtest_run(data, manifest, collection_commit=COMMIT)

    def test_exit0_with_failed_xml_rejected(self):
        """GTest XML and run-manifest import: Exit code 0 with failed XML is rejected.

        @verifies TW-LLR-164
        @verifies TW-LLR-165
        """
        xml = make_xml_report([{"name": "F", "status": "run", "result": "completed", "failure": "boom"}])
        run = self._import(xml, exit_code=0)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-GTEST-EXIT0-WITH-BAD-OUTCOMES", codes(run["issues"]))

    def test_nonzero_exit_without_failures_rejected(self):
        """GTest XML and run-manifest import: Non-zero exit without failures is rejected.

        @verifies TW-LLR-165
        """
        xml = make_xml_report([{"name": "P", "status": "run", "result": "completed"}])
        run = self._import(xml, exit_code=2)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-GTEST-NONZERO-EXIT-UNEXPLAINED", codes(run["issues"]))

    def test_malformed_xml_rejected_structured(self):
        """GTest XML and run-manifest import: Malformed XML rejected structured.

        @verifies TW-LLR-164
        """
        run = self._import("<testsuites><testsuite></testsuites>")
        self.assertFalse(run["accepted"])
        self.assertIn("TW-GTEST-XML-REJECTED", codes(run["issues"]))
        self.assertEqual(run["results"], [])

    def test_dtd_and_entity_rejected(self):
        """GTest XML and run-manifest import: DTD and entity declarations are rejected.

        @verifies TW-LLR-164
        """
        for xml in (
            '<?xml version="1.0"?><!DOCTYPE testsuites [<!ENTITY xxe "x">]><testsuites tests="0"/>',
            '<!ENTITY foo "bar"><testsuites tests="0"/>',
        ):
            with self.subTest(xml=xml[:30]):
                with self.assertRaises(GTestImportError):
                    parse_gtest_xml(xml.encode("utf-8"))
                run = self._import(xml)
                self.assertFalse(run["accepted"])
                self.assertIn("TW-GTEST-XML-REJECTED", codes(run["issues"]))

    def test_wrong_root_rejected(self):
        """GTest XML and run-manifest import: Wrong root rejected.

        @verifies TW-LLR-164
        """
        with self.assertRaises(GTestImportError):
            parse_gtest_xml(b"<testsuite name='x'/>")
        run = self._import("<testsuite name='x'/>")
        self.assertFalse(run["accepted"])

    def test_non_utf8_xml_rejected(self):
        """GTest XML and run-manifest import: Non-UTF-8 XML is rejected.

        @verifies TW-LLR-164
        """
        with self.assertRaises(GTestImportError):
            parse_gtest_xml(b"\xff\xfe<testsuites/>")
        run = import_gtest_run(b"\xff\xfe<testsuites/>", make_manifest(b"<testsuites/>"), collection_commit=COMMIT)
        self.assertFalse(run["accepted"])

    def test_missing_status_is_error_not_pass(self):
        """GTest XML and run-manifest import: Missing status is an error, never a pass.

        @verifies TW-LLR-164
        """
        xml = make_xml_report([{"name": "NoStatus", "result": "completed"}])
        run = self._import(xml)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-GTEST-MISSING-STATUS", codes(run["issues"]))

    def test_missing_status_and_result_is_error(self):
        """GTest XML and run-manifest import: Missing status and result is an error.

        @verifies TW-LLR-164
        """
        xml = make_xml_report([{"name": "Bare"}])
        run = self._import(xml)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-GTEST-MISSING-STATUS", codes(run["issues"]))

    def test_unknown_status_or_result_is_error(self):
        """GTest XML and run-manifest import: Unknown status or result is an error.

        @verifies TW-LLR-164
        """
        for case in (
            {"name": "A", "status": "running", "result": "completed"},
            {"name": "B", "status": "run", "result": "exploded"},
            {"name": "C", "status": "notrun", "result": "weird"},
        ):
            xml = make_xml_report([case])
            run = self._import(xml)
            self.assertFalse(run["accepted"], case)
            self.assertEqual(run["results"], [])

    def test_status_notrun_suppressed_without_disabled_name_is_notrun_outcome(self):
        """GTest XML and run-manifest import: status=notrun/result=suppressed without a DISABLED_ name yields notrun.

        @verifies TW-LLR-164
        """
        xml = make_xml_report([{"name": "PlainSkipped", "status": "notrun", "result": "suppressed"}])
        run = self._import(xml, exit_code=0)
        self.assertTrue(run["accepted"])
        self.assertEqual(run["results"][0]["outcome"], "notrun")

    def test_status_notrun_with_disabled_classname_is_disabled(self):
        """GTest XML and run-manifest import: status=notrun/result=suppressed with a DISABLED_ classname yields disabled.

        @verifies TW-LLR-164
        """
        xml = make_xml_report([{"name": "Case", "classname": "DISABLED_Suite", "status": "notrun", "result": "suppressed"}])
        run = self._import(xml, exit_code=0)
        self.assertTrue(run["accepted"])
        self.assertEqual(run["results"][0]["outcome"], "disabled")

    def test_skipped_node_or_result_marks_skipped(self):
        """GTest XML and run-manifest import: Skipped node or result marks the case skipped.

        @verifies TW-LLR-164
        """
        for case in (
            {"name": "S1", "status": "run", "result": "skipped"},
            {"name": "S2", "status": "run", "result": "completed", "skipped": True},
        ):
            xml = make_xml_report([case])
            run = self._import(xml, exit_code=0)
            self.assertTrue(run["accepted"])
            self.assertEqual(run["results"][0]["outcome"], "skipped")

    def test_failure_child_wins_even_when_result_skipped(self):
        """GTest XML and run-manifest import: Failure child wins even when the result is skipped.

        @verifies TW-LLR-164
        """
        xml = make_xml_report([{"name": "F", "status": "run", "result": "skipped", "failure": "bad"}])
        run = self._import(xml)
        self.assertTrue(run["accepted"])
        self.assertEqual(run["results"][0]["outcome"], "failed")

    def test_error_node_and_root_errors_rejected(self):
        """GTest XML and run-manifest import: Error node and root errors are rejected.

        @verifies TW-LLR-164
        """
        xml = make_xml_report([{"name": "E", "status": "run", "result": "completed", "error": "internal"}])
        run = self._import(xml)
        self.assertFalse(run["accepted"])
        self.assertEqual(run["summary"], None)
        xml2 = make_xml_report([{"name": "P", "status": "run", "result": "completed"}], errors=1)
        run2 = self._import(xml2)
        self.assertFalse(run2["accepted"])
        self.assertIn("TW-GTEST-REPORT-DECLARES-ERRORS", codes(run2["issues"]))

    def test_duplicate_fullname_poisons_all_duplicates(self):
        """GTest XML and run-manifest import: Duplicate fullName poisons all duplicates.

        @verifies TW-LLR-164
        """
        xml = make_xml_report([
            {"name": "Dup", "status": "run", "result": "completed"},
            {"name": "Dup", "status": "run", "result": "completed"},
            {"name": "Other", "status": "run", "result": "completed"},
        ])
        # counters are built from raw list so declared tests=3, failures=0
        run = self._import(xml)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-GTEST-DUPLICATE-RESULT", codes(run["issues"]))

    def test_root_counter_mismatches_rejected(self):
        """GTest XML and run-manifest import: Root counter mismatches are rejected.

        @verifies TW-LLR-164
        @verifies TW-LLR-165
        """
        base = [{"name": "P", "status": "run", "result": "completed"}]
        for kwargs in ({"tests": 2}, {"failures": 1}):
            with self.subTest(kwargs=kwargs):
                run = self._import(make_xml_report(base, **kwargs))
                self.assertFalse(run["accepted"])
                self.assertIn("TW-GTEST-COUNT-MISMATCH", codes(run["issues"]))

    def test_root_missing_counter_is_warning_and_missing_errors_not_accepted(self):
        """GTest XML and run-manifest import: Root missing counters are warnings; outcome errors are still rejected.

        @verifies TW-LLR-164
        """
        xml = '<testsuites><testsuite name="S"><testcase classname="S" name="P" status="run" result="completed" time="0.0"/></testsuite></testsuites>'
        run = self._import(xml, exit_code=0)
        self.assertTrue(run["accepted"])
        self.assertEqual(run["summary"]["passed"], 1)
        # Missing counters are warnings in parse_gtest_xml, but accepted must be based on no error issues.
        # Note: import_gtest_run appends these warnings, so they are retained for review.
        self.assertTrue(any(i["code"] == "TW-GTEST-ROOT-COUNT-MISSING" for i in run["issues"]))

    def test_legacy_run_without_result_passes_with_compatibility_warning(self):
        """GTest XML and run-manifest import: Legacy run without result passes with a compatibility warning.

        @verifies TW-LLR-164
        """
        xml = make_xml_report([{"name": "Legacy", "status": "run"}], failures=0)
        run = self._import(xml, exit_code=0)
        self.assertTrue(run["accepted"])
        self.assertEqual(run["results"][0]["outcome"], "passed")
        self.assertIn("legacy_run_without_result", run["results"][0]["compatibilityWarnings"])
        self.assertIn("legacy_run_without_result", run["summary"]["compatibilityWarnings"])

    def test_invalid_duration_warning_and_null_duration(self):
        """GTest XML and run-manifest import: Invalid duration is a warning and yields a null duration.

        @verifies TW-LLR-164
        """
        xml = make_xml_report([{"name": "T", "status": "run", "result": "completed", "time": "not-a-number"}], failures=0)
        run = self._import(xml, exit_code=0)
        self.assertTrue(run["accepted"])
        self.assertIsNone(run["results"][0]["durationSeconds"])
        self.assertTrue(any(i["code"] == "TW-GTEST-INVALID-DURATION" for i in run["issues"]))

    def test_raw_failure_secret_never_serialized(self):
        """GTest XML and run-manifest import: Raw failure secret never serialized.

        @verifies TW-LLR-164
        """
        secret = "SUPER_SECRET_TOKEN_12345 /Users/someone/private/path"
        xml = make_xml_report([{"name": "F", "status": "run", "result": "completed", "failure": secret}])
        run = self._import(xml)
        serialized = json.dumps(run, ensure_ascii=False)
        self.assertNotIn("SUPER_SECRET_TOKEN_12345", serialized)
        self.assertNotIn("raw-failure-body-not-retained", serialized)
        self.assertNotIn("/Users/someone/private/path", serialized)
        self.assertTrue(run["accepted"])
        self.assertEqual(run["results"][0]["failureCount"], 1)
        # digest is still a deterministic sha256 of the raw message
        expected = "sha256:" + hashlib.sha256(secret.encode("utf-8")).hexdigest()
        self.assertEqual(run["results"][0]["failureMessageDigests"], [expected])

    def test_failure_text_used_when_message_attribute_missing(self):
        """GTest XML and run-manifest import: Failure text is used when the message attribute is missing.

        @verifies TW-LLR-164
        """
        xml = '<testsuites tests="1" failures="1" disabled="0" errors="0"><testsuite name="S"><testcase classname="S" name="F" status="run" result="completed"><failure>text secret</failure></testcase></testsuite></testsuites>'
        data = xml.encode("utf-8")
        parsed = parse_gtest_xml(data)
        expected = "sha256:" + hashlib.sha256(b"text secret").hexdigest()
        self.assertEqual(parsed["results"][0]["failureMessageDigests"], [expected])
        self.assertNotIn("text secret", json.dumps(parsed))

    def test_missing_test_or_suite_name_is_error(self):
        """GTest XML and run-manifest import: Missing test or suite name is an error.

        @verifies TW-LLR-164
        """
        xml = '<testsuites tests="1" failures="0" disabled="0" errors="0"><testsuite name="S"><testcase classname="S" name="" status="run" result="completed"/></testsuite></testsuites>'
        run = self._import(xml, exit_code=0)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-GTEST-MISSING-TEST-NAME", codes(run["issues"]))

    def test_missing_testsuite_name_is_error(self):
        """GTest XML and run-manifest import: Missing testsuite name is error.

        @verifies TW-LLR-164
        """
        xml = '<testsuites tests="1" failures="0" disabled="0" errors="0"><testsuite><testcase name="P" status="run" result="completed"/></testsuite></testsuites>'
        run = self._import(xml, exit_code=0)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-GTEST-MISSING-SUITE-NAME", codes(run["issues"]))

    def test_nested_testsuite_is_error(self):
        """GTest XML and run-manifest import: Nested testsuite is error.

        @verifies TW-LLR-164
        """
        xml = '<testsuites tests="0" failures="0" disabled="0" errors="0"><testsuite name="S"><testsuite name="N"/></testsuite></testsuites>'
        run = self._import(xml, exit_code=0)
        self.assertFalse(run["accepted"])
        self.assertIn("TW-GTEST-NESTED-SUITE-UNSUPPORTED", codes(run["issues"]))


class FileLimitTests(unittest.TestCase):
    def test_read_bounded_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "x.txt"
            path.write_bytes(b"a" * 100)
            self.assertEqual(read_bounded_bytes(path, 100, "input"), b"a" * 100)
            with self.assertRaises(InputError):
                read_bounded_bytes(path, 99, "input")
            with self.assertRaises(InputError):
                read_bounded_bytes(Path(td) / "missing.txt", 100, "input")

    def test_parse_oversized_xml_rejected(self):
        """GTest XML and run-manifest import: Oversized XML is rejected by strict parsing.

        @verifies TW-LLR-164
        """
        # parse_gtest_xml enforces the 32 MiB cap before decoding; use a sparse-looking in-memory buffer.
        class FakeBytes(bytes):
            pass

        # Allocating a 32 MiB+1 blob is acceptable for this single boundary test.
        from traceweave_engine.gtest.xmlimport import MAX_XML_BYTES

        with self.assertRaises(GTestImportError):
            parse_gtest_xml(b"<" * (MAX_XML_BYTES + 1))


if __name__ == "__main__":
    unittest.main()
