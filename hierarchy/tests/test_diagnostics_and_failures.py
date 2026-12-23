from __future__ import annotations

import json
import unittest
from pathlib import Path

from _support import (
    BASE, EXT, HIGH, LINK_HEADER, LINKS, TOP, run_cli, standard_row, temp_dir, write_links,
    render_links,
)
from tw_hierarchy.model import (
    HierarchyBuildError,
    build_extended_model,
    verify_model,
)


def _link_rows():
    """A deliberately messy export: valid edges mixed with every diagnostic."""
    return [
        # row 2 accepted link-0001
        standard_row("SSY-TOP-001", "SSY-HLR-001", "derives", LinkID="R2"),
        # row 3 reversed accepted link-0002
        standard_row("SSY-HLR-001", "SSY-TOP-002", "derives", LinkID="R3"),
        # row 4 duplicate edge (same normalized triple as row 2)
        standard_row("SSY-TOP-001", "SSY-HLR-001", "derives", LinkID="R4"),
        # row 5 TOP -> LLR jump
        standard_row("SSY-TOP-001", "SSY-LLR-001", "derives", LinkID="R5"),
        # row 6 same level HLR -> HLR
        standard_row("SSY-HLR-001", "SSY-HLR-002", "derives", LinkID="R6"),
        # row 7 self-loop
        standard_row("SSY-TOP-002", "SSY-TOP-002", "derives", LinkID="R7"),
        # row 8 unknown source
        standard_row("SSY-LLR-999", "SSY-HLR-001", "refines", LinkID="R8"),
        # row 9 unknown target
        standard_row("SSY-HLR-002", "SSY-LLR-999", "refines", LinkID="R9"),
        # row 10 accepted link-0003
        standard_row("SSY-HLR-001", "SSY-LLR-001", "refines", LinkID="R10"),
        # row 11 same pair but different relation -> distinct edge link-0004
        standard_row("SSY-HLR-001", "SSY-LLR-001", "derives", LinkID="R11"),
        # row 12 duplicate of row 10
        standard_row("SSY-HLR-001", "SSY-LLR-001", "refines", LinkID="R12"),
        # row 13 accepted link-0005 with LinkID DUP
        standard_row("SSY-TOP-001", "SSY-HLR-002", "derives", LinkID="DUP", Status="Approved"),
        # row 14 accepted link-0006, same LinkID DUP -> warning but edge kept
        standard_row("SSY-TOP-002", "SSY-HLR-002", "derives", LinkID="DUP"),
    ]


class LinkDiagnosticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = temp_dir()
        cls.tmpdir = cls.tmp.__enter__()
        cls.rows = _link_rows()
        cls.links_path = write_links(cls.tmpdir / "messy.TRACE_LINKS.csv", cls.rows)
        cls.ext = build_extended_model(str(TOP), str(HIGH), str(BASE), str(cls.links_path))
        cls.h = cls.ext["hierarchy"]
        cls.issues = cls.h["issues"]
        cls.links = cls.h["links"]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.__exit__(None, None, None)

    def test_messy_build_remains_self_consistent(self):
        """
        @verifies TW-LLR-062
        @verifies TW-LLR-064
        """
        self.assertEqual(verify_model(self.ext), [])
        self.assertEqual(self.h["stats"]["rawLinkRows"], 13)
        self.assertEqual(self.h["stats"]["links"], 6)
        self.assertEqual(self.h["stats"]["unresolvedLinks"], 7)
        self.assertEqual(self.h["stats"]["issues"], 8)
        self.assertEqual(len(self.issues), 8)
        self.assertEqual([l["id"] for l in self.links],
                         ["link-0001", "link-0002", "link-0003", "link-0004", "link-0005", "link-0006"])
        self.assertEqual([l["sourceRow"] for l in self.links], [2, 3, 10, 11, 13, 14])

    def test_every_diagnostic_code_severity_and_row(self):
        """
        @verifies TW-LLR-062
        """
        got = [(i["id"], i["severity"], i["code"], i["line"]) for i in self.issues]
        self.assertEqual(got, [
            ("HIER-ISSUE-0001", "warning", "DUPLICATE_LINK", 4),
            ("HIER-ISSUE-0002", "error", "CROSS_LEVEL_SKIP", 5),
            ("HIER-ISSUE-0003", "error", "SAME_LEVEL_LINK", 6),
            ("HIER-ISSUE-0004", "error", "SELF_LOOP", 7),
            ("HIER-ISSUE-0005", "error", "UNKNOWN_ENDPOINT", 8),
            ("HIER-ISSUE-0006", "error", "UNKNOWN_ENDPOINT", 9),
            ("HIER-ISSUE-0007", "warning", "DUPLICATE_LINK", 12),
            ("HIER-ISSUE-0008", "warning", "DUPLICATE_LINK_ID", 14),
        ])
        self.assertEqual(sum(1 for i in self.issues if i["severity"] == "error"), 5)
        self.assertEqual(sum(1 for i in self.issues if i["severity"] == "warning"), 3)
        for issue in self.issues:
            self.assertEqual(issue["file"], self.links_path.as_posix())
            self.assertTrue(issue["message"])
            self.assertIsInstance(issue["sourceId"], str)
            self.assertIsInstance(issue["targetId"], str)

    def test_duplicate_edge_points_to_first_and_is_not_admitted_twice(self):
        """
        @verifies TW-LLR-062
        """
        dup1 = self.issues[0]
        dup2 = self.issues[6]
        self.assertEqual(dup1["duplicateOf"], "link-0001")
        self.assertEqual(dup2["duplicateOf"], "link-0003")
        triples = [(l["upstreamId"], l["downstreamId"], l["relation"]) for l in self.links]
        self.assertEqual(len(triples), len(set(triples)))
        # Different relation on the same node pair is a distinct authoritative edge.
        self.assertEqual(triples.count(("SSY-HLR-001", "SSY-LLR-001", "refines")), 1)
        self.assertEqual(triples.count(("SSY-HLR-001", "SSY-LLR-001", "derives")), 1)
        self.assertEqual(self.links[2]["relationLabel"], "细化说明")
        self.assertEqual(self.links[3]["relationLabel"], "派生分解")

    def test_skip_same_self_unknown_never_become_edges(self):
        """
        @verifies TW-LLR-062
        """
        edges = {(l["upstreamId"], l["downstreamId"]) for l in self.links}
        self.assertNotIn(("SSY-TOP-001", "SSY-LLR-001"), edges)
        self.assertNotIn(("SSY-HLR-001", "SSY-HLR-002"), edges)
        self.assertNotIn(("SSY-TOP-002", "SSY-TOP-002"), edges)
        self.assertNotIn(("SSY-LLR-999", "SSY-HLR-001"), edges)
        self.assertNotIn(("SSY-HLR-002", "SSY-LLR-999"), edges)
        # HLR-001 -> LLR-001 appears twice as two distinct relations (refines/derives).
        self.assertEqual(len(edges), 5)
        self.assertEqual(len(self.links), 6)
        messages = {i["code"]: i["message"] for i in self.issues}
        self.assertIn("SSY-LLR-999", messages["UNKNOWN_ENDPOINT"])
        self.assertIn("self-loop", messages["SELF_LOOP"])
        self.assertIn("skip", messages["CROSS_LEVEL_SKIP"].lower())
        self.assertIn("same level", messages["SAME_LEVEL_LINK"])

    def test_reversed_row_normalized_and_original_direction_kept(self):
        """
        @verifies TW-LLR-062
        """
        rev = self.links[1]
        self.assertEqual((rev["upstreamId"], rev["downstreamId"]), ("SSY-TOP-002", "SSY-HLR-001"))
        self.assertEqual(rev["rawDirection"], "reversed")
        self.assertEqual((rev["rawSourceId"], rev["rawTargetId"]), ("SSY-HLR-001", "SSY-TOP-002"))
        self.assertEqual(rev["rawRelation"], "derives")
        self.assertEqual(self.h["stats"]["reversedLinks"], 1)

    def test_duplicate_link_id_warning_keeps_edge_and_status_preserved(self):
        """
        @verifies TW-LLR-062
        """
        last = self.issues[-1]
        self.assertEqual(last["severity"], "warning")
        self.assertEqual(last["duplicateOf"], "DUP")
        self.assertIn("row 13", last["message"])
        kept = self.links[-1]
        self.assertEqual((kept["upstreamId"], kept["downstreamId"]), ("SSY-TOP-002", "SSY-HLR-002"))
        self.assertEqual(self.links[-2]["status"], "approved")
        self.assertEqual(self.links[-2]["rawStatus"], "Approved")
        self.assertEqual(kept["status"], "active")
        self.assertEqual(kept["linkId"], "DUP")

    def test_gaps_reflect_only_admitted_edges(self):
        """
        @verifies TW-LLR-063
        """
        gap_ids = [(g["requirementId"], g["missing"]) for g in self.h["traceGaps"]]
        self.assertIn(("SSY-HLR-003", "upstream"), gap_ids)
        self.assertIn(("SSY-HLR-003", "downstream"), gap_ids)
        self.assertIn(("SSY-LLR-002", "upstream"), gap_ids)
        # LLR-001 now has two HLR parents (refines and derives edges from HLR-001).
        self.assertEqual(self.h["index"]["byRequirement"]["SSY-LLR-001"]["upstreamIds"], ["SSY-HLR-001"])
        self.assertEqual(
            self.h["index"]["byRequirement"]["SSY-LLR-001"]["upstreamLinkIds"],
            ["link-0003", "link-0004"],
        )

    def test_duplicate_across_raw_directions_is_detected(self):
        """
        @verifies TW-LLR-062
        """
        with temp_dir() as tmp:
            rows = [
                standard_row("SSY-TOP-001", "SSY-HLR-001", "derives"),
                standard_row("SSY-HLR-001", "SSY-TOP-001", "derives"),
            ]
            p = write_links(tmp / "dup.csv", rows)
            ext = build_extended_model(str(TOP), str(HIGH), str(BASE), str(p))
            h = ext["hierarchy"]
            self.assertEqual(len(h["links"]), 1)
            self.assertEqual(h["links"][0]["rawDirection"], "as-exported")
            self.assertEqual([i["code"] for i in h["issues"]], ["DUPLICATE_LINK"])
            self.assertEqual(h["issues"][0]["severity"], "warning")
            self.assertEqual(h["issues"][0]["duplicateOf"], "link-0001")
            self.assertEqual(h["stats"]["rawLinkRows"], 2)
            self.assertEqual(h["stats"]["unresolvedLinks"], 1)
            self.assertEqual(h["stats"]["issues"], 1)
            self.assertEqual(verify_model(ext), [])

    def test_header_only_links_file_is_valid_zero_edge_graph(self):
        """
        @verifies TW-LLR-066
        """
        with temp_dir() as tmp:
            p = write_links(tmp / "empty-links.csv", [])
            ext = build_extended_model(str(TOP), str(HIGH), str(BASE), str(p))
            h = ext["hierarchy"]
            self.assertEqual(h["links"], [])
            self.assertEqual(h["issues"], [])
            self.assertEqual(h["stats"]["links"], 0)
            self.assertEqual(h["stats"]["rawLinkRows"], 0)
            self.assertEqual(h["stats"]["unresolvedLinks"], 0)
            self.assertGreater(h["stats"]["traceGaps"], 0)
            self.assertEqual(verify_model(ext), [])

    def test_links_without_bom_accepted(self):
        """
        @verifies TW-LLR-065
        """
        with temp_dir() as tmp:
            p = write_links(tmp / "nobom.csv", [standard_row("SSY-TOP-001", "SSY-HLR-001")], bom=False)
            ext = build_extended_model(str(TOP), str(HIGH), str(BASE), str(p))
            self.assertEqual(len(ext["hierarchy"]["links"]), 1)

    def test_fatal_contracts_never_leave_output(self):
        """
        @verifies TW-LLR-065
        """
        with temp_dir() as tmp:
            out = tmp / "out.json"
            out.write_text("PREVIOUS GOOD OUTPUT", encoding="utf-8")
            overlay = tmp / "overlay.json"
            cases = [
                ("missing_top", ["--top", str(tmp / "nope.csv"), "--high", str(HIGH), "--base-model", str(BASE), "--links", str(LINKS)]),
                ("missing_base", ["--top", str(TOP), "--high", str(HIGH), "--base-model", str(tmp / "nope.json"), "--links", str(LINKS)]),
            ]
            # link syntax failures
            bad_files = {
                "lf_only": render_links([standard_row("SSY-TOP-001", "SSY-HLR-001")]).replace(b"\r\n", b"\n"),
                "bad_utf8": b"\xef\xbb\xbfLinkID,SourceID,TargetID,Relation\r\n\xff\xfe\r\n",
                "no_header_column": render_links([standard_row("SSY-TOP-001", "SSY-HLR-001")],
                                                 header=["LinkID", "SourceID", "Relation"]),
                "empty_file": b"",
                "unterminated_quote": b'\xef\xbb\xbfSourceID,TargetID,Relation\r\n"SSY-TOP-001,SSY-HLR-001,derives\r\n',
                "empty_required_cell": render_links([standard_row("", "SSY-HLR-001")]),
                "empty_target_cell": render_links([standard_row("SSY-TOP-001", "   ")]),
                "empty_relation_cell": render_links([standard_row("SSY-TOP-001", "SSY-HLR-001", "")]),
                "missing_final_crlf": render_links([standard_row("SSY-TOP-001", "SSY-HLR-001")]).rstrip(b"\r\n"),
                "duplicate_header": render_links([standard_row("SSY-TOP-001", "SSY-HLR-001")],
                                                 header=["SourceID", "TargetID", "Relation", "SourceID"]),
                "too_few_cells": b"\xef\xbb\xbfSourceID,TargetID,Relation\r\nSSY-TOP-001,SSY-HLR-001\r\n",
            }
            for name, data in bad_files.items():
                p = tmp / f"{name}.csv"
                p.write_bytes(data)
                cases.append((name, ["--top", str(TOP), "--high", str(HIGH), "--base-model", str(BASE), "--links", str(p)]))
            for name, args in cases:
                with self.subTest(case=name):
                    proc = run_cli("build", *args, "--out", str(out), "--overlay-out", str(overlay))
                    self.assertNotEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
                    self.assertEqual(out.read_text(encoding="utf-8"), "PREVIOUS GOOD OUTPUT")
                    self.assertFalse(overlay.exists())
                    self.assertIn("ERROR", proc.stderr)
            leftovers = [p.name for p in tmp.iterdir() if p.name.endswith(".tmp")]
            self.assertEqual(leftovers, [])


