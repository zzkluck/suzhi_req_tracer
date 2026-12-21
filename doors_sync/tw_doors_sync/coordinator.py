"""Offline Sync Coordinator: request queue, watcher verification, activation."""

from __future__ import annotations

import datetime as _dt
import os
import re
import secrets
import shutil
import stat
from pathlib import Path
from typing import Any

from .config import limit
from .constants import (
    MANIFEST_SCHEMA,
    PACKAGE_VERSION,
    PROGRESS_SCHEMA,
    REJECTION_SCHEMA,
    REQUEST_SCHEMA,
    RESULT_SCHEMA,
    REQ_MODES,
    REQUEST_TERMINAL_FAILURE,
)
from .exchange import Exchange, Store, load_config, load_state, refresh_pending, request_wire
from .util import (
    ManifestError,
    SyncError,
    file_lock,
    format_utc,
    is_hex64,
    is_plain_int,
    is_safe_id,
    now_utc,
    parse_utc,
    pretty_json_bytes,
    seconds_between,
    sha256_hex,
    strict_json_loads,
    write_atomic,
    write_json_atomic,
)
from .verification import content_fingerprint, verify_bundle


def _no_control(value: str) -> bool:
    return not any(ord(c) < 32 or ord(c) == 127 for c in value)


def _actor(value: Any, field: str = "actor") -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 128 or not _no_control(value):
        raise SyncError("INVALID_ACTOR", f"{field} must be a non-empty string of at most 128 printable characters", exit_code=2)
    return value


def _new_request_id(now: _dt.datetime) -> str:
    return "req-" + now.strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(4)


def _new_snapshot_id(request_id: str, now: _dt.datetime) -> str:
    return "snap-" + request_id.removeprefix("req-") + "-" + now.strftime("%Y%m%dT%H%M%SZ")[:15].replace("T", "")[:13] + secrets.token_hex(2)


def _history_append(record: dict, status: str, at_utc: str, detail: str | None = None) -> None:
    item = {"status": status, "at_utc": at_utc}
    if detail:
        item["detail"] = detail
    record.setdefault("status_history", []).append(item)


# ---------------------------------------------------------------------------
# request (platform user clicks "立即同步")
# ---------------------------------------------------------------------------


def create_request(
    root: Path | str,
    *,
    mode: str,
    label: str | None = None,
    requested_by: str,
    note: str = "",
    levels: list[str] | None = None,
    request_id: str | None = None,
    now: str | None = None,
) -> dict:
    now_dt = now_utc(now)
    now_iso = format_utc(now_dt)
    exchange = Exchange(root)
    actor = _actor(requested_by, "requested_by")
    if not isinstance(note, str) or len(note) > 2000 or not _no_control(note.replace("\n", "").replace("\t", "")):
        raise SyncError("INVALID_NOTE", "note must be a string of at most 2000 characters without control characters", exit_code=2)
    if mode not in REQ_MODES:
        raise SyncError("INVALID_BASELINE_MODE", f"baseline mode must be one of {list(REQ_MODES)}", exit_code=2)
    with file_lock(exchange.lock_path):
        config = load_config(exchange)
        state = load_state(exchange)
        baseline: dict[str, Any] = {"mode": mode}
        if mode == "pinned-baseline":
            if not isinstance(label, str) or not label or label == "CURRENT" or len(label) > 128 or not _no_control(label):
                raise SyncError("INVALID_BASELINE", "pinned-baseline requires a non-empty baseline label from the approved registry", exit_code=2)
            entry = config.get("approved_baselines", {}).get(label)
            if entry is None or entry.get("approved") is not True:
                raise SyncError("BASELINE_NOT_APPROVED", f"baseline {label!r} is not in the coordinator's approved baseline registry; request latest-approved or pick an approved baseline", exit_code=3)
            baseline["label"] = label
        else:
            if label is not None:
                raise SyncError("INVALID_BASELINE", "--baseline is only valid with --mode pinned-baseline", exit_code=2)
            if mode == "latest-approved" and not config.get("approved_baselines"):
                raise SyncError("NO_APPROVED_BASELINE", "no approved baselines are configured; a working preview cannot satisfy an approved evidence request", exit_code=3)
        if levels is None:
            levels = list(config["default_levels"])
        if not isinstance(levels, list) or not levels:
            raise SyncError("INVALID_LEVELS", "levels must be a non-empty list of configured roles", exit_code=2)
        if len(set(levels)) != len(levels):
            raise SyncError("INVALID_LEVELS", "levels contains duplicate roles", exit_code=2)
        for role in levels:
            if role not in config["roles"]:
                raise SyncError("INVALID_LEVELS", f"unknown level {role!r}; configured roles: {sorted(config['roles'])}", exit_code=2)
            if mode != "working-preview" and config["roles"][role].get("baseline_aware", True) is False:
                raise SyncError(
                    "ROLE_NOT_BASELINE_AWARE",
                    f"role {role} is not approved for approved-baseline snapshots on this coordinator (baseline_aware=false); exclude it from --levels until a baseline-aware DXL template is validated, or request an explicit working-preview",
                    exit_code=3,
                    details={"role": role, "hint": "typical case: the delivered links DXL reads CURRENT only; omit LINKS from approved-baseline requests"},
                )
        if request_id is None:
            request_id = _new_request_id(now_dt)
        if not is_safe_id(request_id):
            raise SyncError("INVALID_REQUEST_ID", "request_id must match ^[A-Za-z0-9][A-Za-z0-9._-]{2,95}$", exit_code=2)
        if request_id in state["requests"] or (exchange.queue_requests / f"{request_id}.json").exists():
            raise SyncError("REQUEST_ID_EXISTS", f"request {request_id!r} already exists", exit_code=3)
        record: dict[str, Any] = {
            "request_id": request_id,
            "created_at_utc": now_iso,
            "updated_at_utc": now_iso,
            "requested_by": actor,
            "note": note or "",
            "source_system_id": config["source_system_id"],
            "baseline": baseline,
            "levels": list(levels),
            "status": "queued",
            "status_history": [{"status": "queued", "at_utc": now_iso}],
            "snapshot_id": None,
            "error": None,
            "agent_id": None,
            "exported_at_utc": None,
            "verified_at_utc": None,
        }
        state["requests"][request_id] = record
        store = Store(exchange, config, state, now_dt)
        store.emit(
            "request_created",
            actor=actor,
            data={"request_id": request_id, "baseline": baseline, "levels": list(levels), "note": note or ""},
        )
        # State first, then the wire request file and pending index.  A crash
        # between these writes leaves a queued request without a file; it is
        # visible in status and an operator can re-issue under a new id.
        store.commit()
        write_json_atomic(exchange.queue_requests / f"{request_id}.json", request_wire(record))
        refresh_pending(exchange, state, now_iso)
        return record


