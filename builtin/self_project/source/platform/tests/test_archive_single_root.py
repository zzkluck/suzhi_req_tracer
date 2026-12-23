"""Tests for single-top-directory unwrapping of extracted archive staging trees.

The helper is deliberately independent from ``extract_archive``: the service
calls :func:`unwrap_single_top_directory` explicitly after extraction/copying,
so these tests exercise both direct calls and the extract-then-unwrap flow.
"""

from __future__ import annotations

import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from traceweave_platform.archive import extract_archive, unwrap_single_top_directory
from traceweave_platform.config import Limits

CMAKE_TEXT = "cmake_minimum_required(VERSION 3.16)\nproject(wrapped NONE)\n"
TEMP_PREFIX = ".traceweave-unwrap-"


def _write(path: Path, content: str | bytes = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8", newline="\n")


def _snapshot(root: Path) -> dict[str, tuple[str, object]]:
    """Capture every entry below ``root``, including hidden and empty ones."""

    snapshot: dict[str, tuple[str, object]] = {}

    def visit(directory: Path, prefix: str) -> None:
        with os.scandir(directory) as iterator:
            entries = sorted(iterator, key=lambda entry: entry.name)
        for entry in entries:
            rel = f"{prefix}/{entry.name}" if prefix else entry.name
            if entry.is_symlink():
                snapshot[rel] = ("symlink", os.readlink(entry.path))
            elif entry.is_dir(follow_symlinks=False):
                snapshot[rel] = ("dir", None)
                visit(Path(entry.path), rel)
            else:
                snapshot[rel] = ("file", Path(entry.path).read_bytes())

    visit(root, "")
    return snapshot


def _unexpected_temp_entries(root: Path) -> list[str]:
    return sorted(p.name for p in root.iterdir() if p.name.startswith(TEMP_PREFIX))


def _make_directory_link(link: Path, target: Path) -> str:
    """Create a directory symlink, or a Windows junction when symlinks need admin.

    Normal Windows installations without Developer Mode reject ``os.symlink``
    with WinError 1314.  NTFS junctions need no privilege and are also reparse
    points that the helper must refuse, so the fallback keeps the test real.
    """

    try:
        os.symlink(str(target), str(link), target_is_directory=True)
        return "symlink"
    except (OSError, NotImplementedError, AttributeError):
        pass
    if os.name == "nt":
        try:
            import _winapi

            _winapi.CreateJunction(str(target), str(link))
            return "junction"
        except (ImportError, AttributeError, OSError):
            pass
    raise unittest.SkipTest("cannot create a directory symlink or junction in this environment")


def _remove_directory_link(link: Path) -> None:
    """Remove the link itself (never the target) before temp-dir cleanup."""

    try:
        if os.name == "nt":
            os.rmdir(link)
        else:
            os.unlink(link)
    except OSError:
        pass


def _make_rollback_tree(dest: Path) -> Path:
    """Wrapper with several children, one of them sharing the wrapper's name."""

    wrapper = dest / "project"
    _write(wrapper / "CMakeLists.txt", CMAKE_TEXT)
    _write(wrapper / "a.txt", "alpha\n")
    (wrapper / "empty").mkdir(parents=True)
    _write(wrapper / "project" / "README.md", "nested project with the wrapper's name\n")
    (wrapper / "project" / "empty-inner").mkdir(parents=True, exist_ok=True)
    _write(wrapper / "src" / "main.c", "int main(void) { return 0; }\n")
    _write(wrapper / "z-last.bin", b"\x00\x01\xff\xfe")
    return wrapper


class UnwrapSingleTopDirectoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="tw-archive-unwrap-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def _dest(self, name: str = "staging") -> Path:
        dest = self.root / name
        dest.mkdir()
        return dest

    # ------------------------------------------------------------------
    # Successful promotions
    # ------------------------------------------------------------------

    def test_promotes_wrapper_with_nested_files(self) -> None:
        """@verifies TW-LLR-041"""

        dest = self._dest()
        wrapper = dest / "wrapped-project"
        _write(wrapper / "CMakeLists.txt", CMAKE_TEXT)
        _write(wrapper / "README.md", "# wrapped\n")
        _write(wrapper / "src" / "main.c", "int main(void) { return 0; }\n")
        _write(wrapper / "src" / "core" / "engine.cc", "int engine() { return 42; }\n")
        _write(wrapper / "include" / "app" / "api.h", "#pragma once\n")
        _write(wrapper / "资料" / "说明.txt", "中文内容\n")
        before = _snapshot(wrapper)

        self.assertEqual(unwrap_single_top_directory(dest), "wrapped-project")

        self.assertEqual(_snapshot(dest), before)
        self.assertEqual((dest / "CMakeLists.txt").read_text(encoding="utf-8"), CMAKE_TEXT)
        self.assertEqual((dest / "src" / "core" / "engine.cc").read_text(encoding="utf-8"), "int engine() { return 42; }\n")
        self.assertEqual((dest / "资料" / "说明.txt").read_text(encoding="utf-8"), "中文内容\n")
        self.assertFalse((dest / "wrapped-project").exists())
        self.assertEqual(_unexpected_temp_entries(dest), [])

        # A second call is a no-op: CMakeLists.txt now sits at the root.
        self.assertIsNone(unwrap_single_top_directory(dest))
        self.assertEqual(_snapshot(dest), before)

    def test_preserves_empty_and_hidden_directories(self) -> None:
        """@verifies TW-LLR-041"""

        dest = self._dest()
        wrapper = dest / "project"
        _write(wrapper / "CMakeLists.txt", CMAKE_TEXT)
        for rel in ("empty", ".hidden-empty", "nest/deeper/leaf-empty", ".config/empty-cache"):
            (wrapper / rel).mkdir(parents=True, exist_ok=True)
        (wrapper / ".github" / "workflows").mkdir(parents=True)
        _write(wrapper / ".github" / "workflows" / "ci.yml", "name: ci\n")
        before = _snapshot(wrapper)

        self.assertEqual(unwrap_single_top_directory(dest), "project")

        self.assertEqual(_snapshot(dest), before)
        for rel in ("empty", ".hidden-empty", "nest/deeper/leaf-empty", ".config/empty-cache"):
            promoted = dest / rel
            self.assertTrue(promoted.is_dir(), rel)
            self.assertEqual(list(promoted.iterdir()), [], rel)
        self.assertEqual((dest / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"), "name: ci\n")
        self.assertEqual(_unexpected_temp_entries(dest), [])

    def test_extracted_zip_wrapper_is_promoted_by_explicit_call(self) -> None:
        """@verifies TW-LLR-041"""

        dest = self._dest("extracted")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("wrapped/CMakeLists.txt", CMAKE_TEXT)
            zf.writestr("wrapped/src/module/driver.c", "int driver(void) { return 1; }\n")
            zf.writestr("wrapped/empty/inner/", "")
        archive = self.root / "wrapped.zip"
        archive.write_bytes(buffer.getvalue())

        stats = extract_archive(archive, "wrapped.zip", dest, limits=Limits())
        self.assertEqual(stats["files"], 2)
        # Extraction alone preserves the archive layout; the service calls the helper.
        self.assertEqual(sorted(p.name for p in dest.iterdir()), ["wrapped"])
        self.assertTrue((dest / "wrapped" / "CMakeLists.txt").is_file())

        self.assertEqual(unwrap_single_top_directory(dest), "wrapped")
        self.assertTrue((dest / "CMakeLists.txt").is_file())
        self.assertEqual(
            (dest / "src" / "module" / "driver.c").read_text(encoding="utf-8"),
            "int driver(void) { return 1; }\n",
        )
        self.assertTrue((dest / "empty" / "inner").is_dir())
        self.assertEqual(list((dest / "empty" / "inner").iterdir()), [])

    # ------------------------------------------------------------------
    # Cases that must stay untouched
    # ------------------------------------------------------------------

    def test_top_level_multiple_entries_are_not_promoted(self) -> None:
        """@verifies TW-LLR-041"""

        with self.subTest("already at root with several files"):
            dest = self._dest("root-files")
            _write(dest / "CMakeLists.txt", CMAKE_TEXT)
            _write(dest / "main.c", "int main(void) { return 0; }\n")
            before = _snapshot(dest)
            self.assertIsNone(unwrap_single_top_directory(dest))
            self.assertEqual(_snapshot(dest), before)

        with self.subTest("wrapper directory plus a top-level sibling file"):
            dest = self._dest("wrapper-and-sibling")
            wrapper = dest / "wrapped"
            _write(wrapper / "CMakeLists.txt", CMAKE_TEXT)
            _write(wrapper / "src" / "a.c", "int a(void) { return 1; }\n")
            _write(dest / "notes.txt", "top-level sibling\n")
            before = _snapshot(dest)
            self.assertIsNone(unwrap_single_top_directory(dest))
            self.assertEqual(_snapshot(dest), before)

        with self.subTest("two top-level project directories"):
            dest = self._dest("two-projects")
            _write(dest / "app1" / "CMakeLists.txt", CMAKE_TEXT)
            _write(dest / "app2" / "CMakeLists.txt", CMAKE_TEXT)
            before = _snapshot(dest)
            self.assertIsNone(unwrap_single_top_directory(dest))
            self.assertEqual(_snapshot(dest), before)

        with self.subTest("only a top-level CMakeLists.txt file"):
            dest = self._dest("cmake-only")
            _write(dest / "CMakeLists.txt", CMAKE_TEXT)
            before = _snapshot(dest)
            self.assertIsNone(unwrap_single_top_directory(dest))
            self.assertEqual(_snapshot(dest), before)

    def test_wrapper_without_cmake_lists_is_not_promoted(self) -> None:
        """@verifies TW-LLR-041"""

        dest = self._dest()
        wrapper = dest / "project"
        _write(wrapper / "src" / "main.c", "int main(void) { return 0; }\n")
        _write(wrapper / "README.md", "# no cmake here\n")
        _write(wrapper / "cmake" / "helpers.cmake", "# helper\n")
        before = _snapshot(dest)

        self.assertIsNone(unwrap_single_top_directory(dest))

        self.assertEqual(_snapshot(dest), before)
        self.assertTrue((dest / "project" / "src" / "main.c").is_file())
        self.assertFalse((dest / "CMakeLists.txt").exists())
        self.assertEqual(_unexpected_temp_entries(dest), [])

    def test_directory_named_cmake_lists_is_not_a_cmake_file(self) -> None:
        """@verifies TW-LLR-041"""

        dest = self._dest()
        wrapper = dest / "project"
        _write(wrapper / "CMakeLists.txt" / "main.c", "int main(void) { return 0; }\n")
        before = _snapshot(dest)
        self.assertIsNone(unwrap_single_top_directory(dest))
        self.assertEqual(_snapshot(dest), before)

    def test_two_wrapper_layers_are_not_promoted_when_outer_has_no_cmake(self) -> None:
        dest = self._dest()
        inner = dest / "outer" / "inner"
        _write(inner / "CMakeLists.txt", CMAKE_TEXT)
        _write(inner / "src" / "app.c", "int app(void) { return 0; }\n")
        before = _snapshot(dest)

        self.assertIsNone(unwrap_single_top_directory(dest))

        self.assertEqual(_snapshot(dest), before)
        self.assertTrue((dest / "outer" / "inner" / "CMakeLists.txt").is_file())
        self.assertFalse((dest / "CMakeLists.txt").exists())
        self.assertFalse((dest / "outer" / "CMakeLists.txt").exists())
        self.assertEqual(_unexpected_temp_entries(dest), [])

    def test_only_one_layer_is_removed_and_nested_subproject_stays_nested(self) -> None:
        """@verifies TW-LLR-041"""

        dest = self._dest()
        wrapper = dest / "outer"
        _write(wrapper / "CMakeLists.txt", CMAKE_TEXT)
        _write(wrapper / "inner" / "CMakeLists.txt", "project(inner NONE)\n")
        _write(wrapper / "inner" / "src" / "core.c", "int core(void) { return 0; }\n")
        before = _snapshot(wrapper)

        self.assertEqual(unwrap_single_top_directory(dest), "outer")

        self.assertEqual(_snapshot(dest), before)
        self.assertTrue((dest / "CMakeLists.txt").is_file())
        self.assertEqual((dest / "inner" / "CMakeLists.txt").read_text(encoding="utf-8"), "project(inner NONE)\n")
        self.assertTrue((dest / "inner" / "src" / "core.c").is_file())
        # Never recurse into / promote the still-nested inner directory.
        self.assertIsNone(unwrap_single_top_directory(dest))
        self.assertEqual(_snapshot(dest), before)
        self.assertTrue((dest / "inner" / "CMakeLists.txt").is_file())

    def test_empty_directory_is_not_promoted(self) -> None:
        """@verifies TW-LLR-041"""

        with self.subTest("completely empty wrapper"):
            dest = self._dest("empty-wrapper")
            (dest / "empty-wrapper").mkdir()
            before = _snapshot(dest)
            self.assertIsNone(unwrap_single_top_directory(dest))
            self.assertEqual(_snapshot(dest), before)

        with self.subTest("wrapper containing only empty directories"):
            dest = self._dest("only-empty-children")
            wrapper = dest / "project"
            (wrapper / ".hidden-empty").mkdir(parents=True)
            (wrapper / "nested" / "leaf-empty").mkdir(parents=True)
            before = _snapshot(dest)
            self.assertIsNone(unwrap_single_top_directory(dest))
            self.assertEqual(_snapshot(dest), before)

        with self.subTest("completely empty destination"):
            dest = self._dest("empty-dest")
            self.assertIsNone(unwrap_single_top_directory(dest))
            self.assertEqual(list(dest.iterdir()), [])

    # ------------------------------------------------------------------
    # Child with the same name as the wrapper
    # ------------------------------------------------------------------

    def test_child_directory_with_same_name_as_wrapper(self) -> None:
        dest = self._dest()
        wrapper = dest / "project"
        _write(wrapper / "CMakeLists.txt", CMAKE_TEXT)
        _write(wrapper / "project" / "README.md", "inner same-name child\n")
        _write(wrapper / "project" / "nested" / "data.bin", b"\x00\x01\x02")
        (wrapper / "project" / "empty-inside-child").mkdir()
        _write(wrapper / "src" / "main.c", "int main(void) { return 0; }\n")
        before = _snapshot(wrapper)

        self.assertEqual(unwrap_single_top_directory(dest), "project")

        self.assertEqual(_snapshot(dest), before)
        self.assertTrue((dest / "CMakeLists.txt").is_file())
        self.assertTrue((dest / "project").is_dir())
        self.assertEqual((dest / "project" / "README.md").read_text(encoding="utf-8"), "inner same-name child\n")
        self.assertEqual((dest / "project" / "nested" / "data.bin").read_bytes(), b"\x00\x01\x02")
        self.assertTrue((dest / "project" / "empty-inside-child").is_dir())
        self.assertTrue((dest / "src" / "main.c").is_file())
        self.assertEqual(_unexpected_temp_entries(dest), [])

    def test_child_file_with_same_name_as_wrapper(self) -> None:
        dest = self._dest()
        wrapper = dest / "project"
        _write(wrapper / "CMakeLists.txt", CMAKE_TEXT)
        _write(wrapper / "project", b"same-name child file\x00")
        _write(wrapper / "main.c", "int main(void) { return 0; }\n")
        before = _snapshot(wrapper)

        self.assertEqual(unwrap_single_top_directory(dest), "project")

        self.assertEqual(_snapshot(dest), before)
        self.assertTrue((dest / "project").is_file())
        self.assertEqual((dest / "project").read_bytes(), b"same-name child file\x00")
        self.assertTrue((dest / "CMakeLists.txt").is_file())
        self.assertEqual(_unexpected_temp_entries(dest), [])

    def test_child_differing_only_by_case_keeps_original_wrapper_name_returned(self) -> None:
        dest = self._dest()
        wrapper = dest / "Project"
        _write(wrapper / "CMakeLists.txt", CMAKE_TEXT)
        _write(wrapper / "project" / "child.txt", "lower-case child\n")
        before = _snapshot(wrapper)

        self.assertEqual(unwrap_single_top_directory(dest), "Project")

        self.assertEqual(_snapshot(dest), before)
        self.assertTrue((dest / "CMakeLists.txt").is_file())
        self.assertEqual((dest / "project" / "child.txt").read_text(encoding="utf-8"), "lower-case child\n")
        self.assertEqual(_unexpected_temp_entries(dest), [])

    # ------------------------------------------------------------------
    # Symbolic links / junctions
    # ------------------------------------------------------------------

    def test_directory_link_as_wrapper_is_rejected_and_target_is_untouched(self) -> None:
        """@verifies TW-LLR-041"""

        outside = self.root / "outside" / "real-project"
        _write(outside / "CMakeLists.txt", CMAKE_TEXT)
        _write(outside / "src" / "secret.c", "int secret(void) { return 7; }\n")
        outside_before = _snapshot(outside)
        dest = self._dest()
        link = dest / "linked-project"
        kind = _make_directory_link(link, outside)
        self.addCleanup(_remove_directory_link, link)

        self.assertIsNone(unwrap_single_top_directory(dest), kind)

        self.assertEqual([p.name for p in dest.iterdir()], ["linked-project"])
        self.assertTrue(os.path.lexists(link))
        self.assertFalse(os.path.lexists(dest / "CMakeLists.txt"))
        self.assertEqual(_snapshot(outside), outside_before)
        self.assertTrue((outside / "CMakeLists.txt").is_file())
        self.assertTrue((outside / "src" / "secret.c").is_file())
        self.assertEqual(_unexpected_temp_entries(dest), [])

    def test_directory_link_as_destination_is_rejected(self) -> None:
        target = self.root / "outside-dest"
        _write(target / "wrapped" / "CMakeLists.txt", CMAKE_TEXT)
        _write(target / "wrapped" / "main.c", "int main(void) { return 0; }\n")
        target_before = _snapshot(target)
        link = self.root / "linked-staging"
        kind = _make_directory_link(link, target)
        self.addCleanup(_remove_directory_link, link)

        self.assertIsNone(unwrap_single_top_directory(link), kind)

        self.assertEqual(_snapshot(target), target_before)
        self.assertTrue((target / "wrapped" / "CMakeLists.txt").is_file())
        self.assertFalse(os.path.lexists(target / "CMakeLists.txt"))
        self.assertEqual(_unexpected_temp_entries(target), [])

    # ------------------------------------------------------------------
    # Failure handling
    # ------------------------------------------------------------------

    def test_failure_at_any_rename_step_rolls_back_completely(self) -> None:
        """@verifies TW-LLR-041"""

        probe = self.root / "_probe"
        probe.mkdir()
        child_names = sorted(os.listdir(_make_rollback_tree(probe)))
        self.assertEqual(
            child_names,
            ["CMakeLists.txt", "a.txt", "empty", "project", "src", "z-last.bin"],
        )
        # Call 1 renames the wrapper to its temporary sibling; calls 2..7 move
        # the six children.  Fail exactly once at every one of those positions.
        for fail_at in range(1, 2 + len(child_names)):
            with self.subTest(fail_at=fail_at):
                dest = self._dest(f"rollback-{fail_at}")
                _make_rollback_tree(dest)
                before = _snapshot(dest)
                original_rename = os.rename
                calls: list[int] = []

                def flaky_rename(src: object, dst: object) -> object:
                    calls.append(1)
                    if len(calls) == fail_at:
                        raise PermissionError(f"simulated rename failure at call {fail_at}")
                    return original_rename(src, dst)

                with mock.patch("traceweave_platform.archive.os.rename", side_effect=flaky_rename):
                    result = unwrap_single_top_directory(dest)

                self.assertIsNone(result)
                self.assertGreaterEqual(len(calls), fail_at)
                self.assertEqual(_snapshot(dest), before)
                self.assertEqual([p.name for p in dest.iterdir()], ["project"])
                self.assertTrue((dest / "project" / "project" / "README.md").is_file())
                self.assertTrue((dest / "project" / "project" / "empty-inner").is_dir())
                self.assertEqual(_unexpected_temp_entries(dest), [])

    def test_failure_removing_empty_temp_directory_rolls_back_completely(self) -> None:
        """@verifies TW-LLR-041"""

        dest = self._dest()
        wrapper = _make_rollback_tree(dest)
        before = _snapshot(dest)
        original_rmdir = os.rmdir

        def failing_rmdir(path: object) -> object:
            candidate = Path(path)
            if candidate.parent == dest and candidate.name.startswith(TEMP_PREFIX):
                raise PermissionError("simulated rmdir failure")
            return original_rmdir(path)

        with mock.patch("traceweave_platform.archive.os.rmdir", side_effect=failing_rmdir):
            result = unwrap_single_top_directory(dest)

        self.assertIsNone(result)
        self.assertEqual(_snapshot(dest), before)
        self.assertTrue((wrapper / "CMakeLists.txt").is_file())
        self.assertEqual(_unexpected_temp_entries(dest), [])

    def test_unrecoverable_rename_failure_never_loses_files(self) -> None:
        """@verifies TW-LLR-041"""

        dest = self._dest()
        wrapper = _make_rollback_tree(dest)
        contents_before = _snapshot(wrapper)
        child_names = sorted(os.listdir(wrapper))
        fail_from = 4  # wrapper rename + first two children succeed; everything after fails
        expected_moved = fail_from - 2
        original_rename = os.rename
        calls: list[int] = []

        def broken_rename(src: object, dst: object) -> object:
            calls.append(1)
            if len(calls) >= fail_from:
                raise PermissionError("simulated persistent rename failure")
            return original_rename(src, dst)

        with mock.patch("traceweave_platform.archive.os.rename", side_effect=broken_rename):
            with self.assertRaises(OSError):
                unwrap_single_top_directory(dest)

        temp_dirs = [p for p in dest.iterdir() if p.name.startswith(TEMP_PREFIX)]
        self.assertEqual(len(temp_dirs), 1, "partially promoted tree must be identifiable")
        temp = temp_dirs[0]
        expected: dict[str, tuple[str, object]] = {temp.name: ("dir", None)}
        for rel, value in contents_before.items():
            child = rel.split("/", 1)[0]
            if child_names.index(child) < expected_moved:
                # Successfully promoted before the failure: still at dest root.
                expected[rel] = value
            else:
                # Not yet promoted: still inside the hidden temporary directory
                # (which is the renamed original wrapper).
                expected[f"{temp.name}/{rel}"] = value
        self.assertEqual(_snapshot(dest), expected)
        self.assertFalse((dest / "project").exists())
        # Every file's bytes are intact, just in one of the two reported locations.
        recovered_bytes = {
            value
            for kind, value in _snapshot(dest).values()
            if kind == "file"
        }
        for kind, value in contents_before.values():
            if kind == "file":
                self.assertIn(value, recovered_bytes)


if __name__ == "__main__":
    unittest.main()
