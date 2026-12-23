"""Optional Doxygen 1.18+ native requirement catalogue generator tests."""

from __future__ import annotations

import hashlib
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

from support import HEADER, run_cli, standard_csv

from traceweave_engine.catalog import (
    CATALOG_HEADER,
    CatalogError,
    generate_catalog,
    read_catalog_snapshot,
    render_catalog,
)


class CatalogRenderingTests(unittest.TestCase):
    def test_every_requirement_is_declared_once_in_sorted_order_and_matches_native_syntax(self):
        """Verify every requirement is declared once in sorted order and matches native syntax.

        @verifies TW-LLR-160
        """
        raw = standard_csv(["SSY-LLR-010", "SSY-LLR-002", "SSY-LLR-001"]).encode("utf-8")
        requirements = read_catalog_snapshot(raw)
        self.assertEqual([r.identifier for r in requirements], ["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-010"])
        output = render_catalog(requirements)
        self.assertIn("// Requirements: 3. Regenerate from the controlled DOORS CSV snapshot.", output)
        self.assertEqual(output.count("/// @requirement "), 3)
        self.assertEqual(output.count("/// @requirement "), len(requirements))
        for rid in ("SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-010"):
            self.assertIn(f"/// @requirement {rid} (Title {rid})\n///\n/// Text for {rid}\n", output)
        # Declaration order is sorted, not CSV row order.
        positions = [output.index(f"/// @requirement {rid} ") for rid in ("SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-010")]
        self.assertEqual(positions, sorted(positions))
        # Pure comments only: no C declarations/braces, only comments and blank lines.
        for line in output.splitlines():
            self.assertTrue(line == "" or line.startswith("//"), line)
        self.assertTrue(output.endswith("\n"))
        self.assertFalse(output.endswith("\n\n"))

    def test_output_deterministic_and_independent_of_input_row_order(self):
        """Verify output deterministic and independent of input row order.

        @verifies TW-LLR-160
        """
        a = standard_csv(["SSY-LLR-003", "SSY-LLR-001", "SSY-LLR-002"]).encode()
        b = standard_csv(["SSY-LLR-002", "SSY-LLR-003", "SSY-LLR-001"]).encode()
        self.assertEqual(render_catalog(read_catalog_snapshot(a)), render_catalog(read_catalog_snapshot(b)))
        self.assertEqual(render_catalog(read_catalog_snapshot(a)), render_catalog(read_catalog_snapshot(a)))

    def test_title_and_body_markup_are_neutralised(self):
        """Verify title and body markup are neutralised.

        @verifies TW-LLR-160
        """
        rows = [
            'SSY-LLR-001,"Alert <script> @foo \\bar","@requirement ROGUE \\satisfies <b>bold</b> & raw*/ text",M,V,1,1,A,2026',
            'SSY-LLR-002,"安全标题 高度6000","第一行\n\n第二行 @endverbatim",M,V,2,2,A,2026',
        ]
        from support import csv_text

        raw = csv_text(rows).encode("utf-8")
        requirements = read_catalog_snapshot(raw)
        first, second = requirements
        self.assertEqual(first.title, 'Alert <script> @foo \\bar')
        output = render_catalog(requirements)
        # Unsafe title is not put into Doxygen's markup-parsed title slot.
        self.assertNotIn("/// @requirement SSY-LLR-001 (", output)
        self.assertIn("/// @requirement SSY-LLR-001\n///\n/// Title: Alert &lt;script&gt; @@foo \\\\bar\n///\n", output)
        # Requirement body: HTML entities, doubled @, doubled backslash. No raw command or tag survives.
        self.assertIn("/// @@requirement ROGUE \\\\satisfies &lt;b&gt;bold&lt;/b&gt; &amp; raw*/ text", output)
        self.assertNotIn("@requirement ROGUE", output.replace("@@requirement ROGUE", ""))
        self.assertNotIn("<script>", output)
        self.assertNotIn("<b>bold</b>", output)
        # Non-ASCII letters are allowed inline; a space in the title is fine. The body's lines are all commented.
        self.assertIn("/// @requirement SSY-LLR-002 (安全标题 高度6000)", output)
        self.assertIn("/// 第一行\n///\n/// 第二行 @@endverbatim", output)
        for line in output.splitlines():
            if "第一行" in line or "第二行" in line:
                self.assertTrue(line.startswith("/// "))

    def test_multiline_crlf_body_and_trailing_blank_lines(self):
        """Verify multiline crlf body and trailing blank lines.

        @verifies TW-LLR-160
        """
        raw = (HEADER + '\r\nSSY-LLR-001,Plain,"line1\r\nline2\r\n\r\n",M,V,1,1,A,2026\r\n').encode("utf-8")
        requirements = read_catalog_snapshot(raw)
        self.assertEqual(requirements[0].text, "line1\r\nline2\r\n\r\n")
        output = render_catalog(requirements)
        self.assertIn("/// @requirement SSY-LLR-001 (Plain)\n///\n/// line1\n/// line2\n", output)
        self.assertNotIn("\r", output)

    def test_ids_only_omits_titles_and_bodies(self):
        """Verify ids only omits titles and bodies.

        @verifies TW-LLR-160
        """
        requirements = read_catalog_snapshot(standard_csv(["SSY-LLR-001", "SSY-LLR-002"]).encode())
        output = render_catalog(requirements, ids_only=True)
        self.assertIn("/// @requirement SSY-LLR-001\n\n/// @requirement SSY-LLR-002\n", output)
        self.assertNotIn("Title SSY-LLR-001", output)
        self.assertNotIn("Text for SSY-LLR-001", output)
        self.assertEqual(output.count("/// @requirement "), 2)

    def test_bom_and_original_csv_hash_unchanged(self):
        """Verify bom and original csv hash unchanged.

        @verifies TW-LLR-160
        """
        raw = b"\xef\xbb\xbf" + standard_csv(["SSY-LLR-001"]).encode("utf-8")
        before = hashlib.sha256(raw).hexdigest()
        requirements = read_catalog_snapshot(raw)
        self.assertEqual([r.identifier for r in requirements], ["SSY-LLR-001"])
        self.assertEqual(before, hashlib.sha256(raw).hexdigest())
        self.assertEqual(tuple(CATALOG_HEADER), tuple(HEADER.split(",")))


