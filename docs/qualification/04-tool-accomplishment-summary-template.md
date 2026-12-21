# 04 Tool Accomplishment Summary（TAS）草案与模板 — 最终 R4 回填

| 项目 | 内容 |
|---|---|
| 文档类型 | Tool Accomplishment Summary（TAS，工具完成总结）草案 + 模板 |
| 工具工作名 | SSY TraceWeave（溯织）— TraceWeave Engine 0.1.0，`traceweave/v1`（最终 R4 冻结候选） |
| 文档状态 | **DRAFT + TEMPLATE；版本 0.1 DRAFT；未完成正式资格总结、未签批；不得作符合性声明** |
| 日期 | 2026-12-17（Asia/Shanghai）；最终 R4 冻结 `2026-12-17T04:53:24Z`（UTC）；TAS 编号 / 实际总结日期 TBD |
| 项目 / 批准人 | TBD；申请人 / 授权批准人 / QA / 审查方均未签 |
| 效力声明 | 不得作符合性声明。本文件是待填结构，不授予 TQL、不证明已符合 DO-330/ED-215、不保证适航；实际结论须授权人依真实完成证据签署并经审查方独立判定。 |

> **当前诚实结论（不得改写为已签通过）**：**正式工具资格活动未完成；本 TAS 保持“资格活动未完成 / 未通过正式资格总结（NOT COMPLETED / NOT PASSED AS A QUALIFICATION SUMMARY）”，未签批。** 但应如实记录：独立 evidence-redteam 最终 R4 报告已确认最终冻结快照**核心验收范围通过、RT-01..08 全部独立关闭、无开放 Blocker/High/Medium/Low FINDING**；这是限定范围的开发候选缺陷验证 / 红队验证结果，不等同正式资格批准或 TQL。若项目仅走无信用辅助路线，不应把本 TAS 填成“已通过资格”，应在项目工具评估 / PSAC 记录路线、人工控制与红队可复用证据，本 TAS 保持未适用 / 未完成。

> **R4 后新增边界（2026-12-17）**：本 TAS 工具标识 / 配置索引 / 验证活动均只引用 R4 原 59 文件冻结与其 44 条台账，**不包含 R4 冻结后新增的 post-R4 开发原型**：`project_import`（CMake 项目导入）、`onboarding`（接入引导）、`hierarchy`（三层追溯）、`doors_sync`（DOORS 同步原型）、`rc1` 旗舰更新 / `rc2` 开发中（新旗舰 UX）。项目研发通告的开发测试数（project_import 26、onboarding 29、hierarchy 78、doors_sync 48、rc1 旗舰 247；rc2 未提供 / 未验证）不是正式资格独立验证或工具鉴定证据，不纳入本 TAS 完成情况 / 统计 / 信用。未来如用于所需适航活动，须重新做工具角色 / 需求 / 验证 / 变更影响评估并获相应独立验证与审查方确认；本 TAS 不为其作任何资格结论。

## 1. 工具概述与资格主张

