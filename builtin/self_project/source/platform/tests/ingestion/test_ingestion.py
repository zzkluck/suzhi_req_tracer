"""Real end-to-end tests for the TraceWeave ingestion layer (stdlib unittest).

Run from the repository root:

    python3 -m unittest discover -s platform/tests/ingestion -v
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

_HERE = Path(__file__).resolve()
_PLATFORM_DIR = _HERE.parents[2]
_REPO_ROOT = _HERE.parents[3]
if str(_PLATFORM_DIR) not in sys.path:
    sys.path.insert(0, str(_PLATFORM_DIR))

from traceweave_platform.ingestion import (  # noqa: E402
    BASE_FILENAME,
    EXTENDED_FILENAME,
    OVERLAY_FILENAME,
    IngestionError,
    build_evidence_bundle,
    derive_id_pattern,
    scan_source,
    validate_requirements,
)

# Frozen helpers used only by tests to render/verify independent fixtures.
from tw_hierarchy.csvio import SNAPSHOT_HEADER, render_doors_snapshot  # noqa: E402
from tw_hierarchy.model import verify_model as verify_hierarchy_model  # noqa: E402
from traceweave_engine.verify import verify_model as verify_engine_model  # noqa: E402

_BOM = b"\xef\xbb\xbf"


def _acme_low_row(rid: str, title: str, text: str, pos: int) -> list[str]:
    # Legacy display values (module not an absolute DOORS path, Modified display
    # date) are exactly what the frozen R4 LLR snapshot uses and what the low
    # validator must keep accepting.
    return [rid, title, text, "AcmeLowLevel", "1.0", str(pos), f"L-{pos}", "Draft", "2026-01-01 00:00:00"]


def _acme_requirement_bytes() -> dict[str, bytes]:
    """A complete synthetic three-level snapshot using NON-SSY IDs only."""

    top = render_doors_snapshot(
        list(SNAPSHOT_HEADER),
        [["ACME-TOP-001", "Controller mission", "Deliver deterministic control outputs.", "/Acme/Top", "1.0", "10", "T-1", "Draft", "1700000000"]],
    )
    high = render_doors_snapshot(
        list(SNAPSHOT_HEADER),
        [
            ["ACME-HLR-001", "Counter output", "Produce incremented counter values.", "/Acme/HLR", "1.0", "11", "H-1", "Draft", "1700000000"],
            ["ACME-HLR-002", "Safe idle output", "Produce a safe zero output when idle.", "/Acme/HLR", "1.0", "12", "H-2", "Draft", "1700000000"],
        ],
    )
    low = render_doors_snapshot(
        list(SNAPSHOT_HEADER),
        [
            _acme_low_row("ACME-SRS-001", "Increment", "Return the input value plus one.", 1),
            _acme_low_row("ACME-SRS-002", "Zero output", "Return zero when the controller is idle.", 2),
            _acme_low_row("ACME-SRS-003", "Unimplemented watchdog", "Reset the controller after a timeout.", 3),
        ],
    )
    link_lines = [
        "LNK-1,ACME-TOP-001,ACME-HLR-001,derives,active",
        "LNK-2,ACME-TOP-001,ACME-HLR-002,derives,active",
        "LNK-3,ACME-HLR-001,ACME-SRS-001,refines,active",
        "LNK-4,ACME-HLR-002,ACME-SRS-002,refines,active",
    ]
    links = _BOM + ("LinkID,SourceID,TargetID,Relation,Status\r\n" + "\r\n".join(link_lines) + "\r\n").encode("utf-8")
    return {"top": top, "high": high, "low": low, "links": links}


def _write_acme_project(root: Path) -> None:
    """Write a tiny real CMake C project with ACME IDs and an excluded test target."""

    (root / "src").mkdir(parents=True)
    (root / "include").mkdir()
    (root / "tests").mkdir()
    (root / "CMakeLists.txt").write_text(
        "\n".join(
            [
                "cmake_minimum_required(VERSION 3.16)",
                "project(acme_demo VERSION 0.1.0 LANGUAGES C)",
                "set(CMAKE_C_STANDARD 11)",
                "add_library(acme_core STATIC src/engine.c include/acme.h)",
                "target_include_directories(acme_core PUBLIC include)",
                "add_executable(acme_tests tests/test_acme.c)",
                "target_link_libraries(acme_tests PRIVATE acme_core)",
                "",
            ]
        ),
        encoding="utf-8",
    )
    (root / "include" / "acme.h").write_text(
        "#ifndef ACME_H\n#define ACME_H\nint acme_next(int value);\nint acme_zero(void);\n#endif\n", encoding="utf-8"
    )
    (root / "src" / "engine.c").write_text(
        "\n".join(
            [
                '#include "acme.h"',
                "/**",
                " * @brief Increment the controller output.",
                " * @satisfies ACME-SRS-001",
                " */",
                "int acme_next(int value)",
                "{",
                "    return value + 1;",
                "}",
                "/**",
                " * @brief Reference a requirement that is not in the snapshot (orphan).",
                " * @satisfies ACME-SRS-999",
                " */",
                "int acme_zero(void)",
                "{",
                "    return 0;",
                "}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    # This test file is on disk and belongs to an excluded test target.  It
    # carries ACME-SRS-002; if staging ever copied excluded files, covered would
    # incorrectly become 2 and validLocations 2.
    (root / "tests" / "test_acme.c").write_text(
        "\n".join(
            [
                '#include "acme.h"',
                "/**",
                " * @brief Test-only reference that must stay outside production evidence.",
                " * @satisfies ACME-SRS-002",
                " */",
                "int acme_test_only(void)",
                "{",
                "    return acme_zero();",
                "}",
                "",
            ]
        ),
        encoding="utf-8",
    )


def _write_requirements(directory: Path, blobs: dict[str, bytes]) -> dict[str, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    names = {"top": "TOP.doors.csv", "high": "HLR.doors.csv", "low": "LLR.doors.csv", "links": "TRACE_LINKS.doors.csv"}
    result: dict[str, Path] = {}
    for role, name in names.items():
        path = directory / name
        path.write_bytes(blobs[role])
        result[role] = path
    return result


class IngestionErrorTests(unittest.TestCase):
    def test_error_fields_and_categories(self) -> None:
        err = IngestionError("CONFIGURE_FAILED", "CMake configure failed", {"exitCode": 1})
        self.assertEqual(err.code, "CONFIGURE_FAILED")
        self.assertEqual(err.message, "CMake configure failed")
        self.assertEqual(err.details, {"exitCode": 1})
        self.assertEqual(err.category, "cmake-configure")
        self.assertEqual(err.to_dict()["error"]["code"], "CONFIGURE_FAILED")
        self.assertEqual(err.to_dict()["error"]["category"], "cmake-configure")
        self.assertEqual(IngestionError("INVALID_LOW_CSV", "bad").category, "invalid-requirements")
        self.assertEqual(IngestionError("ENGINE_BUILD_FAILED", "bad").category, "model-build")
        self.assertEqual(IngestionError("OUTPUT_EXISTS", "bad").category, "output")
        self.assertEqual(IngestionError("ENGINE_TIMEOUT", "bad").category, "timeout")
        self.assertIsNone(IngestionError("X", "no details").details)

    def test_derive_pattern_is_generic_not_hardcoded(self) -> None:
        """Derive escaped templates, alternations and literal fallbacks from IDs.

        @verifies TW-LLR-055
        """
        self.assertEqual(derive_id_pattern(["ACME-SRS-001", "ACME-SRS-002"]), r"ACME-SRS-\d+")
        # Template-based (trailing digit run) rather than a too-narrow literal
        # common-prefix: both 0100 and 101 belong to the same ACME-HLR family.
        pattern = derive_id_pattern(["ACME-HLR-0100", "ACME-HLR-101"])
        self.assertEqual(pattern, r"ACME-HLR-\d+")
        self.assertIsNotNone(re.fullmatch(pattern, "ACME-HLR-007"))
        self.assertIsNone(re.fullmatch(pattern, "ACME-OTHER-007"))
        mixed = derive_id_pattern(["SRS_1", "ABC-22"])
        self.assertEqual(mixed, r"(?:SRS_\d+|ABC-\d+)")
        self.assertIsNotNone(re.fullmatch(mixed, "ABC-999"))
        self.assertIsNone(re.fullmatch(mixed, "SSY-LLR-001"))
        escaped = derive_id_pattern(["A.B-1", "A.B-2"])
        self.assertEqual(escaped, r"A\.B-\d+")
        self.assertIsNotNone(re.fullmatch(escaped, "A.B-9"))
        self.assertIsNone(re.fullmatch(escaped, "AxB-9"))
        literal = derive_id_pattern(["req-one"])
        self.assertEqual(literal, "req-one")


class ValidateRequirementsTests(unittest.TestCase):
    def test_valid_real_adm_snapshots(self) -> None:
        """Real legacy nine-column snapshots validate and derive their ID pattern.

        @verifies TW-LLR-054
        @verifies TW-LLR-055
        """
        files = {
            "top": (_REPO_ROOT / "examples/multi-level-adm/requirements/TOP_Snapshot.doors.csv").read_bytes(),
            "high": (_REPO_ROOT / "examples/multi-level-adm/requirements/HLR_Snapshot.doors.csv").read_bytes(),
            "low": (_REPO_ROOT / "examples/cmake-adm/requirements/LLR_Snapshot.doors.csv").read_bytes(),
            "links": (_REPO_ROOT / "examples/multi-level-adm/requirements/TRACE_LINKS.doors.csv").read_bytes(),
        }
        result = validate_requirements(files)
        self.assertEqual(result["counts"], {"top": 4, "high": 8, "low": 12, "links": 25})
        self.assertEqual(result["idPattern"], r"SSY-LLR-\d+")
        self.assertEqual(result["idPatternSource"], "derived")
        self.assertEqual(result["warnings"], [])

    def test_valid_non_ssy_acme_snapshots(self) -> None:
        """Legacy snapshots with non-SSY IDs derive a generic pattern, not SSY.

        @verifies TW-LLR-054
        @verifies TW-LLR-055
        """
        result = validate_requirements(_acme_requirement_bytes())
        self.assertEqual(result["counts"], {"top": 1, "high": 2, "low": 3, "links": 4})
        self.assertEqual(result["idPattern"], r"ACME-SRS-\d+")
        self.assertNotIn("SSY", result["idPattern"])

    def test_bytes_are_not_mutated(self) -> None:
        files = _acme_requirement_bytes()
        before = {key: bytes(value) for key, value in files.items()}
        validate_requirements(files)
        self.assertEqual(files, before)

    def test_wrong_columns_in_low_reports_row_details(self) -> None:
        """Legacy LLR validator reports row/field counts without echoing cells.

        @verifies TW-LLR-054
        """
        files = _acme_requirement_bytes()
        short_row = _acme_low_row("ACME-SRS-001", "Increment", "x", 1)[:8]
        files["low"] = render_doors_snapshot(list(SNAPSHOT_HEADER), [short_row])
        with self.assertRaises(IngestionError) as ctx:
            validate_requirements(files)
        err = ctx.exception
        self.assertEqual(err.code, "INVALID_LOW_CSV")
        self.assertEqual(err.category, "invalid-requirements")
        self.assertEqual(err.details["role"], "low")
        self.assertEqual(err.details["row"], 2)
        self.assertEqual(err.details["expected"], 9)
        self.assertEqual(err.details["actual"], 8)
        self.assertIn("9", err.message)
        # No raw CSV cell content should be echoed into message or details.
        self.assertNotIn("Increment", err.message)
        self.assertNotIn("Increment", json.dumps(err.details))

    def test_wrong_header_columns_in_low(self) -> None:
        files = _acme_requirement_bytes()
        bad_header = b"ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status\r\n"
        body = _acme_requirement_bytes()["low"][len(_BOM):].split(b"\r\n", 1)[1]
        files["low"] = _BOM + bad_header + body
        with self.assertRaises(IngestionError) as ctx:
            validate_requirements(files)
        err = ctx.exception
        self.assertEqual(err.code, "INVALID_LOW_CSV")
        self.assertEqual(err.details["row"], 1)
        self.assertEqual(err.details["column"], "header")
        self.assertEqual(err.details["expected"], 9)
        self.assertEqual(err.details["actual"], 8)

    def test_low_without_bom_or_with_wrong_field_count(self) -> None:
        """Legacy LLR snapshots require the BOM and canonical nine-column header.

        @verifies TW-LLR-054
        """
        files = _acme_requirement_bytes()
        files["low"] = files["low"][len(_BOM):]
        with self.assertRaises(IngestionError) as ctx:
            validate_requirements(files)
        self.assertEqual(ctx.exception.code, "INVALID_LOW_CSV")
        self.assertEqual(ctx.exception.details["row"], 1)
        self.assertEqual(ctx.exception.details["column"], "header")

    def test_duplicate_id_within_low(self) -> None:
        """Duplicate LLR IDs are rejected with role, row and firstRow details.

        @verifies TW-LLR-052
        @verifies TW-LLR-054
        """
        files = _acme_requirement_bytes()
        rows = [
            _acme_low_row("ACME-SRS-001", "A", "A text", 1),
            _acme_low_row("ACME-SRS-001", "B", "B text", 2),
        ]
        files["low"] = render_doors_snapshot(list(SNAPSHOT_HEADER), rows)
        with self.assertRaises(IngestionError) as ctx:
            validate_requirements(files)
        err = ctx.exception
        self.assertEqual(err.code, "DUPLICATE_REQUIREMENT_ID")
        self.assertEqual(err.details["role"], "low")
        self.assertEqual(err.details["row"], 3)
        self.assertEqual(err.details["firstRow"], 2)
        self.assertEqual(err.details["column"], "ID")

    def test_cross_layer_id_collision_is_rejected(self) -> None:
        """An ID reused across TOP/HLR/LLR reports firstRole and firstRow.

        @verifies TW-LLR-052
        """
        files = _acme_requirement_bytes()
        # Make the TOP snapshot reuse an ID that the LOW snapshot already owns.
        top_row = ["ACME-SRS-001", "Collision", "Same ID as low requirement.", "/Acme/Top", "1.0", "10", "T-1", "Draft", "1700000000"]
        files["top"] = render_doors_snapshot(list(SNAPSHOT_HEADER), [top_row])
        with self.assertRaises(IngestionError) as ctx:
            validate_requirements(files)
        err = ctx.exception
        self.assertEqual(err.code, "DUPLICATE_REQUIREMENT_ID")
        self.assertEqual(err.details["role"], "top")
        self.assertEqual(err.details["row"], 2)
        self.assertEqual(err.details["firstRole"], "low")
        self.assertEqual(err.details["firstRow"], 2)

    def test_links_missing_required_column(self) -> None:
        """Legacy trace links require SourceID, TargetID and Relation columns.

        @verifies TW-LLR-054
        """
        files = _acme_requirement_bytes()
        files["links"] = _BOM + b"LinkID,SourceID,TargetID,Status\r\nLNK-1,ACME-TOP-001,ACME-HLR-001,active\r\n"
        with self.assertRaises(IngestionError) as ctx:
            validate_requirements(files)
        err = ctx.exception
        self.assertEqual(err.code, "INVALID_LINKS_CSV")
        self.assertEqual(err.details["role"], "links")
        self.assertEqual(err.details["row"], 1)
        self.assertEqual(err.details["column"], "Relation")
        self.assertEqual(err.details["missingColumns"], ["Relation"])

    def test_strict_top_snapshot_rejects_bad_values(self) -> None:
        """Strict legacy TOP snapshots reject non-conforming value rules.

        @verifies TW-LLR-054
        """
        files = _acme_requirement_bytes()
        bad = ["ACME-TOP-001", "Title", "Text", "RelativeModule", "1.0", "10", "T-1", "Draft", "1700000000"]
        files["top"] = render_doors_snapshot(list(SNAPSHOT_HEADER), [bad])
        with self.assertRaises(IngestionError) as ctx:
            validate_requirements(files)
        err = ctx.exception
        self.assertEqual(err.code, "INVALID_TOP_CSV")
        self.assertEqual(err.details["role"], "top")
        self.assertEqual(err.details["row"], 2)

    def test_omitted_role_is_optional_and_wrong_value_type(self) -> None:
        files = _acme_requirement_bytes()
        del files["links"]
        result = validate_requirements(files)
        self.assertEqual(result["counts"]["links"], 0)
        self.assertGreater(result["counts"]["low"], 0)
        files = _acme_requirement_bytes()
        files["top"] = "not-bytes"  # type: ignore[assignment]
        with self.assertRaises(IngestionError) as ctx:
            validate_requirements(files)
        self.assertEqual(ctx.exception.code, "INVALID_REQUIREMENTS_INPUT")
        self.assertEqual(ctx.exception.details["role"], "top")


class ScanSourceTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("cmake"), "cmake is required for real configure tests")
    def test_real_adm_core_scan_matches_tracked_fixture(self) -> None:
        before = set(Path(tempfile.gettempdir()).glob("tw-ingest-scan-*"))
        scan = scan_source(
            _REPO_ROOT / "examples/cmake-adm", preset="adm-core", generated_at="2026-11-18T00:00:00Z"
        )
        after = set(Path(tempfile.gettempdir()).glob("tw-ingest-scan-*"))
        self.assertEqual(after, before, "temporary CMake build directory must be cleaned up")
        tracked = json.loads((_REPO_ROOT / "project_import/build/demo/scan-adm-core.json").read_text(encoding="utf-8"))
        self.assertEqual(scan["schemaVersion"], "traceweave.project-scan/v1")
        self.assertEqual(scan["summary"], tracked["summary"])
        self.assertEqual(scan["project"]["sourceDir"], ".")
        self.assertEqual(scan["cmake"]["preset"], "adm-core")
        included = sorted(item["file"] for item in scan["sources"] if item["included"])
        self.assertEqual(len(included), 9)
        self.assertIn("src/adm_input.c", included)
        self.assertIn("include/adm.h", included)
        self.assertNotIn("src/adm_ext_diag.c", included)
        self.assertNotIn("tests/adm_cmake_smoke_test.c", included)
        rendered = json.dumps(scan)
        self.assertNotIn("/Users/", rendered)
        self.assertNotIn(str(_REPO_ROOT), rendered)

    @unittest.skipUnless(shutil.which("cmake"), "cmake is required for real configure tests")
    def test_scan_errors_are_mapped_to_ingestion_error(self) -> None:
        with self.assertRaises(IngestionError) as ctx:
            scan_source(_REPO_ROOT / "examples/does-not-exist")
        self.assertEqual(ctx.exception.code, "SOURCE_NOT_FOUND")
        self.assertEqual(ctx.exception.category, "invalid-source")

        with self.assertRaises(IngestionError) as ctx:
            scan_source(_REPO_ROOT / "examples/cmake-adm", preset="no-such-preset")
        self.assertEqual(ctx.exception.code, "PRESET_NOT_FOUND")
        self.assertEqual(ctx.exception.category, "cmake-configure")

        with tempfile.TemporaryDirectory(prefix="tw-test-cmake-fail-") as tmp:
            project = Path(tmp)
            (project / "CMakeLists.txt").write_text(
                "cmake_minimum_required(VERSION 3.16)\nproject(broken NONE)\nmessage(FATAL_ERROR \"intentional ingestion test failure\")\n",
                encoding="utf-8",
            )
            before = set(Path(tempfile.gettempdir()).glob("tw-ingest-scan-*"))
            with self.assertRaises(IngestionError) as ctx:
                scan_source(project)
            err = ctx.exception
            self.assertEqual(err.code, "CONFIGURE_FAILED")
            self.assertEqual(err.category, "cmake-configure")
            self.assertNotEqual(err.details.get("exitCode"), 0)
            self.assertIn("intentional ingestion test failure", err.details.get("stderrTail", ""))
            self.assertEqual(set(Path(tempfile.gettempdir()).glob("tw-ingest-scan-*")), before)

    @unittest.skipUnless(shutil.which("cmake"), "cmake is required for real configure tests")
    def test_scan_timeout_is_bounded_and_mapped(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tw-test-cmake-slow-") as tmp:
            project = Path(tmp)
            (project / "CMakeLists.txt").write_text(
                "cmake_minimum_required(VERSION 3.16)\nproject(slow NONE)\nexecute_process(COMMAND \"${CMAKE_COMMAND}\" -E sleep 3)\n",
                encoding="utf-8",
            )
            started = time.monotonic()
            with self.assertRaises(IngestionError) as ctx:
                scan_source(project, timeout=0.4)
            elapsed = time.monotonic() - started
            self.assertEqual(ctx.exception.code, "CONFIGURE_TIMEOUT")
            self.assertEqual(ctx.exception.category, "timeout")
            self.assertLess(elapsed, 2.5)
            before = set(Path(tempfile.gettempdir()).glob("tw-ingest-scan-*"))
            self.assertEqual(len(before), 0)


class BuildEvidenceBundleAdmTests(unittest.TestCase):
    """The real ADM examples: cmake-adm low LLR + multi-level TOP/HLR/links."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.root = _REPO_ROOT
        cls.scan = json.loads((cls.root / "project_import/build/demo/scan-adm-core.json").read_text(encoding="utf-8"))
        cls.requirement_files = {
            "top": cls.root / "examples/multi-level-adm/requirements/TOP_Snapshot.doors.csv",
            "high": cls.root / "examples/multi-level-adm/requirements/HLR_Snapshot.doors.csv",
            "low": cls.root / "examples/cmake-adm/requirements/LLR_Snapshot.doors.csv",
            "links": cls.root / "examples/multi-level-adm/requirements/TRACE_LINKS.doors.csv",
        }
        cls._tmp = tempfile.TemporaryDirectory(prefix="tw-test-adm-")
        cls.out = Path(cls._tmp.name) / "bundle"
        cls.summary = build_evidence_bundle(
            source_dir=cls.root / "examples/cmake-adm",
            scan=cls.scan,
            requirement_files=cls.requirement_files,
            out_dir=cls.out,
            project_name="ADM Air Data Monitor — imported snapshot",
            baseline="ADM-IMPORT-1.0",
            generated_at="2026-11-18T00:00:00Z",
        )
        cls.base = json.loads((cls.out / BASE_FILENAME).read_text(encoding="utf-8"))
        cls.extended = json.loads((cls.out / EXTENDED_FILENAME).read_text(encoding="utf-8"))
        cls.overlay = json.loads((cls.out / OVERLAY_FILENAME).read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_summary_matches_real_model_statistics(self) -> None:
        """Build summary passes through project name, baseline, time and pattern.

        @verifies TW-LLR-060
        """
        self.assertEqual(
            {key: self.summary[key] for key in ("requirements", "covered", "gaps", "coveragePct", "validLocations", "orphanReferences", "totalAnnotations", "issues")},
            {
                "requirements": 12,
                "covered": 10,
                "gaps": 2,
                "coveragePct": 83.3,
                "validLocations": 14,
                "orphanReferences": 1,
                "totalAnnotations": 15,
                "issues": 1,
            },
        )
        self.assertEqual(
            self.summary["levels"],
            {"top": 4, "high": 8, "low": 12, "links": 25, "traceGaps": 1, "issues": 0},
        )
        self.assertEqual(
            self.summary["files"],
            {"base": "trace-model.json", "extended": "trace-model.extended.json", "hierarchy": "hierarchy-overlay.json"},
        )
        self.assertEqual(self.summary["projectName"], "ADM Air Data Monitor — imported snapshot")
        self.assertEqual(self.summary["baseline"], "ADM-IMPORT-1.0")
        self.assertEqual(self.summary["generatedAt"], "2026-11-18T00:00:00Z")
        self.assertEqual(self.summary["idPattern"], r"SSY-LLR-\d+")
        self.assertFalse(self.summary["demo"])
        # Summary numbers are read from the real produced model, not invented.
        for key in ("requirements", "covered", "gaps", "coveragePct", "validLocations", "orphanReferences", "totalAnnotations", "issues"):
            self.assertEqual(self.summary[key], self.base["stats"][key])
        hstats = self.overlay["stats"]
        for key in ("top", "high", "low", "links", "traceGaps", "issues"):
            self.assertEqual(self.summary["levels"][key], hstats[key])

    def test_outputs_files_and_no_demo_or_absolute_paths(self) -> None:
        """Published output is exactly the three model files with no temp paths.

        @verifies TW-LLR-059
        """
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), sorted([BASE_FILENAME, EXTENDED_FILENAME, OVERLAY_FILENAME]))
        self.assertIs(self.base["demo"], False)
        self.assertIs(self.extended["demo"], False)
        self.assertTrue(self.base["project"]["name"] == "ADM Air Data Monitor — imported snapshot")
        self.assertEqual(self.base["project"]["baseline"], "ADM-IMPORT-1.0")
        self.assertEqual(self.overlay["sources"]["baseModel"]["file"], BASE_FILENAME)
        self.assertEqual(self.overlay["sources"]["top"]["file"], "requirements/TOP.doors.csv")
        self.assertEqual(self.overlay["sources"]["high"]["file"], "requirements/HLR.doors.csv")
        self.assertEqual(self.overlay["sources"]["links"]["file"], "requirements/TRACE_LINKS.doors.csv")
        for name in (BASE_FILENAME, EXTENDED_FILENAME, OVERLAY_FILENAME):
            text = (self.out / name).read_text(encoding="utf-8")
            self.assertNotIn("/Users/", text)
            self.assertNotIn(str(self.root), text)
            self.assertNotIn("tw-ingest-build-", text)
        self.assertNotIn("tw-ingest-build-", json.dumps(self.summary, ensure_ascii=False))

    def test_extended_is_verified_base_plus_overlay(self) -> None:
        self.assertEqual(self.overlay, self.extended["hierarchy"])
        stripped = {key: value for key, value in self.extended.items() if key != "hierarchy"}
        self.assertEqual(stripped, self.base)
        self.assertEqual(verify_engine_model(self.base), [])
        self.assertEqual(verify_hierarchy_model(self.extended, base=self.base), [])
        self.assertEqual(len(self.base["requirements"]), 12)
        self.assertTrue(all(req["id"].startswith("SSY-LLR-") for req in self.base["requirements"]))
        self.assertEqual(len(self.extended["hierarchy"]["requirements"]), 24)
        # Base still carries the real code locations, gaps and orphan references.
        self.assertEqual(len(self.base["codeLocations"]), 15)
        self.assertEqual([gap["requirementId"] for gap in self.base["gaps"]], ["SSY-LLR-008", "SSY-LLR-009"])
        self.assertEqual([o["requirementId"] for o in self.base["orphans"]], ["SSY-LLR-099"])
        self.assertEqual(len(self.extended["hierarchy"]["links"]), 25)
        self.assertEqual([g["requirementId"] for g in self.extended["hierarchy"]["traceGaps"]], ["SSY-HLR-008"])

    def test_overlay_matches_tracked_final_hierarchy_statistics(self) -> None:
        tracked = json.loads((self.root / "hierarchy/build/demo/trace-model.extended.json").read_text(encoding="utf-8"))
        self.assertEqual(self.overlay["stats"], tracked["hierarchy"]["stats"])
        self.assertEqual(self.extended["hierarchy"]["stats"], tracked["hierarchy"]["stats"])
        self.assertEqual([r["id"] for r in self.overlay["requirements"]], [r["id"] for r in tracked["hierarchy"]["requirements"]])
        self.assertEqual(self.overlay["traceGaps"], tracked["hierarchy"]["traceGaps"])
        tracked_base = json.loads((self.root / "engine/build/demo/trace-model.json").read_text(encoding="utf-8"))
        self.assertEqual(self.base["stats"], tracked_base["stats"])
        self.assertEqual(self.overlay["stats"], {
            "top": 4, "high": 8, "low": 12, "requirements": 24, "links": 25,
            "topToHigh": 10, "highToLow": 15, "rawLinkRows": 25, "unresolvedLinks": 0,
            "traceGaps": 1, "issues": 0, "reversedLinks": 2,
            "multiUpstreamRequirements": 5, "multiDownstreamRequirements": 10,
        })

    def test_existing_nonempty_out_dir_is_never_overwritten(self) -> None:
        """A non-empty output directory is refused without touching its files.

        @verifies TW-LLR-059
        """
        with tempfile.TemporaryDirectory(prefix="tw-test-existing-") as tmp:
            out = Path(tmp) / "bundle"
            out.mkdir()
            sentinel = out / BASE_FILENAME
            sentinel.write_text("OLD OUTPUT", encoding="utf-8")
            with self.assertRaises(IngestionError) as ctx:
                build_evidence_bundle(
                    source_dir=self.root / "examples/cmake-adm",
                    scan=self.scan,
                    requirement_files=self.requirement_files,
                    out_dir=out,
                    project_name="Should Not Publish",
                )
            self.assertEqual(ctx.exception.code, "OUTPUT_EXISTS")
            self.assertEqual(ctx.exception.category, "output")
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "OLD OUTPUT")
            self.assertEqual([p.name for p in out.iterdir()], [BASE_FILENAME])


