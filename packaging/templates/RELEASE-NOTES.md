# RELEASE-NOTES — SSY TraceWeave `{{PACKAGE_NAME}}`

- **版本/渠道**：`{{VERSION}}` · 内部试用候选（intranet-trial-candidate，**rc2**）
- **交付状态**：**rc2 = 当前内网试用候选（新实测首选）**；自定稿起冻结、不覆盖。它**取代 rc1 作为新试用首选**，但 **rc1（`ssy-traceweave-0.1.0-rc1`）归档原样保留、仍可下载、不删除不覆盖**（rc1 immutable）；rc1 与 rc2 并行版本管理，详见 §0。
- **定位**：{{LABEL}}。面向内网试用/评审的可搬迁快照；不是正式认证版、不是适航符合性声明、不是 DO-330/DO-178C 交付物、无 TQL。所有数据为合成演示/合成基准。
- **构建快照**：{{BUILD_DATE}}（源工作区快照；关键产物哈希 §2、清单级哈希见 `MANIFEST.json` / `SHA256SUMS`）
- **环境基准**：纯静态前端 + Python 3.10+（实测 3.14.6）标准库；CMake 导入实测仅 macOS arm64 + CMake 4.3.3 + Ninja 1.13.2；其他平台见 §4。

---

## 0. 版本线：rc2（本包，当前可交付实测）与 rc1（历史冻结保留）

| 版本 | 状态 | 旗舰构建 | 与本次关系 |
|---|---|---|---|
| **`ssy-traceweave-0.1.0-rc2`（本包）** | 当前内网试用候选，新试用首选；定稿冻结 | `studio/dist/index.html` 1,071,054 B，`bea3892d5ad3aa6b9e337a0427d4c5622c8477796026d6f7a110411e6ed07172`；QA **276/276** | 第五导航 **「聚焦追溯」**（检索优先 + 局部证据链）；6,000 合成需求规模验证；新设计/基准/截图；rc2 guide；本文档 |
| `ssy-traceweave-0.1.0-rc1` | 已交付、历史冻结、仍可用不可变（superseded for new trials only） | `studio/dist/index.html` 910,160 B，`257101b1c638b0e2f414070e416a02ac872ed8e08c110bb804d98d5a56e87a9e`；QA 247/247 | rc1 归档在 `release/ssy-traceweave-0.1.0-rc1.zip`（48,518,411 B，SHA-256 `756347d0aed7a6ca9935b4462f888a99b0b5169fbb979a13878e9e9f617d42e2`）/ `.tar.gz`（48,096,062 B，`3373aa480c830c869e3246eee178ab3a9f9b3fd712dfae3dc39b307b918bb508`）；rc1 guide `ab8685a4…2261bdd`；**完全不改动、不删除、不覆盖**；其包内文档/截图/哈希保持原样 |

**rc1 → rc2 变更（全部在 rc2 中已实现，非“下版计划”）**

