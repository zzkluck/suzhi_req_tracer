"""Contract tests for traceweave_platform.diffing (stdlib unittest only).

Run from the repository root with::

    PYTHONPATH=platform python3 -m unittest discover -s platform/tests -p 'test_diffing.py' -v

Tests use the two real synthetic demo canonical models shipped in the
repository as fixtures, then mutate deep copies.  No network, backend or
third-party test package is needed.
"""

from __future__ import annotations

import copy
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLATFORM_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PLATFORM_ROOT.parent
if str(PLATFORM_ROOT) not in sys.path:
    sys.path.insert(0, str(PLATFORM_ROOT))

from traceweave_platform import diffing  # noqa: E402
from traceweave_platform.diffing import (  # noqa: E402
    DiffError,
    derive_baseline_diff,
    derive_suspect_candidates,
    diff_models,
)

BASE_PATH = REPO_ROOT / "engine" / "build" / "demo" / "trace-model.json"
EXTENDED_PATH = REPO_ROOT / "hierarchy" / "build" / "demo" / "trace-model.extended.json"
BASE_MODEL = json.loads(BASE_PATH.read_text(encoding="utf-8"))
EXTENDED_MODEL = json.loads(EXTENDED_PATH.read_text(encoding="utf-8"))


def clone(value):
    return copy.deepcopy(value)


def hierarchy_requirement(model, req_id):
    for item in model["hierarchy"]["requirements"]:
        if item["id"] == req_id:
            return item
    raise AssertionError(f"fixture requirement missing: {req_id}")


def hierarchy_link(model, upstream, downstream, relation):
    for item in model["hierarchy"]["links"]:
        if (
            item["upstreamId"] == upstream
            and item["downstreamId"] == downstream
            and item["relation"] == relation
        ):
            return item
    raise AssertionError(f"fixture link missing: {upstream} {relation} {downstream}")


def code_location(model, uid):
    for item in model["codeLocations"]:
        if item["uid"] == uid:
            return item
    raise AssertionError(f"fixture code location missing: {uid}")


def base_requirement(model, req_id):
    for item in model["requirements"]:
        if item["id"] == req_id:
            return item
    raise AssertionError(f"base fixture requirement missing: {req_id}")


def minimal_model(requirements, links=None, code_locations=None, *, generated_at=None, project=None):
    model = {"schemaVersion": "traceweave/v1", "requirements": requirements}
    if generated_at is not None:
        model["generatedAt"] = generated_at
    if project is not None:
        model["project"] = project
    if links is not None:
        model["hierarchy"] = {"schemaVersion": "traceweave.hierarchy/v1", "requirements": requirements, "links": links}
    if code_locations is not None:
        model["codeLocations"] = code_locations
    return model


def assert_zero_summary(test, diff):
    expected = {
        "requirementsAdded": 0,
        "requirementsRemoved": 0,
        "requirementsChanged": 0,
        "linksAdded": 0,
        "linksRemoved": 0,
        "linksChanged": 0,
        "codeLocationsAdded": 0,
        "codeLocationsRemoved": 0,
        "codeLocationsChanged": 0,
        "totalChanges": 0,
        "suspectCandidateCount": 0,
    }
    test.assertEqual(diff["summary"], expected)


class RealDemoIdenticalTests(unittest.TestCase):
    def test_extended_identical_is_zero_and_fully_comparable(self):
        old = clone(EXTENDED_MODEL)
        new = clone(EXTENDED_MODEL)
        diff = derive_baseline_diff(old, new)
        self.assertEqual(diff["schemaVersion"], "traceweave.baseline-diff/v1")
        self.assertIs(diff["comparable"], True)
        assert_zero_summary(self, diff)
        self.assertEqual(diff["requirements"], {"added": [], "removed": [], "changed": []})
        self.assertEqual(diff["links"]["status"], "comparable")
        self.assertEqual(diff["links"]["added"], [])
        self.assertEqual(diff["links"]["removed"], [])
        self.assertEqual(diff["links"]["changed"], [])
        self.assertEqual(diff["codeLocations"], {"added": [], "removed": [], "changed": []})
        self.assertEqual(diff["danglingRelations"], [])
        self.assertEqual(diff["warnings"], [])
        self.assertEqual(diff["notComparable"], [])
        self.assertEqual(
            diff["dimensions"],
            {
                "requirements": {"status": "comparable"},
                "hierarchyLinks": {"status": "comparable"},
                "codeLocations": {"status": "comparable"},
            },
        )
        self.assertEqual(
            diff["old"],
            {
                "modelGeneratedAt": "2026-12-17T04:53:14Z",
                "project": "ADM 大气数据监控器（合成演示）",
                "scope": {"levels": ["TOP", "HLR", "LLR"], "hasHierarchy": True},
            },
        )
        self.assertEqual(diff["old"], diff["new"])
        suspects = diff["suspectCandidates"]
        self.assertEqual(suspects["rulesVersion"], "traceweave.suspect-rules/v1")
        self.assertEqual(suspects["status"], "machine-candidates-unconfirmed")
        self.assertEqual(suspects["items"], [])
        self.assertIn("不是 invalid", suspects["note"])
        self.assertEqual(suspects["triggerFields"], ["title", "text"])
        self.assertIs(suspects["coverage"]["completeImpactSet"], False)
        self.assertIs(suspects["coverage"]["hierarchyLinksAnalyzed"], True)
        self.assertIs(suspects["coverage"]["codeLocationsAnalyzed"], True)

    def test_schema_has_all_documented_top_level_keys(self):
        diff = derive_baseline_diff(clone(EXTENDED_MODEL), clone(EXTENDED_MODEL))
        self.assertEqual(
            list(diff),
            [
                "schemaVersion",
                "old",
                "new",
                "comparable",
                "summary",
                "requirements",
                "links",
                "codeLocations",
                "suspectCandidates",
                "danglingRelations",
                "dimensions",
                "notComparable",
                "warnings",
            ],
        )
        self.assertIs(diff_models, diffing.derive_baseline_diff)

    def test_extended_counts_are_not_double_counted_from_embedded_base(self):
        """@verifies TW-LLR-018"""

        # The extended fixture carries both base requirements (LLR, no level)
        # and hierarchy.requirements (24 entries).  Overlay is authoritative.
        self.assertEqual(len(EXTENDED_MODEL["requirements"]), 12)
        self.assertEqual(len(EXTENDED_MODEL["hierarchy"]["requirements"]), 24)
        diff = derive_baseline_diff(clone(EXTENDED_MODEL), clone(EXTENDED_MODEL))
        assert_zero_summary(self, diff)
        self.assertEqual(diff["old"]["scope"]["levels"], ["TOP", "HLR", "LLR"])

    def test_base_identical_zero_but_hierarchy_dimension_explicitly_unavailable(self):
        """@verifies TW-LLR-019"""

        diff = derive_baseline_diff(clone(BASE_MODEL), clone(BASE_MODEL))
        self.assertIs(diff["comparable"], True)
        assert_zero_summary(self, diff)
        self.assertEqual(diff["old"]["scope"], {"levels": ["LLR"], "hasHierarchy": False})
        self.assertEqual(diff["links"]["status"], "not-present")
        self.assertEqual(diff["links"]["reason"], "neither snapshot has a hierarchy overlay")
        self.assertEqual(diff["links"]["added"], [])
        self.assertEqual(diff["links"]["removed"], [])
        self.assertEqual(diff["links"]["changed"], [])
        self.assertEqual(
            diff["dimensions"]["hierarchyLinks"],
            {"status": "not-present", "reason": "neither snapshot has a hierarchy overlay"},
        )
        self.assertEqual(
            diff["notComparable"],
            [{"dimension": "hierarchyLinks", "reason": "neither snapshot has a hierarchy overlay"}],
        )
        self.assertEqual([w["code"] for w in diff["warnings"]], ["hierarchy-links-not-present"])
        self.assertIs(diff["suspectCandidates"]["coverage"]["hierarchyLinksAnalyzed"], False)
        self.assertEqual(diff["suspectCandidates"]["items"], [])

    def test_valid_base_anchor_count_includes_orphan_flagged_record(self):
        # The real fixture has 15 codeLocations, one with status "orphan".
        self.assertEqual(len(BASE_MODEL["codeLocations"]), 15)
        self.assertEqual(sum(1 for c in BASE_MODEL["codeLocations"] if c["status"] == "linked"), 14)
        self.assertEqual(sum(1 for c in BASE_MODEL["codeLocations"] if c["status"] == "orphan"), 1)


