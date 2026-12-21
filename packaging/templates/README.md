# SSY TraceWeave 溯织 · 内网试用候选 `{{PACKAGE_NAME}}`

**{{LABEL}}** · 构建快照 {{BUILD_DATE}} · **rc2 = 当前内网试用候选（新实测首选）**。

> **版本线**：`{{PACKAGE_NAME}}`（rc2）取代 rc1 作为新试用首选；**rc1 `ssy-traceweave-0.1.0-rc1` 已冻结且归档原样保留**（仍可下载使用，不删除不覆盖；旗舰 257101…/QA 247、第五导航旧「需求全景」四列 24 节点演示）。rc2 将第五导航改为 **「聚焦追溯」**：检索优先 + 聚焦局部证据链（分页/局部展开，不绘制全量图），并用 6,000 条合成需求规模验证；详见 `RELEASE-NOTES.md` §0。
>
> **边界**：原型/评审交付，不是认证产品，不构成 DOORS 资格、DO-330 工具鉴定或任何适航符合性结论。全部数据为合成演示/合成基准；**标注覆盖率 ≠ 验证覆盖**。真实 DOORS 8.3/9.2、DXL、Windows 导出代理、真实 Safari（rc2）打印复测、Doxygen 原生桥等**未实机/待适配**，完整清单见 `RELEASE-NOTES.md` §4。

## 5 分钟快速开始

| 想做什么 | 怎么做 |
|---|---|
| 校验包完整性 | 包根：`python3 tools/verify_release.py`（Windows `py -3 tools\verify_release.py`）→ `RESULT: PASS`。详见 `VERIFY.md` |
| 看图文部署指南 | 浏览器打开包根 `DEPLOYMENT-AND-USAGE-GUIDE.html`（rc2 edition，自包含、带图、可打印） |
| 打开 rc2 旗舰（最简） | 浏览器直接打开 `studio/dist/index.html`（单文件，`file://` 离线回退 24 条 demo 内嵌快照） |
| 打开 rc2 旗舰（HTTP 推荐） | `sh tools/start-studio.sh`（macOS/Linux）或 `tools\Start-Studio.cmd`（Windows），或 `python3 -m http.server 4319 --bind 127.0.0.1 --directory studio/dist`；访问 <http://127.0.0.1:4319/> |
| 跑完整离线自检 | `python3 tools/verify_release.py --run-tests`（约十多秒；缺 CMake/Ninja 时 CMake 导入套件明确 SKIP） |
| 安装 VS Code 扩展（未变更） | `code --install-extension vscode-extension/dist/ssy-traceweave-shell-0.1.0.vsix`；打开 `vscode-extension/demo-workspace` |
| 看规模设计/基准 | `docs/design/scalable-trace-navigation.md`、`scale_lab/README.md`、`scale_lab/build/benchmark-report.json` |
| 内网实测怎么做 | 打开 `DEPLOYMENT-AND-USAGE-GUIDE.html`（图文版）或 `INTRANET-TRIAL-GUIDE.md`（详细文本版），按核心路径逐项试并记录 |

**rc2 旗舰首屏应看到**：五个主导航 **总览 / 追溯工作台 / 覆盖与缺口 / 证据报告 / 聚焦追溯** + 右上「导入项目」；总览统计 12 条 LLR、10 条已锚定、2 条缺口（SSY-LLR-008 / 009）、14 个有效代码位置、1 条孤立引用（SSY-LLR-099 → `src/adm_health.c:42`）、15 条标注、声明覆盖率 83.3%。**旧「需求全景」四列全图已退出 rc2 界面**（仅 rc1 历史包保留）。

