# TraceWeave 最终独立验收报告（2026-12-22 凌晨）

> 角色：独立最终验收员（release verifier；未参与前几轮实现）。本报告只记录我在本分支工作树中实际运行、复算和观察到的结果；前几轮报告与 CI 仅作线索，不直接当作本轮证据。验收对象为 `main` 的 `9971f1a1b25bb0b7fe1af497eb215f1d5ef8ca95`（`feat(platform): export reproducible read-only review packages (#23)`）；本报告、验收脚本、报告归档与一处**仅测试代码**的稳定性修复提交在 `verify/night-final`（其上不修改任何产品源码，也不推送 `main`）。

## 1. 环境、范围与总判定

- 环境（实测）：macOS 26.3 / arm64；Python 3.14.6；Node v24.13.0；npm 11.12.1；CMake 4.3.3；Ninja 1.13.2。运行时段 2026-12-22 02:10–02:21 Asia/Shanghai（命令与报告内 UTC 时间戳对应）。
- 工作树：`.local/worktrees/final-verify`，分支 `verify/night-final`，初始 `HEAD = main = origin/main = 9971f1a1b25bb0b7fe1af497eb215f1d5ef8ca95`。`studio/node_modules`、`studio/dist` 为本地 ignored 构建产物。
- 覆盖：既有平台/ingestion/console 回归、真实服务 `full`→停服→同 data-dir 重启→`verify-restart`、真实浏览器 67 项、**R6 审阅质量包真实 HTTP 黑盒验收（独立解包/重算哈希/负向/只读）**、**R6 真实浏览器下载验收**、安全审计套件复跑、CI 查询。
- **总判定：通过（受下述 Phase 1 边界、残余风险与文档/测试口径限制）。** 在本次验收范围内未发现产品 Critical/High/Medium 缺陷；未修改产品源码。发现一处**测试自身的时间依赖假失败**（Low，仅测试，已在本验收分支最小修复并全套复测通过）及两处文档/测试调用口径问题（Info）。

## 2. 实际的测试、构建与 CI 结果

| 项目 | 实际命令 | 结果 |
|---|---|---|
| 前端安装与构建 | `(cd studio && npm_config_cache=/tmp/tw-final-npm-cache npm ci --no-audit --no-fund && npm run build)` | exit 0；`dist/index.html 1,077.27 kB │ gzip 247.93 kB`（tsc --noEmit + vite build） |
| 平台全套（修复测试前） | `PYTHONPATH=platform PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s platform/tests -t platform -q` | **Ran 154 tests in 6.890s — OK** |
| 平台全套（测试修复后） | 同上 | **Ran 154 tests in 6.926s — OK** |
| 安全审计单独复跑 | `PYTHONPATH=platform PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s platform/tests/security_audit -t platform -q` | 修复测试前首跑一度因下述测试时间依赖失败 1/34；修复后 **Ran 34 tests in 2.687s — OK**；相关单测另连续 3 次通过；修复前后全套 154 均包含审计 34 项并 OK |
| ingestion 串行复跑 | `PYTHONPATH=platform PYTHONDONTWRITEBYTECODE=1 python3 platform/tests/ingestion/test_ingestion.py -q`，以及 `... python3 -m unittest discover -s platform/tests/ingestion -q` | **Ran 32 tests — OK**（直跑最终一次 1.522s；discover 无 `-t` 1.529s）。见 §5 的调用口径与并发注意 |
| Mock Console UI | `PYTHONDONTWRITEBYTECODE=1 node platform/console/tests/ui_check.mjs` | **UI_CHECK_RESULT PASS passed=135 failed=0 total=135**；console error 0、pageerror 0、外部请求 0 |
| GitHub Actions | `XDG_CACHE_HOME=/tmp/tw-gh-cache gh -R zzkluck/suzhi_req_tracer run list --commit 9971f1a1b25bb0b7fe1af497eb215f1d5ef8ca95 --json ...` | run `50865816777`，`workflowName=CI`，`status=completed`，`conclusion=success`，`headSha=9971f1a…`，createdAt `2026-12-21T18:09:00Z`。这里只如实记录查询结果，本轮结论以下面自己的运行输出为准 |

