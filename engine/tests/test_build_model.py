"""End-to-end builder tests: contracts, ordering, determinism, hashes and statistics."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import unittest

from support import FIXED_TIME, HEADER, build_files, csv_text, scan_source, standard_csv

from traceweave_engine import SCHEMA_VERSION, TOOL_NAME, __version__
from traceweave_engine.builder import build_model
from traceweave_engine.config import DEFAULT_EXTENSIONS, EngineConfig
from traceweave_engine.models import coverage_percentage


class ContractShapeTests(unittest.TestCase):
    def setUp(self):
        self.files = {
            "requirements/LLR_Snapshot.doors.csv": standard_csv(["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003"]),
            "src/mod.c": (
                "/**\n * @satisfies SSY-LLR-001\n */\nint alpha(void) { return 0; }\n"
                "/* @satisfies SSY-LLR-001, SSY-LLR-099 */\nint beta(void);\n"
            ),
            "src/empty.c": "int no_annotation_here(void) { return 1; }\n",
        }
        self.model = build_files(self.files)

    def test_top_level_contract_keys_and_values(self):
        """Verify top level contract keys and values.

        @verifies TW-LLR-152
        """
        model = self.model
        self.assertEqual(
            list(model.keys()),
            [
                "schemaVersion",
                "project",
                "generatedAt",
                "tool",
                "sources",
                "requirements",
                "codeLocations",
                "issues",
                "gaps",
                "orphans",
                "stats",
                "codeContents",
            ],
        )
        self.assertEqual(model["schemaVersion"], SCHEMA_VERSION)
        self.assertEqual(model["schemaVersion"], "traceweave/v1")
        self.assertEqual(model["generatedAt"], FIXED_TIME)
        self.assertEqual(model["tool"], {"name": "TraceWeave Engine", "version": "0.1.0"})
        self.assertEqual(TOOL_NAME, "TraceWeave Engine")
        self.assertEqual(__version__, "0.1.0")
        self.assertEqual(set(model["project"]), {"name", "description", "baseline"})
        self.assertTrue(all(isinstance(value, str) for value in model["project"].values()))
        self.assertEqual(set(model["sources"]), {"doorsSnapshots", "codeFiles", "markdownDocuments"})
        self.assertEqual(model["sources"]["markdownDocuments"], [])
        self.assertNotIn("demo", model)

    def test_sources_entries_and_sha256_are_exact_original_bytes(self):
        """Verify sources entries and sha256 are exact original bytes.

        @verifies TW-LLR-150
        """
        model = self.model
        snapshot = model["sources"]["doorsSnapshots"][0]
        raw_csv = self.files["requirements/LLR_Snapshot.doors.csv"].encode("utf-8")
        self.assertEqual(snapshot, {
            "file": "requirements/LLR_Snapshot.doors.csv",
            "sha256": hashlib.sha256(raw_csv).hexdigest(),
            "module": "SSY_LLR",
            "moduleVersion": "C.1",
        })
        self.assertEqual([entry["file"] for entry in model["sources"]["codeFiles"]], ["src/empty.c", "src/mod.c"])
        self.assertEqual([entry["language"] for entry in model["sources"]["codeFiles"]], ["c", "c"])
        raw_code = self.files["src/mod.c"].encode("utf-8")
        self.assertEqual(model["sources"]["codeFiles"][1]["sha256"], hashlib.sha256(raw_code).hexdigest())
        # codeContents covers every scanned file, including files with no annotations.
        self.assertEqual(list(model["codeContents"]), ["src/empty.c", "src/mod.c"])
        self.assertEqual(model["codeContents"]["src/mod.c"], self.files["src/mod.c"])
        self.assertEqual(model["codeContents"]["src/empty.c"], self.files["src/empty.c"])

    def test_requirement_entries_preserve_source_fields(self):
        """Verify requirement entries preserve source fields.

        @verifies TW-LLR-150
        """
        model = self.model
        self.assertEqual([r["id"] for r in model["requirements"]], ["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003"])
        first = model["requirements"][0]
        self.assertEqual(list(first.keys()), ["id", "title", "text", "source"])
        self.assertEqual(first["title"], "Title SSY-LLR-001")
        self.assertEqual(first["text"], "Text for SSY-LLR-001")
        self.assertEqual(first["source"], {
            "kind": "doors",
            "module": "SSY_LLR",
            "moduleVersion": "C.1",
            "absoluteNumber": "1001",
            "objectId": "7001",
            "status": "Approved",
            "modified": "2026-11-18",
            "file": "requirements/LLR_Snapshot.doors.csv",
            "row": 2,
        })

    def test_code_location_key_order_and_types(self):
        """Verify code location key order and types.

        @verifies TW-LLR-147
        """
        loc = self.model["codeLocations"][0]
        self.assertEqual(
            list(loc.keys()),
            [
                "uid", "requirementId", "file", "symbol", "signature", "anchorLine", "commentStartLine",
                "commentEndLine", "endLine", "tag", "tagLine", "rawValue", "evidence", "status",
            ],
        )
        self.assertEqual(loc["uid"], "loc-0001")
        self.assertEqual(loc["requirementId"], "SSY-LLR-001")
        self.assertEqual(loc["file"], "src/mod.c")
        self.assertEqual(loc["symbol"], "alpha")
        self.assertEqual(loc["status"], "linked")
        for key in ("anchorLine", "commentStartLine", "commentEndLine", "endLine", "tagLine"):
            self.assertIs(type(loc[key]), int)
            self.assertGreaterEqual(loc[key], 1)

    def test_stats_gaps_orphans_and_issue_views(self):
        """Verify stats gaps orphans and issue views.

        @verifies TW-LLR-153
        @verifies TW-LLR-154
        """
        model = self.model
        self.assertEqual(model["stats"], {
            "requirements": 3,
            "covered": 1,
            "gaps": 2,
            "coveragePct": 33.3,
            "validLocations": 2,
            "orphanReferences": 1,
            "totalAnnotations": 3,
            "issues": 1,
        })
        self.assertEqual(model["gaps"], [
            {"requirementId": "SSY-LLR-002", "title": "Title SSY-LLR-002", "reason": "no-code-anchor"},
            {"requirementId": "SSY-LLR-003", "title": "Title SSY-LLR-003", "reason": "no-code-anchor"},
        ])
        self.assertEqual(model["orphans"], [{
            "requirementId": "SSY-LLR-099",
            "file": "src/mod.c",
            "line": 5,
            "symbol": "beta",
            "uid": "loc-0003",
            "evidence": "@satisfies SSY-LLR-099",
        }])
        issue = model["issues"][0]
        self.assertEqual(list(issue.keys()), ["id", "severity", "code", "message", "file", "line", "requirementId"])
        self.assertEqual((issue["id"], issue["severity"], issue["code"], issue["file"], issue["line"], issue["requirementId"]), ("ISSUE-0001", "warning", "ORPHAN_REFERENCE", "src/mod.c", 5, "SSY-LLR-099"))
        self.assertIn("SSY-LLR-099", issue["message"])
        self.assertIn("beta", issue["message"])

    def test_generated_at_is_utc_iso8601_when_not_overridden(self):
        with __import__("tempfile").TemporaryDirectory() as tmp:
            from pathlib import Path

            (Path(tmp) / "a.c").write_text("int x;\n", encoding="utf-8")
            model = build_model(tmp)
            self.assertRegex(model["generatedAt"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
            self.assertEqual(model["stats"]["requirements"], 0)
            self.assertEqual(model["stats"]["coveragePct"], 0.0)

    def test_demo_marker_only_on_explicit_request(self):
        """Verify demo marker only on explicit request.

        @verifies TW-LLR-152
        """
        files = {"a.c": "/** @satisfies SSY-LLR-001 */\nint f(void);\n"}
        self.assertNotIn("demo", build_files(files, demo=False))
        with_demo = build_files(files, demo=True)
        self.assertIs(with_demo["demo"], True)
        # The marker is not inferred from content or names, only from the flag.
        renamed = dict(files)
        renamed["demo/synthetic.c"] = renamed.pop("a.c")
        self.assertNotIn("demo", build_files(renamed))


class OrderingAndDeterminismTests(unittest.TestCase):
    def _fixture(self):
        return {
            "requirements/local.md": (
                "# Local\n\n## SSY-LOCAL-002 Second local\nBody two.\n\n"
                "## SSY-LOCAL-001 First local\nBody one.\n"
            ),
            "requirements/llr.doors.csv": standard_csv(["SSY-ZZZ-002", "SSY-AAA-001"]),
            "requirements/ears.doors.csv": standard_csv(["SSY-EARS-001"]),
            "src/zeta.c": "/** @satisfies SSY-EARS-001 */\nint zeta(void);\n",
            "src/alpha.c": (
                "/* @satisfies SSY-AAA-001 */\nint alpha(void);\n"
                "/* @satisfies SSY-LOCAL-001 */\nint local_alpha(void);\n"
            ),
            "include/mid.hpp": "/** @satisfies SSY-ZZZ-002, SSY-UNKNOWN-404 */\nint mid(void);\n",
        }

    def test_sources_requirements_and_locations_follow_stable_source_order(self):
        """Verify sources requirements and locations follow stable source order.

        @verifies TW-LLR-147
        @verifies TW-LLR-150
        """
        model = build_files(self._fixture())
        self.assertEqual([entry["file"] for entry in model["sources"]["doorsSnapshots"]], ["requirements/ears.doors.csv", "requirements/llr.doors.csv"])
        self.assertEqual([entry["file"] for entry in model["sources"]["codeFiles"]], ["include/mid.hpp", "src/alpha.c", "src/zeta.c"])
        self.assertEqual([entry["file"] for entry in model["sources"]["markdownDocuments"]], ["requirements/local.md"])
        # DOORS snapshots in sorted path order and CSV row order; then markdown docs in path and heading order.
        self.assertEqual([r["id"] for r in model["requirements"]], ["SSY-EARS-001", "SSY-ZZZ-002", "SSY-AAA-001", "SSY-LOCAL-002", "SSY-LOCAL-001"])
        self.assertEqual([(loc["uid"], loc["file"], loc["symbol"], loc["requirementId"], loc["status"]) for loc in model["codeLocations"]], [
            ("loc-0001", "include/mid.hpp", "mid", "SSY-ZZZ-002", "linked"),
            ("loc-0002", "include/mid.hpp", "mid", "SSY-UNKNOWN-404", "orphan"),
            ("loc-0003", "src/alpha.c", "alpha", "SSY-AAA-001", "linked"),
            ("loc-0004", "src/alpha.c", "local_alpha", "SSY-LOCAL-001", "linked"),
            ("loc-0005", "src/zeta.c", "zeta", "SSY-EARS-001", "linked"),
        ])
        self.assertEqual([gap["requirementId"] for gap in model["gaps"]], ["SSY-LOCAL-002"])
        self.assertEqual(model["stats"]["requirements"], 5)
        self.assertEqual(model["stats"]["covered"], 4)

    def test_identical_inputs_produce_byte_identical_model_with_fixed_time(self):
        """Verify identical inputs produce byte identical model with fixed time.

        @verifies TW-LLR-152
        """
        deterministic_config = EngineConfig(name="deterministic-fixture")
        first = build_files(self._fixture(), config=deterministic_config)
        # Different insertion order into a different temp directory: model must be identical.
        reordered = dict(reversed(list(self._fixture().items())))
        second = build_files(reordered, config=deterministic_config)
        self.assertEqual(json.dumps(first, ensure_ascii=False, separators=(",", ":")), json.dumps(second, ensure_ascii=False, separators=(",", ":")))
        self.assertEqual(first, second)

    def test_repeated_builds_on_same_directory_only_vary_generated_at(self):
        """Verify repeated builds on same directory only vary generated at.

        @verifies TW-LLR-152
        """
        with __import__("tempfile").TemporaryDirectory() as tmp:
            from pathlib import Path

            root = Path(tmp)
            for relative, content in self._fixture().items():
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8", newline="")
            one = build_model(root, EngineConfig(), generated_at="2026-01-01T00:00:00Z")
            two = build_model(root, EngineConfig(), generated_at="2026-01-02T00:00:00Z")
            self.assertEqual(one["generatedAt"], "2026-01-01T00:00:00Z")
            self.assertEqual(two["generatedAt"], "2026-01-02T00:00:00Z")
            one["generatedAt"] = two["generatedAt"] = "same"
            self.assertEqual(one, two)


class ScanningPolicyTests(unittest.TestCase):
    def test_excluded_directories_binary_files_and_unknown_extensions_are_skipped(self):
        """Verify excluded directories binary files and unknown extensions are skipped.

        @verifies TW-LLR-151
        """
        requirement = standard_csv(["SSY-LLR-001"])
        source = "/** @satisfies SSY-LLR-001 */\nint kept(void);\n"
        files = {
            "requirements/llr.doors.csv": requirement,
            "src/kept.c": source,
            "src/blob.c": b"int nope;\x00\x01\x02/** @satisfies SSY-LLR-001 */\n",
            "src/notes.txt": "/** @satisfies SSY-LLR-001 */\nint ignored(void);\n",
            "src/readme.md": "## SSY-LLR-001 not under requirements\n",
            "docs/requirements/ignored.md": "## SSY-LLR-001 Not an adapter location\n",
            "build/generated.c": "/** @satisfies SSY-LLR-001 */\nint in_build(void);\n",
            "dist/generated.c": source,
            "node_modules/pkg/x.c": source,
            ".git/hooks/x.c": source,
            ".hidden/x.c": source,
            "coverage/x.c": source,
        }
        model = build_files(files)
        self.assertEqual([entry["file"] for entry in model["sources"]["codeFiles"]], ["src/kept.c"])
        self.assertEqual(list(model["codeContents"]), ["src/kept.c"])
        self.assertEqual(model["sources"]["markdownDocuments"], [])
        self.assertEqual([loc["symbol"] for loc in model["codeLocations"]], ["kept"])
        self.assertEqual(model["stats"]["issues"], 0)

    def test_all_default_extensions_are_scanned_with_expected_language(self):
        def sample(ext: str) -> str:
            language = DEFAULT_EXTENSIONS[ext]
            name = "f_" + ext[1:]
            if language == "python":
                return f'"""@satisfies SSY-LLR-001"""\ndef {name}():\n    pass\n'
            if language in ("javascript", "typescript"):
                return f"/** @satisfies SSY-LLR-001 */\nfunction {name}() {{}}\n"
            return f"/** @satisfies SSY-LLR-001 */\nint {name}(void);\n"

        files = {"src/f" + ext: sample(ext) for ext in DEFAULT_EXTENSIONS}
        # Each file has unique symbol because extension used in its name.
        model = build_files(files)
        languages = {entry["file"]: entry["language"] for entry in model["sources"]["codeFiles"]}
        self.assertEqual(len(languages), len(DEFAULT_EXTENSIONS))
        for ext, expected in DEFAULT_EXTENSIONS.items():
            self.assertEqual(languages["src/f" + ext], expected)
        self.assertEqual(model["stats"]["validLocations"], 0)
        self.assertEqual(model["stats"]["requirements"], 0)
        self.assertEqual(model["stats"]["orphanReferences"], len(DEFAULT_EXTENSIONS))
        self.assertEqual(model["stats"]["totalAnnotations"], len(DEFAULT_EXTENSIONS))

    def test_invalid_utf8_code_file_reports_error_and_is_not_listed(self):
        """Verify invalid utf8 code file reports error and is not listed.

        @verifies TW-LLR-150
        @verifies TW-LLR-151
        """
        files = {
            "requirements/llr.doors.csv": standard_csv(["SSY-LLR-001"]),
            "src/bad.c": b"int bad;\xff\xfe\n",
            "src/good.c": "/** @satisfies SSY-LLR-001 */\nint good(void);\n",
        }
        model = build_files(files)
        self.assertEqual([entry["file"] for entry in model["sources"]["codeFiles"]], ["src/good.c"])
        self.assertEqual(list(model["codeContents"]), ["src/good.c"])
        error = model["issues"][0]
        self.assertEqual((error["severity"], error["code"], error["file"], error["line"]), ("error", "INPUT_DECODE_ERROR", "src/bad.c", None))
        self.assertEqual(model["stats"]["validLocations"], 1)

    def test_malformed_doors_snapshot_yields_error_issues_and_still_lists_source(self):
        """Verify malformed doors snapshot yields error issues and still lists source.

        @verifies TW-LLR-150
        """
        files = {
            "requirements/a.doors.csv": (HEADER + "\r\n,Missing id,text\r\nSSY-LLR-001,Keep,text,M,V,001,002,A,2026\r\n").encode("utf-8"),
            "requirements/b.doors.csv": b"Title,Text\r\nNo,Id\r\n",
            "src/x.c": "/** @satisfies SSY-LLR-001 */\nint x(void);\n",
        }
        model = build_files(files)
        self.assertEqual([r["id"] for r in model["requirements"]], ["SSY-LLR-001"])
        self.assertEqual([(i["code"], i["severity"], i["file"], i["line"]) for i in model["issues"]], [("MISSING_REQUIREMENT_ID", "warning", "requirements/a.doors.csv", 2), ("MISSING_ID_COLUMN", "error", "requirements/b.doors.csv", 1)])
        self.assertEqual([entry["file"] for entry in model["sources"]["doorsSnapshots"]], ["requirements/a.doors.csv", "requirements/b.doors.csv"])
        self.assertEqual(model["stats"]["issues"], 2)
        self.assertEqual(model["stats"]["covered"], 1)


class DuplicateAndIssueTests(unittest.TestCase):
    def test_duplicate_requirement_id_keeps_first_and_reports_issue(self):
        """Verify duplicate requirement id keeps first and reports issue.

        @verifies TW-LLR-150
        """
        csv = csv_text([
            "SSY-LLR-001,First title,First text,M,V,0001,0011,Approved,2026",
            "SSY-LLR-001,Second title,Second text,M,V,0002,0012,Draft,2026",
            "SSY-LLR-002,Other,Other text,M,V,0003,0013,Approved,2026",
        ])
        files = {
            "requirements/llr.doors.csv": csv,
            "src/x.c": "/** @satisfies SSY-LLR-001 */\nint x(void);\n",
        }
        model = build_files(files)
        self.assertEqual([r["id"] for r in model["requirements"]], ["SSY-LLR-001", "SSY-LLR-002"])
        first = model["requirements"][0]
        self.assertEqual((first["title"], first["text"], first["source"]["absoluteNumber"], first["source"]["row"]), ("First title", "First text", "0001", 2))
        duplicate_issues = [issue for issue in model["issues"] if issue["code"] == "DUPLICATE_REQUIREMENT_ID"]
        self.assertEqual(len(duplicate_issues), 1)
        issue = duplicate_issues[0]
        self.assertEqual((issue["severity"], issue["file"], issue["line"], issue["requirementId"]), ("warning", "requirements/llr.doors.csv", 3, "SSY-LLR-001"))
        self.assertIn("requirements/llr.doors.csv:2", issue["message"])
        self.assertEqual(model["stats"]["requirements"], 2)
        self.assertEqual(model["stats"]["issues"], 1)

    def test_duplicate_across_files_and_markdown_is_reported_against_later_source(self):
        """Verify duplicate across files and markdown is reported against later source.

        @verifies TW-LLR-150
        """
        files = {
            "requirements/a.doors.csv": standard_csv(["SSY-LLR-001"]),
            "requirements/b.doors.csv": standard_csv(["SSY-LLR-001", "SSY-LLR-002"]),
            "requirements/local.md": "## SSY-LLR-001 Markdown duplicate\nShould be ignored.\n\n## SSY-LLR-003 Local new\nKept body.\n",
            "src/x.c": "/** @satisfies SSY-LLR-001 */\nint x(void);\n",
        }
        model = build_files(files)
        self.assertEqual([r["id"] for r in model["requirements"]], ["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003"])
        self.assertEqual(model["requirements"][0]["source"]["file"], "requirements/a.doors.csv")
        self.assertEqual(model["requirements"][2]["source"]["kind"], "markdown")
        duplicates = [issue for issue in model["issues"] if issue["code"] == "DUPLICATE_REQUIREMENT_ID"]
        self.assertEqual([(i["file"], i["line"], i["requirementId"]) for i in duplicates], [("requirements/b.doors.csv", 2, "SSY-LLR-001"), ("requirements/local.md", 1, "SSY-LLR-001")])
        self.assertIn("first definition at requirements/a.doors.csv:2", duplicates[0]["message"])

    def test_issues_are_sorted_and_have_sequential_ids(self):
        """Verify issues are sorted and have sequential ids.

        @verifies TW-LLR-154
        """
        csv = csv_text([
            "SSY-LLR-001,First,Text,M,V,001,011,A,2026",
            "SSY-LLR-001,Duplicate,Text,M,V,002,012,A,2026",
            ",No id,Text,M,V,003,013,A,2026",
        ])
        files = {
            "requirements/llr.doors.csv": csv,
            "src/b.c": "/** @satisfies SSY-LLR-404 */\nint b(void);\n/** @satisfies */\nint b2(void);\n",
            "src/a.c": "/** @satisfies SSY-LLR-405 */\nint a(void);\n",
        }
        model = build_files(files)
        issues = model["issues"]
        self.assertEqual([issue["id"] for issue in issues], [f"ISSUE-{i:04d}" for i in range(1, len(issues) + 1)])
        keys = [(issue["file"], issue["line"] or 0) for issue in issues]
        self.assertEqual(keys, sorted(keys))
        self.assertEqual([issue["code"] for issue in issues], [
            "DUPLICATE_REQUIREMENT_ID", "MISSING_REQUIREMENT_ID", "ORPHAN_REFERENCE", "ORPHAN_REFERENCE", "EMPTY_SATISFIES"
        ])
        self.assertEqual(model["stats"]["issues"], len(issues))
        self.assertEqual(len(model["orphans"]), 2)


class CoverageMathTests(unittest.TestCase):
    def test_coverage_percentage_rounds_half_up_to_one_decimal(self):
        """Verify coverage percentage rounds half up to one decimal.

        @verifies TW-LLR-153
        """
        self.assertEqual(coverage_percentage(0, 0), 0.0)
        self.assertEqual(coverage_percentage(0, 5), 0.0)
        self.assertEqual(coverage_percentage(5, 5), 100.0)
        self.assertEqual(coverage_percentage(10, 12), 83.3)
        self.assertEqual(coverage_percentage(1, 3), 33.3)
        self.assertEqual(coverage_percentage(2, 3), 66.7)
        self.assertEqual(coverage_percentage(1, 16), 6.3)  # exact half, rounded upward not to even
        self.assertEqual(coverage_percentage(1, 8), 12.5)

    def test_gap_reason_and_titles_come_from_requirement(self):
        """Verify gap reason and titles come from requirement.

        @verifies TW-LLR-153
        """
        model = scan_source("int nothing(void);\n", ids=["SSY-LLR-001"])
        self.assertEqual(model["gaps"], [{"requirementId": "SSY-LLR-001", "title": "Title SSY-LLR-001", "reason": "no-code-anchor"}])
        self.assertEqual(model["stats"]["coveragePct"], 0.0)
        self.assertEqual(model["stats"]["gaps"], 1)


if __name__ == "__main__":
    unittest.main()
