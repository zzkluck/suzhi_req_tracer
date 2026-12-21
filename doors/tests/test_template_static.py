"""Static sanity checks only. These do NOT compile or execute DXL."""

from __future__ import annotations

import unittest
from pathlib import Path


DOORS_DIR = Path(__file__).resolve().parents[1]
TEMPLATE = DOORS_DIR / "export_llr_csv.dxl"


class TemplateStaticTests(unittest.TestCase):
    def setUp(self):
        self.raw = TEMPLATE.read_bytes()
        self.text = self.raw.decode("utf-8")

    def test_source_is_conservative_ascii_with_encoding_pragma(self):
        # All source bytes are ASCII; the output is still encoded as UTF-8.
        self.raw.decode("ascii")
        lines = self.text.splitlines()
        self.assertEqual(lines[0], 'pragma encoding, "UTF-8"')
        self.assertEqual(lines[1], "pragma runLim, 0")
        self.assertIn("UNVERIFIED REFERENCE TEMPLATE", self.text)

    def test_fixed_output_contract(self):
        self.assertIn(
            '"ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified\\r\\n"',
            self.text,
        )
        self.assertIn("csvField(reqId)", self.text)
        self.assertIn('out = out "\\"\\""', self.text)
        self.assertIn("unicodeString(o.(titleAttr))", self.text)
        self.assertIn("unicodeString(o.(textAttr))", self.text)

    def test_bom_and_atomic_publish_recipe(self):
        self.assertIn("write binary partialPath", self.text)
        self.assertIn("(charOf 0xEF) (charOf 0xBB) (charOf 0xBF)", self.text)
        self.assertIn("append(partialPath, CP_UTF8)", self.text)
        self.assertEqual(self.text.count("renameFile(partialPath, outputPath)"), 1)

    def test_read_only_metadata_calls_present(self):
        for token in (
            "moduleVersion(modRef, b)",
            "load(mv, false)",
            "read(modulePath, false)",
            "o.\"Absolute Number\"",
            "identifier(o)",
            "intOf(lastModifiedTime(o))",
            "versionString(moduleVersion(m))",
        ):
            with self.subTest(token=token):
                self.assertIn(token, self.text)

    def test_no_edit_save_unlock_or_database_api_in_code(self):
        # These tokens do not occur even in comments; keep it that way.
        for token in (
            "\nedit(",
            "\nsave(",
            "deleteObject",
            "setAttr",
            "unlock(",
            "ODBC",
            "socket(",
            "system(",
        ):
            with self.subTest(token=token):
                self.assertNotIn(token, self.text)


if __name__ == "__main__":
    unittest.main()