注意：`PYTHONPATH=platform python3 -m unittest discover -s platform/tests/ingestion -t platform -q` 这个带 `-t platform` 的写法实际报 `ImportError: Start directory is not importable`，因为 `platform/tests/ingestion/` 没有 `__init__.py`；这是测试调用口径问题，不是功能失败。仓库自己的可用写法是直接脚本或省略 `-t platform`，两者都实测 32 项 OK。详见 §5。

## 3. 真实服务端到端验收（我自己启动的两个真实服务）

### 3.1 服务与真实 API 工作流

在自身 worktree 的真实服务（无 FakePipeline）上启动：

- seeded 服务：`127.0.0.1:4429`，`--data-dir /tmp/tw-final-verify-20261222/data --allow-source-root "$PWD/examples" --studio-dist "$PWD/studio/dist"`（初始自有 PID 31954）。
- fresh 空服务：`127.0.0.1:4430`，独立 `fresh-data`（初始自有 PID 31955）；仅用于空状态浏览器验收。

运行 `PYTHONDONTWRITEBYTECODE=1 python3 platform/tests/e2e/real_acceptance.py full --base-url http://127.0.0.1:4429 --data-dir "$RUN/data" --report "$RUN/acceptance.json" --state "$RUN/state.json"` → **exit 0，`ok:true`**。实际结果（每次全新临时 data-dir 的 ID 与旧文档不同，属预期）：

| 项目 | 实际 ID / 证据 | 结果 |
|---|---|---|
| `ADM Real Input Acceptance` | `prj_8faa3295475b51bc`；active A `ev_9867f927fa9b936f`；第二 ready B `ev_39441dd608ba0a50` | 真实 zip 上传 + `preset=adm-core`：scan summary `targetsTotal 1 / targetsIncluded 1 / translationUnits 8 / headers 1 / generated 0 / excluded 0 / uniqueSourceFiles 9`；需求 `4/8/12/25`；证据 summary `requirements 12, covered 10, gaps 2, coveragePct 83.3, validLocations 14, orphanReferences 1, totalAnnotations 15, issues 1, levels {top4,high8,low12,links25,traceGaps1,issues0}`；baseline `FLIGHT-ACCEPTANCE-A` |
| `ADM Source Path Acceptance` | `prj_47b5d90a5c4a54e6`；active `ev_4f346ac74661fa02` | 白名单 `sourcePath=examples/cmake-adm`、省略 baseline；真实模型使用中性 `Imported snapshot`；与归档项目按项目名/内容隔离 |
| `ACME Flight Controller Acceptance` | `prj_50bf788eaf814003`；active `ev_7eb81044e5ec0f97` | 真实 ACME CMake 工程：scan targets 2/含1、TU 1、headers 1、excluded1、unique3；需求 `1/2/3/4`；summary `3/1/2/33.3/1/1/2/1`；baseline `ACME-B1`；模型不含 `SSY`，overlay requirement IDs 仅 `ACME-TOP-001, ACME-HLR-001, ACME-HLR-002, ACME-SRS-001..003` |

脚本内实际校验并记录：三个项目同时存在且均有 active；跨项目 evidence 访问/建模/diff 返回 404；各项目 base/extended/hierarchy 与磁盘原始制品/模型 API/studio 托管一致，相互不串数据。真实原始模型 SHA-256（同时被 R6 manifest `originalArtifactDigests` 核对）：

- base `trace-model.json`：`5ece67027e2a80caee440daa0ec95f65952e766af739b838eb8b2b34c6ba8bc4`（80,315 B）
- extended `trace-model.extended.json`：`9ecd00fa31819d7621057574e9cfd0067b6fc4703cc84d31e7c86e83ef83af25`（141,440 B）
- overlay `hierarchy-overlay.json`：`2801a97b4eba3b631072935570fc22616ae8b19f9d0be1941d93b9511363e948`（57,943 B）

