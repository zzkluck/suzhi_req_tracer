"""Read-only status projection for the Sync Center UI / CLI (no mutations)."""

from __future__ import annotations

import datetime as _dt
from pathlib import Path
from typing import Any

from .constants import (
    PACKAGE_VERSION,
    SIMULATOR_AGENT_NAME,
    STATUS_SCHEMA,
)
from .exchange import Exchange, load_config, load_state
from .util import ManifestError, format_utc, now_utc, parse_utc, seconds_between

REQUEST_STATUSES = ("queued", "running", "exported", "verified", "rejected", "failed", "timeout")

_NEXT_STEPS = {
    "AGENT_TIMEOUT": "导出站超时，未产生快照；请导出站管理员检查 DOORS 许可、锁与日志后在平台重新发起同步。",
    "EXPORT_TIMEOUT": "导出站超时，未产生快照；请导出站管理员检查 DOORS 许可、锁与日志后在平台重新发起同步。",
    "EXPORT_FAILED": "导出站报告失败，未发布快照；请查看导出站日志并重新发起同步。",
    "BASELINE_NOT_AVAILABLE": "导出站未找到请求的已批准基线；请管理员在 DOORS 与导出站确认基线坐标/批准状态后重新发起同步。",
    "PLATFORM_REQUEST_TIMEOUT": "平台在策略时限内未收到可验收快照；请检查导出站与单向摆渡链路后重新发起同步。",
    "E_HASH_MISMATCH": "哈希校验失败，不激活；快照已隔离，请管理员核查导出站与传输链路后重新导出。",
    "E_SIZE_MISMATCH": "文件大小与清单不一致，已隔离不激活；请核查导出站落盘与传输是否完整。",
    "E_BASELINE_CONTENT_CONFLICT": "同一已批准基线出现不同内容哈希，已隔离；请管理员核对 DOORS 基线与导出环境，不得静默替换当前基线。",
    "E_REQUEST_CONTENT_CONFLICT": "同一请求收到内容不同的快照，已隔离；请管理员调查重放/并发导出后重新发起同步。",
    "E_SNAPSHOT_ID_CONFLICT": "快照 ID 与已验收历史冲突，已隔离；历史不可变，请排查导出代理的 ID 生成。",
    "E_UNKNOWN_MANIFEST_SCHEMA": "清单 schema 不受支持，已隔离不激活；请统一代理与平台版本。",
    "E_UNKNOWN_SCHEMA": "产物 schema 不受支持，已隔离不激活；请统一 DXL 模板与平台版本。",
    "E_SYMLINK": "发现符号链接，已隔离不读取目标；请移除链接并改用普通导出文件。",
    "E_UNSAFE_PATH": "发现越界/不安全路径，已隔离不激活；请检查导出代理清单生成逻辑。",
    "REVIEW_REJECTED": "审阅人已拒绝该候选快照；当前 active 不变；如需更新请修正后重新发起同步。",
}
_DEFAULT_NEXT_STEP = "已隔离且不会激活；请管理员查看 quarantine 中的 rejection.json 与审计日志。"


def next_step_for_code(code: str | None) -> str:
    if not code:
        return _DEFAULT_NEXT_STEP
    if code in _NEXT_STEPS:
        return _NEXT_STEPS[code]
    if code.startswith("E_CSV_"):
        return "CSV 不符合契约，已隔离不激活；请修正导出模板或源数据后重新导出。"
    if code.startswith("E_"):
        return _DEFAULT_NEXT_STEP
    return _DEFAULT_NEXT_STEP


def _age(captured_iso: str, now_dt: _dt.datetime) -> dict:
    try:
        age_seconds = int(max(0.0, seconds_between(captured_iso, now_dt)))
    except ManifestError:
        age_seconds = 0
    return {"age_seconds": age_seconds, "age_hours": round(age_seconds / 3600.0, 3)}


def _freshness(captured_iso: str | None, now_dt: _dt.datetime, config: dict) -> dict:
    if captured_iso is None:
        return {"state": "no_active", "code": "NO_ACTIVE_EVIDENCE", "stale": False, "age_seconds": None, "age_hours": None}
    age = _age(captured_iso, now_dt)
    policy = config["freshness_policy"]
    warn_s = float(policy["warn_after_hours"]) * 3600.0
    stale_s = float(policy["stale_after_hours"]) * 3600.0
    if age["age_seconds"] >= stale_s:
        state, code, stale = "stale", "STALE", True
    elif age["age_seconds"] >= warn_s:
        state, code, stale = "aging", "AGING", False
    else:
        state, code, stale = "fresh", "FRESH", False
    return {"state": state, "code": code, "stale": stale, **age}