# ---------------------------------------------------------------------------
# watcher: ingest agent results, verify inbox bundles, stage snapshots
# ---------------------------------------------------------------------------


def _read_small_json(path: Path, max_bytes: int = 1024 * 1024) -> dict | None:
    try:
        raw = path.read_bytes()
        if len(raw) > max_bytes:
            return None
        obj = strict_json_loads(raw, max_bytes=max_bytes)
    except (OSError, ManifestError):
        return None
    return obj if isinstance(obj, dict) else None


def _ingest_outbox(store: Store, exchange: Exchange, result: dict) -> None:
    state = store.state
    now_iso = store.now_iso
    if exchange.outbox_progress.is_dir():
        for path in sorted(exchange.outbox_progress.glob("*.json")):
            if path.name.startswith(".") or path.name.endswith(".partial"):
                continue
            msg = _read_small_json(path)
            if not msg or msg.get("progress_schema") != PROGRESS_SCHEMA or msg.get("status") != "running":
                result["invalid_outbox"] += 1
                continue
            request_id = msg.get("request_id")
            record = state["requests"].get(request_id) if isinstance(request_id, str) else None
            if record is None or request_id != path.stem or record.get("status") != "queued":
                continue
            record["status"] = "running"
            record["updated_at_utc"] = now_iso
            record["agent_id"] = msg.get("agent_id") if isinstance(msg.get("agent_id"), str) else None
            _history_append(record, "running", now_iso)
            store.emit("request_started", actor="export-agent", data={"request_id": request_id, "agent_id": record["agent_id"]})
            result["results_ingested"] += 1
    if exchange.outbox_results.is_dir():
        for path in sorted(exchange.outbox_results.glob("*.json")):
            if path.name.startswith(".") or path.name.endswith(".partial"):
                continue
            msg = _read_small_json(path)
            if not msg or msg.get("result_schema") != RESULT_SCHEMA:
                result["invalid_outbox"] += 1
                continue
            request_id = msg.get("request_id")
            record = state["requests"].get(request_id) if isinstance(request_id, str) else None
            if record is None or request_id != path.stem:
                result["invalid_outbox"] += 1
                continue
            status = msg.get("status")
            if status == "exported":
                snapshot_id = msg.get("snapshot_id")
                if not is_safe_id(snapshot_id):
                    result["invalid_outbox"] += 1
                    continue
                if record.get("status") in ("queued", "running"):
                    record["status"] = "exported"
                    record["snapshot_id"] = snapshot_id
                    record["agent_id"] = msg.get("agent_id") if isinstance(msg.get("agent_id"), str) else record.get("agent_id")
                    record["exported_at_utc"] = now_iso
                    record["updated_at_utc"] = now_iso
                    _history_append(record, "exported", now_iso)
                    store.emit("request_exported", actor="export-agent", data={"request_id": request_id, "snapshot_id": snapshot_id})
                    result["results_ingested"] += 1
            elif status in ("failed", "timeout"):
                if record.get("status") in ("queued", "running", "exported"):
                    target_status = "timeout" if status == "timeout" else "failed"
                    code = msg.get("code") if isinstance(msg.get("code"), str) and len(msg.get("code")) <= 64 else "AGENT_FAILED"
                    message = msg.get("message") if isinstance(msg.get("message"), str) else ""
                    record["status"] = target_status
                    record["error"] = {"code": code, "message": message[:1000], "at_utc": now_iso, "source": "export-agent"}
                    record["updated_at_utc"] = now_iso
                    _history_append(record, target_status, now_iso, code)
                    event_name = "request_failed" if target_status == "failed" else "request_timeout"
                    store.emit(event_name, actor="export-agent", data={"request_id": request_id, "code": code, "message": message[:300], "source": "export-agent"})
                    result["results_ingested"] += 1


