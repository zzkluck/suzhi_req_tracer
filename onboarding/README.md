# onboarding · DOORS 交接包生成器（tw-onboarding）

> **读完 CMake 项目之后，平台不是把代码“导入 DOORS”。** 它给出分步的 **DOORS 交接中心**：确认扫描范围 → 与当前 DOORS 快照对账 → 逐条人工判定代码未知引用 → 只对已评审的**真新增候选**生成“待回填 DOORS 的候选补录建议清单”→ 需求管理员在 DOORS 正规流程处理后重新导出快照回平台对账。本目录是该交接中心的数据/交接包生成器原型（纯 Python 3 标准库），配套设计见 [`docs/proposal/06-project-import-and-doors-handoff.md`](../docs/proposal/06-project-import-and-doors-handoff.md)。

- **DOORS 是 LLR 唯一权威。** 本工具只读输入、不连接 DOORS、不写回 DOORS、不自动创建/修改/审批需求。`@satisfies` 是开发声明线索，不是需求陈述或验证证明；代码注释（Doxygen `@brief`）不会成为已批准需求，生成器不伪造 LLR 标题/正文/批准状态。
- 两个方向不要混：**DOORS → 平台 = 受控 DXL 导出快照导入（权威）**；**平台 → DOORS = 仅评审后的候选需求补录建议清单（不是自动写入，也不是可导入 DOORS 的文件）**。
- 原型是离线研究/评审交付，**未接入真实 IBM Rational DOORS 8.3/9.2**，不构成适航批准或工具资格证据。

## 1. 用法（无需安装，Python ≥ 3.10）

仓库根执行。单配置一次生成（输出目录必须不存在；失败非零退出且不留下半成品）：

```bash
PYTHONPATH=onboarding python3 -m tw_onboarding \
  --scan project_import/build/demo/scan-adm-ext-diag.json \
  --evidence project_import/build/demo/evidence-adm-ext-diag.traceweave.json \
  --decisions onboarding/fixtures/adm-ext-diag-decisions.json \
  --generated-at 2026-12-17T06:00:00Z \
  --out /tmp/tw-adm-ext-reviewed
# 或：./onboarding/tw-onboarding --help
```

- `--scan`：`project_import` 的 `traceweave.project-scan/v1` 扫描 JSON（实际字段见 `project_import/README.md`）。
- `--evidence`：冻结 engine 从该配置**纳入证据的源码**构建的 canonical `traceweave/v1` 模型。
- `--decisions`：**可选**人工评审处置文件（`.json`/`.csv`）。不提供 = 全部 `unreviewed`、候选 0 条。
- `--generated-at`：可选固定 UTC 时间（`YYYY-MM-DDTHH:MM:SSZ`）；用于字节级复现。缺省取当前 UTC 秒。
- `--include-unannotated-sources`：可选 P1，把纳入范围但无标注的源码列为 `unannotated_source`（仅提示、永不导出）。
- 退出码：`0` 成功；`2` 输入/参数/输出冲突等预期失败，stderr 一行 `error: [CODE] message`，不打印堆栈。**输出目录必须不存在**，已存在（含空目录/symlink）一律 `E_OUTPUT_EXISTS` 不覆盖；四文件写同目录临时目录后原子 `rename`。

重建已发布样例（只删除/重建 `onboarding/build/demo/` 下已知场景目录；依赖真实 `project_import/build/demo/` 产物）：

```bash
python3 onboarding/build-demo.py --clean
python3 -m unittest discover -s onboarding/tests -v
```

## 2. 输入

### 2.1 CMake 项目扫描（真实产物 `project_import/build/demo/scan-adm-*.json`）