1. **旗舰第五导航改为「聚焦追溯」**（旧「需求全景」四列全量树/泳道已退出渲染、文案、CSS 入口与最终截图；`ViewId`/深链内部仍沿用 `lineage` 兼容）。改为 **检索优先 + 聚焦局部证据链**：全局搜索需求编号、中文标题/正文关键词、代码符号、文件名；层级范围 chips + 状态 facets；结果**分页（20 条/页）**，不铺全量行；选中一条后只展开它的身份/状态/正文、直接上下游与精确计数、少量路径示例、关联代码位置与层间缺口/孤立引用说明；点邻居/代码可切换焦点；`#/lineage/<reqId>` 与代码深链随选择同步、刷新/后退前进可恢复；不渲染全量节点/连线 DOM。详见 `studio/README.md` §2、`docs/design/scalable-trace-navigation.md`。
2. **QA 由 247 更新为 276/276**：legacy A–I **121/121** 保留；新增/改写 J 33 / K 15 / **L 44（聚焦追溯）** / M 15（响应式）/ **S 32（6,000 规模夹具）** / N 16 = **155/155**；failed 0、consoleErrors 0。`studio/README.md` 已重写。
3. **真实 6,000 合成需求规模验证**（QA 场景 S 32/32）：6,000 需求（600 TOP / 1,800 HLR / 3,600 LLR）、14,559 层间 links、5,208 代码位置（5,184 linked / 24 orphan）、4,249 多父节点、3,240 coveredLLR / 360 gapLLR（覆盖率 90%）、95 层间缺口、134,903 条 TOP→LLR 路径；`scaleMetrics` 见 §3（当前终态 477/15/22/603；指南写首次 run 474/29/31；单机 headless 波动说明）。**大夹具只在 QA 通过 route 注入，不在 `studio/dist`，也不随本包**；dist 仍是 24 条 demo 小模型。小编号的 24 demo 也使用同一聚焦追溯界面。
4. **新增 `docs/design/scalable-trace-navigation.md`**（面向 6,000 需求的可扩展导航设计：诊断/原则/交互/数据层/性能预算与实测/路线/残余）与 **`scale_lab/`**（独立规模实验室 README、精简基准报告 JSON、数据生成器、只读 SQLite/FTS5 索引源码、测试与原型源码/预览图；**不含 12MB 大 fixture 与 12MB SQLite 索引**）。
5. **截图更新**：`docs/screenshots/` 15 张 `premium-*`（新增 `premium-focus-{search,evidence,llr,code,gap,code-gap,orphan,scale-6000}.png` 8 张，重拍 overview/studio/graph/assurance/导入 3 张；旧 `premium-lineage-*` 已删除）；`studio/qa-artifacts/` 也换为 rc2 新产物（`focus-*.png` 等）。
6. HTML 部署与使用指南更新为 **rc2 edition**（`DEPLOYMENT-AND-USAGE-GUIDE.html`，见 §2），根源文件 `deployment-guide/DEPLOYMENT-AND-USAGE-GUIDE-rc2.html`；rc1 根指南与 rc1 包内指南未动。
7. **未变部分**：引擎/模型哈希（base `524f4012…`、extended `e1b79708…`）、hierarchy 78 / onboarding 29 / project_import 26 / doors 44 / doors_sync 48 / doxygen 12 / bridges 27 / research gtest 28 测试及实现、VSIX（`720e1a78…`）、web 基线 30/30、门禁脚本/许可说明均同 rc1。rc1 包中已有的 DOORS/Doxygen/CMake/平台边界继续适用。

---

## 1. 组成

包根 `ssy-traceweave-{{VERSION}}/`（相对 rc1 新增/变化的条目以 **新** 标出）：

