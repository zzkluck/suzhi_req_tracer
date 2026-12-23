"""Stdlib regression tests for the Windows intranet r8 pilot packager.

Run from the repository root:
    python -m unittest discover -s packaging/platform_pilot/tests -t . -v

r8 default content is the bundled read-only self-management baseline
(``builtin/self_project``).  The tests build a synthetic, contract-valid
baseline fixture in a scratch directory and never require the real generated
asset, network access, CMake, Ninja or Clang.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import unittest
import uuid
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator


ROOT = Path(__file__).resolve().parents[3]
PILOT = ROOT / "packaging" / "platform_pilot"
TESTS_DIR = Path(__file__).resolve().parent
TOOLS = PILOT / "templates" / "tools"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_pilot = load_module("pilot_build_under_test", PILOT / "build_pilot.py")
pilot_launcher = load_module("pilot_launcher_under_test", TOOLS / "pilot_launcher.py")
pilot_selfcheck = load_module("pilot_selfcheck_under_test", TOOLS / "pilot_selfcheck.py")
builtin_fixture = load_module("pilot_builtin_fixture_under_test", TESTS_DIR / "builtin_fixture.py")
package_fixture = load_module("pilot_package_fixture_under_test", TESTS_DIR / "package_fixture.py")


@contextmanager
def workspace_dir(label: str) -> Iterator[Path]:
    """Workspace-local scratch dir (also usable where tempfile ACL is restricted)."""

    base = PILOT / "tests" / ".tmp"
    base.mkdir(parents=True, exist_ok=True)
    path = base / f"{label}-{uuid.uuid4().hex[:10]}"
    path.mkdir()
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)
        try:
            base.rmdir()
        except OSError:
            pass


def write(path: Path, data: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    path.write_bytes(data)


def make_review_zip(
    *,
    nonempty_code: bool = False,
    tamper: bool = False,
    drop_verification_stats: bool = False,
    bad_trust: bool = False,
    failed_case: bool = False,
    omit_code_redaction: bool = False,
) -> bytes:
    """Synthetic r8-shaped review package for validating the selfcheck helper."""

    report_sha = "a" * 64
    metadata_sha = "b" * 64
    source_digest = "sha256:" + "c" * 64
    overall = "failed" if failed_case else "passed"
    trust = "unverified-trust" if bad_trust else pilot_selfcheck.TRUST
    engine_summary = {
        "status": overall,
        "mappedRequirements": ["TW-LLR-001"],
        "passedRequirements": [] if failed_case else ["TW-LLR-001"],
        "failedRequirements": ["TW-LLR-001"] if failed_case else [],
        "pendingRequirements": [],
        "testCasesTotal": 1,
        "passed": 0 if failed_case else 1,
        "failed": 1 if failed_case else 0,
        "error": 0,
        "skipped": 0,
        "mappedCases": 1,
        "unmappedCases": 0,
    }
    run = {
        "schemaVersion": "traceweave.verification-run/v1",
        "reportSha256": report_sha,
        "junitSha256": report_sha,
        "metadataSha256": metadata_sha,
        "sourceDigest": source_digest,
        "commit": "d" * 40,
        "repository": "example/demo",
        "ref": "refs/heads/main",
        "producer": "github-actions",
        "workflow": "ci.yml",
        "runId": "1",
        "runAttempt": "1",
        "job": "test",
        "runnerOs": "Linux",
        "pythonVersion": "3.12",
        "generatedAt": "2026-12-22T00:00:00Z",
    }
    verification = {
        "present": True,
        "schemaVersion": "traceweave.verification/v1",
        "status": "collected",
        "collected": True,
        "overallStatus": overall,
        "trust": trust,
        "signatureVerified": False,
        "trustStatement": "CI 结果自报（self-reported-ci-artifact），未验证签发者。",
        "reportSha256": report_sha,
        "junitSha256": report_sha,
        "metadataSha256": metadata_sha,
        "sourceDigest": source_digest,
        "commit": "d" * 40,
        "generatedAt": "2026-12-22T00:00:00Z",
        "run": run,
        "summary": engine_summary,
    }
    base_model = {
        "demo": False,
        "codeContents": {"a.c": "secret"} if nonempty_code else {},
        "verification": verification,
    }
    extended_model = dict(base_model)
    extended_model["hierarchy"] = {}
    statistics: Dict[str, Any] = {
        "sourceCodeTextIncluded": False,
        "requirementTextIncluded": True,
        "codeContentFieldsRemoved": 1,
        "codeContentEntriesRemovedTotal": 1,
        "requirementsByLevel": {"HLR": 0, "LLR": 1, "TOP": 0},
        "matrixRows": 1,
    }
    if not drop_verification_stats:
        statistics["verification"] = {
            key: verification[key]
            for key in ("overallStatus", "status", "trust", "signatureVerified", "reportSha256", "metadataSha256", "sourceDigest", "run", "summary")
        }
    files: Dict[str, bytes] = {
        "trace-model.json": json.dumps(base_model).encode("utf-8"),
        "trace-model.extended.json": json.dumps(extended_model).encode("utf-8"),
        "hierarchy-overlay.json": b"{}",
        "traceability-matrix.csv": b"\xef\xbb\xbfid\r\n",
        "summary.html": b"<!doctype html><html><body>self-reported-ci-artifact</body></html>",
        "README.txt": b"demo",
    }
    manifest = {
        "schemaVersion": "traceweave.review-package/v1",
        "readOnly": True,
        "readOnlyAnalysis": True,
        "certified": False,
        "signed": False,
        "approval": False,
        "eSign": False,
        "codeContentsOmitted": True,
        "redaction": {"codeContents": {"mode": "omitted", "sourceTextIncluded": omit_code_redaction}},
        "statistics": statistics,
        "verification": verification,
        "limitations": ["验证结果来自自报 CI 工件（self-reported-ci-artifact）；平台未验证签发者。"],
        "files": sorted(set(files) | {"manifest.json", "SHA256SUMS.txt"}),
    }
    files["manifest.json"] = json.dumps(manifest).encode("utf-8")
    sums = []
    for name in sorted(files):
        digest = hashlib.sha256(files[name]).hexdigest()
        if tamper and name == "README.txt":
            digest = "0" * 64
        sums.append(f"{digest}  {name}")
    files["SHA256SUMS.txt"] = ("\n".join(sums) + "\n").encode("utf-8")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            archive.writestr(name, files[name])
    return buffer.getvalue()


def make_build_source(root: Path, *, with_builtin: bool = True) -> Path:
    """Minimal synthetic repo root accepted by ``build_pilot.build_package``."""

    src = root / "src"
    write(src / "platform" / "traceweave_platform" / "__init__.py", '__version__ = "0.2.0-alpha"\n')
    write(src / "platform" / "traceweave_platform" / "server.py", "# runtime\n")
    write(src / "platform" / "traceweave_platform" / "__pycache__" / "server.cpython-312.pyc", b"cache")
    write(src / "platform" / "console" / "index.html", "console")
    write(src / "platform" / "console" / "styles.css", "css")
    write(src / "platform" / "console" / "app.js", "js")
    write(src / "platform" / "console" / "tests" / "leak.txt", "must not ship")
    write(src / "engine" / "traceweave_engine" / "__init__.py", "")
    write(src / "project_import" / "traceweave_import" / "__init__.py", "")
    write(src / "hierarchy" / "tw_hierarchy" / "__init__.py", "")
    write(src / "studio" / "dist" / "index.html", "<html>" + ("x" * 12000) + "</html>")
    write(src / "studio" / "dist" / "onboarding" / "note.txt", "static")
    write(src / "LICENSE", "MIT")
    write(src / "THIRD_PARTY_NOTICES.md", "notices")
    templates = src / "packaging" / "platform_pilot" / "templates"
    for relative in build_pilot.REQUIRED_TEMPLATE_FILES:
        write(templates / relative, f"fixture {relative}\n")
    write(templates / "pilot.config.json", '{"sourceRoots": ["sources"]}\n')
    write(templates / "tools" / "__pycache__" / "x.pyc", b"cache")
    write(templates / "samples" / "adm" / "source" / "CMakeLists.txt", "project(adm C)\n")
    write(
        templates / "samples" / "adm" / "source" / "CMakePresets.json",
        json.dumps({"version": 6, "configurePresets": [{"name": "adm-core", "generator": "Ninja"}]}) + "\n",
    )
    write(templates / "samples" / "adm" / "source" / "src" / "adm.c", "int x;\n")
    write(templates / "samples" / "adm" / "source" / "requirements" / "not_source.txt", "x")
    if with_builtin:
        builtin_fixture.build_self_fixture(src / "builtin" / "self_project")
    return src


class SelfCheckHelpersTests(unittest.TestCase):
    def test_parse_sums_accepts_regular_and_rejects_unsafe_paths(self) -> None:
        """SHA256SUMS parser accepts canonical relative paths only.

        @verifies TW-LLR-135
        """

        digest = "a" * 64
        parsed = pilot_selfcheck.parse_sums(f"{digest}  app/x.py\n")
        self.assertEqual(parsed, {"app/x.py": digest})
        for bad in (f"{digest} ../x\n", f"{digest} /abs/x\n", "abc  x\n", f"{digest}  a\\b\n"):
            with self.subTest(bad=bad), self.assertRaises(pilot_selfcheck.SelfCheckFailure):
                pilot_selfcheck.parse_sums(bad)

    def test_verify_sums_files_detects_tampering(self) -> None:
        """Extracted package files are verified against their declared digests.

        @verifies TW-LLR-135
        """

        data = b"hello pilot"
        sums = {"a.txt": hashlib.sha256(data).hexdigest()}
        files = {"a.txt": data}
        count, _digest = pilot_selfcheck.verify_sums_files(sums, lambda rel: files[rel])
        self.assertEqual(count, 1)
        with self.assertRaises(pilot_selfcheck.SelfCheckFailure):
            pilot_selfcheck.verify_sums_files(sums, lambda rel: b"changed")

    def test_review_package_validator_checks_flags_redaction_and_hashes(self) -> None:
        """Review ZIP validation enforces r8 verification stats, redaction and trust.

        @verifies TW-LLR-135
        @verifies TW-LLR-134
        """

        info = pilot_selfcheck.verify_review_package(make_review_zip())
        self.assertEqual(
            set(info),
            {
                "fileCount", "matrixBytes", "manifestFiles", "verification", "requirementsByLevel",
                "matrixRows", "codeContentFieldsRemoved", "codeContentEntriesRemovedTotal",
            },
        )
        self.assertEqual(info["verification"]["overallStatus"], "passed")
        self.assertEqual(info["verification"]["trust"], pilot_selfcheck.TRUST)
        self.assertIs(info["verification"]["signatureVerified"], False)
        self.assertEqual(info["requirementsByLevel"], {"HLR": 0, "LLR": 1, "TOP": 0})
        bad_variants = {
            "not a zip": b"not a zip",
            "nonempty codeContents": make_review_zip(nonempty_code=True),
            "internal digest tamper": make_review_zip(tamper=True),
            "missing verification statistics": make_review_zip(drop_verification_stats=True),
            "wrong trust label": make_review_zip(bad_trust=True),
            "failed verification case": make_review_zip(failed_case=True),
            "sourceTextIncluded not false": make_review_zip(omit_code_redaction=True),
        }
        for label, bad in bad_variants.items():
            with self.subTest(case=label), self.assertRaises(pilot_selfcheck.SelfCheckFailure):
                pilot_selfcheck.verify_review_package(bad)

    def test_report_helper_lists_paths_only_for_expected_shape(self) -> None:
        """Redaction helper flags any non-empty nested codeContents.

        @verifies TW-LLR-135
        """

        self.assertFalse(pilot_selfcheck.has_nonempty_code_contents({"codeContents": {}}))
        self.assertTrue(pilot_selfcheck.has_nonempty_code_contents({"items": [{"codeContents": {}}, {"x": 1, "codeContents": {"a.c": "x"}}]}))
        self.assertFalse(pilot_selfcheck.has_nonempty_code_contents({"items": [{"codeContents": {}}, {"x": 1}]}))

    def test_ingestion_error_log_helper_keeps_bounded_cmake_diagnostics(self) -> None:
        """Bounded ingestion diagnostics remain available for optional legacy imports.

        @verifies TW-LLR-134
        """

        platform_dir = str(ROOT / "platform")
        sys.path.insert(0, platform_dir)
        try:
            from traceweave_platform.errors import IngestionError
            from traceweave_platform.service import format_ingestion_error_for_log
        finally:
            sys.path.remove(platform_dir)
        exc = IngestionError(
            "CMake configure failed; no project scan was written",
            upstream_code="CONFIGURE_FAILED",
            details={"exitCode": 1, "stderrTail": "fatal: rc.exe was not found"},
        )
        text = format_ingestion_error_for_log(exc)
        self.assertIn("CMake configure failed", text)
        self.assertIn("CONFIGURE_FAILED", text)
        self.assertIn("rc.exe was not found", text)
        self.assertNotIn("\n", text)
        huge = IngestionError("too big", details={"stderrTail": "x" * 20000})
        self.assertLessEqual(len(format_ingestion_error_for_log(huge)), 6200)
        self.assertIn("…", format_ingestion_error_for_log(huge))

    def test_sample_preset_is_clang_ninja_wrapper(self) -> None:
        """Legacy ADM helpers remain as a non-default reference fixture only."""

        self.assertEqual(pilot_selfcheck.sample_preset(), "adm-core-clang")
        self.assertFalse(hasattr(pilot_selfcheck, "EXPECTED_SCAN_VS"))
        self.assertEqual(pilot_selfcheck.EXPECTED_SCAN["targetsTotal"], 1)
        self.assertEqual(pilot_selfcheck.EXPECTED_SCAN["uniqueSourceFiles"], 9)
        # r8 default expectations are the bundled self-management baseline.
        self.assertEqual(
            pilot_selfcheck.EXPECTED_BUILTIN_COUNTS,
            {"top": 9, "high": 31, "low": 169, "links": 200},
        )
        self.assertEqual(pilot_selfcheck.EXPECTED_TOTAL_REQUIREMENTS, 209)
        self.assertEqual(pilot_selfcheck.TRUST, "self-reported-ci-artifact")

    def test_r8_field_validators_reject_non_builtin_or_wrong_active_shape(self) -> None:
        """Builtin listing validation pins read-only identity and active pointers.

        @verifies TW-LLR-134
        """

        good = {
            "id": "prj_builtin_self",
            "name": "内置基线",
            "builtin": True,
            "readOnly": True,
            "builtinKey": "self",
            "activeSummary": {
                "evidenceRevisionId": "ev_builtin_self",
                "sourceRevisionId": "src_builtin_self",
                "requirementSnapshotId": "req_builtin_self",
                "studioUrl": "/studio/prj_builtin_self/index.html",
            },
        }
        pilot_selfcheck.validate_builtin_summary(good)
        mutations: list[tuple[str, Callable[[Dict[str, Any]], None]]] = [
            ("not builtin", lambda item: item.update({"builtin": False})),
            ("writable", lambda item: item.update({"readOnly": False})),
            ("wrong key", lambda item: item.update({"builtinKey": None})),
            ("wrong evidence", lambda item: item["activeSummary"].update({"evidenceRevisionId": "ev_other"})),
            ("wrong studio url", lambda item: item["activeSummary"].update({"studioUrl": "/studio/other/index.html"})),
        ]
        for label, mutate in mutations:
            item = json.loads(json.dumps(good))
            mutate(item)
            with self.subTest(case=label), self.assertRaises(pilot_selfcheck.SelfCheckFailure):
                pilot_selfcheck.validate_builtin_summary(item)
        # Half-up 1-decimal implementation coverage percentage.
        self.assertEqual(pilot_selfcheck.coverage_percentage(119, 169), 70.4)
        self.assertEqual(pilot_selfcheck.coverage_percentage(0, 169), 0.0)
        self.assertEqual(pilot_selfcheck.coverage_percentage(1, 8), 12.5)


class LauncherHelperTests(unittest.TestCase):
    def test_choose_port_uses_preferred_when_free_and_falls_back_when_busy(self) -> None:
        """Port selection keeps the preferred loopback port and falls back when busy.

        @verifies TW-LLR-133
        """

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
            occupied.bind(("127.0.0.1", 0))
            occupied.listen(1)
            busy_port = occupied.getsockname()[1]
            chosen = pilot_launcher.choose_port(busy_port)
            self.assertNotEqual(chosen, busy_port)
            self.assertGreater(chosen, 0)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            free_port = probe.getsockname()[1]
        self.assertEqual(pilot_launcher.choose_port(free_port), free_port)

    def test_instance_lock_blocks_second_owner_until_release(self) -> None:
        """One data directory allows only one running launcher instance.

        @verifies TW-LLR-133
        """

        with workspace_dir("lock") as root:
            first = pilot_launcher.InstanceLock(root / "data")
            second = pilot_launcher.InstanceLock(root / "data")
            self.assertTrue(first.acquire())
            try:
                self.assertFalse(second.acquire())
            finally:
                first.release()
            self.assertTrue(second.acquire())
            second.release()

    def test_parse_args_defaults_and_loopback(self) -> None:
        """Launcher defaults stay on 127.0.0.1:4320 and expose lifecycle flags.

        @verifies TW-LLR-133
        """

        args = pilot_launcher.parse_args([])
        self.assertEqual((args.host, args.port, args.no_browser), ("127.0.0.1", 4320, False))
        parsed = pilot_launcher.parse_args(["--no-browser", "--port", "0", "--data-dir", "x"])
        self.assertTrue(parsed.no_browser)
        self.assertEqual(parsed.port, 0)

    def test_serve_command_passes_bundled_builtin_dir_and_source_roots(self) -> None:
        """The launcher command hands the bundled builtin baseline to the platform.

        @verifies TW-LLR-133
        """

        with workspace_dir("cmd") as root:
            app = root / "app"
            data = root / "data"
            sources = root / "sources"
            sources.mkdir()
            # packaged_builtin_dir requires manifest.json and resolves the path.
            self.assertIsNone(pilot_launcher.packaged_builtin_dir(root))
            builtin = root / "builtin" / "self_project"
            write(builtin / "manifest.json", "{}")
            self.assertEqual(pilot_launcher.packaged_builtin_dir(root), builtin.resolve())
            command = pilot_launcher.build_serve_command(
                python_executable="python",
                port=4320,
                data_dir=data,
                app=app,
                allowed_source_roots=(sources,),
                builtin_dir=builtin,
            )
            self.assertEqual(command[:5], ["python", "-X", "utf8", "-u", "-m"])
            joined = " ".join(command)
            self.assertIn("traceweave_platform serve", joined)
            self.assertEqual(command[command.index("--host") + 1], "127.0.0.1")
            self.assertEqual(command[command.index("--port") + 1], "4320")
            self.assertEqual(command[command.index("--data-dir") + 1], str(data))
            self.assertEqual(command[command.index("--builtin-dir") + 1], str(builtin))
            self.assertEqual(command[command.index("--allow-source-root") + 1], str(sources))
            self.assertEqual(command.count("--builtin-dir"), 1)
            without_builtin = pilot_launcher.build_serve_command(
                python_executable="python", port=0, data_dir=data, app=app, allowed_source_roots=(sources,),
            )
            self.assertNotIn("--builtin-dir", without_builtin)
            self.assertEqual(without_builtin[without_builtin.index("--port") + 1], "0")

    def test_loopback_health_reads_real_json_shape_without_proxy(self) -> None:
        """Health probing ignores ambient proxies and fails closed on refused ports.

        @verifies TW-LLR-133
        """

        self.assertIsNone(pilot_launcher.service_health("http://127.0.0.1:1", timeout=0.2))

    def test_source_roots_default_config_env_and_cli(self) -> None:
        """Source roots remain an explicit, de-duplicated allowlist.

        @verifies TW-LLR-133
        """

        with workspace_dir("roots") as root:
            roots, warnings = pilot_launcher.resolve_source_roots(root, env={})
            self.assertEqual(roots, [(root / "sources").resolve()])
            self.assertEqual(warnings, [])
            self.assertTrue((root / "sources").is_dir())
            extra = root / "extra"
            extra.mkdir()
            cli_dir = root / "cli"
            cli_dir.mkdir()
            write(root / "pilot.config.json", json.dumps({"sourceRoots": ["extra", "missing-root", str(root / "sources")]}))
            env = {"TRACEWEAVE_ALLOW_SOURCE_ROOTS": os.pathsep.join([str(extra), str(cli_dir)])}
            roots, warnings = pilot_launcher.resolve_source_roots(root, env=env, cli_roots=(str(cli_dir), "cli"))
            resolved = [str(path) for path in roots]
            self.assertEqual(len(roots), 3)
            self.assertIn(os.path.normcase(str(extra.resolve())), [os.path.normcase(x) for x in resolved])
            self.assertIn(os.path.normcase(str(cli_dir.resolve())), [os.path.normcase(x) for x in resolved])
            self.assertIn(os.path.normcase(str((root / "sources").resolve())), [os.path.normcase(x) for x in resolved])
            self.assertTrue(any("missing-root" in item for item in warnings))
            write(root / "pilot.config.json", "{bad json")
            with self.assertRaises(pilot_launcher.SourceRootConfigError):
                pilot_launcher.resolve_source_roots(root, env={})
            write(root / "pilot.config.json", '{"sourceRoots": []}')
            with self.assertRaises(pilot_launcher.SourceRootConfigError):
                pilot_launcher.resolve_source_roots(root, env={})
        args = pilot_launcher.parse_args(["--allow-source-root", "a", "--allow-source-root", "b"])
        self.assertEqual(args.allow_source_root, ["a", "b"])

    def test_windows_bootstrap_is_ascii_and_does_not_export_rc(self) -> None:
        """Regression: a batch variable named RC made CMake look for rc.exe='1'.

        @verifies TW-LLR-133
        """

        for name in ("Start-TraceWeave.cmd", "SelfCheck.cmd", "tools/pilot_env.cmd"):
            raw = (PILOT / "templates" / name).read_bytes()
            self.assertTrue(all(byte < 128 for byte in raw), name)
        env_script = (PILOT / "templates" / "tools" / "pilot_env.cmd").read_text(encoding="ascii")
        self.assertIsNone(re.search(r'(?im)^\s*set\s+"?(RC|ROOT|MODE|PYTHON_EXE|VSWHERE|VSINSTALL)=', env_script))
        self.assertIn('set "TW_PILOT_RC=', env_script)
        self.assertIn("exit /b %TW_PILOT_RC%", env_script)
        # Regression: the wrapper must not bootstrap Visual Studio or choose a
        # generator/compiler behind the caller's back.  It only launches Python.
        lowered = env_script.lower()
        for forbidden in ("vcvars", "vswhere", "visualstudio", "traceweave_sample_preset", "adm-core-win", 'set "path='):
            self.assertNotIn(forbidden, lowered)
        self.assertNotIn("TRACEWEAVE_SAMPLE_PRESET", (PILOT / "templates" / "tools" / "pilot_selfcheck.py").read_text(encoding="utf-8"))


class BuildHelperTests(unittest.TestCase):
    def test_deterministic_zip_is_stable_and_uses_single_top_dir(self) -> None:
        """Zip entry order, timestamps and bytes are reproducible.

        @verifies TW-LLR-136
        """

        with workspace_dir("zip") as root:
            staging = root / "stage"
            write(staging / "b.txt", "same")
            write(staging / "dir" / "a.py", "print('ok')\n")
            first = root / "one.zip"
            second = root / "two.zip"
            self.assertEqual(build_pilot._deterministic_zip(staging, "pkg-r1", first), 2)
            # Rewrite with a different mtime; zip bytes must not depend on wall clock.
            (staging / "b.txt").touch()
            build_pilot._deterministic_zip(staging, "pkg-r1", second)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with zipfile.ZipFile(first) as archive:
                self.assertEqual(archive.namelist(), ["pkg-r1/b.txt", "pkg-r1/dir/a.py"])
                self.assertTrue(all(item.date_time == build_pilot.ZIP_TIMESTAMP for item in archive.infolist()))
                self.assertIsNone(archive.testzip())

    def test_make_sample_zip_is_uploadable_root_layout_and_deterministic(self) -> None:
        """The optional legacy ADM upload zip stays deterministic.

        @verifies TW-LLR-136
        """

        with workspace_dir("samplezip") as root:
            src = root / "source"
            write(src / "CMakeLists.txt", "cmake_minimum_required(VERSION 3.25)\n")
            write(src / "src" / "a.c", "int main(void){return 0;}\n")
            write(src / "__pycache__" / "ignored.pyc", b"x")
            first = root / "a.zip"
            second = root / "b.zip"
            self.assertEqual(build_pilot._make_sample_zip(src, first), 2)
            build_pilot._make_sample_zip(src, second)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with zipfile.ZipFile(first) as archive:
                self.assertEqual(sorted(archive.namelist()), ["CMakeLists.txt", "src/a.c"])
                self.assertIsNone(archive.testzip())

    def test_remove_generated_target_refuses_outside_output_root(self) -> None:
        """Generated-output cleanup never touches paths outside the output root.

        @verifies TW-LLR-132
        """

        with workspace_dir("clean") as root:
            output = root / "out"
            output.mkdir()
            sibling = root / "important.txt"
            write(sibling, "keep")
            with self.assertRaises(build_pilot.BuildError):
                build_pilot._remove_generated_target(sibling, output)
            self.assertTrue(sibling.exists())
            nested = output / "old"
            write(nested / "file", "x")
            build_pilot._remove_generated_target(nested, output)
            self.assertFalse(nested.exists())
            with self.assertRaises(build_pilot.BuildError):
                build_pilot._remove_generated_target(output, output)
            self.assertTrue(output.exists())

    def test_build_package_from_fixture_whitelists_files_and_is_reproducible(self) -> None:
        """r8 builder whitelists runtime, copies builtin verbatim, marks ADM legacy, deterministic.

        @verifies TW-LLR-132
        @verifies TW-LLR-136
        """

        with workspace_dir("fixture") as root:
            src = make_build_source(root)
            dest = root / "out"
            templates = src / "packaging" / "platform_pilot" / "templates"
            original_preset_bytes = (templates / "samples" / "adm" / "source" / "CMakePresets.json").read_bytes()
            builtin_dir = src / "builtin" / "self_project"
            builtin_manifest_bytes = (builtin_dir / "manifest.json").read_bytes()
            builtin_facts = json.loads(builtin_manifest_bytes.decode("utf-8"))
            report = build_pilot.build_package(src, dest, overwrite=True, basename="fixture-r1", timestamp="2026-12-22T00:00:00Z")
            zip_path = dest / "fixture-r1.zip"
            self.assertEqual(build_pilot.DEFAULT_BASENAME, "traceweave-0.2.0-alpha-pilot-r8")
            self.assertEqual(report["archive"], str(zip_path.resolve()))
            self.assertEqual(hashlib.sha256(zip_path.read_bytes()).hexdigest(), report["archiveSha256"])
            self.assertEqual((dest / "fixture-r1.zip.sha256").read_text(encoding="ascii").split()[0], report["archiveSha256"])
            staging = dest / "fixture-r1"
            self.assertFalse((staging / "app" / "platform" / "traceweave_platform" / "__pycache__").exists())
            self.assertFalse((staging / "app" / "platform" / "console" / "tests").exists())
            self.assertFalse((staging / "tools" / "__pycache__").exists())
            self.assertTrue((staging / "samples" / "adm" / "cmake-adm.zip").is_file())
            for cmd_rel in ("SelfCheck.cmd", "Start-TraceWeave.cmd", "tools/pilot_env.cmd"):
                raw_cmd = (staging / cmd_rel).read_bytes()
                self.assertIn(b"\r\n", raw_cmd, cmd_rel)
                self.assertNotIn(b"\n", raw_cmd.replace(b"\r\n", b""), cmd_rel)
            staged_presets = json.loads((staging / "samples" / "adm" / "source" / "CMakePresets.json").read_text(encoding="utf-8"))
            # Packaging appends only a Ninja+Clang wrapper derived from the original preset.
            self.assertEqual([item.get("name") for item in staged_presets["configurePresets"]], ["adm-core", "adm-core-clang"])
            wrapper = staged_presets["configurePresets"][-1]
            self.assertEqual(wrapper["inherits"], "adm-core")
            self.assertEqual(wrapper["cacheVariables"]["CMAKE_C_COMPILER"]["value"], "clang")
            self.assertNotIn("generator", wrapper)
            self.assertNotIn("architecture", wrapper)
            self.assertEqual((templates / "samples" / "adm" / "source" / "CMakePresets.json").read_bytes(), original_preset_bytes)

            # ---- r8 bundled read-only self-management baseline ----
            staged_builtin = staging / "builtin" / "self_project"
            self.assertEqual((staged_builtin / "manifest.json").read_bytes(), builtin_manifest_bytes)
            self.assertEqual(builtin_facts["schemaVersion"], build_pilot.BUILTIN_SELF_SCHEMA)
            self.assertEqual(builtin_facts["seedId"], "builtin-self-fixture-v1")
            for row in builtin_facts["files"]:
                rel = row["path"]
                staged_file = staged_builtin.joinpath(*rel.split("/"))
                self.assertTrue(staged_file.is_file(), rel)
                self.assertEqual(hashlib.sha256(staged_file.read_bytes()).hexdigest(), row["sha256"], rel)
            self.assertFalse((staged_builtin / "__pycache__").exists())
            self.assertFalse((staging / "builtin" / "self_project" / "unlisted.bin").exists())

            manifest = json.loads((staging / "MANIFEST.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["schemaVersion"], build_pilot.MANIFEST_SCHEMA)
            self.assertEqual(manifest["builtAtUtc"], "2026-12-22T00:00:00Z")
            self.assertEqual(manifest["appVersion"], "0.2.0-alpha")
            self.assertEqual(manifest["packageName"], "fixture-r1")
            self.assertFalse(manifest["certified"])
            self.assertTrue(manifest["readOnlyEvidence"])
            self.assertFalse(manifest["signed"])
            self.assertIn("sourceTreeDirty", manifest)
            self.assertEqual(manifest["defaultContent"], "builtin-self-management-baseline")
            self.assertIn("prj_builtin_self", manifest["description"])
            baseline = manifest["builtinSelfBaseline"]
            self.assertTrue(baseline["default"])
            self.assertEqual(baseline["path"], "builtin/self_project")
            self.assertEqual(baseline["manifest"], "builtin/self_project/manifest.json")
            self.assertEqual(baseline["schemaVersion"], build_pilot.BUILTIN_SELF_SCHEMA)
            self.assertEqual(baseline["seedId"], "builtin-self-fixture-v1")
            self.assertEqual(baseline["builtinKey"], "self")
            self.assertEqual(baseline["projectId"], "prj_builtin_self")
            self.assertEqual(baseline["requirementCounts"], {"top": 9, "high": 31, "low": 169, "links": 200})
            self.assertEqual(baseline["verificationReportIds"], ["ver_builtin_self"])
            self.assertEqual(baseline["fileCount"], len(builtin_facts["files"]))
            self.assertTrue(baseline["readOnly"] and baseline["copyAllowed"])
            self.assertEqual(baseline["trustBoundary"]["verification"], "self-reported-ci-artifact")
            self.assertIs(baseline["trustBoundary"]["signatureVerified"], False)
            self.assertEqual(manifest["sample"]["preset"], "adm-core-clang")
            self.assertEqual(manifest["sample"]["basePreset"], "adm-core")
            self.assertNotIn("windowsPresets", manifest["sample"])
            self.assertTrue(manifest["sample"]["synthetic"])
            self.assertTrue(manifest["sample"]["legacy"])
            self.assertIs(manifest["sample"]["default"], False)
            self.assertEqual(manifest["entrypoints"]["selfManagement"], "SELF-MANAGEMENT.md")
            self.assertEqual(manifest["entrypoints"]["selfCheck"], "SelfCheck.cmd")
            self.assertTrue(any("Python 3.10" in item for item in manifest["prerequisites"]))
            self.assertFalse(any("MSVC 2022" in item for item in manifest["prerequisites"]))
            listed = {row["path"] for row in manifest["files"]}
            self.assertNotIn("MANIFEST.json", listed)
            self.assertNotIn("SHA256SUMS.txt", listed)
            self.assertIn("builtin/self_project/manifest.json", listed)
            self.assertIn("SELF-MANAGEMENT.md", listed)
            self.assertEqual(set(baseline["requirementCounts"]), {"top", "high", "low", "links"})
            sums = pilot_selfcheck.parse_sums((staging / "SHA256SUMS.txt").read_text(encoding="utf-8"))
            actual = {p.relative_to(staging).as_posix() for p in staging.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt"}
            self.assertEqual(set(sums), actual)
            pilot_selfcheck.verify_sums_files(sums, lambda rel: (staging / rel).read_bytes())
            for row in manifest["files"]:
                self.assertEqual(sums[row["path"]], row["sha256"])
            report_baseline = report["builtinBaseline"]
            self.assertEqual(report_baseline["seedId"], "builtin-self-fixture-v1")
            self.assertEqual(report_baseline["counts"], {"top": 9, "high": 31, "low": 169, "links": 200})
            self.assertEqual(report_baseline["verificationReportIds"], ["ver_builtin_self"])
            self.assertEqual(report_baseline["fileCount"], len(builtin_facts["files"]))
            with zipfile.ZipFile(zip_path) as archive:
                self.assertIsNone(archive.testzip())
                names = archive.namelist()
                self.assertTrue(all(name.startswith("fixture-r1/") for name in names))
                self.assertEqual(len(names), len(set(names)))
                self.assertIn("fixture-r1/SelfCheck.cmd", names)
                self.assertIn("fixture-r1/builtin/self_project/manifest.json", names)
                self.assertIn("fixture-r1/SELF-MANAGEMENT.md", names)
                self.assertEqual(archive.read("fixture-r1/builtin/self_project/manifest.json"), builtin_manifest_bytes)
                self.assertNotIn("fixture-r1/platform/console/tests/leak.txt", names)
                packed_presets = json.loads(archive.read("fixture-r1/samples/adm/source/CMakePresets.json").decode("utf-8"))
                self.assertEqual([item.get("name") for item in packed_presets["configurePresets"]], ["adm-core", "adm-core-clang"])
                self.assertNotEqual(archive.read("fixture-r1/samples/adm/source/CMakePresets.json"), original_preset_bytes)
            first_hash = report["archiveSha256"]
            again = build_pilot.build_package(src, dest, overwrite=True, basename="fixture-r1", timestamp="2026-12-22T00:00:00Z")
            self.assertEqual(again["archiveSha256"], first_hash)
            with self.assertRaises(build_pilot.BuildError):
                build_pilot.build_package(src, dest, overwrite=False, basename="fixture-r1", timestamp="2026-12-22T00:00:00Z")

    def test_build_package_requires_generated_builtin_baseline(self) -> None:
        """Missing builtin/self_project fails packaging with an explicit error.

        @verifies TW-LLR-132
        """

        with workspace_dir("nobuiltin") as root:
            src = make_build_source(root, with_builtin=False)
            dest = root / "out"
            with self.assertRaises(build_pilot.BuildError) as caught:
                build_pilot.build_package(src, dest, overwrite=True, basename="fixture-r8")
            message = str(caught.exception)
            self.assertIn("builtin/self_project", message)
            self.assertIn("内置自管理基线", message)
            self.assertFalse((dest / "fixture-r8.zip").exists())

    def test_build_package_rejects_invalid_builtin_baseline(self) -> None:
        """Malformed/incomplete/tampered builtin manifests are refused before staging.

        @verifies TW-LLR-132
        @verifies TW-LLR-135
        """

        def manifest_path(src: Path) -> Path:
            return src / "builtin" / "self_project" / "manifest.json"

        def bad_json(src: Path) -> None:
            manifest_path(src).write_text("{not json", encoding="utf-8")

        def wrong_schema(src: Path) -> None:
            manifest = json.loads(manifest_path(src).read_text(encoding="utf-8"))
            manifest["schemaVersion"] = "traceweave.builtin-self-project/v0"
            manifest_path(src).write_text(json.dumps(manifest), encoding="utf-8")

        def empty_files(src: Path) -> None:
            manifest = json.loads(manifest_path(src).read_text(encoding="utf-8"))
            manifest["files"] = []
            manifest_path(src).write_text(json.dumps(manifest), encoding="utf-8")

        def bad_seed(src: Path) -> None:
            manifest = json.loads(manifest_path(src).read_text(encoding="utf-8"))
            manifest["seedId"] = "../bad seed"
            manifest_path(src).write_text(json.dumps(manifest), encoding="utf-8")

        def tamper_file(src: Path) -> None:
            manifest = json.loads(manifest_path(src).read_text(encoding="utf-8"))
            target = src / "builtin" / "self_project" / manifest["files"][0]["path"]
            data = target.read_bytes()
            # Same-size single-byte mutation -> SHA-256 mismatch (not a size mismatch).
            target.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))

        def missing_file(src: Path) -> None:
            manifest = json.loads(manifest_path(src).read_text(encoding="utf-8"))
            target = src / "builtin" / "self_project" / manifest["files"][0]["path"]
            target.unlink()

        def traversal_entry(src: Path) -> None:
            manifest = json.loads(manifest_path(src).read_text(encoding="utf-8"))
            manifest["files"].append({"path": "../escape.txt", "sha256": "0" * 64, "sizeBytes": 0})
            manifest_path(src).write_text(json.dumps(manifest), encoding="utf-8")

        cases: list[tuple[str, Callable[[Path], None], str]] = [
            ("invalid JSON", bad_json, "manifest.json"),
            ("wrong schema", wrong_schema, "schemaVersion"),
            ("empty files", empty_files, "files"),
            ("bad seedId", bad_seed, "seedId"),
            ("tampered listed file", tamper_file, "SHA-256"),
            ("missing listed file", missing_file, "缺失"),
            ("traversal entry", traversal_entry, "相对路径"),
        ]
        for index, (label, mutate, expected) in enumerate(cases):
            with self.subTest(case=label), workspace_dir(f"badbuiltin{index}") as root:
                src = make_build_source(root)
                mutate(src)
                dest = root / "out"
                with self.assertRaises(build_pilot.BuildError) as caught:
                    build_pilot.build_package(src, dest, overwrite=True, basename="fixture-r8")
                self.assertIn(expected, str(caught.exception), label)
                self.assertFalse((dest / "fixture-r8.zip").exists(), label)
                self.assertFalse((dest / "fixture-r8").exists(), label)

    def test_build_package_rejects_missing_template(self) -> None:
        """Packaging refuses to start when a required template is missing.

        @verifies TW-LLR-132
        """

        with workspace_dir("missing") as root:
            src = root / "src"
            write(src / "platform" / "traceweave_platform" / "__init__.py", '__version__ = "0.2.0-alpha"\n')
            with self.assertRaises(build_pilot.BuildError) as caught:
                build_pilot.build_package(src, root / "out", overwrite=True)
            self.assertIn("打包模板缺少", str(caught.exception))


class R8PackagedEndToEndTests(unittest.TestCase):
    def test_packaged_r8_selfcheck_passes_with_bundled_self_baseline_and_no_toolchain(self) -> None:
        """Build a scratch r8 package and run its real-HTTP packaged selfcheck to PASS.

        Exercises the whole default chain with no CMake/Ninja/Clang and no real
        generated baseline: builder copies the fixture builtin verbatim, the
        packaged launcher/services seed and serve it over loopback HTTP, and
        the packaged selfcheck verifies integrity, seeding, self-reported CI
        verification, separate coverage perspectives, review redaction/
        determinism, copy/read-only/writable clone and restart persistence.

        @verifies TW-LLR-132
        @verifies TW-LLR-133
        @verifies TW-LLR-134
        @verifies TW-LLR-135
        @verifies TW-LLR-136
        """

        with workspace_dir("r8pkg") as root:
            facts = package_fixture.make_source_root(root / "src", seed_id="builtin-self-fixture-e2e")
            out = root / "out"
            report = build_pilot.build_package(root / "src", out, overwrite=True, basename="fixture-r8", timestamp="2026-12-22T00:00:00Z")
            staging = Path(report["staging"])
            # Builder-level assertions on the artifact before running it.
            self.assertEqual(report["builtinBaseline"]["seedId"], "builtin-self-fixture-e2e")
            self.assertEqual(report["builtinBaseline"]["counts"], {"top": 9, "high": 31, "low": 169, "links": 200})
            self.assertEqual(report["builtinBaseline"]["verificationReportIds"], ["ver_builtin_self"])
            builtin_manifest = staging / "builtin" / "self_project" / "manifest.json"
            self.assertEqual(
                builtin_manifest.read_bytes(),
                (root / "src" / "builtin" / "self_project" / "manifest.json").read_bytes(),
            )
            staged = json.loads((staging / "MANIFEST.json").read_text(encoding="utf-8"))
            self.assertEqual(staged["defaultContent"], "builtin-self-management-baseline")
            self.assertTrue(staged["builtinSelfBaseline"]["default"])
            self.assertIs(staged["builtinSelfBaseline"]["readOnly"], True)
            self.assertIs(staged["builtinSelfBaseline"]["trustBoundary"]["signatureVerified"], False)
            self.assertFalse(staged["certified"])
            self.assertFalse(staged["signed"])
            self.assertTrue(staged["sample"]["legacy"])
            self.assertIs(staged["sample"]["default"], False)
            with zipfile.ZipFile(report["archive"]) as archive:
                self.assertIsNone(archive.testzip())
                self.assertIn("fixture-r8/builtin/self_project/manifest.json", archive.namelist())
                self.assertIn("fixture-r8/tools/pilot_selfcheck.py", archive.namelist())
                self.assertIn("fixture-r8/SELF-MANAGEMENT.md", archive.namelist())

            # Run the PACKAGED selfcheck as a user would: only Python, no toolchain.
            proc = package_fixture.run_packaged("tools/pilot_selfcheck.py", staging, timeout=240.0)
            output = proc.stdout or ""
            if proc.returncode != 0 or "SELF-CHECK PASS" not in output:
                self.fail(
                    "packaged r8 selfcheck did not pass (exit "
                    + str(proc.returncode)
                    + "):\n"
                    + output[-10000:]
                )
            # 12 steps, 16 passing check lines (steps 1/2/6 have multiple checks).
            self.assertIn("SELF-CHECK PASS — 16 项检查全部通过", output)
            self.assertNotIn("SELF-CHECK FAIL", output)
            self.assertNotIn("Traceback (most recent call last)", output)
            # Trust boundary and key r8 evidence is actually reported.
            self.assertIn("self-reported-ci-artifact", output)
            self.assertIn("signatureVerified=false", output)
            self.assertIn("BUILTIN_PROJECT_READONLY", output)
            self.assertIn("prj_builtin_self", output)
            self.assertIn("9 / HLR 31 / LLR 169 / links 200", output)
            reports = sorted((staging / "selfcheck-reports").glob("selfcheck-*.txt"))
            self.assertEqual(len(reports), 1)
            text = reports[0].read_text(encoding="utf-8")
            self.assertIn("SELF-CHECK PASS — 16 项检查全部通过", text)
            self.assertNotIn("[失败]", text)
            self.assertNotIn("[异常]", text)
            self.assertNotIn("Traceback", text)
            # Success cleans the temporary data/log directory; the scratch package remains.
            self.assertEqual(list(staging.glob("twself-*")), [])
            self.assertFalse((staging / "data").exists())


if __name__ == "__main__":
    unittest.main()
