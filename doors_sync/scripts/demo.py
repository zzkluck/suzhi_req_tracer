#!/usr/bin/env python3
"""Deterministic end-to-end demo of the SYNTHETIC exchange protocol.

Every step invokes the real package CLI through ``python3 -m tw_doors_sync``
with an injected fixed clock and explicit request IDs, so repeated runs produce
byte-identical status/audit/state outputs.  No DOORS client is launched.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
PACKAGE_ROOT = SCRIPTS.parent
BUILD = PACKAGE_ROOT / "build" / "demo"
EXCHANGE = BUILD / "exchange"
EVIDENCE = BUILD / "evidence"
COMMAND_LOG = BUILD / "command-log.txt"


class Demo:
    def __init__(self) -> None:
        self.log: list[str] = []
        self.record: list[dict] = []
        self.env = dict(os.environ)
        self.env["PYTHONPATH"] = str(PACKAGE_ROOT) + (os.pathsep + self.env["PYTHONPATH"] if self.env.get("PYTHONPATH") else "")

    def cli(self, step: str, *args: str, expect: int = 0) -> tuple[dict | None, dict | None]:
        cmd = [sys.executable, "-m", "tw_doors_sync", "--root", str(EXCHANGE), *args]
        shown = "python3 -m tw_doors_sync --root <exchange> " + " ".join(args)
        proc = subprocess.run(cmd, capture_output=True, text=True, env=self.env, timeout=60)
        self.log.append(f"### {step}\n$ {shown}\n[exit {proc.returncode}]\n{proc.stdout}{proc.stderr}")
        if proc.returncode != expect:
            raise SystemExit(f"demo step {step!r} returned {proc.returncode}, expected {expect}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")
        out_obj = err_obj = None
        if "--json" in args and proc.stdout.strip():
            out_obj = json.loads(proc.stdout)
        if proc.stderr.strip().startswith("{"):
            err_obj = json.loads(proc.stderr)
        self.record.append({"step": step, "args": list(args), "exit": proc.returncode})
        return out_obj, err_obj

    def status_file(self, name: str, now: str) -> dict:
        out, _ = self.cli(f"status -> {name}", "status", "--json", "--now", now)
        assert out is not None
        data = (json.dumps(out, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        (EVIDENCE / name).write_bytes(data)
        return out


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    # Guard: only ever clean the known build/demo directory inside this package.
    if BUILD.resolve() != (PACKAGE_ROOT / "build" / "demo").resolve():
        raise SystemExit("refusing to clean unexpected build path")
    if BUILD.exists():
        shutil.rmtree(BUILD)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    demo = Demo()

    t_init = "2026-12-17T02:00:00Z"
    demo.cli("1. init exchange (simulation config)", "init", "--now", t_init, "--json")
    s0 = demo.status_file("status-00-initial.json", "2026-12-17T02:00:00Z")

    # --- Baseline 1.2: request -> synthetic export -> watcher verify -> reviewer activate
    demo.cli("2. user clicks 立即同步: pinned approved baseline 1.2", "request", "--mode", "pinned-baseline", "--baseline", "1.2", "--requested-by", "alice", "--note", "M1 证据基线：已批准的 1.2", "--request-id", "req-demo-0001", "--now", "2026-12-17T02:00:01Z", "--json")
    s1 = demo.status_file("status-01-queued.json", "2026-12-17T02:00:02Z")
    demo.cli("3. SYNTHETIC Windows export agent picks queued request (simulated DOORS export)", "agent", "--once", "--now", "2026-12-17T02:00:05Z", "--json")
    demo.cli("4. platform watcher verifies bundle and stages snapshot", "sync", "--once", "--now", "2026-12-17T02:00:06Z", "--json")
    s2 = demo.status_file("status-02-staged-1.2.json", "2026-12-17T02:00:07Z")
    demo.cli("5. reviewer activates staged baseline 1.2 as active evidence", "activate", "--snapshot", "snap-demo-0001", "--actor", "quality-reviewer", "--note", "CCB 评审记录 demo-approval-001（合成）", "--now", "2026-12-17T02:05:00Z", "--json")
    s3 = demo.status_file("status-03-active-1.2.json", "2026-12-17T02:05:01Z")

    # --- "Latest approved" resolves to 1.3 on the export station; platform still stages only
    demo.cli("6. scheduled request: latest-approved baseline", "request", "--mode", "latest-approved", "--requested-by", "bob", "--note", "日构建定时同步（演示）：只拉取最新已批准基线", "--request-id", "req-demo-0002", "--now", "2026-12-17T02:06:00Z", "--json")
    demo.cli("7. SYNTHETIC export agent resolves latest-approved to 1.3 and exports", "agent", "--once", "--now", "2026-12-17T02:06:05Z", "--json")
    demo.cli("8. platform watcher verifies and stages 1.3; active still 1.2", "sync", "--once", "--now", "2026-12-17T02:06:06Z", "--json")
    s4 = demo.status_file("status-04-staged-1.3.json", "2026-12-17T02:06:07Z")
    demo.cli("9. reviewer activates 1.3; old active becomes superseded archive", "activate", "--snapshot", "snap-demo-0002", "--actor", "quality-reviewer", "--note", "批准 1.3 成为新证据基线（合成评审）", "--now", "2026-12-17T02:10:00Z", "--json")
    s5 = demo.status_file("status-05-active-1.3.json", "2026-12-17T02:10:01Z")

    # --- Explicit working preview: CURRENT is never approved and never replaces active
    demo.cli("10. explicit working-preview request (CURRENT)", "request", "--mode", "working-preview", "--requested-by", "analyst", "--note", "查看 CURRENT 工作版，仅预览", "--request-id", "req-demo-0003", "--now", "2026-12-17T02:11:00Z", "--json")
    demo.cli("11. SYNTHETIC export agent exports CURRENT as working-preview", "agent", "--once", "--now", "2026-12-17T02:11:04Z", "--json")
    demo.cli("12. platform watcher stages working preview as unapproved", "sync", "--once", "--now", "2026-12-17T02:11:05Z", "--json")
    s6 = demo.status_file("status-06-preview-staged.json", "2026-12-17T02:11:06Z")
    demo.cli("13. analyst explicitly selects working preview (separate pointer only; active unchanged)", "activate", "--snapshot", "snap-demo-0003", "--actor", "analyst", "--note", "显式选择查看工作预览，不改 active 证据基线", "--allow-working-preview", "--now", "2026-12-17T02:13:00Z", "--json")

    # --- Safety refusal demo: old snapshot cannot overwrite newer active without explicit flag
    _, refused = demo.cli(
        "14. safety check: activating old 1.2 is refused (expected exit 4, state unchanged)",
        "activate",
        "--snapshot",
        "snap-demo-0001",
        "--actor",
        "quality-reviewer",
        "--note",
        "试图无标志回退（演示应被拒绝）",
        "--now",
        "2026-12-17T02:14:00Z",
        "--json",
        expect=4,
    )
    (EVIDENCE / "activate-old-1.2-refused.json").write_bytes((json.dumps(refused, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    final = demo.status_file("status-07-final.json", "2026-12-17T02:15:00Z")
    # Canonical final status artifact + copy of append-only audit for reviewers.
    shutil.copyfile(EVIDENCE / "status-07-final.json", BUILD / "status.json")
    shutil.copyfile(EXCHANGE / "audit.jsonl", BUILD / "audit.jsonl")
    COMMAND_LOG.write_text("\n".join(demo.log) + "\n", encoding="utf-8")

    # Assertions make the demo self-verifying.
    assert s0["active"] is None and s0["staged"] == []
    assert s1["active"] is None and s1["requests"]["recent"][0]["status"] == "queued"
    assert s2["active"] is None and [s["snapshot_id"] for s in s2["staged"]] == ["snap-demo-0001"]
    assert s2["staged"][0]["baseline"]["resolved"] == "1.2" and s2["staged"][0]["baseline"]["approved"] is True
    assert s3["active"]["snapshot_id"] == "snap-demo-0001"
    assert s4["active"]["snapshot_id"] == "snap-demo-0001"
    assert [s["snapshot_id"] for s in s4["staged"]] == ["snap-demo-0002"]
    assert s4["staged"][0]["baseline"]["resolved"] == "1.3" and s4["staged"][0]["diff"]["against_snapshot_id"] == "snap-demo-0001"
    assert s5["active"]["snapshot_id"] == "snap-demo-0002" and s5["staged"] == []
    assert s6["active"]["snapshot_id"] == "snap-demo-0002"
    assert s6["working_preview"] is None
    assert [s["snapshot_id"] for s in s6["staged"]] == ["snap-demo-0003"]
    assert s6["staged"][0]["is_working_preview"] is True and s6["staged"][0]["is_evidence_eligible"] is False
    assert final["active"]["snapshot_id"] == "snap-demo-0002" and final["active"]["baseline"]["resolved"] == "1.3"
    assert final["working_preview"]["snapshot_id"] == "snap-demo-0003" and final["working_preview"]["baseline"]["approved"] is False
    assert final["working_preview"]["freshness"] == "fresh"
    assert final["staged"] == []
    assert final["freshness"]["state"] == "fresh" and final["freshness"]["stale"] is False
    assert final["realtime"] is False and final["source"]["exchange_mode"] == "simulation"
    assert refused is not None and refused["error"] == "DOWNGRADE_REFUSED"
    assert session_snapshot_count(final) == 3
    assert final["requests"]["counts"]["verified"] == 3
    assert final["requests"]["counts"]["failed"] == 0 and final["requests"]["counts"]["rejected"] == 0
    assert all(s["export_agent"]["simulated"] is True for s in [final["active"], final["working_preview"]])

    audit_events = [json.loads(line) for line in (BUILD / "audit.jsonl").read_text(encoding="utf-8").splitlines() if line]
    assert [e["seq"] for e in audit_events] == list(range(1, len(audit_events) + 1))
    final_hashes = {}
    for ev in audit_events:
        if ev["event"] == "snapshot_activated":
            final_hashes[ev["data"]["snapshot_id"]] = ev["data"]["manifest_sha256"]
    assert len(final_hashes) == 2
    demo_state = json.loads((EXCHANGE / "state.json").read_text(encoding="utf-8"))
    all_snapshot_hashes = {sid: rec["manifest_sha256"] for sid, rec in sorted(demo_state["snapshots"].items())}
    assert set(all_snapshot_hashes) == {"snap-demo-0001", "snap-demo-0002", "snap-demo-0003"}

    summary = {
        "demo_schema": "traceweave.doors.sync.demo_result.v1",
        "simulated": True,
        "warning": "All data and the export agent in this demo are SYNTHETIC. No Windows DOORS client was run. doors_sync/windows/ExportAgent.ps1 is TEMPLATE_UNVERIFIED.",
        "fixed_clock_utc": [t_init, "2026-12-17T02:15:00Z"],
        "commands_run": len(demo.record),
        "status_files": sorted(p.name for p in EVIDENCE.glob("status-*.json")),
        "final_status": {
            "path": "status.json",
            "sha256": sha256_file(BUILD / "status.json"),
            "active_snapshot_id": final["active"]["snapshot_id"],
            "active_baseline": final["active"]["baseline"]["resolved"],
            "working_preview_snapshot_id": final["working_preview"]["snapshot_id"],
            "freshness": final["freshness"],
        },
        "audit": {"path": "audit.jsonl", "sha256": sha256_file(BUILD / "audit.jsonl"), "events": len(audit_events), "head_seq": audit_events[-1]["seq"]},
        "activated_snapshot_manifest_sha256": final_hashes,
        "all_snapshot_manifest_sha256": all_snapshot_hashes,
        "safety_refusal_recorded": "evidence/activate-old-1.2-refused.json",
        "command_log": "command-log.txt",
        "note": "Deterministic: fixed injected clock and explicit request IDs produce identical status/audit on every run. Real clock mode is used only when --now is omitted.",
    }
    (BUILD / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(f"demo OK · {len(demo.record)} CLI calls · final active {final['active']['snapshot_id']} ({final['active']['baseline']['resolved']}) · staging cleared · working preview {final['working_preview']['snapshot_id']}")
    print(f"status  {BUILD / 'status.json'} sha256={summary['final_status']['sha256']}")
    print(f"audit   {BUILD / 'audit.jsonl'} sha256={summary['audit']['sha256']} events={len(audit_events)}")
    return 0


def session_snapshot_count(status: dict) -> int:
    return int(status["snapshots_total"])


if __name__ == "__main__":
    raise SystemExit(main())