class ScopeAndHierarchyAvailabilityTests(unittest.TestCase):
    def test_base_to_extended_marks_scope_mismatch_and_withholds_link_counts(self):
        """@verifies TW-LLR-019"""

        diff = derive_baseline_diff(clone(BASE_MODEL), clone(EXTENDED_MODEL))
        self.assertIs(diff["comparable"], True)
        self.assertEqual(diff["old"]["scope"], {"levels": ["LLR"], "hasHierarchy": False})
        self.assertEqual(diff["new"]["scope"], {"levels": ["TOP", "HLR", "LLR"], "hasHierarchy": True})
        self.assertEqual(diff["summary"]["requirementsAdded"], 12)  # 4 TOP + 8 HLR
        self.assertEqual(diff["summary"]["requirementsRemoved"], 0)
        self.assertEqual(diff["summary"]["requirementsChanged"], 0)
        added_levels = [r["level"] for r in diff["requirements"]["added"]]
        self.assertEqual(added_levels.count("TOP"), 4)
        self.assertEqual(added_levels.count("HLR"), 8)
        self.assertNotIn("LLR", added_levels)
        self.assertEqual([r["id"] for r in diff["requirements"]["added"]], sorted(r["id"] for r in diff["requirements"]["added"]))
        self.assertEqual(diff["links"]["status"], "not-comparable")
        self.assertEqual(diff["links"]["reason"], "old snapshot has no hierarchy overlay")
        for key in ("linksAdded", "linksRemoved", "linksChanged", "suspectCandidateCount"):
            self.assertEqual(diff["summary"][key], 0)
        self.assertEqual(
            diff["dimensions"]["hierarchyLinks"],
            {"status": "not-comparable", "reason": "old snapshot has no hierarchy overlay"},
        )
        self.assertEqual(
            diff["notComparable"],
            [{"dimension": "hierarchyLinks", "reason": "old snapshot has no hierarchy overlay"}],
        )
        self.assertEqual(
            [w["code"] for w in diff["warnings"]],
            ["hierarchy-links-not-comparable", "scope-mismatch"],
        )
        self.assertEqual(diff["summary"]["totalChanges"], 12)
        self.assertIs(diff["suspectCandidates"]["coverage"]["hierarchyLinksAnalyzed"], False)

    def test_extended_to_base_is_symmetric_scope_removal_without_false_links(self):
        """@verifies TW-LLR-019"""

        diff = derive_baseline_diff(clone(EXTENDED_MODEL), clone(BASE_MODEL))
        self.assertEqual(diff["summary"]["requirementsAdded"], 0)
        self.assertEqual(diff["summary"]["requirementsRemoved"], 12)
        self.assertEqual(diff["summary"]["linksRemoved"], 0)
        self.assertEqual(diff["links"]["status"], "not-comparable")
        self.assertEqual(diff["links"]["reason"], "new snapshot has no hierarchy overlay")
        self.assertEqual(
            diff["dimensions"]["hierarchyLinks"],
            {"status": "not-comparable", "reason": "new snapshot has no hierarchy overlay"},
        )
        self.assertEqual([w["code"] for w in diff["warnings"]], ["hierarchy-links-not-comparable", "scope-mismatch"])
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 0)
        self.assertEqual(diff["summary"]["totalChanges"], 12)

    def test_scope_mismatch_warning_when_both_have_overlay_but_levels_differ(self):
        old = minimal_model(
            [
                {"id": "A", "level": "TOP", "title": "a", "text": "a"},
                {"id": "B", "level": "HLR", "title": "b", "text": "b"},
            ],
            links=[{"upstreamId": "A", "downstreamId": "B", "relation": "derives"}],
            code_locations=[],
        )
        new = minimal_model(
            [{"id": "B", "level": "HLR", "title": "b", "text": "b"}],
            links=[],
            code_locations=[],
        )
        diff = derive_baseline_diff(old, new)
        self.assertIs(diff["comparable"], True)
        self.assertEqual(diff["dimensions"]["hierarchyLinks"], {"status": "comparable"})
        self.assertEqual(diff["summary"]["requirementsRemoved"], 1)
        self.assertEqual(diff["summary"]["linksRemoved"], 1)
        self.assertEqual(diff["warnings"][0]["code"], "scope-mismatch")
        self.assertIn("old levels: TOP, HLR", diff["warnings"][0]["message"])
        self.assertIn("new levels: HLR", diff["warnings"][0]["message"])

    def test_hierarchy_overlay_is_authoritative_over_embedded_base_copy(self):
        """@verifies TW-LLR-018"""

        old = clone(EXTENDED_MODEL)
        new = clone(EXTENDED_MODEL)
        # Change only the embedded base copy, which is shadowed by the overlay.
        base_requirement(new, "SSY-LLR-001")["title"] = "仅嵌入 base 副本被改"
        diff = derive_baseline_diff(old, new)
        assert_zero_summary(self, diff)
        self.assertEqual(diff["requirements"]["changed"], [])

    def test_any_level_names_and_prefixes_work_without_hardcoding(self):
        """@verifies TW-LLR-018"""

        old = minimal_model(
            [
                {"id": "ZZ-ROOT-9", "level": "SYS", "title": "根需求", "text": "系统应处理数据。"},
                {"id": "ZZ-MID/9", "level": "SUB-SYS", "title": "中间需求", "text": "子系统应过滤数据。"},
                {"id": "ZZ-LEAF:9", "level": "SWE", "title": "软件需求", "text": "软件应保持精确。"},
            ],
            links=[
                {"upstreamId": "ZZ-ROOT-9", "downstreamId": "ZZ-MID/9", "relation": "allocates"},
                {"upstreamId": "ZZ-MID/9", "downstreamId": "ZZ-LEAF:9", "relation": "implements"},
            ],
            code_locations=[
                {"requirementId": "ZZ-LEAF:9", "file": "lib/zeta.py", "symbol": "zeta_fn", "tag": "@implements"},
            ],
        )
        new = clone(old)
        new["hierarchy"]["requirements"][0]["text"] = "系统应以不同方式处理数据。"
        new["hierarchy"]["requirements"][2]["title"] = "软件需求（新）"
        diff = derive_baseline_diff(old, new)
        # Unknown level names come after known TOP/HLR/LLR, alphabetically.
        self.assertEqual(diff["old"]["scope"]["levels"], ["SUB-SYS", "SWE", "SYS"])
        self.assertEqual(diff["summary"]["requirementsChanged"], 2)
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 3)
        items = diff["suspectCandidates"]["items"]
        self.assertEqual(
            [(i["relationKind"], i.get("upstreamId"), i.get("downstreamId"), i.get("relation")) for i in items[:2]],
            [
                ("hierarchy-link", "ZZ-MID/9", "ZZ-LEAF:9", "implements"),
                ("hierarchy-link", "ZZ-ROOT-9", "ZZ-MID/9", "allocates"),
            ],
        )
        self.assertEqual(items[0]["triggers"], [{"side": "downstream", "changedArtifactId": "ZZ-LEAF:9", "changedFields": ["title"]}])
        self.assertEqual(items[1]["triggers"], [{"side": "upstream", "changedArtifactId": "ZZ-ROOT-9", "changedFields": ["text"]}])
        self.assertEqual(items[2]["relationKind"], "code-location")
        self.assertEqual(items[2]["requirementId"], "ZZ-LEAF:9")
        self.assertEqual(items[2]["codeLocationRef"]["file"], "lib/zeta.py")
        self.assertEqual(items[2]["triggers"][0]["side"], "requirement")
        self.assertEqual(items[2]["direction"], "requirement-to-code")

    def test_minimal_empty_base_model_is_valid_zero_diff(self):
        """@verifies TW-LLR-018"""

        model = {"requirements": [], "codeLocations": []}
        diff = derive_baseline_diff(model, model)
        assert_zero_summary(self, diff)
        self.assertEqual(diff["old"]["scope"], {"levels": [], "hasHierarchy": False})
        self.assertIsNone(diff["old"]["modelGeneratedAt"])
        self.assertIsNone(diff["old"]["project"])
        self.assertEqual(diff["links"]["status"], "not-present")
        self.assertEqual(diff["warnings"][0]["message"].split(";")[0], "Hierarchy links are not present in either snapshot")


