# TraceWeave CMake 项目导入：后端发现引擎、真实原型与合成演示

> **SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件**
>
> `examples/cmake-adm` 是为 SSY TraceWeave（溯织）项目导入演示而人工编写的合成 CMake 工程。它的 8 个核心产品 `.c` 与 `include/adm.h` 原样复制自现有 `examples/air-data-monitor`（未改原目录）；新增的可选诊断模块、测试和预设只为演示“编译配置如何改变源代码范围”。所有 ADM / DOORS 内容均为合成演示，不构成任何适航符合性、审查、批准或认证证据。

本目录交付**可运行的真实纵向切片**：

```text
CMakeLists + CMakePresets.json
  ──(真实 cmake -S -B -G -D configure，写 File API query)──▶ .cmake/api/v1/reply/codemodel-v2-*.json + target JSON + cache/toolchains
  ──(纯 Python 标准库 importer)──▶ traceweave.project-scan/v1 JSON
  ──(只把 included 人工源文件 + requirements 复制进隔离临时 stage)──▶ 未修改的冻结 traceweave_engine build CLI
  ──▶ canonical traceweave/v1 evidence model ──▶ DOORS 交接（doors-onboarding）/ 平台界面（visual-director）
```

**只改动了 `project_import/**` 与 `examples/cmake-adm/**`。** `engine/**`（冻结 R4/299 tests）、`studio/**`、`web/**`、`docs/**`、原 `examples/air-data-monitor/**` 都没有修改。导入引擎只用 Python 3 标准库（通过 `subprocess` 调用本机 CMake 和冻结 engine CLI），未安装第三方包。

---

## 1. 立即使用的真实产物

以下均已在本机用真实 CMake configure 与冻结 engine 生成；不是 mock，不含绝对用户路径。`generatedAt` 固定为 `2026-11-18T00:00:00Z` 便于字节级复现。

| 产物（仓库根相对） | 内容 | SHA-256 |
| --- | --- | --- |
| `project_import/build/demo/onboarding-demo.json` | **前端首选**聚合 `traceweave.onboarding-demo/v1`：三配置元数据 + 完整 scan 对象 + 证据统计 + 文件哈希 | `7d4dad5f43a9b900105bf448a8f5a44bc670278b194b346eb9a3d8d5ef25a173` |
| `project_import/build/demo/scan-adm-core.json` | `traceweave.project-scan/v1`，生产核心 | `41367bc7c1c3553508141c27b39ede0fab3d46ad98661485fc1b4adb334f2091` |
| `project_import/build/demo/evidence-adm-core.traceweave.json` | canonical `traceweave/v1`，`demo:true` | `7d94d6cb44a56499ff112e8213c0f3a3738a0397dbccef6ff5d4a2e757fcb09a` |
| `project_import/build/demo/scan-adm-ext-diag.json` | 同上，开启外部诊断 | `6d3100d10b6a2baf5b89f39a1a0026369dc0a0b89599661f128634687ba09dd1` |
| `project_import/build/demo/evidence-adm-ext-diag.traceweave.json` | canonical `traceweave/v1`，多出 LLR-013 孤立引用 | `3c21e6d67fe8cf248264a6735e846ad5c27271b2d6cf4858494ed847829b53ba` |
| `project_import/build/demo/scan-adm-with-tests.json` | 同上，CMake 配置了 `adm_tests`，默认范围排除测试 | `166f31496973472e1f7551850d06f0d5bb0a09cce4e735bba833eef7f3b01e30` |
| `project_import/build/demo/evidence-adm-with-tests.traceweave.json` | canonical `traceweave/v1`，与 core 字节相同（隔离范围证明） | `7d94d6cb44a56499ff112e8213c0f3a3738a0397dbccef6ff5d4a2e757fcb09a` |

机器可读哈希/统计在 `project_import/verification/demo-summary.json`；真实运行日志、测试日志、preset build/ctest 验证和原始 File API 回复在 `project_import/verification/`（见 §9）。

### 三套真实结果（数字均为实际运行值）

| preset | 配置 | CMake targets | 纳入生产证据 | 排除/生成 | Engine 证据 stats |
| --- | --- | --- | --- | --- | --- |
| `adm-core` | C11 · `Release` · `ADM_ENABLE_EXT_DIAG=OFF` · `ADM_BUILD_TESTS=OFF` | 总 1 / 纳入 1：`adm_core` STATIC_LIBRARY | **8 个翻译单元**（`src/adm_alert.c`, `adm_altitude.c`, `adm_config.c`, `adm_health.c`, `adm_input.c`, `adm_monitor.c`, `adm_output.c`, `adm_watchdog.c`）+ **1 个头文件** `include/adm.h` = 9 文件 | `excluded=0`，`generated=0`；测试/可选模块不在 active codemodel，未列入 sources | `requirements=12, covered=10, gaps=2 (SSY-LLR-008/009), coveragePct=83.3, validLocations=14, orphanReferences=1 (SSY-LLR-099), totalAnnotations=15, issues=1` |
| `adm-ext-diag` | C11 · `Release` · `ADM_ENABLE_EXT_DIAG=ON` · `ADM_BUILD_TESTS=OFF` | 总 1 / 纳入 1：`adm_core` | core 9 + `src/adm_ext_diag.c` + `include/adm_ext_diag.h` = **9 TU + 2 headers = 11 文件** | `excluded=0`，`generated=0` | `requirements=12, covered=10, gaps=2 (008/009), coveragePct=83.3, validLocations=14, orphanReferences=2 (013,099), totalAnnotations=16, issues=2` |
| `adm-with-tests` | C11 · `Debug` · `ADM_ENABLE_EXT_DIAG=OFF` · `ADM_BUILD_TESTS=ON` | 总 2 / 纳入 1：`adm_core`（production, included）；`adm_tests` EXECUTABLE（test, excluded） | 仍为 core 的 **9 文件**（8 TU + 1 header） | `excluded=1`：`tests/adm_cmake_smoke_test.c`，`scope:"test"`, `reason:"excluded:test-target"`, `generated:false`；`generated=0` | `requirements=12, covered=10, gaps=2 (008/009), coveragePct=83.3, validLocations=14, orphanReferences=1 (099), totalAnnotations=15, issues=1` |

几点解读：

- **配置真的改变范围**：core 的 `summary.uniqueSourceFiles=9`、`includedSourceFiles=9`、`llrIdsObserved=11`、`annotationsObserved=15`；ext-diag 为 `11`、`11`、`12`、`16`。唯独 ext-diag 的 File API target 里出现 `src/adm_ext_diag.c` / `include/adm_ext_diag.h`，并真的把它们编译进 `libadm_core.a`。
- **可选源 `src/adm_ext_diag.c` 带真实 Doxygen 线索**：`@brief` 说明“对启用的扩展诊断通道做样本年龄陈旧筛查”，`@details` 给出候选意图边界、参数/返回说明、合成声明，并带 `@satisfies SSY-LLR-013`（实际在文件第 39 行）。它**不是正式 LLR 正文**；`SSY-LLR-013` 不在现有 12 条 DOORS 快照内，因此冻结 engine 把它记为**孤立引用**：`orphans[0]` 为 `{requirementId:"SSY-LLR-013", file:"src/adm_ext_diag.c", line:39, symbol:"adm_ext_diag_stale_channels", uid:"loc-0009", evidence:"@satisfies SSY-LLR-013"}`。这给 DOORS 交接一个真实“待人工核实 / 候选新增需求”的输入，**不**自动创建需求、不表示 013 已被批准，也不提高覆盖率（validLocations 仍 14、covered 仍 10）。原有孤立引用 `SSY-LLR-099`（`src/adm_health.c:42`, `adm_fault_count_clear`）在 core/ext/with-tests 均仍存在。
- **测试默认排除但完整列出**：`adm-with-tests` 的 `scan.targets` 同时有 `adm_core` 和 `adm_tests`；`excludedSources` 明确列出 `tests/adm_cmake_smoke_test.c`。该测试文件含 `@satisfies SSY-LLR-001`（第 22 行），但 `summary.llrIdsObserved/annotationsObserved` 只统计 included，所以仍是 11/15。证据模型与 core **字节完全相同**（哈希相同）证明隔离 staging 没复制测试。
- **排除不是口头声明，而是有反事实测试**：`TestEvidenceFromIncludedScope.test_counterfactual_including_test_target_would_change_valid_locations` 把测试错误标为 included 后，真实 engine 得到 `validLocations=15`、`totalAnnotations=16`（core 是 14/15）。因此默认范围排除测试是实质影响证据边界的控制。该错误范围模型只写临时目录，不是交付产物。