def _quarantine_inbox_entry(
    store: Store,
    exchange: Exchange,
    name: str,
    *,
    codes: list[str],
    messages: list[str],
    request_id: str | None,
    manifest_sha: str | None,
) -> dict:
    source = exchange.inbox / name
    stamp = store.now.strftime("%Y%m%dT%H%M%SZ")
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)[:48] or "entry"
    while True:
        qid = f"q-{stamp}-{safe}-{secrets.token_hex(3)}"
        qdir = exchange.quarantine / qid
        if not qdir.exists():
            break
    qdir.mkdir(parents=True)
    moved = True
    try:
        shutil.move(str(source), str(qdir / "bundle"))
    except FileNotFoundError:
        moved = False
    except OSError as exc:
        moved = False
        messages = list(messages) + [f"E_QUARANTINE_MOVE: {exc}"]
    rejection = {
        "rejection_schema": REJECTION_SCHEMA,
        "quarantine_id": qid,
        "rejected_at_utc": store.now_iso,
        "bundle_name": name,
        "codes": list(codes),
        "messages": list(messages)[:120],
        "request_id": request_id,
        "manifest_sha256": manifest_sha,
        "moved": moved,
        "note": "REJECTED bundle: never eligible for activation. Original bytes kept for investigation; do not follow links inside.",
    }
    write_json_atomic(qdir / "rejection.json", rejection)
    record = {
        "at_utc": store.now_iso,
        "quarantine_id": qid,
        "bundle_name": name,
        "request_id": request_id,
        "codes": list(codes)[:20],
        "manifest_sha256": manifest_sha,
    }
    store.state["rejections"].append(record)
    # Bound unbounded alert history in state; full details remain in quarantine.
    if len(store.state["rejections"]) > 500:
        del store.state["rejections"][:-500]
    store.emit("bundle_rejected", actor="coordinator", data=record)
    return record


def _materialize_snapshot(exchange: Exchange, snapshot_id: str, files: dict[str, bytes]) -> str:
    """Write verified bytes into immutable snapshots/<id> via a temp dir rename."""
    target = exchange.snapshots / snapshot_id
    if os.path.lexists(target):
        if os.path.islink(target) or not target.is_dir():
            raise SyncError("SNAPSHOT_ID_CONFLICT", "snapshot destination exists and is not a plain directory")
        # Crash recovery: an identical, fully written directory not yet in state.
        try:
            manifest_raw = (target / "manifest.json").read_bytes()
        except OSError:
            raise SyncError("SNAPSHOT_ID_CONFLICT", "snapshot destination already exists")
        if manifest_raw != files["manifest.json"]:
            raise SyncError("SNAPSHOT_ID_CONFLICT", "snapshot destination already exists with different manifest")
        for relpath, expected in files.items():
            if relpath == "manifest.json":
                continue
            try:
                actual = (target / relpath).read_bytes()
            except OSError:
                raise SyncError("SNAPSHOT_ID_CONFLICT", "snapshot destination already exists with different content")
            if actual != expected:
                raise SyncError("SNAPSHOT_ID_CONFLICT", "snapshot destination already exists with different content")
        return "recovered-existing"
    temp = exchange.snapshots / f".staging-{snapshot_id}-{os.getpid()}-{secrets.token_hex(4)}.partial"
    try:
        temp.mkdir(parents=False, exist_ok=False)
        (temp / "artifacts").mkdir()
        for relpath in sorted(files):
            if relpath == "manifest.json":
                continue
            destination = temp / relpath
            # relpath was generated by verification from safe role config; resolve check is defence in depth.
            if not str(destination.resolve()).startswith(str(temp.resolve()) + os.sep):
                raise SyncError("UNSAFE_PATH", "refusing artifact path outside snapshot staging directory")
            destination.parent.mkdir(parents=True, exist_ok=True)
            with open(destination, "xb") as handle:
                handle.write(files[relpath])
                handle.flush()
                os.fsync(handle.fileno())
        # Manifest is written last in staging, then the whole directory is renamed.
        with open(temp / "manifest.json", "xb") as handle:
            handle.write(files["manifest.json"])
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
        return "created"
    finally:
        if temp.exists():
            shutil.rmtree(temp, ignore_errors=True)


