# packaging — SSY TraceWeave 离线发布包构建与自检工具

本目录只用于**重建/校验** `release/` 下的离线发布包，不随 zip 分发（包内只带 `tools/verify_release.py` 与启动脚本）。全部脚本为 Python 3.8+ 标准库（`browser_smoke.mjs` 需要本机 Node + 工作区 `studio/node_modules/playwright-core` 缓存，仅用于打包机上的浏览器冒烟，不进包）。

## 文件

| 文件 | 作用 |
|---|---|
| `release_config.json` | 白名单源路径→包内路径、排除目录/文件、脱敏规则、固定源哈希（`expectedSourceHashes`）、QA 事实守卫、关键产物列表、模板/工具清单 |
| `build_release.py` | 从白名单重建 `release/<packageName>/` staging、`MANIFEST.json`、`SHA256SUMS`、`.zip`/`.tar.gz`、`build-result.json`；任何固定源哈希/QA 事实变化会中止（防止悄悄混入新构建） |
| `finalize_frozen_rc1.py` | **rc1 冻结后专用**：不再从源复制 dist；只刷新发布方文档/工具模板并加入根 `DEPLOYMENT-AND-USAGE-GUIDE.html`，重算清单/归档。断言 staging 内所有 pin 产物仍是 rc1 的 257101… 世代 |
| `run_selfcheck.py` | 新建空临时目录解压最终 zip；tar.gz 交叉比对；运行解压副本的 `tools/verify_release.py --run-tests`、无头 Chromium `file://` 冒烟、`start-studio.sh` HTTP 冒烟；生成 `release/SELFCHECK.md`、`release/selfcheck-report.json`、`release/evidence/*`、更新 `release/LATEST.json` |
| `browser_smoke.mjs` | 打包机专用 Playwright 冒烟（`file://` 打开解压副本旗舰，点五导航/需求全景/导入项目，检查统计事实、console/page error、外部请求；出截图）。不在 zip 内 |
| `render_release_summary.py` | 用最终 `build-result.json` + `selfcheck-report.json` 渲染 `release/README.md`（含绝对路径、大小、SHA-256、验证摘要）并补全 `LATEST.json` 的交付路径与版本状态 |
| `templates/` | 包内文档模板（`README.md`、`START-HERE.md`、`RELEASE-NOTES.md`、`INTRANET-TRIAL-GUIDE.md`、`VERIFY.md`、`THIRD-PARTY-NOTICES.md`、`docs-README.md`）与 `release/README.md` 模板 `RELEASE-SUMMARY.md` |
| `tools/` | 随包的 `verify_release.py`、`start-studio.sh`、`Start-Studio.cmd`、`Start-Studio.command` |
| `placeholders/file-api-raw/README.md` | 包内 `project_import/verification/file-api-raw/<preset>/README.md` 的发布占位（原始 reply 不随包；详见 RELEASE-NOTES §4.C） |

## rc1 已冻结（勿覆盖）

- rc1 归档位于 `release/ssy-traceweave-0.1.0-rc1.zip` / `.tar.gz`，定稿交付后**不再重打包/覆盖**；即使工作区 `studio/dist` 已更新为 rc2 新旗舰，也**不要**对 rc1 跑 `build_release.py`（其源守卫会因 257101… 已变而报错——这是有意的保护）。
- 若 rc1 定稿后仅需在包内更新发布方文档/工具/HTML 指南（不改任何源资产），用：
  ```bash
  python3 packaging/finalize_frozen_rc1.py   # 只刷新模板/tools/根指南 + 重写 MANIFEST/SHA/归档
  python3 packaging/run_selfcheck.py         # 干净解压最终归档自检（覆盖 SELFCHECK/evidence/LATEST.selfcheck）
  python3 packaging/render_release_summary.py
  ```
  绝不复制源工作区 `studio/dist`。`finalize_frozen_rc1.py` 会验证 staging 内 pin 产物仍为 rc1 预期哈希，否则中止。
- rc1 定稿后（本次交付起）上述命令仅作档案复现说明；**实际归档不可再改**，后续变更进 rc2 或更新版本。

## rc2 及以后（重建流程）

1. 等新旗舰 `studio/dist/**`、QA 报告、截图、README 落定；更新 `release_config.json`：`version`/`packageName` → `0.1.0-rc2`、`expectedSourceHashes`、`guards`（QA total/passed 等）、`keyArtifacts`、可选的 copy 白名单（新增设计/规模验证文档、截图等）。
2. 更新 `packaging/templates/**` 中所有数字/事实/版本线说明（rc2 新旗舰、6k 规模验证、Safari 状态、旧 rc1 冻结等）。
3. `python3 packaging/build_release.py` → 生成 `release/ssy-traceweave-0.1.0-rc2/`、归档、`build-result.json`（自动把 `LATEST.json` 的 `packageName` 重置为 rc2，`selfcheck=null`）。
4. `python3 packaging/run_selfcheck.py` → 必须 PASS；`python3 packaging/render_release_summary.py`。
5. rc2 的 `release/README.md` 模板 `RELEASE-SUMMARY.md` 若写死 rc1 事实需同步；`LATEST.json` 的 `versionState` 在 `render_release_summary.py` 中同时列 rc1（已交付冻结）与 rc2。rc2 完成前 `LATEST.json` 仍以 rc1 为当前交付归档。

## 已做的关键打包决定（审计可查）

- **只白名单复制**（config `copy[]`）；不 rsync 整仓。全局排除 `node_modules/.vscode-test/__pycache__/.build/.sources/.work/.git/.tools` 等；额外排除 `project_import/verification/file-api-raw`（包内仅占位 README）、`bridges/doxygen_xml/lab/adm/out` 与 `lab/adm/warnings.log`（内嵌原机绝对路径）、`docs/screenshots/tmp`、`vscode-extension/dist/test` 等。
- **脱敏**只作用于文本副本：仓库绝对前缀→`.`、本机用户目录→`~`；关键产物（`studio/dist/**`、模型、VSIX、PDF、`delivery-report.html`、`web/dist/index.html`）必须字节等于源（`immutableFiles` 断言 + 自检 pin）。staging 后对全部文本/文件名做禁止模式扫描（本机路径/用户名/私钥头/云令牌前缀等），0 命中才出包。
- **测试与包适配**：`project_import/verification/file-api-raw/<preset>/README.md` 占位让原测试 `test_demo_files_hashes_and_stats` 的目录存在断言在包内成立（原始回复不进包）；`bridges/doxygen_xml` 的 1 项真实 ADM lab 回归因原机绝对路径 XML 不随包由测试自身 `skipTest` 自动跳过（包内 26 通过 +1 SKIP，源工作区 27/27）。`tools/verify_release.py --run-tests` 如实把 SKIP 排除在 passed 计数外，`complete(no skips)=false`。
- **固定源守卫**：`build_release.py` 的 `expectedSourceHashes`/`guards` 与源不符即失败，防止打包期间 flagship/QA 静默漂移；rc1 的旧旗舰 257101…/QA247 由 staging 冻结 + `finalize_frozen_rc1.py` 保护。

## 当前 rc1 最终自检结果

见 `release/SELFCHECK.md`、`release/selfcheck-report.json`、`release/evidence/`、`release/LATEST.json` 与 `release/README.md`（最终数值由 `render_release_summary.py` 从实测报告渲染，不手工编造）。
