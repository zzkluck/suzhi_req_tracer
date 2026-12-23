"""Focused pure-logic regressions for engine contract boundaries.

These tests complement the broader suites for read-only/binary scanning
(TW-LLR-151), canonical and atomic model output (TW-LLR-152/156), CSV/HTML
export boundaries (TW-LLR-157/158) and the complete CLI subcommand surface
(TW-LLR-159).  They avoid platform-specific symlink/FIFO fixtures and
host-invalid file names so they behave identically on Windows and POSIX.
"""

from __future__ import annotations

import copy
import csv
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import FIXED_TIME, build_files, run_cli, standard_csv

from traceweave_engine.builder import build_model, is_binary_bytes
from traceweave_engine.config import EngineConfig
from traceweave_engine.exporters import (
    CSV_COLUMNS,
    TEST_CSV_COLUMNS,
    build_audit_html,
    build_trace_csv,
)
from traceweave_engine.modelio import dump_model_json, write_model_json
from traceweave_engine.verify import verify_model


class ReadOnlyBuildBoundaryTests(unittest.TestCase):
    def test_build_is_read_only_and_skips_whole_payload_binary(self):
        """Build must leave every workspace file byte- and mtime-identical.

        @verifies TW-LLR-151
        """
        with tempfile.TemporaryDirectory(prefix="traceweave-readonly-") as tmp:
            workspace = Path(tmp) / "ws"
            (workspace / "requirements").mkdir(parents=True)
            (workspace / "src").mkdir()
            snapshot = standard_csv(["SSY-LLR-001"]).encode("utf-8")
            source = b"/** @satisfies SSY-LLR-001 */\nint kept(void);\n"
            binary = b"int hidden;\x00\x01/** @satisfies SSY-LLR-001 */\nint blob(void);\n"
            (workspace / "requirements" / "llr.doors.csv").write_bytes(snapshot)
            (workspace / "src" / "kept.c").write_bytes(source)
            (workspace / "src" / "blob.c").write_bytes(binary)

            def state():
                return {
                    path.relative_to(workspace).as_posix(): (path.read_bytes(), path.stat().st_mtime_ns)
                    for path in workspace.rglob("*")
                    if path.is_file()
                }

            before = state()
            model = build_model(workspace, generated_at=FIXED_TIME)
            self.assertEqual(state(), before)
            self.assertEqual([entry["file"] for entry in model["sources"]["codeFiles"]], ["src/kept.c"])
            self.assertEqual([loc["symbol"] for loc in model["codeLocations"]], ["kept"])
            self.assertEqual(model["stats"]["covered"], 1)
            self.assertEqual(verify_model(model), [])

    def test_is_binary_bytes_uses_whole_payload_and_strict_ratio(self):
        """NUL anywhere or strictly more than 30% control bytes marks a binary payload.

        @verifies TW-LLR-151
        """
        self.assertFalse(is_binary_bytes(b""))
        self.assertFalse(is_binary_bytes(b"plain ascii source\n"))
        self.assertTrue(is_binary_bytes(b"x\x00"))
        self.assertTrue(is_binary_bytes(b"a" * 20000 + b"\x00"))
        self.assertFalse(is_binary_bytes(b"a" * 7 + b"\x01" * 3))  # exactly 30% control: allowed
        self.assertTrue(is_binary_bytes(b"a" * 69 + b"\x01" * 31))  # 31% control: binary

    def test_non_regular_path_is_rejected_with_file_read_error_issue(self):
        """A non-regular path (here a directory) yields a FILE_READ_ERROR draft and no bytes.

        On POSIX _read_bytes reaches the fstat S_ISREG check; on Windows the
        non-blocking open itself fails with the same structured diagnostic.

        @verifies TW-LLR-151
        """
        from traceweave_engine.builder import _read_bytes

        with tempfile.TemporaryDirectory(prefix="traceweave-nonregular-") as tmp:
            directory = Path(tmp) / "dir.c"
            directory.mkdir()
            drafts = []
            data = _read_bytes(directory, "src/dir.c", drafts, 40)
            self.assertIsNone(data)
            self.assertEqual(len(drafts), 1)
            draft = drafts[0]
            self.assertEqual(
                (draft.severity, draft.code, draft.file, draft.line, draft.requirement_id),
                ("error", "FILE_READ_ERROR", "src/dir.c", None, None),
            )
            self.assertIn("skipped", draft.message)


