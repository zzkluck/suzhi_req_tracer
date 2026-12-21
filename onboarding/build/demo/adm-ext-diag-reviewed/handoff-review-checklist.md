# 交接评审清单（handoff-review-checklist）

> 项目：`ADM 大气数据监控器（合成演示）`｜编译配置：`adm-ext-diag`｜生成时间：`2026-12-17T06:00:00Z`｜生成器：`tw-onboarding 0.1.0`
> 状态：**DRAFT / TBD 模板**。本清单由使用单位在真实评审中填写和签批；工具不签批、不替代评审或适航审查，未填写不表示已通过。

## A. 确认扫描范围

- [ ] 已确认当前编译配置为 `adm-ext-diag`，纳入 targets：`adm_core`。
- [ ] 已核对纳入证据的 11 个源码文件与排除的 0 个文件及其原因（`doors-handoff.json → scope`）；排除是预期的，或已记录需切换配置/修正 CMake 后重扫。
- [ ] 已确认证据模型来自当前编译配置纳入的源码与当前 DOORS 快照（输入 SHA-256 见 `doors-handoff.json → inputs`）。
- 评审人：TBD｜日期：TBD｜备注：TBD

## B. 与当前 DOORS 快照对账、逐条处置

- [ ] 已复核计数：快照需求 12；有效标注 14；已匹配 10（**无需导入**）；DOORS 缺口 2；代码未知引用 2。
- [ ] DOORS 需求缺口（去代码侧补证据或确认未被本配置编译；**不是往 DOORS 导入**）：
  - `SSY-LLR-008`：处置结论 TBD｜责任人 TBD｜是否本配置未编译 TBD
  - `SSY-LLR-009`：处置结论 TBD｜责任人 TBD｜是否本配置未编译 TBD
- [ ] 全部代码未知引用均已逐条人工判定，未处置（unreviewed）数量 = 0；未处置项没有进入候选 CSV。

逐条人工处置记录（默认全为待核实；填写后由评审决策文件回灌生成器）：

- [ ] `SSY-LLR-013`（1 个站点，如 `src/adm_ext_diag.c:39` / `adm_ext_diag_stale_channels`）—— 当前判定：**真新增候选 · 待回填 DOORS**（`new_requirement_candidate`）；备注 `Synthetic demo: reviewer confirmed SSY-LLR-013 is a real new requirement candidate, not a typo and not missing from the current snapshot.`｜复核人 TBD｜日期 TBD
- [ ] `SSY-LLR-099`（1 个站点，如 `src/adm_health.c:42` / `adm_fault_count_clear`）—— 当前判定：**疑似笔误 · 改代码注释并重新评审**（`suspect_typo`）；备注 `Synthetic demo: reviewer judged SSY-LLR-099 a suspected typo; fix the code annotation and re-review, do not import to DOORS.`｜复核人 TBD｜日期 TBD

## C. 候选逐条核对与 DOORS 正规流程闭环（仅 `candidates` 内条目）

### CAND-SSY-LLR-013（观测 ID `SSY-LLR-013`，Status `PROPOSED_NOT_APPROVED`）

- [ ] 已核对源码证据 `src/adm_ext_diag.c:39 / adm_ext_diag_stale_channels`：`@satisfies SSY-LLR-013` 只是声明线索，已人工阅读代码确认其声称内容；SuggestedTitleHint 非规范，未被当作需求标题或正文。
- [ ] 已由需求管理员在 DOORS 当前模块/工作版与相关基线中检索，确认该 ID 不是已有需求、不是错模块/笔误、当前快照未含该 LLR 亦不成立；确认真实新增。
- [ ] 已确认正式目标模块、命名规则与属性：候选建议核对起点 `SSY_LowLevelRequirements`；实际确认结果 TBD。
- [ ] 已确认业务 ID 的取值（沿用 ObservedLLRID / 按命名规则分配并在代码标注更新后重扫）：TBD。
- [ ] 已由**需求作者**按组织规范撰写并评审标题、正文与属性（不是在 CSV 的 ProposedRequirementText 中写入；该列留空）：评审记录编号 TBD。
- [ ] 已在 DOORS 正规流程中由授权人员人工创建/提交 Draft 或 Proposed 状态的 LLR 对象（未使用 CSV 作自动导入，未绕过 DOORS 评审）：DOORS 对象引用/基线 TBD。
- [ ] 审批由授权人员按正规流程完成，并已纳入批准基线：批准记录引用 TBD（平台不修改、不伪称批准）。
- [ ] 审批后已用既有受控只读 DXL 模板从 DOORS 重新导出该正式模块/显式基线的 `doors-csv-v1` 快照、经校验、按批准渠道回平台导入；重新运行扫描/证据/生成器：该项应显示**已匹配（无需导入）**、退出候选清单。复核结果 TBD。

## D. 非候选处置与配置影响留痕

- [ ] 疑似笔误（`suspect_typo`，1 条）：`SSY-LLR-099`。已修正源码 `@satisfies` 引用并重新评审/扫描，未向 DOORS 导入。复核人 TBD。
- [ ] 仅补导快照（`snapshot_to_refresh`，0 条）：无。已从 DOORS 重新导出正确模块/基线的受控快照并回平台重扫，未新建 LLR。复核人 TBD。
- [ ] 已确认未把任何未评审代码未知引用、DOORS 缺口或已排除源码中的标签送入候选清单。

## E. 签批（TBD；由使用单位按组织流程填写）

| 角色 | 姓名 / 工号 | 结论 | 签名或电子签批引用 | 日期 |
|---|---|---|---|---|
| 需求作者（候选正文作者） | TBD | TBD | TBD | TBD |
| 需求管理员（DOORS 权威侧核对/创建） | TBD | TBD | TBD | TBD |
| 质量 / 评审代表 | TBD | TBD | TBD | TBD |
| 项目/配置管理（范围与基线确认） | TBD | TBD | TBD | TBD |

> 签批栏为 DRAFT 模板，不是已签批记录。本原型的输出不构成 DOORS 中的批准、基线或任何适航符合性结论。