def sync_once(root: Path | str, *, now: str | None = None) -> dict:
    """One watcher pass.  Returns a deterministic summary of what happened."""
    now_dt = now_utc(now)
    now_iso = format_utc(now_dt)
    exchange = Exchange(root)
    result: dict[str, Any] = {
        "ok": True,
        "at_utc": now_iso,
        "verified": [],
        "duplicates": [],
        "rejected": [],
        "ignored_partial": 0,
        "ignored_incomplete": 0,
        "results_ingested": 0,
        "invalid_outbox": 0,
        "timed_out": [],
        "adopted_existing": False,
    }
    with file_lock(exchange.lock_path):
        config = load_config(exchange)
        state = load_state(exchange)
        store = Store(exchange, config, state, now_dt)
        _ingest_outbox(store, exchange, result)

        try:
            entries = sorted(os.scandir(exchange.inbox), key=lambda e: e.name)
        except OSError as exc:
            raise SyncError("EXCHANGE_UNREADABLE", f"cannot scan inbox: {exc}") from exc
        for entry in entries:
            name = entry.name
            path = exchange.inbox / name
            if name.startswith(".") or name.endswith(".partial"):
                result["ignored_partial"] += 1
                continue
            try:
                st = os.lstat(path)
            except OSError:
                continue
            if stat.S_ISLNK(st.st_mode):
                rec = _quarantine_inbox_entry(
                    store, exchange, name, codes=["E_SYMLINK"], messages=["E_SYMLINK: top-level inbox entry is a symbolic link; refused without following"], request_id=None, manifest_sha=None
                )
                result["rejected"].append({"bundle": name, "codes": rec["codes"], "quarantine_id": rec["quarantine_id"]})
                continue
            if not stat.S_ISDIR(st.st_mode):
                rec = _quarantine_inbox_entry(
                    store, exchange, name, codes=["E_NOT_A_DIRECTORY"], messages=["E_NOT_A_DIRECTORY: inbox entry is not a bundle directory"], request_id=None, manifest_sha=None
                )
                result["rejected"].append({"bundle": name, "codes": rec["codes"], "quarantine_id": rec["quarantine_id"]})
                continue
            if not os.path.lexists(path / "manifest.json"):
                # A visible directory without a manifest is treated as not yet
                # ready (in-progress delivery) and is never read or moved.
                result["ignored_incomplete"] += 1
                continue
            report = verify_bundle(path, config, state, now_dt)
            if not report["ok"]:
                rid = report.get("request_id")
                codes, messages = report["codes"], report["messages"]
                qrec = _quarantine_inbox_entry(
                    store, exchange, name, codes=codes, messages=messages, request_id=rid, manifest_sha=report.get("manifest_sha256")
                )
                req = state["requests"].get(rid) if isinstance(rid, str) else None
                if req is not None and req.get("status") in ("queued", "running", "exported"):
                    req["status"] = "rejected"
                    req["error"] = {"code": codes[0], "codes": codes[:20], "message": messages[0][:500] if messages else "", "at_utc": now_iso, "source": "coordinator", "quarantine_id": qrec["quarantine_id"]}
                    req["updated_at_utc"] = now_iso
                    _history_append(req, "rejected", now_iso, codes[0])
                result["rejected"].append({"bundle": name, "codes": codes, "quarantine_id": qrec["quarantine_id"]})
                continue

            manifest = report["manifest"]
            snapshot_id = manifest["snapshot_id"]
            request_id = manifest["request_id"]
            request = state["requests"][request_id]
            fp = report["content_fingerprint"]

            def conflict(code: str, message: str) -> None:
                if not code.startswith("E_"):
                    code = "E_" + code
                qrec = _quarantine_inbox_entry(
                    store, exchange, name, codes=[code], messages=[f"{code}: {message}"], request_id=request_id if request_id in state["requests"] else None, manifest_sha=report["manifest_sha256"]
                )
                if request.get("status") in ("queued", "running", "exported"):
                    request["status"] = "rejected"
                    request["error"] = {"code": code, "codes": [code], "message": message[:500], "at_utc": now_iso, "source": "coordinator", "quarantine_id": qrec["quarantine_id"]}
                    request["updated_at_utc"] = now_iso
                    _history_append(request, "rejected", now_iso, code)
                result["rejected"].append({"bundle": name, "codes": [code], "quarantine_id": qrec["quarantine_id"], "request_id": request_id})

            def dispose_inbox() -> None:
                try:
                    shutil.rmtree(path)
                except OSError:
                    pass

            existing = state["snapshots"].get(snapshot_id)
            if existing is not None:
                if existing.get("manifest_sha256") == report["manifest_sha256"]:
                    dispose_inbox()
                    result["duplicates"].append({"snapshot_id": snapshot_id, "request_id": request_id, "reason": "SNAPSHOT_ALREADY_VERIFIED"})
                else:
                    conflict("SNAPSHOT_ID_CONFLICT", f"snapshot_id {snapshot_id!r} was already verified with a different manifest hash; refusing to overwrite immutable history")
                continue

            existing_req_snapshot = state["snapshots"].get(request.get("snapshot_id") or "")
            if request.get("status") == "verified" and existing_req_snapshot is not None:
                if existing_req_snapshot.get("content_fingerprint") == fp:
                    dispose_inbox()
                    result["duplicates"].append({"snapshot_id": existing_req_snapshot["snapshot_id"], "request_id": request_id, "reason": "REQUEST_ALREADY_VERIFIED_SAME_CONTENT"})
                else:
                    conflict("REQUEST_CONTENT_CONFLICT", f"request {request_id!r} was already verified with different artifact hashes; refusing to replace it")
                continue

            baseline = manifest["baseline"]
            duplicate_of: dict | None = None
            baseline_conflict = False
            if baseline.get("kind") == "approved-baseline":
                for other in state["snapshots"].values():
                    if (
                        other.get("baseline", {}).get("kind") == "approved-baseline"
                        and other.get("source_system_id") == manifest.get("source_system_id")
                        and other.get("baseline", {}).get("resolved") == baseline.get("resolved")
                    ):
                        if other.get("content_fingerprint") == fp:
                            duplicate_of = other
                        else:
                            conflict(
                                "BASELINE_CONTENT_CONFLICT",
                                f"approved baseline {baseline.get('resolved')!r} was already verified as snapshot {other.get('snapshot_id')!r} with different artifact hashes; approved baselines are immutable and a new hash is quarantined for investigation",
                            )
                            duplicate_of = None
                            baseline_conflict = True
                            break
                if baseline_conflict:
                    continue

            if duplicate_of is not None:
                # New request produced byte-identical artifacts for the same
                # approved baseline: return the existing immutable snapshot.
                request["status"] = "verified"
                request["snapshot_id"] = duplicate_of["snapshot_id"]
                request["updated_at_utc"] = now_iso
                request["verified_at_utc"] = now_iso
                request["error"] = None
                _history_append(request, "verified", now_iso, "IDEMPOTENT_DUPLICATE_OF_EXISTING_SNAPSHOT")
                store.emit(
                    "request_verified_existing_snapshot",
                    actor="coordinator",
                    data={"request_id": request_id, "snapshot_id": duplicate_of["snapshot_id"], "content_fingerprint": fp},
                )
                dispose_inbox()
                result["duplicates"].append({"snapshot_id": duplicate_of["snapshot_id"], "request_id": request_id, "reason": "BASELINE_ALREADY_VERIFIED_SAME_CONTENT"})
                continue

            try:
                materialise_status = _materialize_snapshot(exchange, snapshot_id, report["files"])
            except SyncError as exc:
                conflict(exc.code, exc.message)
                continue
            except OSError as exc:
                conflict("SNAPSHOT_WRITE_FAILED", f"could not materialise immutable snapshot: {exc}")
                continue
            if materialise_status == "recovered-existing":
                result["adopted_existing"] = True
            manifest = report["manifest"]
            source = manifest["source"]
            record = {
                "snapshot_id": snapshot_id,
                "request_id": request_id,
                "verification_status": "verified",
                "lifecycle": "staged",
                "verified_at_utc": now_iso,
                "manifest_schema": manifest["manifest_schema"],
                "manifest_sha256": report["manifest_sha256"],
                "content_fingerprint": fp,
                "source_system_id": manifest["source_system_id"],
                "export_mode": manifest["export_mode"],
                "baseline": dict(manifest["baseline"]),
                "captured_at_utc": manifest["captured_at_utc"],
                "modules": manifest["modules"],
                "scripts": manifest["scripts"],
                "generator": {
                    "product": source.get("product"),
                    "export_host": source.get("export_host"),
                    "agent_name": source.get("agent_name"),
                    "agent_id": source.get("agent_id"),
                    "agent_version": manifest["agent_version"],
                    "client_version": manifest["client_version"],
                },
                "artifact_count": report["artifact_count"],
                "total_bytes": report["total_bytes"],
                "row_counts": report["row_counts"],
                "warnings": report["warnings"],
                "warning_count": report["warning_count"],
                "requested_by": request["requested_by"],
                "request_note": request.get("note", ""),
                "approval": None,
                "rejection": None,
                "snapshot_dir": f"snapshots/{snapshot_id}",
            }
            state["snapshots"][snapshot_id] = record
            request["status"] = "verified"
            request["snapshot_id"] = snapshot_id
            request["verified_at_utc"] = now_iso
            request["updated_at_utc"] = now_iso
            request["error"] = None
            _history_append(request, "verified", now_iso)
            state["last_successful_sync"] = {"at_utc": now_iso, "snapshot_id": snapshot_id, "request_id": request_id}
            store.emit(
                "snapshot_verified",
                actor="coordinator",
                data={
                    "snapshot_id": snapshot_id,
                    "request_id": request_id,
                    "baseline": dict(manifest["baseline"]),
                    "captured_at_utc": manifest["captured_at_utc"],
                    "manifest_sha256": report["manifest_sha256"],
                    "content_fingerprint": fp,
                    "artifact_count": report["artifact_count"],
                    "total_bytes": report["total_bytes"],
                    "row_counts": report["row_counts"],
                    "materialise_status": materialise_status,
                },
            )
            dispose_inbox()
            result["verified"].append({"snapshot_id": snapshot_id, "request_id": request_id})

        # Platform-side timeout for requests that never produced a verified snapshot.
        timeout = int(config.get("request_timeout_seconds", 3600))
        for request_id in sorted(state["requests"]):
            request = state["requests"][request_id]
            if request.get("status") not in ("queued", "running", "exported"):
                continue
            try:
                age = seconds_between(request["created_at_utc"], now_dt)
            except (KeyError, ManifestError):
                continue
            if age > timeout:
                request["status"] = "timeout"
                request["error"] = {
                    "code": "PLATFORM_REQUEST_TIMEOUT",
                    "message": f"no verified snapshot within request_timeout_seconds={timeout}",
                    "at_utc": now_iso,
                    "source": "coordinator",
                }
                request["updated_at_utc"] = now_iso
                _history_append(request, "timeout", now_iso, "PLATFORM_REQUEST_TIMEOUT")
                store.emit("request_timeout", actor="coordinator", data={"request_id": request_id, "code": "PLATFORM_REQUEST_TIMEOUT", "source": "coordinator"})
                result["timed_out"].append(request_id)

        state["last_sync"] = {
            "at_utc": now_iso,
            "verified_count": len(result["verified"]),
            "duplicate_count": len(result["duplicates"]),
            "rejected_count": len(result["rejected"]),
            "timed_out_count": len(result["timed_out"]),
        }
        state["sync_count"] = int(state.get("sync_count", 0)) + 1
        store.touch()
        refresh_pending(exchange, state, now_iso)
        store.commit()
    return result