class CanonicalModelIoTests(unittest.TestCase):
    def test_dump_model_json_is_canonical_utf8_and_refuses_nonfinite(self):
        """Canonical output uses literal UTF-8, two-space indent, a single final LF and allow_nan=False.

        @verifies TW-LLR-152
        @verifies TW-LLR-156
        """
        text = dump_model_json({"标题": "安全", "coverage": 1.5, "ok": True})
        self.assertEqual(text, '{\n  "标题": "安全",\n  "coverage": 1.5,\n  "ok": true\n}\n')
        self.assertFalse(text.startswith("\ufeff"))
        self.assertTrue(text.endswith("}\n"))
        self.assertFalse(text.endswith("\n\n"))
        raw = text.encode("utf-8")
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertIn("安全".encode("utf-8"), raw)
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    dump_model_json({"coveragePct": bad})

    def test_write_model_json_uses_sibling_temp_and_atomic_replace(self):
        """Writes stage a temp file in the destination directory, then os.replace it.

        @verifies TW-LLR-152
        """
        with tempfile.TemporaryDirectory(prefix="traceweave-atomic-") as tmp:
            target = Path(tmp) / "nested" / "model.json"
            write_model_json(target, {"first": 1})
            self.assertEqual(target.read_text(encoding="utf-8"), '{\n  "first": 1\n}\n')
            self.assertEqual([path.name for path in target.parent.iterdir()], ["model.json"])

            import traceweave_engine.modelio as modelio

            calls = []
            real_replace = os.replace

            def recording_replace(source, destination):
                calls.append((str(source), str(destination)))
                self.assertTrue(Path(source).is_file())
                self.assertEqual(Path(source).parent, target.parent)
                self.assertEqual(Path(destination), target)
                # The old destination is still intact until the atomic replace happens.
                self.assertTrue(target.is_file())
                return real_replace(source, destination)

            with mock.patch.object(modelio.os, "replace", side_effect=recording_replace):
                write_model_json(target, {"second": 2})
            self.assertEqual(len(calls), 1)
            temp_name = Path(calls[0][0]).name
            self.assertTrue(temp_name.startswith(".model.json."))
            self.assertTrue(temp_name.endswith(".tmp"))
            self.assertEqual(target.read_text(encoding="utf-8"), '{\n  "second": 2\n}\n')
            self.assertEqual([path.name for path in target.parent.iterdir()], ["model.json"])


