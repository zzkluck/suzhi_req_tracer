# SSY TraceWeave 内网试用候选 `{{PACKAGE_NAME}}` — 发布摘要（release/）

**状态：第一版内网试用候选 rc1 已定稿，可交付用户在内网实测。** 本版归档自定稿起**冻结、不覆盖**；后续版本另名（`ssy-traceweave-0.1.0-rc2…`）并行开发。

> `0.1.0-rc2`（不在本包）：旗舰将换成面向 5,000–6,000 需求的「检索优先 + 聚焦局部证据链」可扩展界面并用 6k 合成规模验证。**本 rc1 的「需求全景」只是四列 24 节点演示原型（TOP 4 / HLR 8 / LLR 12、3 层、25 链接），只验证该规模，不支撑 5k–6k 全量铺图/导航**。rc2 事实以将来其正式说明为准。

## 可直接拷贝的归档（绝对路径）

| 文件 | 绝对路径 | 字节数 | SHA-256 |
|---|---|---:|---|
| **zip（主推，Windows/macOS/Linux 通用）** | `{{ZIP_ABS}}` | **{{ZIP_BYTES}}**（{{ZIP_MIB}} MiB） | `{{ZIP_SHA256}}` |
| tar.gz（备选，内容与 zip 相同） | `{{TGZ_ABS}}` | {{TGZ_BYTES}}（{{TGZ_MIB}} MiB） | `{{TGZ_SHA256}}` |

- 解压顶层目录均为 `{{PACKAGE_NAME}}/`；zip 内 {{ARCHIVE_FILES}} 个文件（含 `MANIFEST.json`、`SHA256SUMS` 与包根 `DEPLOYMENT-AND-USAGE-GUIDE.html`），解压后约 {{TOTAL_MIB}} MiB。
- 拷贝后请在交付时把上表 zip 的 SHA-256 与字节数一并告知内网实测人员；他们解压后运行 `python3 tools/verify_release.py`（Windows `py -3 tools\verify_release.py`）应得 `RESULT: PASS`。完整校验方法见包内 `VERIFY.md`。
- 机器可读发布索引：`{{RELEASE_DIR}}/LATEST.json`；逐文件清单：包内 `MANIFEST.json` / `SHA256SUMS`；本次干净解压自检原文：`{{RELEASE_DIR}}/SELFCHECK.md` 与 `{{RELEASE_DIR}}/evidence/`；构建/自检机器可读：`{{RELEASE_DIR}}/selfcheck-report.json`、`{{RELEASE_DIR}}/../packaging/build-result.json`。

## 本版（rc1）是什么

- 版本：`{{VERSION}}` · {{LABEL}} · 渠道 `intranet-trial-candidate`；快照日期 {{BUILD_DATE}}；归档生成于 `{{BUILT_AT_UTC}}`。
- 旗舰：`studio/dist/index.html`（SHA-256 `257101b1c638b0e2f414070e416a02ac872ed8e08c110bb804d98d5a56e87a9e`，910,160 B）——Quiet Precision 五导航（总览 / 追溯工作台 / 覆盖与缺口 / 证据报告 / 需求全景）+「导入项目」。最终无头 Chromium QA **247/247**（旧 121 + 新 126；`studio/qa-artifacts/qa-report.json`）。
- **含 HTML 部署与使用指南**：包根 `DEPLOYMENT-AND-USAGE-GUIDE.html`（rc1 edition，自包含、带图、可打印）— {{GUIDE_BYTES}} B，SHA-256 `{{GUIDE_SHA256}}`。它与包内 `INTRANET-TRIAL-GUIDE.md`（纯文本详细版）、`START-HERE.md`、`README.md`、`RELEASE-NOTES.md`、`VERIFY.md` 互补。
- 包内其他内容：studio（dist/模型/QA 证据/README）、web 备选基线、engine、hierarchy、onboarding、project_import、examples、doors、doxygen、doors_sync、bridges/doxygen_xml、research/gtest、vscode-extension（VSIX + 源码/截图/verification）、docs（提案/资格 DRAFT/验证/设计/运营/可用性报告+证据/截图/仓库 README 快照）、delivery-report.html + PDF（14:27 历史快照，仍写 Studio 121/121，非最终口径）、tools 脚本、清单/许可。详见包内 `README.md` 与 `MANIFEST.json`。

## 干净目录解压自检结果（最终归档实测，不是源目录）

