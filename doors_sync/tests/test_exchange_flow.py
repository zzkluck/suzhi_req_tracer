"""Happy-path, approval boundary, idempotency and determinism tests."""

from __future__ import annotations

import hashlib
import json
import unittest

from _support import (
    ACT_T,
    CAP_T,
    REQ_T,
    SYNC_T,
    T0,
    SyncTestCase,
    clone_config,
    plus,
)
from tw_doors_sync.agent import agent_once
from tw_doors_sync.coordinator import activate_snapshot, create_request, reject_snapshot, sync_once
from tw_doors_sync.exchange import Exchange, init_exchange, request_wire
from tw_doors_sync.report import build_status
from tw_doors_sync.util import ManifestError, SyncError, parse_utc, pretty_json_bytes, sha256_hex, strict_json_loads


def _tree_digest(directory) -> dict[str, str]:
    from pathlib import Path

    base = Path(directory)
    return {str(p.relative_to(base)): sha256_hex(p.read_bytes()) for p in sorted(base.rglob("*")) if p.is_file()}


class InitAndRequestTests(SyncTestCase):
    def test_init_creates_layout_and_meta(self):
        self.init()
        ex = Exchange(self.root)
        for path in (
            ex.queue_requests,
            ex.inbox,
            ex.snapshots,
            ex.quarantine,
            ex.outbox_results,
            ex.outbox_progress,
            ex.agent_dir,
            ex.pending,
            ex.state_path,
            ex.audit_path,
            ex.config_path,
        ):
            self.assertTrue(path.exists(), f"missing {path}")
        state = self.state()
        self.assertEqual(state["state_schema"], "traceweave.doors.sync.state.v1")
        self.assertEqual(state["active_snapshot_id"], None)
        self.assertEqual(state["working_preview_snapshot_id"], None)
        self.assertEqual(state["snapshots"], {})
        self.assertEqual(state["requests"], {})
        self.assertEqual(state["audit_seq"], 1)
        events = self.audit()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["seq"], 1)
        self.assertEqual(events[0]["event"], "exchange_initialized")
        pending = strict_json_loads(ex.pending.read_bytes())
        self.assertEqual(pending["pending_schema"], "traceweave.doors.sync.pending.v1")
        self.assertEqual(pending["requests"], [])
        status = self.status(T0)
        self.assertEqual(status["active"], None)
        self.assertEqual(status["staged"], [])
        self.assertEqual(status["freshness"]["state"], "no_active")
        self.assertFalse(status["realtime"])

    def test_init_refuses_to_overwrite_existing_exchange(self):
        self.init()
        before_state = Exchange(self.root).state_path.read_bytes()
        before_audit = Exchange(self.root).audit_path.read_bytes()
        with self.assertRaises(SyncError) as ctx:
            init_exchange(self.root, now_iso=ACT_T)
        self.assertEqual(ctx.exception.code, "ALREADY_INITIALIZED")
        self.assertEqual(Exchange(self.root).state_path.read_bytes(), before_state)
        self.assertEqual(Exchange(self.root).audit_path.read_bytes(), before_audit)

    def test_request_queues_identical_wire_file_and_pending_entry(self):
        self.init()
        rec = create_request(self.root, mode="pinned-baseline", label="1.2", requested_by="alice", note="milestone M1", request_id="req-test-0001", now=REQ_T)
        self.assertEqual(rec["status"], "queued")
        self.assertEqual(rec["baseline"], {"mode": "pinned-baseline", "label": "1.2"})
        self.assertEqual(rec["levels"], ["TOP", "HLR", "LLR", "LINKS"])
        state = self.state()
        self.assertIn("req-test-0001", state["requests"])
        wire = strict_json_loads((Exchange(self.root).queue_requests / "req-test-0001.json").read_bytes())
        self.assertEqual(wire, request_wire(rec))
        self.assertEqual(wire["request_schema"], "traceweave.doors.sync.request.v1")
        pending = strict_json_loads(Exchange(self.root).pending.read_bytes())
        self.assertEqual([r["request_id"] for r in pending["requests"]], ["req-test-0001"])
        self.assertEqual(pending["requests"][0]["status"], "queued")
        self.assertEqual(self.audit()[-1]["event"], "request_created")
        self.assertEqual(self.audit()[-1]["actor"], "alice")
        self.assertEqual(state["snapshots"], {})
        # No temporary files remain in the queue after atomic writes.
        self.assertEqual([p.name for p in Exchange(self.root).queue_requests.iterdir()], ["req-test-0001.json"])

    def test_request_default_ids_are_unique_and_time_prefixed(self):
        self.init()
        a = create_request(self.root, mode="pinned-baseline", label="1.2", requested_by="alice", now=REQ_T)
        b = create_request(self.root, mode="latest-approved", requested_by="bob", now=REQ_T)
        self.assertNotEqual(a["request_id"], b["request_id"])
        self.assertTrue(a["request_id"].startswith("req-20261217T020001Z-"))
        self.assertEqual(len(a["request_id"]), len("req-20261217T020001Z-") + 8)
        self.assertEqual(len(self.state()["requests"]), 2)

    def test_request_validation_errors_are_typed_and_leave_state_unchanged(self):
        self.init()
        base = self.state()
        cases = [
            ("invalid mode", dict(mode="bogus", label=None, requested_by="alice"), "INVALID_BASELINE_MODE"),
            ("unapproved pinned", dict(mode="pinned-baseline", label="9.9", requested_by="alice"), "BASELINE_NOT_APPROVED"),
            ("CURRENT pinned", dict(mode="pinned-baseline", label="CURRENT", requested_by="alice"), "INVALID_BASELINE"),
            ("missing label", dict(mode="pinned-baseline", label=None, requested_by="alice"), "INVALID_BASELINE"),
            ("label with latest", dict(mode="latest-approved", label="1.2", requested_by="alice"), "INVALID_BASELINE"),
            ("label with preview", dict(mode="working-preview", label="1.2", requested_by="alice"), "INVALID_BASELINE"),
            ("blank actor", dict(mode="pinned-baseline", label="1.2", requested_by="   "), "INVALID_ACTOR"),
            ("bad level", dict(mode="pinned-baseline", label="1.2", requested_by="alice", levels=["TOP", "BOGUS"]), "INVALID_LEVELS"),
            ("duplicate level", dict(mode="pinned-baseline", label="1.2", requested_by="alice", levels=["TOP", "TOP"]), "INVALID_LEVELS"),
            ("empty levels", dict(mode="pinned-baseline", label="1.2", requested_by="alice", levels=[]), "INVALID_LEVELS"),
            ("control in note", dict(mode="pinned-baseline", label="1.2", requested_by="alice", note="bad\x00note"), "INVALID_NOTE"),
            ("bad request id", dict(mode="pinned-baseline", label="1.2", requested_by="alice", request_id="../evil"), "INVALID_REQUEST_ID"),
        ]
        for name, kwargs, code in cases:
            with self.subTest(name=name):
                with self.assertRaises(SyncError) as ctx:
                    create_request(self.root, now=REQ_T, **kwargs)
                self.assertEqual(ctx.exception.code, code)
        self.assertEqual(self.state(), base)
        first = create_request(self.root, mode="pinned-baseline", label="1.2", requested_by="alice", request_id="req-dup-0001", now=REQ_T)
        self.assertEqual(first["status"], "queued")
        with self.assertRaises(SyncError) as ctx:
            create_request(self.root, mode="latest-approved", requested_by="bob", request_id="req-dup-0001", now=REQ_T)
        self.assertEqual(ctx.exception.code, "REQUEST_ID_EXISTS")
        self.assertEqual(len(self.state()["requests"]), 1)


