# SYNTHETIC DEMO · ADM 三层需求（TOP → HLR → LLR）合成演示

> **警告：本目录全部为合成演示数据（SYNTHETIC DEMO），不是真实适航需求、真实 DOORS 导出或批准/认证证据。** 需求正文、状态（TOP/HLR 为 `Synthetic-Demo`）与预期清单均明示合成；仅用于 SSY TraceWeave 三层导入器、查询和界面联调。它不构成 DO-178C 或任何标准的符合性、批准或认证声明。

本目录与既有 `examples/air-data-monitor/**` 的合成 ADM 工程配套：原有 12 条冻结 LLR 与源码不改，新增 4 条顶层需求（TOP）与 8 条高级需求（HLR），由合成 DOORS trace-link 导出给出层间分解。构建产物在 `hierarchy/build/demo/trace-model.extended.json`，查看 `hierarchy/README.md` 获取完整契约。

## 文件

| 文件 | 内容 |
|---|---|
| `requirements/TOP_Snapshot.doors.csv` | 4 条合成顶层需求，严格 doors-csv-v1 九列（BOM+CRLF），通过 `doors/validate_doors_csv.py` |
| `requirements/HLR_Snapshot.doors.csv` | 8 条合成高级需求，同为严格 doors-csv-v1 九列，通过校验器 |
| `requirements/TRACE_LINKS.doors.csv` | 25 条合成 DOORS trace-link 导出（`doors-trace-links-v1`，表头 `LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,LinkType,Status`）；10 条 TOP→HLR `derives`、15 条 HLR→LLR `refines`；其中 2 条按原始低→高方向导出，导入时规范化 |
| `requirements/README.md` | 输入数据来源、字段/合成标识说明 |
| `expected-hierarchy.json` | 已实测的预期清单：哈希/大小、24 需求、25 规范化边、统计、多父/多子/反向导出示例、8 个 `related` 查询结果、合成声明 |
| `../../hierarchy/build/demo/trace-model.extended.json` | 主 UI 数据源（base R4 + `hierarchy` overlay） |
| `../../hierarchy/build/demo/hierarchy-demo.json` | 仅 overlay 的副本 |

## 合成预期结果（实测）

```text
top=4  high=8  low=12  total=24
links=25  topToHigh=10  highToLow=15  rawLinkRows=25  unresolvedLinks=0
reversedLinks=2  traceGaps=1  issues=0
multiUpstreamRequirements=5  multiDownstreamRequirements=10
```

- base R4（`engine/build/demo/trace-model.json`，sha256 `524f4012…`）未改：LLR 12 条、`covered=10`、`gaps=2`（`SSY-LLR-008`、`SSY-LLR-009` 无代码锚点）、`validLocations=14`、`orphans=1`（`SSY-LLR-099/loc-0010`）全部保留。
- **刻意层间缺口 1 条**：`SSY-HLR-008`「维护诊断记录与趋势上报」由 `SSY-TOP-004` 分配但未分解到任何 LLR，`hierarchy.traceGaps` 唯一报告其 `missing:"downstream", reason:"no-downstream-trace-link"`；`SSY-HLR-008` 没有可达代码位置，查询仍保留其上游 TOP-004。此为合成演示设定，不影响 base LLR 代码统计。
- **多父（多对多）示例**：`SSY-HLR-005` 同受 `SSY-TOP-003`、`SSY-TOP-004` 约束；`SSY-HLR-007` 同受 `SSY-TOP-002`、`SSY-TOP-003` 约束。`SSY-LLR-010` 支持 `SSY-HLR-006/007`；`SSY-LLR-011` 支持 `SSY-HLR-003/007`；`SSY-LLR-012` 支持 `SSY-HLR-004/005`。
- **多子示例**：`SSY-HLR-001/002/003` 各 2 个 LLR，`SSY-HLR-004/005` 各 3 个，`SSY-HLR-007` 2 个；每个 TOP 有 2–4 个 HLR。
- **反向导出规范化示例**：链接 CSV 第 10 行原始 `SSY-HLR-005 → SSY-TOP-004`，导入为 `link-0009`: `SSY-TOP-004 → SSY-HLR-005`（`rawDirection:"reversed"`）；第 23 行原始 `SSY-LLR-012 → SSY-HLR-005`，导入为 `link-0022`: `SSY-HLR-005 → SSY-LLR-012`（`rawDirection:"reversed"`）。其余 23 条 `as-exported`。`Relation` 原文保留。
- 代码侧保持 base：同函数块多标签 `adm_alert_update` → `loc-0003`(LLR-005)、`loc-0004`(LLR-011)；`adm_altitude_step` → `loc-0007`(LLR-003)、`loc-0008`(LLR-004)；`adm_fault_count_clear` 仅有 orphan 标注 `loc-0010→SSY-LLR-099`（查询 `unresolved-only`，不属于三层图）；`tests/test_adm.c` 无标注（查询 `no-annotation`）。

