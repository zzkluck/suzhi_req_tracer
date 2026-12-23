"""CLI subcommands, config resolution, and CSV/HTML exporters (stdlib unittest)."""

from __future__ import annotations

import copy
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from support import FIXED_TIME, HEADER, build_files, csv_text, run_cli, standard_csv

from traceweave_engine import SCHEMA_VERSION
from traceweave_engine.config import DEFAULT_EXTENSIONS, EngineConfig, load_config, with_overrides
from traceweave_engine.exporters import CSV_COLUMNS, build_audit_html, build_trace_csv
from traceweave_engine.verify import verify_model


def _materialize(root: Path, files: dict) -> None:
    for relative, content in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8", newline="")


class CliBuildTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="traceweave-cli-test-")
        self.root = Path(self._tmp.name) / "project"
        self.root.mkdir()
        self.out_dir = Path(self._tmp.name) / "out"
        _materialize(self.root, {
            "requirements/llr.doors.csv": standard_csv(["SSY-LLR-001", "SSY-LLR-002"]),
            "src/sample.c": "/** @satisfies SSY-LLR-001 */\nint sample(void);\n",
        })

    def tearDown(self):
        self._tmp.cleanup()

    def test_build_writes_verified_contract_model_and_out_dirs(self):
        """Verify build writes verified contract model and out dirs.

        @verifies TW-LLR-152
        @verifies TW-LLR-159
        """
        out = self.out_dir / "nested" / "model.json"
        code, stdout, stderr = run_cli(["build", "--workspace", str(self.root), "--out", str(out), "--generated-at", FIXED_TIME])
        self.assertEqual(code, 0, stderr)
        self.assertEqual(stderr, "")
        self.assertTrue(out.is_file())
        model = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(verify_model(model), [])
        self.assertEqual(model["schemaVersion"], SCHEMA_VERSION)
        self.assertEqual(model["generatedAt"], FIXED_TIME)
        self.assertEqual(model["project"]["name"], "project")
        self.assertNotIn("demo", model)
        self.assertEqual(model["stats"]["requirements"], 2)
        self.assertEqual(model["stats"]["covered"], 1)
        self.assertEqual(model["stats"]["gaps"], 1)
        self.assertIn("Built traceweave/v1 model", stdout)
        self.assertIn("not verification", stdout)
        # Pretty printed, literal UTF-8, single final newline.
        raw = out.read_text(encoding="utf-8")
        self.assertTrue(raw.endswith("}\n"))
        self.assertTrue(raw.startswith('{\n  "schemaVersion": "traceweave/v1",\n  "project": {'))
        self.assertEqual(raw, json.dumps(model, ensure_ascii=False, indent=2) + "\n")

    def test_demo_flag_is_explicit_and_only_adds_true_marker(self):
        """Verify demo flag is explicit and only adds true marker.

        @verifies TW-LLR-152
        @verifies TW-LLR-159
        """
        plain = self.out_dir / "plain.json"
        demo = self.out_dir / "demo.json"
        self.assertEqual(run_cli(["build", "--workspace", str(self.root), "--out", str(plain), "--generated-at", FIXED_TIME])[0], 0)
        self.assertEqual(run_cli(["build", "--workspace", str(self.root), "--out", str(demo), "--generated-at", FIXED_TIME, "--demo"])[0], 0)
        plain_model = json.loads(plain.read_text(encoding="utf-8"))
        demo_model = json.loads(demo.read_text(encoding="utf-8"))
        self.assertNotIn("demo", plain_model)
        self.assertIs(demo_model["demo"], True)
        self.assertEqual(verify_model(demo_model), [])
        without_marker = copy.deepcopy(demo_model)
        without_marker.pop("demo")
        self.assertEqual(without_marker, plain_model)

    def test_build_is_byte_reproducible_with_fixed_generated_at(self):
        """Verify build is byte reproducible with fixed generated at.

        @verifies TW-LLR-152
        @verifies TW-LLR-159
        """
        first = self.out_dir / "first.json"
        second = self.out_dir / "second.json"
        for target in (first, second):
            self.assertEqual(run_cli(["build", "--workspace", str(self.root), "--out", str(target), "--generated-at", FIXED_TIME])[0], 0)
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_cli_text_overrides(self):
        """Verify cli text overrides.

        @verifies TW-LLR-159
        """
        out = self.out_dir / "override.json"
        code, _, stderr = run_cli([
            "build", "--workspace", str(self.root), "--out", str(out), "--generated-at", FIXED_TIME,
            "--name", "审计项目", "--description", "说明", "--baseline", "BL-2",
        ])
        self.assertEqual(code, 0, stderr)
        model = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(model["project"], {"name": "审计项目", "description": "说明", "baseline": "BL-2"})

    def test_custom_id_pattern_overrides_default(self):
        """Verify custom id pattern overrides default.

        @verifies TW-LLR-159
        """
        _materialize(self.root, {
            "requirements/custom.doors.csv": "ID,Title\r\nREQ-0042,Custom requirement\r\n",
            "src/custom.c": "/** @satisfies REQ-0042 */\nint custom(void);\n",
        })
        out = self.out_dir / "custom.json"
        code, _, stderr = run_cli(["build", "--workspace", str(self.root), "--out", str(out), "--generated-at", FIXED_TIME, "--id-pattern", r"REQ-[0-9]{4}"])
        self.assertEqual(code, 0, stderr)
        model = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual([(loc["requirementId"], loc["symbol"], loc["status"]) for loc in model["codeLocations"] if loc["requirementId"] == "REQ-0042"], [("REQ-0042", "custom", "linked")])
        # The default-pattern snapshot from setUp does not match the new pattern, but its rows are still imported and flagged.
        self.assertTrue(any(issue["code"] == "NONCONFORMING_REQUIREMENT_ID" for issue in model["issues"]))

    def test_auto_discovered_workspace_config_passes_project_metadata_and_pattern(self):
        """Verify auto discovered workspace config passes project metadata and pattern.

        @verifies TW-LLR-159
        """
        config = {
            "idPattern": r"REQ-[0-9]{4}",
            "name": "Top-level name wins",
            "description": "Configured description",
            "baseline": "CFG-1.0",
            "project": {
                "name": "Nested name loses",
                "englishName": "Configured English Name",
                "snapshotDate": "2026-11-18",
                "targetStandardProfile": "DO-178C Level C style (synthetic)",
                "id": "cfg-project",
                "customNumber": 7,
            },
            "excludeDirs": ["vendor_generated"],
        }
        isolated = Path(self._tmp.name) / "cfg-project"
        isolated.mkdir()
        _materialize(isolated, {"traceweave.json": json.dumps(config, ensure_ascii=False), "requirements/custom.doors.csv": "ID,Title\r\nREQ-0042,Custom\r\n", "src/custom.c": "/** @satisfies REQ-0042 */\nint custom(void);\n", "vendor_generated/hidden.c": "/** @satisfies REQ-0042 */\nint hidden(void);\n"})
        out = self.out_dir / "cfg.json"
        code, _, stderr = run_cli(["build", "--workspace", str(isolated), "--out", str(out), "--generated-at", FIXED_TIME])
        self.assertEqual(code, 0, stderr)
        model = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(model["project"], {
            "name": "Top-level name wins",
            "description": "Configured description",
            "baseline": "CFG-1.0",
            "englishName": "Configured English Name",
            "snapshotDate": "2026-11-18",
            "targetStandardProfile": "DO-178C Level C style (synthetic)",
            "id": "cfg-project",
            "customNumber": 7,
        })
        self.assertEqual([loc["symbol"] for loc in model["codeLocations"]], ["custom"])
        self.assertEqual([req["id"] for req in model["requirements"]], ["REQ-0042"])
        self.assertEqual(model["issues"], [])

    def test_external_config_and_cli_precedence(self):
        """Verify external config and cli precedence.

        @verifies TW-LLR-159
        """
        config_path = Path(self._tmp.name) / "external.json"
        config_path.write_text(json.dumps({"name": "From file", "description": "file desc", "baseline": "F1", "project": {"englishName": "Ext"}}), encoding="utf-8")
        out = self.out_dir / "external.json"
        code, _, stderr = run_cli(["build", "--workspace", str(self.root), "--out", str(out), "--config", str(config_path), "--name", "From CLI", "--generated-at", FIXED_TIME])
        self.assertEqual(code, 0, stderr)
        project = json.loads(out.read_text(encoding="utf-8"))["project"]
        self.assertEqual(project, {"name": "From CLI", "description": "file desc", "baseline": "F1", "englishName": "Ext"})

    def test_build_error_paths_are_diagnostic_nonzero_and_do_not_leave_output(self):
        """Verify build error paths are diagnostic nonzero and do not leave output.

        @verifies TW-LLR-159
        """
        bad_ws = Path(self._tmp.name) / "does-not-exist"
        out = self.out_dir / "never.json"
        code, stdout, stderr = run_cli(["build", "--workspace", str(bad_ws), "--out", str(out)])
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("workspace does not exist", stderr)
        self.assertNotIn("Traceback", stderr)
        self.assertFalse(out.exists())

        code, _, stderr = run_cli(["build", "--workspace", str(self.root), "--out", str(out), "--id-pattern", "["])
        self.assertEqual(code, 2)
        self.assertIn("invalid requirement ID pattern", stderr)
        self.assertNotIn("Traceback", stderr)
        self.assertFalse(out.exists())

        bad_config = Path(self._tmp.name) / "bad.json"
        bad_config.write_text("{not json", encoding="utf-8")
        code, _, stderr = run_cli(["build", "--workspace", str(self.root), "--out", str(out), "--config", str(bad_config)])
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", stderr)
        self.assertFalse(out.exists())

        code, _, stderr = run_cli(["build", "--workspace", str(self.root), "--out", str(out), "--generated-at", "2026-11-18 00:00:00"])
        self.assertEqual(code, 2)
        self.assertIn("invalid --generated-at", stderr)
        self.assertFalse(out.exists())

        code, _, stderr = run_cli(["build", "--workspace", str(self.root)])
        self.assertEqual(code, 2)
        self.assertIn("--out", stderr)

    def test_help_and_version_are_noninteractive(self):
        """Verify help and version are noninteractive.

        @verifies TW-LLR-159
        """
        code, stdout, stderr = run_cli(["--help"])
        self.assertEqual(code, 0)
        for command in ("build", "verify", "export-csv", "export-html"):
            self.assertIn(command, stdout)
        code, stdout, _ = run_cli(["--version"])
        self.assertEqual(code, 0)
        self.assertEqual(stdout.strip(), "TraceWeave Engine 0.1.0")
        code, stdout, _ = run_cli(["build", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("--demo", stdout)


class CliVerifyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="traceweave-verify-cli-")
        self.dir = Path(self._tmp.name)
        self.model_path = self.dir / "model.json"
        model = build_files({
            "requirements/llr.doors.csv": standard_csv(["SSY-LLR-001"]),
            "src/x.c": "/** @satisfies SSY-LLR-001 */\nint x(void);\n",
        })
        self.model_path.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_verify_good_model_exits_zero(self):
        """Verify verify good model exits zero.

        @verifies TW-LLR-155
        @verifies TW-LLR-159
        """
        code, stdout, stderr = run_cli(["verify", "--model", str(self.model_path)])
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("OK:", stdout)
        self.assertIn("is a consistent traceweave/v1 model", stdout)

    def test_verify_tampered_model_exits_nonzero_with_reason(self):
        """Verify verify tampered model exits nonzero with reason.

        @verifies TW-LLR-149
        @verifies TW-LLR-155
        @verifies TW-LLR-159
        """
        model = json.loads(self.model_path.read_text(encoding="utf-8"))
        model["stats"]["covered"] = 99
        tampered = self.dir / "tampered.json"
        tampered.write_text(json.dumps(model), encoding="utf-8")
        code, stdout, stderr = run_cli(["verify", "--model", str(tampered)])
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("ERROR: stats.covered: stored 99, recomputed 1", stderr)
        self.assertIn("FAILED:", stderr)

    def test_verify_missing_or_malformed_file_exits_nonzero(self):
        """Verify verify missing or malformed file exits nonzero.

        @verifies TW-LLR-155
        @verifies TW-LLR-159
        """
        code, _, stderr = run_cli(["verify", "--model", str(self.dir / "none.json")])
        self.assertEqual(code, 2)
        self.assertIn("cannot read model", stderr)
        broken = self.dir / "broken.json"
        broken.write_text("{broken", encoding="utf-8")
        code, _, stderr = run_cli(["verify", "--model", str(broken)])
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", stderr)
        array = self.dir / "array.json"
        array.write_text("[]", encoding="utf-8")
        code, _, stderr = run_cli(["verify", "--model", str(array)])
        self.assertEqual(code, 2)
        self.assertIn("JSON object at the top level", stderr)


class CsvExportTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="traceweave-csv-test-")
        self.dir = Path(self._tmp.name)
        csv_doc = csv_text([
            'SSY-LLR-001,"Title, with ""quotes""\nand newline",Text one,M,V,0001,0011,A,2026',
            "SSY-LLR-002,Second Title,Text two,M,V,0002,0012,A,2026",
            "SSY-LLR-003,Gap Title,Text three,M,V,0003,0013,A,2026",
        ])
        self.model = build_files({
            "requirements/llr.doors.csv": csv_doc,
            "src/sample.c": (
                "/** @satisfies SSY-LLR-001 */\n"  # 1-3
                "int a(void) { return 0; }\n"  # 4
                "/* @satisfies SSY-LLR-001, SSY-LLR-002 */\n"  # 5
                "int b(void);\n"  # 6
                "/* @satisfies SSY-LLR-002, SSY-LLR-404 */\n"  # 7
                "int c(void);\n"  # 8
            ),
        })
        self.assertEqual(verify_model(self.model), [])
        self.assertEqual(len(self.model["codeLocations"]), 5)
        self.model_path = self.dir / "model.json"
        self.model_path.write_text(json.dumps(self.model, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _parse_csv_bytes(self, raw: bytes):
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "CSV should carry a UTF-8 BOM for spreadsheet friendliness")
        text = raw.decode("utf-8-sig")
        self.assertIn("\r\n", text)
        return list(csv.reader(io.StringIO(text, newline="")))

    def test_export_csv_one_row_per_requirement_with_linked_locations_split(self):
        """Verify export csv one row per requirement with linked locations split.

        @verifies TW-LLR-157
        """
        out = self.dir / "trace.csv"
        code, stdout, stderr = run_cli(["export-csv", "--model", str(self.model_path), "--out", str(out)])
        self.assertEqual(code, 0, stderr)
        self.assertIn("3 requirement rows", stdout)
        rows = self._parse_csv_bytes(out.read_bytes())
        header, *body = rows
        self.assertEqual(header, list(CSV_COLUMNS))
        self.assertEqual(len(body), 3)
        self.assertEqual([row[0] for row in body], ["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003"])
        row1, row2, row3 = body
        self.assertEqual(row1[1], 'Title, with "quotes"\nand newline')
        self.assertEqual(row1[4:6], ["covered", "2"])
        self.assertEqual(row1[6], "src/sample.c | src/sample.c")
        self.assertEqual(row1[7], "a | b")
        self.assertEqual(row1[8], "src/sample.c:2 | src/sample.c:4")
        # CSV presentation guard: cells starting with '@' are protected with a leading apostrophe (CWE-1236).
        self.assertEqual(row1[9], "'@satisfies SSY-LLR-001 | @satisfies SSY-LLR-001")
        self.assertEqual(row1[10], "loc-0001 | loc-0002")
        self.assertEqual(row1[11:14], ["requirements/llr.doors.csv", "2", ""])
        self.assertEqual(row2[4:6], ["covered", "2"])
        self.assertEqual(row2[7], "b | c")
        self.assertEqual(row2[8], "src/sample.c:4 | src/sample.c:6")
        self.assertEqual(row2[9], "'@satisfies SSY-LLR-002 | @satisfies SSY-LLR-002")
        self.assertEqual(row2[10], "loc-0003 | loc-0004")
        self.assertEqual(row3[1], "Gap Title")
        self.assertEqual(row3[4:6], ["gap", "0"])
        self.assertEqual(row3[6:11], ["", "", "", "", ""])
        self.assertEqual(row3[11:14], ["requirements/llr.doors.csv", "5", "no-code-anchor"])
        # Orphan references (SSY-LLR-404) are never counted as requirement coverage rows.
        self.assertNotIn("SSY-LLR-404", [row[0] for row in body])

    def test_trace_csv_function_matches_cli_and_has_parallel_columns(self):
        """Verify trace csv function matches cli and has parallel columns.

        @verifies TW-LLR-157
        """
        text = build_trace_csv(self.model)
        header, *body = list(csv.reader(io.StringIO(text, newline="")))
        self.assertEqual(header, list(CSV_COLUMNS))
        for row in body:
            self.assertEqual(len(row), len(CSV_COLUMNS))
            count = int(row[5])
            if count:
                for column in (6, 7, 8, 9, 10):
                    self.assertEqual(len(row[column].split(" | ")), count, (row[0], column))

    def test_export_csv_refuses_inconsistent_model_and_writes_nothing(self):
        """Verify export csv refuses inconsistent model and writes nothing.

        @verifies TW-LLR-157
        """
        tampered = copy.deepcopy(self.model)
        tampered["stats"]["validLocations"] = 999
        tampered_path = self.dir / "tampered.json"
        tampered_path.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
        out = self.dir / "should-not-exist.csv"
        code, stdout, stderr = run_cli(["export-csv", "--model", str(tampered_path), "--out", str(out)])
        self.assertEqual(code, 1)
        self.assertIn("ERROR: stats.validLocations", stderr)
        self.assertIn("FAILED:", stderr)
        self.assertFalse(out.exists())


class HtmlExportTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="traceweave-html-test-")
        self.dir = Path(self._tmp.name)
        self.model = build_files({
            "requirements/llr.doors.csv": standard_csv(["SSY-LLR-001", "SSY-LLR-002"]),
            "src/<x>.c": "/** @satisfies SSY-LLR-001 */\nint escaped_symbol(void);\n/* @satisfies SSY-LLR-404 */\nint orphan_symbol(void);\n",
        }, config=EngineConfig(name="<script>alert('p')</script>", description="Desc & <b>bold</b>", baseline="B-1"))
        # Inject HTML-hostile requirement titles through a rebuilt workspace-like model copy.
        self.model["requirements"][0]["title"] = '<img src=x onerror="alert(1)">'
        self.model["requirements"][1]["title"] = "Gap & <tag>"
        self.model["gaps"][0]["title"] = "Gap & <tag>"
        self.assertEqual(verify_model(self.model), [])

    def tearDown(self):
        self._tmp.cleanup()

    def test_export_html_is_self_contained_escaped_and_auditable(self):
        model_path = self.dir / "model.json"
        model_path.write_text(json.dumps(self.model, ensure_ascii=False), encoding="utf-8")
        out = self.dir / "audit.html"
        code, stdout, stderr = run_cli(["export-html", "--model", str(model_path), "--out", str(out)])
        self.assertEqual(code, 0, stderr)
        self.assertIn("self-contained audit summary", stdout)
        document = out.read_text(encoding="utf-8")
        self.assertTrue(document.startswith("<!DOCTYPE html>"))
        self.assertIn('<meta charset="utf-8">', document)
        self.assertIn("<style>", document)
        self.assertIn("</html>", document)
        # No scripts, external stylesheet/font/image, or network references.
        lowered = document.lower()
        for forbidden in ("<script", "<link", "http://", "https://", "//cdn", "@import", "url("):
            self.assertNotIn(forbidden, lowered)
        # Untrusted model content is escaped, never emitted raw.
        self.assertNotIn("<script>alert('p')</script>", document)
        self.assertIn("&lt;script&gt;alert(&#x27;p&#x27;)&lt;/script&gt;", document)
        self.assertNotIn('<img src=x onerror="alert(1)">', document)
        self.assertIn("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;", document)
        self.assertIn("Gap &amp; &lt;tag&gt;", document)
        self.assertIn("Desc &amp; &lt;b&gt;bold&lt;/b&gt;", document)
        self.assertIn("src/&lt;x&gt;.c", document)
        # Coverage disclaimer, stats, requirements, gaps, orphans, issues and source hashes are present.
        self.assertIn("覆盖 ≠ 验证", document)
        self.assertIn("不表示需求正确、完整、已验证", document)
        self.assertIn("50.0%", document)
        self.assertIn("SSY-LLR-001", document)
        self.assertIn("SSY-LLR-002", document)
        self.assertIn("no-code-anchor", document)
        self.assertIn("SSY-LLR-404", document)
        self.assertIn("ORPHAN_REFERENCE", document)
        self.assertIn("escaped_symbol", document)
        self.assertIn("orphan_symbol", document)
        self.assertIn(self.model["sources"]["codeFiles"][0]["sha256"], document)
        # Baseline and timestamp are included.
        self.assertIn("B-1", document)
        self.assertIn(FIXED_TIME, document)

    def test_html_function_is_pure_and_does_not_mark_real_model_as_demo(self):
        first = build_audit_html(self.model)
        second = build_audit_html(self.model)
        self.assertEqual(first, second)
        self.assertNotIn("SYNTHETIC DEMO", first)
        demo = copy.deepcopy(self.model)
        demo["demo"] = True
        self.assertIn("SYNTHETIC DEMO", build_audit_html(demo))
        out = self.dir / "out.html"
        code, _, _ = run_cli(["export-html", "--model", str(self.dir / "missing.json"), "--out", str(out)])
        self.assertEqual(code, 2)
        self.assertFalse(out.exists())


