"""Small stdlib helpers: time, IDs, atomic files, text validation."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .errors import ValidationError


def utc_now() -> str:
    """UTC timestamp in ISO-8601 with millisecond precision and a Z suffix."""

    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S") + f".{now.microsecond // 1000:03d}Z"


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def json_dumps(value: Any) -> str:
    """Deterministic, UTF-8 friendly JSON for storage and responses."""

    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write bytes to a sibling temp file, fsync, and atomically rename into place.

    @satisfies TW-LLR-119
    """

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{secrets.token_hex(6)}")
    try:
        with open(tmp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def atomic_write_json(path: Path, value: Any) -> None:
    """Atomically publish a deterministic JSON file through the temp-file helper.

    @satisfies TW-LLR-119
    """

    atomic_write_bytes(path, json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8"))


_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def require_object(body: Any, what: str = "请求体") -> dict[str, Any]:
    if not isinstance(body, dict):
        raise ValidationError(f"{what}必须是 JSON 对象")
    return body


def clean_actor(value: Any) -> str:
    """Single-user Phase 1 only records an actor name; it performs no auth.

    @satisfies TW-LLR-116
    @satisfies TW-LLR-120
    """

    if value is None:
        return "local-user"
    if not isinstance(value, str):
        raise ValidationError("actor 必须是字符串")
    actor = value.strip()
    if not actor or len(actor) > 80 or _CONTROL.search(actor):
        raise ValidationError("actor 长度必须为 1–80，且不能包含控制字符")
    return actor


def clean_text(
    value: Any,
    field: str,
    *,
    required: bool = False,
    min_len: int = 0,
    max_len: int = 120,
    default: Optional[str] = None,
    allow_newlines: bool = True,
) -> Optional[str]:
    """Validate and trim a user-supplied string field.

    @satisfies TW-LLR-120
    """

    if value is None:
        if required:
            raise ValidationError(f"{field} 为必填项")
        return default
    if not isinstance(value, str):
        raise ValidationError(f"{field} 必须是字符串")
    text = value.strip()
    if required and not text:
        raise ValidationError(f"{field} 不能为空")
    if text or (value and min_len > 0):
        if len(text) < min_len:
            raise ValidationError(f"{field} 长度不能小于 {min_len}")
    if len(text) > max_len:
        raise ValidationError(f"{field} 长度不能超过 {max_len}")
    if _CONTROL.search(text.replace("\n", "").replace("\r", "").replace("\t", "") if allow_newlines else text):
        raise ValidationError(f"{field} 不能包含控制字符")
    if not allow_newlines and ("\n" in text or "\r" in text or "\t" in text):
        raise ValidationError(f"{field} 不能包含换行或制表符")
    return text


def clean_filename(value: Any, field: str, *, default: Optional[str] = None, max_len: int = 255) -> str:
    """Validate a plain file name, rejecting separators and control characters.

    @satisfies TW-LLR-120
    """

    if value is None:
        if default is None:
            raise ValidationError(f"{field} 为必填项")
        return default
    if not isinstance(value, str):
        raise ValidationError(f"{field} 必须是字符串")
    name = value.strip()
    if not name or len(name) > max_len or _CONTROL.search(name) or "/" in name or "\\" in name:
        raise ValidationError(f"{field} 必须是长度不超过 {max_len} 的纯文件名")
    if name in (".", ".."):
        raise ValidationError(f"{field} 不是有效文件名")
    return name


def name_key(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def safe_relpath_under(root: Path, rel: str) -> Optional[Path]:
    """Resolve a stored relative path under root, refusing escapes.

    @satisfies TW-LLR-124
    """

    root = Path(root).resolve()
    candidate = (root / rel).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate
