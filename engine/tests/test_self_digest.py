"""Self-management input collection and deterministic snapshot digest tests."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from traceweave_engine.self_digest import (
    DIGEST_PREFIX,
    EXCLUDED_DIR_NAMES,
    collect_self_inputs,
    files_digest_from_bytes,
    files_digest_from_paths,
    snapshot_digest,
    snapshot_files,
    source_digest,
    verify_source_digest,
)

FILES = {
    "requirements/self/self.doors.csv": "ID,Title\r\nSSY-SELF-001,Self\r\n",
    "requirements/self/nested/extra.csv": "ID,Title\r\nSSY-SELF-002,Nested\r\n",
    "requirements/self/crlf.doors.csv": b"ID,Title\r\nRAW,\xffbytes\r\n",
    "requirements/self/需求.csv": "ID,Title\r\n需求-1,中文\r\n",
    "requirements/self/.hidden.csv": "ignore",
    "requirements/self/notes.txt": "ignore",
    "requirements/other.csv": "ignore",
    "platform/traceweave_platform/__init__.py": "# package\n",
    "platform/traceweave_platform/sub/mod.py": "# module\n",
    "platform/traceweave_platform/notes.txt": "ignore",
    "platform/traceweave_platform/__pycache__/x.py": "ignore",
    "platform/console/app.js": "// console app\n",
    "platform/console/index.html": "<html></html>",
    "platform/console/styles.css": "body {}\n",
    "platform/console/README.md": "ignore",
    "platform/console/other.js": "ignore",
    "studio/src/App.tsx": "export const App = () => null;\n",
    "studio/src/main.tsx": "export {};\n",
    "studio/src/util.js": "export {};\n",
    "studio/src/util.jsx": "export {};\n",
    "studio/src/util.mjs": "export {};\n",
    "studio/src/util.cjs": "module.exports = {};\n",
    "studio/src/types.ts": "export type X = number;\n",
    "studio/src/vite-env.d.ts": "/// <reference types=\"vite\" />\n",
    "studio/src/App.test.tsx": "// test source is still source\n",
    "studio/src/data/model.json": '{"trace": true}',
    "studio/src/data/onboarding.md": "ignore",
    "studio/src/styles.css": "ignore",
    "studio/src/.hidden.ts": "ignore",
    "studio/src/node_modules/pkg/index.js": "ignore",
    "engine/traceweave_engine/builder.py": "# builder\n",
    "engine/traceweave_engine/__pycache__/builder.py": "ignore",
    "engine/traceweave_engine/notes.md": "ignore",
    "hierarchy/tw_hierarchy/build.py": "# hierarchy\n",
    "project_import/traceweave_import/importer.py": "# importer\n",
    "platform/tests/test_a.py": "# platform test\n",
    "platform/tests/e2e/real_acceptance.py": "# e2e py test\n",
    "platform/tests/artifacts/report.py": "ignore",
    "platform/tests/fixtures/sample.py": "ignore",
    "platform/tests/generated/sample.py": "ignore",
    "engine/tests/test_a.py": "# engine test\n",
    "engine/tests/support.py": "# engine support\n",
    "project_import/tests/test_i.py": "# import test\n",
    "hierarchy/tests/test_h.py": "# hierarchy test\n",
    "docs/guide.py": "ignore",
    "packaging/build.py": "ignore",
    "release/rel.py": "ignore",
    ".github/workflows/ci.yml": "ignore",
    "tools/self_management/gen.py": "ignore",
    ".local/x.py": "ignore",
    "engine/traceweave_engine/.cache/cached.py": "ignore",
}

EXPECTED = sorted(
    [
        "requirements/self/self.doors.csv",
        "requirements/self/nested/extra.csv",
        "requirements/self/crlf.doors.csv",
        "requirements/self/需求.csv",
        "platform/traceweave_platform/__init__.py",
        "platform/traceweave_platform/sub/mod.py",
        "platform/console/app.js",
        "platform/console/index.html",
        "platform/console/styles.css",
        "studio/src/App.tsx",
        "studio/src/main.tsx",
        "studio/src/util.js",
        "studio/src/util.jsx",
        "studio/src/util.mjs",
        "studio/src/util.cjs",
        "studio/src/types.ts",
        "studio/src/vite-env.d.ts",
        "studio/src/App.test.tsx",
        "engine/traceweave_engine/builder.py",
        "hierarchy/tw_hierarchy/build.py",
        "project_import/traceweave_import/importer.py",
        "platform/tests/test_a.py",
        "platform/tests/e2e/real_acceptance.py",
        "engine/tests/test_a.py",
        "engine/tests/support.py",
        "project_import/tests/test_i.py",
        "hierarchy/tests/test_h.py",
    ]
)


def raw_bytes(value) -> bytes:
    return value if isinstance(value, bytes) else value.encode("utf-8")


def materialize(root: Path, files=FILES) -> None:
    for rel, value in files.items():
        target = root / Path(*rel.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(value, bytes):
            target.write_bytes(value)
        else:
            target.write_text(value, encoding="utf-8", newline="")


def manual_digest(files) -> str:
    outer = hashlib.sha256()
    for rel in sorted(files):
        file_hash = hashlib.sha256(raw_bytes(files[rel])).hexdigest()
        outer.update(json.dumps([rel, file_hash], ensure_ascii=False).encode("utf-8"))
        outer.update(b"\n")
    return "sha256:" + outer.hexdigest()


def selected_files() -> dict:
    return {rel: FILES[rel] for rel in EXPECTED}


class SelfDigestTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="self-digest-")
        self.root = Path(self._tmp.name) / "repo"
        self.root.mkdir()
        materialize(self.root, FILES)
        self.digest = manual_digest(selected_files())

    def tearDown(self):
        self._tmp.cleanup()

    def test_collect_scope_order_and_exclusions(self):
        inputs = collect_self_inputs(self.root)
        self.assertEqual(inputs, EXPECTED)
        self.assertEqual(inputs, sorted(inputs))
        for rel in inputs:
            self.assertNotIn("\\", rel)
            self.assertFalse(rel.startswith("/"))
            self.assertNotIn("__pycache__", rel)
            self.assertNotIn("node_modules", rel)
            self.assertNotIn("artifacts", rel)
            self.assertNotIn("fixtures", rel)
        joined = "\n".join(inputs)
        for excluded in (
            ".github", "tools/", "docs/", "packaging/", "release/", "requirements/other.csv",
            "platform/console/README.md", "platform/console/other.js", "studio/src/styles.css",
            "studio/src/data/model.json", "studio/src/data/onboarding.md", ".hidden", ".cache",
            "notes.txt", "notes.md", "sample.py", "report.py",
        ):
            self.assertNotIn(excluded, joined)
        self.assertIn("__pycache__", EXCLUDED_DIR_NAMES)

    def test_source_digest_matches_canonical_sha256_format(self):
        digest = source_digest(self.root)
        self.assertEqual(digest, self.digest)
        self.assertTrue(digest.startswith("sha256:"))
        self.assertEqual(len(digest), len("sha256:") + 64)
        self.assertEqual(digest, DIGEST_PREFIX + digest[len(DIGEST_PREFIX):])
        self.assertEqual(digest[len(DIGEST_PREFIX):], digest[len(DIGEST_PREFIX):].lower())
        self.assertEqual(
            files_digest_from_bytes({rel: raw_bytes(v) for rel, v in selected_files().items()}),
            digest,
        )
        self.assertEqual(files_digest_from_paths(self.root, EXPECTED), digest)
        # str and Path roots are equivalent; both are cwd-independent.
        self.assertEqual(source_digest(str(self.root)), digest)
        original_cwd = os.getcwd()
        try:
            os.chdir(tempfile.gettempdir())
            self.assertEqual(source_digest(self.root), digest)
        finally:
            os.chdir(original_cwd)

    def test_crlf_and_non_utf8_bytes_are_hashed_raw(self):
        rel = "requirements/self/crlf.doors.csv"
        value = FILES[rel]
        self.assertIsInstance(value, bytes)
        self.assertIn(b"\r\n", value)
        self.assertIn(b"\xff", value)
        path = self.root / rel
        self.assertEqual(path.read_bytes(), value)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), hashlib.sha256(value).hexdigest())

    def test_snapshot_files_roundtrip_and_no_extra_artifacts(self):
        snapshot = Path(self._tmp.name) / "snapshot"
        copied = snapshot_files(self.root, snapshot)
        self.assertEqual(copied, EXPECTED)
        self.assertEqual(snapshot_digest(snapshot), self.digest)
        self.assertEqual(source_digest(self.root), self.digest)
        written = sorted(
            p.relative_to(snapshot).as_posix()
            for p in snapshot.rglob("*")
            if p.is_file()
        )
        self.assertEqual(written, EXPECTED)
        self.assertEqual((snapshot / "requirements/self/crlf.doors.csv").read_bytes(), FILES["requirements/self/crlf.doors.csv"])
        # Existing non-empty destination is refused, empty existing directory is accepted.
        with self.assertRaises(ValueError):
            snapshot_files(self.root, snapshot)
        empty = Path(self._tmp.name) / "empty-snapshot"
        empty.mkdir()
        self.assertEqual(snapshot_files(self.root, empty), EXPECTED)
        self.assertEqual(snapshot_digest(empty), self.digest)

    def test_snapshot_digest_covers_every_regular_file_and_detects_extras(self):
        snapshot = Path(self._tmp.name) / "snapshot"
        snapshot_files(self.root, snapshot)
        (snapshot / "extra.txt").write_text("extra", encoding="utf-8")
        all_files = selected_files()
        all_files["extra.txt"] = "extra"
        self.assertEqual(snapshot_digest(snapshot), manual_digest(all_files))
        self.assertNotEqual(snapshot_digest(snapshot), self.digest)
        # Hidden files and caches inside a snapshot are NOT filtered: the
        # snapshot must contain exactly the collected inputs.
        (snapshot / "__pycache__").mkdir()
        (snapshot / "__pycache__/x.py").write_text("x", encoding="utf-8")
        self.assertNotEqual(snapshot_digest(snapshot), manual_digest(all_files))

    def test_empty_repository_digest_is_sha256_of_empty_stream(self):
        empty = Path(self._tmp.name) / "empty-repo"
        empty.mkdir()
        self.assertEqual(collect_self_inputs(empty), [])
        expected = "sha256:" + hashlib.sha256(b"").hexdigest()
        self.assertEqual(source_digest(empty), expected)
        self.assertEqual(files_digest_from_bytes({}), expected)
        snapshot = Path(self._tmp.name) / "empty-snapshot"
        self.assertEqual(snapshot_files(empty, snapshot), [])
        self.assertEqual(snapshot_digest(snapshot), expected)

    def test_missing_optional_directories_are_skipped(self):
        sparse = Path(self._tmp.name) / "sparse"
        sparse.mkdir()
        (sparse / "engine").mkdir()
        (sparse / "engine" / "tests").mkdir()
        (sparse / "engine" / "tests" / "test_only.py").write_bytes(b"# x\n")
        self.assertEqual(collect_self_inputs(sparse), ["engine/tests/test_only.py"])
        self.assertEqual(
            source_digest(sparse),
            files_digest_from_bytes({"engine/tests/test_only.py": b"# x\n"}),
        )

    def test_digest_changes_with_content_or_relative_path(self):
        self.assertTrue(verify_source_digest(self.root, self.digest))
        changed = Path(self._tmp.name) / "changed"
        changed.mkdir()
        materialize(changed, FILES)
        (changed / "requirements/self/self.doors.csv").write_text("changed", encoding="utf-8")
        self.assertNotEqual(source_digest(changed), self.digest)
        self.assertFalse(verify_source_digest(changed, self.digest))
        # Moving identical bytes to a different managed path changes the digest.
        moved = Path(self._tmp.name) / "moved"
        moved.mkdir()
        materialize(moved, {"requirements/self/self.doors.csv": FILES["requirements/self/self.doors.csv"]})
        self.assertNotEqual(source_digest(moved), self.digest)

    def test_verify_source_digest_formats(self):
        self.assertTrue(verify_source_digest(self.root, self.digest))
        self.assertFalse(verify_source_digest(self.root, self.digest[len("sha256:"):]))
        self.assertFalse(verify_source_digest(self.root, self.digest.upper()))
        self.assertFalse(verify_source_digest(self.root, "sha256:" + "0" * 64))
        self.assertFalse(verify_source_digest(self.root, "md5:" + "0" * 32))
        self.assertFalse(verify_source_digest(self.root, ""))
        self.assertFalse(verify_source_digest(self.root, None))  # type: ignore[arg-type]
        self.assertFalse(verify_source_digest(self.root, self.digest + "00"))

    def test_bad_roots_and_destinations(self):
        with self.assertRaises(FileNotFoundError):
            collect_self_inputs(Path(self._tmp.name) / "missing")
        with self.assertRaises(FileNotFoundError):
            source_digest(Path(self._tmp.name) / "missing")
        with self.assertRaises(NotADirectoryError):
            source_digest(self.root / "requirements/self/self.doors.csv")
        with self.assertRaises(FileNotFoundError):
            snapshot_digest(Path(self._tmp.name) / "missing-snapshot")
        with self.assertRaises(NotADirectoryError):
            snapshot_digest(self.root / "requirements/self/self.doors.csv")
        with self.assertRaises(NotADirectoryError):
            snapshot_files(self.root, self.root / "requirements/self/self.doors.csv")
        with self.assertRaises(TypeError):
            files_digest_from_bytes({"a": "text-not-bytes"})  # type: ignore[dict-item]

    def test_symlinks_are_not_followed_or_hashed(self):
        link = self.root / "engine" / "tests" / "link.py"
        try:
            os.symlink(str(self.root / "requirements" / "self" / "self.doors.csv"), str(link))
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation is not permitted in this environment")
        self.assertNotIn("engine/tests/link.py", collect_self_inputs(self.root))
        self.assertEqual(source_digest(self.root), self.digest)
        snapshot = Path(self._tmp.name) / "snap-symlink"
        snapshot_files(self.root, snapshot)
        self.assertFalse((snapshot / "engine" / "tests" / "link.py").exists())
        # A symlink placed into a snapshot is ignored by snapshot_digest too.
        os.symlink(str(snapshot / "requirements" / "self" / "self.doors.csv"), str(snapshot / "engine" / "tests" / "link.py"))
        self.assertEqual(snapshot_digest(snapshot), self.digest)


class RepositorySelfDigestSanityTests(unittest.TestCase):
    def test_real_repository_scope_and_digest_shape(self):
        repo = Path(__file__).resolve().parents[2]
        inputs = collect_self_inputs(repo)
        self.assertEqual(inputs, sorted(inputs))
        self.assertIn("engine/traceweave_engine/self_digest.py", inputs)
        self.assertIn("engine/traceweave_engine/builder.py", inputs)
        self.assertIn("platform/traceweave_platform/archive.py", inputs)
        self.assertIn("studio/src/App.tsx", inputs)
        self.assertNotIn("engine/traceweave_engine/__pycache__/builder.py", inputs)
        for rel in inputs:
            self.assertFalse(rel.startswith(".github/"), rel)
            self.assertFalse(rel.startswith("tools/"), rel)
            self.assertFalse(rel.startswith("docs/"), rel)
            self.assertNotIn("__pycache__", rel)
        digest = source_digest(repo)
        self.assertRegex(digest, r"^sha256:[0-9a-f]{64}$")
        self.assertTrue(verify_source_digest(repo, digest))


if __name__ == "__main__":
    unittest.main()