---

## 2. 快速开始：演示工程与 importer 的确切命令

以下命令都在**仓库根**执行。首次验证环境（作者机，仅作记录）：macOS Darwin-arm64、`/opt/homebrew/bin/cmake` 4.3.3、Ninja 1.13.2、AppleClang 17.0.0.17000603、Python 3.14.6。代码语法要求 Python ≥ 3.10。

### 2.1 直接看/配置 CMake 合成工程

```bash
# 查看真实 CMake 预设；configure 会按 CMakePresets.json 的 binaryDir 写到 examples/cmake-adm/build/<preset>
cd examples/cmake-adm
cmake --preset adm-core
cmake --preset adm-ext-diag
cmake --preset adm-with-tests

# 可选：主机 arm64 验证构建（真实产物只用于演示，不是嵌入式交叉工具链交付）
cmake --build --preset adm-core
cmake --build --preset adm-ext-diag
cmake --build --preset adm-with-tests
ctest --preset adm-with-tests --output-on-failure
```

若不想在 `examples/cmake-adm/build` 留缓存，可像本项目验证日志那样在仓库根用 `-B project_import/.work/preset-verify/<preset>` 覆盖二元目录。**交付时 `examples/cmake-adm/build` 不存在**；本项目验证用的 `project_import/.work/preset-verify` 已清理，真实配置、构建日志保留在 `project_import/verification/preset-build-verification.log`：三预设均 configure 成功；`adm_core` 生成 `libadm_core.a`（core 编译 8 TU，ext-diag 编译 9 TU），`adm-with-tests` 生成 `adm_tests` 且 `ctest` 1/1 通过、直接运行打印 `ADM CMake smoke test: PASS (synthetic demo)`、退出 0。完整 CTest 测试目标是主机演示 smoke test，不代表适航测试或覆盖率。

预设定义在 `examples/cmake-adm/CMakePresets.json`（version 6，要求 CMake ≥3.25），全部 `generator: Ninja`，`binaryDir: ${sourceDir}/build/${presetName}`。`adm-ext-diag`、`adm-with-tests` 用 `inherits: adm-core`。`CMakeLists.txt` 使用显式源列表（无 `GLOB`、无网络、无 `FetchContent`、无外部依赖）；`option(ADM_ENABLE_EXT_DIAG ...)` 与 `option(ADM_BUILD_TESTS ...)` 控制可选 `target_sources` 和独立测试 executable。`adm_core` 的 C11 标准来自 `target_compile_features(c_std_11)` / `C_STANDARD 11`、`C_STANDARD_REQUIRED YES`、`C_EXTENSIONS NO`。详细工程说明见 `examples/cmake-adm/README.md`。

### 2.2 真实 importer CLI（fresh：执行一次 CMake configure，不 build/link/run）

```bash
# 从仓库根运行；--help 可看全部选项
PYTHONPATH=project_import python3 -m traceweave_import --help

# 真实核心扫描（示例输出写到临时位置；若覆盖 build/demo 下文件会重新生成同样字节的真实产物）
PYTHONPATH=project_import python3 -m traceweave_import \
  --source examples/cmake-adm --preset adm-core \
  --build-dir project_import/.work/my-adm-core \
  --out /tmp/traceweave-scan-adm-core.json \
  --generated-at 2026-11-18T00:00:00Z

# 另外两套配置
PYTHONPATH=project_import python3 -m traceweave_import --source examples/cmake-adm --preset adm-ext-diag --out /tmp/scan-ext.json
PYTHONPATH=project_import python3 -m traceweave_import --source examples/cmake-adm --preset adm-with-tests --out /tmp/scan-tests.json

# 等价入口（脚本把 project_import/ 加入 sys.path）
python3 project_import/tw_project_import.py --source examples/cmake-adm --preset adm-core --out /tmp/scan.json
```

- `--build-dir` 可省略：省略时 fresh 模式在系统临时目录新建独立目录、configure 读取后自动清理；显式给出则保留缓存供复查（可自行删）。`--build-dir` 指向已有目录时 importer 会在其中清掉旧 `.cmake/api/v1/reply` 后重新 configure，避免读旧回复。
- fresh 流程是真实 **CMake File API v1 + codemodel-v2**：在构建目录写空查询文件 `.cmake/api/v1/query/codemodel-v2`、`cache-v2`、`toolchains-v1`，然后以参数数组、无 shell 方式调用 `cmake -S <source> -B <build> -G Ninja -D KEY=VALUE ...`（generator / cache 值来自解析后的 preset，命令行覆盖 preset）。configure 成功后只读 `.cmake/api/v1/reply/index-*.json` 指向的 `codemodel-v2-*.json`、codemodel `configurations[].targets[].jsonFile` 的 `target-*.json`、`cache-v2-*.json`、`toolchains-v1-*.json`。**没有**用 CMake 正则、简单 glob 或手写源文件发现。CLI 的 `--preset` 是 importer 自己解析 `CMakePresets.json`（含 `inherits`、cacheVariables、generator 等）后翻译成显式 CMake 参数，不依赖 `cmake --preset`；两者落到同一个真实 configure 图。
- **scan 仅 configure，不 build、不 link、不运行项目可执行文件**。但 CMake configure 本身会执行项目 `CMakeLists.txt` / 被 `include()` 的脚本 / 工具链探测等任意项目代码，见 §8 风险。fresh 模式只应在受控隔离副本 / 专用无凭证 worker 里运行。

### 2.3 离线读取已有 File API reply（生产更安全；不启动 CMake）

```bash
# 方式 A：直接读已有构建/CI artifact 目录。--from-existing-reply 已隐含不 configure，不要与 --no-configure 叠加。
PYTHONPATH=project_import python3 -m traceweave_import \
  --source examples/cmake-adm --from-existing-reply /path/to/existing/build-dir \
  --out /tmp/scan-from-existing.json

# 方式 B：显示写 --no-configure + --build-dir（或 --from-existing-reply）
PYTHONPATH=project_import python3 -m traceweave_import \
  --source examples/cmake-adm --no-configure --build-dir /path/to/existing/build-dir \
  --out /tmp/scan-offline.json
```

离线模式只做文件 I/O，**不调用 `cmake`、不调用 `shutil.which`、不启动任何 subprocess**（测试用 mock 禁止 `subprocess.run`，并另用 `PATH=/nonexistent...` 的 CLI 子进程真实证明没有需要 CMake）。CI 侧可用独立受控任务执行 `cmake --preset ...`（或等价 configure）再把 `.cmake/api/v1/reply`（或整个构建目录）作为 artifact 交给 importer；这一步本身仍是执行了项目 CMake 代码。离线无需本机有 CMake；读取时回复原位置的绝对路径不会写进 scan。若回复目录里有本 importer 成功 fresh 扫描留下的 `.traceweave-import.json` 小 sidecar，可恢复当时选择的 `preset/configName/cacheVariables`；对**外部 CI 回复**没有 sidecar，`cmake.preset`/`config.preset` 保持 `null`、`presets[].selected=false`，`buildType`/generator/版本来自 reply+cache，`config.defines` 只从 cache-v2 中项目 `BOOL` 选项保守推导，**不猜测**用了哪个 preset。

