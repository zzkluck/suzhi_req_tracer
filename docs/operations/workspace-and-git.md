# 工作区目录地图与 Git 追踪策略

最后核对：2026-12-21（rc2 源码基线 `v0.1.0-rc2`）。本页解释**什么进 Git、什么只留本地**、为什么，以及怎么清理/重建。实际文件数、提交号与测试记录见 [repository-verification.md](repository-verification.md) / [repository-baseline.md](repository-baseline.md)。

> 一句话：**Git 只收正式源码、测试、正式文档、可复现配置与小型冻结 demo/证据输入；大归档、依赖、构建输出、原始审计快照不进 Git。** 被忽略不等于删除——`release/**`、`node_modules/**` 等仍在作者机原位，冻结产物绝不修改/移动/重建。

## 1. 追踪决策表（白名单思维）

| 路径 | Git？ | 理由 / 内容 | 本地清理或重建 |
|---|---|---|---|
| `README.md`、`LICENSE`、`CONTRIBUTING.md`、`SECURITY.md`、`CODE_OF_CONDUCT.md`、`THIRD_PARTY_NOTICES.md` | **追踪** | 仓库主入口、MIT 许可、协作/安全/行为/第三方声明（法律复核待办） | — |
| `.gitignore`、`.gitattributes`、`.editorconfig`、`.github/**` | **追踪** | 忽略/换行/编码策略、CI、PR/Issue 模板、Dependabot、CODEOWNERS 示例 | — |
| `delivery-report.html`、`DEPLOYMENT-AND-USAGE-GUIDE.html`、`DEPLOYMENT-AND-USAGE-GUIDE-rc2.html` | **追踪** | 根目录最终自包含评审报告与两代离线指南，是官方文档产物（合计约 3.7 MB） | 不要在原工作区重建覆盖；只在临时 clone 中重生成 |
| `delivery-report/**`（除 preview 大图/PDF/QA 输出）、`deployment-guide/**`（模板/CSS/JS/build/README/assets webp/QA 脚本） | **追踪** | 报告与指南的可重建源、内嵌 `assets/*.webp`、QA 脚本；`delivery-report/preview-overview.png` 小首图保留 | `delivery-report/build.py`（需 Pillow）、`deployment-guide/build.py`（stdlib）见各自 README；仅临时 clone 运行 |
| `docs/**`（除下述） | **追踪** | 正式技术方案、设计、资格 DRAFT、运维、用户试用报告与其截图/文本证据（约 26 MB） | 文档证据原样保留；不要批量重采样/压缩 |
| `docs/releases/**`、`docs/operations/**` | **追踪** | GitHub Releases 可读摘要（替代不可达的本地 `release/` 链接）、目录/协作/验证记录 | — |
| `engine/**`、`hierarchy/**`、`project_import/**`、`onboarding/**`、`doors/**`、`doors_sync/**`、`doxygen/**`、`bridges/**`、`examples/**`、`packaging/**`、`research/gtest/**`、`scale_lab/{scale_data,scale_index,tests,tools,prototype}/**` | **追踪** | 全部正式 Python 源码、测试、fixtures、README、脚本、小型原型/预览图；`packaging/history/rc1/**` 为历史配置源码 | 见各 README；`__pycache__` 可删；不要原地运行会写冻结产物的打包脚本 |
| `engine/build/demo/**`、`engine/build/gtest-demo/**`、`hierarchy/build/demo/**`、`project_import/build/demo/**`、`onboarding/build/demo/**`、`doors_sync/build/demo/**` | **追踪（选择性例外）** | 小型冻结 demo/验收输入（合计约 1.5 MB）：测试直接读取（如 onboarding 的 6 个真实产物测试）；是最终模型/交接样例的可复核证据 | 不要改写；`scale_lab/build/**` 不在此列。重建命令见各组件 README/`onboarding/build-demo.py` 等，但只能在临时 clone |
| `bridges/doxygen_xml/{lab,models}/**`、`doxygen/lab*/**`、`research/gtest/{real_output,demo_output,fixtures,verification}/**` | **追踪** | 小型真实工具输出/归档 XML/报告，作为适配器与原型的研究证据；含作者机路径的见 §4 | 不要原地重跑写回；`research/gtest/.build`、`.sources` 忽略 |
| `studio/**`、`web/**`、`vscode-extension/**` 源码/`public/`/`src/`/`test/`/README/`package*.json`/`tsconfig`/脚本/截图/`verification/SUMMARY.md` 等 | **追踪** | 正式前端、扩展与测试；`studio/public/**`、`src/data/**` 内必要模型/onboarding 数据属于源 | `npm ci` 重装依赖；`npm run build` 重建 `dist/`（忽略） |
| `vscode-extension/demo-workspace/**`、`scale_lab/prototype/**` | **追踪** | 合成演示工作区与规模原型源码/小型预览 PNG（约 1.94 MB） | 重新截图会改预览，属源码变更需评审 |
| `release/**` | **忽略，保留原地** | **全部 rc1/rc2 冻结归档/解压副本/历史/证据**（约 316 MB du；约 1,725 文件）。GitHub Releases 分发，不入 Git | **不要改/移/删/重建**；下载从 Releases/本地 release |
| `verification/**` | **忽略，保留原地** | 原始红队多轮快照/日志（约 21 MB，不是日常协作源码）；最终结论已在 `docs/verification/evidence-redteam-report.md` | 本地审计原件；不要提交 |
| `*/node_modules/**` | **忽略，保留本地** | studio/web/vscode-extension 依赖（约 300 MB）；`npm ci` 重装 | 可删后 `npm ci` 还原；不入库 |
| `studio/dist/**`、`web/dist/**`、`studio/qa-artifacts/**`、`vscode-extension/dist/**`、`*.vsix` | **忽略，保留本地** | Vite/esbuild 构建产物、QA 报告/截图/PDF、VSIX；新 clone 没有 | `npm run build` / 发布资产；不要提交；冻结版不原地覆盖 |
| `vscode-extension/.vscode-test/**` | **忽略** | 真实 VS Code 测试下载与用户 profile（含缓存/cookies/Trust Tokens），绝不入库 | 可删，下次集成测试重下 |
| `scale_lab/build/**` | **忽略，保留本地** | 约 28 MB 大夹具/SQLite（12 MB）/预览/基准输出，生成器确定性可重建 | `python3 scale_lab/scale_data/generate.py --out-dir scale_lab/build`（再按 README 构建 index） |
| `research/gtest/.build/**`、`research/gtest/.sources/**`、`.build-gtest-*.log` | **忽略** | 本地 GTest 编译二进制/上游 googletest 源码（约 24 MB 总计）与构建日志 | 可删；重新研究编译见 `research/gtest/README.md` |
| `project_import/verification/file-api-raw/*/*`（除 README 占位） | **忽略，保留本地** | 原始 CMake File API 回复含本机绝对路径；仅 3 个 `README.md` 占位被追踪以保持测试目录契约 | 可重新 configure 生成；不要提交原始回复 |
| `delivery-report/{preview-print*.pdf,preview-print*.png,preview-mobile*.png,preview-1024.png,qa-shots/,qa-results.json,qa-run.log,build-manifest.json}` | **忽略** | 大 PDF/逐页预览/大 QA 截图与含绝对路径的生成结果；保留 `preview-overview.png` 首图与 assets webp 源 | `build.py`/`qa.mjs` 在临时 clone 重生成 |
| `deployment-guide/{preview-*,DEPLOYMENT-AND-USAGE-GUIDE-rc*.html}`、`deployment-guide/qa/{print-pages,scroll-*,rc2-probe-*,*.json}`、`deployment-guide/rc2/{preview-*,build-result.json,qa/print-pages,qa/scroll-*,qa/qa-results.json}` | **忽略** | 大预览 PDF/逐页 PNG/滚动截图与生成结果；根目录指南与源模板/assets 已追踪 | 同左，只在临时 clone 重建；生成器会覆盖根指南，勿在原工作区运行 |
| `docs/usability/screenshots/.raw-rc2-*.webp`、`docs/screenshots/tmp/**` | **忽略，保留本地** | 未引用的原始/临时截图（raw rc2 约 3.6 MB、tmp 约 0.5 MB）；正式带编号/fixed-* 截图已追踪 | 可删；不是正式 docs 引用对象 |
| `.DS_Store`、`._*`、`Thumbs.db`、`__pycache__/**`、`*.pyc`、`.pytest_cache/**`、`.mypy_cache/**`、`.ruff_cache/**`、`.vite/**`、`*.tsbuildinfo` | **忽略** | OS/语言/构建缓存；本次已清除工作区现存 `.DS_Store`、`__pycache__`、`*.pyc` | 安全删除/自动再生 |
| `.env*`（除示例）、`*.pem`、`*.p12`、`*.pfx`、`*.kdbx`、`.local/**`、`*.local`、`*.tmp`、`*.partial`、`*.swp` | **忽略** | 凭证/秘密/临时文件；仓库不应出现 | 不创建/不提交；若误提交按 SECURITY 处理 |
| `web/qa-report.txt` | **忽略** | 本地 QA 文字输出（含作者机路径） | 可删/重跑生成 |

