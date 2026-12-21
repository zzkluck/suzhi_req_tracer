"""Local contract/static tests for synthetic trace links; never executes DXL."""

from __future__ import annotations

import csv
import hashlib
import io
import sys
import unittest
from pathlib import Path


DOORS_DIR = Path(__file__).resolve().parents[1]
if str(DOORS_DIR) not in sys.path:
    sys.path.insert(0, str(DOORS_DIR))
import validate_doors_csv as snapshots  # noqa: E402
import validate_trace_links_csv as links  # noqa: E402

BOM = b"\xef\xbb\xbf"
HEADER = "LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,LinkType,Status"
GOOD = {
    "LinkID": "link-1",
    "SourceID": "SSY-TOP-001",
    "TargetID": "SSY-HLR-001",
    "Relation": "derives",
    "SourceModule": "/SSY演示/系统需求/TOP",
    "TargetModule": "/SSY演示/航电软件/HLR",
    "LinkModule": "/SSY演示/关联/TOP_derives_HLR",
    "LinkType": "TOP derives HLR",
    "Status": "已批准",
}


def row(overrides=None):
    values = dict(GOOD)
    values.update(overrides or {})
    return [values[name] for name in links.HEADER]


def make_bytes(rows, *, bom=True, newline="\r\n", header=HEADER):
    buf = io.StringIO(newline="")
    buf.write(header + newline)
    csv.writer(
        buf,
        quoting=csv.QUOTE_ALL,
        lineterminator=newline,
        doublequote=True,
    ).writerows(rows)
    return (BOM if bom else b"") + buf.getvalue().encode("utf-8")


def codes(report, prefix):
    return [item for item in report.errors if item.startswith(prefix)]