真实 diff：A `ev_9867…` → B `ev_39441…`（仅 `SSY-LLR-003` 正文追加 `【验收差异注入：修订】`）返回 `requirementsChanged 1 / suspectCandidateCount 3 / totalChanges 1`；active 仍 A、B 仍 ready 非 active；反向/同版本和跨项目负向由真实脚本断言。

### 3.2 停服、同 data-dir 重启与持久性

确认自有 seeded PID 31954（`lsof` 显示 cwd 为本 worktree）后 `kill -TERM`；重启同端口、同 `/tmp/tw-final-verify-20261222/data` 得自有 PID 33790，`/api/health` 200。运行 `real_acceptance.py verify-restart ...` → **exit 0，`ok:true`**：

- 三项目保留：`prj_8faa…` active `ev_9867…`，`prj_47b5…` active `ev_4f34…`，`prj_50bf…` active `ev_7eb8…`；每项目 sourceRevision 1、requirementSnapshots 1（此脚本种子状态）、evidenceRevisions ADM 2 / 其余 1。
- 各项目模型（trace-model.json / extended / hierarchy）与重启前 state 中原始哈希逐一相同；审计条数恢复为 ADM `10`、sourcePath `7`、ACME `7`。
- 重启后真实 diff 仍为同一 summary；之后 R6 下载也在这份重启后的服务上完成。最终验收结束已 `kill -TERM` 自有 PID 33790、31955，并用 `lsof -nP -iTCP:4429/4430 -sTCP:LISTEN` 确认两端口均无监听。

### 3.3 真实浏览器既有验收（`browser_acceptance.mjs`）

`PYTHONDONTWRITEBYTECODE=1 node platform/tests/e2e/browser_acceptance.mjs --base-url http://127.0.0.1:4429 --fresh-base-url http://127.0.0.1:4430 --state "$RUN/state.json"` → **`BROWSER_ACCEPTANCE PASS passed=67 failed=0 total=67`**。生成的 `platform/tests/e2e/artifacts/browser-acceptance-report.json` 已由我实际运行刷新（`ranAt 2026-12-21T18:12:04.669Z`，`ok:true`）：四上下文 `consoleFresh` 14 请求、`consoleSeeded` 7、`flagship` 5、`otherProjects` 6，均 `consoleErrors=0, pageErrors=0, failedRequests=0, badResponses=0`，且全部请求只到本地 base/fresh URL。覆盖空环境 UI 建项目、真实三项目隔离、ADM 真实旗舰 `demo:false`/非合成标签/真实 diff 1 条+3 候选、sourcePath 中性基线、ACME 旗舰 `ACME-SRS-001` 动态默认及五视图。截图脚本会重写既有 `platform/docs/preview-e2e-*.png`；这些既有二进制仅是同内容重渲染，我核对后恢复为 `HEAD`，避免把噪声放进交付提交。本报告的新增真实 R6 截图为 `platform/tests/e2e/artifacts/review-package-console-real.png`，不受恢复影响。

## 4. R6 审阅质量包：真实后端 + 真实浏览器的独立验收

新增脚本均为验收入口、不依赖服务内部 verifier 作为正确性依据：

- `platform/tests/e2e/review_package_acceptance.py`（stdlib 黑盒 HTTP；独立解压到全新临时目录、逐文件 SHA-256 重算、CSV/HTML/manifest/diff 复算）。
- `platform/tests/e2e/review_package_acceptance.mjs`（Playwright 真 Chromium；真实项目中心 DOM、真实 href、浏览器上下文下载 URL、stdlib Python 独立解 ZIP）。

两者用法分别写在文件头：Python 接 `--base-url --state --data-dir [--packages-dir] [--report]`，Node 接 `--base-url --state [--artifacts-dir]`。运行对象是上述**重启后**的真实 seeded 服务；所有正向/负向 HTTP 实际发出，非 mock。产物：`platform/tests/e2e/artifacts/review-package-report.json`、`review-package-browser-report.json`、`review-package-console-real.png`。

### 4.1 真实 HTTP 结果：`REVIEW_PACKAGE_ACCEPTANCE PASS passed=141 failed=0 total=141`（`ok:true`，约 89 ms）

以下区分“实际 HTTP 读取的制品、实际解包重算”与“仅由单元测试覆盖的规则”：

