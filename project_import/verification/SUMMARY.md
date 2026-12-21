# CMake 项目导入切片 · 验证摘要（真实运行）

> SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件。ADM 数据为合成演示，非适航证据。

验证环境（本机实跑）：macOS `Darwin-arm64`，CMake `4.3.3`（`/opt/homebrew/bin/cmake`），Ninja `1.13.2`，AppleClang `17.0.0.17000603`，Python `3.14.6`。关键时间戳：demo `generatedAt` 固定为 `2026-11-18T00:00:00Z` 以复现；验证运行记录日期 2026-12-17。

## 验收结论

| 项目 | 结果 | 证据 |
| --- | --- | --- |
| 真实 CMake File API codemodel-v2（不是正则/glob） | 三 demo preset 实际 configure，读取 index/codemodel/target/toolchains/cache reply | `demo-run.log`；`file-api-raw/<preset>/`；scan `cmake.version/generator/preset/buildType` |
| `cmake --preset` 工程真实可配置、可构建 | `adm-core`、`adm-ext-diag`、`adm-with-tests` configure 与 `cmake --build` 全成功；core 8 TU、ext 9 TU 编入 `libadm_core.a`；with-tests 生成 `adm_tests` | `preset-build-verification.log` |
| 主机 smoke test 真实执行 | `ctest --test-dir project_import/.work/preset-verify/adm-with-tests --output-on-failure` 1/1 通过，0 失败；直接运行 `adm_tests` 输出 `ADM CMake smoke test: PASS (synthetic demo)` 退出 0 | `preset-build-verification.log` |
| 三配置范围差异正确 | core 8 TU+1 header；ext 9 TU+2 headers（仅新增 `src/adm_ext_diag.c`、`include/adm_ext_diag.h`）；with-tests 总 2/纳入 1，测试文件被列为 excluded 不入生产证据 | 下表；`tests.log` 中 TestDemoPresetsRealCMake |
| 真实冻结 engine 端到端 | 三模型全部 canonical `traceweave/v1`、`demo:true`，真实 `traceweave_engine verify` 每份退出 0 | `demo-run.log`；下表；TestEvidenceFromIncludedScope |
| 范围实质影响证据 | ext 多 013 orphan 后 validLocations 仍 14、totalAnnotations 16、orphans2、issues2、覆盖不变 83.3%；with-tests 与 core 证据字节完全相同（sha 相同）；反事实错误纳入测试则 validLocations 15/totalAnnotations 16（仅测试内临时，不交付） | engine 模型；`tests.log` |
| 离线读取已有 reply 不调用 CMake | `--no-configure` mock 禁 `subprocess.run` 成功；`--from-existing-reply` CLI 在 `PATH=/nonexistent` 下成功；外部 CI reply 无 sidecar 时 preset 不猜（null） | `tests.log` TestOfflineExistingReply |
| 错误场景结构化、非零退出、不写半成品 | 不存在路径、无 CMakeLists、非 CMakeLists 文件、坏 preset、非法 -D、真实 `CONFIGURE_FAILED` 均 exit2 单行 JSON、不创建/不覆盖 out；已有 sentinel 原样、无临时残留 | `tests.log` TestStructuredFailures |
| 生成物识别、多配置选择、目标覆盖 | 真实 `file(GENERATE)` 编译的生成 TU 标 generated 且 excluded、注释不算证据；真实 `Ninja Multi-Config` 未 `--config-name` 报错列 available，显式 Release 成功；`--exclude-target adm_core`/`--include-target adm_tests` 生效 | `tests.log` TestGeneratedSourcesAndExplicitSelection |
| 交付 JSON 无绝对用户路径泄漏 | demo JSON、onboarding、evidence 均无 `/Users/`、本机 ROOT、`/private/var/`；哈希/字节数匹配；onboarding 内嵌 scan 同落盘 | TestCommittedDemoArtifacts；`demo-summary.json` |
| 自动 unittest 总计 | **26 tests，26 ok，0 fail/error/skipped；本机约 3.7 秒**；真实 configure+engine 非 mock | `tests.log`（`Ran 26 tests in 3.665s` / `OK`） |

## Demo 产物、统计与哈希（`project_import/build/demo/`）

