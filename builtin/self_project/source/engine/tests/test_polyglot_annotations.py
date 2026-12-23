"""Polyglot annotation extraction tests: Python docstrings and JS/TS comments."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from support import build_files, standard_csv

from traceweave_engine.builder import extract_model_annotations
from traceweave_engine.config import DEFAULT_EXTENSIONS, EngineConfig, load_config, with_overrides
from traceweave_engine.verify import verify_model


def line_of(source: str, needle: str) -> int:
    """1-based physical line of the first line containing ``needle``."""
    for index, line in enumerate(source.split("\n"), start=1):
        if needle in line:
            return index
    raise AssertionError(f"needle {needle!r} not found")


def extract(language: str, rel_file: str, source: str) -> dict:
    return extract_model_annotations(language, rel_file, source)


def make_run(**overrides) -> dict:
    run = {
        "schemaVersion": "traceweave.verification-run/v1",
        "reportSha256": "a" * 64,
        "metadataSha256": "b" * 64,
        "sourceDigest": "sha256:" + "c" * 64,
        "commit": "0123456789abcdef",
        "producer": "github-actions",
        "workflow": "CI",
        "runId": "1001",
        "runAttempt": "1",
        "job": "engine-tests",
        "runnerOs": "Linux",
        "pythonVersion": "3.12",
        "generatedAt": "2026-11-18T00:00:05Z",
        "cases": [],
    }
    run.update(overrides)
    return run


IDS3 = ["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003"]


class DefaultExtensionTests(unittest.TestCase):
    def test_polyglot_default_extensions_are_present_and_keep_c_cpp(self):
        expected = {
            ".py": "python",
            ".js": "javascript",
            ".jsx": "javascript",
            ".mjs": "javascript",
            ".cjs": "javascript",
            ".ts": "typescript",
            ".tsx": "typescript",
        }
        for ext, language in expected.items():
            self.assertEqual(DEFAULT_EXTENSIONS[ext], language)
        c_cpp = {
            ".c": "c", ".h": "c", ".cc": "cpp", ".cpp": "cpp", ".cxx": "cpp",
            ".hpp": "cpp", ".hh": "cpp", ".hxx": "cpp",
        }
        for ext, language in c_cpp.items():
            self.assertEqual(DEFAULT_EXTENSIONS[ext], language)
        self.assertEqual(len(DEFAULT_EXTENSIONS), 15)

    def test_config_list_and_dict_enable_polyglot_languages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "traceweave.json").write_text(
                '{"codeExtensions": [".py", ".ts", ".c"]}', encoding="utf-8"
            )
            cfg = load_config(root)
            self.assertEqual(
                cfg.code_extensions, {".py": "python", ".ts": "typescript", ".c": "c"}
            )
            (root / "traceweave.json").write_text(
                '{"codeExtensions": {".py": "python", ".jsx": "javascript"}}', encoding="utf-8"
            )
            cfg = load_config(root)
            self.assertEqual(cfg.code_extensions, {".py": "python", ".jsx": "javascript"})
            overridden = with_overrides(cfg, name="N")
            self.assertEqual(overridden.code_extensions, cfg.code_extensions)

    def test_explicit_code_extensions_restrict_scanned_files(self):
        cfg = EngineConfig(code_extensions={".py": "python", ".c": "c"})
        files = {
            "requirements/llr.doors.csv": standard_csv(IDS3),
            "src/a.py": '"""@satisfies SSY-LLR-001"""\ndef a():\n    pass\n',
            "src/b.js": "/** @satisfies SSY-LLR-002 */\nfunction b() {}\n",
            "src/c.c": "/** @satisfies SSY-LLR-003 */\nint c(void);\n",
        }
        model = build_files(files, config=cfg)
        self.assertEqual(
            [(entry["file"], entry["language"]) for entry in model["sources"]["codeFiles"]],
            [("src/a.py", "python"), ("src/c.c", "c")],
        )
        self.assertEqual(
            [loc["requirementId"] for loc in model["codeLocations"]],
            ["SSY-LLR-001", "SSY-LLR-003"],
        )
        self.assertEqual(verify_model(model), [])


class PythonExtractionTests(unittest.TestCase):
    def test_module_class_method_function_docstrings_and_aliases(self):
        source = '''"""Service module.

