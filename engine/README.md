# SSY TraceWeave（溯织）离线追溯引擎

`traceweave_engine` 是面向 DO-178C Level C 航电软件 **LLR ↔ C/C++ 源码双向追溯** 的纯 Python 3 标准库离线引擎：

- 只读导入 DOORS 风格 `*.doors.csv` 快照（不连接 DOORS、不回写、无网络）；另提供 `requirements/**/*.md` 本地适配器；
- 自带小型 C/C++ 词法扫描器，只从注释读取 `@satisfies` / `\satisfies` / `at satisfies`，并关联到其后的下一个代码声明；
- 输出确定性的 `traceweave/v1` canonical JSON，含需求、代码位置、issues、gaps、orphans、stats、`codeContents`；
- 提供 `verify`、`export-csv`、`export-html`，以及可选的 Doxygen 1.18+ 原生 `@requirement` catalogue 生成器；
- 可选 **Google Test 测试追溯域**（仍为 `traceweave/v1` 的可选顶层键 `tests` / `testCases` / `testRuns` 与 `stats.tests`）：静态扫描 `@verifies` / `\verifies` 文档注释到 `TEST`/`TEST_F`/`TEST_P` 模板，严格导入 GTest XML + CI run manifest，按精确二进制注册清单 `--gtest_list_tests` 与 `(binarySha256, fullName)` 对账，给出每 LLR 的**执行状态**；不改变 v1 任何覆盖字段/统计，执行状态不是验证结论（见 §11）；
- **零第三方运行依赖，无需安装，无需联网，无交互等待。** 开发与测试使用 Python 3.14.6；语法要求 Python ≥ 3.10。

> **覆盖率只是标注覆盖率。** `coveragePct` 表示“至少有一个能解析到需求快照的有效 `@satisfies` 代码锚点的需求占比”。它**不表示**需求正确、完整、已验证、通过评审或已获适航审定；本引擎不替代 DOORS、编译器、测试、结构覆盖分析或工具鉴定。

---

## 1. 快速开始（实际可用命令）

引擎目录即 `engine/`，不需要 `pip install`。以下命令在仓库根目录执行均可：

```bash
# 查看帮助 / 版本
PYTHONPATH=engine python3 -m traceweave_engine --help
PYTHONPATH=engine python3 -m traceweave_engine --version

# 扫描任意项目工作区，生成 canonical JSON
PYTHONPATH=engine python3 -m traceweave_engine build \
  --workspace path/to/project --out path/to/trace-model.json

# 校验模型（schema / 统计 / 引用一致性；不一致退出非零）
PYTHONPATH=engine python3 -m traceweave_engine verify --model path/to/trace-model.json

# 导出双向追溯矩阵（每需求一行，多代码位置拆在同一行）
PYTHONPATH=engine python3 -m traceweave_engine export-csv \
  --model path/to/trace-model.json --out path/to/trace-matrix.csv

# 导出离线自包含审计摘要（内联 CSS，无脚本、无外链）
PYTHONPATH=engine python3 -m traceweave_engine export-html \
  --model path/to/trace-model.json --out path/to/audit-summary.html

# 可选：DOORS CSV -> Doxygen 1.18+ 原生 @requirement catalogue（独立 .dox，纯注释）
PYTHONPATH=engine python3 -m traceweave_engine generate-doxygen-catalog \
  --snapshot path/to/LLR_Snapshot.doors.csv --out path/to/requirements.dox

# 可选：在已 build 的 v1 模型上接入 Google Test 测试追溯域（详见 §11）
PYTHONPATH=engine python3 -m traceweave_engine import-gtest \
  --workspace path/to/project --model path/to/trace-model.json \
  --out path/to/trace-model-with-tests.json --repo-key KEY --commit <40|64-hex> \
  --run report.xml manifest.json registered_tests.txt
PYTHONPATH=engine python3 -m traceweave_engine report-gtest \
  --model path/to/trace-model-with-tests.json --out path/to/gtest-report.md
```

也可以先 `cd engine`，然后直接用 `python3 -m traceweave_engine ...`；`python3 -m traceweave_engine.cli ...` 等价。若把 `engine/` 放进 `PYTHONPATH` 或复制到项目旁，程序在任意当前目录都可运行，不依赖仓库其他目录（catalog 的“与独立生成器逐字节一致”对比测试在外部脚本缺失时自动跳过）。

### 真实合成演示：ADM 大气数据监控器

演示工作区由其他角色维护在 `examples/air-data-monitor`，本引擎只读，不修改它。演示元数据（项目名、英文名、描述、基线、`snapshotDate` 等）在 `engine/demo/adm.traceweave.json`，作为外部 `--config` 传入：

```bash
cd engine
python3 -m traceweave_engine build \
  --workspace ../examples/air-data-monitor \
  --config demo/adm.traceweave.json \
  --out build/demo/trace-model.json --demo
python3 -m traceweave_engine verify --model build/demo/trace-model.json
python3 -m traceweave_engine export-csv --model build/demo/trace-model.json --out build/demo/trace-matrix.csv
python3 -m traceweave_engine export-html --model build/demo/trace-model.json --out build/demo/audit-summary.html
python3 -m traceweave_engine generate-doxygen-catalog \
  --snapshot ../examples/air-data-monitor/requirements/LLR_Snapshot.doors.csv \
  --out build/demo/doxygen/requirements.dox
```

实际交付的演示产物：

| 产物 | 路径 |
| --- | --- |
| canonical `traceweave/v1` 模型（`"demo": true`） | `engine/build/demo/trace-model.json` |
| 追溯矩阵 CSV（UTF-8 BOM，RFC 4180） | `engine/build/demo/trace-matrix.csv` |
| 离线自包含审计摘要 | `engine/build/demo/audit-summary.html` |
| Doxygen 原生 requirement catalogue | `engine/build/demo/doxygen/requirements.dox` |
| 演示项目元数据配置 | `engine/demo/adm.traceweave.json` |

真实运行结果为 `requirements=12, covered=10, gaps=2 (SSY-LLR-008/009), coveragePct=83.3, validLocations=14, orphanReferences=1 (SSY-LLR-099 @ adm_fault_count_clear), totalAnnotations=15, issues=1 (ORPHAN_REFERENCE)`。已将模型与 `examples/air-data-monitor/expected-trace.json` 逐项核对：12 条需求标题/顺序、13 个被标注声明的有效/孤立 ID 与数量、每个需求的代码文件与函数、缺口、孤立引用、项目/模块元数据、全部 15 个位置在 `codeContents` 中对应源码行均一致，差异为 0。`requirements.dox` 与 `doxygen/tools/doors_csv_to_requirement_catalog.py` 的实测产物逐字节相同（12 条 `@requirement` 声明，含缺口需求）。演示模型还包含全部 10 个扫描到的源码文件（`include/`、`src/`、`tests/` 下 `.c/.h`）的 `codeContents`。

`--demo` 只在显式给出时写入 `"demo": true`；默认产物不含该字段，也绝不从目录名、文件名或内容自动推断。

### 运行测试

```bash
# 在仓库根目录
python3 -m unittest discover -s engine/tests -v
# 或在 engine/ 内
python3 -m unittest discover -s tests -v
```

全部测试仅用标准库 `unittest`，fixtures 在临时目录内自包含生成，不依赖 `examples/`（与独立 doxygen-trace 生成器的逐字节对比测试在 `doxygen/tools/` 存在时额外执行；真实演示对照见 §1）。当前交付结果：**299 个测试全部通过**（`Ran 299 tests, OK`）。其中原 v1 引擎 117 个保持通过、红队对抗热修回归 23 个（`tests/test_redteam_regressions.py`，含语句误锚/CSV 注入/严格 JSON/二进制与符号链接边界/无写端 FIFO 与 socket 非阻塞）、GTest 测试追溯域 159 个（`test_gtest_scan.py` 44 + `test_gtest_xml.py` 63 + `test_gtest_domain.py` 32 + `test_gtest_cli.py` 20）。

---

## 2. CLI 参考

入口：`traceweave_engine.cli:main`（`__main__.py` 转发）。路径相对当前工作目录或 `--workspace` 解释。输出文件均为 UTF-8、通过同目录临时文件原子替换写入；`--out` 的父目录自动创建。退出码：`0` 成功；`1` 仅 `verify`/导出遇到不一致模型；`2` 参数、配置、输入不可读等错误。错误信息为单行 `error: ...` / `ERROR: ...`，不打印堆栈、不等待输入。

### `build`

```
python3 -m traceweave_engine build --workspace DIR --out FILE
    [--config FILE] [--name TEXT] [--description TEXT] [--baseline TEXT]
    [--id-pattern REGEX] [--demo] [--generated-at 2026-11-18T00:00:00Z]
```

- `--workspace DIR`：要扫描的项目目录（只读）；不存在/不是目录退出 2。默认 `project.name` 为目录名。
- `--out FILE`：canonical JSON 输出路径。
- `--config FILE`：显式 JSON 配置；省略时若 `<workspace>/traceweave.json` 存在则自动读取（见 §7）。
- `--name` / `--description` / `--baseline`：覆盖配置中的 `project` 字段。
- `--id-pattern REGEX`：覆盖需求 ID token 正则（默认 `SSY[-_][A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*`）。
- `--demo`：显式合成演示标记，只写顶层 `"demo": true`。
- `--generated-at`：可选的 ISO-8601 UTC 覆盖（如 `2026-11-18T00:00:00Z`），便于字节级可复现构建/测试；不传则用当前 UTC 秒。
- 文件级问题（非法 UTF-8、CSV 缺 ID 列、重复 ID、空标签、孤立引用等）**不会让 build 崩溃**：记录进 `issues` 与 `stats.issues`，其余有效输入继续产出。全新模型写出前会自检；若自检失败则退出 2 且不写输出。是否接受这些诊断由上游评审决定，build 的退出码不是“零告警”的保证。

### `verify --model FILE`

重新从主数组推导 `gaps`、`orphans`、全部 `stats` 与 ORPHAN_REFERENCE 诊断对应关系，而不是相信存储值。检查：顶层/各对象必需字段与类型、`schemaVersion`、UTC `generatedAt`、tool、来源文件相对 POSIX 路径与 SHA-256 格式、需求 ID 唯一、source 字段、每个位置的 uid 顺序/行号区间/status 与需求存在性一致、issues 的 id 顺序与对应关系、可选 `codeContents` 与代码文件集合一致、可选 `demo` 为布尔。若模型含有可选的 `tests`/`testCases`/`testRuns` 域，还重算并校验其全部派生值（`tests.projection`、`tests.requirementStates`、`tests.unmappedTemplates`、`tests.orphanVerificationLinks`、`tests.collection.status`、`stats.tests`）以及模板身份、实例联接键、运行证据与计数一致性（见 §11.4）。一致退出 0 打印 `OK: ...`；不一致退出 1，每条问题 `ERROR: <path>: ...`，末行 `FAILED: ...`；模型缺失/非 JSON 退出 2。`verify` 只验证模型自洽，不重读原始源码或核验哈希。