class ConfigLoadingTests(unittest.TestCase):
    def test_defaults_and_explicit_missing_file(self):
        """Verify defaults and explicit missing file.

        @verifies TW-LLR-159
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = load_config(root)
            self.assertEqual(cfg.id_pattern, r"SSY[-_][A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*")
            self.assertEqual(cfg.name, None)
            self.assertEqual(len(cfg.code_extensions), len(DEFAULT_EXTENSIONS))
            self.assertEqual(cfg.project_extras, {})
            with self.assertRaises(Exception) as ctx:
                load_config(root, root / "missing.json")
            self.assertIn("config file not found", str(ctx.exception))

    def test_auto_config_values_and_overrides(self):
        """Verify auto config values and overrides.

        @verifies TW-LLR-159
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "traceweave.json").write_bytes(b"\xef\xbb\xbf" + json.dumps({
                "name": "N", "description": "D", "baseline": "B", "idPattern": r"REQ-\d+",
                "project": {"englishName": "EN", "snapshotDate": "2026-11-18", "flags": ["a", "b"], "none": None, "ok": True},
                "codeExtensions": [".c", ".h"],
            }).encode("utf-8"))
            cfg = load_config(root)
            self.assertEqual((cfg.name, cfg.description, cfg.baseline, cfg.id_pattern), ("N", "D", "B", r"REQ-\d+"))
            self.assertEqual(cfg.project_extras, {"englishName": "EN", "snapshotDate": "2026-11-18", "flags": ["a", "b"], "none": None, "ok": True})
            self.assertEqual(cfg.code_extensions, {".c": "c", ".h": "c"})
            self.assertRegex(cfg.compiled_id_pattern().pattern, r"REQ")
            overridden = with_overrides(cfg, name="CLI", description="", baseline=None, id_pattern=r"ALT-\d+")
            self.assertEqual((overridden.name, overridden.description, overridden.baseline, overridden.id_pattern), ("CLI", "", "B", r"ALT-\d+"))
            self.assertEqual(overridden.project_extras, cfg.project_extras)

    def test_config_errors_are_actionable(self):
        """Verify config errors are actionable.

        @verifies TW-LLR-159
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "traceweave.json"
            cases = [
                ({"unknownKey": 1}, "unknown key"),
                ({"name": 12}, "must be a string"),
                ({"project": []}, "'project' must be an object"),
                ({"project": {"bad key!": "x"}}, "invalid project metadata key"),
                ({"project": {"nested": {"deep": 1}}}, "project.nested must be"),
                ({"excludeDirs": ["../escape"]}, "plain directory names"),
                ({"excludeDirs": "build"}, "list of non-empty directory names"),
                ({"codeExtensions": []}, "must not be empty"),
                ({"codeExtensions": ["c"]}, "invalid code extension"),
            ]
            for payload, needle in cases:
                with self.subTest(payload=payload):
                    path.write_text(json.dumps(payload), encoding="utf-8")
                    with self.assertRaises(Exception) as ctx:
                        load_config(root)
                    self.assertIn(needle, str(ctx.exception))
            path.write_bytes(b"\xff\xfe")
            with self.assertRaises(Exception) as ctx:
                load_config(root)
            self.assertIn("not valid UTF-8", str(ctx.exception))
            path.write_text("[]", encoding="utf-8")
            with self.assertRaises(Exception) as ctx:
                load_config(root)
            self.assertIn("JSON object", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
