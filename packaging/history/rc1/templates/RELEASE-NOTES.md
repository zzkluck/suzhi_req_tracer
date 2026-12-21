# RELEASE-NOTES — SSY TraceWeave `{{PACKAGE_NAME}}`

- **版本/渠道**：`{{VERSION}}` · 内部试用候选（intranet-trial-candidate，rc1）
- **交付状态**：**第一版内网试用候选（rc1），可交付用户内网实测**；本归档定稿交付后**冻结、不覆盖**，后续版本另起版本号与文件名（`ssy-traceweave-0.1.0-rc2…`）。
- **定位**：{{LABEL}}。面向内网首次交付试用/评审的**可搬迁快照**，不是正式认证版、不是适航符合性声明、不是 DO-330/DO-178C 交付物、无 TQL。
- **构建快照日期**：{{BUILD_DATE}}（源工作区快照；关键产物哈希见下，清单级哈希见 `MANIFEST.json` / `SHA256SUMS`）
- **适用环境**：纯静态前端（现代浏览器）+ Python 3.10+ 标准库 CLI/测试；CMake 导入实测组合为 macOS arm64 + Python 3.14.6 + CMake 4.3.3 + Ninja 1.13.2。目标内网可能是 Windows/Linux/macOS，跨平台项见「已知限制」。
- **数据**：全部为合成演示数据（ADM 大气数据监控器、合成 GTest/DOOR 样本）。没有真实项目数据、没有用户个人数据。

---

## 0. 版本线：rc1（本包，可交付实测）与 rc2（并行开发，不在本包）

- **`ssy-traceweave-0.1.0-rc1` = 本包 = 第一版内网试用候选**：旗舰构建 `studio/dist/index.html` SHA-256 `257101b1…e87a9e`（15:11，910,160 B）+ 最终 247/247 无头 Chromium QA、247 项证据。**本版的核心用途是让内网实测先跑起来、暴露真实环境问题**（浏览器/系统差异、Safari 打印、VSIX、CLI/CMake、DOORS/Doxygen 侧条件），不是最终产品形态。
- **rc1 的已知规模边界（必须明确）**：旗舰「需求全景」是**四列 24 节点演示原型**——仅以 TOP 4 / HLR 8 / LLR 12 = 24 节点、3 层、25 条层间链接的合成数据验证；**没有**在 5,000–6,000 需求下做全量铺图/导航/性能验证，不应被宣传或验收为可支撑 6k 规模的可观测追溯导航。
- **`ssy-traceweave-0.1.0-rc2` = 并行开发中，不在本包**：将把旗舰换成「**检索优先 + 聚焦局部证据链**」的可扩展 UI（分页/虚拟结果、聚焦上下游、局部图限流，不再默认全局铺图），并用 **6,000 量级合成需求**做压测/验证；rc2 完成后另发归档，**不会修改/覆盖本 rc1 归档**。rc2 的事实以将来其正式说明为准，本包不包含、不声称已交付。
- 本 rc1 快照不包含 `docs/design/scalable-trace-navigation.md` 或 6k 规模验证数据/结果（它们属于 rc2 工作）；本包 `docs/` 的全部内容以 MANIFEST 清单为准。

---

## 1. 组成

包根目录 `ssy-traceweave-{{VERSION}}/` 下：