| preset | buildType | defines | targets 纳入/总 | included TU | included headers | generated | excluded | 唯一列出 | 纳入文件 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `adm-core` | Release | `ADM_ENABLE_EXT_DIAG=OFF`, `ADM_BUILD_TESTS=OFF` | 1/1 | 8 | 1 | 0 | 0 | 9 | 9 |
| `adm-ext-diag` | Release | `ADM_ENABLE_EXT_DIAG=ON`, `ADM_BUILD_TESTS=OFF` | 1/1 | 9 | 2 | 0 | 0 | 11 | 11 |
| `adm-with-tests` | Debug | `ADM_ENABLE_EXT_DIAG=OFF`, `ADM_BUILD_TESTS=ON` | 1/2 | 8 | 1 | 0 | 1 | 10 | 9 |

`adm-with-tests` 排除项：`tests/adm_cmake_smoke_test.c`，`roles:["translation_unit"]`, `languages:["C"]`, `targets:["adm_tests"]`, `scope:"test"`, `included:false`, `reason:"excluded:test-target"`, `generated:false`，真实注释观察 `@satisfies SSY-LLR-001` line 22。`adm_tests` 为 `EXECUTABLE`、`scope:"test"`、`included:false`。`adm-ext-diag` 的 `src/adm_ext_diag.c` 注释观察 `@satisfies SSY-LLR-013` line 39；真实编译组 defines 含 `"ADM_ENABLE_EXT_DIAG=1"`。core 不列出未参与 active config 的 disabled 分支/测试文件。

| Engine 模型（同目录 `evidence-<preset>.traceweave.json`） | req | covered | gaps | coveragePct | validLocations | orphanReferences | totalAnnotations | issues | codeFiles | 孤立引用 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `adm-core` | 12 | 10 | 2 | 83.3 | 14 | 1 | 15 | 1 | 9 | `SSY-LLR-099` @ `src/adm_health.c:42` `adm_fault_count_clear` |
| `adm-ext-diag` | 12 | 10 | 2 | 83.3 | 14 | 2 | 16 | 2 | 11 | `SSY-LLR-013` @ `src/adm_ext_diag.c:39` `adm_ext_diag_stale_channels`（未知 ID/候选核实）；`SSY-LLR-099` @ `src/adm_health.c:42` |
| `adm-with-tests` | 12 | 10 | 2 | 83.3 | 14 | 1 | 15 | 1 | 9 | `SSY-LLR-099`；与 core 证据字节完全相同 |

三配置 gaps 均为 `SSY-LLR-008`、`SSY-LLR-009`。模型 `schemaVersion:"traceweave/v1"`、`demo:true`、`generatedAt:"2026-11-18T00:00:00Z"`、项目名 `ADM 大气数据监控器（合成演示）`（engine 的 ADM config 元数据）。013 是合成注释线索，不是正式 LLR 正文，不是已批准需求，不自动写入 DOORS。

### SHA-256 / 字节数（与 `demo-summary.json` 一致）

| 文件（`project_import/build/demo/`） | bytes | SHA-256 |
| --- | --- | --- |
| `scan-adm-core.json` | 21655 | `41367bc7c1c3553508141c27b39ede0fab3d46ad98661485fc1b4adb334f2091` |
| `evidence-adm-core.traceweave.json` | 80986 | `7d94d6cb44a56499ff112e8213c0f3a3738a0397dbccef6ff5d4a2e757fcb09a` |
| `scan-adm-ext-diag.json` | 25028 | `6d3100d10b6a2baf5b89f39a1a0026369dc0a0b89599661f128634687ba09dd1` |
| `evidence-adm-ext-diag.traceweave.json` | 87545 | `3c21e6d67fe8cf248264a6735e846ad5c27271b2d6cf4858494ed847829b53ba` |
| `scan-adm-with-tests.json` | 23770 | `166f31496973472e1f7551850d06f0d5bb0a09cce4e735bba833eef7f3b01e30` |
| `evidence-adm-with-tests.traceweave.json` | 80986 | `7d94d6cb44a56499ff112e8213c0f3a3738a0397dbccef6ff5d4a2e757fcb09a` |
| `onboarding-demo.json` | 98152 | `7d4dad5f43a9b900105bf448a8f5a44bc670278b194b346eb9a3d8d5ef25a173` |

`evidence-adm-core` 与 `evidence-adm-with-tests` 的 SHA 完全相同是隔离范围生效的字节级证明；ext 证据哈希不同且为 11 codeFiles。`onboarding-demo.json` 包含三份完整 scan；不包含三份大 evidence 原文（按 `evidencePath` 读取即可）。

## 产物/日志说明