| 目录/文件 | 来源 | 说明 |
|---|---|---|
| `studio/dist/`、`studio/README.md`、`studio/qa-artifacts/` | `studio/**` 的 rc2 最终构建、README、QA 产物 | **新**：旗舰单文件 1,071,054 B `bea3892d…e07172`、「聚焦追溯」；QA 276/276 报告/摘要、新 `focus-*.png` 截图、CSV、A4 PDF 等 |
| `scale_lab/` | 选定文件（见下）**新** | `README.md`（28,766 B，重建/运行/基准/残余）；`build/benchmark-report.json`、`fixture-summary.json`、`index-manifest.json`、`ui-probe-report.json`、`legacy-full-dom-report.json`；`scale_data/{__init__,generate}.py`；`scale_index/{__init__,db,server,benchmark,__main__}.py`；`tests/{__init__,test_scale}.py`；`tools/{ui_probe,legacy_full_probe}.cjs`；`prototype/{index.html,app.js,styles.css,legacy-full.html,preview-*.png}`。**不含** `build/trace-model*.json`（12,031,381 / 4,551,143 B）、`build/scale-index.sqlite3`（12,320,768 B）、`build/legacy-full-dom.png`、smoke 图与 `__pycache__` |
| `docs/design/scalable-trace-navigation.md` | **新**（75,045 B） | 6,000 需求可扩展追溯导航设计、实测、预算与残余；配合 `scale_lab/README.md` |
| `docs/screenshots/` | 最终 15 张 `premium-*` + `web-*` 7 张 + `engine-audit-summary.png`（排除 `tmp/`） | **新**：见 §0 第 5 条；旧 lineage 已从源删除 |
| `docs/` 其他 | `design/`（含新设计）、`proposal/00–06,08`、`qualification/`（DRAFT/TEMPLATE，含 16:09 的 R4 后新增能力边界）、`verification/`、`operations/`、`usability/user-trial-report.md`（431 行）与 `screenshots/` 86 件证据、索引 `README.md` | `docs/proposal/00`、`03` 的发布副本顶部加注“rc2 发布副本注：正文为 rc1 交付时定稿，rc2 当前见包根/设计文档”（源正文的 rc1 归档哈希为历史有效值）；其它提案原文未改。**`docs/usability/**` 是 rc1 构建的证据，不是 rc2 结果**（见 §4） |
| `engine/`、`hierarchy/`、`onboarding/`、`project_import/`、`examples/` | 同 rc1 白名单 | 引擎 299/hierarchy 78/onboarding 29/CMake 26 测试；demo 产物；examples 3 个（`cmake-adm`/`multi-level-adm`/`air-data-monitor`） |
| `doors/`、`doxygen/`、`doors_sync/`、`bridges/doxygen_xml/`、`research/gtest/`、`web/` | 同 rc1 | 44/12/48/27/28 测试与证据；web 30/30；再三声明这些边界未因 rc2 改变 |
| `vscode-extension/` | 同 rc1 | VSIX `dist/ssy-traceweave-shell-0.1.0.vsix`、源码/测试/截图/demo-workspace/verification 摘要；无 `node_modules`/`.vscode-test` |
| `delivery-report.html`、`delivery-report/{README.md,preview-print.pdf}` | 同 rc1 | **14:27 历史快照**：仍写 Studio 121/121、未覆盖 rc1 后新增/rc2；非当前口径 |
| `DEPLOYMENT-AND-USAGE-GUIDE.html` | 根源 `deployment-guide/DEPLOYMENT-AND-USAGE-GUIDE-rc2.html`（rc2 最终锁版） | **新**：rc2 图文/可打印指南，1,411,699 B，`f6f8e427…aef32`；自包含 8 WebP；45/45 其自身 Chromium QA；与文本版 `INTRANET-TRIAL-GUIDE.md` 互补 |
| `tools/` | 发布方脚本 | `verify_release.py`、`start-studio.sh`、`Start-Studio.cmd`、`Start-Studio.command` |
| `START-HERE.md`、`README.md`、`RELEASE-NOTES.md`、`INTRANET-TRIAL-GUIDE.md`、`VERIFY.md`、`THIRD-PARTY-NOTICES.md`、`LICENSE`（取自 `vscode-extension/LICENSE`）、`MANIFEST.json`、`SHA256SUMS` | 发布方编写/生成 | 完整文件/哈希/来源/脱敏标记以 `MANIFEST.json` 为准 |

**不随 rc2 包分发**：`node_modules/`、`.vscode-test/`、`__pycache__/`、`*.pyc`、`.build/`、`.sources/`、`.work/`、`.DS_Store`、空目录/符号链接、`verification/redteam/**` 原始全树、`project_import/verification/file-api-raw/**` 原始回复（包内仅 3 个占位说明 README）、`bridges/doxygen_xml/lab/adm/out/**` 与 `lab/adm/warnings.log`、`docs/screenshots/tmp/`、`vscode-extension/dist/test/`、Doxygen 二进制/下载缓存、任何浏览器 profile/下载/缓存、token/cookie/密钥；**以及上面列出的 scale_lab 大 fixture / SQLite 索引 / 部分对照 PNG**。根 `README.md` 因源仍为 rc1 口径（截至快照）不复制进 rc2 包；rc2 当前口径以本包文档为准。