### 2.4 从 scan 生成真实 trace evidence（隔离 staging + 冻结 engine）

```bash
PYTHONPATH=project_import python3 -m traceweave_import.evidence \
  --scan project_import/build/demo/scan-adm-ext-diag.json \
  --source examples/cmake-adm \
  --engine-dir engine \
  --engine-config engine/demo/adm.traceweave.json \
  --generated-at 2026-11-18T00:00:00Z \
  --out project_import/build/demo/evidence-adm-ext-diag.traceweave.json
```

`traceweave_import.evidence` 的行为：取 scan 的 `sources` 中 `included is True` 的人工文件（当前即 `includedSources`），逐个校验相对路径无 `..`/绝对路径/符号链接逃逸后，复制到一次性临时目录并保持相对路径；复制项目源根的 `*.doors.csv` 与 `requirements/**` 作为 DOORS 输入；绝不复制 excluded（测试/工具链/其他）或 generated 文件。随后以 `PYTHONPATH=<engine> python3 -m traceweave_engine build --workspace <stage> --out <temp> --demo [--config engine/demo/adm.traceweave.json] [--generated-at ...]` 调用**未修改的冻结 engine CLI**；`--demo` 显式标合成，config 提供 ADM 官方合成项目元数据/基线（不传 config 且无 `--name` 时用 scan.project.name）。成功后才把 engine 输出原子替换到 `--out`；临时 stage 始终删除，不写进 `examples/`。若 engine 返回非零、无 DOORS 快照、无 included 文件、路径不安全或输出非 canonical `traceweave/v1 demo:true`，输出结构化错误、非零退出且不写/不破坏目标文件。`--engine-dir` 默认仓库 `engine`，`--engine-config` 默认在 engine 下存在 `demo/adm.traceweave.json` 时使用它。engine 模型内容不做任何后处理/改写。

### 2.5 一键重新生成全部真实 demo / 跑测试

```bash
# 重新真实 configure 三预设、真实 engine build+verify，重写 build/demo 与 verification 日志/原始回复摘要，最后清理 cmake-work 缓存
PYTHONPATH=project_import python3 -m traceweave_import.demo

# 26 个标准库 unittest（真实 CMake + 真实 engine），约 3.5 秒
PYTHONPATH=project_import python3 -m unittest discover -s project_import/tests -v

# 也可直接运行测试文件
python3 project_import/tests/test_importer.py -v
```

`traceweave_import.demo` 固定 `generatedAt=2026-11-18T00:00:00Z`、显式在 `project_import/build/cmake-work/<preset>` configure（不污染 examples），读取后复制原始 reply 到 `verification/file-api-raw/<preset>/` 并清理工作缓存。默认 `ci`/用户可直接跑 CLI 而不跑 demo。

---

## 3. CLI 选项、退出码与错误契约

`traceweave_import`（scan）与 `traceweave_import.evidence`（证据）的 argparse `--help` 为实。scan 主要参数：

| 选项 | 含义 |
| --- | --- |
| `--source DIR` | CMake 源目录（也接受其 `CMakeLists.txt` 文件路径并取其父目录）。不存在/不是项目顶层有 `CMakeLists.txt` 的目录 → 结构化错误 |
| `--preset NAME` | `CMakePresets.json` configurePreset 名；解析 `inherits`，拒绝 hidden、不存在/继承环、不支持的 include/conditions；未指定时若没有 preset 文件，CLI 用 `--generator/--build-type/-D` 参数直接 configure |
| `--out FILE` | 输出 scan JSON；成功后同目录临时文件 + `os.replace` 原子写。失败不创建、不覆盖已有 out，不留临时文件 |
| `--build-dir DIR` | fresh 模式的构建目录/IPC 缓存位置；省略用自动清理临时目录。离线 `--no-configure` 时是已有 reply 目录 |
| `--generator NAME` | 覆盖 preset 的 CMake generator（如 `Ninja`、`Ninja Multi-Config`）；无 preset 且无此参数时让 CMake 用机器默认 generator，不暗中强制 Ninja |
| `--build-type NAME` | 设置 `CMAKE_BUILD_TYPE`，覆盖 preset；多配置 generator 的真正配置选择用 `--config-name` |
| `-D NAME=VALUE` | 可重复；覆盖 preset 同名 cache 值；也接受 `-D NAME:TYPE=VALUE` 的 typed 写法（缓存键取 TYPE 前名字）。缺 `=` 或非法变量名 → `INVALID_DEFINE`，在 configure 前拒绝 |
| `--include-target GLOB` / `--exclude-target GLOB` | 可重复；对 CMake target 名做 `fnmatch.fnmatchcase` 全名匹配；见 §5，优先级 exclude > include > auto |
| `--config-name NAME` | 多配置 reply 必填，显式匹配一个 `configurations[].name`。**不传时遇到多配置 reply 直接报 `MULTI_CONFIG_REQUIRES_CONFIG` 并列出 available，绝不静默挑第一个**；传了不存在 → `UNKNOWN_CONFIG` |
| `--cmake EXE` | fresh 所用 CMake 可执行；默认 `$CMAKE` 或 PATH 中 `cmake`；离线不用 |
| `--timeout SECONDS` | configure 超时，默认 300；超时 `CONFIGURE_TIMEOUT` |
| `--generated-at UTC` | 可选固定 `generatedAt`（ISO-8601 Z）；不传用当前 UTC 秒。demo 固定值以便复现 |
| `--from-existing-reply DIR` | 离线读取该已有 build 目录 `.cmake/api/v1/reply`；不得与 `--no-configure` 同用；若同时给 `--build-dir` 必须同一目录 |
| `--no-configure` | 离线模式开关，须配 `--build-dir DIR`（或与 `--from-existing-reply` 同用）。不读 `--cmake`，不调外部进程 |

退出码：`0` 成功；`2` 预期错误（参数错误、来源/预设/CMake configure/File API/engine 失败等）；`130` 中断；`1` 仅防御性内部错误。**错误 stderr 为恰好一行 JSON**（无 traceback）：

```json
{"error":{"code":"CONFIGURE_FAILED","details":{"exitCode":1,"stderrTail":"...","stdoutTail":"..."},"message":"CMake configure failed; no project scan was written"}}
```

常见稳定 code：`SOURCE_NOT_FOUND`、`INVALID_SOURCE`、`MISSING_CMAKELISTS`、`PRESET_NOT_FOUND`、`PRESET_HIDDEN`、`PRESET_FILE_INVALID`、`PRESET_INCLUDE_UNSUPPORTED`、`INVALID_DEFINE`、`INVALID_GENERATED_AT`、`CMAKE_NOT_FOUND`、`CONFIGURE_FAILED`、`CONFIGURE_TIMEOUT`、`CONFIGURE_EXEC_FAILED`、`FILE_API_REPLY_NOT_FOUND`、`FILE_API_INVALID_REPLY`、`FILE_API_INCOMPLETE_REPLY`、`FILE_API_NO_CODEMODEL_V2`、`FILE_API_UNSUPPORTED_CODEMODEL_VERSION`、`FILE_API_NO_CONFIGURATIONS`、`MULTI_CONFIG_REQUIRES_CONFIG`、`UNKNOWN_CONFIG`、`BUILD_DIR_NOT_DIRECTORY`、`BUILD_DIR_NOT_WRITABLE`、`OFFLINE_BUILD_DIR_REQUIRED`、`OUTPUT_WRITE_FAILED`、`OUTPUT_NOT_FILE`。证据侧：`SCAN_NOT_FOUND`、`SCAN_INVALID_JSON`、`SCAN_UNSUPPORTED_SCHEMA`、`UNSAFE_SOURCE_PATH`、`EVIDENCE_NO_INCLUDED_SOURCES`、`EVIDENCE_SOURCE_MISSING`、`EVIDENCE_NO_DOORS_SNAPSHOT`、`ENGINE_NOT_FOUND`、`ENGINE_CONFIG_NOT_FOUND`、`ENGINE_BUILD_FAILED`、`ENGINE_OUTPUT_INVALID` 等。结构错误不写半成品：只有整个 scan/evidence 成功后才有原子 rename。

