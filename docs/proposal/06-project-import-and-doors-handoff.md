# 06 · 项目导入后的 DOORS 工作流与信息架构：DOORS 交接中心

| 项 | 内容 |
|---|---|
| 文档状态 | 设计提案 + 可运行原型（2026-12-17；演示为合成/研究数据，不是适航证据） |
| 适用问题 | 平台导入 CMake 项目、按编译配置找到源码并读完整个项目之后，**以什么方式提示用户去 DOORS 导入/处理什么** |
| 关联原型 | [`onboarding/README.md`](../../onboarding/README.md)：`tw-onboarding` CLI、四类交接包输出、29 个测试、真实 ADM 样例；真实扫描/证据来自 `project_import/build/demo/` |
| 依赖事实 | 本文引用 `project_import/build/demo/scan-adm-*.json`、`evidence-adm-*.traceweave.json` 为并行工作流的真实落盘产物（合成 ADM）；契约以 `project_import/README.md` 为准 |
| 相关边界 | [`01-doors-integration.md`](01-doors-integration.md)（只读 DXL 快照）、`doors/README.md`、`engine/README.md`、`doors/export_llr_csv.dxl`、`doors/validate_doors_csv.py` |

> **先看结论**：平台读完项目后**不应**出现一个笼统的“导入到 DOORS”按钮，也不应把代码标签/注释/整份 JSON 塞进 DOORS。它应给出分步的 **“DOORS 交接中心 / Onboarding 结果页”**：**① 确认扫描范围 → ② 与当前 DOORS 快照对账（四类去向）→ ③ 逐条人工判定代码未知引用 → ④ 仅对已评审的“真新增候选”导出《待回填 DOORS 的候选补录建议清单》（未审批）→ ⑤ 需求管理员在 DOORS 正规流程人工处理、审批后，从 DOORS 重新导出新快照回平台对账。**

## 1. 一句话答案、方向术语与目标

**平台怎么提示？** 读完项目后，平台把“需要人去哪里做什么”分流成任务，而不是统一叫“导入”：

1. **确认扫描范围**：展示当前编译配置、纳入证据的 targets 与源码、被排除的源码及原因；被排除源码里的标签不计证据、不参与对账、不建议导入 DOORS。
2. **展示对账结果**：**已匹配 → 无需导入**；**DOORS 需求缺口 → 去代码侧补证据/确认未被本配置编译，不是往 DOORS 导**；**代码未知引用 → 每条人工判定（疑似笔误／快照未含该 LLR，仅补导快照／真新增候选）**；**未标注源码 → 可选检查**。
3. **导出交接包**：只有已标为“真新增候选”的未决引用进入《待回填 DOORS 的候选补录建议清单》，条目状态是 **Proposed / Not approved**（CSV `Status=PROPOSED_NOT_APPROVED`）；正文留空，交需求管理员在 DOORS 正规流程中人工创建/评审/审批。
4. **回到平台闭环**：审批后从 DOORS 导出新快照 → 导入平台 → 重新扫描（必要时同步更新代码 ID 标注并重新评审）→ 对账变“已匹配”，候选关闭。

**两个方向必须使用不同术语：**

| 方向 | 名称 | 性质 |
|---|---|---|
| **DOORS → 平台** | **受控 DXL 导出快照 → 导入平台**（现有能力） | LLR 唯一权威输入；只读 `doors-csv-v1` 快照（九列、BOM、校验、显式模块/基线）；审批后也走这个方向回平台。 |
| **平台 → DOORS** | **候选需求补录建议清单（仅评审后；不是自动写入）** | 仅真新增候选的待评审建议，交给需求管理员人工使用；**不是可导入 DOORS 的文件，不是自动写入，绝不落库。** |

**若用户的意思是“把代码标签/追溯链接导入 DOORS”**：当前设计选择**不直接写**。未来可审慎输出供需求管理员核对的只读反馈单/核对表，但仍不自动落库、不写成需求。平台不自动创建/修改 LLR，不伪造标题/正文/批准状态；`@satisfies` 是开发声明线索，不是需求陈述或验证证明；代码 Doxygen `@brief` 只可作为非规范标题线索。

**目标**：G1 把“导入后的下一步”做成按角色/任务可执行的向导；G2 将四类对账结果做成清晰、可解释、不误操作的任务与动作；G3 让唯一可交给 DOORS 正规流程的产物与其余项严格隔离（默认**零候选**）；G4 给出可审计的输入/输出指纹与人工评审记录位置；G5 以真实扫描/证据模型跑通原型并保持确定性、可测试、可前端消费。

**非目标**：不把平台做成 DOORS 的写客户端/同步器/审批系统；不自动补写需求标题或正文、不自动判断未知 ID 是笔误还是新需求、不生成或修改基线/状态；不把代码注释、标注覆盖率或代码行为当需求/验证/批准；不在本文重新设计 CMake 扫描器或 DOORS DXL，只消费其真实产物；本原型不做认证或工具资格结论。

## 2. 用户旅程：从导入 CMakeLists 到 DOORS 交接

| # | 阶段 | 用户看到什么 | 用户做什么 / 系统做什么 | 出口条件 |
|---|---|---|---|---|
| 1 | 导入 CMake 项目并选编译配置 | 项目、检测到的 CMake presets/configure presets；当前配置（如 `adm-core` / `adm-ext-diag` / `adm-with-tests`） | 用户选择配置；平台在受控隔离环境读取该配置的 File API reply 生成 scan（执行 configure 有任意代码风险，见 §8）；**不同配置是不同证据范围，不合并统计** | 选定一个 config |
| 2 | 确认扫描范围 | “当前编译配置…纳入 N 个源码文件…排除 M 个源码文件”；targets；每个排除项 file/reason/reasonLabel；被排除源码中的标签线索（若有） | 用户核对范围/排除原因；若排除不符合预期 → 切配置或修 CMake 后重扫；平台不把排除标签计入证据 | 范围确认（`scope`） |
| 3 | 查看扫描结果 / 对账 | 快照需求数、有效/孤立标注数、已匹配、DOORS 需求缺口、代码未知引用；可回到源码证据位置 | 平台用“纳入证据的源码”建 canonical evidence，再与当前已导入 DOORS 快照对账；查看详情 | 进入 **DOORS 交接中心** |
| 4 | DOORS 交接 · 确认范围与对账 | 同页固定头：配置、targets、scope 计数、四类分组（按 unknown→gap→matched→optional 排序） | 已匹配/缺口只需阅读；只有 unknown 需用户逐条处置 | 每条 unknown 已读或有处置 |
| 5 | DOORS 交接 · 逐条人工判定 | 未知引用抽屉：观测 ID、站点 file:line/symbol、`@satisfies` 原文、非规范 title hint、三个处置单选项 | 用户核实并选择：疑似笔误／仅补导快照／真新增候选；UI 本地状态只存本地；写入评审决策文件并由评审人确认后才进入生成器 | 显式处置写入 decisions 文件（未处置保持 `unreviewed`） |
| 6 | 生成/导出交接包 | 实时候选数；`导出候选补录建议清单 (N)`；N=0 时不可用并解释原因；预览清单/操作单/评审清单 | 生成器重跑产出四文件；用户下载候选 CSV 与操作单交需求管理员；**未审批、正文留空** | 候选 N≥1 且经评审 |
| 7 | DOORS 正规流程与回平台 | 操作单/清单；审批后由需求管理员导出新快照 | 需求作者写正文，需求管理员人工创建 Draft/Proposed LLR、走评审审批；审批后受控导出新快照→校验→导入→重扫→候选应变“已匹配”关闭 | 新快照对账关闭；否则回评审 |

### 2.1 主页面线框（P0；文案与原型 `doors-handoff.json` 一致）

```text
┌─ DOORS 交接中心 · adm-ext-diag ─────────────────────────────────────────────┐
│ 当前编译配置 adm-ext-diag ▾   targets: adm_core   build: Release / Ninja    │
│ 纳入源码 11 · 排除 0 · 标注 16（有效 14 / 孤立 2） ……… ① 确认范围  ② 对账  ③ 人工处置 │
├──────────────────────────────────────────────────────────────────────────────┤
│ [代码未知引用 待人工核实 2]  [DOORS 需求缺口 2]  [已匹配 10]  [候选 0]        │
│                                                                              │
│ ⚠ 代码未知引用 · 待人工核实 · 不导出      SSY-LLR-013   src/adm_ext_diag.c:39 │
│   源码 @satisfies 引用了当前 DOORS 快照中不存在的 ID；平台不自动判定。 [核实]  │
│ ⚠ 代码未知引用 · 待人工核实 · 不导出      SSY-LLR-099   src/adm_health.c:42    │
│ ⓘ DOORS 需求缺口 · 待代码侧补证据          SSY-LLR-008   看门狗服务窗口与喂狗要求 │
│   去代码侧补 @satisfies 证据，或确认未被本配置编译；不是往 DOORS 导入。 [查看] │
│ ✓ 已匹配 · 无需导入                        SSY-LLR-001   采样时间戳新鲜度判定   │
│   …（已匹配与缺口可折叠；主计数始终可见）                                      │
├──────────────────────────────────────────────────────────────────────────────┤
│ 仅人工标为“真新增候选”的项可进入候选补录清单；平台不写回 DOORS。              │
│ 导出候选补录建议清单 (0)  [不可用：尚无经人工评审的真新增候选]  查看操作单    │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 代码未知引用详情抽屉（P0 线框；打开 `SSY-LLR-013` 并本地选“真新增候选”后）

```text
┌─ 代码未知引用 · SSY-LLR-013 ────────────────────────────────── [关闭] ┐
│ 判定依据：当前 DOORS 快照没有该 ID；纳入当前编译配置证据的源码标注引用了它。│
│ 证据（只读）  src/adm_ext_diag.c:39  @satisfies SSY-LLR-013               │
│   声明符号 adm_ext_diag_stale_channels（声明起始行 41）；可跳到源码注释块。 │
│ 标题线索（code-context hint；Doxygen @brief，非规范，不是需求标题）：    │
│   “Screen enabled extended diagnostic channels for stale sample ages.”     │
│                                                                              │
│ 你的核实结论（单选；未选 = 待人工核实，不导出）：                            │
│   ○ 疑似笔误 → 改代码注释并重新评审（不导出，不去 DOORS 新建）               │
│   ○ 快照未含该 LLR → 仅补导 DOORS 快照（不新建 LLR、不导出候选）              │
│   ● 真新增候选 → 进入候选补录建议清单（Proposed / Not approved；待审批）     │
│                                                                              │
│ [保存本地评审状态]  仅改当前页面的本地 UI 状态，不写回本文件或 DOORS；        │
│ 生成候选须由评审人把处置写入评审决策文件并重跑生成器。                       │
└──────────────────────────────────────────────────────────────────────────────┘
```

保存本地状态后该行变为 **“真新增候选 · 待回填 DOORS”**；底部按钮变 `导出候选补录建议清单 (1)`，预览只显示 `CAND-SSY-LLR-013`，并保持提示：**未审批，正文必须由需求作者在 DOORS 中撰写**。若本地选“疑似笔误/仅补导快照”，候选数仍为 0，不生成可交 DOORS 的候选项。

## 3. 信息架构：页面分区、字段与优先级

**P0（原型数据契约已定义；旗舰 UI 按 `doors-handoff.json` 消费，视觉验收以旗舰 UI 为准）**

| 区域 | 内容 / 实际字段（`doors-handoff.json`） | 状态与空态规则 |
|---|---|---|
| 顶部范围条 | `scope.config`、`scope.configDetail`（preset、buildType、generator、compiler、defines、cmakeVersion）、`scope.targets`、`scope.includedSourceCount / excludedSourceCount`、`scope.summary`、`instructions.steps[]`（5 步，`id/title/body`：`confirm-scope`「确认扫描范围」、`reconcile`「与当前 DOORS 快照对账」、`review`「逐条人工判定代码未知引用」、`export`「生成待回填 DOORS 的候选补录建议清单」、`return`「在 DOORS 正规流程处理后，重新导出快照回平台」） | 始终显示配置名；多配置不可混算。`excludedSources` 展开看每项 `file,reason,reasonLabel,scope,annotationHintCount,annotationHintIds` 与 `excludedNote`；被排除源码有标签线索时用 `excludedImpact{llrIds,note}` 以“配置影响提示”弱提示，**不计证据、不建议导入 DOORS** |
| 计数卡/筛选 | `counts.{unknownReferences,doorsGaps,matchedRequirements,candidateRows}`；细分 `unknownUnreviewed,unknownNewRequirementCandidates,unknownSuspectTypo,unknownSnapshotToRefresh`；`unknownSites,annotations,validAnnotations,orphanAnnotations,includedSources,excludedSources` | 卡片可点击筛选；计数来自派生而非信任 evidence 的 `stats`；0 仍显示并解释 |
| 对账列表 | `itemOrder` + `items[]`；每项 `id,kind,kindLabel,title,summary,reason,recommendedAction,priority,status,statusLabel,sites[],siteCount,review,titleHint…`；排序：`unknown_reference → doors_gap → already_matched → unannotated_source`，组内 ID 自然排序 | 默认只展开需行动组；`matched` 可折叠但总数常驻；`unannotated_source` 默认不存在，仅 `--include-unannotated-sources` 时出现；`doors` 给出 matched/gap 的快照来源（module、moduleVersion、absoluteNumber、objectId、status 等，只读展示，不当作实时状态） |
| 未知引用详情抽屉 | `items[].sites[]{file,symbol,line,anchorLine,evidence,rawValue,tag,titleHint,titleHintOrigin,titleHintIsNormative}`、`review{disposition,dispositionLabel,reviewed,exportable,note,reviewer}`、`recommendedAction` | 行 `line`=标注所在物理行（与 `orphans[].line` 一致），`anchorLine`=声明行；标题线索必须显式标 “code-context hint / 非规范 / 不是需求标题”。三个单选项稳定枚举见 §5；未选=`unreviewed`；已处置显示 `review.note/reviewer` |
| 逐条处置操作区 | 三个可选处置 + `review.defaultDisposition:"unreviewed"`、`review.dispositions[]`（`value,label,exportable,meaning,codeSideAction,doorsAction`）、`review.localUiNote` | **本地点击仅改 UI state**，不写回 JSON/文件/DOORS；要正式重算须导出评审决策（JSON/CSV）交生成器重跑；重新加载同一未含决策的 artifact 会恢复已落盘状态 |
| 候选交接包区 | `candidates[]`、`candidateCsv{filename,rowCount,statusValue,sha256}`、`candidatePackage`、`documents.files[]`（操作单/清单路径与 SHA-256）；下载 `candidate-requirements.csv`、`doors-intake-instructions.md`、`handoff-review-checklist.md` | `candidates=[]`/`candidateRows=0`：主按钮禁用，明确 “0 数据行，没有可交需求管理员新建的候选项”；不把仅表头 CSV 包装成“待办”。`N>0` 时强调 **Proposed / Not approved、不是 DOORS 导入文件、正文留空** |

**P1（建议下一阶段；`--include-unannotated-sources` 的数据输出已实现，其余待做）**：未标注源码可选检查（已实现为 `unannotated_source`/`optional_review`，永不导出）；前端筛选/搜索、按 target/source 钻取；后端评审决策持久化与交接包 revision（见 §9.3 建议接口）；多模块快照下候选目标模块选择（当前 `doorsTargetModule` 仅在快照模块名唯一时给提示，否则为空）；真实 DOORS DXL/基线现场验收后的生产包装器。
**P2（远期，不在本期）**：组织级审批/签批/电子签名集成；受控只读反馈单（标签/链接核对表，仍不写 DOORS）；多项目/多人协同评审与历史对比；经批准的需求草稿系统对接；仅在任何自动写入都经组织明确授权并重新做安全/适航论证后才讨论，当前设计默认拒绝。

**3.1 反模式（旗舰 UI/文案验收时不得出现；与原型边界直接冲突）**

- 页面主按钮叫“导入到 DOORS / 一键同步 DOORS”，把项目、代码注释、标签、整份 handoff JSON 或 CSV 送进 DOORS；正确主流程是“确认范围→对账→人工处置→（仅当有候选）导出候选建议清单→DOORS 正规流程人工处理”。
- 给 `unknown_reference` 自动生成“LLR 标题/正文/Approved”，或把候选预填成需求；原型只有非规范 `titleHint` 与空的 `ProposedRequirementText`，审批永远在 DOORS。
- 把 `doors_gap` 叫作“待导入/待新建需求”并给“去 DOORS 导入”按钮；正确提示是“待代码侧补证据”，去代码侧补 `@satisfies` 或确认未编译。
- 把 `unreviewed` 计入“待创建需求”/候选数量，或默认勾选“真新增候选”；未处置只能显示“待人工核实 · 不导出”，候选数不含它。
- 把 `titleHint` 显示为“需求标题”而不标 code-context hint / 非规范 / 不是需求标题；把英文 `@brief` 当客户批准标题。
- 把被排除源码（测试/生成/非激活配置等）中的注释线索计入证据、匹配或候选；它只能出现在配置影响提示里并明确“不计证据、不建议导入”。
- 把 `candidate-requirements.csv` 称为“DOORS 导入文件 / 已批准需求 / 自动创建清单”，或把 `PROPOSED_NOT_APPROVED` 显示为 DOORS 的 Status；它只是待评审补录建议，状态词汇属 TraceWeave 交接。
- 用户只在本地点了处置就显示“已写入 DOORS/已创建需求”或改动 `doors-handoff.json`；本地只改 UI state，要落盘须评审决策文件重跑生成器，要落 DOORS 须正规流程。

**3.2 交互与可读性底线（P0 建议，供旗舰 UI 验收）**：四类分组使用文字标签+说明句，不只靠颜色区分；计数卡可键盘操作并可筛选；抽屉关闭后焦点回到原行；处置单选项用原生单选/字段集并有可读标签；`unreviewed` 行不显示为错误红；空候选时按钮 `disabled` 并带原因文字；操作单与清单用中文可打印排版、关键限定词（非规范/未审批/不写回）与候选同行；`demo:true` 时全程显示合成演示标识。本文不规定旗舰 UI 的视觉皮肤/组件库，仅约束信息与状态语义。

## 4. 四类对账分类：判据、界面提示、允许与禁止动作

| 分类（`kind`） | 数据判据（由 evidence 派生） | 界面提示（`kindLabel` / `statusLabel`；`summary` 要点与 `suggestedAction`） | 允许动作 | 禁止动作 |
|---|---|---|---|---|
| **已匹配** `already_matched` | 需求在 DOORS 快照中，且≥1 个 `linked` 有效代码锚点 | `已匹配 · 无需导入` / `无需导入 DOORS`；“已有该 LLR，且纳入当前配置证据的源码中有有效 @satisfies 代码锚点。” `suggestedAction=no_import_needed`、`priority=info` | 阅读/跳转证据；保持 DOORS 权威；需求变更走 DOORS 流程后重导快照 | 出现在候选 CSV；建议新建/重导需求；把注释当批准需求；把覆盖率当验证 |
| **DOORS 需求缺口** `doors_gap` | 需求在快照中，但纳入当前配置证据的源码中 0 个 `linked` 位置（engine `gaps` 的 `no-code-anchor`） | `DOORS 需求缺口` / `待代码侧补证据`；“去代码侧补 @satisfies 标注或确认该 LLR 由当前配置未编译/未纳入的代码实现。” `supplement_code_evidence_or_confirm_not_built`、`action` | 去代码侧补有效证据并重新评审/扫描；确认未编译/未被本配置使用并记录评审结论；可查看 `doors` 快照元数据 | **往 DOORS 导入**；进入候选 CSV；自动新建/改写 LLR 或代码注释；把被排除源码里的标签算作证据 |
| **代码未知引用** `unknown_reference` | 存在 `orphan` 代码标注位置，其 `requirementId` 不在当前 requirements 快照（可能笔误/错模块/快照旧/真实新增） | `代码未知引用`；状态四态见下表；“可能笔误、错模块、快照未含该 LLR 或真实新增，平台不自动判定。” | 阅读证据后**逐条人工核实**；三选一处置写入 decisions 并重跑生成器；仅 `new_requirement_candidate` 导出候选；其余走代码侧或重导快照 | 自动判为“要建的需求”；未处置/已判笔误/仅补快照仍导出；伪造标题/正文/批准；把未知引用当需求/验证；改写 DOORS |
| **未标注源码** `unannotated_source`（可选 P1） | 纳入当前配置的源码文件无有效标注、且扫描未观察到注释线索（`--include-unannotated-sources` 显式开启） | `未标注源码（可选）` / `可选检查`；“可确认该文件确实无需追溯，或补充有效标注并重新扫描。” `review_annotation_coverage_optional`、`optional`；`sourceFile` 给文件、`sites=[]` | 可选：评审确认无需追溯，或补有效标注后重扫 | 当作合规违规或阻断；进入候选 CSV；建议导入 DOORS；默认自动展开/打扰用户 |

| `unknown_reference.status` | `statusLabel` | `review.disposition` 同值 | `exportable` / 候选 CSV | `suggestedAction` |
|---|---|---|---|---|
| `unreviewed`（默认） | 待人工核实 · 不导出 | `unreviewed` | `false` / 不导出 | `manual_review_required` |
| `new_requirement_candidate` | 真新增候选 · 待回填 DOORS | `new_requirement_candidate` | **`true` / 唯一可进入 CSV**（`ReviewDisposition=new_requirement_candidate`，`Status=PROPOSED_NOT_APPROVED`） | `route_to_doors_candidate_intake` |
| `suspect_typo` | 疑似笔误 · 改代码注释并重新评审 | `suspect_typo` | `false` / 不导出 | `fix_code_annotation` |
| `snapshot_to_refresh` | 快照未含该 LLR · 仅补导 DOORS 快照 | `snapshot_to_refresh` | `false` / 不导出 | `refresh_doors_snapshot` |

**被排除的源码（配置影响）**：`scope.excludedSources` 明示（如 `adm-with-tests` 的 `tests/adm_cmake_smoke_test.c`，`scope:test`、`reason:excluded:test-target`）；其中 `@satisfies`（扫描观察为 `SSY-LLR-001`）只进入 `scope.excludedImpact{sourcesWithAnnotationHints:1,llrIds:["SSY-LLR-001"],note}`。它不是证据、不计任何匹配/缺口/未知引用、不进候选，也不得据此建议导入 DOORS。若用户预期该文件参与追溯，提示“切换配置或修正 CMake 后重扫”，而不是放宽证据范围。`adm-with-tests` 的 evidence 与 `adm-core` 相同（只有 099 未知引用），不存在 013 未知引用。

## 5. 人工处置、状态机与不变量

**状态机（unknown_reference；生成器无状态，每次只读当前 evidence + decisions）**

| 当前状态 | 触发（谁/什么） | 下一状态 | 平台/产物后果 | DOORS 侧后果 |
|---|---|---|---|---|
| `unreviewed` 待人工核实 | 没有该 ID 的处置记录或显式 `unreviewed` | `unreviewed`（默认） | 不导出；可反复阅读证据 | 无动作 |
| `unreviewed` | 评审人在 decisions 中写 `suspect_typo` | `suspect_typo` | 不进 CSV；状态变“疑似笔误 · 改代码注释并重新评审”；重跑生成器后候选消失 | 不创建、不导入 |
| `unreviewed` | decisions 写 `snapshot_to_refresh` | `snapshot_to_refresh` | 不进 CSV；提示“仅补导 DOORS 快照”；不产生候选 | 不新建；需求管理员从 DOORS 重新导出正确模块/基线快照 |
| `unreviewed` | decisions 写 `new_requirement_candidate` | `new_requirement_candidate`（生成器输出 `candidates[]` 一条，CSV `PROPOSED_NOT_APPROVED`） | 唯一可导出路径；仍是 Proposed / Not approved，正文空 | 平台不写；需求管理员按操作单在 DOORS 正规流程人工处理 |
| `suspect_typo` | 评审人确认笔误；开发修正 `@satisfies` 注释并重新评审/扫描（必要时改判其他处置并重跑） | 若修正后指向已有有效 LLR → 该旧 ID 的 unknown 消失（作为正常锚点出现为 matched）；若仍无法确认 → 回 `unreviewed` 重新评审 | 旧 unknown 项不再存在；不产生候选 | 无新建；只改代码并重新评审 |
| `snapshot_to_refresh` | 导入包含该 LLR 的新受控快照并重新构建 evidence | 该 ID 在快照中且有有效锚点 → `already_matched`（无需导入）并退出 unknown；若新快照仍无该 ID 或当前配置仍无锚点 → 继续 `unknown_reference`（默认回 `unreviewed` 重新评审，**不得自动转为新需求**） | 候选 0；仅新快照改变需求索引 | 无新建；属快照刷新/核对 |
| `new_requirement_candidate` / 已导出候选 | DOORS 评审通过、纳入批准基线 → 从 DOORS 导出新 `doors-csv-v1` 快照回平台导入 → 重新扫描、重建 evidence | 新快照包含该 ID 且代码锚点有效：变 `already_matched`，候选项从清单消失；若换了正式 ID，须先同步改代码标注并重新评审/扫描 | 新 handoff 候选数减；旧候选包保留为历史；候选关闭以新对账为准 | 由需求作者写正文、需求管理员/授权评审人按正规流程创建 Draft/Proposed LLR 并审批；平台不写回、不伪称批准 |
| `new_requirement_candidate` / 已导出候选 | DOORS 评审认为不需新建、或发现是笔误/快照过期 → 评审人改判 `suspect_typo` / `snapshot_to_refresh`（或撤销为 `unreviewed`）并重跑生成器 | 改判后的状态 | 新 handoff 不再导出该候选；如已在 DOORS 被否决，按 DOORS 评审记录处理；必要时修代码注释 | 按 DOORS 流程人工接受否决；不创建/不批准 |

**不变量（原型测试逐条覆盖）**：I1 只有 `kind=unknown_reference` 且处置为 `new_requirement_candidate` 的项进 `candidates[]` / CSV；I2 默认全部 `unreviewed`，无 decisions 时 CSV 只有表头 0 数据行；I3 DOORS 缺口、已匹配、未标注源码、笔误、仅补快照永远不会出现在候选 CSV，即使 decisions 误写它们也只在 `review.ignored[]` 记录（`not_an_unknown_reference`/`unknown_id_not_in_scan`）并被忽略；I4 平台只读输入、输出新目录原子发布、不覆盖已有目录、不写回 DOORS；I5 `ProposedRequirementText` 恒为空，`SuggestedTitleHint` 恒非规范 hint，`Status=PROPOSED_NOT_APPROVED` 恒未审批，平台从不输出“已批准 LLR”；I6 本地 UI 处置不等于 decisions 文件或 artifact，只有显式 decisions 文件重跑才改变产物；I7 固定 `--generated-at` 时四文件字节级确定，输入/产物 SHA-256 被记录；I8 只有导入来自 DOORS 的新快照并重扫，才可把候选关闭为已匹配，不靠手动改产物状态。

## 6. 待回填 DOORS 的候选补录建议清单：格式与示例

**CSV**（`candidate-requirements.csv`，UTF-8 BOM `EF BB BF`、RFC 4180、CRLF、全部字段加引号；列顺序稳定 14 列；无候选时仅表头 0 数据行，文件 235 字节）：

```text
CandidateID,ObservedLLRID,SuggestedTitleHint,ProposedRequirementText,DOORSTargetModule,EvidenceFile,EvidenceSymbol,EvidenceLine,AnnotationEvidence,Status,ReviewDisposition,SourceConfig,GeneratedAt,Notes
```

真实 reviewed 样例（`onboarding/build/demo/adm-ext-diag-reviewed/candidate-requirements.csv`，**唯一一行**；为可读分行，实际 CRLF 单行）：

```text
"CAND-SSY-LLR-013","SSY-LLR-013","[code-context hint · Doxygen @brief; non-normative] Screen enabled extended diagnostic channels for stale sample ages.","","SSY_LowLevelRequirements","src/adm_ext_diag.c","adm_ext_diag_stale_channels","39","'@satisfies SSY-LLR-013","PROPOSED_NOT_APPROVED","new_requirement_candidate","adm-ext-diag","2026-12-17T06:00:00Z","SuggestedTitleHint 仅为代码上下文提示，不是需求标题；ProposedRequirementText 留空，须由需求作者在 DOORS 正规流程中撰写；Status=PROPOSED_NOT_APPROVED 仅表示候选建议未审批，不代表 DOORS 中已存在或已批准。 评审人：demo-reviewer (synthetic) 评审备注：…"
```

- `CandidateID`=`CAND-<ObservedLLRID>`（常规字符；否则 `CAND-<sha256 前 12 hex>`），仅是清单内引用，不是 DOORS 的 Object ID/Absolute Number。`ObservedLLRID` 是源码 token 原样。`ProposedRequirementText` **空**——生成器不从注释/代码行为自动写需求正文；必须由需求作者在 DOORS 正规流程撰写。`SuggestedTitleHint` 仅来自该符号 Doxygen `@brief`（无则符号名）并带 `[code-context hint · …; non-normative]` 前缀，**不是需求标题**。`DOORSTargetModule` 只在当前快照模块名唯一时填该模块名（ADM 为 `SSY_LowLevelRequirements`），仅作核对起点；多模块/缺失留空由需求管理员在 DOORS 确认。`EvidenceFile/Symbol/Line/AnnotationEvidence` 多站点以 ` | ` 连接且下标对齐；`EvidenceLine` 是标注行（013=39；声明行 41 在 JSON `sites[].anchorLine`）。`Status` 固定 `PROPOSED_NOT_APPROVED`（**不是 DOORS Status 属性值**）；`ReviewDisposition` 只可能 `new_requirement_candidate`；`SourceConfig` 为 config preset；`GeneratedAt` 用 `--generated-at` 可固定；`Notes` 为固定政策说明+评审人/备注（若有）。
- **公式注入防护**：所有 CSV 单元格若以 `=`、`+`、`-`、`@`、Tab/CR/LF 开头，或前导空白后跟 `= + - @`，或原本以 `'` 开头 → 展示层前置一个 `'`（原本的 `'` 双写）。可逆：`tw_onboarding.csvsafe.restore_csv_cell`；`doors-handoff.json` 始终保存原文。上例 `'@satisfies SSY-LLR-013` 的首个 `'` 是保护前缀，不是数据被改写。CSV 面向 Excel/需求管理员阅读；机器消费优先读 JSON。

