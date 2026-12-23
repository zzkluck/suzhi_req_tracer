"""Persistence, atomicity, privilege/permission and tamper-detection probes."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
import threading
import unittest
from unittest import mock

from tests.fakes import CMAKE_SOURCE, FakePipeline, make_zip

from traceweave_platform.util import sha256_bytes

try:
    from ._support import AuditCase
except ImportError:  # direct execution
    from _support import AuditCase  # type: ignore[no-redef]


class _OverlapPipeline(FakePipeline):
    """FakePipeline that records the maximum number of concurrent job calls."""

    def __init__(self) -> None:
        super().__init__()
        self._track_lock = threading.Lock()
        self.active = 0
        self.max_active = 0

    def _track(self) -> None:
        import time

        with self._track_lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        time.sleep(0.12)
        with self._track_lock:
            self.active -= 1

    def scan_source(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        self._track()
        return super().scan_source(*args, **kwargs)

    def build_evidence_bundle(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        self._track()
        return super().build_evidence_bundle(*args, **kwargs)


class StorageConcurrencyTests(AuditCase):
    def test_concurrent_evidence_activation_is_serialised_and_consistent(self) -> None:
        self.start(workers=4)
        first = self.prepare_active("并发激活项目")
        pid = first["pid"]
        self.import_snapshot_ok(pid, label="第二基线")
        second = self.prepare_second_ready_evidence(pid)
        eid1, eid2 = first["evidenceRevisionId"], second["id"]
        self.assertNotEqual(eid1, eid2)
        results: list[int] = []
        result_lock = threading.Lock()
        barrier = threading.Barrier(12)

        def worker(index: int) -> None:
            eid = eid1 if index % 2 == 0 else eid2
            try:
                barrier.wait(timeout=5)
                status, _headers, _data, raw = self.json_request(
                    "POST", f"/api/projects/{pid}/evidence-revisions/{eid}/activate", {"actor": f"w{index}"}
                )
                with result_lock:
                    results.append(status)
                self.assertIn(status, (200,), raw[:200])
            except Exception as exc:  # noqa: BLE001 - collect for main thread assertion
                with result_lock:
                    results.append(-1)
                self._worker_errors.append(repr(exc))

        self._worker_errors: list[str] = []
        threads = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)
        self.assertEqual(self._worker_errors, [])
        self.assertEqual(results, [200] * 12)
        detail = self.detail(pid)
        active = detail["active"]
        self.assertIsNotNone(active)
        self.assertIn(active["evidenceRevisionId"], (eid1, eid2))
        active_rows = [e for e in detail["evidenceRevisions"] if e["isActive"]]
        self.assertEqual(len(active_rows), 1)
        self.assertEqual(active_rows[0]["id"], active["evidenceRevisionId"])
        self.assertEqual(active["requirementSnapshotId"], active_rows[0]["requirementSnapshotId"])
        snaps = detail["requirementSnapshots"]
        snap_status = {s["id"]: s["status"] for s in snaps}
        self.assertEqual(sum(1 for s in snaps if s["status"] == "active"), 1, snap_status)
        self.assertEqual(snap_status[active["requirementSnapshotId"]], "active")
        for s in snaps:
            if s["id"] != active["requirementSnapshotId"]:
                self.assertEqual(s["status"], "superseded", snap_status)
        # Every actual pointer change wrote exactly one audit row; no partial/failed writes.
        # Audit is newest-first; replaying it oldest-first must alternate targets (a repeat
        # activation of the already-active target is an idempotent no-op without audit).
        activated = [a for a in reversed(detail["audit"]) if a["action"] == "evidence_activated"]
        self.assertGreaterEqual(len(activated), 1)
        targets = [a["detail"]["evidenceRevisionId"] for a in activated]
        for left, right in zip(targets, targets[1:]):
            self.assertNotEqual(left, right, targets)
        self.assertEqual(targets[-1], active["evidenceRevisionId"])
        self.assertNotIn("INTERNAL_ERROR", json.dumps(detail))
        # The final active evidence must serve a coherent model.
        status, _headers, model, raw = self.json_request(
            "GET", f"/api/projects/{pid}/evidence-revisions/{active['evidenceRevisionId']}/model?kind=extended"
        )
        self.assertEqual(status, 200, raw[:200])
        self.assertEqual(model["schemaVersion"], "traceweave/v1")

    def test_same_project_jobs_are_serialised_even_with_two_workers(self) -> None:
        pipeline = _OverlapPipeline()
        self.start(fake=pipeline, workers=2)
        pid = self.create_project()["id"]
        self.import_source_ok(pid, make_zip(CMAKE_SOURCE))
        self.import_snapshot_ok(pid)
        build_jobs: list[dict] = []
        for _ in range(2):
            status, _headers, data, raw = self.json_request("POST", f"/api/projects/{pid}/evidence-builds", {})
            self.assertEqual(status, 202, raw[:200])
            build_jobs.append(data)
        for payload in build_jobs:
            job = self.wait_job(payload["job"]["id"], timeout=15)
            self.assertEqual(job["status"], "succeeded", job)
        # The per-project lock covers the whole job (including the blocking pipeline
        # call): two workers never execute work for the same project at once.
        self.assertEqual(pipeline.max_active, 1)
        detail = self.detail(pid)
        self.assertEqual(len([e for e in detail["evidenceRevisions"] if e["status"] == "ready"]), 2)

    def test_failed_build_is_isolated_and_retry_works(self) -> None:
        self.start()
        ctx = self.prepare_active("失败隔离")
        pid, original = ctx["pid"], ctx["evidenceRevisionId"]
        self.fake.build_error = RuntimeError("secret-token " + str(self.root / "private"))
        status, _headers, data, raw = self.json_request("POST", f"/api/projects/{pid}/evidence-builds", {})
        self.assertEqual(status, 202, raw[:300])
        job = self.wait_job(data["job"]["id"])
        self.assertEqual(job["status"], "failed")
        self.assertNotIn("secret-token", job["error"])
        self.assertNotIn(str(self.root), job["error"])
        detail = self.detail(pid)
        self.assertEqual(detail["active"]["evidenceRevisionId"], original)
        failed = [e for e in detail["evidenceRevisions"] if e["id"] == data["evidenceRevision"]["id"]][0]
        self.assertEqual(failed["status"], "failed")
        self.assertIsNone(failed["summary"])
        self.assertEqual([a["action"] for a in detail["audit"]].count("evidence_build_failed"), 1)
        self.assertNotIn("secret-token", json.dumps(detail, ensure_ascii=False))
        # After clearing the fault a fresh build succeeds and does not auto-activate.
        self.fake.build_error = None
        status, _headers, data2, _raw = self.json_request("POST", f"/api/projects/{pid}/evidence-builds", {})
        self.assertEqual(status, 202)
        job2 = self.wait_job(data2["job"]["id"])
        self.assertEqual(job2["status"], "succeeded", job2)
        self.assertEqual(self.detail(pid)["active"]["evidenceRevisionId"], original)

    def test_restart_marks_inflight_jobs_failed_without_requeue(self) -> None:
        """@verifies TW-LLR-116
        @verifies TW-LLR-122
        """

        self.start(start_workers=False)
        pid = self.create_project("重启中断")["id"]
        status, _headers, data, raw = self.upload_archive(pid, make_zip(CMAKE_SOURCE))
        self.assertEqual(status, 202, raw[:200])
        jid = data["job"]["id"]
        self.assertEqual(data["job"]["status"], "queued")
        self.stop()
        # New service object on the same data dir: recover interrupted work once.
        self.start(start_workers=False)
        detail = self.detail(pid)
        job = [j for j in detail["jobs"] if j["id"] == jid][0]
        self.assertEqual(job["status"], "failed")
        self.assertEqual(job["resultId"], data["sourceRevision"]["id"])
        self.assertEqual(len(detail["jobs"]), 1)
        self.assertIn("重启", job["error"])
        src = detail["sourceRevisions"][0]
        self.assertEqual(src["status"], "failed")
        self.assertIn("重启", src["error"])
        actions = [a["action"] for a in detail["audit"]]
        self.assertIn("job_interrupted", actions)
        self.assertEqual(actions.count("job_interrupted"), 1)
        # No automatic retry: a second restart must not add another interruption.
        self.stop()
        self.start(start_workers=False)
        actions_after = [a["action"] for a in self.detail(pid)["audit"]]
        self.assertEqual(actions_after.count("job_interrupted"), 1)

    def test_audit_log_cannot_be_modified_through_db_or_api(self) -> None:
        """@verifies TW-LLR-116"""

        self.start()
        ctx = self.prepare_active("审计不可改")
        pid = ctx["pid"]
        before = self.detail(pid)["audit"]
        self.assertGreaterEqual(len(before), 4)
        with self.assertRaises(sqlite3.DatabaseError):
            self.service.storage.execute("UPDATE audit_log SET actor='mallory' WHERE project_id=?", (pid,))
        with self.assertRaises(sqlite3.DatabaseError):
            self.service.storage.execute("DELETE FROM audit_log WHERE project_id=?", (pid,))
        with self.assertRaises(sqlite3.DatabaseError):
            self.service.storage.execute("UPDATE audit_log SET detail_json='{}' WHERE project_id=?", (pid,))
        for method in ("PUT", "PATCH", "DELETE"):
            status, _headers, _raw = self.request(method, f"/api/projects/{pid}/audit", {})
            self.assertEqual(status, 405, method)
        # POST to the audit collection is simply unknown (no write route exists).
        status, _headers, _raw = self.request("POST", f"/api/projects/{pid}/audit", {"actor": "mallory"})
        self.assertEqual(status, 404)
        status, _headers, raw = self.request("GET", f"/api/projects/{pid}/audit")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["audit"], before)
        # audit detail never contains SQLite row/file internals or a traceback.
        text = json.dumps(before, ensure_ascii=False)
        for needle in ("Traceback", str(self.root), "platform.sqlite3", "/Users/"):
            self.assertNotIn(needle, text)

    def test_default_data_permissions_are_private(self) -> None:
        old_umask = None
        try:
            # Simulate a typical developer shell with the permissive default umask.
            old_umask = os.umask(0o022)
            self.start()
            ctx = self.prepare_active("权限测试")
            pid = ctx["pid"]
            data_dir = self.root / "data"
            self.assertEqual(stat.S_IMODE(data_dir.stat().st_mode) & 0o077, 0, oct(data_dir.stat().st_mode))
            for path in (data_dir / "tmp", data_dir / "blobs", data_dir / "blobs" / "archives", data_dir / "projects"):
                self.assertEqual(stat.S_IMODE(path.stat().st_mode) & 0o077, 0, (path, oct(path.stat().st_mode)))
            db = data_dir / "platform.sqlite3"
            self.assertEqual(stat.S_IMODE(db.stat().st_mode) & 0o077, 0, oct(db.stat().st_mode))
            for suffix in ("-wal", "-shm"):
                wal = data_dir / ("platform.sqlite3" + suffix)
                if wal.exists():
                    self.assertEqual(stat.S_IMODE(wal.stat().st_mode) & 0o077, 0, oct(wal.stat().st_mode))
            # Every sensitive artifact has the private data dir as an ancestor; a
            # local user without read/execute on data_dir cannot traverse to it.
            self.assertTrue(any(data_dir.rglob("trace-model.json")))
            self.assertTrue(any(data_dir.rglob("snapshot")))
        finally:
            if old_umask is not None:
                os.umask(old_umask)

    def test_private_paths_are_explicitly_chmodded_independent_of_umask(self) -> None:
        """@verifies TW-LLR-113"""

        with mock.patch("os.chmod", wraps=os.chmod) as chmod_spy:
            self.start(start_workers=False)
        recorded: dict[str, int] = {}
        for call in chmod_spy.call_args_list:
            mode = call.args[1] if len(call.args) > 1 else call.kwargs.get("mode")
            recorded[os.path.abspath(os.fspath(call.args[0]))] = mode
        data = os.path.abspath(self.data_dir)
        expected = {
            data: 0o700,
            os.path.join(data, "projects"): 0o700,
            os.path.join(data, "blobs"): 0o700,
            os.path.join(data, "blobs", "archives"): 0o700,
            os.path.join(data, "tmp"): 0o700,
            os.path.join(data, "platform.sqlite3"): 0o600,
        }
        for path, mode in expected.items():
            self.assertEqual(recorded.get(path), mode, f"{path}: {recorded.get(path)!r}")
        for suffix in ("-wal", "-shm"):
            sidecar = os.path.join(data, "platform.sqlite3" + suffix)
            if os.path.exists(sidecar):
                self.assertEqual(recorded.get(sidecar), 0o600, sidecar)

    def test_ids_are_random_hex_and_artifact_hashes_bind_content(self) -> None:
        self.start()
        ids = {self.create_project(f"随机-{i}")["id"] for i in range(20)}
        self.assertEqual(len(ids), 20)
        for pid in ids:
            self.assertRegex(pid, r"^prj_[0-9a-f]{16}$")
        # A fresh project/active workflow exposes all prefixed IDs in the same shape.
        ctx = self.prepare_active("哈希绑定")
        pid = ctx["pid"]
        self.assertRegex(ctx["sourceRevisionId"], r"^src_[0-9a-f]{16}$")
        self.assertRegex(ctx["requirementSnapshotId"], r"^req_[0-9a-f]{16}$")
        self.assertRegex(ctx["evidenceRevisionId"], r"^ev_[0-9a-f]{16}$")
        detail = self.detail(pid)
        for job in detail["jobs"]:
            self.assertRegex(job["id"], r"^job_[0-9a-f]{16}$")
        for entry in detail["audit"]:
            self.assertRegex(entry["id"], r"^aud_[0-9a-f]{16}$")
        # Uploaded archive hash is the SHA-256 of the exact submitted bytes
        # returned by prepare_active, not of a fresh zip regenerated later.
        archive_raw = ctx["archiveRaw"]
        digest = sha256_bytes(archive_raw)
        self.assertEqual(detail["sourceRevisions"][0]["sha256"], digest)
        blob = self.root / "data" / "blobs" / "archives" / f"{digest}.bin"
        self.assertTrue(blob.is_file())
        self.assertEqual(blob.read_bytes(), archive_raw)
        # Requirement snapshot stores exactly the submitted UTF-8 bytes and reports their hash.
        snap = detail["requirementSnapshots"][0]
        for f in snap["files"]:
            self.assertEqual(len(f["sha256"]), 64)
        # Tampering with a ready evidence artifact prevents activation (fail closed).
        self.import_snapshot_ok(pid, label="待篡改")
        second = self.prepare_second_ready_evidence(pid)
        artifact = self.root / "data" / "projects" / pid / "evidence-revisions" / second["id"] / "trace-model.json"
        artifact.write_bytes(b"{broken")
        status, _headers, data, raw = self.json_request(
            "POST", f"/api/projects/{pid}/evidence-revisions/{second['id']}/activate", {}
        )
        self.assertEqual(status, 409, raw[:300])
        self.assertEqual(self.detail(pid)["active"]["evidenceRevisionId"], ctx["evidenceRevisionId"])

if __name__ == "__main__":
    unittest.main()
