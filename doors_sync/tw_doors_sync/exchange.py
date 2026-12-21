"""Exchange-root layout, state persistence, append-only audit, init."""

from __future__ import annotations

import datetime as _dt
import os
from pathlib import Path
from typing import Any

from .config import default_config, load_config_file, validate_config
from .constants import (
    CONFIG_SCHEMA,
    PACKAGE_VERSION,
    PENDING_SCHEMA,
    REQUEST_SCHEMA,
    STATE_SCHEMA,
)
from .util import (
    ManifestError,
    SyncError,
    canonical_json_bytes,
    format_utc,
    pretty_json_bytes,
    strict_json_loads,
    write_atomic,
    write_json_atomic,
)

STATE_FILE = "state.json"
AUDIT_FILE = "audit.jsonl"
CONFIG_FILE = "config.json"


class Exchange:
    """Paths inside one exchange root.  Creating the object has no side effects."""

    def __init__(self, root: Path | str):
        self.root = Path(root).resolve()
        self.queue = self.root / "queue"
        self.queue_requests = self.queue / "requests"
        self.pending = self.queue / "pending.json"
        self.inbox = self.root / "inbox"
        self.snapshots = self.root / "snapshots"
        self.quarantine = self.root / "quarantine"
        self.outbox = self.root / "outbox"
        self.outbox_results = self.outbox / "results"
        self.outbox_progress = self.outbox / "progress"
        self.agent_dir = self.root / "agent"
        self.state_path = self.root / STATE_FILE
        self.audit_path = self.root / AUDIT_FILE
        self.config_path = self.root / CONFIG_FILE
        self.lock_path = self.root / ".coordinator.lock"

    def ensure_dirs(self) -> None:
        for directory in (
            self.root,
            self.queue_requests,
            self.inbox,
            self.snapshots,
            self.quarantine,
            self.outbox_results,
            self.outbox_progress,
            self.agent_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)


class Store:
    """Loaded state + in-memory audit events; ``commit`` persists both.

    Callers must hold the coordinator lock and call ``commit`` before releasing
    it.  ``state.json`` is replaced atomically; audit lines are appended and
    fsynced after the state write.
    """

    def __init__(self, exchange: Exchange, config: dict, state: dict, now: _dt.datetime):
        self.exchange = exchange
        self.config = config
        self.state = state
        self.now = now
        self.now_iso = format_utc(now)
        self.events: list[dict] = []

    def emit(self, event: str, *, actor: str | None = None, data: dict | None = None, at_utc: str | None = None) -> None:
        seq = int(self.state.get("audit_seq", 0)) + 1
        self.state["audit_seq"] = seq
        self.events.append(
            {
                "seq": seq,
                "at_utc": at_utc or self.now_iso,
                "event": event,
                "actor": actor,
                "data": data or {},
            }
        )

    def touch(self) -> None:
        self.state["updated_at_utc"] = self.now_iso

    def commit(self) -> None:
        """Persist state first, then append audit events; fsync both."""
        self.touch()
        write_json_atomic(self.exchange.state_path, self.state)
        if self.events:
            with open(self.exchange.audit_path, "ab") as handle:
                for event in self.events:
                    handle.write(canonical_json_bytes(event) + b"\n")
                handle.flush()
                os.fsync(handle.fileno())
            self.events = []


def new_state(now_iso: str) -> dict:
    return {
        "state_schema": STATE_SCHEMA,
        "created_at_utc": now_iso,
        "updated_at_utc": now_iso,
        "package_version": PACKAGE_VERSION,
        "audit_seq": 0,
        "snapshots": {},
        "requests": {},
        "active_snapshot_id": None,
        "working_preview_snapshot_id": None,
        "active_history": [],
        "last_successful_sync": None,
        "last_sync": None,
        "sync_count": 0,
        "rejections": [],
    }


def load_config(exchange: Exchange) -> dict:
    try:
        raw = exchange.config_path.read_bytes()
    except OSError as exc:
        raise SyncError("NOT_INITIALIZED", f"exchange config not readable at {exchange.config_path}; run init first ({exc})") from exc
    try:
        return validate_config(strict_json_loads(raw, max_bytes=1024 * 1024))
    except ManifestError as exc:
        raise SyncError("INVALID_CONFIG", f"exchange config is invalid: {exc}", exit_code=2) from exc


def load_state(exchange: Exchange) -> dict:
    try:
        raw = exchange.state_path.read_bytes()
    except OSError as exc:
        raise SyncError("NOT_INITIALIZED", f"state.json not readable at {exchange.state_path}; run init first ({exc})") from exc
    try:
        state = strict_json_loads(raw, max_bytes=32 * 1024 * 1024)
    except ManifestError as exc:
        raise SyncError("STATE_CORRUPT", f"state.json is not valid: {exc}") from exc
    if not isinstance(state, dict) or state.get("state_schema") != STATE_SCHEMA:
        raise SyncError("STATE_CORRUPT", "state.json has an unsupported state_schema")
    for key in ("snapshots", "requests", "active_history", "rejections"):
        if not isinstance(state.get(key), (dict if key in ("snapshots", "requests") else list)):
            raise SyncError("STATE_CORRUPT", f"state.json field {key!r} has the wrong type")
    if not isinstance(state.get("audit_seq"), int):
        raise SyncError("STATE_CORRUPT", "state.json audit_seq is not an integer")
    return state


def request_wire(record: dict) -> dict:
    baseline = {"mode": record["baseline"]["mode"]}
    if "label" in record["baseline"] and record["baseline"]["label"] is not None:
        baseline["label"] = record["baseline"]["label"]
    return {
        "request_schema": REQUEST_SCHEMA,
        "request_id": record["request_id"],
        "created_at_utc": record["created_at_utc"],
        "source_system_id": record["source_system_id"],
        "baseline": baseline,
        "levels": list(record["levels"]),
        "requested_by": record["requested_by"],
        "note": record["note"],
    }


def refresh_pending(exchange: Exchange, state: dict, now_iso: str) -> dict:
    entries: list[dict] = []
    for request_id in sorted(state["requests"]):
        record = state["requests"][request_id]
        if record.get("status") != "queued":
            continue
        entry = request_wire(record)
        entry["status"] = "queued"
        entries.append(entry)
    obj = {
        "pending_schema": PENDING_SCHEMA,
        "generated_at_utc": now_iso,
        "requests": entries,
    }
    write_json_atomic(exchange.pending, obj)
    return obj


def init_exchange(root: Path | str, *, config_path: Path | str | None = None, now_iso: str) -> dict:
    """Create a fresh exchange.  Refuses to touch an already-initialised root."""
    exchange = Exchange(root)
    if exchange.state_path.exists():
        raise SyncError("ALREADY_INITIALIZED", f"exchange already initialised at {exchange.root}; refusing to overwrite state or audit")
    config = load_config_file(Path(config_path)) if config_path else default_config()
    exchange.ensure_dirs()
    write_atomic(exchange.config_path, pretty_json_bytes(config))
    state = new_state(now_iso)
    store = Store(exchange, config, state, _dt.datetime.fromisoformat(now_iso.replace("Z", "+00:00")))
    store.emit(
        "exchange_initialized",
        actor="system",
        data={
            "package_version": PACKAGE_VERSION,
            "exchange_mode": config.get("exchange_mode", "production"),
            "source_system_id": config["source_system_id"],
            "config_schema": CONFIG_SCHEMA,
        },
    )
    store.commit()
    refresh_pending(exchange, state, now_iso)
    return {"ok": True, "exchange_root": str(exchange.root), "state_schema": STATE_SCHEMA, "now": now_iso}