class HtmlExportContractTests(unittest.TestCase):
    def _model(self):
        model = build_files(
            {
                "requirements/llr.doors.csv": standard_csv(["SSY-LLR-001", "SSY-LLR-002"]),
                "src/sample.c": (
                    "/** @satisfies SSY-LLR-001 */\nint escaped_symbol(void);\n"
                    "/* @satisfies SSY-LLR-404 */\nint orphan_symbol(void);\n"
                ),
            },
            config=EngineConfig(
                name="<script>alert('p')</script>",
                description="Desc & <b>bold</b>",
                baseline="B-1",
            ),
        )
        # Inject HTML-hostile requirement text in memory; the file names stay portable.
        model["requirements"][0]["title"] = '<img src=x onerror="alert(1)">'
        model["requirements"][1]["title"] = "Gap & <tag>"
        model["gaps"][0]["title"] = "Gap & <tag>"
        return model

    def test_export_html_is_self_contained_escaped_and_auditable(self):
        """export-html validates, escapes dynamic text and embeds the audit boundary plus source facts.

        @verifies TW-LLR-158
        """
        with tempfile.TemporaryDirectory(prefix="traceweave-html-stable-") as tmp:
            root = Path(tmp)
            model = self._model()
            self.assertEqual(verify_model(model), [])
            model_path = root / "model.json"
            write_model_json(model_path, model)
            out = root / "audit.html"
            code, stdout, stderr = run_cli(["export-html", "--model", str(model_path), "--out", str(out)])
            self.assertEqual(code, 0, stderr)
            self.assertIn("self-contained audit summary", stdout)
            document = out.read_text(encoding="utf-8")
            self.assertTrue(document.startswith("<!DOCTYPE html>"))
            self.assertIn('<meta charset="utf-8">', document)
            self.assertIn("<style>", document)
            self.assertIn("</html>", document)
            lowered = document.lower()
            for forbidden in ("<script", "<link", "http://", "https://", "//cdn", "@import", "url("):
                self.assertNotIn(forbidden, lowered)
            self.assertNotIn("<script>alert('p')</script>", document)
            self.assertIn("&lt;script&gt;alert(&#x27;p&#x27;)&lt;/script&gt;", document)
            self.assertNotIn('<img src=x onerror="alert(1)">', document)
            self.assertIn("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;", document)
            self.assertIn("Gap &amp; &lt;tag&gt;", document)
            self.assertIn("Desc &amp; &lt;b&gt;bold&lt;/b&gt;", document)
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
            self.assertIn(self.model_hash(model), document)
            self.assertIn("B-1", document)
            self.assertIn(FIXED_TIME, document)
            self.assertIn("本文件为离线自包含审计摘要，不加载任何外部资源", document)

    @staticmethod
    def model_hash(model):
        return model["sources"]["codeFiles"][0]["sha256"]

    def test_export_html_refuses_inconsistent_or_missing_model_without_output(self):
        """Inconsistent models exit 1 and missing models exit 2 before any HTML is written.

        @verifies TW-LLR-158
        """
        with tempfile.TemporaryDirectory(prefix="traceweave-html-refuse-") as tmp:
            root = Path(tmp)
            model = self._model()
            tampered = copy.deepcopy(model)
            tampered["stats"]["validLocations"] = 999
            tampered_path = root / "tampered.json"
            tampered_path.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
            out = root / "should-not-exist.html"
            code, stdout, stderr = run_cli(["export-html", "--model", str(tampered_path), "--out", str(out)])
            self.assertEqual(code, 1)
            self.assertIn("ERROR: stats.validLocations", stderr)
            self.assertIn("FAILED:", stderr)
            self.assertFalse(out.exists())

            missing_out = root / "missing.html"
            code, stdout, stderr = run_cli(["export-html", "--model", str(root / "missing.json"), "--out", str(missing_out)])
            self.assertEqual(code, 2)
            self.assertFalse(missing_out.exists())

    def test_html_function_is_pure_and_respects_explicit_demo_marker(self):
        """The HTML builder is deterministic and never infers the synthetic-demo banner.

        @verifies TW-LLR-158
        """
        model = self._model()
        first = build_audit_html(model)
        second = build_audit_html(model)
        self.assertEqual(first, second)
        self.assertNotIn("SYNTHETIC DEMO", first)
        demo = copy.deepcopy(model)
        demo["demo"] = True
        self.assertIn("SYNTHETIC DEMO", build_audit_html(demo))