生成器只消费 JSON，不运行 `cmake`/编译器/DOORS。实际读取：`schemaVersion`（必须 `traceweave.project-scan/v1`）、`project{name,description,sourceDir}`、`cmake{version,generator,preset,buildType,binaryDir,system}`、`config{preset,defines,compiler,configName,...}`、`includedSources[]`、`excludedSources[]`、`targets[]`。`scope.config` 取 `config.preset`（如 `adm-ext-diag`）；`scope.configDetail.configName` 是 `Release`/`Debug` 这类配置名，另含 defines/compiler/generator/buildType 等。每项 source 只读取 `file,roles,languages,targets,scope,included,reason,annotations[]`：**`annotations` 只用于在 `scope.excludedImpact` 提示“被排除源码里存在标签线索（不计证据）”，不当作对账证据**；所有匹配、缺口、未知引用的站点均来自 evidence model。`excludedSources[]` 的 `reasonLabel` 是按 reason/scope 生成的中文提示，原始 `reason` 原样保留。`includedSources[]` 与 `excludedSources[]` 必须同时存在（缺失时若给出 `sources[]` 则按其 `included` 布尔派生）；同一文件同时出现在两边报 `E_SCAN_INCONSISTENT`。口径提醒：scan 是 active configuration 的**编译图视角**，不是目录全量——未加入任何 target 的源码/头/资源不会出现在 `sources`/`includedSources`/`excludedSources` 中（合成 core 里禁用分支的 `adm_ext_diag.*` 完全缺席，启用 `adm-ext-diag` 才出现）；`excludedSources` 只含已配置但未纳入证据的条目（如测试 target 的源码）。UI 应写“当前编译配置的扫描范围（编译图）”，不是“仓库全部文件”；若预期文件缺席，应提示检查 CMakePreset/target 选择后重扫。

### 2.2 证据模型（`evidence-adm-*.traceweave.json`，engine canonical `traceweave/v1`）

读取 `schemaVersion=="traceweave/v1"`、`project`、`requirements[{id,title,source}]`、`codeLocations[{uid,requirementId,file,symbol,anchorLine,tagLine,evidence,rawValue,tag,status}]`、可选 `codeContents{file:源码文本}`、`sources.doorsSnapshots[]`、`demo`。对账结果**从 requirements + codeLocations 派生**，不信任文件中预先汇总的 `gaps/orphans/stats`：

- 需求至少有一个 `status=="linked"` 位置 → `already_matched`；没有有效位置 → `doors_gap`。
- `status=="orphan"` 的位置按其 `requirementId` 聚合 → `unknown_reference`（即使 stored `orphans` 缺失也可发现）。
- `linked` 指向不存在的需求，或 `orphan` 的 ID 又在 requirements 中 → `E_EVIDENCE_INCONSISTENT`（先重建/verify 证据模型）。
- 重复的完全同站点（requirements/status/file/tagLine/anchorLine/symbol/evidence 相同）去重并计入 `counts.sitesDeduplicated`；无 orphan 是合法场景（未知引用 0、候选 0）。ID 含控制字符/超长/空报输入错误；所有文本只作为数据，不执行。
- `sites[].line` 是 `tagLine`（`@satisfies` 标注所在 1-based 物理行，与 engine `orphans[].line` 一致）；`anchorLine` 是声明起始行。`titleHint` 仅来自该符号的 Doxygen `@brief`（需 `codeContents`），否则回退符号名，`titleHintOrigin` 为 `doxygen_brief|symbol_name|none`，`titleHintIsNormative` 恒 `false`。

### 2.3 人工评审处置（可选；生成器**不**自动产生）

未提供或未列出的未知引用一律 `unreviewed`，不进入任何候选。支持三种 JSON 形状与 CSV（UTF-8 BOM 可接受；首行须含 ID 与处置列，可选 Note/Reviewer）：

```json
{"SSY-LLR-013":"new_requirement_candidate","SSY-LLR-099":"suspect_typo"}
```

```json
{"schema":"traceweave.doors-review-decisions/v1","decisions":{
  "SSY-LLR-013":{"disposition":"new_requirement_candidate","note":"经需求作者与需求管理员核实","reviewer":"张三"}}}
```

```csv
ObservedLLRID,Disposition,Note,Reviewer
SSY-LLR-013,new_requirement_candidate,confirmed,张三
```

