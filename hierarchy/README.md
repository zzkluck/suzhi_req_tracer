# SSY TraceWeave · 三层需求（TOP → HLR → LLR → 代码）后端

> **SYNTHETIC DEMO / 合成演示，非认证证据。** 本目录导入和查询的演示需求、链接与数据均为合成样例，仅用于工具验证，不是真实适航需求、真实 DOORS 导出实测、批准判定、符合性声明或认证证据。演示数据不赋予任何需求“已批准”含义。

本目录只新增三层导入/模型/查询与演示数据；`engine/**` 的 R4 最终模型、`studio/**`、`web/**`、`doors/**` 等均未修改。实现仅依赖 Python 3 标准库，不执行导入的 CSV/JSON 内容，不连接 DOORS。

## 1. 交付物

| 相对仓库根路径 | 大小 (bytes) | SHA-256 | 说明 |
|---|---:|---|---|
| `hierarchy/build/demo/trace-model.extended.json` | 177845 | `e1b7970832949830c8f87dab408fb7d2a5510690a3ba8ce9293ac7df8cd736f7` | **UI/主数据源**：完整 TraceModel v1 = 原 R4 base 全部顶层字段原样 + `hierarchy` overlay |
| `hierarchy/build/demo/hierarchy-demo.json` | 58201 | `327050691751606250a1f6d8aae3d944ccaf9587787f18d349281bf5a0166dce` | 仅 `hierarchy` overlay 的单文件副本，内容与 extended 的 `hierarchy` 深度相等 |
| `engine/build/demo/trace-model.json` | 116462 | `524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39` | 冻结的 R4 base（只读引用，字节未改） |
| `examples/multi-level-adm/requirements/TOP_Snapshot.doors.csv` | 2130 | `0376490ce0c55df73d166f997a2975c17fa0aba9e490fbfbc59c1b5fcf5571aa` | 合成 TOP 快照 4 行（严格 doors-csv-v1） |
| `examples/multi-level-adm/requirements/HLR_Snapshot.doors.csv` | 4038 | `14f5fbea0f55063e686a9c86100154630576e68f1ce3788e0a7e9ccc63ff5ca8` | 合成 HLR 快照 8 行（严格 doors-csv-v1） |
| `examples/multi-level-adm/requirements/TRACE_LINKS.doors.csv` | 4576 | `d93784121cb02c6521ae30f0ffbc269354fbdeb6f1e970eb1127a1c5a1ee7113` | 合成 DOORS trace-link 导出 25 行（`doors-trace-links-v1`） |
| `examples/multi-level-adm/expected-hierarchy.json` | 27958 | `a5c1760132226ad3273ce745442c1506cb2386c915a84b473a0641a30c580191` | 预期清单：需求/链接/统计/多父多子示例/查询示例/合成声明 |
| `examples/multi-level-adm/README.md` | — | — | 合成演示数据说明、映射表与预期结果 |
| `examples/multi-level-adm/requirements/README.md` | — | — | 输入 CSV 的来源、合成标识与合成声明 |

`hashlib.sha256` 可直接复核上述字节。`hierarchy-demo.json` 等实际哈希也记录在 `expected-hierarchy.json.output`（后者自引用文件自身哈希除外）。

## 2. 层级与权威来源

层级名称固定、不可由数据改写：

| id | order | 中文 | englishName | shortName |
|---|---:|---|---|---|
| `TOP` | 1 | 顶层需求 | Top-Level Requirements | 顶层 |
| `HLR` | 2 | 高级需求 | High-Level Requirements | 高级 |
| `LLR` | 3 | 低级需求 | Low-Level Requirements | 低级 |

- **顶层/高级需求节点**只来自各自显式传入的 `--top` / `--high` nine-column DOORS 快照；节点层级由“来自哪个文件/参数”决定，**不按 ID 前缀、标题或相似度猜层级**。演示 ID `SSY-TOP-…` / `SSY-HLR-…` 只是命名约定。
- **低级需求节点**只来自 `--base-model` 中的 base `requirements`（原 R4 的 12 条 LLR，含 `title/text/source` 原样），不从 TOP/HLR 推导，也不改动 base。
- **层间追溯关系**只来自受控的 DOORS trace-link 导出（`--links`）。**不按编号相似、标题相似或相邻编号自动补边**。
- **代码侧 `@satisfies` 是另一回事**：base `codeLocations` 保留为 LLR→代码标注（`loc-0001…loc-0015`、`codeContents` 等原样）；层间 `hierarchy.links` 不从 `@satisfies` 推导，`@satisfies` 也不进入层间 links。base 的 `issues`、`gaps`、`orphans`、`stats` 原封不动。
- 只接受**相邻层** TOP↔HLR、HLR↔LLR 的边；有向规范化后永远 `upstream`=高一级、`downstream`=低一级。原始导出方向、原始 ID、原始 Relation 原文保留在链接记录中。允许多对多与并行边（同节点对不同 Relation 视为不同权威边）。

## 3. CLI

在仓库根目录执行（或把 `<repo>/hierarchy` 加入 `PYTHONPATH`，工作目录任意）：

```bash
PYTHONPATH=hierarchy python3 -m tw_hierarchy --version

# 1) 导入/构建（原子写；失败不改旧输出）
PYTHONPATH=hierarchy python3 -m tw_hierarchy build \
  --top examples/multi-level-adm/requirements/TOP_Snapshot.doors.csv \
  --high examples/multi-level-adm/requirements/HLR_Snapshot.doors.csv \
  --base-model engine/build/demo/trace-model.json \
  --links examples/multi-level-adm/requirements/TRACE_LINKS.doors.csv \
  --out hierarchy/build/demo/trace-model.extended.json \
  --overlay-out hierarchy/build/demo/hierarchy-demo.json

# 2) 结构/统计/引用自检（可选同时证明与 base 的等价性和记录哈希）
PYTHONPATH=hierarchy python3 -m tw_hierarchy verify \
  --model hierarchy/build/demo/trace-model.extended.json \
  --base-model engine/build/demo/trace-model.json [--json]

# 3) 任意节点关联查询
PYTHONPATH=hierarchy python3 -m tw_hierarchy related \
  --model hierarchy/build/demo/trace-model.extended.json --id SSY-HLR-005
PYTHONPATH=hierarchy python3 -m tw_hierarchy related \
  --model hierarchy/build/demo/trace-model.extended.json \
  --file src/adm_alert.c --symbol adm_alert_update
PYTHONPATH=hierarchy python3 -m tw_hierarchy related \
  --model hierarchy/build/demo/trace-model.extended.json \
  --file src/adm_alert.c --line 91 [--out related.json]

# 4) 可选：导出规范化层间边表（BOM+CRLF CSV，供表格查看）
PYTHONPATH=hierarchy python3 -m tw_hierarchy export-csv \
  --model hierarchy/build/demo/trace-model.extended.json --out /tmp/links.csv
```

> 演示构建时若希望 `source.file` 是漂亮的 `requirements/TOP_Snapshot.doors.csv`，可在 `examples/multi-level-adm` 下执行同样命令（`--top requirements/TOP_Snapshot.doors.csv --high requirements/HLR_Snapshot.doors.csv --base-model ../../engine/build/demo/trace-model.json --links requirements/TRACE_LINKS.doors.csv --out ../../hierarchy/build/demo/trace-model.extended.json --overlay-out ../../hierarchy/build/demo/hierarchy-demo.json`）。已落盘的 extended 就是这样生成的；`hierarchy.sources.baseModel.file` 记录为 `../../engine/build/demo/trace-model.json`。路径统一存 POSIX 形式。

退出码：`build` 成功写盘 0；输入契约/IO 致命失败 1（stderr 打印原因，不写/不覆盖）；内部自检失败拒绝写 4。`verify` 有效 0、无效 1、读文件失败 2。`related` 成功（含 `no-annotation`/`unresolved-only`）0、选择器/查询错误 1、模型读取失败 2。`export-csv` 成功 0、失败 1/2。`argparse` 用法错误为 2。

## 4. 输入契约

### 4.1 TOP / HLR 快照（`doors-csv-v1` 九列）

严格复用 `doors/validate_doors_csv.py` 的约定，演示 TOP/HLR 文件均通过该校验器（`VALID`）：

- UTF-8 **必须带 BOM** `EF BB BF`；严格 UTF-8、无 NUL；记录 CRLF；文件尾必须 CRLF。
- 第一行固定不加引号：`ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified`。
- 每条数据恰好 9 列；字段可加引号，`"` 用 `""` 转义，引号内可含逗号/换行。裸 CR/LF、未闭合引号、闭合引号后杂字符、列数不符 → 整份失败。
- `ID` 非空且无首尾空白/控制字符；同一文件与跨 TOP/HLR/base 的所有需求 ID 必须全局唯一，冲突即失败。`Title`/`Text` 必须非空；`Module` 必须是以 `/` 开头的绝对路径；`Module Version` 非空；`Absolute Number` 为正十进制整数；`(Module, Module Version, Absolute Number)` 不得重复；`Object ID` 非空；`Modified` 为十进制 Unix 秒或 `-1`。
- 写盘节点 `source`: `{kind:"doors", module, moduleVersion, absoluteNumber, objectId, status, modified, file, row}`；`row` 是数据行自 2 起的 CSV 行号；`file` 是 CLI 传入路径的 POSIX 显示串。
- base 中冻结的 R4 LLR 快照（`requirements/LLR_Snapshot.doors.csv`，sha `d35269…`）不被重新解析/改写，也不被本工具复制到演示目录；它的 `source` 保留 base 原值。注意：该历史冻结文件使用展示型 `Modified` 与模块名，不是新快照严格校验器的通过样本；新 TOP/HLR 才是严格 doors-csv-v1。

### 4.2 Trace-link 导出（`doors-trace-links-v1`）

约定文件名 `TRACE_LINKS.doors.csv`；实际路径由 `--links` 指定，文件名不参与语义判断。