**`candidates[]`（JSON，canonical）** 与 CSV 同源同步，另含全部站点/原文。真实项关键字段：`candidateId:"CAND-SSY-LLR-013"`、`observedLLRID:"SSY-LLR-013"`、`suggestedTitleHint:"Screen enabled extended diagnostic channels for stale sample ages."`、`suggestedTitleHintOrigin:"doxygen_brief"`、`suggestedTitleHintIsNormative:false`、`suggestedTitleHintDisplay:"[code-context hint · Doxygen @brief; non-normative] …"`、`proposedRequirementText:""`、`proposedRequirementTextState:"AWAITING_REQUIREMENT_AUTHOR"`、`doorsTargetModule:"SSY_LowLevelRequirements"`、`evidenceFile:"src/adm_ext_diag.c"`、`evidenceSymbol:"adm_ext_diag_stale_channels"`、`evidenceLine:"39"`、`annotationEvidence:"@satisfies SSY-LLR-013"`、`status:"PROPOSED_NOT_APPROVED"`、`reviewDisposition:"new_requirement_candidate"`、`sourceConfig:"adm-ext-diag"`、`generatedAt:"2026-12-17T06:00:00Z"`、`reviewer`、`reviewNote`、`notes`、`sites[]`。`candidatePackage` 写明 `statusValue`、`proposedRequirementTextPolicy`、`suggestedTitleHintPolicy`、`notApprovedNote`：**候选清单是待评审建议，不是已批准需求，也不是可导入 DOORS 的文件。**

