"""Regression tests for the independent red-team findings.

Finding 1 (HIGH): an annotation before an ordinary statement was mis-anchored to
the expression as if it were a declaration (``x = 1;`` -> symbol ``x``), turning
a requirement that should be a gap into a false ``covered`` result.  The
statement forms below must yield UNATTACHED_ANNOTATION, no codeLocations and no
coverage; valid declarations before/after them must keep working.
"""

from __future__ import annotations

import csv
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from support import ENGINE_DIR, FIXED_TIME, build_files, run_cli, scan_source, standard_csv

from traceweave_engine.builder import build_model
from traceweave_engine.config import EngineConfig
from traceweave_engine.cscan import lex_c, next_code_token, parse_declaration
from traceweave_engine.errors import ModelError
from traceweave_engine.exporters import (
    build_trace_csv,
    csv_cell_has_formula_risk,
    protect_csv_cell,
    restore_csv_cell,
)
from traceweave_engine.verify import verify_model


class StatementMisanchorRegressionTests(unittest.TestCase):
    # Every entry is a non-declaration statement that used to be accepted (or
    # could plausibly be accepted) by the old permissive fallback branches.
    STATEMENTS = [
        "x = 1;",
        "x = 1",
        "x += 1;",
        "x -= 1;",
        "x *= 2;",
        "x /= 2;",
        "x %= 2;",
        "x <<= 1;",
        "x >>= 1;",
        "x &= mask;",
        "x |= mask;",
        "x ^= mask;",
        "x++;",
        "++x;",
        "x--;",
        "--x;",
        "x.y++;",
        "x->y++;",
        "a[0]++;",
        "obj.reset();",
        "obj->reset();",
        "p->next();",
        'LOG("hi");',
        "LOG();",
        "helper();",
        "helper(1, 2);",
        "foo(bar);",
        "foo(bar());",
        "foo().bar();",
        "foo(1) + bar(2);",
        "retry:",
        "retry: x = 1;",
        "arr[i] = 1;",
        "p->x = 1;",
        "obj.field = 1;",
        "x.y = 1;",
        "x = y + 1;",
        "x = foo(1);",
        "a + b;",
        "a / b;",
        "a * b;",
        "a & b;",
        "a && b;",
        "a && foo();",
        "a * foo();",
        "x * y;",
        "p & mask;",
        "a || b;",
        "a < b;",
        "a > b;",
        "a == b;",
        "a != b;",
        "a ? b : c;",
        "a, b;",
        "(x);",
        "(x) = 1;",
        "*p = 1;",
        "(*fp)();",
        "std::move(x);",
        "ns::foo();",
        'printf("hi");',
        "puts(s);",
        'static_assert(true, "x");',
        "sizeof(int);",
        "sizeof x;",
        "new Foo();",
        "delete p;",
        "throw x;",
        "return x;",
        "if (x) y();",
        "while (x) y();",
        "for (;;) x++;",
        "switch (x) {}",
        "do x++; while (0);",
        "goto retry;",
        "break;",
        "continue;",
        "x = (int)y;",
        "x = static_cast<int>(y);",
        "static_cast<int>(x);",
        "x = a * b;",
        "a += b * c;",
        "x = y[0];",
        "x = y.z;",
        "(*obj.fp)();",
        "obj.fp();",
        "obj->fp();",
        "(*fp) = handler;",
        "handler = &foo;",
    ]

    def test_redteam_repro_statements_are_not_declarations(self):
        """The six exact repros: parse_declaration must return None at the statement.

        @verifies TW-LLR-148
        @verifies TW-LLR-161
        """
        for statement in ["x = 1;", "x++;", "obj.reset();", 'LOG("hi");', "helper();", "retry:"]:
            with self.subTest(statement=statement):
                source = "void f(void) {\n    " + statement + "\n}\n"
                lexed = lex_c(source)
                # First code token inside the body is the start of the statement.
                brace = next(i for i, t in enumerate(lexed.tokens) if t.text == "{")
                self.assertIsNone(parse_declaration(lexed.tokens, source, brace + 1))

    def test_exact_redteam_repros_become_unattached_issue_and_gap(self):
        """Verify exact redteam repros become unattached issue and gap.

        @verifies TW-LLR-148
        @verifies TW-LLR-154
        @verifies TW-LLR-161
        """
        for statement in ["x = 1;", "x++;", "obj.reset();", 'LOG("hi");', "helper();", "retry:"]:
            with self.subTest(statement=statement):
                source = "void f(void) {\n    /// @satisfies SSY-LLR-002\n    " + statement + "\n}\n"
                model = scan_source(source, ids=["SSY-LLR-001", "SSY-LLR-002"])
                self.assertEqual(model["codeLocations"], [], "statement annotation must create no location")
                self.assertEqual(model["orphans"], [])
                self.assertEqual([(i["code"], i["severity"], i["file"], i["line"], i["requirementId"]) for i in model["issues"]], [
                    ("UNATTACHED_ANNOTATION", "warning", "src/sample.c", 2, "SSY-LLR-002")
                ])
                self.assertEqual(model["stats"], {
                    "requirements": 2,
                    "covered": 0,
                    "gaps": 2,
                    "coveragePct": 0.0,
                    "validLocations": 0,
                    "orphanReferences": 0,
                    "totalAnnotations": 0,
                    "issues": 1,
                })
                self.assertEqual([g["requirementId"] for g in model["gaps"]], ["SSY-LLR-001", "SSY-LLR-002"])

    def test_broad_statement_corpus_never_creates_a_location(self):
        """Verify broad statement corpus never creates a location.

        @verifies TW-LLR-148
        @verifies TW-LLR-161
        """
        for statement in self.STATEMENTS:
            with self.subTest(statement=statement):
                source = "void f(void) {\n    /// @satisfies SSY-LLR-002\n    " + statement + "\n}\n"
                model = scan_source(source, ids=["SSY-LLR-001", "SSY-LLR-002"])
                self.assertEqual(model["codeLocations"], [], f"mis-anchored statement: {statement!r}")
                self.assertEqual([i["code"] for i in model["issues"]], ["UNATTACHED_ANNOTATION"])
                self.assertEqual(model["stats"]["covered"], 0)
                self.assertIn("SSY-LLR-002", [g["requirementId"] for g in model["gaps"]])

    def test_statement_in_same_comment_group_as_tag_is_rejected(self):
        """Verify statement in same comment group as tag is rejected.

        @verifies TW-LLR-148
        @verifies TW-LLR-161
        """
        cases = [
            "/** @satisfies SSY-LLR-002 */\n    x = 1;\n",
            "/// Documentation.\n    /// @satisfies SSY-LLR-002\n    obj.reset();\n",
            "/*! @brief A statement. @satisfies SSY-LLR-002 */\n    LOG(\"hi\");\n",
            "// \\satisfies SSY-LLR-002\n    helper();\n",
            "// at satisfies SSY-LLR-002\n    ++count;\n",
        ]
        for body in cases:
            with self.subTest(body=body):
                model = scan_source("void f(void) {\n    " + body + "}\n", ids=["SSY-LLR-001", "SSY-LLR-002"])
                self.assertEqual(model["codeLocations"], [])
                self.assertEqual([i["code"] for i in model["issues"]], ["UNATTACHED_ANNOTATION"])

    def test_statement_rejection_does_not_hide_the_next_real_declaration(self):
        """Verify statement rejection does not hide the next real declaration.

        @verifies TW-LLR-148
        @verifies TW-LLR-161
        """
        source = (
            "void f(void) {\n"
            "    /// @satisfies SSY-LLR-002\n"
            "    x = 1;\n"
            "}\n"
            "/** @satisfies SSY-LLR-001 */\n"
            "int good_anchor(void);\n"
        )
        model = scan_source(source, ids=["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual([(l["requirementId"], l["symbol"], l["status"], l["anchorLine"]) for l in model["codeLocations"]], [("SSY-LLR-001", "good_anchor", "linked", 6)])
        self.assertEqual([(i["code"], i["line"], i["requirementId"]) for i in model["issues"]], [("UNATTACHED_ANNOTATION", 2, "SSY-LLR-002")])
        self.assertEqual(model["stats"]["covered"], 1)
        self.assertEqual([g["requirementId"] for g in model["gaps"]], ["SSY-LLR-002"])

    def test_valid_declarations_around_statements_still_anchor(self):
        """Verify valid declarations around statements still anchor.

        @verifies TW-LLR-148
        @verifies TW-LLR-161
        """
        declarations = [
            ("int global_value;", "global_value"),
            ("static const uint32_t table[MAX] = {1, 2, 3};", "table"),
            ("static int (*handler)(int) = 0;", "handler"),
            ("typedef struct Node { int v; } Node_t;", "Node_t"),
            ("#define MAX_ITEMS 10", "MAX_ITEMS"),
            ("int good_function(int x) { return x; }", "good_function"),
            ("static int good_proto(void);", "good_proto"),
        ]
        for declaration, symbol in declarations:
            with self.subTest(declaration=declaration):
                model = scan_source("/** @satisfies SSY-LLR-002 */\n" + declaration + "\n", ids=["SSY-LLR-001", "SSY-LLR-002"])
                self.assertEqual([(l["symbol"], l["status"]) for l in model["codeLocations"]], [(symbol, "linked")])
                self.assertEqual(model["issues"], [])
                self.assertEqual(model["stats"]["covered"], 1)

    def test_expression_using_a_type_like_identifier_does_not_steal_real_annotations(self):
        """Verify expression using a type like identifier does not steal real annotations.

        @verifies TW-LLR-148
        @verifies TW-LLR-161
        """
        # Valid annotated functions remain anchored after locals/statements with similar syntax.
        source = (
            "static int state_value;\n"
            "int update_state(int x)\n"
            "{\n"
            "    state_value = x;\n"
            "    state_value++;\n"
            "    return state_value;\n"
            "}\n"
            "/** @satisfies SSY-LLR-002 */\n"
            "int traced_function(void) { return update_state(1); }\n"
        )
        model = scan_source(source, ids=["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual([(l["requirementId"], l["symbol"]) for l in model["codeLocations"]], [("SSY-LLR-002", "traced_function")])
        self.assertEqual(model["issues"], [])

    def test_unambiguous_local_declarations_inside_a_function_still_anchor(self):
        """Verify unambiguous local declarations inside a function still anchor.

        @verifies TW-LLR-148
        @verifies TW-LLR-161
        """
        declarations = {
            "int local = 1;": "local",
            "unsigned long count = 0;": "count",
            'const char *name = "x";': "name",
            "static int *ptr = 0;": "ptr",
            "struct Foo *p = 0;": "p",
            "auto value = compute();": "value",
            "uint32_t plain;": "plain",
            "Foo object{1};": "object",
            "const MyType *p = 0;": "p",
        }
        for declaration, symbol in declarations.items():
            with self.subTest(declaration=declaration):
                model = scan_source(
                    "void f(void) {\n/// @satisfies SSY-LLR-002\n" + declaration + "\n}\n",
                    ids=["SSY-LLR-001", "SSY-LLR-002"],
                )
                self.assertEqual([(l["symbol"], l["requirementId"], l["status"]) for l in model["codeLocations"]], [(symbol, "SSY-LLR-002", "linked")])
                self.assertEqual(model["issues"], [])


class CsvFormulaInjectionRegressionTests(unittest.TestCase):
    """Finding 2 (MEDIUM): spreadsheet formula injection / CWE-1236 in export-csv."""

    RISKY = [
        "=1+1",
        "=HYPERLINK(\"http://evil.invalid\")",
        "+SUM(A1:A9)",
        "-2+3",
        "-cmd|' /C calc'!A0",
        "@SUM(1,2)",
        "\t=1+1",
        "\r=cmd",
        "\n=cmd",
        "  =1+1",
        "\t +cmd",
        "\u000b@evil",
    ]
    SAFE = ["", "Title", "SSY-LLR-001", "normal - dash", "a=b", "user@example.invalid", "'already apostrophe", "''two"]

    def test_cell_guard_and_inverse_cover_all_dangerous_prefixes(self):
        """Verify cell guard and inverse cover all dangerous prefixes.

        @verifies TW-LLR-157
        @verifies TW-LLR-161
        """
        for original in self.RISKY:
            with self.subTest(original=original):
                self.assertTrue(csv_cell_has_formula_risk(original))
                protected = protect_csv_cell(original)
                self.assertEqual(protected, "'" + original)
                self.assertFalse(csv_cell_has_formula_risk(protected))
                self.assertEqual(restore_csv_cell(protected), original)
        for original in self.SAFE:
            with self.subTest(original=original):
                protected = protect_csv_cell(original)
                self.assertEqual(restore_csv_cell(protected), original)
                if original.startswith("'"):
                    self.assertEqual(protected, "'" + original)
                else:
                    self.assertEqual(protected, original)
                    self.assertFalse(csv_cell_has_formula_risk(original))
        # Guarding is idempotent only through the documented inverse.
        self.assertEqual(restore_csv_cell(protect_csv_cell("'=1+1")), "'=1+1")
        self.assertEqual(protect_csv_cell("'=1+1"), "''=1+1")

    def _dangerous_model(self):
        model = build_files({
            "requirements/llr.doors.csv": standard_csv(["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003"]),
            "src/x.c": "/** @satisfies SSY-LLR-001 */\nint x(void);\n",
        })
        model["requirements"][0]["title"] = "=1+1"
        model["requirements"][0]["source"]["module"] = "@SUM(1,2)"
        model["requirements"][0]["source"]["moduleVersion"] = "\t=cmd"
        model["requirements"][1]["title"] = "+SUM(A1:A9)"
        model["requirements"][1]["source"]["module"] = "  -2+3"
        model["requirements"][2]["title"] = "@HYPERLINK(\"http://evil.invalid\")"
        model["requirements"][2]["source"]["moduleVersion"] = "\r=evil"
        titles = {req["id"]: req["title"] for req in model["requirements"]}
        for gap in model["gaps"]:
            gap["title"] = titles[gap["requirementId"]]
        self.assertEqual(verify_model(model), [])
        return model

    def test_export_csv_never_emits_formula_cells_and_is_reversible(self):
        """Verify export csv never emits formula cells and is reversible.

        @verifies TW-LLR-157
        @verifies TW-LLR-161
        """
        model = self._dangerous_model()
        with tempfile.TemporaryDirectory(prefix="traceweave-redteam-csv-") as tmp:
            model_path = Path(tmp) / "model.json"
            out = Path(tmp) / "trace.csv"
            model_path.write_text(json.dumps(model, ensure_ascii=False), encoding="utf-8")
            code, stdout, stderr = run_cli(["export-csv", "--model", str(model_path), "--out", str(out)])
            self.assertEqual(code, 0, stderr)
            self.assertIn("3 requirement rows", stdout)
            raw = out.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
        header, *body = rows
        for row in rows:
            for cell in row:
                self.assertFalse(csv_cell_has_formula_risk(cell), f"unguarded formula-like CSV cell: {cell!r}")
        row1, row2, row3 = body
        self.assertEqual(row1[1], "'=1+1")
        self.assertEqual(row1[2], "'@SUM(1,2)")
        self.assertEqual(row1[3], "'\t=cmd")
        self.assertEqual(row2[1], "'+SUM(A1:A9)")
        self.assertEqual(row2[2], "'  -2+3")
        self.assertEqual(row3[1], "'@HYPERLINK(\"http://evil.invalid\")")
        self.assertEqual(row3[3], "'\r=evil")
        # Evidence generated by the engine starts with '@' too; it is guarded consistently.
        self.assertTrue(row1[9].startswith("'@satisfies SSY-LLR-001"))
        # The CSV is a lossless presentation encoding: stripping the documented guard recovers the model text.
        self.assertEqual(restore_csv_cell(row1[1]), model["requirements"][0]["title"])
        self.assertEqual(restore_csv_cell(row1[2]), "@SUM(1,2)")
        self.assertEqual(restore_csv_cell(row1[3]), "\t=cmd")
        self.assertEqual(restore_csv_cell(row2[1]), "+SUM(A1:A9)")
        self.assertEqual(restore_csv_cell(row2[2]), "  -2+3")
        self.assertEqual(restore_csv_cell(row3[1]), model["requirements"][2]["title"])
        self.assertEqual(restore_csv_cell(row3[3]), "\r=evil")
        self.assertEqual(restore_csv_cell(row1[9]), "@satisfies SSY-LLR-001")
        # The canonical JSON model is never altered by the presentation guard.
        self.assertEqual(model["requirements"][0]["title"], "=1+1")
        self.assertEqual(model["codeLocations"][0]["evidence"], "@satisfies SSY-LLR-001")

    def test_trace_csv_function_applies_same_guard_to_all_cells(self):
        """Verify trace csv function applies same guard to all cells.

        @verifies TW-LLR-157
        @verifies TW-LLR-161
        """
        model = self._dangerous_model()
        text = build_trace_csv(model)
        rows = list(csv.reader(io.StringIO(text, newline="")))
        self.assertTrue(all(not csv_cell_has_formula_risk(cell) for row in rows for cell in row))
        self.assertEqual(rows[0], ["Requirement ID", "Title", "Module", "Module Version", "Coverage", "Code Location Count", "Code Files", "Symbols", "Code Locations", "Evidence", "UIDs", "Source File", "Source Row", "Gap Reason"])
        self.assertEqual(rows[1][1], "'=1+1")


class StrictJsonAndNumericRegressionTests(unittest.TestCase):
    """Finding 3 (MEDIUM): NaN/Infinity/overflow and oversized integers must be rejected cleanly."""

    def setUp(self):
        self.model = build_files({
            "requirements/llr.doors.csv": standard_csv(["SSY-LLR-001"]),
            "src/x.c": "/** @satisfies SSY-LLR-001 */\nint x(void);\n",
        })
        self.text = json.dumps(self.model, ensure_ascii=False, indent=2)
        self.assertEqual(self.text.count('"coveragePct": 100.0'), 1)
        self._tmp = tempfile.TemporaryDirectory(prefix="traceweave-redteam-json-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def payload(self, token: str) -> str:
        return self.text.replace('"coveragePct": 100.0', '"coveragePct": ' + token)

    def test_verify_model_rejects_nonfinite_in_memory_numbers(self):
        """Verify verify model rejects nonfinite in memory numbers.

        @verifies TW-LLR-156
        @verifies TW-LLR-161
        """
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(bad=bad):
                model = json.loads(self.text)
                model["stats"]["coveragePct"] = bad
                errors = verify_model(model)
                self.assertTrue(any(error.startswith("stats.coveragePct: stored") for error in errors), errors)
                model = json.loads(self.text)
                model["stats"]["covered"] = bad
                self.assertTrue(any(error.startswith("stats.covered:") for error in verify_model(model)))

    def test_load_model_rejects_all_nonfinite_tokens_and_overflow(self):
        """Verify load model rejects all nonfinite tokens and overflow.

        @verifies TW-LLR-156
        @verifies TW-LLR-161
        """
        for token in ("NaN", "Infinity", "-Infinity", "1e999", "-1e999", "1e309"):
            with self.subTest(token=token):
                path = self.tmp / "bad.json"
                path.write_text(self.payload(token), encoding="utf-8")
                with self.assertRaises(ModelError) as ctx:
                    load_model_from_path(path)
                self.assertIn("not valid strict JSON", str(ctx.exception))
                self.assertIn("non-finite", str(ctx.exception))
        for token in ("9" * 4301, "-" + "9" * 4301, "1" + "0" * 5000):
            with self.subTest(digits=len(token)):
                path = self.tmp / "huge.json"
                path.write_text(self.payload(token), encoding="utf-8")
                with self.assertRaises(ModelError) as ctx:
                    load_model_from_path(path)
                self.assertIn("not valid strict JSON", str(ctx.exception))
                self.assertIn("integer literal", str(ctx.exception))

    def test_verify_cli_rejects_nan_and_huge_integer_without_traceback(self):
        """Verify verify cli rejects nan and huge integer without traceback.

        @verifies TW-LLR-156
        @verifies TW-LLR-159
        @verifies TW-LLR-161
        """
        cases = [
            ("NaN", "non-finite JSON number 'NaN'"),
            ("Infinity", "non-finite JSON number 'Infinity'"),
            ("-Infinity", "non-finite JSON number '-Infinity'"),
            ("1e999", "non-finite JSON number '1e999'"),
            ("9" * 4301, "integer literal has 4301 digits"),
        ]
        for token, needle in cases:
            with self.subTest(token=token[:20]):
                path = self.tmp / "bad.json"
                path.write_text(self.payload(token), encoding="utf-8")
                code, stdout, stderr = run_cli(["verify", "--model", str(path)])
                self.assertEqual(code, 2)
                self.assertEqual(stdout, "")
                self.assertNotIn("Traceback", stderr)
                self.assertNotIn("OK:", stderr)
                self.assertIn("not valid strict JSON", stderr)
                self.assertIn(needle, stderr)

    def test_exports_and_invalid_config_reject_nonfinite_without_writing(self):
        """Verify exports and invalid config reject nonfinite without writing.

        @verifies TW-LLR-156
        @verifies TW-LLR-161
        """
        bad_model = self.tmp / "nan-model.json"
        bad_model.write_text(self.payload("NaN"), encoding="utf-8")
        for command in ("export-csv", "export-html"):
            out = self.tmp / f"{command}.out"
            code, stdout, stderr = run_cli([command, "--model", str(bad_model), "--out", str(out)])
            self.assertEqual(code, 2)
            self.assertEqual(stdout, "")
            self.assertFalse(out.exists())
            self.assertIn("not valid strict JSON", stderr)
            self.assertNotIn("Traceback", stderr)
        workspace = self.tmp / "ws"
        workspace.mkdir()
        (workspace / "traceweave.json").write_text('{"name": "x", "unknownHuge": ' + "9" * 5000 + "}", encoding="utf-8")
        out = self.tmp / "built.json"
        code, stdout, stderr = run_cli(["build", "--workspace", str(workspace), "--out", str(out)])
        self.assertEqual(code, 2)
        self.assertFalse(out.exists())
        self.assertIn("not valid strict JSON", stderr)
        self.assertIn("integer literal", stderr)
        self.assertNotIn("Traceback", stderr)

    def test_finite_json_numbers_and_duplicate_free_model_still_accepted(self):
        """Verify finite json numbers and duplicate free model still accepted.

        @verifies TW-LLR-156
        @verifies TW-LLR-161
        """
        path = self.tmp / "good.json"
        path.write_text(self.text, encoding="utf-8")
        loaded = load_model_from_path(path)
        self.assertEqual(verify_model(loaded), [])
        code, stdout, stderr = run_cli(["verify", "--model", str(path)])
        self.assertEqual(code, 0, stderr)
        self.assertIn("OK:", stdout)


class BinaryAndSymlinkBoundaryRegressionTests(unittest.TestCase):
    """Finding 4 (LOW): whole-file NUL detection and no following file symlinks."""

    def test_nul_after_8192_bytes_skips_entire_code_file(self):
        """Verify nul after 8192 bytes skips entire code file.

        @verifies TW-LLR-151
        @verifies TW-LLR-161
        """
        valid_prefix = b"/** @satisfies SSY-LLR-001 */\nint should_be_skipped(void);\n"
        # The only NUL is well past the old 8192-byte prefix; the first 8192 bytes
        # look like perfectly ordinary C (valid header + spaces).
        raw = valid_prefix + b" " * 9000 + b"\x00TRAILING"
        self.assertNotIn(b"\x00", raw[:8192])
        self.assertIn(b"\x00", raw[8192:])
        model = build_files({
            "requirements/llr.doors.csv": standard_csv(["SSY-LLR-001"]),
            "src/nul_late.c": raw,
        })
        self.assertEqual(model["sources"]["codeFiles"], [])
        self.assertEqual(model["codeContents"], {})
        self.assertEqual(model["codeLocations"], [])
        self.assertEqual(model["issues"], [])
        self.assertEqual(model["stats"]["covered"], 0)
        self.assertEqual([g["requirementId"] for g in model["gaps"]], ["SSY-LLR-001"])
        self.assertIn("should_be_skipped", raw.decode("utf-8", errors="ignore"))
        self.assertNotIn("should_be_skipped", json.dumps(model))

    def test_control_ratio_is_measured_over_whole_file_not_prefix(self):
        """Verify control ratio is measured over whole file not prefix.

        @verifies TW-LLR-151
        @verifies TW-LLR-161
        """
        # No NUL; the first 8192 bytes are benign text, while control bytes
        # dominate the whole payload (>30%), so the old prefix-only ratio
        # missed this file but whole-file binary detection must skip it.
        raw = b"// " + b"a" * 9000 + b"\n" + b"\x01\x02\x03" * 40000
        self.assertGreater(sum(1 for b in raw if b < 9 or 14 <= b < 32) / len(raw), 0.30)
        self.assertFalse(any(b < 9 or 14 <= b < 32 for b in raw[:8192]))
        model = build_files({
            "requirements/llr.doors.csv": standard_csv(["SSY-LLR-001"]),
            "src/control_tail.c": raw,
        })
        self.assertEqual(model["sources"]["codeFiles"], [])
        self.assertEqual(model["codeContents"], {})

    def test_large_nul_free_whitespace_padding_is_still_scanned(self):
        """Verify large nul free whitespace padding is still scanned.

        @verifies TW-LLR-151
        @verifies TW-LLR-161
        """
        raw = b" " * 9000 + b"/** @satisfies SSY-LLR-001 */\nint spaced_real(void);\n"
        model = build_files({
            "requirements/llr.doors.csv": standard_csv(["SSY-LLR-001"]),
            "src/spaced.c": raw.decode("ascii"),
        })
        self.assertEqual([entry["file"] for entry in model["sources"]["codeFiles"]], ["src/spaced.c"])
        self.assertEqual([(l["symbol"], l["requirementId"], l["status"]) for l in model["codeLocations"]], [("spaced_real", "SSY-LLR-001", "linked")])
        self.assertEqual(model["codeContents"]["src/spaced.c"], raw.decode("ascii"))
        self.assertEqual(model["issues"], [])

    def test_nul_after_8192_in_snapshot_and_markdown_skips_them(self):
        """Verify nul after 8192 in snapshot and markdown skips them.

        @verifies TW-LLR-151
        @verifies TW-LLR-161
        """
        csv_raw = standard_csv(["SSY-LLR-009"]).encode("utf-8") + b" " * 9000 + b"\x00"
        md_raw = b"## SSY-LLR-008 Markdown\nBody\n" + b" " * 9000 + b"\x00"
        model = build_files({
            "requirements/bad.doors.csv": csv_raw,
            "requirements/bad.md": md_raw,
        })
        self.assertEqual(model["requirements"], [])
        self.assertEqual(model["sources"]["codeFiles"], [])
        self.assertEqual(model["sources"]["doorsSnapshots"], [])
        self.assertEqual(model["sources"]["markdownDocuments"], [])
        self.assertEqual(model["codeLocations"], [])
        self.assertEqual(model["stats"]["requirements"], 0)
        self.assertEqual(model["stats"]["issues"], 0)
        self.assertNotIn("SSY-LLR-009", json.dumps(model))
        self.assertNotIn("SSY-LLR-008", json.dumps(model))

    def test_file_symlinks_are_never_read_or_emitted(self):
        if not hasattr(os, "symlink"):
            self.skipTest("platform has no symlink support")
        with tempfile.TemporaryDirectory(prefix="traceweave-redteam-link-") as tmp:
            base = Path(tmp)
            workspace = base / "ws"
            outside = base / "outside"
            (workspace / "requirements").mkdir(parents=True)
            (workspace / "src").mkdir()
            outside.mkdir()
            (workspace / "requirements" / "llr.doors.csv").write_text(standard_csv(["SSY-LLR-001"]), encoding="utf-8")
            (workspace / "src" / "real.c").write_text("/** @satisfies SSY-LLR-001 */\nint real_symbol(void);\n", encoding="utf-8")
            secret_c = outside / "secret.c"
            secret_c.write_text("/** @satisfies SSY-LLR-001, SSY-LLR-666 */\nint TOP_SECRET_leaked_symbol(void);\n", encoding="utf-8")
            secret_csv = outside / "secret.doors.csv"
            secret_csv.write_text(standard_csv(["SSY-LLR-666"]), encoding="utf-8")
            secret_md = outside / "secret.md"
            secret_md.write_text("## SSY-LLR-777 Outside requirement\nTOP_SECRET body\n", encoding="utf-8")
            os.symlink(str(secret_c), str(workspace / "src" / "link.c"))
            os.symlink(str(secret_csv), str(workspace / "requirements" / "evil.doors.csv"))
            os.symlink(str(secret_md), str(workspace / "requirements" / "evil.md"))
            # A symlinked directory tree must remain skipped as well.
            (workspace / "outside_dir_link").symlink_to(outside, target_is_directory=True)
            model = build_model(workspace, EngineConfig(name="symlink-test"), generated_at=FIXED_TIME)
            dumped = json.dumps(model, ensure_ascii=False)
            self.assertEqual([entry["file"] for entry in model["sources"]["codeFiles"]], ["src/real.c"])
            self.assertEqual(list(model["codeContents"]), ["src/real.c"])
            self.assertEqual([entry["file"] for entry in model["sources"]["doorsSnapshots"]], ["requirements/llr.doors.csv"])
            self.assertEqual(model["sources"]["markdownDocuments"], [])
            self.assertEqual([(l["symbol"], l["requirementId"]) for l in model["codeLocations"]], [("real_symbol", "SSY-LLR-001")])
            self.assertEqual([r["id"] for r in model["requirements"]], ["SSY-LLR-001"])
            self.assertEqual(model["issues"], [])
            for secret in ("TOP_SECRET", "secret", "SSY-LLR-666", "SSY-LLR-777"):
                self.assertNotIn(secret, dumped)
            self.assertEqual(verify_model(model), [])


class FifoNonBlockingRegressionTests(unittest.TestCase):
    """RT-08 (LOW): opening a FIFO must not block before fstat rejects it as non-regular."""

    def setUp(self):
        if os.name != "posix" or not hasattr(os, "mkfifo"):
            self.skipTest("POSIX FIFO support required")
        self._tmp = tempfile.TemporaryDirectory(prefix="tw-fifo-")
        self.root = Path(self._tmp.name)
        self.workspace = self.root / "ws"
        (self.workspace / "requirements").mkdir(parents=True)
        (self.workspace / "src").mkdir()
        (self.workspace / "requirements" / "llr.doors.csv").write_text(standard_csv(["SSY-LLR-001"]), encoding="utf-8")
        (self.workspace / "src" / "real.c").write_text(
            "/** @satisfies SSY-LLR-001 */\nint real_symbol(void);\n", encoding="utf-8"
        )

    def tearDown(self):
        if getattr(self, "_tmp", None) is not None:
            self._tmp.cleanup()

    def test_fifo_without_writer_build_twice_fast_with_file_read_error(self):
        fifo = self.workspace / "src" / "pipe.c"
        os.mkfifo(str(fifo))  # deliberately no writer process or thread
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ENGINE_DIR)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        outputs = []
        for run in (1, 2):
            out = self.root / f"model-{run}.json"
            started = time.monotonic()
            result = subprocess.run(
                [
                    sys.executable, "-m", "traceweave_engine", "build",
                    "--workspace", str(self.workspace), "--out", str(out),
                    "--generated-at", FIXED_TIME,
                ],
                env=env, capture_output=True, text=True, timeout=10,
            )
            elapsed = time.monotonic() - started
            with self.subTest(run=run, elapsed=elapsed):
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                self.assertIn("1 covered (100.0%)", result.stdout)
                self.assertIn("1 issue(s)", result.stdout)
                self.assertLess(elapsed, 5.0, f"build blocked on FIFO ({elapsed:.3f}s)")
                self.assertTrue(out.is_file())
                outputs.append(out.read_bytes())
            model = json.loads(outputs[-1])
            self.assertEqual(model["stats"], {
                "requirements": 1, "covered": 1, "gaps": 0, "coveragePct": 100.0,
                "validLocations": 1, "orphanReferences": 0, "totalAnnotations": 1, "issues": 1,
            })
            self.assertEqual([entry["file"] for entry in model["sources"]["codeFiles"]], ["src/real.c"])
            self.assertEqual(list(model["codeContents"]), ["src/real.c"])
            self.assertNotIn("src/pipe.c", model["codeContents"])
            self.assertEqual([(l["symbol"], l["requirementId"], l["status"]) for l in model["codeLocations"]], [("real_symbol", "SSY-LLR-001", "linked")])
            self.assertEqual([(i["id"], i["severity"], i["code"], i["file"], i["line"], i["requirementId"]) for i in model["issues"]], [
                ("ISSUE-0001", "error", "FILE_READ_ERROR", "src/pipe.c", None, None)
            ])
            self.assertIn("not a regular file; skipped", model["issues"][0]["message"])
            self.assertEqual(verify_model(model), [])
        # Regular-file processing is deterministic and the FIFO never contributes bytes.
        self.assertEqual(outputs[0], outputs[1])

    def test_unix_socket_special_file_is_rejected_without_blocking(self):
        if not hasattr(socket, "AF_UNIX"):
            self.skipTest("platform has no AF_UNIX sockets")
        socket_path = self.workspace / "src" / "ipc.c"
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            listener.bind(str(socket_path))
            started = time.monotonic()
            model = build_model(self.workspace, EngineConfig(name="socket-test"), generated_at=FIXED_TIME)
            elapsed = time.monotonic() - started
        finally:
            listener.close()
        self.assertLess(elapsed, 5.0, f"build blocked on socket file ({elapsed:.3f}s)")
        self.assertEqual([entry["file"] for entry in model["sources"]["codeFiles"]], ["src/real.c"])
        self.assertEqual(list(model["codeContents"]), ["src/real.c"])
        self.assertEqual([(i["severity"], i["code"], i["file"], i["line"]) for i in model["issues"]], [("error", "FILE_READ_ERROR", "src/ipc.c", None)])
        self.assertEqual(model["stats"]["issues"], 1)
        self.assertEqual(verify_model(model), [])


def load_model_from_path(path: Path):
    from traceweave_engine.modelio import load_model

    return load_model(path)


if __name__ == "__main__":
    unittest.main()
