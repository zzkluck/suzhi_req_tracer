"""Pure stdlib contract tests for ingestion requirements TW-LLR-051..060.

These tests avoid real CMake configuration and exercise the simplified CSV
parser/validator, canonical snapshot rendering, ID-pattern derivation, CLI
subprocess wrapper, atomic directory publishing and build parameter contract.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_HERE = Path(__file__).resolve()
_PLATFORM_DIR = _HERE.parents[2]
_REPO_ROOT = _HERE.parents[3]
if str(_PLATFORM_DIR) not in sys.path:
    sys.path.insert(0, str(_PLATFORM_DIR))

from traceweave_platform.ingestion import (  # noqa: E402
    IngestionError,
    build_evidence_bundle,
    derive_id_pattern,
    normalize_requirement_inputs,
    validate_requirements,
)
from traceweave_platform.ingestion import build as ingestion_build  # noqa: E402
from traceweave_platform.ingestion.build import (  # noqa: E402
    BASE_FILENAME,
    DEFAULT_BASELINE,
    DEFAULT_ENGINE_TIMEOUT,
    DEFAULT_HIERARCHY_TIMEOUT,
    EXTENDED_FILENAME,
    OUTPUT_FILENAMES,
    OVERLAY_FILENAME,
    _check_generated_at,
    _publish_directory,
    _resolve_id_pattern,
    _run_cli,
    _tail,
)
from traceweave_platform.ingestion.requirements import _derive_with_warnings  # noqa: E402
from traceweave_platform.ingestion.simplified import (  # noqa: E402
    BOM,
    SNAPSHOT_HEADER,
    _canonical_snapshot,
    _decode_simplified,
    canonical_empty_files,
)


class SimplifiedContractTests(unittest.TestCase):
    def test_decode_accepts_rfc4180_bom_optional_case_insensitive_headers_and_blank_rows(self) -> None:
        """Decode BOM/CRLF/LF, reordered mixed-case headers, quoted cells and blank rows.

        @verifies TW-LLR-051
        """
        raw = BOM + (
            'Content, ID , Notes\r\n'
            '\r\n'
            '"  First, with comma  ",REQ-001,ignored\r\n'
            '"quote ""x"" and\r\nsecond line",REQ-002,note\r\n'
            '   \r\n'
        ).encode("utf-8")
        self.assertEqual(
            _decode_simplified(raw, "low"),
            [
                ("REQ-001", "First, with comma", 3),
                ("REQ-002", 'quote "x" and\r\nsecond line', 4),
            ],
        )
        # LF-only and lowercase headers without BOM are equally valid.
        self.assertEqual(_decode_simplified(b"id,content\nREQ-9,hello\n", "low"), [("REQ-9", "hello", 2)])

    def test_decode_reports_stable_errors_with_row_column_and_no_cell_echo(self) -> None:
        """Reject empty/control/duplicate/malformed rows with stable role, row and column.

        @verifies TW-LLR-052
        """
        # Trimmed empty ID and Content cells.
        for raw, expected_row, expected_column in (
            (b"ID,Content\r\n  ,SECRET-CONTENT\r\n", 2, "ID"),
            (b"ID,Content\r\nREQ-1,   \r\n", 2, "Content"),
            (b"ID,Content\r\nREQ-1\r\n", 2, "Content"),
            (b"ID,Content\r\nREQ-1\x01,text\r\n", 2, "ID"),
            (b"ID,Content\r\nREQ-1\x7f,text\r\n", 2, "ID"),
        ):
            with self.subTest(raw=raw):
                with self.assertRaises(IngestionError) as caught:
                    validate_requirements({"low": raw})
                err = caught.exception
                self.assertEqual(err.code, "INVALID_SIMPLIFIED_CSV")
                self.assertEqual(err.details["row"], expected_row)
                self.assertEqual(err.details["column"], expected_column)
                self.assertEqual(err.details["role"], "low")
                self.assertNotIn("SECRET-CONTENT", err.message)
                self.assertNotIn("SECRET-CONTENT", json.dumps(err.details))
                self.assertNotIn("text", err.message)

        # Same-role duplicates include role/row/firstRow; message avoids echoing cells.
        duplicate = b"ID,Content\r\nREQ-1,alpha\r\nREQ-1,beta\r\n"
        with self.assertRaises(IngestionError) as caught:
            validate_requirements({"low": duplicate})
        err = caught.exception
        self.assertEqual(err.code, "DUPLICATE_REQUIREMENT_ID")
        self.assertEqual((err.details["role"], err.details["row"], err.details["firstRow"]), ("low", 3, 2))
        self.assertEqual(err.details["column"], "ID")
        self.assertNotIn("alpha", err.message)
        self.assertNotIn("beta", err.message)

        # Invalid UTF-8, NUL and malformed CSV carry row/column metadata.
        for raw, expected_row, expected_column, fragment in (
            (b"ID,Content\r\nREQ-1,\xff\r\n", 1, "header", "invalid UTF-8"),
            (b"ID,Content\r\nREQ-1,ok\x00bad\r\n", 2, "raw", "NUL"),
            (b'ID,Content\r\nREQ-1,"unterminated\r\n', 2, "raw", "malformed CSV"),
        ):
            with self.subTest(fragment=fragment):
                with self.assertRaises(IngestionError) as caught:
                    validate_requirements({"low": raw})
                err = caught.exception
                self.assertEqual(err.code, "INVALID_SIMPLIFIED_CSV")
                self.assertEqual(err.details["row"], expected_row)
                self.assertEqual(err.details["column"], expected_column)
                self.assertIn(fragment, err.message)

        # Missing required header columns are reported with row/column/missingColumns.
        with self.assertRaises(IngestionError) as caught:
            _decode_simplified(b"ID,Notes\r\nREQ-1,x\r\n", "low")
        err = caught.exception
        self.assertEqual(err.code, "INVALID_SIMPLIFIED_CSV")
        self.assertEqual((err.details["row"], err.details["column"]), (1, "header"))
        self.assertEqual(err.details["missingColumns"], ["Content"])

    def test_cross_layer_duplicate_ids_report_first_role_and_row(self) -> None:
        """Duplicate IDs across simplified TOP/HLR/LLR roles report the first owner.

        @verifies TW-LLR-052
        """
        def simple(*rows: str) -> bytes:
            return ("ID,Content\r\n" + "".join(rows)).encode("utf-8")

        cases = [
            ({"high": simple("DUP-1,SECRET-HIGH-CELL\r\n"), "low": simple("DUP-1,SECRET-LOW-CELL\r\n")}, "high", "low"),
            ({"top": simple("DUP-1,SECRET-TOP-CELL\r\n"), "high": simple("DUP-1,SECRET-HIGH-CELL\r\n")}, "high", "top"),
            (
                {
                    "top": simple("DUP-1,SECRET-TOP-CELL\r\n"),
                    "high": simple("DUP-1,SECRET-HIGH-CELL\r\n"),
                    "low": simple("DUP-1,SECRET-LOW-CELL\r\n"),
                },
                "top",
                "low",
            ),
        ]
        for files, expected_role, expected_first_role in cases:
            with self.subTest(role=expected_role, first=expected_first_role):
                with self.assertRaises(IngestionError) as caught:
                    validate_requirements(files)
                err = caught.exception
                self.assertEqual(err.code, "DUPLICATE_REQUIREMENT_ID")
                self.assertEqual(err.details["role"], expected_role)
                self.assertEqual(err.details["firstRole"], expected_first_role)
                self.assertEqual(err.details["row"], 2)
                self.assertEqual(err.details["firstRow"], 2)
                self.assertEqual(err.details["column"], "ID")
                for raw_cell in ("SECRET-TOP-CELL", "SECRET-HIGH-CELL", "SECRET-LOW-CELL"):
                    self.assertNotIn(raw_cell, err.message)
                    self.assertNotIn(raw_cell, json.dumps(err.details))

    def test_canonical_snapshot_maps_two_column_rows_to_nine_columns(self) -> None:
        """Normalize a simplified row to the nine-column BOM+CRLF DOORS snapshot.

        @verifies TW-LLR-053
        """
        content1 = "   \n  First real heading   \nsecond line"
        content2 = "X" * 200 + "\nrest"
        raw = (
            'ID,Content\r\nREQ-001,"' + content1 + '"\r\nREQ-002,"' + content2 + '"\r\n'
        ).encode("utf-8")
        out = normalize_requirement_inputs({"low": raw})["files"]["low"]
        self.assertTrue(out.startswith(BOM))
        self.assertTrue(out.endswith(b"\r\n"))
        # Header + two records use CRLF; embedded LF stays inside the quoted Text.
        self.assertEqual(out.count(b"\r\n"), 3)
        self.assertTrue(out[len(BOM):].startswith((','.join(SNAPSHOT_HEADER) + "\r\n").encode("utf-8")))
        rows = list(csv.reader(io.StringIO(out.decode("utf-8-sig"), newline="")))
        self.assertEqual(rows[0], list(SNAPSHOT_HEADER))
        self.assertEqual(len(rows), 3)
        self.assertEqual(
            rows[1],
            [
                "REQ-001",
                "First real heading",
                "First real heading   \nsecond line",
                "/SimplifiedImport/LOW",
                "simplified-1",
                "1",
                "SIM-LOW-000001",
                "Imported",
                "-1",
            ],
        )
        self.assertEqual(rows[2][0], "REQ-002")
        self.assertEqual(rows[2][1], "X" * 160)
        self.assertEqual(len(rows[2][1]), 160)
        self.assertEqual(rows[2][2], content2)
        self.assertEqual(rows[2][3:], ["/SimplifiedImport/LOW", "simplified-1", "2", "SIM-LOW-000002", "Imported", "-1"])
        # The role name is upper-cased in Module and Object ID for every role.
        high_rows = list(csv.reader(io.StringIO(_canonical_snapshot("high", [("HLR-1", "Only line", 2)]).decode("utf-8-sig"), newline="")))
        self.assertEqual(high_rows[1][3], "/SimplifiedImport/HIGH")
        self.assertEqual(high_rows[1][6], "SIM-HIGH-000001")

    def test_omitted_roles_use_canonical_placeholders_and_zero_counts(self) -> None:
        """Omitted roles are header-only canonical placeholders with zero counts.

        @verifies TW-LLR-056
        """
        empty = canonical_empty_files()
        expected_snapshot = BOM + (",".join(SNAPSHOT_HEADER) + "\r\n").encode("utf-8")
        for role in ("top", "high", "low"):
            self.assertEqual(empty[role], expected_snapshot)
            self.assertEqual(list(csv.reader(io.StringIO(empty[role].decode("utf-8-sig"), newline=""))), [list(SNAPSHOT_HEADER)])
        self.assertEqual(empty["links"], BOM + b"SourceID,TargetID,Relation\r\n")
        result = validate_requirements({"low": b"ID,Content\r\nREQ-1,Only low\r\n"})
        self.assertEqual(result["counts"], {"top": 0, "high": 0, "low": 1, "links": 0})
        self.assertEqual(result["idPattern"], r"REQ-\d+")
        self.assertEqual(result["idPatternSource"], "derived")
        self.assertEqual(result["warnings"], [])
        # Header-only/no-requirement snapshots never invent requirement rows.
        empty_result = validate_requirements({"low": b"ID,Content\r\n"})
        self.assertEqual(empty_result["counts"], {"top": 0, "high": 0, "low": 0, "links": 0})
        self.assertEqual(empty_result["idPattern"], "(?!)")
        self.assertEqual(empty_result["idPatternSource"], "empty")
        self.assertEqual(empty_result["warnings"], ["no-requirement-ids"])


class IdPatternContractTests(unittest.TestCase):
    def test_derive_with_warnings_reports_templates_alternation_literal_fallback_and_escapes(self) -> None:
        """Derived patterns cover every imported ID and report warning conditions.

        @verifies TW-LLR-055
        """
        pattern, warnings = _derive_with_warnings(["ABC-001", "ABC-102"])
        self.assertEqual(pattern, r"ABC-\d+")
        self.assertEqual(warnings, [])
        self.assertIsNotNone(re.fullmatch(pattern, "ABC-999"))
        self.assertIsNone(re.fullmatch(pattern, "ABC-999-extra"))

        pattern, warnings = _derive_with_warnings(["ABC-1", "XYZ-9"])
        self.assertEqual(pattern, r"(?:ABC-\d+|XYZ-\d+)")
        self.assertEqual(warnings, ["id-pattern-alternation"])
        for identifier in ("ABC-1", "ABC-0007", "XYZ-9"):
            self.assertIsNotNone(re.fullmatch(pattern, identifier))
        self.assertIsNone(re.fullmatch(pattern, "OTHER-1"))

        pattern, warnings = _derive_with_warnings(["req-one"])
        self.assertEqual(pattern, "req-one")
        self.assertEqual(warnings, ["id-pattern-literal-fallback"])
        self.assertIsNotNone(re.fullmatch(pattern, "req-one"))
        self.assertIsNone(re.fullmatch(pattern, "req-one-2"))

        # Mixed numeric and literal families keep the alternation and warn about both.
        pattern, warnings = _derive_with_warnings(["req-one", "ABC-2"])
        self.assertEqual(pattern, r"(?:req-one|ABC-\d+)")
        self.assertEqual(warnings, ["id-pattern-alternation", "id-pattern-literal-fallback"])
        self.assertEqual(derive_id_pattern(["A.B-1", "A.B-2"]), r"A\.B-\d+")
        self.assertIsNotNone(re.fullmatch(r"A\.B-\d+", "A.B-7"))
        self.assertIsNone(re.fullmatch(r"A\.B-\d+", "AxB-7"))

    def test_no_requirement_ids_returns_never_matching_pattern_and_warning(self) -> None:
        """Links-only or header-only imports derive a never-matching empty pattern.

        @verifies TW-LLR-055
        """
        for files in (
            {"links": b"SourceID,TargetID,Relation\r\nTOP-1,HLR-1,derives\r\n"},
            {"low": b"ID,Content\r\n"},
            {"top": b"ID,Content\r\n"},
        ):
            with self.subTest(files=sorted(files)):
                result = validate_requirements(files)
                self.assertEqual(result["idPattern"], "(?!)")
                self.assertEqual(result["idPatternSource"], "empty")
                self.assertEqual(result["warnings"], ["no-requirement-ids"])
                self.assertIsNone(re.fullmatch(result["idPattern"], "ANY-ID-001"))
                self.assertEqual(result["counts"]["low"], 0)

    def test_explicit_id_pattern_override_is_length_compile_and_coverage_checked(self) -> None:
        """An explicit idPattern override is length/compile checked and must cover LLR IDs.

        @verifies TW-LLR-055
        @verifies TW-LLR-060
        """
        low_raw = _canonical_snapshot(
            "low", [("REQ-001", "First requirement", 2), ("REQ-002", "Second requirement", 3)]
        )
        self.assertEqual(_resolve_id_pattern(None, low_raw, r"REQ-\d+"), r"REQ-\d+")
        self.assertEqual(_resolve_id_pattern(r"REQ-(?:\d+)", low_raw, r"REQ-\d+"), r"REQ-(?:\d+)")
        for bad in ("", 123, "R" * 513, "REQ-(unclosed", r"OTHER-\d+"):
            with self.subTest(bad=str(bad)[:20]):
                with self.assertRaises(IngestionError) as caught:
                    _resolve_id_pattern(bad, low_raw, r"REQ-\d+")
                self.assertEqual(caught.exception.code, "INVALID_ID_PATTERN")
                self.assertEqual(caught.exception.category, "invalid-requirements")
        with self.assertRaises(IngestionError) as caught:
            _resolve_id_pattern("R" * 513, low_raw, r"REQ-\d+")
        self.assertEqual(caught.exception.details, {"maxLength": 512})
        with self.assertRaises(IngestionError) as caught:
            _resolve_id_pattern(r"OTHER-\d+", low_raw, r"REQ-\d+")
        self.assertEqual(
            caught.exception.details,
            {"role": "low", "row": 2, "column": "ID", "requirementId": "REQ-001"},
        )


class BuildContractTests(unittest.TestCase):
    def test_generated_at_requires_iso_utc_and_at_most_64_characters(self) -> None:
        """generatedAt is optional, valid ISO-8601 UTC ending in Z, and <=64 chars.

        @verifies TW-LLR-060
        """
        self.assertIsNone(_check_generated_at(None))
        self.assertEqual(_check_generated_at("2026-11-18T00:00:00Z"), "2026-11-18T00:00:00Z")
        self.assertEqual(_check_generated_at("2026-11-18T00:00:00.123456Z"), "2026-11-18T00:00:00.123456Z")
        at_limit = "2026-11-18T00:00:00." + "0" * 43 + "Z"
        self.assertEqual(len(at_limit), 64)
        self.assertEqual(_check_generated_at(at_limit), at_limit)
        over_limit = "2026-11-18T00:00:00." + "0" * 44 + "Z"
        self.assertEqual(len(over_limit), 65)
        for bad in (over_limit, "2026-11-18T00:00:00+00:00", "not-a-timestamp", "2026-02-30T00:00:00Z", 123):
            with self.subTest(bad=str(bad)[:32]):
                with self.assertRaises(IngestionError) as caught:
                    _check_generated_at(bad)  # type: ignore[arg-type]
                self.assertEqual(caught.exception.code, "INVALID_GENERATED_AT")
                self.assertEqual(caught.exception.category, "invalid-input")

    def test_build_scalar_contract_fails_before_writing_or_staging(self) -> None:
        """project/baseline/generatedAt/timeout/verification inputs fail closed early.

        @verifies TW-LLR-060
        """
        self.assertEqual(DEFAULT_BASELINE, "Imported snapshot")
        with tempfile.TemporaryDirectory(prefix="tw-test-contract-") as tmp:
            out = Path(tmp) / "out"
            base = dict(
                source_dir=Path(tmp) / "unused-source",
                scan={},
                requirement_files={},
                out_dir=out,
                project_name="Contract probe",
            )
            cases = [
                ({"project_name": "   "}, "INVALID_PROJECT_NAME"),
                ({"baseline": 123}, "INVALID_BASELINE"),
                ({"generated_at": "not-a-timestamp"}, "INVALID_GENERATED_AT"),
                ({"generated_at": "2026-11-18T00:00:00." + "0" * 44 + "Z"}, "INVALID_GENERATED_AT"),
                ({"engine_timeout": 0}, "INVALID_ARGUMENT"),
                ({"hierarchy_timeout": float("nan")}, "INVALID_ARGUMENT"),
                ({"verification_run": {"schemaVersion": "bad"}}, "INVALID_VERIFICATION_RUN"),
            ]
            for override, expected_code in cases:
                with self.subTest(expected_code=expected_code, override=override):
                    kwargs = dict(base)
                    kwargs.update(override)
                    with self.assertRaises(IngestionError) as caught:
                        build_evidence_bundle(**kwargs)  # type: ignore[arg-type]
                    self.assertEqual(caught.exception.code, expected_code)
                    self.assertFalse(out.exists())
            # Unsupported scan shapes are also rejected without creating output.
            with self.assertRaises(IngestionError) as caught:
                build_evidence_bundle(**{**base, "scan": {"schemaVersion": "wrong"}})
            self.assertEqual(caught.exception.code, "SCAN_UNSUPPORTED_SCHEMA")
            self.assertFalse(out.exists())

    def test_run_cli_passes_argv_without_shell_and_returns_captured_output(self) -> None:
        """_run_cli uses an argv array, never a shell, and captures stdout/stderr.

        @verifies TW-LLR-058
        """
        self.assertEqual(DEFAULT_ENGINE_TIMEOUT, 120.0)
        self.assertEqual(DEFAULT_HIERARCHY_TIMEOUT, 120.0)
        script = (
            "import json, sys; "
            "print(json.dumps(sys.argv[1:])); "
            "print('probe-warning', file=sys.stderr)"
        )
        literal = "a b & echo INJECTED > injected.txt"
        with tempfile.TemporaryDirectory(prefix="tw-test-cli-") as tmp:
            completed = _run_cli(
                [sys.executable, "-c", script, literal], cwd=Path(tmp), timeout=10, label="probe"
            )
            self.assertEqual(completed.returncode, 0)
            self.assertEqual(json.loads(completed.stdout), [literal])
            self.assertIn("probe-warning", completed.stderr)
            self.assertFalse((Path(tmp) / "injected.txt").exists())

    def test_run_cli_timeout_start_failure_and_bounded_tail_are_stable(self) -> None:
        """Child timeout/start failures map to IngestionError and output tails are bounded.

        @verifies TW-LLR-058
        """
        with tempfile.TemporaryDirectory(prefix="tw-test-cli-err-") as tmp:
            with self.assertRaises(IngestionError) as caught:
                _run_cli(
                    [sys.executable, "-c", "import time; time.sleep(5)"],
                    cwd=Path(tmp),
                    timeout=0.2,
                    label="engine",
                )
            self.assertEqual(caught.exception.code, "ENGINE_TIMEOUT")
            self.assertEqual(caught.exception.category, "timeout")
            self.assertEqual(caught.exception.details["timeoutSeconds"], 0.2)
            self.assertNotIn(str(tmp), caught.exception.message)

            with self.assertRaises(IngestionError) as caught:
                _run_cli(
                    [os.path.join(tmp, "missing-ingest-executable")], cwd=Path(tmp), timeout=5, label="engine"
                )
            self.assertEqual(caught.exception.code, "ENGINE_EXEC_FAILED")
            self.assertNotIn(str(tmp), caught.exception.message)
        huge = "E" * 10000
        tail = _tail(huge, 4000)
        self.assertEqual(len(tail), 4001)
        self.assertTrue(tail.startswith("…"))
        self.assertEqual(tail[1:], huge[-4000:])
        self.assertEqual(_tail("line1\r\nline2\n"), "line1\nline2")

    def test_nonzero_engine_exit_maps_to_bounded_failure_without_output(self) -> None:
        """A non-zero engine exit becomes ENGINE_BUILD_FAILED with a bounded stderr tail.

        @verifies TW-LLR-058
        """
        root = _REPO_ROOT
        scan = json.loads((root / "project_import/build/demo/scan-adm-core.json").read_text(encoding="utf-8"))
        requirement_files = {
            "top": root / "examples/multi-level-adm/requirements/TOP_Snapshot.doors.csv",
            "high": root / "examples/multi-level-adm/requirements/HLR_Snapshot.doors.csv",
            "low": root / "examples/cmake-adm/requirements/LLR_Snapshot.doors.csv",
            "links": root / "examples/multi-level-adm/requirements/TRACE_LINKS.doors.csv",
        }
        failed = subprocess.CompletedProcess(args=[], returncode=2, stdout="", stderr="Z" * 10000)
        with tempfile.TemporaryDirectory(prefix="tw-test-nonzero-") as tmp:
            tmp_path = Path(tmp)
            out = tmp_path / "bundle"
            with mock.patch.object(ingestion_build, "_run_cli", return_value=failed) as run_mock:
                with self.assertRaises(IngestionError) as caught:
                    build_evidence_bundle(
                        source_dir=root / "examples/cmake-adm",
                        scan=scan,
                        requirement_files=requirement_files,
                        out_dir=out,
                        project_name="Nonzero Engine Probe",
                        baseline="PROBE-1",
                        generated_at="2026-11-18T00:00:00Z",
                    )
            err = caught.exception
            self.assertEqual(err.code, "ENGINE_BUILD_FAILED")
            self.assertEqual(err.category, "model-build")
            self.assertEqual(err.details["exitCode"], 2)
            self.assertLessEqual(len(err.details["stderrTail"]), 4001)
            self.assertTrue(err.details["stderrTail"].startswith("…"))
            self.assertEqual(err.details["stdoutTail"], "")
            self.assertFalse(out.exists())
            self.assertEqual(list(tmp_path.glob(".bundle.*")), [])
            self.assertEqual(len(run_mock.call_args_list), 1)
            command = run_mock.call_args.args[0]
            self.assertIsInstance(command, list)
            self.assertTrue(all(isinstance(part, str) for part in command))
            self.assertNotIn("--demo", command)
            self.assertEqual(run_mock.call_args.kwargs["label"], "engine")
            self.assertGreaterEqual(run_mock.call_args.kwargs["timeout"], 120.0)

    def test_failed_build_does_not_modify_source_requirement_or_caller_inputs(self) -> None:
        """Build failure leaves source/requirement bytes and caller mappings unchanged.

        @verifies TW-LLR-058
        @verifies TW-LLR-060
        """
        root = _REPO_ROOT
        scan_path = root / "project_import/build/demo/scan-adm-core.json"
        scan = json.loads(scan_path.read_text(encoding="utf-8"))
        source_dir = root / "examples/cmake-adm"
        requirement_files = {
            "top": root / "examples/multi-level-adm/requirements/TOP_Snapshot.doors.csv",
            "high": root / "examples/multi-level-adm/requirements/HLR_Snapshot.doors.csv",
            "low": root / "examples/cmake-adm/requirements/LLR_Snapshot.doors.csv",
            "links": root / "examples/multi-level-adm/requirements/TRACE_LINKS.doors.csv",
        }
        included_sources = [source_dir / entry["file"] for entry in scan["sources"] if entry.get("included") is True]
        tracked_files = included_sources + list(requirement_files.values())

        def digest(paths: list[Path]) -> dict[str, str]:
            return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}

        before_files = digest(tracked_files)
        before_scan = json.loads(json.dumps(scan))
        before_requirements = dict(requirement_files)
        with tempfile.TemporaryDirectory(prefix="tw-test-immutable-") as tmp:
            tmp_path = Path(tmp)
            out = tmp_path / "bundle"
            with self.assertRaises(IngestionError) as caught:
                build_evidence_bundle(
                    source_dir=source_dir,
                    scan=scan,
                    requirement_files=requirement_files,
                    out_dir=out,
                    project_name="Immutable Input Probe",
                    baseline="PROBE-1",
                    generated_at="2026-11-18T00:00:00Z",
                    engine_timeout=0.000001,
                )
            self.assertEqual(caught.exception.code, "ENGINE_TIMEOUT")
            self.assertFalse(out.exists())
            self.assertEqual(list(tmp_path.glob(".bundle.*")), [])
        self.assertEqual(digest(tracked_files), before_files)
        self.assertEqual(scan, before_scan)
        self.assertEqual(requirement_files, before_requirements)


class AtomicPublishContractTests(unittest.TestCase):
    def test_publish_directory_writes_all_three_files_atomically_without_staging(self) -> None:
        """All three artifact files are published together into a new directory.

        @verifies TW-LLR-059
        """
        artifacts = {
            BASE_FILENAME: b'{"model":"base"}\n',
            EXTENDED_FILENAME: b'{"model":"extended"}\n',
            OVERLAY_FILENAME: b'{"model":"overlay"}\n',
        }
        self.assertEqual(tuple(artifacts), OUTPUT_FILENAMES)
        with tempfile.TemporaryDirectory(prefix="tw-test-publish-") as tmp:
            tmp_path = Path(tmp)
            out = tmp_path / "bundle"
            _publish_directory(out, artifacts)
            self.assertEqual(sorted(entry.name for entry in out.iterdir()), sorted(OUTPUT_FILENAMES))
            for name, expected in artifacts.items():
                self.assertEqual((out / name).read_bytes(), expected)
            self.assertEqual(list(tmp_path.glob(".bundle.*")), [])

            # An existing empty directory is also accepted as the final target.
            empty_out = tmp_path / "empty-bundle"
            empty_out.mkdir()
            _publish_directory(empty_out, artifacts)
            self.assertEqual(sorted(entry.name for entry in empty_out.iterdir()), sorted(OUTPUT_FILENAMES))
            self.assertEqual(list(tmp_path.glob(".empty-bundle.*")), [])

    def test_publish_directory_refuses_overwrite_and_cleans_staging_on_failure(self) -> None:
        """Non-empty outputs are preserved; write failures leave no staging or partial set.

        @verifies TW-LLR-059
        """
        artifacts = {
            BASE_FILENAME: b"new-base",
            EXTENDED_FILENAME: b"new-extended",
            OVERLAY_FILENAME: b"new-overlay",
        }
        with tempfile.TemporaryDirectory(prefix="tw-test-publish-fail-") as tmp:
            tmp_path = Path(tmp)
            existing = tmp_path / "bundle"
            existing.mkdir()
            sentinel = existing / BASE_FILENAME
            sentinel.write_text("OLD", encoding="utf-8")
            with self.assertRaises(IngestionError) as caught:
                _publish_directory(existing, artifacts)
            self.assertEqual(caught.exception.code, "OUTPUT_EXISTS")
            self.assertEqual(caught.exception.category, "output")
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "OLD")
            self.assertEqual([entry.name for entry in existing.iterdir()], [BASE_FILENAME])
            self.assertEqual(list(tmp_path.glob(".bundle.*")), [])

            not_a_dir = tmp_path / "plain-file"
            not_a_dir.write_text("file", encoding="utf-8")
            with self.assertRaises(IngestionError) as caught:
                _publish_directory(not_a_dir, artifacts)
            self.assertEqual(caught.exception.code, "OUTPUT_NOT_DIRECTORY")
            self.assertEqual(not_a_dir.read_text(encoding="utf-8"), "file")

            failed_out = tmp_path / "failed-bundle"
            with mock.patch.object(ingestion_build.os, "fsync", side_effect=OSError(28, "simulated disk full")):
                with self.assertRaises(IngestionError) as caught:
                    _publish_directory(failed_out, artifacts)
            self.assertEqual(caught.exception.code, "OUTPUT_WRITE_FAILED")
            self.assertFalse(failed_out.exists(), "a failed publish must not leave a partial output directory")
            self.assertEqual(list(tmp_path.glob(".failed-bundle.*")), [], "failed publish must clean its staging directory")


if __name__ == "__main__":
    unittest.main(verbosity=2)
