# 干净 clone 验证记录（2026-12-21）

验证者：仓库工程整理（repo-maintainer），在作者机 **一次性 `git clone` 到 `/tmp`** 的副本上执行；没有在冻结工作区重跑任何打包/报告生成脚本，没有推送或创建 GitHub 仓库/Release。

## 环境

- 本地验证：macOS arm64（Darwin），Python **3.14.6**，Node **v24.13.0**，npm **11.12.1**，CMake **4.3.3**，Ninja **1.13.2**；git 2.50.1。GitHub 托管的首次运行另见下文“GitHub Actions 首轮实测”。
- Clone 来源：本机仓库（仅 tracked 内容 + tag/branch）；`git status --short` 在 clone 与执行测试/构建后均为空（生成物都在忽略路径）。
- 先 clone 于 `25efd86` 跑全部 Python 套件；发现 bridges 1 个失败后在 `474b8f9` 只修测试并**重新 clone** 复跑 bridges 得到 27 OK；其他套件未受该测试文件改动影响，结果沿用 `25efd86` clone。随后 frontend 安装/构建在同一新 clone 执行（其 HEAD 为 `474b8f9`）。最终文档/CI 范围提交只改 CI/CONTRIBUTING/本记录与 baseline，不改源码/测试。

## Python 套件（全部实际运行）

| 套件（仓库根执行） | 结果 | 备注 |
|---|---:|---|
| `python3 -m unittest discover -s engine/tests -v` | **Ran 299, OK** (0.670s) | |
| `(cd hierarchy && python3 -m unittest discover -s tests -v)` | **Ran 78, OK** (1.702s) | |
| `PYTHONPATH=project_import python3 -m unittest discover -s project_import/tests -v` | **Ran 26, OK** (3.707s) | 真实 CMake configure/Ninja；Yes tracked `project_import/build/demo` 与 placeholder READMEs 足够 |
| `python3 -m unittest discover -s onboarding/tests -v` | **Ran 29, OK** (0.191s) | 用 tracked 的 `project_import/build/demo`、`onboarding/build/demo`，无 skip |
| `python3 -m unittest discover -s doors/tests -v` | **Ran 44, OK** (0.004s) | BOM/CRLF fixtures 字节保持（clone 后哈希一致） |
| `(cd doors_sync && python3 -m unittest discover -s tests -v)` | **Ran 48, OK** (2.016s) | |
| `python3 -m unittest discover -s doxygen/tools -p 'test_*.py' -v` | **Ran 12, OK** (0.012s) | |
| `python3 -m unittest discover -s bridges/doxygen_xml/tests -v` | **Ran 27, OK** (0.689s，修复后重 clone) | 见下方“发现与修复” |
| `(cd research/gtest && python3 -m unittest discover -s tests -p 'test_*.py' -v)` | **Ran 28, OK** (0.009s) | 仅读归档输出/原型，不需要下载 gtest |
| `python3 scale_lab/scale_data/generate.py --out-dir scale_lab/build` 后 `python3 -m unittest discover -s scale_lab/tests -v` | 生成 rc=0；**Ran 19, OK** (0.496s) | 大夹具在 clone 内重建，生成物忽略；未在作者原地重建 |

**合计 610 个 Python 测试通过**（299+78+26+29+44+48+12+27+28+19；跨两个 clean clone 的实测，非单条 CI 运行记录）。无跳过、无失败。Doxygen 测试的 stdout 夹有 CLI 临时目录生成信息，退出码 0、Ran 12 OK。

### 发现与修复（仅测试可移植性）

