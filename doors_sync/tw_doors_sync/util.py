"""Small dependency-free utilities: time, canonical JSON, atomic writes, locks."""

from __future__ import annotations

import contextlib
import datetime as _dt
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path
from typing import Any, Iterator


class SyncError(Exception):
    """A controlled, user-facing refusal.  ``code`` is machine readable."""

    def __init__(self, code: str, message: str, *, exit_code: int = 3, details: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.details = details

    def as_dict(self) -> dict:
        out = {"error": self.code, "message": self.message}
        if self.details is not None:
            out["details"] = self.details
        return out


class ManifestError(ValueError):
    pass


_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,95}$")
_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def parse_utc(value: Any) -> _dt.datetime:
    """Parse a strict UTC ``...Z`` timestamp.  Raises ManifestError."""
    if not isinstance(value, str) or not _UTC_RE.match(value):
        raise ManifestError("timestamp must be a UTC string like 2026-12-17T02:00:00Z")
    try:
        dt = _dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ" if "." not in value else "%Y-%m-%dT%H:%M:%S.%fZ")
    except ValueError as exc:
        raise ManifestError(str(exc)) from exc
    return dt.replace(tzinfo=_dt.timezone.utc)


def format_utc(dt: _dt.datetime) -> str:
    if dt.tzinfo is None:
        raise ValueError("naive datetime is not accepted")
    dt = dt.astimezone(_dt.timezone.utc)
    if dt.microsecond:
        return dt.strftime("%Y-%m-%dT%H:%M:%S.%f").rstrip("0") + "Z"
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def now_utc(now_arg: str | None = None) -> _dt.datetime:
    """Return injected time (for tests/demo) or the real UTC clock."""
    if now_arg is None:
        return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0)
    try:
        return parse_utc(now_arg)
    except ManifestError as exc:
        raise SyncError("INVALID_TIME", f"--now: {exc}", exit_code=2) from exc


def seconds_between(earlier: str, later: _dt.datetime) -> float:
    return (later - parse_utc(earlier)).total_seconds()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_hex64(value: Any) -> bool:
    return isinstance(value, str) and bool(_HEX64_RE.match(value))


def is_safe_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_ID_RE.match(value))


def is_safe_filename(value: Any) -> bool:
    return isinstance(value, str) and bool(_FILENAME_RE.match(value)) and value not in (".", "..")


def is_plain_int(value: Any) -> bool:
    return type(value) is int  # bool is a subclass of int and must be excluded


def canonical_json_bytes(obj: Any) -> bytes:
    """Canonical compact UTF-8 JSON used for hashes and deterministic files."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def pretty_json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _reject_constant(value: str) -> Any:
    raise ManifestError(f"non-finite JSON number {value!r} is not allowed")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict:
    out: dict = {}
    for key, value in pairs:
        if key in out:
            raise ManifestError(f"duplicate JSON key {key!r}")
        out[key] = value
    return out


def strict_json_loads(raw: bytes, *, max_bytes: int | None = None) -> Any:
    """Parse UTF-8 JSON rejecting BOM, duplicate keys, NaN/Infinity and invalid UTF-8."""
    if max_bytes is not None and len(raw) > max_bytes:
        raise ManifestError(f"JSON exceeds limit of {max_bytes} bytes")
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ManifestError("JSON must be UTF-8 without BOM")
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise ManifestError(f"JSON is not valid UTF-8: {exc}") from exc
    if "\x00" in text:
        raise ManifestError("NUL is not allowed in JSON")
    try:
        return json.loads(
            text,
            parse_constant=_reject_constant,
            object_pairs_hook=_no_duplicate_keys,
        )
    except ManifestError:
        raise
    except (ValueError, RecursionError) as exc:
        raise ManifestError(f"invalid JSON: {exc}") from exc


def _fsync_dir(path: Path) -> None:
    if os.name != "posix":
        return
    try:
        fd = os.open(str(path), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def write_atomic(path: Path, data: bytes) -> None:
    """Write ``.partial`` in the destination directory then os.replace it.

    Readers never observe a partially written destination file.  Leftover
    ``.partial`` files are ignored by the watcher and may be cleaned up by an
    operator only when no writer is active.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.partial"
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        _fsync_dir(path.parent)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def write_json_atomic(path: Path, obj: Any) -> bytes:
    data = pretty_json_bytes(obj)
    write_atomic(path, data)
    return data


@contextlib.contextmanager
def file_lock(path: Path, *, timeout: float = 5.0, stale_after: float = 180.0) -> Iterator[None]:
    """Best-effort single-host advisory lock using O_CREAT|O_EXCL.

    This is enough for one coordinator process on a local filesystem.  It is
    NOT a distributed lock for SMB/network shares; deployment guidance says
    only the platform sync service may mount/write the coordinator side.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({"pid": os.getpid(), "created_at": format_utc(_dt.datetime.now(_dt.timezone.utc))}))
            break
        except FileExistsError:
            try:
                age = time.time() - path.stat().st_mtime
            except FileNotFoundError:
                continue
            if age > stale_after:
                with contextlib.suppress(FileNotFoundError):
                    path.unlink()
                continue
            if time.monotonic() >= deadline:
                raise SyncError("LOCK_TIMEOUT", f"could not acquire exchange lock {path.name}; another process may be active") from None
            time.sleep(0.03)
    try:
        yield
    finally:
        with contextlib.suppress(FileNotFoundError):
            path.unlink()


def normalize_relpath_for_report(value: str) -> str:
    """Only for messages: keep control characters out of logs."""
    return "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in value)[:160]
