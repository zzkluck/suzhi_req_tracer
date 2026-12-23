# 四份 CSV 填表指南

> ## r8 默认是内置只读自管理项目：本指南只用于「手动导入」
>
> r8 试用包启动后默认已有随包内置的只读自管理项目 `prj_builtin_self`（自管理需求基线 TOP 9 / HLR 31 / LLR 169 / links 200 与自报 CI 验证结果），**不需要你填表导入**；默认自检也不上传任何需求 CSV。需要写入时请先在项目中心把内置项目**复制为可写项目**（或新建项目）。本指南适用于你之后在**副本/新项目**里手动整理并导入真实需求，或手动试 `samples\adm\` 的非默认 legacy 样例；默认自管理基线、只读/复制、`@satisfies`/`@verifies` 与自报信任边界见包根 **`SELF-MANAGEMENT.md`**。
>
> 下文“本版起”的简化临时模式规则仍适用于手动导入：四份可选、至少一份、TOP/HLR/LLR 支持两列 `ID,Content`；仅当手动导入时，旧样例的四份全传计数 `4/8/12/25` 等才适用。不要把“结构校验通过”说成需求获批或验证通过。

> # 当前简化临时模式
>
> **本版起，Windows 试用包的需求导入以“简化临时模式”为准；以前“四份必填、必须写九列 DOORS 快照、必须有真实 DOORS 导出”的说法已过时。**
>
> 1. **TOP / HLR / LLR / links 四份全部可选，至少提供一份即可。** 可以是任意非空子集（例如只交 LLR，或只交 TOP+HLR，或交需求再附带 links）。未提供的角色按 **0 条**处理，平台只生成内部空占位，不伪造需求或关系边。
> 2. **TOP / HLR / LLR 支持简化两列 `ID,Content`。** UTF-8，**BOM 可选**，**LF 或 CRLF 均可**；首行是表头，列名不区分大小写，多余列忽略。`ID`、`Content` 每行都必须非空；同一文件 ID 不重复，且 TOP/HLR/LLR 三层之间全局不重复。`Content` 含英文逗号、换行或英文双引号时按 RFC 4180 用英文双引号包住，内部双引号写成两个 `""`。**不需要真实 DOORS 导出。**
> 3. **links 没有两列简化格式。** 不提供 links 就等于**不生成任何关系边**，平台不会替你猜测；若提供 links，仍必须沿用旧格式，至少含 `SourceID,TargetID,Relation` 三列（BOM 可选、CRLF 仍强制）。`ID,Content` 放在 links 里会被拒绝。
> 4. **旧格式继续兼容。** 旧九列 `doors-csv-v1` 的 TOP/HLR（严格）、旧九列 LLR（宽松）以及旧 `doors-trace-links-v1` links 仍可上传，也可与简化文件按角色混用。旧格式的逐列细节、ID/关系规则和旧排错表保留在**附录 A：旧完整格式兼容参考**。
> 5. **任意非空角色子集都可生成证据。** 只导入部分需求或完全没有 LLR 时，覆盖率、已覆盖/声明缺口和孤立引用**只反映已导入的 LLR 集合与源码标注的对照**，不代表整个项目的真实缺失；未导入需求对应的代码标注可能表现为孤立引用/未知引用。没有 LLR 时，引擎的 LLR 基座为 **0 条**，已导入的 TOP/HLR 仍会进入层级模型并可展示。
> 6. **校验通过只表示结构上可导入**，不代表需求获批、内容正确、覆盖率达标或关系语义全部正确。真实项目请先人工整理少量非敏感样张；样例是合成演示数据，不构成适航/认证证据。

本指南依据 `platform/traceweave_platform/ingestion/simplified.py`、`requirements.py`、`service.py` 的当前实现，以及 `hierarchy/tw_hierarchy`、`engine/traceweave_engine` 的读取与校验规则编写。**正文第 1–10 节讲当前简化临时模式；附录 A 是被保留的旧完整格式详细参考。**

---

## 1. 简化模式一页看懂

| 角色（后台 key） | 界面槽位 | 可否用简化 `ID,Content`？ | 可否用旧格式？ | 省略该角色时 |
| --- | --- | --- | --- | --- |
| `top` | 顶层需求 TOP | 可以 | 可以：严格九列 `doors-csv-v1` | 计 0 条 TOP，不产生任何 TOP 节点 |
| `high` | 高级需求 HLR | 可以 | 可以：严格九列 `doors-csv-v1` | 计 0 条 HLR，不产生任何 HLR 节点 |
| `low` | 低级需求 LLR | 可以 | 可以：九列旧版展示值宽松快照 | 计 0 条 LLR；引擎 LLR 基座为空，不编造 LLR |
| `links` | 追溯链接 LINKS | **不可以**（没有两列 links） | 可以：`doors-trace-links-v1`，至少 `SourceID,TargetID,Relation` | 计 0 条边，**不生成关系边**，不按 ID/标题猜边 |

- **至少提供一份**：`files` 里只放 `top`、`high`、`low`、`links` 中的任意一个或多个；一份都不放会在提交请求时被拒（HTTP 400，不是 422）。未知角色名也会被拒。
- **角色由槽位 / 后台 key 决定**，不由文件名或 ID 前缀决定。文件名只是元数据；放进 `top` 槽位的就是 TOP，放进 `low` 槽位的就是 LLR。
- 同一快照里可以**按角色混用**：例如 TOP 用简化两列、HLR/LLR 用旧九列、links 用旧三列，都合法；每个 TOP/HLR/LLR 文件独立判定是简化还是旧九列。
- 一个只含表头、没有数据行的简化文件也按 0 条处理；没有需求 ID 时 `idPatternSource="empty"`、`warnings=["no-requirement-ids"]`，这不是 422。

---

## 2. 最小示例（仅作为格式示范）

以下三段是**写在本指南里的格式示例**，不是随包新增的 CSV 文件，也不是真实需求；随包 `samples\adm\requirements\` 仍是旧的完整合成样例（见第 10 节）。示例码块展示为普通文本；简化文件保存为 UTF-8，BOM 可有可无，行尾 LF 或 CRLF 都可。

### 2.1 仅 LLR（只提供 `low` 一份）

`LLR` 槽位选择或提交：

```csv
ID,Content
REQ-LLR-001,"上电后，采样时间戳年龄不超过 100 ms 时判为新鲜。"
REQ-LLR-002,"原始码值位于闭区间 [400, 3800] counts 时判为有效。"
REQ-LLR-003,"故障计数达到阈值 3 时锁存；恢复后状态记为 ""recovered""。"
```

- 这是合法简化表：LF、无 BOM；`[400, 3800]` 中的英文逗号在双引号内；`""recovered""` 在单元格里还原为 `"recovered"`。
- 预期校验结果：`counts={top:0, high:0, low:3, links:0}`、`warnings=[]`、`idPattern=REQ-LLR-\d+`、`idPatternSource="derived"`。TOP、HLR、links 都被省略，按 0 条处理；没有 links 所以没有边。
- 可用于生成证据：LLR 基座 3 条、TOP/HLR 为 0；源码中指向其他未导入需求的标注不能当作这些需求真实缺失。

### 2.2 仅 TOP + HLR（只提供 `top` 和 `high` 两份）

`TOP` 槽位：

```csv
id,content
REQ-TOP-001,"系统应持续采样大气数据，并输出可信的压力高度与垂直速度。"
REQ-TOP-002,"系统应在压力高度越限时给出确定、无抖动的告警等级。"
```

`HLR` 槽位：

```csv
ID,Content,备注
REQ-HLR-001,"对采样新鲜度与原始码值范围执行前置有效性校验。",多余列会被忽略
REQ-HLR-002,"按压力高度区间映射告警等级，并保持迟滞。",多余列会被忽略
```

- 本例展示小写 `id,content` 与多余列 `备注`；列名首尾空格、`Content` 在 `ID` 前面、带引号表头也都按不区分大小写识别。`备注` 整列忽略，不影响校验；该列值里的中文没有 CSV 特殊字符，无需引号。
- 预期：`counts={top:2, high:2, low:0, links:0}`，`idPattern` 来自 TOP/HLR（本例为 `(?:REQ-TOP-\d+|REQ-HLR-\d+)`），并带成功告警 `id-pattern-alternation`——不是 422。
- LLR、links 均省略。仍可生成证据：引擎 LLR 基座 0 条，层级模型的 `levels.top=2、levels.high=2、levels.low=0`，两级节点可展示；没有 LLR 和 links 时不要期待 LLR 代码覆盖率或完整层间链路。

### 2.3 含 links（简化 TOP + HLR + LLR，另提供旧格式 links）

三份简化需求文件示例分别如下（放入 `TOP`、`HLR`、`LLR` 槽位，UTF-8、LF/CRLF 均可、BOM 可选）：

```csv
ID,Content
REQ-TOP-001,"系统应输出可信的大气数据并管理故障状态。"
```

```csv
ID,Content
REQ-HLR-001,"采样前置有效性校验。"
REQ-HLR-002,"故障计数与恢复管理。"
```

```csv
ID,Content
REQ-LLR-001,"样本年龄超过 100 ms 时判为陈旧。"
REQ-LLR-002,"恢复计数连续达到 5 个有效周期后清除故障锁存。"
```

`LINKS` 槽位（**links 仍是旧格式：必须 `SourceID,TargetID,Relation` 三列；BOM 可选；记录与文件末尾必须 CRLF**）：

```csv
SourceID,TargetID,Relation
REQ-TOP-001,REQ-HLR-001,derives
REQ-TOP-001,REQ-HLR-002,derives
REQ-HLR-001,REQ-LLR-001,refines
REQ-HLR-002,REQ-LLR-002,refines
```

- 预期：`counts={top:1, high:2, low:2, links:4}`，`idPattern=REQ-LLR-\d+`、`warnings=[]`。四条边都是相邻层（TOP→HLR、HLR→LLR），端点都在已导入需求中，规范化后应为 4 条有效边、层间 `issues=0`。
- **注意**：上面 links 代码块在文档中显示为 LF，仅作内容示意。实际落盘时 links 必须保存为 CRLF（每条记录以 CRLF 结束），否则会报 `final record must end with CRLF` 或裸 LF 错误；简化需求文件本身则 LF/CRLF 均可。
- 若删掉 LINKS 这一份，其余简化 TOP/HLR/LLR 仍可提交并生成层级，只是 0 条边；平台不会根据 ID 或标题自动补边。

---

## 3. 上传角色、文件名与省略规则

### 3.1 文件名不是硬要求

- 角色是硬要求，文件名只是展示用元数据。后端对可选 `filename` 仅记录原始文件名；不传时默认 `top.csv` 等。
- 沿用随包旧样例名（`TOP.doors.csv` 等）或自取 `my-top.csv`、`LLR.csv` 都可以，只要放进正确槽位。**不要因为文件名带 `TOP` 就把 HLR 表放进 TOP 槽位**：角色取决于槽位/`files.top|high|low|links` 的归属。
- 后台接口 `files` 对象中的 role key 只允许 `top`、`high`、`low`、`links` 四个；其它键是 400 `VALIDATION_ERROR`。每个 role 的值是 `{filename?, content}`，`content` 是 UTF-8 文本字符串，服务端按 `content.encode("utf-8")` 取原始字节（BOM 是否保留取决于文本里是否含 U+FEFF）。

### 3.2 省略、空表与不伪造

- **省略某个角色**：计数对应为 0；内部只为旧引擎兼容放一份只有表头的规范空快照（TOP/HLR/LLR 为九列表头，links 为 `SourceID,TargetID,Relation` 表头），**没有任何需求行或链接行**。不会根据文件名、ID 前缀、编号惯例或其它角色内容自动补出需求。
- **提供简化表头但没有数据行**：同样计 0 条；平台不会把它当错误强制填充。若最终没有任何需求 ID（只有 links 或全部需求文件为空表），校验返回 `idPattern="(?!)"`、`idPatternSource="empty"`、`warnings=["no-requirement-ids"]`；这只是没有可识别编号，不是 422。
- **links 省略**：零条边，这是“不生成关系边”，不是“平台补了空边”。后续证据里因此出现的 `traceGaps` 是“缺少链接声明”的统计后果：例如 TOP 没有出边会记下游缺口、HLR 无入边/出边分别记上游/下游缺口、LLR 无入边记上游缺口。它们不代表需求在现实中真的没有上下游。
- **只提供 links**：结构上可保存（`counts` 需求三项为 0、links 为数据行数）；但没有需求节点，边的端点全是未知 ID，生成证据时会按 `UNKNOWN_ENDPOINT` 逐行拒绝诊断，不会凭空创建需求。实际使用建议至少提供一份需求角色。
- **只有空输入（`{}` 或界面一份都没选）**：项目中心/接口预检返回 **HTTP 400 `VALIDATION_ERROR`**（提示至少提供一份），不会产生快照；这不是 422。更底层的 `REQUIREMENTS_EMPTY_INPUT` 只是防御性代码。

---

## 4. 简化两列 CSV 的精确规则

适用范围：**只适用于 `top`、`high`、`low` 三个角色**。`links` 永远不按简化两列解析。

### 4.1 格式识别：怎样算简化文件

- 一个 TOP/HLR/LLR 文件被视为简化输入，当且仅当：去掉开头可选 BOM 后，第一行的 CSV 表头同时含有列名 `ID` 和 `Content`（列名先去掉首尾空白和 BOM 字符、再转小写比较）。
- 因此 `ID,Content`、`id,content`、`Id, Content`、`"ID","Content"`、`Content,ID` 都识别为简化格式；引号必须位于字段开头，` "ID"` 这种引号前有空格的写法不会被当作带引号表头。
- 简化表可带额外列（如 `ID,Content,备注`、`Note,id,content,X`），多余列一律忽略、不保存。
- **如果表头没有同时出现 `ID` 和 `Content`，该文件不会被当成简化格式**，而会按旧九列格式校验。例如把 `Content` 写成 `Contents`、`正文`，或把 `ID,Content` 与旧九列的 `Title/Text` 混在同一表头，通常会得到旧格式的 `INVALID_TOP_CSV` / `INVALID_HIGH_CSV` / `INVALID_LOW_CSV` 表头错误，而不是 `INVALID_SIMPLIFIED_CSV`。看到“missing UTF-8 BOM”或“header must be unquoted nine …”时，先检查是不是表头拼错了。
- 同一快照内不同角色可分别选择简化或旧格式；一个文件内部不要混用两种格式。

### 4.2 编码、换行与 CSV 方言

| 项目 | 简化两列（TOP/HLR/LLR）的规则 |
| --- | --- |
| 字符编码 | 严格 UTF-8；GBK/ANSI、UTF-16 等非法字节会报 `INVALID_SIMPLIFIED_CSV: invalid UTF-8` |
| BOM | **可选**：`EF BB BF` 开头会剥掉再解析；没有 BOM 也可直接上传 |
| 换行 | **LF 或 CRLF 均可**，不要求 CRLF，也不要求末尾必须有换行；混用也能解析。**不要用裸 CR**（只有 `\r` 的行尾不会被识别为简化文件） |
| NUL | 全文不允许 `\x00` 字节，否则 `NUL is not allowed` |
| 空行/说明行 | 首行（去 BOM 后第一物理行）必须是 `ID,Content` 表头；前面不能加标题行、说明行或空行，注释性文字不要写进 CSV。数据区与末尾的全空行会被忽略，但建议保持干净、不要依赖 |
| 引号 | RFC 4180 风格英文双引号。`Content` 含英文逗号 `,`、换行或英文双引号 `"` 时，整个字段用 `"` 包住；内部 `"` 写成 `""`。普通文本可不加引号，加了也可以 |
| 单引号/反斜杠 | 不是 CSV 转义符；不要用单引号代替双引号，也不要试图用 `\` 转义内容里的双引号 |

补充：

- 与旧格式不同，简化文件的行尾**不需要** CRLF，BOM **不是**必需，九列表头**不需要**；这些都由简化解析器处理，之后再生成内部规范快照。
- 不闭合的引号或闭合引号后紧跟非法字符会报 `malformed CSV: ...`（如 `unexpected end of data`、`',' expected after '"'`）。请在编辑器里成对检查引号；内容含 `"` 就整段加引号并双写内部引号。
- 正文里允许中文标点、全角符号、Unicode 字符；它们都是 UTF-8 内容，不需要转义。

