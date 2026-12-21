# 公开参考来源与证据边界

| 项目 | 内容 |
|---|---|
| 文档类型 | 参考索引（DRAFT） |
| 工具工作名 | SSY TraceWeave（溯织） |
| 文档状态 | DRAFT — 研究底稿，不是标准摘录 |
| 版本 | 0.1 DRAFT |
| 日期 | 2026-12-17（Asia/Shanghai） |
| 项目 / 批准人 | TBD |
| 效力声明 | 不得作符合性声明；官方 / 权威摘要不替代正式标准正文、项目 PSAC 或局方书面确认。 |

访问日期均为 **2026-12-17**。下列“支持”仅指该公开来源可核对到的内容，不扩展成法律意见或完整标准条款。

## 1. 官方 / 权威公开来源

| 编号 | 来源（真实 URL） | 可核对的内容 | 使用限制 |
|---|---|---|---|
| R1 | FAA, *AC 20-115D — Airborne Software Development Assurance Using EUROCAE ED-12( ) and RTCA DO-178( )*, 2017-07-21：[FAA 官方 PDF](https://www.faa.gov/documentLibrary/media/Advisory_Circular/AC_20-115D.pdf) | §1：可接受但非唯一方法、非强制、不构成规章；认可 ED-12C/DO-178C、ED-215/DO-330。§6.a/b：使用 DO-178C 时应满足适用目标，按需含 DO-330 Annex A 表，并向项目审定办公室提交 §9.0.a 所述工具资格数据。§10：工具资格；传统软件的过渡；§10.c 的 Table 2 是 **DO-178B 旧工具资格类型与 DO-178C 准则 / TQL 的过渡相关性表**，非所有新项目的直接判定表。 | 美国 FAA 咨询通告；不自动等同 EASA 或其他司法辖区；不代替正式 DO-178C / DO-330 正文。 |
| R2 | NASA/CR–2017-219371, Wagner, Cofer, Slind, Tinelli, Mebsout, *Formal Methods Tool Qualification*, 2017-02：[NASA 技术报告 PDF](https://shemesh.larc.nasa.gov/fm/FMinCert/NASA-CR-2017-219371.pdf) | §3.3.1 / Table 2 列 DO-178C 三项 Tool Criterion 的含义；Table 3 转载 DO-178C Table 12-1：Level C × Criterion 1 → TQL-3；× Criterion 2 → TQL-5；× Criterion 3 → TQL-5（其余 A/B/D 行列见原文）。§3.3 说明 TQL 决定资格严格度，工具申请人须识别用途、目标、方法、工具环境与验证证据。 | NASA 资助的第三方研究报告，用于公开交叉核对；非 FAA / RTCA 规范性文本，正式判定仍需标准正文与审查方。 |
| R3 | FAA, *Explicate ’78: Assurance Case Applicability to Digital Systems*, DOT/FAA/TC-17/67, 2018-01：[FAA 官方 PDF](https://www.faa.gov/sites/faa.gov/files/aircraft/air_cert/design_approvals/air_software/TC-17-67.pdf) | Appendix B 引用 DO-178C §12.2 与 DO-330：软件规划确定工具资格需求和适当 TQL；Tool Operational Requirements 按工具运行需求过程定义；工具需求与派生工具需求由工具需求过程产生；TQL-5 论证依赖安装正确、功能输出符合 TOR、在航空软件环境中的确认。 | FAA 技术报告 / 论证示例，非认证批准；不替代 DO-330 正文。 |
| R4 | EASA, *Easy Access Rules for Acceptable Means of Compliance for Airworthiness of Products, Parts and Appliances (AMC-20)*，含 AMC 20-115D：[EASA 官方下载入口](https://www.easa.europa.eu/en/downloads/137941/en) | AMC 20-115D 与 FAA AC 20-115D 技术内容协调；工具资格采用 ED-12C §12.2 与 ED-215/DO-330 配套。 | 欧洲 EASA 可接受符合方法，非强制唯一途径；使用前按现行修订版确认。 |
| R5 | RTCA 产品页：[DO-178C](https://my.rtca.org/productdetails?id=a1B36000001IcmqEAC)、[DO-330](https://my.rtca.org/productdetails?id=a1B36000001IcfkEAC) | 标准身份、日期、用途概览；DO-330 为软件工具资格考虑提供过程与目标。 | 商业标准，正文需合法获取；本材料包未复写受版权保护的目标表。 |
| R6 | FAA, *Order 8110.49A — Software Approval Guidelines*, 2018-03-29（状态 Active）：[FAA Orders & Notices 检索入口](https://www.faa.gov/regulations_policies/orders_notices/) | FAA 内部软件审批指南的公开登记；不把其具体工具评估条文当作本材料已核实摘录。 | 需在 FAA 官网检索现行版；本包只作现行官方索引，不引用未核对的条款号。 |

### 术语核对结论

- **Tool qualification（工具资格）** 是用于建立工具在预期用途下可被信任的受控活动，包含目标、活动与生命周期数据；不是“工具认证”，也不证明目标软件符合 DO-178C。DO-330 / ED-215 给出工具资格的可接受方法，DO-178C / ED-12C §12.2 及 Table 12-1 给出需求与 TQL 判定（R1、R2、R3、R5）。
- **Tool assessment（工具评估 / 评估性判断）** 在工程中常指先判断预期用途是否落入准则、是否需要资格的活动；它不是本材料包从公开来源确认的 DO-330 正式数据项名。正式活动中建议区分“用途评估记录”和已批准的“工具资格计划（TQP）”，不要让“评估”被误读成“已鉴定”。
- **Tool Operational Requirements（TOR，工具运行需求）**：工具使用者 / 申请人对工具在实际环境应做什么、有何限制的高层运行需求；**工具需求**由工具开发过程细化，满足并追溯到 TOR。`02` 文档中的 `TW-*` 是 TraceWeave 工具需求 / 规格草稿，不是已批准的 TOR。不要把 `TQR` 当成规范缩写；若项目使用 `TQR` 请自行定义并避免同词多义。
- **Tool Qualification Plan（TQP，工具资格计划）**、**Tool Configuration Index（TCI，工具配置索引）**、**Tool Accomplishment Summary（TAS，工具完成总结）**：公开行业资料使用这些名称（如 DoD / FAA AMACC 指南条目、Eclipse 开放文档）；其具体数据项状态、合并、控制类别、裁剪与适用 TQL 须按正式 DO-330 与项目 TQP 确认。**未核实 “Tool Qualification Summary” 是 DO-330 正式数据项，本材料包不以此命名任何批准记录。**
- **独立性**：软件级别本身不直接等于工具的 TQL；工具资格中开发者（工具供应方）和使用者 / 申请人的活动、质量保证独立性等须按已确定 TQL 与审查方约定执行。公开来源不足以给出逐目标独立性映射，本包目标表只列主题与 Notes，不编造 objective 编号或计数。

## 2. 其他公开技术资料（非规范依据）

| 来源 | 用途 |
|---|---|
| [DoD / FAA AMACC, *Airworthiness Compliance Assessment Guide*, Rev B, 2025-09-03](https://www.avmc.army.mil/Portals/51/Documents/TechData%20PDF/AMACC%20Documents/AMACC_Rev_B_20250903.pdf) | 行业核对 TAS / TCI 名称与数据角色；不是 RTCA 标准正文。 |
| [Eclipse Foundation, *How to Qualify Eclipse-based Tools*](https://wiki.eclipse.org/images/c/cb/HowToQualifyEclipseBasedTools.pdf) | 公开行业示例，仅帮助理解计划、开发与验证数据可能如何组织；不用于推导本项目适用目标。 |
| [RTCA FAS Topic Paper FTP1018 — DO-330/ED-215 §11.5 Dissimilar Tools](https://www.rtca.org/wp-content/uploads/2020/12/FTP1018_7.pdf) | 仅说明替代资格方法的行业讨论背景；本包不采用 dissimilar tools 作为减免。 |

## 3. 工作区内部只读证据

| 证据 | 位置 / 摘要 |
|---|---|
| 最终 R4 自带测试 | `engine/tests/`、`verification/redteam/retest-r4/logs/01-unittest.txt`（Ran 299 tests in 0.722s OK，skipped=1；原117+红队回归23+GTest159）；最终 59 文件清单 `retest-r4/engine-sha256.txt` SHA `500bcbf7…d85d6` |
| 独立红队最终验证 | `docs/verification/evidence-redteam-report.md`（SHA `30c5fb12…f634d`，R4 最终：核心验收通过、RT-01..08 Closed、无开放 FINDING）；`verification/redteam/retest-r4/**` final_checks 57/57 + extra 3/3；历史 R1 失败→R2→R3→R4 完整保留在 `retest-p0` / `retest-final` / `retest-r4` 与 `logs/`、`baseline-results/`、`snapshot/`，不删除 |
| 引擎 README | 最终 `engine/README.md` SHA `66f6c18a…f177f`（功能、CLI、299 tests、严格 JSON / CSV 保护 / symlink / FIFO 修复和残余边界）；R1 旧 README 声明不一致历史保留在报告；以最终 R4 报告与 TCI 哈希为准 |
| Doxygen 报告 | `doxygen/README.md`、`doxygen/lab-require/`、`doxygen/lab/probes/`：仅 macOS 26.3 arm64 的合成实验；1.18.0 原生 vs 1.9.8 降级不等价 |
| DOORS DXL | `doors/README.md`、`doors/export_llr_csv.dxl`：真实客户端未验证 |
| GTest 域 | 最终产品 `engine/traceweave_engine/gtest/*`、`engine/tests/test_gtest_*` 159 dev tests、`engine/demo/gtest` / `engine/build/gtest-demo`；R4 仅辅助运行 + `--include-tests` 回归，领域正确性未独立红队审查（TW-FUN-018 NOT_VERIFIED）。`research/gtest` 28 tests 是早期研究资产，不等于最终产品 159 tests |

> 本文件所列在线资料为公开网页 / PDF；受标准版权限制，不提供受版权保护标准的全文复制。项目正式提交应引用其合法持有的现行标准版本、PSAC、TQP 与审查方往来记录。
