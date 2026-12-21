"""SYNTHETIC export-agent simulator (demo/tests only; NOT a DOORS client).

This module implements the exchange file protocol on the export-station side
using a checked-in synthetic source tree.  It never launches ``doors.exe``,
never reads a DOORS database and makes no claim about DXL behaviour.  The real
Windows reference template lives in ``doors_sync/windows/`` and is unverified.
"""

from __future__ import annotations

import datetime as _dt
import os
import secrets
import shutil
import time
from pathlib import Path
from typing import Any

from .config import default_config
from .constants import (
    DEMO_SOURCE_SCHEMA,
    MANIFEST_SCHEMA,
    PENDING_SCHEMA,
    PROGRESS_SCHEMA,
    RESULT_SCHEMA,
    RESULT_SCHEMA_AGENT_STATE,
    SIMULATOR_AGENT_NAME,
)
from .csv_contract import validate_csv_bytes
from .exchange import Exchange
from .util import (
    ManifestError,
    SyncError,
    file_lock,
    format_utc,
    is_plain_int,
    is_safe_id,
    now_utc,
    pretty_json_bytes,
    sha256_hex,
    strict_json_loads,
    write_json_atomic,
)

DEFAULT_SOURCE_INDEX = Path(__file__).resolve().parent.parent / "demo" / "doors-source" / "source-index.json"
FAULTS = ("none", "timeout", "export-failed")


def _load_source_index(source: Path) -> dict:
    try:
        raw = (Path(source) / "source-index.json").read_bytes() if Path(source).is_dir() else Path(source).read_bytes()
        base = Path(source) if Path(source).is_dir() else Path(source).parent
    except OSError as exc:
        raise SyncError("SOURCE_MISSING", f"cannot read synthetic demo source index: {exc}") from exc
    try:
        doc = strict_json_loads(raw, max_bytes=1024 * 1024)
    except ManifestError as exc:
        raise SyncError("SOURCE_INVALID", f"demo source index is not valid JSON: {exc}") from exc
    if not isinstance(doc, dict) or doc.get("source_schema") != DEMO_SOURCE_SCHEMA:
        raise SyncError("SOURCE_INVALID", f"demo source index must have source_schema={DEMO_SOURCE_SCHEMA}")
    doc["_base_dir"] = str(base)
    return doc


def _snapshot_id_for_request(request_id: str) -> str:
    candidate = "snap-" + (request_id[4:] if request_id.startswith("req-") else request_id)
    if len(candidate) <= 96 and is_safe_id(candidate):
        return candidate
    return "snap-" + sha256_hex(request_id.encode("utf-8"))[:32]


def _read_processed(exchange: Exchange, agent_id: str) -> dict:
    path = exchange.agent_dir / "processed.json"
    if not path.exists():
        return {"agent_state_schema": RESULT_SCHEMA_AGENT_STATE, "agent_id": agent_id, "processed": {}}
    try:
        doc = strict_json_loads(path.read_bytes(), max_bytes=4 * 1024 * 1024)
    except (OSError, ManifestError):
        doc = None
    if not isinstance(doc, dict) or doc.get("agent_state_schema") != RESULT_SCHEMA_AGENT_STATE or not isinstance(doc.get("processed"), dict):
        # Corrupt local state is not silently reset: that could re-export a
        # request with a colliding snapshot id.  Fail visibly instead.
        raise SyncError("AGENT_STATE_CORRUPT", f"simulator local state {path} is corrupt; inspect it before retrying")
    return doc


def _write_outbox(exchange: Exchange, subdir: Path, request_id: str, obj: dict) -> None:
    write_json_atomic(subdir / f"{request_id}.json", obj)


def _failure_result(request_id: str, status: str, code: str, message: str, agent_id: str, now_iso: str, failed_role: str | None = None) -> dict:
    out = {
        "result_schema": RESULT_SCHEMA,
        "request_id": request_id,
        "status": "timeout" if status == "timeout" else "failed",
        "code": code,
        "message": message,
        "agent_id": agent_id,
        "finished_at_utc": now_iso,
    }
    if failed_role:
        out["failed_role"] = failed_role
    return out