---

## 2. 关键产物（哈希固定）

| 产物（包内相对路径） | SHA-256 | 备注 |
|---|---|---|
| `studio/dist/index.html` | `bea3892d5ad3aa6b9e337a0427d4c5622c8477796026d6f7a110411e6ed07172` | **rc2** 1,071,054 B，旗舰「聚焦追溯」 |
| `studio/dist/trace-model.json` | `524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39` | 116,462 B，R4 base；与 `engine/build/demo/trace-model.json`、`web/dist/trace-model.json` 相同；`demo:true`，生成 `2026-12-17T04:53:14Z` |
| `studio/dist/trace-model.extended.json` | `e1b7970832949830c8f87dab408fb7d2a5510690a3ba8ce9293ac7df8cd736f7` | 177,845 B，R4+hierarchy overlay（与 `hierarchy/build/demo` 相同） |
| `studio/dist/hierarchy-model.json` / `hierarchy-demo.json` | `338bcc5c…3061` / `32705069…6dce` | 同 rc1 |
| `studio/README.md` | `cf8fabaa8485876e881916563d85a9152a20e01c42ec925ad15fc166552cb85d` | rc2 重写并已对齐当前 QA，28,843 B |
| `scale_lab/README.md` | `8041f58472dd719190215b9d1fc3f6ee02b512b1f13ebbc4636f7739dab1a86d` | 28,766 B，rc2 新增 |
| `docs/design/scalable-trace-navigation.md` | `3d86ecac92793b98c1fb0e6bf10d826d46365ea218899a59c03dcd272521e896` | 75,045 B，rc2 新增 |
| `DEPLOYMENT-AND-USAGE-GUIDE.html` | `f6f8e42782a94cafff70b39ecb59ba503aaba674711f36c1c8597d381bcaef32` | 1,411,699 B，rc2 edition，最终锁版 |
| `vscode-extension/dist/ssy-traceweave-shell-0.1.0.vsix` | `720e1a78d78ad722a500ceebdde56109d05916751e447d333912b6304772cee1` | 1,974,928 B，同 rc1 |
| `delivery-report.html` / `web/dist/index.html` | `614a6b0b…e0b9` / `7d7d382b…f557` | 同 rc1；交付报告为 14:27 历史快照 |

`studio/dist` 模型统计保持不变：12 LLR、10 covered、2 gaps（SSY-LLR-008/009）、14 validLocations、1 orphan（SSY-LLR-099 → `src/adm_health.c:42`）、15 annotations、83.3% 声明覆盖率。以上（除文档/指南）关键哈希同样固定在包内 `tools/verify_release.py` 的 `PINNED_KEY_ARTIFACTS`。

---

## 3. 已验证事实与证据（以快照时的源报告为准）

