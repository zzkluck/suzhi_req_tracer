"""Upload/archive extraction attacks: zip/tar traversal, links, devices, bombs, base64, sourcePath."""

from __future__ import annotations

import base64
import gzip
import io
import json
import os
import stat
import tarfile
import time
import unittest
import warnings
import zipfile

from tests.fakes import CMAKE_SOURCE, make_zip

from traceweave_platform.archive import extract_archive
from traceweave_platform.config import Limits, PlatformConfig
from traceweave_platform.service import PlatformService


def zip_with(entries: list[tuple]) -> bytes:
    """Build a zip from (name, data, unix_mode_or_None) tuples."""

    buf = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for entry in entries:
                name, data = entry[0], entry[1]
                mode = entry[2] if len(entry) > 2 else None
                info = zipfile.ZipInfo(name)
                info.create_system = 3 if mode is not None else 0
                if mode is not None:
                    info.external_attr = (mode & 0xFFFF) << 16
                zf.writestr(info, data)
    return buf.getvalue()


def tar_gz_with(members: list[dict]) -> bytes:
    """Build a gzip tar from dicts: {name, data?, type?, linkname?}."""

    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tf:
        for spec in members:
            data = spec.get("data", b"")
            if isinstance(data, str):
                data = data.encode("utf-8")
            info = tarfile.TarInfo(name=spec["name"])
            info.size = len(data)
            info.type = spec.get("type", tarfile.REGTYPE)
            if "linkname" in spec:
                info.linkname = spec["linkname"]
            tf.addfile(info, io.BytesIO(data) if info.size else None)
    return gzip.compress(raw.getvalue(), mtime=0)


try:
    from ._support import AuditCase
except ImportError:  # direct execution
    from _support import AuditCase  # type: ignore[no-redef]