| 目录/文件 | 来源（白名单复制） | 说明 |
|---|---|---|
| `studio/dist/`、`studio/README.md`、`studio/qa-artifacts/` | `studio/**` 的 final dist、README、25 个 QA 产物 | **旗舰**单文件 Quiet Precision 工作台 + 最终 QA 证据 |
| `web/dist/`、`web/README.md` | `web/**` 构建与 README | 备选浅色基线（30/30） |
| `engine/` | `engine/traceweave_engine`、`tests`、`README.md`、`build/demo`、`build/gtest-demo`、`demo` | 纯 stdlib 证据引擎（R4，299 tests） |
| `hierarchy/` | 源码、tests、README、`build/demo`、`tools/` | 三层需求层级 overlay（78 tests，extended `e1b79708…36f7`） |
| `onboarding/` | 源码、tests、README、`fixtures`、`build/demo`、`build-demo.py`、`tw-onboarding` | 项目接入/DOORS 交接（29 tests；4 个场景快照） |
| `project_import/` | 源码、tests、README、`build/demo`、`tw_project_import.py`、`verification/SUMMARY.md` 与脱敏日志 | CMake File API 导入（26 tests；`build/demo` 真实预计算扫描/证据/交接 JSON）。`verification/file-api-raw/<preset>/README.md` 只是**占位说明**，原始 File API reply 不随包 |
| `examples/` | `examples/cmake-adm`、`examples/multi-level-adm`、`examples/air-data-monitor` | 示例源码/CMakeLists/presets/需求/测试，无构建残留 |
| `doors/` | `doors/**` | DXL 只读参考模板、Python CSV 校验器、fixtures、tests（44）、README（未实机） |
| `doxygen/` | `doxygen/**`（去 `__pycache__`） | Doxygen 1.18 模板/实验与 catalog 工具（12 tests）；**不含 Doxygen 二进制与 .tools 下载缓存** |
| `doors_sync/` | `doors_sync/**`（去 `__pycache__`） | Python 协议/状态机原型（48 tests）、demo、`windows/` PowerShell/任务计划模板（未执行） |
| `bridges/doxygen_xml/` | 源码、tests、models、lab 证据（其余部分）、README | XML→模型桥（源工作区 27 tests；包内 26 通过 + 1 自动 SKIP）；**原生桥验证待适配**。`lab/adm/out/` 与 `lab/adm/warnings.log` 内嵌原机绝对路径，不随包；其余 lab 文本已脱敏 |
| `research/gtest/` | 原型、tests（28）、demo/real output、verification、README | GTest 追溯研究原型；排除 `.sources`（22 MB）与 `.build` |
| `vscode-extension/` | VSIX、`dist/extension.js`、源码、测试、截图、demo-workspace、verification 摘要、README/LICENSE/package*.json | 只读需求查看器扩展；排除 `node_modules`、`.vscode-test`、`dist/test` |
| `docs/` | `design/`、`operations/`、`proposal/00–08`、`qualification/`、`verification/`、`usability/`（报告+全部截图快照）、`screenshots/`（顶层 20 张，去 `tmp/`）、`repository-overview.md`、索引 `README.md` | 设计/研究/试用证据；非交付验收结论 |
| `delivery-report.html`、`delivery-report/README.md`、`delivery-report/preview-print.pdf` | 根 `delivery-report.html`、上述两文件 | 离线交付评审报告（14:27 快照）与 23 页 PDF |
| `DEPLOYMENT-AND-USAGE-GUIDE.html` | 仓库根 `DEPLOYMENT-AND-USAGE-GUIDE.html`（deployment-guide 制作者编写的 rc1 edition，自包含 HTML） | **HTML 版部署与使用指南**：带图、可打印，现场部署+首次试用；与 `INTRANET-TRIAL-GUIDE.md` 互补 |
| `tools/` | `verify_release.py`、`start-studio.sh`、`Start-Studio.cmd`、`Start-Studio.command` | 纯 stdlib 自检与可选本地静态服务脚本（发布方编写） |
| `START-HERE.md`、`README.md`、`RELEASE-NOTES.md`、`INTRANET-TRIAL-GUIDE.md`、`VERIFY.md`、`THIRD-PARTY-NOTICES.md`、`LICENSE`、`MANIFEST.json`、`SHA256SUMS` | 发布方编写/生成（`LICENSE` 取自 `vscode-extension/LICENSE`） | 使用说明、清单、校验与许可 |

