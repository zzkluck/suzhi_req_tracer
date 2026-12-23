"""Real-CMake and integration tests for the TraceWeave project importer.

Standard library unittest only.  The demo-preset tests really run CMake
configure against examples/cmake-adm and read its File API replies; the
evidence tests really call the frozen traceweave_engine build CLI on an
isolated stage.  No test modifies engine/, studio/, web/ or the original
examples/air-data-monitor directory.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
IMPORTER_DIR = ROOT / "project_import"
if str(IMPORTER_DIR) not in sys.path:
    sys.path.insert(0, str(IMPORTER_DIR))

from traceweave_import import SCAN_SCHEMA_VERSION, TraceWeaveImportError, scan_project  # noqa: E402
from traceweave_import.cli import write_json_atomic  # noqa: E402
from traceweave_import.evidence import build_evidence  # noqa: E402
from traceweave_import.scan import classify_target, observe_annotations, parse_define  # noqa: E402

SOURCE = ROOT / "examples" / "cmake-adm"
ENGINE_DIR = ROOT / "engine"
FIXED = "2026-11-18T00:00:00Z"
PRESETS = ("adm-core", "adm-ext-diag", "adm-with-tests")
CORE_FILES = sorted(
    [
        "include/adm.h",
        "src/adm_alert.c",
        "src/adm_altitude.c",
        "src/adm_config.c",
        "src/adm_health.c",
        "src/adm_input.c",
        "src/adm_monitor.c",
        "src/adm_output.c",
        "src/adm_watchdog.c",
    ]
)
EXTRA_EXT_FILES = ["include/adm_ext_diag.h", "src/adm_ext_diag.c"]
TEST_FILE = "tests/adm_cmake_smoke_test.c"


def _cli(args, *, env=None):
    environment = os.environ.copy()
    if env:
        environment.update(env)
    existing = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = str(IMPORTER_DIR) + (os.pathsep + existing if existing else "")
    return subprocess.run(
        [sys.executable, "-m", "traceweave_import", *[str(a) for a in args]],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=environment,
        cwd=str(ROOT),
        check=False,
    )


def _error_from(stderr: str):
    lines = [line for line in stderr.strip().splitlines() if line.strip()]
    assert len(lines) == 1, f"expected exactly one structured JSON error line, got {stderr!r}"
    payload = json.loads(lines[0])
    assert set(payload) == {"error"}, payload
    assert {"code", "message", "details"} <= set(payload["error"]), payload
    assert "Traceback" not in stderr
    return payload["error"]


class TestPureRules(unittest.TestCase):
    def test_auto_target_scope_is_transparent_token_policy(self):
        self.assertEqual(classify_target("adm_core", "STATIC_LIBRARY"), ("production", True, "included:production-target"))
        self.assertEqual(classify_target("adm_tests", "EXECUTABLE"), ("test", False, "excluded:test-target"))
        self.assertEqual(classify_target("test_adm", "EXECUTABLE"), ("test", False, "excluded:test-target"))
        self.assertEqual(classify_target("adm_smoke", "EXECUTABLE"), ("test", False, "excluded:test-target"))
        self.assertEqual(classify_target("attest", "EXECUTABLE"), ("production", True, "included:production-target"))
        self.assertEqual(classify_target("adm_codegen_tool", "EXECUTABLE"), ("toolchain", False, "excluded:toolchain-target"))
        self.assertEqual(classify_target("adm_docs", "EXECUTABLE"), ("toolchain", False, "excluded:toolchain-target"))
        self.assertEqual(classify_target("adm_bench", "EXECUTABLE"), ("other", False, "excluded:other-target"))
        self.assertEqual(classify_target("adm_core", "INTERFACE_LIBRARY"), ("other", False, "excluded:other-target"))
        # FOLDER is also considered.
        self.assertEqual(classify_target("adm_helpers", "EXECUTABLE", "Tests"), ("test", False, "excluded:test-target"))

    def test_doc_line_annotation_observer_does_not_match_code_strings(self):
        text = (
            'const char *s = "@satisfies SSY-LLR-001";\n'
            " * @satisfies SSY-LLR-005, SSY-LLR-011\n"
            " * ordinary comment text\n"
            " /* @satisfies SSY-LLR-099 */\n"
            " * \\satisfies SSY-LLR-012\n"
        )
        self.assertEqual(
            observe_annotations(text),
            [
                {"tag": "@satisfies", "llrIds": ["SSY-LLR-005", "SSY-LLR-011"], "line": 2},
                {"tag": "@satisfies", "llrIds": ["SSY-LLR-099"], "line": 4},
                {"tag": "@satisfies", "llrIds": ["SSY-LLR-012"], "line": 5},
            ],
        )

    def test_parse_define_rejects_bad_forms(self):
        self.assertEqual(parse_define("ADM_ENABLE_EXT_DIAG=ON"), ("ADM_ENABLE_EXT_DIAG", "ON"))
        self.assertEqual(parse_define("CMAKE_C_FLAGS:STRING=-Wall"), ("CMAKE_C_FLAGS", "-Wall"))
        for bad in ("NO_EQUALS", "=x", "1BAD=x", "BAD-NAME=x"):
            with self.assertRaises(TraceWeaveImportError) as ctx:
                parse_define(bad)
            self.assertEqual(ctx.exception.code, "INVALID_DEFINE")


class TestDemoPresetsRealCMake(unittest.TestCase):
    """Each preset is configured for real; assertions read only importer outputs."""

    @classmethod
    def setUpClass(cls):
        cls._temp = tempfile.TemporaryDirectory(prefix="tw-import-tests-")
        cls.tmp = Path(cls._temp.name)
        cls.cache = cls.tmp / "cache"
        cls.cache.mkdir()
        cls.scans = {}
        cls.contexts = {}
        for preset in PRESETS:
            sink = {}
            cls.scans[preset] = scan_project(
                SOURCE,
                preset=preset,
                build_dir=cls.cache / preset,
                generated_at=FIXED,
                _context_sink=sink,
            )
            cls.contexts[preset] = sink
        cls.core = cls.scans["adm-core"]
        cls.ext = cls.scans["adm-ext-diag"]
        cls.tests = cls.scans["adm-with-tests"]

    @classmethod
    def tearDownClass(cls):
        cls._temp.cleanup()

    @staticmethod
    def by_file(scan):
        return {item["file"]: item for item in scan["sources"]}

    def test_core_scope_is_exactly_eight_product_units_and_public_header(self):
        included = [item["file"] for item in self.core["includedSources"]]
        self.assertEqual(included, CORE_FILES)
        self.assertEqual(self.core["excludedSources"], [])
        self.assertEqual(
            self.core["summary"],
            {
                "targetsTotal": 1,
                "targetsIncluded": 1,
                "translationUnits": 8,
                "headers": 1,
                "generated": 0,
                "excluded": 0,
                "uniqueSourceFiles": 9,
                "includedSourceFiles": 9,
                "excludedSourceFiles": 0,
                "llrIdsObserved": 11,
                "annotationsObserved": 15,
                "annotationLinesObserved": 14,
            },
        )
        self.assertNotIn("src/adm_ext_diag.c", self.by_file(self.core))
        self.assertNotIn(TEST_FILE, self.by_file(self.core))
        self.assertTrue(all(item["included"] and item["scope"] == "production" and not item["generated"] for item in self.core["sources"]))
        self.assertTrue(all(item["targets"] == ["adm_core"] for item in self.core["sources"]))
        self.assertEqual([item["file"] for item in self.core["includedSources"]], included)
        self.assertEqual(self.core["includedSources"] + self.core["excludedSources"], self.core["sources"])

    def test_core_metadata_presets_and_compile_group(self):
        self.assertEqual(self.core["schemaVersion"], SCAN_SCHEMA_VERSION)
        self.assertEqual(self.core["generatedAt"], FIXED)
        self.assertEqual(self.core["project"]["sourceDir"], ".")
        self.assertEqual(self.core["project"]["name"], "adm_air_data_monitor")
        self.assertIn("synthetic demo", self.core["project"]["description"].lower())
        # The harness supports modern CMake releases; assert structural
        # validity and internal consistency instead of freezing the version
        # installed on one developer machine (CI runs a newer Ubuntu CMake).
        self.assertRegex(self.core["cmake"]["version"], r"^\d+\.\d+\.\d+")
        self.assertEqual(self.core["cmake"]["generator"], "Ninja")
        self.assertEqual(self.core["cmake"]["preset"], "adm-core")
        self.assertEqual(self.core["cmake"]["buildType"], "Release")
        self.assertEqual(self.core["cmake"]["system"], f"{platform.system()}-{platform.machine()}")
        self.assertEqual(self.core["config"]["preset"], "adm-core")
        self.assertEqual(self.core["config"]["defines"], ["ADM_ENABLE_EXT_DIAG=OFF", "ADM_BUILD_TESTS=OFF"])
        self.assertEqual(self.core["config"]["configName"], "Release")
        self.assertTrue(self.core["config"]["compiler"])
        self.assertEqual(self.core["warnings"], [])
        self.assertEqual(
            self.core["toolVersions"]["cmake"],
            self.core["cmake"]["version"],
        )
        self.assertEqual(self.core["toolVersions"]["generator"], "Ninja")
        self.assertEqual(self.core["toolVersions"]["compilers"]["C"], self.core["config"]["compiler"])

        self.assertEqual([p["name"] for p in self.core["presets"]], list(PRESETS))
        self.assertEqual([p["selected"] for p in self.core["presets"]], [True, False, False])
        for p in self.core["presets"]:
            self.assertEqual(p["generator"], "Ninja")
            self.assertTrue(p["displayName"])
            self.assertIn("SYNTHETIC DEMO", p["description"])
            self.assertFalse(p["hidden"])
        self.assertEqual(self.core["presets"][0]["buildType"], "Release")
        self.assertEqual(self.core["presets"][1]["defines"], ["ADM_ENABLE_EXT_DIAG=ON", "ADM_BUILD_TESTS=OFF"])
        self.assertEqual(self.core["presets"][1]["inherits"], "adm-core")
        self.assertEqual(self.core["presets"][2]["buildType"], "Debug")
        self.assertEqual(self.ext["presets"][1]["selected"], True)
        self.assertEqual(self.tests["presets"][2]["selected"], True)

        self.assertEqual(len(self.core["targets"]), 1)
        target = self.core["targets"][0]
        self.assertEqual(
            (target["name"], target["type"], target["scope"], target["included"], target["reason"]),
            ("adm_core", "STATIC_LIBRARY", "production", True, "included:production-target"),
        )
        self.assertEqual(target["artifacts"], ["libadm_core.a"])
        # File API preserves the target's declaration order (compiled sources first, header last).
        self.assertEqual(sorted(target["sources"]), CORE_FILES)
        self.assertEqual(target["sources"], [name for name in CORE_FILES if name.startswith("src/")] + ["include/adm.h"])
        self.assertEqual(len(target["compileGroups"]), 1)
        group = target["compileGroups"][0]
        self.assertEqual(group["language"], "C")
        self.assertEqual(group["compiler"], self.core["config"]["compiler"])
        self.assertEqual(group["includes"], ["include"])
        self.assertEqual(group["defines"], [])
        self.assertEqual(group["languageStandard"], "11")
        for flag in ("-std=c11", "-O3", "-DNDEBUG", "-Wall", "-Wextra", "-Werror", "-pedantic"):
            self.assertIn(flag, group["flags"])
        header = self.by_file(self.core)["include/adm.h"]
        self.assertEqual(header["roles"], ["header"])
        self.assertEqual(header["languages"], [])
        self.assertNotIn("compile", header)
        self.assertEqual(header["scope"], "production")
        self.assertTrue(header["included"])
        self.assertEqual(header["annotations"], [])
        for filename in CORE_FILES:
            if filename.endswith(".c"):
                item = self.by_file(self.core)[filename]
                self.assertEqual(item["roles"], ["translation_unit"])
                self.assertEqual(item["languages"], ["C"])
                self.assertEqual(item["compile"], group)
                self.assertIsInstance(item["annotations"], list)
                # Only some TUs carry trace tags; adm_config.c, adm_monitor.c and
                # adm_watchdog.c deliberately carry none in the copied ADM core.
                if filename in ("src/adm_config.c", "src/adm_monitor.c", "src/adm_watchdog.c"):
                    self.assertEqual(item["annotations"], [])
        self.assertIn({"tag": "@satisfies", "llrIds": ["SSY-LLR-099"], "line": 42}, self.by_file(self.core)["src/adm_health.c"]["annotations"])
        observed = sorted({rid for item in self.core["sources"] for ann in item["annotations"] for rid in ann["llrIds"]})
        self.assertEqual(len(observed), self.core["summary"]["llrIdsObserved"])
        self.assertIn("SSY-LLR-099", observed)
        self.assertNotIn("SSY-LLR-013", observed)

    def test_ext_diag_really_adds_only_the_two_optional_files(self):
        core_files = {item["file"] for item in self.core["includedSources"]}
        ext_files = {item["file"] for item in self.ext["includedSources"]}
        self.assertEqual(sorted(ext_files - core_files), EXTRA_EXT_FILES)
        self.assertEqual(core_files - ext_files, set())
        self.assertEqual([item["file"] for item in self.ext["includedSources"]], sorted(core_files | set(EXTRA_EXT_FILES)))
        self.assertEqual(self.ext["excludedSources"], [])
        self.assertEqual(self.ext["config"]["defines"], ["ADM_ENABLE_EXT_DIAG=ON", "ADM_BUILD_TESTS=OFF"])
        self.assertEqual(self.ext["cmake"]["buildType"], "Release")
        self.assertEqual(
            (self.ext["summary"]["translationUnits"], self.ext["summary"]["headers"], self.ext["summary"]["excluded"], self.ext["summary"]["uniqueSourceFiles"], self.ext["summary"]["llrIdsObserved"], self.ext["summary"]["annotationsObserved"]),
            (9, 2, 0, 11, 12, 16),
        )
        source = self.by_file(self.ext)["src/adm_ext_diag.c"]
        self.assertEqual(source["roles"], ["translation_unit"])
        self.assertEqual(source["languages"], ["C"])
        self.assertEqual(source["targets"], ["adm_core"])
        self.assertEqual((source["scope"], source["included"], source["generated"]), ("production", True, False))
        self.assertEqual(source["annotations"], [{"tag": "@satisfies", "llrIds": ["SSY-LLR-013"], "line": 39}])
        self.assertEqual(source["compile"]["defines"], ["ADM_ENABLE_EXT_DIAG=1"])
        self.assertEqual(self.ext["targets"][0]["compileGroups"][0]["defines"], ["ADM_ENABLE_EXT_DIAG=1"])
        self.assertIn("-std=c11", source["compile"]["flags"])
        header = self.by_file(self.ext)["include/adm_ext_diag.h"]
        self.assertEqual(header["roles"], ["header"])
        self.assertEqual(header["languages"], [])
        self.assertTrue(header["included"])
        self.assertEqual(header["targets"], ["adm_core"])
        # A common source keeps byte-identical annotations and flags.  The ext
        # target's PUBLIC compile definition applies to every TU in that target,
        # so adm_input.c's ext compile.defines truthfully includes it.
        core_input = self.by_file(self.core)["src/adm_input.c"]
        ext_input = self.by_file(self.ext)["src/adm_input.c"]
        self.assertEqual(ext_input["annotations"], core_input["annotations"])
        self.assertEqual(ext_input["compile"]["flags"], core_input["compile"]["flags"])
        self.assertEqual(core_input["compile"]["defines"], [])
        self.assertEqual(ext_input["compile"]["defines"], ["ADM_ENABLE_EXT_DIAG=1"])

    def test_with_tests_lists_test_target_but_excludes_it_from_production(self):
        self.assertEqual((self.tests["summary"]["targetsTotal"], self.tests["summary"]["targetsIncluded"]), (2, 1))
        self.assertEqual(self.tests["config"]["defines"], ["ADM_ENABLE_EXT_DIAG=OFF", "ADM_BUILD_TESTS=ON"])
        self.assertEqual(self.tests["cmake"]["buildType"], "Debug")
        targets = {item["name"]: item for item in self.tests["targets"]}
        self.assertEqual(sorted(targets), ["adm_core", "adm_tests"])
        self.assertEqual((targets["adm_core"]["type"], targets["adm_core"]["scope"], targets["adm_core"]["included"]), ("STATIC_LIBRARY", "production", True))
        self.assertEqual(
            (targets["adm_tests"]["type"], targets["adm_tests"]["scope"], targets["adm_tests"]["included"], targets["adm_tests"]["reason"]),
            ("EXECUTABLE", "test", False, "excluded:test-target"),
        )
        self.assertEqual(targets["adm_tests"]["artifacts"], ["adm_tests"])
        self.assertEqual(targets["adm_tests"]["sources"], [TEST_FILE])
        self.assertEqual(targets["adm_tests"]["compileGroups"][0]["language"], "C")
        self.assertEqual(targets["adm_tests"]["compileGroups"][0]["languageStandard"], "11")
        self.assertEqual({item["file"] for item in self.tests["includedSources"]}, set(CORE_FILES))
        self.assertEqual(len(self.tests["excludedSources"]), 1)
        excluded = self.tests["excludedSources"][0]
        self.assertEqual(
            {k: excluded[k] for k in ("file", "roles", "languages", "targets", "scope", "included", "reason", "generated")},
            {
                "file": TEST_FILE,
                "roles": ["translation_unit"],
                "languages": ["C"],
                "targets": ["adm_tests"],
                "scope": "test",
                "included": False,
                "reason": "excluded:test-target",
                "generated": False,
            },
        )
        self.assertEqual(excluded["annotations"], [{"tag": "@satisfies", "llrIds": ["SSY-LLR-001"], "line": 22}])
        self.assertIn("-g", excluded["compile"]["flags"])
        self.assertEqual(self.tests["summary"]["excluded"], 1)
        self.assertEqual(self.tests["summary"]["uniqueSourceFiles"], 10)
        self.assertEqual(self.tests["summary"]["includedSourceFiles"], 9)
        self.assertEqual(self.tests["summary"]["excludedSourceFiles"], 1)
        self.assertEqual((self.tests["summary"]["translationUnits"], self.tests["summary"]["headers"]), (8, 1))
        # The observed count covers included files only; the test's tag is not counted as a product annotation.
        self.assertEqual((self.tests["summary"]["llrIdsObserved"], self.tests["summary"]["annotationsObserved"]), (11, 15))
        self.assertIn("-g", targets["adm_core"]["compileGroups"][0]["flags"])
        self.assertNotIn("-O3", targets["adm_core"]["compileGroups"][0]["flags"])

    def test_relative_posix_paths_and_no_absolute_user_path_leak(self):
        forbidden = [str(SOURCE), str(SOURCE.resolve()), str(ROOT), str(ROOT.resolve())]
        for name, scan in self.scans.items():
            text = json.dumps(scan, ensure_ascii=False)
            self.assertNotIn("/Users/", text, name)
            for needle in forbidden:
                if needle and needle not in ("/", "."):
                    self.assertNotIn(needle, text, name)
            self.assertEqual(scan["project"]["sourceDir"], ".")
            self.assertFalse(Path(scan["cmake"]["binaryDir"]).is_absolute(), scan["cmake"]["binaryDir"])
            self.assertFalse(scan["cmake"]["binaryDir"].startswith("/"))
            self.assertNotIn("\\", scan["cmake"]["binaryDir"])
            for item in scan["sources"]:
                self.assertFalse(Path(item["file"]).is_absolute(), item["file"])
                self.assertNotIn("\\", item["file"])
                self.assertNotIn("..", Path(item["file"]).parts)
            for target in scan["targets"]:
                for artifact in target["artifacts"]:
                    self.assertFalse(Path(artifact).is_absolute())
                    self.assertNotIn("\\", artifact)
                for group in target["compileGroups"]:
                    for include in group["includes"]:
                        self.assertFalse(Path(include).is_absolute(), include)
                        self.assertNotIn("\\", include)
        # The temporary build dir is outside the source tree, so its *relative*
        # binaryDir legitimately contains some leading ".." segments; it is
        # never emitted as an absolute path.  The committed demo artifacts use
        # the deterministic repo-relative project_import/build/cmake-work path.
        for scan in self.scans.values():
            binary_dir = scan["cmake"]["binaryDir"]
            self.assertTrue(binary_dir.startswith("../"))
            self.assertFalse(os.path.isabs(binary_dir))


class TestGeneratedSourcesAndExplicitSelection(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory(prefix="tw-import-fixture-")
        self.tmp = Path(self._temp.name)

    def tearDown(self):
        self._temp.cleanup()

    def _generated_project(self):
        source = self.tmp / "toy"
        source.mkdir()
        (source / "main.c").write_text("int generated_table(void);\nint toy_value(void) { return generated_table(); }\n", encoding="utf-8")
        (source / "CMakeLists.txt").write_text(
            "cmake_minimum_required(VERSION 3.25)\n"
            "project(toy_generated LANGUAGES C)\n"
            'file(GENERATE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/generated_table.c" CONTENT "/* @satisfies SSY-LLR-001 */\\nint generated_table(void) { return 42; }\\n")\n'
            'add_library(toy STATIC main.c "${CMAKE_CURRENT_BINARY_DIR}/generated_table.c")\n',
            encoding="utf-8",
        )
        return source

    def test_generated_translation_unit_is_marked_and_excluded_from_evidence_scope(self):
        source = self._generated_project()
        build = self.tmp / "build-generated"
        scan = scan_project(source, generator="Ninja", build_dir=build, generated_at=FIXED)
        self.assertEqual(scan["warnings"], [])
        self.assertEqual((scan["summary"]["targetsTotal"], scan["summary"]["targetsIncluded"]), (1, 1))
        self.assertEqual(
            {k: scan["summary"][k] for k in ("translationUnits", "headers", "generated", "excluded", "uniqueSourceFiles", "includedSourceFiles", "excludedSourceFiles", "llrIdsObserved", "annotationsObserved")},
            {
                "translationUnits": 1,
                "headers": 0,
                "generated": 1,
                "excluded": 1,
                "uniqueSourceFiles": 2,
                "includedSourceFiles": 1,
                "excludedSourceFiles": 1,
                "llrIdsObserved": 0,
                "annotationsObserved": 0,
            },
        )
        by_file = {item["file"]: item for item in scan["sources"]}
        main = by_file["main.c"]
        self.assertEqual((main["roles"], main["scope"], main["included"], main["generated"]), (["translation_unit"], "production", True, False))
        generated = [item for item in scan["sources"] if item["generated"]]
        self.assertEqual(len(generated), 1)
        generated = generated[0]
        self.assertTrue(generated["file"].endswith("/generated_table.c"), generated["file"])
        self.assertIn("build-generated", generated["file"])
        self.assertFalse(Path(generated["file"]).is_absolute())
        self.assertEqual(generated["roles"], ["translation_unit"])
        self.assertEqual(generated["scope"], "generated")
        self.assertFalse(generated["included"])
        self.assertEqual(generated["reason"], "excluded:generated-artifact")
        # Generated code is not treated as human-authored annotation evidence.
        self.assertEqual(generated["annotations"], [])
        self.assertEqual(scan["excludedSources"], [generated])
        self.assertEqual(scan["cmake"]["generator"], "Ninja")
        self.assertIsNone(scan["cmake"]["preset"])
        self.assertIsNone(scan["cmake"]["buildType"])
        self.assertNotIn(str(self.tmp), json.dumps(scan, ensure_ascii=False))
        raw_target = json.loads(next((build / ".cmake/api/v1/reply").glob("target-toy-*.json")).read_text(encoding="utf-8"))
        self.assertTrue(any(item.get("isGenerated") is True for item in raw_target["sources"]))

    def test_multi_config_generator_requires_explicit_config_then_selects_requested(self):
        source = self._generated_project()
        build = self.tmp / "build-multi"
        with self.assertRaises(TraceWeaveImportError) as ctx:
            scan_project(source, generator="Ninja Multi-Config", build_dir=build, generated_at=FIXED)
        if ctx.exception.code == "CONFIGURE_FAILED":
            self.skipTest("Ninja Multi-Config generator is not installed on this machine")
        self.assertEqual(ctx.exception.code, "MULTI_CONFIG_REQUIRES_CONFIG")
        self.assertTrue(ctx.exception.details["generatorMultiConfig"])
        self.assertIn("Release", ctx.exception.details["available"])
        self.assertIn("Debug", ctx.exception.details["available"])
        scan = scan_project(source, generator="Ninja Multi-Config", build_dir=build, config_name="Release", generated_at=FIXED)
        self.assertEqual(scan["cmake"]["generator"], "Ninja Multi-Config")
        self.assertEqual(scan["cmake"]["buildType"], "Release")
        self.assertEqual(scan["config"]["configName"], "Release")
        self.assertEqual(scan["summary"]["generated"], 1)
        with self.assertRaises(TraceWeaveImportError) as ctx:
            scan_project(source, generator="Ninja Multi-Config", build_dir=build, config_name="Bogus", generated_at=FIXED)
        self.assertEqual(ctx.exception.code, "UNKNOWN_CONFIG")

    def test_explicit_target_overrides_are_listed_with_reasons(self):
        build = self.tmp / "build-overrides"
        excluded = scan_project(SOURCE, preset="adm-core", build_dir=build, exclude_targets=["adm_core"], generated_at=FIXED)
        self.assertEqual(excluded["targets"][0]["included"], False)
        self.assertEqual(excluded["targets"][0]["reason"], "excluded:exclude-target-override")
        self.assertEqual(excluded["summary"]["targetsIncluded"], 0)
        self.assertEqual(excluded["summary"]["translationUnits"], 0)
        self.assertEqual(excluded["summary"]["headers"], 0)
        self.assertEqual(excluded["summary"]["excluded"], 9)
        self.assertTrue(all(not item["included"] and item["reason"] == "excluded:exclude-target-override" for item in excluded["sources"]))
        self.assertEqual(excluded["includedSources"], [])
        included = scan_project(SOURCE, preset="adm-with-tests", build_dir=build, include_targets=["adm_tests"], generated_at=FIXED)
        targets = {item["name"]: item for item in included["targets"]}
        self.assertEqual((targets["adm_tests"]["scope"], targets["adm_tests"]["included"], targets["adm_tests"]["reason"]), ("production", True, "included:include-target-override"))
        self.assertEqual((targets["adm_core"]["included"], targets["adm_core"]["reason"]), (True, "included:production-target"))
        self.assertEqual(included["summary"]["targetsIncluded"], 2)
        self.assertEqual((included["summary"]["translationUnits"], included["summary"]["headers"], included["summary"]["excluded"]), (9, 1, 0))
        self.assertEqual(included["summary"]["uniqueSourceFiles"], 10)
        test_item = next(item for item in included["sources"] if item["file"] == TEST_FILE)
        self.assertEqual((test_item["scope"], test_item["included"], test_item["reason"]), ("production", True, "included:include-target-override"))
        # The test's SSY-LLR-001 is already observed in product code, so the
        # unique ID count is unchanged; its extra tag instance raises the tally.
        self.assertEqual(included["summary"]["llrIdsObserved"], 11)
        self.assertEqual(included["summary"]["annotationsObserved"], 16)


class TestOfflineExistingReply(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._temp = tempfile.TemporaryDirectory(prefix="tw-import-offline-")
        cls.tmp = Path(cls._temp.name)
        cls.build = cls.tmp / "existing-core-build"
        cls.fresh_sink = {}
        cls.fresh = scan_project(SOURCE, preset="adm-core", build_dir=cls.build, generated_at=FIXED, _context_sink=cls.fresh_sink)

    @classmethod
    def tearDownClass(cls):
        cls._temp.cleanup()

    def test_no_configure_reads_existing_reply_without_any_subprocess(self):
        before = sorted(str(p.relative_to(self.build)) for p in self.build.rglob("*") if p.is_file())
        with mock.patch("traceweave_import.cmake_api.subprocess.run", side_effect=AssertionError("offline mode must not start CMake")):
            offline = scan_project(SOURCE, build_dir=self.build, no_configure=True, generated_at=FIXED)
        after = sorted(str(p.relative_to(self.build)) for p in self.build.rglob("*") if p.is_file())
        self.assertEqual(before, after, "offline read must not mutate the reply directory")
        for key in ("schemaVersion", "generatedAt", "project", "cmake", "config", "presets", "summary", "sources", "includedSources", "excludedSources", "targets", "toolVersions"):
            self.assertEqual(offline[key], self.fresh[key], key)
        self.assertIn("offline-reply:cmake-not-invoked", offline["warnings"])
        self.assertEqual(offline["config"]["preset"], "adm-core")
        self.assertEqual(offline["cmake"]["preset"], "adm-core")
        self.assertNotIn("/Users/", json.dumps(offline, ensure_ascii=False))
        self.assertFalse(os.path.isabs(offline["cmake"]["binaryDir"]))
        self.assertFalse(offline["cmake"]["binaryDir"].startswith("/"))

    def test_from_existing_reply_cli_succeeds_with_no_cmake_on_path(self):
        out = self.tmp / "offline-cli-scan.json"
        env = {"PATH": "/nonexistent-traceweave-offline-path"}
        result = _cli(
            ["--source", SOURCE, "--from-existing-reply", self.build, "--out", out, "--generated-at", FIXED],
            env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("scan written:", result.stdout)
        document = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(document["schemaVersion"], SCAN_SCHEMA_VERSION)
        self.assertEqual(document["warnings"], ["offline-reply:cmake-not-invoked"])
        self.assertEqual(document["summary"]["translationUnits"], 8)
        self.assertEqual(document["config"]["preset"], "adm-core")
        # --no-configure spelling with --build-dir is equivalent.
        out2 = self.tmp / "offline-cli-scan-2.json"
        result2 = _cli(
            ["--source", SOURCE, "--no-configure", "--build-dir", self.build, "--out", out2, "--generated-at", FIXED],
            env=env,
        )
        self.assertEqual(result2.returncode, 0, result2.stderr)
        self.assertEqual(json.loads(out2.read_text(encoding="utf-8")), document)

    def test_foreign_ci_reply_without_importer_sidecar_is_read_offline_conservatively(self):
        foreign = self.tmp / "ci-artifact-reply"
        shutil.copytree(self.build / ".cmake" / "api" / "v1" / "reply", foreign / ".cmake" / "api" / "v1" / "reply")
        with mock.patch("traceweave_import.cmake_api.subprocess.run", side_effect=AssertionError("must not configure")):
            scan = scan_project(SOURCE, from_existing_reply=foreign, generated_at=FIXED)
        self.assertIsNone(scan["cmake"]["preset"])
        self.assertIsNone(scan["config"]["preset"])
        self.assertEqual([p["selected"] for p in scan["presets"]], [False, False, False])
        self.assertEqual(scan["cmake"]["generator"], "Ninja")
        self.assertRegex(scan["cmake"]["version"], r"^\d+\.\d+\.\d+")
        # Reading an existing File API reply must report the producer's
        # version, not a literal version from the machine running the test.
        self.assertEqual(scan["cmake"]["version"], self.fresh["cmake"]["version"])
        self.assertEqual(scan["cmake"]["buildType"], "Release")
        self.assertEqual(set(scan["config"]["defines"]), {"ADM_ENABLE_EXT_DIAG=OFF", "ADM_BUILD_TESTS=OFF"})
        self.assertEqual(scan["summary"], self.fresh["summary"])
        self.assertEqual([s["file"] for s in scan["includedSources"]], CORE_FILES)
        self.assertIn("offline-reply:cmake-not-invoked", scan["warnings"])


class TestStructuredFailures(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory(prefix="tw-import-errors-")
        self.tmp = Path(self._temp.name)

    def tearDown(self):
        self._temp.cleanup()

    def _assert_error(self, result, code, *, out=None):
        self.assertEqual(result.returncode, 2, (result.stdout, result.stderr))
        error = _error_from(result.stderr)
        self.assertEqual(error["code"], code, error)
        if out is not None:
            self.assertFalse(out.exists(), "failure must not create the output file")

    def test_nonexistent_source(self):
        out = self.tmp / "out.json"
        result = _cli(["--source", self.tmp / "does-not-exist", "--out", out])
        self._assert_error(result, "SOURCE_NOT_FOUND", out=out)

    def test_directory_without_cmakelists(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        out = self.tmp / "out.json"
        result = _cli(["--source", empty, "--out", out])
        self._assert_error(result, "MISSING_CMAKELISTS", out=out)

    def test_bad_preset(self):
        out = self.tmp / "out.json"
        result = _cli(["--source", SOURCE, "--preset", "no-such-preset", "--out", out])
        self._assert_error(result, "PRESET_NOT_FOUND", out=out)
        error = json.loads(result.stderr.strip())
        self.assertEqual(error["error"]["details"]["available"], list(PRESETS))

    def test_invalid_define_is_rejected_before_configure(self):
        out = self.tmp / "out.json"
        result = _cli(["--source", SOURCE, "--preset", "adm-core", "--out", out, "--build-dir", self.tmp / "unused", "-D", "NO_EQUALS"])
        self._assert_error(result, "INVALID_DEFINE", out=out)
        self.assertFalse((self.tmp / "unused").exists())

    def test_cmake_nonzero_is_structured_and_never_writes_output(self):
        source = self.tmp / "failing-project"
        source.mkdir()
        (source / "CMakeLists.txt").write_text(
            'cmake_minimum_required(VERSION 3.25)\nproject(intentional_failure NONE)\nmessage(FATAL_ERROR "intentional traceweave test configure failure")\n',
            encoding="utf-8",
        )
        out = self.tmp / "existing-output.json"
        out.write_text("SENTINEL: keep existing output intact\n", encoding="utf-8")
        result = _cli(
            ["--source", source, "--generator", "Ninja", "--build-dir", self.tmp / "failed-build", "--out", out, "--timeout", "120"]
        )
        self.assertEqual(result.returncode, 2)
        error = _error_from(result.stderr)
        self.assertEqual(error["code"], "CONFIGURE_FAILED")
        self.assertNotEqual(error["details"]["exitCode"], 0)
        self.assertIn("intentional traceweave test configure failure", error["details"]["stderrTail"])
        self.assertEqual(out.read_text(encoding="utf-8"), "SENTINEL: keep existing output intact\n")
        leftovers = [p.name for p in self.tmp.iterdir() if p.name.startswith(".existing-output.json.")]
        self.assertEqual(leftovers, [])

    def test_missing_cmakelists_source_file_is_not_accepted_as_project(self):
        file_path = self.tmp / "notes.txt"
        file_path.write_text("not a project\n", encoding="utf-8")
        out = self.tmp / "out.json"
        result = _cli(["--source", file_path, "--out", out])
        self._assert_error(result, "INVALID_SOURCE", out=out)

    def test_cmakelists_file_path_is_accepted_as_its_parent(self):
        build = self.tmp / "from-file-path-build"
        out = self.tmp / "ok.json"
        result = _cli(["--source", SOURCE / "CMakeLists.txt", "--preset", "adm-core", "--build-dir", build, "--out", out, "--generated-at", FIXED])
        self.assertEqual(result.returncode, 0, result.stderr)
        scan = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(scan["schemaVersion"], SCAN_SCHEMA_VERSION)
        self.assertEqual((scan["summary"]["translationUnits"], scan["summary"]["headers"]), (8, 1))
        self.assertEqual(scan["config"]["preset"], "adm-core")


class TestEvidenceFromIncludedScope(unittest.TestCase):
    """Real frozen engine build on isolated staging; no engine code is changed."""

    @classmethod
    def setUpClass(cls):
        cls._temp = tempfile.TemporaryDirectory(prefix="tw-import-evidence-tests-")
        cls.tmp = Path(cls._temp.name)
        cls.cache = cls.tmp / "cache"
        cls.cache.mkdir()
        cls.scans = {}
        for preset in PRESETS:
            cls.scans[preset] = scan_project(SOURCE, preset=preset, build_dir=cls.cache / preset, generated_at=FIXED)

    @classmethod
    def tearDownClass(cls):
        cls._temp.cleanup()

    def _build(self, scan, name):
        out = self.tmp / name
        sink = {}
        model = build_evidence(scan, source=SOURCE, out=out, engine_dir=ENGINE_DIR, generated_at=FIXED, _context_sink=sink)
        return model, sink, out

    def test_core_ext_and_with_tests_real_engine_stats_and_scope(self):
        expected = {
            "adm-core": {"requirements": 12, "covered": 10, "gaps": 2, "coveragePct": 83.3, "validLocations": 14, "orphanReferences": 1, "totalAnnotations": 15, "issues": 1},
            "adm-ext-diag": {"requirements": 12, "covered": 10, "gaps": 2, "coveragePct": 83.3, "validLocations": 14, "orphanReferences": 2, "totalAnnotations": 16, "issues": 2},
            "adm-with-tests": {"requirements": 12, "covered": 10, "gaps": 2, "coveragePct": 83.3, "validLocations": 14, "orphanReferences": 1, "totalAnnotations": 15, "issues": 1},
        }
        models = {}
        outputs = {}
        for preset in PRESETS:
            model, sink, out = self._build(self.scans[preset], f"evidence-{preset}.json")
            models[preset] = model
            outputs[preset] = out
            self.assertEqual(model["schemaVersion"], "traceweave/v1")
            self.assertIs(model["demo"], True)
            self.assertEqual(model["generatedAt"], FIXED)
            self.assertEqual(model["project"]["name"], "ADM 大气数据监控器（合成演示）")
            self.assertEqual(model["stats"], expected[preset], preset)
            included = sorted(item["file"] for item in self.scans[preset]["includedSources"])
            self.assertEqual(sink["stagedIncludedFiles"], included)
            self.assertEqual(set(model["codeContents"]), set(included))
            self.assertEqual({item["file"] for item in model["sources"]["codeFiles"]}, set(included))
            self.assertEqual(len(model["sources"]["codeFiles"]), len(included))
            self.assertEqual(sink["doorsSnapshots"], ["requirements/LLR_Snapshot.doors.csv"])
            self.assertFalse(Path(sink["stage"]).exists(), "temporary stage must be removed")
            self.assertEqual({gap["requirementId"] for gap in model["gaps"]}, {"SSY-LLR-008", "SSY-LLR-009"})
        self.assertEqual([o["requirementId"] for o in models["adm-core"]["orphans"]], ["SSY-LLR-099"])
        self.assertEqual({o["requirementId"] for o in models["adm-ext-diag"]["orphans"]}, {"SSY-LLR-013", "SSY-LLR-099"})
        orphan_013 = next(o for o in models["adm-ext-diag"]["orphans"] if o["requirementId"] == "SSY-LLR-013")
        self.assertEqual((orphan_013["file"], orphan_013["symbol"]), ("src/adm_ext_diag.c", "adm_ext_diag_stale_channels"))
        self.assertEqual([o["requirementId"] for o in models["adm-with-tests"]["orphans"]], ["SSY-LLR-099"])
        for preset, model in models.items():
            self.assertNotIn(TEST_FILE, model["codeContents"], preset)
            self.assertIn("ORPHAN_REFERENCE", {issue["code"] for issue in model["issues"]})
        # with-tests has exactly the same evidence scope and bytes as core: the test target/file is excluded.
        self.assertNotIn("src/adm_ext_diag.c", models["adm-with-tests"]["codeContents"])
        self.assertNotIn("src/adm_ext_diag.c", models["adm-core"]["codeContents"])
        self.assertIn("src/adm_ext_diag.c", models["adm-ext-diag"]["codeContents"])
        self.assertEqual(outputs["adm-core"].read_bytes(), outputs["adm-with-tests"].read_bytes())
        self.assertNotEqual(outputs["adm-core"].read_bytes(), outputs["adm-ext-diag"].read_bytes())

    def test_counterfactual_including_test_target_would_change_valid_locations(self):
        scan = copy.deepcopy(self.scans["adm-with-tests"])
        for item in scan["sources"]:
            if item["file"] == TEST_FILE:
                item["included"] = True
                item["scope"] = "production"
                item["reason"] = "counterfactual:wrongly-included-test"
        model, sink, _out = self._build(scan, "counterfactual-wrong-scope.json")
        self.assertIn(TEST_FILE, sink["stagedIncludedFiles"])
        self.assertIn(TEST_FILE, model["codeContents"])
        # Prove the exclusion is material: the test-side @satisfies tag would add a valid location and annotation.
        self.assertEqual(model["stats"]["validLocations"], 15)
        self.assertEqual(model["stats"]["totalAnnotations"], 16)
        self.assertEqual(model["stats"]["orphanReferences"], 1)
        self.assertEqual((model["stats"]["requirements"], model["stats"]["covered"], model["stats"]["gaps"], model["stats"]["coveragePct"]), (12, 10, 2, 83.3))

    def test_unsafe_traversal_path_in_scan_is_rejected_before_staging(self):
        bad = copy.deepcopy(self.scans["adm-core"])
        bad["sources"][0]["file"] = "../outside.c"
        bad["includedSources"][0]["file"] = "../outside.c"
        out = self.tmp / "must-not-exist.json"
        with self.assertRaises(TraceWeaveImportError) as ctx:
            build_evidence(bad, source=SOURCE, out=out, engine_dir=ENGINE_DIR, generated_at=FIXED)
        self.assertEqual(ctx.exception.code, "UNSAFE_SOURCE_PATH")
        self.assertFalse(out.exists())

    def test_evidence_requires_a_doors_snapshot(self):
        source = self.tmp / "no-requirements-project"
        shutil.copytree(SOURCE / "src", source / "src")
        shutil.copytree(SOURCE / "include", source / "include")
        (source / "CMakeLists.txt").write_text((SOURCE / "CMakeLists.txt").read_text(encoding="utf-8"), encoding="utf-8")
        scan = scan_project(source, generator="Ninja", build_type="Release", build_dir=self.tmp / "no-req-build", generated_at=FIXED)
        out = self.tmp / "must-not-exist-no-req.json"
        with self.assertRaises(TraceWeaveImportError) as ctx:
            build_evidence(scan, source=source, out=out, engine_dir=ENGINE_DIR, generated_at=FIXED)
        self.assertEqual(ctx.exception.code, "EVIDENCE_NO_DOORS_SNAPSHOT")
        self.assertFalse(out.exists())


class TestCommittedDemoArtifacts(unittest.TestCase):
    """The delivered demo artifacts are real, self-consistent and contain no machine paths."""

    def test_demo_files_hashes_and_stats(self):
        demo = IMPORTER_DIR / "build" / "demo"
        verification = IMPORTER_DIR / "verification"
        summary = json.loads((verification / "demo-summary.json").read_text(encoding="utf-8"))
        aggregate = json.loads((demo / "onboarding-demo.json").read_text(encoding="utf-8"))
        self.assertEqual(aggregate["schemaVersion"], "traceweave.onboarding-demo/v1")
        self.assertEqual(aggregate["presetNames"], list(PRESETS))
        self.assertEqual([p["name"] for p in aggregate["presets"]], list(PRESETS))
        for rel_path, info in summary["files"].items():
            path = ROOT / rel_path
            self.assertTrue(path.is_file(), rel_path)
            payload = path.read_bytes()
            self.assertEqual(hashlib.sha256(payload).hexdigest(), info["sha256"], rel_path)
            self.assertEqual(len(payload), info["bytes"], rel_path)
            text = payload.decode("utf-8")
            self.assertNotIn("/Users/", text, rel_path)
            self.assertNotIn(str(ROOT), text, rel_path)
            self.assertNotIn("/private/var/", text, rel_path)
        expected_stats = {
            "adm-core": (8, 1, 0, 14, 1, 15, 1),
            "adm-ext-diag": (9, 2, 0, 14, 2, 16, 2),
            "adm-with-tests": (8, 1, 1, 14, 1, 15, 1),
        }
        for entry in aggregate["presets"]:
            tu, headers, excluded, valid, orphans, annotations, issues = expected_stats[entry["name"]]
            summary_ = entry["summary"]
            stats = entry["stats"]
            self.assertEqual((summary_["translationUnits"], summary_["headers"], summary_["excluded"]), (tu, headers, excluded))
            self.assertEqual((stats["validLocations"], stats["orphanReferences"], stats["totalAnnotations"], stats["issues"]), (valid, orphans, annotations, issues))
            self.assertEqual((stats["requirements"], stats["covered"], stats["gaps"], stats["coveragePct"]), (12, 10, 2, 83.3))
            self.assertEqual(entry["scan"], json.loads((demo / f"scan-{entry['name']}.json").read_text(encoding="utf-8")))
            self.assertEqual(entry["scanSha256"], summary["presets"][entry["name"]]["scanSha256"])
            self.assertEqual(entry["evidenceSummary"]["validLocations"], valid)
            self.assertIs(entry["evidenceSummary"]["demo"], True)
        self.assertEqual(summary["presets"]["adm-core"]["evidenceSha256"], summary["presets"]["adm-with-tests"]["evidenceSha256"])
        self.assertNotEqual(summary["presets"]["adm-core"]["evidenceSha256"], summary["presets"]["adm-ext-diag"]["evidenceSha256"])
        self.assertTrue((verification / "demo-run.log").is_file())
        self.assertTrue((verification / "file-api-raw" / "adm-core").is_dir())


if __name__ == "__main__":  # pragma: no cover
    unittest.main(verbosity=2)
