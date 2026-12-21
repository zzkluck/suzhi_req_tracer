# SSY TraceWeave 独立红队验证报告（基础稳定版 v1）

- **报告状态**：独立红队四阶段最终记录（2026-12-17 UTC，最终以 R4 为准）。**R1 原基线 03:10:44Z** 未通过；**R2 P0 修复快照 04:24:46Z** 仅 RT-01 关闭；**R3 冻结快照 04:38:12Z** 原 RT-01..07 全部关闭、新发现 LOW RT-08（普通 FIFO 让 build 阻塞）开放，当时结论有条件通过；**R4 最终冻结快照 04:53:24Z（04:54:38Z 只读复制，§3.3）**：engine-dev 仅对 RT-08 定向热修（`builder.py`、回归测试、README、demo 时间戳重生成），红队独立确认无写端 FIFO 与 AF_UNIX socket 特殊文件均快速 rc0 跳过并记 `FILE_READ_ERROR`，普通文件仍正常；**RT-08 Closed，原 RT-01..07 仍 Closed，无任何开放发现。最终结论：通过（最终 R4 冻结快照、核心验收范围）**。R1–R3 的发现与阶段状态保留为历史事实，不覆盖。
- **验证对象**：原始只读基线 2026-12-17T03:10:44Z；按 lead 信号冻结的 `verification/redteam/retest-p0/engine`（04:24:46Z 复制）、`retest-final/engine`（04:38:12Z 冻结/04:39:36Z 复制）、以及最终 `retest-r4/engine`（04:53:24Z 冻结/04:54:38Z 复制）；配套 `doxygen/tools`、`doors`、`docs/proposal/00–05` 的可复跑声明。
- **验证方**：独立红队 `evidence-redteam`，不参与开发，不修改 `engine/**`、`tools`、`docs/proposal`、`research`、`frontends`。本轮新增只写入 `verification/redteam/**` 与本报告。
- **最重要的三件事（最终状态）**：① R1 核心追溯静默假阳性 RT-01（语句前 `@satisfies` 误锚成 linked/covered）——R2 起关闭，R3/R4 复测保持关闭；② R1 CSV 公式注入 RT-02——R3 关闭，R4 复测保持关闭（可逆保护覆盖所有文本/evidence/`--include-tests` 列）；③ R1 `verify` NaN RT-03、超长整数 RT-04、尾部 NUL RT-05、symlink RT-06、CSV NUL RT-07——R3 关闭、R4 保持；R3 新发现 RT-08 LOW（FIFO 阻塞）——**R4 定向热修经红队自有 FIFO/socket/正常文件探针独立复测关闭**。最终快照无开放 Blocker/High/Medium/Low 发现；早先阶段问题均作为修复历史留档。
- **总体结论：通过（仅最终 R4 冻结快照 04:53:24Z 的核心验收范围）**。R1 的 HIGH RT-01、MEDIUM RT-02/03、LOW RT-04..07 及 R3 新发现 LOW RT-08 均已在最终快照上由独立红队探针关闭；R4 自带 **299 tests OK**、demo 四产物重建逐字节与交付一致（模型 `524f4012…6e39`，CSV `a57a408b…e668`、dox `24d237e7…073f` 不变）、确定性/原子写/catalog、全部原正例与新增合法声明回归通过；未发现新绕过或回归。结论仅表示核心追溯/校验/导出在当前范围可验收，不是需求正确性、适航/认证、真实 DOORS/Doxygen/Excel/目标平台验证；残余边界见 §6。

## 1. 范围、时间线与并发说明

| 时间（UTC） | 事件 | 证据 |
|---|---|---|
| 03:10:44 | 记录基线：`engine/` 26 个非缓存文件逐文件 SHA-256 快照并复制到 `/tmp/redteam-engine-v1-snapshot`（其后固化到 `verification/redteam/baseline/engine`） | `verification/redteam/snapshot/time.txt`、`snapshot/engine-sha256.txt` |
| 03:11:02–03:11:xx | 对原始 engine 跑 117 tests、verify、重建 demo、导出、独立生成器对比 | `verification/redteam/logs/01-baseline.txt` |
| 03:15:13 | 跑 doxygen tools / doors / research gtest 测试并核对文档哈希 | `verification/redteam/logs/02-ancillary-tests.txt` |
| 03:16:26 | 只读巡检发现并发新增 `engine/traceweave_engine/gtest/common.py`；**原 26 个文件哈希未变**，非我写入，不属基础 v1 验收范围 | 首次巡检 diff；`snapshot/engine-sha256.txt` |
| 03:26 / 04:22 | 对原始快照的独立对抗探针；最终跑将 `TW_ENGINE_DIR` 明确指向 `verification/redteam/baseline/engine`，不读工作区已被并发修改的 `engine/` | `logs/03-adversarial-run.txt`（R1 重跑哈希见 §5）、`baseline-results/adversarial-results.json` |
| 04:24:46 | engine-dev 报 P0 修复后，只读复制当前工作区 `engine/` 到 `verification/redteam/retest-p0/engine` 并记录 58 文件 SHA（`retest-p0/engine-sha256.txt`，哈希 `7c4d4bea…8b04`）：`cscan.py` `07f3b9e3…ff4a`，新增 `tests/test_redteam_regressions.py`；同时含 gtest 并发新增文件/改动。**R2 仅对这份快照负责**；其后 worktree 再变需另行复测。 | §3.1、`retest-p0/logs/*`、`retest-p0/results/adversarial-results.json` |
| 04:38:12（冻结） / 04:39:36（复制） | lead 通知 engine-dev 最终冻结；红队只读复制到 `verification/redteam/retest-final/engine`，59 个非缓存文件，完整 SHA 清单 `retest-final/engine-sha256.txt`；文件 mtime 均 ≤12:38:12+08，copy 晚 84 秒。04:47Z 再比对当前工作区与冻结副本内容一致（无文件哈希漂移）。**R3 最终结论以此快照为准** | §3.2、`retest-final/logs/*`、`retest-final/results/final-checks.json` |
| 04:53:24（冻结） / 04:54:38（复制） | RT-08 定向热修后 lead 通知再次冻结；红队只读复制到 `verification/redteam/retest-r4/engine`，59 个非缓存文件，清单 SHA `500bcbf7…d85d6`；相对 R3 仅 `builder.py`、`tests/test_redteam_regressions.py`、`README.md`、demo 模型/HTML 时间戳 5 文件不同，其余哈希不变。04:56Z 再 diff 与当前工作区一致。**R4 为最终结论依据** | §3.3、`retest-r4/logs/*`、`retest-r4/results/final-checks.json`、`retest-r4/results/r4-extra-checks.json` |

**基线身份**：`verification/redteam/snapshot/engine-sha256.txt`（实际文件哈希 `b4c0b36cc4f2d06e77ad01f73cd24b96276a2edb21e233a88206b825cc20f2cc`）列出 26 个文件；`baseline/engine` 与该快照 `diff -rq --exclude __pycache__` 相等；`baseline/engine/build/demo/trace-model.json` SHA-256 `2edd708a7bc4b7aea0aecd1a55ba74f431a3bd6403d3f30fe546deb593c1db65`。

**已覆盖**：CLI 公开入口（`build`/`verify`/`export-csv`/`export-html`/`generate-doxygen-catalog`）、导入的只读模块行为、原交付 fixtures、基础版 README 的解析/安全/确定性宣称、文档可复跑数字/哈希。**未覆盖**：真实 DOORS 8.3/9.2、真实 Doxygen 原生 XML 行为复跑、真实 Excel 执行（仅按 CSV 语义确认公式单元格）、网络/多用户服务器威胁、其他目录（web/studio/studio 扩展等）质量、目标 Windows/Linux、超大压力/形式化证明、外部网页链接逐条实访；生产化架构条款（清单/release bundle/差异等）属于设计而非基础 v1 引擎承诺，未按已实现验收。

## 2. 基线与声明核对（独立复跑）

所有命令以 `PYTHONDONTWRITEBYTECODE=1` 防写缓存；输出来自 `logs/01-baseline.txt`，以当前快照只读运行。

