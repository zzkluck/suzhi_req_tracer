"""Regression tests for the CI JUnit runner and verification-metadata writer.

Run from the repository root with the standard library only:

    python3 -m unittest discover -s tools/self_management -p 'test_*.py' -v

The tests create small throw-away repositories under the system temp directory
and invoke the command-line entry points in subprocesses for exit-code and
working-directory coverage.  They never modify the real repository's test
suites or tracked files.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from xml.etree import ElementTree as ET


HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
RUNNER = HERE / "unittest_junit.py"
REPORTER = HERE / "make_ci_report.py"

if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402
import make_ci_report as mcr  # noqa: E402
import unittest_junit as uj  # noqa: E402


TIMESTAMP = "2026-12-24T00:00:00.000Z"
SAMPLE_REPO = "example/traceweave"
SAMPLE_COMMIT = "0123456789abcdef0123456789abcdef01234567"


def _write_files(root: Path, files: dict[str, str]) -> None:
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            textwrap.dedent(content).lstrip("\n"),
            encoding="utf-8",
            newline="\n",
        )


def _clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Return a copy of the environment without CI/GitHub controls."""

    env = os.environ.copy()
    for key in list(env):
        if key.startswith("GITHUB_") or key in (
            "TW_CI_REPO_ROOT",
            "PYTHONPATH",
            "RUNNER_OS",
            "PYTHONDONTWRITEBYTECODE",
            "PYTHONIOENCODING",
            "PYTHONUTF8",
        ):
            env.pop(key, None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if extra:
        env.update(extra)
    return env


def _run_script(
    script: Path,
    args: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(cwd),
        env=_clean_env(env),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _new_scratch(prefix: str) -> Path:
    """Create a private scratch directory with inheritable permissions.

    ``tempfile.mkdtemp`` requests mode 0o700; on some restricted Windows
    sandboxes that ACL prevents even the creating user from adding children.
    A plain ``mkdir`` under the system temp directory works everywhere CI and
    local developers run these tests.
    """

    base = Path(tempfile.gettempdir())
    base.mkdir(parents=True, exist_ok=True)
    scratch = base / f"{prefix}{uuid.uuid4().hex[:12]}"
    scratch.mkdir()
    return scratch


def _case_map(root: ET.Element) -> dict[str, ET.Element]:
    cases = root.findall("testcase")
    mapping = {
        f"{case.attrib['classname']}::{case.attrib['name']}": case for case in cases
    }
    if len(mapping) != len(cases):
        raise AssertionError("duplicate testcase identities in JUnit XML")
    return mapping


def _child_tags(case: ET.Element) -> list[str]:
    return [child.tag for child in list(case)]


def _platform_modules():
    """Import the platform's verification parser if it is available."""

    platform_dir = str(REPO_ROOT / "platform")
    if platform_dir not in sys.path:
        sys.path.insert(0, platform_dir)
    try:
        from traceweave_platform import verification as platform_verification
    except Exception as exc:  # pragma: no cover - only when platform code is absent
        raise unittest.SkipTest(f"platform verification parser unavailable: {exc}")
    return platform_verification


def _assert_platform_accepts(
    testcase: unittest.TestCase, junit_path: Path, metadata_path: Path
) -> tuple[list[dict], dict[str, int]]:
    verification = _platform_modules()
    junit_bytes = junit_path.read_bytes()
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    cases = verification.parse_junit_xml(junit_bytes)
    stored, canonical = verification.validate_metadata(
        metadata, hashlib.sha256(junit_bytes).hexdigest()
    )
    testcase.assertEqual(stored["sourceDigest"], metadata["sourceDigest"])
    testcase.assertLessEqual(len(canonical), 256 * 1024)
    return cases, verification.run_counts(cases)


# ---------------------------------------------------------------------------
# Reusable fixture repositories
# ---------------------------------------------------------------------------


def _comprehensive_fixture_files() -> dict[str, str]:
    return {
        "pkg/__init__.py": "",
        "pkg/test_sample.py": '''
            """Fixture module: docstrings deliberately contain XML-sensitive text."""
            import unittest


            class SampleTests(unittest.TestCase):
                """Class docstring with <angle>, & ampersand and "quotes"."""

                def test_pass(self):
                    """Passing <docstring attr="x"> & more."""
                    self.assertEqual(2 + 2, 4)

                def test_fail(self):
                    """Failing docstring must never replace the test name."""
                    self.assertEqual(1, 2, 'values differ: <expected> & "actual"')

                def test_error(self):
                    raise RuntimeError("boom <&> \\x1b[31mred\\x1b[0m and \\x00 nul")

                @unittest.skip("not now: <skip> & never")
                def test_skip(self):
                    self.fail("must not run")

                @unittest.expectedFailure
                def test_xfail(self):
                    self.assertEqual(1, 2, "known problem <xfail>")

                @unittest.expectedFailure
                def test_xpass(self):
                    self.assertTrue(True)

                def test_subtests(self):
                    for index in (0, 1, 2):
                        with self.subTest(index=index):
                            if index in (1, 2):
                                self.fail(f"subtest failure <{index}> & more")

                def test_subtest_mixed(self):
                    with self.subTest(kind="assert"):
                        self.fail("sub-assert <&>")
                    with self.subTest(kind="boom"):
                        raise ValueError("sub-error <&>")

                def test_subtest_skip_then_pass(self):
                    for index in (0, 1):
                        with self.subTest(index=index):
                            if index == 0:
                                self.skipTest("skip subtest zero")
                            self.assertTrue(True)
        ''',
        "pkg/test_fixtures.py": '''
            import unittest


            class ClassSetupFails(unittest.TestCase):
                @classmethod
                def setUpClass(cls):
                    raise RuntimeError("setUpClass exploded <&>")

                def test_never_runs(self):
                    raise AssertionError("must not run")


            class ClassTeardownFails(unittest.TestCase):
                @classmethod
                def tearDownClass(cls):
                    raise RuntimeError("tearDownClass exploded")

                def test_body_ok(self):
                    self.assertTrue(True)


            class FailureThenTeardownError(unittest.TestCase):
                def tearDown(self):
                    raise RuntimeError("tearDown exploded after test")

                def test_assert_then_teardown_error(self):
                    self.assertEqual(1, 2, "body assertion failed")
        ''',
        "pkg/test_setup_module_fail.py": '''
            import unittest


            def setUpModule():
                raise RuntimeError("setUpModule exploded")


            class NeverRuns(unittest.TestCase):
                def test_never_runs(self):
                    raise AssertionError("must not run")
        ''',
        "pkg/test_teardown_module_fail.py": '''
            import unittest


            def tearDownModule():
                raise RuntimeError("tearDownModule exploded")


            class ModuleTest(unittest.TestCase):
                def test_ok(self):
                    self.assertTrue(True)
        ''',
        "pkg/test_import_error.py": '''
            import definitely_missing_module_for_ci_reporting_fixture  # noqa: F401
        ''',
        "pkg/test_syntax_error.py": '''
            def broken(:
                pass
        ''',
        "pkg/test_functions.py": '''
            """Top-level function test support via the load_tests protocol."""
            import unittest


            def test_top_level_function():
                """Docstring with <xml> & must not rename this test."""
                raise AssertionError("top-level function failed <&>")


            def load_tests(loader, tests, pattern):
                return unittest.TestSuite([unittest.FunctionTestCase(test_top_level_function)])
        ''',
    }


def _write_raw(workflow_dir: Path, filename: str, xml_text: str) -> Path:
    raw_dir = workflow_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / filename
    path.write_text(textwrap.dedent(xml_text).lstrip("\n"), encoding="utf-8", newline="\n")
    return path


ALPHA_RAW = '''
    <?xml version="1.0" encoding="utf-8"?>
    <testsuite name="alpha-tests" tests="4" failures="1" errors="0" skipped="2" time="0.300000" timestamp="2026-12-24T00:00:01.000Z">
      <properties>
        <property name="ci.label" value="alpha-tests" />
      </properties>
      <testcase classname="engine/tests/test_alpha.py::AlphaTests" name="test_fail" time="0.100000" file="engine/tests/test_alpha.py">
        <failure message="alpha failed &lt;&amp;&gt;" type="AssertionError">AssertionError: alpha failed &lt;&amp;&gt;</failure>
      </testcase>
      <testcase classname="engine/tests/test_alpha.py::AlphaTests" name="test_ok" time="0.100000" file="engine/tests/test_alpha.py" />
      <testcase classname="engine/tests/test_alpha.py::AlphaTests" name="test_skip" time="0.050000" file="engine/tests/test_alpha.py">
        <skipped message="alpha skipped" />
      </testcase>
      <testcase classname="engine/tests/test_alpha.py::AlphaTests" name="test_xfail" time="0.050000" file="engine/tests/test_alpha.py">
        <skipped message="Expected failure" type="expectedFailure">trace</skipped>
      </testcase>
    </testsuite>
'''

BETA_RAW = '''
    <?xml version="1.0" encoding="utf-8"?>
    <testsuite name="beta-tests" tests="5" failures="1" errors="2" skipped="1" time="0.500000" timestamp="2026-12-24T00:00:02.000Z">
      <properties>
        <property name="ci.label" value="beta-tests" />
      </properties>
      <testcase classname="platform/tests/test_beta.py::BetaTests" name="test_error" time="0.200000" file="platform/tests/test_beta.py">
        <error message="beta &quot;boom&quot;" type="RuntimeError">Traceback: RuntimeError: beta "boom"</error>
      </testcase>
      <testcase classname="platform/tests/test_beta.py::BetaTests" name="test_fail" time="0.100000" file="platform/tests/test_beta.py">
        <failure message="beta fail" type="AssertionError">beta failure body</failure>
      </testcase>
      <testcase classname="platform/tests/test_beta.py::BetaTests" name="test_ok" time="0.100000" file="platform/tests/test_beta.py" />
      <testcase classname="platform/tests/test_beta.py::BetaTests" name="test_skip" time="0.050000" file="platform/tests/test_beta.py">
        <skipped message="beta skip" />
      </testcase>
      <testcase classname="platform/tests/test_beta.py::BetaTests" name="test_both" time="0.050000" file="platform/tests/test_beta.py">
        <failure message="both-fail" type="AssertionError">f</failure>
        <error message="both-error" type="RuntimeError">e</error>
      </testcase>
    </testsuite>
'''


def _report_args(
    workflow_dir: Path,
    output_dir: Path,
    *,
    repo_root: Path = REPO_ROOT,
    timestamp: str = TIMESTAMP,
    include_repository: bool = True,
) -> list[str]:
    args = [
        "--repo-root",
        str(repo_root),
        "--workflow-dir",
        str(workflow_dir),
        "--output",
        str(output_dir),
        "--timestamp",
        timestamp,
        "--commit",
        SAMPLE_COMMIT,
        "--ref",
        "refs/heads/main",
        "--workflow",
        "CI",
        "--run-id",
        "12345",
        "--run-attempt",
        "2",
        "--job",
        "python-core",
        "--producer",
        "github-actions",
        "--runner-os",
        "Linux",
        "--python-version",
        "3.12.9",
    ]
    if include_repository:
        args.extend(["--repository", SAMPLE_REPO])
    return args


# ---------------------------------------------------------------------------
# unittest -> JUnit runner
# ---------------------------------------------------------------------------


class JUnitRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.scratch = _new_scratch("tw-ci-runner-")
        cls.repo = cls.scratch / "repo"
        cls.repo.mkdir(parents=True, exist_ok=True)
        _write_files(cls.repo, _comprehensive_fixture_files())
        cls.output_rel = Path("artifacts/ci/raw/fixture-tests.xml")
        cls.result = _run_script(
            RUNNER,
            [
                "--repo-root",
                str(cls.repo),
                "--output",
                str(cls.output_rel),
                "--label",
                "fixture-tests",
                "--start-dir",
                ".",
                "--timestamp",
                TIMESTAMP,
                "-v",
            ],
            cwd=cls.repo,
        )
        cls.xml_path = cls.repo / cls.output_rel
        cls.xml_bytes = cls.xml_path.read_bytes() if cls.xml_path.exists() else b""
        cls.root = ET.fromstring(cls.xml_bytes) if cls.xml_bytes else None
        cls.cases = _case_map(cls.root) if cls.root is not None else {}

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.scratch, ignore_errors=True)

    def test_failing_run_exits_nonzero_but_still_writes_valid_xml(self) -> None:
        self.assertEqual(
            self.result.returncode,
            1,
            msg=f"stdout:\n{self.result.stdout}\nstderr:\n{self.result.stderr}",
        )
        self.assertTrue(self.xml_path.is_file(), "JUnit XML must exist even when tests fail")
        self.assertIsNotNone(self.root)
        assert self.root is not None
        self.assertEqual(self.root.tag, "testsuite")
        self.assertEqual(self.root.attrib["name"], "fixture-tests")
        self.assertEqual(self.root.attrib["tests"], "19")
        self.assertEqual(self.root.attrib["failures"], "4")
        self.assertEqual(self.root.attrib["errors"], "9")
        self.assertEqual(self.root.attrib["skipped"], "2")
        self.assertEqual(self.root.attrib["timestamp"], TIMESTAMP)
        self.assertRegex(self.root.attrib["time"], r"^\d+\.\d{6}$")
        self.assertEqual(len(self.root.findall("testcase")), 19)
        self.assertIn("FAILED", self.result.stderr)
        self.assertEqual(self.xml_bytes.count(b"<!DOCTYPE"), 0)
        self.assertEqual(self.xml_bytes.count(b"<!ENTITY"), 0)
        self.assertTrue(self.xml_bytes.startswith(b'<?xml version="1.0" encoding="utf-8"?>\n'))

    def test_canonical_classnames_and_names_are_repo_relative(self) -> None:
        self.assertEqual(len(self.cases), 19, "every testId must be unique")
        for test_id, case in self.cases.items():
            classname = case.attrib["classname"]
            name = case.attrib["name"]
            with self.subTest(test_id=test_id):
                self.assertTrue(name)
                self.assertTrue(classname)
                self.assertNotIn("\\", classname)
                self.assertFalse(classname.startswith(("/", "~")))
                self.assertIsNone(re.match(r"^[A-Za-z]:", classname))
                self.assertNotIn("..", classname.split("/"))
                self.assertNotIn(str(self.scratch), classname)
                self.assertNotIn(str(self.repo), classname)
                self.assertNotIn("::", name)
                self.assertRegex(name, r"^[A-Za-z_][A-Za-z0-9_]*$")
                self.assertTrue(
                    classname.startswith("pkg/test_"),
                    f"classname should start with the repo-relative file: {classname}",
                )
        self.assertIn("pkg/test_sample.py::SampleTests::test_pass", self.cases)
        self.assertIn(
            "pkg/test_fixtures.py::ClassTeardownFails::test_body_ok", self.cases
        )

    def test_pass_fail_error_skip_docstrings_and_xml_escaping(self) -> None:
        pass_case = self.cases["pkg/test_sample.py::SampleTests::test_pass"]
        self.assertEqual(_child_tags(pass_case), [], "a passing testcase has no outcome child")
        self.assertEqual(pass_case.attrib["name"], "test_pass")
        self.assertNotIn("docstring", pass_case.attrib["name"])
        self.assertEqual(pass_case.attrib["file"], "pkg/test_sample.py")

        fail_case = self.cases["pkg/test_sample.py::SampleTests::test_fail"]
        self.assertEqual(_child_tags(fail_case), ["failure"])
        failure = fail_case.find("failure")
        assert failure is not None
        self.assertEqual(
            failure.attrib["message"], '1 != 2 : values differ: <expected> & "actual"'
        )
        self.assertEqual(failure.attrib["type"], "AssertionError")
        self.assertIn("test_fail", failure.text or "")
        self.assertIn("test_sample.py", failure.text or "")

        error_case = self.cases["pkg/test_sample.py::SampleTests::test_error"]
        self.assertEqual(_child_tags(error_case), ["error"])
        error = error_case.find("error")
        assert error is not None
        self.assertIn("boom <&>", error.attrib["message"])
        self.assertIn("RuntimeError: boom <&>", error.text or "")
        # ESC and NUL cannot appear in XML 1.0; they were replaced, not emitted.
        self.assertNotIn("\x00", error.text or "")
        self.assertNotIn("\x1b", error.text or "")
        self.assertIn("\ufffd", error.text or "")

        skip_case = self.cases["pkg/test_sample.py::SampleTests::test_skip"]
        self.assertEqual(_child_tags(skip_case), ["skipped"])
        skipped = skip_case.find("skipped")
        assert skipped is not None
        self.assertEqual(skipped.attrib["message"], "not now: <skip> & never")
        self.assertEqual(skipped.text, None)

    def test_expected_failure_and_unexpected_success(self) -> None:
        xfail = self.cases["pkg/test_sample.py::SampleTests::test_xfail"]
        self.assertEqual(_child_tags(xfail), ["skipped"])
        skipped = xfail.find("skipped")
        assert skipped is not None
        self.assertEqual(skipped.attrib["type"], "expectedFailure")
        self.assertEqual(skipped.attrib["message"], "Expected failure")
        self.assertIn("known problem <xfail>", skipped.text or "")
        self.assertIn("AssertionError", skipped.text or "")

        xpass = self.cases["pkg/test_sample.py::SampleTests::test_xpass"]
        self.assertEqual(_child_tags(xpass), ["failure"])
        failure = xpass.find("failure")
        assert failure is not None
        self.assertEqual(failure.attrib["type"], "UnexpectedSuccess")
        self.assertIn("Unexpected success", failure.attrib["message"])
        self.assertIn("expectedFailure", failure.text or "")

    def test_subtests_are_aggregated_into_the_parent_testcase_without_losing_failures(self) -> None:
        # Two failing subtests under one parent test method -> one testcase with
        # both failures retained as separate <failure> children.
        sub = self.cases["pkg/test_sample.py::SampleTests::test_subtests"]
        self.assertEqual(_child_tags(sub), ["failure", "failure"])
        failures = sub.findall("failure")
        self.assertIn("(index=1)", failures[0].attrib["message"])
        self.assertIn("subtest failure <1> & more", failures[0].attrib["message"])
        self.assertIn("Subtest (index=1)", failures[0].text or "")
        self.assertIn("subtest failure <1> & more", failures[0].text or "")
        self.assertIn("(index=2)", failures[1].attrib["message"])
        self.assertIn("subtest failure <2> & more", failures[1].attrib["message"])
        self.assertIn("Subtest (index=2)", failures[1].text or "")
        self.assertIn("subtest failure <2> & more", failures[1].text or "")
        self.assertEqual(sub.findall("error"), [])

        # A subtest assertion failure plus a different subtest raising an
        # exception both stay on the same parent testcase; error precedence
        # makes its JUnit status "error" while both details are present.
        mixed = self.cases["pkg/test_sample.py::SampleTests::test_subtest_mixed"]
        self.assertEqual(sorted(_child_tags(mixed)), ["error", "failure"])
        mixed_failure = mixed.find("failure")
        mixed_error = mixed.find("error")
        assert mixed_failure is not None and mixed_error is not None
        self.assertIn("(kind='assert')", mixed_failure.attrib["message"])
        self.assertIn("sub-assert <&>", mixed_failure.text or "")
        self.assertEqual(mixed_error.attrib["type"], "ValueError")
        self.assertIn("(kind='boom')", mixed_error.attrib["message"])
        self.assertIn("sub-error <&>", mixed_error.text or "")

        # Skipped subtests do not turn their parent into a skipped testcase.
        sub_skip = self.cases[
            "pkg/test_sample.py::SampleTests::test_subtest_skip_then_pass"
        ]
        self.assertEqual(_child_tags(sub_skip), [])

        # No subtest names ever become separate testIds.
        for test_id in self.cases:
            self.assertNotIn("(index=", test_id)
            self.assertNotIn("(kind=", test_id)
            self.assertNotIn("(i=", test_id)

    def test_setup_and_teardown_failures_are_reported_as_error_testcases(self) -> None:
        setup_class = self.cases["pkg/test_fixtures.py::ClassSetupFails::setUpClass"]
        self.assertEqual(_child_tags(setup_class), ["error"])
        self.assertEqual(setup_class.find("error").attrib["message"], "setUpClass exploded <&>")
        self.assertEqual(
            setup_class.find("error").attrib["type"], "RuntimeError"
        )
        self.assertNotIn("pkg/test_fixtures.py::ClassSetupFails::test_never_runs", self.cases)

        teardown_class = self.cases[
            "pkg/test_fixtures.py::ClassTeardownFails::tearDownClass"
        ]
        self.assertEqual(_child_tags(teardown_class), ["error"])
        self.assertIn("tearDownClass exploded", teardown_class.find("error").text or "")
        self.assertIn("pkg/test_fixtures.py::ClassTeardownFails::test_body_ok", self.cases)
        self.assertEqual(
            _child_tags(self.cases["pkg/test_fixtures.py::ClassTeardownFails::test_body_ok"]),
            [],
        )

        setup_module = self.cases["pkg/test_setup_module_fail.py::setUpModule"]
        self.assertEqual(_child_tags(setup_module), ["error"])
        self.assertEqual(setup_module.find("error").attrib["message"], "setUpModule exploded")
        self.assertNotIn("pkg/test_setup_module_fail.py::NeverRuns::test_never_runs", self.cases)
        self.assertNotIn("pkg/test_setup_module_fail.py::NeverRuns::tearDownModule", self.cases)

        teardown_module = self.cases["pkg/test_teardown_module_fail.py::tearDownModule"]
        self.assertEqual(_child_tags(teardown_module), ["error"])
        self.assertIn("tearDownModule exploded", teardown_module.find("error").text or "")
        self.assertIn(
            "pkg/test_teardown_module_fail.py::ModuleTest::test_ok", self.cases
        )

    def test_assertion_failure_and_teardown_error_are_both_kept(self) -> None:
        case = self.cases[
            "pkg/test_fixtures.py::FailureThenTeardownError::test_assert_then_teardown_error"
        ]
        # Deliberately emit both rather than dropping either outcome.  Error
        # children are serialized before failure children (error precedence).
        self.assertEqual(_child_tags(case), ["error", "failure"])
        failure = case.find("failure")
        error = case.find("error")
        assert failure is not None and error is not None
        self.assertIn("body assertion failed", failure.attrib["message"])
        self.assertEqual(error.attrib["type"], "RuntimeError")
        self.assertIn("tearDown exploded after test", error.attrib["message"])
        self.assertIn("tearDown exploded after test", error.text or "")

    def test_import_and_syntax_errors_become_errors_with_repo_relative_files(self) -> None:
        import_case = self.cases["pkg/test_import_error.py::test_import_error"]
        self.assertEqual(_child_tags(import_case), ["error"])
        self.assertIn("definitely_missing_module_for_ci_reporting_fixture", import_case.find("error").text or "")
        self.assertEqual(import_case.attrib["file"], "pkg/test_import_error.py")
        self.assertNotIn("unittest/loader.py::", import_case.attrib["classname"])

        syntax_case = self.cases["pkg/test_syntax_error.py::test_syntax_error"]
        self.assertEqual(_child_tags(syntax_case), ["error"])
        # unittest reports a module that fails to compile as an ImportError
        # whose text embeds the SyntaxError; both pieces of evidence remain.
        self.assertIn(syntax_case.find("error").attrib["type"], ("ImportError", "SyntaxError"))
        self.assertIn("SyntaxError", syntax_case.find("error").text or "")
        self.assertIn("invalid syntax", syntax_case.find("error").attrib["message"])
        self.assertEqual(syntax_case.attrib["file"], "pkg/test_syntax_error.py")

    def test_top_level_function_test_uses_file_as_classname(self) -> None:
        case = self.cases["pkg/test_functions.py::test_top_level_function"]
        self.assertEqual(case.attrib["classname"], "pkg/test_functions.py")
        self.assertEqual(case.attrib["name"], "test_top_level_function")
        self.assertEqual(_child_tags(case), ["failure"])
        failure = case.find("failure")
        assert failure is not None
        self.assertEqual(failure.attrib["type"], "AssertionError")
        self.assertIn("top-level function failed <&>", failure.attrib["message"])
        self.assertEqual(failure.attrib["type"], "AssertionError")
        self.assertEqual(case.attrib["file"], "pkg/test_functions.py")

    def test_every_testcase_has_non_negative_duration_and_consistent_totals(self) -> None:
        statuses = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
        for case in self.root.findall("testcase"):
            self.assertRegex(case.attrib["time"], r"^\d+\.\d{6}$")
            self.assertGreaterEqual(float(case.attrib["time"]), 0.0)
            tags = _child_tags(case)
            if "error" in tags:
                statuses["error"] += 1
            elif "failure" in tags:
                statuses["failed"] += 1
            elif "skipped" in tags:
                statuses["skipped"] += 1
            else:
                statuses["passed"] += 1
        self.assertEqual(statuses, {"passed": 4, "failed": 4, "error": 9, "skipped": 2})
        self.assertEqual(int(self.root.attrib["failures"]), statuses["failed"])
        self.assertEqual(int(self.root.attrib["errors"]), statuses["error"])
        self.assertEqual(int(self.root.attrib["skipped"]), statuses["skipped"])
        self.assertEqual(
            int(self.root.attrib["tests"]), sum(statuses.values())
        )

    def test_report_is_deterministic_except_for_timing_fields(self) -> None:
        second = self.scratch / "second.xml"
        result = _run_script(
            RUNNER,
            [
                "--repo-root",
                str(self.repo),
                "--output",
                str(second),
                "--label",
                "fixture-tests",
                "--start-dir",
                ".",
                "--timestamp",
                TIMESTAMP,
                "-v",
            ],
            cwd=self.repo,
        )
        self.assertEqual(result.returncode, 1)
        second_root = ET.fromstring(second.read_bytes())

        def normalize(root: ET.Element) -> str:
            clone = ET.fromstring(ET.tostring(root, encoding="utf-8"))
            for element in clone.iter():
                for attribute in ("time", "timestamp"):
                    if attribute in element.attrib:
                        element.attrib[attribute] = "<normalized>"
            return ET.tostring(clone, encoding="unicode")

        self.assertEqual(normalize(second_root), normalize(self.root))

    def test_platform_parser_accepts_the_fixture_report(self) -> None:
        verification = _platform_modules()
        cases = verification.parse_junit_xml(self.xml_bytes)
        counts = verification.run_counts(cases)
        self.assertEqual(
            counts,
            {"total": 19, "passed": 4, "failed": 4, "error": 9, "skipped": 2},
        )
        by_id = {case["testId"]: case for case in cases}
        self.assertEqual(len(by_id), len(cases))
        self.assertEqual(by_id["pkg/test_sample.py::SampleTests::test_xfail"]["status"], "skipped")
        self.assertEqual(by_id["pkg/test_sample.py::SampleTests::test_xpass"]["status"], "failed")
        self.assertEqual(
            by_id["pkg/test_sample.py::SampleTests::test_subtest_mixed"]["status"],
            "error",
        )
        # Error precedence for a testcase carrying both a failure and an error.
        self.assertEqual(
            by_id[
                "pkg/test_fixtures.py::FailureThenTeardownError::test_assert_then_teardown_error"
            ]["status"],
            "error",
        )
        self.assertEqual(
            by_id["pkg/test_sample.py::SampleTests::test_subtests"]["status"], "failed"
        )
        self.assertEqual(
            by_id["pkg/test_functions.py::test_top_level_function"]["status"],
            "failed",
        )

    def test_runner_output_feeds_make_ci_report_with_hash_bound_metadata(self) -> None:
        ci_dir = self.scratch / "runner-to-report-ci"
        raw_dir = ci_dir / "raw"
        raw_dir.mkdir(parents=True)
        shutil.copyfile(self.xml_path, raw_dir / "fixture-tests.xml")
        sink_out, sink_err = StringIO(), StringIO()
        with redirect_stdout(sink_out), redirect_stderr(sink_err):
            rc = mcr.main(_report_args(ci_dir, ci_dir))
        self.assertEqual(rc, 0, msg=sink_err.getvalue())
        junit_path = ci_dir / "junit-python.xml"
        metadata_path = ci_dir / "verification-metadata.json"
        merged_root = ET.parse(junit_path).getroot()
        self.assertEqual(merged_root.tag, "testsuites")
        self.assertEqual(merged_root.attrib["name"], "traceweave-ci-python")
        self.assertEqual(merged_root.attrib["tests"], "19")
        self.assertEqual(merged_root.attrib["failures"], "4")
        self.assertEqual(merged_root.attrib["errors"], "9")
        self.assertEqual(merged_root.attrib["skipped"], "2")
        self.assertEqual(merged_root.find("testsuite").attrib["name"], "fixture-tests")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        self.assertEqual(metadata["junit"]["sha256"], _sha256_file(junit_path))
        self.assertEqual(metadata["suites"][0]["sha256"], _sha256_file(raw_dir / "fixture-tests.xml"))
        self.assertEqual(metadata["suites"][0]["file"], "raw/fixture-tests.xml")
        self.assertEqual(metadata["sourceDigest"], mcr.compute_source_digest(REPO_ROOT))
        cases, counts = _assert_platform_accepts(self, junit_path, metadata_path)
        self.assertEqual(
            counts, {"total": 19, "passed": 4, "failed": 4, "error": 9, "skipped": 2}
        )
        self.assertEqual(len(cases), 19)


class JUnitRunnerExitCodeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = _new_scratch("tw-ci-runner-exit-")
        self.addCleanup(shutil.rmtree, self.scratch, ignore_errors=True)
        self.repo = self.scratch / "repo"
        self.repo.mkdir()

    def _run(self, output_name: str = "report.xml") -> tuple[subprocess.CompletedProcess[str], Path]:
        output = self.scratch / output_name
        result = _run_script(
            RUNNER,
            [
                "--repo-root",
                str(self.repo),
                "--output",
                str(output),
                "--label",
                "exit-codes",
                "--start-dir",
                "tests",
                "-v",
                "--timestamp",
                TIMESTAMP,
            ],
            cwd=self.repo,
        )
        return result, output

    def test_skips_and_expected_failures_do_not_fail_the_run(self) -> None:
        _write_files(
            self.repo,
            {
                "tests/test_safe.py": '''
                    import unittest


                    class SafeTests(unittest.TestCase):
                        def test_pass(self):
                            self.assertEqual(1, 1)

                        @unittest.skip("optional dependency missing")
                        def test_skip(self):
                            self.fail("must not run")

                        @unittest.expectedFailure
                        def test_xfail(self):
                            self.fail("known issue")

                        def test_subtest_skips_then_passes(self):
                            for index in (0, 1):
                                with self.subTest(index=index):
                                    if index == 0:
                                        self.skipTest("skip subtest zero")
                                    self.assertTrue(True)
                ''',
            },
        )
        result, output = self._run()
        self.assertEqual(
            result.returncode, 0, msg=f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
        root = ET.parse(output).getroot()
        self.assertEqual(root.attrib["tests"], "4")
        self.assertEqual(root.attrib["failures"], "0")
        self.assertEqual(root.attrib["errors"], "0")
        self.assertEqual(root.attrib["skipped"], "2")
        cases = _case_map(root)
        self.assertEqual(
            _child_tags(cases["tests/test_safe.py::SafeTests::test_subtest_skips_then_passes"]),
            [],
        )
        self.assertEqual(
            cases["tests/test_safe.py::SafeTests::test_xfail"].find("skipped").attrib["type"],
            "expectedFailure",
        )
        self.assertIn("OK", result.stderr)

    def test_unexpected_success_alone_exits_nonzero(self) -> None:
        _write_files(
            self.repo,
            {
                "tests/test_xpass_only.py": '''
                    import unittest


                    class XpassTests(unittest.TestCase):
                        @unittest.expectedFailure
                        def test_unexpected_success(self):
                            self.assertTrue(True)
                ''',
            },
        )
        result, output = self._run()
        self.assertEqual(result.returncode, 1, msg=result.stderr)
        root = ET.parse(output).getroot()
        self.assertEqual(root.attrib["tests"], "1")
        self.assertEqual(root.attrib["failures"], "1")
        self.assertEqual(root.attrib["errors"], "0")
        self.assertEqual(root.attrib["skipped"], "0")
        case = root.find("testcase")
        assert case is not None
        self.assertEqual(case.find("failure").attrib["type"], "UnexpectedSuccess")

    def test_setup_class_error_alone_exits_nonzero_and_keeps_report(self) -> None:
        _write_files(
            self.repo,
            {
                "tests/test_setup_only.py": '''
                    import unittest


                    class BrokenSetup(unittest.TestCase):
                        @classmethod
                        def setUpClass(cls):
                            raise RuntimeError("class setup failed")

                        def test_never(self):
                            self.fail("must not run")
                ''',
            },
        )
        result, output = self._run()
        self.assertEqual(result.returncode, 1, msg=result.stderr)
        self.assertTrue(output.is_file())
        root = ET.parse(output).getroot()
        self.assertEqual(root.attrib["tests"], "1")
        self.assertEqual(root.attrib["errors"], "1")
        self.assertEqual(root.attrib["failures"], "0")
        case = root.find("testcase")
        assert case is not None
        self.assertEqual(case.attrib["classname"], "tests/test_setup_only.py::BrokenSetup")
        self.assertEqual(case.attrib["name"], "setUpClass")
        self.assertEqual(case.find("error").attrib["message"], "class setup failed")

    def test_empty_discovery_writes_empty_suite_and_exits_zero(self) -> None:
        (self.repo / "tests").mkdir()
        result, output = self._run()
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        root = ET.parse(output).getroot()
        self.assertEqual(root.attrib["tests"], "0")
        self.assertEqual(root.attrib["failures"], "0")
        self.assertEqual(root.attrib["errors"], "0")
        self.assertEqual(root.attrib["skipped"], "0")
        self.assertEqual(root.findall("testcase"), [])

    def test_cwd_and_pythonpath_preserve_original_step_behaviour(self) -> None:
        _write_files(
            self.repo,
            {
                "lib/helper_pkg/__init__.py": 'VALUE = "from-pythonpath"\n',
                "sub/data.txt": "relative-data\n",
                "sub/tests/test_cwd_env.py": '''
                    import unittest
                    from pathlib import Path

                    import helper_pkg


                    class CwdEnvTests(unittest.TestCase):
                        def test_cwd_is_the_emulated_working_directory(self):
                            self.assertEqual(
                                Path.cwd().resolve(),
                                Path(__file__).resolve().parent.parent,
                            )

                        def test_pythonpath_package_is_importable(self):
                            self.assertEqual(helper_pkg.VALUE, "from-pythonpath")

                        def test_relative_file_is_read_from_cwd(self):
                            self.assertEqual(
                                Path("data.txt").read_text(encoding="utf-8").strip(),
                                "relative-data",
                            )
                ''',
            },
        )
        result = _run_script(
            RUNNER,
            [
                "--repo-root",
                str(self.repo),
                "--output",
                "artifacts/ci/raw/cwd-env.xml",
                "--label",
                "cwd-env-tests",
                "--cwd",
                "sub",
                "--start-dir",
                "tests",
                "-v",
            ],
            cwd=self.repo,
            env={"PYTHONPATH": "lib"},
        )
        self.assertEqual(
            result.returncode, 0, msg=f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
        output = self.repo / "artifacts/ci/raw/cwd-env.xml"
        root = ET.parse(output).getroot()
        self.assertEqual(root.attrib["tests"], "3")
        self.assertEqual(root.attrib["failures"], "0")
        self.assertEqual(root.attrib["errors"], "0")
        cases = _case_map(root)
        self.assertIn("sub/tests/test_cwd_env.py::CwdEnvTests::test_cwd_is_the_emulated_working_directory", cases)
        self.assertIn("sub/tests/test_cwd_env.py::CwdEnvTests::test_pythonpath_package_is_importable", cases)
        self.assertIn("sub/tests/test_cwd_env.py::CwdEnvTests::test_relative_file_is_read_from_cwd", cases)

    def test_repo_root_from_env_and_upward_search(self) -> None:
        _write_files(
            self.repo,
            {
                "sub/tests/test_root.py": '''
                    import unittest


                    class RootTests(unittest.TestCase):
                        def test_cwd_is_nested_directory(self):
                            self.assertTrue(True)
                ''',
            },
        )
        (self.repo / ".git").mkdir()
        nested = self.repo / "sub"
        results: dict[str, Path] = {}
        for name, extra_env in (("env.xml", {"TW_CI_REPO_ROOT": str(self.repo)}), ("auto.xml", {})):
            output = self.scratch / name
            result = _run_script(
                RUNNER,
                [
                    "--output",
                    str(output),
                    "--label",
                    "root-tests",
                    "--start-dir",
                    "tests",
                    "-v",
                ],
                cwd=nested,
                env=extra_env,
            )
            self.assertEqual(
                result.returncode,
                0,
                msg=f"{name}: stdout:\n{result.stdout}\nstderr:\n{result.stderr}",
            )
            results[name] = output
        for name, output in results.items():
            root = ET.parse(output).getroot()
            cases = _case_map(root)
            with self.subTest(name=name):
                self.assertIn("sub/tests/test_root.py::RootTests::test_cwd_is_nested_directory", cases)

    def test_xml_safe_helpers(self) -> None:
        self.assertEqual(common.xml_safe("a\x00b\x1bc\r\nd\re"), "a\ufffdb\ufffdc\nd\ne")
        self.assertEqual(common.format_seconds(-1), "0.000000")
        self.assertEqual(common.format_seconds(float("nan")), "0.000000")
        self.assertEqual(common.format_seconds(0.1234567), "0.123457")
        self.assertEqual(uj._exception_type_name(AssertionError), "AssertionError")
        self.assertEqual(uj._exception_type_name(ValueError), "ValueError")


# ---------------------------------------------------------------------------
# Raw suite merge + verification metadata
# ---------------------------------------------------------------------------


class MakeCiReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = _new_scratch("tw-ci-report-")
        self.addCleanup(shutil.rmtree, self.scratch, ignore_errors=True)
        self.ci = self.scratch / "ci"

    def _main(self, args: list[str]) -> int:
        saved_env = os.environ.copy()
        self.last_stdout = StringIO()
        self.last_stderr = StringIO()
        try:
            for key in list(os.environ):
                if key.startswith("GITHUB_") or key in ("RUNNER_OS", "TW_CI_REPO_ROOT"):
                    os.environ.pop(key, None)
            with redirect_stdout(self.last_stdout), redirect_stderr(self.last_stderr):
                return mcr.main(args)
        finally:
            os.environ.clear()
            os.environ.update(saved_env)

    def test_merge_metadata_hashes_and_source_digest(self) -> None:
        alpha = _write_raw(self.ci, "alpha-tests.xml", ALPHA_RAW)
        beta = _write_raw(self.ci, "beta-tests.xml", BETA_RAW)
        rc = self._main(_report_args(self.ci, self.ci))
        self.assertEqual(rc, 0)

        junit_path = self.ci / "junit-python.xml"
        metadata_path = self.ci / "verification-metadata.json"
        self.assertTrue(junit_path.is_file())
        self.assertTrue(metadata_path.is_file())

        # Merged JUnit: deterministic raw-filename order, summed totals.
        junit_bytes = junit_path.read_bytes()
        self.assertTrue(junit_bytes.startswith(b'<?xml version="1.0" encoding="utf-8"?>\n'))
        self.assertNotIn(b"<!DOCTYPE", junit_bytes)
        self.assertNotIn(b"<!ENTITY", junit_bytes)
        root = ET.fromstring(junit_bytes)
        self.assertEqual(root.tag, "testsuites")
        self.assertEqual(root.attrib["name"], "traceweave-ci-python")
        self.assertEqual(root.attrib["tests"], "9")
        self.assertEqual(root.attrib["failures"], "2")
        self.assertEqual(root.attrib["errors"], "2")
        self.assertEqual(root.attrib["skipped"], "3")
        self.assertEqual(root.attrib["time"], "0.800000")
        self.assertEqual(root.attrib["timestamp"], TIMESTAMP)
        suites = root.findall("testsuite")
        self.assertEqual([suite.attrib["name"] for suite in suites], ["alpha-tests", "beta-tests"])
        self.assertEqual(
            [suite.attrib["timestamp"] for suite in suites],
            ["2026-12-24T00:00:01.000Z", "2026-12-24T00:00:02.000Z"],
        )
        self.assertEqual(len(root.findall(".//testcase")), 9)

        # Metadata: exact agreed fields, types and values.
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        self.assertEqual(
            set(metadata),
            {
                "schemaVersion",
                "repository",
                "commit",
                "ref",
                "workflow",
                "runId",
                "runAttempt",
                "job",
                "producer",
                "generatedAt",
                "runnerOs",
                "pythonVersion",
                "workflowFile",
                "sourceDigest",
                "junit",
                "suites",
            },
        )
        self.assertEqual(metadata["schemaVersion"], "traceweave.ci-verification-metadata/v1")
        self.assertEqual(metadata["repository"], SAMPLE_REPO)
        self.assertEqual(metadata["commit"], SAMPLE_COMMIT)
        self.assertEqual(metadata["ref"], "refs/heads/main")
        self.assertEqual(metadata["workflow"], "CI")
        self.assertEqual(metadata["runId"], "12345")
        self.assertEqual(metadata["runAttempt"], "2")
        self.assertEqual(metadata["job"], "python-core")
        self.assertEqual(metadata["producer"], "github-actions")
        self.assertEqual(metadata["generatedAt"], TIMESTAMP)
        self.assertEqual(metadata["runnerOs"], "Linux")
        self.assertEqual(metadata["pythonVersion"], "3.12.9")
        self.assertEqual(metadata["workflowFile"], "ci.yml")
        self.assertEqual(metadata["junit"]["filename"], "junit-python.xml")
        self.assertRegex(metadata["junit"]["sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(metadata["junit"]["sha256"], hashlib.sha256(junit_bytes).hexdigest())
        self.assertNotIn("sha256:", metadata["junit"]["sha256"])

        # sourceDigest comes from the shared engine implementation.
        direct_digest = mcr.compute_source_digest(REPO_ROOT)
        self.assertEqual(metadata["sourceDigest"], direct_digest)
        self.assertRegex(metadata["sourceDigest"], r"^sha256:[0-9a-f]{64}$")

        self.assertEqual(
            metadata["suites"],
            [
                {
                    "name": "alpha-tests",
                    "file": "raw/alpha-tests.xml",
                    "sha256": hashlib.sha256(alpha.read_bytes()).hexdigest(),
                },
                {
                    "name": "beta-tests",
                    "file": "raw/beta-tests.xml",
                    "sha256": hashlib.sha256(beta.read_bytes()).hexdigest(),
                },
            ],
        )
        for entry in metadata["suites"]:
            self.assertEqual(_sha256_file(self.ci / entry["file"]), entry["sha256"])
        self.assertLess(len(metadata_path.read_bytes()), 256 * 1024)

        # The platform's own parser/validator accepts the artifacts.
        cases, counts = _assert_platform_accepts(self, junit_path, metadata_path)
        self.assertEqual(
            counts, {"total": 9, "passed": 2, "failed": 2, "error": 2, "skipped": 3}
        )
        by_id = {case["testId"]: case for case in cases}
        self.assertEqual(len(by_id), 9)
        self.assertEqual(by_id["platform/tests/test_beta.py::BetaTests::test_both"]["status"], "error")
        self.assertEqual(
            by_id["engine/tests/test_alpha.py::AlphaTests::test_xfail"]["status"], "skipped"
        )
        self.assertEqual(
            by_id["engine/tests/test_alpha.py::AlphaTests::test_fail"]["status"], "failed"
        )
        self.assertEqual(
            by_id["engine/tests/test_alpha.py::AlphaTests::test_fail"]["message"],
            "alpha failed <&> | AssertionError: alpha failed <&>",
        )

    def test_partial_and_empty_runs_merge_only_present_suites(self) -> None:
        # Only beta completed (e.g. an earlier step failed and stopped the job).
        _write_raw(self.ci, "beta-tests.xml", BETA_RAW)
        rc = self._main(_report_args(self.ci, self.ci))
        self.assertEqual(rc, 0)
        junit_path = self.ci / "junit-python.xml"
        metadata_path = self.ci / "verification-metadata.json"
        root = ET.parse(junit_path).getroot()
        self.assertEqual(root.attrib["tests"], "5")
        self.assertEqual(root.attrib["failures"], "1")
        self.assertEqual(root.attrib["errors"], "2")
        self.assertEqual(root.attrib["skipped"], "1")
        self.assertEqual(root.attrib["time"], "0.500000")
        self.assertEqual([suite.attrib["name"] for suite in root.findall("testsuite")], ["beta-tests"])
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        self.assertEqual([entry["name"] for entry in metadata["suites"]], ["beta-tests"])
        self.assertEqual(metadata["junit"]["sha256"], hashlib.sha256(junit_path.read_bytes()).hexdigest())
        cases, counts = _assert_platform_accepts(self, junit_path, metadata_path)
        self.assertEqual(len(cases), 5)
        self.assertEqual(counts, {"total": 5, "passed": 1, "failed": 1, "error": 2, "skipped": 1})

        # No raw report at all: still emit a well-formed empty report + metadata
        # instead of fabricating suites or failing the upload step.
        empty_ci = self.scratch / "empty-ci"
        empty_ci.mkdir()
        rc = self._main(_report_args(empty_ci, empty_ci))
        self.assertEqual(rc, 0)
        empty_junit = empty_ci / "junit-python.xml"
        empty_metadata = empty_ci / "verification-metadata.json"
        empty_root = ET.parse(empty_junit).getroot()
        self.assertEqual(empty_root.tag, "testsuites")
        self.assertEqual(empty_root.attrib["name"], "traceweave-ci-python")
        self.assertEqual(empty_root.attrib["tests"], "0")
        self.assertEqual(empty_root.attrib["failures"], "0")
        self.assertEqual(empty_root.attrib["errors"], "0")
        self.assertEqual(empty_root.attrib["skipped"], "0")
        self.assertEqual(empty_root.findall("testsuite"), [])
        empty_meta = json.loads(empty_metadata.read_text(encoding="utf-8"))
        self.assertEqual(empty_meta["suites"], [])
        self.assertEqual(empty_meta["junit"]["sha256"], hashlib.sha256(empty_junit.read_bytes()).hexdigest())
        cases, counts = _assert_platform_accepts(self, empty_junit, empty_metadata)
        self.assertEqual(cases, [])
        self.assertEqual(counts, {"total": 0, "passed": 0, "failed": 0, "error": 0, "skipped": 0})

    def test_output_is_byte_deterministic_with_fixed_timestamp(self) -> None:
        _write_raw(self.ci, "alpha-tests.xml", ALPHA_RAW)
        _write_raw(self.ci, "beta-tests.xml", BETA_RAW)
        self.assertEqual(self._main(_report_args(self.ci, self.ci)), 0)
        junit_path = self.ci / "junit-python.xml"
        metadata_path = self.ci / "verification-metadata.json"
        first_junit = junit_path.read_bytes()
        first_metadata = metadata_path.read_bytes()
        self.assertEqual(self._main(_report_args(self.ci, self.ci)), 0)
        self.assertEqual(junit_path.read_bytes(), first_junit)
        self.assertEqual(metadata_path.read_bytes(), first_metadata)

    def test_duplicate_test_ids_malformed_xml_and_bad_metadata_fail_closed(self) -> None:
        # Duplicate testId across two raw suites: never silently merged.
        _write_raw(self.ci, "alpha-tests.xml", ALPHA_RAW)
        duplicate_beta = BETA_RAW.replace(
            'classname="platform/tests/test_beta.py::BetaTests" name="test_ok"',
            'classname="engine/tests/test_alpha.py::AlphaTests" name="test_ok"',
        )
        _write_raw(self.ci, "beta-tests.xml", duplicate_beta)
        rc = self._main(_report_args(self.ci, self.ci))
        self.assertEqual(rc, 1)
        self.assertFalse((self.ci / "junit-python.xml").exists())
        self.assertFalse((self.ci / "verification-metadata.json").exists())

        # Malformed XML is rejected rather than silently omitted.
        bad_ci = self.scratch / "bad-xml"
        (bad_ci / "raw").mkdir(parents=True)
        (bad_ci / "raw" / "broken-tests.xml").write_text("<testsuite><testcase", encoding="utf-8")
        self.assertEqual(self._main(_report_args(bad_ci, bad_ci)), 1)
        self.assertFalse((bad_ci / "verification-metadata.json").exists())

        # A classname carrying an absolute path is rejected before upload.
        bad_classname_ci = self.scratch / "bad-classname"
        _write_raw(
            bad_classname_ci,
            "bad-tests.xml",
            '''
                <testsuite name="bad" tests="1" failures="0" errors="0" skipped="0" time="0.010000">
                  <testcase classname="/home/runner/work/repo/test_x.py::T" name="test_a" time="0.010000" />
                </testsuite>
            ''',
        )
        self.assertEqual(self._main(_report_args(bad_classname_ci, bad_classname_ci)), 1)
        self.assertFalse((bad_classname_ci / "verification-metadata.json").exists())

        # Declared suite totals that disagree with its testcases are rejected.
        bad_counts_ci = self.scratch / "bad-counts"
        _write_raw(
            bad_counts_ci,
            "bad-tests.xml",
            '''
                <testsuite name="bad" tests="2" failures="0" errors="0" skipped="0" time="0.010000">
                  <testcase classname="tests/test_x.py::T" name="test_a" time="0.010000" />
                </testsuite>
            ''',
        )
        self.assertEqual(self._main(_report_args(bad_counts_ci, bad_counts_ci)), 1)
        self.assertFalse((bad_counts_ci / "verification-metadata.json").exists())

    def test_missing_engine_digest_fails_loudly_instead_of_inventing_one(self) -> None:
        fake_repo = self.scratch / "fake-repo"
        fake_repo.mkdir()
        (fake_repo / "pyproject.toml").write_text("[project]\nname='fake'\n", encoding="utf-8")
        _write_raw(self.ci, "alpha-tests.xml", ALPHA_RAW)
        rc = self._main(_report_args(self.ci, self.ci, repo_root=fake_repo))
        self.assertEqual(rc, 1)
        self.assertFalse((self.ci / "junit-python.xml").exists())
        self.assertFalse((self.ci / "verification-metadata.json").exists())
        with self.assertRaises(mcr.ReportError) as caught:
            mcr.compute_source_digest(fake_repo)
        self.assertIn("sourceDigest", str(caught.exception))
        self.assertIn("self_digest", str(caught.exception))

    def test_missing_required_metadata_fields_fail_cleanly(self) -> None:
        _write_raw(self.ci, "alpha-tests.xml", ALPHA_RAW)
        rc = self._main(_report_args(self.ci, self.ci, include_repository=False))
        self.assertEqual(rc, 1)
        self.assertFalse((self.ci / "verification-metadata.json").exists())

        # Invalid values are rejected too (uppercase hex is allowed; bad refs are not).
        rc = self._main(
            [
                "--repo-root",
                str(REPO_ROOT),
                "--workflow-dir",
                str(self.ci),
                "--output",
                str(self.ci),
                "--repository",
                SAMPLE_REPO,
                "--commit",
                SAMPLE_COMMIT,
                "--ref",
                "main",
                "--workflow",
                "CI",
                "--run-id",
                "12345",
                "--run-attempt",
                "1",
                "--job",
                "python-core",
            ]
        )
        self.assertEqual(rc, 1)
        self.assertFalse((self.ci / "verification-metadata.json").exists())

    def test_cli_reads_github_env_and_emits_expected_values(self) -> None:
        _write_raw(self.ci, "alpha-tests.xml", ALPHA_RAW)
        _write_raw(self.ci, "beta-tests.xml", BETA_RAW)
        env = {
            "TW_CI_REPO_ROOT": str(REPO_ROOT),
            "GITHUB_REPOSITORY": "octocat/traceweave",
            "GITHUB_SHA": "abcdefabcdefabcdefabcdefabcdefabcdefabcd",
            "GITHUB_REF": "refs/pull/42/merge",
            "GITHUB_WORKFLOW": "CI",
            "GITHUB_RUN_ID": "9876543210",
            "GITHUB_RUN_ATTEMPT": "3",
            "GITHUB_JOB": "python-core",
            "GITHUB_ACTIONS": "true",
            "RUNNER_OS": "Linux",
        }
        result = _run_script(
            REPORTER,
            [
                "--workflow-dir",
                str(self.ci),
                "--output",
                str(self.ci),
                "--timestamp",
                TIMESTAMP,
                "--python-version",
                platform.python_version(),
            ],
            cwd=self.scratch,
            env=env,
        )
        self.assertEqual(
            result.returncode, 0, msg=f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
        metadata = json.loads((self.ci / "verification-metadata.json").read_text(encoding="utf-8"))
        self.assertEqual(metadata["repository"], "octocat/traceweave")
        self.assertEqual(metadata["commit"], "abcdefabcdefabcdefabcdefabcdefabcdefabcd")
        self.assertEqual(metadata["ref"], "refs/pull/42/merge")
        self.assertEqual(metadata["workflow"], "CI")
        self.assertEqual(metadata["runId"], "9876543210")
        self.assertEqual(metadata["runAttempt"], "3")
        self.assertEqual(metadata["job"], "python-core")
        self.assertEqual(metadata["producer"], "github-actions")
        self.assertEqual(metadata["runnerOs"], "Linux")
        self.assertEqual(metadata["pythonVersion"], platform.python_version())
        self.assertEqual(metadata["generatedAt"], TIMESTAMP)
        self.assertEqual(metadata["workflowFile"], "ci.yml")
        self.assertEqual(metadata["sourceDigest"], mcr.compute_source_digest(REPO_ROOT))
        _assert_platform_accepts(
            self, self.ci / "junit-python.xml", self.ci / "verification-metadata.json"
        )

    def test_end_to_end_runner_raw_suite_to_merged_report(self) -> None:
        repo = self.scratch / "mini-repo"
        _write_files(
            repo,
            {
                "tests/__init__.py": "",
                "tests/test_demo.py": '''
                    import unittest


                    class DemoTests(unittest.TestCase):
                        def test_ok(self):
                            """Docstring with <&> stays out of the name."""
                            self.assertTrue(True)

                        @unittest.skip("not on this runner")
                        def test_skipped(self):
                            self.fail("never")
                ''',
            },
        )
        ci_dir = self.scratch / "mini-ci"
        runner_result = _run_script(
            RUNNER,
            [
                "--repo-root",
                str(repo),
                "--output",
                str(ci_dir / "raw" / "demo-tests.xml"),
                "--label",
                "demo-tests",
                "--start-dir",
                "tests",
                "-v",
            ],
            cwd=repo,
        )
        self.assertEqual(
            runner_result.returncode,
            0,
            msg=f"stdout:\n{runner_result.stdout}\nstderr:\n{runner_result.stderr}",
        )
        self.assertTrue((ci_dir / "raw" / "demo-tests.xml").is_file())
        rc = self._main(_report_args(ci_dir, ci_dir))
        self.assertEqual(rc, 0)
        junit_path = ci_dir / "junit-python.xml"
        metadata_path = ci_dir / "verification-metadata.json"
        root = ET.parse(junit_path).getroot()
        self.assertEqual(root.attrib["tests"], "2")
        self.assertEqual(root.attrib["skipped"], "1")
        self.assertEqual(root.findall("testsuite")[0].attrib["name"], "demo-tests")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        self.assertEqual(metadata["suites"][0]["file"], "raw/demo-tests.xml")
        cases, counts = _assert_platform_accepts(self, junit_path, metadata_path)
        self.assertEqual(counts, {"total": 2, "passed": 1, "failed": 0, "error": 0, "skipped": 1})
        by_id = {case["testId"]: case for case in cases}
        self.assertEqual(by_id["tests/test_demo.py::DemoTests::test_ok"]["suite"], "demo-tests")
        self.assertEqual(by_id["tests/test_demo.py::DemoTests::test_skipped"]["status"], "skipped")


if __name__ == "__main__":
    unittest.main()