class TraceLinksContractTests(unittest.TestCase):
    def test_checked_in_link_fixture_and_digest(self):
        path = DOORS_DIR / "fixtures" / "multilevel" / "TRACE_LINKS.doors.csv"
        data = path.read_bytes()
        self.assertTrue(data.startswith(BOM + HEADER.encode("ascii") + b"\r\n"))
        report = links.validate_bytes(data, str(path))
        self.assertTrue(report.valid, report.errors)
        self.assertEqual(report.row_count, 7)
        self.assertEqual(report.warnings, [])
        self.assertEqual(
            report.sha256,
            "6feda93997bfc3e7aabbdae8fa15d3a9ed7e81fd4d80e3818fd40a5715c53e0d",
        )
        self.assertEqual(report.sha256, hashlib.sha256(data).hexdigest())

    def test_fixture_exact_rows_and_direction(self):
        raw = (DOORS_DIR / "fixtures" / "multilevel" / "TRACE_LINKS.doors.csv").read_bytes()
        rows = links.parse_strict_csv(raw[3:].decode("utf-8"))[1:]
        self.assertEqual(len(rows), 7)
        self.assertEqual(rows[0][:4], ["link-1", "SSY-TOP-001", "SSY-HLR-001", "derives"])
        self.assertEqual(rows[3][:4], ["link-4", "SSY-HLR-001", "SSY-LLR-001", "refines"])
        self.assertEqual(rows[6][:4], ["link-7", "SSY-HLR-002", "SSY-LLR-010", "refines"])
        self.assertEqual(rows[0][7], "TOP derives HLR")
        self.assertEqual(rows[3][7], "HLR refines LLR")

    def test_multilevel_snapshots_are_valid_and_link_endpoints_resolve(self):
        by_level = {}
        for level in ("TOP", "HLR", "LLR"):
            path = DOORS_DIR / "fixtures" / "multilevel" / f"{level}.doors.csv"
            report = snapshots.validate_bytes(path.read_bytes(), str(path))
            self.assertTrue(report.valid, report.errors)
            self.assertEqual(report.warnings, [])
            raw = path.read_bytes()
            rows = snapshots.parse_strict_csv(raw[3:].decode("utf-8"))
            ids = {item[0] for item in rows[1:]}
            self.assertEqual(len(ids), report.row_count)
            by_level[level] = ids
        self.assertEqual(by_level["TOP"], {"SSY-TOP-001", "SSY-TOP-002"})
        self.assertEqual(by_level["HLR"], {"SSY-HLR-001", "SSY-HLR-002"})
        self.assertEqual(len(by_level["LLR"]), 3)

        raw = (DOORS_DIR / "fixtures" / "multilevel" / "TRACE_LINKS.doors.csv").read_bytes()
        records = links.parse_strict_csv(raw[3:].decode("utf-8"))[1:]
        level_of = {rid: level for level, ids in by_level.items() for rid in ids}
        order = {"TOP": 1, "HLR": 2, "LLR": 3}
        outgoing = set()
        incoming = set()
        for rec in records:
            src, tgt, rel = rec[1], rec[2], rec[3]
            self.assertIn(src, level_of)
            self.assertIn(tgt, level_of)
            self.assertEqual(abs(order[level_of[src]] - order[level_of[tgt]]), 1)
            if level_of[src] == "TOP":
                self.assertEqual(rel, "derives")
            else:
                self.assertEqual(rel, "refines")
            outgoing.add(src)
            incoming.add(tgt)
        self.assertEqual(outgoing, by_level["TOP"] | by_level["HLR"])
        self.assertEqual(incoming, by_level["HLR"] | by_level["LLR"])

    def test_header_only_zero_links_is_valid(self):
        report = links.validate_bytes(BOM + HEADER.encode("ascii") + b"\r\n")
        self.assertTrue(report.valid, report.errors)
        self.assertEqual(report.row_count, 0)

    def test_roundtrip_rfc4180_quotes_commas_and_unicode(self):
        rec = row(
            {
                "Relation": 'derives,"自定义"',
                "LinkType": 'label, with "quotes"',
                "Status": "已批准, 带逗号",
            }
        )
        data = make_bytes([rec])
        report = links.validate_bytes(data)
        self.assertTrue(report.valid, report.errors)
        parsed = links.parse_strict_csv(data[3:].decode("utf-8"))
        self.assertEqual(parsed[1], rec)
        self.assertIn(b'""', data)

    def test_bom_utf8_and_crlf_are_strict(self):
        good = make_bytes([row()])
        self.assertTrue(codes(links.validate_bytes(good[:-2] + b"\n"), "E_CSV_SYNTAX"))
        self.assertTrue(codes(links.validate_bytes(good[:-2]), "E_FINAL_CRLF"))
        self.assertTrue(codes(links.validate_bytes(good[3:]), "E_BOM"))
        self.assertTrue(codes(links.validate_bytes(good.replace("已批准".encode("utf-8"), b"\xff\xfe")), "E_UTF8"))

    def test_exact_schema_header_is_required(self):
        for bad_header in (
            HEADER.replace("LinkType,", ""),
            HEADER.replace("SourceID,TargetID", "TargetID,SourceID"),
            HEADER + ",Extra",
            HEADER.lower(),
        ):
            with self.subTest(bad_header=bad_header):
                report = links.validate_bytes(make_bytes([row()], header=bad_header))
                self.assertTrue(codes(report, "E_HEADER"), report.errors)

    def test_quoted_header_and_bare_lf_are_rejected(self):
        head = ",".join('"' + name + '"' for name in links.HEADER) + "\r\n"
        report = links.validate_bytes(BOM + head.encode("utf-8"))
        self.assertTrue(codes(report, "E_HEADER"))
        proper_header_end = len(BOM + HEADER.encode("ascii") + b"\r\n")
        data = make_bytes([row()])
        broken = data[:proper_header_end] + data[proper_header_end:].replace(b"\r\n", b"\n")
        self.assertTrue(codes(links.validate_bytes(broken), "E_CSV_SYNTAX"))

    def test_malformed_quotes_and_wrong_width(self):
        head = BOM + HEADER.encode("ascii") + b"\r\n"
        for payload in (b'"abc', b'"a"x,"b","c"\r\n', b'a"b,"c","d"\r\n'):
            self.assertTrue(codes(links.validate_bytes(head + payload), "E_CSV_SYNTAX"))
        report = links.validate_bytes(make_bytes([row()[:8]]))
        self.assertTrue(codes(report, "E_COLUMNS"))

    def test_required_nonempty_single_line_fields(self):
        for field in ("SourceID", "TargetID", "Relation"):
            for bad in ("", "   ", " " + GOOD[field], GOOD[field] + " ", "a\nb"):
                with self.subTest(field=field, bad=bad):
                    report = links.validate_bytes(make_bytes([row({field: bad})]))
                    self.assertFalse(report.valid)
                    self.assertTrue(any(c.startswith(f"E_{field.upper()}") for c in report.errors), report.errors)

    def test_module_paths_must_be_absolute_and_control_free(self):
        for field in ("SourceModule", "TargetModule", "LinkModule"):
            for bad in ("", "relative/path", "/ok\nbad"):
                with self.subTest(field=field, bad=bad):
                    report = links.validate_bytes(make_bytes([row({field: bad})]))
                    self.assertTrue(any(c.startswith(f"E_{field.upper()}") for c in report.errors), report.errors)

    def test_link_id_nonempty_unique_and_single_line(self):
        for bad in ("", " ", "link 1", "link\n1"):
            report = links.validate_bytes(make_bytes([row({"LinkID": bad})]))
            self.assertTrue(codes(report, "E_LINK_ID"), report.errors)
        report = links.validate_bytes(
            make_bytes(
                [
                    row(),
                    row(
                        {
                            "SourceID": "SSY-TOP-001",
                            "TargetID": "SSY-HLR-002",
                            "LinkID": "link-1",
                        }
                    ),
                ]
            )
        )
        self.assertTrue(codes(report, "E_DUPLICATE_LINK_ID"))

    def test_duplicate_edge_is_warning_and_different_relation_is_allowed(self):
        dup = row(
            {
                "LinkID": "link-2",
                "SourceID": "SSY-TOP-001",
                "TargetID": "SSY-HLR-001",
                "Relation": "derives",
            }
        )
        report = links.validate_bytes(make_bytes([row(), dup]))
        self.assertTrue(report.valid, report.errors)
        self.assertTrue(any(w.startswith("W_DUPLICATE_EDGE") for w in report.warnings))
        other_rel = row({"LinkID": "link-2", "Relation": "allocates"})
        report = links.validate_bytes(make_bytes([row(), other_rel]))
        self.assertTrue(report.valid, report.errors)
        self.assertFalse(any(w.startswith("W_DUPLICATE_EDGE") for w in report.warnings))

    def test_self_loop_warns_and_empty_optional_fields_warn(self):
        report = links.validate_bytes(
            make_bytes(
                [
                    row(
                        {
                            "TargetID": "SSY-TOP-001",
                            "LinkType": "",
                            "Status": "",
                        }
                    )
                ]
            )
        )
        self.assertTrue(report.valid, report.errors)
        warning_prefixes = {w.split(":", 1)[0] for w in report.warnings}
        self.assertIn("W_SELF_LOOP", warning_prefixes)
        self.assertIn("W_EMPTY_LINK_TYPE", warning_prefixes)
        self.assertIn("W_EMPTY_STATUS", warning_prefixes)

    def test_optional_controls_are_rejected(self):
        for field in ("LinkType", "Status"):
            report = links.validate_bytes(make_bytes([row({field: "ok\nbad"})]))
            expected = "E_LINK_TYPE" if field == "LinkType" else "E_STATUS"
            self.assertTrue(any(c.startswith(expected) for c in report.errors), report.errors)


