"""CLI, export and demo-artifact integration tests for the optional GTest domain."""

from __future__ import annotations

import copy
import csv
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support_gtest import (
    COMMIT,
    DEMO_INPUT,
    DEMO_WORKSPACE,
    PRIMARY_BASIC,
    PRIMARY_REPEAT,
    RUN_NAMES,
    build_base,
    demo_run_specs,
    load_demo_manifest,
    prepare_workspace,
    write_json,
)
from support import run_cli

from traceweave_engine.exporters import CSV_COLUMNS, TEST_CSV_COLUMNS, build_audit_html, build_trace_csv
from traceweave_engine.modelio import load_model, write_model_json
from traceweave_engine.verify import verify_model

ENGINE_DIR = Path(__file__).resolve().parents[1]
DEMO_ARTIFACTS = ENGINE_DIR / "build" / "gtest-demo"
DEMO_MODEL = DEMO_ARTIFACTS / "trace-model.json"

STATES_BASIC = {
    "SSY-LLR-003": "all_passed",
    "SSY-LLR-004": "all_passed",
    "SSY-LLR-005": "failed",
    "SSY-LLR-006": "incomplete",
    "SSY-LLR-007": "all_passed",
    "SSY-LLR-008": "no_tests",
}


def run_csv_export(model_path: Path, out_path: Path, *extra: str):
    return run_cli(["export-csv", "--model", str(model_path), "--out", str(out_path), *extra])


def run_html_export(model_path: Path, out_path: Path, *extra: str):
    return run_cli(["export-html", "--model", str(model_path), "--out", str(out_path), *extra])


class ImportGtestCliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.ws = prepare_workspace(self.root)
        self.base = build_base(self.ws)
        self.base_path = self.root / "base.json"
        write_model_json(self.base_path, self.base)
        self.out = self.root / "augmented.json"

    def tearDown(self):
        self._tmp.cleanup()

    def _import_args(self, out=None, extra=None):
        args = [
            "import-gtest", "--workspace", str(self.ws), "--model", str(self.base_path), "--out", str(out or self.out),
            "--repo-key", "ADM-RESEARCH-FIXTURE", "--commit", COMMIT, "--test-source-dir", "tests/gtest",
            "--snapshot-id", "test-snapshot", "--collected-at", "2026-12-17T00:00:00Z",
            "--primary-run", PRIMARY_BASIC,
        ]
        for spec in demo_run_specs():
            args += ["--run", spec["xml"], spec["manifest"], spec["registered"]]
        return args + list(extra or [])

    def test_import_gtest_cli_end_to_end(self):
        """GTest CLI, export and demo boundary: import-gtest CLI end to end.

        @verifies TW-LLR-168
        """
        code, out, err = run_cli(self._import_args())
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        self.assertIn("Built traceweave/v1 + GTest test domain", out)
        self.assertIn("8 template(s), 9 registered instance(s), 4 accepted / 0 rejected run(s)", out)
        self.assertIn("not verification sufficiency", out)
        self.assertTrue(self.out.is_file())
        model = load_model(self.out)
        self.assertEqual(verify_model(model), [])
        self.assertEqual({s["requirementId"]: s["executionState"] for s in model["tests"]["requirementStates"]}, STATES_BASIC)
        self.assertEqual(model["stats"]["tests"]["registeredInstances"], 9)
        code2, out2, err2 = run_cli(["verify", "--model", str(self.out)])
        self.assertEqual(code2, 0, err2)
        self.assertIn("OK:", out2)
        self.assertIn("Test domain: 8 templates, 9 registered instances, 4 accepted / 0 rejected runs.", out2)

    def test_cli_model_byte_equals_direct_api_model(self):
        """GTest CLI, export and demo boundary: CLI model byte equals direct API model.

        @verifies TW-LLR-168
        @verifies TW-LLR-169
        """
        code, _out, err = run_cli(self._import_args())
        self.assertEqual(code, 0, err)
        model = load_model(self.out)
        self.assertEqual(model["generatedAt"], "2026-12-17T00:00:00Z")
        self.assertEqual(self.out.read_text(encoding="utf-8"), json.dumps(model, ensure_ascii=False, indent=2) + "\n")
        self.assertEqual(model["demo"], True)

    def test_orphan_error_issue_exit_1_but_model_written_and_verifiable(self):
        """GTest CLI, export and demo boundary: Orphan error issue exits 1 but the model is written and verifiable.

        @verifies TW-LLR-163
        @verifies TW-LLR-168
        """
        (self.ws / "tests" / "gtest" / "orphan_extra.cpp").write_text("/// @verifies SSY-LLR-999\nTEST(OrphanExtra, Unknown) {}\n", encoding="utf-8")
        code, out, err = run_cli(self._import_args())
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        self.assertIn("error-severity test-domain issue", out)
        self.assertTrue(self.out.is_file())
        model = load_model(self.out)
        self.assertEqual(verify_model(model), [])
        self.assertIn("TW-TEST-VERIFIES-UNKNOWN-REQUIREMENT", [i["code"] for i in model["tests"]["issues"]])
        self.assertEqual(model["tests"]["orphanVerificationLinks"][0]["requirementId"], "SSY-LLR-999")
        self.assertEqual({s["requirementId"]: s["executionState"] for s in model["tests"]["requirementStates"]}, STATES_BASIC)

    def test_filter_mismatch_manifest_cli_rejected_run_exit_1(self):
        """GTest CLI, export and demo boundary: Filter-mismatch manifest is rejected through the CLI with exit 1.

        @verifies TW-LLR-165
        @verifies TW-LLR-166
        @verifies TW-LLR-168
        """
        manifest = load_demo_manifest("basic_run")
        manifest["filter"] = "Wrong.*"
        bad_manifest = write_json(self.root / "bad.manifest.json", manifest)
        args = [
            "import-gtest", "--workspace", str(self.ws), "--model", str(self.base_path), "--out", str(self.out),
            "--repo-key", "R", "--commit", COMMIT, "--test-source-dir", "tests/gtest",
            "--run", str(DEMO_INPUT / "basic_run.xml"), str(bad_manifest), str(DEMO_INPUT / "registered_tests.txt"),
        ]
        code, out, err = run_cli(args)
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        model = load_model(self.out)
        self.assertEqual(verify_model(model), [])
        run = model["testRuns"][0]
        self.assertFalse(run["accepted"])
        self.assertEqual(run["results"], [])
        self.assertIsNone(run["summary"])
        self.assertIn("TW-RUN-FILTER-MISMATCH", [i["code"] for i in run["issues"]])
        self.assertEqual(model["tests"]["projection"]["status"], "no_accepted_run")
        self.assertEqual(model["tests"]["requirementStates"], [])

    def test_invalid_cli_inputs_exit_2_without_output(self):
        """GTest CLI, export and demo boundary: Invalid CLI inputs exit 2 without output.

        @verifies TW-LLR-168
        """
        cases = []
        cases.append((["import-gtest", "--workspace", str(self.root / "missing"), "--model", str(self.base_path), "--out", str(self.out), "--repo-key", "R", "--commit", COMMIT], "workspace does not exist"))
        missing_spec_args = self._import_args()
        missing_spec_args[missing_spec_args.index("--run") + 1] = str(self.root / "missing.xml")
        cases.append((missing_spec_args, "cannot read GTest XML"))
        bad_commit = self._import_args()
        bad_commit[bad_commit.index("--commit") + 1] = "short"
        cases.append((bad_commit, "--commit must be a full lower-case"))
        no_runs = ["import-gtest", "--workspace", str(self.ws), "--model", str(self.base_path), "--out", str(self.out), "--repo-key", "R", "--commit", COMMIT]
        cases.append((no_runs, "at least one --run"))
        bad_collected = self._import_args(extra=["--collected-at", "yesterday"])
        cases.append((bad_collected, "--collected-at"))
        bad_model = ["import-gtest", "--workspace", str(self.ws), "--model", str(self.root / "nope.json"), "--out", str(self.out), "--repo-key", "R", "--commit", COMMIT, "--run", *demo_run_specs()[0].values()]
        cases.append((bad_model, "cannot read model"))
        for argv, needle in cases:
            with self.subTest(needle=needle):
                if self.out.exists():
                    self.out.unlink()
                code, out, err = run_cli(argv)
                self.assertEqual(code, 2, (needle, out, err))
                self.assertIn("error:", err)
                self.assertIn(needle, err)
                self.assertNotIn("Traceback", err)
                self.assertNotIn("Traceback", out)
                self.assertFalse(self.out.exists())

    def test_inconsistent_base_model_exit_1_and_no_output(self):
        """GTest CLI, export and demo boundary: Inconsistent base model exits 1 without output.

        @verifies TW-LLR-168
        """
        bad = copy.deepcopy(self.base)
        bad["stats"]["covered"] = 0
        bad_path = self.root / "bad-base.json"
        write_model_json(bad_path, bad)
        args = self._import_args()
        args[args.index("--model") + 1] = str(bad_path)
        code, out, err = run_cli(args)
        self.assertEqual(code, 1)
        self.assertIn("FAILED:", err)
        self.assertIn("ERROR:", err)
        self.assertFalse(self.out.exists())

    def test_base_model_already_with_test_domain_exit_2(self):
        """GTest CLI, export and demo boundary: Base model already with test domain exits 2.

        @verifies TW-LLR-168
        """
        code, _out, err = run_cli(self._import_args())
        self.assertEqual(code, 0, err)
        args = self._import_args(out=self.root / "second.json")
        args[args.index("--model") + 1] = str(self.out)
        code2, out2, err2 = run_cli(args)
        self.assertEqual(code2, 2)
        self.assertIn("already contains optional test-domain key", err2)
        self.assertNotIn("Traceback", err2)
        self.assertFalse((self.root / "second.json").exists())

    def test_primary_run_must_name_accepted_run(self):
        """GTest CLI, export and demo boundary: Primary run must name an accepted run.

        @verifies TW-LLR-166
        @verifies TW-LLR-168
        """
        args = self._import_args()
        args[args.index("--primary-run") + 1] = "no-such-run"
        code, out, err = run_cli(args)
        self.assertEqual(code, 2)
        self.assertIn("does not name an accepted test run", err)
        self.assertFalse(self.out.exists())


class ReportAndExportCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name)
        cls.ws = prepare_workspace(cls.root)
        cls.base = build_base(cls.ws)
        cls.base_path = cls.root / "base.json"
        write_model_json(cls.base_path, cls.base)
        cls.model_path = cls.root / "model.json"
        args = [
            "import-gtest", "--workspace", str(cls.ws), "--model", str(cls.base_path), "--out", str(cls.model_path),
            "--repo-key", "ADM-RESEARCH-FIXTURE", "--commit", COMMIT, "--test-source-dir", "tests/gtest",
            "--snapshot-id", "test-snapshot", "--collected-at", "2026-12-17T00:00:00Z", "--primary-run", PRIMARY_BASIC,
        ]
        for spec in demo_run_specs():
            args += ["--run", spec["xml"], spec["manifest"], spec["registered"]]
        code, out, err = run_cli(args)
        assert code == 0, (out, err)
        cls.model = load_model(cls.model_path)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_report_gtest_cli(self):
        """GTest CLI, export and demo boundary: report-gtest CLI writes deterministic Markdown.

        @verifies TW-LLR-169
        """
        out_path = self.root / "report.md"
        code, out, err = run_cli(["report-gtest", "--model", str(self.model_path), "--out", str(out_path)])
        self.assertEqual(code, 0, err)
        text = out_path.read_text(encoding="utf-8")
        self.assertIn("SSY-LLR-003", text)
        self.assertIn("all_passed", text)
        self.assertIn("不等于需求验证充分", text)
        self.assertIn("SYNTHETIC DEMO", text)
        self.assertIn(PRIMARY_BASIC, text)

    def test_report_gtest_requires_domain_and_consistent_model(self):
        """GTest CLI, export and demo boundary: report-gtest requires the test domain and a consistent model.

        @verifies TW-LLR-169
        """
        out_path = self.root / "report2.md"
        code, _out, err = run_cli(["report-gtest", "--model", str(self.base_path), "--out", str(out_path)])
        self.assertEqual(code, 2)
        self.assertIn("has no tests/testCases/testRuns domain", err)
        self.assertFalse(out_path.exists())
        bad = copy.deepcopy(self.model)
        bad["tests"]["requirementStates"][0]["executionState"] = "no_tests"
        bad_path = write_json(self.root / "bad-model.json", bad)
        code, _out2, err2 = run_cli(["report-gtest", "--model", str(bad_path), "--out", str(out_path)])
        self.assertEqual(code, 1)
        self.assertIn("FAILED:", err2)
        self.assertFalse(out_path.exists())

    def test_verify_cli_rejects_tampered_test_domain(self):
        """GTest CLI, export and demo boundary: Verify CLI rejects tampered test domain.

        @verifies TW-LLR-168
        """
        bad = copy.deepcopy(self.model)
        bad["stats"]["tests"]["templates"] = 7
        bad_path = write_json(self.root / "tampered.json", bad)
        code, out, err = run_cli(["verify", "--model", str(bad_path)])
        self.assertEqual(code, 1)
        self.assertIn("ERROR: stats.tests", err)
        self.assertIn("FAILED:", err)

    def test_export_csv_default_is_byte_identical(self):
        """GTest CLI, export and demo boundary: Export CSV default is byte identical.

        @verifies TW-LLR-168
        """
        base_out = self.root / "base.csv"
        model_out = self.root / "model.csv"
        code1, _, err1 = run_csv_export(self.base_path, base_out)
        code2, _, err2 = run_csv_export(self.model_path, model_out)
        self.assertEqual((code1, code2), (0, 0), (err1, err2))
        self.assertEqual(base_out.read_bytes(), model_out.read_bytes())
        text = model_out.read_bytes().decode("utf-8-sig")
        header = next(csv.reader(io.StringIO(text)))
        self.assertEqual(tuple(header), tuple(CSV_COLUMNS))
        self.assertNotIn("Test Execution State", text)

    def test_export_html_default_is_byte_identical(self):
        """GTest CLI, export and demo boundary: Export HTML default is byte identical.

        @verifies TW-LLR-168
        """
        base_out = self.root / "base.html"
        model_out = self.root / "model.html"
        code1, _, err1 = run_html_export(self.base_path, base_out)
        code2, _, err2 = run_html_export(self.model_path, model_out)
        self.assertEqual((code1, code2), (0, 0), (err1, err2))
        self.assertEqual(base_out.read_bytes(), model_out.read_bytes())
        self.assertNotIn("测试执行快照", model_out.read_text(encoding="utf-8"))

    def test_export_csv_include_tests_appends_separate_columns(self):
        """GTest CLI, export and demo boundary: Export CSV include tests appends separate columns.

        @verifies TW-LLR-168
        """
        default_out = self.root / "default.csv"
        tests_out = self.root / "with-tests.csv"
        self.assertEqual(run_csv_export(self.model_path, default_out)[0], 0)
        code, out, err = run_csv_export(self.model_path, tests_out, "--include-tests")
        self.assertEqual(code, 0, err)
        default_rows = list(csv.reader(io.StringIO(default_out.read_bytes().decode("utf-8-sig"))))
        test_rows = list(csv.reader(io.StringIO(tests_out.read_bytes().decode("utf-8-sig"))))
        self.assertEqual(tuple(test_rows[0]), tuple(CSV_COLUMNS) + tuple(TEST_CSV_COLUMNS))
        self.assertEqual(len(test_rows), len(default_rows))
        old_n = len(CSV_COLUMNS)
        for default_row, test_row in zip(default_rows[1:], test_rows[1:]):
            self.assertEqual(test_row[:old_n], default_row)
        by_id = {row[0]: row for row in test_rows[1:]}
        row = by_id["SSY-LLR-003"]
        extra = dict(zip(TEST_CSV_COLUMNS, row[old_n:]))
        self.assertEqual(extra["Test Execution State"], "all_passed")
        self.assertEqual(extra["Test Run ID"], PRIMARY_BASIC)
        self.assertEqual(extra["Test Freshness"], "current")
        self.assertEqual(extra["Expected Test Count"], "4")
        self.assertEqual(len(extra["Linked Test Templates"].split(" | ")), 3)
        self.assertIn("AltitudeTest.StepWithinRange=passed", extra["Test Case Outcomes"])
        self.assertEqual(by_id["SSY-LLR-006"][old_n], "incomplete")
        self.assertEqual(by_id["SSY-LLR-008"][old_n], "no_tests")
        self.assertEqual(tests_out.read_bytes(), build_trace_csv(self.model, include_tests=True).encode("utf-8-sig"))

    def test_export_html_include_tests_adds_separate_section(self):
        """GTest CLI, export and demo boundary: Export HTML include tests adds separate section.

        @verifies TW-LLR-168
        """
        default_out = self.root / "default.html"
        tests_out = self.root / "with-tests.html"
        self.assertEqual(run_html_export(self.model_path, default_out)[0], 0)
        code, out, err = run_html_export(self.model_path, tests_out, "--include-tests")
        self.assertEqual(code, 0, err)
        default_text = default_out.read_text(encoding="utf-8")
        text = tests_out.read_text(encoding="utf-8")
        self.assertNotIn("测试执行快照", default_text)
        self.assertIn("测试执行快照", text)
        self.assertIn("不等于需求验证充分", text)
        self.assertIn("all_passed", text)
        self.assertIn("SSY-LLR-006", text)
        self.assertNotIn("<script", text.lower())
        self.assertEqual(text, build_audit_html(self.model, include_tests=True))
        # default content is a prefix-preserving unchanged document except for the inserted test section
        self.assertTrue(text.startswith(default_text.split("<h2>输入来源 Sources</h2>")[0]))
        self.assertTrue(text.endswith(default_text.split("<h2>输入来源 Sources</h2>")[1]))

    def test_include_tests_without_domain_exits_2_without_output(self):
        """GTest CLI, export and demo boundary: Include tests without domain exits 2 without output.

        @verifies TW-LLR-168
        """
        for argv_fn, suffix in ((run_csv_export, "csv"), (run_html_export, "html")):
            out_path = self.root / f"no-domain.{suffix}"
            code, out, err = argv_fn(self.base_path, out_path, "--include-tests")
            self.assertEqual(code, 2)
            self.assertIn("--include-tests requires a model carrying", err)
            self.assertFalse(out_path.exists())

    def test_help_lists_new_commands_and_flags(self):
        """GTest CLI, export and demo boundary: Help lists new commands and flags.

        @verifies TW-LLR-168
        @verifies TW-LLR-169
        """
        code, out, err = run_cli(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("import-gtest", out)
        self.assertIn("report-gtest", out)
        for sub, needles in (("import-gtest", ["--primary-run", "--test-source-dir", "--run"]), ("export-csv", ["--include-tests"]), ("export-html", ["--include-tests"]), ("report-gtest", ["--model", "--out"])):
            code, out, err = run_cli([sub, "--help"])
            self.assertEqual(code, 0)
            for needle in needles:
                self.assertIn(needle, out)


class DemoArtifactTests(unittest.TestCase):
    def test_checked_in_demo_model_exists_verifies_and_has_expected_states(self):
        """GTest CLI, export and demo boundary: Checked-in demo model exists, verifies and has expected states.

        @verifies TW-LLR-168
        @verifies TW-LLR-169
        """
        self.assertTrue(DEMO_MODEL.is_file(), f"missing demo artifact {DEMO_MODEL}")
        model = load_model(DEMO_MODEL)
        self.assertEqual(verify_model(model), [])
        self.assertTrue(model.get("demo"))
        self.assertEqual(model["stats"]["requirements"], 6)
        self.assertEqual(model["stats"]["covered"], 3)
        self.assertEqual(model["stats"]["gaps"], 3)
        self.assertEqual(model["stats"]["coveragePct"], 50.0)
        self.assertEqual({s["requirementId"]: s["executionState"] for s in model["tests"]["requirementStates"]}, STATES_BASIC)
        self.assertEqual(model["stats"]["tests"]["templates"], 8)
        self.assertEqual(model["stats"]["tests"]["acceptedRuns"], 4)
        self.assertEqual(model["stats"]["tests"]["requirementStates"]["all_passed"], 3)
        self.assertEqual(model["tests"]["projection"]["selectedRunId"], PRIMARY_BASIC)
        self.assertEqual(model["tests"]["projection"]["selectionRule"], "explicit-primary-run")
        self.assertEqual([i["code"] for i in model["tests"]["issues"]], ["TW-TEST-UNMAPPED"])
        report = (DEMO_ARTIFACTS / "gtest-report.md").read_text(encoding="utf-8")
        self.assertIn("SSY-LLR-003", report)
        self.assertIn("不等于需求验证充分", report)
        self.assertTrue((DEMO_ARTIFACTS / "trace-matrix-with-tests.csv").is_file())
        self.assertTrue((DEMO_ARTIFACTS / "audit-summary-with-tests.html").is_file())
        self.assertTrue((DEMO_ARTIFACTS / "base-model.json").is_file())

    def test_demo_model_is_reproducible_from_checked_in_inputs(self):
        """GTest CLI, export and demo boundary: Demo model is reproducible from checked-in inputs.

        @verifies TW-LLR-169
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ws = root / "workspace"
            shutil.copytree(DEMO_WORKSPACE, ws)
            base = root / "base-model.json"
            out = root / "trace-model.json"
            code, _out, err = run_cli([
                "build", "--workspace", str(ws), "--out", str(base), "--generated-at", "2026-12-17T00:00:00Z", "--demo",
                "--name", "SSY TraceWeave GTest 合成演示（非适航证据）",
                "--description", "Synthetic GTest traceability demo; not aviation evidence, not CI attestation.",
                "--baseline", "GTEST-SYNTHETIC-1.0",
            ])
            self.assertEqual(code, 0, err)
            self.assertEqual(base.read_bytes(), (DEMO_ARTIFACTS / "base-model.json").read_bytes())
            args = [
                "import-gtest", "--workspace", str(ws), "--model", str(base), "--out", str(out),
                "--repo-key", "ADM-RESEARCH-FIXTURE", "--commit", COMMIT, "--test-source-dir", "tests/gtest",
                "--snapshot-id", "gtest-demo-20261217", "--collected-at", "2026-12-17T00:00:00Z",
                "--scope", "synthetic research fixture: 4 real local GTest 1.18.0 runs (basic/filtered/repeat=2/disabled+also_run_disabled), not CI attestation",
                "--primary-run", PRIMARY_BASIC,
            ]
            for name in RUN_NAMES:
                args += ["--run", str(DEMO_INPUT / f"{name}.xml"), str(DEMO_INPUT / "manifests" / f"{name}.manifest.json"), str(DEMO_INPUT / "registered_tests.txt")]
            code, out_text, err = run_cli(args)
            self.assertEqual(code, 0, err)
            self.assertEqual(out.read_bytes(), DEMO_MODEL.read_bytes())
            self.assertEqual(load_model(out), load_model(DEMO_MODEL))

    def test_real_subprocess_entry_verify_demo(self):
        proc = subprocess.run(
            [sys.executable, "-m", "traceweave_engine", "verify", "--model", str(DEMO_MODEL)],
            cwd=str(ENGINE_DIR), capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("OK:", proc.stdout)
        self.assertIn("Test domain:", proc.stdout)


if __name__ == "__main__":
    unittest.main()
