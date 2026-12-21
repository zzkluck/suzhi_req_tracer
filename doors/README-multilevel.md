# SSY TraceWeave · DOORS 三层需求快照与追溯链接导出（增补）

> **状态：参考模板，不是已在真实 IBM DOORS 8.3/9.2 上实测的产品连接器。**
> 本文是 `doors/` 的增量说明，配合 [`README.md`](README.md) 与 [`../docs/proposal/01-doors-integration.md`](../docs/proposal/01-doors-integration.md) 使用，不重写原方案。`export_llr_csv.dxl` 未改动；新增的是只读链接导出模板 `export_trace_links_csv.dxl`、链接校验器、三层合成夹具与测试。**DXL 仍未在真实 DOORS 中编译/执行；已实测的是自制 CSV 的格式、校验器和合成夹具经 `hierarchy-engine` 导入器导入。**

## 1. 新增能力与接口结论

| 需求 | 交付方式 |
|---|---|
| TOP / HLR / LLR 三层需求 | 复用原有九列 `doors-csv-v1` 模板 `export_llr_csv.dxl`；它实际不绑定 LLR，改模块路径与输出文件名即可分别导出。**CSV 九列不变，层级是接收端的文件角色/调用参数，不在文件里加 `Level` 列，也不看 `ID` 前缀猜。** |
| DOORS 模块间追溯关系 | 新增独立文件类型 `doors-trace-links-v1`，由 `export_trace_links_csv.dxl` 只读遍历 DOORS 正式模块之间已存在的链接，人工规则映射为平台关系。 |
| 原型联调与拒绝坏输入 | 新增 `validate_trace_links_csv.py`、`fixtures/multilevel/*.doors.csv`、`tests/test_trace_links.py`；同步更新 `README.md` 清单。 |
| 契约来源 | 2026-12-17 与 `hierarchy-engine` 直接确认并由其导入器实现：链接 CSV 建议名 `TRACE_LINKS.doors.csv`、schema `doors-trace-links-v1`、必需列 `SourceID,TargetID,Relation`，接受可选列 `LinkID,SourceModule,TargetModule,LinkModule,LinkType,Status`，列顺序任意。本模板取固定九列子集/顺序，见第 3 节。 |

原提案第 10 节把“链接、父子层次、多源”列为未来增强；本次先落 **TOP/HLR 快照复用 + 邻层链接导出模板**。它不改变 LLR 原契约、不写回 DOORS、不做实时同步。

## 2. 复用九列模板导出 TOP、HLR、LLR

脚本文件名虽含 `llr`，代码读取的是顶部配置的任意正式模块路径、ID 属性和通用文本/状态属性，没有“ID 必须 LLR”分支。九列固定为：

```text
ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified
```

物理格式、字段语义、失败安全、基线行为均见 [`README.md`](README.md)，三层完全一致。一次运行只导一个模块版本；每层独立运行、独立输出、独立清单与哈希，局部失败不要拼成“完整层级”。

### 2.1 推荐的三个独立配置

以下路径/输出均需替换为现场批准值。不要在一份配置里共用 `outputPath`；使用不同运行目录或不同文件名。

**TOP：**

```dxl
string modulePath = "/YourProject/System/TOP"
string outputPath = "C:\\TraceWeave\\outbox\\run-top\\TOP.doors.csv"
string idAttr = "ID"
string titleAttr = "Object Heading"
string textAttr = "Object Text"
string statusAttr = "Status"
```

**HLR：**

```dxl
string modulePath = "/YourProject/HLR"
string outputPath = "C:\\TraceWeave\\outbox\\run-hlr\\HLR.doors.csv"
string idAttr = "ID"
string titleAttr = "Object Heading"
string textAttr = "Object Text"
string statusAttr = "Status"
```

**LLR：** 原默认用法不变，建议正式命名 `LLR.doors.csv`（示例占位路径）：

```dxl
string modulePath = "/YourProject/LLR"
string outputPath = "C:\\TraceWeave\\outbox\\run-llr\\LLR.doors.csv"
```

注意：

- `idAttr` 必须分别等于该层实际存放业务编号（`SSY-TOP-…`、`SSY-HLR-…`、`SSY-LLR-…`）的自定义 DOORS 属性名；默认 `ID` 只是占位配置，不是现场事实。不同层属性名不同就分别改。`titleAttr`/`textAttr`/`statusAttr` 同理。
- **层级不能由 CSV 行推断。** 应由导入任务显式指定角色：哪个文件是 TOP、哪个是 HLR、哪个是 LLR（及哪个是批准基线）。`hierarchy-engine` 当前接收 `--top`、`--high` 与含 LLR 的基础模型；不要把 `SSY-TOP-` 字符串匹配当作权威分类，也不要把 HLR/TOP 选举成 LLR 的替代。
- 证据快照遵循原提案：基线模式 `useBaseline=true` + 显式坐标，`Module Version` 来自 DOORS；`useBaseline=false` 的 `CURRENT` 仅研发工作快照，不是批准基线。生产包装器清单应加 `role: TOP|HLR|LLR`、模块/基线、精确工具版本与 digest；九列本身不承载该元数据。
- 模板未改，版本仍 `doors-csv-v1 / 1.0.0`。当前源文件 SHA-256：`4b5832156568b797768775bda45c66df2db10225fedf6d3c2f710e65486c5544`（若现场为兼容旧版修改过模板，应另记版本/哈希，不能沿用本值）。

### 2.2 合成多层样例

[`fixtures/multilevel/`](fixtures/multilevel/) 提供：

| 文件 | 内容 | 角色/说明 |
|---|---|---|
| `TOP.doors.csv` | 2 条合成顶层需求（`SSY-TOP-001/002`） | 九列 `doors-csv-v1`，BOM+CRLF；600 bytes |
| `HLR.doors.csv` | 2 条合成高级需求（`SSY-HLR-001/002`） | 同上；610 bytes |
| `LLR.doors.csv` | 3 条合成低级需求（`SSY-LLR-001/002/010`） | 与 `fixtures/sample.doors.csv` 字节相同，只是文件名角色明确；874 bytes |
| `TRACE_LINKS.doors.csv` | 7 条合成链接：TOP→HLR `derives` 3 条、HLR→LLR `refines` 4 条 | `doors-trace-links-v1`，BOM+CRLF；1361 bytes |

全部是**合成演示数据，不是客户 DOORS、不是实测 DXL 产物**；标题/正文明确标注“合成演示数据，非真实项目需求”。三层快照与链接受原九列校验器和链接校验器检查；后者不证明真实许可/读取/链接结果。

## 3. `doors-trace-links-v1` 文件契约

### 3.1 物理格式与固定表头

- UTF-8 严格编码、首三字节 `EF BB BF`、CRLF、最后一行也 CRLF、NUL 禁止。本模板输出带 BOM；`hierarchy-engine` 导入器为兼容允许 BOM 可选，**本仓库的产物合同/校验器要求带 BOM**。
- 第一行**无引号**、固定九列且顺序固定：

  ```text
  LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,LinkType,Status
  ```

- 每条数据记录九字段全部加 `"`；字段内 `"` 写成 `""`；逗号、换行等留在引号内。物理规则同 `doors-csv-v1`，但这是独立 schema、独立文件名，不要把它当九列需求快照交给需求解析器。
- `hierarchy-engine` 的列顺序任意、未知额外列接受并忽略；我们的校验器更严格（固定 BOM/表头/九列）用于验证**本模板输出**。当前模板输出 `hierarchy-engine` 接受的全九列（含可选 `LinkType`），无需它做未知列处理。

### 3.2 列语义

