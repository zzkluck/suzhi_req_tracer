"""Unit-level evidence for CLI startup, atomic writes, SQLite transactions and shutdown."""

from __future__ import annotations

import io
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

try:
    from .fakes import FakePipeline
except ImportError:  # direct execution
    from fakes import FakePipeline  # type: ignore[no-redef]

from traceweave_platform import cli, util
from traceweave_platform.config import PlatformConfig
from traceweave_platform.jobs import JobManager
from traceweave_platform.service import PlatformService
from traceweave_platform.storage import Storage


class _StopServer:
    """Fake bound server used to stop ``serve_forever`` deterministically."""

    def __init__(self, host: str, port: int) -> None:
        self.server_address = (host, 43210 if port == 0 else port)
        self.closed = False

    def serve_forever(self, poll_interval: float = 0.25) -> None:
        raise KeyboardInterrupt

    def server_close(self) -> None:
        self.closed = True


class CliStartupTests(unittest.TestCase):
    def test_parser_defaults_are_loopback_and_port_4320(self) -> None:
        """@verifies TW-LLR-107"""

        parser = cli.build_parser()
        args = parser.parse_args(["serve"])
        self.assertEqual(args.host, "127.0.0.1")
        self.assertEqual(args.port, 4320)
        ephemeral = parser.parse_args(["serve", "--host", "0.0.0.0", "--port", "0"])
        self.assertEqual(ephemeral.host, "0.0.0.0")
        self.assertEqual(ephemeral.port, 0)

    def test_run_serve_prints_actual_ephemeral_port_and_writes_only_data_dir(self) -> None:
        """@verifies TW-LLR-107
        @verifies TW-LLR-124
        """

        with tempfile.TemporaryDirectory(prefix="tw-cli-start-") as raw:
            tmp = Path(raw)
            data_dir = tmp / "data"
            args = cli.build_parser().parse_args(
                [
                    "serve",
                    "--port",
                    "0",
                    "--data-dir",
                    str(data_dir),
                    "--console-dir",
                    str(tmp / "no-console"),
                    "--studio-dist",
                    str(tmp / "no-studio"),
                ]
            )
            fake = _StopServer("127.0.0.1", 0)
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(cli, "create_server", return_value=fake):
                with redirect_stdout(out), redirect_stderr(err):
                    rc = cli._run_serve(args)
            self.assertEqual(rc, 0)
            self.assertTrue(fake.closed)
            printed = out.getvalue()
            self.assertIn("http://127.0.0.1:43210/", printed)
            self.assertIn("已启动", printed)
            self.assertIn("正在关闭", printed)
            self.assertNotIn("警告", err.getvalue())
            # The only filesystem output is inside the requested --data-dir.
            self.assertEqual(sorted(p.name for p in tmp.iterdir()), ["data"])
            self.assertTrue((data_dir / "platform.sqlite3").is_file())
            self.assertTrue(
                {"platform.sqlite3", "projects", "blobs", "tmp"} <= {p.name for p in data_dir.iterdir()}
            )

    def test_run_serve_warns_for_non_loopback_and_handles_ctrl_c(self) -> None:
        """@verifies TW-LLR-107
        @verifies TW-LLR-123
        """

        with tempfile.TemporaryDirectory(prefix="tw-cli-warn-") as raw:
            tmp = Path(raw)
            data_dir = tmp / "data"
            args = cli.build_parser().parse_args(
                [
                    "serve",
                    "--host",
                    "0.0.0.0",
                    "--port",
                    "4321",
                    "--data-dir",
                    str(data_dir),
                    "--console-dir",
                    str(tmp / "no-console"),
                    "--studio-dist",
                    str(tmp / "no-studio"),
                ]
            )
            fake = _StopServer("0.0.0.0", 4321)
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(cli, "create_server", return_value=fake):
                with redirect_stdout(out), redirect_stderr(err):
                    rc = cli._run_serve(args)
            self.assertEqual(rc, 0)
            self.assertTrue(fake.closed)
            self.assertIn("http://0.0.0.0:4321/", out.getvalue())
            warning = err.getvalue()
            self.assertIn("非回环地址监听", warning)
            self.assertIn("没有认证/TLS", warning)
            # Ctrl-C closed the SQLite connection; the data dir remains readable.
            reopened = Storage(data_dir)
            try:
                self.assertGreaterEqual(reopened.query_one("PRAGMA user_version")[0], 2)
            finally:
                reopened.close()


