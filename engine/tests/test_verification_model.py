"""Verification model block tests: static links, run joins, summary and strict verify."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import tempfile
import unittest
from pathlib import Path

from support import FIXED_TIME, build_files, run_cli, standard_csv

from traceweave_engine.builder import build_model
from traceweave_engine.config import EngineConfig
from traceweave_engine.errors import ConfigError, InputError
from traceweave_engine.modelio import load_model
from traceweave_engine.verify import verify_model


IDS4 = ["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003", "SSY-LLR-004"]
TID = "tests/test_req.py::TestReq::"

REQ_TEST_SOURCE = '''class TestReq:
    def test_alpha(self):
        """@verifies SSY-LLR-001
        @verifies SSY-LLR-002
        """
        pass

    def test_beta(self):
        """@verifies SSY-LLR-002
        @verifies SSY-LLR-003
        """
        pass

    def test_gamma(self):
        """@verifies SSY-LLR-003
        @verifies SSY-LLR-004
        """
        pass
'''


def make_run(cases=None, **overrides) -> dict:
    run = {
        "schemaVersion": "traceweave.verification-run/v1",
        "reportSha256": "a" * 64,
        "metadataSha256": "b" * 64,
        "sourceDigest": "sha256:" + "c" * 64,
        "commit": "0123456789abcdef",
        "producer": "github-actions",
        "workflow": "CI",
        "runId": "1001",
        "runAttempt": "1",
        "job": "engine-tests",
        "runnerOs": "Linux",
        "pythonVersion": "3.12",
        "generatedAt": "2026-11-18T00:00:05Z",
        "cases": [] if cases is None else cases,
    }
    run.update(overrides)
    return run


def make_case(test_id: str, status: str = "passed", **extra) -> dict:
    classname, _, name = test_id.rpartition("::")
    case = {
        "testId": test_id,
        "classname": classname,
        "name": name,
        "status": status,
    }
    case.update(extra)
    return case


def build_with_test_source(run=None, source=REQ_TEST_SOURCE):
    files = {
        "requirements/llr.doors.csv": standard_csv(IDS4),
        "tests/test_req.py": source,
    }
    if run is None:
        return build_files(files)
    return build_files(files, verification_run=run)


class StaticVerificationTests(unittest.TestCase):
    def test_no_verification_when_no_links_and_no_run(self):
        files = {
            "requirements/llr.doors.csv": standard_csv(IDS4),
            "src/a.c": "/** @satisfies SSY-LLR-001 */\nint a(void);\n",
            "src/b.py": '"""@satisfies SSY-LLR-002"""\ndef b():\n    pass\n',
        }
        model = build_files(files)
        self.assertNotIn("verification", model)
        self.assertEqual(
            list(model.keys()),
            [
                "schemaVersion", "project", "generatedAt", "tool", "sources", "requirements",
                "codeLocations", "issues", "gaps", "orphans", "stats", "codeContents",
            ],
        )
        self.assertEqual(verify_model(model), [])

    def test_static_links_only_are_not_collected(self):
        model = build_with_test_source()
        self.assertIn("verification", model)
        verification = model["verification"]
        self.assertEqual(
            list(verification.keys()),
            ["schemaVersion", "status", "links", "cases", "run", "summary"],
        )
        self.assertEqual(verification["schemaVersion"], "traceweave.verification/v1")
        self.assertEqual(verification["status"], "not-collected")
        self.assertIsNone(verification["run"])
        self.assertEqual(verification["cases"], [])
        pairs = [(link["requirementId"], link["testId"]) for link in verification["links"]]
        self.assertEqual(
            pairs,
            [
                ("SSY-LLR-001", TID + "test_alpha"),
                ("SSY-LLR-002", TID + "test_alpha"),
                ("SSY-LLR-002", TID + "test_beta"),
                ("SSY-LLR-003", TID + "test_beta"),
                ("SSY-LLR-003", TID + "test_gamma"),
                ("SSY-LLR-004", TID + "test_gamma"),
            ],
        )
        for link in verification["links"]:
            self.assertEqual(
                list(link.keys()),
                [
                    "requirementId", "file", "symbol", "signature", "anchorLine",
                    "tagLine", "testId", "tag",
                ],
            )
            self.assertEqual(link["file"], "tests/test_req.py")
            self.assertEqual(link["tag"], "@verifies")
            self.assertTrue(link["signature"].startswith("def test_"))
            self.assertGreaterEqual(link["anchorLine"], 1)
            self.assertGreaterEqual(link["tagLine"], 1)
        summary = verification["summary"]
        self.assertEqual(
            summary,
            {
                "status": "not-collected",
                "mappedRequirements": IDS4,
                "passedRequirements": [],
                "failedRequirements": [],
                "pendingRequirements": IDS4,
                "testCasesTotal": 0,
                "passed": 0,
                "failed": 0,
                "error": 0,
                "skipped": 0,
                "mappedCases": 0,
                "unmappedCases": 0,
            },
        )
        # No implementation anchors and no coverage counted from @verifies.
        self.assertEqual(model["codeLocations"], [])
        self.assertEqual(model["stats"]["covered"], 0)
        self.assertEqual(model["stats"]["gaps"], 4)
        self.assertEqual(model["stats"]["validLocations"], 0)
        self.assertEqual(verify_model(model), [])

    def test_verifies_never_enter_code_locations_and_issue_codes(self):
        files = {
            "requirements/llr.doors.csv": standard_csv(IDS4),
            "src/prod.py": '"""Prod.\n\n@verifies SSY-LLR-001\n"""\ndef prod():\n    pass\n',
            "tests/test_bad.py": '''"""Module @verifies SSY-LLR-001."""

class TestBad:
    """@verifies SSY-LLR-002"""
    def helper(self):
        """@verifies SSY-LLR-002"""

    def test_empty(self):
        """@verifies"""

    def test_unknown(self):
        """@verifies SSY-LLR-999"""

    def test_ok(self):
        """@verifies SSY-LLR-003
        @verifies SSY-LLR-003
        """
''',
        }
        model = build_files(files)
        self.assertEqual(model["codeLocations"], [])
        self.assertEqual(model["stats"]["validLocations"], 0)
        self.assertEqual(model["stats"]["covered"], 0)
        self.assertEqual(model["stats"]["gaps"], 4)
        codes = [issue["code"] for issue in model["issues"]]
        self.assertEqual(
            sorted(codes),
            sorted(
                [
                    "VERIFICATION_NOT_TEST",
                    "INVALID_VERIFIES_LOCATION",
                    "INVALID_VERIFIES_LOCATION",
                    "EMPTY_VERIFIES",
                    "INVALID_VERIFIES_LOCATION",
                    "ORPHAN_VERIFICATION",
                ]
            ),
        )
        for issue in model["issues"]:
            if issue["code"] == "VERIFICATION_NOT_TEST":
                self.assertEqual(issue["file"], "src/prod.py")
            if issue["code"] == "ORPHAN_VERIFICATION":
                self.assertEqual(issue["requirementId"], "SSY-LLR-999")
                self.assertIn("SSY-LLR-999", issue["message"])
            if issue["code"] == "EMPTY_VERIFIES":
                self.assertIsNone(issue["requirementId"])
        verification = model["verification"]
        self.assertEqual(verification["status"], "not-collected")
        # Duplicate @verifies on the same test/requirement collapses to one link.
        self.assertEqual(
            [(link["testId"], link["requirementId"]) for link in verification["links"]],
            [("tests/test_bad.py::TestBad::test_ok", "SSY-LLR-003")],
        )
        self.assertEqual(verification["summary"]["mappedRequirements"], ["SSY-LLR-003"])
        self.assertEqual(verification["summary"]["pendingRequirements"], ["SSY-LLR-003"])
        self.assertEqual(verify_model(model), [])

    def test_syntax_error_is_an_error_issue_and_model_still_verifies(self):
        files = {
            "requirements/llr.doors.csv": standard_csv(IDS4),
            "src/broken.py": "def broken(:\n    pass\n",
            "src/ok.c": "/** @satisfies SSY-LLR-001 */\nint ok(void);\n",
        }
        model = build_files(files)
        self.assertEqual(
            [(issue["code"], issue["severity"], issue["file"], issue["line"]) for issue in model["issues"]],
            [("PYTHON_SYNTAX_ERROR", "error", "src/broken.py", 1)],
        )
        self.assertEqual([entry["file"] for entry in model["sources"]["codeFiles"]], ["src/broken.py", "src/ok.c"])
        self.assertEqual([loc["requirementId"] for loc in model["codeLocations"]], ["SSY-LLR-001"])
        self.assertEqual(verify_model(model), [])


class RunJoinSummaryTests(unittest.TestCase):
    def test_all_mapped_cases_passed_and_unmapped_passed_is_overall_passed(self):
        cases = [
            make_case(TID + "test_alpha"),
            make_case(TID + "test_beta"),
            make_case(TID + "test_gamma"),
            make_case("tests/test_req.py::TestReq::test_unmapped"),
            make_case("tests/other.py::test_external"),
        ]
        model = build_with_test_source(make_run(cases))
        verification = model["verification"]
        self.assertEqual(verification["status"], "collected")
        self.assertEqual(verification["cases"][0]["requirementIds"], ["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual(verification["cases"][1]["requirementIds"], ["SSY-LLR-002", "SSY-LLR-003"])
        self.assertEqual(verification["cases"][2]["requirementIds"], ["SSY-LLR-003", "SSY-LLR-004"])
        self.assertEqual(verification["cases"][3]["requirementIds"], [])
        self.assertEqual(verification["cases"][4]["requirementIds"], [])
        self.assertEqual(
            list(verification["cases"][0].keys()),
            [
                "testId", "suite", "classname", "name", "status", "durationSeconds",
                "message", "requirementIds",
            ],
        )
        self.assertEqual(
            verification["summary"],
            {
                "status": "passed",
                "mappedRequirements": IDS4,
                "passedRequirements": IDS4,
                "failedRequirements": [],
                "pendingRequirements": [],
                "testCasesTotal": 5,
                "passed": 5,
                "failed": 0,
                "error": 0,
                "skipped": 0,
                "mappedCases": 3,
                "unmappedCases": 2,
            },
        )
        self.assertEqual(verify_model(model), [])

    def test_skipped_and_missing_cases_are_pending(self):
        cases = [
            make_case(TID + "test_alpha"),
            make_case(TID + "test_beta"),
            make_case(TID + "test_gamma", "skipped"),
        ]
        model = build_with_test_source(make_run(cases))
        summary = model["verification"]["summary"]
        self.assertEqual(summary["status"], "incomplete")
        self.assertEqual(summary["passedRequirements"], ["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual(summary["failedRequirements"], [])
        self.assertEqual(summary["pendingRequirements"], ["SSY-LLR-003", "SSY-LLR-004"])
        self.assertEqual(
            (summary["testCasesTotal"], summary["passed"], summary["skipped"], summary["failed"], summary["error"]),
            (3, 2, 1, 0, 0),
        )
        self.assertEqual((summary["mappedCases"], summary["unmappedCases"]), (3, 0))
        self.assertEqual(verify_model(model), [])

        # Missing gamma entirely: 003 has only beta (passed) but gamma is
        # statically linked and has no result, so 003 and 004 remain pending.
        cases = [make_case(TID + "test_alpha"), make_case(TID + "test_beta")]
        model = build_with_test_source(make_run(cases))
        summary = model["verification"]["summary"]
        self.assertEqual(summary["status"], "incomplete")
        self.assertEqual(summary["passedRequirements"], ["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual(summary["pendingRequirements"], ["SSY-LLR-003", "SSY-LLR-004"])
        self.assertEqual((summary["testCasesTotal"], summary["passed"], summary["mappedCases"], summary["unmappedCases"]), (2, 2, 2, 0))
        self.assertEqual(verify_model(model), [])

    def test_any_failed_or_error_mapped_case_fails_requirement(self):
        cases = [
            make_case(TID + "test_alpha", "failed", message="boom"),
            make_case(TID + "test_beta", "error", message="exploded"),
            make_case(TID + "test_gamma"),
            make_case("tests/test_req.py::TestReq::test_unmapped"),
        ]
        model = build_with_test_source(make_run(cases))
        summary = model["verification"]["summary"]
        self.assertEqual(summary["status"], "failed")
        self.assertEqual(summary["mappedRequirements"], IDS4)
        self.assertEqual(summary["passedRequirements"], ["SSY-LLR-004"])
        self.assertEqual(summary["failedRequirements"], ["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003"])
        self.assertEqual(summary["pendingRequirements"], [])
        self.assertEqual(
            (summary["testCasesTotal"], summary["passed"], summary["failed"], summary["error"], summary["skipped"]),
            (4, 2, 1, 1, 0),
        )
        self.assertEqual((summary["mappedCases"], summary["unmappedCases"]), (3, 1))
        self.assertEqual(verify_model(model), [])

    def test_passed_plus_skipped_on_same_requirement_is_pending(self):
        source = '''def test_one():
    """@verifies SSY-LLR-001"""

def test_two():
    """@verifies SSY-LLR-001"""
'''
        run = make_run(
            [
                make_case("tests/test_req.py::test_one", "passed"),
                make_case("tests/test_req.py::test_two", "skipped"),
            ]
        )
        model = build_with_test_source(run, source=source)
        summary = model["verification"]["summary"]
        self.assertEqual(summary["status"], "incomplete")
        self.assertEqual(summary["passedRequirements"], [])
        self.assertEqual(summary["failedRequirements"], [])
        self.assertEqual(summary["pendingRequirements"], ["SSY-LLR-001"])
        self.assertEqual((summary["passed"], summary["skipped"], summary["mappedCases"]), (1, 1, 2))
        self.assertEqual(verify_model(model), [])

    def test_unmapped_passing_tests_never_verify_requirements(self):
        # No static links at all: a passing run is still "no-tests".
        files = {
            "requirements/llr.doors.csv": standard_csv(IDS4),
            "src/prod.py": '"""@satisfies SSY-LLR-001"""\ndef prod():\n    pass\n',
        }
        run = make_run(
            [
                make_case("tests/test_none.py::test_a"),
                make_case("tests/test_none.py::test_b"),
            ]
        )
        model = build_files(files, verification_run=run)
        verification = model["verification"]
        self.assertEqual(verification["status"], "collected")
        self.assertEqual(verification["links"], [])
        self.assertEqual([case["requirementIds"] for case in verification["cases"]], [[], []])
        self.assertEqual(
            verification["summary"],
            {
                "status": "no-tests",
                "mappedRequirements": [],
                "passedRequirements": [],
                "failedRequirements": [],
                "pendingRequirements": [],
                "testCasesTotal": 2,
                "passed": 2,
                "failed": 0,
                "error": 0,
                "skipped": 0,
                "mappedCases": 0,
                "unmappedCases": 2,
            },
        )
        self.assertEqual(verify_model(model), [])

        # Static links exist but the run only contains unmapped passing tests.
        run = make_run(
            [
                make_case("tests/other.py::test_unmapped_1"),
                make_case("tests/other.py::test_unmapped_2"),
            ]
        )
        model = build_with_test_source(run)
        summary = model["verification"]["summary"]
        self.assertEqual(summary["status"], "incomplete")
        self.assertEqual(summary["mappedRequirements"], IDS4)
        self.assertEqual(summary["passedRequirements"], [])
        self.assertEqual(summary["failedRequirements"], [])
        self.assertEqual(summary["pendingRequirements"], IDS4)
        self.assertEqual((summary["passed"], summary["mappedCases"], summary["unmappedCases"]), (2, 0, 2))
        self.assertEqual([case["requirementIds"] for case in model["verification"]["cases"]], [[], []])
        self.assertEqual(verify_model(model), [])

    def test_unmapped_failed_case_makes_overall_failed_without_failing_requirements(self):
        run = make_run(
            [
                make_case(TID + "test_alpha"),
                make_case(TID + "test_beta"),
                make_case(TID + "test_gamma"),
                make_case("tests/other.py::test_unmapped", "failed"),
            ]
        )
        model = build_with_test_source(run)
        summary = model["verification"]["summary"]
        self.assertEqual(summary["status"], "failed")
        self.assertEqual(summary["passedRequirements"], IDS4)
        self.assertEqual(summary["failedRequirements"], [])
        self.assertEqual(summary["pendingRequirements"], [])
        self.assertEqual((summary["passed"], summary["failed"], summary["mappedCases"], summary["unmappedCases"]), (3, 1, 3, 1))
        self.assertEqual(verify_model(model), [])

    def test_run_optional_fields_normalization_and_bounded_message(self):
        long_message = "m" * 5000
        run = make_run(
            [
                make_case(TID + "test_alpha", "passed", durationSeconds=0.125, message=long_message),
                make_case(TID + "test_beta", "passed", durationSeconds=None, message=None),
                {
                    "testId": TID + "test_gamma",
                    "status": "passed",
                },
            ],
            junitSha256="d" * 64,
            repository="owner/repo",
            ref="refs/heads/main",
            runId=98765,
            runAttempt=2,
        )
        model = build_with_test_source(run)
        verification = model["verification"]
        self.assertEqual(
            list(verification["run"].keys()),
            [
                "schemaVersion", "reportSha256", "junitSha256", "metadataSha256", "sourceDigest",
                "commit", "repository", "ref", "producer", "workflow", "job", "runnerOs",
                "pythonVersion", "runId", "runAttempt", "generatedAt",
            ],
        )
        run_block = verification["run"]
        self.assertEqual(run_block["runId"], "98765")
        self.assertEqual(run_block["runAttempt"], "2")
        self.assertEqual(run_block["junitSha256"], "d" * 64)
        self.assertEqual(run_block["repository"], "owner/repo")
        self.assertEqual(run_block["ref"], "refs/heads/main")
        cases = verification["cases"]
        self.assertEqual(len(cases[0]["message"]), 2000)
        self.assertEqual(cases[0]["message"], "m" * 2000)
        self.assertEqual(cases[0]["durationSeconds"], 0.125)
        self.assertIsNone(cases[1]["durationSeconds"])
        self.assertEqual(cases[1]["message"], "")
        self.assertEqual(cases[2]["suite"], "")
        self.assertEqual(cases[2]["classname"], "tests/test_req.py::TestReq")
        self.assertEqual(cases[2]["name"], "test_gamma")
        self.assertIsNone(cases[2]["durationSeconds"])
        self.assertEqual(verification["summary"]["status"], "passed")
        self.assertEqual(verify_model(model), [])

    def test_run_without_optional_fields_omits_them(self):
        model = build_with_test_source(
            make_run([make_case(TID + "test_alpha"), make_case(TID + "test_beta")])
        )
        run_block = model["verification"]["run"]
        for key in ("junitSha256", "repository", "ref"):
            self.assertNotIn(key, run_block)
        self.assertEqual(verify_model(model), [])


class InvalidRunInputTests(unittest.TestCase):
    def setUp(self):
        self.base = make_run(
            [
                make_case(TID + "test_alpha"),
                make_case(TID + "test_beta"),
                make_case(TID + "test_gamma"),
            ]
        )

    def assertInvalid(self, mutate, needle: str):
        run = copy.deepcopy(self.base)
        mutate(run)
        with self.assertRaises(InputError) as ctx:
            build_with_test_source(run)
        self.assertIn(needle, str(ctx.exception))

    def test_invalid_run_fields(self):
        self.assertInvalid(lambda run: run.pop("schemaVersion"), "schemaVersion")
        self.assertInvalid(lambda run: run.__setitem__("schemaVersion", "other/v1"), "schemaVersion")
        self.assertInvalid(lambda run: run.__setitem__("reportSha256", "A" * 64), "reportSha256")
        self.assertInvalid(lambda run: run.pop("metadataSha256"), "metadataSha256")
        self.assertInvalid(lambda run: run.__setitem__("sourceDigest", "c" * 64), "sourceDigest")
        self.assertInvalid(lambda run: run.__setitem__("junitSha256", "xyz"), "junitSha256")
        self.assertInvalid(lambda run: run.__setitem__("commit", ""), "commit")
        self.assertInvalid(lambda run: run.__setitem__("producer", 12), "producer")
        self.assertInvalid(lambda run: run.__setitem__("workflow", ""), "workflow")
        self.assertInvalid(lambda run: run.__setitem__("job", None), "job")
        self.assertInvalid(lambda run: run.__setitem__("runnerOs", ""), "runnerOs")
        self.assertInvalid(lambda run: run.__setitem__("pythonVersion", " "), "pythonVersion")
        self.assertInvalid(lambda run: run.__setitem__("runId", True), "runId")
        self.assertInvalid(lambda run: run.__setitem__("runAttempt", []), "runAttempt")
        self.assertInvalid(lambda run: run.__setitem__("generatedAt", "2026-11-18 00:00:00"), "generatedAt")
        self.assertInvalid(lambda run: run.__setitem__("generatedAt", "2026-13-40T00:00:00Z"), "generatedAt")
        self.assertInvalid(lambda run: run.__setitem__("repository", ""), "repository")
        self.assertInvalid(lambda run: run.__setitem__("ref", 42), "ref")
        self.assertInvalid(lambda run: run.__setitem__("cases", "nope"), "cases: expected an array")

    def test_invalid_run_cases(self):
        self.assertInvalid(lambda run: run["cases"].__setitem__(0, "not-an-object"), "cases[0]")
        self.assertInvalid(lambda run: run["cases"][0].pop("testId"), "cases[0].testId")
        self.assertInvalid(lambda run: run["cases"][0].__setitem__("testId", ""), "cases[0].testId")
        self.assertInvalid(lambda run: run["cases"][0].__setitem__("testId", "t" * 513), "maximum length 512")
        self.assertInvalid(lambda run: run["cases"].append(copy.deepcopy(run["cases"][0])), "duplicate testId")
        self.assertInvalid(lambda run: run["cases"][0].__setitem__("status", "bogus"), "cases[0].status")
        self.assertInvalid(lambda run: run["cases"][0].pop("status"), "cases[0].status")
        self.assertInvalid(lambda run: run["cases"][0].__setitem__("durationSeconds", -0.1), "durationSeconds")
        self.assertInvalid(lambda run: run["cases"][0].__setitem__("durationSeconds", float("nan")), "durationSeconds")
        self.assertInvalid(lambda run: run["cases"][0].__setitem__("durationSeconds", float("inf")), "durationSeconds")
        self.assertInvalid(lambda run: run["cases"][0].__setitem__("durationSeconds", True), "durationSeconds")
        self.assertInvalid(lambda run: run["cases"][0].__setitem__("message", {"x": 1}), "message")
        self.assertInvalid(lambda run: run["cases"][0].__setitem__("suite", 5), "suite")
        self.assertInvalid(lambda run: run["cases"][0].__setitem__("classname", "c" * 513), "classname")
        self.assertInvalid(lambda run: run["cases"][0].__setitem__("name", ""), "name")
        self.assertInvalid(lambda run: run["cases"][0].__setitem__("name", 3), "name")

    def test_missing_cases_and_non_mapping_run(self):
        with self.assertRaises(InputError) as ctx:
            build_with_test_source([])  # type: ignore[arg-type]
        self.assertIn("expected a JSON object", str(ctx.exception))
        with self.assertRaises(InputError) as ctx:
            build_with_test_source("not a mapping")  # type: ignore[arg-type]
        self.assertIn("expected a JSON object", str(ctx.exception))


class CliVerificationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="tw-verification-cli-")
        self.root = Path(self._tmp.name)
        self.ws = self.root / "ws"
        self._write("requirements/llr.doors.csv", standard_csv(IDS4))
        self._write("tests/test_req.py", REQ_TEST_SOURCE)
        self.run_data = make_run(
            [
                make_case(TID + "test_alpha"),
                make_case(TID + "test_beta"),
                make_case(TID + "test_gamma"),
            ]
        )
        self.run_path = self.root / "run.json"
        self.run_path.write_text(json.dumps(self.run_data), encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, relative: str, content: str) -> Path:
        target = self.ws / Path(*relative.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))
        return target

    def test_build_verify_and_exports_with_verification_run(self):
        model_path = self.root / "model.json"
        code, out, err = run_cli(
            [
                "build", "--workspace", str(self.ws), "--out", str(model_path),
                "--verification-run", str(self.run_path), "--generated-at", FIXED_TIME,
            ]
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Verification: collected (passed)", out)
        self.assertIn("3 case(s)", out)
        model = load_model(model_path)
        self.assertEqual(model["verification"]["status"], "collected")
        self.assertEqual(model["verification"]["summary"]["status"], "passed")
        self.assertEqual(model["verification"]["links"][0]["testId"], TID + "test_alpha")

        code, out, err = run_cli(["verify", "--model", str(model_path)])
        self.assertEqual(code, 0, err)
        self.assertIn("OK:", out)
        self.assertIn("Verification: collected (passed)", out)

        csv_path = self.root / "trace.csv"
        code, out, err = run_cli(["export-csv", "--model", str(model_path), "--out", str(csv_path)])
        self.assertEqual(code, 0, err)
        self.assertTrue(csv_path.is_file())
        html_path = self.root / "audit.html"
        code, out, err = run_cli(["export-html", "--model", str(model_path), "--out", str(html_path)])
        self.assertEqual(code, 0, err)
        self.assertTrue(html_path.is_file())

    def test_build_without_run_static_links_not_collected(self):
        model_path = self.root / "static.json"
        code, out, err = run_cli(
            ["build", "--workspace", str(self.ws), "--out", str(model_path), "--generated-at", FIXED_TIME]
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Verification: not-collected (not-collected)", out)
        model = load_model(model_path)
        self.assertEqual(model["verification"]["status"], "not-collected")
        self.assertIsNone(model["verification"]["run"])
        self.assertEqual(model["verification"]["summary"]["pendingRequirements"], IDS4)

    def test_build_cli_errors_for_missing_or_invalid_run_file(self):
        out_path = self.root / "should-not-exist.json"
        code, out, err = run_cli(
            ["build", "--workspace", str(self.ws), "--out", str(out_path), "--verification-run", str(self.root / "missing.json")]
        )
        self.assertEqual(code, 2)
        self.assertFalse(out_path.exists())
        self.assertIn("cannot read verification run", err)

        bad_json = self.root / "bad.json"
        bad_json.write_text("{not json", encoding="utf-8")
        code, out, err = run_cli(
            ["build", "--workspace", str(self.ws), "--out", str(out_path), "--verification-run", str(bad_json)]
        )
        self.assertEqual(code, 2)
        self.assertFalse(out_path.exists())
        self.assertIn("not valid strict JSON", err)

        array_json = self.root / "array.json"
        array_json.write_text("[]", encoding="utf-8")
        code, out, err = run_cli(
            ["build", "--workspace", str(self.ws), "--out", str(out_path), "--verification-run", str(array_json)]
        )
        self.assertEqual(code, 2)
        self.assertFalse(out_path.exists())
        self.assertIn("must contain a JSON object", err)

        bad_run = make_run([make_case(TID + "test_alpha")], reportSha256="zz")
        bad_path = self.root / "bad-run.json"
        bad_path.write_text(json.dumps(bad_run), encoding="utf-8")
        code, out, err = run_cli(
            ["build", "--workspace", str(self.ws), "--out", str(out_path), "--verification-run", str(bad_path)]
        )
        self.assertEqual(code, 2)
        self.assertFalse(out_path.exists())
        self.assertIn("invalid verification run", err)
        self.assertIn("reportSha256", err)

    def test_cli_verify_rejects_tampered_summary(self):
        model_path = self.root / "model.json"
        code, out, err = run_cli(
            [
                "build", "--workspace", str(self.ws), "--out", str(model_path),
                "--verification-run", str(self.run_path), "--generated-at", FIXED_TIME,
            ]
        )
        self.assertEqual(code, 0, err)
        tampered = load_model(model_path)
        tampered["verification"]["summary"]["status"] = "incomplete"
        bad_path = self.root / "tampered.json"
        bad_path.write_text(json.dumps(tampered), encoding="utf-8")
        code, out, err = run_cli(["verify", "--model", str(bad_path)])
        self.assertEqual(code, 1)
        self.assertIn("FAILED:", err)
        self.assertIn("verification.summary.status", err)

    def test_cli_build_with_separate_verification_workspace(self):
        prod_ws = self.root / "prod-only"
        full_tree = self.root / "full-source-tree"
        prod_file = '"""@satisfies SSY-LLR-001"""\ndef prod():\n    pass\n'
        hidden_test = '''class TestHidden:
    def test_hidden(self):
        """@verifies SSY-LLR-001"""
        pass
'''
        placements = {
            prod_ws: {
                "requirements/llr.doors.csv": standard_csv(["SSY-LLR-001"]),
                "src/prod.py": prod_file,
            },
            full_tree: {
                "requirements/llr.doors.csv": standard_csv(["SSY-LLR-001"]),
                "src/prod.py": prod_file,
                "tests/test_hidden.py": hidden_test,
                "tests/helpers.py": 'def helper():\n    """@verifies SSY-LLR-001"""\n',
            },
        }
        for base, tree in placements.items():
            for rel, content in tree.items():
                target = base / Path(*rel.split("/"))
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content.encode("utf-8"))
        run_data = make_run(
            [make_case("tests/test_hidden.py::TestHidden::test_hidden")]
        )
        run_path = self.root / "separate-run.json"
        run_path.write_text(json.dumps(run_data), encoding="utf-8")
        model_path = self.root / "separate-model.json"
        code, out, err = run_cli(
            [
                "build", "--workspace", str(prod_ws), "--out", str(model_path),
                "--verification-run", str(run_path),
                "--verification-workspace", str(full_tree),
                "--generated-at", FIXED_TIME,
            ]
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Verification: collected (passed)", out)
        model = load_model(model_path)
        self.assertEqual([entry["file"] for entry in model["sources"]["codeFiles"]], ["src/prod.py"])
        self.assertEqual(list(model["codeContents"]), ["src/prod.py"])
        self.assertEqual(
            [entry["file"] for entry in model["sources"]["verificationFiles"]],
            ["tests/helpers.py", "tests/test_hidden.py"],
        )
        self.assertEqual(
            [issue["code"] for issue in model["issues"]], ["VERIFICATION_NOT_TEST"]
        )
        self.assertEqual(
            [(link["testId"], link["requirementId"]) for link in model["verification"]["links"]],
            [("tests/test_hidden.py::TestHidden::test_hidden", "SSY-LLR-001")],
        )
        self.assertEqual(model["verification"]["summary"]["status"], "passed")
        self.assertEqual(model["verification"]["summary"]["passedRequirements"], ["SSY-LLR-001"])
        self.assertEqual(model["stats"]["validLocations"], 1)
        self.assertEqual(model["stats"]["covered"], 1)
        self.assertEqual(verify_model(model), [])
        code, out, err = run_cli(["verify", "--model", str(model_path)])
        self.assertEqual(code, 0, err)

        code, out, err = run_cli(
            [
                "build", "--workspace", str(prod_ws), "--out", str(self.root / "never.json"),
                "--verification-workspace", str(self.root / "no-such-tree"),
            ]
        )
        self.assertEqual(code, 2)
        self.assertIn("verification workspace does not exist", err)


class StrictVerifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run = make_run(
            [
                make_case(TID + "test_alpha"),
                make_case(TID + "test_beta"),
                make_case(TID + "test_gamma"),
            ],
            junitSha256="d" * 64,
            repository="owner/repo",
            ref="refs/heads/main",
        )
        cls.model = build_with_test_source(run)
        cls.cases = []

    def assertTamper(self, name: str, mutate, needle: str):
        bad = copy.deepcopy(self.model)
        mutate(bad)
        errors = verify_model(bad)
        self.assertTrue(errors, f"{name}: expected verifier errors")
        self.assertTrue(any(needle in error for error in errors), f"{name}: {needle!r} not in {errors!r}")

    def test_valid_model_has_no_errors_and_stats_unchanged(self):
        self.assertEqual(verify_model(self.model), [])
        self.assertEqual(verify_model(copy.deepcopy(self.model)), [])
        self.assertEqual(len(self.model["verification"]["links"]), 6)
        self.assertEqual(len(self.model["verification"]["cases"]), 3)

    def test_top_level_and_status_tampering(self):
        self.assertTamper("not-object", lambda m: m.__setitem__("verification", []), "must be an object")
        self.assertTamper(
            "schema", lambda m: m["verification"].__setitem__("schemaVersion", "traceweave.verification/v2"),
            "verification.schemaVersion",
        )
        self.assertTamper("status", lambda m: m["verification"].__setitem__("status", "weird"), "verification.status")
        self.assertTamper("collected-no-run", lambda m: m["verification"].__setitem__("run", None), "verification.run")
        self.assertTamper(
            "not-collected-with-run",
            lambda m: m["verification"].__setitem__("status", "not-collected"),
            "verification.run",
        )
        self.assertTamper("missing-key", lambda m: m["verification"].pop("summary"), "missing required key")
        self.assertTamper("extra-key", lambda m: m["verification"].__setitem__("notes", {}), "unexpected key")

    def test_link_tampering(self):
        self.assertTamper(
            "duplicate-link", lambda m: m["verification"]["links"].append(copy.deepcopy(m["verification"]["links"][0])),
            "duplicate verification link",
        )
        self.assertTamper(
            "orphan-requirement",
            lambda m: m["verification"]["links"][0].__setitem__("requirementId", "SSY-LLR-404"),
            "not declared",
        )
        self.assertTamper(
            "wrong-tag", lambda m: m["verification"]["links"][0].__setitem__("tag", "@satisfies"), "tag"
        )
        self.assertTamper(
            "undeclared-file",
            lambda m: m["verification"]["links"][0].__setitem__("file", "src/not-scanned.py"),
            "not listed in sources.codeFiles",
        )
        self.assertTamper(
            "bad-anchor", lambda m: m["verification"]["links"][0].__setitem__("anchorLine", 0), "anchorLine"
        )
        self.assertTamper(
            "bool-anchor", lambda m: m["verification"]["links"][0].__setitem__("anchorLine", True), "anchorLine"
        )
        self.assertTamper(
            "long-testid", lambda m: m["verification"]["links"][0].__setitem__("testId", "t" * 513), "testId: exceeds"
        )
        self.assertTamper(
            "empty-symbol", lambda m: m["verification"]["links"][0].__setitem__("symbol", ""), "symbol"
        )
        self.assertTamper("missing-link-key", lambda m: m["verification"]["links"][0].pop("signature"), "missing required key")
        self.assertTamper("extra-link-key", lambda m: m["verification"]["links"][0].__setitem__("note", "x"), "unexpected key")

    def test_case_tampering(self):
        self.assertTamper(
            "duplicate-case",
            lambda m: m["verification"]["cases"].append(copy.deepcopy(m["verification"]["cases"][0])),
            "duplicate testId",
        )
        self.assertTamper(
            "bad-status", lambda m: m["verification"]["cases"][0].__setitem__("status", "bogus"), "status: expected one of"
        )
        self.assertTamper(
            "negative-duration",
            lambda m: m["verification"]["cases"][0].__setitem__("durationSeconds", -1),
            "durationSeconds",
        )
        self.assertTamper(
            "nan-duration",
            lambda m: m["verification"]["cases"][0].__setitem__("durationSeconds", math.nan),
            "durationSeconds",
        )
        self.assertTamper(
            "bool-duration",
            lambda m: m["verification"]["cases"][0].__setitem__("durationSeconds", False),
            "durationSeconds",
        )
        self.assertTamper(
            "long-message",
            lambda m: m["verification"]["cases"][0].__setitem__("message", "x" * 2001),
            "message: exceeds maximum length",
        )
        self.assertTamper(
            "wrong-requirementIds",
            lambda m: m["verification"]["cases"][0].__setitem__("requirementIds", []),
            "requirementIds: stored",
        )
        self.assertTamper(
            "unsorted-requirementIds",
            lambda m: m["verification"]["cases"][0].__setitem__("requirementIds", ["SSY-LLR-002", "SSY-LLR-001"]),
            "sorted unique",
        )
        self.assertTamper(
            "duplicate-requirementIds",
            lambda m: m["verification"]["cases"][0].__setitem__("requirementIds", ["SSY-LLR-001", "SSY-LLR-001"]),
            "duplicate requirement ID",
        )
        self.assertTamper(
            "extra-case-key", lambda m: m["verification"]["cases"][0].__setitem__("file", "x"), "unexpected key"
        )
        self.assertTamper("missing-case-key", lambda m: m["verification"]["cases"][0].pop("name"), "missing required key")

    def test_run_tampering(self):
        self.assertTamper(
            "report-hash", lambda m: m["verification"]["run"].__setitem__("reportSha256", "A" * 64), "reportSha256"
        )
        self.assertTamper(
            "metadata-hash", lambda m: m["verification"]["run"].__setitem__("metadataSha256", "abc"), "metadataSha256"
        )
        self.assertTamper(
            "source-digest",
            lambda m: m["verification"]["run"].__setitem__("sourceDigest", "c" * 64),
            "sourceDigest",
        )
        self.assertTamper(
            "junit-hash", lambda m: m["verification"]["run"].__setitem__("junitSha256", "nope"), "junitSha256"
        )
        self.assertTamper(
            "generated-at", lambda m: m["verification"]["run"].__setitem__("generatedAt", "yesterday"), "generatedAt"
        )
        self.assertTamper("empty-commit", lambda m: m["verification"]["run"].__setitem__("commit", ""), "commit")
        self.assertTamper(
            "integer-runId", lambda m: m["verification"]["run"].__setitem__("runId", 7), "runId"
        )
        self.assertTamper(
            "empty-repository", lambda m: m["verification"]["run"].__setitem__("repository", ""), "repository"
        )
        self.assertTamper(
            "long-ref", lambda m: m["verification"]["run"].__setitem__("ref", "r" * 513), "ref"
        )
        self.assertTamper("missing-run-key", lambda m: m["verification"]["run"].pop("job"), "missing required key")
        self.assertTamper("extra-run-key", lambda m: m["verification"]["run"].__setitem__("extra", "x"), "unexpected key")
        self.assertTamper(
            "wrong-run-schema", lambda m: m["verification"]["run"].__setitem__("schemaVersion", "x"), "schemaVersion"
        )
        self.assertTamper("run-not-object", lambda m: m["verification"].__setitem__("run", "x"), "verification.run")

    def test_summary_tampering(self):
        self.assertTamper(
            "summary-status",
            lambda m: m["verification"]["summary"].__setitem__("status", "incomplete"),
            "verification.summary.status: stored",
        )
        self.assertTamper(
            "summary-passed-requirements",
            lambda m: m["verification"]["summary"].__setitem__("passedRequirements", ["SSY-LLR-001"]),
            "verification.summary.passedRequirements: stored",
        )
        self.assertTamper(
            "summary-pending-requirements",
            lambda m: m["verification"]["summary"].__setitem__("pendingRequirements", ["SSY-LLR-004"]),
            "verification.summary.pendingRequirements: stored",
        )
        self.assertTamper(
            "summary-mapped",
            lambda m: m["verification"]["summary"].__setitem__("mappedRequirements", ["SSY-LLR-001"]),
            "verification.summary.mappedRequirements: stored",
        )
        self.assertTamper(
            "summary-passed-count",
            lambda m: m["verification"]["summary"].__setitem__("passed", 99),
            "verification.summary.passed: stored",
        )
        self.assertTamper(
            "summary-total-count",
            lambda m: m["verification"]["summary"].__setitem__("testCasesTotal", 2),
            "verification.summary.testCasesTotal: stored",
        )
        self.assertTamper(
            "summary-mapped-cases",
            lambda m: m["verification"]["summary"].__setitem__("mappedCases", 2),
            "verification.summary.mappedCases: stored",
        )
        self.assertTamper(
            "summary-negative",
            lambda m: m["verification"]["summary"].__setitem__("skipped", -1),
            "expected a non-negative integer",
        )
        self.assertTamper(
            "summary-type",
            lambda m: m["verification"]["summary"].__setitem__("mappedRequirements", "SSY-LLR-001"),
            "expected an array",
        )
        self.assertTamper("summary-missing", lambda m: m["verification"]["summary"].pop("error"), "missing required key")
        self.assertTamper(
            "summary-extra", lambda m: m["verification"]["summary"].__setitem__("notes", []), "unexpected key"
        )
        self.assertTamper(
            "not-collected-with-cases",
            lambda m: (
                m["verification"].__setitem__("status", "not-collected"),
                m["verification"].__setitem__("run", None),
            ),
            "must be empty when verification.status is 'not-collected'",
        )

    def test_old_model_without_verification_still_valid(self):
        for key in ("verification",):
            legacy = copy.deepcopy(self.model)
            legacy.pop(key)
            self.assertEqual(verify_model(legacy), [])

    def test_old_model_without_verification_or_polyglot_files(self):
        files = {
            "requirements/llr.doors.csv": standard_csv(IDS4),
            "src/a.c": "/** @satisfies SSY-LLR-001 */\nint a(void);\n",
        }
        model = build_files(files)
        self.assertEqual(verify_model(model), [])
        self.assertNotIn("verification", model)


class VerificationWorkspaceTests(unittest.TestCase):
    """Ingestion stages production files separately; tests come from the snapshot."""

    PROD = '"""@satisfies SSY-LLR-001"""\ndef prod():\n    pass\n'
    HIDDEN_TEST = '''class TestHidden:
    def test_hidden(self):
        """@verifies SSY-LLR-001
        @verifies SSY-LLR-002
        """
        pass

def test_top():
    """@verifies SSY-LLR-003"""
'''
    RUN = make_run(
        [
            make_case("tests/test_hidden.py::TestHidden::test_hidden"),
            make_case("tests/test_hidden.py::test_top"),
        ]
    )

    def prod_only(self):
        return {
            "requirements/llr.doors.csv": standard_csv(IDS4),
            "src/prod.py": self.PROD,
        }

    def test_links_come_from_extra_workspace_without_touching_code_views(self):
        model = build_files(
            self.prod_only(),
            verification_run=self.RUN,
            verification_files={"tests/test_hidden.py": self.HIDDEN_TEST},
        )
        # Only the staged production file is a model code file.
        self.assertEqual(
            [(entry["file"], entry["language"]) for entry in model["sources"]["codeFiles"]],
            [("src/prod.py", "python")],
        )
        self.assertEqual(list(model["codeContents"]), ["src/prod.py"])
        self.assertEqual([loc["symbol"] for loc in model["codeLocations"]], ["prod"])
        self.assertEqual(model["stats"]["requirements"], 4)
        self.assertEqual(model["stats"]["covered"], 1)
        self.assertEqual(model["stats"]["gaps"], 3)
        self.assertEqual(model["stats"]["validLocations"], 1)
        self.assertEqual(model["stats"]["issues"], 0)
        self.assertEqual(
            model["sources"]["verificationFiles"],
            [
                {
                    "file": "tests/test_hidden.py",
                    "sha256": hashlib.sha256(self.HIDDEN_TEST.encode("utf-8")).hexdigest(),
                    "language": "python",
                }
            ],
        )
        verification = model["verification"]
        self.assertEqual(verification["status"], "collected")
        self.assertEqual(
            [(link["testId"], link["requirementId"], link["file"]) for link in verification["links"]],
            [
                ("tests/test_hidden.py::TestHidden::test_hidden", "SSY-LLR-001", "tests/test_hidden.py"),
                ("tests/test_hidden.py::TestHidden::test_hidden", "SSY-LLR-002", "tests/test_hidden.py"),
                ("tests/test_hidden.py::test_top", "SSY-LLR-003", "tests/test_hidden.py"),
            ],
        )
        summary = verification["summary"]
        self.assertEqual(summary["status"], "passed")
        self.assertEqual(summary["mappedRequirements"], ["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003"])
        self.assertEqual(summary["passedRequirements"], ["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003"])
        self.assertEqual(summary["pendingRequirements"], [])
        self.assertEqual(summary["mappedCases"], 2)
        self.assertEqual(verify_model(model), [])

    def test_satisfies_in_extra_workspace_is_ignored(self):
        extra = {
            "tests/test_hidden.py": self.HIDDEN_TEST,
            "src/extra_prod.py": '"""@satisfies SSY-LLR-004"""\ndef extra():\n    pass\n',
            "src/extra_empty.py": '"""@satisfies"""\n# @verifies SSY-LLR-001\nx = 1\n',
        }
        model = build_files(
            self.prod_only(),
            verification_run=self.RUN,
            verification_files=extra,
        )
        self.assertEqual(
            [entry["file"] for entry in model["sources"]["codeFiles"]], ["src/prod.py"]
        )
        self.assertEqual([loc["symbol"] for loc in model["codeLocations"]], ["prod"])
        codes = [issue["code"] for issue in model["issues"]]
        # The extra file's @satisfies tags never produce locations or
        # EMPTY_SATISFIES/UNATTACHED_ANNOTATION issues; its leading @verifies
        # comment sits in a non-test file (src/extra_empty.py).
        self.assertEqual(codes, ["VERIFICATION_NOT_TEST"])
        self.assertNotIn("EMPTY_SATISFIES", codes)
        self.assertNotIn("UNATTACHED_ANNOTATION", codes)
        self.assertEqual(model["verification"]["links"][0]["file"], "tests/test_hidden.py")
        self.assertEqual(verify_model(model), [])

    def test_extra_workspace_issues_are_reported_without_links_or_locations(self):
        extra_test = '''"""@verifies SSY-LLR-001"""

def helper():
    """@verifies SSY-LLR-002"""

def test_orphan():
    """@verifies SSY-LLR-999"""

def test_empty():
    """@verifies"""
'''
        extra_prod = 'def use():\n    """@verifies SSY-LLR-001"""\n'
        model = build_files(
            self.prod_only(),
            verification_files={
                "tests/test_more.py": extra_test,
                "src/extra_non_test.py": extra_prod,
            },
        )
        self.assertEqual([loc["symbol"] for loc in model["codeLocations"]], ["prod"])
        self.assertEqual(list(model["codeContents"]), ["src/prod.py"])
        codes = sorted(issue["code"] for issue in model["issues"])
        self.assertEqual(
            codes,
            sorted(
                [
                    "INVALID_VERIFIES_LOCATION",
                    "INVALID_VERIFIES_LOCATION",
                    "ORPHAN_VERIFICATION",
                    "EMPTY_VERIFIES",
                    "VERIFICATION_NOT_TEST",
                ]
            ),
        )
        verification = model["verification"]
        self.assertEqual(verification["status"], "not-collected")
        self.assertEqual(verification["links"], [])
        self.assertEqual(verification["summary"]["status"], "not-collected")
        self.assertEqual(
            [entry["file"] for entry in model["sources"]["verificationFiles"]],
            ["src/extra_non_test.py", "tests/test_more.py"],
        )
        self.assertEqual(verify_model(model), [])

    def test_overlapping_paths_are_not_scanned_twice(self):
        files = self.prod_only()
        files["tests/test_hidden.py"] = self.HIDDEN_TEST
        model = build_files(
            files,
            verification_run=self.RUN,
            verification_files={
                "tests/test_hidden.py": self.HIDDEN_TEST,
                "src/prod.py": self.PROD,
            },
        )
        self.assertEqual(
            sorted(entry["file"] for entry in model["sources"]["codeFiles"]),
            ["src/prod.py", "tests/test_hidden.py"],
        )
        self.assertNotIn("verificationFiles", model["sources"])
        self.assertEqual(
            [(link["testId"], link["requirementId"]) for link in model["verification"]["links"]],
            [
                ("tests/test_hidden.py::TestHidden::test_hidden", "SSY-LLR-001"),
                ("tests/test_hidden.py::TestHidden::test_hidden", "SSY-LLR-002"),
                ("tests/test_hidden.py::test_top", "SSY-LLR-003"),
            ],
        )
        self.assertEqual(model["issues"], [])
        self.assertEqual(verify_model(model), [])

    def test_verification_files_sources_tampering_is_rejected(self):
        model = build_files(
            self.prod_only(),
            verification_run=self.RUN,
            verification_files={"tests/test_hidden.py": self.HIDDEN_TEST},
        )
        self.assertEqual(verify_model(model), [])
        # Removing the external-file provenance makes link files undeclared.
        bad = copy.deepcopy(model)
        bad["sources"].pop("verificationFiles")
        errors = verify_model(bad)
        self.assertTrue(
            any("not listed in sources.codeFiles or sources.verificationFiles" in e for e in errors),
            errors,
        )
        # Duplicate entry, bad hash, and overlap with codeFiles are all rejected.
        bad = copy.deepcopy(model)
        bad["sources"]["verificationFiles"].append(copy.deepcopy(bad["sources"]["verificationFiles"][0]))
        errors = verify_model(bad)
        self.assertTrue(any("duplicate verification file" in e for e in errors), errors)
        bad = copy.deepcopy(model)
        bad["sources"]["verificationFiles"][0]["sha256"] = "xyz"
        errors = verify_model(bad)
        self.assertTrue(any("sources.verificationFiles[0].sha256" in e for e in errors), errors)
        bad = copy.deepcopy(model)
        bad["sources"]["verificationFiles"].append(
            {"file": "src/prod.py", "sha256": "a" * 64, "language": "python"}
        )
        errors = verify_model(bad)
        self.assertTrue(any("already listed in sources.codeFiles" in e for e in errors), errors)

    def test_bad_verification_workspace_root_raises_config_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "requirements").mkdir()
            (root / "requirements/llr.doors.csv").write_bytes(standard_csv(IDS4).encode("utf-8"))
            with self.assertRaises(ConfigError) as ctx:
                build_model(root, EngineConfig(), verification_workspace=root / "missing")
            self.assertIn("verification workspace does not exist", str(ctx.exception))
            file_path = root / "a.txt"
            file_path.write_text("x", encoding="utf-8")
            with self.assertRaises(ConfigError) as ctx:
                build_model(root, EngineConfig(), verification_workspace=file_path)
            self.assertIn("verification workspace is not a directory", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
