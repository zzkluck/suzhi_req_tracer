"""Small deterministic I/O helpers: atomic replace and strict JSON loading."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Tuple

from .csvio import sha256_hex


class IoError(ValueError):
    pass


def atomic_write_bytes(path: str, data: bytes) -> None:
    """Write bytes to a sibling temp file, fsync, then os.replace the target.

    A failure leaves an existing target untouched and removes the temp file.
    """
    target = Path(path)
    if target.exists() and target.is_dir():
        raise IoError(f"output path {path!r} is a directory")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    except OSError as exc:
        raise IoError(f"cannot create temporary output beside {path!r}: {exc}") from exc
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, target)
    except BaseException as exc:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        if isinstance(exc, OSError):
            raise IoError(f"cannot atomically write {path!r}: {exc}") from exc
        raise


def atomic_write_text(path: str, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


def read_json_file(path: str, role: str) -> Tuple[Any, bytes]:
    try:
        data = Path(path).read_bytes()
    except OSError as exc:
        raise IoError(f"cannot read {role} file {path!r}: {exc}") from exc
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise IoError(f"{role} file {path!r} is not valid UTF-8 JSON: {exc}") from exc
    return value, data