**严格 JSON / 数值拒绝**：`verify`、`export-csv`、`export-html`（以及 gtest CLI 共用 `modelio.load_model`）按 RFC 8259 严格解析模型：拒绝 `NaN`、`Infinity`、`-Infinity` 等非有限常量，溢出为无穷的浮点字面量（如 `1e999`），以及超过 4300 位十进制数字的整数；配置 `traceweave.json` 同样严格。此类输入退出 **2**（不是 1）、stderr 为 `error: ... not valid strict JSON: ...` 且绝不打印 traceback/不写输出。内存中直接调用 `verify_model` 时，`stats.coveragePct` 等数值字段为 `nan`/`±inf` 也作为非有限数拒绝（`math.isfinite`）；规范写出使用 `allow_nan=False`。

### `export-csv --model FILE --out FILE [--include-tests]`

先完整验证模型（不一致则退出 1，不写输出）。写 RFC 4180 CSV，UTF-8 带 BOM（中文标题在常见表格软件中可直接打开），行结束符 CRLF，原子写。表头（按顺序）：

`Requirement ID, Title, Module, Module Version, Coverage, Code Location Count, Code Files, Symbols, Code Locations, Evidence, UIDs, Source File, Source Row, Gap Reason`

- 每条**需求恰好一行**，按模型需求顺序；`Coverage` 为 `covered` / `gap`，`Code Location Count` 为有效（linked）位置数；缺口行的 `Gap Reason` 为 `no-code-anchor`。
- 多个代码位置不另起行：`Code Files` / `Symbols` / `Code Locations` / `Evidence` / `UIDs` 用 ` | ` 连接，**相同下标描述同一个位置**。`Code Locations` 形如 `src/adm_altitude.c:162`（文件:声明起始行 `anchorLine`）。要拿精确符号/行号映射请读 canonical JSON（用位置 `uid` 对应）。
- 标题/证据含逗号、引号、换行时由 CSV writer 按 RFC 4180 加引号/双写；直接按标准 CSV 解析，勿手工按 `|` 切分未解析的原始行。
- **CSV 公式注入防护（CWE-1236，默认开启，所有单元格）**：任何文本单元格若以 `=`、`+`、`-`、`@` 开头，或以 TAB/CR/LF 开头，或前导 ASCII 空白之后出现这些公式字符，都会在**展示层**前置一个单引号 `'`；原本以 `'` 开头的文本再前置一个 `'`（双写）以保证可明确逆转。例：标题 `=1+1` 在 CSV 中为 `'=1+1`，证据 `@satisfies SSY-LLR-001` 为 `'@satisfies SSY-LLR-001`，标题 `'foo` 为 `''foo`；模块/版本、符号、可选测试追加列等同样处理。还原函数（`traceweave_engine.exporters.restore_csv_cell`）是 `protect_csv_cell` 的精确逆：`''...` 去一个 `'`；若单引号后的剩余文本触发风险规则则去一个 `'`；其余原样。**canonical JSON 模型保持原文不变**，CSV 只是防表格公式执行的可逆展示编码；机器消费请优先读 JSON 或调用 `restore_csv_cell`。`export-html` 不使用该前缀（HTML 文本节点不会成为公式）。
- 孤立引用（orphan）不对应任何有效需求锚点，**不占需求行、不计覆盖**；它们完整保留在模型的 `orphans` / `issues` 与 HTML 审计摘要中。CSV 是面向需求评审的宽表，不是完整模型转储。
- 仅显式给 `--include-tests`（且模型带测试域）时，在原有 14 列**之后**追加 6 列 `Test Execution State, Test Run ID, Test Freshness, Expected Test Count, Linked Test Templates, Test Case Outcomes`（原列顺序/内容不变）；不加该开关时输出与无测试域模型逐字节相同。

### `export-html --model FILE --out FILE [--include-tests]`

先验证模型；写出完整独立 `<!DOCTYPE html>`（UTF-8）：项目/基线/生成时间、明确“覆盖 ≠ 验证”声明、统计卡、需求→代码表（文件:行、符号、证据、签名、区间）、缺口、孤立引用、issues、来源文件及 SHA-256。CSS 内联在 `<style>`，无脚本、无外链字体/图片、不加载任何外部资源；所有来自模型的文本均 HTML 转义，恶意标题不会变成标记。`demo: true` 时显示合成演示徽标。仅显式给 `--include-tests` 时，在“输入来源”之前额外插入**独立的“测试执行快照（独立域，仅执行事实）”**小节（每 LLR 执行状态、testRuns 摘要、测试域 issues 与“不等于验证充分”脚注）；不加开关时与原输出逐字节相同。

### `import-gtest` / `report-gtest`（可选 Google Test 域）

见 §11 的完整字段、状态映射与真实演示命令。

### `generate-doxygen-catalog --snapshot CSV --out FILE [--ids-only]`（可选附加能力）

见 §9。

---

## 3. 工作区扫描规则

`build --workspace DIR` 会递归只读遍历 `DIR`（**不跟随符号链接目录，也不跟随任何文件符号链接**，即使链接目标在工作区内）；文件用 `O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC` 打开，`fstat` 后只接受普通文件（FIFO/Unix socket/设备等非普通文件立即关闭 fd、记 `FILE_READ_ERROR` error 并跳过，**即使 FIFO 没有任何写端也绝不阻塞**）。跳过隐藏目录（任意以 `.` 开头）、`node_modules`、`dist`、`build`、`out`、`coverage`、`target`、`bin`、`obj`、`__pycache__`、`.venv`/`venv`、`.idea`、`.vscode`、`.cache`、`.tox` 等；`excludeDirs` 可再追加。路径一律输出为相对工作区的 POSIX `/` 形式。

| 输入 | 匹配规则 | 说明 |
| --- | --- | --- |
| DOORS 快照 | 任意位置文件名以 `.doors.csv` 结尾（大小写不敏感），按相对路径排序 | 可放 `requirements/LLR_Snapshot.doors.csv` 或任意子目录；只读，哈希对原始字节（含 BOM）计算 |
| 本地需求文档 | 相对路径以 `requirements/` 开头且以 `.md` 结尾，按相对路径排序 | 仅 Markdown 适配器入口；其他目录的 `.md` 不导入 |
| C/C++ 源码 | 默认后缀 `.c .h` → 语言 `c`；`.cc .cpp .cxx .hpp .hh .hxx` → `cpp`，按相对路径排序 | 可用 `codeExtensions` 改；其它后缀（如 `.txt`）忽略 |
| 二进制 | **全文件**（不是仅前 8192 字节）任一位置含 NUL，或不可打印控制字节占全文件比例 > 30% | 静默跳过：不列 `codeFiles`、不进 `codeContents`、不解析，不产生位置/需求；该规则同样适用于 `.doors.csv` 与 `requirements/**/*.md`（不列入 `sources`、不导入） |
| 非 UTF-8 | 源码/需求文件 UTF-8 解码失败 | 记 `INPUT_DECODE_ERROR`（error），跳过该文件；合法 UTF-8（中文等）正常读取 |
| 配置 | `<workspace>/traceweave.json` 或 `--config` | 普通 JSON 文件，不被当作需求/源码 |

UTF-8 BOM、CRLF、LF 均可。`codeContents` 保存去掉 BOM 后的完整解码文本并**保留原始换行符**（LF/CRLF）；扫描器内部将换行规范为 LF 计数，报告的行号是原文件 1-based 物理行号。

**需求导入顺序（稳定）**：先所有 `.doors.csv`（按相对文件路径字典序），每个文件内按首条有效行出现顺序；再所有 `requirements/**/*.md`（按路径字典序），每份内按标题出现顺序。不会按 ID 重排，因此模型需求顺序与受控快照的来源顺序一致。代码位置顺序：源码文件按相对路径字典序；文件内按注释出现顺序、标签出现顺序、ID token 出现顺序；`uid` 依此顺序为 `loc-0001`、`loc-0002`…（`loc-` + 至少 4 位十进制）。`orphans` 是 `codeLocations` 中 `status=="orphan"` 的子序列；`gaps` 按需求顺序。

---

## 4. 需求导入：DOORS CSV 与 Markdown

### 4.1 DOORS 风格 CSV（`*.doors.csv`）

约定表头 `ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified`。文件按 UTF-8（可带 BOM）解码，`csv.reader(strict=True)` 按 RFC 4180 解析：**引号内逗号、换行、`""` 转义双引号**都正确保留；CRLF/LF 均可。表头匹配忽略大小写、首尾空白、内部空白及 `_`/`-`（如 ` id `、`MODULE VERSION`、`Object_ID` 均可）；只需存在 `ID` 列，其余 8 个可选列缺失则对应值为 `""`。重复列名取首个。空行跳过，列数少于表头时缺失单元格为 `""`。

一行一条需求。`ID` 单元格去首尾空白后为空的行跳过并记 `MISSING_REQUIREMENT_ID`（warning）。`Title`/`Text` 等去首尾空白；`Absolute Number`、`Object ID` 一律是**字符串**并保留快照里的前导零（如 `"000102"` 不会变成 102），不尝试数值化。非 ID 列多余单元格忽略。缺失 `ID` 列、空文件、非法 CSV 记 error issue 且该快照无需求产出。

- **重复 ID**：保留全局首次出现（来源顺序见 §3），后续行/文件/文档中的同 ID 忽略，记 `DUPLICATE_REQUIREMENT_ID`（warning，带首次 `file:row`）。构建器统一处理跨 CSV 与跨 Markdown 的重复。
- **不符合配置模式但非空的快照 ID**：快照是受控权威，仍按原样导入（否则代码引用会被误报 orphan），记 `NONCONFORMING_REQUIREMENT_ID`（warning）提示约定不一致。代码侧只识别完整匹配配置模式的 ID token。
- `source.row` 是该 CSV 记录**起始物理行号**（表头通常为第 1 行，首条数据为 2；带引号内换行的记录跨越多个物理行，下一条记录的行号相应后移）。`sources.doorsSnapshots[].module` / `moduleVersion` 取该文件首个非空值；每条需求的 `source.module` / `moduleVersion` 取本行值。

`requirements[].source`（doors）字段：`kind:"doors"`, `module`, `moduleVersion`, `absoluteNumber`, `objectId`, `status`, `modified`, `file`, `row`。

### 4.2 Markdown 本地需求文档（`requirements/**/*.md`）

供脱离 DOORS 的团队/测试。规则：

