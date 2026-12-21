"""Core classification: turn scan + evidence (+ explicit decisions) into a handoff."""

from __future__ import annotations

import datetime as _dt
import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple

from . import (
    ALL_DISPOSITIONS,
    CANDIDATE_STATUS,
    DISP_LABELS,
    DISP_NEW,
    DISP_REFRESH,
    DISP_STATUS_LABELS,
    DISP_TYPO,
    DISP_UNREVIEWED,
    GENERATOR_NAME,
    HANDOFF_SCHEMA,
    KIND_GAP,
    KIND_LABELS,
    KIND_MATCHED,
    KIND_ORDER,
    KIND_UNANNOTATED,
    KIND_UNKNOWN,
    __version__,
)
from .errors import OnboardingError
from .hints import title_hint_for
from .inputs import natural_key

GENERATED_AT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

TITLE_HINT_ORIGIN_LABELS = {
    "doxygen_brief": "Doxygen @brief",
    "symbol_name": "symbol name",
    "none": "none",
}

DISPOSITION_DEFS: Tuple[Dict[str, Any], ...] = (
    {
        "value": DISP_NEW,
        "label": DISP_LABELS[DISP_NEW],
        "exportable": True,
        "exportableToCandidateCsv": True,
        "meaning": "人工核实后确认为真实新增需求（尚未在 DOORS 中存在）。",
        "codeSideAction": "一般无需改注释；最终 ID 由 DOORS 命名规则与需求管理员确认。",
        "doorsAction": "进入候选补录建议清单；由需求管理员在 DOORS 正规流程中核实、人工撰写正文、评审并创建/审批。",
    },
    {
        "value": DISP_TYPO,
        "label": DISP_LABELS[DISP_TYPO],
        "exportable": False,
        "exportableToCandidateCsv": False,
        "meaning": "人工判断该引用很可能是写错的 ID（笔误或错模块）。",
        "codeSideAction": "在源码中修正 @satisfies 引用，重新评审并重新扫描/对账。",
        "doorsAction": "不创建需求、不导出任何清单。",
    },
    {
        "value": DISP_REFRESH,
        "label": DISP_LABELS[DISP_REFRESH],
        "exportable": False,
        "exportableToCandidateCsv": False,
        "meaning": "人工判断该 LLR 很可能已存在，但当前导入的 DOORS 快照未包含它。",
        "codeSideAction": "暂不改代码注释。",
        "doorsAction": "不新建 LLR；由需求管理员从 DOORS 重新导出包含该 LLR 的正确模块/基线的受控快照，导入平台后重新扫描对账。",
    },
)

def candidate_hint_display(candidate: Dict[str, Any]) -> str:
    origin = TITLE_HINT_ORIGIN_LABELS.get(candidate.get("suggestedTitleHintOrigin") or "none", "none")
    return "[code-context hint · " + origin + "; non-normative] " + (candidate.get("suggestedTitleHint") or "（无可用的代码提示）")


def candidate_notes_text(candidate: Dict[str, Any]) -> str:
    notes = (
        "SuggestedTitleHint 仅为代码上下文提示，不是需求标题；ProposedRequirementText 留空，"
        "须由需求作者在 DOORS 正规流程中撰写；Status=PROPOSED_NOT_APPROVED 仅表示候选建议未审批，"
        "不代表 DOORS 中已存在或已批准。"
    )
    if candidate.get("reviewer"):
        notes += " 评审人：" + str(candidate["reviewer"])
    if candidate.get("reviewNote"):
        notes += " 评审备注：" + str(candidate["reviewNote"])
    return notes


_SUGGESTED_ACTION_LABELS = {
    "no_import_needed": "无需导入",
    "supplement_code_evidence_or_confirm_not_built": "去代码侧补证据或确认未编译",
    "manual_review_required": "人工逐条判定",
    "route_to_doors_candidate_intake": "进入候选补录建议清单",
    "fix_code_annotation": "改代码注释并重新评审",
    "refresh_doors_snapshot": "仅补导 DOORS 快照",
    "review_annotation_coverage_optional": "可选检查标注覆盖",
}

