"""Small standard-library helpers shared by the CI verification tools."""

from __future__ import annotations

import hashlib
import math
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path


class RepoRootError(RuntimeError):
    """Raised when no canonical repository root can be established."""


def utc_now_iso() -> str:
    """Return the current UTC time as an ISO-8601 string with a ``Z`` suffix."""

    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def find_repo_root(start: str | os.PathLike[str]) -> Path | None:
    """Walk upwards from *start* looking for ``.git`` or ``pyproject.toml``."""

    current = Path(start).resolve()
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists() or (candidate / "pyproject.toml").is_file():
            return candidate
    return None


def resolve_repo_root(
    explicit: str | os.PathLike[str] | None = None,
    *,
    cwd: str | os.PathLike[str] | None = None,
) -> Path:
    """Resolve the repository root.

    Precedence: explicit argument, ``TW_CI_REPO_ROOT``, upward search from
    *cwd* (or the process working directory).
    """

    base = Path(cwd) if cwd is not None else Path.cwd()
    base = base.resolve()

    candidate_text: str | None = None
    source = "argument"
    if explicit is not None and str(explicit) != "":
        candidate_text = os.fspath(explicit)
    else:
        env_value = os.environ.get("TW_CI_REPO_ROOT", "")
        if env_value:
            candidate_text = env_value
            source = "TW_CI_REPO_ROOT"

    if candidate_text is not None:
        candidate = Path(candidate_text)
        if not candidate.is_absolute():
            candidate = base / candidate
        candidate = candidate.resolve()
        if not candidate.is_dir():
            raise RepoRootError(
                f"repository root from {source} is not a directory: {candidate}"
            )
        return candidate

    found = find_repo_root(base)
    if found is None:
        raise RepoRootError(
            "cannot locate the repository root: pass --repo-root, set "
            "TW_CI_REPO_ROOT, or run inside a checkout containing .git/ or "
            "pyproject.toml"
        )
    return found


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | os.PathLike[str]) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_bytes(path: str | os.PathLike[str], data: bytes) -> None:
    """Write *data* to *path* atomically (temp sibling + ``os.replace``)."""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def atomic_write_text(path: str | os.PathLike[str], text: str) -> None:
    """Write UTF-8 text with LF newlines atomically."""

    atomic_write_bytes(path, text.replace("\r\n", "\n").encode("utf-8"))


# XML 1.0 forbids these code points even when escaped as character references.
# Lone surrogates are also removed so the UTF-8 output can always be encoded.
_ILLEGAL_XML_CHARS = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]"
)


def xml_safe(value: object) -> str:
    """Return *value* as text that is legal in XML 1.0 character data/attributes.

    ElementTree handles the markup-significant characters (``&``, ``<``,
    ``>`` and attribute quotes); this helper only removes characters XML 1.0
    cannot represent at all and normalises line endings so reports are
    byte-stable across Windows and POSIX runners.
    """

    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    return _ILLEGAL_XML_CHARS.sub("\ufffd", text)


def format_seconds(value: object) -> str:
    """Format a non-negative duration in seconds with six decimal places."""

    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        number = 0.0
    if not math.isfinite(number) or number <= 0.0:
        return "0.000000"
    return f"{number:.6f}"