@satisfies SSY-LLR-001 SSY-LLR-002
"""
import os

# @satisfies SSY-LLR-003
@decorator
def decorated():
    return "@satisfies SSY-LLR-999"

class Widget:
    """Widget docs.

    at satisfies SSY-LLR-004
    """

    @classmethod
    def build(cls):
        r"""Build docs.

        \\satisfies SSY-LLR-005
        """
        return "@satisfies SSY-LLR-998"

async def fetch():
    """@satisfies SSY-LLR-006"""
    return "@verifies SSY-LLR-001"
'''
        result = extract("python", "src/app.py", source)
        self.assertEqual(result["language"], "python")
        hits = [(h["requirementId"], h["symbol"], h["tag"]) for h in result["satisfies"]]
        self.assertEqual(
            hits,
            [
                ("SSY-LLR-001", "app", "@satisfies"),
                ("SSY-LLR-002", "app", "@satisfies"),
                ("SSY-LLR-003", "decorated", "@satisfies"),
                ("SSY-LLR-004", "Widget", "at satisfies"),
                ("SSY-LLR-005", "Widget.build", "\\satisfies"),
                ("SSY-LLR-006", "fetch", "@satisfies"),
            ],
        )
        by_id = {h["requirementId"]: h for h in result["satisfies"]}
        module_hit = by_id["SSY-LLR-001"]
        self.assertEqual(module_hit["commentStartLine"], 1)
        self.assertEqual(module_hit["commentEndLine"], 4)
        self.assertEqual(module_hit["tagLine"], 3)
        self.assertEqual(module_hit["anchorLine"], line_of(source, "import os"))
        self.assertEqual(module_hit["endLine"], len(source.rstrip("\n").split("\n")))
        decorated = by_id["SSY-LLR-003"]
        self.assertEqual(decorated["commentStartLine"], 7)
        self.assertEqual(decorated["commentEndLine"], 7)
        self.assertEqual(decorated["tagLine"], 7)
        self.assertEqual(decorated["anchorLine"], line_of(source, "def decorated"))
        self.assertEqual(decorated["signature"], "def decorated():")
        widget = by_id["SSY-LLR-004"]
        self.assertEqual(widget["symbol"], "Widget")
        self.assertEqual(widget["anchorLine"], line_of(source, "class Widget"))
        self.assertEqual(widget["commentStartLine"], widget["anchorLine"] + 1)
        self.assertEqual(widget["tagLine"], line_of(source, "at satisfies SSY-LLR-004"))
        self.assertEqual(widget["commentEndLine"], widget["tagLine"] + 1)
        self.assertEqual(widget["endLine"], line_of(source, 'return "@satisfies SSY-LLR-998"'))
        build_hit = by_id["SSY-LLR-005"]
        self.assertEqual(build_hit["symbol"], "Widget.build")
        self.assertEqual(build_hit["signature"], "def build(cls):")
        self.assertEqual(build_hit["anchorLine"], line_of(source, "def build"))
        self.assertEqual(build_hit["tagLine"], line_of(source, "\\satisfies SSY-LLR-005"))
        fetch = by_id["SSY-LLR-006"]
        self.assertEqual(fetch["symbol"], "fetch")
        self.assertEqual(fetch["commentStartLine"], fetch["tagLine"])
        self.assertEqual(fetch["commentEndLine"], fetch["tagLine"])
        self.assertEqual(fetch["anchorLine"], line_of(source, "async def fetch"))
        self.assertEqual(result["verifies"], [])
        self.assertEqual(result["unattachedSatisfies"], [])
        self.assertEqual(result["emptySatisfies"], [])
        self.assertEqual(result["verifiesIssues"], [])
        self.assertEqual(result["syntaxErrors"], [])

    def test_ordinary_strings_are_never_annotations(self):
        source = '''g = "@satisfies SSY-LLR-001"

def f():
    x = "@satisfies SSY-LLR-001"
    """@satisfies SSY-LLR-002"""
    return "@verifies SSY-LLR-001"

class C:
    x = "# @satisfies SSY-LLR-003"
'''
        result = extract("python", "src/strings.py", source)
        self.assertEqual(result["satisfies"], [])
        self.assertEqual(result["verifies"], [])
        self.assertEqual(result["verifiesIssues"], [])
        self.assertEqual(result["unattachedSatisfies"], [])
        self.assertEqual(result["emptySatisfies"], [])

    def test_unicode_columns_empty_and_unattached_leading_comments(self):
        source = '''class Café:
    """Résumé docs.

    @satisfies SSY-LLR-001
    """

    def méthode(self):
        """@satisfies"""
        pass

# @satisfies SSY-LLR-002
if True:
    pass
'''
        result = extract("python", "src/unicode.py", source)
        self.assertEqual(
            [(h["requirementId"], h["symbol"]) for h in result["satisfies"]],
            [("SSY-LLR-001", "Café")],
        )
        self.assertEqual(
            [(e["tag"], e["tagLine"], e["rawValue"]) for e in result["emptySatisfies"]],
            [("@satisfies", line_of(source, '"""@satisfies"""'), "")],
        )
        self.assertEqual(
            [u["requirementId"] for u in result["unattachedSatisfies"]], ["SSY-LLR-002"]
        )
        self.assertEqual(result["verifiesIssues"], [])

    def test_syntax_error_is_reported_not_raised(self):
        result = extract("python", "src/broken.py", "def broken(:\n    pass\n")
        self.assertEqual(result["satisfies"], [])
        self.assertEqual(len(result["syntaxErrors"]), 1)
        self.assertGreaterEqual(result["syntaxErrors"][0]["line"], 1)


class PythonVerificationExtractionTests(unittest.TestCase):
    def test_stable_test_ids_and_invalid_verifies_locations(self):
        source = '''"""Module docs.

@verifies SSY-LLR-001
"""

class TestService:
    """Service tests.

    @satisfies SSY-LLR-001
    @verifies SSY-LLR-001
    """

    def test_alpha(self):
        """Alpha.

        @verifies SSY-LLR-001
        @verifies SSY-LLR-002 SSY-LLR-003
        """
        pass

    def helper(self):
        """@verifies SSY-LLR-002"""

    def test_empty(self):
        """@verifies"""

    def test_unknown(self):
        """@verifies SSY-LLR-999"""

    async def test_async(self):
        """@verifies SSY-LLR-002"""

def test_module():
    """@verifies SSY-LLR-003"""
'''
        result = extract("python", "tests/unit/test_service.py", source)
        hits = [(h["testId"], h["requirementId"], h["symbol"]) for h in result["verifies"]]
        self.assertEqual(
            hits,
            [
                (
                    "tests/unit/test_service.py::TestService::test_alpha",
                    "SSY-LLR-001",
                    "TestService.test_alpha",
                ),
                (
                    "tests/unit/test_service.py::TestService::test_alpha",
                    "SSY-LLR-002",
                    "TestService.test_alpha",
                ),
                (
                    "tests/unit/test_service.py::TestService::test_alpha",
                    "SSY-LLR-003",
                    "TestService.test_alpha",
                ),
                (
                    "tests/unit/test_service.py::TestService::test_unknown",
                    "SSY-LLR-999",
                    "TestService.test_unknown",
                ),
                (
                    "tests/unit/test_service.py::TestService::test_async",
                    "SSY-LLR-002",
                    "TestService.test_async",
                ),
                ("tests/unit/test_service.py::test_module", "SSY-LLR-003", "test_module"),
            ],
        )
        module_tag = line_of(source, '"""Module docs.') + 2
        class_tag = line_of(source, "class TestService") + 4
        helper_tag = line_of(source, "def helper") + 1
        empty_tag = line_of(source, "def test_empty") + 1
        issues = [(i["code"], i["line"], i["requirementId"]) for i in result["verifiesIssues"]]
        self.assertEqual(
            issues,
            [
                ("INVALID_VERIFIES_LOCATION", module_tag, "SSY-LLR-001"),
                ("INVALID_VERIFIES_LOCATION", class_tag, "SSY-LLR-001"),
                ("INVALID_VERIFIES_LOCATION", helper_tag, "SSY-LLR-002"),
                ("EMPTY_VERIFIES", empty_tag, None),
            ],
        )
        # The satisfies tag in the test class docstring is still an implementation anchor.
        self.assertEqual(
            [(h["requirementId"], h["symbol"]) for h in result["satisfies"]],
            [("SSY-LLR-001", "TestService")],
        )

    def test_test_file_detection_scope_and_nesting(self):
        simple = 'def test_fn():\n    """@verifies SSY-LLR-001"""\n'
        result = extract("python", "src/test_top.py", simple)
        self.assertEqual([h["testId"] for h in result["verifies"]], ["src/test_top.py::test_fn"])
        result = extract("python", "pkg/tests/unit/test_nested.py", simple)
        self.assertEqual(
            [h["testId"] for h in result["verifies"]],
            ["pkg/tests/unit/test_nested.py::test_fn"],
        )
        for rel in ("tests/helpers.py", "tests/unit/check_x.py", "src/app.py"):
            with self.subTest(rel=rel):
                result = extract("python", rel, simple)
                self.assertEqual(result["verifies"], [])
                self.assertEqual(
                    [i["code"] for i in result["verifiesIssues"]], ["VERIFICATION_NOT_TEST"]
                )
        nested = '''def outer():
    class Inner:
        def test_m(self):
            """@verifies SSY-LLR-001"""
            pass
    def test_inner():
        """@verifies SSY-LLR-002"""
        pass

class Outer:
    class Inner:
        def test_deep(self):
            """@verifies SSY-LLR-003"""

    def check_not_test(self):
        """@verifies SSY-LLR-004"""

    def test_ok(self):
        """@verifies SSY-LLR-005"""
'''
        result = extract("python", "tests/test_scope.py", nested)
        self.assertEqual(
            [h["testId"] for h in result["verifies"]],
            [
                "tests/test_scope.py::Outer.Inner::test_deep",
                "tests/test_scope.py::Outer::test_ok",
            ],
        )
        self.assertEqual(
            [(i["code"], i["requirementId"]) for i in result["verifiesIssues"]],
            [
                ("INVALID_VERIFIES_LOCATION", "SSY-LLR-001"),
                ("INVALID_VERIFIES_LOCATION", "SSY-LLR-002"),
                ("INVALID_VERIFIES_LOCATION", "SSY-LLR-004"),
            ],
        )
        # A class named Test* is still a class, not a test function.
        class_only = 'class TestThing:\n    """@verifies SSY-LLR-001"""\n'
        result = extract("python", "tests/test_class.py", class_only)
        self.assertEqual(result["verifies"], [])
        self.assertEqual(
            [i["code"] for i in result["verifiesIssues"]], ["INVALID_VERIFIES_LOCATION"]
        )

    def test_leading_verifies_comment_and_inline_comment(self):
        source = '''# @verifies SSY-LLR-001
def test_leading():
    # @verifies SSY-LLR-002
    pass
'''
        result = extract("python", "tests/test_leading.py", source)
        self.assertEqual(
            [(h["testId"], h["requirementId"]) for h in result["verifies"]],
            [("tests/test_leading.py::test_leading", "SSY-LLR-001")],
        )
        self.assertEqual(
            [(i["code"], i["line"]) for i in result["verifiesIssues"]],
            [("INVALID_VERIFIES_LOCATION", 3)],
        )

    def test_non_test_python_file_verifies_issue_and_no_link(self):
        source = '"""Module.\n\n@verifies SSY-LLR-001\n"""\ndef use():\n    pass\n'
        result = extract("python", "src/prod.py", source)
        self.assertEqual(result["verifies"], [])
        self.assertEqual([i["code"] for i in result["verifiesIssues"]], ["VERIFICATION_NOT_TEST"])
        self.assertEqual(result["verifiesIssues"][0]["requirementId"], "SSY-LLR-001")


