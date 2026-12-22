"""Prepared coverage index must be exactly equivalent to one-shot derivation."""

from __future__ import annotations

import copy
import unittest

try:
    from .test_coverage import BASE_MODEL, EXTENDED_MODEL, GTEST_MODEL, derive
except ImportError:
    from test_coverage import BASE_MODEL, EXTENDED_MODEL, GTEST_MODEL, derive

from traceweave_platform.coverage import (
    CoverageError,
    prepare_coverage_workbench,
    query_coverage_workbench,
)


class PreparedCoverageEquivalenceTests(unittest.TestCase):
    maxDiff = None

    def test_every_view_search_level_and_page_matches_one_shot_derivation(self):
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


if __name__ == "__main__":
    unittest.main()
