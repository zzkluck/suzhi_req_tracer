#!/usr/bin/env python3
"""Stdlib unittest suite for the research prototype.

Run from repository root:
    python3 -m unittest discover -s research/gtest/tests -v
"""
from __future__ import annotations

import copy
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "prototype"))
import tw_gtest as tw  # noqa: E402

FIXTURE = ROOT / "fixtures/gtest_real/sample_tests.cpp"
REQ_FILE = ROOT / "fixtures/synthetic/requirements.json"
REQUIREMENTS = ["SSY-LLR-003", "SSY-LLR-004", "SSY-LLR-005", "SSY-LLR-006", "SSY-LLR-007", "SSY-LLR-008"]


def manifest_for(xml_bytes: bytes, *, exit_code: int = 0, **overrides) -> dict:
    man = {
        "runId": "research-unit-run",
        "repoKey": "UNIT-RESEARCH",
        "commit": "a" * 40,
        "startedAt": "2026-12-17T00:00:00Z",
        "binarySha256": "b" * 64,
        "xmlSha256": hashlib.sha256(xml_bytes).hexdigest(),
        "framework": {"name": "GoogleTest", "version": "1.18.0"},
        "compiler": "fixture compiler string",
        "exitCode": exit_code,
        "command": ["fixture_test", "--gtest_output=xml:out.xml"],
        "filter": None,
        "provenance": "unit-test-synthetic-manifest",
    }
    man.update(overrides)
    return man


def run_xml_bytes(xml_text: str, exit_code: int = 0):
    """Call importer with an in-memory XML written to a short-lived test file."""
    data = xml_text.encode("utf-8")
    with tempfile.TemporaryDirectory(prefix="tw-gtest-test-") as td:
        p = Path(td) / "report.xml"
        p.write_bytes(data)
        return tw.import_run(p, manifest_for(data, exit_code=exit_code))


LEGACY_XML = """<?xml version="1.0" encoding="UTF-8"?>
<testsuites tests="1" failures="0" errors="0" time="0.007" timestamp="2011-10-31T18:52:42" name="AllTests">
  <testsuite name="MathTest" tests="1" failures="0" errors="0" time="0.007">
    <testcase name="Addition" file="test.cpp" line="1" status="run" time="0.007" classname=""/>
  </testsuite>
</testsuites>
"""


class ScanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = tw.scan_sources(FIXTURE.parent, "ADM-RESEARCH")
        cls.by_name = {f"{t['suite']}.{t['name']}": t for t in cls.doc["tests"]}

    def test_real_fixture_inventory_and_stable_case_ids(self):
        doc = self.doc
        self.assertEqual(len(doc["tests"]), 8)
        self.assertEqual(doc["issues"], [])
        self.assertEqual(sum(1 for t in doc["tests"] if t["verifies"]), 7)
        # Stable surrogate is a function of repoKey/path/suite/name, not line number or content hash.
        self.assertEqual(self.by_name["AltitudeTest.StepWithinRange"]["caseId"], "twtc_6f360746638c0f22c4b4c6bf")
        self.assertEqual(doc["tests"][0]["sourceHash"], "sha256:" + hashlib.sha256(FIXTURE.read_bytes()).hexdigest())
        # Kind is never guessed from a test name or comment in this prototype.
        self.assertTrue(all(t["kind"] == "unspecified" for t in doc["tests"]))
        self.assertTrue(all("candidate-unapproved" in t["mappingStatus"] for t in doc["tests"]))

    def test_many_to_many_is_not_binary(self):
        self.assertEqual(self.by_name["AltitudeTest.BoundaryAndRobustness"]["requirementIds"], ["SSY-LLR-003", "SSY-LLR-004"])
        self.assertEqual(self.by_name["AlertFixture.DoesNotRaiseBelowThreshold"]["requirementIds"], ["SSY-LLR-005", "SSY-LLR-007"])
        self.assertEqual(self.by_name["AltitudeTest.BoundaryAndRobustness"]["registration"], "TEST")
        self.assertEqual(self.by_name["AlertFixture.DoesNotRaiseBelowThreshold"]["registration"], "TEST_F")
        self.assertEqual(self.by_name["ParamAltitude.ClampHonorsBoundaries"]["registration"], "TEST_P")
        # One LLR is referenced by multiple templates.
        for rid in ("SSY-LLR-003", "SSY-LLR-005", "SSY-LLR-006"):
            hit = [t for t in self.doc["tests"] if rid in t["requirementIds"]]
            self.assertGreaterEqual(len(hit), 2, rid)

    def test_test_p_template_is_parameterized_and_carries_same_links_to_all_instances(self):
        t = self.by_name["ParamAltitude.ClampHonorsBoundaries"]
        self.assertTrue(t["parameterized"])
        self.assertIsNone(t["gtestName"])
        self.assertEqual(t["requirementIds"], ["SSY-LLR-003"])
        # Both concrete instances in the real report map to the one template/one annotation set.
        report = json.loads((ROOT / "demo_output/report_basic_run.json").read_text())
        r003 = next(r for r in report["requirements"] if r["requirementId"] == "SSY-LLR-003")
        parameter_instances = [c for c in r003["cases"] if "/" in c["fullName"]]
        self.assertEqual({c["fullName"] for c in parameter_instances}, {
            "BoundaryValues/ParamAltitude.ClampHonorsBoundaries/Bound0",
            "BoundaryValues/ParamAltitude.ClampHonorsBoundaries/Bound50000",
        })
        self.assertEqual({c["templateUid"] for c in parameter_instances}, {t["uid"]})
        self.assertEqual({c["caseId"] for c in parameter_instances}, {t["caseId"]})
        self.assertTrue(all(c["outcome"] == "passed" for c in parameter_instances))

    def test_only_doc_comments_immediately_before_macro_attach(self):
        text = r'''
#include <gtest/gtest.h>
// @verifies SSY-LLR-099
TEST(Ordinary, CommentIgnored) {}
/// @verifies SSY-LLR-003 (normal altitude step)
TEST(Play, One) { const char* s = "TEST(Fake, StringIgnored) {}"; }
/**
 * \verifies SSY-LLR-004
 * @verifies SSY-LLR-005 (second requirement)
 */
TEST_F(PlayFixture, Two) { EXPECT_TRUE(true); }
/// @verifies SSY-LLR-008
// a regular comment between breaks the strict adjacent rule
TEST(Play, Three) {}
// TEST(CommentedOut, NotReal) {}
/// @verifies SSY-LLR-006
TEST_P(PlayParam, Four) {}
// TEST(CommentedOut, AlsoNotReal) {}
'''
        out_tests, issues = tw.scan_source_text(text.replace("\r\n", "\n"), "unit.cpp", "R", "0" * 64)
        self.assertEqual([f"{t['suite']}.{t['name']}" for t in out_tests], ["Ordinary.CommentIgnored", "Play.One", "PlayFixture.Two", "Play.Three", "PlayParam.Four"])
        # The ordinary-comment tag is ignored: the real test is unannotated, not linked to 099.
        self.assertEqual(out_tests[0]["requirementIds"], [])
        self.assertEqual(out_tests[1]["requirementIds"], ["SSY-LLR-003"])
        self.assertEqual(out_tests[2]["registration"], "TEST_F")
        self.assertEqual(out_tests[2]["requirementIds"], ["SSY-LLR-004", "SSY-LLR-005"])
        self.assertEqual(out_tests[3]["requirementIds"], [])
        self.assertEqual(out_tests[4]["registration"], "TEST_P")
        self.assertEqual(out_tests[4]["requirementIds"], ["SSY-LLR-006"])
        self.assertEqual([i["code"] for i in issues], ["TW-GTEST-VERIFIES-UNATTACHED"])
        self.assertEqual(issues[0]["subject"]["requirementId"], "SSY-LLR-008")
        # Ordinary // tag is ignored, not silently interpreted as a relation or as an unattached doc tag.
        self.assertNotIn("SSY-LLR-099", json.dumps(out_tests))

    def test_malformed_and_duplicate_tags_fail_closed(self):
        text = (
            "/// @verifies SSY-LLR-003, SSY-LLR-004\nTEST(S, CommaList) {}\n"
            "/// @verifies\nTEST(S, Empty) {}\n"
            "/// @verifies SSY-LLR-005 SSY-LLR-006\nTEST(S, ExtraToken) {}\n"
            "/// @verifies SSY-LLR-007\n/// @verifies SSY-LLR-007 (duplicate)\nTEST(S, Dup) {}\n"
        )
        tests, issues = tw.scan_source_text(text, "unit.cpp", "R", "1" * 64)
        by = {t["name"]: t for t in tests}
        self.assertEqual(by["CommaList"]["requirementIds"], [])
        self.assertEqual(by["Empty"]["requirementIds"], [])
        self.assertEqual(by["ExtraToken"]["requirementIds"], [])
        self.assertEqual(by["Dup"]["requirementIds"], ["SSY-LLR-007"])
        self.assertEqual(len(by["Dup"]["verifies"]), 1)
        codes = [i["code"] for i in issues]
        self.assertEqual(codes.count("TW-GTEST-VERIFIES-MALFORMED"), 3)
        self.assertEqual(codes.count("TW-GTEST-VERIFIES-DUPLICATE"), 1)
        self.assertFalse(any(i["severity"] == "error" and i["code"] == "TW-GTEST-VERIFIES-DUPLICATE" for i in issues))

    def test_duplicate_template_in_same_scan_is_flagged_not_merged(self):
        with tempfile.TemporaryDirectory(prefix="tw-gtest-test-") as td:
            p = Path(td)
            (p / "a_test.cpp").write_text("/// @verifies R-1\nTEST(Dup, Same) {}\n", encoding="utf-8")
            (p / "b_test.cpp").write_text("/// @verifies R-2\nTEST(Dup, Same) {}\n", encoding="utf-8")
            doc = tw.scan_sources(p, "R")
        self.assertEqual(len(doc["tests"]), 2)
        self.assertIn("TW-GTEST-DUPLICATE-TEMPLATE", [i["code"] for i in doc["issues"]])
        self.assertNotEqual(doc["tests"][0]["uid"], doc["tests"][1]["uid"])