class JavaScriptTypeScriptExtractionTests(unittest.TestCase):
    def test_jsdoc_and_line_comments_attach_to_supported_declarations(self):
        source = '''/** Alpha docs. @satisfies SSY-LLR-001 */
export function alpha(x) { return x; }

// Beta docs.
// @satisfies SSY-LLR-002
export const beta = (a) => a + 1;

/**
 * Widget class.
 *
 * @satisfies SSY-LLR-003
 */
export class Widget extends Base {
  /**
   * Render.
   * @satisfies SSY-LLR-004
   */
  async render(x: number): Promise<string> {
    return `/* @satisfies SSY-LLR-900 */ ${x}`;
  }

  // @satisfies SSY-LLR-005
  static make = (a) => { return a; };
}

/** @satisfies SSY-LLR-006 */
const compute = (a, b) => a + b;

const str = "/** @satisfies SSY-LLR-901 */";
const tpl = `/*** @satisfies SSY-LLR-902 */`;
const re = /\\/\\* @satisfies SSY-LLR-903 \\*\\//;
'''
        result = extract("typescript", "studio/src/widget.ts", source)
        self.assertEqual(result["language"], "typescript")
        ids_symbols = [(h["requirementId"], h["symbol"]) for h in result["satisfies"]]
        self.assertEqual(
            ids_symbols,
            [
                ("SSY-LLR-001", "alpha"),
                ("SSY-LLR-002", "beta"),
                ("SSY-LLR-003", "Widget"),
                ("SSY-LLR-004", "render"),
                ("SSY-LLR-005", "make"),
                ("SSY-LLR-006", "compute"),
            ],
        )
        by_id = {h["requirementId"]: h for h in result["satisfies"]}
        self.assertEqual(by_id["SSY-LLR-001"]["commentStartLine"], 1)
        self.assertEqual(by_id["SSY-LLR-001"]["commentEndLine"], 1)
        self.assertEqual(by_id["SSY-LLR-001"]["tagLine"], 1)
        self.assertEqual(by_id["SSY-LLR-001"]["anchorLine"], line_of(source, "export function alpha"))
        self.assertEqual(by_id["SSY-LLR-001"]["signature"], "export function alpha(x)")
        self.assertEqual(by_id["SSY-LLR-002"]["commentStartLine"], 4)
        self.assertEqual(by_id["SSY-LLR-002"]["commentEndLine"], 5)
        self.assertEqual(by_id["SSY-LLR-002"]["tagLine"], 5)
        self.assertEqual(by_id["SSY-LLR-002"]["anchorLine"], line_of(source, "export const beta"))
        self.assertEqual(by_id["SSY-LLR-003"]["anchorLine"], line_of(source, "export class Widget"))
        self.assertEqual(
            by_id["SSY-LLR-003"]["commentStartLine"], line_of(source, "Widget class.") - 1
        )
        self.assertEqual(
            by_id["SSY-LLR-003"]["commentEndLine"], line_of(source, "@satisfies SSY-LLR-003") + 1
        )
        self.assertEqual(
            by_id["SSY-LLR-003"]["endLine"], line_of(source, "static make") + 1
        )
        self.assertEqual(by_id["SSY-LLR-004"]["anchorLine"], line_of(source, "async render"))
        self.assertEqual(
            by_id["SSY-LLR-004"]["signature"], "async render(x: number): Promise<string>"
        )
        self.assertEqual(
            by_id["SSY-LLR-004"]["endLine"], line_of(source, "return `/*") + 1
        )
        self.assertEqual(by_id["SSY-LLR-005"]["anchorLine"], line_of(source, "static make"))
        self.assertEqual(by_id["SSY-LLR-006"]["anchorLine"], line_of(source, "const compute"))
        self.assertEqual(by_id["SSY-LLR-006"]["commentStartLine"], line_of(source, "const compute") - 1)
        self.assertEqual(result["verifiesIssues"], [])
        self.assertEqual(result["emptySatisfies"], [])
        self.assertEqual(result["unattachedSatisfies"], [])
        self.assertEqual(result["verifies"], [])

    def test_unterminated_js_comment_and_empty_unattached_tags(self):
        source = '''/** @satisfies SSY-LLR-001 */
const notAFunction = 1;

/** @satisfies */
function emptyTag() {}

/* dangling comment
function neverClosed() {}
'''
        result = extract("javascript", "src/odd.js", source)
        self.assertEqual(
            [h["requirementId"] for h in result["unattachedSatisfies"]], ["SSY-LLR-001"]
        )
        self.assertEqual(
            [(e["tag"], e["rawValue"]) for e in result["emptySatisfies"]],
            [("@satisfies", "")],
        )
        self.assertEqual(
            result["unterminatedComments"], [line_of(source, "/* dangling comment")]
        )
        self.assertEqual(result["satisfies"], [])

    def test_unknown_tags_and_alias_boundaries(self):
        source = '''"""Module.

@satisfiesX SSY-LLR-001
@verify SSY-LLR-002
@verifiesX SSY-LLR-003
@todo SSY-LLR-004
\\satisfies SSY-LLR-005
at satisfies SSY-LLR-006
@satisfies SSY-LLR-007
"""
'''
        result = extract("python", "src/aliases.py", source)
        self.assertEqual(
            [h["requirementId"] for h in result["satisfies"]],
            ["SSY-LLR-005", "SSY-LLR-006", "SSY-LLR-007"],
        )
        self.assertEqual(
            [h["tag"] for h in result["satisfies"]],
            ["\\satisfies", "at satisfies", "@satisfies"],
        )
        self.assertEqual(result["verifies"], [])
        self.assertEqual(result["verifiesIssues"], [])

        js_source = (
            "/** @verifiesX SSY-LLR-001 @verify SSY-LLR-002 @satisfiesX SSY-LLR-003 */\n"
            "function f() {}\n"
        )
        result = extract("javascript", "src/aliases.js", js_source)
        self.assertEqual(result["satisfies"], [])
        self.assertEqual(result["verifiesIssues"], [])

    def test_typescript_test_targets_and_invalid_locations(self):
        source = '''/**
 * Checks widget.
 * @verifies SSY-LLR-001 SSY-LLR-002
 */
test("renders widget", () => {
  expect(render()).toBe("ok");
});

/** @verifies SSY-LLR-002 */
it("handles click", async () => {
  await click();
});

/** @verifies SSY-LLR-003 */
function testDirect() { return true; }

/** @verifies SSY-LLR-001 */
function helperFn() { return false; }

/** @verifies */
test("empty tag", () => {});

// @verifies SSY-999
test("orphan tag", () => {});
'''
        result = extract("typescript", "src/widget.test.ts", source)
        hits = [(h["testId"], h["requirementId"], h["symbol"]) for h in result["verifies"]]
        self.assertEqual(
            hits,
            [
                ("src/widget.test.ts::renders widget", "SSY-LLR-001", "renders widget"),
                ("src/widget.test.ts::renders widget", "SSY-LLR-002", "renders widget"),
                ("src/widget.test.ts::handles click", "SSY-LLR-002", "handles click"),
                ("src/widget.test.ts::testDirect", "SSY-LLR-003", "testDirect"),
                ("src/widget.test.ts::orphan tag", "SSY-999", "orphan tag"),
            ],
        )
        issues = [(i["code"], i["line"], i["requirementId"]) for i in result["verifiesIssues"]]
        self.assertEqual(
            issues,
            [
                ("INVALID_VERIFIES_LOCATION", line_of(source, "function helperFn") - 1, "SSY-LLR-001"),
                ("EMPTY_VERIFIES", line_of(source, 'test("empty tag"') - 1, None),
            ],
        )
        self.assertEqual(result["satisfies"], [])

    def test_js_test_file_patterns_and_non_test_verifies(self):
        spec = '''/** @verifies SSY-LLR-001 */
it("works", () => {
  expect(1).toBe(1);
});
'''
        for rel, expected_id in (
            ("src/a.test.ts", "src/a.test.ts::works"),
            ("src/a.spec.js", "src/a.spec.js::works"),
            ("src/__tests__/a.ts", "src/__tests__/a.ts::works"),
            ("src/__tests__/nested/a.mjs", "src/__tests__/nested/a.mjs::works"),
        ):
            with self.subTest(rel=rel):
                result = extract(
                    "typescript" if rel.endswith(".ts") else "javascript", rel, spec
                )
                self.assertEqual([h["testId"] for h in result["verifies"]], [expected_id])
                self.assertEqual(result["verifiesIssues"], [])

        non_test = '/** @verifies SSY-LLR-001 */\nexport function prod() { return 1; }\n'
        result = extract("typescript", "src/prod.ts", non_test)
        self.assertEqual(result["verifies"], [])
        self.assertEqual([i["code"] for i in result["verifiesIssues"]], ["VERIFICATION_NOT_TEST"])

        unattached = '/** @verifies SSY-LLR-001 */\nconst helper = 1;\n'
        result = extract("typescript", "src/a.test.ts", unattached)
        self.assertEqual(result["verifies"], [])
        self.assertEqual(
            [i["code"] for i in result["verifiesIssues"]], ["INVALID_VERIFIES_LOCATION"]
        )