| 列 | 模板取值 | 必须明确的边界 |
|---|---|---|
| `LinkID` | `link-1`、`link-2`…，按规则和 DOORS 遍历顺序生成的行序号代理 | **不是 DOORS 原生链接主键。** 当前 DXL 手册提供链接遍历、源/目标与链接模块信息，但未给可用的稳定全局 link ID；不要拿它做跨导出永久身份或内容幂等键。`hierarchy-engine` 会保留它为 `linkId` 并另生成内部 `link-0001` 等索引；去重看规范化端点+关系，不看此列 |
| `SourceID` | 源对象上 `ruleSourceIdAttr[i]` 的业务编号原值 | 必须是顶层/高级/低级层已发布快照里的 `ID` 原值，不是 `Absolute Number`、`Object ID` 或源对象数据库句柄。首尾空白/控制字符不自动清洗；数据异常时先治理或由下游拒绝 |
| `TargetID` | `object(targetAbsNo(l), targetModule)` 上 `ruleTargetIdAttr[i]` 的业务编号原值 | 目标模块必须只读加载；目标对象必须存在且该属性非空。与 `SourceID` 同属全平台需求 ID 命名空间 |
| `Relation` | 人工配置的 `ruleRelation[i]` | **不是从真实 DOORS 原生 enums 读取的值**。它是受控语义映射，表示源→目标方向实际关系。推荐标准存储方向：TOP→HLR 用 `derives`；HLR→LLR 用 `refines`。非空、无首尾空白/控制字符；其它关系名保留原样，平台显示标签由导入器映射 |
| `SourceModule` | 该规则配置的源正式模块绝对路径；只有与实际解析路径一致的链接才导出 | 不是文件系统路径。模板严格字符串相等比较 `fullName(...)` 与配置；路径大小写/别名差异可能得到 0 行，验收必须核对 |
| `TargetModule` | 目标正式模块绝对路径 | 同上；每规则指定一个目标模块 |
| `LinkModule` | `fullName(module(l))` 的已匹配实际链接模块绝对路径 | DXL 链接模块存储 linkset 定义而非链接本体；DOORS 把链接存在源模块对象中。实际路径与规则配置相等才导出 |
| `LinkType` | 人工配置的 `ruleLinkType[i]`，如 `TOP derives HLR` | **不是读取出来的原生链接类型枚举**；是给导入器保存/分类的受控标签。可配置成实际 DOORS 链接模块/类型的人类可读名，但不要伪称自动发现 |
| `Status` | 默认空串；若 `linkStatusAttr` 配成真实链接自定义属性名，则读 `l.(linkStatusAttr)` 原值 | 默认空不等于“批准”。当前 `hierarchy-engine` 把空/缺省规范化为 `active` 且无 `rawStatus`；若证据不能接受这种默认，应配置真实链接状态属性，或让下游显式区分未提供状态。不要把它当需求批准状态，除非项目明文定义同一语义 |

### 3.3 方向、层级与异常行

- CSV 按 DOORS 存储的原始方向 **Source→Target** 导出。`hierarchy-engine` 根据已导入的 TOP/HLR/LLR 角色规范化上下游：相邻层且源是高层时 `rawDirection=as-exported`；若存储方向是低→高则保留原始字段并标 `reversed`，内部 upstream/downstream 翻转，`relation` 原样保留。因此 `Relation` 必须按原始存储方向配置，不能看到规范化后方向再误配。
- 规则示例仅配置相邻层 TOP→HLR、HLR→LLR；若配置 TOP→LLR 或同层关系，模板会忠实导出（若 DOORS 有此链接），由导入器语义诊断 `CROSS_LEVEL_SKIP`/`SAME_LEVEL_LINK`/`SELF_LOOP` 拒绝成为有效边。不要靠导出器改写层级。
- 模板会输出重复边（同 Source/Target/Relation 的不同真实链接，LinkID 不同），导入器保留首条并发出 `DUPLICATE_LINK` warning；校验器对应发 `W_DUPLICATE_EDGE`。不会静默去重。不同 Relation 算不同边。
- 若真实链接的源或目标没有业务 ID，该行不会写入（否则空必填字段会让导入器整文件失败），模板 stdout 报 `skippedMissingEndpointId`；目标模块/对象无法解析的已匹配规则链接报 `skippedUnresolvedTarget`。**二者不是成功噪声，是对账缺口**：包装器/审查者必须调查并把非零计数带入清单/告警，不能将 `export OK rows=N` 当作全部真实链接已覆盖。
- 当前配置三对无任何链接时，模板发布**仅表头**的合法零行文件（stdout `rows=0`）；[`validate_trace_links_csv.py`](validate_trace_links_csv.py) 视为有效，2026-12-17 本地冒烟确认 `hierarchy-engine` 接受零链接并报告大量缺口而非崩坏。零行既可能是真实空关系，也可能是模块路径/规则配错，必须与 DOORS UI/独立链接数对账。
- `LinkID` 序号取决于规则顺序、模块遍历顺序和哪些行被跳过；增删规则或链接后旧 `link-N` 不保证对应同一条原生链接。它是文件内引用/人工排查标识，不是稳定证据身份。

## 4. 配置、只读安全与运行

### 4.1 规则表

编辑 [`export_trace_links_csv.dxl`](export_trace_links_csv.dxl) 顶部 `SITE CONFIGURATION`：

```dxl
string outputPath = "C:\\TraceWeave\\outbox\\run-links\\TRACE_LINKS.doors.csv"

// 以下均为占位符：改成现场模块/链接模块的精确 DOORS 绝对路径。
string ruleSourceModule[] = {"/YourProject/TOP", "/YourProject/HLR"}
string ruleTargetModule[] = {"/YourProject/HLR", "/YourProject/LLR"}
string ruleLinkModule[] = {
    "/YourProject/LinkModules/TOP_derives_HLR",
    "/YourProject/LinkModules/HLR_refines_LLR"
}
string ruleSourceIdAttr[] = {"ID", "ID"}
string ruleTargetIdAttr[] = {"ID", "ID"}
string ruleRelation[] = {"derives", "refines"}
string ruleLinkType[] = {"TOP derives HLR", "HLR refines LLR"}

// "" = 输出空 Status；仅当链接模块确有自定义状态属性时填其真实名字。
string linkStatusAttr = ""
```

所有 `rule*` 数组必须等长，下标 i 描述同一条规则。空路径/ID 属性/Relation/LinkType 会失败；同一 `(源模块, 目标模块, 链接模块)` 重复规则也会失败。一个链接模块用于多对模块时可写多条规则（目标不同）；同一对模块经多个不同链接模块映射不同语义时各写一条并用不同 `ruleLinkModule`。路径是 DOORS 内项目/文件夹路径，不是 Windows 路径；不是按链接模块短名模糊匹配。

### 4.2 它怎样只读取

1. 每规则用 `read(sourcePath, false)`、`read(targetPath, false)` 只读打开正式模块且不显示窗口。
2. 对源模块每个对象遍历 `for l in sourceObject->"*"` 出向链接；`module(l)` 取链接模块，`target(l)` 取目标模块引用，`targetAbsNo(l)` 取目标绝对号，再 `object(targetNo, targetModule)` 查只读目标对象，读两端配置的业务 ID 属性。
3. 匹配规则后写内存 CSV 行到同目录 `.partial`：先 `write binary` 写 UTF-8 BOM，再 `append(..., CP_UTF8)`；完整结束 `close` 后 `renameFile` 成最终 `TRACE_LINKS.doors.csv`。失败保留 `.partial`、不发布最终文件；旧最终存在时 rename 应失败，必须用新运行目录。
4. 无 `edit/share`、无属性/链接赋值、无创建/删除链接、无基线创建/修改、无数据库直接访问、无网络调用、无 `ack/errorBox/confirm` 弹窗。但 `read` 会消耗 DOORS 客户端会话/许可并正常受锁/权限约束，不等于对服务端零负载。

### 4.3 权限与部署

- 账户至少需读取规则中的源/目标正式模块、链接模块元数据、目标业务 ID 属性和可选链接状态属性；并获准运行该审核 DXL。若账户只能看源模块而看不到目标模块，`read(target...)` 会失败——模板不会降级输出不完整目标 ID。具体 DOORS 权控（对象/链接属性可读性）需现场验证。
- 沿用原桥的运行形态：专用 Windows DOORS 客户端站、低权限审核账户、脚本目录管理员只写/固定哈希、独立进程与输出目录、外层硬超时只终止自有 PID、凭据不进脚本/计划任务明文。IBM 当前官方 `-batch` 及 BOM 社区配方仍未在 8.3/9.2 实机验证；旧版内建 DXL security 不作为已有前提。
- 模板不负责清单/哈希/签名。生产包装器应对链接 CSV 同样计算精确字节 SHA-256、bytes、rows、规则数、跳过计数、捕获时间、源模块版本、模板版本/哈希，并纳入与需求快照相同的单向投递/不可变存储/WORM/校验门。链接表与需求快照应来自同一批准基线计划；现有模板只读**当前工作版**，该限制见第 6 节。

## 5. 本地校验、测试与集成冒烟

```bash
python3 doors/validate_doors_csv.py doors/fixtures/multilevel/TOP.doors.csv
python3 doors/validate_doors_csv.py doors/fixtures/multilevel/HLR.doors.csv
python3 doors/validate_doors_csv.py doors/fixtures/multilevel/LLR.doors.csv
python3 doors/validate_trace_links_csv.py doors/fixtures/multilevel/TRACE_LINKS.doors.csv
python3 -m unittest discover -s doors/tests -v
```

**2026-12-17 本地实际结果：**

- 顶层/高级/低级快照校验均 VALID：2 行 / 2 行 / 3 行；SHA-256 分别为 `dda5bfac37e18d5f6cdded1774c4b97fc51367ab59d01f2edd5923f383c4ef42`、`6de549418b506531cf03cd09c7aa00a615135c76ec4cb5b27b9233a9eed7bd5f`、`c2159f65ea16e3a4e13b029e259be7ddf3817da59b1caf29baf5e2c28f530106`。
- 链接夹具 VALID：`rows=7 bytes=1361 sha256=6feda93997bfc3e7aabbdae8fa15d3a9ed7e81fd4d80e3818fd40a5715c53e0d`，无错误/警告。
- 全部 **44 项**本地测试通过：原 25 项不回归 + 新 19 项（含 BOM/UTF-8/CRLF/固定表头/RFC4180 引号逗号/必填字段/重复 LinkID/重复边警告/自环警告/空可选列警告/空链接/三层端点与邻层方向一致性/新模板静态断言）。测试导入校验器时只读取文件、不使用真实 DOORS。
- **真实导入器冒烟（不是我们的测试替身）**：

  ```bash
  PYTHONPATH=hierarchy python3 -m tw_hierarchy build \
    --top doors/fixtures/multilevel/TOP.doors.csv \
    --high doors/fixtures/multilevel/HLR.doors.csv \
    --base-model engine/build/demo/trace-model.json \
    --links doors/fixtures/multilevel/TRACE_LINKS.doors.csv \
    --out /tmp/doors-dxl-hierarchy-check.json
  PYTHONPATH=hierarchy python3 -m tw_hierarchy verify \
    --model /tmp/doors-dxl-hierarchy-check.json
  ```

  实际返回 build exit 0、verify exit 0 / `VALID`；导入 `top=2 high=2 low=12 total=16`，`valid=7 topToHigh=3 highToLow=4 rawRows=7 unresolved=0 reversed=0 diagnostics=0`。输出链接保留了我们的 `linkId: link-1…`、Relation、LinkType、Status 与模块路径。该次冒烟用现有屏显基础模型里的 12 条 LLR，而合成链接受限样本只覆盖其中 3 条，所以工具正确报告 9 个上游缺口（traceGaps；诊断 error/warning=0）——缺口是样例刻意不全，不是导入失败。另单独确认仅表头的零链接夹具被导入器接受（links=0、无诊断错误、显示缺口）。

校验器的边界：它只按 `doors-trace-links-v1` 严检本文产物，额外严格于导入器（强制 BOM/固定九列）；不解引用 DOORS、不验证链接是真实存在、不验证 Relation/LinkType 是否符合真实 DOORS 语义、不读取层级快照判断 `SAME_LEVEL_LINK` 等。未知端点/同层/跨层在导入器做语义诊断；本校验器只对自环、重复边、空可选列发警告。真实导出还可能因 `Status` 空被导入器默认 `active`，本地警告不是误报。

## 6. 未实机边界与真实 8.3/9.2 验收清单

**最大不确定性：模板未在真实 DOORS 中执行，一行也不能冒充已验证。** API 依据是 IBM 官方 *DXL Reference Manual 9.7.2* 的 Links 章（outgoing links 遍历、`module(link)`、`target(link)`、`targetAbsNo`、`sourceAbsNo`、`source`/`target`）与对象/属性/Stream 章（`object(absno[,Module])`、`fullName`、`read`、二进制/UTF-8 写流等）。8.3/9.2 是否支持全部重载、链接模块句柄的 `fullName` 返回什么、链接属性动态访问是否可读，均需实测；不得把旧版未通过归咎为“配置没配好”。

真实目标版本（8.3 与 9.2 各按精确补丁）至少做以下链接专项验收，并继承原方案 V01–V20 的快照/权限/编码/BOM/超时验收：

| ID | 专项验收 | 操作与通过标准 |
|---|---|---|
| TL01 | 解析/函数可用性 | 交互加载 `export_trace_links_csv.dxl`，改为测试库 1–2 条规则；检查 `sizeof` 并行数组、嵌套循环、`module(l)`、`target(l)`、`targetAbsNo(l)`、`object(absno, targetModule)`、`fullName(moduleHandle)`、动态 `sourceObject.(idAttr)`/`targetObject.(idAttr)`/`l.(linkStatusAttr)` 在确切 8.3/9.2 构建有正确结果；报未知函数就记录旧版缺口并改模板，不宣称兼容 |
| TL02 | 只读、权限、锁、许可 | 专用只读账户可读源/目标/链接模块元数据及两端 ID 属性；导出前后链接/需求/历史/Modified 不变；交互用户正常编辑不受非预期排他锁/弹窗影响；批处理许可与超时只杀自有进程（同原 V02/V04/V07/V08） |
| TL03 | 路径匹配与零结果 | 在测试库实际创建 TOP→HLR、HLR→LLR 链接，逐条核对 `fullName(module(l))`、`fullName(target(l))` 与配置路径（含中文/空格/嵌套文件夹/多个链接模块）。若实际返回值不是预期绝对路径则修正规则；`rows=0` 必须与 UI 链接数对账，不能误报“没有追溯关系” |
| TL04 | 端点业务 ID | 源/目标自定义属性名与目标层实际一致；核对导出 `SourceID/TargetID` 是业务 ID 而非 Absolute Number/Object ID；测试含无 ID 的标题/目标对象、首尾空格、重复业务 ID、目标 Object 已删除/软删除：跳行计数必须与异常清单一致，不产空端点行 |
| TL05 | 原始方向与语义映射 | 在每个链接模块中实际建立两方向样本；确认导出方向确实等于 DOORS 存储的源→目标。核对 TOP→HLR `derives`、HLR→LLR `refines` 配置；若采用反向存储链接，配置逆向 Relation 并在导入器确认 `rawDirection=reversed`、Relation 保留且中文标签/上下游正确。不要依据期望层级重写原始方向 |
| TL06 | 多链接模块/同对多关系 | 同对源/目标经两个不同 DOORS 链接模块（不同语义）时分别规则映射应各自导出；同模块重复规则应失败；未配置的链接模块、未配置源模块的链接不得输出。核对 LinkModule 实际路径 |
| TL07 | 重复边与 LinkID | DOORS 若允许同两端同链接模块重复记录，确认每行导出、每行 LinkID 当前次运行唯一；导入器产生 `DUPLICATE_LINK` warning 仍保留首条；确认团队不把 `link-1` 当跨导出持久身份。同一状态重复导出核对序号/字节可重现 |
| TL08 | 可选链接状态属性 | 默认 `linkStatusAttr=""` 输出空串；核对导入器是否默认为 `active` 并显示 rawStatus 缺失，不误标已批准。若配置真实链接属性，核对源/目标各链接模块属性定义存在、枚举/空值原值保真；缺失属性应明确失败而非填空。状态是否就是链接状态由流程确认 |
| TL09 | 外链/孤立引用/跨层/零链接 | 测试 external links、URL links、链接到基线或已删除目标（若 DOORS 允许）、自环/同层/TOP→LLR 直接链接、无任何链接的模块；模板只导可解析的本库链接并计数异常，导入器对语义非法边给出对应 issue，零链接仅表头可被接受但不等于无缺口 |
| TL10 | 规模、排序、重导 | 用最大真实层级关系模块测 `rules×objects×outgoing links` 时间/内存/客户端许可/超时；模块多次打开是否稳定；同一环境同状态重复运行比较 sha256；遍历顺序变则 LinkID 会变，导入器对齐依赖端点/Relation 而非 LinkID。输出不得因超大图丢行，需要窗口/容量方案 |
| TL11 | 基线/证据时效边界 | 确认 v1 仅读当前工作版；若发布证据必须来自批准基线，不得仅用本模板当前版输出签批。升级到基线链接导出或证明可复现的同一状态取证前，界面明确标工作快照/来源时间/缺口 |
| TL12 | 与导入器/包装器完整链路 | 用真实导出（不是只合成夹具）过 `validate_trace_links_csv.py`→清单 SHA-256/行数/跳过计数→`hierarchy-engine` build/verify→UI 展示；注入坏 BOM/引号/重复 LinkID/空必需字段应整文件拒绝不覆盖旧输出。确认 `Relation`/`LinkType` 标签在 UI 的含义准确 |

## 7. 明确的非能力/后续工作

- **未读入向/未打开源模块的链接**：DOORS 链接存于源模块；本模板从配置源模块出向遍历。若某条 HLR→LLR 链接源在未配置模块/未打开模块，不会出现；不是全库链接发现器。要反向索引可另行从各层源模块导出后由平台反转，不应在 DOORS 直查数据库。
- **仅当前工作版本**：不支持 `Baseline` 坐标、Baseline Set、baseline-to-baseline 链接、历史版本关系或已删除链接的历史回放。正式基线的链接导出是下一步实机工作；当前模板不能独自作为 DOORS 批准基线之间关系的不可变证据。
- **不导出 external/URL/OLE 类特殊链接、链接描述/创建者/修改时间、原生 link ID**；`Status` 仅是可选设计，未自动读取 `Created By` 等。`LinkType` 与 `Relation` 是配置语义，不是 IBM 原生枚举抓取。
- **无写入/无同步**：不改链接、不创建 missing link、不修 ID、不删重复；只产生可由平台校验的数据文件。真实 DXL 语法/API/编码仍待实机验收；本地 44 tests 全是 CSV/静态测试，第三方 `hierarchy-engine` 冒烟是导入兼容证据而不是 DOORS 证据。
- **生产包装器/清单** 仍是原方案待实现组件；本次只新增参考 DXL、校验器、合成样例和说明，不触碰 `engine/**` 或其他团队目录。

## 8. 相关证据

- IBM 官方 *DXL Reference Manual*（本次核对所用 9.7.2 PDF；链接与对象 API，非 8.3/9.2 实测许可）：<https://www.ibm.com/docs/en/SSYQBZ_9.7.2/com.ibm.doors.requirements.doc/topics/dxl_reference_manual.pdf>
- 原提案的架构、版本陷阱、DXL 真实验收与风险：[`../docs/proposal/01-doors-integration.md`](../docs/proposal/01-doors-integration.md)
- `hierarchy-engine` 2026-12-17 给的接受列/方向/空状态/诊断策略与本地实际 build/verify 结果（内部工程记录，不是公开标准）；接口实现位于其 `hierarchy/tw_hierarchy/csvio.py`、`model.py`，本任务未修改。
- 本地可复现证据为上述校验器输出与 `python3 -m unittest discover -s doors/tests -v`；除合成夹具导入冒烟外，**没有真实 DOORS 导出文件、截图或实机日志**。
