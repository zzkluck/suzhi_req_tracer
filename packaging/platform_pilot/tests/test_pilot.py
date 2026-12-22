"""Stdlib regression tests for the Windows intranet pilot packager.

Run from the repository root:
    python -m unittest discover -s packaging/platform_pilot/tests -t . -v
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
import sys
import unittest
import uuid
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator


ROOT = Path(__file__).resolve().parents[3]
PILOT = ROOT / "packaging" / "platform_pilot"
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


def make_review_zip(*, nonempty_code: bool = False, tamper: bool = False) -> bytes:
    model = {
        "demo": False,
        "stats": {"sources": [{"codeContents": {"a.c": "secret"} if nonempty_code else {}}]},
    }
    files: Dict[str, bytes] = {
        "trace-model.json": json.dumps(model).encode("utf-8"),
        "trace-model.extended.json": json.dumps(model).encode("utf-8"),
        "hierarchy-overlay.json": b"{}",
        "traceability-matrix.csv": b"\xef\xbb\xbfid\r\n",
        "summary.html": b"<!doctype html><html></html>",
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


class SelfCheckHelpersTests(unittest.TestCase):
    def test_parse_sums_accepts_regular_and_rejects_unsafe_paths(self) -> None:
        digest = "a" * 64
        parsed = pilot_selfcheck.parse_sums(f"{digest}  app/x.py\n")
        self.assertEqual(parsed, {"app/x.py": digest})
        for bad in (f"{digest} ../x\n", f"{digest} /abs/x\n", "abc  x\n", f"{digest}  a\\b\n"):
            with self.subTest(bad=bad), self.assertRaises(pilot_selfcheck.SelfCheckFailure):
                pilot_selfcheck.parse_sums(bad)

    def test_verify_sums_files_detects_tampering(self) -> None:
        data = b"hello pilot"
        sums = {"a.txt": hashlib.sha256(data).hexdigest()}
        files = {"a.txt": data}
        count, _digest = pilot_selfcheck.verify_sums_files(sums, lambda rel: files[rel])
        self.assertEqual(count, 1)
        with self.assertRaises(pilot_selfcheck.SelfCheckFailure):
            pilot_selfcheck.verify_sums_files(sums, lambda rel: b"changed")

    def test_review_package_validator_checks_flags_redaction_and_hashes(self) -> None:
        info = pilot_selfcheck.verify_review_package(make_review_zip())
        self.assertEqual(set(info), {"fileCount", "matrixBytes", "manifestFiles"})
        for bad in (
            b"not a zip",
            make_review_zip(nonempty_code=True),
            make_review_zip(tamper=True),
        ):
            with self.subTest(size=len(bad)), self.assertRaises(pilot_selfcheck.SelfCheckFailure):
                pilot_selfcheck.verify_review_package(bad)

    def test_report_helper_lists_paths_only_for_expected_shape(self) -> None:
        self.assertFalse(pilot_selfcheck.has_nonempty_code_contents({"codeContents": {}}))
        self.assertTrue(pilot_selfcheck.has_nonempty_code_contents({"items": [{"codeContents": {}}, {"x": 1, "codeContents": {"a.c": "x"}}]}))
        self.assertFalse(pilot_selfcheck.has_nonempty_code_contents({"items": [{"codeContents": {}}, {"x": 1}]}))

    def test_ingestion_error_log_helper_keeps_bounded_cmake_diagnostics(self) -> None:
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
        self.assertEqual(pilot_selfcheck.sample_preset(), "adm-core-clang")
        self.assertFalse(hasattr(pilot_selfcheck, "EXPECTED_SCAN_VS"))
        self.assertEqual(pilot_selfcheck.EXPECTED_SCAN["targetsTotal"], 1)
        self.assertEqual(pilot_selfcheck.EXPECTED_SCAN["uniqueSourceFiles"], 9)


class LauncherHelperTests(unittest.TestCase):
    def test_choose_port_uses_preferred_when_free_and_falls_back_when_busy(self) -> None:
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
        args = pilot_launcher.parse_args([])
        self.assertEqual((args.host, args.port, args.no_browser), ("127.0.0.1", 4320, False))
        parsed = pilot_launcher.parse_args(["--no-browser", "--port", "0", "--data-dir", "x"])
        self.assertTrue(parsed.no_browser)
        self.assertEqual(parsed.port, 0)

    def test_loopback_health_reads_real_json_shape_without_proxy(self) -> None:
        self.assertIsNone(pilot_launcher.service_health("http://127.0.0.1:1", timeout=0.2))

    def test_source_roots_default_config_env_and_cli(self) -> None:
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
        """Regression: a batch variable named RC made CMake look for rc.exe='1'."""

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
        with workspace_dir("fixture") as root:
            src = root / "src"
            dest = root / "out"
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
            original_preset_bytes = (templates / "samples" / "adm" / "source" / "CMakePresets.json").read_bytes()
            write(templates / "samples" / "adm" / "source" / "src" / "adm.c", "int x;\n")
            write(templates / "samples" / "adm" / "source" / "requirements" / "not_source.txt", "x")
            report = build_pilot.build_package(src, dest, overwrite=True, basename="fixture-r1", timestamp="2026-12-22T00:00:00Z")
            zip_path = dest / "fixture-r1.zip"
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
            manifest = json.loads((staging / "MANIFEST.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["schemaVersion"], build_pilot.MANIFEST_SCHEMA)
            self.assertEqual(manifest["builtAtUtc"], "2026-12-22T00:00:00Z")
            self.assertEqual(manifest["appVersion"], "0.2.0-alpha")
            self.assertFalse(manifest["certified"])
            self.assertTrue(manifest["readOnlyEvidence"])
            self.assertIn("sourceTreeDirty", manifest)
            self.assertEqual(manifest["sample"]["preset"], "adm-core-clang")
            self.assertEqual(manifest["sample"]["basePreset"], "adm-core")
            self.assertNotIn("windowsPresets", manifest["sample"])
            listed = {row["path"] for row in manifest["files"]}
            self.assertNotIn("MANIFEST.json", listed)
            self.assertNotIn("SHA256SUMS.txt", listed)
            sums = pilot_selfcheck.parse_sums((staging / "SHA256SUMS.txt").read_text(encoding="utf-8"))
            actual = {p.relative_to(staging).as_posix() for p in staging.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt"}
            self.assertEqual(set(sums), actual)
            pilot_selfcheck.verify_sums_files(sums, lambda rel: (staging / rel).read_bytes())
            with zipfile.ZipFile(zip_path) as archive:
                self.assertIsNone(archive.testzip())
                names = archive.namelist()
                self.assertTrue(all(name.startswith("fixture-r1/") for name in names))
                self.assertEqual(len(names), len(set(names)))
                self.assertIn("fixture-r1/SelfCheck.cmd", names)
                self.assertNotIn("fixture-r1/platform/console/tests/leak.txt", names)
                packed_presets = json.loads(archive.read("fixture-r1/samples/adm/source/CMakePresets.json").decode("utf-8"))
                self.assertEqual([item.get("name") for item in packed_presets["configurePresets"]], ["adm-core", "adm-core-clang"])
                self.assertNotEqual(archive.read("fixture-r1/samples/adm/source/CMakePresets.json"), original_preset_bytes)
            first_hash = report["archiveSha256"]
            again = build_pilot.build_package(src, dest, overwrite=True, basename="fixture-r1", timestamp="2026-12-22T00:00:00Z")
            self.assertEqual(again["archiveSha256"], first_hash)
            with self.assertRaises(build_pilot.BuildError):
                build_pilot.build_package(src, dest, overwrite=False, basename="fixture-r1", timestamp="2026-12-22T00:00:00Z")

    def test_build_package_rejects_missing_template(self) -> None:
        with workspace_dir("missing") as root:
            src = root / "src"
            write(src / "platform" / "traceweave_platform" / "__init__.py", '__version__ = "0.2.0-alpha"\n')
            with self.assertRaises(build_pilot.BuildError) as caught:
                build_pilot.build_package(src, root / "out", overwrite=True)
            self.assertIn("打包模板缺少", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