class RequirementComparisonTests(unittest.TestCase):
    def setUp(self):
        self.old = clone(EXTENDED_MODEL)
        self.new = clone(EXTENDED_MODEL)

    def test_title_change_records_old_new_and_triggers_both_related_edges(self):
        """@verifies TW-LLR-019
        @verifies TW-LLR-020
        """

        hierarchy_requirement(self.new, "SSY-HLR-001")["title"] = "新的标题"
        diff = derive_baseline_diff(self.old, self.new)
        self.assertEqual(diff["summary"]["requirementsAdded"], 0)
        self.assertEqual(diff["summary"]["requirementsRemoved"], 0)
        self.assertEqual(diff["summary"]["requirementsChanged"], 1)
        self.assertEqual(diff["summary"]["totalChanges"], 1)
        self.assertEqual(len(diff["requirements"]["changed"]), 1)
        changed = diff["requirements"]["changed"][0]
        self.assertEqual(changed["id"], "SSY-HLR-001")
        self.assertEqual(changed["level"], "HLR")
        self.assertEqual(changed["title"], "新的标题")
        self.assertEqual(changed["changedFields"], ["title"])
        self.assertEqual(changed["changes"], {"title": {"old": "采样有效性与压力输入合理性校验", "new": "新的标题"}})
        items = diff["suspectCandidates"]["items"]
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 3)
        self.assertEqual(
            [(i["upstreamId"], i["downstreamId"], i["relation"]) for i in items],
            [
                ("SSY-HLR-001", "SSY-LLR-001", "refines"),
                ("SSY-HLR-001", "SSY-LLR-002", "refines"),
                ("SSY-TOP-001", "SSY-HLR-001", "derives"),
            ],
        )
        self.assertEqual([i["triggers"][0]["side"] for i in items], ["upstream", "upstream", "downstream"])
        for item in items:
            self.assertEqual(item["status"], "unconfirmed")
            self.assertEqual(item["direction"], "upstream-to-downstream")
            self.assertEqual(item["ruleId"], "hierarchy-link-endpoint-substantive-change")
            self.assertEqual(item["triggers"][0]["changedArtifactId"], "SSY-HLR-001")
            self.assertEqual(item["triggers"][0]["changedFields"], ["title"])
            self.assertEqual(item["trigger"], item["triggers"][0])
            self.assertEqual(item["relationKind"], "hierarchy-link")
            self.assertEqual(item["relationKey"], json.dumps([item["upstreamId"], item["downstreamId"], item["relation"]], ensure_ascii=False, separators=(",", ":")))
        self.assertEqual([i["id"] for i in items], ["suspect-0001", "suspect-0002", "suspect-0003"])

    def test_text_change_triggers_incoming_hierarchy_edge_and_code_location(self):
        """@verifies TW-LLR-019
        @verifies TW-LLR-020
        """

        hierarchy_requirement(self.new, "SSY-LLR-001")["text"] = "修订后的陈述"
        diff = derive_baseline_diff(self.old, self.new)
        changed = diff["requirements"]["changed"][0]
        self.assertEqual(changed["id"], "SSY-LLR-001")
        self.assertEqual(changed["level"], "LLR")
        self.assertEqual(changed["changedFields"], ["text"])
        self.assertEqual(changed["changes"]["text"]["new"], "修订后的陈述")
        self.assertTrue(changed["changes"]["text"]["old"].startswith("ADM 对每个采样"))
        items = diff["suspectCandidates"]["items"]
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 2)
        self.assertEqual(items[0]["relationKind"], "hierarchy-link")
        self.assertEqual((items[0]["upstreamId"], items[0]["downstreamId"], items[0]["relation"]), ("SSY-HLR-001", "SSY-LLR-001", "refines"))
        self.assertEqual(items[0]["triggers"], [{"side": "downstream", "changedArtifactId": "SSY-LLR-001", "changedFields": ["text"]}])
        code_item = items[1]
        self.assertEqual(code_item["id"], "suspect-0002")
        self.assertEqual(code_item["relationKind"], "code-location")
        self.assertEqual(code_item["requirementId"], "SSY-LLR-001")
        self.assertEqual(code_item["codeLocationRef"], {"requirementId": "SSY-LLR-001", "file": "src/adm_input.c", "symbol": "adm_timestamp_is_fresh", "tag": "@satisfies"})
        self.assertEqual(code_item["relation"], "@satisfies")
        self.assertEqual(code_item["direction"], "requirement-to-code")
        self.assertEqual(code_item["ruleId"], "code-location-requirement-substantive-change")
        self.assertEqual(code_item["status"], "unconfirmed")
        self.assertEqual(code_item["triggers"], [{"side": "requirement", "changedArtifactId": "SSY-LLR-001", "changedFields": ["text"]}])
        self.assertEqual(code_item["relationKey"], '["SSY-LLR-001","src/adm_input.c","adm_timestamp_is_fresh","@satisfies"]')

    def test_multiple_substantive_fields_combine_in_one_change_and_one_trigger_per_relation(self):
        """@verifies TW-LLR-019
        @verifies TW-LLR-020
        """

        req = hierarchy_requirement(self.new, "SSY-LLR-001")
        req["title"] = "新标题"
        req["text"] = "新正文"
        req["source"]["status"] = "Draft"
        diff = derive_baseline_diff(self.old, self.new)
        changed = diff["requirements"]["changed"][0]
        self.assertEqual(changed["changedFields"], ["title", "text", "status"])
        self.assertEqual(list(changed["changes"]), ["title", "text", "status"])
        self.assertEqual(changed["changes"]["status"], {"old": "Approved", "new": "Draft"})
        self.assertEqual(diff["summary"]["requirementsChanged"], 1)
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 2)
        for item in diff["suspectCandidates"]["items"]:
            self.assertEqual(len(item["triggers"]), 1)
            self.assertEqual(item["triggers"][0]["changedFields"], ["title", "text"])
        self.assertEqual(diff["requirements"]["changed"][0]["title"], "新标题")

    def test_status_only_is_reported_but_never_triggers_suspect(self):
        """@verifies TW-LLR-019
        @verifies TW-LLR-020
        """

        hierarchy_requirement(self.new, "SSY-LLR-001")["source"]["status"] = "Draft"
        diff = derive_baseline_diff(self.old, self.new)
        self.assertEqual(len(diff["requirements"]["changed"]), 1)
        changed = diff["requirements"]["changed"][0]
        self.assertEqual(changed["id"], "SSY-LLR-001")
        self.assertEqual(changed["changedFields"], ["status"])
        self.assertEqual(changed["changes"], {"status": {"old": "Approved", "new": "Draft"}})
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 0)
        self.assertEqual(diff["suspectCandidates"]["items"], [])
        self.assertEqual(diff["summary"]["totalChanges"], 1)

    def test_level_only_is_reported_but_never_triggers_suspect(self):
        """@verifies TW-LLR-019
        @verifies TW-LLR-020
        """

        hierarchy_requirement(self.new, "SSY-LLR-001")["level"] = "HLR"
        diff = derive_baseline_diff(self.old, self.new)
        changed = diff["requirements"]["changed"][0]
        self.assertEqual(changed["changedFields"], ["level"])
        self.assertEqual(changed["changes"], {"level": {"old": "LLR", "new": "HLR"}})
        self.assertEqual(changed["level"], "HLR")
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 0)

    def test_top_level_status_takes_precedence_over_source_status(self):
        old = minimal_model([{"id": "X-1", "title": "t", "text": "v", "status": "Approved", "source": {"status": "Draft"}}], code_locations=[])
        new = clone(old)
        new["requirements"][0]["status"] = "Draft"
        diff = derive_baseline_diff(old, new)
        self.assertEqual(diff["requirements"]["changed"][0]["changedFields"], ["status"])
        self.assertEqual(diff["requirements"]["changed"][0]["changes"]["status"], {"old": "Approved", "new": "Draft"})
        # Changing only shadowed source.status is ignored.
        new2 = clone(old)
        new2["requirements"][0]["source"]["status"] = "Retired"
        self.assertEqual(derive_baseline_diff(old, new2)["summary"]["totalChanges"], 0)

    def test_missing_field_is_distinct_from_empty_string(self):
        """@verifies TW-LLR-019"""

        # title missing (reported as null) vs empty string is a real change.
        del self.old["hierarchy"]["requirements"][12]["title"]  # SSY-LLR-001
        hierarchy_requirement(self.new, "SSY-LLR-001")["title"] = ""
        diff = derive_baseline_diff(self.old, self.new)
        changed = diff["requirements"]["changed"][0]
        self.assertIsNone(changed["changes"]["title"]["old"])
        self.assertEqual(changed["changes"]["title"]["new"], "")
        self.assertEqual(changed["changedFields"], ["title"])
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 2)
        # Both missing is equal; explicit null and missing both project to null.
        old2 = clone(EXTENDED_MODEL)
        new2 = clone(EXTENDED_MODEL)
        del old2["hierarchy"]["requirements"][12]["text"]
        hierarchy_requirement(new2, "SSY-LLR-001")["text"] = None
        self.assertEqual(derive_baseline_diff(old2, new2)["summary"]["totalChanges"], 0)
        self.assertEqual(old2["hierarchy"]["requirements"][12]["title"], "采样时间戳新鲜度判定")
        self.assertNotIn("text", old2["hierarchy"]["requirements"][12])
        self.assertIsNone(new2["hierarchy"]["requirements"][12]["text"])

    def test_typed_scalar_comparison_distinguishes_bool_int_and_float(self):
        """@verifies TW-LLR-019"""

        for old_value, new_value in [(True, 1), (False, 0), (1, 1.0), (0, None), (None, ""), (1, "1")]:
            with self.subTest(old=old_value, new=new_value):
                old = minimal_model([{"id": "T-1", "title": old_value, "text": "same"}], code_locations=[])
                new = minimal_model([{"id": "T-1", "title": new_value, "text": "same"}], code_locations=[])
                diff = derive_baseline_diff(old, new)
                self.assertEqual(diff["summary"]["requirementsChanged"], 1)
                changed = diff["requirements"]["changed"][0]
                self.assertEqual(changed["changedFields"], ["title"])
                self.assertIs(type(changed["changes"]["title"]["old"]), type(old_value))
                self.assertIs(type(changed["changes"]["title"]["new"]), type(new_value))
                self.assertEqual(changed["changes"]["title"], {"old": old_value, "new": new_value})
        # Equal typed values, including numeric-looking status, are unchanged.
        old = minimal_model([{"id": "T-1", "title": 1, "text": "same", "status": 0}], code_locations=[])
        self.assertEqual(derive_baseline_diff(old, clone(old))["summary"]["totalChanges"], 0)

    def test_crlf_only_changes_are_normalized_but_other_whitespace_is_not_trimmed(self):
        """@verifies TW-LLR-019"""

        req = hierarchy_requirement(self.old, "SSY-LLR-001")
        req["text"] = "第一行\n第二行\n第三行"
        new_req = hierarchy_requirement(self.new, "SSY-LLR-001")
        new_req["text"] = "第一行\r\n第二行\r第三行"
        diff = derive_baseline_diff(self.old, self.new)
        assert_zero_summary(self, diff)
        self.assertEqual(diff["requirements"]["changed"], [])
        # A trailing space is a real, if tiny, text change; no trimming/fuzzy match.
        new_req["text"] = "第一行\r\n第二行\r第三行 "
        diff2 = derive_baseline_diff(self.old, self.new)
        self.assertEqual(diff2["summary"]["requirementsChanged"], 1)
        self.assertEqual(diff2["requirements"]["changed"][0]["changes"]["text"], {"old": "第一行\n第二行\n第三行", "new": "第一行\n第二行\n第三行 "})
        self.assertEqual(diff2["summary"]["suspectCandidateCount"], 2)
        # Reported added/removed snapshot values are normalized too.
        added = minimal_model([], code_locations=[])
        new_model = minimal_model([{"id": "N-1", "title": "a\r\nb", "text": "x\ry"}], code_locations=[])
        added_diff = derive_baseline_diff(added, new_model)
        self.assertEqual(added_diff["requirements"]["added"][0]["title"], "a\nb")
        self.assertEqual(added_diff["requirements"]["added"][0]["text"], "x\ny")

    def test_adding_and_removing_requirements_and_arbitrary_new_id(self):
        self.new["hierarchy"]["requirements"].append(
            {"id": "NEW-REQ-77", "level": "LLR", "title": "新增需求", "text": "新需求正文", "source": {"status": "Draft"}}
        )
        self.new["hierarchy"]["requirements"] = [r for r in self.new["hierarchy"]["requirements"] if r["id"] != "SSY-HLR-008"]
        diff = derive_baseline_diff(self.old, self.new)
        self.assertEqual([r["id"] for r in diff["requirements"]["added"]], ["NEW-REQ-77"])
        self.assertEqual(diff["requirements"]["added"][0]["level"], "LLR")
        self.assertEqual(diff["requirements"]["added"][0]["title"], "新增需求")
        self.assertEqual(diff["requirements"]["added"][0]["status"], "Draft")
        self.assertEqual([r["id"] for r in diff["requirements"]["removed"]], ["SSY-HLR-008"])
        self.assertEqual(diff["requirements"]["removed"][0]["level"], "HLR")
        self.assertEqual(diff["requirements"]["changed"], [])
        self.assertEqual(diff["summary"]["requirementsAdded"], 1)
        self.assertEqual(diff["summary"]["requirementsRemoved"], 1)
        self.assertEqual(diff["summary"]["totalChanges"], 2)
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 0)

    def test_pure_rename_with_remove_and_add_uses_stable_id_not_title_similarity(self):
        old = minimal_model([{"id": "A", "title": "同名标题", "text": "同一正文"}], code_locations=[])
        new = minimal_model([{"id": "B", "title": "同名标题", "text": "同一正文"}], code_locations=[])
        diff = derive_baseline_diff(old, new)
        self.assertEqual([r["id"] for r in diff["requirements"]["added"]], ["B"])
        self.assertEqual([r["id"] for r in diff["requirements"]["removed"]], ["A"])
        self.assertEqual(diff["requirements"]["changed"], [])
        self.assertEqual(diff["summary"]["totalChanges"], 2)
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 0)

    def test_removed_requirement_with_existing_explicit_edges_becomes_dangling_not_suspect(self):
        self.new["hierarchy"]["requirements"] = [r for r in self.new["hierarchy"]["requirements"] if r["id"] != "SSY-LLR-012"]
        diff = derive_baseline_diff(self.old, self.new)
        self.assertEqual([r["id"] for r in diff["requirements"]["removed"]], ["SSY-LLR-012"])
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 0)
        self.assertEqual(diff["suspectCandidates"]["items"], [])
        self.assertEqual(diff["summary"]["totalChanges"], 1)  # dangling is not counted as a change
        dangling = diff["danglingRelations"]
        # Two incoming hierarchy links plus one code anchor still name the removed ID.
        self.assertEqual(len(dangling), 3)
        self.assertTrue(all(row["snapshot"] == "new" for row in dangling))
        self.assertEqual([row["relationKind"] for row in dangling], ["hierarchy-link", "hierarchy-link", "code-location"])
        hier_row = dangling[0]
        self.assertEqual((hier_row["upstreamId"], hier_row["downstreamId"], hier_row["relation"]), ("SSY-HLR-004", "SSY-LLR-012", "refines"))
        self.assertEqual(hier_row["missingEndpoints"], [{"side": "downstream", "id": "SSY-LLR-012"}])
        self.assertEqual(dangling[1]["upstreamId"], "SSY-HLR-005")
        self.assertEqual(dangling[1]["missingEndpoints"], [{"side": "downstream", "id": "SSY-LLR-012"}])
        code_row = dangling[2]
        self.assertEqual(code_row["requirementId"], "SSY-LLR-012")
        self.assertEqual(code_row["codeLocationRef"]["symbol"], "adm_health_recover")
        self.assertEqual(code_row["missingEndpoints"], [{"side": "requirement", "id": "SSY-LLR-012"}])
        # Status orphan records in the demo are already separately flagged; not duplicated as dangling.
        self.assertEqual(code_row["status"], "linked")


