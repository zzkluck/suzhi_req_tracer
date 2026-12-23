"""Read-only, static CMake project inspection for the multi-step import UI.

This module never runs CMake and never produces evidence.  It reads
``CMakeLists.txt`` / ``CMakePresets.json`` and describes visible configure
presets plus configuration names implied by the selected preset's generator
and cache variables.  The real configure/File API scan remains the authority.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional as Opt, Tuple

from .ingestion import _frozen  # noqa: F401  ensures project_import is importable
from traceweave_import.presets import read_presets_file, resolve_preset  # type: ignore

_CMAKE_MIN_RE = re.compile(r"cmake_minimum_required\s*\(\s*VERSION\s+([0-9]+(?:\.[0-9]+){0,3})", re.I)
_MULTI_DEFAULT_CONFIGS = {
    "visual studio": ["Debug", "Release", "MinSizeRel", "RelWithDebInfo"],
    "xcode": ["Debug", "Release", "MinSizeRel", "RelWithDebInfo"],
    "ninja multi-config": ["Debug", "Release", "RelWithDebInfo"],
}


def _is_multi_config_generator(generator: Opt[str]) -> bool:
    """Return True for generators that support multiple build configurations.

    @satisfies TW-LLR-046
    """

    if not isinstance(generator, str):
        return False
    lowered = generator.strip().lower()
    return lowered.startswith(("visual studio", "xcode")) or "ninja multi-config" in lowered


def _generator_configuration_defaults(generator: str) -> Tuple[List[str], bool]:
    """Return known default configurations for a multi-config generator.

    @satisfies TW-LLR-045
    @satisfies TW-LLR-046
    """

    lowered = generator.strip().lower()
    for marker, names in _MULTI_DEFAULT_CONFIGS.items():
        if marker in lowered:
            return list(names), True
    return [], False


def _preset_summary(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Project one resolved configure preset into the public summary fields.

    @satisfies TW-LLR-045
    """

    resolved_cache = entry.get("cacheVariables") if isinstance(entry.get("cacheVariables"), dict) else {}
    return {
        "name": entry.get("name"),
        "displayName": entry.get("displayName") or entry.get("name"),
        "description": entry.get("description") or "",
        "generator": entry.get("generator"),
        "buildType": resolved_cache.get("CMAKE_BUILD_TYPE"),
        "architecture": entry.get("architecture"),
        "toolset": entry.get("toolset"),
        "inherits": entry.get("inherits", []),
    }


def inspect_project_tree(source_dir: Path, *, preset: Opt[str] = None) -> Dict[str, Any]:
    """Describe a staged project directory without executing CMake.

    @satisfies TW-LLR-044
    @satisfies TW-LLR-045
    @satisfies TW-LLR-046
    """

    root = Path(source_dir)
    cmake_lists = root / "CMakeLists.txt"
    cmake_min: Opt[str] = None
    if cmake_lists.is_file():
        try:
            head = cmake_lists.read_bytes()[:65536].decode("utf-8-sig", "replace")
            match = _CMAKE_MIN_RE.search(head)
            if match:
                cmake_min = match.group(1)
        except OSError:
            pass

    raw, preset_error = read_presets_file(root)
    preset_path = root / "CMakePresets.json"
    preset_version: Opt[int] = None
    if preset_path.is_file() and preset_error is None:
        try:
            import json

            parsed = json.loads(preset_path.read_text(encoding="utf-8-sig"))
            if isinstance(parsed, dict) and isinstance(parsed.get("version"), int):
                preset_version = parsed["version"]
        except (OSError, ValueError):
            pass

    available_names = [entry["name"] for entry in raw if entry.get("hidden") is not True]
    presets: List[Dict[str, Any]] = []
    if preset_error is None:
        for entry in raw:
            name = entry["name"]
            if entry.get("hidden") is True:
                continue
            try:
                resolved = resolve_preset(raw, name, root)
                res_cache = resolved.get("cacheVariables") or {}
                summary = _preset_summary({
                    **resolved,
                    "name": name,
                    "cacheVariables": res_cache,
                })
                presets.append(summary)
            except Exception as exc:  # malformed individual preset: keep it visible with reason
                presets.append({
                    "name": name,
                    "displayName": entry.get("displayName") or name,
                    "description": entry.get("description") or "",
                    "generator": entry.get("generator"),
                    "buildType": None,
                    "architecture": entry.get("architecture") if isinstance(entry.get("architecture"), str) else None,
                    "toolset": entry.get("toolset") if isinstance(entry.get("toolset"), str) else None,
                    "inherits": entry.get("inherits", []),
                    "error": getattr(exc, "message", str(exc)),
                })

    result: Dict[str, Any] = {
        "hasCMakeLists": cmake_lists.is_file(),
        "cmakeListsPath": "CMakeLists.txt" if cmake_lists.is_file() else None,
        "cmakeMinimumRequired": cmake_min,
        "presetFile": {"present": preset_path.is_file(), "version": preset_version},
        "presetError": getattr(preset_error, "message", None) if preset_error is not None else None,
        "presets": presets,
        "preset": None,
        "generator": None,
        "generatorMultiConfig": None,
        "configurations": [],
        "configurationsSource": "unselected",
        "defaultConfiguration": None,
        "requiresConfigurationSelection": False,
        "buildType": None,
    }
    if preset is None:
        return result
    if preset_error is not None:
        raise preset_error
    selected = resolve_preset(raw, preset, root)
    cache = selected.get("cacheVariables") or {}
    generator = selected.get("generator")
    multi = _is_multi_config_generator(generator)
    configurations: List[str] = []
    source_kind = "unknown"
    raw_configs = cache.get("CMAKE_CONFIGURATION_TYPES")
    if isinstance(raw_configs, str) and raw_configs.strip():
        for item in raw_configs.split(";"):
            name = item.strip()
            if name and name not in configurations:
                configurations.append(name)
        source_kind = "preset-cache"
    elif multi and isinstance(generator, str):
        configurations, known = _generator_configuration_defaults(generator)
        source_kind = "generator-default" if known else "unknown"
    else:
        bt = cache.get("CMAKE_BUILD_TYPE")
        if isinstance(bt, str) and bt.strip():
            configurations = [bt.strip()]
            source_kind = "single-config"
    default_cfg = "Release" if "Release" in configurations else (configurations[0] if configurations else None)
    result.update({
        "preset": _preset_summary({**selected, "name": preset, "cacheVariables": cache}),
        "generator": generator,
        "generatorMultiConfig": multi,
        "configurations": configurations,
        "configurationsSource": source_kind,
        "defaultConfiguration": default_cfg,
        "requiresConfigurationSelection": bool(multi and len(configurations) > 1),
        "buildType": cache.get("CMAKE_BUILD_TYPE"),
        "availablePresetNames": available_names,
    })
    return result
