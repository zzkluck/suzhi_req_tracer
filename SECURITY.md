# 安全策略（Security Policy）

SSY TraceWeave 是内部试用候选（当前 `0.1.0-rc2`），不是认证产品；演示数据为合成数据。我们重视仓库、发布包与使用方数据的保密性、完整性和可用性。

## 支持版本

| 版本 | 支持状态 |
|---|---|
| `main`（开发分支） | 接受安全报告与修复；以最新 `main` 为准 |
| `0.1.0-rc2` | **当前**内网试用候选；只针对该冻结快照做安全评估与新候选修复，不在原归档上热改 |
| `0.1.0-rc1` | **历史、不再修补**；仅保留用于追溯，请优先升级到 rc2 或后续新候选 |
| 更早/其他分支或 fork | 不支持 |

安全修复不会覆盖已冻结的 rc1/rc2 归档；修复进入新候选（如 rc3+）并记录新指纹。

## 报告漏洞：请走私密渠道

- **不要**在公开 Issue、PR、讨论、截图或日志中披露可利用细节、真实需求/源码、凭证或客户上下文。普通 bug 才用公开 issue 模板。
- 首选启用本仓库的 **GitHub Private Vulnerability Reporting**（仓库 `Settings → Security → Private vulnerability reporting`，组织方案需支持）；启用后通过 `Security → Advisories → Report a vulnerability` 私密报告。
- 本项目不虚构安全邮箱。若私有报告暂不可用，请通过你们与仓库管理员既有的内部私密渠道联系维护者，并先只发送最小化、脱敏的摘要；由管理员在 GitHub 组织账号/安全公告中建立私密线程。
- 请提供：受影响版本/commit、攻击面（如离线 HTML、XAML/CSV/Doxygen XML 解析、VSIX、打包脚本）、合成最小复现、影响评估、是否已告知其他方。**不要**附带真实凭证或未脱敏的真实项目数据。
- 维护者目标（非法律承诺）：在可行范围内尽快确认并私下沟通处置；修复后经协调再披露，并致谢报告者（如愿意）。

## 资产与信任边界

- **纯离线/只读为设计目标**：Studio/Web 为静态单文件应用，不连后端、无遥测/CDN；引擎/转换器应只读输入并写显式 `--out`。任何绕过这些边界的发现都值得报告。
- **不可信输入**：CSV（DOORS 快照/链接）、Doxygen XML、GTest XML/运行清单、CMake File API 回复、模型 JSON、仓库文件路径与名称都可能恶意；注意 BOM/公式注入/NaN/超大整数/symlink/路径穿越/实体扩展等。请用合成数据。
- **`codeContents` 等模型内容是敏感源码数据**：模型内含源码片段、路径与需求文本。不要提交真实项目模型，不要上传到 issue/外部服务，发布前按合成数据/脱敏规则审计。
- **凭证与秘密**：DOORS/DXL 账户、Windows 导出代理凭证、GitHub token、SSH 私钥、`.env`、cookie、浏览器 Trust Tokens/Profile 一律不入库、不进 Release、不进日志。`.gitignore` 已排除 `.env*`、`*.pem`、`*.p12`、`.local/` 等，但忽略规则不是保密措施——不要放到工作区。
- **本地浏览器数据**：`vscode-extension/.vscode-test/**`、Playwright 用户数据/缓存包含 profile/cookies，只在本机；不得打包或提交。
- **原始审计材料**：`verification/**`、`project_import/verification/file-api-raw/**` 等含多轮原始日志/本机路径，只作为本地审计原件保留，不入 Git。历史发布证据/部分真实工具输出可能保留作者机的 `/Users/...` 路径（无凭证）；详见 [docs/operations/workspace-and-git.md](docs/operations/workspace-and-git.md)。

## 供应链与发布卫生

- 依赖由各组件 `package-lock.json` 锁定；CI 用 `npm ci`。启用 GitHub **Dependabot alerts/security updates**（见 `.github/dependabot.yml`）并审查更新，不盲目合并。（仓库为私有；GitHub 高级安全功能取决于组织方案。）
- 建议为仓库启用 **Secret scanning / Push protection**（若组织方案支持）、限制 Actions 权限为只读（默认工作流已声明 `permissions: contents: read`）、保护 `main`（PR + review + required checks + 禁止 force-push/删除）。详见 [docs/operations/git-and-github-workflow.md](docs/operations/git-and-github-workflow.md)。
- 发布前检查（维护者）：`git status` 干净、无忽略产物被强制添加；扫描秘密/本机路径/真实数据；在干净 clone 重跑测试；复核归档 SHA-256 与 `docs/releases/` 一致；确认许可/第三方 NOTICE 已由源所有者与法务复核。**公开仓库前必须完成法务与数据所有者批准**；当前建议保持私有。
- `packaging/release_config.json`、`packaging/history/rc1/release_config.json`、`deployment-guide/rc2/release-config.preview.json`、`deployment-guide/build.py` 中出现的 `/Users/...`/`zzkluck`/`Trust Tokens` 等字符串是**脱敏/发布前守卫模式与测试样例**，不是凭证或真实 cookie；保留是为了阻止打包泄漏。

## 范围之外

真实适航认证、DO-330 资格、真实 IBM Rational DOORS/DXL/Windows 代理或现场环境渗透测试不在本项目当前能力范围；所有合成演示不构成符合性证据。请勿在测试中访问未授权的系统或上传真实数据。
