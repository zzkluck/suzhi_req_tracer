"""Local tests for the synthetic CSV contract; no DOORS installation required."""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import sys
import unittest
from pathlib import Path


DOORS_DIR = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "doors_csv_validator", DOORS_DIR / "validate_doors_csv.py"
)
validator = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = validator
SPEC.loader.exec_module(validator)

BOM = b"\xef\xbb\xbf"
HEADER = (
    "ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified"
)
GOOD = {
    "ID": "SSY-LLR-001",
    "Title": "合成标题, 带 \"引号\"",
    "Text": "第一行，有逗号；\n第二行 \"引号\"\r\n第三行\t带制表符",
    "Module": "/SSY演示/LLR",
    "Module Version": "1.2",
    "Absolute Number": "101",
    "Object ID": "LLR-101",
    "Status": "已批准",
    "Modified": "1790000000",
}


def row(overrides=None):
    values = dict(GOOD)
    values.update(overrides or {})
    return [values[name] for name in validator.HEADER]


def make_bytes(rows, *, bom=True, quote_all=True, newline="\r\n", header=HEADER):
    buf = io.StringIO(newline="")
    buf.write(header + newline)
    writer = csv.writer(
        buf,
        quoting=csv.QUOTE_ALL if quote_all else csv.QUOTE_MINIMAL,
        lineterminator=newline,
        doublequote=True,
    )
    writer.writerows(rows)
    return (BOM if bom else b"") + buf.getvalue().encode("utf-8")


def codes(report, prefix):
    return [error for error in report.errors if error.startswith(prefix)]