class LinkComparisonTests(unittest.TestCase):
    def setUp(self):
        self.old = clone(EXTENDED_MODEL)
        self.new = clone(EXTENDED_MODEL)

    def test_added_link_is_reported_and_never_suspect_even_when_endpoint_text_changes(self):
        """@verifies TW-LLR-019
        @verifies TW-LLR-020
        """

        hierarchy_requirement(self.new, "SSY-HLR-001")["text"] = "正文变化"
        self.new["hierarchy"]["links"].append(
            {"id": "local-row-9999", "upstreamId": "SSY-TOP-001", "downstreamId": "SSY-HLR-001", "relation": "verifies", "status": "active"}
        )
        diff = derive_baseline_diff(self.old, self.new)
        self.assertEqual(diff["summary"]["linksAdded"], 1)
        self.assertEqual(diff["summary"]["linksRemoved"], 0)
        self.assertEqual(diff["summary"]["linksChanged"], 0)
        added = diff["links"]["added"][0]
        self.assertEqual((added["upstreamId"], added["downstreamId"], added["relation"], added["status"]), ("SSY-TOP-001", "SSY-HLR-001", "verifies", "active"))
        self.assertEqual(added["key"], '["SSY-TOP-001","SSY-HLR-001","verifies"]')
        # Only the three pre-existing active edges incident to HLR-001 are suspects.
        keys = [i["relationKey"] for i in diff["suspectCandidates"]["items"]]
        self.assertNotIn(added["key"], keys)
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 3)
        # totalChanges excludes derived suspects: it counts one link + one requirement change.
        self.assertEqual(diff["summary"]["totalChanges"], 2)

    def test_removed_link_is_reported_no_suspect(self):
        self.new["hierarchy"]["links"] = [
            l for l in self.new["hierarchy"]["links"] if not (l["upstreamId"] == "SSY-TOP-001" and l["downstreamId"] == "SSY-HLR-001" and l["relation"] == "derives")
        ]
        diff = derive_baseline_diff(self.old, self.new)
        self.assertEqual(diff["summary"]["linksAdded"], 0)
        self.assertEqual(diff["summary"]["linksRemoved"], 1)
        self.assertEqual(diff["summary"]["linksChanged"], 0)
        self.assertEqual(diff["summary"]["totalChanges"], 1)
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 0)
        removed = diff["links"]["removed"][0]
        self.assertEqual((removed["upstreamId"], removed["downstreamId"], removed["relation"]), ("SSY-TOP-001", "SSY-HLR-001", "derives"))
        self.assertEqual(diff["links"]["changed"], [])

    def test_relation_type_change_is_old_key_removed_plus_new_key_added(self):
        """@verifies TW-LLR-019"""

        hierarchy_link(self.new, "SSY-TOP-001", "SSY-HLR-001", "derives")["relation"] = "verifies"
        diff = derive_baseline_diff(self.old, self.new)
        self.assertEqual(diff["summary"]["linksAdded"], 1)
        self.assertEqual(diff["summary"]["linksRemoved"], 1)
        self.assertEqual(diff["summary"]["linksChanged"], 0)
        self.assertEqual(diff["summary"]["totalChanges"], 2)
        self.assertEqual(diff["links"]["added"][0]["relation"], "verifies")
        self.assertEqual(diff["links"]["removed"][0]["relation"], "derives")
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 0)

    def test_direction_reversal_is_removed_plus_added_not_changed(self):
        """@verifies TW-LLR-019"""

        link = hierarchy_link(self.new, "SSY-TOP-001", "SSY-HLR-002", "derives")
        link["upstreamId"], link["downstreamId"] = link["downstreamId"], link["upstreamId"]
        diff = derive_baseline_diff(self.old, self.new)
        self.assertEqual(diff["summary"]["linksAdded"], 1)
        self.assertEqual(diff["summary"]["linksRemoved"], 1)
        self.assertEqual(diff["summary"]["linksChanged"], 0)
        self.assertEqual((diff["links"]["added"][0]["upstreamId"], diff["links"]["added"][0]["downstreamId"]), ("SSY-HLR-002", "SSY-TOP-001"))
        self.assertEqual((diff["links"]["removed"][0]["upstreamId"], diff["links"]["removed"][0]["downstreamId"]), ("SSY-TOP-001", "SSY-HLR-002"))
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 0)

    def test_link_status_change_same_key_is_changed_and_ineligible_until_active_again(self):
        """@verifies TW-LLR-019"""

        link = hierarchy_link(self.new, "SSY-TOP-001", "SSY-HLR-001", "derives")
        link["status"] = "inactive"
        diff = derive_baseline_diff(self.old, self.new)
        self.assertEqual(diff["summary"]["linksAdded"], 0)
        self.assertEqual(diff["summary"]["linksRemoved"], 0)
        self.assertEqual(diff["summary"]["linksChanged"], 1)
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 0)
        changed = diff["links"]["changed"][0]
        self.assertEqual(changed["key"], '["SSY-TOP-001","SSY-HLR-001","derives"]')
        self.assertEqual((changed["upstreamId"], changed["downstreamId"], changed["relation"]), ("SSY-TOP-001", "SSY-HLR-001", "derives"))
        self.assertEqual(changed["changedFields"], ["status"])
        self.assertEqual(changed["changes"], {"status": {"old": "active", "new": "inactive"}})
        self.assertEqual((changed["old"]["status"], changed["new"]["status"]), ("active", "inactive"))
        # Same title change now: inactive edge is not an eligible active relation in both snapshots.
        hierarchy_requirement(self.new, "SSY-HLR-001")["title"] = "改过的标题"
        diff2 = derive_baseline_diff(self.old, self.new)
        items = diff2["suspectCandidates"]["items"]
        self.assertNotIn('["SSY-TOP-001","SSY-HLR-001","derives"]', [i["relationKey"] for i in items])
        self.assertEqual([i["relationKey"] for i in items], ['["SSY-HLR-001","SSY-LLR-001","refines"]', '["SSY-HLR-001","SSY-LLR-002","refines"]'])
        # Symmetry swaps old/new status values.
        reverse = derive_baseline_diff(self.new, self.old)
        rev = reverse["links"]["changed"][0]
        self.assertEqual(rev["changes"], {"status": {"old": "inactive", "new": "active"}})

    def test_duplicate_qualifier_style_links_on_same_endpoints_with_different_relations_are_distinct(self):
        extra = {"upstreamId": "SSY-TOP-001", "downstreamId": "SSY-HLR-001", "relation": "verifies", "status": "active"}
        self.old["hierarchy"]["links"].append(clone(extra))
        self.new["hierarchy"]["links"].append(clone(extra))
        hierarchy_requirement(self.new, "SSY-TOP-001")["text"] = "顶层正文变化"
        diff = derive_baseline_diff(self.old, self.new)
        self.assertEqual(diff["summary"]["linksAdded"], 0)
        items = diff["suspectCandidates"]["items"]
        # TOP-001 has two derives edges and a verifies edge on the same
        # endpoints in both snapshots; each type is its own relation key.
        self.assertEqual(len(items), 3)
        self.assertEqual([i["relation"] for i in items], ["derives", "verifies", "derives"])
        self.assertEqual(
            [i["relationKey"] for i in items],
            [
                '["SSY-TOP-001","SSY-HLR-001","derives"]',
                '["SSY-TOP-001","SSY-HLR-001","verifies"]',
                '["SSY-TOP-001","SSY-HLR-002","derives"]',
            ],
        )
        self.assertTrue(all(i["triggers"][0]["side"] == "upstream" for i in items))

    def test_both_endpoints_changed_yields_one_candidate_with_two_sorted_triggers(self):
        hierarchy_requirement(self.new, "SSY-HLR-001")["title"] = "上游变化"
        hierarchy_requirement(self.new, "SSY-LLR-001")["text"] = "下游变化"
        diff = derive_baseline_diff(self.old, self.new)
        target_key = '["SSY-HLR-001","SSY-LLR-001","refines"]'
        matches = [i for i in diff["suspectCandidates"]["items"] if i["relationKey"] == target_key]
        self.assertEqual(len(matches), 1)
        item = matches[0]
        self.assertEqual(len(item["triggers"]), 2)
        self.assertEqual(
            item["triggers"],
            [
                {"side": "upstream", "changedArtifactId": "SSY-HLR-001", "changedFields": ["title"]},
                {"side": "downstream", "changedArtifactId": "SSY-LLR-001", "changedFields": ["text"]},
            ],
        )
        self.assertEqual(item["trigger"], item["triggers"][0])
        # Candidates: HLR-001 incoming from TOP-001; HLR-001->LLR-001 combined;
        # HLR-001->LLR-002 upstream; LLR-001 code location.
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 4)
        self.assertEqual(len({i["relationKey"] for i in diff["suspectCandidates"]["items"] if i["relationKind"] == "hierarchy-link"}), 3)

    def test_removed_endpoint_link_that_still_claims_active_is_dangling_not_suspect(self):
        self.new["hierarchy"]["links"].append(
            {"id": "broken-row", "upstreamId": "SSY-TOP-001", "downstreamId": "GHOST-LLR-404", "relation": "derives", "status": "active"}
        )
        diff = derive_baseline_diff(self.old, self.new)
        self.assertEqual(diff["summary"]["linksAdded"], 1)
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 0)
        dangling = diff["danglingRelations"]
        self.assertEqual(len(dangling), 1)
        self.assertEqual(dangling[0]["snapshot"], "new")
        self.assertEqual(dangling[0]["relationKind"], "hierarchy-link")
        self.assertEqual(dangling[0]["downstreamId"], "GHOST-LLR-404")
        self.assertEqual(dangling[0]["missingEndpoints"], [{"side": "downstream", "id": "GHOST-LLR-404"}])
        self.assertEqual(diff["links"]["added"][0]["downstreamId"], "GHOST-LLR-404")


