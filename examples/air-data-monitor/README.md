> **SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件**
>
> 本目录全部内容是为 SSY TraceWeave（溯织）原型、自动化测试和局方演示而人工编写的**合成演示数据**。它不是任何真实机型的软件、需求或审定证据，未经任何适航审查、批准或认证，也不得用于真实机载产品。文中出现的项目名、基线号、模块名和工具导出的字段均为演示用途，不指向任何真实公司、产品或证书。

# ADM 大气数据监控器（Air Data Monitor）— 合成演示工程

**ADM 大气数据监控器（合成演示）** 是一个规模适中、可真实编译运行的 C11 安全关键风格演示工程。它把“大气数据监控”拆成可以独立单元测试的小问题：采样新鲜度、压力 ADC 原始码值合理性、ISA 压力高度解算、垂直速度限幅、高度超限告警迟滞、故障计数与健康恢复，以及失效安全输出。代码全部使用固定宽度整数、调用者持有的状态和确定性算术，不含动态内存分配、浮点运算、全局可变状态或平台相关扩展。

工程同时提供一份 DOORS 风格的 LLR 导出快照和一份机器可核对的预期追溯清单，专门用于展示需求覆盖扫描中的三类情况：**有效链接**、**声明缺口（gap）** 和 **孤立错误引用（orphan）**。快照中的 12 条 LLR 均为合成文本，不是从任何真实 DOORS 数据库导出。

| 元数据 | 值 |
| --- | --- |
| 工程显示名 | ADM 大气数据监控器（合成演示） |
| 英文名 | Air Data Monitor — Synthetic Demo |
| 工程标识 | `adm-air-data-monitor` |
| 演示基线 | `ADM-SYNTHETIC-1.0` |
| 快照日期 | `2026-11-18` |
| 需求模块 / 版本 | `SSY_LowLevelRequirements` / `C.3` |
| 实现语言与目标风格 | ISO C11；DO-178C Level C 风格（合成演示，不主张符合性或认证） |
| 追溯快照 | [requirements/LLR_Snapshot.doors.csv](requirements/LLR_Snapshot.doors.csv) |
| 机器可读契约 | [expected-trace.json](expected-trace.json) |

## 目录说明

```text
examples/air-data-monitor/
├── README.md                              本文件：合成声明、构建说明、功能口径与追溯映射
├── Makefile                               主机端构建、自测与口径核对（all / test / check / clean）
├── expected-trace.json                    预期追溯契约：需求→函数列表、gap、orphan、汇总统计
├── include/
│   └── adm.h                              公共类型、常量与 API 原型；原型不重复携带追溯标签
├── requirements/
│   ├── README.md                          快照用途、字段与读回方式
│   └── LLR_Snapshot.doors.csv             UTF-8 BOM 的 12 条合成 LLR（DOORS 风格导出快照）
├── src/
│   ├── adm_input.c                        001 时间戳新鲜度、002 原始码值范围、未单独标号的 ADC 传递辅助
│   ├── adm_altitude.c                     003 ISA 压力高度、004 垂直速度限幅与组合的 altitude step
│   ├── adm_alert.c                        005 迟滞锁存、011 告警等级映射以及组合的 alert update
│   ├── adm_health.c                       006 饱和计数、007 故障置位、012 五周期恢复、诊断清零
│   ├── adm_output.c                       010 上电/失效安全默认输出
│   ├── adm_watchdog.c                     与 gap 008 对应的看门狗服务窗口实现（无标签）
│   ├── adm_config.c                       与 gap 009 对应的 CRC-16/CCITT-FALSE 配置校验（无标签）
│   └── adm_monitor.c                      顶层周期编排、失效安全发布与恢复集成
└── tests/
    ├── test_adm.c                         纯 C11、无第三方依赖的主机自测
    └── verify_snapshot.py                 Python 标准库脚本：核对 CSV、源码标签、函数映射与汇总
```

`build/` 由 `make` 按需创建，不属于源码交付内容。生产源码的公共入口是 [include/adm.h](include/adm.h)；直接调用各小函数或使用 `adm_monitor_init()` / `adm_monitor_step()` / `adm_monitor_output()` 的周期编排均可。

## 构建与自测

只需要一个支持 C11 的 C 编译器和 `make`。`make check` 另外需要 `python3`（只用标准库，无第三方包）。

