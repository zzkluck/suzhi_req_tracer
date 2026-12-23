# SSY TraceWeave（溯织）

> **让每一条需求，都能沿着证据回到代码。**

面向 **DO-178C Level C 语境、气隙内网** 的 LLR ↔ 源代码**声明式追溯证据平台**：DOORS 管需求、Git/CI 管代码事实，TraceWeave 只做离线证据编译与只读审阅。`@satisfies` 是人工声明线索，**不是验证证明**；标注覆盖率不是验证覆盖，更不是适航符合性结论。

## 平台自管理默认基线（r8，当前开发主线）

TraceWeave 现在**用自己管理自己的需求、代码锚点和真实 CI 验证结果**作为默认内置项目，而不是以合成 ADM 演示作为默认体验。定位仍是**内部工程工具**：不主张 DO-330、DO-178C 或任何 TQL/工具资格符合性，不构成认证、独立验证或适航批准材料。

- **随包只读基线**：`builtin/self_project/` 由真实平台 ingestion/engine/hierarchy 管线从 Git 受控数据生成；服务首次启动自动种入 `prj_builtin_self`（内置只读），项目中心默认选中它，旗舰 `/studio/{pid}/` 展示同一真实模型。内置项目禁止服务端写入；可点“复制为我的项目”得到可写深拷贝。旧用户项目/审计不被覆写，旧库自动迁移。
- **需求基线**：`requirements/self/` 使用简化两列 `ID,Content` 的 TOP 9 / HLR 31 / LLR 169，以及旧格式三列 `links.csv` 200 条（9→31→169 全连接）；分类与逐条理由见 [docs/self/TRACEABILITY.md](docs/self/TRACEABILITY.md)、[docs/self/GAP-REGISTER.md](docs/self/GAP-REGISTER.md)。分类为正常 Python 已实现 119、`【前端验证未接入】`、`【计划】`、`【非目标·未来资格】`、`【待验证债务】`；未完成闭环的项保留为显式缺口，不删除有效锚点/测试凑比例。
- **两种口径分开**：Python/JS/TS 生产代码 `@satisfies` 只计**实现锚定**；测试代码 `@verifies` 与真实 GitHub Actions JUnit 结果只计**CI 验证**，绝不进入 `codeLocations` 或提高实现覆盖率。仅 `passed` 计入通过；failed/error/skipped/缺失/仅静态映射均不算通过，整体绿色但运行不完整也会显示 failed/incomplete/pending。
- **自报工件信任边界**：工作流输出机器可读 `junit-python.xml` + `verification-metadata.json`（含规范化 self-input `sourceDigest`、提交/工作流/运行器来源）；平台严格解析 XML、限长/禁 DTD、核对 SHA-256 与源码快照摘要、去重并保留原始不可变报告；只在构建证据时显式绑定报告并归一化进 trace model/coverage/审阅包。平台**不验证报告签发者或执行独立性**，`signatureVerified=false`，不是 TQL-5 或独立验证证据。
- **当前自管理范围与缺口**：已打通 Python CI 真实验证 + Python/JS/TS 多语言静态锚点 + 平台导入/只读内置/复制/覆盖/审阅包/前端独立展示；Studio `@satisfies` 目前未逐条建立、前端自动化结果未进入该验证口径，GTest 可选执行域与旧 ADM onboarding 仅作非默认参考/历史回归夹具保留。目标“Python 已实现 LLR 中约 70% 同时具备生产锚点与真实 CI passed 验证”以实际生成的只读基线和 CI 工件为准；r8 实际为正常 Python 119/119 同时有锚点且 CI passed（全 169 条 LLR 的实现/通过口径均为 70.41%），剩余 50 条为显式不计入的缺口；见 [docs/self/VALIDATION-r8.md](docs/self/VALIDATION-r8.md) 与随包 `SELF-MANAGEMENT.md`。
- **从 Git 重建**：`python tools/self_baseline/build.py --junit <下载的 junit-python.xml> --metadata <下载的 verification-metadata.json>`（或 `--work-dir` 指定临时目录）校验 CI `sourceDigest` 与冻结输入一致后，经真实管线生成 `builtin/self_project/`；前端内嵌数据由生成器同步到 `studio/src/data/` 后重建 `studio/dist`。**不要手改生成证据或伪造报告**。

> **历史内网试用候选（rc1/rc2，非当前自管理默认）**：rc2（`ssy-traceweave-0.1.0-rc2`）与 rc1（`ssy-traceweave-0.1.0-rc1`）作为历史冻结候选原样保留、仍可下载，不重建/不覆盖；其内容以合成 ADM 演示/研究数据为主，仅作旧版参考与回归附录。**真实 IBM Rational DOORS 8.3/9.2 尚未接入**，DXL 模板与 PowerShell/任务计划导出代理未实机验证；旧 rc 的 DRAFT/原型不构成资格范围扩展。下方 rc1/rc2、旧 GTest/研究/资格材料均为历史组件说明，不覆盖上面的 r8 自管理默认口径。详见“关键边界”和“R4 后新增工作流”。

