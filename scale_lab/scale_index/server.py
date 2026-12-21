"""Local read-only JSON API for the scale index prototype (stdlib only).

Binding is loopback-only by default.  The server has no write endpoint: every
query object opens the built SQLite file with ``mode=ro&immutable=1``.
"""

from __future__ import annotations

import json
import mimetypes
import re
import sys
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .db import IndexError_, ScaleIndex

_REQ_ROUTE = re.compile(r"^/api/requirement/([^/]+)(?:/(neighbors|code-locations|paths|ancestors|descendants))?$")
_CODE_ROUTE = re.compile(r"^/api/code/([^/]+)$")


def _qs(query: dict[str, list[str]], key: str, default: str | None = None) -> str | None:
    vals = query.get(key)
    return vals[-1] if vals else default


class ScaleServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, addr: tuple[str, int], db_path: str, source_path: str | None, static_dir: str | None, verbose: bool = False):
        self.db_path = str(Path(db_path).resolve())
        self.source_path = str(Path(source_path).resolve()) if source_path else None
        self.static_dir = Path(static_dir).resolve() if static_dir else None
        self.verbose = verbose
        # Fail fast if the index is missing, corrupt, or stale.
        probe = ScaleIndex(self.db_path, source_path=self.source_path)
        self.startup_info = probe.info()
        probe.close()
        super().__init__(addr, ScaleRequestHandler)