### 4.3 表头与数据行规则

| 部分 | 规则 | 违反时 |
| --- | --- | --- |
| 表头 | 第一行，必须同时含 `ID` 与 `Content` 两列；列名不区分大小写、可带外围空白、可带引号、顺序任意；其它列忽略 | 缺少任一列 → 不被识别为简化，走旧九列校验并报旧格式错误 |
| 数据行 | 一条记录一条需求；每行必须在 `ID` 和 `Content` 所在位置有字段；建议每行字段数与表头一致 | 字段太少：`INVALID_SIMPLIFIED_CSV`，`record N has too few fields for ID,Content`，`row=N`、`column="Content"` |
| `ID` | 去掉首尾空白后必须非空；不得含控制字符（`ord < 32` 或 `127`，如内嵌制表符、换行、DEL）；大小写敏感、按字面保存 | 空白：`ID must be non-empty`；控制字符：`ID contains control characters`；均为 `INVALID_SIMPLIFIED_CSV` |
| `Content` | 去掉首尾空白后必须非空；中间内容原样保留（含换行、逗号、引号解码后的字符、首尾以外的空格）；不能只含空白 | `Content must be non-empty`（`column="Content"`） |
| 多余列 | 表头存在但不在 `ID`/`Content` 的列全部忽略，不校验其业务含义、不进入模型 | 不会因多余列值报错；但每行仍要为必需列提供字段，多余列里的逗号/引号也须按 CSV 规则加引号，否则字段切分错位 |
| ID 唯一性 | 同一文件内重复 → `DUPLICATE_REQUIREMENT_ID`；TOP/HLR/LLR 跨角色重复 → `DUPLICATE_REQUIREMENT_ID` | 见第 6 节 |