> [!IMPORTANT]
> **GitHub 协作与仓库范围（先读）**：Git 追踪的是 rc2 正式源码、测试、文档、可复现配置与小型冻结 demo/证据输入。**`release/**` 归档/解压副本、`node_modules/**`、`studio/dist/**`、`web/dist/**`、VSIX、`.vscode-test/**`、`scale_lab/build/**`、原始红队快照 `verification/**` 等不入库**：冻结离线包走 **GitHub Releases**（由维护者上传，当前尚未创建），指纹与步骤见 [docs/releases/README.md](docs/releases/README.md)。本仓库默认应建为**私有**；分支保护、邀请协作者与首次 push 见 [CONTRIBUTING.md](CONTRIBUTING.md)、[docs/operations/git-and-github-workflow.md](docs/operations/git-and-github-workflow.md)；目录地图、忽略/清理/重建见 [docs/operations/workspace-and-git.md](docs/operations/workspace-and-git.md)；漏洞/敏感数据见 [SECURITY.md](SECURITY.md)。
> 新 clone **没有** `release/**`、`studio/dist/**`、`web/dist/**` 或 VSIX：请按下方各组件 README 在本地 `npm ci && npm run build`（产物被忽略），或从维护者提供的 GitHub Releases/受控内部位置取得已冻结的离线包。下文部分历史/组件文档里指向 `release/...` 的路径是作者机冻结构建快照，只在本地有效；正式发布摘要以 [docs/releases/](docs/releases/README.md) 为准。许可为根 [LICENSE](LICENSE)（MIT，复制自 `vscode-extension/LICENSE`）；第三方组件汇总与待法务复核事项见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。


---

## 真实输入平台 Phase 1（v0.2.0-alpha，项目中心 + 真实 ingestion + 基线差异）

在原有离线演示/旗舰基础上，本分支新增**本地单用户真实输入服务** `platform/`：输入真实 CMake 工程与真实三层需求 CSV（TOP/HLR/LLR + links），经冻结的 `project_import` / `engine` / `hierarchy` 生成不可变、可激活/回滚的证据版本，按项目 SQLite + 文件制品持久化。前端为 `/` 的零依赖**项目中心**（`platform/console/`）和托管的既有**旗舰视图** `/studio/{pid}/index.html`。它不会写回 DOORS/源码，也不调用外部服务或模型。

```bash
# 1) 构建既有旗舰（生成被忽略的 studio/dist；同时 npm ci 安装依赖）
(cd studio && npm ci --no-audit --no-fund && npm run build)

# 2) 启动真实平台（仓库根执行；数据只写 .local/platform-data）
PYTHONPATH=platform python3 -m traceweave_platform serve \
  --host 127.0.0.1 --port 4320 \
  --data-dir .local/platform-data \
  --allow-source-root "$PWD/examples" \
  --studio-dist "$PWD/studio/dist"
```