- UTF-8；**BOM 可选**（带/不带均接受，带为推荐）；严格 UTF-8、无 NUL；记录 CRLF；文件尾 CRLF；RFC4180 引号规则同上。
- 表头一行，列顺序任意、列名区分大小写；表头名不得为空或重复。**必需列 `SourceID, TargetID, Relation`**。
- 识别的可选列（按名读取，缺省为空串）：`LinkID, SourceModule, TargetModule, LinkModule, Status, LinkType`。其它额外列接受并忽略（不透传）。列名缺失必需列或坏结构 → 整份失败。
- `SourceID`/`TargetID` 是业务**需求 ID**（各快照 `ID` 原值，不是 Absolute Number/Object ID）。`Relation` 是导出中的非空关系原文（首尾空白会去；`rawRelation` 另存未去空白的原文）。关系不设封闭枚举，未知关系也权威保留，`relationLabel` 对已知英文词给出中文标签（`derives` 派生分解、`derives_from` 派生自、`refines` 细化说明、`refines_to` 细化为、`allocates` 分配实现、`realizes` 实现验证、`elaborates` 详细阐述、`satisfies` 满足），否则原样显示。
- 方向：`Source→Target` 按导出原样。若导出方向是高→低，链接 `rawDirection:"as-exported"`；若导出方向是低→高，规范化时交换为 `upstream=Target, downstream=Source`，`rawDirection:"reversed"`，并保留 `rawSourceId/rawTargetId` 原值及 `rawRelation`。`relation` 不因方向翻转而改写。接受方不应把 `upstreamId` 误当 `SourceID`；原方向看 `raw*`。
- `Status` 不用于筛行：所有有效行都进入追溯图。`status` 为原值去首尾并小写，空则 `"active"`；`rawStatus` 保留原文（空则 `""`）。`LinkID`→`linkId`（空则 `""`；仅是导出行的代理/标签，**不是**链接身份；不唯一时仅告警仍按边本身评估）。`LinkType`→`linkType`、`SourceModule/TargetModule/LinkModule` 原文保留。`origin` 恒为 `"doors-trace-link"`。`sourceRow` 为链接 CSV 数据行自 2 起的行号。
- **致命（整份失败、不写/不覆盖旧输出）**：文件缺失/不可读、坏 UTF-8、无表头/完全空文件、缺必需列、重复/空表头名、坏引号、非 CRLF、列数不符、某数据行 `SourceID`/`TargetID`/`Relation` 去空白后为空、控制字符、重复需求 ID 等。只有表头+CRLF 而零数据行的链接文件是合法的零边图（全部需求报层间缺口），不是致命错误。

### 4.3 行级诊断（不静默丢弃；build 仍成功并写入模型）

下列问题的行**不进入** `hierarchy.links`，但必在 `hierarchy.issues` 留明确记录且 CLI 打印摘要；`hierarchy.stats.unresolvedLinks = rawLinkRows − links` 计数所有未成为边的数据行（含重复）。

| code | severity | 触发 | 结果 |
|---|---|---|---|
| `UNKNOWN_ENDPOINT` | error | SourceID 或 TargetID 不在 TOP/HLR/base 任一需求中 | 拒绝该行；消息列出未定义端点；不模糊匹配/不修 ID |
| `SELF_LOOP` | error | SourceID == TargetID（且存在） | 拒绝 |
| `SAME_LEVEL_LINK` | error | 两端同层（TOP-TOP/HLR-HLR/LLR-LLR，非自环） | 拒绝 |
| `CROSS_LEVEL_SKIP` | error | TOP↔LLR 跨过一层 | 拒绝；必须经 HLR 分解 |
| `DUPLICATE_LINK` | warning | 规范化后 `(upstreamId, downstreamId, relation)` 与前面已接受边完全相同（含原始方向相反但规范后相同） | 只保留首条；`duplicateOf`=首条 `link-…` id；后续行拒绝 |
| `DUPLICATE_LINK_ID` | warning | 非空 CSV `LinkID` 在更早行已出现 | 仍按该边本身的有效性评估/接纳（若边有效则成为一条独立边） |

`issues[]` 稳定形状：`{id:"HIER-ISSUE-0001", severity:"error"|"warning", code, message, file(链接CSV显示路径), line(CSV行号>=2), sourceId, targetId, relation}`；仅 `DUPLICATE_LINK` 带 `duplicateOf`（已接受链接的 `link-…` id），`DUPLICATE_LINK_ID` 的 `duplicateOf` 是重复的原始 LinkID 串。问题编号按产生顺序递增。错误与警告均不会在未告知情况下消失。

## 5. 输出 Schema（`traceweave/v1` extended）

`trace-model.extended.json` 是一个 JSON 对象：**base 的全部顶层字段与键序/值原样复制**（`schemaVersion:"traceweave/v1"`, `project`, `generatedAt`, `tool`, `sources`, `requirements`[12 LLR], `codeLocations`[15], `issues`[1], `gaps`[2], `orphans`[1], `stats`, `codeContents`, `demo`），末尾新增顶层键 `"hierarchy"`。因此现有 `studio/src/data/model.ts` 的 `isTraceModel` 判定仍通过；LLR 的 `requirements` 在 base 顶层不动，`hierarchy.requirements` 里另有同一批 LLR 视图（字段完全一致）。`base` 文件字节、`generatedAt`、`stats` 未被修改；`verify --base-model` 逐字段验证 base 等价并核对记录的 base SHA-256。不写任何当前时间/随机值，输出确定。JSON 以 UTF-8、2 空格缩进、末尾换行写出。

`hierarchy` 字段（`schemaVersion:"traceweave.hierarchy/v1"`）：

```
hierarchy
├─ schemaVersion : "traceweave.hierarchy/v1"
├─ tool          : {name:"tw_hierarchy", version:"1.0.0"}
├─ sources       : {baseModel:{file,sha256}, top:{file,sha256,rows}, high:{file,sha256,rows}, links:{file,sha256,rows}}
├─ levels        : 固定 3 项，见 §2（id/name/englishName/order/shortName）
├─ requirements  : 24 项，顺序 TOP(4) → HLR(8) → LLR(12)
│    {id, level:"TOP"|"HLR"|"LLR", title, text, source:{kind,module,moduleVersion,absoluteNumber,objectId,status,modified,file,row}}
├─ links         : 25 项（仅被接纳的有效行，按 CSV 行序，id 连续 link-0001…）
│    {id, linkId, upstreamId, downstreamId, upstreamLevel, downstreamLevel,
│     relation, relationLabel, origin:"doors-trace-link", sourceRow,
│     rawDirection:"as-exported"|"reversed", rawSourceId, rawTargetId, rawRelation,
│     status, rawStatus, linkType, sourceModule, targetModule, linkModule}
├─ index         : {byRequirement:{ <reqId>: {level, upstreamIds[], downstreamIds[],
│                    upstreamLinkIds[], downstreamLinkIds[], ancestorIds[], descendantIds[],
│                    codeLocationUids[]} }}   // 键顺序同 requirements
├─ traceGaps     : [{requirementId, level, title, missing:"downstream"|"upstream",
│                    reason:"no-downstream-trace-link"|"no-upstream-trace-link"}]
├─ issues        : 行级诊断数组（demo 为 []），见 §4.3
└─ stats         : 统计对象，见下
```

- `links[]` 中 `linkId/rawStatus/linkType/sourceModule/targetModule/linkModule` 缺失时为 `""`（固定字符串键，不是 undefined/null）；`upstreamId/downstreamId` 永远是规范化后高→低；`relation` 去首尾空白的权威原文；`rawRelation` 未去空白的原文；`status` 小写，`rawStatus` 原文。`sourceRow` 严格递增。
- `index.byRequirement[id].upstreamIds/downstreamIds`：**直接**父/子需求 ID（去重、按出现顺序）；`upstreamLinkIds/downstreamLinkIds`：对应的全部直接边 id（保留同节点对不同 relation 的并行边）。`ancestorIds/descendantIds`：全部**传递**祖先/后代需求 ID（去重，按 `requirements` 顺序）。只有 LLR 的 `codeLocationUids` 非空：base `codeLocations` 中该 `requirementId` 且 `status=="linked"` 的位置 uid（base 顺序）；LLR 无锚点为 `[]`；TOP/HLR 为 `[]`；base orphan `loc-0010` 不在任何索引中。
- `traceGaps`：只表示**层间链接**缺口。对每个需求：非 TOP 且无有效入边 → `missing:"upstream"`；非 LLR 且无有效出边 → `missing:"downstream"`；同一需求两项可同时存在，按 requirements 顺序、上游先于下游排列。TOP 无入边、LLR 无出边是正常端点，不算层间缺口；LLR→代码的缺口是 base `gaps`，两套概念不要混。
- `stats`（精确键集合，整数）：`top, high, low, requirements`（层级计数/总需求数）；`links`（被接纳有效边数）；`topToHigh, highToLow`（有效边按规范化层对计数）；`rawLinkRows`（链接 CSV 数据行总数）；`unresolvedLinks = rawLinkRows − links`；`traceGaps = len(traceGaps)`；`issues = len(issues)`；`reversedLinks`（被接纳边中 `rawDirection=="reversed"` 数）；`multiUpstreamRequirements`（直接父去重后 >1 的需求数）；`multiDownstreamRequirements`（直接子去重后 >1 的需求数）。
- 写盘：先在与目标同目录创建临时文件，写全 + fsync + chmod 0644，再 `os.replace` 原子替换；失败清临时文件、保留旧目标。`--out` 与 `--overlay-out` 各自原子替换（两次替换不是跨文件事务；任一写失败会非零，已写成的文件本身完整）。输入校验/构造/自检全部在写第一份文件之前完成。

## 6. 合成三层演示数据（实测结果）

全部位于 `examples/multi-level-adm/`，不改原 `examples/air-data-monitor/**`。完整说明见该目录 README。数据由 `hierarchy/tools/generate_demo_inputs.py` 可重复生成；正文、标题、状态（TOP/HLR `Status=Synthetic-Demo`）和 `expected-hierarchy.json.disclaimer` 明示合成演示/非认证。LLR 沿用 base 原 12 条（正文已带合成声明）。

**实测规模**（`hierarchy.stats`，并与 `expected-hierarchy.json.counts` 一致）：

```
top=4  high=8  low=12  requirements=24
links=25  topToHigh=10  highToLow=15  rawLinkRows=25  unresolvedLinks=0
reversedLinks=2  traceGaps=1  issues=0
multiUpstreamRequirements=5  multiDownstreamRequirements=10
```

base 保持：`stats.requirements=12, covered=10, gaps=2, coveragePct=83.3, validLocations=14, orphanReferences=1, totalAnnotations=15, issues=1`；`gaps` 仍为 `SSY-LLR-008`、`SSY-LLR-009` 的 `no-code-anchor`；`orphans` 仍为 `SSY-LLR-099`（`loc-0010`→`src/adm_health.c:42 adm_fault_count_clear`）。base 文件 SHA `524f4012…` 不变，extended 去掉 `hierarchy` 后与 base 全等（测试/`verify --base-model` 验证）。

**映射（全部来自 `TRACE_LINKS.doors.csv`，非按 ID 推断）**：

| TOP | HLR（TOP→HLR `derives`） |
|---|---|
| `SSY-TOP-001` 提供可信的大气数据采样与飞行参数计算 | `SSY-HLR-001` 采样有效性与压力输入合理性校验；`SSY-HLR-002` 气压高度与垂直速度解算 |
| `SSY-TOP-002` 提供及时、确定的高度超限告警 | `SSY-HLR-003` 高度超限告警迟滞与等级映射；`SSY-HLR-007` 告警、故障状态与失效安全输出协调 |
| `SSY-TOP-003` 检测并隔离故障，保证失效安全输出 | `SSY-HLR-004` 故障计数累积、阈值锁存与恢复；`SSY-HLR-005` 看门狗服务与配置完整性校验；`SSY-HLR-006` 上电与失效安全输出管理；`SSY-HLR-007` |
| `SSY-TOP-004` 保障配置完整性与运行可维护性 | `SSY-HLR-005`；`SSY-HLR-008` 维护诊断记录与趋势上报（**故意缺口：未分解到任何 LLR**） |

| HLR | LLR（HLR→LLR `refines`） |
|---|---|
| `SSY-HLR-001` | `SSY-LLR-001`, `SSY-LLR-002` |
| `SSY-HLR-002` | `SSY-LLR-003`, `SSY-LLR-004` |
| `SSY-HLR-003` | `SSY-LLR-005`, `SSY-LLR-011` |
| `SSY-HLR-004` | `SSY-LLR-006`, `SSY-LLR-007`, `SSY-LLR-012` |
| `SSY-HLR-005` | `SSY-LLR-008`, `SSY-LLR-009`, `SSY-LLR-012` |
| `SSY-HLR-006` | `SSY-LLR-010` |
| `SSY-HLR-007` | `SSY-LLR-011`, `SSY-LLR-010` |
| `SSY-HLR-008` | （无——合成演示的层间缺口） |

- 每个 LLR 至少一个 HLR 父；每个 TOP/HLR（除 HLR-008 缺口）有子；所有节点从 TOP 可达（HLR-008 可达但其下无 LLR）。
- **多父 HLR**：`SSY-HLR-005`←`SSY-TOP-003, SSY-TOP-004`；`SSY-HLR-007`←`SSY-TOP-002, SSY-TOP-003`。
- **多父 LLR**：`SSY-LLR-010`←`SSY-HLR-006, SSY-HLR-007`；`SSY-LLR-011`←`SSY-HLR-003, SSY-HLR-007`；`SSY-LLR-012`←`SSY-HLR-004, SSY-HLR-005`。
- **多子 HLR**：HLR-001/002/003 各 2、HLR-004/005 各 3、HLR-007 2 个 LLR；TOP 均有 2–4 个 HLR 子。
- **反向导出规范化**：`sourceRow 10` 原始 `SSY-HLR-005 → SSY-TOP-004`（derives）规范化为 `SSY-TOP-004 → SSY-HLR-005`（link-0009）；`sourceRow 23` 原始 `SSY-LLR-012 → SSY-HLR-005`（refines）规范化为 `SSY-HLR-005 → SSY-LLR-012`（link-0022）。两者 `rawDirection:"reversed"`，其余 23 条 `as-exported`。
- 故意诊断：`traceGaps` 仅 `{"requirementId":"SSY-HLR-008","level":"HLR","title":"维护诊断记录与趋势上报","missing":"downstream","reason":"no-downstream-trace-link"}`。演示 links 无非法的行，`hierarchy.issues=[]`；诊断各种错误行见测试夹具（`hierarchy/tests/test_diagnostics_and_failures.py`）。

## 7. `related` 查询契约与示例

输出 JSON `schemaVersion:"traceweave.related/v1"`（stdout 或 `--out` 原子写文件），固定顶层键序：`schemaVersion, status, selected, ancestors, descendants, codeLocations, tracedPaths, tracedPathsTruncated, unresolvedAnnotations, counts, note`。`counts` 是五个数组长度。选择器：`--id <需求ID>`；或 `--file <codeContents键> --symbol <符号>`；或 `--file <codeContents键> --line <正整数>`。互斥校验在 CLI/库内明确报错（`bad-selector`）。

**语义**

