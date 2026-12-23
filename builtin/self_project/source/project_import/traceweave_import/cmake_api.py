"""Real CMake configure + File API (codemodel-v2) transport.

Fresh mode writes an API query into the chosen build directory, runs CMake's
configure step once (never a build step), and reads the newly generated reply.
Offline mode reads a reply already present in a build/CI artifact directory and
never starts a subprocess.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from .errors import TraceWeaveImportError

# The importer requests only what it consumes: the target/source graph, the
# cache variables (generator/build type/compiler options) and toolchain facts.
QUERY_FILES: Tuple[str, ...] = ("codemodel-v2", "cache-v2", "toolchains-v1")

SIDECAR_NAME = ".traceweave-import.json"


def _error(code: str, message: str, **details: Any) -> TraceWeaveImportError:
    return TraceWeaveImportError(code, message, details or None)


def _tail(text: Optional[str], limit: int = 4000) -> str:
    if not text:
        return ""
    text = text.replace("\r\n", "\n").strip()
    if len(text) <= limit:
        return text
    return "…" + text[-limit:]


def prepare_query(build_dir: Path) -> None:
    """Create the File API query files and discard any stale reply directory."""

    api_root = build_dir / ".cmake" / "api" / "v1"
    query_dir = api_root / "query"
    reply_dir = api_root / "reply"
    try:
        query_dir.mkdir(parents=True, exist_ok=True)
        if reply_dir.exists() or reply_dir.is_symlink():
            if reply_dir.is_dir() and not reply_dir.is_symlink():
                shutil.rmtree(reply_dir)
            else:
                reply_dir.unlink()
        for name in QUERY_FILES:
            (query_dir / name).write_bytes(b"")
    except OSError as exc:
        raise _error(
            "BUILD_DIR_NOT_WRITABLE",
            "cannot prepare CMake File API query in the build directory",
            reason=exc.strerror or str(exc),
        ) from None


def run_configure(
    *,
    cmake_exe: str,
    source_dir: Path,
    build_dir: Path,
    generator: Optional[str],
    cache_variables: Mapping[str, str],
    environment_overrides: Optional[Mapping[str, str]] = None,
    architecture: Optional[str] = None,
    toolset: Optional[str] = None,
    timeout: Optional[float] = 300.0,
) -> Dict[str, Any]:
    """Run exactly one ``cmake -S ... -B ...`` configure; never builds."""

    command: List[str] = [cmake_exe, "-S", str(source_dir), "-B", str(build_dir)]
    if generator:
        command += ["-G", generator]
    if architecture:
        command += ["-A", architecture]
    if toolset:
        command += ["-T", toolset]
    for key, value in cache_variables.items():
        command += ["-D", f"{key}={value}"]

    environment = os.environ.copy()
    for key, value in (environment_overrides or {}).items():
        environment[key] = value

    try:
        completed = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise _error(
            "CONFIGURE_TIMEOUT",
            "CMake configure did not finish before the timeout",
            timeoutSeconds=timeout,
            stdoutTail=_tail(exc.stdout if isinstance(exc.stdout, str) else None),
            stderrTail=_tail(exc.stderr if isinstance(exc.stderr, str) else None),
        ) from None
    except FileNotFoundError:
        raise _error("CMAKE_NOT_FOUND", "the CMake executable could not be started", executable=cmake_exe) from None
    except OSError as exc:
        raise _error(
            "CONFIGURE_EXEC_FAILED",
            "starting the CMake configure process failed",
            reason=exc.strerror or str(exc),
        ) from None

    if completed.returncode != 0:
        raise _error(
            "CONFIGURE_FAILED",
            "CMake configure failed; no project scan was written",
            exitCode=completed.returncode,
            stdoutTail=_tail(completed.stdout),
            stderrTail=_tail(completed.stderr),
        )
    return {
        "exitCode": 0,
        "stdoutTail": _tail(completed.stdout, 2000),
        "stderrTail": _tail(completed.stderr, 2000),
    }


def _read_json_object(path: Path, label: str) -> Dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise _error("FILE_API_INCOMPLETE_REPLY", f"File API object {label} is missing", object=label) from None
    except (OSError, UnicodeDecodeError) as exc:
        raise _error(
            "FILE_API_INVALID_REPLY",
            f"File API object {label} could not be read",
            object=label,
            reason=str(getattr(exc, "strerror", None) or exc),
        ) from None
    except json.JSONDecodeError as exc:
        raise _error(
            "FILE_API_INVALID_REPLY",
            f"File API object {label} is not valid JSON",
            object=label,
            reason=exc.msg,
        ) from None
    if not isinstance(value, dict):
        raise _error("FILE_API_INVALID_REPLY", f"File API object {label} is not a JSON object", object=label)
    return value


@dataclass
class FileApiReply:
    """In-memory view of one codemodel-v2 File API reply directory."""

    reply_dir: Path
    index: Dict[str, Any]
    codemodel: Dict[str, Any]
    codemodel_file: Path
    cache_entries: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    cache: Optional[Dict[str, Any]] = None
    toolchains: List[Dict[str, Any]] = field(default_factory=list)
    toolchains_reply: Optional[Dict[str, Any]] = None

    def object_path(self, relative: str) -> Path:
        return self.reply_dir / relative

    def read_target(self, relative: str) -> Dict[str, Any]:
        candidate = (self.reply_dir / relative).resolve()
        try:
            candidate.relative_to(self.reply_dir.resolve())
        except ValueError:
            raise _error("FILE_API_INVALID_REPLY", "target jsonFile points outside the reply directory") from None
        return _read_json_object(candidate, "target")

    @property
    def cmake_version(self) -> Optional[str]:
        cmake = self.index.get("cmake")
        if isinstance(cmake, dict):
            version = cmake.get("version")
            if isinstance(version, dict) and isinstance(version.get("string"), str):
                return version["string"]
            parts = [version.get(k) for k in ("major", "minor", "patch")] if isinstance(version, dict) else []
            if all(isinstance(p, int) for p in parts):
                return ".".join(str(p) for p in parts)
        return None

    @property
    def generator(self) -> Optional[str]:
        cmake = self.index.get("cmake")
        if isinstance(cmake, dict):
            generator = cmake.get("generator")
            if isinstance(generator, dict) and isinstance(generator.get("name"), str):
                return generator["name"]
        for key in ("CMAKE_GENERATOR",):
            entry = self.cache_entries.get(key)
            if entry and isinstance(entry.get("value"), str):
                return entry["value"]
        return None

    @property
    def generator_multi_config(self) -> Optional[bool]:
        cmake = self.index.get("cmake")
        if isinstance(cmake, dict):
            generator = cmake.get("generator")
            if isinstance(generator, dict) and isinstance(generator.get("multiConfig"), bool):
                return generator["multiConfig"]
        return None

    def cache_value(self, name: str) -> Optional[str]:
        entry = self.cache_entries.get(name)
        if entry is None:
            return None
        value = entry.get("value")
        if isinstance(value, dict):
            value = value.get("value")
        return None if value is None else str(value)


def _resolve_object(index: Dict[str, Any], reply_dir: Path, kind: str) -> Optional[Tuple[Path, Dict[str, Any], Optional[Dict[str, Any]]]]:
    """Find a reply object and its version info in the index."""

    candidates: List[Dict[str, Any]] = []
    reply = index.get("reply")
    if isinstance(reply, dict):
        for key, value in reply.items():
            if isinstance(value, dict):
                candidates.append({"kind": value.get("kind"), **value})
    objects = index.get("objects")
    if isinstance(objects, list):
        candidates += [item for item in objects if isinstance(item, dict)]
    for item in candidates:
        if item.get("kind") == kind and isinstance(item.get("jsonFile"), str):
            path = (reply_dir / item["jsonFile"]).resolve()
            try:
                path.relative_to(reply_dir.resolve())
            except ValueError:
                raise _error("FILE_API_INVALID_REPLY", f"{kind} jsonFile points outside the reply directory") from None
            return path, item, item.get("version") if isinstance(item.get("version"), dict) else None
    return None


def read_reply(build_dir: Path) -> FileApiReply:
    """Read the newest index + codemodel-v2 reply from an existing build dir.

    This function is pure file I/O and never invokes CMake or any other process.
    """

    reply_dir = build_dir / ".cmake" / "api" / "v1" / "reply"
    if not reply_dir.is_dir():
        raise _error(
            "FILE_API_REPLY_NOT_FOUND",
            "no CMake File API reply directory was found; was the project configured with a codemodel-v2 query?",
            replyDirectory=".cmake/api/v1/reply",
        )
    indexes = sorted(reply_dir.glob("index-*.json"))
    if not indexes:
        raise _error(
            "FILE_API_REPLY_NOT_FOUND",
            "the File API reply directory contains no index-*.json",
            replyDirectory=".cmake/api/v1/reply",
        )
    index_file = indexes[-1]
    index = _read_json_object(index_file, "index")
    found = _resolve_object(index, reply_dir, "codemodel")
    if found is None:
        raise _error(
            "FILE_API_NO_CODEMODEL_V2",
            "the File API reply has no codemodel object; request codemodel-v2 in the query directory",
            index=index_file.name,
        )
    codemodel_file, codemodel_meta, version = found
    if not isinstance(version, dict):
        meta_version = codemodel_meta.get("version")
        version = meta_version if isinstance(meta_version, dict) else None
    if isinstance(version, dict) and version.get("major") is not None and version.get("major") != 2:
        raise _error(
            "FILE_API_UNSUPPORTED_CODEMODEL_VERSION",
            "only codemodel-v2 replies are supported",
            major=version.get("major"),
        )
    codemodel = _read_json_object(codemodel_file, "codemodel")
    if codemodel.get("kind") not in (None, "codemodel"):
        raise _error("FILE_API_INVALID_REPLY", "codemodel reply has an unexpected kind", object="codemodel")

    reply = FileApiReply(
        reply_dir=reply_dir,
        index=index,
        codemodel=codemodel,
        codemodel_file=codemodel_file,
    )
    cache_found = _resolve_object(index, reply_dir, "cache")
    if cache_found is not None:
        cache_file, _meta, _version = cache_found
        reply.cache = _read_json_object(cache_file, "cache")
        raw_entries = reply.cache.get("entries", [])
        if isinstance(raw_entries, list):
            reply.cache_entries = {
                str(entry["name"]): entry
                for entry in raw_entries
                if isinstance(entry, dict) and isinstance(entry.get("name"), str)
            }
    toolchains_found = _resolve_object(index, reply_dir, "toolchains")
    if toolchains_found is not None:
        toolchains_file, _meta, _version = toolchains_found
        reply.toolchains_reply = _read_json_object(toolchains_file, "toolchains")
        raw_toolchains = reply.toolchains_reply.get("toolchains", [])
        if isinstance(raw_toolchains, list):
            reply.toolchains = [item for item in raw_toolchains if isinstance(item, dict)]
    return reply