| 检查 | 实际观察 | 判定 |
|---|---|---|
| 自带测试 `python3 -m unittest discover -s engine/tests -v` | `Ran 117 tests in 0.159s` / `OK`，exit 0；`unittest` 展开实际用例对象 117 个（scanner 26、requirements 22、cli_exports 20、build_model 19、catalog 16、verify 14），并非重复计数 | 声明真实 |
| 纯 stdlib | AST 抽取 engine 包全部 import：argparse,csv,dataclasses,datetime,decimal,hashlib,html,io,json,os,pathlib,re,sys,tempfile,typing,unicodedata 等均在 `sys.stdlib_module_names`；无第三方/native 运行依赖 | 真实（仅基础包） |
| `verify` 原交付模型 | exit 0 `OK: ... (12 requirements, 10 covered, 2 gaps, 14 valid locations, 1 orphan references, 1 issues)` | 真实 |
| CLI 重建演示到 `/tmp/redteam-rebuild` | build/verify/export-csv/export-html/generate-doxygen-catalog 全 exit 0；stats `requirements=12,covered=10,gaps=2,coveragePct=83.3,validLocations=14,orphanReferences=1,totalAnnotations=15,issues=1`；gaps=008/009；orphan=099 @ `adm_fault_count_clear`；10 个 codeFiles、15 位置 | 真实 |
| 与交付 demo 比较 | CSV 字节相同；requirements.dox 字节相同；模型解析后除 `generatedAt` 外完全相等（交付 `2026-12-17T02:38:25Z` vs 重建时刻）；HTML 仅“生成时间”一处不同，归一后相同 | 真实 |
| `expected-trace.json` 抽核 | 读取 golden 的 summary/module/requirements/gaps/orphans；模型主要数字/标题/顺序/缺口/孤立 ID 一致。未逐字节宣称全部 expected 字段都独立核对（README 的“人工逐项差异 0”由自带与交付材料支持，红队核对上述核心断言） | 核心一致 |
| 配套测试 | `doxygen/tools` unittest：Ran 12 OK；`doors` tests：Ran 25 OK；`research/gtest` tests：Ran 28 OK | 文档 12/25/28 真实 |
| 文档示例哈希 | 实测与 02 文档相符：独立生成器 `707144db…e352`、其测试 `51de2f0a…dbc1`、lab 快照 `86d8f82d…4282`、lab 生成物 `1830fc90…d505`、Doxyfile 模板 `933d6256…4d91`；demo 快照 `d35269af…f990`、demo dox `24d237e7…073f`、demo 模型 `2edd708a…db65` 与文档/README 相符 | 抽样哈希真实 |
| 文档 00/03/05 数字 | 00 的“117 stdlib 测试 OK、12/10/2/14/1/15/83.3、模型 SHA 2edd708a…、expected 差异 0”核心可复现；03 §固定数值同上；05 的 28 tests OK 可复现；03/05 明确区分 GTest 独立研究原型未接入主引擎，采样未见把 28 当主引擎测试。**例外**：engine README §5.3/§10 的“语句前→UNATTACHED、不猜符号”被 RT-01 反证（见下） | 数字真实；行为声明有误 |

**测试全绿不等于声明成立**：117 个测试没有覆盖“普通标识符开头的语句前标注”，所以全绿与 RT-01 并不矛盾；测试通过只说明既有断言，不证明 README 的边界承诺。

## 3. 发现（按严重性；状态均为原始基线已复现）

### RT-01 — HIGH（核心正确性 / false positive coverage）：语句前的 `@satisfies` 被误锚成伪声明，缺口静默变成 covered —— **R1 原基线已复现；R2、R3、R4 均独立关闭（§3.1/§3.2/§3.3）**

- **契约/期望**：`engine/README.md:237`：“……注释写在表达式/语句/命名空间控制行前等无法识别为声明的情形，会记 `UNATTACHED_ANNOTATION`（warning），不创建位置，也不会猜一个符号”；`:395`：“把标签放在任意语句前等不在保证内；无法识别为声明的标注明确告警 `UNATTACHED_ANNOTATION`，不杜撰符号。无法精确提取时宁可不产生位置”。README :292 定义该诊断。
- **最小复现（原始基线）**：workspace `requirements/r.doors.csv`（至少含 `SSY-LLR-002` 存在而未被真实标注）+ `src/a.c`：
  ```c
  void f(void) {
    /// @satisfies SSY-LLR-002
    x = 1;
  }
  ```
  执行 `PYTHONPATH=<原始engine> python3 -m traceweave_engine build --workspace WS --out M.json --generated-at 2026-11-18T00:00:00Z`。实际（4 需求夹具）：`covered=1, gaps=3, validLocations=1, totalAnnotations=1, issues=0`；唯一位置 `symbol:"x"`、`signature:"x"`、`anchorLine:3`、`endLine:3`、`status:"linked"`、`requirementId:"SSY-LLR-002"`、`evidence:"@satisfies SSY-LLR-002"`，无任何 issue。
- **同类已复现实例**（同一脚本/日志，全部 `linked` 且 `issues=0`）：
  | 代码片段（注释行下一行） | 误产 symbol / signature | anchorLine..endLine |
  |---|---|---|
  | `x = 1;` | `x` / `x` | 3..3 |
  | `x++;` | `x` / `x++` | 3..3 |
  | `obj.reset();` | `reset` / `obj.reset()` | 3..3 |
  | `LOG("hi");` | `LOG` / `LOG("hi")` | 3..3 |
  | `retry:`（下一行 `x = 2;`） | `retry` / `retry: x` | 3..4 |
  | `helper();` | `helper` / `helper()` | 3..3 |
- **根因定位**：基线 `traceweave_engine/cscan.py:712–860`（重点变量兜底分支 :839–860、`:851–860`）：`parse_declaration` 只排除一部分 `_STATEMENT_KEYWORDS` 开头的 token；对以普通标识符开头的语句，`_top_level_positions` 找到 `;`，函数声明器不成立后落入“变量/typedef 声明”兜底，`_variable_declarator_name` 把任意 ident 当候选返回 `Declaration`。调用 `helper();` 还会被函数声明器分支当函数原型。结果是构造出非法的“变量/函数原型”，不是语言声明。
- **影响**：追溯矩阵/HTML/模型把没有实现锚点的缺口需求标为 covered（覆盖率被人为抬高），symbol/signature 为假信息，且没有任何 warning；审计者无法从 issues 发现。属于核心产物静默错误，不是排版问题。
- **建议修复方向（不代改代码）**：变量兜底必须验证存在声明说明符/合法声明结构，至少排除“标识符后紧跟 `=`、`++`、`--`、`.`、`->`、`(` 调用”等表达式语句；对函数原型分支也需在块作用域或结合声明说明符判断 `helper();` 不是声明；无法确定时返回 None 并发 `UNATTACHED_ANNOTATION`。将上表六例 + 负例（合法函数定义/原型/变量/函数指针仍正确）加入回归。**独立复测待修复后同一批 exploit + 全量 117 回归。**
- **证据**：`logs/03-adversarial-run.txt` 中 `[B-anchoring] ... (assignment|post_increment|method_call|macro_call|label|standalone_call)`；`results/adversarial-results.json` 同 name；`adversarial_checks.py: anchoring_checks()`。

### RT-02 — MEDIUM（CSV 公式注入 / CWE-1236）：导出的追溯矩阵原样输出公式前缀单元格，README 引导用表格软件打开却无中和/警告 —— **R1 已复现、R2 仍复现（历史）；R3 最终快照已关闭（§3.2）**

- **期望**：面向 Excel 等电子表格的 CSV 导出（README :118 明确指出 UTF-8 BOM“中文标题在常见表格软件中可直接打开”）应防止或至少显式警告来自需求快照的文本以 `=` `+` `-` `@`（以及前导控制字符）开头被当公式执行；特别是 `Title` 直接来自不可信/外部快照。
- **最小复现**：workspace `requirements/r.doors.csv`：
  ```csv
  ID,Title,Text
  SSY-LLR-001,"=1+1",body
  SSY-LLR-002,"+SUM(1,2)",b
  SSY-LLR-003,"-2+3",c
  SSY-LLR-004,"@SUM(1,2)",d
  SSY-LLR-005,"	=cmd|' /C calc'!A0",e
  ```
  先 `build` 再 `export-csv`。独立按 RFC 4180 `csv.reader` 解析产物（BOM 去后），Title 列实际为 `['=1+1','+SUM(1,2)','-2+3','@SUM(1,2),"=cmd|' /C calc'!A0",'normal']`（第五例前导 TAB 被 `.strip()` 去掉后仍以 `=` 开头）。导出器 `exporters.py:47–83` 只做 `csv.writer` 引用，无公式中和，也无 stderr/模型 issue/README 警告说明此风险。
- **影响**：工程师按建议在 Excel 打开追溯矩阵时，DOORS 快照标题/正文可触发公式求值/外链/命令（具体取决于表格软件版本与安全策略；不是自动执行证明）；本地工具非服务器，这是输出到办公软件时的客户端注入风险，评为 Medium。
- **建议**：对公式前缀单元格采用明确中和（常见为前加 `'` 并文档说明，或提供安全导出策略；注意保持 `verify`/审计的原始数据可追溯，可仅对 CSV 转义并在 README 写明），或至少显著警告 + 提供开关；加回归断言；不要仅依赖“受控快照”。**复测待补。**
- **证据**：`logs/03-adversarial-run.txt` `[C-import] CSV injection ...`；`results/results` 对应；`/tmp/redteam-formula.csv`（临时）非必需；脚本 `import_checks()`。

### RT-03 — MEDIUM（完整性校验绕过）：`verify` 对 `stats.coveragePct: NaN` 返回 0/OK，`export-html` 继续成功并渲染 `nan%` —— **R1 已复现、R2 仍复现（历史）；R3 最终快照已关闭（§3.2）**

- **期望**：README :114、:278、:284 称 `verify` 重算并比对包括 `coveragePct` 在内的全部 stats，拒绝类型错误/不一致。`NaN` 不是合法 JSON number，更不等于真实重算的 `83.3`，应 rc1 报错。
- **复现**：取交付 `engine/build/demo/trace-model.json`，把 `stats.coveragePct` 改成 Python `float('nan')`，`json.dumps` 会写出裸 `NaN`；运行 `verify --model nan-model.json`。实际 stdout `OK: ... is a consistent traceweave/v1 model ...`、exit 0、stderr 空；再 `export-html --model nan-model.json --out nan-audit.html` exit 0，HTML 卡片为 `nan%`（输出存于 `verification/redteam/results/nan-audit.html`，脱敏无敏感）。
- **根因**：`verify.py:430` `if not _is_number(value) or abs(float(value) - float(expected_value)) > 1e-9`：float NaN 经 `_is_number`（`isinstance(float)`）通过，任何与 NaN 的比较为 False，故不报错；`modelio.load_model` 用 stdlib `json.loads` 默认接受非标准 `NaN`/`Infinity` 常量。
- **影响**：可被篡改的模型通过声称重算校验的 `verify`，错误审计百分比流向导出 HTML；下游若把 verify rc0 当完整性门会接受损坏统计。属于校验器假阴性（安全/审计完整性），未造成代码执行，评 Medium。
- **建议**：`_is_number` 加 `math.isfinite`（拒绝 NaN/±Inf）；`json.loads(..., parse_constant=...)` 拒绝非标准常量或load后严格校验；补 `NaN`、`Infinity`、`-Infinity`、float/int/bool、溢出、字符串等用例；导出前再次检查有限。**复测待补。**
- **证据**：`logs/03-adversarial-run.txt` `[D-verify] tamper: stats.coveragePct NaN`；`results/nan-model.json`、`results/nan-audit.html`；脚本 `verify_checks()`。

