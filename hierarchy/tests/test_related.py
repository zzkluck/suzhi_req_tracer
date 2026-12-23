from __future__ import annotations

import copy
import json
import unittest

from _support import EXT, read_model, run_cli, temp_dir
from tw_hierarchy.related import (
    MAX_TRACED_PATHS,
    RelatedError,
    related_code,
    related_requirement,
)


class RequirementRelatedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = read_model()
        cls.h = cls.m["hierarchy"]
        cls.req = {r["id"]: r for r in cls.h["requirements"]}
        cls.link_by_id = {l["id"]: l for l in cls.h["links"]}
        cls.idx = cls.h["index"]["byRequirement"]

    def test_top_requirement_to_all_descendants_and_code(self):
        """
        @verifies TW-LLR-063
        """
        r = related_requirement(self.m, "SSY-TOP-001")
        self.assertEqual(r["schemaVersion"], "traceweave.related/v1")
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["selected"], {
            "kind": "requirement", "id": "SSY-TOP-001", "level": "TOP",
            "title": "提供可信的大气数据采样与飞行参数计算",
        })
        self.assertEqual(r["ancestors"], [])
        self.assertEqual([d["id"] for d in r["descendants"]],
                         ["SSY-HLR-001", "SSY-HLR-002", "SSY-LLR-001", "SSY-LLR-002",
                          "SSY-LLR-003", "SSY-LLR-004"])
        self.assertEqual([d["distance"] for d in r["descendants"]], [1, 1, 2, 2, 2, 2])
        self.assertEqual([l["uid"] for l in r["codeLocations"]],
                         ["loc-0005", "loc-0006", "loc-0007", "loc-0008", "loc-0013", "loc-0014"])
        for loc in r["codeLocations"]:
            self.assertEqual(loc["viaRequirementIds"][0], "SSY-TOP-001")
            self.assertEqual(loc["viaRequirementIds"][-1], loc["requirementId"])
            self.assertEqual(loc["status"], "linked")
        self.assertEqual([(p["requirementIds"], p["linkIds"], p["codeLocationUids"]) for p in r["tracedPaths"]], [
            (["SSY-TOP-001", "SSY-HLR-001", "SSY-LLR-001"], ["link-0001", "link-0011"], ["loc-0013"]),
            (["SSY-TOP-001", "SSY-HLR-001", "SSY-LLR-002"], ["link-0001", "link-0012"], ["loc-0014"]),
            (["SSY-TOP-001", "SSY-HLR-002", "SSY-LLR-003"], ["link-0002", "link-0013"], ["loc-0005", "loc-0007"]),
            (["SSY-TOP-001", "SSY-HLR-002", "SSY-LLR-004"], ["link-0002", "link-0014"], ["loc-0006", "loc-0008"]),
        ])
        for p in r["tracedPaths"]:
            self.assertEqual(p["levels"], ["TOP", "HLR", "LLR"])
            self.assertEqual(p["leafId"], "SSY-LLR-001" if "001" in p["requirementIds"][-1] and p["codeLocationUids"] == ["loc-0013"] else p["leafId"])
            self.assertEqual(p["leafLevel"], "LLR")
        self.assertEqual(r["counts"], {
            "ancestors": 0, "descendants": 6, "codeLocations": 6, "tracedPaths": 4,
            "unresolvedAnnotations": 0,
        })
        self.assertFalse(r["tracedPathsTruncated"])
        self.assertEqual(list(r), [
            "schemaVersion", "status", "selected", "ancestors", "descendants", "codeLocations",
            "tracedPaths", "tracedPathsTruncated", "unresolvedAnnotations", "counts", "note",
        ])

    def test_multi_parent_hlr_005_all_paths_preserved(self):
        """
        @verifies TW-LLR-063
        """
        r = related_requirement(self.m, "SSY-HLR-005")
        self.assertEqual([a["id"] for a in r["ancestors"]], ["SSY-TOP-003", "SSY-TOP-004"])
        self.assertEqual([a["pathIds"] for a in r["ancestors"]],
                         [["SSY-TOP-003", "SSY-HLR-005"], ["SSY-TOP-004", "SSY-HLR-005"]])
        self.assertEqual([a["pathCount"] for a in r["ancestors"]], [1, 1])
        self.assertEqual([d["id"] for d in r["descendants"]],
                         ["SSY-LLR-008", "SSY-LLR-009", "SSY-LLR-012"])
        self.assertEqual([l["uid"] for l in r["codeLocations"]], ["loc-0012"])
        self.assertEqual(r["codeLocations"][0]["viaRequirementIds"], ["SSY-HLR-005", "SSY-LLR-012"])
        got = [(p["requirementIds"], p["linkIds"], p["codeLocationUids"]) for p in r["tracedPaths"]]
        self.assertEqual(got, [
            (["SSY-TOP-003", "SSY-HLR-005", "SSY-LLR-008"], ["link-0006", "link-0020"], []),
            (["SSY-TOP-003", "SSY-HLR-005", "SSY-LLR-009"], ["link-0006", "link-0021"], []),
            (["SSY-TOP-003", "SSY-HLR-005", "SSY-LLR-012"], ["link-0006", "link-0022"], ["loc-0012"]),
            (["SSY-TOP-004", "SSY-HLR-005", "SSY-LLR-008"], ["link-0009", "link-0020"], []),
            (["SSY-TOP-004", "SSY-HLR-005", "SSY-LLR-009"], ["link-0009", "link-0021"], []),
            (["SSY-TOP-004", "SSY-HLR-005", "SSY-LLR-012"], ["link-0009", "link-0022"], ["loc-0012"]),
        ])
        self.assertEqual(r["counts"]["tracedPaths"], 6)
        # The reversed raw rows are represented by their normalized link ids.
        self.assertEqual(self.link_by_id["link-0009"]["rawDirection"], "reversed")
        self.assertEqual(self.link_by_id["link-0022"]["rawDirection"], "reversed")

    def test_llr_012_multi_parent_counts_all_paths(self):
        """
        @verifies TW-LLR-063
        """
        r = related_requirement(self.m, "SSY-LLR-012")
        self.assertEqual([a["id"] for a in r["ancestors"]],
                         ["SSY-HLR-004", "SSY-HLR-005", "SSY-TOP-003", "SSY-TOP-004"])
        self.assertEqual([a["distance"] for a in r["ancestors"]], [1, 1, 2, 2])
        by_id = {a["id"]: a for a in r["ancestors"]}
        self.assertEqual(by_id["SSY-TOP-003"]["pathCount"], 2)
        self.assertEqual(by_id["SSY-TOP-003"]["pathIds"], ["SSY-TOP-003", "SSY-HLR-004", "SSY-LLR-012"])
        self.assertEqual(by_id["SSY-TOP-004"]["pathCount"], 1)
        self.assertEqual(by_id["SSY-TOP-004"]["pathIds"], ["SSY-TOP-004", "SSY-HLR-005", "SSY-LLR-012"])
        self.assertEqual([(p["requirementIds"], p["linkIds"], p["codeLocationUids"]) for p in r["tracedPaths"]], [
            (["SSY-TOP-003", "SSY-HLR-004", "SSY-LLR-012"], ["link-0005", "link-0019"], ["loc-0012"]),
            (["SSY-TOP-003", "SSY-HLR-005", "SSY-LLR-012"], ["link-0006", "link-0022"], ["loc-0012"]),
            (["SSY-TOP-004", "SSY-HLR-005", "SSY-LLR-012"], ["link-0009", "link-0022"], ["loc-0012"]),
        ])
        self.assertEqual(r["descendants"], [])
        self.assertEqual([l["uid"] for l in r["codeLocations"]], ["loc-0012"])
        self.assertEqual(r["codeLocations"][0]["viaRequirementIds"], ["SSY-LLR-012"])

    def test_llr_011_multi_parent_and_two_locations(self):
        """
        @verifies TW-LLR-063
        """
        r = related_requirement(self.m, "SSY-LLR-011")
        self.assertEqual([a["id"] for a in r["ancestors"]],
                         ["SSY-HLR-003", "SSY-HLR-007", "SSY-TOP-002", "SSY-TOP-003"])
        pc = {a["id"]: a["pathCount"] for a in r["ancestors"]}
        self.assertEqual(pc, {"SSY-HLR-003": 1, "SSY-HLR-007": 1, "SSY-TOP-002": 2, "SSY-TOP-003": 1})
        self.assertEqual([l["uid"] for l in r["codeLocations"]], ["loc-0001", "loc-0004"])
        self.assertEqual([(p["requirementIds"], p["linkIds"], p["codeLocationUids"]) for p in r["tracedPaths"]], [
            (["SSY-TOP-002", "SSY-HLR-003", "SSY-LLR-011"], ["link-0003", "link-0016"], ["loc-0001", "loc-0004"]),
            (["SSY-TOP-002", "SSY-HLR-007", "SSY-LLR-011"], ["link-0004", "link-0024"], ["loc-0001", "loc-0004"]),
            (["SSY-TOP-003", "SSY-HLR-007", "SSY-LLR-011"], ["link-0008", "link-0024"], ["loc-0001", "loc-0004"]),
        ])

    def test_llr_010_counts_top003_two_paths(self):
        """
        @verifies TW-LLR-063
        """
        r = related_requirement(self.m, "SSY-LLR-010")
        self.assertEqual([a["id"] for a in r["ancestors"]],
                         ["SSY-HLR-006", "SSY-HLR-007", "SSY-TOP-002", "SSY-TOP-003"])
        pc = {a["id"]: a["pathCount"] for a in r["ancestors"]}
        self.assertEqual(pc["SSY-TOP-003"], 2)
        self.assertEqual(pc["SSY-TOP-002"], 1)
        self.assertEqual([l["uid"] for l in r["codeLocations"]], ["loc-0015"])
        paths = [(p["requirementIds"], p["linkIds"], p["codeLocationUids"]) for p in r["tracedPaths"]]
        self.assertIn((["SSY-TOP-003", "SSY-HLR-006", "SSY-LLR-010"], ["link-0007", "link-0023"], ["loc-0015"]), paths)
        self.assertIn((["SSY-TOP-003", "SSY-HLR-007", "SSY-LLR-010"], ["link-0008", "link-0025"], ["loc-0015"]), paths)
        self.assertIn((["SSY-TOP-002", "SSY-HLR-007", "SSY-LLR-010"], ["link-0004", "link-0025"], ["loc-0015"]), paths)
        self.assertEqual(len(paths), 3)

    def test_hlr_008_trace_gap_keeps_ancestors_and_explains(self):
        """
        @verifies TW-LLR-063
        """
        r = related_requirement(self.m, "SSY-HLR-008")
        self.assertEqual(r["status"], "ok")
        self.assertEqual([a["id"] for a in r["ancestors"]], ["SSY-TOP-004"])
        self.assertEqual(r["descendants"], [])
        self.assertEqual(r["codeLocations"], [])
        self.assertEqual([(p["requirementIds"], p["linkIds"], p["codeLocationUids"], p["leafId"], p["leafLevel"])
                          for p in r["tracedPaths"]],
                         [(["SSY-TOP-004", "SSY-HLR-008"], ["link-0010"], [], "SSY-HLR-008", "HLR")])
        self.assertIn("trace gap", r["note"])
        self.assertEqual(r["counts"], {"ancestors": 1, "descendants": 0, "codeLocations": 0,
                                       "tracedPaths": 1, "unresolvedAnnotations": 0})

    def test_llr_008_code_gap_is_not_no_annotation_requirement(self):
        """
        @verifies TW-LLR-063
        """
        r = related_requirement(self.m, "SSY-LLR-008")
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["descendants"], [])
        self.assertEqual(r["codeLocations"], [])
        self.assertEqual([a["id"] for a in r["ancestors"]],
                         ["SSY-HLR-005", "SSY-TOP-003", "SSY-TOP-004"])
        self.assertEqual(len(r["tracedPaths"]), 2)
        self.assertTrue(all(p["codeLocationUids"] == [] for p in r["tracedPaths"]))
        self.assertIn("没有已链接的代码位置", r["note"])

    def test_all_requirements_queries_are_consistent_and_deterministic(self):
        """
        @verifies TW-LLR-063
        """
        seen_paths = 0
        for req in self.h["requirements"]:
            rid = req["id"]
            first = related_requirement(self.m, rid)
            second = related_requirement(self.m, rid)
            self.assertEqual(first, second)
            self.assertEqual(first["status"], "ok")
            self.assertEqual(first["selected"]["id"], rid)
            self.assertEqual(first["selected"]["level"], req["level"])
            self.assertEqual({a["id"] for a in first["ancestors"]}, set(self.idx[rid]["ancestorIds"]))
            self.assertEqual({d["id"] for d in first["descendants"]}, set(self.idx[rid]["descendantIds"]))
            self.assertEqual(first["ancestors"], sorted(first["ancestors"], key=lambda a: (a["distance"], a["id"] in ())))
            distances = [a["distance"] for a in first["ancestors"]]
            self.assertEqual(distances, sorted(distances))
            distances = [d["distance"] for d in first["descendants"]]
            self.assertEqual(distances, sorted(distances))
            # Ancestor witnesses are valid directed paths ending at the selected node.
            for a in first["ancestors"]:
                self.assertEqual(a["pathIds"][0], a["id"])
                self.assertEqual(a["pathIds"][-1], rid)
                self.assertEqual(len(a["pathIds"]) - 1, a["distance"])
                self.assertGreaterEqual(a["pathCount"], 1)
                for left, right in zip(a["pathIds"], a["pathIds"][1:]):
                    self.assertTrue(any(l["upstreamId"] == left and l["downstreamId"] == right for l in self.h["links"]))
            for d in first["descendants"]:
                self.assertEqual(d["pathIds"][0], rid)
                self.assertEqual(d["pathIds"][-1], d["id"])
                self.assertEqual(len(d["pathIds"]) - 1, d["distance"])
            expected_code_ids = set()
            for other in self.idx[rid]["descendantIds"] + [rid]:
                if self.req[other]["level"] == "LLR":
                    expected_code_ids.update(self.idx[other]["codeLocationUids"])
            self.assertEqual({l["uid"] for l in first["codeLocations"]}, expected_code_ids)
            self.assertEqual(len(first["codeLocations"]), len(expected_code_ids))
            self.assertGreaterEqual(len(first["tracedPaths"]), 1)
            seen_paths += len(first["tracedPaths"])
            for p in first["tracedPaths"]:
                nodes = p["requirementIds"]
                self.assertIn(rid, nodes)
                self.assertEqual(nodes[0], p["requirementIds"][0])
                self.assertEqual(nodes[-1], p["leafId"])
                self.assertEqual(self.idx[nodes[0]]["upstreamIds"], [])
                self.assertEqual(self.idx[nodes[-1]]["downstreamIds"], [])
                self.assertEqual(p["levels"], [self.req[n]["level"] for n in nodes])
                self.assertEqual(len(p["linkIds"]), len(nodes) - 1)
                for i, link_id in enumerate(p["linkIds"]):
                    link = self.link_by_id[link_id]
                    self.assertEqual(link["upstreamId"], nodes[i])
                    self.assertEqual(link["downstreamId"], nodes[i + 1])
                if self.req[nodes[-1]]["level"] == "LLR":
                    self.assertEqual(p["codeLocationUids"], self.idx[nodes[-1]]["codeLocationUids"])
                else:
                    self.assertEqual(p["codeLocationUids"], [])
            self.assertEqual(first["counts"]["ancestors"], len(first["ancestors"]))
            self.assertEqual(first["counts"]["descendants"], len(first["descendants"]))
            self.assertEqual(first["counts"]["codeLocations"], len(first["codeLocations"]))
            self.assertEqual(first["counts"]["tracedPaths"], len(first["tracedPaths"]))
        self.assertGreater(seen_paths, 25)

    def test_unknown_requirement_and_broken_model(self):
        with self.assertRaises(RelatedError) as ctx:
            related_requirement(self.m, "SSY-LLR-099")
        self.assertEqual(ctx.exception.code, "requirement-not-found")
        with self.assertRaises(RelatedError) as ctx:
            related_requirement(self.m, "")
        self.assertEqual(ctx.exception.code, "requirement-not-found")
        broken = copy.deepcopy(self.m); del broken["hierarchy"]
        with self.assertRaises(RelatedError) as ctx:
            related_requirement(broken, "SSY-TOP-001")
        self.assertEqual(ctx.exception.code, "missing-hierarchy")
        with self.assertRaises(RelatedError) as ctx:
            related_requirement({"schemaVersion": "other"}, "X")
        self.assertEqual(ctx.exception.code, "invalid-model")


class CodeRelatedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = read_model()
        cls.base_locs = {l["uid"]: l for l in cls.m["codeLocations"]}
        cls.h = cls.m["hierarchy"]
        cls.req = {r["id"]: r for r in cls.h["requirements"]}

    def test_multi_tag_function_block_by_symbol(self):
        """
        @verifies TW-LLR-063
        """
        r = related_code(self.m, "src/adm_alert.c", symbol="adm_alert_update")
        self.assertEqual(r["schemaVersion"], "traceweave.related/v1")
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["selected"], {
            "kind": "code", "id": "src/adm_alert.c#adm_alert_update",
            "file": "src/adm_alert.c", "symbol": "adm_alert_update", "line": None,
        })
        self.assertEqual(r["descendants"], [])
        self.assertEqual([l["uid"] for l in r["codeLocations"]], ["loc-0003", "loc-0004"])
        self.assertEqual([l["uid"] for l in r["codeLocations"]], [l["uid"] for l in r["codeLocations"] if l == self.base_locs[l["uid"]]])
        self.assertEqual(r["unresolvedAnnotations"], [])
        self.assertEqual([a["id"] for a in r["ancestors"]],
                         ["SSY-LLR-005", "SSY-LLR-011", "SSY-HLR-003", "SSY-HLR-007",
                          "SSY-TOP-002", "SSY-TOP-003"])
        self.assertEqual([a["distance"] for a in r["ancestors"]], [0, 0, 1, 1, 2, 2])
        self.assertEqual([a["matched"] for a in r["ancestors"]], [True, True, False, False, False, False])
        self.assertTrue(all(a["matched"] is False for a in r["ancestors"][2:]))
        by_id = {a["id"]: a for a in r["ancestors"]}
        self.assertEqual(by_id["SSY-LLR-005"]["pathIds"], ["SSY-LLR-005"])
        self.assertEqual(by_id["SSY-HLR-003"]["pathIds"], ["SSY-HLR-003", "SSY-LLR-005"])
        self.assertEqual(by_id["SSY-HLR-003"]["pathCount"], 2)
        self.assertEqual(by_id["SSY-HLR-007"]["pathCount"], 1)
        self.assertEqual(by_id["SSY-TOP-002"]["pathCount"], 3)
        self.assertEqual(by_id["SSY-TOP-003"]["pathCount"], 1)
        self.assertEqual(by_id["SSY-TOP-002"]["distance"], 2)
        got = [(p["requirementIds"], p["linkIds"], p["codeLocationUids"]) for p in r["tracedPaths"]]
        self.assertEqual(got, [
            (["SSY-TOP-002", "SSY-HLR-003", "SSY-LLR-005"], ["link-0003", "link-0015"], ["loc-0003"]),
            (["SSY-TOP-002", "SSY-HLR-003", "SSY-LLR-011"], ["link-0003", "link-0016"], ["loc-0004"]),
            (["SSY-TOP-002", "SSY-HLR-007", "SSY-LLR-011"], ["link-0004", "link-0024"], ["loc-0004"]),
            (["SSY-TOP-003", "SSY-HLR-007", "SSY-LLR-011"], ["link-0008", "link-0024"], ["loc-0004"]),
        ])
        self.assertEqual(r["counts"], {"ancestors": 6, "descendants": 0, "codeLocations": 2,
                                       "tracedPaths": 4, "unresolvedAnnotations": 0})
        self.assertIn("SSY-LLR-005", r["note"])
        self.assertIn("SSY-LLR-011", r["note"])
        self.assertEqual(r, related_code(self.m, "src/adm_alert.c", symbol="adm_alert_update"))

    def test_line_91_inside_comment_block_equals_symbol_selection(self):
        """
        @verifies TW-LLR-063
        """
        by_line = related_code(self.m, "src/adm_alert.c", line=91)
        by_symbol = related_code(self.m, "src/adm_alert.c", symbol="adm_alert_update")
        self.assertEqual(by_line["status"], "ok")
        self.assertEqual(by_line["selected"], {
            "kind": "code", "id": "src/adm_alert.c:91", "file": "src/adm_alert.c",
            "symbol": None, "line": 91,
        })
        for key in ("ancestors", "descendants", "codeLocations", "tracedPaths", "unresolvedAnnotations", "counts"):
            self.assertEqual(by_line[key], by_symbol[key], key)
        self.assertEqual([l["uid"] for l in by_line["codeLocations"]], ["loc-0003", "loc-0004"])

    def test_line_inside_body_and_other_locations(self):
        # line 30 lies in adm_alert_level's block [12,34] -> LLR-011 only.
        """
        @verifies TW-LLR-063
        """
        r = related_code(self.m, "src/adm_alert.c", line=30)
        self.assertEqual(r["status"], "ok")
        self.assertEqual([l["uid"] for l in r["codeLocations"]], ["loc-0001"])
        self.assertEqual([a["id"] for a in r["ancestors"]],
                         ["SSY-LLR-011", "SSY-HLR-003", "SSY-HLR-007", "SSY-TOP-002", "SSY-TOP-003"])
        self.assertEqual(len(r["tracedPaths"]), 3)
        self.assertTrue(all(p["codeLocationUids"] == ["loc-0001"] for p in r["tracedPaths"]))
        # Block boundary lines are inclusive on both ends.
        for boundary in (12, 34, 22, 23):
            matched = related_code(self.m, "src/adm_alert.c", line=boundary)
            self.assertEqual([l["uid"] for l in matched["codeLocations"]], ["loc-0001"], boundary)
        # Just before the block and a line between blocks have no annotation.
        for unrelated in (11, 35):
            r = related_code(self.m, "src/adm_alert.c", line=unrelated)
            self.assertEqual(r["status"], "no-annotation", unrelated)
            self.assertEqual(r["codeLocations"], [])
        # End line 122 belongs to both tags of adm_alert_update.
        r = related_code(self.m, "src/adm_alert.c", line=122)
        self.assertEqual([l["uid"] for l in r["codeLocations"]], ["loc-0003", "loc-0004"])

    def test_orphan_annotation_returns_unresolved_only(self):
        """
        @verifies TW-LLR-063
        """
        r = related_code(self.m, "src/adm_health.c", symbol="adm_fault_count_clear")
        self.assertEqual(r["status"], "unresolved-only")
        self.assertEqual(r["ancestors"], [])
        self.assertEqual(r["descendants"], [])
        self.assertEqual(r["tracedPaths"], [])
        self.assertEqual([l["uid"] for l in r["codeLocations"]], ["loc-0010"])
        self.assertEqual(r["codeLocations"][0], self.base_locs["loc-0010"])
        self.assertEqual(r["unresolvedAnnotations"], [{
            "uid": "loc-0010", "requirementId": "SSY-LLR-099", "status": "orphan",
            "file": "src/adm_health.c", "symbol": "adm_fault_count_clear", "line": 42,
            "reason": "requirement-not-in-hierarchy",
        }])
        self.assertEqual(r["counts"], {"ancestors": 0, "descendants": 0, "codeLocations": 1,
                                       "tracedPaths": 0, "unresolvedAnnotations": 1})
        self.assertIn("unresolved-only", r["note"])
        by_line = related_code(self.m, "src/adm_health.c", line=42)
        self.assertEqual(by_line["status"], "unresolved-only")
        self.assertEqual(by_line["unresolvedAnnotations"], r["unresolvedAnnotations"])
        self.assertEqual(by_line["codeLocations"], r["codeLocations"])
        # The base orphan record is not modified or turned into a linked requirement.
        self.assertEqual(self.m["orphans"][0]["requirementId"], "SSY-LLR-099")
        self.assertNotIn("SSY-LLR-099", self.req)

    def test_unannotated_code_returns_explicit_no_annotation(self):
        base = {"status": "no-annotation", "ancestors": [], "descendants": [], "codeLocations": [],
                "tracedPaths": [], "tracedPathsTruncated": False, "unresolvedAnnotations": [],
                "counts": {"ancestors": 0, "descendants": 0, "codeLocations": 0, "tracedPaths": 0,
                           "unresolvedAnnotations": 0}}
        for call in (
            dict(file="tests/test_adm.c", symbol="test_alert_level"),
            dict(file="tests/test_adm.c", line=300),
            dict(file="src/adm_watchdog.c", line=1),
            dict(file="src/adm_watchdog.c", line=len(self.m["codeContents"]["src/adm_watchdog.c"].splitlines())),
        ):
            with self.subTest(call=call):
                r = related_code(self.m, **call)
                for key, value in base.items():
                    self.assertEqual(r[key], value, key)
                self.assertIn("no-annotation", r["note"])
                self.assertEqual(r["selected"]["kind"], "code")
                if "symbol" in call:
                    self.assertEqual(r["selected"]["symbol"], call["symbol"])
                else:
                    self.assertEqual(r["selected"]["line"], call["line"])

    def test_known_other_annotated_symbols_resolve(self):
        cases = {
            "adm_alert_level": (["loc-0001"], ["SSY-LLR-011"]),
            "adm_alert_hysteresis_trigger": (["loc-0002"], ["SSY-LLR-005"]),
            "adm_output_set_safe": (["loc-0015"], ["SSY-LLR-010"]),
            "adm_health_recover": (["loc-0012"], ["SSY-LLR-012"]),
        }
        for symbol, (uids, llrs) in cases.items():
            with self.subTest(symbol=symbol):
                file = "src/adm_output.c" if symbol == "adm_output_set_safe" else (
                    "src/adm_health.c" if symbol == "adm_health_recover" else "src/adm_alert.c"
                )
                r = related_code(self.m, file, symbol=symbol)
                self.assertEqual(r["status"], "ok")
                self.assertEqual([l["uid"] for l in r["codeLocations"]], uids)
                self.assertEqual([a["id"] for a in r["ancestors"] if a["matched"]], llrs)
                self.assertTrue(r["tracedPaths"])
                self.assertTrue(all(p["codeLocationUids"] == uids for p in r["tracedPaths"]))

    def test_bad_selectors_and_errors(self):
        def code_for(**kwargs):
            with self.assertRaises(RelatedError) as ctx:
                related_code(self.m, **kwargs)
            return ctx.exception.code

        self.assertEqual(code_for(file="src/adm_alert.c"), "bad-selector")
        self.assertEqual(code_for(file="src/adm_alert.c", symbol="adm_alert_update", line=91), "bad-selector")
        self.assertEqual(code_for(file="src/nope.c", symbol="x"), "file-not-found")
        self.assertEqual(code_for(file="src/adm_alert.c", line=0), "bad-line")
        self.assertEqual(code_for(file="src/adm_alert.c", line=-3), "bad-line")
        count = len(self.m["codeContents"]["src/adm_alert.c"].splitlines())
        self.assertEqual(code_for(file="src/adm_alert.c", line=count + 1), "line-out-of-range")
        self.assertEqual(code_for(file="src/adm_alert.c", symbol="no_such_symbol_at_all"), "symbol-not-found")
        self.assertEqual(code_for(file="src/adm_alert.c", symbol="   "), "bad-symbol")
        broken = copy.deepcopy(self.m); del broken["hierarchy"]
        with self.assertRaises(RelatedError) as ctx:
            related_code(broken, "src/adm_alert.c", line=91)
        self.assertEqual(ctx.exception.code, "missing-hierarchy")

    def test_related_cli_stdout_out_and_errors(self):
        """
        @verifies TW-LLR-063
        """
        proc = run_cli("related", "--model", str(EXT), "--id", "SSY-HLR-005")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        parsed = json.loads(proc.stdout)
        self.assertEqual(parsed["selected"]["id"], "SSY-HLR-005")
        self.assertEqual(parsed["counts"]["tracedPaths"], 6)
        self.assertEqual(proc.stdout, json.dumps(parsed, ensure_ascii=False, indent=2) + "\n")
        proc = run_cli("related", "--model", str(EXT), "--file", "src/adm_alert.c", "--symbol", "adm_alert_update")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        parsed = json.loads(proc.stdout)
        self.assertEqual([l["uid"] for l in parsed["codeLocations"]], ["loc-0003", "loc-0004"])
        with temp_dir() as tmp:
            out = tmp / "related.json"
            proc_out = run_cli("related", "--model", str(EXT), "--file", "src/adm_alert.c", "--line", "91", "--out", str(out))
            self.assertEqual(proc_out.returncode, 0, proc_out.stderr)
            self.assertIn("WROTE", proc_out.stdout)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["status"], "ok")
            self.assertEqual(out.read_text(encoding="utf-8"), run_cli(
                "related", "--model", str(EXT), "--file", "src/adm_alert.c", "--line", "91"
            ).stdout)
            # no-annotation is a successful, explicit answer (exit 0).
            proc_na = run_cli("related", "--model", str(EXT), "--file", "tests/test_adm.c", "--symbol", "test_alert_level")
            self.assertEqual(proc_na.returncode, 0, proc_na.stderr)
            self.assertEqual(json.loads(proc_na.stdout)["status"], "no-annotation")
        proc = run_cli("related", "--model", str(EXT), "--id", "SSY-LLR-099")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout, "")
        self.assertIn("requirement-not-found", proc.stderr)
        proc = run_cli("related", "--model", str(EXT), "--id", "SSY-LLR-099", "--json-errors")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["error"]["code"], "requirement-not-found")
        for args in (
            ("--file", "src/adm_alert.c"),
            ("--file", "src/adm_alert.c", "--symbol", "adm_alert_update", "--line", "91"),
            (),
            ("--id", "SSY-TOP-001", "--file", "src/adm_alert.c", "--line", "91"),
        ):
            proc = run_cli("related", "--model", str(EXT), *args)
            self.assertEqual(proc.returncode, 1, args)
            self.assertIn("bad-selector", proc.stderr)
        proc = run_cli("related", "--model", str(EXT), "--file", "src/adm_alert.c", "--symbol", "nope")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("symbol-not-found", proc.stderr)
        proc = run_cli("related", "--model", str(EXT), "--file", "src/adm_alert.c", "--line", "999999")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("line-out-of-range", proc.stderr)
        proc = run_cli("related", "--model", "/nonexistent/model.json", "--id", "SSY-TOP-001")
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