class ApprovalBoundaryTests(SyncTestCase):
    def test_full_flow_stages_first_then_only_reviewer_activation_makes_active(self):
        self.init()
        rec, ag, out = self.export("req-flow-0001", mode="pinned-baseline", label="1.2", by="alice", note="基线 1.2 正式证据")
        self.assertEqual(len(ag["exported"]), 1)
        self.assertTrue(ag["simulated"])
        sid = "snap-flow-0001"
        self.assertEqual(ag["exported"][0]["snapshot_id"], sid)
        self.assertEqual([x["snapshot_id"] for x in out["verified"]], [sid])
        self.assertEqual(out["duplicates"], [])
        self.assertEqual(out["rejected"], [])
        st = self.state()
        self.assertIsNone(st["active_snapshot_id"])
        self.assertEqual(st["snapshots"][sid]["lifecycle"], "staged")
        self.assertEqual(st["snapshots"][sid]["verification_status"], "verified")
        self.assertEqual(st["requests"]["req-flow-0001"]["status"], "verified")
        archive_before = _tree_digest(Exchange(self.root).snapshots / sid)
        status = self.status(SYNC_T)
        self.assertIsNone(status["active"])
        self.assertEqual(status["freshness"]["code"], "NO_ACTIVE_EVIDENCE")
        self.assertEqual(len(status["staged"]), 1)
        cand = status["staged"][0]
        self.assertEqual(cand["snapshot_id"], sid)
        self.assertEqual(cand["baseline"], {"kind": "approved-baseline", "requested": "1.2", "resolved": "1.2", "approved": True, "generation": 1})
        self.assertEqual([m["role"] for m in cand["modules"]], ["TOP", "HLR", "LLR", "LINKS"])
        self.assertTrue(cand["export_agent"]["simulated"])
        self.assertFalse(cand["awaiting_activation"] is False)
        self.assertTrue(cand["awaiting_activation"])
        self.assertEqual(cand["diff"]["against_snapshot_id"], None)
        self.assertEqual(cand["diff"]["summary"], {"changed": 0, "added": 4, "removed": 0, "unchanged": 0})
        self.assertEqual(status["requests"]["counts"]["verified"], 1)
        self.assertEqual(status["requests"]["recent"][0]["next_action_code"], "AWAITING_REVIEWER_ACTIVATION")
        self.assertEqual(len(cand["artifact_hashes"]), 4)
        # All module hashes in status equal the copied immutable archive bytes.
        for item in cand["artifact_hashes"]:
            self.assertEqual(item["sha256"], hashlib.sha256((Exchange(self.root).snapshots / sid / "artifacts" / item["filename"]).read_bytes()).hexdigest())
        # Still no active after simply viewing status or re-running sync.
        out2 = sync_once(self.root, now=plus(SYNC_T, 1))
        self.assertEqual(out2["verified"], [])
        self.assertIsNone(self.state()["active_snapshot_id"])

        res = activate_snapshot(self.root, snapshot_id=sid, actor="quality-reviewer", note="reviewed against CCB record", now=ACT_T)
        self.assertEqual(res["status"], "activated")
        st = self.state()
        self.assertEqual(st["active_snapshot_id"], sid)
        self.assertEqual(st["snapshots"][sid]["lifecycle"], "active")
        self.assertEqual(st["snapshots"][sid]["approval"]["approved_by"], "quality-reviewer")
        self.assertEqual(st["snapshots"][sid]["approval"]["approved_at_utc"], ACT_T)
        self.assertEqual(st["active_history"][-1]["snapshot_id"], sid)
        self.assertEqual(self.audit()[-1]["event"], "snapshot_activated")
        self.assertEqual(self.audit()[-1]["actor"], "quality-reviewer")
        self.assertEqual(_tree_digest(Exchange(self.root).snapshots / sid), archive_before)
        after = self.status(plus(ACT_T, 1))
        self.assertEqual(after["active"]["snapshot_id"], sid)
        self.assertEqual(after["active"]["baseline"]["resolved"], "1.2")
        self.assertEqual(after["staged"], [])
        self.assertEqual(after["freshness"]["state"], "fresh")
        self.assertEqual(after["freshness"]["code"], "FRESH")
        self.assertFalse(after["freshness"]["stale"])
        self.assertEqual(after["freshness"]["age_seconds"], 296)
        self.assertEqual(after["freshness"]["based_on_snapshot_id"], sid)
        self.assertEqual(after["requests"]["recent"][0]["next_action_code"], "ACTIVATED_AS_ACTIVE")
        # Idempotent re-activation is a no-op without another audit event.
        audit_text = Exchange(self.root).audit_path.read_bytes()
        again = activate_snapshot(self.root, snapshot_id=sid, actor="quality-reviewer", now=plus(ACT_T, 2))
        self.assertEqual(again["status"], "already_active")
        self.assertEqual(Exchange(self.root).audit_path.read_bytes(), audit_text)
        # Rejecting an active evidence snapshot is refused.
        with self.assertRaises(SyncError) as ctx:
            reject_snapshot(self.root, snapshot_id=sid, actor="someone", reason="no", now=plus(ACT_T, 3))
        self.assertEqual(ctx.exception.code, "SNAPSHOT_NOT_STAGED")

    def test_latest_approved_resolves_highest_generation_and_records_requested_vs_resolved(self):
        self.init()
        rec, ag, out = self.export("req-latest-0001", mode="latest-approved", label=None, by="bob", note="latest approved only")
        sid = "snap-latest-0001"
        self.assertEqual(len(out["verified"]), 1)
        manifest = self.manifest(Exchange(self.root).snapshots / sid)
        self.assertEqual(manifest["baseline"], {"kind": "approved-baseline", "requested": "latest-approved", "resolved": "1.3", "approved": True, "generation": 2})
        self.assertEqual(manifest["export_mode"], "baseline")
        self.assertEqual(manifest["snapshot_id"], sid)
        self.assertEqual(manifest["request_id"], "req-latest-0001")
        for module in manifest["modules"]:
            self.assertEqual(module["module_version"], "1.3")
        self.assertEqual(self.state()["active_snapshot_id"], None)
        res = activate_snapshot(self.root, snapshot_id=sid, actor="reviewer", now=ACT_T)
        self.assertEqual(res["status"], "activated")
        active = self.status(plus(ACT_T, 1))["active"]
        self.assertEqual(active["baseline"]["resolved"], "1.3")
        self.assertEqual(active["baseline"]["generation"], 2)
        self.assertEqual(active["baseline"]["requested"], "latest-approved")
        self.assertEqual(active["row_counts"], {"TOP": 3, "HLR": 6, "LLR": 8, "LINKS": 14})

    def test_staged_newer_baseline_does_not_change_active_until_activation(self):
        self.init()
        self.export("req-old-0001", mode="pinned-baseline", label="1.2", req_time=REQ_T, cap=CAP_T, sync_time=SYNC_T)
        self.export("req-new-0001", mode="latest-approved", label=None, req_time=plus(SYNC_T, 5), cap=plus(CAP_T, 30), sync_time=plus(CAP_T, 31))
        activate_snapshot(self.root, snapshot_id="snap-old-0001", actor="reviewer", now=plus(CAP_T, 60))
        before = self.status(plus(CAP_T, 61))
        self.assertEqual(before["active"]["snapshot_id"], "snap-old-0001")
        self.assertEqual([s["snapshot_id"] for s in before["staged"]], ["snap-new-0001"])
        cand = before["staged"][0]
        self.assertEqual(cand["diff"]["against_snapshot_id"], "snap-old-0001")
        self.assertEqual(cand["diff"]["baseline_generation_from"], 1)
        self.assertEqual(cand["diff"]["baseline_generation_to"], 2)
        self.assertEqual(cand["diff"]["summary"]["added"] + cand["diff"]["summary"]["changed"], 4)
        self.assertEqual(cand["diff"]["summary"]["removed"], 0)
        self.assertGreaterEqual(cand["diff"]["summary"]["changed"], 2)
        res = activate_snapshot(self.root, snapshot_id="snap-new-0001", actor="reviewer", note="CCB 1.3", now=ACT_T)
        self.assertEqual(res["status"], "activated")
        st = self.state()
        self.assertEqual(st["active_snapshot_id"], "snap-new-0001")
        self.assertEqual(st["snapshots"]["snap-old-0001"]["lifecycle"], "superseded")
        self.assertEqual(st["snapshots"]["snap-new-0001"]["lifecycle"], "active")
        after = self.status(plus(ACT_T, 1))
        self.assertEqual(after["active"]["snapshot_id"], "snap-new-0001")
        self.assertEqual(after["staged"], [])

    def test_working_preview_is_explicit_unapproved_and_never_replaces_active(self):
        self.init()
        self.export("req-approved-0001", mode="latest-approved", label=None)
        activate_snapshot(self.root, snapshot_id="snap-approved-0001", actor="reviewer", now=ACT_T)
        preview_cap = plus(ACT_T, 10)
        rec, ag, out = self.export(
            "req-preview-0001", mode="working-preview", label=None, req_time=plus(ACT_T, 1), cap=preview_cap, sync_time=plus(preview_cap, 1), by="analyst", note="看看当前工作版"
        )
        sid = "snap-preview-0001"
        self.assertEqual([x["snapshot_id"] for x in out["verified"]], [sid])
        manifest = self.manifest(Exchange(self.root).snapshots / sid)
        self.assertEqual(manifest["export_mode"], "working-preview")
        self.assertEqual(manifest["baseline"], {"kind": "working-preview", "requested": "CURRENT", "resolved": "CURRENT", "approved": False, "generation": None})
        for module in manifest["modules"]:
            self.assertEqual(module["module_version"], "CURRENT")
        st = self.state()
        self.assertEqual(st["active_snapshot_id"], "snap-approved-0001")
        self.assertIsNone(st["working_preview_snapshot_id"])
        status = self.status(plus(preview_cap, 2))
        self.assertEqual(status["active"]["snapshot_id"], "snap-approved-0001")
        self.assertIsNone(status["working_preview"])
        self.assertEqual([s["snapshot_id"] for s in status["staged"]], [sid])
        self.assertTrue(status["staged"][0]["is_working_preview"])
        self.assertFalse(status["staged"][0]["is_evidence_eligible"])
        self.assertFalse(status["staged"][0]["awaiting_activation"])
        self.assertEqual(status["staged"][0]["diff"]["candidate_baseline"], "CURRENT")
        audit_before = Exchange(self.root).audit_path.read_bytes()
        with self.assertRaises(SyncError) as ctx:
            activate_snapshot(self.root, snapshot_id=sid, actor="reviewer", now=plus(preview_cap, 5))
        self.assertEqual(ctx.exception.code, "WORKING_PREVIEW_NOT_EVIDENCE")
        self.assertEqual(Exchange(self.root).audit_path.read_bytes(), audit_before)
        self.assertEqual(self.state()["active_snapshot_id"], "snap-approved-0001")
        self.assertIsNone(self.state()["working_preview_snapshot_id"])
        res = activate_snapshot(self.root, snapshot_id=sid, actor="analyst", note="just preview", allow_working_preview=True, now=plus(preview_cap, 10))
        self.assertEqual(res["status"], "working_preview_activated")
        st = self.state()
        self.assertEqual(st["active_snapshot_id"], "snap-approved-0001")
        self.assertEqual(st["working_preview_snapshot_id"], sid)
        self.assertEqual(st["snapshots"][sid]["lifecycle"], "active-preview")
        self.assertEqual(st["snapshots"][sid]["approval"], None)
        self.assertEqual(self.audit()[-1]["event"], "working_preview_activated")
        status2 = self.status(plus(preview_cap, 11))
        self.assertEqual(status2["active"]["snapshot_id"], "snap-approved-0001")
        self.assertEqual(status2["working_preview"]["snapshot_id"], sid)
        self.assertFalse(status2["working_preview"]["baseline"]["approved"])
        self.assertTrue(status2["working_preview"]["is_working_preview"])
        self.assertFalse(status2["working_preview"]["is_evidence_eligible"])
        self.assertEqual(status2["staged"], [])
        self.assertEqual(status2["freshness"]["based_on_snapshot_id"], "snap-approved-0001")

    def test_downgrade_refused_without_flag_then_explicit_allow_is_audited(self):
        self.init()
        self.export("req-old-0001", mode="pinned-baseline", label="1.2", req_time=REQ_T, cap=CAP_T, sync_time=SYNC_T)
        self.export("req-new-0001", mode="latest-approved", label=None, req_time=plus(SYNC_T, 5), cap=plus(CAP_T, 30), sync_time=plus(CAP_T, 31))
        activate_snapshot(self.root, snapshot_id="snap-new-0001", actor="reviewer", now=plus(CAP_T, 60))
        before_state = self.state()
        before_audit = Exchange(self.root).audit_path.read_bytes()
        with self.assertRaises(SyncError) as ctx:
            activate_snapshot(self.root, snapshot_id="snap-old-0001", actor="reviewer", note="rolled back?", now=plus(CAP_T, 70))
        exc = ctx.exception
        self.assertEqual(exc.code, "DOWNGRADE_REFUSED")
        self.assertEqual(exc.exit_code, 4)
        self.assertEqual(set(exc.details["reasons"]), {"BASELINE_GENERATION_OLDER", "CAPTURED_AT_OLDER"})
        self.assertEqual(exc.details["active"]["snapshot_id"], "snap-new-0001")
        self.assertEqual(exc.details["candidate"]["snapshot_id"], "snap-old-0001")
        self.assertEqual(self.state(), before_state)
        self.assertEqual(Exchange(self.root).audit_path.read_bytes(), before_audit)
        res = activate_snapshot(self.root, snapshot_id="snap-old-0001", actor="reviewer", note="incident rollback approved", allow_downgrade=True, now=plus(CAP_T, 80))
        self.assertEqual(res["status"], "activated")
        st = self.state()
        self.assertEqual(st["active_snapshot_id"], "snap-old-0001")
        self.assertEqual(st["snapshots"]["snap-new-0001"]["lifecycle"], "superseded")
        self.assertEqual(st["snapshots"]["snap-old-0001"]["lifecycle"], "active")
        self.assertTrue(st["snapshots"]["snap-old-0001"]["approval"]["allow_downgrade"])
        self.assertEqual(st["active_history"][-1]["previous_snapshot_id"], "snap-new-0001")
        self.assertEqual(set(st["active_history"][-1]["downgrade_reasons"]), {"BASELINE_GENERATION_OLDER", "CAPTURED_AT_OLDER"})
        last = self.audit()[-1]
        self.assertEqual(last["event"], "snapshot_activated")
        self.assertTrue(last["data"]["allow_downgrade"])
        self.assertEqual(set(last["data"]["downgrade_reasons"]), {"BASELINE_GENERATION_OLDER", "CAPTURED_AT_OLDER"})

    def test_late_older_generation_arrives_staged_but_cannot_replace_active(self):
        self.init()
        self.export("req-new-0001", mode="latest-approved", label=None, req_time=REQ_T, cap=CAP_T, sync_time=SYNC_T)
        activate_snapshot(self.root, snapshot_id="snap-new-0001", actor="reviewer", now=ACT_T)
        late_cap = plus(ACT_T, 5)
        _, _, out = self.export("req-late-0001", mode="pinned-baseline", label="1.2", req_time=plus(ACT_T, 1), cap=late_cap, sync_time=plus(late_cap, 1))
        self.assertEqual([x["snapshot_id"] for x in out["verified"]], ["snap-late-0001"])
        self.assertEqual(self.state()["active_snapshot_id"], "snap-new-0001")
        with self.assertRaises(SyncError) as ctx:
            activate_snapshot(self.root, snapshot_id="snap-late-0001", actor="reviewer", now=plus(late_cap, 5))
        self.assertEqual(ctx.exception.code, "DOWNGRADE_REFUSED")
        self.assertEqual(ctx.exception.details["reasons"], ["BASELINE_GENERATION_OLDER"])
        self.assertEqual(self.state()["active_snapshot_id"], "snap-new-0001")

    def test_reviewer_reject_keeps_bytes_but_never_activatable(self):
        self.init()
        self.export("req-rej-0001")
        sid = "snap-rej-0001"
        before = _tree_digest(Exchange(self.root).snapshots / sid)
        out = reject_snapshot(self.root, snapshot_id=sid, actor="reviewer", reason="wrong baseline content", now=plus(SYNC_T, 10))
        self.assertEqual(out["status"], "rejected")
        st = self.state()
        self.assertEqual(st["snapshots"][sid]["lifecycle"], "rejected")
        self.assertEqual(st["snapshots"][sid]["rejection"]["rejected_by"], "reviewer")
        self.assertEqual(st["snapshots"][sid]["rejection"]["reason"], "wrong baseline content")
        self.assertEqual(st["requests"]["req-rej-0001"]["status"], "rejected")
        self.assertEqual(st["requests"]["req-rej-0001"]["error"]["code"], "REVIEW_REJECTED")
        self.assertEqual(_tree_digest(Exchange(self.root).snapshots / sid), before)
        self.assertEqual(self.audit()[-1]["event"], "snapshot_rejected")
        with self.assertRaises(SyncError) as ctx:
            activate_snapshot(self.root, snapshot_id=sid, actor="reviewer", now=plus(SYNC_T, 20))
        self.assertEqual(ctx.exception.code, "SNAPSHOT_REJECTED")
        audit_before = Exchange(self.root).audit_path.read_bytes()
        again = reject_snapshot(self.root, snapshot_id=sid, actor="reviewer", reason="again", now=plus(SYNC_T, 21))
        self.assertEqual(again["status"], "already_rejected")
        self.assertEqual(Exchange(self.root).audit_path.read_bytes(), audit_before)
        status = self.status(plus(SYNC_T, 30))
        self.assertEqual(status["staged"], [])
        self.assertEqual(len(status["rejected_snapshots"]), 1)
        self.assertEqual(status["last_failure"]["code"], "REVIEW_REJECTED")
        self.assertEqual(status["last_failure"]["kind"], "request_rejected")

    def test_activation_of_unknown_or_unauthorised_actor_refused(self):
        self.init()
        with self.assertRaises(SyncError) as ctx:
            activate_snapshot(self.root, snapshot_id="snap-missing", actor="reviewer", now=ACT_T)
        self.assertEqual(ctx.exception.code, "SNAPSHOT_NOT_FOUND")
        self.export("req-flow-0002")
        with self.assertRaises(SyncError) as ctx:
            activate_snapshot(self.root, snapshot_id="snap-flow-0002", actor="  ", now=ACT_T)
        self.assertEqual(ctx.exception.code, "INVALID_ACTOR")
        self.assertIsNone(self.state()["active_snapshot_id"])
        with self.assertRaises(SyncError) as ctx:
            reject_snapshot(self.root, snapshot_id="snap-flow-0002", actor="reviewer", reason="   ", now=ACT_T)
        self.assertEqual(ctx.exception.code, "INVALID_REASON")
        self.assertEqual(self.state()["snapshots"]["snap-flow-0002"]["lifecycle"], "staged")

    def test_non_baseline_aware_role_is_refused_for_approved_requests_but_allowed_for_working_preview(self):
        # The delivered links DXL opens CURRENT only.  A production coordinator
        # marks LINKS baseline_aware=false until a baseline-aware template is
        # independently validated; the demo config marks all roles true because
        # its synthetic per-baseline fixtures include links.
        cfg = clone_config()
        cfg["roles"]["LINKS"]["baseline_aware"] = False
        self.init(cfg)
        with self.assertRaises(SyncError) as ctx:
            create_request(self.root, mode="pinned-baseline", label="1.2", requested_by="alice", request_id="req-notready-0001", now=REQ_T)
        self.assertEqual(ctx.exception.code, "ROLE_NOT_BASELINE_AWARE")
        self.assertEqual(self.state()["requests"], {})
        # Approved evidence request excludes links explicitly and is still atomic for its three requested roles.
        rec = create_request(self.root, mode="pinned-baseline", label="1.2", requested_by="alice", request_id="req-ready-0001", levels=["TOP", "HLR", "LLR"], now=REQ_T)
        self.assertEqual(rec["levels"], ["TOP", "HLR", "LLR"])
        agent_once(self.root, now=CAP_T, agent_id="test-agent")
        out = sync_once(self.root, now=SYNC_T)
        self.assertEqual([x["snapshot_id"] for x in out["verified"]], ["snap-ready-0001"])
        manifest = self.manifest(Exchange(self.root).snapshots / "snap-ready-0001")
        self.assertEqual([m["role"] for m in manifest["modules"]], ["TOP", "HLR", "LLR"])
        # Working-preview may include CURRENT links; it still never becomes approved evidence.
        _, _, out2 = self.export("req-prevlinks-0001", mode="working-preview", label=None, req_time=plus(SYNC_T, 1), cap=plus(SYNC_T, 5), sync_time=plus(SYNC_T, 6))
        self.assertEqual([x["snapshot_id"] for x in out2["verified"]], ["snap-prevlinks-0001"])
        preview_manifest = self.manifest(Exchange(self.root).snapshots / "snap-prevlinks-0001")
        self.assertEqual([m["role"] for m in preview_manifest["modules"]], ["TOP", "HLR", "LLR", "LINKS"])
        self.assertFalse(preview_manifest["baseline"]["approved"])


