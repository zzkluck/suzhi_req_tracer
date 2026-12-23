"""Translate a real CMake codemodel-v2 reply into traceweave.project-scan/v1.

No source file is parsed to discover a build graph: targets, translation
units, headers, generated files, include directories, defines, flags and
language standards come from CMake's own File API reply.  The only source-text
observation made here is a deliberately lightweight, explicitly non-authoritative
``@satisfies`` doc-comment line scan for onboarding hints.
"""

from __future__ import annotations

import fnmatch
import os
import platform
import re
import shlex
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from . import cmake_api
from .errors import TraceWeaveImportError
from .presets import listing_from_raw, read_presets_file, resolve_preset

SCAN_SCHEMA_VERSION = "traceweave.project-scan/v1"

# Target types that can contribute compiled artifacts / sources to evidence.
CODE_TARGET_TYPES = {
    "STATIC_LIBRARY",
    "SHARED_LIBRARY",
    "MODULE_LIBRARY",
    "OBJECT_LIBRARY",
    "EXECUTABLE",
}

_HEADER_SUFFIXES = {
    ".h",
    ".hh",
    ".hpp",
    ".hxx",
    ".h++",
    ".inl",
    ".inc",
    ".ipp",
    ".ixx",
    ".tcc",
}

# --- Transparent automatic scope policy (see README §Scope) -----------------
# Tokens are matched against whole underscore/dot/dash-separated words of the
# CMake target name (and target FOLDER property), case-insensitively.
TEST_TOKENS = {"test", "tests", "testing", "unittest", "unittests", "spec", "specs", "ut", "smoke"}
TOOLCHAIN_TOKENS = {
    "tool",
    "tools",
    "toolchain",
    "toolchains",
    "codegen",
    "gen",
    "generator",
    "generators",
    "format",
    "formatter",
    "lint",
    "linter",
    "docs",
    "doc",
    "doxygen",
    "packaging",
    "package",
    "install",
}
OTHER_NON_PRODUCTION_TOKENS = {
    "bench",
    "benchmark",
    "benchmarks",
    "perf",
    "performance",
    "example",
    "examples",
    "sample",
    "samples",
    "demo",
    "demos",
}

_ID_TOKEN_RE = re.compile(r"SSY[-_][A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*")
_SATISFIES_LINE_RE = re.compile(
    r"^[ \t]*(?:\*+|//+|/\*+)?[ \t]*(?:@|\\)satisfies\b[ \t]*(.*?)[ \t]*(?:\*/)?[ \t]*$"
)


def _fail(code: str, message: str, **details: Any) -> TraceWeaveImportError:
    return TraceWeaveImportError(code, message, details or None)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _name_tokens(name: str) -> List[str]:
    expanded = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    return [token for token in re.split(r"[^a-z0-9]+", expanded.lower()) if token]


def classify_target(name: str, target_type: str, folder: Optional[str] = None) -> Tuple[str, bool, str]:
    """Return ``(scope, included, reason)`` for one target under auto policy.

    This is a deliberately conservative naming/folder/type policy, not a claim
    about what the code is.  Every target stays in the output so a reviewer can
    override the policy with an explicit target pattern.
    """

    tokens = set(_name_tokens(name))
    if folder:
        tokens.update(_name_tokens(str(folder)))
    if tokens & TEST_TOKENS:
        return "test", False, "excluded:test-target"
    if tokens & TOOLCHAIN_TOKENS:
        return "toolchain", False, "excluded:toolchain-target"
    if target_type not in CODE_TARGET_TYPES:
        return "other", False, "excluded:other-target"
    if tokens & OTHER_NON_PRODUCTION_TOKENS:
        return "other", False, "excluded:other-target"
    return "production", True, "included:production-target"


def parse_define(raw: str) -> Tuple[str, str]:
    if not isinstance(raw, str) or "=" not in raw:
        raise _fail("INVALID_DEFINE", "-D values must have the form NAME=VALUE", value=raw)
    left, value = raw.split("=", 1)
    name = left.split(":", 1)[0]
    if not name or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
        raise _fail("INVALID_DEFINE", "-D variable names must be valid identifier tokens", value=raw)
    return name, value