def _simulated(generator: dict) -> bool:
    return generator.get("agent_name") == SIMULATOR_AGENT_NAME or "simulator" in str(generator.get("agent_name", "")).lower()


def snapshot_summary(record: dict, now_dt: _dt.datetime, config: dict) -> dict:
    generator = record.get("generator", {})
    freshness = _freshness(record.get("captured_at_utc"), now_dt, config)
    modules_out = []
    artifacts_out = []
    for module in record.get("modules", []):
        artifacts = []
        for artifact in module.get("artifacts", []):
            item = {
                "filename": artifact.get("filename"),
                "schema": artifact.get("schema"),
                "sha256": artifact.get("sha256"),
                "bytes": artifact.get("bytes"),
                "data_rows": artifact.get("data_rows"),
            }
            skips = {key: artifact[key] for key in ("skipped_without_id", "skipped_missing_endpoint_id", "skipped_unresolved_target") if key in artifact}
            if skips:
                item["skips"] = skips
            artifacts.append(item)
            artifacts_out.append({"role": module.get("role"), **item})
        modules_out.append(
            {
                "role": module.get("role"),
                "module_path": module.get("module_path"),
                "module_version": module.get("module_version"),
                "artifacts": artifacts,
            }
        )
    baseline = dict(record.get("baseline", {}))
    kind = baseline.get("kind")
    lifecycle = record.get("lifecycle")
    return {
        "snapshot_id": record.get("snapshot_id"),
        "request_id": record.get("request_id"),
        "verification_status": record.get("verification_status"),
        "lifecycle": lifecycle,
        "is_evidence_eligible": kind == "approved-baseline" and lifecycle in ("staged", "active"),
        "is_working_preview": kind == "working-preview",
        "awaiting_activation": kind == "approved-baseline" and lifecycle == "staged",
        "baseline": {
            "kind": baseline.get("kind"),
            "requested": baseline.get("requested"),
            "resolved": baseline.get("resolved"),
            "approved": baseline.get("approved"),
            "generation": baseline.get("generation"),
        },
        "captured_at_utc": record.get("captured_at_utc"),
        "verified_at_utc": record.get("verified_at_utc"),
        "age_seconds": freshness.get("age_seconds"),
        "age_hours": freshness.get("age_hours"),
        "freshness": freshness["state"],
        "freshness_code": freshness["code"],
        "stale": freshness["stale"],
        "manifest_sha256": record.get("manifest_sha256"),
        "content_fingerprint": record.get("content_fingerprint"),
        "artifact_count": record.get("artifact_count"),
        "total_bytes": record.get("total_bytes"),
        "row_counts": record.get("row_counts", {}),
        "modules": modules_out,
        "artifact_hashes": artifacts_out,
        "export_agent": {
            "name": generator.get("agent_name"),
            "version": generator.get("agent_version"),
            "client_version": generator.get("client_version"),
            "export_host": generator.get("export_host"),
            "product": generator.get("product"),
            "simulated": _simulated(generator),
        },
        "requested_by": record.get("requested_by"),
        "approval": record.get("approval"),
        "rejection": record.get("rejection"),
        "warning_count": record.get("warning_count", 0),
        "warnings": record.get("warnings", [])[:10],
    }


def diff_against_active(candidate: dict, active: dict | None) -> dict:
    """Artifact-level compare of a staged candidate with current active evidence."""

    def flatten(record: dict | None) -> dict[str, dict]:
        out: dict[str, dict] = {}
        if record is None:
            return out
        for module in record.get("modules", []):
            for artifact in module.get("artifacts", []):
                key = f"{module.get('role')}/{artifact.get('filename')}"
                out[key] = {
                    "role": module.get("role"),
                    "filename": artifact.get("filename"),
                    "sha256": artifact.get("sha256"),
                    "rows": artifact.get("data_rows"),
                }
        return out

    new = flatten(candidate)
    old = flatten(active)
    changed, added, removed, unchanged = [], [], [], []
    for key in sorted(new):
        n = new[key]
        if key not in old:
            added.append(n)
        elif old[key]["sha256"] != n["sha256"]:
            changed.append(
                {
                    "role": n["role"],
                    "filename": n["filename"],
                    "from_sha256": old[key]["sha256"],
                    "to_sha256": n["sha256"],
                    "from_rows": old[key]["rows"],
                    "to_rows": n["rows"],
                }
            )
        else:
            unchanged.append({"role": n["role"], "filename": n["filename"], "sha256": n["sha256"]})
    for key in sorted(old):
        if key not in new:
            removed.append(old[key])
    cb = candidate.get("baseline", {})
    ab = (active or {}).get("baseline", {})
    return {
        "against_snapshot_id": active.get("snapshot_id") if active else None,
        "against_baseline": ab.get("resolved") if active else None,
        "candidate_baseline": cb.get("resolved"),
        "baseline_generation_from": ab.get("generation") if active else None,
        "baseline_generation_to": cb.get("generation"),
        "summary": {"changed": len(changed), "added": len(added), "removed": len(removed), "unchanged": len(unchanged)},
        "changed_artifacts": changed,
        "added_artifacts": added,
        "removed_artifacts": removed,
        "unchanged_artifacts": unchanged,
        "note_code": "NO_ACTIVE_BASELINE" if active is None else "COMPARED_WITH_ACTIVE",
    }