### 预设支持边界（透明）

`presets.py` 是显式、够用的子集，不是完整 CMakePresets 实现：读取严格 UTF-8 JSON 的 `CMakePresets.json` `configurePresets`，支持 `name/displayName/description/hidden/inherits/generator/toolchainFile/environment/architecture/toolset/cacheVariables`（`cacheVariables` 可为字符串或 `{type,value}`；展开 `${sourceDir}`、`${sourceParentDir}`、`${sourceDirName}`、`${presetName}`、`${fileDir}`、`${dollar}`、`${hostSystemName}`、`${pathListSep}` 与已有 `$env{}`）；`toolchainFile` 转为 `-DCMAKE_TOOLCHAIN_FILE=...`，`environment` 仅用于 configure 子进程，`architecture/toolset` 转 `-A/-T`（当前实机未使用）。继承遵循 CMake 语义：`hidden` 只禁止直接选择该预设，隐藏基础预设的继承者可被列出、预览和扫描；`name/hidden/inherits/description/displayName` 不从父预设继承。`include`、`conditions`、`tested` 不支持并明确报错（不会静默忽略）；`vendor/warnings/errors/debug/graphviz/installDir/output/print/jsonFile` 等不影响源发现的字段接受忽略。JSON 注释不支持（严格 JSON parse 失败会报 `PRESET_FILE_INVALID`）。没有 `--preset` 时 preset 文件缺失是允许的（`presets:[]`）；文件存在但坏则 scan 仍可凭显式参数继续但 `warnings` 标 `preset-listing-unavailable:<code>`、presets 为空；列某个无关 preset 失败则 warning。多配置 generator 支持显式 `--config-name` 选择（已用真实 `Ninja Multi-Config` 测试：不传报错列 Debug/Release/RelWithDebInfo；传 Release/Rogue 行为见测试）；Windows VS/Xcode、真实交叉工具链未现场验证。

---

## 4. `traceweave.project-scan/v1` 完整字段契约

**稳定主键如下。** 所有 `sources[].file`、`targets[].sources[]`、`compileGroups[].includes[]`、`annotations[].line` 等均来自实际 active codemodel configuration；唯一需要少量后处理的是把 CMake reply 的机器路径规范为相对源根 POSIX、把 compileGroup defines 对象归一为 `define` 字符串、把 compileCommandFragments 归一为 flags token 列表、以及标注观察的轻量正则。无绝对用户路径出现在 scan/aggregate/evidence 中（测试与交付哈希检查断言无 `/Users/`、无本机 ROOT、无临时绝对路径）。

### 4.1 顶层与元数据

| 字段 | 形状 / 含义 |
| --- | --- |
| `schemaVersion` | 恒 `"traceweave.project-scan/v1"` |
| `generatedAt` | ISO UTC 秒 `YYYY-MM-DDTHH:MM:SSZ`；demo 固定 `2026-11-18T00:00:00Z` |
| `project` | `{name, description, sourceDir}`。`name` 来自真实 cache `CMAKE_PROJECT_NAME`（ADM 为 `"adm_air_data_monitor"`），`description` 来自 `CMAKE_PROJECT_DESCRIPTION`；`sourceDir` 恒 `"."`（逻辑源根，不写本机绝对 source 路径；消费者把自己的源码根与 `file` 拼接） |
| `cmake` | `{version, generator, preset, buildType, binaryDir, system}`。真实 index/version/codemodel；`preset`: 所选名称或 `null`；`buildType`: selected configuration 的实际 name（Release/Debug…），单配置未设 CMAKE_BUILD_TYPE 为 `null`，不猜；`binaryDir`: **相对源根的 POSIX 路径**，可能含 `..`（如 demo `../../project_import/build/cmake-work/adm-core`，缓存随后已清；临时默认目录也是相对路径）；`system`: `platform.system()-platform.machine()` 扫描主机（`"Darwin-arm64"` 本机；不是目标 MCU triple/交叉目标证明） |
| `config` | `{preset, defines, compiler, configName, cacheVariables}`。`preset` 同 cmake；`defines`: 显式提供的非 `CMAKE_` 缓存选项按有效顺序的 `"NAME=VALUE"` 字符串列表（core 为 `["ADM_ENABLE_EXT_DIAG=OFF","ADM_BUILD_TESTS=OFF"]`）；`compiler`: 工具链回答中有效的第一语言的稳定标签如 `"AppleClang 17.0.0.17000603"`；`configName`: reply 的原始 configuration name（可能 `""`）；`cacheVariables`: 有效显式输入（preset 继承覆盖后 + CLI `--build-type`/`-D`，包含 `CMAKE_BUILD_TYPE`）的 `{name:value}`。外部 CI 离线回复无 sidecar 时 `defines` 为 cache-v2 的项目 BOOL 推导，`cacheVariables` 只含该推导集合，`preset=null` |
| `presets` | 可见 configurePreset 元数据数组（hidden 不列；无文件为 `[]`）。每项稳定键 `name, displayName, description, generator, buildType, defines, cacheVariables, inherits, hidden, selected`。`defines` 是该 preset 自己的有效非 CMAKE_ 选项；`buildType` 来自自己解析的 cache（可能 `null`）；`inherits` 保留原值（可字符串/数组/省略时 `[]`）；`selected` 仅当前 `--preset` 为 true；离线 foreign reply 全 false。**presets 只是可选配置的元数据，不夹带其它配置的扫描结果。** |
| `warnings` | 字符串数组；demo 三配置均 `[]`；不泄漏绝对路径。离线含 `"offline-reply:cmake-not-invoked"`；其他如 `source-not-on-disk:<相对>`、`toolchain-info-unavailable`、`preset-listing-unavailable:<code>` |
| `toolVersions` | `{cmake, generator, python, compilers:{language: label}}`；demo `cmake:"4.3.3", generator:"Ninja", python:"3.14.6", compilers:{"C":"AppleClang 17.0.0.17000603"}`；离线可从 index/cache 得 cmake/generator |

### 4.2 `summary`

实际键（demo 数字见 §1）：

| 键 | 定义（对 active configuration 的所有 target 的 sources 去重后的 `sources[]`） |
| --- | --- |
| `targetsTotal` / `targetsIncluded` | codemodel 中所有 target 数 / `included:true` target 数（生成源不是 target） |
| `translationUnits` | `sources` 中 **included** 且 `roles` 含 `"translation_unit"` 的唯一文件数（被编译的 C/C++ 等 TU） |
| `headers` | included 且 `roles` 含 `"header"` 的唯一文件数（非编译头） |
| `generated` | `generated:true` 的唯一 source 数（全部规则排除，不计入 TU/headers） |
| `excluded` | `included:false` 的 source 数 = `excludedSourceFiles`（测试、其它非生产 target、生成物等） |
| `uniqueSourceFiles` | **总列出**的唯一 source 数 = `len(sources)`；等于 `includedSourceFiles + excludedSourceFiles` |
| `includedSourceFiles` | `len(includedSources)`（人工、纳入生产范围；可能含非编译 `other_source`，本 demo 只有 TU/header） |
| `excludedSourceFiles` | `len(excludedSources)`（同 `excluded`，显式别名） |
| `llrIdsObserved` | included 文件的轻量 `annotations[].llrIds` 去重后的 ID 个数（不是有效需求数、不是 DOORS 已批准数）。core=11（有效标注涉及的 ID 加孤立 099）；ext=12（多 013） |
| `annotationsObserved` | included 文件中观察到的 `@satisfies` 行内 **ID 出现次数**（一行多 ID 逐个计）。core=15、ext=16、with-tests=15；数值可和 engine `totalAnnotations` 输入计数对照，但仅是注释观察，**不等于** engine 最终有效位置数 |
| `annotationLinesObserved` | included 文件中观察到的 `@satisfies` 文档注释行数（core=14，因为有一行 `SSY-LLR-005, SSY-LLR-011`） |