```sh
cd examples/air-data-monitor

make test          # 严格告警编译自测程序并运行纯 C 主机自测
make check         # 先运行自测，再用 Python 核对快照、源码标签与 expected-trace.json 口径
make clean         # 删除 build/
```

Makefile 默认使用 `CC ?= cc`，可用 `make test CC=clang`、`make test CC=gcc` 等方式换用任意 C11 编译器。默认编译选项为 `-std=c11 -Wall -Wextra -Werror -pedantic`。也可绕过 make 直接编译：

```sh
mkdir -p build
cc -std=c11 -Wall -Wextra -Werror -pedantic -Iinclude \
   src/*.c tests/test_adm.c -o build/test_adm
./build/test_adm
python3 tests/verify_snapshot.py
```

本工作区最近一次自检环境为 Apple clang 17.0.0（`clang-1700.6.3.2`，arm64-apple-darwin）与 Python 3.14.6：严格选项编译通过，自测为 `11433 checks, 0 failure(s), 16 test groups`，退出码 0。自测是本工程作者编写的主机级冒烟/单元测试，用于快速回归，不构成独立验证、工具鉴定或适航证据。

## 功能口径摘要

以下摘要便于代码审阅；逐条的规范表述、边界和返回值以快照中的 LLR 正文为准，具体公式和注释同时写在对应函数的 Doxygen 块及 `include/adm.h` 常量定义处。

- **输入与 ADC 传递（001、002）**：`adm_timestamp_is_fresh` 用无符号 32 位差 `now_ms - sample_ms` 计算样本年龄，回绕按模 2^32 处理；`age_ms ≤ 100 ms` 为新鲜，`> 100 ms` 为陈旧，超前于 `now_ms` 的“未来”时间戳会得到巨大年龄而判陈旧。`adm_pressure_raw_in_range` 在做任何换算前检查 `int32_t` 原始码值是否处于闭区间 `[400, 3800] counts`。未单独标号的 `adm_raw_counts_to_pressure_pa` 是合成传递曲线：把 0..4095 counts 线性映射到 0..120000 Pa 并四舍五入到 1 Pa，超出范围先夹持。
- **压力高度与垂直速度（003、004）**：`adm_pressure_to_altitude_ft` 用 ISA-1976 下大气整数锚点表（−1000 ft 至 50000 ft，每 1000 ft 一项共 52 项，压力四舍五入到 1 Pa），对相邻锚点按压力线性插值并把英尺四舍五入到最近整数（恰好 0.5 ft 向上入）；高于等于 105041 Pa 饱和到 −1000 ft，低于等于 11597 Pa 饱和到 50000 ft。`adm_altitude_rate_limit` 把请求垂直速度饱和到 `[−6000, +6000] ft/min`。`adm_altitude_step` 首个有效样本直接装载目标高度并输出 0 ft/min；之后每周期允许的高度变化最多 `floor(6000 × Δt_ms ÷ 60000)` ft（`Δt_ms` 为回绕安全的无符号时间戳差，0 时允许 0 ft），超限只走边界量并置 `rate_limited = true`，同时按实际高度增量折算并限幅输出垂直速度。
- **告警映射与迟滞（005、011）**：`adm_alert_level` 是无状态等级映射：`altitude_ft < 12000` 返回 `ADM_ALERT_NONE`，`12000 ≤ altitude_ft < 15000` 返回 `ADM_ALERT_CAUTION`，`≥ 15000` 返回 `ADM_ALERT_WARNING`。`adm_alert_hysteresis_trigger` 在 `altitude_ft ≥ 12000 ft` 为真，`adm_alert_hysteresis_release` 在 `altitude_ft ≤ 11800 ft` 为真；`adm_alert_update` 维护锁存：未置位时仅 ≥12000 ft 置位，已置位时仅 ≤11800 ft 解除，仍置位且基础映射为 NONE 的输入（即 `11800 < altitude_ft < 12000` 的已锁存区间）抬升为 CAUTION，不会在该区间反复抖动。注意 `adm_alert_hysteresis_release` 只是被 `adm_alert_update` 调用的无标签 helper；005 的声明锚点在 trigger helper 与 update 顶层。
- **健康管理（006、007、012）**：故障计数器为 `uint8_t`，`adm_fault_count_step` 做饱和加一，`254 → 255`、`255 → 255` 不回绕。`adm_health_update` 在连续无效周期累加计数，达到阈值 `ADM_HEALTH_FAULT_THRESHOLD = 3 counts` 即置位并保持 `fault_latched`；未锁存时有效周期清零计数。锁存后 `adm_health_update` 的有效周期委托 `adm_health_recover` 推进恢复：每周期 `recovery_count + 1`，达到 `ADM_HEALTH_RECOVERY_CYCLES = 5 counts` 的那次调用返回 true 并同时清除锁存及两个计数；任何无效周期清零恢复计数，因此 5 个有效周期必须连续。`adm_fault_count_clear` 是真实存在的初始化/诊断计数器清零函数，不清除锁存。
- **失效安全输出（010）**：`adm_output_set_safe` 固定写入 `valid = false`、`altitude_ft = 0 ft`、`vertical_speed_fpm = 0 ft/min`、`alert_level = ADM_ALERT_WARNING`。`adm_monitor_init` 上电即发布该状态；`adm_monitor_step` 对缺失、陈旧、越界样本以及健康锁存期间（含恢复进行中）立即发布固定失效安全值，不保持或外推上一周期数据，直到重新取得有效周期且健康恢复。
- **顶层编排**：`adm_monitor_step(monitor, now_ms, sample)` 返回 true 仅表示本周期发布了有效、未故障的输出；`adm_monitor_output(monitor)` 返回只读发布记录。周期计数、拒绝周期数、故障锁存期间周期数在 `adm_monitor_t` 中。它是演示用小状态机，不是分区、调度或多核实现。