**不随包分发（留在源工作区，不复制）**：`node_modules/`、`.vscode-test/`、`__pycache__/`、`*.pyc`、`.build/`、`.sources/`、`.work/`、`.DS_Store`、空目录/符号链接、`verification/redteam/**` 原始红队证据全树（约 21 MB、多份重复 engine 快照）、`project_import/verification/file-api-raw/**` 的原始 File API 回复（含本机绝对路径；包内该路径仅放 3 个占位 README）、`bridges/doxygen_xml/lab/adm/out/**` 与 `lab/adm/warnings.log`（原始 Doxygen XML/警告日志内嵌原机绝对路径）、`docs/screenshots/tmp/`、`vscode-extension/dist/test/`、Doxygen 下载缓存/二进制、任何浏览器 profile/下载/缓存、任何 token/cookie/密钥。原始内部证据不随车；本包只保留脱敏后的摘要/关键证据。

---

## 2. 关键产物（哈希固定）

| 产物（包内相对路径） | SHA-256 | 备注 |
|---|---|---|
| `studio/dist/index.html` | `257101b1c638b0e2f414070e416a02ac872ed8e08c110bb804d98d5a56e87a9e` | 910,160 B；Quiet Precision 旗舰；五项导航（总览/追溯工作台/覆盖与缺口/证据报告/需求全景）+「导入项目」 |
| `studio/dist/trace-model.json` | `524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39` | R4 冻结 base 模型，`demo:true`，`generatedAt 2026-12-17T04:53:14Z`；与 `engine/build/demo/trace-model.json`、`web/dist/trace-model.json` 字节相同 |
| `studio/dist/trace-model.extended.json` | `e1b7970832949830c8f87dab408fb7d2a5510690a3ba8ce9293ac7df8cd736f7` | R4 + hierarchy overlay；与 `hierarchy/build/demo/trace-model.extended.json` 相同 |
| `studio/dist/hierarchy-model.json` | `338bcc5c74516a3c9cbf4336586cbe43187ca4c4a40989684f551f1f66083061` | 旗舰消费的层级 overlay |
| `studio/dist/hierarchy-demo.json` | `327050691751606250a1f6d8aae3d944ccaf9587787f18d349281bf5a0166dce` | 层级演示数据（与 `hierarchy/build/demo/hierarchy-demo.json` 相同） |
| `vscode-extension/dist/ssy-traceweave-shell-0.1.0.vsix` | `720e1a78d78ad722a500ceebdde56109d05916751e447d333912b6304772cee1` | 1,974,928 B，27 entries；扩展版本 0.1.0 |
| `vscode-extension/dist/extension.js` | `36fe70331cfc6c9edd937e32ccbb7191517a55a07ce2e7f6a1ce83513fba56a4` | 与 VSIX 内 `extension/dist/extension.js` 相同 |
| `delivery-report.html` | `614a6b0be794cb8e08a1c4eb0dba31ab3b23bb0cf6021bd6b5b73735bfe9e0b9` | 1,052,783 B；14:27 交付评审报告快照（口径见 §4） |
| `web/dist/index.html` | `7d7d382b39df25ab8fa2ca585e5094418a9d1c0f4dfeda76e6a98b3dad69f557` | 备选浅色基线（30/30） |
| `engine/build/demo/trace-model.json` | `524f4012…716e39`（同上） | 引擎最终 demo 模型；`engine verify` 退出 0 |

最终模型统计：`requirements=12, covered=10, gaps=2 (SSY-LLR-008/009), coveragePct=83.3, validLocations=14, orphanReferences=1 (SSY-LLR-099 @ adm_fault_count_clear), totalAnnotations=15, issues=1`。扩展层级：`levels=3, requirements=24, links=25`（schema `traceweave.hierarchy/v1`）。以上哈希也固定在 `tools/verify_release.py` 的 `PINNED_KEY_ARTIFACTS` 中，任何缺失/改动都会被自检报错。

---

## 3. 已验证事实与证据（以快照时的源报告为准）