**没有 `includedFiles` 键**，纳入文件数是 `includedSourceFiles`。

### 4.3 `sources` / `includedSources` / `excludedSources`

`sources` 按 `file` 字典序排序，是权威全量去重集合。`includedSources` 是其中 `included is True` 的条目列表、`excludedSources` 是 `included is False` 的条目列表；**元素对象与 `sources` 同形同内容**（序列化后重复呈现便于 UI 直接渲染，三者并非不同语义集合）。每个 source 条目：

| 字段 | 形状 / 语义 |
| --- | --- |
| `file` | 相对源根的 POSIX 路径，如 `"src/adm_input.c"`、`"include/adm.h"`。正常项目源不含绝对路径/Windows 反斜杠；外部/生成路径按 `os.path.relpath` 表示为可能含前导 `..` 的相对路径（仍非绝对），本 demo 无 generated 条目 |
| `roles` | 有序子集 `["translation_unit"]`（任一 target 的 compileGroup 实际编译它）、`["header"]`（未编译且后缀为 `.h/.hh/.hpp/.hxx/.h++/.inl/.inc/.ipp/.ixx/.tcc`，小写比较）、`["other_source"]`（File API 列在 target sources 但非编译非头，如资源/def/rc 等；本 demo 无）。一个 source 被多 target 不同方式使用时理论上可有多个 role；本 demo 每个恰好一个 |
| `languages` | 实际 compileGroups 里编译该文件的 `language` 去重排序（demo TU 为 `["C"]`）。**非编译 header 为 `[]`**（File API 不给 header 的编译语言，不臆测） |
| `targets` | 引用该 file 的所有 target 名排序（含 excluded target；如 test source 为 `["adm_tests"]`，共享 header 可多个） |
| `scope` | `"production"`/`"test"`/`"toolchain"`/`"generated"`/`"other"`（见 §5）；仅 `production` 的普通人工文件默认 included |
| `included` | bool；证据范围是否包含。等于 `scope=="production"` 且非 generated（include-target override 会提升 scope）。**下游 staging 只应取 included true** |
| `reason` | 稳定机器可读理由。纳入：`included:production-target`、`included:include-target-override`；排除：`excluded:test-target`、`excluded:toolchain-target`、`excluded:other-target`、`excluded:exclude-target-override`、`excluded:generated-artifact` |
| `generated` | bool。`isGenerated:true` 来自 File API 或 CMake 未标但文件位于 build dir（且 build dir 非 source 根）的保守 fallback。生成物永远 `scope:"generated", included:false, reason:"excluded:generated-artifact"`，不算人工源码/证据；**generated 在输出保留其 roles/languages/targets/compile 供审计**，但其 `annotations` 强制 `[]` 且不读文本标签 |
| `annotations` | 轻量注释观察数组，每项 `{tag:"@satisfies", llrIds:["SSY-LLR-013"], line:39}`（line 1-based 实际文件行）。只识别以可选 `*`/`//`/`/*` 文档注释标记开头后跟 `@satisfies`（或 `\satisfies`）的行，按引擎默认风格正则提取 ID tokens（支持逗号多 ID）。**不是完整词法扫描、不判断锚点/声明、不验证 DOORS、不是最终证据**；冻结 engine 的正式词法扫描/需求对账才是证据结论。对 excluded 人工文件（如测试）也给出观察以便解释，但只有 included 的 annotations 进 summary 计数与 evidence。生成物无 annotations |
| `compile` | 仅当该文件至少在一个 target 被编译时出现。对象 `{language, compiler, includes:[...], defines:[...], flags:[...], languageStandard}`。`language` 为该源编译语言；`compiler` 为 toolchain-v1 的 `id + version` 标签（真实 compileGroup 本身不含编译器字段，由 toolchain 关联得到；无信息为 `"unknown"`）；`includes` 是把 compileGroup.includes[].path 归一为相对源根 POSIX（demo `["include"]`）；`defines` 是真实 compileGroup defines 对象的 `define` 文本字符串（ext 全 target 的 TU 因 PUBLIC compile definition 为 `["ADM_ENABLE_EXT_DIAG=1"]`，core 为 `[]`；Release 的 `NDEBUG` 在 flags fragment 中体现）；`flags` 为 `compileCommandFragments[].fragment` 用 POSIX `shlex.split` 拆出的 token（如 `["-O3","-DNDEBUG","-std=c11","-arch","arm64","-fPIC","-Wall",...]`）；`languageStandard` 为 `compileGroups[].languageStandard.standard`，demo `"11"`。该便捷 `compile` 取首个 included target 的编译组（无 included 则首个）；多 target 不同配置时以 `targets[].compileGroups` 为准。header 无 compile |

### 4.4 `targets`

按 `name` 排序，保留所有 active config target（纳入与排除）。每项稳定键：

| 字段 | 形状 / 语义 |
| --- | --- |
| `name` | CMake target 名（`adm_core`、`adm_tests`） |
| `type` | File API type，如 `"STATIC_LIBRARY"`、`"EXECUTABLE"`、`"SHARED_LIBRARY"`、`"OBJECT_LIBRARY"`、`"INTERFACE_LIBRARY"` 等 |
| `scope` / `included` / `reason` | 同 §5 目标级自动策略 + CLI 覆盖后的有效结果 |
| `artifacts` | CMake File API `artifacts[].path` 的相对 binaryDir POSIX 文件名列表（demo core `["libadm_core.a"]`，ext 同名，with-tests `adm_tests` 的 `["adm_tests"]` 与 `adm_core`）。解析但 scan **不要求产物已构建存在**，只 configure |
| `sources` | 该 target 在 active codemodel 声明的所有 sources 的显示相对路径，保留 File API 顺序（demo adm_core 先 8 个编译源、最后 header）；去重；含 generated 时也列出供审计，证据按 source.included 过滤 |
| `compileGroups` | 从真实 target JSON.parse 的编译组数组，每项 `{language, compiler, includes, defines, flags, languageStandard}` 同 source.compile 规范。demo adm_core/ext 各 1 组 C；with-tests adm_core/adm_tests 各 1 组 C（Debug flags 含 `-g` 不含 `-O3`；adm_tests 链接 PUBLIC include 得 `includes:["include"]`）。真实 target JSON `compileGroups[].defines` 的 `{backtrace,define}` 对象已归一，绝不输出 dict repr |

**不在任何 active-config target 的 CMake source 列表中的文件不会出现在 `sources`**（不是文件系统 glob；例如 core 的 `src/adm_ext_diag.c`、`tests/adm_cmake_smoke_test.c` 在 core 的 File API active graph 中不存在，故 core 输出既不在 included 也不在 excluded；切到相应 preset 才会出现）。同样未列入 CMake 的 README、孤立草稿 `.c`、需求 CSV 不是 build source，不属本发现范围；需求输入由 evidence staging 的 `requirements/**` 处理。这体现“按编译配置自动找涉及的源代码”，不是“把磁盘全部文件都列出来”。`excluded` 只统计 active config 中实际被 target 列出但被范围策略排除的源（如 with-tests 测试）。

---

## 5. 自动范围策略（透明、可覆盖、保守）

默认的目标纳入范围是**保守的生产证据范围**，不是对代码安全/适航等级的判断。对 active config 每个 CMake target 先按名称/FOLDER/token 自动分类；**所有 target（含 excluded）都保留在 `scan.targets` 供人工确认**。

名称转 token：先在 `lower` 前的小写/数字→大写边界插 `_`（camelCase 拆词），再按非字母数字分隔并小写；`FOLDER` 属性（若 reply 有）同样取 tokens 合入。规则**按顺序**首条命中：

