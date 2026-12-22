"""SQLite persistence: one process-wide connection guarded by an RLock.

Every state transition runs inside ``BEGIN IMMEDIATE`` (see ``transaction``).
The schema is created idempotently on open.  The audit log is append-only,
enforced by triggers in addition to the absence of update/delete APIs.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional, Sequence

SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    id_pattern TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    active_evidence_id TEXT,
    active_activated_at TEXT,
    active_actor TEXT
);

CREATE TABLE IF NOT EXISTS source_revisions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('queued','running','ready','failed')),
    display_name TEXT NOT NULL,
    filename TEXT NOT NULL,
    sha256 TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    preset TEXT,
    config_name TEXT,
    build_type TEXT,
    generator TEXT,
    cmake_version TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    error TEXT,
    summary_json TEXT,
    snapshot_rel TEXT,
    source_root TEXT,
    origin TEXT NOT NULL,
    archive_sha256 TEXT,
    raw_rel TEXT,
    job_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_source_revisions_project
    ON source_revisions(project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS requirement_snapshots (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    baseline TEXT,
    status TEXT NOT NULL CHECK (status IN ('staged','active','superseded','failed')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    counts_json TEXT NOT NULL,
    files_json TEXT NOT NULL,
    artifacts_rel TEXT,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_requirement_snapshots_project
    ON requirement_snapshots(project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS evidence_revisions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('queued','building','ready','failed')),
    source_revision_id TEXT NOT NULL REFERENCES source_revisions(id),
    requirement_snapshot_id TEXT NOT NULL REFERENCES requirement_snapshots(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    error TEXT,
    summary_json TEXT,
    artifact_rel TEXT,
    job_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_evidence_revisions_project
    ON evidence_revisions(project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('source_scan','evidence_build')),
    status TEXT NOT NULL CHECK (status IN ('queued','running','succeeded','failed')),
    progress INTEGER NOT NULL DEFAULT 0,
    message TEXT NOT NULL DEFAULT '',
    error TEXT,
    result_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    payload_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_jobs_project ON jobs(project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);

CREATE TABLE IF NOT EXISTS audit_log (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    project_id TEXT NOT NULL REFERENCES projects(id),
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_audit_project ON audit_log(project_id, seq DESC);

CREATE TRIGGER IF NOT EXISTS audit_log_no_update
BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;

CREATE TRIGGER IF NOT EXISTS audit_log_no_delete
BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;
"""


class Storage:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "platform.sqlite3"
        self._lock = threading.RLock()
        self._closed = False
        self._conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            isolation_level=None,
            timeout=30.0,
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("PRAGMA busy_timeout=30000")
            self._conn.executescript(SCHEMA)
            # Forward-only additive migration for data dirs created by schema v1.
            columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(source_revisions)")}
            if "config_name" not in columns:
                self._conn.execute("ALTER TABLE source_revisions ADD COLUMN config_name TEXT")
            self._conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            try:
                os.chmod(self.db_path, 0o600)
                for suffix in ("-wal", "-shm"):
                    sidecar = Path(str(self.db_path) + suffix)
                    if sidecar.exists():
                        os.chmod(sidecar, 0o600)
            except OSError:
                pass

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Serialised write transaction with rollback on any exception."""

        with self._lock:
            if self._closed:
                raise RuntimeError("storage is closed")
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            else:
                self._conn.execute("COMMIT")

    def query_all(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            if self._closed:
                raise RuntimeError("storage is closed")
            return list(self._conn.execute(sql, tuple(params)).fetchall())

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> Optional[sqlite3.Row]:
        with self._lock:
            if self._closed:
                raise RuntimeError("storage is closed")
            return self._conn.execute(sql, tuple(params)).fetchone()

    def execute(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
        """Single autocommit statement; intended for diagnostics/tests only."""

        with self._lock:
            if self._closed:
                raise RuntimeError("storage is closed")
            return self._conn.execute(sql, tuple(params))

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._conn.close()
            except sqlite3.Error:
                pass