## 需求到代码的预期映射

下表与 [expected-trace.json](expected-trace.json) 的 `requirements`、`annotatedFunctions` 完全一致。标签均只写在 `src/*.c` 的函数定义前；`include/adm.h` 的原型不重复携带。表中的“有效位置”按**标签 ID 值**计数：一个 `@satisfies` 行里用逗号列出多个 ID 时，每个 ID 各算一个位置；同一函数块的多个独立标签行也各算一个位置。

| LLR ID | 标题 | 状态 | 有效位置 | 带有效标签的函数（定义所在文件） |
| --- | --- | --- | ---: | --- |
| `SSY-LLR-001` | 采样时间戳新鲜度判定 | covered | 1 | `adm_timestamp_is_fresh`（`src/adm_input.c`） |
| `SSY-LLR-002` | 压力 ADC 原始码值范围校验 | covered | 1 | `adm_pressure_raw_in_range`（`src/adm_input.c`） |
| `SSY-LLR-003` | 压力高度 ISA 解算与四舍五入 | covered | 2 | `adm_pressure_to_altitude_ft`、`adm_altitude_step`（`src/adm_altitude.c`） |
| `SSY-LLR-004` | 垂直速度 ±6000 ft/min 限幅 | covered | 2 | `adm_altitude_rate_limit`、`adm_altitude_step`（`src/adm_altitude.c`） |
| `SSY-LLR-005` | 高度超限告警迟滞锁存 | covered | 2 | `adm_alert_hysteresis_trigger`、`adm_alert_update`（`src/adm_alert.c`） |
| `SSY-LLR-006` | 故障计数器饱和递增 | covered | 1 | `adm_fault_count_step`（`src/adm_health.c`） |
| `SSY-LLR-007` | 故障计数达到阈值置故障锁存 | covered | 1 | `adm_health_update`（`src/adm_health.c`） |
| `SSY-LLR-008` | 看门狗服务窗口与喂狗要求 | **gap** | 0 | 无声明锚点；相关实现位于 `src/adm_watchdog.c`，故意不标注 |
| `SSY-LLR-009` | 配置表 CRC-16/CCITT 校验 | **gap** | 0 | 无声明锚点；相关实现位于 `src/adm_config.c`，故意不标注 |
| `SSY-LLR-010` | 上电与故障失效安全默认输出 | covered | 1 | `adm_output_set_safe`（`src/adm_output.c`） |
| `SSY-LLR-011` | 压力高度告警等级映射 | covered | 2 | `adm_alert_level`（独立标签）、`adm_alert_update`（与 005 同行逗号标签，`src/adm_alert.c`） |
| `SSY-LLR-012` | 故障锁存连续 5 个有效周期恢复 | covered | 1 | `adm_health_recover`（`src/adm_health.c`） |
| **合计** | **12 条 LLR** | **10 covered / 2 gaps** | **14** | **12 个带有效标签的函数** |

