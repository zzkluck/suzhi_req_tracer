"""Standard-library ThreadingHTTPServer front end for the platform service."""

from __future__ import annotations

import html
import json
import logging
import mimetypes
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, quote, unquote, urlsplit

from .errors import NotFoundError, PlatformError, ValidationError
from .service import PlatformService

logger = logging.getLogger("traceweave_platform.server")

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
_CONSOLE_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; object-src 'none'; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
_STUDIO_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; object-src 'none'; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
_HTML_CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
_STUDIO_MODEL_NAMES = {
    "trace-model.json",
    "trace-model.extended.json",
    "hierarchy-model.json",
    "hierarchy-demo.json",
}
_MIME_OVERRIDES = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".map": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".ico": "image/x-icon",
    ".webp": "image/webp",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".wasm": "application/wasm",
    ".pdf": "application/pdf",
}


def _mime_for(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in _MIME_OVERRIDES:
        return _MIME_OVERRIDES[suffix]
    guessed, _encoding = mimetypes.guess_type(str(path))
    if guessed:
        if guessed.startswith("text/"):
            return guessed + "; charset=utf-8"
        return guessed
    return "application/octet-stream"


def _console_dir(service: PlatformService) -> Path:
    configured = service.config.console_dir
    if configured is not None:
        return Path(configured)
    return Path(__file__).resolve().parent.parent / "console"


def _studio_dir(service: PlatformService) -> Path:
    configured = service.config.studio_dist
    if configured is not None:
        return Path(configured)
    return Path.cwd() / "studio" / "dist"


def _resolve_static(root: Path, rel_parts: list[str]) -> Optional[Path]:
    """Resolve a URL path under ``root``; None for any escape or missing file."""

    parts = list(rel_parts) or ["index.html"]
    for part in parts:
        if part in ("", ".", "..") or "/" in part or "\\" in part or "\x00" in part or "\r" in part or "\n" in part:
            return None
    try:
        root_resolved = root.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not root_resolved.is_dir():
        return None
    candidate = root_resolved.joinpath(*parts).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError:
        return None
    if not candidate.is_file():
        return None
    return candidate


class PlatformHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], service: PlatformService) -> None:
        self.service = service
        super().__init__(server_address, PlatformHandler)


