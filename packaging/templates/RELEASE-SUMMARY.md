# SSY TraceWeave 内网试用候选 `{{PACKAGE_NAME}}` — 发布摘要（release/）

**状态：rc2 已定稿，作为当前内网试用候选（新试用首选）；自定稿起冻结、不覆盖。** 它 **supersedes rc1 for new trials**，但 **rc1 已交付归档原样保留、不删除不修改、仍可下载**（rc1 immutable，见下）。

> rc2 核心变化：旗舰第五导航由旧「需求全景」四列全图改为 **「聚焦追溯」**——检索优先 + 聚焦局部证据链（搜索/分页/局部展开，不再绘制全量节点连线），并用 **6,000 条合成需求**规模验证（QA 场景 S 32/32；`scaleMetrics: bootMs 477 / searchMs 15 / hubSelectMs 22 / hubDetailEls 603`，当前包内 QA 与 studio/README 一致；部署指南记录首次 run 474/29/31，同 dist/276，单机波动非 SLA）。6k 大夹具不在 dist/包内；dist 仍 24 demo 小模型。

## 一、rc2 可直接拷贝的归档（绝对路径；当前交付）

| 文件 | 绝对路径 | 字节数 | SHA-256 |
|---|---|---:|---|
| **zip（主推）** | `{{ZIP_ABS}}` | **{{ZIP_BYTES}}**（{{ZIP_MIB}} MiB） | `{{ZIP_SHA256}}` |
| tar.gz（备选，与 zip 内容逐文件一致） | `{{TGZ_ABS}}` | {{TGZ_BYTES}}（{{TGZ_MIB}} MiB） | `{{TGZ_SHA256}}` |

- 解压顶层目录 `{{PACKAGE_NAME}}/`；zip 内 {{ARCHIVE_FILES}} 个文件（含 MANIFEST.json、SHA256SUMS 与包根 `DEPLOYMENT-AND-USAGE-GUIDE.html`）；解压约 {{TOTAL_MIB}} MiB；`MANIFEST.json` 受管 {{FILE_COUNT}} 文件 / {{TOTAL_BYTES}} 字节。归档生成 `builtAtUtc {{BUILT_AT_UTC}}`。
- 包根 **rc2 HTML 部署与使用指南**：`DEPLOYMENT-AND-USAGE-GUIDE.html` — {{GUIDE_BYTES}} B，SHA-256 `{{GUIDE_SHA256}}`（rc2 edition，自包含带图可打印）。
- 机器索引：`{{RELEASE_DIR}}/LATEST.json`（当前 rc2 + rc1 历史）、自检：`{{RELEASE_DIR}}/SELFCHECK.md`、`{{RELEASE_DIR}}/evidence/`、`{{RELEASE_DIR}}/selfcheck-report.json`；rc1 发布资料快照：`{{RELEASE_DIR}}/history/rc1/`。解压后请让实测人员运行 `python3 tools/verify_release.py` → 应 `RESULT: PASS`（详见包内 `VERIFY.md`）。

## 二、rc1 历史（冻结保留、原样可下载、不覆盖）

| 文件 | 路径（release/ 下） | 字节数 | SHA-256 |
|---|---|---:|---|
| rc1 zip（仍可用，历史） | `release/ssy-traceweave-0.1.0-rc1.zip` | 48,518,411 | `756347d0aed7a6ca9935b4462f888a99b0b5169fbb979a13878e9e9f617d42e2` |
| rc1 tar.gz | `release/ssy-traceweave-0.1.0-rc1.tar.gz` | 48,096,062 | `3373aa480c830c869e3246eee178ab3a9f9b3fd712dfae3dc39b307b918bb508` |
| rc1 包内 HTML 指南 | `release/ssy-traceweave-0.1.0-rc1/DEPLOYMENT-AND-USAGE-GUIDE.html` | 1,375,862 | `ab8685a45abf732609ce36347faba1a3d870c0f73951212c77dc4c82e2261bdd` |

- rc1：旗舰 `studio/dist/index.html` 910,160 B `257101b1…e87a9e`、无头 Chromium QA 247/247、第五导航旧「需求全景」为四列 24 节点演示原型（不支撑 5k–6k）；rc1 包内文档/截图保持原样。rc1 的 `README.md`、`SELFCHECK.md`、`selfcheck-report.json`、`evidence/`、`LATEST.json` 已复制保存到 `release/history/rc1/` 供查阅（原 rc1 归档/目录/指南本身未动）。rc1 未完成项/边界对其仍有效（真实 DOORS/Doxygen/CMake 环境、Safari rc1 报告 §6 等）。