class BuildEvidenceBundleAcmeTests(unittest.TestCase):
    """Non-SSY IDs and a second real CMake project prove nothing is hardcoded."""

    @unittest.skipUnless(shutil.which("cmake"), "cmake is required for real configure tests")
    def test_acme_project_end_to_end_from_live_scan(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tw-test-acme-") as tmp:
            root = Path(tmp)
            src = root / "source"
            src.mkdir()
            _write_acme_project(src)
            req_paths = _write_requirements(root / "immutable-requirements", _acme_requirement_bytes())
            scan = scan_source(src, generated_at="2026-06-01T00:00:00Z")
            self.assertEqual(scan["schemaVersion"], "traceweave.project-scan/v1")
            self.assertEqual(scan["project"]["sourceDir"], ".")
            self.assertIsNone(scan["cmake"]["preset"])
            included = sorted(item["file"] for item in scan["sources"] if item["included"])
            self.assertEqual(included, ["include/acme.h", "src/engine.c"])
            excluded = sorted(item["file"] for item in scan["sources"] if not item["included"])
            self.assertEqual(excluded, ["tests/test_acme.c"])
            self.assertEqual([item["scope"] for item in scan["sources"] if item["file"] == "tests/test_acme.c"], ["test"])
            self.assertNotIn(str(src), json.dumps(scan))
            self.assertNotIn("/Users/", json.dumps(scan))

            out = root / "bundle"
            out.mkdir()  # backend may hand us an existing empty directory
            summary = build_evidence_bundle(
                source_dir=src,
                scan=scan,
                requirement_files=req_paths,
                out_dir=out,
                project_name="ACME Flight Controller",
                baseline="ACME-B1",
                generated_at="2026-06-01T00:00:00Z",
            )
            self.assertEqual(
                {k: summary[k] for k in ("requirements", "covered", "gaps", "coveragePct", "validLocations", "orphanReferences", "totalAnnotations", "issues")},
                {"requirements": 3, "covered": 1, "gaps": 2, "coveragePct": 33.3, "validLocations": 1, "orphanReferences": 1, "totalAnnotations": 2, "issues": 1},
            )
            self.assertEqual(
                summary["levels"],
                {"top": 1, "high": 2, "low": 3, "links": 4, "traceGaps": 1, "issues": 0},
            )
            self.assertEqual(summary["idPattern"], r"ACME-SRS-\d+")
            self.assertEqual(summary["projectName"], "ACME Flight Controller")
            self.assertEqual(summary["baseline"], "ACME-B1")
            self.assertFalse(summary["demo"])

            base = json.loads((out / BASE_FILENAME).read_text(encoding="utf-8"))
            extended = json.loads((out / EXTENDED_FILENAME).read_text(encoding="utf-8"))
            overlay = json.loads((out / OVERLAY_FILENAME).read_text(encoding="utf-8"))
            self.assertIs(base["demo"], False)
            self.assertEqual(base["project"]["name"], "ACME Flight Controller")
            self.assertEqual(base["project"]["baseline"], "ACME-B1")
            self.assertEqual([req["id"] for req in base["requirements"]], ["ACME-SRS-001", "ACME-SRS-002", "ACME-SRS-003"])
            self.assertEqual([loc["requirementId"] for loc in base["codeLocations"]], ["ACME-SRS-001", "ACME-SRS-999"])
            self.assertEqual([loc["status"] for loc in base["codeLocations"]], ["linked", "orphan"])
            self.assertEqual(base["codeLocations"][0]["symbol"], "acme_next")
            self.assertEqual([gap["requirementId"] for gap in base["gaps"]], ["ACME-SRS-002", "ACME-SRS-003"])
            self.assertEqual([o["requirementId"] for o in base["orphans"]], ["ACME-SRS-999"])
            # Excluded tests/test_acme.c must NOT have been staged: otherwise
            # ACME-SRS-002 would become covered and validLocations would be 2.
            self.assertNotIn("tests/test_acme.c", base["codeContents"])
            self.assertIn("src/engine.c", base["codeContents"])
            self.assertEqual(overlay, extended["hierarchy"])
            self.assertEqual(verify_engine_model(base), [])
            self.assertEqual(verify_hierarchy_model(extended, base=base), [])
            self.assertEqual(
                [req["id"] for req in overlay["requirements"]],
                ["ACME-TOP-001", "ACME-HLR-001", "ACME-HLR-002", "ACME-SRS-001", "ACME-SRS-002", "ACME-SRS-003"],
            )
            self.assertEqual([gap["requirementId"] for gap in overlay["traceGaps"]], ["ACME-SRS-003"])
            self.assertEqual([link["downstreamId"] for link in overlay["links"] if link["downstreamLevel"] == "LLR"], ["ACME-SRS-001", "ACME-SRS-002"])
            for name in (BASE_FILENAME, EXTENDED_FILENAME, OVERLAY_FILENAME):
                text = (out / name).read_text(encoding="utf-8")
                self.assertNotIn("SSY", text)
                self.assertNotIn("/Users/", text)
                self.assertNotIn(str(root), text)
                self.assertNotIn("tw-ingest-build-", text)

    @unittest.skipUnless(shutil.which("cmake"), "cmake is required for real configure tests")
    def test_explicit_id_pattern_is_honored_and_mismatch_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tw-test-pattern-") as tmp:
            root = Path(tmp)
            src = root / "source"
            src.mkdir()
            _write_acme_project(src)
            req_paths = _write_requirements(root / "req", _acme_requirement_bytes())
            scan = scan_source(src, generated_at="2026-06-01T00:00:00Z")
            out = root / "bundle"
            summary = build_evidence_bundle(
                source_dir=src, scan=scan, requirement_files=req_paths, out_dir=out,
                project_name="ACME Override", id_pattern=r"ACME-(?:SRS)-\d+",
                generated_at="2026-06-01T00:00:00Z",
            )
            self.assertEqual(summary["idPattern"], r"ACME-(?:SRS)-\d+")
            self.assertEqual(summary["covered"], 1)

            out2 = root / "bundle-bad"
            with self.assertRaises(IngestionError) as ctx:
                build_evidence_bundle(
                    source_dir=src, scan=scan, requirement_files=req_paths, out_dir=out2,
                    project_name="ACME Bad Pattern", id_pattern=r"SSY-LLR-\d+",
                )
            self.assertEqual(ctx.exception.code, "INVALID_ID_PATTERN")
            self.assertEqual(ctx.exception.category, "invalid-requirements")
            self.assertEqual(ctx.exception.details["row"], 2)
            self.assertFalse(out2.exists())
            with self.assertRaises(IngestionError) as ctx:
                build_evidence_bundle(
                    source_dir=src, scan=scan, requirement_files=req_paths, out_dir=root / "bundle-regex",
                    project_name="ACME Bad Regex", id_pattern=r"ACME-(unclosed",
                )
            self.assertEqual(ctx.exception.code, "INVALID_ID_PATTERN")


class FailureIsolationTests(unittest.TestCase):
    """Every failure path must raise IngestionError and leave no partial output."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.root = _REPO_ROOT
        cls.scan = json.loads((cls.root / "project_import/build/demo/scan-adm-core.json").read_text(encoding="utf-8"))
        cls.real_reqs = {
            "top": cls.root / "examples/multi-level-adm/requirements/TOP_Snapshot.doors.csv",
            "high": cls.root / "examples/multi-level-adm/requirements/HLR_Snapshot.doors.csv",
            "low": cls.root / "examples/cmake-adm/requirements/LLR_Snapshot.doors.csv",
            "links": cls.root / "examples/multi-level-adm/requirements/TRACE_LINKS.doors.csv",
        }

    def _call(self, tmp: Path, *, scan=None, requirement_files=None, source_dir=None, out=None, **kwargs):
        tmp.mkdir(parents=True, exist_ok=True)
        out_path = out if out is not None else tmp / "bundle"
        kwargs.setdefault("generated_at", "2026-11-18T00:00:00Z")
        return build_evidence_bundle(
            source_dir=source_dir if source_dir is not None else self.root / "examples/cmake-adm",
            scan=scan if scan is not None else self.scan,
            requirement_files=requirement_files if requirement_files is not None else self.real_reqs,
            out_dir=out_path,
            project_name="ADM Failure Test",
            **kwargs,
        )

    def _assert_no_output(self, tmp: Path, err: IngestionError, expected_code: str) -> None:
        self.assertEqual(err.code, expected_code)
        self.assertIsInstance(err.message, str)
        self.assertTrue(err.message)
        self.assertFalse((tmp / "bundle").exists())
        self.assertEqual(list(tmp.glob(".bundle.*")), [], "no sibling publish staging should remain")

    def test_nonexistent_source(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tw-test-neg-") as tmp:
            with self.assertRaises(IngestionError) as ctx:
                self._call(Path(tmp), source_dir=Path(tmp) / "no-such-source")
            self._assert_no_output(Path(tmp), ctx.exception, "SOURCE_NOT_FOUND")

    def test_generated_included_source_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tw-test-neg-") as tmp:
            bad = copy.deepcopy(self.scan)
            entry = next(item for item in bad["sources"] if item["included"])
            entry["generated"] = True
            with self.assertRaises(IngestionError) as ctx:
                self._call(Path(tmp), scan=bad)
            self._assert_no_output(Path(tmp), ctx.exception, "INCLUDED_SOURCE_GENERATED")

    def test_scope_test_marked_included_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tw-test-neg-") as tmp:
            bad = copy.deepcopy(self.scan)
            entry = next(item for item in bad["sources"] if item["included"])
            entry["scope"] = "test"
            entry["reason"] = "excluded:test-target"
            with self.assertRaises(IngestionError) as ctx:
                self._call(Path(tmp), scan=bad)
            self._assert_no_output(Path(tmp), ctx.exception, "INCLUDED_SOURCE_SCOPE")

    def test_path_escape_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tw-test-neg-") as tmp:
            bad = copy.deepcopy(self.scan)
            entry = next(item for item in bad["sources"] if item["included"])
            entry["file"] = "../escape.c"
            with self.assertRaises(IngestionError) as ctx:
                self._call(Path(tmp), scan=bad)
            self._assert_no_output(Path(tmp), ctx.exception, "INCLUDED_SOURCE_UNSAFE_PATH")

            bad2 = copy.deepcopy(self.scan)
            entry2 = next(item for item in bad2["sources"] if item["included"])
            entry2["file"] = "/etc/passwd"
            with self.assertRaises(IngestionError) as ctx:
                self._call(Path(tmp), scan=bad2)
            self._assert_no_output(Path(tmp), ctx.exception, "INCLUDED_SOURCE_UNSAFE_PATH")

    def test_unsupported_scan_schema(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tw-test-neg-") as tmp:
            bad = copy.deepcopy(self.scan)
            bad["schemaVersion"] = "traceweave.project-scan/v0"
            with self.assertRaises(IngestionError) as ctx:
                self._call(Path(tmp), scan=bad)
            self._assert_no_output(Path(tmp), ctx.exception, "SCAN_UNSUPPORTED_SCHEMA")

    def test_missing_requirement_file(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tw-test-neg-") as tmp:
            reqs = dict(self.real_reqs)
            reqs["high"] = Path(tmp) / "missing-high.csv"
            with self.assertRaises(IngestionError) as ctx:
                self._call(Path(tmp), requirement_files=reqs)
            err = ctx.exception
            self._assert_no_output(Path(tmp), err, "REQUIREMENT_FILE_NOT_FOUND")
            self.assertEqual(err.details["role"], "high")

    def test_malformed_requirement_csv_is_rejected_before_build(self) -> None:
        """Malformed legacy LLR bytes are rejected before any build staging.

        @verifies TW-LLR-054
        """
        with tempfile.TemporaryDirectory(prefix="tw-test-neg-") as tmp:
            reqs = dict(self.real_reqs)
            bad_low = Path(tmp) / "bad-low.doors.csv"
            bad_low.write_bytes(_BOM + b"ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status\r\n1,2,3\r\n")
            reqs["low"] = bad_low
            with self.assertRaises(IngestionError) as ctx:
                self._call(Path(tmp), requirement_files=reqs)
            err = ctx.exception
            self._assert_no_output(Path(tmp), err, "INVALID_LOW_CSV")
            self.assertEqual(err.details["row"], 1)
            self.assertEqual(err.details["column"], "header")

    def test_engine_timeout_leaves_no_output_or_temp_stage(self) -> None:
        """Engine CLI timeout raises a stable IngestionError and cleans staging.

        @verifies TW-LLR-058
        """
        before = set(Path(tempfile.gettempdir()).glob("tw-ingest-build-*"))
        with tempfile.TemporaryDirectory(prefix="tw-test-neg-") as tmp:
            with self.assertRaises(IngestionError) as ctx:
                self._call(Path(tmp), engine_timeout=0.000001)
            self._assert_no_output(Path(tmp), ctx.exception, "ENGINE_TIMEOUT")
            self.assertEqual(ctx.exception.category, "timeout")
        after = set(Path(tempfile.gettempdir()).glob("tw-ingest-build-*"))
        self.assertEqual(after, before)

    def test_invalid_generated_at_and_project_name(self) -> None:
        """Invalid generatedAt or blank project name fail before producing output.

        @verifies TW-LLR-060
        """
        with tempfile.TemporaryDirectory(prefix="tw-test-neg-") as tmp:
            with self.assertRaises(IngestionError) as ctx:
                self._call(Path(tmp), generated_at="not-a-timestamp")
            self._assert_no_output(Path(tmp), ctx.exception, "INVALID_GENERATED_AT")
            with self.assertRaises(IngestionError) as ctx:
                build_evidence_bundle(
                    source_dir=self.root / "examples/cmake-adm", scan=self.scan, requirement_files=self.real_reqs,
                    out_dir=Path(tmp) / "bundle", project_name="   ",
                )
            self._assert_no_output(Path(tmp), ctx.exception, "INVALID_PROJECT_NAME")


if __name__ == "__main__":
    unittest.main(verbosity=2)