class ImporterRealOutputTests(unittest.TestCase):
    def test_actual_basic_run_outcome_matrix(self):
        path = ROOT / "demo_output/run_basic_run.json"
        if not path.exists():  # generated by commands documented in README; build on demand
            man = json.loads((ROOT / "fixtures/manifests/basic_run.manifest.json").read_text())
            doc = tw.import_run(ROOT / "real_output/basic_run.xml", man)
        else:
            doc = json.loads(path.read_text())
        self.assertTrue(doc["integrity"]["accepted"])
        self.assertEqual(doc["issues"], [])
        got = {r["fullName"]: r["outcome"] for r in doc["results"]}
        self.assertEqual(got, {
            "AltitudeTest.StepWithinRange": "passed",
            "AltitudeTest.BoundaryAndRobustness": "passed",
            "AlertTest.RaisesAtThreshold": "failed",  # result="completed" but has <failure> child
            "AlertTest.SkippedCase": "skipped",       # status="run" result="skipped"
            "AlertTest.DISABLED_DisabledCase": "disabled",  # notrun / suppressed
            "AlertFixture.DoesNotRaiseBelowThreshold": "passed",
            "UnannotatedTest.PassesButHasNoVerificationAnnotation": "passed",
            "BoundaryValues/ParamAltitude.ClampHonorsBoundaries/Bound0": "passed",
            "BoundaryValues/ParamAltitude.ClampHonorsBoundaries/Bound50000": "passed",
        })
        c = doc["summary"]["outcomeCounts"]
        self.assertEqual(c, {"passed": 6, "failed": 1, "skipped": 1, "disabled": 1, "notrun": 0, "error": 0})
        self.assertEqual(doc["summary"]["executedNonSkipped"], 7)
        self.assertEqual(doc["summary"]["declaredCounts"]["tests"], 9)  # includes disabled entry
        self.assertEqual(doc["run"]["exitCode"], 1)
        self.assertEqual(doc["run"]["outputRef"], doc["run"]["xmlSha256"])
        # Raw assertion content is not copied into the normalised result.
        serial = json.dumps(doc["results"])
        self.assertNotIn("Expected equality", serial)
        self.assertNotIn("ClampAltitude(52000)", serial)
        failed = next(r for r in doc["results"] if r["fullName"] == "AlertTest.RaisesAtThreshold")
        self.assertEqual(failed["failureCount"], 1)
        self.assertRegex(failed["failureMessageDigests"][0], r"^sha256:[0-9a-f]{64}$")

    def test_real_variant_runs_show_actual_gtest_semantics(self):
        for stem, rc in (("disabled_enabled_run", 1), ("filtered_run", 0), ("repeat_run", 0)):
            with self.subTest(stem=stem):
                man = json.loads((ROOT / f"fixtures/manifests/{stem}.manifest.json").read_text())
                doc = tw.import_run(ROOT / f"real_output/{stem}.xml", man)
                self.assertTrue(doc["integrity"]["accepted"])
                self.assertEqual(doc["issues"], [])
                self.assertEqual(doc["run"]["exitCode"], rc)
                if stem == "disabled_enabled_run":
                    outcomes = {r["fullName"]: r["outcome"] for r in doc["results"]}
                    self.assertEqual(outcomes["AlertTest.DISABLED_DisabledCase"], "passed")
                    self.assertEqual(doc["summary"]["outcomeCounts"]["passed"], 7)
                    # GTest still declares disabled="1" in XML even though the case ran.
                    self.assertEqual(doc["summary"]["declaredCounts"]["disabled"], 1)
                elif stem == "filtered_run":
                    self.assertEqual(len(doc["results"]), 2)
                    self.assertTrue(all(r["outcome"] == "passed" for r in doc["results"]))
                else:
                    # Real CLI console shows two iterations, but XML contains one testcase entry.
                    console = (ROOT / "real_output/repeat_run.stdout.txt").read_text()
                    self.assertEqual(console.count("Repeating all tests"), 2)
                    self.assertEqual(len(doc["results"]), 1)
                    self.assertEqual(doc["summary"]["declaredCounts"]["tests"], 1)