1. **真实 ZIP 与响应头**：当前 active A 不带 query 与带 `?compareTo=ev_39441dd608ba0a50` 均 HTTP 200、`Content-Type: application/zip`、`Content-Disposition: attachment; filename="TraceWeave-review-…-ev_9867….zip"`（ASCII 安全）、`Cache-Control: no-store`、`X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`，无 `Access-Control-Allow-Origin`。两次分别保存到 `/tmp/tw-final-verify-20261222/review-packages/`：
   - 无 compare：`review-package-active.zip` **51,829 B**，SHA-256 `50228c71da6629ea43c174fb05884b9057791fa1f25445c1bec660889d28df80`；9 个条目：`README.txt, SHA256SUMS.txt, audit-log.json, hierarchy-overlay.json, manifest.json, summary.html, trace-model.extended.json, trace-model.json, traceability-matrix.csv`；**无** `baseline-diff.json`/`manifest.compareTo`。
   - 带 compare：`review-package-active-compare.zip` **55,100 B**，SHA-256 `6141b9f1a9aba27ab0a6ac6045cb1f13a06e3b2ee941f2afb3b8096d4bde579f`；10 个条目（同上 + `baseline-diff.json`）。
   - 每种 URL 重复 GET 字节逐字相同；无 compare 与带 compare 字节不同；文件另用系统 `unzip -t` 检查两端 `No errors detected`。