- 打开 <http://127.0.0.1:4320/>：空环境没有预置 demo；新建项目 → 上传源码 zip（或白名单根内 `sourcePath`）→ 保存/校验四份需求快照（保留原始 UTF-8 BOM/CRLF 字节）→ 生成并等待就绪 → 人工「设为当前生效版本」→ 顶部 CTA 打开 `/studio/{pid}/index.html`。
- `evidence-revisions/{eid}/model?kind=base|extended|hierarchy` 下载模型；`/studio/{pid}/trace-model.json`、`trace-model.extended.json`、`hierarchy-model.json`/`hierarchy-demo.json` 始终映射该项目当前 active 证据。
- **只读基线差异**：`GET /api/projects/{pid}/evidence-revisions/{fromId}/diff/{toId}` 对同项目两个 ready 版本返回 `traceweave.baseline-diff/v1`（需求/链接/代码锚点新增、删除、字段级修改；`suspectCandidates` 仅为**未确认机器候选**，不是 invalid，不写回、不改变 active，也不写审计）。项目中心「证据模型版本」下方有「版本差异 · 基线对比」只读工作台；需要至少两个 ready 版本。契约与边界见 [platform/docs/DIFFING.md](platform/docs/DIFFING.md)。
- **覆盖与缺口多口径只读工作台（R4）**：`GET /api/projects/{pid}/evidence-revisions/{eid}/coverage`（`view=all|annotated|gaps|orphan-references|traceability-gaps`、`q/level/limit/offset`）从不可变 `trace-model.extended.json` 只读派生 `traceweave.coverage-workbench/v1`：LLR 标注覆盖（3/4 等仅表示有效 `@satisfies` 锚点，不代表验证通过）、声明缺口、独立且不计入需求的孤立引用、来自 `hierarchy.traceGaps` 的层间缺口（base-only 显示未提供而非零）、测试证据（未采集/不适用）。不提供单一质量分/合规率，不改 active/审计/制品；项目中心 ready 证据下有「覆盖与缺口」只读面板（服务端筛选/搜索/分页、锚点/孤立引用/层间缺口下钻、错误重试、XSS 安全渲染）。契约与截图见 [platform/docs/COVERAGE.md](platform/docs/COVERAGE.md)、[preview-console-coverage.png](platform/docs/preview-console-coverage.png)。
- **可复现审阅质量包（R6）**：`GET /api/projects/{pid}/evidence-revisions/{eid}/review-package[?compareTo={old_eid}]` 对同项目 ready 证据版本只读按需生成确定性 ZIP（`traceweave.review-package/v1`：只读/非认证 flags 的 `manifest.json`、移除 `codeContents` 的脱敏模型、BOM UTF-8 防公式注入 `traceability-matrix.csv`、自包含离线 `summary.html`、`README.txt`、`SHA256SUMS.txt`，可选 `audit-log.json`/`baseline-diff.json`）。同输入同字节，不写回、不改 active/审计、不缓存；项目中心每个 ready 证据卡下提供「审阅与交付」下载链接与可选对比基线下拉（排除自身）。**只读分析证据，非认证/非适航符合性报告/未签批/非电子签名，覆盖不等于验证**；细节见 [platform/docs/REVIEW-PACKAGE.md](platform/docs/REVIEW-PACKAGE.md)，可复现合成样例 `platform/docs/sample-review-package.zip`。
- **测试**：`PYTHONPATH=platform python3 -m unittest discover -s platform/tests -t platform -v`（合入安全加固、R6 与覆盖工作台 R4 后 **185 OK** = 原平台 96 + 安全审计 34 + R6 审阅质量包 24 + 覆盖工作台 31，使用 Fake ingestion、stdlib；已纳入 CI）与 `PYTHONPATH=platform python3 platform/tests/ingestion/test_ingestion.py`（**32 OK**，真实 CMake + Ninja；已纳入 CI）。项目中心 mock 浏览器检查 `node platform/console/tests/ui_check.mjs`（**172/172**，本地 Playwright，不在 CI 安装浏览器；新增 37 项覆盖与缺口工作台断言）；真实服务验收脚本见 [platform/tests/e2e/README.md](platform/tests/e2e/README.md)。
- **真实端到端实测（2026-12-22，本机 macOS arm64 / Python 3.14.6 / CMake 4.3.3 / Ninja 1.13.2）**：真实 `examples/cmake-adm`（`preset=adm-core`，zip 上传与白名单 `sourcePath` 各一项目）扫描纳入目标 1/1、translationUnits 8、headers 1、uniqueSourceFiles 9；真实 ADM 四份 CSV 计数 `4/8/12/25`，证据就绪汇总 `requirements 12 / covered 10 / gaps 2 / coveragePct 83.3 / validLocations 14 / orphanReferences 1 / totalAnnotations 15 / issues 1`、`demo:false`。基线来自用户提交：ADM 第一版 `FLIGHT-ACCEPTANCE-A`；省略 baseline 的 sourcePath 项目得到中性默认 `Imported snapshot`（非 `ADM-SYNTHETIC-*`）。对第二份仅修改 `SSY-LLR-003` 正文的 ADM 快照构建第二个 ready 版本并调用 diff：`requirementsChanged=1, totalChanges=1, suspectCandidateCount=3`，全部 `unconfirmed`，active/审计不变。另导入生成的 ACME 前缀 CMake 工程（ID 全为 `ACME-*`，基线 `ACME-B1`）：`3/1/2/33.3%/1/1/2/1`，模型输出无 `SSY`，三项目并存且重启后 active/模型哈希/审计保留。真实浏览器：项目中心空态/新建/详情/CTA/真实 diff（含旧新正文与 3 条未确认候选）及旗舰五导航/聚焦 `SSY-LLR-003`；**ACME 旗舰点「追溯工作台」动态默认选中 `ACME-SRS-001` 并显示 `Increment` / `src/engine.c` / `acme_next @satisfies ACME-SRS-001`，五视图正常、无「未找到 SSY-LLR-003」、无错误合成标签**；全部通过 **67/67**，console error 0、pageerror 0、外部请求 0；截图 `platform/docs/preview-e2e-{console,flagship,flagship-lineage,flagship-acme,flagship-acme-studio}.png`。
- **边界（不要夸大）**：Phase 1 是本地单用户工具，**无登录/认证/会话/RBAC/团队隔离**（`actor` 仅审计标签）、无 TLS/CSRF token/限流；SQLite 单库单进程（多服务进程共享 data-dir 不受支持）；除覆盖工作台的服务端过滤/分页外，无通用分页/全文搜索；无增量构建/删除/GC/DOORS 实时连接器；CMake scan 会执行导入工程的 CMake 脚本，**只对可信源码运行**，不是沙箱；机器候选仅基于两版显式关系与 title/text 变更，不是完整影响集，无人工处置/写回。既有旗舰已按 `model.demo` 条件化：`demo:true` 保留旧合成演示标签与 `SSY-LLR-003` 默认（原 demo QA **276/276** 仍通过）；`demo:false` 显示真实项目名/用户或中性基线、`当前项目快照 / 本地导入 · 非认证证据`，不再显示合成演示标签，默认目标从模型推导（有锚点优先、空模型显示明确空态），需求 ID 前缀/代码 token/聚焦示例不再依赖 `SSY-LLR-`。独立「导入项目」离线 onboarding 示例页仍是内置示例且明确标注。完整 API、数据目录与限制见 [platform/README.md](platform/README.md)。

---

## 当前能运行看什么

**当前内网试用首选归档（rc2 已定稿冻结、current）**：发布资产 `release/ssy-traceweave-0.1.0-rc2.zip`（**49,775,340 B**，SHA-256 `e88e72af3e9202a427ee327fa18543bd5728cc8b789d426f44dfb2cebe68e8fb`；备选 tar.gz **49,337,779 B**，SHA-256 `38687524b3ce313e9e9153b66f93f0d2f96314892d17ae59c6a08827de298fe0`；`builtAtUtc 2026-12-17T08:56:45Z`）。**GitHub 仓库不提交 release 归档**；获取、上传与校验见 [docs/releases/README.md](docs/releases/README.md) 与 [v0.1.0-rc2 发布摘要](docs/releases/v0.1.0-rc2.md)（作者机校验原件 `release/README.md`、`release/LATEST.json` 为本地忽略文件）。rc2 离线指南：[根 rc2 副本](DEPLOYMENT-AND-USAGE-GUIDE-rc2.html)（**1,411,699 B**，SHA-256 `f6f8e42782a94cafff70b39ecb59ba503aaba674711f36c1c8597d381bcaef32`，字节与包内 rc2 指南相同）；可重建源与说明见 [deployment-guide/README.md](deployment-guide/README.md)。**rc2 自检：干净解压后 9/9 套件 590 项通过 + 1 项环境相关自动 SKIP、0 失败；浏览器冒烟 17/17。**