合法处置值：`new_requirement_candidate`、`suspect_typo`、`snapshot_to_refresh`、`unreviewed`（显式清空）。重复 ID、未知处置、坏类型、坏 CSV 报错非零。处置只对**当前证据模型中的 unknown_reference** 生效：对 DOORS 缺口/已匹配/不存在的 ID 的处置被忽略并记录在 `review.ignored[]`（`reasonCode: not_an_unknown_reference | unknown_id_not_in_scan`），**不会**据此生成候选。演示用显式决策见 [`fixtures/adm-ext-diag-decisions.json`](fixtures/adm-ext-diag-decisions.json)（标注 synthetic demo）。前端本地点击处置只改 UI state，不是本文件；要生成候选必须由评审人显式落处置文件并重跑生成器。

## 3. 输出（每次四文件）

| 文件 | 用途 |
|---|---|
| `doors-handoff.json` | canonical `traceweave.doors-handoff/v1`，供 UI 消费 | 
| `candidate-requirements.csv` | UTF-8 BOM、RFC 4180 CRLF、全字段加引号；**仅** `review.exportable=true`（即 `new_requirement_candidate`）的未知引用行，`Status=PROPOSED_NOT_APPROVED`，`ProposedRequirementText` 恒空 |
| `doors-intake-instructions.md` | 给需求管理员/质量人员的中文操作单：方向与边界、候选逐条 evidence、DOORS 正规流程步骤、字段说明、非候选项与配置影响、TBD 签批边界（随数据动态生成） |
| `handoff-review-checklist.md` | 可打印评审清单：范围确认、对账复核、逐条未知处置、候选核对/DOORS 闭环、签批 TBD；未签批、不表示通过 |

`doors-handoff.json` 顶层：

| 字段 | 含义 |
|---|---|
| `schema` / `generatedAt` / `generator` / `demo` | `traceweave.doors-handoff/v1`；UTC 秒；生成器名/版本；仅当 evidence `demo:true` 时 `demo:true` |
| `project` | 来自 evidence 的 `name,id,baseline,description,snapshotDate,englishName,targetStandardProfile`（有则保留） |
| `scope` | `config`（preset 名）、`configDetail{preset,configName,buildType,generator,compiler,defines,binaryDir,cmakeVersion,system}`、`targets`（纳入）、`excludedTargets[{name,type,scope,reason,reasonLabel}]`、`includedSources[]`（相对路径字符串）、`excludedSources[{file,roles,languages,targets,scope,included,reason,reasonLabel,annotationHintCount,annotationHintIds}]`、`includedSourceCount`、`excludedSourceCount`、`summary`、`excludedNote`、`excludedImpact{sourcesWithAnnotationHints,llrIds,note}` |
| `doorsSnapshot` | `modules[]`、`snapshots[]`、`targetModuleForCandidates`、`targetModuleRule`（当前快照模块名唯一才给候选目标模块线索，多模块/缺失为空）、`note` |
| `counts` | 见下 |
| `itemOrder` / `items[]` | `itemOrder=["unknown_reference","doors_gap","already_matched","unannotated_source"]`；items 按该顺序、组内 ID 自然排序 |
| `candidates[]` | **派生**自可导出项（与 CSV 同源同步）；默认 `[]`。字段：`candidateId,observedLLRID,suggestedTitleHint,suggestedTitleHintOrigin,suggestedTitleHintIsNormative=false,suggestedTitleHintDisplay,proposedRequirementText="",proposedRequirementTextState="AWAITING_REQUIREMENT_AUTHOR",doorsTargetModule,doorsTargetModuleRule,evidenceFile,evidenceSymbol,evidenceLine,annotationEvidence,status="PROPOSED_NOT_APPROVED",reviewDisposition="new_requirement_candidate",sourceConfig,generatedAt,reviewer,reviewNote,notes,sites[]` |
| `review` | `dispositions[]`（三项可选，含 `value,label,exportable,exportableToCandidateCsv,meaning,codeSideAction,doorsAction`）、`defaultDisposition:"unreviewed"`、`defaultDispositionLabel`、`exportableValues:["new_requirement_candidate"]`、`exportRule`、`decisionsProvided`、`decisionsSha256`、`applied[]`、`ignored[]`、`localUiNote` |
| `candidatePackage` | CSV 文件名/行数/状态值/提示与正文政策 |
| `instructions` | `title:"DOORS 交接中心"`、`readOnly:true`、`writesBackToDoors:false`、`autoCreatesRequirements:false`、`steps[]`（5 步：confirm-scope/reconcile/review/export/return）、`boundaries[]`、`directionTerminology[]`、`intakeInstructions`、`reviewChecklist` |
| `inputs` | `scan.sha256`、`evidenceModel.sha256`、`reviewDecisions{provided,sha256}`（原文件字节） |
| `documents` | 两份 Markdown 的 `path/sha256/bytes` |
| `candidateCsv` | `filename,sha256,bytes,rowCount,statusValue` |