| 项目 | 结果 | 证据（包内） |
|---|---|---|
| **Studio 最终真实浏览器 QA** | **247 / 247 通过**，failed 0，consoleErrors 0；旧核心 A–I 121/121 保留 + 新增 J–N 126/126（项目导入 J 33、缺陷回归 K 15、需求全景 L 47、响应式 M 15、CSV+打印+哈希 N 16） | `studio/qa-artifacts/qa-report.json`、`qa-summary.json`、`studio/README.md` §3 |
| **真实 Safari 修复版定向复测**（独立用户报告 §6，15:16–15:53 CST，对象即本包 `257101…` 构建） | **U-01 CSV Fixed**（真实下载 5,981 B、17 行全部 20 字段）、**U-03 本地处置 Fixed**（跨视图+刷新保留，当前标签 sessionStorage）、**U-04 路由/刷新/后退前进 Fixed**、U-05 Fixed、U-06 Fixed、U-07 Fixed、U-09 Fixed；**U-02 Safari 打印 Partially Fixed**（竖排/错乱消除、单列全宽可读；3 页分布不均：第1页约上1/3后大片留白、第2页过密、第3页仅一行页脚；仅打印预览，未实际打印/另存 PDF）；U-08 Partially Fixed（遮挡已修、长标题仍省略）。仍开放：U-10 正文 SSY 编号未变链接、U-12 时效/绿色 Approved、U-13/U-14/U-16/U-17 等；U-11/U-15 未复测；新残留 U-19（新全景页内点另一节点后选中/右栏更新但地址 hash 仍留旧节点，P2 改进）、U-20（新开标签不共享本地草稿且无提示，P3）。**定向复测，不是全量回归** | `docs/usability/user-trial-report.md` §6「修复版定向复测」、`docs/usability/screenshots/fixed-*`（`docs/usability/screenshots` 快照共 86 件：65 webp / 7 PNG / 14 txt） |
| 引擎测试 | **299** 项通过（原 v1 117 + 红队回归 23 + GTest 域 159，GTest 159 为可选域） | `engine/README.md`、包内 `engine/tests/**`（可复跑） |
| 层级 overlay | 78 项通过；extended 以 base 等价、`e1b79708…36f7` | `hierarchy/README.md`、`hierarchy/tests/**` |
| 项目接入 / onboarding | 29 项通过；`onboarding/build/demo` 四场景 | `onboarding/README.md`、`onboarding/build/demo/**` |
| DOORS 参考工具 | 44 项通过（CSV 转义/负例/链接契约/静态模板断言；**非 DXL 编译或真实 DOORS 运行**） | `doors/README.md`、`doors/tests/**` |
| DOORS 快照同步原型 | 48 项通过（合成数据协议/状态机） | `doors_sync/README.md`、`doors_sync/build/demo/**` |
| Doxygen catalog 工具 | 12 项通过 | `doxygen/README.md`、`doxygen/tools/**` |
| CMake 项目导入 | 26 项通过（真实 CMake File API + 真实 engine 子进程；macOS + CMake 4.3.3 + Ninja 1.13.2）；三预设 demo `adm-core` / `adm-ext-diag` / `adm-with-tests` | `project_import/verification/SUMMARY.md`、`project_import/build/demo/**` |
| Doxygen XML 桥 | 桥自身 27 项在源工作区通过；包内迁址后 26 项通过 + 1 项真实 ADM 实验回归自动 SKIP（其 `lab/adm/out` 内嵌原机绝对路径，不随包；见 §4.C）；真实 Doxygen 1.18 实验输出（脱敏）与模型在 `lab/`、`models/`；对桥模型 `engine verify` 仍 rc1（待适配） | `bridges/doxygen_xml/README.md` |
| GTest 研究原型 | 28 项通过；真实 GTest XML 输出样本 | `research/gtest/README.md`、`research/gtest/verification/**` |
| VS Code 扩展 | 单元 **24/24**、真实扩展宿主集成 **18/18**（VS Code 1.151.0 arm64 macOS）、`tsc` 0 错、VSIX 实际安装成功 | `vscode-extension/verification/SUMMARY.md`、`unit-tests.log`、`integration-vscode.log`、`vsix-sha256.txt` |
| 网页备选基线 | 30/30（`web/qa-report.txt`） | `web/README.md` |
| 离线交付评审报告自身 QA | 38/38（其 README 所载） | `delivery-report/README.md`（14:27 快照） |
| 对最终 demo 模型的 `engine verify` | 退出 0，输出 `OK: ...` | `tools/verify_release.py` 冒烟自动重跑；`engine/build/demo/trace-model.json` |