**历史冻结（rc1，仍可下载，不重建/不覆盖）**：历史发布资产 `release/ssy-traceweave-0.1.0-rc1.zip`（48,518,411 B，SHA-256 `756347d0aed7a6ca9935b4462f888a99b0b5169fbb979a13878e9e9f617d42e2`）；tar.gz 48,096,062 B，SHA-256 `3373aa480c830c869e3246eee178ab3a9f9b3fd712dfae3dc39b307b918bb508`；`builtAtUtc 2026-12-17T08:19:38Z`；指南 1,375,862 B，SHA-256 `ab8685a45abf732609ce36347faba1a3d870c0f73951212c77dc4c82e2261bdd`（获取与校验见 [docs/releases/v0.1.0-rc1.md](docs/releases/v0.1.0-rc1.md)；作者机历史原件 `release/history/rc1/README.md` 本地保留、不入库；根旧 [DEPLOYMENT-AND-USAGE-GUIDE.html](DEPLOYMENT-AND-USAGE-GUIDE.html) 仍为 rc1 历史指南，不是 rc2）。

### 1. 历史 rc2 旗舰离线界面（合成 ADM 参考，非自管理默认）

现行旗舰是 `studio/**` 的 **Quiet Precision** 浅色工作台（**rc2 当前**；五导航：总览 / 追溯工作台 / 覆盖与缺口 / 证据报告 / **聚焦追溯** +「导入项目」；rc1 的旧「需求全景」四列 24 节点图已撤下）：

```bash
# 在仓库根目录，本地静态服务；无后端、无业务 API
python3 -m http.server 4319 --bind 127.0.0.1 --directory studio/dist
# 打开 http://127.0.0.1:4319/ ；也可直接打开 studio/dist/index.html（离线回退内嵌快照）
```

- 展示最终冻结模型 `engine/build/demo/trace-model.json`（SHA-256 `524f4012…716e39`，`demo:true`，`generatedAt 2026-12-17T04:53:14Z`）：**12 条 LLR、10 条已建立代码锚点、2 条缺口（`SSY-LLR-008` 看门狗、`SSY-LLR-009` CRC）、14 个有效代码锚点、1 条孤立引用（`SSY-LLR-099` → `src/adm_health.c:42`）、15 条标注、声明覆盖率 83.3%**。
- 独立 Chromium QA **276/276** 通过（**rc2 最终**，`generatedAt 2026-12-17T08:41:30.742Z`；failed 0、consoleErrors 0；rc1 历史 247/247、R4 四视图 121/121）；证据与限制见 [studio/README.md](studio/README.md)、`studio/qa-artifacts/`。第五导航 **「聚焦追溯」** 采用检索优先 + 焦点局部证据链/分页（不铺全量节点连线）；**6,000 条合成需求**压测（600 TOP / 1,800 HLR / 3,600 LLR、14,559 links、5,208 代码位置）QA S 32/32，参考指标 boot 477 ms / search 15 ms / hubSelect 22 ms / DOM 603（同 dist；指南记录首次 run 474/29/31；单机波动非 SLA）。**6k 为合成/本机专项口径，不代表真实项目规模或 SLA；大夹具不随 dist/包，demo dist 仍 24 条小模型。**
- 用户试用/复测记录 [docs/usability/user-trial-report.md](docs/usability/user-trial-report.md)（431 行）是 **rc1 历史报告**（含证据；部分开放/部分修复，Safari 打印 Partially Fixed），**不可当作 rc2 Safari 已验证**；rc2 自动化 QA/冒烟仅无头 Chromium，Safari rc2 真实复测尚未形成最终结论。试用/自动断言不是认证级可用性/无障碍结论。
- **当前无全站深色主题切换**；仅代码证据区是深色只读工作表面。未做完整 Lighthouse/axe 或真实用户研究，不宣称 WCAG 全量符合。
- 同目录 `dist/trace-model.json` 与模型可替换；静态前端不直连 DOORS，也没有服务端逻辑。

### 2. 备选功能基线 `web/**`

```bash
python3 -m http.server 4173 --bind 127.0.0.1 --directory web/dist
# 打开 http://127.0.0.1:4173/
```

独立的浅色功能验证基线（与旗舰 `studio/**` 分开），QA **30/30** 项通过；详见 [web/README.md](web/README.md)。两者是同一模型的两套只读前端，不是两套规则/数据源。

### 3. VS Code 只读薄壳（可安装 VSIX）

```bash
code --install-extension "$(pwd)/vscode-extension/dist/ssy-traceweave-shell-0.1.0.vsix"
# 命令面板执行 "SSY TraceWeave: 打开合成演示工作区"；或打开 vscode-extension/demo-workspace
```

- VSIX 约 1.88 MB、27 个归档条目，SHA-256 `720e1a78…2cee1`；已用 VS Code 1.151.0 CLI 在全新 profile **真实安装成功**，单测 **24/24**、真实 extension-host 集成 **18/18**；详见 [vscode-extension/README.md](vscode-extension/README.md)、[verification/SUMMARY.md](vscode-extension/verification/SUMMARY.md)。
- 只读 canonical JSON 展示 `@satisfies` 的 CodeLens/需求卡片/Hover/DocumentLink/状态栏；**不连 DOORS/Doxygen、不重新解析或计算缺口**。它是可选薄壳，不是主验收前端。
- 注意：扩展自带 `demo-workspace/.traceweave/trace-model.json` 是较早演示副本（SHA `2edd708a…`，与引擎最终模型仅 `generatedAt` 不同，其余字段完全一致，单测断言并允许这一时间差）；要看最新冻结演示请用旗舰/`web` 或把 `traceweave.modelPath` 指向 `engine/build/demo/trace-model.json`（最终模型 `524f4012…`）。扩展自身只认模型结构，不依赖某个哈希。

