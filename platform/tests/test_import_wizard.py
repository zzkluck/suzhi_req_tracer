"""Regression tests for the multi-step source inspection/import wizard."""

from __future__ import annotations

import base64
import io
import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

try:
    from .fakes import CMAKE_SOURCE, FakePipeline, make_zip
except ImportError:
    from fakes import CMAKE_SOURCE, FakePipeline, make_zip

from traceweave_platform.config import PlatformConfig
from traceweave_platform.errors import ValidationError
from traceweave_platform.service import PlatformService
from traceweave_platform.storage import Storage


def zip_entries(entries: dict[str, str], prefix: str = "") -> str:
    payload = make_zip({prefix + name: data for name, data in entries.items()})
    return base64.b64encode(payload).decode("ascii")


class RecordingPipeline(FakePipeline):
    def __init__(self) -> None:
        super().__init__()
        self.config_names: list[str | None] = []

    def scan_source(self, source_dir: Path, *, preset=None, generated_at=None, config_name=None):
        self.config_names.append(config_name)
        return super().scan_source(source_dir, preset=preset, generated_at=generated_at, config_name=config_name)


class SourceWizardTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="tw-wizard-test-")
        self.root = Path(self._tmp.name)
        self.allow = self.root / "allowed"
        self.allow.mkdir()
        self.fake = RecordingPipeline()
        config = PlatformConfig(
            data_dir=self.root / "data",
            studio_dist=self.root / "studio-dist",
            console_dir=self.root / "console",
            allow_source_roots=(self.allow,),
            workers=1,
        )
        self.service = PlatformService(config, pipeline=self.fake, start_workers=False)
        self.pid = self.service.create_project({"name": "多步导入测试"})["project"]["id"]

    def tearDown(self) -> None:
        self.service.close()
        self._tmp.cleanup()

    def _preset_files(self) -> dict[str, str]:
        presets = {
            "version": 6,
            "configurePresets": [
                {"name": "ninja-rel", "generator": "Ninja", "cacheVariables": {"CMAKE_BUILD_TYPE": "Release"}},
                {
                    "name": "vs-debug-release",
                    "displayName": "Visual Studio Multi",
                    "generator": "Visual Studio 17 2022",
                    "architecture": "x64",
                    "cacheVariables": {"CMAKE_CONFIGURATION_TYPES": "Debug;Release;RelWithDebInfo"},
                },
                {
                    "name": "hidden-base",
                    "hidden": True,
                    "displayName": "Hidden base",
                    "generator": "Ninja",
                    "cacheVariables": {"CMAKE_BUILD_TYPE": "Release", "TEAM_FLAG": "ON"},
                },
                {
                    "name": "from-hidden",
                    "displayName": "Team visible child",
                    "inherits": "hidden-base",
                    "cacheVariables": {"CMAKE_BUILD_TYPE": "RelWithDebInfo"},
                },
                {"name": "hidden", "generator": "Ninja", "hidden": True},
            ],
        }
        return {
            "CMakeLists.txt": "cmake_minimum_required(VERSION 3.25)\nproject(Wizard C)\n",
            "CMakePresets.json": json.dumps(presets),
            "src/main.c": "int main(void){return 0;}\n",
        }

    def test_inspection_is_readonly_lists_presets_and_configurations(self) -> None:
        """@verifies TW-LLR-044
        @verifies TW-LLR-045
        @verifies TW-LLR-046
        """

        archive64 = zip_entries(self._preset_files(), "RealProject/")
        before = self.service.get_audit(self.pid, 100)
        info = self.service.inspect_source(self.pid, {
            "archiveBase64": archive64,
            "archiveFilename": "wrapped.zip",
        })["inspection"]
        self.assertTrue(info["hasCMakeLists"])
        self.assertEqual(info["unwrappedTopDirectory"], "RealProject")
        self.assertEqual(info["cmakeMinimumRequired"], "3.25")
        self.assertEqual([p["name"] for p in info["presets"]], ["ninja-rel", "vs-debug-release", "from-hidden"])
        hidden_child = next(p for p in info["presets"] if p["name"] == "from-hidden")
        self.assertEqual(hidden_child["generator"], "Ninja")
        self.assertEqual(hidden_child["buildType"], "RelWithDebInfo")
        self.assertEqual(hidden_child["displayName"], "Team visible child")
        self.assertIsNone(info["preset"])
        self.assertEqual(info["configurations"], [])
        self.assertEqual(info["configurationsSource"], "unselected")

        selected = self.service.inspect_source(self.pid, {
            "archiveBase64": archive64,
            "archiveFilename": "wrapped.zip",
            "preset": "vs-debug-release",
        })["inspection"]
        self.assertEqual(selected["generator"], "Visual Studio 17 2022")
        self.assertTrue(selected["generatorMultiConfig"])
        self.assertEqual(selected["configurations"], ["Debug", "Release", "RelWithDebInfo"])
        self.assertEqual(selected["configurationsSource"], "preset-cache")
        self.assertEqual(selected["defaultConfiguration"], "Release")
        self.assertTrue(selected["requiresConfigurationSelection"])

        single = self.service.inspect_source(self.pid, {
            "archiveBase64": archive64,
            "archiveFilename": "wrapped.zip",
            "preset": "ninja-rel",
        })["inspection"]
        self.assertEqual(single["configurations"], ["Release"])
        self.assertEqual(single["configurationsSource"], "single-config")
        self.assertFalse(single["requiresConfigurationSelection"])
        inherited = self.service.inspect_source(self.pid, {
            "archiveBase64": archive64,
            "archiveFilename": "wrapped.zip",
            "preset": "from-hidden",
        })["inspection"]
        self.assertEqual(inherited["preset"]["name"], "from-hidden")
        self.assertEqual(inherited["generator"], "Ninja")
        self.assertEqual(inherited["buildType"], "RelWithDebInfo")
        self.assertEqual(inherited["configurations"], ["RelWithDebInfo"])
        self.assertEqual(inherited["configurationsSource"], "single-config")

        with self.assertRaises(ValidationError) as caught:
            self.service.inspect_source(self.pid, {
                "archiveBase64": archive64,
                "archiveFilename": "wrapped.zip",
                "preset": "does-not-exist",
            })
        self.assertIn("does-not-exist", str(caught.exception.message))
        self.assertIn("available", caught.exception.details or {})
        self.assertEqual(self.service.get_audit(self.pid, 100), before)
        detail = self.service.project_detail(self.pid)
        self.assertEqual(detail["sourceRevisions"], [])

    def test_explicit_config_name_is_persisted_passed_and_audited(self) -> None:
        """@verifies TW-LLR-047"""

        archive64 = zip_entries(CMAKE_SOURCE)
        imported = self.service.import_source(self.pid, {
            "archiveBase64": archive64,
            "archiveFilename": "plain.zip",
            "preset": "vs-debug-release",
            "configName": "Debug",
            "actor": "tester",
        })
        sid = imported["sourceRevision"]["id"]
        self.assertEqual(imported["sourceRevision"]["configName"], "Debug")
        self.service.run_job(imported["job"]["id"])
        self.assertEqual(self.fake.config_names, ["Debug"])
        detail = self.service.project_detail(self.pid)
        rev = next(row for row in detail["sourceRevisions"] if row["id"] == sid)
        self.assertEqual(rev["status"], "ready")
        self.assertEqual(rev["configName"], "Debug")
        self.assertEqual(rev["preset"], "vs-debug-release")
        audit = self.service.get_audit(self.pid, 100)
        actions = [entry["action"] for entry in audit["audit"]]
        self.assertIn("source_import_started", actions)
        self.assertIn("source_scanned", actions)
        started = next(entry for entry in audit["audit"] if entry["action"] == "source_import_started")
        self.assertEqual(started["detail"].get("configName"), "Debug")

    def test_no_config_name_stays_unset_for_single_config_projects(self) -> None:
        """@verifies TW-LLR-047"""

        imported = self.service.import_source(self.pid, {
            "archiveBase64": zip_entries(CMAKE_SOURCE),
            "archiveFilename": "plain.zip",
            "preset": "ninja-rel",
        })
        self.service.run_job(imported["job"]["id"])
        self.assertEqual(self.fake.config_names, [None])
        with self.assertRaises(ValidationError):
            self.service.import_source(self.pid, {
                "archiveBase64": zip_entries(CMAKE_SOURCE),
                "archiveFilename": "plain.zip",
                "configName": "   ",
            })

    def test_folder_wrapped_archive_is_unwrapped_before_scan(self) -> None:
        """@verifies TW-LLR-041"""

        archive64 = zip_entries(self._preset_files(), "CMakeProject/")
        imported = self.service.import_source(self.pid, {
            "archiveBase64": archive64,
            "archiveFilename": "folder.zip",
            "preset": "ninja-rel",
        })
        self.service.run_job(imported["job"]["id"])
        self.assertEqual(len(self.fake.scan_calls), 1)
        snapshot = self.fake.scan_calls[0]["sourceDir"]
        self.assertTrue((snapshot / "CMakeLists.txt").is_file())
        self.assertTrue((snapshot / "src" / "main.c").is_file())
        self.assertFalse((snapshot / "CMakeProject").exists())
        detail = self.service.project_detail(self.pid)
        rev = detail["sourceRevisions"][0]
        self.assertEqual(rev["status"], "ready")
        scanned = next(e for e in self.service.get_audit(self.pid, 100)["audit"] if e["action"] == "source_scanned")
        self.assertEqual(scanned["detail"].get("unwrappedRoot"), "CMakeProject")

    def test_existing_v1_database_migrates_config_name_additively(self) -> None:
        """@verifies TW-LLR-047"""

        old = self.root / "old-data"
        old.mkdir()
        db = old / "platform.sqlite3"
        conn = sqlite3.connect(str(db))
        conn.executescript(
            "CREATE TABLE source_revisions (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, status TEXT NOT NULL, "
            "display_name TEXT NOT NULL, filename TEXT NOT NULL, sha256 TEXT NOT NULL DEFAULT '', size_bytes INTEGER NOT NULL DEFAULT 0, "
            "preset TEXT, build_type TEXT, generator TEXT, cmake_version TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, "
            "error TEXT, summary_json TEXT, snapshot_rel TEXT, source_root TEXT, origin TEXT NOT NULL, archive_sha256 TEXT, raw_rel TEXT, job_id TEXT);"
        )
        conn.commit()
        conn.close()
        storage = Storage(old)
        try:
            columns = {row["name"] for row in storage.query_all("PRAGMA table_info(source_revisions)")}
            self.assertIn("config_name", columns)
            version_row = storage.query_one("PRAGMA user_version")
            self.assertEqual(version_row[0], 3)
        finally:
            storage.close()
        reopened = Storage(old)
        try:
            columns = {row["name"] for row in reopened.query_all("PRAGMA table_info(source_revisions)")}
            self.assertIn("config_name", columns)
        finally:
            reopened.close()


if __name__ == "__main__":
    unittest.main()