2. **独立完整性与指纹**：每个 ZIP 通过 `zipfile.testzip()`、条目名唯一且严格排序、扁平安全相对路径、固定 1980-01-01 00:00:00 时间戳/Unix 0644 权限、提取到新临时目录后的常规文件集与 ZIP 成员一致。独立解析 `SHA256SUMS.txt`：格式 `<64hex>  <path>`、按路径排序、覆盖除自身外**所有**条目（含 `manifest.json`），plain 校 8 个/compare 校 9 个，全部 SHA-256 重算匹配、0 mismatch。`manifest.contents[]` 每项 sha256/sizeBytes 与实际解出字节一致。
3. **manifest/flags**：`schemaVersion=traceweave.review-package/v1`、`packageType=traceweave.review-package`、`formatVersion=1`；`readOnly=true, readOnlyAnalysis=true, certified=false, signed=false, approval=false, eSign=false, codeContentsOmitted=true`；真实项目名/ID/baseline `FLIGHT-ACCEPTANCE-A`、evidence A `status=ready, isActive=true, demo=false`；notice 中英文均非认证。`originalArtifactDigests` **精确等于磁盘原始三模型 SHA**（base `5ece…6ba8bc4`、extended `9ecd…83af25`、hierarchy `2801…63e948`，全值见 §3.1）。`packagedArtifactDigests` 精确等于包内解出三模型重算：base `ead8fd902c414abe6014d337b1440e39adb8552f0bcbad9750d8fd76986c40a4`、extended `aee48fec70ac58e247cf29fc0a5d7d0defb437d762c307c9be5a611304449156`、hierarchy `c987791ea689a631e0d70b91012a17ab175fc92b6ac853ffe4316b7e068b6205`。`origins.artifacts` 正确串联原始→包内哈希；base/extended `codeContentsOmitted=true`，overlay 原模型本无 `codeContents` 键，`codeContentsOmitted=false, entriesRemoved=0` 与事实一致。模型 API 原始字节与落盘原始字节相等。
4. **脱敏边界（真实数据）**：原始 base/extended 确含非空 9 文件 `codeContents` 源码正文；打包后 base、extended 顶层及递归 `codeContents == {}`；overlay **没有** `codeContents` 键（与 `REVIEW-PACKAGE.md` §3 “通常无 codeContents 时保持语义原样”一致；不是要求 overlay 一定有 `{}`）。`redaction.codeContents`: `mode=omitted, replacement="{}", fieldsRemoved=2, entriesRemoved=18, entriesRemovedByModel {trace-model.json:9, trace-model.extended.json:9, hierarchy-overlay.json:0}, sourceTextIncluded=false`；`requirementTextIncluded=true`。从原始 base/extended 的 `codeContents` 抽出 **196 条**非注释/非预处理器的原始 C 实现行作为 sentinel，逐字节扫描 plain 的 9 个条目与 compare 的 10 个条目（含 HTML/CSV/README/audit/diff）：**0 泄漏**。保留 `symbol/signature/evidence`、相对源路径、需求正文等元数据是有意设计，不能把“无源码正文”误读成“无源码标识符/签名”。
5. **追踪矩阵 CSV**：两端均以 UTF-8 BOM `EF BB BF` 开头；解析后表头精确 9 列 `Level,RequirementID,Title,Status,Module,Baseline,CodeAnchorCount,OrphanRefs,Text`；**24 行需求 × 9 列**，层计数 `TOP 4 / HLR 8 / LLR 12`，顺序严格 TOP→HLR→LLR 且层内按 RequirementID 排序，与 `manifest.statistics.matrixRows/requirementsByLevel` 和 `contentSummary.matrixRowCount` 一致。对全部数据单元格做公式前缀检查：未中和的 `= + - @ TAB CR LF` 前导 **0**。本真实 ADM 数据没有以这些符号开头的单元格（`protectedCells=0`），因此“恶意公式单元格会被加单引号”本身由现有单元/回归测试覆盖，本次没有另行构造恶意真实项目去复验该规则。
6. **离线 `summary.html`**：plain 19,394 字节、compare 20,820 字节；包含真实 `ADM Real Input Acceptance`、`FLIGHT-ACCEPTANCE-A`、项目/证据 ID；固定边界声明含「只读」「非认证」「未签批」「非电子签名」「不等于验证」及不符合性结论声明；无 `<script`/`</script`、`<link>`/`iframe`/`object`/`embed`/`form`/内联 `on*=` 属性、无 `src=`/`href=`/`http(s)://`/`javascript:`/`@import`/`url(`；含 CSP `default-src 'none'`，纯静态自包含。
7. **审计投影**：`audit-log.json` 在两端均附带，10 条事件 = `manifest.auditLog.eventCount/sourceEventCount=10`、`statistics.auditEvents=10`、`included=true, truncated=false, maxEvents=200`；实际字节无 `/tmp/tw-final…`、`/private/tmp/…`、`/Users/zzkluck`、data-dir 绝对路径或 `Traceback`。
8. **可选 `baseline-diff.json`（仅 compareTo，且实际为旧 B → 当前 active A）**：包内 JSON 与同服务实时 `GET /api/projects/{pid}/evidence-revisions/{B}/diff/{A}` 输出相等；`manifest.compareTo.baselineEvidenceRevisionId=B, currentEvidenceRevisionId=A, schemaVersion=traceweave.baseline-diff/v1`，summary `requirementsChanged=1, suspectCandidateCount=3, totalChanges=1` 其余增删/改动为 0，`containsRequirementText=true, containsSourceCode=false`。唯一变更需求 `SSY-LLR-003`，`changedFields=["text"]`，完整 old（B，含 `【验收差异注入：修订】`）/new（A，不含标记）方向正确。3 条 `suspectCandidates.items` 状态全 `unconfirmed`，整体 `machine-candidates-unconfirmed`（1 条 hierarchy-link + 2 条 code-location），无 `invalid`/`confirmed`。plain 无任何 diff 文件/元数据。
9. **负向真实 HTTP（14 类）**：全部返回 `application/json` 统一 JSON 错误信封，无 PK 魔数、无堆栈、无绝对路径，状态/码逐项核对：
   - 404 `NOT_FOUND`（5）：跨项目 evidence ID、缺失 evidence ID、缺失 project、跨项目 `compareTo`、未知 `compareTo`。
   - 400 `VALIDATION_ERROR`（8）：`?download=1`、带 `compareTo` 再附加 `download=1`、`?foo=bar`、`?compareTo=`（空）、`?compareTo=+++`（纯空白）、重复 `compareTo`、`compareTo=ev_bad%0Aid`（控制字符）、`compareTo` 长 129>128。
   - `POST .../review-package`（JSON `{}`）实际 **404 `NOT_FOUND`** JSON 信封（文档允许 404/405；非写路由，无改变）。