**外层空白会被修剪**：`ID` 和 `Content` 都会先 `.strip()`。所以 `"  REQ-1  "` 存为 `REQ-1`，内容首尾的空格/空行会被去掉；只含空白的 `Content` 会被判空。ID 内部的普通空格虽未被控制字符检查禁止，但强烈不建议（链接按精确字符串匹配）。

### 4.4 平台内部怎样规范化简化输入（你不需要填这些元数据）

为了让冻结引擎和层级模块复用旧接口，平台会把每条简化记录转换成内部的规范九列快照再校验/存盘。自动补齐的字段如下，**不是让你在简化表里多写列**，也不是真实 DOORS 审批元数据：

| 内部九列字段 | 简化输入时的来源/生成值 | 说明 |
| --- | --- | --- |
| `ID` | 你填的 `ID` 去首尾空白 | 原样保留大小写与内部字符 |
| `Title` | 取去空白后 `Content` 的第一行非空文本，去掉其首尾空白，最多保留前 160 个字符 | 自动生成，简化格式不能单独指定标题；需要自定义标题请用旧九列格式 |
| `Text` | 去首尾空白后的完整 `Content` | 内部换行、逗号、引号解码后的字符均保留；后续引擎按需求正文展示 |
| `Module` | `/SimplifiedImport/TOP`、`/SimplifiedImport/HIGH` 或 `/SimplifiedImport/LOW` | 按角色自动生成，不是你的真实 DOORS 模块路径 |
| `Module Version` | `simplified-1` | 固定标记 |
| `Absolute Number` | 该文件数据记录的顺序号 `1`、`2`、`3`…（忽略空行后的顺序） | 仅内部位置编号 |
| `Object ID` | `SIM-TOP-000001`、`SIM-HIGH-000001`、`SIM-LOW-000001`…（角色大写 + 六位定宽序号） | 仅内部来源元数据 |
| `Status` | `Imported` | 固定标记，只表示已导入，不代表已评审/已批准 |
| `Modified` | `-1` | 未知修改时间的占位值 |

- 规范化快照会重新写为 UTF-8 BOM + CRLF、按需加引号的九列文本；你上传的简化原始文本（例如 LF/无 BOM）不会按原字节成为内部九列快照，而是以规范化后的 `storedSha256/storedBytes` 保存。快照元数据同时保留你上传时的 `filename`、原始 `sha256/bytes`、`format:"simplified"` 以及规范化后的信息，便于核对来源。
- 未提供的角色只生成内部**只有表头的空规范快照**（TOP/HLR/LLR 为九列表头，links 为 `SourceID,TargetID,Relation` 表头），0 条数据；不会复制或编造需求。
- 规范化只保证结构兼容；这些固定值不证明需求真实、已批准或被代码验证。要保留真实导出的 `Module`、`Module Version`、`Object ID`、`Status`、`Modified` 或自定义 `Title`，请按附录 A 的旧九列格式填写。

---

## 5. links 在简化模式中的写法

- **不存在两列 links**。`links` 槽位永远按旧 `doors-trace-links-v1` 读取；`ID,Content` 或 `Content,ID` 作为 links 会报 `INVALID_LINKS_CSV: missing required column(s): SourceID, TargetID, Relation`。
- 提供的 links 必须含三列 `SourceID`、`TargetID`、`Relation`（大小写精确）；可用完整旧表头 `LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,LinkType,Status`，列顺序任意；六列旧可选列保留，其它额外列忽略。
- 提供的 links 仍是 **UTF-8、BOM 可选、记录之间与文件末尾必须 CRLF、禁 NUL**；空文件/只有 LF/只有表头后的杂空行等按旧规则报 `INVALID_LINKS_CSV`。只有表头的 links 结构上允许，计 0 条边。
- `SourceID`/`TargetID` 必须写业务 `ID`（简化表里的 ID 或旧快照的 ID），不是 `Object ID`、`Absolute Number` 或 `LinkID`。仅接受相邻层 TOP↔HLR、HLR↔LLR；反向导出会规范化为上游→下游；未知端点/自环/同层/跨层/重复边等在生成证据时进入 `hierarchy.issues`，不是上传 422。
- 省略 links = 不生成任何边；不会读 `Content` 里的文字自动推断。若只导入部分需求，links 应只引用两端已导入的 ID，否则未知端点会产生 error 级行诊断。

完整 links 列含义、可选列、方向规范化、诊断代码和旧 422 表见**附录 A.4–A.6**。

---

## 6. ID 唯一性、idPattern 与引用关系

### 6.1 唯一性（简化与旧格式共用总原则）

- 同一需求 `ID` 在 TOP/HLR/LLR 三层之间全局唯一，大小写敏感。简化文件内重复由简化解析器直接报 `DUPLICATE_REQUIREMENT_ID`：
  - `duplicate requirement ID in top at row N (first at row M)`（或 `high`/`low`）；`details` 含 `role`、`row`、`firstRow`、`column:"ID"`、`requirementId`。
- 跨角色重复（无论简化还是旧格式、混合也一样）报 `DUPLICATE_REQUIREMENT_ID`：`requirement ID in <后出现角色> at row N collides with <先出现角色> row M; requirement IDs must be globally unique across TOP/HLR/LLR`，`details` 含 `role`、`row`、`firstRole`、`firstRow`、`column:"ID"`、`requirementId`。
- 旧格式 TOP/HLR 内部重复还会由旧严格校验报 `INVALID_TOP_CSV` / `INVALID_HIGH_CSV`；旧 LLR 内重复报 `DUPLICATE_REQUIREMENT_ID`，详见附录 A。
- 所有链接和代码标注只认 `ID`；`Object ID` 不是需求 ID。

推荐 ID 采用“稳定前缀-层级-定宽序号”，例如 `ACME-TOP-001`、`ACME-HLR-001`、`ACME-LLR-001`。前缀只为可读，层级仍由角色决定；避免空格、控制字符、中英文逗号、引号、斜杠。

### 6.2 自动推导的 `idPattern`（已适配部分导入）

`idPattern` 由平台从实际导入的 ID 推导，规则不变（每个 ID 取末尾连续数字段，前缀按字面转义后接 `\d+`；无可用数字后缀则按字面转义），但**取值优先级**是：

1. 若已导入的 LLR 至少有一条 ID：只用 `low` 文件的 LLR ID 推导（保持原规则；样例仍是 `SSY-LLR-\d+`）。
2. 否则，若 TOP 或 HLR 有 ID：用 TOP 与 HLR 的 ID 推导（TOP 在前、HLR 在后）。
3. 否则（只有 links、或所有需求文件都是 0 行）：`idPattern="(?!)"`（不匹配任何字符串）、`idPatternSource="empty"`、`warnings=["no-requirement-ids"]`。

多模板产生 `(?:模板1|模板2|...)` 并带成功告警 `id-pattern-alternation`；单一模板混有按字面处理的 ID 带 `id-pattern-literal-fallback`。这些 `warnings` 只提示编号风格，不是 422。`idPatternSource` 为 `derived` 或 `empty`。`idPattern` 只用于后续代码标注识别；不要求 TOP/HLR ID 符合 LLR 的编号风格，也没有强制的 `SSY` 前缀。

若新建项目时手工填了自定义 `idPattern`：只在已导入 LLR 非空时才逐条校验其 fullmatch 每条 LLR ID，不匹配会在后续证据构建报 `INVALID_ID_PATTERN`（不是快照 422）；没有 LLR 时没有 LLR ID 可供该检查。建议编号规则留空自动推导。

