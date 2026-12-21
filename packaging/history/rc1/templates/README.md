# SSY TraceWeave 溯织 · 内网试用候选包 `{{PACKAGE_NAME}}`

**{{LABEL}}** · 构建快照 {{BUILD_DATE}} · 适用场景：隔离/气隙内网的第一次交付试用与评审。

> **版本线与交付状态（rc1 / rc2 并行）**：本包 `ssy-traceweave-0.1.0-rc1` 是**第一版内网试用候选（可交付实测）**，旗舰构建 `257101b1…` + 最终 QA 247/247，定稿后冻结不覆盖（后续版本另起文件名与归档）。`ssy-traceweave-0.1.0-rc2` 正在并行开发，**不在本包内**：rc2 将把旗舰「需求全景」升级为面向 **5,000–6,000 需求** 的「检索优先 + 聚焦局部证据链」界面并用 6k 合成规模验证。**rc1 的「需求全景」是四列 24 节点演示原型，只验证该规模，不应被当作可支撑 5k–6k 全量绘图/导航的方案。**

> 一句话：把「DOORS 需求 → `@satisfies` 标注 → 代码位置」做成可离线核对的双向追溯证据工作台。  
> **边界**：原型/评审交付，不是认证产品，不构成 DOORS 资格、DO-330 工具鉴定或任何适航符合性结论。所有数据均为合成演示数据。**标注覆盖率 ≠ 验证覆盖**。真实 DOORS 8.3/9.2、DXL、Windows 导出代理等**未完成实机验证**；真实 Safari 修复版**定向**复测记录见 `docs/usability/user-trial-report.md` §6（CSV/本地处置/路由等 Fixed，打印版式 Partially Fixed），完整清单见 `RELEASE-NOTES.md`。

## 5 分钟快速开始

| 想做什么 | 怎么做 |
|---|---|
| 校验包完整性 | 包根目录：`python3 tools/verify_release.py`（Windows：`py -3 tools\verify_release.py`）→ `RESULT: PASS`。详见 `VERIFY.md` |
| 打开旗舰界面（最简） | 浏览器直接打开 `studio/dist/index.html`（单文件、离线回退内嵌快照） |
| 打开旗舰界面（HTTP 推荐） | `sh tools/start-studio.sh`（macOS/Linux）或 `tools\Start-Studio.cmd`（Windows），或 `python3 -m http.server 4319 --bind 127.0.0.1 --directory studio/dist`；访问 <http://127.0.0.1:4319/> |
| 安装 VS Code 扩展 | `code --install-extension vscode-extension/dist/ssy-traceweave-shell-0.1.0.vsix`；打开 `vscode-extension/demo-workspace` |
| 跑完整离线自检 | `python3 tools/verify_release.py --run-tests`（缺 CMake/Ninja 时 CMake 导入套件标 SKIP） |
| 看离线交付评审报告 | 双击 `delivery-report.html`；打印版 `delivery-report/preview-print.pdf`（14:27 历史快照，说明见下） |
| 内网实测怎么做 | 打开 `DEPLOYMENT-AND-USAGE-GUIDE.html`（带图图文版）或 `INTRANET-TRIAL-GUIDE.md`（纯文本详细版），按核心路径逐项试，用文末模板记录问题 |

**旗舰首屏应看到**：五个主导航（总览 / 追溯工作台 / 覆盖与缺口 / 证据报告 / 需求全景）+ 右上「导入项目」；统计 12 条 LLR、10 条已锚定、2 条缺口（SSY-LLR-008 / 009）、14 个有效位置、1 条孤立引用（SSY-LLR-099 → `src/adm_health.c:42`）、15 条标注、声明覆盖率 83.3%。

## 包里有什么

