# 参与 SSY TraceWeave 开发（Contributing）

感谢愿意一起改进 SSY TraceWeave（溯织）。本项目是**内部试用候选（当前 `0.1.0-rc2`）**，面向 DO-178C Level C 语境的离线需求—代码追溯；它不是认证产品，演示/测试数据均为合成或研究数据。请先读 [README.md](README.md) 的“关键边界”，再开始贡献。

- 仓库范围、忽略规则与重建方法：[docs/operations/workspace-and-git.md](docs/operations/workspace-and-git.md)
- 分支、PR、评审、发布流程：[docs/operations/git-and-github-workflow.md](docs/operations/git-and-github-workflow.md)
- 漏洞与敏感数据：[SECURITY.md](SECURITY.md)

## 1. 开发环境

| 工具 | 版本/说明 |
|---|---|
| Python | ≥ 3.10，只用标准库；CI 用 3.12，作者机实测 3.14.6 |
| Node.js / npm | Node 22（CI），`npm ci` 使用各组件 `package-lock.json` |
| CMake + Ninja + C/C++ 编译器 | 仅 `project_import` 的真实 configure 测试/演示需要；CMake preset 要求 ≥ 3.25，作者机实测 CMake 4.3.3 + Ninja 1.13.2 |
| Git | 2.50+（2.50.1 验证） |

Python 全套测试不需要 `pip install`，也不需要 Doxygen 或 GoogleTest 二进制（归档输出已随仓库提供）。Doxygen/DOORS/DXL、真实 VS Code 集成和 Playwright QA**不在**常规 CI 中。

首次克隆（建议先按文档建**私有**仓库并设好个人 Git 身份）：

```bash
git clone git@github.com:<org>/<repo>.git
cd <repo>
git config user.name  "你的名字或团队机器人名"
git config user.email "你的 GitHub noreply 或团队邮箱"
```

仓库初始导入提交使用中性身份 `SSY TraceWeave Maintainers <maintainers@traceweave.local>`（仅仓库本地配置，不是个人邮箱）。组织接手后可按内部政策把初始导入归属到团队/组织。

Node 依赖按组件安装（均被 `.gitignore` 忽略，不入库）：

```bash
(cd studio && npm ci)
(cd web && npm ci)
(cd vscode-extension && npm ci)
```

## 2. 本地测试与构建（与 CI 对齐）

### Python（仓库根执行）

```bash
# 引擎 R4：299 tests
python3 -m unittest discover -s engine/tests -v
# 层级追溯：78 tests
(cd hierarchy && python3 -m unittest discover -s tests -v)
# CMake 项目导入：26 tests（需要 cmake、ninja 和 C 编译器）
PYTHONPATH=project_import python3 -m unittest discover -s project_import/tests -v
# DOORS→onboarding：29 tests（依赖已追踪的 project_import/build/demo 与 onboarding/build/demo）
python3 -m unittest discover -s onboarding/tests -v
# DOORS CSV/链接契约：44 tests
python3 -m unittest discover -s doors/tests -v
# DOORS 快照同步原型：48 tests
(cd doors_sync && python3 -m unittest discover -s tests -v)
# Doxygen CSV→需求目录生成器：12 tests
python3 -m unittest discover -s doxygen/tools -p 'test_*.py' -v
# Doxygen XML 桥：27 tests
python3 -m unittest discover -s bridges/doxygen_xml/tests -v
# GTest 追溯研究原型：28 tests
(cd research/gtest && python3 -m unittest discover -s tests -p 'test_*.py' -v)
# 6k 规模实验：先生成不入库的大夹具，再跑 19 tests
python3 scale_lab/scale_data/generate.py --out-dir scale_lab/build
python3 -m unittest discover -s scale_lab/tests -v
```

`scale_lab/scale_data/generate.py` 是确定性的，在临时 clone 中重建约 28 MB 的 `scale_lab/build/`；这些夹具故意不入库。最终实际数字与跳过项以 [docs/operations/repository-verification.md](docs/operations/repository-verification.md) 为准。

### 前端与 VS Code 扩展（各自目录）

```bash
(cd studio && npm ci && npm run build)            # tsc --noEmit + vite build；产物 studio/dist/（忽略）
(cd web && npm ci && npm run build)               # tsc --noEmit + vite build；产物 web/dist/（忽略）
(cd vscode-extension && npm ci)
(cd vscode-extension && npm run typecheck)        # tsc --noEmit
(cd vscode-extension && npm run build)            # esbuild → dist/extension.js
# 已知基线问题：npm run test:unit 在本次实测为 23/24 通过、1 个既有失败（demo 副本较旧，
# 哈希与 engine/build/demo/trace-model.json 不同，见 docs/operations/repository-verification.md）；
# 未纳入 CI，待单独修复，不要在本 PR 中顺手改产品代码或删除断言。
(cd vscode-extension && npm run test:unit)
```