def _request_next_step(record: dict, state: dict) -> tuple[str, str]:
    status = record.get("status")
    if status == "queued":
        return "WAIT_FOR_WINDOWS_EXPORT_AGENT", "等待 Windows 导出代理（处于隔离网络）领取请求；平台不直连 DOORS，也不是实时同步。"
    if status == "running":
        return "WINDOWS_EXPORT_AGENT_EXPORTING", "Windows 导出代理正在导出，请稍后刷新；这不是实时抓取。"
    if status == "exported":
        return "WAIT_FOR_PLATFORM_VERIFICATION", "导出代理已把快照包放入 inbox，等待平台 watcher 验收。"
    if status == "verified":
        snapshot = state["snapshots"].get(record.get("snapshot_id") or "")
        if snapshot is None:
            return "AWAITING_SNAPSHOT_REVIEW", "等待审阅人核对快照。"
        if snapshot.get("baseline", {}).get("kind") == "working-preview":
            if snapshot.get("lifecycle") == "active-preview":
                return "WORKING_PREVIEW_VIEW_ONLY", "这是显式选择的工作预览（CURRENT），未批准，不是证据基线；当前 active 证据基线未被替换。"
            if snapshot.get("lifecycle") == "superseded-preview":
                return "WORKING_PREVIEW_ARCHIVED", "该工作预览已被另一次显式预览选择替代并归档；它始终不是证据基线。"
            return "WORKING_PREVIEW_NOT_APPROVED", "工作预览已验收但未批准，仅可显式作为预览查看，不能作为证据基线或自动替换 active。"
        if snapshot.get("lifecycle") == "active":
            return "ACTIVATED_AS_ACTIVE", "已由审阅人激活为当前证据基线。"
        if snapshot.get("lifecycle") == "superseded":
            return "SUPERSEDED_ARCHIVE", "该快照曾由审阅人激活为证据基线，现已被更新的已批准基线替代并保留为不可变历史存档；无需再次批准。"
        if snapshot.get("lifecycle") == "rejected":
            return "REVIEW_REJECTED", next_step_for_code("REVIEW_REJECTED")
        return "AWAITING_REVIEWER_ACTIVATION", "已验收并 staged，等待有权限的审阅人/审批流程执行 activate；在此之前 active 不变。"
    error = record.get("error") or {}
    code = error.get("code")
    return (code or "FAILED", next_step_for_code(code))


def request_summary(record: dict, now_dt: _dt.datetime, state: dict) -> dict:
    next_code, next_step = _request_next_step(record, state)
    age = _age(record.get("created_at_utc", format_utc(now_dt)), now_dt)
    return {
        "request_id": record.get("request_id"),
        "status": record.get("status"),
        "baseline": dict(record.get("baseline", {})),
        "levels": list(record.get("levels", [])),
        "requested_by": record.get("requested_by"),
        "note": record.get("note", ""),
        "created_at_utc": record.get("created_at_utc"),
        "updated_at_utc": record.get("updated_at_utc"),
        "age_seconds": age["age_seconds"],
        "snapshot_id": record.get("snapshot_id"),
        "agent_id": record.get("agent_id"),
        "exported_at_utc": record.get("exported_at_utc"),
        "verified_at_utc": record.get("verified_at_utc"),
        "error": record.get("error"),
        "next_action_code": next_code,
        "next_step": next_step,
        "status_history": list(record.get("status_history", [])),
    }


