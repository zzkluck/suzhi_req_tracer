# 干净 clone 验证记录（2026-12-21）

验证者：仓库工程整理（repo-maintainer），在作者机 **一次性 `git clone` 到 `/tmp`** 的副本上执行；没有在冻结工作区重跑任何打包/报告生成脚本，没有推送或创建 GitHub 仓库/Release。

## 环境

- macOS arm64（Darwin），Python **3.14.6**，Node **v24.13.0**，npm **11.12.1**，CMake **4.3.3**，Ninja **1.13.2**；git 2.50.1。（CI 工作流声明 Python 3.12、Node 22：**尚未在 GitHub Actions 或本地 3.12/22 实际运行**。）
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
| `vscode-extension`: `npm run test:unit`（`node --test dist/test/unit.test.js`） | **rc 1：24 tests，23 pass，1 fail**。失败 `loads the real final engine model copy (schema, identity, stats)`：断言 demo 副本与 `engine/build/demo/trace-model.json` 字节相同。实测 SHA-256 `2edd708a…1db65`（`vscode-extension/demo-workspace/.traceweave/trace-model.json`）≠ `524f4012…716e39`（引擎最终模型）；根 README 已说明扩展内置副本是较早演示副本（仅生成时间不同、统计相同）。作者工作区原始两文件哈希已不同，属**基线既有缺陷/过时断言**，不是 Git 整理引入，本次未改产品代码或测试断言。 |

- **CI 范围**：`.github/workflows/ci.yml` 的 `frontend-build` 对 studio/web 跑 `npm ci && npm run build`；对 vscode-extension 只跑 `npm ci && npm run typecheck && npm run build`（上述三项本地 rc 0）。**有意不纳入 `npm run test:unit`**，避免把上述既有失败变成必红检查；需另立 issue 决定是同步较早 demo 副本并在分发时保留 MIT 许可文本，还是修正断言/文档。修复前不要把 24/24 写成当前结果（`vscode-extension/verification/SUMMARY.md` 的 24/24 是作者机历史记录，当时副本字节相同；现在实测为 23/24）。
- `npm` 首次尝试因沙箱不能写作者主目录 `~/.npm` 日志失败，随后用 `npm_config_cache=/tmp/... npm_config_logs_dir=/tmp/...` 重试成功；未改仓库文件、无全局配置改动。

## 明确未运行/未验证（不宣称通过）

- **GitHub Actions 没有实际在 GitHub 上运行**：无远端、无凭据、未 push/未创建仓库。`.github/workflows/ci.yml` 只做了 YAML 语法解析（Ruby Psych）与本地等价命令实测；ubuntu-latest、Python 3.12、Node 22、全新 npm registry 下载的 CI 环境未验证。`project_import` 在 Linux/GCC 的 CMake configure 与 mac 结果可能有平台差异；CI 可能首次运行需调整。
- 未运行 Chromium/Playwright QA（studio 276、web 30、deployment-guide QA、delivery-report/qa、scale_lab UI probe 等）；未运行真实 VS Code extension-host 集成（18/18 历史）、`vsce package`/安装；未运行 Doxygen/DOORS 实机、Windows PowerShell/DXL/DOORS 真实集成。
- 未运行 `packaging/build_release.py`、`packaging/run_selfcheck.py`、`render_release_summary.py`、`deployment-guide/build.py`、`delivery-report/build.py`、`onboarding/build-demo.py` 等会写冻结产物/大生成的脚本；未重建/移动/删除 `release/**`。未提交任何 release 归档。
- 未验证 GitHub 分支保护、Secret scanning、Dependabot、Private vulnerability reporting 是否可用（需组织设置/付费方案）；未执行任何 push/PR/Release 创建。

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
