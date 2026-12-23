"""Platform service layer: validation, transactions, artifacts, jobs, audit.

All HTTP handlers call into :class:`PlatformService`; nothing in here knows
about HTTP.  Long-running ingestion work happens in background jobs, while
API-visible state transitions are recorded atomically in SQLite.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Mapping, Optional

from . import SERVICE_NAME, __version__
from .archive import (
    copy_source_tree,
    extract_archive,
    remove_tree,
    require_archive_kind,
    tree_digest,
    unwrap_single_top_directory,
)
from .config import PlatformConfig
from .builtin import (
    BUILTIN_EVIDENCE_ID,
    BUILTIN_PROJECT_ID,
    BUILTIN_REQUIREMENT_ID,
    BUILTIN_SOURCE_ID,
    BuiltinAssetError,
    load_builtin_manifest,
    resolve_builtin_dir,
)
from .coverage import (
    CoverageError,
    prepare_coverage_workbench,
    query_coverage_workbench,
)
from .diffing import DiffError, derive_baseline_diff
from .errors import (
    ConflictError,
    IngestionError,
    IngestionUnavailable,
    InternalError,
    NotFoundError,
    PlatformError,
    ValidationError,
)
from .jobs import JobManager
from .pipeline import RealPipeline
from .review_package import (
    ReviewPackageError,
    build_review_package,
    review_package_filename,
)
from .source_inspection import inspect_project_tree
from .storage import Storage
from .util import (
    atomic_write_bytes,
    atomic_write_json,
    clean_actor,
    clean_filename,
    clean_text,
    json_dumps,
    name_key,
    new_id,
    require_object,
    safe_relpath_under,
    sha256_bytes,
    utc_now,
)
from .verification import (
    TRUST,
    TRUST_STATEMENT,
    VerificationError,
    build_verification_run,
    public_trust_fields,
    snapshot_source_digest,
    summarize_model_verification,
)

logger = logging.getLogger("traceweave_platform")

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
LEVEL_KEYS = ("top", "high", "low", "links", "traceGaps", "issues")
JOB_KINDS = ("source_scan", "evidence_build")
SOURCE_PRESET_NAME = "auto"
_INGESTION_LOG_DETAIL_LIMIT = 6000


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------


def _coerce_int(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, list):
        return len(value)
    if isinstance(value, str) and value.strip().lstrip("+-").isdigit():
        return int(value.strip())
    if isinstance(value, Mapping):
        for key in ("count", "rows", "total", "n", "value", "items", "length"):
            if key in value:
                if key == "items" and isinstance(value[key], list):
                    return len(value[key])
                got = _coerce_int(value[key])
                if got is not None:
                    return got
    return None


def _first_int(*values: Any) -> Optional[int]:
    for value in values:
        got = _coerce_int(value)
        if got is not None:
            return got
    return None


def format_ingestion_error_for_log(exc: IngestionError) -> str:
    """Bounded one-line diagnostic for the LOCAL server log.

    Ingestion failures (especially Windows CMake configure failures) carry
    useful stderr/stdout tails in ``details``.  The HTTP/job error stays short
    and path-free, while the local console/log receives the relevant details
    so the operator can diagnose the configured toolchain without guessing.
    """

    try:
        payload = json.dumps(exc.details or {}, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        payload = str(exc.details or {})
    if len(payload) > _INGESTION_LOG_DETAIL_LIMIT:
        payload = payload[: _INGESTION_LOG_DETAIL_LIMIT - 1] + "…"
    return f"{exc.code}: {exc.message} | details={payload}"


def _first_str(*values: Any) -> Optional[str]:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value
    return None


def normalize_counts(result: Mapping[str, Any]) -> dict[str, int]:
    """Extract ``{top, high, low, links}`` ints from ingestion's validation result."""

    containers: list[Mapping[str, Any]] = []
    for key in ("counts", "statistics", "stats", "summary"):
        candidate = result.get(key)
        if isinstance(candidate, Mapping):
            containers.append(candidate)
    containers.append(result)
    counts: dict[str, int] = {}
    missing: list[str] = []
    for role in ROLES:
        found: Optional[int] = None
        for container in containers:
            if role in container.keys():
                found = _coerce_int(container[role])
                if found is not None:
                    break
        if found is None:
            for alias in (role + "Count", role + "_count", role + "s"):
                found = _coerce_int(result.get(alias))
                if found is not None:
                    break
        if found is None:
            missing.append(role)
        else:
            counts[role] = max(0, found)
    if missing:
        raise IngestionError("需求校验结果缺少计数统计：" + ", ".join(missing))
    return counts


def normalize_source_scan(scan: Mapping[str, Any], info: Mapping[str, Any]) -> tuple[dict[str, int], dict[str, Optional[str]]]:
    """Derive SourceRevision.summary and identity fields from a scan document."""

    def mapping(value: Any) -> Mapping[str, Any]:
        return value if isinstance(value, Mapping) else {}

    scan_summary = mapping(scan.get("summary"))
    info_summary = mapping(info.get("summary"))
    cmake = mapping(scan.get("cmake"))
    config = mapping(scan.get("config"))
    tool_versions = mapping(scan.get("toolVersions"))
    preset_info = mapping(scan.get("preset"))
    summary: dict[str, int] = {}
    for key in SOURCE_SUMMARY_KEYS:
        value = _first_int(scan_summary.get(key), info_summary.get(key), info.get(key), 0)
        summary[key] = max(0, int(value or 0))
    fields = {
        "buildType": _first_str(
            info.get("buildType"),
            scan.get("buildType"),
            cmake.get("buildType"),
            config.get("buildType"),
            preset_info.get("buildType"),
        ),
        "generator": _first_str(
            info.get("generator"),
            cmake.get("generator"),
            scan.get("generator"),
            tool_versions.get("generator"),
        ),
        "cmakeVersion": _first_str(
            info.get("cmakeVersion"),
            cmake.get("version"),
            scan.get("cmakeVersion"),
            tool_versions.get("cmake"),
        ),
    }
    return summary, fields


def normalize_evidence_summary(raw: Any, base_model: Mapping[str, Any]) -> dict[str, Any]:
    """Return the stable EvidenceRevision.summary shape from ingestion's result."""

    data: dict[str, Any] = dict(raw) if isinstance(raw, Mapping) else {}
    if isinstance(raw, Mapping):
        inner = raw.get("summary")
        if isinstance(inner, Mapping):
            for key, value in inner.items():
                data.setdefault(key, value)
    stats = base_model.get("stats") if isinstance(base_model.get("stats"), Mapping) else {}

    def pick(*keys: str) -> int:
        for source in (data, stats):
            for key in keys:
                if key in source and source[key] is not None:
                    got = _coerce_int(source[key])
                    if got is not None:
                        return max(0, got)
        return 0

    requirements = pick("requirements", "totalRequirements", "requirementCount")
    covered = pick("covered", "coveredRequirements", "coveredCount")
    gaps = pick("gaps", "gapCount", "gapRequirements")
    valid_locations = pick("validLocations", "validLocationCount")
    orphan_refs = pick("orphanReferences", "orphanReferenceCount")
    total_annotations = pick("totalAnnotations", "annotationCount")
    issues = pick("issues", "issueCount")

    coverage_raw = data.get("coveragePct", stats.get("coveragePct"))
    coverage: Optional[float] = None
    if coverage_raw is not None and not isinstance(coverage_raw, bool):
        try:
            coverage = float(coverage_raw)
            if coverage != coverage:  # NaN
                coverage = None
        except (TypeError, ValueError):
            coverage = None
    if coverage is None:
        coverage = (100.0 * covered / requirements) if requirements else 0.0
    coverage = round(max(0.0, min(100.0, coverage)), 2)

    levels_in = data.get("levels") if isinstance(data.get("levels"), Mapping) else {}
    levels: dict[str, int] = {}
    for key in LEVEL_KEYS:
        value = _coerce_int(levels_in.get(key)) if isinstance(levels_in, Mapping) else None
        if value is None:
            fallback_keys = {
                "traceGaps": ("traceGaps", "traceGapCount"),
                "issues": ("levelIssues", "hierarchyIssues"),
            }.get(key, (key, f"{key}Count"))
            value = 0
            for fallback in fallback_keys:
                candidate = _coerce_int(levels_in.get(fallback)) if isinstance(levels_in, Mapping) else None
                if candidate is not None:
                    value = candidate
                    break
        levels[key] = max(0, int(value or 0))
    summary_out: dict[str, Any] = {
        "requirements": requirements,
        "covered": covered,
        "gaps": gaps,
        "coveragePct": coverage,
        "validLocations": valid_locations,
        "orphanReferences": orphan_refs,
        "totalAnnotations": total_annotations,
        "issues": issues,
        "levels": levels,
    }
    # Optional verification projection: only present when the immutable model
    # actually carries a ``verification`` object, so legacy summaries and all
    # existing tests keep their exact shape.
    model_verification = base_model.get("verification")
    verification_summary = summarize_model_verification(model_verification)
    if verification_summary is not None:
        summary_out["verification"] = verification_summary
    return summary_out


def _json_loads(text: Any, default: Any = None) -> Any:
    if not isinstance(text, str) or not text:
        return default
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


def _public_project(row: Mapping[str, Any]) -> dict[str, Any]:
    keys = row.keys() if hasattr(row, "keys") else []
    builtin_key = row["builtin_key"] if "builtin_key" in keys else None
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "idPattern": row["id_pattern"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "builtin": bool(builtin_key),
        "readOnly": bool(builtin_key),
        "builtinKey": builtin_key,
    }