- 首次 clone（`25efd86`）bridges：**Ran 27, 26 pass / 1 error**。失败项 `AdmRealRunTests.test_adm_real_run_13_valid_and_comma_loss_reconciliation`：归档真实 Doxygen XML 的 `location/@file` 固化了作者机 `/Users/zzkluck/...` 绝对路径，bridge 的严格 `--code-root` 安全检查（正确拒绝指向当前 clone 之外的路径）因此报 `UNSAFE_MEMBER_FILE`。作者机原路径下原先 27/27 通过，但任何 clone/CI 路径都会失败。
- `474b8f9` **只改** `bridges/doxygen_xml/tests/test_bridge.py`：测试将归档 XML 复制到临时目录并把其中作者机根前缀重定位到当前 clone 的 `REPO_ROOT`，归档字节和 bridge 产品代码不变。作者机重跑 27 OK；重新 clone 重跑 **Ran 27, OK**。
- 这是本次唯一需要改动的源代码树文件（测试），未改产品行为。

## 前端与 VS Code 扩展（实际安装/构建在 `474b8f9` clean clone）

| 命令（各自目录） | 结果 |
|---|---|
| `studio`: `npm ci --no-audit --no-fund` | **rc 0**，added 71 packages（2s；本机 npm 缓存用 `/tmp` 配置，未改仓库/全局配置） |
| `studio`: `npm run build`（`tsc --noEmit && vite build`） | **rc 0**，`dist/index.html 1,071.05 kB` 生成 |
| `web`: `npm ci` / `npm run build` | **rc 0** / **rc 0**，added 71 packages；`dist/index.html 812.57 kB` |
| `vscode-extension`: `npm ci` | **rc 0**，added 155 packages |
| `vscode-extension`: `npm run typecheck` | **rc 0**，无错误 |
| `vscode-extension`: `npm run build`（esbuild） | **rc 0**，`built dist/extension.js` |
| `vscode-extension`: `npm run test:unit`（`node --test dist/test/unit.test.js`） | 2026-12-21 快照时为 **rc 1：24 tests，23 pass，1 fail**（**2026-12-22 已修复并纳入 CI，见下文“CI 稳定性修复”**）。失败 `loads the real final engine model copy (schema, identity, stats)`：断言 demo 副本与 `engine/build/demo/trace-model.json` 字节相同。实测 SHA-256 `2edd708a…1db65`（`vscode-extension/demo-workspace/.traceweave/trace-model.json`）≠ `524f4012…716e39`（引擎最终模型）；两份 JSON 仅 `generatedAt` 不同，其余字段完全一致。作者工作区原始两文件哈希已不同，属**基线既有缺陷/过时断言**，不是 Git 整理引入，当时未改产品代码或测试断言。 |

- **CI 范围**：`.github/workflows/ci.yml` 的 `frontend-build` 对 studio/web 跑 `npm ci && npm run build`；对 vscode-extension 跑 `npm ci && npm run typecheck && npm run build`（上述三项本地 rc 0）。**2026-12-22 起 `npm run test:unit` 也已纳入 vscode-extension 的 CI job**，历史问题已修复，见下文“CI 稳定性修复”。
- `npm` 首次尝试因沙箱不能写作者主目录 `~/.npm` 日志失败，随后用 `npm_config_cache=/tmp/... npm_config_logs_dir=/tmp/...` 重试成功；未改仓库文件、无全局配置改动。

## 明确未运行/未验证（不宣称通过）

- GitHub Actions 首轮实测发现一处 Linux runner 相关的测试版本断言问题并已修复，结论见下文；CI 仍只覆盖 Python 官方测试集与前端 build/typecheck，不含浏览器自动化 QA、真实 VS Code 集成或打包重建。
- 未运行 Chromium/Playwright QA（studio 276、web 30、deployment-guide QA、delivery-report/qa、scale_lab UI probe 等）；未运行真实 VS Code extension-host 集成（18/18 历史）、`vsce package`/安装；未运行 Doxygen/DOORS 实机、Windows PowerShell/DXL/DOORS 真实集成。
- 未运行 `packaging/build_release.py`、`packaging/run_selfcheck.py`、`render_release_summary.py`、`deployment-guide/build.py`、`delivery-report/build.py`、`onboarding/build-demo.py` 等会写冻结产物/大生成的脚本；未重建/移动/删除 `release/**`。未提交任何 release 归档。
- 未配置/验证 GitHub 分支保护、Secret scanning、Private vulnerability reporting 等组织设置（需维护者在仓库 Settings 中确认）；已推送 main 与标签，未手动创建 PR 或 Release（Dependabot 自动开启了依赖升级 PR）。