| 字段 | 内容（最终回填） |
|---|---|
| 工具标识 / 版本 | SSY TraceWeave / TraceWeave Engine `0.1.0`，`traceweave/v1`；最终 R4 冻结副本 `verification/redteam/retest-r4/engine`，59 文件清单 SHA-256 `500bcbf7c8b7a4fda36ba637e3f1d1049b23f3ba8ce7b2bdcee9214bbddd85d6`。旧 R1 基线 hash 仅历史。 |
| 工具用途最终陈述 | `[TBD：按已批准 TOR / PSAC 原文；当前仅 00 §5 候选，无正式批准用途。]` |
| 目标软件 / 等级 | `[项目 / 软件配置项 TBD]`；用户语境 Level C（以系统安全评估 / PSAC 为准）。 |
| Tool Criterion / TQL | `[TBD，由申请人评估、审查方确认]`；条件式公开映射：Level C × Criterion 1→TQL-3，Criterion 2 或 3→TQL-5；**非本工具已定级，无任何已授予 TQL**。 |
| 资格范围 / 配置 | `[TBD]`；候选基础仅核心 Engine：`build` / `verify` / `export-csv` / `export-html` / `generate-doxygen-catalog`；最终产品可选 GTest 域（`traceweave_engine/gtest/*`、`import-gtest` / `report-gtest`、`--include-tests`）当前 `TW-FUN-018 NOT_VERIFIED`，不进资格信用 / 建议正式资格范围排除或另验。Web / Studio / VS Code 不纳入。 |
| 开发者 / 使用者 / 独立红队 | `[组织 / 角色 TBD]`；evidence-redteam 独立于开发、不改 `engine/**`，只读复制冻结副本并写自有探针；其报告不是申请人正式资格签批，也不能替代项目自身独立验证与 QA 职责。 |
| 参考文件 | TQP `[TBD，01 为 DRAFT]`；TOR `[TBD，06 为素材]`；工具需求 [02 / 08](02-tool-requirements-specification.md)（44 条 DRAFT）；配置 [05](05-tool-configuration-index-template.md)；验证 [03](03-tool-verification-strategy-and-results.md)；关闭史 [10](10-r4-final-verification-closure.md)；最终报告 `docs/verification/evidence-redteam-report.md` SHA `30c5fb12…f634d`。 |

**功能概述**：纯 Python stdlib 离线追溯引擎：只读导入 DOORS CSV / Markdown、从 C/C++ 注释精确 `@satisfies` 锚定声明、输出 canonical JSON（需求 / 位置 / gaps / orphans / issues / stats / 源码哈希）；`verify` 自洽、CSV 矩阵与展示层可逆公式保护、自包含 HTML 摘要、Doxygen `@requirement` 目录生成。最终产品另含可选 GTest 测试追溯域（静态 `@verifies`、严格 XML / manifest / 注册清单对账、可选导出列）；仅执行事实 / 开发测试，不独立领域认证。**工具不做需求语义验证、不连接 DOORS、不生成机载代码、不自动批准验证。** 合成 ADM demo `demo:true` 12 / 10 / 2 / 14 / 1 / 83.3% 是标注覆盖演示，不是资格通过率。

## 2. 最终配置索引与证据身份

- 最终 TCI 冻结副本 59 文件哈希全表与证据哈希见 [05](05-tool-configuration-index-template.md)；独立最终报告 232 行 SHA `30c5fb12c580cf90e9b471e181d1a98393fa00c4f2882e47bbae9a586d9f634d`。
- 最终自带测试 `retest-r4/logs/01-unittest.txt` SHA `2ed35500…cb33`：`Ran 299 tests in 0.722s / OK (skipped=1)` = 原 117 + 红队回归 23 + GTest 159；skip 1 是复制目录外部 parity 的环境跳过。最终独立探针 `final-checks.json` SHA `f51712e6…30362`：57/57=52 OK+5 RESOLVED；`r4-extra-checks.json` SHA `a3dde340…100b403`：3/3 OK。
- 最终 demo 模型 `524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39`（generatedAt `2026-12-17T04:53:14Z`），CSV `a57a408b…e668`，dox `24d237e7…073f`，HTML `fc014a5e…069c`；重建与交付逐字节一致（`demo:true` 合成，不是项目结果）。旧 R1 demo `2edd708a…` 留历史。
- 环境仅 macOS 26.3 arm64、Python 3.14.6 开发 / 红队观察；其他 OS / Python、真实 DOORS / Doxygen、性能未验证。模型 codeContents 含全部扫描源码（普通 build 亦然），属敏感受控资产。

## 3. 资格活动完成情况（最终回填；正式资格仍未完成，不代签）

> 具体 DO-330 目标编号 / TQL 裁剪 / 独立性类别 / 数据控制类别由有资质人员依现行标准与项目 TQP 填写，本表仅主题。状态区分开发 / 红队已完成证据与正式资格未完成，不允许把前者填入“资格全部完成”。

