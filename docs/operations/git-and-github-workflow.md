# Git 与 GitHub 多人协作流程

本仓库已于 2026-12-21 接入 GitHub 远端 **<https://github.com/zzkluck/suzhi_req_tracer>**（由 `zzkluck` 授权推送；原 `sushi_req_tracer` 已由 GitHub 重定向到新名）。默认分支 `main` 跟踪 `origin/main`，annotated tag `v0.1.0-rc2` 指向最初的 rc2 源码快照 `e7cf7925…`；后续 CI 可移植性/文档提交保留在 `main` 上，不移除或移动既有标签。仓库本地提交身份为 `zzkluck <zzkluck@qq.com>`；最初四个导入/协作文档提交保留中性作者 `SSY TraceWeave Maintainers <maintainers@traceweave.local>`。

> **可见性与法务提醒**：仓库在接入时被设置为 **Public**；项目文档默认建议 Private（航空文档、客户端上下文与代码指纹敏感，且 LICENSE/第三方 NOTICE 尚待源所有者/法务复核）。如希望限制访问，请在 GitHub 仓库 Settings → General → Danger Zone → Change repository visibility 改为 Private，并复核协作者/派生仓库权限。

首次推送已完成，下面的通用步骤保留给新维护者/重建远端时参考：

## 1. 首次接入私有 GitHub 仓库

1. 由组织 GitHub 管理员创建一个**空**私有仓库（名如 `ssy-traceweave`；**不要**勾选 Add README/.gitignore/License，避免与本地初始提交冲突）。只邀请必要协作者。
2. 维护者先在自己的 GitHub 账号设置 SSH key（`Settings → SSH and GPG keys → New SSH key`），本地验证 `ssh -T git@github.com`；也可用组织批准的 HTTPS + PAT/credential manager，不要把 token 写入仓库或 remote URL。
3. 在本地仓库设置**自己的**提交身份（覆盖中性初始身份，只写本仓库 `.git/config`，不要动全局配置）：
   ```bash
   cd /path/to/vscode_ext
   git config --local user.name  "你的名字或团队机器人名"
   git config --local user.email "你的 GitHub noreply 邮箱"
   git remote add origin git@github.com:<org>/<repo>.git
   git remote -v
   ```
   初始导入提交保留中性身份，不需要伪造个人邮箱；按组织政策以后可把初始导入归属到团队/组织。不要提交 `.git/config` 或 SSH 私钥。
4. 首次推送（先确认仓库确为私有、工作区干净）：
   ```bash
   git push -u origin main
   git push origin v0.1.0-rc2        # annotated tag，只标记源码快照，不含 release 归档
   ```
   `git push --tags` 不是必要且可能推送不应公开的本地标签；只推指定 tag。
5. 推送后核对远端：`git ls-remote origin` 应看到 `main` 与 `v0.1.0-rc2^{}`；GitHub 页面仓库仍为 Private；CI 在 `main` 上运行。

**没有远端时不要执行以上 push 命令。** 本仓库不包含任何外部凭证、不会自动创建仓库/Release；管理员完成授权后再操作。上传归档到 Releases 的步骤见 [docs/releases/README.md](../releases/README.md)（尚未上传）。

## 2. 仓库设置与分支保护（`main`）

在 GitHub 仓库 `Settings` 中建议配置：

- **Branches → Add branch protection rule / Rulesets** 对 `main`：Require a pull request before merging（Required approvals ≥ 1；有新提交时 dismiss stale approvals；Require review from Code Owners 仅在填好真实团队 handle 后启用）；Require status checks to pass（选 `python-core`、`frontend-build`，勾 Require branches to be up to date）；Require conversation resolution；Require linear history；可选 Require signed commits 视组织政策；**Do not allow bypassing** 对管理员也生效（按团队需要）；Restrict force pushes；Restrict deletions；只允许维护者/合并队列合并；建议合并后自动删除 head branch。
- **Actions → General**：Workflow permissions 选 **Read repository contents**（默认只读；`.github/workflows/ci.yml` 已声明 `permissions: contents: read`）；不需要允许 Actions 创建 PR/写仓库；只允许 GitHub 官方 actions 或组织白名单。
- **Security / Code security**（取决于组织方案）：启用 Dependabot alerts、Dependabot security updates；Secret scanning 与 Push protection；CodeQL 可选。私有仓库的高级安全功能可能需 GitHub Secret Protection/Code Security 付费方案或组织策略；未启用前靠本地审查与人工扫描。
- **Collaborators and teams**：仅给必要成员 Read/Write（maintainers 才 Admin）；用团队授权，离组即撤；不共享个人 token。
- **CODEOWNERS**：`.github/CODEOWNERS.example` 是带占位说明的模板；把 `@your-org/your-team` 替换成**真实存在的团队/用户 handle** 后另存为 `.github/CODEOWNERS`（不要直接启用示例里的假名字），再启用 review from Code Owners。
- **Private vulnerability reporting**：`Settings → Security` 开启；可再配 security advisory 通知。