_DECISION_ACTION = {
    DISP_UNREVIEWED: ("manual_review_required", "review"),
    DISP_NEW: ("route_to_doors_candidate_intake", "review"),
    DISP_TYPO: ("fix_code_annotation", "action"),
    DISP_REFRESH: ("refresh_doors_snapshot", "action"),
}

_DECISION_SUMMARY = {
    DISP_UNREVIEWED: "源码标注引用了当前 DOORS 快照中不存在的 ID；可能是笔误、错模块、快照未含该 LLR 或真实新增需求，平台不自动判定，等待人工逐条核实。",
    DISP_NEW: "已由人工标为“真新增候选”：仅进入候选补录建议清单，待需求管理员在 DOORS 正规流程中核实、撰写正文、评审与审批。",
    DISP_TYPO: "已由人工标为“疑似笔误”：应修正源码注释并重新评审，不向 DOORS 导入。",
    DISP_REFRESH: "已由人工标为“快照未含该 LLR”：只需从 DOORS 重新导出对应模块/基线的受控快照，不创建需求、不导出候选。",
}

_UNREVIEWED_ACTION = "逐条人工核实并明确处置：疑似笔误 → 改代码注释并重新评审；快照未含该 LLR → 仅从 DOORS 重新导出正确模块快照；真新增候选 → 在评审中标记后重新生成交接包。未处置前不导出。"
_TYPO_ACTION = "在源码中修正 @satisfies 引用并重新评审、重新扫描；不向 DOORS 导入任何内容，不进入候选清单。"
_REFRESH_ACTION = "不创建需求、不导出候选。由需求管理员从 DOORS 正规导出包含该 LLR 的对应模块/基线受控快照，重新导入平台并对账；若新快照仍无此 ID，再重新判定。"
_NEW_ACTION = "已进入“待回填 DOORS 候选补录建议清单”（Status=PROPOSED_NOT_APPROVED）：交需求管理员按 doors-intake-instructions.md 核实证据、在 DOORS 正规流程中人工撰写正文并评审审批；审批后从 DOORS 导出新快照回平台重扫对账。平台不写入 DOORS。"

READ_ONLY_BOUNDARIES: Tuple[str, ...] = (
    "DOORS 是 LLR 的唯一权威；平台只读快照、只做发现与编排。",
    "方向术语：从 DOORS 到平台 = 受控 DXL 导出快照 → 导入平台（只读，权威）；平台到 DOORS = 仅评审后候选需求补录建议清单（不是自动写入，也不是可导入 DOORS 的文件）。",
    "平台不连接 DOORS 写入、不自动写回、不创建或修改需求/基线/状态、不自动审批。若诉求是把代码标签或追溯链接直接导入 DOORS：当前设计不直接写；未来可审慎输出供需求管理员核对的只读反馈单，绝不自动落库。",
    "@satisfies 是开发声明线索，不是需求陈述、验证证明或批准依据；代码注释不会自动变成已批准需求，平台不伪造 LLR 标题、正文或批准状态。",
    "代码未知引用不等于“要新建的需求”：可能是笔误、错模块、快照未含该 LLR 或真实新增；未经人工逐条判定不会进入候选清单。",
    "DOORS 需求缺口不是往 DOORS 导入：去代码侧补 @satisfies 证据，或确认该 LLR 由当前编译配置未编译/未纳入的代码实现并记录评审结论。",
    "被当前配置排除的源码（测试、生成、工具链、非激活配置等）中的标签不计入证据、不参与对账，也不会被建议导入 DOORS；若排除不符合预期，应先修正配置并重新扫描。",
    "候选 CSV 的 Status=PROPOSED_NOT_APPROVED 只表示“候选建议、未审批”，不是 DOORS 的 Status 属性值，也不代表 DOORS 中已存在或已批准；ProposedRequirementText 由需求作者在 DOORS 正规流程中撰写，生成器留空。",
    "SuggestedTitleHint 只是从 Doxygen @brief 或符号名派生的代码上下文提示（code-context hint），不是需求标题，更不是批准需求。",
)

