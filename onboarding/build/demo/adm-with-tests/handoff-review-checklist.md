# 交接评审清单（handoff-review-checklist）

> 项目：`ADM 大气数据监控器（合成演示）`｜编译配置：`adm-with-tests`｜生成时间：`2026-12-17T06:00:00Z`｜生成器：`tw-onboarding 0.1.0`
> 状态：**DRAFT / TBD 模板**。本清单由使用单位在真实评审中填写和签批；工具不签批、不替代评审或适航审查，未填写不表示已通过。

## A. 确认扫描范围

- [ ] 已确认当前编译配置为 `adm-with-tests`，纳入 targets：`adm_core`。
- [ ] 已核对纳入证据的 9 个源码文件与排除的 1 个文件及其原因（`doors-handoff.json → scope`）；排除是预期的，或已记录需切换配置/修正 CMake 后重扫。
- [ ] 已抽查排除明细（1 个）：`tests/adm_cmake_smoke_test.c`（`测试源码：未纳入当前配置的追溯证据`；原始 reason `excluded:test-target`）。
- [ ] 已注意：已排除源码中扫描到注释标签线索 `SSY-LLR-001`，但**不计入证据、不参与对账、不建议导入 DOORS**；仅作配置影响提示。
- [ ] 已确认证据模型来自当前编译配置纳入的源码与当前 DOORS 快照（输入 SHA-256 见 `doors-handoff.json → inputs`）。
- 评审人：TBD｜日期：TBD｜备注：TBD

## B. 与当前 DOORS 快照对账、逐条处置

- [ ] 已复核计数：快照需求 12；有效标注 14；已匹配 10（**无需导入**）；DOORS 缺口 2；代码未知引用 1。
- [ ] DOORS 需求缺口（去代码侧补证据或确认未被本配置编译；**不是往 DOORS 导入**）：
  - `SSY-LLR-008`：处置结论 TBD｜责任人 TBD｜是否本配置未编译 TBD
  - `SSY-LLR-009`：处置结论 TBD｜责任人 TBD｜是否本配置未编译 TBD
- [ ] 全部代码未知引用均已逐条人工判定，未处置（unreviewed）数量 = 1；未处置项没有进入候选 CSV。

逐条人工处置记录（默认全为待核实；填写后由评审决策文件回灌生成器）：

- [ ] `SSY-LLR-099`（1 个站点，如 `src/adm_health.c:42` / `adm_fault_count_clear`）—— 当前判定：**待人工核实 · 不导出**（`unreviewed`）｜复核人 TBD｜日期 TBD

## C. 候选逐条核对与 DOORS 正规流程闭环（仅 `candidates` 内条目）

- [ ] 本包 `candidates` 为空、候选 CSV 0 数据行：**无需交需求管理员创建任何 LLR**。
## D. 非候选处置与配置影响留痕

- [ ] 疑似笔误（`suspect_typo`，0 条）：无。已修正源码 `@satisfies` 引用并重新评审/扫描，未向 DOORS 导入。复核人 TBD。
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
