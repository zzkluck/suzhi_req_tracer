# SSY TraceWeave 工具资格材料包（DO-330 / ED-215 可裁剪草稿）— 最终 R4 回填

| 项目 | 内容 |
|---|---|
| 文档类型 | 材料包导航（Package Guide） |
| 工具工作名 | SSY TraceWeave（溯织）— `TraceWeave Engine 0.1.0`，`traceweave/v1` |
| 文档状态 | **DRAFT / TEMPLATE：草案与空白模板，不是批准记录，不是资格证据；版本 0.1 DRAFT** |
| 日期 | 2026-12-17（Asia/Shanghai）；最终回填基于独立 evidence-redteam 最终 R4 报告（报告 SHA-256 `30c5fb12c580cf90e9b471e181d1a98393fa00c4f2882e47bbae9a586d9f634d`） |
| 项目 / 批准人 | TBD；未评审、未签批、未获局方认可，未授予任何 TQL |
| 效力声明 | **不得作符合性声明。** 本材料包不表示已符合 DO-330 / ED-215，不授予 TQL，不替代 PSAC / TQP 或主管当局 / 审查方 / DER 的决定。 |

## 1. 先看最终事实（R4 最终冻结版）

1. **R4 最终冻结快照 `2026-12-17T04:53:24Z`（04:54:38Z 只读复制）核心验收范围：独立 evidence-redteam 最终报告结论“通过”，仅限该冻结快照的核心追溯 / 校验 / 导出行为。** 独立最终探针 **57/57 = 52 OK + 5 RESOLVED（0 FINDING / 0 MISMATCH / 0 ERROR）**；另红队新建 R4 强化探针 3/3 OK（同 workspace 普通 `real.c` + 无写端 FIFO + 已绑定 AF_UNIX socket，0.073 秒 rc0，仅普通文件进入模型，恰 2 条 `FILE_READ_ERROR`）。最终自带 **`Ran 299 tests in 0.722s / OK (skipped=1)`**，=原 117 + 红队对抗热修回归 23 + 可选 GTest 域 159；唯一 skip 是复制目录中外部 catalog parity 的环境跳过，不是失败。
2. **R1 曾发现的 RT-01..07 与 R3 新发现的 LOW RT-08 已全部 Closed（最终 R4，无开放 Blocker/High/Medium/Low FINDING）**：HIGH RT-01 非声明语句前误锚→缺口变 covered；MEDIUM RT-02 CSV 公式注入、RT-03 verify 接受 NaN / Infinity；LOW RT-04 超长整数 traceback、RT-05 后段 NUL、RT-06 symlink 越界、RT-07 CSV NUL；R3 新增 LOW RT-08 无写端 FIFO 阻塞 → R4 定向热修后独立复测关闭。**历史不抹掉**：R1 未通过；R2 仅 RT-01 关闭；R3 RT-01..07 关闭但 RT-08 仍开放、当时仅条件通过；R4 才全部关闭。完整时间线 / 证据 / 哈希见 [10-r4-final-verification-closure.md](10-r4-final-verification-closure.md)。
3. **TraceWeave 仍不是已鉴定工具，未获任何 TQL，不是认证工具，当前无任何工具资格信用。** 所有材料仍 DRAFT / TEMPLATE / EXAMPLE；独立红队关闭的是“原开发候选缺陷”，提供更强的**开发候选证据**，**不等同正式资格独立验证、正式批准、TQL、需求正确性、适航或安全认证**。剩余 `NOT_VERIFIED` / `NOT_IMPLEMENTED` / `PARTIAL` 未关闭为资格结论；项目仍须做正式 TOR / TQP / 独立资格验证、目标环境 / 真实 DOORS / Doxygen / 现场确认与审批。
4. **最终产品范围变化**：R4 最终 Engine 已含可选 **GTest 测试追溯域**（`import-gtest` / `report-gtest`、模块 `traceweave_engine/gtest/*`、159 个开发单测及合成 GTest demo）。原 `research/gtest` 28 tests 仍为早期研究资产，不再是最终产品全貌；独立红队对 GTest 仅辅助运行 159 自带测试及检查 `--include-tests` CSV / 模型不回归，**未对其领域正确性做红队级独立审查**，本包新增 `TW-FUN-018` 保持 `NOT_VERIFIED`，不借 299 总数给 GTest 资格信用。Web / Studio / VS Code 扩展仍不纳入资格基线。
5. **用途与 TQL 判断不变**：仅只读导航 + 独立人工复核并保留全部验证：通常不主张正式资格但须项目工具评估书面论证（当前 R4 核心缺陷虽关闭，仍不得夸大为验证工具）。若用于削减验证 / 自动关闭缺口 / 审定依赖证据，可能命中 Criterion 2/3；生成代码或可执行配置进入机载软件可能命中 Criterion 1；测试生成 / oracle 另评。**条件式公开映射**（非对本工具的定级）：目标软件 Level C 下 Criterion 1→TQL-3；Criterion 2 或 3→TQL-5。最终由申请人 PSAC/TQP 与审查方书面确认。