| 路径 | 内容 | 快速定位 |
|---|---|---|
| `studio/` | **旗舰** Quiet Precision 离线单文件应用 `dist/index.html`、模型 JSON、`README.md`、`qa-artifacts/`（最终 247 项 QA 报告/摘要、导出 CSV、A4 PDF 等） | 先看 `studio/dist/index.html`；事实与截图索引见 `studio/README.md` |
| `web/` | 备选浅色 Web 功能基线（30/30 QA，可选） | `web/dist/index.html`、`web/README.md` |
| `engine/` | 纯 Python 标准库证据引擎源码、299 项测试、最终 demo 模型/报告（`build/demo`、`build/gtest-demo`、`demo/`） | `engine/README.md` |
| `hierarchy/` | 三层需求层级 overlay 工具（源码、78 项测试、`build/demo/`） | `hierarchy/README.md` |
| `onboarding/` | 项目接入 / DOORS 交接渲染（源码、29 项测试、`build/demo/` 四个场景） | `onboarding/README.md` |
| `project_import/` | CMake File API 项目扫描/证据生成（源码、26 项测试、`build/demo/` 真实预计算产物；**不含** `verification/file-api-raw`） | `project_import/README.md`、`project_import/verification/SUMMARY.md` |
| `examples/` | 三个示例：`cmake-adm`、`multi-level-adm`、`air-data-monitor`（源码/CMakeLists/presets/需求/测试；无构建残留） | 各自 `README.md` |
| `doors/`、`doxygen/`、`doors_sync/` | DOORS DXL 只读参考模板与 CSV 校验器（44 测试，DXL 未实机）；Doxygen 1.18 模板/实验（12 测试，不含 Doxygen 二进制）；DOORS 快照同步 Python 原型（48 测试）+ Windows 模板（未实机） | 各自 `README.md` |
| `bridges/doxygen_xml/` | Doxygen XML → 模型桥（源码、27 测试、模型与实验证据）；**原生桥验证待适配** | `bridges/doxygen_xml/README.md` |
| `research/gtest/` | GTest 追溯研究原型、28 测试、实验输出与验证（不含 `.sources`/`.build` 大缓存） | `research/gtest/README.md` |
| `vscode-extension/` | VSIX `dist/ssy-traceweave-shell-0.1.0.vsix`、源码、测试、截图、`verification/` 摘要、演示工作区（**不含** `node_modules`/`.vscode-test`） | `vscode-extension/README.md`、`vscode-extension/verification/SUMMARY.md` |
| `docs/` | 提案 `proposal/`、资格 DRAFT/TEMPLATE `qualification/`、验证报告 `verification/`、设计 `design/`、运营 `operations/`、可用性 `usability/`（用户试用报告 + 截图快照）、`screenshots/`、仓库根 README 的 rc1 交付口径快照 `repository-overview.md` | 索引见 `docs/README.md` |
| `delivery-report.html` + `delivery-report/` | 离线交付评审报告（1.0 MB 自包含）与打印 PDF | 14:27 历史快照，见下 |
| `DEPLOYMENT-AND-USAGE-GUIDE.html` | **HTML 版部署与使用指南（自包含、带图、可打印）**：现场部署步骤 + 首次试用路径 + 校验/排障/边界说明（rc1 edition） | 双击浏览器打开；打印用浏览器打印该页 |
| `tools/` | `verify_release.py` 自检、`start-studio.sh` / `Start-Studio.cmd` / `Start-Studio.command` 本地静态服务启动脚本 | `VERIFY.md` |
| `MANIFEST.json` / `SHA256SUMS` / `LICENSE` | 逐文件清单（路径/字节/SHA-256/来源/是否脱敏）、sha256sum 兼容校验表、MIT 许可（取自 `vscode-extension/LICENSE`） | 机器可读 |

> 完整文件清单以 `MANIFEST.json` 为准；打包白名单与排除/脱敏规则见 `RELEASE-NOTES.md`。

## 验证状态速查

**已实际运行并通过（详见 `RELEASE-NOTES.md` 与证据文件）**

- **Studio 最终真实浏览器 QA：247 / 247**（`studio/qa-artifacts/qa-report.json`，无头 Chromium，failed 0、consoleErrors 0；旧 121 项保留 + 新 126 项：项目导入 / 缺陷回归 / 需求全景 / 响应式 / CSV+打印+哈希）。
- **纯 Python 本地测试**：engine 299、hierarchy 78、onboarding 29、doors 44、doors_sync 48、doxygen 12、project_import 26（需真实 CMake+Ninja）、bridges/doxygen_xml 27（桥自身）、research/gtest 28 = **591**。其中核心无外部工具 6 套 510 项、含 CMake 导入 536 项、含补充桥/原型 591 项。**包内迁址说明**：`bridges_doxygen_xml` 有 1 项真实 ADM Doxygen 实验回归在源工作区通过；其实验 XML 内嵌原机绝对路径，不随内网包分发，故从解压副本实跑时该项由测试自身自动 SKIP（26 通过 + 1 SKIP）。
- **打包后干净目录解压实测**：`tools/verify_release.py --run-tests` 在从 zip 解压出的副本上重跑上述 9 套：**9/9 套件退出 OK，590 项通过 + 1 项自动 SKIP（bridge 的真实 ADM lab 路径回归，原因见上）、0 失败**；旗舰 `studio/dist/index.html` 以 `file://` 在 Chromium 中实际打开并检查五导航/项目导入/需求全景/无 console 错误（实测记录在发布目录 `release/SELFCHECK.md`；复跑命令、期望与 SKIP 解释见 `VERIFY.md`）。
- VS Code 扩展：单元 24/24 + 真实扩展宿主集成 18/18（VS Code 1.151.0 arm64 macOS）；VSIX SHA-256 `720e1a78…72cee1`。
- `engine verify` 对最终演示模型退出 0；最终模型 SHA-256 `524f4012…716e39`（base）、hierarchy 扩展 `e1b79708…36f7`。

**未验证 / 待复测（不要当成已通过）**