def _rel_posix(path: str | Path, root: Path) -> str:
    """Lexical path relative to root, always POSIX separators; never absolute on POSIX."""

    candidate = os.path.normpath(str(path))
    if not os.path.isabs(candidate):
        candidate = os.path.normpath(os.path.join(str(root), candidate))
    try:
        rel = os.path.relpath(candidate, str(root))
    except ValueError:  # different drive on Windows; retain a stable relative-like spelling
        rel = candidate.replace("\\", "/").lstrip("/")
        return rel
    return Path(rel).as_posix()


def _is_within(child: Path, parent: Path) -> bool:
    try:
        return os.path.commonpath([str(child), str(parent)]) == str(parent)
    except ValueError:
        return False


def _compiler_by_language(toolchains: Iterable[Dict[str, Any]]) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, str]]:
    details: Dict[str, Dict[str, Any]] = {}
    labels: Dict[str, str] = {}
    for toolchain in toolchains:
        language = toolchain.get("language")
        compiler = toolchain.get("compiler")
        if not isinstance(language, str) or not isinstance(compiler, dict):
            continue
        identifier = compiler.get("id")
        version = compiler.get("version")
        label = " ".join(str(part) for part in (identifier, version) if part)
        if label:
            labels[language] = label
        details[language] = {
            "id": identifier,
            "version": version,
            "executable": Path(str(compiler.get("path"))).name if compiler.get("path") else None,
        }
    return details, labels


def _normalise_flags(fragments: Iterable[Any]) -> List[str]:
    flags: List[str] = []
    for fragment in fragments:
        text = fragment.get("fragment") if isinstance(fragment, dict) else fragment
        if not isinstance(text, str):
            continue
        try:
            flags.extend(shlex.split(text, posix=True))
        except ValueError:
            flags.append(text.strip())
    return [flag for flag in flags if flag]


def _language_standard(group: Dict[str, Any]) -> Optional[str]:
    standard = group.get("languageStandard")
    if isinstance(standard, dict):
        value = standard.get("standard")
        return None if value is None else str(value)
    if standard is not None:
        return str(standard)
    return None


def _normalise_compile_group(group: Dict[str, Any], source_dir: Path, labels: Mapping[str, str]) -> Dict[str, Any]:
    language = group.get("language")
    language = str(language) if language is not None else "UNKNOWN"
    includes: List[str] = []
    for include in group.get("includes", []) or []:
        path = include.get("path") if isinstance(include, dict) else include
        if isinstance(path, str) and path:
            rel = _rel_posix(path, source_dir)
            if rel not in includes:
                includes.append(rel)
    # codemodel-v2 compileGroups[].defines is an array of objects shaped like
    # {"backtrace": N, "define": "NAME=VALUE"} (some CMake versions emit plain
    # strings).  Normalise to the actual definition text, never a repr of a dict.
    defines: List[str] = []
    for item in group.get("defines", []) or []:
        value = item.get("define") if isinstance(item, dict) else item
        if value is not None:
            defines.append(str(value))
    flags = _normalise_flags(group.get("compileCommandFragments", []) or [])
    normalised: Dict[str, Any] = {
        "language": language,
        "compiler": labels.get(language, "unknown"),
        "includes": includes,
        "defines": defines,
        "flags": flags,
        "languageStandard": _language_standard(group),
    }
    return normalised


def observe_annotations(text: str) -> List[Dict[str, Any]]:
    """Lightweight doc-comment-line observation, not the traceability engine.

    Only a line whose leading comment marker is followed by ``@satisfies`` or
    ``\\satisfies`` is observed.  Whether the tag is valid, anchored to a real
    declaration, or refers to an approved requirement is deliberately left to
    the frozen TraceWeave engine and to DOORS onboarding review.
    """

    observations: List[Dict[str, Any]] = []
    for number, line in enumerate(text.splitlines(), start=1):
        match = _SATISFIES_LINE_RE.match(line)
        if not match:
            continue
        ids: List[str] = []
        for token in _ID_TOKEN_RE.findall(match.group(1)):
            if token not in ids:
                ids.append(token)
        observations.append({"tag": "@satisfies", "llrIds": ids, "line": number})
    return observations