| 项目 | 结果 | 证据（包内） |
|---|---|---|
| **rc2 Studio 最终真实（无头 Chromium）QA** | **276 / 276 通过**，failed 0、consoleErrors 0；legacy A–I **121/121** + J 33 / K 15 / L 44 / M 15 / **S 32** / N 16 = **155/155** | `studio/qa-artifacts/qa-report.json`、`qa-summary.json`、`studio/README.md` |
| QA 生成时间/规模指标 | **当前包内产物与 `studio/README.md` 一致（最新终态）**：`generatedAt 2026-12-17T08:41:30.742Z`（16:41:30 独立复跑，**276/276 不变**），`scaleMetrics = {bootMs:477, searchMs:15, hubSelectMs:22, hubDetailEls:603}`；`qa-report.json` 94,340 B `f353e4b7…d22314`、`qa-summary.json` 3,280 B `c8a66830…2b5758`。`DEPLOYMENT-AND-USAGE-GUIDE.html`（较早锁版）记录的是首次最终 run：`generatedAt 08:35:19.906Z`、`474 / 29 / 31`、同 dist/276/276。**两者均为同一 dist `bea3892d…` 的本机 headless 单次 run，有自然波动；不构成 SLA；当前包内 QA 以实际 JSON 为准** | `studio/qa-artifacts/qa-report.json`、`qa-summary.json`、`studio/README.md` §3/§4 边界 |
| 6k 规模 S 场景 | **32 / 32** 通过：6,000 合成需求（600 TOP/1,800 HLR/3,600 LLR）、14,559 links、5,208 代码位置（5,184 linked/24 orphan）、4,249 多父、3,240 coveredLLR/360 gapLLR（90%）、95 层间缺口、134,903 路径；高扇出 `SSY-HLR-0007` 上游 321/下游 343/关联代码 546/路径 321，下游分页 20/页；**QA 通过 Playwright route 注入大夹具，dist 不带**（dist 仍 24 demo） | `studio/README.md` §2/§3、`studio/qa-artifacts/qa-summary.json`（`scenarioSummary` S、`scaleMetrics`） |
| `scale_lab` 独立规模实验 | 夹具确定性 SHA `61aaf554…d1b108`（12,031,381 B）；SQLite/FTS5 索引构建 ≈0.209 s、DB 12,320,768 B、最差搜索 p95 ≈14.72 ms；独立原型 UI probe **36/36**、console/page error 0；聚焦原型落地 DOM **383** vs 旧式全量压力页 **38,577**。以上为本机合成基准，不是真实项目/SLA/认证；**大 fixture 与 SQLite 索引不随包**，可现场生成复现（`VERIFY.md` §7） | `scale_lab/README.md`、`docs/design/scalable-trace-navigation.md` §5、`scale_lab/build/benchmark-report.json`、`ui-probe-report.json`、`legacy-full-dom-report.json`、`fixture-summary.json` |
| 引擎测试 | **299** 项（v1 117 + 红队回归 23 + GTest 域 159） | `engine/README.md`、包内 tests |
| 层级 overlay | **78** 项；extended `e1b79708…36f7` | `hierarchy/README.md` |
| onboarding / doors / doors_sync / doxygen | **29 / 44 / 48 / 12** 项（合成/静态/协议；非真实 DOORS/DXL） | 各自 README/tests |
| CMake 项目导入 | **26** 项（macOS arm64、CMake 4.3.3、Ninja 1.13.2 实测；真实 File API+冻结 engine；UI 只消费预计算快照） | `project_import/verification/SUMMARY.md`、`project_import/build/demo/**` |
| Doxygen XML 桥 / GTest 研究原型 | 桥自身 **27** 项通过（包内迁址 26 通过 + 1 真实 ADM lab 回归因原机绝对路径 XML 被裁自动 SKIP；engine verify 对桥模型仍 rc1 待适配）；GTest 原型 **28** 项 | `bridges/doxygen_xml/README.md`、`research/gtest/README.md` |
| VS Code 扩展 / web 基线 | VSIX 单元 24/24 + 真实宿主集成 18/18（VS Code 1.151.0 arm64 macOS），安装成功；web 30/30 | `vscode-extension/verification/SUMMARY.md`、`web/README.md` |
| 真实 Safari（**rc1**，历史） | 独立用户对 rc1 257101… 的定向复测：U-01 CSV 等 Fixed；**U-02 Safari 打印 Partially Fixed**（竖排消除、单列可读；3 页分页不均；仅预览未实打/存PDF）；U-10/U-12 等开放；U-19/U-20 新残留。**该结果是 rc1 的，不是 rc2 的** | `docs/usability/user-trial-report.md` §6、`docs/usability/screenshots/` 86 件 |
| 最终 demo 模型 `engine verify` | 退出 0，`OK: ...` | 包内 `tools/verify_release.py` 冒烟重跑 |