**聚焦追溯怎么试（rc2 核心变化）**：点顶部「聚焦追溯」→ 在搜索框输入需求编号（如 `SSY-HLR-005`、`SSY-LLR-001`）、中文关键词（如 `看门狗`）或代码符号（如 `adm_alert_update`）；支持层级范围 chips 与状态 facets；结果分页（20 条/页）；Enter/点击选中一条后，右栏只展开该需求的**局部证据链**：身份/状态/正文、直接上下游与精确计数、少量完整路径示例、关联代码位置、层间缺口/孤立引用说明；点击上下游节点或代码位置可切换焦点。**不渲染全量节点/连线、无旧四列泳道**。24 条 demo 数据可直接体验；6k 夹具不在 dist 内（QA 注入验证，详见下）。

## 包里有什么

| 路径 | 内容 | 快速定位 |
|---|---|---|
| `studio/` | **rc2 旗舰** `dist/index.html`（1,071,054 B，`bea3892d…e07172`）、模型 JSON、`README.md`（已按聚焦追溯重写）、`qa-artifacts/`（**276/276** 最终 QA 报告/摘要、`focus-*.png` 等新证据、导出 CSV、A4 PDF） | `studio/README.md`；`studio/qa-artifacts/qa-summary.json` |
| `scale_lab/` | **rc2 新增**：6k 规模实验室文档 `README.md`、精简基准报告 JSON（`benchmark-report.json` 等 5 个）、数据生成器 `scale_data/generate.py`、只读索引 `scale_index/`、`tests/`、`tools/`、`prototype/` 源码与预览图。**不含** 12MB 大 fixture / 12MB SQLite 索引（可按 `VERIFY.md` §7 现场生成） | `scale_lab/README.md` |
| `docs/design/scalable-trace-navigation.md` | **rc2 新增设计**：面向 6,000 需求的可扩展追溯导航（检索优先 + 聚焦证据链），含实测/预算/路线与残余 | 配合 `scale_lab/` 阅读 |
| `docs/screenshots/` | rc2 最终截图 15 张 `premium-*`（新增 `premium-focus-{search,evidence,llr,code,gap,code-gap,orphan,scale-6000}.png`，重拍 overview/studio/graph/assurance/导入 3 张；旧 `premium-lineage-*` 已删除）+ web-* 7 张 + engine 1 张；`tmp/` 不随包 | `studio/README.md` 截图索引 |
| `docs/` | `design/`（含新规模设计）、`proposal/00–06,08`、`qualification/`（DRAFT/TEMPLATE，含 R4 后新增能力边界）、`verification/`（红队摘要、Doxygen 适配说明）、`operations/`、`usability/`（431 行独立用户 rc1 报告及 86 件证据快照；**rc2 真实 Safari 复测尚未回写**）、`screenshots/`、索引 `README.md` | `docs/README.md`；`docs/usability/user-trial-report.md` |
| `engine/` | 未变更：纯 stdlib 证据引擎源码、299 测试、最终 demo 模型/报告（`build/demo`、`build/gtest-demo`、`demo/`） | `engine/README.md` |
| `hierarchy/`、`onboarding/`、`project_import/`、`examples/` | 同 rc1：三层 overlay 78 测试；onboarding 29 测试；CMake 导入 26 测试+预计算 demo；`examples/{cmake-adm,multi-level-adm,air-data-monitor}` | 各自 `README.md` |
| `doors/`、`doxygen/`、`doors_sync/`、`bridges/doxygen_xml/`、`research/gtest/` | 同 rc1（纯 stdlib 参考/原型/桥）：44 / 12 / 48 / 27（桥自身，engine verify rc1 待适配）/ 28 测试；不含第三方工具二进制或缓存 | 各自 `README.md`；边界见 `RELEASE-NOTES.md` |
| `web/` | 备选浅色 Web 功能基线（30/30，可选，未变更） | `web/README.md` |
| `vscode-extension/` | 未变更：VSIX `dist/ssy-traceweave-shell-0.1.0.vsix`（`720e1a78…72cee1`）、源码/测试/截图/demo-workspace/`verification/` 摘要（无 `node_modules`/`.vscode-test`） | `vscode-extension/README.md` |
| `delivery-report.html` + `delivery-report/` | 14:27 离线交付评审报告与 PDF（**历史快照**：仍写 Studio 121/121，未覆盖 rc1 后新增/rc2；只作过程证据） | `RELEASE-NOTES.md` §4 |
| `DEPLOYMENT-AND-USAGE-GUIDE.html` | **rc2 图文部署与使用指南**（自包含、带图、可打印；与文本版 `INTRANET-TRIAL-GUIDE.md` 互补） | 双击浏览器打开；可浏览器打印 |
| `tools/` | `verify_release.py` 自检、`start-studio.sh` / `Start-Studio.cmd` / `Start-Studio.command` 本地静态服务启动脚本 | `VERIFY.md` |
| `START-HERE.md`、`README.md`、`RELEASE-NOTES.md`、`INTRANET-TRIAL-GUIDE.md`、`VERIFY.md`、`THIRD-PARTY-NOTICES.md`、`LICENSE`、`MANIFEST.json`、`SHA256SUMS` | 发布方使用说明、清单、校验、MIT 许可（取自 `vscode-extension/LICENSE`） | 完整文件清单以 `MANIFEST.json` 为准 |