## GitHub Actions 首轮实测（2026-12-21，推送后）

- 远端：<https://github.com/zzkluck/suzhi_req_tracer>（原 `sushi_req_tracer` 已改名并由 GitHub 重定向）；推送 `main`（`e7cf7925…`）与 annotated tag `v0.1.0-rc2`，远端引用与本地一致。
- **首次运行 `50840379132`（push e7cf792）**：`frontend-build (studio, Node 22)`、`frontend-build (web, Node 22)`、`frontend-build (vscode-extension, Node 22)` 三项 **success**；`python-core (Python 3.12)` 在 `Project import tests (26)` 失败（`Ran 26 tests`，2 failures）。engine 299、hierarchy 78 已通过。失败原因是 Ubuntu runner 自带 CMake **4.5.1**，测试却把 `cmake.version` / `toolVersions.cmake` 写死为作者机 **4.3.3**（`test_importer.py` 两处）；导入产品逻辑与扫描结果本身正常。
- **修复提交 `fa4ef784`（仅 `project_import/tests/test_importer.py`）**：改为断言版本是合法的 `X.Y.Z`、`toolVersions.cmake` 与 `cmake.version` 一致、离线 reply 版本与 fresh 扫描一致；不再钉死作者机版本。本地 `PYTHONPATH=project_import python3 -m unittest discover -s project_import/tests` 26 tests OK。未改产品代码，未重建/修改任何冻结 rc2 归档；`v0.1.0-rc2` 标签保持指向 `e7cf7925…`，`main` 前进到修复与文档提交。
- **复跑 `50840932676`（push fa4ef784）**：**4/4 jobs success** — `python-core (Python 3.12)`、`frontend-build (studio, Node 22)`、`frontend-build (web, Node 22)`、`frontend-build (vscode-extension, Node 22)` 全部成功，0 失败。至此 CI 声明的 Ubuntu + Python 3.12 + Node 22 环境已由 GitHub 托管 runner 实际验证；Linux CMake 4.5.1 的 project_import 26 项通过。GitHub Actions 仅代表这些自动化作业；前述 Safari/Playwright、真实 VS Code 集成、真实 DOORS/Doxygen 等仍未由 CI 验证。
- VS Code 扩展的本地单测 23 pass / 1 fail 是 2026-12-21 快照时的已知基线问题，**已于 2026-12-22 修复并纳入 CI**（见下文“CI 稳定性修复”）：vscode-extension 的 `frontend-build` job 现在实际运行 `typecheck` + `build` + `test:unit`，本地 Node v24.13.0 为 24/24 通过。

## CI 稳定性修复（2026-12-22，分支 `fix/ci-stability`）

