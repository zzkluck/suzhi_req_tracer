# `docs/` 索引（随 {{PACKAGE_NAME}} 提供）

> 这些文档是研发/评审过程证据与设计记录，**不是认证结论**。资格类文档全为 DRAFT/TEMPLATE；研究/实验输出是合成数据。部分文档链接指向源工作区中未随包分发的内部文件（原始红队证据、构建缓存等），属预期裁剪。最终事实口径以 `README.md`、`RELEASE-NOTES.md`、`studio/README.md` 与 `studio/qa-artifacts/` 为准。

| 目录/文件 | 内容 | 阅读提示 |
|---|---|---|
| `proposal/00-technical-proposal.md` … `08-automated-doors-snapshot-sync.md` | 技术提案、DOORS/Doxygen 集成、架构、保障、测试追溯、项目导入与 DOORS 交接、自动快照同步设计 | 00–06、08 共 8 篇（源快照无 07）；设计意图与边界，不代表都已实机/集成 |
| `qualification/` | 工具资格策略、需求、验证计划、记录/清单模板、R4 最终关闭记录、示例与自检脚本、README | **全部 DRAFT/TEMPLATE**；不是 DO-330 资格通过，无 TQL；不代表开发候选即适航批准 |
| `verification/evidence-redteam-report.md` | 独立红队证据报告（摘要） | 原始全量红队证据（`verification/redteam/**`）保留在源工作区、不随包 |
| `verification/doxygen-xml-adapter-notes.md` | Doxygen XML 适配器说明与残余 | 桥验证待适配，engine verify 对桥模型 rc1 |
| `design/ux-research-and-redesign-brief.md` | 旗舰 Quiet Precision 的 UX 研究与重设计依据 | 设计叙事 |
| `operations/subagent-delivery-report.md` | 交付过程/运营记录 | 过程材料 |
| `usability/user-trial-report.md` | 独立用户试用完整报告：§1–§5 旧构建首次观察（**14:15–14:43**，Apple Safari，§保留不改）；**§6 修复版定向复测（15:16–15:53 CST，对象 sha `257101b1…`=本 rc1 旗舰）** | 两份时点不可混读：§6 记录 U-01/U-03/U-04/U-05/U-06/U-07/U-09 等 Fixed、**U-02 Safari 打印 Partially Fixed**（竖排已修，3 页分页不均；仅预览，未实际打印/存 PDF）、U-08 Partially Fixed、U-10/U-12/U-13/U-14/U-16/U-17 仍开放、U-19/U-20 新残留；属定向复测非全量。详见 `RELEASE-NOTES.md` §4 |
| `usability/screenshots/` | 用户试用证据快照：旧构建截图 + **`fixed-*` 修复版复测截图/文本**（报告 §6 所列，快照共 86 件：65 webp / 7 PNG / 14 txt） | 只读观察证据；文件名 `fixed-…` 指修复版。文本已脱敏本机路径 |
| `screenshots/` | 最终应用关键截图 20 张（`premium-*.png`、`web-*.png`；来自最终 QA 重拍；`tmp/` 旧图未随包） | 配合 `studio/README.md` 截图索引阅读 |
| `repository-overview.md` | 发布时同步的仓库根 `README.md` **rc1 交付口径概览**（约 16:10 版：rc1/rc2 边界、247 QA、最新 user-trial 摘要等）；包内副本把归档自身字节数/SHA/builtAt 的引用改为指向发布目录 `release/LATEST.json` | 入口以包根 `START-HERE.md`/`README.md` 为准；`delivery-report.html` 才是 14:27 历史快照 |

另见包根：`DEPLOYMENT-AND-USAGE-GUIDE.html`（带图可打印的 HTML 部署与使用指南）、`README.md`（包总览）、`RELEASE-NOTES.md`（版本/验证/限制/脱敏）、`VERIFY.md`、`INTRANET-TRIAL-GUIDE.md`、`THIRD-PARTY-NOTICES.md`、`delivery-report.html`（14:27 评审报告快照）、`studio/README.md`（旗舰最终 247 QA 与边界）、`engine/README.md`、`hierarchy/README.md`、`onboarding/README.md`、`project_import/README.md`、`doors/README.md`、`doors_sync/README.md`、`doxygen/README.md`、`bridges/doxygen_xml/README.md`、`research/gtest/README.md`、`vscode-extension/README.md`。