class CatalogValidationTests(unittest.TestCase):
    def assertRejected(self, raw: bytes, needle: str):
        with self.assertRaises(CatalogError) as ctx:
            read_catalog_snapshot(raw)
        self.assertIn(needle, str(ctx.exception))

    def test_empty_header_only_and_malformed_snapshots_fail(self):
        """Verify empty header only and malformed snapshots fail.

        @verifies TW-LLR-160
        """
        self.assertRejected(b"", "CSV is empty")
        self.assertRejected(b"\xef\xbb\xbf", "CSV is empty")
        self.assertRejected(b"\r\n", "CSV header row is empty")
        self.assertRejected((HEADER + "\r\n").encode(), "contains no requirement rows")
        self.assertRejected(b"ID,Title,Text\r\nSSY-LLR-001,A,B\r\n", "unexpected CSV header")
        self.assertRejected(b"\xff\xfe", "not valid UTF-8")
        self.assertRejected((HEADER + '\r\nSSY-LLR-001,A,"unterminated\r\n').encode(), "malformed CSV")
        self.assertRejected((HEADER + "\r\nSSY-LLR-001,Only,three\r\n").encode(), "expected 9 columns, got 3")

    def test_invalid_or_empty_ids_fail_closed(self):
        """Verify invalid or empty ids fail closed.

        @verifies TW-LLR-160
        """
        for bad in ("", " SSY-LLR-001", "SSY-LLR-001 ", "SSY LLR 001", "-bad", ".bad", "_bad", "SSY/LLR", "SSY-中文", "A" * 129):
            with self.subTest(bad=bad):
                raw = (HEADER + f'\r\n{bad},Title,Text,M,V,1,1,A,2026\r\n').encode("utf-8")
                with self.assertRaises(CatalogError) as ctx:
                    read_catalog_snapshot(raw)
                self.assertIn("ID", str(ctx.exception))
        # Maximum allowed length 128 is accepted.
        ok = "A" + "b" * 127
        self.assertEqual(read_catalog_snapshot((HEADER + f"\r\n{ok},T,X,M,V,1,1,A,2026\r\n").encode())[0].identifier, ok)

    def test_duplicate_and_casefold_collision_ids_are_rejected(self):
        """Verify duplicate and casefold collision ids are rejected.

        @verifies TW-LLR-160
        """
        self.assertRejected((HEADER + "\r\nSSY-LLR-001,A,B,M,V,1,1,A,2026\r\nSSY-LLR-001,C,D,M,V,2,2,A,2026\r\n").encode(), "duplicate ID 'SSY-LLR-001' at row 2 and row 3")
        self.assertRejected((HEADER + "\r\nSSY-LLR-001,A,B,M,V,1,1,A,2026\r\nssy-llr-001,C,D,M,V,2,2,A,2026\r\n").encode(), "collides case-insensitively")

    def test_control_characters_are_rejected_in_title_and_text(self):
        """Verify control characters are rejected in title and text.

        @verifies TW-LLR-160
        """
        self.assertRejected((HEADER + "\r\nSSY-LLR-001,Bad\x01Title,Text,M,V,1,1,A,2026\r\n").encode(), "disallowed control character U+0001")
        self.assertRejected((HEADER + "\r\nSSY-LLR-001,Title,Bad\x00Text,M,V,1,1,A,2026\r\n").encode(), "disallowed control character U+0000")


class CatalogCliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="traceweave-catalog-test-")
        self.dir = Path(self._tmp.name)
        self.csv = self.dir / "LLR_Snapshot.doors.csv"
        self.good_raw = b"\xef\xbb\xbf" + standard_csv(["SSY-LLR-002", "SSY-LLR-001"]).encode("utf-8")
        self.csv.write_bytes(self.good_raw)

    def tearDown(self):
        self._tmp.cleanup()

    def test_cli_generates_standalone_file_without_modifying_snapshot(self):
        """Verify cli generates standalone file without modifying snapshot.

        @verifies TW-LLR-160
        """
        out = self.dir / "out" / "requirements.dox"
        code, stdout, stderr = run_cli(["generate-doxygen-catalog", "--snapshot", str(self.csv), "--out", str(out)])
        self.assertEqual(code, 0, stderr)
        self.assertEqual(stderr, "")
        self.assertIn("generated 2 requirement declarations", stdout)
        self.assertEqual(self.csv.read_bytes(), self.good_raw)
        self.assertEqual(out.read_text(encoding="utf-8"), render_catalog(read_catalog_snapshot(self.good_raw)))
        self.assertIn("/// @requirement SSY-LLR-001", out.read_text(encoding="utf-8"))
        self.assertNotIn("SSY-LLR-002", self.csv.read_text(encoding="utf-8").split("SSY-LLR-001")[0][:0])
        # The generated catalogue is independent: no C files in its parent were needed/created.
        self.assertEqual(sorted(p.name for p in out.parent.iterdir()), ["requirements.dox"])

    def test_cli_ids_only_and_extension_validation(self):
        """Verify cli ids only and extension validation.

        @verifies TW-LLR-160
        """
        out = self.dir / "ids.dox"
        code, _, stderr = run_cli(["generate-doxygen-catalog", "--snapshot", str(self.csv), "--out", str(out), "--ids-only"])
        self.assertEqual(code, 0, stderr)
        self.assertIn("/// @requirement SSY-LLR-001\n\n/// @requirement SSY-LLR-002\n", out.read_text(encoding="utf-8"))
        bad_out = self.dir / "requirements.txt"
        code, _, stderr = run_cli(["generate-doxygen-catalog", "--snapshot", str(self.csv), "--out", str(bad_out)])
        self.assertEqual(code, 2)
        self.assertIn(".dox extension", stderr)
        self.assertFalse(bad_out.exists())

    def test_cli_refuses_invalid_or_duplicate_snapshot_nonzero_without_output(self):
        """Verify cli refuses invalid or duplicate snapshot nonzero without output.

        @verifies TW-LLR-160
        """
        invalid = self.dir / "invalid.doors.csv"
        invalid.write_text(HEADER + "\r\nBAD/ID,Title,Text,M,V,1,1,A,2026\r\n", encoding="utf-8")
        duplicate = self.dir / "duplicate.doors.csv"
        duplicate.write_text(HEADER + "\r\nSSY-LLR-001,A,B,M,V,1,1,A,2026\r\nSSY-LLR-001,C,D,M,V,2,2,A,2026\r\n", encoding="utf-8")
        for source, needle in ((invalid, "invalid ID"), (duplicate, "duplicate ID")):
            with self.subTest(source=source.name):
                out = self.dir / (source.stem + ".dox")
                code, stdout, stderr = run_cli(["generate-doxygen-catalog", "--snapshot", str(source), "--out", str(out)])
                self.assertEqual(code, 2)
                self.assertEqual(stdout, "")
                self.assertIn(needle, stderr)
                self.assertNotIn("Traceback", stderr)
                self.assertFalse(out.exists())
        out = self.dir / "missing.dox"
        code, _, stderr = run_cli(["generate-doxygen-catalog", "--snapshot", str(self.dir / "missing.csv"), "--out", str(out)])
        self.assertEqual(code, 2)
        self.assertIn("cannot open CSV", stderr)
        self.assertFalse(out.exists())

    def test_cli_refuses_same_input_and_output(self):
        """Verify cli refuses same input and output.

        @verifies TW-LLR-160
        @verifies TW-LLR-161
        """
        same = self.dir / "same.dox"
        same.write_bytes(self.good_raw)
        code, _, stderr = run_cli(["generate-doxygen-catalog", "--snapshot", str(same), "--out", str(same)])
        self.assertEqual(code, 2)
        self.assertIn("must be different files", stderr)
        self.assertEqual(same.read_bytes(), self.good_raw)

    def test_generate_catalog_python_api_returns_count(self):
        """Verify generate catalog python api returns count.

        @verifies TW-LLR-160
        """
        out = self.dir / "api.dox"
        self.assertEqual(generate_catalog(self.csv, out), 2)
        self.assertTrue(out.is_file())

    def test_parity_with_verified_doxygen_trace_generator_when_present(self):
        generator = Path(__file__).resolve().parents[2] / "doxygen" / "tools" / "doors_csv_to_requirement_catalog.py"
        if not generator.is_file():
            self.skipTest("independent doxygen-trace generator not present (standalone engine checkout)")
        spec = importlib.util.spec_from_file_location("_doxygen_trace_catalog_reference", generator)
        self.assertIsNotNone(spec)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
        finally:
            sys.modules.pop(spec.name, None)
        for raw in (self.good_raw, standard_csv(["SSY-LLR-003", "SSY-LLR-001", "SSY-LLR-002"]).encode("utf-8")):
            snapshot = self.dir / "parity.doors.csv"
            snapshot.write_bytes(raw)
            theirs = module.render_catalog(module.read_snapshot(snapshot), ids_only=False)
            ours = render_catalog(read_catalog_snapshot(raw), ids_only=False)
            self.assertEqual(ours, theirs)
            theirs_ids = module.render_catalog(module.read_snapshot(snapshot), ids_only=True)
            self.assertEqual(render_catalog(read_catalog_snapshot(raw), ids_only=True), theirs_ids)


if __name__ == "__main__":
    unittest.main()