def _resolve_baseline(source: dict, request: dict) -> tuple[str, str, dict]:
    """Return (resolved_label, export_mode, baseline_object). Raises ValueError(reason)."""
    req_base = request.get("baseline") or {}
    mode = req_base.get("mode")
    baselines = source.get("baselines", {})
    if mode == "working-preview":
        label = "CURRENT"
        entry = baselines.get(label)
        if not isinstance(entry, dict):
            raise ValueError("BASELINE_NOT_AVAILABLE: synthetic source has no CURRENT working view")
        return label, "working-preview", {"kind": "working-preview", "requested": "CURRENT", "resolved": "CURRENT", "approved": False, "generation": None}
    if mode == "pinned-baseline":
        label = req_base.get("label")
        entry = baselines.get(label) if isinstance(label, str) else None
        if not isinstance(entry, dict) or entry.get("approved") is not True:
            raise ValueError(f"BASELINE_NOT_AVAILABLE: baseline {label!r} is not an approved baseline on the export agent")
        requested = label
    elif mode == "latest-approved":
        approved = [(entry.get("generation", -1), label) for label, entry in baselines.items() if isinstance(entry, dict) and entry.get("approved") is True]
        if not approved:
            raise ValueError("BASELINE_NOT_AVAILABLE: no approved baseline is configured on the export agent")
        approved.sort()
        _, label = approved[-1]
        entry = baselines[label]
        requested = "latest-approved"
    else:
        raise ValueError(f"INVALID_REQUEST: unsupported baseline mode {mode!r}")
    generation = entry.get("generation")
    if not is_plain_int(generation) or generation < 0:
        raise ValueError(f"BASELINE_NOT_AVAILABLE: approved baseline {label!r} has no valid generation on the export agent")
    return label, "baseline", {"kind": "approved-baseline", "requested": requested, "resolved": label, "approved": True, "generation": generation}


def _export_from_source(source: dict, request: dict, *, now_iso: str, agent_id: str) -> tuple[dict, dict[str, bytes]]:
    """Render a synthetic manifest + artifact bytes.  Raises ValueError(code: message)."""
    try:
        label, export_mode, baseline_obj = _resolve_baseline(source, request)
    except ValueError as exc:
        raise
    base_dir = Path(source["_base_dir"])
    baselines = source["baselines"]
    entry = baselines[label]
    rel_dir = entry.get("dir")
    if not isinstance(rel_dir, str) or not rel_dir or ".." in Path(rel_dir).parts or Path(rel_dir).is_absolute():
        raise ValueError(f"BASELINE_NOT_AVAILABLE: synthetic baseline {label!r} has an invalid dir")
    roles_cfg = source.get("roles", {})
    files: dict[str, bytes] = {}
    modules: list[dict] = []
    scripts: list[dict] = []
    seen_scripts: set[str] = set()
    request_id = request["request_id"]
    for role in request.get("levels", []):
        cfg = roles_cfg.get(role)
        if not isinstance(cfg, dict):
            raise ValueError(f"EXPORT_FAILED: role {role} is not configured on the export agent")
        filename = cfg.get("artifact")
        schema = cfg.get("schema")
        module_path = cfg.get("module_path")
        if not isinstance(filename, str) or not filename or "/" in filename or "\\" in filename or not isinstance(module_path, str) or not module_path.startswith("/"):
            raise ValueError(f"EXPORT_FAILED: role {role} has invalid agent-side configuration")
        src_path = base_dir / rel_dir / filename
        try:
            data = src_path.read_bytes()
        except OSError:
            raise ValueError(f"EXPORT_FAILED: simulated DOORS export did not produce final file for role {role}") from None
        report = validate_csv_bytes(str(schema), data)
        if report is None or not report.valid:
            first = report.errors[0] if report is not None and report.errors else "unknown schema"
            raise ValueError(f"EXPORT_FAILED: CSV contract check failed for role {role}: {first.split(':', 1)[0]}")
        if report.row_count > int(source.get("max_rows_per_artifact", 200000)):
            raise ValueError(f"EXPORT_FAILED: role {role} row count exceeds agent-side limit")
        if schema == "doors-csv-v1":
            for row in report.rows:
                if len(row) != 9:
                    continue
                if row[3] != module_path or row[4] != label:
                    raise ValueError(f"EXPORT_FAILED: role {role} rows do not match configured module path/resolved baseline")
        artifact = {
            "filename": filename,
            "path": f"artifacts/{filename}",
            "schema": schema,
            "bytes": len(data),
            "sha256": sha256_hex(data),
            "data_rows": report.row_count,
        }
        for skip_key in ("skipped_without_id", "skipped_missing_endpoint_id", "skipped_unresolved_target"):
            if is_plain_int(cfg.get(skip_key)) and cfg[skip_key] >= 0:
                artifact[skip_key] = cfg[skip_key]
        files[artifact["path"]] = data
        modules.append({"role": role, "module_path": module_path, "module_version": label, "artifacts": [artifact]})
        script_name, script_sha = cfg.get("script_name"), cfg.get("script_sha256")
        if isinstance(script_name, str) and isinstance(script_sha, str) and role not in seen_scripts:
            script_entry = {"role": role, "name": script_name, "sha256": script_sha}
            if isinstance(cfg.get("script_version"), str) and cfg["script_version"]:
                script_entry["version"] = cfg["script_version"]
            scripts.append(script_entry)
            seen_scripts.add(role)
    snapshot_id = _snapshot_id_for_request(request_id)
    manifest = {
        "manifest_schema": MANIFEST_SCHEMA,
        "snapshot_id": snapshot_id,
        "request_id": request_id,
        "captured_at_utc": now_iso,
        "export_mode": export_mode,
        "baseline": baseline_obj,
        "source_system_id": source["source_system_id"],
        "source": {
            "product": source["product"],
            "export_host": source["export_host"],
            "agent_name": source["agent_name"],
            "agent_id": agent_id,
        },
        "agent_version": source["agent_version"],
        "client_version": source["client_version"],
        "scripts": scripts,
        "modules": modules,
    }
    return manifest, files