def _read_annotations(path: Path) -> List[Dict[str, Any]]:
    try:
        if not path.is_file():
            return []
        return observe_annotations(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return []


def _check_source(source: str | Path) -> Path:
    try:
        raw = Path(source).expanduser()
    except (TypeError, ValueError, OSError):
        raise _fail("INVALID_SOURCE", "--source must be a filesystem path") from None
    if not raw.exists():
        raise _fail("SOURCE_NOT_FOUND", "the source path does not exist", source=str(source))
    if raw.is_file():
        if raw.name != "CMakeLists.txt":
            raise _fail(
                "INVALID_SOURCE",
                "--source must be a project directory (or its CMakeLists.txt), not another file",
            )
        raw = raw.parent
    if not raw.is_dir():
        raise _fail("INVALID_SOURCE", "--source is not a directory")
    try:
        resolved = raw.resolve(strict=True)
    except OSError:
        raise _fail("INVALID_SOURCE", "the source directory cannot be resolved") from None
    if not (resolved / "CMakeLists.txt").is_file():
        raise _fail(
            "MISSING_CMAKELISTS",
            "the source directory has no top-level CMakeLists.txt",
        )
    return resolved


def _select_configuration(
    codemodel: Dict[str, Any], requested: Optional[str]
) -> Dict[str, Any]:
    configurations = codemodel.get("configurations")
    if not isinstance(configurations, list) or not configurations:
        raise _fail("FILE_API_NO_CONFIGURATIONS", "the codemodel reply contains no configurations")
    valid = [config for config in configurations if isinstance(config, dict)]
    names = [str(config.get("name", "")) for config in valid]
    if len(valid) > 1:
        if requested is None:
            raise _fail(
                "MULTI_CONFIG_REQUIRES_CONFIG",
                "this reply describes multiple configurations; pass --config <name> explicitly (the importer never guesses)",
                available=names,
                generatorMultiConfig=True,
            )
        for config in valid:
            if str(config.get("name", "")) == requested:
                return config
        raise _fail(
            "UNKNOWN_CONFIG",
            f"configuration {requested!r} is not present in the codemodel reply",
            requested=requested,
            available=names,
        )
    selected = valid[0]
    actual_name = str(selected.get("name", ""))
    if requested is not None and requested != actual_name:
        raise _fail(
            "UNKNOWN_CONFIG",
            f"configuration {requested!r} does not match the reply's only configuration",
            requested=requested,
            available=[actual_name],
        )
    return selected


def _write_sidecar(build_dir: Path, payload: Dict[str, Any]) -> None:
    try:
        import json

        (build_dir / cmake_api.SIDECAR_NAME).write_text(
            json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    except OSError:
        # Metadata for a later offline read is a convenience only.
        pass


def _read_sidecar(build_dir: Path) -> Optional[Dict[str, Any]]:
    path = build_dir / cmake_api.SIDECAR_NAME
    try:
        if not path.is_file():
            return None
        import json

        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def scan_project(
    source: str | Path,
    *,
    preset: Optional[str] = None,
    build_dir: Optional[str | Path] = None,
    generator: Optional[str] = None,
    build_type: Optional[str] = None,
    defines: Sequence[str] = (),
    include_targets: Sequence[str] = (),
    exclude_targets: Sequence[str] = (),
    config_name: Optional[str] = None,
    cmake: Optional[str] = None,
    from_existing_reply: Optional[str | Path] = None,
    no_configure: bool = False,
    timeout: Optional[float] = 300.0,
    generated_at: Optional[str] = None,
    _context_sink: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Scan a CMake project and return the project-scan document.

    Fresh mode runs one real configure in ``build_dir`` (or an auto-cleaned
    temporary directory).  Offline mode reads an existing reply without
    starting any process.  The function never writes ``--out`` itself.
    """

    if generated_at is not None and not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$", generated_at):
        raise _fail("INVALID_GENERATED_AT", "--generated-at must be an ISO-8601 UTC timestamp ending in Z")
    if from_existing_reply is not None and no_configure:
        raise _fail("INVALID_ARGUMENTS", "--from-existing-reply already implies offline mode; do not combine it with --no-configure")
    if from_existing_reply is not None and build_dir is not None:
        if Path(from_existing_reply).expanduser().resolve(strict=False) != Path(build_dir).expanduser().resolve(strict=False):
            raise _fail("INVALID_ARGUMENTS", "--from-existing-reply and --build-dir must name the same directory when both are given")

    source_dir = _check_source(source)
    warnings: List[str] = []

    # Resolve preset metadata regardless of mode so a bad requested preset is
    # always a clear error.  Offline mode does not infer which preset produced
    # an arbitrary existing reply; it only knows what a previous importer run
    # recorded in its own sidecar.
    raw_presets, preset_error = read_presets_file(source_dir)
    selected_preset: Optional[Dict[str, Any]] = None
    if preset is not None:
        if preset_error is not None:
            raise preset_error
        selected_preset = resolve_preset(raw_presets, preset, source_dir)
    presets_listing: List[Dict[str, Any]] = []
    if preset_error is None:
        try:
            presets_listing = listing_from_raw(raw_presets, source_dir)
            for item in presets_listing:
                item["selected"] = bool(preset is not None and item["name"] == preset)
        except TraceWeaveImportError as exc:
            if preset is not None:
                raise
            warnings.append(f"preset-listing-unavailable:{exc.code}")
            presets_listing = []
    else:
        warnings.append(f"preset-listing-unavailable:{preset_error.code}")

    effective_cache: Dict[str, str] = {}
    environment_overrides: Dict[str, str] = {}
    architecture: Optional[str] = None
    toolset: Optional[str] = None
    effective_generator: Optional[str] = generator
    if selected_preset is not None:
        effective_cache.update(selected_preset.get("cacheVariables", {}))
        environment_overrides.update(selected_preset.get("environment", {}))
        architecture = selected_preset.get("architecture")
        toolset = selected_preset.get("toolset")
        if effective_generator is None:
            effective_generator = selected_preset.get("generator")
        if selected_preset.get("toolchainFile"):
            effective_cache["CMAKE_TOOLCHAIN_FILE"] = selected_preset["toolchainFile"]
    if build_type is not None:
        if not str(build_type).strip():
            raise _fail("INVALID_BUILD_TYPE", "--build-type must not be empty")
        effective_cache["CMAKE_BUILD_TYPE"] = str(build_type)
    for raw_define in defines:
        key, value = parse_define(raw_define)
        effective_cache[key] = value
    for pattern in list(include_targets) + list(exclude_targets):
        if not isinstance(pattern, str) or not pattern:
            raise _fail("INVALID_TARGET_PATTERN", "target patterns must be non-empty glob strings")

    offline = from_existing_reply is not None or no_configure
    temp_root: Optional[Path] = None
    sidecar_info: Optional[Dict[str, Any]] = None
    if offline:
        raw_build = from_existing_reply if from_existing_reply is not None else build_dir
        if raw_build is None:
            raise _fail(
                "OFFLINE_BUILD_DIR_REQUIRED",
                "--no-configure needs --build-dir DIR; alternatively pass --from-existing-reply DIR",
            )
        reply_build_dir = Path(raw_build).expanduser().resolve(strict=False)
        if not reply_build_dir.is_dir():
            raise _fail("BUILD_DIR_NOT_FOUND", "the existing File API build directory does not exist")
        sidecar_info = _read_sidecar(reply_build_dir)
        reply = cmake_api.read_reply(reply_build_dir)
        warnings.append("offline-reply:cmake-not-invoked")
    else:
        if build_dir is not None:
            reply_build_dir = Path(build_dir).expanduser().resolve(strict=False)
            if reply_build_dir.exists() and not reply_build_dir.is_dir():
                raise _fail("BUILD_DIR_NOT_DIRECTORY", "--build-dir exists but is not a directory")
        else:
            temp_root = Path(tempfile.mkdtemp(prefix="traceweave-import-")).resolve()
            reply_build_dir = temp_root
        cmake_exe = cmake or os.environ.get("CMAKE") or shutil.which("cmake")
        if not cmake_exe:
            if temp_root is not None:
                shutil.rmtree(temp_root, ignore_errors=True)
            raise _fail("CMAKE_NOT_FOUND", "no cmake executable found; pass --cmake, set CMAKE, or put cmake on PATH")
        try:
            reply_build_dir.mkdir(parents=True, exist_ok=True)
            cmake_api.prepare_query(reply_build_dir)
            cmake_api.run_configure(
                cmake_exe=cmake_exe,
                source_dir=source_dir,
                build_dir=reply_build_dir,
                generator=effective_generator,
                cache_variables=effective_cache,
                environment_overrides=environment_overrides,
                architecture=architecture,
                toolset=toolset,
                timeout=timeout,
            )
            reply = cmake_api.read_reply(reply_build_dir)
        except TraceWeaveImportError:
            if temp_root is not None:
                shutil.rmtree(temp_root, ignore_errors=True)
            raise

    try:
        return _assemble_scan(
            source_dir=source_dir,
            build_dir=reply_build_dir,
            reply=reply,
            offline=offline,
            warnings=warnings,
            preset=preset,
            selected_preset=selected_preset,
            presets_listing=presets_listing,
            effective_cache=effective_cache,
            effective_generator=generator,
            include_targets=include_targets,
            exclude_targets=exclude_targets,
            config_name=config_name,
            generated_at=generated_at or utc_now(),
            sidecar_info=sidecar_info,
            _context_sink=_context_sink,
        )
    finally:
        if temp_root is not None:
            shutil.rmtree(temp_root, ignore_errors=True)


def _assemble_scan(
    *,
    source_dir: Path,
    build_dir: Path,
    reply: cmake_api.FileApiReply,
    offline: bool,
    warnings: List[str],
    preset: Optional[str],
    selected_preset: Optional[Dict[str, Any]],
    presets_listing: List[Dict[str, Any]],
    effective_cache: Dict[str, str],
    effective_generator: Optional[str],
    include_targets: Sequence[str],
    exclude_targets: Sequence[str],
    config_name: Optional[str],
    generated_at: str,
    sidecar_info: Optional[Dict[str, Any]],
    _context_sink: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    codemodel = reply.codemodel
    if not isinstance(codemodel.get("configurations"), list):
        raise _fail("FILE_API_INVALID_REPLY", "codemodel reply has no configurations array", object="codemodel")

    # An offline importer sidecar can restore the original selection metadata.
    # It never replaces the File API graph itself, which is always re-read.
    known_cache: Dict[str, str] = dict(effective_cache)
    if offline and isinstance(sidecar_info, dict):
        if sidecar_info.get("schema") == "traceweave.import-build-sidecar/v1":
            if preset is None and isinstance(sidecar_info.get("preset"), str):
                preset = sidecar_info["preset"]
                for item in presets_listing:
                    item["selected"] = item["name"] == preset
            if isinstance(sidecar_info.get("cacheVariables"), dict):
                known_cache.update({str(k): str(v) for k, v in sidecar_info["cacheVariables"].items()})

    selected_config = _select_configuration(codemodel, config_name)
    config_text = str(selected_config.get("name", "") or "")
    compiler_details, compiler_labels = _compiler_by_language(reply.toolchains)
    if not reply.toolchains:
        warnings.append("toolchain-info-unavailable")

    cache_value_build_type = reply.cache_value("CMAKE_BUILD_TYPE")
    build_type_out: Optional[str] = config_text or cache_value_build_type or None
    generator_name = reply.generator or effective_generator
    if generator_name is None:
        generator_name = ""

    raw_target_entries = selected_config.get("targets", []) or []
    target_records: List[Dict[str, Any]] = []
    # source display path -> aggregation state
    aggregated: Dict[str, Dict[str, Any]] = {}

    for raw_target in raw_target_entries:
        if not isinstance(raw_target, dict) or not isinstance(raw_target.get("jsonFile"), str):
            raise _fail("FILE_API_INVALID_REPLY", "a codemodel target entry lacks jsonFile", object="codemodel.targets")
        target = reply.read_target(raw_target["jsonFile"])
        name = target.get("name")
        if not isinstance(name, str) or not name:
            name = raw_target.get("name")
        if not isinstance(name, str) or not name:
            raise _fail("FILE_API_INVALID_REPLY", "a target object has no name", object="target")
        target_type = str(target.get("type") or "UNKNOWN")
        folder_raw = target.get("folder")
        folder = folder_raw if isinstance(folder_raw, str) else None
        scope, included, reason = classify_target(name, target_type, folder)
        exclude_hit = any(fnmatch.fnmatchcase(name, pattern) for pattern in exclude_targets)
        include_hit = any(fnmatch.fnmatchcase(name, pattern) for pattern in include_targets)
        if exclude_hit:
            scope, included, reason = "other", False, "excluded:exclude-target-override"
        elif include_hit:
            scope, included, reason = "production", True, "included:include-target-override"

        groups_raw = target.get("compileGroups", []) or []
        compile_groups = [
            _normalise_compile_group(group, source_dir, compiler_labels)
            for group in groups_raw
            if isinstance(group, dict)
        ]
        artifact_names: List[str] = []
        for artifact in target.get("artifacts", []) or []:
            raw_artifact = artifact.get("path") if isinstance(artifact, dict) else artifact
            if isinstance(raw_artifact, str) and raw_artifact:
                rel_artifact = _rel_posix(raw_artifact, build_dir)
                if rel_artifact not in artifact_names:
                    artifact_names.append(rel_artifact)

        target_source_paths: List[str] = []
        for raw_source in target.get("sources", []) or []:
            if not isinstance(raw_source, dict) or not isinstance(raw_source.get("path"), str):
                continue
            raw_path = raw_source["path"]
            if os.path.isabs(raw_path):
                absolute = Path(os.path.normpath(raw_path))
            else:
                absolute = Path(os.path.normpath(os.path.join(str(source_dir), raw_path)))
            display = _rel_posix(absolute, source_dir)

            flag_generated = raw_source.get("isGenerated")
            if isinstance(flag_generated, bool):
                is_generated = flag_generated
            else:
                is_generated = build_dir != source_dir and _is_within(absolute, build_dir)
            # A generated output inside the source tree is still generated when
            # CMake explicitly says so; when it lives under the build directory
            # CMake may omit isGenerated on older releases.
            compile_group_index = raw_source.get("compileGroupIndex")
            compiled_group: Optional[Dict[str, Any]] = None
            if type(compile_group_index) is int and 0 <= compile_group_index < len(compile_groups):
                compiled_group = compile_groups[compile_group_index]
            elif "compileGroupIndex" not in raw_source and build_dir != source_dir and _is_within(absolute, build_dir):
                is_generated = True
            if compiled_group is not None:
                roles = ["translation_unit"]
            elif absolute.suffix.lower() in _HEADER_SUFFIXES:
                roles = ["header"]
            else:
                roles = ["other_source"]
            if not is_generated and not absolute.exists():
                warning = f"source-not-on-disk:{display}"
                if warning not in warnings:
                    warnings.append(warning)

            if display not in target_source_paths:
                target_source_paths.append(display)
            state = aggregated.get(display)
            if state is None:
                state = {
                    "file": display,
                    "absolute": absolute,
                    "generated": False,
                    "roles": [],
                    "languages": [],
                    "targets": [],
                    "target_scopes": [],
                    "target_included": [],
                    "target_reasons": [],
                    "compile": None,
                }
                aggregated[display] = state
            state["generated"] = state["generated"] or is_generated
            for role in roles:
                if role not in state["roles"]:
                    state["roles"].append(role)
            if name not in state["targets"]:
                state["targets"].append(name)
                state["target_scopes"].append(scope)
                state["target_included"].append(included)
                state["target_reasons"].append(reason)
            if compiled_group is not None:
                language = compiled_group["language"]
                if language not in state["languages"]:
                    state["languages"].append(language)
                if state["compile"] is None or (included and not state.get("_compile_included", False)):
                    state["compile"] = compiled_group
                    state["_compile_included"] = included

        target_records.append(
            {
                "name": name,
                "type": target_type,
                "scope": scope,
                "included": included,
                "reason": reason,
                "artifacts": artifact_names,
                "sources": target_source_paths,
                "compileGroups": compile_groups,
            }
        )

    target_records.sort(key=lambda item: item["name"])

    sources: List[Dict[str, Any]] = []
    for display in sorted(aggregated):
        state = aggregated[display]
        is_generated = bool(state["generated"])
        if is_generated:
            scope, included, reason = "generated", False, "excluded:generated-artifact"
        elif any(state["target_included"]):
            scope, included = "production", True
            if any(
                inc and why == "included:include-target-override"
                for inc, why in zip(state["target_included"], state["target_reasons"])
            ):
                reason = "included:include-target-override"
            else:
                reason = "included:production-target"
        else:
            included = False
            reasons = list(zip(state["target_scopes"], state["target_reasons"]))
            if any(why == "excluded:exclude-target-override" for _scope, why in reasons):
                scope, reason = "other", "excluded:exclude-target-override"
            elif any(target_scope == "test" for target_scope, _why in reasons):
                scope, reason = "test", "excluded:test-target"
            elif any(target_scope == "toolchain" for target_scope, _why in reasons):
                scope, reason = "toolchain", "excluded:toolchain-target"
            else:
                scope, reason = "other", "excluded:other-target"

        roles = [role for role in ("translation_unit", "header", "other_source") if role in state["roles"]]
        annotations = _read_annotations(state["absolute"]) if not is_generated else []
        entry: Dict[str, Any] = {
            "file": display,
            "roles": roles,
            "languages": sorted(state["languages"]),
            "targets": sorted(state["targets"]),
            "scope": scope,
            "included": included,
            "reason": reason,
            "generated": is_generated,
            "annotations": annotations,
        }
        if state["compile"] is not None:
            entry["compile"] = state["compile"]
        sources.append(entry)

    included_sources = [source for source in sources if source["included"]]
    excluded_sources = [source for source in sources if not source["included"]]
    translation_units = sum(1 for source in included_sources if "translation_unit" in source["roles"])
    headers = sum(1 for source in included_sources if "header" in source["roles"])
    generated_count = sum(1 for source in sources if source["generated"])
    observed_ids: List[str] = []
    annotation_lines_observed = 0
    annotations_observed = 0
    for source in included_sources:
        for annotation in source.get("annotations", []):
            annotation_lines_observed += 1
            # One doc line may carry several comma-separated IDs; count each
            # observed label so this is comparable to the engine's
            # totalAnnotations input tally (it is still only an observation,
            # not a claim that the engine will anchor every tag).
            annotations_observed += len(annotation["llrIds"])
            for llr_id in annotation["llrIds"]:
                if llr_id not in observed_ids:
                    observed_ids.append(llr_id)

    project_name: Optional[str] = reply.cache_value("CMAKE_PROJECT_NAME")
    if not project_name:
        projects = selected_config.get("projects") or []
        if projects and isinstance(projects[0], dict):
            project_name = str(projects[0].get("name") or "") or None
    project_name = project_name or source_dir.name
    project_description = reply.cache_value("CMAKE_PROJECT_DESCRIPTION") or ""

    if offline and not (isinstance(sidecar_info, dict) and isinstance(sidecar_info.get("cacheVariables"), dict)):
        # A reply produced by a foreign CI run has no importer sidecar.  Its
        # cache-v2 reply still carries project BOOL options; report those
        # rather than inventing which preset was used.
        for cache_name, cache_entry in reply.cache_entries.items():
            if cache_name.startswith("CMAKE_") or cache_name in known_cache:
                continue
            if isinstance(cache_entry, dict) and cache_entry.get("type") == "BOOL":
                value = cache_entry.get("value")
                if isinstance(value, dict):
                    value = value.get("value")
                if value is not None:
                    known_cache[cache_name] = str(value)

    defines_out = [f"{key}={value}" for key, value in known_cache.items() if not key.startswith("CMAKE_")]

    summary = {
        "targetsTotal": len(target_records),
        "targetsIncluded": sum(1 for target in target_records if target["included"]),
        "translationUnits": translation_units,
        "headers": headers,
        "generated": generated_count,
        "excluded": len(excluded_sources),
        "uniqueSourceFiles": len(sources),
        "includedSourceFiles": len(included_sources),
        "excludedSourceFiles": len(excluded_sources),
        "llrIdsObserved": len(observed_ids),
        "annotationsObserved": annotations_observed,
        "annotationLinesObserved": annotation_lines_observed,
    }

    # Pick the first compiled language's compiler as the headline identity.
    headline_compiler: Optional[str] = None
    for label in compiler_labels.values():
        headline_compiler = headline_compiler or label
    if headline_compiler is None:
        for group in (g for target in target_records for g in target["compileGroups"]):
            if group["compiler"] != "unknown":
                headline_compiler = group["compiler"]
                break
    if headline_compiler is None:
        headline_compiler = "unknown"

    tool_versions: Dict[str, Any] = {
        "cmake": reply.cmake_version,
        "generator": generator_name,
        "python": platform.python_version(),
        "compilers": dict(compiler_labels),
    }
    if offline and reply.cmake_version is None:
        cached = reply.cache_value("CMAKE_CACHE_MAJOR_VERSION")
        if cached is not None:
            tool_versions["cmake"] = ".".join(
                str(reply.cache_value(f"CMAKE_CACHE_{part}_VERSION"))
                for part in ("MAJOR", "MINOR", "PATCH")
            )
    # A single-config generator may have no configuration name if
    # CMAKE_BUILD_TYPE was not supplied.  That is a legitimate empty build
    # type, not a guessed one.
    resolved_build_type = build_type_out
    if not resolved_build_type and not config_text:
        resolved_build_type = None

    result: Dict[str, Any] = {
        "schemaVersion": SCAN_SCHEMA_VERSION,
        "generatedAt": generated_at,
        "project": {
            "name": project_name,
            "description": project_description,
            "sourceDir": ".",
        },
        "cmake": {
            "version": tool_versions["cmake"],
            "generator": generator_name,
            "preset": preset,
            "buildType": resolved_build_type,
            "binaryDir": _rel_posix(build_dir, source_dir),
            "system": f"{platform.system()}-{platform.machine()}",
        },
        "config": {
            "preset": preset,
            "defines": defines_out,
            "compiler": headline_compiler,
            "configName": config_text,
            "cacheVariables": dict(known_cache),
        },
        "presets": presets_listing,
        "summary": summary,
        "sources": sources,
        "includedSources": included_sources,
        "excludedSources": excluded_sources,
        "targets": target_records,
        "warnings": warnings,
        "toolVersions": tool_versions,
    }

    if not offline:
        _write_sidecar(
            build_dir,
            {
                "schema": "traceweave.import-build-sidecar/v1",
                "preset": preset,
                "configName": config_text,
                "cacheVariables": known_cache,
            },
        )
    if _context_sink is not None:
        _context_sink.update(
            {
                "mode": "offline" if offline else "configure",
                "sourceDir": str(source_dir),
                "buildDir": str(build_dir),
                "replyDir": str(reply.reply_dir),
                "codemodelFile": str(reply.codemodel_file),
            }
        )
    return result