---

## 7. 简化模式常见 422 与修正

校验失败返回 HTTP **422**，`error.code="INGESTION_ERROR"`，稳定原因在 `details.upstreamCode`。简化格式相关代码主要是 **`INVALID_SIMPLIFIED_CSV`**（消息前缀 `<role> requirements CSV is invalid:`）、**`DUPLICATE_REQUIREMENT_ID`**；links 仍是 `INVALID_LINKS_CSV`。`row` 是 1 起始的 CSV 记录序号（表头=1）。

| 常见 `reason` / 消息 | `upstreamCode` | 原因 | 修正 |
| --- | --- | --- | --- |
| `ID must be non-empty`（`column:"ID"`） | `INVALID_SIMPLIFIED_CSV` | 该行 ID 为空或去空白后为空 | 填上唯一 ID；若误加了行尾空逗号产生空 ID 行则删除该行 |
| `Content must be non-empty`（`column:"Content"`） | `INVALID_SIMPLIFIED_CSV` | 该行 Content 缺失、空或只含空白 | 填入实际正文；去掉只含空白的占位行；不要用空白代替尚未整理的内容 |
| `ID contains control characters` | `INVALID_SIMPLIFIED_CSV` | ID 内嵌制表符/换行/DEL 等（外围空白会先被修剪） | 删除控制字符，用干净编号 |
| `record N has too few fields for ID,Content` | `INVALID_SIMPLIFIED_CSV` | 第 N 行没有提供 ID 或 Content 所在位置的字段：少了逗号/列、Content 里的英文逗号没加引号导致错位、表头把必需列放在较后位置而数据行少了前置列 | 确保每行在 ID/Content 列位置有字段；含英文逗号/换行/双引号的内容整段加双引号；建议每行字段数与表头一致 |
| `malformed CSV: ...`（如 `unexpected end of data`、`',' expected after '"'`） | `INVALID_SIMPLIFIED_CSV` | 引号未闭合、闭合引号后还有非分隔字符等 | 成对使用英文双引号；字段内双引号写 `""`；字段闭合后只接英文逗号或换行 |
| `invalid UTF-8`（`row:1,column:"header"`） | `INVALID_SIMPLIFIED_CSV` | 文件不是合法 UTF-8（常见 GBK/ANSI 另存或混入非法字节） | 以 UTF-8 重新保存；不要把二进制当文本 |
| `NUL is not allowed` | `INVALID_SIMPLIFIED_CSV` | 文本里含 `\x00`（如 UTF-16 被误读/二进制混入） | 用纯文本 UTF-8 重新保存，清除 NUL |
| `duplicate requirement ID in <top/high/low> at row N (first at row M)` | `DUPLICATE_REQUIREMENT_ID` | 同一简化文件内 ID 重复 | 改为唯一 ID；检查复制粘贴重复行 |
| `requirement ID in <role> at row N collides with <firstRole> row M; ... globally unique` | `DUPLICATE_REQUIREMENT_ID` | 跨 TOP/HLR/LLR 的 ID 重复（简化/旧格式/混合均可能） | 各层使用唯一编号，不要重号 |
| `missing UTF-8 BOM (EF BB BF)` 或 `header must be unquoted ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified followed by CRLF` / `header must be the unquoted nine doors-csv-v1 columns followed by CRLF`（`INVALID_TOP_CSV` / `INVALID_HIGH_CSV` / `INVALID_LOW_CSV`） | 旧格式代码 | 文件没被识别为简化表：表头缺 `Content`/拼错（如 `Contents`、`内容`）、写成旧九列却缺 BOM/CRLF/列名不符，或空文件/只有 BOM/只有空行 | 想用简化：确保首行同时有 `ID` 和 `Content` 两列；想用旧格式：按附录 A 补齐 BOM+CRLF+精确九列。空文件不是合法简化表，至少写表头 |
| `links requirements CSV is invalid: missing required column(s): SourceID, TargetID, Relation` 等 `INVALID_LINKS_CSV` | `INVALID_LINKS_CSV` | 把 `ID,Content` 当 links 交，或 links 缺必需列/用了 LF/引号坏等旧规则 | links 只能写旧格式 `SourceID,TargetID,Relation` 至少三列，保存 CRLF；若不需要边就直接不提供 links。详见附录 A.4–A.6 |
| 界面/接口提示请至少提供一份需求 CSV（HTTP 400 `VALIDATION_ERROR`） | 非 422 | `files` 为空/四个槽位全未选，或 role 键不在四个允可值中、`content` 非字符串等请求形状问题 | 至少选一份需求角色；角色键只用 `top/high/low/links`；纠正请求结构 |

说明：

- 校验流程先按角色把简化输入规范化（按 TOP/HLR/LLR 顺序），再按 `top → high → low → links` 做结构校验，最后检查跨层重复 ID；遇到第一个错误即返回，修好一个后可能暴露下一个。一次只报一个错误。
- 格式成功只说明结构可导入；links 的语义问题（未知端点等）不在上表的 422 中，而是在生成证据的 `hierarchy.issues` 里。旧格式的更全错误表见附录 A.6。

---

## 8. 生成证据：部分导入时覆盖率和孤立引用怎么读

**任意非空角色子集都可生成证据**，只要项目有一个就绪的源码版本和一个可用的需求快照；不要求 TOP/HLR/LLR/links 四层齐全。未导入的角色为 0，不会伪造需求或边。

读懂摘要必须把两类口径分开：

| 口径 | 典型字段 | 只导部分时怎么理解 |
| --- | --- | --- |
| LLR 代码标注基座（引擎） | 证据摘要顶层 `requirements`、`covered`、`gaps`、`coveragePct`、`validLocations`、`orphanReferences`、`totalAnnotations`、`issues` | **只针对本次已导入的 LLR 集合和源码标注。** 分母/已覆盖/缺口都只算已导入 LLR；它不是整个项目全部需求的覆盖率。没有导入 LLR 时引擎基座为 0 条，`requirements=0`、`coveragePct` 按零分母返回 `0.0`，这表示“尚未导入 LLR”，不能读成真实项目覆盖率 0% 或全部缺口 |
| 层级 overlay（TOP/HLR/LLR/links） | 证据摘要 `levels`：`top`、`high`、`low`、`links`、`traceGaps`、`issues`；扩展模型 `requirements`、`traceGaps`、`hierarchy.issues` | 包含已导入的 TOP、HLR、LLR 节点以及 links 被接受的边。**省略 LLR 时引擎 0 条 LLR，但已导入的 TOP/HLR 仍出现在 `levels.top/high` 和扩展模型里，可展示层级**；不要只看顶层 `requirements=0` 就以为没有需求 |

- **覆盖/缺口只反映已导入集合**：例如从一个大项目中只导入 2 条 LLR，基座 `requirements=2`；覆盖/缺口是这 2 条与源码标注的对照。未导入的其它 LLR 没有计入分母，它们是否被代码覆盖在这份部分证据里**未知**，不代表缺失或被覆盖。要让覆盖率代表某个真实范围，必须导入该范围完整的 LLR 集合。
- **孤立引用/未知引用不是真实缺失的证明**：源码里仍可能有指向未导入需求的 `@satisfies` 等标注。只导入部分 LLR 时，编号能被识别但不在已导入 LLR 集合中的标注，会成为基座的孤立引用/未知引用（`orphanReferences` 可能升高，对应 `issues`）；若编号识别正则未覆盖它们，则可能根本未纳入标注统计。无论哪种情况，都只说明“相对本次已导入子集没有对应需求”，应补导相应需求后再判断；不能当作该标注错误或需求真实缺失。
- **没有 LLR**：引擎成功产出 0 条 LLR 的基础模型；TOP/HLR 仍通过层级 overlay 展示与查询。此时没有可评估覆盖的 LLR，不要宣传“LLR 已覆盖 0%”或“无缺口”；应用“未导入 LLR，覆盖口径不适用”的谨慎表述。
- **links 省略/只导部分**：0 条边时所有已导入需求都会按层级规则出现层间缺口 `traceGaps`（TOP 无出边→下游；HLR 无入边→上游、无出边→下游；LLR 无入边→上游）。这是本次未声明链接的反映，不是上传失败，也不说明真实工程没有上下游关系。提供了 links 但引用未导入 ID 时，对应行按 `UNKNOWN_ENDPOINT` 进入 `hierarchy.issues`、该行不成为边；应补齐需求或先不写该边。
- **证据摘要两个 `issues` 不同**：顶层 `issues` 是 LLR 基座问题数，`levels.issues` 是层间链接诊断数；部分导入时基座孤立引用增加通常抬高顶层 `issues`，不要和层间错误混为一个指标。
- 只有 links 的快照虽然结构上可能保存，但没有任何需求节点可供端点解析，证据里边都会是未知端点；没有实际追溯意义，建议至少导入一份需求角色。

