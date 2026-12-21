# DOORS 候选补录建议清单 · 需求管理员 / 质量人员操作单

> 生成器：`tw-onboarding 0.1.0`｜生成时间：`2026-12-17T06:00:00Z`｜项目：`ADM 大气数据监控器（合成演示）`｜当前编译配置：`adm-ext-diag`
> 对象：需求管理员、质量人员、需求作者。本文随 `candidate-requirements.csv` 与 `doors-handoff.json` 一同生成；它是一份操作指引，不是批准记录。

## 0. 先读：方向、术语与边界

| 方向 | 本平台的说法 | 含义 |
|---|---|---|
| DOORS → 平台 | **受控 DXL 导出快照 → 导入平台** | LLR 的唯一权威输入。从 DOORS 正规导出 `doors-csv-v1` 快照、校验后导入；审批后也用它回平台重新对账。 |
| 平台 → DOORS | **候选需求补录建议清单（仅评审后；不是自动写入）** | 只有人工标为“真新增候选”的代码未知引用才进入本清单。它是给需求管理员的待评审建议（Proposed / Not approved），不是可导入 DOORS 的文件。 |

- **DOORS 是 LLR 的唯一权威。** 平台只读快照、只做发现与编排：不连接 DOORS 写入、不自动写回、不创建/修改需求或基线、不自动审批。
- **`@satisfies` 只是开发声明线索**，不是需求陈述、验证证明或批准依据；代码注释（包括 Doxygen `@brief`）不会自动变成已批准需求，平台不伪造 LLR 标题、正文或批准状态。
- **代码未知引用不等于“要新建的需求”**：可能是笔误、错模块、当前快照未含该 LLR，或真实新增。只有经人工逐条核实并标为“真新增候选”的项才会出现在本清单。
- **DOORS 需求缺口不是往 DOORS 导入**：那是“DOORS 有 LLR、当前编译配置的代码证据里没有锚点”，应去代码侧补证据或确认未被本配置编译。
- **若你的诉求是把代码标签或追溯链接直接导入 DOORS**：当前设计不直接写。未来如需要，只能审慎输出供需求管理员人工核对的只读反馈单，绝不自动落库。
- **被当前配置排除的源码**（测试、生成、工具链、非激活配置等）中的标签不计入证据、不参与对账，也不会被建议导入 DOORS。

### 平台读完项目后如何提示“去 DOORS 做什么”

平台不会给一个笼统的“导入 DOORS”按钮或让用户把代码/JSON 导进 DOORS。它给出分步的 **DOORS 交接中心**：① 确认扫描范围 → ② 与当前 DOORS 快照对账 → ③ 逐条人工判定代码未知引用 → ④ 只对已评审的真新增候选生成“待回填 DOORS 的补录建议清单” → ⑤ 需求管理员在 DOORS 正规流程处理、审批后重新导出快照回平台对账。四类对账结果的去向：

| 对账结果 | 平台提示 | 是否去 DOORS 做新建/导入 |
|---|---|---|
| 已匹配 | 已有 LLR 且有有效代码锚点：**无需导入** | 否。保持 DOORS 为权威；需求变更走 DOORS 正规流程后重导快照。 |
| DOORS 需求缺口 | **去代码侧补证据，或确认该 LLR 未被本编译配置编译** | 否。不是往 DOORS 导；绝不进入候选清单。 |
| 代码未知引用 | **先逐条人工核实**：笔误 / 仅补导快照 / 真新增候选；未处置不导出 | 只有“真新增候选”才进入本清单，交需求管理员按正规流程人工处理。 |
| 未标注源码（可选） | 可选检查该文件是否确实无需追溯 | 否。与 DOORS 导入无关。 |

## 1. 本包概况

- 项目：`ADM 大气数据监控器（合成演示）`；基线：`ADM-SYNTHETIC-1.0`；证据模型合成演示标记 demo=true
- 扫描范围：配置 `adm-ext-diag`；纳入 targets `adm_core`；纳入源码 11 个，排除 0 个。当前编译配置“adm-ext-diag”将 11 个源码文件纳入证据范围，排除 0 个源码文件；被排除源码中的标签不计入证据。
- 对账基准：平台当前已导入的 DOORS 快照（只读）。快照模块：`SSY_LowLevelRequirements`。
- 计数：DOORS 快照需求 12 条；注释/标注 16 条（有效锚点 14，孤立引用标注 2）；已匹配 10 条；DOORS 需求缺口 2 条；代码未知引用 2 个（待人工核实 0、真新增候选 1、疑似笔误 1、仅补导快照 0）；候选 CSV 数据行 **1**。
- 输入指纹（SHA-256）：scan `6d3100d10b6a2baf5b89f39a1a0026369dc0a0b89599661f128634687ba09dd1`；evidence `3c21e6d67fe8cf248264a6735e846ad5c27271b2d6cf4858494ed847829b53ba`；review decisions `eaeb8f9f0457ea52c7ece9c06a19e60db463bb92ab8cde28a009ed127124fc86`。