- 图来自 `hierarchy.links`（已规范化 DAG，层级只递增故无环；同一节点对的不同 relation 是不同边）。查询绝不按名字/编号猜测。
- `selected`：需求为 `{kind:"requirement", id, level, title}`；代码为 `{kind:"code", id:"<file>#<symbol>" 或 "<file>:<line>", file, symbol(symbol查询时字符串，否则null), line(line查询时整数，否则null)}`。
- 需求查询 `status:"ok"`：
  - `ancestors[]`：全部传递上游需求（直接+间接），按 `(distance 升序, hierarchy.requirements 顺序)`；项 `{id, level, title, distance(边数), pathIds(从该祖先到选中节点的确定性最短路径，含两端), pathCount(该祖先到选中节点的不同有向边路径总数)}`。
  - `descendants[]`：全部传递下游需求，按 `(distance 升序, 需求顺序)`；项 `{id, level, title, distance, pathIds(选中→该后代的最短路径), pathCount(选中→该后代路径总数)}`。
  - `codeLocations[]`：所有可达 LLR（选中为 LLR 时含自身，否则所有可达后代 LLR）在 base `codeLocations` 中 `status=="linked"` 的位置副本（顺序同 base）；每个额外带 `viaRequirementIds` = 选中→该 LLR 的最短见证路径（LLR 自身则 `[id]`）。代码侧 `@satisfies` 只在此体现；LLR 代码缺口（如 008/009）没有条目；base orphan `SSY-LLR-099/loc-0010` 永不出现在需求查询结果中。
  - `tracedPaths[]`：穿过选中节点的全部**极大**链路（入口=无上游边的根需求 到 选中 的所有边路径 × 选中到 出口=无下游边叶需求 的所有边路径）。每条 `{requirementIds:[…], levels:[…], linkIds:[…], leafId, leafLevel, codeLocationUids}`；`linkIds[i]` 连接 `requirementIds[i]→[i+1]`；`codeLocationUids` 当叶为 LLR 时为其 `index.codeLocationUids`（全部已链接位置），叶为 HLR（如 HLR-008 缺口）时 `[]`。排序按 `(requirementIds 元组, linkIds 元组)`。
  - `unresolvedAnnotations` 恒 `[]`。`note` 为中文说明，遇层间缺口或代码缺口会额外注明；`tracedPathsTruncated` 通常 false（上限 `MAX_TRACED_PATHS=2000`，超出时截断并置 true；`ancestors/descendants/codeLocations` 不受该上限影响）。
  - 需求存在但没有父/子/代码缺口仍是 `ok` 并给 `note`；不存在 → 错误 `requirement-not-found`（exit1），不返回空结果冒充成功。
- 代码查询（`--file` 必须是 `model.codeContents` 的键，否则 `file-not-found`）：
  - 标注匹配：`codeLocations` 中 `file==file` 且（`symbol` 查询者 `symbol==symbol` 精确匹配；`line` 查询者 `commentStartLine ≤ line ≤ endLine`，闭区间，含注释块与函数体）。`line` 必须 `1 ≤ line ≤ 文件行数`（否则 `line-out-of-range`），数字非法 `bad-line`。`symbol` 为空 `bad-symbol`；若该文件有匹配位置则正常；若无匹配但该词从未在 `codeContents[file]` 中以整词出现 → `symbol-not-found`；若整词存在于源码但无标注（调用点/未标注函数/测试函数）→ 成功返回 `no-annotation`（不区分定义与调用，见限制）。
  - `codeLocations[]`：所有匹配到的 base 标注位置原样副本（包括 orphan/未解析）；`unresolvedAnnotations[]`：其中未解析者 `{uid, requirementId, status, file, symbol, line(tagLine), reason:"requirement-not-in-hierarchy" 或 "annotation-status-<status>"}`。
  - `status`：`ok` = 至少一条匹配解析到 `hierarchy.requirements` 中且 `status=="linked"` 的 LLR；`unresolved-only` = 有匹配标注但无一解析（如 `adm_fault_count_clear` 只有 orphan `loc-0010→SSY-LLR-099`）；`no-annotation` = 无任何匹配标注（零结果，明确说明不推断关联）。
  - `ancestors[]`（代码的祖先需求）：先列直接标注且解析的 LLR（`distance:0, matched:true, pathIds:[id], pathCount:1`），再列这些 LLR 的全部传递上游（`distance` = 到最近被匹配 LLR 的边数，`matched:false`，`pathIds` 到最近被匹配 LLR 的最短见证路径，`pathCount` = 到任一被匹配 LLR 的路径总数之和）；按 `(distance, 需求顺序)` 排序。`descendants` 恒 `[]`（代码是叶，无需求意义上的下游）。`tracedPaths[]` 为每个匹配 LLR 的所有 根→LLR 边路径；`codeLocationUids` 仅该 LLR 在此代码块被匹配到的已解析位置 uid（非该 LLR 全部位置）；排序同上。
  - `unresolvedAnnotations` 即使 `status:"ok"` 也可非空（一块代码同时有已解析和未解析标签时，附加在结果中）。

**已实测示例**（详见 `expected-hierarchy.json.examples.queries`）：

| 查询 | status | ancestors | descendants | codeLocations(uids) | tracedPaths |
|---|---|---|---:|---|---:|
| `--id SSY-TOP-001` | ok | 0 | 6（HLR-001/002 + LLR-001..004） | `loc-0005,loc-0006,loc-0007,loc-0008,loc-0013,loc-0014` | 4 |
| `--id SSY-HLR-005`（多父 TOP-003/004） | ok | 2 | 3（LLR-008/009/012） | `loc-0012` | 6（两名 TOP × 三名 LLR） |
| `--id SSY-LLR-012`（多父 HLR-004/005；TOP-003 有 2 条路径） | ok | 4（HLR-004,HLR-005,TOP-003,TOP-004） | 0 | `loc-0012` | 3 |
| `--id SSY-HLR-008`（层间缺口） | ok | 1（TOP-004） | 0 | `[]` | 1（TOP-004→HLR-008，叶 HLR，代码 uids `[]`；note 标 trace gap） |
| `--id SSY-LLR-008`（代码缺口） | ok | 3（HLR-005,TOP-003,TOP-004） | 0 | `[]` | 2（代码 uids 均 `[]`；note 标代码未链接） |
| `--file src/adm_alert.c --symbol adm_alert_update` 或 `--line 91` | ok | 6：LLR-005, LLR-011, HLR-003, HLR-007, TOP-002, TOP-003 | 0 | `loc-0003`（→005）, `loc-0004`（→011） | 4；同函数块两条 `@satisfies` 均保留；line 91 与 symbol 结果除 `selected` 外相同 |
| `--file src/adm_alert.c --line 30` | ok | 5：LLR-011, HLR-003, HLR-007, TOP-002, TOP-003 | 0 | `loc-0001`（`adm_alert_level` 块 12–34） | 3 |
| `--file src/adm_health.c --symbol adm_fault_count_clear`（或 `--line 42`） | unresolved-only | 0 | 0 | `loc-0010`（orphan） | 0；unresolvedAnnotations 1 条 reason `requirement-not-in-hierarchy` |
| `--file tests/test_adm.c --symbol test_alert_level`（或该文件 `--line 300`、`src/adm_watchdog.c` 任意有效行） | no-annotation | 0 | 0 | `[]` | 0；note 明示不按名称/邻近推断 |

`tracedPaths` 多路径不合并、不丢边，例如 `SSY-TOP-003` 经 HLR-004 与经 HLR-005 都可到 LLR-012（`link-0005,link-0019` 与 `link-0006,link-0022`），经 HLR-006 与经 HLR-007 都可到 LLR-010（`link-0007,link-0023` 与 `link-0008,link-0025`）。`ancestors.pathIds/pathCount` 的见证最短路径为确定性平局打破（下一跳优先需求顺序靠前者，再优先较小 link id）；`pathCount` 统计所有边级路径（并行不同 relation 会分别计数）。

## 8. `verify` 检查范围

`verify --model <extended> [--base-model <base>] [--json]` 纯自检、不重写文件、不联网：

- 顶层仍 `traceweave/v1` 且必备 base 字段齐全；`hierarchy.schemaVersion/tool/levels` 精确等于固定契约；`sources` 四键与 sha256 格式/行数类型。
- `hierarchy.requirements`：ID 唯一、非空字段、level 合法、必须 TOP→HLR→LLR 分组有序、三层均出现；**LLR 子序列必须与顶层 base `requirements` ID 顺序一致且每条 `title/text/source` 完全相等**；不允许额外字段。
- `hierarchy.links`：id `link-0001…` 连续唯一；端点存在且 `upstreamLevel/downstreamLevel` 与需求层级一致；只允许相邻高→低；`rawDirection/rawSourceId/rawTargetId` 自洽；`origin`、`relation/relationLabel`、`status`、可选字符串键；`sourceRow` 严格递增；规范化三元组无重复。
- `hierarchy.index` / `traceGaps` / `stats` 必须逐项等于由 requirements+links+base codeLocations 的纯函数重算结果；`issues` id 连续唯一、severity/code 合法、line 与已接受 link rows 不冲突（`DUPLICATE_LINK_ID` 必须指向被接受行），`DUPLICATE_LINK.duplicateOf` 指向已接受 link id。
- 带 `--base-model` 时：extended 去掉 `hierarchy` 必须与给定 base 深度全等；并核对 `hierarchy.sources.baseModel.sha256` 等于给定 base 文件原始字节 SHA-256。仅结构自检时无法知道 base 原时间戳等值，因此要证明“除 hierarchy 外没改 R4”请带 `--base-model engine/build/demo/trace-model.json`。
- 自检不是数字签名，不证明输入来自真实 DOORS、不证明批准状态，也不重新解析外部快照（原始输入哈希已在导入时记入 `hierarchy.sources`，可自行复核）。

## 9. 与旗舰界面/其他团队集成

- **主 UI 数据源**：`hierarchy/build/demo/trace-model.extended.json`（完整，177845 bytes）。或沿用现有 base（R4 原文件）+ 单独取 `hierarchy/build/demo/hierarchy-demo.json` 作为 overlay。两者内容一致（overlay 即 extended 的 `hierarchy` 对象）。
- 现有 `studio/src/data/model.ts` 的 `isTraceModel` 只要求 `schemaVersion==="traceweave/v1"` 与 base 必备字段；额外顶层 `hierarchy` 被接受。原 base `requirements`(12 LLR) 与 `stats` 保持原样，前端既有 LLR 视图/统计逻辑无需改；三层视图读 `model.hierarchy.requirements`（24 条，按 `level` 着色/筛选），层间边读 `model.hierarchy.links`，缺口读 `model.hierarchy.traceGaps`，邻接可用 `index.byRequirement`，追溯关联面板直接消费 `tw_hierarchy related` 的 JSON（字段见 §7）。`codeLocations`/`codeContents` 仍是 base 顶层键，`@satisfies` 的映射（含同函数块多标签）在 base 中保持。
- 前端不得把 `hierarchy` 新增字段当作批准/认证；UI 应保留/显示合成演示与非认证声明。`status` 在 demo 中为 `Synthetic-Demo` 或 base 原值，非本工具生成的批准判定。
- `doors-dxl` 的 `doors-trace-links-v1` 导出表头 `LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,LinkType,Status` 可直接被导入器接受（列顺序任意）。他们的真实 DXL 模板未在 DOORS 客户端运行，仅静态/合成验证；`LinkID` 模板代理无原生链接主键语义，`Status` 空默认 `active`。

