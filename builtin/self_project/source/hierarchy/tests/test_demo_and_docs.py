from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

from _support import (
    BASE, BASE_SHA256, EXPECTED, EXT, HIGH, LINKS, OVERLAY, ROOT, TOP, read_model, run_cli, temp_dir,
)
from tw_hierarchy.related import related_code, related_requirement


class DemoArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
        cls.m = read_model()
        cls.h = cls.m["hierarchy"]

    def test_expected_file_is_synthetic_and_points_to_ui_source(self):
        """
        @verifies TW-LLR-061
        """
        e = self.expected
        self.assertTrue(e["synthetic"])
        self.assertEqual(e["schemaVersion"], "traceweave.hierarchy-expected/v1")
        self.assertEqual(e["uiDataSource"], "hierarchy/build/demo/trace-model.extended.json")
        self.assertEqual(e["overlayDataSource"], "hierarchy/build/demo/hierarchy-demo.json")
        self.assertIn("SYNTHETIC DEMO", e["disclaimer"])
        self.assertIn("不是真实适航需求", e["disclaimer"])
        self.assertIn("符合性或认证证据", e["disclaimer"])
        self.assertTrue(any("合成演示" in note or "未标注" in note or "缺口" in note for note in e["examples"]["notes"]))

    def test_expected_hashes_and_sizes_match_actual_files(self):
        import hashlib

        def sha(path):
            return hashlib.sha256(Path(path).read_bytes()).hexdigest()

        out = self.expected["output"]
        self.assertEqual(out["bytes"], EXT.stat().st_size)
        self.assertEqual(out["sha256"], sha(EXT))
        self.assertEqual(out["overlayBytes"], OVERLAY.stat().st_size)
        self.assertEqual(out["overlaySha256"], sha(OVERLAY))
        self.assertEqual(self.expected["baseModel"]["sha256"], BASE_SHA256)
        self.assertEqual(sha(BASE), BASE_SHA256)
        for key, member in (("top", TOP), ("high", HIGH), ("links", LINKS)):
            self.assertEqual(self.expected["inputs"][key]["sha256"], sha(member), key)
        self.assertEqual(self.expected["inputs"]["llrSnapshot"]["sha256"],
                         "d35269af685fce1cca621961abe9a93038356a34fd22467949d940bea75fe990")
        self.assertEqual(sha(ROOT / "examples/air-data-monitor/requirements/LLR_Snapshot.doors.csv"),
                         "d35269af685fce1cca621961abe9a93038356a34fd22467949d940bea75fe990")
        # The overlay is exactly the embedded hierarchy object.
        self.assertEqual(json.loads(OVERLAY.read_text(encoding="utf-8")), self.h)
        self.assertEqual(json.loads(EXT.read_text(encoding="utf-8"))["hierarchy"], self.h)

    def test_expected_requirements_links_counts_and_gaps_match_model(self):
        e = self.expected
        self.assertEqual(e["levels"], self.h["levels"])
        self.assertEqual(e["counts"], self.h["stats"])
        self.assertEqual(e["traceGaps"], self.h["traceGaps"])
        self.assertEqual(
            e["requirements"],
            [{"id": r["id"], "level": r["level"], "title": r["title"]} for r in self.h["requirements"]],
        )
        self.assertEqual(len(e["requirements"]), 24)
        self.assertEqual(
            e["links"],
            [{"id": l["id"], "upstreamId": l["upstreamId"], "downstreamId": l["downstreamId"],
              "relation": l["relation"], "rawDirection": l["rawDirection"], "sourceRow": l["sourceRow"]}
             for l in self.h["links"]],
        )
        self.assertEqual(len(e["links"]), 25)
        self.assertEqual(e["basePreserved"]["stats"], self.m["stats"])
        self.assertEqual(e["basePreserved"]["gaps"], ["SSY-LLR-008", "SSY-LLR-009"])
        self.assertEqual(e["basePreserved"]["orphans"], ["SSY-LLR-099"])
        self.assertEqual(e["examples"]["reversedExports"], [
            {"sourceRow": 10, "rawSourceId": "SSY-HLR-005", "rawTargetId": "SSY-TOP-004",
             "normalizedUpstreamId": "SSY-TOP-004", "normalizedDownstreamId": "SSY-HLR-005",
             "relation": "derives"},
            {"sourceRow": 23, "rawSourceId": "SSY-LLR-012", "rawTargetId": "SSY-HLR-005",
             "normalizedUpstreamId": "SSY-HLR-005", "normalizedDownstreamId": "SSY-LLR-012",
             "relation": "refines"},
        ])

    def test_expected_examples_multi_parent_maps(self):
        ex = self.expected["examples"]
        self.assertEqual(
            {item["id"]: item["upstreamIds"] for item in ex["multiParentHighLevel"]},
            {"SSY-HLR-005": ["SSY-TOP-003", "SSY-TOP-004"], "SSY-HLR-007": ["SSY-TOP-002", "SSY-TOP-003"]},
        )
        self.assertEqual(
            {item["id"]: item["upstreamIds"] for item in ex["multiParentLowLevel"]},
            {"SSY-LLR-010": ["SSY-HLR-006", "SSY-HLR-007"],
             "SSY-LLR-011": ["SSY-HLR-003", "SSY-HLR-007"],
             "SSY-LLR-012": ["SSY-HLR-004", "SSY-HLR-005"]},
        )

    def test_expected_query_examples_recompute_exactly(self):
        queries = self.expected["examples"]["queries"]
        self.assertEqual(set(queries), {
            "requirement:SSY-TOP-001", "requirement:SSY-HLR-005", "requirement:SSY-HLR-008",
            "requirement:SSY-LLR-012", "code:src/adm_alert.c#adm_alert_update",
            "code:src/adm_alert.c:91", "code:src/adm_health.c#adm_fault_count_clear",
            "code:tests/test_adm.c#test_alert_level",
        })
        for key, example in queries.items():
            with self.subTest(key=key):
                if key.startswith("requirement:"):
                    rid = key.split(":", 1)[1]
                    actual = related_requirement(self.m, rid)
                    self.assertEqual(example["status"], actual["status"])
                    self.assertEqual(example["ancestors"], [
                        {"id": a["id"], "level": a["level"], "distance": a["distance"],
                         "pathIds": a["pathIds"], "pathCount": a["pathCount"]} for a in actual["ancestors"]
                    ])
                    self.assertEqual(example["descendants"], [
                        {"id": d["id"], "level": d["level"], "distance": d["distance"]}
                        for d in actual["descendants"]
                    ])
                    self.assertEqual(example["codeLocationUids"], [l["uid"] for l in actual["codeLocations"]])
                    self.assertEqual(example["tracedPaths"], [
                        {"requirementIds": p["requirementIds"], "linkIds": p["linkIds"],
                         "codeLocationUids": p["codeLocationUids"]} for p in actual["tracedPaths"]
                    ])
                    self.assertEqual(example["counts"], actual["counts"])
                else:
                    spec = key.split(":", 1)[1]
                    file, anchor = spec.split("#", 1) if "#" in spec else spec.rsplit(":", 1)
                    if "#" in spec:
                        actual = related_code(self.m, file, symbol=anchor)
                    else:
                        actual = related_code(self.m, file, line=int(anchor))
                    self.assertEqual(example["status"], actual["status"])
                    self.assertEqual(example["codeLocationUids"], [l["uid"] for l in actual["codeLocations"]])
                    self.assertEqual(example["ancestors"], [
                        {"id": a["id"], "level": a["level"], "distance": a["distance"], "matched": a["matched"]}
                        for a in actual["ancestors"]
                    ])
                    self.assertEqual(example["tracedPaths"], [
                        {"requirementIds": p["requirementIds"], "linkIds": p["linkIds"],
                         "codeLocationUids": p["codeLocationUids"]} for p in actual["tracedPaths"]
                    ])
                    self.assertEqual(example["unresolvedAnnotations"], actual["unresolvedAnnotations"])
                    self.assertEqual(example["counts"], actual["counts"])
        self.assertEqual(queries["code:src/adm_health.c#adm_fault_count_clear"]["status"], "unresolved-only")
        self.assertEqual(queries["code:tests/test_adm.c#test_alert_level"]["status"], "no-annotation")
        self.assertEqual(queries["code:src/adm_alert.c#adm_alert_update"]["codeLocationUids"], ["loc-0003", "loc-0004"])
        self.assertEqual(queries["requirement:SSY-HLR-008"]["counts"],
                         {"ancestors": 1, "descendants": 0, "codeLocations": 0, "tracedPaths": 1,
                          "unresolvedAnnotations": 0})

    def test_demo_carries_synthetic_disclaimers_in_every_top_and_hlr_text(self):
        """
        @verifies TW-LLR-061
        """
        top_hlr = [r for r in self.h["requirements"] if r["level"] in ("TOP", "HLR")]
        self.assertEqual(len(top_hlr), 12)
        for r in top_hlr:
            self.assertIn("合成演示", r["text"], r["id"])
            self.assertEqual(r["source"]["status"], "Synthetic-Demo")
        self.assertEqual(self.m["demo"], True)
        self.assertIn("合成演示", self.m["project"]["name"])
        self.assertIn("非真实", self.m["project"]["description"])
        self.assertIn("认证证据", self.expected["disclaimer"])
        # HLR bodies were specifically updated with a non-approval statement.
        for i in range(1, 9):
            self.assertIn("非真实适航需求", self.h["requirements"][4 + i - 1]["text"])

    def test_top_hlr_snapshots_pass_the_frozen_doors_validator(self):
        validator = ROOT / "doors" / "validate_doors_csv.py"
        self.assertTrue(validator.exists())
        for path, rows in ((TOP, 4), (HIGH, 8)):
            proc = subprocess.run([sys.executable, str(validator), str(path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("VALID", proc.stdout)
            self.assertIn(f"rows={rows}", proc.stdout)
            self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"))
            self.assertTrue(path.read_bytes().endswith(b"\r\n"))

    def test_links_csv_structure_and_synthetic_provenance(self):
        data = LINKS.read_bytes()
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertTrue(data.endswith(b"\r\n"))
        text = data.decode("utf-8-sig")
        lines = text.split("\r\n")
        self.assertEqual(lines[-1], "")
        self.assertEqual(len(lines) - 1, 26)
        self.assertEqual(lines[0], "LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,LinkType,Status")
        for i, line in enumerate(lines[1:-1], start=2):
            self.assertTrue(line.startswith('"LNK-'), i)
            self.assertIn('"/SSY_TraceWeave/ADM/TraceLinks"', line)
        self.assertEqual(self.h["sources"]["links"]["sha256"],
                         "d93784121cb02c6521ae30f0ffbc269354fbdeb6f1e970eb1127a1c5a1ee7113")

    def test_committed_build_reproduces_bit_for_bit_from_demo_inputs(self):
        """
        @verifies TW-LLR-064
        """
        with temp_dir() as tmp:
            out = tmp / "rebuilt.json"
            overlay = tmp / "rebuilt-overlay.json"
            proc = run_cli(
                "build",
                "--top", "requirements/TOP_Snapshot.doors.csv",
                "--high", "requirements/HLR_Snapshot.doors.csv",
                "--base-model", "../../engine/build/demo/trace-model.json",
                "--links", "requirements/TRACE_LINKS.doors.csv",
                "--out", str(out), "--overlay-out", str(overlay),
                cwd=ROOT / "examples" / "multi-level-adm",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(out.read_bytes(), EXT.read_bytes())
            self.assertEqual(overlay.read_bytes(), OVERLAY.read_bytes())
        self.assertEqual(EXT.stat().st_size, 177845)


if __name__ == "__main__":
    unittest.main()