def _publish_bundle(exchange: Exchange, manifest: dict, files: dict[str, bytes]) -> str:
    """Stage in hidden dir, write artifacts then manifest last, rename dir."""
    snapshot_id = manifest["snapshot_id"]
    staging_root = exchange.inbox / ".staging"
    staging_root.mkdir(parents=True, exist_ok=True)
    temp = staging_root / f"{snapshot_id}.{secrets.token_hex(4)}.partial"
    manifest_bytes = pretty_json_bytes(manifest)
    try:
        temp.mkdir(parents=False, exist_ok=False)
        (temp / "artifacts").mkdir()
        for relpath in sorted(files):
            destination = temp / relpath
            if not relpath.startswith("artifacts/") or ".." in Path(relpath).parts:
                raise SyncError("UNSAFE_PATH", "simulator refused an unsafe artifact path")
            with open(destination, "xb") as handle:
                handle.write(files[relpath])
                handle.flush()
                os.fsync(handle.fileno())
        # Manifest is written LAST inside the hidden staging directory.
        with open(temp / "manifest.json", "xb") as handle:
            handle.write(manifest_bytes)
            handle.flush()
            os.fsync(handle.fileno())
        target = exchange.inbox / snapshot_id
        if os.path.lexists(target):
            # Idempotent retry after a crash: same bytes may already be published.
            try:
                existing = (target / "manifest.json").read_bytes()
            except OSError:
                existing = b""
            if existing != manifest_bytes or os.path.islink(target) or not target.is_dir():
                raise SyncError("SNAPSHOT_ID_COLLISION", f"inbox already contains {snapshot_id} with different content")
            return snapshot_id
        os.replace(temp, target)
        return snapshot_id
    finally:
        if temp.exists():
            shutil.rmtree(temp, ignore_errors=True)


