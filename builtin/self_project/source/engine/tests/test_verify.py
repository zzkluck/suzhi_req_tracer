"""Integrity verifier: accepts consistent models and pinpoints tampering."""

from __future__ import annotations

import copy
import unittest

from support import build_files, scan_source, standard_csv

from traceweave_engine.verify import verify_model


def base_model():
    files = {
        "requirements/llr.doors.csv": standard_csv(["SSY-LLR-001", "SSY-LLR-002", "SSY-LLR-003"]),
        "src/sample.c": (
            "/**\n * @satisfies SSY-LLR-001\n */\nint alpha(void) { return 0; }\n"
            "/* @satisfies SSY-LLR-001, SSY-LLR-099 */\nint beta(void);\n"
        ),
    }
    return build_files(files)


class VerifyAcceptsTests(unittest.TestCase):
    def test_freshly_built_model_is_consistent(self):
        """Verify freshly built model is consistent.

        @verifies TW-LLR-155
        """
        self.assertEqual(verify_model(base_model()), [])

    def test_optional_fields_are_accepted(self):
        """Verify optional fields are accepted.

        @verifies TW-LLR-155
        """
        model = base_model()
        self.assertEqual(verify_model(model), [])
        self.assertIn("codeContents", model)
        without = copy.deepcopy(model)
        without.pop("codeContents")
        self.assertEqual(verify_model(without), [])
        with_demo = copy.deepcopy(model)
        with_demo["demo"] = True
        self.assertEqual(verify_model(with_demo), [])
        with_demo["demo"] = False
        self.assertEqual(verify_model(with_demo), [])
        model["project"]["englishName"] = "Extra metadata"
        model["customTopLevel"] = {"anything": [1, 2, 3]}
        self.assertEqual(verify_model(model), [])

    def test_non_object_or_missing_top_keys_are_reported_without_crashing(self):
        """Verify non object or missing top keys are reported without crashing.

        @verifies TW-LLR-155
        """
        self.assertIn("top level", verify_model([])[0])
        self.assertIn("missing required top-level", verify_model({})[0])
        partial = base_model()
        del partial["stats"]
        errors = verify_model(partial)
        self.assertTrue(any("missing required top-level" in e and "stats" in e for e in errors))

    def test_wrong_leaf_types_and_removed_keys_return_errors_not_exceptions(self):
        """Systematic type/delete fuzzing over every model path: verify must be total.

        @verifies TW-LLR-155
        """
        model = base_model()

        def leaf_paths(value, prefix=()):
            if isinstance(value, dict):
                for key, child in value.items():
                    yield from leaf_paths(child, prefix + (key,))
            elif isinstance(value, list):
                for index, child in enumerate(value):
                    yield from leaf_paths(child, prefix + (index,))
            else:
                yield prefix

        def key_paths(value, prefix=()):
            if isinstance(value, dict):
                for key, child in value.items():
                    yield prefix + (key,)
                    yield from key_paths(child, prefix + (key,))
            elif isinstance(value, list):
                for index, child in enumerate(value):
                    yield from key_paths(child, prefix + (index,))

        bad_values = [None, [], {}, [1], {"x": []}, True, False, 0, -1, 1.5, "", "weird"]
        crashes = []
        for path in leaf_paths(model):
            for bad in bad_values:
                candidate = copy.deepcopy(model)
                target = candidate
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = bad
                try:
                    errors = verify_model(candidate)
                    if not isinstance(errors, list):
                        crashes.append(("set", path, bad, "non-list result"))
                except Exception as exc:  # pragma: no cover - only on a regression
                    crashes.append(("set", path, repr(bad), type(exc).__name__, str(exc)))
        for path in key_paths(model):
            if path in {("codeContents",), ("sources", "markdownDocuments")}:
                continue  # explicitly optional fields
            candidate = copy.deepcopy(model)
            target = candidate
            for key in path[:-1]:
                target = target[key]
            del target[path[-1]]
            try:
                if not verify_model(candidate):
                    crashes.append(("del", path, "missing required key accepted silently"))
            except Exception as exc:  # pragma: no cover - only on a regression
                crashes.append(("del", path, type(exc).__name__, str(exc)))
        self.assertEqual(crashes, [])