class ContractTests(unittest.TestCase):
    def test_checked_in_fixture_is_valid_and_synthetic(self):
        path = DOORS_DIR / "fixtures" / "sample.doors.csv"
        data = path.read_bytes()
        self.assertTrue(data.startswith(BOM + HEADER.encode("ascii") + b"\r\n"))
        report = validator.validate_bytes(data, str(path))
        self.assertTrue(report.valid, report.errors)
        self.assertEqual(report.row_count, 3)
        self.assertEqual(report.warnings, [])
        self.assertEqual(report.sha256, hashlib.sha256(data).hexdigest())
        self.assertIn("合成演示数据".encode("utf-8"), data)

    def test_roundtrip_commas_quotes_crlf_tabs_and_unicode(self):
        data = make_bytes([row()])
        report = validator.validate_bytes(data)
        self.assertTrue(report.valid, report.errors)
        parsed = validator.parse_strict_csv(data[3:].decode("utf-8"))
        self.assertEqual(parsed[0], list(validator.HEADER))
        self.assertEqual(parsed[1], row())
        self.assertIn('""引号""', data.decode("utf-8"))

    def test_fixture_roundtrip_exact_fields(self):
        data = (DOORS_DIR / "fixtures" / "sample.doors.csv").read_bytes()
        parsed = validator.parse_strict_csv(data[3:].decode("utf-8"))
        self.assertEqual(len(parsed), 4)
        self.assertTrue(all(len(item) == 9 for item in parsed))
        self.assertEqual(parsed[2][0], "SSY-LLR-002")
        self.assertIn('"A/B"', parsed[2][1])
        self.assertIn("\r\n", parsed[2][2])
        self.assertEqual(parsed[3][0], "SSY-LLR-010")

    def test_missing_bom(self):
        report = validator.validate_bytes(make_bytes([row()], bom=False))
        self.assertFalse(report.valid)
        self.assertTrue(codes(report, "E_BOM"))

    def test_invalid_utf8(self):
        data = make_bytes([row()]).replace("合成".encode("utf-8"), b"\xff\xfe")
        report = validator.validate_bytes(data)
        self.assertTrue(codes(report, "E_UTF8"))

    def test_wrong_header(self):
        wrong = HEADER.replace("Module Version", "Version")
        report = validator.validate_bytes(make_bytes([row()], header=wrong))
        self.assertTrue(codes(report, "E_HEADER"))

    def test_lf_only_rejected_after_header(self):
        good = make_bytes([row()])
        header_end = len(BOM + HEADER.encode("ascii") + b"\r\n")
        data = good[:header_end] + good[header_end:].replace(b"\r\n", b"\n")
        report = validator.validate_bytes(data)
        self.assertTrue(codes(report, "E_CSV_SYNTAX"))

    def test_unterminated_quote_rejected(self):
        data = BOM + (HEADER + "\r\n").encode() + b'"abc'
        report = validator.validate_bytes(data)
        self.assertTrue(codes(report, "E_CSV_SYNTAX"))

    def test_bare_quote_in_unquoted_field_rejected(self):
        data = BOM + (HEADER + "\r\n").encode() + b'a"b,"c","d","/m","1","1","x","s","1"\r\n'
        report = validator.validate_bytes(data)
        self.assertTrue(codes(report, "E_CSV_SYNTAX"))

    def test_text_after_closing_quote_rejected(self):
        data = BOM + (HEADER + "\r\n").encode() + b'"a"x,"c","d","/m","1","1","x","s","1"\r\n'
        report = validator.validate_bytes(data)
        self.assertTrue(codes(report, "E_CSV_SYNTAX"))

    def test_wrong_field_count(self):
        rows = [row(), row({"ID": "SSY-LLR-002", "Object ID": "LLR-102"})[:8]]
        report = validator.validate_bytes(make_bytes(rows))
        self.assertTrue(codes(report, "E_COLUMNS"))

    def test_duplicate_id(self):
        report = validator.validate_bytes(
            make_bytes([row(), row({"Absolute Number": "102", "Object ID": "LLR-102"})])
        )
        self.assertTrue(codes(report, "E_DUPLICATE_ID"))

    def test_duplicate_absolute_position(self):
        report = validator.validate_bytes(
            make_bytes([row(), row({"ID": "SSY-LLR-002", "Object ID": "LLR-102"})])
        )
        self.assertTrue(codes(report, "E_DUPLICATE_POSITION"))

    def test_blank_or_padded_id(self):
        for bad in ("", " SSY-LLR-001", "SSY-LLR-001 "):
            with self.subTest(bad=bad):
                report = validator.validate_bytes(make_bytes([row({"ID": bad})]))
                self.assertTrue(codes(report, "E_ID"))

    def test_absolute_number_is_positive_decimal(self):
        for bad in ("0", "-1", "01", "1.0", "١٠١"):
            with self.subTest(bad=bad):
                report = validator.validate_bytes(make_bytes([row({"Absolute Number": bad})]))
                self.assertTrue(codes(report, "E_ABSNO"), report.errors)

    def test_module_must_be_absolute(self):
        report = validator.validate_bytes(make_bytes([row({"Module": "LLR"})]))
        self.assertTrue(codes(report, "E_MODULE"))

    def test_modified_epoch_validation_and_warning(self):
        for bad in ("1.5", "abc", "-2", "-0", "1_000", "9" * 5000, "2147483648"):
            with self.subTest(bad=bad):
                report = validator.validate_bytes(make_bytes([row({"Modified": bad})]))
                self.assertFalse(report.valid)
        report = validator.validate_bytes(make_bytes([row({"Modified": "-1"})]))
        self.assertTrue(report.valid, report.errors)
        self.assertTrue(any(w.startswith("W_MODIFIED_UNREPRESENTABLE") for w in report.warnings))

    def test_empty_status_is_warning_not_silent_error(self):
        report = validator.validate_bytes(make_bytes([row({"Status": ""})]))
        self.assertTrue(report.valid, report.errors)
        self.assertTrue(any(w.startswith("W_EMPTY_STATUS") for w in report.warnings))

    def test_empty_data_is_invalid_for_llr_snapshot(self):
        report = validator.validate_bytes(make_bytes([]))
        self.assertFalse(report.valid)
        self.assertTrue(codes(report, "E_EMPTY"))

    def test_missing_final_crlf_is_reported(self):
        data = make_bytes([row()]).rstrip(b"\r\n")
        report = validator.validate_bytes(data)
        self.assertFalse(report.valid)
        self.assertTrue(codes(report, "E_FINAL_CRLF"))


if __name__ == "__main__":
    unittest.main()
