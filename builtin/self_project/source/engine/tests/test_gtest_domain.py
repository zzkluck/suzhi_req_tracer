"""Reconciliation, template/instance mapping, projection and verify tests for the GTest domain."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from support_gtest import (
    COMMIT,
    DEMO_INPUT,
    DEMO_WORKSPACE,
    PRIMARY_BASIC,
    PRIMARY_DISABLED,
    PRIMARY_FILTERED,
    PRIMARY_REPEAT,
    RUN_NAMES,
    base_config,
    build_base,
    build_demo_model,
    demo_run_specs,
    import_real_run,
    load_demo_manifest,
    prepare_workspace,
    spec,
    write_json,
)

from traceweave_engine.builder import build_model
from traceweave_engine.errors import ConfigError
from traceweave_engine.gtest.domain import build_gtest_model, compute_projection
from traceweave_engine.gtest.report import build_gtest_markdown
from traceweave_engine.verify import verify_model

STATES_BASIC = {
    "SSY-LLR-003": "all_passed",
    "SSY-LLR-004": "all_passed",
    "SSY-LLR-005": "failed",
    "SSY-LLR-006": "incomplete",
    "SSY-LLR-007": "all_passed",
    "SSY-LLR-008": "no_tests",
}


def state_map(model):
    return {state["requirementId"]: state["executionState"] for state in model["tests"]["requirementStates"]}


def state(model, rid):
    return next(s for s in model["tests"]["requirementStates"] if s["requirementId"] == rid)


def codes(issues):
    return [item["code"] for item in issues]


class RealRunProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name)
        cls.model = build_demo_model(cls.root / "basic", primary=PRIMARY_BASIC)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_basic_run_projection_matches_05_states(self):
        """GTest template/instance reconciliation and projection: Basic run projection matches the five expected states.

        @verifies TW-LLR-166
        @verifies TW-LLR-167
        """
        self.assertEqual(state_map(self.model), STATES_BASIC)
        projection = self.model["tests"]["projection"]
        self.assertEqual(projection["status"], "available")
        self.assertEqual(projection["selectedRunId"], PRIMARY_BASIC)
        self.assertEqual(projection["selectionRule"], "explicit-primary-run")
        self.assertEqual(projection["freshness"], "current")
        self.assertIn("not verification", projection["meaning"])

    def test_expected_counts_and_case_outcomes(self):
        """GTest template/instance reconciliation and projection: Expected counts and case outcomes.

        @verifies TW-LLR-166
        @verifies TW-LLR-167
        """
        expected_counts = {"SSY-LLR-003": 4, "SSY-LLR-004": 1, "SSY-LLR-005": 2, "SSY-LLR-006": 2, "SSY-LLR-007": 1, "SSY-LLR-008": 0}
        self.assertEqual({s["requirementId"]: s["expectedCount"] for s in self.model["tests"]["requirementStates"]}, expected_counts)
        outcomes_003 = {case["outcome"] for case in state(self.model, "SSY-LLR-003")["cases"]}
        self.assertEqual(outcomes_003, {"passed"})
        self.assertEqual(len(state(self.model, "SSY-LLR-003")["cases"]), 4)
        cases_005 = {case["fullName"]: case["outcome"] for case in state(self.model, "SSY-LLR-005")["cases"]}
        self.assertEqual(cases_005, {"AlertTest.RaisesAtThreshold": "failed", "AlertFixture.DoesNotRaiseBelowThreshold": "passed"})
        cases_006 = {case["fullName"]: case["outcome"] for case in state(self.model, "SSY-LLR-006")["cases"]}
        self.assertEqual(cases_006, {"AlertTest.SkippedCase": "skipped", "AlertTest.DISABLED_DisabledCase": "disabled"})
        self.assertTrue(all(case["observedInXml"] is True for case in state(self.model, "SSY-LLR-003")["cases"]))
        self.assertEqual(state(self.model, "SSY-LLR-008")["cases"], [])
        self.assertEqual(state(self.model, "SSY-LLR-008")["linkedTemplateKeys"], [])

    def test_linked_templates_and_cases_cover_test_p_instances(self):
        """GTest template/instance reconciliation and projection: Linked templates and cases cover TEST_P instances.

        @verifies TW-LLR-163
        @verifies TW-LLR-166
        """
        state_003 = state(self.model, "SSY-LLR-003")
        self.assertEqual(len(state_003["linkedTemplateKeys"]), 3)
        test_p = next(t for t in self.model["tests"]["sourceTemplates"] if t["registration"] == "TEST_P")
        param_cases = [c for c in state_003["cases"] if c["templateKey"] == test_p["templateKey"]]
        self.assertEqual(sorted(c["fullName"] for c in param_cases), [
            "BoundaryValues/ParamAltitude.ClampHonorsBoundaries/Bound0",
            "BoundaryValues/ParamAltitude.ClampHonorsBoundaries/Bound50000",
        ])

    def test_test_cases_registry_join_fields(self):
        """GTest template/instance reconciliation and projection: Test cases registry join fields.

        @verifies TW-LLR-163
        """
        cases = self.model["testCases"]
        self.assertEqual(len(cases), 9)
        self.assertEqual(cases, sorted(cases, key=lambda c: (c["binarySha256"], c["fullName"])))
        self.assertEqual(len({(c["binarySha256"], c["fullName"]) for c in cases}), 9)
        test_p = next(t for t in self.model["tests"]["sourceTemplates"] if t["registration"] == "TEST_P")
        param = [c for c in cases if c["suite"] == "BoundaryValues/ParamAltitude"]
        self.assertEqual(len(param), 2)
        for case in param:
            self.assertEqual(case["templateKey"], test_p["templateKey"])
            self.assertEqual(case["registration"], "TEST_P")
            self.assertEqual(case["binarySha256"], "sha256:4ce2ddfc3b0f9986da462e9aaf7a1ef5e1c4faeef2a69d7cc2ce121691bf233b")
            self.assertTrue(case["fullName"] == f"{case['suite']}.{case['name']}")
        self.assertEqual(sorted(c["valueParam"] for c in param), ["0", "50000"])
        step = next(c for c in cases if c["fullName"] == "AltitudeTest.StepWithinRange")
        self.assertEqual(step["templateKey"], next(t["templateKey"] for t in self.model["tests"]["sourceTemplates"] if t["gtestName"] == "AltitudeTest.StepWithinRange"))
        self.assertIsNone(step["valueParam"])
        self.assertIsNone(step["listComment"])
        self.assertIn("GetParam() = 0", next(c for c in cases if c["fullName"] == "BoundaryValues/ParamAltitude.ClampHonorsBoundaries/Bound0")["listComment"])

    def test_registered_instances_are_not_duplicated_by_multiple_runs_of_same_binary(self):
        """GTest template/instance reconciliation and projection: Registered instances are not duplicated by multiple runs of same binary.

        @verifies TW-LLR-163
        @verifies TW-LLR-166
        """
        self.assertEqual(len(self.model["testRuns"]), 4)
        self.assertEqual(len(self.model["testCases"]), 9)

    def test_stats_tests_exact(self):
        """GTest template/instance reconciliation and projection: stats.tests matches the exact expected summary.

        @verifies TW-LLR-168
        """
        expected = {
            "collectionStatus": "complete",
            "templates": 8,
            "annotatedTemplates": 7,
            "unmappedTemplates": 1,
            "registeredInstances": 9,
            "mappedInstances": 9,
            "runs": 4,
            "acceptedRuns": 4,
            "rejectedRuns": 0,
            "orphanVerificationLinks": 0,
            "requirementStates": {"all_passed": 3, "failed": 1, "error": 0, "incomplete": 1, "notrun": 0, "no_tests": 1, "stale": 0},
            "issues": 1,
        }
        self.assertEqual(self.model["stats"]["tests"], expected)
        self.assertEqual(list(self.model["stats"].keys())[:8], ["requirements", "covered", "gaps", "coveragePct", "validLocations", "orphanReferences", "totalAnnotations", "issues"])
        self.assertEqual(list(self.model["stats"]), ["requirements", "covered", "gaps", "coveragePct", "validLocations", "orphanReferences", "totalAnnotations", "issues", "tests"])

    def test_v1_implementation_statistics_and_arrays_are_unchanged(self):
        """GTest template/instance reconciliation and projection: v1 implementation statistics and arrays are unchanged.

        @verifies TW-LLR-168
        """
        base = build_base(prepare_workspace(self.root / "basic-base"), demo=True)
        augmented = self.model
        for key in ("requirements", "codeLocations", "issues", "gaps", "orphans", "sources"):
            self.assertEqual(augmented[key], base[key], key)
        for key in ("requirements", "covered", "gaps", "coveragePct", "validLocations", "orphanReferences", "totalAnnotations", "issues"):
            self.assertEqual(augmented["stats"][key], base["stats"][key], key)
        self.assertEqual(base["stats"]["covered"], 3)
        self.assertEqual(base["stats"]["gaps"], 3)
        self.assertEqual(base["stats"]["coveragePct"], 50.0)
        # Adding the test domain must not add entries to the v1 issue/gap/orphan arrays.
        self.assertEqual(augmented["stats"]["issues"], 0)
        self.assertEqual(augmented["gaps"], base["gaps"])
        self.assertEqual(augmented["orphans"], base["orphans"])

    def test_tests_issue_is_only_unmapped_warning_for_demo(self):
        """GTest template/instance reconciliation and projection: Test-domain issue is only an unmapped warning for the demo.

        @verifies TW-LLR-166
        """
        issues = self.model["tests"]["issues"]
        self.assertEqual([(i["code"], i["severity"]) for i in issues], [("TW-TEST-UNMAPPED", "warning")])
        self.assertEqual(issues[0]["subject"]["test"], "UnannotatedTest.PassesButHasNoVerificationAnnotation")
        self.assertEqual(self.model["tests"]["unmappedTemplates"], [
            {"templateKey": next(t["templateKey"] for t in self.model["tests"]["sourceTemplates"] if t["gtestName"] == "UnannotatedTest.PassesButHasNoVerificationAnnotation"), "reason": "no_verifies_annotation"}
        ])

    def test_test_runs_summary_and_repeat_warning(self):
        """GTest template/instance reconciliation and projection: Test runs summary and repeat warning.

        @verifies TW-LLR-165
        """
        runs = {run["runId"]: run for run in self.model["testRuns"]}
        self.assertEqual(runs[PRIMARY_BASIC]["summary"]["passed"], 6)
        self.assertEqual(runs[PRIMARY_FILTERED]["filter"], "AltitudeTest.*")
        self.assertEqual(runs[PRIMARY_FILTERED]["summary"]["passed"], 2)
        self.assertEqual(runs[PRIMARY_REPEAT]["repeat"], 2)
        self.assertEqual(runs[PRIMARY_REPEAT]["summary"]["passed"], 1)
        self.assertEqual(codes(runs[PRIMARY_REPEAT]["issues"]), ["TW-RUN-REPEAT-GT1"])
        self.assertEqual(runs[PRIMARY_DISABLED]["summary"]["passed"], 7)
        self.assertEqual(runs[PRIMARY_DISABLED]["summary"]["disabled"], 0)
        self.assertEqual(self.model["testRuns"], sorted(self.model["testRuns"], key=lambda r: (r["startedAt"], r["runId"])))

    def test_model_is_byte_reproducible(self):
        again = build_demo_model(self.root / "again", primary=PRIMARY_BASIC)
        self.assertEqual(again, self.model)
        self.assertEqual(json.dumps(again, ensure_ascii=False, indent=2), json.dumps(self.model, ensure_ascii=False, indent=2))

    def test_real_imports_freshness_and_source_snapshot(self):
        """GTest template/instance reconciliation and projection: Real imports record freshness and the source snapshot.

        @verifies TW-LLR-165
        @verifies TW-LLR-166
        """
        basic = import_real_run("basic_run")
        self.assertEqual(basic["binding"]["freshness"], "current")
        self.assertTrue(all(run["accepted"] for run in self.model["testRuns"]))
        self.assertTrue(all(run["binding"]["freshness"] == "current" for run in self.model["testRuns"]))
        self.assertTrue(all(run["binding"]["sourceSnapshotId"] == "test-snapshot" for run in self.model["testRuns"]))


class OtherRunProjectionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_filtered_run_cannot_count_missing_tests_as_passed(self):
        """GTest template/instance reconciliation and projection: Filtered run cannot count missing tests as passed.

        @verifies TW-LLR-166
        @verifies TW-LLR-167
        """
        model = build_demo_model(self.root / "filtered", primary=PRIMARY_FILTERED)
        self.assertEqual(state_map(model), {
            "SSY-LLR-003": "incomplete", "SSY-LLR-004": "all_passed", "SSY-LLR-005": "notrun",
            "SSY-LLR-006": "notrun", "SSY-LLR-007": "notrun", "SSY-LLR-008": "no_tests",
        })
        s003 = state(model, "SSY-LLR-003")
        outcomes = [c["outcome"] for c in s003["cases"]]
        self.assertEqual(outcomes.count("passed"), 2)
        self.assertEqual(outcomes.count("notrun"), 2)
        self.assertTrue(all(c["observedInXml"] is False for c in s003["cases"] if c["outcome"] == "notrun"))
        self.assertEqual(state(model, "SSY-LLR-005")["expectedCount"], 2)
        self.assertTrue(all(c["observedInXml"] is False for c in state(model, "SSY-LLR-005")["cases"]))
        self.assertEqual(model["tests"]["projection"]["selectedRunId"], PRIMARY_FILTERED)

    def test_repeat_run_single_xml_entry_is_not_two_passes(self):
        """GTest template/instance reconciliation and projection: Repeat run single XML entry is not two passes.

        @verifies TW-LLR-166
        @verifies TW-LLR-167
        """
        model = build_demo_model(self.root / "repeat", primary=PRIMARY_REPEAT)
        self.assertEqual(state_map(model), {
            "SSY-LLR-003": "incomplete", "SSY-LLR-004": "notrun", "SSY-LLR-005": "notrun",
            "SSY-LLR-006": "notrun", "SSY-LLR-007": "notrun", "SSY-LLR-008": "no_tests",
        })
        cases = {c["fullName"]: c["outcome"] for c in state(model, "SSY-LLR-003")["cases"]}
        self.assertEqual(cases["AltitudeTest.StepWithinRange"], "passed")
        self.assertEqual(sum(1 for value in cases.values() if value == "passed"), 1)
        self.assertEqual(sum(1 for value in cases.values() if value == "notrun"), 3)
        run = next(r for r in model["testRuns"] if r["runId"] == PRIMARY_REPEAT)
        self.assertEqual(run["repeat"], 2)
        self.assertEqual(len(run["results"]), 1)
        self.assertEqual(run["summary"]["passed"], 1)

    def test_disabled_enabled_run_makes_disabled_case_actually_passed(self):
        """GTest template/instance reconciliation and projection: Disabled-enabled run makes the disabled case actually passed.

        @verifies TW-LLR-167
        """
        model = build_demo_model(self.root / "disabled", primary=PRIMARY_DISABLED)
        self.assertEqual(state_map(model), {
            "SSY-LLR-003": "all_passed", "SSY-LLR-004": "all_passed", "SSY-LLR-005": "failed",
            "SSY-LLR-006": "incomplete", "SSY-LLR-007": "all_passed", "SSY-LLR-008": "no_tests",
        })
        outcomes = {c["fullName"]: c["outcome"] for c in state(model, "SSY-LLR-006")["cases"]}
        self.assertEqual(outcomes, {"AlertTest.SkippedCase": "skipped", "AlertTest.DISABLED_DisabledCase": "passed"})
        run = next(r for r in model["testRuns"] if r["runId"] == PRIMARY_DISABLED)
        self.assertEqual(run["summary"]["disabled"], 0)
        self.assertEqual(run["summary"]["passed"], 7)

    def test_default_selection_is_latest_accepted_run(self):
        """GTest template/instance reconciliation and projection: Default selection is latest accepted run.

        @verifies TW-LLR-166
        """
        model = build_demo_model(self.root / "latest", primary=None)
        projection = model["tests"]["projection"]
        self.assertEqual(projection["selectedRunId"], PRIMARY_REPEAT)
        self.assertEqual(projection["selectionRule"], "latest-startedAt-among-accepted")
        self.assertEqual(state_map(model)["SSY-LLR-004"], "notrun")

    def test_stale_commit_marks_states_stale_but_no_tests_stays_no_tests(self):
        """GTest template/instance reconciliation and projection: Stale commit marks states stale but no tests stays no tests.

        @verifies TW-LLR-166
        @verifies TW-LLR-167
        """
        model = build_demo_model(self.root / "stale", primary=PRIMARY_BASIC, commit="1" * 40)
        self.assertEqual(model["tests"]["collection"]["commit"], "1" * 40)
        self.assertTrue(all(run["accepted"] for run in model["testRuns"]))
        self.assertTrue(all(run["binding"]["freshness"] == "stale" for run in model["testRuns"]))
        self.assertEqual(model["tests"]["projection"]["freshness"], "stale")
        expected = {rid: ("no_tests" if rid == "SSY-LLR-008" else "stale") for rid in STATES_BASIC}
        self.assertEqual(state_map(model), expected)
        self.assertEqual(model["stats"]["tests"]["requirementStates"]["stale"], 5)
        self.assertEqual(model["stats"]["tests"]["requirementStates"]["no_tests"], 1)
        self.assertEqual(model["stats"]["tests"]["requirementStates"]["all_passed"], 0)

    def test_no_accepted_run_gives_no_projection_states(self):
        """GTest template/instance reconciliation and projection: No accepted run gives no projection states.

        @verifies TW-LLR-165
        @verifies TW-LLR-166
        """
        manifest = load_demo_manifest("basic_run")
        manifest["filter"] = "Wrong.*"
        bad_manifest = write_json(self.root / "bad.manifest.json", manifest)
        specs = [spec(DEMO_INPUT / "basic_run.xml", bad_manifest, DEMO_INPUT / "registered_tests.txt")]
        model = build_demo_model(self.root / "noaccept", primary=None, specs=specs)
        self.assertEqual(model["tests"]["projection"], {
            "status": "no_accepted_run", "selectedRunId": None, "selectionRule": "none", "freshness": None,
            "meaning": model["tests"]["projection"]["meaning"],
        })
        self.assertEqual(model["tests"]["requirementStates"], [])
        self.assertEqual(model["testCases"], [])
        run = model["testRuns"][0]
        self.assertFalse(run["accepted"])
        self.assertEqual(run["results"], [])
        self.assertIsNone(run["summary"])
        self.assertIn("TW-RUN-FILTER-MISMATCH", codes(run["issues"]))
        self.assertEqual(model["stats"]["tests"]["acceptedRuns"], 0)
        self.assertEqual(model["stats"]["tests"]["rejectedRuns"], 1)
        self.assertEqual(verify_model(model), [])

    def test_two_binaries_are_joined_by_binary_and_fullname(self):
        """GTest template/instance reconciliation and projection: Two binaries are joined by binary and fullname.

        @verifies TW-LLR-163
        @verifies TW-LLR-166
        """
        manifest2 = load_demo_manifest("basic_run")
        manifest2["binarySha256"] = "b" * 64
        manifest2["runId"] = "other-binary-run"
        other_manifest = write_json(self.root / "other.manifest.json", manifest2)
        specs = [
            spec(DEMO_INPUT / "basic_run.xml", DEMO_INPUT / "manifests/basic_run.manifest.json", DEMO_INPUT / "registered_tests.txt"),
            spec(DEMO_INPUT / "basic_run.xml", other_manifest, DEMO_INPUT / "registered_tests.txt"),
        ]
        model = build_demo_model(self.root / "twobins", primary=PRIMARY_BASIC, specs=specs)
        self.assertEqual(len(model["testCases"]), 18)
        self.assertEqual(len({c["binarySha256"] for c in model["testCases"]}), 2)
        self.assertEqual(model["stats"]["tests"]["registeredInstances"], 18)
        # Projection for the primary binary still expects its own 4/1/2/2/1 instances, not 8/2/...
        self.assertEqual({s["requirementId"]: s["expectedCount"] for s in model["tests"]["requirementStates"]},
                         {"SSY-LLR-003": 4, "SSY-LLR-004": 1, "SSY-LLR-005": 2, "SSY-LLR-006": 2, "SSY-LLR-007": 1, "SSY-LLR-008": 0})
        self.assertEqual(state_map(model), STATES_BASIC)
        self.assertEqual(verify_model(model), [])

    def test_duplicate_run_id_is_error_issue_not_silent(self):
        model = build_demo_model(self.root / "dup", primary=PRIMARY_BASIC, names=("basic_run", "basic_run"))
        dup_issues = [i for i in model["tests"]["issues"] if i["code"] == "TW-RUN-DUPLICATE-RUNID"]
        self.assertEqual(len(dup_issues), 2)
        self.assertTrue(all(i["severity"] == "error" for i in dup_issues))
        self.assertEqual(model["tests"]["collection"]["status"], "partial")
        self.assertEqual(len(model["testRuns"]), 2)
        self.assertEqual(verify_model(model), [])


class OrphanAndMappingTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _workspace(self, files):
        ws = self.root / "ws"
        (ws / "requirements").mkdir(parents=True)
        (ws / "requirements" / "LLR.doors.csv").write_text(
            "ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified\n"
            "SSY-LLR-001,Req one,T,SSY_LLR,D,0001,1001,Approved,2026-12-17\n",
            encoding="utf-8",
        )
        for rel, text in files.items():
            target = ws / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        return ws

    def test_unknown_llr_becomes_explicit_orphan_error_and_partial_collection(self):
        """GTest template/instance reconciliation and projection: Unknown LLR becomes explicit orphan error and partial collection.

        @verifies TW-LLR-163
        """
        ws = self._workspace({"tests/a.cpp": "/// @verifies SSY-LLR-999\nTEST(OrphanSuite, UsesUnknown) {}\n/// @verifies SSY-LLR-001\nTEST(GoodSuite, Works) {}\n"})
        base = build_model(ws, base_config(), generated_at="2026-12-17T00:00:00Z")
        model = build_gtest_model(base, ws, [], "REPO", COMMIT, snapshot_id="s", collected_at="2026-12-17T00:00:00Z", test_source_dirs=["tests"])
        tests = model["tests"]
        self.assertEqual(len(tests["orphanVerificationLinks"]), 1)
        link = tests["orphanVerificationLinks"][0]
        self.assertEqual(link["requirementId"], "SSY-LLR-999")
        self.assertEqual(link["file"], "tests/a.cpp")
        self.assertEqual(link["line"], 1)
        self.assertIn(link["templateKey"], [t["templateKey"] for t in tests["sourceTemplates"]])
        orphan_issues = [i for i in tests["issues"] if i["code"] == "TW-TEST-VERIFIES-UNKNOWN-REQUIREMENT"]
        self.assertEqual(len(orphan_issues), 1)
        self.assertEqual(orphan_issues[0]["severity"], "error")
        self.assertEqual(tests["collection"]["status"], "partial")
        self.assertEqual(model["stats"]["tests"]["orphanVerificationLinks"], 1)
        self.assertEqual(model["stats"]["tests"]["collectionStatus"], "partial")
        self.assertEqual(verify_model(model), [])
        # The good template still carries its candidate relation for requirement 001.
        self.assertEqual(tests["sourceTemplates"][1]["requirementIds"], ["SSY-LLR-001"])

    def test_unknown_llr_with_real_run_does_not_affect_known_llr_states(self):
        """GTest template/instance reconciliation and projection: Unknown LLR with real run does not affect known LLR states.

        @verifies TW-LLR-163
        @verifies TW-LLR-166
        """
        ws = prepare_workspace(self.root / "ws2")
        (ws / "tests" / "gtest" / "orphan_extra.cpp").write_text("/// @verifies SSY-LLR-999\nTEST(OrphanExtra, Unknown) {}\n", encoding="utf-8")
        base = build_base(ws)
        model = build_gtest_model(base, ws, demo_run_specs(), "ADM-RESEARCH-FIXTURE", COMMIT, snapshot_id="s",
                                  collected_at="2026-12-17T00:00:00Z", primary_run_id=PRIMARY_BASIC, test_source_dirs=["tests/gtest"])
        self.assertEqual(state_map(model), STATES_BASIC)
        self.assertIn("TW-TEST-VERIFIES-UNKNOWN-REQUIREMENT", codes(model["tests"]["issues"]))
        self.assertIn("TW-GTEST-SOURCE-WITHOUT-INSTANCE", codes(model["tests"]["issues"]))
        self.assertEqual(model["tests"]["collection"]["status"], "partial")
        self.assertEqual(verify_model(model), [])

    def _modified_registry(self, name, transform):
        text = (DEMO_INPUT / "registered_tests.txt").read_text(encoding="utf-8")
        path = self.root / name
        path.write_text(transform(text), encoding="utf-8")
        return path

    def test_registered_instance_without_source_template_is_error_and_kept(self):
        """GTest template/instance reconciliation and projection: Registered instance without source template is error and kept.

        @verifies TW-LLR-166
        """
        registry = self._modified_registry("ghost.txt", lambda t: t + "GhostSuite.\n  GhostCase\n")
        specs = [spec(DEMO_INPUT / f"{n}.xml", DEMO_INPUT / "manifests" / f"{n}.manifest.json", registry) for n in RUN_NAMES]
        model = build_demo_model(self.root / "ghost", primary=PRIMARY_BASIC, specs=specs)
        ghost = next(c for c in model["testCases"] if c["fullName"] == "GhostSuite.GhostCase")
        self.assertIsNone(ghost["templateKey"])
        self.assertIsNone(ghost["registration"])
        self.assertEqual(len(model["testCases"]), 10)
        self.assertIn("TW-GTEST-REGISTERED-WITHOUT-SOURCE", codes(model["tests"]["issues"]))
        self.assertEqual(model["stats"]["tests"]["registeredInstances"], 10)
        self.assertEqual(model["stats"]["tests"]["mappedInstances"], 9)
        self.assertEqual(model["tests"]["collection"]["status"], "partial")
        self.assertEqual(state_map(model), STATES_BASIC)
        self.assertEqual(verify_model(model), [])

    def test_template_without_registered_instance_and_result_not_registered(self):
        """GTest template/instance reconciliation and projection: Template without registered instance and result not registered.

        @verifies TW-LLR-166
        """
        registry = self._modified_registry("no_unannotated.txt", lambda t: t.replace("UnannotatedTest.\n  PassesButHasNoVerificationAnnotation\n", ""))
        specs = [spec(DEMO_INPUT / f"{n}.xml", DEMO_INPUT / "manifests" / f"{n}.manifest.json", registry) for n in RUN_NAMES]
        model = build_demo_model(self.root / "noinst", primary=PRIMARY_BASIC, specs=specs)
        self.assertEqual(len(model["testCases"]), 8)
        self.assertIn("TW-GTEST-SOURCE-WITHOUT-INSTANCE", codes(model["tests"]["issues"]))
        self.assertIn("TW-GTEST-RESULT-NOT-REGISTERED", codes(model["tests"]["issues"]))
        self.assertEqual(model["stats"]["tests"]["registeredInstances"], 8)
        self.assertEqual(model["stats"]["tests"]["mappedInstances"], 8)
        self.assertEqual(state_map(model), STATES_BASIC)
        self.assertEqual(verify_model(model), [])

    def test_ambiguous_test_p_template_is_error_and_not_assigned(self):
        """GTest template/instance reconciliation and projection: Ambiguous TEST_P template is error and not assigned.

        @verifies TW-LLR-163
        """
        ws = prepare_workspace(self.root / "amb")
        (ws / "tests" / "gtest" / "second_param.cpp").write_text("TEST_P(ParamAltitude, ClampHonorsBoundaries) {}\n", encoding="utf-8")
        base = build_base(ws)
        model = build_gtest_model(base, ws, demo_run_specs(), "ADM-RESEARCH-FIXTURE", COMMIT, snapshot_id="s",
                                  collected_at="2026-12-17T00:00:00Z", primary_run_id=PRIMARY_BASIC, test_source_dirs=["tests/gtest"])
        self.assertEqual(len(model["tests"]["sourceTemplates"]), 9)
        ambiguous = [i for i in model["tests"]["issues"] if i["code"] == "TW-GTEST-TEMPLATE-AMBIGUOUS"]
        self.assertEqual(len(ambiguous), 2)
        self.assertTrue(all(i["severity"] == "error" for i in ambiguous))
        ambiguous_cases = [c for c in model["testCases"] if c["fullName"].startswith("BoundaryValues/ParamAltitude.")]
        self.assertEqual(len(ambiguous_cases), 2)
        self.assertTrue(all(c["templateKey"] is None and c["registration"] is None for c in ambiguous_cases))
        self.assertEqual(state(model, "SSY-LLR-003")["expectedCount"], 2)
        self.assertEqual(state_map(model)["SSY-LLR-003"], "all_passed")
        self.assertEqual(model["tests"]["collection"]["status"], "partial")
        self.assertEqual(verify_model(model), [])

    def test_inconsistent_registry_across_runs_same_binary_is_error(self):
        """GTest template/instance reconciliation and projection: Inconsistent registry across runs same binary is error.

        @verifies TW-LLR-163
        @verifies TW-LLR-166
        """
        original_specs = demo_run_specs(["basic_run"])
        registry = self._modified_registry("inconsistent.txt", lambda t: t.replace("UnannotatedTest.\n  PassesButHasNoVerificationAnnotation\n", ""))
        filtered_spec = spec(DEMO_INPUT / "filtered_run.xml", DEMO_INPUT / "manifests/filtered_run.manifest.json", registry)
        model = build_demo_model(self.root / "inconsistent", primary=PRIMARY_BASIC, specs=original_specs + [filtered_spec])
        self.assertIn("TW-GTEST-REGISTRY-INCONSISTENT", codes(model["tests"]["issues"]))
        self.assertEqual(model["tests"]["collection"]["status"], "partial")
        self.assertEqual(len(model["testCases"]), 9)  # first inventory kept
        self.assertEqual(verify_model(model), [])
        self.assertEqual(codes(model["tests"]["issues"]).count("TW-GTEST-REGISTRY-INCONSISTENT"), 1)


class BuildGuardsAndReportTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.model = build_demo_model(self.root / "m", primary=PRIMARY_BASIC)

    def tearDown(self):
        self._tmp.cleanup()

    def test_build_rejects_base_model_with_test_keys(self):
        """GTest template/instance reconciliation and projection: Build rejects base model with test keys.

        @verifies TW-LLR-168
        """
        with self.assertRaises(ConfigError):
            build_gtest_model(self.model, prepare_workspace(self.root / "x"), [], "R", COMMIT, collected_at="2026-12-17T00:00:00Z")

    def test_build_rejects_bad_commit_repo_primary_and_collected_at(self):
        """GTest template/instance reconciliation and projection: Build rejects bad commit, repo key, primary run and collectedAt.

        @verifies TW-LLR-165
        @verifies TW-LLR-166
        """
        ws = prepare_workspace(self.root / "ws-guard")
        base = build_base(ws)
        kwargs = dict(snapshot_id="s", collected_at="2026-12-17T00:00:00Z", test_source_dirs=["tests/gtest"])
        with self.assertRaises(ConfigError):
            build_gtest_model(base, ws, [], "R", "not-a-commit", **kwargs)
        with self.assertRaises(ConfigError):
            build_gtest_model(base, ws, [], "   ", COMMIT, **kwargs)
        with self.assertRaises(ConfigError):
            build_gtest_model(base, ws, demo_run_specs(), "R", COMMIT, primary_run_id="does-not-exist", **kwargs)
        with self.assertRaises(ConfigError):
            build_gtest_model(base, ws, [], "R", COMMIT, snapshot_id="s", collected_at="not-a-time", test_source_dirs=["tests/gtest"])

    def test_report_markdown_has_states_and_disclaimer_but_no_verdict(self):
        """GTest template/instance reconciliation and projection: Markdown report has states and disclaimer but no verdict.

        @verifies TW-LLR-169
        """
        text = build_gtest_markdown(self.model)
        for rid, exec_state in STATES_BASIC.items():
            self.assertIn(rid, text)
            self.assertIn(exec_state, text)
        self.assertIn("不等于需求验证充分", text)
        self.assertIn("不是“已验证/合规”", text)
        self.assertIn(PRIMARY_BASIC, text)
        self.assertIn("candidate-unapproved", text)
        self.assertNotIn("需求已验证", text)
        with self.assertRaises(ValueError):
            build_gtest_markdown(build_base(prepare_workspace(self.root / "baseonly")))


class VerifyTamperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.model = build_demo_model(Path(cls._tmp.name) / "v", primary=PRIMARY_BASIC)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_untampered_model_passes(self):
        """GTest template/instance reconciliation and projection: Untampered model passes verification.

        @verifies TW-LLR-168
        """
        self.assertEqual(verify_model(self.model), [])

    def _mutations(self):
        return [
            ("stats.tests templates", lambda m: m["stats"]["tests"].__setitem__("templates", 7)),
            ("stats.tests acceptedRuns", lambda m: m["stats"]["tests"].__setitem__("acceptedRuns", 3)),
            ("requirementState", lambda m: m["tests"]["requirementStates"][0].__setitem__("executionState", "no_tests")),
            ("requirementState case outcome", lambda m: m["tests"]["requirementStates"][0]["cases"][0].__setitem__("outcome", "notrun")),
            ("projection selectedRunId", lambda m: m["tests"]["projection"].__setitem__("selectedRunId", "nope")),
            ("projection selectionRule", lambda m: m["tests"]["projection"].__setitem__("selectionRule", "bogus-rule")),
            ("projection freshness", lambda m: m["tests"]["projection"].__setitem__("freshness", "stale")),
            ("projection meaning", lambda m: m["tests"]["projection"].__setitem__("meaning", "verified")),
            ("unmappedTemplates", lambda m: m["tests"].__setitem__("unmappedTemplates", [])),
            ("orphanVerificationLinks", lambda m: m["tests"]["orphanVerificationLinks"].append({"requirementId": "X", "templateKey": "descriptor", "file": "a.cpp", "line": 1})),
            ("collection.status", lambda m: m["tests"]["collection"].__setitem__("status", "partial")),
            ("collection.commit", lambda m: m["tests"]["collection"].__setitem__("commit", "1" * 40)),
            ("collection.verificationCases", lambda m: m["tests"]["collection"].__setitem__("verificationCases", "complete")),
            ("verificationCases nonempty", lambda m: m["tests"].__setitem__("verificationCases", [{"x": 1}])),
            ("templateKey tamper", lambda m: m["tests"]["sourceTemplates"][0].__setitem__("templateKey", "twtc_" + "0" * 24)),
            ("template requirementIds", lambda m: m["tests"]["sourceTemplates"][0].__setitem__("requirementIds", [])),
            ("template verifies reviewStatus approved", lambda m: m["tests"]["sourceTemplates"][0]["verifies"][0].__setitem__("reviewStatus", "approved")),
            ("template sourceSha256", lambda m: m["tests"]["sourceTemplates"][0].__setitem__("sourceSha256", "sha256:" + "0" * 64)),
            ("template gtestName", lambda m: m["tests"]["sourceTemplates"][0].__setitem__("gtestName", "Wrong.Name")),
            ("template line", lambda m: m["tests"]["sourceTemplates"][0].__setitem__("line", 1)),
            ("testCase templateKey", lambda m: next(c for c in m["testCases"] if c["templateKey"] is not None).__setitem__("templateKey", "twtc_" + "0" * 24)),
            ("testCase fullName", lambda m: m["testCases"][0].__setitem__("fullName", "Wrong.Name")),
            ("testCase binarySha", lambda m: m["testCases"][0].__setitem__("binarySha256", "sha256:" + "0" * 64)),
            ("testRun accepted flip", lambda m: m["testRuns"][0].__setitem__("accepted", False)),
            ("testRun binding commit", lambda m: m["testRuns"][0]["binding"].__setitem__("commit", "1" * 40)),
            ("testRun binding freshness", lambda m: m["testRuns"][0]["binding"].__setitem__("freshness", "stale")),
            ("testRun filter", lambda m: [r for r in m["testRuns"] if r["filter"] is not None][0].__setitem__("filter", "Wrong.*")),
            ("testRun repeat", lambda m: m["testRuns"][0].__setitem__("repeat", 2)),
            ("testRun exitCode", lambda m: m["testRuns"][0].__setitem__("exitCode", 0)),
            ("testRun result outcome", lambda m: next(r for r in m["testRuns"] if r["runId"] == PRIMARY_BASIC)["results"][0].__setitem__("outcome", "failed")),
            ("testRun summary passed", lambda m: next(r for r in m["testRuns"] if r["runId"] == PRIMARY_BASIC)["summary"].__setitem__("passed", 1)),
            ("testRun result binarySha mismatch", lambda m: next(r for r in m["testRuns"] if r["runId"] == PRIMARY_BASIC)["results"][0].__setitem__("binarySha256", "sha256:" + "0" * 64)),
            ("testRun results emptied", lambda m: next(r for r in m["testRuns"] if r["runId"] == PRIMARY_BASIC).__setitem__("results", [])),
            ("testRun issue error removed", lambda m: next(r for r in m["testRuns"] if r["runId"] == PRIMARY_REPEAT)["issues"].clear()),
            ("testRun rawEvidence sizeBytes", lambda m: m["testRuns"][0]["rawEvidence"].__setitem__("sizeBytes", -1)),
            ("tests.issues removed", lambda m: m["tests"]["issues"].clear()),
            ("tests.sourceFiles sha", lambda m: m["tests"]["sourceFiles"][0].__setitem__("sha256", "0" * 64)),
            ("tests.requirementStates extra", lambda m: m["tests"]["requirementStates"].pop()),
        ]

    def test_each_tamper_is_rejected(self):
        """GTest template/instance reconciliation and projection: Each tamper is rejected by verification.

        @verifies TW-LLR-166
        @verifies TW-LLR-167
        @verifies TW-LLR-168
        @verifies TW-LLR-169
        """
        for name, mutate in self._mutations():
            with self.subTest(name=name):
                tampered = copy.deepcopy(self.model)
                mutate(tampered)
                errors = verify_model(tampered)
                self.assertTrue(errors, f"tamper not detected: {name}")
                self.assertTrue(all(isinstance(e, str) for e in errors))

    def test_missing_one_test_domain_key_is_error(self):
        """GTest template/instance reconciliation and projection: Missing one test domain key is error.

        @verifies TW-LLR-168
        """
        for key in ("tests", "testCases", "testRuns"):
            with self.subTest(key=key):
                tampered = copy.deepcopy(self.model)
                del tampered[key]
                errors = verify_model(tampered)
                self.assertTrue(any("must be present together" in e for e in errors), errors)

    def test_malformed_optional_domain_never_crashes_verify(self):
        """GTest template/instance reconciliation and projection: Malformed optional domain never crashes verify.

        @verifies TW-LLR-168
        """
        paths = [
            ["tests"],
            ["tests", "collection"],
            ["tests", "collection", "status"],
            ["tests", "sourceFiles"],
            ["tests", "sourceFiles", 0],
            ["tests", "sourceTemplates"],
            ["tests", "sourceTemplates", 0],
            ["tests", "sourceTemplates", 0, "verifies"],
            ["tests", "sourceTemplates", 0, "verifies", 0],
            ["tests", "unmappedTemplates"],
            ["tests", "orphanVerificationLinks"],
            ["tests", "issues"],
            ["tests", "projection"],
            ["tests", "requirementStates"],
            ["tests", "requirementStates", 0],
            ["tests", "requirementStates", 0, "cases"],
            ["tests", "requirementStates", 0, "cases", 0],
            ["testCases"],
            ["testCases", 0],
            ["testRuns"],
            ["testRuns", 0],
            ["testRuns", 0, "binding"],
            ["testRuns", 0, "rawEvidence"],
            ["testRuns", 0, "results"],
            ["testRuns", 0, "results", 0],
            ["testRuns", 0, "summary"],
            ["testRuns", 0, "issues"],
            ["stats", "tests"],
        ]
        replacements = [None, 0, 123, "x", [], {}, True]

        def mutate(root, path, value, delete=False):
            current = root
            for key in path[:-1]:
                current = current[key]
            if delete:
                del current[path[-1]]
            else:
                current[path[-1]] = value

        for path in paths:
            for value in replacements:
                tampered = copy.deepcopy(self.model)
                mutate(tampered, path, value)
                errors = verify_model(tampered)
                if tampered == self.model:
                    continue
                self.assertIsInstance(errors, list)
                self.assertTrue(errors, f"wrong type accepted at {path} = {value!r}")
            tampered = copy.deepcopy(self.model)
            mutate(tampered, path, None, delete=True)
            errors = verify_model(tampered)
            self.assertIsInstance(errors, list)
            self.assertTrue(errors, f"deleted key accepted at {path}")


if __name__ == "__main__":
    unittest.main()