class ImporterEdgeTests(unittest.TestCase):
    def test_filter_summary_must_agree_with_recorded_command(self):
        data = (ROOT / "real_output/repeat_run.xml").read_bytes()
        man = json.loads((ROOT / "fixtures/manifests/repeat_run.manifest.json").read_text())
        self.assertEqual(man["filter"], "AltitudeTest.StepWithinRange")
        with tempfile.TemporaryDirectory(prefix="tw-gtest-test-") as td:
            p = Path(td) / "x.xml"
            p.write_bytes(data)
            # The original fixture bug: command filtered one test while the
            # manifest summary claimed filter=null; this must not be accepted.
            out = tw.import_run(p, {**man, "filter": None})
            self.assertFalse(out["integrity"]["accepted"])
            self.assertEqual(out["results"], [])
            self.assertIn("TW-RUN-FILTER-MISMATCH", [i["code"] for i in out["issues"]])
            # Neither may a manifest invent a filter that the argv never had.
            out2 = tw.import_run(p, {**man, "command": [".build/sample_tests"]})
            self.assertFalse(out2["integrity"]["accepted"])
            self.assertIn("TW-RUN-FILTER-MISMATCH", [i["code"] for i in out2["issues"]])
            # The two-token form is understood and compared the same way.
            out3 = tw.import_run(p, {**man, "command": [".build/sample_tests", "--gtest_filter", "AltitudeTest.StepWithinRange"]})
            self.assertTrue(out3["integrity"]["accepted"])
            out4 = tw.import_run(p, {**man, "command": [".build/sample_tests", "--gtest_filter"]})
            self.assertFalse(out4["integrity"]["accepted"])
            self.assertIn("TW-RUN-FILTER-COMMAND-CONFLICT", [i["code"] for i in out4["issues"]])

    def test_hash_mismatch_rejected(self):
        data = (ROOT / "real_output/basic_run.xml").read_bytes()
        man = json.loads((ROOT / "fixtures/manifests/basic_run.manifest.json").read_text())
        with tempfile.TemporaryDirectory(prefix="tw-gtest-test-") as td:
            p = Path(td) / "x.xml"
            p.write_bytes(data)
            out = tw.import_run(p, {**man, "xmlSha256": "0" * 64})
        self.assertFalse(out["integrity"]["accepted"])
        self.assertEqual(out["results"], [])
        self.assertIn("TW-RUN-XML-HASH-MISMATCH", [i["code"] for i in out["issues"]])

    def test_exit_zero_with_failed_xml_is_contradiction(self):
        data = (ROOT / "real_output/basic_run.xml").read_bytes()
        man = json.loads((ROOT / "fixtures/manifests/basic_run.manifest.json").read_text())
        with tempfile.TemporaryDirectory(prefix="tw-gtest-test-") as td:
            p = Path(td) / "x.xml"
            p.write_bytes(data)
            out = tw.import_run(p, {**man, "exitCode": 0})
        self.assertFalse(out["integrity"]["accepted"])
        self.assertIn("TW-GTEST-EXIT0-WITH-BAD-OUTCOMES", [i["code"] for i in out["issues"]])

    def test_manifest_requires_identity_and_timezone(self):
        data = (ROOT / "real_output/basic_run.xml").read_bytes()
        bad = manifest_for(data, commit="abc123", startedAt="2026-12-17T00:00:00", binarySha256="xyz", framework={"name": "QtTest", "version": "1"})
        with tempfile.TemporaryDirectory(prefix="tw-gtest-test-") as td:
            p = Path(td) / "x.xml"
            p.write_bytes(data)
            out = tw.import_run(p, bad)
        self.assertFalse(out["integrity"]["accepted"])
        codes = {i["code"] for i in out["issues"]}
        self.assertTrue({"TW-RUN-COMMIT-FORMAT", "TW-RUN-TIME-NO-TZ", "TW-RUN-HASH-FORMAT", "TW-RUN-FRAMEWORK"} <= codes)

    def test_legacy_xml_without_result_is_accepted_only_with_marking(self):
        out = run_xml_bytes(LEGACY_XML)
        self.assertTrue(out["integrity"]["accepted"])
        self.assertEqual(out["results"][0]["fullName"], "MathTest.Addition")
        self.assertEqual(out["results"][0]["outcome"], "passed")
        self.assertEqual(out["results"][0]["compatibility"], ["classname_filled_from_testsuite", "legacy_run_without_result"])
        self.assertIn("legacy_run_without_result", out["summary"]["compatibilityWarnings"])
        self.assertIn("TW-GTEST-ROOT-COUNT-MISSING", [i["code"] for i in out["issues"]])  # root skipped/disabled counters absent in legacy form

    def test_missing_status_is_error_not_pass(self):
        xml = '<testsuites tests="1"><testsuite name="S"><testcase name="T" result="completed" classname="S"/></testsuite></testsuites>'
        parsed = tw.parse_gtest_xml(xml.encode())
        self.assertEqual(parsed["results"][0]["outcome"], "error")
        self.assertIn("TW-GTEST-MISSING-STATUS", [i["code"] for i in parsed["issues"]])
        out = run_xml_bytes(xml)
        self.assertFalse(out["integrity"]["accepted"])  # error issue poisons evidence
        self.assertEqual(out["results"], [])

    def test_unknown_result_and_inconsistent_shape_are_error(self):
        for result in ("aborted", "suppressed"):
            xml = f'<testsuites tests="1"><testsuite name="S"><testcase name="T" status="run" result="{result}" classname="S"/></testsuite></testsuites>'
            parsed = tw.parse_gtest_xml(xml.encode())
            self.assertEqual(parsed["results"][0]["outcome"], "error", result)
            self.assertIn("TW-GTEST-UNKNOWN-RESULT", [i["code"] for i in parsed["issues"]])

    def test_duplicate_fullnames_are_poisoned(self):
        xml = ('<testsuites tests="2" failures="1" disabled="0" errors="0"><testsuite name="S">'
               '<testcase name="T" status="run" result="completed" classname="S"/>'
               '<testcase name="T" status="run" result="completed" classname="S"><failure message="x"/></testcase>'
               '</testsuite></testsuites>')
        parsed = tw.parse_gtest_xml(xml.encode())
        self.assertEqual([r["outcome"] for r in parsed["results"]], ["error", "error"])
        self.assertIn("TW-GTEST-DUPLICATE-RESULT", [i["code"] for i in parsed["issues"]])
        self.assertIn("TW-GTEST-COUNT-MISMATCH", [i["code"] for i in parsed["issues"]])  # declared failures=1 vs parsed failed=0

    def test_doctype_entity_and_broken_xml_rejected(self):
        malicious = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><testsuites tests="1"><testsuite name="S"><testcase name="T" status="run" result="completed" classname="S"/></testsuite></testsuites>'
        with self.assertRaises(tw.GTestImportError):
            tw.parse_gtest_xml(malicious.encode())
        with self.assertRaises(tw.GTestImportError):
            tw.parse_gtest_xml(b"<testsuites><testsuite>")
        with self.assertRaises(tw.GTestImportError):
            tw.parse_gtest_xml(b"<other/>")
        data = malicious.encode()
        with tempfile.TemporaryDirectory(prefix="tw-gtest-test-") as td:
            p = Path(td) / "x.xml"
            p.write_bytes(data)
            out = tw.import_run(p, manifest_for(data))
        self.assertFalse(out["integrity"]["accepted"])
        self.assertEqual(out["results"], [])
        self.assertIn("TW-GTEST-XML-REJECTED", [i["code"] for i in out["issues"]])

    def test_missing_root_counts_warns_not_silently_fills(self):
        xml = '<testsuites><testsuite name="S"><testcase name="T" status="run" result="completed" classname="S"/></testsuite></testsuites>'
        parsed = tw.parse_gtest_xml(xml.encode())
        self.assertEqual(parsed["results"][0]["outcome"], "passed")
        self.assertEqual(sum(1 for i in parsed["issues"] if i["code"] == "TW-GTEST-ROOT-COUNT-MISSING"), 4)
        self.assertTrue(all(i["severity"] == "warning" for i in parsed["issues"]))

    def test_registry_parser_and_duplicate(self):
        reg = tw.parse_gtest_list_tests((ROOT / "real_output/registered_tests.txt").read_text())
        self.assertEqual(len(reg["entries"]), 9)
        self.assertEqual(reg["issues"], [])
        dup = "S.\n  T\n  T\n"
        self.assertIn("TW-TEST-REGISTRY-DUPLICATE", [i["code"] for i in tw.parse_gtest_list_tests(dup)["issues"]])


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tests_doc = json.loads((ROOT / "demo_output/tests.json").read_text())
        cls.basic = json.loads((ROOT / "demo_output/run_basic_run.json").read_text())
        cls.filtered = json.loads((ROOT / "demo_output/run_filtered_run.json").read_text())
        cls.registered = (ROOT / "real_output/registered_tests.txt").read_text()
        cls.by_req = {}

    def report(self, run=None, tests=None):
        return tw.build_report(tests or self.tests_doc, run or self.basic, REQUIREMENTS, self.registered)

    def test_basic_report_states_not_binary(self):
        rep = self.report()
        self.assertTrue(rep["accepted"])
        states = {r["requirementId"]: r["executionState"] for r in rep["requirements"]}
        self.assertEqual(states, {
            "SSY-LLR-003": "all_passed", "SSY-LLR-004": "all_passed",
            "SSY-LLR-005": "failed", "SSY-LLR-006": "incomplete",
            "SSY-LLR-007": "all_passed", "SSY-LLR-008": "no_tests",
        })
        by = {r["requirementId"]: r for r in rep["requirements"]}
        self.assertEqual(by["SSY-LLR-003"]["expectedCount"], 4)  # TEST + TEST + two TEST_P instances
        self.assertEqual(by["SSY-LLR-005"]["expectedCount"], 2)
        self.assertEqual([c["outcome"] for c in by["SSY-LLR-005"]["cases"]], ["failed", "passed"])
        self.assertEqual([c["outcome"] for c in by["SSY-LLR-006"]["cases"]], ["skipped", "disabled"])
        self.assertEqual(rep["unmappedTestCases"], [{
            "fullName": "UnannotatedTest.PassesButHasNoVerificationAnnotation", "caseId": self.tests_doc["tests"][-1]["caseId"],
            "file": "sample_tests.cpp", "line": 76, "outcome": "passed",
        }])
        self.assertEqual([i["code"] for i in rep["issues"]], ["TW-TEST-UNMAPPED"])
        self.assertEqual(rep["metrics"]["requirementExecutionStates"], {"no_tests": 1, "failed": 1, "error": 0, "incomplete": 1, "notrun": 0, "all_passed": 3})
        self.assertNotIn("verified", json.dumps(rep).lower())

    def test_filtered_real_run_does_not_make_absent_tests_passed(self):
        rep = self.report(run=self.filtered)
        self.assertTrue(rep["accepted"])
        by = {r["requirementId"]: r for r in rep["requirements"]}
        self.assertEqual(by["SSY-LLR-003"]["executionState"], "incomplete")
        self.assertEqual({c["fullName"]: c["outcome"] for c in by["SSY-LLR-003"]["cases"]}, {
            "AltitudeTest.StepWithinRange": "passed",
            "AltitudeTest.BoundaryAndRobustness": "passed",
            "BoundaryValues/ParamAltitude.ClampHonorsBoundaries/Bound0": "notrun",
            "BoundaryValues/ParamAltitude.ClampHonorsBoundaries/Bound50000": "notrun",
        })
        self.assertEqual(by["SSY-LLR-004"]["executionState"], "all_passed")
        for rid in ("SSY-LLR-005", "SSY-LLR-006", "SSY-LLR-007"):
            self.assertEqual(by[rid]["executionState"], "notrun", rid)
        self.assertFalse(any(c["observedInXml"] for c in by["SSY-LLR-005"]["cases"]))
        self.assertEqual(by["SSY-LLR-008"]["executionState"], "no_tests")

    def test_repeat_real_xml_has_one_entry_but_expected_set_is_still_registry(self):
        run = json.loads((ROOT / "demo_output/run_repeat_run.json").read_text())
        rep = self.report(run=run)
        by = {r["requirementId"]: r for r in rep["requirements"]}
        # Only one selected test ran (twice). The registry still expects all 9; no false completeness.
        self.assertEqual(by["SSY-LLR-003"]["executionState"], "incomplete")
        self.assertEqual(by["SSY-LLR-007"]["executionState"], "notrun")
        self.assertEqual(by["SSY-LLR-008"]["executionState"], "no_tests")
        self.assertEqual(rep["metrics"]["registeredInstances"], 9)

    def test_unknown_llr_is_orphan_not_counted(self):
        tests = copy.deepcopy(self.tests_doc)
        target = next(t for t in tests["tests"] if t["name"] == "StepWithinRange")
        target["requirementIds"] = ["SSY-LLR-999"]
        target["verifies"] = [{"requirementId": "SSY-LLR-999", "line": 16, "raw": "@verifies SSY-LLR-999"}]
        rep = self.report(tests=tests)
        self.assertEqual(rep["orphanVerificationLinks"][0]["requirementId"], "SSY-LLR-999")
        self.assertEqual(rep["orphanVerificationLinks"][0]["caseId"], target["caseId"])
        self.assertEqual([i["code"] for i in rep["issues"] if i["severity"] == "error"], ["TW-TEST-VERIFIES-UNKNOWN-REQUIREMENT"])
        self.assertFalse(rep["accepted"])
        self.assertNotIn("SSY-LLR-999", {r["requirementId"] for r in rep["requirements"]})

    def test_rejected_run_generates_no_requirement_state(self):
        bad = copy.deepcopy(self.basic)
        bad["integrity"]["accepted"] = False
        rep = self.report(run=bad)
        self.assertFalse(rep["accepted"])
        self.assertEqual(rep["requirements"], [])
        self.assertIn("TW-GTEST-RUN-NOT-ACCEPTED", [i["code"] for i in rep["issues"]])

    def test_registered_instance_with_no_source_template_is_flagged(self):
        reg = self.registered + "GhostSuite.\n  GhostCase\n"
        rep = tw.build_report(self.tests_doc, self.basic, REQUIREMENTS, reg)
        self.assertIn("TW-GTEST-REGISTERED-WITHOUT-SOURCE", [i["code"] for i in rep["issues"]])
        self.assertFalse(rep["accepted"])
        self.assertIn("GhostSuite.GhostCase", {u["fullName"] for u in rep["unmappedTestCases"]})

    def test_unregistered_result_in_xml_is_flagged(self):
        reg = "AltitudeTest.\n  StepWithinRange\n"
        rep = tw.build_report(self.tests_doc, self.basic, REQUIREMENTS, reg)
        self.assertIn("TW-GTEST-RESULT-NOT-REGISTERED", [i["code"] for i in rep["issues"]])
        self.assertFalse(rep["accepted"])

    def test_only_skipped_or_disabled_is_incomplete_never_all_passed(self):
        # Real AlertTest.SkippedCase and DISABLED_DisabledCase both map to LLR-006.
        rep = self.report()
        by = {r["requirementId"]: r for r in rep["requirements"]}
        self.assertEqual(by["SSY-LLR-006"]["executionState"], "incomplete")
        # A real passing case (DoesNotRaiseBelowThreshold) also verifies LLR-007, so 007 is all_passed
        # while its sibling test for LLR-005 failed. Binary per-test result does not decide a whole LLR.
        self.assertEqual(by["SSY-LLR-007"]["executionState"], "all_passed")
        self.assertEqual(by["SSY-LLR-005"]["executionState"], "failed")


class CliGateTests(unittest.TestCase):
    def test_scan_exit_code_is_nonzero_on_error_issues_only(self):
        with tempfile.TemporaryDirectory(prefix="tw-gtest-test-") as td:
            bad = Path(td) / "bad.cpp"
            bad.write_text("/// @verifies R-1, R-2\nTEST(S, T) {}\n", encoding="utf-8")
            out = Path(td) / "out.json"
            with contextlib.redirect_stderr(io.StringIO()):
                rc_bad = tw.main(["scan", "--source-root", td, "--repo-key", "R", "--out", str(out)])
            self.assertEqual(rc_bad, 1)
            self.assertIn("TW-GTEST-VERIFIES-MALFORMED", out.read_text(encoding="utf-8"))
            with contextlib.redirect_stderr(io.StringIO()):
                rc_good = tw.main(["scan", "--source-root", str(FIXTURE.parent), "--repo-key", "ADM-RESEARCH", "--out", str(out)])
            self.assertEqual(rc_good, 0)


if __name__ == "__main__":
    unittest.main()
