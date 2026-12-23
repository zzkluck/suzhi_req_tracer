"""Simplified manual requirement import: optional roles and ID,Content tables."""

from __future__ import annotations

import json
import csv
import io
import shutil
import tempfile
import unittest
from pathlib import Path

from traceweave_platform.ingestion import (
    IngestionError,
    build_evidence_bundle,
    normalize_requirement_inputs,
    validate_requirements,
)

ROOT = Path(__file__).resolve().parents[2]


class SimplifiedRequirementValidationTests(unittest.TestCase):
    def test_only_low_with_id_content_and_quoted_multiline_fields(self) -> None:
        """Parse RFC4180 quoted simplified rows and normalize them to nine columns.

        @verifies TW-LLR-051
        """
        raw = (
            b"ID,Content\n"
            b'REQ-001,"Comma, inside"\n'
            b'REQ-002,"line one\r\nline two"\n'
            b'REQ-003,"quote ""inside"""\n'
        )
        result = validate_requirements({"low": raw})
        self.assertEqual(result["counts"], {"top": 0, "high": 0, "low": 3, "links": 0})
        self.assertEqual(result["idPattern"], r"REQ-\d+")
        self.assertEqual(result["warnings"], [])
        normalized = normalize_requirement_inputs({"low": raw})
        self.assertEqual(normalized["formats"], {"top": "omitted", "high": "omitted", "low": "simplified", "links": "omitted"})
        self.assertTrue(normalized["files"]["low"].startswith(b"\xef\xbb\xbfID,Title,Text,Module,Module Version"))
        self.assertIn("Comma, inside".encode(), normalized["files"]["low"])
        canonical_rows = list(csv.reader(io.StringIO(normalized["files"]["low"].decode("utf-8-sig"), newline="")))
        self.assertEqual(canonical_rows[1][:3], ["REQ-001", "Comma, inside", "Comma, inside"])
        self.assertEqual(canonical_rows[3][2], 'quote "inside"')
        for role in ("top", "high", "links"):
            self.assertIn(role, normalized["omittedRoles"])

    def test_any_combination_of_roles_is_accepted(self) -> None:
        """Accept BOM/LF/CRLF, mixed-case extra headers and any role subset.

        @verifies TW-LLR-051
        @verifies TW-LLR-055
        """
        simplified = {
            "top": b"\xef\xbb\xbfID,Content\r\nTOP-1,top one\r\n",
            "high": "id,content\nHLR-1,high one\n".encode("utf-8"),
            "low": b"Content,ID,IgnoredExtra\nlow one,LLR-1,whatever\n",
        }
        links = b"SourceID,TargetID,Relation\r\nTOP-1,HLR-1,refines\r\n"
        for roles in (("top",), ("high",), ("low",), ("top", "low"), ("low", "high"), ("top", "high", "low")):
            with self.subTest(roles=roles):
                files = {role: simplified[role] for role in roles}
                result = validate_requirements(files)
                self.assertEqual(result["counts"]["top"], 1 if "top" in roles else 0)
                self.assertEqual(result["counts"]["high"], 1 if "high" in roles else 0)
                self.assertEqual(result["counts"]["low"], 1 if "low" in roles else 0)
                self.assertEqual(result["counts"]["links"], 0)
                expected_role = next(role for role in ("low", "high", "top") if role in roles)
                self.assertEqual(result["idPattern"], {"low": "LLR", "high": "HLR", "top": "TOP"}[expected_role] + r"-\d+")
        with self.subTest("links alone"):
            result = validate_requirements({"links": links})
            self.assertEqual(result["counts"], {"top": 0, "high": 0, "low": 0, "links": 1})
            self.assertEqual(result["idPatternSource"], "empty")
            self.assertIn("no-requirement-ids", result["warnings"])

    def test_omitted_roles_are_zero_not_fabricated(self) -> None:
        """Omitted roles become canonical header-only placeholders with zero rows.

        @verifies TW-LLR-056
        """
        normalized = normalize_requirement_inputs({"top": b"ID,Content\r\nTOP-1,one\r\n"})
        for role in ("high", "low"):
            rows = normalized["files"][role].decode("utf-8-sig").split("\r\n")
            self.assertTrue(rows[0].startswith("ID,Title,Text"))
            self.assertEqual([row for row in rows[1:] if row], [])
        self.assertEqual(normalized["files"]["links"].decode("utf-8-sig"), "SourceID,TargetID,Relation\r\n")

    def test_simplified_validation_errors_are_unambiguous(self) -> None:
        """Reject duplicate IDs, blank cells, short rows and bad UTF-8 stably.

        @verifies TW-LLR-052
        """
        cases = [
            (b"ID,Content\r\nREQ-1,one\r\nREQ-1,two\r\n", "DUPLICATE_REQUIREMENT_ID"),
            (b"ID,Content\r\nREQ-1,   \r\n", "INVALID_SIMPLIFIED_CSV"),
            (b"ID,Content\r\n,missing id\r\n", "INVALID_SIMPLIFIED_CSV"),
            (b"ID,Content\r\nREQ-1\r\n", "INVALID_SIMPLIFIED_CSV"),
            (b"ID,Content\r\nREQ-1,\xff\r\n", "INVALID_SIMPLIFIED_CSV"),
        ]
        for raw, code in cases:
            with self.subTest(code=code, raw=raw):
                with self.assertRaises(IngestionError) as caught:
                    validate_requirements({"low": raw})
                self.assertEqual(caught.exception.code, code)
        with self.assertRaises(IngestionError) as caught:
            validate_requirements({})
        self.assertEqual(caught.exception.code, "REQUIREMENTS_EMPTY_INPUT")
        with self.assertRaises(IngestionError) as caught:
            validate_requirements({"links": b"ID,Content\r\nA,B\r\n"})
        self.assertEqual(caught.exception.code, "INVALID_LINKS_CSV")

    def test_legacy_nine_column_snapshots_and_links_still_work(self) -> None:
        """Legacy nine-column snapshots and trace links pass through byte-for-byte.

        @verifies TW-LLR-054
        """
        files = {
            role: (ROOT / path).read_bytes()
            for role, path in {
                "top": "examples/multi-level-adm/requirements/TOP_Snapshot.doors.csv",
                "high": "examples/multi-level-adm/requirements/HLR_Snapshot.doors.csv",
                "low": "examples/cmake-adm/requirements/LLR_Snapshot.doors.csv",
                "links": "examples/multi-level-adm/requirements/TRACE_LINKS.doors.csv",
            }.items()
        }
        normalized = normalize_requirement_inputs(files)
        for role, raw in files.items():
            self.assertEqual(normalized["files"][role], raw, f"legacy {role} bytes pass through")
        result = validate_requirements(files)
        self.assertEqual(result["counts"], {"top": 4, "high": 8, "low": 12, "links": 25})
        self.assertEqual(result["idPattern"], r"SSY-LLR-\d+")