`counts` 字段：`includedSources,excludedSources,includedTargets,excludedTargets,requirementsInSnapshot,annotations,validAnnotations,orphanAnnotations,matchedRequirements,doorsGaps,unknownReferences,unknownSites,unknownUnreviewed,unknownNewRequirementCandidates,unknownSuspectTypo,unknownSnapshotToRefresh,unannotatedSources,candidateRows,reviewDecisionsProvided,reviewDecisionsApplied,reviewDecisionsIgnored,sitesDeduplicated,unknownByDisposition{unreviewed,new_requirement_candidate,suspect_typo,snapshot_to_refresh}`。`annotations=validAnnotations+orphanAnnotations`；`annotations` 计入全部 `codeLocations`（含孤立引用标注），不是覆盖率分子。

`items[]` 每项统一字段：`id,requirementId,kind,kindLabel,title,summary,reason,recommendedAction,priority,status,statusLabel,suggestedAction,suggestedActionLabel,classification,titleHint,titleHintOrigin,titleHintIsNormative,sites[],siteCount,doors,sourceFile,review{disposition,dispositionLabel,reviewed,exportable,note,reviewer,source},exportableToCandidateCsv`。`sites[]`：`{id,uid,file,symbol,line,anchorLine,evidence,rawValue,tag,titleHint,titleHintOrigin,titleHintIsNormative}`。`doors` 对 matched/gap 给出快照来源（`status,module,moduleVersion,absoluteNumber,objectId,sourceKind,sourceFile,sourceRow`），unknown 为 `null`；`review.disposition="not_applicable"` 于非 unknown。

| kind | status | 界面 label（`kindLabel` / `statusLabel`） | `suggestedAction` | 候选 CSV？ |
|---|---|---|---|---|
| `already_matched` | `matched` | 已匹配 · 无需导入 / 无需导入 DOORS | `no_import_needed` | 否 |
| `doors_gap` | `gap_no_code_anchor` | DOORS 需求缺口 / 待代码侧补证据 | `supplement_code_evidence_or_confirm_not_built` | **永不** |
| `unknown_reference` | `unreviewed` | 代码未知引用 / 待人工核实 · 不导出 | `manual_review_required` | 否 |
| `unknown_reference` | `new_requirement_candidate` | 代码未知引用 / 真新增候选 · 待回填 DOORS | `route_to_doors_candidate_intake` | **是（唯一）** |
| `unknown_reference` | `suspect_typo` | 代码未知引用 / 疑似笔误 · 改代码注释并重新评审 | `fix_code_annotation` | 否 |
| `unknown_reference` | `snapshot_to_refresh` | 代码未知引用 / 快照未含该 LLR · 仅补导 DOORS 快照 | `refresh_doors_snapshot` | 否 |
| `unannotated_source`（仅 `--include-unannotated-sources`） | `optional_review` | 未标注源码（可选）/ 可选检查 | `review_annotation_coverage_optional` | 否 |

`candidate-requirements.csv` 列（顺序稳定，14 列）：`CandidateID,ObservedLLRID,SuggestedTitleHint,ProposedRequirementText,DOORSTargetModule,EvidenceFile,EvidenceSymbol,EvidenceLine,AnnotationEvidence,Status,ReviewDisposition,SourceConfig,GeneratedAt,Notes`。`CandidateID = CAND-<ObservedLLRID>`（常规字符时；否则 `CAND-<sha256 前 12 hex>`；重名再补序号）。多个站点时 `EvidenceFile/EvidenceSymbol/EvidenceLine/AnnotationEvidence` 以 ` | ` 连接、下标对齐；`AnnotationEvidence` 因以 `@` 开头在 CSV 展示层为 `'@satisfies …`（见下）。`SuggestedTitleHint` 带 `[code-context hint · Doxygen @brief 或 symbol name; non-normative]` 前缀；`ProposedRequirementText` **空**；`DOORSTargetModule` 仅当前快照模块名唯一时填该模块（ADM 为 `SSY_LowLevelRequirements`），否则空待管理员确认；`Notes` = 固定非规范/未审批/正文留空声明 + `评审人：…` + `评审备注：…`（若有）。