### 4. 离线引擎 CLI 与合成 ADM 演示

纯 Python ≥3.10 标准库、无需安装/联网/交互；开发与实测用 Python 3.14.6。仓库根执行：

```bash
PYTHONPATH=engine python3 -m traceweave_engine --version
PYTHONPATH=engine python3 -m traceweave_engine verify --model engine/build/demo/trace-model.json

# 从合成 ADM 工作区重建（仅显式 --demo 才写入 demo:true）
PYTHONPATH=engine python3 -m traceweave_engine build \
  --workspace examples/air-data-monitor --config engine/demo/adm.traceweave.json \
  --out /tmp/trace-model.json --demo

# 导出追溯矩阵 CSV（UTF-8 BOM/RFC4180）与自包含离线审计 HTML
PYTHONPATH=engine python3 -m traceweave_engine export-csv --model /tmp/trace-model.json --out /tmp/trace-matrix.csv
PYTHONPATH=engine python3 -m traceweave_engine export-html --model /tmp/trace-model.json --out /tmp/audit-summary.html

# 自动生成 Doxygen 1.18+ 原生 @requirement 需求目录（独立纯注释 .dox，含缺口，不改业务源码）
PYTHONPATH=engine python3 -m traceweave_engine generate-doxygen-catalog \
  --snapshot examples/air-data-monitor/requirements/LLR_Snapshot.doors.csv --out /tmp/requirements.dox

# 可选 GTest 测试追溯域（已接入 engine；仍是候选声明+执行事实，不是“已验证”）
PYTHONPATH=engine python3 -m traceweave_engine report-gtest \
  --model engine/build/gtest-demo/trace-model.json --out /tmp/gtest-report.md
```

- 最终重跑与 [expected-trace.json](examples/air-data-monitor/expected-trace.json) 逐项差异 0；生成目录 12 条（含两条 gap），与独立生成器逐字节一致；README/字段/限制见 [engine/README.md](engine/README.md)（终态 299 tests）。
- Doxygen 原生 1.18.0 解析与独立 XML 桥不在主引擎默认流水线内自动运行，详见 [docs/proposal/02-doxygen-integration.md](docs/proposal/02-doxygen-integration.md) 与 [bridges/doxygen_xml/README.md](bridges/doxygen_xml/README.md)。

---

## 最终实测数字（按交付终态）

| 领域 | 最终结果 | 证据 |
|---|---|---|
| 离线引擎（R4 冻结） | **299 个 stdlib tests OK** = v1 117 + 红队回归 23 + GTest 可选域 159；合成 ADM 差异 0；模型 SHA-256 `524f4012…716e39`、`generatedAt 2026-12-17T04:53:14Z` | [engine/README.md](engine/README.md)、`engine/build/demo/` |
| 独立红队验证 | 最终 **R4 核心验收范围通过，RT-01..08 全 Closed，无开放发现**；R1 曾发现 HIGH 普通语句误锚（缺口静默变 covered）及 CSV 公式注入/NaN/超长整数/symlink/NUL 等，修复经 R2–R4 独立复测关闭；报告 SHA-256 `30c5fb12c…f634d`（232 行） | [docs/verification/evidence-redteam-report.md](docs/verification/evidence-redteam-report.md)、`verification/redteam/**`、`engine/README.md` §8.1 |
| Doxygen 原生能力（实测） | Doxygen 1.18.0（macOS 26.3 arm64 官方构建）原生 `@requirement/@satisfies/@verifies`；独立 5 条合成 lab 自动生成目录后 rc=0、告警 0、1 条 `<satisfiedby>`/4 条缺口；1.9.8 无原生能力且会**静默忽略**原生目录 | [docs/proposal/02-doxygen-integration.md](docs/proposal/02-doxygen-integration.md)、`doxygen/lab-require/` |
| 独立 Doxygen XML 桥 | `bridges/doxygen_xml` **27 tests 通过**；真实重跑 ADM：native **13 valid vs direct 14**（缺 `adm_alert_update` 的 `SSY-LLR-011` 一条边），对账 11 match/1 mismatch；**主 engine `verify` 对桥模型仍 rc1**（`doxygen:satisfies`/可空注释行号需适配 profile），未接主流水线 | [bridges/doxygen_xml/README.md](bridges/doxygen_xml/README.md)、`bridges/doxygen_xml/models/` |
| GTest 测试追溯 | engine 可选域 **159 tests**（总 299）已读真实四份 GTest 1.18.0 XML/manifest/注册清单；上游研究原型 **28 tests**；仍全部 `candidate-unapproved` 候选验证声明，执行状态不叫 verified；未接 Web/真实 CI/DOORS、无批准流/TTL/重试/`coverageRuns` | [docs/proposal/05-test-traceability.md](docs/proposal/05-test-traceability.md)、`engine/README.md` §11、`research/gtest/` |
| 旗舰 / 备选 / 薄壳 | rc2 旗舰 `studio/**` **276/276**（rc2 generatedAt 08:41:30.742Z；rc1 历史 247/247、R4 四视图 121/121）；web 功能基线 **30/30**；VSIX 真实安装成功、unit **24/24**、integration **18/18** | [studio/README.md](studio/README.md)、[web/README.md](web/README.md)、[vscode-extension/README.md](vscode-extension/README.md) |
| DOORS 侧（仍未实机） | DXL 参考模板未在真实 DOORS 编译/加载/运行；rc1 的 `doors` 套件 **44 tests** 通过（R4 时 25），仅证明 `doors-csv-v1` 合成 CSV 校验与静态断言，不代表 DXL/真实 Windows 行为，不是 DOORS 实机验收 | [docs/proposal/01-doors-integration.md](docs/proposal/01-doors-integration.md)、[doors/README.md](doors/README.md) |
| DO-330 材料包（最终 R4 回填） | `docs/qualification/**` **13 份 Markdown 文档 + 1 个只读自检脚本**（另有矩阵 CSV/examples）；需求矩阵 **44 条唯一 `TW-*` 需求**：`DEV_CANDIDATE_PASS 21 + DEV_VERIFIED_REDTEAM_CLOSED 7`（开发候选证据合计 **28**）、`PARTIAL_DEV_ONLY 5`、`NOT_VERIFIED 7`、`NOT_IMPLEMENTED 4`、`FAIL_OPEN 0`；自检 exit 0，新增 `10-r4-final-verification-closure.md` 保留 R1→R4 缺陷闭环（新增 `TW-SAF-011` FIFO/socket closed；`TW-FUN-018` GTest 域未经红队独立领域审查仍 `NOT_VERIFIED`）。**全部 DRAFT/TEMPLATE/EXAMPLE，未评审/未签批、未获正式资格或任何 TQL、非资格证据**；7 条 redteam closed 是开发候选证据，不等于正式资格独立验证 | [docs/qualification/README.md](docs/qualification/README.md)、[10-r4-final-verification-closure.md](docs/qualification/10-r4-final-verification-closure.md) |