class CodeLocationComparisonTests(unittest.TestCase):
    def setUp(self):
        self.old = clone(EXTENDED_MODEL)
        self.new = clone(EXTENDED_MODEL)

    def test_line_number_uid_signature_and_evidence_only_changes_are_ignored(self):
        """@verifies TW-LLR-019"""

        loc = code_location(self.new, "loc-0013")
        loc["anchorLine"] += 100
        loc["tagLine"] += 100
        loc["commentStartLine"] += 100
        loc["commentEndLine"] += 100
        loc["endLine"] += 100
        loc["uid"] = "completely-different-local-uid"
        loc["signature"] = "void changed_signature(void)"
        loc["evidence"] = "@satisfies SSY-LLR-001 (reformatted)"
        loc["rawValue"] = "SSY-LLR-001 "
        # Also switch row order of all code locations.
        self.new["codeLocations"] = list(reversed(self.new["codeLocations"]))
        diff = derive_baseline_diff(self.old, self.new)
        assert_zero_summary(self, diff)
        self.assertEqual(diff["codeLocations"]["added"], [])
        self.assertEqual(diff["codeLocations"]["removed"], [])
        self.assertEqual(diff["codeLocations"]["changed"], [])
        self.assertEqual(diff["suspectCandidates"]["items"], [])

    def test_added_and_removed_valid_code_locations_never_trigger_suspect(self):
        hierarchy_requirement(self.new, "SSY-LLR-001")["text"] = "正文修改"
        # Add a second anchor for the changed requirement on a different symbol.
        self.new["codeLocations"].append(
            {"uid": "new-local", "requirementId": "SSY-LLR-001", "file": "src/adm_input.c", "symbol": "new_helper", "tag": "@satisfies", "status": "linked"}
        )
        # Remove an unrelated anchor (LLR-010's anchor loc-0015).
        self.new["codeLocations"] = [c for c in self.new["codeLocations"] if c["uid"] != "loc-0015"]
        diff = derive_baseline_diff(self.old, self.new)
        self.assertEqual(diff["summary"]["codeLocationsAdded"], 1)
        self.assertEqual(diff["summary"]["codeLocationsRemoved"], 1)
        self.assertEqual(diff["summary"]["codeLocationsChanged"], 0)
        added = diff["codeLocations"]["added"][0]
        self.assertEqual(added, {"key": '["SSY-LLR-001","src/adm_input.c","new_helper","@satisfies"]', "requirementId": "SSY-LLR-001", "file": "src/adm_input.c", "symbol": "new_helper", "tag": "@satisfies", "status": "linked"})
        removed = diff["codeLocations"]["removed"][0]
        self.assertEqual(removed["requirementId"], "SSY-LLR-010")
        self.assertEqual(removed["symbol"], "adm_output_set_safe")
        self.assertEqual(removed["status"], "linked")
        code_items = [i for i in diff["suspectCandidates"]["items"] if i["relationKind"] == "code-location"]
        # Only the pre-existing loc-0013 anchor for LLR-001 is a candidate; new_helper was absent in old.
        self.assertEqual(len(code_items), 1)
        self.assertEqual(code_items[0]["codeLocationRef"]["symbol"], "adm_timestamp_is_fresh")
        self.assertNotIn("new_helper", [i["codeLocationRef"]["symbol"] for i in code_items])

    def test_code_anchor_symbol_or_file_or_tag_rename_is_removed_plus_added_not_changed(self):
        """@verifies TW-LLR-019"""

        for field, new_value in [("symbol", "adm_timestamp_fresh_v2"), ("file", "src/adm_input_v2.c"), ("tag", "@verifies")]:
            with self.subTest(field=field):
                self.new = clone(EXTENDED_MODEL)
                loc = code_location(self.new, "loc-0013")
                loc[field] = new_value
                diff = derive_baseline_diff(self.old, self.new)
                self.assertEqual(diff["summary"]["codeLocationsAdded"], 1)
                self.assertEqual(diff["summary"]["codeLocationsRemoved"], 1)
                self.assertEqual(diff["summary"]["codeLocationsChanged"], 0)
                self.assertEqual(diff["summary"]["suspectCandidateCount"], 0)
                self.assertNotEqual(diff["codeLocations"]["added"][0]["key"], diff["codeLocations"]["removed"][0]["key"])

    def test_code_anchor_requirement_id_change_is_removed_plus_added(self):
        loc = code_location(self.new, "loc-0013")
        loc["requirementId"] = "SSY-LLR-002"
        diff = derive_baseline_diff(self.old, self.new)
        self.assertEqual(diff["summary"]["codeLocationsAdded"], 1)
        self.assertEqual(diff["summary"]["codeLocationsRemoved"], 1)
        self.assertEqual(diff["codeLocations"]["added"][0]["requirementId"], "SSY-LLR-002")
        self.assertEqual(diff["codeLocations"]["removed"][0]["requirementId"], "SSY-LLR-001")
        # New key references LLR-002; loc on LLR-001 removed. No requirement changed.
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 0)

    def test_status_change_same_anchor_is_changed_and_ineligible_for_suspect_in_either_version(self):
        """@verifies TW-LLR-019"""

        code_location(self.new, "loc-0013")["status"] = "orphan"
        hierarchy_requirement(self.new, "SSY-LLR-001")["text"] = "正文变化"
        diff = derive_baseline_diff(self.old, self.new)
        self.assertEqual(diff["summary"]["codeLocationsAdded"], 0)
        self.assertEqual(diff["summary"]["codeLocationsRemoved"], 0)
        self.assertEqual(diff["summary"]["codeLocationsChanged"], 1)
        changed = diff["codeLocations"]["changed"][0]
        self.assertEqual(changed["key"], '["SSY-LLR-001","src/adm_input.c","adm_timestamp_is_fresh","@satisfies"]')
        self.assertEqual((changed["requirementId"], changed["file"], changed["symbol"], changed["tag"]), ("SSY-LLR-001", "src/adm_input.c", "adm_timestamp_is_fresh", "@satisfies"))
        self.assertEqual(changed["changedFields"], ["status"])
        self.assertEqual(changed["changes"], {"status": {"old": "linked", "new": "orphan"}})
        self.assertEqual((changed["old"]["status"], changed["new"]["status"]), ("linked", "orphan"))
        items = diff["suspectCandidates"]["items"]
        self.assertEqual([i["relationKind"] for i in items], ["hierarchy-link"])  # no code-location candidate for the now-orphan anchor
        self.assertEqual(diff["summary"]["codeLocationsChanged"], 1)
        reverse = derive_baseline_diff(self.new, self.old)
        self.assertEqual(reverse["codeLocations"]["changed"][0]["changes"], {"status": {"old": "orphan", "new": "linked"}})
        # The anchor is orphan on one side, so it is not an eligible linked
        # relation in both snapshots in either direction.
        self.assertEqual([i["relationKind"] for i in reverse["suspectCandidates"]["items"]], ["hierarchy-link"])

    def test_new_orphan_anchor_is_listed_as_code_change_but_not_suspect_or_dangling(self):
        self.new["hierarchy"]["requirements"].append({"id": "ORPHAN-TARGET-404", "level": "LLR", "title": "新孤儿", "text": "正文"})
        # Existing loc-0010 is orphan for missing SSY-LLR-099; mutate its target text and status stays orphan.
        code_location(self.new, "loc-0010")["evidence"] = "irrelevant metadata"
        code_location(self.new, "loc-0010")["status"] = "orphan"
        # Even if the orphan's claimed requirement is later added and has changed title? Simulate both sides orphan existing.
        old = clone(EXTENDED_MODEL)
        new = clone(EXTENDED_MODEL)
        # Remove loc-0010 from old -> added with status orphan in new.
        old["codeLocations"] = [c for c in old["codeLocations"] if c["uid"] != "loc-0010"]
        diff = derive_baseline_diff(old, new)
        self.assertEqual(diff["summary"]["codeLocationsAdded"], 1)
        self.assertEqual(diff["codeLocations"]["added"][0]["status"], "orphan")
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 0)
        self.assertEqual(diff["danglingRelations"], [])
        # A linked anchor with absent requirement (claims valid) is listed as dangling diagnostic.
        broken = clone(EXTENDED_MODEL)
        broken["codeLocations"].append({"requirementId": "GHOST-REQ-404", "file": "src/ghost.c", "symbol": "ghost_fn", "tag": "@satisfies", "status": "linked"})
        diff2 = derive_baseline_diff(clone(EXTENDED_MODEL), broken)
        self.assertEqual(diff2["summary"]["codeLocationsAdded"], 1)
        self.assertEqual(diff2["summary"]["suspectCandidateCount"], 0)
        self.assertEqual(len(diff2["danglingRelations"]), 1)
        row = diff2["danglingRelations"][0]
        self.assertEqual(row["relationKind"], "code-location")
        self.assertEqual(row["requirementId"], "GHOST-REQ-404")
        self.assertEqual(row["missingEndpoints"], [{"side": "requirement", "id": "GHOST-REQ-404"}])


class MetadataOnlyAndNoiseTests(unittest.TestCase):
    def test_generated_at_only_change_is_zero(self):
        old = clone(EXTENDED_MODEL)
        new = clone(EXTENDED_MODEL)
        new["generatedAt"] = "2099-01-01T00:00:00Z"
        diff = derive_baseline_diff(old, new)
        assert_zero_summary(self, diff)
        self.assertEqual(diff["requirements"]["changed"], [])
        self.assertEqual(diff["suspectCandidates"]["items"], [])
        self.assertEqual(diff["warnings"], [])
        self.assertEqual(diff["old"]["modelGeneratedAt"], "2026-12-17T04:53:14Z")
        self.assertEqual(diff["new"]["modelGeneratedAt"], "2099-01-01T00:00:00Z")
        self.assertEqual(diff["old"]["project"], diff["new"]["project"])

    def test_only_metadata_changes_produce_zero_changes_and_no_suspects(self):
        """@verifies TW-LLR-019"""

        old = clone(EXTENDED_MODEL)
        new = clone(EXTENDED_MODEL)
        new["generatedAt"] = "2027-02-03T04:05:06Z"
        new["project"]["name"] = "另一个项目名称"
        new["project"]["baseline"] = "B-2"
        new["project"]["snapshotDate"] = "2027-02-01"
        new["tool"]["version"] = "9.9.9"
        new["sources"]["doorsSnapshots"][0]["sha256"] = "0" * 64
        new["sources"]["codeFiles"][0]["sha256"] = "1" * 64
        new["stats"]["coveragePct"] = 99.9
        new["issues"] = [{"type": "informational"}]
        new["gaps"] = []
        new["orphans"] = []
        new["codeContents"] = {"src/adm_input.c": "changed text only in derived map"}
        new["hierarchy"]["stats"]["links"] = 999
        new["hierarchy"]["stats"]["rawLinkRows"] = 123
        new["hierarchy"]["index"] = {"anything": "changed"}
        new["hierarchy"]["levels"][0]["name"] = "重命名级别显示名"
        new["hierarchy"]["sources"] = {"changed": "derived metadata"}
        new["hierarchy"]["issues"] = [{"type": "note"}]
        new["hierarchy"]["traceGaps"] = []
        # Requirement source metadata other than status is ignored.
        req = hierarchy_requirement(new, "SSY-LLR-001")
        req["source"]["module"] = "Renamed_Module"
        req["source"]["moduleVersion"] = "D.9"
        req["source"]["objectId"] = "999999"
        req["source"]["absoluteNumber"] = "9999"
        req["source"]["modified"] = "2030-01-01 00:00:00"
        req["source"]["file"] = "requirements/Renamed.doors.csv"
        req["source"]["row"] = 999
        req["source"]["kind"] = "other-kind"
        req["customMetadata"] = {"anything": [1, 2, 3]}
        # Link metadata other than status is ignored.
        link = hierarchy_link(new, "SSY-TOP-001", "SSY-HLR-001", "derives")
        link["linkId"] = "LNK-9999"
        link["id"] = "completely-new-local-id"
        link["relationLabel"] = "新标签"
        link["linkType"] = "DifferentTypeLabel"
        link["sourceRow"] = 777
        link["rawRelation"] = "raw-something"
        link["rawStatus"] = "raw-status"
        link["sourceModule"] = "/renamed/module"
        link["origin"] = "other-origin"
        diff = derive_baseline_diff(old, new)
        assert_zero_summary(self, diff)
        self.assertEqual(diff["requirements"]["changed"], [])
        self.assertEqual(diff["links"]["changed"], [])
        self.assertEqual(diff["suspectCandidates"]["items"], [])
        self.assertEqual(diff["danglingRelations"], [])
        self.assertEqual(diff["warnings"], [])
        self.assertEqual(diff["new"]["modelGeneratedAt"], "2027-02-03T04:05:06Z")
        self.assertEqual(diff["new"]["project"], "另一个项目名称")
        self.assertIs(diff["comparable"], True)