**随包文档**（每次生成，实际由同一 handoff 数据渲染，SHA-256 记录在 `documents.files[]`）：`doors-intake-instructions.md`（约 110 行中文操作单）先讲方向术语与边界，再列每个候选的证据站点与逐条核对、给候选的 8 步 DOORS 正规流程（人工核实真新增/ID 规则/需求作者写正文/人工创建 Draft·Proposed LLR/审批后受控导出新快照/重扫对账/留痕），随后是 CSV 字段与安全说明、非候选项与配置影响、签批边界；`handoff-review-checklist.md`（约 56 行 DRAFT/TBD 清单）A 范围确认、B 对账与逐条 unknown 处置记录、C 候选逐条核对与闭环、D 非候选留痕、E 签批角色（需求作者/需求管理员/质量/配置管理，姓名/结论/签名引用/日期均 TBD）。无候选时操作单首屏即写“**本包没有可交需求管理员新建的候选项**”，清单 C 节写“`candidates` 为空、候选 CSV 0 数据行：无需交需求管理员创建任何 LLR”。

## 7. DOORS 侧正规流程与重新导快照闭环

1. **只读核对**：需求管理员按操作单打开 `EvidenceFile` 的 `EvidenceLine`（`@satisfies` 标注）与 `EvidenceSymbol` 声明，读注释块/函数体；源码/署名、commit 与证据由平台或评审记录引用。`SuggestedTitleHint` 只是线索，不照抄为需求标题。
2. **DOORS 中核实**：在当前模块、相关工作版与权威基线检索，确认非已有同 ID/同名需求、非错模块/笔误、非“已有但当前快照未包含”。若后三者成立，改判并重生成，**不创建 LLR**；确认目标正式模块、编号命名规则、自定义 ID 属性（如 `ID`）、状态枚举与权限。
3. **确认 ID**：命名规则允许则用观测 ID 同一值；若规则分配不同正式编号，由需求管理员确认后更新源码 `@satisfies` 并重新评审/扫描，避免旧 ID 继续孤立。`Object ID`/`Absolute Number` 不是业务 ID。
4. **需求作者撰写正文**：标题/正文/属性由授权需求作者按组织编写/评审规范在 DOORS 中完成；不得把 Doxygen 注释、代码实现、CSV 空栏自动补成“需求正文”。`ProposedRequirementText` 留空正是强制这一人工步骤。签批/评审记录引用由使用单位留痕（模板字段 TBD）。
5. **DOORS 中人工创建 Draft/Proposed LLR**：需求管理员按既有正规流程在 DOORS 客户端人工创建（或按组织批准的受控 DXL 手段仅走既有流程），保持 Draft/Proposed，提交评审；CSV 不是导入文件，不自动批量创建，不绕过评审；审批只由授权人员按流程完成，平台不改 DOORS 状态。
6. **审批后重新导出快照**：进入批准基线/评审通过后，由 DOORS 管理员用既有只读受控模板 `doors/export_llr_csv.dxl`（**未在真实 DOORS 8.3/9.2 实机验证的参考模板，须按 `01-doors-integration.md` 验收**）对正确正式模块/显式基线导出新的 `doors-csv-v1` 快照；用 `doors/validate_doors_csv.py` 校验 BOM/九列/CRLF/唯一 ID/绝对号等；经批准的单向渠道交平台导入；`CURRENT` 只算工作快照，正式证据用批准基线。模板不计算清单哈希，生产包装器/审批记录绑定 digest 仍待实现。
7. **回平台重扫对账**：平台导入新快照（旧快照只增不改）、按同一编译配置重新扫描/建 evidence/运行 `tw-onboarding`；新快照含 ID 且有有效锚点 → 该条 `already_matched`（无需导入），候选随之从新清单消失。若仍是 unknown：先核对是否导对模块/基线、ID 属性值、代码拼写、config 范围；**不要重复创建 LLR**。旧候选包保留为历史，不手改状态；新 handoff 的 `candidateRows` 变化即是关闭证据。
8. **其他处置的闭环**：`suspect_typo` → 开发修正源码注释→重新评审→重扫；`snapshot_to_refresh` → 需求管理员重导正确模块/基线快照→导入→重扫；`unreviewed` 不导出，回评审逐条判定。所有人工结论写 decisions（含 reviewer/note）与评审清单，供审计追溯。