- 仅 **ATX 标题**（最多 3 个前导空格 + 1–6 个 `#` + 空白）是候选；普通正文中出现的 ID 不算。Setext 下划线式标题不支持。
- 标题文本中出现的每个需求 ID token（默认模式，带标识符边界）各产生一条 LLR。示例：`## SSY-LLR-101 Freshness check`、`### \`SSY-LLR-102\` — Altitude`、`# [SSY-LLR-103] Third`。同标题多次出现同 ID 仅首个别名保留并记 `DUPLICATE_REQUIREMENT_ID`。
- `title`：标题去掉 ID 及其周边反引号/括号/分隔标点后的文本；为空则 `Untitled requirement`。
- `text`：标题之后到**下一个级别 ≤ 本标题级别的标题**（无论该标题是否含 ID）之前的原始 Markdown 行，去掉首尾空行。级别更深的子标题（`###` 属于 `##`）连同其下内容**归父需求正文**，原样保留（含 Markdown 标记）。所以更深层的含 ID 标题同时是独立 LLR，又作为父需求正文的一部分出现——请按文档结构使用。
- **围栏代码块**（至多 3 空格缩进的 ```` ``` ```` 或 `~~~`，长度≥3，闭合栅栏同字符且长度不短于开启，反引号栅栏 info 不得含反引号）里的伪标题一律不注册为需求；围栏块若位于某需求正文内则原样留在正文。
- CRLF/LF、UTF-8 BOM 支持；非法 UTF-8 记 `INPUT_DECODE_ERROR` error。`source.kind:"markdown"`，`file`、`row`=标题所在物理行；`module`, `moduleVersion`, `absoluteNumber`, `objectId`, `status`, `modified` 为 `""`（保持与 doors source 相同字段形状）。`sources.markdownDocuments` 列出实际解析的本地文档及 SHA-256（附加字段）。
- 只有 `requirements/` 下的 `.md` 参与；演示项目 `requirements/README.md` 等普通说明若不产生含 ID 标题则不会生成需求。

---

## 5. 源码标注约定与 C/C++ 扫描器

### 5.1 标注写法和取值

在**任何注释**内——Doxygen 文档块 `/** ... */`、`/*! ... */`、文档行 `/// ...`、`//! ...`，以及普通块 `/* ... */`、普通行 `// ...`——识别以下三个标签（**大小写敏感、小写**）：

| 写法 | 备注 |
| --- | --- |
| `@satisfies` | 主约定（用户口述 “at satisfies”） |
| `\satisfies` | Doxygen 反斜杠命令风格，注释原文为一个反斜杠 |
| `at satisfies` | 字面可读写法 |

标签的值是**该标签所在物理注释行**中标签之后、到下一个被识别标签（若有）或行尾的文本；块注释首尾装饰 `/**`、`*`、`*/` 和行注释 `///`/`//!`/`//` 前缀会先剥离。值里的需求 ID token（完整匹配配置模式、带边界）逐个生效；**空白、逗号、分号**均可分隔多个 ID，尾随句点/括号等不参与 ID。标签后没有合法 ID（空值、只有 `TBD`/`TODO`/无关文字等）→ 记 `EMPTY_SATISFIES` warning，不产生位置。值里已有合法 ID 时，夹带的其它普通文字被忽略、不另告警（因此不要写 “SSY-… is required” 以外可能被模式误识别的串）。**不支持把值续写到下一行**：每个标签的值仅限其物理行；多行请每行写一个完整标签。

一个注释块可有多行、多个标签；同一行也可写多个标签（前一个值在下一个标签处截止）。**每个 ID token 产生一个独立代码位置**（一个标签 `@satisfies A, B` 产生两个位置，每个 `requirementId` 分别为 A/B，`rawValue` 为各自的 ID token，`evidence` 规范化为 `<原标签> <ID>`，如 `@satisfies SSY-LLR-005`、`\satisfies SSY-LLR-001`、`at satisfies SSY-LLR-002`；`tag` 记录观察到的原标签拼写）。同一需求多处标注、同一注释块多标签、连续多个注释各带标签都各自保留；不做去重合并。

### 5.2 只处理真正的注释

扫描器手写字符级词法分析，而不是对全文套正则：

- 字符串 `"..."`、字符 `'...'`（含转义）、C++ 原始字符串 `R"delim(...)delim"`（含 `u8R` 等前缀）里的 `@satisfies`、`/*`、`//` **不会被当作注释或标注**，也不会让扫描器“吞掉”其后的真实代码/注释。C++ 用户定义字面量后缀、数字分隔符等按普通 token 处理。
- `//` 行注释到换行；`/* ... */` 块注释到最近 `*/`。块注释内的换行计入行号。未闭合块注释运行到 EOF，并记 `UNTERMINATED_COMMENT`（warning）。
- 每个块注释是一个逻辑注释组；物理上连续的若干行注释（上一条结束行的下一行就是下一条行注释）合并为一个逻辑组。`commentStartLine`/`commentEndLine` 是该逻辑组的首/末物理行（因此多行 `///` 文档组覆盖整组，而 `tagLine` 是该标签自己的行）。
- UTF-8 BOM 与 CRLF 见 §3。对源码自动检测 NUL/二进制并跳过；不尝试字符集猜测。

### 5.3 声明关联、符号与行号

一个含标签的逻辑注释组作为一个整体，关联到它**之后的下一个代码声明**：中间的空白、普通注释、其它带标签注释均跳过（多个注释组可同时锚到同一后续声明）。解析器在剥离注释和字面量后的 token 流上读取声明，支持：

- C/C++ 函数定义与原型（存储类/返回类型限定、指针返回、多行参数、`__attribute__`/`__declspec` 等属性、`noexcept`、`override`/`final`、`= 0`/`= default`、模板前缀、`->` 尾置返回、C++ `ns::Class::method` 限定名、构造/析构函数及成员初始化列表）；
- 变量/常量/数组声明（含多行 `{...}` 初始化器、函数指针变量）、`typedef`（含 `typedef struct {...} Alias;`、函数指针 typedef）；
- `struct`/`union`/`enum`/`class` 定义（标签写在定义前，symbol 取 tag 或别名）；
- `#define` 对象/函数宏（含反斜杠续行；标签需在 `#define` 前）；注释与声明之间夹着的 `#ifdef`/`#endif` 等非定义预处理行会跳过。

`codeLocations[]` 字段（均为 1-based 整数行号，除字符串外）：

| 字段 | 含义 |
| --- | --- |
| `uid` | `loc-NNNN`，按源码顺序确定性编号，模型内唯一 |
| `requirementId` / `rawValue` | 本位置对应的 ID token；`rawValue` 是该 token 的原始拼写（不包含同标签其它 ID） |
| `file` | 相对工作区 POSIX 路径，与 `codeFiles[].file`、`codeContents` 键一致 |
| `symbol` | 声明名（函数/变量/宏/类型别名等；C++ 限定函数含限定名，如 `Alert::update`） |
| `signature` | 该声明头部的规范化单行文本：源码从声明首 token 到声明符/参数列表结束，折叠空白，不含函数体 `{...}`、原型末尾 `;`、变量初始化 `= ...`、结构体 `{...}` 正文。例：`static int sample_anchor(int x)`、`int *table[MAX]`、`#define MAX(a, b) ((a) > (b) ? (a) : (b))` |
| `anchorLine` | 声明**起始 token** 所在行（如 `static int` 的 `static`；多行声明取首行），即代码锚点起始行 |
| `endLine` | 整个声明的末行：函数体闭合 `}` 所在行；原型/变量取末尾 `;` 行；宏取最后一个续行；结构体取 `};` 行 |
| `commentStartLine` / `commentEndLine` | 承载该标签的逻辑注释组的首/末行（块注释的开/闭界行或连续行注释组的首/末行） |
| `tag` | 观察到的标签拼写：`@satisfies`、`\satisfies` 或 `at satisfies` |
| `tagLine` | 标签本身所在物理行 |
| `evidence` | 规范化的 `<tag> <ID>`，适合列表/审计展示（如 `@satisfies SSY-LLR-003`） |
| `status` | `linked`（需求存在于已导入快照/文档）或 `orphan`（不存在） |

行号约束（`verify` 检查）：`commentStartLine ≤ tagLine ≤ commentEndLine ≤ anchorLine ≤ endLine`。

**声明前缀校验（防语句误锚，红队 RT-01 修复）**：标签后的 token 必须先按声明文法校验前缀，再接受符号，绝不是“ident 开头遇 `;` 就当变量/原型”。函数候选必须有合法返回类型前缀（内置类型关键字、用户类型名、限定名、指针/引用、`const`/`static`/`inline`/`virtual`/`auto`/`typedef` 等说明符、属性/`decltype(...)`/模板前缀、`extern "C"` 等）；无返回类型的空前缀只允许带类限定名的构造/析构函数定义（`Foo::Foo(...) {...}`、`Foo::~Foo() {...}`）。变量/typedef 候选必须有类型声明前缀（至少一个类型原子），指针声明只允许合法括号指针声明符语法。因此赋值（`x = 1;`、`x += 1;`）、自增（`x++;`、`++x;`）、成员/方法调用（`obj.reset();`、`p->next();`）、宏/函数调用（`LOG("hi");`、`helper();`）、标签（`retry:`）、三元/逗号/转换/控制流等普通语句全部返回“非声明”，产生 `UNATTACHED_ANNOTATION` warning、**不创建位置、不猜 symbol、不使需求 covered**。合法顶层函数/原型、全局变量/数组、函数指针变量、`typedef`/结构体/枚举、宏、C++ 限定方法/构造析构、模板与尾置返回保持可用；函数体内无歧义的局部声明（如 `int local;`、`const char *p;`、`auto v = f();`）也仍可锚定。

**已知歧义边界**：C 的经典 lexer-hack 使 `a * b;` / `a & b;` / `a && b;` 在纯 token 语法上既可能是“若 `a` 是 typedef 的指针/引用声明”，也可能是乘/位/逻辑表达式。本引擎不建跨翻译单元 typedef 符号表：在**文件作用域**这类完整符合声明文法的形态仍按声明解析；在**可执行函数体内**，没有显式说明符关键字/内置类型的指针式前缀（如 `a * b;`、`a && foo();`、`MyType *p;`）一律保守拒绝为 `UNATTACHED_ANNOTATION`，不会把语句变成覆盖；带显式关键字/内置类型的局部指针（`int *p;`、`const char *s;`、`static int *p;`、`struct Foo *p;`）仍正常锚定。这不是完整 C/C++ 编译器前端：不展开宏、不做重载解析/模板实例化、不解析任意宏生成声明；无法识别为声明时不杜撰符号。标注应写在声明之前；写在已声明成员同一行之后的 `///<` 属尾注释，不属于“块后的下一个声明”约定（可能被当作后续声明的标注或未附着，请避免）。不支持多行续写标签值。`UNATTACHED_ANNOTATION`、`EMPTY_SATISFIES` 不计入 `totalAnnotations`/`validLocations`/`orphanReferences`，但计入 `issues`。

> 现有真实演示的 15 个标签全部正确附着到对应函数声明；其中 `SSY-LLR-099` 所在函数真实存在但快照无此需求，因此它是 `orphan`，不是 linked。

---

## 6. Canonical JSON 契约（`traceweave/v1`）

UTF-8、无 BOM、两空格缩进、键顺序固定、末尾单个 LF。**除 `generatedAt` 外**相同输入（及配置）产生逐字节相同模型；相同固定 `--generated-at` 则整体逐字节相同。顶层键顺序：`schemaVersion`, `project`, `generatedAt`, `tool`, `sources`, `requirements`, `codeLocations`, `issues`, `gaps`, `orphans`, `stats`, `codeContents`，显式 `--demo` 时再附加 `demo: true`。