class TraceLinksTemplateStaticTests(unittest.TestCase):
    def setUp(self):
        self.path = DOORS_DIR / "export_trace_links_csv.dxl"
        self.raw = self.path.read_bytes()
        self.text = self.raw.decode("utf-8")

    def test_conservative_ascii_and_unverified_banner(self):
        self.raw.decode("ascii")
        lines = self.text.splitlines()
        self.assertEqual(lines[0], 'pragma encoding, "UTF-8"')
        self.assertEqual(lines[1], "pragma runLim, 0")
        self.assertIn("UNVERIFIED REFERENCE TEMPLATE", self.text)
        self.assertIn("NOT been compiled or run", self.text)

    def test_fixed_schema_and_csv_escaping_recipe(self):
        self.assertIn(
            '"LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,LinkType,Status\\r\\n"',
            self.text,
        )
        self.assertIn('out = out "\\"\\""', self.text)
        self.assertIn("csvField(linkId)", self.text)
        self.assertIn("csvField(sourceId)", self.text)
        self.assertIn("csvField(targetId)", self.text)

    def test_read_only_link_api_calls_are_present(self):
        for token in (
            "read(ruleSourceModule[i], false)",
            "read(ruleTargetModule[i], false)",
            'for l in sourceObject->"*" do',
            "module(l)",
            "target(l)",
            "targetAbsNo(l)",
            "object(targetNo, targetModule)",
            "fullName(linkModuleHandle)",
            "sourceObject.(ruleSourceIdAttr[i])",
            "targetObject.(ruleTargetIdAttr[i])",
            "l.(linkStatusAttr)",
            "renameFile(partialPath, outputPath)",
        ):
            with self.subTest(token=token):
                self.assertIn(token, self.text)

    def test_one_bom_recipe_and_honest_surrogate_comments(self):
        self.assertEqual(self.text.count("write binary partialPath"), 1)
        self.assertEqual(self.text.count("(charOf 0xEF) (charOf 0xBB) (charOf 0xBF)"), 1)
        self.assertEqual(self.text.count("append(partialPath, CP_UTF8)"), 1)
        self.assertIn("run-local ordinal surrogate", self.text)
        self.assertIn("not a DOORS key", self.text)


if __name__ == "__main__":
    unittest.main()
