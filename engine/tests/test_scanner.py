"""C/C++ lexer, satisfies annotation extraction, anchoring and line-number tests."""

from __future__ import annotations

import hashlib
import re
import unittest

from support import FIXED_TIME, build_files, scan_source, standard_csv

from traceweave_engine.config import DEFAULT_ID_PATTERN
from traceweave_engine.cscan import (
    TAG_RE,
    extract_annotations,
    group_comments,
    lex_c,
    next_code_token,
    parse_declaration,
)

PATTERN = re.compile(DEFAULT_ID_PATTERN)


class LexerTests(unittest.TestCase):
    def test_recognises_all_comment_forms_and_doc_flags(self):
        """Verify recognises all comment forms and doc flags.

        @verifies TW-LLR-145
        """
        source = (
            "/** doc block */\n"
            "/*! doc bang block */\n"
            "/// doc line\n"
            "//! doc bang line\n"
            "/* ordinary block */\n"
            "// ordinary line\n"
            "int x;\n"
        )
        lexed = lex_c(source)
        self.assertEqual(
            [(c.kind, c.doc, c.start_line, c.end_line) for c in lexed.comments],
            [
                ("block", True, 1, 1),
                ("block", True, 2, 2),
                ("line", True, 3, 3),
                ("line", True, 4, 4),
                ("block", False, 5, 5),
                ("line", False, 6, 6),
            ],
        )
        self.assertEqual(len(lexed.unterminated_comments), 0)
        self.assertEqual([t.text for t in lexed.tokens], ["int", "x", ";"])

    def test_strings_chars_and_raw_strings_are_not_comments(self):
        """Verify strings chars and raw strings are not comments.

        @verifies TW-LLR-145
        """
        source = (
            'const char *a = "/** @satisfies SSY-LLR-040 */";\n'
            'const char *b = "// @satisfies SSY-LLR-041 \\" still string";\n'
            "const char c = '/'; /* @satisfies SSY-LLR-001 */\n"
            'const char *raw = R"tag(/** @satisfies SSY-LLR-042 */)tag";\n'
            'const char *utf = u8"not /* a comment";\n'
        )
        lexed = lex_c(source)
        self.assertEqual(len(lexed.comments), 1)
        self.assertEqual(lexed.comments[0].start_line, 3)
        annotations = extract_annotations(group_comments(lexed.comments)[0], PATTERN)
        self.assertEqual([a.requirement_id for a in annotations.annotations], ["SSY-LLR-001"])
        self.assertEqual(annotations.empty, [])
        kinds = [t.kind for t in lexed.tokens]
        self.assertIn("string", kinds)
        self.assertIn("char", kinds)

    def test_tag_recognition_includes_backslash_and_literal_at_forms(self):
        """Verify tag recognition includes backslash and literal at forms.

        @verifies TW-LLR-146
        """
        tags = [m.group(1) for m in TAG_RE.finditer(r"@satisfies \satisfies at satisfies notsatisfies @satisfiesx")]
        self.assertEqual(tags, ["@satisfies", "\\satisfies", "at satisfies"])

    def test_unterminated_block_comment_is_recorded(self):
        """Verify unterminated block comment is recorded.

        @verifies TW-LLR-145
        @verifies TW-LLR-161
        """
        lexed = lex_c("int a;\n/* not closed @satisfies SSY-LLR-001\nint b;\n")
        self.assertEqual(len(lexed.unterminated_comments), 1)
        self.assertEqual(lexed.unterminated_comments[0].start_line, 2)
        self.assertEqual([t.text for t in lexed.tokens], ["int", "a", ";"])

    def test_comment_like_sequence_inside_raw_string_does_not_start_comment(self):
        """Verify comment like sequence inside raw string does not start comment.

        @verifies TW-LLR-145
        """
        source = 'auto s = R"xyz(/*)*/ // not comment)xyz";\n/** @satisfies SSY-LLR-001 */\nint f(void);\n'
        lexed = lex_c(source)
        self.assertEqual(len(lexed.comments), 1)
        self.assertEqual(lexed.comments[0].start_line, 2)