### 1.1 本次导出结论：有 1 条待回填 DOORS 的候选（未审批）

本次 `candidate-requirements.csv` 含 **1** 行，全部为 `Status=PROPOSED_NOT_APPROVED`。它们只是评审后的补录建议，**不是已批准需求**。请只对下列候选项按第 3、4 节操作；不在本清单中的项不要据此在 DOORS 新建需求。

## 2. 候选项逐条核对（需求管理员 / 质量人员）

### 2.1 CAND-SSY-LLR-013 — 观测引用 ID `SSY-LLR-013`

- 状态：`PROPOSED_NOT_APPROVED`（Proposed / Not approved；**不是 DOORS 的 Status 属性值**，不代表 DOORS 中已存在或已批准）。处置：`new_requirement_candidate`（真新增候选（待回填 DOORS）；仅评审后的建议）。
- SuggestedTitleHint（**代码上下文提示，不是需求标题，非规范**）：`Screen enabled extended diagnostic channels for stale sample ages.`；来源 `doxygen_brief`。CSV 中带 `[code-context hint · …; non-normative]` 前缀。
- ProposedRequirementText：**留空待写**。生成器不从代码注释自动生成或补全需求正文；正文必须由需求作者在 DOORS 正规流程中撰写（或由有权人员录入经评审过的需求草稿），平台不写入。
- DOORSTargetModule（建议核对起点）：`SSY_LowLevelRequirements`。这是当前快照的唯一模块名，只是核对线索，不是平台对 DOORS 的写入目标；以需求管理员在 DOORS 中确认的正式目标模块为准。
- 证据站点（共 1 个；`文件:行` 中行号为 `@satisfies` 标注所在物理行）：
  - 站点 1：`src/adm_ext_diag.c:39`（@satisfies 标注所在物理行；声明起始行 41），符号 `adm_ext_diag_stale_channels`，证据 `@satisfies SSY-LLR-013`；标题线索（非规范）：`Screen enabled extended diagnostic channels for stale sample ages.`，来源 `doxygen_brief`
- 评审人：`demo-reviewer (synthetic)`
- 评审备注：`Synthetic demo: reviewer confirmed SSY-LLR-013 is a real new requirement candidate, not a typo and not missing from the current snapshot.`
- 稳定候选号 `CAND-SSY-LLR-013`：由观测 ID 确定性派生（若观测 ID 含非常规字符则取其 SHA-256 前 12 位）；仅用于本清单内引用，不是 DOORS 的 Object ID / Absolute Number。

## 3. 候选项操作步骤（在 DOORS 正规流程中人工处理）

对第 2 节每条候选项逐项执行并留痕；任何一步不能确认时，不要创建 LLR，应把处置改为 `suspect_typo` 或 `snapshot_to_refresh`，写回评审决策文件、重新运行生成器。