## 10. 测试

```bash
cd hierarchy && python3 -m unittest discover -s tests -v
# 或仓库根目录：PYTHONPATH=hierarchy python3 -m unittest discover -s hierarchy/tests -v
```

**78 个 stdlib `unittest` 测试全部通过**（约 1.6 s），只使用临时目录，不改 engine/原 examples：

- `test_build.py`：输入/输出保真（base 顶层字节不改、stats 不变、LLR=base 逐字段）、固定层级表、来源元数据、方向规范化/反向、多对多/多父多子、缺口、索引、overlay 等同、确定性、列顺序任意/可选列/额外列忽略。
- `test_diagnostics_and_failures.py`：混合坏行的 6 类诊断 code/severity/行号/首条保留/duplicateOf/不成为边、不同 relation 并行边、跨方向重复、零数据行 links、无 BOM links；坏 BOM/编码/引号/表头/列数/空必需单元/空/重复/跨文件重复 ID/坏 base JSON；CLI 失败非零且旧输出与旧 overlay 字节不动、无残留临时文件。
- `test_verify_and_io.py`：verify 对各类篡改（层级、需求、链接、raw、index、gaps、stats、issues）给出错误；CLI 退出码/JSON；`--base-model` 与 SHA；原子写成功替换、失败保留旧文件并清临时；CLI build 确定性/失败回滚/输出为目录；`export-csv` BOM+CRLF、25 行、反向列、拒绝无效模型。
- `test_related.py`：从 TOP/多父 HLR/多父 LLR/缺口 HLR/代码缺口 LLR 查询的祖先、后代、代码位置、完整多路径、pathCount、确定性；全 24 需求遍历不变量；代码 symbol/line（91/30/边界 12/34/122/11/35）、同块双标签、orphan→unresolved-only、无标注→no-annotation、可见符号错误、坏选择器/越界/行号/缺文件；CLI stdout/--out/错误 JSON/退出码。
- `test_demo_and_docs.py`：expected 清单的哈希/大小/需求/链接/计数/多父反向示例/8 个查询示例逐一与实时重算相等；合成声明覆盖所有 TOP/HLR 正文；冻结 `doors/validate_doors_csv.py` 对 TOP/HLR 判 VALID；links CSV 结构；从演示输入重建字节级等于已提交 extended/overlay。

`hierarchy/tools/generate_demo_inputs.py` 可重生成演示输入（确定性、仅写 `examples/multi-level-adm/requirements/*.doors.csv`）；`expected-hierarchy.json` 是已实测后手写固化的预期清单，若改数据/实现需同步复核其哈希。

## 11. 已知限制与明确不主张

- **合成演示，非真实 DOORS 产物**：快照/链接是合成 CSV，通过格式/语义测试不等于真实 DOORS 能导出或已被批准。没有运行真实 DOORS；doors-dxl 模板亦未在真实客户端运行。不提供符合性/认证/批准判定。
- 只导入/规范化三层节点与相邻层 links；不做自由文本/模糊匹配、不按编号相似推断、不自动修复 ID、不导出/写回 DOORS、不做在线同步、不做 LLR 重新导入或代码标注重算。
- `check` 的语义诊断针对行级；结构致命错误整份拒绝。诊断行只留 `issues` 摘要（原始未接纳行的全部单元格不存）；`unresolvedLinks` 是未接纳**行数**（不是去重边数）。同 `(up,down,relation)` 才视为重复；同对节点不同 relation 是不同权威边；若同一 DOORS 对实际只用一种 relation，请导出前保证权威数据质量。`LinkID` 不保证唯一也不作主键。
- `Relation` 为不透明文本，不做语义校验/推导；已知标签表有限，未知标签原样显示。不把 code 侧 `@satisfies` 与层间链接混合。base LLR 的 source 历史格式不迁就新严格校验器（不改 base）。
- `related` 仅精确 ID/符号/范围匹配，不做模糊搜索、全文搜索、自然语言或按名称推断；同一符号可能多处标注时按位置全部返回；`--symbol` 只判断整词在源码出现，无法区分定义与调用点（未标注调用点符号若存在于被调函数定义文件也可能返回 no-annotation 而非 symbol-not-found）；`--line` 只按 base 标注区段闭区间匹配，不在任何标注块的行是 no-annotation。查询基于已导入模型，不实时读磁盘源码。
- `tracedPaths` 全路径枚举为指数上界，硬上限 2000（超出 `tracedPathsTruncated:true`，其余集合仍完整）；`pathCount` 不做取模/上限。DAG 由相邻层保证无环；若手工破坏模型，verify 会报错。
- 模型路径/来源哈希是构建时传入路径的 POSIX 显示串和原始字节摘要；移动文件不自动更新。`--out` 与 `--overlay-out` 各自原子，不是两文件事务。`verify` 是结构/统计自检而非密码学签名或来源真实性证明。