class PlatformHandler(BaseHTTPRequestHandler):
    server_version = "TraceWeavePlatform"
    sys_version = ""
    timeout = 30
    protocol_version = "HTTP/1.1"

    # -- plumbing ----------------------------------------------------------

    @property
    def service(self) -> PlatformService:
        server = self.server
        assert isinstance(server, PlatformHTTPServer)
        return server.service

    def log_message(self, fmt: str, *args: Any) -> None:
        logger.debug("%s - %s", self.address_string(), fmt % args)

    def _send(
        self,
        status: int,
        body: bytes,
        content_type: str,
        *,
        headers: Optional[dict[str, str]] = None,
        csp: Optional[str] = None,
    ) -> None:
        """Write a response with baseline security headers and no CORS headers.

        @satisfies TW-LLR-104
        @satisfies TW-LLR-106
        """

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in _SECURITY_HEADERS.items():
            self.send_header(key, value)
        if csp:
            self.send_header("Content-Security-Policy", csp)
        if headers:
            for key, value in headers.items():
                self.send_header(key, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD" and body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _send_json(
        self,
        status: int,
        value: Any,
        *,
        headers: Optional[dict[str, str]] = None,
        cache_control: str = "no-store",
    ) -> None:
        """Serialize JSON as data with ``Cache-Control: no-store`` by default.

        Model and project text remain JSON strings; they are never interpreted
        as HTML or executable content.

        @satisfies TW-LLR-106
        @satisfies TW-LLR-114
        """

        body = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        merged = {"Cache-Control": cache_control}
        if headers:
            merged.update(headers)
        self._send(status, body, "application/json; charset=utf-8", headers=merged)

    def _send_error(
        self,
        status: int,
        code: str,
        message: str,
        *,
        details: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
    ) -> None:
        """Emit the unified JSON error envelope for every 4xx/5xx response.

        @satisfies TW-LLR-105
        """

        err: dict[str, Any] = {"code": code, "message": message}
        if details:
            err["details"] = details
        self._send_json(status, {"error": err}, headers=headers)

    def _send_platform_error(self, exc: PlatformError) -> None:
        """Map a typed platform error onto the stable HTTP status/code envelope.

        Only the user-facing message and structured details cross the boundary;
        tracebacks and data-directory paths are never serialized here.

        @satisfies TW-LLR-105
        @satisfies TW-LLR-120
        """

        self._send_error(exc.status, exc.code, exc.message, details=exc.details)

    def _send_html(self, status: int, title: str, message: str, *, csp: str = _HTML_CSP, headers: Optional[dict[str, str]] = None) -> None:
        """Send an escaped, script-free offline HTML page with security headers.

        @satisfies TW-LLR-106
        @satisfies TW-LLR-111
        """

        body = (
            "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>{html.escape(title)}</title>"
            "<style>body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;margin:0;background:#11161f;color:#e6edf7}"
            "main{max-width:640px;margin:12vh auto;padding:32px;background:#1a2230;border:1px solid #324056;border-radius:12px}"
            "h1{font-size:20px;margin:0 0 12px}p{line-height:1.7;color:#b8c4d6}a{color:#7cc4ff}</style></head>"
            f"<body><main><h1>{html.escape(title)}</h1><p>{html.escape(message)}</p>"
            "<p><a href=\"/\">返回项目中心</a></p></main></body></html>"
        ).encode("utf-8")
        merged = {"Cache-Control": "no-store"}
        if headers:
            merged.update(headers)
        self._send(status, body, "text/html; charset=utf-8", headers=merged, csp=csp)

    def _send_file(self, path: Path, *, csp: str, cache_control: str) -> None:
        """Serve a static file with MIME type, security headers and cache policy.

        @satisfies TW-LLR-106
        """

        try:
            data = path.read_bytes()
        except OSError:
            raise NotFoundError("静态资源不存在") from None
        self._send(200, data, _mime_for(path), headers={"Cache-Control": cache_control}, csp=csp)

    def _redirect(self, location: str) -> None:
        """Send a 302 after rejecting CR/LF/NUL that could split the Location header.

        @satisfies TW-LLR-108
        """

        # Defence in depth: this handler only emits internal Locations, but never
        # allow decoded URL data to smuggle CR/LF/NUL into the response headers.
        if any(ch in location for ch in "\r\n\x00"):
            raise ValidationError("重定向地址非法")
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        for key, value in _SECURITY_HEADERS.items():
            self.send_header(key, value)
        self.end_headers()

    def _read_json(self, *, allow_empty: bool = False) -> dict[str, Any]:
        """Read one JSON object with strict Content-Type, framing and size checks.

        Rejects ambiguous Content-Length/Transfer-Encoding and malformed,
        non-UTF-8, non-object, surrogate-bearing or over-deep/oversized bodies
        as 4xx errors (413 above the configured limit), never as a 500.

        @satisfies TW-LLR-104
        @satisfies TW-LLR-109
        """

        ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype != "application/json":
            # The request body (if any) was not consumed; do not reuse the connection.
            self.close_connection = True
            raise ValidationError("Content-Type 必须为 application/json")
        transfer_encoding = ", ".join(
            value.strip().lower() for value in (self.headers.get_all("Transfer-Encoding") or [])
        )
        if transfer_encoding and transfer_encoding != "identity":
            self.close_connection = True
            raise ValidationError("不支持分块传输的请求体，请提供 Content-Length")
        content_lengths = self.headers.get_all("Content-Length") or []
        if len(content_lengths) > 1:
            # Multiple Content-Length fields are a classic smuggling vector.
            self.close_connection = True
            raise ValidationError("Content-Length 无效")
        raw_length = content_lengths[0] if content_lengths else None
        if raw_length is None or raw_length.strip() == "":
            length = 0
        else:
            try:
                length = int(raw_length.strip())
            except ValueError:
                self.close_connection = True
                raise ValidationError("Content-Length 无效") from None
            if length < 0:
                self.close_connection = True
                raise ValidationError("Content-Length 无效")
        if length > self.service.config.limits.max_body_bytes:
            # Do not drain an oversized body; close the connection after replying.
            self.close_connection = True
            raise PlatformError(
                f"请求体超过大小上限（最多 {self.service.config.limits.max_body_bytes} 字节）",
                code="PAYLOAD_TOO_LARGE",
                status=413,
                details={"limit": self.service.config.limits.max_body_bytes},
            )
        raw = self.rfile.read(length) if length else b""
        if len(raw) != length:
            self.close_connection = True
            raise ValidationError("请求体不完整")
        if not raw:
            if allow_empty:
                return {}
            raise ValidationError("请求体不能为空")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise ValidationError("请求体必须是 UTF-8 编码的 JSON") from None
        try:
            value = json.loads(text)
        except (ValueError, RecursionError):
            raise ValidationError("请求体不是有效的 JSON") from None
        if not isinstance(value, dict):
            raise ValidationError("请求体必须是 JSON 对象")
        # Reject unpaired surrogates and non-finite numbers up front: they cannot
        # be stored as UTF-8 or rendered as strict JSON and must be client errors.
        try:
            json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (UnicodeEncodeError, ValueError, RecursionError):
            raise ValidationError("请求体包含无法编码的 Unicode 字符或非有限数值") from None
        return value

    # -- dispatch ----------------------------------------------------------

    def _segments_and_query(self) -> tuple[list[str], dict[str, list[str]]]:
        """Split and percent-decode the URL path into segments plus query values.

        The decoded values are untrusted; redirects re-encode the pid segment.

        @satisfies TW-LLR-108
        """

        split = urlsplit(self.path)
        segments = [unquote(part) for part in split.path.split("/") if part != ""]
        return segments, parse_qs(split.query, keep_blank_values=True)

    def _reject_declared_body_on_get(self) -> bool:
        """A GET/HEAD-like body would be left unread and desynchronise keep-alive.

        @satisfies TW-LLR-109
        """

        transfer_encoding = ", ".join(
            value.strip().lower() for value in (self.headers.get_all("Transfer-Encoding") or [])
        )
        content_lengths = self.headers.get_all("Content-Length") or []
        has_body = len(content_lengths) > 1 or bool(transfer_encoding and transfer_encoding != "identity")
        if len(content_lengths) == 1:
            try:
                has_body = has_body or int(content_lengths[0].strip()) > 0
            except ValueError:
                has_body = True
        if not has_body:
            return False
        self.close_connection = True
        self._send_error(400, "VALIDATION_ERROR", "GET 请求不支持请求体")
        return True

    def do_GET(self) -> None:  # noqa: N802
        """Handle read-only routes; map failures to JSON envelopes or generic 500.

        @satisfies TW-LLR-105
        @satisfies TW-LLR-117
        @satisfies TW-LLR-120
        """

        try:
            if self._reject_declared_body_on_get():
                return
            segments, query = self._segments_and_query()
            if segments and segments[0] == "api":
                self._handle_api_get(segments, query)
            elif segments and segments[0] == "studio":
                self._handle_studio_get(segments, query)
            else:
                self._handle_console_get(segments)
        except PlatformError as exc:
            self._send_platform_error(exc)
        except Exception:
            logger.exception("unhandled error for GET %s", urlsplit(self.path).path)
            try:
                self._send_error(500, "INTERNAL_ERROR", "服务器内部错误")
            except OSError:
                pass

    def do_POST(self) -> None:  # noqa: N802
        """Handle JSON-only POST routes; static hosting is 405 and failures are generic.

        @satisfies TW-LLR-104
        @satisfies TW-LLR-105
        @satisfies TW-LLR-120
        """

        try:
            segments, _query = self._segments_and_query()
            if not (segments and segments[0] == "api"):
                if segments and segments[0] == "studio":
                    self.close_connection = True
                    raise PlatformError("静态托管不支持 POST", code="METHOD_NOT_ALLOWED", status=405, details={"allow": ["GET"]})
                raise NotFoundError("接口不存在")
            self._handle_api_post(segments)
        except PlatformError as exc:
            self._send_platform_error(exc)
        except Exception:
            logger.exception("unhandled error for POST %s", urlsplit(self.path).path)
            self.close_connection = True
            try:
                self._send_error(500, "INTERNAL_ERROR", "服务器内部错误")
            except OSError:
                pass

    def _method_not_allowed(self) -> None:
        """Return 405 METHOD_NOT_ALLOWED without CORS headers and close the connection.

        @satisfies TW-LLR-104
        """

        self.close_connection = True
        try:
            self._send_error(
                405,
                "METHOD_NOT_ALLOWED",
                "不支持的 HTTP 方法",
                headers={"Allow": "GET, POST"},
            )
        except OSError:
            pass

    def do_PUT(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def do_PATCH(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def do_DELETE(self) -> None:  # noqa: N802
        self._method_not_allowed()

    def do_OPTIONS(self) -> None:  # noqa: N802
        """Reject CORS preflight: no Access-Control-* headers are ever emitted.

        @satisfies TW-LLR-104
        """

        # Deliberately no CORS headers: the API is same-origin only.
        self._method_not_allowed()

    def do_HEAD(self) -> None:  # noqa: N802
        self._method_not_allowed()

    # -- API GET -----------------------------------------------------------

    def _handle_api_get(self, segments: list[str], query: dict[str, list[str]]) -> None:
        """Dispatch read-only GET API routes, including audit/model/coverage queries.

        @satisfies TW-LLR-107
        @satisfies TW-LLR-117
        @satisfies TW-LLR-118
        """

        service = self.service
        if segments == ["api", "health"]:
            self._send_json(200, service.health())
            return
        if segments == ["api", "projects"]:
            self._send_json(200, service.list_projects())
            return
        if len(segments) == 3 and segments[:2] == ["api", "projects"]:
            self._send_json(200, service.project_detail(segments[2]))
            return
        if len(segments) == 3 and segments[:2] == ["api", "jobs"]:
            self._send_json(200, service.get_job(segments[2]))
            return
        if len(segments) == 4 and segments[:2] == ["api", "projects"] and segments[3] == "audit":
            limit = 50
            raw_limit = query.get("limit", [None])[0]
            if raw_limit is not None:
                try:
                    limit = int(raw_limit)
                except ValueError:
                    raise ValidationError("limit 必须是整数") from None
            self._send_json(200, service.get_audit(segments[2], limit))
            return
        if len(segments) == 5 and segments[:2] == ["api", "projects"] and segments[3] == "source-revisions":
            self._send_json(200, service.get_source_revision(segments[2], segments[4]))
            return
        if len(segments) == 5 and segments[:2] == ["api", "projects"] and segments[3] == "evidence-revisions":
            self._send_json(200, service.get_evidence_revision(segments[2], segments[4]))
            return
        if len(segments) == 4 and segments[:2] == ["api", "projects"] and segments[3] == "verification-reports":
            self._send_json(200, service.list_verification_reports(segments[2]))
            return
        if len(segments) == 5 and segments[:2] == ["api", "projects"] and segments[3] == "verification-reports":
            self._send_json(200, service.get_verification_report(segments[2], segments[4]))
            return
        if (
            len(segments) == 7
            and segments[:2] == ["api", "projects"]
            and segments[3] == "evidence-revisions"
            and segments[5] == "diff"
        ):
            pid, from_id, to_id = segments[2], segments[4], segments[6]
            self._send_json(200, service.diff_evidence(pid, from_id, to_id))
            return
        if (
            len(segments) == 6
            and segments[:2] == ["api", "projects"]
            and segments[3] == "evidence-revisions"
            and segments[5] == "coverage"
        ):
            pid, eid = segments[2], segments[4]
            allowed = ["view", "q", "level", "limit", "offset"]
            unknown_params = sorted(set(query) - set(allowed))
            if unknown_params:
                raise ValidationError(
                    "不支持的查询参数：" + ", ".join(unknown_params),
                    details={"allowed": allowed, "unknown": unknown_params},
                )
            for key in allowed:
                if key in query and len(query[key]) != 1:
                    raise ValidationError(
                        f"查询参数 {key} 只能提供一个值",
                        details={"parameter": key, "reason": "DUPLICATE_PARAMETER"},
                    )
            view_value = query.get("view", ["all"])[0]
            q_value = query.get("q", [""])[0]
            level_value = query.get("level", [None])[0]
            limit_value = 100
            offset_value = 0
            for name in ("limit", "offset"):
                raw_value = query.get(name, [None])[0]
                if raw_value is None:
                    continue
                if not re.fullmatch(r"-?[0-9]{1,9}", raw_value):
                    raise ValidationError(
                        f"{name} 必须是整数",
                        details={"parameter": name, "reason": "INVALID_" + name.upper()},
                    )
                if name == "limit":
                    limit_value = int(raw_value)
                else:
                    offset_value = int(raw_value)
            self._send_json(
                200,
                service.coverage_workbench(
                    pid,
                    eid,
                    view=view_value,
                    query=q_value,
                    level=level_value,
                    limit=limit_value,
                    offset=offset_value,
                ),
            )
            return
        if (
            len(segments) == 6
            and segments[:2] == ["api", "projects"]
            and segments[3] == "evidence-revisions"
            and segments[5] == "review-package"
        ):
            pid, eid = segments[2], segments[4]
            unknown_params = sorted(set(query) - {"compareTo"})
            if unknown_params:
                raise ValidationError(
                    "不支持的查询参数：" + ", ".join(unknown_params),
                    details={"allowed": ["compareTo"], "unknown": unknown_params},
                )
            compare_to: Optional[str] = None
            if "compareTo" in query:
                values = query["compareTo"]
                if len(values) != 1:
                    raise ValidationError("compareTo 只能提供一个值")
                candidate = values[0]
                if (
                    not candidate
                    or candidate != candidate.strip()
                    or len(candidate) > 128
                    or any(ord(ch) < 32 or ord(ch) == 127 for ch in candidate)
                ):
                    raise ValidationError("compareTo 必须是非空证据版本 ID")
                compare_to = candidate
            data, filename = service.review_package(pid, eid, compare_to)
            self._send(
                200,
                data,
                "application/zip",
                headers={
                    "Cache-Control": "no-store",
                    "Content-Disposition": f'attachment; filename="{filename}"',
                },
            )
            return
        if (
            len(segments) == 6
            and segments[:2] == ["api", "projects"]
            and segments[3] == "evidence-revisions"
            and segments[5] == "model"
        ):
            pid, eid = segments[2], segments[4]
            kind = query.get("kind", ["extended"])[0]
            data, filename = service.get_evidence_model(pid, eid, kind)
            headers = {"Cache-Control": "no-store"}
            download = query.get("download", ["0"])[0].lower() in ("1", "true", "yes")
            if download:
                headers["Content-Disposition"] = f'attachment; filename="{filename}"'
            self._send(200, data, "application/json; charset=utf-8", headers=headers)
            return
        raise NotFoundError("接口不存在")

    # -- API POST ----------------------------------------------------------

    def _handle_api_post(self, segments: list[str]) -> None:
        service = self.service
        if segments == ["api", "projects"]:
            body = self._read_json()
            self._send_json(201, service.create_project(body))
            return
        if len(segments) == 3 and segments[:2] == ["api", "projects"]:
            raise PlatformError("该接口不支持 POST", code="METHOD_NOT_ALLOWED", status=405, details={"allow": ["GET"]})
        if len(segments) == 4 and segments[:2] == ["api", "projects"]:
            action = segments[3]
            if action == "source-imports":
                body = self._read_json()
                self._send_json(202, service.import_source(segments[2], body))
                return
            if action == "source-inspections":
                body = self._read_json()
                self._send_json(200, service.inspect_source(segments[2], body))
                return
            if action == "requirement-snapshots":
                body = self._read_json()
                self._send_json(201, service.import_requirement_snapshot(segments[2], body))
                return
            if action == "evidence-builds":
                body = self._read_json(allow_empty=True)
                self._send_json(202, service.create_evidence_build(segments[2], body))
                return
            if action == "verification-reports":
                body = self._read_json()
                self._send_json(201, service.import_verification_report(segments[2], body))
                return
            if action == "copy":
                body = self._read_json(allow_empty=True)
                self._send_json(201, service.copy_project(segments[2], body))
                return
        if (
            len(segments) == 6
            and segments[:2] == ["api", "projects"]
            and segments[3] == "requirement-snapshots"
            and segments[5] == "activate"
        ):
            body = self._read_json(allow_empty=True)
            self._send_json(200, service.activate_requirement_snapshot(segments[2], segments[4], body))
            return
        if (
            len(segments) == 6
            and segments[:2] == ["api", "projects"]
            and segments[3] == "evidence-revisions"
            and segments[5] == "activate"
        ):
            body = self._read_json(allow_empty=True)
            self._send_json(200, service.activate_evidence(segments[2], segments[4], body))
            return
        raise NotFoundError("接口不存在")

    # -- studio ------------------------------------------------------------

    def _handle_studio_get(self, segments: list[str], query: dict[str, list[str]]) -> None:
        """Serve active model overrides, redirects and confined studio static assets.

        @satisfies TW-LLR-108
        @satisfies TW-LLR-110
        """

        service = self.service
        if len(segments) < 2:
            raise NotFoundError("项目不存在")
        pid = segments[1]
        rest = segments[2:]
        if not rest:
            # pid is URL-decoded above and may contain arbitrary characters; encode
            # it again so it cannot inject response headers (CR/LF) or break Location.
            self._redirect(f"/studio/{quote(pid, safe='')}/index.html")
            return
        if len(rest) == 1 and rest[0] in _STUDIO_MODEL_NAMES:
            data = service.studio_model(pid, rest[0])
            headers = {"Cache-Control": "no-store"}
            download = query.get("download", ["0"])[0].lower() in ("1", "true", "yes")
            if download:
                headers["Content-Disposition"] = f'attachment; filename="{pid}-{rest[0]}"'
            self._send(200, data, "application/json; charset=utf-8", headers=headers)
            return
        if rest == ["index.html"]:
            self._serve_studio_index(pid)
            return
        if not service.project_exists(pid):
            raise NotFoundError("项目不存在")
        studio_root = _studio_dir(service)
        target = _resolve_static(studio_root, rest)
        if target is None:
            raise NotFoundError("静态资源不存在")
        cache = "no-store" if target.suffix.lower() in (".html", ".htm") else "no-cache"
        self._send_file(target, csp=_STUDIO_CSP, cache_control=cache)

    def _serve_studio_index(self, pid: str) -> None:
        """Serve the studio shell or friendly 404/409/503 HTML when it cannot be built.

        @satisfies TW-LLR-111
        """

        service = self.service
        if not service.project_exists(pid):
            self._send_html(404, "项目不存在", "找不到请求的 TraceWeave 项目。")
            return
        if not service.project_has_active(pid):
            self._send_html(
                409,
                "尚无已激活的证据版本",
                "该项目还没有激活的证据版本。请返回项目中心，导入源码与需求快照、构建证据并点击“激活”，然后再打开旗舰视图。",
            )
            return
        studio_root = _studio_dir(service)
        index = _resolve_static(studio_root, ["index.html"])
        if index is None:
            self._send_html(
                503,
                "旗舰视图尚未构建",
                "未找到 studio/dist/index.html。请在仓库根执行 `cd studio && npm ci && npm run build`，或通过 --studio-dist 指定已构建的旗舰目录后重启服务。",
            )
            return
        self._send_file(index, csp=_STUDIO_CSP, cache_control="no-store")

    # -- console -----------------------------------------------------------

    def _handle_console_get(self, segments: list[str]) -> None:
        """Serve console assets only from the console root, with friendly degradations.

        @satisfies TW-LLR-110
        @satisfies TW-LLR-111
        """

        service = self.service
        console_root = _console_dir(service)
        rel_parts = segments[1:] if segments and segments[0] == "console" else segments
        # API-looking paths must never fall through to static files.
        if segments and segments[0] in ("api", "studio"):
            raise NotFoundError("接口不存在")
        try:
            root_ok = console_root.is_dir()
        except OSError:
            root_ok = False
        if not root_ok:
            self._send_html(
                503,
                "项目中心前端尚未就绪",
                "未找到 platform/console 静态资源。请确认前端模块已合入（platform/console/index.html），或通过 --console-dir 指定目录。",
                csp=_HTML_CSP,
            )
            return
        if not rel_parts or rel_parts == ["index.html"]:
            index = _resolve_static(console_root, ["index.html"])
            if index is None:
                self._send_html(503, "项目中心前端尚未就绪", "platform/console/index.html 不存在。", csp=_HTML_CSP)
                return
            self._send_file(index, csp=_CONSOLE_CSP, cache_control="no-store")
            return
        target = _resolve_static(console_root, rel_parts)
        if target is None:
            # Unknown routes are not rewritten; the SPA uses hash routing.
            raise NotFoundError("静态资源不存在")
        cache = "no-store" if target.suffix.lower() in (".html", ".htm") else "no-cache"
        self._send_file(target, csp=_CONSOLE_CSP, cache_control=cache)


def create_server(service: PlatformService, host: str = "127.0.0.1", port: int = 4320) -> PlatformHTTPServer:
    """Create (but do not start) a ThreadingHTTPServer bound to host/port.

    @satisfies TW-LLR-107
    """

    return PlatformHTTPServer((host, int(port)), service)