def _last_failure(state: dict, now_dt: _dt.datetime) -> dict | None:
    candidates: list[tuple[str, str, dict]] = []
    for request_id, record in state["requests"].items():
        status = record.get("status")
        if status not in ("failed", "timeout", "rejected"):
            continue
        error = record.get("error") or {}
        code = error.get("code") or status.upper()
        at = error.get("at_utc") or record.get("updated_at_utc") or record.get("created_at_utc") or ""
        kind = "request_" + status
        candidates.append(
            (
                at,
                request_id,
                {
                    "at_utc": at,
                    "kind": kind,
                    "request_id": request_id,
                    "snapshot_id": record.get("snapshot_id"),
                    "code": code,
                    "codes": error.get("codes", [code]),
                    "quarantine_id": error.get("quarantine_id"),
                    "message": error.get("message", ""),
                    "next_step": next_step_for_code(code),
                },
            )
        )
    for rejection in state.get("rejections", []):
        codes = rejection.get("codes") or ["E_UNKNOWN"]
        candidates.append(
            (
                rejection.get("at_utc", ""),
                rejection.get("bundle_name", ""),
                {
                    "at_utc": rejection.get("at_utc"),
                    "kind": "bundle_rejected",
                    "request_id": rejection.get("request_id"),
                    "snapshot_id": None,
                    "code": codes[0],
                    "codes": codes,
                    "quarantine_id": rejection.get("quarantine_id"),
                    "message": f"快照包 {rejection.get('bundle_name')} 未通过验收并被隔离",
                    "next_step": next_step_for_code(codes[0]),
                },
            )
        )
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]))
    return candidates[-1][2]


def build_status(root: Path | str, *, now: str | None = None, recent_limit: int = 20) -> dict:
    now_dt = now_utc(now)
    now_iso = format_utc(now_dt)
    exchange = Exchange(root)
    config = load_config(exchange)
    state = load_state(exchange)
    active_rec = state["snapshots"].get(state.get("active_snapshot_id") or "")
    preview_rec = state["snapshots"].get(state.get("working_preview_snapshot_id") or "")
    active = snapshot_summary(active_rec, now_dt, config) if active_rec is not None else None
    preview = snapshot_summary(preview_rec, now_dt, config) if preview_rec is not None else None
    staged = []
    for sid in sorted(state["snapshots"]):
        rec = state["snapshots"][sid]
        if rec.get("lifecycle") != "staged":
            continue
        summary = snapshot_summary(rec, now_dt, config)
        summary["diff"] = diff_against_active(rec, active_rec)
        staged.append(summary)
    staged.sort(key=lambda item: (item.get("captured_at_utc") or "", item.get("snapshot_id") or ""), reverse=True)
    counts = {status: 0 for status in REQUEST_STATUSES}
    for rec in state["requests"].values():
        status = rec.get("status")
        counts[status] = counts.get(status, 0) + 1
    recent = sorted(state["requests"].values(), key=lambda r: (r.get("updated_at_utc") or "", r.get("request_id") or ""), reverse=True)
    active_freshness = _freshness(active_rec.get("captured_at_utc") if active_rec is not None else None, now_dt, config)
    policy = config["freshness_policy"]
    quarantine_recent = sorted(state.get("rejections", []), key=lambda r: (r.get("at_utc", ""), r.get("quarantine_id", "")), reverse=True)
    rejected_snapshots = [
        {
            "snapshot_id": rec.get("snapshot_id"),
            "request_id": rec.get("request_id"),
            "baseline": rec.get("baseline"),
            "captured_at_utc": rec.get("captured_at_utc"),
            "manifest_sha256": rec.get("manifest_sha256"),
            "rejection": rec.get("rejection"),
        }
        for rec in sorted(state["snapshots"].values(), key=lambda r: (r.get("verified_at_utc") or "", r.get("snapshot_id") or ""), reverse=True)
        if rec.get("lifecycle") == "rejected"
    ]
    return {
        "status_schema": STATUS_SCHEMA,
        "generated_at_utc": now_iso,
        "coordinator_version": PACKAGE_VERSION,
        "source": {
            "kind": "DOORS Classic",
            "source_system_id": config["source_system_id"],
            "exchange_mode": config.get("exchange_mode", "production"),
        },
        "realtime": False,
        "freshness_policy": {
            "warn_after_hours": policy["warn_after_hours"],
            "stale_after_hours": policy["stale_after_hours"],
            "warn_after_seconds": int(float(policy["warn_after_hours"]) * 3600),
            "stale_after_seconds": int(float(policy["stale_after_hours"]) * 3600),
        },
        "freshness": {
            "state": active_freshness["state"],
            "code": active_freshness["code"],
            "stale": active_freshness["stale"],
            "age_seconds": active_freshness.get("age_seconds"),
            "age_hours": active_freshness.get("age_hours"),
            "evaluated_at_utc": now_iso,
            "based_on_snapshot_id": active_rec.get("snapshot_id") if active_rec is not None else None,
            "note": "仅按当前 active 的捕获时间与策略阈值提示；不是实时状态，也不会伪造心跳。",
        },
        "active": active,
        "working_preview": preview,
        "staged": staged,
        "requests": {
            "counts": counts,
            "total": len(state["requests"]),
            "recent": [request_summary(rec, now_dt, state) for rec in recent[:recent_limit]],
        },
        "last_successful_sync": state.get("last_successful_sync"),
        "last_sync": state.get("last_sync"),
        "last_failure": _last_failure(state, now_dt),
        "quarantine": {
            "count_total": len(state.get("rejections", [])),
            "recent": quarantine_recent[:10],
        },
        "rejected_snapshots": rejected_snapshots[:20],
        "snapshots_total": len(state["snapshots"]),
        "audit_seq": state.get("audit_seq", 0),
    }


