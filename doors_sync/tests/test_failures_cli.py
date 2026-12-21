"""Failures, timeouts, CLI exit codes, watcher loop, utility robustness."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

from _support import ACT_T, CAP_T, PACKAGE_ROOT, REQ_T, SYNC_T, T0, SyncTestCase, clone_config, plus
from tw_doors_sync.agent import agent_once
from tw_doors_sync.coordinator import activate_snapshot, create_request, sync_once
from tw_doors_sync.exchange import Exchange, init_exchange, load_state
from tw_doors_sync.util import (
    ManifestError,
    SyncError,
    file_lock,
    pretty_json_bytes,
    strict_json_loads,
    write_atomic,
)


class FailureAndTimeoutTests(SyncTestCase):
    def test_platform_timeout_reported_and_agent_never_picks_timed_out_request(self):
        cfg = clone_config()
        cfg["request_timeout_seconds"] = 60
        self.init(cfg)
        create_request(self.root, mode="pinned-baseline", label="1.2", requested_by="alice", request_id="req-timeout-0001", now=REQ_T)
        out = sync_once(self.root, now=plus(REQ_T, 61))
        self.assertEqual(out["timed_out"], ["req-timeout-0001"])
        self.assertEqual(out["verified"], [])
        st = self.state()
        rec = st["requests"]["req-timeout-0001"]
        self.assertEqual(rec["status"], "timeout")
        self.assertEqual(rec["error"]["code"], "PLATFORM_REQUEST_TIMEOUT")
        self.assertEqual(rec["error"]["source"], "coordinator")
        self.assertEqual(rec["status_history"][-1]["status"], "timeout")
        self.assertEqual(self.audit()[-1]["event"], "request_timeout")
        pending = strict_json_loads(Exchange(self.root).pending.read_bytes())
        self.assertEqual(pending["requests"], [])
        ag = agent_once(self.root, now=plus(REQ_T, 62))
        self.assertEqual(ag["exported"], [])
        self.assertEqual(self.state()["snapshots"], {})
        status = self.status(plus(REQ_T, 63))
        self.assertEqual(status["requests"]["recent"][0]["status"], "timeout")
        self.assertEqual(status["requests"]["recent"][0]["next_action_code"], "PLATFORM_REQUEST_TIMEOUT")
        self.assertIn("策略时限", status["requests"]["recent"][0]["next_step"])
        self.assertEqual(status["last_failure"]["code"], "PLATFORM_REQUEST_TIMEOUT")
        self.assertEqual(status["last_failure"]["kind"], "request_timeout")

    def test_bundle_arriving_after_request_timeout_is_rejected_as_not_open(self):
        cfg = clone_config()
        cfg["request_timeout_seconds"] = 60
        self.init(cfg)
        create_request(self.root, mode="pinned-baseline", label="1.2", requested_by="alice", request_id="req-late-0001", now=REQ_T)
        out = sync_once(self.root, now=plus(REQ_T, 61))
        self.assertEqual(out["timed_out"], ["req-late-0001"])
        # Produce a technically valid bundle for that request id in an auxiliary
        # exchange, then deliver it after the main request timed out.
        aux = self.tmp / "aux-exchange"
        init_exchange(aux, now_iso=T0)
        create_request(aux, mode="pinned-baseline", label="1.2", requested_by="alice", request_id="req-late-0001", now=REQ_T)
        agent_once(aux, now=plus(REQ_T, 5), agent_id="aux-agent")
        bundle = Exchange(aux).inbox / "snap-late-0001"
        self.assertTrue(bundle.is_dir())
        import shutil

        shutil.copytree(bundle, Exchange(self.root).inbox / bundle.name, copy_function=shutil.copyfile)
        out2 = sync_once(self.root, now=plus(REQ_T, 62))
        self.assertEqual(out2["verified"], [])
        self.assertEqual(len(out2["rejected"]), 1)
        self.assertIn("E_REQUEST_NOT_OPEN", out2["rejected"][0]["codes"])
        st = self.state()
        self.assertEqual(st["snapshots"], {})
        self.assertEqual(st["requests"]["req-late-0001"]["status"], "timeout")

    def test_agent_failure_and_agent_timeout_are_visible_and_terminal(self):
        self.init()
        create_request(self.root, mode="pinned-baseline", label="1.2", requested_by="alice", request_id="req-fail-0001", now=REQ_T)
        ag = agent_once(self.root, now=CAP_T, fault="export-failed", agent_id="test-agent")
        self.assertEqual(ag["failed"][0]["code"], "EXPORT_FAILED")
        self.assertEqual(self.inbox_dirs(), [])
        out = sync_once(self.root, now=SYNC_T)
        self.assertEqual(out["verified"], [])
        self.assertEqual(out["rejected"], [])
        st = self.state()
        rec = st["requests"]["req-fail-0001"]
        self.assertEqual(rec["status"], "failed")
        self.assertEqual(rec["error"]["code"], "EXPORT_FAILED")
        self.assertEqual(self.audit()[-1]["event"], "request_failed")
        self.assertEqual(st["snapshots"], {})
        status = self.status(plus(SYNC_T, 1))
        recent = status["requests"]["recent"][0]
        self.assertEqual(recent["status"], "failed")
        self.assertEqual(recent["next_action_code"], "EXPORT_FAILED")
        self.assertIn("导出站报告失败", recent["next_step"])
        self.assertEqual(status["last_failure"]["code"], "EXPORT_FAILED")
        self.assertEqual(status["last_failure"]["kind"], "request_failed")
        # Agent-reported timeout is a distinct status/code.
        create_request(self.root, mode="pinned-baseline", label="1.2", requested_by="bob", request_id="req-atimeout-0001", now=plus(SYNC_T, 5))
        agent_once(self.root, now=plus(SYNC_T, 10), fault="timeout", agent_id="test-agent")
        out = sync_once(self.root, now=plus(SYNC_T, 11))
        rec = self.state()["requests"]["req-atimeout-0001"]
        self.assertEqual(rec["status"], "timeout")
        self.assertEqual(rec["error"]["code"], "EXPORT_TIMEOUT")
        self.assertEqual(self.audit()[-1]["event"], "request_timeout")
        status = self.status(plus(SYNC_T, 12))
        self.assertEqual(status["last_failure"]["code"], "EXPORT_TIMEOUT")
        self.assertIn("超时", status["last_failure"]["next_step"])
        # A subsequent healthy request still works; failures did not poison the queue.
        create_request(self.root, mode="pinned-baseline", label="1.2", requested_by="alice", request_id="req-after-0001", now=plus(SYNC_T, 20))
        agent_once(self.root, now=plus(SYNC_T, 25), agent_id="test-agent")
        out = sync_once(self.root, now=plus(SYNC_T, 26))
        self.assertEqual([x["snapshot_id"] for x in out["verified"]], ["snap-after-0001"])

    def test_agent_refuses_to_fall_back_to_current_when_pinned_baseline_unavailable(self):
        self.init()
        src = self.tmp / "source-no-12"
        import shutil

        shutil.copytree(self.source, src)
        idx = strict_json_loads((src / "source-index.json").read_bytes())
        idx["baselines"]["1.2"]["approved"] = False
        (src / "source-index.json").write_bytes(pretty_json_bytes(idx))
        create_request(self.root, mode="pinned-baseline", label="1.2", requested_by="alice", request_id="req-no-baseline-0001", now=REQ_T)
        ag = agent_once(self.root, source=src, now=CAP_T, agent_id="test-agent")
        self.assertEqual(ag["failed"][0]["code"], "BASELINE_NOT_AVAILABLE")
        self.assertEqual(self.inbox_dirs(), [])
        sync_once(self.root, now=SYNC_T)
        st = self.state()
        self.assertEqual(st["snapshots"], {})
        rec = st["requests"]["req-no-baseline-0001"]
        self.assertEqual(rec["status"], "failed")
        self.assertEqual(rec["error"]["code"], "BASELINE_NOT_AVAILABLE")
        self.assertIn("确认基线", self.status(plus(SYNC_T, 1))["last_failure"]["next_step"])

    def test_corrupt_state_and_uninitialised_exchange_are_reported(self):
        with self.assertRaises(SyncError) as ctx:
            self.status(T0)
        self.assertEqual(ctx.exception.code, "NOT_INITIALIZED")
        self.init()
        Exchange(self.root).state_path.write_bytes(b"{not-json")
        for call in (
            lambda: sync_once(self.root, now=SYNC_T),
            lambda: create_request(self.root, mode="latest-approved", requested_by="alice", now=REQ_T),
            lambda: self.status(SYNC_T),
            lambda: activate_snapshot(self.root, snapshot_id="snap-x", actor="reviewer", now=ACT_T),
        ):
            with self.assertRaises(SyncError) as ctx:
                call()
            self.assertEqual(ctx.exception.code, "STATE_CORRUPT")

    def test_file_lock_times_out_and_stale_lock_can_be_reclaimed(self):
        lock = self.tmp / "x.lock"
        with file_lock(lock, timeout=1.0, stale_after=60.0):
            self.assertTrue(lock.exists())
            with self.assertRaises(SyncError) as ctx:
                with file_lock(lock, timeout=0.12, stale_after=60.0):
                    pass
            self.assertEqual(ctx.exception.code, "LOCK_TIMEOUT")
        self.assertFalse(lock.exists())
        lock.write_text("stale", encoding="utf-8")
        old = time.time() - 3600
        os.utime(lock, (old, old))
        with file_lock(lock, timeout=0.5, stale_after=10.0):
            self.assertTrue(lock.exists())
        self.assertFalse(lock.exists())

    def test_strict_json_and_atomic_write_helpers(self):
        for bad in (b'{"a":1,"a":2}', b'{"a":NaN}', b'\xef\xbb\xbf{"a":1}', b"[] trailing", b"\xff"):
            with self.subTest(bad=bad):
                with self.assertRaises(ManifestError):
                    strict_json_loads(bad)
        self.assertEqual(strict_json_loads(b'{"a":[1,2,3]}'), {"a": [1, 2, 3]})
        target = self.tmp / "atomic.json"
        write_atomic(target, b'{"v":1}\n')
        write_atomic(target, b'{"v":2}\n')
        self.assertEqual(target.read_bytes(), b'{"v":2}\n')
        leftovers = [p.name for p in self.tmp.iterdir() if p.name.endswith(".partial")]
        self.assertEqual(leftovers, [])


class CliTests(SyncTestCase):
    def test_cli_end_to_end_json_contract_and_exit_codes(self):
        before = self.cli("status", "--json")
        self.assertEqual(before.returncode, 3)
        self.assertEqual(json.loads(before.stderr)["error"], "NOT_INITIALIZED")
        r = self.cli("init", "--now", T0, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(json.loads(r.stdout)["ok"])
        r = self.cli("request", "--mode", "pinned-baseline", "--baseline", "1.2", "--requested-by", "alice", "--note", "cli smoke", "--request-id", "req-cli-0001", "--now", REQ_T, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["status"], "queued")
        r = self.cli("status", "--json", "--now", plus(REQ_T, 1))
        self.assertEqual(r.returncode, 0, r.stderr)
        status = json.loads(r.stdout)
        self.assertEqual(status["status_schema"], "traceweave.doors.sync.status.v1")
        self.assertIsNone(status["active"])
        self.assertEqual(status["requests"]["recent"][0]["status"], "queued")
        self.assertEqual(status["requests"]["recent"][0]["next_action_code"], "WAIT_FOR_WINDOWS_EXPORT_AGENT")
        self.assertIn("等待 Windows 导出代理", status["requests"]["recent"][0]["next_step"])
        r = self.cli("agent", "--once", "--now", CAP_T, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        agent_out = json.loads(r.stdout)
        self.assertTrue(agent_out["simulated"])
        self.assertEqual(agent_out["exported"][0]["snapshot_id"], "snap-cli-0001")
        r = self.cli("sync", "--once", "--now", SYNC_T, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["verified"][0]["snapshot_id"], "snap-cli-0001")
        human = self.cli("status", "--now", plus(SYNC_T, 1))
        self.assertEqual(human.returncode, 0, human.stderr)
        self.assertIn("staged 候选", human.stdout)
        self.assertIn("当前 active 证据基线：无", human.stdout)
        self.assertIn("非实时", human.stdout)
        # Activating an unknown snapshot is refused with exit 3 and a typed error.
        r = self.cli("activate", "--snapshot", "snap-unknown-9999", "--actor", "reviewer", "--now", ACT_T, "--json")
        self.assertEqual(r.returncode, 3)
        self.assertEqual(json.loads(r.stderr)["error"], "SNAPSHOT_NOT_FOUND")
        r = self.cli("activate", "--snapshot", "snap-cli-0001", "--actor", "quality-reviewer", "--note", "approved in review", "--now", ACT_T, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["status"], "activated")
        r = self.cli("status", "--json", "--now", plus(ACT_T, 1))
        status = json.loads(r.stdout)
        self.assertEqual(status["active"]["snapshot_id"], "snap-cli-0001")
        self.assertEqual(status["freshness"]["state"], "fresh")
        self.assertEqual(status["requests"]["recent"][0]["next_action_code"], "ACTIVATED_AS_ACTIVE")
        r = self.cli("list", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([s["lifecycle"] for s in json.loads(r.stdout)["snapshots"]], ["active"])
        r = self.cli("show", "--snapshot", "snap-cli-0001", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["manifest_sha256"], status["active"]["manifest_sha256"])
        r = self.cli("reject", "--snapshot", "snap-cli-0001", "--actor", "reviewer", "--reason", "should fail", "--now", plus(ACT_T, 2), "--json")
        self.assertEqual(r.returncode, 3)
        self.assertEqual(json.loads(r.stderr)["error"], "SNAPSHOT_NOT_STAGED")

    def test_cli_downgrade_exit_code_4_and_audited_override(self):
        self.init()
        # Create old then new staged candidates via API, activate new.
        self.export("req-old-0001", mode="pinned-baseline", label="1.2", req_time=REQ_T, cap=CAP_T, sync_time=SYNC_T)
        self.export("req-new-0001", mode="latest-approved", label=None, req_time=plus(SYNC_T, 5), cap=plus(CAP_T, 30), sync_time=plus(CAP_T, 31))
        activate_snapshot(self.root, snapshot_id="snap-new-0001", actor="reviewer", now=ACT_T)
        r = self.cli("activate", "--snapshot", "snap-old-0001", "--actor", "reviewer", "--now", plus(ACT_T, 10), "--json")
        self.assertEqual(r.returncode, 4)
        err = json.loads(r.stderr)
        self.assertEqual(err["error"], "DOWNGRADE_REFUSED")
        self.assertEqual(set(err["details"]["reasons"]), {"BASELINE_GENERATION_OLDER", "CAPTURED_AT_OLDER"})
        self.assertEqual(self.state()["active_snapshot_id"], "snap-new-0001")
        r = self.cli("activate", "--snapshot", "snap-old-0001", "--actor", "reviewer", "--note", "incident rollback", "--allow-downgrade", "--now", plus(ACT_T, 20), "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["status"], "activated")
        self.assertEqual(self.state()["active_snapshot_id"], "snap-old-0001")
        self.assertTrue(self.audit()[-1]["data"]["allow_downgrade"])

    def test_cli_watch_once_and_polling_loop(self):
        self.init()
        r = self.cli("watch", "--once", "--now", SYNC_T, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["verified"], [])
        # Empty inbox: loop times out with exit 4 and still emits a summary.
        r = self.cli("watch", "--interval", "0.05", "--timeout", "0.25", "--json")
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertEqual(json.loads(r.stdout)["verified"], [])
        # Real-clock request; the loop should pick up the bundle published by an
        # agent running concurrently and return 0 well before its 5 s timeout.
        create_request(self.root, mode="pinned-baseline", label="1.2", requested_by="alice", request_id="req-watch-0001")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(PACKAGE_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        proc = subprocess.Popen(
            [sys.executable, "-m", "tw_doors_sync", "--root", str(self.root), "watch", "--interval", "0.05", "--timeout", "5", "--json"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        time.sleep(0.25)
        agent_once(self.root, agent_id="watch-test-agent")
        stdout, stderr = proc.communicate(timeout=15)
        self.assertEqual(proc.returncode, 0, stderr)
        out = json.loads(stdout)
        self.assertEqual([x["snapshot_id"] for x in out["verified"]], ["snap-watch-0001"])
        self.assertEqual(self.state()["requests"]["req-watch-0001"]["status"], "verified")


if __name__ == "__main__":
    unittest.main()