> 红队“通过”只指最终 R4 冻结快照在其声明的核心验收范围内可验收，不是需求正确性、适航无缺陷或认证；R1 的高危发现与修复复测历史保留于报告，不因最终通过而隐去。完整残余边界见报告 §6。

---

## R4 后新增工作流（rc1 引入，rc2 当前沿用；不改变 R4 冻结事实、不构成工具资格扩展）

以下能力在 **`ssy-traceweave-0.1.0-rc1`（历史冻结，`builtAtUtc 2026-12-17T08:19:38Z`）中引入，并由当前首选 `ssy-traceweave-0.1.0-rc2`（`builtAtUtc 2026-12-17T08:56:45Z`）沿用**。它们不修改 R4 冻结引擎基线与模型（仍 299 tests、`524f4012…`），也不扩展 DO-330 资格基线或授予资格——**全部仍 DRAFT/原型/候选，未鉴定**。rc2 `supersedes rc1 for new trials`；rc1 immutable 仍可下载，不是“当前唯一”。

| 新增工作流 | 已交付/实测 | 边界 |
|---|---|---|
| **CMake 项目导入** `project_import/**`（提案 06 的输入侧） | **26 tests**；真实 CMake configure 读取 File API，按所选 preset 的编译配置确定 targets/纳入与排除源码，在隔离 stage 调冻结 engine 生成证据；三套合成 preset 实测，配置不同证据范围不同不合并 | 实测仅本机 macOS + CMake 4.3.3 + Ninja 1.13.2 的合成 ADM；不执行任意不可信构建、不替代编译器/正式 build evidence；未验证 Windows/其它生成器/真实项目 |
| **DOORS 交接 / Onboarding** `onboarding/**`（提案 06） | **29 tests**；读完项目后分流四类对账：已匹配/DOORS 需求缺口/代码未知引用/未标注源码；只对人工判定的“真新增候选”导出《待回填 DOORS 的候选补录建议清单》（`PROPOSED_NOT_APPROVED`，默认零候选） | **不是向 DOORS 导入/写入，不自动创建/修改/审批需求，不是可导入 DOORS 文件**；没有真实 DOORS 对接；未知引用必须人工判定，不自动猜笔误/新需求 |
| **三层需求与层级追溯** `hierarchy/**` | **78 tests**；在 R4 base 上叠加只读 `hierarchy` overlay：合成 **TOP 4 / HLR 8 / LLR 12（24 节点、3 层、25 条 trace links）**；TOP/HLR 只来自各自显式 nine-column 快照，层间 links 只来自受控 `doors-trace-links-v1` 导出，LLR 原 12 条与 `@satisfies` base 不改 | 合成演示，只验证 24 节点规模，**不支撑 5k–6k 规模**；不按 ID 相似自动补边；未连真实 DOORS trace links；新层级不是对 R4 模型/资格范围的改写 |
| **DOORS 快照自动同步原型** `doors_sync/**`（提案 08） | **48 tests**（Python 协议/状态机/幂等验收/审计）；离线 Sync Coordinator 写 `queue/` 异步请求（立即/定时同一队列），Windows 导出代理回写 `inbox/`，watcher 校验哈希/CSV/全模块后 `verified/staged`；**只有有权限审阅人 `activate` 才成为 active**，旧 active 不自动替换 | 实测仅合成协议层；`doors_sync/windows/**` 与 `doors.exe -batch`/PowerShell/任务计划为 **`TEMPLATE_UNVERIFIED`**，未在真实 Windows/DOORS 8.3/9.2 执行；不是实时/直连，不认证来源/不可抵赖；`CURRENT` 仅显式 working-preview 不成 active |
| **其他** | rc2 归档自检 **9/9 套件 590 项通过 + 1 项环境相关自动 SKIP、0 失败、浏览器冒烟 17/17**；rc2 旗舰 **QA 276/276**（rc1 历史 247/247、浏览器 15/15）；`doors` 套件 **44 tests**（仍仅模板/校验合成与静态，非实机）；用户试用报告 431 行为 **rc1 历史**（rc2 Safari 真实复测尚未形成最终结论；rc2 只有 Chromium/6k 合成实测） | 自动断言/试用/6k 合成基准不等同完整 WCAG、真实用户研究、真实项目 SLA 或适航证据；所有新功能仍是开发候选，不计入 R4 红队结论，也未获正式资格延伸 |