| 顺序 | 条件 | target scope | included | reason |
| --- | --- | --- | --- | --- |
| 1 | name/folder tokens 与 **TEST_TOKENS** 有交集：`test, tests, testing, unittest, unittests, spec, specs, ut, smoke` | `test` | `false` | `excluded:test-target` |
| 2 | 与 **TOOLCHAIN_TOKENS** 有交集：`tool, tools, toolchain, toolchains, codegen, gen, generator, generators, format, formatter, lint, linter, docs, doc, doxygen, packaging, package, install` | `toolchain` | `false` | `excluded:toolchain-target` |
| 3 | `type` 不在可产出代码的 `{STATIC_LIBRARY, SHARED_LIBRARY, MODULE_LIBRARY, OBJECT_LIBRARY, EXECUTABLE}`（如 INTERFACE_LIBRARY、UTILITY） | `other` | `false` | `excluded:other-target` |
| 4 | 与 **OTHER_NON_PRODUCTION_TOKENS** 有交集：`bench, benchmark, benchmarks, perf, performance, example, examples, sample, samples, demo, demos` | `other` | `false` | `excluded:other-target` |
| 5 | 其余 | `production` | `true` | `included:production-target` |

这是按完整 token 的启发式（`adm_tests`→adm+tests 命中 test；`attest` 不命中；`adm_codegen_tool`→toolchain；`adm_docs`→toolchain；`adm_bench`→other），不基于语义/目录扫描。名字不含这些词的测试 target 需 `--exclude-target GLOB`；真正要纳入的非生产/工具 target（例如研发阶段想审 tools/codegen）可 `--include-target GLOB`。每项 `targets[].reason` 明示自动或覆盖。

**命令行覆盖**：`--exclude-target GLOB` 优先级最高，命中 target 强制 `scope:"other", included:false, reason:"excluded:exclude-target-override"`；否则 `--include-target GLOB` 命中使 target `scope:"production", included:true, reason:"included:include-target-override"`（可提升自动 test/toolchain target）；都不命中保留 auto。GLOB 是 `fnmatchcase` 骨架，如 `adm_tests`、`adm_*`。覆盖只影响 selected active configuration 内的目标分类，不改变 CMake 构建。测试实际验证：core `--exclude-target adm_core` → targetsIncluded0、includedSources[]、excluded9；with-tests `--include-target adm_tests` → targetsIncluded2、included 含测试（10 文件，9 TU + 1 header，excluded0），llrIdsObserved 仍11（001已出现）、annotationsObserved16。

**源文件级推导**（每个唯一 file 聚合所有引用它的 target 的结果）：

1. 若 `generated` 为真 → 永远 `scope:"generated", included:false, reason:"excluded:generated-artifact"`，不看 target override；不参与 summary TU/headers/annotations，只计 `generated`/`excluded`/`uniqueSourceFiles`。`isGenerated:true` 优先；未给时若 build_dir 非源根且文件路径位于 build_dir 下则视为生成。生成源码也可以被编译（roles translation_unit、languages、compile 保留）；只是绝不作为人工证据 staging。
2. 否则若任一引用 target `included:true` → `scope:"production", included:true`；reason `included:include-target-override` 若贡献的 included target 中有显式 include override，否则 `included:production-target`。共享给测试和产品 target 的文件仍只 appeared 一次 included，`targets` 列出全部引用者。
3. 否则 excluded：若任一引用 target 是 `excluded:exclude-target-override` 则 `scope:"other", reason:"excluded:exclude-target-override"`；否则引用中有 test scope → `scope:"test", reason:"excluded:test-target"`；否则有 toolchain → toolchain reason；否则 `other` reason。demo 的测试源只有 `adm_tests` 一个 test target → 明确 `scope:"test", reason:"excluded:test-target"`。

证据 staging 只读 `included:true`，天然保证测试/工具链/其他/生成物不能进入引擎标签统计。`--include-target` 是显式的工程师责任覆盖，会改变证据边界（测试已量化 with-tests 下加 adm_tests 时 annotations 16；若强制 include 有缺陷的测试位置可能改变 valid 计数，所以默认不提升）。

---

## 6. 接冻结引擎与综合统计对照

`engine/**` 完全未改、未写入构建产物。调用的是已冻结的 `python3 -m traceweave_engine build`（真实 subprocess）与 `verify --model`（demo 运行每个模型都真实校验退出 0）。隔离 staging 只复制 scan included 人工文件（core 9、ext 11、with-tests 9）以及 `requirements/LLR_Snapshot.doors.csv` 一份；不复制 excluded 测试、CMake build 产物、原始示例里现有 `tests/test_adm.c`。因此模型 `codeContents` 键/`sources.codeFiles` 是 9/11/9 个 staged 文件（少了原 engine demo 的 Makefile 工作区里的 `tests/test_adm.c`；原 demo 的 10 sourceFiles 含它，但它没有追溯标签，所以 **trace stats 全部相同**）。项目元数据由 engine 自带 `engine/demo/adm.traceweave.json` 提供，所以 `project.name = "ADM 大气数据监控器（合成演示）"`、基线 `ADM-SYNTHETIC-1.0`、`demo:true`、`generatedAt` 固定，与现有 ADM canonical 口径一致。

真实模型对照（`stats` 完整键）：

| 模型（build/demo） | schema / demo | requirements | covered | gaps | coveragePct | validLocations | orphanReferences | totalAnnotations | issues | codeFiles/ codeContents | 关键差异 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `evidence-adm-core.traceweave.json` | `traceweave/v1` / `true` | 12 | 10 | 2 | 83.3 | 14 | 1 | 15 | 1 | 9 | orphans `099`@src/adm_health.c:42；gaps 008/009 |
| `evidence-adm-ext-diag.traceweave.json` | 同 | 12 | 10 | 2 | 83.3 | 14 | **2** | **16** | **2** | 11 | orphans `013`@src/adm_ext_diag.c:39 + `099`；013 不在快照 → 覆盖不升，交 DOORS 核实 |
| `evidence-adm-with-tests.traceweave.json` | 同 | 12 | 10 | 2 | 83.3 | 14 | 1 | 15 | 1 | 9 | 与 core 字节完全相同，测试范围已排除 |

模型原始字节哈希见 §1 表（sha256）和 `verification/demo-summary.json`。`onboarding-demo.json` 是给前端的便捷汇总（它内嵌三份完整 scan 对象和每配置统计/哈希，**不内嵌整份 evidence**，证据请按 `evidencePath` 或 raw evidence JSON 取；如此避免单文件过度膨胀）：