`.gitattributes` 对 `*.csv` 与所有冻结 lab/demo/证据目录设 `-text`：**UTF-8 BOM + CRLF 是 DOORS CSV 契约的一部分**（例如 `doors/fixtures/*.doors.csv`、`engine/build/demo/trace-matrix.csv`、`onboarding/build/demo/**/candidate-requirements.csv`），不能被换行正规化；图片/PDF/归档为二进制。默认源码采用 LF。实证：干净 clone 后的冻结文件字节与 SHA-256 和本地一致。

## 2. 为什么大 fixtures 不入库

- `scale_lab/build/`（~28 MB）：6k 合成规模夹具含 `trace-model.extended.json`（12 MB）、`trace-model.json`（4.5 MB）、`scale-index.sqlite3`（12 MB）与截图/基准报告。它们由确定性生成器从代码和固定 seed 生成，入库会让每次 clone 多 28 MB 且带来 SQLite 二进制冲突；需要时执行：
  ```bash
  python3 scale_lab/scale_data/generate.py --out-dir scale_lab/build
  python3 -m unittest discover -s scale_lab/tests -v   # 19 tests，CI python-core 也一样先生成
  ```
  README 里的性能数字是作者机实测参考，不是 SLA；CI 不运行 Chromium 探针/基准。
