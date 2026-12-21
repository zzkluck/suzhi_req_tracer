"""Stdlib unittest suite for tw-doxygen-bridge.

Run from the repository root:
    python3 -m unittest discover -s bridges/doxygen_xml/tests -v
"""

from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BRIDGE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(BRIDGE_DIR) not in sys.path:
    sys.path.insert(0, str(BRIDGE_DIR))

import tw_doxygen_bridge as bridge  # noqa: E402
from tw_doxygen_bridge import BridgeError, build_model, compare_models, verify_model  # noqa: E402

CLI = BRIDGE_DIR / "traceweave_doxygen_bridge.py"
LAB = REPO_ROOT / "doxygen" / "lab-require"
ADM = REPO_ROOT / "examples" / "air-data-monitor"
ENGINE_DIR = REPO_ROOT / "engine"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def xml_header() -> str:
    return "<?xml version='1.0' encoding='UTF-8'?>\n"


def requirement_compound_xml(internal: str, name: str, line: int) -> str:
    return (
        xml_header()
        + f'<doxygen version="1.18.0"><compounddef id="{internal}" kind="requirement">'
        + f"<compoundname>{name}</compoundname><title>({name} title)</title>"
        + f"<detaileddescription><para>Doxygen normalized {name}.</para></detaileddescription>"
        + f'<location file="generated/requirements.dox" line="{line}"/></compounddef></doxygen>\n'
    )


def member_xml(members: str) -> str:
    return (
        xml_header()
        + '<doxygen version="1.18.0"><compounddef id="demo_8c" kind="file" language="C++">'
        + "<compoundname>demo.c</compoundname><sectiondef kind=\"func\">"
        + members
        + "</sectiondef></compounddef></doxygen>\n"
    )


def member_xml_one(refid: str, name: str, line: int, relations: str = "", end: int | None = None) -> str:
    bodyend = line + 5 if end is None else end
    return (
        f'<memberdef kind="function" id="{refid}"><type>int</type>'
        f"<definition>int {name}</definition><argsstring>(int x)</argsstring><name>{name}</name>"
        + relations
        + f'<location file="src/demo.c" line="{line}" column="1" bodyfile="src/demo.c" bodystart="{line}" bodyend="{bodyend}"/>'
        + "</memberdef>"
    )


def satisfies(refid: str, text: str = "") -> str:
    return f"<satisfies><requirement refid=\"{refid}\">{text}</requirement></satisfies>"


def verifies(refid: str, text: str = "") -> str:
    return f"<verifies><requirement refid=\"{refid}\">{text}</requirement></verifies>"


def requirements_aggregate(entries: str) -> str:
    return (
        xml_header()
        + '<doxygen version="1.18.0"><compounddef id="requirements" kind="requirements">'
        + "<compoundname>requirements</compoundname><requirementslist>"
        + entries
        + "</requirementslist></compounddef></doxygen>\n"
    )


def aggregate_entry(refid: str, title: str, line: int, children: str = "") -> str:
    return (
        f'<requirement refid="{refid}"><title>{title}</title>'
        f'<location file="generated/requirements.dox" line="{line}"/>{children}</requirement>'
    )


def satisfiedby(refid: str, name: str) -> str:
    return f'<satisfiedby refid="{refid}">{name}</satisfiedby>'


def snapshot_text(rows: list[tuple[str, str, str]]) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(bridge.SNAPSHOT_HEADER)
    for idx, (rid, title, body) in enumerate(rows, start=1):
        writer.writerow([rid, title, body, "DemoModule", "1.0", str(idx), str(1000 + idx), "Approved", "2026-12-01 09:00:00"])
    return out.getvalue()


class MiniFixture:
    """Builds a minimal but real-shaped Doxygen 1.18 XML directory in tmp."""

    def __init__(self, base: Path):
        self.base = base
        self.xml_dir = base / "xml"
        self.xml_dir.mkdir(parents=True, exist_ok=True)
        self.snapshot = base / "snapshot.doors.csv"
        self.code_root = base / "srcroot"
        (self.code_root / "src").mkdir(parents=True, exist_ok=True)
        (self.code_root / "src" / "demo.c").write_text("int demo(void) { return 0; }\n", encoding="utf-8")

    def write_xml(self, name: str, text: str) -> None:
        (self.xml_dir / name).write_text(text, encoding="utf-8")

    def write_snapshot(self, rows: list[tuple[str, str, str]]) -> None:
        self.snapshot.write_text(snapshot_text(rows), encoding="utf-8")


def default_mini(base: Path) -> MiniFixture:
    fx = MiniFixture(base)
    fx.write_snapshot([
        ("REQ-1", "Controlled title one", "Controlled text one @satisfies REQ-9 prose."),
        ("REQ-2", "Controlled title two", "Controlled text two."),
        ("REQ-3", "Controlled gap three", "No code anchor."),
    ])
    fx.write_xml("requirements.xml", requirements_aggregate(
        aggregate_entry("REQ-1", "(one)", 3, satisfiedby("demo_8c_1alpha", "alpha") + satisfiedby("demo_8c_1beta", "beta"))
        + aggregate_entry("REQ-2", "(two)", 7, satisfiedby("demo_8c_1beta", "beta"))
        + aggregate_entry("REQ-3", "(three)", 11)
    ))
    fx.write_xml("requirement__r_e_q-_1.xml", requirement_compound_xml("requirement__r_e_q-_1", "REQ-1", 3))
    fx.write_xml("requirement__r_e_q-_2.xml", requirement_compound_xml("requirement__r_e_q-_2", "REQ-2", 7))
    fx.write_xml("requirement__r_e_q-_3.xml", requirement_compound_xml("requirement__r_e_q-_3", "REQ-3", 11))
    members = (
        member_xml_one("demo_8c_1alpha", "alpha", 20, satisfies("requirement__r_e_q-_1"))
        + member_xml_one("demo_8c_1beta", "beta", 30, satisfies("requirement__r_e_q-_1") + satisfies("requirement__r_e_q-_2"))
    )
    fx.write_xml("demo_8c.xml", member_xml(members))
    fx.write_xml("index.xml", xml_header() + '<doxygenindex version="1.18.0"><compound refid="requirements" kind="requirements"><name>requirements</name></compound></doxygenindex>\n')
    return fx


