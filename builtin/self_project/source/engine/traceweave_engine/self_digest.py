"""Deterministic source inputs and digests for TraceWeave's self-management snapshot.

Pure standard library and independent of the current working directory.  CI
uses :func:`source_digest` to stamp ``metadata.sourceDigest``; the platform
copies the collected files with :func:`snapshot_files` (or re-collects them
from the unpacked snapshot) and calls :func:`snapshot_digest` to verify that
the uploaded snapshot is byte-for-byte the set CI hashed.

Digest format and algorithm
---------------------------

All public digest functions return ``"sha256:" + <64 lower-case hex>``.

The underlying algorithm is the same one used by the platform's
``archive.tree_digest``: every selected regular file is hashed individually
with SHA-256; files are ordered by their repository-relative POSIX path
(``/`` separators, no leading slash); for each file one canonical JSON line
is appended to the outer SHA-256::

    json.dumps([relpath, file_sha256_hex], ensure_ascii=False).encode("utf-8") + b"\n"

The outer SHA-256 hex digest is prefixed with ``"sha256:"``.  Directory
entries, mtimes, permissions and symlinks contribute nothing.  Symlinks are
never followed and never included.  The result depends only on the selected
relative paths and their raw bytes, so it is identical on Windows and Linux.

Selected self-management inputs (:func:`collect_self_inputs`), relative to the
repository root:

* ``requirements/self/**/*.csv``
* ``platform/traceweave_platform/**/*.py``
* ``platform/console/app.js``, ``platform/console/index.html``,
  ``platform/console/styles.css``
* ``studio/src/**/*.{ts,tsx,js,jsx,mjs,cjs}``
* ``engine/traceweave_engine/**/*.py``
* ``hierarchy/tw_hierarchy/**/*.py``
* ``project_import/traceweave_import/**/*.py``
* ``packaging/platform_pilot/**/*.py`` (pilot builder, launcher, self-check
  and their tests; non-Python templates/docs are not code inputs)
* ``platform/tests/**/*.py``, ``engine/tests/**/*.py``,
  ``project_import/tests/**/*.py``, ``hierarchy/tests/**/*.py``

Never selected: hidden files/directories, ``__pycache__``, ``node_modules``,
``dist``, ``build``, ``coverage``, ``artifacts``, ``fixtures`` /
``generated`` fixture folders, other packaging/docs/release material, JSON
data, Markdown, stylesheets outside the three explicit console files, CI
workflow files, and the ``tools/`` directory (including the baseline
generator).  Missing optional directories are simply skipped, so the same
function can be applied to a sparse snapshot tree.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import shutil
import stat
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Tuple, Union

PathLike = Union[str, "os.PathLike[str]"]

DIGEST_PREFIX = "sha256:"
_HEX_DIGITS = frozenset("0123456789abcdef")

#: Directory names pruned anywhere in a managed tree (in addition to hidden
#: names, which are always pruned and never descended into).
EXCLUDED_DIR_NAMES = frozenset(
    {
        "__pycache__",
        "node_modules",
        "dist",
        "build",
        "coverage",
        "artifacts",
        "fixtures",
        "generated",
        "generated_fixtures",
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".nox",
        ".eggs",
        ".next",
        ".cache",
    }
)

#: ``(prefix, suffixes)`` pairs for recursive collection.  ``None`` suffixes
#: means every regular file below the prefix (used only for requirements CSV
#: trees with an explicit suffix filter below).
_RECURSIVE_SELECTORS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("requirements/self", (".csv",)),
    ("platform/traceweave_platform", (".py",)),
    ("studio/src", (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")),
    ("engine/traceweave_engine", (".py",)),
    ("hierarchy/tw_hierarchy", (".py",)),
    ("project_import/traceweave_import", (".py",)),
    ("packaging/platform_pilot", (".py",)),
    ("platform/tests", (".py",)),
    ("engine/tests", (".py",)),
    ("project_import/tests", (".py",)),
    ("hierarchy/tests", (".py",)),
)

#: Exact console files (relative to the repository root).
_EXACT_FILES: Tuple[str, ...] = (
    "platform/console/app.js",
    "platform/console/index.html",
    "platform/console/styles.css",
)


def _coerce_root(repo_root: PathLike) -> Path:
    root = Path(repo_root)
    if not root.exists():
        raise FileNotFoundError(f"repository root does not exist: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"repository root is not a directory: {root}")
    return root.resolve()


def _is_regular_file(path: Path) -> bool:
    """True only for an existing regular file that is not a symlink."""
    try:
        info = os.lstat(str(path))
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode)


def _rel_posix(full: Path, root: Path) -> str:
    rel = os.path.relpath(str(full), str(root))
    rel = rel.replace(os.sep, "/")
    if os.altsep:
        rel = rel.replace(os.altsep, "/")
    return rel


def _walk_selected(root: Path, prefix: str, suffixes: Tuple[str, ...]) -> Iterable[Tuple[str, Path]]:
    """Yield ``(relpath, fullpath)`` for selected regular files below ``prefix``."""
    start = root / Path(*prefix.split("/"))
    if not start.is_dir() or start.is_symlink():
        return
    for current, dir_names, file_names in os.walk(str(start), topdown=True, followlinks=False):
        current_path = Path(current)
        # Prune deterministically and never descend through directory links.
        dir_names[:] = sorted(
            name
            for name in dir_names
            if name not in EXCLUDED_DIR_NAMES
            and not name.startswith(".")
            and not os.path.islink(os.path.join(current, name))
        )
        for name in sorted(file_names):
            if name.startswith("."):
                continue
            lowered = name.lower()
            if not any(lowered.endswith(suffix) for suffix in suffixes):
                continue
            full = current_path / name
            if not _is_regular_file(full):
                continue
            yield _rel_posix(full, root), full


def collect_self_inputs(repo_root: PathLike) -> List[str]:
    """Return the sorted, canonical repo-relative POSIX paths of managed inputs.

    The result depends only on which selected files exist (never on directory
    enumeration order).  The empty repository yields an empty list.  Files are
    never opened for their content here; a missing root raises ``OSError``.
    """
    root = _coerce_root(repo_root)
    found: Dict[str, Path] = {}
    for prefix, suffixes in _RECURSIVE_SELECTORS:
        for rel, full in _walk_selected(root, prefix, suffixes):
            found[rel] = full
    for rel in _EXACT_FILES:
        full = root / Path(*rel.split("/"))
        if _is_regular_file(full):
            found[rel] = full
    # A path can only be produced by one selector, but using a dict keeps the
    # set semantics explicit and makes ordering independent of walk order.
    return sorted(found)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _digest_entries(entries: Iterable[Tuple[str, str]]) -> str:
    """Outer digest from ``(relpath, file_sha256_hex)`` pairs; sorted by path."""
    outer = hashlib.sha256()
    for rel, file_hash in sorted(entries, key=lambda pair: pair[0]):
        outer.update(json.dumps([rel, file_hash], ensure_ascii=False).encode("utf-8"))
        outer.update(b"\n")
    return DIGEST_PREFIX + outer.hexdigest()


def files_digest_from_bytes(files: Mapping[str, Union[bytes, bytearray, memoryview]]) -> str:
    """Digest ``{relative POSIX path: raw bytes}`` with the canonical algorithm.

    Useful for unit tests and callers that already hold file contents; keys
    are treated as already-normalized relative POSIX paths.
    """
    entries: List[Tuple[str, str]] = []
    for rel, payload in files.items():
        if not isinstance(rel, str):
            raise TypeError("file keys must be str relative POSIX paths")
        if isinstance(payload, str) or not isinstance(payload, (bytes, bytearray, memoryview)):
            raise TypeError("file values must be bytes-like")
        entries.append((rel, hashlib.sha256(bytes(payload)).hexdigest()))
    return _digest_entries(entries)


def files_digest_from_paths(root: PathLike, relpaths: Iterable[str]) -> str:
    """Digest explicit ``relpaths`` below ``root`` (symlinks are rejected)."""
    base = _coerce_root(root)
    entries: List[Tuple[str, str]] = []
    for rel in relpaths:
        full = base / Path(*rel.split("/"))
        if full.is_symlink() or not _is_regular_file(full):
            raise FileNotFoundError(f"selected input is missing or not a regular file: {rel}")
        entries.append((rel, _sha256_file(full)))
    return _digest_entries(entries)


def source_digest(repo_root: PathLike) -> str:
    """Digest the self-management inputs of ``repo_root`` as ``sha256:<64hex>``.

    Only :func:`collect_self_inputs` files (raw bytes) contribute; see the
    module docstring for the exact algorithm.  Independent of the current
    working directory and identical on Windows and Linux.
    """
    root = _coerce_root(repo_root)
    relpaths = collect_self_inputs(root)
    return files_digest_from_paths(root, relpaths)


def snapshot_files(repo_root: PathLike, dest: PathLike) -> List[str]:
    """Copy the collected self-management inputs into ``dest``.

    ``dest`` may be absent or an existing empty directory; it must not contain
    any entries yet.  Original relative paths and exact bytes are preserved;
    nothing else (no manifest, no caches) is written.  Returns the sorted list
    of copied relative POSIX paths.  After copying,
    ``snapshot_digest(dest) == source_digest(repo_root)``.
    """
    root = _coerce_root(repo_root)
    destination = Path(dest)
    if destination.is_symlink():
        raise ValueError(f"snapshot destination must not be a symlink: {destination}")
    if destination.exists():
        if not destination.is_dir():
            raise NotADirectoryError(f"snapshot destination is not a directory: {destination}")
        if any(destination.iterdir()):
            raise ValueError(f"snapshot destination is not empty: {destination}")
    else:
        destination.mkdir(parents=True)
    relpaths = collect_self_inputs(root)
    for rel in relpaths:
        source = root / Path(*rel.split("/"))
        target = destination / Path(*rel.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        # Copy through an explicit open so symlinks and FIFOs are never followed
        # from the source; the source was already verified as a regular file.
        with open(source, "rb") as reader, open(target, "xb") as writer:
            shutil.copyfileobj(reader, writer, length=1024 * 1024)
    return relpaths


def _snapshot_entries(root: Path) -> List[Tuple[str, str]]:
    entries: List[Tuple[str, str]] = []
    for current, dir_names, file_names in os.walk(str(root), topdown=True, followlinks=False):
        current_path = Path(current)
        dir_names[:] = sorted(
            name
            for name in dir_names
            if not os.path.islink(os.path.join(current, name))
        )
        for name in sorted(file_names):
            full = current_path / name
            if not _is_regular_file(full):
                continue
            entries.append((_rel_posix(full, root), _sha256_file(full)))
    return entries


def snapshot_digest(snapshot_root: PathLike) -> str:
    """Digest every regular file below a snapshot directory as ``sha256:<64hex>``.

    Mirrors the platform ``archive.tree_digest`` algorithm (all ordinary,
    non-symlink files, relative POSIX paths, sorted canonical JSON lines per
    file).  A snapshot produced by :func:`snapshot_files` contains exactly the
    collected managed inputs, so this equals :func:`source_digest` of the
    original repository.  Extra files in the snapshot (a manifest, caches, a
    whole-repository archive) change the digest by design.
    """
    root = Path(snapshot_root)
    if not root.exists():
        raise FileNotFoundError(f"snapshot root does not exist: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"snapshot root is not a directory: {root}")
    root = root.resolve()
    return _digest_entries(_snapshot_entries(root))


def verify_source_digest(repo_root: PathLike, expected: str) -> bool:
    """Constant-time check of ``expected`` against :func:`source_digest`.

    ``expected`` must be ``"sha256:<64hex>"``; any other value simply returns
    ``False`` (a malformed expected digest never verifies).
    """
    if not isinstance(expected, str):
        return False
    if not expected.startswith(DIGEST_PREFIX):
        return False
    hex_part = expected[len(DIGEST_PREFIX):]
    if len(hex_part) != 64 or any(ch not in _HEX_DIGITS for ch in hex_part):
        return False
    actual = source_digest(repo_root)
    return hmac.compare_digest(actual[len(DIGEST_PREFIX):], hex_part)


__all__ = [
    "DIGEST_PREFIX",
    "EXCLUDED_DIR_NAMES",
    "collect_self_inputs",
    "files_digest_from_bytes",
    "files_digest_from_paths",
    "snapshot_digest",
    "snapshot_files",
    "source_digest",
    "verify_source_digest",
]
