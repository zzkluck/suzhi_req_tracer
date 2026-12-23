"""Static @verifies scanner tests for the optional Google Test domain."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from support_gtest import DEMO_WORKSPACE, ENGINE_DIR, sha256_hex

from traceweave_engine.errors import ConfigError
from traceweave_engine.gtest.scan import (
    MAX_SOURCE_BYTES,
    SCANNER_ID,
    scan_source_text,
    scan_workspace_sources,
    template_key,
)


def scan(text: str, *, rel: str = "tests/t.cpp", repo: str = "REPO", sha: str | None = None):
    digest = sha or hashlib.sha256(text.encode("utf-8")).hexdigest()
    return scan_source_text(text, rel, repo, digest)


class ScanRealFixtureTests(unittest.TestCase):
    def setUp(self):
        self.scan = scan_workspace_sources(DEMO_WORKSPACE, "ADM-RESEARCH-FIXTURE", ["tests/gtest"])
        self.templates = self.scan["templates"]

    def test_real_fixture_eight_templates_seven_annotated(self):
        """GTest static scan: Real fixture eight templates seven annotated.

        @verifies TW-LLR-162
        @verifies TW-LLR-163
        @verifies TW-LLR-169
        """
        self.assertEqual(len(self.templates), 8)
        self.assertEqual(sum(1 for t in self.templates if t["verifies"]), 7)
        registrations = {}
        for template in self.templates:
            registrations[template["registration"]] = registrations.get(template["registration"], 0) + 1
        self.assertEqual(registrations, {"TEST": 6, "TEST_F": 1, "TEST_P": 1})
        names = {t["gtestName"] or f"{t['suite']}.{t['name']}" for t in self.templates}
        self.assertIn("AlertTest.RaisesAtThreshold", names)
        self.assertIn("AlertTest.DISABLED_DisabledCase", names)
        self.assertIn("AlertFixture.DoesNotRaiseBelowThreshold", names)
        self.assertIn("UnannotatedTest.PassesButHasNoVerificationAnnotation", names)
        self.assertTrue(all(t["kind"] == "unspecified" for t in self.templates))
        self.assertTrue(all(t["mappingStatus"] == "candidate-unapproved" for t in self.templates))
        self.assertTrue(all(t["scanner"] == SCANNER_ID for t in self.templates))

    def test_requirement_mapping_matches_research_fixture(self):
        """GTest static scan: Requirement mapping matches research fixture.

        @verifies TW-LLR-162
        """
        mapping = {t["gtestName"] or f"{t['suite']}.{t['name']}": t["requirementIds"] for t in self.templates}
        self.assertEqual(mapping["AltitudeTest.StepWithinRange"], ["SSY-LLR-003"])
        self.assertEqual(mapping["AltitudeTest.BoundaryAndRobustness"], ["SSY-LLR-003", "SSY-LLR-004"])
        self.assertEqual(mapping["AlertTest.RaisesAtThreshold"], ["SSY-LLR-005"])
        self.assertEqual(mapping["AlertTest.SkippedCase"], ["SSY-LLR-006"])
        self.assertEqual(mapping["AlertTest.DISABLED_DisabledCase"], ["SSY-LLR-006"])
        self.assertEqual(mapping["AlertFixture.DoesNotRaiseBelowThreshold"], ["SSY-LLR-005", "SSY-LLR-007"])
        self.assertEqual(mapping["UnannotatedTest.PassesButHasNoVerificationAnnotation"], [])

    def test_test_p_template_is_parameterized_and_has_no_static_gtest_name(self):
        """GTest static scan: TEST_P template is parameterized and has no static GTest name.

        @verifies TW-LLR-162
        @verifies TW-LLR-163
        """
        test_p = [t for t in self.templates if t["registration"] == "TEST_P"]
        self.assertEqual(len(test_p), 1)
        template = test_p[0]
        self.assertEqual(template["suite"], "ParamAltitude")
        self.assertEqual(template["name"], "ClampHonorsBoundaries")
        self.assertIsNone(template["gtestName"])
        self.assertTrue(template["parameterized"])
        self.assertEqual(template["requirementIds"], ["SSY-LLR-003"])
        self.assertEqual(template["line"], 63)
        self.assertEqual(template["templateKey"], template_key("ADM-RESEARCH-FIXTURE", "tests/gtest/sample_tests.cpp", "ParamAltitude", "ClampHonorsBoundaries"))

    def test_test_f_is_not_parameterized(self):
        """GTest static scan: TEST_F is not parameterized.

        @verifies TW-LLR-163
        """
        template = next(t for t in self.templates if t["registration"] == "TEST_F")
        self.assertFalse(template["parameterized"])
        self.assertEqual(template["gtestName"], "AlertFixture.DoesNotRaiseBelowThreshold")
        self.assertEqual(template["line"], 54)

    def test_template_keys_unique_24hex_and_deterministic(self):
        """GTest static scan: Template keys are unique 24-hex and deterministic.

        @verifies TW-LLR-163
        """
        keys = [t["templateKey"] for t in self.templates]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(all(len(k) == len("twtc_") + 24 and k.startswith("twtc_") for k in keys))
        again = scan_workspace_sources(DEMO_WORKSPACE, "ADM-RESEARCH-FIXTURE", ["tests/gtest"])
        self.assertEqual(again["templates"], self.templates)
        self.assertEqual(template_key("A", "x.cpp", "S", "N"), template_key("A", "x.cpp", "S", "N"))
        self.assertNotEqual(template_key("A", "x.cpp", "S", "N"), template_key("B", "x.cpp", "S", "N"))
        self.assertNotEqual(template_key("A", "x.cpp", "S", "N"), template_key("A", "y.cpp", "S", "N"))

    def test_verifies_entries_carry_candidate_authority_fields(self):
        """GTest static scan: Verifies entries carry candidate authority fields.

        @verifies TW-LLR-163
        @verifies TW-LLR-169
        """
        verify = next(t for t in self.templates if t["suite"] == "AltitudeTest" and t["name"] == "StepWithinRange")["verifies"][0]
        self.assertEqual(verify["requirementId"], "SSY-LLR-003")
        self.assertEqual(verify["raw"], "@verifies SSY-LLR-003")
        self.assertEqual(verify["line"], 16)
        self.assertEqual(verify["tag"], "@verifies")
        self.assertEqual(verify["reviewStatus"], "candidate")
        self.assertEqual(verify["source"], "sourceAnnotation")
        self.assertEqual(verify["verificationCaseRefs"], [])

    def test_source_files_and_hashes_are_exact_bytes(self):
        """GTest static scan: Source files and hashes are exact bytes.

        @verifies TW-LLR-163
        """
        self.assertEqual(len(self.scan["sourceFiles"]), 1)
        entry = self.scan["sourceFiles"][0]
        raw = (DEMO_WORKSPACE / "tests/gtest/sample_tests.cpp").read_bytes()
        self.assertEqual(entry, {"file": "tests/gtest/sample_tests.cpp", "sha256": sha256_hex(raw), "bytes": len(raw)})
        self.assertTrue(all(t["sourceSha256"] == "sha256:" + entry["sha256"] for t in self.templates))

    def test_real_fixture_has_only_unmapped_warning_no_scanner_errors(self):
        """GTest static scan: Real fixture has only unmapped warning no scanner errors.

        @verifies TW-LLR-162
        """
        codes = [(i["code"], i["severity"]) for i in self.scan["issues"]]
        # duplicate-template detection happens after scan; no scanner errors here
        self.assertFalse(any(severity == "error" for _code, severity in codes))
        # source scan itself emits no unattached/malformed issues for the clean fixture
        self.assertEqual(codes, [])

    def test_scan_is_deterministic_across_calls(self):
        """GTest static scan: Scan is deterministic across calls.

        @verifies TW-LLR-162
        @verifies TW-LLR-163
        """
        self.assertEqual(self.scan, scan_workspace_sources(DEMO_WORKSPACE, "ADM-RESEARCH-FIXTURE", ["tests/gtest"]))


class ScanSyntaxTests(unittest.TestCase):
    def test_backslash_verifies_tag_accepted(self):
        """GTest static scan: Backslash verifies tag accepted.

        @verifies TW-LLR-162
        """
        templates, issues = scan("/// \\verifies SSY-LLR-010\nTEST(S, T) {}\n")
        self.assertEqual(len(templates), 1)
        self.assertEqual(templates[0]["verifies"][0]["tag"], "\\verifies")
        self.assertEqual(templates[0]["verifies"][0]["raw"], "\\verifies SSY-LLR-010")
        self.assertEqual(templates[0]["requirementIds"], ["SSY-LLR-010"])
        self.assertEqual(issues, [])

    def test_human_note_in_parentheses_accepted(self):
        """GTest static scan: Human note in parentheses accepted.

        @verifies TW-LLR-162
        """
        templates, issues = scan("/// @verifies SSY-LLR-011 (normal altitude range)\nTEST(S, T) {}\n")
        self.assertEqual(templates[0]["requirementIds"], ["SSY-LLR-011"])
        self.assertEqual(templates[0]["line"], 2)
        self.assertEqual(issues, [])

    def test_malformed_multiple_ids_not_split_guessed(self):
        """GTest static scan: Malformed multiple IDs are not split or guessed.

        @verifies TW-LLR-162
        """
        templates, issues = scan("/// @verifies SSY-LLR-001, SSY-LLR-002\nTEST(S, T) {}\n")
        self.assertEqual(templates[0]["verifies"], [])
        self.assertTrue(any(i["code"] == "TW-GTEST-VERIFIES-MALFORMED" and i["severity"] == "error" for i in issues))

    def test_malformed_empty_and_extra_tokens(self):
        """GTest static scan: Malformed empty and extra tokens.

        @verifies TW-LLR-162
        """
        for line in ("/// @verifies\n", "/// @verifies TBD extra\n", "/// @verifies (only note)\n", "/// \\verifies A B\n"):
            with self.subTest(line=line):
                templates, issues = scan(line + "TEST(S, T) {}\n")
                self.assertEqual(templates[0]["verifies"], [])
                codes = [i["code"] for i in issues]
                self.assertIn("TW-GTEST-VERIFIES-MALFORMED", codes)

    def test_duplicate_requirement_id_on_one_template_collapses_to_one_relation(self):
        """GTest static scan: Duplicate requirement id on one template collapses to one relation.

        @verifies TW-LLR-162
        """
        templates, issues = scan("/// @verifies SSY-LLR-003\n/// @verifies SSY-LLR-003\nTEST(S, T) {}\n")
        self.assertEqual(templates[0]["requirementIds"], ["SSY-LLR-003"])
        self.assertEqual(len(templates[0]["verifies"]), 1)
        self.assertEqual(len(templates[0]["verifies"][0]["raw"]), len("@verifies SSY-LLR-003"))
        self.assertTrue(any(i["code"] == "TW-GTEST-VERIFIES-DUPLICATE" and i["severity"] == "warning" for i in issues))

    def test_multi_id_tags_on_separate_lines(self):
        """GTest static scan: Multi-ID tags on separate lines.

        @verifies TW-LLR-162
        """
        templates, issues = scan("/// @verifies SSY-LLR-003\n/// @verifies SSY-LLR-004\n/// plain doc\nTEST(S, T) {}\n")
        self.assertEqual(templates[0]["requirementIds"], ["SSY-LLR-003", "SSY-LLR-004"])
        self.assertEqual([v["line"] for v in templates[0]["verifies"]], [1, 2])
        self.assertEqual(issues, [])

    def test_plain_line_comment_is_not_a_doc_comment(self):
        """GTest static scan: Plain line comment is not a doc comment.

        @verifies TW-LLR-162
        """
        templates, issues = scan("// @verifies SSY-LLR-001\nTEST(S, T) {}\n")
        self.assertEqual(templates[0]["verifies"], [])
        self.assertEqual(issues, [])

    def test_plain_block_comment_is_not_a_doc_comment(self):
        """GTest static scan: Plain /* */ block comment is not a doc comment.

        @verifies TW-LLR-162
        """
        templates, issues = scan("/* @verifies SSY-LLR-001 */\nTEST(S, T) {}\n")
        self.assertEqual(templates[0]["verifies"], [])
        self.assertEqual(issues, [])

    def test_block_doc_comments_slash_star_star_and_bang(self):
        """GTest static scan: Block doc comments /** */ and /*! */ are accepted.

        @verifies TW-LLR-162
        """
        for opener in ("/**", "/*!"):
            with self.subTest(opener=opener):
                templates, issues = scan(
                    f"{opener}\n * @verifies SSY-LLR-001\n * @verifies SSY-LLR-002 (b)\n */\nTEST(S, T) {{}}\n"
                )
                self.assertEqual(templates[0]["requirementIds"], ["SSY-LLR-001", "SSY-LLR-002"])
                self.assertEqual([v["line"] for v in templates[0]["verifies"]], [2, 3])
                self.assertEqual(issues, [])

    def test_line_doc_comments_group_across_lines(self):
        """GTest static scan: Line doc comments group across lines.

        @verifies TW-LLR-162
        """
        templates, issues = scan("/// doc text\n//! @verifies SSY-LLR-001\n/// @verifies SSY-LLR-002\nTEST(S, T) {}\n")
        self.assertEqual(templates[0]["requirementIds"], ["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual(issues, [])

    def test_unattached_annotation_produces_warning_not_template(self):
        """GTest static scan: Unattached annotation produces warning not template.

        @verifies TW-LLR-162
        """
        templates, issues = scan("/// @verifies SSY-LLR-001\nint unrelated = 1;\nTEST(S, T) {}\n")
        self.assertEqual(len(templates), 1)
        self.assertEqual(templates[0]["verifies"], [])
        unattached = [i for i in issues if i["code"] == "TW-GTEST-VERIFIES-UNATTACHED"]
        self.assertEqual(len(unattached), 1)
        self.assertEqual(unattached[0]["severity"], "warning")
        self.assertEqual(unattached[0]["subject"]["requirementId"], "SSY-LLR-001")
        self.assertEqual(unattached[0]["subject"]["line"], 1)

    def test_doc_at_end_of_file_is_unattached(self):
        """GTest static scan: Doc at end of file is unattached.

        @verifies TW-LLR-162
        """
        templates, issues = scan("/// @verifies SSY-LLR-001\n")
        self.assertEqual(templates, [])
        self.assertEqual([i["code"] for i in issues], ["TW-GTEST-VERIFIES-UNATTACHED"])

    def test_plain_comment_between_doc_and_macro_breaks_attachment(self):
        """GTest static scan: Plain comment between doc and macro breaks attachment.

        @verifies TW-LLR-162
        """
        templates, issues = scan("/// @verifies SSY-LLR-001\n// ordinary comment\nTEST(S, T) {}\n")
        self.assertEqual(templates[0]["verifies"], [])
        self.assertEqual([i["code"] for i in issues], ["TW-GTEST-VERIFIES-UNATTACHED"])

    def test_blank_line_between_doc_and_macro_is_allowed(self):
        """GTest static scan: Blank line between doc and macro is allowed.

        @verifies TW-LLR-162
        """
        templates, issues = scan("/// @verifies SSY-LLR-001\n\n\nTEST(S, T) {}\n")
        self.assertEqual(templates[0]["requirementIds"], ["SSY-LLR-001"])
        self.assertEqual(templates[0]["line"], 4)
        self.assertEqual(issues, [])

    def test_code_between_doc_and_macro_breaks_attachment(self):
        """GTest static scan: Code between doc and macro breaks attachment.

        @verifies TW-LLR-162
        """
        templates, issues = scan("/// @verifies SSY-LLR-001\nint x = 0;\nTEST(S, T) {}\n")
        self.assertEqual(templates[0]["verifies"], [])
        self.assertIn("TW-GTEST-VERIFIES-UNATTACHED", [i["code"] for i in issues])

    def test_string_literal_containing_fake_test_macro_is_ignored(self):
        """GTest static scan: String literal containing fake TEST macro is ignored.

        @verifies TW-LLR-162
        """
        source = 'const char *s = "/// @verifies SSY-LLR-001\\nTEST(Fake, Case) {}";\nTEST(Real, Case) {}\n'
        templates, issues = scan(source)
        self.assertEqual([t["gtestName"] for t in templates], ["Real.Case"])
        self.assertEqual(templates[0]["verifies"], [])
        self.assertEqual(issues, [])

    def test_raw_string_literal_containing_fake_macro_is_ignored(self):
        """GTest static scan: Raw string literal containing a fake macro is ignored.

        @verifies TW-LLR-162
        """
        source = 'const char *s = R"delim(\n/// @verifies SSY-LLR-001\nTEST(Fake, Case) {}\n)delim";\nTEST(Real, Case) {}\n'
        templates, issues = scan(source)
        self.assertEqual([t["gtestName"] for t in templates], ["Real.Case"])
        self.assertEqual(issues, [])

    def test_comment_inside_string_does_not_start_block_comment(self):
        """GTest static scan: Comment inside string does not start block comment.

        @verifies TW-LLR-162
        """
        source = 'const char *s = "/* not a comment";\n/// @verifies SSY-LLR-001\nTEST(S, T) {}\n'
        templates, issues = scan(source)
        self.assertEqual(templates[0]["requirementIds"], ["SSY-LLR-001"])

    def test_multiline_macro_head_is_recognised_by_token_scanner(self):
        """GTest static scan: Multiline macro head is recognised by token scanner.

        @verifies TW-LLR-162
        """
        source = "/// @verifies SSY-LLR-001\nTEST(\n  Suite,\n  Case\n) {\n}\n"
        templates, issues = scan(source)
        self.assertEqual(len(templates), 1)
        self.assertEqual(templates[0]["gtestName"], "Suite.Case")
        self.assertEqual(templates[0]["line"], 2)
        self.assertEqual(issues, [])

    def test_typed_test_family_is_not_supported(self):
        """GTest static scan: TYPED_TEST family is not supported.

        @verifies TW-LLR-162
        """
        source = "/// @verifies SSY-LLR-001\nTYPED_TEST(Suite, Case) {}\n/// @verifies SSY-LLR-002\nTYPED_TEST_P(Suite, Case) {}\nTEST(Real, Case) {}\n"
        templates, issues = scan(source)
        self.assertEqual([t["gtestName"] for t in templates], ["Real.Case"])
        self.assertEqual(templates[0]["verifies"], [])
        self.assertEqual(len([i for i in issues if i["code"] == "TW-GTEST-VERIFIES-UNATTACHED"]), 2)

    def test_identifier_containing_test_not_treated_as_macro(self):
        """GTest static scan: Identifier containing TEST not treated as macro.

        @verifies TW-LLR-162
        """
        templates, issues = scan("/// @verifies SSY-LLR-001\nMY_TEST(S, T) {}\nTESTX(S, T) {}\n")
        self.assertEqual(templates, [])

    def test_crlf_input_keeps_physical_line_numbers(self):
        """GTest static scan: CRLF input keeps physical line numbers.

        @verifies TW-LLR-162
        """
        templates, issues = scan("// header\r\n/// @verifies SSY-LLR-001\r\nTEST(S, T) {}\r\n")
        self.assertEqual(len(templates), 1)
        self.assertEqual(templates[0]["line"], 3)
        self.assertEqual(templates[0]["verifies"][0]["line"], 2)
        self.assertEqual(issues, [])


class ScanWorkspaceTests(unittest.TestCase):
    def _write(self, root: Path, rel: str, text: str | bytes) -> None:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            target.write_bytes(text)
        else:
            target.write_text(text, encoding="utf-8", newline="")

    def test_duplicate_non_parameterised_template_names_are_error(self):
        """GTest static scan: Duplicate non-parameterised template names are an error.

        @verifies TW-LLR-162
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write(root, "tests/a.cpp", "TEST(Dup, Case) {}\n")
            self._write(root, "tests/b.cpp", "TEST(Dup, Case) {}\n")
            result = scan_workspace_sources(root, "R")
            errors = [i for i in result["issues"] if i["code"] == "TW-GTEST-DUPLICATE-TEMPLATE"]
            self.assertEqual(len(errors), 2)
            self.assertTrue(all(i["severity"] == "error" for i in errors))

    def test_duplicate_test_p_template_names_do_not_trigger_duplicate_template_error(self):
        """GTest static scan: Duplicate TEST_P template names do not trigger a duplicate-template error.

        @verifies TW-LLR-162
        @verifies TW-LLR-163
        """
        # TEST_P identity is resolved from the registry heuristic; duplicates there become TEMPLATE-AMBIGUOUS at reconciliation.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write(root, "tests/a.cpp", "TEST_P(Param, Case) {}\n")
            self._write(root, "tests/b.cpp", "TEST_P(Param, Case) {}\n")
            result = scan_workspace_sources(root, "R")
            self.assertEqual([i for i in result["issues"] if i["code"] == "TW-GTEST-DUPLICATE-TEMPLATE"], [])
            self.assertEqual(len(result["templates"]), 2)
            self.assertNotEqual(result["templates"][0]["templateKey"], result["templates"][1]["templateKey"])

    def test_non_utf8_source_is_error_and_not_scanned(self):
        """GTest static scan: Non-UTF-8 source is an error and is not scanned.

        @verifies TW-LLR-162
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write(root, "tests/bad.cpp", b"\xff\xfeTEST(A, B) {}\n")
            result = scan_workspace_sources(root, "R")
            self.assertEqual(result["templates"], [])
            self.assertEqual([i["code"] for i in result["issues"]], ["TW-GTEST-SOURCE-ENCODING"])

    def test_nul_source_is_error_and_not_scanned(self):
        """GTest static scan: NUL source is an error and is not scanned.

        @verifies TW-LLR-162
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write(root, "tests/bad.cpp", "TEST(A, B) {}\x00\n")
            result = scan_workspace_sources(root, "R")
            self.assertEqual(result["templates"], [])
            self.assertEqual([i["code"] for i in result["issues"]], ["TW-GTEST-SOURCE-ENCODING"])

    def test_oversized_source_is_error_and_hashed_but_not_scanned(self):
        """GTest static scan: Oversized source is error and hashed but not scanned.

        @verifies TW-LLR-162
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            large = b"TEST(A, B) {}\n" + b" " * (MAX_SOURCE_BYTES + 1)
            self._write(root, "tests/big.cpp", large)
            small = "TEST(C, D) {}\n"
            self._write(root, "tests/small.cpp", small)
            result = scan_workspace_sources(root, "R")
            self.assertEqual([t["gtestName"] for t in result["templates"]], ["C.D"])
            self.assertEqual([i["code"] for i in result["issues"]], ["TW-GTEST-SOURCE-TOO-LARGE"])
            self.assertEqual(len(result["sourceFiles"]), 2)

    def test_utf8_bom_is_accepted(self):
        """GTest static scan: UTF-8 BOM is accepted.

        @verifies TW-LLR-162
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write(root, "tests/a.cpp", b"\xef\xbb\xbf/// @verifies SSY-LLR-001\nTEST(S, T) {}\n")
            result = scan_workspace_sources(root, "R")
            self.assertEqual(result["templates"][0]["requirementIds"], ["SSY-LLR-001"])
            self.assertEqual(result["templates"][0]["line"], 2)

    def test_binary_and_hidden_dirs_skipped(self):
        """GTest static scan: Binary and hidden dirs skipped.

        @verifies TW-LLR-162
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write(root, "tests/a.cpp", "TEST(A, B) {}\n")
            self._write(root, ".hidden/h.cpp", "TEST(H, B) {}\n")
            self._write(root, "build/g.cpp", "TEST(G, B) {}\n")
            self._write(root, "tests/a.txt", "TEST(T, B) {}\n")
            result = scan_workspace_sources(root, "R")
            self.assertEqual([t["gtestName"] for t in result["templates"]], ["A.B"])

    def test_test_source_dir_traversal_and_absolute_rejected(self):
        """GTest static scan: Test source dir traversal and absolute paths are rejected.

        @verifies TW-LLR-162
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for bad in ("../outside", "/etc", "a/../../b", "a\\..\\b", ""):
                with self.subTest(bad=bad):
                    with self.assertRaises(ConfigError):
                        scan_workspace_sources(root, "R", [bad])

    def test_test_source_dir_missing_is_config_error(self):
        """GTest static scan: Missing test source dir is a config error.

        @verifies TW-LLR-162
        """
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ConfigError):
                scan_workspace_sources(td, "R", ["tests/missing"])

    def test_symlinked_directory_escaping_workspace_rejected(self):
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as outside:
            root = Path(td)
            (Path(outside) / "x.cpp").write_text("TEST(X, Y) {}\n", encoding="utf-8")
            os.symlink(outside, root / "link")
            with self.assertRaises(ConfigError):
                scan_workspace_sources(root, "R", ["link"])

    def test_symlinked_source_file_is_not_followed(self):
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as outside:
            root = Path(td)
            (root / "tests").mkdir()
            real = Path(outside) / "real.cpp"
            real.write_text("TEST(Link, Case) {}\n", encoding="utf-8")
            os.symlink(real, root / "tests" / "link.cpp")
            (root / "tests" / "ok.cpp").write_text("TEST(Ok, Case) {}\n", encoding="utf-8")
            result = scan_workspace_sources(root, "R", ["tests"])
            self.assertEqual([t["gtestName"] for t in result["templates"]], ["Ok.Case"])

    def test_repo_key_non_empty_required(self):
        """GTest static scan: Non-empty repo key is required.

        @verifies TW-LLR-162
        """
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ConfigError):
                scan_workspace_sources(td, "  ")

    def test_multiple_source_dirs_deduplicated_and_sorted(self):
        """GTest static scan: Multiple source dirs deduplicated and sorted.

        @verifies TW-LLR-162
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._write(root, "tests/a.cpp", "TEST(A, B) {}\n")
            self._write(root, "tests/sub/b.cpp", "TEST(C, D) {}\n")
            result = scan_workspace_sources(root, "R", ["tests/sub", "tests", "tests"])
            self.assertEqual([t["gtestName"] for t in result["templates"]], ["A.B", "C.D"])
            self.assertEqual(len(result["sourceFiles"]), 2)


if __name__ == "__main__":
    unittest.main()