1. **核对源码证据（只读）。** 打开 `EvidenceFile`，定位 `EvidenceLine` 的 `@satisfies` 标注及其声明的符号（`EvidenceSymbol`）。阅读该符号的注释块与函数体，确认它实际做什么；`SuggestedTitleHint` 只是 `@brief`/符号名的代码上下文提示，不能替代需求作者的规范性表述。`@satisfies` 是开发声明线索，不是验证证明。
2. **在 DOORS 中人工核实是否真的新增。** 由需求管理员在 DOORS 中检索当前模块、相关工作版与权威基线范围，确认没有同 ID 或同名需求；确认不是错模块/笔误，也不是“DOORS 已有但当前导入快照未包含”（后两者分别改判为 `suspect_typo` / `snapshot_to_refresh`，不要创建）。核对目标正式模块、编号命名规则与属性名（如自定义 `ID` 属性）。
3. **确认 ID。** 若需求管理员与命名规则确认沿用观测 ID，则在 DOORS 的 ID 属性中使用**同一 ID**（如 `ObservedLLRID`）；若命名规则要求分配不同正式编号，由需求管理员在 DOORS 中分配，随后必须同步更新源码 `@satisfies` 标注并重新评审、扫描（不要让代码继续引用一个不存在的旧 ID）。DOORS 的 `Object ID` / `Absolute Number` 是系统标识，不等同于业务 ID。
4. **由需求作者撰写正文。** 标题、正文、状态、属性由授权需求作者按组织需求编写/评审规范在 DOORS 中填写；本文与 CSV 的 `ProposedRequirementText` 留空正是为此，**不要把 Doxygen 注释、代码实现、SuggestedTitleHint 直接当作批准需求正文**。平台不生成、不补全、不伪造正文、标题或批准状态。
5. **在 DOORS 中人工创建 Draft/Proposed LLR。** 由需求管理员在 DOORS 客户端按组织既有正规流程创建一条 Draft/Proposed 状态的 LLR 对象并提交评审/审批；也可以按组织批准的受控 DXL 手段人工执行，但仅限 DOORS 既有正规流程。**不要把本 CSV 当作 DOORS 导入文件、自动创建脚本或批量导入载荷；不要用任何自动写入绕过 DOORS 评审。** 审批只能由授权人员按组织流程完成，平台不修改 DOORS 状态。
6. **审批后导出新快照回平台。** 该 LLR 评审通过并进入批准基线后，由 DOORS 管理员使用既有只读受控模板 `doors/export_llr_csv.dxl`（须经现场验收）对正确正式模块/显式基线导出新的 `doors-csv-v1` 快照；用 `doors/validate_doors_csv.py` 校验后，经批准的单向渠道交平台导入。**只有从 DOORS 导出的新快照才是平台的需求输入。**
7. **重新扫描并对账关闭。** 平台对同一编译配置重新扫描、重建证据并重新生成本交接包：新快照已含该 ID 且代码锚点有效 → 该项应显示为**已匹配（无需导入）**并退出候选清单；若仍为代码未知引用，**不要重复创建 LLR**，先核对是否导出了正确模块/基线、ID 属性值、`@satisfies` 拼写与当前编译配置范围。若审批改变/分配了正式 ID，需同步改代码标注并重新评审。
8. **留痕。** 在 `handoff-review-checklist.md` 填写核对人、评审记录编号、DOORS 对象引用与日期等（签批字段 TBD，由使用单位规定）；保留本包输入/输出摘要。本工具不签批、不代替评审，也不代替 DOORS。

## 4. `candidate-requirements.csv` 字段与安全说明

- 编码：UTF-8 带 BOM（`EF BB BF`）；RFC 4180，CRLF 行结束，全部字段加引号。数据行数与 `doors-handoff.json` 的 `candidates` / `counts.candidateRows` 一致；无候选时为 0 数据行（仅表头）。
- **公式注入防护**：所有 CSV 单元格若以 `=`、`+`、`-`、`@`（或前导空白后跟这些字符）开头，或以 Tab/CR/LF 开头，或原本以 `'` 开头，都会在前面加一个 `'`（原本的 `'` 双写）。这是可逆的展示保护（还原规则见 `onboarding/README.md` 的 `restore_csv_cell`），`doors-handoff.json` 始终保留原文；机器消费请优先读 JSON。

