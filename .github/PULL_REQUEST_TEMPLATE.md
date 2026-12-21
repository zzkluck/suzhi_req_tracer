## 摘要 / Summary

<!-- 这个 PR 解决什么问题？对应 issue/需求（如有）：Fixes #... -->

## 变更类型 / Type

- [ ] `feat` 新功能
- [ ] `fix` 缺陷修复
- [ ] `docs` 文档/证据
- [ ] `test` 测试
- [ ] `ci` / `chore` / 构建或仓库工程
- [ ] 其他：

## 验证（请写实际运行的命令与结果）/ Verification

<!-- 例：python3 -m unittest discover -s engine/tests -v → Ran 299 tests, OK -->
<!-- 前端：cd studio && npm ci && npm run build → exit 0 -->

- 命令与结果：
- 未运行的检查与原因（如真实 VS Code 集成/Chromium QA/真实 DOORS）：

## 安全、数据与冻结产物边界 / Safety checklist

- [ ] 未提交凭证、`.env`、cookie/Trust Tokens、私钥或本机绝对路径日志
- [ ] 未提交真实客户/适航/DOORS 数据；新增演示数据为合成或已明确授权
- [ ] 未提交 `release/**`、`node_modules/**`、`dist/**`、`.vscode-test/**`、`scale_lab/build/**`、`verification/**` 或原始 File API 回复
- [ ] 未修改/覆盖已冻结的 rc1/rc2 归档、根指南/报告/模型或证据正文；如有行为变化已另起新候选计划
- [ ] 已检查 `git status` / `git diff --cached --check`，只包含预期文件
- [ ] 需要时已更新许可/第三方声明并标明待法务复核状态

## 文档与影响范围 / Docs & impact

- [ ] 已更新受影响 README/docs 或说明不需要
- [ ] 已说明兼容性/迁移/性能/离线安全影响与未验证边界
- [ ] 无无关格式化或大范围重命名，PR 保持小而聚焦
- [ ] 至少 1 名 reviewer 已批准且 CI 绿灯后才合并（squash）；作者不自批/不直接 push `main`
