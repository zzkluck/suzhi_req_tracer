"""Regression tests for the 6k synthetic fixture + stdlib scale index.

Run from repository root:
    python3 -m unittest discover -s scale_lab/tests -v

The tests use the generated build artifacts in ``scale_lab/build`` if present;
they do not touch any studio/release/engine files.  A temporary index is built
for the query tests so the checked-in prototype index is never modified.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from scale_lab.scale_data.generate import PROFILE, SEED
from scale_lab.scale_index.db import IndexBuilder, ScaleIndex, sha256_file
from scale_lab.scale_index.benchmark import SEARCH_WORKLOADS

LAB = Path(__file__).resolve().parent.parent
BUILD = LAB / "build"
EXT = BUILD / "trace-model.extended.json"
BASE = BUILD / "trace-model.json"
SUMMARY = BUILD / "fixture-summary.json"
INDEX = BUILD / "scale-index.sqlite3"


@unittest.skipUnless(EXT.is_file() and SUMMARY.is_file(), "run scale_lab/scale_data/generate.py first")
class FixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ext = json.loads(EXT.read_text(encoding="utf-8"))
        cls.summary = json.loads(SUMMARY.read_text(encoding="utf-8"))
        cls.h = cls.ext["hierarchy"]
        cls.reqs = cls.h["requirements"]
        cls.links = cls.h["links"]
        cls.by_id = {r["id"]: r for r in cls.reqs}

    def test_profile_and_counts(self):
        self.assertEqual(self.summary["profile"], PROFILE["name"])
        self.assertEqual(SEED, 20261217)
        c = self.summary["counts"]
        self.assertEqual(c["requirements"]["total"], 6000)
        self.assertEqual((c["requirements"]["TOP"], c["requirements"]["HLR"], c["requirements"]["LLR"]), (600, 1800, 3600))
        self.assertEqual(len(self.reqs), 6000)
        self.assertEqual(len(self.links), c["links"]["total"])
        self.assertTrue(10000 <= len(self.links) <= 20000, "links should be in the requested ~10k–20k range")
        self.assertEqual(len(self.ext["codeLocations"]), c["codeLocations"]["total"])
        self.assertGreaterEqual(len(self.ext["codeLocations"]), 4000)
        self.assertEqual(self.h["stats"]["requirements"], 6000)
        self.assertEqual(self.h["stats"]["links"], len(self.links))

    def test_hashes_match_summary(self):
        self.assertEqual(sha256_file(EXT), self.summary["files"]["extended"]["sha256"])
        self.assertEqual(EXT.stat().st_size, self.summary["files"]["extended"]["bytes"])
        self.assertEqual(sha256_file(BASE), self.summary["files"]["base"]["sha256"])
        self.assertEqual(self.h["sources"]["baseModel"]["sha256"], self.summary["files"]["base"]["sha256"])
        # Deterministic generator: same seed -> same bytes -> same hash recorded.
        self.assertEqual(hashlib.sha256(EXT.read_bytes()).hexdigest(), self.summary["files"]["extended"]["sha256"])

    def test_shape_contract(self):
        self.assertEqual(self.ext["schemaVersion"], "traceweave/v1")
        self.assertTrue(self.ext["demo"])
        self.assertEqual(self.ext["project"]["id"], "SSY-SCALE-6000")
        self.assertEqual(self.h["schemaVersion"], "traceweave.hierarchy/v1")
        self.assertEqual([r["level"] for r in self.reqs[:600]], ["TOP"] * 600)
        self.assertEqual([r["level"] for r in self.reqs[600:2400]], ["HLR"] * 1800)
        self.assertEqual([r["level"] for r in self.reqs[2400:]], ["LLR"] * 3600)
        # IDs unique across all levels and within links.
        ids = [r["id"] for r in self.reqs]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len({e["id"] for e in self.links}), len(self.links))
        self.assertEqual(len([r for r in self.ext["requirements"]]), 3600)
        self.assertTrue(all(r["level"] == "LLR" for r in self.reqs[2400:]))
        # Every requirement carries display text of plausible Chinese-requirement size.
        lens = [len(r["text"]) for r in self.reqs]
        self.assertGreater(min(lens), 30)
        self.assertGreater(sum(1 for n in lens if n >= 80), 1000)
        self.assertTrue(any(len(r["title"]) > 13 for r in self.reqs))
        self.assertIn("合成规模压测数据", self.reqs[0]["text"])

    def test_links_adjacent_acyclic_and_sane(self):
        ranks = {"TOP": 1, "HLR": 2, "LLR": 3}
        pair_keys = set()
        for e in self.links:
            u, d = self.by_id[e["upstreamId"]], self.by_id[e["downstreamId"]]
            self.assertEqual(ranks[d["level"]], ranks[u["level"]] + 1, e["id"])
            self.assertEqual(e["upstreamLevel"], u["level"])
            self.assertEqual(e["downstreamLevel"], d["level"])
            key = (e["upstreamId"], e["downstreamId"], e["relation"])
            self.assertNotIn(key, pair_keys)
            pair_keys.add(key)
        # Acyclic follows from adjacent-level ranks; adjacency maps must not contain self loops.
        parents, children = {}, {}
        for e in self.links:
            parents.setdefault(e["downstreamId"], []).append(e["upstreamId"])
            children.setdefault(e["upstreamId"], []).append(e["downstreamId"])
        self.assertNotIn("SSY-TOP-0001", parents)
        self.assertNotIn("SSY-LLR-0001", children)
        self.assertEqual(self.summary["counts"]["multiParentNodes"], sum(1 for v in parents.values() if len(set(v)) > 1))

    def test_fanout_landmarks(self):
        children = {}
        parents = {}
        for e in self.links:
            children.setdefault(e["upstreamId"], []).append(e["downstreamId"])
            parents.setdefault(e["downstreamId"], []).append(e["upstreamId"])
        hub = "SSY-HLR-0007"
        self.assertGreaterEqual(len(children.get(hub, [])), 300)
        self.assertGreaterEqual(len(parents.get(hub, [])), 300)
        self.assertGreaterEqual(len(children.get("SSY-TOP-0001", [])), 300)
        self.assertEqual(len(children.get(hub, [])), self.summary["landmarks"]["hubHLR"]["directLLRChildren"])
        # multi-parent sample
        sample = self.summary["landmarks"]["multiParentSample"]
        self.assertGreaterEqual(len(sample["parentIds"]), 3)
        for pid in sample["parentIds"]:
            self.assertIn(sample["id"], children[pid])

    def test_code_coverage_and_gaps(self):
        c = self.summary["counts"]
        self.assertEqual(c["codeCoverage"]["coveredLLR"], 3240)
        self.assertEqual(c["codeCoverage"]["gapLLR"], 360)
        self.assertEqual(c["codeCoverage"]["coveragePct"], 90.0)
        self.assertEqual(c["codeLocations"]["orphan"], 24)
        linked_ids = {x["requirementId"] for x in self.ext["codeLocations"] if x["status"] == "linked"}
        self.assertEqual(len(linked_ids), 3240)
        # Every linked code location points at a real LLR, every orphan at a non-existent target.
        llr = {r["id"] for r in self.reqs if r["level"] == "LLR"}
        for loc in self.ext["codeLocations"]:
            self.assertEqual(loc["status"] == "linked", loc["requirementId"] in llr)
            self.assertTrue(loc["file"].startswith("src/scale/"))
        self.assertEqual(self.ext["stats"]["coveragePct"], 90.0)
        self.assertEqual(len(self.ext["gaps"]), 360)
        self.assertEqual(len(self.ext["orphans"]), 24)
        self.assertEqual(self.ext["codeContents"], {})
        tg = self.h["traceGaps"]
        self.assertEqual(len(tg), self.summary["counts"]["traceGaps"]["total"])
        for g in tg:
            self.assertIn(g["missing"], ("upstream", "downstream"))
            self.assertIn(g["requirementId"], self.by_id)
        gap_ids = {g["requirementId"] for g in tg}
        self.assertIn(self.summary["landmarks"]["gapSamples"]["llrWithoutUpstream"]["requirementId"], gap_ids)
        self.assertIn("SSY-TOP-0596", gap_ids)

    def test_compact_index_omitted_but_closure_counts_in_summary(self):
        self.assertEqual(self.h["index"], {"byRequirement": {}})
        self.assertTrue(self.h["fixture"]["indexOmitted"])
        c = self.summary["counts"]
        self.assertEqual(c["totalPathsTopToLow"], 134903)
        self.assertEqual(self.summary["landmarks"]["hubHLR"]["totalPathsThroughHub"], 110103)
        self.assertEqual(self.summary["landmarks"]["hubHLR"]["sampleChildPathCount"], 336)
        self.assertEqual(len(self.ext["codeLocations"]), 5208)
        # The fixture is intentionally much smaller than a materialised closure would be.
        self.assertLess(EXT.stat().st_size, 13 * 1024 * 1024)


@unittest.skipUnless(EXT.is_file(), "run scale_lab/scale_data/generate.py first")
class IndexQueryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="scale-index-test-")
        cls.db_path = Path(cls.tmp) / "index.sqlite3"
        cls.manifest = IndexBuilder(EXT, cls.db_path, force_tokenizer="auto").build()
        cls.index = ScaleIndex(cls.db_path, source_path=EXT)

    @classmethod
    def tearDownClass(cls):
        cls.index.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_manifest_and_source_hash(self):
        self.assertEqual(self.manifest["tokenizer"], "trigram")
        self.assertEqual(self.manifest["counts"]["requirements"], 6000)
        self.assertEqual(self.manifest["counts"]["links"], 14559)
        self.assertTrue(self.index.verify_source(EXT))
        with self.assertRaises(Exception):
            self.index.verify_source(BASE)  # different canonical hash -> stale, fail closed

    def test_readonly_connection_rejects_writes(self):
        with self.assertRaises(sqlite3.OperationalError):
            self.index.conn.execute("DELETE FROM requirements WHERE id='SSY-LLR-0001'")

    def test_exact_id_ranks_first(self):
        res = self.index.search("SSY-LLR-0121")
        self.assertEqual(res["total"], 1)
        self.assertEqual(res["items"][0]["id"], "SSY-LLR-0121")
        self.assertEqual(res["items"][0]["type"], "requirement")
        self.assertEqual(self.index.search("nope-xyz-不存在")["total"], 0)

    def test_id_prefix(self):
        res = self.index.search("SSY-HLR-07")
        self.assertGreaterEqual(res["total"], 90)
        self.assertTrue(all(item["id"].startswith("SSY-HLR-07") or item["id"].startswith("SSY-HLR-07") for item in res["items"][:30]))
        # Every returned id contains the prefix; page size honored.
        res2 = self.index.search("SSY-LLR-12", page_size=10, page=0)
        self.assertEqual(len(res2["items"]), 10)
        self.assertTrue(res2["hasMore"])
        page2 = self.index.search("SSY-LLR-12", page_size=10, page=1)
        self.assertFalse({x["id"] for x in res2["items"]} & {x["id"] for x in page2["items"]})

    def test_chinese_keyword_short_and_long(self):
        r2 = self.index.search("校验")
        self.assertGreater(r2["total"], 100)
        self.assertTrue(all("校验" in (it["title"] + it["snippet"]) for it in r2["items"][:10]))
        r3 = self.index.search("看门狗")
        self.assertGreater(r3["total"], 50)
        self.assertTrue(all("看门狗" in (it["title"] + it["snippet"]) for it in r3["items"][:10]))
        filtered = self.index.search("看门狗", levels="LLR")
        self.assertGreater(filtered["total"], 0)
        self.assertLess(filtered["total"], r3["total"])
        self.assertTrue(all(it["level"] == "LLR" for it in filtered["items"]))

    def test_mixed_alnum_and_filters_sort(self):
        mixed = self.index.search("CRC 校验")
        self.assertGreater(mixed["total"], 100)
        gap = self.index.search("", levels="LLR", status="gap", page_size=50)
        self.assertEqual(gap["total"], 360)
        self.assertTrue(all(it["gapMask"] & 4 for it in gap["items"]))
        complete = self.index.search("", levels="LLR", status="complete", page_size=20)
        self.assertTrue(all(it["gapMask"] == 0 for it in complete["items"]))
        self.assertGreater(complete["total"], 3000)
        self.assertEqual(self.index.search("", levels="TOP", status="gap")["total"], 5)
        by_id = self.index.search("", levels="HLR", page_size=5, sort="id")
        self.assertEqual([x["id"] for x in by_id["items"]], ["SSY-HLR-0001", "SSY-HLR-0002", "SSY-HLR-0003", "SSY-HLR-0004", "SSY-HLR-0005"])

    def test_pagination_and_bad_params(self):
        p0 = self.index.search("", page_size=200, page=0)
        p1 = self.index.search("", page_size=200, page=1)
        self.assertEqual(len(p0["items"]), 200)
        self.assertEqual(len(p1["items"]), 200)
        self.assertFalse({x["id"] for x in p0["items"]} & {x["id"] for x in p1["items"]})
        self.assertEqual(p0["total"], 6000)
        for bad in ({"page": -1}, {"page_size": 0}, {"levels": "XYZ"}, {"status": "nope"}, {"scope": "x"}, {"sort": "x"}):
            with self.assertRaises(Exception):
                self.index.search("", **bad)
        # pageSize clamps (never asks SQLite for unbounded rows)
        self.assertEqual(len(self.index.search("", page_size=99999)["items"]), 200)

    def test_code_search_and_focus_entry(self):
        res = self.index.search("adm_scale_01234")
        self.assertEqual(res["requirementTotal"], 0)
        self.assertEqual(res["codeTotal"], 1)
        self.assertEqual(res["items"][0]["type"], "code")
        self.assertEqual(res["items"][0]["symbol"], "adm_scale_01234")
        self.assertIn("requirementId", res["items"][0])
        files = self.index.search("adm_042.c")
        self.assertEqual(files["codeTotal"], 54)
        self.assertTrue(all(it["file"].endswith("adm_042.c") for it in files["items"]))
        scoped = self.index.search("ADM_SCALE", scope="code", page_size=10)
        self.assertEqual(scoped["requirementTotal"], 0)
        self.assertEqual(len(scoped["items"]), 10)
        self.assertTrue(all(it["type"] == "code" for it in scoped["items"]))

    def test_detail_and_neighbors_pagination(self):
        d = self.index.get_requirement("SSY-LLR-0121")
        self.assertEqual(d["level"], "LLR")
        self.assertEqual(d["counts"], {"upstream": 5, "downstream": 0, "code": 2})
        self.assertEqual(d["status"], "complete")
        gap = self.index.get_requirement("SSY-LLR-3241")
        self.assertTrue(gap["gapMask"] & 4 and gap["gaps"])
        self.assertIsNone(self.index.get_requirement("SSY-NOPE-0000"))
        hub = "SSY-HLR-0007"
        p0 = self.index.neighbors(hub, "downstream", 0, 25)
        self.assertEqual(p0["total"], 343)
        self.assertEqual(len(p0["items"]), 25)
        self.assertTrue(p0["hasMore"])
        last = self.index.neighbors(hub, "downstream", 13, 25)
        self.assertEqual(len(last["items"]), 18)
        self.assertFalse(last["hasMore"])
        self.assertEqual(self.index.neighbors(hub, "upstream", 0, 1)["total"], 321)
        codes = self.index.code_locations("SSY-LLR-0121")
        self.assertEqual(codes["total"], 2)
        self.assertEqual(len(codes["items"]), 2)
        self.assertIsNone(self.index.neighbors("SSY-NOPE", "upstream"))

    def test_reach_counts(self):
        top = self.index.reach_counts("SSY-TOP-0001", "downstream")
        self.assertEqual(top["total"], 2505)
        self.assertEqual(top["byLevel"]["HLR"], 489)
        self.assertEqual(top["byLevel"]["LLR"], 2016)
        self.assertEqual(self.index.reach_counts("SSY-HLR-0007", "downstream")["total"], 343)
        self.assertEqual(self.index.reach_counts("SSY-LLR-0121", "upstream")["total"], 329)
        self.assertEqual(self.index.reach_counts("SSY-LLR-0121", "upstream")["byLevel"]["TOP"], 324)
        self.assertEqual(self.index.reach_counts("SSY-TOP-0001", "upstream")["total"], 0)

    def test_paths_exact_totals_and_bounded_sample(self):
        p = self.index.paths("SSY-LLR-0121", "up", 10)
        self.assertEqual(p["total"], 336)
        self.assertEqual(p["upTotal"], 336)
        self.assertEqual(p["downTotal"], 1)
        self.assertEqual(p["throughTotal"], 336)
        self.assertEqual(p["returned"], 10)
        self.assertTrue(p["truncated"])
        self.assertEqual(len(p["paths"]), 10)
        for item in p["paths"]:
            self.assertEqual(item["ids"][0], "SSY-LLR-0121")
            self.assertIn(item["ids"][-1], ("SSY-TOP-0001", "SSY-TOP-0002", "SSY-TOP-0003", "SSY-TOP-0004", "SSY-TOP-0005", "SSY-TOP-0006", "SSY-TOP-0007", "SSY-TOP-0008", "SSY-TOP-0009", "SSY-TOP-0010"))
        hub = self.index.paths("SSY-HLR-0007", "down", 5)
        self.assertEqual(hub["total"], 343)
        self.assertEqual(hub["throughTotal"], 110103)
        self.assertEqual(hub["returned"], 5)
        self.assertEqual(len(hub["paths"]), 5)
        # Representation stays tiny: only <=limit path arrays, never 336 / 110,103 of them.
        again = self.index.paths("SSY-LLR-0121", "up", 50)
        self.assertEqual(again["returned"], 50)
        self.assertEqual(again["total"], 336)
        for bad in ({"limit": 0}, {"limit": 51}, {"max_depth": 0}, {"max_depth": 17}, {"direction": "sideways"}):
            with self.assertRaises(Exception):
                self.index.paths("SSY-LLR-0121", **bad)

    def test_facets(self):
        f = self.index.facets("")
        self.assertEqual(f["totalRequirements"], 6000)
        self.assertEqual(f["byLevel"], {"TOP": 600, "HLR": 1800, "LLR": 3600})
        self.assertEqual(f["byStatus"]["complete"] + f["byStatus"]["gap"], 6000)
        self.assertEqual(f["byStatus"]["gap"], 415)
        self.assertEqual(sum(f["byGap"].values()), 6000)
        f2 = self.index.facets("看门狗")
        self.assertGreater(f2["totalRequirements"], 0)
        self.assertLess(f2["totalRequirements"], 6000)
        self.assertEqual(self.index.search("看门狗")["requirementTotal"], f2["totalRequirements"])


if __name__ == "__main__":
    unittest.main()
