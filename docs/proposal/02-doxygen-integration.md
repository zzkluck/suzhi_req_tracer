# 02 Doxygen 集成实测与原型验证

> 工作包：SSY TraceWeave（溯织）需求 ↔ 代码追溯 · Doxygen 集成  
> 实测日期：2026-12-17（Asia/Shanghai）  
> 范围：仅验证 Doxygen 对 C 注释、原生 requirements 与 ALIASES 的行为，以及 DOORS CSV 侧车生成器原型。**未接触真实 DOORS、未执行 DXL、未验证目标内网的安装包。**

**证据标记**：**【实测】**表示本次真实运行并留有原始输出；**【文档】**表示来自官方手册或程序自带注释；**【建议/推断】**表示设计判断，不是实测结论。除特别注明外，路径相对仓库根目录。

## 0. 执行摘要

1. **【实测】Doxygen 1.18.0 可以直接承接用户现有源码：源码只写 `@satisfies`、不改一行，额外把 DOORS 快照生成的纯注释 `.dox` 作为 `INPUT`，原生 requirements 追溯即可成立。** 主闭环中 5 条 DOORS 需求全部进入 XML；`SSY-LLR-003` 由 `fuel_monitor_update` 满足；没有代码引用的 4 条需求仍保留在目录中，表现为没有 `<satisfiedby>` 子项；Doxygen 退出码 0，告警日志 0 字节。原始证据在 [lab-require](../../doxygen/lab-require/)。
2. **【实测】1.18.0 的原生命令不是本次发明或 ALIASES 模拟。** 官方手册列出 `\requirement`、`\satisfies`、`\verifies` 命令族；本次实测了 `@requirement` 声明、`@satisfies` 与 `\satisfies`（**未单独实测 `\verifies`**），并确认默认 `GENERATE_REQUIREMENTS = YES`。仅有源码 `@satisfies SSY-LLR-003` 而没有需求目录时，会告警 `Reference to unknown requirement 'SSY-LLR-003' found`；该引用仍写入成员的 `<satisfies>`，但不会凭空产生需求实体。默认 `WARN_AS_ERROR=NO` 时退出码仍为 0。
3. **【实测】只要 `@requirement` 出现在独立的纯注释输入中，无需绑定函数或 page，即可形成目录实体。** 语法 `@requirement <id>`，可带 `(title)`。生成器的 `///` 行注释写法、`INPUT` 与 `FILE_PATTERNS` 已通过真实 Doxygen 运行验证。详见第 2、3 节。
4. **【实测】Doxygen 1.9.8 没有这条原生能力。** 裸 `@satisfies` 报 unknown command；把新的原生目录喂给 1.9.8，结果是 rc=0、无告警、没有需求实体（静默无效，不能靠退出码发现）。旧版只能用 `ALIASES` + `\xrefitem` 得到非结构化文本交叉引用，或升级/自带 1.18.0，或使用独立扫描器。详见第 5 节。
5. **【实测的坑】在 1.18.0 给 `satisfies` 定义 ALIASES 会覆盖内建命令，且没有报错。** XML 悄悄退回旧的 `<xrefsect>` 形态，`requirements.xml` 不再生成。因此原生模板明确留空 `ALIASES`，旧版 alias 片段不得混入。
6. **【实测】原生每条 `@satisfies` 只认一个需求 ID。** 多 ID 必须每条命令一个 ID，可分多行重复；逗号或空格后的第二个 ID 会被 Doxygen 当作 `<requirement>` 元素的链接描述文字，**不会形成第二个追溯关系**。旧版 xrefitem 则只保存整段自由文本，没有按 ID 的结构。统一约定“一行一条、一条一个 ID”是跨版本最稳妥的合同。
7. **【建议】推荐边界**：Doxygen 1.18.0 作为 CI 权威代码侧事实源；DXL 负责 DOORS 侧导出；离线 CSV→生成目录→`.dox` 作为只读构建产物；薄适配层做 XML 规范化、未知/悬空/缺口检查；可选轻量直接扫描仅做 IDE 即时预览、注释行定位，不进入权威结论。Doxygen 不是 DOORS 连接器，也不应把“能生成追溯表”宣传为 DO-178C 工具鉴定或合规认证。

## 1. 实测版本、可信度与可复现入口