def format_status_human(payload: dict) -> str:
    """Compact Chinese console view.  The JSON is the UI contract."""
    lines: list[str] = []
    src = payload["source"]
    lines.append(f"TraceWeave DOORS 同步状态 · {payload['generated_at_utc']} · 来源 {src['kind']} / {src['source_system_id']} · 非实时")
    active = payload.get("active")
    if active is None:
        lines.append("当前 active 证据基线：无")
    else:
        b = active["baseline"]
        lines.append(
            f"当前 active 证据基线：{b['resolved']}（generation {b['generation']}，approved={b['approved']}）· 快照 {active['snapshot_id']}"
        )
        lines.append(f"  捕获时间 {active['captured_at_utc']} · 激活人 {active['approval']['approved_by']} @ {active['approval']['approved_at_utc']}")
        lines.append(f"  清单哈希 {active['manifest_sha256']}")
        for mod in active["modules"]:
            for art in mod["artifacts"]:
                lines.append(f"  {mod['role']:<5} {art['filename']:<18} rows={art['data_rows']:<4} bytes={art['bytes']:<6} {art['sha256']}")
    fr = payload["freshness"]
    lines.append(f"新鲜度：{fr['state']} / {fr['code']} · age={fr.get('age_hours')}h · stale={fr['stale']}（只提示，非实时）")
    preview = payload.get("working_preview")
    if preview is not None:
        lines.append(f"工作预览（未批准，非证据）：{preview['snapshot_id']} · CURRENT · 捕获 {preview['captured_at_utc']} · 未替换 active")
    staged = payload.get("staged", [])
    if not staged:
        lines.append("staged 候选：无")
    else:
        lines.append(f"staged 候选（等待有权限的审阅人 activate）：{len(staged)} 个")
        for cand in staged[:5]:
            b = cand["baseline"]
            d = cand["diff"]["summary"]
            tag = "工作预览/不可作证据" if cand["is_working_preview"] else "已批准基线候选"
            lines.append(
                f"  {cand['snapshot_id']} · {tag} · 目标 {b['resolved']} · 捕获 {cand['captured_at_utc']} · 相对 active: 变{d['changed']} 增{d['added']} 删{d['removed']} 同{d['unchanged']}"
            )
            lines.append(f"    清单哈希 {cand['manifest_sha256']}")
    counts = payload["requests"]["counts"]
    lines.append("最近请求：" + " ".join(f"{k}={counts.get(k, 0)}" for k in REQUEST_STATUSES))
    for req in payload["requests"]["recent"][:5]:
        base = req["baseline"].get("label") or req["baseline"].get("mode")
        lines.append(f"  {req['request_id']} · {req['status']} · {base} · by {req['requested_by']} @ {req['created_at_utc']}")
        if req["status"] not in ("verified", "queued"):
            lines.append(f"    → {req['next_step']}")
    failure = payload.get("last_failure")
    if failure:
        lines.append(f"最近失败：[{failure['code']}] {failure['message']}")
        lines.append(f"  下一步：{failure['next_step']}")
    lines.append(f"隔离包累计 {payload['quarantine']['count_total']}；审计序号 {payload['audit_seq']}")
    return "\n".join(lines)