- 真实运行日志是 `project_import/verification/demo-run.log`：由 `PYTHONPATH=project_import python3 -m traceweave_import.demo` 实际产出，记录每个 preset 的等价值 CLI、scan summary、include/exclude、target 类型/范围、staged 文件、engine stats/orphans/gaps、`engine verify` 退出 0、文件 SHA-256。
- `verification/demo-summary.json`：`traceweave.import-demo-summary/v1`，`generatedAt` 固定、`syntheticDemo:true`、`sourceRoot:"examples/cmake-adm"`、`presets.<name>` 含 displayName/description/generator/buildType/defines/summary/stats/scanSha256/evidenceSha256，`files.<repo-relative>` 含 role/preset/sha256/bytes。由 `demo.py` 用真实结果生成，不手写统计。
- `project_import/verification/tests.log`：真实 `PYTHONPATH=project_import python3 -m unittest discover -s project_import/tests -v > project_import/verification/tests.log` 输出；`Ran 26 tests in 3.665s` / `OK`，26 行 `... ok`。
- `project_import/verification/preset-build-verification.log`：用真实 `cmake --preset <name> -S examples/cmake-adm -B project_import/.work/preset-verify/<name>` 三预设 configure/build + `ctest --test-dir ... --output-on-failure` + 直接 `adm_tests`；`100% tests passed, 0 tests failed out of 1`，`ADM CMake smoke test: PASS (synthetic demo)`，`[ctest exit 0]`，`[adm_tests exit 0]`，`overall=1`。日志含本机绝对构建目录与编译器探测行，是本地验证证据；验证用构建目录已清，`examples/cmake-adm` 无 `build/`。
- `project_import/verification/file-api-raw/<preset>/`：真实 CMake 写出的原始本地 reply 副本（index、codemodel、target、cache、toolchains 等）。**原始回复含本机绝对路径，仅作本地审计，不是给浏览器/外部交付的 scan 契约**；UI 应读 `build/demo/onboarding-demo.json` 或脱敏 scan。scan/aggregate/evidence 中已规范路径且测试断言无绝对用户路径。
- 交付清理：`project_import/build/demo/` 只保留 7 份 JSON；`project_import/build/cmake-work/`、`project_import/.work/`、`examples/cmake-adm/build/` 不保留，`__pycache__` 清理；不保留大构建缓存。报告/哈希/原始 File API 回复摘要/日志保留在本目录。

## 残余与未现场验证（不阻塞本机真实切片，生产推广前需补）

1. 仅 macOS arm64 + CMake 4.3.3 + Ninja + AppleClang 实测。真实嵌入式/交叉工具链、sysroot、交叉体系目标、Windows/Linux、Visual Studio/Xcode 多配置 IDE 等未现场验证；`cmake.system` 是扫描主机标签不是目标 triple，compiler 是从 toolchains reply 派生标签。合成 Ninja Multi-Config 只验证明确选择/拒绝猜测逻辑。
2. CMakePresets 支持透明子集（继承/generator/toolchainFile/环境/缓存变量/宏等）；`include`、`conditions` 等不支持的字段明确报错不静默；不能宣称覆盖全部 CMakePresets/Linux Windows 方言。File API 只请求消费的 codemodel-v2/cache-v2/toolchains-v1；真实工程不同 generator/目标类型/生成源 nuance 需现场样本验证。compile flags 是 fragments token 化，不是完整重放编译数据库；demo 只 C 单语言。
3. **fresh configure 会执行任意项目 CMake 代码**（脚本/工具链探测/execute_process 等），并非无副作用纯静态读取。只在受控一次性隔离副本、专用无凭证低权限 worker/容器里运行，限制网络与挂载。生产更推荐 CI 受控配置后取 `.cmake/api/v1/reply`，用 `--from-existing-reply` 纯标准库离线读；CI 配置阶段仍须隔离。原始 reply 含机器绝对路径，发布前脱敏。外部 CI reply 无 sidecar 时 preset 不猜（null），离线 defines 仅保守推 BOOL cache 选项。
4. 发现是 active configuration 的 CMake 编译图，不扫描未列入任何 target 的孤立磁盘文件，不配置分支其它 preset；禁止排除不是加密/隔离安全边界，而是证据范围策略，全部 targets/排除项/原因仍给审阅。命名 token 自动规则透明但为启发式，真实项目应人工确认目标并必要时 `--include-target/--exclude-target`。`--include-target` 的工程师覆盖会扩大证据边界，须慎重。
5. 轻量注释观察不是 engine 词法/需求结论；013 的 `@satisfies` 为合成候选线索，不伪造正式 LLR、不自动写 DOORS、不提高批准覆盖。DOORS 交接/提案与旗舰 UI 集成由对应角色消费本真实 artifact；本目录不包含他们的成品。跨机重跑可能因编译器 flags/CMake 版本改变 scan 字节哈希，上表哈希对应当前本机真实产物。