### RT-04 — LOW（输入健壮性）：模型 JSON 中超长整数字面量引发未捕获 `ValueError` traceback，退出码 1，而非干净错误 —— **R1 已复现、R2 仍复现（历史）；R3 最终快照已关闭（§3.2）**

- **复现**：`printf '{"x":%05000d}' 0 > bigint.json`（即 `{"x":` + 5000 个 `9` + `}`），`verify --model bigint.json`；实际 rc=1、stderr 为 Python traceback 末行 `ValueError: Exceeds the limit (4300 digits) for integer string conversion ...`。README :112 所称错误信息单行/不打印堆栈不成立（该模型顶层也缺必需键，但失败点发生在 `json.loads`）。
- **根因**：`modelio.load_model` 只捕获 `json.JSONDecodeError`，CPython 对超长 int 抛普通 `ValueError`；`cli.main` 未捕获，导致未处理异常与退出码不符合输入错误 rc2。
- **影响**：恶意/损坏模型造成 traceback/日志噪音，CI 只能靠非零发现但错误不友好；非严重。**建议**：捕获 `(json.JSONDecodeError, ValueError, RecursionError)` 转 `ModelError`；设上限/parse_int 安全检查；补测试。

### RT-05 — LOW（二进制检测文档不符）：NUL 只在文件前 8192 字节才被跳过；尾部 NUL 的源码后缀文件仍被解码、入 `codeContents` 并可产生 linked 位置 —— **R1 已复现、R2 仍复现（历史）；R3 最终快照已关闭（§3.2）**

- **期望**：README :144 “含 NUL 或控制字节占比过高的‘源码后缀’文件：静默跳过：不列 codeFiles、不进 codeContents、不解析”。
- **复现**：`src/late_nul.c` = `b"// " + b"A"*9000 + b"\x00 binary tail \x00\x01\x02\n/// @satisfies SSY-LLR-002\nint from_late_nul(void);\n"`；build 后实际 `codeFiles` 包含 `src/late_nul.c`、`codeContents["src/late_nul.c"]` 含 `\x00`、并产出 linked 位置 `('from_late_nul','linked')`。
- **根因**：`builder.py:46–54 is_binary_bytes` 只检查 `raw[:8192]`；NUL 在后段且前 8192 字节为 ASCII 时返回 False，UTF-8 解码接受 NUL。**影响**：误把二进制/损坏文件纳入模型并使覆盖失真；对普通文本无影响，低危。**建议**：扫全部字节中的 `\x00` 或解码后在源码中拒绝 NUL/控制字符并记 issue；修 README 或实现；补 8193+ 偏移回归。

### RT-06 — LOW（本机文件边界）：显式 `.c` 文件符号链接会被跟随，工作区外文件全文进入 `codeContents`；仅目录 symlink 被正确阻止 —— **R1 观察、R2 仍观察（历史）；R3 最终快照已关闭（§3.2）**

- **实际**：在 workspace 放 `src/linked_file.c -> /tmp/outside/secretfile.c`（内容含 `// OUTSIDE_SECRET_FILE_CONTENT`）和 `linked_dir -> /tmp/outside`；结果 `sources.codeFiles=['src/linked_file.c']`，`codeContents['src/linked_file.c']` 含外部文件全句，且其标注成为 linked 位置；目录链接 `linked_dir` 未跟随（无 `secret.c`），外部 Markdown 未导入。README :139 只明说“不跟随符号链接目录”，故文件链接不是逐字违约；但本地工具若接收不可信工作区，会把任意可读外部文本打进模型。
- **影响**：需要用户/上游先让工作区含恶意文件链接；不是远程服务器漏洞。**建议**：对 `path.is_symlink()` 的文件默认跳过并记 warning，或限制 realpath 在 workspace 根内；文档明确文件链接政策。**证据**：`logs/03-adversarial-run.txt [F-workspace] symlinked FILE...`。

### RT-07 — LOW（CSV 健壮性/偏移边界）：`build` 对带 NUL 的 CSV ID/标题不拒绝，NUL 进入模型、问题消息与导出 —— **R1 观察、R2 仍观察（历史）；R3 最终快照已关闭（§3.2）**

- **实际**：`parse_doors_csv` 对 `b'ID,Title,Text\nA\x00B,ti\x00tle,x\n'` 产出 requirement id `'A\x00B'`、title `'ti\x00tle'`，只记 `NONCONFORMING_REQUIREMENT_ID`（因 ID 不匹配模式），标题 NUL 无 warning；`requirements` 数=1。**期望（加固）**：畸形控制字符输入应明确拒绝/报错，不应静默嵌 NUL 到 JSON/CSV/HTML/终端。此非 README 明文承诺，故 Low。**建议**：CSV/标题/正文拒绝或替换 C0 控制字符并记 error，至少 `verify`/导出要保护。**证据**：`logs/... [C-import] NUL bytes...`。


### RT-08 — LOW（新增于 R3；本机输入健壮性 / 新文档声明不符）：普通 FIFO 候选文件使 `build` 无限阻塞，而非按 README §3 记 `FILE_READ_ERROR` 跳过 —— **R3 冻结快照开放；R4 定向热修快照已独立关闭（§3.3），最终 Closed**

- **新 README 明文**（`retest-final/engine/README.md:156`）：“文件用 `O_NOFOLLOW` 打开且只接受普通文件（FIFO/设备等记 `FILE_READ_ERROR` 并跳过）”。最终 `builder.py:142–171` 的 `_read_bytes` 文档串亦写“without ever blocking on a FIFO”。
- **最小复现**：workspace 有正常 `requirements/r.doors.csv` 和 `src/pipe.c` 普通 FIFO（`os.mkfifo`），无写端；`PYTHONPATH=retest-final/engine python3 -m traceweave_engine build --workspace WS --out M.json --generated-at 2026-11-18T00:00:00Z`。实际 **≥2.5 秒无任何 stdout/stderr/输出文件，进程被外层 timeout 杀掉**；红队两次独立观察分别 3.0s、2.51s 超时；同一快照的普通文件/长文本均正常。对照：添加 NUL 的普通文件、symlink、坏 UTF-8 都按预期处理，不会挂。
- **根因（静态）**：最终 `builder.py:148–152` `flags = os.O_RDONLY | O_BINARY`，`os.open(... flags | O_NOFOLLOW)` **没有 `O_NONBLOCK`**；对无写端的 FIFO，POSIX `open(O_RDONLY)` 会阻塞直到有写者，永远到不了下一行 `os.fstat`/`S_ISREG` 判定。故 README/注释所称“FIFO → FILE_READ_ERROR 并跳过”不成立；开发者测试未覆盖真实阻塞 FIFO（或只用 mock）。
- **影响**：只需工作区中出现一个普通 FIFO（例如从不可信归档/共享目录解出的代码树；Git 本身不跟踪 FIFO，因此不是普通 clone 场景）即可让离线 build/CI 无限挂起消耗执行时间；无内存破坏/数据泄露/错误覆盖。评 **LOW**（输入可用性/文档不符），非原阻断项回归；不阻断核心追溯结果正确性，但在声明“所有输入文件安全跳过”时必须披露或修复。
- **建议**：`os.open` 对普通候选加 `O_NONBLOCK`（若有 `O_PATH` 先 `fstat` 更稳），再 `fstat` 确认 `S_ISREG`，非普通文件记 `FILE_READ_ERROR`；补真实 `os.mkfifo` 子进程超时回归。若暂不修，README §3 第156行与 `builder.py` 文档串应删去 FIFO 保证并列为已知限制。
- **证据**：`retest-final/logs/05-final-checks.txt` `[binary-symlink] README §3: regular FIFO candidate...`；`retest-final/results/final-checks.json` 唯一 `FINDING`；`retest-final/final_checks.py::binary_symlink_checks`；两次超时分别来自 04:43 左右临时探针与 04:46 最终脚本（2.51s）。

## 3.1 阶段 R2 — P0 修复独立复测（仅关闭 HIGH RT-01；整体仍不放行）

**被测快照与独立性**：2026-12-17T04:24:46Z 将当时工作区 `engine/` 复制到 `verification/redteam/retest-p0/engine`（58 个非缓存文件，`retest-p0/engine-sha256.txt` SHA-256 `7c4d4bea7298483a5cf6491766ad0d969d30df54c3962333dbf75ff0f87e8b04`）；之后全部复测命令只针对该副本，不依赖 engine-dev 自报测试。相对原基线，`traceweave_engine/cscan.py` 由 `4f00bde0…a869` 变为 `07f3b9e3…ff4a`；新增 `tests/test_redteam_regressions.py`（SHA `9fc9a670…e8e3`）；同时还存在并发 GTest 平台新增文件/修改（`cli.py/exporters.py/verify.py` 等），这些不属于基础 v1 P0 修复声明，但副本是完整可运行快照。