- `release/**`（316 MB du）：最终归档/解压副本/自检证据是交付物不是源码；GitHub 不适合存大二进制且应走 Releases（带 SHA-256 与预发布标记）。用 `docs/releases/*.md` 查看指纹。**不修改/移动/删除原 release 文件**。
- `verification/**`（~21 MB）：红队多轮原始快照/引擎副本/日志，属本地审计过程，不是协作者日常所需；正式结论和哈希已固化在 `docs/verification/evidence-redteam-report.md`。
- `node_modules/**`、`studio/dist/**`、`web/dist/**`、`vscode-extension/dist/**`、VSIX：由 lockfile/源码可重建；VSIX 与归档作为发布资产，不进 Git。
- `research/gtest/.sources`、`.build`：上游 googletest 1.18.0 源码与本地编译的测试二进制，属第三方/临时物，`research/gtest/README.md` 记录来源；不纳入。

## 3. 常用 Git/仓库命令

```bash
# 看哪些是正式追踪、哪些被忽略（ignored 仍在磁盘）
git status --short
git status --ignored --short | head -60
git ls-files | wc -l
git ls-files -z | xargs -0 stat -f '%z %N' | sort -nr | head -15   # macOS
git check-ignore -v release/ssy-traceweave-0.1.0-rc2.zip studio/node_modules scale_lab/build/trace-model.json

# 只暂存经过审查的正式文件（不要盲目 git add -A / git add .）
git add path/to/file
git diff --cached --stat
git diff --cached --check
git commit -m "docs: ..."

# 安全清理可再生缓存（不删 release/node_modules/重产物）
find . -type d \( -name __pycache__ -o -name .pytest_cache -o -name .mypy_cache -o -name .ruff_cache \) -not -path '*/node_modules/*' -prune -exec rm -rf {} +
find . -name '*.pyc' -not -path '*/node_modules/*' -delete
find . -name '.DS_Store' -not -path '*/node_modules/*' -delete
```