---

## 9. 提交前检查清单（简化临时模式）

- [ ] `files` 至少有一份；四个角色按需提供即可，不需要凑齐。角色放在正确槽位，不靠文件名或 ID 前缀。
- [ ] 简化 TOP/HLR/LLR：首行是 `ID,Content`（列名不区分大小写；顺序任意；多余列忽略；不要前置空行/标题行/说明行）；保存 UTF-8，BOM 和 LF/CRLF 都可不拘，不含 NUL，不用裸 CR。
- [ ] 每条简化记录 `ID`、`Content` 去首尾空白后都非空；`Content` 中英文逗号、换行、英文双引号用双引号包裹且内部 `"` 写成 `""`；行字段数足够（建议与表头列数一致）。
- [ ] 所有需求 ID 在本文件及 TOP/HLR/LLR 全局唯一，大小写精确；避免空格/控制字符。
- [ ] 提供 links 时：它是旧格式，至少 `SourceID,TargetID,Relation`，UTF-8、BOM 可选、**CRLF 且末尾 CRLF**；端点写业务 ID 且两端已导入、相邻层、避免重复；不提供 links 就明确接受 0 条边及相应 `traceGaps`。
- [ ] 不把旧九列字段硬塞进简化表；要填自定义 Title/Module/Status/Modified 等旧元数据请整份改用附录 A 的旧格式。
- [ ] 若返回 422：看 `details.upstreamCode`、`role`、`row`、`column`、`reason`；若报旧格式表头/BOM 错，先检查是不是简化表头拼错导致回落旧解析。
- [ ] 部分导入时，在报告/评审中注明导入范围；不要把局部覆盖率、孤立引用或由无 links 导致的层间缺口写成整个项目的真实缺失。

---

## 10. 随包旧 ADM 样例的定位与预期

- `samples\adm\requirements\` 随包四份仍是旧的完整合成样例（原始字节未改，SHA-256 见 `samples\README.md`）。它们**继续兼容**，不是必须四份一起交；可全部上传走旧完整路径，也可只上传其中一部分作为部分导入演示（旧格式不含简化两列；要试验简化两列，请按第 2 节自行另存小例子）。
- 旧样例四份全部上传时预期仍为：`counts={top:4, high:8, low:12, links:25}`、`warnings=[]`、`idPattern=SSY-LLR-\d+`。由于 links 提供，25 条边全部相邻合法：10 条 TOP→HLR（`derives`）、15 条 HLR→LLR（`refines`），其中 2 条反向导出规范化；层间 `issues=0`。
- 旧样例唯一刻意层间缺口 `SSY-HLR-008` 无下游 LLR，因此完整样例 `traceGaps=1`（`missing:"downstream"`）。生成证据后基座 LLR 12 条、已覆盖 10、声明缺口 2、覆盖率 83.3%、有效代码位置 14、孤立引用 1（`SSY-LLR-099` 等合成设定）；这些是完整样例的数字，部分导入时不适用。
- 若只上传旧样例的一部分：未提供角色按 0 条；例如只交旧 `LLR.doors.csv` 时 `counts={top:0,high:0,low:12,links:0}`，由于样例源码中仍有多个 `SSY-LLR-*` 标注且样例 LLR 全集都在，覆盖统计只针对这 12 条；若只交其中少数几条则其余标注会成为孤立引用。只交 TOP/HLR 时无 LLR 基座、无 links，不应根据权利要求覆盖率或层间完整来评价。

---

# 附录 A：旧完整格式兼容参考

本附录是**旧完整格式**的详细参考，仅在文件走旧格式时适用。简化临时模式下仍然：

- 四份角色全部可选，至少提供一份；可只交旧格式的某个或某几个角色，未提供的按 0 条处理。
- 旧 TOP/HLR（严格九列）、旧 LLR（九列宽松展示值）、旧 links（`SourceID,TargetID,Relation` 必需）继续被接受，且可与简化文件按角色混用；旧文件字节原样进入旧解析器，不做简化规范化。
- 旧 TOP/HLR/LLR 文件现在也允许**只有表头、0 条数据行**（计 0 条），不再要求至少一条；links 只有表头同样计 0 条边。
- 只有文件没被识别为简化格式（首行不同时含 `ID` 和 `Content`）时，才按下面的旧规则检查。简化模式说明与示例以正文第 1–10 节为准。

## A.1 旧格式总表

| 项目 | 旧 TOP `top` | 旧 HLR `high` | 旧 LLR `low` | 旧 LINKS `links` |
| --- | --- | --- | --- | --- |
| 格式 | 严格 `doors-csv-v1` 九列 | 同左 | 九列 DOORS 风格旧版宽松快照 | `doors-trace-links-v1` |
| 编码 | 严格 UTF-8 | 同左 | 同左 | 严格 UTF-8 |
| UTF-8 BOM（`EF BB BF`） | **必须** | **必须** | **必须** | 可选（样例带 BOM） |
| 行尾 / 文件末尾 | 只允许 CRLF；末尾必须 CRLF | 同左 | 同左 | 同左 |
| 表头 | 必须精确、无引号九列后接 CRLF | 同左 | 同左 | 可带引号/外围空格；列名去空格后精确匹配；顺序任意 |
| 必须有的列 | 九列全部且顺序固定 | 同左 | 同左 | `SourceID`、`TargetID`、`Relation` |
| 数据行 | 0 条或多条 | 同左 | 同左 | 0 条或多条；只有表头=0 条边 |
| 值规则 | 九列全部严格 | 九列全部严格 | `ID` 严格；其余列值宽松 | 三个必需列非空；其余可选；未知多余列接受但忽略 |

## A.2 旧 TOP / HLR：严格九列 `doors-csv-v1`

### A.2.1 精确列头与结构

表头行必须是下面原文（大小写、空格、顺序不可变，不加引号），后接 CRLF；文件最前是 BOM：

```text
ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified
```

- 文件去 BOM 后必须以这整行加 CRLF 开头；多列、少列、大小写/空格不同、被引号包住、行尾非 CRLF、BOM 重复或缺失、非法 UTF-8、NUL 都会 422。
- 每条数据记录恰好 9 个字段；含英文逗号/双引号/换行的字段按 RFC 4180 引用（外层英文双引号、内部 `"` 写 `""`）；规定同正文 4.2 节的 RFC 4180 要点。
- 裸 CR/LF 报错；记录间、末尾不能有空行或多余额外结尾 CRLF。可以只有表头（0 条），有数据时每行九列。
- 报错行号按 CSV 记录序号：表头 record 1，首条数据 record 2；引号内正文含换行时逻辑记录号可能与物理文本行号不同。

### A.2.2 九列逐列规则（旧 TOP 与旧 HLR 相同）

以下“硬规则”仅指旧严格校验；违反返回 `INVALID_TOP_CSV` / `INVALID_HIGH_CSV`。

| 列名 | 含义 | 硬规则（违反 → 422） | 样例值 |
| --- | --- | --- | --- |
| `ID` | 需求业务编号；链接、代码标注引用它 | 非空；**不得有首尾空白**；不得含控制字符（`ord < 32` 或 `127`）；同文件唯一；三层全局唯一。不限制前缀或正则 | `SSY-TOP-001`–`004`；`SSY-HLR-001`–`008` |
| `Title` | 需求短标题 | `strip()` 后非空（不能只含空白）；建议无首尾空白的简短单行标题 | 中文短标题 |
| `Text` | 需求正文/陈述 | `strip()` 后非空；可含中文、标点、英文逗号、引号、换行，须按 RFC 4180 引用 | 中文正文 |
| `Module` | DOORS 模块绝对路径（来源元数据） | 非空、必须以 `/` 开头、不得含控制字符（含制表符/换行） | TOP：`/SSY_TraceWeave/ADM/TopLevelRequirements`；HLR：`/SSY_TraceWeave/ADM/HighLevelRequirements` |
| `Module Version` | 模块版本标签 | 非空；不得有首尾空白；不得含控制字符；不校验版本号具体格式 | TOP、HLR 均为 `C.1` |
| `Absolute Number` | 模块内绝对编号（来源元数据） | 必须是 ASCII 十进制数字的正整数：首位不为 `0`；不允许 `+`/`-`、小数点、空格、全角数字。同文件内 `(Module, Module Version, Absolute Number)` 唯一 | TOP `2011`–`2014`；HLR `3011`–`3018` |
| `Object ID` | DOORS 对象标识（不是需求 ID） | 非空且不能全空白；不得含控制字符；不要求唯一或纯数字 | TOP `682011`–`682014`；HLR `783011`–`783018` |
| `Status` | 导出状态 | 只禁止控制字符（`\t`、`\r`、`\n` 作为空白允许）；空值不被严格校验拒绝，但应填团队约定状态 | 样例 `Synthetic-Demo`（合成状态，非批准） |
| `Modified` | 最后修改时间 | 只接受 `-1` 或非负十进制整数 Unix 秒：`0` 可以；不允许前导零、正负号（`-1` 除外）、小数点、空格、空值或日期文本。语义是秒不是毫秒 | `1794992400`、`1794992640` 等 10 位秒 |

