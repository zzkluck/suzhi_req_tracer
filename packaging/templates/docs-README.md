# `docs/` 索引（随 rc2 `{{PACKAGE_NAME}}` 提供）

> 研发/评审过程文档与证据，**不是认证结论**；资格类文档全为 DRAFT/TEMPLATE；研究/实验输出为合成数据。部分文档链接指向源工作区未随包文件（原始全量红队证据、构建缓存等），属预期裁剪。**rc2 当前事实**以包根 `README.md`、`RELEASE-NOTES.md`、`studio/README.md`、`studio/qa-artifacts/`、`scale_lab/README.md` 与 `docs/design/scalable-trace-navigation.md` 为准。

| 目录/文件 | 内容 | 阅读提示 |
|---|---|---|
| `design/scalable-trace-navigation.md` | **rc2 新增（75 KB）**：面向 6,000 需求的「检索优先 + 聚焦证据链」设计、为什么旧全量四列图不可扩展、数据层 SQLite/FTS5 索引、性能预算与本机实测、已实现 vs 建议、路线与残余 | **rc2 重点阅读**；配合 `scale_lab/README.md`；其中性能为合成基准非 SLA |
| `design/ux-research-and-redesign-brief.md` | Quiet Precision / rc1 的 UX 研究与重设计依据 | 设计历史背景 |
| `proposal/00-technical-proposal.md` … `08-automated-doors-snapshot-sync.md` | 00–06、08 提案（技术总案、DOORS/Doxygen 集成、架构、保障、测试追溯、项目导入与 DOORS 交接、自动快照同步设计） | 源正文为 **rc1 交付时定稿**；`00`、`03` 的 rc2 包副本顶部有「rc2 发布副本注」（rc1 归档哈希为历史有效记录）；rc2 聚焦追溯/6k 见 `design/scalable-trace-navigation.md` 与 `scale_lab/README.md`，不是这些提案的替代 |
| `qualification/` | 工具资格策略/需求/验证/记录模板、R4 关闭记录、16:09 更新的「R4 后新增能力与资格边界」（README/03/04/06）、示例与自检脚本 | **全部 DRAFT/TEMPLATE**，不是 DO-330/DO-178C 资格通过、无 TQL；新增 rc2 规模能力不构成资格范围扩展 |
| `verification/evidence-redteam-report.md` | 独立红队证据报告（摘要）；原始全量 `verification/redteam/**` 留源工作区不随包 | 红队结论针对 R4/冻结基线；新增能力另见 qualification 边界 |
| `verification/doxygen-xml-adapter-notes.md` | Doxygen XML 适配器说明与残余 | 桥验证待适配；engine verify 对桥模型仍 rc1 |
| `operations/subagent-delivery-report.md` | 交付过程/运营记录 | 过程材料 |
| `usability/user-trial-report.md` | 独立用户报告（截至本快照为 **rc1**：§1–§5 旧构建 14:15–14:43 首次观察，§6 修复版定向复测 15:16–15:53 CST；含 U-02 Safari 打印 Partially Fixed、U-10/U-12 等开放项、U-19/U-20 新残留；431 行） | **是 rc1 构建 257101… 的结果，不是 rc2**。rc2 真实 Safari 复测部分/尚未形成最终结论（其进行中素材不由本索引收录）；请以包根 `RELEASE-NOTES.md` §4 为准，勿把 rc1 结果当 rc2 已验证 |
| `usability/screenshots/` | rc1 试用证据快照 86 件（65 webp / 7 PNG / 14 txt，含 `fixed-*`）；文本已脱敏 | rc1 历史证据；`fixed-*` 指 rc1 修复版，不是 rc2 |
| `screenshots/` | **rc2 最终截图 15 张 `premium-*`**：新 `premium-focus-{search,evidence,llr,code,gap,code-gap,orphan,scale-6000}.png` 8 张 + 重拍 `premium-{overview,studio,graph,assurance,import-core,import-ext-diag,import-doors-handoff}.png` 7 张；另有 `web-*.png` 7 张、`engine-audit-summary.png` 1 张 | 旧 `premium-lineage-*` 已从源删除、不在包；`tmp/` 未随包；对应 `studio/README.md` 截图索引 |

另见包根：`DEPLOYMENT-AND-USAGE-GUIDE.html`（rc2 图文/可打印部署使用指南）、`README.md`（rc2 包总览）、`RELEASE-NOTES.md`（rc2 版本/验证/限制/脱敏/rc1→rc2 差异）、`VERIFY.md`、`INTRANET-TRIAL-GUIDE.md`；`scale_lab/README.md`（6k 规模实验室）；`studio/README.md`（rc2 UI+QA276）、`engine/README.md`、`hierarchy/README.md`、`onboarding/README.md`、`project_import/README.md`、`doors/README.md`、`doors_sync/README.md`、`doxygen/README.md`、`bridges/doxygen_xml/README.md`、`research/gtest/README.md`、`vscode-extension/README.md`。

> rc1 历史包的完整文档在其归档 `release/ssy-traceweave-0.1.0-rc1.zip` 内（含当时根 README 快照、rc1 指南与截图）；本 rc2 包不复制 rc1 专属文档/旧截图。
