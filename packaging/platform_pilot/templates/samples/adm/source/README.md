# ADM 大气数据监控器 · CMake 合成演示

> **SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件**
>
> 本目录全部文件是为 SSY TraceWeave（溯织）“直接导入 CMake 项目”原型人工编写的合成演示材料，不是任何真实机型的软件、需求或审定证据，未经适航审查、批准或认证。品牌仅用于演示，不指向真实公司、产品或证书。

这是 TraceWeave 的真实可配置 CMake 4.x / C11 合成工程，用来验证**交给平台 `CMakeLists.txt` + 编译配置后，自动按实际参与编译的目标/源文件确定追溯范围**。后端发现引擎、契约和真实产物见 [`project_import/README.md`](../../project_import/README.md)。

## 目录与来源

```text
examples/cmake-adm/
├── CMakeLists.txt                     真实 CMake 工程：显式源列表、C11、两个选项、无网络/GLOB/FetchContent
├── CMakePresets.json                  version 6，三 configurePreset + buildPresets/testPresets
├── README.md                          本文件
├── include/
│   ├── adm.h                          原 ADM 公共头，字节一致副本（非编译 header）
│   └── adm_ext_diag.h                 可选扩展诊断公共接口（仅 ADM_ENABLE_EXT_DIAG=ON 时列入 target）
├── requirements/
│   └── LLR_Snapshot.doors.csv         原 12 条合成 DOORS 风格快照，字节一致副本（供隔离证据 staging；不是 CMake 源码）
├── src/
│   ├── adm_alert.c / adm_altitude.c / adm_config.c / adm_health.c /
│   │   adm_input.c / adm_monitor.c / adm_output.c / adm_watchdog.c
│   │                                  原 ADM 8 个产品 C11 翻译单元，字节一致副本
│   └── adm_ext_diag.c                 新增可选产品源：带 @brief/@details 候选意图线索和 @satisfies SSY-LLR-013
└── tests/
    └── adm_cmake_smoke_test.c         合成主机 smoke test（独立 adm_tests target；带 SSY-LLR-001 标签用于范围反事实）
```

8 个产品 `.c` 与 `include/adm.h` 是从 `examples/air-data-monitor/` 原样复制的字节一致副本，原目录未改；`requirements/LLR_Snapshot.doors.csv` 同样为副本。为证明字节一致可比较两边 `shasum -a 256`。本目录**没有**复制原 `tests/test_adm.c`（其 trace 行为由 `project_import/tests` 的覆盖测试与冻结 engine 原测试保障），新增的测试只服务 CMake 范围演示。`adm_ext_diag.c`、`include/adm_ext_diag.h`、`tests/adm_cmake_smoke_test.c`、CMake/preset 文件是本切片为演示新写的合成内容，不是真实机载代码。

## 三个真实配置预设

从本目录执行 `cmake --preset <name>`（需 CMake ≥3.25，已验证 CMake 4.3.3；Ninja 已安装）。`CMakePresets.json` 的 `generator` 都是 `Ninja`，`binaryDir` 为 `${sourceDir}/build/${presetName}`；`adm-ext-diag` 与 `adm-with-tests` 用 `inherits: adm-core`。

| preset | displayName | CMAKE_BUILD_TYPE | ADM_ENABLE_EXT_DIAG | ADM_BUILD_TESTS | CMake 实际参与内容 | 默认证据范围（仅 included） |
| --- | --- | --- | --- | --- | --- | --- |
| `adm-core` | ADM Core — 生产核心 (C11, Release) | `Release` | `OFF` | `OFF` | 唯一 target `adm_core` STATIC_LIBRARY：8 个原产品 `.c` + header `include/adm.h` | 9 文件 = 8 TU + 1 header；排除 0 |
| `adm-ext-diag` | ADM Core + 外部诊断 (C11, Release) | `Release` | `ON` | `OFF` | `adm_core` 额外编译 `src/adm_ext_diag.c` 并列出 `include/adm_ext_diag.h`；定义 `ADM_ENABLE_EXT_DIAG=1` | 11 文件 = 9 TU + 2 headers；排除 0 |
| `adm-with-tests` | ADM Core + 测试目标 (C11, Debug) | `Debug` | `OFF` | `ON` | `adm_core` 同 core；另真实配置独立 `adm_tests` EXECUTABLE（链接 `adm_core`，源 `tests/adm_cmake_smoke_test.c`），`enable_testing()`/`add_test(NAME adm_cmake_smoke ...)` | 仍 9 文件 = 8 TU+1 header；`adm_tests` `scope:"test", included:false, reason:"excluded:test-target"`；`excludedSources`=测试文件 1 个；生成 0 |

`CMakeLists.txt` 用 `option(... OFF)` 定义两个开关；`adm_core` 由显式 `set(ADM_PRODUCT_SOURCES ...)` + `set(ADM_PUBLIC_HEADERS include/adm.h)` 构建，无 `file(GLOB)`。`if(ADM_ENABLE_EXT_DIAG)` 时 `target_sources(adm_core PRIVATE src/adm_ext_diag.c include/adm_ext_diag.h)` 并 `target_compile_definitions(adm_core PUBLIC ADM_ENABLE_EXT_DIAG=1)`；`if(ADM_BUILD_TESTS)` 时添加 `adm_tests`。`C_STANDARD 11` / `C_STANDARD_REQUIRED YES` / `C_EXTENSIONS NO` / `c_std_11` 确保 C11；Clang/GNU 下 `-Wall -Wextra -Werror -pedantic`，全部演示源无警告编译通过。无第三方依赖、无断言联网的 `FetchContent`、无外部工具链。