**CSV 公式注入防护（CWE-1236，可逆）**：所有单元格若以 `=`、`+`、`-`、`@`、Tab/CR/LF 开头，或前导 ASCII 空白后跟 `= + - @`，或原本以 `'` 开头，则在展示层前加一个 `'`（原本的 `'` 双写）。还原：`from tw_onboarding.csvsafe import restore_csv_cell`；`doors-handoff.json` 永远保存原文。机器消费优先读 JSON。`@satisfies …` 单元格的 `'` 是保护前缀，不是数据被改写。

## 4. 真实样例（`onboarding/build/demo/`，由 `build-demo.py` 从真实 `project_import/build/demo/` 生成）

| 场景目录 | 输入（真实 scan / evidence） | 处置 | matched | gaps | unknown（unreviewed / new / typo / refresh） | candidate CSV 行 | `doors-handoff.json` SHA-256 |
|---|---|---|---|---|---|---|---|
| `adm-core/` | `scan-adm-core.json` / `evidence-adm-core.traceweave.json`（9 included, 0 excluded） | 无 | 10 | 2（008/009） | 1（1/0/0/0；仅 099） | 0 | `cb390ba360b4ebbc094288c540f83f7fcdd75577e6cda3323bd5b4279920f7b5` |
| `adm-ext-diag/` | `scan-adm-ext-diag.json` / `evidence-adm-ext-diag.traceweave.json`（11 included, 0 excluded） | 无 | 10 | 2（008/009） | 2（2/0/0/0；013+099） | 0 | `97c2e9bbb3f16ae6c9a3349c9f87485bcefbbd23f09f5fadbf61577fd8f2f922` |
| `adm-ext-diag-reviewed/` | 同 adm-ext-diag | 显式 [fixtures/adm-ext-diag-decisions.json](fixtures/adm-ext-diag-decisions.json)：013→new、099→suspect_typo | 10 | 2 | 2（0/1/1/0） | **1**（仅 `CAND-SSY-LLR-013`） | `e0799061dc227c27ff0255d779e7ac3bb9a3d528ddc41b28ffcd853b91e70b21` |
| `adm-with-tests/` | `scan-adm-with-tests.json` / `evidence-adm-with-tests.traceweave.json`（9 included, 1 excluded） | 无 | 10 | 2 | 1（1/0/0/0；仅 099） | 0 | `f88aa02bdc5f91689296d3ce8e00b3528c3491e74a266c27653a46a8744f7337` |

- `onboarding/build/demo/index.json`（`traceweave.doors-handoff-index/v1`）列出场景、摘要、文件相对路径、counts 与上述 SHA-256；旗舰 UI 切换 preset 时按配置加载对应目录，**一份 `doors-handoff.json` 只对应一个编译配置**。`adm-ext-diag-reviewed` 是显式评审决策演示，不是默认自动导出。
- 真实 reviewed 候选项：`CAND-SSY-LLR-013`；`ObservedLLRID=SSY-LLR-013`；`SuggestedTitleHint="Screen enabled extended diagnostic channels for stale sample ages."`（`doxygen_brief`，非规范提示）；`ProposedRequirementText=""`；`EvidenceFile=src/adm_ext_diag.c`、`EvidenceSymbol=adm_ext_diag_stale_channels`、`EvidenceLine=39`（标注行；`anchorLine=41`）；`AnnotationEvidence=@satisfies SSY-LLR-013`；`DOORSTargetModule=SSY_LowLevelRequirements`；`Status=PROPOSED_NOT_APPROVED`；`ReviewDisposition=new_requirement_candidate`；`SourceConfig=adm-ext-diag`；`GeneratedAt=2026-12-17T06:00:00Z`。
- 真实 `adm-ext-diag` 未 review：013 与 099 均 `unreviewed`，`candidates=[]`，CSV 只有表头（235 字节，BOM+表头+可选无数据行）；显式决策后 CSV 1 数据行（1047 字节）。`adm-with-tests` 的 `scope.excludedSources[0]` 为 `tests/adm_cmake_smoke_test.c`（`scope:test`、`reason:excluded:test-target`），其 `@satisfies SSY-LLR-001` 仅出现在 `scope.excludedImpact`（`sourcesWithAnnotationHints:1`、`llrIds:["SSY-LLR-001"]`），**不计证据、不参与对账、不建议导入 DOORS**；该配置证据没有 013 未知引用（测试源码里的 013 不存在于该配置）。
- 真实输入 SHA-256（以 `project_import/build/demo/` 当前文件为准）：`scan-adm-core=41367bc7…f2091`、`scan-adm-ext-diag=6d3100d1…9dd1`、`scan-adm-with-tests=166f3149…01e30`；`evidence-adm-core=evidence-adm-with-tests=7d94d6cb…b09a`、`evidence-adm-ext-diag=3c21e6d6…53ba`；这些原样记在每份 `doors-handoff.json → inputs` 与生成的操作单里。
- 复现：`python3 onboarding/build-demo.py --clean`；所有样例 `generatedAt=2026-12-17T06:00:00Z`。