class OrderIndependenceDeterminismAndImmutabilityTests(unittest.TestCase):
    def _rich_pair(self):
        old = clone(EXTENDED_MODEL)
        new = clone(EXTENDED_MODEL)
        hierarchy_requirement(new, "SSY-LLR-001")["text"] = "正文 changes"
        hierarchy_requirement(new, "SSY-TOP-003")["title"] = "新的顶层标题"
        hierarchy_requirement(new, "SSY-HLR-007")["source"]["status"] = "Draft"
        new["hierarchy"]["requirements"] = [r for r in new["hierarchy"]["requirements"] if r["id"] != "SSY-HLR-008"]
        new["hierarchy"]["requirements"].append({"id": "ZZ-NEW-1", "level": "LLR", "title": "新增", "text": "新增正文"})
        for link in new["hierarchy"]["links"]:
            if link["upstreamId"] == "SSY-TOP-002" and link["downstreamId"] == "SSY-HLR-003" and link["relation"] == "derives":
                link["status"] = "inactive"
        new["hierarchy"]["links"].append({"upstreamId": "SSY-TOP-001", "downstreamId": "SSY-HLR-002", "relation": "verifies", "status": "active"})
        new["codeLocations"] = [c for c in new["codeLocations"] if c["uid"] != "loc-0015"]
        code_location(new, "loc-0013")["status"] = "orphan"
        new["codeLocations"].append({"uid": "loc-new", "requirementId": "SSY-LLR-001", "file": "src/adm_input.c", "symbol": "new_sym", "tag": "@satisfies", "status": "linked"})
        return old, new

    def test_input_order_does_not_change_output(self):
        old = clone(EXTENDED_MODEL)
        new = clone(EXTENDED_MODEL)
        hierarchy_requirement(new, "SSY-LLR-001")["text"] = "changed"
        hierarchy_requirement(new, "SSY-TOP-003")["title"] = "changed top"
        new["hierarchy"]["links"].append({"upstreamId": "SSY-TOP-001", "downstreamId": "SSY-HLR-002", "relation": "verifies", "status": "active"})
        new["codeLocations"] = list(reversed(new["codeLocations"]))
        expected = derive_baseline_diff(old, new)
        rng = random.Random(20261222)
        for _ in range(8):
            old_perm = clone(old)
            new_perm = clone(new)
            for model in (old_perm, new_perm):
                rng.shuffle(model["requirements"])
                rng.shuffle(model["hierarchy"]["requirements"])
                rng.shuffle(model["hierarchy"]["links"])
                rng.shuffle(model["codeLocations"])
                rng.shuffle(model["hierarchy"]["levels"])
                # Local row identifiers / line metadata are irrelevant too.
                for i, link in enumerate(model["hierarchy"]["links"]):
                    link["id"] = f"row-{rng.randrange(100000)}-{i}"
                    link["linkId"] = f"LNK-{rng.randrange(100000)}"
                    link["sourceRow"] = rng.randrange(1, 10000)
                for i, loc in enumerate(model["codeLocations"]):
                    loc["uid"] = f"local-{rng.randrange(100000)}-{i}"
                    loc["anchorLine"] = rng.randrange(1, 10000)
                    loc["tagLine"] = rng.randrange(1, 10000)
            got = derive_baseline_diff(old_perm, new_perm)
            self.assertEqual(got, expected)

    def test_repeated_calls_are_deterministic_and_json_serializable(self):
        old, new = self._rich_pair()
        first = derive_baseline_diff(old, new)
        second = derive_baseline_diff(old, new)
        third = diff_models(old, new)
        self.assertEqual(first, second)
        self.assertEqual(first, third)
        text1 = json.dumps(first, ensure_ascii=False, sort_keys=True, allow_nan=False)
        text2 = json.dumps(second, ensure_ascii=False, sort_keys=True, allow_nan=False)
        self.assertEqual(text1, text2)
        self.assertNotIn("NaN", text1)
        self.assertNotIn("Infinity", text1)
        for key in ("requirementsAdded", "requirementsRemoved", "requirementsChanged", "linksAdded", "linksRemoved", "linksChanged", "codeLocationsAdded", "codeLocationsRemoved", "codeLocationsChanged", "totalChanges", "suspectCandidateCount"):
            self.assertIs(type(first["summary"][key]), int)
        standalone = derive_suspect_candidates(old, new)
        self.assertEqual(standalone, first["suspectCandidates"])

    def test_inputs_are_never_mutated_including_on_validation_failure(self):
        """@verifies TW-LLR-018"""

        old, new = self._rich_pair()
        old_before = clone(old)
        new_before = clone(new)
        result = derive_baseline_diff(old, new)
        self.assertEqual(old, old_before)
        self.assertEqual(new, new_before)
        standalone = derive_suspect_candidates(old, new, diff=result)
        self.assertEqual(standalone, result["suspectCandidates"])
        self.assertEqual(old, old_before)
        self.assertEqual(new, new_before)
        # Mutating the returned result must not leak into inputs.
        result["summary"]["requirementsAdded"] = 999
        result["suspectCandidates"]["items"].clear()
        self.assertEqual(old, old_before)
        self.assertEqual(new, new_before)
        invalid = clone(EXTENDED_MODEL)
        invalid["hierarchy"]["links"].append(clone(invalid["hierarchy"]["links"][0]))
        invalid_before = clone(invalid)
        with self.assertRaises(DiffError):
            derive_baseline_diff(invalid, clone(EXTENDED_MODEL))
        self.assertEqual(invalid, invalid_before)

    def test_forward_and_reverse_are_symmetric(self):
        old, new = self._rich_pair()
        forward = derive_baseline_diff(old, new)
        backward = derive_baseline_diff(clone(new), clone(old))
        fs = forward["summary"]
        bs = backward["summary"]
        for left, right in [
            ("requirementsAdded", "requirementsRemoved"),
            ("requirementsRemoved", "requirementsAdded"),
            ("linksAdded", "linksRemoved"),
            ("linksRemoved", "linksAdded"),
            ("codeLocationsAdded", "codeLocationsRemoved"),
            ("codeLocationsRemoved", "codeLocationsAdded"),
        ]:
            self.assertEqual(fs[left], bs[right], left)
        for key in ("requirementsChanged", "linksChanged", "codeLocationsChanged", "totalChanges", "suspectCandidateCount"):
            self.assertEqual(fs[key], bs[key], key)
        self.assertEqual(forward["requirements"]["added"], backward["requirements"]["removed"])
        self.assertEqual(forward["requirements"]["removed"], backward["requirements"]["added"])
        self.assertEqual(forward["links"]["added"], backward["links"]["removed"])
        self.assertEqual(forward["links"]["removed"], backward["links"]["added"])
        self.assertEqual(forward["codeLocations"]["added"], backward["codeLocations"]["removed"])
        self.assertEqual(forward["codeLocations"]["removed"], backward["codeLocations"]["added"])
        for f_change, b_change in zip(forward["requirements"]["changed"], backward["requirements"]["changed"]):
            self.assertEqual(f_change["id"], b_change["id"])
            self.assertEqual(f_change["changedFields"], b_change["changedFields"])
            for field in f_change["changedFields"]:
                self.assertEqual(f_change["changes"][field]["old"], b_change["changes"][field]["new"])
                self.assertEqual(f_change["changes"][field]["new"], b_change["changes"][field]["old"])
        for f_change, b_change in zip(forward["links"]["changed"], backward["links"]["changed"]):
            self.assertEqual(f_change["changes"]["status"]["old"], b_change["changes"]["status"]["new"])
            self.assertEqual(f_change["changes"]["status"]["new"], b_change["changes"]["status"]["old"])
        for f_change, b_change in zip(forward["codeLocations"]["changed"], backward["codeLocations"]["changed"]):
            self.assertEqual(f_change["changes"]["status"]["old"], b_change["changes"]["status"]["new"])
            self.assertEqual(f_change["changes"]["status"]["new"], b_change["changes"]["status"]["old"])
        self.assertEqual(forward["old"], backward["new"])
        self.assertEqual(forward["new"], backward["old"])
        self.assertEqual(forward["dimensions"], backward["dimensions"])
        self.assertEqual(forward["suspectCandidates"]["items"], backward["suspectCandidates"]["items"])
        self.assertGreater(fs["suspectCandidateCount"], 0)
        self.assertGreater(fs["requirementsAdded"], 0)
        self.assertGreater(fs["codeLocationsChanged"], 0)
        self.assertGreater(fs["linksChanged"], 0)

    def test_rich_summary_counts_are_internally_consistent(self):
        old, new = self._rich_pair()
        diff = derive_baseline_diff(old, new)
        s = diff["summary"]
        self.assertEqual(s["requirementsAdded"], len(diff["requirements"]["added"]))
        self.assertEqual(s["requirementsRemoved"], len(diff["requirements"]["removed"]))
        self.assertEqual(s["requirementsChanged"], len(diff["requirements"]["changed"]))
        self.assertEqual(s["linksAdded"], len(diff["links"]["added"]))
        self.assertEqual(s["linksRemoved"], len(diff["links"]["removed"]))
        self.assertEqual(s["linksChanged"], len(diff["links"]["changed"]))
        self.assertEqual(s["codeLocationsAdded"], len(diff["codeLocations"]["added"]))
        self.assertEqual(s["codeLocationsRemoved"], len(diff["codeLocations"]["removed"]))
        self.assertEqual(s["codeLocationsChanged"], len(diff["codeLocations"]["changed"]))
        self.assertEqual(s["suspectCandidateCount"], len(diff["suspectCandidates"]["items"]))
        self.assertEqual(
            s["totalChanges"],
            s["requirementsAdded"] + s["requirementsRemoved"] + s["requirementsChanged"]
            + s["linksAdded"] + s["linksRemoved"] + s["linksChanged"]
            + s["codeLocationsAdded"] + s["codeLocationsRemoved"] + s["codeLocationsChanged"],
        )
        # Rich pair: three changed, one added and one removed requirement; one
        # added and one status-changed link; one added, one removed and one
        # status-changed code anchor.
        self.assertEqual(s["requirementsAdded"], 1)
        self.assertEqual(s["requirementsRemoved"], 1)
        self.assertEqual(s["requirementsChanged"], 3)
        self.assertEqual(s["linksAdded"], 1)
        self.assertEqual(s["linksRemoved"], 0)
        self.assertEqual(s["linksChanged"], 1)
        self.assertEqual(s["codeLocationsAdded"], 1)
        self.assertEqual(s["codeLocationsRemoved"], 1)
        self.assertEqual(s["codeLocationsChanged"], 1)
        self.assertEqual(s["totalChanges"], 10)
        # Candidate sanity: every item's endpoints/triggers agree with the diff.
        changed_ids = {c["id"]: c["changedFields"] for c in diff["requirements"]["changed"]}
        for item in diff["suspectCandidates"]["items"]:
            self.assertIsInstance(item["id"], str)
            self.assertEqual(item["status"], "unconfirmed")
            self.assertGreaterEqual(len(item["triggers"]), 1)
            self.assertEqual(item["trigger"], item["triggers"][0])
            for trigger in item["triggers"]:
                self.assertIn(trigger["changedArtifactId"], changed_ids)
                self.assertEqual(trigger["changedFields"], [f for f in changed_ids[trigger["changedArtifactId"]] if f in ("title", "text")])
            self.assertIn(item["relationKind"], ("hierarchy-link", "code-location"))
        # Only the changed TOP-003 creates new suspects; the added ZZ-NEW-1 has no explicit relation in old.
        self.assertEqual([i["relationKey"] for i in diff["suspectCandidates"]["items"] if "ZZ-NEW-1" in i["relationKey"]], [])