1. **P0 自有 exploit 复测（RT-01 六形态全部关闭）**：用与 R1 相同的 `adversarial_checks.py`（未改 oracle）、`TW_ENGINE_DIR=retest-p0/engine`、独立结果目录 `retest-p0/results`：六条 `setattr/anchor` 检查由 R1 FINDING 变为 **RESOLVED**。每条实际均为：`codeLocations=[]`、`orphans=[]`、`covered=0`、`valid_locations=0`、`totalAnnotations=0`、`issues=1`；唯一 issue `('UNATTACHED_ANNOTATION','warning',line=2, requirementId='SSY-LLR-002')`；4 需求夹具 stats `requirements=4,covered=0,gaps=4,coveragePct=0.0,validLocations=0,orphanReferences=0,totalAnnotations=0,issues=1`。即此前 `x=1;`/`x++;`/`obj.reset();`/`LOG("hi");`/`helper();`/`retry:` 不再伪造 symbol/signature，也不再污染 covered。日志 `retest-p0/logs/03-adversarial-run.txt` 行 43 起（六条 RESOLVED），JSON `retest-p0/results/adversarial-results.json`（SHA `15f8a797…f15d`）。
2. **无新误拒（自有正例，不依赖开发测试）**：同一 harness 的 B 组 11 条合法声明正例（static 多行函数定义、尾部返回类型、原型、数组/函数指针变量、typedef struct/enum、多行宏、GNU attribute、C++ template、限定方法）仍全部 OK；A/C/E 等原有 134 条正常项全部仍 OK。另用红队自写 `retest-p0/extra_p0_probes.py` 做独立补测：函数体内 **51 种普通语句**（复合赋值、前后缀自增、字段/指针解引赋值、普通/成员/函数指针调用、`memset`、条件/逗号类表达式、goto 标号、`if/while/for/return/goto/break/continue/switch/delete/throw/do` 等）在 `@satisfies` 后全部 `codeLocations=[]`、covered=0、仅 `UNATTACHED_ANNOTATION` warning —— **51/51 pass**；**9 种合法声明**（static 多行函数、原型、带初值变量、函数指针、struct、typedef struct、多行宏、enum、auto 变量）放在普通语句附近时，仍以正确 symbol linked，且相邻语句前标签仅产生预期 UNATTACHED —— **9/9 pass**。`extra_p0_probes.py` 初次自写 oracle 把变量定义误列为“普通语句”并把 `using` alias 当已承诺声明，已按语言与 README 支持面修正后重跑；`using` 别名于原基线本就不在声明读取器支持范围（会给 UNATTACHED，不静默假阳性），不属 P0 回归。日志 `retest-p0/logs/02-extra-p0-probes.txt`。
3. **项目自带回归/测试（仅作辅助，不替代上面自有探针）**：在快照目录 `cd retest-p0/engine && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v` → **Ran 263 tests in 0.416s / OK (skipped=1)**，exit 0。拆分为：原基础 117 + 新 `test_redteam_regressions` 7 =124 基础相关全部通过；并发新增 GTest 平台测试 `test_gtest_domain` 32、`test_gtest_scan` 44、`test_gtest_xml` 63 共 139 也在同一发现中通过；唯一 skipped 是 `test_catalog` 的独立生成器 parity（因从复制目录运行找不到仓库旁 `doxygen/tools`，不是失败；原基线在仓库根已实跑该 parity）。新增 7 条测试名与实现可查快照文件；红队结论主要来自自有 6+51+9 用例。日志 `retest-p0/logs/01-unittest.txt`（SHA `5aaa384b…b1b`）。
4. **同一快照上仍未关闭项（独立实际复测）**：
   - **RT-02 CSV 注入仍复现**：R2 harness 再次 `build` + `export-csv`，解析 Title 仍为 `['=1+1','+SUM(1,2)','-2+3','@SUM(1,2),"=cmd|' /C calc'!A0",'normal']`，输出仍只有 BOM、无公式中和/警告；harness 的 RT-02 检查仍为 `FINDING`。注意 `exporters.py` 快照已有并发 GTest 附加列改动，但对此无修复。**不可把阶段 R2 写成 CSV 已修。**
   - **RT-03 verify NaN 仍复现**：harness 篡改 `stats.coveragePct=NaN` 仍 `verify` rc0；`FINDING`。
   - **RT-04 超长整数字面量仍 traceback**：仍 rc1 + 未捕获 `ValueError`；`FINDING`。
   - **RT-05 尾部 NUL 仍被纳入并 linked**；`FINDING`。RT-06 文件 symlink 与 RT-07 CSV NUL 观察仍在。
   - R2 harness 汇总：**144 检查 = 134 OK + 6 RESOLVED（全是 RT-01 六形态）+ 4 FINDING（RT-02/03/04/05）**；没有出现原正常项回归为 MISMATCH，也未把任何未修项误记为 RESOLVED。证据 `retest-p0/results/adversarial-results.json`、`retest-p0/logs/03-adversarial-run.txt`（SHA `726a22b6…7e53`）。
5. **阶段结论**：**P0 / RT-01 在 04:24:46Z 快照上可判定关闭**（6 原 exploit + 51 断言形态 + 合法声明正例 + 原 117 基础回归均通过）；**整体验收仍未通过**，因为 Medium RT-02/03 与 Low RT-04/05 等尚在该快照复现（engine-dev 称正在修，未完成不采信为已修）。待其余修复提交后需再固化新快照，重跑同一批 exploit、合法正例、catalog/确定性/原子写与全量测试；最终通过需以那时结果更新本报告。**本报告不宣布最终通过。**


## 3.2 阶段 R3 — 最终冻结快照独立复测与最终处置（2026-12-17）