## 5. 测试与已验证范围

```bash
python3 -m unittest discover -s onboarding/tests -v
# 终态：Ran 29 tests, OK（23 个自包含单元测试 + 6 个真实集成/已发布样例测试）
```

- `tests/test_onboarding.py`（23）：四类分类；仅 reviewed 真新增入 CSV；未 review 0 行；缺口/已匹配/过期处置永不出候选；`snapshot_to_refresh` 不导出；无 orphan；可选 unannotated；Doxygen/符号名 hint 回退；JSON 扁平/对象/列表与 CSV 决策；公式注入可逆性与恶意 ID/文本；重复站点去重；多站点对齐；缺字段/坏类型/NaN/矛盾证据/超长或控制字符 ID 均非零且不落盘；输出存在不覆盖、无临时残留；固定时间字节确定性；文档哈希与契约字段；CLI 退出码。
- `tests/test_real_artifacts.py`（6，真实产物缺失时自动 skip；本次真实全部执行通过）：三配置真实 scan+evidence 的计数/ID 断言；reviewed CSV 仅 013 一行且 `ProposedRequirementText=""`、`Status=PROPOSED_NOT_APPROVED`；008/009/099 不在 CSV；adm-core 只有 099 unknown；adm-with-tests 排除测试源码、013 不是 unknown；发布样例哈希/文档/candidates 自洽。
- **已验证**：纯 Python 3 标准库（本机 3.14.6 实测；语法要求 ≥3.10）；对真实 CMake 4.3.3 File API 扫描产物与冻结 engine 证据模型离线处理；真实产物为合成 ADM 演示。
- **未验证/边界**：不是 DOORS 写入器，未连接真实 DOORS 8.3/9.2；DXL 模板未实机；未对真实客户项目规模/性能、真实 Windows 浏览器/Excel 做验收；未做 UI 渲染（由旗舰 UI 读取 JSON；详见 `docs/proposal/06`）；不生成也不验证需求正文、批准状态；需求管理员/质量签批字段均为 TBD 模板。本工具不授予也不豁免 DO-330 工具资格。

## 6. 目录

```text
onboarding/
  README.md                 本文件
  tw-onboarding             repo-local 启动器（等价 python3 -m tw_onboarding）
  build-demo.py             从真实 project_import 产物重建已发布 demo（仅 --clean 时替换已知场景）
  tw_onboarding/            __init__, cli, core, inputs, hints, render, csvsafe, errors
  fixtures/adm-ext-diag-decisions.json   显式演示评审处置（synthetic）
  tests/                    test_onboarding.py（单元）, test_real_artifacts.py（真实集成）
  build/demo/               index.json + 4 场景目录（实际生成物）
```

完整设计（用户旅程/线框/状态机/治理/接口/路线/残余）见 [`docs/proposal/06-project-import-and-doors-handoff.md`](../docs/proposal/06-project-import-and-doors-handoff.md)。