**rc2 归档干净目录解压自检（打包机实测，详见发布目录 `release/SELFCHECK.md`）**：从空临时目录解压最终 zip；tar.gz 与 zip 逐文件一致；包内 `tools/verify_release.py --run-tests` → `RESULT: PASS`，**21 项检查通过 / 0 失败**，固定 key artifacts 9/9，**9/9 测试套件退出 OK：590 项通过 + 1 项自动 SKIP、0 失败**（期望全跑 591；SKIP 为 `bridges_doxygen_xml` 的原机绝对路径 lab 回归，见 §4.C）；无头 Chromium `file://` 对解压副本旗舰冒烟（五导航含「聚焦追溯」、搜索/聚焦视图、导入项目、统计事实）通过、console/page error 0、外部请求 0；`sh tools/start-studio.sh` HTTP 200 且字节一致。自检完整输出在发布目录 `release/evidence/`。

---

## 4. 已知限制、未实机清单与口径提醒

**A. 必须现场确认 / 尚未验证**

0. **真实 Safari 对 rc2 的复测尚未完成（不要宣称 rc2 Safari 已验证）**。rc2 自动化 QA 与浏览器冒烟全部是**无头 Chromium**；rc2 没有真实 Safari 实机结果。包内 `docs/usability/user-trial-report.md`（431 行）与 86 件证据是 **rc1 构建 257101…** 的历史记录（§1–§5 旧构建首次观察 + §6 修复版定向复测：CSV 等 Fixed、**U-02 Safari 打印 Partially Fixed**、若干 U 项开放），**不可当作 rc2 的 Safari 结果**。现场请用真实 Safari/Chrome/Edge/Firefox 试 rc2「聚焦追溯」、打印预览/存 PDF 并如实记录；正式归档优先用 Chromium A4 PDF（需现场实测确认）。
1. **6k 基准是合成/本机/专项口径，不是真实项目规模或 SLA**：6,000 条为确定性生成夹具（seed 20261217），QA 通过 route 注入；dist 实际只带 24 条 demo 模型。实测指标是单机 headless Chromium / 本机 Python，不代表低端终端、真实数据分布、慢网络或所有浏览器；`scale_lab` 是独立原型/实验室，不等于旗舰产品实现或性能认证。`scale_lab` 测试默认需生成大 fixture 才能全跑（包内不含大文件时会 skip，非 fail；见 §4.C / `VERIFY.md` §7）。
2. **真实 IBM DOORS 8.3/9.2、DXL、Windows 导出代理/PowerShell/任务计划：未实机**（同 rc1）。`doors/*.dxl` 只读参考模板；`doors_sync/windows/**` 为未执行模板；仅合成 CSV/协议 44+48 测试。现场只可用低权限对副本做只读参考导出。
3. **Doxygen**：包内不带 Doxygen 可执行文件（需自备官方 1.18.x）；`bridges/doxygen_xml` 自身测试通过但 `engine verify` 对桥模型仍 rc1、原生桥验证待适配，不可当生产链路。
4. **CMake 导入**：真实测试仅本机 macOS arm64 + Python 3.14.6 + CMake 4.3.3 + Ninja 1.13.2；其他平台/版本未验证，缺工具自检明确 SKIP；旗舰导入页只读预计算快照、不执行真实 CMake。真实 importer fresh scan 会执行示例 `CMakeLists.txt` 配置，仅在隔离副本/专用无凭证环境对合成示例运行。
5. **平台/浏览器**：所有自动测试仅在 macOS arm64 + Python 3.14.6 执行；Windows/Linux 的 `.cmd`/`.sh` 启动脚本与 PowerShell 模板未在对应 OS 运行；Firefox、移动真机、高对比/读屏全流程、其他 VS Code 版本/平台未测。
6. **许可与资格**：仓库根无独立 LICENSE，本包 `LICENSE` 取自 `vscode-extension/LICENSE`（MIT）；React 等第三方许可全文未逐份随源（见 `THIRD-PARTY-NOTICES.md` 待办）。`docs/qualification/**` 全 DRAFT/TEMPLATE，不构成任何资格/鉴定；研究原型不是产品功能。

**B. 快照口径**