**rc1/rc2 版本边界**：`0.1.0-rc2` 是当前内网试用候选（`final-frozen-deliverable`、`current:true`、`deliverable:true`、`supersedesForNewTrials: 0.1.0-rc1`）；`0.1.0-rc1` 为历史冻结仍可下载（`current:false`、immutable；归档/哈希原样保留，`release/history/rc1/` 有历史快照）。两者均定稿后不重建/不覆盖；后续任何修改另起 rc3+。rc2 的 6k 合成规模验证不等于真实项目 SLA；Safari rc2 真实复测待补。

---

## 关键边界（请先读）

1. **合成演示，不是适航证据。** 固定 ADM 数字（12/10/2/14/1/15/83.3%）由合成数据和 TraceWeave 解析契约产出；所有界面与导出常驻合成演示标识（`demo:true`）。`coveragePct` 只是“有至少一个有效 `@satisfies` 代码锚点的 LLR 占比”，不是验证覆盖率或符合性结论。
2. **真实 DOORS 8.3/9.2 未接入。** 不直读数据库/抓包，推荐路线是受控 Windows 导出站 + 低权限账户 + `doors.exe -batch` 只读 DXL → 冻结 `doors-csv-v1` → 单向摆渡；具体 DXL API、BOM、动态属性、基线加载、权限/补丁行为必须现场验收。
3. **Doxygen 原生是实测但范围有限。** 仅 macOS 26.3 arm64 上实测 1.18.0 与 1.9.8；不外推 Windows/Linux、1.8.x/1.17.x 或最低版本。原生 1.18 每条 `@satisfies` 只认一个 ID（逗号/空格后第二 ID 静默丢失；逗号多 ID 是合成 ADM 自研扫描器契约，不是原生行为）；同名 ALIASES 会静默覆盖内建；旧版只能显式降级。独立 XML 桥尚未被主 engine 接收。
4. **GTest 只是测试框架。** 测试通过仅某次运行的执行事实；XML/注册清单有过滤、跳过、禁用、重复等陷阱（见 05），且 Doxygen 原生 `@verifies` 静态关系（GTest 本身并无验证标签语义）不等于运行时验证。engine 的测试域不执行测试、不验证二进制/commit 真实性，未接 Web/真实 CI/DOORS；关系为候选、未获批准。工具/框架不自动获得或豁免资质，由申请人/PSAC/QA/局方按用途判定。
5. **工具未鉴定。** 未获 DO-330/ED-215 资格或任何 TQL；`docs/qualification/**` 是 DRAFT/TEMPLATE 材料底稿（44 条需求中开发候选证据 28、PARTIAL 5、NOT_VERIFIED 7、NOT_IMPLEMENTED 4、FAIL_OPEN 0），不是批准记录或资格通过率；独立红队 7 条关闭仅属开发候选证据，不等于正式资格独立验证。TraceWeave 不替代需求评审、验证、局方审查，不产生符合性判定。
6. **界面与环境边界。** 旗舰为浅色 Quiet Precision，**无全站深色切换**；只有代码证据区为深色表面。前端全静态、无 CDN/遥测/外部字体；目标 Windows/Linux 浏览器/CI、真实项目规模性能与真实 DOORS/DXL 尚未实测。VSIX 为私有原型，未上架 Marketplace/签名。

---

## 文档地图