- 顶层实际键：`schemaVersion:"traceweave.onboarding-demo/v1"`, `generatedAt:"2026-11-18T00:00:00Z"`, `syntheticDemo:true`, `notice`（合成声明）, `project:{name:"adm_air_data_monitor", displayName:"ADM 大气数据监控器 · CMake 合成演示", description, sourceDir:"."}`, `sourceRoot:"examples/cmake-adm"`, `scanSchemaVersion:"traceweave.project-scan/v1"`, `evidenceSchemaVersion:"traceweave/v1"`, `presetNames:["adm-core","adm-ext-diag","adm-with-tests"]`, `presets:[...]`, `files:[六个 scan/evidence 仓库相对路径]`。
- `presets[]` 每项实际键：`name, displayName, description, generator, buildType, defines, definesDetail:[{name,value}]（仅非 CMAKE_ 项目选项）, cacheVariables:{...}, scanPath, evidencePath（仓库相对）, scanSha256, evidenceSha256, scan（完整 scan-v1 对象，直接给 UI 渲染 targets/includedSources/excludedSources/annotations） , evidenceSummary:{schemaVersion:"traceweave/v1", demo:true, generatedAt, projectName:"ADM 大气数据监控器（合成演示）", requirements:12, covered:10, gaps:2, coveragePct:83.3, validLocations:14, orphanReferences:<1|2>, totalAnnotations:<15|16>, issues:<1|2>}, stats（同数字）, summary（scan.summary）`。
- UI 文案真实边界：网页/studio 载入的是**已由本机 importer 生成的扫描快照**；浏览/上传 JSON 快照本身不等于执行 CMake、不运行项目代码。要重新扫描真实工程须在受控本机/worker 运行 `traceweave_import` CLI（fresh 会运行 CMake configure）；或消费 CI 的 File API reply 用离线模式。不要标“纯静态上传立即自动 configure 任意项目”。DEMO 必须持续显示 `SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件`。`SSY-LLR-013` 只能标待核实/候选新增，不能显示成已批准已有需求；`SSY-LLR-099` 是既有孤立引用；测试文件不纳入生产证据。
- DOORS 交接消费：扫描阶段看 `scan.sources[].annotations` 与 `excludedSources`；证据阶段只信 canonical evidence 的 `requirements`/`orphans`/`gaps`/`issues`/`stats`。`evidence-adm-ext-diag` 的 `orphans[0]` 已含 013 源文件/行/符号/`uid:"loc-0009"`/`evidence:"@satisfies SSY-LLR-013"`，`orphans[1]` 是 099；`issues[0].code="ORPHAN_REFERENCE"`。具体提案/不写回 DOORS 由 `doors-onboarding` 负责；本引擎不访问网络、不调用 DOORS、不建需求、不改 CSV。

---

## 7. 测试：26 个标准库 unittest，全部通过（真实 CMake + 真实冻结 engine）

实际运行（仓库根）`PYTHONPATH=project_import python3 -m unittest discover -s project_import/tests -v` → **Ran 26 tests in ~3.5s, OK，0 fail / 0 error / 0 skipped**。完整逐项日志在 `project_import/verification/tests.log`。测试只用 stdlib `unittest`，会在系统临时目录真实 configure 并自行清理，不改 engine/studio/web/原 examples。分组与关键断言：

- **TestPureRules**（3）：token 目标范围规则（adm_tests/test_adm→test，attest→production，codegen/docs→toolchain，bench→other，INTERFACE_LIBRARY→other，FOLDER Tests→test）；轻量注释只观察文档注释行、不匹配代码字符串、多 ID 计数；`-D` 解析/拒绝非法形式。
- **TestDemoPresetsRealCMake**（6）：setUpClass 对 `examples/cmake-adm` 真实 configure 三 preset 并读 File API 回复。断言 core included 恰为 8 TU+header、excluded0、完整 summary；元数据/预设列表/core target STATIC_LIBRARY、artifact、compileGroup language C/compiler/include/defines[]/flags `-std=c11 -O3 -DNDEBUG -Wall...`/languageStandard 11、header roles/languages[]/无 compile、真实 `@satisfies SSY-LLR-099` line42；ext included 差异恰为两个 optional 文件、TU9 headers2、ON 配置、013 line39、真实 `ADM_ENABLE_EXT_DIAG=1` 字符串 defines（回归防 dict repr）、header languages[]；with-tests targetsTotal2/included1、adm_tests EXECUTABLE scope test excluded 理由、excluded source fields/annotations SSY-LLR-001 line22、Debug flags `-g` 无 `-O3`、summary excluded1 unique10 included9 annotations15；scan 路径全相对 POSIX、无绝对用户路径/ROOT/反斜杠、无 `/Users/` 泄漏。
- **TestGeneratedSourcesAndExplicitSelection**（3）：真实 fixture 用 `file(GENERATE ... generated_table.c)` 作为被编译 TU → File API `isGenerated:true`，输出 `generated:true, roles:["translation_unit"], scope:"generated", included:false, reason:"excluded:generated-artifact"`，`annotations:[]` 不把生成文件里注释算证据，summary generated1/excluded1/TU1；真实 `Ninja Multi-Config` 多配置 reply 不传 `--config-name` 抛 `MULTI_CONFIG_REQUIRES_CONFIG` 并列 available，不猜，显式 `--config-name Release` 成功 `buildType=Release`，不存在配置 `UNKNOWN_CONFIG`；真实 `--exclude-target adm_core` 和 `--include-target adm_tests` 覆盖的 targetsIncluded/summary/reason 传播。
- **TestOfflineExistingReply**（3）：对真实已有 reply 的 `--no-configure` 路径 mock `cmake_api.subprocess.run` 为 AssertionError，成功且不修改任何文件；`--from-existing-reply` CLI 子进程在 `PATH=/nonexistent...` 下成功（证明不需 cmake），`--no-configure --build-dir` 结果一致；外部 CI 复制 reply **无 sidecar** 时离线可读，`preset null/selected false` 保守不猜，从 cache BOOL 得 OFF 选项、generator/version/buildType 来自 reply、summary 同 fresh。
- **TestStructuredFailures**（7）：不存在 source `SOURCE_NOT_FOUND`；空目录 `MISSING_CMAKELISTS`；坏 preset `PRESET_NOT_FOUND` available；非法 `-D` `INVALID_DEFINE` 在 configure 前、不创建 build dir；真实 CMakeLists `message(FATAL_ERROR ...)` 导致 exit2 `CONFIGURE_FAILED` 带 exitCode/stderrTail 且已有输出 sentinel 原样不被覆盖、无临时文件残留；传非 CMakeLists 文件 `INVALID_SOURCE`；传实际 `CMakeLists.txt` 文件路径 CLI 成功。全部检查 stderr 恰一行结构化 JSON、无 traceback、非零退出、无半成品 out。
- **TestEvidenceFromIncludedScope**（4）：真实冻结 engine 对三份真实扫描各建模型，断言完整 stats/项目名/`demo:true`/generatedAt、stagedIncludedFiles 恰等于各自 included、模型 `codeContents` 与 `sources.codeFiles` 恰等于 staged 集合且不含 tests、gaps 008/009、core orphans [099]、ext orphans {013,099} 且 013 源/符号正确、with-tests 与 core 输出字节完全相同、stage 临时目录已删除；反事实错误 include 测试真实 engine 得 validLocations15/totalAnnotations16、orphanReferences 仍1（证明范围实质生效）；被篡改 scan 的 `../outside.c` 路径被 `UNSAFE_SOURCE_PATH` 拒绝不写 out；无 DOORS 快照项目被 `EVIDENCE_NO_DOORS_SNAPSHOT` 拒绝不写 out。
- **TestCommittedDemoArtifacts**（1）：校验交付的 7 个哈希/字节数匹配 `verification/demo-summary.json`；各文件无 `/Users/`、本机 ROOT、`/private/var/` 泄漏；聚合内嵌完整 scan 与落盘一致；三配置 stats/TU/header/excluded 数字；core 与 with-tests 证据哈希相同、与 ext 不同。

---

## 8. 已现场验证 vs 限制、残余风险与生产建议

**已真实验证（仅本机环境）**：macOS Darwin-arm64；CMake 4.3.3（`/opt/homebrew/bin/cmake`）；Ninja 1.13.2；AppleClang 17.0.0.17000603；Python 3.14.6。真实 File API codemodel-v2 reply 的 index/codemodel/target/toolchains/cache 结构；三 demo 预设 importer fresh 配置扫描；`cmake --preset ...` 真实 configure 与 `cmake --build` 三预设构建（core 与 ext 静态库，with-tests 独立可执行 + `ctest` 真实运行通过，见 `verification/preset-build-verification.log`）；真实冻结 engine build + verify 三模型与反事实；26 tests OK。`examples/cmake-adm` 8 个产品 `.c` + `adm.h` 为原 ADM 文件字节一致副本，需求 CSV 也是副本，原 `examples/air-data-monitor` 未改。

**未验证/限制（需如实说明，勿外推）**：