**包级自检（从干净临时目录解压最终 zip 后实际执行，macOS arm64 + Python 3.14.6 + CMake 4.3.3 + Ninja 1.13.2）**：

- `python3 tools/verify_release.py --run-tests` → `RESULT: PASS`：MANIFEST 逐文件、SHA256SUMS、9 个 pin 产物、内容事实、`engine verify` 冒烟全部通过；**9 / 9 测试套件退出 OK、590 项通过 + 1 项自动 SKIP、0 失败**（engine 299、hierarchy 78、onboarding 29、doors 44、doors_sync 48、doxygen 12、project_import 26、bridges_doxygen_xml 26 通过 + 1 SKIP、research_gtest 28）。SKIP 的是 `bridges/doxygen_xml` 的 1 项真实 ADM 实验回归：其原始 XML 内嵌原机绝对路径不随包，测试自身 `skipTest` 跳过，`verify_release.py` 的 `passedTests` 不把它算作通过（`complete(no skips)=False` 属预期）；源工作区该套件 27/27。其余套件 0 跳过。
- 旗舰浏览器冒烟（无头 Chromium，`file://…/studio/dist/index.html`，1280×800）：从解压副本加载，五主导航、需求全景、项目导入面板可打开，统计数字正确，console error / pageerror / 失败请求均为 0。真实设备上的浏览器差异仍需现场试用确认（见 §4）。
- 本次实测的原始记录（命令、耗时、输出摘要、环境）在发布目录 `release/SELFCHECK.md` 与 `release/LATEST.json`；你可以用同一命令复核。

---

## 4. 已知限制、未实机清单与口径提醒

**A. 必须现场确认 / 尚未实机**