## 验证状态速查

**已实际运行并通过（证据随包；详见 `RELEASE-NOTES.md` §3）**

- **rc2 Studio 最终无头 Chromium QA：276 / 276**（`studio/qa-artifacts/qa-report.json`，generatedAt `2026-12-17T08:41:30.742Z`，failed 0、consoleErrors 0/pageerror 0）：legacy A–I **121/121** 保留 + 新增/改写 J 33 / K 15 / L 44 / M 15 / **S（6,000 条合成夹具）32** / N 16 = **155/155**。`scaleMetrics`（与包内 studio/README 一致）：**bootMs 477、searchMs 15、hubSelectMs 22、hubDetailEls 603**。注：`DEPLOYMENT-AND-USAGE-GUIDE.html` 记录的是此前首次最终 run（同一 dist、276/276；474/29/31）；两次为单机 headless 的自然波动，非 SLA，以包内 QA JSON 为准。
- **6k 规模**：S 场景 32/32 通过（QA 通过 route 注入 6,000 条需求 extended 模型，不把大夹具放进 dist）；`scale_lab` 独立原型实测 + Python SQLite/FTS5 只读索引基准见 `scale_lab/README.md`、`docs/design/scalable-trace-navigation.md`（索引构建约 0.21 s、最差查询 p95 约 14.7 ms、浏览器原型 36/36、旧全量 DOM 38,577 → 聚焦原型 383）。均为**本机合成基准，不是真实项目/SLA/认证**。
- **纯 Python 本地测试（未变更套件）**：engine 299、hierarchy 78、onboarding 29、doors 44、doors_sync 48、doxygen 12、project_import 26（真实 CMake+Ninja）、bridges_doxygen_xml 27（桥自身；包内 26 通过 + 1 自动 SKIP）、research/gtest 28 = 591（核心无工具 6 套 510；+CMake 导入 536；+桥/原型 591）。
- **rc2 归档干净解压自检**：`tools/verify_release.py --run-tests` 对从最终 zip 解压的副本实测 9/9 套件退出 OK、**590 项通过 + 1 项自动 SKIP、0 失败**；无头 Chromium `file://` 冒烟 15/15（含「聚焦追溯」视图/搜索页）；`start-studio.sh` HTTP 200 字节一致；tar.gz 与 zip 逐文件一致。实测记录在发布目录 `release/SELFCHECK.md`；你可在自己环境按 `VERIFY.md` 复跑。
- VS Code 扩展：单元 24/24 + 真实宿主集成 18/18（VS Code 1.151.0 arm64 macOS）、VSIX 实际安装成功（与 rc1 同产物/哈希）；web 备选基线 30/30；`engine verify` 对最终 demo 模型退出 0。
- **关键产物哈希**：详见 `RELEASE-NOTES.md` §2（rc2 `studio/dist/index.html` `bea3892d…e07172`；模型 `524f4012…` / extended `e1b79708…` 不变；VSIX `720e1a78…` 不变；指南见发布摘要）。