class IdempotencyAndConflictTests(SyncTestCase):
    def test_duplicate_delivery_same_bytes_is_idempotent_and_not_reaudited(self):
        self.init()
        self.export("req-dup-a")
        sid = "snap-dup-a"
        state_before = Exchange(self.root).state_path.read_bytes()
        audit_before = Exchange(self.root).audit_path.read_bytes()
        tree_before = _tree_digest(Exchange(self.root).snapshots / sid)
        self.snapshot_copy_to_inbox(sid)
        out = sync_once(self.root, now=plus(SYNC_T, 20))
        self.assertEqual(out["verified"], [])
        self.assertEqual(len(out["duplicates"]), 1)
        self.assertEqual(out["duplicates"][0]["snapshot_id"], sid)
        self.assertEqual(out["duplicates"][0]["reason"], "SNAPSHOT_ALREADY_VERIFIED")
        self.assertEqual(out["rejected"], [])
        self.assertEqual(self.inbox_dirs(), [])
        state_after = self.state()
        self.assertEqual(len(state_after["snapshots"]), 1)
        self.assertEqual(state_after["requests"]["req-dup-a"]["status"], "verified")
        self.assertEqual(Exchange(self.root).audit_path.read_bytes(), audit_before)
        self.assertEqual(_tree_digest(Exchange(self.root).snapshots / sid), tree_before)
        # sync bookkeeping changed only; immutable registry/audit unchanged
        before = strict_json_loads(state_before)
        self.assertEqual(state_after["snapshots"], before["snapshots"])
        self.assertEqual(state_after["requests"], before["requests"])

    def test_new_request_for_same_approved_baseline_and_same_content_returns_existing_snapshot(self):
        self.init()
        self.export("req-first-0001", mode="pinned-baseline", label="1.2", req_time=REQ_T, cap=CAP_T, sync_time=SYNC_T)
        sid = "snap-first-0001"
        cap2 = plus(CAP_T, 30)
        self.export("req-second-0001", mode="pinned-baseline", label="1.2", req_time=plus(SYNC_T, 5), cap=cap2, sync_time=plus(cap2, 1))
        st = self.state()
        self.assertEqual(list(st["snapshots"]), [sid])
        self.assertEqual(st["requests"]["req-second-0001"]["status"], "verified")
        self.assertEqual(st["requests"]["req-second-0001"]["snapshot_id"], sid)
        self.assertEqual(st["requests"]["req-second-0001"]["status_history"][-1].get("detail"), "IDEMPOTENT_DUPLICATE_OF_EXISTING_SNAPSHOT")
        self.assertEqual(self.audit()[-1]["event"], "request_verified_existing_snapshot")
        self.assertEqual(self.inbox_dirs(), [])
        # No second staged candidate was registered.
        status = self.status(plus(cap2, 2))
        self.assertEqual([s["snapshot_id"] for s in status["staged"]], [sid])
        self.assertEqual(status["requests"]["counts"]["verified"], 2)

    def test_new_request_for_same_approved_baseline_with_different_hash_is_quarantined(self):
        self.init()
        self.export("req-first-0001", mode="pinned-baseline", label="1.2", req_time=REQ_T, cap=CAP_T, sync_time=SYNC_T)
        bad_source = self.make_modified_source("baseline-hash-conflict", "baseline-1.2/LLR.doors.csv", b"200 ms", b"250 ms")
        cap2 = plus(CAP_T, 30)
        _, _, out = self.export("req-conflict-0001", mode="pinned-baseline", label="1.2", req_time=plus(SYNC_T, 5), cap=cap2, sync_time=plus(cap2, 1), source=bad_source)
        self.assertEqual(out["verified"], [])
        self.assertEqual(len(out["rejected"]), 1)
        self.assertIn("E_BASELINE_CONTENT_CONFLICT", out["rejected"][0]["codes"])
        st = self.state()
        self.assertEqual(list(st["snapshots"]), ["snap-first-0001"])
        self.assertEqual(st["requests"]["req-conflict-0001"]["status"], "rejected")
        self.assertEqual(st["requests"]["req-conflict-0001"]["error"]["code"], "E_BASELINE_CONTENT_CONFLICT")
        self.assertEqual(st["active_snapshot_id"], None)
        qdir = Exchange(self.root).quarantine / out["rejected"][0]["quarantine_id"]
        self.assertTrue((qdir / "rejection.json").exists())
        self.assertTrue((qdir / "bundle" / "manifest.json").exists())
        rej = strict_json_loads((qdir / "rejection.json").read_bytes())
        self.assertEqual(rej["codes"], ["E_BASELINE_CONTENT_CONFLICT"])
        self.assertIn(rej["codes"][0], out["rejected"][0]["codes"])
        status = self.status(plus(cap2, 2))
        self.assertEqual(status["last_failure"]["code"], "E_BASELINE_CONTENT_CONFLICT")
        self.assertEqual(status["active"], None)

    def test_same_request_different_content_is_conflict_not_overwrite(self):
        self.init()
        _, _, none = self.export("req-same-0001", do_sync=False)
        self.assertIsNone(none)
        first = sync_once(self.root, now=SYNC_T)
        self.assertEqual([x["snapshot_id"] for x in first["verified"]], ["snap-same-0001"])
        state_before = self.state()
        # Forge a second, internally valid bundle for the same request with different artifact bytes.
        import shutil
        second = Exchange(self.root).inbox / "snap-same-0002"
        shutil.copytree(Exchange(self.root).snapshots / "snap-same-0001", second, copy_function=shutil.copyfile)
        manifest = self.manifest(second)
        manifest["snapshot_id"] = "snap-same-0002"
        manifest["captured_at_utc"] = plus(CAP_T, 20)
        llr = second / "artifacts" / "LLR.doors.csv"
        data = llr.read_bytes().replace(b"200 ms", b"250 ms", 1)
        llr.write_bytes(data)
        for module in manifest["modules"]:
            if module["role"] == "LLR":
                module["artifacts"][0]["bytes"] = len(data)
                module["artifacts"][0]["sha256"] = sha256_hex(data)
        self.write_manifest(second, manifest)
        out = sync_once(self.root, now=plus(SYNC_T, 30))
        self.assertEqual(out["verified"], [])
        self.assertEqual(len(out["rejected"]), 1)
        self.assertIn("E_REQUEST_CONTENT_CONFLICT", out["rejected"][0]["codes"])
        st = self.state()
        self.assertEqual(list(st["snapshots"]), ["snap-same-0001"])
        self.assertEqual(st["requests"]["req-same-0001"]["status"], "verified")
        self.assertEqual(st["requests"]["req-same-0001"]["snapshot_id"], "snap-same-0001")
        self.assertEqual(st["snapshots"]["snap-same-0001"], state_before["snapshots"]["snap-same-0001"])
        self.assertEqual(self.inbox_dirs(), [])
        qdir = Exchange(self.root).quarantine / out["rejected"][0]["quarantine_id"]
        self.assertTrue((qdir / "bundle" / "manifest.json").exists())
        self.assertEqual(len(self.state()["rejections"]), 1)

    def test_same_snapshot_id_with_different_manifest_is_conflict(self):
        self.init()
        self.export("req-sid-0001")
        sid = "snap-sid-0001"
        self.snapshot_copy_to_inbox(sid)
        manifest = self.manifest(Exchange(self.root).inbox / sid)
        manifest["captured_at_utc"] = plus(CAP_T, 10)
        self.write_manifest(Exchange(self.root).inbox / sid, manifest)
        out = sync_once(self.root, now=plus(SYNC_T, 20))
        self.assertEqual(out["verified"], [])
        self.assertEqual(len(out["rejected"]), 1)
        self.assertIn("E_SNAPSHOT_ID_CONFLICT", out["rejected"][0]["codes"])
        self.assertEqual(list(self.state()["snapshots"]), [sid])
        self.assertEqual(self.manifest(Exchange(self.root).snapshots / sid)["captured_at_utc"], CAP_T)