0. **rc1「需求全景」规模局限（先告知现场）**：当前四列树状全景原型只验证 24 节点（TOP4/HLR8/LLR12、3 层、25 链接、1 处层间缺口），用于表达与小数据交互验证；**不支撑 5,000–6,000 需求的全量铺图/导航**。不要据此评价大规模可扩展性，也不要灌入真实 5k–6k 数据压测 rc1。面向该规模的「检索优先 + 聚焦局部证据链」界面正在 rc2 中设计/验证，**尚未并入本包**（见 §0）。
1. **真实 IBM Rational DOORS 8.3/9.2 未接入、未实测**。`doors/*.dxl` 仅为只读参考模板（未经真实 DOORS 编译/执行），`doors/validate_*csv.py` 只有合成 CSV 测试。`doors_sync/windows/ExportAgent.ps1`、`task-schedule.template.xml` 等**未在 Windows 执行**。现场若要走 DOORS 数据，只能由具备权限的 Windows 机器以低权限账号对**副本**手工执行只读 DXL 导出，再按 `INTRANET-TRIAL-GUIDE.md` §8 的流程收集结果；失败/差异属预期待验证项，不是产品承诺。
2. **Doxygen**：包内**不包含 Doxygen 可执行文件**，`doxygen/lab*` 的结果来自研究环境（Doxygen 1.18.0）。现场需自备官方 Doxygen 1.18.x 按 `doxygen/README.md` 自行验证；`bridges/doxygen_xml` 的原生桥验证**待适配**（engine verify 对桥模型 rc1），**不应当作生产追溯链路**。
3. **Safari 打印：真实 Safari 定向复测已完成，判定 Partially Fixed；分页仍待优化、未做实际打印/另存 PDF**。自动 QA 证明无头 Chromium 的 A4 PDF 2 页、12 个来源文件名与完整 DOORS SHA-256 可抽取、A4 宽度下 WebKit-safe 布局无溢出（`studio/qa-artifacts/evidence-report-A4.pdf`、`report-print-webkit-safe.png`）。独立用户随后在真实 Safari 对修复版本包（sha `257101…`）做了**定向**复测并写入 `docs/usability/user-trial-report.md` §6（2026-12-17 15:16–15:53 CST；报告现约 105 KB；§1–§5 旧构建 14:15–14:43 的观察保留不改）：**U-02 原"右栏竖排/跨页错乱"已消除、来源与校验为全宽单列表可读；但 Safari 默认 A4 竖版仍是 3 页且分布不均**——第 1 页内容只占上部约 1/3 后大片留白，第 2 页挤完全部矩阵与来源（较密/字显小），第 3 页只有一行页脚其余全空。复测**只打开系统打印预览后取消，未实际打印纸张、未另存 PDF**；分页属于低严重度待优化残留，不阻断内容读取。同时 §6 确认 U-01 CSV（真实下载 5,981 B、17 行全部 20 字段）、U-03、U-04、U-05、U-06、U-07、U-09 等 Fixed；U-08 Partially Fixed（遮挡已修、长标题仍省略）；**仍开放** U-10（正文内 SSY 编号不可点）、U-12（时效/绿色 Approved 提示）、U-13/U-14/U-16/U-17 等；U-11/U-15 未复测；新残留 U-19（新全景内切换节点后地址 hash 仍为旧节点，P2 改进）、U-20（新开标签不共享草稿且无提示，P3）。这是**定向复测**（U-01～U-09 重点），不是全量回归；它不改变"自动化 QA 只覆盖无头 Chromium"的事实，现场仍应用真实浏览器/实际打印或另存 PDF 复核并记录。
4. **浏览器/平台矩阵有限**。自动化真实浏览器 QA 是无头 Chromium（桌面 1600/1440/1280 与 390 模拟；另有 `file://` 深链/reduced-motion 场景）。Firefox、Safari 全量自动化、移动真机、Windows/Linux/macOS 桌面其他浏览器、高对比/读屏全流程未测；Safari 仅有上述独立用户**定向**复测（§3 行、报告 §6），不是全量回归。所有单元测试只在 macOS arm64 + Python 3.14.6 上执行；Windows/Linux 未运行（`tools/Start-Studio.cmd`、`tools/start-studio.sh` 未在对应系统实跑，Python 代码按跨平台 stdlib 写法，`verify_release.py` 路径全用 pathlib）。
5. **CMake 版本敏感**：`project_import` 26 项测试需本机已有 CMake + Ninja（实测 CMake 4.3.3 / Ninja 1.13.2 / AppleClang）；其它版本、Windows/Linux 生成器未验证，缺工具时自检会明确 SKIP 而不是通过。**旗舰 UI 的项目导入只消费预计算快照，不执行真实 CMake、不运行任何示例代码。** 真实 `traceweave_import` CLI 会执行 `cmake` configure（会执行项目 CMake 脚本），只应在隔离副本/专用无凭证环境对合成示例运行。
6. **VS Code 扩展**：只读查看，不在 Marketplace 发布/签名，无遥测；等待真实鼠标点击 webview 的全自动验证未做（真实扩展宿主中验证了命令/Provider/面板 HTML 等）。其他 VS Code 版本/平台未测。
7. **许可与资格**：仓库根无独立 LICENSE，本包根 `LICENSE` 取自 `vscode-extension/LICENSE`（MIT）。`docs/qualification/**` 全为 DRAFT/TEMPLATE，不是资格通过；研究原型不是产品功能。第三方许可全文未随源交付物逐份提供（见 `THIRD-PARTY-NOTICES.md`）。

**B. 快照口径（避免把旧数字当现状）**