- **扩展单测（唯一失败项）**：原断言 `loads the real final engine model copy (schema, identity, stats)` 要求 `vscode-extension/demo-workspace/.traceweave/trace-model.json` 与 `engine/build/demo/trace-model.json` 原始字节相同（两者 SHA-256 分别为 `2edd708a…db65`、`524f4012…716e39`）。实际解析两份 JSON 后，**唯一不同的字段是 `generatedAt`**（副本 `2026-12-17T02:38:25Z`，引擎最终模型 `2026-12-17T04:53:14Z`）；schemaVersion、project、tool、sources、requirements、codeLocations、issues、gaps、orphans、stats、codeContents、demo 全部相同。这是过时断言，不是模型数据损坏。
- **测试修复**（仅 `vscode-extension/test/unit/suite.ts`）：改为解析两份模型，断言两边 `generatedAt` 存在且可解析为时间戳，并断言除 `generatedAt` 外的完整对象 `deepEqual`；测试名称同步更新。保留对内置副本自身 SHA-256（`2edd708a…db65`）、字节数、`demo: true`、`schemaVersion` 与统计的原有断言。任一份模型在需求、代码位置、问题、缺口、孤儿、统计或 codeContents 上漂移都会失败。未改 demo 数据、扩展产品代码、VSIX 或任何冻结/发布产物，无需重打包。
- **本地验证**（Node v24.13.0，npm 11.12.1，`npm ci` 后）：`npm run typecheck` rc 0；`npm run build` rc 0；`npm run test:unit` rc 0，**tests 24 / pass 24 / fail 0**。修复前同一环境为 23 pass / 1 fail。
- **CI 门禁**（`.github/workflows/ci.yml`）：`frontend-build` 的 vscode-extension 步骤现在运行 `npm run typecheck`、`npm run build`、`npm run test:unit`，该失败项不再是 CI 盲区。三个官方 Action 升级到 Node 24 runtime 的大版本：`actions/checkout@v7`、`actions/setup-python@v7`、`actions/setup-node@v7`（不依赖 Node 20 弃用回退；在分支 PR 的 GitHub 托管 CI 上实测）。
- **Dependabot 去噪**（`.github/dependabot.yml`）：四个 ecosystem 忽略 `version-update:semver-major` 的 version updates（安全更新仍会照常提出），并将 minor/patch version updates 按目录分组，避免 `@types/react` 与 `@types/react-dom` 这类 peer 耦合依赖被拆成单独 ERESOLVE 的 PR。既有语义化大版本 PR 的逐项处置（更新分支复验 / 关闭并注明需单独迁移）见 PR 讨论与最终交付记录。

## 冻结产物与仓库完整性核对

- `release/**` 1,725 个文件：初始化前清单 SHA-256 与收尾复核一致（见命令）；未修改、移动、删除、重建其中任何文件。
- 根 `delivery-report.html`、`DEPLOYMENT-AND-USAGE-GUIDE.html`、`DEPLOYMENT-AND-USAGE-GUIDE-rc2.html`：整理前后复算 SHA-256 与最开始快照一致（`614a6b0b…`、`ab8685a4…`、`f6f8e427…`）。
- `git fsck --full`：待最终 tag 后校验，记录于最终简报；`git status --short` 收尾应为空（只允许被忽略本地产物）。
- 根 README 所有相对链接（包括新增操作/发布文档）指向仓库中实际存在的 tracked 路径（脚本检查 0 断链）；历史 docs/组件 README 中指向本地忽略 `release/**` 的路径在 clone 中不存在，已在根 README 与 [workspace-and-git.md](workspace-and-git.md) 说明、根 README 已替换为可访问的 `docs/releases/**`。
- 秘密/路径扫描：候选 tracked 文本无 `ghp_`/`github_pat_`/`sk-`/AWS/Slack token/私钥/真实 `.env`/cookie/Trust Tokens；剩余 `/Users/zzkluck` 仅历史工具输出/日志/测试输入/守卫模式（非秘密，约 75 文件），详见 [workspace-and-git.md](workspace-and-git.md) §4。

## 基线统计（最终 tracked，tag 时点）

- 最终 tracked：**1,050 个文件，51,381,530 bytes（49.00 MiB）**（含本记录/baseline/CI/许可等全部正式文件，已排除所有 ignored 产物）。
- 前 6 大：`delivery-report.html` (1.05 MB)、`DEPLOYMENT-AND-USAGE-GUIDE-rc2.html` (1.41 MB)、`DEPLOYMENT-AND-USAGE-GUIDE.html` (1.38 MB)、`delivery-report/preview-overview.png` (0.46 MB) 及 docs/usability 截图（≤0.72 MB）；详见 `git ls-files -z | xargs -0 stat -f '%z %N' | sort -nr | head`。

最大 tracked 文件：两代自包含 `.html` 指南各约 1.35/1.31 MB，`delivery-report.html` 1.00 MB，随后是 docs/usability 证据截图（约 0.7 MB 以内）；无单个大文件接近 GitHub 限制，无需要 Git LFS 的 tracked 二进制；无 tracked `release/`、归档、PDF、SQLite、VSIX、node_modules、缓存、raw 截图。