- **rc1「需求全景」的规模边界（重要）**：当前是四列树状原型验证视图，只以 **TOP 4 / HLR 8 / LLR 12 = 24 节点（3 层、25 条链接）** 的合成数据验证；没有做 5,000–6,000 需求规模下的全量铺图/导航/性能验证，也不适合这样使用。跨规模方案（检索优先、分页/虚拟结果、聚焦上下游、局部图限流）由 **rc2** 单独设计、压测并交付；**尚未并入本 rc1 包**。现场请按 24 节点原型体验并记录反馈，勿把 rc1 全景宣传为可支撑 6k 产品能力。
- **Safari 修复版定向复测（真实 Safari；独立报告 §6，2026-12-17 15:16–15:53 CST，对象即本包 257101… 构建）**：`docs/usability/user-trial-report.md` §1–§5 保留旧构建首次观察不改（旧缺陷不代表现状），**§6 为新节**。定向复测结果：U-01 CSV 真实下载 5,981 B / 17 行全部 20 字段（Fixed）、U-03 本地处置跨视图与刷新保留（Fixed，当前标签 sessionStorage）、U-04 hash 路由刷新/后退前进恢复（Fixed）、U-05 Targets 说明一致（Fixed）、U-06 工作台层级上下文（Fixed）、U-07 重复入口（Fixed）、U-09 滚动位置（Fixed）；**U-02 Safari 打印为 Partially Fixed**——右栏竖排/错乱已消除、单列全宽可读，但 3 页分页不均（第 1 页约上 1/3 后大片留白、第 2 页过密、第 3 页仅一行页脚），且**仅系统打印预览、未实际打印/另存 PDF**，分页仍待优化；U-08 Partially Fixed（遮挡已修、长标题仍省略）；仍开放 U-10（正文内 SSY 编号不可点）、U-12（时效/绿色 Approved 提示）、U-13/U-14/U-16/U-17 等次要项；U-11/U-15 未复测；新残留 U-19（全景内切换节点后地址 hash 仍为旧节点，P2 改进）、U-20（新开标签不共享本地草稿且无提示，P3）。详见报告 §6 状态总表，**属定向复测而非全量回归**。
- **真实 IBM Rational DOORS 8.3/9.2、DXL 执行、Windows DOORS 导出代理 / Task Scheduler 模板**：全部未实机。`doors/*.dxl` 只是只读参考模板；`doors_sync/windows/*` 未执行。
- **Doxygen**：Doxygen 1.18 实验证据来自研究环境（部分实验 XML 已脱敏本机路径）；包内**不带 Doxygen 可执行文件**，需现场自备官方版本；XML 桥（`bridges/doxygen_xml`）自身测试在源工作区 27/27，包内迁址后 26 通过 + 1 项自动 SKIP（`lab/adm/out` 含原机绝对路径未随包）；`engine verify` 对桥模型仍 rc1，原生桥验证**待适配**，未集成进产品主路径。
- **跨平台**：所有自动测试只在 macOS arm64 + Python 3.14.6 上跑过；Windows/Linux 的 `.cmd`/`.sh` 启动脚本、PowerShell 模板未在对应系统执行。Firefox、Safari 全量自动化、移动真机未测（Safari 仅有上述独立用户定向复测报告 §6，不是自动化全量）。
- **CMake 导入**：真实测试组合为 CMake 4.3.3 + Ninja 1.13.2（macOS arm64）；其他版本未验证。旗舰 UI 的导入页只消费预计算快照，不执行真实 CMake。
- **历史快照**：`delivery-report.html` 构建于 14:27，内部仍写 Studio QA 121/121 且未覆盖 CMake 导入与 DOORS 同步（保留为过程证据，不是最终口径）。`docs/repository-overview.md` 已同步为发布时（16:10 版）仓库根 README 的 rc1 口径概览；其中引用本归档自身字节数/SHA/生成时间的位置在包内副本改为指向 `release/LATEST.json`（包内不自引用归档哈希）。**最终口径以本包 `README.md`、`RELEASE-NOTES.md`、`studio/README.md` 与 `studio/qa-artifacts/` 为准。**
- `docs/qualification/**` 全为 DRAFT/TEMPLATE；研究原型（`research/gtest`）不是产品功能。

## 许可与再分发提示

- 根 `LICENSE` 取自 `vscode-extension/LICENSE`（MIT，版权 "SSY TraceWeave local prototype contributors"）。仓库根原本没有独立 LICENSE 文件。
- 旗舰 `studio/dist/index.html` 内联了 React / React DOM（MIT）等前端运行时；`THIRD-PARTY-NOTICES.md` 列出了直接运行时/构建依赖、许可证标识与来源链接。第三方完整许可文本未随源交付物逐份保留，正式对外分发前请由源 owner/法务补齐（见该文件"待办"）。
- 本包**不含** `node_modules/`、浏览器测试缓存、`.vscode-test/`、任何用户 profile/cookie/Token、私有密钥或带本机用户名的原始 File API 回复；证据日志中的本机路径已脱敏。

## 出问题时

1. 先看 `RELEASE-NOTES.md`「已知限制」与 `VERIFY.md`「常见问题」。
2. 复现步骤、浏览器/系统/版本与 `python3 tools/verify_release.py --json-out selfcheck.json` 的输出一起回传（模板见 `INTRANET-TRIAL-GUIDE.md` §10）。