| 活动主题 | 状态（最终 R4 后） | 证据 / 未完成或残余 |
|---|---|---|
| 用途 / 准则 / TQL 正式确定 | **未完成** | 00 仍草案，无 PSAC 更新 / 审查方书面答复 |
| TQP 批准 | **未完成** | 01 DRAFT+TEMPLATE 未签；不因红队通过生效 |
| TOR / 运行环境 / 使用限制批准 | **未完成** | 06 DRAFT 素材；无批准 TOR、真实站点确认；GTest 范围 TBD |
| 工具需求开发 / TOR 追溯 / 独立需求评审 | **未完成正式评审** | 02 / 08 最终回填 44 条 DRAFT，无正式 TOR 映射 / 批准；开发者起草，自检非评审 |
| 工具设计 / 编码 / 集成资格证据 | **部分候选 / 正式不足** | 最终纯 stdlib 实现、R4 修复 diff、59 文件哈希与回归存在；受控设计 / 编码标准 / 集成批准 / QA 审计未完成 |
| 工具验证（开发 / 独立红队定向） | **核心范围独立红队通过（限定）** | R4 最终：RT-01..08 全 Closed，57/57 + extra 3/3，无开放 Blocker/High/Medium/Low；开发 / 红队候选证据，**非正式资格独立验证全部目标** |
| 工具验证（正式资格 / 覆盖 / 性能 / 目标平台 / 现场） | **未完成** | 无正式 TQP 验证报告 / 需求 & 结构覆盖 / 性能基线 / 目标 OS / 真实 DOORS / Doxygen；PARTIAL 5 / NOT_VERIFIED 7 / NOT_IMPLEMENTED 4；GTest 域未红队级独立审查 |
| 配置管理 / TCI / 变更批准 | **未完成正式批准** | 最终 R4 清单与哈希有，正式 CM 基线 / 发布 / 恢复 / 环境 CI 未签；旧 R1→R4 历史保留 |
| QA 独立监督 / 不符合项 / 偏差 | **未完成** | 无正式 QA 审计、偏差批准、独立资格验证签字；开发缺陷关闭记录为红队事实，非 QA 资格批准 |
| 问题报告 / 缺陷关闭 | **R4 关闭开发候选原问题，残余跟踪中** | RT-01..08 全 Closed（R1/R2/R3/R4 轨迹见 10）；生产目标 NOT_IMPLEMENTED / PARTIAL 与残余边界不销项为资格通过 |
| 工具运行确认 / 现场安装 / 训练 | **未完成** | 仅 macOS 合成 / 本地探针；真实 DOORS 8.3/9.2、DXL、目标 OS、真实 Doxygen、现场 Pilot、回退、培训未验 |
| 审定联络 / 提交 / 审查方反馈 | **未开始 / TBD** | 无提交清单 / 官方反馈 / 批准 |
| TAS 正式总结 / 签批 | **未完成 / 未签** | 本文件 DRAFT；无授权签名，结论保持正式资格未完成 |

## 4. 需求验证结果统计、历史问题关闭与偏差

**正式资格结果统计**：`已通过适用 TQP 强制目标 / 适用目标总数 = [TBD：正式验证未执行，不能计算资格通过率]`；无资格批准。**不填虚假 100% 或“全部需求通过”。**

**草案工作台账（来自 08，当前 44 条；仅开发证据 / 工作台账，非资格通过率）**：

| CurrentStatus | 条数 | 含义 |
|---|---:|---|
| `DEV_CANDIDATE_PASS` | 21 | 开发自测 / 红队有限候选，无正式资格批准含义 |
| `DEV_VERIFIED_REDTEAM_CLOSED` | 7 | `TW-FUN-002/003/005`、`TW-SAF-004/006/007/011`：原开放缺陷经修复后由独立红队 R4 最终直接复测关闭；**仍是开发候选证据，非正式资格批准** |
| `PARTIAL_DEV_ONLY` | 5 | 已知缺陷可关闭但总体需求有限制：`TW-FUN-016`、`TW-SAF-005/009/010`、`TW-ENV-005` |
| `NOT_VERIFIED` | 7 | `TW-PERF-001/002`、`TW-ENV-003/004/006`、`TW-SEC-002`、`TW-FUN-018`（GTest） |
| `NOT_IMPLEMENTED` | 4 | `TW-SAF-001` fail-closed、`TW-SAF-002` build 重复阻断、`TW-ENV-002` 完整配置指纹、`TW-SEC-001` 数据最小化 |
| `FAIL_OPEN` | **0** | 最终 R4 无开放必然失败项；不等于资格全满足 |