## 三、rc2 干净目录解压自检（对最终 zip 实测，不是源目录）

- 时间 `{{SELF_CHECK_TIME}}`；方式：全新空临时目录仅标准库 `zipfile` 解压最终 zip → 解压副本运行**包内** `tools/verify_release.py --run-tests`、无头 Chromium `file://` 旗舰冒烟、`sh tools/start-studio.sh` HTTP 冒烟；tar.gz 另行解压并与 zip 逐文件 SHA-256 比对。
- 归档：zip 解压 {{ZIP_EXTRACT_FILES}} 文件；tar.gz 与 zip 内容一致；`MANIFEST.json` {{FILE_COUNT}} 受管文件 / {{TOTAL_BYTES}} 字节；`SHA256SUMS` 覆盖含 MANIFEST.json；固定关键产物 9/9 通过。
- 包内测试：**9/9 套件退出 OK、{{TESTS_PASSED}} 项通过 + {{TESTS_SKIPPED}} 项自动 SKIP、0 失败**（期望全跑 {{TESTS_EXPECTED}}；SKIP 为 `bridges_doxygen_xml` 中依赖原机绝对路径实验 XML 的 1 项真实 ADM 回归，原目录不随包，测试自身 `skipTest`，不计通过数；源工作区 27/27）。分项：engine 299、hierarchy 78、onboarding 29、doors 44、doors_sync 48、doxygen 12、project_import 26（CMake 4.3.3+Ninja 1.13.2）、bridges_doxygen_xml 26 通过 +1 SKIP、research_gtest 28。
- `engine verify --model engine/build/demo/trace-model.json` 退出 0 输出 `OK: ...`。浏览器冒烟：无头 Chromium `{{BROWSER_VERSION}}` 从解压副本 `file://studio/dist/index.html`，**{{BROWSER_CHECKS_PASSED}}/{{BROWSER_CHECKS_TOTAL}} 项通过**（总览五导航含「聚焦追溯」且无旧「需求全景」、搜索 `SSY-HLR-005` 有结果、Enter 后显示局部证据链、缺口/报告/导入页可打开），console errors 0 / pageerror 0 / 外部请求 0；截图 `release/evidence/browser-smoke.png`。`sh tools/start-studio.sh` 本地 HTTP 返回 index.html 字节/SHA 一致。
- 仅在打包机 macOS arm64 + Python 3.14.6 + Chromium {{BROWSER_VERSION}} 执行；不替代现场浏览器/平台实测。原始结果见 `release/SELFCHECK.md`、`release/evidence/`、`release/selfcheck-report.json`。

## 四、rc2 已验证事实与证据摘要