## 8. 不自动写回边界、适航与 CMake 安全

- **权威与写入边界**：DOORS 是 LLR 唯一权威。平台输出只有只读交接信息与待评审建议：不连接 DOORS、不持写凭据、不调用写 API/DXL、不修改 DOORS 对象/属性/状态/基线，不自动创建需求或审批。`doors/export_llr_csv.dxl` 仅只读导出；真实 DOORS 8.3/9.2 本次没有接入，DXL 模板未编译/加载/实机运行（仅合成 CSV/静态测试 25 项），不能把原型输出当已验收生产集成。未来即使做 DXL 也只读导出；任何写/导入都待组织另行授权与安全论证，当前不支持。
- **证据与声明**：`@satisfies` 是开发声明，不是需求陈述、验证证明或批准；平台不生成/推断已批准状态，不伪造 LLR 标题/正文/批准人。`SuggestedTitleHint` 为非规范 `code-context hint`，`ProposedRequirementText` 留空；代码注释不因被扫描而变成需求。`coveragePct`/标注计数不是验证或符合性结论。工具未鉴定（非 DO-330/ED-215 资格），本交付为合成研究原型，不构成适航证据；需求评审/验证/适航责任仍在组织与有权限人员。
- **CMake configure 是任意代码执行，不是安全解析器**：处理不受信 CMake 项目时 configure 可运行项目/工具链脚本、下载依赖、写构建目录。导入必须在经批准的受控隔离副本/CI 作业（容器/VM/最低权限账户、只读源码快照、无生产机密、限制网络/凭证、CPU/内存/时间/输出配额、固定 CMake/工具链版本）执行；不直接在工程师主机或 DOORS 导出站 configure 未审核项目，不将 configure stdout 当权威。**CMake File API reply**（`codemodel-v2` 等目标/编译组/源文件信息）比正则解析 stdout 稳定，但**不能消除 configure 执行风险**。本生成器只读 scan JSON（`traceweave.project-scan/v1`，含 `includedSources/excludedSources/targets/config/cmake` 等），**从不执行 cmake/编译/测试/DOORS**；真实 `project_import` 的 configure/隔离实现与验收由该工作流负责（见 `project_import/README.md`），本原型只验证消费其真实 DEMO 输出。不能把原型测试当作完整 CI 安全验收。
- **离线与输入安全**：纯 Python 标准库，无网络/外呼，不读源码文件（只读三个 JSON 输入）；严格 JSON 拒 NaN/Infinity、大小上限（scan 64 MiB、evidence 256 MiB、decisions 4 MiB）、文件必须为普通文件；ID 超长/含控制字符/空、重复 requirement、矛盾 evidence、未知处置/重复决策均报错非零，不留输出目录；站点去重；CSV 公式注入可逆防护；Markdown 中动态值只用单行 code span 呈现，不执行/不注入 HTML。输出目录不存在才原子发布（临时目录写四文件后 rename），拒绝覆盖。`--generated-at` 固定时字节级确定性；不固定时为 UTC 当前秒。`demo:true` 仅当 evidence 显式标记才输出，经 `project_import` staging 冻结 engine 构建的真实 DEMO 仍为合成数据。

