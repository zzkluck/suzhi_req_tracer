"""Stdlib unit tests for the onboarding -> DOORS handoff generator.

Run from the repository root:
    python3 -m unittest discover -s onboarding/tests -v
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ONBOARDING_DIR = Path(__file__).resolve().parents[1]
if str(ONBOARDING_DIR) not in sys.path:
    sys.path.insert(0, str(ONBOARDING_DIR))

from tw_onboarding import (  # noqa: E402
    CANDIDATE_CSV_COLUMNS,
    CANDIDATE_STATUS,
    DISP_NEW,
    DISP_REFRESH,
    DISP_TYPO,
    DISP_UNREVIEWED,
    HANDOFF_SCHEMA,
    KIND_GAP,
    KIND_MATCHED,
    KIND_UNANNOTATED,
    KIND_UNKNOWN,
)
from tw_onboarding.cli import (  # noqa: E402
    CANDIDATE_CSV_NAME,
    CHECKLIST_MD_NAME,
    HANDOFF_JSON_NAME,
    INTAKE_MD_NAME,
    generate_bundle,
)
from tw_onboarding.csvsafe import protect_csv_cell, restore_csv_cell  # noqa: E402
from tw_onboarding.errors import OnboardingError  # noqa: E402
from tw_onboarding.inputs import parse_decisions  # noqa: E402

STAMP = "2026-12-17T06:00:00Z"


def _brief_code(symbol: str, brief: str, satisfies: str | None = None, *, extra_lines: int = 0) -> tuple[str, int, int]:
    """Return (code, anchorLine, tagLine); 1-based physical lines."""
    lines = ["/**", f" * @brief {brief}", " * @details Synthetic unit-test context only.", " */"]
    anchor = len(lines) + 1
    lines.append(f"int {symbol}(void)")
    lines.append("{")
    for i in range(extra_lines):
        lines.append(f"    /* filler {i} */")
    lines.append("    return 0;")
    lines.append("}")
    return "\n".join(lines) + "\n", anchor, anchor - 1


def make_requirement(rid: str, title: str | None = None) -> dict:
    return {
        "id": rid,
        "title": title if title is not None else f"Synthetic requirement {rid}",
        "text": f"Synthetic requirement body for {rid}. Not real avionics data.",
        "source": {
            "kind": "doors",
            "module": "SSY_LowLevelRequirements",
            "moduleVersion": "C.3",
            "absoluteNumber": "1001",
            "objectId": "480001",
            "status": "Approved",
            "modified": "2026-11-16 09:12:00",
            "file": "requirements/LLR_Snapshot.doors.csv",
            "row": 2,
        },
    }


def make_location(rid: str, file: str, symbol: str, tag_line: int, anchor_line: int, uid: str, status: str = "linked") -> dict:
    return {
        "uid": uid,
        "requirementId": rid,
        "file": file,
        "symbol": symbol,
        "signature": f"int {symbol}(void)",
        "anchorLine": anchor_line,
        "commentStartLine": 1,
        "commentEndLine": anchor_line - 1,
        "endLine": anchor_line + 2,
        "tag": "@satisfies",
        "tagLine": tag_line,
        "rawValue": rid,
        "evidence": f"@satisfies {rid}",
        "status": status,
    }


def make_evidence(
    *,
    requirements: list[str] | None = None,
    linked: list[str] | None = None,
    gaps: list[str] | None = None,
    orphans: list[str] | None = None,
    with_code: bool = True,
    demo: bool = False,
) -> dict:
    """Build a small canonical-shaped evidence model for classification tests."""
    requirements = ["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-008", "SSY-LLR-009"] if requirements is None else requirements
    if linked is None and gaps is None:
        linked = [r for r in requirements if r not in ("SSY-LLR-008", "SSY-LLR-009")]
        gaps = [r for r in requirements if r not in linked]
    linked = linked or []
    gaps = gaps or []
    orphans = ["SSY-LLR-099"] if orphans is None else orphans
    reqs = [make_requirement(r) for r in requirements]
    locs: list[dict] = []
    code_contents: dict[str, str] = {}
    counter = 0
    for rid in linked:
        counter += 1
        symbol = "sym_" + rid.replace("-", "_").lower()
        file = f"src/{symbol}.c"
        code, anchor, tag = _brief_code(symbol, f"Brief for {rid} in synthetic code context.", rid)
        locs.append(make_location(rid, file, symbol, tag, anchor, f"loc-{counter:04d}", "linked"))
        if with_code:
            code_contents[file] = code
    for rid in orphans:
        counter += 1
        symbol = "sym_" + rid.replace("-", "_").lower()
        file = f"src/{symbol}.c"
        code, anchor, tag = _brief_code(symbol, f"Brief for unknown {rid} in synthetic code context.", rid)
        locs.append(make_location(rid, file, symbol, tag, anchor, f"loc-{counter:04d}", "orphan"))
        if with_code:
            code_contents[file] = code
    linked_count = sum(1 for x in locs if x["status"] == "linked")
    orphan_count = sum(1 for x in locs if x["status"] == "orphan")
    return {
        "schemaVersion": "traceweave/v1",
        "project": {"name": "Synthetic Handoff Fixture", "id": "synthetic-fixture", "baseline": "SYN-1.0", "description": "Unit-test fixture only."},
        "generatedAt": "2026-12-17T05:00:00Z",
        "tool": {"name": "TraceWeave Engine", "version": "0.1.0"},
        "sources": {"doorsSnapshots": [{"file": "requirements/LLR_Snapshot.doors.csv", "sha256": "0" * 64, "module": "SSY_LowLevelRequirements", "moduleVersion": "C.3"}], "codeFiles": []},
        "requirements": reqs,
        "codeLocations": locs,
        "issues": [],
        "gaps": [{"requirementId": g, "title": f"Synthetic requirement {g}", "reason": "no-code-anchor"} for g in gaps],
        "orphans": [o for o in locs if o["status"] == "orphan"],
        "stats": {"requirements": len(reqs), "covered": len(linked), "gaps": len(gaps), "validLocations": linked_count, "orphanReferences": orphan_count, "totalAnnotations": len(locs), "issues": 0},
        "codeContents": code_contents,
        **({"demo": True} if demo else {}),
    }


def make_scan(config: str = "adm-ext-diag", *, included: list[str] | None = None, excluded: list[dict] | None = None) -> dict:
    included = ["include/adm.h", "src/adm_alert.c", "src/adm_health.c"] if included is None else included
    if excluded is None:
        excluded = [
            {"file": "tests/test_adm.c", "roles": ["translation_unit"], "languages": ["C"], "targets": ["adm_tests"], "scope": "test", "included": False, "reason": "excluded:test-scope", "generated": False, "annotations": [{"tag": "@satisfies", "llrIds": ["SSY-LLR-013"], "line": 7}]},
            {"file": "tools/gen.c", "roles": ["other_source"], "languages": ["C"], "targets": [], "scope": "generated", "included": False, "reason": "excluded:generated-source", "generated": True, "annotations": []},
        ]
    inc_entries = [{"file": f, "roles": ["translation_unit" if f.endswith(".c") else "header"], "languages": ["C"], "targets": ["adm_core"], "scope": "production", "included": True, "reason": "included:production-target", "generated": False, "annotations": []} for f in included]
    return {
        "schemaVersion": "traceweave.project-scan/v1",
        "generatedAt": "2026-12-17T05:00:00Z",
        "project": {"name": "Synthetic Handoff Fixture", "description": "Unit-test fixture only.", "sourceDir": "."},
        "cmake": {"version": "3.31.0", "generator": "Ninja", "preset": config, "buildType": "Debug", "binaryDir": f"build/{config}", "system": "Darwin"},
        "config": {"preset": config, "configName": config, "defines": ["ADM_EXT_DIAG=1"], "compiler": "Clang 17"},
        "presets": [config],
        "summary": {"sources": len(inc_entries) + len(excluded)},
        "sources": inc_entries + excluded,
        "includedSources": inc_entries,
        "excludedSources": excluded,
        "targets": [
            {"name": "adm_core", "type": "STATIC_LIBRARY", "scope": "production", "included": True, "reason": "included:production-target", "artifactNames": ["libadm_core.a"]},
            {"name": "adm_tests", "type": "EXECUTABLE", "scope": "test", "included": False, "reason": "excluded:test-scope", "artifactNames": ["adm_tests"]},
        ],
        "warnings": [],
        "toolVersions": {},
    }


class Workspace:
    """Tiny temp-dir writer for one test case."""

    def __init__(self, testcase: unittest.TestCase):
        self._td = tempfile.TemporaryDirectory(prefix="tw-onboarding-test-")
        testcase.addCleanup(self._td.cleanup)
        self.root = Path(self._td.name)

    def write_json(self, name: str, obj: object) -> str:
        p = self.root / name
        p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(p)

    def write_bytes(self, name: str, data: bytes) -> str:
        p = self.root / name
        p.write_bytes(data)
        return str(p)

    def out(self, name: str = "out") -> str:
        return str(self.root / name)


def run_gen(ws: Workspace, evidence: dict, scan: dict | None = None, decisions: object | None = None, *, out: str = "out", stamp: str = STAMP, extra: dict | None = None) -> tuple[dict, dict]:
    sp = ws.write_json("scan.json", scan if scan is not None else make_scan())
    ep = ws.write_json("evidence.json", evidence)
    kwargs = dict(scan_path=sp, evidence_path=ep, out_path=ws.out(out), generated_at=stamp)
    if decisions is not None:
        if isinstance(decisions, bytes):
            kwargs["decisions_path"] = ws.write_bytes("decisions.csv", decisions)
        elif isinstance(decisions, str):
            kwargs["decisions_path"] = ws.write_bytes("decisions.raw", decisions.encode("utf-8"))
        else:
            kwargs["decisions_path"] = ws.write_json("decisions.json", decisions)
    if extra:
        kwargs.update(extra)
    result = generate_bundle(**kwargs)
    outdir = Path(ws.out(out))
    handoff = json.loads((outdir / HANDOFF_JSON_NAME).read_text(encoding="utf-8"))
    return result, handoff


def csv_rows(outdir: Path) -> list[dict]:
    raw = (outdir / CANDIDATE_CSV_NAME).read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    header = rows[0]
    return [dict(zip(header, r)) for r in rows[1:]]


def item_by_id(handoff: dict, rid: str) -> dict:
    for it in handoff["items"]:
        if it["id"] == rid:
            return it
    raise AssertionError(f"item {rid} not found")


class ClassificationTests(unittest.TestCase):
    def test_ext_reviewed_candidate_only_013(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(
            requirements=["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-008", "SSY-LLR-009", "SSY-LLR-010", "SSY-LLR-011"],
            linked=["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-010", "SSY-LLR-011", "SSY-LLR-003", "SSY-LLR-012"],
            orphans=["SSY-LLR-013", "SSY-LLR-099"],
        )
        # requirements list is the authority for gaps; keep 003/012 also in snapshot.
        ev["requirements"] += [make_requirement("SSY-LLR-003"), make_requirement("SSY-LLR-012")]
        res, h = run_gen(ws, ev, decisions={"SSY-LLR-013": DISP_NEW, "SSY-LLR-099": DISP_TYPO})
        self.assertEqual(h["schema"], HANDOFF_SCHEMA)
        self.assertEqual(h["generatedAt"], STAMP)
        c = h["counts"]
        self.assertEqual(c["candidateRows"], 1)
        self.assertEqual(c["unknownReferences"], 2)
        self.assertEqual(c["unknownNewRequirementCandidates"], 1)
        self.assertEqual(c["unknownSuspectTypo"], 1)
        self.assertEqual(c["unknownUnreviewed"], 0)
        self.assertEqual([x["observedLLRID"] for x in h["candidates"]], ["SSY-LLR-013"])

        cand = h["candidates"][0]
        self.assertEqual(cand["status"], "PROPOSED_NOT_APPROVED")
        self.assertEqual(cand["reviewDisposition"], DISP_NEW)
        self.assertEqual(cand["proposedRequirementText"], "")
        self.assertEqual(cand["proposedRequirementTextState"], "AWAITING_REQUIREMENT_AUTHOR")
        self.assertFalse(cand["suggestedTitleHintIsNormative"])
        self.assertIn("unknown SSY-LLR-013", cand["suggestedTitleHint"])
        self.assertEqual(cand["suggestedTitleHintOrigin"], "doxygen_brief")
        self.assertTrue(cand["suggestedTitleHintDisplay"].startswith("[code-context hint · Doxygen @brief; non-normative]"))
        self.assertEqual(cand["doorsTargetModule"], "SSY_LowLevelRequirements")
        self.assertEqual(cand["evidenceFile"], "src/sym_ssy_llr_013.c")
        self.assertEqual(cand["evidenceLine"], "4")
        self.assertEqual(cand["annotationEvidence"], "@satisfies SSY-LLR-013")
        self.assertEqual(cand["sourceConfig"], "adm-ext-diag")
        self.assertEqual(cand["generatedAt"], STAMP)
        self.assertEqual(cand["evidenceSymbol"], "sym_ssy_llr_013")
        self.assertEqual(cand["candidateId"], "CAND-SSY-LLR-013")
        self.assertEqual(cand["generatedAt"], h["generatedAt"])
        self.assertEqual(len(cand["sites"]), 1)
        self.assertEqual(cand["sites"][0]["line"], 4)
        self.assertEqual(cand["sites"][0]["anchorLine"], 5)

        outdir = Path(ws.out())
        rows = csv_rows(outdir)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["ObservedLLRID"], "SSY-LLR-013")
        self.assertEqual(rows[0]["ProposedRequirementText"], "")
        self.assertEqual(rows[0]["Status"], CANDIDATE_STATUS)
        self.assertEqual(rows[0]["ReviewDisposition"], DISP_NEW)
        self.assertEqual(rows[0]["GeneratedAt"], STAMP)
        self.assertEqual(rows[0]["SourceConfig"], "adm-ext-diag")
        # Evidence text starts with "@": the CSV presenter guards it with an apostrophe.
        self.assertEqual(rows[0]["AnnotationEvidence"], "'@satisfies SSY-LLR-013")
        self.assertEqual(restore_csv_cell(rows[0]["AnnotationEvidence"]), "@satisfies SSY-LLR-013")
        self.assertEqual(rows[0]["SuggestedTitleHint"], cand["suggestedTitleHintDisplay"])
        self.assertEqual(rows[0]["Notes"], cand["notes"])
        # Gaps and typos never appear as candidates.
        all_csv_text = "\n".join(",".join(r.values()) for r in rows)
        for forbidden in ("SSY-LLR-008", "SSY-LLR-009", "SSY-LLR-099"):
            self.assertNotIn(forbidden, all_csv_text)
        # Item states
        self.assertEqual(item_by_id(h, "SSY-LLR-008")["kind"], KIND_GAP)
        self.assertEqual(item_by_id(h, "SSY-LLR-001")["kind"], KIND_MATCHED)
        self.assertEqual(item_by_id(h, "SSY-LLR-099")["status"], DISP_TYPO)
        self.assertFalse(item_by_id(h, "SSY-LLR-099")["review"]["exportable"])
        self.assertEqual(item_by_id(h, "SSY-LLR-013")["status"], DISP_NEW)
        self.assertTrue(item_by_id(h, "SSY-LLR-013")["exportableToCandidateCsv"])
        self.assertEqual(item_by_id(h, "SSY-LLR-008")["suggestedAction"], "supplement_code_evidence_or_confirm_not_built")
        self.assertEqual(item_by_id(h, "SSY-LLR-008")["sites"], [])
        self.assertEqual(item_by_id(h, "SSY-LLR-001")["suggestedAction"], "no_import_needed")
        self.assertEqual(item_by_id(h, "SSY-LLR-001")["priority"], "info")
        self.assertEqual(item_by_id(h, "SSY-LLR-099")["suggestedAction"], "fix_code_annotation")
        self.assertEqual(h["review"]["applied"][0]["requirementId"], "SSY-LLR-013")

    def test_unreviewed_has_zero_candidates_and_csv_zero_rows(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(orphans=["SSY-LLR-099", "SSY-LLR-013"])
        res, h = run_gen(ws, ev)
        outdir = Path(ws.out())
        self.assertEqual(h["candidates"], [])
        self.assertEqual(h["counts"]["candidateRows"], 0)
        self.assertEqual(h["counts"]["unknownReferences"], 2)
        self.assertEqual(h["counts"]["unknownUnreviewed"], 2)
        self.assertEqual(h["counts"]["unknownNewRequirementCandidates"], 0)
        raw = (outdir / CANDIDATE_CSV_NAME).read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
        self.assertEqual(rows[0], list(CANDIDATE_CSV_COLUMNS))
        self.assertEqual(rows[1:], [])
        self.assertEqual(h["candidateCsv"]["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertIn("没有候选项", (outdir / INTAKE_MD_NAME).read_text(encoding="utf-8"))
        for rid in ("SSY-LLR-099", "SSY-LLR-013"):
            item = item_by_id(h, rid)
            self.assertEqual(item["status"], DISP_UNREVIEWED)
            self.assertEqual(item["review"]["status"] if "status" in item["review"] else item["status"], DISP_UNREVIEWED)
            self.assertFalse(item["review"]["reviewed"])
            self.assertFalse(item["review"]["exportable"])
        self.assertFalse(h["review"]["decisionsProvided"])

    def test_explicit_decision_for_gap_or_matched_is_ignored_and_never_exported(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(orphans=[])
        decisions = {
            "SSY-LLR-008": DISP_NEW,  # a DOORS gap: must never become a candidate
            "SSY-LLR-001": DISP_NEW,  # already matched
            "SSY-LLR-777": DISP_NEW,  # stale / unknown to the scan
            "SSY-LLR-099": DISP_REFRESH,  # 099 is not an orphan in this evidence
        }
        res, h = run_gen(ws, ev, decisions=decisions)
        outdir = Path(ws.out())
        self.assertEqual(h["candidates"], [])
        self.assertEqual(h["counts"]["candidateRows"], 0)
        self.assertEqual(h["counts"]["reviewDecisionsApplied"], 0)
        self.assertEqual(h["counts"]["reviewDecisionsIgnored"], 4)
        self.assertEqual(csv_rows(outdir), [])
        ignored = {r["requirementId"]: r for r in h["review"]["ignored"]}
        self.assertEqual(set(ignored), {"SSY-LLR-008", "SSY-LLR-001", "SSY-LLR-777", "SSY-LLR-099"})
        self.assertEqual(ignored["SSY-LLR-008"]["reasonCode"], "not_an_unknown_reference")
        self.assertEqual(ignored["SSY-LLR-777"]["reasonCode"], "unknown_id_not_in_scan")
        # The gaps keep their own status regardless of the stray decision.
        self.assertEqual(item_by_id(h, "SSY-LLR-008")["status"], "gap_no_code_anchor")
        self.assertEqual(item_by_id(h, "SSY-LLR-001")["status"], "matched")

    def test_snapshot_to_refresh_never_exported(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(orphans=["SSY-LLR-099", "SSY-LLR-013"])
        res, h = run_gen(ws, ev, decisions={"SSY-LLR-013": DISP_NEW, "SSY-LLR-099": DISP_REFRESH})
        self.assertEqual([c["observedLLRID"] for c in h["candidates"]], ["SSY-LLR-013"])
        self.assertEqual(csv_rows(Path(ws.out()))[0]["ObservedLLRID"], "SSY-LLR-013")
        self.assertEqual(item_by_id(h, "SSY-LLR-099")["status"], DISP_REFRESH)
        self.assertEqual(item_by_id(h, "SSY-LLR-099")["suggestedAction"], "refresh_doors_snapshot")
        self.assertEqual(h["counts"]["unknownSnapshotToRefresh"], 1)
        # A sole snapshot_to_refresh candidate produces an empty CSV with 0 rows.
        ws2 = Workspace(self)
        res2, h2 = run_gen(ws2, make_evidence(orphans=["SSY-LLR-099"]), decisions={"SSY-LLR-099": DISP_REFRESH})
        self.assertEqual(h2["candidates"], [])
        self.assertEqual((ws2.root / "out" / CANDIDATE_CSV_NAME).read_bytes().count(b"\r\n"), 1)

    def test_no_orphans_scenario(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(orphans=[])
        res, h = run_gen(ws, ev)
        outdir = Path(ws.out())
        self.assertEqual(h["counts"]["unknownReferences"], 0)
        self.assertEqual(h["counts"]["orphanAnnotations"], 0)
        self.assertEqual(h["counts"]["candidateRows"], 0)
        self.assertEqual(h["candidates"], [])
        self.assertEqual(csv_rows(outdir), [])
        self.assertEqual(h["review"]["applied"], [])
        self.assertEqual({it["kind"] for it in h["items"]}, {KIND_MATCHED, KIND_GAP})
        self.assertEqual(h["counts"]["matchedRequirements"], 2)
        self.assertEqual(h["counts"]["doorsGaps"], 2)
        self.assertEqual(item_by_id(h, "SSY-LLR-008")["kind"], KIND_GAP)

    def test_include_unannotated_sources_optional_never_exported(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(orphans=["SSY-LLR-099"])
        scan = make_scan(included=["include/adm.h", "src/adm_unused.c"], excluded=[])
        # default: no unannotated items
        res, h = run_gen(ws, ev, scan=scan, out="out-default")
        self.assertNotIn(KIND_UNANNOTATED, {it["kind"] for it in h["items"]})
        self.assertEqual(h["counts"]["unannotatedSources"], 0)
        ws2 = Workspace(self)
        res2, h2 = run_gen(ws2, ev, scan=scan, out="out-opt", extra={"include_unannotated_sources": True})
        self.assertEqual(h2["counts"]["unannotatedSources"], 2)
        kinds = [it["kind"] for it in h2["items"]]
        self.assertEqual(kinds[-2:], [KIND_UNANNOTATED, KIND_UNANNOTATED])
        un = [it for it in h2["items"] if it["kind"] == KIND_UNANNOTATED]
        self.assertEqual([it["id"] for it in un], ["source:include/adm.h", "source:src/adm_unused.c"])
        self.assertEqual([it["sourceFile"] for it in un], ["include/adm.h", "src/adm_unused.c"])
        self.assertEqual(un[0]["review"]["disposition"], "not_applicable")
        self.assertFalse(un[0]["exportableToCandidateCsv"])
        self.assertEqual(h2["candidates"], [])
        self.assertEqual(h2["counts"]["candidateRows"], 0)

    def test_hint_fallback_symbol_name_and_no_code(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(orphans=["SSY-LLR-013"], with_code=False)
        res, h = run_gen(ws, ev, decisions={"SSY-LLR-013": DISP_NEW})
        cand = h["candidates"][0]
        self.assertEqual(cand["suggestedTitleHint"], "sym_ssy_llr_013")
        self.assertEqual(cand["suggestedTitleHintOrigin"], "symbol_name")
        self.assertFalse(cand["suggestedTitleHintIsNormative"])
        row = csv_rows(Path(ws.out()))[0]
        self.assertEqual(row["SuggestedTitleHint"], "[code-context hint · symbol name; non-normative] sym_ssy_llr_013")


class InputVariantsTests(unittest.TestCase):
    def test_csv_decisions_with_bom_notes_and_reviewer(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(orphans=["SSY-LLR-013", "SSY-LLR-099"])
        text = (
            "ObservedLLRID,Disposition,Note,Reviewer\r\n"
            "SSY-LLR-013,new_requirement_candidate,Confirmed by requirements owner; ticket REQ-77,张三\r\n"
            "SSY-LLR-099,suspect_typo,Looks like a transposed digit; fix the annotation,李四\r\n"
        )
        res, h = run_gen(ws, ev, decisions=b"\xef\xbb\xbf" + text.encode("utf-8"))
        self.assertTrue(h["review"]["decisionsProvided"])
        self.assertEqual(h["review"]["applied"][0]["note"], "Confirmed by requirements owner; ticket REQ-77")
        self.assertEqual(h["review"]["applied"][0]["reviewer"], "张三")
        self.assertEqual([c["observedLLRID"] for c in h["candidates"]], ["SSY-LLR-013"])
        self.assertEqual(h["candidates"][0]["reviewNote"], "Confirmed by requirements owner; ticket REQ-77")
        self.assertEqual(item_by_id(h, "SSY-LLR-099")["status"], DISP_TYPO)
        row = csv_rows(Path(ws.out()))[0]
        self.assertEqual(row["ReviewDisposition"], DISP_NEW)
        self.assertIn("评审人：张三", row["Notes"])
        self.assertIn("评审备注：Confirmed by requirements owner; ticket REQ-77", row["Notes"])

    def test_json_wrapped_object_form(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(orphans=["SSY-LLR-013"])
        decisions = {
            "schema": "traceweave.doors-review-decisions/v1",
            "reviewer": "QA",
            "decisions": {"SSY-LLR-013": {"disposition": "new_requirement_candidate", "note": "reviewed against module", "reviewer": "wang"}},
        }
        res, h = run_gen(ws, ev, decisions=decisions)
        self.assertEqual(h["candidates"][0]["reviewer"], "wang")
        self.assertEqual(h["candidates"][0]["reviewNote"], "reviewed against module")
        self.assertEqual(h["review"]["applied"][0]["reviewer"], "wang")

    def test_json_list_form(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(orphans=["SSY-LLR-013", "SSY-LLR-099"])
        decisions = [{"observedLLRID": "SSY-LLR-013", "disposition": DISP_NEW, "note": "ok"}, {"requirementId": "SSY-LLR-099", "disposition": DISP_TYPO}]
        res, h = run_gen(ws, ev, decisions=decisions)
        self.assertEqual([c["observedLLRID"] for c in h["candidates"]], ["SSY-LLR-013"])
        self.assertEqual(item_by_id(h, "SSY-LLR-099")["status"], DISP_TYPO)

    def test_explicit_unreviewed_keeps_unreviewed_and_not_exported(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(orphans=["SSY-LLR-013"])
        res, h = run_gen(ws, ev, decisions={"SSY-LLR-013": "unreviewed"})
        self.assertEqual(h["candidates"], [])
        self.assertEqual(item_by_id(h, "SSY-LLR-013")["status"], DISP_UNREVIEWED)
        self.assertEqual(h["counts"]["reviewDecisionsApplied"], 1)
        self.assertEqual(h["counts"]["candidateRows"], 0)

    def test_unknown_disposition_and_duplicates_rejected(self) -> None:
        with self.assertRaises(OnboardingError) as cm:
            parse_decisions(json.dumps({"SSY-LLR-013": "typo"}).encode(), ".json")
        self.assertEqual(cm.exception.code, "E_DECISION_INVALID")
        with self.assertRaises(OnboardingError) as cm:
            parse_decisions(b'{"schema":"x","decisions":{}}', ".json")
        self.assertEqual(cm.exception.code, "E_DECISIONS_SCHEMA")
        dup_csv = b"ObservedLLRID,Disposition\nSSY-LLR-013,new_requirement_candidate\nSSY-LLR-013,suspect_typo\n"
        with self.assertRaises(OnboardingError) as cm:
            parse_decisions(dup_csv, ".csv")
        self.assertEqual(cm.exception.code, "E_DUPLICATE_DECISION")
        dup_json = b'[{"id":"SSY-LLR-013","disposition":"suspect_typo"},{"id":"SSY-LLR-013","disposition":"new_requirement_candidate"}]'
        with self.assertRaises(OnboardingError) as cm:
            parse_decisions(dup_json, ".json")
        self.assertEqual(cm.exception.code, "E_DUPLICATE_DECISION")

    def test_decisions_bad_ext_and_missing_header(self) -> None:
        with self.assertRaises(OnboardingError) as cm:
            parse_decisions(b"{}", ".txt")
        self.assertEqual(cm.exception.code, "E_DECISIONS_FORMAT")
        with self.assertRaises(OnboardingError) as cm:
            parse_decisions(b"foo,bar\n1,2\n", ".csv")
        self.assertEqual(cm.exception.code, "E_DECISIONS_CSV")
        with self.assertRaises(OnboardingError) as cm:
            parse_decisions(b"ObservedLLRID,Disposition\nSSY-LLR-013,bogus\n", ".csv")
        self.assertEqual(cm.exception.code, "E_DECISION_INVALID")


class CsvSafetyTests(unittest.TestCase):
    def test_protect_restore_roundtrip_and_guard(self) -> None:
        samples = ["=1+1", "+SUM(A1)", "-2+3", "@SUM(A1)", "\t=x", "\r\n=x", " =x", "  @x", "'already quoted", "''two", "normal", "", "SSY-LLR-013", "中文", "a=b", "x,y", 'a"b']
        for s in samples:
            protected = protect_csv_cell(s)
            self.assertEqual(restore_csv_cell(protected), s, msg=repr(s))
            self.assertFalse(protected.startswith(("=", "+", "-", "@", "\t", "\r", "\n")), msg=repr(protected))
        self.assertEqual(protect_csv_cell("=1+1"), "'=1+1")
        self.assertEqual(protect_csv_cell("'foo"), "''foo")
        self.assertEqual(protect_csv_cell("normal"), "normal")
        self.assertEqual(protect_csv_cell("@satisfies SSY-LLR-001"), "'@satisfies SSY-LLR-001")

    def test_malicious_ids_and_texts_never_become_formulas_and_json_stays_raw(self) -> None:
        ws = Workspace(self)
        evil_id = "=HYPERLINK(\"http://invalid.example\",\"click\")"
        evil_module = "=1+1"
        ev = make_evidence(requirements=["SSY-LLR-001"], linked=["SSY-LLR-001"], gaps=[], orphans=[evil_id])
        # One matched requirement whose module is the formula-looking name, so it is the unique module.
        code, anchor, tag = _brief_code("evil_symbol", "=1+1 is not a formula here")
        ev["requirements"][0]["source"]["module"] = evil_module
        ev["codeLocations"].append(make_location("SSY-LLR-001", "src/evil.c", "evil_symbol", tag, anchor, "loc-9001", "linked"))
        ev["codeContents"]["src/evil.c"] = code
        scan = make_scan(config="=cfg+1")
        decisions_list = [{"observedLLRID": evil_id, "disposition": DISP_NEW, "note": "=cmd|' /C calc'!A0", "reviewer": "=reviewer"}]
        res, h = run_gen(ws, ev, scan=scan, decisions=decisions_list)
        self.assertEqual(h["candidates"][0]["observedLLRID"], evil_id)
        self.assertFalse(h["candidates"][0]["candidateId"].startswith("="))
        self.assertTrue(h["candidates"][0]["candidateId"].startswith("CAND-"))
        self.assertEqual(h["candidates"][0]["doorsTargetModule"], evil_module)
        self.assertEqual(h["candidates"][0]["reviewNote"], "=cmd|' /C calc'!A0")
        outdir = Path(ws.out())
        raw_rows = csv_rows(outdir)
        row = raw_rows[0]
        for col in ("ObservedLLRID", "DOORSTargetModule", "SourceConfig", "SuggestedTitleHint", "Notes", "CandidateID"):
            self.assertFalse(row[col].startswith(("=", "+", "-", "@", "\t", "\r")), msg=(col, row[col]))
        self.assertTrue(row["ObservedLLRID"].startswith("'="))
        self.assertEqual(restore_csv_cell(row["ObservedLLRID"]), evil_id)
        self.assertEqual(restore_csv_cell(row["DOORSTargetModule"]), evil_module)
        self.assertEqual(restore_csv_cell(row["SourceConfig"]), "=cfg+1")
        self.assertEqual(row["ProposedRequirementText"], "")
        # canonical JSON keeps the raw text.
        handoff = json.loads((outdir / HANDOFF_JSON_NAME).read_text(encoding="utf-8"))
        self.assertEqual(handoff["candidates"][0]["observedLLRID"], evil_id)
        self.assertEqual(handoff["candidates"][0]["doorsTargetModule"], evil_module)


class RobustnessAndOutputTests(unittest.TestCase):
    def test_duplicate_sites_deduplicated(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(orphans=["SSY-LLR-013"])
        loc = [l for l in ev["codeLocations"] if l["status"] == "orphan"][0]
        ev["codeLocations"].append(dict(loc))
        ev["codeLocations"].append(dict(loc, uid="loc-dup-2"))
        ev["orphans"] = [l for l in ev["codeLocations"] if l["status"] == "orphan"]
        ev["stats"]["orphanReferences"] = 3
        ev["stats"]["totalAnnotations"] = len(ev["codeLocations"])
        res, h = run_gen(ws, ev, decisions={"SSY-LLR-013": DISP_NEW})
        self.assertEqual(h["counts"]["sitesDeduplicated"], 2)
        self.assertEqual(h["counts"]["unknownSites"], 1)
        self.assertEqual(h["counts"]["annotations"], 3)  # 2 linked + 1 deduplicated orphan location
        self.assertEqual(len(item_by_id(h, "SSY-LLR-013")["sites"]), 1)
        self.assertEqual(len(h["candidates"]), 1)
        self.assertEqual(len(csv_rows(Path(ws.out()))), 1)

    def test_multi_site_candidate_alignment(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(orphans=["SSY-LLR-013"])
        loc = [l for l in ev["codeLocations"] if l["status"] == "orphan"][0]
        code2, anchor2, tag2 = _brief_code("sym_second_site", "Second site brief.", "SSY-LLR-013")
        ev["codeContents"]["src/second.c"] = code2
        ev["codeLocations"].append(make_location("SSY-LLR-013", "src/second.c", "sym_second_site", tag2, anchor2, "loc-0013b", "orphan"))
        ev["orphans"].append(ev["codeLocations"][-1])
        res, h = run_gen(ws, ev, decisions={"SSY-LLR-013": DISP_NEW})
        cand = h["candidates"][0]
        self.assertEqual(cand["evidenceFile"], "src/second.c | src/sym_ssy_llr_013.c")
        self.assertEqual(cand["evidenceLine"], f"{tag2} | 4")
        self.assertEqual(cand["evidenceSymbol"], "sym_second_site | sym_ssy_llr_013")
        row = csv_rows(Path(ws.out()))[0]
        self.assertEqual(row["EvidenceFile"], "src/second.c | src/sym_ssy_llr_013.c")
        self.assertEqual(row["AnnotationEvidence"], "'@satisfies SSY-LLR-013 | @satisfies SSY-LLR-013")
        self.assertEqual(restore_csv_cell(row["AnnotationEvidence"]), "@satisfies SSY-LLR-013 | @satisfies SSY-LLR-013")
        self.assertEqual(len(cand["sites"]), 2)

    def test_missing_or_malformed_fields_fail_without_output(self) -> None:
        cases = []
        base_ev = make_evidence()
        base_scan = make_scan()
        # scan schema
        bad = make_scan(); bad.pop("schemaVersion"); cases.append(("scan", bad, base_ev, "E_SCAN_SCHEMA"))
        bad = make_scan(); bad["includedSources"] = "nope"; cases.append(("scan", bad, base_ev, "E_SCAN_INVALID"))
        bad = make_scan(); bad["includedSources"].append(dict(bad["excludedSources"][0], included=True)); cases.append(("scan", bad, base_ev, "E_SCAN_INCONSISTENT"))
        bad = make_scan(); bad["includedSources"][0].pop("file"); cases.append(("scan", bad, base_ev, "E_SCAN_SOURCE_INVALID"))
        # evidence
        bad = make_evidence(); bad.pop("codeLocations"); cases.append(("ev", base_scan, bad, "E_EVIDENCE_INVALID"))
        bad = make_evidence(); bad.pop("requirements"); cases.append(("ev", base_scan, bad, "E_EVIDENCE_INVALID"))
        bad = make_evidence(); bad["codeLocations"][0]["status"] = "weird"; cases.append(("ev", base_scan, bad, "E_EVIDENCE_INVALID"))
        bad = make_evidence(); bad["codeLocations"][0]["requirementId"] = "SSY-LLR-404"; cases.append(("ev", base_scan, bad, "E_EVIDENCE_INCONSISTENT"))
        bad = make_evidence(); bad["codeLocations"][0]["tagLine"] = "x"; cases.append(("ev", base_scan, bad, "E_EVIDENCE_INVALID"))
        bad = make_evidence(); bad["codeLocations"][0]["requirementId"] = "SSY-LLR-001\n=cmd"; cases.append(("ev", base_scan, bad, "E_ID_INVALID"))
        bad = make_evidence(); bad["requirements"].append(make_requirement("SSY-LLR-001")); cases.append(("ev", base_scan, bad, "E_EVIDENCE_INCONSISTENT"))
        for i, (kind, scan, ev, code) in enumerate(cases):
            with self.subTest(i=i, code=code):
                ws = Workspace(self)
                with self.assertRaises(OnboardingError) as cm:
                    run_gen(ws, ev, scan=scan)
                self.assertEqual(cm.exception.code, code)
                self.assertFalse((ws.root / "out").exists())
        # orphan referencing a requirement that is actually present with orphan status: inconsistent
        ws = Workspace(self)
        bad = make_evidence()
        bad["codeLocations"].append(make_location("SSY-LLR-001", "src/xx.c", "xx", 2, 3, "loc-dup-req", "orphan"))
        with self.assertRaises(OnboardingError) as cm:
            run_gen(ws, bad)
        self.assertEqual(cm.exception.code, "E_EVIDENCE_INCONSISTENT")

    def test_nonfinite_json_rejected(self) -> None:
        ws = Workspace(self)
        ev_text = json.dumps(make_evidence()).replace('"stats"', '"x": NaN, "stats"', 1)
        ep = ws.write_bytes("bad.json", ev_text.encode())
        sp = ws.write_json("scan.json", make_scan())
        with self.assertRaises(OnboardingError) as cm:
            generate_bundle(scan_path=sp, evidence_path=ep, out_path=ws.out(), generated_at=STAMP)
        self.assertEqual(cm.exception.code, "E_JSON_INVALID")
        self.assertFalse(Path(ws.out()).exists())

    def test_output_not_overwritten_and_no_temp_residue(self) -> None:
        ws = Workspace(self)
        ev = make_evidence()
        sp = ws.write_json("scan.json", make_scan())
        ep = ws.write_json("evidence.json", ev)
        out = Path(ws.out())
        out.mkdir()
        sentinel = out / "sentinel.txt"
        sentinel.write_text("keep", encoding="utf-8")
        with self.assertRaises(OnboardingError) as cm:
            generate_bundle(scan_path=sp, evidence_path=ep, out_path=str(out), generated_at=STAMP)
        self.assertEqual(cm.exception.code, "E_OUTPUT_EXISTS")
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["sentinel.txt"])
        self.assertEqual(sorted(p.name for p in ws.root.iterdir()), ["evidence.json", "out", "scan.json"])
        # fail after temp dir creation? invalid decisions are parsed before writing; check no tmp remains
        bad_dec = ws.write_bytes("decisions.csv", b"not,a,header\n")
        with self.assertRaises(OnboardingError):
            generate_bundle(scan_path=sp, evidence_path=ep, out_path=ws.out("out2"), decisions_path=bad_dec, generated_at=STAMP)
        self.assertFalse((ws.root / "out2").exists())
        self.assertEqual([p.name for p in ws.root.iterdir() if p.name.startswith(".tw-onboarding-tmp-")], [])

    def test_generated_at_validation_and_determinism(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(orphans=["SSY-LLR-013", "SSY-LLR-099"])
        decisions = {"SSY-LLR-013": DISP_NEW, "SSY-LLR-099": DISP_TYPO}
        run_gen(ws, ev, decisions=decisions, out="a", stamp=STAMP)
        run_gen(ws, ev, decisions=decisions, out="b", stamp=STAMP)
        for name in (HANDOFF_JSON_NAME, CANDIDATE_CSV_NAME, INTAKE_MD_NAME, CHECKLIST_MD_NAME):
            self.assertEqual((ws.root / "a" / name).read_bytes(), (ws.root / "b" / name).read_bytes(), msg=name)
        for bad_stamp in ("not-a-time", "2026-12-17 06:00:00", "2026-13-40T06:00:00Z", "2026-12-17T06:00:00+08:00"):
            with self.subTest(stamp=bad_stamp):
                with self.assertRaises(OnboardingError) as cm:
                    run_gen(ws, ev, out="c-" + str(abs(hash(bad_stamp))), stamp=bad_stamp)
                self.assertEqual(cm.exception.code, "E_GENERATED_AT")
        ws2 = Workspace(self)
        res, h = run_gen(ws2, ev, out="now")
        self.assertRegex(h["generatedAt"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def test_document_hashes_and_contract_fields(self) -> None:
        ws = Workspace(self)
        ev = make_evidence(orphans=["SSY-LLR-013", "SSY-LLR-099"])
        res, h = run_gen(ws, ev, decisions={"SSY-LLR-013": DISP_NEW, "SSY-LLR-099": DISP_TYPO})
        outdir = Path(ws.out())
        self.assertEqual(sorted(p.name for p in outdir.iterdir()), sorted([HANDOFF_JSON_NAME, CANDIDATE_CSV_NAME, INTAKE_MD_NAME, CHECKLIST_MD_NAME]))
        self.assertEqual(h["candidateCsv"]["sha256"], hashlib.sha256((outdir / CANDIDATE_CSV_NAME).read_bytes()).hexdigest())
        self.assertEqual(h["candidateCsv"]["rowCount"], 1)
        self.assertEqual(h["candidateCsv"]["statusValue"], CANDIDATE_STATUS)
        doc_files = {d["path"]: d for d in h["documents"]["files"]}
        self.assertEqual(set(doc_files), {INTAKE_MD_NAME, CHECKLIST_MD_NAME})
        for name, meta in doc_files.items():
            raw = (outdir / name).read_bytes()
            self.assertEqual(meta["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(meta["bytes"], len(raw))
        self.assertEqual(h["documents"]["intakeInstructions"], INTAKE_MD_NAME)
        # Required contract fields.
        for key in ("schema", "generatedAt", "project", "scope", "counts", "items", "candidates", "review", "instructions", "inputs", "doorsSnapshot", "candidateCsv", "documents"):
            self.assertIn(key, h)
        scope = h["scope"]
        self.assertEqual(scope["config"], "adm-ext-diag")
        self.assertIn("adm.h", " ".join(scope["includedSources"]))
        self.assertEqual(len(scope["excludedSources"]), 2)
        self.assertEqual(scope["excludedSources"][0]["annotationHintCount"], 1)  # tests first by natural path? tests vs tools: 'tests' < 'tools'
        self.assertEqual(h["project"]["name"], "Synthetic Handoff Fixture")
        self.assertTrue(h["instructions"]["readOnly"])
        self.assertFalse(h["instructions"]["writesBackToDoors"])
        self.assertFalse(h["instructions"]["autoCreatesRequirements"])
        self.assertEqual([d["value"] for d in h["review"]["dispositions"]], [DISP_NEW, DISP_TYPO, DISP_REFRESH])
        self.assertEqual([d["exportable"] for d in h["review"]["dispositions"]], [True, False, False])
        self.assertEqual(h["review"]["exportableValues"], [DISP_NEW])
        self.assertEqual(h["review"]["defaultDisposition"], DISP_UNREVIEWED)
        for it in h["items"]:
            for field in ("id", "kind", "kindLabel", "summary", "reason", "recommendedAction", "priority", "status", "statusLabel", "suggestedAction", "sites", "review"):
                self.assertIn(field, it, msg=(it["id"], field))
        # Intake guide wording and candidate reference.
        guide = (outdir / INTAKE_MD_NAME).read_text(encoding="utf-8")
        checklist = (outdir / CHECKLIST_MD_NAME).read_text(encoding="utf-8")
        for phrase in ("PROPOSED_NOT_APPROVED", "ProposedRequirementText", "CAND-SSY-LLR-013", "不是可导入 DOORS 的文件", "不自动写回", "不伪造", "受控", "重新导出"):
            self.assertIn(phrase, guide)
        self.assertNotIn("CAND-SSY-LLR-099", guide)  # typo is not a candidate
        for phrase in ("DRAFT / TBD", "CAND-SSY-LLR-013", "handoff-review-checklist"):
            self.assertIn(phrase, checklist if phrase != "handoff-review-checklist" else guide)
        # Empty-candidate guide must clearly say zero.
        ws2 = Workspace(self)
        run_gen(ws2, ev, out="empty")
        guide2 = (ws2.root / "empty" / INTAKE_MD_NAME).read_text(encoding="utf-8")
        self.assertIn("0 数据行", guide2)
        chk2 = (ws2.root / "empty" / CHECKLIST_MD_NAME).read_text(encoding="utf-8")
        self.assertIn("candidates` 为空", chk2)

    def test_cli_success_and_failure_exit_codes(self) -> None:
        ws = Workspace(self)
        sp = ws.write_json("scan.json", make_scan())
        ep = ws.write_json("evidence.json", make_evidence(orphans=["SSY-LLR-013"]))
        dp = ws.write_json("dec.json", {"SSY-LLR-013": DISP_NEW})
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ONBOARDING_DIR)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        cmd = [sys.executable, "-m", "tw_onboarding", "--scan", sp, "--evidence", ep, "--decisions", dp, "--out", ws.out("cliout"), "--generated-at", STAMP]
        p = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=str(ws.root))
        self.assertEqual(p.returncode, 0, msg=p.stderr)
        self.assertIn("OK:", p.stdout)
        self.assertTrue((ws.root / "cliout" / HANDOFF_JSON_NAME).exists())
        # Running again against the same directory fails non-zero and does not overwrite.
        p2 = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=str(ws.root))
        self.assertNotEqual(p2.returncode, 0)
        self.assertIn("E_OUTPUT_EXISTS", p2.stderr)
        # Missing evidence file -> non-zero, no traceback, no output dir.
        cmd3 = [sys.executable, "-m", "tw_onboarding", "--scan", sp, "--evidence", str(ws.root / "nope.json"), "--out", ws.out("cliout3"), "--generated-at", STAMP]
        p3 = subprocess.run(cmd3, capture_output=True, text=True, env=env, cwd=str(ws.root))
        self.assertNotEqual(p3.returncode, 0)
        self.assertIn("error:", p3.stderr)
        self.assertNotIn("Traceback", p3.stderr)
        self.assertFalse((ws.root / "cliout3").exists())
        self.assertEqual(sorted(p.name for p in ws.root.iterdir()), ["cliout", "dec.json", "evidence.json", "scan.json"])


if __name__ == "__main__":
    unittest.main()