class VerifyRejectsTamperingTests(unittest.TestCase):
    def setUp(self):
        self.base = base_model()
        self.assertEqual(verify_model(self.base), [])
        self.assertEqual(len(self.base["codeLocations"]), 3)

    def tampered(self, mutate):
        model = copy.deepcopy(self.base)
        mutate(model)
        return verify_model(model)

    def assertCaught(self, mutate, needle=None):
        errors = self.tampered(mutate)
        self.assertTrue(errors, "tampering was not detected")
        if needle is not None:
            self.assertTrue(any(needle in error for error in errors), f"expected {needle!r} in {errors!r}")
        return errors

    def test_schema_and_header_tampering(self):
        """Verify schema and header tampering.

        @verifies TW-LLR-155
        """
        self.assertCaught(lambda m: m.__setitem__("schemaVersion", "traceweave/v2"), "schemaVersion")
        self.assertCaught(lambda m: m.__setitem__("generatedAt", "yesterday"), "generatedAt")
        self.assertCaught(lambda m: m.__setitem__("generatedAt", "2026-13-40T25:61:61Z"), "generatedAt")
        self.assertCaught(lambda m: m["tool"].__setitem__("name", "Other Engine"), "tool.name")
        self.assertCaught(lambda m: m["tool"].__setitem__("version", ""), "tool.version")
        self.assertCaught(lambda m: m["project"].__setitem__("name", 42), "project.name")
        self.assertCaught(lambda m: m["project"].pop("baseline"), "project: missing required key")
        self.assertCaught(lambda m: m.__setitem__("tool", "not-an-object"), "tool: expected an object")

    def test_sources_tampering(self):
        """Verify sources tampering.

        @verifies TW-LLR-155
        """
        self.assertCaught(lambda m: m["sources"]["doorsSnapshots"][0].__setitem__("sha256", "abc"), "sha256")
        self.assertCaught(lambda m: m["sources"]["codeFiles"][0].__setitem__("file", "/abs/src/sample.c"), "relative POSIX path")
        self.assertCaught(lambda m: m["sources"]["codeFiles"].append(copy.deepcopy(m["sources"]["codeFiles"][0])), "duplicate code file")
        self.assertCaught(lambda m: m["sources"].__setitem__("markdownDocuments", "nope"), "markdownDocuments")
        self.assertCaught(lambda m: m["sources"].__setitem__("codeFiles", {}), "codeFiles: expected an array")
        self.assertCaught(lambda m: m["sources"]["codeFiles"][0].__setitem__("language", ""), ".language")
        self.assertCaught(lambda m: m["sources"].pop("doorsSnapshots"), "sources: missing required key")

    def test_requirement_tampering(self):
        """Verify requirement tampering.

        @verifies TW-LLR-155
        """
        self.assertCaught(lambda m: m["requirements"][1].__setitem__("id", m["requirements"][0]["id"]), "duplicate requirement id")
        self.assertCaught(lambda m: m["requirements"][0].__setitem__("title", 17), "title")
        self.assertCaught(lambda m: m["requirements"][0]["source"].__setitem__("kind", "jira"), "source.kind")
        self.assertCaught(lambda m: m["requirements"][0]["source"].__setitem__("file", "../outside.csv"), "relative POSIX path")
        self.assertCaught(lambda m: m["requirements"][0]["source"].__setitem__("row", 0), "source.row")
        self.assertCaught(lambda m: m["requirements"][0].pop("text"), "requirements[0]: missing required key")
        self.assertCaught(lambda m: m["requirements"][0]["source"].pop("objectId"), "source: missing required key")

    def test_location_identity_and_status_tampering(self):
        """Verify location identity and status tampering.

        @verifies TW-LLR-149
        @verifies TW-LLR-155
        """
        self.assertCaught(lambda m: m["codeLocations"][1].__setitem__("uid", m["codeLocations"][0]["uid"]), "duplicate uid")
        self.assertCaught(lambda m: m["codeLocations"][0].__setitem__("uid", "loc-0099"), "sequential canonical id")
        self.assertCaught(lambda m: m["codeLocations"][0].__setitem__("uid", "bad"), "loc-NNNN")
        self.assertCaught(lambda m: m["codeLocations"][0].__setitem__("status", "orphan"), "inconsistent")
        self.assertCaught(lambda m: m["codeLocations"][2].__setitem__("status", "linked"), "inconsistent")
        self.assertCaught(lambda m: m["codeLocations"][0].__setitem__("status", "maybe"), "expected 'linked' or 'orphan'")
        self.assertCaught(lambda m: m["codeLocations"][2].__setitem__("status", "linked"), "inconsistent")
        self.assertCaught(lambda m: m["codeLocations"][1].__setitem__("requirementId", "SSY-LLR-404"), "inconsistent")

    def test_location_content_and_line_tampering(self):
        """Verify location content and line tampering.

        @verifies TW-LLR-149
        @verifies TW-LLR-155
        """
        mutate = lambda key, value: (lambda m: m["codeLocations"][0].__setitem__(key, value))  # noqa: E731
        self.assertCaught(mutate("tag", "@not-a-tag"), ".tag")
        self.assertCaught(mutate("symbol", ""), ".symbol")
        self.assertCaught(mutate("evidence", ""), ".evidence")
        self.assertCaught(mutate("rawValue", ""), ".rawValue")
        self.assertCaught(mutate("file", "/abs/src/sample.c"), "relative POSIX path")
        self.assertCaught(mutate("file", "src/other.c"), "not listed in sources.codeFiles")
        self.assertCaught(mutate("anchorLine", 0), "positive 1-based")
        self.assertCaught(mutate("endLine", 0), "positive 1-based")
        self.assertCaught(mutate("tagLine", True), "positive 1-based")
        self.assertCaught(mutate("commentStartLine", 99), "after commentEndLine")
        self.assertCaught(mutate("tagLine", 99), "outside comment range")
        self.assertCaught(mutate("anchorLine", 1), "before commentEndLine")
        self.assertCaught(mutate("endLine", 2), "before anchorLine")
        self.assertCaught(lambda m: m["codeLocations"][0].pop("signature"), "codeLocations[0]: missing required key")
        self.assertCaught(lambda m: m.__setitem__("codeLocations", {"bad": True}), "codeLocations: expected an array")

    def test_stats_tampering_is_recomputed(self):
        """Verify stats tampering is recomputed.

        @verifies TW-LLR-153
        @verifies TW-LLR-155
        """
        self.assertCaught(lambda m: m["stats"].__setitem__("covered", 99), "stats.covered")
        self.assertCaught(lambda m: m["stats"].__setitem__("coveragePct", 99.9), "stats.coveragePct")
        self.assertCaught(lambda m: m["stats"].__setitem__("validLocations", 0), "stats.validLocations")
        self.assertCaught(lambda m: m["stats"].__setitem__("orphanReferences", 0), "stats.orphanReferences")
        self.assertCaught(lambda m: m["stats"].__setitem__("totalAnnotations", 0), "stats.totalAnnotations")
        self.assertCaught(lambda m: m["stats"].__setitem__("gaps", 0), "stats.gaps")
        self.assertCaught(lambda m: m["stats"].__setitem__("requirements", 0), "stats.requirements")
        self.assertCaught(lambda m: m["stats"].__setitem__("issues", 0), "stats.issues")
        self.assertCaught(lambda m: m["stats"].pop("coveragePct"), "stats.coveragePct: missing")
        self.assertCaught(lambda m: m.__setitem__("stats", []), "stats: expected an object")

    def test_derived_views_tampering(self):
        """Verify derived views tampering.

        @verifies TW-LLR-149
        @verifies TW-LLR-154
        @verifies TW-LLR-155
        """
        self.assertCaught(lambda m: m["gaps"].pop(), "gaps: does not match")
        self.assertCaught(lambda m: m["gaps"][0].__setitem__("reason", "unknown"), "gaps: does not match")
        self.assertCaught(lambda m: m["gaps"][0].__setitem__("title", "Wrong"), "gaps: does not match")
        self.assertCaught(lambda m: m["orphans"].pop(), "orphans: does not match")
        self.assertCaught(lambda m: m["orphans"][0].__setitem__("symbol", "wrong"), "orphans: does not match")
        self.assertCaught(lambda m: m["orphans"][0].__setitem__("line", 999), "orphans: does not match")

    def test_issue_view_tampering(self):
        """Verify issue view tampering.

        @verifies TW-LLR-149
        @verifies TW-LLR-154
        @verifies TW-LLR-155
        """
        self.assertCaught(lambda m: m["issues"][0].__setitem__("id", "ISSUE-9999"), "sequential canonical id ISSUE")
        self.assertCaught(lambda m: m["issues"][0].__setitem__("message", ""), ".message")
        self.assertCaught(lambda m: m["issues"][0].__setitem__("severity", "fatal"), ".severity")
        self.assertCaught(lambda m: m["issues"][0].__setitem__("line", 999), "ORPHAN_REFERENCE diagnostics")
        self.assertCaught(lambda m: m["issues"][0].__setitem__("code", "SOMETHING_ELSE"), "ORPHAN_REFERENCE diagnostics")
        self.assertCaught(lambda m: m["issues"].pop(), "ORPHAN_REFERENCE diagnostics")
        self.assertCaught(lambda m: m["issues"].append(copy.deepcopy(m["issues"][0])), "sequential canonical id ISSUE")
        self.assertCaught(lambda m: m.__setitem__("issues", "no"), "issues: expected an array")

    def test_code_contents_tampering(self):
        """Verify code contents tampering.

        @verifies TW-LLR-155
        """
        self.assertCaught(lambda m: m["codeContents"].pop("src/sample.c"), "codeContents: missing scanned code file")
        self.assertCaught(lambda m: m["codeContents"].__setitem__("src/ghost.c", "int x;"), "not listed in sources.codeFiles")
        self.assertCaught(lambda m: m["codeContents"].__setitem__("src/sample.c", 42), "decoded source string")
        self.assertCaught(lambda m: m.__setitem__("codeContents", []), "codeContents: optional field must be an object")
        self.assertCaught(lambda m: m.__setitem__("demo", "yes"), "demo")

    def test_readme_claim_coverage_is_not_checked_as_validation(self):
        """Verify readme claim coverage is not checked as validation.

        @verifies TW-LLR-155
        """
        # Verify only checks model integrity; an uncovered requirement is a valid model, not an error.
        model = scan_source("int uncovered(void);\n")
        self.assertEqual(model["stats"]["covered"], 0)
        self.assertEqual(verify_model(model), [])


if __name__ == "__main__":
    unittest.main()
