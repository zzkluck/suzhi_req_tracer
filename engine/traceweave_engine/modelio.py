"""Model JSON/file helpers (UTF-8, deterministic pretty printing, atomic writes)."""

from __future__ import annotations

import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any

from .errors import ModelError

#: Explicit bound for JSON integer literals (same order as CPython's default
#: int-string conversion limit) so oversized input is rejected diagnostically.
MAX_JSON_INT_DIGITS = 4300


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"non-finite JSON number {token!r} is not allowed")


def _strict_json_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise ValueError(f"non-finite JSON number {token!r} is not allowed")
    return value


def _strict_json_int(token: str) -> int:
    digits = token[1:] if token.startswith("-") else token
    if len(digits) > MAX_JSON_INT_DIGITS:
        raise ValueError(f"JSON integer literal has {len(digits)} digits; maximum is {MAX_JSON_INT_DIGITS}")
    return int(token)


def strict_json_loads(text: str) -> Any:
    """RFC-8259 strict JSON parse: reject NaN/Infinity, overflowed floats and oversized integers.

    @satisfies TW-LLR-156
    """
    return json.loads(
        text,
        parse_constant=_reject_json_constant,
        parse_float=_strict_json_float,
        parse_int=_strict_json_int,
    )


def load_model(path: Path | str) -> dict:
    """Load a trace model JSON object, with a diagnostic ``ModelError`` on failure.

    @satisfies TW-LLR-156
    """
    model_path = Path(path)
    try:
        raw = model_path.read_bytes()
    except OSError as exc:
        raise ModelError(f"cannot read model {model_path}: {exc.strerror or exc}") from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ModelError(f"model {model_path} is not valid UTF-8: {exc}") from exc
    try:
        data = strict_json_loads(text)
    except json.JSONDecodeError as exc:
        raise ModelError(
            f"model {model_path} is not valid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})"
        ) from exc
    except (ValueError, OverflowError, RecursionError) as exc:
        raise ModelError(f"model {model_path} is not valid strict JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ModelError(f"model {model_path} must contain a JSON object at the top level")
    return data


def _write_atomic(path: Path, data: bytes) -> None:
    """Write bytes through a temporary sibling and atomically replace the destination.

    @satisfies TW-LLR-152
    """
    path = Path(path)
    if path.exists() and path.is_dir():
        raise OSError(f"output path is a directory: {path}")
    parent = path.parent if str(path.parent) else Path(".")
    parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(temporary, str(path))
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def write_text_atomic(path: Path | str, text: str, encoding: str = "utf-8") -> None:
    """Atomically write text; newlines are preserved exactly as given."""
    _write_atomic(Path(path), text.encode(encoding))


def dump_model_json(model: dict) -> str:
    """Canonical pretty JSON text: insertion-ordered keys, 2-space indent, literal UTF-8, final newline.

    @satisfies TW-LLR-152
    @satisfies TW-LLR-156
    """
    return json.dumps(model, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def write_model_json(path: Path | str, model: dict) -> None:
    """Atomically write the canonical model JSON text to ``path``.

    @satisfies TW-LLR-152
    """
    write_text_atomic(path, dump_model_json(model), encoding="utf-8")


def read_text(path: Path | str) -> str:
    """Read UTF-8 (optionally BOM-prefixed) text for exporters."""
    target = Path(path)
    try:
        raw = target.read_bytes()
    except OSError as exc:
        raise ModelError(f"cannot read {target}: {exc.strerror or exc}") from exc
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ModelError(f"{target} is not valid UTF-8: {exc}") from exc
