"""Prepared coverage index must be exactly equivalent to one-shot derivation."""

from __future__ import annotations

import copy
import json
import threading
import unittest

try:
    from .test_coverage import BASE_MODEL, EXTENDED_MODEL, GTEST_MODEL, _CoveragePipeline, derive
    from .test_platform import PlatformCase
except ImportError:
    from test_coverage import BASE_MODEL, EXTENDED_MODEL, GTEST_MODEL, _CoveragePipeline, derive
    from test_platform import PlatformCase

from traceweave_platform.coverage import (
    CoverageError,
    prepare_coverage_workbench,
    query_coverage_workbench,
)


class PreparedCoverageEquivalenceTests(unittest.TestCase):
    maxDiff = None

    def test_every_view_search_level_and_page_matches_one_shot_derivation(self):
        """
        @verifies TW-LLR-074
        @verifies TW-LLR-075
        @verifies TW-LLR-125
        @verifies TW-LLR-127
        """
        for label, source in (("extended", EXTENDED_MODEL), ("base", BASE_MODEL), ("gtest", GTEST_MODEL)):
            with self.subTest(model=label):
                model = copy.deepcopy(source)
                frozen = copy.deepcopy(model)
                prepared = prepare_coverage_workbench(model)
                self.assertEqual(model, frozen, "preparing must not mutate the source model")
                cases = [
                    {},
                    {"view": "all", "limit": 5, "offset": 0},
                    {"view": "all", "limit": 5, "offset": 5},
                    {"view": "annotated", "limit": 3, "offset": 1},
                    {"view": "gaps", "limit": 200, "offset": 0},
                    {"view": "orphan-references", "limit": 10, "offset": 0},
                    {"view": "traceability-gaps", "limit": 10, "offset": 0},
                    {"view": "all", "query": "SSY-LLR", "limit": 7, "offset": 2},
                    {"view": "all", "query": "验收", "level": "HLR", "limit": 4, "offset": 0},
                    {"view": "gaps", "level": "LLR", "limit": 5, "offset": 0},
                    {"view": "traceability-gaps", "query": "SSY", "level": "HLR"},
                ]
                for kwargs in cases:
                    with self.subTest(model=label, kwargs=kwargs):
                        self.assertEqual(
                            query_coverage_workbench(prepared, **kwargs),
                            derive(model, **kwargs),
                        )
                self.assertEqual(model, frozen, "queries must not mutate the model")
                self.assertEqual(prepared["rows"], prepare_coverage_workbench(copy.deepcopy(source))["rows"])

    def test_prepared_query_enforces_same_option_errors_as_derive(self):
        """
        @verifies TW-LLR-071
        @verifies TW-LLR-074
        @verifies TW-LLR-125
        """
        prepared = prepare_coverage_workbench(EXTENDED_MODEL)
        invalid = [
            ({"view": "bogus"}, "INVALID_VIEW"),
            ({"query": "x" * 201}, "INVALID_QUERY"),
            ({"query": "bad\x00query"}, "INVALID_QUERY"),
            ({"level": "LOW"}, "INVALID_LEVEL"),
            ({"limit": 0}, "INVALID_LIMIT"),
            ({"limit": 201}, "INVALID_LIMIT"),
            ({"offset": -1}, "INVALID_OFFSET"),
        ]
        for kwargs, code in invalid:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(CoverageError) as a:
                    derive(EXTENDED_MODEL, **kwargs)
                with self.assertRaises(CoverageError) as b:
                    query_coverage_workbench(prepared, **kwargs)
                self.assertEqual(a.exception.code, code)
                self.assertEqual(b.exception.code, code)
                self.assertEqual(a.exception.path, b.exception.path)

    def test_page_metadata_defaults_bounds_offset_beyond_total_and_side_collections(self):
        """@verifies TW-LLR-125
        @verifies TW-LLR-127
        """

        prepared = prepare_coverage_workbench(EXTENDED_MODEL)
        default = query_coverage_workbench(prepared)
        self.assertEqual((default["page"]["limit"], default["page"]["offset"]), (100, 0))
        self.assertEqual(default["page"]["returned"], len(default["rows"]))
        self.assertLessEqual(default["page"]["returned"], 100)
        maxed = query_coverage_workbench(prepared, limit=200)
        self.assertEqual(maxed["page"]["limit"], 200)
        self.assertEqual(maxed["page"]["returned"], len(maxed["rows"]))
        with self.assertRaises(CoverageError) as caught:
            query_coverage_workbench(prepared, limit=201)
        self.assertEqual(caught.exception.code, "INVALID_LIMIT")
        past = query_coverage_workbench(prepared, limit=5, offset=10_000)
        self.assertEqual(past["rows"], [])
        self.assertEqual(
            past["page"],
            {"total": default["page"]["total"], "limit": 5, "offset": 10_000, "returned": 0, "hasMore": False},
        )
        first = query_coverage_workbench(prepared, limit=1, offset=0)
        self.assertEqual(first["page"]["returned"], 1)
        self.assertTrue(first["page"]["hasMore"])
        self.assertTrue(default["orphanReferences"])
        self.assertTrue(default["traceabilityGaps"])
        for key in ("orphanReferences", "traceabilityGaps"):
            self.assertEqual(first[key], default[key])
            self.assertEqual(past[key], default[key])
        # The default 100 / max 200 bounds also hold on a larger prepared model.
        bulk = {
            "requirements": [{"id": f"BULK-LLR-{i:03d}", "title": f"T{i}", "text": "body"} for i in range(150)],
            "codeLocations": [],
            "orphans": [],
            "issues": [],
            "gaps": [],
        }
        bulk_prepared = prepare_coverage_workbench(bulk)
        self.assertEqual(
            query_coverage_workbench(bulk_prepared)["page"],
            {"total": 150, "limit": 100, "offset": 0, "returned": 100, "hasMore": True},
        )
        self.assertEqual(
            query_coverage_workbench(bulk_prepared, offset=100)["page"],
            {"total": 150, "limit": 100, "offset": 100, "returned": 50, "hasMore": False},
        )
        self.assertEqual(
            query_coverage_workbench(bulk_prepared, limit=200)["page"],
            {"total": 150, "limit": 200, "offset": 0, "returned": 150, "hasMore": False},
        )
        self.assertEqual(query_coverage_workbench(prepared), default)


class CoverageCacheBehaviorTests(PlatformCase):
    def setUp(self) -> None:
        super().setUp()
        self.pipeline = _CoveragePipeline()
        self.start(fake=self.pipeline)
        self.pid = self.create_project("缓存行为项目")["id"]
        self.import_source_ok(self.pid)
        self.import_snapshot_ok(self.pid)
        self.eids = [self._build() for _ in range(4)]

    def _build(self) -> str:
        resp = self.request("POST", f"/api/projects/{self.pid}/evidence-builds", {})
        self.assertEqual(resp.status, 202, resp.text[:300])
        payload = resp.json()
        job = self.wait_job(payload["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        return payload["evidenceRevision"]["id"]

    def _url(self, eid: str, suffix: str = "") -> str:
        return f"/api/projects/{self.pid}/evidence-revisions/{eid}/coverage{suffix}"

    def test_cache_key_stat_invalidation_bounded_lru_and_best_effort_warm(self) -> None:
        """@verifies TW-LLR-125
        @verifies TW-LLR-126
        """

        cache = self.service._coverage_cache
        self.assertEqual(len(cache), 3)
        for eid in self.eids:
            resp = self.request("GET", self._url(eid))
            self.assertEqual(resp.status, 200, resp.text[:300])
            self.assertLessEqual(len(cache), 3)
        # Warm-up failures are best-effort only and never break later requests.
        self.service._warm_coverage_cache(self.pid, "ev_missing")
        self.service._prewarm_coverage_artifact(self.pid, self.eids[-1], self.root / "missing-model.json")
        self.assertLessEqual(len(cache), 3)
        # Replacing the artifact changes the stat key: the old prepared index is not reused.
        target_eid = self.eids[-1]
        artifact = (
            self.data_dir / "projects" / self.pid / "evidence-revisions" / target_eid / "trace-model.extended.json"
        )
        old_keys = [key for key in cache if key[1] == target_eid]
        self.assertEqual(len(old_keys), 1)
        old_prepared = cache[old_keys[0]]
        model = json.loads(artifact.read_text(encoding="utf-8"))
        title = "stat-key-invalidated-title"
        req_id = model["requirements"][0]["id"]
        model["requirements"][0]["title"] = title
        for item in model["hierarchy"]["requirements"]:
            if item.get("id") == req_id:
                item["title"] = title
        artifact.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
        resp = self.request("GET", self._url(target_eid, f"?q={req_id}&limit=5"))
        self.assertEqual(resp.status, 200, resp.text[:300])
        self.assertEqual(resp.json()["rows"][0]["title"], title)
        self.assertLessEqual(len(cache), 3)
        new_keys = [key for key in cache if key[1] == target_eid]
        self.assertTrue(new_keys)
        self.assertNotEqual(new_keys[-1], old_keys[0])
        self.assertIsNot(cache[new_keys[-1]], old_prepared)
        # Cache miss falls back to on-demand derivation identical to one-shot derive().
        cache.clear()
        fallback = self.request("GET", self._url(target_eid)).json()
        self.assertEqual(fallback, derive(json.loads(artifact.read_text(encoding="utf-8"))))
        self.assertEqual(len(cache), 1)

    def test_cache_prepare_and_queries_are_thread_safe_and_bounded(self) -> None:
        """@verifies TW-LLR-126"""

        errors: list[str] = []
        results: list[tuple[str, int, int]] = []
        lock = threading.Lock()
        barrier = threading.Barrier(8)

        def worker(index: int) -> None:
            try:
                barrier.wait(timeout=5)
                for step in range(5):
                    eid = self.eids[(index + step) % len(self.eids)]
                    prepared = self.service._prepared_coverage(self.pid, eid)
                    output = self.service.coverage_workbench(self.pid, eid, view="all", limit=5, offset=0)
                    with lock:
                        results.append((prepared["schemaVersion"], len(output["rows"]), len(self.service._coverage_cache)))
            except Exception as exc:  # noqa: BLE001 - collected and asserted on main thread
                with lock:
                    errors.append(repr(exc))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 40)
        self.assertTrue(all(schema == "traceweave.coverage-workbench/v1" for schema, _rows, _size in results))
        self.assertTrue(all(rows == 5 and size <= 3 for _schema, rows, size in results))
        self.assertLessEqual(len(self.service._coverage_cache), 3)


if __name__ == "__main__":
    unittest.main()
