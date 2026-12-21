"""Shared stdlib-only helpers for the doors_sync test suite."""

from __future__ import annotations

import copy
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from tw_doors_sync.agent import agent_once
from tw_doors_sync.config import default_config
from tw_doors_sync.constants import PACKAGE_VERSION
from tw_doors_sync.coordinator import (
    activate_snapshot,
    create_request,
    reject_snapshot,
    sync_once,
)
from tw_doors_sync.exchange import Exchange, init_exchange, load_state
from tw_doors_sync.report import build_status
from tw_doors_sync.util import (
    format_utc,
    parse_utc,
    pretty_json_bytes,
    strict_json_loads,
    write_json_atomic,
)

DEMO_SOURCE = PACKAGE_ROOT / "demo" / "doors-source"
T0 = "2026-12-17T02:00:00Z"
REQ_T = "2026-12-17T02:00:01Z"
CAP_T = "2026-12-17T02:00:05Z"
SYNC_T = "2026-12-17T02:00:06Z"
ACT_T = "2026-12-17T02:05:00Z"


def plus(iso: str, seconds: float) -> str:
    return format_utc(parse_utc(iso) + dt.timedelta(seconds=seconds))


def clone_config() -> dict:
    return copy.deepcopy(default_config())


class SyncTestCase(unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="tw-doors-sync-test-")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "exchange"
        self.source = DEMO_SOURCE

    # ---- setup helpers -----------------------------------------------------
    def init(self, config: dict | None = None) -> None:
        if config is None:
            init_exchange(self.root, now_iso=T0)
        else:
            cfg_path = self.tmp / "custom-config.json"
            cfg_path.write_bytes(pretty_json_bytes(config))
            init_exchange(self.root, config_path=cfg_path, now_iso=T0)

    def export(
        self,
        request_id: str,
        *,
        mode: str = "pinned-baseline",
        label: str | None = "1.2",
        req_time: str = REQ_T,
        cap: str = CAP_T,
        sync_time: str | None = None,
        by: str = "alice",
        note: str = "",
        levels: list[str] | None = None,
        source: Path | str | None = None,
        fault: str = "none",
        do_sync: bool = True,
        simulate_delay: float = 0.0,
        now: str | None = None,
    ) -> tuple[dict, dict, dict | None]:
        rec = create_request(
            self.root,
            mode=mode,
            label=label,
            requested_by=by,
            note=note,
            levels=levels,
            request_id=request_id,
            now=req_time,
        )
        ag = agent_once(self.root, source=source, now=cap, fault=fault, simulate_delay=simulate_delay, agent_id="test-agent")
        out = sync_once(self.root, now=sync_time or plus(cap, 1)) if do_sync else None
        return rec, ag, out

    # ---- inspection helpers ------------------------------------------------
    def exchange(self) -> Exchange:
        return Exchange(self.root)

    def state(self) -> dict:
        return load_state(Exchange(self.root))

    def status(self, now: str | None = None) -> dict:
        return build_status(self.root, now=now or SYNC_T)

    def audit(self) -> list[dict]:
        path = Exchange(self.root).audit_path
        return [strict_json_loads(line) for line in path.read_bytes().splitlines() if line.strip()]

    def inbox_dirs(self) -> list[Path]:
        inbox = Exchange(self.root).inbox
        return sorted([p for p in inbox.iterdir() if not p.name.startswith(".") and not p.name.endswith(".partial") and p.is_dir()])

    def single_bundle(self) -> Path:
        dirs = self.inbox_dirs()
        self.assertEqual(len(dirs), 1, f"expected one inbox bundle, found {dirs}")
        return dirs[0]

    def manifest(self, bundle: Path) -> dict:
        return strict_json_loads((bundle / "manifest.json").read_bytes())

    def write_manifest(self, bundle: Path, manifest: dict) -> None:
        write_json_atomic(bundle / "manifest.json", manifest)

    def snapshot_copy_to_inbox(self, snapshot_id: str, target_name: str | None = None) -> Path:
        """Redeliver an already archived snapshot bundle byte-for-byte into inbox."""
        src = Exchange(self.root).snapshots / snapshot_id
        dst = Exchange(self.root).inbox / (target_name or snapshot_id)
        shutil.copytree(src, dst, copy_function=shutil.copyfile)
        return dst

    def make_modified_source(self, src_name: str, relpath: str, old: bytes, new: bytes) -> Path:
        """Copy the synthetic demo source and patch one artifact byte string."""
        dest = self.tmp / f"source-{src_name}"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(DEMO_SOURCE, dest)
        target = dest / relpath
        data = target.read_bytes()
        self.assertIn(old, data, "test patch target bytes not found in synthetic source")
        target.write_bytes(data.replace(old, new, 1))
        return dest

    # ---- CLI helper --------------------------------------------------------
    def cli(self, *args: str) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(PACKAGE_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        return subprocess.run(
            [sys.executable, "-m", "tw_doors_sync", "--root", str(self.root), *args],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )


__all__ = [
    "ACT_T",
    "CAP_T",
    "DEMO_SOURCE",
    "PACKAGE_ROOT",
    "PACKAGE_VERSION",
    "REQ_T",
    "SYNC_T",
    "T0",
    "SyncTestCase",
    "clone_config",
    "plus",
]
