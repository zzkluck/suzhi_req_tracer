# 发布资产与 GitHub Releases

最终冻结离线包（rc2 当前、rc1 历史）是**本地生成物/发布资产，不提交到 Git**。`release/**` 被 [`.gitignore`](../../.gitignore) 忽略但保留在作者机原位；新克隆的仓库不会包含这些文件，也不会包含 `studio/dist/**`、`web/dist/**`、VSIX。本页是仓库内可访问的发布摘要；**截至 2026-12-21，本仓库未创建/配置任何远端，GitHub Releases 尚未上传**，下面是维护者获授权后执行的步骤。

| 候选 | 状态 | 归档大小 / SHA-256（详见专项页） | 源码 tag |
|---|---|---|---|
| `0.1.0-rc2` | **当前**内网试用候选、冻结 | [v0.1.0-rc2.md](v0.1.0-rc2.md) | `v0.1.0-rc2`（annotated，仅源码快照；归档不在 tag 内） |
| `0.1.0-rc1` | **历史冻结**、不再修补、不覆盖 | [v0.1.0-rc1.md](v0.1.0-rc1.md) | 不创建；仓库没有 rc1 源码历史，禁止补造 tag |

## 获取方式

1. **GitHub Releases（协作者的首选）**：维护者把 rc2 的 `ssy-traceweave-0.1.0-rc2.zip`、`.tar.gz` 和离线指南上传到 `v0.1.0-rc2` Release 后，协作者从仓库右侧 **Releases** 下载；下载后必须用 [v0.1.0-rc2.md](v0.1.0-rc2.md) 中的字节数与 SHA-256 核对，不一致不要解压运行。
2. **本机作者工作区**：`release/ssy-traceweave-0.1.0-rc2.zip` 等仍在原处（被忽略），可离线使用 `packaging/tools/verify_release.py` 与解压副本内的 `SHA256SUMS` 复核。本仓库的干净 clone **没有** `release/`，因此历史文档/组件 README 中指向 `release/...` 的链接只在作者机有效；这不是仓库内容缺失。
3. **从源码重建（仅开发/复核，不替代冻结归档）**：干净 clone 后按各组件 README 构建本地 `dist/` 等，测试见 [repository-verification.md](../operations/repository-verification.md)。rc1/rc2 已定稿冻结，**不要**在作者工作区重跑 `packaging/build_release.py`、`packaging/run_selfcheck.py` 或指南/报告生成脚本去覆盖它们；任何修改进入新候选 rc3+。

## 维护者上传 GitHub Releases（尚未执行）

先在私有 GitHub 仓库准备好 `main` 与 annotated tag `v0.1.0-rc2`（见 [git-and-github-workflow.md](../operations/git-and-github-workflow.md)），然后从作者工作区（`release/` 存在）执行。两种方式二选一：

```bash
# 已在 GitHub 推送 main 与 v0.1.0-rc2 tag 后；本地已安装并登录 gh
gh release create v0.1.0-rc2 \
  --verify-tag --prerelease \
  --title "SSY TraceWeave 0.1.0-rc2 — 内网试用候选" \
  --notes-file docs/releases/v0.1.0-rc2.md \
  "release/ssy-traceweave-0.1.0-rc2.zip#SSY TraceWeave 0.1.0-rc2 离线包 (zip)" \
  "release/ssy-traceweave-0.1.0-rc2.tar.gz#SSY TraceWeave 0.1.0-rc2 离线包 (tar.gz)" \
  "release/ssy-traceweave-0.1.0-rc2/DEPLOYMENT-AND-USAGE-GUIDE.html#离线部署与使用指南 rc2"
```

也可以在 GitHub 仓库 **Releases → Draft a new release**：选择已有 tag `v0.1.0-rc2`、勾选 pre-release、粘贴 `docs/releases/v0.1.0-rc2.md` 的摘要，手动上传同样三个文件。上传前确认 `release/` 文件哈希仍等于本页专项摘要；上传后再从 Release 下载复核一次 SHA-256。不要上传 `release/ssy-traceweave-0.1.0-rc2/` 解压目录本身、`release/history/`、`release/evidence/`、`release/LATEST.json`（其中含本机绝对路径）或任何工作区快照；GitHub Release 资产只放最终归档与指南即可。rc1 如需提供下载，**不要**把它挂到 `v0.1.0-rc2`，也不要创建假的 rc1 源码 tag；留给维护者在受控内部存储或明确标注“仅历史资产”的单独 Release 中决定。

> `gh release create` 的 `#显示名` 语法为可选；若本机 `gh` 版本不识别，可改用 `--notes-file` + Web UI。上传不会自动发生在本仓库初始化中（无凭据、未授权外部写入）。

## 发布核对单

- [ ] 仓库保持**私有**，组织所有者/法务已复核许可、第三方 NOTICE 与数据敏感性（见 [SECURITY.md](../../SECURITY.md)）。
- [ ] `main` 干净、CI 通过；`git ls-files` 无 `release/`、归档、VSIX、`node_modules`、原始审计日志。
- [ ] tag `v0.1.0-rc2` 指向包含 `docs/releases/` 的源码提交；tag 只含源码，不含 49 MB 归档。
- [ ] 上传的 zip/tar.gz/指南 SHA-256 与本页专项记录一致；Release 标记为 prerelease/内部试用，不宣称为认证产品。
- [ ] rc1 历史归档原样保留，不重打包、不覆盖、不创建不存在源历史 tag。
- [ ] rc2 之后任何修改都另起 rc3+ 候选，不复用/覆盖本 Release 资产。