class SuspectApiTests(unittest.TestCase):
    def setUp(self):
        self.old = clone(EXTENDED_MODEL)
        self.new = clone(EXTENDED_MODEL)
        hierarchy_requirement(self.new, "SSY-LLR-001")["text"] = "变更正文"
        self.full_diff = derive_baseline_diff(self.old, self.new)

    def test_standalone_returns_only_suspect_candidates_and_accepts_matching_diff(self):
        """@verifies TW-LLR-020"""

        standalone = derive_suspect_candidates(self.old, self.new)
        self.assertEqual(set(standalone), {"rulesVersion", "status", "note", "triggerFields", "rules", "coverage", "items"})
        self.assertEqual(standalone, self.full_diff["suspectCandidates"])
        self.assertEqual(derive_suspect_candidates(self.old, self.new, diff=self.full_diff), standalone)
        self.assertEqual(standalone["rulesVersion"], "traceweave.suspect-rules/v1")
        self.assertEqual([r["id"] for r in standalone["rules"]], ["hierarchy-link-endpoint-substantive-change", "code-location-requirement-substantive-change"])

    def test_supplied_diff_is_verified_not_trusted(self):
        """@verifies TW-LLR-020"""

        tampered = clone(self.full_diff)
        tampered["summary"]["requirementsChanged"] = 0
        with self.assertRaises(DiffError) as ctx:
            derive_suspect_candidates(self.old, self.new, diff=tampered)
        self.assertEqual(ctx.exception.code, "diff-mismatch")
        self.assertIsInstance(ctx.exception, ValueError)
        # A valid diff computed for different models is also rejected.
        other_new = clone(self.new)
        hierarchy_requirement(other_new, "SSY-LLR-002")["text"] = "另一个变更"
        other_diff = derive_baseline_diff(self.old, other_new)
        with self.assertRaises(DiffError) as ctx2:
            derive_suspect_candidates(self.old, self.new, diff=other_diff)
        self.assertEqual(ctx2.exception.code, "diff-mismatch")
        # Only a full diff result is accepted, not a bare suspect mapping.
        with self.assertRaises(DiffError) as ctx3:
            derive_suspect_candidates(self.old, self.new, diff=self.full_diff["suspectCandidates"])
        self.assertEqual(ctx3.exception.code, "diff-mismatch")
        for bad in (None, [], "x"):
            if bad is None:
                continue
            with self.assertRaises(DiffError) as ctx4:
                derive_suspect_candidates(self.old, self.new, diff=bad)
            self.assertEqual(ctx4.exception.code, "invalid-diff")
        self.assertEqual(self.full_diff["summary"]["requirementsChanged"], 1)  # supplied mapping untouched

    def test_diff_parameter_does_not_mutate_caller_mapping(self):
        """@verifies TW-LLR-020"""

        supplied = clone(self.full_diff)
        before = clone(supplied)
        result = derive_suspect_candidates(self.old, self.new, diff=supplied)
        self.assertEqual(supplied, before)
        result["items"].clear()
        self.assertEqual(len(supplied["suspectCandidates"]["items"]), 2)

    def test_identical_models_with_matching_diff_have_no_items(self):
        """@verifies TW-LLR-020"""

        d = derive_baseline_diff(self.old, self.old)
        out = derive_suspect_candidates(self.old, self.old, diff=d)
        self.assertEqual(out["items"], [])
        self.assertEqual(out["status"], "machine-candidates-unconfirmed")