| 列名（按顺序稳定） | 含义 / 取值 |
|---|---|
| `CandidateID` | 稳定候选号，形如 `CAND-<ObservedLLRID>`；仅清单内引用，不是 DOORS 标识。 |
| `ObservedLLRID` | 源码 `@satisfies` 实际观测到的 ID token（原样，不规范化）。 |
| `SuggestedTitleHint` | 代码上下文提示（带 `[code-context hint · Doxygen @brief 或 symbol name; non-normative]` 前缀）；**不是需求标题**，不得直接当批准标题。 |
| `ProposedRequirementText` | 生成器始终留空（空单元格）。须由需求作者在 DOORS 正规流程中撰写；本列没有、也不得有自动补写的需求正文。 |
| `DOORSTargetModule` | 建议核对起点：当前 DOORS 快照模块名唯一时给出该模块名；多模块或缺失时留空，由需求管理员在 DOORS 中确认。不是写入地址。 |
| `EvidenceFile` | 代码证据相对路径；同一候选有多个站点时多值以 ` | ` 分隔，与相邻三列下标对齐。 |
| `EvidenceSymbol` | 标注所声明的代码符号；多站点以 ` | ` 分隔、下标对齐。 |
| `EvidenceLine` | `@satisfies` 标注所在物理行（1-based）；多站点以 ` | ` 分隔、下标对齐。不是声明行；声明行见 JSON `sites[].anchorLine`。 |
| `AnnotationEvidence` | 标注证据原文（如 `@satisfies SSY-LLR-013`）；多站点以 ` | ` 分隔、下标对齐。 |
| `Status` | 固定 `PROPOSED_NOT_APPROVED`：候选建议、未审批。**不是 DOORS 的 Status 值**，不表示 DOORS 中已存在/已批准。 |
| `ReviewDisposition` | 固定 `new_requirement_candidate`（真新增候选，仅评审后）；只有该处置的项会出现在本 CSV。 |
| `SourceConfig` | 产生该证据的当前编译配置名（`scope.config`）。 |
| `GeneratedAt` | 本交接包生成时间（UTC，`YYYY-MM-DDTHH:MM:SSZ`，可用 `--generated-at` 固定以便复现）。 |
| `Notes` | 固定说明（提示非规范、正文留空、状态未审批）+ 评审人/评审备注（若有）；均为数据文本，不执行。 |

`doors-handoff.json`（schema `traceweave.doors-handoff/v1`）是 canonical 机器契约；其 `candidates[]` 与 CSV 同源同步，另含全部站点与完整原文。

## 5. 非候选项怎么处理（不要混入候选清单）

- **已匹配**（10 条）：无需导入 DOORS，也不新建需求。
- **DOORS 需求缺口**（2 条）：`SSY-LLR-008`, `SSY-LLR-009`。去代码侧补有效 `@satisfies` 证据并重新评审/扫描，或确认该 LLR 由当前编译配置未编译/未纳入的代码实现并在评审中记录结论。不是往 DOORS 导入，绝不进入候选清单。
- **代码未知引用 · 待人工核实（unreviewed）**：0 条。
- **代码未知引用 · 疑似笔误（suspect_typo）**：`SSY-LLR-099`（`src/adm_health.c:42`（@satisfies 标注所在物理行；声明起始行 44），符号 `adm_fault_count_clear`，证据 `@satisfies SSY-LLR-099`；标题线索（非规范）：`Clear the health counters without changing the latched fault state.`，来源 `doxygen_brief`）。在源码中修正 `@satisfies` 引用并重新评审、重新扫描；不向 DOORS 导入，不进入候选清单。
- **代码未知引用 · 仅补导 DOORS 快照（snapshot_to_refresh）**：0 条。

### 5.1 配置影响（被排除源码中的标签不计证据、不建议导入 DOORS）

- 当前配置 `adm-ext-diag` 排除 0 个源码文件；原因与明细见 `doors-handoff.json` 的 `scope.excludedSources`。被排除源码（测试、生成、工具链、非激活配置或未被当前编译目标引用等）中的 @satisfies 标签不计入证据、不参与对账、也不会被建议导入 DOORS。若排除不符合预期，请切换编译配置或修正 CMake 配置后重新扫描。
- 本次扫描未在已排除源码中发现注释标签线索（这不代表已排除源码没有语义影响；排除原因与明细仍以 `scope.excludedSources` 为准）。

## 6. 签批、留痕与残余边界

- 核对/评审/审批/签批记录：见 `handoff-review-checklist.md`。人员、日期、评审记录编号、批准基线等字段为 **TBD**，由使用单位在真实流程中填写；本原型不生成签名或批准结论，不替代评审、质量保证或适航审查。
- 本原型只生成离线交接包：不连接 DOORS、不写回 DOORS、不自动创建需求或基线。真实 DOORS Classic 8.3/9.2 未接入；`doors/export_llr_csv.dxl` 是未实机验证的参考模板，正式使用前须按 `docs/proposal/01-doors-integration.md` 现场验收。
- 候选 CSV 不是 DOORS 导入文件，也不是已批准需求；`PROPOSED_NOT_APPROVED`、`new_requirement_candidate` 等是 TraceWeave 的交接状态词汇，不是 DOORS 的状态枚举。
- 本包不证明需求正确、完整、已验证或获批；`@satisfies` 只是声明线索，覆盖不叫验证。