```jsonc
{
  "schemaVersion": "traceweave/v1",
  "project": { "name": "...", "description": "...", "baseline": "..." }, // 可带配置透传的 englishName/snapshotDate/... 扩展字段
  "generatedAt": "2026-11-18T00:00:00Z",       // ISO-8601 UTC，秒精度 ...Z
  "tool": { "name": "TraceWeave Engine", "version": "0.1.0" },
  "sources": {
    "doorsSnapshots": [{ "file": "requirements/LLR_Snapshot.doors.csv", "sha256": "…64 hex…", "module": "…", "moduleVersion": "…" }],
    "codeFiles": [{ "file": "src/x.c", "sha256": "…64 hex…", "language": "c" }],
    "markdownDocuments": [{ "file": "requirements/local.md", "sha256": "…64 hex…" }] // 附加字段，可为 []
  },
  "requirements": [{ "id": "SSY-LLR-001", "title": "…", "text": "…", "source": { /* 见 §4 */ } }],
  "codeLocations": [{ /* 14 个字段见 §5.3 */ }],
  "issues": [{ "id": "ISSUE-0001", "severity": "warning", "code": "ORPHAN_REFERENCE", "message": "…", "file": "src/x.c", "line": 12, "requirementId": "SSY-LLR-099" }],
  "gaps": [{ "requirementId": "SSY-LLR-008", "title": "…", "reason": "no-code-anchor" }],
  "orphans": [{ "requirementId": "SSY-LLR-099", "file": "src/x.c", "line": 12, "symbol": "…", "uid": "loc-0008", "evidence": "@satisfies SSY-LLR-099" }],
  "stats": { "requirements": 12, "covered": 10, "gaps": 2, "coveragePct": 83.3, "validLocations": 14, "orphanReferences": 1, "totalAnnotations": 15, "issues": 1 },
  "codeContents": { "src/x.c": "完整解码源码文本（保留原换行）" } // 附加字段：全部扫描到的源码文件，键与 codeFiles[].file 完全一致
  // "demo": true 仅显式 --demo 时出现
}
```

原契约字段名全部原样保留，没有重命名。相对原示例额外提供且可忽略的字段：顶层 `codeContents`（前端按真实源码行着色所需，所有扫描源码文件）、可选 `demo`、`sources.markdownDocuments`；`project` 可含配置透传元数据。`codeContents` 的键集合与 `sources.codeFiles[].file` 完全一致（含没有任何标注的源文件；不含被跳过的二进制/非 UTF-8 文件）。

**可选 GTest 测试追溯域（`import-gtest` 才产生）**：`schemaVersion` **仍为 `traceweave/v1`**，不新增 schema 版本字符串；仅在显式 `import-gtest` 时追加可选顶层键 `tests`、`testCases`、`testRuns`，并在 `stats` 内追加可选嵌套对象 `stats.tests`。默认 `build` 从不产生这些键，输出与旧契约逐字节相同（同一 `generatedAt`）。v1 的 `requirements` / `codeLocations` / `issues` / `gaps` / `orphans` / `sources` / 原有 `stats` 8 个字段完全不因测试域改变；缺这些键表示“未接入/未收集”，不等于 0 个测试或通过。字段、状态映射与验证规则见 §11。

### 6.1 `stats` 定义与自洽公式

| 字段 | 定义 |
| --- | --- |
| `requirements` | `len(requirements)`，已导入的**不同**需求条数（重复只留首个） |
| `covered` | 至少有一个 `status=="linked"` 代码位置的不同需求数（一个需求多处实现只算 1；`orphan` 不算） |
| `gaps` | `len(gaps) = requirements − covered`；`gaps` 按需求顺序列出未覆盖需求 `{requirementId,title,reason:"no-code-anchor"}`。仅有孤立引用的需求仍是缺口；`reason` 固定 `no-code-anchor` |
| `coveragePct` | `covered / requirements × 100`，十进制 **ROUND_HALF_UP 四舍五入到 1 位小数**的 JSON number；无需求时为 `0.0`。只是标注覆盖率，不是验证通过率 |
| `validLocations` | `codeLocations` 中 `status=="linked"` 的条数；一个标签值里逗号分隔的每个有效 ID 各算 1 个位置 |
| `orphanReferences` | `len(orphans)` = `status=="orphan"` 的位置数 |
| `totalAnnotations` | `len(codeLocations)` = `validLocations + orphanReferences`（成功锚定到声明的 ID 标注数；空标签/未附着标签不计，另见 §5.3） |
| `issues` | `len(issues)`（含 warning 与 error 级诊断） |

`issues` 排序稳定：按 `(file, line（无则 0）, 内部诊断类别顺序, 原始产生顺序)`，`id` 为排序后的 `ISSUE-0001` 起四位编号；`severity ∈ {info,warning,error}`；所有条都有 `id,severity,code,message,file,line,requirementId` 七个键，未知上下文为 `null`。`orphans[]` 按位置顺序，字段为 `requirementId,file,line(=tagLine),symbol,uid,evidence`。`gaps[]` 固定三键。`codeLocations.status` 由 `requirementId ∈ 已导入需求 ID 集合` 决定，`linked` 否则 `orphan`。`verify` 会从主数组重算以上全部并比对存储值。

### 6.2 诊断代码一览

| `code` | `severity` | 触发/含义 |
| --- | --- | --- |
| `ORPHAN_REFERENCE` | warning | 源码注释引用某需求 ID，但所有需求来源均无此 ID；每个 orphan 位置一条，与 `orphans` 一一对应 |
| `EMPTY_SATISFIES` | warning | 识别到满足标签但其行内值无合法 ID token（空、`TBD` 等）；不产生位置 |
| `UNATTACHED_ANNOTATION` | warning | 标签有合法 ID token，但后面没有可识别的代码声明；不产生位置 |
| `DUPLICATE_REQUIREMENT_ID` | warning | CSV 行/标题出现已导入过的 ID；保留首次，忽略后来者（含跨来源） |
| `MISSING_REQUIREMENT_ID` | warning | CSV 数据行（去空白后）无 ID，跳过该行 |
| `NONCONFORMING_REQUIREMENT_ID` | warning | CSV 有非空 ID 但不完整匹配当前配置模式；按快照权威原样导入 |
| `UNTERMINATED_COMMENT` | warning | 块注释未闭合运行到 EOF（仍按注释内容解析标签） |
| `MISSING_ID_COLUMN` | error | CSV 无 `ID` 列、空文件或缺表头；该快照无产出 |
| `INVALID_CSV` | error | 引号等 CSV 语法错误；该文件在此前的行之后停止导入 |
| `INPUT_DECODE_ERROR` | error | CSV/Markdown/源码不是合法 UTF-8，或对应文件无法解码；跳过该文件 |
| `FILE_READ_ERROR` | error | 遍历到的候选文件读取失败；跳过 |

build 的退出码不把 warning 当失败；请消费 `stats.issues`/`issues` 并在评审中处理 error 与 warning。`verify` 只检查模型一致性，不会因存在 issues 而失败。

---

## 7. 配置（可选 `traceweave.json` / `--config`）

显式 `--config FILE` 优先；否则若 `<workspace>/traceweave.json` 存在自动读取。UTF-8（可带 BOM）JSON 对象，未知键报错（避免拼错 `idPattern` 悄悄退回默认值）。**CLI 的 `--name/--description/--baseline/--id-pattern` 覆盖配置文件**。

```json
{
  "name": "ADM 大气数据监控器（合成演示）",
  "description": "…",
  "baseline": "ADM-SYNTHETIC-1.0",
  "idPattern": "SSY[-_][A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*",
  "codeExtensions": [".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".hxx"],
  "excludeDirs": ["vendor_generated"],
  "project": {
    "englishName": "Air Data Monitor — Synthetic Demo",
    "snapshotDate": "2026-11-18",
    "id": "adm-air-data-monitor",
    "targetStandardProfile": "DO-178C Level C 风格（合成演示，不主张符合性或认证）"
  }
}
```

- 顶层 `name`/`description`/`baseline` → `model.project` 同名字段；缺省 `name` 用工作区目录名，`description`/`baseline` 为 `""`。
- `idPattern`：需求 ID token 正则（Python `re` 语法），默认为文首模式。用于 Markdown 标题、注释标签值提取。CSV 的非空 ID 不因不匹配而拒绝（见 §4.1）。同名捕获组不必要，整个匹配为 ID。
- `codeExtensions`：后缀数组（`.c`/`.h`/`.inc` → `c`，其它未知 → `cpp`）或对象 `{".foo":"language"}`；给出时替换默认集合，至少一项。后缀不区分大小写。
- `excludeDirs`：额外跳过的目录名数组（纯目录名，不含 `/`）。
- `project`（可选对象）：任意项目元数据。`name`/`description`/`baseline` 可写在这里（顶层同名键优先）；其它字符串/数字/布尔/null/字符串数组键（如 `englishName`、`snapshotDate`、`id`、`targetStandardProfile`）**原样透传**到 `model.project`，不改变契约核心字段。引擎不解释这些扩展字段。
- 所有典型错误（不存在的显式配置文件、非法 JSON/UTF-8、类型不符、非法正则、未知键）都是清晰 `error: ...` 退出 2，不产生输出。

演示元数据 `engine/demo/adm.traceweave.json` 即此格式；放在 `engine/demo` 而非示例目录，以保持 `examples/` 由原角色只读所有。

---

## 8. 测试与质量证据

```
python3 -m unittest discover -s engine/tests -v
```

交付结果：**Ran 299 tests … OK**（全部 stdlib `unittest`；约 0.6 秒）。测试文件：

