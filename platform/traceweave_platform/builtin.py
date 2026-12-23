"""Bundled read-only self-management ("内置自管理") project loader.

The release bundle (and the repository for local development) may ship a
generated baseline directory ``builtin/self_project/`` describing a fixed,
read-only TraceWeave self-management project.  This module only *loads and
verifies* that directory; the service layer owns copying it into the data
directory and recording it in SQLite.

Manifest contract (``traceweave.builtin-self-project/v1``)::

    {
      "schemaVersion": "traceweave.builtin-self-project/v1",
      "seedId": "<stable content/version string>",
      "builtinKey": "self",
      "project": {"id": "prj_builtin_self", "name": "...", "description": "...",
                  "idPattern": null, "createdAt": "ISO", "updatedAt": "ISO"},
      "sourceRevision": {"id": "src_builtin_self", "displayName": "...", "filename": "...",
                         "sha256": "<snapshot digest hex>", "sizeBytes": 123,
                         "preset": null, "configName": null, "buildType": null,
                         "generator": null, "cmakeVersion": null,
                         "createdAt": "ISO", "updatedAt": "ISO",
                         "snapshotDir": "source", "scanFile": "scan.json",
                         "snapshotDigest": "sha256:...", "summary": {...}},
      "requirementSnapshot": {"id": "req_builtin_self", "label": "...", "baseline": "...",
                              "status": "active", "createdAt": "ISO", "updatedAt": "ISO",
                              "dir": "requirements", "counts": {"top":..,"high":..,"low":..,"links":..},
                              "files": [...]},
      "evidenceRevision": {"id": "ev_builtin_self", "createdAt": "ISO", "updatedAt": "ISO",
                           "dir": "evidence", "summary": {...}},
      "verificationReports": [{"id": "ver_builtin_self", "createdAt": "ISO", "createdBy": "builtin",
                               "sourceRevisionId": "src_builtin_self",
                               "junitFile": "verification-reports/.../junit.xml",
                               "metadataFile": "...", "normalizedFile": "..."}],
      "files": [{"path": "source/README.md", "sha256": "<64hex>", "sizeBytes": 123}, ...]
    }

Everything under ``files`` is verified (relative POSIX path containment, no
symlink, exact size and SHA-256) before the service considers seeding.  Any
mismatch raises :class:`BuiltinAssetError` and the service logs a warning and
continues without seeding (a broken bundle never takes the platform down).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from .errors import PlatformError
from .verification import SHA256_HEX_RE, SOURCE_DIGEST_RE, run_counts, run_status, snapshot_source_digest

BUILTIN_SCHEMA_VERSION = "traceweave.builtin-self-project/v1"

BUILTIN_PROJECT_ID = "prj_builtin_self"
BUILTIN_SOURCE_ID = "src_builtin_self"
BUILTIN_REQUIREMENT_ID = "req_builtin_self"
BUILTIN_EVIDENCE_ID = "ev_builtin_self"
BUILTIN_EVIDENCE_REPORT_ID = "ver_builtin_self"
DEFAULT_BUILTIN_KEY = "self"
DEFAULT_BUILTIN_TIMESTAMP = "2026-01-01T00:00:00.000Z"
MANIFEST_FILENAME = "manifest.json"
BUILTIN_DIRNAME = "self_project"

MAX_MANIFEST_BYTES = 4 * 1024 * 1024
MAX_BUILTIN_FILES = 20000
MAX_BUILTIN_FILE_BYTES = 64 * 1024 * 1024
MAX_BUILTIN_TOTAL_BYTES = 512 * 1024 * 1024
ROLES = ("top", "high", "low", "links")
SOURCE_SUMMARY_KEYS = (
    "targetsTotal",
    "targetsIncluded",
    "translationUnits",
    "headers",
    "generated",
    "excluded",
    "uniqueSourceFiles",
)

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_SEED_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:+-]{0,127}$")
_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z$")


class BuiltinAssetError(PlatformError):
    """Bundled baseline directory is missing a file or fails verification."""

    status = 500
    code = "BUILTIN_ASSET_INVALID"


def _fail(message: str, *, details: Optional[Mapping[str, Any]] = None) -> None:
    raise BuiltinAssetError("内置自管理项目资产校验失败：" + message, details=dict(details or {}))


def resolve_builtin_dir(
    configured: Optional[Path],
    *,
    console_dir: Optional[Path] = None,
    start_workers: bool = False,
    cwd: Optional[Path] = None,
) -> Optional[Path]:
    """Resolve the bundled baseline directory candidate (may not exist).

    Order: explicit ``PlatformConfig.builtin_dir`` / env (resolved by config)
    → packaged layout ``<console_dir>/../../builtin/self_project`` (console
    lives at ``<root>/app/platform/console``; assets at
    ``<root>/builtin/self_project``).  The CLI ``serve`` command additionally
    passes ``<cwd>/builtin/self_project`` for a repository checkout, so a
    directly constructed ``PlatformService`` in tests never picks up a
    repository asset implicitly.  ``start_workers`` / ``cwd`` are accepted for
    backwards-compatible call sites and intentionally ignored here.
    """

    if configured is not None:
        return Path(configured)
    if console_dir is not None:
        try:
            candidate = Path(console_dir).resolve().parents[2] / "builtin" / BUILTIN_DIRNAME
        except (IndexError, OSError):
            candidate = None
        if candidate is not None and (candidate / MANIFEST_FILENAME).is_file():
            return candidate
    return None


def _read_json(path: Path, label: str, *, max_bytes: int = MAX_MANIFEST_BYTES) -> Any:
    try:
        stat = path.lstat()
    except OSError:
        _fail(f"缺少 {label}", details={"file": label})
    if path.is_symlink() or not path.is_file():
        _fail(f"{label} 必须是普通文件", details={"file": label})
    if stat.st_size > max_bytes:
        _fail(f"{label} 超过大小上限", details={"file": label, "limit": max_bytes})
    try:
        raw = path.read_bytes()
    except OSError:
        _fail(f"无法读取 {label}", details={"file": label})
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        _fail(f"{label} 不是有效的 UTF-8 JSON", details={"file": label})


def _text(value: Any, label: str, *, required: bool = True, max_len: int = 4000, allow_empty: bool = False, default: Optional[str] = None) -> Optional[str]:
    if value is None:
        if required:
            _fail(f"{label} 为必填字符串", details={"field": label})
        return default
    if not isinstance(value, str):
        _fail(f"{label} 必须是字符串", details={"field": label})
    if not allow_empty and not value.strip():
        _fail(f"{label} 不能为空", details={"field": label})
    if len(value) > max_len or any(ord(ch) < 32 and ch not in "\n\t" for ch in value) or "\x7f" in value:
        _fail(f"{label} 长度超限或包含控制字符", details={"field": label})
    return value


def _opt_str(value: Any, label: str, *, max_len: int = 256, default: Optional[str] = None) -> Optional[str]:
    if value is None:
        return default
    return _text(value, label, max_len=max_len)


def _timestamp(value: Any, label: str) -> str:
    if value is None:
        return DEFAULT_BUILTIN_TIMESTAMP
    if not isinstance(value, str) or _TIMESTAMP_RE.fullmatch(value) is None:
        _fail(f"{label} 必须是 ISO-8601 UTC 时间", details={"field": label})
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _fail(f"{label} 不是有效的 UTC 时间", details={"field": label})
    return value


def _mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        _fail(f"{label} 必须是 JSON 对象", details={"field": label})
    return dict(value)


def _relpath(value: Any, label: str) -> str:
    """Validate a canonical repo-relative POSIX path inside the asset dir."""

    if not isinstance(value, str) or not value or len(value) > 1024:
        _fail(f"{label} 必须是相对路径字符串", details={"field": label})
    if "\\" in value or value.startswith("/") or "\x00" in value or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        _fail(f"{label} 不是规范的 POSIX 相对路径", details={"field": label})
    if re.match(r"^[A-Za-z]:", value) is not None:
        _fail(f"{label} 不得包含盘符", details={"field": label})
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        _fail(f"{label} 不能包含空段、. 或 ..", details={"field": label})
    return value


def _is_within(root: Path, candidate: Path) -> bool:
    try:
        candidate.relative_to(root)
        return True
    except ValueError:
        return False


def _counts_obj(raw: Any, label: str) -> dict[str, int]:
    counts = _mapping(raw, label)
    result: dict[str, int] = {}
    for role in ROLES:
        value = counts.get(role)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            _fail(f"{label}.{role} 必须是非负整数", details={"field": f"{label}.{role}"})
        result[role] = value
    return result


def load_builtin_manifest(builtin_dir: Path) -> dict[str, Any]:
    """Load and fully verify one bundled baseline directory.

    Returns a normalized, read-only description used by ``PlatformService``.
    Raises :class:`BuiltinAssetError` on any missing/corrupt/inconsistent file.
    """

    root = Path(builtin_dir)
    if not root.is_dir():
        _fail("内置资产目录不存在", details={"directory": BUILTIN_DIRNAME})
    root_resolved = root.resolve()
    manifest = _mapping(_read_json(root / MANIFEST_FILENAME, MANIFEST_FILENAME), "manifest")
    if manifest.get("schemaVersion") != BUILTIN_SCHEMA_VERSION:
        _fail("manifest.schemaVersion 不受支持", details={"field": "schemaVersion"})
    seed_id = _text(manifest.get("seedId"), "seedId", max_len=128)
    assert seed_id is not None
    if _SEED_RE.fullmatch(seed_id) is None or ".." in seed_id:
        _fail("seedId 格式不合法", details={"field": "seedId"})
    builtin_key = _opt_str(manifest.get("builtinKey"), "builtinKey", max_len=64, default=DEFAULT_BUILTIN_KEY)
    assert builtin_key is not None
    if _ID_RE.fullmatch(builtin_key) is None:
        _fail("builtinKey 格式不合法", details={"field": "builtinKey"})

    # ---- files manifest: complete list of verifiable regular files ----------
    raw_files = manifest.get("files")
    if not isinstance(raw_files, list) or not raw_files:
        _fail("manifest.files 必须是非空数组", details={"field": "files"})
    if len(raw_files) > MAX_BUILTIN_FILES:
        _fail("manifest.files 条目过多", details={"field": "files", "limit": MAX_BUILTIN_FILES})
    listed: dict[str, dict[str, Any]] = {}
    total_bytes = 0
    for index, raw_entry in enumerate(raw_files):
        label = f"files[{index}]"
        entry = _mapping(raw_entry, label)
        rel = _relpath(entry.get("path"), label + ".path")
        if rel == MANIFEST_FILENAME or rel.startswith("."):
            _fail(f"{label}.path 不得指向 manifest 或隐藏文件", details={"field": label + ".path"})
        if rel in listed:
            _fail("manifest.files 中存在重复路径", details={"path": rel})
        sha = entry.get("sha256")
        if not isinstance(sha, str) or SHA256_HEX_RE.fullmatch(sha) is None:
            _fail(f"{label}.sha256 必须是 64 位小写十六进制", details={"field": label + ".sha256"})
        size = entry.get("sizeBytes")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            _fail(f"{label}.sizeBytes 必须是非负整数", details={"field": label + ".sizeBytes"})
        if size > MAX_BUILTIN_FILE_BYTES:
            _fail("内置资产单文件过大", details={"path": rel, "limit": MAX_BUILTIN_FILE_BYTES})
        total_bytes += size
        if total_bytes > MAX_BUILTIN_TOTAL_BYTES:
            _fail("内置资产总大小超过上限", details={"limit": MAX_BUILTIN_TOTAL_BYTES})
        listed[rel] = {"path": rel, "sha256": sha, "sizeBytes": size}
    # Verify every listed file on disk before trusting any reference.
    for rel, meta in listed.items():
        full = root.joinpath(*rel.split("/"))
        try:
            current = full.lstat()
        except OSError:
            _fail("内置资产缺少 manifest 列出的文件", details={"path": rel})
        if full.is_symlink() or not full.is_file():
            _fail("内置资产只能包含普通文件（不得是符号链接）", details={"path": rel})
        resolved = full.resolve()
        if not _is_within(root_resolved, resolved):
            _fail("内置资产文件越界", details={"path": rel})
        if current.st_size != meta["sizeBytes"]:
            _fail("内置资产文件大小与 manifest 不一致", details={"path": rel})
        digest = hashlib.sha256()
        try:
            with open(full, "rb") as handle:
                while True:
                    chunk = handle.read(1024 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
        except OSError:
            _fail("无法读取内置资产文件", details={"path": rel})
        if digest.hexdigest() != meta["sha256"]:
            _fail("内置资产文件 SHA-256 与 manifest 不一致", details={"path": rel})

    def require_file(rel: str, label: str) -> str:
        rel = _relpath(rel, label)
        if rel not in listed:
            _fail(f"{label} 未列入 manifest.files", details={"field": label, "path": rel})
        return rel

    def read_listed_json(rel: str, label: str) -> Any:
        return _read_json(root.joinpath(*rel.split("/")), label, max_bytes=MAX_BUILTIN_FILE_BYTES)

    # ---- project ------------------------------------------------------------
    raw_project = _mapping(manifest.get("project"), "project")
    project_id = raw_project.get("id", BUILTIN_PROJECT_ID)
    if project_id != BUILTIN_PROJECT_ID:
        _fail(f"project.id 必须省略或为 {BUILTIN_PROJECT_ID}", details={"field": "project.id"})
    project_name = _text(raw_project.get("name"), "project.name", max_len=120)
    assert project_name is not None
    project = {
        "id": BUILTIN_PROJECT_ID,
        "name": project_name,
        "description": _text(raw_project.get("description"), "project.description", required=False, max_len=4000, allow_empty=True, default="") or "",
        "idPattern": _opt_str(raw_project.get("idPattern"), "project.idPattern", max_len=512, default=None),
        "createdAt": _timestamp(raw_project.get("createdAt"), "project.createdAt"),
        "updatedAt": _timestamp(raw_project.get("updatedAt"), "project.updatedAt"),
    }
    if project["idPattern"] is not None:
        try:
            re.compile(project["idPattern"])
        except re.error:
            _fail("project.idPattern 不是合法的正则表达式", details={"field": "project.idPattern"})

    # ---- source revision ----------------------------------------------------
    raw_source = _mapping(manifest.get("sourceRevision"), "sourceRevision")
    source_id = raw_source.get("id", BUILTIN_SOURCE_ID)
    if source_id != BUILTIN_SOURCE_ID:
        _fail(f"sourceRevision.id 必须省略或为 {BUILTIN_SOURCE_ID}", details={"field": "sourceRevision.id"})
    snapshot_dir = _relpath(raw_source.get("snapshotDir", "source"), "sourceRevision.snapshotDir")
    scan_file_rel = _relpath(raw_source.get("scanFile", "scan.json"), "sourceRevision.scanFile")
    if scan_file_rel.startswith(snapshot_dir + "/"):
        _fail("sourceRevision.scanFile 不能位于 snapshotDir 内（否则会改变源码快照摘要）", details={"field": "sourceRevision.scanFile"})
    require_file(scan_file_rel, "sourceRevision.scanFile")
    scan_doc = read_listed_json(scan_file_rel, "sourceRevision.scanFile")
    if not isinstance(scan_doc, dict):
        _fail("sourceRevision.scanFile 必须是 JSON 对象", details={"field": "sourceRevision.scanFile"})
    snapshot_prefix = snapshot_dir + "/"
    snapshot_files = [rel for rel in listed if rel.startswith(snapshot_prefix) and rel != scan_file_rel]
    if not snapshot_files:
        _fail("sourceRevision.snapshotDir 下没有任何 manifest 文件", details={"field": "sourceRevision.snapshotDir"})
    actual_digest = snapshot_source_digest(root.joinpath(*snapshot_dir.split("/")))
    declared_snapshot_digest = raw_source.get("snapshotDigest")
    if declared_snapshot_digest is not None:
        if not isinstance(declared_snapshot_digest, str) or SOURCE_DIGEST_RE.fullmatch(declared_snapshot_digest) is None:
            _fail("sourceRevision.snapshotDigest 必须是 sha256:<64hex>", details={"field": "sourceRevision.snapshotDigest"})
        if declared_snapshot_digest != actual_digest:
            _fail("sourceRevision.snapshotDigest 与 source 目录内容摘要不一致", details={"field": "sourceRevision.snapshotDigest"})
    raw_sha = raw_source.get("sha256")
    if raw_sha is None:
        raw_sha = actual_digest[len("sha256:"):]
    if not isinstance(raw_sha, str) or SHA256_HEX_RE.fullmatch(raw_sha) is None:
        _fail("sourceRevision.sha256 必须是 64 位小写十六进制", details={"field": "sourceRevision.sha256"})
    if raw_sha != actual_digest[len("sha256:"):]:
        _fail("sourceRevision.sha256 与 source 目录内容摘要不一致", details={"field": "sourceRevision.sha256"})
    raw_size = raw_source.get("sizeBytes")
    if raw_size is not None and (isinstance(raw_size, bool) or not isinstance(raw_size, int) or raw_size < 0):
        _fail("sourceRevision.sizeBytes 必须是非负整数", details={"field": "sourceRevision.sizeBytes"})
    raw_summary = raw_source.get("summary")
    source_summary: dict[str, int] = {}
    if raw_summary is not None:
        summary_obj = _mapping(raw_summary, "sourceRevision.summary")
        for key in SOURCE_SUMMARY_KEYS:
            value = summary_obj.get(key, 0)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                _fail(f"sourceRevision.summary.{key} 必须是非负整数", details={"field": f"sourceRevision.summary.{key}"})
            source_summary[key] = value
    else:
        source_summary = {key: 0 for key in SOURCE_SUMMARY_KEYS}
    source_revision = {
        "id": BUILTIN_SOURCE_ID,
        "displayName": _text(raw_source.get("displayName"), "sourceRevision.displayName", max_len=160),
        "filename": _text(raw_source.get("filename"), "sourceRevision.filename", max_len=255),
        "sha256": raw_sha,
        "sizeBytes": int(raw_size) if raw_size is not None else sum(listed[rel]["sizeBytes"] for rel in snapshot_files),
        "preset": _opt_str(raw_source.get("preset"), "sourceRevision.preset", max_len=64, default="builtin"),
        "configName": _opt_str(raw_source.get("configName"), "sourceRevision.configName", max_len=128, default=None),
        "buildType": _opt_str(raw_source.get("buildType"), "sourceRevision.buildType", max_len=128, default=None),
        "generator": _opt_str(raw_source.get("generator"), "sourceRevision.generator", max_len=160, default=None),
        "cmakeVersion": _opt_str(raw_source.get("cmakeVersion"), "sourceRevision.cmakeVersion", max_len=64, default=None),
        "createdAt": _timestamp(raw_source.get("createdAt"), "sourceRevision.createdAt"),
        "updatedAt": _timestamp(raw_source.get("updatedAt"), "sourceRevision.updatedAt"),
        "snapshotDir": snapshot_dir,
        "scanFile": scan_file_rel,
        "scan": scan_doc,
        "snapshotDigest": actual_digest,
        "summary": source_summary,
    }

    # ---- requirement snapshot ------------------------------------------------
    raw_req = _mapping(manifest.get("requirementSnapshot"), "requirementSnapshot")
    req_id = raw_req.get("id", BUILTIN_REQUIREMENT_ID)
    if req_id != BUILTIN_REQUIREMENT_ID:
        _fail(f"requirementSnapshot.id 必须省略或为 {BUILTIN_REQUIREMENT_ID}", details={"field": "requirementSnapshot.id"})
    req_dir = _relpath(raw_req.get("dir", "requirements"), "requirementSnapshot.dir")
    req_files: dict[str, str] = {}
    for role in ROLES:
        rel = _relpath(f"{req_dir}/files/{role}.csv", f"requirementSnapshot.files.{role}")
        require_file(rel, f"requirementSnapshot.files.{role}")
        req_files[role] = rel
    req_counts_raw = raw_req.get("counts")
    validation_doc: dict[str, Any] = {}
    validation_rel = f"{req_dir}/validation.json"
    if validation_rel in listed:
        maybe_validation = read_listed_json(validation_rel, "requirements validation.json")
        if isinstance(maybe_validation, dict):
            validation_doc = maybe_validation
    if req_counts_raw is None:
        req_counts_raw = validation_doc.get("counts")
    if req_counts_raw is None:
        _fail("requirementSnapshot.counts 缺失（且没有 requirements/validation.json.counts 可回退）", details={"field": "requirementSnapshot.counts"})
    req_counts = _counts_obj(req_counts_raw, "requirementSnapshot.counts")
    req_files_meta = raw_req.get("files")
    if req_files_meta is None:
        files_json_rel = f"{req_dir}/files.json"
        if files_json_rel in listed:
            req_files_meta = read_listed_json(files_json_rel, "requirements files.json")
        elif isinstance(validation_doc.get("files"), list):
            req_files_meta = validation_doc["files"]
        else:
            req_files_meta = [
                {"role": role, "filename": f"{role}.csv", "sha256": listed[req_files[role]]["sha256"], "bytes": listed[req_files[role]]["sizeBytes"]}
                for role in ROLES
            ]
    if not isinstance(req_files_meta, list) or any(not isinstance(item, Mapping) for item in req_files_meta):
        _fail("requirementSnapshot.files 必须是对象数组", details={"field": "requirementSnapshot.files"})
    req_status = raw_req.get("status", "active")
    if req_status not in ("active", "staged", "superseded"):
        _fail("requirementSnapshot.status 必须是 active、staged 或 superseded", details={"field": "requirementSnapshot.status"})
    requirement_snapshot = {
        "id": BUILTIN_REQUIREMENT_ID,
        "label": _text(raw_req.get("label"), "requirementSnapshot.label", max_len=160),
        "baseline": _opt_str(raw_req.get("baseline"), "requirementSnapshot.baseline", max_len=160, default=None),
        "status": req_status,
        "createdAt": _timestamp(raw_req.get("createdAt"), "requirementSnapshot.createdAt"),
        "updatedAt": _timestamp(raw_req.get("updatedAt"), "requirementSnapshot.updatedAt"),
        "dir": req_dir,
        "files": req_files,
        "counts": req_counts,
        "filesMeta": [dict(item) for item in req_files_meta],
    }

    # ---- evidence revision ---------------------------------------------------
    raw_ev = _mapping(manifest.get("evidenceRevision"), "evidenceRevision")
    ev_id = raw_ev.get("id", BUILTIN_EVIDENCE_ID)
    if ev_id != BUILTIN_EVIDENCE_ID:
        _fail(f"evidenceRevision.id 必须省略或为 {BUILTIN_EVIDENCE_ID}", details={"field": "evidenceRevision.id"})
    ev_dir = _relpath(raw_ev.get("dir", "evidence"), "evidenceRevision.dir")
    ev_files: dict[str, str] = {}
    for name in ("trace-model.json", "trace-model.extended.json", "hierarchy-overlay.json"):
        rel = _relpath(f"{ev_dir}/{name}", f"evidenceRevision.{name}")
        require_file(rel, f"evidenceRevision.{name}")
        ev_files[name] = rel
    base_doc = read_listed_json(ev_files["trace-model.json"], "evidence trace-model.json")
    extended_doc = read_listed_json(ev_files["trace-model.extended.json"], "evidence trace-model.extended.json")
    overlay_doc = read_listed_json(ev_files["hierarchy-overlay.json"], "evidence hierarchy-overlay.json")
    for label, doc in (("trace-model.json", base_doc), ("trace-model.extended.json", extended_doc), ("hierarchy-overlay.json", overlay_doc)):
        if not isinstance(doc, dict):
            _fail(f"{label} 顶层必须是 JSON 对象")
    if not isinstance(extended_doc.get("hierarchy"), dict) or extended_doc.get("hierarchy") != overlay_doc:
        _fail("evidenceRevision: trace-model.extended.json 的 hierarchy 与 hierarchy-overlay.json 不一致")
    ev_summary_raw = raw_ev.get("summary")
    if ev_summary_raw is not None:
        ev_summary_raw = _mapping(ev_summary_raw, "evidenceRevision.summary")
    else:
        stats = base_doc.get("stats") if isinstance(base_doc.get("stats"), Mapping) else {}
        hstats = overlay_doc.get("stats") if isinstance(overlay_doc.get("stats"), Mapping) else {}
        derived: dict[str, Any] = {key: stats.get(key, 0) for key in ("requirements", "covered", "gaps", "coveragePct", "validLocations", "orphanReferences", "totalAnnotations", "issues")}
        derived["levels"] = {key: hstats.get(key, 0) for key in ("top", "high", "low", "links", "traceGaps", "issues")}
        ev_summary_raw = derived
    evidence_revision = {
        "id": BUILTIN_EVIDENCE_ID,
        "createdAt": _timestamp(raw_ev.get("createdAt"), "evidenceRevision.createdAt"),
        "updatedAt": _timestamp(raw_ev.get("updatedAt"), "evidenceRevision.updatedAt"),
        "dir": ev_dir,
        "files": ev_files,
        "summaryRaw": ev_summary_raw,
    }

    # ---- optional bundled verification reports ------------------------------
    reports: list[dict[str, Any]] = []
    raw_reports = manifest.get("verificationReports")
    if raw_reports is not None:
        if not isinstance(raw_reports, list):
            _fail("verificationReports 必须是数组", details={"field": "verificationReports"})
        if len(raw_reports) > 64:
            _fail("verificationReports 条目过多", details={"field": "verificationReports"})
        seen_reports: set[str] = set()
        for index, raw_report in enumerate(raw_reports):
            label = f"verificationReports[{index}]"
            entry = _mapping(raw_report, label)
            report_id = _text(entry.get("id"), label + ".id", max_len=80)
            assert report_id is not None
            if not report_id.startswith("ver_") or _ID_RE.fullmatch(report_id) is None:
                _fail(f"{label}.id 必须以 ver_ 开头且只含安全字符", details={"field": label + ".id"})
            if report_id in seen_reports:
                _fail("verificationReports 中存在重复 id", details={"id": report_id})
            seen_reports.add(report_id)
            source_ref = entry.get("sourceRevisionId", BUILTIN_SOURCE_ID)
            if source_ref != BUILTIN_SOURCE_ID:
                _fail(f"{label}.sourceRevisionId 必须为 {BUILTIN_SOURCE_ID}", details={"field": label + ".sourceRevisionId"})
            junit_rel = require_file(_relpath(entry.get("junitFile"), label + ".junitFile"), label + ".junitFile")
            metadata_rel = require_file(_relpath(entry.get("metadataFile"), label + ".metadataFile"), label + ".metadataFile")
            normalized_rel = require_file(_relpath(entry.get("normalizedFile"), label + ".normalizedFile"), label + ".normalizedFile")
            metadata_doc = read_listed_json(metadata_rel, label + ".metadataFile")
            normalized_doc = read_listed_json(normalized_rel, label + ".normalizedFile")
            if not isinstance(metadata_doc, dict):
                _fail(f"{label}.metadataFile 顶层必须是 JSON 对象", details={"field": label + ".metadataFile"})
            if not isinstance(normalized_doc, dict) or not isinstance(normalized_doc.get("cases"), list):
                _fail(f"{label}.normalizedFile 必须是含 cases 数组的 JSON 对象", details={"field": label + ".normalizedFile"})
            junit_full = root.joinpath(*junit_rel.split("/"))
            try:
                junit_digest = hashlib.sha256(junit_full.read_bytes()).hexdigest()
            except OSError:
                _fail(f"无法读取 {label}.junitFile", details={"field": label + ".junitFile"})
            metadata_digest = listed[metadata_rel]["sha256"]
            normalized_report_sha = normalized_doc.get("reportSha256")
            if normalized_report_sha is not None and normalized_report_sha != junit_digest:
                _fail(f"{label}.normalizedFile 的 reportSha256 与 junit.xml 实际 SHA-256 不一致", details={"field": label + ".normalizedFile"})
            meta_source_digest = metadata_doc.get("sourceDigest")
            if meta_source_digest is not None and meta_source_digest != actual_digest:
                _fail(f"{label}.metadataFile 的 sourceDigest 与内置 source 快照摘要不一致", details={"field": label + ".metadataFile"})
            norm_source_digest = normalized_doc.get("sourceDigest")
            if norm_source_digest is not None and norm_source_digest != actual_digest:
                _fail(f"{label}.normalizedFile 的 sourceDigest 与内置 source 快照摘要不一致", details={"field": label + ".normalizedFile"})
            norm_meta_sha = normalized_doc.get("metadataSha256")
            metadata_sha_value = norm_meta_sha if isinstance(norm_meta_sha, str) and SHA256_HEX_RE.fullmatch(norm_meta_sha) else metadata_digest
            counts = run_counts(normalized_doc["cases"])
            reports.append(
                {
                    "id": report_id,
                    "createdAt": _timestamp(entry.get("createdAt"), label + ".createdAt"),
                    "createdBy": _opt_str(entry.get("createdBy"), label + ".createdBy", max_len=80, default="builtin") or "builtin",
                    "sourceRevisionId": BUILTIN_SOURCE_ID,
                    "junitFile": junit_rel,
                    "metadataFile": metadata_rel,
                    "normalizedFile": normalized_rel,
                    "metadata": metadata_doc,
                    "normalized": normalized_doc,
                    "reportSha256": junit_digest,
                    "junitSha256": junit_digest,
                    "metadataSha256": metadata_sha_value,
                    "metadataFileSha256": metadata_digest,
                    "sourceDigest": str(norm_source_digest or meta_source_digest or actual_digest),
                    "commit": str(normalized_doc.get("commit") or metadata_doc.get("commit") or ""),
                    "counts": counts,
                    "status": run_status(counts),
                }
            )

    return {
        "schemaVersion": BUILTIN_SCHEMA_VERSION,
        "seedId": seed_id,
        "builtinKey": builtin_key,
        "dir": root,
        "project": project,
        "sourceRevision": source_revision,
        "requirementSnapshot": requirement_snapshot,
        "evidenceRevision": evidence_revision,
        "verificationReports": reports,
        "files": [listed[key] for key in sorted(listed)],
    }