- 时间：`{{SELF_CHECK_TIME}}`；方式：新建空临时目录，仅标准库 `zipfile` 解压最终 zip → 在解压副本上运行**包内** `tools/verify_release.py --run-tests`、无头 Chromium `file://` 旗舰冒烟、`sh tools/start-studio.sh` HTTP 冒烟；tar.gz 另行解压与 zip 树逐文件 SHA-256 比对。
- 归档：zip 解压 {{ZIP_EXTRACT_FILES}} 文件、tar.gz 交叉比对一致；`MANIFEST.json` {{FILE_COUNT}} 个受管文件 / {{TOTAL_BYTES}} 字节；`SHA256SUMS` 覆盖含 MANIFEST.json；固定关键产物匹配。
- 包内测试：**9/9 套件退出 OK，{{TESTS_PASSED}} 项通过 + {{TESTS_SKIPPED}} 项自动 SKIP、0 失败**（期望全跑 {{TESTS_EXPECTED}}；SKIP 为 `bridges_doxygen_xml` 中依赖原机绝对路径实验 XML 的 1 项真实 ADM 回归，原目录不随包、测试自身 `skipTest`，不计通过数；源工作区 27/27）。分项：engine 299、hierarchy 78、onboarding 29、doors 44、doors_sync 48、doxygen 12、project_import 26（真实 CMake 4.3.3+Ninja 1.13.2）、bridges_doxygen_xml 26 通过+1 SKIP、research_gtest 28。
- `engine verify --model engine/build/demo/trace-model.json`：退出 0，输出 `OK: ...`（冒烟自动重跑）。
- 浏览器冒烟：**{{BROWSER_CHECKS_PASSED}}/{{BROWSER_CHECKS_TOTAL}} 项通过**，无头 Chromium `{{BROWSER_VERSION}}`、`file://<解压副本>/studio/dist/index.html`、1440×900；五导航、需求全景、项目导入、统计事实、console errors 0 / pageerror 0 / 外部请求 0。截图 `{{RELEASE_DIR}}/evidence/browser-smoke.png`。
- 启动脚本：`sh tools/start-studio.sh` 起本地 127.0.0.1 HTTP，返回 index.html 字节/SHA-256 与文件一致（HTTP 200）。
- 上述仅在打包机 macOS arm64 + Python 3.14.6 上实跑；不代表现场浏览器/平台全测。详见 `{{RELEASE_DIR}}/SELFCHECK.md`；包内边界全文见 `RELEASE-NOTES.md`。

## 已知限制与待跟进（rc1）

- **规模**：rc1 需求全景 = 四列 24 节点原型演示（仅验证该规模），不支撑 5,000–6,000 需求全量铺图/导航；规模方案（检索优先+聚焦局部证据链、分页/虚拟结果、局部图限流）在 rc2 开发中，**不在本包**。
- **Safari**：独立用户 `docs/usability/user-trial-report.md` §6 已对 rc1 构建 `257101…` 做**定向**复测（15:16–15:53 CST；§1–§5 旧构建观察保留不改）：U-01 CSV（真实下载 5,981 B/17 行全 20 字段）、U-03 本地处置、U-04 hash 路由刷新/后退前进、U-05、U-06、U-07、U-09 等 Fixed；**U-02 Safari 打印 Partially Fixed**（竖排/错乱消除、单列全宽可读；3 页分布不均：第1页约上1/3后大片留白、第2页过密、第3页仅一行页脚；仅系统打印预览，未实际打印/另存 PDF；分页待优化）。U-08 Partially Fixed；仍开放 U-10/U-12/U-13/U-14/U-16/U-17 等；U-11/U-15 未复测；新残留 U-19（全景内切换节点后 hash 仍留旧节点）、U-20（新标签不共享草稿无提示）。属定向复测非全量；自动化 QA 仍只覆盖无头 Chromium（247/247）。报告与 86 件证据（65 webp / 7 PNG / 14 txt，文本已脱敏）已纳入包内。
- 真实 IBM DOORS 8.3/9.2、DXL 执行、Windows PowerShell/任务计划模板未实机；Doxygen 二进制不随包、原生 XML 桥验证待适配（engine verify 对桥模型 rc1）；CMake 实测仅 macOS+CMake4.3.3+Ninja1.13.2；VSIX 实测 VS Code 1.151.0 arm64 macOS（24/24 单元 + 18/18 集成）；Windows/Linux 启动脚本与 Firefox/移动真机未测；第三方许可全文待补（见包内 `THIRD-PARTY-NOTICES.md`，为待办非阻断内部试用）。
- 历史口径：`delivery-report.html`（14:27）仍写 Studio 121/121、未含项目导入/同步（仅交付评审过程快照）；`docs/repository-overview.md` 已同步为约 16:10 版仓库根 README 的 rc1 口径概览（归档自引用哈希字段改为指向 release/LATEST.json）。最终事实以包内 `README.md`/`RELEASE-NOTES.md`/`studio/README.md`/`studio/qa-artifacts/`（247/247）为准。

## 版本管理

- **rc1（本发布）定稿后冻结、不再重打包/覆盖**；若必须修补，另起 `0.1.0-rc2` 或后续版本与文件名，不修改本归档。
- **rc2（并行开发中，尚未交付）**：新旗舰「检索优先 + 聚焦局部证据链」+ 6k（5,000–6,000）合成规模验证；将包含新 dist/QA/README/截图，设计参考（若落盘）`docs/design/scalable-trace-navigation.md`。rc2 完成后另出 `release/ssy-traceweave-0.1.0-rc2.zip` 等并更新 `LATEST.json` 的版本列表；`LATEST.json` 当前仅列 rc1 已交付归档与 rc2 `planned` 状态，不指向任何未完成归档。