### R4 后新增能力与资格边界（2026-12-17）

**下列工作均为 R4 最终冻结 `2026-12-17T04:53:24Z` 之后的后续开发原型，不属于 R4 原 44 条基线工具资格证据，也未计入 / 未改动 [08 矩阵](08-tool-requirements-verification-matrix.csv) 的 44 条验收事实。** 表中开发测试计数为项目研发 / 工作台账通告（本资格包未将其作为资格测试证据复核）；**开发自测通过不等同正式资格独立验证、工具鉴定、TQL、适航批准或可作信用输出**。

| R4 后新增工作项（开发原型） | 性质 / 可见状态 | 开发测试计数（通告） | 资格边界 |
|---|---|---:|---|
| `project_import`：CMake 项目导入 | post-R4 开发原型（新增导入能力） | `project_import` **26** | 非 R4 冻结基线 / 非原 TOR 范围；其需求、输入 / 错误边界、解析与对账正确性未纳入本包资格证据；不继承 R4 核心红队关闭结论。 |
| `onboarding`：项目接入 / 引导 | post-R4 开发原型 | `onboarding` **29** | 非原 44 条 / 非资格运行确认；不可将自测通过当正式独立验证或现场验收。 |
| `hierarchy`：三层追溯（新增追溯层次） | post-R4 开发原型（扩展原 LLR↔源码锚点范围） | `hierarchy` **78** | 原 R4 证据仅覆盖基线核心 LLR ↔ 源码 / 既有导出域，不外推到三层关系、汇总口径或结论；三层需求与准则另评。 |
| `doors_sync`：DOORS 同步原型 | post-R4 开发原型（同步 / 写回方向的新能力，不同于基线只读快照导入） | `doors_sync` **48** | 不属于 R4 只读冻结基线，不改变本包 06 对基线“只读、不连 DOORS、不回写”的限制；如进入批准活动须重新评估权限 / 写回危害、工具角色、TOR、数据完整性与独立验证；未评估前不得用于真实 DOORS 写操作 / 信用。 |
| `rc1` 旗舰更新 / `rc2` 开发中（新旗舰 UX） | post-R4 后续原型发布线；`rc1` 旗舰更新有开发测试计数通告，`rc2` 仍在开发 | `rc1` 旗舰 **247**；`rc2` 计数未提供 / 未验证 | 非 R4 TCI / 原 44 条验收；前端体验 / 新工作流自测不证明底层工具正确性、可用性确认或资格信用；`rc2` 开发中不作任何通过声明。 |

**适用规则**：上述 post-R4 原型在未另行完成受控评估前，只可作内部试验 / 合成 / 脱敏演练，不得作为航空项目的验证信用、审定依赖证据、缺口关闭或阶段放行依据，也不得用其开发测试数叠加成“资格通过数”或改写 R4 历史。**如未来拟用于任何所需适航活动，必须按项目变更与资格流程重新做工具角色 / 预期用途（准则与假定 TQL）、工具需求 / TOR、验证、配置基线、变更影响评估（CIA）、独立复测及必要的审查方确认；是否纳入新 TQP / 范围、是否需正式资格由申请人 PSAC / 审查方决定。** 本包所有材料仍 DRAFT / TEMPLATE / EXAMPLE，未获 TQL。

## 2. 文件清单与状态