| 文件 | 关注点 |
| --- | --- |
| `tests/test_requirements.py` | CSV/BOM/CRLF/大小写空格表头/缺可选列/前导零/RFC4180 逗号换行双引号/空记录/缺 ID 列/非法 UTF-8/非法引号/重复；Markdown 标题、子标题归正文、围栏伪标题、代码装饰、重复、BOM/CRLF |
| `tests/test_scanner.py` | 多行文档块、空格/逗号/分号多 ID、三种标签拼写、同一行多标签、`///` 组跨行、`/*!` `//!` 普通块行注释、字符串/字符/RAW 伪标签、CRLF+BOM、空标签 issue、未知 orphan、同需求多处、跳过中间注释、未附着；声明读取器对函数/原型/变量/数组/typedef/struct/enum/class/宏/属性/模板/C++ 限定名/构造析构/尾置返回等 |
| `tests/test_build_model.py` | 契约键序与类型、SHA-256 原始字节、`codeContents`、稳定来源排序、两次构建逐字节一致、`--demo` 仅显式、排除目录/二进制/后缀、非法 UTF-8、缺列、重复、issue 排序、覆盖数学半入舍入 |
| `tests/test_verify.py` | 新鲜/可选模型通过；对 header、sources、requirements、位置、行号、统计、gaps、orphans、issues、codeContents、demo 逐类篡改均被拒绝并给出原因；对每个模型路径做错误类型替换/删键模糊测试共千余例，`verify` 始终返回错误列表而不抛异常 |
| `tests/test_cli_exports.py` | CLI build 真实写文件并 verify、可复现、`--demo`、CLI 覆盖、自动/外部配置与 project 透传、错误路径无 traceback/无残留输出、`--help/--version`；verify 退出码；CSV 行列/多位置并行拆分/BOM/引号换行/缺口；HTML 转义 XSS/无脚本无外链/声明；配置非法值 |
| `tests/test_catalog.py` | `@requirement` 全量含缺口、排序确定性、标题白名单与正文转义（@/\\/HTML/命令注入）、ids-only、BOM、空/坏 CSV/非法/重复/大小写冲突/控制字符拒绝、CLI 原子无残留、与独立 `doxygen/tools` 生成器逐字节一致性 |
| `tests/test_redteam_regressions.py`（23） | 红队对抗热修：6 个原始 exploit + 扩展普通语句 corpus（赋值/复合赋值/自增/成员与指针调用/macro 调用/标签/三元/强制转换/控制流/逻辑与乘法歧义等）绝不成锚点、合法声明与无歧义局部声明仍 linked；CSV 公式单元格 `protect/restore` 可逆与危险模型导出；严格 JSON NaN/Infinity/1e999/超长整数 CLI 退出 2 无 traceback 不写输出、内存非有限数 verify 拒绝；NUL 在第 8193 字节后仍整文件跳过、控制字节占比全文件判定、长空白无 NUL 仍扫描、快照/Markdown 同样跳过；文件/目录符号链接（含指向工作区外机密）绝不读入 `sources`/`codeContents`/`codeLocations`；无写端 FIFO 子进程两次构建快速返回且 `FILE_READ_ERROR`/不泄露内容/regular 文件仍 linked；AF_UNIX socket 特殊文件非阻塞拒绝 |
| `tests/test_gtest_scan.py`（44） | 真实合成夹具 8 模板/7 标注、TEST/TEST_F/TEST_P、`@verifies` 与 `\verifies`、括号说明、malformed 不拆猜、重复标注折叠、普通注释/字符串/RAW 字符串忽略、未附着、空白/空行/多行宏头、CRLF/BOM、重复模板名、超大/非 UTF-8/NUL、目录穿越/绝对路径/符号链接逃逸、多目录去重 |
| `tests/test_gtest_xml.py`（63） | 真实四运行 XML（basic/filtered/repeat/disabled_enabled）全部解析与导入；`<failure>` 优先于 `completed`、skipped/disabled/notrun/error；根计数/重复 fullName/缺 status/未知 result/DTD/畸形 XML；manifest 必填字段、commit/binarySha/xmlSha 格式与哈希、filter 与 `--gtest_filter` 一致、repeat 解析、exitCode 与结果矛盾、路径安全、大小上限；原始 failure/skip 文本绝不进入规范结果；repeat=2 只保留一条 |
| `tests/test_gtest_domain.py`（32） | 真实数据对账与 per-LLR 投影（`all_passed/failed/incomplete/no_tests/notrun/stale`）、模板↔实例 TEST_P 参数映射、9 实例不被 4 次运行重复、多二进制按 `(binarySha256, fullName)` 联接、未知 LLR orphan、注册无源码/源码无实例/结果不在注册清单/模板歧义/注册清单冲突、重复 runId、无 accepted run、v1 统计/数组不变、verify 对测试域逐字段篡改与错误类型/删键模糊测试不抛异常、Markdown 报告 |
| `tests/test_gtest_cli.py`（20） | `import-gtest`/`report-gtest`/`verify`/`export-csv --include-tests`/`export-html --include-tests` 真实 CLI；退出码 0/1/2 与无残留输出；默认导出逐字节不变、追加列/独立小节；真实 subprocess 入口校验；`engine/build/gtest-demo/trace-model.json` 可从 `engine/demo/gtest` 逐字节复现 |

测试在 `tempfile.TemporaryDirectory` 中现造工作区或复制 `engine/demo/gtest/workspace`，不写 `examples/`，不访问网络。GTest 测试使用 `engine/demo/gtest/input` 内原样复制的四份真实 GTest 1.18.0 本地运行 XML/manifest/注册清单。`verify` 对自己刚构建的模型先做自检；真实演示另以 `expected-trace.json` 逐项人工对照（见 §1）。当前数字：**299 = 117（原 v1）+ 23（`test_redteam_regressions.py`）+ 159（GTest 域：44+63+32+20）**。

### 8.1 红队对抗热修结论（2026-12-17）

独立红队基线报告后完成并已回归的修复：

1. **HIGH RT-01 普通语句误锚（已关闭）**：`cscan.py` 增加声明前缀文法校验 + 函数体内歧义指针式前缀保守拒绝。`x = 1;`、`x++;`、`obj.reset();`、`LOG("hi");`、`helper();`、`retry:` 及其扩展语句 corpus 均 `UNATTACHED_ANNOTATION`、`codeLocations=[]`、被误标需求保持 gap；合法声明/无歧义局部声明不受影响。真实演示 15 标注重跑仍精确匹配。
2. **MEDIUM CSV 公式注入（已修复，默认安全）**：导出所有文本单元格按 §2 `export-csv` 的可逆规则处理，模型 JSON 不变。
3. **MEDIUM verify 非有限数/超长整数（已修复）**：严格 JSON 解析拒绝 NaN/Infinity/溢出浮点/超 4300 位整数，CLI 退出 2、无 traceback、无输出残留；内存 `verify_model` 拒绝 nan/inf。
4. **LOW NUL 全文件与文件符号链接（已修复）**：全文件 NUL/控制比例检测覆盖 code/doors/Markdown；不跟随文件或目录符号链接，`O_NOFOLLOW` + 仅普通文件，工作区外目标不会进入 `sources`/`codeContents`/`codeLocations`。
5. **LOW RT-08 无写端 FIFO 阻塞（已修复）**：`_read_bytes` 的 `os.open` 增加 `O_NONBLOCK`（与 `O_NOFOLLOW`、`O_CLOEXEC` 组合）；无写端 FIFO 立即打开成功后被 `fstat` 判为非普通文件，关闭 fd 并产生 `FILE_READ_ERROR`（error）跳过，不阻塞、不读取任何字节、不写入 `codeFiles`/`codeContents`。Unix socket/设备等非普通文件同样不阻塞拒绝；普通文件读取/模型逐字节行为不变。

回归全部位于 `tests/test_redteam_regressions.py`（23 tests）；其余原 117、GTest 159 测试保持通过。红队独立复测以新只读副本为准。

---

## 9. Doxygen 1.18+ 原生 `@requirement` catalogue（可选附加能力）

当团队只有源码里的 `@satisfies` 而没有在源码写 `@requirement` 时，Doxygen 1.18 的原生 requirement 关联需要独立的 `@requirement` 声明。`generate-doxygen-catalog` 从**同一份 DOORS 快照**生成独立 `.dox`（纯 `///` 注释块，无 C 代码/可执行声明），**包含每条 LLR（包括无标注的 gaps）**，不修改业务源码、不回写快照。

```
python3 -m traceweave_engine generate-doxygen-catalog --snapshot <*.doors.csv> --out <file.dox> [--ids-only]
```

输出格式与 `doxygen/tools/doors_csv_to_requirement_catalog.py`（doxygen-trace 用 Doxygen 1.18.0 实测验证）**逐字节一致**：

```doxygen
// SSY TraceWeave generated requirement catalog - DO NOT HAND EDIT.
// Requirements: 12. Regenerate from the controlled DOORS CSV snapshot.
// File extension is .dox. Doxygen 1.18+ must parse this as documentation input.

/// @requirement SSY-LLR-001 (Plain title)
///
/// Escaped detailed body line 1
/// Escaped detailed body line 2
```

- 每条需求一个连续 `///` 块，块间空行；所有行确定性按 `(ID.casefold(), ID)` 排序（SQL 标识符式大小写折叠冲突会在校验时拒绝）。
- 标题仅含 Unicode 字母数字、空格及 `.,:;_-+/#'` 白名单时写进原生 `(title)` 槽；否则只写 `/// @requirement ID`，把 `/// Title: <转义标题>` 放到正文首段（Doxygen 会在 `(title)` 里二次解析 markup/命令，不能直接塞任意标题）。
- 正文逐行 `/// ` 前缀；先 `&`→`&amp;`, `<`→`&lt;`, `>`→`&gt;`，再 `@`→`@@`、每个 `\`→`\\`，使 `@requirement ROGUE`、`\endverbatim`、`<script>` 等只显示为文字，不成为命令/标签。（Doxygen XML 的展示副本对 `*/` 可能多插 U+200D；它是展示文本，不是原 CSV 字节原文。行注释不会因 `*/` 提前闭合。）
- `--ids-only` 只输出 `@requirement ID` 声明，省略标题和正文（适合只建立关系到原生图）。
- 校验 fail-closed：空文件/空表头/仅表头无需求/表头非精确九列（UTF-8 或带 BOM 可）/行宽不符/CSV 引号错 → 退出 2。ID 实际按 Doxygen 原生锚点安全规则 `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$` 校验：空、前后/内部空白、非 ASCII 或非法字符、过长 → 退出 2 并报行号与原因。重复 ID（含大小写折叠冲突）→ 退出 2。Title/Text 中除 `\n\r\t` 外的 NUL/控制字符 → 退出 2。任何失败**不写/不覆盖输出**；输入与输出必须不同文件，输出后缀必须 `.dox`。成功退出 0 打印 `generated N requirement declarations -> <path>`。
- 真实演示生成物：`engine/build/demo/doxygen/requirements.dox`（12 条声明，含 gaps 008/009），与 doxygen-trace 的独立生成器同输入产物 `cmp` 相同、SHA-256 均为 `24d237e7af45880a58bf82626f05a05b12e321f1547c487f27d51580007a073f`（对应 2026-11-18 定稿的演示快照，原始字节 SHA-256 `d35269af685fce1cca621961abe9a93038356a34fd22467949d940bea75fe990`）。Doxygen 实测的原生关系 `<satisfies>/<requirement refid=…>` 与 `requirements.xml` 的 `satisfiedby` 证明由 doxygen-trace 的 lab 报告给出；本引擎只负责生成已验证格式的 catalogue。

说明：该子命令的 `.dox` 格式校验沿用 Doxygen 1.18.0 已实测的精确九列表头/ASCII ID 规则（与独立生成器一致），不改变 `build` 对 DOORS 快照较宽容的导入规则。它不依赖 Doxygen 二进制即可生成产物；实际跑 Doxygen 解析由 `doxygen/**` 工具/报告负责。

---

## 10. 非目标与已知边界

- 不是 DOORS 客户端：不连接、不修改、不回写、不声称实时同步；只导入离线 CSV 快照。Markdown 是本地替代适配器。
- 不是验证/审定工具：coverage 仅为标注覆盖；`verify` 只做模型自洽，不是对需求的正确性证明。
- 不是完整 C/C++ 编译器前端：支持 §5.3 的常见声明形态，但宏展开、条件编译语义、重载、宏生成声明等不在保证内；普通语句/赋值/调用/标签前标注明确产生 `UNATTACHED_ANNOTATION`，不创建位置、不杜撰符号。函数体内歧义指针式语句（`a * b;` 且无显式类型/说明符关键字）保守拒绝；文件作用域语法合法声明仍可附着。无法精确提取时宁可不产生位置。
- 标签拼写大小写敏感；不支持标签值跨行续写；不把 `///<` 尾注释当成“前一个声明”的标注；非 UTF-8 编码（UTF-16 等）不猜；任一 NUL 或全文件控制字节比例 >30% 的二进制（包括快照/Markdown/源码）整文件跳过；符号链接（文件或目录）一律不跟随。非普通文件（无写端 FIFO、Unix socket、设备、目录占名等）以 `O_NONBLOCK` 打开后由 `fstat` 拒绝，记 `FILE_READ_ERROR` error 并跳过，不阻塞；`FILE_READ_ERROR` 作为普通 error issue 进入 `issues`/`stats.issues`，build 仍可产出其余有效内容。
- CSV 是防公式执行的展示编码：以公式触发字符/前导 TAB/CR/LF/空白后公式字符开头的单元格及以 `'` 开头的单元格会被保护；原文以 canonical JSON 为准，可用 `exporters.restore_csv_cell` 精确还原。`verify` 严格 JSON 最多接受 4300 位整数，超出视为无效输入（退出 2）。
- 需求 ID 正则可由用户改；默认 `SSY-…`。CSV ID 是快照权威，非空但不符合模式的仍导入并告警。
- Doxygen catalogue 只召回快照已声明的 LLR（含缺口），不编造源码中没有的 `@satisfies` 关系；原生关系验证见 doxygen-trace 报告。
- 本引擎不修改 `docs/`、`web/`、`examples/`、`doxygen/`；实现/测试/演示产物全部位于 `engine/`。

---

## 11. 可选 Google Test 测试追溯域（`import-gtest`）

> **定位与边界**：这是 `traceweave_engine` 内的可选**离线**测试追溯域，把已验收的 GTest 研究原型（`research/gtest`）接入 canonical 模型/CLI/verify/导出。它不是 GTest 的追溯功能（GTest 本身不解析 `@verifies`，本引擎也不执行测试）；`all_passed` 等只是**某次运行的执行事实**，绝不表示 LLR 已验证、验证充分、独立验证完成、合规或适航批准。所有 `@verifies` 关系当前都是 `reviewStatus: "candidate"` / `mappingStatus: "candidate-unapproved"` 的候选声明，没有批准/评审工作流。

### 11.1 关系模型与数据流

```
LLR 快照（v1 requirements）
   ▲  @verifies/\verifies（仅文档注释紧邻 TEST/TEST_F/TEST_P 宏）→ tests.sourceTemplates[].verifies
testSources --scan--> templates --┐
--gtest_list_tests --parse--> registered instances --reconcile--> testCases (binarySha256, fullName, templateKey)
GTest XML + CI run manifest --strict import--> testRuns[].results[]（passed/failed/skipped/disabled/notrun/error）
   └─ 选一个 accepted run（显式 --primary-run 或 startedAt 最新）→ tests.projection + tests.requirementStates
```

- 三层对象按 `docs/proposal/05-test-traceability.md` §5.1 与 `docs/proposal/03-architecture.md` §9.2 的建议命名：`tests` 放**源模板/注解/收集元数据/派生投影**；`testCases` 放**精确二进制注册实例**；`testRuns` 放**每次运行的原始证据摘要与逐实例结果**。`tests.verificationCases` 仅保留空数组 + `collection.verificationCases: "not_collected"`（受控测试规格导入未实现，不能把空数组当成“没有已批准用例”）。
- `tests` ↔ `testCases`：`testCases[].templateKey` 指向 `tests.sourceTemplates[].templateKey`；`tests.sourceTemplates` 与 `testCases` 按确定性顺序输出。
- `testCases` ↔ `testRuns`：**联接键必须是 `(binarySha256, fullName)`**；`testRuns[].binding.binarySha256` 与 `testRuns[].results[].binarySha256`、`testCases[].binarySha256` 用同一 `sha256:<64hex>` 字符串。不同二进制的同名 `Suite.Name` 不会串。
- `templateKey = "twtc_" + sha256("tw.gtest-template/1\0" + repoKey + "\0" + file + "\0" + suite + "\0" + name)[:24]`：**平台替代身份**，不是权威发放的 `verificationCaseId`；会随路径/suite/name 改名而变。`gtestName`（非 TEST_P 为 `Suite.Name`，TEST_P 为 null）、`parameterized`、`kind`（固定 `"unspecified"`，类别只能来自受控测试设计，不由源码猜测）、`mappingStatus`（固定 `"candidate-unapproved"`）、`scanner`、`sourceSha256`。
- 散列格式：canonical 测试域的 `binarySha256` / `sourceSha256` / `xmlSha256` / `stdoutSha256` / `failureMessageDigests[]` 均为 **`sha256:<64 位小写 hex>`**；输入 manifest 的 `binarySha256` / `xmlSha256` / `commit` 沿用研究夹具格式：`binarySha256`/`xmlSha256` 为**裸 64 位小写 hex**，`commit` 为 40 或 64 位小写 hex（拒绝短哈希/大写）。`tests.sourceFiles[].sha256` 是裸 64 位 hex（与 v1 `sources.codeFiles[].sha256` 一致）。

### 11.2 Canonical 字段（全部为可选；`import-gtest` 输出）

顶层键顺序：v1 的既有键顺序不变；`stats` 的 8 个原字段后追加 `tests`；然后追加 `tests`、`testCases`、`testRuns`（原模型若有 `demo:true` 保持在最后）。`schemaVersion` 仍为 `traceweave/v1`。

```jsonc
"stats": { /* 原 8 个字段原样，值不受测试域影响 */,
  "tests": { "collectionStatus": "complete|partial", "templates": 8, "annotatedTemplates": 7, "unmappedTemplates": 1,
             "registeredInstances": 9, "mappedInstances": 9, "runs": 4, "acceptedRuns": 4, "rejectedRuns": 0,
             "orphanVerificationLinks": 0,
             "requirementStates": {"all_passed":3,"failed":1,"error":0,"incomplete":1,"notrun":0,"no_tests":1,"stale":0},
             "issues": 1 } },
"tests": {
  "collection": { "status": "complete|partial", "snapshotId": "…|null", "repoKey": "…", "commit": "<40|64 hex>",
                  "collectedAt": "2026-12-17T00:00:00Z", "scope": "…", "verificationCases": "not_collected" },
  "sourceFiles": [{"file":"tests/gtest/sample_tests.cpp","sha256":"<裸64hex>","bytes":3072}],
  "sourceTemplates": [{
    "templateKey":"twtc_…24hex", "registration":"TEST|TEST_F|TEST_P", "suite":"AltitudeTest", "name":"StepWithinRange",
    "gtestName":"AltitudeTest.StepWithinRange|TEST_P 为 null", "parameterized":false, "kind":"unspecified",
    "file":"tests/gtest/sample_tests.cpp", "line":17, "sourceSha256":"sha256:<64hex>", "scanner":"traceweave_engine.gtest.scan/1.0.0",
    "mappingStatus":"candidate-unapproved",
    "verifies":[{"requirementId":"SSY-LLR-003","raw":"@verifies SSY-LLR-003","line":16,"tag":"@verifies|\\verifies",
                 "reviewStatus":"candidate","source":"sourceAnnotation","verificationCaseRefs":[]}],
    "requirementIds":["SSY-LLR-003"] }],
  "verificationCases": [],
  "unmappedTemplates": [{"templateKey":"twtc_…","reason":"no_verifies_annotation"}],
  "orphanVerificationLinks": [{"requirementId":"SSY-LLR-999","templateKey":"twtc_…","file":"…","line":1}], // 未知 LLR，显式保留、不计入任何 LLR
  "projection": {"status":"available|no_accepted_run","selectedRunId":"…|null",
                 "selectionRule":"explicit-primary-run|latest-startedAt-among-accepted|none","freshness":"current|stale|null",
                 "meaning":"GTest execution facts only: all_passed means every expected registered instance passed in the selected run; it is not verification sufficiency, approval or certification."},
  "requirementStates": [{ "requirementId":"SSY-LLR-003", "executionState":"…", "expectedCount":4, "linkedTemplateKeys":["twtc_…"],
                          "runId":"…", "freshness":"current|stale",
                          "cases":[{"fullName":"…","templateKey":"twtc_…","outcome":"passed|failed|skipped|disabled|notrun|error",
                                    "observedInXml":true,"durationSeconds":0.0}] }],
  "issues": [{"code":"TW-…","severity":"warning|error","message":"…","subject":{…}}] // subject 可选
},
"testCases": [{ "binarySha256":"sha256:…", "fullName":"BoundaryValues/ParamAltitude.ClampHonorsBoundaries/Bound0",
                "suite":"BoundaryValues/ParamAltitude", "name":"ClampHonorsBoundaries/Bound0", "valueParam":"0|null",
                "templateKey":"twtc_…|null", "registration":"TEST|TEST_F|TEST_P|null", "listComment":"GetParam() = 0|null" }],
"testRuns": [{
  "runId":"research-fixture-basic_run-20261217", "accepted":true,
  "binding":{"repoKey":"…","commit":"<40|64hex>","binarySha256":"sha256:…","sourceSnapshotId":"…|null","freshness":"current|stale|unknown"},
  "framework":{"name":"GoogleTest","version":"1.18.0"}, "compiler":"…", "command":["…"],
  "filter":"AltitudeTest.*|null", "repeat":2, "exitCode":1,
  "startedAt":"2026-12-17T02:18:57.577Z", "finishedAt":"…|null",
  "rawEvidence":{"xmlPath":"relative/path.xml|null","xmlSha256":"sha256:…","stdoutSha256":"sha256:…|null","sizeBytes":3674},
  "results":[{"binarySha256":"sha256:…","fullName":"…","outcome":"failed","durationSeconds":0.0,"failureCount":1,
              "failureMessageDigests":["sha256:…"],"compatibilityWarnings":[]}],
  "summary":{"passed":6,"failed":1,"skipped":1,"disabled":1,"notrun":0,"error":0,"testcaseEntriesInXml":9,"compatibilityWarnings":[]},
  "issues":[] }] // 被拒运行 accepted=false: results=[]、summary=null、至少一条 error issue；永远不生成需求执行状态