class ScaleRequestHandler(BaseHTTPRequestHandler):
    server: ScaleServer
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        if self.server.verbose:
            super().log_message(fmt, *args)

    # -- response helpers ------------------------------------------------------
    def _send_bytes(self, status: int, body: bytes, content_type: str, extra_headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload: Any) -> None:
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send_bytes(status, raw, "application/json; charset=utf-8")

    def _error(self, status: int, code: str, message: str) -> None:
        self._json(status, {"error": {"code": code, "message": message}})

    # -- routing ---------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        t0 = time.perf_counter_ns()
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        query = parse_qs(parsed.query, keep_blank_values=True)
        if path.startswith("/api/"):
            try:
                self._handle_api(path, query)
            except IndexError_ as exc:
                self._error(400, "bad_request", str(exc))
            except (BrokenPipeError, ConnectionResetError):
                return
            except Exception as exc:  # pragma: no cover - defensive boundary
                traceback.print_exc(file=sys.stderr)
                try:
                    self._error(500, "internal_error", f"{type(exc).__name__}: {exc}")
                except (BrokenPipeError, ConnectionResetError):
                    return
        else:
            self._serve_static(path)
        if self.server.verbose:
            ms = (time.perf_counter_ns() - t0) / 1e6
            sys.stderr.write(f"{self.command} {self.path} -> {getattr(self, '_last_status', '?')} {ms:.2f}ms\n")

    do_HEAD = do_GET

    def _handle_api(self, path: str, query: dict[str, list[str]]) -> None:
        if path == "/api/health":
            self._json(200, {"ok": True, **self.server.startup_info})
            return
        if not path.startswith("/api/requirement/") and not path.startswith("/api/code/"):
            idx = self._open()
            try:
                if path == "/api/search":
                    res = idx.search(
                        _qs(query, "q", "") or "",
                        levels=_qs(query, "levels"),
                        status=_qs(query, "status", "all"),
                        page=_qs(query, "page", "0") or "0",
                        page_size=_qs(query, "pageSize", _qs(query, "page_size", "50")) or "50",
                        scope=_qs(query, "scope", "all") or "all",
                        sort=_qs(query, "sort", "relevance") or "relevance",
                    )
                    self._json(200, res)
                    return
                if path == "/api/facets":
                    self._json(200, idx.facets(_qs(query, "q", "") or ""))
                    return
                self._json(404, {"error": {"code": "not_found", "message": f"unknown endpoint: {path}"}})
            finally:
                idx.close()
            return
        m = _CODE_ROUTE.match(path)
        if m:
            idx = self._open()
            try:
                uid = m.group(1)
                row = idx.conn.execute(
                    "SELECT uid,requirement_id,file,symbol,signature,anchor_line,tag_line,end_line,status FROM code_locations WHERE uid=?",
                    (uid,),
                ).fetchone()
                if row is None:
                    self._json(404, {"error": {"code": "not_found", "message": f"code location not found: {uid}"}})
                else:
                    self._json(200, dict(row))
            finally:
                idx.close()
            return
        m = _REQ_ROUTE.match(path)
        if not m:
            self._json(404, {"error": {"code": "not_found", "message": f"unknown endpoint: {path}"}})
            return
        rid, action = m.group(1), m.group(2)
        idx = self._open()
        try:
            if action is None:
                detail = idx.get_requirement(rid)
                if detail is None:
                    self._not_found_id(rid)
                    return
                self._json(200, detail)
                return
            if action == "neighbors":
                res = idx.neighbors(rid, _qs(query, "direction", "downstream") or "downstream",
                                    _qs(query, "page", "0") or "0",
                                    _qs(query, "pageSize", _qs(query, "page_size", "25")) or "25")
                if res is None:
                    self._not_found_id(rid)
                else:
                    self._json(200, res)
                return
            if action == "code-locations":
                res = idx.code_locations(rid, _qs(query, "page", "0") or "0",
                                         _qs(query, "pageSize", _qs(query, "page_size", "25")) or "25")
                if res is None:
                    self._not_found_id(rid)
                else:
                    self._json(200, res)
                return
            if action == "paths":
                res = idx.paths(rid, _qs(query, "direction", "up") or "up",
                                _qs(query, "limit", "10") or "10",
                                _qs(query, "maxDepth", _qs(query, "max_depth", "8")) or "8")
                if res is None:
                    self._not_found_id(rid)
                else:
                    self._json(200, res)
                return
            if action in ("ancestors", "descendants"):
                res = idx.reach_counts(rid, "upstream" if action == "ancestors" else "downstream")
                if res is None:
                    self._not_found_id(rid)
                else:
                    self._json(200, res)
                return
            self._json(404, {"error": {"code": "not_found", "message": f"unknown action: {action}"}})
        finally:
            idx.close()

    def _not_found_id(self, rid: str) -> None:
        self._json(404, {"error": {"code": "not_found", "message": f"requirement not found: {rid}"}})

    def _open(self) -> ScaleIndex:
        return ScaleIndex(self.server.db_path, source_path=self.server.source_path)

    def _serve_static(self, path: str) -> None:
        static = self.server.static_dir
        if static is None:
            self._json(404, {"error": {"code": "not_found", "message": "static UI not configured; use --static-dir scale_lab/prototype"}})
            return
        rel = path.lstrip("/") or "index.html"
        target = (static / rel).resolve()
        try:
            target.relative_to(static)
        except ValueError:
            self._error(403, "forbidden", "path escapes static directory")
            return
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            self._error(404, "not_found", f"static file not found: {rel}")
            return
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or target.suffix in (".js", ".css", ".json", ".html"):
            ctype += "; charset=utf-8"
        self._send_bytes(200, target.read_bytes(), ctype)


def serve(db_path: str, source_path: str | None = None, host: str = "127.0.0.1", port: int = 8765,
          static_dir: str | None = None, verbose: bool = False) -> None:
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("refusing to bind non-loopback address: this prototype API has no authentication")
    httpd = ScaleServer((host, port), db_path, source_path, static_dir, verbose=verbose)
    info = httpd.startup_info
    print(f"SSY TraceWeave scale-lab API listening on http://{host}:{httpd.server_port}/", flush=True)
    print(f"  index: {httpd.db_path} ({info['dbBytes']} bytes) tokenizer={info['tokenizer']} source_sha256={str(info['sourceSha256'])[:16]}…", flush=True)
    if static_dir:
        print(f"  prototype UI: http://{host}:{httpd.server_port}/  (static dir {static_dir})", flush=True)
    else:
        print("  no --static-dir given: API only", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down", flush=True)
    finally:
        httpd.server_close()
