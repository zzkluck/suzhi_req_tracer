"""Integration tests against the REAL CMake import artifacts in project_import/build/demo.

These tests are skipped automatically while the parallel CMake import workstream
has not produced its artifacts yet. Once present they run the CLI-equivalent
generator on the real ADM demo scans/evidence models.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ONBOARDING = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[2]
if str(ONBOARDING) not in sys.path:
    sys.path.insert(0, str(ONBOARDING))

from tw_onboarding import CANDIDATE_STATUS, DISP_NEW, DISP_REFRESH, DISP_TYPO, DISP_UNREVIEWED, HANDOFF_SCHEMA  # noqa: E402
from tw_onboarding.cli import CANDIDATE_CSV_NAME, CHECKLIST_MD_NAME, HANDOFF_JSON_NAME, INTAKE_MD_NAME, generate_bundle  # noqa: E402

DEMO_IN = ROOT / "project_import" / "build" / "demo"
DECISIONS = ONBOARDING / "fixtures" / "adm-ext-diag-decisions.json"
DEMO_OUT = ONBOARDING / "build" / "demo"
STAMP = "2026-12-17T06:00:00Z"

REQUIRED = (
    "scan-adm-core.json",
    "scan-adm-ext-diag.json",
    "scan-adm-with-tests.json",
    "evidence-adm-core.traceweave.json",
    "evidence-adm-ext-diag.traceweave.json",
    "evidence-adm-with-tests.traceweave.json",
)


def _available() -> bool:
    return all((DEMO_IN / name).is_file() for name in REQUIRED)


@unittest.skipUnless(_available(), "real project_import/build/demo artifacts not available yet")
class RealArtifactIntegrationTests(unittest.TestCase):
    maxDiff = None

    def _run(self, config: str, *, decisions: str | None = None) -> tuple[Path, dict]:
        td = tempfile.TemporaryDirectory(prefix="tw-onboarding-real-")
        self.addCleanup(td.cleanup)
        out = Path(td.name) / config
        generate_bundle(
            scan_path=str(DEMO_IN / f"scan-{config}.json"),
            evidence_path=str(DEMO_IN / f"evidence-{config}.traceweave.json"),
            out_path=str(out),
            decisions_path=decisions,
            generated_at=STAMP,
        )
        handoff = json.loads((out / HANDOFF_JSON_NAME).read_text(encoding="utf-8"))
        return out, handoff

    @staticmethod
    def _rows(out: Path) -> list[dict]:
        raw = (out / CANDIDATE_CSV_NAME).read_bytes()
        assert raw.startswith(b"\xef\xbb\xbf")
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
        return [dict(zip(rows[0], r)) for r in rows[1:]]

    @staticmethod
    def _ids(handoff: dict, kind: str) -> list[str]:
        return [it["id"] for it in handoff["items"] if it["kind"] == kind]

    def test_adm_core_matches_engine_demo_numbers_and_never_exports_gaps(self) -> None:
        out, h = self._run("adm-core")
        self.assertEqual(h["schema"], HANDOFF_SCHEMA)
        self.assertEqual(h["scope"]["config"], "adm-core")
        c = h["counts"]
        self.assertEqual((c["requirementsInSnapshot"], c["matchedRequirements"], c["doorsGaps"]), (12, 10, 2))
        self.assertEqual(self._ids(h, "doors_gap"), ["SSY-LLR-008", "SSY-LLR-009"])
        self.assertEqual(self._ids(h, "unknown_reference"), ["SSY-LLR-099"])
        self.assertEqual((c["validAnnotations"], c["orphanAnnotations"], c["annotations"]), (14, 1, 15))
        self.assertEqual(c["unknownReferences"], 1)
        self.assertEqual(c["unknownUnreviewed"], 1)
        self.assertEqual(c["candidateRows"], 0)
        self.assertEqual(h["candidates"], [])
        self.assertEqual(self._rows(out), [])
        gap = next(it for it in h["items"] if it["id"] == "SSY-LLR-008")
        self.assertNotIn("SSY-LLR-008", (out / CANDIDATE_CSV_NAME).read_text(encoding="utf-8-sig"))
        self.assertNotIn("SSY-LLR-009", (out / CANDIDATE_CSV_NAME).read_text(encoding="utf-8-sig"))
        self.assertEqual(gap["sites"], [])
        unk = next(it for it in h["items"] if it["id"] == "SSY-LLR-099")
        self.assertEqual((unk["status"], unk["sites"][0]["file"], unk["sites"][0]["symbol"]), (DISP_UNREVIEWED, "src/adm_health.c", "adm_fault_count_clear"))

    def test_adm_ext_diag_unreviewed_has_two_unknowns_and_zero_rows(self) -> None:
        out, h = self._run("adm-ext-diag")
        c = h["counts"]
        self.assertEqual(self._ids(h, "unknown_reference"), ["SSY-LLR-013", "SSY-LLR-099"])
        self.assertEqual(self._ids(h, "doors_gap"), ["SSY-LLR-008", "SSY-LLR-009"])
        self.assertEqual(c["unknownReferences"], 2)
        self.assertEqual(c["unknownUnreviewed"], 2)
        self.assertEqual(c["unknownNewRequirementCandidates"], 0)
        self.assertEqual(c["candidateRows"], 0)
        self.assertEqual(c["candidateRows"], len(h["candidates"]))
        self.assertEqual(h["candidates"], [])
        self.assertEqual(self._rows(out), [])
        unk = next(it for it in h["items"] if it["id"] == "SSY-LLR-013")
        self.assertEqual(unk["status"], DISP_UNREVIEWED)
        self.assertFalse(unk["review"]["exportable"])
        self.assertFalse(unk["review"]["reviewed"])
        self.assertTrue(any(s["evidence"] == "@satisfies SSY-LLR-013" for s in unk["sites"]))
        self.assertNotIn("SSY-LLR-008", [r["ObservedLLRID"] for r in self._rows(out)])

    def test_adm_ext_diag_reviewed_exports_only_013_one_proposed_row(self) -> None:
        out, h = self._run("adm-ext-diag", decisions=str(DECISIONS))
        c = h["counts"]
        self.assertEqual(c["candidateRows"], 1)
        self.assertEqual(c["unknownNewRequirementCandidates"], 1)
        self.assertEqual(c["unknownSuspectTypo"], 1)
        self.assertEqual(c["unknownSnapshotToRefresh"], 0)
        self.assertEqual(c["unknownUnreviewed"], 0)
        self.assertEqual([x["observedLLRID"] for x in h["candidates"]], ["SSY-LLR-013"])
        cand = h["candidates"][0]
        self.assertEqual(cand["status"], CANDIDATE_STATUS)
        self.assertEqual(cand["reviewDisposition"], DISP_NEW)
        self.assertEqual(cand["proposedRequirementText"], "")
        self.assertEqual(cand["proposedRequirementTextState"], "AWAITING_REQUIREMENT_AUTHOR")
        self.assertFalse(cand["suggestedTitleHintIsNormative"])
        self.assertTrue(cand["suggestedTitleHint"])
        self.assertIn("non-normative", cand["suggestedTitleHintDisplay"])
        self.assertEqual(cand["sourceConfig"], "adm-ext-diag")
        self.assertEqual(cand["generatedAt"], STAMP)
        self.assertEqual(cand["evidenceLine"], " | ".join(str(s["line"]) for s in cand["sites"]))
        rows = self._rows(out)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["ObservedLLRID"], "SSY-LLR-013")
        self.assertEqual(r["Status"], "PROPOSED_NOT_APPROVED")
        self.assertEqual(r["ReviewDisposition"], "new_requirement_candidate")
        self.assertEqual(r["ProposedRequirementText"], "")
        self.assertEqual(r["SourceConfig"], "adm-ext-diag")
        self.assertEqual(r["GeneratedAt"], STAMP)
        self.assertEqual(r["CandidateID"], "CAND-SSY-LLR-013")
        self.assertTrue(r["SuggestedTitleHint"].startswith("[code-context hint · "))
        all_csv = (out / CANDIDATE_CSV_NAME).read_text(encoding="utf-8-sig")
        for forbidden in ("SSY-LLR-008", "SSY-LLR-009", "SSY-LLR-099"):
            self.assertNotIn(forbidden, all_csv)
        typo = next(it for it in h["items"] if it["id"] == "SSY-LLR-099")
        self.assertEqual((typo["kind"], typo["status"]), ("unknown_reference", DISP_TYPO))
        self.assertFalse(typo["review"]["exportable"])
        self.assertEqual(typo["review"]["note"], "Synthetic demo: reviewer judged SSY-LLR-099 a suspected typo; fix the code annotation and re-review, do not import to DOORS.")
        for gap_id in ("SSY-LLR-008", "SSY-LLR-009"):
            gap = next(it for it in h["items"] if it["id"] == gap_id)
            self.assertEqual(gap["kind"], "doors_gap")
            self.assertEqual(gap["status"], "gap_no_code_anchor")
            self.assertFalse(gap["review"]["exportable"])
        guide = (out / INTAKE_MD_NAME).read_text(encoding="utf-8")
        self.assertIn("CAND-SSY-LLR-013", guide)
        self.assertIn("PROPOSED_NOT_APPROVED", guide)
        self.assertIn("ProposedRequirementText", guide)
        self.assertNotIn("### 2.2", guide)

    def test_adm_with_tests_excludes_test_sources_and_013_is_not_unknown(self) -> None:
        out, h = self._run("adm-with-tests")
        c = h["counts"]
        self.assertEqual(self._ids(h, "unknown_reference"), ["SSY-LLR-099"])
        self.assertNotIn("SSY-LLR-013", self._ids(h, "unknown_reference"))
        self.assertEqual(self._ids(h, "doors_gap"), ["SSY-LLR-008", "SSY-LLR-009"])
        self.assertEqual((c["requirementsInSnapshot"], c["matchedRequirements"], c["doorsGaps"], c["unknownReferences"]), (12, 10, 2, 1))
        self.assertEqual(c["candidateRows"], 0)
        self.assertEqual(h["candidates"], [])
        self.assertEqual(self._rows(out), [])
        all_json = json.dumps(h, ensure_ascii=False)
        # 013 may only appear as a configuration-impact hint inside excluded sources, never as an item/unknown candidate.
        self.assertNotIn("CAND-SSY-LLR-013", all_json)
        excluded = h["scope"]["excludedSources"]
        self.assertTrue(excluded)
        self.assertTrue(any("test" in (e.get("scope") or "").lower() or "test" in (e.get("reason") or "").lower() for e in excluded))
        guide = (out / INTAKE_MD_NAME).read_text(encoding="utf-8")
        self.assertIn("0 数据行", guide)
        self.assertIn("不计入证据", guide)

    def test_real_artifacts_are_referenced_and_hashes_recorded(self) -> None:
        out, h = self._run("adm-ext-diag")
        scan_raw = (DEMO_IN / "scan-adm-ext-diag.json").read_bytes()
        ev_raw = (DEMO_IN / "evidence-adm-ext-diag.traceweave.json").read_bytes()
        self.assertEqual(h["inputs"]["scan"]["sha256"], hashlib.sha256(scan_raw).hexdigest())
        self.assertEqual(h["inputs"]["evidenceModel"]["sha256"], hashlib.sha256(ev_raw).hexdigest())
        self.assertFalse(h["inputs"]["reviewDecisions"]["provided"])
        self.assertIsNone(h["inputs"]["reviewDecisions"]["sha256"])
        self.assertEqual(h["candidateCsv"]["sha256"], hashlib.sha256((out / CANDIDATE_CSV_NAME).read_bytes()).hexdigest())
        self.assertEqual(h["documents"]["intakeInstructions"], INTAKE_MD_NAME)
        self.assertEqual(h["documents"]["reviewChecklist"], CHECKLIST_MD_NAME)


@unittest.skipUnless((DEMO_OUT / "index.json").is_file(), "published onboarding/build/demo bundles not built yet")
class PublishedDemoBundleTests(unittest.TestCase):
    def test_published_bundles_are_self_consistent(self) -> None:
        index = json.loads((DEMO_OUT / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(index["schema"], "traceweave.doors-handoff-index/v1")
        ids = [e["id"] for e in index["scenarios"]]
        self.assertEqual(ids, ["adm-core", "adm-ext-diag", "adm-ext-diag-reviewed", "adm-with-tests"])
        expected = {"adm-core": (1, 2, 0), "adm-ext-diag": (2, 2, 0), "adm-ext-diag-reviewed": (2, 2, 1), "adm-with-tests": (1, 2, 0)}
        for entry in index["scenarios"]:
            sid = entry["id"]
            d = DEMO_OUT / sid
            self.assertEqual(sorted(p.name for p in d.iterdir()), sorted([HANDOFF_JSON_NAME, CANDIDATE_CSV_NAME, INTAKE_MD_NAME, CHECKLIST_MD_NAME]))
            raw = (d / HANDOFF_JSON_NAME).read_bytes()
            self.assertEqual(entry["handoffSha256"], hashlib.sha256(raw).hexdigest())
            h = json.loads(raw.decode("utf-8"))
            self.assertEqual(h["schema"], HANDOFF_SCHEMA)
            self.assertEqual(h["generatedAt"], STAMP)
            self.assertEqual(h["scope"]["config"], sid.replace("-reviewed", ""))
            c = h["counts"]
            self.assertEqual((c["unknownReferences"], c["doorsGaps"], c["candidateRows"]), expected[sid])
            self.assertEqual(c["candidateRows"], len(h["candidates"]))
            self.assertEqual(entry["counts"], c)
            self.assertEqual(entry["candidateCsvSha256"], hashlib.sha256((d / CANDIDATE_CSV_NAME).read_bytes()).hexdigest())
            self.assertEqual(h["candidateCsv"]["sha256"], entry["candidateCsvSha256"])
            for meta in h["documents"]["files"]:
                data = (d / meta["path"]).read_bytes()
                self.assertEqual(meta["sha256"], hashlib.sha256(data).hexdigest())
                self.assertEqual(meta["bytes"], len(data))
            rows = list(csv.reader(io.StringIO((d / CANDIDATE_CSV_NAME).read_bytes().decode("utf-8-sig"), newline="")))[1:]
            self.assertEqual(len(rows), c["candidateRows"])
            if sid == "adm-ext-diag-reviewed":
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0][1], "SSY-LLR-013")
                self.assertEqual(rows[0][9], "PROPOSED_NOT_APPROVED")
                self.assertEqual(rows[0][3], "")
            if sid in ("adm-core", "adm-ext-diag", "adm-with-tests"):
                self.assertEqual(len(rows), 0)


if __name__ == "__main__":
    unittest.main()