class TestDomainExportBoundaryTests(unittest.TestCase):
    """Default v1 exports stay byte-identical when an optional test domain is present."""

    def _pair(self):
        base = build_files(
            {
                "requirements/llr.doors.csv": standard_csv(["SSY-LLR-001", "SSY-LLR-002"]),
                "src/sample.c": "/** @satisfies SSY-LLR-001 */\nint sample(void);\n",
            }
        )
        self.assertEqual(verify_model(base), [])
        with_tests = copy.deepcopy(base)
        template_key = "twtc_" + "0" * 24
        with_tests["tests"] = {
            "collection": {"status": "complete", "snapshotId": "snap-1", "repoKey": "self", "commit": "a" * 40},
            "projection": {
                "status": "available",
                "selectedRunId": "run-1",
                "selectionRule": "explicit-primary-run",
                "freshness": "current",
            },
            "requirementStates": [
                {
                    "requirementId": "SSY-LLR-001",
                    "executionState": "all_passed",
                    "expectedCount": 1,
                    "linkedTemplateKeys": [template_key],
                    "freshness": "current",
                    "runId": "run-1",
                    "cases": [
                        {
                            "fullName": "Suite.Case",
                            "templateKey": template_key,
                            "outcome": "passed",
                            "observedInXml": True,
                            "durationSeconds": 0.25,
                        }
                    ],
                }
            ],
            "issues": [],
        }
        with_tests["testRuns"] = [
            {
                "runId": "run-1",
                "accepted": True,
                "binding": {"commit": "a" * 40, "freshness": "current"},
                "filter": None,
                "repeat": 1,
                "exitCode": 0,
                "summary": {"passed": 1, "failed": 0, "skipped": 0, "disabled": 0, "notrun": 0, "error": 0},
                "rawEvidence": {"xmlSha256": "sha256:" + "0" * 64, "sizeBytes": 1},
                "issues": [],
            }
        ]
        with_tests["stats"]["tests"] = {
            "templates": 1,
            "annotatedTemplates": 1,
            "registeredInstances": 1,
            "mappedInstances": 1,
            "acceptedRuns": 1,
            "rejectedRuns": 0,
            "orphanVerificationLinks": 0,
            "issues": 0,
            "requirementStates": {"all_passed": 1},
        }
        return base, with_tests

    def test_csv_default_ignores_test_domain_and_include_tests_appends_columns(self):
        """Default CSV bytes ignore tests; include_tests appends the separate test-execution columns.

        @verifies TW-LLR-157
        """
        base, with_tests = self._pair()
        plain = build_trace_csv(base)
        self.assertEqual(plain, build_trace_csv(with_tests))
        rows = list(csv.reader(io.StringIO(plain, newline="")))
        self.assertEqual(rows[0], list(CSV_COLUMNS))
        self.assertTrue(all(len(row) == len(CSV_COLUMNS) for row in rows))

        augmented = build_trace_csv(with_tests, include_tests=True)
        self.assertNotEqual(plain, augmented)
        rows = list(csv.reader(io.StringIO(augmented, newline="")))
        self.assertEqual(rows[0], list(CSV_COLUMNS) + list(TEST_CSV_COLUMNS))
        state = rows[1][len(CSV_COLUMNS):]
        self.assertEqual(state[0], "all_passed")
        self.assertEqual(state[1], "run-1")
        self.assertEqual(state[2], "current")
        self.assertEqual(state[3], "1")
        self.assertEqual(state[4], "twtc_" + "0" * 24)
        self.assertEqual(state[5], "Suite.Case=passed")
        # A requirement without a projected state gets empty test cells, never invented facts.
        self.assertEqual(rows[2][0], "SSY-LLR-002")
        self.assertEqual(rows[2][len(CSV_COLUMNS):], [""] * len(TEST_CSV_COLUMNS))
        with self.assertRaises(ValueError):
            build_trace_csv(base, include_tests=True)

    def test_html_default_ignores_test_domain_and_include_tests_appends_section(self):
        """Default HTML bytes ignore tests; include_tests appends the separate, boundary-labelled section.

        @verifies TW-LLR-158
        """
        base, with_tests = self._pair()
        plain = build_audit_html(base)
        self.assertEqual(plain, build_audit_html(with_tests))
        self.assertNotIn("测试执行快照", plain)
        self.assertNotIn("Suite.Case", plain)

        augmented = build_audit_html(with_tests, include_tests=True)
        self.assertNotEqual(plain, augmented)
        self.assertIn("测试执行快照（独立域，仅执行事实）", augmented)
        self.assertIn("候选声明", augmented)
        self.assertIn("candidate-unapproved", augmented)
        self.assertIn("执行结果仅说明该次运行中 GTest 报告的事实", augmented)
        self.assertIn("all_passed", augmented)
        self.assertIn("Suite.Case", augmented)
        self.assertIn("run-1", augmented)
        self.assertIn("非 v1 覆盖统计，不是验证结论", augmented)
        with self.assertRaises(ValueError):
            build_audit_html(base, include_tests=True)


class CliSubcommandSurfaceTests(unittest.TestCase):
    def test_help_lists_all_advertised_subcommands_and_exits_zero(self):
        """--help advertises every core, catalogue and GTest subcommand; nested help is noninteractive.

        @verifies TW-LLR-159
        """
        code, stdout, stderr = run_cli(["--help"])
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        for command in (
            "build",
            "verify",
            "export-csv",
            "export-html",
            "generate-doxygen-catalog",
            "import-gtest",
            "report-gtest",
        ):
            self.assertIn(command, stdout)
        code, stdout, stderr = run_cli(["import-gtest", "--help"])
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("--primary-run", stdout)
        code, stdout, stderr = run_cli(["report-gtest", "--help"])
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        self.assertIn("--model", stdout)
        self.assertIn("--out", stdout)


if __name__ == "__main__":
    unittest.main()
