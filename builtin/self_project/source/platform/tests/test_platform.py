"""End-to-end API/state-machine tests for the TraceWeave Platform backend.

Run from the repository (or worktree) root:

    PYTHONPATH=platform python3 -m unittest discover -s platform/tests -t . -v

The tests use only the standard library, a temporary data directory and a real
ThreadingHTTPServer on an ephemeral loopback port.  The ingestion pipeline is
replaced by ``FakePipeline``; the real pipeline is covered by platform-ingest's
own tests.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
import stat
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Optional

try:  # `-t platform` discovery (imports as tests.test_platform)
    from .fakes import (
        CMAKE_SOURCE,
        ROLES,
        FakePipeline,
        make_tar_gz,
        make_zip,
        requirement_contents,
        requirement_payload,
    )
except ImportError:  # `-s platform/tests` discovery (imports as test_platform)
    from fakes import (  # type: ignore[no-redef]
        CMAKE_SOURCE,
        ROLES,
        FakePipeline,
        make_tar_gz,
        make_zip,
        requirement_contents,
        requirement_payload,
    )
from traceweave_platform.config import Limits, PlatformConfig
from traceweave_platform.errors import IngestionError
from traceweave_platform.server import create_server
from traceweave_platform.service import PlatformService

_MISSING = object()


class Response:
    def __init__(self, status: int, headers: Any, raw: bytes) -> None:
        self.status = status
        self.headers = headers
        self.raw = raw

    def json(self) -> Any:
        return json.loads(self.raw.decode("utf-8"))

    @property
    def text(self) -> str:
        return self.raw.decode("utf-8", "replace")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


class PlatformCase(unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="tw-plat-test-")
        self.root = Path(self._tmp.name)
        self.data_dir = self.root / "data"
        self.console_dir = self.root / "console"
        self.studio_dir = self.root / "studio-dist"
        self.limits = Limits()
        self.allow_roots: list[Path] = []
        self.fake = FakePipeline()
        self.service: Optional[PlatformService] = None
        self.httpd = None
        self.thread: Optional[threading.Thread] = None
        self.base = ""
        self._write_assets()

    def tearDown(self) -> None:
        self.stop()
        self._tmp.cleanup()

    # -- environment -------------------------------------------------------

    def _write_assets(self) -> None:
        self.console_dir.mkdir(parents=True, exist_ok=True)
        (self.console_dir / "index.html").write_text(
            '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><link rel="stylesheet" href="/styles.css"></head>'
            '<body><div id="app">CONSOLE_PLACEHOLDER</div><script src="/app.js"></script></body></html>',
            encoding="utf-8",
        )
        (self.console_dir / "styles.css").write_text("body{color:#fff}\n", encoding="utf-8")
        (self.console_dir / "app.js").write_text('console.log("CONSOLE_APP");\n', encoding="utf-8")
        (self.studio_dir / "onboarding").mkdir(parents=True, exist_ok=True)
        (self.studio_dir / "index.html").write_text(
            '<!doctype html><html><body><div id="root">STUDIO_PLACEHOLDER</div>'
            "<script>window.__studio_inline=true;</script></body></html>",
            encoding="utf-8",
        )
        (self.studio_dir / "trace-model.json").write_text('{"embedded":"studio-demo-base"}', encoding="utf-8")
        (self.studio_dir / "trace-model.extended.json").write_text('{"embedded":"studio-demo-ext"}', encoding="utf-8")
        (self.studio_dir / "hierarchy-model.json").write_text('{"embedded":"studio-demo-hierarchy"}', encoding="utf-8")
        (self.studio_dir / "hierarchy-demo.json").write_text('{"embedded":"studio-demo-hierarchy-demo"}', encoding="utf-8")
        (self.studio_dir / "onboarding" / "a.txt").write_text("onboarding-asset\n", encoding="utf-8", newline="\n")

    def start(
        self,
        *,
        start_workers: bool = True,
        limits: Optional[Limits] = None,
        allow_roots: Optional[list[Path]] = None,
        console_dir: Any = _MISSING,
        studio_dist: Any = _MISSING,
        fake: Any = _MISSING,
        workers: int = 2,
    ) -> PlatformService:
        self.stop()
        if limits is not None:
            self.limits = limits
        if allow_roots is not None:
            self.allow_roots = list(allow_roots)
        if fake is not _MISSING:
            self.fake = fake
        config = PlatformConfig(
            data_dir=self.data_dir,
            studio_dist=self.studio_dir if studio_dist is _MISSING else studio_dist,
            console_dir=self.console_dir if console_dir is _MISSING else console_dir,
            allow_source_roots=tuple(self.allow_roots),
            workers=workers,
            limits=self.limits,
        )
        self.service = PlatformService(config, pipeline=self.fake, start_workers=start_workers)
        self.httpd = create_server(self.service, "127.0.0.1", 0)
        self.port = self.httpd.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True, name="test-http"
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
            self.service.close()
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
        follow_redirects: bool = True,
        timeout: float = 20.0,
    ) -> Response:
        hdrs = dict(headers or {})
        data: Optional[bytes] = None
        if raw_body is not None:
            data = raw_body
            if not any(key.lower() == "content-type" for key in hdrs):
                hdrs["Content-Type"] = "application/json"
        elif body is not _MISSING:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            if not any(key.lower() == "content-type" for key in hdrs):
                hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=hdrs, method=method)
        opener = urllib.request.build_opener() if follow_redirects else urllib.request.build_opener(_NoRedirect)
        try:
            with opener.open(req, timeout=timeout) as resp:
                return Response(resp.status, resp.headers, resp.read())
        except urllib.error.HTTPError as exc:
            return Response(exc.code, exc.headers, exc.read())

    def assert_error(self, resp: Response, status: int, code: Optional[str] = None) -> dict[str, Any]:
        self.assertEqual(resp.status, status, f"unexpected status; body={resp.text[:500]}")
        payload = resp.json()
        self.assertIsInstance(payload, dict)
        self.assertIn("error", payload)
        err = payload["error"]
        self.assertIsInstance(err.get("code"), str)
        self.assertIsInstance(err.get("message"), str)
        self.assertTrue(err["message"])
        if code is not None:
            self.assertEqual(err["code"], code)
        return err

    # -- domain helpers ----------------------------------------------------

    def create_project(self, name: str = "测试项目", **extra: Any) -> dict[str, Any]:
        body: dict[str, Any] = {"name": name}
        body.update(extra)
        resp = self.request("POST", "/api/projects", body)
        self.assertEqual(resp.status, 201, resp.text[:500])
        return resp.json()["project"]

    def detail(self, pid: str) -> dict[str, Any]:
        resp = self.request("GET", f"/api/projects/{pid}")
        self.assertEqual(resp.status, 200, resp.text[:500])
        return resp.json()

    def wait_job(self, jid: str, timeout: float = 15.0) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        last: Any = None
        while time.monotonic() < deadline:
            resp = self.request("GET", f"/api/jobs/{jid}")
            self.assertEqual(resp.status, 200, resp.text[:300])
            last = resp.json()
            if last["status"] in ("succeeded", "failed"):
                return last
            time.sleep(0.02)
        self.fail(f"job {jid} did not finish: {last}")
        raise AssertionError

    def upload_archive(
        self,
        pid: str,
        raw: Optional[bytes] = None,
        filename: str = "repo.zip",
        **extra: Any,
    ) -> tuple[Response, bytes]:
        data = raw if raw is not None else make_zip(CMAKE_SOURCE)
        body: dict[str, Any] = {
            "archiveBase64": base64.b64encode(data).decode("ascii"),
            "archiveFilename": filename,
        }
        body.update(extra)
        return self.request("POST", f"/api/projects/{pid}/source-imports", body), data

    def import_source_ok(self, pid: str, entries: Optional[dict[str, Any]] = None, *, preset: Any = _MISSING, display_name: Optional[str] = None) -> dict[str, Any]:
        extra: dict[str, Any] = {}
        if preset is not _MISSING:
            extra["preset"] = preset
        if display_name is not None:
            extra["displayName"] = display_name
        resp, _raw = self.upload_archive(pid, make_zip(entries if entries is not None else CMAKE_SOURCE), **extra)
        self.assertEqual(resp.status, 202, resp.text[:500])
        payload = resp.json()
        job = self.wait_job(payload["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        return payload

    def import_snapshot_ok(self, pid: str, **kwargs: Any) -> dict[str, Any]:
        resp = self.request("POST", f"/api/projects/{pid}/requirement-snapshots", requirement_payload(**kwargs))
        self.assertEqual(resp.status, 201, resp.text[:500])
        return resp.json()["requirementSnapshot"]

    def prepare_active(self, name: str = "旗舰项目", **snapshot_kwargs: Any) -> dict[str, Any]:
        project = self.create_project(name, description="端到端测试项目", idPattern=None)
        pid = project["id"]
        entries = dict(CMAKE_SOURCE)
        entries["src/helper.h"] = "#define HELPER 1\n"
        src = self.import_source_ok(pid, entries)
        snap = self.import_snapshot_ok(pid, **snapshot_kwargs)
        resp = self.request("POST", f"/api/projects/{pid}/evidence-builds", {})
        self.assertEqual(resp.status, 202, resp.text[:500])
        build = resp.json()
        job = self.wait_job(build["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        eid = build["evidenceRevision"]["id"]
        resp = self.request("POST", f"/api/projects/{pid}/evidence-revisions/{eid}/activate", {"actor": "tester"})
        self.assertEqual(resp.status, 200, resp.text[:500])
        return {
            "pid": pid,
            "sourceRevisionId": src["sourceRevision"]["id"],
            "requirementSnapshotId": snap["id"],
            "evidenceRevisionId": eid,
            "detail": resp.json()["project"],
        }


# ---------------------------------------------------------------------------
# Projects / health / audit
# ---------------------------------------------------------------------------


class ProjectApiTests(PlatformCase):
    def test_health_headers_and_unknown_routes(self) -> None:
        """@verifies TW-LLR-105
        @verifies TW-LLR-106
        @verifies TW-LLR-107
        """

        self.start()
        resp = self.request("GET", "/api/health")
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.json(), {"status": "ok", "service": "traceweave-platform", "version": "0.2.0-alpha"})
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
        self.assertIn("application/json", resp.headers.get("Content-Type", ""))
        self.assertIsNone(resp.headers.get("Access-Control-Allow-Origin"))
        self.assert_error(self.request("GET", "/api/nope"), 404, "NOT_FOUND")
        self.assert_error(self.request("GET", "/api/projects/prj_missing"), 404, "NOT_FOUND")
        self.assert_error(self.request("GET", "/api/jobs/job_missing"), 404, "NOT_FOUND")
        self.assert_error(self.request("POST", "/api/projects/prj_missing/evidence-builds", {}), 404, "NOT_FOUND")
        self.assert_error(self.request("GET", "/api/projects/prj_missing/evidence-revisions/ev_x/model"), 404, "NOT_FOUND")

    def test_create_list_detail_empty_project(self) -> None:
        """@verifies TW-LLR-005
        @verifies TW-LLR-006
        @verifies TW-LLR-117
        """

        self.start()
        resp = self.request(
            "POST", "/api/projects", {"name": "航空数据项目", "description": "说明文字", "idPattern": r"SSY-LLR-\d+"}
        )
        self.assertEqual(resp.status, 201, resp.text[:500])
        project = resp.json()["project"]
        self.assertTrue(project["id"].startswith("prj_"))
        self.assertEqual(project["name"], "航空数据项目")
        self.assertEqual(project["description"], "说明文字")
        self.assertEqual(project["idPattern"], r"SSY-LLR-\d+")
        self.assertTrue(project["createdAt"].endswith("Z"))
        self.assertTrue(project["updatedAt"].endswith("Z"))
        pid = project["id"]
        listed = self.request("GET", "/api/projects")
        self.assertEqual(listed.status, 200)
        projects = listed.json()["projects"]
        self.assertEqual(len(projects), 1)
        self.assertEqual(projects[0]["id"], pid)
        self.assertEqual(projects[0]["name"], "航空数据项目")
        self.assertEqual(projects[0]["description"], "说明文字")
        self.assertEqual(projects[0]["updatedAt"], project["updatedAt"])
        self.assertIsNone(projects[0]["activeSummary"])
        detail = self.detail(pid)
        self.assertEqual(detail["project"]["id"], pid)
        self.assertEqual(detail["project"]["idPattern"], r"SSY-LLR-\d+")
        for key in ("sourceRevisions", "requirementSnapshots", "evidenceRevisions", "jobs", "audit"):
            self.assertIsInstance(detail[key], list)
        self.assertEqual(detail["sourceRevisions"], [])
        self.assertEqual(detail["requirementSnapshots"], [])
        self.assertEqual(detail["evidenceRevisions"], [])
        self.assertEqual(detail["jobs"], [])
        self.assertIsNone(detail["active"])
        self.assertEqual(len(detail["audit"]), 1)
        entry = detail["audit"][0]
        self.assertEqual(entry["action"], "create_project")
        self.assertEqual(entry["actor"], "local-user")
        self.assertIsInstance(entry["detail"], dict)
        self.assertTrue(entry["id"].startswith("aud_"))
        self.assertTrue(entry["ts"].endswith("Z"))
        # No artifacts or revisions exist for an empty project.
        resp = self.request("POST", f"/api/projects/{pid}/evidence-builds", {})
        self.assert_error(resp, 409, "CONFLICT")

    def test_create_project_validation_and_duplicate_names(self) -> None:
        """@verifies TW-LLR-005
        @verifies TW-LLR-116
        """

        self.start()
        self.assert_error(self.request("POST", "/api/projects", {}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", "/api/projects", {"name": "   "}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", "/api/projects", {"name": "a" * 121}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", "/api/projects", {"name": 12}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", "/api/projects", {"name": "x", "idPattern": "("}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", "/api/projects", {"name": "x", "description": 5}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", "/api/projects", []), 400, "VALIDATION_ERROR")
        self.assertEqual(self.request("GET", "/api/projects").json()["projects"], [])
        first = self.create_project("Alpha")
        self.assertIsNone(first["idPattern"])
        self.assertEqual(first["description"], "")
        # Duplicate names are rejected (case-insensitive, surrounding whitespace ignored).
        self.assert_error(self.request("POST", "/api/projects", {"name": "Alpha"}), 409, "CONFLICT")
        self.assert_error(self.request("POST", "/api/projects", {"name": "  alpha "}), 409, "CONFLICT")
        second = self.create_project("Beta", actor="alice")
        self.assertNotEqual(first["id"], second["id"])
        audit = self.request("GET", f"/api/projects/{second['id']}/audit").json()["audit"]
        self.assertEqual(audit[0]["actor"], "alice")
        # 120 characters is accepted.
        self.create_project("名" * 120)
        self.assert_error(self.request("POST", "/api/projects", {"name": "x", "actor": "bad\nactor"}), 400, "VALIDATION_ERROR")

    def test_list_ordering_and_project_isolation(self) -> None:
        """@verifies TW-LLR-005
        @verifies TW-LLR-006
        @verifies TW-LLR-010
        @verifies TW-LLR-011
        """

        self.start()
        p1 = self.create_project("项目一")
        time.sleep(0.02)
        p2 = self.create_project("项目二")
        names = [p["name"] for p in self.request("GET", "/api/projects").json()["projects"]]
        self.assertEqual(names, ["项目二", "项目一"])
        time.sleep(0.02)
        self.import_snapshot_ok(p1["id"])
        listed = self.request("GET", "/api/projects").json()["projects"]
        self.assertEqual(listed[0]["id"], p1["id"])
        d1 = self.detail(p1["id"])
        d2 = self.detail(p2["id"])
        self.assertEqual(len(d1["requirementSnapshots"]), 1)
        self.assertEqual(d2["requirementSnapshots"], [])
        self.assertEqual(d2["jobs"], [])
        # A revision id from p1 is invisible (404) through p2.
        sid = d1["requirementSnapshots"][0]["id"]
        self.assert_error(self.request("POST", f"/api/projects/{p2['id']}/requirement-snapshots/{sid}/activate", {}), 404, "NOT_FOUND")

    def test_unicode_json_is_utf8_and_audit_is_append_only(self) -> None:
        """@verifies TW-LLR-116
        @verifies TW-LLR-117
        """

        self.start()
        project = self.create_project("航电-CPU⚙️ 项目", description="中文说明“引号”")
        pid = project["id"]
        resp = self.request("GET", f"/api/projects/{pid}")
        self.assertIn("航电-CPU⚙️".encode("utf-8"), resp.raw)
        self.assertNotIn(b"\\u822a", resp.raw)
        self.assertEqual(resp.json()["project"]["name"], "航电-CPU⚙️ 项目")
        self.import_snapshot_ok(pid)
        audit = self.request("GET", f"/api/projects/{pid}/audit").json()["audit"]
        actions = [entry["action"] for entry in audit]
        self.assertEqual(actions[0], "snapshot_imported")
        self.assertEqual(actions[-1], "create_project")
        self.assertEqual(audit[0]["actor"], "local-user")
        self.assertIsInstance(audit[0]["detail"], dict)
        self.assertEqual(audit[0]["detail"]["counts"], {"top": 2, "high": 2, "low": 2, "links": 2})
        limited = self.request("GET", f"/api/projects/{pid}/audit?limit=1").json()["audit"]
        self.assertEqual(len(limited), 1)
        self.assert_error(self.request("GET", f"/api/projects/{pid}/audit?limit=abc"), 400, "VALIDATION_ERROR")
        # The audit table is append-only at the database level.
        with self.assertRaises(sqlite3.DatabaseError):
            self.service.storage.execute("UPDATE audit_log SET actor='mallory' WHERE project_id=?", (pid,))
        with self.assertRaises(sqlite3.DatabaseError):
            self.service.storage.execute("DELETE FROM audit_log WHERE project_id=?", (pid,))
        audit_after = self.request("GET", f"/api/projects/{pid}/audit").json()["audit"]
        self.assertEqual(len(audit_after), len(audit))
        self.assertEqual(audit_after[-1]["actor"], "local-user")


# ---------------------------------------------------------------------------
# Source imports / archive safety
# ---------------------------------------------------------------------------


class SourceImportTests(PlatformCase):
    def test_archive_upload_scan_flow_and_skip_rules(self) -> None:
        """@verifies TW-LLR-038
        @verifies TW-LLR-040
        @verifies TW-LLR-048
        @verifies TW-LLR-124
        """

        self.start()
        project = self.create_project()
        pid = project["id"]
        entries = dict(CMAKE_SOURCE)
        entries[".git/config"] = "[core]\n"
        entries["build/CMakeCache.txt"] = "CMAKE_CACHEFILE_DIR:INTERNAL=/tmp/x\n"
        entries["build/generated.c"] = "int generated;\n"
        entries["__pycache__/x.pyc"] = b"\x00\x01"
        entries[".DS_Store"] = b"junk"
        raw = make_zip(entries)
        resp, _ = self.upload_archive(pid, raw)
        self.assertEqual(resp.status, 202, resp.text[:500])
        payload = resp.json()
        src = payload["sourceRevision"]
        job = payload["job"]
        self.assertTrue(src["id"].startswith("src_"))
        self.assertIn(src["status"], ("queued", "running", "ready"))
        self.assertEqual(src["displayName"], "repo.zip")
        self.assertEqual(src["filename"], "repo.zip")
        self.assertEqual(src["preset"], "auto")
        self.assertEqual(src["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(src["sizeBytes"], len(raw))
        self.assertIsNone(src["error"])
        self.assertIsNone(src["summary"])
        self.assertEqual(job["kind"], "source_scan")
        self.assertEqual(job["projectId"], pid)
        self.assertEqual(job["resultId"], src["id"])
        self.assertTrue(job["id"].startswith("job_"))
        done = self.wait_job(job["id"])
        self.assertEqual(done["status"], "succeeded", done)
        self.assertEqual(done["progress"], 100)
        self.assertIsNone(done["error"])
        self.assertTrue(done["startedAt"] and done["finishedAt"])
        detail = self.detail(pid)
        sr = detail["sourceRevisions"][0]
        self.assertEqual(sr["status"], "ready")
        self.assertEqual(sr["generator"], "Ninja")
        self.assertEqual(sr["cmakeVersion"], "3.28.3")
        self.assertEqual(sr["buildType"], "Debug")
        self.assertEqual(
            sr["summary"],
            {
                "targetsTotal": 2,
                "targetsIncluded": 2,
                "translationUnits": 1,
                "headers": 1,
                "generated": 0,
                "excluded": 0,
                "uniqueSourceFiles": 2,
            },
        )
        self.assertEqual(detail["jobs"][0]["status"], "succeeded")
        actions = [entry["action"] for entry in detail["audit"]]
        self.assertIn("source_import_started", actions)
        self.assertIn("source_scanned", actions)
        # The scanner saw a data-dir snapshot with skip rules applied.
        call = self.fake.scan_calls[0]
        self.assertEqual(call["preset"], None)
        snapshot_dir = call["sourceDir"]
        self.assertTrue(str(snapshot_dir).startswith(str(self.data_dir.resolve())))
        snapshot_files = sorted(p.relative_to(snapshot_dir).as_posix() for p in snapshot_dir.rglob("*") if p.is_file())
        self.assertEqual(snapshot_files, ["CMakeLists.txt", "src/main.c"])
        self.assertFalse((snapshot_dir / ".git").exists())
        self.assertFalse((snapshot_dir / "build").exists())
        # Content-addressed original archive exists under the data dir.
        blob = self.data_dir / "blobs" / "archives" / f"{sr['sha256']}.bin"
        self.assertTrue(blob.is_file())
        self.assertEqual(blob.read_bytes(), raw)
        scan_path = self.data_dir / "projects" / pid / "source-revisions" / sr["id"] / "scan.json"
        self.assertTrue(scan_path.is_file())
        self.assertEqual(json.loads(scan_path.read_text(encoding="utf-8"))["summary"]["targetsTotal"], 2)
        # Source detail endpoint (optional convenience).
        one = self.request("GET", f"/api/projects/{pid}/source-revisions/{sr['id']}")
        self.assertEqual(one.status, 200)
        self.assertEqual(one.json()["sourceRevision"]["id"], sr["id"])

    def test_tar_gz_and_explicit_preset_display_name(self) -> None:
        """@verifies TW-LLR-038"""

        self.start()
        pid = self.create_project()["id"]
        raw = make_tar_gz(CMAKE_SOURCE)
        resp, _ = self.upload_archive(pid, raw, filename="repo.tar.gz", preset="adm-core", displayName="版本 A 源码")
        self.assertEqual(resp.status, 202, resp.text[:400])
        payload = resp.json()
        self.assertEqual(payload["sourceRevision"]["preset"], "adm-core")
        self.assertEqual(payload["sourceRevision"]["displayName"], "版本 A 源码")
        self.assertEqual(payload["sourceRevision"]["filename"], "repo.tar.gz")
        job = self.wait_job(payload["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        self.assertEqual(self.fake.scan_calls[0]["preset"], "adm-core")
        self.assertEqual(self.detail(pid)["sourceRevisions"][0]["status"], "ready")

    def test_source_path_requires_whitelist_and_copies_snapshot(self) -> None:
        src = self.root / "real-source"
        (src / "src").mkdir(parents=True)
        for name, value in CMAKE_SOURCE.items():
            path = src / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value, encoding="utf-8")
        (src / ".git").mkdir()
        (src / ".git" / "config").write_text("secret", encoding="utf-8")
        self.start()
        pid = self.create_project()["id"]
        body = {"sourcePath": str(src)}
        err = self.assert_error(self.request("POST", f"/api/projects/{pid}/source-imports", body), 400, "VALIDATION_ERROR")
        self.assertEqual(err["details"]["reason"], "source_path_disabled")
        self.assertEqual(self.detail(pid)["sourceRevisions"], [])
        # Outside the configured root -> refused.
        allowed = self.root / "allowed"
        allowed.mkdir()
        self.start(allow_roots=[allowed])
        err = self.assert_error(self.request("POST", f"/api/projects/{pid}/source-imports", body), 400, "VALIDATION_ERROR")
        self.assertEqual(err["details"]["reason"], "outside_allowed_roots")
        # A symlink inside the allowed root that resolves outside is refused.
        link = allowed / "link-to-outside"
        link.symlink_to(src, target_is_directory=True)
        err = self.assert_error(self.request("POST", f"/api/projects/{pid}/source-imports", {"sourcePath": str(link)}), 400, "VALIDATION_ERROR")
        self.assertEqual(err["details"]["reason"], "outside_allowed_roots")
        # File and missing paths are refused.
        file_in_allowed = allowed / "file.txt"
        file_in_allowed.write_text("x", encoding="utf-8")
        self.assert_error(self.request("POST", f"/api/projects/{pid}/source-imports", {"sourcePath": str(file_in_allowed)}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", f"/api/projects/{pid}/source-imports", {"sourcePath": str(allowed / "missing")}), 400, "VALIDATION_ERROR")
        self.assertEqual(self.detail(pid)["sourceRevisions"], [])
        # With the parent root allowed the real directory is accepted.
        self.start(allow_roots=[self.root])
        resp = self.request("POST", f"/api/projects/{pid}/source-imports", {"sourcePath": str(src), "displayName": "本地源码", "actor": "ops"})
        self.assertEqual(resp.status, 202, resp.text[:500])
        payload = resp.json()
        sr = payload["sourceRevision"]
        self.assertEqual(sr["displayName"], "本地源码")
        self.assertEqual(sr["filename"], "real-source")
        self.assertEqual(sr["preset"], "auto")
        job = self.wait_job(payload["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        detail = self.detail(pid)
        sr = detail["sourceRevisions"][0]
        self.assertEqual(sr["status"], "ready")
        self.assertEqual(len(sr["sha256"]), 64)
        self.assertGreater(sr["sizeBytes"], 0)
        snapshot_dir = self.data_dir / "projects" / pid / "source-revisions" / sr["id"] / "snapshot"
        self.assertEqual((snapshot_dir / "CMakeLists.txt").read_text(encoding="utf-8"), CMAKE_SOURCE["CMakeLists.txt"])
        self.assertFalse((snapshot_dir / ".git").exists())
        self.assertIn("source_import_started", [entry["action"] for entry in detail["audit"]])
        actor_entry = [entry for entry in detail["audit"] if entry["action"] == "source_import_started"][0]
        self.assertEqual(actor_entry["actor"], "ops")

    def test_archive_request_validation(self) -> None:
        """@verifies TW-LLR-038"""

        self.start()
        pid = self.create_project()["id"]
        self.assert_error(self.request("POST", f"/api/projects/{pid}/source-imports", {}), 400, "VALIDATION_ERROR")
        raw = make_zip(CMAKE_SOURCE)
        both = {"archiveBase64": base64.b64encode(raw).decode(), "archiveFilename": "repo.zip", "sourcePath": str(self.root)}
        self.assert_error(self.request("POST", f"/api/projects/{pid}/source-imports", both), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", f"/api/projects/{pid}/source-imports", {"archiveBase64": "!!!notbase64", "archiveFilename": "repo.zip"}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", f"/api/projects/{pid}/source-imports", {"archiveBase64": "", "archiveFilename": "repo.zip"}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", f"/api/projects/{pid}/source-imports", {"archiveBase64": base64.b64encode(raw).decode(), "archiveFilename": "repo.exe"}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", f"/api/projects/{pid}/source-imports", {"archiveBase64": base64.b64encode(raw).decode()}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", f"/api/projects/{pid}/source-imports", {"archiveBase64": base64.b64encode(raw).decode(), "archiveFilename": "../evil.zip"}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", "/api/projects/prj_missing/source-imports", {"archiveBase64": base64.b64encode(raw).decode(), "archiveFilename": "repo.zip"}), 404, "NOT_FOUND")
        detail = self.detail(pid)
        self.assertEqual(detail["sourceRevisions"], [])
        self.assertEqual(detail["jobs"], [])

    def _upload_expect_failed(self, pid: str, raw: bytes, filename: str = "repo.zip") -> dict[str, Any]:
        resp, _ = self.upload_archive(pid, raw, filename=filename)
        self.assertEqual(resp.status, 202, resp.text[:500])
        payload = resp.json()
        job = self.wait_job(payload["job"]["id"])
        self.assertEqual(job["status"], "failed", job)
        self.assertTrue(job["error"])
        self.assertEqual(job["message"], "作业失败")
        detail = self.detail(pid)
        sr = [row for row in detail["sourceRevisions"] if row["id"] == payload["sourceRevision"]["id"]][0]
        self.assertEqual(sr["status"], "failed")
        self.assertEqual(sr["error"], job["error"])
        self.assertIsNone(sr["summary"])
        self.assertIsNone(detail["active"])
        self.assertIn("source_scan_failed", [entry["action"] for entry in detail["audit"]])
        snapshot_dir = self.data_dir / "projects" / pid / "source-revisions" / sr["id"] / "snapshot"
        self.assertFalse(snapshot_dir.exists(), "failed scan must not leave a snapshot behind")
        self.assertEqual(list((self.data_dir / "tmp").iterdir()), [])
        return job

    def test_failed_scan_from_pipeline_marks_revision_failed(self) -> None:
        """@verifies TW-LLR-012
        @verifies TW-LLR-048
        @verifies TW-LLR-049
        """

        self.start()
        pid = self.create_project()["id"]
        self.fake.scan_error = IngestionError("CMake 配置失败：找不到编译器", details={"exitCode": 1}, upstream_code="CONFIGURE_FAILED")
        job = self._upload_expect_failed(pid, make_zip(CMAKE_SOURCE))
        self.assertIn("CMake 配置失败", job["error"])
        self.assertEqual(job["progress"], 45)
        self.assertTrue(job["startedAt"] and job["finishedAt"])
        # A failed source cannot feed an evidence build.
        snap = self.import_snapshot_ok(pid)
        resp = self.request("POST", f"/api/projects/{pid}/evidence-builds", {})
        self.assert_error(resp, 409, "CONFLICT")
        self.assertEqual(self.detail(pid)["active"], None)

    def test_corrupt_archive_fails_in_background(self) -> None:
        """@verifies TW-LLR-039
        @verifies TW-LLR-112
        """

        self.start()
        pid = self.create_project()["id"]
        job = self._upload_expect_failed(pid, b"this is not a zip file")
        self.assertIn("ZIP", job["error"])
        self.fake.scan_error = None
        resp = self.request("POST", f"/api/projects/{pid}/source-imports", {"archiveBase64": base64.b64encode(make_zip({"src/main.c": "no cmake here"})).decode(), "archiveFilename": "repo.zip"})
        job = self.wait_job(resp.json()["job"]["id"])
        self.assertEqual(job["status"], "failed")
        self.assertIn("CMakeLists.txt", job["error"])

    def test_archive_traversal_absolute_and_symlink_rejected(self) -> None:
        """@verifies TW-LLR-039
        @verifies TW-LLR-112
        """

        self.start()
        pid = self.create_project()["id"]
        job = self._upload_expect_failed(pid, make_zip({"../evil.txt": "pwn", "CMakeLists.txt": CMAKE_SOURCE["CMakeLists.txt"]}))
        self.assertIn("路径穿越", job["error"])
        self.assertFalse((self.root / "evil.txt").exists())
        job = self._upload_expect_failed(pid, make_zip({"/abs-evil.txt": "pwn", "CMakeLists.txt": CMAKE_SOURCE["CMakeLists.txt"]}))
        self.assertIn("绝对路径", job["error"])
        self.assertFalse(Path("/abs-evil.txt").exists())
        job = self._upload_expect_failed(pid, make_zip({"a/../../evil2.txt": "pwn", "CMakeLists.txt": CMAKE_SOURCE["CMakeLists.txt"]}))
        self.assertIn("路径穿越", job["error"])
        # Symlink entry inside an otherwise valid zip.
        buffer = __import__("io").BytesIO()
        with zipfile.ZipFile(buffer, "w") as zf:
            zf.writestr("CMakeLists.txt", CMAKE_SOURCE["CMakeLists.txt"])
            info = zipfile.ZipInfo("link.txt")
            info.create_system = 3
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, "/etc/passwd")
        job = self._upload_expect_failed(pid, buffer.getvalue())
        self.assertIn("符号链接", job["error"])
        # Nothing escaped into the data dir root or the temp dir.
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.name.startswith("evil")), [])
        self.assertFalse((self.data_dir / "evil.txt").exists())
        self.assertEqual(sorted(p.name for p in (self.data_dir / "tmp").iterdir()), [])

    def test_archive_size_and_file_count_limits(self) -> None:
        """@verifies TW-LLR-039
        @verifies TW-LLR-050
        @verifies TW-LLR-112
        """

        self.start(limits=Limits(max_extracted_bytes=1024, max_archive_files=50))
        pid = self.create_project()["id"]
        entries = dict(CMAKE_SOURCE)
        entries["big.bin"] = "A" * 5000
        job = self._upload_expect_failed(pid, make_zip(entries))
        self.assertIn("上限", job["error"])
        entries2 = dict(CMAKE_SOURCE)
        entries2["extra.txt"] = "extra"
        self.start(limits=Limits(max_extracted_bytes=1024, max_archive_files=2))
        job = self._upload_expect_failed(pid, make_zip(entries2))
        self.assertIn("上限", job["error"])
        self.assertIn("成员数", job["error"])
        # The same service still works for a valid small archive afterwards.
        ok = self.import_source_ok(pid, CMAKE_SOURCE)
        self.assertEqual(self.detail(pid)["sourceRevisions"][0]["status"], "ready")
        self.assertTrue(ok["sourceRevision"]["id"])


# ---------------------------------------------------------------------------
# Requirement snapshots
# ---------------------------------------------------------------------------


class RequirementTests(PlatformCase):
    def test_import_valid_snapshot_counts_files_and_immutability(self) -> None:
        """@verifies TW-LLR-007
        @verifies TW-LLR-009
        """

        self.start()
        pid = self.create_project()["id"]
        before = self.detail(pid)["project"]["updatedAt"]
        time.sleep(0.01)
        body = requirement_payload(label="需求基线 A", baseline="BL-1.0", top=3, high=4, low=5, links=6)
        resp = self.request("POST", f"/api/projects/{pid}/requirement-snapshots", body)
        self.assertEqual(resp.status, 201, resp.text[:500])
        payload = resp.json()
        snap = payload["requirementSnapshot"]
        self.assertTrue(snap["id"].startswith("req_"))
        self.assertEqual(snap["label"], "需求基线 A")
        self.assertEqual(snap["baseline"], "BL-1.0")
        self.assertEqual(snap["status"], "staged")
        self.assertEqual(snap["counts"], {"top": 3, "high": 4, "low": 5, "links": 6})
        self.assertEqual([f["role"] for f in snap["files"]], list(ROLES))
        for role, entry in zip(ROLES, snap["files"]):
            content = body["files"][role]["content"].encode("utf-8")
            self.assertEqual(entry["filename"], body["files"][role]["filename"])
            self.assertEqual(entry["sha256"], hashlib.sha256(content).hexdigest())
            self.assertEqual(entry["bytes"], len(content))
            stored = self.data_dir / "projects" / pid / "requirement-snapshots" / snap["id"] / "files" / f"{role}.csv"
            self.assertEqual(stored.read_bytes(), content, "stored bytes must be the exact original bytes")
        self.assertEqual(payload["project"]["project"]["updatedAt"] > before, True)
        detail = self.detail(pid)
        self.assertEqual(detail["requirementSnapshots"][0]["id"], snap["id"])
        self.assertIsNone(detail["active"])
        self.assertEqual(detail["sourceRevisions"], [])
        self.assertEqual(detail["evidenceRevisions"], [])
        self.assertEqual(len(self.fake.validate_calls), 1)
        for role in ROLES:
            self.assertEqual(self.fake.validate_calls[0][role], body["files"][role]["content"].encode("utf-8"))
        audit = detail["audit"]
        self.assertEqual(audit[0]["action"], "snapshot_imported")
        self.assertEqual(audit[0]["detail"]["requirementSnapshotId"], snap["id"])
        self.assertEqual(audit[0]["detail"]["counts"], snap["counts"])
        # BOM / CRLF bytes survive unchanged too.
        special = requirement_payload(label="特殊字节")
        special["files"]["top"]["content"] = "\ufeffid,title,text\r\nA-1,标题,说明\r\n"
        resp = self.request("POST", f"/api/projects/{pid}/requirement-snapshots", special)
        self.assertEqual(resp.status, 201, resp.text[:400])
        snap2 = resp.json()["requirementSnapshot"]
        stored = self.data_dir / "projects" / pid / "requirement-snapshots" / snap2["id"] / "files" / "top.csv"
        self.assertEqual(stored.read_bytes(), "\ufeffid,title,text\r\nA-1,标题,说明\r\n".encode("utf-8"))

    def test_validation_failure_is_422_and_leaves_no_partial_write(self) -> None:
        """@verifies TW-LLR-007
        @verifies TW-LLR-008
        @verifies TW-LLR-119
        """

        self.start()
        pid = self.create_project()["id"]
        self.fake.validate_error = IngestionError("TOP 第 2 行缺少 id", details={"role": "top", "row": 2}, upstream_code="TOP_MISSING_ID")
        resp = self.request("POST", f"/api/projects/{pid}/requirement-snapshots", requirement_payload())
        err = self.assert_error(resp, 422, "INGESTION_ERROR")
        self.assertIn("TOP 第 2 行缺少 id", err["message"])
        self.assertEqual(err["details"]["upstreamCode"], "TOP_MISSING_ID")
        self.assertEqual(self.detail(pid)["requirementSnapshots"], [])
        snapshots_root = self.data_dir / "projects" / pid / "requirement-snapshots"
        self.assertFalse(snapshots_root.exists() and any(snapshots_root.iterdir()))
        self.assertEqual(list((self.data_dir / "tmp").iterdir()), [])
        actions = [entry["action"] for entry in self.detail(pid)["audit"]]
        self.assertNotIn("snapshot_imported", actions)
        self.fake.validate_error = None
        # Only a failed validation attempt is recorded in validate_calls; a good one now works.
        snap = self.import_snapshot_ok(pid)
        self.assertEqual(snap["status"], "staged")
        self.assertEqual(len(self.detail(pid)["requirementSnapshots"]), 1)

    def test_requirement_request_shape_validation(self) -> None:
        """@verifies TW-LLR-007
        @verifies TW-LLR-008
        """

        self.start()
        pid = self.create_project()["id"]
        valid = requirement_payload()
        cases: list[Any] = []
        body = requirement_payload()
        body["files"] = {}
        cases.append(body)
        body = requirement_payload()
        body["files"]["extra"] = {"content": "x"}
        cases.append(body)
        body = requirement_payload()
        body["files"]["top"] = {"filename": "top.csv"}
        cases.append(body)
        body = requirement_payload()
        body["files"]["top"]["content"] = 123
        cases.append(body)
        body = requirement_payload()
        body["files"]["top"]["filename"] = "../top.csv"
        cases.append(body)
        body = requirement_payload()
        body["label"] = ""
        cases.append(body)
        body = requirement_payload()
        body["files"] = []
        cases.append(body)
        for case in cases:
            resp = self.request("POST", f"/api/projects/{pid}/requirement-snapshots", case)
            self.assert_error(resp, 400, "VALIDATION_ERROR")
        self.assertEqual(self.detail(pid)["requirementSnapshots"], [])
        self.assertEqual(self.fake.validate_calls, [], "invalid shape must be rejected before calling ingestion")
        # Errors from an unexpected ingestion crash are 500 with a generic message.
        self.fake.validate_error = RuntimeError("secret /Users/some/path stack")
        resp = self.request("POST", f"/api/projects/{pid}/requirement-snapshots", valid)
        err = self.assert_error(resp, 500, "INTERNAL_ERROR")
        self.assertNotIn("secret", err["message"])
        self.assertNotIn("/Users", err["message"])
        self.assertEqual(self.detail(pid)["requirementSnapshots"], [])

    def test_requirement_files_are_optional_and_missing_roles_are_zero(self) -> None:
        """@verifies TW-LLR-007"""

        self.start()
        pid = self.create_project()["id"]
        for missing in ROLES:
            body = requirement_payload(top=2, high=2, low=2, links=1)
            del body["files"][missing]
            resp = self.request("POST", f"/api/projects/{pid}/requirement-snapshots", body)
            self.assertEqual(resp.status, 201, resp.text[:500])
            snap = resp.json()["requirementSnapshot"]
            self.assertEqual([item["role"] for item in snap["files"]], [r for r in ROLES if r != missing])
            self.assertEqual(snap["counts"][missing], 0)
            snapshot_dir = self.data_dir / "projects" / pid / "requirement-snapshots" / snap["id"] / "files"
            self.assertEqual(sorted(path.name for path in snapshot_dir.iterdir()), sorted(f"{r}.csv" for r in ROLES))
            stored = snapshot_dir / f"{missing}.csv"
            self.assertTrue(stored.read_bytes().startswith(b"\xef\xbb\xbf"), "omitted roles get canonical header-only placeholders")
        detail = self.detail(pid)
        self.assertEqual(len(detail["requirementSnapshots"]), 4)

    def test_simplified_id_content_subset_is_normalized_for_storage(self) -> None:
        """@verifies TW-LLR-007
        @verifies TW-LLR-009
        """

        self.start()
        pid = self.create_project()["id"]
        raw = 'ID,Content\r\nREQ-001,"含逗号, 内容"\r\nREQ-002,"第一行\r\n第二行"\r\n'
        resp = self.request("POST", f"/api/projects/{pid}/requirement-snapshots", {
            "label": "简化需求", "files": {"low": {"filename": "LLR.csv", "content": raw}},
        })
        self.assertEqual(resp.status, 201, resp.text[:600])
        snap = resp.json()["requirementSnapshot"]
        self.assertEqual(snap["counts"], {"top": 0, "high": 0, "low": 2, "links": 0})
        self.assertEqual([item["role"] for item in snap["files"]], ["low"])
        info = snap["files"][0]
        self.assertEqual(info["format"], "simplified")
        self.assertEqual(info["sha256"], hashlib.sha256(raw.encode("utf-8")).hexdigest())
        snapshot_dir = self.data_dir / "projects" / pid / "requirement-snapshots" / snap["id"] / "files"
        stored = (snapshot_dir / "low.csv").read_bytes()
        self.assertTrue(stored.startswith(b"\xef\xbb\xbfID,Title,Text,Module,Module Version"))
        self.assertIn("含逗号, 内容".encode("utf-8"), stored)
        self.assertIn("第一行\r\n第二行".encode("utf-8"), stored)
        for role in ("top", "high", "links"):
            self.assertTrue((snapshot_dir / f"{role}.csv").is_file())
    def test_snapshot_activation_transitions_and_idempotence(self) -> None:
        """@verifies TW-LLR-010"""

        self.start()
        pid = self.create_project()["id"]
        s1 = self.import_snapshot_ok(pid, label="快照一")
        s2 = self.import_snapshot_ok(pid, label="快照二")
        self.assertEqual({s["status"] for s in self.detail(pid)["requirementSnapshots"]}, {"staged"})
        resp = self.request("POST", f"/api/projects/{pid}/requirement-snapshots/{s1['id']}/activate", {"actor": "req-actor"})
        self.assertEqual(resp.status, 200, resp.text[:300])
        project = resp.json()["project"]
        statuses = {row["id"]: row["status"] for row in project["requirementSnapshots"]}
        self.assertEqual(statuses, {s1["id"]: "active", s2["id"]: "staged"})
        self.assertIsNone(project["active"], "activating a requirement snapshot alone must not set an active evidence pointer")
        audit = project["audit"]
        self.assertEqual(audit[0]["action"], "snapshot_activated")
        self.assertEqual(audit[0]["actor"], "req-actor")
        self.assertIsNone(audit[0]["detail"]["previousActiveSnapshotId"])
        # Idempotent re-activation: 200, no duplicate audit entry.
        resp = self.request("POST", f"/api/projects/{pid}/requirement-snapshots/{s1['id']}/activate", {})
        self.assertEqual(resp.status, 200)
        count_one = sum(1 for e in resp.json()["project"]["audit"] if e["action"] == "snapshot_activated")
        self.assertEqual(count_one, 1)
        # Activating another snapshot supersedes the old active one.
        resp = self.request("POST", f"/api/projects/{pid}/requirement-snapshots/{s2['id']}/activate", {})
        statuses = {row["id"]: row["status"] for row in resp.json()["project"]["requirementSnapshots"]}
        self.assertEqual(statuses, {s1["id"]: "superseded", s2["id"]: "active"})
        self.assertEqual(resp.json()["project"]["audit"][0]["detail"]["previousActiveSnapshotId"], s1["id"])
        # A previously superseded snapshot can be re-activated (rollback).
        resp = self.request("POST", f"/api/projects/{pid}/requirement-snapshots/{s1['id']}/activate", {})
        self.assertEqual(resp.status, 200)
        statuses = {row["id"]: row["status"] for row in resp.json()["project"]["requirementSnapshots"]}
        self.assertEqual(statuses, {s1["id"]: "active", s2["id"]: "superseded"})
        # Unknown ids are 404.
        self.assert_error(self.request("POST", f"/api/projects/{pid}/requirement-snapshots/req_missing/activate", {}), 404, "NOT_FOUND")
        self.assert_error(self.request("POST", "/api/projects/prj_missing/requirement-snapshots/req_missing/activate", {}), 404, "NOT_FOUND")

    def test_failed_snapshot_status_is_never_persisted(self) -> None:
        """@verifies TW-LLR-008"""

        # The API validates synchronously; a failed snapshot is never stored, so the
        # detail listing only ever exposes staged/active/superseded.
        self.start()
        pid = self.create_project()["id"]
        self.fake.validate_error = IngestionError("需求校验失败")
        self.assert_error(self.request("POST", f"/api/projects/{pid}/requirement-snapshots", requirement_payload()), 422, "INGESTION_ERROR")
        self.assertEqual(self.detail(pid)["requirementSnapshots"], [])


# ---------------------------------------------------------------------------
# Evidence builds / activation / models
# ---------------------------------------------------------------------------


class EvidenceTests(PlatformCase):
    def test_build_default_selection_ready_summary_and_model(self) -> None:
        """@verifies TW-LLR-012
        @verifies TW-LLR-013
        @verifies TW-LLR-016
        """

        self.start()
        project = self.create_project("证据项目", description="desc")
        pid = project["id"]
        # No source -> 409.
        self.assert_error(self.request("POST", f"/api/projects/{pid}/evidence-builds", {}), 409, "CONFLICT")
        # Ready source but no snapshot -> 409.
        src = self.import_source_ok(pid)
        self.assert_error(self.request("POST", f"/api/projects/{pid}/evidence-builds", {}), 409, "CONFLICT")
        snap = self.import_snapshot_ok(pid)
        self.assertEqual(snap["counts"], {"top": 2, "high": 2, "low": 2, "links": 2})
        # Fake's default row counts for LLR is 2 -> links=2 so orphanReferences=0.
        resp = self.request("POST", f"/api/projects/{pid}/evidence-builds", {"actor": "builder"})
        self.assertEqual(resp.status, 202, resp.text[:500])
        payload = resp.json()
        ev = payload["evidenceRevision"]
        job = payload["job"]
        self.assertTrue(ev["id"].startswith("ev_"))
        self.assertIn(ev["status"], ("queued", "building", "ready"))
        self.assertEqual(ev["sourceRevisionId"], src["sourceRevision"]["id"])
        self.assertEqual(ev["requirementSnapshotId"], snap["id"])
        self.assertIs(ev["isActive"], False)
        self.assertIsNone(ev["summary"])
        self.assertIsNone(ev["error"])
        self.assertEqual(job["kind"], "evidence_build")
        self.assertEqual(job["projectId"], pid)
        done = self.wait_job(job["id"])
        self.assertEqual(done["status"], "succeeded", done)
        self.assertEqual(done["progress"], 100)
        self.assertEqual(done["resultId"], ev["id"])
        detail = self.detail(pid)
        evidence = detail["evidenceRevisions"][0]
        self.assertEqual(evidence["id"], ev["id"])
        self.assertEqual(evidence["status"], "ready")
        self.assertEqual(evidence["error"], None)
        self.assertIs(evidence["isActive"], False)
        self.assertEqual(evidence["sourceLabel"], "repo.zip")
        self.assertEqual(evidence["requirementLabel"], "基线快照 A")
        self.assertEqual(
            evidence["summary"],
            {
                "requirements": 2,
                "covered": 1,
                "gaps": 1,
                "coveragePct": 50.0,
                "validLocations": 2,
                "orphanReferences": 0,
                "totalAnnotations": 2,
                "issues": 0,
                "levels": {"top": 2, "high": 2, "low": 2, "links": 2, "traceGaps": 1, "issues": 0},
            },
        )
        self.assertIsNone(detail["active"], "a built-but-not-activated evidence must not become active automatically")
        # Fake pipeline was called with paths to immutable artifacts and project metadata.
        call = self.fake.build_calls[0]
        self.assertTrue(str(call["sourceDir"]).startswith(str(self.data_dir.resolve())))
        self.assertEqual(call["projectName"], "证据项目")
        self.assertEqual(call["baseline"], "BL-1.0")
        self.assertIsNone(call["idPattern"])
        self.assertIsNone(call["generatedAt"])
        for role in ROLES:
            self.assertTrue(Path(call["requirementFiles"][role]).is_file())
        artifact_dir = self.data_dir / "projects" / pid / "evidence-revisions" / ev["id"]
        for name in ("trace-model.json", "trace-model.extended.json", "hierarchy-overlay.json"):
            self.assertTrue((artifact_dir / name).is_file(), name)
        # Model endpoint returns the extended model, with download support.
        model = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}/model")
        self.assertEqual(model.status, 200)
        self.assertEqual(model.raw, (artifact_dir / "trace-model.extended.json").read_bytes())
        self.assertEqual(model.headers.get("Cache-Control"), "no-store")
        self.assertIn("application/json", model.headers.get("Content-Type", ""))
        download = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}/model?download=1")
        self.assertEqual(download.status, 200)
        self.assertIn("attachment", download.headers.get("Content-Disposition", ""))
        self.assertIn(f"traceweave-{ev['id']}-extended.json", download.headers.get("Content-Disposition", ""))
        base = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}/model?kind=base")
        self.assertEqual(base.status, 200)
        self.assertEqual(base.raw, (artifact_dir / "trace-model.json").read_bytes())
        hierarchy = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}/model?kind=hierarchy")
        self.assertEqual(hierarchy.status, 200)
        self.assertEqual(hierarchy.raw, (artifact_dir / "hierarchy-overlay.json").read_bytes())
        self.assert_error(self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev['id']}/model?kind=bogus"), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("GET", f"/api/projects/{pid}/evidence-revisions/ev_missing/model"), 404, "NOT_FOUND")
        actions = [entry["action"] for entry in detail["audit"]]
        self.assertIn("evidence_build_started", actions)
        self.assertIn("evidence_ready", actions)
        self.assertNotIn("evidence_activated", actions)
        started = [e for e in detail["audit"] if e["action"] == "evidence_build_started"][0]
        self.assertEqual(started["actor"], "builder")

    def test_activation_rollback_and_source_label_fields(self) -> None:
        """@verifies TW-LLR-005
        @verifies TW-LLR-013
        @verifies TW-LLR-015
        """

        self.start()
        ctx = self.prepare_active("回滚项目")
        pid, e1, s1 = ctx["pid"], ctx["evidenceRevisionId"], ctx["requirementSnapshotId"]
        self.assertEqual(ctx["detail"]["active"]["evidenceRevisionId"], e1)
        self.assertEqual(ctx["detail"]["active"]["sourceRevisionId"], ctx["sourceRevisionId"])
        self.assertEqual(ctx["detail"]["active"]["requirementSnapshotId"], s1)
        self.assertEqual(ctx["detail"]["active"]["actor"], "tester")
        self.assertEqual(ctx["detail"]["active"]["studioUrl"], f"/studio/{pid}/index.html")
        self.assertTrue(ctx["detail"]["active"]["activatedAt"].endswith("Z"))
        ev1 = ctx["detail"]["evidenceRevisions"][0]
        self.assertEqual(ev1["status"], "ready")
        self.assertIs(ev1["isActive"], True)
        self.assertEqual(ctx["detail"]["requirementSnapshots"][0]["status"], "active")
        # Summary via listing shows activeSummary on the project list.
        summary = [p for p in self.request("GET", "/api/projects").json()["projects"] if p["id"] == pid][0]
        self.assertEqual(summary["activeSummary"]["evidenceRevisionId"], e1)
        self.assertEqual(summary["activeSummary"]["studioUrl"], f"/studio/{pid}/index.html")
        # Second snapshot + second evidence.
        s2 = self.import_snapshot_ok(pid, label="快照二", baseline="BL-2.0", top=3, high=2, low=1, links=1)
        resp = self.request(
            "POST", f"/api/projects/{pid}/evidence-builds",
            {"requirementSnapshotId": s2["id"], "generatedAt": "2026-12-01T00:00:00Z", "actor": "bob"},
        )
        self.assertEqual(resp.status, 202, resp.text[:400])
        e2 = resp.json()["evidenceRevision"]["id"]
        done = self.wait_job(resp.json()["job"]["id"])
        self.assertEqual(done["status"], "succeeded")
        call = self.fake.build_calls[-1]
        self.assertEqual(call["generatedAt"], "2026-12-01T00:00:00Z")
        self.assertEqual(call["baseline"], "BL-2.0")
        self.assertEqual(call["sourceDir"], self.fake.build_calls[0]["sourceDir"])
        mid = self.detail(pid)
        self.assertEqual(mid["active"]["evidenceRevisionId"], e1, "building a new evidence must not switch active")
        ev2 = [row for row in mid["evidenceRevisions"] if row["id"] == e2][0]
        self.assertEqual(ev2["status"], "ready")
        self.assertEqual(ev2["summary"]["requirements"], 3)
        self.assertEqual(ev2["summary"]["covered"], 2)
        self.assertEqual(ev2["summary"]["coveragePct"], 66.7)
        self.assertIs(ev2["isActive"], False)
        # Activate e2 -> active moves; old evidence stays ready but not active.
        resp = self.request("POST", f"/api/projects/{pid}/evidence-revisions/{e2}/activate", {"actor": "carol"})
        self.assertEqual(resp.status, 200, resp.text[:400])
        project = resp.json()["project"]
        self.assertEqual(project["active"]["evidenceRevisionId"], e2)
        self.assertEqual(project["active"]["actor"], "carol")
        states = {row["id"]: row for row in project["evidenceRevisions"]}
        self.assertEqual(states[e1]["status"], "ready")
        self.assertIs(states[e1]["isActive"], False)
        self.assertEqual(states[e2]["status"], "ready")
        self.assertIs(states[e2]["isActive"], True)
        snaps = {row["id"]: row["status"] for row in project["requirementSnapshots"]}
        self.assertEqual(snaps[s2["id"]], "active")
        self.assertEqual(snaps[s1], "superseded")
        self.assertEqual(project["audit"][0]["action"], "evidence_activated")
        self.assertEqual(project["audit"][0]["actor"], "carol")
        self.assertEqual(project["audit"][0]["detail"]["previousEvidenceRevisionId"], e1)
        # Roll back to e1 by activating it again.
        resp = self.request("POST", f"/api/projects/{pid}/evidence-revisions/{e1}/activate", {})
        self.assertEqual(resp.status, 200, resp.text[:400])
        project = resp.json()["project"]
        self.assertEqual(project["active"]["evidenceRevisionId"], e1)
        self.assertEqual(project["active"]["actor"], "local-user")
        snaps = {row["id"]: row["status"] for row in project["requirementSnapshots"]}
        self.assertEqual(snaps[s1], "active")
        self.assertEqual(snaps[s2["id"]], "superseded")
        states = {row["id"]: row for row in project["evidenceRevisions"]}
        self.assertEqual(states[e1]["status"], "ready")
        self.assertIs(states[e1]["isActive"], True)
        self.assertEqual(states[e2]["status"], "ready")
        self.assertIs(states[e2]["isActive"], False)
        # Idempotent re-activation of the already active evidence: 200, no new audit entry.
        activated_before = sum(1 for e in project["audit"] if e["action"] == "evidence_activated")
        resp = self.request("POST", f"/api/projects/{pid}/evidence-revisions/{e1}/activate", {})
        self.assertEqual(resp.status, 200)
        activated_after = sum(1 for e in resp.json()["project"]["audit"] if e["action"] == "evidence_activated")
        self.assertEqual(activated_before, activated_after)
        # Unknown ids -> 404.
        self.assert_error(self.request("POST", f"/api/projects/{pid}/evidence-revisions/ev_missing/activate", {}), 404, "NOT_FOUND")
        self.assert_error(self.request("GET", f"/api/projects/{pid}/evidence-revisions/ev_missing/model"), 404, "NOT_FOUND")

    def test_failed_build_does_not_change_active_and_supports_retry(self) -> None:
        """@verifies TW-LLR-014
        @verifies TW-LLR-016
        @verifies TW-LLR-049
        @verifies TW-LLR-116
        @verifies TW-LLR-119
        """

        self.start()
        ctx = self.prepare_active("失败不影响生效")
        pid, e1 = ctx["pid"], ctx["evidenceRevisionId"]
        before = self.detail(pid)
        before_model = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{e1}/model").raw
        self.fake.build_error = IngestionError("层级链接缺少下游对象", details={"linkId": "L-1"}, upstream_code="HIERARCHY_DANGLING_LINK")
        resp = self.request("POST", f"/api/projects/{pid}/evidence-builds", {})
        self.assertEqual(resp.status, 202, resp.text[:300])
        ev_bad = resp.json()["evidenceRevision"]["id"]
        done = self.wait_job(resp.json()["job"]["id"])
        self.assertEqual(done["status"], "failed")
        self.assertEqual(done["message"], "作业失败")
        self.assertIn("层级链接缺少下游对象", done["error"])
        self.assertTrue(done["finishedAt"])
        detail = self.detail(pid)
        self.assertEqual(detail["active"], before["active"], "a failed build must not change the active pointer")
        self.assertEqual(detail["active"]["evidenceRevisionId"], e1)
        bad = [row for row in detail["evidenceRevisions"] if row["id"] == ev_bad][0]
        self.assertEqual(bad["status"], "failed")
        self.assertIn("层级链接缺少下游对象", bad["error"])
        self.assertIsNone(bad["summary"])
        self.assertIs(bad["isActive"], False)
        old = [row for row in detail["evidenceRevisions"] if row["id"] == e1][0]
        self.assertEqual(old["status"], "ready")
        self.assertIs(old["isActive"], True)
        self.assertEqual(self.request("GET", f"/api/projects/{pid}/evidence-revisions/{e1}/model").raw, before_model)
        self.assert_error(self.request("POST", f"/api/projects/{pid}/evidence-revisions/{ev_bad}/activate", {}), 409, "CONFLICT")
        self.assert_error(self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ev_bad}/model"), 409, "CONFLICT")
        self.assertFalse((self.data_dir / "projects" / pid / "evidence-revisions" / ev_bad).exists())
        self.assertEqual(list((self.data_dir / "tmp").iterdir()), [])
        actions = [e["action"] for e in detail["audit"]]
        self.assertIn("evidence_build_failed", actions)
        activated = sum(1 for e in detail["audit"] if e["action"] == "evidence_activated")
        self.assertEqual(activated, 1)
        # Unexpected pipeline crashes are contained and recorded generically.
        self.fake.build_error = RuntimeError("boom: /Users/secret/path")
        resp = self.request("POST", f"/api/projects/{pid}/evidence-builds", {})
        done = self.wait_job(resp.json()["job"]["id"])
        self.assertEqual(done["status"], "failed")
        self.assertNotIn("secret", done["error"])
        self.assertNotIn("/Users", done["error"])
        self.assertEqual(self.detail(pid)["active"]["evidenceRevisionId"], e1)
        # Clearing the fault lets a subsequent build succeed without touching active.
        self.fake.build_error = None
        resp = self.request("POST", f"/api/projects/{pid}/evidence-builds", {})
        done = self.wait_job(resp.json()["job"]["id"])
        self.assertEqual(done["status"], "succeeded", done)
        after = self.detail(pid)
        self.assertEqual(after["active"]["evidenceRevisionId"], e1)
        self.assertEqual(len(after["evidenceRevisions"]), 4)

    def test_corrupt_ready_artifact_cannot_be_activated(self) -> None:
        """@verifies TW-LLR-015"""

        self.start()
        ctx = self.prepare_active("损坏制品不可激活")
        pid, e1 = ctx["pid"], ctx["evidenceRevisionId"]
        resp = self.request("POST", f"/api/projects/{pid}/evidence-builds", {})
        e2 = resp.json()["evidenceRevision"]["id"]
        self.assertEqual(self.wait_job(resp.json()["job"]["id"])["status"], "succeeded")
        artifact = self.data_dir / "projects" / pid / "evidence-revisions" / e2 / "trace-model.extended.json"
        artifact.write_text("{broken json", encoding="utf-8")
        resp = self.request("POST", f"/api/projects/{pid}/evidence-revisions/{e2}/activate", {})
        self.assert_error(resp, 409, "CONFLICT")
        # A parseable but structurally invalid base model is refused as well.
        artifact.write_text('{"schemaVersion":"traceweave.extended/v1"}', encoding="utf-8")
        self.assert_error(self.request("POST", f"/api/projects/{pid}/evidence-revisions/{e2}/activate", {}), 409, "CONFLICT")
        detail = self.detail(pid)
        self.assertEqual(detail["active"]["evidenceRevisionId"], e1, "active must remain unchanged after refused activation")
        self.assertIs([r for r in detail["evidenceRevisions"] if r["id"] == e1][0]["isActive"], True)
        # Remove the base file entirely -> also refused.
        base = self.data_dir / "projects" / pid / "evidence-revisions" / e2 / "trace-model.json"
        base.unlink()
        self.assert_error(self.request("POST", f"/api/projects/{pid}/evidence-revisions/{e2}/activate", {}), 409, "CONFLICT")
        self.assertEqual(self.detail(pid)["active"]["evidenceRevisionId"], e1)
        # Restoring valid files makes activation possible again.
        artifact_dir = self.data_dir / "projects" / pid / "evidence-revisions" / e2
        self.fake.build_error = None
        # Build again to get fresh valid content into a third revision.
        resp = self.request("POST", f"/api/projects/{pid}/evidence-builds", {})
        e3 = resp.json()["evidenceRevision"]["id"]
        self.assertEqual(self.wait_job(resp.json()["job"]["id"])["status"], "succeeded")
        self.assertEqual(self.request("POST", f"/api/projects/{pid}/evidence-revisions/{e3}/activate", {}).status, 200)
        self.assertEqual(self.detail(pid)["active"]["evidenceRevisionId"], e3)
        self.assertTrue(artifact_dir.exists())

    def test_build_prerequisites_explicit_selection_and_cross_project_isolation(self) -> None:
        """@verifies TW-LLR-006
        @verifies TW-LLR-010
        @verifies TW-LLR-012
        @verifies TW-LLR-016
        """

        self.start()
        ctx = self.prepare_active("隔离项目一")
        pid = ctx["pid"]
        other = self.create_project("隔离项目二")["id"]
        self.import_source_ok(other)
        # Explicit unknown ids -> 404; cross-project ids -> 404.
        self.assert_error(self.request("POST", f"/api/projects/{pid}/evidence-builds", {"sourceRevisionId": "src_missing"}), 404, "NOT_FOUND")
        self.assert_error(self.request("POST", f"/api/projects/{pid}/evidence-builds", {"requirementSnapshotId": "req_missing"}), 404, "NOT_FOUND")
        self.assert_error(self.request("POST", f"/api/projects/{other}/evidence-builds", {"sourceRevisionId": ctx["sourceRevisionId"]}), 404, "NOT_FOUND")
        self.assert_error(self.request("POST", f"/api/projects/{other}/evidence-builds", {"requirementSnapshotId": ctx["requirementSnapshotId"]}), 404, "NOT_FOUND")
        self.assert_error(self.request("POST", f"/api/projects/{other}/evidence-revisions/{ctx['evidenceRevisionId']}/activate", {}), 404, "NOT_FOUND")
        self.assert_error(self.request("GET", f"/api/projects/{other}/evidence-revisions/{ctx['evidenceRevisionId']}/model"), 404, "NOT_FOUND")
        self.assert_error(self.request("POST", f"/api/projects/{other}/requirement-snapshots/{ctx['requirementSnapshotId']}/activate", {}), 404, "NOT_FOUND")
        self.assertEqual(len(self.detail(other)["sourceRevisions"]), 1)
        self.assertEqual(self.detail(other)["sourceRevisions"][0]["status"], "ready")
        self.assertEqual(self.detail(other)["evidenceRevisions"], [])
        self.assertIsNone(self.detail(other)["active"])
        # Explicit valid ids rebuild from the same inputs, also accepting generatedAt.
        resp = self.request(
            "POST", f"/api/projects/{pid}/evidence-builds",
            {"sourceRevisionId": ctx["sourceRevisionId"], "requirementSnapshotId": ctx["requirementSnapshotId"], "generatedAt": "2026-01-02T03:04:05Z"},
        )
        self.assertEqual(resp.status, 202, resp.text[:400])
        done = self.wait_job(resp.json()["job"]["id"])
        self.assertEqual(done["status"], "succeeded", done)
        self.assertEqual(self.fake.build_calls[-1]["generatedAt"], "2026-01-02T03:04:05Z")
        # Jobs endpoint 404/fields; get unknown evidence endpoint -> 404.
        self.assert_error(self.request("GET", "/api/jobs/job_nope"), 404, "NOT_FOUND")
        self.assert_error(self.request("GET", f"/api/projects/{other}/evidence-revisions/{ctx['evidenceRevisionId']}"), 404, "NOT_FOUND")
        rev = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{ctx['evidenceRevisionId']}")
        self.assertEqual(rev.status, 200)
        self.assertEqual(rev.json()["evidenceRevision"]["id"], ctx["evidenceRevisionId"])


# ---------------------------------------------------------------------------
# Persistence / restart recovery
# ---------------------------------------------------------------------------


class PersistenceTests(PlatformCase):
    def test_restart_persists_projects_active_evidence_and_audit(self) -> None:
        """@verifies TW-LLR-011
        @verifies TW-LLR-121
        @verifies TW-LLR-123
        """

        self.start()
        ctx = self.prepare_active("持久化项目")
        pid, e1 = ctx["pid"], ctx["evidenceRevisionId"]
        pid2 = self.create_project("空项目")["id"]
        before_detail = self.detail(pid)
        before_model = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{e1}/model").raw
        self.stop()
        # Data survives a fresh service instance on the same data directory.
        self.start()
        listed = self.request("GET", "/api/projects").json()["projects"]
        self.assertEqual({p["id"] for p in listed}, {pid, pid2})
        after = self.detail(pid)
        self.assertEqual(after["active"], before_detail["active"])
        self.assertEqual(after["evidenceRevisions"][0]["id"], e1)
        self.assertEqual(after["evidenceRevisions"][0]["status"], "ready")
        self.assertEqual(after["evidenceRevisions"][0]["summary"], before_detail["evidenceRevisions"][0]["summary"])
        self.assertEqual(after["sourceRevisions"][0]["status"], "ready")
        self.assertEqual(after["requirementSnapshots"][0]["status"], "active")
        self.assertEqual(self.request("GET", f"/api/projects/{pid}/evidence-revisions/{e1}/model").raw, before_model)
        self.assertEqual([e["id"] for e in after["audit"]], [e["id"] for e in before_detail["audit"]])
        self.assertTrue(any(j["status"] == "succeeded" for j in after["jobs"]))
        # The model is still served from the studio route after the restart.
        self.assertEqual(self.request("GET", f"/studio/{pid}/trace-model.json").status, 200)
        # A new build can still be created and activated after the restart.
        resp = self.request("POST", f"/api/projects/{pid}/evidence-builds", {})
        self.assertEqual(resp.status, 202)
        self.assertEqual(self.wait_job(resp.json()["job"]["id"])["status"], "succeeded")

    def test_interrupted_jobs_are_marked_failed_on_restart(self) -> None:
        """@verifies TW-LLR-011
        @verifies TW-LLR-049
        @verifies TW-LLR-116
        @verifies TW-LLR-122
        """

        self.start(start_workers=False)
        pid = self.create_project()["id"]
        resp, _ = self.upload_archive(pid, make_zip(CMAKE_SOURCE))
        payload = resp.json()
        jid, sid = payload["job"]["id"], payload["sourceRevision"]["id"]
        self.assertEqual(payload["job"]["status"], "queued")
        self.assertEqual(payload["sourceRevision"]["status"], "queued")
        # Also leave an evidence revision in "building" with its job "running" by
        # driving the queue manually up to the scan, then faking an interrupted build.
        self.stop()
        self.start(start_workers=False)
        self.assertGreaterEqual(self.service.recovered_jobs, 1)
        job = self.request("GET", f"/api/jobs/{jid}").json()
        self.assertEqual(job["status"], "failed")
        self.assertIn("重启", job["error"])
        self.assertIsNotNone(job["finishedAt"])
        detail = self.detail(pid)
        self.assertEqual(detail["sourceRevisions"][0]["status"], "failed")
        self.assertIn("重启", detail["sourceRevisions"][0]["error"])
        self.assertIsNone(detail["active"])
        self.assertIn("job_interrupted", [entry["action"] for entry in detail["audit"]])
        self.assertEqual(list((self.data_dir / "tmp").iterdir()), [])
        # Interrupted work is not auto re-queued; re-submitting works.
        self.start()
        ok = self.import_source_ok(pid)
        self.assertEqual(ok["sourceRevision"]["status"] in ("queued", "running", "ready"), True)
        self.assertEqual(self.detail(pid)["sourceRevisions"][0]["status"], "ready")

    def test_queued_jobs_run_only_when_manually_driven(self) -> None:
        """@verifies TW-LLR-016
        @verifies TW-LLR-049
        """

        self.start(start_workers=False)
        pid = self.create_project()["id"]
        snap = self.import_snapshot_ok(pid)
        resp, _ = self.upload_archive(pid, make_zip(CMAKE_SOURCE))
        payload = resp.json()
        jid, sid = payload["job"]["id"], payload["sourceRevision"]["id"]
        self.assertEqual(payload["job"]["status"], "queued")
        self.assertEqual(self.detail(pid)["sourceRevisions"][0]["status"], "queued")
        # Manual drive executes the job synchronously.
        self.service.run_job(jid)
        job = self.request("GET", f"/api/jobs/{jid}").json()
        self.assertEqual(job["status"], "succeeded", job)
        self.assertEqual(self.detail(pid)["sourceRevisions"][0]["status"], "ready")
        # A second call for a terminal job is a no-op.
        self.service.run_job(jid)
        self.assertEqual(self.request("GET", f"/api/jobs/{jid}").json()["status"], "succeeded")
        resp = self.request("POST", f"/api/projects/{pid}/evidence-builds", {})
        self.assertEqual(resp.status, 202)
        ev_job = resp.json()["job"]["id"]
        # While the build is still queued, the model is not readable.
        self.assert_error(self.request("GET", f"/api/projects/{pid}/evidence-revisions/{resp.json()['evidenceRevision']['id']}/model"), 409, "CONFLICT")
        self.service.run_job(ev_job)
        self.assertEqual(self.request("GET", f"/api/jobs/{ev_job}").json()["status"], "succeeded")
        self.assertEqual(self.detail(pid)["evidenceRevisions"][0]["status"], "ready")


# ---------------------------------------------------------------------------
# HTTP security / static hosting
# ---------------------------------------------------------------------------


class SecurityAndStaticTests(PlatformCase):
    def test_body_and_upload_limits(self) -> None:
        """@verifies TW-LLR-050
        @verifies TW-LLR-109
        """

        self.start(limits=Limits(max_body_bytes=512, max_upload_bytes=100))
        pid = self.create_project()["id"]
        # Oversized JSON body -> 413 and nothing created.
        big = {"name": "x" * 600}
        resp = self.request("POST", "/api/projects", big)
        err = self.assert_error(resp, 413, "PAYLOAD_TOO_LARGE")
        self.assertIn("limit", err["details"])
        self.assertEqual(len(self.request("GET", "/api/projects").json()["projects"]), 1)
        # Decoded archive over the upload limit -> 413 (body itself is small).
        raw = make_zip(CMAKE_SOURCE)
        self.assertGreater(len(raw), 100)
        resp, _ = self.upload_archive(pid, raw)
        self.assert_error(resp, 413, "PAYLOAD_TOO_LARGE")
        self.assertEqual(self.detail(pid)["sourceRevisions"], [])
        self.assertEqual(self.detail(pid)["jobs"], [])
        # The service remains usable after rejected requests.
        self.assertEqual(self.request("GET", "/api/health").status, 200)

    def test_content_type_json_parsing_methods_and_no_cors(self) -> None:
        """@verifies TW-LLR-104
        @verifies TW-LLR-105
        """

        self.start()
        resp = self.request("POST", "/api/projects", raw_body=b'{"name":"x"}', headers={"Content-Type": "text/plain"})
        self.assert_error(resp, 400, "VALIDATION_ERROR")
        resp = self.request("POST", "/api/projects", raw_body=b"{not json")
        self.assert_error(resp, 400, "VALIDATION_ERROR")
        resp = self.request("POST", "/api/projects", raw_body=b"[]")
        self.assert_error(resp, 400, "VALIDATION_ERROR")
        resp = self.request("POST", "/api/projects", raw_body=b"")
        self.assert_error(resp, 400, "VALIDATION_ERROR")
        resp = self.request("POST", "/api/projects", raw_body=b'{"name":"x"}', headers={"Content-Type": "application/json; charset=utf-8"})
        self.assertEqual(resp.status, 201)
        # Unsupported methods -> 405 JSON error, no CORS headers.
        for method in ("PUT", "PATCH", "DELETE", "OPTIONS"):
            resp = self.request(method, "/api/projects")
            self.assertEqual(resp.status, 405, (method, resp.text[:200]))
            self.assertEqual(resp.json()["error"]["code"], "METHOD_NOT_ALLOWED")
            self.assertIsNone(resp.headers.get("Access-Control-Allow-Origin"))
            self.assertIsNone(resp.headers.get("Access-Control-Allow-Methods"))
        resp = self.request("POST", "/api/projects/prj_whatever/evidence-builds", raw_body=b"{}", headers={"Content-Type": "text/plain"})
        self.assert_error(resp, 400, "VALIDATION_ERROR")
        # Error responses never leak tracebacks or filesystem paths.
        err = self.assert_error(self.request("GET", "/api/projects/prj_missing"), 404, "NOT_FOUND")
        self.assertNotIn("/Users", err["message"])

    def test_console_static_serving_and_traversal(self) -> None:
        """@verifies TW-LLR-106
        @verifies TW-LLR-110
        @verifies TW-LLR-111
        """

        self.start()
        index = self.request("GET", "/")
        self.assertEqual(index.status, 200)
        self.assertIn("CONSOLE_PLACEHOLDER", index.text)
        self.assertIn("text/html", index.headers.get("Content-Type", ""))
        csp = index.headers.get("Content-Security-Policy", "")
        self.assertIn("default-src 'self'", csp)
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", csp)
        self.assertEqual(index.headers.get("X-Content-Type-Options"), "nosniff")
        css = self.request("GET", "/styles.css")
        self.assertEqual(css.status, 200)
        self.assertIn("text/css", css.headers.get("Content-Type", ""))
        js = self.request("GET", "/app.js")
        self.assertEqual(js.status, 200)
        self.assertIn("javascript", js.headers.get("Content-Type", ""))
        self.assertIn("CONSOLE_APP", js.text)
        self.assertEqual(self.request("GET", "/console/").text, index.text)
        self.assertEqual(self.request("GET", "/console/app.js").text, js.text)
        self.assert_error(self.request("GET", "/nope.js"), 404, "NOT_FOUND")
        # Encoded path traversal attempts are rejected and never served.
        for path in ("/%2e%2e/%2e%2e/etc/passwd", "/console/%2e%2e/secret.txt", "/..%2fsecret.txt", "/console/..%5csecret.txt"):
            resp = self.request("GET", path)
            self.assertIn(resp.status, (400, 404), path)
            self.assertNotIn("root:", resp.text)
        secret = self.root / "secret.txt"
        secret.write_text("TOP-SECRET-CONTENT", encoding="utf-8")
        resp = self.request("GET", "/%2e%2e/secret.txt")
        self.assertEqual(resp.status, 404)
        self.assertNotIn("TOP-SECRET", resp.text)
        self.assertIsNone(resp.headers.get("Access-Control-Allow-Origin"))

    def test_console_missing_returns_friendly_503(self) -> None:
        """@verifies TW-LLR-111"""

        self.start(console_dir=self.root / "no-such-console")
        resp = self.request("GET", "/")
        self.assertEqual(resp.status, 503)
        self.assertIn("text/html", resp.headers.get("Content-Type", ""))
        self.assertIn("尚未", resp.text)
        self.assertEqual(self.request("GET", "/api/health").status, 200)

    def test_studio_serving_redirects_model_overrides_and_errors(self) -> None:
        """@verifies TW-LLR-106
        @verifies TW-LLR-108
        @verifies TW-LLR-110
        @verifies TW-LLR-111
        """

        self.start()
        pid = self.create_project("旗舰托管")["id"]
        # Redirect for directory and bare project paths.
        for path in (f"/studio/{pid}/", f"/studio/{pid}"):
            resp = self.request("GET", path, follow_redirects=False)
            self.assertEqual(resp.status, 302, path)
            self.assertEqual(resp.headers.get("Location"), f"/studio/{pid}/index.html")
        # No active evidence yet: friendly HTML page for the app shell, JSON error for models.
        shell = self.request("GET", f"/studio/{pid}/index.html")
        self.assertEqual(shell.status, 409)
        self.assertIn("text/html", shell.headers.get("Content-Type", ""))
        self.assertIn("尚无已激活", shell.text)
        model = self.request("GET", f"/studio/{pid}/trace-model.json")
        self.assert_error(model, 404, "NO_ACTIVE_EVIDENCE")
        self.assert_error(self.request("GET", f"/studio/{pid}/trace-model.extended.json"), 404, "NO_ACTIVE_EVIDENCE")
        unknown = self.request("GET", "/studio/prj_missing/index.html")
        self.assertEqual(unknown.status, 404)
        self.assertIn("text/html", unknown.headers.get("Content-Type", ""))
        self.assert_error(self.request("GET", "/studio/prj_missing/trace-model.json"), 404, "NOT_FOUND")
        # Static onboarding assets can be served for an existing project.
        asset = self.request("GET", f"/studio/{pid}/onboarding/a.txt")
        self.assertEqual(asset.status, 200)
        self.assertEqual(asset.text, "onboarding-asset\n")
        # Build and activate real evidence.
        ctx = self.prepare_active("旗舰项目")
        pid = ctx["pid"]
        shell = self.request("GET", f"/studio/{pid}/index.html")
        self.assertEqual(shell.status, 200)
        self.assertIn("STUDIO_PLACEHOLDER", shell.text)
        self.assertEqual(shell.headers.get("Cache-Control"), "no-store")
        csp = shell.headers.get("Content-Security-Policy", "")
        self.assertIn("script-src 'self' 'unsafe-inline'", csp)
        self.assertIn("X-Content-Type-Options", shell.headers)
        # The four model filenames are overridden with active evidence content.
        artifact_dir = self.data_dir / "projects" / pid / "evidence-revisions" / ctx["evidenceRevisionId"]
        expected = {
            "trace-model.json": (artifact_dir / "trace-model.json").read_bytes(),
            "trace-model.extended.json": (artifact_dir / "trace-model.extended.json").read_bytes(),
            "hierarchy-model.json": (artifact_dir / "hierarchy-overlay.json").read_bytes(),
            "hierarchy-demo.json": (artifact_dir / "hierarchy-overlay.json").read_bytes(),
        }
        for name, want in expected.items():
            got = self.request("GET", f"/studio/{pid}/{name}")
            self.assertEqual(got.status, 200, name)
            self.assertEqual(got.raw, want, name)
            self.assertIn("application/json", got.headers.get("Content-Type", ""))
            self.assertEqual(got.headers.get("Cache-Control"), "no-store")
            self.assertNotIn(b"studio-demo", got.raw)
        model_json = self.request("GET", f"/studio/{pid}/trace-model.json").json()
        self.assertEqual(model_json["schemaVersion"], "traceweave/v1")
        # Unknown files / traversal under the studio route never escape studio-dist.
        self.assert_error(self.request("GET", f"/studio/{pid}/does-not-exist.js"), 404, "NOT_FOUND")
        resp = self.request("GET", f"/studio/{pid}/%2e%2e/%2e%2e/secret.txt")
        self.assertEqual(resp.status, 404)
        secret = self.root / "secret.txt"
        secret.write_text("TOP-SECRET-CONTENT", encoding="utf-8")
        resp = self.request("GET", f"/studio/{pid}/..%2f..%2fsecret.txt")
        self.assertIn(resp.status, (400, 404))
        self.assertNotIn("TOP-SECRET", resp.text)

    def test_studio_missing_dist_returns_friendly_503_but_models_still_work(self) -> None:
        """@verifies TW-LLR-111"""

        ctx = self.start()
        pid = self.create_project("缺少构建")["id"]
        ctx = self.prepare_active("有证据但缺构建")
        pid = ctx["pid"]
        # Stop and restart with a studio dist that does not exist; data persists.
        self.stop()
        self.start(studio_dist=self.root / "no-such-studio-dist")
        shell = self.request("GET", f"/studio/{pid}/index.html")
        self.assertEqual(shell.status, 503)
        self.assertIn("text/html", shell.headers.get("Content-Type", ""))
        self.assertIn("studio", shell.text)
        # Model routes do not depend on the flagship dist being present.
        model = self.request("GET", f"/studio/{pid}/trace-model.json")
        self.assertEqual(model.status, 200)
        self.assertEqual(model.json()["schemaVersion"], "traceweave/v1")


class _RichDiffPipeline(FakePipeline):
    """FakePipeline whose extended models carry a small real hierarchy overlay.

    The base FakePipeline emits an empty overlay (so every diff would be zero).
    This subclass adds TOP/HLR/LLR requirements, one active hierarchy link and
    one linked code anchor so the read-only diff endpoint can be exercised
    through the real service/HTTP contracts without CMake.
    """

    def __init__(self) -> None:
        super().__init__()
        self.llr_text = "初始输入校验描述"

    def build_evidence_bundle(self, **kwargs: Any) -> dict[str, Any]:
        summary = super().build_evidence_bundle(**kwargs)
        out_dir = Path(kwargs["out_dir"])
        ext_path = out_dir / "trace-model.extended.json"
        extended = json.loads(ext_path.read_text(encoding="utf-8"))
        hierarchy = extended["hierarchy"]
        hierarchy.update(
            {
                "schemaVersion": "traceweave.hierarchy/v1",
                "levels": [
                    {"id": "TOP", "name": "顶层", "order": 0},
                    {"id": "HLR", "name": "高层", "order": 1},
                    {"id": "LLR", "name": "底层", "order": 2},
                ],
                "requirements": [
                    {"id": "FAKE-TOP-001", "title": "顶层目标", "text": "顶层正文", "level": "TOP", "status": "Approved"},
                    {"id": "FAKE-HLR-001", "title": "高层需求", "text": "高层正文", "level": "HLR", "status": "Approved"},
                    {"id": "FAKE-LLR-001", "title": "底层需求一", "text": self.llr_text, "level": "LLR", "status": "Draft"},
                    {"id": "FAKE-LLR-002", "title": "底层需求二", "text": "不变正文", "level": "LLR", "status": "Draft"},
                ],
                "links": [
                    {
                        "id": "LNK-1",
                        "upstreamId": "FAKE-HLR-001",
                        "downstreamId": "FAKE-LLR-001",
                        "relation": "refines",
                        "status": "active",
                    }
                ],
                "index": {"byRequirement": {}},
                "traceGaps": [],
                "issues": [],
            }
        )
        extended["codeLocations"] = [
            {
                "uid": "loc-0001",
                "requirementId": "FAKE-LLR-001",
                "file": "src/main.c",
                "symbol": "main",
                "tag": "@satisfies",
                "status": "linked",
                "anchorLine": 1,
            }
        ]
        # The activation check requires the overlay file to equal the
        # extended model's hierarchy object byte-for-value.
        (out_dir / "hierarchy-overlay.json").write_text(
            json.dumps(hierarchy, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        ext_path.write_text(json.dumps(extended, ensure_ascii=False, indent=2), encoding="utf-8")
        return summary


class BaselineDiffApiTests(PlatformCase):
    """Read-only baseline diff wired to immutable evidence revisions."""

    def _rich(self) -> _RichDiffPipeline:
        pipeline = _RichDiffPipeline()
        self.start(fake=pipeline)
        return pipeline

    def _build(self, pid: str, pipeline: _RichDiffPipeline, text: str, generated_at: str) -> str:
        pipeline.llr_text = text
        resp = self.request(
            "POST", f"/api/projects/{pid}/evidence-builds", {"generatedAt": generated_at}
        )
        self.assertEqual(resp.status, 202, resp.text[:500])
        payload = resp.json()
        job = self.wait_job(payload["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        eid = payload["evidenceRevision"]["id"]
        self.assertEqual(job["resultId"], eid)
        return eid

    def _diff(self, pid: str, old: str, new: str) -> Response:
        return self.request(
            "GET", f"/api/projects/{pid}/evidence-revisions/{old}/diff/{new}"
        )

    def test_two_ready_builds_report_requirement_change_and_suspect_candidate(self) -> None:
        """@verifies TW-LLR-017
        @verifies TW-LLR-020
        @verifies TW-LLR-118
        """

        pipeline = self._rich()
        project = self.create_project("差异验收项目", description="read-only baseline diff")
        pid = project["id"]
        self.import_source_ok(pid)
        snap = self.import_snapshot_ok(pid)
        e1 = self._build(pid, pipeline, "原始正文", "2026-12-22T00:00:01Z")
        e2 = self._build(pid, pipeline, "修改后的正文", "2026-12-22T00:00:02Z")
        activated = self.request(
            "POST", f"/api/projects/{pid}/evidence-revisions/{e1}/activate", {"actor": "reviewer"}
        )
        self.assertEqual(activated.status, 200, activated.text[:500])

        before_detail = self.detail(pid)
        self.assertEqual(before_detail["active"]["evidenceRevisionId"], e1)
        artifact_dir = self.data_dir / "projects" / pid / "evidence-revisions"
        old_bytes = (artifact_dir / e1 / "trace-model.extended.json").read_bytes()
        new_bytes = (artifact_dir / e2 / "trace-model.extended.json").read_bytes()
        audit_before = self.request("GET", f"/api/projects/{pid}/audit").json()

        resp = self._diff(pid, e1, e2)
        self.assertEqual(resp.status, 200, resp.text[:500])
        self.assertIn("application/json", resp.headers.get("Content-Type", ""))
        self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
        diff = resp.json()

        self.assertEqual(diff["schemaVersion"], "traceweave.baseline-diff/v1")
        self.assertIs(diff["comparable"], True)
        self.assertEqual(diff["old"]["project"], "差异验收项目")
        self.assertEqual(diff["new"]["project"], "差异验收项目")
        self.assertEqual(diff["old"]["modelGeneratedAt"], "2026-12-22T00:00:01Z")
        self.assertEqual(diff["new"]["modelGeneratedAt"], "2026-12-22T00:00:02Z")
        self.assertEqual(
            diff["summary"],
            {
                "requirementsAdded": 0,
                "requirementsRemoved": 0,
                "requirementsChanged": 1,
                "linksAdded": 0,
                "linksRemoved": 0,
                "linksChanged": 0,
                "codeLocationsAdded": 0,
                "codeLocationsRemoved": 0,
                "codeLocationsChanged": 0,
                "totalChanges": 1,
                "suspectCandidateCount": 2,
            },
        )
        changed = diff["requirements"]["changed"]
        self.assertEqual(len(changed), 1)
        self.assertEqual(changed[0]["id"], "FAKE-LLR-001")
        self.assertEqual(changed[0]["changedFields"], ["text"])
        self.assertEqual(
            changed[0]["changes"]["text"], {"old": "原始正文", "new": "修改后的正文"}
        )

        candidates = diff["suspectCandidates"]
        self.assertEqual(candidates["status"], "machine-candidates-unconfirmed")
        self.assertEqual(candidates["rulesVersion"], "traceweave.suspect-rules/v1")
        self.assertIs(candidates["coverage"]["completeImpactSet"], False)
        self.assertEqual(len(candidates["items"]), 2)
        item = candidates["items"][0]
        self.assertEqual(item["status"], "unconfirmed")
        self.assertEqual(item["relationKind"], "hierarchy-link")
        self.assertEqual(item["ruleId"], "hierarchy-link-endpoint-substantive-change")
        self.assertEqual(item["upstreamId"], "FAKE-HLR-001")
        self.assertEqual(item["downstreamId"], "FAKE-LLR-001")
        self.assertEqual(item["relation"], "refines")
        self.assertEqual(
            item["triggers"],
            [{"side": "downstream", "changedArtifactId": "FAKE-LLR-001", "changedFields": ["text"]}],
        )
        anchor = candidates["items"][1]
        self.assertEqual(anchor["status"], "unconfirmed")
        self.assertEqual(anchor["relationKind"], "code-location")
        self.assertEqual(anchor["ruleId"], "code-location-requirement-substantive-change")
        self.assertEqual(anchor["requirementId"], "FAKE-LLR-001")
        self.assertEqual(
            anchor["codeLocationRef"],
            {"requirementId": "FAKE-LLR-001", "file": "src/main.c", "symbol": "main", "tag": "@satisfies"},
        )
        self.assertEqual(
            anchor["triggers"],
            [{"side": "requirement", "changedArtifactId": "FAKE-LLR-001", "changedFields": ["text"]}],
        )
        self.assertNotIn(item["status"], ("invalid", "confirmed", "approved"))
        self.assertNotIn(anchor["status"], ("invalid", "confirmed", "approved"))

        # Reversing the operands swaps old/new deterministically.
        reverse = self._diff(pid, e2, e1)
        self.assertEqual(reverse.status, 200, reverse.text[:500])
        rev = reverse.json()
        self.assertEqual(rev["summary"]["requirementsChanged"], 1)
        self.assertEqual(rev["summary"]["totalChanges"], 1)
        self.assertEqual(rev["summary"]["suspectCandidateCount"], 2)
        self.assertEqual(
            rev["requirements"]["changed"][0]["changes"]["text"],
            {"old": "修改后的正文", "new": "原始正文"},
        )

        # Same revision compared with itself is a valid zero diff.
        same = self._diff(pid, e1, e1)
        self.assertEqual(same.status, 200, same.text[:500])
        self.assertEqual(same.json()["schemaVersion"], "traceweave.baseline-diff/v1")
        self.assertEqual(same.json()["requirements"]["changed"], [])
        self.assertEqual(same.json()["requirements"]["added"], [])
        self.assertEqual(same.json()["requirements"]["removed"], [])
        self.assertEqual(same.json()["suspectCandidates"]["items"], [])
        self.assertEqual(same.json()["summary"]["totalChanges"], 0)
        self.assertEqual(same.json()["summary"]["suspectCandidateCount"], 0)
        self.assertEqual(self._diff(pid, e1, e1).json(), same.json())

        # Every diff call was read-only: artifacts, active pointer, audit and
        # the full public detail are unchanged.
        self.assertEqual((artifact_dir / e1 / "trace-model.extended.json").read_bytes(), old_bytes)
        self.assertEqual((artifact_dir / e2 / "trace-model.extended.json").read_bytes(), new_bytes)
        self.assertEqual(self.detail(pid), before_detail)
        self.assertEqual(self.request("GET", f"/api/projects/{pid}/audit").json(), audit_before)
        self.assertEqual(before_detail["active"]["requirementSnapshotId"], snap["id"])
        self.assertEqual([ev["status"] for ev in before_detail["evidenceRevisions"]], ["ready", "ready"])
        # Both revisions remain individually usable through the model endpoint.
        for eid in (e1, e2):
            model = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/model")
            self.assertEqual(model.status, 200)
            self.assertIsInstance(model.json()["hierarchy"], dict)

    def test_not_found_cross_project_non_ready_and_corrupt_models_are_stable_errors(self) -> None:
        """@verifies TW-LLR-017
        @verifies TW-LLR-118
        """

        pipeline = self._rich()
        project_a = self.create_project("差异错误项目 A")["id"]
        self.import_source_ok(project_a)
        self.import_snapshot_ok(project_a)
        e1 = self._build(project_a, pipeline, "A 原始正文", "2026-12-22T00:00:01Z")

        project_b = self.create_project("差异错误项目 B")["id"]
        self.import_source_ok(project_b)
        self.import_snapshot_ok(project_b)
        eb = self._build(project_b, pipeline, "B 原始正文", "2026-12-22T00:00:01Z")

        # Unknown project, unknown from/to ids and cross-project operands are 404.
        self.assert_error(
            self.request("GET", f"/api/projects/prj_does_not_exist/evidence-revisions/{e1}/diff/{e1}"),
            404,
            "NOT_FOUND",
        )
        err = self.assert_error(self._diff(project_a, "ev_missing", e1), 404, "NOT_FOUND")
        self.assertEqual(err["details"]["side"], "from")
        err = self.assert_error(self._diff(project_a, e1, "ev_missing"), 404, "NOT_FOUND")
        self.assertEqual(err["details"]["side"], "to")
        err = self.assert_error(self._diff(project_a, e1, eb), 404, "NOT_FOUND")
        self.assertEqual(err["details"]["side"], "to")
        self.assertEqual(err["details"]["evidenceRevisionId"], eb)
        self.assert_error(self._diff(project_a, eb, e1), 404, "NOT_FOUND")
        # A revision only becomes visible under its own project.
        self.assertEqual(self._diff(project_b, eb, eb).status, 200)

        # A second build still queued/building is 409, then succeeds once released.
        gate = threading.Event()
        pipeline.build_gate = gate
        try:
            pipeline.llr_text = "A 修改后的正文"
            pending = self.request(
                "POST",
                f"/api/projects/{project_a}/evidence-builds",
                {"generatedAt": "2026-12-22T00:00:02Z"},
            )
            self.assertEqual(pending.status, 202, pending.text[:500])
            job_id = pending.json()["job"]["id"]
            e2 = pending.json()["evidenceRevision"]["id"]
            err = self.assert_error(self._diff(project_a, e1, e2), 409, "CONFLICT")
            self.assertEqual(err["details"]["side"], "to")
            self.assertEqual(err["details"]["evidenceRevisionId"], e2)
            self.assertIn(err["details"]["status"], ("queued", "building"))
            err = self.assert_error(self._diff(project_a, e2, e1), 409, "CONFLICT")
            self.assertEqual(err["details"]["side"], "from")
        finally:
            gate.set()
            pipeline.build_gate = None
        job = self.wait_job(job_id)
        self.assertEqual(job["status"], "succeeded", job)
        ok = self._diff(project_a, e1, e2)
        self.assertEqual(ok.status, 200, ok.text[:500])
        self.assertEqual(ok.json()["summary"]["requirementsChanged"], 1)

        # Corrupt, structurally invalid and missing artifacts are 409 without
        # touching the active pointer or either evidence status.
        artifact = (
            self.data_dir / "projects" / project_a / "evidence-revisions" / e2 / "trace-model.extended.json"
        )
        original = artifact.read_bytes()
        before = self.detail(project_a)
        try:
            artifact.write_text("{ not valid json", encoding="utf-8")
            err = self.assert_error(self._diff(project_a, e1, e2), 409, "CONFLICT")
            self.assertEqual(err["details"]["artifact"], "trace-model.extended.json")
            self.assertEqual(err["details"]["evidenceRevisionId"], e2)

            artifact.write_text(json.dumps({"schemaVersion": "traceweave/other"}), encoding="utf-8")
            err = self.assert_error(self._diff(project_a, e1, e2), 409, "CONFLICT")
            self.assertEqual(err["details"]["reason"], "unsupported-schema-version")
            self.assertEqual(err["details"]["path"], "new.schemaVersion")

            artifact.unlink()
            err = self.assert_error(self._diff(project_a, e1, e2), 409, "CONFLICT")
            self.assertEqual(err["details"]["artifact"], "trace-model.extended.json")
        finally:
            artifact.write_bytes(original)
        self.assertEqual(self.detail(project_a), before)
        self.assertEqual(self._diff(project_a, e1, e2).status, 200)
        self.assertIsNone(self.detail(project_a)["active"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main(verbosity=2)