## 3. 日常开发与合并工作流

```
Issue（bug/feature 模板，脱敏）或内部任务
  → 从最新 main 建短分支 feature/<主题> 或 fix/<主题>
  → 小步提交（建议 Conventional Commits）
  → 本地跑相关测试/构建（CONTRIBUTING §2）
  → push 分支 → 开 PR（自动带模板）→ CI: python-core + frontend-build 全绿
  → 至少 1 名 reviewer 批准、解决讨论、与 main 同步
  → Squash and merge → 自动/手动删除远端分支 → 本地 git switch main && git pull --ff-only && git branch -d <branch>
```

- 保护 `main` 后不要直接 push；本地 `pull.ff only` 避免意外 merge commit。同步远端用 `git fetch --prune`（本仓库已设 `fetch.prune true`）+ `git rebase origin/main`（个人分支）；冲突在自己的分支解决后 `git push --force-with-lease`，不要 force-push 共享分支或 `main`。
- PR 至少 1 人评审，涉及安全/资格数据/发布配置/工作流建议 2 人（代码所有者 + 维护者）。作者不能自我批准；紧急修复也走 PR（可事后复盘），不绕过保护。
- 提交建议 `feat:`、`fix:`、`docs:`、`test:`、`chore:`、`ci:`、`refactor:`；每个 PR 尽量小而聚焦，不混无关格式化；PR 描述写实际跑过的命令与结果，没有运行的验证如实说明。
- 修改代码/契约必须加或改测试；改动 release 配置/打包脚本需维护者评审并在临时 clone 重验证，不覆盖已冻结 rc1/rc2。

## 4. 版本、tag 与 GitHub Releases

- `v0.1.0-rc2` 是 **annotated tag**，指向包含 rc2 源码与文档的 `main` 提交；tag 只含源码快照。`release/**`、`node_modules/**`、`dist/**`、VSIX 被忽略/不入 tag。
- rc1/rc2 均已冻结（rc2 当前、rc1 历史不再修补）：**不重写历史、不 force-push main、不移动/覆盖已有 tag**。后续任何修改进入新分支并最终发新候选 rc3+（版本/归档由维护者按 `packaging/README.md` 在干净 clone 生成）。不创建不存在的 rc1 源码 tag。
- GitHub Releases：维护者创建 prerelease（当前无 GitHub Release 已创建）。建议 tag `v0.1.0-rc2`、标题/notes 取 [docs/releases/v0.1.0-rc2.md](../releases/v0.1.0-rc2.md)，上传 `release/ssy-traceweave-0.1.0-rc2.zip`、`.tar.gz` 与指南；上传后重下复核 SHA-256。具体命令与核对单见 [docs/releases/README.md](../releases/README.md)。Release 中不附 `release/LATEST.json`、自检日志或解压目录；VSIX 可作为可选资产附在 Release（非 Git），由维护者按需决定并在 notes 标明哈希。
- Release notes 写清“内部试用候选/非认证/合成数据/已知未实机边界”；不把 rc1 挂到 rc2 Release，不在 release 资产中夹带工作区快照或个人路径日志。

## 5. 秘密与数据保护

- 禁止提交凭证、`.env`、token、SSH key、cookie/Trust Tokens、浏览器 profile、真实 DOORS/DXL 导出、真实客户/适航源码；`model` 的 `codeContents` 等按敏感源码数据对待。详见 [SECURITY.md](../../SECURITY.md) 与 [workspace-and-git.md](workspace-and-git.md)。
- 所有正式 PR 经 CI；发布前额外人工扫描 tracked 文件无新增 `/Users/`、真实路径、秘密/真实数据（历史证据合规例外见 workspace-and-git §4）。
- 若误提交秘密：立即按 SECURITY 私密报告、撤销/轮换凭证（仅删 commit 不够）、由管理员清理历史；不要公开 issue 贴秘密。
- 公开仓库前：源 owner + 法务必须复核许可证/React MIT NOTICE/第三方声明/全部历史证据的本机路径及数据所有权；当前默认 Private，不授权擅自公开或上传数据。

## 6. 常见维护命令

```bash
git switch -c feature/my-change origin/main
# ... edit/test ...
git add <files>; git diff --cached --check; git commit
git push -u origin feature/my-change      # 开 PR；合并后删除远端分支
git fetch --prune
git switch main && git pull --ff-only
git log --oneline --decorate -5
git tag -n9 v0.1.0-rc2
git fsck --full
```

配置均保存在仓库本地 `.git/config`（`user.name`/`user.email` 为中性维护者身份、`pull.ff only`、`fetch.prune true`、`core.quotepath false`、`core.autocrlf input`、`commit.gpgsign false`）；未修改任何全局 Git 配置，不需要 GPG 签名。协作者可自行开启自己的签名策略，但不要覆盖已发布 tag/历史。
