from __future__ import annotations

import copy
import csv
import io
import json
import os
import unittest
from unittest import mock

from _support import (
    BASE, BASE_SHA256, EXT, HIGH, LINKS, ROOT, TOP, read_model, run_cli, temp_dir,
)
from tw_hierarchy.io_utils import IoError, atomic_write_bytes, atomic_write_text, read_json_file
from tw_hierarchy.model import (
    dump_json,
    verify_against_recorded_base_sha,
    verify_model,
)


class VerifyModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ext = read_model()
        cls.base = json.loads(BASE.read_text(encoding="utf-8"))

    def fresh(self):
        return copy.deepcopy(self.ext)

    def assertInvalid(self, model, needle=None, base=None):
        errors = verify_model(model)
        self.assertTrue(errors, "expected verification errors")
        if needle is not None:
            self.assertTrue(any(needle in e for e in errors), f"{needle!r} not in {errors!r}")
        if base is not None:
            self.assertTrue(verify_model(self.ext, base=base))

    def test_valid_model_and_full_base_compare(self):
        """
        @verifies TW-LLR-064
        """
        self.assertEqual(verify_model(self.ext), [])
        self.assertEqual(verify_model(self.ext, base=self.base), [])
        self.assertIsNone(verify_against_recorded_base_sha(self.ext, str(BASE)))

    def test_wrong_top_or_missing_overlay(self):
        m = self.fresh(); m["schemaVersion"] = "traceweave/v2"; self.assertInvalid(m, "schemaVersion")
        m = self.fresh(); del m["hierarchy"]; self.assertInvalid(m, "hierarchy overlay")
        m = self.fresh(); m["hierarchy"]["schemaVersion"] = "x"; self.assertInvalid(m, "hierarchy.schemaVersion")
        self.assertInvalid([], "JSON object")

    def test_levels_must_be_fixed_table(self):
        m = self.fresh(); m["hierarchy"]["levels"][0]["id"] = "TOP-LEVEL"
        self.assertInvalid(m, "hierarchy.levels")
        m = self.fresh(); m["hierarchy"]["levels"].pop()
        self.assertInvalid(m, "hierarchy.levels")
        m = self.fresh(); m["hierarchy"]["levels"][2]["order"] = 4
        self.assertInvalid(m, "hierarchy.levels")

    def test_requirement_identity_and_level_tampering(self):
        """
        @verifies TW-LLR-064
        """
        m = self.fresh(); m["hierarchy"]["requirements"][1]["id"] = m["hierarchy"]["requirements"][0]["id"]
        self.assertInvalid(m, "duplicate id")
        m = self.fresh(); m["hierarchy"]["requirements"][0]["level"] = "HLR"
        self.assertInvalid(m, "ordered TOP, HLR, LLR")
        m = self.fresh(); m["hierarchy"]["requirements"].pop(12)  # first LLR node
        self.assertInvalid(m, "LLR requirements must equal base")
        m = self.fresh(); m["hierarchy"]["requirements"][14]["title"] = "篡改标题"
        self.assertInvalid(m, "must match the base requirement exactly")
        m = self.fresh(); m["hierarchy"]["requirements"][14]["text"] = "篡改正文"
        self.assertInvalid(m, "must match the base requirement exactly")
        m = self.fresh(); m["hierarchy"]["requirements"][14]["source"]["edited"] = True
        self.assertInvalid(m, "must match the base requirement exactly")
        m = self.fresh(); m["hierarchy"]["requirements"][4]["text"] = "  "
        self.assertInvalid(m, "text must be a non-empty string")
        m = self.fresh(); m["hierarchy"]["requirements"][4]["unexpected"] = 1
        self.assertInvalid(m, "unexpected requirement fields")
        m = self.fresh(); m["hierarchy"]["requirements"][4]["source"]["kind"] = "guessed"
        self.assertInvalid(m, "source.kind")
        m = self.fresh()
        for r in m["hierarchy"]["requirements"]:
            if r["level"] == "HLR":
                r["level"] = "LLR"
        self.assertInvalid(m, "contains no HLR requirement")

    def test_top_level_base_tampering(self):
        """
        @verifies TW-LLR-064
        """
        m = self.fresh(); m["generatedAt"] = "2030-01-01T00:00:00Z"
        self.assertEqual(verify_model(m), [])  # structural self-check alone cannot know the old timestamp
        self.assertTrue(verify_model(m, base=self.base))
        m = self.fresh(); m["requirements"][0]["title"] = "changed"
        self.assertInvalid(m, "must match the base requirement exactly")
        self.assertTrue(verify_model(self.ext, base=dict(self.base, demo=False)))
        # Base copy with different raw bytes is caught by the recorded hash helper.
        with temp_dir() as tmp:
            changed = tmp / "base.json"
            changed.write_bytes(BASE.read_bytes() + b"\n")
            self.assertIn("does not match", verify_against_recorded_base_sha(self.ext, str(changed)))
            self.assertIn("cannot read", verify_against_recorded_base_sha(self.ext, str(tmp / "missing.json")))

    def test_link_ref_integrity_and_adjacency(self):
        """
        @verifies TW-LLR-064
        """
        m = self.fresh(); m["hierarchy"]["links"][0]["downstreamId"] = "SSY-HLR-999"
        self.assertInvalid(m, "upstreamId/downstreamId must reference")
        m = self.fresh(); m["hierarchy"]["links"][0]["relation"] = ""
        self.assertInvalid(m, "relation must be a non-empty string")
        m = self.fresh(); m["hierarchy"]["links"][0]["rawDirection"] = "sideways"
        self.assertInvalid(m, "rawDirection")
        m = self.fresh(); m["hierarchy"]["links"][0]["rawSourceId"] = "SSY-HLR-001"
        self.assertInvalid(m, "as-exported raw ids")
        m = self.fresh()
        m["hierarchy"]["links"][0]["downstreamId"] = "SSY-LLR-001"
        m["hierarchy"]["links"][0]["downstreamLevel"] = "LLR"
        self.assertInvalid(m, "only adjacent upstream->downstream")
        # Duplicate normalized edge.
        m = self.fresh()
        m["hierarchy"]["links"][1] = copy.deepcopy(m["hierarchy"]["links"][0])
        m["hierarchy"]["links"][1]["id"] = "link-0002"
        self.assertInvalid(m, "duplicate normalized edge")
        m = self.fresh(); m["hierarchy"]["links"][0]["sourceRow"] = 7
        self.assertInvalid(m, "sourceRow")
        m = self.fresh(); m["hierarchy"]["links"][0]["id"] = "link-9999"
        self.assertInvalid(m, "link-0001")
        m = self.fresh(); m["hierarchy"]["links"][0]["origin"] = "similar-id-guess"
        self.assertInvalid(m, "origin")

    def test_index_gaps_stats_tampering(self):
        """
        @verifies TW-LLR-064
        """
        m = self.fresh(); m["hierarchy"]["index"]["byRequirement"]["SSY-TOP-001"]["ancestorIds"] = ["SSY-TOP-002"]
        self.assertInvalid(m, "hierarchy.index")
        m = self.fresh(); m["hierarchy"]["index"]["byRequirement"]["SSY-LLR-010"]["codeLocationUids"] = []
        self.assertInvalid(m, "hierarchy.index")
        m = self.fresh(); m["hierarchy"]["traceGaps"] = []
        self.assertInvalid(m, "traceGaps")
        m = self.fresh(); m["hierarchy"]["traceGaps"][0]["requirementId"] = "SSY-HLR-007"
        self.assertInvalid(m, "traceGaps")
        m = self.fresh(); m["hierarchy"]["stats"]["links"] = 24
        self.assertInvalid(m, "hierarchy.stats mismatch")
        m = self.fresh(); m["hierarchy"]["stats"]["traceGaps"] = 99
        self.assertInvalid(m, "traceGaps")
        m = self.fresh(); m["hierarchy"]["stats"]["issues"] = 1
        self.assertInvalid(m, "stats")
        m = self.fresh(); m["hierarchy"]["stats"]["rawLinkRows"] = 26
        self.assertInvalid(m, "hierarchy.stats mismatch")
        m = self.fresh(); m["hierarchy"]["stats"]["requirements"] = 23
        self.assertInvalid(m, "stats.requirements")
        m = self.fresh(); del m["hierarchy"]["stats"]["multiUpstreamRequirements"]
        self.assertInvalid(m, "hierarchy.stats mismatch")

    def test_issue_shape_tampering(self):
        m = self.fresh()
        issue = {
            "id": "HIER-ISSUE-0001", "severity": "error", "code": "UNKNOWN_ENDPOINT",
            "message": "bogus", "file": "links.csv", "line": 99,
            "sourceId": "A", "targetId": "B", "relation": "derives",
        }
        bad = copy.deepcopy(issue); bad["code"] = "FUZZY_MATCH"
        m2 = self.fresh(); m2["hierarchy"]["issues"] = [bad]; m2["hierarchy"]["stats"]["issues"] = 1
        self.assertInvalid(m2, "not a known hierarchy diagnostic")
        bad = copy.deepcopy(issue); bad["id"] = "X-1"
        m3 = self.fresh(); m3["hierarchy"]["issues"] = [bad]; m3["hierarchy"]["stats"]["issues"] = 1
        self.assertInvalid(m3, "HIER-ISSUE")
        bad = copy.deepcopy(issue); bad["extra"] = 1
        m4 = self.fresh(); m4["hierarchy"]["issues"] = [bad]; m4["hierarchy"]["stats"]["issues"] = 1
        self.assertInvalid(m4, "unexpected issue fields")
        bad = copy.deepcopy(issue); bad["line"] = 2  # collides with admitted link row
        m5 = self.fresh(); m5["hierarchy"]["issues"] = [bad]; m5["hierarchy"]["stats"]["issues"] = 1
        self.assertInvalid(m5, "collides with an admitted link")

    def test_verify_cli_exit_codes_json_and_base_model(self):
        """
        @verifies TW-LLR-064
        """
        proc = run_cli("verify", "--model", str(EXT), "--base-model", str(BASE), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        parsed = json.loads(proc.stdout)
        self.assertTrue(parsed["valid"])
        self.assertEqual(parsed["errors"], [])
        self.assertEqual(parsed["hierarchySchema"], "traceweave.hierarchy/v1")
        self.assertEqual(parsed["stats"]["requirements"], 24)
        with temp_dir() as tmp:
            bad = tmp / "bad.json"
            m = self.fresh(); m["hierarchy"]["stats"]["links"] = 999
            bad.write_text(dump_json(m), encoding="utf-8")
            proc = run_cli("verify", "--model", str(bad), "--json")
            self.assertEqual(proc.returncode, 1)
            parsed = json.loads(proc.stdout)
            self.assertFalse(parsed["valid"])
            self.assertTrue(parsed["errors"])
            proc = run_cli("verify", "--model", str(bad))
            self.assertEqual(proc.returncode, 1)
            self.assertIn("INVALID", proc.stdout)
            proc = run_cli("verify", "--model", str(tmp / "nope.json"))
            self.assertEqual(proc.returncode, 2)
            proc = run_cli("verify", "--model", str(EXT), "--base-model", str(bad))
            self.assertEqual(proc.returncode, 1)


class AtomicWriteTests(unittest.TestCase):
    def test_success_creates_parents_replaces_and_leaves_no_temp(self):
        with temp_dir() as tmp:
            target = tmp / "deep" / "dir" / "out.json"
            atomic_write_text(str(target), "first")
            self.assertEqual(target.read_text(encoding="utf-8"), "first")
            atomic_write_text(str(target), "second ✓")
            self.assertEqual(target.read_text(encoding="utf-8"), "second ✓")
            leftovers = [p.name for p in target.parent.iterdir() if ".tmp" in p.name]
            self.assertEqual(leftovers, [])
            self.assertEqual((target.stat().st_mode & 0o777), 0o644)

    def test_directory_target_fails_cleanly(self):
        with temp_dir() as tmp:
            target = tmp / "adir"
            target.mkdir()
            with self.assertRaises(IoError):
                atomic_write_bytes(str(target), b"x")
            self.assertEqual(list(target.iterdir()), [])

    def test_failed_replace_preserves_old_output_and_cleans_temp(self):
        with temp_dir() as tmp:
            target = tmp / "out.json"
            target.write_text("OLD", encoding="utf-8")
            with mock.patch("tw_hierarchy.io_utils.os.replace", side_effect=OSError("simulated disk error")):
                with self.assertRaises(IoError):
                    atomic_write_text(str(target), "NEW")
            self.assertEqual(target.read_text(encoding="utf-8"), "OLD")
            self.assertEqual([p.name for p in tmp.iterdir()], ["out.json"])

    def test_parent_is_a_file_fails_without_touching_it(self):
        with temp_dir() as tmp:
            blocker = tmp / "notadir"
            blocker.write_text("KEEP", encoding="utf-8")
            target = tmp / "notadir" / "out.json"
            with self.assertRaises(IoError):
                atomic_write_text(str(target), "NEW")
            self.assertEqual(blocker.read_text(encoding="utf-8"), "KEEP")

    def test_read_json_file_errors(self):
        with temp_dir() as tmp:
            bad = tmp / "bad.json"
            bad.write_bytes(b"\xff")
            with self.assertRaises(IoError):
                read_json_file(str(bad), "thing")
            with self.assertRaises(IoError):
                read_json_file(str(tmp / "none.json"), "thing")
            with self.assertRaises(IoError):
                read_json_file(str(bad), "thing")


class CliBuildAndExportTests(unittest.TestCase):
    def test_cli_build_is_deterministic_atomic_and_verifiable(self):
        """
        @verifies TW-LLR-064
        """
        with temp_dir() as tmp:
            out_a = tmp / "a" / "extended.json"
            out_b = tmp / "b" / "extended.json"
            overlay = tmp / "a" / "overlay.json"
            base_args = [
                "--top", str(TOP), "--high", str(HIGH), "--base-model", str(BASE), "--links", str(LINKS),
            ]
            p1 = run_cli("build", *base_args, "--out", str(out_a), "--overlay-out", str(overlay))
            self.assertEqual(p1.returncode, 0, p1.stderr)
            self.assertIn("BUILT", p1.stdout)
            self.assertIn("top=4 high=8 low=12 total=24", p1.stdout)
            self.assertIn("valid=25", p1.stdout)
            self.assertIn("GAP SSY-HLR-008", p1.stdout)
            self.assertIn("OVERLAY", p1.stdout)
            p2 = run_cli("build", *base_args, "--out", str(out_b))
            self.assertEqual(p2.returncode, 0, p2.stderr)
            self.assertEqual(out_a.read_bytes(), out_b.read_bytes())
            # Replacing a previous artifact is atomic and valid.
            out_a.write_text("OLD", encoding="utf-8")
            p3 = run_cli("build", *base_args, "--out", str(out_a))
            self.assertEqual(p3.returncode, 0, p3.stderr)
            self.assertEqual(out_a.read_bytes(), out_b.read_bytes())
            v = run_cli("verify", "--model", str(out_a), "--base-model", str(BASE))
            self.assertEqual(v.returncode, 0, v.stderr + v.stdout)
            self.assertIn("VALID", v.stdout)
            self.assertEqual(json.loads(overlay.read_text(encoding="utf-8")), json.loads(out_a.read_text(encoding="utf-8"))["hierarchy"])
            self.assertEqual([p.name for p in tmp.iterdir() if p.name.endswith(".tmp")], [])

    def test_cli_build_failure_preserves_existing_output_and_overlay(self):
        """
        @verifies TW-LLR-064
        """
        with temp_dir() as tmp:
            out = tmp / "extended.json"
            overlay = tmp / "overlay.json"
            out.write_text("OLD-GOOD", encoding="utf-8")
            overlay.write_text("OLD-OVERLAY", encoding="utf-8")
            bad_links = tmp / "bad.csv"
            bad_links.write_bytes(b"\xff\xfe not utf8")
            proc = run_cli("build", "--top", str(TOP), "--high", str(HIGH), "--base-model", str(BASE),
                           "--links", str(bad_links), "--out", str(out), "--overlay-out", str(overlay))
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(out.read_text(encoding="utf-8"), "OLD-GOOD")
            self.assertEqual(overlay.read_text(encoding="utf-8"), "OLD-OVERLAY")
            self.assertIn("no output was written", proc.stderr)
            self.assertEqual([p.name for p in tmp.iterdir() if p.name.endswith(".tmp")], [])

    def test_cli_build_output_path_is_directory_fails(self):
        with temp_dir() as tmp:
            proc = run_cli("build", "--top", str(TOP), "--high", str(HIGH), "--base-model", str(BASE),
                           "--links", str(LINKS), "--out", str(tmp))
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(list(tmp.iterdir()), [])

    def test_cli_export_csv_links(self):
        with temp_dir() as tmp:
            out = tmp / "links.csv"
            proc = run_cli("export-csv", "--model", str(EXT), "--out", str(out))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("EXPORTED", proc.stdout)
            self.assertIn("rows=25", proc.stdout)
            data = out.read_bytes()
            self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
            self.assertTrue(data.endswith(b"\r\n"))
            text = data.decode("utf-8-sig")
            rows = list(csv.reader(io.StringIO(text, newline="")))
            self.assertEqual(len(rows), 26)
            header = rows[0]
            self.assertEqual(header[:3], ["Link ID", "Upstream ID", "Upstream Level"])
            by_id = {row[0]: dict(zip(header, row)) for row in rows[1:]}
            rev = by_id["link-0009"]
            self.assertEqual(rev["Upstream ID"], "SSY-TOP-004")
            self.assertEqual(rev["Downstream ID"], "SSY-HLR-005")
            self.assertEqual(rev["Raw Direction"], "reversed")
            self.assertEqual(rev["Raw Source ID"], "SSY-HLR-005")
            self.assertEqual(rev["Relation"], "derives")
            self.assertEqual(rev["Relation Label"], "派生分解")
            self.assertEqual(by_id["link-0001"]["CSV Link ID"], "LNK-0001")
            # Refuses to export a model that fails verification.
            bad = tmp / "bad.json"
            m = read_model(); m["hierarchy"]["stats"]["links"] = 0
            bad.write_text(dump_json(m), encoding="utf-8")
            proc = run_cli("export-csv", "--model", str(bad), "--out", str(tmp / "x.csv"))
            self.assertEqual(proc.returncode, 1)
            self.assertFalse((tmp / "x.csv").exists())


if __name__ == "__main__":
    unittest.main()
