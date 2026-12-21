"""Render the derived candidate CSV and the two human-facing Markdown documents."""

from __future__ import annotations

import csv
import io
import re
from typing import Any, Dict, Iterable, List, Optional

from . import (
    CANDIDATE_CSV_COLUMNS,
    CANDIDATE_STATUS,
    DISP_LABELS,
    DISP_NEW,
    DISP_REFRESH,
    DISP_TYPO,
    DISP_UNREVIEWED,
    KIND_GAP,
    KIND_MATCHED,
    KIND_UNKNOWN,
    __version__,
)
from .core import candidate_hint_display, candidate_notes_text, sanitize_for_markdown
from .csvsafe import protect_csv_cell


def _code(value: Any, limit: int = 320) -> str:
    """Render arbitrary data as a safe Markdown inline code span on one line."""
    text = sanitize_for_markdown(value, limit)
    if text == "":
        text = "（空）"
    runs = re.findall(r"`+", text)
    fence = "`" * ((max(len(r) for r in runs) + 1) if runs else 1)
    if text.startswith("`") or text.endswith("`") or text.startswith(" ") or text.endswith(" "):
        return f"{fence} {text} {fence}"
    return f"{fence}{text}{fence}"


def _items(handoff: Dict[str, Any], kind: str) -> List[Dict[str, Any]]:
    return [it for it in handoff["items"] if it["kind"] == kind]


def _site_line(site: Dict[str, Any]) -> str:
    hint = site.get("titleHint")
    origin = site.get("titleHintOrigin") or "none"
    if hint:
        hint_text = f"；标题线索（非规范）：{_code(hint)}，来源 {_code(origin)}"
    else:
        hint_text = ""
    return (
        f"`{sanitize_for_markdown(site['file'], 400)}:{site['line']}`（@satisfies 标注所在物理行；声明起始行 {site['anchorLine']}），"
        f"符号 {_code(site['symbol'])}，证据 {_code(site['evidence'])}{hint_text}"
    )


def _sites_block(sites: Iterable[Dict[str, Any]], indent: str = "") -> List[str]:
    out: List[str] = []
    for i, s in enumerate(sites, start=1):
        out.append(f"{indent}- 站点 {i}：{_site_line(s)}")
    return out


def candidate_csv_bytes(handoff: Dict[str, Any]) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\r\n", quoting=csv.QUOTE_ALL)
    writer.writerow(list(CANDIDATE_CSV_COLUMNS))
    for c in handoff["candidates"]:
        raw = [
            c["candidateId"],
            c["observedLLRID"],
            candidate_hint_display(c),
            c.get("proposedRequirementText", ""),
            c.get("doorsTargetModule", ""),
            c.get("evidenceFile", ""),
            c.get("evidenceSymbol", ""),
            c.get("evidenceLine", ""),
            c.get("annotationEvidence", ""),
            c.get("status", CANDIDATE_STATUS),
            c.get("reviewDisposition", DISP_NEW),
            c.get("sourceConfig", ""),
            c.get("generatedAt", handoff["generatedAt"]),
            candidate_notes_text(c),
        ]
        assert len(raw) == len(CANDIDATE_CSV_COLUMNS)
        writer.writerow([protect_csv_cell(v) for v in raw])
    return b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8")


def _render_unknown_for_intake(item: Dict[str, Any]) -> List[str]:
    lines: List[str] = []
    lines.append(f"- {_code(item['id'], 256)} —— {item['statusLabel']}（`{item['status']}`）")
    for k, site in enumerate(item["sites"], start=1):
        lines.append(f"  - 站点 {k}：{_site_line(site)}")
    note = item["review"].get("note") or ""
    reviewer = item["review"].get("reviewer") or ""
    if note:
        lines.append(f"  - 评审备注：{_code(note)}")
    if reviewer:
        lines.append(f"  - 评审人：{_code(reviewer)}")
    return lines


