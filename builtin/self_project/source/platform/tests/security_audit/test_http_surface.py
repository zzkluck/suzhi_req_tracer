"""Black-box HTTP/API attack probes against a real loopback server."""

from __future__ import annotations

import base64
import json
import os
import unittest
from pathlib import Path

from tests.fakes import CMAKE_SOURCE, FakePipeline, make_zip

from traceweave_platform.config import Limits

try:
    from ._support import AuditCase
except ImportError:  # direct execution
    from _support import AuditCase  # type: ignore[no-redef]


class HttpSurfaceTests(AuditCase):
    def test_security_headers_on_api_console_errors_and_server_banner(self) -> None:
        """@verifies TW-LLR-105
        @verifies TW-LLR-106
        """

        self.start()
        status, headers, raw = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("cache-control"), "no-store")
        self.assertEqual(headers.get("referrer-policy"), "no-referrer")
        self.assertEqual(headers.get("x-frame-options"), "DENY")
        self.assertIn("permissions-policy", headers)
        self.assertIsNone(headers.get("access-control-allow-origin"))
        server = headers.get("server", "")
        self.assertIn("TraceWeavePlatform", server)
        self.assertNotIn("Python", server)
        # Errors are JSON and carry the same baseline headers, never an HTML traceback.
        status, headers, raw = self.request("GET", "/api/does-not-exist")
        self.assertEqual(status, 404)
        self.assertIn("application/json", headers.get("content-type", ""))
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("cache-control"), "no-store")
        self.assertNotIn(b"Traceback", raw)
        # Console shell CSP is script-src 'self' with no inline script allowance.
        status, headers, raw = self.request("GET", "/")
        self.assertEqual(status, 200)
        csp = headers.get("content-security-policy", "")
        self.assertIn("default-src 'self'", csp)
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        # Studio needs inline scripts for its single-file Vite build but still denies framing/objects.
        pid = self.create_project()["id"]
        status, headers, raw = self.request("GET", f"/studio/{pid}/app.js")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertIn("object-src 'none'", headers.get("content-security-policy", ""))
        self.assertIn("frame-ancestors 'none'", headers.get("content-security-policy", ""))
        self.assertIn("javascript", headers.get("content-type", ""))

    def test_methods_are_rejected_without_cors(self) -> None:
        """@verifies TW-LLR-104"""

        self.start()
        for method in ("PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"):
            status, headers, _raw = self.request(method, "/api/projects")
            self.assertEqual(status, 405, method)
            self.assertIsNone(headers.get("access-control-allow-origin"), method)
            self.assertIsNone(headers.get("access-control-allow-methods"), method)
            if method != "HEAD":
                status2, _headers, _raw = self.request(method, "/api/projects")
                self.assertEqual(status2, 405, method)
        # POST to a GET-only route and POST to static hosting are refused.
        status, _headers, _raw = self.request("POST", "/api/health", {})
        self.assertEqual(status, 404)
        status, _headers, data, _raw = self.json_request("POST", "/studio/whatever", {})
        self.assertEqual(status, 405)
        self.assertEqual(data["error"]["details"]["allow"], ["GET"])
        status, _headers, data, _raw = self.json_request("POST", "/studio/whatever/index.html", {})
        self.assertEqual(status, 405)
        self.assertEqual(data["error"]["details"]["allow"], ["GET"])
        # A browser simple-request (text/plain) cannot create state.
        status, _headers, _raw = self.request(
            "POST", "/api/projects", raw_body=b'{"name":"csrf"}', headers={"Content-Type": "text/plain"}
        )
        self.assertEqual(status, 400)
        self.assertEqual(self.detail_count_projects(), 0)

    def detail_count_projects(self) -> int:
        status, _headers, data, raw = self.json_request("GET", "/api/projects")
        self.assertEqual(status, 200, raw[:200])
        return len(data["projects"])

    def test_static_traversal_variants_and_symlink_boundary(self) -> None:
        console = self.root / "console-audit"
        console.mkdir()
        (console / "index.html").write_text("<!doctype html><title>audit console</title>", encoding="utf-8")
        outside = self.root / "TOP-SECRET-OUTSIDE.txt"
        outside.write_text("TOP-SECRET-OUTSIDE", encoding="utf-8")
        os.symlink(outside, console / "leak.txt")
        os.symlink(self.root, console / "outside-dir")
        self.start(console_dir=console)
        pid = self.create_project()["id"]
        # Valid assets still work.
        self.assertEqual(self.request("GET", "/")[0], 200)
        self.assertEqual(self.request("GET", "/console/index.html")[0], 200)
        self.assertEqual(self.request("GET", f"/studio/{pid}/onboarding/note.txt")[0], 200)
        bad_paths = [
            "/%2e%2e/TOP-SECRET-OUTSIDE.txt",
            "/console/%2e%2e/TOP-SECRET-OUTSIDE.txt",
            "/console/%2e%2e%2fTOP-SECRET-OUTSIDE.txt",
            "/console/..%5cTOP-SECRET-OUTSIDE.txt",
            "/console/%252e%252e/TOP-SECRET-OUTSIDE.txt",
            "/console/%2e%2e%5c%2e%2e%5cTOP-SECRET-OUTSIDE.txt",
            "/console/index.html%00.css",
            "/console/%00",
            "/console/leak.txt",
            "/console/outside-dir/TOP-SECRET-OUTSIDE.txt",
            f"/studio/{pid}/onboarding/%2e%2e/%2e%2e/TOP-SECRET-OUTSIDE.txt",
            f"/studio/{pid}/onboarding/..%5c..%5cTOP-SECRET-OUTSIDE.txt",
            f"/studio/{pid}/onboarding/%252e%252e/TOP-SECRET-OUTSIDE.txt",
            f"/studio/{pid}/onboarding/note.txt%00.js",
            f"/studio/{pid}/onboarding/leak.txt",
            f"/studio/{pid}/onboarding/outside-dir/TOP-SECRET-OUTSIDE.txt",
        ]
        for path in bad_paths:
            status, headers, raw = self.request("GET", path)
            self.assertIn(status, (400, 404), f"{path}: {status}")
            self.assertNotIn(b"TOP-SECRET-OUTSIDE", raw, path)
            self.assertIsNone(headers.get("access-control-allow-origin"), path)

    def test_redirect_response_splitting_blocked(self) -> None:
        """@verifies TW-LLR-108"""

        self.start()
        # Raw request with percent-encoded CRLF inside the project id segment of the
        # /studio/{pid} -> index.html redirect.  Before the fix the decoded pid is
        # concatenated straight into the Location header.
        payload = (
            b"GET /studio/x%0d%0aX-Injected:%20yes%0d%0aSet-Cookie:%20a=b HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\nConnection: close\r\n\r\n"
        )
        raw = self.raw_http(payload)
        head = raw.split(b"\r\n\r\n", 1)[0]
        self.assertTrue(head.startswith(b"HTTP/1.1 302"), head[:120])
        lower = head.lower()
        self.assertNotIn(b"\r\nx-injected:", lower)
        self.assertNotIn(b"\r\nset-cookie:", lower)
        # Exactly one HTTP status line (no second response smuggled in).
        self.assertEqual(raw.count(b"HTTP/1.1 "), 1)
        location_lines = [line for line in head.split(b"\r\n") if line.lower().startswith(b"location:")]
        self.assertEqual(len(location_lines), 1, head)
        self.assertTrue(location_lines[0].endswith(b"/index.html"), location_lines[0])
        self.assertNotIn(b"\r", location_lines[0])
        self.assertNotIn(b"\n", location_lines[0])

    def test_redirect_non_ascii_and_space_pid_is_percent_encoded(self) -> None:
        """@verifies TW-LLR-108"""

        self.start()
        # A non-Latin1 decoded pid used to raise UnicodeEncodeError inside send_header.
        raw = self.raw_http(
            "GET /studio/%E4%B8%AD%E6%96%87 HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n".encode("ascii")
        )
        head = raw.split(b"\r\n\r\n", 1)[0]
        self.assertEqual(raw.count(b"HTTP/1.1 "), 1, raw[:400])
        self.assertTrue(head.startswith(b"HTTP/1.1 302"), head[:200])
        location_lines = [line for line in head.split(b"\r\n") if line.lower().startswith(b"location:")]
        self.assertEqual(len(location_lines), 1, head)
        self.assertEqual(location_lines[0], b"Location: /studio/%E4%B8%AD%E6%96%87/index.html")
        # Space must be encoded too; it must not create an invalid/extra header.
        raw = self.raw_http(b"GET /studio/a%20b HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        head = raw.split(b"\r\n\r\n", 1)[0]
        self.assertTrue(head.startswith(b"HTTP/1.1 302"))
        self.assertIn(b"Location: /studio/a%20b/index.html", head)

    def test_json_content_type_malformed_utf8_and_body_limit(self) -> None:
        """@verifies TW-LLR-104
        @verifies TW-LLR-109
        """

        self.start(limits=Limits(max_body_bytes=256, max_upload_bytes=200))
        cases = [
            (b'{"name":"ok"}', {"Content-Type": "text/plain"}, 400),
            (b'{"name":"ok"}', {"Content-Type": "application/json; charset=utf-8"}, 201),
            (b"{not json", {}, 400),
            (b"[]", {}, 400),
            (b"", {}, 400),
            (b'{"name":"\xff"}', {}, 400),
            (b'{"name":"' + b"x" * 300 + b'"}', {}, 413),
        ]
        for raw, headers, expected in cases:
            status, _hdrs, _raw = self.request("POST", "/api/projects", raw_body=raw, headers=headers)
            self.assertEqual(status, expected, (raw[:60], headers, _raw[:200]))
        # The oversized request must not create anything or reuse a desynchronised connection.
        self.assertEqual(self.detail_count_projects(), 1)

    def test_lone_surrogate_and_deeply_nested_json_are_client_errors(self) -> None:
        """@verifies TW-LLR-104"""

        self.start()
        # Valid JSON escape for an unpaired surrogate: decodes to str, but cannot be
        # UTF-8 encoded for SQLite.  It must be a 400, never a 500.
        status, _headers, data, raw = self.json_request("POST", "/api/projects", raw_body=b'{"name":"\\ud800"}')
        self.assertEqual(status, 400, raw[:300])
        self.assertEqual(data["error"]["code"], "VALIDATION_ERROR")
        # Unpaired surrogate hidden inside a nested value / key must also be rejected cleanly.
        for payload in (
            b'{"name":"ok","description":"\\udfff"}',
            b'{"name":"ok","actor":"\\ud800"}',
        ):
            status, _headers, _data, raw = self.json_request("POST", "/api/projects", raw_body=payload)
            self.assertEqual(status, 400, raw[:300])
        # Deeply nested array triggers RecursionError in the C JSON decoder at some depth.
        nested = b'{"name":' + b"[" * 200000 + b"]" * 200000 + b"}"
        status, _headers, data, raw = self.json_request("POST", "/api/projects", raw_body=nested)
        self.assertEqual(status, 400, raw[:300])
        self.assertEqual(data["error"]["code"], "VALIDATION_ERROR")
        self.assertEqual(self.detail_count_projects(), 0)

    def test_duplicate_content_length_and_chunked_requests_rejected(self) -> None:
        """@verifies TW-LLR-109"""

        self.start()
        valid_body = b'{"name":"dup"}'
        raw = self.raw_http(
            b"POST /api/projects HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
            b"Content-Length: "
            + str(len(valid_body)).encode("ascii")
            + b"\r\nContent-Length: 99\r\n\r\n"
            + valid_body
            + b"GET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n"
        )
        self.assertTrue(raw.startswith(b"HTTP/1.1 400"), raw[:200])
        self.assertIn(b"connection: close", raw.lower())
        self.assertEqual(raw.count(b"HTTP/1.1 "), 1)
        self.assertEqual(self.detail_count_projects(), 0)
        chunked = self.raw_http(
            b"POST /api/projects HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
            b"Transfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n"
        )
        self.assertTrue(chunked.startswith(b"HTTP/1.1 400"), chunked[:200])
        self.assertIn(b"connection: close", chunked.lower())
        self.assertEqual(chunked.count(b"HTTP/1.1 "), 1)
        self.assertEqual(self.detail_count_projects(), 0)

    def test_get_with_declared_body_does_not_desync_connection(self) -> None:
        """@verifies TW-LLR-109"""

        self.start()
        smuggled = b"GET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
        raw = self.raw_http(
            b"GET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: "
            + str(len(smuggled)).encode("ascii")
            + b"\r\n\r\n"
            + smuggled
        )
        self.assertEqual(raw.count(b"HTTP/1.1 "), 1, raw[:500])
        self.assertTrue(raw.startswith(b"HTTP/1.1 400"), raw[:200])
        self.assertIn(b"connection: close", raw.lower())
        # A normal pipelined GET without a declared body may still yield two responses.
        plain = b"GET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\nGET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
        out = self.raw_http(plain)
        self.assertEqual(out.count(b"HTTP/1.1 200"), 2, out[:300])

    def test_query_pollution_and_download_headers_are_safe(self) -> None:
        """@verifies TW-LLR-117"""

        self.start()
        ctx = self.prepare_active()
        pid, eid = ctx["pid"], ctx["evidenceRevisionId"]
        base = f"/api/projects/{pid}/evidence-revisions/{eid}/model"
        # First value wins; the response is always one of the allowed fixed kinds.
        status, _headers, data, raw = self.json_request("GET", base + "?kind=base&kind=hierarchy")
        self.assertEqual(status, 200, raw[:100])
        self.assertNotIn("hierarchy", data)
        status, _headers, data, raw = self.json_request("GET", base + "?kind=hierarchy&kind=base")
        self.assertEqual(status, 200)
        self.assertEqual(set(data.keys()), {"schemaVersion", "generatedAt", "requirements", "links"})
        status, _headers, err, raw = self.json_request("GET", base + "?kind=../../etc/passwd")
        self.assertEqual(status, 400)
        self.assertEqual(err["error"]["code"], "VALIDATION_ERROR")
        # download parameter: first wins, only a fixed generated filename appears.
        status, headers, raw = self.request("GET", base + "?download=1&download=0")
        self.assertEqual(status, 200)
        cd = headers.get("content-disposition", "")
        self.assertEqual(cd, f'attachment; filename="traceweave-{eid}-extended.json"')
        self.assertRegex(cd, r'^[A-Za-z0-9 ;=._"-]+$')
        status, headers, raw = self.request("GET", base + "?download=%0d%0aX-Injected:%201")
        self.assertEqual(status, 200)
        self.assertNotIn("x-injected", headers)
        # Audit limit is clamped and malformed values are 400s.
        status, _headers, data, raw = self.json_request("GET", f"/api/projects/{pid}/audit?limit=1&limit=50")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["audit"]), 1)
        for q, want_len in (("limit=0", 1), ("limit=-3", 1), ("limit=999999", 10)):
            status, _headers, data, raw = self.json_request("GET", f"/api/projects/{pid}/audit?{q}")
            self.assertEqual(status, 200, raw[:200])
            self.assertLessEqual(len(data["audit"]), 500)
            if q != "limit=999999":
                self.assertEqual(len(data["audit"]), want_len)
        status, _headers, err, raw = self.json_request("GET", f"/api/projects/{pid}/audit?limit=abc")
        self.assertEqual(status, 400)
        status, _headers, err, raw = self.json_request("GET", f"/api/projects/{pid}/audit?limit=" + "9" * 5000)
        self.assertEqual(status, 400)
        # Studio download header also uses fixed names only.
        status, headers, raw = self.request("GET", f"/studio/{pid}/trace-model.json?download=1")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("content-disposition"), f'attachment; filename="{pid}-trace-model.json"')

    def test_errors_and_failed_jobs_do_not_leak_paths_tracebacks_or_details(self) -> None:
        """@verifies TW-LLR-105
        @verifies TW-LLR-120
        """

        self.start()
        root_str = str(self.root).encode()
        probes = [
            ("GET", "/api/projects/prj_missing", None),
            ("POST", "/api/projects", {"name": "x", "idPattern": "(?P<bad"}),
            ("POST", "/api/projects/prj_missing/evidence-builds", {}),
            ("GET", "/api/projects/prj_missing/audit?limit=abc", None),
        ]
        for method, path, body in probes:
            if body is None:
                status, _headers, _data, raw = self.json_request(method, path)
            else:
                status, _headers, _data, raw = self.json_request(method, path, body)
            self.assertGreaterEqual(status, 400)
            self.assertNotIn(b"Traceback", raw)
            self.assertNotIn(root_str, raw)
            self.assertNotIn(b"/Users/", raw)
        # An unexpected pipeline exception becomes a generic message in the job and
        # audit, not the exception text (which here deliberately contains a path).
        self.fake.scan_error = RuntimeError("boom " + str(self.root / "private-source"))
        pid = self.create_project()["id"]
        status, _headers, data, raw = self.upload_archive(pid, make_zip(CMAKE_SOURCE))
        self.assertEqual(status, 202)
        job = self.wait_job(data["job"]["id"])
        self.assertEqual(job["status"], "failed")
        self.assertEqual(job["error"], "内部错误：作业执行失败（服务端已记录日志）")
        self.assertNotIn(b"private-source", raw)
        detail_raw = json.dumps(self.detail(pid), ensure_ascii=False).encode()
        self.assertNotIn(b"private-source", detail_raw)
        self.assertNotIn(b"Traceback", detail_raw)
        # Synchronous validator exceptions are similarly generic.
        self.fake.scan_error = None
        self.fake.validate_error = RuntimeError("validator exploded " + str(self.root / "secret"))
        status, _headers, err, raw = self.json_request(
            "POST", f"/api/projects/{pid}/requirement-snapshots",
            {"label": "x", "files": {r: {"content": "id,title,text\n"} for r in ("top", "high", "low", "links")}},
        )
        self.assertEqual(status, 500, raw[:200])
        self.assertEqual(err["error"]["message"], "需求校验内部错误")
        self.assertNotIn(b"secret", raw)
        self.assertNotIn(b"Traceback", raw)

    def test_cross_project_idor_matrix_all_404_and_state_unchanged(self) -> None:
        """@verifies TW-LLR-105"""

        self.start()
        a = self.prepare_active("项目 A")
        b = self.create_project("项目 B")
        pid_a, pid_b = a["pid"], b["id"]
        # Give B its own ready source and snapshot so explicit-ID build checks reach
        # the ownership comparison rather than an earlier prerequisite 409.
        self.import_source_ok(pid_b, make_zip(CMAKE_SOURCE))
        self.import_snapshot_ok(pid_b)
        before_b = self.detail(pid_b)
        attacks = [
            ("GET", f"/api/projects/{pid_b}/source-revisions/{a['sourceRevisionId']}", None),
            ("GET", f"/api/projects/{pid_b}/requirement-snapshots/{a['requirementSnapshotId']}", None),
            ("GET", f"/api/projects/{pid_b}/evidence-revisions/{a['evidenceRevisionId']}", None),
            ("GET", f"/api/projects/{pid_b}/evidence-revisions/{a['evidenceRevisionId']}/model?kind=base", None),
            ("GET", f"/api/projects/{pid_b}/evidence-revisions/{a['evidenceRevisionId']}/diff/{a['evidenceRevisionId']}", None),
            ("POST", f"/api/projects/{pid_b}/requirement-snapshots/{a['requirementSnapshotId']}/activate", {}),
            ("POST", f"/api/projects/{pid_b}/evidence-revisions/{a['evidenceRevisionId']}/activate", {}),
            ("POST", f"/api/projects/{pid_b}/evidence-builds", {"sourceRevisionId": a["sourceRevisionId"]}),
            ("POST", f"/api/projects/{pid_b}/evidence-builds", {"sourceRevisionId": a["sourceRevisionId"], "requirementSnapshotId": a["requirementSnapshotId"]}),
        ]
        detail_b = self.detail(pid_b)
        own_src = detail_b["sourceRevisions"][0]["id"]
        attacks.append(("POST", f"/api/projects/{pid_b}/evidence-builds", {"sourceRevisionId": own_src, "requirementSnapshotId": a["requirementSnapshotId"]}))
        for method, path, body in attacks:
            if body is None:
                status, _headers, data, raw = self.json_request(method, path)
            else:
                status, _headers, data, raw = self.json_request(method, path, body)
            self.assertEqual(status, 404, (method, path, raw[:200]))
            self.assertEqual(data["error"]["code"], "NOT_FOUND", (method, path))
        # A's active pointer and B's full state must be unchanged by rejected attacks.
        self.assertEqual(self.detail(pid_b), before_b)
        self.assertEqual(self.detail(pid_a)["active"]["evidenceRevisionId"], a["evidenceRevisionId"])
        status, _headers, stat, raw = self.json_request("GET", f"/studio/{pid_b}/trace-model.json")
        self.assertEqual(status, 404)
        self.assertEqual(stat["error"]["code"], "NO_ACTIVE_EVIDENCE")


if __name__ == "__main__":
    unittest.main()