class PolyglotBuildIntegrationTests(unittest.TestCase):
    def test_python_and_tsx_satisfies_feed_locations_and_coverage_only(self):
        files = {
            "requirements/llr.doors.csv": standard_csv(IDS3),
            "src/service.py": '''"""Service.

@satisfies SSY-LLR-001
"""
class Service:
    """@satisfies SSY-LLR-002"""
    def run(self):
        """@satisfies SSY-LLR-002"""
        return 1
''',
            "studio/src/Widget.tsx": '''/** @satisfies SSY-LLR-002 */
export function Widget() { return <div />; }
// @satisfies SSY-LLR-003
export const helper = (x: number) => x;
''',
            "tests/test_service.py": '''class TestService:
    """@satisfies SSY-LLR-003"""
    def test_run(self):
        pass
''',
        }
        model = build_files(files)
        self.assertNotIn("verification", model)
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
        self.assertEqual(
            [
                (loc["file"], loc["symbol"], loc["requirementId"], loc["status"])
                for loc in model["codeLocations"]
            ],
            [
                ("src/service.py", "service", "SSY-LLR-001", "linked"),
                ("src/service.py", "Service", "SSY-LLR-002", "linked"),
                ("src/service.py", "Service.run", "SSY-LLR-002", "linked"),
                ("studio/src/Widget.tsx", "Widget", "SSY-LLR-002", "linked"),
                ("studio/src/Widget.tsx", "helper", "SSY-LLR-003", "linked"),
                ("tests/test_service.py", "TestService", "SSY-LLR-003", "linked"),
            ],
        )
        for loc in model["codeLocations"]:
            self.assertEqual(loc["tag"], "@satisfies")
        self.assertEqual(
            model["stats"],
            {
                "requirements": 3,
                "covered": 3,
                "gaps": 0,
                "coveragePct": 100.0,
                "validLocations": 6,
                "orphanReferences": 0,
                "totalAnnotations": 6,
                "issues": 0,
            },
        )
        self.assertEqual(
            [entry["language"] for entry in model["sources"]["codeFiles"]],
            ["python", "typescript", "python"],
        )
        self.assertEqual(verify_model(model), [])

    def test_verifies_links_and_run_do_not_change_coverage_stats(self):
        files = {
            "requirements/llr.doors.csv": standard_csv(IDS3),
            "src/prod.py": '"""@satisfies SSY-LLR-001"""\ndef prod():\n    pass\n',
            "tests/test_prod.py": '''class TestProd:
    def test_prod(self):
        """@verifies SSY-LLR-001
        @verifies SSY-LLR-002
        """
        pass
''',
        }
        run = make_run(
            cases=[
                {
                    "testId": "tests/test_prod.py::TestProd::test_prod",
                    "classname": "tests/test_prod.py::TestProd",
                    "name": "test_prod",
                    "status": "passed",
                }
            ]
        )
        base = build_files(files)
        self.assertIn("verification", base)
        self.assertEqual(base["verification"]["status"], "not-collected")
        self.assertEqual(len(base["codeLocations"]), 1)
        self.assertEqual(base["codeLocations"][0]["symbol"], "prod")
        self.assertEqual(base["stats"]["requirements"], 3)
        self.assertEqual(base["stats"]["covered"], 1)
        self.assertEqual(base["stats"]["gaps"], 2)
        self.assertEqual(verify_model(base), [])

        model = build_files(files, verification_run=run)
        self.assertEqual(model["stats"], base["stats"])
        self.assertEqual(model["codeLocations"], base["codeLocations"])
        self.assertEqual(model["gaps"], base["gaps"])
        self.assertEqual(model["verification"]["summary"]["status"], "passed")
        self.assertEqual(
            model["verification"]["summary"]["passedRequirements"],
            ["SSY-LLR-001", "SSY-LLR-002"],
        )
        self.assertNotIn("tests", model)
        self.assertEqual(verify_model(model), [])


if __name__ == "__main__":
    unittest.main()
