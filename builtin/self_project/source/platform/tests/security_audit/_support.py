"""Shared harness for the independent security audit probes.

Every test starts a real TraceWeave ``ThreadingHTTPServer`` on an ephemeral
loopback port against a fresh temporary data directory.  The ingestion layer is
the deterministic ``FakePipeline`` from ``platform/tests/fakes.py`` except
where a test explicitly probes a real file/archive primitive.  No test touches
the workstation's project data or the source tree.
"""

from __future__ import annotations

import base64
import http.client
import json
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Optional

from tests.fakes import FakePipeline, requirement_payload

from traceweave_platform.config import Limits, PlatformConfig
from traceweave_platform.server import create_server
from traceweave_platform.service import PlatformService

PLATFORM_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = PLATFORM_DIR.parent
REAL_CONSOLE = PLATFORM_DIR / "console"
_MISSING = object()


class AuditCase(unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="tw-security-audit-")
        self.root = Path(self._tmp.name).resolve()
        self.data_dir = self.root / "data"
        self.studio_dir = self.root / "studio-dist"
        self._make_studio_dist()
        self.service: Optional[PlatformService] = None
        self.httpd: Any = None
        self.thread: Optional[threading.Thread] = None
        self.port = 0
        self.fake = FakePipeline()

    def tearDown(self) -> None:
        self.stop()
        self._tmp.cleanup()

    def _make_studio_dist(self) -> None:
        (self.studio_dir / "onboarding").mkdir(parents=True, exist_ok=True)
        (self.studio_dir / "index.html").write_text(
            '<!doctype html><html><body><div id="root">STUDIO</div>'
            "<script>window.__inline = true;</script></body></html>",
            encoding="utf-8",
        )
        for name in ("trace-model.json", "trace-model.extended.json", "hierarchy-model.json", "hierarchy-demo.json"):
            (self.studio_dir / name).write_text('{"embedded":"should-not-be-served"}', encoding="utf-8")
        (self.studio_dir / "onboarding" / "note.txt").write_text("static asset\n", encoding="utf-8")
        (self.studio_dir / "app.js").write_text("console.log('studio');\n", encoding="utf-8")

    # -- lifecycle ---------------------------------------------------------

    def start(
        self,
        *,
        start_workers: bool = True,
        limits: Optional[Limits] = None,
        allow_roots: tuple[Path, ...] = (),
        fake: Any = _MISSING,
        workers: int = 2,
        console_dir: Optional[Path] = None,
        studio_dist: Optional[Path] = None,
        data_dir: Optional[Path] = None,
    ) -> PlatformService:
        self.stop()
        if fake is not _MISSING:
            self.fake = fake
        config = PlatformConfig(
            data_dir=data_dir if data_dir is not None else self.data_dir,
            studio_dist=studio_dist if studio_dist is not None else self.studio_dir,
            console_dir=console_dir if console_dir is not None else REAL_CONSOLE,
            allow_source_roots=tuple(allow_roots),
            workers=workers,
            limits=limits if limits is not None else Limits(),
        )
        self.service = PlatformService(config, pipeline=self.fake, start_workers=start_workers)
        self.httpd = create_server(self.service, "127.0.0.1", 0)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(
            target=self.httpd.serve_forever,
            kwargs={"poll_interval": 0.01},
            daemon=True,
            name="security-audit-http",
        )
        self.thread.start()
        return self.service

    def stop(self) -> None:
        if self.httpd is not None:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            finally:
                self.httpd = None
        if self.thread is not None:
            self.thread.join(timeout=5)
            self.thread = None
        if self.service is not None:
            try:
                self.service.close()
            finally:
                self.service = None

    # -- HTTP helpers ------------------------------------------------------

    def request(
        self,
        method: str,
        path: str,
        body: Any = _MISSING,
        *,
        raw_body: Optional[bytes] = None,
        headers: Optional[dict[str, str]] = None,
        timeout: float = 15.0,
    ) -> tuple[int, dict[str, str], bytes]:
        hdrs = dict(headers or {})
        data: Optional[bytes] = None
        if raw_body is not None:
            data = raw_body
            if not any(k.lower() == "content-type" for k in hdrs):
                hdrs["Content-Type"] = "application/json"
        elif body is not _MISSING:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            if not any(k.lower() == "content-type" for k in hdrs):
                hdrs["Content-Type"] = "application/json"
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.request(method, path, body=data, headers=hdrs)
            resp = conn.getresponse()
            raw = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, resp_headers, raw
        finally:
            conn.close()

    def json_request(self, method: str, path: str, body: Any = _MISSING, **kwargs: Any) -> tuple[int, dict[str, str], Any, bytes]:
        status, headers, raw = self.request(method, path, body, **kwargs)
        try:
            decoded = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            decoded = None
        return status, headers, decoded, raw

    def raw_http(self, payload: bytes, *, timeout: float = 1.5) -> bytes:
        """Send bytes on a raw socket and collect everything until close/timeout."""

        with socket.create_connection(("127.0.0.1", self.port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(payload)
            out = bytearray()
            try:
                while True:
                    chunk = sock.recv(65536)
                    if not chunk:
                        break
                    out.extend(chunk)
            except (socket.timeout, TimeoutError, ConnectionResetError):
                pass
            return bytes(out)

    # -- domain helpers ----------------------------------------------------

    def create_project(self, name: str = "审计项目", **extra: Any) -> dict[str, Any]:
        body = {"name": name}
        body.update(extra)
        status, _headers, data, raw = self.json_request("POST", "/api/projects", body)
        self.assertEqual(status, 201, raw[:400])
        return data["project"]

    def detail(self, pid: str) -> dict[str, Any]:
        status, _headers, data, raw = self.json_request("GET", f"/api/projects/{pid}")
        self.assertEqual(status, 200, raw[:400])
        return data

    def wait_job(self, jid: str, timeout: float = 10.0) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        last: Any = None
        while time.monotonic() < deadline:
            status, _headers, data, raw = self.json_request("GET", f"/api/jobs/{jid}")
            self.assertEqual(status, 200, raw[:300])
            last = data
            if last["status"] in ("succeeded", "failed"):
                return last
            time.sleep(0.01)
        self.fail(f"job {jid} did not finish: {last}")
        raise AssertionError

    def upload_archive(self, pid: str, raw: bytes, filename: str = "repo.zip", **extra: Any) -> tuple[int, dict[str, str], Any, bytes]:
        body: dict[str, Any] = {
            "archiveBase64": base64.b64encode(raw).decode("ascii"),
            "archiveFilename": filename,
        }
        body.update(extra)
        return self.json_request("POST", f"/api/projects/{pid}/source-imports", body)

    def import_source_ok(self, pid: str, raw: bytes, filename: str = "repo.zip", **extra: Any) -> dict[str, Any]:
        status, _headers, data, resp_raw = self.upload_archive(pid, raw, filename, **extra)
        self.assertEqual(status, 202, resp_raw[:400])
        job = self.wait_job(data["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        return data

    def import_snapshot_ok(self, pid: str, **kwargs: Any) -> dict[str, Any]:
        status, _headers, data, raw = self.json_request("POST", f"/api/projects/{pid}/requirement-snapshots", requirement_payload(**kwargs))
        self.assertEqual(status, 201, raw[:500])
        return data["requirementSnapshot"]

    def prepare_active(self, name: str = "已激活项目", **snapshot_kwargs: Any) -> dict[str, Any]:
        from tests.fakes import CMAKE_SOURCE, make_zip

        project = self.create_project(name)
        pid = project["id"]
        archive_raw = make_zip(CMAKE_SOURCE)
        source = self.import_source_ok(pid, archive_raw)
        snap = self.import_snapshot_ok(pid, **snapshot_kwargs)
        status, _headers, build, raw = self.json_request("POST", f"/api/projects/{pid}/evidence-builds", {})
        self.assertEqual(status, 202, raw[:400])
        job = self.wait_job(build["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        eid = build["evidenceRevision"]["id"]
        status, _headers, activated, raw = self.json_request(
            "POST", f"/api/projects/{pid}/evidence-revisions/{eid}/activate", {"actor": "audit"}
        )
        self.assertEqual(status, 200, raw[:400])
        return {
            "pid": pid,
            "sourceRevisionId": source["sourceRevision"]["id"],
            "requirementSnapshotId": snap["id"],
            "evidenceRevisionId": eid,
            "detail": activated["project"],
            # make_zip() uses the current zip timestamp; return the exact bytes
            # uploaded so callers can assert the bound content hash without
            # regenerating a different archive after a clock tick.
            "archiveRaw": archive_raw,
        }

    def prepare_second_ready_evidence(self, pid: str) -> dict[str, Any]:
        """Build (but do not activate) a second ready evidence revision for pid."""

        status, _headers, build, raw = self.json_request("POST", f"/api/projects/{pid}/evidence-builds", {})
        self.assertEqual(status, 202, raw[:400])
        job = self.wait_job(build["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        eid = build["evidenceRevision"]["id"]
        status, _headers, data, raw = self.json_request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}")
        self.assertEqual(status, 200, raw[:400])
        return data["evidenceRevision"]
