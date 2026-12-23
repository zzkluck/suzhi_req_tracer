"""Focused contracts for source-path snapshots, tree copying and diff CLI output."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    from .fakes import FakePipeline
except ImportError:  # direct discovery from platform/tests
    from fakes import FakePipeline  # type: ignore[no-redef]

from traceweave_platform.archive import copy_source_tree, tree_digest
from traceweave_platform.config import Limits, PlatformConfig
from traceweave_platform.diffing import derive_baseline_diff
from traceweave_platform.errors import PayloadTooLargeError, ValidationError
from traceweave_platform.service import PlatformService

REPO_ROOT = Path(__file__).resolve().parents[2]
PLATFORM_ROOT = REPO_ROOT / "platform"


class SourcePathContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="tw-core-sourcepath-")
        self.root = Path(self._tmp.name)
        self.allowed = self.root / "allowed"
        self.project = self.allowed / "project"
        (self.project / "src").mkdir(parents=True)
        (self.project / "CMakeLists.txt").write_text(
            "cmake_minimum_required(VERSION 3.16)\nproject(core_contract C)\n", encoding="utf-8"
        )
        (self.project / "CMakePresets.json").write_text('{"version": 3}\n', encoding="utf-8")
        (self.project / "src" / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (self.project / ".git").mkdir()
        (self.project / ".git" / "config").write_text("secret\n", encoding="utf-8")
        (self.project / "build").mkdir()
        (self.project / "build" / "CMakeCache.txt").write_text("cache\n", encoding="utf-8")
        (self.project / "build" / "generated.c").write_text("generated\n", encoding="utf-8")
        (self.project / "__pycache__").mkdir()
        (self.project / "__pycache__" / "x.pyc").write_bytes(b"\x00\x01")
        self.services: list[PlatformService] = []

    def tearDown(self) -> None:
        for service in self.services:
            service.close()
        self._tmp.cleanup()

    def _service(self, name: str, roots: tuple[Path, ...]) -> PlatformService:
        config = PlatformConfig(
            data_dir=self.root / name,
            studio_dist=self.root / "studio-dist",
            console_dir=self.root / "console",
            allow_source_roots=roots,
            workers=1,
        )
        service = PlatformService(config, pipeline=FakePipeline(), start_workers=False)
        self.services.append(service)
        return service

    def test_source_path_whitelist_reasons_and_snapshot_copy(self) -> None:
        """@verifies TW-LLR-042
        @verifies TW-LLR-043
        @verifies TW-LLR-040
        """
        disabled = self._service("disabled", ())
        with self.assertRaises(ValidationError) as caught:
            disabled._resolve_allowed_source_path(str(self.project))
        self.assertEqual(caught.exception.details.get("reason"), "source_path_disabled")

        service = self._service("data", (self.allowed,))
        self.assertEqual(service._resolve_allowed_source_path(str(self.project)), self.project.resolve())
        outside = self.root / "outside"
        outside.mkdir()
        for value, reason in (
            (str(outside), "outside_allowed_roots"),
            (str(self.root / "allowed-evil"), "not_found"),
            (str(self.project / "CMakeLists.txt"), "not_directory"),
            (str(self.project / "missing"), "not_found"),
        ):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError) as caught:
                    service._resolve_allowed_source_path(value)
                self.assertEqual(caught.exception.details.get("reason"), reason)
        for bad in ("", "   ", str(self.project) + "\x00x", 123):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    service._resolve_allowed_source_path(bad)

        pid = service.create_project({"name": "源路径快照"})["project"]["id"]
        imported = service.import_source(pid, {"sourcePath": str(self.project), "displayName": "本地源码", "actor": "tester"})
        src = imported["sourceRevision"]
        self.assertEqual(src["filename"], "project")
        self.assertEqual(src["displayName"], "本地源码")
        self.assertEqual(src["status"], "queued")
        self.assertEqual(imported["job"]["kind"], "source_scan")
        service.run_job(imported["job"]["id"])
        ready = service.get_source_revision(pid, src["id"])["sourceRevision"]
        self.assertEqual(ready["status"], "ready")
        self.assertEqual(len(ready["sha256"]), 64)
        self.assertGreater(ready["sizeBytes"], 0)
        snapshot = service.data_dir / "projects" / pid / "source-revisions" / src["id"] / "snapshot"
        copied = sorted(path.relative_to(snapshot).as_posix() for path in snapshot.rglob("*") if path.is_file())
        self.assertEqual(copied, ["CMakeLists.txt", "CMakePresets.json", "src/main.c"])
        self.assertEqual((snapshot / "src" / "main.c").read_bytes(), (self.project / "src" / "main.c").read_bytes())
        actions = [entry["action"] for entry in service.get_audit(pid, 100)["audit"]]
        self.assertIn("source_import_started", actions)
        self.assertIn("source_scanned", actions)


class TreeSnapshotContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="tw-core-tree-")
        self.root = Path(self._tmp.name)
        self.source = self.root / "source"
        (self.source / "src").mkdir(parents=True)
        (self.source / "src" / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (self.source / "CMakeLists.txt").write_text("cmake_minimum_required(VERSION 3.16)\nproject(t C)\n", encoding="utf-8")
        (self.source / "README.md").write_text("# readme\n", encoding="utf-8")
        (self.source / ".git").mkdir()
        (self.source / ".git" / "config").write_text("secret\n", encoding="utf-8")
        (self.source / "build").mkdir()
        (self.source / "build" / "CMakeCache.txt").write_text("cache\n", encoding="utf-8")
        (self.source / "build" / "generated.c").write_text("generated\n", encoding="utf-8")
        (self.source / "__pycache__").mkdir()
        (self.source / "__pycache__" / "x.pyc").write_bytes(b"\x00\x01")
        (self.source / ".DS_Store").write_bytes(b"junk")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_copy_source_tree_skips_noise_and_digest_is_deterministic(self) -> None:
        """@verifies TW-LLR-043
        @verifies TW-LLR-040
        """
        dest = self.root / "snapshot"
        stats = copy_source_tree(self.source, dest, limits=Limits())
        self.assertEqual(stats["files"], 3)
        self.assertEqual(
            sorted(path.relative_to(dest).as_posix() for path in dest.rglob("*") if path.is_file()),
            ["CMakeLists.txt", "README.md", "src/main.c"],
        )
        self.assertFalse((dest / ".git").exists())
        self.assertFalse((dest / "build").exists())
        self.assertFalse((dest / "__pycache__").exists())
        self.assertFalse((dest / ".DS_Store").exists())
        digest = tree_digest(dest)
        self.assertEqual(len(digest), 64)
        self.assertEqual(tree_digest(dest), digest)
        other = self.root / "snapshot-copy"
        shutil.copytree(dest, other)
        os.utime(other / "src" / "main.c", (1_700_000_000, 1_700_000_000))
        self.assertEqual(tree_digest(other), digest, "mtime must not affect the tree digest")
        (other / "README.md").write_text("# changed\n", encoding="utf-8")
        self.assertNotEqual(tree_digest(other), digest)

    def test_copy_source_tree_enforces_file_count_and_size_limits(self) -> None:
        """@verifies TW-LLR-043
        @verifies TW-LLR-050
        """
        cases = [
            ("file-count", Limits(max_source_files=2)),
            ("total-bytes", Limits(max_source_bytes=20)),
            ("single-file", Limits(max_source_file_bytes=10)),
        ]
        for label, limits in cases:
            with self.subTest(label=label):
                dest = self.root / f"limited-{label}"
                with self.assertRaises(PayloadTooLargeError) as caught:
                    copy_source_tree(self.source, dest, limits=limits)
                self.assertIn("上限", caught.exception.message)
                self.assertIsNotNone(caught.exception.details.get("limit"))


class DiffCliContractTests(unittest.TestCase):
    def test_cli_stdout_and_atomic_out_are_deterministic_with_utf8_io(self) -> None:
        """@verifies TW-LLR-020"""
        base = json.loads((REPO_ROOT / "engine" / "build" / "demo" / "trace-model.json").read_text(encoding="utf-8"))
        extended = json.loads(
            (REPO_ROOT / "hierarchy" / "build" / "demo" / "trace-model.extended.json").read_text(encoding="utf-8")
        )
        old = json.loads(json.dumps(base))
        new = json.loads(json.dumps(extended))
        changed = False
        for item in new["hierarchy"]["requirements"]:
            if item["id"] == "SSY-LLR-001":
                item["text"] = "CLI 变更正文 − UTF-8 符号"
                changed = True
                break
        self.assertTrue(changed, "fixture requirement SSY-LLR-001 must exist")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(PLATFORM_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        with tempfile.TemporaryDirectory(prefix="tw-core-diff-cli-") as tmp:
            root = Path(tmp)
            old_path = root / "old.json"
            new_path = root / "new.json"
            old_text = json.dumps(old, ensure_ascii=False)
            new_text = json.dumps(new, ensure_ascii=False)
            old_path.write_text(old_text, encoding="utf-8")
            new_path.write_text(new_text, encoding="utf-8")
            expected = derive_baseline_diff(old, new)
            expected_text = json.dumps(expected, ensure_ascii=False, indent=2) + "\n"

            completed = subprocess.run(
                [sys.executable, "-m", "traceweave_platform.diffing", str(old_path), str(new_path)],
                cwd=str(REPO_ROOT),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(completed.stderr, "")
            self.assertEqual(completed.stdout, expected_text)
            self.assertEqual(old_path.read_text(encoding="utf-8"), old_text)
            self.assertEqual(new_path.read_text(encoding="utf-8"), new_text)

            out_path = root / "diff.json"
            written = subprocess.run(
                [sys.executable, "-m", "traceweave_platform.diffing", str(old_path), str(new_path), "--out", str(out_path)],
                cwd=str(REPO_ROOT),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertEqual(written.returncode, 0, written.stderr)
            self.assertEqual(written.stdout, "")
            self.assertEqual(out_path.read_text(encoding="utf-8"), expected_text)
            self.assertEqual(list(root.glob(".traceweave-diff-*")), [])

            refused = subprocess.run(
                [sys.executable, "-m", "traceweave_platform.diffing", str(old_path), str(new_path), "--out", str(old_path)],
                cwd=str(REPO_ROOT),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertEqual(refused.returncode, 2)
            self.assertIn("output-overwrites-input", refused.stderr)
            self.assertEqual(old_path.read_text(encoding="utf-8"), old_text)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