清理 `.DS_Store`/Python 缓存是安全的；`node_modules` 要清理时只执行 `(cd studio && npm ci)` 等重装，**不要删除 `release/**`、`verification/**`、`studio/qa-artifacts/**` 等本地证据**，除非明确要重生成并在临时副本验证。

## 4. 本机路径、秘密与冻结指纹说明

- 已扫描所有候选 tracked 文本：**无** `ghp_`/`github_pat_`/`sk-`/AWS/Slack token/`BEGIN PRIVATE KEY`/真实 `.env`/cookie/Trust Tokens 等凭证。`.env`/私钥/本地缓存不追踪。
- **历史证据中的作者机路径**：约 75 个 tracked 文件仍有 `/Users/zzkluck/...` 字样（合计约 402 处），全部位于冻结的工具真实输出/日志/测试输入/守卫配置：`bridges/doxygen_xml/lab/**`（Doxygen 原生 XML 输出的绝对 `location`）、`doxygen/lab/**/logs|summary`、`doors_sync/build/demo/command-log.txt`、`research/gtest/real_output|verification/repro` 的 GTest stdout/warnings、`project_import/verification/*.log`、`bridges/doxygen_xml/models/lab-require.rerun.traceweave.json`、`engine/demo/gtest/input/registered_tests.txt`、`packaging/**/release_config*.json` 与 `deployment-guide/build.py` 的脱敏守卫模式、`deployment-guide/rc2/release-config.preview.json`、`vscode-extension/verification/SUMMARY.md`/`vsix-sha256.txt`。它们只是本机用户名/项目路径，**不是凭证或秘密**，为保持冻结证据/守卫语义未改写；历史文档/模板中的示例路径亦类似。
- **已做的可移植性清理**：`studio/scripts/qa.mjs`、`studio/scripts/capture.mjs`、`web/scripts/qa.mjs`、`delivery-report/qa.mjs`、`delivery-report/review-shots.mjs` 不再内嵌作者主目录，改为 `CHROME_BIN`/`PYTHON_BIN` 或当前用户 `HOME` 下的 Playwright/DSH 缓存；`studio/README.md`、`delivery-report/README.md`、`project_import/README.md`、`packaging/templates/RELEASE-SUMMARY.md` 的绝对路径示例改为相对路径/环境说明。未改变产品行为或冻结的 HTML 交付物。
- **具体敏感内容边界**：模型 `codeContents`、真实需求正文、客户/适航数据、DOORS 凭证都不要提交；当前所有模型/数据为合成演示。计划默认**私有仓库**，公开前必须法务+源所有者批准（LICENSE、React MIT NOTICE 待复核，见 [CONTRIBUTING.md](../../CONTRIBUTING.md) / [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md)）。
- 作者机原有 `release/`、部分组件 README（如 `packaging/README.md`、`delivery-report/README.md`）中的 `release/...` 链接在干净 clone 会 404；它们描述本地冻结构建而不是 Git 内容。根 README 已改为指向本仓库可访问的 [docs/releases/README.md](../releases/README.md)；历史正文未重写。

## 5. 干净 clone 验证与重建原则

1. `git clone <local-repo> /tmp/tw-clean && cd /tmp/tw-clean`（或从 GitHub clone 私有仓库）。
2. `git status --short` 应干净；`git ls-files` 无 `release/`、`node_modules/`、`.vscode-test/`、`*.vsix`、`__pycache__`、`.DS_Store`、raw 截图。
3. Python 测试与前端 `npm ci && npm run build` 见 [CONTRIBUTING.md](../../CONTRIBUTING.md)；实际数字/跳过/平台见 [repository-verification.md](repository-verification.md)。
4. 重建大夹具/前端/文档只在**临时 clone** 中执行；输出 `dist/`、`scale_lab/build/`、预览等都在 clone 中，不会也不应回写作者机冻结原件。要比较冻结文件哈希请在 clone 读取 tracked 根 HTML/模型/demo 文件，不用重建版覆盖。
