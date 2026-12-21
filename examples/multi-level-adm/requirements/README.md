# SYNTHETIC DEMO inputs · 三层需求合成输入快照

> **SYNTHETIC DEMO / 合成演示，非真实 DOORS 导出，非批准或认证证据。** 本目录三个 `.doors.csv` 是人工编写的合成夹具，用于验证 SSY TraceWeave 的三层需求导入、链接规范化与界面联调。不得当作真实航电需求、适航批准、符合性或认证声明。

## 输入文件

| 文件 | 层级/格式 | 行数 | 字节 | SHA-256 | 用途 |
|---|---|---:|---:|---|---|
| `TOP_Snapshot.doors.csv` | TOP，严格 `doors-csv-v1` 九列 | 4 数据行 | 2130 | `0376490ce0c55df73d166f997a2975c17fa0aba9e490fbfbc59c1b5fcf5571aa` | `--top` 输入；节点层级只由 `--top` 角色决定，不靠 ID 前缀猜 |
| `HLR_Snapshot.doors.csv` | HLR，严格 `doors-csv-v1` 九列 | 8 数据行 | 4038 | `14f5fbea0f55063e686a9c86100154630576e68f1ce3788e0a7e9ccc63ff5ca8` | `--high` 输入 |
| `TRACE_LINKS.doors.csv` | 层间链接，`doors-trace-links-v1` | 25 数据行 | 4576 | `d93784121cb02c6521ae30f0ffbc269354fbdeb6f1e970eb1127a1c5a1ee7113` | `--links` 输入；每行一条 SourceID→TargetID 的权威层间关系 |

LLR 不使用新快照文件：12 条冻结低级需求来自 `--base-model engine/build/demo/trace-model.json`（其来源为原有 `examples/air-data-monitor/requirements/LLR_Snapshot.doors.csv`，未复制、未改写）。`hierarchy/tools/generate_demo_inputs.py` 可确定性重生成以上三份 CSV。

## 快照约定与合成标识

- 均 UTF-8 BOM 开头、CRLF 记录、固定无引号表头 `ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified`，数据字段全引号、纯文本 RFC4180 转义。`TOP_Snapshot` / `HLR_Snapshot` 通过冻结的 `doors/validate_doors_csv.py`（`VALID`）；该通过仅证明格式符合合成契约，**不证明 DOORS 来源、真实性或批准**。
- 每条 TOP/HLR 正文都明显含「合成演示」字样，高级需求正文末尾统一附「（合成演示高级需求，非真实适航需求，不构成批准或认证证据。）」；`Status` 均为 `Synthetic-Demo`（不是 `Approved`）。`Module` 为 `/SSY_TraceWeave/ADM/TopLevelRequirements`、`/SSY_TraceWeave/ADM/HighLevelRequirements`，版本 `C.1`；`Modified` 为固定十进制 Unix 秒（2026-11-18 的演示时间）。这些合成属性不代表任何真实基线或批准状态。
- 原有 R4 LLR 快照使用当时引擎的展示型字段格式，本工具不解析/不改写它；不复用它作为新严格校验器的样本。

## 链接导出约定（`doors-trace-links-v1`）

- 表头：`LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,LinkType,Status`；UTF-8 BOM + CRLF + 全引号（导入器亦接受无 BOM、任意列顺序并保留已知可选列）。
- `SourceID`/`TargetID` 是业务需求 ID（与各快照 `ID` 一致），不是 DOORS Object ID / Absolute Number。方向按导出原样 `Source→Target`；导入器规范化为高一级→低一级并保留 `rawDirection/rawSourceId/rawTargetId/rawRelation`。
- 本夹具 25 行：10 条 TOP→HLR `Relation=derives`（LinkType `Derives`）、15 条 HLR→LLR `Relation=refines`（LinkType `Refines`）；`Status=active`，`LinkModule=/SSY_TraceWeave/ADM/TraceLinks`。`LinkID` `LNK-0001…LNK-0025` 是合成行标签，不是 DOORS 原生链接主键。
- **反向导出 2 行**：行 10（`LNK-0009`）原始 `SSY-HLR-005 → SSY-TOP-004`；行 23（`LNK-0022`）原始 `SSY-LLR-012 → SSY-HLR-005`。这两行在导入后分别成为 `SSY-TOP-004→SSY-HLR-005`（link-0009）与 `SSY-HLR-005→SSY-LLR-012`（link-0022），`rawDirection:"reversed"`；其余 23 条 `as-exported`。这是演示“按权威方向读取并规范化”的合成样例。
- `LinkType/Status/Module*` 是合成夹具列，按导出原样保留；`Status` 为空时导入器按 `active` 处理是工具约定，不是 DOORS 语义推断。`Relation` 不设封闭枚举，导入器原样保留并仅映射已知中文标签。
- 全部关系手工写成，**不按编号/标题相似性生成**。任何非相邻层、同层、自环、未知端点、重复边等都应由导入器显式诊断；本演示文件没有非法行（`hierarchy.issues=[]`），非法诊断样例在 `hierarchy/tests/test_diagnostics_and_failures.py`，不在演示数据中伪造错误。

## 预期与声明

实测统计与每个示例查询结果见上级目录 `../expected-hierarchy.json`，说明见 `../README.md` 与 `../../../hierarchy/README.md`。核心数字：TOP 4 / HLR 8 / LLR 12 = 24 需求；有效层间边 25（TOP→HLR 10、HLR→LLR 15，含 2 条反向导出规范化）；层间缺口仅 `SSY-HLR-008` 缺下游（刻意保留）；base 的 12 LLR / 10 covered / 2 gaps / 14 valid locations / 1 orphan 不变。

本目录所有文本、正文、状态与预期结果均不构成真实航电需求、适航批准、DO-178C 符合性或认证证据；仅为合成演示。