- `delivery-report.html`（14:27 构建，正文写 Studio 121/121）只是交付评审过程快照，不是 rc1/rc2 当前数字；保留不改。
- `docs/usability/user-trial-report.md` 与 `docs/usability/screenshots/**` 是 rc1 的历史证据快照（报告 mtime 15:57:20，431 行，105,155 B；86 件截图 65 webp/7 PNG/14 txt）；**rc2 尚无真实用户试用/Safari 报告**（待 user-trial 补）。
- `docs/proposal/00-technical-proposal.md` 与 `03-architecture.md` 的源正文是 rc1 交付时定稿；rc2 发布副本顶部加注说明并把当前事实指向 rc2 文档；其中的 rc1 归档哈希为历史有效值，不是 rc2 归档哈希。`docs/screenshots/` 为 rc2 最终 15 张 `premium-*`（`premium-focus-*` 8 张 + 重拍 4 + 导入 3）+ web-* 7 张 + engine 审计 1 张（`tmp/` 未随包）；旧 `premium-lineage-*` 已不在源/包。
- 源仓库根 `README.md` 截至本包快照仍以 rc1 为“当前首选”（16:21 版）；rc2 包不收录根 README 快照，rc2 当前口径以本包 `README.md` / `RELEASE-NOTES.md` / `studio/README.md` / `scale_lab/README.md` / `docs/design/scalable-trace-navigation.md` 为准。源 `docs/proposal` 是否后续刷新到 rc2 由文档 owner 决定，不影响本冻结包。
- QA 数字单机波动：`studio/qa-artifacts/qa-*.json` 与 `studio/README.md` 最终版均为 16:41:30 独立复跑（08:41:30.742Z；477/15/22/603，276/276）；`DEPLOYMENT-AND-USAGE-GUIDE.html`（部署指南）记录 16:35 首次最终 run（08:35:19.906Z；474/29/31；同 dist、276/276）。两者计数/dist 一致，本文以实际 JSON/README 为包内证据；不要将任一次 run 的毫秒数当 SLA。

**C. 为可搬迁/脱敏做的包内适配（不改源）**

1. 与 rc1 相同：文本副本只做路径脱敏（源工作区前缀→`.`、用户目录→`~`；共 `{{SANITIZED_COUNT}}` 个文件，列于 `MANIFEST.json.sanitization.files`）；不可变关键产物（旗舰 HTML、模型、VSIX、PDF、delivery-report.html、web index）必须与源字节相同。staging 后对全部文本/文件名做敏感模式扫描，0 命中才出包。`project_import/verification/file-api-raw/<preset>/README.md` 仅为占位，原始 File API reply 不随包。
2. `bridges/doxygen_xml/lab/adm/out/**` 与 `lab/adm/warnings.log` 不随包（原机绝对路径，保留会泄漏/脱敏会破坏测试语义）；`bridges_doxygen_xml` 1 项真实 ADM 实验回归按测试自身守卫自动 SKIP，其余 26 通过；`verify_release.py` 不把 SKIP 计入通过（`complete(no skips)=false` 属预期）；源工作区 27/27。
3. rc2 新增文档 `scale_lab/` 的精简：按 scale-lineage 最终锁版清单纳入 README、设计所引用的精简报告 JSON、生成器/索引/测试/原型源码与预览；**排除** `scale_lab/build/trace-model*.json`（12,031,381 / 4,551,143 B）、`scale-index.sqlite3`（12,320,768 B）、`legacy-full-dom.png` 与 smoke 图；`scale_lab/tests/test_scale.py` 中依赖大 fixture 的用例在精简包内会 `skipUnless` 自动跳过（不是失败；生成 fixture 后 19/19；本包默认 `tools/verify_release.py --run-tests` 不把 scale_lab 列入 9 套件）。
4. `docs/proposal/00`、`03` 发布副本顶部加注“rc2 发布副本注”（源文件未改）；两文中的 rc1 归档哈希为历史有效记录。

---

## 5. 脱敏、裁剪与排除（打包规则）