- `delivery-report.html`（及其 PDF）构建于 **14:27**：文中 Studio 写 **121/121**、未覆盖之后的 CMake 项目导入与 DOORS 同步；它保留为交付评审过程证据，**不是最终数字**。最终数字以 `studio/qa-artifacts/`（15:16 生成，247/247）与 `studio/README.md`（15:14 重写）为准。
- `docs/repository-overview.md` 已同步为发布时（约 16:10 版）仓库根 `README.md` 的 rc1 口径概览（含 rc1/rc2 边界、247 QA、最新 user-trial 摘要）；其中直接引用本归档自身字节数 / SHA-256 / builtAtUtc 的句子在包内副本替换为“见发布目录 `release/LATEST.json`”（归档无法内嵌自身最终哈希），其余内容保留源文。入口仍以包根 `START-HERE.md`/`README.md` 为准。
- `docs/usability/**` 为独立用户试用完整记录与证据快照：`user-trial-report.md` **§1–§5** 是旧构建首次观察（14:15–14:43，保留不改，其中旧缺陷不代表现状），**§6「修复版定向复测（2026-12-17 15:16–15:53 CST）」** 是对本包最终构建 `257101…` 的新节（报告 15:55 更新，约 105 KB）；`docs/usability/screenshots/` 含旧截图与报告 §6 引用的 `fixed-*` 修复版复测证据（快照共 86 件：65 webp / 7 PNG / 14 txt，文本已脱敏原机路径）。复测是定向范围、非全量，且未实际打印/另存 PDF（见上）。`docs/screenshots/` 中 `premium-*` / `web-*` 为最终 QA 重拍图。`docs/` 中的链接有些指向仓库内未随包的研究文件，属预期裁剪。
- 所有运行数字均来自合成 ADM / 合成 lab / 合成 GTest fixtures；不构成任何适航符合性结论或工具鉴定。

**C. 为可搬迁/脱敏做的包内适配（不改源，只影响 release 副本）**

1. `project_import/verification/file-api-raw/<preset>/README.md` 是发布方放的占位说明（原始 raw 回复不随包）。源测试 `TestCommittedDemoArtifacts.test_demo_files_hashes_and_stats` 末尾有一条只检查 `file-api-raw/adm-core` 目录存在的断言；占位目录让这条打包无关的断言在包内仍成立，因此 `project_import` 26 项在解压副本全部通过。占位目录**不含**任何原始回复/敏感内容，真实 demo 产物在 `project_import/build/demo`、`onboarding/build/demo`。
2. `bridges/doxygen_xml/lab/adm/out/**` 与 `lab/adm/warnings.log` 不随包：这些原始 Doxygen XML/警告日志含原机绝对路径，而 `test_adm_real_run_13_valid_and_comma_loss_reconciliation` 会读取原始绝对路径与源工作区 `code_root` 比较，脱敏或迁址都会破坏语义。故直接裁剪这些文件，该 1 项测试按其自带守卫 `skipTest("committed real ADM Doxygen XML is absent")` 自动 SKIP；桥其余 26 项测试在包内通过。**这是包内唯一 1 项自动 SKIP，不计入通过数。** 源工作区该套件 27/27。
3. 其余含原机路径的文本（Doxygen 实验 XML/日志、GTest 证据输出、QA 摘要、README、VS Code 验证日志等，共 `{{SANITIZED_COUNT}}` 个文件）只做路径前缀替换（见 §5），未改动任何测试代码或被测源码；9 套测试在替换后仍全部退出 OK（1 项 SKIP 见上）。

---

## 5. 脱敏、裁剪与排除（打包规则）

- **白名单复制**：`packaging/release_config.json` 的 `copy[]` 明确列出源路径→包内路径；构建脚本 `packaging/build_release.py` 不遍历/不复制白名单以外内容。`MANIFEST.json` 的 `files[].source` 记录每个复制文件在源工作区的相对路径，`origin=release-authored` 为发布方新写文档/脚本。
- **文本脱敏**（仅发布副本，不改源）：
  - 源工作区绝对前缀 → `.`（如 `/Users/…/vscode_ext/studio/...` → `./studio/...`）；
  - 其余本机用户目录 → `~`（如 `~/Library/Caches/ms-playwright/...`、`~/.dsh/...`）。
  - 共 **{{SANITIZED_COUNT}}** 个文本副本被改动（清单在 `MANIFEST.json.sanitization.files`），涉及 README/QA 摘要 JSON/日志/研究记录/Doxygen 实验 XML/GTest 输出等；语义不变，仅替换路径前缀。二进制与关键产物不动。