class AtomicWriteTests(unittest.TestCase):
    def test_atomic_write_fsyncs_sibling_temp_then_replaces_and_cleans_up(self) -> None:
        """@verifies TW-LLR-119"""

        with tempfile.TemporaryDirectory(prefix="tw-atomic-") as raw:
            tmp = Path(raw)
            target = tmp / "model.json"
            target.write_bytes(b"old")
            events: list[object] = []
            real_fsync, real_replace = os.fsync, os.replace

            def fsync_spy(fd: int) -> None:
                events.append("fsync")
                real_fsync(fd)

            def replace_spy(src: object, dst: object) -> None:
                events.append(("replace", Path(src).parent, Path(src).name, Path(dst)))
                real_replace(src, dst)

            with mock.patch.object(util.os, "fsync", side_effect=fsync_spy), mock.patch.object(
                util.os, "replace", side_effect=replace_spy
            ):
                util.atomic_write_bytes(target, b"new-complete-bytes")
            self.assertEqual(target.read_bytes(), b"new-complete-bytes")
            self.assertEqual(events[0], "fsync")
            replacement = events[1]
            self.assertIsInstance(replacement, tuple)
            assert isinstance(replacement, tuple)
            self.assertEqual(replacement[0], "replace")
            self.assertEqual(replacement[1], tmp)
            self.assertTrue(str(replacement[2]).startswith(".model.json.tmp-"))
            self.assertEqual(replacement[3], target)
            self.assertEqual(sorted(p.name for p in tmp.iterdir()), ["model.json"])
            # The JSON wrapper publishes the same way and remains valid JSON.
            util.atomic_write_json(target, {"键": "值", "items": [1, 2]})
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"键": "值", "items": [1, 2]})
            self.assertEqual(sorted(p.name for p in tmp.iterdir()), ["model.json"])

    def test_failed_replace_preserves_old_file_and_removes_temp(self) -> None:
        """@verifies TW-LLR-119"""

        with tempfile.TemporaryDirectory(prefix="tw-atomic-fail-") as raw:
            target = Path(raw) / "model.json"
            target.write_bytes(b"original-complete-bytes")
            with mock.patch.object(util.os, "replace", side_effect=OSError("injected replace failure")):
                with self.assertRaises(OSError):
                    util.atomic_write_bytes(target, b"half-published")
            self.assertEqual(target.read_bytes(), b"original-complete-bytes")
            self.assertEqual(sorted(p.name for p in Path(raw).iterdir()), ["model.json"])


class StorageTransactionTests(unittest.TestCase):
    def test_storage_pragmas_triggers_rollback_and_reopen_persistence(self) -> None:
        """@verifies TW-LLR-119
        @verifies TW-LLR-121
        """

        with tempfile.TemporaryDirectory(prefix="tw-storage-") as raw:
            data_dir = Path(raw) / "data"
            storage = Storage(data_dir)
            try:
                self.assertEqual(str(storage.query_one("PRAGMA journal_mode")[0]).lower(), "wal")
                self.assertEqual(storage.query_one("PRAGMA foreign_keys")[0], 1)
                self.assertEqual(storage.query_one("PRAGMA synchronous")[0], 1)  # NORMAL
                self.assertGreaterEqual(storage.query_one("PRAGMA busy_timeout")[0], 30000)
                self.assertGreaterEqual(storage.query_one("PRAGMA user_version")[0], 2)
                triggers = {
                    row["name"]
                    for row in storage.query_all(
                        "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='audit_log'"
                    )
                }
                self.assertTrue({"audit_log_no_update", "audit_log_no_delete"} <= triggers)
                now = "2026-01-01T00:00:00.000Z"
                with self.assertRaises(RuntimeError):
                    with storage.transaction() as conn:
                        conn.execute(
                            "INSERT INTO projects (id,name,name_key,created_at,updated_at) VALUES (?,?,?,?,?)",
                            ("prj_rollback", "回滚", "回滚", now, now),
                        )
                        raise RuntimeError("rollback marker")
                self.assertIsNone(storage.query_one("SELECT 1 AS x FROM projects WHERE id='prj_rollback'"))
                with storage.transaction() as conn:
                    conn.execute(
                        "INSERT INTO projects (id,name,name_key,created_at,updated_at) VALUES (?,?,?,?,?)",
                        ("prj_commit", "提交", "提交", now, now),
                    )
                self.assertEqual(storage.query_one("SELECT COUNT(*) AS c FROM projects")["c"], 1)
                # Audit rows cannot be updated or deleted even through raw SQL.
                with storage.transaction() as conn:
                    conn.execute(
                        "INSERT INTO audit_log (id,project_id,ts,actor,action,detail_json) VALUES (?,?,?,?,?,?)",
                        ("aud_1", "prj_commit", now, "local-user", "create_project", "{}"),
                    )
                with self.assertRaises(sqlite3.DatabaseError):
                    storage.execute("UPDATE audit_log SET actor='mallory' WHERE id='aud_1'")
                with self.assertRaises(sqlite3.DatabaseError):
                    storage.execute("DELETE FROM audit_log WHERE id='aud_1'")
            finally:
                storage.close()
                storage.close()  # idempotent
            reopened = Storage(data_dir)
            try:
                self.assertEqual(reopened.query_one("SELECT COUNT(*) AS c FROM projects")["c"], 1)
                self.assertEqual(reopened.query_one("SELECT COUNT(*) AS c FROM audit_log")["c"], 1)
            finally:
                reopened.close()


class JobAndServiceLifecycleTests(unittest.TestCase):
    def test_job_manager_shutdown_is_idempotent_and_rejects_new_submissions(self) -> None:
        """@verifies TW-LLR-123"""

        ran = threading.Event()
        seen: list[str] = []

        class _StubService:
            def run_job(self, job_id: str) -> None:
                seen.append(job_id)
                ran.set()

        manager = JobManager(_StubService(), workers=1, enabled=True)
        manager.submit("job_one")
        self.assertTrue(ran.wait(5.0), "worker did not run the submitted job")
        manager.shutdown(wait=True)
        manager.shutdown(wait=True)  # idempotent second close
        self.assertEqual(seen, ["job_one"])
        with self.assertRaises(RuntimeError):
            manager.submit("job_after_close")
        self.assertEqual(seen, ["job_one"])

    def test_service_close_is_idempotent_and_releases_sqlite_connection(self) -> None:
        """@verifies TW-LLR-123"""

        with tempfile.TemporaryDirectory(prefix="tw-close-") as raw:
            service = PlatformService(
                PlatformConfig(data_dir=Path(raw) / "data"),
                pipeline=FakePipeline(),
                start_workers=False,
            )
            service.close()
            service.close()
            with self.assertRaises(RuntimeError):
                service.storage.query_all("SELECT 1")


if __name__ == "__main__":
    unittest.main()
