"""Small, explicit CMakePresets.json reader.

Only the configure-relevant fields needed by the importer are resolved:
``name``, ``displayName``, ``description``, ``hidden``, ``inherits``,
``generator``, ``toolchainFile``, ``environment``, ``architecture``,
``toolset`` and ``cacheVariables``.  Macros used by those fields are expanded.
Unsupported constructs fail loudly instead of being silently ignored.
"""

from __future__ import annotations

import json
import platform
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .errors import TraceWeaveImportError

PRESET_FILE = "CMakePresets.json"

# Fields that may legitimately appear in a configurePreset but do not alter
# which sources this importer discovers.  They are accepted without action.
_IGNORED_CONFIGURE_FIELDS = {
    "vendor",
    "warnings",
    "errors",
    "debug",
    "graphviz",
    "installDir",
    "output",
    "print",
    "jsonFile",
}

_UNSUPPORTED_CONFIGURE_FIELDS = {
    "include",
    "conditions",
    "tested",
}


def _fail(code: str, message: str, **details: Any) -> TraceWeaveImportError:
    return TraceWeaveImportError(code, message, details or None)


def _expand_macros(value: Any, source_dir: Path, preset_file: Path, preset_name: str) -> Any:
    """Expand the documented preset macros in strings, dicts and lists."""

    if isinstance(value, list):
        return [_expand_macros(item, source_dir, preset_file, preset_name) for item in value]
    if isinstance(value, dict):
        return {
            key: _expand_macros(item, source_dir, preset_file, preset_name)
            for key, item in value.items()
        }
    if not isinstance(value, str):
        return value
    replacements = {
        "${sourceDir}": str(source_dir),
        "${sourceParentDir}": str(source_dir.parent),
        "${sourceDirName}": source_dir.name,
        "${presetName}": preset_name,
        "${fileDir}": str(preset_file.parent),
        "${dollar}": "$",
        "${hostSystemName}": platform.system(),
        "${pathListSep}": ":" if platform.system() != "Windows" else ";",
    }
    result = value
    for macro, replacement in replacements.items():
        result = result.replace(macro, replacement)
    # Environment references may appear in cache values/environment.  Expand
    # existing variables, leave unknown ones untouched so CMake can report them.
    while "$env{" in result:
        start = result.index("$env{")
        end = result.find("}", start)
        if end < 0:
            break
        import os

        name = result[start + 5 : end]
        replacement = os.environ.get(name, result[start : end + 1])
        result = result[:start] + replacement + result[end + 1 :]
    return result


def read_presets_file(source_dir: Path) -> Tuple[List[Dict[str, Any]], Optional[TraceWeaveImportError]]:
    """Return the raw configurePresets list, or an error object (file missing optional)."""

    preset_file = source_dir / PRESET_FILE
    if not preset_file.is_file():
        return [], None
    try:
        text = preset_file.read_text(encoding="utf-8-sig")
    except OSError as exc:
        return [], _fail("PRESET_FILE_UNREADABLE", f"cannot read {PRESET_FILE}: {exc.strerror or exc}")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return [], _fail(
            "PRESET_FILE_INVALID",
            f"{PRESET_FILE} is not valid JSON: {exc.msg}",
            line=exc.lineno,
            column=exc.colno,
        )
    if not isinstance(data, dict):
        return [], _fail("PRESET_FILE_INVALID", f"{PRESET_FILE} root must be a JSON object")
    version = data.get("version")
    if not isinstance(version, int):
        return [], _fail("PRESET_FILE_INVALID", f"{PRESET_FILE} is missing an integer 'version'")
    if "include" in data:
        return [], _fail(
            "PRESET_INCLUDE_UNSUPPORTED",
            "CMakePresets.json 'include' is not supported by this importer; use a self-contained preset file",
        )
    raw = data.get("configurePresets", [])
    if not isinstance(raw, list):
        return [], _fail("PRESET_FILE_INVALID", "configurePresets must be a JSON array")
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str) or not entry["name"]:
            return [], _fail(
                "PRESET_FILE_INVALID",
                f"configurePresets[{index}] must be an object with a non-empty string 'name'",
            )
    return raw, None


# CMake's configure preset inheritance explicitly excludes these fields:
# a hidden preset is meant to be inherited by selectable children, and name /
# display metadata always belongs to the concrete child being resolved.
_NOT_INHERITED_FIELDS = frozenset({"name", "hidden", "inherits", "description", "displayName"})


def _merge_preset(base: Dict[str, Any], overlay: Dict[str, Any], *, inherited: bool = False) -> Dict[str, Any]:
    merged = dict(base)
    for key, value in overlay.items():
        if inherited and key in _NOT_INHERITED_FIELDS:
            continue
        if key in ("cacheVariables", "environment"):
            combined = dict(base.get(key) or {})
            combined.update(value or {})
            merged[key] = combined
        else:
            merged[key] = value
    return merged