**未验证 / 待复测（不要当成已通过）**

- **真实 Safari 对 rc2 的打印/界面复测尚未完成**。包内 `docs/usability/user-trial-report.md`（431 行）是独立用户对 **rc1 构建 257101…** 的首次观察 + 修复版定向复测（§6：U-01 CSV 等 Fixed；**U-02 Safari 打印 Partially Fixed**——竖排已修、单列可读但 3 页分页不均；仅系统打印预览、未实际打印/存 PDF；若干 U 项仍开放）。**该报告不适用于 rc2**；rc2 规范声明 Safari rc2 复测待做，勿把 rc1 结果或 Chromium PDF 当 rc2 Safari 实测。自动化 QA 与冒烟只覆盖无头 Chromium。
- **6k 基准口径**：合成夹具（6000 需求/14,559 links/5,208 代码位置…），本机专项环境，QA 注入测试；**不是**真实 5k–6k 项目数据、低端终端或 SLA 认证。`scale_lab` 独立原型不等同于旗舰产品实现；其大 fixture/SQLite 不在包内（可现场生成复现）。
- **真实 IBM Rational DOORS 8.3/9.2、DXL、Windows 导出代理/PowerShell/任务计划**：未实机；`doors/*.dxl` 只读参考模板；`doors_sync/windows/**` 模板未执行（同 rc1）。
- **Doxygen**：包内不带 Doxygen 可执行文件（需自备官方版）；`bridges/doxygen_xml` 自身 27 测试通过，但 `engine verify` 对桥模型仍 rc1，原生桥验证待适配（同 rc1）。
- **CMake 导入**：真实测试实测组合仅 macOS arm64 + Python 3.14.6 + CMake 4.3.3 + Ninja 1.13.2；其他版本/平台未验证，缺工具时自检 SKIP；旗舰导入页只读预计算快照不执行真实 CMake。
- **平台**：所有自动测试只在 macOS arm64 + Python 3.14.6 执行；Windows/Linux 的 `.cmd`/`.sh` 启动脚本与 Firefox/移动真机未测。`docs/qualification/**` 仍 DRAFT/TEMPLATE 非资格通过；研究原型不是产品功能。
- **历史快照**：`delivery-report.html`（14:27，写 Studio 121/121）与 `docs/usability/user-trial-report.md`（rc1 复测）均不是 rc2 当前结果；rc2 当前口径以本包 `README.md`、`RELEASE-NOTES.md`、`studio/README.md`、`studio/qa-artifacts/` 与 `scale_lab/README.md`、`docs/design/scalable-trace-navigation.md` 为准。

## 许可与再分发提示

同 rc1：根 `LICENSE` 取自 `vscode-extension/LICENSE`（MIT）。旗舰 `studio/dist/index.html` 内联 React/ReactDOM（MIT）等；完整第三方许可文本未随源交付物逐份保留，`THIRD-PARTY-NOTICES.md` 列有直接依赖/许可标识/来源与待办。本包不含 `node_modules/`、浏览器缓存、用户 profile/cookie/token、密钥、原始 File API 回复；证据文本中本机路径已脱敏。`scale_lab` 为项目自研 Python stdlib（含 SQLite/FTS5）与原生 JS/CSS 原型，无新增第三方运行时依赖。

## 出问题时

1. 先看 `RELEASE-NOTES.md`「已知限制」与 `VERIFY.md`「常见问题」。
2. 回传：复现步骤、OS/浏览器/版本、包版本 `{{VERSION}}`、`python3 tools/verify_release.py --json-out selfcheck.json` 输出、截图/导出文件（模板见 `INTRANET-TRIAL-GUIDE.md` §10）。不要附真实项目数据/个人路径/凭证。
