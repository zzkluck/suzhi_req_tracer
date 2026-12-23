"""Regression tests for CMakePresets inheritance visibility rules."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from traceweave_import.errors import TraceWeaveImportError
from traceweave_import.presets import listing_from_raw, read_presets_file, resolve_preset


class HiddenInheritanceTests(unittest.TestCase):
    def _fixture(self, raw_presets):
        tmp = tempfile.TemporaryDirectory(prefix="tw-preset-test-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "CMakePresets.json").write_text(
            json.dumps({"version": 6, "configurePresets": raw_presets}),
            encoding="utf-8",
        )
        raw, error = read_presets_file(root)
        self.assertIsNone(error)
        return root, raw

    def test_visible_child_can_inherit_hidden_base_and_is_selectable(self):
        root, raw = self._fixture([
            {
                "name": "base-hidden",
                "hidden": True,
                "displayName": "Base display",
                "description": "Base description",
                "generator": "Ninja",
                "cacheVariables": {"CMAKE_BUILD_TYPE": "Release", "COMMON": "ON"},
            },
            {
                "name": "team-release",
                "inherits": "base-hidden",
                "displayName": "Team Release",
                "description": "Selectable child",
                "cacheVariables": {"CMAKE_BUILD_TYPE": "RelWithDebInfo", "EXTRA": "1"},
            },
        ])
        resolved = resolve_preset(raw, "team-release", root)
        self.assertEqual(resolved["generator"], "Ninja")
        self.assertEqual(resolved["cacheVariables"], {
            "CMAKE_BUILD_TYPE": "RelWithDebInfo",
            "COMMON": "ON",
            "EXTRA": "1",
        })
        self.assertEqual(resolved["displayName"], "Team Release")
        self.assertEqual(resolved["description"], "Selectable child")
        self.assertIsNot(resolved.get("hidden"), True)
        listed = listing_from_raw(raw, root)
        self.assertEqual([item["name"] for item in listed], ["team-release"])
        self.assertEqual(listed[0]["displayName"], "Team Release")
        self.assertFalse(listed[0]["hidden"])
        with self.assertRaises(TraceWeaveImportError) as caught:
            resolve_preset(raw, "base-hidden", root)
        self.assertEqual(caught.exception.code, "PRESET_HIDDEN")
        self.assertEqual(caught.exception.details.get("available"), ["team-release"])

    def test_display_metadata_is_not_inherited_from_hidden_or_visible_parent(self):
        root, raw = self._fixture([
            {"name": "base", "hidden": True, "displayName": "Base display", "description": "Base description", "generator": "Ninja"},
            {"name": "child-visible", "inherits": "base"},
            {"name": "shown-base", "displayName": "Shown display", "description": "Shown description", "generator": "Ninja"},
            {"name": "grandchild", "inherits": "shown-base", "description": "Own description"},
        ])
        visible = resolve_preset(raw, "child-visible", root)
        self.assertNotIn("displayName", visible)
        self.assertNotIn("description", visible)
        self.assertEqual(visible["generator"], "Ninja")
        grandchild = resolve_preset(raw, "grandchild", root)
        self.assertNotIn("displayName", grandchild)
        self.assertEqual(grandchild["description"], "Own description")
        names = [item["name"] for item in listing_from_raw(raw, root)]
        self.assertEqual(names, ["child-visible", "shown-base", "grandchild"])
        child = next(item for item in listing_from_raw(raw, root) if item["name"] == "child-visible")
        self.assertEqual(child["displayName"], "child-visible")
        self.assertEqual(child["description"], "")

    def test_explicitly_hidden_child_is_still_rejected(self):
        root, raw = self._fixture([
            {"name": "shown-base", "displayName": "Shown display", "generator": "Ninja"},
            {"name": "hidden-child", "inherits": "shown-base", "hidden": True},
        ])
        with self.assertRaises(TraceWeaveImportError) as caught:
            resolve_preset(raw, "hidden-child", root)
        self.assertEqual(caught.exception.code, "PRESET_HIDDEN")
        self.assertEqual([item["name"] for item in listing_from_raw(raw, root)], ["shown-base"])


if __name__ == "__main__":
    unittest.main()