### 4.1 原开放缺陷最终处置（历史不删除）

最终 R4 报告核心范围无开放 Blocker / High / Medium / Low FINDING；原 R1 HIGH、MEDIUM、LOW 与 R3 新发现 LOW RT-08 的关闭轨迹保留：

| 问题 / 历史编号 | R1–R3 历史 | R4 最终状态 / 直接证据 |
|---|---|---|
| RT-01 HIGH 非声明语句误锚成符号 / linked，缺口变 covered | R1 复现不通过；R2 首闭；R3 保持；原 117 OK 未覆盖 | **Closed**：R4 六 exploit 仅 UNATTACHED warning 无位置，扩展 51/51 语句拒绝、9/9 合法声明仍 linked、7 歧义指针拒绝、显式局部 4 linked；TW-FUN-003/005/（002 相关）升级关闭 |
| RT-02 MEDIUM CSV 公式注入 | R1/R2 复现；R3 关闭 | **Closed**：展示层可逆 guard，1501 串往返、hostile trace 风险 0、JSON 原值不变、`--include-tests` 追加列安全；TW-SAF-007 关闭 |
| RT-03 MEDIUM verify NaN/Infinity | R1/R2 复现；R3 关闭 | **Closed**：严格 JSON 有限数，8 类坏 token ×3 CLI rc2 单行无 traceback / OK/Wrote，旧输出哨兵不变；TW-SAF-004 关闭 |
| RT-04 LOW 超长整数未捕获 traceback | R1/R2 复现；R3 关闭 | **Closed**：4301/5000 位模型 / config rc2 干净无 traceback；TW-SAF-004 关闭；SAF-005/009 仅部分范围降为 PARTIAL，不整体夸为通过 |
| RT-05 LOW 尾部 NUL / 控制比例只查前 8192 | R1 观察；R3 关闭 | **Closed**：全文件检测，晚 NUL / 高控制比例 / NUL CSV/MD 跳过，合法长 padding 仍 linked；TW-SAF-006 关闭 |
| RT-06 LOW 文件 symlink 越界读 / 全文本入模型 | R1 观察；R3 关闭 | **Closed**：全部 symlink 跳过，仅真实普通 real.c 进 codeContents；TW-SAF-006 关闭 |
| RT-07 LOW CSV NUL 进 ID / Title | R1 观察；R3 关闭 | **Closed**：NUL 注入需求文件整文件跳过不导入；TW-SAF-006 关闭 |
| RT-08 LOW 无写端 FIFO 令 build 阻塞（R3 新） | R3 当时唯一开放 FINDING，仅条件通过；R4 定向热修 | **Closed**：R4 final FIFO 探针 RESOLVED rc0 0.07s；extra 3/3 OK，同 workspace normal real.c+FIFO+socket 0.073s rc0，仅 real.c 模型，恰 2 FILE_READ_ERROR；新增 TW-SAF-011 关闭 |

> 原始失败 / 中间阶段日志与最小复现不删：见 `verification/redteam/baseline-results`、`retest-p0`、`retest-final`、`retest-r4` 与 [10 关闭史](10-r4-final-verification-closure.md)。**红队关闭不是正式资格签批；未在正式 TQP 下列为已批准证据。**

### 4.2 偏差 / 残余限制 / 未验证范围

