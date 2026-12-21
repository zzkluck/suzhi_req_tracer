# SSY TraceWeave 早晨交接报告（2026-12-22）

> 范围：2026-12-22 凌晨的 SSY TraceWeave 夜间交付。写作时 `main` 为 `56aea5addc55e7f0699c6b9829aaca0e862ab6fc`；本报告从该提交的 `docs/night-delivery` 分支交付，等待 lead 审阅合并。
> 口径：下文“已验证/实测”只指对应报告记录的范围；这是 Phase 1（`v0.2.0-alpha`）本地单用户原型，不是认证、适航符合性或生产安全背书。`R1`–`R10` 指竞品调研报告的建议编号，不是历史冻结引擎的 R4。

## 1. 早晨 30 秒结论

- **夜间七个 PR 已合入 `main`**：[#17](https://github.com/zzkluck/suzhi_req_tracer/pull/17) CI 稳定、[#19](https://github.com/zzkluck/suzhi_req_tracer/pull/19) 调研、[#21](https://github.com/zzkluck/suzhi_req_tracer/pull/21) 真实输入平台、[#22](https://github.com/zzkluck/suzhi_req_tracer/pull/22) 安全加固、[#23](https://github.com/zzkluck/suzhi_req_tracer/pull/23) 可复现审阅包、[#24](https://github.com/zzkluck/suzhi_req_tracer/pull/24) 独立最终验收、[#25](https://github.com/zzkluck/suzhi_req_tracer/pull/25) 覆盖与缺口工作台。
- **最新 `main` CI 为绿**：GitHub Actions [run 50875443776](https://github.com/zzkluck/suzhi_req_tracer/actions/runs/50875443776) 对 `56aea5addc55e7f0699c6b9829aaca0e862ab6fc` 为 `success`，4/4 jobs：`python-core (Python 3.12)` 与 `frontend-build (studio / web / vscode-extension, Node 22)`。运行日志实际出现 `Ran 185 tests`（平台全套）和 `Ran 32 tests`（真实 ingestion）；VS Code 扩展单测 24 项也在 CI 中。
- **现在能做什么**：在本机项目中心走真实 CMake 工程扫描 → 四份需求 CSV → 构建/激活不可变证据版本 → 只读基线差异 → 多口径覆盖与缺口视图 → 下载可复现审阅 ZIP（可带基线对比）。旗舰前端按 `model.demo` 区分合成演示与真实输入。
- **先读哪些原件**：[根 README](../../README.md) 给出运行入口与最新摘要；[平台 README](../../platform/README.md) 是 API/数据/边界主文档；[独立最终验收报告](../../platform/docs/FINAL-ACCEPTANCE-2026-12-22.md) 记录在 `9971f1a` 上逐项实跑；[安全审计](../../platform/docs/SECURITY-AUDIT-2026-12-22.md)、[覆盖工作台](../../platform/docs/COVERAGE.md)、[审阅质量包](../../platform/docs/REVIEW-PACKAGE.md) 给专项契约与限制。
- **不要误读**：`#24` 是 `#25` 合入前的独立验收快照；`#25` 合入后当前计数为平台 185、ingestion 32、项目中心 UI 172。`release/**` 的 rc1 历史冻结、rc2 当前冻结候选及发布摘要均未改动；本报告不是新资格或新候选发布。

## 2. 醒来怎么打开、怎么干净启动

**A. 夜间本机演示可能仍在运行**（写作时只读 `/api/health` 返回 `status:ok, version:0.2.0-alpha`，`/api/projects` 列出三个有 active 证据的项目）：

- 浏览器打开 <http://127.0.0.1:4320/>。该实例使用忽略目录 `.local/demo-data`，预载 `ADM Real Input Acceptance`、`ADM Source Path Acceptance`、`ACME Flight Controller Acceptance` 三个**合成验收项目**。它们由同一条真实平台流水线产生，使用仓库受控样例/生成工程，不是真实客户数据，也不构成适航证据。
- 若要停夜间演示：先确认 `.local/platform-demo.pid` 存在，再执行 `kill "$(cat .local/platform-demo.pid)"`；不要 kill 不属于该 pid 文件的进程。`kill` 默认发 TERM，不需要也不应强杀其它服务。

**B. 干净启动一份自己的实例**（仓库根；`.local/**`、`studio/node_modules`、`studio/dist` 均被忽略，不入 Git）：

```bash
# 首次或重建：生成被忽略的 studio/dist，同时安装锁定前端依赖
(cd studio && npm ci --no-audit --no-fund && npm run build)

# 项目中心 + 真实后端；空目录时没有预置项目
PYTHONPATH=platform python3 -m traceweave_platform serve \
  --host 127.0.0.1 --port 4320 \
  --data-dir .local/platform-data \
  --allow-source-root "$PWD/examples" \
  --studio-dist "$PWD/studio/dist"
```

- 若夜间演示仍占 4320，把 `--port` 改为空闲端口（如 `4321`）。想要全新空态，用新的空 `--data-dir`（如 `.local/platform-data-clean`）或删掉自己刚建的本地测试数据目录；不要动 `.local/demo-data` 后再把它当成冻结证据。未构建 `studio/dist` 时 `/studio/{pid}/index.html` 会返回友好 409/503，先跑上面的构建。
- 在 `/` 项目中心：**新建项目 → 上传源码 zip 或白名单根内 `sourcePath` → 提交 TOP/HLR/LLR/links 四份原始 CSV → 生成证据并等待 ready → 「设为当前生效版本」→ 打开旗舰 CTA**。已有默认 `examples/cmake-adm` 可用；`--allow-source-root "$PWD/examples"` 只放开该目录，未给该参数时只能上传归档。
- 项目详情每个 ready 证据卡可看「版本差异 · 基线对比」「审阅与交付（下载审阅质量包 ZIP / 可选对比基线）」「覆盖与缺口」；需要至少两个 ready 版本才有非零差异/带基线 diff 的对比包（单版本仍可下载不含 diff 的审阅包）。激活后 `status` 仍显示 `ready`，以 `active` 指针与 `isActive` 区分；再次激活旧 ready 证据即回滚。
- 只读 API 速查：`GET /api/projects/{pid}/evidence-revisions/{eid}/coverage`（`view=all|annotated|gaps|orphan-references|traceability-gaps`、`q/level/limit/offset`）；`GET /api/projects/{pid}/evidence-revisions/{fromId}/diff/{toId}`；`GET /api/projects/{pid}/evidence-revisions/{eid}/review-package[?compareTo={old_eid}]`。完整契约见 [平台 README §3](../../platform/README.md)。

**C. 复核命令**（根目录；不要把 ingestion 套件写成 `-t platform`，它没有 `tests/ingestion/__init__.py`）：

```bash
PYTHONPATH=platform python3 -m unittest discover -s platform/tests -t platform -q  # 当前 185
PYTHONPATH=platform python3 platform/tests/ingestion/test_ingestion.py -q          # 当前 32；真实 CMake+Ninja
node platform/console/tests/ui_check.mjs                                          # 当前 172/172；本地 Playwright+mock 后端
```

真实后端/浏览器的本地手动验收脚本说明见 [platform/tests/e2e/README.md](../../platform/tests/e2e/README.md)；R6 黑盒脚本为 [review_package_acceptance.py](../../platform/tests/e2e/review_package_acceptance.py) 与 [review_package_acceptance.mjs](../../platform/tests/e2e/review_package_acceptance.mjs)，用法在各自文件头。它们需要已运行的真实服务（`.mjs` 及浏览器验收还需本机 Chromium），不在默认 `unittest discover` 或 GitHub CI 中自动跑。

## 3. 今晚合入了什么

| PR / `main` 提交 | 内容 | 实际价值、改动与注意 |
|---|---|---|
| [#17](https://github.com/zzkluck/suzhi_req_tracer/pull/17) · `95a6c32` | CI 稳定与依赖更新降噪 | 修复过时扩展单测（副本与最终模型仅 `generatedAt` 不同，改为解析后除该字段完整断言），本地 **24/24**；扩展 `frontend-build` 现实际跑 `typecheck + build + test:unit`。三个官方 Actions 升至 `checkout/setup-python/setup-node@v7`。Dependabot 按生态分组 minor/patch 并忽略 semver-major（安全更新按 Dependabot 机制仍可提出），旧失败联动项已逐项 triage，未宣称全部关闭。 |
| [#19](https://github.com/zzkluck/suzhi_req_tracer/pull/19) · `a6b6486` | 竞品桌面调研 | 新增 [requirements-platform-benchmark.md](../research/requirements-platform-benchmark.md) **317 行**：DOORS Next 深度拆解，对照 Jama Connect、Polarion ALM、Perforce ALM、Codebeamer、Visure、StrictDoc、Doorstop、sphinx-needs；**38 条编号来源**（S01–S36 官方/维护方 + T1–T2 第三方评论），局限与抓取失败另记。详见 §5。 |
| [#21](https://github.com/zzkluck/suzhi_req_tracer/pull/21) · `def52c8` | 真实输入平台 Phase 1 | 新增 `platform/` 后端、真实 ingestion 适配、确定只读 diff、项目中心与旗舰真实动态模式；同一真实流水线处理 CMake 工程、四份 CSV、证据构建/激活/回滚、SQLite+文件持久化与追加审计。分支内后续修复 `d80d324` 已随 squash 进入 `def52c8`，不另在 `main`。基线：平台 **96** + ingestion **32**；UI 当时 117，后增至 135、172。 |
| [#22](https://github.com/zzkluck/suzhi_req_tracer/pull/22) · `89cc812` | 独立安全与可靠性加固 | 新增审计报告与 **34** 项探针。修复 **2 Medium**：Studio 重定向 CRLF 响应头注入；Studio 追溯矩阵 CSV 公式注入（并清洗下载文件名）。修复 **3 Low**：数据目录 0700 / SQLite 0600 权限收紧；未配对代理项/超深 JSON 改 400；重复 `Content-Length`/带体 GET 的 keep-alive 错配。残余见 §6。 |
| [#23](https://github.com/zzkluck/suzhi_req_tracer/pull/23) · `9971f1a` | R6 可复现审阅质量包 | 新增 [review_package.py](../../platform/traceweave_platform/review_package.py) 与只读 GET `review-package[?compareTo=]`，项目中心每张 ready 卡片可下载并与另一 ready 版本对比。确定性 ZIP 含 `manifest.json`、移除 `codeContents` 的脱敏模型、BOM UTF-8 防公式注入 `traceability-matrix.csv`、自包含离线 `summary.html`、`README.txt`、`SHA256SUMS.txt`，可选 `audit-log.json`/`baseline-diff.json`。样例 [sample-review-package.zip](../../platform/docs/sample-review-package.zip) SHA-256 `75c78f808dfab91e59e191dd04b5358e6cef9a1772db4cc3b3a79abffa1940e6`。之后平台全套 **154**（154 = 96 + 审计 34 + R6 24）。 |
| [#24](https://github.com/zzkluck/suzhi_req_tracer/pull/24) · `6f5eb14` | 最终独立验收与仅测试修复 | 新增 [FINAL-ACCEPTANCE-2026-12-22.md](../../platform/docs/FINAL-ACCEPTANCE-2026-12-22.md)、两份 R6 验收脚本和报告。验收对象是 `9971f1a`（不含 #25）。发现并修复一处 Low 测试时间戳偶发失败（`make_zip` 未固定时间），**只改测试代码**，产品代码零改动；实测数字见 §4。 |
| [#25](https://github.com/zzkluck/suzhi_req_tracer/pull/25) · `56aea5a` | R4 覆盖与缺口只读工作台 | 新增 [coverage.py](../../platform/traceweave_platform/coverage.py)、只读 coverage API 与项目中心「覆盖与缺口」卡片；把标注覆盖、声明缺口、孤立引用、层间缺口、测试证据五个口径分开，多视图筛选/搜索/分页，无单一评分。文档 [COVERAGE.md](../../platform/docs/COVERAGE.md)。平台测试 **185**（154 + 新增 31），ingestion 仍 **32**，UI **172**（135 + 新增 37）。 |

## 4. 实测数字与证据层级

### 4.1 独立最终验收（`#24`，对象为 `main` `9971f1a`；全部是验收员本机实跑）

| 项目 | 实际结果 | 说明 |
|---|---|---|
| 平台 Python 全套（以 Fake ingestion 为主 + 真实 HTTP/逻辑/stdlib） | **154/154 OK** | 包含原平台、34 安全审计、24 R6 审阅包；此快照尚无 #25 的新增 31 项。 |
| 安全审计套件单独复跑 | **34/34 OK** | 是 154 的子集；修复后连跑稳定。 |
| 真实 ingestion | **32/32 OK** | 真实 CMake + Ninja，ADM 与生成 ACME，不是 Fake。 |
| 项目中心 mock 浏览器检查 | **135/135 PASS** | 本地 Chromium/Playwright，mock 服务；非 CI 自动步骤，非完整 WCAG 审计。 |
| 真实服务 API 端到端 | `full` **ok:true**；停服同 data-dir 重启后 `verify-restart` **ok:true** | 真实 ADM zip 与白名单 `sourcePath`、生成 ACME（ID 无 SSY 前缀）、三项目隔离；active/模型哈希/审计跨重启保留。 |
| 真实浏览器主流程 | **67/67 PASS** | 真实项目中心空态/新建/详情/CTA/真实 diff + 三项目真实旗舰五视图；console error/page/report 失败均 0。 |
| R6 真实 HTTP 黑盒 | **141/141 PASS** | 独立解 ZIP、重算 SHA-256、校验 manifest/CSV/HTML/脱敏，真实 GET/错误请求，只读前后状态不变。 |
| R6 真实 Chromium 下载/对比 | **26/26 PASS** | 浏览器上下文按真实 DOM 链接下载，两种 ZIP 哈希与 Python 黑盒所得一致。 |

同一份独立验收还实测：ADM 原始四 CSV 计数 `TOP4/HLR8/LLR12/links25`，扫描 `targetsTotal 1 / included 1 / translationUnits 8 / headers 1 / uniqueSourceFiles 9`，证据 summary `requirements 12 / covered 10 / gaps 2 / coveragePct 83.3 / validLocations 14 / orphanReferences 1 / totalAnnotations 15 / issues 1`，`demo:false`。第二份仅改 `SSY-LLR-003` 正文的 ADM 快照构建第二个 ready 版本后，真实 diff 为 `requirementsChanged 1 / totalChanges 1 / suspectCandidateCount 3`（1 条层间链接 + 2 条代码位置候选，全部 `unconfirmed`）；前后 active、审计与制品字节不变。ACME 模型输出无 `SSY`，验证动态默认需求/代码 token 不靠旧 demo 前缀。

### 4.2 `#25` 合入后的当前数字与最新 CI（本地记录 / GitHub 托管要分开看）

- **本地当前口径**：平台全套 **185**（154 + 31 覆盖测试），ingestion **32**（未变），项目中心 mock UI **172/172**（135 + 37 覆盖断言，已核对 [ui-check-report.json](../../platform/console/tests/artifacts/ui-check-report.json)）；根 README 与平台 README 已写入这些数字。
- **GitHub Actions 最新 `main`**：run `50875443776` 为 `completed/success`，head `56aea5addc55e7f0699c6b9829aaca0e862ab6fc`，4/4 jobs。日志确切输出 `Ran 185 tests in 11.703s` 与 `Ran 32 tests in 1.389s`；该次运行的旧步骤显示名已在同一 `docs/night-delivery` 分支修订（见 §7）。`python-core` 还运行 engine 299、hierarchy 78、project_import 26、onboarding 29、doors 44、doors_sync 48、doxygen 12、bridges 27、gtest 28、scale_lab 19 等既有套件。扩展 job 跑 typecheck/build/unit（24）。
- **不在 GitHub CI 的**：Playwright/Chromium 的项目中心 172 项、真实浏览器 67、R6 黑盒 141、R6 浏览器 26 及真实服务验收均为本机手动/独立运行证据；CI 也不上传 `dist`、VSIX、截图。不要写成“GitHub CI 已跑 172/172”。
- **验收时间差**：独立验收覆盖到 `9971f1a`；`#25` 之后有 31 个覆盖单测/HTTP 测试 + 37 个 UI 断言及最新 CI 绿，但尚无一份新的“独立最终验收”报告重新跑完整面。不能把 `#24` 的 154/135 说成当前 `main` 的总数，也不能说 `#25` 已被独立验收覆盖。

### 4.3 真实 ADM active 覆盖只读观测（写作时 GET；与 [COVERAGE.md](../../platform/docs/COVERAGE.md) 口径一致）

| 口径 | 真实 active 返回字段（只读 GET） | 不能误读为 |
|---|---|---|
| 需求层级与关系 | `totalRequirements 24`：TOP 4 / HLR 8 / LLR 12；hierarchy `links 25 / traceGaps 1 / issues 0 / status present` | 不是 24 条代码锚点，也不是项目规模 SLA。 |
| A 标注覆盖 / B 声明缺口（仅 LLR） | `lowLevel.annotated 10`、`gaps 2`、`coveragePct 83.3`（10/12）；`validLocations 14`、`totalAnnotations 15`、`issues 1` | 仅表示存在有效 `@satisfies` 代码锚点的 LLR 比例；**不代表验证通过、测试通过、需求正确或适航合规**。 |
| C 孤立引用 | `orphanReferences 1`、`orphanIds 1` | 引用未定义 ID 的源码标注位置；独立分组，不是需求行，不进覆盖率/缺口分母。 |
| D 层间缺口 | `traceGaps 1`、`issues 0`（来自 `hierarchy.traceGaps`） | 不改变 LLR 覆盖；base-only 模型显示未提供而非零。 |
| E 测试/执行证据 | `testEvidence.status: not-collected` | 未采集不是 0% 通过，也不产生通过率；GTest 仅可选原始计数展示。 |

写作时读到的其他两个 active 项目：`ADM Source Path Acceptance` 与 ADM 同口径（24/4-8-12/10/2/83.3%）；`ACME Flight Controller Acceptance` 为 `total 6 = TOP1/HLR2/LLR3`、LLR `annotated1/gaps2/33.3%`、`validLocations1/totalAnnotations2/orphanReferences1/issues1`、hierarchy links4/traceGaps1。以上是仓库受控合成/生成样例的只读观测，不是真实客户项目。

## 5. 竞品调研摘要、已落地映射与仍未做

**报告是什么**：[调研索引](../research/README.md)与 [requirements-platform-benchmark.md](../research/requirements-platform-benchmark.md)，中文，公开资料桌面研究为主，非采购、非许可试用、非逐项产品测评。正文以 `[S#]`/`[T#]` 对应来源；S01–S36 是实际取得正文的官方/维护方页面（含官方仓库/文档），T1–T2 是明确标注的第三方评论、只作意见。抓取失败/只读搜索摘要、营销页自述、版本/套餐差异在文中单列，不用来证明竞品“做不到”。产品路线优先级均为建议，不是认证或已验证结论。

**最值得带走的判断**：

- DOORS Next 是 Jazz/ELM 上的 Web 协作需求平台，不是 DOORS Classic 的网页版；可学的是版本化对象、显式类型链接、不可变 baseline 与可编辑 stream 分离、机器 suspect 与人工 valid/invalid 分离、有身份责任边界的评审；不宜照搬重治理/富文本编辑器/通用电子签平台。TraceWeave 的定位仍是只读独立证据层，不替代需求权威，不写回。
- 成熟工具把“覆盖齐全”“链接质量/suspect”“测试结果”“人工签批”分开；单一分数会掩盖口径。TraceWeave 应把可信变更闭环做成可复核的离线产品：不可变快照台账 → 语义 diff → 未确认候选 → 多口径覆盖/缺口 → 可携带审阅包，而不是先造通用需求编辑器。

**调研建议 → 2026-12-22 早晨状态**：

| 调研建议 | 当前状态（实际实现/边界） |
|---|---|
| R1 不可变快照台账与多快照导入（P0） | **已落地 Phase 1 基础切片**：源码版本/需求快照/证据版本不可变持久化，可激活/回滚，SQLite+文件跨重启。未做删除/GC/保留策略/增量快照，未声称完整台账产品化。 |
| R2 基线差异工作台 / semantic diff（P0） | **已落地只读切片**：确定性字段/对象/链接/代码锚点差异 API 与项目中心版本对比，见 [DIFFING.md](../../platform/docs/DIFFING.md)。不写回、不改 active。 |
| R3 疑似受影响关系 / suspect candidates（P0） | **已落地只读候选**：基于两版显式链接与 title/text 等变更给 `unconfirmed` 候选，供人工复核。不是 complete impact set，不自动判 invalid、无处置/批准。 |
| R4 覆盖与缺口处置台（P0） | **仅落地只读多口径切片**：五口径摘要、视图/服务端搜索/过滤/分页、锚点/孤立引用/层间缺口下钻。**未做**保存视图、个人/团队视图归档、人工处置进度、完整人机可配置覆盖矩阵/矩阵导出的全部建议；没有单一质量/合规分。 |
| R5 有身份边界的评审批注、处置与冻结基准（P1） | **Backlog**。无认证/RBAC，不提供身份绑定评论、人工处置、签批、电子签名或责任工作流；`actor` 只是可伪造标签。 |
| R6 可复现审阅质量包（P1） | **已落地只读切片**：确定性 ZIP、脱敏 `codeContents`、CSV/HTML/指纹/可选 diff/审计投影，项目中心下载/对比。无签名/可信时间戳/身份绑定，只保证包内自洽；见 §6。 |
| R7 可配置 Trace Profile 与导入体检（P1） | **Backlog**。当前输入契约固定三层/九列等，不做任意 profile。 |
| R8 GTest 验证候选闭环视图（P1） | **Backlog（平台闭环）**。冻结引擎/研究既有 GTest 域不等于已接入项目中心；覆盖工作台只对模型已有 canonical 测试计数作可选展示，默认 `not-collected`，不推断通过率。 |
| R9 批量审阅活动与分派（P1，依赖 R5） | **Backlog**。无批次分派/截止日/团队进度。 |
| R10 及以后（只读配置谱系、变体标签、标准交换/上游连接器、其他 P2） | **Backlog/后续研究**。未实现；整体上不等同 benchmark parity、不宣称完整对标完成。 |

## 6. 安全、残余风险与诚实边界（请先读）

- **仅可信本机单用户**：Phase 1 无登录/认证/会话/RBAC/团队隔离，无 TLS、CSRF token、Host 校验、速率限制；`actor`/审计标签可伪造，审计只在本地 SQLite 追加而非外部不可抵赖。同源限制/JSON-only/无 CORS 不是认证，只增加简单跨站门槛；部分按 ID 的接口（如 `GET /api/jobs/{jid}`）全局可读。不要直接绑定内网/公网或给不可信用户共享；多用户/生产化需先有身份、隔离与 TLS 等。
- **导入即执行项目配置**：CMake configure 会运行项目自己的 CMake 脚本/工具探测，**不是沙箱**；超时只保证直接子进程（安全审计 R-04：不保证清理全部孙进程）。只对可信源码运行；不可信源码/生产使用须容器、独立低权用户或一次性 VM，并做网络/文件系统/资源隔离。
- **单进程/数据与功能上限**：SQLite 单库单进程，多服务进程共享同一 data-dir 不受支持；有界后台线程池，重启把遗留 queued/running 作业标 failed（不自动重跑）。无删除/GC/保留策略、增量构建、文件 watching、实时 DOORS 连接器；未实机接入 IBM Rational DOORS 8.3/9.2。分页/搜索仅覆盖工作台切片有，`ProjectDetail` 等仍非通用分页/全文搜索。
- **审阅 ZIP 的完整性与脱敏边界**：`manifest.json`/`SHA256SUMS.txt`/SHA-256 只证明包内字节自洽，**没有数字签名、可信时间戳或来源认证**；整套哈希可被重算，信任来源需经受控渠道核对包指纹/保管链。默认只从 base/extended 模型移除 `codeContents` 正文为 `{}`（overlay 通常本无该键，保持原样），**仍保留需求标题/正文/状态/模块、源码相对路径/符号/签名/行号证据、可选差异的需求旧新正文、可选最近 200 条审计 actor/detail**，不做凭据或数据分级扫描、不加密、不落盘为归档、不记录谁下载。分享前按数据分类处理，不能把“无代码正文”当“无敏感信息”。样例包哈希只作可复现样例核对，不是认证标签。
- **差异与覆盖不是结论**：suspect 候选只是未确认机器提示（仅显式关系与部分字段变化），不是失效判定、不是完整影响集；无人工处置/写回/自动批准。`coveragePct 83.3%` 仅有效 `@satisfies` 代码锚点覆盖的存在性，不是测试通过率、验证覆盖率或适航符合性；孤立引用不计入分母，层间缺口不改 LLR 覆盖，测试证据未采集不等于零。无单一质量分/合规率；不要把这些仪表盘当质量结论。
- **安全审计已修与残余分开记**：F-01/F-02 Medium、F-03/F-04/F-05 Low 已在 #22 修复并有回归，探针共 34 项通过。未修残余：**R-01 Low** 归档成员名仍接受 Unicode bidi/C1 控制字符；**R-02 Low** 未知 HTTP 方法（如 TRACE/自定义）走默认 501 HTML 且缺安全头；**R-03 Low** 用户显式配置的 `idPattern` 可灾难性回溯，仅靠 engine 子进程超时兜底（本地自 DoS）。已接受设计风险：**R-04 Info** CMake 任意代码执行/非沙箱；**R-05 Info** 无认证/Host 验证等；**R-06 Info** `sourcePath` 审计含服务端绝对路径、`actor` 非身份。审计是范围性独立复核，不是零漏洞证明或第三方渗透/认证。
- **工具资格与历史冻结**：未获 DO-330/ED-215 资格或任何 TQL；本项目是研发原型/内部试用候选，自动化断言、独立验收、试用、安全审计都不等于适航批准或认证。既有 rc1 历史冻结、rc2 当前候选归档/哈希/摘要未改；新平台是 `v0.2.0-alpha` 独立新增，不是对冻结 rc 资格范围的扩展。

## 7. 仓库状态、文档小修与可选下一步

- **Git 状态**：`main` = `56aea5addc55e7f0699c6b9829aaca0e862ab6fc`（#25 squash）；夜间 PR #17/#19/#21–#25 均 merged，最新 CI 4/4 success。写作基础工作树为 `docs/night-delivery`，本分支唯一新增文件是本报告（另有下方说明的 README/历史注记小修与 CI 显示名对齐）。另有若干 Dependabot 依赖 PR 仍 open（如 #3、#9–#15、#18、#20 等，含待人工审阅的 minor/patch），本次交接未合并、未关闭、未宣称其已处理；是否合并由人决定。
- **本分支文档与显示名对齐**：新增 `docs/operations/night-delivery-2026-12-22.md`；根 [README](../../README.md) 修过时边界表述（“无分页/搜索”与 #25 覆盖工作台已提供的服务端过滤/分页冲突，限定为“除覆盖工作台外无通用分页/全文搜索”）并在文档地图补入调研索引/报告链接；[调研索引](../research/README.md) 给“未实施”加“报告成稿时”限定并追记后续落地/backlog 状态；[platform/README.md](../../platform/README.md) 的 Phase 2 未做列表也限定为“除覆盖工作台/API 的只读 `coverage` 端点提供 `q/level/limit/offset` 服务端过滤与分页外，无通用分页、全文搜索、大数据集流式响应或增量构建”，并与根 README 一致保持当前平台全套 **185**、真实 ingestion **32**、项目中心 UI **172**（platform/README §7 原文即 `Ran 185 tests — OK`）。这些改动不改产品代码、测试、CI 命令/触发/权限或冻结 rc。
- **已同步的 CI 显示名与历史口径注记**：① `.github/workflows/ci.yml` 的 Python platform 步骤显示名由 `Platform backend and baseline diff tests (96; fake ingestion, stdlib)` 改为 `Platform backend, security, review-package and coverage tests (stdlib)`，与当前全套构成（原平台+安全34+R6 24+覆盖31=185）一致；只改 `name`，`env/PYTHONPATH`、`run: python3 -m unittest discover -s platform/tests -t platform -v`、触发条件与 jobs 均未动，CI 检查名仍由原 job `python-core (Python 3.12)` 与 workflow 决定；`#24` 旧的 `FINAL-ACCEPTANCE`（9971 上 154/135）与当前（185/172）是时点差，不是矛盾，见 §4。② [repository-verification.md](repository-verification.md) 保留历史阶段 96/117 原始记录，只在末尾追加后续状态注记并链接本报告、FINAL-ACCEPTANCE、COVERAGE，提醒当前平台 185 / ingestion 32 / UI 172，不再把旧数误当当前总数。
- **可选下一步（未做，不是今晚成果）**：由人决定是否把 `docs/night-delivery` 合入；若要保留演示就继续用 4320，若要干净评测就按 §2.B 起新数据目录；若要推进路线，优先确认 R5 身份/评审责任边界或 R7 配置化前的真实需求，R4 剩余视图持久化/矩阵、R8 GTest 闭环、R9 分派及 R10+ 仍是 backlog；真实 DOORS 连接器与生产隔离不要提前宣称。对任何更大范围试用，先做独立的范围约定、安全复核和数据分类，而不是把测试绿或本报告当认证。

**一句话交接**：今晚把“真实输入 → 不可变证据 → 只读差异 → 未确认候选 → 多口径覆盖 → 可复现审阅包”的本地可信审阅主线打通并留足限制；醒来可直接体验，但请把“已实测”“已修复”“已接受残余”“仍是 backlog”分开告诉下一位读者。
