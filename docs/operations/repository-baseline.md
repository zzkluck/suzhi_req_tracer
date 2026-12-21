# 仓库基线记录（`v0.1.0-rc2`）

核对日期：2026-12-21（Asia/Shanghai）。本文记录 Git 初始化和干净 clone 验证时的基线；**实际测试结果、环境与未运行边界见 [repository-verification.md](repository-verification.md)**。

## 提交与标签

| 项目 | 值 |
|---|---|
| 默认分支与远端 | `main` 跟踪 `origin/main`；`origin = https://github.com/zzkluck/suzhi_req_tracer.git`（2026-12-21 首次推送；原 `sushi_req_tracer` 由 GitHub 重定向到新名） |
| 初始导入 `e61a8ef` | `chore: import SSY TraceWeave rc2 source and verified docs`；1032 tracked files、51,299,326 bytes（48.92 MiB） |
| `25efd86` | `chore: add GitHub collaboration, CI and release documentation`（LICENSE、协作/安全/发布摘要、CI/模板、README 范围说明） |
| `474b8f9` | `test: rebase archived Doxygen XML paths for clean clones`（仅 `bridges/.../tests/test_bridge.py`；产品代码与归档 XML 字节未改） |
| `v0.1.0-rc2` | **annotated tag**，指向包含验证记录与最终 CI 范围的 `main` HEAD；只标记源码快照，不含 `release/**` 归档/`dist`/VSIX。实际 commit 与 tag 对象以 `git rev-parse v0.1.0-rc2` / `git show v0.1.0-rc2` 为准（tag 正文不能包含自身指向的 commit 哈希）。 |
| 本地身份 | 仓库本地 `zzkluck <zzkluck@qq.com>`（首次推送后按所有者提供的信息设置，无全局 Git 配置修改）。最初四个提交保留中性作者 `SSY TraceWeave Maintainers <maintainers@traceweave.local>`；后续提交 `fa4ef784` 修复 CI 中过窄的 CMake 版本断言（仅测试），由 `zzkluck` 提交。 |

## 范围与完整性

- 白名单：正式源码、测试、文档、可复现配置、小型冻结 demo/证据输入；详细目录地图见 [workspace-and-git.md](workspace-and-git.md)。
- 最终 tracked 文件计数/总字节与最大 tracked 文件：见 [repository-verification.md](repository-verification.md) 的“基线统计”；复算命令：
  ```bash
  git ls-files | wc -l
  git ls-files -z | xargs -0 stat -f '%z' | awk '{s+=$1;n+=1} END {printf "%d files, %d bytes (%.2f MiB)\n",n,s,s/1048576}'
  git ls-files -z | xargs -0 stat -f '%z %N' | sort -nr | head -10
  ```
- 忽略但保留：`release/**`（316 MB du / 1,725 文件，冻结）、`verification/**`、`node_modules/**`、`studio/dist/**`、`web/dist/**`、`studio/qa-artifacts/**`、`vscode-extension/dist/**`、`.vscode-test/**`、`scale_lab/build/**`、`research/gtest/.build|.sources/**`、原始 File API 回复、未引用 raw 截图。`release/**` 1,725 个文件 SHA-256 清单初始化前后一致，根 `delivery-report.html` / 两代指南哈希前后一致（见验证记录）。
- 未提交任何归档、压缩包、PDF、SQLite、VSIX、node_modules、`.DS_Store`、`__pycache__`、原始 QA 截图或秘密凭证；`.gitattributes` 保护 CSV BOM/CRLF 与冻结证据字节。
- 初始导入前的安全/路径清理：删除现存 `.DS_Store`/`__pycache__`/`*.pyc`；QA 脚本去除作者主目录硬编码（`CHROME_BIN`/`PYTHON_BIN`/HOME）；相关 README 路径改为相对/占位。历史冻结证据与守卫配置中的作者机绝对路径（非秘密）原样保留并记录说明；未改任何冻结 HTML/模型/归档字节。

## 基线标签范围（非归档）

`v0.1.0-rc2` 对应“源码 + 文档 + 仓库工程配置”的 rc2 快照，不意味着 GitHub 上已创建 Release 或上传归档。发布资产指纹见 [docs/releases/v0.1.0-rc2.md](../releases/v0.1.0-rc2.md)；上传步骤待维护者获授权执行。rc1 为历史冻结，不为它创建源码 tag。

## 后续操作

默认分支保护、私有 GitHub 仓库接入、远端添加/首次 push 见 [git-and-github-workflow.md](git-and-github-workflow.md)；参与贡献见 [CONTRIBUTING.md](../../CONTRIBUTING.md)。任何 rc2 后修改进入新分支并另发 rc3+，不重写/移动已有提交与 tag。