- **偏差 / 豁免台账**：`[项目填 07 可追溯 ID；当前仅草案占位，无批准偏差；不把残余限制写成已批准偏差。]`
- **不作正式资格信用**：`DEV_VERIFIED_REDTEAM_CLOSED` 只是开发候选证据；正式资格须 TQP / TOR / 独立验证 / QA / 签批；不授予 TQL，不称鉴定工具。
- **用途红线**：只读线索；`@satisfies` / `@verifies` 人工声明，passed 仅某次执行事实；coverage 83.3% 合成演示不是验证覆盖率；不得以工具输出作验证完成 / 豁免复核 / 审定依赖证据除非正式资格或审查方接受相应依据。
- **残余技术边界（R4 报告 §6）**：未穷尽 fuzz / 形式化，复杂 C++（宏生成 / 条件编译 / 特化 / lambda / 重载 / 用户字面量 / 位域 / 复杂属性等）仍可能误 / 漏锚；未真实 Excel/LibreOffice，非 ASCII 空白 / 零宽字符等未实测；未真实重跑 DOORS/DXL、Doxygen 原生、Windows/Linux、其他 Python、真实项目大仓库、性能内存长稳；FIFO/socket 只 macOS 3.14.6 本地；无 CSP 是纵深建议非缺陷；仅对最终 R4 冻结字节有效。
- **数据与生产目标**：模型 codeContents 默认含完整源码与需求文本，无最小化开关；普通 build 同样；属敏感受控资产需 ACL / 脱敏 / 不公开传播。TW-SEC-001 最小化、TW-ENV-002 完整指纹、TW-SAF-002 重复阻断、TW-SAF-001 fail-closed 均 NOT_IMPLEMENTED，不计满足。
- **GTest**：最终产品新增可选 GTest 域 159 dev tests；R4 仅辅助运行 + `--include-tests` CSV / 模型回归，未独立审领域正确性；TW-FUN-018 Not Verified；旧 research 28 tests 不等于产品 159。

## 5. 结论声明（未签占位）

**建议当前正式结论（草案，不冒签）**：

> 截至 2026-12-17，最终 R4 冻结快照（`04:53:24Z`，清单 SHA `500bcbf7…d85d6`）在独立 evidence-redteam 核心验收范围内结论通过：RT-01..08 全部 Closed，无开放 Blocker/High/Medium/Low FINDING；最终 299 自带测试 OK（117+23+159）、57/57 独立探针（52 OK+5 RESOLVED）与 R4 强化 3/3 OK、demo 四产物逐字节重建一致。该结果仅属开发候选缺陷验证证据，不是正式工具资格鉴定、TQL 或适航结论。正式 TQP / TOR 未批准、独立资格验证 / 覆盖 / 目标环境 / 性能 / 真实 DOORS/Doxygen / QA / 签批未完成，残余 PARTIAL 5 / NOT_VERIFIED 7 / NOT_IMPLEMENTED 4。**本 TAS 保持资格活动未完成 / 未通过正式资格总结，未签批，不授予任何资格信用。**

若未来正式资格所有强制目标满足且偏差获准，授权批准人才能据真实范围 / 证据更新本结论并实签。若仅 S1 无信用辅助，在项目评估记录该路线与人工控制，不把本 TAS 签成资格通过。

## 6. 签批与修订记录（全空白 / TBD）

| 角色 | 姓名 / 岗位 | 意见 / 结论 | 签署 | 日期 |
|---|---|---|---|---|
| 工具开发者负责人（事实准确性） | TBD | 未签 | 不代签 | TBD |
| 独立验证 / QA 负责人（项目正式） | TBD | 未签 | 不代签 | TBD |
| 申请人 / 授权批准人 | TBD | 未签 | 不代签 | TBD |
| 审查方 / 局方 / DER（外部意见另存） | TBD | 未提供 | 不冒签 | TBD |

| TAS 版本 | 日期 | 修订摘要 | 状态 |
|---|---|---|---|
| 0.1 DRAFT | 2026-12-17 | 最终 R4 回填：记录核心验收通过、RT-01..08 独立关闭、最终 299 tests / 任务哈希；保留正式资格未完成与残余边界，不伪造 TQL / 签批 | 未批准 |
