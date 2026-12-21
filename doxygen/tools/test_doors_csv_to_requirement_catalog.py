#!/usr/bin/env python3
"""Offline regression tests for the stdlib DOORS CSV -> .dox generator."""

from __future__ import annotations

import csv
import io
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import doors_csv_to_requirement_catalog as gen  # noqa: E402


def row(identifier: str, title: str = "Title", text: str = "Body") -> list[str]:
    return [
        identifier,
        title,
        text,
        "Fuel Management",
        "1.0",
        "1",
        "101",
        "Approved",
        "2026-12-01 09:00:00",
    ]


class GeneratorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.csv = self.dir / "snapshot.doors.csv"
        self.out = self.dir / "generated" / "requirements.dox"

    def write_rows(self, rows: list[list[str]], header: list[str] | None = None) -> None:
        with self.csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\r\n")
            writer.writerow(list(gen.EXPECTED_HEADER) if header is None else header)
            writer.writerows(rows)

    def run_gen(self, *extra: str) -> int:
        return gen.main([str(self.csv), "-o", str(self.out), *extra])

    def test_success_is_sorted_deterministic_and_uses_lf(self) -> None:
        self.write_rows([row("SSY-LLR-010"), row("SSY-LLR-002"), row("ssy-llr-001")])
        self.assertEqual(self.run_gen(), 0)
        first = self.out.read_bytes()
        self.assertEqual(self.run_gen(), 0)
        self.assertEqual(first, self.out.read_bytes())
        self.assertNotIn(b"\r", first)
        text = first.decode("utf-8")
        self.assertLess(text.index("ssy-llr-001"), text.index("SSY-LLR-002"))
        self.assertLess(text.index("SSY-LLR-002"), text.index("SSY-LLR-010"))
        self.assertEqual(text.count("/// @requirement "), 3)
        self.assertTrue(text.endswith("\n"))
        self.assertTrue(text.startswith("// SSY TraceWeave generated requirement catalog"))

    def test_shuffled_input_produces_identical_output(self) -> None:
        rows = [row("SSY-LLR-001"), row("SSY-LLR-002"), row("SSY-LLR-003")]
        self.write_rows(rows)
        self.assertEqual(self.run_gen(), 0)
        first = self.out.read_bytes()
        self.write_rows(list(reversed(rows)))
        self.assertEqual(self.run_gen(), 0)
        self.assertEqual(first, self.out.read_bytes())

    def test_ids_only_keeps_all_declarations_but_omits_title_and_body(self) -> None:
        self.write_rows([row("SSY-LLR-004", "Secret title", "Secret body"), row("SSY-LLR-003")])
        self.assertEqual(self.run_gen("--ids-only"), 0)
        text = self.out.read_text(encoding="utf-8")
        self.assertIn("/// @requirement SSY-LLR-004\n", text)
        self.assertIn("/// @requirement SSY-LLR-003\n", text)
        self.assertNotIn("Secret", text)
        self.assertNotIn("Body", text)
        self.assertEqual([line for line in text.splitlines() if line.startswith("///")], [
            "/// @requirement SSY-LLR-003",
            "/// @requirement SSY-LLR-004",
        ])

    def test_plain_title_is_inline_and_body_has_no_active_commands(self) -> None:
        self.write_rows([row("SSY-LLR-001", "Low fuel caution", "First line\nSecond & final <line>")])
        self.assertEqual(self.run_gen(), 0)
        text = self.out.read_text(encoding="utf-8")
        self.assertIn("/// @requirement SSY-LLR-001 (Low fuel caution)\n", text)
        self.assertIn("/// First line\n/// Second &amp; final &lt;line&gt;\n", text)

    def test_dangerous_prose_is_escaped_and_title_falls_back_to_body(self) -> None:
        title = 'Fuel & "valve" (@satisfies SSY-LLR-999) */ <script>'
        body = "Text @requirement ROGUE \\satisfies SSY-LLR-999 \\endverbatim */ <b>x</b> & R&D"
        self.write_rows([row("SSY-LLR-005", title, body)])
        self.assertEqual(self.run_gen(), 0)
        text = self.out.read_text(encoding="utf-8")
        self.assertIn("/// @requirement SSY-LLR-005\n", text)
        self.assertNotIn("(" + title + ")", text)
        self.assertIn("/// Title: Fuel &amp; \"valve\" (@@satisfies SSY-LLR-999) */ &lt;script&gt;\n", text)
        self.assertIn(
            "Text @@requirement ROGUE \\\\satisfies SSY-LLR-999 \\\\endverbatim */ &lt;b&gt;x&lt;/b&gt; &amp; R&amp;D",
            text,
        )

    def test_ampersand_is_escaped_before_entities_are_introduced(self) -> None:
        self.assertEqual(gen._escape_body_plain_text("&lt; @x \\y"), "&amp;lt; @@x \\\\y")

    def test_multiline_body_every_data_line_is_a_doc_line(self) -> None:
        self.write_rows([row("SSY-LLR-006", "T", "@requirement EVIL\n*/ not a terminator\n\nlast")])
        self.assertEqual(self.run_gen(), 0)
        lines = self.out.read_text(encoding="utf-8").splitlines()
        start = lines.index("/// @requirement SSY-LLR-006 (T)")
        block = []
        for line in lines[start + 1 :]:
            if not line.startswith("///"):
                break
            block.append(line)
        self.assertIn("/// @@requirement EVIL", block)
        self.assertIn("/// */ not a terminator", block)
        self.assertIn("///", block)
        self.assertIn("/// last", block)

    def test_utf8_bom_and_empty_physical_rows_are_tolerated(self) -> None:
        self.write_rows([row("SSY-LLR-007", "燃油低量告警", "机组应收到告警。"), []])
        self.csv.write_bytes(b"\xef\xbb\xbf" + self.csv.read_bytes())
        self.assertEqual(self.run_gen(), 0)
        text = self.out.read_text(encoding="utf-8")
        self.assertIn("(燃油低量告警)", text)
        self.assertIn("机组应收到告警。", text)

    def test_invalid_inputs_fail_nonzero_and_preserve_previous_output(self) -> None:
        self.write_rows([row("SSY-LLR-001")])
        self.assertEqual(self.run_gen(), 0)
        sentinel = self.out.read_bytes()
        cases = {
            "empty ID": [row("")],
            "padded ID": [row(" SSY-LLR-001")],
            "ID with space": [row("SSY LLR 001")],
            "ID with slash": [row("SSY/LLR/001")],
            "ID with newline": [row("SSY-LLR-001\nEVIL")],
            "ID with at sign": [row("@requirement-EVIL")],
            "overlong ID": [row("A" * 129)],
            "exact duplicate": [row("SSY-LLR-001"), row("SSY-LLR-001")],
            "case-fold duplicate": [row("SSY-LLR-001"), row("ssy-llr-001")],
            "NUL in text": [row("SSY-LLR-001", "T", "abc\x00def")],
            "control in title": [row("SSY-LLR-001", "bad\x1b[31m", "T")],
        }
        for label, rows in cases.items():
            with self.subTest(label=label):
                self.write_rows(rows)
                self.assertNotEqual(self.run_gen(), 0)
                self.assertEqual(self.out.read_bytes(), sentinel)

    def test_bad_header_row_count_and_quote_fail(self) -> None:
        bad_headers = [
            [],
            ["ID", "Title"],
            list(gen.EXPECTED_HEADER[:-1]) + ["Changed"],
            list(reversed(gen.EXPECTED_HEADER)),
        ]
        for header in bad_headers:
            with self.subTest(header=header):
                self.write_rows([row("SSY-LLR-001")], header=header)
                self.assertNotEqual(self.run_gen(), 0)
                self.assertFalse(self.out.exists())
        self.write_rows([row("SSY-LLR-001")[:-1]])
        self.assertNotEqual(self.run_gen(), 0)
        self.assertFalse(self.out.exists())
        self.csv.write_text('ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified\n"unterminated', encoding="utf-8")
        self.assertNotEqual(self.run_gen(), 0)
        self.assertFalse(self.out.exists())

    def test_empty_file_and_header_only_fail(self) -> None:
        self.csv.write_text("", encoding="utf-8")
        self.assertNotEqual(self.run_gen(), 0)
        self.write_rows([])
        self.assertNotEqual(self.run_gen(), 0)
        self.assertFalse(self.out.exists())

    def test_output_must_be_dox_and_not_input(self) -> None:
        self.write_rows([row("SSY-LLR-001")])
        self.out = self.dir / "requirements.txt"
        self.assertNotEqual(self.run_gen(), 0)
        self.out = self.csv
        self.assertNotEqual(self.run_gen(), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