### 多需求注释的两个示例

1. **一个函数块、两条独立标签行** — `adm_altitude_step` 的 Doxygen 块末尾紧邻函数定义处分别写有 `@satisfies SSY-LLR-003` 与 `@satisfies SSY-LLR-004`，两行各贡献一个有效位置，体现同一实现同时覆盖两个需求。
2. **一行标签、逗号分隔多个 ID** — `adm_alert_update` 的 Doxygen 块中只有一行标签 `@satisfies SSY-LLR-005, SSY-LLR-011`。这一行按 ID 值计为两个有效位置：一个归 `SSY-LLR-005`，一个归 `SSY-LLR-011`；两个 ID 都是快照中真实存在的需求，没有额外加入未列需求。

### 故意缺口（gaps）

`SSY-LLR-008` 与 `SSY-LLR-009` 在快照中存在且状态为 Approved，但生产源码中没有任何标签值指向它们。与它们对应的功能并非空壳：`src/adm_watchdog.c` 的 `adm_watchdog_init` / `adm_watchdog_service` 实现 [0, 100] ms 首次服务窗口、后续 40–100 ms 接受区间以及过早/超时粘滞故障；`src/adm_config.c` 的 `adm_crc16_ccitt_false` / `adm_config_crc_valid` 实现多项式 0x1021、初值 0xFFFF、不反射、无异或的 CRC-16/CCITT-FALSE（标准向量 `"123456789" → 0x29B1`）和小端序尾校验。两者都有主机自测覆盖，只是**没有声明追溯标签**，所以覆盖扫描应把它们报告为两个缺口。这用来演示“工具只能报告声明缺口，不能自动证明代码缺失或功能无效”，不要通过给它们补标签来“修绿”预期结果，除非同时有意更新 `expected-trace.json` 与本文档。

### 孤立错误引用（orphan）

| 标签所在函数 | 文件 | 源码中的错误标签 | 说明 |
| --- | --- | --- | --- |
| `adm_fault_count_clear` | `src/adm_health.c` | `@satisfies SSY-LLR-099` | 模拟需求 ID 录入 typo：注释块格式完整，函数真实且被 `adm_health_init` 调用，但快照中不存在 `SSY-LLR-099`，所以不能算作有效覆盖，只计入 1 个孤立位置。 |

`SSY-LLR-099` 在生产源码中只在这一处标签出现一次，不存在于快照。孤立引用不增加 covered，也不计入任何 LLR 的 validLocations；它只增加 orphanReferences 和 totalAnnotations。

## 预期追溯统计

| 指标（`expected-trace.json` 的 `summary` 键） | 预期值 | 口径 |
| --- | ---: | --- |
| `requirements` | 12 | 快照中的 LLR 行数，固定 `SSY-LLR-001`…`SSY-LLR-012` |
| `covered` | 10 | 至少被一个合法标签 ID 指中的需求数（001–007、010–012） |
| `gaps` | 2 | 快照中存在但没有任何合法锚点的需求数（008、009） |
| `validLocations` | 14 | 所有能解析到快照 ID 的标签值位置数 |
| `orphanReferences` | 1 | 所有不能解析到快照 ID 的标签值位置数（仅 `SSY-LLR-099`） |
| `totalAnnotations` | 15 | 生产源码中全部标签值位置数 = 14 + 1 |
| `coveragePct` | 83.3 | `covered ÷ requirements × 100 = 10 ÷ 12 × 100 = 83.333…`，保留一位小数得 **83.3**（百分数，不是 0.833） |

按各需求汇总有效位置：`1 + 1 + 2 + 2 + 2 + 1 + 1 + 0 + 0 + 1 + 2 + 1 = 14`。源码里原始 `@satisfies` 标签**行**为 14 行，其中 `adm_alert_update` 的一行含两个 ID，因此标签 **ID 值**总命中为 15。`covered + gaps = 12` 且 `validLocations + orphanReferences = totalAnnotations = 15` 应同时成立。

## expected-trace.json 核对契约

[expected-trace.json](expected-trace.json) 是供工具集成与自动核对使用的机器可读预期，不是编译期输入。主要字段：