## 9. UI / 后端接口与数据契约

**9.1 数据流（已落盘的真实路径）**

```text
CMake 项目（受控隔离 configure）──► CMake File API reply ──► project_import：scan JSON
                                                                  │ 只复制 included 证据范围源码 + requirements/** 的 staging
                                                                  ▼
DOORS（正规受控只读 DXL 导出）──► doors-csv-v1 快照 ──► 冻结 engine build/verify ──► canonical traceweave/v1 evidence
                                                                  │
               scan JSON + evidence JSON + 可选人工 decisions(JSON/CSV) ──► tw-onboarding
                                                                  ▼
      doors-handoff.json（canonical 契约）＋ candidate-requirements.csv ＋ doors-intake-instructions.md ＋ handoff-review-checklist.md
                                                                  ▼
                              旗舰 UI（按配置加载各场景）／需求管理员操作单／评审清单
```

- `project_import/build/demo/scan-adm-{core,ext-diag,with-tests}.json`：真实 `traceweave.project-scan/v1`（CMake 4.3.3 File API configure 产物，三 preset）。`project_import/build/demo/evidence-adm-{同名}.traceweave.json`：冻结 engine 的 canonical 证据（由隔离 staging 的 included 源码 + 快照构建；`demo:true`）。`project_import/build/demo/onboarding-demo.json`：project_import 给 UI 的聚合（本原型不消费）。
- 生成命令（仓库根；一次一个配置）：
  ```bash
  PYTHONPATH=onboarding python3 -m tw_onboarding --scan project_import/build/demo/scan-adm-ext-diag.json \
    --evidence project_import/build/demo/evidence-adm-ext-diag.traceweave.json \
    --decisions onboarding/fixtures/adm-ext-diag-decisions.json --generated-at 2026-12-17T06:00:00Z --out /tmp/tw-adm-ext-reviewed
  python3 onboarding/build-demo.py --clean   # 重建 onboarding/build/demo/{adm-core,adm-ext-diag,adm-ext-diag-reviewed,adm-with-tests,index.json}
  ```
- 真实输出摘要（`onboarding/build/demo/`；每目录四文件；`index.json` 是 `traceweave.doors-handoff-index/v1` 路由表，给 UI 按 preset 加载；`generatedAt=2026-12-17T06:00:00Z`）：

| 场景目录（config） | 真实输入 included/excluded | matched | gaps | unknown：unreviewed/new/typo/refresh | CSV 行 | `doors-handoff.json` SHA-256 |
|---|---|---|---|---|---|---|
| `adm-core/`（adm-core，无 decisions） | 9 / 0 | 10 | 2（008,009） | 1 / 0 / 0 / 0（仅 099） | 0 | `cb390ba360b4ebbc094288c540f83f7fcdd75577e6cda3323bd5b4279920f7b5` |
| `adm-ext-diag/`（adm-ext-diag，无 decisions） | 11 / 0 | 10 | 2（008,009） | 2 / 0 / 0 / 0（013,099） | 0 | `97c2e9bbb3f16ae6c9a3349c9f87485bcefbbd23f09f5fadbf61577fd8f2f922` |
| `adm-ext-diag-reviewed/`（同 ext-diag，显式 decisions） | 11 / 0 | 10 | 2（008,009） | 0 / 1 / 1 / 0（013→new，099→typo） | **1**（仅 CAND-SSY-LLR-013） | `e0799061dc227c27ff0255d779e7ac3bb9a3d528ddc41b28ffcd853b91e70b21` |
| `adm-with-tests/`（adm-with-tests，无 decisions） | 9 / 1（测试源码排除） | 10 | 2（008,009） | 1 / 0 / 0 / 0（仅 099；013 不是 unknown） | 0 | `f88aa02bdc5f91689296d3ce8e00b3528c3491e74a266c27653a46a8744f7337` |

  说明：`adm-core` 与 `adm-with-tests` evidence 内容相同（后者隔离 staging 仅 9 文件）；`adm-ext-diag` evidence 的 013 站点在 `src/adm_ext_diag.c:39`、符号 `adm_ext_diag_stale_channels`、声明行 41；真实输入 SHA-256（scan-adm-core `41367bc7…f2091`、scan-adm-ext-diag `6d3100d1…9dd1`、scan-adm-with-tests `166f3149…01e30`、evidence core/with-tests `7d94d6cb…b09a`、ext `3c21e6d6…53ba`）原样记录在各 `inputs`。`adm-ext-diag-reviewed` 是显式人工评审演示，不是自动导出；没有 decisions 的 ext-diag `candidates=[]`、CSV 仅表头（235 字节）。
- 契约：完整字段/CLI/决策格式见 [`onboarding/README.md`](../../onboarding/README.md)；`doors-handoff.json` 顶层 `schema:"traceweave.doors-handoff/v1"、generatedAt、generator、demo、project、scope、doorsSnapshot、counts、itemOrder、items、candidates、review、candidatePackage、instructions、documents、inputs、candidateCsv`。canonical JSON 保留原文；CSV 只是保护后的展示层。`items[].sites[].line`=标注行，`anchorLine`=声明行；`counts.annotations=validAnnotations+orphanAnnotations`。`review.dispositions[]` 三项可选值；默认 `unreviewed` 禁导出；`review.applied/ignored` 审计处置生效与否。

**9.2 建议的产品化后端接口（P1 建议；当前原型未实现 HTTP 服务，CLI 四文件/静态 JSON 是已实现边界）**