| 文件 | 用途 | 状态 |
|---|---|---|
| [00-qualification-strategy.md](00-qualification-strategy.md) | 用途场景 S0–S5、准则 / TQL、职责与 G0–G5 gate、缺陷关闭后的路线 / 风险、历史保留 | DRAFT，最终 R4 回填 |
| [01-tool-qualification-plan.md](01-tool-qualification-plan.md) | TQP 草案 / 模板：范围（含可选 GTest 边界）、标准占位、角色独立性、生命周期、验证/CM/问题/供应方、偏差 | DRAFT + TEMPLATE |
| [02-tool-requirements-specification.md](02-tool-requirements-specification.md) | **44 条** `TW-*` 最终状态；含新增 `TW-SAF-011` FIFO/socket 与 `TW-FUN-018` GTest | DRAFT，最终 R4 回填 |
| [03-tool-verification-strategy-and-results.md](03-tool-verification-strategy-and-results.md) | 验证方法、最终 R4 实测 / 探针 / 覆盖缺口、关闭结论、残余边界与后续独立资格验证路线 | DRAFT，最终 R4 回填 |
| [08-tool-requirements-verification-matrix.csv](08-tool-requirements-verification-matrix.csv) | UTF-8 BOM 机器可读矩阵：44 条 × 15 列，与 02 / 03 同编号；含 R4 关闭证据与残余边界 | DRAFT，最终 R4 回填 |
| [04-tool-accomplishment-summary-template.md](04-tool-accomplishment-summary-template.md) | TAS 草案 / 模板；保留“资格活动未完成 / 未通过正式资格总结”，不把红队关闭写成资格通过 | DRAFT + TEMPLATE，最终事实回填 |
| [05-tool-configuration-index-template.md](05-tool-configuration-index-template.md) | TCI TEMPLATE：最终 R4 冻结基线与 59 文件哈希、旧 R1 基线历史、最终 demo 产物；非批准 TCI | TEMPLATE + 真实最终快照 |
| [06-user-operational-guide-and-restrictions.md](06-user-operational-guide-and-restrictions.md) | 最终用户运行指南 / TOR 素材：安装、输入、禁止用途、覆盖口径、已闭合防护与残余边界、角色 SOP | DRAFT，最终 R4 回填 |
| [07-records-and-checklists.md](07-records-and-checklists.md) | 评审 / PR / CIA / 发布 / 现场验收 / 资格批准单模板；全空白 TBD，无伪签 | TEMPLATE，最终事实说明 |
| [09-reference-sources.md](09-reference-sources.md) | 官方 / 权威来源与最终内部证据索引；访问日期 2026-12-17 | DRAFT / 参考索引 |
| [10-r4-final-verification-closure.md](10-r4-final-verification-closure.md) | **R1→R2→R3→R4 缺陷发现、修复、独立复测关闭史；最终冻结身份、错误映射、残余边界** | DRAFT 关闭史，不替代报告原件 |
| [tc-template.md](tc-template.md) | 测试用例 / 验证规程模板 | TEMPLATE |
| [examples/sample-usage-decision-record.md](examples/sample-usage-decision-record.md) | 条件式用途评估讨论示例（A–D 场景；非裁定，不预授予 TQL） | EXAMPLE / DRAFT |
| [scripts/check_qualification_package.py](scripts/check_qualification_package.py) | 只读维护自检：链接、CSV、编号 / 状态一致性、真实测试名、最终哈希与历史未抹除检查 | 工具脚本 |

> 术语：采用公开资料可核对的 TQP / TOR / TCI / TAS；**未核实 “Tool Qualification Summary” 是正式数据项名称**，不用于批准记录。具体目标、活动、独立性、数据项与裁剪须按现行 DO-330 / ED-215 正文由有资质人员确认。工程文件名 `01`–`10` 只是本包导航编号。

## 3. 最终 R4 真实身份与工作台账

