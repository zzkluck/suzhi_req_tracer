"""Engine configuration: defaults, optional ``traceweave.json``, path filtering."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, FrozenSet, Optional

from .errors import ConfigError
from .modelio import strict_json_loads

DEFAULT_ID_PATTERN = r"SSY[-_][A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*"

#: File suffixes scanned by default and the ``language`` value reported for them.
DEFAULT_EXTENSIONS: Dict[str, str] = {
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".hh": "cpp",
    ".hxx": "cpp",
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
}

#: Directory names that are never descended into.  Hidden directories are also skipped.
EXCLUDED_DIRS: FrozenSet[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        "dist",
        "build",
        "out",
        "coverage",
        "target",
        "bin",
        "obj",
        "__pycache__",
        ".venv",
        "venv",
        ".idea",
        ".vscode",
        ".cache",
        ".next",
        ".tox",
        ".nox",
        ".eggs",
    }
)

CONFIG_FILENAME = "traceweave.json"
CONFIG_KEYS = {
    "name",
    "description",
    "baseline",
    "idPattern",
    "codeExtensions",
    "excludeDirs",
    "project",
}


@dataclass(frozen=True)
class EngineConfig:
    """Resolved configuration for one build."""

    # None means "fall back to the workspace directory's basename".
    name: Optional[str] = None
    description: str = ""
    baseline: str = ""
    id_pattern: str = DEFAULT_ID_PATTERN
    code_extensions: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_EXTENSIONS))
    excluded_dirs: FrozenSet[str] = field(default_factory=lambda: EXCLUDED_DIRS)
    config_path: Optional[str] = None
    # Extra project metadata forwarded into model.project unchanged (e.g. englishName, snapshotDate).
    project_extras: Dict[str, Any] = field(default_factory=dict)

    def compiled_id_pattern(self) -> re.Pattern[str]:
        try:
            return re.compile(self.id_pattern)
        except re.error as exc:
            where = f" (from {self.config_path})" if self.config_path else ""
            raise ConfigError(f"invalid requirement ID pattern {self.id_pattern!r}{where}: {exc}") from exc


def read_json_object(path: Path, what: str) -> dict:
    """Read a UTF-8 (optionally BOM-prefixed) JSON object with actionable errors.

    Parsing uses the same strict JSON rules as model loading.

    @satisfies TW-LLR-156
    @satisfies TW-LLR-159
    """
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ConfigError(f"cannot read {what} {path}: {exc.strerror or exc}") from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ConfigError(f"{what} {path} is not valid UTF-8: {exc}") from exc
    try:
        data = strict_json_loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{what} {path} is not valid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})") from exc
    except (ValueError, OverflowError, RecursionError) as exc:
        raise ConfigError(f"{what} {path} is not valid strict JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{what} {path} must contain a JSON object at the top level")
    return data


def _as_string(data: dict, key: str, source: str) -> str:
    value = data[key]
    if not isinstance(value, str):
        raise ConfigError(f"{source}: {key!r} must be a string")
    return value


def _extensions_from_json(value: object, source: str) -> Dict[str, str]:
    if isinstance(value, list):
        result: Dict[str, str] = {}
        for item in value:
            if not isinstance(item, str):
                raise ConfigError(f"{source}: 'codeExtensions' entries must be strings such as '.c'")
            ext = item.lower()
            if not re.fullmatch(r"\.[a-z0-9_+]+", ext):
                raise ConfigError(f"{source}: invalid code extension {item!r}; expected a suffix such as '.c'")
            result[ext] = DEFAULT_EXTENSIONS.get(ext, "cpp" if ext not in {".h", ".inc"} else "c")
        if not result:
            raise ConfigError(f"{source}: 'codeExtensions' must not be empty")
        return result
    if isinstance(value, dict):
        result = {}
        for ext, language in value.items():
            if not isinstance(ext, str) or not re.fullmatch(r"\.[A-Za-z0-9_+]+", ext):
                raise ConfigError(f"{source}: invalid code extension {ext!r}; expected a suffix such as '.c'")
            if not isinstance(language, str) or not language.strip():
                raise ConfigError(f"{source}: language for {ext!r} must be a non-empty string")
            result[ext.lower()] = language.strip()
        if not result:
            raise ConfigError(f"{source}: 'codeExtensions' must not be empty")
        return result
    raise ConfigError(f"{source}: 'codeExtensions' must be a list of suffixes or an object mapping suffix to language")


def load_config(workspace: Path, path: Optional[Path] = None) -> EngineConfig:
    """Load the explicit config file, else ``<workspace>/traceweave.json`` when present.

    Unknown keys are rejected so that a typo in a project config cannot silently
    fall back to a different requirement ID pattern.

    @satisfies TW-LLR-159
    """
    explicit = path is not None
    config_path = path
    if config_path is None:
        candidate = workspace / CONFIG_FILENAME
        if candidate.is_file():
            config_path = candidate
    if config_path is None:
        return EngineConfig()
    if not config_path.is_file():
        if explicit:
            raise ConfigError(f"config file not found: {config_path}")
        return EngineConfig()

    data = read_json_object(config_path, "config file")
    unknown = sorted(set(data) - CONFIG_KEYS)
    if unknown:
        raise ConfigError(
            f"config file {config_path}: unknown key(s) {', '.join(unknown)}; supported keys are {', '.join(sorted(CONFIG_KEYS))}"
        )
    source = str(config_path)
    kwargs = {}
    for key in ("name", "description", "baseline", "idPattern"):
        if key in data:
            kwargs[key if key != "idPattern" else "id_pattern"] = _as_string(data, key, source)
    extras: Dict[str, Any] = {}
    if "project" in data:
        nested = data["project"]
        if not isinstance(nested, dict):
            raise ConfigError(f"{source}: 'project' must be an object of project metadata strings")
        # The nested project block may carry name/description/baseline as well;
        # top-level convenience keys win over it.  Any other string keys are
        # forwarded untouched into model.project (englishName, snapshotDate, ...).
        for key, value in nested.items():
            if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", key):
                raise ConfigError(f"{source}: invalid project metadata key {key!r}")
            if isinstance(value, str):
                if key in ("name", "description", "baseline"):
                    if key not in data and key not in kwargs:
                        kwargs[key if key != "idPattern" else "id_pattern"] = value
                else:
                    extras[key] = value
            elif isinstance(value, (int, float, bool)) or value is None:
                if key in ("name", "description", "baseline"):
                    raise ConfigError(f"{source}: project.{key} must be a string")
                extras[key] = value
            elif isinstance(value, list) and all(isinstance(item, str) for item in value):
                extras[key] = list(value)
            else:
                raise ConfigError(
                    f"{source}: project.{key} must be a string, number, boolean, null, or list of strings"
                )
    code_extensions = None
    if "codeExtensions" in data:
        code_extensions = _extensions_from_json(data["codeExtensions"], source)
    extra_excluded: FrozenSet[str] = frozenset()
    if "excludeDirs" in data:
        value = data["excludeDirs"]
        if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
            raise ConfigError(f"{source}: 'excludeDirs' must be a list of non-empty directory names")
        for name in value:
            if "/" in name or "\\" in name or name in {".", ".."}:
                raise ConfigError(f"{source}: 'excludeDirs' entries must be plain directory names, got {name!r}")
        extra_excluded = frozenset(value)
    result = EngineConfig(**kwargs)
    if code_extensions is not None:
        result = EngineConfig(
            name=result.name,
            description=result.description,
            baseline=result.baseline,
            id_pattern=result.id_pattern,
            code_extensions=code_extensions,
            excluded_dirs=EXCLUDED_DIRS | extra_excluded,
            config_path=str(config_path),
            project_extras=extras,
        )
    else:
        result = EngineConfig(
            name=result.name,
            description=result.description,
            baseline=result.baseline,
            id_pattern=result.id_pattern,
            code_extensions=result.code_extensions,
            excluded_dirs=EXCLUDED_DIRS | extra_excluded,
            config_path=str(config_path),
            project_extras=extras,
        )
    return result


def with_overrides(
    base: EngineConfig,
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    baseline: Optional[str] = None,
    id_pattern: Optional[str] = None,
) -> EngineConfig:
    """Return a copy with explicit CLI values taking precedence over the config file.

    @satisfies TW-LLR-159
    """
    return EngineConfig(
        name=name if name is not None else base.name,
        description=description if description is not None else base.description,
        baseline=baseline if baseline is not None else base.baseline,
        id_pattern=id_pattern if id_pattern is not None else base.id_pattern,
        code_extensions=dict(base.code_extensions),
        excluded_dirs=base.excluded_dirs,
        config_path=base.config_path,
        project_extras=dict(base.project_extras),
    )


def is_excluded_dir(name: str, excluded: FrozenSet[str]) -> bool:
    """Hidden directories, version-control/build dirs, and configured names are skipped."""
    return name in excluded or name.startswith(".")


def relative_posix(path: Path, root: Path) -> str:
    """Stable POSIX relative path (never backslashes, never a leading slash)."""
    rel = os.path.relpath(str(path), str(root))
    rel = rel.replace(os.sep, "/")
    if os.altsep:
        rel = rel.replace(os.altsep, "/")
    return rel