class ValidationTests(unittest.TestCase):
    def base(self):
        return {"schemaVersion": "traceweave/v1", "generatedAt": None, "project": {"name": "P"}, "requirements": [{"id": "A", "title": "t", "text": "x", "source": {"status": "Approved"}}], "codeLocations": []}

    def assert_code(self, old, new, code, path_fragment=None):
        with self.assertRaises(DiffError) as ctx:
            derive_baseline_diff(old, new)
        exc = ctx.exception
        self.assertIsInstance(exc, ValueError)
        self.assertEqual(exc.code, code)
        self.assertTrue(exc.message)
        self.assertEqual(str(exc), exc.message)
        if path_fragment is not None:
            self.assertIsInstance(exc.path, str)
            self.assertTrue(
                exc.path == path_fragment
                or exc.path.startswith(path_fragment + ".")
                or exc.path.startswith(path_fragment + "["),
                f"path {exc.path!r} does not start at {path_fragment!r}",
            )
            self.assertIn(exc.path, exc.message)

    def test_invalid_root_and_metadata(self):
        """@verifies TW-LLR-018"""

        valid = self.base()
        for bad in (None, [], "text", 3, True):
            self.assert_code(bad, valid, "model-not-mapping", "old")
            self.assert_code(valid, bad, "model-not-mapping", "new")
        self.assert_code({**valid, "schemaVersion": "traceweave/v2"}, clone(valid), "unsupported-schema-version", "old.schemaVersion")
        self.assert_code({**valid, "schemaVersion": 7}, clone(valid), "unsupported-schema-version", "old.schemaVersion")
        self.assert_code({**valid, "generatedAt": 123}, clone(valid), "invalid-metadata", "old.generatedAt")
        self.assert_code({**valid, "project": ["x"]}, clone(valid), "invalid-metadata", "old.project")
        self.assert_code({**valid, "project": {"name": 123}}, clone(valid), "invalid-metadata", "old.project.name")
        weird = {k: v for k, v in valid.items() if k != "schemaVersion"}
        self.assertEqual(derive_baseline_diff(weird, clone(weird))["summary"]["totalChanges"], 0)

    def test_invalid_requirements(self):
        """@verifies TW-LLR-018"""

        valid = self.base()
        for requirements in (None, "x", {}, [1], [{}], [{"id": ""}], [{"id": "   "}], [{"id": 7}]):
            self.assert_code({**valid, "requirements": requirements}, clone(valid), "requirements-invalid" if not isinstance(requirements, list) else "requirement-invalid", "old.requirements")
        missing = {k: v for k, v in valid.items() if k != "requirements"}
        self.assert_code(missing, clone(valid), "requirements-invalid", "old.requirements")
        dup = clone(valid)
        dup["requirements"].append(clone(dup["requirements"][0]))
        self.assert_code(dup, clone(valid), "requirement-id-duplicate", "old.requirements[1].id")
        for field, bad in [("title", {"nested": 1}), ("text", ["list"]), ("status", {"x": 1}), ("source", {"status": ["bad"]})]:
            bad_req = clone(valid)
            bad_req["requirements"][0][field] = bad
            self.assert_code(bad_req, clone(valid), "requirement-invalid", "old.requirements[0]")
        for bad_number in (float("nan"), float("inf"), float("-inf")):
            bad_req = clone(valid)
            bad_req["requirements"][0]["title"] = bad_number
            self.assert_code(bad_req, clone(valid), "non-finite-number", "old.requirements[0].title")

    def test_invalid_hierarchy_overlay_shapes(self):
        """@verifies TW-LLR-018"""

        valid = self.base()
        for hierarchy, code in [
            ("x", "hierarchy-invalid"),
            ({"links": []}, "hierarchy-requirements-invalid"),
            ({"requirements": [], "links": {}}, "hierarchy-links-invalid"),
            ({"requirements": {}}, "hierarchy-requirements-invalid"),
        ]:
            self.assert_code({**valid, "hierarchy": hierarchy}, clone(valid), code, "old.hierarchy")
        no_level = clone(valid)
        no_level["hierarchy"] = {"requirements": [{"id": "T", "title": "t", "text": "x"}], "links": []}
        self.assert_code(no_level, clone(valid), "requirement-invalid", "old.hierarchy.requirements[0].level")
        bad_schema = {**valid, "hierarchy": {"schemaVersion": "traceweave.hierarchy/v2", "requirements": [], "links": []}}
        self.assert_code(bad_schema, clone(valid), "unsupported-schema-version", "old.hierarchy.schemaVersion")
        # Hierarchy overlay is authoritative: base requirements need not be present when it is.
        overlay_only = {"hierarchy": {"requirements": [{"id": "T", "level": "TOP", "title": "t", "text": "x"}], "links": []}, "codeLocations": []}
        diff = derive_baseline_diff(overlay_only, clone(overlay_only))
        self.assertEqual(diff["old"]["scope"], {"levels": ["TOP"], "hasHierarchy": True})

    def test_invalid_links(self):
        """@verifies TW-LLR-018
        @verifies TW-LLR-019
        """

        valid = self.base()
        good = {"upstreamId": "A", "downstreamId": "B", "relation": "derives", "status": "active"}
        for bad_link in (1, {}, {"upstreamId": "A", "downstreamId": "B"}, {"upstreamId": "", "downstreamId": "B", "relation": "r"}, {"upstreamId": "A", "downstreamId": 3, "relation": "r"}, {"upstreamId": "A", "downstreamId": "B", "relation": "r", "status": {"x": 1}}):
            model = {**valid, "hierarchy": {"requirements": [], "links": [bad_link]}}
            self.assert_code(model, clone(valid), "link-invalid", "old.hierarchy.links[0]")
        dup = {**valid, "hierarchy": {"requirements": [], "links": [clone(good), clone(good)]}}
        self.assert_code(dup, clone(valid), "link-key-duplicate", "old.hierarchy.links[1]")
        # Same endpoints with a different relation are NOT duplicates.
        distinct = {**valid, "hierarchy": {"requirements": [], "links": [clone(good), {**good, "relation": "verifies"}]}}
        self.assertEqual(derive_baseline_diff(distinct, clone(distinct))["summary"]["totalChanges"], 0)

    def test_invalid_code_locations(self):
        """@verifies TW-LLR-018
        @verifies TW-LLR-019
        """

        valid = self.base()
        good = {"requirementId": "A", "file": "a.c", "symbol": "fn", "tag": "@satisfies", "status": "linked"}
        for raw in (None, "x", {}):
            self.assert_code({**valid, "codeLocations": raw}, clone(valid), "code-locations-invalid", "old.codeLocations")
        missing = {k: v for k, v in valid.items() if k != "codeLocations"}
        self.assert_code(missing, clone(valid), "code-locations-invalid", "old.codeLocations")
        for bad in (1, {}, {**good, "requirementId": ""}, {**good, "file": " "}, {**good, "symbol": 5}, {**good, "tag": None}, {**good, "status": ["linked"]}):
            self.assert_code({**valid, "codeLocations": [bad]}, clone(valid), "code-location-invalid", "old.codeLocations[0]")
        dup = {**valid, "codeLocations": [clone(good), {**good, "uid": "other", "anchorLine": 999}]}
        self.assert_code(dup, clone(valid), "code-location-key-duplicate", "old.codeLocations[1]")

    def test_new_side_errors_are_classified_and_no_partial_result_escapes(self):
        """@verifies TW-LLR-018"""

        valid = self.base()
        bad_new = clone(valid)
        bad_new["requirements"].append(clone(bad_new["requirements"][0]))
        with self.assertRaises(DiffError) as ctx:
            derive_baseline_diff(valid, bad_new)
        self.assertEqual(ctx.exception.code, "requirement-id-duplicate")
        self.assertEqual(ctx.exception.path, "new.requirements[1].id")
        # Validation happens before any suspect generation even if old would produce changes.
        old = clone(EXTENDED_MODEL)
        new = clone(EXTENDED_MODEL)
        hierarchy_requirement(new, "SSY-LLR-001")["text"] = "changed"
        new["hierarchy"]["links"].append(clone(new["hierarchy"]["links"][0]))
        with self.assertRaises(DiffError):
            derive_baseline_diff(old, new)
        with self.assertRaises(DiffError):
            derive_suspect_candidates(old, new)

    def test_diff_error_is_stable_valueerror_subclass(self):
        """@verifies TW-LLR-018"""

        try:
            derive_baseline_diff({}, {"requirements": [], "codeLocations": []})
        except DiffError as exc:
            self.assertEqual(exc.code, "requirements-invalid")
            self.assertEqual(exc.path, "old.requirements")
            self.assertTrue(exc.message.startswith("old.requirements:"))
            self.assertEqual(exc.args, (exc.message,))
        else:
            self.fail("DiffError not raised")


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(PLATFORM_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        return subprocess.run(
            [sys.executable, "-m", "traceweave_platform.diffing", *args],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_cli_stdout_matches_function_and_does_not_modify_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_path = Path(tmp) / "old.json"
            new_path = Path(tmp) / "new.json"
            old = clone(EXTENDED_MODEL)
            new = clone(EXTENDED_MODEL)
            hierarchy_requirement(new, "SSY-LLR-001")["text"] = "CLI 变更正文"
            old_text = json.dumps(old, ensure_ascii=False)
            new_text = json.dumps(new, ensure_ascii=False)
            old_path.write_text(old_text, encoding="utf-8")
            new_path.write_text(new_text, encoding="utf-8")
            completed = self.run_cli(str(old_path), str(new_path))
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(completed.stderr, "")
            self.assertEqual(json.loads(completed.stdout), derive_baseline_diff(old, new))
            self.assertEqual(old_path.read_text(encoding="utf-8"), old_text)
            self.assertEqual(new_path.read_text(encoding="utf-8"), new_text)

    def test_cli_out_writes_atomic_output_and_no_stdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_path = Path(tmp) / "old.json"
            new_path = Path(tmp) / "new.json"
            out_path = Path(tmp) / "nested-diff.json"
            old = clone(BASE_MODEL)
            new = clone(BASE_MODEL)
            base_requirement(new, "SSY-LLR-001")["text"] = "changed base text"
            old_path.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
            new_path.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
            completed = self.run_cli(str(old_path), str(new_path), "--out", str(out_path))
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(completed.stdout, "")
            result = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(result, derive_baseline_diff(old, new))
            self.assertEqual(result["summary"]["suspectCandidateCount"], 1)
            self.assertEqual([p.name for p in Path(tmp).glob(".traceweave-diff-*")], [])
            # "--out -" means stdout.
            completed2 = self.run_cli(str(old_path), str(new_path), "--out", "-")
            self.assertEqual(completed2.returncode, 0)
            self.assertEqual(json.loads(completed2.stdout), result)

    def test_cli_invalid_json_returns_2_without_writing_output(self):
        """@verifies TW-LLR-020"""

        with tempfile.TemporaryDirectory() as tmp:
            old_path = Path(tmp) / "old.json"
            new_path = Path(tmp) / "new.json"
            out_path = Path(tmp) / "diff.json"
            old_path.write_text("{not json", encoding="utf-8")
            new_path.write_text(json.dumps(BASE_MODEL), encoding="utf-8")
            completed = self.run_cli(str(old_path), str(new_path), "--out", str(out_path))
            self.assertEqual(completed.returncode, 2)
            self.assertIn("invalid-json", completed.stderr)
            self.assertFalse(out_path.exists())
            # Invalid model shape also fails closed with stable code.
            old_path.write_text(json.dumps({"requirements": "oops"}), encoding="utf-8")
            completed2 = self.run_cli(str(old_path), str(new_path), "--out", str(out_path))
            self.assertEqual(completed2.returncode, 2)
            self.assertIn("requirements-invalid", completed2.stderr)
            self.assertFalse(out_path.exists())

    def test_cli_rejects_non_finite_json_numbers(self):
        """@verifies TW-LLR-020"""

        with tempfile.TemporaryDirectory() as tmp:
            old_path = Path(tmp) / "old.json"
            new_path = Path(tmp) / "new.json"
            old_path.write_text('{"requirements": [{"id": "A", "title": NaN}], "codeLocations": []}', encoding="utf-8")
            new_path.write_text('{"requirements": [], "codeLocations": []}', encoding="utf-8")
            completed = self.run_cli(str(old_path), str(new_path))
            self.assertEqual(completed.returncode, 2)
            self.assertIn("non-finite-number", completed.stderr)
            self.assertEqual(completed.stdout, "")

    def test_cli_refuses_to_overwrite_input_and_files_unchanged(self):
        """@verifies TW-LLR-020"""

        with tempfile.TemporaryDirectory() as tmp:
            old_path = Path(tmp) / "old.json"
            new_path = Path(tmp) / "new.json"
            old_text = json.dumps(BASE_MODEL, ensure_ascii=False)
            new_text = json.dumps(EXTENDED_MODEL, ensure_ascii=False)
            old_path.write_text(old_text, encoding="utf-8")
            new_path.write_text(new_text, encoding="utf-8")
            for target in (old_path, new_path):
                completed = self.run_cli(str(old_path), str(new_path), "--out", str(target))
                self.assertEqual(completed.returncode, 2)
                self.assertIn("output-overwrites-input", completed.stderr)
            self.assertEqual(old_path.read_text(encoding="utf-8"), old_text)
            self.assertEqual(new_path.read_text(encoding="utf-8"), new_text)

    def test_cli_missing_input_reports_read_error(self):
        """@verifies TW-LLR-020"""

        completed = self.run_cli("/definitely/not/here/old.json", "/definitely/not/here/new.json")
        self.assertEqual(completed.returncode, 2)
        self.assertIn("input-read-error", completed.stderr)


class ScaleSmokeTests(unittest.TestCase):
    def test_six_thousand_requirements_in_memory_is_fast_and_correct(self):
        count = 6000
        requirements = [
            {
                "id": f"GEN-{i:05d}",
                "level": "LLR",
                "title": f"Generated requirement {i}",
                "text": f"Text for generated requirement {i}.",
                "source": {"status": "Approved"},
            }
            for i in range(count)
        ]
        links = [
            {"upstreamId": f"GEN-{i:05d}", "downstreamId": f"GEN-{i + 1:05d}", "relation": "refines", "status": "active"}
            for i in range(count - 1)
        ]
        code_locations = [
            {"uid": f"uid-{i}", "requirementId": f"GEN-{i:05d}", "file": f"src/module_{i % 60}.c", "symbol": f"gen_fn_{i}", "tag": "@satisfies", "status": "linked"}
            for i in range(count)
        ]
        old = {"schemaVersion": "traceweave/v1", "requirements": requirements, "hierarchy": {"requirements": requirements, "links": links}, "codeLocations": code_locations}
        new = clone(old)
        changed_indexes = list(range(0, count, 1000))  # 6 changed requirements
        for i in changed_indexes:
            new["hierarchy"]["requirements"][i]["text"] += " Changed."
        diff = derive_baseline_diff(old, new)
        self.assertEqual(diff["summary"]["requirementsChanged"], len(changed_indexes))
        self.assertEqual(diff["summary"]["requirementsAdded"], 0)
        self.assertEqual(diff["summary"]["linksAdded"], 0)
        # Each changed requirement is an endpoint of its incoming link (except
        # index 0), its outgoing link, and its code anchor -> 17 candidates.
        self.assertEqual(diff["summary"]["suspectCandidateCount"], 3 * len(changed_indexes) - 1)
        self.assertEqual(diff["summary"]["totalChanges"], len(changed_indexes))
        self.assertEqual(diff["summary"]["codeLocationsAdded"], 0)
        self.assertEqual(diff["old"]["scope"], {"levels": ["LLR"], "hasHierarchy": True})
        self.assertEqual(len(diff["suspectCandidates"]["items"]), 17)
        # Reverse is symmetric.
        rev = derive_baseline_diff(new, old)
        self.assertEqual(rev["summary"]["suspectCandidateCount"], 17)
        self.assertEqual([r["id"] for r in rev["requirements"]["changed"]], [f"GEN-{i:05d}" for i in changed_indexes])
        self.assertEqual(rev["summary"]["requirementsRemoved"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