## 真实输入平台 Phase 1 集成验收（2026-12-22，`feat/platform-integration`）

在 integration worktree（`feat/platform-integration`，合并 `origin/feat/platform-backend` c95b08c、`origin/feat/platform-ingest` da676b2、`origin/feat/platform-diff` 31edf4e、`origin/feat/platform-ui` 88ba7fb 至 a6b6486 之上）由 release integrator 实测；环境 macOS arm64 / Python 3.14.6 / Node v24.13.0 / npm 11.12.1 / CMake 4.3.3 / Ninja 1.13.2。

- `PYTHONPATH=platform python3 -m unittest discover -s platform/tests -t platform` → **Ran 96 tests, OK**（3.5s；34 后端/API 含 2 个新增只读 diff 端点测试 + 62 baseline diff）。
- `PYTHONPATH=platform python3 -m unittest discover -s platform/tests/ingestion` → **Ran 32 tests, OK**（1.5s；真实 CMake/Ninja，ADM 与 ACME 不同前缀）。
- `cd studio && npm_config_cache=/tmp/tw-int-npm-cache npm ci --no-audit --no-fund && npm run build` → **rc 0**（added 71 packages，`dist/index.html 1,077.14 kB`，ignored）。
- 真实 `python3 -m traceweave_platform serve --data-dir /tmp/tw-int-e2e-run/data --allow-source-root $PWD/examples --studio-dist $PWD/studio/dist` + `platform/tests/e2e/real_acceptance.py full` → `ok:true`：ADM zip 上传与白名单 sourcePath 两项目扫描均 `targets 1/1, TU 8, headers 1, uniqueSourceFiles 9`；ADM CSV 计数 `4/8/12/25`，证据汇总 `requirements 12 / covered 10 / gaps 2 / coveragePct 83.3 / validLocations 14 / orphanReferences 1 / totalAnnotations 15 / issues 1`、`demo:false`；模型托管四个别名与落盘制品字节一致。基线来源验证：用户提交 `FLIGHT-ACCEPTANCE-A` 写入 ADM 模型；`sourcePath` 项目省略 baseline 得到 ingestion 中性默认 `Imported snapshot`；ACME 基线 `ACME-B1`。ACME 生成工程（无 SSY 前缀）`targetsTotal 2, targetsIncluded 1, excluded 1, TU 1, headers 1`，证据 `3/1/2/33.3/1/1/2/1`，输出无 `SSY`；三项目并存、跨项目/未知 ID 404、模型隔离。
- 真实第二 ADM 快照（仅改 `SSY-LLR-003` 正文）构建第二 ready 证据 → `GET /api/projects/{pid}/evidence-revisions/{a}/diff/{b}` HTTP 200：`requirementsChanged 1, totalChanges 1, suspectCandidateCount 3`（1 条 hierarchy-link candidate + 2 条 code-location candidate，全部 `unconfirmed`），反向旧新互换，同版本零差异；diff 请求前后项目详情、active 指针、审计与两版制品字节完全不变。重启真实服务后 `real_acceptance.py verify-restart` → `ok:true`：三项目 active/模型 SHA-256 全部保留，diff 仍返回同 summary。
- `node platform/console/tests/ui_check.mjs`（mock server，真实 Chromium）→ **UI_CHECK_RESULT PASS passed=117 failed=0 total=117**（原 103 + 新增 14 项只读差异工作台断言）；console error 0、pageerror 0、外部请求 0。
- 真实服务器 + 真 `studio/dist`：`node platform/tests/e2e/browser_acceptance.mjs` → **BROWSER_ACCEPTANCE PASS passed=67 failed=0 total=67**：项目中心空环境 UI 新建项目/持久化、三项目列表、ADM 详情 `83.3%`/`10 of 12`、CTA `href=/studio/{pid}/index.html`、真实 diff `总变化 1 条`/`疑似候选 3 条` 与 `SSY-LLR-003` 旧/新正文/3 条候选；旗舰 `demo:false` 真实动态模型、项目名 `ADM Real Input Acceptance`、用户基线 `FLIGHT-ACCEPTANCE-A`、页头真实项目名+基线/无 `.demo-pill`/无合成演示或 DO-178C 文案、五主导航逐项可用、追溯工作台默认 SSY-LLR-003、聚焦追溯搜索并选中 SSY-LLR-003；**ACME 非 SSY 项目总览/页头显示 `ACME-B1`、无合成标签；点击旗舰「追溯工作台」动态默认 `ACME-SRS-001`，显示 `Increment`、`src/engine.c`、`acme_next @satisfies ACME-SRS-001`，五视图正常，无「未找到需求标识 SSY-LLR-003」**；console error 0、pageerror 0、失败/4xx 响应 0、外部请求 0。截图 `platform/docs/preview-e2e-{console,console-empty,console-full,flagship,flagship-lineage,flagship-acme,flagship-acme-studio}.png`，报告 `platform/tests/e2e/artifacts/browser-acceptance-report.json`，细节 `platform/docs/E2E-ACCEPTANCE.md`。
- 旗舰原有 **demo QA 276/276** 复跑通过（`scale_lab/build` 经 `python3 scale_lab/scale_data/generate.py --out-dir scale_lab/build` 重建 ignored；`CHROME_BIN=… node studio/scripts/qa.mjs` → `276/276 checks passed; failed=0; consoleErrors=0; legacy=121/121`）。`demo:true` 下旧标签/默认/导出/QA 保持；`demo:false` 下动态默认目标由 `defaultStudioTarget(model)` 推导（模型确含 `SSY-LLR-003` 才保留旧默认，否则首个有 linked 锚点的需求，空模型显示明确空态），ID 前缀/CodeViewer token/孤立判断/聚焦示例/命令面板/import 边界按模型动态。
- 新增 CI 步骤（`.github/workflows/ci.yml` `python-core`）：`platform/tests`（96，fake ingestion）与 `platform/tests/ingestion`（32，真实 CMake+Ninja）；原有 engine/hierarchy/project_import/onboarding/doors/doors_sync/doxygen/bridges/gtest/scale_lab 步骤保留。浏览器 UI/E2E 需 npm 安装/缓存 Chromium，不纳入该 Python job；studio 构建仍由 `frontend-build` 矩阵步骤验证。
- **GitHub Actions 实测（PR #21，head `3f751ec`，run `50856007180`）**：4/4 jobs success — `python-core (Python 3.12)`（44s）与 `frontend-build (studio/web/vscode-extension, Node 22)` 全部 pass；`python-core` 新增步骤 `Platform backend and baseline diff tests (96; fake ingestion, stdlib)` 日志 `Ran 96 tests in 5.969s / OK`、`Platform real ingestion tests (32; CMake + Ninja, ADM + generated ACME)` 日志 `Ran 32 tests in 1.559s / OK`，原有 engine(299)/hierarchy(78)/project_import(26)/onboarding(29)/doors(44)/doors_sync(48)/doxygen(12)/bridges(27)/gtest(28)/scale_lab(19) 全部步骤 success。
- 明确残余：Phase 1 无登录/认证/RBAC/TLS/CSRF token/限流，单机 SQLite 单进程，无删除/GC/分页/增量构建；CMake scan 执行项目代码仅限可信源码；机器候选未确认仅提示、无写回/处置；独立「导入项目」离线 onboarding 示例页仍为内置合成示例并明确标注，不读取当前真实模型。本次未在本地重跑历史 engine 等全量套件，交由 PR 的 GitHub Actions 验证。

> **后续状态注记（2026-12-22）：** 本页保留历史阶段口径；#23/#24/#25 的后续状态与当前计数见 [night-delivery 交接报告](night-delivery-2026-12-22.md)、[FINAL-ACCEPTANCE](../../platform/docs/FINAL-ACCEPTANCE-2026-12-22.md) 与 [COVERAGE](../../platform/docs/COVERAGE.md)（当前平台全套 185、真实 ingestion 32、项目中心 UI 172）。
