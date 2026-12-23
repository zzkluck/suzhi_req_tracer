"""Requirement adapters: RFC-4180 DOORS snapshots and local Markdown documents."""

from __future__ import annotations

import re
import unittest

from support import HEADER, csv_text, standard_csv

from traceweave_engine.requirements import (
    parse_doors_csv,
    parse_markdown_requirements,
    sha256_bytes,
)
from traceweave_engine.config import DEFAULT_ID_PATTERN

PATTERN = re.compile(DEFAULT_ID_PATTERN)


class DoorsCsvTests(unittest.TestCase):
    def test_basic_rows_and_source_metadata(self):
        """Verify basic rows and source metadata.

        @verifies TW-LLR-150
        """
        raw = standard_csv(["SSY-LLR-001", "SSY-LLR-002"]).encode("utf-8")
        result = parse_doors_csv(raw, "requirements/llr.doors.csv", PATTERN)
        self.assertEqual(result.issues, [])
        self.assertEqual([r.id for r in result.requirements], ["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual(result.module, "SSY_LLR")
        self.assertEqual(result.module_version, "C.1")
        first = result.requirements[0]
        self.assertEqual(first.title, "Title SSY-LLR-001")
        self.assertEqual(first.text, "Text for SSY-LLR-001")
        self.assertEqual(first.source["kind"], "doors")
        self.assertEqual(first.source["absoluteNumber"], "1001")
        self.assertEqual(first.source["objectId"], "7001")
        self.assertEqual(first.source["status"], "Approved")
        self.assertEqual(first.source["file"], "requirements/llr.doors.csv")
        self.assertEqual(first.source["row"], 2)
        self.assertEqual(result.sha256, sha256_bytes(raw))

    def test_bom_crlf_and_odd_header_case_spacing(self):
        """Verify bom crlf and odd header case spacing.

        @verifies TW-LLR-150
        """
        header = ' id , TITLE , "Text", module ,MODULE VERSION, Absolute Number,Object ID,STATUS,Modified'
        text = "\ufeff" + header + "\r\nSSY-LLR-010,Lead zeros,Body,Mod,Ver,000102,00000099,Approved,2026-11-18\r\n"
        result = parse_doors_csv(text.encode("utf-8"), "requirements/a.doors.csv", PATTERN)
        self.assertEqual(result.issues, [])
        self.assertEqual(len(result.requirements), 1)
        req = result.requirements[0]
        self.assertEqual(req.id, "SSY-LLR-010")
        self.assertEqual(req.title, "Lead zeros")
        self.assertEqual(req.source["absoluteNumber"], "000102")
        self.assertEqual(req.source["objectId"], "00000099")
        self.assertEqual(req.source["row"], 2)
        self.assertEqual(req.source["moduleVersion"], "Ver")
        # BOM is part of the hashed bytes: same text without BOM has a different digest.
        self.assertNotEqual(result.sha256, sha256_bytes(text.lstrip("\ufeff").encode("utf-8")))

    def test_missing_optional_columns(self):
        """Verify missing optional columns.

        @verifies TW-LLR-150
        """
        raw = b"ID,Title\r\nSSY-LLR-001,Only title\r\n"
        result = parse_doors_csv(raw, "requirements/minimal.doors.csv", PATTERN)
        self.assertEqual(result.issues, [])
        req = result.requirements[0]
        self.assertEqual(req.title, "Only title")
        self.assertEqual(req.text, "")
        self.assertEqual(req.source["module"], "")
        self.assertEqual(req.source["absoluteNumber"], "")
        self.assertEqual(req.source["objectId"], "")
        self.assertEqual(result.module, "")

    def test_id_only_column(self):
        """Verify id only column.

        @verifies TW-LLR-150
        """
        result = parse_doors_csv(b"ID\nSSY-LLR-001\nSSY-LLR-002\n", "requirements/ids.doors.csv", PATTERN)
        self.assertEqual([r.id for r in result.requirements], ["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual(result.issues, [])

    def test_rfc4180_quoted_commas_newlines_and_escaped_quotes(self):
        """Verify rfc4180 quoted commas newlines and escaped quotes.

        @verifies TW-LLR-150
        """
        raw = (
            HEADER + "\r\n"
            'SSY-LLR-001,"Title, with comma","First line,\nsecond line with ""quoted"" text",M,V,001,009,Approved,2026\r\n'
            'SSY-LLR-002,Second,"Plain",M,V,002,010,Approved,2026\r\n'
        ).encode("utf-8")
        result = parse_doors_csv(raw, "requirements/quotes.doors.csv", PATTERN)
        self.assertEqual(result.issues, [])
        first, second = result.requirements
        self.assertEqual(first.title, "Title, with comma")
        self.assertEqual(first.text, 'First line,\nsecond line with "quoted" text')
        self.assertEqual(first.source["absoluteNumber"], "001")
        self.assertEqual(first.source["row"], 2)
        # Record one physically spans lines 2-3 (quoted newline); the second starts on line 4.
        self.assertEqual(second.source["row"], 4)
        self.assertEqual(second.title, "Second")

    def test_blank_lines_and_truncated_optional_cells(self):
        """Verify blank lines and truncated optional cells.

        @verifies TW-LLR-150
        """
        raw = (
            "\r\n" + HEADER + "\r\n\r\n"
            "SSY-LLR-001,Title only\r\n"
            "SSY-LLR-002,Title,Text,M\r\n"
        ).encode("utf-8")
        result = parse_doors_csv(raw, "requirements/sparse.doors.csv", PATTERN)
        self.assertEqual([r.id for r in result.requirements], ["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual(result.issues, [])
        self.assertEqual(result.requirements[0].source["row"], 4)
        self.assertEqual(result.requirements[1].text, "Text")
        self.assertEqual(result.requirements[1].source["module"], "M")
        self.assertEqual(result.requirements[1].source["moduleVersion"], "")

    def test_missing_id_rows_are_skipped_with_issue(self):
        """Verify missing id rows are skipped with issue.

        @verifies TW-LLR-150
        """
        raw = (
            HEADER + "\r\n"
            ",No id,text,M,V,001,002,A,2026\r\n"
            "   ,Whitespace id,text,M,V,001,002,A,2026\r\n"
            "SSY-LLR-001,Keep,text,M,V,003,004,A,2026\r\n"
        ).encode("utf-8")
        result = parse_doors_csv(raw, "requirements/blank.doors.csv", PATTERN)
        self.assertEqual([r.id for r in result.requirements], ["SSY-LLR-001"])
        self.assertEqual([i.code for i in result.issues], ["MISSING_REQUIREMENT_ID", "MISSING_REQUIREMENT_ID"])
        self.assertEqual([i.line for i in result.issues], [2, 3])
        self.assertTrue(all(i.severity == "warning" for i in result.issues))
        self.assertEqual(result.requirements[0].source["row"], 4)

    def test_missing_id_column_is_an_error_issue_with_no_rows(self):
        """Verify missing id column is an error issue with no rows.

        @verifies TW-LLR-150
        """
        result = parse_doors_csv(b"Title,Text\r\nNothing,Here\r\n", "requirements/bad.doors.csv", PATTERN)
        self.assertEqual(result.requirements, [])
        self.assertEqual([(i.code, i.severity) for i in result.issues], [("MISSING_ID_COLUMN", "error")])

    def test_empty_snapshot_is_an_error_issue(self):
        """Verify empty snapshot is an error issue.

        @verifies TW-LLR-150
        """
        result = parse_doors_csv(b"\xef\xbb\xbf", "requirements/empty.doors.csv", PATTERN)
        self.assertEqual(result.requirements, [])
        self.assertEqual([(i.code, i.severity) for i in result.issues], [("MISSING_ID_COLUMN", "error")])

    def test_header_only_has_no_requirements_and_no_issues(self):
        """Verify header only has no requirements and no issues.

        @verifies TW-LLR-150
        """
        result = parse_doors_csv((HEADER + "\r\n").encode(), "requirements/header.doors.csv", PATTERN)
        self.assertEqual(result.requirements, [])
        self.assertEqual(result.issues, [])

    def test_invalid_utf8_reports_decode_error(self):
        """Verify invalid utf8 reports decode error.

        @verifies TW-LLR-150
        """
        result = parse_doors_csv(b"ID,Title\nSSY-LLR-001,\xff\xfe\n", "requirements/binary.doors.csv", PATTERN)
        self.assertEqual(result.requirements, [])
        self.assertEqual(result.issues[0].code, "INPUT_DECODE_ERROR")
        self.assertEqual(result.issues[0].severity, "error")

    def test_malformed_quotes_report_invalid_csv(self):
        """Verify malformed quotes report invalid csv.

        @verifies TW-LLR-150
        """
        raw = 'ID,Title\r\nSSY-LLR-001,"unterminated\r\n'.encode()
        result = parse_doors_csv(raw, "requirements/badquote.doors.csv", PATTERN)
        self.assertEqual(result.requirements, [])
        self.assertEqual(result.issues[0].code, "INVALID_CSV")

    def test_nonconforming_id_is_imported_with_warning(self):
        """Verify nonconforming id is imported with warning.

        @verifies TW-LLR-150
        """
        raw = b"ID,Title\r\nSYS-42,Foreign convention\r\n"
        result = parse_doors_csv(raw, "requirements/foreign.doors.csv", PATTERN)
        self.assertEqual([r.id for r in result.requirements], ["SYS-42"])
        self.assertEqual([i.code for i in result.issues], ["NONCONFORMING_REQUIREMENT_ID"])

    def test_parser_accepts_custom_requirement_pattern(self):
        """Verify parser accepts custom requirement pattern.

        @verifies TW-LLR-150
        """
        result = parse_doors_csv(b"ID\nREQ_0007\nSSY-LLR-001\n", "requirements/custom.doors.csv", re.compile(r"REQ_[0-9]+"))
        self.assertEqual([r.id for r in result.requirements], ["REQ_0007", "SSY-LLR-001"])
        # SSY-LLR-001 is still imported as written but flagged as outside the configured convention.
        self.assertEqual([i.requirement_id for i in result.issues], ["SSY-LLR-001"])


class MarkdownAdapterTests(unittest.TestCase):
    def test_headings_become_requirements_and_subheadings_belong_to_body(self):
        """Verify headings become requirements and subheadings belong to body.

        @verifies TW-LLR-150
        """
        text = (
            "# Local LLRs\n\n"
            "## SSY-LLR-101 Freshness check\n"
            "The sample shall be fresh within 100 ms.\n\n"
            "### Acceptance notes\n"
            "Measured on the monotonic counter.\n\n"
            "## SSY-LLR-102 Altitude check\n"
            "Second body.\n"
        )
        requirements, issues = parse_markdown_requirements(text.encode(), "requirements/local.md", PATTERN)
        self.assertEqual(issues, [])
        self.assertEqual([r.id for r in requirements], ["SSY-LLR-101", "SSY-LLR-102"])
        first, second = requirements
        self.assertEqual(first.title, "Freshness check")
        self.assertIn("The sample shall be fresh within 100 ms.", first.text)
        self.assertIn("### Acceptance notes", first.text)
        self.assertIn("Measured on the monotonic counter.", first.text)
        self.assertNotIn("Second body", first.text)
        self.assertEqual(second.title, "Altitude check")
        self.assertEqual(second.text, "Second body.")
        self.assertEqual(first.source["kind"], "markdown")
        self.assertEqual(first.source["file"], "requirements/local.md")
        self.assertEqual(first.source["row"], 3)
        self.assertEqual(second.source["row"], 9)

    def test_fenced_pseudo_headings_are_ignored(self):
        """Verify fenced pseudo headings are ignored.

        @verifies TW-LLR-150
        """
        text = (
            "## SSY-LLR-101 Real requirement\n"
            "Body before a fence.\n\n"
            "```markdown\n"
            "## SSY-LLR-999 Pseudo requirement inside backtick fence\n"
            "```\n\n"
            "~~~\n"
            "## SSY-LLR-998 Pseudo inside tilde fence\n"
            "~~~\n\n"
            "## SSY-LLR-102 Second real\n"
            "Real body.\n"
        )
        requirements, issues = parse_markdown_requirements(text.encode(), "requirements/local.md", PATTERN)
        self.assertEqual(issues, [])
        self.assertEqual([r.id for r in requirements], ["SSY-LLR-101", "SSY-LLR-102"])
        # Fenced content inside the requirement body is kept verbatim as body text,
        # including the pseudo heading, because fences never register headings.
        self.assertIn("## SSY-LLR-999 Pseudo requirement inside backtick fence", requirements[0].text)
        self.assertIn("## SSY-LLR-998 Pseudo inside tilde fence", requirements[0].text)
        self.assertEqual(requirements[1].title, "Second real")

    def test_no_requirements_for_plain_markdown_or_fence_only(self):
        """Verify no requirements for plain markdown or fence only.

        @verifies TW-LLR-150
        """
        text = "# Title\nSome prose mentioning SSY-LLR-001 but not in a heading.\n```md\n## SSY-LLR-002 Fake\n```\n"
        requirements, issues = parse_markdown_requirements(text.encode(), "requirements/plain.md", PATTERN)
        self.assertEqual(requirements, [])
        self.assertEqual(issues, [])

    def test_id_decorations_and_titles(self):
        """Verify id decorations and titles.

        @verifies TW-LLR-150
        """
        text = (
            "## `SSY-LLR-101` — Freshness check\nBody A.\n\n"
            "### [SSY-LLR-102] Altitude check ###\nBody B.\n\n"
            "## SSY-LLR-103\nBody C.\n\n"
            "# SSY-LLR-104 — Top level\nBody D.\n"
        )
        requirements, issues = parse_markdown_requirements(text.encode(), "requirements/local.md", PATTERN)
        self.assertEqual(issues, [])
        self.assertEqual([r.id for r in requirements], ["SSY-LLR-101", "SSY-LLR-102", "SSY-LLR-103", "SSY-LLR-104"])
        self.assertEqual([r.title for r in requirements[:3]], ["Freshness check", "Altitude check", "Untitled requirement"])
        # The level-3 ID heading is inside the level-2 requirement's section, so
        # body A also contains its heading lines; it remains a distinct LLR.
        self.assertIn("### [SSY-LLR-102] Altitude check ###", requirements[0].text)
        self.assertEqual(requirements[1].text, "Body B.")
        self.assertEqual(requirements[2].text, "Body C.")
        self.assertEqual(requirements[3].text, "Body D.")

    def test_non_requirement_same_or_higher_heading_closes_body(self):
        """Verify non requirement same or higher heading closes body.

        @verifies TW-LLR-150
        """
        text = (
            "## SSY-LLR-101 First\n"
            "Body one.\n"
            "## Appendix\n"
            "Not part of the requirement.\n"
        )
        requirements, _ = parse_markdown_requirements(text.encode(), "requirements/local.md", PATTERN)
        self.assertEqual(len(requirements), 1)
        self.assertEqual(requirements[0].text, "Body one.")

    def test_bom_and_crlf(self):
        """Verify bom and crlf.

        @verifies TW-LLR-150
        """
        raw = "\ufeff## SSY-LLR-101 Title\r\nBody line.\r\n".encode("utf-8")
        requirements, issues = parse_markdown_requirements(raw, "requirements/local.md", PATTERN)
        self.assertEqual(issues, [])
        self.assertEqual(requirements[0].id, "SSY-LLR-101")
        self.assertEqual(requirements[0].text, "Body line.")
        self.assertEqual(requirements[0].source["row"], 1)

    def test_duplicate_ids_and_invalid_utf8(self):
        """Verify duplicate ids and invalid utf8.

        @verifies TW-LLR-150
        """
        text = "## SSY-LLR-101 First\nA\n## SSY-LLR-101 Second\nB\n"
        requirements, _ = parse_markdown_requirements(text.encode(), "requirements/local.md", PATTERN)
        self.assertEqual([r.id for r in requirements], ["SSY-LLR-101", "SSY-LLR-101"])
        self.assertEqual([r.title for r in requirements], ["First", "Second"])
        requirements, issues = parse_markdown_requirements(b"\xff\xfe## SSY-LLR-001\n", "requirements/bad.md", PATTERN)
        self.assertEqual(requirements, [])
        self.assertEqual([(i.code, i.severity) for i in issues], [("INPUT_DECODE_ERROR", "error")])

    def test_id_inside_longer_word_is_not_a_heading_id(self):
        """Verify id inside longer word is not a heading id.

        @verifies TW-LLR-150
        """
        text = "## XSSY-LLR-001 Not an ID\nBody\n## SSY-LLR-001 A real ID\nBody\n"
        requirements, _ = parse_markdown_requirements(text.encode(), "requirements/local.md", PATTERN)
        self.assertEqual([r.id for r in requirements], ["SSY-LLR-001"])


if __name__ == "__main__":
    unittest.main()