严格校验器边界的补充（不要依赖“试过能过”）：

- `ID` 中间普通空格、`Title`/`Object ID` 带首尾空格、`Status` 为空、`Module` 只写 `/` 等可能不报错，但不是规范填法，可能影响精确匹配或展示。请按表中干净格式填写。
- `Modified` 写 13 位毫秒在数字形状上可能通过但语义错误；机器通常应写 10 位 Unix 秒。样例 TOP/HLR 时间为合成演示固定值。
- LLR 旧样例的展示写法**不能照搬到严格 TOP/HLR**：相对模块名 `SSY_LowLevelRequirements`、展示时间 `2026-11-16 09:12:00`、`Absolute Number` 带前导零或非数字，都会 `INVALID_TOP_CSV` / `INVALID_HIGH_CSV`。

### A.2.3 唯一性

- 同文件 ID 重复 → `INVALID_TOP_CSV` / `INVALID_HIGH_CSV`，原因含 `duplicate ID '...' (first at record N)`。
- 同文件 `(Module, Module Version, Absolute Number)` 重复 → 同代码，原因含 `duplicate (Module, Module Version, Absolute Number) position`。不同模块或版本不算冲突；`Object ID` 不参与。
- 跨 TOP/HLR/LLR 重复 → `DUPLICATE_REQUIREMENT_ID`（见正文第 6 节）。

## A.3 旧 LLR：九列宽松口径

### A.3.1 为什么旧 LLR 更宽松

平台旧 LLR 快照沿用仓库 R4 低级需求快照的展示型字段：`Module` 是展示模块名而非 `/` 绝对路径，`Modified` 是 `YYYY-MM-DD HH:MM:SS`，`Status` 为 `Approved`。因此旧 LLR 校验只严格检查九列外层结构和 ID，其余列值宽松；旧字节直接交由引擎读取。

### A.3.2 旧 LLR 硬要求

- 严格 UTF-8 **必须带 BOM**、全文无 NUL。
- 表头与旧 TOP/HLR 相同九列原文、无引号、后接 CRLF。
- 记录之间与文件末尾 CRLF；裸 LF/CR、空行、额外结束符等按 RFC 4180+CRLF 规则报错；引号规则同正文 4.2。
- 文件只有 BOM（解码后为空）仍报 `EMPTY_REQUIREMENTS`（`the low-level requirements snapshot is empty`）。**只有表头、0 条数据现在允许**，计 0 条，不再报 `contains no data rows`。
- 每条数据记录恰好 9 个字段；`ID` 必须非空、无首尾空白、无控制字符，LLR 内唯一且跨三层全局唯一。

### A.3.3 旧 LLR 九列规则

| 列名 | 含义 | 导入校验硬规则 | 样例值与建议 |
| --- | --- | --- | --- |
| `ID` | 低级需求业务编号；链接、代码标注与自动推导依据 | **非空；无首尾空白；无控制字符；LLR 内唯一；三层全局唯一** | `SSY-LLR-001`–`012`；建议稳定前缀+固定宽度数字后缀 |
| `Title` | 短标题 | 宽松，不校验非空 | 中文短标题；**实际应填写**，见 A.3.4 |
| `Text` | 低级需求正文 | 宽松，不校验非空 | 中文正文，按引号规则保存；**实际应填写**，见 A.3.4 |
| `Module` | DOORS 模块名（展示值） | 宽松，不校验内容 | 样例 `SSY_LowLevelRequirements`（展示名可不以 `/` 开头，仅旧 LLR 口径） |
| `Module Version` | 模块版本（展示值） | 宽松，不校验内容 | 样例 `C.3`；建议非空且同模块一致 |
| `Absolute Number` | 模块内绝对编号（展示值） | 宽松，不校验格式 | 样例 `1021`–`1032`；建议十进制文本，避免科学计数法 |
| `Object ID` | 对象编号（展示值，不是需求 ID） | 宽松，不校验内容 | 样例 `482101`–`482112`，与 001–012 一一对应；建议唯一稳定 |
| `Status` | 需求状态（展示值） | 宽松，不校验枚举或非空 | 样例 `Approved`，只是合成演示值，不代表真实审批 |
| `Modified` | 最后修改时间（展示值） | 宽松，不校验格式 | 样例 `2026-11-16 09:12:00` 这类 `YYYY-MM-DD HH:MM:SS` 文本；旧 LLR 可保留，旧 TOP/HLR 仍必须 Unix 秒整数 |

### A.3.4 宽松不等于可留空

旧 LLR 的 `Title`/`Text` 等空值可能在快照校验通过，但后续生成证据时层级模型自检要求**所有 TOP/HLR/LLR 节点的标题和正文都是非空白字符串**，空着会在后台证据构建阶段失败（作业失败，不是快照 422）。实际填表请把九列都填有意义值；旧展示元数据可原样保留，不必改绝对路径或 Unix 秒（旧 LLR 允许）。

## A.4 旧 LINKS：`doors-trace-links-v1` 详细参考

### A.4.1 表头规则

样例表头（原文；数据行全引号、表头不引号、带 BOM）：

```text
LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,LinkType,Status
```

- **必需列只有 `SourceID`、`TargetID`、`Relation`**，大小写精确。最小表头 `SourceID,TargetID,Relation`。
- 表头先按 CSV 解析再去列名首尾空格；可带引号/外围空格、**列顺序任意**。
- 已知可选六列：`LinkID`、`SourceModule`、`TargetModule`、`LinkModule`、`Status`、`LinkType`。其他额外列接受但校验后忽略、不进模型；额外列也必须有非空且不重复的列名，且每行要为它提供字段。
- 表头不能为空行、不能有空白列名（如末尾多逗号）、不能有去外围空格后重复的列名。`SourceId`、`sourceid`、`TargetId` 不算必需列，会报缺失。
- 只有表头、无数据行：结构接受，返回 `links=0`；无实际追溯意义。空文件/只有 BOM/只有 LF 的 links → `final record must end with CRLF`。
- BOM 可选；**CRLF 强制**；NUL 禁止。

### A.4.2 各列含义与填写

| 列名 | 必填？ | 含义与处理 | 样例与建议 |
| --- | --- | --- | --- |
| `LinkID` | 可选 | 导出侧行标签，原样保存在生成链接的 `linkId`。**非系统 ID**：系统对每条接受的边另编号 `link-0001`…。非空 `LinkID` 重复只警告 `DUPLICATE_LINK_ID`，每条边仍各自评估 | `LNK-0001`–`0025`；非空时保持唯一或留空 |
| `SourceID` | **必填** | 源端业务需求 ID，必须与 TOP/HLR/LLR 某条 `ID` 精确一致，按导出方向填 | `SSY-TOP-001` |
| `TargetID` | **必填** | 目标端业务需求 ID，精确存在 | `SSY-HLR-001` |
| `Relation` | **必填** | 非空自由文本，无封闭枚举；去首尾空白，内部大小写/写法保留；已知标签映射中文显示名（`derives`→派生分解、`refines`→细化说明等），未知原样显示；是重复边判定键的一部分 | TOP→HLR 样例 `derives`；HLR→LLR `refines` |
| `SourceModule` | 可选 | 导出源端模块元数据，原样保留，不参与端点/层级判断 | 样例 `/SSY_TraceWeave/ADM/TopLevelRequirements`、`/SSY_TraceWeave/ADM/HighLevelRequirements`、`SSY_LowLevelRequirements` |
| `TargetModule` | 可选 | 导出目标端模块元数据，原样保留 | 随原始方向变化 |
| `LinkModule` | 可选 | 链接所在模块元数据 | 样例 `/SSY_TraceWeave/ADM/TraceLinks` |
| `LinkType` | 可选 | 导出链接类型文本，原样保留作展示；不决定边语义，语义只看 `SourceID`/`TargetID`/`Relation` | 样例 `Derives`、`Refines`（与 `Relation` 小写列不同） |
| `Status` | 可选 | 生成模型时 `strip().lower()` 非空即用，空白/空值回落 `active`；原始值保留 `rawStatus`。空值回落是工具约定 | 样例 `active`；可空 |

