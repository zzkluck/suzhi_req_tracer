from __future__ import annotations

import copy
import json
import unittest

from _support import (
    BASE, BASE_SHA256, EXT, HIGH, LINK_HEADER, LINKS, OVERLAY, TOP, read_model, sha256_file, temp_dir,
    standard_row, write_links,
)
from tw_hierarchy import HIERARCHY_SCHEMA, LEVELS
from tw_hierarchy.model import (
    HierarchyBuildError,
    build_extended_model,
    compute_index,
    compute_stats,
    compute_trace_gaps,
    verify_model,
)


class BuildHappyPathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ext = read_model()
        cls.base = json.loads(BASE.read_text(encoding="utf-8"))
        cls.h = cls.ext["hierarchy"]
        cls.req = {r["id"]: r for r in cls.h["requirements"]}
        cls.links = cls.h["links"]
        cls.idx = cls.h["index"]["byRequirement"]

    def test_frozen_base_bytes_untouched(self):
        self.assertEqual(sha256_file(BASE), BASE_SHA256)
        self.assertEqual(BASE_SHA256, "524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39")

    def test_base_top_fields_preserved_verbatim_and_stats_unchanged(self):
        """
        @verifies TW-LLR-064
        """
        stripped = {k: v for k, v in self.ext.items() if k != "hierarchy"}
        self.assertEqual(stripped, self.base)
        self.assertEqual(self.ext["schemaVersion"], "traceweave/v1")
        self.assertEqual(self.ext["stats"], self.base["stats"])
        self.assertEqual(self.base["stats"]["requirements"], 12)
        self.assertEqual(self.base["stats"]["covered"], 10)
        self.assertEqual(self.base["stats"]["gaps"], 2)
        self.assertEqual(self.base["stats"]["validLocations"], 14)
        self.assertEqual(self.base["stats"]["orphanReferences"], 1)
        self.assertEqual(self.base["generatedAt"], "2026-12-17T04:53:14Z")

    def test_hierarchy_levels_fixed(self):
        """
        @verifies TW-LLR-061
        """
        self.assertEqual(self.h["schemaVersion"], HIERARCHY_SCHEMA)
        self.assertEqual(self.h["tool"], {"name": "tw_hierarchy", "version": "1.0.0"})
        self.assertEqual(self.h["levels"], LEVELS)
        self.assertEqual([lvl["id"] for lvl in self.h["levels"]], ["TOP", "HLR", "LLR"])
        self.assertEqual([lvl["order"] for lvl in self.h["levels"]], [1, 2, 3])
        self.assertEqual([lvl["name"] for lvl in self.h["levels"]], ["顶层需求", "高级需求", "低级需求"])

    def test_requirement_counts_and_order(self):
        """
        @verifies TW-LLR-061
        """
        ids = [r["id"] for r in self.h["requirements"]]
        self.assertEqual(len(ids), 24)
        self.assertEqual(len(set(ids)), 24)
        self.assertEqual([r["id"] for r in self.h["requirements"][:4]],
                         ["SSY-TOP-001", "SSY-TOP-002", "SSY-TOP-003", "SSY-TOP-004"])
        self.assertEqual([r["id"] for r in self.h["requirements"][4:12]],
                         [f"SSY-HLR-{i:03d}" for i in range(1, 9)])
        self.assertEqual([r["id"] for r in self.h["requirements"][12:]],
                         [f"SSY-LLR-{i:03d}" for i in range(1, 13)])
        self.assertEqual([r["level"] for r in self.h["requirements"][:4]], ["TOP"] * 4)
        self.assertEqual([r["level"] for r in self.h["requirements"][4:12]], ["HLR"] * 8)
        self.assertEqual([r["level"] for r in self.h["requirements"][12:]], ["LLR"] * 12)
        for r in self.h["requirements"]:
            self.assertEqual(set(r), {"id", "level", "title", "text", "source"})

    def test_llr_nodes_equal_base_verbatim(self):
        """
        @verifies TW-LLR-061
        """
        for base_req in self.base["requirements"]:
            node = self.req[base_req["id"]]
            self.assertEqual(node["level"], "LLR")
            self.assertEqual(node["title"], base_req["title"])
            self.assertEqual(node["text"], base_req["text"])
            self.assertEqual(node["source"], base_req["source"])
            self.assertEqual(node["source"]["file"], "requirements/LLR_Snapshot.doors.csv")

    def test_top_hlr_source_metadata_from_snapshot_rows(self):
        """
        @verifies TW-LLR-061
        """
        top = self.req["SSY-TOP-001"]
        self.assertEqual(top["source"], {
            "kind": "doors",
            "module": "/SSY_TraceWeave/ADM/TopLevelRequirements",
            "moduleVersion": "C.1",
            "absoluteNumber": "2011",
            "objectId": "682011",
            "status": "Synthetic-Demo",
            "modified": "1794992400",
            "file": "requirements/TOP_Snapshot.doors.csv",
            "row": 2,
        })
        hlr = self.req["SSY-HLR-008"]
        self.assertEqual(hlr["source"]["file"], "requirements/HLR_Snapshot.doors.csv")
        self.assertEqual(hlr["source"]["row"], 9)
        self.assertEqual(hlr["source"]["absoluteNumber"], "3018")
        self.assertEqual(hlr["source"]["module"], "/SSY_TraceWeave/ADM/HighLevelRequirements")
        self.assertEqual(self.req["SSY-TOP-004"]["source"]["row"], 5)
        # Real, readable Chinese text is retained, including nested punctuation/quotes.
        self.assertIn("失效安全", self.req["SSY-TOP-003"]["text"])
        self.assertIn("CRC-16/CCITT", self.req["SSY-HLR-005"]["text"])
        self.assertIn("合成演示", self.req["SSY-TOP-001"]["text"])
        self.assertEqual(self.req["SSY-TOP-001"]["title"], "提供可信的大气数据采样与飞行参数计算")

    def test_sources_provenance(self):
        sources = self.h["sources"]
        self.assertEqual(set(sources), {"baseModel", "top", "high", "links"})
        self.assertEqual(sources["baseModel"]["file"], "../../engine/build/demo/trace-model.json")
        self.assertEqual(sources["baseModel"]["sha256"], BASE_SHA256)
        self.assertEqual(sources["top"], {
            "file": "requirements/TOP_Snapshot.doors.csv",
            "sha256": sha256_file(TOP), "rows": 4,
        })
        self.assertEqual(sources["high"], {
            "file": "requirements/HLR_Snapshot.doors.csv",
            "sha256": sha256_file(HIGH), "rows": 8,
        })
        self.assertEqual(sources["links"], {
            "file": "requirements/TRACE_LINKS.doors.csv",
            "sha256": sha256_file(LINKS), "rows": 25,
        })
        for entry in sources.values():
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")

    def test_link_normalization_as_exported_and_reversed(self):
        """
        @verifies TW-LLR-062
        """
        self.assertEqual(len(self.links), 25)
        self.assertEqual([l["id"] for l in self.links], [f"link-{i:04d}" for i in range(1, 26)])
        self.assertEqual([l["sourceRow"] for l in self.links], list(range(2, 27)))
        self.assertEqual(sum(1 for l in self.links if l["rawDirection"] == "reversed"), 2)
        # Row 10 was exported HLR-005 -> TOP-004; normalized upstream TOP -> downstream HLR.
        rev_top = next(l for l in self.links if l["sourceRow"] == 10)
        self.assertEqual(rev_top["upstreamId"], "SSY-TOP-004")
        self.assertEqual(rev_top["downstreamId"], "SSY-HLR-005")
        self.assertEqual(rev_top["upstreamLevel"], "TOP")
        self.assertEqual(rev_top["downstreamLevel"], "HLR")
        self.assertEqual(rev_top["rawDirection"], "reversed")
        self.assertEqual(rev_top["rawSourceId"], "SSY-HLR-005")
        self.assertEqual(rev_top["rawTargetId"], "SSY-TOP-004")
        self.assertEqual(rev_top["relation"], "derives")
        self.assertEqual(rev_top["relationLabel"], "派生分解")
        # Row 23 was exported LLR-012 -> HLR-005; normalized HLR -> LLR.
        rev_low = next(l for l in self.links if l["sourceRow"] == 23)
        self.assertEqual((rev_low["upstreamId"], rev_low["downstreamId"]), ("SSY-HLR-005", "SSY-LLR-012"))
        self.assertEqual((rev_low["upstreamLevel"], rev_low["downstreamLevel"]), ("HLR", "LLR"))
        self.assertEqual(rev_low["rawDirection"], "reversed")
        self.assertEqual(rev_low["rawSourceId"], "SSY-LLR-012")
        self.assertEqual(rev_low["rawTargetId"], "SSY-HLR-005")
        self.assertEqual(rev_low["relationLabel"], "细化说明")
        self.assertEqual(rev_low["linkId"], "LNK-0022")

    def test_all_links_adjacent_upstream_to_downstream_and_keep_originals(self):
        """
        @verifies TW-LLR-062
        """
        orders = {"TOP": 1, "HLR": 2, "LLR": 3}
        for l in self.links:
            self.assertEqual(l["origin"], "doors-trace-link")
            self.assertEqual(orders[l["upstreamLevel"]] + 1, orders[l["downstreamLevel"]])
            self.assertEqual(self.req[l["upstreamId"]]["level"], l["upstreamLevel"])
            self.assertEqual(self.req[l["downstreamId"]]["level"], l["downstreamLevel"])
            self.assertEqual(l["rawRelation"], l["relation"])
            self.assertIn(l["relation"], {"derives", "refines"})
            self.assertEqual(l["status"], "active")
            self.assertEqual(l["rawStatus"], "active")
            self.assertNotEqual(l["linkId"], "")
            self.assertIn(l["linkType"], {"Derives", "Refines"})
            self.assertRegex(l["linkModule"], r"^/")
            if l["rawDirection"] == "as-exported":
                self.assertEqual((l["rawSourceId"], l["rawTargetId"]), (l["upstreamId"], l["downstreamId"]))
            else:
                self.assertEqual((l["rawSourceId"], l["rawTargetId"]), (l["downstreamId"], l["upstreamId"]))
        # No @satisfies-style code tag leaks into inter-level links.
        self.assertFalse(any(l["relation"] == "satisfies" for l in self.links))

    def test_demo_stats_exact(self):
        self.assertEqual(self.h["stats"], {
            "top": 4, "high": 8, "low": 12, "requirements": 24,
            "links": 25, "topToHigh": 10, "highToLow": 15,
            "rawLinkRows": 25, "unresolvedLinks": 0,
            "traceGaps": 1, "issues": 0, "reversedLinks": 2,
            "multiUpstreamRequirements": 5, "multiDownstreamRequirements": 10,
        })
        self.assertEqual(self.h["issues"], [])

    def test_many_to_many_mapping_and_complete_llr_parents(self):
        # Every LLR has at least one HLR parent; every TOP/HLR except the deliberate gap has children.
        """
        @verifies TW-LLR-062
        """
        for i in range(1, 13):
            rid = f"SSY-LLR-{i:03d}"
            parents = self.idx[rid]["upstreamIds"]
            self.assertTrue(parents, rid)
            self.assertTrue(all(self.req[p]["level"] == "HLR" for p in parents))
        for i in range(1, 5):
            rid = f"SSY-TOP-{i:03d}"
            self.assertTrue(self.idx[rid]["downstreamIds"], rid)
            self.assertTrue(all(self.req[c]["level"] == "HLR" for c in self.idx[rid]["downstreamIds"]))
        self.assertEqual(self.idx["SSY-HLR-008"]["downstreamIds"], [])
        self.assertEqual(self.idx["SSY-HLR-008"]["ancestorIds"], ["SSY-TOP-004"])
        # Multi-parent HLRs: HLR-005 constrained by TOP-003 and TOP-004; HLR-007 by TOP-002 and TOP-003.
        self.assertEqual(self.idx["SSY-HLR-005"]["upstreamIds"], ["SSY-TOP-003", "SSY-TOP-004"])
        self.assertEqual(self.idx["SSY-HLR-007"]["upstreamIds"], ["SSY-TOP-002", "SSY-TOP-003"])
        self.assertEqual(self.idx["SSY-TOP-004"]["downstreamIds"], ["SSY-HLR-005", "SSY-HLR-008"])
        # Multi-parent LLRs.
        self.assertEqual(self.idx["SSY-LLR-011"]["upstreamIds"], ["SSY-HLR-003", "SSY-HLR-007"])
        self.assertEqual(self.idx["SSY-LLR-012"]["upstreamIds"], ["SSY-HLR-004", "SSY-HLR-005"])
        self.assertEqual(self.idx["SSY-LLR-010"]["upstreamIds"], ["SSY-HLR-006", "SSY-HLR-007"])
        # Multi-child HLR.
        self.assertEqual(self.idx["SSY-HLR-004"]["downstreamIds"], ["SSY-LLR-006", "SSY-LLR-007", "SSY-LLR-012"])
        self.assertEqual(self.idx["SSY-HLR-005"]["downstreamIds"], ["SSY-LLR-008", "SSY-LLR-009", "SSY-LLR-012"])
        self.assertEqual(self.idx["SSY-HLR-007"]["downstreamIds"], ["SSY-LLR-011", "SSY-LLR-010"])
        self.assertEqual(self.idx["SSY-HLR-001"]["downstreamIds"], ["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual(self.idx["SSY-HLR-002"]["downstreamIds"], ["SSY-LLR-003", "SSY-LLR-004"])

    def test_transitive_ancestors_descendants_and_code_index(self):
        idx = self.idx["SSY-LLR-010"]
        self.assertEqual(idx["ancestorIds"], ["SSY-TOP-002", "SSY-TOP-003", "SSY-HLR-006", "SSY-HLR-007"])
        self.assertEqual(idx["descendantIds"], [])
        self.assertEqual(idx["codeLocationUids"], ["loc-0015"])
        top = self.idx["SSY-TOP-003"]
        self.assertEqual(top["ancestorIds"], [])
        self.assertEqual(
            top["descendantIds"],
            ["SSY-HLR-004", "SSY-HLR-005", "SSY-HLR-006", "SSY-HLR-007",
             "SSY-LLR-006", "SSY-LLR-007", "SSY-LLR-008", "SSY-LLR-009",
             "SSY-LLR-010", "SSY-LLR-011", "SSY-LLR-012"],
        )
        self.assertEqual(top["codeLocationUids"], [])
        self.assertEqual(self.idx["SSY-HLR-007"]["codeLocationUids"], [])
        # Code-side links stay in base codeLocations; only linked LLR locations are indexed.
        self.assertEqual(self.idx["SSY-LLR-005"]["codeLocationUids"], ["loc-0002", "loc-0003"])
        self.assertEqual(self.idx["SSY-LLR-011"]["codeLocationUids"], ["loc-0001", "loc-0004"])
        self.assertEqual(self.idx["SSY-LLR-008"]["codeLocationUids"], [])
        self.assertEqual(len(self.ext["codeLocations"]), 15)
        self.assertNotIn("loc-0010", {u for v in self.idx.values() for u in v["codeLocationUids"]})
        # Every index entry has the complete stable key set.
        for rid, entry in self.idx.items():
            self.assertEqual(set(entry), {
                "level", "upstreamIds", "downstreamIds", "upstreamLinkIds", "downstreamLinkIds",
                "ancestorIds", "descendantIds", "codeLocationUids",
            })
            self.assertEqual(self.idx.keys(), {r["id"] for r in self.h["requirements"]})

    def test_intentional_trace_gap_only_hlr008(self):
        """
        @verifies TW-LLR-063
        """
        self.assertEqual(self.h["traceGaps"], [{
            "requirementId": "SSY-HLR-008",
            "level": "HLR",
            "title": "维护诊断记录与趋势上报",
            "missing": "downstream",
            "reason": "no-downstream-trace-link",
        }])
        self.assertEqual(self.ext["gaps"], self.base["gaps"])
        self.assertEqual([g["requirementId"] for g in self.ext["gaps"]], ["SSY-LLR-008", "SSY-LLR-009"])

    def test_extended_model_passes_self_verification_and_base_compare(self):
        """
        @verifies TW-LLR-064
        """
        self.assertEqual(verify_model(self.ext, base=self.base), [])
        self.assertEqual(verify_model(self.ext), [])

    def test_overlay_file_equals_hierarchy_object(self):
        """
        @verifies TW-LLR-064
        """
        overlay = json.loads(OVERLAY.read_text(encoding="utf-8"))
        self.assertEqual(overlay, self.h)
        self.assertEqual(overlay["schemaVersion"], "traceweave.hierarchy/v1")
        self.assertNotIn("codeContents", overlay)
        self.assertEqual(len(overlay["requirements"]), 24)

    def test_deterministic_rebuild_same_bytes(self):
        """
        @verifies TW-LLR-064
        """
        with temp_dir() as tmp:
            out1 = tmp / "a.json"
            out2 = tmp / "b.json"
            ext1 = build_extended_model(str(TOP), str(HIGH), str(BASE), str(LINKS))
            ext2 = build_extended_model(str(TOP), str(HIGH), str(BASE), str(LINKS))
            self.assertEqual(
                json.dumps(ext1, ensure_ascii=False, indent=2),
                json.dumps(ext2, ensure_ascii=False, indent=2),
            )
            import tw_hierarchy.model as model_mod
            from tw_hierarchy.model import dump_json
            out1.write_text(dump_json(ext1), encoding="utf-8")
            out2.write_text(dump_json(ext2), encoding="utf-8")
            self.assertEqual(out1.read_bytes(), out2.read_bytes())
        # No current timestamp is injected into the overlay.
        self.assertNotIn("generatedAt", self.h)
        self.assertNotIn("importedAt", self.h)

    def test_compute_helpers_reproduce_stored_values(self):
        """
        @verifies TW-LLR-063
        """
        reqs = self.h["requirements"]
        self.assertEqual(compute_index(reqs, self.links, self.ext["codeLocations"]), self.idx)
        self.assertEqual(compute_trace_gaps(reqs, self.links), self.h["traceGaps"])
        self.assertEqual(compute_stats(reqs, self.links, self.h["traceGaps"], self.h["issues"], 25), self.h["stats"])

    def test_link_csv_header_order_is_free(self):
        """
        @verifies TW-LLR-065
        """
        with temp_dir() as tmp:
            reversed_header = list(reversed(LINK_HEADER))
            rows = []
            for i, (s, t, r) in enumerate([
                ("SSY-TOP-001", "SSY-HLR-001", "derives"),
                ("SSY-HLR-001", "SSY-LLR-001", "refines"),
            ]):
                rows.append(standard_row(s, t, r, LinkID=f"L{i+1}", SourceModule="m", TargetModule="n",
                                         LinkModule="l", LinkType="t", Status="Active"))
            link_path = write_links(tmp / "links.csv", rows, header=reversed_header)
            ext = build_extended_model(str(TOP), str(HIGH), str(BASE), str(link_path))
            h = ext["hierarchy"]
            self.assertEqual(len(h["links"]), 2)
            self.assertEqual(h["links"][0]["status"], "active")
            self.assertEqual(h["links"][0]["rawStatus"], "Active")
            self.assertEqual(h["links"][0]["sourceModule"], "m")
            self.assertEqual(h["issues"], [])
            self.assertEqual(h["stats"]["traceGaps"], len(h["traceGaps"]))
            self.assertGreater(h["stats"]["traceGaps"], 0)

    def test_explicit_optional_columns_and_extra_column_ignored(self):
        """
        @verifies TW-LLR-065
        """
        with temp_dir() as tmp:
            header = ["SourceID", "TargetID", "Relation", "Status", "LinkType", "MyCustom"]
            rows = [{"SourceID": "SSY-TOP-001", "TargetID": "SSY-HLR-001", "Relation": " derives ",
                     "Status": " Suspended ", "LinkType": "Manual", "MyCustom": "ignored text"}]
            p = write_links(tmp / "links.csv", rows, header=header)
            ext = build_extended_model(str(TOP), str(HIGH), str(BASE), str(p))
            link = ext["hierarchy"]["links"][0]
            self.assertEqual(link["relation"], "derives")
            self.assertEqual(link["rawRelation"], " derives ")
            self.assertEqual(link["relationLabel"], "派生分解")
            self.assertEqual(link["status"], "suspended")
            self.assertEqual(link["rawStatus"], " Suspended ")
            self.assertEqual(link["linkType"], "Manual")
            self.assertEqual(link["linkId"], "")
            self.assertEqual(link["origin"], "doors-trace-link")


if __name__ == "__main__":
    unittest.main()
