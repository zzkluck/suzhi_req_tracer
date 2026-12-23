"""Safe archive extraction and source-tree copying.

Security posture for untrusted-ish local inputs:

* archives are read member-by-member; ``extractall`` is never used;
* absolute paths, ``..`` components, backslashes, drive letters and NUL are
  rejected before anything is written;
* symlinks, hardlinks, devices and FIFOs are rejected outright; only regular
  files and directories are materialised;
* declared *and* actual sizes, per-file size and entry count are bounded;
* VCS metadata, caches, ``node_modules``, ``CMakeFiles`` and CMake build trees
  (directories holding ``CMakeCache.txt``) are skipped;
* callers extract into a fresh staging directory which is renamed into place
  only after success.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import tarfile
import uuid
import zipfile
from pathlib import Path
from typing import Any, Optional

from .config import Limits
from .errors import PayloadTooLargeError, ValidationError

_KIND_BY_SUFFIX = (
    (".tar.gz", "tar"),
    (".tgz", "tar"),
    (".tar.bz2", "tar"),
    (".tbz2", "tar"),
    (".tar.xz", "tar"),
    (".txz", "tar"),
    (".tar", "tar"),
    (".zip", "zip"),
)
ARCHIVE_EXTENSIONS = tuple(suffix for suffix, _ in _KIND_BY_SUFFIX)

SKIP_DIR_NAMES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".idea",
        ".vscode",
        "__pycache__",
        ".cache",
        ".mypy_cache",
        ".pytest_cache",
        ".tox",
        "node_modules",
        "CMakeFiles",
        ".venv",
        "venv",
    }
)
_SKIP_FILE_NAMES = frozenset({".DS_Store", "Thumbs.db"})
_CHUNK = 256 * 1024


def archive_kind(filename: str) -> Optional[str]:
    """Return ``zip`` / ``tar`` for a supported filename, else ``None``.

    @satisfies TW-LLR-038
    """

    if not isinstance(filename, str):
        return None
    lower = filename.lower()
    for suffix, kind in _KIND_BY_SUFFIX:
        if lower.endswith(suffix) and len(lower) > len(suffix):
            return kind
    return None


def require_archive_kind(filename: str) -> str:
    """Require a supported archive extension or raise a 400 validation error.

    @satisfies TW-LLR-038
    """

    kind = archive_kind(filename)
    if kind is None:
        raise ValidationError(
            "不支持的归档格式；支持 " + "、".join(ARCHIVE_EXTENSIONS),
            details={"supportedExtensions": list(ARCHIVE_EXTENSIONS)},
        )
    return kind


def _bad_name(name: Any) -> Optional[str]:
    """Validate one archive member name; return normalised posix path or None.

    @satisfies TW-LLR-039
    """

    if not isinstance(name, str) or not name:
        raise ValidationError("归档包含空文件名")
    if len(name) > 4096:
        raise ValidationError("归档成员路径过长")
    if "\x00" in name or "\\" in name:
        raise ValidationError("归档成员路径包含非法字符", details={"name": name[:120]})
    if name.startswith("/"):
        raise ValidationError("归档包含绝对路径成员", details={"name": name[:120]})
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in name):
        raise ValidationError("归档成员路径包含控制字符")
    if len(name) >= 2 and name[1] == ":" and name[0].isalpha():
        raise ValidationError("归档成员路径包含盘符", details={"name": name[:120]})
    parts = [part for part in name.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise ValidationError("归档包含路径穿越成员", details={"name": name[:120]})
    if not parts:
        return None
    return "/".join(parts)


def _skip_enabled(parts: list[str], cache_dirs: frozenset[str]) -> bool:
    """Return True when an archive path is VCS metadata, cache or a CMake build tree.

    @satisfies TW-LLR-040
    """

    for part in parts:
        if part in SKIP_DIR_NAMES or part.startswith("cmake-build-"):
            return True
    rel = "/".join(parts)
    for cache_dir in cache_dirs:
        if rel == cache_dir or rel.startswith(cache_dir + "/"):
            return True
    return False


def _join(root: Path, rel: str) -> Path:
    # rel has been validated: no absolute, no .., no backslash.
    target = root.joinpath(*rel.split("/"))
    try:
        target.relative_to(root)
    except ValueError:  # pragma: no cover - defensive
        raise ValidationError("归档成员路径越界") from None
    return target


def _mkdirs_for(root: Path, rel: str) -> None:
    parent = _join(root, rel).parent
    if parent == root:
        return
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except (FileExistsError, NotADirectoryError):
        raise ValidationError("归档包含冲突的文件/目录路径", details={"name": rel[:120]}) from None
    if not parent.is_dir():
        raise ValidationError("归档包含冲突的文件/目录路径", details={"name": rel[:120]})


def _open_new_file(root: Path, rel: str):
    _mkdirs_for(root, rel)
    target = _join(root, rel)
    try:
        if target.is_dir():
            raise ValidationError("归档包含冲突的文件/目录路径", details={"name": rel[:120]})
        return open(target, "xb")
    except FileExistsError:
        raise ValidationError("归档包含重复或冲突的成员路径", details={"name": rel[:120]}) from None
    except (NotADirectoryError, IsADirectoryError):
        raise ValidationError("归档包含冲突的文件/目录路径", details={"name": rel[:120]}) from None


def _mkdir_member(root: Path, rel: str) -> None:
    _mkdirs_for(root, rel)
    target = _join(root, rel)
    try:
        target.mkdir(exist_ok=True)
    except (FileExistsError, NotADirectoryError):
        raise ValidationError("归档包含冲突的文件/目录路径", details={"name": rel[:120]}) from None


def _extract_zip(archive: Path, dest: Path, *, limits: Limits) -> dict[str, Any]:
    """Safely extract a ZIP member-by-member, rejecting unsafe entries and enforcing limits.

    @satisfies TW-LLR-039
    @satisfies TW-LLR-040
    @satisfies TW-LLR-050
    """

    try:
        zf = zipfile.ZipFile(archive, "r")
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValidationError("无法读取 ZIP 归档（文件损坏或格式不符）", details={"reason": type(exc).__name__}) from None
    with zf:
        infos = zf.infolist()
        if len(infos) > limits.max_archive_files:
            raise PayloadTooLargeError(
                f"归档成员数超过上限（最多 {limits.max_archive_files} 个）",
                details={"limit": limits.max_archive_files},
            )
        validated: list[tuple[str, zipfile.ZipInfo, bool]] = []
        cache_dirs: set[str] = set()
        for info in infos:
            rel = _bad_name(info.filename)
            if rel is None:
                continue
            # Check member type even for skipped paths: links/devices are never accepted.
            mode = (info.external_attr >> 16) & 0xFFFF
            if mode:
                ftype = stat.S_IFMT(mode)
                if ftype == stat.S_IFLNK:
                    raise ValidationError("归档包含符号链接，已拒绝", details={"name": rel[:120]})
                if ftype not in (0, stat.S_IFREG, stat.S_IFDIR):
                    raise ValidationError("归档包含设备或特殊文件，已拒绝", details={"name": rel[:120]})
            if info.flag_bits & 0x1:
                raise ValidationError("不支持加密的 ZIP 归档", details={"name": rel[:120]})
            is_dir = info.is_dir() or info.filename.endswith("/")
            if rel.rsplit("/", 1)[-1] == "CMakeCache.txt":
                parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
                if parent:
                    cache_dirs.add(parent)
            validated.append((rel, info, is_dir))
        cache_set = frozenset(cache_dirs)
        selected: list[tuple[str, zipfile.ZipInfo, bool]] = []
        skipped = 0
        declared_total = 0
        for rel, info, is_dir in validated:
            parts = rel.split("/")
            if _skip_enabled(parts, cache_set) or (not is_dir and parts[-1] in _SKIP_FILE_NAMES):
                skipped += 1
                continue
            if not is_dir:
                if info.file_size > limits.max_source_file_bytes:
                    raise PayloadTooLargeError("归档中单个文件解压后超过大小上限", details={"limit": limits.max_source_file_bytes})
                declared_total += info.file_size
                if declared_total > limits.max_extracted_bytes:
                    raise PayloadTooLargeError(
                        f"归档解压后总大小超过上限（最多 {limits.max_extracted_bytes} 字节）",
                        details={"limit": limits.max_extracted_bytes},
                    )
            selected.append((rel, info, is_dir))
        files_written = 0
        bytes_written = 0
        for rel, info, is_dir in selected:
            if is_dir:
                _mkdir_member(dest, rel)
                continue
            try:
                with zf.open(info, "r") as src, _open_new_file(dest, rel) as dst:
                    count = 0
                    while True:
                        chunk = src.read(_CHUNK)
                        if not chunk:
                            break
                        count += len(chunk)
                        bytes_written += len(chunk)
                        if count > limits.max_source_file_bytes:
                            raise PayloadTooLargeError("归档中单个文件解压后超过大小上限", details={"limit": limits.max_source_file_bytes})
                        if bytes_written > limits.max_extracted_bytes:
                            raise PayloadTooLargeError(
                                f"归档解压后总大小超过上限（最多 {limits.max_extracted_bytes} 字节）",
                                details={"limit": limits.max_extracted_bytes},
                            )
                        dst.write(chunk)
                    if count != info.file_size:
                        raise ValidationError("归档成员声明大小与实际不符，已拒绝", details={"name": rel[:120]})
            except (zipfile.BadZipFile, OSError, EOFError, RuntimeError) as exc:
                if isinstance(exc, (PayloadTooLargeError, ValidationError)):
                    raise
                raise ValidationError("ZIP 归档解压失败（文件损坏）", details={"reason": type(exc).__name__}) from None
            files_written += 1
    return {"files": files_written, "bytes": bytes_written, "skipped": skipped, "kind": "zip"}


def _extract_tar(archive: Path, dest: Path, *, limits: Limits) -> dict[str, Any]:
    """Safely extract a TAR archive, rejecting links/devices/traversal and enforcing limits.

    @satisfies TW-LLR-039
    @satisfies TW-LLR-040
    @satisfies TW-LLR-050
    """

    try:
        tf = tarfile.open(archive, mode="r:*")
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise ValidationError("无法读取 TAR 归档（文件损坏或格式不符）", details={"reason": type(exc).__name__}) from None
    with tf:
        try:
            members = tf.getmembers()
        except (tarfile.TarError, OSError, EOFError) as exc:
            raise ValidationError("TAR 归档解压失败（文件损坏）", details={"reason": type(exc).__name__}) from None
        if len(members) > limits.max_archive_files:
            raise PayloadTooLargeError(
                f"归档成员数超过上限（最多 {limits.max_archive_files} 个）",
                details={"limit": limits.max_archive_files},
            )
        validated: list[tuple[str, tarfile.TarInfo, bool]] = []
        cache_dirs: set[str] = set()
        for member in members:
            rel = _bad_name(member.name)
            if rel is None:
                continue
            if member.issym() or member.islnk():
                raise ValidationError("归档包含符号链接或硬链接，已拒绝", details={"name": rel[:120]})
            if member.isdir():
                is_dir = True
            elif member.isreg():
                is_dir = False
            else:
                raise ValidationError("归档包含设备、FIFO 或其它特殊成员，已拒绝", details={"name": rel[:120]})
            if rel.rsplit("/", 1)[-1] == "CMakeCache.txt":
                parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
                if parent:
                    cache_dirs.add(parent)
            validated.append((rel, member, is_dir))
        cache_set = frozenset(cache_dirs)
        selected: list[tuple[str, tarfile.TarInfo, bool]] = []
        skipped = 0
        declared_total = 0
        for rel, member, is_dir in validated:
            parts = rel.split("/")
            if _skip_enabled(parts, cache_set) or (not is_dir and parts[-1] in _SKIP_FILE_NAMES):
                skipped += 1
                continue
            if not is_dir:
                if member.size < 0 or member.size > limits.max_source_file_bytes:
                    raise PayloadTooLargeError("归档中单个文件解压后超过大小上限", details={"limit": limits.max_source_file_bytes})
                declared_total += member.size
                if declared_total > limits.max_extracted_bytes:
                    raise PayloadTooLargeError(
                        f"归档解压后总大小超过上限（最多 {limits.max_extracted_bytes} 字节）",
                        details={"limit": limits.max_extracted_bytes},
                    )
            selected.append((rel, member, is_dir))
        files_written = 0
        bytes_written = 0
        for rel, member, is_dir in selected:
            if is_dir:
                _mkdir_member(dest, rel)
                continue
            try:
                src = tf.extractfile(member)
                if src is None:
                    raise ValidationError("TAR 归档成员无法读取", details={"name": rel[:120]})
                with src, _open_new_file(dest, rel) as dst:
                    count = 0
                    while True:
                        chunk = src.read(_CHUNK)
                        if not chunk:
                            break
                        count += len(chunk)
                        bytes_written += len(chunk)
                        if count > limits.max_source_file_bytes:
                            raise PayloadTooLargeError("归档中单个文件解压后超过大小上限", details={"limit": limits.max_source_file_bytes})
                        if bytes_written > limits.max_extracted_bytes:
                            raise PayloadTooLargeError(
                                f"归档解压后总大小超过上限（最多 {limits.max_extracted_bytes} 字节）",
                                details={"limit": limits.max_extracted_bytes},
                            )
                        dst.write(chunk)
                    if count != member.size:
                        raise ValidationError("归档成员声明大小与实际不符，已拒绝", details={"name": rel[:120]})
            except (tarfile.TarError, OSError, EOFError) as exc:
                raise ValidationError("TAR 归档解压失败（文件损坏）", details={"reason": type(exc).__name__}) from None
            files_written += 1
    return {"files": files_written, "bytes": bytes_written, "skipped": skipped, "kind": "tar"}


def extract_archive(archive: Path, filename: str, dest: Path, *, limits: Limits) -> dict[str, Any]:
    """Extract a zip/tar archive safely into an empty/new ``dest`` directory.

    @satisfies TW-LLR-039
    @satisfies TW-LLR-112
    """

    kind = require_archive_kind(filename)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    try:
        if kind == "zip":
            return _extract_zip(Path(archive), dest, limits=limits)
        return _extract_tar(Path(archive), dest, limits=limits)
    except (PayloadTooLargeError, ValidationError):
        raise
    except (OSError, EOFError, tarfile.TarError, zipfile.BadZipFile) as exc:
        raise ValidationError("归档解压失败", details={"reason": type(exc).__name__}) from None


_UNWRAP_TEMP_PREFIX = ".traceweave-unwrap-"
_REPARSE_POINT_FLAG = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def _is_link_or_reparse_point(st: os.stat_result) -> bool:
    """Return True for symbolic links and Windows reparse points (incl. junctions)."""

    if stat.S_ISLNK(st.st_mode):
        return True
    attributes = getattr(st, "st_file_attributes", 0)
    return bool(attributes & _REPARSE_POINT_FLAG)


def _is_plain_directory(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(st.st_mode) and not _is_link_or_reparse_point(st)


def _is_plain_file(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(st.st_mode) and not _is_link_or_reparse_point(st)


def _new_unwrap_temp_name(dest: Path, reserved: set[str]) -> Optional[str]:
    """Pick a collision-free hidden sibling name for the wrapper directory.

    ``reserved`` holds the wrapper name and every child name: after the wrapper
    is renamed away, a child is promoted to ``dest`` under its own name, so the
    temporary name must not clash with any of them (case-insensitively on
    Windows, where ``os.path.normcase`` folds case).

    @satisfies TW-LLR-041
    """

    taken = {os.path.normcase(name) for name in reserved}
    for _ in range(64):
        candidate = _UNWRAP_TEMP_PREFIX + uuid.uuid4().hex
        if os.path.normcase(candidate) in taken:
            continue
        if os.path.lexists(dest / candidate):
            continue
        return candidate
    return None


def _restore_after_failed_unwrap(dest: Path, temp: Path, wrapper_name: str, moved: list[str]) -> None:
    """Undo a partially applied promotion; raise OSError only if rollback fails.

    Nothing is ever deleted here: if a rename keeps failing, every file stays
    either at the ``dest`` root or inside the hidden temporary directory.

    @satisfies TW-LLR-041
    """

    wrapper = dest / wrapper_name
    temp_exists = os.path.lexists(temp)
    if not moved:
        if temp_exists and not os.path.lexists(wrapper):
            try:
                os.rename(temp, wrapper)
            except OSError as exc:
                raise OSError(f"自动解包失败且无法恢复包装目录 {wrapper_name!r}: {exc}") from exc
        return
    problems: list[str] = []
    if temp_exists:
        for child_name in reversed(moved):
            try:
                os.rename(dest / child_name, temp / child_name)
            except OSError as exc:
                problems.append(f"{child_name}: {exc}")
        if problems:
            raise OSError("自动解包失败且回滚未完成；文件均保留在目标目录中: " + "; ".join(problems))
        try:
            os.rename(temp, wrapper)
        except OSError as exc:
            raise OSError(f"自动解包失败且无法恢复包装目录 {wrapper_name!r}: {exc}") from exc
        return
    # Defensive: the temporary directory vanished unexpectedly. Recreate the
    # wrapper directory and move the already promoted children back into it.
    try:
        wrapper.mkdir()
    except OSError as exc:
        raise OSError(f"自动解包失败且无法恢复包装目录 {wrapper_name!r}: {exc}") from exc
    for child_name in reversed(moved):
        try:
            os.rename(dest / child_name, wrapper / child_name)
        except OSError as exc:
            problems.append(f"{child_name}: {exc}")
    if problems:
        raise OSError("自动解包失败且回滚未完成；文件均保留在目标目录中: " + "; ".join(problems))


def unwrap_single_top_directory(dest: Path) -> Optional[str]:
    """Promote the contents of a sole wrapper directory directly into ``dest``.

    A promotion happens only when all of the following hold:

    * ``dest`` is a real directory;
    * ``dest`` has exactly one top-level entry, which is a real directory
      (symbolic links, Windows junctions and other reparse points are refused);
    * that directory directly contains a regular ``CMakeLists.txt`` file;
    * ``dest`` itself has no ``CMakeLists.txt`` entry.

    The wrapper's children are then moved, unchanged, to ``dest`` — including
    hidden entries and empty directories — and the original wrapper name is
    returned.  Only one layer is ever removed: a nested directory is left as a
    normal subdirectory and is never inspected recursively.  When the
    conditions are not met nothing is touched and ``None`` is returned.

    The wrapper is first renamed to a unique hidden sibling so that a child
    having the same name as the wrapper can be promoted without clobbering
    anything.  If a rename fails midway the moved children are put back; a
    cleanly rolled back attempt returns ``None``.  ``OSError`` is raised only
    when the rollback itself cannot complete, in which case no file has been
    deleted and the surviving locations are named in the error.

    @satisfies TW-LLR-041
    """

    dest = Path(dest)
    if not _is_plain_directory(dest):
        return None
    try:
        with os.scandir(dest) as iterator:
            top_entries = [entry.name for entry in iterator]
    except OSError:
        return None
    if len(top_entries) != 1:
        return None
    wrapper_name = top_entries[0]
    wrapper = dest / wrapper_name
    if not _is_plain_directory(wrapper):
        return None
    if os.path.lexists(dest / "CMakeLists.txt"):
        return None
    if not _is_plain_file(wrapper / "CMakeLists.txt"):
        return None
    try:
        with os.scandir(wrapper) as iterator:
            child_names = sorted(entry.name for entry in iterator)
    except OSError:
        return None
    temp_name = _new_unwrap_temp_name(dest, {wrapper_name, *child_names})
    if temp_name is None:
        return None
    temp = dest / temp_name
    moved: list[str] = []
    try:
        os.rename(wrapper, temp)
        for child_name in child_names:
            os.rename(temp / child_name, dest / child_name)
            moved.append(child_name)
        with os.scandir(temp) as iterator:
            if next(iterator, None) is not None:
                raise OSError("包装目录在提升过程中发生了变化")
        os.rmdir(temp)
        return wrapper_name
    except BaseException as exc:
        try:
            _restore_after_failed_unwrap(dest, temp, wrapper_name, moved)
        except OSError as rollback_exc:
            raise rollback_exc from exc
        if isinstance(exc, OSError):
            return None
        raise


def _skip_source_dir(name: str, path: str) -> bool:
    """Return True for skipped VCS/cache/build directories during source copying.

    @satisfies TW-LLR-040
    """

    if name in SKIP_DIR_NAMES or name.startswith("cmake-build-"):
        return True
    try:
        return os.path.isfile(os.path.join(path, "CMakeCache.txt"))
    except OSError:
        return False


def copy_source_tree(source_root: Path, dest: Path, *, limits: Limits) -> dict[str, Any]:
    """Copy a local source directory into a fresh snapshot, ignoring build/VCS dirs.

    Symlinks and special files are never followed or copied; they are counted as
    skipped.  The caller is responsible for having checked that ``source_root``
    is an allowed real directory.  Limits are enforced during the copy.

    @satisfies TW-LLR-043
    @satisfies TW-LLR-050
    """

    source_root = Path(source_root)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    stats = {"files": 0, "bytes": 0, "skipped": 0}

    def walk(src_dir: Path, rel_parts: tuple[str, ...]) -> None:
        try:
            entries = sorted(os.scandir(src_dir), key=lambda e: e.name)
        except OSError as exc:
            raise ValidationError("无法读取源码目录", details={"reason": exc.strerror or type(exc).__name__}) from None
        for entry in entries:
            name = entry.name
            rel = "/".join(rel_parts + (name,))
            target = dest.joinpath(*rel_parts, name)
            try:
                is_symlink = entry.is_symlink()
                is_dir = entry.is_dir(follow_symlinks=False)
                is_file = entry.is_file(follow_symlinks=False)
            except OSError:
                stats["skipped"] += 1
                continue
            if is_symlink or (not is_dir and not is_file):
                stats["skipped"] += 1
                continue
            if is_dir:
                if _skip_source_dir(name, entry.path):
                    stats["skipped"] += 1
                    continue
                target.mkdir(exist_ok=True)
                walk(Path(entry.path), rel_parts + (name,))
                continue
            if name in _SKIP_FILE_NAMES or name in ("CMakeCache.txt", "CMakeFiles"):
                stats["skipped"] += 1
                continue
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                stats["skipped"] += 1
                continue
            if st.st_size > limits.max_source_file_bytes:
                raise PayloadTooLargeError(
                    "源码文件超过单文件大小上限",
                    details={"limit": limits.max_source_file_bytes},
                )
            if stats["files"] + 1 > limits.max_source_files:
                raise PayloadTooLargeError(
                    f"源码文件数超过上限（最多 {limits.max_source_files} 个）",
                    details={"limit": limits.max_source_files},
                )
            if stats["bytes"] + st.st_size > limits.max_source_bytes:
                raise PayloadTooLargeError(
                    f"源码总大小超过上限（最多 {limits.max_source_bytes} 字节）",
                    details={"limit": limits.max_source_bytes},
                )
            try:
                with open(entry.path, "rb") as src, open(target, "xb") as dst:
                    count = 0
                    while True:
                        chunk = src.read(_CHUNK)
                        if not chunk:
                            break
                        count += len(chunk)
                        stats["bytes"] += len(chunk)
                        if count > limits.max_source_file_bytes or stats["bytes"] > limits.max_source_bytes:
                            raise PayloadTooLargeError("源码大小超过上限", details={"limit": limits.max_source_bytes})
                        dst.write(chunk)
            except PayloadTooLargeError:
                raise
            except OSError as exc:
                raise ValidationError("复制源码文件失败", details={"reason": exc.strerror or type(exc).__name__}) from None
            stats["files"] += 1

    walk(source_root, ())
    return stats


def tree_digest(root: Path) -> str:
    """Deterministic digest over relative paths and file content hashes.

    @satisfies TW-LLR-043
    """

    root = Path(root)
    digest = hashlib.sha256()
    files: list[str] = []
    for base, dirs, names in os.walk(root):
        dirs.sort()
        for name in sorted(names):
            full = Path(base) / name
            if full.is_file() and not full.is_symlink():
                files.append(full.relative_to(root).as_posix())
    for rel in sorted(files):
        h = hashlib.sha256()
        with open(root.joinpath(*rel.split("/")), "rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
        digest.update(json.dumps([rel, h.hexdigest()], ensure_ascii=False).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def remove_tree(path: Path) -> None:
    """Best-effort recursive removal used only for our own staging dirs."""

    shutil.rmtree(path, ignore_errors=True)