```

字段语义要点：

- `tests.collection.status`：有任一 `tests.issues[].severity=="error"`（扫描/对账/孤儿验证声明等）则 `partial`，否则 `complete`。`tests.issues` **不含**各运行的 issues；运行级问题在各 `testRuns[].issues`。
- `tests.sourceFiles` 是扫描到的 GTest 候选源（`.c/.cc/.cpp/.cxx/.h/.hh/.hpp/.hxx`，跳过隐藏/构建目录、符号链接、二进制/非法 UTF-8 以 issue 记录）；模板 `sourceSha256` 必须等于对应文件哈希。
- `testRuns` 按 `(startedAt, runId)` 排序；`testCases` 按 `(binarySha256, fullName)`；`sourceTemplates` 按 `(file, line, suite, name, templateKey)`；`tests.sourceFiles` 按 `file`。全部确定性；同一输入与 `--generated-at` 输出逐字节相同。
- `rawEvidence.stdoutSha256` 仅取 manifest `logRef.sha256`（若为 `sha256:<64hex>`）；不读取 stdout 原文。`xmlPath` / `logRef.path` 必须是安全的相对 POSIX 路径，否则 `TW-RUN-PATH-UNSAFE` 拒绝且不复制。
- **原始失败/跳过消息永不进入规范结果**：`results[].failureMessageDigests[]` 只保留 `<failure>` 的 message（缺失时用元素文本）的 SHA-256 摘要；`failureCount`=该 testcase 的 `<failure>` 子节点数；`durationSeconds` 来自 `time`（非有限/负数→null + warning）。不保留 `<failure>`/`<skipped>` 文本、`type`、绝对源文件路径。issue 消息也不嵌入原始失败文本。哈希不是脱敏（低熵秘密仍可字典猜测），原始日志的访问控制/保留期不在本实现范围。

### 11.3 状态映射（仅执行事实）

**单实例 outcome（`testRuns[].results[].outcome`）**，严格看子节点，不能只看 `status/result`：

| outcome | GTest XML 形状 | 说明 |
| --- | --- | --- |
| `failed` | 有 `<failure>` 子节点（即使 `status="run" result="completed"`） | 真实失败断言 `result` 仍是 completed，必须优先看 `<failure>` |
| `error` | 有 `<error>` 子节点，或缺 `status`/未知 `status`/未知 `result`/`status=notrun` 但 `result` 非 `suppressed`/重复 fullName 被毒化 | 证据异常；`accepted` 时不应出现（错误 issue 会拒绝整次运行） |
| `skipped` | 有 `<skipped>` 子节点或 `result="skipped"` | 运行时跳过，不是通过 |
| `disabled` | `status="notrun" result="suppressed"` 且 name/classname 含 GTest `DISABLED_` 约定 | 静态禁用；`--gtest_also_run_disabled_tests` 后真实执行并能成 `passed` |
| `notrun` | `status="notrun" result="suppressed"` 且非 DISABLED_ 命名 | 未运行 |
| `passed` | `status="run" result="completed"` 且无 failure/error/skipped（旧版无 `result` 的 `run` 可兼容为 passed 并带 `compatibilityWarnings: ["legacy_run_without_result"]`） | 仅该实例在该次 XML 中通过 |

**每 LLR `tests.requirementStates[].executionState`**（基于所选 accepted run；期望集合=该 run 的 binary 上、模板 `requirementIds` 含该 LLR 的**全部已注册实例** `testCases`，不是只看 XML 出现项）：

| executionState | 判定（按优先级） |
| --- | --- |
| `no_tests` | 期望实例数为 0（无有效 `@verifies` 关系的已注册实例）——只表示“未发现已关联测试（不等于未验证）” |
| `failed` | 任一期望实例 outcome 为 `failed`（即使其它 passed） |
| `error` | 否则任一期望实例 outcome 为 `error` |
| `all_passed` | 全部期望实例都在所选 XML 中观测到且均为 `passed`（**“本次运行：全部已注册相关测试通过”，不是已验证**） |
| `notrun` | 全部期望实例均未出现在 XML（过滤/未选/无条目），outcome 统一记 `notrun`、`observedInXml=false` |
| `incomplete` | 其余混合：passed + skipped/disabled/notrun，或全为 skipped/disabled |
| `stale` | 所选 run 的 `binding.commit` 与 `tests.collection.commit` 不一致时，上述非 `no_tests` 状态被保守改为 `stale`（不能用旧提交结果当当前通过） |

`tests.projection`：无 accepted 运行 → `status:"no_accepted_run"`, `selectedRunId:null`, `selectionRule:"none"`, `freshness:null`, `requirementStates:[]`（不显示为通过/0 测试）。有 accepted 运行：`--primary-run RUN_ID` 指定则 `selectionRule:"explicit-primary-run"`；否则选 `startedAt` 最新（并列按 runId）的 accepted 运行，`selectionRule:"latest-startedAt-among-accepted"`。**默认选“最新”只是展示选择，不是批准策略**；所有运行都保留，任何一次通过都不能覆盖其它运行的失败。

`testRuns[].binding.freshness`：commit 与收集 commit 相同→`current`，不同→`stale`，缺失→`unknown`；只是字符串相等比较，不是签名或真实构建验证。`testRuns[].accepted` 只表示 **XML/manifest 内部一致**（哈希、argv filter、exitCode 与结果、计数、结构），不代表 CI 签名/认证、commit 真实存在、binarySha 对应实际二进制或源码清单完整。

### 11.4 静态扫描、XML 严格导入、对账与 `verify` 的拒绝规则

**静态扫描（`tests.sourceTemplates`）**

- 只认**文档注释** `///`、`//!`、`/** ... */`、`/*! ... */`；且必须是宏前**紧邻**（之间只允许空白/换行，普通注释、代码、空行之外的东西断开）→ 否则 `TW-GTEST-VERIFIES-UNATTACHED`（warning）；`//` 与 `/* */` 普通注释里的 `@verifies` 不识别。使用引擎的 C/C++ 词法扫描器，字符串/字符/RAW 字符串里的伪 `TEST(...)`/`@verifies` 不生效。
- 仅支持 `TEST` / `TEST_F` / `TEST_P` 宏头（可单个/多行括号参数，要求后接 `{`）；`TYPED_TEST*`、宏生成代码不支持。`TEST_P` 的**模板**只挂 `@verifies`；其运行实例来自 `--gtest_list_tests`，运行全名形如 `Instantiation/Suite.Test/Param`（启发式剥离前后缀；不可唯一匹配→`TW-GTEST-TEMPLATE-AMBIGUOUS` error，不分配关系）。
- 一条命令一个合法 ID：`@verifies <ID>` 或 `\verifies <ID>`，可带括号说明 `(正常范围)`；逗号/空白多 ID、空值、多余 token → `TW-GTEST-VERIFIES-MALFORMED`（error），不拆猜、不形成关系。同模板重复同 ID → 保留原文一条关系 + `TW-GTEST-VERIFIES-DUPLICATE`（warning）。未知 LLR → 进入 `tests.orphanVerificationLinks` + `TW-TEST-VERIFIES-UNKNOWN-REQUIREMENT`（error），不计入任何 LLR 也不静默丢弃。`TW-GTEST-DUPLICATE-TEMPLATE`（同名非参数化模板，error）；注册实例无模板→`TW-GTEST-REGISTERED-WITHOUT-SOURCE`（error），模板无注册实例→`TW-GTEST-SOURCE-WITHOUT-INSTANCE`（warning），未映射实例→`TW-TEST-UNMAPPED`（warning）。
- 源文件大小上限 **8 MiB**（`TW-GTEST-SOURCE-TOO-LARGE` error）、非法 UTF-8/NUL/U+FFFD（`TW-GTEST-SOURCE-ENCODING` error）、读取失败（`TW-GTEST-SOURCE-UNREADABLE` error）。`--test-source-dir` 只接受 workspace 内相对目录，拒绝绝对路径/`..`/反斜杠/逃出 workspace 的符号链接目录，不跟随文件符号链接。

**GTest XML + manifest 严格导入（`testRuns`）**

- 输入：`--run XML MANIFEST REGISTERED` 三元组可重复；XML 须真实 GTest XML，root `<testsuites>`；UTF-8；**拒绝 `<!DOCTYPE` / `<!ENTITY`**；**32 MiB** 上限；manifest **1 MiB**、注册清单 **4 MiB**（超限或不可读→CLI 退出 2，不写输出）。
- manifest 必填非空：`runId`、`repoKey`、`commit`（完整 40/64 位小写 hex）、`startedAt`（带时区 ISO-8601）、`binarySha256`/`xmlSha256`（64 位小写 hex）、`framework{name:"GoogleTest",version}`、`compiler`、`exitCode` 整数、`command` 非空字符串数组；`filter` 字符串或 null。`finishedAt` 若给出须带时区且不早于 `startedAt`。
- **`filter` 必须与 command 中实际 `--gtest_filter=<v>` 或 `--gtest_filter <v>` 完全一致**：命令有 filter 而 manifest 写 null/不同，或 manifest 非空而命令无 filter，或命令自身多个 filter 冲突/缺值 → `TW-RUN-FILTER-MISMATCH` / `TW-RUN-FILTER-COMMAND-CONFLICT`，整次运行 `accepted=false`、`results=[]`、`summary=null`。`--gtest_repeat` 被解析：值非法/冲突→`TW-RUN-REPEAT-INVALID` 拒绝；`repeat>1` 可接受但只保留 XML 的**单条**结果并给 `TW-RUN-REPEAT-GT1` warning（**不能把 repeat=2 当重复两次通过/偶发检测**）。
- 哈希/退出码矛盾：`xmlSha256` 必须等于实际 XML 字节哈希（`TW-RUN-XML-HASH-MISMATCH`）；`exitCode==0` 但 XML 有 failed/error→`TW-GTEST-EXIT0-WITH-BAD-OUTCOMES`；`exitCode!=0` 但 XML 无 failed/error→`TW-GTEST-NONZERO-EXIT-UNEXPLAINED`；根 `errors>0`→`TW-GTEST-REPORT-DECLARES-ERRORS`；根 `tests`/`failures` 计数与解析条数不一致→`TW-GTEST-COUNT-MISMATCH`；根 `disabled` 与 DISABLED_ 命名条数不一致→warning `TW-GTEST-DISABLED-COUNT-MISMATCH`（保留原值）。缺根计数属性→warning `TW-GTEST-ROOT-COUNT-MISSING`。
- 每次被拒运行至少一条 error issue，且 `accepted=false`，**不产生任何需求状态**；`import-gtest` 在写出模型且自检通过后，如存在 error 级测试域 issue 退出 **1**（模型仍写出以便审阅），warning 不改变退出码。致命输入/参数错误（文件缺失、manifest 非 JSON、非法 `--commit`/`--repo-key`/`--collected-at`/不存在的 `--primary-run` 等）退出 **2** 且不写输出。所有运行级/集合级诊断保留在模型里。
- 注册清单 `--gtest_list_tests` 解析：跳过空行与 `Running main()...`；suite 头 `Foo.`，测试行缩进；`# ...` 注释保存为 `listComment`，`GetParam() = X` 提取 `valueParam`；重复 fullName→`TW-TEST-REGISTRY-DUPLICATE` error；未识别行/warning、无所属 suite/空名 error。接受的同 binary 多次运行注册清单不一致→`TW-GTEST-REGISTRY-INCONSISTENT` error；XML 结果不在该 binary 注册清单→`TW-GTEST-RESULT-NOT-REGISTERED` error；同一 binary 多运行只产出一组 `testCases`（不重复）。重复 `runId`→`TW-RUN-DUPLICATE-RUNID` error。

**Built-in `verify --model`（可选域）**

模型只含 `tests`/`testCases`/`testRuns` 中一部分→错误（三者必须同时出现）。含测试域时重算并比对：`tests.projection` 与 `tests.requirementStates`（由模板/实例/所选运行严格重算）；`tests.unmappedTemplates`、`tests.orphanVerificationLinks`、`tests.collection.status`；`stats.tests` 全部字段；每个 `templateKey`（由 repoKey/file/suite/name 重算）、`sourceSha256`（对 `sourceFiles`）、模板字段一致性；`testCases` 的 `(binarySha256, fullName)` 唯一性/排序/顺序与 template 的联接规则、TEST_P 启发式匹配；`testRuns` 的字段类型、结果计数与 `summary`、exitCode 与 outcomes 一致性、filter 与 command、repeat 与 command、binding freshness 与 commit、rawEvidence 格式、accepted↔结果/issue 关系、repeat warning；`tests.issues`/run issues 结构。篡改任何一个派生值/类型/删除键都返回错误列表而不抛异常。`verify` 仍**不重读原始源码/XML 或核验哈希对应的真实字节**（只做格式/内部一致性）。测试域错误不会影响原 v1 的 `covered/gaps/coveragePct` 校验。