| 方法与路径（建议） | 用途 | 请求要点 | 响应要点 |
|---|---|---|---|
| `POST /api/projects/{projectId}/onboarding/handoffs` | 为指定 config 触发交接包生成 | `{config, scanId, evidenceId, decisionSetId?}`；服务端校验同一 config 的 scan/evidence 对应；不执行 CMake/DOORS | `201 {handoffId, revision, status, schema:"traceweave.doors-handoff/v1"}`；结果存为不可变 revision |
| `GET /api/projects/{projectId}/onboarding/handoffs/{handoffId}` | 给 UI 取当前/历史交接包 | — | 完整 `doors-handoff.json`（与文件逐字段一致） |
| `GET .../handoffs/{handoffId}/files/{candidate-requirements.csv\|doors-intake-instructions.md\|handoff-review-checklist.md}` | 下载派生文件 | — | 原字节与 `sha256`；不现场改写 |
| `PUT .../handoffs/{handoffId}/decisions` → 新 revision | 显式评审人保存 decisions（JSON/CSV 或结构化）并重算 | `{reviewer,note,decisions:[{observedLLRID,disposition,note?}]}`；服务端记录 who/when/原文摘要并生成新 revision，旧 revision 不覆盖 | 新 `doors-handoff.json`、新 `review.applied/ignored`；忽略处置不得生成候选；前端本地 state 不是此接口 |

数据治理：交接包、输入摘要（scan/evidence/decisions）、产物 SHA-256 只增不改；`generatedAt` 是生成时间非审批时间；真实服务若加 `reviewer` 身份须走组织认证，原型 `reviewer` 仅文本不认证；不做签名/审批，待 P2 与组织流程集成。

## 10. 实施路线、验收与残余

**P0（本次已交付原型）**：`onboarding/tw_onboarding`（`cli, core, inputs, hints, render, csvsafe, errors`）+ `onboarding/tw-onboarding` 启动器；四文件输出、严格输入/安全、固定时间确定性、原子不覆盖；`onboarding/build-demo.py` 从**真实** `project_import/build/demo` 三配置产物生成四场景+索引；`onboarding/fixtures/adm-ext-diag-decisions.json` 显式评审演示；`docs/proposal/06` 本文与 `onboarding/README.md`。旗舰 UI 读取 `onboarding/build/demo/*/doors-handoff.json`（数据契约已稳定，由 visual-director 接入；本文不替代其视觉验收）。

**验收（已实际执行）**：`python3 -m unittest discover -s onboarding/tests -v` → **Ran 29 tests, OK**（23 个自包含单元测试：分类/处置/公式注入/重复站点/坏输入/不覆盖/确定性/CLI 退出码；6 个真实集成+发布样例测试：真实三配置计数与 ID、reviewed CSV 仅 013 一行、adm-core 仅 099 unknown、adm-with-tests 013 非 unknown、发布哈希/文档自洽；真实产物缺失时集成自动 skip，本次全部执行）。实测：adm-core `matched=10 gaps=2 unknown=1 candidateRows=0`；adm-ext-diag（未 review）`unknown=2 candidates=[] CSV 0 行`；显式 decisions 后 `candidates=1`、CSV 1 数据行仅 `CAND-SSY-LLR-013`、`ProposedRequirementText=""`、`Status=PROPOSED_NOT_APPROVED`、`ReviewDisposition=new_requirement_candidate`，099 不在 CSV、008/009 不在 CSV；adm-with-tests `excludedSources=1 tests/adm_cmake_smoke_test.c`、013 不是 unknown、candidateRows=0。固定 `--generated-at 2026-12-17T06:00:00Z` 重跑字节确定；四场景 SHA-256 见 §9.1；样例总 17 文件（index + 4×4）。

**P1（下一阶段）**：旗舰页面的真实本地处置状态/后端 revision 持久化与权限；`review` 操作 API 与审计事件；多模块快照的目标模块选择、快照来源/基线显示增强；可选未标注源码 UI；生产 DXL 包装器/清单/哈希在真实 DOORS 8.3/9.2 上验收；大项目性能/分页/取消；i18n（当前中文文案，代码线索英文 `@brief` 原样）。
**P2（远期）**：组织审批/签名集成、受控只读反馈单（标签/链接核对表，不落库）、跨项目/基线对比、需求草稿系统对接、任何写向能力的合规论证（默认不做）。

**残余与 TBD（诚实边界）**：① 真实 DOORS Classic 8.3/9.2、DXL 模板、清单/基线读取/账号权限均未实测；`doors-csv-v1` 合成样例只证明格式与静态。② 未知引用的人工判定仍可能错（把笔误标为真新增或把新需求标笔误）；缓解是证据/操作单/评审/审批/重新对账，不承诺零误判。③ `SuggestedTitleHint` 质量取决于 Doxygen `@brief`（英文/缺注释时回退符号名）；永远非规范，需求作者必须重写正文。④ `DOORSTargetModule` 只在当前快照唯一模块时提示（ADM 为 `SSY_LowLevelRequirements`）；多模块/真实模块路径/ID 命名规则、自定义属性、状态枚举、批准语义需现场确认。⑤ CSV `Status=PROPOSED_NOT_APPROVED` 及 `new_requirement_candidate` 等是 TraceWeave 交接词汇，不是 DOORS 状态枚举；不要把 CSV 当导入文件或批准记录。⑥ 评审清单签批、评审人身份、日期与批准记录为 TBD 模板，原型不做电子签名/身份认证；decisions 的 `reviewer` 只是文本。⑦ CMake 隔离执行与 File API 生产安全由 `project_import` 工作流负责，其 DEMO 为合成；本原型不执行 configure，不能用其测试代替真实 CI 安全评估；真实客户项目规模/Windows/Excel 未验收。⑧ 旗舰 UI 的最终渲染与交互是否完全呈现本契约由 UI 交付验收，本文/生成器只保证数据与操作单文案一致；本地 UI 处置不持久化，重新加载会回到 artifact 的已落盘处置状态。⑨ 本原型不是工具鉴定/适航符合性证据，不替代需求评审、验证、质量保证或局方审查。⑩ **扫描范围是当前配置的 CMake 编译图，不是目录全量**：未加入任何 target 的源码/头/资源不会出现在 scan 的 `sources`/`includedSources`/`excludedSources`（合成 core 中禁用分支 `adm_ext_diag.*` 完全缺席，启用 `adm-ext-diag` 才出现）；`excludedSources` 只含已配置但未纳入证据的条目。UI 文案应写“当前编译配置的扫描范围（编译图）”，不要写“仓库全部文件”；预期文件未出现时提示检查 CMakePreset 与 target 选择后重扫。离线消费外部 CI 的 File API reply 若没有 importer sidecar，`cmake.preset`/`config.preset` 可能为 null，本原型的 `scope.config` 会退回 `configName`（如 Release），此时应以导入时选择的配置标签为准并在调用侧显式标明。