def _public_source(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "status": row["status"],
        "displayName": row["display_name"],
        "filename": row["filename"],
        "sha256": row["sha256"],
        "sizeBytes": int(row["size_bytes"] or 0),
        "preset": row["preset"],
        "configName": row["config_name"] if "config_name" in row.keys() else None,
        "buildType": row["build_type"],
        "generator": row["generator"],
        "cmakeVersion": row["cmake_version"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "error": row["error"],
        "summary": _json_loads(row["summary_json"]),
    }


def _public_requirement(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "label": row["label"],
        "baseline": row["baseline"],
        "status": row["status"],
        "createdAt": row["created_at"],
        "counts": _json_loads(row["counts_json"], {}),
        "files": _json_loads(row["files_json"], []),
    }


def _public_evidence(row: Mapping[str, Any], active_id: Optional[str]) -> dict[str, Any]:
    keys = row.keys() if hasattr(row, "keys") else []
    return {
        "id": row["id"],
        "status": row["status"],
        "sourceRevisionId": row["source_revision_id"],
        "requirementSnapshotId": row["requirement_snapshot_id"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "sourceLabel": row["source_label"] if "source_label" in keys else None,
        "requirementLabel": row["requirement_label"] if "requirement_label" in keys else None,
        "error": row["error"],
        "summary": _json_loads(row["summary_json"]),
        "isActive": bool(active_id is not None and row["id"] == active_id),
        "verificationReportId": row["verification_report_id"] if "verification_report_id" in keys else None,
    }


def _public_verification_report(row: Mapping[str, Any], *, include_cases: bool = False) -> dict[str, Any]:
    """Public verification-report projection with explicit self-reported trust."""

    metadata = _json_loads(row["metadata_json"], {})
    if not isinstance(metadata, Mapping):
        metadata = {}
    counts = _json_loads(row["counts_json"], {})
    if not isinstance(counts, Mapping):
        counts = {}
    summary: dict[str, Any] = {
        "id": row["id"],
        "projectId": row["project_id"],
        "sourceRevisionId": row["source_revision_id"],
        "reportSha256": row["report_sha256"],
        "junitSha256": row["junit_sha256"],
        "metadataSha256": row["metadata_sha256"],
        "sourceDigest": row["source_digest"],
        "repository": metadata.get("repository"),
        "ref": metadata.get("ref"),
        "commit": row["commit_sha"],
        "producer": metadata.get("producer"),
        "workflow": metadata.get("workflow"),
        "runId": metadata.get("runId"),
        "runAttempt": metadata.get("runAttempt"),
        "job": metadata.get("job"),
        "runnerOs": metadata.get("runnerOs"),
        "pythonVersion": metadata.get("pythonVersion"),
        "generatedAt": metadata.get("generatedAt"),
        "counts": {
            "total": int(counts.get("total") or 0),
            "passed": int(counts.get("passed") or 0),
            "failed": int(counts.get("failed") or 0),
            "error": int(counts.get("error") or 0),
            "skipped": int(counts.get("skipped") or 0),
        },
        "status": row["status"],
        "createdAt": row["created_at"],
        "createdBy": row["created_by"],
    }
    summary.update(public_trust_fields())
    if include_cases:
        normalized = _json_loads(row["normalized_json"], {})
        cases = normalized.get("cases") if isinstance(normalized, Mapping) else None
        summary["cases"] = cases if isinstance(cases, list) else []
    return summary


def _public_job(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "projectId": row["project_id"],
        "kind": row["kind"],
        "status": row["status"],
        "progress": int(row["progress"] or 0),
        "message": row["message"] or "",
        "error": row["error"],
        "resultId": row["result_id"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "startedAt": row["started_at"],
        "finishedAt": row["finished_at"],
    }


def _public_audit(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "ts": row["ts"],
        "actor": row["actor"],
        "action": row["action"],
        "detail": _json_loads(row["detail_json"], {}),
    }


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class PlatformService:
    """Platform service layer: persistent projects, revisions, jobs and audit.

    @satisfies TW-LLR-011
    """

    def __init__(
        self,
        config: PlatformConfig,
        pipeline: Any = None,
        *,
        start_workers: bool = True,
    ) -> None:
        self.config = config
        self.data_dir = Path(config.data_dir).expanduser().resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._projects_dir = self.data_dir / "projects"
        self._blobs_dir = self.data_dir / "blobs" / "archives"
        self._tmp_dir = self.data_dir / "tmp"
        for directory in (self._projects_dir, self._blobs_dir, self._tmp_dir):
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Uploaded source archives, requirement snapshots, evidence models and the
        # SQLite database are sensitive local data.  The service is single-user:
        # keep its data directory private even when the caller's umask is 022.
        for directory in (
            self.data_dir,
            self._projects_dir,
            self._blobs_dir.parent,
            self._blobs_dir,
            self._tmp_dir,
        ):
            try:
                os.chmod(directory, 0o700)
            except OSError:
                pass
        self.storage = Storage(self.data_dir)
        self.pipeline = pipeline if pipeline is not None else RealPipeline()
        self._locks_guard = threading.Lock()
        self._locks: dict[str, threading.RLock] = {}
        # Immutable coverage indexes keyed by evidence artifact identity.
        # Bounded LRU: normal browsing hits memory; edits/replacements change
        # size/mtime/ctime and therefore miss.  Read-only derived data only.
        self._coverage_guard = threading.Lock()
        self._coverage_cache: OrderedDict[tuple[Any, ...], dict[str, Any]] = OrderedDict()
        self._coverage_cache_max = 3
        self._closed = False
        self.recovered_jobs = 0
        # Bundled read-only self-management baseline (seeded only when assets
        # are shipped/configured; a broken bundle is logged and skipped).
        self.builtin_status: dict[str, Any] = {"seeded": False, "upgraded": False, "reason": None}
        self._cleanup_tmp()
        self._recover_interrupted()
        self._ensure_builtin_project(start_workers=start_workers)
        self.jobs = JobManager(self, workers=config.workers, enabled=start_workers)
        if start_workers:
            # Existing data directories already contain ready evidence (built by
            # an earlier process); warm the read-only coverage indexes off the
            # request path so the first browser query is also fast.
            threading.Thread(
                target=self._warm_existing_coverage_cache,
                name="tw-coverage-warm",
                daemon=True,
            ).start()

    # -- lifecycle ---------------------------------------------------------

    def close(self) -> None:
        if self._closed:
            return
        try:
            self.jobs.shutdown(wait=True)
        finally:
            self.storage.close()
            self._closed = True

    def _cleanup_tmp(self) -> None:
        """Remove unpublished temporary staging left under the data directory.

        @satisfies TW-LLR-122
        """
        try:
            children = list(self._tmp_dir.iterdir())
        except OSError:
            return
        for child in children:
            try:
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
            except OSError:
                pass

    def _recover_interrupted(self) -> int:
        """Mark jobs/revisions left queued/running by a crash as failed.

        Design choice: interrupted work is *not* silently re-queued (CMake
        configure can execute arbitrary project code, so re-running it without
        an explicit user action is undesirable).  The user re-submits.

        @satisfies TW-LLR-011
        @satisfies TW-LLR-122
        """

        jobs = self.storage.query_all("SELECT * FROM jobs WHERE status IN ('queued','running') ORDER BY created_at, rowid")
        src_rows = self.storage.query_all("SELECT id, snapshot_rel FROM source_revisions WHERE status IN ('queued','running')")
        ev_rows = self.storage.query_all("SELECT id, project_id, artifact_rel FROM evidence_revisions WHERE status IN ('queued','building')")
        if not jobs and not src_rows and not ev_rows:
            return 0
        now = utc_now()
        message = "服务在作业完成前重启，作业已中断，请重新发起。"
        with self.storage.transaction() as conn:
            for job in jobs:
                payload = _json_loads(job["payload_json"], {}) or {}
                kind = job["kind"]
                result_id = job["result_id"]
                if not result_id:
                    result_id = payload.get("sourceRevisionId") if kind == "source_scan" else payload.get("evidenceRevisionId")
                conn.execute(
                    "UPDATE jobs SET status='failed', message=?, error=?, result_id=COALESCE(result_id, ?), updated_at=?, finished_at=COALESCE(finished_at, ?) "
                    "WHERE id=? AND status IN ('queued','running')",
                    ("服务重启后作业已中断", message, result_id, now, now, job["id"]),
                )
                self._audit(conn, job["project_id"], "job_interrupted", {"jobId": job["id"], "kind": kind, "resultId": result_id}, "system", ts=now)
                conn.execute("UPDATE projects SET updated_at=? WHERE id=?", (now, job["project_id"]))
            conn.execute(
                "UPDATE source_revisions SET status='failed', error=?, updated_at=? WHERE status IN ('queued','running')",
                (message, now),
            )
            conn.execute(
                "UPDATE evidence_revisions SET status='failed', error=?, updated_at=? WHERE status IN ('queued','building')",
                (message, now),
            )
        for row in src_rows:
            self._remove_artifact_rel(row["snapshot_rel"])
        for row in ev_rows:
            self._remove_artifact_rel(row["artifact_rel"] or f"projects/{row['project_id']}/evidence-revisions/{row['id']}")
        self.recovered_jobs = len(jobs)
        if jobs:
            logger.warning("recovered %d interrupted job(s) after restart", len(jobs))
        return len(jobs)

    # -- low level helpers -------------------------------------------------

    def _project_lock(self, pid: str) -> threading.RLock:
        with self._locks_guard:
            lock = self._locks.get(pid)
            if lock is None:
                lock = threading.RLock()
                self._locks[pid] = lock
            return lock

    def _abs(self, rel: Optional[str]) -> Path:
        if not rel:
            raise InternalError("内部制品路径缺失")
        path = safe_relpath_under(self.data_dir, rel)
        if path is None:
            raise InternalError("内部制品路径越界")
        return path

    def _remove_artifact_rel(self, rel: Optional[str]) -> None:
        if not rel:
            return
        try:
            path = safe_relpath_under(self.data_dir, rel)
            if path is not None and path.exists() and path != self.data_dir:
                remove_tree(path)
        except OSError:
            pass

    def _audit(
        self,
        conn: Any,
        pid: str,
        action: str,
        detail: Optional[Mapping[str, Any]] = None,
        actor: str = "local-user",
        ts: Optional[str] = None,
    ) -> None:
        conn.execute(
            "INSERT INTO audit_log (id, project_id, ts, actor, action, detail_json) VALUES (?,?,?,?,?,?)",
            (new_id("aud"), pid, ts or utc_now(), actor, action, json_dumps(dict(detail or {}))),
        )

    def _touch_project(self, conn: Any, pid: str, ts: str) -> None:
        conn.execute("UPDATE projects SET updated_at=? WHERE id=?", (ts, pid))

    def _new_job(self, conn: Any, pid: str, kind: str, payload: Mapping[str, Any], ts: str) -> str:
        """Insert a queued job row for a source scan or evidence build.

        @satisfies TW-LLR-049
        """

        jid = new_id("job")
        conn.execute(
            "INSERT INTO jobs (id, project_id, kind, status, progress, message, error, result_id, created_at, updated_at, payload_json) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (jid, pid, kind, "queued", 0, "已排队，等待执行", None, None, ts, ts, json_dumps(dict(payload))),
        )
        return jid

    def _submit_job(self, jid: str) -> None:
        """Submit a queued job to the bounded worker pool; mark it crashed on failure.

        @satisfies TW-LLR-049
        """

        try:
            self.jobs.submit(jid)
        except Exception:
            logger.exception("could not submit job %s", jid)
            try:
                self.mark_job_crashed(jid)
            except Exception:
                logger.exception("could not mark job %s as crashed", jid)

    def _ensure_project(self, pid: Any) -> Any:
        if not isinstance(pid, str) or not pid:
            raise NotFoundError("项目不存在")
        row = self.storage.query_one("SELECT * FROM projects WHERE id=?", (pid,))
        if row is None:
            raise NotFoundError("项目不存在", details={"projectId": pid})
        return row

    def _job_row(self, jid: str) -> Any:
        row = self.storage.query_one("SELECT * FROM jobs WHERE id=?", (jid,))
        if row is None:
            raise NotFoundError("作业不存在", details={"jobId": jid})
        return row

    def _progress(self, jid: str, progress: int, message: str) -> None:
        """Persist progress (0-100) and a readable message for a running job.

        @satisfies TW-LLR-049
        """

        now = utc_now()
        with self.storage.transaction() as conn:
            conn.execute(
                "UPDATE jobs SET progress=?, message=?, updated_at=? WHERE id=? AND status='running'",
                (int(progress), message, now, jid),
            )

    # -- read-only protection / builtin self project ------------------------

    def _assert_project_writable(self, project: Any) -> Any:
        """Refuse every mutation of a bundled read-only project (HTTP 403)."""

        row = project if hasattr(project, "keys") else self._ensure_project(project)
        keys = row.keys() if hasattr(row, "keys") else []
        builtin_key = row["builtin_key"] if "builtin_key" in keys else None
        if builtin_key:
            raise PlatformError(
                "内置自管理项目为只读，不能修改；请先复制为可写项目。",
                code="BUILTIN_PROJECT_READONLY",
                status=403,
                details={"projectId": row["id"], "builtinKey": builtin_key},
            )
        return row

    def _builtin_artifacts_present(self, final_dir: Path, loaded: Mapping[str, Any]) -> bool:
        src = loaded["sourceRevision"]
        req = loaded["requirementSnapshot"]
        ev = loaded["evidenceRevision"]
        checks: list[Path] = [
            final_dir / "source-revisions" / src["id"] / "snapshot",
            final_dir / "source-revisions" / src["id"] / "scan.json",
        ]
        for role in ROLES:
            checks.append(final_dir / "requirement-snapshots" / req["id"] / "files" / f"{role}.csv")
        for name in ("trace-model.json", "trace-model.extended.json", "hierarchy-overlay.json"):
            checks.append(final_dir / "evidence-revisions" / ev["id"] / name)
        for report in loaded["verificationReports"]:
            checks.append(final_dir / "verification-reports" / report["id"] / "junit.xml")
        for path in checks:
            if path.suffix:
                if not path.is_file():
                    return False
            elif not path.is_dir():
                return False
        return True

    def _ensure_builtin_project(self, *, start_workers: bool) -> None:
        """Seed or upgrade the bundled read-only self-management project.

        Never raises: a missing or corrupt bundle is logged and the service
        continues with ordinary user projects only.  Existing user projects
        and the append-only audit history are never touched.
        """

        status = self.builtin_status
        configured = self.config.builtin_dir
        try:
            builtin_dir = resolve_builtin_dir(
                configured, console_dir=self.config.console_dir, start_workers=start_workers
            )
        except Exception as exc:  # noqa: BLE001 - never take the service down
            logger.warning("内置自管理项目目录解析失败，已跳过：%s", type(exc).__name__)
            status["reason"] = "resolve_failed"
            return
        if builtin_dir is None:
            status["reason"] = "not_bundled"
            return
        if not builtin_dir.is_dir() or not (builtin_dir / "manifest.json").is_file():
            status["reason"] = "assets_missing"
            if configured is not None:
                logger.warning("内置自管理项目资产缺失（缺少 manifest.json），已跳过种入")
            return
        try:
            loaded = load_builtin_manifest(builtin_dir)
        except BuiltinAssetError as exc:
            logger.warning("内置自管理项目资产校验失败，已跳过种入：%s", exc.message)
            status["reason"] = "invalid_assets"
            return
        except Exception as exc:  # noqa: BLE001
            logger.warning("内置自管理项目资产加载异常，已跳过种入：%s", type(exc).__name__)
            status["reason"] = "invalid_assets"
            return
        pid = BUILTIN_PROJECT_ID
        seed_id = loaded["seedId"]
        status["seedId"] = seed_id
        status["projectId"] = pid
        try:
            with self._project_lock(pid):
                existing = self.storage.query_one("SELECT * FROM projects WHERE id=?", (pid,))
                if existing is not None and not existing["builtin_key"]:
                    logger.warning("内置自管理项目的固定 ID 被非内置项目占用，已跳过种入")
                    status["reason"] = "id_conflict"
                    return
                final_dir = self._projects_dir / pid
                if (
                    existing is not None
                    and existing["builtin_seed_id"] == seed_id
                    and existing["builtin_key"]
                    and self._builtin_artifacts_present(final_dir, loaded)
                ):
                    status["reason"] = "up_to_date"
                    return
                self._seed_builtin_project(loaded, existing, final_dir=final_dir)
                status["seeded"] = True
                status["upgraded"] = existing is not None
                status["reason"] = "upgraded" if existing is not None else "seeded"
                logger.info(
                    "内置自管理项目已%s（seedId=%s）", "升级" if existing is not None else "种入", seed_id
                )
        except Exception as exc:  # noqa: BLE001 - bundle problems must not break startup
            status["reason"] = "seed_failed"
            if isinstance(exc, PlatformError):
                logger.warning("内置自管理项目种入失败，已跳过：%s", exc.message)
            else:
                logger.warning("内置自管理项目种入失败，已跳过：%s", type(exc).__name__)

    def _seed_builtin_project(self, loaded: Mapping[str, Any], existing: Any, *, final_dir: Path) -> None:
        pid = BUILTIN_PROJECT_ID
        src = loaded["sourceRevision"]
        req = loaded["requirementSnapshot"]
        ev = loaded["evidenceRevision"]
        project = loaded["project"]
        reports = loaded["verificationReports"]
        token = secrets.token_hex(6)
        staging_root = self._tmp_dir / f"builtin-seed-{token}"
        staging_project = staging_root / "projects" / pid
        backup_dir = self._tmp_dir / f"builtin-backup-{token}"
        db_committed = False
        fs_swapped = False
        try:
            # ---- 1. materialize verified bundle files into a staging project dir
            file_map: dict[str, Path] = {}
            src_prefix = src["snapshotDir"] + "/"
            for entry in loaded["files"]:
                rel = entry["path"]
                dest: Optional[Path] = None
                if rel == src["scanFile"]:
                    dest = staging_project / "source-revisions" / src["id"] / "scan.json"
                elif rel.startswith(src_prefix):
                    dest = staging_project / "source-revisions" / src["id"] / "snapshot" / Path(*rel[len(src_prefix):].split("/"))
                elif rel in req["files"].values():
                    for role, role_rel in req["files"].items():
                        if rel == role_rel:
                            dest = staging_project / "requirement-snapshots" / req["id"] / "files" / f"{role}.csv"
                            break
                elif rel.startswith(ev["dir"] + "/"):
                    rest = rel[len(ev["dir"]) + 1:]
                    if rest:
                        dest = staging_project / "evidence-revisions" / ev["id"] / Path(*rest.split("/"))
                else:
                    for report in reports:
                        if rel == report["junitFile"]:
                            dest = staging_project / "verification-reports" / report["id"] / "junit.xml"
                        elif rel == report["metadataFile"]:
                            dest = staging_project / "verification-reports" / report["id"] / "metadata.json"
                        elif rel == report["normalizedFile"]:
                            dest = staging_project / "verification-reports" / report["id"] / "normalized.json"
                        if dest is not None:
                            break
                if dest is None:
                    continue  # auxiliary listed files (validation.json, files.json…) are not needed at runtime
                if dest in file_map.values():
                    raise BuiltinAssetError("内置自管理项目资产文件映射冲突", details={"path": rel})
                file_map[rel] = dest
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(loaded["dir"].joinpath(*rel.split("/")), dest)
            required_rels = (
                [src["scanFile"]]
                + list(req["files"].values())
                + [ev["files"][name] for name in ("trace-model.json", "trace-model.extended.json", "hierarchy-overlay.json")]
                + [r[k] for r in reports for k in ("junitFile", "metadataFile", "normalizedFile")]
            )
            for required_rel in required_rels:
                if required_rel not in file_map:
                    raise BuiltinAssetError("内置自管理项目缺少必需资产", details={"path": required_rel})

            # ---- 2. compute DB rows
            extended_path = file_map[ev["files"]["trace-model.extended.json"]]
            evidence_extended = json.loads(extended_path.read_text(encoding="utf-8"))
            if not isinstance(evidence_extended, dict):
                raise BuiltinAssetError("内置证据模型格式异常")
            summary = normalize_evidence_summary(ev["summaryRaw"], evidence_extended)

            linked_report_id: Optional[str] = None
            model_verification = evidence_extended.get("verification")
            model_run = model_verification.get("run") if isinstance(model_verification, Mapping) else None
            if isinstance(model_run, Mapping) and isinstance(model_run.get("reportSha256"), str):
                for report in reports:
                    if report["reportSha256"] == model_run.get("reportSha256"):
                        linked_report_id = report["id"]
                        break

            # Publish the fully verified staging directory first; the previous
            # builtin artifacts (if any) are parked in a same-volume backup so a
            # failed DB transaction can be rolled back without half-written state.
            final_dir.parent.mkdir(parents=True, exist_ok=True)
            if final_dir.exists():
                if backup_dir.exists():
                    remove_tree(backup_dir)
                os.replace(final_dir, backup_dir)
            try:
                os.replace(staging_project, final_dir)
            except BaseException:
                if backup_dir.exists() and not final_dir.exists():
                    os.replace(backup_dir, final_dir)
                raise
            fs_swapped = True

            now = utc_now()
            prev_seed = existing["builtin_seed_id"] if existing is not None else None
            name_key_value = name_key(project["name"])
            active_activated_at = project["updatedAt"]
            with self.storage.transaction() as conn:
                if existing is None:
                    conn.execute(
                        "INSERT INTO projects (id, name, name_key, description, id_pattern, created_at, updated_at, "
                        "active_evidence_id, active_activated_at, active_actor, builtin_key, builtin_seed_id) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            pid, project["name"], name_key_value, project["description"], project["idPattern"],
                            project["createdAt"], project["updatedAt"], ev["id"], active_activated_at, "builtin",
                            loaded["builtinKey"], loaded["seedId"],
                        ),
                    )
                else:
                    # Keep the project row (and its append-only audit history) but
                    # replace all builtin-owned child rows and artifacts.
                    conn.execute("DELETE FROM jobs WHERE project_id=?", (pid,))
                    conn.execute("DELETE FROM evidence_revisions WHERE project_id=?", (pid,))
                    conn.execute("DELETE FROM verification_reports WHERE project_id=?", (pid,))
                    conn.execute("DELETE FROM requirement_snapshots WHERE project_id=?", (pid,))
                    conn.execute("DELETE FROM source_revisions WHERE project_id=?", (pid,))
                    conn.execute(
                        "UPDATE projects SET name=?, name_key=?, description=?, id_pattern=?, created_at=?, updated_at=?, "
                        "active_evidence_id=?, active_activated_at=?, active_actor=?, builtin_key=?, builtin_seed_id=? WHERE id=?",
                        (
                            project["name"], name_key_value, project["description"], project["idPattern"],
                            project["createdAt"], project["updatedAt"], ev["id"], active_activated_at, "builtin",
                            loaded["builtinKey"], loaded["seedId"], pid,
                        ),
                    )
                conn.execute(
                    "INSERT INTO source_revisions (id, project_id, status, display_name, filename, sha256, size_bytes, preset, config_name, "
                    "build_type, generator, cmake_version, created_at, updated_at, error, summary_json, snapshot_rel, source_root, origin, archive_sha256, raw_rel, job_id) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        src["id"], pid, "ready", src["displayName"], src["filename"], src["sha256"], int(src["sizeBytes"]),
                        src["preset"], src["configName"], src["buildType"], src["generator"], src["cmakeVersion"],
                        src["createdAt"], src["updatedAt"], None, json_dumps(src["summary"]),
                        f"projects/{pid}/source-revisions/{src['id']}/snapshot", None, "builtin", None, None, None,
                    ),
                )
                conn.execute(
                    "INSERT INTO requirement_snapshots (id, project_id, label, baseline, status, created_at, updated_at, counts_json, files_json, artifacts_rel, error) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        req["id"], pid, req["label"], req["baseline"], "active", req["createdAt"], req["updatedAt"],
                        json_dumps(req["counts"]), json_dumps(req["filesMeta"]),
                        f"projects/{pid}/requirement-snapshots/{req['id']}", None,
                    ),
                )
                conn.execute(
                    "INSERT INTO evidence_revisions (id, project_id, status, source_revision_id, requirement_snapshot_id, created_at, updated_at, error, summary_json, artifact_rel, job_id, verification_report_id) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        ev["id"], pid, "ready", src["id"], req["id"], ev["createdAt"], ev["updatedAt"], None,
                        json_dumps(summary), f"projects/{pid}/evidence-revisions/{ev['id']}", None, linked_report_id,
                    ),
                )
                for report in reports:
                    # Staging was atomically moved to final_dir above; read the
                    # published normalized bytes for the immutable DB copy.
                    normalized_text = (final_dir / "verification-reports" / report["id"] / "normalized.json").read_text(encoding="utf-8")
                    base_rel = f"projects/{pid}/verification-reports/{report['id']}"
                    conn.execute(
                        "INSERT INTO verification_reports (id, project_id, source_revision_id, report_sha256, junit_sha256, metadata_sha256, normalized_sha256, "
                        "source_digest, commit_sha, counts_json, status, metadata_json, normalized_json, junit_rel, metadata_rel, normalized_rel, created_at, created_by) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            report["id"], pid, src["id"], report["reportSha256"], report["junitSha256"], report["metadataSha256"],
                            sha256_bytes(normalized_text.encode("utf-8")),
                            report["sourceDigest"], report["commit"],
                            json_dumps(report["counts"]), report["status"], json_dumps(report["metadata"]), normalized_text,
                            f"{base_rel}/junit.xml", f"{base_rel}/metadata.json", f"{base_rel}/normalized.json",
                            report["createdAt"], report["createdBy"],
                        ),
                    )
                action = "builtin_project_seeded" if existing is None else "builtin_project_upgraded"
                detail: dict[str, Any] = {
                    "builtinKey": loaded["builtinKey"],
                    "seedId": loaded["seedId"],
                    "projectId": pid,
                    "sourceRevisionId": src["id"],
                    "requirementSnapshotId": req["id"],
                    "evidenceRevisionId": ev["id"],
                    "verificationReportIds": [r["id"] for r in reports],
                }
                if prev_seed is not None:
                    detail["previousSeedId"] = prev_seed
                self._audit(conn, pid, action, detail, "system", ts=now)

            db_committed = True
            if backup_dir.exists():
                remove_tree(backup_dir)
        finally:
            remove_tree(staging_root)
            if not db_committed:
                if fs_swapped and final_dir.exists():
                    remove_tree(final_dir)
                if backup_dir.exists():
                    if not final_dir.exists():
                        try:
                            os.replace(backup_dir, final_dir)
                        except OSError:
                            pass
                    else:
                        remove_tree(backup_dir)
            elif backup_dir.exists():
                remove_tree(backup_dir)

    # -- health / projects -------------------------------------------------

    def health(self) -> dict[str, Any]:
        return {"status": "ok", "service": SERVICE_NAME, "version": __version__}

    def _active_from_rows(self, project: Mapping[str, Any], evidence_id: Optional[str], source_id: Optional[str], req_id: Optional[str]) -> Optional[dict[str, Any]]:
        if not project["active_evidence_id"] or not source_id:
            return None
        return {
            "evidenceRevisionId": project["active_evidence_id"],
            "sourceRevisionId": source_id,
            "requirementSnapshotId": req_id,
            "activatedAt": project["active_activated_at"],
            "actor": project["active_actor"],
            "studioUrl": f"/studio/{project['id']}/index.html",
        }

    def create_project(self, body: Any, *, actor: Optional[str] = None) -> dict[str, Any]:
        """Validate and create a project, rejecting duplicate names and writing audit.

        @satisfies TW-LLR-005
        """

        data = require_object(body)
        actor = clean_actor(data.get("actor") if data.get("actor") is not None else actor)
        name = clean_text(data.get("name"), "name", required=True, min_len=1, max_len=120, allow_newlines=False)
        assert name is not None
        description = clean_text(data.get("description"), "description", max_len=4000, default="")
        if description is None:
            description = ""
        raw_pattern = data.get("idPattern")
        pattern: Optional[str] = None
        if raw_pattern is not None:
            pattern = clean_text(raw_pattern, "idPattern", required=True, max_len=512, allow_newlines=False)
            assert pattern is not None
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValidationError("idPattern 不是合法的正则表达式", details={"reason": str(exc.msg), "position": exc.pos}) from None
        key = name_key(name)
        now = utc_now()
        with self.storage.transaction() as conn:
            existing = conn.execute("SELECT id FROM projects WHERE name_key=?", (key,)).fetchone()
            if existing is not None:
                raise ConflictError("已存在同名项目", details={"conflictingProjectId": existing["id"]})
            for _ in range(8):
                pid = new_id("prj")
                if conn.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone() is None:
                    break
            else:  # pragma: no cover
                raise InternalError("无法生成唯一项目 ID")
            conn.execute(
                "INSERT INTO projects (id, name, name_key, description, id_pattern, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                (pid, name, key, description, pattern, now, now),
            )
            self._audit(conn, pid, "create_project", {"name": name}, actor, ts=now)
            row = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        return {"project": _public_project(row)}

    def list_projects(self) -> dict[str, Any]:
        """List projects newest-updated first with activeSummary and read-only flags.

        @satisfies TW-LLR-005
        """

        rows = self.storage.query_all(
            "SELECT p.*, e.source_revision_id AS active_source_id, e.requirement_snapshot_id AS active_req_id "
            "FROM projects p LEFT JOIN evidence_revisions e ON e.id = p.active_evidence_id "
            "ORDER BY (p.builtin_key IS NULL) ASC, p.updated_at DESC, p.created_at DESC, p.rowid DESC"
        )
        projects: list[dict[str, Any]] = []
        for row in rows:
            builtin_key = row["builtin_key"] if "builtin_key" in row.keys() else None
            projects.append(
                {
                    "id": row["id"],
                    "name": row["name"],
                    "description": row["description"],
                    "updatedAt": row["updated_at"],
                    "builtin": bool(builtin_key),
                    "readOnly": bool(builtin_key),
                    "builtinKey": builtin_key,
                    "activeSummary": self._active_from_rows(row, row["active_evidence_id"], row["active_source_id"], row["active_req_id"]),
                }
            )
        return {"projects": projects}

    def project_detail(self, pid: str) -> dict[str, Any]:
        """Return the project with newest-first revisions, recent jobs and audit.

        @satisfies TW-LLR-005
        @satisfies TW-LLR-006
        """

        project = self._ensure_project(pid)
        active_id = project["active_evidence_id"]
        source_rows = self.storage.query_all(
            "SELECT * FROM source_revisions WHERE project_id=? ORDER BY created_at DESC, rowid DESC", (pid,)
        )
        req_rows = self.storage.query_all(
            "SELECT * FROM requirement_snapshots WHERE project_id=? ORDER BY created_at DESC, rowid DESC", (pid,)
        )
        evidence_rows = self.storage.query_all(
            "SELECT e.*, s.display_name AS source_label, r.label AS requirement_label FROM evidence_revisions e "
            "JOIN source_revisions s ON s.id = e.source_revision_id "
            "JOIN requirement_snapshots r ON r.id = e.requirement_snapshot_id "
            "WHERE e.project_id=? ORDER BY e.created_at DESC, e.rowid DESC",
            (pid,),
        )
        job_rows = self.storage.query_all(
            "SELECT * FROM jobs WHERE project_id=? ORDER BY created_at DESC, rowid DESC LIMIT 50", (pid,)
        )
        audit_rows = self.storage.query_all(
            "SELECT * FROM audit_log WHERE project_id=? ORDER BY seq DESC LIMIT 50", (pid,)
        )
        verification_rows = self.storage.query_all(
            "SELECT * FROM verification_reports WHERE project_id=? ORDER BY created_at DESC, rowid DESC", (pid,)
        )
        active: Optional[dict[str, Any]] = None
        if active_id:
            for row in evidence_rows:
                if row["id"] == active_id:
                    active = {
                        "evidenceRevisionId": active_id,
                        "sourceRevisionId": row["source_revision_id"],
                        "requirementSnapshotId": row["requirement_snapshot_id"],
                        "activatedAt": project["active_activated_at"],
                        "actor": project["active_actor"],
                        "studioUrl": f"/studio/{pid}/index.html",
                    }
                    break
        return {
            "project": {
                "id": project["id"],
                "name": project["name"],
                "description": project["description"],
                "idPattern": project["id_pattern"],
                "createdAt": project["created_at"],
                "updatedAt": project["updated_at"],
                "builtin": bool(project["builtin_key"]),
                "readOnly": bool(project["builtin_key"]),
                "builtinKey": project["builtin_key"],
            },
            "sourceRevisions": [_public_source(row) for row in source_rows],
            "requirementSnapshots": [_public_requirement(row) for row in req_rows],
            "evidenceRevisions": [_public_evidence(row, active_id) for row in evidence_rows],
            "verificationReports": [_public_verification_report(row) for row in verification_rows],
            "active": active,
            "jobs": [_public_job(row) for row in job_rows],
            "audit": [_public_audit(row) for row in audit_rows],
        }

    def project_exists(self, pid: str) -> bool:
        return self.storage.query_one("SELECT 1 AS x FROM projects WHERE id=?", (pid,)) is not None

    def project_has_active(self, pid: str) -> bool:
        row = self.storage.query_one("SELECT active_evidence_id FROM projects WHERE id=?", (pid,))
        return bool(row is not None and row["active_evidence_id"])

    def get_job(self, jid: str) -> dict[str, Any]:
        return _public_job(self._job_row(jid))

    def get_audit(self, pid: str, limit: int = 50) -> dict[str, Any]:
        self._ensure_project(pid)
        limit = max(1, min(int(limit), 500))
        rows = self.storage.query_all("SELECT * FROM audit_log WHERE project_id=? ORDER BY seq DESC LIMIT ?", (pid, limit))
        return {"audit": [_public_audit(row) for row in rows]}

    # -- CI verification reports (self-reported artifacts) ------------------

    def import_verification_report(
        self,
        pid: str,
        body: Any,
        *,
        expected_source_digest: Optional[str] = None,
        actor: Optional[str] = None,
    ) -> dict[str, Any]:
        """Validate and immutably store one self-reported CI verification artifact.

        ``body`` is ``{"junitXml"|"junitBase64", "metadata": {...},
        "sourceRevisionId"?: str, "actor"?: str}``.  Nothing is written unless
        the JUnit bytes, metadata hash, testcase shape and source snapshot
        digest all validate; oversized/invalid input never leaves partial files
        or database rows behind.
        """

        data = require_object(body)
        project = self._ensure_project(pid)
        self._assert_project_writable(project)
        allowed = {"junitXml", "junitBase64", "metadata", "actor", "sourceRevisionId"}
        unknown = sorted(set(data.keys()) - allowed)
        if unknown:
            raise ValidationError(
                "包含不支持的字段：" + ", ".join(str(key) for key in unknown),
                details={"unexpected": unknown, "allowed": sorted(allowed)},
            )
        actor_raw = data.get("actor") if data.get("actor") is not None else actor
        actor_clean = clean_actor(actor_raw)
        xml_value = data.get("junitXml")
        b64_value = data.get("junitBase64")
        if (xml_value is None) == (b64_value is None):
            raise ValidationError("必须且只能提供 junitXml 或 junitBase64 之一")
        if xml_value is not None:
            if not isinstance(xml_value, str):
                raise ValidationError("junitXml 必须是 UTF-8 文本字符串")
            try:
                junit_bytes = xml_value.encode("utf-8")
            except UnicodeEncodeError:
                raise ValidationError("junitXml 包含无法编码为 UTF-8 的字符") from None
        else:
            if not isinstance(b64_value, str):
                raise ValidationError("junitBase64 必须是 base64 字符串")
            try:
                junit_bytes = base64.b64decode("".join(b64_value.split()), validate=True)
            except (binascii.Error, ValueError):
                raise ValidationError("junitBase64 不是合法的 base64 数据") from None
        if "metadata" not in data or data.get("metadata") is None:
            raise ValidationError("metadata 为必填对象")
        raw_source_arg = data.get("sourceRevisionId")
        source_arg: Optional[str] = None
        if raw_source_arg is not None:
            if not isinstance(raw_source_arg, str) or not raw_source_arg.strip() or len(raw_source_arg.strip()) > 128:
                raise ValidationError("sourceRevisionId 必须是非空字符串")
            if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_source_arg):
                raise ValidationError("sourceRevisionId 不能包含控制字符")
            source_arg = raw_source_arg.strip()
        limits = self.config.limits
        normalized = build_verification_run(
            junit_bytes,
            data.get("metadata"),
            max_junit_bytes=int(getattr(limits, "max_verification_report_bytes", 8 * 1024 * 1024)),
            max_cases=int(getattr(limits, "max_verification_cases", 20000)),
            max_metadata_bytes=int(getattr(limits, "max_verification_metadata_bytes", 256 * 1024)),
        )
        run = normalized["run"]
        declared_digest = run["sourceDigest"]
        if expected_source_digest is not None:
            if not isinstance(expected_source_digest, str) or not expected_source_digest.startswith("sha256:"):
                raise ValidationError("expected_source_digest 必须是 sha256:<64hex>")
            if declared_digest != expected_source_digest:
                raise VerificationError(
                    "metadata.sourceDigest 与请求期望的源码摘要不一致",
                    code="SOURCE_DIGEST_MISMATCH",
                    status=422,
                    details={
                        "declaredSourceDigest": declared_digest,
                        "expectedSourceDigest": expected_source_digest,
                    },
                )
        with self._project_lock(pid):
            now = utc_now()
            # ---- resolve target source revision and verify its snapshot digest
            if source_arg is not None:
                source = self.storage.query_one(
                    "SELECT * FROM source_revisions WHERE id=? AND project_id=?", (source_arg, pid)
                )
                if source is None:
                    raise NotFoundError("源码版本不存在", details={"sourceRevisionId": source_arg})
                if source["status"] != "ready":
                    raise ConflictError(
                        "所选源码版本尚未就绪，无法校验验证报告的源码摘要",
                        code="SOURCE_REVISION_NOT_READY",
                        details={"sourceRevisionId": source["id"], "status": source["status"]},
                    )
            else:
                source = self.storage.query_one(
                    "SELECT * FROM source_revisions WHERE project_id=? AND status='ready' "
                    "ORDER BY created_at DESC, rowid DESC LIMIT 1",
                    (pid,),
                )
                if source is None:
                    raise ConflictError(
                        "没有已就绪的源码版本，无法校验验证报告的源码摘要；请先导入源码并等待扫描成功",
                        code="NO_READY_SOURCE_REVISION",
                        details={"projectId": pid},
                    )
            snapshot_rel = source["snapshot_rel"]
            snapshot_dir = self._abs(snapshot_rel) if snapshot_rel else None
            if snapshot_dir is None or not snapshot_dir.is_dir():
                raise ConflictError(
                    "源码版本快照缺失，无法校验验证报告的源码摘要",
                    code="VERIFICATION_SOURCE_SNAPSHOT_MISSING",
                    details={"sourceRevisionId": source["id"]},
                )
            try:
                actual_digest = snapshot_source_digest(snapshot_dir)
            except (FileNotFoundError, NotADirectoryError):
                raise ConflictError(
                    "源码版本快照缺失，无法校验验证报告的源码摘要",
                    code="VERIFICATION_SOURCE_SNAPSHOT_MISSING",
                    details={"sourceRevisionId": source["id"]},
                ) from None
            except PlatformError:
                raise
            except Exception:
                logger.exception("could not compute source snapshot digest for %s", source["id"])
                raise InternalError("无法计算源码快照摘要") from None
            if declared_digest != actual_digest:
                raise VerificationError(
                    "metadata.sourceDigest 与所选源码版本的快照内容摘要不一致",
                    code="SOURCE_DIGEST_MISMATCH",
                    status=422,
                    details={
                        "declaredSourceDigest": declared_digest,
                        "snapshotSourceDigest": actual_digest,
                        "sourceRevisionId": source["id"],
                    },
                )
            # ---- allocate id, write staging, publish atomically
            vid = ""
            final_dir: Optional[Path] = None
            for _ in range(16):
                candidate = new_id("ver")
                if (
                    self.storage.query_one("SELECT 1 FROM verification_reports WHERE id=?", (candidate,)) is None
                    and not (self._projects_dir / pid / "verification-reports" / candidate).exists()
                ):
                    vid = candidate
                    break
            if not vid:
                raise InternalError("无法生成唯一验证报告 ID")
            rel_dir = f"projects/{pid}/verification-reports/{vid}"
            final_dir = self._abs(rel_dir)
            staging = self._tmp_dir / f"ver-{vid}-{secrets.token_hex(6)}"
            published = False
            try:
                staging.mkdir(parents=True, exist_ok=False)
                (staging / "junit.xml").write_bytes(junit_bytes)
                (staging / "metadata.json").write_bytes(normalized["metadataBytes"])
                (staging / "normalized.json").write_bytes(normalized["normalizedBytes"])
                final_dir.parent.mkdir(parents=True, exist_ok=True)
                if final_dir.exists():
                    raise InternalError("验证报告制品目录已存在，无法发布")
                os.rename(staging, final_dir)
                published = True
                counts = normalized["counts"]
                with self.storage.transaction() as conn:
                    fresh_project = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
                    if fresh_project is None:
                        raise NotFoundError("项目不存在")
                    self._assert_project_writable(fresh_project)
                    conn.execute(
                        "INSERT INTO verification_reports (id, project_id, source_revision_id, report_sha256, junit_sha256, metadata_sha256, normalized_sha256, "
                        "source_digest, commit_sha, counts_json, status, metadata_json, normalized_json, junit_rel, metadata_rel, normalized_rel, created_at, created_by) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            vid, pid, source["id"], normalized["junitSha256"], normalized["junitSha256"],
                            normalized["metadataSha256"], sha256_bytes(normalized["normalizedBytes"]), run["sourceDigest"], run["commit"], json_dumps(counts),
                            normalized["status"], normalized["metadataBytes"].decode("utf-8"),
                            normalized["normalizedBytes"].decode("utf-8"),
                            f"{rel_dir}/junit.xml", f"{rel_dir}/metadata.json", f"{rel_dir}/normalized.json",
                            now, actor_clean,
                        ),
                    )
                    self._audit(
                        conn,
                        pid,
                        "verification_report_imported",
                        {
                            "verificationReportId": vid,
                            "sourceRevisionId": source["id"],
                            "reportSha256": normalized["junitSha256"],
                            "junitSha256": normalized["junitSha256"],
                            "metadataSha256": normalized["metadataSha256"],
                            "normalizedSha256": sha256_bytes(normalized["normalizedBytes"]),
                            "sourceDigest": run["sourceDigest"],
                            "commit": run["commit"],
                            "producer": run["producer"],
                            "workflow": run["workflow"],
                            "runId": run["runId"],
                            "runAttempt": run["runAttempt"],
                            "job": run["job"],
                            "counts": counts,
                            "status": normalized["status"],
                            "trust": TRUST,
                            "signatureVerified": False,
                        },
                        actor_clean,
                        ts=now,
                    )
                    self._touch_project(conn, pid, now)
                    row = conn.execute("SELECT * FROM verification_reports WHERE id=?", (vid,)).fetchone()
            except BaseException:
                if published and final_dir is not None and final_dir.exists():
                    remove_tree(final_dir)
                # Do not leave an empty parent directory behind after a failed
                # first import (best-effort; a non-empty dir is never touched).
                try:
                    if final_dir is not None and final_dir.parent.is_dir() and not any(final_dir.parent.iterdir()):
                        final_dir.parent.rmdir()
                except OSError:
                    pass
                raise
            finally:
                if staging.exists():
                    remove_tree(staging)
        return {"verificationReport": _public_verification_report(row, include_cases=True)}

    def list_verification_reports(self, pid: str) -> dict[str, Any]:
        self._ensure_project(pid)
        rows = self.storage.query_all(
            "SELECT * FROM verification_reports WHERE project_id=? ORDER BY created_at DESC, rowid DESC", (pid,)
        )
        return {"verificationReports": [_public_verification_report(row) for row in rows]}

    def get_verification_report(self, pid: str, vid: str) -> dict[str, Any]:
        self._ensure_project(pid)
        if not isinstance(vid, str) or not vid:
            raise NotFoundError("验证报告不存在")
        row = self.storage.query_one(
            "SELECT * FROM verification_reports WHERE id=? AND project_id=?", (vid, pid)
        )
        if row is None:
            raise NotFoundError("验证报告不存在", details={"verificationReportId": vid})
        return {"verificationReport": _public_verification_report(row, include_cases=True)}

    # -- project copy (deep copy into a new writable project) ---------------

    @staticmethod
    def _copy_artifact_dir(src: Path, dst: Path) -> None:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst, symlinks=False, copy_function=shutil.copyfile)

    def copy_project(self, pid: str, body: Any = None, *, actor: Optional[str] = None) -> dict[str, Any]:
        """Deep-copy a project (typically the builtin read-only baseline).

        Every copied revision gets a fresh ID and its own private artifact
        directory; nothing in the new project references the source project's
        mutable paths.  The new project is always writable (``builtin=false``).
        """

        data = body if body is not None else {}
        data = require_object(data)
        allowed = {"name", "actor"}
        unknown = sorted(set(data.keys()) - allowed)
        if unknown:
            raise ValidationError(
                "包含不支持的字段：" + ", ".join(str(key) for key in unknown),
                details={"unexpected": unknown, "allowed": sorted(allowed)},
            )
        actor_clean = clean_actor(data.get("actor") if data.get("actor") is not None else actor)
        requested_name = data.get("name")
        explicit_name: Optional[str] = None
        if requested_name is not None:
            explicit_name = clean_text(requested_name, "name", required=True, min_len=1, max_len=120, allow_newlines=False)
            assert explicit_name is not None

        def name_row(value: str) -> Any:
            return self.storage.query_one("SELECT id FROM projects WHERE name_key=?", (name_key(value),))

        with self._project_lock(pid):
            project = self._ensure_project(pid)
            now = utc_now()
            if explicit_name is not None:
                conflict = name_row(explicit_name)
                if conflict is not None:
                    raise ConflictError("已存在同名项目", details={"conflictingProjectId": conflict["id"]})
                new_name = explicit_name
            else:
                base_name = f"{project['name']} · 副本"
                if len(base_name) > 120:
                    base_name = base_name[:120]
                new_name = base_name
                suffix = 2
                while name_row(new_name) is not None:
                    tail = f" {suffix}"
                    new_name = base_name[: 120 - len(tail)] + tail
                    suffix += 1
                    if suffix > 500:
                        raise ConflictError("无法为副本生成唯一名称，请显式提供 name")

            sources = self.storage.query_all(
                "SELECT * FROM source_revisions WHERE project_id=? ORDER BY created_at, rowid", (pid,)
            )
            requirements = self.storage.query_all(
                "SELECT * FROM requirement_snapshots WHERE project_id=? ORDER BY created_at, rowid", (pid,)
            )
            evidences = self.storage.query_all(
                "SELECT * FROM evidence_revisions WHERE project_id=? ORDER BY created_at, rowid", (pid,)
            )
            reports = self.storage.query_all(
                "SELECT * FROM verification_reports WHERE project_id=? ORDER BY created_at, rowid", (pid,)
            )
            used_ids: set[str] = set()

            def fresh(prefix: str, table: str) -> str:
                for _ in range(32):
                    candidate = new_id(prefix)
                    if candidate in used_ids:
                        continue
                    if self.storage.query_one(f"SELECT 1 FROM {table} WHERE id=?", (candidate,)) is not None:
                        continue
                    used_ids.add(candidate)
                    return candidate
                raise InternalError("无法生成唯一 ID")

            copied_sources = [row for row in sources if row["status"] in ("ready", "failed")]
            src_map = {row["id"]: fresh("src", "source_revisions") for row in copied_sources}
            req_map = {row["id"]: fresh("req", "requirement_snapshots") for row in requirements}
            copied_evidence = [
                row
                for row in evidences
                if row["status"] in ("ready", "failed")
                and row["source_revision_id"] in src_map
                and row["requirement_snapshot_id"] in req_map
            ]
            ev_map = {row["id"]: fresh("ev", "evidence_revisions") for row in copied_evidence}
            copied_reports = [
                row for row in reports if row["source_revision_id"] is None or row["source_revision_id"] in src_map
            ]
            rep_map = {row["id"]: fresh("ver", "verification_reports") for row in copied_reports}
            new_pid = fresh("prj", "projects")
            old_active = project["active_evidence_id"]
            new_active = ev_map.get(old_active) if old_active else None
            new_active_req_old: Optional[str] = None
            if new_active is not None:
                for row in copied_evidence:
                    if ev_map[row["id"]] == new_active:
                        new_active_req_old = row["requirement_snapshot_id"]
                        break

            token = secrets.token_hex(6)
            staging_root = self._tmp_dir / f"copy-{new_pid}-{token}"
            staging_project = staging_root / "projects" / new_pid
            final_project = self._projects_dir / new_pid
            published = False
            try:
                # ---- copy every immutable artifact into the private staging project
                new_source_rows: list[dict[str, Any]] = []
                for row in copied_sources:
                    old_sid = row["id"]
                    new_sid = src_map[old_sid]
                    old_rel = row["snapshot_rel"] or f"projects/{pid}/source-revisions/{old_sid}/snapshot"
                    new_rel = f"projects/{new_pid}/source-revisions/{new_sid}/snapshot"
                    old_dir = self._abs(old_rel)
                    new_dir = staging_project / "source-revisions" / new_sid / "snapshot"
                    if old_dir.is_dir():
                        self._copy_artifact_dir(old_dir, new_dir)
                    elif row["status"] == "ready":
                        raise ConflictError(
                            "源项目制品缺失，无法复制项目",
                            details={"artifact": "source-snapshot", "sourceRevisionId": old_sid},
                        )
                    old_scan = self.data_dir / "projects" / pid / "source-revisions" / old_sid / "scan.json"
                    new_scan = staging_project / "source-revisions" / new_sid / "scan.json"
                    if old_scan.is_file():
                        new_scan.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(old_scan, new_scan)
                    elif row["status"] == "ready":
                        raise ConflictError(
                            "源项目制品缺失，无法复制项目",
                            details={"artifact": "source-scan", "sourceRevisionId": old_sid},
                        )
                    new_source_rows.append({"row": row, "id": new_sid, "snapshot_rel": new_rel})

                new_req_rows: list[dict[str, Any]] = []
                for row in requirements:
                    old_rid = row["id"]
                    new_rid = req_map[old_rid]
                    old_rel = row["artifacts_rel"] or f"projects/{pid}/requirement-snapshots/{old_rid}"
                    new_rel = f"projects/{new_pid}/requirement-snapshots/{new_rid}"
                    old_dir = self._abs(old_rel)
                    if old_dir.is_dir():
                        self._copy_artifact_dir(old_dir, staging_project / "requirement-snapshots" / new_rid)
                    elif row["status"] != "failed":
                        raise ConflictError(
                            "源项目制品缺失，无法复制项目",
                            details={"artifact": "requirement-snapshot", "requirementSnapshotId": old_rid},
                        )
                    new_status = row["status"]
                    if new_active_req_old is not None:
                        new_status = "active" if old_rid == new_active_req_old else (
                            "superseded" if row["status"] == "active" else row["status"]
                        )
                    new_req_rows.append({"row": row, "id": new_rid, "artifacts_rel": new_rel, "status": new_status})

                new_ev_rows: list[dict[str, Any]] = []
                for row in copied_evidence:
                    old_eid = row["id"]
                    new_eid = ev_map[old_eid]
                    old_rel = row["artifact_rel"] or f"projects/{pid}/evidence-revisions/{old_eid}"
                    new_rel = f"projects/{new_pid}/evidence-revisions/{new_eid}"
                    old_dir = self._abs(old_rel)
                    if old_dir.is_dir():
                        self._copy_artifact_dir(old_dir, staging_project / "evidence-revisions" / new_eid)
                    elif row["status"] == "ready":
                        raise ConflictError(
                            "源项目制品缺失，无法复制项目",
                            details={"artifact": "evidence-revision", "evidenceRevisionId": old_eid},
                        )
                    new_ev_rows.append(
                        {
                            "row": row,
                            "id": new_eid,
                            "artifact_rel": new_rel,
                            "verification_report_id": rep_map.get(row["verification_report_id"]),
                        }
                    )

                new_report_rows: list[dict[str, Any]] = []
                for row in copied_reports:
                    old_vid = row["id"]
                    new_vid = rep_map[old_vid]
                    old_base_rel = row["junit_rel"].rsplit("/", 1)[0]
                    new_base_rel = f"projects/{new_pid}/verification-reports/{new_vid}"
                    old_dir = self._abs(old_base_rel)
                    if not old_dir.is_dir():
                        raise ConflictError(
                            "源项目制品缺失，无法复制项目",
                            details={"artifact": "verification-report", "verificationReportId": old_vid},
                        )
                    new_dir = staging_project / "verification-reports" / new_vid
                    self._copy_artifact_dir(old_dir, new_dir)
                    for required_name in ("junit.xml", "metadata.json", "normalized.json"):
                        if not (new_dir / required_name).is_file():
                            raise ConflictError(
                                "源项目制品缺失，无法复制项目",
                                details={"artifact": "verification-report", "verificationReportId": old_vid},
                            )
                    new_report_rows.append(
                        {
                            "row": row,
                            "id": new_vid,
                            "source_revision_id": src_map.get(row["source_revision_id"]),
                            "junit_rel": f"{new_base_rel}/junit.xml",
                            "metadata_rel": f"{new_base_rel}/metadata.json",
                            "normalized_rel": f"{new_base_rel}/normalized.json",
                        }
                    )

                # ---- publish artifact directory, then insert DB rows atomically
                staging_project.mkdir(parents=True, exist_ok=True)
                if final_project.exists():
                    raise ConflictError("无法分配副本制品目录，请重试")
                os.replace(staging_project, final_project)
                published = True
                try:
                    with self.storage.transaction() as conn:
                        conflict = conn.execute("SELECT id FROM projects WHERE name_key=?", (name_key(new_name),)).fetchone()
                        if conflict is not None:
                            raise ConflictError("已存在同名项目", details={"conflictingProjectId": conflict["id"]})
                        conn.execute(
                            "INSERT INTO projects (id, name, name_key, description, id_pattern, created_at, updated_at, "
                            "active_evidence_id, active_activated_at, active_actor, builtin_key, builtin_seed_id) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (
                                new_pid, new_name, name_key(new_name), project["description"], project["id_pattern"],
                                now, now, new_active, now if new_active else None,
                                actor_clean if new_active else None, None, None,
                            ),
                        )
                        for item in new_source_rows:
                            row = item["row"]
                            conn.execute(
                                "INSERT INTO source_revisions (id, project_id, status, display_name, filename, sha256, size_bytes, preset, config_name, "
                                "build_type, generator, cmake_version, created_at, updated_at, error, summary_json, snapshot_rel, source_root, origin, archive_sha256, raw_rel, job_id) "
                                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                (
                                    item["id"], new_pid, row["status"], row["display_name"], row["filename"], row["sha256"],
                                    int(row["size_bytes"] or 0), row["preset"], row["config_name"], row["build_type"],
                                    row["generator"], row["cmake_version"], row["created_at"], row["updated_at"], row["error"],
                                    row["summary_json"], item["snapshot_rel"], None, row["origin"], row["archive_sha256"], None, None,
                                ),
                            )
                        for item in new_req_rows:
                            row = item["row"]
                            conn.execute(
                                "INSERT INTO requirement_snapshots (id, project_id, label, baseline, status, created_at, updated_at, counts_json, files_json, artifacts_rel, error) "
                                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                (
                                    item["id"], new_pid, row["label"], row["baseline"], item["status"], row["created_at"],
                                    row["updated_at"], row["counts_json"], row["files_json"], item["artifacts_rel"], row["error"],
                                ),
                            )
                        for item in new_ev_rows:
                            row = item["row"]
                            conn.execute(
                                "INSERT INTO evidence_revisions (id, project_id, status, source_revision_id, requirement_snapshot_id, created_at, updated_at, error, summary_json, artifact_rel, job_id, verification_report_id) "
                                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                                (
                                    item["id"], new_pid, row["status"], src_map[row["source_revision_id"]],
                                    req_map[row["requirement_snapshot_id"]], row["created_at"], row["updated_at"], row["error"],
                                    row["summary_json"], item["artifact_rel"], None, item["verification_report_id"],
                                ),
                            )
                        for item in new_report_rows:
                            row = item["row"]
                            conn.execute(
                                "INSERT INTO verification_reports (id, project_id, source_revision_id, report_sha256, junit_sha256, metadata_sha256, normalized_sha256, "
                                "source_digest, commit_sha, counts_json, status, metadata_json, normalized_json, junit_rel, metadata_rel, normalized_rel, created_at, created_by) "
                                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                (
                                    item["id"], new_pid, item["source_revision_id"], row["report_sha256"], row["junit_sha256"],
                                    row["metadata_sha256"], row["normalized_sha256"], row["source_digest"], row["commit_sha"], row["counts_json"],
                                    row["status"], row["metadata_json"], row["normalized_json"], item["junit_rel"],
                                    item["metadata_rel"], item["normalized_rel"], row["created_at"], row["created_by"],
                                ),
                            )
                        self._audit(
                            conn,
                            new_pid,
                            "project_copied",
                            {
                                "sourceProjectId": pid,
                                "newProjectId": new_pid,
                                "name": new_name,
                                "sourceRevisionIds": [item["id"] for item in new_source_rows],
                                "requirementSnapshotIds": [item["id"] for item in new_req_rows],
                                "evidenceRevisionIds": [item["id"] for item in new_ev_rows],
                                "verificationReportIds": [item["id"] for item in new_report_rows],
                                "activeEvidenceId": new_active,
                            },
                            actor_clean,
                            ts=now,
                        )
                        new_row = conn.execute("SELECT * FROM projects WHERE id=?", (new_pid,)).fetchone()
                except BaseException:
                    if published and final_project.exists():
                        remove_tree(final_project)
                    published = False
                    raise
            except sqlite3.IntegrityError:
                raise ConflictError("已存在同名项目") from None
            finally:
                if staging_root.exists():
                    remove_tree(staging_root)
        public_project = _public_project(new_row)
        public_project["activeEvidenceId"] = new_active
        return {"project": public_project}

    def get_source_revision(self, pid: str, sid: str) -> dict[str, Any]:
        self._ensure_project(pid)
        row = self.storage.query_one("SELECT * FROM source_revisions WHERE id=? AND project_id=?", (sid, pid))
        if row is None:
            raise NotFoundError("源码版本不存在")
        return {"sourceRevision": _public_source(row)}

    def get_evidence_revision(self, pid: str, eid: str) -> dict[str, Any]:
        project = self._ensure_project(pid)
        row = self.storage.query_one(
            "SELECT e.*, s.display_name AS source_label, r.label AS requirement_label FROM evidence_revisions e "
            "JOIN source_revisions s ON s.id=e.source_revision_id JOIN requirement_snapshots r ON r.id=e.requirement_snapshot_id "
            "WHERE e.id=? AND e.project_id=?",
            (eid, pid),
        )
        if row is None:
            raise NotFoundError("证据版本不存在")
        return {"evidenceRevision": _public_evidence(row, project["active_evidence_id"])}

    # -- source imports ----------------------------------------------------

    def _resolve_allowed_source_path(self, value: Any) -> Path:
        """Resolve sourcePath strictly and require it inside a configured allow root.

        @satisfies TW-LLR-042
        """

        if not self.config.allow_source_roots:
            raise ValidationError(
                "未启用服务端 sourcePath 导入：启动时未配置 --allow-source-root；请改用 archiveBase64 上传",
                details={"reason": "source_path_disabled"},
            )
        if not isinstance(value, str) or not value.strip() or "\x00" in value:
            raise ValidationError("sourcePath 必须是非空字符串")
        raw = Path(value.strip()).expanduser()
        try:
            resolved = raw.resolve(strict=True)
        except (OSError, RuntimeError):
            raise ValidationError("sourcePath 必须指向存在的目录", details={"reason": "not_found"}) from None
        if not resolved.is_dir():
            raise ValidationError("sourcePath 必须指向目录", details={"reason": "not_directory"})
        for root in self.config.allow_source_roots:
            try:
                root_resolved = Path(root).expanduser().resolve(strict=True)
            except (OSError, RuntimeError):
                continue
            try:
                resolved.relative_to(root_resolved)
            except ValueError:
                continue
            return resolved
        raise ValidationError("sourcePath 不在允许的源码根目录白名单内", details={"reason": "outside_allowed_roots"})

    def inspect_source(self, pid: str, body: Any) -> dict[str, Any]:
        """Read-only first step of the CMake import wizard.

        Stages a private temporary copy of the archive/source directory, parses
        CMakeLists/CMakePresets statically and returns choices.  It executes
        no CMake code, persists no revision and writes no audit entry.

        @satisfies TW-LLR-044
        """

        data = require_object(body)
        self._ensure_project(pid)
        has_path = data.get("sourcePath") is not None
        has_archive = data.get("archiveBase64") is not None
        if has_path == has_archive:
            raise ValidationError("必须且只能提供 sourcePath 或 archiveBase64 之一")
        raw_preset = data.get("preset")
        preset_for_inspection: Optional[str] = None
        if raw_preset is not None:
            preset_for_inspection = clean_text(
                raw_preset, "preset", required=True, max_len=64, allow_newlines=False
            )
            assert preset_for_inspection is not None
            if not re.fullmatch(r"[A-Za-z0-9_.:-]+", preset_for_inspection):
                raise ValidationError("preset 只能包含字母、数字、下划线、点、冒号或连字符")
        token = secrets.token_hex(8)
        staging = self._tmp_dir / f"inspect-{token}"
        archive_temp = self._tmp_dir / f"inspect-input-{token}.bin"
        try:
            if has_path:
                source_resolved = self._resolve_allowed_source_path(data.get("sourcePath"))
                origin = "source_path"
                filename = source_resolved.name or "source"
                copy_source_tree(source_resolved, staging, limits=self.config.limits)
            else:
                raw_b64 = data.get("archiveBase64")
                if not isinstance(raw_b64, str):
                    raise ValidationError("archiveBase64 必须是 base64 字符串")
                archive_filename = clean_filename(data.get("archiveFilename"), "archiveFilename")
                require_archive_kind(archive_filename)
                try:
                    cleaned = "".join(raw_b64.split())
                    archive_bytes = base64.b64decode(cleaned, validate=True)
                except (binascii.Error, ValueError):
                    raise ValidationError("archiveBase64 不是合法的 base64 数据") from None
                if not archive_bytes:
                    raise ValidationError("归档内容为空")
                if len(archive_bytes) > self.config.limits.max_upload_bytes:
                    raise PlatformError(
                        f"归档大小超过上限（最多 {self.config.limits.max_upload_bytes} 字节）",
                        code="PAYLOAD_TOO_LARGE",
                        status=413,
                        details={"limit": self.config.limits.max_upload_bytes},
                    )
                atomic_write_bytes(archive_temp, archive_bytes)
                extract_archive(archive_temp, archive_filename, staging, limits=self.config.limits)
                origin = "archive"
                filename = archive_filename
            unwrapped = unwrap_single_top_directory(staging)
            try:
                info = inspect_project_tree(staging, preset=preset_for_inspection)
            except Exception as exc:
                code = getattr(exc, "code", None)
                message = getattr(exc, "message", None)
                if isinstance(code, str) and isinstance(message, str) and message:
                    details = dict(getattr(exc, "details", None) or {})
                    details.setdefault("upstreamCode", code)
                    raise ValidationError(message, details=details) from None
                raise
            inspection = {
                **info,
                "origin": origin,
                "filename": filename,
                "unwrappedTopDirectory": unwrapped,
            }
            return {"inspection": inspection}
        finally:
            remove_tree(staging)
            try:
                archive_temp.unlink(missing_ok=True)
            except OSError:
                pass

    def import_source(self, pid: str, body: Any) -> dict[str, Any]:
        """Validate and persist a source archive/sourcePath import and queue its scan.

        @satisfies TW-LLR-038
        @satisfies TW-LLR-042
        @satisfies TW-LLR-047
        @satisfies TW-LLR-050
        """

        data = require_object(body)
        actor = clean_actor(data.get("actor"))
        has_path = data.get("sourcePath") is not None
        has_archive = data.get("archiveBase64") is not None
        if has_path == has_archive:
            raise ValidationError("必须且只能提供 sourcePath 或 archiveBase64 之一")
        display_name_in = data.get("displayName")
        if display_name_in is not None:
            display_name_in = clean_text(display_name_in, "displayName", required=True, max_len=160, allow_newlines=False)
        raw_preset = data.get("preset")
        preset_for_scan: Optional[str] = None
        if raw_preset is not None:
            preset_for_scan = clean_text(raw_preset, "preset", required=True, max_len=64, allow_newlines=False)
            assert preset_for_scan is not None
            if not re.fullmatch(r"[A-Za-z0-9_.:-]+", preset_for_scan):
                raise ValidationError("preset 只能包含字母、数字、下划线、点、冒号或连字符")
        preset_stored = preset_for_scan or SOURCE_PRESET_NAME
        raw_config_name = data.get("configName")
        config_name: Optional[str] = None
        if raw_config_name is not None:
            config_name = clean_text(raw_config_name, "configName", required=True, max_len=128, allow_newlines=False)
            assert config_name is not None
        self._assert_project_writable(self._ensure_project(pid))
        now = utc_now()
        blobs_dir = self._blobs_dir
        archive_bytes: Optional[bytes] = None
        archive_sha: Optional[str] = None
        archive_filename: Optional[str] = None
        source_resolved: Optional[Path] = None
        if has_path:
            raw_path = data.get("sourcePath")
            source_resolved = self._resolve_allowed_source_path(raw_path)
            filename = source_resolved.name or "source"
            display_name = display_name_in or filename
        else:
            raw_b64 = data.get("archiveBase64")
            if not isinstance(raw_b64, str):
                raise ValidationError("archiveBase64 必须是 base64 字符串")
            archive_filename = clean_filename(data.get("archiveFilename"), "archiveFilename")
            require_archive_kind(archive_filename)
            try:
                cleaned = "".join(raw_b64.split())
                archive_bytes = base64.b64decode(cleaned, validate=True)
            except (binascii.Error, ValueError):
                raise ValidationError("archiveBase64 不是合法的 base64 数据") from None
            if not archive_bytes:
                raise ValidationError("归档内容为空")
            if len(archive_bytes) > self.config.limits.max_upload_bytes:
                raise PlatformError(
                    f"归档大小超过上限（最多 {self.config.limits.max_upload_bytes} 字节）",
                    code="PAYLOAD_TOO_LARGE",
                    status=413,
                    details={"limit": self.config.limits.max_upload_bytes},
                )
            archive_sha = sha256_bytes(archive_bytes)
            filename = archive_filename
            display_name = display_name_in or archive_filename
            blob = blobs_dir / f"{archive_sha}.bin"
            if not blob.exists():
                atomic_write_bytes(blob, archive_bytes)
        assert display_name is not None
        sid = new_id("src")
        snapshot_rel = f"projects/{pid}/source-revisions/{sid}/snapshot"
        with self.storage.transaction() as conn:
            if conn.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone() is None:
                raise NotFoundError("项目不存在")
            payload: dict[str, Any] = {"sourceRevisionId": sid}
            if has_path:
                origin = "source_path"
                assert source_resolved is not None
                raw_rel = None
                source_root_str: Optional[str] = str(source_resolved)
                sha = ""
                size_bytes = 0
                filled_filename = source_resolved.name or "source"
            else:
                origin = "archive"
                assert archive_sha is not None and archive_bytes is not None and archive_filename is not None
                raw_rel = f"blobs/archives/{archive_sha}.bin"
                source_root_str = None
                sha = archive_sha
                size_bytes = len(archive_bytes)
                filled_filename = archive_filename
            jid = self._new_job(conn, pid, "source_scan", payload, now)
            conn.execute(
                "INSERT INTO source_revisions (id, project_id, status, display_name, filename, sha256, size_bytes, preset, config_name, "
                "created_at, updated_at, error, snapshot_rel, source_root, origin, archive_sha256, raw_rel, job_id) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    sid, pid, "queued", display_name, filled_filename, sha, size_bytes, preset_stored, config_name,
                    now, now, None, snapshot_rel, source_root_str, origin, archive_sha if origin == "archive" else None,
                    raw_rel, jid,
                ),
            )
            conn.execute("UPDATE jobs SET result_id=? WHERE id=?", (sid, jid))
            detail: dict[str, Any] = {"sourceRevisionId": sid, "origin": origin, "filename": filled_filename}
            if origin == "archive":
                detail.update({"archiveSha256": archive_sha, "sizeBytes": size_bytes})
            else:
                detail.update({"sourceRoot": source_root_str})
            if preset_for_scan:
                detail["preset"] = preset_for_scan
            if config_name:
                detail["configName"] = config_name
            self._audit(conn, pid, "source_import_started", detail, actor, ts=now)
            self._touch_project(conn, pid, now)
            src_row = conn.execute("SELECT * FROM source_revisions WHERE id=?", (sid,)).fetchone()
            job_row = conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
        self._submit_job(jid)
        return {"sourceRevision": _public_source(src_row), "job": _public_job(job_row)}

    # -- requirement snapshots --------------------------------------------

    def import_requirement_snapshot(self, pid: str, body: Any) -> dict[str, Any]:
        """Validate and immutably store a requirement snapshot with no partial writes.

        @satisfies TW-LLR-007
        @satisfies TW-LLR-008
        @satisfies TW-LLR-009
        """

        data = require_object(body)
        actor = clean_actor(data.get("actor"))
        self._assert_project_writable(self._ensure_project(pid))
        label = clean_text(data.get("label"), "label", required=True, min_len=1, max_len=160, allow_newlines=False)
        assert label is not None
        baseline = clean_text(data.get("baseline"), "baseline", max_len=160, default=None, allow_newlines=False)
        raw_files = data.get("files")
        if not isinstance(raw_files, Mapping):
            raise ValidationError("files 必须是包含 top/high/low/links 中至少一个角色的对象")
        extra = sorted(set(str(k) for k in raw_files.keys()) - set(ROLES))
        if extra:
            raise ValidationError("files 只允许 top、high、low、links 四个角色", details={"unexpected": extra})
        if not raw_files:
            raise ValidationError("请至少提供一份需求 CSV（top/high/low/links 中任意几个）")
        files_bytes: dict[str, bytes] = {}
        file_infos: list[dict[str, Any]] = []
        for role in ROLES:
            entry = raw_files.get(role)
            if entry is None:
                continue
            if not isinstance(entry, Mapping):
                raise ValidationError(f"files.{role} 必须是包含 content 的对象")
            content = entry.get("content")
            if not isinstance(content, str):
                raise ValidationError(f"files.{role}.content 必须是 UTF-8 文本字符串")
            try:
                raw = content.encode("utf-8")
            except UnicodeEncodeError:
                raise ValidationError(f"files.{role}.content 无法编码为 UTF-8") from None
            filename = clean_filename(entry.get("filename"), f"files.{role}.filename", default=f"{role}.csv")
            files_bytes[role] = raw
            file_infos.append({"role": role, "filename": filename, "sha256": sha256_bytes(raw), "bytes": len(raw)})
        from .ingestion.simplified import normalize_requirement_inputs

        try:
            normalized = normalize_requirement_inputs(dict(files_bytes))
        except Exception as exc:
            code = getattr(exc, "code", None)
            message = getattr(exc, "message", None)
            if isinstance(code, str) and isinstance(message, str) and message:
                details = dict(getattr(exc, "details", None) or {})
                raise IngestionError(message, details=details, upstream_code=code) from None
            raise
        stored_files: dict[str, bytes] = normalized["files"]
        formats: dict[str, str] = normalized["formats"]
        for info in file_infos:
            role = info["role"]
            info["format"] = formats[role]
            info["storedSha256"] = sha256_bytes(stored_files[role])
            info["storedBytes"] = len(stored_files[role])
        # Synchronous validation through the ingestion layer; failures never write.
        try:
            result = self.pipeline.validate_requirements(dict(stored_files))
        except PlatformError:
            raise
        except Exception:
            logger.exception("validate_requirements crashed")
            raise InternalError("需求校验内部错误") from None
        if not isinstance(result, Mapping):
            raise InternalError("需求校验结果格式异常")
        try:
            counts = normalize_counts(result)
        except IngestionError:
            raise InternalError("需求校验结果格式异常") from None
        rid = new_id("req")
        final_rel = f"projects/{pid}/requirement-snapshots/{rid}"
        final_dir = self._abs(final_rel)
        staging = self._tmp_dir / f"req-{rid}-{secrets.token_hex(6)}"
        now = utc_now()
        published = False
        try:
            (staging / "files").mkdir(parents=True, exist_ok=False)
            for role in ROLES:
                (staging / "files" / f"{role}.csv").write_bytes(stored_files[role])
            atomic_write_json(staging / "validation.json", {
                "counts": counts,
                "result": result,
                "formats": formats,
                "providedRoles": normalized["providedRoles"],
                "omittedRoles": normalized["omittedRoles"],
            })
            final_dir.parent.mkdir(parents=True, exist_ok=True)
            os.replace(staging, final_dir)
            published = True
            with self.storage.transaction() as conn:
                if conn.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone() is None:
                    raise NotFoundError("项目不存在")
                conn.execute(
                    "INSERT INTO requirement_snapshots (id, project_id, label, baseline, status, created_at, updated_at, counts_json, files_json, artifacts_rel) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (rid, pid, label, baseline, "staged", now, now, json_dumps(counts), json_dumps(file_infos), final_rel),
                )
                self._audit(
                    conn, pid, "snapshot_imported",
                    {
                        "requirementSnapshotId": rid, "label": label, "counts": counts,
                        "providedRoles": normalized["providedRoles"],
                        "omittedRoles": normalized["omittedRoles"],
                        "formats": formats,
                    },
                    actor, ts=now,
                )
                self._touch_project(conn, pid, now)
                row = conn.execute("SELECT * FROM requirement_snapshots WHERE id=?", (rid,)).fetchone()
        except BaseException:
            if published and final_dir.exists():
                remove_tree(final_dir)
            raise
        finally:
            if staging.exists():
                remove_tree(staging)
        return {"requirementSnapshot": _public_requirement(row), "project": self.project_detail(pid)}

    def activate_requirement_snapshot(self, pid: str, rid: str, body: Any = None) -> dict[str, Any]:
        """Move a requirement snapshot through staged -> active <-> superseded.

        @satisfies TW-LLR-010
        """

        data = body if body is not None else {}
        data = require_object(data)
        actor = clean_actor(data.get("actor"))
        with self._project_lock(pid):
            now = utc_now()
            with self.storage.transaction() as conn:
                project = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
                if project is None:
                    raise NotFoundError("项目不存在")
                self._assert_project_writable(project)
                row = conn.execute("SELECT * FROM requirement_snapshots WHERE id=? AND project_id=?", (rid, pid)).fetchone()
                if row is None:
                    raise NotFoundError("需求快照不存在")
                if row["status"] == "failed":
                    raise ConflictError("已失败的需求快照不能激活")
                if row["status"] != "active":
                    previous = conn.execute(
                        "SELECT id FROM requirement_snapshots WHERE project_id=? AND status='active' AND id<>?", (pid, rid)
                    ).fetchone()
                    conn.execute(
                        "UPDATE requirement_snapshots SET status='superseded', updated_at=? WHERE project_id=? AND status='active' AND id<>?",
                        (now, pid, rid),
                    )
                    conn.execute(
                        "UPDATE requirement_snapshots SET status='active', updated_at=? WHERE id=?", (now, rid)
                    )
                    self._touch_project(conn, pid, now)
                    self._audit(
                        conn, pid, "snapshot_activated",
                        {"requirementSnapshotId": rid, "previousActiveSnapshotId": previous["id"] if previous else None},
                        actor, ts=now,
                    )
        return {"project": self.project_detail(pid)}

    # -- evidence builds ---------------------------------------------------

    def _load_linked_verification_run(self, pid: str, vid: str) -> tuple[Any, dict[str, Any]]:
        """Read and integrity-check the immutable normalized run for a build."""

        row = self.storage.query_one(
            "SELECT * FROM verification_reports WHERE id=? AND project_id=?", (vid, pid)
        )
        if row is None:
            raise NotFoundError("验证报告不存在", details={"verificationReportId": vid})
        path = self._abs(row["normalized_rel"])
        try:
            raw_normalized = path.read_bytes()
            normalized = json.loads(raw_normalized.decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            raise ConflictError(
                "验证报告制品缺失或损坏，无法用于构建证据",
                details={"verificationReportId": vid, "reason": "artifact_missing_or_corrupt"},
            ) from None
        if (
            not isinstance(normalized, dict)
            or normalized.get("schemaVersion") != "traceweave.verification-run/v1"
            or not isinstance(normalized.get("cases"), list)
            or normalized.get("reportSha256") != row["report_sha256"]
            or normalized.get("metadataSha256") != row["metadata_sha256"]
            or normalized.get("sourceDigest") != row["source_digest"]
            or (
                row["normalized_sha256"]
                and sha256_bytes(raw_normalized) != row["normalized_sha256"]
            )
        ):
            raise ConflictError(
                "验证报告制品与导入记录不一致，无法用于构建证据",
                details={"verificationReportId": vid, "reason": "integrity_mismatch"},
            )
        # The immutable junit.xml bytes must still hash to the recorded digest.
        try:
            junit_bytes = self._abs(row["junit_rel"]).read_bytes()
        except OSError:
            raise ConflictError(
                "验证报告制品缺失或损坏，无法用于构建证据",
                details={"verificationReportId": vid, "reason": "artifact_missing_or_corrupt"},
            ) from None
        if sha256_bytes(junit_bytes) != row["junit_sha256"]:
            raise ConflictError(
                "验证报告制品与导入记录不一致，无法用于构建证据",
                details={"verificationReportId": vid, "reason": "integrity_mismatch"},
            )
        return row, normalized

    def create_evidence_build(self, pid: str, body: Any) -> dict[str, Any]:
        """Select source/snapshot inputs and queue a new evidence build job.

        @satisfies TW-LLR-012
        """

        data = body if body is not None else {}
        data = require_object(data)
        actor = clean_actor(data.get("actor"))
        self._ensure_project(pid)
        generated_at_raw = data.get("generatedAt")
        generated_at: Optional[str] = None
        if generated_at_raw is not None:
            generated_at = clean_text(generated_at_raw, "generatedAt", required=True, max_len=64, allow_newlines=False)
        src_arg = data.get("sourceRevisionId")
        req_arg = data.get("requirementSnapshotId")
        verification_arg = data.get("verificationReportId")
        if src_arg is not None and (not isinstance(src_arg, str) or not src_arg.strip()):
            raise ValidationError("sourceRevisionId 必须是非空字符串")
        if req_arg is not None and (not isinstance(req_arg, str) or not req_arg.strip()):
            raise ValidationError("requirementSnapshotId 必须是非空字符串")
        if verification_arg is not None and (
            not isinstance(verification_arg, str) or not verification_arg.strip() or len(verification_arg.strip()) > 128
        ):
            raise ValidationError("verificationReportId 必须是非空字符串")
        verification_report_id: Optional[str] = verification_arg.strip() if isinstance(verification_arg, str) else None
        with self._project_lock(pid):
            now = utc_now()
            with self.storage.transaction() as conn:
                project = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
                if project is None:
                    raise NotFoundError("项目不存在")
                self._assert_project_writable(project)
                if src_arg is not None:
                    source = conn.execute("SELECT * FROM source_revisions WHERE id=? AND project_id=?", (src_arg.strip(), pid)).fetchone()
                    if source is None:
                        raise NotFoundError("源码版本不存在", details={"sourceRevisionId": src_arg})
                    if source["status"] != "ready":
                        raise ConflictError("所选源码版本尚未就绪，无法用于构建证据", details={"status": source["status"]})
                else:
                    source = conn.execute(
                        "SELECT * FROM source_revisions WHERE project_id=? AND status='ready' ORDER BY created_at DESC, rowid DESC LIMIT 1",
                        (pid,),
                    ).fetchone()
                    if source is None:
                        raise ConflictError("没有已就绪的源码版本，请先导入源码并等待扫描成功")
                if req_arg is not None:
                    snapshot = conn.execute(
                        "SELECT * FROM requirement_snapshots WHERE id=? AND project_id=?", (req_arg.strip(), pid)
                    ).fetchone()
                    if snapshot is None:
                        raise NotFoundError("需求快照不存在", details={"requirementSnapshotId": req_arg})
                    if snapshot["status"] == "failed":
                        raise ConflictError("所选需求快照已失败，无法用于构建证据")
                else:
                    snapshot = conn.execute(
                        "SELECT * FROM requirement_snapshots WHERE project_id=? AND status IN ('staged','active') "
                        "ORDER BY created_at DESC, rowid DESC LIMIT 1",
                        (pid,),
                    ).fetchone()
                    if snapshot is None:
                        raise ConflictError("没有可用的 staged/active 需求快照，请先导入需求快照")
                if verification_report_id is not None:
                    report_row = conn.execute(
                        "SELECT * FROM verification_reports WHERE id=? AND project_id=?",
                        (verification_report_id, pid),
                    ).fetchone()
                    if report_row is None:
                        raise NotFoundError(
                            "验证报告不存在", details={"verificationReportId": verification_report_id}
                        )
                    if report_row["source_revision_id"] and report_row["source_revision_id"] != source["id"]:
                        raise ConflictError(
                            "所选验证报告对应的源码版本与证据构建使用的源码版本不一致",
                            code="VERIFICATION_SOURCE_MISMATCH",
                            details={
                                "verificationReportId": verification_report_id,
                                "reportSourceRevisionId": report_row["source_revision_id"],
                                "sourceRevisionId": source["id"],
                            },
                        )
                    # Immutability/integrity check up front (and again in the job).
                    self._load_linked_verification_run(pid, verification_report_id)
                eid = new_id("ev")
                payload: dict[str, Any] = {"evidenceRevisionId": eid}
                if generated_at is not None:
                    payload["generatedAt"] = generated_at
                if verification_report_id is not None:
                    payload["verificationReportId"] = verification_report_id
                jid = self._new_job(conn, pid, "evidence_build", payload, now)
                conn.execute(
                    "INSERT INTO evidence_revisions (id, project_id, status, source_revision_id, requirement_snapshot_id, created_at, updated_at, job_id, verification_report_id) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (eid, pid, "queued", source["id"], snapshot["id"], now, now, jid, verification_report_id),
                )
                conn.execute("UPDATE jobs SET result_id=? WHERE id=?", (eid, jid))
                self._audit(
                    conn, pid, "evidence_build_started",
                    {
                        "evidenceRevisionId": eid,
                        "sourceRevisionId": source["id"],
                        "requirementSnapshotId": snapshot["id"],
                        **({"verificationReportId": verification_report_id} if verification_report_id else {}),
                    },
                    actor, ts=now,
                )
                self._touch_project(conn, pid, now)
                row = conn.execute(
                    "SELECT e.*, s.display_name AS source_label, r.label AS requirement_label FROM evidence_revisions e "
                    "JOIN source_revisions s ON s.id=e.source_revision_id JOIN requirement_snapshots r ON r.id=e.requirement_snapshot_id "
                    "WHERE e.id=?",
                    (eid,),
                ).fetchone()
                job_row = conn.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
                active_id = project["active_evidence_id"]
        self._submit_job(jid)
        return {"evidenceRevision": _public_evidence(row, active_id), "job": _public_job(job_row)}

    def _artifact_path(self, pid: str, eid: str, filename: str) -> Path:
        return self.data_dir / "projects" / pid / "evidence-revisions" / eid / filename

    def _read_json_object(self, path: Path, label: str, *, conflict: bool = False) -> dict[str, Any]:
        try:
            raw = path.read_bytes()
        except OSError:
            if conflict:
                raise ConflictError("证据制品缺失，无法使用", details={"artifact": label}) from None
            raise IngestionError("证据构建输出缺少 " + label) from None
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            if conflict:
                raise ConflictError("证据制品损坏（不是有效 JSON）", details={"artifact": label}) from None
            raise IngestionError("证据构建输出 " + label + " 不是有效的 JSON") from None
        if not isinstance(value, dict):
            if conflict:
                raise ConflictError("证据制品损坏（顶层不是对象）", details={"artifact": label}) from None
            raise IngestionError("证据构建输出 " + label + " 顶层不是 JSON 对象")
        return value

    def _validate_base_model(self, base: Mapping[str, Any]) -> None:
        missing = [
            key
            for key in ("schemaVersion", "project", "stats", "sources", "codeContents", "requirements", "codeLocations", "issues", "gaps", "orphans")
            if key not in base
        ]
        if missing:
            raise IngestionError("证据构建输出 trace-model.json 不符合 traceweave/v1：缺少 " + ", ".join(missing))
        if base.get("schemaVersion") != "traceweave/v1":
            raise IngestionError("证据构建输出 trace-model.json 的 schemaVersion 不是 traceweave/v1")
        for key in ("project", "stats", "codeContents"):
            if not isinstance(base.get(key), dict):
                raise IngestionError(f"证据构建输出 trace-model.json 的 {key} 不是对象")
        # The frozen engine emits ``sources`` as an object (doorsSnapshots /
        # codeFiles / markdownDocuments); older fixtures used an array.  Both
        # are accepted here; the studio's isTraceModel only requires it to be
        # truthy.
        if not isinstance(base.get("sources"), (dict, list)):
            raise IngestionError("证据构建输出 trace-model.json 的 sources 不是对象或数组")
        for key in ("requirements", "codeLocations", "issues", "gaps", "orphans"):
            if not isinstance(base.get(key), list):
                raise IngestionError(f"证据构建输出 trace-model.json 的 {key} 不是数组")
        stats = base.get("stats") or {}
        for key in ("requirements", "coveragePct"):
            if not isinstance(stats.get(key), (int, float)) or isinstance(stats.get(key), bool):
                raise IngestionError(f"证据构建输出 trace-model.json 的 stats.{key} 不是数字")

    def _validate_evidence_artifacts(self, artifact_dir: Path) -> tuple[dict[str, Any], dict[str, Any], Optional[dict[str, Any]]]:
        base = self._read_json_object(artifact_dir / "trace-model.json", "trace-model.json")
        self._validate_base_model(base)
        extended = self._read_json_object(artifact_dir / "trace-model.extended.json", "trace-model.extended.json")
        self._validate_base_model(extended)
        if not isinstance(extended.get("hierarchy"), dict):
            raise IngestionError("证据构建输出 trace-model.extended.json 缺少 hierarchy 对象")
        overlay_path = artifact_dir / "hierarchy-overlay.json"
        overlay: Optional[dict[str, Any]] = None
        if overlay_path.is_file():
            overlay = self._read_json_object(overlay_path, "hierarchy-overlay.json")
            if overlay != extended.get("hierarchy"):
                raise IngestionError("证据构建输出 trace-model.extended.json 的 hierarchy 与 hierarchy-overlay.json 不一致")
        return base, extended, overlay

    def _run_source_scan(self, job: Any, payload: Mapping[str, Any]) -> None:
        """Stage, safely extract/copy, scan and publish one source revision.

        @satisfies TW-LLR-041
        @satisfies TW-LLR-047
        @satisfies TW-LLR-048
        """

        pid = job["project_id"]
        sid = payload.get("sourceRevisionId")
        rev = self.storage.query_one("SELECT * FROM source_revisions WHERE id=? AND project_id=?", (sid, pid))
        if rev is None:
            raise InternalError("源码版本不存在")
        final_dir = self._abs(rev["snapshot_rel"])
        scan_path = self.data_dir / "projects" / pid / "source-revisions" / sid / "scan.json"
        staging = self._tmp_dir / f"src-{sid}-{secrets.token_hex(6)}"
        published = False
        unwrapped_root: Optional[str] = None
        try:
            staging.mkdir(parents=True, exist_ok=False)
            if rev["origin"] == "archive":
                raw = self._abs(rev["raw_rel"])
                if not raw.is_file():
                    raise InternalError("源码归档内容缺失")
                self._progress(job["id"], 25, "正在安全解压源码归档")
                extract_archive(raw, rev["filename"], staging, limits=self.config.limits)
            else:
                source_root = self._resolve_allowed_source_path(rev["source_root"])
                self._progress(job["id"], 25, "正在复制源码快照")
                copy_source_tree(source_root, staging, limits=self.config.limits)
            unwrapped_root = unwrap_single_top_directory(staging)
            if unwrapped_root is not None:
                self._progress(job["id"], 35, f"已自动去掉单层顶层目录 {unwrapped_root}，继续扫描源码")
            snapshot_digest = tree_digest(staging)
            snapshot_bytes = 0
            for base_dir, _dirs, names in os.walk(staging):
                for name in names:
                    try:
                        snapshot_bytes += os.stat(os.path.join(base_dir, name)).st_size
                    except OSError:
                        pass
            final_dir.parent.mkdir(parents=True, exist_ok=True)
            if final_dir.exists():
                raise InternalError("源码快照目录已存在，无法发布")
            os.replace(staging, final_dir)
            staging = None  # type: ignore[assignment]
            published = True
            self._progress(job["id"], 45, "正在执行 CMake 源码扫描")
            preset = rev["preset"]
            scan_preset = None if preset in (None, "", SOURCE_PRESET_NAME) else preset
            scan_config = rev["config_name"]
            scan_kwargs: dict[str, Any] = {"preset": scan_preset, "generated_at": None}
            if scan_config is not None:
                scan_kwargs["config_name"] = scan_config
            scan, info = self.pipeline.scan_source(final_dir, **scan_kwargs)
            if not isinstance(scan, Mapping):
                raise IngestionError("源码扫描未返回有效结果")
            scan = dict(scan)
            info = dict(info) if isinstance(info, Mapping) else {}
            summary, fields = normalize_source_scan(scan, info)
            try:
                scan_text = json_dumps(scan)
            except (TypeError, ValueError):
                raise IngestionError("源码扫描结果无法序列化为 JSON") from None
            atomic_write_bytes(scan_path, scan_text.encode("utf-8"))
            now = utc_now()
            with self.storage.transaction() as conn:
                if conn.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone() is None:
                    raise InternalError("项目不存在")
                cur = conn.execute(
                    "UPDATE source_revisions SET status='ready', build_type=?, generator=?, cmake_version=?, summary_json=?, error=NULL, "
                    "sha256=CASE WHEN origin='source_path' THEN ? ELSE sha256 END, "
                    "size_bytes=CASE WHEN origin='source_path' THEN ? ELSE size_bytes END, updated_at=? "
                    "WHERE id=? AND status='running'",
                    (fields["buildType"], fields["generator"], fields["cmakeVersion"], json_dumps(summary), snapshot_digest, snapshot_bytes, now, sid),
                )
                if cur.rowcount != 1:
                    raise InternalError("源码版本状态已变化，无法完成扫描")
                conn.execute(
                    "UPDATE jobs SET status='succeeded', progress=100, message=?, error=NULL, result_id=?, updated_at=?, finished_at=? "
                    "WHERE id=? AND status='running'",
                    ("源码扫描完成", sid, now, now, job["id"]),
                )
                self._touch_project(conn, pid, now)
                self._audit(
                    conn, pid, "source_scanned",
                    {
                        "sourceRevisionId": sid,
                        "targetsIncluded": summary["targetsIncluded"],
                        "targetsTotal": summary["targetsTotal"],
                        **({"preset": scan_preset} if scan_preset else {}),
                        **({"configName": scan_config} if scan_config else {}),
                        **({"unwrappedRoot": unwrapped_root} if unwrapped_root else {}),
                    },
                    "system", ts=now,
                )
            published = False  # committed; artifact now belongs to a ready revision
        except BaseException:
            if staging is not None:
                remove_tree(staging)
            if published:
                remove_tree(final_dir)
                try:
                    scan_path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise

    def _run_evidence_build(self, job: Any, payload: Mapping[str, Any]) -> None:
        """Run the ingestion build, validate its artifacts and publish a ready revision.

        @satisfies TW-LLR-013
        @satisfies TW-LLR-014
        """

        pid = job["project_id"]
        eid = payload.get("evidenceRevisionId")
        generated_at = payload.get("generatedAt")
        ev = self.storage.query_one("SELECT * FROM evidence_revisions WHERE id=? AND project_id=?", (eid, pid))
        if ev is None:
            raise InternalError("证据版本不存在")
        project = self.storage.query_one("SELECT * FROM projects WHERE id=?", (pid,))
        source = self.storage.query_one("SELECT * FROM source_revisions WHERE id=?", (ev["source_revision_id"],))
        req = self.storage.query_one("SELECT * FROM requirement_snapshots WHERE id=?", (ev["requirement_snapshot_id"],))
        if project is None or source is None or req is None:
            raise InternalError("构建证据所需的项目、源码或需求快照不存在")
        if source["status"] != "ready":
            raise ConflictError("源码版本尚未就绪，无法构建证据")
        snapshot_dir = self._abs(source["snapshot_rel"])
        scan_path = self.data_dir / "projects" / pid / "source-revisions" / source["id"] / "scan.json"
        if not snapshot_dir.is_dir() or not scan_path.is_file():
            raise InternalError("源码快照或扫描结果缺失")
        try:
            scan = json.loads(scan_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise InternalError("源码扫描结果无法读取") from None
        if not isinstance(scan, dict):
            raise InternalError("源码扫描结果格式异常")
        req_dir = self.data_dir / "projects" / pid / "requirement-snapshots" / req["id"] / "files"
        requirement_files: dict[str, Path] = {}
        for role in ROLES:
            path = req_dir / f"{role}.csv"
            if not path.is_file():
                raise InternalError(f"需求快照文件缺失：{role}")
            requirement_files[role] = path
        verification_report_id = payload.get("verificationReportId")
        verification_run: Optional[dict[str, Any]] = None
        if verification_report_id is not None:
            if not isinstance(verification_report_id, str) or not verification_report_id:
                raise InternalError("验证报告引用格式异常")
            if ev["verification_report_id"] not in (None, verification_report_id):
                raise InternalError("证据版本与验证报告引用不一致")
            report_row, verification_run = self._load_linked_verification_run(pid, verification_report_id)
            if report_row["source_revision_id"] and report_row["source_revision_id"] != source["id"]:
                raise ConflictError(
                    "所选验证报告对应的源码版本与证据构建使用的源码版本不一致",
                    code="VERIFICATION_SOURCE_MISMATCH",
                    details={"verificationReportId": verification_report_id},
                )
        final_dir = self.data_dir / "projects" / pid / "evidence-revisions" / eid
        artifact_rel = f"projects/{pid}/evidence-revisions/{eid}"
        staging = self._tmp_dir / f"evidence-{eid}-{secrets.token_hex(6)}"
        published = False
        try:
            staging.mkdir(parents=True, exist_ok=False)
            self._progress(job["id"], 35, "正在生成证据模型")
            build_kwargs: dict[str, Any] = {
                "source_dir": snapshot_dir,
                "scan": scan,
                "requirement_files": requirement_files,
                "out_dir": staging,
                "project_name": project["name"],
                "baseline": req["baseline"],
                "id_pattern": project["id_pattern"],
                "generated_at": generated_at,
            }
            if verification_run is not None:
                # Forward the immutable normalized run so the engine can emit
                # its single verification projection inside the model.
                build_kwargs["verification_run"] = verification_run
            raw_summary = self.pipeline.build_evidence_bundle(**build_kwargs)
            base, extended, overlay = self._validate_evidence_artifacts(staging)
            summary = normalize_evidence_summary(raw_summary, base)
            if "verification" not in summary and isinstance(extended.get("verification"), Mapping):
                verification_projection = summarize_model_verification(extended.get("verification"))
                if verification_projection is not None:
                    summary["verification"] = verification_projection
            if verification_run is not None:
                model_verification = extended.get("verification")
                if not isinstance(model_verification, Mapping):
                    raise IngestionError(
                        "验证投影缺失：构建管线未把已链接的验证报告并入证据模型",
                        details={"verificationReportId": verification_report_id},
                        upstream_code="VERIFICATION_PROJECTION_MISSING",
                    )
                model_run = model_verification.get("run")
                if (
                    not isinstance(model_run, Mapping)
                    or model_run.get("reportSha256") != verification_run.get("reportSha256")
                    or model_run.get("sourceDigest") != verification_run.get("sourceDigest")
                ):
                    raise IngestionError(
                        "验证投影与已链接的验证报告不一致",
                        details={"verificationReportId": verification_report_id},
                        upstream_code="VERIFICATION_PROJECTION_MISMATCH",
                    )
            atomic_write_json(
                staging / "build-info.json",
                {
                    "summary": summary,
                    "generatedAt": generated_at,
                    "baseline": req["baseline"],
                    "hasHierarchyOverlay": overlay is not None,
                    "ingestionWarnings": raw_summary.get("warnings", []) if isinstance(raw_summary, Mapping) else [],
                    **({"verificationReportId": verification_report_id} if verification_report_id else {}),
                },
            )
            final_dir.parent.mkdir(parents=True, exist_ok=True)
            if final_dir.exists():
                raise InternalError("证据制品目录已存在，无法发布")
            os.replace(staging, final_dir)
            staging = None  # type: ignore[assignment]
            published = True
            # Warm the read-only coverage index from the immutable artifact
            # before the job is reported as succeeded, so the first workbench
            # request after a build never races the background warm-up.
            self._prewarm_coverage_artifact(pid, eid, final_dir / "trace-model.extended.json")
            now = utc_now()
            with self.storage.transaction() as conn:
                if conn.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone() is None:
                    raise InternalError("项目不存在")
                cur = conn.execute(
                    "UPDATE evidence_revisions SET status='ready', summary_json=?, artifact_rel=?, error=NULL, updated_at=? "
                    "WHERE id=? AND status='building'",
                    (json_dumps(summary), artifact_rel, now, eid),
                )
                if cur.rowcount != 1:
                    raise InternalError("证据版本状态已变化，无法完成构建")
                conn.execute(
                    "UPDATE jobs SET status='succeeded', progress=100, message=?, error=NULL, result_id=?, updated_at=?, finished_at=? "
                    "WHERE id=? AND status='running'",
                    ("证据模型已就绪", eid, now, now, job["id"]),
                )
                self._touch_project(conn, pid, now)
                self._audit(
                    conn, pid, "evidence_ready",
                    {
                        "evidenceRevisionId": eid,
                        "sourceRevisionId": source["id"],
                        "requirementSnapshotId": req["id"],
                        "requirements": summary["requirements"],
                        "covered": summary["covered"],
                        "gaps": summary["gaps"],
                        "coveragePct": summary["coveragePct"],
                        **({"verificationReportId": verification_report_id} if verification_report_id else {}),
                        **(
                            {"verificationStatus": summary["verification"].get("overallStatus")}
                            if isinstance(summary.get("verification"), Mapping)
                            else {}
                        ),
                    },
                    "system", ts=now,
                )
            published = False  # committed; artifact now belongs to a ready revision
        except BaseException:
            if staging is not None:
                remove_tree(staging)
            if published and final_dir.exists():
                remove_tree(final_dir)
            raise

    # -- job execution -----------------------------------------------------

    def run_job(self, jid: str) -> None:
        """Drive one queued job through running to succeeded/failed with persisted state.

        @satisfies TW-LLR-049
        """

        job = self.storage.query_one("SELECT * FROM jobs WHERE id=?", (jid,))
        if job is None or job["status"] != "queued":
            return
        pid = job["project_id"]
        kind = job["kind"]
        with self._project_lock(pid):
            job = self.storage.query_one("SELECT * FROM jobs WHERE id=?", (jid,))
            if job is None or job["status"] != "queued":
                return
            payload = _json_loads(job["payload_json"], {})
            if not isinstance(payload, dict):
                payload = {}
            now = utc_now()
            running_message = "正在扫描源码" if kind == "source_scan" else "正在构建证据模型"
            with self.storage.transaction() as conn:
                cur = conn.execute(
                    "UPDATE jobs SET status='running', progress=5, message=?, started_at=?, updated_at=? WHERE id=? AND status='queued'",
                    (running_message, now, now, jid),
                )
                if cur.rowcount != 1:
                    return
                result_id = payload.get("sourceRevisionId") if kind == "source_scan" else payload.get("evidenceRevisionId")
                if kind == "source_scan":
                    conn.execute(
                        "UPDATE source_revisions SET status='running', updated_at=? WHERE id=? AND project_id=? AND status='queued'",
                        (now, result_id, pid),
                    )
                elif kind == "evidence_build":
                    conn.execute(
                        "UPDATE evidence_revisions SET status='building', updated_at=? WHERE id=? AND project_id=? AND status='queued'",
                        (now, result_id, pid),
                    )
                else:
                    raise InternalError("未知的作业类型")
            try:
                if kind == "source_scan":
                    self._run_source_scan(job, payload)
                elif kind == "evidence_build":
                    self._run_evidence_build(job, payload)
                    # Model artifacts are now immutable/ready.  Prepare the
                    # read-only coverage index off the user's first click.
                    self._warm_coverage_cache(pid, result_id)
                else:  # pragma: no cover - guarded above
                    raise InternalError("未知的作业类型")
            except PlatformError as exc:
                if isinstance(exc, IngestionError):
                    logger.warning("job %s ingestion error: %s", jid, format_ingestion_error_for_log(exc))
                elif not isinstance(exc, ConflictError):
                    logger.warning("job %s failed: %s", jid, exc.message)
                self._finalize_job_failure(jid, exc.message, "ingestion" if isinstance(exc, IngestionError) else "service")
            except Exception:
                logger.exception("unexpected failure in job %s", jid)
                self._finalize_job_failure(jid, "内部错误：作业执行失败（服务端已记录日志）", "internal")

    def _finalize_job_failure(self, jid: str, error_message: str, error_kind: str = "service") -> None:
        """Persist a failed job and its revision error without touching ready outputs.

        @satisfies TW-LLR-014
        @satisfies TW-LLR-049
        """

        message = (error_message or "作业执行失败").strip()
        if len(message) > 1000:
            message = message[:997] + "..."
        fresh = self.storage.query_one("SELECT * FROM jobs WHERE id=?", (jid,))
        if fresh is None or fresh["status"] in ("succeeded", "failed"):
            return
        pid = fresh["project_id"]
        with self._project_lock(pid):
            fresh = self.storage.query_one("SELECT * FROM jobs WHERE id=?", (jid,))
            if fresh is None or fresh["status"] in ("succeeded", "failed"):
                return
            payload = _json_loads(fresh["payload_json"], {}) or {}
            kind = fresh["kind"]
            now = utc_now()
            with self.storage.transaction() as conn:
                conn.execute(
                    "UPDATE jobs SET status='failed', message=?, error=?, result_id=COALESCE(result_id, ?), updated_at=?, finished_at=? "
                    "WHERE id=? AND status NOT IN ('succeeded','failed')",
                    ("作业失败", message, payload.get("sourceRevisionId") or payload.get("evidenceRevisionId"), now, now, jid),
                )
                if kind == "source_scan":
                    sid = payload.get("sourceRevisionId")
                    conn.execute(
                        "UPDATE source_revisions SET status='failed', error=?, updated_at=? WHERE id=? AND project_id=? AND status IN ('queued','running')",
                        (message, now, sid, pid),
                    )
                    action = "source_scan_failed"
                    detail = {"sourceRevisionId": sid, "jobId": jid, "errorKind": error_kind, "error": message[:300]}
                else:
                    eid = payload.get("evidenceRevisionId")
                    conn.execute(
                        "UPDATE evidence_revisions SET status='failed', error=?, updated_at=? WHERE id=? AND project_id=? AND status IN ('queued','building')",
                        (message, now, eid, pid),
                    )
                    action = "evidence_build_failed"
                    detail = {"evidenceRevisionId": eid, "jobId": jid, "errorKind": error_kind, "error": message[:300]}
                self._touch_project(conn, pid, now)
                self._audit(conn, pid, action, detail, "system", ts=now)

    def mark_job_crashed(self, jid: str) -> None:
        """Mark a non-terminal job failed after an unexpected worker/submit crash.

        @satisfies TW-LLR-049
        """

        row = self.storage.query_one("SELECT * FROM jobs WHERE id=?", (jid,))
        if row is None or row["status"] in ("succeeded", "failed"):
            return
        self._finalize_job_failure(jid, "内部错误：作业执行失败（服务端已记录日志）", "internal")

    # -- activation --------------------------------------------------------

    def _verify_ready_evidence_files(self, ev: Any) -> Path:
        """Reject activation unless both model artifacts are valid and self-consistent.

        @satisfies TW-LLR-015
        """

        rel = ev["artifact_rel"] or f"projects/{ev['project_id']}/evidence-revisions/{ev['id']}"
        artifact_dir = self._abs(rel)
        try:
            base = self._read_json_object(artifact_dir / "trace-model.json", "trace-model.json", conflict=True)
            self._validate_base_model(base)
            extended = self._read_json_object(artifact_dir / "trace-model.extended.json", "trace-model.extended.json", conflict=True)
            self._validate_base_model(extended)
            if not isinstance(extended.get("hierarchy"), dict):
                raise ConflictError("证据制品损坏，无法激活", details={"artifact": "trace-model.extended.json"})
        except ConflictError:
            raise
        except PlatformError:
            raise ConflictError("证据制品缺失或损坏，无法激活") from None
        except Exception:
            raise ConflictError("证据制品缺失或损坏，无法激活") from None
        return artifact_dir

    def activate_evidence(self, pid: str, eid: str, body: Any = None) -> dict[str, Any]:
        """Atomically activate a verified ready evidence revision and its snapshot.

        @satisfies TW-LLR-015
        """

        data = body if body is not None else {}
        data = require_object(data)
        actor = clean_actor(data.get("actor"))
        with self._project_lock(pid):
            now = utc_now()
            with self.storage.transaction() as conn:
                project = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
                if project is None:
                    raise NotFoundError("项目不存在")
                self._assert_project_writable(project)
                ev = conn.execute("SELECT * FROM evidence_revisions WHERE id=? AND project_id=?", (eid, pid)).fetchone()
                if ev is None:
                    raise NotFoundError("证据版本不存在")
                if ev["status"] != "ready":
                    raise ConflictError(
                        "仅状态为 ready 的证据版本可以激活", details={"status": ev["status"]}
                    )
                if project["active_evidence_id"] == eid:
                    pass  # idempotent no-op: already active
                else:
                    self._verify_ready_evidence_files(ev)
                    source = conn.execute("SELECT * FROM source_revisions WHERE id=?", (ev["source_revision_id"],)).fetchone()
                    req = conn.execute("SELECT * FROM requirement_snapshots WHERE id=?", (ev["requirement_snapshot_id"],)).fetchone()
                    if source is None or source["status"] != "ready" or req is None:
                        raise ConflictError("证据版本引用的源码或需求快照已不可用，无法激活")
                    previous = project["active_evidence_id"]
                    conn.execute(
                        "UPDATE requirement_snapshots SET status='superseded', updated_at=? WHERE project_id=? AND id<>? AND status<>'failed'",
                        (now, pid, req["id"]),
                    )
                    conn.execute(
                        "UPDATE requirement_snapshots SET status='active', updated_at=? WHERE id=? AND project_id=?",
                        (now, req["id"], pid),
                    )
                    conn.execute(
                        "UPDATE projects SET active_evidence_id=?, active_activated_at=?, active_actor=?, updated_at=? WHERE id=?",
                        (eid, now, actor, now, pid),
                    )
                    self._audit(
                        conn, pid, "evidence_activated",
                        {
                            "evidenceRevisionId": eid,
                            "sourceRevisionId": ev["source_revision_id"],
                            "requirementSnapshotId": ev["requirement_snapshot_id"],
                            "previousEvidenceRevisionId": previous,
                        },
                        actor, ts=now,
                    )
        return {"project": self.project_detail(pid)}

    # -- models / studio ---------------------------------------------------

    def get_evidence_model(self, pid: str, eid: str, kind: str = "extended") -> tuple[bytes, str]:
        """Read one immutable model artifact (base/extended/hierarchy) without mutation.

        @satisfies TW-LLR-016
        """

        mapping = {"base": ("trace-model.json", "base"), "extended": ("trace-model.extended.json", "extended"), "hierarchy": ("hierarchy-overlay.json", "hierarchy")}
        if kind not in mapping:
            raise ValidationError("kind 只支持 base、extended、hierarchy")
        filename_in, label = mapping[kind]
        self._ensure_project(pid)
        ev = self.storage.query_one("SELECT * FROM evidence_revisions WHERE id=? AND project_id=?", (eid, pid))
        if ev is None:
            raise NotFoundError("证据版本不存在")
        if ev["status"] != "ready":
            raise ConflictError("证据版本尚未就绪，无法读取模型", details={"status": ev["status"]})
        path = self._artifact_path(pid, eid, filename_in)
        try:
            data = path.read_bytes()
        except OSError:
            raise NotFoundError("模型文件不存在", details={"kind": kind}) from None
        return data, f"traceweave-{eid}-{label}.json"

    # -- baseline diff (read-only) -----------------------------------------

    def diff_evidence(self, pid: str, from_id: str, to_id: str) -> dict[str, Any]:
        """Deterministically compare two ready evidence revisions of one project.

        Read-only: reads ``trace-model.extended.json`` from both immutable
        revisions, calls :func:`derive_baseline_diff` and never changes the
        active pointer, snapshots or audit log.  Unknown or cross-project
        revisions are 404; non-ready revisions and missing/corrupt/invalid
        models are 409 with a stable error code.

        @satisfies TW-LLR-017
        """

        self._ensure_project(pid)
        models: list[dict[str, Any]] = []
        for side, eid in (("from", from_id), ("to", to_id)):
            ev = self.storage.query_one(
                "SELECT id, status FROM evidence_revisions WHERE id=? AND project_id=?", (eid, pid)
            )
            if ev is None:
                raise NotFoundError("证据版本不存在", details={"evidenceRevisionId": eid, "side": side})
            if ev["status"] != "ready":
                raise ConflictError(
                    "证据版本尚未就绪，无法比较差异",
                    details={"evidenceRevisionId": eid, "side": side, "status": ev["status"]},
                )
            path = self._artifact_path(pid, eid, "trace-model.extended.json")
            try:
                model = self._read_json_object(path, "trace-model.extended.json", conflict=True)
            except ConflictError:
                raise ConflictError(
                    "证据制品缺失或损坏，无法比较差异",
                    details={"evidenceRevisionId": eid, "side": side, "artifact": "trace-model.extended.json"},
                ) from None
            models.append(model)
        try:
            return derive_baseline_diff(models[0], models[1])
        except DiffError as exc:
            raise ConflictError(
                "证据模型无法比较差异",
                details={"reason": exc.code, "path": exc.path},
            ) from None

    # -- coverage & gap workbench (R4, read-only) ---------------------------

    @staticmethod
    def _raise_coverage_error(exc: CoverageError, *, options: bool = False) -> None:
        if exc.code in ("INVALID_VIEW", "INVALID_QUERY", "INVALID_LEVEL", "INVALID_LIMIT", "INVALID_OFFSET"):
            raise ValidationError(
                exc.message, details={"reason": exc.code, "parameter": exc.path}
            ) from None
        raise ConflictError(
            "证据模型无法生成覆盖工作台", details={"reason": exc.code, "path": exc.path}
        ) from None

    def _prepared_coverage(self, pid: str, eid: str) -> dict[str, Any]:
        """Return the bounded in-memory coverage index for one immutable artifact.

        @satisfies TW-LLR-125
        @satisfies TW-LLR-126
        """

        self._ensure_project(pid)
        ev = self.storage.query_one(
            "SELECT id, status FROM evidence_revisions WHERE id=? AND project_id=?", (eid, pid)
        )
        if ev is None:
            raise NotFoundError("证据版本不存在", details={"evidenceRevisionId": eid})
        if ev["status"] != "ready":
            raise ConflictError(
                "证据版本尚未就绪，无法生成覆盖工作台",
                details={"evidenceRevisionId": eid, "status": ev["status"]},
            )
        path = self._artifact_path(pid, eid, "trace-model.extended.json")
        try:
            stat = path.stat()
        except OSError:
            raise ConflictError(
                "证据制品缺失或损坏，无法生成覆盖工作台",
                details={"evidenceRevisionId": eid, "artifact": "trace-model.extended.json"},
            ) from None
        key = (pid, eid, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        with self._coverage_guard:
            cached = self._coverage_cache.get(key)
            if cached is not None:
                self._coverage_cache.move_to_end(key)
                return cached
        try:
            model = self._read_json_object(path, "trace-model.extended.json", conflict=True)
        except ConflictError:
            raise ConflictError(
                "证据制品缺失或损坏，无法生成覆盖工作台",
                details={"evidenceRevisionId": eid, "artifact": "trace-model.extended.json"},
            ) from None
        try:
            prepared = prepare_coverage_workbench(model)
        except CoverageError as exc:
            self._raise_coverage_error(exc)
        with self._coverage_guard:
            # Double-check: a concurrent request may have prepared the same key.
            existing = self._coverage_cache.get(key)
            if existing is not None:
                self._coverage_cache.move_to_end(key)
                return existing
            self._coverage_cache[key] = prepared
            while len(self._coverage_cache) > self._coverage_cache_max:
                self._coverage_cache.popitem(last=False)
        return prepared

    def _warm_coverage_cache(self, pid: str, eid: str) -> None:
        """Best-effort warm after a real evidence build; never changes job outcome.

        @satisfies TW-LLR-125
        @satisfies TW-LLR-126
        """

        try:
            self._prepared_coverage(pid, eid)
        except Exception as exc:  # noqa: BLE001 - cache warm is an optimization only
            logger.debug("coverage cache warm skipped for %s/%s: %s", pid, eid, type(exc).__name__)

    def _prewarm_coverage_artifact(self, pid: str, eid: str, path: Path) -> None:
        """Prepare the read-only coverage index for a just-published artifact.

        Best-effort only: invalid/unusual models simply skip the warm-up and
        the regular request path reports the appropriate error later.

        @satisfies TW-LLR-125
        @satisfies TW-LLR-126
        """

        try:
            stat = path.stat()
        except OSError:
            return
        key = (pid, eid, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        with self._coverage_guard:
            if key in self._coverage_cache:
                self._coverage_cache.move_to_end(key)
                return
        try:
            model = self._read_json_object(path, "trace-model.extended.json", conflict=True)
            prepared = prepare_coverage_workbench(model)
        except Exception:  # noqa: BLE001 - warm-up is an optimization only
            return
        with self._coverage_guard:
            if key not in self._coverage_cache:
                self._coverage_cache[key] = prepared
                while len(self._coverage_cache) > self._coverage_cache_max:
                    self._coverage_cache.popitem(last=False)

    def _warm_existing_coverage_cache(self) -> None:
        """Warm the active evidence of the most recently used projects at startup.

        @satisfies TW-LLR-125
        @satisfies TW-LLR-126
        """

        try:
            rows = self.storage.query_all(
                "SELECT p.id AS pid, p.active_evidence_id AS eid FROM projects p "
                "JOIN evidence_revisions e ON e.id=p.active_evidence_id AND e.project_id=p.id "
                "WHERE e.status='ready' ORDER BY p.updated_at DESC LIMIT ?",
                (self._coverage_cache_max,),
            )
        except Exception as exc:  # noqa: BLE001 - storage may be closing
            logger.debug("startup coverage cache warm skipped: %s", type(exc).__name__)
            return
        for row in rows:
            if self._closed:
                return
            self._warm_coverage_cache(row["pid"], row["eid"])

    def coverage_workbench(
        self,
        pid: str,
        eid: str,
        *,
        view: str = "all",
        query: str = "",
        level: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Derive the read-only coverage/gap workbench for one ready revision.

        Mirrors :meth:`diff_evidence`: only the immutable
        ``trace-model.extended.json`` artifact is read.  The active pointer,
        snapshots, jobs and audit log are never touched.  Cross-project or
        unknown revisions are 404; non-ready revisions and missing/corrupt
        models are 409 with a stable error code; invalid filter options are
        400.  No single quality/compliance score is produced.
        """

        # Preserve API precedence: project/revision readiness errors win over
        # filter validation, without reading a large model on invalid options.
        self._ensure_project(pid)
        ev = self.storage.query_one(
            "SELECT id, status FROM evidence_revisions WHERE id=? AND project_id=?", (eid, pid)
        )
        if ev is None:
            raise NotFoundError("证据版本不存在", details={"evidenceRevisionId": eid})
        if ev["status"] != "ready":
            raise ConflictError(
                "证据版本尚未就绪，无法生成覆盖工作台",
                details={"evidenceRevisionId": eid, "status": ev["status"]},
            )
        # Validate query options before reading/parsing any part of a large model.
        try:
            from .coverage import _validate_options

            _validate_options(view, query, level, limit, offset)
        except CoverageError as exc:
            self._raise_coverage_error(exc, options=True)
        prepared = self._prepared_coverage(pid, eid)
        try:
            return query_coverage_workbench(
                prepared, view=view, query=query, level=level, limit=limit, offset=offset
            )
        except CoverageError as exc:
            self._raise_coverage_error(exc, options=True)

    # -- deterministic review quality package (R6, read-only) ---------------

    def _review_package_evidence_view(self, pid: str, ev_row: Any, active_id: Optional[str]) -> dict[str, Any]:
        """Public evidence shape plus whitelisted source/snapshot scope metadata."""

        joined = self.storage.query_one(
            "SELECT e.*, s.display_name AS source_label, r.label AS requirement_label FROM evidence_revisions e "
            "JOIN source_revisions s ON s.id=e.source_revision_id JOIN requirement_snapshots r ON r.id=e.requirement_snapshot_id "
            "WHERE e.id=? AND e.project_id=?",
            (ev_row["id"], pid),
        )
        if joined is None:  # pragma: no cover - the row was just read under the same project
            raise NotFoundError("证据版本不存在")
        view = _public_evidence(joined, active_id)
        source = self.storage.query_one(
            "SELECT * FROM source_revisions WHERE id=? AND project_id=?", (ev_row["source_revision_id"], pid)
        )
        if source is not None:
            public_source = _public_source(source)
            view["sourceMetadata"] = {
                key: public_source.get(key)
                for key in (
                    "id",
                    "displayName",
                    "filename",
                    "sha256",
                    "sizeBytes",
                    "preset",
                    "buildType",
                    "generator",
                    "cmakeVersion",
                    "summary",
                )
            }
        snapshot = self.storage.query_one(
            "SELECT * FROM requirement_snapshots WHERE id=? AND project_id=?", (ev_row["requirement_snapshot_id"], pid)
        )
        if snapshot is not None:
            public_snapshot = _public_requirement(snapshot)
            view["requirementSnapshot"] = {
                key: public_snapshot.get(key) for key in ("id", "label", "baseline", "status", "counts", "files")
            }
        return view

    def review_package(self, pid: str, eid: str, compare_to: Optional[str] = None) -> tuple[bytes, str]:
        """Generate an on-demand, deterministic, read-only review quality package.

        Only a ``ready`` evidence revision owned by the project is allowed.
        ``compare_to`` optionally names another ready revision of the same
        project (the old/baseline side of ``baseline-diff.json``).  No writes
        occur: the active pointer, audit log, snapshots and artifact bytes are
        untouched and no package is cached or persisted.
        """

        project = self._ensure_project(pid)
        active_id = project["active_evidence_id"]
        ev = self.storage.query_one(
            "SELECT * FROM evidence_revisions WHERE id=? AND project_id=?", (eid, pid)
        )
        if ev is None:
            raise NotFoundError("证据版本不存在", details={"evidenceRevisionId": eid})
        if ev["status"] != "ready":
            raise ConflictError(
                "证据版本尚未就绪，无法生成审阅质量包",
                details={"status": ev["status"], "evidenceRevisionId": eid},
            )
        artifact_rel = ev["artifact_rel"] or f"projects/{pid}/evidence-revisions/{eid}"
        evidence_dir = self._abs(artifact_rel)
        evidence_view = self._review_package_evidence_view(pid, ev, active_id)
        compare_payload: Optional[dict[str, Any]] = None
        if compare_to is not None:
            old = self.storage.query_one(
                "SELECT * FROM evidence_revisions WHERE id=? AND project_id=?", (compare_to, pid)
            )
            if old is None:
                raise NotFoundError(
                    "对比基线证据版本不存在", details={"evidenceRevisionId": compare_to, "side": "compareTo"}
                )
            if old["status"] != "ready":
                raise ConflictError(
                    "对比基线证据版本尚未就绪，无法生成审阅质量包",
                    details={"evidenceRevisionId": compare_to, "side": "compareTo", "status": old["status"]},
                )
            old_rel = old["artifact_rel"] or f"projects/{pid}/evidence-revisions/{compare_to}"
            compare_payload = {
                "evidence": self._review_package_evidence_view(pid, old, active_id),
                "evidence_dir": self._abs(old_rel),
            }
        audit_rows = self.storage.query_all(
            "SELECT * FROM audit_log WHERE project_id=? ORDER BY seq DESC LIMIT 200", (pid,)
        )
        audit_events = [_public_audit(row) for row in audit_rows]
        try:
            data, _manifest = build_review_package(
                project=_public_project(project),
                evidence=evidence_view,
                evidence_dir=evidence_dir,
                audit_events=audit_events,
                compare_to=compare_payload,
            )
        except DiffError as exc:
            raise ConflictError(
                "证据模型无法比较差异，无法生成审阅质量包",
                details={"reason": exc.code, "path": exc.path},
            ) from None
        except ReviewPackageError as exc:
            details: dict[str, Any] = {"reason": exc.code}
            if exc.artifact:
                details["artifact"] = exc.artifact
            raise ConflictError("证据制品缺失或损坏，无法生成审阅质量包", details=details) from None
        return data, review_package_filename(project["name"], eid)

    def studio_model(self, pid: str, filename: str) -> bytes:
        kind_map = {
            "trace-model.json": "base",
            "trace-model.extended.json": "extended",
            "hierarchy-model.json": "hierarchy",
            "hierarchy-demo.json": "hierarchy",
        }
        if filename not in kind_map:
            raise NotFoundError("模型文件不存在")
        project = self._ensure_project(pid)
        active = project["active_evidence_id"]
        if not active:
            raise NotFoundError(
                "该项目尚未激活证据版本；请先在项目中心导入源码与需求并激活证据",
                code="NO_ACTIVE_EVIDENCE",
                details={"projectId": pid},
            )
        ev = self.storage.query_one("SELECT id FROM evidence_revisions WHERE id=? AND project_id=?", (active, pid))
        if ev is None:
            raise NotFoundError("该项目尚未激活证据版本", code="NO_ACTIVE_EVIDENCE", details={"projectId": pid})
        try:
            data, _name = self.get_evidence_model(pid, active, kind_map[filename])
        except ConflictError:
            raise NotFoundError("该项目尚无已就绪的激活证据版本", code="NO_ACTIVE_EVIDENCE") from None
        except NotFoundError:
            raise
        return data