def resolve_preset(
    raw_presets: List[Dict[str, Any]],
    name: str,
    source_dir: Path,
    preset_file: Optional[Path] = None,
) -> Dict[str, Any]:
    """Resolve one configure preset including its ``inherits`` chain."""

    by_name = {entry["name"]: entry for entry in raw_presets}
    if name not in by_name:
        raise _fail(
            "PRESET_NOT_FOUND",
            f"configure preset {name!r} is not defined in CMakePresets.json",
            preset=name,
            available=sorted(by_name),
        )
    preset_file = preset_file or (source_dir / PRESET_FILE)

    def resolve_one(item: str, stack: List[str]) -> Dict[str, Any]:
        if item in stack:
            raise _fail(
                "PRESET_INHERIT_CYCLE",
                "CMakePresets.json configurePresets inherits cycle: " + " -> ".join(stack + [item]),
            )
        if item not in by_name:
            raise _fail(
                "PRESET_PARENT_NOT_FOUND",
                f"preset inherits unknown parent {item!r}",
                preset=item,
                chain=stack + [item],
            )
        entry = by_name[item]
        for field in _UNSUPPORTED_CONFIGURE_FIELDS:
            if field in entry:
                raise _fail(
                    "PRESET_UNSUPPORTED_FIELD",
                    f"configure preset {item!r} uses unsupported field {field!r}",
                    preset=item,
                    field=field,
                )
        parents = entry.get("inherits", [])
        if isinstance(parents, str):
            parents = [parents]
        if not isinstance(parents, list) or not all(isinstance(p, str) for p in parents):
            raise _fail("PRESET_FILE_INVALID", f"preset {item!r} has invalid 'inherits'")
        result: Dict[str, Any] = {}
        for parent in parents:
            result = _merge_preset(result, resolve_one(parent, stack + [item]), inherited=True)
        own = {k: v for k, v in entry.items() if k != "inherits"}
        return _merge_preset(result, own)

    resolved = resolve_one(name, [])
    resolved["name"] = name
    if resolved.get("hidden") is True:
        raise _fail(
            "PRESET_HIDDEN",
            f"configure preset {name!r} is hidden and cannot be selected",
            preset=name,
            available=sorted(n for n, e in by_name.items() if e.get("hidden") is not True),
        )
    cache: Dict[str, str] = {}
    raw_cache = resolved.get("cacheVariables") or {}
    if not isinstance(raw_cache, dict):
        raise _fail("PRESET_FILE_INVALID", f"preset {name!r} cacheVariables must be an object")
    for key, value in raw_cache.items():
        if isinstance(value, dict):
            if "value" not in value:
                raise _fail("PRESET_FILE_INVALID", f"preset {name!r} cacheVariables.{key} lacks 'value'")
            value = value["value"]
        expanded = _expand_macros(value, source_dir, preset_file, name)
        if isinstance(expanded, bool):
            expanded = "ON" if expanded else "OFF"
        cache[str(key)] = str(expanded)
    resolved["cacheVariables"] = cache
    environment = resolved.get("environment") or {}
    if not isinstance(environment, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in environment.items()
    ):
        raise _fail("PRESET_FILE_INVALID", f"preset {name!r} environment must map strings to strings")
    resolved["environment"] = {
        key: str(_expand_macros(value, source_dir, preset_file, name))
        for key, value in environment.items()
    }
    for key in ("generator", "toolchainFile", "architecture", "toolset", "displayName", "description"):
        if key in resolved and resolved[key] is not None and not isinstance(resolved[key], str):
            raise _fail("PRESET_FILE_INVALID", f"preset {name!r} field {key!r} must be a string")
        if isinstance(resolved.get(key), str):
            resolved[key] = _expand_macros(resolved[key], source_dir, preset_file, name)
    return resolved


def listing_from_raw(raw_presets: List[Dict[str, Any]], source_dir: Path) -> List[Dict[str, Any]]:
    """Return one metadata entry for every visible configure preset."""

    items: List[Dict[str, Any]] = []
    for entry in raw_presets:
        if entry.get("hidden") is True:
            continue
        resolved = resolve_preset(raw_presets, entry["name"], source_dir, source_dir / PRESET_FILE)
        cache = resolved["cacheVariables"]
        items.append(
            {
                "name": entry["name"],
                "displayName": resolved.get("displayName") or entry["name"],
                "description": resolved.get("description") or "",
                "generator": resolved.get("generator"),
                "buildType": cache.get("CMAKE_BUILD_TYPE"),
                "defines": [f"{k}={v}" for k, v in cache.items() if not k.startswith("CMAKE_")],
                "cacheVariables": cache,
                "inherits": entry.get("inherits", []),
                "hidden": False,
                "selected": False,
            }
        )
    return items
