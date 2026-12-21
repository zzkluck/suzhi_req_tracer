# file-api-raw 占位说明（不随包原始回复）

本目录是发布包里的**占位目录**，不包含 CMake File API 原始回复文件（`reply/` 下的 codemodel/target/toolchain/cache JSON 等）。

原始 `project_import/verification/file-api-raw/**` 回复内嵌本机绝对路径，按发布脱敏/排除规则**不随内网包分发**；对应真实 demo 的扫描、证据与交接结果仍完整随包，位于：

- `project_import/build/demo/`（`scan-*.json`、`evidence-*.traceweave.json`、`onboarding-demo.json`）
- `onboarding/build/demo/`（各场景交接 JSON / 指南 / 候选 CSV）
- `project_import/verification/SUMMARY.md` 与脱敏日志

包内 `project_import/tests` 有一条断言只检查该目录存在；为保留原测试不改写，这里保留空占位与说明。需要复查原始 File API 回复时，请在源工作区查看，或在隔离副本中用 `traceweave_import` 的 `--from-existing-reply`/受限 `--build-dir` 自行重新生成（见 `project_import/README.md`）。