def agent_once(
    root: Path | str,
    *,
    source: Path | str | None = None,
    now: str | None = None,
    simulate_delay: float = 0.0,
    fault: str = "none",
    agent_id: str = "demo-win-export-01",
) -> dict:
    """Process currently queued requests once using the synthetic source.

    The simulator only reads queue/pending.json and writes outbox/progress,
    outbox/results, inbox/.staging and inbox/<snapshotId>.  It never opens
    state.json, config.json or snapshots/.  That models the trust boundary.
    """
    if fault not in FAULTS:
        raise SyncError("INVALID_FAULT", f"fault must be one of {list(FAULTS)}", exit_code=2)
    if simulate_delay < 0:
        raise SyncError("INVALID_DELAY", "simulate_delay must be non-negative", exit_code=2)
    now_dt = now_utc(now)
    now_iso = format_utc(now_dt)
    exchange = Exchange(root)
    if not exchange.root.is_dir():
        raise SyncError("NOT_INITIALIZED", f"exchange root {exchange.root} does not exist")
    source_doc = _load_source_index(Path(source) if source is not None else DEFAULT_SOURCE_INDEX)
    summary: dict[str, Any] = {"ok": True, "agent_id": agent_id, "simulated": True, "at_utc": now_iso, "exported": [], "failed": [], "skipped": []}
    for subdir in (exchange.inbox, exchange.outbox_results, exchange.outbox_progress, exchange.agent_dir):
        subdir.mkdir(parents=True, exist_ok=True)
    with file_lock(exchange.agent_dir / "agent.lock"):
        state = _read_processed(exchange, agent_id)
        processed = state.setdefault("processed", {})
        pending_path = exchange.pending
        if not pending_path.exists():
            summary["message"] = "pending.json absent; no queued requests"
            return summary
        try:
            pending = strict_json_loads(pending_path.read_bytes(), max_bytes=8 * 1024 * 1024)
        except (OSError, ManifestError) as exc:
            raise SyncError("QUEUE_INVALID", f"pending.json is unreadable: {exc}") from exc
        if not isinstance(pending, dict) or pending.get("pending_schema") != PENDING_SCHEMA or not isinstance(pending.get("requests"), list):
            raise SyncError("QUEUE_INVALID", "pending.json does not conform to pending schema")

        for request in pending["requests"]:
            if not isinstance(request, dict) or request.get("status") != "queued":
                continue
            request_id = request.get("request_id")
            if not is_safe_id(request_id):
                continue
            if request_id in processed:
                summary["skipped"].append({"request_id": request_id, "reason": "ALREADY_PROCESSED_BY_AGENT"})
                continue
            if (exchange.outbox_results / f"{request_id}.json").exists():
                summary["skipped"].append({"request_id": request_id, "reason": "RESULT_ALREADY_EXISTS"})
                continue
            if request.get("source_system_id") != source_doc.get("source_system_id"):
                result = _failure_result(request_id, "failed", "SOURCE_SYSTEM_MISMATCH", "request source_system_id does not match export agent source", agent_id, now_iso)
            else:
                _write_outbox(
                    exchange,
                    exchange.outbox_progress,
                    request_id,
                    {"progress_schema": PROGRESS_SCHEMA, "request_id": request_id, "status": "running", "agent_id": agent_id, "started_at_utc": now_iso},
                )
                if simulate_delay:
                    time.sleep(simulate_delay)
                if fault == "timeout":
                    result = _failure_result(request_id, "timeout", "EXPORT_TIMEOUT", "simulated exporter timeout; no final artifact was published", agent_id, now_iso)
                elif fault == "export-failed":
                    result = _failure_result(request_id, "failed", "EXPORT_FAILED", "simulated exporter failure; no final artifact was published", agent_id, now_iso)
                else:
                    result = None
                    try:
                        manifest, files = _export_from_source(source_doc, request, now_iso=now_iso, agent_id=agent_id)
                        snapshot_id = _publish_bundle(exchange, manifest, files)
                    except ValueError as exc:
                        text = str(exc)
                        code, _, message = text.partition(": ")
                        result = _failure_result(request_id, "failed", code or "EXPORT_FAILED", message or text, agent_id, now_iso)
                    except SyncError as exc:
                        result = _failure_result(request_id, "failed", exc.code, exc.message, agent_id, now_iso)
                    else:
                        result = {
                            "result_schema": RESULT_SCHEMA,
                            "request_id": request_id,
                            "status": "exported",
                            "snapshot_id": snapshot_id,
                            "agent_id": agent_id,
                            "captured_at_utc": now_iso,
                            "finished_at_utc": now_iso,
                            "manifest_sha256": sha256_hex(pretty_json_bytes(manifest)),
                            "message": None,
                        }
            _write_outbox(exchange, exchange.outbox_results, request_id, result)
            processed[request_id] = {
                "status": result["status"],
                "snapshot_id": result.get("snapshot_id"),
                "at_utc": now_iso,
                "code": result.get("code"),
            }
            write_json_atomic(exchange.agent_dir / "processed.json", state)
            if result["status"] == "exported":
                summary["exported"].append({"request_id": request_id, "snapshot_id": result["snapshot_id"]})
            else:
                summary["failed"].append({"request_id": request_id, "status": result["status"], "code": result.get("code")})
    return summary