- **不可变关键产物**：`studio/dist/**` HTML/模型、VSIX、`web/dist/index.html`、`delivery-report.html`、`delivery-report/preview-print.pdf` 的包内 SHA-256 与源文件逐一相等（构建脚本强制断言），已固定进自检。
- **敏感扫描**：构建后扫描包内文本与文件名，禁止本机绝对用户路径、本机用户名、私钥头（PRIVATE KEY 块）、常见云平台令牌前缀、浏览器隐私令牌标记等；0 命中才出包。`file-api-raw` 等原始回复根本不进包。
- **未随包的内部材料**（留在源工作区）：`verification/redteam/**` 全树、`delivery-report/` 的模板/构建脚本/预览 PNG 等源文件、`studio/src` 与 `studio/qa-artifacts` 之外的前端构建源码/节点模块、`web/src` 与 `web/node_modules`、`packaging/**`、`release/**` 之外的工作区杂项。需要原始红队证据时请从源工作区调阅，不随试用包分发。

---

## 6. 许可与第三方

见 `THIRD-PARTY-NOTICES.md`。要点：自研源码/构建与示例为项目贡献者（MIT，见根 `LICENSE`）；旗舰 `studio/dist/index.html` 内联 React 19.3.1 / React DOM 19.3.1（MIT，含 scheduler 传递依赖）；`web/dist` 同理；VSIX 为 esbuild 打包的自研代码（构建期 devDependencies：typescript Apache-2.0、esbuild/vite/rollup 等 MIT、playwright-core Apache-2.0、@vscode/vsce/test-electron MIT）。**`node_modules` 不随包**，许可全文未逐份随源；正式外发前请补齐第三方 NOTICE 文本（源 owner 待办）。

---

## 7. 自检、复核与重建

- 包内自检：`python3 tools/verify_release.py`（快，完整性+冒烟）或 `--run-tests`（全量）。参数/退出码/期望项数/常见问题见 `VERIFY.md`。
- 重建本包（在源工作区）：`python3 packaging/build_release.py` 按白名单重新生成 `release/ssy-traceweave-{{VERSION}}/` 与 zip/tar.gz；源快照哈希守卫不匹配会失败，提示先更新 `release_config.json` 与说明文档。重建后运行 `python3 packaging/run_selfcheck.py`（干净临时目录解压 + 自检 + 浏览器冒烟）生成 `release/SELFCHECK.md`、`release/LATEST.json`。

---

## 8. 待跟进（给源 owner / 主智能体，不阻塞本次内网试用）

0. **rc2（并行）**：新旗舰「检索优先 + 聚焦局部证据链」可扩展 UI、6k（5,000–6,000）合成规模压测/验证、截图与 README/QA 更新后另发 `ssy-traceweave-0.1.0-rc2`；**不得覆盖已交付的 rc1**。设计参考（若已落盘）为 `docs/design/scalable-trace-navigation.md`，不属本 rc1 包。
1. 按 `docs/usability/user-trial-report.md` §6 继续跟进：优化 Safari 打印分页（U-02 Partially Fixed：第1/3页留白、第2页过密；实际打印/另存 PDF 的端到端验收尚未做）、U-10 正文内编号不可点、U-12 时效/绿色 Approved、U-19 全景内地址 hash 未随切换更新等开放项；现场继续补充真实浏览器/实际打印结果。
2. `bridges/doxygen_xml` 原生桥验证适配（当前 engine verify rc1），再决定是否纳入正式链路。
3. 真实 DOORS 8.3/9.2 + DXL + Windows 导出代理的实机验证（当前仅模板/合成测试）。
4. 第三方许可全文（React/ReactDOM 等 MIT 版权声明）在源 `studio/dist`、`web/dist` 中的保留或随包 NOTICE 补齐（本包已提供汇总表，但非完整法律文本）。
5. `delivery-report.html` 如需作为最终交付评审依据，应重新生成到最终 247/项目导入/全景口径；本包已明确标注其为 14:27 历史快照。根 `README.md` 已由 owner 更新为 rc1 口径（约 16:10 版），本包 `docs/repository-overview.md` 同步其发布副本。