STEPS: Tuple[Dict[str, str], ...] = (
    {
        "id": "confirm-scope",
        "title": "确认扫描范围",
        "body": "核对当前编译配置、纳入证据的 targets 与源码，以及被排除的源码和原因。被排除源码中的标签不计入证据，也不会被建议导入 DOORS；若排除不符合预期，切换配置或修正 CMake 后重新扫描。",
    },
    {
        "id": "reconcile",
        "title": "与当前 DOORS 快照对账",
        "body": "平台只把纳入证据的源码与已导入的 DOORS 快照对账：已匹配 = 无需导入；DOORS 需求缺口 = 去代码侧补证据或确认未被本配置编译；代码未知引用 = 先人工核实；未标注源码为可选检查。",
    },
    {
        "id": "review",
        "title": "逐条人工判定代码未知引用",
        "body": "对每条未知引用明确选择：疑似笔误 / 快照未含该 LLR（仅补导快照）/ 真新增候选。未处置一律不导出。前端本地点击处置只改界面状态，不写回 artifact 或 DOORS；须把处置写入评审决策文件并重新运行生成器才会产生候选。",
    },
    {
        "id": "export",
        "title": "生成待回填 DOORS 的候选补录建议清单",
        "body": "只有已标为真新增候选的项进入 candidate-requirements.csv（PROPOSED_NOT_APPROVED）。SuggestedTitleHint 仅为代码上下文提示，ProposedRequirementText 留空、须由需求作者在 DOORS 正规流程中撰写；这不是可导入 DOORS 的已批准需求。",
    },
    {
        "id": "return",
        "title": "在 DOORS 正规流程处理后，重新导出快照回平台",
        "body": "需求管理员在 DOORS 正规流程中人工核实、创建 Draft/Proposed LLR、撰写正文、评审与审批（平台不写回、不自动创建）。审批后从 DOORS 用既有受控只读 DXL 模板导出新快照，校验后重新导入平台并重扫对账，新 ID 应显示为已匹配。",
    },
)


def utc_now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_generated_at(value: Optional[str]) -> str:
    if value is None:
        return utc_now_iso()
    if not isinstance(value, str) or not GENERATED_AT_RE.match(value):
        raise OnboardingError("E_GENERATED_AT", "--generated-at must look like 2026-12-17T06:00:00Z (UTC, seconds precision)")
    try:
        _dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise OnboardingError("E_GENERATED_AT", "--generated-at is not a valid calendar date/time") from None
    return value


def _site(model: Dict[str, Any], loc: Dict[str, Any]) -> Dict[str, Any]:
    hint, origin = title_hint_for(model, loc)
    return {
        "id": loc["uid"],
        "uid": loc["uid"],
        "file": loc["file"],
        "symbol": loc["symbol"],
        "line": loc["tagLine"],
        "anchorLine": loc["anchorLine"],
        "evidence": loc["evidence"],
        "rawValue": loc["rawValue"],
        "tag": loc["tag"],
        "titleHint": hint,
        "titleHintOrigin": origin,
        "titleHintIsNormative": False,
    }


def _site_sort_key(site: Dict[str, Any]) -> Tuple[Any, ...]:
    return (
        natural_key(site["file"]),
        site["line"],
        site["anchorLine"],
        natural_key(site["symbol"]),
        natural_key(site["evidence"]),
        natural_key(site["id"]),
    )


def _review_not_applicable() -> Dict[str, Any]:
    return {
        "disposition": "not_applicable",
        "dispositionLabel": "不适用（仅代码未知引用需要人工处置）",
        "reviewed": False,
        "exportable": False,
        "note": "",
        "reviewer": "",
        "source": "not_applicable",
    }


def _candidate_id(rid: str, used: set) -> str:
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", rid):
        base = "CAND-" + rid
    else:
        base = "CAND-" + hashlib.sha256(rid.encode("utf-8")).hexdigest()[:12]
    candidate = base
    n = 2
    while candidate in used:
        candidate = f"{base}-{n}"
        n += 1
    used.add(candidate)
    return candidate


