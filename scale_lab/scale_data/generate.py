#!/usr/bin/env python3
"""Generate a deterministic 6,000-requirement TraceWeave scale fixture.

Usage (from the repository root):

    python3 scale_lab/scale_data/generate.py --out-dir scale_lab/build

The output is a drop-in TraceModel v1 extended JSON:

    scale_lab/build/trace-model.json            base model (3,600 LLR + code locations)
    scale_lab/build/trace-model.extended.json   base + hierarchy overlay (6,000 requirements)
    scale_lab/build/fixture-summary.json        measured counts, hashes, samples, path counts

Shape notes for UI integrators
------------------------------
* ``hierarchy.requirements`` is TOP(600) -> HLR(1800) -> LLR(3600) in that order.
* ``hierarchy.links`` is a DAG of adjacent-level edges only.  It contains
  multi-parent nodes, a public TOP and a hub HLR with >= 300 direct LLR children.
* ``hierarchy.index.byRequirement`` is deliberately **empty** for this fixture.
  Materialising transitive closures for 6k nodes would add megabytes and would
  encourage full-graph traversal.  Build direct adjacency from ``links``; use
  bounded traversal / DP for paths and counts.
* ``codeContents`` is empty: this fixture tests navigation, not source rendering.
* Everything is synthetic ("合成规模压测数据").  Titles and requirement text are
  generated from domain word lists and numeric templates; they are not real
  engineering requirements.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

SEED = 20261217
PROFILE = {
    "name": "traceweave-scale-6000-v1",
    "top": 600,
    "hlr": 1800,
    "llr": 3600,
    "seed": SEED,
}

RELATION_LABEL = {"derives": "派生分解", "refines": "细化说明"}

_DOMAINS = [
    "大气数据", "静压", "动压", "总温", "总压", "气压高度", "垂直速度", "校准空速",
    "马赫数", "迎角", "总温修正", "冗余通道", "采样时钟", "校准参数", "配置表",
    "传感器输入", "高度趋势", "空速趋势", "温度补偿", "压力原始码值",
]
_FEATURES = [
    "新鲜度", "量程", "变化率", "一致性", "溢出保护", "边界判定", "交叉校验", "CRC 校验",
    "奇偶校验", "回绕处理", "低通滤波", "超时监控", "降级切换", "上电自检", "周期调度",
    "数值锁存", "零点偏置", "斜率补偿", "分辨率", "量化误差", "延迟补偿", "通道仲裁",
    "故障隔离", "冻结检测", "复位恢复", "窗口比较", "滑动均值", "峰值保持", "标定写入",
    "版本识别", "健康状态", "故障上报", "看门狗喂狗", "阈值告警", "传感器选取",
    "权重分配", "线性插值", "外推保护", "符号处理",
]
_MECHANISMS = ["需求", "功能要求", "性能要求", "接口要求", "可靠性要求", "算法要求", "约束", "设计要求"]
_SUBJECTS = [
    "采样通道", "计算任务", "监控逻辑", "配置服务", "告警管理", "输入仲裁", "健康管理",
    "输出选择", "标定模块", "周期调度器", "数据记录", "通信接口", "冗余切换", "自检任务",
]


def _digest(*parts: object) -> bytes:
    return hashlib.sha256(":".join(str(p) for p in parts).encode("utf-8")).digest()


def _pick(items: list[str], d: bytes, offset: int) -> str:
    return items[d[offset] % len(items)]


def _id(level: str, index: int) -> str:
    return f"SSY-{level}-{index:04d}"


def _title(level: str, rid: str) -> str:
    d = _digest("title", SEED, rid)
    subject = _pick(_SUBJECTS, d, 0)
    domain = _pick(_DOMAINS, d, 1)
    feature = _pick(_FEATURES, d, 2)
    feature2 = _pick(_FEATURES, d, 3)
    if level == "TOP":
        templates = [
            "提供可信的{subject}{domain}与{feature}能力",
            "确保{domain}在全部运行阶段满足{feature}与{feature2}目标",
            "构建可验证的{subject}{feature}机制以支撑{domain}输出",
        ]
        return templates[d[4] % len(templates)].format(
            subject=subject, domain=domain, feature=feature, feature2=feature2
        )
    if level == "HLR":
        templates = [
            "{domain}{feature}{mech}",
            "{subject}应满足{domain}{feature}的{mech}",
            "定义{subject}{feature}与{feature2}的{mech}",
        ]
        return templates[d[4] % len(templates)].format(
            subject=subject, domain=domain, feature=feature, feature2=feature2, mech=_pick(_MECHANISMS, d, 5)
        )
    templates = [
        "{domain}{feature}的判定与{feature2}处理",
        "{subject}{feature}超限时的降级输出策略",
        "{domain}{feature}在边界条件下的计算规则",
        "对{subject}执行{feature}并上报{feature2}状态",
    ]
    return templates[d[4] % len(templates)].format(
        subject=subject, domain=domain, feature=feature, feature2=feature2
    )


def _text(level: str, rid: str) -> str:
    d = _digest("text", SEED, rid)
    subject = _pick(_SUBJECTS, d, 0)
    domain = _pick(_DOMAINS, d, 1)
    feature = _pick(_FEATURES, d, 2)
    feature2 = _pick(_FEATURES, d, 3)
    period = 5 * (1 + d[4] % 12)            # 5..60 ms
    threshold = 10 * (1 + d[5] % 60)          # 10..600
    count = 2 + d[6] % 7                      # 2..8
    width = 16 + 8 * (d[7] % 3)               # 16/24/32 bit
    wrap = 2 ** width
    if level == "TOP":
        templates = [
            "系统应对{domain}和{subject}提供确定、可重复的{feature}能力，使飞行参数在正常、降级与复位三种状态下均具有可验证的输出。顶层目标由下级需求逐层分解，任何未建立有效分解的条目必须作为缺口显式报告。本条为合成规模压测数据。",
            "在全部允许的运行阶段，平台应获取可信的{domain}输入，完成{feature}与{feature2}前置处理，并向使用方提供带状态标记的数据。正常与异常路径都必须可追溯到子需求及实现证据，不得以推断补全缺失关系。本条为合成规模压测数据。",
            "为{subject}建立{feature}与{feature2}目标：输入有效时在规定周期内给出一致结果，输入无效时进入已声明的降级路径并记录原因。目标应在下级需求中拆分为可判定的边界条件。本条为合成规模压测数据。",
        ]
    elif level == "HLR":
        templates = [
            "{subject}应在{period} ms 的调度周期内完成{domain}{feature}计算。当输入位于允许量程内时，输出偏差不得超过 ±{threshold} 个计数单位；当输入超时、越界或校验失败时，应在下一周期内置位无效标志并保持上一有效输出。对{feature2}相关的边界条件必须给出明确的判定结果。本条为合成规模压测数据。",
            "针对{domain}的{feature}，{subject}应按 {width} 位无符号或补码约定执行计算，并在模 {wrap} 的算术范围内处理回绕。连续 {count} 个周期输入保持异常时进入降级状态；恢复正常后连续 {count} 个周期有效方可退出。所有阈值应可配置并由配置表校验。本条为合成规模压测数据。",
            "{subject}应为{domain}提供{feature}与{feature2}两种判定，判定周期不大于 {period} ms，边界值本身按有效处理。判定结果与原始采样时间戳一并输出，时间戳陈旧超过 {threshold} ms 时不得用于控制律。诊断计数按通道独立累加，饱和后不得回绕为零。本条为合成规模压测数据。",
        ]
    else:
        templates = [
            "当{domain}的{feature}条件成立时，{subject}应在 {period} ms 内计算并输出结果，结果以 {width} 位有符号整数表示并按确定性规则舍入。若输入超出 ±{threshold} 的范围，则置位越界标志，保持上一有效值，并在连续 {count} 个周期恢复正常后清除标志。边界值按有效处理。不得发生未定义行为或静默截断。本条为合成规模压测数据。",
            "对{subject}执行{feature}检查：取当前计数与上一有效值之差并按模 {wrap} 的无符号算术计算；差值大于 {threshold} 时判为异常，输出无效状态并记录一次诊断事件。异常持续 {count} 个周期后进入降级模式，任一周期的校验失败均使{feature2}结果保持无效，直到重新初始化成功。本条为合成规模压测数据。",
            "配置表写入{domain}的{feature}参数前，{subject}应校验范围、长度与 CRC。参数范围为 0 至 {threshold}，步长为 1；校验失败时拒绝整次写入并保留旧值，同时上报错误码。成功写入后应在 {period} ms 内生效，且在下一个调度周期之前不得读取到半更新的参数。{feature2}状态应与生效版本绑定。本条为合成规模压测数据。",
            "{subject}按周期 {period} ms 读取{domain}输入并计算{feature}。若连续 {count} 个周期未收到新样本，则将样本判为陈旧并输出无效；若样本时间戳相对当前计数超前，则按模 {wrap} 差值得到的巨大年龄处理为陈旧。{feature2}的中间值以 {width} 位宽度计算，溢出时饱和到最大值。本条为合成规模压测数据。",
        ]
    return templates[d[8] % len(templates)].format(
        domain=domain, subject=subject, feature=feature, feature2=feature2,
        period=period, threshold=threshold, count=count, width=width, wrap=wrap,
    )


def _req_source(level: str, ordinal: int) -> dict[str, Any]:
    return {
        "kind": "doors",
        "module": f"/SSY_TraceWeave/SCALE/{level}",
        "moduleVersion": "C.1",
        "absoluteNumber": str(300000 + ordinal),
        "objectId": str(8000000 + ordinal),
        "status": "Synthetic-Scale",
        "modified": "1794992400",
        "file": f"scale/{level}_Snapshot.doors.csv",
        "row": ordinal + 2 if level == "TOP" else ordinal + 2,
    }


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _json_bytes(obj: Any) -> bytes:
    # Compact, deterministic UTF-8: no spaces, no ASCII escaping for Chinese.
    return (json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=False) + "\n").encode("utf-8")


def _reachable(start: str, adjacency: dict[str, list[str]]) -> set[str]:
    seen: set[str] = set()
    stack = list(adjacency.get(start, ()))
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(adjacency.get(cur, ()))
    return seen


def _build_links(top_n: int, hlr_n: int, llr_n: int, rng: random.Random):
    """Return (top_to_high_edges, high_to_low_edges) as sorted unique (u_idx, d_idx)."""
    # ---- TOP -> HLR -------------------------------------------------------
    # The last 5 TOPs deliberately have no HLR children (downstream gaps).
    top_pool = top_n - 5                                   # 0..594
    gap_up_hlr = set(range(hlr_n - 10, hlr_n))             # last 10 HLRs have no TOP parent
    t2h: set[tuple[int, int]] = set()
    for h_idx in range(hlr_n):
        if h_idx in gap_up_hlr:
            continue
        primary = (h_idx * 13 + (h_idx // 600) * 7) % top_pool
        t2h.add((primary, h_idx))
        for _ in range(rng.randint(0, 3)):
            t2h.add((rng.randrange(top_pool), h_idx))
    # Public TOP: TOP-0001 is an additional parent of ~480 HLRs -> fan-out >= 300.
    for h_idx in range(20, 500):
        if h_idx not in gap_up_hlr:
            t2h.add((0, h_idx))
    # Hub HLR-0007 receives 320 TOP parents -> hundreds of TOP->HLR->LLR chains.
    HUB_HLR_IDX = 6
    for t_idx in range(320):
        t2h.add((t_idx, HUB_HLR_IDX))

    # ---- HLR -> LLR -------------------------------------------------------
    # HLRs 1750..1799 and the last 30 LLRs deliberately have no HLR->LLR edge.
    hlr_pool = hlr_n - 50                                 # 0..1749
    no_parent_llr = set(range(llr_n - 30, llr_n))          # last 30 LLRs: upstream gap
    h2l: set[tuple[int, int]] = set()
    for l_idx in range(llr_n):
        if l_idx in no_parent_llr:
            continue
        primary = (l_idx * 17 + (l_idx // 250) * 11) % hlr_pool
        h2l.add((primary, l_idx))
        for _ in range(rng.randint(0, 3)):
            h2l.add((rng.randrange(hlr_pool), l_idx))
    # High-fan-out HLR: SSY-HLR-0007 is an additional parent of LLR-0001..0340.
    HUB_LLR_CHILDREN = 340
    for l_idx in range(HUB_LLR_CHILDREN):
        h2l.add((HUB_HLR_IDX, l_idx))
    return sorted(t2h, key=lambda e: (e[0], e[1])), sorted(h2l, key=lambda e: (e[0], e[1]))


def generate(out_dir: str | os.PathLike[str] | None = None, seed: int = SEED) -> dict[str, Any]:
    started = time.perf_counter()
    out = Path(out_dir) if out_dir is not None else Path(__file__).resolve().parent.parent / "build"
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    # The profile's graph construction has fixed topology landmarks; changing the
    # seed changes words/edge sampling but not the 600/1800/3600 counts.
    top_n, hlr_n, llr_n = PROFILE["top"], PROFILE["hlr"], PROFILE["llr"]
    rng = random.Random(seed)
    t2h, h2l = _build_links(top_n, hlr_n, llr_n, rng)

    # ---- requirements -----------------------------------------------------
    top_ids = [_id("TOP", i + 1) for i in range(top_n)]
    hlr_ids = [_id("HLR", i + 1) for i in range(hlr_n)]
    llr_ids = [_id("LLR", i + 1) for i in range(llr_n)]
    titles: dict[str, str] = {}
    reqs_h: list[dict[str, Any]] = []
    ordinal = 0
    for level, ids in (("TOP", top_ids), ("HLR", hlr_ids), ("LLR", llr_ids)):
        for rid in ids:
            title = _title(level, rid)
            titles[rid] = title
            reqs_h.append({
                "id": rid, "level": level, "title": title, "text": _text(level, rid),
                "source": _req_source(level, ordinal),
            })
            ordinal += 1
    base_requirements = [dict(r) for r in reqs_h if r["level"] == "LLR"]

    # ---- links (compact, deterministic) -----------------------------------
    links: list[dict[str, Any]] = []
    seq = 0
    for u, d in t2h:
        seq += 1
        links.append({
            "id": f"link-{seq:06d}", "upstreamId": top_ids[u], "downstreamId": hlr_ids[d],
            "upstreamLevel": "TOP", "downstreamLevel": "HLR",
            "relation": "derives", "relationLabel": RELATION_LABEL["derives"],
            "status": "active", "linkType": "Derives",
        })
    top2high_n = seq
    for u, d in h2l:
        seq += 1
        links.append({
            "id": f"link-{seq:06d}", "upstreamId": hlr_ids[u], "downstreamId": llr_ids[d],
            "upstreamLevel": "HLR", "downstreamLevel": "LLR",
            "relation": "refines", "relationLabel": RELATION_LABEL["refines"],
            "status": "active", "linkType": "Refines",
        })
    high2low_n = seq - top2high_n
    total_links = seq

    # ---- adjacency (in memory only for stats / path counts) ---------------
    parents: dict[str, set[str]] = defaultdict(set)
    children: dict[str, set[str]] = defaultdict(set)
    for e in links:
        parents[e["downstreamId"]].add(e["upstreamId"])
        children[e["upstreamId"]].add(e["downstreamId"])
    parents_l = {k: sorted(v) for k, v in parents.items()}
    children_l = {k: sorted(v) for k, v in children.items()}

    # ---- trace gaps (hierarchy-level only) --------------------------------
    trace_gaps: list[dict[str, Any]] = []
    for r in reqs_h:
        rid, level = r["id"], r["level"]
        if level != "TOP" and not parents_l.get(rid):
            trace_gaps.append({
                "requirementId": rid, "level": level, "title": r["title"],
                "missing": "upstream", "reason": "no-upstream-trace-link",
            })
        if level != "LLR" and not children_l.get(rid):
            trace_gaps.append({
                "requirementId": rid, "level": level, "title": r["title"],
                "missing": "downstream", "reason": "no-downstream-trace-link",
            })

    # ---- code locations ----------------------------------------------------
    LINKED_LLR_COUNT = 3240          # 90% of 3600 have at least one valid code anchor
    FILE_COUNT = 96
    code_locations: list[dict[str, Any]] = []
    gi = 0
    linked_llr_ids = set(llr_ids[:LINKED_LLR_COUNT])
    for l_idx in range(LINKED_LLR_COUNT):
        rid = llr_ids[l_idx]
        nloc = 2 if l_idx % 5 in (0, 1, 2) else 1   # avg 1.6 -> 5,184 linked locations
        for _ in range(nloc):
            file_idx = gi % FILE_COUNT
            occurrence = gi // FILE_COUNT
            anchor_line = 40 + occurrence * 18 + (file_idx % 5)
            symbol = f"adm_scale_{gi + 1:05d}"
            code_locations.append({
                "uid": f"loc-{gi + 1:06d}", "requirementId": rid,
                "file": f"src/scale/adm_{file_idx:03d}.c", "symbol": symbol,
                "signature": f"int32_t {symbol}(int32_t value)",
                "anchorLine": anchor_line, "commentStartLine": anchor_line - 8,
                "commentEndLine": anchor_line - 1, "endLine": anchor_line + 6,
                "tag": "@satisfies", "tagLine": anchor_line - 2, "rawValue": rid,
                "evidence": f"@satisfies {rid}", "status": "linked",
            })
            gi += 1
    linked_locations = gi
    orphan_refs: list[dict[str, Any]] = []
    ORPHAN_COUNT = 24
    for j in range(ORPHAN_COUNT):
        target = f"SSY-LLR-{9001 + j}"
        gi += 1
        file_idx = gi % FILE_COUNT
        occurrence = gi // FILE_COUNT
        anchor_line = 40 + occurrence * 18 + (file_idx % 5)
        symbol = f"adm_scale_orphan_{j + 1:03d}"
        loc = {
            "uid": f"loc-{gi:06d}", "requirementId": target,
            "file": f"src/scale/adm_{file_idx:03d}.c", "symbol": symbol,
            "signature": f"int32_t {symbol}(int32_t value)",
            "anchorLine": anchor_line, "commentStartLine": anchor_line - 8,
            "commentEndLine": anchor_line - 1, "endLine": anchor_line + 6,
            "tag": "@satisfies", "tagLine": anchor_line - 2, "rawValue": target,
            "evidence": f"@satisfies {target}", "status": "orphan",
        }
        code_locations.append(loc)
        orphan_refs.append({
            "requirementId": target, "file": loc["file"], "line": loc["tagLine"],
            "symbol": symbol, "uid": loc["uid"], "evidence": loc["evidence"],
        })
    code_gaps = [
        {"requirementId": rid, "title": titles[rid], "reason": "未找到有效的代码锚点（合成规模压测）"}
        for rid in llr_ids[LINKED_LLR_COUNT:]
    ]
    covered = sum(1 for rid in llr_ids if rid in linked_llr_ids)
    coverage_pct = round(covered * 100.0 / llr_n, 1)

    # ---- path counts (exact, dynamic programming on the DAG) ---------------
    # top_to_hlr[hlr] = number of distinct TOP->HLR chains ending at that HLR.
    top_to_hlr: dict[str, int] = {}
    for h in hlr_ids:
        top_to_hlr[h] = sum(1 for _ in parents_l.get(h, ()))   # each TOP->HLR edge is one chain
    chains_to_llr: dict[str, int] = {}
    for l in llr_ids:
        chains_to_llr[l] = sum(top_to_hlr.get(h, 0) for h in parents_l.get(l, ()))
    total_chains = sum(chains_to_llr.values())
    hub = "SSY-HLR-0007"
    hub_parents = parents_l.get(hub, [])
    hub_children = children_l.get(hub, [])
    top0 = top_ids[0]
    top0_children = set(children_l.get(top0, []))
    top0_descendants = _reachable(top0, children_l)
    top0_paths_to_llr = sum(
        1 for l in llr_ids if any(h in top0_children for h in parents_l.get(l, ()))
    )
    # Direct code blocks per LLR (for UI's "code anchors" count).
    code_count_by_llr: Counter[str] = Counter()
    for loc in code_locations:
        if loc["status"] == "linked":
            code_count_by_llr[loc["requirementId"]] += 1

    # Multi-parent / multi-child counts (distinct nodes, not edges).
    multi_up = sum(1 for n in [*hlr_ids, *llr_ids] if len(parents_l.get(n, ())) > 1)
    multi_down = sum(1 for n in [*top_ids, *hlr_ids] if len(children_l.get(n, ())) > 1)
    stats_h = {
        "top": top_n, "high": hlr_n, "low": llr_n, "requirements": top_n + hlr_n + llr_n,
        "links": total_links, "topToHigh": top2high_n, "highToLow": high2low_n,
        "rawLinkRows": total_links, "unresolvedLinks": 0,
        "traceGaps": len(trace_gaps), "issues": 0, "reversedLinks": 0,
        "multiUpstreamRequirements": multi_up, "multiDownstreamRequirements": multi_down,
        # Extra scale-fixture counters (allowed by the type's index signature).
        "codeLocations": len(code_locations), "validCodeLocations": linked_locations,
        "codeLinkedLow": covered, "codeGaps": len(code_gaps), "orphanReferences": ORPHAN_COUNT,
        "totalPathsTopToLow": total_chains,
    }
    stats_base = {
        "requirements": llr_n, "covered": covered, "gaps": len(code_gaps),
        "coveragePct": coverage_pct, "validLocations": linked_locations,
        "orphanReferences": ORPHAN_COUNT, "totalAnnotations": len(code_locations),
        "issues": 0,
    }
    generated_at = "2026-12-17T00:00:00Z"
    base: dict[str, Any] = {
        "schemaVersion": "traceweave/v1",
        "project": {
            "id": "SSY-SCALE-6000",
            "name": "大气数据监控器 · 6000 条规模压测（合成）",
            "englishName": "ADM Synthetic Scale Fixture 6000",
            "description": "仅用于规模、性能与交互压测的合成数据；不是真实需求、真实 DOORS 导出或适航证据。",
            "baseline": "ADM-SCALE-SYNTHETIC-6000",
            "snapshotDate": "2026-12-17",
            "targetStandardProfile": "DO-178C Level C 风格 · 合成规模压测（非认证）",
        },
        "generatedAt": generated_at,
        "tool": {"name": "scale_lab.scale_data.generate", "version": "1.0.0"},
        "sources": {"doorsSnapshots": [], "codeFiles": [], "markdownDocuments": []},
        "requirements": base_requirements,
        "codeLocations": code_locations,
        "issues": [],
        "gaps": code_gaps,
        "orphans": orphan_refs,
        "stats": stats_base,
        "codeContents": {},
        "demo": True,
    }
    base_bytes = _json_bytes(base)
    base_sha = _sha256(base_bytes)
    levels = [
        {"id": "TOP", "name": "顶层需求", "englishName": "Top-Level Requirements", "order": 1, "shortName": "顶层"},
        {"id": "HLR", "name": "高级需求", "englishName": "High-Level Requirements", "order": 2, "shortName": "高级"},
        {"id": "LLR", "name": "低级需求", "englishName": "Low-Level Requirements", "order": 3, "shortName": "低级"},
    ]
    overlay: dict[str, Any] = {
        "schemaVersion": "traceweave.hierarchy/v1",
        "tool": {"name": "scale_lab.scale_data.generate", "version": "1.0.0"},
        "sources": {"baseModel": {"file": "scale_lab/build/trace-model.json", "sha256": base_sha}},
        "levels": levels,
        "requirements": reqs_h,
        "links": links,
        # Deliberately empty: 6k transitive closures would bloat the fixture and
        # push UIs toward whole-graph traversal.  Derive adjacency from links.
        "index": {"byRequirement": {}},
        "traceGaps": trace_gaps,
        "issues": [],
        "stats": stats_h,
        "fixture": {
            "profile": PROFILE["name"], "seed": seed, "synthetic": True,
            "indexOmitted": True,
            "note": "index.byRequirement 故意为空；请从 links 构建邻接表，局部遍历/分页/计数。",
        },
    }
    extended = dict(base)
    extended["hierarchy"] = overlay
    ext_bytes = _json_bytes(extended)

    # ---- atomic writes -----------------------------------------------------
    base_path = out / "trace-model.json"
    ext_path = out / "trace-model.extended.json"
    _atomic_write(base_path, base_bytes)
    _atomic_write(ext_path, ext_bytes)

    # Pick showcase nodes for the UI / tests.
    hub_llr_children = sorted(hub_children)
    fanout_top = max(top_ids, key=lambda t: (len(children_l.get(t, ())), t))
    # A multi-parent sample LLR that is NOT in the hub's forced children, so its
    # parents demonstrate genuine many-to-many structure.
    multi_parent_sample = next(
        (l for l in llr_ids if len(parents_l.get(l, ())) >= 3 and l not in set(hub_llr_children)),
        next((l for l in llr_ids if len(parents_l.get(l, ())) >= 2), llr_ids[0]),
    )
    deep_hub_sample = next(l for l in hub_llr_children if l in chains_to_llr and chains_to_llr[l] == max(chains_to_llr[x] for x in hub_llr_children))
    sample_multi_parent = {
        "id": multi_parent_sample, "title": titles[multi_parent_sample],
        "parentIds": parents_l.get(multi_parent_sample, []),
        "childCount": len(children_l.get(multi_parent_sample, ())),
        "codeLocationCount": code_count_by_llr.get(multi_parent_sample, 0),
        "pathCount": chains_to_llr.get(multi_parent_sample, 0),
    }
    summary: dict[str, Any] = {
        "profile": PROFILE["name"], "seed": seed, "generatedAt": generated_at,
        "synthetic": True, "disclaimer": "合成规模压测数据，仅用于工具性能与交互验证，不是真实需求或认证证据。",
        "elapsedSeconds": round(time.perf_counter() - started, 3),
        "counts": {
            "requirements": {"TOP": top_n, "HLR": hlr_n, "LLR": llr_n, "total": top_n + hlr_n + llr_n},
            "links": {"TOP_to_HLR": top2high_n, "HLR_to_LLR": high2low_n, "total": total_links},
            "codeLocations": {"linked": linked_locations, "orphan": ORPHAN_COUNT, "total": len(code_locations)},
            "codeCoverage": {"coveredLLR": covered, "gapLLR": len(code_gaps), "coveragePct": coverage_pct},
            "traceGaps": {
                "total": len(trace_gaps),
                "upstreamMissingHLR": sum(1 for g in trace_gaps if g["level"] == "HLR" and g["missing"] == "upstream"),
                "upstreamMissingLLR": sum(1 for g in trace_gaps if g["level"] == "LLR" and g["missing"] == "upstream"),
                "downstreamMissingTOP": sum(1 for g in trace_gaps if g["level"] == "TOP" and g["missing"] == "downstream"),
                "downstreamMissingHLR": sum(1 for g in trace_gaps if g["level"] == "HLR" and g["missing"] == "downstream"),
            },
            "multiParentNodes": multi_up, "multiChildNodes": multi_down,
            "totalPathsTopToLow": total_chains,
        },
        "files": {
            "base": {"path": str(base_path), "bytes": len(base_bytes), "sha256": base_sha},
            "extended": {"path": str(ext_path), "bytes": len(ext_bytes), "sha256": _sha256(ext_bytes)},
        },
        "landmarks": {
            "publicTop": {"id": top0, "directHLRChildren": len(children_l.get(top0, ())),
                          "totalDescendants": len(top0_descendants),
                          "descendantLLR": sum(1 for n in top0_descendants if n.startswith("SSY-LLR-")),
                          "totalPathsFromThisTop": top0_paths_to_llr},
            "hubHLR": {"id": hub, "title": titles[hub], "directTOPparents": len(hub_parents),
                       "directLLRChildren": len(hub_children), "directLLRChildrenSample": hub_llr_children[:10],
                       "totalPathsThroughHub": top_to_hlr[hub] * len(hub_children),
                       "sampleChild": deep_hub_sample, "sampleChildPathCount": chains_to_llr.get(deep_hub_sample, 0)},
            "multiParentSample": sample_multi_parent,
            "gapSamples": {
                "llrWithoutUpstream": trace_gaps[-1] if trace_gaps else None,
                "llrWithCodeGap": code_gaps[0] if code_gaps else None,
                "topWithoutChildren": next((t for t in top_ids if not children_l.get(t)), None),
            },
            "orphanSample": orphan_refs[0] if orphan_refs else None,
        },
        "schemaNotes": [
            "trace-model.extended.json = TraceModel v1 base + hierarchy overlay; replace the existing extended fixture route with it.",
            "trace-model.json = base model with 3600 LLR requirements; serves as ./trace-model.json if a consistent base is needed.",
            "hierarchy.index.byRequirement is intentionally {}; derive direct adjacency from hierarchy.links.",
            "codeContents is {}; this fixture is for navigation/scale, not source rendering.",
            "Links carry only fields the lineage UI needs; raw doors export fields are omitted for compactness.",
        ],
        "landmarkTextSample": {"id": llr_ids[0], "title": titles[llr_ids[0]], "text": _text("LLR", llr_ids[0])},
    }
    _atomic_write(out / "fixture-summary.json", (json.dumps(summary, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate deterministic synthetic 6,000-requirement fixture.")
    parser.add_argument("--out-dir", default=str(Path(__file__).resolve().parent.parent / "build"),
                        help="output directory (default: scale_lab/build)")
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args(argv)
    summary = generate(args.out_dir, seed=args.seed)
    c = summary["counts"]
    print(f"profile={summary['profile']} seed={summary['seed']}")
    print(f"requirements={c['requirements']['total']} {c['requirements']}")
    print(f"links={c['links']['total']} {c['links']}")
    print(f"codeLocations={c['codeLocations']} codeCoverage={c['codeCoverage']}")
    print(f"traceGaps={c['traceGaps']}")
    print(f"multiParentNodes={c['multiParentNodes']} multiChildNodes={c['multiChildNodes']} totalPathsTopToLow={c['totalPathsTopToLow']}")
    for name, info in summary["files"].items():
        print(f"{name}: {info['path']} bytes={info['bytes']} sha256={info['sha256']}")
    print(f"summary: {Path(args.out_dir).resolve() / 'fixture-summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