### 11.5 CLI 用法与真实合成演示

```
python3 -m traceweave_engine import-gtest --workspace DIR --model BASE_V1.json --out OUT.json \
    --repo-key KEY --commit <40|64-hex> \
    --run XML MANIFEST REGISTERED [--run XML MANIFEST REGISTERED ...] \
    [--test-source-dir DIR ...] [--snapshot-id ID] [--collected-at ISO_UTC_Z] \
    [--scope TEXT] [--primary-run RUN_ID] [--generated-at ISO_UTC_Z] [--demo]

python3 -m traceweave_engine report-gtest --model OUT.json --out REPORT.md
python3 -m traceweave_engine export-csv  --model OUT.json --out MATRIX.csv  [--include-tests]
python3 -m traceweave_engine export-html --model OUT.json --out AUDIT.html [--include-tests]
python3 -m traceweave_engine verify --model OUT.json
```

- `--model` 必须是 `build` 产出的自洽 v1 模型且**尚未带**测试域键（否则退出 2，不叠加/覆盖）；`--out` 为新模型，不修改输入。`import-gtest` 绝不修改 v1 的 `requirements/codeLocations/issues/gaps/orphans/stats` 原有字段值。`--test-source-dir` 可重复、相对 workspace；省略时扫描整个 workspace 内 GTest 候选后缀源（跳过隐藏/build 等目录）。
- 退出码：`import-gtest` 0=写出且无 error 级测试域 issue；1=写出但存在 error 级测试域 issue（如未知 LLR、resource 文件问题、被拒运行）；2=致命参数/输入错误且不写输出。`report-gtest` 0=成功写 Markdown，1=模型不一致（不写），2=模型无测试域或不可读。
- `--include-tests` 的输出是**独立测试域视图**：CSV 在原 14 列后追加 6 列（`Test Execution State, Test Run ID, Test Freshness, Expected Test Count, Linked Test Templates, Test Case Outcomes`），原列/原行不变；HTML 在“输入来源”前插入独立小节。**不加开关时与原导出逐字节相同**；对无测试域模型加开关退出 2。

**真实演示（`engine/demo/gtest` 自包含合成工程，不依赖 `examples/` 或 `research/`）**：在 `engine/` 目录执行：

```bash
python3 -m traceweave_engine build --workspace demo/gtest/workspace \
  --out build/gtest-demo/base-model.json --generated-at 2026-12-17T00:00:00Z --demo \
  --name "SSY TraceWeave GTest 合成演示（非适航证据）" \
  --description "Synthetic GTest traceability demo; not aviation evidence, not CI attestation." \
  --baseline "GTEST-SYNTHETIC-1.0"
python3 -m traceweave_engine import-gtest --workspace demo/gtest/workspace \
  --model build/gtest-demo/base-model.json --out build/gtest-demo/trace-model.json \
  --repo-key ADM-RESEARCH-FIXTURE --commit 0000000000000000000000000000000000000000 \
  --test-source-dir tests/gtest --snapshot-id gtest-demo-20261217 \
  --collected-at 2026-12-17T00:00:00Z \
  --scope "synthetic research fixture: 4 real local GTest 1.18.0 runs (basic/filtered/repeat=2/disabled+also_run_disabled), not CI attestation" \
  --primary-run research-fixture-basic_run-20261217 \
  --run demo/gtest/input/basic_run.xml demo/gtest/input/manifests/basic_run.manifest.json demo/gtest/input/registered_tests.txt \
  --run demo/gtest/input/filtered_run.xml demo/gtest/input/manifests/filtered_run.manifest.json demo/gtest/input/registered_tests.txt \
  --run demo/gtest/input/repeat_run.xml demo/gtest/input/manifests/repeat_run.manifest.json demo/gtest/input/registered_tests.txt \
  --run demo/gtest/input/disabled_enabled_run.xml demo/gtest/input/manifests/disabled_enabled_run.manifest.json demo/gtest/input/registered_tests.txt
python3 -m traceweave_engine verify --model build/gtest-demo/trace-model.json
python3 -m traceweave_engine report-gtest --model build/gtest-demo/trace-model.json --out build/gtest-demo/gtest-report.md
python3 -m traceweave_engine export-csv --model build/gtest-demo/trace-model.json --out build/gtest-demo/trace-matrix-with-tests.csv --include-tests
python3 -m traceweave_engine export-html --model build/gtest-demo/trace-model.json --out build/gtest-demo/audit-summary-with-tests.html --include-tests
```

演示输入全部是**合成数据**：`engine/demo/gtest/workspace` 的 6 条合成 LLR `SSY-LLR-003..008`、合成 `src/gtest_demo.c`（`@satisfies` 003/004/005）与从 `research/gtest` 原样复制的 `sample_tests.cpp`；`engine/demo/gtest/input` 是从 `research/gtest/real_output` 与 `fixtures/manifests` 原样复制的四份真实 GTest 1.18.0 本地运行输出与研究清单（commit 全零占位、时间/环境是研究脚手架，**不是 CI 认证/批准记录**）。`import-gtest` 输出保留 `"demo": true`。

| 交付产物（`engine/build/gtest-demo/`） | 说明 / SHA-256 |
| --- | --- |
| `trace-model.json` | 带 `tests`/`testCases`/`testRuns`/`stats.tests`/`demo:true` 的 canonical 模型；`93279616ecb5970112597cd96e295e86a17434c811ebc6fdc6c4a798c1587ded` |
| `base-model.json` | 仅 v1 实现域的基础模型（3 covered / 3 gaps / 50.0%，无测试键）；`337f188a90978b4b24d50ee3da32f874f542e20f28f3b9df6b60c85d41c9b3a7` |
| `gtest-report.md` | 简短 Markdown 报告（每 LLR 执行状态、运行摘要、诊断、边界声明）；`321e07a5a8ba433f6e8fcbaa36743d1039490037b37d94ff3f31070b603a1da2` |
| `trace-matrix-with-tests.csv` | `export-csv --include-tests` 产物；`b2cb18497ceab44c1b6a22cc6d31205042c420ee7a2db6bef4ea186246de5165` |
| `audit-summary-with-tests.html` | `export-html --include-tests` 离线自包含摘要；`98e369160c4f887cfbf327fb20b7eec8769164ae6b356b410de516f09c0a0480` |

真实运行结果：v1 部分 `requirements=6, covered=3, gaps=3 (SSY-LLR-006/007/008), coveragePct=50.0, validLocations=3, totalAnnotations=3, issues=0`——**与不带测试域时完全一致**；`stats.tests`: 8 模板/7 有标注/1 未映射模板、9 已注册实例全部映射、4 accepted/0 rejected 运行、1 个 test-domain issue（`TW-TEST-UNMAPPED` warning：未标注测试 `UnannotatedTest.PassesButHasNoVerificationAnnotation`）、执行状态分布 `all_passed=3, failed=1, incomplete=1, no_tests=1`。选中 `--primary-run research-fixture-basic_run-20261217`（显式展示选择）时：`SSY-LLR-003 all_passed (4 实例)`、`004 all_passed (1)`、`005 failed (1 failed +1 passed)`、`006 incomplete (1 skipped +1 disabled)`、`007 all_passed (1)`、`008 no_tests (0)`。四运行真实观测：basic `passed=6 failed=1 skipped=1 disabled=1`（rc=1）；filtered `AltitudeTest.*` `passed=2`（rc=0，其余 7 个注册实例不在 XML→被期望集合判 `notrun`，`003` 为 `incomplete`、`005/006/007` 为 `notrun`，`004` 才 `all_passed`）；repeat=2 只 1 条 `passed`（`repeat=2`, warning `TW-RUN-REPEAT-GT1`, rc=0，按全量注册清单 `003` 为 `incomplete`）；disabled_enabled `passed=7 failed=1 skipped=1 disabled=0`（rc=1，`DISABLED_DisabledCase` 真正执行为 passed；根 `disabled=1` 是 GTest 对 `DISABLED_` 命名条目的声明值，不当作未跑依据）。

### 11.6 已实现 vs 未实现（不要夸大）

| 已实现并测试（本 engine） | 未实现 / 明确不做（仅设计或原型未覆盖） |
| --- | --- |
| 静态扫描 `@verifies`/`\verifies` 文档注释→ `TEST/TEST_F/TEST_P` 模板；候选关系/孤儿/重复/malformed 结构化 issue；模板/实例稳定身份 | 真实 C++ 预处理/条件编译求值、`TYPED_TEST*`、多行 `@verifies` 续写、宏生成测试、任意自定义参数实例全形态；非 UTF-8 编码猜测 |
| GTest XML 严格导入 + CI manifest 校验；passed/failed/skipped/disabled/notrun/error 六态；filter 与 argv 一致；exitCode/哈希/计数/重复毒化；失败消息仅摘要 | GTest JSON / JUnit / CTest / Bazel 导入；执行测试；捕获 stdout/stderr 内容（只记哈希）；签名/证书/不可抵赖 CI 证明；重试/偶发检测聚合（repeat>1 只 warning + 单轮结果） |
| 注册清单解析与模板/实例对账；`(binarySha256, fullName)` 联接；每 LLR 执行状态投影（显式/最新 accepted run）；commit 不等→`stale`；v1 统计隔离 | **不验证 `binarySha256` 对应真实构建二进制、不查 Git commit/干净工作区、不做真实 CI 新鲜度/TTL 策略**；`freshness` 仅集合内 commit 字符串比较；同一 runId 不可变/attempt 策略/最后一次通过不覆盖之前失败等治理只保留所有运行、不做自动主证据策略；不选“最近合格 run” |
| `tests`/`testCases`/`testRuns` 进入 canonical `traceweave/v1` 可选域；`verify` 重算一致性；`report-gtest` Markdown；`export-csv/html --include-tests` 独立附加 | DOORS 测试模块/DXL/受控映射清单导入（`tests.verificationCases` 恒 `[]` + `not_collected`）、批准/评审工作流（全部 candidate）、结构覆盖率 `coverageRuns`（gcov/lcov 等）、Web UI/DOORS 回写 |
| 大小上限/UTF-8/DTD ENTITY/路径安全；demo 合成隔离 `demo:true`；真实本地 GTest 1.18.0 四运行 XML 对账 | 真实目标 CI/目标 Windows/真实航电测试证据/工具鉴定；原始证据库保留期/权限/人工脱敏；不声称任何适航合规或“已验证” |

原始 GTest 1.18.0 运行与 Doxygen 1.18 probe 的证据边界见 `docs/proposal/05-test-traceability.md` 与 `research/gtest/README.md`；本 engine 的 GTest 域只读取 `engine/demo/gtest` 的合成/研究副本与调用方提供的 XML/manifest/注册清单，不访问网络、不执行任何测试二进制。