class SimplifiedPartialEvidenceTests(unittest.TestCase):
    def _build(self, raw_by_role):
        scan = json.loads((ROOT / "project_import/build/demo/scan-adm-core.json").read_text(encoding="utf-8"))
        normalized = normalize_requirement_inputs(raw_by_role)
        tmp = Path(tempfile.mkdtemp(prefix="tw-simplified-build-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        req_dir = tmp / "req"
        req_dir.mkdir()
        paths = {}
        for role, raw in normalized["files"].items():
            path = req_dir / f"{role}.csv"
            path.write_bytes(raw)
            paths[role] = path
        out = tmp / "out"
        summary = build_evidence_bundle(
            source_dir=ROOT / "examples/cmake-adm",
            scan=scan,
            requirement_files=paths,
            out_dir=out,
            project_name="simplified partial",
        )
        base = json.loads((out / "trace-model.json").read_text(encoding="utf-8"))
        extended = json.loads((out / "trace-model.extended.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["requirements"], base["stats"]["requirements"])
        self.assertEqual(summary["requirements"], len(extended["requirements"]))
        for key, value in summary["levels"].items():
            self.assertEqual(value, extended["hierarchy"]["stats"][key], f"level summary mismatch for {key}")
        return summary, base, extended

    def test_only_llr_simplified_builds_evidence_with_zero_top_high(self) -> None:
        """A low-only simplified import builds evidence and reports orphan anchors.

        @verifies TW-LLR-056
        @verifies TW-LLR-060
        """
        summary, base, extended = self._build({
            "low": b"ID,Content\r\nSSY-LLR-001,Altimeter altitude data\r\nSSY-LLR-002,Second low requirement\r\n",
        })
        self.assertEqual(summary["requirements"], 2)
        self.assertEqual(summary["levels"]["top"], 0)
        self.assertEqual(summary["levels"]["high"], 0)
        self.assertEqual(summary["levels"]["low"], 2)
        self.assertEqual(summary["levels"]["links"], 0)
        self.assertEqual(base["requirements"][0]["id"], "SSY-LLR-001")
        self.assertEqual(base["requirements"][0]["title"], "Altimeter altitude data")
        # Code anchors to requirements outside this partial import stay visible as orphans/issues.
        self.assertGreater(summary["orphanReferences"], 0)
        self.assertGreater(summary["issues"], 0)
        # Build contract defaults and summary fields consumed by the backend.
        self.assertEqual(summary["baseline"], "Imported snapshot")
        self.assertEqual(summary["projectName"], "simplified partial")
        self.assertRegex(summary["generatedAt"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")
        self.assertLessEqual(len(summary["generatedAt"]), 64)
        self.assertIsInstance(summary["warnings"], list)

    def test_top_only_simplified_builds_hierarchy_with_zero_llr(self) -> None:
        """A top-only simplified import has zero LLRs and not-applicable coverage.

        @verifies TW-LLR-056
        """
        summary, base, extended = self._build({
            "top": b"ID,Content\r\nSSY-TOP-001,Root requirement one\r\nSSY-TOP-002,Root requirement two\r\n",
        })
        self.assertEqual(summary["requirements"], 0)
        self.assertEqual(base["requirements"], [])
        self.assertEqual(summary["covered"], 0)
        self.assertEqual(summary["gaps"], 0)
        self.assertEqual(summary["coveragePct"], 0.0)
        self.assertEqual(summary["levels"]["top"], 2)
        self.assertEqual(summary["levels"]["high"], 0)
        self.assertEqual(summary["levels"]["low"], 0)
        self.assertEqual(
            [item["id"] for item in extended["hierarchy"]["requirements"]],
            ["SSY-TOP-001", "SSY-TOP-002"],
        )
        self.assertEqual(extended["hierarchy"]["requirements"][0]["level"], "TOP")


if __name__ == "__main__":
    unittest.main()