# ---------------------------------------------------------------------------
# human approval: activate / reject
# ---------------------------------------------------------------------------


def _require_snapshot(state: dict, snapshot_id: str) -> dict:
    record = state["snapshots"].get(snapshot_id)
    if record is None:
        raise SyncError("SNAPSHOT_NOT_FOUND", f"snapshot {snapshot_id!r} is not in the verified registry")
    if record.get("verification_status") != "verified":
        raise SyncError("SNAPSHOT_NOT_VERIFIED", f"snapshot {snapshot_id!r} is not verified")
    return record


def activate_snapshot(
    root: Path | str,
    *,
    snapshot_id: str,
    actor: str,
    note: str = "",
    allow_downgrade: bool = False,
    allow_working_preview: bool = False,
    now: str | None = None,
) -> dict:
    now_dt = now_utc(now)
    now_iso = format_utc(now_dt)
    exchange = Exchange(root)
    reviewer = _actor(actor, "actor")
    if not isinstance(note, str) or len(note) > 2000:
        raise SyncError("INVALID_NOTE", "note must be a string of at most 2000 characters", exit_code=2)
    with file_lock(exchange.lock_path):
        config = load_config(exchange)
        state = load_state(exchange)
        record = _require_snapshot(state, snapshot_id)
        if record.get("lifecycle") == "rejected":
            raise SyncError("SNAPSHOT_REJECTED", f"snapshot {snapshot_id!r} was rejected in review and cannot be activated")
        store = Store(exchange, config, state, now_dt)
        baseline = record["baseline"]
        kind = baseline.get("kind")
        if kind == "working-preview":
            if not allow_working_preview:
                raise SyncError(
                    "WORKING_PREVIEW_NOT_EVIDENCE",
                    "working-preview is unapproved and can never become the active evidence baseline; activate an approved baseline or pass --allow-working-preview to set only the separate working_preview pointer",
                )
            if record.get("lifecycle") == "active-preview":
                return {"ok": True, "status": "already_working_preview", "snapshot_id": snapshot_id, "working_preview_snapshot_id": state.get("working_preview_snapshot_id")}
            if record.get("lifecycle") not in ("staged", "superseded-preview"):
                raise SyncError("SNAPSHOT_NOT_ACTIVATABLE", f"working preview snapshot in lifecycle {record.get('lifecycle')!r} cannot be set as working preview")
            previous = state["snapshots"].get(state.get("working_preview_snapshot_id") or "")
            previous_id = previous["snapshot_id"] if previous is not None else None
            if previous is not None and previous["snapshot_id"] != snapshot_id:
                previous["lifecycle"] = "superseded-preview"
            record["lifecycle"] = "active-preview"
            record["preview_activation"] = {"actor": reviewer, "at_utc": now_iso, "note": note or ""}
            state["working_preview_snapshot_id"] = snapshot_id
            store.emit(
                "working_preview_activated",
                actor=reviewer,
                data={"snapshot_id": snapshot_id, "previous_working_preview_snapshot_id": previous_id, "note": note or "", "replaces_active": False},
            )
            store.commit()
            return {"ok": True, "status": "working_preview_activated", "snapshot_id": snapshot_id, "working_preview_snapshot_id": snapshot_id, "active_snapshot_id": state.get("active_snapshot_id")}

        # Approved baseline path: only approved baselines can become active evidence.
        if kind != "approved-baseline" or baseline.get("approved") is not True:
            raise SyncError("NOT_AN_APPROVED_BASELINE", "only verified approved-baseline snapshots can become active evidence")
        if record.get("lifecycle") == "active":
            if state.get("active_snapshot_id") == snapshot_id:
                return {"ok": True, "status": "already_active", "snapshot_id": snapshot_id, "active_snapshot_id": snapshot_id}
            raise SyncError("STATE_CORRUPT", "snapshot lifecycle contradicts active_snapshot_id")
        if record.get("lifecycle") not in ("staged", "superseded"):
            raise SyncError("SNAPSHOT_NOT_ACTIVATABLE", f"snapshot in lifecycle {record.get('lifecycle')!r} cannot be activated")
        current = state["snapshots"].get(state.get("active_snapshot_id") or "")
        reasons: list[str] = []
        if current is not None:
            cand_gen, cur_gen = baseline.get("generation"), current.get("baseline", {}).get("generation")
            if is_plain_int(cand_gen) and is_plain_int(cur_gen) and cand_gen < cur_gen:
                reasons.append("BASELINE_GENERATION_OLDER")
            try:
                if parse_utc(record["captured_at_utc"]) < parse_utc(current["captured_at_utc"]):
                    reasons.append("CAPTURED_AT_OLDER")
            except (KeyError, ManifestError):
                raise SyncError("STATE_CORRUPT", "snapshot is missing captured_at_utc")
            if reasons and not allow_downgrade:
                raise SyncError(
                    "DOWNGRADE_REFUSED",
                    "candidate is older than the current active baseline ("
                    + ", ".join(reasons)
                    + "); refusing to downgrade automatically. Review and re-run with --allow-downgrade if intentional.",
                    exit_code=4,
                    details={
                        "reasons": reasons,
                        "candidate": {"snapshot_id": snapshot_id, "baseline": baseline.get("resolved"), "generation": cand_gen, "captured_at_utc": record.get("captured_at_utc")},
                        "active": {"snapshot_id": current["snapshot_id"], "baseline": current.get("baseline", {}).get("resolved"), "generation": cur_gen, "captured_at_utc": current.get("captured_at_utc")},
                    },
                )
        previous_id = current["snapshot_id"] if current is not None else None
        if current is not None:
            current["lifecycle"] = "superseded"
        state["active_snapshot_id"] = snapshot_id
        record["lifecycle"] = "active"
        record["approval"] = {
            "status": "approved",
            "approved_by": reviewer,
            "approved_at_utc": now_iso,
            "note": note or "",
            "allow_downgrade": bool(allow_downgrade),
        }
        state["active_history"].append(
            {
                "snapshot_id": snapshot_id,
                "previous_snapshot_id": previous_id,
                "at_utc": now_iso,
                "actor": reviewer,
                "allow_downgrade": bool(allow_downgrade),
                "downgrade_reasons": reasons,
            }
        )
        store.emit(
            "snapshot_activated",
            actor=reviewer,
            data={
                "snapshot_id": snapshot_id,
                "previous_snapshot_id": previous_id,
                "allow_downgrade": bool(allow_downgrade),
                "downgrade_reasons": reasons,
                "baseline": baseline.get("resolved"),
                "generation": baseline.get("generation"),
                "captured_at_utc": record.get("captured_at_utc"),
                "manifest_sha256": record.get("manifest_sha256"),
                "note": note or "",
            },
        )
        store.commit()
        return {
            "ok": True,
            "status": "activated",
            "snapshot_id": snapshot_id,
            "active_snapshot_id": snapshot_id,
            "previous_snapshot_id": previous_id,
            "approved_by": reviewer,
            "approved_at_utc": now_iso,
            "allow_downgrade": bool(allow_downgrade),
        }