- 仅本机 macOS arm64 + CMake 4.3.3 + Ninja 实测。**真实嵌入式/航电交叉工具链**（交叉 compiler、sysroot、`toolchainFile` 的现场行为、交叉目标体系）、**Windows / Linux**、Visual Studio/Xcode 生成器、IDE 多配置工程未在本机现场验证。`Ninja Multi-Config` 仅用合成 fixture 在本机验证了“拒绝静默猜配置、`--config-name` 显式选择”逻辑；不表示生产跨平台矩阵已验收。`cmake.system` 只是扫描主机 Python 平台标签；compiler 标签来自 CMake toolchains-v1 回答；不能据此声称目标 ABI/认证工具链已鉴定。真实项目可能包含 CMake 选项组合、Toolchain file 宏、preset `include`/conditions 等，本 importer 只实现上述明确子集，不支持项会报错不假装成功；遇到现场版本差异需补适配/验证。
- `--generator` 在无 preset 时未指定就继承 CMake 默认（本机默认可能 Unix Makefiles，不是偷偷设 Ninja）；未指定 generator 且默认不可用会由真实 configure 报 `CONFIGURE_FAILED`。`--preset` 用 importer 自己解析 CMakePresets 的字段子集，和 CMake 原生命令支持的全部特性不等价；demo 的预设已验证两者同图。
- **configure 不是安全无副作用的纯读取**：fresh 模式真的运行 CMake 对项目配置，会执行 `CMakeLists.txt`、`include()` 脚本、工具链探测、generator、可能的 `execute_process`/自定义 CMake 代码等，拥有当前用户权限，可读写可达文件或访问网络（如果项目脚本这么做）。本 importer 自身不下载依赖、不 build/link/run 项目可执行、不写回源码，但不能沙箱化 CMake 脚本的任意行为。**生产只在一次性隔离副本/专用低权限无凭证 worker/容器中 fresh configure**，限制网络/卷/secret，不把不可信项目直接在桌面或服务主进程配置。
- **生产更推荐 CI 产出 File API reply + 受信任 importer 离线读**：在受控 CI 中配置后收集 `.cmake/api/v1/reply`（或整个 build 目录）作为 artifact，交给 importer `--from-existing-reply`。离线模式本身只标准库 JSON/文件读取，不调 CMake/不启 subprocess（已测）；但仍应对 artifact 来源/完整性有信任控制。原始 reply 含构建机绝对目录路径，交付前如需对外请只发布 importer 生成的相对路径 scan 或脱敏。外部 reply 没有 `.traceweave-import.json` sidecar 时 preset 选哪个不可恢复，输出 null，不猜；`config.defines` 保守来自 cache BOOL，可能不如 fresh 精确，离线 CI 也可按已知值另用 CLI 等。CI 配置阶段依然执行项目 CMake 代码，隔离要求同 fresh。
- **发现口径**：本引擎只从 active configuration 的 CMake codemodel File API 得到编译图。它不是目录全量文件读取器：未加入任何 target 的源码/头/资源不会被知道；不会解析 CMake 脚本源码去推断未配置分支，也不主动扫描其它预设。禁用 `if` 分支的 `adm_ext_diag.*` 在 core files 中完全缺席（不是列为 excluded）；启用对应 preset 才出现在 ext 的 included。测试 target 一旦被配置就在 targets 与 excludedSources 明列但默认不进证据。其他 generator 可能 target 类型/JSON 细节不同，待现场验证。
- **compile 信息**：来自 File API 的 compileGroups/compileCommandFragments/toolchains-v1；没有 dump 真实 compile_commands.json 或执行编译验证每条 flag。`compile` 语法 token 化对 POSIX/AppleClang demo 足够，Windows 引号规则可能不同；compiler 标签从 toolchain 关联，真实 compileGroup 对象无独立 compiler 字段；demo 只有 C 单语言。真实项目 PCH/response file/CMake generator-expression 复杂定义可能需适配验证。此 scan 只作范围/配置证据，不是可重放的完整编译器命令。
- **Doxygen 注释线索不是需求真值**：轻量观察不验证标签锚点；`@satisfies SSY-LLR-013` 是演示为产生“未知引用/候选新增”真实场景的合成标签，不是真实批准需求，不伪造正式 LLR 正文。真正结论以冻结 engine 输出和 DOORS 流程人工评审为准。覆盖率只表示已批准快照中有有效标签位置的占比，不是软件安全/适航认证。
- 本切片只负责后端发现、真实原型、演示工程、证据 staging、文档；浏览器旗舰 UI 接入、DOORS 提案成品由 `visual-director`/`doors-onboarding` 负责，他们消费本目录真实 artifact。`traceweave_import.demo` 的 scan JSON 依赖当前机器 CMake/编译器 flags（如 `-arch arm64`）；换机器重新生成哈希可变，交付哈希对应当前本机产物。

---

## 9. 目录、verification 证据与复现

```text
project_import/
├── README.md                         本文件：契约/CLI/范围规则/验证/风险
├── tw_project_import.py              等价便捷入口脚本
├── traceweave_import/               纯标准库包
│   ├── __init__.py / __main__.py
│   ├── cli.py                        scan CLI、原子写、结构化 stderr
│   ├── errors.py                     TraceWeaveImportError
│   ├── presets.py                    CMakePresets.json 解析/继承/展开/列元数据
│   ├── cmake_api.py                  query/configure subprocess/read reply、FileApiReply
│   ├── scan.py                       codemodel→scan-v1、范围规则、注释观察、元数据
│   ├── evidence.py                   隔离 staging + 调用冻结 engine CLI
│   └── demo.py                       真实三配置再生、聚合、原始回复/verification 日志
├── tests/test_importer.py            26 个 stdlib unittest（真实 CMake/engine）
├── build/demo/                       交付真实 scan/evidence/onboarding-demo 七份 JSON（无大缓存）
└── verification/
    ├── SUMMARY.md                     一页验收摘要/数字/哈希/残余
    ├── demo-run.log                 实际 traceweave_import.demo 运行记录（命令等价式、纳入/排除、stats、哈希）
    ├── demo-summary.json            机器可读各 preset 统计/每个 demo 文件 sha256/bytes
    ├── tests.log                    完整 unittest -v 日志：Ran 26 tests, OK
    ├── preset-build-verification.log 真实 cmake --preset 三配置 configure/build + ctest/adm_tests PASS
    └── file-api-raw/<preset>/       原始本机 File API replies（index/codemodel/target/cache/toolchains，含本机绝对路径，仅本地审计证据，不是 UI scan 契约；由 demo.py 从真实构建复制）
```

构建缓存：交付时 `project_import/build/cmake-work/`、`project_import/.work/` 已清，`examples/cmake-adm/build/` 不存在；`__pycache__` 等临时字节码目录清理。大缓存未保留；保留的报告/原始 File API 回复摘要/日志在 `verification/`。`build/demo` 与 `verification/demo-run.log`、`demo-summary.json` 由 `traceweave_import.demo` 自动生成；`tests.log` 由 unittest 重定向；`preset-build-verification.log` 是本机真实 CMake `--preset`/build/ctest 验证运行记录。

**哈希复核**（仓库根）：

```bash
python3 - <<'PY'
import hashlib, json, pathlib
s = json.loads(pathlib.Path("project_import/verification/demo-summary.json").read_text(encoding="utf-8"))
for rel, info in s["files"].items():
    got = hashlib.sha256(pathlib.Path(rel).read_bytes()).hexdigest()
    print("OK" if got == info["sha256"] else "MISMATCH", got, rel)
PY
```

若需重新跑真实端到端：`PYTHONPATH=project_import python3 -m traceweave_import.demo` 然后 `PYTHONPATH=project_import python3 -m unittest discover -s project_import/tests -v`。demo 会真的 configure、调用冻结 engine build/verify、清理自己的 cmake-work 缓存并重写产物/哈希/日志；不要与别人同时改这些输出文件。
