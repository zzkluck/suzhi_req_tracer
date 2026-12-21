"""Command-line entry point: ``python3 -m tw_doors_sync --root EXCHANGE <cmd>``."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .agent import DEFAULT_SOURCE_INDEX, FAULTS, agent_once
from .constants import PACKAGE_VERSION, REQ_MODES
from .coordinator import (
    activate_snapshot,
    create_request,
    list_snapshots,
    reject_snapshot,
    show_snapshot,
    sync_once,
)
from .exchange import init_exchange
from .report import build_status, format_status_human
from .util import SyncError, format_utc, now_utc


def _emit_json(obj: object) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    sys.stdout.flush()


def _parse_levels(text: str | None, parser: argparse.ArgumentParser) -> list[str] | None:
    if text is None:
        return None
    parts = [part.strip().upper() for part in text.split(",") if part.strip()]
    if not parts:
        parser.error("--levels must contain at least one role")
    return parts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tw_doors_sync",
        description="TraceWeave DOORS snapshot automation prototype (offline Sync Coordinator + SYNTHETIC agent simulator). "
        "Real Windows DOORS execution is NOT included or verified.",
    )
    parser.add_argument("--root", required=True, help="exchange root directory (queue/inbox/snapshots/state/audit/quarantine)")
    parser.add_argument("--version", action="version", version=f"tw_doors_sync {PACKAGE_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="initialise a fresh exchange root")
    p.add_argument("--config", help="coordinator site config JSON (default: packaged synthetic demo config)")
    p.add_argument("--now", help="injected UTC time for tests/demo")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("request", help="user clicks '立即同步': enqueue an asynchronous export request")
    p.add_argument("--mode", required=True, choices=list(REQ_MODES))
    p.add_argument("--baseline", help="approved baseline label, only for --mode pinned-baseline")
    p.add_argument("--requested-by", required=True)
    p.add_argument("--note", default="")
    p.add_argument("--levels", help="comma-separated roles, e.g. TOP,HLR,LLR,LINKS (default: all configured)")
    p.add_argument("--request-id", help="explicit request id (tests/demo); default: time + random")
    p.add_argument("--now", help="injected UTC time")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("agent", help="SYNTHETIC export-agent simulator (demo/tests only, not real DOORS)")
    p.add_argument("--once", action="store_true", help="process currently queued requests once")
    p.add_argument("--watch", action="store_true", help="simulator loop for tests; polls pending at --interval")
    p.add_argument("--interval", type=float, default=0.25)
    p.add_argument("--max-polls", type=int, default=20)
    p.add_argument("--source", default=str(DEFAULT_SOURCE_INDEX), help="synthetic demo source dir or source-index.json")
    p.add_argument("--simulate-delay", type=float, default=0.0, help="seconds; simulation only")
    p.add_argument("--fault", choices=list(FAULTS), default="none", help="fault injection: timeout/export-failed")
    p.add_argument("--agent-id", default="demo-win-export-01")
    p.add_argument("--now", help="injected UTC time")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("sync", help="platform watcher: ingest outbox, verify inbox bundles, stage snapshots")
    p.add_argument("--once", action="store_true", help="single pass (default and only mode)")
    p.add_argument("--now", help="injected UTC time")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("watch", help="platform watcher loop: poll until something arrives or --timeout expires")
    p.add_argument("--once", action="store_true", help="perform exactly one sync pass and exit 0")
    p.add_argument("--interval", type=float, default=1.0)
    p.add_argument("--timeout", type=float, default=30.0)
    p.add_argument("--now", help="injected fixed UTC time for determinstic tests")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("status", help="sync-center status projection (active/staged/requests/freshness)")
    p.add_argument("--json", action="store_true", help="emit status contract JSON (used by UI and demo)")
    p.add_argument("--now", help="injected UTC time used for freshness, never stored")
    p.add_argument("--recent", type=int, default=20)

    p = sub.add_parser("list", help="list verified snapshots (staged/active/superseded/rejected)")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("show", help="show one verified snapshot registry record")
    p.add_argument("--snapshot", required=True)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("activate", help="authorised reviewer activates a verified staged snapshot as evidence baseline")
    p.add_argument("--snapshot", required=True)
    p.add_argument("--actor", required=True)
    p.add_argument("--note", default="")
    p.add_argument("--allow-downgrade", action="store_true", help="explicitly allow activating an older generation/capture (audited)")
    p.add_argument("--allow-working-preview", action="store_true", help="set only the separate working_preview pointer; never replaces active evidence")
    p.add_argument("--now", help="injected UTC time")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("reject", help="reviewer rejects a staged candidate; immutable bytes stay archived, never activatable")
    p.add_argument("--snapshot", required=True)
    p.add_argument("--actor", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--now")
    p.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root = Path(args.root).expanduser()
    as_json = bool(getattr(args, "json", False))
    try:
        if args.command == "init":
            out = init_exchange(root, config_path=Path(args.config).expanduser() if args.config else None, now_iso=format_utc(now_utc(args.now)))
            if as_json:
                _emit_json(out)
            else:
                print(f"initialised exchange {out['exchange_root']} at {out['now']} (mode=simulation default config unless --config)")
            return 0
        if args.command == "request":
            levels = _parse_levels(args.levels, parser) if hasattr(args, "levels") else None
            out = create_request(root, mode=args.mode, label=args.baseline, requested_by=args.requested_by, note=args.note, levels=levels, request_id=args.request_id, now=args.now)
            if as_json:
                _emit_json(out)
            else:
                label = out["baseline"].get("label") or out["baseline"]["mode"]
                print(f"queued {out['request_id']} · baseline={label} · levels={','.join(out['levels'])} · requested_by={out['requested_by']} · 等待 Windows 导出代理")
            return 0
        if args.command == "agent":
            if args.interval <= 0 or args.max_polls <= 0:
                parser.error("--interval and --max-polls must be positive")
            if args.watch:
                for poll in range(args.max_polls):
                    out = agent_once(root, source=args.source, now=args.now, simulate_delay=args.simulate_delay, fault=args.fault, agent_id=args.agent_id)
                    if out["exported"] or out["failed"] or poll == args.max_polls - 1:
                        break
                    time.sleep(args.interval)
            else:
                out = agent_once(root, source=args.source, now=args.now, simulate_delay=args.simulate_delay, fault=args.fault, agent_id=args.agent_id)
            if as_json:
                _emit_json(out)
            else:
                print(f"SYNTHETIC agent {out['agent_id']} @ {out['at_utc']}: exported={len(out['exported'])} failed={len(out['failed'])} skipped={len(out['skipped'])} (not real DOORS)")
            return 0
        if args.command == "sync":
            out = sync_once(root, now=args.now)
            if as_json:
                _emit_json(out)
            else:
                print(
                    f"sync {out['at_utc']}: verified={len(out['verified'])} duplicates={len(out['duplicates'])} rejected={len(out['rejected'])} "
                    f"ignored_partial={out['ignored_partial']} ignored_incomplete={out['ignored_incomplete']} timed_out={len(out['timed_out'])}"
                )
                for item in out["rejected"]:
                    print(f"  REJECTED {item['bundle']}: {','.join(item['codes'])} → quarantine {item['quarantine_id']}")
                for item in out["verified"]:
                    print(f"  VERIFIED {item['snapshot_id']} (staged awaiting reviewer activation)")
            return 0
        if args.command == "watch":
            if args.interval <= 0 or args.timeout <= 0:
                parser.error("--interval and --timeout must be positive")
            if args.once:
                out = sync_once(root, now=args.now)
                if as_json:
                    _emit_json(out)
                else:
                    print(f"watch --once {out['at_utc']}: verified={len(out['verified'])} rejected={len(out['rejected'])} ignored_partial={out['ignored_partial']}")
                return 0
            deadline = time.monotonic() + args.timeout
            last: dict = {}
            while True:
                out = sync_once(root, now=args.now)
                last = out
                arrived = bool(out["verified"] or out["duplicates"] or out["rejected"])
                if arrived or time.monotonic() >= deadline:
                    break
                time.sleep(min(args.interval, max(0.0, deadline - time.monotonic())))
            if as_json:
                _emit_json(out)
            else:
                print(f"watch {out['at_utc']}: verified={len(out['verified'])} rejected={len(out['rejected'])} duplicates={len(out['duplicates'])}")
            return 0 if (out["verified"] or out["rejected"] or out["duplicates"]) else 4
        if args.command == "status":
            payload = build_status(root, now=args.now, recent_limit=max(1, args.recent))
            if as_json:
                _emit_json(payload)
            else:
                print(format_status_human(payload))
            return 0
        if args.command == "list":
            rows = list_snapshots(root)
            if as_json:
                _emit_json({"snapshots": rows})
            else:
                for row in rows:
                    print(f"{row['snapshot_id']} · {row['lifecycle']} · {row['baseline'].get('resolved')} · captured {row['captured_at_utc']} · manifest {row['manifest_sha256']}")
                if not rows:
                    print("no verified snapshots")
            return 0
        if args.command == "show":
            rec = show_snapshot(root, args.snapshot)
            if as_json:
                _emit_json(rec)
            else:
                print(f"snapshot {rec['snapshot_id']} · lifecycle={rec['lifecycle']} · baseline={rec['baseline'].get('resolved')} · manifest_sha256={rec['manifest_sha256']}")
                print(f"  captured_at {rec['captured_at_utc']} · verified_at {rec['verified_at_utc']} · request {rec['request_id']}")
                for module in rec["modules"]:
                    for artifact in module["artifacts"]:
                        print(f"  {module['role']:<5} {artifact['filename']:<18} bytes={artifact['bytes']} rows={artifact['data_rows']} sha256={artifact['sha256']}")
            return 0
        if args.command == "activate":
            out = activate_snapshot(
                root,
                snapshot_id=args.snapshot,
                actor=args.actor,
                note=args.note,
                allow_downgrade=args.allow_downgrade,
                allow_working_preview=args.allow_working_preview,
                now=args.now,
            )
            if as_json:
                _emit_json(out)
            else:
                print(f"{out['status']}: {out['snapshot_id']} · actor={args.actor}" + (f" · previous={out.get('previous_snapshot_id')}" if out.get("previous_snapshot_id") else ""))
            return 0
        if args.command == "reject":
            out = reject_snapshot(root, snapshot_id=args.snapshot, actor=args.actor, reason=args.reason, now=args.now)
            if as_json:
                _emit_json(out)
            else:
                print(f"{out['status']}: {out['snapshot_id']} · reviewed_by={args.actor} (bytes stay archived; not activatable)")
            return 0
    except SyncError as exc:
        if as_json:
            sys.stderr.write(json.dumps(exc.as_dict(), ensure_ascii=False, sort_keys=True) + "\n")
        else:
            sys.stderr.write(f"ERROR [{exc.code}] {exc.message}\n")
        return exc.exit_code
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