## 映射表（全部由 TRACE_LINKS.doors.csv 权威给出）

TOP → HLR：

| TOP | 子 HLR |
|---|---|
| `SSY-TOP-001` 提供可信的大气数据采样与飞行参数计算 | `SSY-HLR-001` 采样有效性与压力输入合理性校验；`SSY-HLR-002` 气压高度与垂直速度解算 |
| `SSY-TOP-002` 提供及时、确定的高度超限告警 | `SSY-HLR-003` 高度超限告警迟滞与等级映射；`SSY-HLR-007` 告警、故障状态与失效安全输出协调 |
| `SSY-TOP-003` 检测并隔离故障，保证失效安全输出 | `SSY-HLR-004` 故障计数累积、阈值锁存与恢复；`SSY-HLR-005` 看门狗服务与配置完整性校验；`SSY-HLR-006` 上电与失效安全输出管理；`SSY-HLR-007` |
| `SSY-TOP-004` 保障配置完整性与运行可维护性 | `SSY-HLR-005`；`SSY-HLR-008` 维护诊断记录与趋势上报（未分解到 LLR） |

HLR → LLR：

| HLR | 子 LLR（现有 R4 低级需求） |
|---|---|
| `SSY-HLR-001` | `SSY-LLR-001` 采样时间戳新鲜度判定；`SSY-LLR-002` 压力 ADC 原始码值范围校验 |
| `SSY-HLR-002` | `SSY-LLR-003` 压力高度 ISA 解算与四舍五入；`SSY-LLR-004` 垂直速度 ±6000 ft/min 限幅 |
| `SSY-HLR-003` | `SSY-LLR-005` 高度超限告警迟滞锁存；`SSY-LLR-011` 压力高度告警等级映射 |
| `SSY-HLR-004` | `SSY-LLR-006` 故障计数器饱和递增；`SSY-LLR-007` 故障计数达到阈值置故障锁存；`SSY-LLR-012` 故障锁存连续 5 个有效周期恢复 |
| `SSY-HLR-005` | `SSY-LLR-008` 看门狗服务窗口与喂狗要求；`SSY-LLR-009` 配置表 CRC-16/CCITT 校验；`SSY-LLR-012` |
| `SSY-HLR-006` | `SSY-LLR-010` 上电与故障失效安全默认输出 |
| `SSY-HLR-007` | `SSY-LLR-011`；`SSY-LLR-010` |
| `SSY-HLR-008` | （无：刻意层间缺口，仅 `traceGaps` 报告） |

每个 LLR 至少有一个 HLR 父；TOP/HLR 除刻意缺口 HLR-008 外都有下游；所有 4+8+12=24 个需求都至少位于一条从 TOP 出发的层间链路上（HLR-008 链路终止于自身）。

## 重建与验证

```bash
# 可选：只重生成合成输入 CSV（确定性）
python3 hierarchy/tools/generate_demo_inputs.py
# 校验新 TOP/HLR 快照
python3 doors/validate_doors_csv.py examples/multi-level-adm/requirements/TOP_Snapshot.doors.csv
python3 doors/validate_doors_csv.py examples/multi-level-adm/requirements/HLR_Snapshot.doors.csv
# 构建（在 examples/multi-level-adm 下以获得 requirements/... 显示路径）
cd examples/multi-level-adm
PYTHONPATH=../../hierarchy python3 -m tw_hierarchy build \
  --top requirements/TOP_Snapshot.doors.csv --high requirements/HLR_Snapshot.doors.csv \
  --base-model ../../engine/build/demo/trace-model.json --links requirements/TRACE_LINKS.doors.csv \
  --out ../../hierarchy/build/demo/trace-model.extended.json \
  --overlay-out ../../hierarchy/build/demo/hierarchy-demo.json
cd ../..
PYTHONPATH=hierarchy python3 -m tw_hierarchy verify --model hierarchy/build/demo/trace-model.extended.json --base-model engine/build/demo/trace-model.json
PYTHONPATH=hierarchy python3 -m tw_hierarchy related --model hierarchy/build/demo/trace-model.extended.json --id SSY-HLR-005
```

输出字节与哈希见 `expected-hierarchy.json.output` 及 `hierarchy/README.md §1`。`TRACE_LINKS.doors.csv` / `TOP_Snapshot.doors.csv` / `HLR_Snapshot.doors.csv` 是手工编写的合成导出夹具（`Synthetic-Demo`），**不是** DOORS 实测导出；`doors/validate_doors_csv.py` 通过只说明格式，不证明来源或批准。完整 schema、查询语义、诊断与限制见 `hierarchy/README.md`。