def target_module_for(evidence: Dict[str, Any]) -> Tuple[str, str]:
    """Current-snapshot module name when unambiguous; else '' (admin confirms)."""
    modules = sorted({r["module"] for r in evidence["requirements"].values() if r.get("module")})
    if len(modules) == 1:
        return modules[0], "single-module-in-current-snapshot"
    if not modules:
        return "", "unresolved-no-module-in-snapshot"
    return "", "unresolved-multiple-modules-in-snapshot"


def _short_text(value: str, limit: int = 600) -> str:
    text = re.sub(r"\s+", " ", value).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def build_handoff(
    scan: Dict[str, Any],
    evidence: Dict[str, Any],
    decisions: Optional[Dict[str, Dict[str, str]]],
    decisions_sha256: Optional[str],
    generated_at: str,
    *,
    include_unannotated_sources: bool = False,
) -> Dict[str, Any]:
    """Classify every requirement/reference and return the handoff JSON object (pre-render)."""
    reqs: Dict[str, Dict[str, Any]] = evidence["requirements"]
    linked_by: Dict[str, List[Dict[str, Any]]] = {}
    orphan_by: Dict[str, List[Dict[str, Any]]] = {}
    annotated_files: set = set()
    for loc in evidence["locations"]:
        annotated_files.add(loc["file"])
        bucket = linked_by if loc["status"] == "linked" else orphan_by
        bucket.setdefault(loc["requirementId"], []).append(loc)

    decision_map: Dict[str, Dict[str, str]] = decisions or {}
    applied: List[Dict[str, Any]] = []
    ignored: List[Dict[str, Any]] = []
    unknown_ids = sorted(orphan_by, key=natural_key)
    unknown_id_set = set(unknown_ids)
    for rid, rec in decision_map.items():
        if rid in unknown_id_set:
            applied.append(
                {
                    "requirementId": rid,
                    "disposition": rec["disposition"],
                    "dispositionLabel": DISP_LABELS[rec["disposition"]],
                    "note": rec["note"],
                    "reviewer": rec["reviewer"],
                }
            )
        else:
            if rid in reqs:
                reason_code = "not_an_unknown_reference"
                reason = "该 ID 已在当前 DOORS 快照中（已匹配或属于需求缺口），不是代码未知引用；处置被忽略，绝不因此进入候选清单。"
            else:
                reason_code = "unknown_id_not_in_scan"
                reason = "当前证据模型中没有以该 ID 为观测值的代码未知引用（可能来自旧评审或已过期的处置）；处置被忽略。"
            ignored.append(
                {
                    "requirementId": rid,
                    "disposition": rec["disposition"],
                    "dispositionLabel": DISP_LABELS[rec["disposition"]],
                    "note": rec["note"],
                    "reviewer": rec["reviewer"],
                    "reasonCode": reason_code,
                    "reason": reason,
                }
            )

    items: List[Dict[str, Any]] = []
    matched_ids: List[str] = []
    gap_ids: List[str] = []

    # unknown_reference first: needs a human decision before anything can be exported.
    for rid in unknown_ids:
        sites = sorted((_site(evidence, loc) for loc in orphan_by[rid]), key=_site_sort_key)
        rec = decision_map.get(rid)
        disp = rec["disposition"] if rec else DISP_UNREVIEWED
        suggested_action, priority = _DECISION_ACTION[disp]
        hint = next((s["titleHint"] for s in sites if s.get("titleHint")), None)
        hint_origin = next((s["titleHintOrigin"] for s in sites if s.get("titleHint")), "none")
        items.append(
            {
                "id": rid,
                "requirementId": rid,
                "kind": KIND_UNKNOWN,
                "kindLabel": KIND_LABELS[KIND_UNKNOWN],
                "title": None,
                "summary": _DECISION_SUMMARY[disp],
                "reason": "当前 DOORS 快照中没有该 LLR ID，但纳入当前编译配置证据的源码标注引用了它（orphan / ORPHAN_REFERENCE）。",
                "recommendedAction": {
                    DISP_UNREVIEWED: _UNREVIEWED_ACTION,
                    DISP_NEW: _NEW_ACTION,
                    DISP_TYPO: _TYPO_ACTION,
                    DISP_REFRESH: _REFRESH_ACTION,
                }[disp],
                "priority": priority,
                "status": disp,
                "statusLabel": DISP_STATUS_LABELS[disp],
                "suggestedAction": suggested_action,
                "suggestedActionLabel": _SUGGESTED_ACTION_LABELS[suggested_action],
                "classification": KIND_UNKNOWN,
                "titleHint": hint,
                "titleHintOrigin": hint_origin,
                "titleHintIsNormative": False,
                "sites": sites,
                "siteCount": len(sites),
                "doors": None,
                "sourceFile": None,
                "review": {
                    "disposition": disp,
                    "dispositionLabel": DISP_LABELS[disp],
                    "reviewed": disp != DISP_UNREVIEWED,
                    "exportable": disp == DISP_NEW,
                    "note": rec["note"] if rec else "",
                    "reviewer": rec["reviewer"] if rec else "",
                    "source": "review_decisions" if rec else "default_unreviewed",
                },
                "exportableToCandidateCsv": disp == DISP_NEW,
            }
        )

    for rid in sorted(reqs, key=natural_key):
        req = reqs[rid]
        doors = {
            "status": req.get("doorsStatus") or None,
            "module": req.get("module") or None,
            "moduleVersion": req.get("moduleVersion") or None,
            "absoluteNumber": req.get("absoluteNumber") or None,
            "objectId": req.get("objectId") or None,
            "sourceKind": req.get("sourceKind") or None,
            "sourceFile": req.get("sourceFile") or None,
            "sourceRow": req.get("sourceRow"),
        }
        if rid in linked_by:
            matched_ids.append(rid)
            sites = sorted((_site(evidence, loc) for loc in linked_by[rid]), key=_site_sort_key)
            hint = next((s["titleHint"] for s in sites if s.get("titleHint")), None)
            hint_origin = next((s["titleHintOrigin"] for s in sites if s.get("titleHint")), "none")
            items.append(
                {
                    "id": rid,
                    "requirementId": rid,
                    "kind": KIND_MATCHED,
                    "kindLabel": KIND_LABELS[KIND_MATCHED],
                    "title": req.get("title") or "",
                    "summary": "当前 DOORS 快照中已有该 LLR，且纳入当前编译配置证据的源码中有有效 @satisfies 代码锚点。",
                    "reason": "代码锚点与当前 DOORS 快照匹配（linked）。",
                    "recommendedAction": "无需导入。保持 DOORS 为权威；若 DOORS 中的需求发生变更，按正规流程审批后重新导出快照回平台对账。",
                    "priority": "info",
                    "status": "matched",
                    "statusLabel": "无需导入 DOORS",
                    "suggestedAction": "no_import_needed",
                    "suggestedActionLabel": _SUGGESTED_ACTION_LABELS["no_import_needed"],
                    "classification": KIND_MATCHED,
                    "titleHint": hint,
                    "titleHintOrigin": hint_origin,
                    "titleHintIsNormative": False,
                    "sites": sites,
                    "siteCount": len(sites),
                    "doors": doors,
                    "sourceFile": None,
                    "review": _review_not_applicable(),
                    "exportableToCandidateCsv": False,
                }
            )
        else:
            gap_ids.append(rid)
            items.append(
                {
                    "id": rid,
                    "requirementId": rid,
                    "kind": KIND_GAP,
                    "kindLabel": KIND_LABELS[KIND_GAP],
                    "title": req.get("title") or "",
                    "summary": "该 LLR 在当前 DOORS 快照中存在，但在纳入当前编译配置证据的源码中没有有效 @satisfies 代码锚点。",
                    "reason": "DOORS 快照有需求、当前配置证据无锚点（no-code-anchor）。",
                    "recommendedAction": "去代码侧处理：为它补充有效 @satisfies 标注并重新评审、扫描；或确认它由当前编译配置未编译/未纳入的代码实现，并在评审中记录结论。不是往 DOORS 导入，绝不进入候选清单。",
                    "priority": "action",
                    "status": "gap_no_code_anchor",
                    "statusLabel": "待代码侧补证据",
                    "suggestedAction": "supplement_code_evidence_or_confirm_not_built",
                    "suggestedActionLabel": _SUGGESTED_ACTION_LABELS["supplement_code_evidence_or_confirm_not_built"],
                    "classification": KIND_GAP,
                    "titleHint": None,
                    "titleHintOrigin": "none",
                    "titleHintIsNormative": False,
                    "sites": [],
                    "siteCount": 0,
                    "doors": doors,
                    "sourceFile": None,
                    "review": _review_not_applicable(),
                    "exportableToCandidateCsv": False,
                }
            )

    # Optional P1 view: included source files with no valid annotation and no
    # annotation hint in the scan. Never counted as evidence, never exported.
    unannotated_count = 0
    if include_unannotated_sources:
        for detail in scan["includedSourceDetails"]:
            f = detail["file"]
            if f in annotated_files or detail.get("annotationHintCount", 0) > 0:
                continue
            if detail.get("scope") == "generated":
                continue
            unannotated_count += 1
            items.append(
                {
                    "id": "source:" + f,
                    "requirementId": None,
                    "kind": KIND_UNANNOTATED,
                    "kindLabel": KIND_LABELS[KIND_UNANNOTATED],
                    "title": None,
                    "summary": "该源码文件在当前编译配置证据范围内，但没有任何有效的 @satisfies 标注。",
                    "reason": "扫描范围纳入了该文件，当前证据模型中没有来自该文件的代码锚点或未知引用。",
                    "recommendedAction": "可选：由开发/评审确认该文件确实无需追溯到 LLR，或补充有效 @satisfies 标注并重新评审、扫描。与 DOORS 导入无关，不会产生候选。",
                    "priority": "optional",
                    "status": "optional_review",
                    "statusLabel": "可选检查",
                    "suggestedAction": "review_annotation_coverage_optional",
                    "suggestedActionLabel": _SUGGESTED_ACTION_LABELS["review_annotation_coverage_optional"],
                    "classification": KIND_UNANNOTATED,
                    "titleHint": None,
                    "titleHintOrigin": "none",
                    "titleHintIsNormative": False,
                    "sites": [],
                    "siteCount": 0,
                    "doors": None,
                    "sourceFile": f,
                    "review": _review_not_applicable(),
                    "exportableToCandidateCsv": False,
                }
            )

    kind_rank = {k: i for i, k in enumerate(KIND_ORDER)}
    items.sort(key=lambda it: (kind_rank[it["kind"]], natural_key(it["id"])))
    unknown_items = [it for it in items if it["kind"] == KIND_UNKNOWN]

    by_disp = {d: 0 for d in ALL_DISPOSITIONS}
    for it in unknown_items:
        by_disp[it["review"]["disposition"]] += 1

    module_target, module_target_rule = target_module_for(evidence)
    candidates: List[Dict[str, Any]] = []
    used_cids: set = set()
    for it in unknown_items:
        if not it["review"]["exportable"]:
            continue
        sites = it["sites"]
        hint = it.get("titleHint") or "（无可用的代码提示）"
        hint_origin = it.get("titleHintOrigin") or "none"
        candidate = {
            "candidateId": _candidate_id(it["id"], used_cids),
            "observedLLRID": it["id"],
            "suggestedTitleHint": hint,
            "suggestedTitleHintOrigin": hint_origin,
            "suggestedTitleHintIsNormative": False,
            "suggestedTitleHintDisplay": "",
            "proposedRequirementText": "",
            "proposedRequirementTextState": "AWAITING_REQUIREMENT_AUTHOR",
            "doorsTargetModule": module_target,
            "doorsTargetModuleRule": module_target_rule,
            "evidenceFile": " | ".join(s["file"] for s in sites),
            "evidenceSymbol": " | ".join(s["symbol"] for s in sites),
            "evidenceLine": " | ".join(str(s["line"]) for s in sites),
            "annotationEvidence": " | ".join(s["evidence"] for s in sites),
            "status": CANDIDATE_STATUS,
            "reviewDisposition": DISP_NEW,
            "sourceConfig": scan["config"],
            "generatedAt": generated_at,
            "reviewer": it["review"]["reviewer"],
            "reviewNote": it["review"]["note"],
            "notes": "",
            "sites": sites,
        }
        candidate["suggestedTitleHintDisplay"] = candidate_hint_display(candidate)
        candidate["notes"] = candidate_notes_text(candidate)
        candidates.append(candidate)

    linked_count = sum(1 for loc in evidence["locations"] if loc["status"] == "linked")
    orphan_count = len(evidence["locations"]) - linked_count
    excluded_with_hints = [s for s in scan["excludedSources"] if s.get("annotationHintCount", 0) > 0]
    excluded_hint_ids = sorted({i for s in excluded_with_hints for i in s.get("annotationHintIds", [])}, key=natural_key)

    counts: Dict[str, Any] = {
        "includedSources": len(scan["includedSources"]),
        "excludedSources": len(scan["excludedSources"]),
        "includedTargets": len(scan["targets"]),
        "excludedTargets": len(scan["excludedTargets"]),
        "requirementsInSnapshot": len(reqs),
        "annotations": len(evidence["locations"]),
        "validAnnotations": linked_count,
        "orphanAnnotations": orphan_count,
        "matchedRequirements": len(matched_ids),
        "doorsGaps": len(gap_ids),
        "unknownReferences": len(unknown_ids),
        "unknownSites": orphan_count,
        "unknownUnreviewed": by_disp[DISP_UNREVIEWED],
        "unknownNewRequirementCandidates": by_disp[DISP_NEW],
        "unknownSuspectTypo": by_disp[DISP_TYPO],
        "unknownSnapshotToRefresh": by_disp[DISP_REFRESH],
        "unannotatedSources": unannotated_count,
        "candidateRows": len(candidates),
        "reviewDecisionsProvided": decisions is not None,
        "reviewDecisionsApplied": len(applied),
        "reviewDecisionsIgnored": len(ignored),
        "sitesDeduplicated": evidence["duplicateSitesRemoved"],
        "unknownByDisposition": {d: by_disp[d] for d in ALL_DISPOSITIONS},
    }

    scope: Dict[str, Any] = {
        "config": scan["config"],
        "configDetail": scan["configDetail"],
        "targets": scan["targets"],
        "excludedTargets": scan["excludedTargets"],
        "includedSources": scan["includedSources"],
        "excludedSources": scan["excludedSources"],
        "includedSourceCount": len(scan["includedSources"]),
        "excludedSourceCount": len(scan["excludedSources"]),
        "summary": (
            f"当前编译配置“{scan['config']}”将 {len(scan['includedSources'])} 个源码文件纳入证据范围，"
            f"排除 {len(scan['excludedSources'])} 个源码文件；被排除源码中的标签不计入证据。"
        ),
        "excludedNote": "被排除源码（测试、生成、工具链、非激活配置或未被当前编译目标引用等）中的 @satisfies 标签不计入证据、不参与对账、也不会被建议导入 DOORS。若排除不符合预期，请切换编译配置或修正 CMake 配置后重新扫描。",
        "excludedImpact": {
            "sourcesWithAnnotationHints": len(excluded_with_hints),
            "llrIds": excluded_hint_ids,
            "note": "以上仅是扫描器在“已排除源码”中看到的注释线索，不是有效证据，不计入任何匹配、缺口或未知引用，也不建议据此导入 DOORS。",
        },
    }

    snapshot_modules = sorted({r.get("module") for r in reqs.values() if r.get("module")}, key=natural_key)
    handoff: Dict[str, Any] = {
        "schema": HANDOFF_SCHEMA,
        "generatedAt": generated_at,
        "generator": {"name": GENERATOR_NAME, "version": __version__},
        "demo": bool(evidence.get("demo")) if evidence.get("demo") is not None else False,
        "project": evidence["project"],
        "scope": scope,
        "doorsSnapshot": {
            "modules": snapshot_modules,
            "snapshots": evidence.get("snapshots", []),
            "targetModuleForCandidates": module_target,
            "targetModuleRule": module_target_rule,
            "note": "对账基准是平台当前已导入的 DOORS 快照（只读）；候选的目标模块仅在当前快照模块名唯一时给出，否则留空由需求管理员在 DOORS 中确认。",
        },
        "counts": counts,
        "itemOrder": list(KIND_ORDER),
        "items": items,
        "candidates": candidates,
        "review": {
            "dispositions": list(DISPOSITION_DEFS),
            "defaultDisposition": DISP_UNREVIEWED,
            "defaultDispositionLabel": DISP_LABELS[DISP_UNREVIEWED],
            "exportableValues": [DISP_NEW],
            "exportRule": "仅 kind=unknown_reference 且 review.disposition=new_requirement_candidate（review.exportable=true）的项进入 candidates 与 candidate-requirements.csv；其余项一律不导出。",
            "decisionsProvided": decisions is not None,
            "decisionsSha256": decisions_sha256,
            "applied": applied,
            "ignored": ignored,
            "localUiNote": "在界面上点击处置只会改本地 UI 状态，不写回本文件或 DOORS。要生成候选，请把处置写入评审决策文件并交给生成器重新运行。",
        },
        "candidatePackage": {
            "csvFilename": "candidate-requirements.csv",
            "rowCount": len(candidates),
            "statusValue": CANDIDATE_STATUS,
            "proposedRequirementTextPolicy": "留空（空字符串）；必须由需求作者在 DOORS 正规流程中撰写，生成器不从代码注释自动生成需求正文。",
            "suggestedTitleHintPolicy": "仅代码上下文提示（Doxygen @brief 或符号名派生），不是需求标题；CSV 中以 “[code-context hint · <来源>; non-normative]” 前缀标明。",
            "notApprovedNote": "候选清单是待评审建议，不是已批准需求，也不是可导入 DOORS 的文件；Status=PROPOSED_NOT_APPROVED 不是 DOORS 的 Status 值。",
        },
        "instructions": {
            "title": "DOORS 交接中心",
            "readOnly": True,
            "writesBackToDoors": False,
            "autoCreatesRequirements": False,
            "steps": list(STEPS),
            "boundaries": list(READ_ONLY_BOUNDARIES),
            "directionTerminology": [
                {
                    "direction": "DOORS → 平台",
                    "name": "受控 DXL 导出快照 → 导入平台",
                    "authority": "权威需求来源的只读快照",
                    "description": "只有从 DOORS 正规导出的 doors-csv-v1 快照才是 LLR 的权威输入；审批后导出新快照回平台重新对账。",
                },
                {
                    "direction": "平台 → DOORS",
                    "name": "候选需求补录建议清单（仅评审后；不是自动写入）",
                    "authority": "待评审建议（Proposed / Not approved）",
                    "description": "只有人工标为真新增候选的代码未知引用才进入候选清单，交需求管理员在 DOORS 正规流程中人工处理；平台不写回 DOORS。",
                },
            ],
            "intakeInstructions": "doors-intake-instructions.md",
            "reviewChecklist": "handoff-review-checklist.md",
        },
        "documents": {},
        "inputs": {
            "scan": {"sha256": scan["sha256"]},
            "evidenceModel": {"sha256": evidence["sha256"]},
            "reviewDecisions": {"provided": decisions is not None, "sha256": decisions_sha256},
        },
    }
    return handoff


def sanitize_for_markdown(value: Any, limit: int = 400) -> str:
    """Collapse to single-line plain text safe for a Markdown inline code span."""
    text = "" if value is None else str(value)
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text