| 事实 | 最终值 / 证据 |
|---|---|
| 最终冻结 / 复制 | `2026-12-17T04:53:24Z` 冻结；`04:54:38Z` 红队只读复制到 `verification/redteam/retest-r4/engine`；当前工作区 engine 与该副本 59 文件逐项一致（本包回填只读核对） |
| 最终 59 文件清单 | `verification/redteam/retest-r4/engine-sha256.txt`，SHA-256 `500bcbf7c8b7a4fda36ba637e3f1d1049b23f3ba8ce7b2bdcee9214bbddd85d6` |
| 关键最终源码哈希 | `cscan.py` `18b57aa4bfcb124e0087a6a4ec5d45a6711a02d48c6059db7a29f8f6deefac98`；`builder.py` `06f5f896b8ac633f5850c48e3fa1bf5a5dffc046fb5787aaa5ee4982a6f14437`；`exporters.py` `505da1003e8207bd3d83edbb65cda3ba42dd78452483b296fe6112866f21d116`；`modelio.py` `e613d662d1a707abefbe5b44f71f8b813cdac9ee834a41aecb1050ffd3ae009f`；`verify.py` `f0bf48a101ba30e816b63e81750fd8aa38b755450c4baa3ac298452b229f03f9`；`config.py` `e70dd985baadfc1d4a93bda0a91c42f082b89178c2062467698d01a79fcbd9cd`；`cli.py` `81f9d95f9d4acf0e3169f0d3beef932fa43ecec08569232b944d736a67f999b2`；`README.md` `66f6c18a9cdc2bef1c525467a802b719de9b4f31783c39d1d8d1c41f89df177f`；全量见 05 |
| 最终 demo（合成，非资格结果） | `trace-model.json` `524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39`，`generatedAt=2026-12-17T04:53:14Z`，`demo:true`；CSV `a57a408be53bbf537141377254bdebea2227ed5bc2a0abb6a2bd46bc8db5e668`；dox `24d237e7af45880a58bf82626f05a05b12e321f1547c487f27d51580007a073f`；HTML `fc014a5ef61d270409f245482349c45555376e70f4a15f41aaa8cfc6d5c2069c`。统计仍 12/10/2/14/1/15/83.3% 标注覆盖；不是验证覆盖率 / 合格率。R4 重建四产物与交付逐字节一致。 |
| 最终独立报告 | `docs/verification/evidence-redteam-report.md`（232 行，SHA-256 `30c5fb12c580cf90e9b471e181d1a98393fa00c4f2882e47bbae9a586d9f634d`） |
| 最终探针 / 单测证据 | `retest-r4/results/final-checks.json` SHA `f51712e6370e44eb86f1f72766cb8ee82ca4907d3213b7f6a31aeca69e530362`；`retest-r4/results/r4-extra-checks.json` SHA `a3dde340d63ccb0fb0bc4d4ce3272df0a04d8388d831ab1595c8c4b1d100b403`；`retest-r4/logs/01-unittest.txt` SHA `2ed35500eb78806a11c8ee86fdde5e6ecccc4a26881ddfe5d28474c82da3cb33`；日志哈希完整见 05 / 10 |
| 历史 R1 基线（保留，不删） | `verification/redteam/snapshot/engine-sha256.txt` 旧 26 文件，`2026-12-17T03:10:44Z`；原 117 tests OK、redteam `OK 134 / FINDING 10`；旧 demo `2edd708a…`。**不是最终资格基线**，只作缺陷复现 / 修复前后对照证据 |
| 需求工作台账（开发候选，非资格通过率） | 44 条：`DEV_CANDIDATE_PASS 21` + `DEV_VERIFIED_REDTEAM_CLOSED 7` = 开发候选 28；`PARTIAL_DEV_ONLY 5`；`NOT_VERIFIED 7`；`NOT_IMPLEMENTED 4`；`FAIL_OPEN 0`。开放缺陷清零 ≠ 资格活动完成。 |

## 4. 建议项目填写顺序（最终 R4 后）

1. **先定用途 / 信用边界**：需求 / 适航 / QA / 工具负责人填写 00 场景矩阵与 [用途决策记录](examples/sample-usage-decision-record.md)，更新 PSAC 工具评估章节并取得审查方书面意见；不要因“R4 核心通过”跳成“已可作验证信用”。
2. **认可哪些证据可复用**：由独立于开发 / 红队的项目验证评审确认最终 TCI `verification/redteam/retest-r4/engine-sha256.txt`、最终报告与矩阵；红队关闭可作为开发验证输入，但正式资格仍需项目独立验证人按批准 TQP / 预期结果复核，不得用他人证据替代自身独立性。
3. **正式资格路线**：填 [01 TQP](01-tool-qualification-plan.md) 适用标准 / 假定准则与 TQL（待审查方确认）、生命周期、角色独立性、验收阈值；冻结最终 R4 或后续变更版本；补 TOR、需求评审、正式验证规程 / 用例、结构 / 需求覆盖、性能、安全、目标 OS / Python、真实 DOORS / Doxygen、现场确认；签 [04 TAS](04-tool-accomplishment-summary-template.md) 前保持未完成。
4. **不正式资格时**：可在审查方接受的无信用 S1 辅助定位下使用最终 R4 候选；保留全部人工独立复核、配置 / 数据保密、限制、问题报告与回归。不得把 `DEV_VERIFIED_REDTEAM_CLOSED` 写成资格批准。
5. **变更 / 新缺陷**：最终冻结 `2026-12-17T04:53:24Z` 后任何源码 / 配置 / 环境变动须 CIA 与重新验证；新反例可重新打开状态，历史关闭只适用对应快照。

## 5. 如何裁剪与自检

- 不启动正式资格：至少采用 00、02 的安全 / 正确性相关项、03、06、07，作为项目工具评估、问题与现场验收；DO-330 目标表不作已符合声明。
- 正式资格：按项目 TQP / 审查方确定 TQL 与现行标准目标逐项裁剪；不凭本包删减强制目标 / 独立性；不编造目标编号 / 表格计数。
- 自检命令：`python3 docs/qualification/scripts/check_qualification_package.py`。只查链接、CSV 结构、02/08 同编号 / 状态、真实测试名、最终哈希 / 历史保留与诚实措辞；**不是资格验证 / 批准**。
- 来源访问日期均为 2026-12-17；正式提交以合法持有的现行标准、PSAC、TQP 与审查方往来为准。相关提案 [技术方案](../proposal/00-technical-proposal.md)、[适航保障](../proposal/04-assurance.md) 等为背景，如与最终 R4 事实 / 正式标准冲突，以最终报告、正式标准与审查方为准。