结构层约束：每数据行字段数必须等于表头列数（含额外列）；未引用的英文逗号会多字段。三必需列去空白后不能为空、不得含控制字符；每一列（含可选/额外）只允许制表符、CR、LF 作为空白，其他控制字符拒绝。端点匹配会去 `SourceID`/`TargetID` 首尾空白，但建议不要带空格。所有可选列可为空。`LinkID` 不参与端点；来源模块等不决定层级。

### A.4.3 一条边、方向与层级

一条数据行一条关系边；样例第一行：

```text
"LNK-0001","SSY-TOP-001","SSY-HLR-001","derives","/SSY_TraceWeave/ADM/TopLevelRequirements","/SSY_TraceWeave/ADM/HighLevelRequirements","/SSY_TraceWeave/ADM/TraceLinks","Derives","active"
```

- 只接受相邻层：TOP↔HLR、HLR↔LLR；不能同层、不能自环、不能 TOP↔LLR 跨层。
- 原始 `SourceID → TargetID` 可高→低，也可反向低→高；导入器统一规范化为**上游（高层）→下游（低层）**：
  - 高→低：`rawDirection:"as-exported"`，上游=SourceID、下游=TargetID。
  - 低→高：`rawDirection:"reversed"`，上游=TargetID、下游=SourceID；`Relation` 原样，不自动改写。
- 样例 2 条反向：第 10 行 `LNK-0009` 原始 `SSY-HLR-005→SSY-TOP-004` 规范化为 `SSY-TOP-004→SSY-HLR-005`；第 23 行 `LNK-0022` 原始 `SSY-LLR-012→SSY-HLR-005` 规范化为 `SSY-HLR-005→SSY-LLR-012`。
- 层级由端点 ID 实际定义在哪个角色文件决定，不靠 ID 字母前缀。多对多允许：一个上游多个下游、一个下游多个上游都行。样例 `SSY-HLR-005` 同受 TOP-003/004；`SSY-LLR-011` 同细化自 HLR-003/007。
- 手动整理建议统一按高→低写并沿用 `derives`/`refines`；这是约定不是强制枚举。反向不是 422 但更易混淆。若某角色省略，写 links 时端点必须仍能在已导入角色中找到，否则按未知端点诊断。

### A.4.4 生成证据时的行级语义诊断（不是 422）

导入通过后，links 在生成证据时逐条评估；以下进入 `hierarchy.issues`（`HIER-ISSUE-xxxx`）。error 行被拒绝、不再成边；warning 行可接受但留痕：

| `code` | 级别 | 触发 | 修正 |
| --- | --- | --- | --- |
| `UNKNOWN_ENDPOINT` | error | `SourceID`/`TargetID` 去空白后不在已导入 TOP/HLR/LLR 任何 ID 中；不模糊匹配、不修 ID | 核对拼写/大小写；补导缺失需求或删该边 |
| `SELF_LOOP` | error | SourceID 与 TargetID 相同 | 删除该行 |
| `SAME_LEVEL_LINK` | error | 两端同层（TOP-TOP、HLR-HLR、LLR-LLR） | 改相邻层边；同层关联不写本表 |
| `CROSS_LEVEL_SKIP` | error | 跨一层如 TOP↔LLR | 经 HLR 分解为 TOP→HLR、HLR→LLR |
| `DUPLICATE_LINK` | warning | 规范化后的 `(上游ID, 下游ID, Relation)` 与已接受边完全相同（反向重复归同一键）；仅保留第一条 | 删除重复边；确认是否确需不同 Relation |
| `DUPLICATE_LINK_ID` | warning | 两个非空 `LinkID` 相同；边仍各自按合法性评估 | 每行唯一 LinkID 或留空；不等于重复边 |

`traceGaps` 不是错误/警告，只是完整性提示：TOP 无规范化出边→下游缺口；HLR 无入边→上游缺口、无出边→下游缺口；LLR 无入边→上游缺口。省略 links 时所有已导入需求都会按此产生相应缺口，见正文第 8 节。

**计数口径**：快照校验成功的 `counts.links` 是结构上解析成功的 links 数据行数（可能包含后续语义被拒的行）；真正接受的边、`rawLinkRows`、`unresolvedLinks`、`reversedLinks`、`issues`、`traceGaps` 看生成后的层级模型/证据摘要。

## A.5 旧格式与引擎读取契约

1. **导入阶段**：无论简化还是旧格式，平台先规范化得到内部四角色字节，再由 `validate_requirements` 检查：简化 TOP/HLR/LLR 被生成规范九列；旧九列/旧 links 原样送旧解析器；省略角色用只有表头的内部规范快照；最后做三层 ID 全局唯一并推导 `idPattern`。失败 422 不落盘、不产生半成品快照或审计。
2. **生成证据**：规范化后的 **LLR 原始字节**送冻结引擎 `traceweave_engine` 建基础模型；规范化后的 TOP、HLR、links 原始字节交 `tw_hierarchy` 叠加层级。仅在实际导入 LLR 非空时引擎基座有需求；空 LLR 时成功产出空基座。层级 `verify_model(..., allow_partial=True)` 允许部分层级存在，因此任意子集可生成证据；证据摘要口径见正文第 8 节。

关于引擎 `parse_doors_csv`（读旧九列 LLR，也是规范化后的简化 LLR 最终形态）的宽容点，只属于内部读取层，**不可拿来放宽上传格式**：

- 引擎用 `utf-8-sig` 解码（自身可容忍可选 BOM），用 Python 标准 `csv.reader(..., strict=True)`；表头名会忽略大小写、去首尾空白、BOM、内部空白、下划线和连字符后归一（所以引擎层 `ModuleVersion`、`module_version` 可对应 `Module Version`）；只有 `ID` 列是引擎导入必需，缺其他列按空字符串读取；单元格首尾空白被修剪，内部正文与前导零保留。
- 旧格式上传门禁更严格：旧 TOP/HLR/LLR 仍必须 BOM + CRLF + 精确无引号九列表头 + 每行九字段；旧 links 仍必须 CRLF + 必需三列。请按 A.1–A.4 写旧格式，而不是按引擎最小容忍度写。
- 旧 LLR 的展示型 `Module`、`Modified` 作为来源元数据字符串保留，可直接用；但 `Title`/`Text` 后续仍须非空白（A.3.4）。简化输入生成的规范快照已保证这些内部字段非空。

## A.6 旧格式常见 422 对照（补充正文第 7 节）

以下英文 `reason` 关键词**只在对应文件走旧格式时**出现；若你本意是简化两列，先确认表头同时有 `ID` 和 `Content`。旧格式 `row` 仍是表头=1、首条数据=2 的 CSV 记录序号。

### A.6.1 旧 TOP / HLR：`INVALID_TOP_CSV`、`INVALID_HIGH_CSV`