10. **只读**：首次基线快照（项目详情原始字节、audit 原始字节/10 条、3 个模型 API 与磁盘 SHA）→ 所有正向、重复和负向请求后再次快照：项目详情字节与解析对象完全一致、active 仍 A；audit 原始字节/条数均不变（`10→10`，没有因下载/报错追加事件）；三模型 API 哈希与磁盘原始制品逐字节不变；负向矩阵之后再取 compare ZIP 仍与首次同字节且状态不变。

### 4.2 真实 Chromium 项目中心 UI 与下载：`REVIEW_PACKAGE_BROWSER PASS passed=26 failed=0 total=26`

`PYTHONDONTWRITEBYTECODE=1 node platform/tests/e2e/review_package_acceptance.mjs --base-url http://127.0.0.1:4429 --state "$RUN/state.json"` → **26/26 PASS，0 失败**。不是 `ui_check.mjs` 的 mock 后端；真实打开 `http://127.0.0.1:4429/` 并点击真实 `ADM Real Input Acceptance` 项目卡片：

- 详情加载后真实 `#evidence-list` 出现两张 ready 证据卡（A active、B 第二版），均显示区块标题「审阅与交付」与可点击 `<a download>` 文本「下载审阅质量包 ZIP」（不是 disabled）；两卡各有一个「对比基线版本（可选）」下拉，选项首项空（不对比）且排除自身、只含另一个 ready 版本。真实提示文字逐项含只读分析证据包、默认移除源代码正文、`codeContents`、非认证/未签批/非电子签名/不写回、追踪矩阵 CSV、自包含 HTML、`SHA256SUMS.txt`、可选 `baseline-diff.json` 含旧/新正文不含源码正文。
- 初始 active 卡 DOM `href=/api/projects/prj_8faa…/evidence-revisions/ev_9867…/review-package`，第二卡无 query。为 active 卡选择 B 后，真实 DOM `href` 更新为 `…/review-package?compareTo=ev_39441dd608ba0a50`，提示切为「已选择对比基线」「baseline-diff.json」「含需求旧/新正文」「不含源代码正文」；另一卡 `href`/下拉不变。选择「不对比」后 `href` 与提示恢复无 query/未选择。
- 用真实浏览器上下文的请求按 DOM 实际 href 下载：无 compare 与带 compare 均 HTTP 200 `application/zip` attachment 且 `PK\x03\x04`；实际下载字节大小/SHA-256 **与 Python HTTP 验收保存的 51,829 / 50,228… 和 55,100 / 6141… 完全一致**。在浏览器脚本内又用独立 stdlib Python 解包：两端 `testzip` 通过、条目集合正确、真实项目/基线/evidence 与只读/未认证/未签名 flags 正确、base/extended `codeContents={}`、overlay 无非空内容、HTML 含真实项目/基线/非认证且无 script/src|href/外链；带 compare 包内确有 `baseline-diff.json`，旧 B 文含修订标记、新 A 不含，3 条候选全 `unconfirmed`。随后 API 详情/审计前后逐字节一致、active 不变。
- 页面事件：真实中心加载共 **6** 个本地页面请求（`/`、`styles.css`、`app.js`、两次 `/api/projects`、选中项目 `/api/projects/{pid}`）；`consoleErrors=0, pageErrors=0, failedRequests=0, badResponses=0`，外部请求 **0**。
- 截图（本次新运行真实捕获）：`platform/tests/e2e/artifacts/review-package-console-real.png`，显示真实 ADM 项目中心已选 compareTo 后「审阅与交付」区。报告 `platform/tests/e2e/artifacts/review-package-browser-report.json` 含 26 条逐项 PASS、实际 ZIP 哈希与页面请求清单。

![真实项目中心 R6 审阅与交付（Playwright 实测，已选择 compareTo）](../tests/e2e/artifacts/review-package-console-real.png)

## 5. 发现、缺陷与处理（含仅测试修复）

### 5.1 实际发现

