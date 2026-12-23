#!/usr/bin/env python3
"""Build the repeatable TraceWeave Windows r8 intranet trial package.

This is NOT the frozen rc1/rc2 release builder.  It assembles the current
``0.2.0-alpha`` local platform, the built flagship, the repository's generated
read-only self-management baseline (``builtin/self_project/``), the legacy ADM
synthetic sample as an optional non-default reference, and Windows launchers
into one zip under ``release/platform-pilot/``.  No frozen release file is
touched.

Usage (repository root):

    python packaging/platform_pilot/build_pilot.py --build-ui --overwrite
    python packaging/platform_pilot/build_pilot.py --overwrite   # reuse studio/dist

Python 3.10+ standard library only.  ``--build-ui`` additionally needs Node/npm.
The r8 package's default selfcheck path only needs Python; CMake/Ninja/Clang are
only relevant to the optional legacy ADM sample import.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


DEFAULT_BASENAME = "traceweave-0.2.0-alpha-pilot-r8"
MANIFEST_SCHEMA = "traceweave.platform-pilot-package/v1"
BUILTIN_SELF_SCHEMA = "traceweave.builtin-self-project/v1"
BUILTIN_SOURCE_REL = ("builtin", "self_project")
BUILTIN_STAGING_REL = "builtin/self_project"
CLANG_SAMPLE_PRESET = "adm-core-clang"
ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)
EXCLUDED_DIR_NAMES = {"__pycache__", ".git", ".hg", ".svn", ".pytest_cache", ".mypy_cache", "node_modules"}
EXCLUDED_FILE_NAMES = {".DS_Store", "Thumbs.db"}
REQUIRED_TEMPLATE_FILES = (
    "Start-TraceWeave.cmd",
    "SelfCheck.cmd",
    "START-HERE.md",
    "REQUIREMENTS-GUIDE.md",
    "VERIFY.md",
    "SELF-MANAGEMENT.md",
    "pilot.config.json",
    "tools/pilot_env.cmd",
    "tools/pilot_launcher.py",
    "tools/pilot_selfcheck.py",
    "samples/README.md",
    "samples/adm/requirements/TOP.doors.csv",
    "samples/adm/requirements/HLR.doors.csv",
    "samples/adm/requirements/LLR.doors.csv",
    "samples/adm/requirements/TRACE_LINKS.doors.csv",
)

BUILTIN_FILE_ROLES = ("top", "high", "low", "links")
PYTHON_PACKAGE_ROOTS = (
    ("platform/traceweave_platform", "app/platform/traceweave_platform"),
    ("engine/traceweave_engine", "app/engine/traceweave_engine"),
    ("project_import/traceweave_import", "app/project_import/traceweave_import"),
    ("hierarchy/tw_hierarchy", "app/hierarchy/tw_hierarchy"),
)
CONSOLE_FILES = ("index.html", "styles.css", "app.js")


class BuildError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _skip(relative: Path) -> bool:
    return any(part in EXCLUDED_DIR_NAMES for part in relative.parts) or relative.name in EXCLUDED_FILE_NAMES


def _copy_tree(source: Path, destination: Path, predicate=None) -> int:
    if not source.is_dir():
        raise BuildError(f"缺少源目录：{source}")
    count = 0
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(source)
        if _skip(rel):
            continue
        if predicate is not None and not predicate(rel):
            continue
        target = destination.joinpath(*rel.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        count += 1
    return count


def _load_builtin_source(source_root: Path) -> Dict[str, Any]:
    """Fail-fast validation of the generated read-only self-management baseline.

    The repository-root ``builtin/self_project/`` is generated outside the
    packager (requirements + docs + real annotated source + the imported CI
    verification report).  The packager never rewrites its bytes; it only
    checks the manifest contract enough to refuse packaging a broken bundle,
    then copies the whole directory verbatim to ``<staging>/builtin/self_project``.
    Full semantic validation remains the platform loader's job at seed time.

    @satisfies TW-LLR-132
    """

    source_dir = source_root.joinpath(*BUILTIN_SOURCE_REL)
    manifest_path = source_dir / "manifest.json"
    if not source_dir.is_dir():
        raise BuildError(
            "缺少内置自管理基线目录 builtin/self_project；r8 默认项目必须随包内置只读自管理基线。"
            "请先生成并提交 builtin/self_project/manifest.json（traceweave.builtin-self-project/v1），再构建"
        )
    if not manifest_path.is_file():
        raise BuildError("内置自管理基线缺少 builtin/self_project/manifest.json，无法构建 r8 试用包")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BuildError(f"内置自管理基线 manifest.json 无法读取或不是有效 UTF-8 JSON：{exc}") from None
    if not isinstance(manifest, dict):
        raise BuildError("内置自管理基线 manifest.json 顶层必须是 JSON 对象")
    if manifest.get("schemaVersion") != BUILTIN_SELF_SCHEMA:
        raise BuildError(
            f"内置自管理基线 manifest.schemaVersion 必须为 {BUILTIN_SELF_SCHEMA}，"
            f"实际为 {manifest.get('schemaVersion')!r}"
        )
    seed_id = manifest.get("seedId")
    if not isinstance(seed_id, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:+-]{0,127}", seed_id) is None or ".." in seed_id:
        raise BuildError("内置自管理基线 manifest.seedId 缺失或格式不合法")
    builtin_key = manifest.get("builtinKey", "self")
    if not isinstance(builtin_key, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", builtin_key) is None:
        raise BuildError("内置自管理基线 manifest.builtinKey 格式不合法")
    for section in ("sourceRevision", "requirementSnapshot", "evidenceRevision"):
        if not isinstance(manifest.get(section), dict):
            raise BuildError(f"内置自管理基线 manifest.{section} 缺失或不是 JSON 对象")
    raw_files = manifest.get("files")
    if not isinstance(raw_files, list) or not raw_files:
        raise BuildError("内置自管理基线 manifest.files 必须是非空数组；拒绝打包空基线")
    root_resolved = source_dir.resolve()
    seen: set[str] = set()
    total_bytes = 0
    for index, entry in enumerate(raw_files):
        label = f"内置自管理基线 manifest.files[{index}]"
        if not isinstance(entry, dict):
            raise BuildError(f"{label} 必须是对象")
        rel = entry.get("path")
        if (
            not isinstance(rel, str)
            or not rel
            or len(rel) > 1024
            or "\\" in rel
            or rel.startswith("/")
            or "\x00" in rel
            or re.match(r"^[A-Za-z]:", rel) is not None
            or any(part in ("", ".", "..") for part in rel.split("/"))
        ):
            raise BuildError(f"{label}.path 不是规范的包内 POSIX 相对路径：{rel!r}")
        if rel == "manifest.json" or rel.startswith(".") or "/." in rel:
            raise BuildError(f"{label}.path 不得指向 manifest 或隐藏文件：{rel}")
        if rel in seen:
            raise BuildError(f"内置自管理基线 manifest.files 含重复路径：{rel}")
        seen.add(rel)
        sha = entry.get("sha256")
        if not isinstance(sha, str) or re.fullmatch(r"[0-9a-f]{64}", sha) is None:
            raise BuildError(f"{label}.sha256 必须是 64 位小写十六进制")
        size = entry.get("sizeBytes")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise BuildError(f"{label}.sizeBytes 必须是非负整数")
        full = source_dir.joinpath(*rel.split("/"))
        try:
            stat_result = full.lstat()
        except OSError:
            raise BuildError(f"内置自管理基线 manifest 列出的文件缺失：{rel}") from None
        if full.is_symlink() or not full.is_file():
            raise BuildError(f"内置自管理基线只能包含普通文件（不得是符号链接）：{rel}")
        try:
            full.resolve().relative_to(root_resolved)
        except (OSError, ValueError):
            raise BuildError(f"内置自管理基线文件越出 builtin/self_project：{rel}") from None
        if stat_result.st_size != size:
            raise BuildError(f"内置自管理基线文件大小与 manifest 不一致：{rel}（清单 {size}，实际 {stat_result.st_size}）")
        if sha256_file(full) != sha:
            raise BuildError(f"内置自管理基线文件 SHA-256 与 manifest 不一致：{rel}；请重新生成基线后再打包")
        total_bytes += size

    project = manifest.get("project") if isinstance(manifest.get("project"), dict) else {}
    project_id = project.get("id", "prj_builtin_self")
    project_name = project.get("name", "")
    if not isinstance(project_id, str) or not isinstance(project_name, str):
        raise BuildError("内置自管理基线 manifest.project.id/name 必须是字符串")
    req = manifest["requirementSnapshot"]
    raw_counts = req.get("counts")
    counts: Dict[str, int] = {}
    if raw_counts is not None:
        if not isinstance(raw_counts, dict):
            raise BuildError("内置自管理基线 manifest.requirementSnapshot.counts 必须是对象")
        for role in BUILTIN_FILE_ROLES:
            value = raw_counts.get(role)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise BuildError(f"内置自管理基线 requirementSnapshot.counts.{role} 必须是非负整数")
            counts[role] = value
    raw_reports = manifest.get("verificationReports")
    report_ids: List[str] = []
    if raw_reports is not None:
        if not isinstance(raw_reports, list):
            raise BuildError("内置自管理基线 manifest.verificationReports 必须是数组")
        for index, raw_report in enumerate(raw_reports):
            report_id = raw_report.get("id") if isinstance(raw_report, dict) else None
            if not isinstance(report_id, str) or not report_id.startswith("ver_"):
                raise BuildError(f"内置自管理基线 verificationReports[{index}].id 必须以 ver_ 开头")
            report_ids.append(report_id)
    return {
        "dir": source_dir,
        "manifest": manifest,
        "seedId": seed_id,
        "builtinKey": builtin_key,
        "projectId": project_id,
        "projectName": project_name,
        "counts": counts,
        "verificationReportIds": report_ids,
        "fileCount": len(raw_files),
        "totalBytes": total_bytes,
    }


def read_version(source_root: Path) -> str:
    text = (source_root / "platform" / "traceweave_platform" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if match is None:
        raise BuildError("无法从 platform/traceweave_platform/__init__.py 读取版本号")
    return match.group(1)


def git_commit(source_root: Path) -> Optional[str]:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(source_root), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=10, check=False,
        )
        commit = result.stdout.strip()
        return commit if result.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", commit) else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def git_tree_dirty(source_root: Path) -> Optional[bool]:
    """True when tracked/untracked work differs from HEAD; None if git unavailable."""

    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"], cwd=str(source_root), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", timeout=10, check=False,
        )
        return bool(result.stdout.strip()) if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def ensure_ui(source_root: Path, build_ui: bool) -> None:
    studio = source_root / "studio"
    index = studio / "dist" / "index.html"
    if build_ui:
        npm = shutil.which("npm.cmd") or shutil.which("npm")
        if npm is None:
            raise BuildError("--build-ui 需要 Node/npm，但 PATH 中未找到 npm")
        print(f"[build-ui] {npm} ci --no-audit --no-fund", flush=True)
        install = subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=str(studio), check=False)
        if install.returncode != 0:
            raise BuildError(f"npm ci 失败，退出码 {install.returncode}")
        print(f"[build-ui] {npm} run build", flush=True)
        built = subprocess.run([npm, "run", "build"], cwd=str(studio), check=False)
        if built.returncode != 0:
            raise BuildError(f"npm run build 失败，退出码 {built.returncode}")
    if not index.is_file() or index.stat().st_size < 10000:
        raise BuildError("studio/dist/index.html 不存在或异常；先执行 --build-ui，或确认前端已成功构建")


def _remove_generated_target(path: Path, output_root: Path) -> None:
    resolved = path.resolve()
    root = output_root.resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        raise BuildError(f"拒绝清理输出目录之外的路径：{resolved}") from None
    if resolved == root:
        raise BuildError("拒绝清理整个输出根目录")
    if resolved.is_dir():
        shutil.rmtree(resolved)
    elif resolved.exists():
        resolved.unlink()


def _write_checksum_file(staging: Path, include: Iterable[str]) -> int:
    """Write ``SHA256SUMS.txt`` covering every other staged file.

    @satisfies TW-LLR-135
    """

    lines = []
    for rel in sorted(include):
        lines.append(f"{sha256_file(staging / PurePosixPath(rel))}  {rel}")
    (staging / "SHA256SUMS.txt").write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return len(lines)


def _make_sample_zip(source_dir: Path, destination: Path) -> int:
    """Create the uploadable ADM source archive with stable entry metadata."""

    excluded_parts = {"build", "CMakeFiles", "_cmake_binary", ".traceweave-import.json"}
    files: List[Path] = []
    for path in sorted(source_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(source_dir)
        if _skip(rel):
            continue
        if any(part in excluded_parts or part.startswith("cmake-build-") for part in rel.parts):
            continue
        if path.name in {"CMakeCache.txt", ".traceweave-import.json"}:
            continue
        files.append(path)
    if not files:
        raise BuildError(f"样例源码目录为空：{source_dir}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            rel = path.relative_to(source_dir).as_posix()
            info = zipfile.ZipInfo(rel, date_time=ZIP_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return len(files)


def _find_sample_source(staging: Path) -> Path:
    candidates = [
        staging / "samples" / "adm" / "source",
        staging / "samples" / "adm" / "cmake-adm",
        staging / "samples" / "adm",
    ]
    for candidate in candidates:
        if (candidate / "CMakeLists.txt").is_file() and (candidate / "CMakePresets.json").is_file():
            return candidate
    raise BuildError("找不到 ADM 样例 CMake 源码根（需要 samples/adm/source/CMakeLists.txt 与 CMakePresets.json）")


def _append_clang_sample_preset(source_dir: Path) -> None:
    """Append a Ninja+Clang wrapper preset to the PACKAGED sample copy only.

    CMake on Windows prefers an installed MSVC cl.exe when a Ninja preset does
    not name a compiler.  The trial's actual developer environment is
    Clang20 + Ninja, so the packaged sample explicitly asks for ``clang`` from
    the caller's already-initialized PATH.  The repository fixture/template is
    not modified, and no Visual Studio generator or absolute tool path is
    introduced.
    """

    preset_path = source_dir / "CMakePresets.json"
    try:
        data = json.loads(preset_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise BuildError(f"样例 CMakePresets.json 无法读取或解析：{exc}") from None
    presets = data.get("configurePresets") if isinstance(data, dict) else None
    if not isinstance(presets, list) or not any(isinstance(item, dict) and item.get("name") == "adm-core" for item in presets):
        raise BuildError("样例 CMakePresets.json 缺少 adm-core 预设，无法附加 Clang 派生预设")
    if any(isinstance(item, dict) and item.get("name") == CLANG_SAMPLE_PRESET for item in presets):
        raise BuildError(f"模板样例已自带 {CLANG_SAMPLE_PRESET}，请同步更新构建器约定")
    presets.append(
        {
            "name": CLANG_SAMPLE_PRESET,
            "displayName": "ADM Core (Ninja, Clang from PATH)",
            "description": "Trial wrapper: inherits adm-core scope/options and explicitly selects the active clang compiler from PATH; configure only.",
            "inherits": "adm-core",
            "cacheVariables": {"CMAKE_C_COMPILER": {"type": "FILEPATH", "value": "clang"}},
        }
    )
    preset_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _bundle_timestamp(timestamp: Optional[str]) -> str:
    """Resolve the reproducible bundle timestamp (explicit, SOURCE_DATE_EPOCH, now).

    @satisfies TW-LLR-136
    """

    if timestamp:
        return timestamp
    epoch = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    if epoch:
        moment = datetime.fromtimestamp(int(epoch), tz=timezone.utc)
    else:
        moment = datetime.now(timezone.utc)
    return moment.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _deterministic_zip(staging: Path, basename: str, destination: Path) -> int:
    """Pack staged files into a byte-reproducible zip (sorted entries, fixed time).

    @satisfies TW-LLR-136
    """

    files = sorted(path for path in staging.rglob("*") if path.is_file())
    temporary = destination.with_name(destination.name + ".tmp")
    if temporary.exists():
        temporary.unlink()
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9, allowZip64=True) as archive:
        for path in files:
            rel = path.relative_to(staging).as_posix()
            arcname = (PurePosixPath(basename) / rel).as_posix()
            info = zipfile.ZipInfo(arcname, date_time=ZIP_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    os.replace(temporary, destination)
    return len(files)


def build_package(
    source_root: Path,
    output_dir: Path,
    *,
    build_ui: bool = False,
    overwrite: bool = False,
    basename: str = DEFAULT_BASENAME,
    timestamp: Optional[str] = None,
) -> Dict[str, Any]:
    """Whitelist-copy runtime + builtin baseline + templates and emit the r8 pilot zip.

    The package always bundles the generated read-only self-management baseline
    (``builtin/self_project/``) as the default project.  The synthetic ADM kit is
    retained only as an optional legacy reference sample.  MANIFEST.json,
    SHA256SUMS.txt, ``.zip.sha256`` and the build report describe the result.

    @satisfies TW-LLR-132
    """

    source_root = source_root.resolve()
    output_dir = output_dir.resolve()
    if not re.fullmatch(r"[A-Za-z0-9._-]+", basename):
        raise BuildError("basename 只允许 ASCII 字母、数字、点、下划线和连字符")
    templates = source_root / "packaging" / "platform_pilot" / "templates"
    for relative in REQUIRED_TEMPLATE_FILES:
        if not (templates / PurePosixPath(relative)).is_file():
            raise BuildError(f"打包模板缺少 {relative}；请先补齐模板再构建")
    # Fail fast before touching any output: the r8 default project is the
    # generated read-only self-management baseline; never emit a package
    # without it, and never rewrite its bytes while copying.
    builtin_info = _load_builtin_source(source_root)
    ensure_ui(source_root, build_ui)
    version = read_version(source_root)
    output_dir.mkdir(parents=True, exist_ok=True)
    staging = output_dir / basename
    zip_path = output_dir / f"{basename}.zip"
    checksum_path = output_dir / f"{basename}.zip.sha256"
    report_path = output_dir / f"{basename}.build.json"
    if not overwrite:
        for path in (staging, zip_path, checksum_path, report_path):
            if path.exists():
                raise BuildError(f"输出已存在：{path}；若确认重建请加 --overwrite")
    for path in (staging, zip_path, checksum_path, report_path):
        if path.exists():
            _remove_generated_target(path, output_dir)
    staging.mkdir(parents=True)

    # 1) whitelisted Python runtime packages
    copied: Dict[str, int] = {}
    for source_rel, dest_rel in PYTHON_PACKAGE_ROOTS:
        destination = staging / PurePosixPath(dest_rel)
        count = _copy_tree(source_root / PurePosixPath(source_rel), destination, lambda rel: rel.suffix == ".py")
        if count == 0:
            raise BuildError(f"运行时源码目录为空：{source_rel}")
        copied[dest_rel] = count

    # 2) project-center static SPA (no tests/mock server)
    console_destination = staging / "app" / "platform" / "console"
    console_destination.mkdir(parents=True, exist_ok=True)
    for name in CONSOLE_FILES:
        shutil.copyfile(source_root / "platform" / "console" / name, console_destination / name)
    copied["app/platform/console"] = len(CONSOLE_FILES)

    # 3) built flagship dist (exact bytes as built/reviewed)
    dist_source = source_root / "studio" / "dist"
    copied["app/studio/dist"] = _copy_tree(dist_source, staging / "app" / "studio" / "dist")

    # 4) launchers, docs and sample kit templates
    copied["templates"] = _copy_tree(templates, staging)
    # 4b) bundled read-only self-management baseline (default r8 project)
    builtin_destination = staging / PurePosixPath(BUILTIN_STAGING_REL)
    builtin_copied = _copy_tree(builtin_info["dir"], builtin_destination)
    staged_builtin_manifest = builtin_destination / "manifest.json"
    if not staged_builtin_manifest.is_file() or staged_builtin_manifest.read_bytes() != (builtin_info["dir"] / "manifest.json").read_bytes():
        raise BuildError("内置自管理基线 manifest.json 复制后字节不一致")
    # Every manifest-listed file must have arrived byte-identically.  Extra
    # unlisted auxiliary files in the generated directory are copied too (the
    # platform loader ignores unlisted files outside the hashed snapshot), so
    # do not require the copied count to equal listed+1.
    for row in builtin_info["manifest"]["files"]:
        rel = row["path"]
        staged_file = builtin_destination.joinpath(*rel.split("/"))
        if not staged_file.is_file() or sha256_file(staged_file) != row["sha256"]:
            raise BuildError(f"内置自管理基线复制不完整或字节变化：{rel}")
    copied[BUILTIN_STAGING_REL] = builtin_copied
    # cmd.exe is reliable with CRLF; keep UTF-8 templates in git and normalize
    # only the packaged launchers.  Batch files themselves stay ASCII-only.
    for cmd_file in staging.rglob("*.cmd"):
        raw = cmd_file.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        cmd_file.write_bytes(raw.replace(b"\n", b"\r\n"))

    # 5) notices
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        source_file = source_root / name
        if not source_file.is_file():
            raise BuildError(f"缺少根文件：{name}")
        shutil.copyfile(source_file, staging / name)
    try:
        config_data = json.loads((staging / "pilot.config.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise BuildError(f"模板 pilot.config.json 不是有效 UTF-8 JSON：{exc}") from None
    if not isinstance(config_data, dict) or not isinstance(config_data.get("sourceRoots"), list) or not config_data["sourceRoots"]:
        raise BuildError("模板 pilot.config.json 必须包含非空 sourceRoots 数组")

    # 6) uploadable source archive generated from the bundled sample tree
    sample_source = _find_sample_source(staging)
    _append_clang_sample_preset(sample_source)
    sample_zip = staging / "samples" / "adm" / "cmake-adm.zip"
    sample_zip_count = _make_sample_zip(sample_source, sample_zip)

    # 7) MANIFEST + SHA256SUMS (manifest lists every other file; sums include it)
    file_rows: List[Dict[str, Any]] = []
    for path in sorted(staging.rglob("*")):
        if path.is_file():
            rel = path.relative_to(staging).as_posix()
            file_rows.append({"path": rel, "bytes": path.stat().st_size, "sha256": sha256_file(path)})
    built_at = _bundle_timestamp(timestamp)
    manifest = {
        "schemaVersion": MANIFEST_SCHEMA,
        "packageName": basename,
        "appVersion": version,
        "builtAtUtc": built_at,
        "sourceCommit": git_commit(source_root),
        "sourceTreeDirty": git_tree_dirty(source_root),
        "sourceProvenanceNote": "sourceCommit 是构建时 HEAD；sourceTreeDirty=true 表示另含未提交的工作树改动（本包新增的打包脚本/模板等）。",
        "status": "internal-pilot-not-certified",
        "description": (
            "Windows 内网手动试用包（r8）：当前本地平台 + 旗舰 + 随包内置只读自管理基线 builtin/self_project"
            "（默认项目 prj_builtin_self，含自报 CI 验证报告）；另附非默认 legacy ADM 合成样例。"
            "非正式发布、非认证工具；自报验证结果不代表独立验证、签批或适航批准。"
        ),
        "readOnlyEvidence": True,
        "certified": False,
        "signed": False,
        "bundlesRuntime": False,
        "builtinSelfBaseline": {
            "default": True,
            "path": BUILTIN_STAGING_REL,
            "manifest": f"{BUILTIN_STAGING_REL}/manifest.json",
            "schemaVersion": BUILTIN_SELF_SCHEMA,
            "seedId": builtin_info["seedId"],
            "builtinKey": builtin_info["builtinKey"],
            "projectId": builtin_info["projectId"],
            "projectName": builtin_info["projectName"],
            "fileCount": int(builtin_info["fileCount"]),
            "requirementCounts": dict(builtin_info["counts"]),
            "verificationReportIds": list(builtin_info["verificationReportIds"]),
            "readOnly": True,
            "copyAllowed": True,
            "trustBoundary": {
                "verification": "self-reported-ci-artifact",
                "signatureVerified": False,
                "note": "内置验证报告是导入的自报 CI 工件；平台只校验格式/哈希/源码摘要一致性，未验证签发者或独立验证。",
            },
            "note": (
                "默认自管理项目随包只读种入数据目录（prj_builtin_self），所有写 API 返回 403 "
                "BUILTIN_PROJECT_READONLY；可 POST /api/projects/{pid}/copy 生成独立可写副本。"
                "自管理能力状态、70% 目标与真实缺口以包内 SELF-MANAGEMENT.md 与项目自身展示为准。"
            ),
        },
        "defaultContent": "builtin-self-management-baseline",
        "prerequisites": [
            "Windows 10/11，可信的单机单人环境",
            "Python 3.10 或更高版本（仅标准库；默认自管理基线、复制、审阅包与自检均不需要 CMake/Ninja/Clang）",
            "可选 legacy ADM 样例手动导入才需要调用者终端已配置好的 CMake、Ninja 与 C 编译器（Clang）；不属于默认自检门禁",
            "现代浏览器（Edge/Chrome 等）",
        ],
        "entrypoints": {
            "selfCheck": "SelfCheck.cmd",
            "start": "Start-TraceWeave.cmd",
            "guide": "START-HERE.md",
            "selfManagement": "SELF-MANAGEMENT.md",
            "requirementsGuide": "REQUIREMENTS-GUIDE.md",
            "verification": "VERIFY.md",
        },
        "sample": {
            "synthetic": True,
            "legacy": True,
            "default": False,
            "tier": "legacy-reference-optional",
            "note": "ADM 合成样例仅为非默认 legacy 参考/回归夹具；r8 默认自检与内置项目不依赖它，也不需要 CMake/Clang。",
            "sourceArchive": "samples/adm/cmake-adm.zip",
            "sourceArchiveEntryCount": sample_zip_count,
            "requirementsDir": "samples/adm/requirements",
            "preset": CLANG_SAMPLE_PRESET,
            "basePreset": "adm-core",
            "presetNote": "仅向打包副本追加派生 Ninja 预设 adm-core-clang：继承原 adm-core 并显式指定 CMAKE_C_COMPILER=clang（取自调用者 PATH）；不注入 VS 生成器，不改 PATH。",
        },
        "files": file_rows,
    }
    (staging / "MANIFEST.json").write_bytes((json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    all_rels = sorted(path.relative_to(staging).as_posix() for path in staging.rglob("*") if path.is_file())
    sum_count = _write_checksum_file(staging, [rel for rel in all_rels if rel != "SHA256SUMS.txt"])

    # 8) deterministic zip + external checksum
    zipped_count = _deterministic_zip(staging, basename, zip_path)
    zip_digest = sha256_file(zip_path)
    checksum_path.write_text(f"{zip_digest}  {zip_path.name}\n", encoding="ascii")
    report = {
        "schemaVersion": "traceweave.platform-pilot-build/v1",
        "packageName": basename,
        "appVersion": version,
        "builtAtUtc": built_at,
        "staging": str(staging),
        "archive": str(zip_path),
        "archiveBytes": zip_path.stat().st_size,
        "archiveSha256": zip_digest,
        "archiveEntryCount": zipped_count,
        "checksumFile": str(checksum_path),
        "checksumFileEntries": sum_count,
        "manifestFileEntries": len(file_rows),
        "sampleSourceArchiveEntries": sample_zip_count,
        "builtinBaseline": {
            "path": BUILTIN_STAGING_REL,
            "manifest": f"{BUILTIN_STAGING_REL}/manifest.json",
            "seedId": builtin_info["seedId"],
            "builtinKey": builtin_info["builtinKey"],
            "projectId": builtin_info["projectId"],
            "fileCount": int(builtin_info["fileCount"]),
            "counts": dict(builtin_info["counts"]),
            "verificationReportIds": list(builtin_info["verificationReportIds"]),
        },
        "studioDistIndexSha256": sha256_file(dist_source / "index.html"),
        "sourceCommit": manifest["sourceCommit"],
        "sourceTreeDirty": manifest["sourceTreeDirty"],
        "copied": copied,
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="构建 TraceWeave Windows 内网试用包（不是冻结正式发布）")
    parser.add_argument("--output-dir", default=None, help="输出目录（默认 release/platform-pilot）")
    parser.add_argument("--basename", default=DEFAULT_BASENAME, help="包名/顶层目录名")
    parser.add_argument("--build-ui", action="store_true", help="先 npm ci 并构建 studio/dist，再打包")
    parser.add_argument("--overwrite", action="store_true", help="重建并替换同名输出")
    parser.add_argument("--timestamp", default=None, help="固定 builtAtUtc（ISO UTC；复现构建用；也可设 SOURCE_DATE_EPOCH）")
    args = parser.parse_args(argv)
    source_root = Path(__file__).resolve().parents[2]
    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else source_root / "release" / "platform-pilot"
    try:
        report = build_package(
            source_root, output_dir, build_ui=args.build_ui, overwrite=args.overwrite,
            basename=args.basename, timestamp=args.timestamp,
        )
    except BuildError as exc:
        print(f"BUILD FAILED: {exc}", file=sys.stderr)
        return 1
    print("BUILD OK")
    print(f"archive : {report['archive']}")
    print(f"bytes   : {report['archiveBytes']}")
    print(f"sha256  : {report['archiveSha256']}")
    print(f"entries : {report['archiveEntryCount']} (zip), {report['checksumFileEntries']} (SHA256SUMS.txt)")
    print(f"staging : {report['staging']}")
    print(f"report  : {output_dir / (args.basename + '.build.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