| 文档 | 内容 |
|---|---|
| [docs/proposal/00-technical-proposal.md](docs/proposal/00-technical-proposal.md) | **主评审入口**：执行摘要、最终交付事实、决策取舍、架构与数据流、canonical 契约、Doxygen/GTest/独立桥状态、实测 vs 待验证、路线图与风险 |
| [docs/proposal/01-doors-integration.md](docs/proposal/01-doors-integration.md) | DOORS Classic 8.3/9.2 离线集成：客户端/服务器、只读 DXL 桥、`doors-csv-v1`、基线/权限/单向摆渡、RIF/ReqIF 版本陷阱与现场验收清单（模板未实测） |
| [docs/proposal/02-doxygen-integration.md](docs/proposal/02-doxygen-integration.md) | Doxygen 1.18.0 原生需求追溯、1.9.8 对照、自动需求目录生成器、XML/refid/多 ID/转义/失败实测与降级边界 |
| [docs/proposal/03-architecture.md](docs/proposal/03-architecture.md) | 架构详稿：方案比较、部署/非功能、身份与契约、权威边界、验证测试扩展、分期与风险 |
| [docs/proposal/04-assurance.md](docs/proposal/04-assurance.md) | 适航合规与安全：Level C 定位、L1/L2/L3 三层结论、工具资格、人员/变更控制、证据完整性、离线 Web 安全与局方验收 |
| [docs/proposal/05-test-traceability.md](docs/proposal/05-test-traceability.md) | GTest v1.18.0 实测 XML 语义、Doxygen `@verifies` 伪函数、注册清单/运行对账、`tests`/`testCases`/`testRuns` 契约与限制 |
| [docs/proposal/06-project-import-and-doors-handoff.md](docs/proposal/06-project-import-and-doors-handoff.md) | R4 后新增：CMake 项目导入后的 DOORS 工作流与信息架构（四类对账、逐条人工判定、仅评审候选补录建议、不自动写 DOORS）；配套 [onboarding/README.md](onboarding/README.md)、[project_import/README.md](project_import/README.md) |
| [docs/proposal/08-automated-doors-snapshot-sync.md](docs/proposal/08-automated-doors-snapshot-sync.md) | R4 后新增：DOORS 快照异步请求队列 + 导出代理 + staged 不自动 active 的同步原型/设计；配套 [doors_sync/README.md](doors_sync/README.md)（48 tests，Windows 模板未实测） |
| [docs/usability/user-trial-report.md](docs/usability/user-trial-report.md) | 独立用户试用/复测报告（431 行，含证据）：rc1 构建定向复测；仍开放若干可用性问题，不等同认证级评估 |
| [DEPLOYMENT-AND-USAGE-GUIDE-rc2.html](DEPLOYMENT-AND-USAGE-GUIDE-rc2.html)（根 rc2 自包含指南；源与重建见 [deployment-guide/README.md](deployment-guide/README.md)） / [根旧 rc1 历史指南](DEPLOYMENT-AND-USAGE-GUIDE.html) | 最新离线部署与使用指南（**rc2** edition，1,411,699 B，SHA `f6f8e427…`，自包含可打印）；历史 rc1 指南保留为根旧文件与 `deployment-guide/` 源（只读副本/预览为本地生成，不入库）。发布可读摘要 [docs/releases/v0.1.0-rc2.md](docs/releases/v0.1.0-rc2.md)、[docs/releases/README.md](docs/releases/README.md)：**当前 rc2 final-frozen current；rc1 历史冻结仍可下载；归档走 GitHub Releases，不入 Git** |
| [docs/qualification/README.md](docs/qualification/README.md) | DO-330/ED-215 可裁剪工具资格材料包（**DRAFT/TEMPLATE**；13 Markdown + 自检脚本、44 条需求终态：开发候选 28 / PARTIAL 5 / NOT_VERIFIED 7 / NOT_IMPLEMENTED 4 / FAIL_OPEN 0；未获正式资格或 TQL；含 [R4 关闭史](docs/qualification/10-r4-final-verification-closure.md)） |
| [docs/verification/evidence-redteam-report.md](docs/verification/evidence-redteam-report.md) | 独立红队四阶段最终报告（R4）：R1 HIGH/MEDIUM/LOW 发现、修复、R4 复测关闭、残余边界；[doxygen-xml-adapter-notes.md](docs/verification/doxygen-xml-adapter-notes.md) 为桥适配记录 |
| [docs/design/ux-research-and-redesign-brief.md](docs/design/ux-research-and-redesign-brief.md) | Quiet Precision 设计依据与重设计 brief；说明深色/星图旧案退出与可读性目标 |
| [docs/design/scalable-trace-navigation.md](docs/design/scalable-trace-navigation.md) / [scale_lab/README.md](scale_lab/README.md) | rc2 可扩展“聚焦追溯”设计依据（75,045 B，SHA `3d86ecac…`）与 6k 合成规模实验/精简基准说明（28,766 B，SHA `8041f584…`）；6k 大夹具不随包，基准为合成/本机专项非 SLA |
| [docs/research/README.md](docs/research/README.md) / [requirements-platform-benchmark.md](docs/research/requirements-platform-benchmark.md) | 2026-12-22 竞品桌面研究：DOORS Next、Jama Connect、Polarion ALM、Perforce ALM、Codebeamer、Visure、StrictDoc、Doorstop、sphinx-needs；来源分层与调研限制见索引，后续落地与 backlog 见 [2026-12-22 早晨交接报告](docs/operations/night-delivery-2026-12-22.md) |
| [docs/operations/subagent-delivery-report.md](docs/operations/subagent-delivery-report.md) | 一次子智能体交付异常的只读取证/复盘（传输投递不确定性，不是本平台架构） |
| [engine/README.md](engine/README.md) / [doors/README.md](doors/README.md) / [doxygen/README.md](doxygen/README.md) / [bridges/doxygen_xml/README.md](bridges/doxygen_xml/README.md) / [hierarchy/README.md](hierarchy/README.md) | 引擎 R4 终态（299 tests、CLI/契约/GTest §11）、DOORS 模板状态、Doxygen 实测/生成器、独立 XML 桥（27 tests、engine verify rc1）、R4 后三层需求后端（78 tests，TOP4/HLR8/LLR12 合成） |
| [studio/README.md](studio/README.md) / [web/README.md](web/README.md) / [vscode-extension/README.md](vscode-extension/README.md) | 三个客户端的运行/构建/验收边界；`research/gtest/README.md` 为测试追溯研究原型与 28 tests |

**一句话记住边界：声明的归声明，执行的归执行，判定的归有权限的人。** 本仓库证明的是离线证据索引的技术可行性与可复核性，不是任何航电软件或工具已获适航批准。

---

## 许可证与第三方声明

- 根 [LICENSE](LICENSE) 为 MIT License，逐字节复制自 `vscode-extension/LICENSE`（`Copyright (c) 2026 SSY TraceWeave local prototype contributors`），只覆盖项目贡献者原创内容；其统一适用范围待源所有者与法务复核。
- 第三方组件/工具与许可标识汇总见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与打包模板 [`packaging/templates/THIRD-PARTY-NOTICES.md`](packaging/templates/THIRD-PARTY-NOTICES.md)。React/ReactDOM/scheduler 为 MIT；内联 `dist` 中保留第三方许可全文的义务及完整 NOTICE **尚待法务复核，当前不声明已完成合规审查**。未引入其他许可证。
- 协作与贡献默认按 [CONTRIBUTING.md](CONTRIBUTING.md)；提交前请确认 [SECURITY.md](SECURITY.md) 的秘密/真实数据边界。公开仓库前必须完成法务和数据所有者批准。