- **白名单复制**：`packaging/release_config.json`（rc2 版）的 `copy[]` 列明源→包路径；`packaging/build_release.py` 只遍历白名单，不整仓 rsync；任何固定源哈希/QA 守卫不匹配即中止。rc1 的配置/脚本/模板/结果快照保存在 `packaging/history/rc1/` 与 `release/history/rc1/`；rc1 归档/目录/指南原样不动。
- **脱敏**仅文本副本：源绝对前缀→`.`、本机用户目录→`~`；关键产物不可变（断言）。staging 后敏感模式扫描必须 0 命中。
- **排除**：见 §1 末列表（`node_modules`、缓存、`verification/redteam` 原始全树、`file-api-raw` 原始内容、bridge 原机路径 lab、`docs/screenshots/tmp`、VSIX `dist/test` 等）；rc2 另排除 `scale_lab` 大 fixture/SQLite/非必要对照图、根 README 快照（源仍 rc1 口径）。第三方完整许可文本缺失属源待办（§6）。

---

## 6. 许可与第三方

同 rc1：根 `LICENSE` 取自 `vscode-extension/LICENSE`（MIT）；旗舰 `studio/dist/index.html` 内联 React / ReactDOM（MIT，scheduler 传递）；Vite/esbuild/TypeScript/Playwright 等仅构建/测试依赖，`node_modules` 不随包；VSIX 为自研代码（构建期 devDependencies 不随 VSIX）。`scale_lab` 新增为项目自研 Python stdlib（SQLite/FTS5 属 Python 自带 SQLite 公共领域）与原生 JS/CSS 原型，无新增第三方运行时依赖。**完整 MIT/Apache 等许可文本未逐份随源；正式外发前由源 owner/法务补齐**（详见 `THIRD-PARTY-NOTICES.md`，它是汇总说明非法律全文）。

---

## 7. 自检、复核与重建

- 包内自检：`python3 tools/verify_release.py`（完整性与 engine 冒烟）或 `--run-tests`（追加 9 套件），`--json-out selfcheck.json`；期望/退出码/常见问题见 `VERIFY.md`。
- 重建（源工作区）：`packaging/release_config.json` 已切到 rc2；`python3 packaging/build_release.py` 按白名单生成 `release/ssy-traceweave-0.1.0-rc2/` + zip/tar + `build-result.json`；`python3 packaging/run_selfcheck.py` 做空临时目录解压/交叉比对/包内自检/浏览器冒烟并写 `release/SELFCHECK.md`、`selfcheck-report.json`、`evidence/`、更新 `LATEST.selfcheck`；`python3 packaging/render_release_summary.py` 渲染 `release/README.md` 并补全 `LATEST.json`（同时保留 rc1 历史/当前状态）。rc1 的归档/目录/指南/包内文档绝不重建或覆盖。

---

## 8. 待跟进（不阻塞本次 rc2 内网试用）

1. **真实 Safari rc2 的打印/界面定向复测**与用户试用报告更新（当前只有 rc1 报告 §6；勿把 rc1 的 U-02 Partially Fixed 当 rc2 结果）。rc2 打印版式是否沿用 Chromium 验证、Safari 分页/遮挡是否改善需现场实测；如报告回写请另存修订或更新版本说明，不改本冻结包。
2. `bridges/doxygen_xml` 原生桥验证适配（engine verify 当前 rc1）；真实 DOORS 8.3/9.2 + DXL + Windows 导出代理实机验证。
3. 源侧文档同步：根 `README.md`、`docs/proposal/00,03` 仍以 rc1 交付为正文；如需作为 rc2 最终评审依据应由 owner 按 rc2 更新（本包副本已有注记）。`docs/usability` 仍 rc1 报告。
4. 第三方许可全文补齐；`docs/qualification/**` 仍 DRAFT/TEMPLATE；6k 指标是合成单机基准，后续可补充低端终端/真实分布/多浏览器预算与 SLA 评估。
5. 后续版本（如有）另起 `0.1.0-rc3+` 文件名与归档；不覆盖已交付冻结的 rc1/rc2。