def render_intake_instructions(handoff: Dict[str, Any]) -> str:
    scope = handoff["scope"]
    counts = handoff["counts"]
    project = handoff["project"]
    candidates: List[Dict[str, Any]] = handoff["candidates"]
    unknown = _items(handoff, KIND_UNKNOWN)
    gaps = _items(handoff, KIND_GAP)
    matched = _items(handoff, KIND_MATCHED)
    unannotated = _items(handoff, "unannotated_source")
    unreviewed = [it for it in unknown if it["status"] == DISP_UNREVIEWED]
    typos = [it for it in unknown if it["status"] == DISP_TYPO]
    refresh = [it for it in unknown if it["status"] == DISP_REFRESH]
    excluded = scope.get("excludedSources", [])
    impact = scope.get("excludedImpact", {})

    L: List[str] = []
    L.append("# DOORS 候选补录建议清单 · 需求管理员 / 质量人员操作单")
    L.append("")
    L.append(f"> 生成器：`tw-onboarding {__version__}`｜生成时间：`{handoff['generatedAt']}`｜项目：{_code(project.get('name', ''), 120)}｜当前编译配置：`{sanitize_for_markdown(scope['config'], 120)}`")
    L.append("> 对象：需求管理员、质量人员、需求作者。本文随 `candidate-requirements.csv` 与 `doors-handoff.json` 一同生成；它是一份操作指引，不是批准记录。")
    L.append("")
    L.append("## 0. 先读：方向、术语与边界")
    L.append("")
    L.append("| 方向 | 本平台的说法 | 含义 |")
    L.append("|---|---|---|")
    L.append("| DOORS → 平台 | **受控 DXL 导出快照 → 导入平台** | LLR 的唯一权威输入。从 DOORS 正规导出 `doors-csv-v1` 快照、校验后导入；审批后也用它回平台重新对账。 |")
    L.append("| 平台 → DOORS | **候选需求补录建议清单（仅评审后；不是自动写入）** | 只有人工标为“真新增候选”的代码未知引用才进入本清单。它是给需求管理员的待评审建议（Proposed / Not approved），不是可导入 DOORS 的文件。 |")
    L.append("")
    L.append("- **DOORS 是 LLR 的唯一权威。** 平台只读快照、只做发现与编排：不连接 DOORS 写入、不自动写回、不创建/修改需求或基线、不自动审批。")
    L.append("- **`@satisfies` 只是开发声明线索**，不是需求陈述、验证证明或批准依据；代码注释（包括 Doxygen `@brief`）不会自动变成已批准需求，平台不伪造 LLR 标题、正文或批准状态。")
    L.append("- **代码未知引用不等于“要新建的需求”**：可能是笔误、错模块、当前快照未含该 LLR，或真实新增。只有经人工逐条核实并标为“真新增候选”的项才会出现在本清单。")
    L.append("- **DOORS 需求缺口不是往 DOORS 导入**：那是“DOORS 有 LLR、当前编译配置的代码证据里没有锚点”，应去代码侧补证据或确认未被本配置编译。")
    L.append("- **若你的诉求是把代码标签或追溯链接直接导入 DOORS**：当前设计不直接写。未来如需要，只能审慎输出供需求管理员人工核对的只读反馈单，绝不自动落库。")
    L.append("- **被当前配置排除的源码**（测试、生成、工具链、非激活配置等）中的标签不计入证据、不参与对账，也不会被建议导入 DOORS。")
    L.append("")
    L.append("### 平台读完项目后如何提示“去 DOORS 做什么”")
    L.append("")
    L.append("平台不会给一个笼统的“导入 DOORS”按钮或让用户把代码/JSON 导进 DOORS。它给出分步的 **DOORS 交接中心**：① 确认扫描范围 → ② 与当前 DOORS 快照对账 → ③ 逐条人工判定代码未知引用 → ④ 只对已评审的真新增候选生成“待回填 DOORS 的补录建议清单” → ⑤ 需求管理员在 DOORS 正规流程处理、审批后重新导出快照回平台对账。四类对账结果的去向：")
    L.append("")
    L.append("| 对账结果 | 平台提示 | 是否去 DOORS 做新建/导入 |")
    L.append("|---|---|---|")
    L.append("| 已匹配 | 已有 LLR 且有有效代码锚点：**无需导入** | 否。保持 DOORS 为权威；需求变更走 DOORS 正规流程后重导快照。 |")
    L.append("| DOORS 需求缺口 | **去代码侧补证据，或确认该 LLR 未被本编译配置编译** | 否。不是往 DOORS 导；绝不进入候选清单。 |")
    L.append("| 代码未知引用 | **先逐条人工核实**：笔误 / 仅补导快照 / 真新增候选；未处置不导出 | 只有“真新增候选”才进入本清单，交需求管理员按正规流程人工处理。 |")
    L.append("| 未标注源码（可选） | 可选检查该文件是否确实无需追溯 | 否。与 DOORS 导入无关。 |")
    L.append("")
    L.append("## 1. 本包概况")
    L.append("")
    L.append(f"- 项目：{_code(project.get('name', ''), 120)}；基线：{_code(project.get('baseline', '未提供'), 120)}；证据模型合成演示标记 demo={str(bool(handoff.get('demo'))).lower()}")
    L.append(f"- 扫描范围：配置 `{sanitize_for_markdown(scope['config'], 120)}`；纳入 targets {_code(', '.join(scope['targets']) or '（无）', 240)}；纳入源码 {counts['includedSources']} 个，排除 {counts['excludedSources']} 个。{scope.get('summary', '')}")
    L.append(f"- 对账基准：平台当前已导入的 DOORS 快照（只读）。快照模块：{_code(', '.join(handoff['doorsSnapshot'].get('modules', [])) or '（未提供）', 240)}。")
    L.append(f"- 计数：DOORS 快照需求 {counts['requirementsInSnapshot']} 条；注释/标注 {counts['annotations']} 条（有效锚点 {counts['validAnnotations']}，孤立引用标注 {counts['orphanAnnotations']}）；已匹配 {counts['matchedRequirements']} 条；DOORS 需求缺口 {counts['doorsGaps']} 条；代码未知引用 {counts['unknownReferences']} 个（待人工核实 {counts['unknownUnreviewed']}、真新增候选 {counts['unknownNewRequirementCandidates']}、疑似笔误 {counts['unknownSuspectTypo']}、仅补导快照 {counts['unknownSnapshotToRefresh']}）；候选 CSV 数据行 **{counts['candidateRows']}**。")
    L.append(f"- 输入指纹（SHA-256）：scan `{handoff['inputs']['scan']['sha256']}`；evidence `{handoff['inputs']['evidenceModel']['sha256']}`；review decisions `{handoff['inputs']['reviewDecisions']['sha256'] or '未提供'}`。")
    L.append("")
    L.append(f"### 1.1 本次导出结论：{'有 ' + str(len(candidates)) + ' 条待回填 DOORS 的候选（未审批）' if candidates else '没有候选项，candidate-requirements.csv 仅有表头、0 数据行'}")
    L.append("")
    if candidates:
        L.append(f"本次 `candidate-requirements.csv` 含 **{len(candidates)}** 行，全部为 `Status={CANDIDATE_STATUS}`。它们只是评审后的补录建议，**不是已批准需求**。请只对下列候选项按第 3、4 节操作；不在本清单中的项不要据此在 DOORS 新建需求。")
    else:
        L.append("**本包没有可交需求管理员新建的候选项。** `candidate-requirements.csv` 仅表头、0 数据行。请勿从已匹配项、DOORS 需求缺口、未处置的代码未知引用或疑似笔误项自行补造候选。可能的原因：尚无人工把任何代码未知引用标为 `new_requirement_candidate`，或已处置为 `suspect_typo` / `snapshot_to_refresh`。按第 5 节处理非候选项即可。")
    L.append("")
    L.append("## 2. 候选项逐条核对（需求管理员 / 质量人员）")
    L.append("")
    if not candidates:
        L.append("（无候选项。）")
        L.append("")
    for ci, c in enumerate(candidates, start=1):
        L.append(f"### 2.{ci} {c['candidateId']} — 观测引用 ID {_code(c['observedLLRID'], 256)}")
        L.append("")
        L.append(f"- 状态：`{c['status']}`（Proposed / Not approved；**不是 DOORS 的 Status 属性值**，不代表 DOORS 中已存在或已批准）。处置：`{c['reviewDisposition']}`（{DISP_LABELS[DISP_NEW]}；仅评审后的建议）。")
        L.append(f"- SuggestedTitleHint（**代码上下文提示，不是需求标题，非规范**）：{_code(c.get('suggestedTitleHint', ''), 300)}；来源 `{c.get('suggestedTitleHintOrigin', 'none')}`。CSV 中带 `[code-context hint · …; non-normative]` 前缀。")
        L.append("- ProposedRequirementText：**留空待写**。生成器不从代码注释自动生成或补全需求正文；正文必须由需求作者在 DOORS 正规流程中撰写（或由有权人员录入经评审过的需求草稿），平台不写入。")
        if c.get("doorsTargetModule"):
            L.append(f"- DOORSTargetModule（建议核对起点）：{_code(c['doorsTargetModule'], 200)}。这是当前快照的唯一模块名，只是核对线索，不是平台对 DOORS 的写入目标；以需求管理员在 DOORS 中确认的正式目标模块为准。")
        else:
            L.append("- DOORSTargetModule：当前快照无法唯一确定（多模块或未提供），CSV 留空，请需求管理员在 DOORS 中人工确认目标正式模块。")
        L.append(f"- 证据站点（共 {len(c['sites'])} 个；`文件:行` 中行号为 `@satisfies` 标注所在物理行）：")
        for k, site in enumerate(c["sites"], start=1):
            L.append(f"  - 站点 {k}：{_site_line(site)}")
        if c.get("reviewer"):
            L.append(f"- 评审人：{_code(c['reviewer'], 120)}")
        if c.get("reviewNote"):
            L.append(f"- 评审备注：{_code(c['reviewNote'])}")
        L.append(f"- 稳定候选号 `{c['candidateId']}`：由观测 ID 确定性派生（若观测 ID 含非常规字符则取其 SHA-256 前 12 位）；仅用于本清单内引用，不是 DOORS 的 Object ID / Absolute Number。")
        L.append("")
    L.append("## 3. 候选项操作步骤（在 DOORS 正规流程中人工处理）")
    L.append("")
    L.append("对第 2 节每条候选项逐项执行并留痕；任何一步不能确认时，不要创建 LLR，应把处置改为 `suspect_typo` 或 `snapshot_to_refresh`，写回评审决策文件、重新运行生成器。")
    L.append("")
    L.append("1. **核对源码证据（只读）。** 打开 `EvidenceFile`，定位 `EvidenceLine` 的 `@satisfies` 标注及其声明的符号（`EvidenceSymbol`）。阅读该符号的注释块与函数体，确认它实际做什么；`SuggestedTitleHint` 只是 `@brief`/符号名的代码上下文提示，不能替代需求作者的规范性表述。`@satisfies` 是开发声明线索，不是验证证明。")
    L.append("2. **在 DOORS 中人工核实是否真的新增。** 由需求管理员在 DOORS 中检索当前模块、相关工作版与权威基线范围，确认没有同 ID 或同名需求；确认不是错模块/笔误，也不是“DOORS 已有但当前导入快照未包含”（后两者分别改判为 `suspect_typo` / `snapshot_to_refresh`，不要创建）。核对目标正式模块、编号命名规则与属性名（如自定义 `ID` 属性）。")
    L.append("3. **确认 ID。** 若需求管理员与命名规则确认沿用观测 ID，则在 DOORS 的 ID 属性中使用**同一 ID**（如 `ObservedLLRID`）；若命名规则要求分配不同正式编号，由需求管理员在 DOORS 中分配，随后必须同步更新源码 `@satisfies` 标注并重新评审、扫描（不要让代码继续引用一个不存在的旧 ID）。DOORS 的 `Object ID` / `Absolute Number` 是系统标识，不等同于业务 ID。")
    L.append("4. **由需求作者撰写正文。** 标题、正文、状态、属性由授权需求作者按组织需求编写/评审规范在 DOORS 中填写；本文与 CSV 的 `ProposedRequirementText` 留空正是为此，**不要把 Doxygen 注释、代码实现、SuggestedTitleHint 直接当作批准需求正文**。平台不生成、不补全、不伪造正文、标题或批准状态。")
    L.append("5. **在 DOORS 中人工创建 Draft/Proposed LLR。** 由需求管理员在 DOORS 客户端按组织既有正规流程创建一条 Draft/Proposed 状态的 LLR 对象并提交评审/审批；也可以按组织批准的受控 DXL 手段人工执行，但仅限 DOORS 既有正规流程。**不要把本 CSV 当作 DOORS 导入文件、自动创建脚本或批量导入载荷；不要用任何自动写入绕过 DOORS 评审。** 审批只能由授权人员按组织流程完成，平台不修改 DOORS 状态。")
    L.append("6. **审批后导出新快照回平台。** 该 LLR 评审通过并进入批准基线后，由 DOORS 管理员使用既有只读受控模板 `doors/export_llr_csv.dxl`（须经现场验收）对正确正式模块/显式基线导出新的 `doors-csv-v1` 快照；用 `doors/validate_doors_csv.py` 校验后，经批准的单向渠道交平台导入。**只有从 DOORS 导出的新快照才是平台的需求输入。**")
    L.append("7. **重新扫描并对账关闭。** 平台对同一编译配置重新扫描、重建证据并重新生成本交接包：新快照已含该 ID 且代码锚点有效 → 该项应显示为**已匹配（无需导入）**并退出候选清单；若仍为代码未知引用，**不要重复创建 LLR**，先核对是否导出了正确模块/基线、ID 属性值、`@satisfies` 拼写与当前编译配置范围。若审批改变/分配了正式 ID，需同步改代码标注并重新评审。")
    L.append("8. **留痕。** 在 `handoff-review-checklist.md` 填写核对人、评审记录编号、DOORS 对象引用与日期等（签批字段 TBD，由使用单位规定）；保留本包输入/输出摘要。本工具不签批、不代替评审，也不代替 DOORS。")
    L.append("")
    L.append("## 4. `candidate-requirements.csv` 字段与安全说明")
    L.append("")
    L.append("- 编码：UTF-8 带 BOM（`EF BB BF`）；RFC 4180，CRLF 行结束，全部字段加引号。数据行数与 `doors-handoff.json` 的 `candidates` / `counts.candidateRows` 一致；无候选时为 0 数据行（仅表头）。")
    L.append("- **公式注入防护**：所有 CSV 单元格若以 `=`、`+`、`-`、`@`（或前导空白后跟这些字符）开头，或以 Tab/CR/LF 开头，或原本以 `'` 开头，都会在前面加一个 `'`（原本的 `'` 双写）。这是可逆的展示保护（还原规则见 `onboarding/README.md` 的 `restore_csv_cell`），`doors-handoff.json` 始终保留原文；机器消费请优先读 JSON。")
    L.append("")
    L.append("| 列名（按顺序稳定） | 含义 / 取值 |")
    L.append("|---|---|")
    L.append("| `CandidateID` | 稳定候选号，形如 `CAND-<ObservedLLRID>`；仅清单内引用，不是 DOORS 标识。 |")
    L.append("| `ObservedLLRID` | 源码 `@satisfies` 实际观测到的 ID token（原样，不规范化）。 |")
    L.append("| `SuggestedTitleHint` | 代码上下文提示（带 `[code-context hint · Doxygen @brief 或 symbol name; non-normative]` 前缀）；**不是需求标题**，不得直接当批准标题。 |")
    L.append("| `ProposedRequirementText` | 生成器始终留空（空单元格）。须由需求作者在 DOORS 正规流程中撰写；本列没有、也不得有自动补写的需求正文。 |")
    L.append("| `DOORSTargetModule` | 建议核对起点：当前 DOORS 快照模块名唯一时给出该模块名；多模块或缺失时留空，由需求管理员在 DOORS 中确认。不是写入地址。 |")
    L.append("| `EvidenceFile` | 代码证据相对路径；同一候选有多个站点时多值以 ` | ` 分隔，与相邻三列下标对齐。 |")
    L.append("| `EvidenceSymbol` | 标注所声明的代码符号；多站点以 ` | ` 分隔、下标对齐。 |")
    L.append("| `EvidenceLine` | `@satisfies` 标注所在物理行（1-based）；多站点以 ` | ` 分隔、下标对齐。不是声明行；声明行见 JSON `sites[].anchorLine`。 |")
    L.append("| `AnnotationEvidence` | 标注证据原文（如 `@satisfies SSY-LLR-013`）；多站点以 ` | ` 分隔、下标对齐。 |")
    L.append("| `Status` | 固定 `PROPOSED_NOT_APPROVED`：候选建议、未审批。**不是 DOORS 的 Status 值**，不表示 DOORS 中已存在/已批准。 |")
    L.append("| `ReviewDisposition` | 固定 `new_requirement_candidate`（真新增候选，仅评审后）；只有该处置的项会出现在本 CSV。 |")
    L.append("| `SourceConfig` | 产生该证据的当前编译配置名（`scope.config`）。 |")
    L.append("| `GeneratedAt` | 本交接包生成时间（UTC，`YYYY-MM-DDTHH:MM:SSZ`，可用 `--generated-at` 固定以便复现）。 |")
    L.append("| `Notes` | 固定说明（提示非规范、正文留空、状态未审批）+ 评审人/评审备注（若有）；均为数据文本，不执行。 |")
    L.append("")
    L.append("`doors-handoff.json`（schema `traceweave.doors-handoff/v1`）是 canonical 机器契约；其 `candidates[]` 与 CSV 同源同步，另含全部站点与完整原文。")
    L.append("")
    L.append("## 5. 非候选项怎么处理（不要混入候选清单）")
    L.append("")
    L.append(f"- **已匹配**（{len(matched)} 条）：无需导入 DOORS，也不新建需求。")
    if gaps:
        L.append(f"- **DOORS 需求缺口**（{len(gaps)} 条）：`" + "`, `".join(sanitize_for_markdown(g['id'], 200) for g in gaps) + "`。去代码侧补有效 `@satisfies` 证据并重新评审/扫描，或确认该 LLR 由当前编译配置未编译/未纳入的代码实现并在评审中记录结论。不是往 DOORS 导入，绝不进入候选清单。")
    else:
        L.append("- **DOORS 需求缺口**：0 条。")
    if unreviewed:
        L.append("- **代码未知引用 · 待人工核实（unreviewed）**：" + "；".join(f"{_code(it['id'], 256)}（{it['siteCount']} 个站点）" for it in unreviewed) + "。未处置一律不导出，不得直接当新增候选；请评审人逐条明确处置后重新运行生成器。")
    else:
        L.append("- **代码未知引用 · 待人工核实（unreviewed）**：0 条。")
    if typos:
        L.append("- **代码未知引用 · 疑似笔误（suspect_typo）**：" + "；".join(f"{_code(it['id'], 256)}（{_site_line(it['sites'][0]) if it['sites'] else ''}）" for it in typos) + "。在源码中修正 `@satisfies` 引用并重新评审、重新扫描；不向 DOORS 导入，不进入候选清单。")
    else:
        L.append("- **代码未知引用 · 疑似笔误（suspect_typo）**：0 条。")
    if refresh:
        L.append("- **代码未知引用 · 仅补导 DOORS 快照（snapshot_to_refresh）**：" + "；".join(f"{_code(it['id'], 256)}（{_site_line(it['sites'][0]) if it['sites'] else ''}）" for it in refresh) + "。不新建 LLR；由需求管理员从 DOORS 重新导出包含该 LLR 的对应模块/基线的受控快照，导入平台后重扫，用新快照对账关闭。")
    else:
        L.append("- **代码未知引用 · 仅补导 DOORS 快照（snapshot_to_refresh）**：0 条。")
    if unannotated:
        L.append("- **未标注源码（可选）**：" + "、".join(_code(it.get("sourceFile") or it["id"], 240) for it in unannotated) + "。可选确认是否确实无需追溯，或补有效标注；与 DOORS 导入无关。")
    ignored = handoff["review"].get("ignored", [])
    if ignored:
        L.append("- **未应用的人工处置（被忽略，未产生任何导出）**：")
        for rec in ignored:
            L.append(f"  - {_code(rec['requirementId'], 256)} → `{rec['disposition']}`：{rec['reason']}（原备注：{_code(rec.get('note') or '无', 160)}）")
    L.append("")
    L.append("### 5.1 配置影响（被排除源码中的标签不计证据、不建议导入 DOORS）")
    L.append("")
    L.append(f"- 当前配置 `{sanitize_for_markdown(scope['config'], 120)}` 排除 {len(excluded)} 个源码文件；原因与明细见 `doors-handoff.json` 的 `scope.excludedSources`。{scope.get('excludedNote', '')}")
    if impact.get("sourcesWithAnnotationHints", 0) > 0:
        L.append(f"- 扫描器在**已排除源码**中看到注释标签线索：{impact.get('sourcesWithAnnotationHints', 0)} 个文件，涉及 ID {_code(', '.join(impact.get('llrIds', [])) or '（无可展示 ID）', 300)}。这些**只是配置影响提示，不是有效证据**，不计入任何匹配/缺口/未知引用，不进入候选清单；若这些文件本应参与追溯，请由开发/配置管理员修正 CMake 配置后重新扫描。")
    else:
        L.append("- 本次扫描未在已排除源码中发现注释标签线索（这不代表已排除源码没有语义影响；排除原因与明细仍以 `scope.excludedSources` 为准）。")
    L.append("")
    L.append("## 6. 签批、留痕与残余边界")
    L.append("")
    L.append("- 核对/评审/审批/签批记录：见 `handoff-review-checklist.md`。人员、日期、评审记录编号、批准基线等字段为 **TBD**，由使用单位在真实流程中填写；本原型不生成签名或批准结论，不替代评审、质量保证或适航审查。")
    L.append("- 本原型只生成离线交接包：不连接 DOORS、不写回 DOORS、不自动创建需求或基线。真实 DOORS Classic 8.3/9.2 未接入；`doors/export_llr_csv.dxl` 是未实机验证的参考模板，正式使用前须按 `docs/proposal/01-doors-integration.md` 现场验收。")
    L.append("- 候选 CSV 不是 DOORS 导入文件，也不是已批准需求；`PROPOSED_NOT_APPROVED`、`new_requirement_candidate` 等是 TraceWeave 的交接状态词汇，不是 DOORS 的状态枚举。")
    L.append("- 本包不证明需求正确、完整、已验证或获批；`@satisfies` 只是声明线索，覆盖不叫验证。")
    L.append("")
    return "\n".join(L)