class ArchiveUploadTests(AuditCase):
    def _assert_failed_clean(self, pid: str, raw: bytes, filename: str, *, needle: str | None = None) -> dict:
        status, _headers, data, body = self.upload_archive(pid, raw, filename)
        self.assertEqual(status, 202, body[:300])
        job = self.wait_job(data["job"]["id"])
        self.assertEqual(job["status"], "failed", job)
        if needle is not None:
            self.assertIn(needle, job["error"])
        self.assertNotIn("Traceback", job["error"])
        self.assertNotIn(str(self.root), job["error"])
        # The staging dir is removed and no published snapshot remains on failure.
        tmp = self.root / "data" / "tmp"
        self.assertEqual([p.name for p in tmp.iterdir()], [], "staging cleanup")
        self.assertFalse(
            (self.root / "data" / "projects" / pid / "source-revisions" / data["sourceRevision"]["id"] / "snapshot").exists()
        )
        detail = self.detail(pid)
        src = [s for s in detail["sourceRevisions"] if s["id"] == data["sourceRevision"]["id"]][0]
        self.assertEqual(src["status"], "failed")
        self.assertIsNone(src["summary"])
        return job

    def test_zip_traversal_absolute_backslash_nul_and_control_names_rejected(self) -> None:
        """@verifies TW-LLR-039
        @verifies TW-LLR-112
        """

        self.start()
        pid = self.create_project("zip 路径攻击")["id"]
        absolute_target = str(self.root / "abs-escape.txt")
        names = [
            "../escaped.txt",
            "a/../../escaped.txt",
            absolute_target,
            "a\\b.txt",
            "null\x00.txt",
            "ctrl\x01.txt",
            "del\x7f.txt",
            "C:/windows.txt",
        ]
        for name in names:
            raw = zip_with([(name, "payload", None)])
            self._assert_failed_clean(pid, raw, "attack.zip")
            self.assertFalse((self.root / "escaped.txt").exists(), name)
            self.assertFalse((self.root / "abs-escape.txt").exists(), name)
        # Nothing escaped into the parent of the data dir or temp.
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["data", "studio-dist"])

    def test_tar_symlink_hardlink_fifo_char_device_and_traversal_rejected(self) -> None:
        """@verifies TW-LLR-039
        @verifies TW-LLR-112
        """

        self.start()
        pid = self.create_project("tar 特殊成员")["id"]
        cases = [
            ("symlink", [{"name": "link", "type": tarfile.SYMTYPE, "linkname": "/etc/passwd"}]),
            ("hardlink", [{"name": "a", "data": "x"}, {"name": "b", "type": tarfile.LNKTYPE, "linkname": "a"}]),
            ("fifo", [{"name": "pipe", "type": tarfile.FIFOTYPE}]),
            ("chrdev", [{"name": "dev", "type": tarfile.CHRTYPE}]),
            ("blkdev", [{"name": "blk", "type": tarfile.BLKTYPE}]),
            ("dotdot", [{"name": "../escaped.txt", "data": "payload"}]),
            ("absolute", [{"name": str(self.root / "abs-escape.txt"), "data": "payload"}]),
            ("backslash", [{"name": "a\\b.txt", "data": "payload"}]),
        ]
        for label, members in cases:
            raw = tar_gz_with(members)
            job = self._assert_failed_clean(pid, raw, "attack.tar.gz")
            self.assertTrue(job["error"], label)
            self.assertFalse((self.root / "escaped.txt").exists(), label)
            self.assertFalse((self.root / "abs-escape.txt").exists(), label)
            self.assertFalse((self.root / "data" / "tmp").joinpath("escaped.txt").exists(), label)

    def test_zip_symlink_and_special_modes_duplicates_and_path_conflicts_rejected(self) -> None:
        """@verifies TW-LLR-039
        @verifies TW-LLR-112
        """

        self.start()
        pid = self.create_project("zip 符号链接与冲突")["id"]
        link = zip_with([("link", "/etc/passwd", stat.S_IFLNK | 0o777)])
        self._assert_failed_clean(pid, link, "link.zip")
        fifo = zip_with([("pipe", "", stat.S_IFIFO | 0o644)])
        self._assert_failed_clean(pid, fifo, "fifo.zip")
        dev = zip_with([("dev", "", stat.S_IFCHR | 0o644)])
        self._assert_failed_clean(pid, dev, "dev.zip")
        duplicate = zip_with([("CMakeLists.txt", "a"), ("CMakeLists.txt", "b")])
        self._assert_failed_clean(pid, duplicate, "dup.zip")
        conflict = zip_with([("a", "file"), ("a/b", "nested")])
        self._assert_failed_clean(pid, conflict, "conflict.zip")
        # Same path after normalization "./a" vs "a" must be treated as a duplicate.
        normalized_dup = zip_with([("./CMakeLists.txt", "a"), ("CMakeLists.txt", "b")])
        self._assert_failed_clean(pid, normalized_dup, "norm.zip")

    def test_archive_size_file_count_and_compression_bomb_limits(self) -> None:
        """@verifies TW-LLR-039
        @verifies TW-LLR-050
        @verifies TW-LLR-112
        """

        limits = Limits(
            max_body_bytes=2_000_000,
            max_upload_bytes=200_000,
            max_extracted_bytes=1024,
            max_archive_files=4,
            max_source_file_bytes=2048,
            max_source_bytes=4096,
        )
        self.start(limits=limits)
        pid = self.create_project("bomb")["id"]
        # 100 KB of zeros compresses to a few hundred bytes but exceeds the per-file limit.
        bomb = make_zip({"CMakeLists.txt": "project(x)\n", "bomb.bin": b"\x00" * 100_000})
        self.assertLess(len(bomb), 10_000)
        self._assert_failed_clean(pid, bomb, "bomb.zip", needle="上限")
        # Many entries exceed max_archive_files before any extraction.
        many = make_zip({f"f{i}.txt": "x" for i in range(6)})
        self._assert_failed_clean(pid, many, "many.zip", needle="上限")
        # Total declared size above max_extracted_bytes.
        total = zip_with([("a.txt", b"A" * 800), ("b.txt", b"B" * 800), ("CMakeLists.txt", "project(x)\n")])
        self._assert_failed_clean(pid, total, "total.zip", needle="上限")
        # Same declared-size protection for tar.gz.
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w:gz") as tf:
            for name, data in (("CMakeLists.txt", b"project(x)\n"), ("bomb.bin", b"\x00" * 10_000)):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))
        self._assert_failed_clean(pid, raw.getvalue(), "bomb.tar.gz", needle="上限")
        # A small benign archive still succeeds under the same limits.
        good = make_zip({"CMakeLists.txt": "project(x)\n", "a.txt": "ok"})
        status, _headers, data, body = self.upload_archive(pid, good)
        self.assertEqual(status, 202, body[:200])
        self.assertEqual(self.wait_job(data["job"]["id"])["status"], "succeeded")

    def test_base64_archive_filename_and_upload_limit_validation(self) -> None:
        """@verifies TW-LLR-038
        @verifies TW-LLR-050
        @verifies TW-LLR-112
        """

        self.start(limits=Limits(max_body_bytes=1_000_000, max_upload_bytes=100))
        pid = self.create_project("base64")["id"]
        valid = base64.b64encode(make_zip(CMAKE_SOURCE)).decode("ascii")
        bad_bodies = [
            {"archiveBase64": "!!!not-base64!!!", "archiveFilename": "a.zip"},
            {"archiveBase64": "data:application/zip;base64," + valid, "archiveFilename": "a.zip"},
            {"archiveBase64": "", "archiveFilename": "a.zip"},
            {"archiveBase64": "   \n\t ", "archiveFilename": "a.zip"},
            {"archiveBase64": 123, "archiveFilename": "a.zip"},
            {"archiveBase64": valid, "archiveFilename": "evil.exe"},
            {"archiveBase64": valid, "archiveFilename": "../evil.zip"},
            {"archiveBase64": valid, "archiveFilename": "a\\b.zip"},
            {"archiveBase64": valid, "archiveFilename": "a\x01b.zip"},
            {"archiveBase64": valid, "archiveFilename": ".."},
            {"archiveBase64": valid},
            {"archiveFilename": "a.zip"},
            {"sourcePath": str(self.root)},
            {"archiveBase64": valid, "archiveFilename": "a.zip", "sourcePath": str(self.root)},
        ]
        for body in bad_bodies:
            status, _headers, data, raw = self.json_request("POST", f"/api/projects/{pid}/source-imports", body)
            self.assertEqual(status, 400, (body.keys(), raw[:200]))
            self.assertEqual(data["error"]["code"], "VALIDATION_ERROR")
        # Decoded size over max_upload_bytes (100) is 413; JSON body itself is small.
        big = b"PK\x03\x04" + b"\x00" * 200
        status, _headers, data, raw = self.upload_archive(pid, big)
        self.assertEqual(status, 413, raw[:200])
        self.assertEqual(data["error"]["code"], "PAYLOAD_TOO_LARGE")
        self.assertEqual(self.detail(pid)["sourceRevisions"], [])
        self.assertEqual(self.detail(pid)["jobs"], [])

    def test_source_path_whitelist_prefix_symlink_null_and_file_checks(self) -> None:
        allowed = self.root / "allowed"
        allowed.mkdir()
        (allowed / "CMakeLists.txt").write_text("project(audit C)\n", encoding="utf-8")
        (allowed / "main.c").write_text("int main(void){return 0;}\n", encoding="utf-8")
        outside = self.root / "secret-outside"
        outside.mkdir()
        (outside / "CMakeLists.txt").write_text("project(secret C)\n", encoding="utf-8")
        (outside / "secret.txt").write_text("TOP-SECRET", encoding="utf-8")
        sibling = self.root / "allowed-evil"
        sibling.mkdir()
        (sibling / "CMakeLists.txt").write_text("project(evil C)\n", encoding="utf-8")
        os.symlink(outside, allowed / "escape")
        os.symlink(outside / "secret.txt", allowed / "secret-link.txt")
        self.start(allow_roots=(allowed,))
        pid = self.create_project("sourcePath")["id"]
        bad = [
            str(allowed / ".." / "allowed-evil"),
            str(sibling),
            str(allowed) + "-evil",
            str(allowed / "escape"),
            str(allowed) + "\x00x",
            str(allowed / "does-not-exist"),
            str(allowed / "CMakeLists.txt"),
        ]
        for path in bad:
            status, _headers, data, raw = self.json_request(
                "POST", f"/api/projects/{pid}/source-imports", {"sourcePath": path}
            )
            self.assertEqual(status, 400, (path, raw[:200]))
            self.assertEqual(data["error"]["code"], "VALIDATION_ERROR")
        # Inside the whitelist works; symlinks inside the tree are skipped, never followed.
        status, _headers, data, raw = self.json_request(
            "POST", f"/api/projects/{pid}/source-imports", {"sourcePath": str(allowed)}
        )
        self.assertEqual(status, 202, raw[:200])
        job = self.wait_job(data["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        snap = self.root / "data" / "projects" / pid / "source-revisions" / data["sourceRevision"]["id"] / "snapshot"
        self.assertEqual(sorted(p.name for p in snap.iterdir()), ["CMakeLists.txt", "main.c"])
        self.assertFalse((snap / "escape").exists())
        self.assertFalse((snap / "secret-link.txt").exists())
        status, _headers, rev, raw = self.json_request("GET", f"/api/projects/{pid}/source-revisions/{data['sourceRevision']['id']}")
        self.assertEqual(status, 200)
        self.assertEqual(rev["sourceRevision"]["status"], "ready")
        # Without any allow root the feature is disabled with a stable reason.
        self.stop()
        self.start()
        status, _headers, err, raw = self.json_request(
            "POST", f"/api/projects/{pid}/source-imports", {"sourcePath": str(allowed)}
        )
        self.assertEqual(status, 400)
        self.assertEqual(err["error"]["details"]["reason"], "source_path_disabled")

    def test_nested_archive_is_plain_data_and_overlong_unicode_name_fails_cleanly(self) -> None:
        """@verifies TW-LLR-112"""

        self.start()
        pid = self.create_project("嵌套归档")["id"]
        inner_evil = zip_with([("../inner-escaped.txt", "payload", None)])
        outer = zip_with([("CMakeLists.txt", "project(x)\n", None), ("inner.zip", inner_evil, None), ("资料/说明.txt", "ok", None)])
        status, _headers, data, body = self.upload_archive(pid, outer, "outer.zip")
        self.assertEqual(status, 202, body[:200])
        job = self.wait_job(data["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        snap = self.root / "data" / "projects" / pid / "source-revisions" / data["sourceRevision"]["id"] / "snapshot"
        self.assertEqual((snap / "inner.zip").read_bytes(), inner_evil)
        self.assertFalse((self.root / "inner-escaped.txt").exists())
        # A single 300-byte UTF-8 filename component cannot be created by the OS; cleanup
        # must turn it into a clean job failure rather than an internal crash.
        long_name = "a" * 260 + ".txt"
        raw = zip_with([("CMakeLists.txt", "project(x)\n", None), (long_name, "x", None)])
        self._assert_failed_clean(pid, raw, "long.zip")

    def test_repeated_upload_is_content_addressed_and_does_not_overwrite_blob(self) -> None:
        """@verifies TW-LLR-038
        @verifies TW-LLR-112
        @verifies TW-LLR-124
        """

        self.start()
        pid = self.create_project("blob")["id"]
        raw = make_zip(CMAKE_SOURCE)
        first = self.import_source_ok(pid, raw, "one.zip")
        blob_dir = self.root / "data" / "blobs" / "archives"
        digest = first["sourceRevision"]["sha256"]
        blob = blob_dir / f"{digest}.bin"
        original_bytes = blob.read_bytes()
        self.assertEqual(original_bytes, raw)
        second = self.import_source_ok(pid, raw, "two.zip")
        self.assertEqual(second["sourceRevision"]["sha256"], digest)
        self.assertEqual(sorted(p.name for p in blob_dir.iterdir()), [f"{digest}.bin"])
        self.assertEqual(blob.read_bytes(), original_bytes)
        self.assertNotEqual(first["sourceRevision"]["id"], second["sourceRevision"]["id"])


if __name__ == "__main__":
    unittest.main()
