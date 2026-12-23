"""Contract tests for the read-only coverage & gap workbench (R4).

Run from the repository root with::

    PYTHONPATH=platform python3 -m unittest discover -s platform/tests -t platform -q

Pure derivation tests use the real synthetic demo models shipped in the repo
(base-only, extended with hierarchy, and the GTest demo).  API tests mount the
real service/HTTP stack on an ephemeral loopback port with a fake ingestion
pipeline that publishes a copy of the real demo extended model.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import quote

PLATFORM_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PLATFORM_ROOT.parent
if str(PLATFORM_ROOT) not in sys.path:
    sys.path.insert(0, str(PLATFORM_ROOT))

from traceweave_platform.coverage import (  # noqa: E402
    SCHEMA_VERSION,
    CoverageError,
    derive_coverage_workbench,
)

try:  # `-t platform` discovery (imports as tests.test_coverage)
    from .fakes import FakePipeline, requirement_payload
    from .test_platform import PlatformCase
except ImportError:  # pragma: no cover - direct discovery from platform/tests
    from fakes import FakePipeline, requirement_payload  # type: ignore[no-redef]
    from test_platform import PlatformCase  # type: ignore[no-redef]

BASE_PATH = REPO_ROOT / "engine" / "build" / "demo" / "trace-model.json"
EXTENDED_PATH = REPO_ROOT / "hierarchy" / "build" / "demo" / "trace-model.extended.json"
GTEST_PATH = REPO_ROOT / "engine" / "build" / "gtest-demo" / "trace-model.json"
BASE_MODEL = json.loads(BASE_PATH.read_text(encoding="utf-8"))
EXTENDED_MODEL = json.loads(EXTENDED_PATH.read_text(encoding="utf-8"))
GTEST_MODEL = json.loads(GTEST_PATH.read_text(encoding="utf-8"))


def clone(value):
    return copy.deepcopy(value)


def derive(model, **kwargs):
    return derive_coverage_workbench(model, **kwargs)


def row(result, rid):
    for item in result["rows"]:
        if item["id"] == rid:
            return item
    raise AssertionError(f"row missing: {rid}")


def all_rows_extended():
    return derive(EXTENDED_MODEL, limit=200)


class DerivationFromRealModelsTests(unittest.TestCase):
    maxDiff = None

    def test_extended_demo_summary_matches_real_model_exactly(self):
        """
        @verifies TW-LLR-067
        @verifies TW-LLR-068
        @verifies TW-LLR-069
        @verifies TW-LLR-070
        """
        result = derive(EXTENDED_MODEL)
        self.assertEqual(result["schemaVersion"], SCHEMA_VERSION)
        self.assertEqual(result["schemaVersion"], "traceweave.coverage-workbench/v1")
        self.assertEqual(result["sourceModel"]["baseline"], "ADM-SYNTHETIC-1.0")
        self.assertTrue(result["sourceModel"]["demo"])
        self.assertIn("ADM", result["sourceModel"]["projectName"])
        self.assertEqual(result["sourceModel"]["generatedAt"], EXTENDED_MODEL["generatedAt"])
        s = result["summary"]
        self.assertEqual(s["totalRequirements"], 24)
        self.assertEqual(s["byLevel"], {"TOP": 4, "HLR": 8, "LLR": 12})
        self.assertEqual(s["lowLevel"], {"total": 12, "annotated": 10, "gaps": 2, "coveragePct": 83.3})
        self.assertEqual(s["validLocations"], 14)
        self.assertEqual(s["totalAnnotations"], 15)
        self.assertEqual(s["orphanReferences"], 1)
        self.assertEqual(s["orphanIds"], 1)
        self.assertEqual(s["issues"], 1)
        self.assertEqual(
            s["hierarchy"],
            {"available": True, "status": "present", "links": 25, "traceGaps": 1, "issues": 0, "requirements": 24},
        )
        self.assertEqual(s["testEvidence"]["status"], "not-collected")
        self.assertIn("未包含", s["testEvidence"]["note"])
        self.assertEqual(
            s["counts"],
            {"all": 24, "annotated": 10, "gaps": 2, "orphanReferences": 1, "traceabilityGaps": 1},
        )
        self.assertEqual(s["disclaimer"], "标注覆盖≠验证通过；只读分析，不是适航批准")
        self.assertNotIn("qualityScore", json.dumps(result))
        self.assertNotIn("complianceRate", json.dumps(result))

    def test_rows_are_deterministic_top_hlr_llr_then_id_and_carry_independent_flags(self):
        """
        @verifies TW-LLR-067
        @verifies TW-LLR-070
        @verifies TW-LLR-072
        """
        result = derive(EXTENDED_MODEL, limit=200)
        self.assertEqual(len(result["rows"]), 24)
        levels = [r["level"] for r in result["rows"]]
        self.assertEqual(levels[:4], ["TOP"] * 4)
        self.assertEqual(levels[4:12], ["HLR"] * 8)
        self.assertEqual(levels[12:], ["LLR"] * 12)
        self.assertEqual([r["id"] for r in result["rows"][:4]], [f"SSY-TOP-{i:03d}" for i in range(1, 5)])
        self.assertEqual([r["id"] for r in result["rows"][12:]], [f"SSY-LLR-{i:03d}" for i in range(1, 13)])
        for item in result["rows"]:
            if item["level"] != "LLR":
                self.assertFalse(item["annotated"])
                self.assertFalse(item["hasGap"])
                self.assertEqual(item["codeAnchorCount"], 0)
            if item["hasGap"]:
                self.assertFalse(item["annotated"])
                self.assertEqual(item["codeAnchorCount"], 0)
                self.assertEqual(item["gapReason"], "no-code-anchor")
            if item["annotated"]:
                self.assertGreaterEqual(item["codeAnchorCount"], 1)
                self.assertIsNone(item["gapReason"])
        gap_ids = [r["id"] for r in result["rows"] if r["hasGap"]]
        self.assertEqual(gap_ids, ["SSY-LLR-008", "SSY-LLR-009"])
        self.assertEqual(row(result, "SSY-LLR-003")["title"], "压力高度 ISA 解算与四舍五入")
        self.assertEqual(row(result, "SSY-LLR-003")["status"], "Approved")
        self.assertEqual(row(result, "SSY-LLR-003")["module"], "SSY_LowLevelRequirements")
        self.assertEqual(row(result, "SSY-LLR-003")["baseline"], "ADM-SYNTHETIC-1.0")
        self.assertIsNone(row(result, "SSY-LLR-003")["testEvidence"])

    def test_multi_anchor_requirement_counts_every_valid_anchor(self):
        """
        @verifies TW-LLR-067
        """
        result = all_rows_extended()
        for rid, count in (("SSY-LLR-003", 2), ("SSY-LLR-004", 2), ("SSY-LLR-005", 2), ("SSY-LLR-001", 1)):
            item = row(result, rid)
            self.assertEqual(item["codeAnchorCount"], count, rid)
            self.assertEqual(len(item["anchors"]), count)
            self.assertTrue(item["annotated"])
            for anchor in item["anchors"]:
                self.assertIn("file", anchor)
                self.assertIn("symbol", anchor)
                self.assertIn("evidence", anchor)
                self.assertIn("@satisfies", anchor["evidence"])
        # 10 annotated LLR hold 14 valid anchors, none double-counted.
        self.assertEqual(sum(r["codeAnchorCount"] for r in result["rows"]), 14)

    def test_orphans_are_separate_grouped_references_not_requirement_rows(self):
        """
        @verifies TW-LLR-068
        """
        result = all_rows_extended()
        ids = [r["id"] for r in result["rows"]]
        self.assertNotIn("SSY-LLR-099", ids)
        self.assertEqual(result["orphanReferences"], [
            {
                "id": "SSY-LLR-099",
                "referenceCount": 1,
                "references": [
                    {
                        "file": "src/adm_health.c",
                        "symbol": "adm_fault_count_clear",
                        "line": 42,
                        "uid": "loc-0010",
                        "evidence": "@satisfies SSY-LLR-099",
                    }
                ],
                "note": result["orphanReferences"][0]["note"],
            }
        ])
        self.assertIn("不是需求行", result["orphanReferences"][0]["note"])
        # grouping: two references to the same unknown ID count as 2 references, 1 ID.
        model = clone(EXTENDED_MODEL)
        model["orphans"].append(dict(model["orphans"][0], uid="loc-9999", line=99, symbol="another_symbol"))
        model["codeLocations"].append(dict(next(l for l in model["codeLocations"] if l["status"] == "orphan"), uid="loc-9999"))
        grouped = derive(model)
        self.assertEqual(grouped["summary"]["orphanReferences"], 2)
        self.assertEqual(grouped["summary"]["orphanIds"], 1)
        self.assertEqual(grouped["summary"]["lowLevel"], result["summary"]["lowLevel"])
        self.assertEqual(grouped["summary"]["totalRequirements"], 24)
        self.assertEqual(grouped["orphanReferences"][0]["referenceCount"], 2)
        self.assertEqual(len(grouped["orphanReferences"][0]["references"]), 2)
        self.assertEqual([r["id"] for r in grouped["rows"]], ids)

    def test_hierarchy_trace_gap_is_hlr_only_and_does_not_change_llr_coverage(self):
        """
        @verifies TW-LLR-069
        """
        result = all_rows_extended()
        self.assertEqual(result["traceabilityGaps"], [
            {
                "requirementId": "SSY-HLR-008",
                "level": "HLR",
                "title": "维护诊断记录与趋势上报",
                "missing": "downstream",
                "kind": "missing-downstream",
                "reason": "no-downstream-trace-link",
                "message": "SSY-HLR-008（HLR）缺少下游追溯链接",
            }
        ])
        hlr = row(result, "SSY-HLR-008")
        self.assertTrue(hlr["hierarchy"]["hasTraceabilityGap"])
        self.assertEqual(hlr["hierarchy"]["gapKinds"], ["missing-downstream"])
        self.assertEqual(hlr["hierarchy"]["upstream"], ["SSY-TOP-004"])
        self.assertEqual(hlr["hierarchy"]["downstream"], [])
        self.assertFalse(hlr["annotated"])
        self.assertFalse(hlr["hasGap"])
        self.assertEqual(row(result, "SSY-LLR-001")["hierarchy"]["upstream"], ["SSY-HLR-001"])
        self.assertEqual(result["summary"]["lowLevel"], {"total": 12, "annotated": 10, "gaps": 2, "coveragePct": 83.3})

    def test_base_only_marks_hierarchy_not_present_not_zero_gaps(self):
        """
        @verifies TW-LLR-069
        """
        result = derive(BASE_MODEL)
        s = result["summary"]
        self.assertEqual(s["totalRequirements"], 12)
        self.assertEqual(s["byLevel"], {"TOP": 0, "HLR": 0, "LLR": 12})
        self.assertEqual(s["lowLevel"], {"total": 12, "annotated": 10, "gaps": 2, "coveragePct": 83.3})
        self.assertEqual(s["validLocations"], 14)
        self.assertEqual(s["totalAnnotations"], 15)
        self.assertEqual(s["orphanReferences"], 1)
        self.assertEqual(s["issues"], 1)
        self.assertEqual(s["hierarchy"]["available"], False)
        self.assertEqual(s["hierarchy"]["status"], "not-present")
        self.assertEqual(s["hierarchy"]["message"], "未提供层间数据")
        self.assertIsNone(s["hierarchy"]["traceGaps"])
        self.assertIsNone(s["hierarchy"]["links"])
        self.assertIsNone(s["hierarchy"]["issues"])
        self.assertIsNone(s["counts"]["traceabilityGaps"])
        self.assertEqual(result["traceabilityGaps"], [])
        self.assertTrue(all(r["hierarchy"] is None for r in result["rows"]))
        self.assertTrue(any("未提供层间数据" in text for text in result["limitations"]))
        base_view = derive(BASE_MODEL, view="traceability-gaps")
        self.assertEqual(base_view["rows"], [])
        self.assertEqual(base_view["page"]["total"], 0)
        self.assertFalse(base_view["summary"]["hierarchy"]["available"])
        # an empty overlay is also "not provided", never "zero gaps"
        empty = clone(EXTENDED_MODEL)
        empty["hierarchy"] = {"schemaVersion": "traceweave.hierarchy/v1", "requirements": [], "links": [], "traceGaps": [], "issues": []}
        self.assertFalse(derive(empty)["summary"]["hierarchy"]["available"])

    def test_test_evidence_not_collected_is_not_zero_or_hundred_percent(self):
        """
        @verifies TW-LLR-070
        """
        result = derive(EXTENDED_MODEL)
        evidence = result["summary"]["testEvidence"]
        self.assertEqual(set(evidence), {"status", "note"})
        self.assertEqual(evidence["status"], "not-collected")
        self.assertNotIn("passRate", json.dumps(result))
        self.assertNotIn("passRate", json.dumps(evidence))
        self.assertTrue(any("口径 E" in text for text in result["notes"]))
        self.assertTrue(any("未采集/不适用" in text for text in result["limitations"]))

    def test_gtest_model_exposes_optional_execution_counts_without_pass_rate(self):
        """
        @verifies TW-LLR-070
        """
        result = derive(GTEST_MODEL)
        evidence = result["summary"]["testEvidence"]
        self.assertEqual(evidence["status"], "available")
        self.assertEqual(evidence["cases"], len(GTEST_MODEL["testCases"]))
        self.assertEqual(evidence["runs"], len(GTEST_MODEL["testRuns"]))
        self.assertEqual(evidence["acceptedRuns"], sum(1 for r in GTEST_MODEL["testRuns"] if r.get("accepted") is True))
        self.assertEqual(evidence["snapshotId"], "gtest-demo-20261217")
        self.assertNotIn("passRate", json.dumps(result))
        self.assertIn("不代表验证通过", evidence["note"])
        self.assertEqual(result["summary"]["lowLevel"]["total"], len(GTEST_MODEL["requirements"]))

    def test_all_output_is_strict_json_serializable(self):
        """
        @verifies TW-LLR-076
        """
        for model in (EXTENDED_MODEL, BASE_MODEL, GTEST_MODEL):
            encoded = json.dumps(derive(model), ensure_ascii=False, allow_nan=False)
            self.assertEqual(json.loads(encoded)["schemaVersion"], SCHEMA_VERSION)


class FilterPaginationAndScaleTests(unittest.TestCase):
    maxDiff = None

    def test_views_select_the_correct_requirement_rows(self):
        """
        @verifies TW-LLR-068
        @verifies TW-LLR-069
        @verifies TW-LLR-072
        """
        annotated = derive(EXTENDED_MODEL, view="annotated")
        self.assertEqual(annotated["page"]["total"], 10)
        self.assertEqual(annotated["page"]["returned"], 10)
        self.assertTrue(all(r["annotated"] and r["level"] == "LLR" for r in annotated["rows"]))
        self.assertEqual(annotated["orphanReferences"], [])
        self.assertEqual(annotated["traceabilityGaps"], [])
        gaps = derive(EXTENDED_MODEL, view="gaps")
        self.assertEqual([r["id"] for r in gaps["rows"]], ["SSY-LLR-008", "SSY-LLR-009"])
        self.assertTrue(all(r["hasGap"] and not r["annotated"] for r in gaps["rows"]))
        self.assertEqual(gaps["summary"], annotated["summary"])
        orphan = derive(EXTENDED_MODEL, view="orphan-references")
        self.assertEqual(orphan["rows"], [])
        self.assertEqual(orphan["page"]["total"], 0)
        self.assertEqual([o["id"] for o in orphan["orphanReferences"]], ["SSY-LLR-099"])
        self.assertEqual(orphan["traceabilityGaps"], [])
        trace = derive(EXTENDED_MODEL, view="traceability-gaps")
        self.assertEqual([r["id"] for r in trace["rows"]], ["SSY-HLR-008"])
        self.assertEqual(trace["rows"][0]["level"], "HLR")
        self.assertEqual([g["requirementId"] for g in trace["traceabilityGaps"]], ["SSY-HLR-008"])
        self.assertEqual(trace["orphanReferences"], [])
        self.assertEqual(trace["summary"]["lowLevel"]["coveragePct"], 83.3)
        everything = derive(EXTENDED_MODEL, view="all")
        self.assertEqual(len(everything["rows"]), 24)
        self.assertEqual(len(everything["orphanReferences"]), 1)
        self.assertEqual(len(everything["traceabilityGaps"]), 1)

    def test_query_is_trimmed_case_insensitive_and_searches_id_title_text(self):
        """
        @verifies TW-LLR-072
        """
        by_id = derive(EXTENDED_MODEL, query="  ssy-llr-003  ")
        self.assertEqual([r["id"] for r in by_id["rows"]], ["SSY-LLR-003"])
        self.assertEqual(by_id["filters"]["query"], "ssy-llr-003")
        by_title = derive(EXTENDED_MODEL, query="采样时间戳新鲜度")
        self.assertIn("SSY-LLR-001", [r["id"] for r in by_title["rows"]])
        by_text = derive(EXTENDED_MODEL, query="ADM_SAMPLE_MAX_AGE_MS")
        self.assertIn("SSY-LLR-001", [r["id"] for r in by_text["rows"]])
        by_title_case = derive(EXTENDED_MODEL, query="aDm")
        self.assertGreaterEqual(by_title_case["page"]["total"], 1)
        none = derive(EXTENDED_MODEL, query="不存在的关键字-xyz")
        self.assertEqual(none["rows"], [])
        self.assertEqual(none["page"], {"total": 0, "limit": 100, "offset": 0, "returned": 0, "hasMore": False})
        self.assertEqual(none["orphanReferences"], [])
        self.assertEqual(none["traceabilityGaps"], [])
        self.assertEqual(none["summary"]["totalRequirements"], 24)
        blank = derive(EXTENDED_MODEL, query="   ")
        self.assertEqual(blank["page"]["total"], 24)

    def test_query_filters_separate_orphan_and_trace_gap_collections(self):
        """
        @verifies TW-LLR-068
        @verifies TW-LLR-069
        @verifies TW-LLR-072
        """
        orphan = derive(EXTENDED_MODEL, query="SRC/ADM_HEALTH.C")
        self.assertEqual(orphan["rows"], [])
        self.assertEqual([o["id"] for o in orphan["orphanReferences"]], ["SSY-LLR-099"])
        by_evidence = derive(EXTENDED_MODEL, view="orphan-references", query="099")
        self.assertEqual(len(by_evidence["orphanReferences"]), 1)
        no_orphan = derive(EXTENDED_MODEL, view="orphan-references", query="SSY-LLR-001")
        self.assertEqual(no_orphan["orphanReferences"], [])
        trace = derive(EXTENDED_MODEL, view="traceability-gaps", query="missing-downstream")
        self.assertEqual(trace["rows"], [])
        self.assertEqual(len(trace["traceabilityGaps"]), 1)
        trace_by_title = derive(EXTENDED_MODEL, query="趋势上报")
        self.assertEqual([g["requirementId"] for g in trace_by_title["traceabilityGaps"]], ["SSY-HLR-008"])
        self.assertEqual([r["id"] for r in trace_by_title["rows"]], ["SSY-HLR-008"])

    def test_level_filter_applies_to_rows_and_trace_gaps_but_not_orphans(self):
        """
        @verifies TW-LLR-068
        @verifies TW-LLR-069
        @verifies TW-LLR-072
        """
        self.assertEqual(derive(EXTENDED_MODEL, level="TOP")["page"]["total"], 4)
        self.assertEqual(derive(EXTENDED_MODEL, level="HLR")["page"]["total"], 8)
        self.assertEqual(derive(EXTENDED_MODEL, level="LLR")["page"]["total"], 12)
        self.assertEqual(derive(EXTENDED_MODEL, view="annotated", level="HLR")["rows"], [])
        self.assertEqual(derive(EXTENDED_MODEL, view="gaps", level="LLR")["page"]["total"], 2)
        trace_hlr = derive(EXTENDED_MODEL, view="traceability-gaps", level="HLR")
        self.assertEqual([r["id"] for r in trace_hlr["rows"]], ["SSY-HLR-008"])
        self.assertEqual(len(trace_hlr["traceabilityGaps"]), 1)
        trace_llr = derive(EXTENDED_MODEL, view="traceability-gaps", level="LLR")
        self.assertEqual(trace_llr["rows"], [])
        self.assertEqual(trace_llr["traceabilityGaps"], [])
        orphan_with_level = derive(EXTENDED_MODEL, view="orphan-references", level="TOP")
        self.assertEqual(orphan_with_level["rows"], [])
        self.assertEqual(len(orphan_with_level["orphanReferences"]), 1)

    def test_pagination_limit_offset_has_more_and_metadata(self):
        """
        @verifies TW-LLR-072
        """
        first = derive(EXTENDED_MODEL, limit=5)
        self.assertEqual([r["id"] for r in first["rows"]], [f"SSY-TOP-{i:03d}" for i in range(1, 5)] + ["SSY-HLR-001"])
        self.assertEqual(first["page"], {"total": 24, "limit": 5, "offset": 0, "returned": 5, "hasMore": True})
        self.assertEqual(first["filters"], {"view": "all", "query": "", "level": None, "limit": 5, "offset": 0})
        last = derive(EXTENDED_MODEL, limit=5, offset=20)
        self.assertEqual([r["id"] for r in last["rows"]], ["SSY-LLR-009", "SSY-LLR-010", "SSY-LLR-011", "SSY-LLR-012"])
        self.assertEqual(len(last["rows"]), 4)
        self.assertFalse(last["page"]["hasMore"])
        self.assertEqual(last["page"]["total"], 24)
        self.assertEqual(last["summary"]["totalRequirements"], 24)
        past = derive(EXTENDED_MODEL, limit=5, offset=99)
        self.assertEqual(past["rows"], [])
        self.assertEqual(past["page"], {"total": 24, "limit": 5, "offset": 99, "returned": 0, "hasMore": False})
        filtered = derive(EXTENDED_MODEL, view="gaps", limit=1, offset=1)
        self.assertEqual(filtered["page"], {"total": 2, "limit": 1, "offset": 1, "returned": 1, "hasMore": False})
        self.assertEqual(filtered["rows"][0]["id"], "SSY-LLR-009")
        maximum = derive(EXTENDED_MODEL, limit=200)
        self.assertEqual(maximum["page"]["limit"], 200)
        self.assertEqual(maximum["page"]["returned"], 24)

    def test_invalid_options_raise_stable_coverage_error_codes(self):
        """
        @verifies TW-LLR-071
        """
        bad = [
            ({"view": "bogus"}, "INVALID_VIEW"),
            ({"view": None}, "INVALID_VIEW"),
            ({"view": ["all"]}, "INVALID_VIEW"),
            ({"query": 3}, "INVALID_QUERY"),
            ({"query": "x" * 201}, "INVALID_QUERY"),
            ({"query": "a\nb"}, "INVALID_QUERY"),
            ({"query": "a\x00b"}, "INVALID_QUERY"),
            ({"level": "llr"}, "INVALID_LEVEL"),
            ({"level": ""}, "INVALID_LEVEL"),
            ({"level": "ALL"}, "INVALID_LEVEL"),
            ({"limit": 0}, "INVALID_LIMIT"),
            ({"limit": 201}, "INVALID_LIMIT"),
            ({"limit": -5}, "INVALID_LIMIT"),
            ({"limit": True}, "INVALID_LIMIT"),
            ({"limit": "10"}, "INVALID_LIMIT"),
            ({"limit": 10.0}, "INVALID_LIMIT"),
            ({"offset": -1}, "INVALID_OFFSET"),
            ({"offset": True}, "INVALID_OFFSET"),
            ({"offset": "0"}, "INVALID_OFFSET"),
            ({"offset": 1.5}, "INVALID_OFFSET"),
        ]
        for kwargs, code in bad:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(CoverageError) as caught:
                    derive(EXTENDED_MODEL, **kwargs)
                self.assertEqual(caught.exception.code, code)
                self.assertIsInstance(caught.exception, ValueError)
        # exactly 200 characters is allowed after trim
        self.assertEqual(derive(EXTENDED_MODEL, query=" " + "x" * 200 + " ")["page"]["total"], 0)

    def test_malformed_models_raise_coverage_error_not_partial_output(self):
        """
        @verifies TW-LLR-071
        @verifies TW-LLR-076
        """
        def mutate(fn):
            model = clone(EXTENDED_MODEL)
            fn(model)
            return model

        cases = [
            ("not mapping", [], "INVALID_MODEL"),
            ("no requirements", mutate(lambda m: m.pop("requirements")), "INVALID_MODEL"),
            ("requirements object", mutate(lambda m: m.__setitem__("requirements", {})), "INVALID_MODEL"),
            ("no codeLocations", mutate(lambda m: m.pop("codeLocations")), "INVALID_MODEL"),
            ("bad req id", mutate(lambda m: m["requirements"][0].__setitem__("id", "")), "INVALID_MODEL"),
            ("nonstring title", mutate(lambda m: m["requirements"][0].__setitem__("title", 5)), "INVALID_MODEL"),
            ("duplicate base id", mutate(lambda m: m["requirements"].append(copy.deepcopy(m["requirements"][0]))), "INVALID_MODEL"),
            ("duplicate hierarchy id", mutate(lambda m: m["hierarchy"]["requirements"].append(copy.deepcopy(m["hierarchy"]["requirements"][0]))), "INVALID_MODEL"),
            ("bad loc status", mutate(lambda m: m["codeLocations"][0].__setitem__("status", "maybe")), "INVALID_MODEL"),
            ("linked unknown", mutate(lambda m: m["codeLocations"][0].__setitem__("requirementId", "SSY-LLR-404")), "INVALID_MODEL"),
            ("linked to top", mutate(lambda m: m["codeLocations"][0].update({"requirementId": "SSY-TOP-001", "tag": "@satisfies"})), "INVALID_MODEL"),
            ("orphan count mismatch", mutate(lambda m: m["orphans"].pop()), "INVALID_MODEL"),
            ("orphan is defined req", mutate(lambda m: (m["orphans"][0].__setitem__("requirementId", "SSY-LLR-001"), m["codeLocations"][9].__setitem__("requirementId", "SSY-LLR-001"))), "INVALID_MODEL"),
            ("hierarchy wrong type", mutate(lambda m: m.__setitem__("hierarchy", [])), "INVALID_MODEL"),
            ("hierarchy links wrong type", mutate(lambda m: m["hierarchy"].__setitem__("links", {})), "INVALID_MODEL"),
            ("trace gaps wrong type", mutate(lambda m: m["hierarchy"].__setitem__("traceGaps", "bad")), "INVALID_MODEL"),
            ("unknown link endpoint", mutate(lambda m: m["hierarchy"]["links"][0].__setitem__("downstreamId", "SSY-HLR-404")), "INVALID_MODEL"),
            ("unknown gap requirement", mutate(lambda m: m["hierarchy"]["traceGaps"][0].__setitem__("requirementId", "SSY-HLR-404")), "INVALID_MODEL"),
            ("bad gap missing", mutate(lambda m: m["hierarchy"]["traceGaps"][0].__setitem__("missing", "sideways")), "INVALID_MODEL"),
            ("bad gap level", mutate(lambda m: m["hierarchy"]["traceGaps"][0].__setitem__("level", "LOW")), "INVALID_MODEL"),
            ("issues wrong type", mutate(lambda m: m.__setitem__("issues", "bad")), "INVALID_MODEL"),
            ("tests wrong type", mutate(lambda m: m.__setitem__("tests", "bad")), "INVALID_MODEL"),
            ("codeLocations entry not object", mutate(lambda m: m["codeLocations"].__setitem__(0, "x")), "INVALID_MODEL"),
        ]
        for label, model, code in cases:
            with self.subTest(label=label):
                with self.assertRaises(CoverageError) as caught:
                    derive(model)
                self.assertEqual(caught.exception.code, code)
                self.assertTrue(caught.exception.message)
                self.assertIsNotNone(caught.exception.path)

    def test_redundant_stats_and_gaps_fields_are_not_trusted_over_derivation(self):
        """
        @verifies TW-LLR-067
        """
        model = clone(EXTENDED_MODEL)
        model["stats"] = {"requirements": 999, "covered": 999, "gaps": 0, "coveragePct": 100.0}
        model["gaps"] = []
        result = derive(model)
        self.assertEqual(result["summary"]["lowLevel"], {"total": 12, "annotated": 10, "gaps": 2, "coveragePct": 83.3})
        self.assertEqual(result["summary"]["totalRequirements"], 24)
        self.assertEqual([r["id"] for r in result["rows"] if r["hasGap"]], ["SSY-LLR-008", "SSY-LLR-009"])

    def test_non_satisfies_linked_annotation_does_not_count_as_valid_anchor(self):
        """
        @verifies TW-LLR-067
        """
        model = clone(EXTENDED_MODEL)
        loc = next(l for l in model["codeLocations"] if l["requirementId"] == "SSY-LLR-001" and l["status"] == "linked")
        loc["tag"] = "@verifies"
        result = derive(model)
        self.assertFalse(row(result, "SSY-LLR-001")["annotated"])
        self.assertTrue(row(result, "SSY-LLR-001")["hasGap"])
        self.assertEqual(result["summary"]["validLocations"], 13)
        self.assertEqual(result["summary"]["totalAnnotations"], 15)
        self.assertEqual(result["summary"]["lowLevel"], {"total": 12, "annotated": 9, "gaps": 3, "coveragePct": 75.0})

    def test_half_up_rounding_matches_existing_coverage_definition(self):
        # 1/8 = 12.5 -> 12.5; 2/3 = 66.666.. -> 66.7; 1/3 = 33.333.. -> 33.3
        """
        @verifies TW-LLR-067
        """
        def tiny(n_total, n_annotated):
            reqs = [{"id": f"R-{i:02d}", "title": "t", "text": ""} for i in range(n_total)]
            locs = [{"uid": f"u-{i}", "requirementId": f"R-{i:02d}", "file": "a.c", "symbol": "s", "status": "linked", "tag": "@satisfies", "evidence": "@satisfies R-%02d" % i} for i in range(n_annotated)]
            return derive({"requirements": reqs, "codeLocations": locs})["summary"]["lowLevel"]["coveragePct"]
        self.assertEqual(tiny(3, 2), 66.7)
        self.assertEqual(tiny(3, 1), 33.3)
        self.assertEqual(tiny(8, 1), 12.5)
        empty = derive({"requirements": [], "codeLocations": []})
        self.assertEqual(empty["summary"]["lowLevel"], {"total": 0, "annotated": 0, "gaps": 0, "coveragePct": 0.0})
        self.assertEqual(empty["summary"]["totalRequirements"], 0)
        self.assertEqual(empty["rows"], [])
        self.assertFalse(empty["summary"]["hierarchy"]["available"])
        self.assertEqual(empty["summary"]["testEvidence"]["status"], "not-collected")

    def test_input_is_never_mutated_and_output_order_is_independent_of_input_order(self):
        """
        @verifies TW-LLR-072
        """
        before = clone(EXTENDED_MODEL)
        first = derive(EXTENDED_MODEL, limit=200)
        self.assertEqual(EXTENDED_MODEL, before)

        shuffled = clone(EXTENDED_MODEL)
        shuffled["requirements"].reverse()
        shuffled["codeLocations"].reverse()
        shuffled["orphans"].reverse()
        shuffled["hierarchy"]["requirements"].reverse()
        shuffled["hierarchy"]["links"].reverse()
        shuffled["hierarchy"]["traceGaps"].reverse()
        second = derive(shuffled, limit=200)
        self.assertEqual(first["rows"], second["rows"])
        self.assertEqual(second["orphanReferences"][0]["id"], "SSY-LLR-099")
        self.assertEqual(second["traceabilityGaps"][0]["requirementId"], "SSY-HLR-008")
        self.assertEqual(second["summary"], derive(EXTENDED_MODEL)["summary"])
        self.assertEqual(json.dumps(derive(EXTENDED_MODEL), ensure_ascii=False), json.dumps(derive(EXTENDED_MODEL), ensure_ascii=False))
        # returned structures must not alias input lists/dicts
        first["rows"][0]["title"] = "changed"
        first["orphanReferences"][0]["references"].clear()
        first["rows"][0]["anchors"] = []
        self.assertEqual(EXTENDED_MODEL, before)

    def test_untrusted_text_is_preserved_as_data_not_html_or_executable_output(self):
        """
        @verifies TW-LLR-076
        """
        payload = '<img src=x onerror="alert(1)"> & <script>alert(2)</script>'
        model = clone(EXTENDED_MODEL)
        target = next(r for r in model["hierarchy"]["requirements"] if r["id"] == "SSY-LLR-001")
        target["title"] = payload
        target["source"]["status"] = payload
        model["orphans"][0]["evidence"] = payload
        out = derive(model, query="onerror")
        self.assertEqual(out["rows"][0]["title"], payload)
        self.assertEqual(out["rows"][0]["status"], payload)
        self.assertEqual(out["orphanReferences"][0]["references"][0]["evidence"], payload)
        encoded = json.dumps(out, ensure_ascii=False)
        self.assertEqual(json.loads(encoded)["rows"][0]["title"], payload)
        self.assertIsInstance(encoded, str)  # data only; the pure layer never emits HTML
        self.assertTrue(encoded.startswith("{") and encoded.endswith("}"))

    def test_scale_smoke_6000_requirements_stays_correct_and_bounded(self):
        """
        @verifies TW-LLR-076
        """
        total = 6000
        reqs = [{"id": f"GEN-LLR-{i:05d}", "title": f"Generated {i}", "text": "bulk", "source": {"status": "Approved", "module": "GEN"}} for i in range(total)]
        locs = [
            {"uid": f"u-{i:05d}", "requirementId": f"GEN-LLR-{i:05d}", "file": "bulk.c", "symbol": "bulk", "status": "linked", "tag": "@satisfies", "evidence": f"@satisfies GEN-LLR-{i:05d}", "anchorLine": i + 1}
            for i in range(0, total, 2)
        ]
        locs.append({"uid": "orphan-1", "requirementId": "GEN-LLR-99999", "file": "bulk.c", "symbol": "ghost", "status": "orphan", "tag": "@satisfies", "evidence": "@satisfies GEN-LLR-99999"})
        model = {"requirements": reqs, "codeLocations": locs, "orphans": [{"requirementId": "GEN-LLR-99999", "file": "bulk.c", "symbol": "ghost", "line": 10, "uid": "orphan-1", "evidence": "@satisfies GEN-LLR-99999"}], "issues": [], "gaps": []}
        started = time.perf_counter()
        out = derive(model, view="gaps", limit=50, offset=25)
        elapsed = time.perf_counter() - started
        self.assertLess(elapsed, 10.0)
        self.assertEqual(out["summary"]["lowLevel"], {"total": total, "annotated": 3000, "gaps": 3000, "coveragePct": 50.0})
        self.assertEqual(out["page"], {"total": 3000, "limit": 50, "offset": 25, "returned": 50, "hasMore": True})
        self.assertEqual(out["rows"][0]["id"], "GEN-LLR-00051")
        self.assertEqual(out["summary"]["orphanReferences"], 1)
        self.assertEqual(out["summary"]["totalRequirements"], total)


# ---------------------------------------------------------------------------
# API integration (real PlatformService + ThreadingHTTPServer, fake pipeline)
# ---------------------------------------------------------------------------


class _CoveragePipeline(FakePipeline):
    """Publish a copy of the real extended demo model (R4 API fixture)."""

    def build_evidence_bundle(self, **kwargs):
        out_dir = Path(kwargs["out_dir"])
        raw_summary = super().build_evidence_bundle(**kwargs)
        extended = clone(EXTENDED_MODEL)
        extended["project"] = dict(extended["project"], name=kwargs.get("project_name", extended["project"]["name"]))
        base = {key: value for key, value in extended.items() if key != "hierarchy"}
        overlay = extended["hierarchy"]
        for name, value in (
            ("trace-model.json", base),
            ("trace-model.extended.json", extended),
            ("hierarchy-overlay.json", overlay),
        ):
            (out_dir / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        return raw_summary


class CoverageApiTests(PlatformCase):
    """GET /api/projects/{pid}/evidence-revisions/{eid}/coverage is read-only."""

    def setUp(self) -> None:
        super().setUp()
        self.pipeline = _CoveragePipeline()
        self.service = None
        self.start(fake=self.pipeline)
        self.project = self.create_project("覆盖工作台验收项目")
        self.pid = self.project["id"]
        self.import_source_ok(self.pid)
        self.import_snapshot_ok(self.pid)
        self.eid = self._build()
        self.artifact_dir = self.data_dir / "projects" / self.pid / "evidence-revisions" / self.eid

    def _build(self, generated_at: str | None = None) -> str:
        body = {"generatedAt": generated_at} if generated_at else {}
        resp = self.request("POST", f"/api/projects/{self.pid}/evidence-builds", body)
        self.assertEqual(resp.status, 202, resp.text[:500])
        payload = resp.json()
        job = self.wait_job(payload["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        return payload["evidenceRevision"]["id"]

    def _url(self, eid: str | None = None, pid: str | None = None, suffix: str = "") -> str:
        eid = self.eid if eid is None else eid
        pid = self.pid if pid is None else pid
        return f"/api/projects/{pid}/evidence-revisions/{eid}/coverage{suffix}"

    def _file_digest(self) -> dict[str, str]:
        return {
            str(path.relative_to(self.artifact_dir)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(self.artifact_dir.rglob("*"))
            if path.is_file()
        }

    def test_ready_revision_returns_full_real_demo_workbench(self):
        """
        @verifies TW-LLR-073
        """
        resp = self.request("GET", self._url())
        self.assertEqual(resp.status, 200, resp.text[:500])
        self.assertIn("application/json", resp.headers.get("Content-Type", ""))
        self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        data = resp.json()
        self.assertEqual(data["schemaVersion"], "traceweave.coverage-workbench/v1")
        s = data["summary"]
        self.assertEqual(s["totalRequirements"], 24)
        self.assertEqual(s["byLevel"], {"TOP": 4, "HLR": 8, "LLR": 12})
        self.assertEqual(s["lowLevel"], {"total": 12, "annotated": 10, "gaps": 2, "coveragePct": 83.3})
        self.assertEqual(s["validLocations"], 14)
        self.assertEqual(s["totalAnnotations"], 15)
        self.assertEqual(s["orphanReferences"], 1)
        self.assertEqual(s["hierarchy"]["links"], 25)
        self.assertEqual(s["hierarchy"]["traceGaps"], 1)
        self.assertEqual(s["testEvidence"]["status"], "not-collected")
        self.assertEqual(len(data["rows"]), 24)
        self.assertEqual(data["orphanReferences"][0]["id"], "SSY-LLR-099")
        self.assertEqual(data["traceabilityGaps"][0]["requirementId"], "SSY-HLR-008")
        self.assertNotIn("SSY-LLR-099", [r["id"] for r in data["rows"]])

    def test_query_parameters_filter_and_paginate_over_http(self):
        """
        @verifies TW-LLR-073
        """
        resp = self.request("GET", self._url(suffix="?view=gaps&limit=1&offset=1"))
        self.assertEqual(resp.status, 200, resp.text[:300])
        data = resp.json()
        self.assertEqual([r["id"] for r in data["rows"]], ["SSY-LLR-009"])
        self.assertEqual(data["page"], {"total": 2, "limit": 1, "offset": 1, "returned": 1, "hasMore": False})
        self.assertEqual(data["filters"], {"view": "gaps", "query": "", "level": None, "limit": 1, "offset": 1})
        resp = self.request("GET", self._url(suffix="?view=annotated&level=LLR&limit=3&offset=2"))
        self.assertEqual(resp.status, 200, resp.text[:300])
        self.assertEqual(resp.json()["page"], {"total": 10, "limit": 3, "offset": 2, "returned": 3, "hasMore": True})
        resp = self.request("GET", self._url(suffix="?view=orphan-references&q=" + quote("adm_health")))
        self.assertEqual(resp.status, 200, resp.text[:300])
        data = resp.json()
        self.assertEqual(data["rows"], [])
        self.assertEqual(len(data["orphanReferences"]), 1)
        resp = self.request("GET", self._url(suffix="?view=traceability-gaps&level=HLR"))
        self.assertEqual(resp.status, 200, resp.text[:300])
        self.assertEqual([r["id"] for r in resp.json()["rows"]], ["SSY-HLR-008"])
        # percent-encoded Chinese query is decoded by the server then casefold-matched
        resp = self.request("GET", self._url(suffix="?q=" + quote("  采样时间戳新鲜度  ")))
        self.assertEqual(resp.status, 200, resp.text[:300])
        self.assertEqual(resp.json()["filters"]["query"], "采样时间戳新鲜度")
        self.assertIn("SSY-LLR-001", [r["id"] for r in resp.json()["rows"]])
        # explicitly empty q / omitted level are accepted
        self.assertEqual(self.request("GET", self._url(suffix="?q=&view=all")).status, 200)

    def test_read_only_no_active_pointer_audit_or_artifact_mutation(self):
        """
        @verifies TW-LLR-073
        """
        before_detail = self.detail(self.pid)
        self.assertIsNone(before_detail["active"])
        before_audit = self.request("GET", f"/api/projects/{self.pid}/audit")
        self.assertEqual(before_audit.status, 200)
        before_digest = self._file_digest()
        before_revision = self.request("GET", f"/api/projects/{self.pid}/evidence-revisions/{self.eid}").json()
        for suffix in ("", "?view=gaps", "?view=orphan-references&q=099", "?view=traceability-gaps", "?limit=2&offset=1", "?view=bogus"):
            self.request("GET", self._url(suffix=suffix))
        after_detail = self.detail(self.pid)
        self.assertEqual(after_detail, before_detail)
        self.assertIsNone(after_detail["active"])
        after_audit = self.request("GET", f"/api/projects/{self.pid}/audit")
        self.assertEqual(after_audit.json(), before_audit.json())
        self.assertEqual(self._file_digest(), before_digest)
        after_revision = self.request("GET", f"/api/projects/{self.pid}/evidence-revisions/{self.eid}").json()
        self.assertEqual(after_revision, before_revision)
        # the adjacent audit list contains no coverage read event
        action_names = [str(item.get("action", "")).lower() for item in after_audit.json()["audit"]]
        self.assertFalse(any("coverage" in name for name in action_names), action_names)

    def test_invalid_query_parameters_return_stable_400_without_leaking(self):
        """
        @verifies TW-LLR-071
        @verifies TW-LLR-073
        """
        casess = [
            "?bogus=1",
            "?view=all&view=gaps",
            "?q=a&q=b",
            "?limit=1&limit=2",
            "?view=nope",
            "?view=annotated&view=annotated",
            "?level=llr",
            "?level=",
            "?level=LOW",
            "?limit=0",
            "?limit=201",
            "?limit=abc",
            "?limit=-1",
            "?limit=1.5",
            "?limit=",
            "?offset=-1",
            "?offset=abc",
            "?offset=1.5",
            "?offset=999999999999999999999999",
            "?q=" + "x" * 201,
            "?q=a%0Ab",
            "?q=a%00b",
            "?q=a%7Fb",
        ]
        for suffix in casess:
            with self.subTest(suffix=suffix[:60]):
                resp = self.request("GET", self._url(suffix=suffix))
                err = self.assert_error(resp, 400, "VALIDATION_ERROR")
                self.assertTrue(err["message"])
                self.assertNotIn("Traceback", resp.text)
                self.assertNotIn("sqlite", resp.text.lower())
        self.assertEqual(self.detail(self.pid)["active"], None)

    def test_unknown_cross_project_revision_is_404(self):
        """
        @verifies TW-LLR-073
        """
        resp = self.request("GET", self._url(eid="does-not-exist"))
        self.assert_error(resp, 404, "NOT_FOUND")
        other = self.create_project("另一个项目")
        resp = self.request("GET", self._url(eid=self.eid, pid=other["id"]))
        self.assert_error(resp, 404, "NOT_FOUND")
        resp = self.request("GET", self._url(eid=self.eid, pid="no-such-project"))
        self.assert_error(resp, 404, "NOT_FOUND")

    def test_not_ready_revision_is_409(self):
        """
        @verifies TW-LLR-073
        """
        self.pipeline.build_gate = threading.Event()
        resp = self.request("POST", f"/api/projects/{self.pid}/evidence-builds", {})
        self.assertEqual(resp.status, 202, resp.text[:300])
        build = resp.json()
        pending_eid = build["evidenceRevision"]["id"]
        try:
            self.assertTrue(self.pipeline.blocked.wait(10), "worker never reached the build gate")
            not_ready = self.request("GET", self._url(eid=pending_eid))
            err = self.assert_error(not_ready, 409, "CONFLICT")
            self.assertEqual(err.get("details", {}).get("status") in ("queued", "building"), True)
            # invalid options must not turn an unready revision into success
            self.assertEqual(self.request("GET", self._url(eid=pending_eid, suffix="?view=bogus")).status, 409)
        finally:
            self.pipeline.build_gate.set()
            job = self.wait_job(build["job"]["id"])
            self.assertEqual(job["status"], "succeeded", job)
        ok = self.request("GET", self._url(eid=pending_eid))
        self.assertEqual(ok.status, 200)
        self.assertEqual(ok.json()["summary"]["lowLevel"]["coveragePct"], 83.3)

    def test_corrupt_or_malformed_ready_artifact_is_409_without_leaking_paths(self):
        """
        @verifies TW-LLR-073
        @verifies TW-LLR-076
        """
        extended_path = self.artifact_dir / "trace-model.extended.json"
        original = extended_path.read_bytes()
        try:
            extended_path.write_bytes(b"{not json")
            resp = self.request("GET", self._url())
            err = self.assert_error(resp, 409, "CONFLICT")
            self.assertIn("覆盖工作台", err["message"])
            self.assertNotIn(str(self.root), resp.text)
            self.assertNotIn("Traceback", resp.text)
            malformed = json.loads(original)
            malformed["requirements"] = "oops"
            extended_path.write_text(json.dumps(malformed, ensure_ascii=False), encoding="utf-8")
            resp = self.request("GET", self._url())
            err = self.assert_error(resp, 409, "CONFLICT")
            self.assertTrue(err["message"])
            self.assertNotIn(str(self.root), resp.text)
            self.assertNotIn("oops", resp.text)
            extended_path.unlink()
            resp = self.request("GET", self._url())
            self.assert_error(resp, 409, "CONFLICT")
            self.assertNotIn(str(self.root), resp.text)
        finally:
            extended_path.write_bytes(original)
        self.assertEqual(self.request("GET", self._url()).status, 200)

    def test_untrusted_requirement_title_is_returned_as_json_data_not_html(self):
        """
        @verifies TW-LLR-073
        @verifies TW-LLR-076
        """
        extended_path = self.artifact_dir / "trace-model.extended.json"
        extended = json.loads(extended_path.read_text(encoding="utf-8"))
        payload = '<img src=x onerror="alert(1)"><script>alert(2)</script>'
        next(r for r in extended["hierarchy"]["requirements"] if r["id"] == "SSY-LLR-001")["title"] = payload
        extended_path.write_text(json.dumps(extended, ensure_ascii=False), encoding="utf-8")
        resp = self.request("GET", self._url(suffix="?q=SSY-LLR-001&level=LLR"))
        self.assertEqual(resp.status, 200, resp.text[:300])
        self.assertIn("application/json", resp.headers.get("Content-Type", ""))
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        data = resp.json()
        self.assertEqual(data["rows"][0]["title"], payload)
        # served as JSON data (quotes escaped by the JSON encoder), never as HTML
        self.assertNotIn("text/html", resp.headers.get("Content-Type", ""))
        self.assertIn('\\"', resp.text)
        self.assertTrue(resp.text.startswith("{"))

    def test_post_to_coverage_is_not_a_write_route(self):
        """
        @verifies TW-LLR-073
        """
        before = self.detail(self.pid)
        resp = self.request("POST", self._url(), {})
        self.assertIn(resp.status, (404, 405))
        self.assertEqual(self.detail(self.pid), before)
        self.assertIsNone(self.detail(self.pid)["active"])

    def test_prepared_index_is_reused_across_queries_and_invalidated_on_change(self):
        # The build job warms the read-only index; repeated browser queries reuse it.
        """
        @verifies TW-LLR-074
        @verifies TW-LLR-075
        """
        self.assertEqual(len(self.service._coverage_cache), 1)
        warmed = next(iter(self.service._coverage_cache.values()))
        for suffix in ("?view=all&limit=5&offset=0", "?view=all&limit=5&offset=5", "?view=annotated&limit=7&q=SSY"):
            resp = self.request("GET", self._url(suffix=suffix))
            self.assertEqual(resp.status, 200, resp.text[:300])
            self.assertIs(next(iter(self.service._coverage_cache.values())), warmed)
        before_artifacts = self._file_digest()
        # Replacing the immutable artifact must miss the cache (never serve stale rows).
        changed = clone(EXTENDED_MODEL)
        changed["requirements"][0]["title"] = "cache-invalidated-title-with-different-length"
        target = changed["requirements"][0]["id"]
        for item in changed["hierarchy"]["requirements"]:
            if item.get("id") == target:
                item["title"] = "cache-invalidated-title-with-different-length"
        path = self.artifact_dir / "trace-model.extended.json"
        path.write_text(json.dumps(changed, ensure_ascii=False, indent=2), encoding="utf-8")
        resp = self.request("GET", self._url(suffix=f"?q={target}&level=LLR"))
        self.assertEqual(resp.status, 200, resp.text[:300])
        self.assertEqual(resp.json()["rows"][0]["title"], "cache-invalidated-title-with-different-length")
        self.assertIsNot(list(self.service._coverage_cache.values())[-1], warmed)
        self.assertNotEqual(self._file_digest(), before_artifacts)

    def test_restart_warms_active_ready_coverage_index_before_first_request(self):
        """
        @verifies TW-LLR-075
        """
        self.service.activate_evidence(self.pid, self.eid, {})
        self.stop()
        self.start(fake=self.pipeline)
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and not self.service._coverage_cache:
            time.sleep(0.02)
        self.assertEqual(len(self.service._coverage_cache), 1, "startup warm did not prepare active evidence")
        prepared = next(iter(self.service._coverage_cache.values()))
        resp = self.request("GET", self._url(suffix="?view=gaps&limit=2&offset=0"))
        self.assertEqual(resp.status, 200, resp.text[:300])
        self.assertEqual(resp.json()["page"]["total"], 2)
        self.assertIs(next(iter(self.service._coverage_cache.values())), prepared)


if __name__ == "__main__":
    unittest.main()