def render_checklist(handoff: Dict[str, Any]) -> str:
    scope = handoff["scope"]
    counts = handoff["counts"]
    project = handoff["project"]
    candidates: List[Dict[str, Any]] = handoff["candidates"]
    unknown = _items(handoff, KIND_UNKNOWN)
    gaps = _items(handoff, KIND_GAP)
    excluded = scope.get("excludedSources", [])
    impact = scope.get("excludedImpact", {})

    L: List[str] = []
    L.append("# 交接评审清单（handoff-review-checklist）")
    L.append("")
    L.append(f"> 项目：{_code(project.get('name', ''), 120)}｜编译配置：`{sanitize_for_markdown(scope['config'], 120)}`｜生成时间：`{handoff['generatedAt']}`｜生成器：`tw-onboarding {__version__}`")
    L.append("> 状态：**DRAFT / TBD 模板**。本清单由使用单位在真实评审中填写和签批；工具不签批、不替代评审或适航审查，未填写不表示已通过。")
    L.append("")
    L.append("## A. 确认扫描范围")
    L.append("")
    L.append(f"- [ ] 已确认当前编译配置为 `{sanitize_for_markdown(scope['config'], 120)}`，纳入 targets：{_code(', '.join(scope['targets']) or '（无）', 240)}。")
    L.append(f"- [ ] 已核对纳入证据的 {counts['includedSources']} 个源码文件与排除的 {counts['excludedSources']} 个文件及其原因（`doors-handoff.json → scope`）；排除是预期的，或已记录需切换配置/修正 CMake 后重扫。")
    if excluded:
        L.append(f"- [ ] 已抽查排除明细（{len(excluded)} 个）：" + "；".join(f"{_code(e['file'], 200)}（{_code(e.get('reasonLabel') or e.get('reason') or '未提供原因', 120)}；原始 reason {_code(e.get('reason') or '', 120)}）" for e in excluded[:12]) + ("；…其余见 JSON" if len(excluded) > 12 else "") + "。")
    if impact.get("sourcesWithAnnotationHints", 0) > 0:
        L.append(f"- [ ] 已注意：已排除源码中扫描到注释标签线索 {_code(', '.join(impact.get('llrIds', [])), 240)}，但**不计入证据、不参与对账、不建议导入 DOORS**；仅作配置影响提示。")
    L.append("- [ ] 已确认证据模型来自当前编译配置纳入的源码与当前 DOORS 快照（输入 SHA-256 见 `doors-handoff.json → inputs`）。")
    L.append("- 评审人：TBD｜日期：TBD｜备注：TBD")
    L.append("")
    L.append("## B. 与当前 DOORS 快照对账、逐条处置")
    L.append("")
    L.append(f"- [ ] 已复核计数：快照需求 {counts['requirementsInSnapshot']}；有效标注 {counts['validAnnotations']}；已匹配 {counts['matchedRequirements']}（**无需导入**）；DOORS 缺口 {counts['doorsGaps']}；代码未知引用 {counts['unknownReferences']}。")
    if gaps:
        L.append("- [ ] DOORS 需求缺口（去代码侧补证据或确认未被本配置编译；**不是往 DOORS 导入**）：")
        for it in gaps:
            L.append(f"  - `{sanitize_for_markdown(it['id'], 200)}`：处置结论 TBD｜责任人 TBD｜是否本配置未编译 TBD")
    else:
        L.append("- [ ] DOORS 需求缺口：0 条。")
    L.append(f"- [ ] 全部代码未知引用均已逐条人工判定，未处置（unreviewed）数量 = {counts['unknownUnreviewed']}；未处置项没有进入候选 CSV。")
    if unknown:
        L.append("")
        L.append("逐条人工处置记录（默认全为待核实；填写后由评审决策文件回灌生成器）：")
        L.append("")
        for it in unknown:
            first = it["sites"][0] if it["sites"] else None
            where = f"{_code(sanitize_for_markdown(first['file'], 300) + ':' + str(first['line']), 320)} / {_code(first['symbol'], 160)}" if first else "（无站点）"
            note = f"；备注 {_code(it['review']['note'], 160)}" if it["review"].get("note") else ""
            L.append(f"- [ ] {_code(it['id'], 256)}（{it['siteCount']} 个站点，如 {where}）—— 当前判定：**{it['statusLabel']}**（`{it['status']}`）{note}｜复核人 TBD｜日期 TBD")
    L.append("")
    L.append("## C. 候选逐条核对与 DOORS 正规流程闭环（仅 `candidates` 内条目）")
    L.append("")
    if not candidates:
        L.append("- [ ] 本包 `candidates` 为空、候选 CSV 0 数据行：**无需交需求管理员创建任何 LLR**。")
    for c in candidates:
        first = c["sites"][0] if c.get("sites") else None
        where = f"{sanitize_for_markdown(first['file'], 300)}:{first['line']} / {first['symbol']}" if first else "TBD"
        L.append(f"### {c['candidateId']}（观测 ID `{sanitize_for_markdown(c['observedLLRID'], 120)}`，Status `{c['status']}`）")
        L.append("")
        L.append(f"- [ ] 已核对源码证据 {_code(where, 340)}：`@satisfies {sanitize_for_markdown(c['observedLLRID'], 120)}` 只是声明线索，已人工阅读代码确认其声称内容；SuggestedTitleHint 非规范，未被当作需求标题或正文。")
        L.append("- [ ] 已由需求管理员在 DOORS 当前模块/工作版与相关基线中检索，确认该 ID 不是已有需求、不是错模块/笔误、当前快照未含该 LLR 亦不成立；确认真实新增。")
        L.append(f"- [ ] 已确认正式目标模块、命名规则与属性：候选建议核对起点 {_code(c.get('doorsTargetModule') or '（空白，待 DOORS 确认）', 160)}；实际确认结果 TBD。")
        L.append("- [ ] 已确认业务 ID 的取值（沿用 ObservedLLRID / 按命名规则分配并在代码标注更新后重扫）：TBD。")
        L.append("- [ ] 已由**需求作者**按组织规范撰写并评审标题、正文与属性（不是在 CSV 的 ProposedRequirementText 中写入；该列留空）：评审记录编号 TBD。")
        L.append("- [ ] 已在 DOORS 正规流程中由授权人员人工创建/提交 Draft 或 Proposed 状态的 LLR 对象（未使用 CSV 作自动导入，未绕过 DOORS 评审）：DOORS 对象引用/基线 TBD。")
        L.append("- [ ] 审批由授权人员按正规流程完成，并已纳入批准基线：批准记录引用 TBD（平台不修改、不伪称批准）。")
        L.append("- [ ] 审批后已用既有受控只读 DXL 模板从 DOORS 重新导出该正式模块/显式基线的 `doors-csv-v1` 快照、经校验、按批准渠道回平台导入；重新运行扫描/证据/生成器：该项应显示**已匹配（无需导入）**、退出候选清单。复核结果 TBD。")
        L.append("")
    L.append("## D. 非候选处置与配置影响留痕")
    L.append("")
    typos = [it for it in unknown if it["status"] == DISP_TYPO]
    refresh = [it for it in unknown if it["status"] == DISP_REFRESH]
    L.append(f"- [ ] 疑似笔误（`suspect_typo`，{len(typos)} 条）：" + ("；".join(_code(it["id"], 200) for it in typos) if typos else "无") + "。已修正源码 `@satisfies` 引用并重新评审/扫描，未向 DOORS 导入。复核人 TBD。")
    L.append(f"- [ ] 仅补导快照（`snapshot_to_refresh`，{len(refresh)} 条）：" + ("；".join(_code(it["id"], 200) for it in refresh) if refresh else "无") + "。已从 DOORS 重新导出正确模块/基线的受控快照并回平台重扫，未新建 LLR。复核人 TBD。")
    L.append("- [ ] 已确认未把任何未评审代码未知引用、DOORS 缺口或已排除源码中的标签送入候选清单。")
    L.append("")
    L.append("## E. 签批（TBD；由使用单位按组织流程填写）")
    L.append("")
    L.append("| 角色 | 姓名 / 工号 | 结论 | 签名或电子签批引用 | 日期 |")
    L.append("|---|---|---|---|---|")
    L.append("| 需求作者（候选正文作者） | TBD | TBD | TBD | TBD |")
    L.append("| 需求管理员（DOORS 权威侧核对/创建） | TBD | TBD | TBD | TBD |")
    L.append("| 质量 / 评审代表 | TBD | TBD | TBD | TBD |")
    L.append("| 项目/配置管理（范围与基线确认） | TBD | TBD | TBD | TBD |")
    L.append("")
    L.append("> 签批栏为 DRAFT 模板，不是已签批记录。本原型的输出不构成 DOORS 中的批准、基线或任何适航符合性结论。")
    L.append("")
    return "\n".join(L)