1. **V-01（Low，测试稳定性缺陷，仅测试；已在本验收分支修复）**：安全审计测试 `StorageConcurrencyTests.test_ids_are_random_hex_and_artifact_hashes_bind_content` 单独运行时曾真实失败：`detail["sourceRevisions"][0]["sha256"]` 得 `64577919ba00a80e2bb216a1a04c6e43f0432e64c7dbf2fe9ec961801cc5c30c`，而测试重算的期望为 `83987014c0cd56b95730670dafc828c90d96286ff54abd933ecd0774aa967dce`。根因不是产品哈希绑定错误：夹具 `tests.fakes.make_zip(CMAKE_SOURCE)` 不固定 ZIP 时间戳，每次调用使用当前 2 秒 DOS 时间；`prepare_active()` 内部上传一份，测试随后又调用 `make_zip` 生成另一份来算期望。我单独做 `a=make_zip(...); sleep(2.1); b=make_zip(...)` 连测 4 次，每轮 `a != b`（长度都 344，SHA 不同）。产品实际返回的 SHA 确实绑定它收到的上传字节。修复仅在验收分支测试代码：`platform/tests/security_audit/_support.py` 的 `prepare_active` 返回实际上传的 `archiveRaw`；失败测试使用 `ctx["archiveRaw"]` 计算 digest，不再重生第二份 ZIP。修复后该单测连跑 3 次通过，审计 34/34 OK，平台全套 154/154 OK。**产品代码零改动；严重度 Low（偶发测试假阴性，可能误报 CI/本地审计失败）。**
2. **V-02（Info，测试调用说明不一致，非产品缺陷）**：任务说明里的 `python3 -m unittest discover -s platform/tests/ingestion -t platform -q` 在本树实际报 `ImportError: Start directory is not importable`（`platform/tests/ingestion` 无 `__init__.py`）。仓库 `REVIEW-PACKAGE.md` §9 的 `python3 platform/tests/ingestion/test_ingestion.py` 与省略 `-t platform` 的 discover 实际都跑出 **32 OK**。建议统一文档/CI命令；不为此改包结构。
3. **V-03（Info，文档措辞细微不一致）**：`REVIEW-PACKAGE.md` §5 写摘要固定模板含「不等同于验证」，真实生成 `summary.html` 的固定文案是「**不等于**验证」；语义一致，不属于功能/脱敏缺陷。
4. **测试并发隔离提示（Low，仅验证环境；未改）**：首次边跑真实 `real_acceptance.py full` 边直跑 ingestion 脚本时，`test_scan_timeout_is_bounded_and_mapped` 的断言 `len(before)==0` 失败：该测试统计全局 `/tmp/tw-ingest-scan-*` 是否为空，抓到了并行真实构建正在使用的临时目录（并非产品泄漏；真实验收结束后串行重跑两遍均 **32 OK**）。建议验收/CI 不把该 ingestion 测试与真实 ingestion 并发在同一 `/tmp` 主机上运行。

### 5.2 残余风险与不夸大声明

本轮复跑的是现有审计/回归与独立黑盒验收，不是零漏洞证明、第三方渗透、认证或生产安全背书。以下风险边界与 `platform/docs/SECURITY-AUDIT-2026-12-22.md` 一致，仍有现实约束：