### 快速命令

```bash
# 在 examples/cmake-adm/
cmake --list-presets
cmake --preset adm-core
cmake --preset adm-ext-diag
cmake --preset adm-with-tests

# 可选：主机 arm64 真编译（合成演示，非嵌入式交叉交付）
cmake --build --preset adm-core
cmake --build --preset adm-ext-diag
cmake --build --preset adm-with-tests
ctest --preset adm-with-tests --output-on-failure
```

本机已实际验证三预设 configure 成功且 `cmake --build` 成功：core `libadm_core.a` 编译 8 TU；ext `libadm_core.a` 编译 9 TU（包含 `adm_ext_diag.c`）；with-tests 生成 `adm_core` 静态库 + `adm_tests` 可执行，`ctest` 1/1 通过，运行 `adm_tests` 输出 `ADM CMake smoke test: PASS (synthetic demo)` 退出 0。验证记录见 [`project_import/verification/preset-build-verification.log`](../../project_import/verification/preset-build-verification.log)。为不把二进制/缓存留进 examples，验证用 `-B project_import/.work/preset-verify/<preset>` 覆盖输出目录并清理，交付时本目录无 `build/`。这些是主机 arm64 合成演示构建，不是经鉴定的嵌入式目标构建/测试。

## 可选源与真实 DOORS 交接场景

`src/adm_ext_diag.c` 仅在 `ADM_ENABLE_EXT_DIAG=ON` 时编入产品库。它实现一个纯整数、无动态内存的合成扩展诊断筛选 API：`adm_ext_diag_stale_channels(enabled_mask, sample_age_ms, channel_count)` 返回使能通道中样本年龄严格大于 `ADM_EXT_DIAG_STALE_AGE_MS`（250 ms）的陈旧位掩码，250 ms 边界为新鲜；辅助 `adm_ext_diag_is_degraded(stale_mask, enabled_mask)` 报告是否有使能通道陈旧。头文件 `include/adm_ext_diag.h` 注释为合成演示，不声称实际机载诊断能力。

主函数带完整 Doxygen `@file/@brief/@details/@param/@return/@note` 与 **`@satisfies SSY-LLR-013`（第 39 行）**。`@brief/@details` 提供人能据以编写候选低层需求的行为线索（输入位掩码参与范围、禁用/越界通道忽略、NULL 或 count 0 返回 0、严格大于 250ms、边界新鲜、无分配不修改输入、返回掩码）。**它们是合成候选线索，不是正式 LLR 正文或已批准需求。** 现有 DOORS 快照只有 `SSY-LLR-001`…`SSY-LLR-012`，**没有 013**；因此它应经 `doors-onboarding` 交人工“待核实 / 候选新增需求”，不得自动当批准需求、不得私自伪造加入快照。冻结 engine 对 ext-diag 模型实际得到：`validLocations=14, orphanReferences=2, totalAnnotations=16, issues=2, covered=10, gaps=2, coveragePct=83.3`；013 是 `orphanReferences` 之一并带源位置/符号，没有提升覆盖。原 `adm_health.c` 的孤立错误引用 `SSY-LLR-099` 仍存在。core/with-tests 仍 `orphanReferences=1(099), totalAnnotations=15, validLocations=14`。

## 测试文件为何带标签、为何默认不纳入

`tests/adm_cmake_smoke_test.c` 是仅在 `ADM_BUILD_TESTS=ON` 时独立编译的合成主机 smoke test（不链接第三方测试框架；检查 `adm_timestamp_is_fresh` 的年龄边界/回绕和 `adm_pressure_raw_in_range` 的 400/3800 边界）。它属于 test target `adm_tests`，不是产品源；默认生产证据范围据 target 名称/FOLDER 等规则排除 `adm_tests`（`scope:"test", included:false, reason:"excluded:test-target"`），扫描仍把 target 与文件、编译 flags、真实注释观察列出供审阅。测试辅助函数故意带 Doxygen `@satisfies SSY-LLR-001`（第 22 行）用于证明范围有实质影响：若错误把测试当 included 交给冻结 engine，会多出一个有效位置和一条标注（`validLocations` 14→15、`totalAnnotations` 15→16）；正确隔离 staging 则 with-tests 证据与 core 字节完全相同。不要为了让测试显示覆盖而把它纳入生产证据；具名测试追溯是另一套 `@verifies`/GTest 域，不在本项目导入范围。

## 与 importer 的关系

TraceWeave importer 不用本 README 或 glob 扫描本目录源码，而是真实配置后读取 CMake File API 的 `codemodel-v2`回复。核心扫描命令（从仓库根）：

```bash
PYTHONPATH=project_import python3 -m traceweave_import \
  --source examples/cmake-adm --preset adm-core --out /tmp/scan-adm-core.json
```

`--preset` 可以是上表三个名字；fresh configure 由 importer 在你指定的 `--build-dir`（或自动清理临时目录）执行，不 build/run。预期 scan 统计：core `targets 1/1, TU8, headers1, excluded0, uniqueSourceFiles9`；ext `targets1/1, TU9, headers2, excluded0, uniqueSourceFiles11`；with-tests `targetsTotal2/targetsIncluded1, TU8, headers1, excluded1, uniqueSourceFiles10/includedSourceFiles9`。可复制给 studio 的稳定真实快照和 DOORS 交接输入已生成在 `project_import/build/demo/`，契约见 `project_import/README.md`。本目录不是适航软件交付物，仅工具演示。