- **rc2 Studio 最终无头 Chromium QA：276/276**（failed 0、consoleErrors 0/pageerror 0；`studio/qa-artifacts/qa-report.json` generatedAt `2026-12-17T08:41:30.742Z`）：legacy A–I **121/121** 保留 + 新/改写 J 33 / K 15 / **L 44 聚焦追溯** / M 15 / **S 32 6k 规模** / N 16 = **155/155**。包内 `studio/README.md` 已同步为当前 QA（28,843 B，`cf8fabaa…2cb85d`）。`DEPLOYMENT-AND-USAGE-GUIDE.html`（较早锁版）记录首次最终 run（08:35:19.906Z；474/29/31），同 dist `bea3892d…e07172`、276/276；单机波动非 SLA。
- **6k 合成规模**：6,000 需求（600 TOP / 1,800 HLR / 3,600 LLR）、14,559 links、5,208 代码位置（5,184 linked / 24 orphan）、4,249 多父节点、覆盖率 90%（3,240 coveredLLR / 360 gapLLR）、95 层间缺口、134,903 路径；`SSY-HLR-0007` 上游 321 / 下游 343（分页 20/页）/ 关联代码 546 / 路径 321；QA S 32/32；`scaleMetrics` boot 477 / search 15 / hubSelect 22 / hubDetailEls 603。QA 通过 route 注入大夹具，**dist 不带大夹具**（仍 24 demo）。`scale_lab` 独立规模实验室：索引构建约 0.21 s、DB 12,320,768 B、最差查询 p95 约 14.72 ms、浏览器原型 36/36、旧式全量 DOM 38,577 vs 聚焦原型 383；详见 `docs/design/scalable-trace-navigation.md`、`scale_lab/README.md`；包里不含 12MB fixture/12MB SQLite（可按 `VERIFY.md` §7 生成）。
- 纯 Python 本地测试未变：engine 299、hierarchy 78、onboarding 29、doors 44、doors_sync 48、doxygen 12、project_import 26、bridges_doxygen_xml 27（包内 26+1 SKIP）、research/gtest 28 = 591（清单位见包内 README/VERIFY）；VSIX 未变（`720e1a78…72cee1`；单元 24/24 + 集成 18/18 @ VS Code 1.151.0 arm64 macOS）；web 30/30；模型哈希不变 `524f4012…716e39` / `e1b79708…36f7`。
- 包内新文档/截图：`docs/design/scalable-trace-navigation.md`（75,045 B，`3d86ecac…21e896`）；`scale_lab/README.md`（28,766 B，`8041f584…1a86d`）；`docs/screenshots/` rc2 最终 15 张 `premium-*`（8 张新 `premium-focus-*` 含 `scale-6000` + 重拍 7；旧 lineage 已删）+ web 7 + engine 1；`studio/qa-artifacts/` 新 focus 截图与 QA 产物；`docs/qualification/` 16:09 新边界文本；`docs/proposal/00,03` rc2 副本加注（源正文为 rc1 定稿）。

## 五、已知限制与待跟进（rc2）

- **Safari rc2 真实复测尚未形成最终结论**：rc2 自动化 QA/冒烟仅无头 Chromium；包内 `docs/usability/user-trial-report.md`（431 行）+86 件证据为 **rc1** 历史（rc1 §6：U-01 CSV 等 Fixed、**U-02 Safari 打印 Partially Fixed**、U-10/12 等开放、U-19/20 新残留；仅打印预览未实打/存PDF）。**不可当作 rc2 Safari 已验证**；rc2 的 Safari 打印/深链等实机复测待补，正式归档优先用现场验证过的 Chromium PDF，不宣称 Safari 完全修复。若后续报告更新另存版本，不修改本冻结包。
- **6k 基准为合成/本机/专项口径，不是真实项目规模/SLA/认证**：夹具确定性生成（seed 20261217；extended sha `61aaf554…d1b108`），`scale_lab` 为独立实验原型；不代表低端终端、真实数据分布、慢网络、全部浏览器；`scale_lab/tests` 依赖大 fixture 的用例在精简包内自动 skip（生成后 19/19）。
- 真实 IBM DOORS 8.3/9.2、DXL、Windows PowerShell/任务计划导出代理未实机；Doxygen 二进制不随包、XML 原生桥验证待适配（engine verify 对桥模型 rc1）；CMake 实测仅 macOS arm64+4.3.3+1.13.2，其他平台未验证；Windows/Linux 启动脚本、Firefox/移动真机未测；第三方许可全文待补（`THIRD-PARTY-NOTICES.md`）；`docs/qualification/**` 仍 DRAFT/TEMPLATE；`delivery-report.html` 是 14:27 历史快照（写 Studio 121/121、不含 rc1/rc2 新增），非当前口径。源根 `README.md` 截至快照仍以 rc1 为当前，故 rc2 包不收录其快照。

## 六、版本管理

- **rc1**：第一版内网试用候选，已交付并冻结；归档/指南哈希见上，**不重建、不覆盖、不删除**（`LATEST.versionState["0.1.0-rc1"].current=false`，immutable；仍可下载）。
- **rc2（本发布）**：当前内网试用候选，自本摘要生成并锁版后冻结；`LATEST.versionState["0.1.0-rc2"].status="final-frozen-deliverable"`、`deliverable=true`、`current=true`、`supersedesForNewTrials="0.1.0-rc1"`。构建/自检入口在 `packaging/`（config 已切 rc2；rc1 的 config/模板/结果快照在 `packaging/history/rc1/`）。
- 后续任何修改另起 `0.1.0-rc3+` 新文件名，不改已冻结 rc1/rc2；`LATEST.json` 同时保留 `history`/`releases` 中 rc1 与 rc2 交付信息及当前 rc2 的 deliverables/selfcheck。