class LabArchiveTests(unittest.TestCase):
    def test_lab_real_archived_xml_builds_exact_five_requirement_model(self):
        model = build_model(
            LAB / "doors_snapshot.doors.csv", LAB / "out" / "xml", code_root=LAB,
            snapshot_label="doors_snapshot.doors.csv", generated_at="2026-12-17T04:00:00Z",
        )
        self.assertEqual(verify_model(model), [])
        self.assertEqual(model["schemaVersion"], "traceweave/v1")
        self.assertEqual(model["profile"], "traceweave/v1+doxygen-native-xml")
        self.assertEqual(model["stats"], {
            "requirements": 5, "covered": 1, "gaps": 4, "coveragePct": 20.0,
            "validLocations": 1, "orphanReferences": 0, "totalAnnotations": 1, "issues": 0,
        })
        self.assertEqual([r["id"] for r in model["requirements"]], ["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003", "SSY-LLR-004", "SSY-LLR-005"])
        self.assertEqual([g["requirementId"] for g in model["gaps"]], ["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-004", "SSY-LLR-005"])
        self.assertEqual(model["issues"], [])
        self.assertEqual(len(model["codeLocations"]), 1)
        loc = model["codeLocations"][0]
        self.assertEqual(loc["uid"], "loc-0001")
        self.assertEqual(loc["requirementId"], "SSY-LLR-003")
        self.assertEqual(loc["symbol"], "fuel_monitor_update")
        self.assertEqual(loc["signature"], "int fuel_monitor_update(int fuel_quantity)")
        self.assertEqual(loc["file"], "src/fuel_monitor.c")
        self.assertEqual(loc["anchorLine"], 5)
        self.assertEqual(loc["endLine"], 10)
        self.assertEqual(loc["tag"], "doxygen:satisfies")
        self.assertEqual(loc["rawValue"], "SSY-LLR-003")
        self.assertIsNone(loc["tagLine"])
        self.assertIsNone(loc["commentStartLine"])
        self.assertIsNone(loc["commentEndLine"])
        self.assertEqual(loc["status"], "linked")
        self.assertIn('satisfiedby refid="fuel__monitor_8c_1acbe21e5d42f1c060642e2afb94b0102a"', loc["evidence"])
        self.assertTrue(loc["doxygen"]["inRequirementsXml"])
        self.assertTrue(loc["doxygen"]["inMemberXml"])
        self.assertEqual(loc["doxygen"]["requirementRefid"], "requirement__s_s_y-_l_l_r-003")
        # Controlled text/title and source metadata come from DOORS CSV, not Doxygen.
        req5 = next(r for r in model["requirements"] if r["id"] == "SSY-LLR-005")
        self.assertEqual(req5["title"], 'Fuel & valve "check" (@satisfies SSY-LLR-999) */ <script>alert(1)</script>')
        self.assertIn("If @requirement SSY-LLR-666 or \\satisfies SSY-LLR-999 appears in exported prose", req5["text"])
        self.assertEqual(req5["source"]["kind"], "doors")
        self.assertEqual(req5["source"]["module"], "Fuel Management")
        self.assertEqual(req5["source"]["row"], 4)
        self.assertEqual(model["sources"]["doorsSnapshots"][0]["sha256"], sha256_bytes((LAB / "doors_snapshot.doors.csv").read_bytes()))
        self.assertEqual(model["doxygen"]["doxygenVersion"], "1.18.0")
        self.assertEqual(model["doxygen"]["extractorMode"], "doxygen-native-xml")
        self.assertEqual(len(model["sources"]["doxygenXml"]), 12)
        self.assertEqual(model["sources"]["doxygenXml"], sorted(model["sources"]["doxygenXml"], key=lambda x: x["file"]))
        self.assertEqual(model["sources"]["codeFiles"][0]["sha256"], sha256_bytes((LAB / "src" / "fuel_monitor.c").read_bytes()))
        # Internal Doxygen compound refids never leak into requirement ids.
        self.assertFalse(any(r["id"].startswith("requirement__") for r in model["requirements"]))
        self.assertEqual([e["requirementId"] for e in model["doxygen"]["edges"]], ["SSY-LLR-003"])

    def test_lab_engine_verify_only_rejects_unknown_line_fields(self):
        engine_pkg = ENGINE_DIR / "traceweave_engine"
        if not engine_pkg.is_dir():
            self.skipTest("engine package not present in this checkout")
        model = build_model(
            LAB / "doors_snapshot.doors.csv", LAB / "out" / "xml", code_root=LAB,
            snapshot_label="doors_snapshot.doors.csv", generated_at="2026-12-17T04:00:00Z",
        )
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "lab.json"
            path.write_text(bridge.dump_json_text(model), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-m", "traceweave_engine", "verify", "--model", str(path)],
                cwd=REPO_ROOT, env={**os.environ, "PYTHONPATH": str(ENGINE_DIR)},
                text=True, capture_output=True,
            )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        # The only unadapted issues are the four deliberately-null/normalized
        # fields on the single fuel_monitor_update location.  No stats, hash,
        # gap, orphan or issue inconsistency is reported.
        self.assertEqual(proc.stderr.count("ERROR:"), 4, proc.stderr)
        self.assertIn("codeLocations[0].tag: expected one of", proc.stderr)
        self.assertIn("codeLocations[0].commentStartLine: expected a positive 1-based integer", proc.stderr)
        self.assertIn("codeLocations[0].commentEndLine: expected a positive 1-based integer", proc.stderr)
        self.assertIn("codeLocations[0].tagLine: expected a positive 1-based integer", proc.stderr)
        self.assertNotIn("stats", proc.stderr)
        self.assertNotIn("gaps", proc.stderr)
        self.assertNotIn("sha256", proc.stderr)


class BuildSemanticsTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.fx = default_mini(self.tmp)

    def tearDown(self):
        self._td.cleanup()

    def build(self, **kw):
        return build_model(self.fx.snapshot, self.fx.xml_dir, code_root=self.fx.code_root,
                           snapshot_label="snapshot.doors.csv", generated_at="2026-12-17T04:00:00Z", **kw)

    def test_aggregate_id_mapping_satisfiedby_multi_member_gaps_and_sorting(self):
        model = self.build()
        self.assertEqual(verify_model(model), [])
        self.assertEqual([r["id"] for r in model["requirements"]], ["REQ-1", "REQ-2", "REQ-3"])
        # Internal derived requirement refids in member XML are mapped through
        # the compoundname/aggregate; they are not emitted as business IDs.
        self.assertEqual(model["stats"], {
            "requirements": 3, "covered": 2, "gaps": 1, "coveragePct": 66.7,
            "validLocations": 3, "orphanReferences": 0, "totalAnnotations": 3, "issues": 0,
        })
        self.assertEqual([g["requirementId"] for g in model["gaps"]], ["REQ-3"])
        self.assertEqual([(l["requirementId"], l["symbol"], l["anchorLine"], l["endLine"], l["status"]) for l in model["codeLocations"]],
                         [("REQ-1", "alpha", 20, 25, "linked"), ("REQ-1", "beta", 30, 35, "linked"), ("REQ-2", "beta", 30, 35, "linked")])
        self.assertEqual([l["uid"] for l in model["codeLocations"]], ["loc-0001", "loc-0002", "loc-0003"])
        for loc in model["codeLocations"]:
            self.assertIn(loc["requirementId"], {"REQ-1", "REQ-2"})
            self.assertEqual(loc["tag"], "doxygen:satisfies")
            self.assertIsNone(loc["tagLine"])
            self.assertTrue(loc["doxygen"]["inRequirementsXml"])
            self.assertTrue(loc["doxygen"]["inMemberXml"])
            self.assertTrue(loc["doxygen"]["requirementRefid"].startswith("requirement__"))
        req1 = model["requirements"][0]
        self.assertEqual(req1["title"], "Controlled title one")
        self.assertTrue(req1["text"].startswith("Controlled text one @satisfies REQ-9"))
        # Doxygen's normalized title is kept separately, never used to replace controlled text.
        cat1 = next(c for c in model["doxygen"]["requirementCatalog"] if c["id"] == "REQ-1")
        self.assertEqual(cat1["doxygenTitle"], "(REQ-1 title)")
        self.assertNotEqual(cat1["doxygenTitle"], req1["title"])
        self.assertEqual(cat1["requirementsXmlRefid"], "REQ-1")
        self.assertEqual(cat1["compoundRefid"], "requirement__r_e_q-_1")
        # multi-member: two distinct symbols satisfy REQ-1 and beta also satisfies REQ-2.
        per_req = {}
        for loc in model["codeLocations"]:
            per_req.setdefault(loc["requirementId"], []).append(loc["symbol"])
        self.assertEqual(per_req, {"REQ-1": ["alpha", "beta"], "REQ-2": ["beta"]})

    def test_unknown_requirement_is_orphan_with_raw_refid_and_warning_log(self):
        self.fx.write_xml("requirements.xml", requirements_aggregate(
            aggregate_entry("REQ-1", "", 3, satisfiedby("demo_8c_1alpha", "alpha"))
            + aggregate_entry("REQ-2", "", 7, satisfiedby("demo_8c_1beta", "beta"))
            + aggregate_entry("REQ-3", "", 11)
        ))
        self.fx.write_xml("demo_8c.xml", member_xml(
            member_xml_one("demo_8c_1alpha", "alpha", 20, satisfies("requirement__r_e_q-_1") + satisfies("requirement__r_e_q-_9", ", REQ-9"))
            + member_xml_one("demo_8c_1beta", "beta", 30, satisfies("requirement__r_e_q-_2"))
        ))
        log = self.tmp / "warnings.log"
        log.write_text("src/demo.c:22: warning: Reference to unknown requirement 'REQ-9' found\n", encoding="utf-8")
        model = self.build(warning_log=str(log))
        self.assertEqual(verify_model(model), [])
        self.assertEqual(model["stats"]["orphanReferences"], 1)
        self.assertEqual(model["stats"]["validLocations"], 2)
        self.assertEqual(model["stats"]["totalAnnotations"], 3)
        self.assertEqual(model["stats"]["covered"], 2)
        self.assertEqual(model["stats"]["gaps"], 1)
        self.assertEqual(model["stats"]["issues"], 1)
        orphan_loc = next(l for l in model["codeLocations"] if l["status"] == "orphan")
        self.assertEqual(orphan_loc["requirementId"], "requirement__r_e_q-_9")
        self.assertNotIn("REQ-9", [r["id"] for r in model["requirements"]])
        self.assertEqual(orphan_loc["symbol"], "alpha")
        self.assertIsNone(orphan_loc["tagLine"])
        self.assertTrue(orphan_loc["doxygen"]["unresolvedRequirementRefid"])
        self.assertEqual(model["orphans"], [{
            "requirementId": "requirement__r_e_q-_9", "file": "src/demo.c", "line": None,
            "symbol": "alpha", "uid": orphan_loc["uid"], "evidence": orphan_loc["evidence"],
        }])
        self.assertEqual(model["issues"][0]["code"], "ORPHAN_REFERENCE")
        self.assertIsNone(model["issues"][0]["line"])
        self.assertEqual(model["issues"][0]["requirementId"], "requirement__r_e_q-_9")
        self.assertEqual(model["doxygen"]["unresolvedRequirementWarnings"], ["REQ-9"])
        self.assertEqual(model["doxygen"]["warningLog"]["warningLines"], 1)
        self.assertEqual(model["doxygen"]["unresolvedMemberReferences"][0]["rawRequirementRefid"], "requirement__r_e_q-_9")
        self.assertEqual(model["doxygen"]["unresolvedMemberReferences"][0]["description"], ", REQ-9")

    def test_requirement_absent_from_catalog_is_gap_with_warning_and_catalog_only_is_orphan(self):
        fx = MiniFixture(self.tmp / "missing")
        fx.write_snapshot([("REQ-1", "one", "text"), ("REQ-4", "four", "missing declaration")])
        fx.write_xml("requirements.xml", requirements_aggregate(
            aggregate_entry("REQ-1", "", 3, satisfiedby("demo_8c_1alpha", "alpha"))
            + aggregate_entry("REQ-9", "", 7, satisfiedby("demo_8c_1alpha", "alpha"))  # in catalog, not in snapshot
        ))
        fx.write_xml("requirement__r_e_q-_1.xml", requirement_compound_xml("requirement__r_e_q-_1", "REQ-1", 3))
        fx.write_xml("requirement__r_e_q-_9.xml", requirement_compound_xml("requirement__r_e_q-_9", "REQ-9", 7))
        fx.write_xml("demo_8c.xml", member_xml(
            member_xml_one("demo_8c_1alpha", "alpha", 20, satisfies("requirement__r_e_q-_1") + satisfies("requirement__r_e_q-_9"))
        ))
        model = build_model(fx.snapshot, fx.xml_dir, code_root=fx.code_root, snapshot_label="snapshot.doors.csv",
                            generated_at="2026-12-17T04:00:00Z")
        self.assertEqual(verify_model(model), [])
        self.assertEqual([r["id"] for r in model["requirements"]], ["REQ-1", "REQ-4"])
        self.assertEqual([g["requirementId"] for g in model["gaps"]], ["REQ-4"])
        self.assertEqual(model["stats"]["covered"], 1)
        self.assertEqual(model["stats"]["validLocations"], 1)
        self.assertEqual(model["stats"]["orphanReferences"], 1)
        orphan = next(l for l in model["codeLocations"] if l["status"] == "orphan")
        self.assertEqual(orphan["requirementId"], "REQ-9")
        codes = [i["code"] for i in model["issues"]]
        self.assertIn("ORPHAN_REFERENCE", codes)
        self.assertIn("DOXYGEN_REQUIREMENT_NOT_IN_CATALOG", codes)
        self.assertIn("DOXYGEN_CATALOG_REQUIREMENT_NOT_IN_SNAPSHOT", codes)
        self.assertEqual(len(model["issues"]), 3)
        self.assertEqual([i["id"] for i in model["issues"]], ["ISSUE-0001", "ISSUE-0002", "ISSUE-0003"])

    def test_verifies_is_provenance_not_implementation_coverage(self):
        self.fx.write_xml("requirements.xml", requirements_aggregate(
            aggregate_entry("REQ-1", "", 3, satisfiedby("demo_8c_1alpha", "alpha") + '<verifiedby refid="demo_8c_1beta">beta</verifiedby>')
            + aggregate_entry("REQ-2", "", 7, satisfiedby("demo_8c_1beta", "beta"))
            + aggregate_entry("REQ-3", "", 11)
        ))
        self.fx.write_xml("demo_8c.xml", member_xml(
            member_xml_one("demo_8c_1alpha", "alpha", 20, satisfies("requirement__r_e_q-_1"))
            + member_xml_one("demo_8c_1beta", "beta", 30, satisfies("requirement__r_e_q-_2") + verifies("requirement__r_e_q-_1"))
        ))
        model = self.build()
        self.assertEqual(verify_model(model), [])
        self.assertEqual(model["stats"]["validLocations"], 2)
        self.assertEqual([l["requirementId"] for l in model["codeLocations"] if l["status"] == "linked"], ["REQ-1", "REQ-2"])
        self.assertEqual(len(model["doxygen"]["verificationEdges"]), 1)
        ve = model["doxygen"]["verificationEdges"][0]
        self.assertEqual((ve["requirementId"], ve["symbol"], ve["memberRefid"]), ("REQ-1", "beta", "demo_8c_1beta"))
        self.assertTrue(ve["inRequirementsXml"] and ve["inMemberXml"])
        # verifies does not add a codeLocation for beta -> REQ-1 and does not change coverage counts.
        self.assertEqual([(l["requirementId"], l["symbol"]) for l in model["codeLocations"]], [("REQ-1", "alpha"), ("REQ-2", "beta")])
        self.assertEqual(model["doxygen"]["relations"], {"implementationEdges": 2, "verificationEdges": 1})

    def test_one_side_only_edges_are_unioned_with_asymmetry_warning(self):
        self.fx.write_xml("requirements.xml", requirements_aggregate(
            aggregate_entry("REQ-1", "", 3, satisfiedby("demo_8c_1alpha", "alpha"))
            + aggregate_entry("REQ-2", "", 7)
            + aggregate_entry("REQ-3", "", 11)
        ))
        self.fx.write_xml("demo_8c.xml", member_xml(
            member_xml_one("demo_8c_1alpha", "alpha", 20)  # aggregate-only REQ-1
            + member_xml_one("demo_8c_1beta", "beta", 30, satisfies("requirement__r_e_q-_2"))  # member-only REQ-2
        ))
        model = self.build()
        self.assertEqual(verify_model(model), [])
        self.assertEqual(model["stats"]["validLocations"], 2)
        self.assertEqual(model["stats"]["covered"], 2)
        self.assertEqual([g["requirementId"] for g in model["gaps"]], ["REQ-3"])
        asym = [i for i in model["issues"] if i["code"] == "DOXYGEN_EDGE_ASYMMETRY"]
        self.assertEqual(len(asym), 2)
        flags = [(e["requirementId"], e["inRequirementsXml"], e["inMemberXml"]) for e in model["doxygen"]["edges"]]
        self.assertEqual(flags, [("REQ-1", True, False), ("REQ-2", False, True)])

    def test_deterministic_repeat_bytes_and_sorted_lists(self):
        first = self.build()
        second = self.build()
        self.assertEqual(bridge.dump_json_text(first), bridge.dump_json_text(second))
        self.assertEqual(list(first.keys()), list(second.keys()))
        self.assertEqual([r["id"] for r in first["requirements"]], sorted([r["id"] for r in first["requirements"]]))
        self.assertEqual([x["file"] for x in first["sources"]["doxygenXml"]], sorted(x["file"] for x in first["sources"]["doxygenXml"]))
        self.assertEqual([l["uid"] for l in first["codeLocations"]], [f"loc-{i:04d}" for i in range(1, 4)])
        with tempfile.TemporaryDirectory() as td:
            out1 = Path(td) / "a.json"
            out2 = Path(td) / "b.json"
            for out in (out1, out2):
                proc = subprocess.run([sys.executable, str(CLI), "build", "--snapshot", str(self.fx.snapshot),
                                       "--doxygen-xml", str(self.fx.xml_dir), "--code-root", str(self.fx.code_root),
                                       "--snapshot-label", "snapshot.doors.csv", "--generated-at", "2026-12-17T04:00:00Z",
                                       "--out", str(out)], text=True, capture_output=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(out1.read_bytes(), out2.read_bytes())
            self.assertEqual(sha256_bytes(out1.read_bytes()), sha256_bytes(bridge.dump_json_text(first).encode("utf-8")))

    def test_requirement_without_code_root_has_null_source_digest_not_a_fake_hash(self):
        model = build_model(self.fx.snapshot, self.fx.xml_dir, snapshot_label="snapshot.doors.csv",
                            generated_at="2026-12-17T04:00:00Z")
        self.assertEqual(verify_model(model), [])
        self.assertIsNone(model["sources"]["codeFiles"][0]["sha256"])
        self.assertEqual(model["sources"]["codeFiles"][0]["digestState"], "unavailable-doxygen-xml-only")
        self.assertIn("DOXYGEN_CODE_HASH_UNAVAILABLE", [i["code"] for i in model["issues"]])


class SafetyAndErrorTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.fx = default_mini(self.tmp)
        self.out = self.tmp / "model.json"
        self.out.write_text("PREVIOUS-GOOD-OUTPUT\n", encoding="utf-8")

    def tearDown(self):
        self._td.cleanup()

    def run_cli(self, *extra: str, out: Path | None = None) -> subprocess.CompletedProcess:
        cmd = [sys.executable, str(CLI)]
        if extra:
            cmd.extend(extra)
        else:
            cmd.extend(["build", "--snapshot", str(self.fx.snapshot), "--doxygen-xml", str(self.fx.xml_dir),
                        "--out", str(out or self.out), "--snapshot-label", "snapshot.doors.csv",
                        "--generated-at", "2026-12-17T04:00:00Z"])
        return subprocess.run(cmd, text=True, capture_output=True)

    def assert_error_keeps_old_output(self, code: str, *, use_cli: bool = True):
        with self.assertRaises(BridgeError) as ctx:
            build_model(self.fx.snapshot, self.fx.xml_dir, snapshot_label="snapshot.doors.csv",
                        generated_at="2026-12-17T04:00:00Z")
        self.assertEqual(ctx.exception.code, code)
        if use_cli:
            proc = self.run_cli()
            self.assertEqual(proc.returncode, 2)
            self.assertIn(code, proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
            self.assertEqual(self.out.read_text(encoding="utf-8"), "PREVIOUS-GOOD-OUTPUT\n")
            self.assertEqual(sorted(p.name for p in self.tmp.iterdir() if p.name.startswith(".model.json")), [])

    def test_malformed_xml_named_error_rc2_no_overwrite(self):
        self.fx.write_xml("demo_8c.xml", member_xml(member_xml_one("demo_8c_1alpha", "alpha", 20))[:-20])
        self.assert_error_keeps_old_output("MALFORMED_XML")

    def test_doctype_external_entity_is_refused_and_not_expanded(self):
        secret = "XXE-CANARY-" + "a" * 16
        payload = (
            '<?xml version="1.0"?>\n'
            '<!DOCTYPE doxygen [<!ENTITY xxe SYSTEM "file:///etc/hosts">]>\n'
            + requirements_aggregate(aggregate_entry("REQ-1", f"(one) &xxe;", 3)).split("\n", 1)[1]
        )
        self.assertIn("&xxe;", self.fx.xml_dir.joinpath("requirements.xml").read_text(encoding="utf-8")) if False else None
        self.fx.write_xml("requirements.xml", payload)
        with self.assertRaises(BridgeError) as ctx:
            build_model(self.fx.snapshot, self.fx.xml_dir, snapshot_label="snapshot.doors.csv")
        self.assertEqual(ctx.exception.code, "XML_DTD_FORBIDDEN")
        self.assertNotIn("localhost", str(ctx.exception))
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("XML_DTD_FORBIDDEN", proc.stderr)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "PREVIOUS-GOOD-OUTPUT\n")
        self.assertNotIn(secret, proc.stderr + proc.stdout)

    def test_bare_entity_declaration_is_also_refused(self):
        text = self.fx.xml_dir.joinpath("demo_8c.xml").read_text(encoding="utf-8")
        self.fx.write_xml("demo_8c.xml", '<!ENTITY x "y">' + text)
        self.assert_error_keeps_old_output("XML_DTD_FORBIDDEN", use_cli=False)

    def test_missing_requirements_xml_is_explicit_and_old_output_kept(self):
        (self.fx.xml_dir / "requirements.xml").unlink()
        self.assert_error_keeps_old_output("MISSING_REQUIREMENTS_XML")

    def test_missing_xml_directory_is_explicit(self):
        with self.assertRaises(BridgeError) as ctx:
            build_model(self.fx.snapshot, self.tmp / "no-such-dir")
        self.assertEqual(ctx.exception.code, "XML_DIR_MISSING")

    def test_missing_version_attribute_is_explicit(self):
        p = self.fx.xml_dir / "demo_8c.xml"
        p.write_text(p.read_text(encoding="utf-8").replace(' version="1.18.0"', ""), encoding="utf-8")
        self.assert_error_keeps_old_output("MISSING_XML_VERSION")

    def test_unsupported_legacy_version_is_explicit(self):
        for name in ("requirements.xml", "demo_8c.xml", "requirement__r_e_q-_1.xml", "requirement__r_e_q-_2.xml", "requirement__r_e_q-_3.xml", "index.xml"):
            p = self.fx.xml_dir / name
            p.write_text(p.read_text(encoding="utf-8").replace('version="1.18.0"', 'version="1.9.8"'), encoding="utf-8")
        self.assert_error_keeps_old_output("UNSUPPORTED_DOXYGEN_VERSION")

    def test_mixed_versions_are_explicit(self):
        p = self.fx.xml_dir / "demo_8c.xml"
        p.write_text(p.read_text(encoding="utf-8").replace('version="1.18.0"', 'version="1.18.1"'), encoding="utf-8")
        self.assert_error_keeps_old_output("MIXED_XML_VERSIONS")

    def test_oversized_xml_is_refused(self):
        p = self.fx.xml_dir / "demo_8c.xml"
        p.write_text(p.read_text(encoding="utf-8") + "<!--" + ("x" * 2000) + "-->\n", encoding="utf-8")
        with self.assertRaises(BridgeError) as ctx:
            build_model(self.fx.snapshot, self.fx.xml_dir, max_xml_bytes=1024)
        self.assertEqual(ctx.exception.code, "XML_TOO_LARGE")

    def test_symlinked_xml_is_refused(self):
        p = self.fx.xml_dir / "demo_8c.xml"
        real = self.tmp / "real.xml"
        p.rename(real)
        p.symlink_to(real)
        with self.assertRaises(BridgeError) as ctx:
            build_model(self.fx.snapshot, self.fx.xml_dir)
        self.assertEqual(ctx.exception.code, "XML_SYMLINK_UNSUPPORTED")

    def test_empty_requirement_name_compound_is_explicit(self):
        p = self.fx.xml_dir / "requirement__r_e_q-_1.xml"
        p.write_text(p.read_text(encoding="utf-8").replace("<compoundname>REQ-1</compoundname>", "<compoundname></compoundname>"), encoding="utf-8")
        self.assert_error_keeps_old_output("REQUIREMENT_COMPOUND_MISSING_NAME")

    def test_satisfiedby_missing_member_is_not_silently_a_gap(self):
        self.fx.write_xml("demo_8c.xml", member_xml(member_xml_one("demo_8c_1alpha", "alpha", 20, satisfies("requirement__r_e_q-_1"))))
        self.assert_error_keeps_old_output("UNRESOLVED_SATISFIEDBY_MEMBER")

    def test_snapshot_bad_header_and_duplicate_id(self):
        bad = self.tmp / "bad.csv"
        bad.write_text("ID,Title\nREQ-1,x\n", encoding="utf-8")
        with self.assertRaises(BridgeError) as ctx:
            build_model(bad, self.fx.xml_dir)
        self.assertEqual(ctx.exception.code, "SNAPSHOT_HEADER")
        dup = self.tmp / "dup.csv"
        dup.write_text(snapshot_text([("REQ-1", "a", "b"), ("req-1", "a", "b")]), encoding="utf-8")
        with self.assertRaises(BridgeError) as ctx:
            build_model(dup, self.fx.xml_dir)
        self.assertEqual(ctx.exception.code, "SNAPSHOT_DUPLICATE_ID")

    def test_invalid_generated_at_rejected(self):
        with self.assertRaises(BridgeError) as ctx:
            build_model(self.fx.snapshot, self.fx.xml_dir, generated_at="not-a-date")
        self.assertEqual(ctx.exception.code, "BAD_GENERATED_AT")


class CompareTests(unittest.TestCase):
    def test_compare_identical_model_and_native_loss_report(self):
        with tempfile.TemporaryDirectory() as td:
            fx = default_mini(Path(td))
            native = build_model(fx.snapshot, fx.xml_dir, code_root=fx.code_root, snapshot_label="snapshot.doors.csv",
                                 generated_at="2026-12-17T04:00:00Z")
            report = compare_models(native, copy.deepcopy(native), native_sha256="a" * 64, direct_sha256="b" * 64)
            self.assertEqual(report["schemaVersion"], "traceweave.doxygen-reconciliation/v1")
            self.assertEqual(report["summary"]["requirementsCompared"], 3)
            self.assertEqual(report["summary"]["mismatchedRequirements"], 0)
            self.assertEqual(report["summary"]["matchedRequirements"], 3)
            self.assertEqual(report["summary"]["nativeValidLocations"], 3)
            self.assertEqual(report["summary"]["directValidLocations"], 3)
            self.assertEqual(report["summary"]["orphanReferencesMatchBySymbolAndFile"], True)
            self.assertTrue(all(r["status"] == "match" and r["warning"] is None for r in report["requirements"]))
            # Simulate a direct scanner that saw a second implementation for REQ-3 (e.g. comma multi-ID native loss).
            direct = copy.deepcopy(native)
            extra = copy.deepcopy(native["codeLocations"][0])
            extra.update({"uid": "loc-0004", "requirementId": "REQ-3", "symbol": "gamma", "status": "linked"})
            direct["codeLocations"].append(extra)
            direct["gaps"] = []
            direct["stats"].update({"covered": 3, "gaps": 0, "coveragePct": 100.0, "validLocations": 4, "totalAnnotations": 4})
            report = compare_models(native, direct)
            self.assertEqual(report["summary"]["nativeFewerThanDirect"], 1)
            self.assertEqual(report["summary"]["mismatchedRequirements"], 1)
            self.assertEqual(report["summary"]["deltaValidLocations"], -1)
            row = next(r for r in report["requirements"] if r["requirementId"] == "REQ-3")
            self.assertEqual(row["classification"], "native_fewer_than_direct")
            self.assertEqual(row["nativeValidLocations"], 0)
            self.assertEqual(row["directValidLocations"], 1)
            self.assertEqual(row["missingInNative"], [{"symbol": "gamma", "file": "src/demo.c"}])
            self.assertIn("Doxygen native reports 0 implementation location(s) for REQ-3 vs 1", row["warning"])
            self.assertEqual(report["missingInNativeSummary"][0]["requirementId"], "REQ-3")

    def test_compare_cli_strict_exit_codes_and_report_written(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            fx = default_mini(tmp)
            native = build_model(fx.snapshot, fx.xml_dir, code_root=fx.code_root, snapshot_label="snapshot.doors.csv",
                                 generated_at="2026-12-17T04:00:00Z")
            native_path = tmp / "native.json"
            native_path.write_text(bridge.dump_json_text(native), encoding="utf-8")
            direct = copy.deepcopy(native)
            extra = copy.deepcopy(native["codeLocations"][0])
            extra.update({"uid": "loc-0004", "requirementId": "REQ-3", "symbol": "gamma", "status": "linked"})
            direct["codeLocations"].append(extra)
            direct["gaps"] = []
            direct["stats"].update({"covered": 3, "gaps": 0, "coveragePct": 100.0, "validLocations": 4, "totalAnnotations": 4})
            direct_path = tmp / "direct.json"
            direct_path.write_text(bridge.dump_json_text(direct), encoding="utf-8")
            same_report = tmp / "same-report.json"
            p = subprocess.run([sys.executable, str(CLI), "compare", "--native", str(native_path), "--direct", str(native_path),
                                "--out", str(same_report), "--strict"], text=True, capture_output=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(json.loads(same_report.read_text(encoding="utf-8"))["summary"]["mismatchedRequirements"], 0)
            diff_report = tmp / "diff-report.json"
            p = subprocess.run([sys.executable, str(CLI), "compare", "--native", str(native_path), "--direct", str(direct_path),
                                "--out", str(diff_report), "--strict"], text=True, capture_output=True)
            self.assertEqual(p.returncode, 1, p.stderr)
            report = json.loads(diff_report.read_text(encoding="utf-8"))
            self.assertEqual(report["inputs"]["nativeModelSha256"], sha256_bytes(native_path.read_bytes()))
            self.assertEqual(report["summary"]["mismatchedRequirements"], 1)
            # default non-strict is report-only rc0
            p = subprocess.run([sys.executable, str(CLI), "compare", "--native", str(native_path), "--direct", str(direct_path),
                                "--out", str(diff_report)], text=True, capture_output=True)
            self.assertEqual(p.returncode, 0, p.stderr)

    def test_compare_rejects_non_native_left_model(self):
        with self.assertRaises(BridgeError) as ctx:
            compare_models({"requirements": [], "codeLocations": []}, {"requirements": [], "codeLocations": []})
        self.assertEqual(ctx.exception.code, "NATIVE_MODEL_NOT_DOXYGEN")


class AdmRealRunTests(unittest.TestCase):
    """Guard the committed real Doxygen 1.18.0 ADM run and the documented 13-vs-14 loss."""

    def test_adm_real_run_13_valid_and_comma_loss_reconciliation(self):
        adm_xml = BRIDGE_DIR / "lab" / "adm" / "out" / "xml"
        if not (adm_xml / "requirements.xml").is_file():
            self.skipTest("committed real ADM Doxygen XML is absent")
        # The archived real Doxygen run embeds the author machine's absolute
        # location/bodyfile paths. Rebase only those XML attributes into a
        # temporary copy so the safety check still runs against this repo's
        # ADM tree in any clone path or CI runner; the archived bytes on disk
        # stay frozen and the bridge's own strict code-root validation is kept.
        archived_root = "/Users/zzkluck/Projects/agent_workspace/vscode_ext"
        with tempfile.TemporaryDirectory(prefix="tw-bridge-adm-xml-") as td:
            rebased = Path(td) / "xml"
            shutil.copytree(adm_xml, rebased)
            for path in rebased.rglob("*.xml"):
                raw = path.read_text(encoding="utf-8")
                if archived_root in raw:
                    path.write_text(raw.replace(archived_root, str(REPO_ROOT)), encoding="utf-8")
            model = build_model(
                ADM / "requirements" / "LLR_Snapshot.doors.csv", rebased, code_root=ADM,
                snapshot_label="requirements/LLR_Snapshot.doors.csv",
                warning_log=str(BRIDGE_DIR / "lab" / "adm" / "warnings.log"),
                generated_at="2026-12-17T04:00:00Z",
            )
        self.assertEqual(verify_model(model), [])
        self.assertEqual(model["stats"], {
            "requirements": 12, "covered": 10, "gaps": 2, "coveragePct": 83.3,
            "validLocations": 13, "orphanReferences": 1, "totalAnnotations": 14, "issues": 1,
        })
        self.assertEqual([g["requirementId"] for g in model["gaps"]], ["SSY-LLR-008", "SSY-LLR-009"])
        self.assertEqual(model["issues"][0]["code"], "ORPHAN_REFERENCE")
        self.assertEqual(model["issues"][0]["requirementId"], "requirement__s_s_y-_l_l_r-099")
        self.assertEqual(model["doxygen"]["unresolvedRequirementWarnings"], ["SSY-LLR-099"])
        self.assertEqual(model["doxygen"]["warningLog"]["warningLines"], 6)
        self.assertEqual(model["doxygen"]["warningLog"]["bytes"], 1106)
        # The comma multi-ID tag on adm_alert_update contributes only REQ-005
        # natively; its description text still carries ", SSY-LLR-011".
        self.assertEqual(sorted(l["requirementId"] for l in model["codeLocations"] if l["symbol"] == "adm_alert_update"), ["SSY-LLR-005"])
        self.assertEqual([l["requirementId"] for l in model["codeLocations"] if l["symbol"] == "adm_alert_level"], ["SSY-LLR-011"])
        alert_update_loc = next(l for l in model["codeLocations"] if l["symbol"] == "adm_alert_update")
        self.assertEqual(alert_update_loc["doxygen"]["linkDescription"], ", SSY-LLR-011")
        self.assertEqual(alert_update_loc["anchorLine"], 93)
        self.assertEqual(alert_update_loc["endLine"], 122)
        direct_path = ENGINE_DIR / "build" / "demo" / "trace-model.json"
        if not direct_path.is_file():
            self.skipTest("engine demo model absent")
        direct = json.loads(direct_path.read_text(encoding="utf-8"))
        report = compare_models(model, direct)
        self.assertEqual(report["summary"]["requirementsCompared"], 12)
        self.assertEqual(report["summary"]["matchedRequirements"], 11)
        self.assertEqual(report["summary"]["mismatchedRequirements"], 1)
        self.assertEqual(report["summary"]["nativeFewerThanDirect"], 1)
        self.assertEqual(report["summary"]["nativeValidLocations"], 13)
        self.assertEqual(report["summary"]["directValidLocations"], 14)
        self.assertEqual(report["summary"]["nativeOrphanReferences"], 1)
        self.assertEqual(report["summary"]["directOrphanReferences"], 1)
        self.assertTrue(report["summary"]["orphanReferencesMatchBySymbolAndFile"])
        mismatch = [r for r in report["requirements"] if r["status"] != "match"]
        self.assertEqual(len(mismatch), 1)
        self.assertEqual(mismatch[0]["requirementId"], "SSY-LLR-011")
        self.assertEqual(mismatch[0]["classification"], "native_fewer_than_direct")
        self.assertEqual(mismatch[0]["missingInNative"], [{"symbol": "adm_alert_update", "file": "src/adm_alert.c"}])
        self.assertIn("Doxygen native reports 1 implementation location(s) for SSY-LLR-011 vs 2", mismatch[0]["warning"])


if __name__ == "__main__":
    unittest.main()