**快照与完整性**：lead 通知最终冻结时刻 2026-12-17T12:38:12+08（04:38:12Z，“此后 engine-dev 不再改 engine/**”）。红队在 04:39:36Z 只读复制当前工作区到 `verification/redteam/retest-final/engine`，生成 59 个非缓存文件的完整 SHA-256 清单 `retest-final/engine-sha256.txt`（清单文件 SHA `ecfb3565431e9d432a8967fe9afca1cc129b1c988de958235c7d1f2acc49666a`）；`snapshot-time.txt` SHA `a5b9d5b5…0498`。**副本 mtime/哈希与 lead 冻结报告一致**：`cscan.py` `18b57aa4…ac98`（mtime 12:37:37）、`builder.py` `4328329d…8317`（12:35:17）、`exporters.py` `505da100…d116`（12:25:23，确实晚于 R2 快照 37 秒）、`modelio.py` `e613d662…e009f` / `verify.py` `f0bf48a1…3f9` / `config.py` `e70dd985…d9cd` / `cli.py` `81f9d95f…999b2`（后四者 12:27:52）、`tests/test_redteam_regressions.py` `2192a8e3…70f8`（12:35:37）、`README.md` `023d067e…a9c1d`（12:37:12）。04:47Z 复核当前工作区与冻结副本内容仍一致。**R3 全部命令只对该副本执行，不复测中间态；最终冻结快照之前的情况只作为 R2 历史，不算最终失败。**

**A. 自带测试（辅助）**：在副本 `cd retest-final/engine && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v` → **Ran 297 tests in 0.564s / OK (skipped=1)**，exit 0；模块分布实测：原基础 117（scanner26、requirements22、cli_exports20、build_model19、catalog16、verify14）、新增 `test_redteam_regressions` 21、GTest 域 159（gtest_domain32、gtest_scan44、gtest_xml63、gtest_cli20）=297。唯一 skipped 是复制目录运行 `test_catalog` 外部 parity 因旁侧独立生成器路径不在；不是失败也不掩盖（独立生成器 parity 在本报告 R1、以及旧 E 组 catalog 测试中均实跑过）。没有发现原有断言被删除/放宽以掩盖缺陷：自带新增 21 为新增文件；原 117 测试文件除 `test_cli_exports.py` 追加/调整对严格 JSON 新 rc2 与保护的期望外核心断言仍在；红队结论基于自有脚本与逐项实际输出，不依赖他们自报。日志 `retest-final/logs/01-unittest.txt`（SHA `34660d6f…e03`）。

**B. 最终独立探针汇总（权威 R3 结果）**：`verification/redteam/retest-final/final_checks.py`（SHA `799a8af0…b2d`）只写 retest-final/results 与临时目录，输出 `retest-final/logs/05-final-checks.txt`、`retest-final/results/final-checks.json`（SHA `b88f43db…84cb`）：**57 条检查 = 52 OK + 4 个原缺陷探针 RESOLVED（CSV 类）+ 1 个新 FINDING（仅 RT-08 FIFO）**；无 MISMATCH/ERROR。另独立 R3 的 `retest-final/logs/02-extra-p0-probes.txt`（SHA `a3d616a4…2c42b`）复跑 51 语句+9 正例全过（exit0）。逐项最终处置如下：

| 项 | 最终状态（R3 证据） | 独立实测摘要 |
|---|---|---|
| **RT-01 HIGH 语句误锚** | **Closed** | 原六 exploit 经未改 oracle 的 R1 harness 对最终快照仍全部 RESOLVED（`retest-final/results/adversarial-results.json` 中 6 条 B 组；旧脚本因契约变化在其它旧预期处报 ERROR/MISMATCH，见下注）；`extra_p0_probes.py` 51/51 语句 no loc/仅 UNATTACHED、9/9 合法声明仍 linked。新增最终 `final_checks.py`：7 个函数体内歧义指针语句（`a * b;`、`a & b;`、`a && b;`、`MyType *p;`、`MyType &r = x;`、`a * b = c;`、`a & b = c;`）均不 linked、仅 UNATTACHED；显式局部 `int *p;`、`const char *s;`、`static int *p;`、`struct Foo *p;` 仍正确 linked；文件作用域歧义声明保守按声明锚定与 README 新“已知歧义边界”一致。 |
| **RT-02 MEDIUM CSV 公式注入** | **Closed**（可逆保护策略） | 最终 `export-csv` 对 hostile 需求（`Title=1+1` 等、ID `=BADID`、Module `+mod`/Version `-ver`、title `'=lead`）实际输出 BOM+所有解析单元格公式风险为 0；`restore_csv_cell` 精确还原文检查 `=1+1`/`+mod`/`-ver`/`=BADID`/`'=lead` 等；evidence 单元格实为 `'@satisfies SSY-LLR-001` 并还原为 `@satisfies SSY-LLR-001`。1501 个对抗字符集随机串 `restore(protect(s))==s` 全过且 protect 后不触发公式风险；`-2+3` 等。`--include-tests`：最终模型 `build/gtest-demo/trace-model.json` 的 6 行 20 列导出 rc0，全部单元格风险 0，`restore`→`protect` 回到原编码，前 14 列顺序不变、后 6 列正确追加；直接 `build_trace_csv(gm, include_tests=True)` 同。模型 JSON 原文保持 `=1+1` 不被保护改写（保护只属 CSV 展示层）；demo CSV 重建与最终交付字节相同 `a57a408b…e668`。 |
| **RT-03 MEDIUM verify NaN/Inf** | **Closed** | 对最终模型分别把 `stats.coveragePct` 替为裸 `NaN`、`Infinity`、`-Infinity`、`1e999`、`-1e999`、`1e309`、4301 位正整数/负整数：`verify`、`export-csv`、`export-html` 各 **rc=2**，stderr 单行 `error: ... not valid strict JSON...`，无 Traceback，不出现 `OK:`/`Wrote`，已有输出哨兵字节不变；8 种全过。另内存 `verify_model` 直接对 nan/+inf/-inf 均返回 error（`stats.coveragePct: stored nan, recomputed 83.3`）不抛异常；`strict_json_loads` 拒绝全部 8 种、接受普通数字/字符串；四个非法 config（NaN/1e999/Infinity/5000 位整数）build 都 rc2 干净且旧输出不变；合法 config 与字符串 `"NaN Infinity 1e999"` 不误拒。 |
| **RT-04 LOW 超长整数 traceback** | **Closed** | 4301 位与 5000 位十进制整数（正/负）经模型/配置均 rc2 无 traceback、无输出破坏；`MAX_JSON_INT_DIGITS=4300` 边界。属上项同一严格 JSON 修复。 |
| **RT-05 LOW 尾部 NUL/控制字节** | **Closed** | 最终 `is_binary_bytes` 全文件：`src/late_nul.c`（9000 字节后才 NUL）与 `src/ctrl.c`（9000 字节后才 >30% 控制字节）均不进 codeFiles/codeContents/loc、不产 issues；同工作区合法长 20KB padding 的 `src/padded.c` 仍 linked；`requirements/bad.md` 与 `bad.doors.csv` 含 NUL 整文件静默跳过且不列 sources，合法 `good.md` 仍解析。 |
| **RT-06 LOW symlink 外部泄漏** | **Closed** | 外部目录 symlink、指向工作区外 `secret.c` 的文件 symlink、指向工作区内 `real.c` 的文件 symlink、broken symlink 全部跳过；唯一进入 `sources/codeContents` 是真实普通 `src/real.c`，模型文本不含 `OUTSIDE_SECRET_TEXT`、`leaked`、外部 `SSY-LLR-077`；目录 grep 正常。 |
| **RT-07 LOW CSV NUL** | **Closed** | NUL 注入的 `.doors.csv`/Markdown 均按全文件二进制规则静默跳过，不再导入含 NUL 的 ID/标题，不崩；见 RT-05 同一实测。 |
| **RT-08 LOW FIFO 阻塞（新增）** | **Open（唯一最终开放缺陷）** | 普通 FIFO 无写端候选使 `build` 阻塞 ≥2.5 秒被外部杀死（两次 3.0s/2.51s），无 FILE_READ_ERROR/无输出；与最终 README §3 第156行和 `builder.py:145` 文档串明确矛盾。详见上 RT-08。**不阻断核心追溯正确性，但阻止宣称“无缺陷/全部声明成立”。** |

**C. 回归、演示与既有保证（最终快照）**：
- 原 R1 harness 在最终快照运行的“非目标组”全部通过：A 注释43、B 锚定11 OK+6 RESOLVED、D-html5、E（确定性/原子写/catalog 等）32、F-privacy3；`final_checks.py` 的 other-regression 断言 E32/A/B/D/F 计数相符。**旧 R1 harness 是为旧契约写的**：最终对严格 JSON 已改为 rc2 而旧期待 rc1、导出拒绝写新 HTML 而旧脚本随后读不存在文件、symlink 已改为跳过而旧检查期待“旧漏洞存在”、NUL CSV 改为跳过导致旧 `requirements[0]` 索引越界；所以 `retest-final/results/adversarial-results.json` 原始复跑日志仍显示旧脚本的 2 ERROR/3 MISMATCH/1 陈旧 FINDING，这些是已修复行为使旧探针 oracle 过期，**不是产品回归**；权威最终结果由单独编写并跑通的 `retest-final/final_checks.py` + `extra_p0_probes.py` 给出（并明确在原始日志保留透明记录，不删改）。
- **Demo**：以最终 engine 从干净输出 `/tmp/redteam-final-rebuild` 重建（`--generated-at 2026-12-17T04:38:12Z`），build/verify/export×2/catalog 均 exit0；stats 12/10/2/14/1/15/83.3、gaps 008/009、orphan 099 `adm_fault_count_clear`；重建模型与交付最终模型 `bcec1e34…bf85` 除 `generatedAt`（交付 04:37:50Z vs 重建 04:38:12Z）外 JSON 完全相等，且与旧基线模型忽略时间完全相等（修文本/CSV/verify 未改变 demo 统计/追溯）；CSV 与 dox 字节相同（CSV 新 hash `a57a408b…e668` 因保护展示层、dox 仍 `24d237e7…073f`），HTML 仅生成时间不同归一后同。日志 `retest-final/logs/04-demo-rebuild.txt`（SHA `5bdc46e7…c4e`）。
- **Catalog/确定性/原子**：最终自带测试包含 16 catalog，旧 harness E32 OK（含 catalog hostile 与 16 fail-closed parity、1MiB、ids-only、固定时间字节确定、失败不覆盖旧输出和 invalid rc1 等）；最终严格 NaN 的失败写保护已在上 strict 非 JSON 检查；catalog 输出仍与独立生成器一致，未回退。
- **声明核对**：最终 README 第8/修改节称 297 tests、原117+红队21+GTest159 — 实测计数相符；称“FIFO/设备记 FILE_READ_ERROR 并跳过” — **被 RT-08 反证**。最终 demo 模型 SHA `bcec1e34…` 与 lead/报告相符。GTest 平台新增功能不在原始基础 v1 验收范围，本轮仅按 lead 请求辅助跑其 159 自带测试、检查 `--include-tests` CSV 保护与模型输出不回归；未对 GTest XML/注册表/审批声明的功能正确性做红队级独立审查。


## 3.3 阶段 R4 — RT-08 定向热修后的最终复测与最终结论（2026-12-17）

**快照身份与隔离**：lead 通知 2026-12-17T12:53:24+0800（04:53:24Z）再次冻结，此后不改 `engine/**`。红队 04:54:38Z 只读复制当前工作区到 `verification/redteam/retest-r4/engine`，59 个非缓存文件完整清单 `retest-r4/engine-sha256.txt`（SHA `500bcbf7c8b7a4fda36ba637e3f1d1049b23f3ba8ce7b2bdcee9214bbddd85d6`）；`snapshot-time.txt` SHA `4dac8aac…1b20`。相对 R3 冻结副本 `diff -rq` 仅 5 个文件变化：**`traceweave_engine/builder.py` `06f5f896b8ac633f5850c48e3fa1bf5a5dffc046fb5787aaa5ee4982a6f14437`（mtime 12:50:35）**、**`tests/test_redteam_regressions.py` `95cc56a330d916eb5a2044d3c8b15a6e05bc808f20acfa6ee0412575c917af02`（12:52:00）**、**`README.md` `66f6c18a9cdc2bef1c525467a802b719de9b4f31783c39d1d8d1c41f89df177f`（12:52:50）**、demo `trace-model.json` `524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39` 与 `audit-summary.html` `fc014a5ef61d270409f245482349c45555376e70f4a15f41aaa8cfc6d5c2069c`；`cscan.py` `18b57aa4…ac98`、`exporters.py` `505da100…d116`、`modelio.py` `e613d662…e009f`、`verify.py` `f0bf48a1…3f9`、`config.py` `e70dd985…d9cd`、`cli.py` `81f9d95f…999b2` 与全部其他文件哈希保持不变（GTest 文件亦未变，test_redteam 从21→23）。04:56:11Z 再次 `diff -rq` 当前工作区 vs 冻结副本 exit0 无差异。**全部 R4 命令只对该副本执行。**

**A. RT-08 独立复测 → Closed（核心新增证据）**：
1. **原有 57 项 R3 探针在 R4 完整重跑**：把红队自己的 `final_checks.py`（与 R3 文件字节相同，SHA `799a8af0…b2d`）对 R4 副本运行，日志 `retest-r4/logs/05-final-checks.txt`（SHA `f325a482…a3eb`），结果 `retest-r4/results/final-checks.json`（SHA `f51712e6370e44eb86f1f72766cb8ee82ca4907d3213b7f6a31aeca69e530362`）：**57 项全部满足 = 52 OK + 5 个带 finding 标志的探针全部转为 RESOLVED（4 项 CSV 防护 + 1 项 RT-08 FIFO），0 FINDING / 0 MISMATCH / 0 ERROR**。其中 FIFO 探针实测 `(timed_out=False, rc=0, 0.07s)`，不再超过 2.5s 超时。
2. **红队另写 R4 强化探针（不采信开发测试）**：`retest-r4/r4_extra_checks.py`（SHA `ee5542733d140106b53537fcec25077b2bc0ea363d132d153569458651b32d75`）在同一 workspace 同时放入普通 `src/real.c`（带 `@satisfies SSY-LLR-002`）、无写端普通 FIFO `src/pipe.c`（`os.mkfifo`）、已绑定且保持打开的 AF_UNIX socket 路径 `src/sock.c`，执行快照 CLI `build`，结果日志 `retest-r4/logs/02-r4-extra-checks.txt`（SHA `0c6adb96…a354`）、`retest-r4/results/r4-extra-checks.json`（SHA `a3dde340d63ccb0fb0bc4d4ce3272df0a04d8388d831ab1595c8c4b1d100b403`）：**3/3 OK**：① 子进程 **0.073 秒返回 rc0**（外层 5 秒未触发），模型写出；② `sources.codeFiles=['src/real.c']`、`codeContents` 仅 `src/real.c`、唯一位置 `(src/real.c, real_fn, linked)`、`covered=1`，FIFO/socket 无一进入模型/位置/源码内容；③ `issues` 恰 2 条、均 `code=FILE_READ_ERROR,severity=error`，file 分别 `src/pipe.c`（消息 `...not a regular file; skipped`）与 `src/sock.c`（macOS 消息 `...Operation not supported on socket; file skipped`）；正常 `real.c` 仍工作、模型 `stats.issues=2`。
3. **根因修复核对**：最终 `builder.py:148–160` `flags = O_RDONLY | O_BINARY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC`（后三者用 `getattr(...,0)`），`os.open` 立刻返回 fd；`os.fstat(fd)` 后非 `S_ISREG` 即 `os.close(fd)` 并 append `FILE_READ_ERROR`，不会读内容。R3 的阻塞路径（无 O_NONBLOCK 的 open 等 fstat）被移除。socket 在 macOS 的 `os.open` 直接报错也由 `except OSError` 记同一 error code 并跳过，不崩不挂。
4. **测试/文档/兼容**：副本自带 `Ran 299 tests in 0.722s / OK (skipped=1)`（`retest-r4/logs/01-unittest.txt` SHA `2ed35500…cb33`）；模块计数实测 299 = 原基础 117 + `test_redteam_regressions` **23** + GTest 159（其余模块不变），新增 2 条即无写端 FIFO 子进程构建/特殊 socket 回归，原断言未删；唯一 skipped 仍是复制目录 catalog 外部 parity 的环境跳过，不是失败。README `66f6c18a…` 改为 299 计数并补 O_NONBLOCK/RT-08 修复说明；旧 claim FIFO→FILE_READ_ERROR 现为真。未发现为通过验收而弱化测试或隐藏问题的证据（新增测试文件内容可查 `retest-r4/engine/tests/test_redteam_regressions.py`）。

**B. 原 RT-01..07 仍全部 Closed**：同一 R4 `final_checks.py` 的 A/C 组与回归全过：CSV 对抗 1501 串+hostile 导出+evidence/`--include-tests` 可逆保护；严格 JSON 8 种坏 token×3 CLI 全 rc2 无 traceback、内存 nan/±inf 拒绝、非法 config 4 例；晚 NUL/控制比例、NUL CSV/MD、全部 symlink 跳过；原6 exploit+扩展51/51+合法9/9、歧义指针7 条拒绝、显式局部指针4 条 linked；确定性/原子/catalog E32、A43、D-html5、F-privacy3 全 OK。`final-checks.json` 无任何非通过项。R4 旧 R1 harness 原始跑仍只是为旧契约写的探针产生过期 ERROR/MISMATCH，与 R3 相同，不作为判定；R4 权威独立脚本无异常。

**C. Demo、可复现性与产品哈希（R4）**：用最终 engine 从 examples 重建到干净 `/tmp/redteam-r4-rebuild`，`--generated-at 2026-12-17T04:53:14Z`、`--demo`（日志 `retest-r4/logs/04-demo-rebuild.txt` SHA `5d7c3c07…2297`）：build/verify/export-csv/export-html/catalog 全部 exit0；重建四产物与交付 `retest-r4/engine/build/demo/*` **全部逐字节相同**：模型 `524f4012…6e39`、CSV `a57a408b…e668`（与 R3 相同）、HTML `fc014a5e…069c`（仅因生成时间改变）、dox `24d237e7…073f`（不变）。模型 `generatedAt=2026-12-17T04:53:14Z`，stats `12/10/2/14/1/15/83.3`，gaps `SSY-LLR-008/009`，orphan `SSY-LLR-099 @ adm_fault_count_clear`；R4 模型去除 `generatedAt` 后与 R3 重建及 R1 原基线模型完全相等（热修不再改语义）；verify rc0。CSV/dox 哈希与 R3 相同，证明修复仅影响 FIFO 处理路径与生成时间戳/README，不改变追溯/导出结果。报告哈希与 lead 提供的新模型 `524f4012…`、HTML `fc014a5e…` 一致。

**D. R4 最终裁决**：**通过（最终冻结快照核心验收项，无开放 Blocker/High/Medium/Low 发现）**。RT-01..08 全部 Closed；无失败/回归；没有新的绕过发现。仍保留 §6 的范围性残余限制（未真实跑 Excel/Doxygen/DOORS/目标平台等），本结论不是认证或需求正确性声明。


## 4. 已确认非问题 / 正常边界（避免过度指控）

以下为独立探针中实际通过或边界符合文档的项，不计为缺陷：

- **解析词法与标签**（43 项 A 组均 OK）：大小写敏感；`@satisfiesfoo`/`@satisfies_x`/`@Satisfies`/`satisfies` 不识别；`@satisfies:`、空值、`TBD`、仅有 `SSY` 等触发 `EMPTY_SATISFIES` 且不产位置；冒号后合法 ID、逗号/分号/空白/括号多 ID 正确；尾逗号不造空位置；同一标签重复 ID 按 README 明说每个 token 产生独立位置（这会在同一标签重复写时重复计数，属已声明设计，本次未列为缺陷但建议用户注意）；`\satisfies` 与 `at satisfies` 均生效；`SSY-LLR-0010` 不误配 `SSY-LLR-001`，畸形延长 token（如 `SSY-LLR-001x`）作为独立 orphan，绝不截断成已有 ID（这是边界安全的正向）；小写不匹配变 orphan/空；中文相邻仍按 ASCII token 识别；BOM/CRLF 行号与 codeContents 原始换行正确；三行标签、块/行组、多组同锚正确；`/**...*/` `//` 各组/空行拆组正确；EOF-only 标签 `UNATTACHED` 不造位置。
- **字符串/字符/raw 字符串伪标签**：普通双引号、转义引号、char 转义、`R"tag(...)tag"`、`u8R"d(...)d"`、反斜杠续行内 `@satisfies`/`/*` 不被当注释或标签；字符串里的 `/*` 不吞后续真实注释；含转义引号 char 后的真实块注释仍被正确识别（正向）。
- **嵌套块注释**：按 README 最近 `*/` 结束，非 C 嵌套；内部文本成为代码 token 后按正常后继读取，未崩。
- **合法声明正例**（11 项 B 组 OK；`__attribute__((noinline))`、static 多行函数定义、原型、数组/函数指针变量、`typedef struct{} Alias`、enum、多行 `#define`、C++ template、限定方法 `Alert::update` 均 linked 且 symbol/行号/签名正确。`[[nodiscard]]` 前缀等约 6 个未知前缀未做成 linked，但它正确给 `UNATTACHED_ANNOTATION`（不静默假阳性）；README 明示属性支持为 `__attribute__`/`__declspec`，`[[...]]` 属未承诺的 C++ 形态，记为限制/后续支持而非本报告缺陷。
- **需求导入**：CSV 未闭合引号、非法中间引号→`INVALID_CSV` error；非法 UTF-8→`INPUT_DECODE_ERROR`；缺 ID 列/空文件/仅空行→`MISSING_ID_COLUMN`；均 rc0 + 明确 error issue + 零需求（building fail-open 但文档明示由上游消费 issues；并非崩溃或静默无诊断）。重复 ID 保留首条 + warning；空 ID skip + warning；非模式 ID 原样导入 + warning（实测连 `bad id` 也导入，是文档设计的权威快照策略）。极大 10,000,001 字符字段被 csv 上限捕获为 `INVALID_CSV` 不 traceback；10,000,000 级别限制可用。`>10MiB` 仅测此边界。中途坏行保留此前有效行并记 error，符合 README。
- **Markdown**：围栏伪标题不入 LLR、更深子标题为独立需求并保留父正文、重复 ID warning、非 `requirements/` 目录 md 忽略；标题 `_strip_id_from_title` 会清理 `*` 等装饰符号（`Top *one*` → `Top one`），不会引入 HTML 标记。
- **HTML 导出安全性**：用 `XSS='<script>alert(1)</script><img src=x onerror=alert(2)></style><svg onload=alert(3)">"\' & javascript:alert(4)'` 注入项目名/描述/基线、CSV 的标题/正文/Module/Version/Status/Object ID 再 `export-html`：`HTMLParser` 结果只含导出器自带合法标签（html/head/meta/title/style/body/main/header/h1/p/strong/div/span/h2/h3/b/table/thead/tbody/tr/th/td/br/ul/li/code），1 个 style（固定 CSS），无 `script`/`img`/`svg`、无任何 `on*`/`src`/`href`/`action` 属性、无 `http(s)://`/`url(`；`<script` 以 `&lt;script&gt;` 出现，`onerror=` 仅文本。证据 `results/hostile-export.html`。**无 CSP**：README 只明确承诺内联 CSS、无脚本无外链，没承诺 CSP；在“静态离线自包含、无 JS、所有模型文本转义”前提下，未发现可利用 XSS。可作为 Defense-in-depth 加 CSP meta 或 CSP 响应头，但 headless file 下 CSP 保护有限，不列缺陷。
- **verify 篡改矩阵（除 RT-03/04）**：改 `stats.covered` 11、`coveragePct` 83.4、`validLocations` 15、`covered` 为 float 10.0、`coveragePct: true`、`+Infinity`；重复/非顺序 uid；缺 location.signature；缺 stats.coveragePct；缺顶层 gaps；linked 位置指向不存在 req；linked 改 orphan；改 gap title；重复 requirement id；给 orphan 记录加未知字段（导致 orphans 投影不等）均 rc1 有原因，非 traceback。**证据 JSON 可查 `[D-verify]` 每条**。`evidence` 文本篡改、`codeContents` 文本篡改仍 rc0 是 README 明说 verify 不重读原源码/只核 codeContents 键集合的自洽边界，不计缺陷；不能把 verify 当源码真实性证明（文档已承认）。`ORPHAN_REFERENCE` 的 severity、evidence/tag/rawValue 语义一致性未被逐项重算；未据此声称模型内容真实。
- **确定性与原子写**：固定 `--generated-at --name` 时，文件创建/traversal 顺序不同（交换文件及嵌套目录创建顺序）构建出模型、CSV、HTML 三字节均相同；只改 generatedAt 时模型仅 generatedAt 变化；两次默认时间构建仅 generatedAt 不同；README 声称唯一非确定性来源成立。对无效模型执行 `export-csv`/`export-html`：rc1、原已存在输出哨兵字节完全保留；build missing config rc2 旧输出保留；未见 `.tmp` 残留；无异常 traceback（除 RT-04 超长整数）。成功原子替换无法模拟电力故障，仅观察实现 mkstemp sibling + os.replace（modelio.py）与失败路径行为。
- **Doxygen catalogue 生成器**：对真实 demo 快照独立生成与引擎生成均与交付 `requirements.dox` 字节相同（hash 24d…）；含恶意标题/正文（`@requirement ROGUE`、`\endverbatim`、`<script>`、`*/`、`@@`、`\\`、反引号、markdown link）、中文/非安全标点、多行/CR、空 title 的 4 行样本，引擎/独立生成器 rc0 且 byte-identical；decl 共 4 条排序 `001,003,005,010`，正文没有新增 `/// @requirement` 行，`@requirement` 在 data 中为 `@@requirement`，`\` 命令被双写、`<script>`→`&lt;script&gt;`。`--ids-only` parity 且无正文/title。16 类非法输入（空/仅表头/坏列名/少列/重复/大小写冲突/ID 非法字符、过长、空、前导空格/控制字符/非法 UTF8/未闭合引号/非 ASCII ID）引擎与独立工具均 rc2、旧输出哨兵不变、无 traceback。控制字符出现在不输出的非 Title/Text 列二者均接受（文档只承诺 Title/Text）。1 MiB 字段输出 >1MiB 成功、与独立 hash 相同。错后缀 `.txt` rc2 不创建；snapshot==output rc2 不改输入。结论：未发现 catalogue 注入/不一致/失败覆盖问题；实际 Doxygen 解析效果未重跑，仅引擎+独立生成器字节层。
- **隐私范围（设计使然、不是隐藏漏洞）**：交付 demo 模型 `codeContents` 10 文件共约 86,662 字节（模型内全部扫描源码，含未标注内容），与 examples 原文件解码后全等；普通（非 `--demo`）构建也默认写入全部源码（实测 `SECRET_PROPRIETARY_SOURCE` 进入 codeContents）。交付 `audit-summary.html` 未内联完整 codeContents 源码正文（抽查长源码行不在 HTML），只含声明/签名/标题/元数据；但模型 JSON 本身是完整源码副本。README/03/04 已披露演示便利与生产数据分类要求；本机工具无网络上传、无遥测，不夸大为服务器泄密。**建议**：把 `trace-model.json` 当受控源码资产管理，分享 HTML 也会暴露需求标题/符号/签名；生产应提供不含 codeContents / 受控片段开关并经数据分类批准（目前基础引擎无该开关）。

## 5. 独立重跑统计与证据索引

- **对抗探针**：**阶段 R1（原基线）**：`verification/redteam/adversarial_checks.py`（当前 SHA `e7108deff568e214a227db0d68ee37c247a088b03b97c6a350eef6a15d522419`；支持 `TW_ENGINE_DIR`/`TW_RESULTS_DIR`，缺省只写 verification/redteam）。`verification/redteam/baseline-results/adversarial-results.json`（SHA `33c7b0c32d9e5200bfed48b1c4436c07584e1826b61bafbfeba27590cee5f28a`）：**144 条检查 = 134 条符合预期 + 10 条已确认 FINDING**（6 条 RT-01 的语句形态 + 1 条 RT-02 CSV + 2 条 D-verify 即 RT-03/RT-04 + 1 条 RT-05）；另有 3 项记录为正常观察但列作隐私/加固提示（文件 symlink、非 demo codeContents、CSV NUL 等不增加 FINDING 数）。分组：A 注释 43 OK；B 锚定 11 OK+6 FINDING；C 导入 12 OK+1 FINDING；D-html 5 OK；D-verify 24 OK+2 FINDING；E 可复现/原子/catalog 32 OK；F workspace 4 OK+1 FINDING；F-privacy 3 OK。**阶段 R2（04:24:46Z 修复快照）**：**134 OK + 6 RESOLVED + 4 FINDING**，见 §3.1。`verification/redteam/results/adversarial-results.json` 保留第一次运行（SHA `9e80c76e…a829`，旧标签规则下同摘要 134 OK+10 FINDING）；以 `baseline-results/` 为准。**不是“所有对抗都失败”；核心解析绝大多数符合，R1 的语句兜底系统类错误在 R2 已修。**
- **日志/脚本/哈希**（`shasum -a 256`，2026-12-17T04:26Z 左右最终版本；R1 基线用当前脚本重跑对齐）：
  - `verification/redteam/logs/01-baseline.txt` `187c9a7f4e57f14df9676cbab82b2c5f09915f7250ba748eba5a445bbae69314`
  - `verification/redteam/logs/02-ancillary-tests.txt` `7b6c5c296557dab30a1c065d0e967f0961b34563f13015d35c0baf6703318784`
  - `verification/redteam/logs/03-adversarial-run.txt`（R1 原基线最终重跑）`135a5125b1c95b2f466d4bedaa3e0359ce840201192539ea0397cc6ab179418a`
  - `verification/redteam/baseline-results/adversarial-results.json`（R1 规范结果）`33c7b0c32d9e5200bfed48b1c4436c07584e1826b61bafbfeba27590cee5f28a`；历史首跑 `verification/redteam/results/adversarial-results.json` `9e80c76e33a6b79b62c1791d70df52193e96d368b4f7efb93d5ac8ec4c6aa829`（实际前缀见 §3.1）
  - `verification/redteam/adversarial_checks.py` `e7108deff568e214a227db0d68ee37c247a088b03b97c6a350eef6a15d522419`
  - **R2**：`retest-p0/engine-sha256.txt` `7c4d4bea7298483a5cf6491766ad0d969d30df54c3962333dbf75ff0f87e8b04`；`retest-p0/results/adversarial-results.json` `15f8a7979597da178a3f47e884045400568e31e2cda7606f850f39c0ab76f15d`；`retest-p0/logs/03-adversarial-run.txt` `726a22b6d85ed03cd3798930eb76b7229dd4e6e4cf79fccf952ffce534cc7e53`；`retest-p0/logs/01-unittest.txt` `5aaa384b7d5558d0a370493b21bf63fa5ef4f7dad50a2d4ffe56a16cca5a1bbb`；`retest-p0/logs/02-extra-p0-probes.txt` `a3d616a460dd19b49f1f0a002c74eb2d8b4cf24dbabe310fd04cf379a702c42b`；`retest-p0/extra_p0_probes.py` `50ad564473d121282d1d0fd560b8f992426fc1fad08701f8684ab2a7276a94d0`；`retest-p0/engine/traceweave_engine/cscan.py` `07f3b9e36c2df5e5fd82ef9c57d9021f7c5a71da6db4baa07d3dd6c8f566ff4a`；`retest-p0/engine/tests/test_redteam_regressions.py` `9fc9a6700928fd194ab2c3c14619979059946d507cdae671056ddfc8554698e3`
  - **R3 最终冻结（2026-12-17T04:38:12Z 冻结 / 04:39:36Z 复制）**：`retest-final/engine-sha256.txt`（59 文件清单）`ecfb3565431e9d432a8967fe9afca1cc129b1c988de958235c7d1f2acc49666a`；`retest-final/final_checks.py` `799a8af066613d2511e051f8fd55ac9c239a3696c20ce11de590c411bbe76b2d`；`retest-final/results/final-checks.json` `b88f43db405c0c8b1d03c02fa1502774e94d03f90d3b63505d6f215975684cb4`；`retest-final/logs/05-final-checks.txt` `4f1d3642de704adb3677ba02da29440c7d60e9db291ac8f4f62da9d24e7706d0`；`retest-final/logs/01-unittest.txt` `34660d6fa427c157bc0eadfb8967463675f58cc3d26dac0a930686eca0416e03`；`retest-final/logs/02-extra-p0-probes.txt` `a3d616a460dd19b49f1f0a002c74eb2d8b4cf24dbabe310fd04cf379a702c42b`；`retest-final/logs/04-demo-rebuild.txt` `5bdc46e7831d0782b883a0d2a89b498cadf8df7ab037dd85ffbb72b1ca659c4e`；旧 R1 harness 原始 R3 输出 `retest-final/logs/03-adversarial-run.txt` `96dd7ffa6b428dc88dbd1055571c4720a006db54815be2d2e11ae0ae34a70f57`（旧 oracle 过期，仅留痕，不作最终判定）；`retest-final/results/adversarial-results.json` `ebc3ffd5f68ef8f35423e8cb8bced36a99706114717765a55effbcba9f89b650`；最终 demo 模型 `bcec1e3403e5e4c373d1fbcf30c260772f2246e2b788dfeed718e78071b5bf85`、CSV `a57a408be53bbf537141377254bdebea2227ed5bc2a0abb6a2bd46bc8db5e668`、HTML `b043217667adbd42410e4a35ede944d05d40333cefdad9e045edf3eeb18d1a94`、dox `24d237e7af45880a58bf82626f05a05b12e321f1547c487f27d51580007a073f`。
  - **R4 最终冻结（04:53:24Z 冻结 / 04:54:38Z 复制）**：`retest-r4/engine-sha256.txt`（59 文件）`500bcbf7c8b7a4fda36ba637e3f1d1049b23f3ba8ce7b2bdcee9214bbddd85d6`；`snapshot-time.txt` `4dac8aac022b3783f86a8b428a6f84dca3ddf88a1d31ff42f5d5f62ec9771b20`；`retest-r4/final_checks.py` `799a8af066613d2511e051f8fd55ac9c239a3696c20ce11de590c411bbe76b2d`；`retest-r4/r4_extra_checks.py` `ee5542733d140106b53537fcec25077b2bc0ea363d132d153569458651b32d75`；`retest-r4/results/final-checks.json` `f51712e6370e44eb86f1f72766cb8ee82ca4907d3213b7f6a31aeca69e530362`；`retest-r4/results/r4-extra-checks.json` `a3dde340d63ccb0fb0bc4d4ce3272df0a04d8388d831ab1595c8c4b1d100b403`；`retest-r4/logs/01-unittest.txt` `2ed35500eb78806a11c8ee86fdde5e6ecccc4a26881ddfe5d28474c82da3cb33`；`retest-r4/logs/02-r4-extra-checks.txt` `0c6adb9623003283f1738419fa51dc06f2e7414c2a9d938426e31277a887a354`；`retest-r4/logs/05-final-checks.txt` `f325a4826667f350ebdbb7cdcc5851062d1666d0c75f453fabb3d08d806aa3eb`；`retest-r4/logs/04-demo-rebuild.txt` `5d7c3c0745023022ef3ae9a055960773bc050e3e3312522ab75517966d172297`；`retest-r4/logs/06-freeze-recheck.txt` `bd2ef8dcc8dd230006a4ff1708e3a21cabf6ef6fcc2e7e1d7b47b72e48166b1c`；`cscan.py` `18b57aa4…ac98`、`builder.py` `06f5f896…4437`、`exporters.py` `505da100…d116`、`modelio.py` `e613d662…e009f`、`verify.py` `f0bf48a1…3f9`、`config.py` `e70dd985…d9cd`、`cli.py` `81f9d95f…999b`、`tests/test_redteam_regressions.py` `95cc56a3…7af02`、`README.md` `66f6c18a…df177`；最终 demo 模型 `524f4012…6e39`、CSV `a57a408b…e668`、HTML `fc014a5e…069c`、dox `24d237e7…073f`。
  - 原始 engine 清单 `verification/redteam/snapshot/engine-sha256.txt` `b4c0b36cc4f2d06e77ad01f73cd24b96276a2edb21e233a88206b825cc20f2cc`
  - 文档快照（供交叉核对）：`docs/proposal/00-technical-proposal.md` `ed7daa7638283bfe63b35a8c693b92edd112c015f39f45f0f3e220a883eb86e4`；`docs/proposal/03-architecture.md` `6eb48c09eaa0e124b54f7620fc8844c89c0bac0053280152bbc37d5e7fb9fdb1`（提案可能由其他组更新，本报告只引上述哈希时刻内容）。
- **最小复现环境**：Python 3.14.6 `/opt/homebrew/bin/python3`，macOS arm64；无网络；基线源码 `verification/redteam/baseline/engine`。`PYTHONDONTWRITEBYTECODE=1 TW_ENGINE_DIR="$PWD/verification/redteam/baseline/engine" python3 verification/redteam/adversarial_checks.py`；或直接 `PYTHONPATH=verification/redteam/baseline/engine python3 -m traceweave_engine build ...`。
- **阶段边界**：R2 只对 04:24:46Z 复制出的 `retest-p0/engine` 快照负责；工作区之后若再被改动不自动包含。阶段 R1 的所有 HIGH/MEDIUM/LOW 证据仍保留于 `baseline/engine` 与 `baseline-results`；不得用 R2 的 RT-01 关闭推导 RT-02/03 已关闭，它们在同一快照明确仍为 FINDING。
- **阶段边界（最终）**：R3 只对 04:39:36Z 复制出的 `retest-final/engine`（04:38:12Z 冻结）负责，当时 RT-01..07 Closed、RT-08 Open、有条件通过；**最终判定为 R4 04:53:24Z 冻结快照（04:54:38Z 复制 `retest-r4/engine`）**：RT-08 定向热修经独立复测 Closed，全部 01..08 Closed，核心验收通过。不得把 R4 结果倒推成 R1/R2/R3 当时已修好。

## 6. 残余未覆盖与后续验证建议

1. **修复后复测**：RT-01 六形态 + 合法声明正例防止修复误伤；RT-02 CSV 实际 Excel/LibreOffice 行为与转义策略；RT-03 NaN/Inf；RT-04 极端 JSON；RT-05 8192 后 NUL；RT-06 symlink 政策；完整 117+新增 tests、demo 数值/哈希、catalog parity。复测需固定新提交哈希，不混用当前 worktree 与基线。
2. **模糊/属性测试未穷尽**：本次 144 检查是定向高价值用例，不是形式化覆盖；C++ 更复杂声明（宏生成、条件编译、模板特化、lambda、operator overload、命名空间别名、用户定义字面量、多声明符、位域、复杂属性）仍可能误锚/漏锚；建议对 `parse_declaration` 做更多 statement-vs-declaration 差分、随机 token 模糊与 ASan 类无崩溃（纯 Python 至少无 traceback/时间爆炸）。
3. **性能/资源**：只测 10,000,001 字符字段与 1 MiB catalogue 字段，未跑超大仓库/10^5 标注/深度嵌套内存；单进程 stdlib 无超时限制；不可把本报告当吞吐保证。
4. **真实验证环境**：真实 DOORS/DXL、Doxygen 1.18 原生 XML、Windows/Linux、真实 Excel 和外部链接未在本轮独立重跑；提案 02 的 doxygen 原生关系、05 的 GTest 真运行仅继承/抽样文档与配套单测，不是红队重新做的端到端认证。
5. **其他模块与未来生产化声明**：web/studio/扩展、发布清单与 bundleId、版本差异、权限/审批/签名、数据分类制度不在基础 v1 engine 本轮范围；不因本报告对它们作任何通过判断。
6. **R3 阶段残余（历史）**：R3 时 LOW RT-08 FIFO 阻塞开放；已在 R4 定向热修后关闭（§3.3）。
7. **R4 最终残余边界**：最终无开放 Blocker/High/Medium/Low 发现；原 RT-01..07 与新增 RT-08 均 Closed。仍未真实运行 Excel/LibreOffice（CSV 防护按公式触发前缀语义、可逆性和随机/定制对抗串验证；非 ASCII 前导空白/零宽字符等表格软件特例未实测，不作绝对保证），未重跑真实 Doxygen/DOORS/真实仓库/Windows/Linux；GTest 159 测试仅辅助运行并检查 `--include-tests` CSV/模型不回归，其领域正确性未做红队级审查；大规模性能/长时间稳定性未验。R4 FIFO/socket 探针仅在 macOS Python3.14.6 本地运行；`O_NONBLOCK/O_CLOEXEC/O_NOFOLLOW` 用 getattr 兼容但目标 Windows 行为未实测。本报告不构成认证、需求正确性或适航审定声明。

---
**一句话给决策者（R4 最终）**：最终 R4 冻结快照（04:53:24Z）上，原红队全部 HIGH/MEDIUM/LOW 验收缺陷 RT-01..07 与此前新增 LOW RT-08（FIFO 阻塞）均已由红队独立探针关闭；299 自带测试、demo 四产物逐字节重建、确定性/原子写/catalog、原正例与新增合法声明回归通过，无开放发现 → **按最终冻结快照的核心验收范围，结论为通过**；残余边界见 §6，不构成需求正确性/认证声明。