| 常见 `reason` 关键词 | 原因 | 修正 |
| --- | --- | --- |
| `missing UTF-8 BOM (EF BB BF)` | 旧严格快照缺 BOM、被存成无 BOM/ANSI/UTF-16 或空文件 | 用“带 BOM 的 UTF-8”保存；空文件补内容（或改用简化表） |
| `header must be unquoted ID,Title,... followed by CRLF` | 首行不是精确无引号九列表头后接 CRLF：列名拼写/大小写/空格/顺序不同、少列、多列、被引号包住、行尾非 CRLF、BOM 重复等 | 保留开头 BOM，表头原文照抄旧样例第一行，确认其行尾 CRLF；或改简化 `ID,Content` |
| `final record must end with CRLF` | 最后一条后缺 CRLF，最后一行用裸 LF/CR 或没有终止符 | 行尾统一 CRLF，末尾保留一个 CRLF |
| `bare LF; records must end with CRLF, in record N`、`bare CR not followed by LF` 等 | 记录间混裸 LF/CR 或只改部分行 | 全文统一 CRLF；正文换行只在双引号字段内 |
| `record N: has X fields; expected 9`（HLR 同为 9） | 字段数不是 9：正文/标题英文逗号未加引号多列、少/多列、数据区空行（含末尾多 CRLF） | 去掉空行多余换行；含逗号/引号/换行的字段加英文双引号并双写内部引号；每行恰九列 |
| `quote inside unquoted field in record N`、`unexpected character after closing quote ...`、`unterminated quoted field in record N` | 引号不符 RFC 4180：未引用字段含 `"`、闭合引号后有字符、引号未闭合 | 需引用字段整段英文双引号，内部 `"` 写 `""`，闭合后只接逗号或 CRLF |
| `invalid UTF-8: ...` | 含非法 UTF-8 字节（GBK/ANSI 另存、二进制混入） | 以 UTF-8 重存，清除非法字节 |
| `NUL is not allowed` | 文件含 `00`（UTF-16 误读或二进制污染） | 重存 UTF-8 文本并清除异常字符 |
| `ID must be non-empty without surrounding whitespace` | ID 空、全空白或首尾带空白 | 填非空 ID，去首尾空白（引号内空格也算） |
| `ID contains control characters` | ID 含制表符/换行/DEL 等 | 删除控制字符 |
| `duplicate ID '...' (first at record N)` | 同一旧 TOP/HLR 内 ID 重复 | 改唯一 ID；跨文件重复另报 `DUPLICATE_REQUIREMENT_ID` |
| `duplicate (Module, Module Version, Absolute Number) position` | 同文件三元组重复 | 调模块/版本/编号保证位置唯一；只改 Object ID 不够 |
| `Title must be non-empty`、`Text must be non-empty` | 标题或正文空/全空白 | 填非空标题正文 |
| `Module must be a non-empty absolute DOORS path beginning with /` | 模块空、不以 `/` 开头或含控制字符（如照搬 LLR 模块名） | 写 `/` 开头绝对路径 |
| `Module Version must be non-empty without controls or surrounding whitespace` | 版本空、首尾空白或控制字符 | 填干净非空版本，如 `C.1` |
| `Absolute Number must be a positive decimal integer` | 写了 `0`、`01`、负数、正号、小数、字母、空格、全角数字（表格自动格式化常见） | 填纯 ASCII 正整数首位非零，如 `2011`；列预设为文本 |
| `Object ID must be non-empty without controls` | 对象 ID 空/全空白或含控制字符 | 填稳定对象标识如 `682011`，不留空或带制表符 |
| `Status contains control characters` | 状态有不可见控制字符 | 删除控制字符 |
| `Modified must be decimal Unix seconds (or -1)` | 写了展示时间 `2026-11-16 09:12:00`、ISO 时间、`-2`、前导零、小数、空格、空值等 | 填 Unix 秒整数如 `1794992400`，未知可 `-1`；不要毫秒/日期字符串 |

说明：旧 TOP/HLR 只有表头不再报 `snapshot contains no data rows`，按 0 条接受。

### A.6.2 旧 LLR：`INVALID_LOW_CSV`、`EMPTY_REQUIREMENTS`、`DUPLICATE_REQUIREMENT_ID`

| 常见 `reason` 关键词 | 原因 | 修正 |
| --- | --- | --- |
| `missing UTF-8 BOM (EF BB BF)`（`INVALID_LOW_CSV`） | 旧 LLR 缺 BOM 或空文件 | 保存带 BOM 的 UTF-8；或改用简化两列；空文件补内容 |
| `header must be the unquoted nine doors-csv-v1 columns followed by CRLF`（或 `header line must end with CRLF`） | 表头不是精确九列原文（引号、大小写/空格/列数不符，或行尾不对） | 用与旧 TOP/HLR 相同九列原文无引号后接 CRLF；或改简化格式 |
| `invalid UTF-8`、`NUL is not allowed`（`INVALID_LOW_CSV`） | 非 UTF-8 字节或 NUL | UTF-8 重存并清异常字节 |
| `the low-level requirements snapshot is empty`（`EMPTY_REQUIREMENTS`） | 文件只有 BOM 或解码后为空 | 补表头数据；或改简化并写表头；BOM 不是内容 |
| `final record must end with CRLF`、`bare LF...`、引号类错误 | 行尾/引号不符 RFC 4180+CRLF | 统一 CRLF、末尾 CRLF；修正引号（简化则 LF 可接受） |
| `record N has X fields; expected 9` | 该记录非九字段：未加引号英文逗号、空行、多/少列、多余结尾 CRLF | 修正字段数与引号，删空行；必要时复制旧样例行结构 |
| `ID must be non-empty without surrounding whitespace`（`column:"ID"`） | 旧 LLR ID 空、全空白或首尾空白 | 填干净唯一 ID |
| `ID contains control characters` | ID 含制表符/换行/DEL 等 | 删除控制字符 |
| `duplicate requirement ID in low snapshot at row N (first at row M)`（`DUPLICATE_REQUIREMENT_ID`） | 同一旧 LLR 内 ID 重复 | 改唯一 ID并确保不与 TOP/HLR 冲突 |

说明：旧 LLR 只有表头不再报 `contains no data rows`，按 0 条接受。`Title`/`Text` 空、相对模块名、`Module Version` 空、`Absolute Number` 非数字/带前导零、`Object ID` 空、`Status` 空、`Modified` 展示日期等在导入校验**不会** 422；但请勿因此随意留空（A.3.4）。

### A.6.3 旧 LINKS：`INVALID_LINKS_CSV`

| 常见 `reason` 关键词 | 原因 | 修正 |
| --- | --- | --- |
| `final record must end with CRLF` | 空文件、只有 BOM、只有 LF 行尾或最后一行后缺 CRLF | 写表头/数据，统一 CRLF，末尾保留一个 CRLF |
| `header row is empty` | 第一行空/全空白/全逗号，或表头前有空行 | 第一行写实际列名 |
| `header contains an empty column name` | 表头有空白列名（末尾多逗号、开头逗号、连续逗号等） | 删除多余逗号/空列名 |
| `duplicate header column(s): ...` | 去外围空格后列名重复，如两个 `Relation` | 每列名只留一次 |
| `missing required column(s): ...` | 缺 `SourceID`/`TargetID`/`Relation`；`LinkID`/`Status` 不能替代；`SourceId` 等大小写不符也算缺；把简化 `ID,Content` 当 links 也缺三列 | 按准确大小写补三列，建议直接用旧样例九列表头；`details.missingColumns` 列缺失项；不需要边就省略 links |
| `invalid UTF-8: ...`、`NUL is not allowed` | 非 UTF-8 或 NUL | UTF-8 重存；缺 BOM 本身不会报错 |
| `bare LF...`、`bare CR...`、引号类错误 | 行尾/引号问题 | 统一 CRLF；修正引号与字段 |
| `record N: has X fields; expected Y` | 行字段数不等于表头列数：未引用英文逗号、漏字段、空行、末尾多 CRLF（空行会 `has 1 fields`） | 每行字段数与表头一致；含逗号 `Relation`/额外列加引号；删空行多余结尾换行 |
| `required column SourceID is empty`、`required column TargetID is empty`、`required column Relation is empty` | 该行必需列为空/全空白 | 填必需 ID/关系；多余空数据行删除；注意 `row` 为数据行号 |
| `SourceID contains control characters` 等 `... contains control characters`、`column <名称> contains disallowed control characters` | 必需列含控制字符，或任一可选/额外列含除 Tab/CR/LF 外的控制字符 | 删除不可见控制字符；分隔符只有英文逗号，不要用制表符 |

links 的未知端点、自环、同层、跨层、重复边、重复 LinkID 不会触发 422，见 A.4.4。

### A.6.4 旧格式跨文件及其他错误

| 代码/消息关键词 | 原因 | 修正 |
| --- | --- | --- |
| `DUPLICATE_REQUIREMENT_ID`（`collides with ... globally unique across TOP/HLR/LLR`） | 同 ID 出现在不同角色（含旧/简化混合） | 三层全局唯一 |
| 界面提示至少提供一份需求 CSV / API `400 VALIDATION_ERROR` | `files` 为空、role 键非四个允许值、`content` 非字符串、缺 label 等请求形状问题 | 至少提供一份角色；键只用 `top/high/low/links`；`filename`/`content` 合法；旧版“四份必须全选”的 400 已取消 |
| `INVALID_ID_PATTERN`（后续证据构建） | 自定义 `idPattern` 非法，或已导入 LLR 中有 ID 不能 fullmatch | 项目编号规则留空自动推导，或改为合法且覆盖全部已导入 LLR ID 的正则 |