class FreshnessAndDeterminismTests(SyncTestCase):
    def _activated_exchange(self):
        self.init()
        self.export("req-fresh-0001", req_time=REQ_T, cap=CAP_T, sync_time=SYNC_T)
        activate_snapshot(self.root, snapshot_id="snap-fresh-0001", actor="reviewer", now=ACT_T)

    def test_freshness_thresholds_are_advisory_and_injected_now_is_read_only(self):
        self.init()
        # No active evidence is a distinct freshness state, never a fake age.
        no_active = self.status(T0)
        self.assertEqual(no_active["freshness"]["state"], "no_active")
        self.assertEqual(no_active["freshness"]["code"], "NO_ACTIVE_EVIDENCE")
        self.assertIsNone(no_active["freshness"]["age_seconds"])
        self.assertFalse(no_active["freshness"]["stale"])
        self.export("req-fresh-0001", req_time=REQ_T, cap=CAP_T, sync_time=SYNC_T)
        activate_snapshot(self.root, snapshot_id="snap-fresh-0001", actor="reviewer", now=ACT_T)
        state_before = Exchange(self.root).state_path.read_bytes()
        audit_before = Exchange(self.root).audit_path.read_bytes()
        cases = [
            (0, "fresh", "FRESH", False),
            (23 * 3600, "fresh", "FRESH", False),
            (24 * 3600, "aging", "AGING", False),
            (71 * 3600 + 3599, "aging", "AGING", False),
            (72 * 3600, "stale", "STALE", True),
            (200 * 3600, "stale", "STALE", True),
        ]
        for offset, state_name, code, stale in cases:
            with self.subTest(offset=offset):
                status = self.status(plus(CAP_T, offset))
                self.assertEqual(status["freshness"]["state"], state_name)
                self.assertEqual(status["freshness"]["code"], code)
                self.assertEqual(status["freshness"]["stale"], stale)
                self.assertEqual(status["freshness"]["age_seconds"], offset)
                self.assertEqual(status["active"]["freshness"], state_name)
                self.assertEqual(status["active"]["stale"], stale)
                self.assertEqual(status["generated_at_utc"], plus(CAP_T, offset))
                self.assertEqual(status["active"]["captured_at_utc"], CAP_T)
        s1 = json.dumps(self.status(plus(CAP_T, 3600)), sort_keys=True, ensure_ascii=False)
        s2 = json.dumps(self.status(plus(CAP_T, 3600)), sort_keys=True, ensure_ascii=False)
        self.assertEqual(s1, s2)
        self.assertEqual(Exchange(self.root).state_path.read_bytes(), state_before)
        self.assertEqual(Exchange(self.root).audit_path.read_bytes(), audit_before)

    def test_same_injected_clock_and_ids_produce_byte_identical_status_state_and_audit(self):
        def run(root):
            init_exchange(root, now_iso=T0)
            create_request(root, mode="pinned-baseline", label="1.2", requested_by="alice", note="det", request_id="req-det-0001", now=REQ_T)
            agent_once(root, now=CAP_T, agent_id="det-agent")
            sync_once(root, now=SYNC_T)
            activate_snapshot(root, snapshot_id="snap-det-0001", actor="reviewer", note="ok", now=ACT_T)
            create_request(root, mode="latest-approved", requested_by="bob", note="latest", request_id="req-det-0002", now=plus(ACT_T, 1))
            agent_once(root, now=plus(ACT_T, 5), agent_id="det-agent")
            sync_once(root, now=plus(ACT_T, 6))
            ex = Exchange(root)
            status = build_status(root, now=plus(ACT_T, 10))
            return {
                "state": ex.state_path.read_bytes(),
                "audit": ex.audit_path.read_bytes(),
                "pending": ex.pending.read_bytes(),
                "status": json.dumps(status, ensure_ascii=False, sort_keys=True, indent=2).encode(),
                "snapshots": _tree_digest(ex.snapshots),
            }

        a = run(self.tmp / "run-a")
        b = run(self.tmp / "run-b")
        for key in a:
            self.assertEqual(a[key], b[key], f"{key} differs between deterministic runs")
        status = json.loads(a["status"])
        self.assertEqual(status["active"]["snapshot_id"], "snap-det-0001")
        self.assertEqual([s["snapshot_id"] for s in status["staged"]], ["snap-det-0002"])
        self.assertEqual(len(a["audit"].splitlines()), json.loads(a["state"])["audit_seq"])
        # Audit sequence numbers are contiguous.
        events = [json.loads(line) for line in a["audit"].splitlines()]
        self.assertEqual([e["seq"] for e in events], list(range(1, len(events) + 1)))
        self.assertEqual([e["event"] for e in events][:3], ["exchange_initialized", "request_created", "request_started"])
        self.assertIn("snapshot_activated", [e["event"] for e in events])


if __name__ == "__main__":
    unittest.main()