class SnapshotAndBaseContractTests(unittest.TestCase):
    def _snapshot_bytes(self, path: Path) -> bytes:
        return path.read_bytes()

    def _expect_build_error(self, *, top_bytes=None, high_bytes=None, base_bytes=None, link_bytes=None):
        with temp_dir() as tmp:
            top = tmp / "top.csv"
            high = tmp / "high.csv"
            base = tmp / "base.json"
            links = tmp / "links.csv"
            top.write_bytes(top_bytes if top_bytes is not None else TOP.read_bytes())
            high.write_bytes(high_bytes if high_bytes is not None else HIGH.read_bytes())
            base.write_bytes(base_bytes if base_bytes is not None else BASE.read_bytes())
            links.write_bytes(link_bytes if link_bytes is not None else LINKS.read_bytes())
            with self.assertRaises(HierarchyBuildError):
                build_extended_model(str(top), str(high), str(base), str(links))

    def test_bad_snapshot_bytes_and_headers(self):
        """
        @verifies TW-LLR-065
        """
        raw = TOP.read_bytes()
        self._expect_build_error(top_bytes=raw[3:])  # missing BOM
        self._expect_build_error(top_bytes=raw.replace(b"\r\n", b"\n"))  # LF-only
        self._expect_build_error(top_bytes=raw.rstrip(b"\r\n"))  # final CRLF missing
        self._expect_build_error(top_bytes=raw.replace(b"Absolute Number", b"AbsNo"))  # header mismatch
        self._expect_build_error(top_bytes=raw + b"\xff\xfe\r\n")  # invalid UTF-8 appended
        self._expect_build_error(top_bytes=b"\xef\xbb\xbfID,Title\r\n")  # truncated header
        # A header-only TOP snapshot is the platform's "omitted role" placeholder;
        # partial builds are covered by platform/tests/test_simplified_requirements.py.
        self._expect_build_error(top_bytes=raw.replace(b'"SSY-TOP-001"', b'""', 1))  # empty ID
        self._expect_build_error(top_bytes=raw.replace(b'"SSY-TOP-001"', b'"SSY-TOP-001 "', 1))  # padded ID
        self._expect_build_error(top_bytes=raw.replace(b'"SSY-TOP-002"', b'"SSY-TOP-001"', 1))  # duplicate within TOP
        self._expect_build_error(top_bytes=raw.replace(b'"2011"', b'"02011"', 1))  # bad absolute number
        self._expect_build_error(top_bytes=raw.replace(b'"Synthetic-Demo"', b'"Bad\x01Status"', 1))  # control in value

    def test_duplicate_ids_across_files_and_base_are_fatal(self):
        """
        @verifies TW-LLR-061
        @verifies TW-LLR-065
        """
        self._expect_build_error(high_bytes=HIGH.read_bytes().replace(b'"SSY-HLR-008"', b'"SSY-TOP-001"', 1))
        # HLR snapshot claims an existing base LLR ID.
        self._expect_build_error(high_bytes=HIGH.read_bytes().replace(b'"SSY-HLR-001"', b'"SSY-LLR-001"', 1))
        # TOP claims an HLR ID already in HIGH.
        self._expect_build_error(top_bytes=TOP.read_bytes().replace(b'"SSY-TOP-001"', b'"SSY-HLR-001"', 1))
        # TOP and HIGH both renamed consistently to the same colliding ID.
        t = TOP.read_bytes().replace(b'"SSY-TOP-001"', b'"SSY-HLR-001"', 1)
        h = HIGH.read_bytes().replace(b'"SSY-HLR-008"', b'"SSY-HLR-001"', 1)
        self._expect_build_error(top_bytes=t, high_bytes=h)
        # A base model with duplicate IDs is rejected.
        base = json.loads(BASE.read_text(encoding="utf-8"))
        base["requirements"].append(dict(base["requirements"][0]))
        self._expect_build_error(base_bytes=json.dumps(base, ensure_ascii=False).encode())

    def test_bad_base_json_or_shape(self):
        self._expect_build_error(base_bytes=b"{not json")
        self._expect_build_error(base_bytes=b"[]")
        base = json.loads(BASE.read_text(encoding="utf-8"))
        base["schemaVersion"] = "traceweave/v2"
        self._expect_build_error(base_bytes=json.dumps(base).encode())
        base = json.loads(BASE.read_text(encoding="utf-8"))
        del base["codeContents"]
        self._expect_build_error(base_bytes=json.dumps(base).encode())
        # An empty base (no LLR supplied) is accepted for simplified partial builds;
        # requirement-less evidence is covered by platform/tests/test_simplified_requirements.py.

    def test_malformed_quoted_csv_field(self):
        """
        @verifies TW-LLR-065
        """
        raw = TOP.read_bytes()
        # Turn the first data row into an unterminated quoted field.
        broken = raw.replace(b'"SSY-TOP-001"', b'"SSY-TOP-001', 1)
        self._expect_build_error(top_bytes=broken)

    def test_rfc4180_quoted_fields_and_stable_error_locations(self):
        """
        @verifies TW-LLR-065
        """
        from tw_hierarchy.csvio import (
            CsvContractError,
            SNAPSHOT_HEADER,
            parse_doors_snapshot,
            parse_rfc4180_crlf,
            parse_trace_links,
        )

        rows = parse_rfc4180_crlf('"a,b","say ""hi""","line1\r\nline2"\r\n', "quoted.csv")
        self.assertEqual(rows, [["a,b", 'say "hi"', "line1\r\nline2"]])
        # A quoted optional column may carry commas, doubled quotes and embedded CRLF.
        data = (
            "SourceID,TargetID,Relation,Note\r\n"
            '"SSY-TOP-001","SSY-HLR-001","derives","comma, doubled ""quote"" and\r\nnewline"\r\n'
        ).encode("utf-8")
        parsed = parse_trace_links(data, "links.csv")
        self.assertEqual(parsed["rows"], 1)
        self.assertEqual(parsed["records"][0]["row"], 2)
        self.assertEqual(parsed["records"][0]["raw"]["Note"], 'comma, doubled "quote" and\r\nnewline')
        # Errors report stable row numbers but never echo sensitive field text.
        secret = "SENSITIVE_SOURCE_BODY_9f3a"
        row1 = ["SSY-TOP-001", "Title", secret, "/Module", "1.0", "1", "obj1", "Approved", "0"]
        row2 = ["SSY-TOP-001", "Title2", "other", "/Module", "1.0", "2", "obj2", "Approved", "0"]

        def quoted(values):
            return '"' + '","'.join(values) + '"'

        snapshot = (
            b"\xef\xbb\xbf"
            + (",".join(SNAPSHOT_HEADER) + "\r\n" + quoted(row1) + "\r\n" + quoted(row2) + "\r\n").encode("utf-8")
        )
        with self.assertRaises(CsvContractError) as caught:
            parse_doors_snapshot(snapshot, "TOP.csv", level="TOP")
        message = str(caught.exception)
        self.assertIn("record 3", message)
        self.assertIn("duplicate ID", message)
        self.assertNotIn(secret, message)

    def test_subset_builds_do_not_fabricate_missing_levels(self):
        """
        @verifies TW-LLR-066
        """
        from tw_hierarchy.csvio import SNAPSHOT_HEADER

        header = b"\xef\xbb\xbf" + (",".join(SNAPSHOT_HEADER) + "\r\n").encode("utf-8")
        with temp_dir() as tmp:
            empty_top = tmp / "empty_top.csv"
            empty_high = tmp / "empty_high.csv"
            empty_links = tmp / "empty_links.csv"
            empty_top.write_bytes(header)
            empty_high.write_bytes(header)
            empty_links.write_bytes(b"SourceID,TargetID,Relation\r\n")

            # Only LLR: both snapshots are header-only placeholders; no TOP/HLR is invented.
            only_llr = build_extended_model(str(empty_top), str(empty_high), str(BASE), str(empty_links))
            h = only_llr["hierarchy"]
            self.assertEqual([r["level"] for r in h["requirements"]], ["LLR"] * 12)
            self.assertEqual((h["stats"]["top"], h["stats"]["high"], h["stats"]["low"]), (0, 0, 12))
            self.assertEqual(
                [(g["requirementId"], g["missing"]) for g in h["traceGaps"]],
                [(f"SSY-LLR-{i:03d}", "upstream") for i in range(1, 13)],
            )
            self.assertEqual(verify_model(only_llr, allow_partial=True), [])
            self.assertEqual(
                only_llr,
                build_extended_model(str(empty_top), str(empty_high), str(BASE), str(empty_links)),
            )

            # Only TOP/HLR: empty base requirements means no LLR is invented.
            base = json.loads(BASE.read_text(encoding="utf-8"))
            base["requirements"] = []
            base["stats"] = dict(base["stats"], requirements=0)
            empty_base = tmp / "empty_base.json"
            empty_base.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
            only_top_hlr = build_extended_model(str(TOP), str(HIGH), str(empty_base), str(empty_links))
            h2 = only_top_hlr["hierarchy"]
            self.assertEqual(sorted({r["level"] for r in h2["requirements"]}), ["HLR", "TOP"])
            self.assertEqual((h2["stats"]["top"], h2["stats"]["high"], h2["stats"]["low"]), (4, 8, 0))
            self.assertEqual(verify_model(only_top_hlr, allow_partial=True), [])
            self.assertTrue(any("contains no LLR requirement" in e for e in verify_model(only_top_hlr)))

            # Empty layer: all three inputs are empty; no requirement is fabricated.
            empty = build_extended_model(str(empty_top), str(empty_high), str(empty_base), str(empty_links))
            self.assertEqual(empty["hierarchy"]["requirements"], [])
            self.assertEqual(empty["hierarchy"]["stats"]["requirements"], 0)
            self.assertEqual(verify_model(empty, allow_partial=True), [])
            self.assertTrue(any("non-empty array" in e for e in verify_model(empty)))

    def test_legacy_three_column_links_preserve_unknown_relations(self):
        """
        @verifies TW-LLR-066
        """
        with temp_dir() as tmp:
            p = write_links(
                tmp / "legacy.csv",
                [
                    standard_row("SSY-TOP-001", "SSY-HLR-001", "custom-rel"),
                    standard_row("SSY-HLR-001", "SSY-TOP-002", "custom-rel-2"),
                    standard_row("SSY-HLR-001", "SSY-LLR-001", "custom-rel"),
                ],
                header=["SourceID", "TargetID", "Relation"],
            )
            ext = build_extended_model(str(TOP), str(HIGH), str(BASE), str(p))
            h = ext["hierarchy"]
            self.assertEqual([l["relation"] for l in h["links"]], ["custom-rel", "custom-rel-2", "custom-rel"])
            self.assertEqual(
                [l["relationLabel"] for l in h["links"]],
                ["custom-rel", "custom-rel-2", "custom-rel"],
            )
            self.assertEqual(
                [(l["upstreamId"], l["downstreamId"]) for l in h["links"]],
                [
                    ("SSY-TOP-001", "SSY-HLR-001"),
                    ("SSY-TOP-002", "SSY-HLR-001"),
                    ("SSY-HLR-001", "SSY-LLR-001"),
                ],
            )
            self.assertEqual(h["links"][1]["rawSourceId"], "SSY-HLR-001")
            self.assertEqual(h["links"][1]["rawTargetId"], "SSY-TOP-002")
            self.assertEqual(h["links"][1]["rawDirection"], "reversed")
            self.assertEqual(h["issues"], [])
            self.assertEqual(verify_model(ext), [])


if __name__ == "__main__":
    unittest.main()