- `npm run build` 会写本地 `dist/`，**不要提交**；请改 `src/`、`public/`、配置或脚本，而不是 `dist/`。
- `studio/scripts/qa.mjs`、`web/scripts/qa.mjs`、`delivery-report/qa.mjs` 是可选的真实 Chromium QA，需要本地浏览器/Playwright 缓存与静态服务，不在 CI。可用 `CHROME_BIN` 指向任意 Chromium；不再内置作者机路径。
- `vscode-extension` 的真实 VS Code 集成/打包（`npm run test:integration`、`npm run package`）需要下载 VS Code 或 `@vscode/vsce`，不在默认 CI；历史结果保留在 `vscode-extension/verification/`。
- **不要**在冻结工作区里重新运行 `packaging/build_release.py`、`packaging/run_selfcheck.py`、`deployment-guide/build.py`、`delivery-report/build.py` 等发布/报告脚本：它们会覆盖已冻结的指南、报告或 `release/**`。要验证重建，请只在一次性 `git clone`/临时目录里运行。

## 3. 分支、提交与 PR

- `main` 受保护：**不直接 push**，所有改动走 Pull Request；需要至少 1 名有权限的 reviewer 批准、CI 绿灯、分支与最新 `main` 同步后再合并。合并用 **Squash and merge**，合并后删除远端分支。
- 使用短生命周期分支：`feature/<主题>`、`fix/<主题>`、`docs/<主题>`、`chore/<主题>`；尽量一个 PR 只做一件事，保持小而可审。
- 提交信息建议 [Conventional Commits](https://www.conventionalcommits.org/)：`feat: …`、`fix: …`、`docs: …`、`test: …`、`chore: …`；说明动机与边界，不写“fix stuff”。
- PR 描述请使用模板：摘要、变更类型、**实际运行的验证命令和结果**、安全/数据边界、文档影响、是否触碰冻结产物。
- 至少运行与你改动相关的测试；改动公共契约/生成器时请运行受影响的全部 Python 套件与前端构建。禁止为了让检查变绿而删除断言、跳过真实失败或提交生成的 QA 通过数字。
- 修改行为要有测试；纯文档/配置改动至少通过 CI 与本地链接检查。不要混入无关格式化或大规模重命名。

## 4. 绝对不能提交的内容

- `release/**`（rc1/rc2 归档、解压副本、自检证据、历史）、`verification/**` 原始红队多轮快照/日志。
- `node_modules/**`、`studio/dist/**`、`web/dist/**`、`studio/qa-artifacts/**`、`vscode-extension/dist/**`、`.vscode-test/**`、VSIX、`scale_lab/build/**`、`research/gtest/.build/**`、`.sources/**`、OS/Python 缓存。
- 真实适航/客户数据、真实 DOORS 导出/DXL 快照、凭证、cookie、Trust Tokens、私钥、`.env`、访问令牌，或带本机绝对路径的原始 File API 回复/日志。演示只用合成数据。`model` 的 `codeContents` 等即使来自合成演示也按源码敏感数据对待，不粘贴到公开 issue。
- 若需发布二进制：通过 GitHub Releases 上传，见 [docs/releases/README.md](docs/releases/README.md)。

## 5. 版本与发布资产

- `0.1.0-rc1`、`0.1.0-rc2` **已定稿冻结**（归档、根指南、报告、哈希均不可变）。不重建、不覆盖、不改写其正文或证据。
- 任何功能、文档或构建修改都进入**新候选** `0.1.0-rc3`（或后续版本）的分支/PR；版本号、发布包与校验清单由维护者按 `packaging/README.md` 在干净克隆中生成并复核。
- 源码标签（annotated tag，如 `v0.1.0-rc2`）只标记源快照；归档 `.zip/.tar.gz`、VSIX、解压包不是 Git 内容，作为 GitHub Release 资产分发。见 [docs/releases/v0.1.0-rc2.md](docs/releases/v0.1.0-rc2.md)。
- 不为 rc1 补造不存在的源码 tag 或历史提交。

## 6. 许可、第三方声明与法律边界

- 根 [LICENSE](LICENSE) 为 MIT 文本，逐字节复制自 `vscode-extension/LICENSE`（“Copyright (c) 2026 SSY TraceWeave local prototype contributors”）；仅覆盖项目贡献者的原创内容。
- 第三方组件/工具与许可汇总见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)（打包模板：`packaging/templates/THIRD-PARTY-NOTICES.md`）。其中 React/ReactDOM/scheduler 等 MIT 文本随内联 `dist` 分发前的保留义务、以及 root LICENSE/完整 NOTICE 的适用性**尚待源所有者与法务复核**；当前不是法律意见，也不声明已合规。
- 不要在未获授权时把仓库改为公开，或引入新的第三方代码/素材/许可。

## 7. 问题与讨论

- 普通缺陷/功能建议用 GitHub Issues 模板（附合成最小复现、预期/实际、环境；先脱敏）。安全问题**不要**公开开 issue，见 [SECURITY.md](SECURITY.md)。
- 提交前自查：`git status` 只包含预期文件；`git diff --cached --check` 无空白错误；没有把本地产物/绝对路径/秘密带入。
- 维护者尚未指定公开行为准则执行邮箱；在启用私有漏洞报告或行为准则前，请由组织账号管理员配置内部联系人，不要编造邮箱。