- `project` / `module` / `requirementSnapshot`：最终展示口径（项目名、描述、基线 `ADM-SYNTHETIC-1.0`、模块名与版本、快照路径与列）。
- `summary`：上表的 7 个统计量及 `definitions` 口径说明。
- `requirements[]`：每条 LLR 的 `id`、`title`、`covered`、`status`（`covered` 或 `gap`）、`validLocations` 与 `locations[]`（函数名、相对文件路径、注释风格）；缺口条目为 0 与空列表并带说明。
- `gaps` 与 `orphanReferences[]`：分别为 `["SSY-LLR-008", "SSY-LLR-009"]` 和唯一孤立项 `SSY-LLR-099 → adm_fault_count_clear`（`src/adm_health.c`，1 个位置）。
- `annotationExamples`：`adm_altitude_step` 的“两行独立标签”和 `adm_alert_update` 的“同行逗号两个 ID”两个示例。
- `annotatedFunctions[]`：全部 13 个带标签函数的逐函数核对表（12 个只含有效标签的函数 + 1 个只含孤立标签的 `adm_fault_count_clear`），包括 `validIds`、`validCount`、`orphanIds`、`orphanCount`；`adm_alert_update` 另标 `commaSeparatedSingleTagLine = true`。
- `relatedUnanchoredFunctions[]`：其余无标签生产函数及各自说明，便于区分“未被任何需求声明的通用函数/helper”与真正的需求缺口。
- `sourceRoots`、`build`：扫描根 `src` 与 `include`、C11 严格编译选项和 make 目标。

核对脚本 `python3 tests/verify_snapshot.py` 的实际做法是：用 Python `csv` 模块以 `utf-8-sig` 读回快照并检查 BOM、精确 9 列表头、12 行、固定 ID/标题/模块版本/连续 Absolute Number/数字 Object ID/Approved/固定 Modified；然后只扫描 `src` 与 `include` 下的 `.c`/`.h`，把每个包含标签的 Doxygen 块绑定到紧随其后的函数定义，逐 ID 建索引，核对每条需求的函数列表、逐函数有效与孤立 ID、孤立 ID 在源码中只出现一次、原始标签行数与值数以及全部汇总值。任何一处不一致都会打印 `FAIL:` 并以非零状态退出。预期口径下它应输出 `PASS` 和 `coveragePct=83.3`。

若要修改演示：请同步更新源码标签、快照（12 条合成标题与正文；如重新生成，用同样的 `csv` 模块写入 UTF-8 BOM）、`expected-trace.json` 与本 README，再运行 `make check`。需求正文的权威来源只有 [requirements/LLR_Snapshot.doors.csv](requirements/LLR_Snapshot.doors.csv)；本 README 仅列 ID、标题和映射摘要，不复制完整规范正文，避免出现两份可被 glob 扫到的需求文本。

## 合成边界与已知限制

- **不是适航软件**：这是合成演示，不满足也不声称满足 DO-178C、DO-254、DO-330 或任何标准的任何目标；没有真实的计划、标准、验证独立性、配置索引、同行评审、工具鉴定、生命周期数据或审定机构批准。DO-178C Level C 仅作为写代码和演示时的“风格”参照。
- **不是真实项目数据**：快照的模块名、版本 `C.3`、Absolute Number、Object ID、Approved 状态和 Modified 时间均为人工固定的合成值；不代表真实 DOORS 数据库、真实公司、真实证书或任何审批签名。CSV 首行必须是精确表头，无法插入注释横幅，因此以 UTF-8 BOM 原样呈现，并在每条 `Text` 末尾明确附加合成演示标记；其余文件均在顶部或开头携带本声明。
- **算法是简化模型**：ADC 传递曲线、52 点 ISA 表及线性插值、告警阈值和健康计数阈值只是为了产生可验证的确定性行为，未按真实大气数据计算机的精度、温度/静压补偿、传感器冗余、故障概率或 ARP 标准设计；32 位毫秒计数器假设调用方提供单调回绕时基，没有时钟监控硬件。
- **验证范围有限**：主机自测只覆盖单线程调用和上述边界/组合场景，没有形式化证明、MC/DC、目标编译器/目标硬件测试、最坏执行时间分析、栈深度分析、中断/并发安全分析、分区隔离或工具链鉴定。所有指针入参都做了必要的空指针保护，但调用方仍须按 API 注释先初始化状态对象。
- **无外部依赖与无网络**：生产 C 代码不调用操作系统、网络或动态分配 API；`tests/verify_snapshot.py` 只读取本目录文件。

再次提示：**SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件。**