def reject_snapshot(
    root: Path | str,
    *,
    snapshot_id: str,
    actor: str,
    reason: str,
    now: str | None = None,
) -> dict:
    """Human reviewer rejects a staged candidate.  Bytes stay archived; never activatable."""
    now_dt = now_utc(now)
    now_iso = format_utc(now_dt)
    exchange = Exchange(root)
    reviewer = _actor(actor, "actor")
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 1000 or not _no_control(reason.replace("\n", "").replace("\t", "")):
        raise SyncError("INVALID_REASON", "reason must be a non-empty string of at most 1000 characters", exit_code=2)
    with file_lock(exchange.lock_path):
        config = load_config(exchange)
        state = load_state(exchange)
        record = _require_snapshot(state, snapshot_id)
        if record.get("lifecycle") == "rejected":
            return {"ok": True, "status": "already_rejected", "snapshot_id": snapshot_id}
        if record.get("lifecycle") not in ("staged", "superseded-preview"):
            raise SyncError("SNAPSHOT_NOT_STAGED", f"only a staged candidate can be rejected; snapshot is {record.get('lifecycle')!r}")
        store = Store(exchange, config, state, now_dt)
        record["lifecycle"] = "rejected"
        record["rejection"] = {"rejected_by": reviewer, "rejected_at_utc": now_iso, "reason": reason.strip()}
        request = state["requests"].get(record.get("request_id") or "")
        if request is not None and request.get("status") == "verified":
            request["status"] = "rejected"
            request["error"] = {"code": "REVIEW_REJECTED", "message": reason.strip(), "at_utc": now_iso, "source": "reviewer"}
            request["updated_at_utc"] = now_iso
            _history_append(request, "rejected", now_iso, "REVIEW_REJECTED")
        store.emit("snapshot_rejected", actor=reviewer, data={"snapshot_id": snapshot_id, "request_id": record.get("request_id"), "reason": reason.strip()})
        store.commit()
        return {"ok": True, "status": "rejected", "snapshot_id": snapshot_id, "rejected_by": reviewer, "rejected_at_utc": now_iso}


# ---------------------------------------------------------------------------
# read-only listing/show (raw records; status view is in report.py)
# ---------------------------------------------------------------------------


def list_snapshots(root: Path | str) -> list[dict]:
    exchange = Exchange(root)
    state = load_state(exchange)
    out = []
    for sid in sorted(state["snapshots"]):
        rec = state["snapshots"][sid]
        out.append(
            {
                "snapshot_id": sid,
                "request_id": rec.get("request_id"),
                "lifecycle": rec.get("lifecycle"),
                "verification_status": rec.get("verification_status"),
                "baseline": rec.get("baseline"),
                "captured_at_utc": rec.get("captured_at_utc"),
                "verified_at_utc": rec.get("verified_at_utc"),
                "manifest_sha256": rec.get("manifest_sha256"),
            }
        )
    return out


def show_snapshot(root: Path | str, snapshot_id: str) -> dict:
    exchange = Exchange(root)
    state = load_state(exchange)
    record = state["snapshots"].get(snapshot_id)
    if record is None:
        raise SyncError("SNAPSHOT_NOT_FOUND", f"snapshot {snapshot_id!r} is not in the verified registry")
    return record