| 项目 | 实际观测 |
|---|---|
| 新版 | 官方 GitHub Release `Release_1_18_0` 的 `doxygen-1.18.0-mac-arm.zip`，解压运行 `--version`：`1.18.0 (8e760943e5d9581a444cf327f43a0b4d20d29482)`；macOS 26.3 arm64 原生运行。下载 zip SHA-256 `31d1c74467a9f6f456b4e6a4eff0c03e93d1ffa92da5fdf2d53a2f14ebaabbd7`。 |
| 旧版对照 | 官方 Release `Release_1_9_8` 的 `Doxygen-1.9.8.dmg`，SHA-256 `028d120e4baea55005c7ec1086bbbd56802730bcf80f99d730b56cbb5816f197`；内含 x86_64 Doxygen，macOS 上经 Rosetta 运行，`--version`：`1.9.8 (c2fe5c3e4986974eb2a97608b24086683502f07f)`。 |
| 未实测范围 | Windows/Linux 二进制、1.8.x、1.17.x、1.18.0 之后的版本、C++/Java/Python 等语言、目标内网的构建链。**最低引入版本只确认“1.18.0 有、1.9.8 没有”；不能据此声称所有 1.17 或更早版本都无。** 上线前在目标 OS/CI 用同一 lab 复跑。 |
| 生成器环境 | Python `3.14.6`，仅标准库、无网络。脚本不安装/下载 Doxygen；Doxygen 二进制由 CI 工具链单独固定。 |
| 官方语义依据 | [Doxygen commands: requirement/satisfies/verifies](https://www.doxygen.nl/manual/commands.html#cmdrequirement)、[config: GENERATE_REQUIREMENTS / REQ_TRACEABILITY_INFO](https://www.doxygen.nl/manual/config.html)；本报告结论以真实运行输出为准。 |

产物地图：

| 路径 | 用途 |
|---|---|
| [Doxyfile.template](../../doxygen/Doxyfile.template) | 推荐：Doxygen 1.18+ 原生 requirements CI 配置模板；已替换占位符后实测 rc=0。 |
| [Doxyfile.legacy-1.9.template](../../doxygen/Doxyfile.legacy-1.9.template)、[aliases-legacy-1.9.cfg](../../doxygen/aliases-legacy-1.9.cfg) | 仅旧版 1.9.x 的降级 ALIASES 配置；不能用于原生目录。 |
| [doors_csv_to_requirement_catalog.py](../../doxygen/tools/doors_csv_to_requirement_catalog.py) | 可复用、纯标准库、确定性的 DOORS CSV→`.dox` 生成器。 |
| [test_doors_csv_to_requirement_catalog.py](../../doxygen/tools/test_doors_csv_to_requirement_catalog.py) | 12 个离线回归测试，覆盖正常/确定性/注入转义/失败不覆盖旧输出。 |
| [lab-require/](../../doxygen/lab-require/) | **最高优先级闭环证据**：原始快照、生成 `.dox`、Doxyfile、原始 XML、空告警日志、负向用例、生成器测试日志。 |
| [lab/probes/](../../doxygen/lab/probes/) | 1.18.0 与 1.9.8 的 unknown、原生多 ID、旧版 alias 对照原始 XML/日志；`summary.txt` 为提取摘要，`run-summary.log` 为退出码。 |

---

## 2. 最高优先级闭环：DOORS 快照 → 自动生成需求声明侧车 → Doxygen 原生追溯

### 2.1 实测命令与结果

从仓库根目录执行（生成器与 Doxygen 均为离线本地程序）：

```sh
python3 doxygen/tools/doors_csv_to_requirement_catalog.py \
  doxygen/lab-require/doors_snapshot.doors.csv \
  -o doxygen/lab-require/generated/requirements.dox
# 实际输出：generated 5 requirement declarations -> doxygen/lab-require/generated/requirements.dox
# 实际退出码：0

cd doxygen/lab-require
/path/to/doxygen-1.18.0 Doxyfile.require
# 实际退出码：0；warnings.log 为 0 字节；stdout/stderr 均为空（QUIET=YES 时告警只进 WARN_LOGFILE）
```

实际输入源码 [fuel_monitor.c](../../doxygen/lab-require/src/fuel_monitor.c) 保持普通 Doxygen C 注释，**没有 `@requirement`、没有 page、没有任何源码改造**：

```c
/**
 * @brief Evaluate the fuel quantity input and drive the low-fuel output.
 * @satisfies SSY-LLR-003
 */
int fuel_monitor_update(int fuel_quantity)
{
    const int low_fuel_threshold = 12;

    return fuel_quantity >= 0 && fuel_quantity < low_fuel_threshold;
}
```

Doxygen 配置 [Doxyfile.require](../../doxygen/lab-require/Doxyfile.require) 中与本闭环直接相关的项（均为实际运行值）：

```ini
INPUT                  = src generated/requirements.dox
INPUT_ENCODING         = UTF-8
FILE_PATTERNS          = *.c *.h *.dox
RECURSIVE              = YES
EXTRACT_ALL            = YES
EXTRACT_STATIC         = YES
GENERATE_HTML          = NO
GENERATE_LATEX         = NO
GENERATE_XML           = YES
XML_OUTPUT             = xml
XML_PROGRAMLISTING     = YES
GENERATE_REQUIREMENTS  = YES
REQ_TRACEABILITY_INFO  = YES
WARN_LOGFILE           = warnings.log
WARN_AS_ERROR          = YES
# 没有 ALIASES += satisfies=...；原生模板显式写 ALIASES =
```

**结论【实测】**：不必生成 `.h` 伪造 C 接口，也不必给每条需求绑定函数；独立 `.dox` 的 `///` 纯注释即可。`INPUT` 同时接入真实源码与生成的 `.dox`，`FILE_PATTERNS` 包含 `*.dox`，Doxygen 能生成原生需求实体并解析源码已有的 `@satisfies`。只开 XML、关闭 HTML/LaTeX 足够。`EXTRACT_ALL/STATIC` 是完整代码索引的保守设置，本闭环解析需求目录并不依赖生成 `.h` 或 page。

### 2.2 经实测的生成文件格式、标题与正文放置

[generated/requirements.dox](../../doxygen/lab-require/generated/requirements.dox) 的真实开头（不是伪代码）：

```cpp
// SSY TraceWeave generated requirement catalog - DO NOT HAND EDIT.
// Requirements: 5. Regenerate from the controlled DOORS CSV snapshot.
// File extension is .dox. Doxygen 1.18+ must parse this as documentation input.

/// @requirement SSY-LLR-001 (Low fuel caution)
///
/// When fuel quantity falls below the caution threshold, the crew shall receive a caution.

/// @requirement SSY-LLR-002 (Fuel sensor validity)
///
/// Invalid fuel sensor data shall be detected and annunciated.
```

- **放置【实测】**：每块是连续的 `///` 文档行注释，块与块之间用一个空物理行分隔，没有 C 声明、函数、page、group。Doxygen 把文件识别为 `requirements.dox` 的文档文件并抽出 5 个 requirement compounds；没有把需求粘到业务函数上。早期的独立 `/** ... */` 块注释在纯注释 `.c` 中也实测可按 `@requirement` 形成需求（见 lab 内的原生探针），但**生成器固定输出 `///` 行注释 `.dox`**，因为行注释不存在由数据里的 `*/` 提前闭合块的风险。
- **标题【实测】**：`@requirement <id> (Title)` 中括号内的标题成为 `requirements.xml` 的 `<title>(Title)</title>` 和单条 XML 的 `<title>`；Doxygen 保留了外层括号。没有括号标题时 `<title></title>` 或列表中的空 `<title>`。标题槽会被 Doxygen 再按 markup/command 解析，因此生成器仅对保守字符白名单的标题使用内联标题；否则省略括号标题，把 `Title: <转义文本>` 放到正文首段。主快照的 `SSY-LLR-005` 是后者：单条 XML 的 `<title>` 为空，但正文首段保留标题数据，不产生注入或告警。英文标题已由真实 Doxygen 端到端留证；**中文标题/正文目前只有生成器单测期望（输出 `(燃油低量告警)` 等），没有独立的 Doxygen 中文渲染原始 XML，须在现场试点复验**。
- **正文【实测】**：`@requirement ID (title)` 后空一个 `///` 行，再逐行写 `/// 正文`，Doxygen 把正文作为该需求的 `<detaileddescription>`，正文中原始换行被折叠显示为段落空格。生成器的转义映射见第 3 节。
- **无 page/symbol 依赖【实测】**：startup 文件每个块之间有空行，Doxygen 仍收录全部需求；需求不是代码成员，反向关系由 Doxygen 自己建立的 requirement compounds 提供。

### 2.3 真实 XML：正向满足、反向指回、无引用缺口

`out/xml/requirements.xml` 是聚合需求列表，原始内容（节选 [requirements.xml](../../doxygen/lab-require/out/xml/requirements.xml#L5-L26)）：

```xml
<requirementslist>
  <requirement refid="SSY-LLR-001">
    <title>(Low fuel caution)</title>
    <location file="generated/requirements.dox" line="5"/>
  </requirement>
  <requirement refid="SSY-LLR-002">
    <title>(Fuel sensor validity)</title>
    <location file="generated/requirements.dox" line="9"/>
  </requirement>
  <requirement refid="SSY-LLR-003">
    <title>(Low fuel caution implementation)</title>
    <location file="generated/requirements.dox" line="13"/>
    <satisfiedby refid="fuel__monitor_8c_1acbe21e5d42f1c060642e2afb94b0102a">fuel_monitor_update</satisfiedby>
  </requirement>
  <requirement refid="SSY-LLR-004"> ... 没有 satisfiedby 子项 ... </requirement>
  <requirement refid="SSY-LLR-005"> ... 没有 satisfiedby 子项 ... </requirement>
</requirementslist>
```

对应的源码侧原始 XML（[fuel__monitor_8c.xml](../../doxygen/lab-require/out/xml/fuel__monitor_8c.xml#L6-L25)）：

```xml
<memberdef kind="function" id="fuel__monitor_8c_1acbe21e5d42f1c060642e2afb94b0102a" prot="public" static="no" ...>
  ...
  <name>fuel_monitor_update</name>
  ...
  <satisfies>
    <requirement refid="requirement__s_s_y-_l_l_r-003"></requirement>
  </satisfies>
  <briefdescription> ... </briefdescription>
  <detaileddescription></detaileddescription>
  ...
  <location file="src/fuel_monitor.c" line="5" column="5" bodyfile="src/fuel_monitor.c" bodystart="5" bodyend="10"/>
</memberdef>
```

单条需求文件 [requirement__s_s_y-_l_l_r-003.xml](../../doxygen/lab-require/out/xml/requirement__s_s_y-_l_l_r-003.xml) 实测结构：

```xml
<compounddef id="requirement__s_s_y-_l_l_r-003" kind="requirement">
  <compoundname>SSY-LLR-003</compoundname>
  <title>(Low fuel caution implementation)</title>
  <detaileddescription><para>When fuel quantity falls below the caution threshold, the crew shall receive a caution. </para></detaileddescription>
  <location file="generated/requirements.dox" line="13"/>
</compounddef>
```

主闭环的五个需求全部在 `out/xml/requirements.xml` 出现；Doxygen 不删除未引用需求。可直接得出：

| 快照中的 LLR | 原始 `<requirement>` 是否出现 | `<satisfiedby>` 实测 | 解释 |
|---|---|---|---|
| `SSY-LLR-001` | 是 | 无 | 目录中有、当前代码无实现引用 → **缺口** |
| `SSY-LLR-002` | 是 | 无 | 缺口 |
| `SSY-LLR-003` | 是 | `refid="fuel__monitor_8c_1acbe..."; 文本 fuel_monitor_update` | 被源码唯一引用满足 |
| `SSY-LLR-004` | 是 | 无 | 缺口（即使 CSV 原行顺序不同，排序后仍保留） |
| `SSY-LLR-005` | 是 | 无 | 缺口；标题走正文回退，正文数据见第 3 节 |

**ID 形态【实测】**：`requirements.xml` 的 `<requirement refid="SSY-LLR-003">` 使用的是**原始需求键**；代码成员 `<requirement refid="requirement__s_s_y-_l_l_r-003">` 指向的是 Doxygen 派生出的单条 compound 的**内部 refid**。后者也出现在 `index.xml` 与单条需求的 `<compounddef id=...>`。因此适配层必须把成员内部的 `refid` 解析为需求 compound，再取其 `compoundname` / 聚合列表的原始 `refid`；**不能把 `requirement__s_s_y-_l_l_r-003` 直接当作原始 LLR 号，也不能假定内部 refid 规则在不同版本/不同 ID 字符集下不变。** `satisfiedby` 反向回来的是代码成员 id + 名称文本；重载/同名静态函数场景应以成员 id 为当前运行的外键回连文件 XML，而不是只靠文本函数名。

### 2.4 仅有 `@satisfies`、没有需求目录或未知 ID 时实际发生什么

【实测】Doxygen 1.18.0 无 alias 的原始控制 [lab/probes](../../doxygen/lab/probes/)、[1.18.0-unknown.log](../../doxygen/lab/probes/logs/1.18.0-unknown.log)：

- 裸 `@satisfies SSY-LLR-003` 与 `\satisfies SSY-LLR-004` 都被内建识别，各产生一条 `warning: Reference to unknown requirement 'SSY-LLR-003/004' found`；`WARN_AS_ERROR` 默认 NO，rc=0。
- 对应成员仍输出 `<satisfies><requirement refid="requirement__...-003" /></satisfies>`，但 `detaileddescription` 为空；不会生成 `requirements.xml`，也不会创建需求实体。也就是说，只有现有标签而目录为空时，机器 XML 有悬空引用、人类文档看不到该标签，不能算追溯闭环。
- 原生探针 [native_impl.c](../../doxygen/lab/probes/native_impl.c#L45) 中 `SSY-LLR-999` 未声明：成员仍保留悬空 `<requirement refid="requirement__s_s_y-_l_l_r-999"/>`；`requirements.xml` 列表不包含 999（列表只有声明过的 001–008）；控制台日志恰有该 unknown 告警一行。原生列表里 `SSY-LLR-004/006` 已声明但引用行被当作描述，显示为缺口；`SSY-LLR-008` 的 `satisfiedby` 指向 `native_unknown_ref`，而该边实际来自它前面一个未绑定任何符号的独立注释块 `@satisfies SSY-LLR-008`——Doxygen 把该游离注释块挂到了紧随其后的函数上（同一成员还带悬空的 999）。**游离注释块会粘到下一符号**，适配层与原文扫描对账时必须识别，不能把它当“008 被正常实现”。这也说明**必须同时检查“成员引用能否在目录解析”与“目录成员是否存在满足项”，不能只数 XML 标签。**

`WARN_AS_ERROR` 实测对照见 [lab-require/cases](../../doxygen/lab-require/cases/)：默认 `NO` 的未知引用 rc=0；仅把 `WARN_AS_ERROR` 设成 `YES` 后，Doxygen 把告警升级为 `error: ... (warning treated as error, aborting now)`，rc=1，未产出可用 XML。CI 必须同时保留日志、检查退出码；不要以为“Doxygen 返回 0”就代表无质量问题。本原型的成功闭环设置 YES 后仍 rc=0 且告警日志 0 字节。

### 2.5 原生多 ID、逗号/空格、可选描述：实测表

探针源码 [native_impl.c](../../doxygen/lab/probes/native_impl.c)，结果原始 [native__impl_8c.xml](../../doxygen/lab/probes/out/1.18.0-native-refs/xml/native__impl_8c.xml)、[native__requirements_8c.xml](../../doxygen/lab/probes/out/1.18.0-native-refs/xml/native__requirements_8c.xml)、[requirements.xml](../../doxygen/lab/probes/out/1.18.0-native-refs/xml/requirements.xml) 与日志 [1.18.0-native-refs.log](../../doxygen/lab/probes/logs/1.18.0-native-refs.log)。以下均为 1.18.0 原生、无 ALIASES、rc=0：

| 注释实际写法 | 源码成员实际 XML（只列 `<satisfies>` 子项） | 结论 |
|---|---|---|
| `@satisfies SSY-LLR-001 (monitoring implementation)` 下一行再写 `@satisfies SSY-LLR-002` | `<requirement refid="requirement__s_s_y-_l_l_r-001">(monitoring implementation)</requirement>` 和 `<requirement refid="requirement__s_s_y-_l_l_r-002" />` | **多 ID 的可靠写法：每条命令一个 ID，分行重复。** 两行都成为独立结构化引用；括号里的短描述是第一个元素的文本，不是第二个 ID。`SSY-LLR-001/002` 都在列表被 `native_two_lines` 满足。 |
| `@satisfies SSY-LLR-003, SSY-LLR-004` | 只有一个 `<requirement refid="requirement__s_s_y-_l_l_r-003">, SSY-LLR-004</requirement>` | **逗号不产生第二个 ID。** `, SSY-LLR-004` 被当成描述文字；004 在列表仍无 `satisfiedby`。 |
| `@satisfies SSY-LLR-005 SSY-LLR-006` | 只有一个 `<requirement refid="requirement__s_s_y-_l_l_r-005">SSY-LLR-006</requirement>` | **空格不产生第二个 ID。** `SSY-LLR-006` 是描述文字；006 仍缺口。容易静默漏追溯。 |
| `\satisfies SSY-LLR-007` | `<requirement refid="requirement__s_s_y-_l_l_r-007" />` | 反斜杠形式与 `@` 等价，可用。 |
| `@satisfies SSY-LLR-999`（未声明） | `<requirement refid="requirement__s_s_y-_l_l_r-999" />`，rc=0，日志有 unknown 告警 | 引用被保留为悬空边；目录无 999，必须在适配层按目录解析失败。 |

**跨版本合同建议【推断，但直接来自以上行为】**：规范语法为每条独立注释行 `@satisfies <一个合法ID>`，可选括号短描述仅作为人类文字；**禁止**一行写多个 ID 用逗号/空格分隔，禁止依赖续行，禁止把正文混在同一命令行。若现有源码已有逗号/空格多 ID，先做兼容性盘点并在导入层/源码规范中显式拆分，不能默默按原生行为当作全部满足。对结构化提取，只取 `<satisfies>/<requirement>` 的 `refid` 并连接目录；其文本是可选链接描述，不应拿来提取额外 ID。

---

## 3. DOORS CSV 侧车生成器：契约、安全边界与实测失败行为

### 3.1 可复用实现与命令

[doxygen/tools/doors_csv_to_requirement_catalog.py](../../doxygen/tools/doors_csv_to_requirement_catalog.py) 是纯标准库、无网络、无时间戳的离线生成器：

```sh
python3 doxygen/tools/doors_csv_to_requirement_catalog.py <snapshot.doors.csv> -o <work>/generated/requirements.dox
# 可选 --ids-only：仅生成 /// @requirement <id> 声明，不把标题/正文导入 Doxygen；仍包含全部行和缺口需求。
python3 doxygen/tools/test_doors_csv_to_requirement_catalog.py
# 本次实测：Ran 12 tests ... OK（完整日志 doxygen/lab-require/generator-tests.log）
```

主快照 [doors_snapshot.doors.csv](../../doxygen/lab-require/doors_snapshot.doors.csv) SHA-256 `86d8f82d72f4118326129e6789687471ec836d10dcf5ab136c227e2218734282`；生成 [requirements.dox](../../doxygen/lab-require/generated/requirements.dox) SHA-256 `1830fc90b72adcf71e0963dc76e4e08dbb88a607dfa8400f58f8f4ad250bd505`，与输入行顺序无关（按 ID 排序），同样输入重复生成字节一致。生成成功 rc=0；输入/写入校验失败 rc=2 并在 stderr 输出错误，已有输出文件不被部分覆盖。

- **接受的 CSV**：UTF-8（容忍 UTF-8 BOM）、RFC 风格的带引号字段/内嵌换行逗号；要求九列表头完全匹配、顺序一致：`ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified`；列数不符、丢失/改名列、未闭合引号等失败。完全空物理行跳过；只有表头没有数据或空文件失败。**其他六个字段目前只参与列结构校验，不导入 Doxygen**；使用 `ID, Title, Text`。
- **ID 校验**：拒绝空 ID、首尾空格、嵌入空白/换行、除 `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$` 外字符（如 `/`、`@`）、超过 128 字符。**重复 ID 拒绝，大小写折叠后冲突也拒绝**，不做“最后一行获胜”。若真实 DOORS ID 规则更宽，必须把正则作为显式接口变更并扩展测试，不能悄悄放宽。
- **文本校验**：Title/Text 拒绝 NUL 与除 `\t\n\r` 外的 C0 控制字符；CRLF/CR 归一为 LF；标题空白折叠成单空格供内联标题使用。CSV 行号出现在错误消息里。
- **确定性**：按 `(identifier.casefold(), identifier)` 稳定排序；内容写临时文件、fsync 后同目录原子 `os.replace`；无随机数、无生成时间；同内容同字节。不执行 CSV 中任何文本，不发起网络，不接触 DOORS。

### 3.2 防 Doxygen 注入的转义与实际的展示语义

Doxygen 不会把注释内容当纯文本：加号 `@`/反斜杠命令、HTML 标签、Markdown、`*/` 都可能改变结构。生成器的防护与真实观测如下（主证据 [requirement__s_s_y-_l_l_r-005.xml](../../doxygen/lab-require/out/xml/requirement__s_s_y-_l_l_r-005.xml)、[generated/requirements.dox](../../doxygen/lab-require/generated/requirements.dox#L21-L25) 及 12 个单测）：

| 数据情形 | 生成器处理 | Doxygen 1.18.0 实测结果 |
|---|---|---|
| 普通/中文标题 | 白名单内标题直接写入 `(title)` | `<title>(...)</title>`，中文正文保真可解析。 |
| 标题含 `@ \ & < > * "` 等 markup 风险 | 不放进 `@requirement` 的标题槽；`/// Title: <转义后的标题>` 作为正文首段 | 无命令/HTML 告警，原始 `<title>` 为空，标题文本保留在详细正文；不会变成新需求或命令。`SSY-LLR-005` 实证。 |
| 正文含 `@requirement ROGUE`、`\satisfies`、`\todo`、`\endverbatim` | 每个 `@` 写成 `@@`；每个 `\` 写成 `\\` | XML 文本显示为字面 `@requirement ROGUE`、单反斜杠 `\satisfies`/`\todo`/`\endverbatim`；没有执行命令、没有新增伪需求或关系。 |
| 正文含 `& < >`（含 `<script>`、`<b>`） | 先 `&→&amp;`，再 `<>→&lt;/&gt;` | XML 仅出现被转义的文本 `&lt;script&gt;...`；不会变成 XML/HTML 子元素或工具告警。`&` 等显示为原字符。 |
| 正文含 `*/` | 输出是 `///` 行注释，数据从不闭合注释块；原样保留这两个字符 | 没有截断、没有注释逃逸；Doxygen 自身把序列在展示文本中写成 `*<zwj/>/`（插入零宽连接符 U+200D），退出码 0、无告警。 |
| 正文含多行、下一行以 `@requirement` 开头 | 每一条数据行都加 `/// ` 前缀，空行成为 `///`；再做 `@`/`\` 加倍 | 仍属于同一需求的正文；不能伪造新的需求块。 |
| 多行文本、尾随换行 | 逐行处理，去除末尾纯空行 | Doxygen XML 将连续正文行折叠为 `<para>` 的显示空白；这是展示副本，不是原 CSV 的逐字节镜像。 |

【实测的边界】**不要把 Doxygen XML 的标题/正文当作 DOORS 原文的无损备份**：Doxygen 会规范化空白、解释 markup、对 `*/` 插入零宽标记；不可见格式/富文本/对象链接不会保留。需求 ID、方向关系与缺口是权威机器事实；标题/正文适合人读与检索，精确受控的正文、版本、对象号、状态、修改时间仍以受控 DOORS 快照/CSV 为准。生成器不输出 Module、Module Version、Absolute Number、Object ID、Status、Modified；Doxygen 原生也没有 DOORS 对象外键/基线字段。若合规流程要求展示这些字段，可在适配层按原始 ID 回连 CSV，或后续受控扩展正文格式，但本次未实现/未声称。

### 3.3 重复声明、非法/空 ID 与未知引用的告警/退出码

所有结果见 [lab-require/cases](../../doxygen/lab-require/cases/) 与生成器单测。Doxygen 1.18.0 的默认 `WARN_AS_ERROR=NO`；我们的成功 CI 模板用 YES。表中 rc 是该用例实际运行。

| 用例 | 生成器（我们的防线） | 直接把坏输入交给 Doxygen 1.18.0（仅用于理解工具行为，不建议绕过生成器） |
|---|---|---|
| 正常 5 行，含缺口 | rc=0，生成 5 声明；`.dox` 只有注释、无代码声明 | [Doxyfile.require](../../doxygen/lab-require/Doxyfile.require)：rc=0，告警日志 0 字节，5 个 requirement compounds。 |
| CSV 重复 ID（含仅大小写差） | rc=2，无输出替换，旧输出保留 | 手写重复 `@requirement SSY-LLR-777`：[duplicate 日志](../../doxygen/lab-require/cases/warnings-duplicate.log) 报 `duplicate requirement ID ... (first occurrence...)`；默认 rc=0，[XML](../../doxygen/lab-require/cases/out-duplicate/xml/requirements.xml) 保留第一条声明。若 WARN_AS_ERROR=YES 会门禁失败；生成器根本不产出重复。 |
| 空 ID、空白/非法 ID、超长 ID、NUL/控制字符、错列数、坏表头、坏引号 | 全部 rc=2；stderr 指明行/列；不创建/不覆盖目标 | 空 `@requirement`：[empty-ID 日志](../../doxygen/lab-require/cases/warnings-empty-id.log) 首条 `missing requirement ID after \requirement command`，随后 cascade 告警，默认 rc=0，仍产出空名 `requirement_.xml`（不可信构建产物）。非法字符形态没有在 Doxygen 层逐一枚举，**不要把 Doxygen 当 ID 校验器**；生成器正则先拒绝。 |
| 只有 `@satisfies SSY-LLR-999`，目录没有 999 | 不涉及生成器（目录合法时） | [unknown-default 日志](../../doxygen/lab-require/cases/warnings-unknown-default.log)：`Reference to unknown requirement 'SSY-LLR-999' found`，rc=0；成员有悬空引用，聚合目录无 999。将 Doxyfile 加 `WARN_AS_ERROR=YES` 的 [unknown-gated](../../doxygen/lab-require/cases/warnings-unknown-gated.log)：升级报错并 rc=1。 |
| 1.18 原生 `GENERATE_REQUIREMENTS=NO` | 不生成该配置 | 实测仍识别两标签、仍输出 5 个成员 `<satisfies>` 和 8 个单条 requirement XML、仍有 unknown 告警 rc=0；**但不生成聚合 `requirements.xml`**。因此 CI 必须 YES。 |

**质量门禁建议【建议】**：(a) CI 设 `WARN_AS_ERROR=YES` 且检查 rc==0；(b) 归档非空日志，Doxygen 未知命令/文档错误/空 ID/重复声明均入质量报告；(c) 生成器 rc!=0、缺行或快照哈希与受控基线不符则阻断，不沿用旧 `.dox`；(d) 适配层额外检查：每个成员 relation 的 refid 在聚合目录可解析、每条成员括号短描述之外无异常 ID 形态、每个快照 LLR 出现在聚合列表、缺口清单由快照全量减已解析边得到；(e) 原生空 `@satisfies`/拼写错误等未逐一实测，不能宣称 Doxygen 告警覆盖全部误写，必须用规范语法 lint/直接扫描补足。

---

## 4. Doxygen 的配置边界、事实能力与薄适配层

### 4.1 推荐的原生模板（1.18.0）与旧版模板

[Doxyfile.template](../../doxygen/Doxyfile.template) 是推荐模板，已把占位符替换为真实临时路径后跑通：rc=0、告警日志 0 字节、`requirements.xml` 和单条需求 XML 生成。关键项及理由：

| 配置 | 值/实测 | 说明 |
|---|---|---|
| `GENERATE_XML` / `XML_OUTPUT` | `YES` / `xml` | 必要；本次输出在 `OUTPUT_DIRECTORY/xml`。XML 面向机器，不必生成 HTML 给 CI。 |
| `XML_PROGRAMLISTING` | `YES` | 输出 `<programlisting><codeline lineno="...">` 辅助定位；但**实测它省略纯注释行**：[fuel__monitor_8c.xml](../../doxygen/lab-require/out/xml/fuel__monitor_8c.xml#L32-L40) 只有源文件第 1、5–10 行的代码 codeline，第 2–4 行文档注释没有 codeline。不能靠它恢复注释跨度。 |
| `EXTRACT_ALL` / `EXTRACT_STATIC` | `YES` / `YES` | 模板保守设为完整索引，包括 C 的 static 函数；EXTRACT_ALL 会令未文档符号不再触发“undocumented”告警，所以“缺 `@satisfies`”必须由适配层按快照/标注策略检测，而非依赖此告警。 |
| `INPUT`、`FILE_PATTERNS`、`RECURSIVE`、`INPUT_ENCODING` | 源码根 + 生成 `.dox`；`*.c *.h *.dox`；`YES`；`UTF-8` | 已实测该组合可纳入独立 `.dox`。模板的 `INPUT` 是 `<GENERATED_REQUIREMENT_DOX>` 绝对路径/产物路径，不要把它放进被 `EXCLUDE` 的目录。 |
| `EXCLUDE`、`EXCLUDE_PATTERNS` | 输出/构建目录、VCS、第三方目录等 | 防抓取生成物再递归或把第三方代码计入覆盖。**不要把生成的 `.dox` 或输出根放在 EXCLUDE**；我们模板自测曾发现“输出目录包含需求目录”会被排除导致 unknown，已改为分离的输出目录与需求路径。 |
| `ALIASES` | 原生模板明确为空 | 防止环境 @INCLUDE/旧片段定义 `satisfies` 覆盖内建。 |
| `GENERATE_REQUIREMENTS` | `YES`（1.18.0 默认就是 YES） | 聚合 `requirements.xml` 是缺口/ID 解析的必要输入；设 NO 的实测后果见第 3.3。 |
| `REQ_TRACEABILITY_INFO` | `YES`（默认 YES） | 1.18.0 配置注释说明其控制 requirements 页的 satisfied/verified 缺口展示，依赖 GENERATE_REQUIREMENTS。本次全流程在 YES 下运行；**未单独隔离 NO 对 XML 的影响**，保守不要关。 |
| `QUIET`、`WARNINGS`、`WARN_IF_DOC_ERROR`、`WARN_LOGFILE`、`WARN_AS_ERROR` | `YES`、`YES`、`YES`、独立日志路径、`YES` | 实测默认 NO 时 unknown 仍 rc=0；YES 后 rc=1 并中止。警告写日志，stdout/stderr 可能为空，CI 要归档日志和 rc。`WARN_IF_UNDOCUMENTED=YES` 可保留，但 EXTRACT_ALL=YES 下不能作为标注覆盖依据。 |

旧版降级只提供 [Doxyfile.legacy-1.9.template](../../doxygen/Doxyfile.legacy-1.9.template) / [aliases-legacy-1.9.cfg](../../doxygen/aliases-legacy-1.9.cfg)，它刻意不把 `.dox` 目录作为 INPUT；1.9.8 对它没有原生语义（会静默无效），别混搭。

### 4.2 精确锚点、行号、符号名、原始文档：Doxygen 给了什么、没给什么

【实测】原生主 XML 能给出：

- **代码成员锚点**：文件 compound `<compounddef id="fuel__monitor_8c">` → `<memberdef kind="function" id="fuel__monitor_8c_1acbe...">`；这是当前运行的关联键。需求方向用该 id；反向 `satisfiedby` 同时带该 id 和名称文本。Doxygen 的哈希 id 是否跨版本稳定不保证，长期基线键建议用相对文件+限定符号名+签名/规范化定义而非哈希（【推断】）。
- **符号名/类型**：`<name>fuel_monitor_update</name>`、`<definition>`、`<argsstring>`、`<type>` 等。
- **声明/函数体位置**：成员 `<location file="src/fuel_monitor.c" line="5" column="5" bodyfile=... bodystart="5" bodyend="10"/>`；单条需求 `<location file="generated/requirements.dox" line="13">` 指向生成目录的声明处，不是业务代码注释行。
- **原始/展示文档**：成员 `<briefdescription>`、`<detaileddescription>`；原生需求的 `<title>`、单条 `<detaileddescription>`（在本闭环中原生 `@satisfies` 不进 detaileddescription，而是进 `<satisfies>` 结构化节点）。这些是 Doxygen 解析后的 XML 文本，不是字节级原注释；我们生成器对标题/正文也做了展示转义，见 3.2。
- **可确定追溯边**：成员 `<satisfies>/<requirement refid>` ↔ 需求 compound `<compoundname>`；聚合列表原始 `refid` 与 `<satisfiedby>`。主闭环完整出现。

【实测】仅靠 Doxygen XML **不足**的部分，需要自研薄适配层或直接扫描：

1. **注释→实体的精确行级锚点**：成员位置指向函数声明及函数体，不包含前面文档注释的起止行；XML 没有“第 2–4 行注释属于该成员”的源码区间字段。原生 `<satisfies>` 一个成员下合并多条关系，**没有每条标签对应的源码行号/列号**；1.9.8 xrefsect 同样只有成员整体。要输出“SSY-LLR-003 在 fuel_monitor.c:3 的 `@satisfies`”或验证某个标签真的被解析消费，必须自研词法扫描注释并映射回实体，或接受仅成员级证据。
2. **完整未标注检测**：Doxygen 知道它解析出的代码实体，不知道团队定义的“每个需求实现块/每个函数/每个安全相关文件必须标注”的划分。适配层可按成员集合做“有代码实体但零 relation”的候选；但注释块未绑定实体、无函数声明的宏块、纯辅助代码是否豁免、代码块区间如何定义，是项目规则。EXTRACT_ALL=YES 天然不会提示没有文档的成员；`WARN_IF_UNDOCUMENTED` 不能替代 `@satisfies` 缺失检查。XML_PROGRAMLISTING 已实测漏掉注释行，也不能当其是全量源码镜像。
3. **生成目录之外的原文本与格式往返**：Doxygen 会规范化段落/空白、解释 markup，标题外层括号保留、`*/` 加零宽标记。若需逐字节原始标题正文/DOORS 基线元数据，回连 CSV/DXL 原数据；不要把 XML 展示文字当原文备份。
4. **规范化与合并**：把成员 id 映射原始需求号、把内部派生 refid 与原始 refid 区分、统一 1.18 原生与旧 xrefitem 两种 schema、检测悬空引用、去重警告、缺口集合、稳定排序输出等都是适配层职责（本次报告给出规则，主工程实现不在本文件所有权内）。

所以推荐“**Doxygen 1.18.0 作为 CI 权威代码侧事实源 + 薄适配层**”：Doxygen 负责真实解析后的成员、原生需求实体、关系边与可靠告警；适配层只做规范化/缺口策略/展示和必要行定位，不重新实现 C 解析器。若仅要快速 IDE 预览或内网被迫旧版，可加一个与 Doxygen 注释语法同合同的轻量直接扫描器，见下节。

---

## 5. 旧内网与 1.9.8：实测的降级路径与边界

### 5.1 裸标签：未知命令实际输出

【实测】用同一 [unknown.c](../../doxygen/lab/probes/unknown.c) 在 1.9.8 上无 ALIASES 运行（[Doxyfile.1.9.8-unknown](../../doxygen/lab/probes/Doxyfile.1.9.8-unknown)、[raw XML](../../doxygen/lab/probes/out/1.9.8-unknown/xml/unknown_8c.xml)）：

- `@satisfies` 与 `\satisfies` 均报 `warning: Found unknown command '@satisfies'` / `'\satisfies'`；日志会有重复行（本次 2 条源指令得到 6 行，重复告警应按源位置去重），默认 rc=0。
- XML **没有** `<satisfies>`、`xrefsect` 或需求结构；未知命令及后面的 ID 变成普通文字留在 `<briefdescription>`，例如 `Unknown-command probe. @satisfies SSY-LLR-003.`。这不能用于稳定追溯。
- 同一 [gated 日志](../../doxygen/lab/probes/logs/1.9.8-unknown-gated.log) 在 `WARN_AS_ERROR=YES` 时 rc=1、报 error 并中止；旧版同样必须开告警门禁。
- 把生成的 1.18 原生 `requirements.dox` 直接交给 1.9.8：[此日志为 0 字节](../../doxygen/lab/probes/logs/1.9.8-native-catalog.log)、[此 XML](../../doxygen/lab/probes/out/1.9.8-native-catalog/xml/requirements_8dox.xml) 仅有文件 listing 与源码行，无任何 requirement compound、无告警、rc=0。**旧版会静默无效，强依赖新语法的流水线不能只换二进制。**

### 5.2 旧版 ALIASES + `\xrefitem`：推荐语法、输出及限制

经 1.9.8 实测可用的旧版片段（[aliases-legacy-1.9.cfg](../../doxygen/aliases-legacy-1.9.cfg)）：

```ini
ALIASES += "satisfies=\xrefitem satisfies \"Satisfies\" \"Requirement References\""
```

调用保持源码 `@satisfies SSY-LLR-003`（`@`/`\` 均可）。真实输出（[1.9.8-alias XML](../../doxygen/lab/probes/out/1.9.8-alias/xml/aliased_8c.xml)、同目录生成的 `satisfies.xml`）的成员结构：

```xml
<detaileddescription>
  <para>
    <xrefsect id="satisfies_1_satisfies000003">
      <xreftitle>Satisfies</xreftitle>
      <xrefdescription><para>SSY-LLR-004, SSY-LLR-005 </para></xrefdescription>
    </xrefsect>
  </para>
</detaileddescription>
```

- 它是成员 `<detaileddescription>` 内的普通 cross-reference section（深层在 `<para>` 下，不是 member 直接子节点）；另生成 `satisfies.xml` kind=`page` 的索引页 “Requirement References”。**没有** 原生 `<satisfies>/<requirement refid>`，也**没有** 原始 ID 属性、需求实体、`requirements.xml`、`satisfiedby` 或缺口列表。
- `xrefsect id="satisfies_1_satisfies000001"` 是文档顺序计数器，不是需求号，也不适合当持久标识。`<xreftitle>` 来自 alias 的 heading "Satisfies"，`satisfies.xml` 的 `<title>` 是列表标题 "Requirement References"；两者别混淆。
- 在 1.18.0 同样配置 [Doxyfile.1.18.0-alias](../../doxygen/lab/probes/Doxyfile.1.18.0-alias) 实测：rc=0、无覆盖冲突报错、成员只有 `<xrefsect>`、无原生 `<satisfies>`，输出目录无 `requirements.xml`。**alias 同名覆盖内建是真实风险。**

旧版实际各写法的 `xrefdescription` 自由文本（来自 [summary.txt](../../doxygen/lab/probes/summary.txt)，均 1.9.8、无重跑推测）：

| 源码写法 | 读到的 xrefsect / 文本 | 结论 |
|---|---|---|
| `@satisfies SSY-LLR-001` | 1 个 xrefsect，段落 `SSY-LLR-001` | 单 ID 正常进入 XML，但 ID 只是文本。 |
| `@satisfies SSY-LLR-002 SSY-LLR-003` | 同一个 xrefsect 的同一段 `SSY-LLR-002 SSY-LLR-003` | 无独立 relation；适配层若做规范扩展可按严格空白分词，但原生没有替你按 ID 结构化。 |
| `@satisfies SSY-LLR-004, SSY-LLR-005` | 同段 `SSY-LLR-004, SSY-LLR-005` | 逗号原样保留在自由文本中，无第二个结构化引用。 |
| `@satisfies SSY-LLR-006,SSY-LLR-007` | 同段 `SSY-LLR-006,SSY-LLR-007` | 无空格也一样只是原文；不能当 Doxygen 原生多 ID。 |
| `SSY-LLR-008` 与 `SSY-LLR-009` 分两行各一条 `@satisfies` | **一个 xrefsect 内两个 `para`，各为一个 ID** | 旧版多 ID 最佳实践仍是每行一条一 ID；适配层不能假设“1 xrefsect=1 ID”，要遍历/校验每个段落。 |
| 同一物理行 `@satisfies SSY-LLR-010 @satisfies SSY-LLR-011` | 一个 xrefsect，出现两个非空 ID 段落（另有空 para 的页面表示） | 实测两者都出现，但该写法脆弱、不推荐纳入合同。 |
| `@satisfies SSY-LLR-012` 下一行缩进 `SSY-LLR-013` | 同段 `SSY-LLR-012 SSY-LLR-013` | 无逐行结构，不能稳定区分续行与文字。 |
| `\satisfies SSY-LLR-014` | `SSY-LLR-014` | 反斜杠可用。 |
| 空 `@satisfies` 行 | **无对应 xrefsect、无专门告警**（同一函数另一行拼写错才有日志） | 不能依赖 Doxygen 检测空标签；适配层必须检查源码注释/覆盖。 |
| `@satisfys SSY-LLR-090` 拼写错 | 日志 `Found unknown command '@satisfys'`（源行 + 生成页 `satisfies:5` 重复两处）；默认 rc=0；同时该错文字被当作上一有效 xrefitem 的文本残留 | 拼写错警告要用 WARN_AS_ERROR 或扫描器 lint 拦住；自由文本可能夹带错误内容。 |

**ALIASES 参数限制【实测】**：旧版定义 `satisfies{1}=... \1` 后，只有带花括号调用 `@satisfies{SSY-LLR-001}` 展开；`@satisfies SSY-LLR-001`（无括号）实测告警 `Found unexpanded alias '@satisfies'. Check if number of arguments passed is correct.`（rc=0，无 xref）。花括号内 `SSY-LLR-002,SSY-LLR-003` 或含空格的两个 ID 只作为**一个参数**进入同一段文本，不是多个结构化 ID；`@satisfies{SSY-LLR-004} explanatory text` 把尾部文字也收进同一 xref 文本。{1} 版本的警告在本次日志重复 3 次，且用户习惯的无括号 `@satisfies SSY-LLR-003` 不工作。因此**旧版推荐无参数 alias**（抓整行剩余为自由文本），不推荐 `{1}`；若用 {1} 必须强制花括号语法并严格校验。

**旧版提取建议【推断】**：仅对无参数 alias 的受控语法，解析每个成员 `<detaileddescription>` 下 `<xreftitle>Satisfies</xreftitle>` 的 `<xrefdescription>` 段落；每段去空白后必须匹配“单个需求号”才承认关系，否则报规范错误交人工，不默默把逗号/空格拆成多个满足边。它只适合降级逐条标签解析；没有独立需求目录能力，不能生成本报告第 2 节的自动缺口清单，除非自研把 DOORS CSV 与扫描/别名结果联合。要获得用户新需求的完整原生闭环，需在 CI 自带并锁定 Doxygen 1.18.0（前提：目标平台官方构建可运行、组织允许），或独立扫描器生成等价目录并严格测试。

---

## 6. 与直接自研注释扫描的比较及推荐落地

| 维度 | Doxygen 1.18.0 原生（推荐权威） | 自研直接扫描器（可选即时/降级） |
|---|---|---|
| 自定义 `@satisfies` | 内建识别两种斜杠形式，结构化 XML，版本可审计 | 自己定义并维护词法，完全可控 |
| 自定义 `@requirement` 目录 | 侧车 `.dox` 原生需求实体、反向 satisfiedby、缺口；无需写 C 解析器 | 需自建需求注册表/缺口算法；无法获得 Doxygen 页面但可输出等价 JSON |
| 符号/类型/重载/宏/代码列表事实 | Doxygen 有成熟 C/C++ 等前端与告警；本报告只实测 C | 容易只做正则，预处理、宏、嵌套注释、字符串里的假注释、多行签名/重载处理成本高 |
| 注释逐行位置/未标注块判定 | 成员粒度结构化，缺每条标签源行；programlisting 漏注释行；不定义团队块策略 | 天然可给精确行号、注释范围、快速编辑预览；但结论依赖扫描器覆盖规则 |
| 旧内网版本 | 1.9.8 无原生；需 1.18 或以 ALIASES 降级 | 不依赖 Doxygen 版本，可离线旧环境运行 |
| CI 证据/告警 | 标准 XML、官方解析错误告警、可固定版本/校验哈希 | 自己负责全部误报漏报测试、规则不漂移 |

**推荐【建议】**：

1. **需求侧**：DXL 在受控 DOORS 环境中导出选定的基线/模块快照（CSV 列按本接口；或 DXL 产出同 schema）。携带快照哈希、DOORS 基线标识、导出时间。Doxygen 不登录 DOORS、不解析 `.dpa`、不验证 DXL 权限。DXL 是 DOORS 桥；这里的生成器只是离线数据转换。
2. **CI 侧**：固定官方 Doxygen 1.18.0 产物与校验和、固定生成器 git 提交；先校验 CSV/哈希→运行生成器到独立 `generated/requirements.dox`（只读目录/构建产物，不手改、不纳入业务源码）→运行 CI-only Doxyfile.template（WARN_AS_ERROR=YES，独立输出与日志）→薄适配层读聚合 `requirements.xml` 与源成员 XML，解析内部 refid→原始 ID，输出需求→成员、成员→需求、未满足 gaps、悬空/未知失败和快照中无声明差异。CI 归档快照哈希、生成 `.dox`、Doxygen 版本/模板、日志、XML/规范化 JSON 的摘要，便于审核复现。若构建机不能运行 1.18，先验证官方目标平台包，不能把 macOS 实测外推。
3. **IDE/旧版侧**：可选轻量直接扫描器用于即时高亮、逐行预览、保存即提示、生成前后 diff；采用同一规范（一行一 ID、禁止逗号/空格列表、可选括号描述），只做 advisory，不覆盖 CI Doxygen 结论。旧版 1.9.8 的 ALIASES 降级只适用于“仅需保留现有逐条 `@satisfies` 交叉引用/自研后处理”的过渡，不等于原生目录闭环。
4. **合规口径**：本成果是可验证技术原型与事实采集建议，不构成 DO-178C Level C 工具鉴定、需求覆盖证明或适航批准。组织仍需按开发工具/验证工具角色确定置信度、独立复核与配置管理；Doxygen 无数据库连接、无权限/审批流、无变更审计，不能替代 DOORS 的受控基线与人工评审。

### 6.1 架构定位与端到端工作流（评审汇总）

**一句话定位：Doxygen 是代码侧的声明提取器与需求引用解析器，不是 DOORS 连接器，也不验证“代码是否真的实现了需求”。**

| 步骤 | 责任方 / 输入 | 动作与产物 | 权威、只读与失败约束 |
|---|---|---|---|
| 1. DOORS 受控导出 | DOORS Classic + 经批准的只读 DXL（见 [01-doors-integration.md](01-doors-integration.md)） | 按选定模块/基线导出 LLR → 不可变 CSV 快照，附 baseline/导出时间/哈希 | 需求是否存在、正文、状态、基线与审批的权威只在 DOORS 快照；本报告未运行真实 DXL |
| 2. 快照门禁 | CI / snapshot loader | 校验来源、哈希、范围与九列 schema，得到与 Engine 同一份 `doorsSnapshot` | **生成器自己不计算/验证快照哈希、不按范围筛选**；调用方必须先完成门禁并把范围已收敛的快照交给它，哈希/来源不符或范围为空即阻断，不能“能生成多少算多少” |
| 3. 需求目录生成 | [doors_csv_to_requirement_catalog.py](../../doxygen/tools/doors_csv_to_requirement_catalog.py) | 快照中**每一行（含没有任何 `@satisfies` 的 gap）**恰好一条 `@requirement` → 独立、只读的 `generated/requirements.dox` | 生成物是只读构建产物，不写业务源码、不写 DOORS、不联网、不手改、不手补条目；rc=2 失败关闭且保留旧输出；同快照+同生成器版本字节相同 |
| 4. Doxygen 1.18.0 解析 | CI 钉住的二进制 + 固定 Doxyfile | `INPUT` = 代码根 + 生成的 `.dox`；原生抽取需求实体、符号、位置与关系 → XML | 新链路仅走已实测的 1.18.0；1.9.8 收到原生 `.dox` 会 rc=0 静默无效 → **必须校验版本并断言 `requirements.xml` 存在**；`WARN_AS_ERROR=YES` 且 rc=0 |
| 5. 离线引擎消费 | Engine（纯离线）读 XML + 原文标注扫描 + 同一 `doorsSnapshot` | 解析双 refid、精确匹配原始需求号、对账扫描结果、判定 covered/gap/orphan/issue → trace model | 最终 covered/gap/orphan 只由 Engine 对权威快照的精确比对决定；Doxygen 告警只是线索，不能把“没报 unknown”当有效；不把生成目录当第二需求权威 |

**版本与哈希绑定（由 CI 清单固化，不是 `.dox` 自证）**：当前生成器输出头部只有 “DO NOT HAND EDIT / Requirements: N / Regenerate” 三条声明与需求数，**不内嵌快照 ID/哈希，也没有独立 `--version` 输出**。因此构建 manifest 至少记录 `doorsSnapshot` 标识与 SHA-256、生成器脚本 git commit 与 SHA-256、Doxyfile 模板 SHA-256、生成 `.dox` SHA-256、Doxygen 精确版本/构建号与 `extractorMode`（如 `native-requirement-trace` / `legacy-alias-scan`）。本次实测的生成器 SHA-256 为 `707144dbc74835fe6b9561ff2d19c9f65f661f6eeb38da815cf2191d78d2e352`；快照与产物哈希见第 8 节。每次 Doxygen 运行都从当前受控快照重新生成，不跨基线复用旧目录；哈希错配或旧目录一律拒绝发布。Engine 侧同名子命令 `generate-doxygen-catalog` 与独立生成器做字节级 parity；本次交接复跑 `engine/tests/test_catalog.py` 16 个测试 OK（参考 [catalog.py](../../engine/traceweave_engine/catalog.py)）。

**与直扫/旧版的关系（明确取舍）**：新项目或可升级 CI **优先受控 Doxygen 1.18.0 XML + 自动生成目录**作为正式生产的代码侧结构权威；旧内网不能升级时，走 `ALIASES` + `\xrefitem` 的 legacy 模式，**必须由外部适配层叠加原文标注逐字扫描对账**（alias 只是自由文本），或经批准使用独立直接扫描；原型引擎自带的直接扫描仅属演示/IDE 即时预览的 fallback，不能作为正式生产权威，也不能单独宣称“全覆盖”。正式生产无论哪条路径都以受控 Doxygen XML 绑定符号/位置为准，并与原文扫描交叉核对；两边不一致、扫描解析失败、Doxygen 告警或缺失绑定均作为问题显式报告，不能“Doxygen 没解析到 = 代码没写”。同一 `codeSnapshot` 不混用未经现场验证的模式。

## 7. 一页验收清单

- [x] 官方 Doxygen 1.18.0 与 1.9.8 真实运行；版本/构建、命令、原始 XML/日志留档。
- [x] 源码不变仅 `@satisfies SSY-LLR-003`、5 条 CSV 需求生成 `.dox`，Doxygen 原生闭环 rc=0/告警 0；全部需求入 XML；仅 003 有 `satisfiedby`，其余四条为无引用缺口。
- [x] 纯注释 `.dox`/`/// @requirement ID (title)` 放置、正文/标题、内部 refid 与原始 ID 差异有原始输出。
- [x] 原生多 ID 逗号/空格/重复行、括号描述、未知引用、默认 rc0、WARN_AS_ERROR rc1 有实测。
- [x] 1.9.8 裸 unknown、xrefitem 形态、alias {1} 限制、1.18 同名 alias 覆盖风险；旧版对原生目录静默无效有实测。
- [x] 生成器纯标准库、确定性、标题/正文安全转义与注入样本、重复/非法/空 ID 非零且不破坏旧输出、12 个单测通过。
- [ ] 未做且不应声称：真实 DOORS/DXL 权限、真实内网 Doxygen 版本/Windows-Linux 运行、1.8.x 全矩阵、正式工具鉴定。

## 8. 原始证据索引

下表均为交付内真实存在的路径（相对仓库根）；原始 XML/日志是判定依据，摘要文本只作索引。

| 证据路径 | 内容 / 关键事实 |
|---|---|
| [lab-require/doors_snapshot.doors.csv](../../doxygen/lab-require/doors_snapshot.doors.csv) | 合成快照 5 行（打乱顺序），1,076 字节，SHA-256 `86d8f82d72f4118326129e6789687471ec836d10dcf5ab136c227e2218734282`；其中 `SSY-LLR-005` 是标题/正文注入样本与无引用缺口 |
| [lab-require/generated/requirements.dox](../../doxygen/lab-require/generated/requirements.dox) | 自动生成的目录，1,125 字节，5 个 `/// @requirement`，SHA-256 `1830fc90b72adcf71e0963dc76e4e08dbb88a607dfa8400f58f8f4ad250bd505`；重新生成后与该文件逐字节相同 |
| [lab-require/Doxyfile.require](../../doxygen/lab-require/Doxyfile.require) | 端到端 1.18.0 配置；`WARN_AS_ERROR=YES`，`GENERATE_REQUIREMENTS=YES`，无 `satisfies` 别名 |
| [lab-require/out/xml/requirements.xml](../../doxygen/lab-require/out/xml/requirements.xml) | 聚合列表：5 条原始 ID；仅 `SSY-LLR-003` 有 `satisfiedby`，absent = 四个 gap |
| [lab-require/out/xml/requirement__s_s_y-_l_l_r-003.xml](../../doxygen/lab-require/out/xml/requirement__s_s_y-_l_l_r-003.xml) / [001](../../doxygen/lab-require/out/xml/requirement__s_s_y-_l_l_r-001.xml) / [002](../../doxygen/lab-require/out/xml/requirement__s_s_y-_l_l_r-002.xml) / [004](../../doxygen/lab-require/out/xml/requirement__s_s_y-_l_l_r-004.xml) / [005](../../doxygen/lab-require/out/xml/requirement__s_s_y-_l_l_r-005.xml) | 单条 `kind="requirement"` compound：原始 ID 在 `<compoundname>`；005 的空 `<title>` 与正文回退为转义证据 |
| [lab-require/out/xml/fuel__monitor_8c.xml](../../doxygen/lab-require/out/xml/fuel__monitor_8c.xml) | 代码成员 `fuel_monitor_update`：`<satisfies><requirement refid="requirement__s_s_y-_l_l_r-003">`、`<location file="src/fuel_monitor.c" line="5" ... bodystart="5" bodyend="10"/>` |
| [lab-require/out/xml/requirements_8dox.xml](../../doxygen/lab-require/out/xml/requirements_8dox.xml) | 生成 `.dox` 的 **file compound** 源码 listing，**不是**需求聚合；名字相近不可混淆 |
| [lab-require/warnings.log](../../doxygen/lab-require/warnings.log)、[run.stdout.log](../../doxygen/lab-require/run.stdout.log)、[run.stderr.log](../../doxygen/lab-require/run.stderr.log) | 主闭环成功日志：三者均 0 字节；rc 由本次复跑记录为 0 |
| [lab-require/generator-tests.log](../../doxygen/lab-require/generator-tests.log) | 生成器 12 个 unittest 全 OK 的原始日志 |
| [lab-require/cases/warnings-duplicate.log](../../doxygen/lab-require/cases/warnings-duplicate.log)、[warnings-empty-id.log](../../doxygen/lab-require/cases/warnings-empty-id.log) | Doxygen 1.18.0 对重复/空 ID 的原始告警；对应 `out-duplicate/xml/requirements.xml`、`out-empty-id/xml/requirement_.xml` 展示 rc=0 仍产出但首条胜出/空名实体 |
| [lab-require/cases/warnings-unknown-default.log](../../doxygen/lab-require/cases/warnings-unknown-default.log)、[warnings-unknown-gated.log](../../doxygen/lab-require/cases/warnings-unknown-gated.log) | 未声明引用：默认 rc=0 仅 warning；`WARN_AS_ERROR=YES` 变 error、rc=1、无完整 XML |
| [lab/probes/summary.txt](../../doxygen/lab/probes/summary.txt)、[run-summary.log](../../doxygen/lab/probes/run-summary.log) | 1.18.0 / 1.9.8 各探针 XML 提取与退出码摘要；原始 XML 在各 `out/<探针名>/xml/`，原始日志在 `logs/` |
| [lab/probes/logs/1.18.0-unknown.log](../../doxygen/lab/probes/logs/1.18.0-unknown.log)、[1.18.0-alias.log](../../doxygen/lab/probes/logs/1.18.0-alias.log)、[1.9.8-unknown.log](../../doxygen/lab/probes/logs/1.9.8-unknown.log)、[1.18.0-native-refs.log](../../doxygen/lab/probes/logs/1.18.0-native-refs.log) | 原文告警：unknown requirement 两行；同名 alias 的 `@satisfys` 未知命令；旧版 unknown command；native-refs 仅 999 一条 |
| [lab/probes/logs/1.9.8-native-catalog.log](../../doxygen/lab/probes/logs/1.9.8-native-catalog.log) | **0 字节**：1.9.8 收到原生目录无告警（配合 [out/1.9.8-native-catalog/xml/requirements_8dox.xml](../../doxygen/lab/probes/out/1.9.8-native-catalog/xml/requirements_8dox.xml) 仅 file listing 证明静默丢弃） |
| [lab/probes/out/1.18.0-unknown/xml/unknown_8c.xml](../../doxygen/lab/probes/out/1.18.0-unknown/xml/unknown_8c.xml)、[out/1.9.8-unknown/xml/unknown_8c.xml](../../doxygen/lab/probes/out/1.9.8-unknown/xml/unknown_8c.xml)、[out/1.18.0-alias/xml/aliased_8c.xml](../../doxygen/lab/probes/out/1.18.0-alias/xml/aliased_8c.xml) | 三种关键形态的原始 XML：1.18 悬空 `<satisfies>` 且详细正文空；1.9.8 只有普通文字；1.18 被 alias 覆盖为 `<xrefsect>` |
| [tools/doors_csv_to_requirement_catalog.py](../../doxygen/tools/doors_csv_to_requirement_catalog.py)、[tools/test_doors_csv_to_requirement_catalog.py](../../doxygen/tools/test_doors_csv_to_requirement_catalog.py) | 参考生成器 SHA-256 `707144dbc74835fe6b9561ff2d19c9f65f661f6eeb38da815cf2191d78d2e352`；回归测试 SHA-256 `51de2f0a963bed5b6cfd699e6451f9072f330cb69fc6d06cb51679836161dbc1` |
| [Doxyfile.template](../../doxygen/Doxyfile.template)、[Doxyfile.legacy-1.9.template](../../doxygen/Doxyfile.legacy-1.9.template)、[aliases-legacy-1.9.cfg](../../doxygen/aliases-legacy-1.9.cfg)、[README.md](../../doxygen/README.md) | 推荐原生模板、旧版降级模板与导航；模板 SHA-256 `933d625623d6f1f57202b4c94e157f9a5fa38cc0490a9164c129d40b395d4d91` |

> 说明：大体积 Doxygen 二进制与下载缓存（原 `.tools` 目录）不纳入交付，实验后可删除；本索引只列实际交付的文本/XML/日志。旧版探针的 1.9.8 二进制是官方 DMG 中 x86_64 构建，在 macOS 经 Rosetta 运行。

## 9. 官方文档引用与访问日期

以下官方页面均于 **2026-12-17（Asia/Shanghai）** 访问/核对；本报告的“实测”结论以本地 Doxygen 输出为准，文档仅用于确认命令形态、选项语义与默认值。

| 官方文档 URL | 用于核对的事实（本次引用） |
|---|---|
| <https://www.doxygen.nl/manual/commands.html#cmdrequirement> | `\requirement <id> [(title)]`：注释块声明需求，所有需求汇总到单页；可由普通链接命令或 `\satisfies`/`\verifies` 引用。 |
| <https://www.doxygen.nl/manual/commands.html#cmdsatisfies> | `\satisfies <req-id> [(short description)]`：引用需求，所在函数/类/符号被认为对该需求的实现有贡献；一条注释可含多个 satisfies 指向不同需求，一个需求可有多个贡献者。 |
| <https://www.doxygen.nl/manual/commands.html#cmdverifies> | `\verifies <req-id> [(short description)]`：测试/验证关系的官方说明。**本报告未实测此命令。** |
| <https://www.doxygen.nl/manual/config.html#cfg_generate_requirements> | `GENERATE_REQUIREMENTS` 默认 `YES`；启用时至少出现一个 `\requirement` 注释块才自动创建 requirements 页。 |
| <https://www.doxygen.nl/manual/config.html#cfg_req_traceability_info> | `REQ_TRACEABILITY_INFO` 默认 `YES`；可取 `YES/NO/UNSATISFIED_ONLY/UNVERIFIED_ONLY`，控制需求页的追溯信息显示。 |
| <https://www.doxygen.nl/manual/config.html#cfg_warn_as_error> | `WARN_AS_ERROR`：`YES` 遇到 warning 立即停止；`FAIL_ON_WARNINGS` 继续运行但结束时非零。 |
| <https://www.doxygen.nl/manual/custcmd.html> | Doxygen 自定义命令 `ALIASES` 的官方用法；旧版降级 `satisfies=\xrefitem ...` 使用。 |
| <https://www.doxygen.nl/manual/output.html> | `GENERATE_XML` 等输出格式说明；“默认 HTML 给人看、XML 给机器消费”的依据。 |

## 10. 未验证项与残余边界（显式）

- **真实环境**：未连接真实 DOORS，未执行 DXL，快照为合成数据；真实 DOORS 8.3/9.2 的 DXL 权限、导出编码与基线一致性见 [01 方案](01-doors-integration.md)，本报告不背书。
- **版本矩阵**：只实测 Doxygen 1.18.0 与 1.9.8。未测 1.8.x、1.17.x、1.18.0 之后版本以及 Windows/Linux 官方包；只能确认 1.18.0 有原生而 1.9.8 没有，不能推断所有更早版本都无。升级/最低版本以目标平台复跑为准。
- **语言范围**：端到端仅 C（`.c`）。C++/头文件/宏展开/模板、Java、Python 等未在本实验覆盖；现有源码若依赖宏生成 `@satisfies`，须另行验证。中文标题/正文仅有生成器输出单测；Doxygen 对中文的端到端渲染没有独立原始 XML。`\verifies`、`@requirement` 反斜杠声明写法、声明与 `@satisfies` 在同一注释块等组合未测。
- **输出面**：只检查 XML 与日志；未生成/目视核验 HTML/LaTeX requirements 页面，`REQ_TRACEABILITY_INFO=NO` 对 XML 的影响未单独隔离（保守保持 `YES`）。XML 仅用 Python ElementTree 读取，未做完整 XSD 校验。
- **生成器职责缺口**：生成器不读 DOORS、不校验快照哈希/范围、不输出 Module/Status 等字段、不内嵌快照哈希/版本；这些必须由 CI/适配层清单补齐（6.1）。它只拒绝控制字符和受控 ID 正则，真实 DOORS 若使用更宽编号须变更正则并加测试。未做大规模性能/内存基准、并发写测试；超长 ID（128 字符上限）只测生成器边界、未单独验证 Doxygen 输出。
- **语义边界**：Doxygen 只能证明“在这份受控输入里，该文档注释绑定到该符号/需求 ID 引用”；不能证明代码实现了需求、注释指对、测试执行或验证完成，也不提供 DOORS 基线/审批/变更审计。`@satisfies` 是人工声明线索，最终 covered/gap/orphan 由 Engine 对权威快照精确比对得出。