class AnnotationExtractionTests(unittest.TestCase):
    def test_multiline_doc_block_multi_ids_and_exact_line_numbers(self):
        """Verify multiline doc block multi ids and exact line numbers.

        @verifies TW-LLR-146
        @verifies TW-LLR-147
        """
        source = (
            "/**\n"  # 1
            " * @brief Add one to x.\n"  # 2
            " * @satisfies SSY-LLR-001, SSY-LLR-002; SSY-LLR-003\n"  # 3
            " * @satisfies SSY-LLR-004\n"  # 4
            " * @return x + 1\n"  # 5
            " */\n"  # 6
            "static int\n"  # 7
            "sample_anchor(int x)\n"  # 8
            "{\n"  # 9
            "    return x + 1;\n"  # 10
            "}\n"  # 11
        )
        model = scan_source(source, ids=["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003", "SSY-LLR-004"])
        self.assertEqual([g["requirementId"] for g in model["gaps"]], [])
        self.assertEqual(model["issues"], [])
        locations = model["codeLocations"]
        self.assertEqual(
            [loc["requirementId"] for loc in locations],
            ["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003", "SSY-LLR-004"],
        )
        for index, loc in enumerate(locations):
            self.assertEqual(loc["uid"], f"loc-{index + 1:04d}")
            self.assertEqual(loc["file"], "src/sample.c")
            self.assertEqual(loc["symbol"], "sample_anchor")
            self.assertEqual(loc["signature"], "static int sample_anchor(int x)")
            self.assertEqual(loc["anchorLine"], 7)
            self.assertEqual(loc["commentStartLine"], 1)
            self.assertEqual(loc["commentEndLine"], 6)
            self.assertEqual(loc["endLine"], 11)
            self.assertEqual(loc["tag"], "@satisfies")
            self.assertEqual(loc["tagLine"], 3 if index < 3 else 4)
            self.assertEqual(loc["rawValue"], loc["requirementId"])
            self.assertEqual(loc["evidence"], f"@satisfies {loc['requirementId']}")
            self.assertEqual(loc["status"], "linked")
        self.assertEqual(model["stats"]["validLocations"], 4)
        self.assertEqual(model["stats"]["totalAnnotations"], 4)

    def test_space_and_tab_separated_multiple_ids_on_one_line(self):
        """Verify space and tab separated multiple ids on one line.

        @verifies TW-LLR-146
        """
        source = "/* @satisfies SSY-LLR-001 SSY-LLR-002\tSSY-LLR-003 */\nint f(void) { return 0; }\n"
        model = scan_source(source, ids=["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003"])
        self.assertEqual([loc["requirementId"] for loc in model["codeLocations"]], ["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003"])
        for loc in model["codeLocations"]:
            self.assertEqual(loc["commentStartLine"], 1)
            self.assertEqual(loc["commentEndLine"], 1)
            self.assertEqual(loc["tagLine"], 1)
            self.assertEqual(loc["anchorLine"], 2)
            self.assertEqual(loc["symbol"], "f")

    def test_all_label_spellings_and_multiple_tags_on_one_line(self):
        """Verify all label spellings and multiple tags on one line.

        @verifies TW-LLR-145
        @verifies TW-LLR-146
        """
        source = (
            "// \\satisfies SSY-LLR-001\n"
            "// at satisfies SSY-LLR-002\n"
            "/** @satisfies SSY-LLR-003 @satisfies SSY-LLR-004 at satisfies SSY-LLR-005 */\n"
            "int f(void);\n"
        )
        model = scan_source(source, ids=[f"SSY-LLR-00{i}" for i in range(1, 6)])
        locs = model["codeLocations"]
        self.assertEqual([loc["tag"] for loc in locs], ["\\satisfies", "at satisfies", "@satisfies", "@satisfies", "at satisfies"])
        self.assertEqual([loc["tagLine"] for loc in locs], [1, 2, 3, 3, 3])
        self.assertEqual([loc["evidence"] for loc in locs], [
            "\\satisfies SSY-LLR-001",
            "at satisfies SSY-LLR-002",
            "@satisfies SSY-LLR-003",
            "@satisfies SSY-LLR-004",
            "at satisfies SSY-LLR-005",
        ])
        # Two line comments are one logical group; the block comment is its own group.
        self.assertEqual([(loc["commentStartLine"], loc["commentEndLine"]) for loc in locs], [(1, 2), (1, 2), (3, 3), (3, 3), (3, 3)])
        self.assertEqual({loc["symbol"] for loc in locs}, {"f"})
        self.assertEqual(model["issues"], [])

    def test_line_comment_group_spans_and_anchors_to_next_declaration(self):
        """Verify line comment group spans and anchors to next declaration.

        @verifies TW-LLR-145
        @verifies TW-LLR-147
        """
        source = (
            "/// @satisfies SSY-LLR-001\n"
            "/// Supporting documentation continues here.\n"
            "/// @satisfies SSY-LLR-002\n"
            "int grouped_decl(void);\n"
        )
        model = scan_source(source, ids=["SSY-LLR-001", "SSY-LLR-002"])
        locs = model["codeLocations"]
        self.assertEqual(len(locs), 2)
        for loc in locs:
            self.assertEqual((loc["commentStartLine"], loc["commentEndLine"]), (1, 3))
            self.assertEqual((loc["anchorLine"], loc["endLine"]), (4, 4))
            self.assertEqual(loc["symbol"], "grouped_decl")
            self.assertEqual(loc["signature"], "int grouped_decl(void)")
        self.assertEqual([loc["tagLine"] for loc in locs], [1, 3])

    def test_ordinary_comments_and_bang_doc_styles_are_processed(self):
        """Verify ordinary comments and bang doc styles are processed.

        @verifies TW-LLR-145
        """
        source = (
            "/** @satisfies SSY-LLR-001 */\n"
            "int doc_block(void);\n"
            "/*! @satisfies SSY-LLR-002 */\n"
            "int doc_bang_block(void);\n"
            "/// @satisfies SSY-LLR-003\n"
            "int doc_line(void);\n"
            "//! @satisfies SSY-LLR-004\n"
            "int doc_bang_line(void);\n"
            "/* Ordinary block with @satisfies SSY-LLR-005 */\n"
            "int ordinary_block(void);\n"
            "// Ordinary line with @satisfies SSY-LLR-006\n"
            "int ordinary_line(void);\n"
        )
        model = scan_source(source, ids=[f"SSY-LLR-00{i}" for i in range(1, 7)])
        self.assertEqual([loc["requirementId"] for loc in model["codeLocations"]], [f"SSY-LLR-00{i}" for i in range(1, 7)])
        self.assertEqual(
            [loc["symbol"] for loc in model["codeLocations"]],
            ["doc_block", "doc_bang_block", "doc_line", "doc_bang_line", "ordinary_block", "ordinary_line"],
        )
        self.assertEqual(model["issues"], [])

    def test_brief_mention_without_label_is_not_an_annotation(self):
        """Verify brief mention without label is not an annotation.

        @verifies TW-LLR-146
        """
        source = "/** @brief Mentions satisfies SSY-LLR-001 and @satisfiedby in prose. */\nint f(void);\n"
        model = scan_source(source)
        self.assertEqual(model["codeLocations"], [])
        self.assertEqual(model["issues"], [])
        self.assertEqual(model["codeContents"]["src/sample.c"], source)

    def test_string_and_char_pseudo_annotations_are_never_locations(self):
        """Verify string and char pseudo annotations are never locations.

        @verifies TW-LLR-145
        """
        source = (
            "#include <stdint.h>\n"
            'static const char *a = "/** @satisfies SSY-LLR-040 */";\n'
            'static const char *b = "// @satisfies SSY-LLR-041";\n'
            'static const char *c = "/* @satisfies SSY-LLR-042 */";\n'
            "static const char ch = '/';\n"
            "static const char ch2 = '\"';\n"
            'static const char *raw = R"tag(/** @satisfies SSY-LLR-043 */ at satisfies SSY-LLR-044)tag";\n'
            'static const char *open = "/*"; /** @satisfies SSY-LLR-001 */\n'
            "int real_target(void);\n"
        )
        model = scan_source(source)
        locs = model["codeLocations"]
        self.assertEqual([(loc["requirementId"], loc["symbol"]) for loc in locs], [("SSY-LLR-001", "real_target")])
        self.assertEqual(model["stats"]["totalAnnotations"], 1)
        self.assertEqual(model["stats"]["orphanReferences"], 0)
        self.assertEqual(model["issues"], [])

    def test_crlf_and_utf8_bom_keep_line_numbers_and_full_decoded_source(self):
        """Verify crlf and utf8 bom keep line numbers and full decoded source.

        @verifies TW-LLR-147
        @verifies TW-LLR-149
        """
        source = (
            "/**\n"
            " * @satisfies SSY-LLR-001\n"
            " */\n"
            "int windows_decl(void)\n"
            "{\n"
            "    return 0;\n"
            "}\n"
        )
        crlf = source.replace("\n", "\r\n")
        raw = b"\xef\xbb\xbf" + crlf.encode("utf-8")
        model = build_files({"requirements/llr.doors.csv": standard_csv(["SSY-LLR-001"]), "src/win.c": raw})
        self.assertEqual(model["issues"], [])
        loc = model["codeLocations"][0]
        self.assertEqual((loc["commentStartLine"], loc["commentEndLine"], loc["tagLine"], loc["anchorLine"], loc["endLine"]), (1, 3, 2, 4, 7))
        self.assertEqual(loc["symbol"], "windows_decl")
        self.assertEqual(loc["signature"], "int windows_decl(void)")
        # codeContents is the complete decoded text including the original CRLF line endings (BOM consumed by UTF-8-SIG).
        self.assertEqual(model["codeContents"]["src/win.c"], crlf)
        self.assertEqual(model["sources"]["codeFiles"][0]["sha256"], hashlib.sha256(raw).hexdigest())

    def test_empty_or_non_id_tag_values_produce_warning_issue(self):
        """Verify empty or non id tag values produce warning issue.

        @verifies TW-LLR-146
        @verifies TW-LLR-154
        """
        source = (
            "/** @satisfies */\n"  # line 1
            "int first(void);\n"
            "// @satisfies TBD\n"  # line 3
            "int second(void);\n"
            "/** @satisfies SSY-LLR-001, not-a-requirement */\n"  # line 5
            "int third(void);\n"
        )
        model = scan_source(source)
        self.assertEqual([(loc["requirementId"], loc["symbol"]) for loc in model["codeLocations"]], [("SSY-LLR-001", "third")])
        empties = [issue for issue in model["issues"] if issue["code"] == "EMPTY_SATISFIES"]
        self.assertEqual([(i["severity"], i["line"], i["requirementId"]) for i in empties], [("warning", 1, None), ("warning", 3, None)])
        self.assertEqual(len(model["issues"]), 2)
        self.assertEqual(model["stats"]["issues"], 2)
        self.assertEqual(model["stats"]["totalAnnotations"], 1)
        self.assertEqual(model["stats"]["validLocations"], 1)
        self.assertEqual([loc["requirementId"] for loc in model["codeLocations"]], ["SSY-LLR-001"])

    def test_another_label_line_in_same_block_does_not_leak_into_previous_value(self):
        """Verify another label line in same block does not leak into previous value.

        @verifies TW-LLR-146
        """
        source = "/**\n * @satisfies SSY-LLR-001\n * @param x value\n * @satisfies SSY-LLR-002\n */\nint f(int x);\n"
        model = scan_source(source, ids=["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual([loc["requirementId"] for loc in model["codeLocations"]], ["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual([loc["tagLine"] for loc in model["codeLocations"]], [2, 4])
        self.assertEqual(model["issues"], [])


class AnchoringTests(unittest.TestCase):
    def test_intervening_plain_comments_are_skipped(self):
        """Verify intervening plain comments are skipped.

        @verifies TW-LLR-147
        """
        source = (
            "/** @satisfies SSY-LLR-001 */\n"  # 1
            "// plain intervening note\n"  # 2
            "/* another block without any label */\n"  # 3
            "static int target(void) { return 1; }\n"  # 4
        )
        model = scan_source(source)
        loc = model["codeLocations"][0]
        self.assertEqual((loc["symbol"], loc["anchorLine"], loc["endLine"]), ("target", 4, 4))
        self.assertEqual(loc["signature"], "static int target(void)")

    def test_two_annotation_comments_before_one_declaration_both_attach(self):
        """Verify two annotation comments before one declaration both attach.

        @verifies TW-LLR-147
        """
        source = (
            "/** @satisfies SSY-LLR-001 */\n"
            "/** @satisfies SSY-LLR-002 */\n"
            "int shared(void);\n"
        )
        model = scan_source(source, ids=["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual([(loc["symbol"], loc["anchorLine"], loc["commentStartLine"], loc["tagLine"]) for loc in model["codeLocations"]], [("shared", 3, 1, 1), ("shared", 3, 2, 2)])

    def test_same_requirement_multiple_places_still_one_covered_requirement(self):
        """Verify same requirement multiple places still one covered requirement.

        @verifies TW-LLR-153
        """
        source = (
            "/** @satisfies SSY-LLR-001 */\n"
            "int first_place(void);\n"
            "/* @satisfies SSY-LLR-001 */\n"
            "int second_place(void);\n"
        )
        model = scan_source(source)
        self.assertEqual([loc["uid"] for loc in model["codeLocations"]], ["loc-0001", "loc-0002"])
        self.assertEqual([loc["requirementId"] for loc in model["codeLocations"]], ["SSY-LLR-001", "SSY-LLR-001"])
        stats = model["stats"]
        self.assertEqual((stats["requirements"], stats["covered"], stats["gaps"], stats["validLocations"], stats["orphanReferences"], stats["totalAnnotations"]), (1, 1, 0, 2, 0, 2))
        self.assertEqual(stats["coveragePct"], 100.0)
        self.assertEqual(model["gaps"], [])
        self.assertEqual(model["issues"], [])

    def test_orphan_reference_is_linked_to_nothing_and_reported(self):
        """Verify orphan reference is linked to nothing and reported.

        @verifies TW-LLR-153
        @verifies TW-LLR-154
        """
        source = "/**\n * @satisfies SSY-LLR-099\n */\nint orphan_decl(void);\n"
        model = scan_source(source)
        loc = model["codeLocations"][0]
        self.assertEqual(loc["status"], "orphan")
        self.assertEqual(loc["requirementId"], "SSY-LLR-099")
        self.assertEqual(model["orphans"], [{"requirementId": "SSY-LLR-099", "file": "src/sample.c", "line": 2, "symbol": "orphan_decl", "uid": "loc-0001", "evidence": "@satisfies SSY-LLR-099"}])
        self.assertEqual(len(model["issues"]), 1)
        issue = model["issues"][0]
        self.assertEqual((issue["severity"], issue["code"], issue["file"], issue["line"], issue["requirementId"]), ("warning", "ORPHAN_REFERENCE", "src/sample.c", 2, "SSY-LLR-099"))
        self.assertEqual([gap["requirementId"] for gap in model["gaps"]], ["SSY-LLR-001"])
        self.assertEqual(model["stats"], {"requirements": 1, "covered": 0, "gaps": 1, "coveragePct": 0.0, "validLocations": 0, "orphanReferences": 1, "totalAnnotations": 1, "issues": 1})

    def test_comment_before_eof_or_non_declaration_is_reported_unattached(self):
        source = "/** @satisfies SSY-LLR-001 */\nint trailing_comment_marker;\n"  # attached; second comment below is EOF
        model = scan_source(source, ids=["SSY-LLR-001", "SSY-LLR-002"])  # second gap
        self.assertEqual([loc["symbol"] for loc in model["codeLocations"]], ["trailing_comment_marker"])
        source2 = "/** @satisfies SSY-LLR-002 */\n"
        model2 = scan_source(source2, ids=["SSY-LLR-001", "SSY-LLR-002"])
        self.assertEqual(model2["codeLocations"], [])
        self.assertEqual([(i["code"], i["line"], i["requirementId"]) for i in model2["issues"]], [("UNATTACHED_ANNOTATION", 1, "SSY-LLR-002")])
        self.assertEqual(model2["issues"][0]["severity"], "warning")

    def test_ternary_like_or_assignment_is_not_mistaken_for_a_function(self):
        """Verify ternary like or assignment is not mistaken for a function.

        @verifies TW-LLR-147
        """
        source = "/** @satisfies SSY-LLR-001 */\nint value = compute(3);\n"
        model = scan_source(source)
        # A variable with an initializer is the declaration; the function call is not the symbol.
        self.assertEqual(model["codeLocations"][0]["symbol"], "value")
        self.assertEqual(model["codeLocations"][0]["signature"], "int value")


class DirectDeclarationTests(unittest.TestCase):
    """Reader-level checks for symbol/signature/anchor/end on varied declarations."""

    def declaration(self, source: str):
        lexed = lex_c(source)
        return parse_declaration(lexed.tokens, source, 0)

    def test_functions(self):
        """Verify functions.

        @verifies TW-LLR-147
        """
        cases = {
            "int foo(int a) { return a; }": ("foo", "int foo(int a)", 1, 1),
            "static const unsigned long long\nfoo(const char *p,\n    int n)\n{\n    return 0;\n}": ("foo", "static const unsigned long long foo(const char *p, int n)", 1, 6),
            "extern int foo(const char *p);": ("foo", "extern int foo(const char *p)", 1, 1),
            "char *foo(void) { return 0; }": ("foo", "char *foo(void)", 1, 1),
            "__attribute__((noreturn)) static void die(void) { for(;;){} }": ("die", "__attribute__((noreturn)) static void die(void)", 1, 1),
            "static void die(void) __attribute__((noreturn)) { for(;;){} }": ("die", "static void die(void) __attribute__((noreturn))", 1, 1),
            "void foo() noexcept(true) { }": ("foo", "void foo() noexcept(true)", 1, 1),
            "virtual int foo(int x) const = 0;": ("foo", "virtual int foo(int x) const = 0", 1, 1),
            "template <typename T>\nT max_value(T a, T b) { return a > b ? a : b; }": ("max_value", "template <typename T> T max_value(T a, T b)", 1, 2),
            'extern "C" int foo(void);': ("foo", 'extern "C" int foo(void)', 1, 1),
        }
        for source, expected in cases.items():
            with self.subTest(source=source.splitlines()[0]):
                decl = self.declaration(source)
                self.assertIsNotNone(decl)
                self.assertEqual((decl.symbol, decl.signature, decl.anchor_line, decl.end_line), expected)

    def test_cpp_qualified_methods_constructors_and_trailing_return(self):
        """Verify cpp qualified methods constructors and trailing return.

        @verifies TW-LLR-147
        """
        cases = {
            "int Alert::update(int x) const override { return x; }": ("Alert::update", "int Alert::update(int x) const override"),
            "int ns::Foo::update(int x) { return x; }": ("ns::Foo::update", "int ns::Foo::update(int x)"),
            "Foo::Foo(int x) : x_(x), y_(0) { }": ("Foo::Foo", "Foo::Foo(int x) : x_(x), y_(0)"),
            "Foo::~Foo() { }": ("Foo::~Foo", "Foo::~Foo()"),
            "auto foo(int x) -> int { return x; }": ("foo", "auto foo(int x) -> int"),
            "auto foo(int x) const -> int { return x; }": ("foo", "auto foo(int x) const -> int"),
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                decl = self.declaration(source)
                self.assertIsNotNone(decl)
                self.assertEqual((decl.symbol, decl.signature), expected)

    def test_variables_typedefs_structs_macros_and_function_pointers(self):
        """Verify variables typedefs structs macros and function pointers.

        @verifies TW-LLR-147
        """
        cases = {
            "static const uint32_t table[MAX] = {1, 2, 3};": ("table", "static const uint32_t table[MAX]", 1, 1),
            'static const struct Entry table[] = {\n {1, "x"},\n {2, "y"}\n};\n': ("table", "static const struct Entry table[]", 1, 4),
            "typedef struct Node {\n int v;\n} Node;": ("Node", "typedef struct Node", 1, 3),
            "typedef struct {\n int v;\n} Node_t;": ("Node_t", "typedef struct", 1, 3),
            "struct Foo {\n int v;\n};": ("Foo", "struct Foo", 1, 3),
            "static struct Foo foo_instance = { 0 };": ("foo_instance", "static struct Foo foo_instance", 1, 1),
            "#define MAX(a, b) ((a) > (b) ? (a) : (b))": ("MAX", "#define MAX(a, b) ((a) > (b) ? (a) : (b))", 1, 1),
            "#define FOO(x) \\\n  do { x++; } while (0)\n": ("FOO", "#define FOO(x) do { x++; } while (0)", 1, 2),
            "static int (*handler)(int) = 0;": ("handler", "static int (*handler)(int)", 1, 1),
            "typedef void (*callback_t)(int);": ("callback_t", "typedef void (*callback_t)(int)", 1, 1),
            "static int a = 1, b = 2;": ("a", "static int a", 1, 1),
            "static const uint32_t table[] = {\n [0] = 1,\n [1] = 2\n};": ("table", "static const uint32_t table[]", 1, 4),
        }
        for source, expected in cases.items():
            with self.subTest(source=source.splitlines()[0]):
                decl = self.declaration(source)
                self.assertIsNotNone(decl)
                self.assertEqual((decl.symbol, decl.signature, decl.anchor_line, decl.end_line), expected)

    def test_preprocessor_conditionals_between_comment_and_declaration_are_skipped(self):
        """Verify preprocessor conditionals between comment and declaration are skipped.

        @verifies TW-LLR-147
        """
        source = "#ifdef CONFIG_X\nint guarded(void);\n#endif\n"
        lexed = lex_c(source)
        start = next_code_token(lexed.tokens, 0)
        decl = parse_declaration(lexed.tokens, source, start)
        self.assertIsNotNone(decl)
        self.assertEqual((decl.symbol, decl.anchor_line, decl.end_line), ("guarded", 2, 2))

    def test_non_declarations_are_rejected(self):
        """Verify non declarations are rejected.

        @verifies TW-LLR-148
        """
        for source in ("if (x) { y(); }", "return foo(1);", "}", "int", ""):
            with self.subTest(source=source):
                self.assertIsNone(self.declaration(source) if source else None)


if __name__ == "__main__":
    unittest.main()