- **Phase 1 无认证/RBAC/多租户**：`actor` 只是可伪造审计显示标签；无登录、无 TLS、无 CSRF token、无速率限制、无 Host 校验；默认仅回环单用户，不能直接作为多用户/不可信网络服务。审计的本地 SQLite 追加触发器不是外部不可抵赖存证。
- **CMake configure 执行项目代码**：`scan` 会对导入源码真实执行 CMake 脚本，非沙箱；仅可导入可信源码。审计接受的 R-04 还指出超时只保证直接子进程、复杂项目可能遗留孙进程；生产必须容器/独立低权用户/一次性 VM/资源隔离。本轮执行的都是仓库受控样例与验收脚本生成的 ACME 工程。
- **审阅包不是认证/签名**：manifest 与 SHA256SUMS 只证明包内自洽，无数字签名/可信时间戳，攻击者可整套重算哈希；信任来源须通过受控渠道核对包指纹/保管链。页头/README/HTML 明确非认证、非适航符合性、未签批、非电子签名；覆盖率 `coveragePct` 仅有效锚点占比，不等于验证或符合性。
- **脱敏边界**：本包只保证移除 `codeContents` 源码正文（实测 base/extended 为空；overlay 本就没有该键）；仍保留需求标题/正文/状态/模块、源码相对路径/符号/函数签名/标注证据、可选差异的需求旧/新正文（实测含修订标记）、最多 200 条审计投影的 actor/detail。包不做凭据/敏感内容扫描、不加密 ZIP；分享前需按数据分类处置。对比差异与审计投影仍属于可审阅敏感内容。
- **功能/资源限制**：单服务进程 + SQLite/WAL + 本地文件，重启会把未完成 job 标 failed 不自动重跑；无删除/GC/分页，按需全内存生成 ZIP 非流式大模型优化、不缓存不记录下载审计；`compareTo` 仅单基线；CSV 防公式是保守单引号前缀且本次真实数据没有触发恶意前缀；HTML 无 JS/筛选、无完整 WCAG 审计。
- **安全审计未关闭残余**（来源：既有独立审计报告，非本轮新发现）：R-01 Low 归档成员名可含 Unicode bidi/C1 控制字符；R-02 Low 未知 HTTP 方法走 BaseHTTPRequestHandler 默认 501 HTML 缺本服务安全头；R-03 Low 用户显式灾难性回溯 `idPattern` 仅由 engine 子进程超时兜底；R-04/R-05/R-06 Info 分别为 CMake 执行/无认证无 Host 校验/审计含 `redacted-path` 前本地路径及 actor 可伪。本轮实际复跑审计套件 34 项通过，不表示这些已接受残余消失。

## 6. 醒后使用入口

真实服务入口仍是项目中心；不需要外部网络/模型。普通使用（从仓库根；默认回环 4320，换已有端口需自行避免占用）：

```bash
(cd studio && npm ci --no-audit --no-fund && npm run build)   # 首次；生成 ignored studio/dist
PYTHONPATH=platform python3 -m traceweave_platform serve \
  --host 127.0.0.1 --port 4320 \
  --data-dir .local/platform-data \
  --allow-source-root "$PWD/examples" \
  --studio-dist "$PWD/studio/dist"
# 浏览器打开 http://127.0.0.1:4320/ （空环境先新建项目/导入真实 ADM 样例）
```

想看本次已验收的三项目真实数据（临时 `/tmp`，重启机器可能清理；自有服务已停，不占端口）：

```bash
PYTHONPATH=platform python3 -m traceweave_platform serve \
  --host 127.0.0.1 --port 4429 \
  --data-dir /tmp/tw-final-verify-20261222/data \
  --allow-source-root "$PWD/examples" --studio-dist "$PWD/studio/dist"
# 打开 http://127.0.0.1:4429/ → 选择「ADM Real Input Acceptance」→ 证据卡「审阅与交付」
# 「对比基线版本（可选）」选另一 ready → 点击「下载审阅质量包 ZIP」
```

- 想要干净空环境：把 `--data-dir` 换成一个新的空目录，`--port` 默认/其它空闲端口。
- 审阅质量包下载按钮在每个 `ready` 证据卡底部「审阅与交付」；默认只下当前版本，选择另一 ready 为对比基线才带 `baseline-diff.json`；非 ready 只有禁用按钮。包内校验可在解压目录运行 `shasum -a 256 -c SHA256SUMS.txt`；下载原生 GET 失败时浏览器显示 JSON 错误页而非页内横幅。
- 本分支新增证据/复现脚本：`platform/tests/e2e/review_package_acceptance.py`、`platform/tests/e2e/review_package_acceptance.mjs`；结果：`platform/tests/e2e/artifacts/review-package-report.json`、`review-package-browser-report.json`、`review-package-console-real.png`。同次验证也刷新了既有 `ui-check-report.json`、`browser-acceptance-report.json`（既有预览 PNG 已恢复）。服务进程/临时数据日志位于 `/tmp/tw-final-verify-20261222/`，两个自有服务均已在验收结束时停止。
