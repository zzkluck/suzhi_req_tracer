# 05 · Google Test 与 LLR 测试追溯管理方案

| 项目 | 内容 |
|---|---|
| 文档定位 | SSY TraceWeave（溯织）主方案配套专题：验证/测试追溯域；不改变 [03-architecture](./03-architecture.md) 第 1–8 节 v1 的“实现声明”口径 |
| 日期 / 依据 | 2026-12-17；本地 GTest 1.18.0 重跑、归档 Doxygen 1.18.0 probe、研究原型 28 个单元测试 |
| 结论性质 | 工程方案 + 研究原型实测；**不是**产品验收、工具资格结论或 DO-178C 符合性声明 |
| 研究资产 | [`research/gtest/`](../../research/gtest/README.md)（原型、测试、夹具、原始输出、演示输出与复现记录） |

## 0. 执行摘要

**用户问题的直接回答：** 单元测试与 LLR 之间需要一条**独立于代码实现关系的“验证关系”**。推荐把“测试用例身份与预期结果”放在受控测试规格（有 DOORS 测试模块则用其只读快照；没有则先用受控映射清单），把源码内 `/// @verifies <LLR-ID>` 作为经评审的轻量验证意图声明，把 GTest 的 `--gtest_list_tests` 与 `--gtest_output=xml` 作为“测试代码—运行实例—执行结果”的事实来源，由 TraceWeave 离线适配器按稳定身份对账并分别呈现。**GTest 通过只是某次运行的断言结果，不是 LLR 已验证的结论。**

**核心推荐（按落地顺序）：**

1. **先立域，再接线。** `@satisfies` 只表示代码实现声明；`@verifies`/测试规格链接只表示“这个测试意图验证该 LLR”；GTest XML 是执行证据。三条关系分别存边、分别配色、分别统计，绝不并入 v1 的 `covered/gaps/coveragePct`，也不合成“总覆盖率”。（与 03 第 9 节一致。）
2. **权威放规格，源码放线索，运行名只做联接键。** 测试用例/规程/预期结果与“验证哪条 LLR”优先由 DOORS 测试模块的受控快照或经评审的受控映射清单批准；`/// @verifies` 可附着在测试宏前、随代码评审，是低成本入口，但本身只是待评审声明。`Suite.Name`、`TEST_P` 的运行全名会随参数化/重命名/过滤器变化，**不能当需求号或永久 ID**。
3. **执行证据要“绑定 + 对账 + 保守分类”。** 受控 CI 包装器记录 commit、二进制 SHA-256、工具链、实际 argv（含 filter/repeat）、退出码、时间与原始报告哈希；严格导入器按 GTest XML 的**子节点**而非单一 `result` 字段判状态，并把 XML 与精确二进制的注册清单 `--gtest_list_tests` 对账。过滤未跑、跳过、禁用、未运行、过期、失败重试绝不折成绿色。
4. **平台向后兼容增量。** 沿用主方案 [03-architecture](./03-architecture.md) §9.2 的可选顶层键 `tests` / `testCases` / `testRuns`（未来可选 `coverageRuns`），以次要 schema 版本演进；缺键表示“未接入/未收集”，不是 0 或 100%。`tests` 放 GTest 源模板/注解与受控验证用例规格，`testCases` 放精确二进制注册实例（`fullName` + `binarySha256`），`testRuns` 放运行证据；**运行与实例必须以 `(binarySha256, fullName)` 联接，不能只用裸 `Suite.Name`（跨二进制可重名）**。Overview 分栏、Trace Studio 增加验证测试页签、Test Matrix 独立矩阵、Gap Radar 增测试缺口、导出附原始 GTest XML/清单哈希。
5. **分阶段、按证据升级。** 0–2 天：把已可复用的研究原型接入合成演示闭环（目前还是独立 CLI，未进 Engine/Web）。2–6 周：一个真实模块小范围试点，先跑通 DOORS 测试规格或受控映射 → 源码标注 → CI 原始结果 → 评审。生产化再补新鲜度/重试历史/签名/权限/覆盖率域。工具是否需按 DO-330/ED-215 做资格评估，由项目 PSAC/质量体系对预期用途判定；生成式或任何自动生成的测试只是待评审草稿。

### 0.1 已实测、仅设计、未做的边界（先看这张表）

| 事项 | 当前证据状态 | 结论 / 不能说的话 |
|---|---|---|
| 本地 GTest 1.18.0 真实运行 | **【本次重跑】** `.build/sample_tests` 四种运行：basic（rc=1）、filtered（rc=0）、repeat=2（rc=0）、disabled+`--gtest_also_run_disabled_tests`（rc=1）；归一化时间字段后 XML/stdout 与 `real_output/` 逐字一致 | 仅证明**合成研究夹具**上的真实行为；不是航电测试证据 |
| 原型静态扫描、XML 导入、注册清单对账、报告 | **【已实现并实测】** 独立 Python CLI；修复后 `unittest` **28 tests OK**；CLI 输出与 `demo_output/` 一致 | 仅独立研究原型；未接入 `engine/`、`web/`；不是产品功能 |
| Doxygen 1.18.0 是否识别 GTest 宏前的 `@verifies` | **【归档探针实测】** 7 个带标注宏位点全部产出原生 `<verifies>`（9 条引用）；第 8 个未标注 `TEST` 无 verifies | Doxygen 把宏调用当伪函数 `TEST/TEST_F/TEST_P`；**不是** GTest 原生能力，也不产生 TEST_P 运行实例；本次未重跑 Doxygen，只核验归档文件哈希/XML/日志 |
| GTest 自身对注释/追溯的支持 | **【官方文档与源码 + 实测】** 无需求概念；`@verifies` 只是普通注释，GTest 不解析 | 不要写“GTest 支持 @verifies” |
| `tests` / `testCases` / `testRuns` 进入 canonical model、Test Matrix UI、DOORS 测试模块导出 | **【仅设计建议，契约以 03 §9.2 为准】** | 尚未实现；主方案已写入可选扩展契约，Engine/Web 未消费；研究原型只是独立 `tw.gtest-*` 中间格式 |
| 重试历史、新鲜度判定、CI 签名、覆盖率导入、TYPED_TEST | **【未实现 / 未实测】** | 不得在演示或汇报中宣称具备 |

> 证据阅读顺序：先看本报告 §9“原型现状”，再看 `research/gtest/README.md` 与 `verification/`；`fixtures/` 与 `demo_output/` 中所有需求编号与测试夹具都是**合成研究数据**，运行清单的 commit 是全零占位、时间是人工推导，**不是真实仓库提交或 CI 认证**。

---

## 1. 适航与测试定位：GTest 是框架，不是“自动合格”的验证

### 1.1 DO-178C Level C 下的证据链位置

按公开通行理解（最终以项目批准的 PSAC、SDP、验证计划与适用目标为准）：机载软件研制保证需要用双向追溯和基于需求的验证活动表明需求被正确实现与验证。对 Level C，在批准的计划裁剪下通常包括：基于需求的**正常范围与鲁棒性**测试用例/规程、需求 ↔ 测试用例/规程/结果的可追溯性、与其等级相称的独立性、以及结构覆盖分析（C 级通常为语句覆盖；其它等级/补充目标见标准与计划）。FAA AC 20-115D 明确 DO-178C/ED-12C 是“可接受方法而非唯一方法”，不具强制性；DO-330/ED-215 则规定工具资格过程，是否要做取决于工具用途与取证主张（见 [04-assurance](./04-assurance.md) §1）。

| 证据环节 | 应有产物（权威所在） | GTest / TraceWeave 的角色 |
|---|---|---|
| 需求 LLR | DOORS 8.3/9.2 已批准基线的低层需求（LLR）；TraceWeave 只读快照 | 统一编号与范围分母，不引入测试对象 |
| 基于需求的测试设计 | 测试用例 / 规程 / 预期结果 / 正常·边界·鲁棒性类别，存于 DOORS 测试模块或受控测试规格 | TraceWeave 引用稳定 caseId；**不生成/不批准预期结果** |
| 测试代码 | GTest 源码与夹具（`TEST/TEST_F/TEST_P`…）；受控仓库提交 | GTest 编译并执行宏；TraceWeave 静态定位模板、显示声明 |
| 测试执行结果 | CI 原始 GTest XML、stdout/stderr、运行清单、退出码、环境/二进制绑定 | GTest 产出 XML/日志；TraceWeave 规范化与对账、只读呈现 |
| 结果分析与验证结论 | 验证工程师/独立评审对失败、跳过、覆盖风险的分析与签核记录 | TraceWeave 只列事实、缺口、疑点，不替代结论 |
| 结构覆盖证据 | 经批准覆盖工具在受控构建上的原始报告（如 gcov/lcov、LLVM 工具链或组织既有流程） | **GTest 不产出覆盖率**；未来独立 `coverageRuns` 域展示，不与测试通过率混算 |

**管理含义：** 一条 LLR 的“验证状态”至少由四层信息构成：①是否有经批准的、来自测试规格的验证关系；②正常/边界/鲁棒性等测试意图是否齐全；③当前代码提交上对应用例是否有合格的受控执行结果；④结构覆盖与结果分析是否满足计划。TraceWeave 首版只能把其中一部分结构化，**不能把 GTest 绿色等价为这四层全部完成**。

### 1.2 GTest 能做什么、不能做什么

- **能做：** 定义并注册测试、执行断言/夹具、按选项过滤/重复/包含禁用测试；报告每个测试通过、失败、跳过或未运行；`--gtest_output=xml:<file>`（或 JSON）写 JUnit 风格报告；`--gtest_list_tests` 列出该二进制注册的测试实例；`GTEST_SKIP()` 运行时跳过、`DISABLED_` 前缀静态禁用。
- **不能做：** 不知道 LLR、DOORS 或需求文本；不解析/执行 `/// @verifies`；不验证测试 oracle 是否正确、是否覆盖正常/边界/鲁棒性；不保证独立性；不测量语句/分支等结构覆盖；不证明被测实现符合需求；不自动满足工具资格。
- **通过的真实含义：** 在记录的二进制、提交、构建与环境配置下，被执行的断言没有失败。它不覆盖未写出的断言、未选取的场景、错误预期、共享误解、被过滤/禁用/跳过的情况或其它配置。

### 1.3 对“一定程度上依赖 GTest 或任何形式的代码测试”的治理要求

1. **测试设计与预期独立有据。** 每个被管理的 LLR 应有从需求/测试规格导出的用例、输入/条件、预期结果及类型（正常、边界、鲁棒性）；测试代码只是实现这些用例。不要只从实现反推 oracle，否则实现与测试可能复制同一误解。
2. **GTest 用法只是工具链选择，不降低验证标准。** GTest 不是经适航批准的“合规开关”；其 XML 是可被改写的文本，必须由受控 CI 生成、与提交/二进制绑定、原始文件留档并哈希。平台信任的是“可追溯的来源与一致性”，不是哈希本身（哈希只能证明同一字节）。
3. **生成式 AI / 模板 / 脚本生成的测试（乃至任何生成代码）：** 生成物只是**待评审草稿**。必须由有资质人员按批准流程评审、修改并纳入配置管理；记录生成器/模型/模板版本、提示/参数、输入范围、种子与可复现性（按组织要求）；预期结果必须来自受控 LLR/测试规格并由人确认；禁止自动提交、自动建立“已批准验证关系”、自动写 DOORS 或自动把 LLR 标为已验证；不得用“AI 生成且通过”主张独立验证。若生成工具本身替代或减少了验证活动，需按组织质量体系评估是否构成需资格的工具；关于生成式工具接触受控数据的限制按项目制度执行。
4. **工具资格判断：** TraceWeave 的解析器/规范化器若仅辅助人工查阅，通常需要按内部质量标准验证其适用性；若其输出被直接当作审定证据、替代人工检查或自动判定符合性，则需要更严格的工具评估，可能触发 DO-330/ED-215 资格活动。本报告不替项目下结论；GTest、CI wrapper、导入器、Doxygen、覆盖工具与平台都应在 PSAC/工具计划中按预期用途分类。

---

## 2. 关系模型：多对多，分边、分色、分指标

### 2.1 最小对象与关系（概念模型）

| 关系 / 对象 | 定义 | 不表达什么 |
|---|---|---|
| `Implements`（实现声明，v1） | 经评审的 `@satisfies` 将 LLR 关联到代码位置（已有域） | 不表达该代码被测试覆盖或实现正确 |
| `VerificationIntent`（验证关系） | 经评审的测试用例/规程“旨在验证”某 LLR；来源可为 DOORS 测试模块已评审 links、受控映射清单，或评审通过的源码 `@verifies` | 不表达测试已执行/通过，更不表达验证充分 |
| `VerificationCase`（受控验证用例规格） | 组织/测试规格发放的稳定编号 `verificationCaseId`（即“稳定 TestCaseId”，置于 `tests.verificationCases` 建议键），带标题、预期结果、规程、类型（正常/边界/鲁棒性）与评审状态 | 不等同于 C++ 函数名或 GTest 运行名；不与契约 `testCases`（注册实例）混用 |
| `TestTemplate`（测试代码模板） | 一次提交中某个 `TEST/TEST_F/TEST_P` 宏实例：仓库、路径/行、suite/name、宏种类、源文件摘要 | 不是已批准用例；一个用例可对应多个模板/提交历史 |
| `TestInstance`（运行实例，对应契约 `testCases`） | 精确二进制上 GTest 实际注册的运行全名 + `binarySha256`，例如 `(4ce2dd…233b, BoundaryValues/ParamAltitude.ClampHonorsBoundaries/Bound0)` | 不是稳定身份；随参数化/命名/重命名变化；跨二进制可同名 |
| `TestRunResult`（执行观测） | 某 `runId` 下每个实例的原始 `outcome`、时长、失败计数/消息摘要；输出规范化证据 | 不表达 LLR 通过、验证是否充分 |

关系链：**LLR ↔ VerificationIntent ↔ VerificationCase（预期/规程/类型） ↔ `tests` 源模板/`testCases` 注册实例映射 ↔ `testRuns` 的 TestRunResult**；结构覆盖是另一条 `CoverageRun ↔ 代码/测试范围` 证据边。

### 2.2 多对多与“部分验证”必须可见

- **一个测试验证多条 LLR：** 夹具 `AlertFixture.DoesNotRaiseBelowThreshold` 同时声明 `SSY-LLR-005` 与 `SSY-LLR-007`；`AltitudeTest.BoundaryAndRobustness` 同时声明 `003`、`004`。
- **一条 LLR 有多个测试/多类场景：** `SSY-LLR-003` 在合成夹具中由 2 个 `TEST` 模板 + 1 个 `TEST_P` 模板的 2 个运行实例覆盖，共 4 个注册实例；真实运行中若其中一个失败、其它通过，报告状态为 `failed`，不是二元“LLR 通过/不通过”。
- **只有部分证据的状态：** 真实 basic 运行报告（合成 LLR 共 6 条）：`SSY-LLR-005` 的 2 个测试一个失败一个通过 → `failed`；`SSY-LLR-006` 的测试一个运行时 `skipped`、一个静态 `disabled` → `incomplete`（**没有通过证据**）；`SSY-LLR-008` 无任何关联测试 → `no_tests`；`003/004/007` 为 `all_passed`（仅表示该次 XML 中被期望的全部已注册实例通过）。所有这些都是**执行状态**，不是“已验证”。
- **设计建议：** LLR 的验证完整度应由批准验证策略定义，通常覆盖正常/边界/鲁棒性用例的“已评审测试意图 + 有效执行结果 + 未关闭异常”。TraceWeave 输出“已有多少已批准验证用例 / 本 run 通过多少 / 哪些类型缺失”，把“是否充分”留给验证工程师签核；不得把单个 `all_passed` 写成“需求满足”。

### 2.3 稳定 TestCaseId 与 Suite.Name 的映射（不把测试名当需求号）

- 稳定 TestCaseId（canonical 建议字段 `verificationCaseId`；不要与契约 `testCases` = GTest 注册实例混淆）建议由测试规格/QA 发放：如 `TST-ADM-0021`，在受控映射清单、DOORS 测试对象业务标识或测试管理库中分配；**删除/重命名测试代码不得自动改号**，历史别名由评审变更单维护。一个 `verificationCaseId` 可对应多条 `templateKey`（正常/边界/鲁棒性实现）与多个提交版本；映射带 `validFromCommit` 或由快照+提交决定。
- 原型 `twtc_<sha256(repoKey,path,suite,name)[:24]>` 是**平台临时替代身份**，已在输出中显式 `caseIdAuthority: "platform-surrogate-not-approved"`。它不因源码内容/行号改动而变，但会因路径/suite/name 改名而变；不能冒充批准用例号。
- GTest 运行名 `Suite.Name` 只用于**同一二进制** run 内的精确联接，完整键是 `(binarySha256, fullName)`。`TEST_P` 运行全名是实例化名+测试名+参数名（夹具中 `BoundaryValues/ParamAltitude.ClampHonorsBoundaries/Bound0`），不是源码 `ParamAltitude.ClampHonorsBoundaries`；原型从 `--gtest_list_tests` 与 XML 得到运行名，再按模板→实例映射汇总。生产应把注册清单与生成它的二进制 SHA-256 一并快照（`testCases` 带 `fullName` + `binarySha256`）；不要按测试名相似度猜映射。
- 同名测试/重复注册/未知映射必须报问题；原型对重复模板/重复注册/不可唯一匹配的实例不允许“任选一个”。

### 2.4 分色与分指标的展示约定（建议，UI 尚未实现）

| 维度 | 数据边/结果 | 建议视觉语言（仅建议 token） | 指标/口径示例（分开显示） |
|---|---|---|---|
| 实现声明 | LLR ↔ `@satisfies` 代码位置 | 青蓝实线/实心（沿用 v1） | 既有 `covered/gaps/coveragePct`（实现声明口径）不变 |
| 验证关系 | LLR ↔ 已批准测试用例 | 紫色虚线/空心标签；候选/未评审用琥珀虚点 | “验证关系覆盖”：有 ≥1 条已批准验证关系的在范围 LLR / 在范围 LLR；未评审候选不计入分子；无关系≠未验证 |
| 测试代码映射 | 用例 ↔ 源码模板/注册实例 | 紫色细点线指向代码符号 | “用例已定位到源码模板/注册实例”的比例；孤立模板/孤立实例另列 |
| 执行结果 | run → 用例/实例 | 仅结果徽标用绿/红；需求行不整体染绿；跳过/禁用/未运行灰；过期/未知琥珀斜纹 | 分运行：通过、失败、跳过、禁用、未运行、错误的**实例计数与分母**；不能写“验证通过率”替代 |
| 结构覆盖（未来） | 覆盖工具 run → 代码范围 | 独立第三域/第四条色阶 | 工具、版本、范围、准则、原始报告哈希；不与声明覆盖或执行通过率相加 |

所有导出/页面固定脚注：“**执行结果仅说明该次运行中 GTest 报告的事实；不等于需求验证充分、独立验证完成或适航批准。**”

---

## 3. 测试链接从哪里来：方案比较、推荐与 Doxygen 实测

### 3.1 方案比较

| 方案 | 做法 | 优点 | 主要风险/限制 | 结论 |
|---|---|---|---|---|
| A. DOORS 测试模块原生链接 | 在 DOORS 测试用例/规程对象中维护到 LLR 的 link，DXL 只读导出测试模块快照 | 权威来源清晰、与需求管理同库、可评审/基线化 | 依赖现场确有测试模块与规范链接；DXL/字段待真实环境验证；不自动继承到源码/实例 | **有则首选为“用例—LLR”权威** |
| B. 受控外部映射清单 | Git/测试管理库中评审的 CSV/JSON/YAML：`verificationCaseId, llrId, kind, expectedResult, procedureRef, reviewRef, owner, status` | 不要求改源码或 DOORS；diff/评审/版本化容易；无 DOORS 测试模块时最可行 | 易与代码脱节；必须把清单与提交/代码位置绑定并双向核对；存在私有格式成本 | **无 A 时的推荐起步权威；生产可与 A 合并** |
| C. 源码内评审的 `/// @verifies <LLR-ID>` | 紧邻 TEST/TEST_F/TEST_P 的文档注释，随 PR 评审 | 就近、低成本、可静态检查；Doxygen 1.18 可原生输出结构化引用；适合开发自检+评审入口 | 注释不参与编译、易漏/错/重命名/复制；需评审后才能成为验证关系；跨语言/多行宏/生成代码需适配；GTest 不解析；不能表达完整规程/预期结果 | **推荐做验证意图的声明载体，不单独作为最高权威** |
| D. 运行名/函数名编码需求号 | 如 `TEST(LLR_003, Boundary)` | 无需额外文件 | 把需求号焊进 GTest 标识；需求改号/重命名/参数化/多对多立刻脆弱；孤立与误读风险高 | **不推荐为主方案** |
| E. 运行时动态注册/自定义 listener 写元数据 | 测试代码运行中上报链接 | 灵活 | 需执行被测代码才知映射，证据自证、难静态审查，复杂且可伪造 | 仅可作可选辅助，不作证据主链 |

**推荐组合（混合、可审计）：** ① A 或 B 管“稳定 `verificationCaseId`（稳定 TestCaseId）、预期结果、类型、已批准验证关系”；② C 管“源码位点确实声明验证哪些 LLR”的轻量评审线索，与 ① 对账：一致→可列为 approved 关系；不一致→保留两方并列出冲突，不静默覆盖；③ GTest registry/XML 管“该提交的测试实例和执行事实”。第一阶段可以只用 B+C+GTest 原始输出跑通，不要求先改造 DOORS。

### 3.2 【实测】Doxygen 1.18.0 对 GTest 宏前 `@verifies` 到底做了什么

证据：[probe 配置](../../research/gtest/fixtures/doxygen_probe/Doxyfile)、[归档 XML](../../research/gtest/real_output/doxygen_1.18_probe/namespaceadm__fixture.xml)、[告警日志](../../research/gtest/real_output/doxygen_1.18_probe/warnings.log)、[运行元数据](../../research/gtest/real_output/doxygen_1.18_probe/run-metadata.txt)。运行元数据记录：Doxygen 1.18.0（提交 `8e760943e5d9581a444cf327f43a0b4d20d29482`），命令在 `research/gtest` 运行，rc=0、stderr 为空、告警 9 条；归档 XML 与 `.build/doxygen-probe/xml` 副本 SHA-256 一致。**归档形成后未重跑 Doxygen，只核验归档产物与哈希；结论限于该次真实探针配置。**

- 配置：`GENERATE_REQUIREMENTS = YES`、`EXTRACT_ALL = YES`、`EXTRACT_STATIC = YES`、`GENERATE_XML = YES`，输入为合成夹具 `sample_tests.cpp`。这与此前 [02-doxygen-integration](./02-doxygen-integration.md) 的 Doxygen 1.18 原生需求命令实测同族。
- **结果（与“只是普通文本、不识别”的猜测不同）：** fixture 中 8 个单行 `TEST/TEST_F/TEST_P` 宏调用被 Doxygen 当作函数定义解析，生成 8 个伪函数 `memberdef`（6 个 `TEST`、1 个 `TEST_F`、1 个 `TEST_P`）。其中 7 个宏前有 `/// @verifies ...` 的位点，**全部**在对应 memberdef 下产生原生结构化 `<verifies><requirement refid="requirement__…"/></verifies>`，共 **9 条 requirement 引用**（多行标注的每个 ID 各成一条）；未标注的第 8 个 `TEST(UnannotatedTest, PassesButHasNoVerificationAnnotation)` 没有 `<verifies>`。`kind="function"`、`name` 分别是 `TEST`/`TEST_F`/`TEST_P`，`argsstring` 如 `(AltitudeTest, StepWithinRange)`；`TEST_F` 把 `AlertFixture` 链接成 class，`TEST_P` 仅一条伪函数。
- **不能过度解读：**
  1. 这不是 GTest 的追溯特性，而是 **Doxygen 1.18 的解析/需求命令能力**对普通 C++ 文件的副作用式识别。GTest 编译器/运行器完全看不到 `@verifies` 的语义，注释写错/漏写不影响测试运行。
  2. Doxygen **没有**理解 GTest 身份：`TEST_P` 只有一个模板伪函数，没有 `BoundaryValues/ParamAltitude` 两个运行实例；`INSTANTIATE_TEST_SUITE_P(...)`、`ParamName` 只是普通 memberdef；无法从 `<verifies>` 直接得到 `Suite.Name`/实例全名。必须另用适配器以 `file + line` 或 `argsstring` 对照独立扫描结果，再与 `--gtest_list_tests`/XML 联接。
  3. 探针没有提供经批准的 `@requirement` 声明目录，因此 9 条引用都出现 `warning: Reference to unknown requirement 'SSY-LLR-003' found`（共 9 行），rc 仍为 0、没有生成聚合 `requirements.xml`。这说明**仅有标签不能当闭环**：生产中应由 DOORS 已批准 LLR 快照生成受控只读需求声明目录，设 `WARN_AS_ERROR=YES`/检查日志，再由适配器校验每个 refid 能在目录解析；否则悬空引用可能被误读为有效。
  4. 探针只覆盖单行宏、该 Doxyfile 配置与 80 行合成夹具；多行宏、`TYPED_TEST*`、宏展开/条件编译、字符串内伪代码等未验证。原生 Doxygen XML 不提供每条标签的源码行/注释跨度（需原文扫描补充，见 02 与架构 §5.4），所以**不能以 Doxygen 取代独立静态扫描器**；但反过来，若环境已有 Doxygen 1.18，可将其 `<verifies>` 作为交叉校验的第二个来源，跟独立扫描对账。

### 3.3 源码标注规范（原型已实现，建议试点采用）

- 仅认**文档注释** `///`、`//!`、`/** ... */`（`// @verifies` 普通注释不算），必须是宏前**紧邻**的注释块，中间只允许空白；普通注释、代码或空行会断开附着 → 产生 `TW-GTEST-VERIFIES-UNATTACHED` 或视为未标注。
- **一条命令一个合法 ID**：`/// @verifies SSY-LLR-003`；可带括号人类说明 `/// @verifies SSY-LLR-003 (正常高度范围)`。逗号/空格多 ID、空值、额外 token 等一律 `TW-GTEST-VERIFIES-MALFORMED`（error），不拆猜、不形成关系。重复同一 ID：保留原文，仅折叠一条关系并警告 `TW-GTEST-VERIFIES-DUPLICATE`。
- 编号必须与当前批准 LLR 快照精确相等；未知/范围外 → 验证侧孤立引用、error，不计入任何 LLR；同一模板多个不同 LLR 可多行重复；无标注测试保留为未映射测试（`TW-TEST-UNMAPPED`），不臆断它对应哪条 LLR。
- **`TEST` / `TEST_F` / `TEST_P` 支持范围：** 原型只正则识别这三个单行宏头；`TEST_P` 只把 `@verifies` 挂在模板上，所有注册实例共用关系；`TYPED_TEST/TYPED_TEST_P` 未实现，需后续按类型参数实例扩展，不能默认为已支持。自定义参数命名/多 instantiation 需由 GTest registry 说话；不可唯一映射时 `TW-GTEST-TEMPLATE-AMBIGUOUS` / `TW-GTEST-REGISTERED-WITHOUT-SOURCE`，不猜。
- 源码变更使模板/实例消失或改名：保留显式问题项与历史映射，不自动继承；由评审更新。Doxygen 侧警告与独立扫描集合不一致时列冲突。

---

## 4. 执行证据：GTest XML 语义、真实观测与严格导入规则

### 4.1 GTest 官方输出及本研究的真实观测

GTest 1.18.0 官方文档（`docs/advanced.md`：Generating an XML Report / Generating a JSON Report）说明 `--gtest_output=xml:path` 或 `GTEST_OUTPUT` 产出 JUnit 风格 XML；`--gtest_output=json:path` 是替代格式。**原型只实现 XML 路径（上游 1.18 的 `XmlUnitTestResultPrinter`，见 `googletest/src/gtest.cc` 4311–4350 左右），未实现 GTest JSON、JUnit/CTest/Bazel 导入。** `--gtest_list_tests` 只列注册，不执行；stdout 的 `[ RUN ]/[ OK ]/[ FAILED ]` 只用于诊断，不作为机器判定的首选来源。原型使用 XML + 精确二进制 `--gtest_list_tests`。

本地真实运行（`.build/sample_tests`，SHA-256 `4ce2dd…233b`；夹具源 SHA-256 `7339ce…72b`）的字段与陷阱：

| 真实场景（研究夹具） | GTest 1.18.0 XML / 进程实际观测 | 原型结果与说明 |
|---|---|---|
| 正常通过（如 `AltitudeTest.StepWithinRange`） | `<testcase status="run" result="completed">` 无子节点；进程 rc=0（当全通过） | `passed` |
| 断言失败（`AlertTest.RaisesAtThreshold`，故意失败） | **`status="run" result="completed"` 仍是 completed**；有 `<failure message="…" type="">` 子节点；整体 rc=1，根 `failures="1"` | `failed`（先看 `<failure>`，绝不能只看 `result`） |
| 运行时跳过（`AlertTest.SkippedCase`，`GTEST_SKIP()`） | `status="run" result="skipped"`，有 `<skipped message>`；不在 PASSED 计数 | `skipped`（不是通过、不算“已执行通过”） |
| 静态禁用（`AlertTest.DISABLED_DisabledCase`，默认运行） | **`status="notrun" result="suppressed"`**，timestamp 1970-01-01；根 `disabled="1"`；`--gtest_list_tests` 仍列出它 | `disabled`；注册清单仍列出它，console 仅 `Running 8 tests`，XML 根 `tests="9"` |
| 同一二进制加 `--gtest_also_run_disabled_tests` | 禁用用例变成 `status="run" result="completed"` 且真实通过；根仍写 `disabled="1"`；结果 7 passed/1 failed/1 skipped（rc=1） | 该实例 `passed`；`disabled` 计数按逐用例状态为 0（根的声明值不当“未跑”依据） |
| `--gtest_filter=AltitudeTest.*` | XML 只包含 2 个匹配 testcase，根 `tests="2"`，rc=0；其余注册的 7 个实例**完全不在 XML** | 对被过滤的已注册实例标 `notrun`（`observedInXml=false`）；不能把 rc=0/根 tests=2 当全量通过 |
| `--gtest_filter=AltitudeTest.StepWithinRange --gtest_repeat=2` | stdout 有 2 次 `Repeating all tests`/两轮完成；**XML 仅 1 个 `<testcase>`，根 `tests="1"`，rc=0** | 原型按 XML 记 1 条 passed；不据此宣称重复 2 次、无偶发。生产需显式记录 repeat/重试策略，见 §4.3 |
| 复杂/异常形状 | 缺 `status`、未知 `result`、同 fullName 重复、根 `tests` 与条目数不符、`exitCode=0` 但 XML 有失败、根 `errors>0` 等 | 原型按 error/reject；见 §9 |

> 源码证据：`googletest/src/gtest.cc` 的 `OutputXmlTestInfo` 中 `status = test_info.should_run() ? "run" : "notrun"`；`result = should_run ? (Skipped() ? "skipped" : "completed") : "suppressed"`。失败断言不改变 `result="completed"`，只追加 `<failure>` 子节点。这解释了为什么“result=completed”不能当通过。

### 4.2 从 GTest 结果到需求执行状态（原型规则；仅“执行状态”）

原型报告对每条合成 LLR 的 `executionState` 仅使用以下枚举与优先级（报告 JSON 中为 `executionState`，**不是验证结论字段**）：

| 状态 | 判定（本快照 + 该 run） | 真实例子（`report_basic_run.json`） |
|---|---|---|
| `no_tests` | 该 LLR 在受评审测试集合中没有有效关联的注册实例 | `SSY-LLR-008` |
| `failed` | 任一期望实例结果为 `failed`（即使其它 passed） | `SSY-LLR-005`（1 failed + 1 passed） |
| `error` | 任一为 `error`（格式/异常）；只要 run `accepted=false`，整份报告直接拒出 | 无反例夹具（单测覆盖） |
| `all_passed` | **全部**期望实例都在本次 XML 中且均为 `passed` | `SSY-LLR-003`(4)、`004`(1)、`007`(1) |
| `notrun` | 期望实例均未在该 XML 观测到（过滤/未选/无条目） | filtered run 的 `005/006/007` |
| `incomplete` | 其余混合：passed + skipped/disabled/notrun；或全为 skipped/disabled | basic 的 `006`（skipped+disabled）；filtered 的 `003`（2 passed + 2 个 TEST_P notrun） |

**规则：** 期望测试集合取自“该源码提交的注册实例（注册清单）×模板映射×已批准/候选验证关系”，不是只看 XML 里出现了什么。过滤掉 7 个测试的 rc=0 run 仍使 `003` 为 `incomplete`、`005/006/007` 为 `notrun`；只有 `004` 因它唯一的用例确实运行而 `all_passed`。`all_passed` 也不进入 v1 的 covered/gaps 统计。生产中“本次运行结果”应加 `binding.freshness`（current/stale/unknown）并保留每次 run；原型无新鲜度。

### 4.3 严格导入器的必需规则（✅原型已做；⬜建议生产补齐）

**身份与清单字段（✅核心集已做，⬜仍缺的另列）**

- ✅ Manifest 必填非空：`runId`、`repoKey`、`commit`（必须 40 或 64 位小写十六进制完整哈希，拒绝短哈希）、`startedAt`（必须带时区的 ISO-8601）、`binarySha256`/`xmlSha256`（64 位小写 SHA-256 hex）、`framework{name:"GoogleTest",version}`、`compiler` 非空、`exitCode` 整数、`command` 非空字符串数组，或加 `filter` 字符串/null。原型只做格式/内部一致性；**不验证** commit 实际存在/干净、binarySha 对应实际二进制、编译选项完整。`fixtures/manifests/*` 中 `commit` 全零是显式占位；`startedAt` 由 XML 本地时间推出，不能冒充 CI 认证。
- ✅（本次修复）`filter` 必须与 `command` 实际 `--gtest_filter=<v>` 或 `--gtest_filter <v>` 完全一致；command 无 filter 而 manifest 写非空、或有 filter 而 manifest 为空/null、或 command 自身多个 filter 取值矛盾 → `TW-RUN-FILTER-MISMATCH` / `TW-RUN-FILTER-COMMAND-CONFLICT`，不接受。原因：规范化 run 元数据的 filter 若与真实 argv 矛盾，会让审阅者误判范围。修复前 `repeat_run` manifest 的 `filter:null` 与 command `--gtest_filter=AltitudeTest.StepWithinRange` 矛盾仍被接受，已修正并补测。
- ⬜ 建议生产必需：`runId` 全局唯一且不可复用（CI pipeline/job/attempt 生成）；`finishedAt`≥`startedAt`（UTC）；`buildId`、二进制/制品存储引用、编译器完整 version/flags、目标架构、容器镜像摘要/主机环境标识；`repoKey` 对应源码快照 ID、dirty=false、源码清单哈希；`testSuite`/注册清单哈希与逐实例清单绑定；CI 签名/出处在受控系统验证；一次 run 的 manifest 含原始 XML、stdout、stderr 路径/大小/SHA-256；重复/重试独立 `runId` 与 `attemptOf`/`attemptNo`，不得覆盖失败记录。

**XML 与结果完整性（✅原型已做）**

- ✅ 拒绝 XML >32 MiB、非 UTF-8、含 `<!DOCTYPE`/`<!ENTITY`（防实体注入），根必须是 `<testsuites>`；不支持的嵌套 `<testsuite>` 明确 error；缺 suite/name/测试名不猜身份；未知 `status`/`result` 组合→`error` 不猜通过；缺 `status`→`error`（仅旧版无 `status`/`result` 的兼容形状 `value=run` 且无 `result` 可按 legacy 规则标 passed 并带 `compatibilityWarnings`，不应在生产默认接受）。
- ✅ 失败子节点优先：有 `<failure>`→`failed`；有 `<error>` 或根声明 errors>0→`error`；有 `<skipped>` 或 `result="skipped"`→`skipped`；`notrun/suppressed` 且名字为 `DISABLED_` 约定→`disabled`；`run/completed` 且无失败→`passed`。
- ✅ 计数对账：根 `tests` = 解析 testcase 条目数；`failures` = failed 测试数（不是 failure 子节点数）；非法/缺失计数字段告警不静默填；根声明 `errors>0` 拒绝；同一 fullName 多条同时毒化为 `error/two+` 并报 `TW-GTEST-DUPLICATE-RESULT`，不取最后一条。
- ✅ 退出码矛盾：`exitCode==0` 但 XML 有 failed/error → 拒绝 `TW-GTEST-EXIT0-WITH-BAD-OUTCOMES`；`exitCode!=0` 但 XML 无 failed/error → 拒绝（崩溃/截断可能）；`accepted=false` 时结果清空、不生成任何需求状态，报告拒绝。
- ✅ `xmlSha256` 必须等于实际字节哈希；不等即 error/reject。不复制原始失败消息/绝对路径到规范化结果：只保留 `failureMessageDigests`（SHA-256）与计数/时长。⬜ 生产原始 XML/stdout 存在受控只读证据库，导出到外部时按密级脱敏；哈希不是脱敏（低熵秘密可被字典猜）。
- ⬜ 注册清单：以与该次测试二进制同一构建生成、受控采集的 `--gtest_list_tests` 输出为准；目录逐条目与模板唯一匹配；XML 中出现但不在注册清单的结果→error；注册条目无源码模板/不可唯一匹配→error；模板存在但无注册实例→warning 并显示，不把“源码有测试”当运行证据；原型要求调用方另给 `registered_tests.txt`，尚未验证它与该次 run 二进制是同一构建，生产应由 wrapper 一并采集并绑定哈希。

**处理与新鲜度（⬜原型未做，生产必须）**

- ⬜ **绑定：** 只接受 `run.commit == 当前测试代码提交` 且 `run.binarySha256` 等于当前提交按批准工具链可复现构建的二进制；不一致标 `stale` 不得当“当前通过”，也不能自动用旧结果补新提交。
- ⬜ **时序/重试：** 同一 `runId` 不可变；同一测试多次运行各自保留；重试只在预定义策略下选主证据（如“批准 CI 的最终 attempt”或“全部 attempt 均需通过”由计划定），不能“最后一次通过覆盖之前失败”。`--gtest_repeat` 未纳管前，证据等级 run 建议强制 `repeat=1`；如需重复/偶发检测，逐轮独立保存 XML/退出码或 wrapper 汇总，并显示 `repeat>1` 元数据。
- ⬜ **失败日志：** 原始 `<failure>`/`<skipped>` 的 message+CDATA 可能含路径、测试数据、姓名、密钥；规范化视图仅摘要，原始日志限制访问并设保留期；对导出内容做人工/规则脱敏。
- ⬜ **分片/过滤/环境：** 记录 `--gtest_shuffle`、seed、`GTEST_TOTAL_SHARDS/GTEST_SHARD_INDEX`、`--gtest_fail_fast`、超时/信号、`--gtest_also_run_disabled_tests` 等；对分片/过滤要有“应跑集合”的定义与合并规则，否则缺项一律未运行。原型只覆盖 `filter` 一致性，不解析这些 flag。

---

## 5. 平台集成方案（TraceWeave 离线）

### 5.1 Canonical model 向后兼容增量（建议；未实现）

沿用 [03-architecture](./03-architecture.md) §9.2 已定的可选顶层键 `tests`、`testCases`、`testRuns`（未来可选 `coverageRuns`），不修改 v1 任何字段/分母/统计。建议在批准后做**次要版本递增**（如 `schemaVersion: "tw.trace-model/1.1"`；最终由架构契约决定）：旧消费者忽略新增可选顶层键仍正确读取 v1；`requirements/codeLocations/gaps/orphans/issues/stats` 与 `covered/gaps/coveragePct` 数值必须不受存在测试数据影响。**缺键 = 未接入/未收集（UNKNOWN），不得显示为“0 个测试/100% 无缺口”。** 若接入是部分范围，必须在 `tests.collection` 标 `partial` 并列出未收集范围；`demo:true` 的合成测试数据与真实 run 必须物理/标识隔离。

按 03 §9.2 的三层对象边界：**`tests`** 保存 GTest 源层模板、原始 `@verifies` 标注与受控验证用例规格引用；**`testCases`** 保存从实际测试二进制 `--gtest_list_tests` 得到的精确实例（含参数化展开后的 `fullName` 与 `binarySha256`）；**`testRuns`** 保存一次受控运行的原始证据摘要与逐实例结果。**`testRuns` ↔ `testCases` 的联接键必须是 `(binarySha256, fullName)`，不能只用裸 `Suite.Name`（跨二进制可重名）。** 下表为字段提案：受控验证用例的稳定身份用 `verificationCaseId`（即业务上的稳定 TestCaseId），以免与 `testCases`（注册运行实例）混淆。

```json
{
  "schemaVersion": "tw.trace-model/1.1（建议；v1 字段原样保留，下面仅列新增可选键示意）",
  "tests": {
    "collection": {"status": "complete | partial | not_collected", "snapshotId": "…", "repoKey": "…", "commit": "<40|64 hex>", "collectedAt": "…Z", "scope": "…"},
    "sourceTemplates": [{
      "templateKey": "twtc_fa1438c6873e98e007e8ca89", "registration": "TEST_P", "suite": "ParamAltitude", "name": "ClampHonorsBoundaries",
      "file": "fixtures/gtest_real/sample_tests.cpp", "line": 63, "sourceSha256": "sha256:7339…72b", "scanner": "tw_gtest.prototype/0.1.0",
      "verifies": [{"requirementId": "SSY-LLR-003", "raw": "@verifies SSY-LLR-003", "line": 62, "reviewStatus": "candidate | approved", "source": "reviewedSourceAnnotation | controlledMapping | doorsLink", "reviewRef": "…", "verificationCaseRefs": ["TST-ADM-0021"]}]
    }],
    "verificationCases": [{
      "verificationCaseId": "TST-ADM-0021", "idAuthority": "doorsTestSnapshot | controlledMapping",
      "title": "…", "kind": ["normal", "boundary"], "expectedResultRef": "…", "procedureRef": "…",
      "status": "approved | candidate | rejected", "verifies": [{"requirementId": "SSY-LLR-003"}]
    }],
    "unmappedTemplates": [{"templateKey": "twtc_…", "reason": "no_verifies_annotation | not_reviewed | ambiguous"}],
    "issues": [{"code": "TW-…", "severity": "warning | error", "message": "…", "subjectRefs": ["…"]}]
  },
  "testCases": [{
    "binarySha256": "sha256:4ce2dd…233b", "fullName": "BoundaryValues/ParamAltitude.ClampHonorsBoundaries/Bound0",
    "valueParam": "0", "templateKey": "twtc_fa1438c6873e98e007e8ca89", "registration": "TEST_P"
  }],
  "testRuns": [{
    "runId": "ci-20261217-0042-attempt1", "accepted": true,
    "binding": {"repoKey": "…", "commit": "<40|64 hex>", "binarySha256": "sha256:4ce2dd…233b", "sourceSnapshotId": "…", "freshness": "current | stale | unknown"},
    "framework": {"name": "GoogleTest", "version": "1.18.0"}, "compiler": "Apple clang 17.0.0 …",
    "command": ["…"], "filter": null, "repeat": 1, "exitCode": 1,
    "startedAt": "2026-12-17T02:18:57.577Z", "finishedAt": "2026-12-17T02:18:58.577Z",
    "rawEvidence": {"xmlPath": "evidence/…/basic_run.xml", "xmlSha256": "sha256:84a18f…6b0e", "stdoutSha256": "sha256:…", "sizeBytes": 3674},
    "results": [{"binarySha256": "sha256:4ce2dd…233b", "fullName": "AlertTest.RaisesAtThreshold", "outcome": "failed", "durationSeconds": 0.0, "failureCount": 1, "failureMessageDigests": ["sha256:…"]}],
    "summary": {"passed": 6, "failed": 1, "skipped": 1, "disabled": 1, "notrun": 0, "error": 0},
    "issues": []
  }]
}
```

> 上面是**字段提案示意**（省略号/占位不是可运行数据；`schemaVersion` 字符串不是已发布 schema；`verificationCases` 等嵌套键名最终以契约评审为准）。研究原型当前落盘的是独立中间格式：`tw.gtest-tests/0.1`（`repoKey/files/tests[]/issues[]`，只有源模板，**没有** `testCases` 注册实例对象）、`tw.gtest-run/0.1`（`integrity.accepted/run/results/summary/issues`）、`tw.gtest-report/0.1`（`requirements[].executionState/cases[]/unmappedTestCases/orphanVerificationLinks/metrics`）；**不是**已进入 canonical `trace-model`。原型字段 `caseIdAuthority: "platform-surrogate-not-approved"`、`mappingStatus: "candidate-unapproved-research-prototype"` 必须原样保留在演示产物，不能被当作已批准。

**状态枚举分层（避免混用）：**

| 层 | 枚举 | 原型状态 |
|---|---|---|
| 单实例执行 outcome | `passed / failed / skipped / disabled / notrun / error` | ✅ 已实现（`run_*.json`） |
| 运行证据接受度 | `accepted=true / accepted=false`（内部一致性；非真实性签名） | ✅ 部分实现；签名/新鲜度为 ⬜ |
| 运行绑定新鲜度（建议） | `current / stale / unknown` | ⬜ 未实现 |
| 单 LLR 本 run 执行状态 | `all_passed / failed / error / incomplete / notrun / no_tests` | ✅ 仅原型派生报告；语义 = 本 run 执行，不是验证 |
| 验证关系状态（建议） | `approved / candidate / rejected / conflict`（DOORS 与源码声明冲突不合并） | ⬜ 原型仅全局 candidate-unapproved 标记 |
| 结构覆盖（未来独立） | 由批准工具/准则定义，不套上述枚举 | ⬜ 未实现 |

### 5.2 视图与交互（建议；Web 尚未实现）

| 视图 | 内容（分域呈现） | 明确禁止 / 注意 |
|---|---|---|
| **Overview** | 两个独立卡片组：①“实现声明覆盖”沿用 v1 数字/分母/脚注；②“测试执行快照（如已接入）”：`tests` 收集状态、各 LLR 本 run `executionState` 分布、各 `testRuns` 接受/拒绝数、`unmapped`/orphan 计数，附 runId 与“仅执行结果，不等于验证充分”。缺 `tests` 键显示“未接入测试数据”，不显示 0 | 不把执行通过率并入总覆盖率；不把 `all_passed` 显示成绿色“已验证/符合”；`demo` 横幅贯穿测试视图 |
| **Trace Studio — 选中 LLR** | 并排/分页签：实现位置（现有 `@satisfies` 青蓝）；**验证测试**列出已批准/候选 `verificationCaseId`（稳定 TestCaseId）、标题、类别（正常/边界/鲁棒性，来自规格非推测）、规程/预期结果引用、来源评审证据、映射的源码模板与文件行、运行实例；每个实例显示所选 run 的 outcome/时长/失败摘要，可点开 run 卡（commit、二进制哈希、XML 哈希、命令、时间、环境、新鲜度） | 未批准 `@verifies` 仅显示为“候选声明（待评审）”；不把源码注释直接当 approved；不把 skipped/disabled 显示为通过；不显示“LLR 已满足” |
| **Test Matrix** | 行=在范围 LLR，列=稳定验证用例（或分组），可切“按测试/按 LLR”；每格最多两个独立徽标：关系（已批准/候选/冲突）与最近合格 run 的执行 outcome（通过/失败/跳过/禁用/未运行/过期/未知）；空白需区分“无关联测试”与“未收集”。点击下钻到规格、源码、run 证据哈希；支持只筛“无验证测试/仅跳过或禁用/失败/过期/孤立/未映射” | 不做一个绿色对勾列；不把未映射测试自动配给 LLR；不以列标题暗示“全部通过”；重命名后保留 caseId 历史不靠名字匹配 |
| **Graph（可选层）** | 开关默认关；打开时 LLR —(紫虚线已验证关系)→ TestCase —(细点线映射)→ 源码模板/实例 —(绿/红/灰结果徽标)→ run/证据节点；不与 `@satisfies` 青蓝边混线；可按批准关系分层过滤 | 不重排/改写 v1 实现图；节点多时聚合，不把测试通过画成“满足实现”；关系未批准不得画成实线 |
| **Gap Radar — 测试缺口** | 独立标签页（非 v1 `gaps`）：`NO_VERIFICATION_TEST`（无已批准验证关系）、`ONLY_CANDIDATE`（仅未评审声明）、`NO_TEST_CODE`/`TEMPLATE_UNRESOLVED`（有用例但无源码/实例映射）、`NOT_RUN`（有测试但本次 run 未观测）、`SKIPPED_OR_DISABLED`、`FAILED`、`INCOMPLETE`、`STALE_OR_UNBOUND_RUN`、`ORPHAN_TEST`（注册/已跑测试未映射 LLR）、`UNKNOWN_LLR`（验证声明指向快照外编号）、`CONFLICT`（DOORS 链接与源码声明不一致）、`COVERAGE_NOT_COLLECTED`（未接入结构覆盖，仅提示不等于缺口）。每项可下钻证据/责任人/建议动作 | “无已批准验证关系”≠“未验证”（可能有分析/评审替代）；不自动派生成测试去补；缺证据不自动判失败；不与“无实现声明”混为一张表 |
| **Evidence Export / 报告包** | 除 v1 快照/索引外附：`gtest-evidence/<runId>/manifest.json`、原始 `*.xml`（只读留档）、stdout/stderr（按密级）、`normalized-run.json`、`test-mapping`、工具/适配器版本与规则集、所有 SHA-256；列出 `accepted/rejected` 与原因、未收集范围、demo 标志；导出清单带 schema 版本与生成时间 | 不导出脱敏前的失败消息到无权限方；不导出后把被拒 run 当证据；不省略“原型/合成/未批准”标记 |

建议默认措辞：`all_passed` → **“本次运行：全部已注册相关测试通过”**；`no_tests` → **“未发现已关联测试（不等于未验证）”**；`skipped/disabled` → **“本次未取得通过结果”**；运行被拒 → **“该运行证据不被接受”** 并给问题码；绝不把上述任一状态写成“已验证/满足需求”。

---

## 6. DOORS 侧管理方案与边界

- **存在测试规格模块（优先）：** 以只读 DXL（沿用 [01-doors-integration](./01-doors-integration.md) 的离线快照/哈希/基线方式）单独导出 `doorsTestSnapshot`：测试用例/规程/预期结果的对象身份（moduleKey、绝对号、DOORS identifier）→ 稳定 `verificationCaseId`（稳定 TestCaseId）；测试用例的标题/步骤/预期/类型/适用配置；测试用例到 LLR 的 links（经评审的才算批准验证关系）；版本/基线/导出时间；与 `doorsSnapshot`（LLR）分开版本、分开角色（架构 §9.4）。导出脚本/字段映射须在真实 8.3/9.2 环境验收；本专项**没有**在真实 DOORS 运行任何测试模块导出。
- **没有测试模块或字段不统一：** 用 §3 的受控映射清单起步：`records[]` 每行 `verificationCaseId,title,llrId,relationType=verifies,kind,expectedResultRef,procedureRef,owner,reviewStatus,reviewRef,validFromCommit`；存受控仓库/测试管理库，评审记录留痕；`verificationCaseId` 发放规则批准确认，原型 `twtc_` surrogate 只在 demo 使用。清单可增量替换，不自动改写 DOORS。DXL 导出与清单差异分别保留来源、列冲突，不静默合并。
- **不自动回写 DOORS：** TraceWeave 全部导出/报告只读；不创建/修改 DOORS 测试对象、link、审批状态、基线；不在 DOORS 中自动关闭评审项。若未来人工决定把评审通过的关系回填 DOORS，须由独立批准的 DOORS 写入流程与权限控制完成，不属平台功能。
- **从无到有的测试设计治理：** 先按 LLR 组织正常/边界/鲁棒性验证需求清单（由验证负责人/独立评审制定）；TraceWeave 只展示“哪些 LLR 没有已批准测试意图、哪些只有候选、哪些有测试但未跑/失败/过期”，并可导出给负责人补全；不得自动生成预期结果并自评为已批准。
- **结构覆盖数据（未来独立域）：** GTest 不产出覆盖率。若组织用 gcov/lcov、LLVM source-based coverage 或经批准的商业工具，未来单独导入 `coverageRuns`：工具/版本/选项、插桩或优化构建与在线构建关系、源码/目标范围、statement/branch/decision/MC/DC 等口径（Level C 通常语句覆盖，以计划为准）、排除项/不可达分析、原始报告哈希、执行它的 run 关联与审批。**未实测**任何覆盖工具；不得由 GTest 通过/测试数量推算覆盖率，也不得将 gcov 等开源工具默认视为已资格。

---

## 7. 路线图、质量门禁与验收场景

### 7.1 分阶段（务实、按证据升级）

| 阶段 | 任务 | 交付/退出标准 |
|---|---|---|
| **0–2 天：合成演示闭环（大部分资产已在 `research/gtest/`）** | 冻结 GTest 1.18.0 + Apple clang 17 本地夹具构建；用原型 CLI 生成 `tests/run/report`（已可复跑 28 单测）；把 `demo_output/*.json` 作为离线演示数据接入合成 ADM 演示的独立“测试执行快照”面板/导出；在页面标注 `demo:true`、合成需求、未批准 mapping | 可现场展示：LLR 003/004/005/006/007/008 的状态差异；failed/skip/disabled/notrun/filter/repeat 反例；证据哈希链；明确“原型未进 Engine/Web”直到真正接线完成。**当前未完成 Engine/Web 接线与 UI** |
| **2–6 周：受控试点** | 选一个真实模块及少量 LLR；争取导出真实 DOORS 测试规格（或批准受控映射清单）；确定 `verificationCaseId` 发放与评审流程；CI wrapper 为 nightly/PR 生成 manifest+原始 XML/stdout/注册清单；扩展导入器（签名/新鲜度/重试/去重）；离线包增加 `tests`/`testCases`/`testRuns` 与 Test Matrix/Gap 视图；验证工程师以清单试评审 | 所有 §7.2 验收场景有正反证据并通过；每个数字可下钻到原始文件/哈希；与现有测试记录核对无未解释差异；QA/局方对用途与工具定位给出书面意见；决定是否继续 |
| **生产化（试点后）** | 与 Engine canonical schema/契约评审合并、版本化；CI 身份与签名接入、对象存储/WORM/保留期；新鲜度/重试/历史差异自动计算；DOORS 测试快照定时只读；可选 `coverageRuns`；权限/审计/导出脱敏；跨项目模板与性能；工具资格/质量记录按计划 | 生产发布标准由组织质量体系定义；本报告不预判达标。未实现前不得宣称具备 |

### 7.2 质量门禁（建议）与验收场景（含原型现状）

**门禁建议：** (G1) 映射来源必须带评审记录；无评审的 `@verifies` 只进候选，不计“已批准验证关系”。(G2) 任何被拒/过期/未绑定 run 不计绿色；错误级问题阻断该 run 发布“执行结果通过”。(G3) “本次全绿”必须同时满足 run accepted + 与当前 commit/二进制绑定 + 期望实例全在本次 XML 中 + 无 failed/skipped/disabled/notrun/error + 非重试不确定态；否则只显示部分/未运行/过期。(G4) 导入器/报告/前端不得修改 v1 `covered/gaps`；缺测试数据键不降级为 0。(G5) 原始 XML/stdout/清单只读留档并列出哈希；失败原文不进入规范摘要/无权限导出。

| 验收场景（合成/构造） | 期望行为 | 原型现状 |
|---|---|---|
| 多对多：一测试验证多 LLR；一 LLR 多测试/多类型 | 所有边分别保留；LLR-005 混合 fail/pass→`failed`；LLR-006 仅 skipped+disabled→`incomplete`；007 独立 `all_passed` | ✅ 单测+真实 basic 报告 |
| 未标注测试（已注册/通过但无 `@verifies`） | 列为 `unmappedTestCases`/问题；不猜、不计入任何 LLR | ✅ `UnannotatedTest.*` |
| 未知 LLR 的 `@verifies` | 作为 orphan 验证声明 + error、报告不接受；不进入 requirements；不混 orphan 为覆盖 | ✅ 单测（`SSY-LLR-999`） |
| 畸形/多 ID/空 ID/重复标注 | 畸形 error 不形成关系；重复保留原文只折叠一条关系并警告；普通 `//` 注释不算 | ✅ 单测扫描 |
| `TEST_P` 参数化（两实例一模板） | 两个登记实例都归到同一模板/LLR；运行全名与源码名不同仍精确映射 | ✅ 夹具 `Bound0/Bound50000`；仅标准命名；自定义/`TYPED_TEST` 未做 |
| 失败断言 / 运行时跳过 / 静态禁用 | failed 由 `<failure>` 判；skip→skipped；默认 disabled 不通过；`--gtest_also_run_disabled_tests` 后禁用实例通过且逐用例状态覆盖根 disabled 声明 | ✅ 真实四运行+单测 |
| 过滤少跑 / `--gtest_repeat` | filtered-run 未出现的期望实例→notrun，不因 rc=0 假全绿；repeat 的 XML 仅 1 条不伪造两轮；report 仍按 9 注册期望集合 | ✅ filtered/repeat 真实+单测；重试历史治理未实现 |
| XML 缺字段/旧版/未知 result/重复 fullName/根计数不符 | 缺 `status`→error；旧版缺 `result` 可接受但带兼容标记；未知 result→error；重复毒化；计数错报 error | ✅ 单测 |
| 哈希/退出码矛盾/DTD/截断/非法 XML/坏 manifest | 拒绝、`accepted=false`、不产出需求状态、保留问题码 | ✅ 单测 |
| `binarySha` 不匹配真实产物 / commit 漂移 / run 过期 | 标 stale/mismatch，不得算当前通过 | ⬜ **未实现**，仅建议/后续验收 |
| 同测试多次重试：先失败后通过 | 两次 run 都保留；不得取最后通过覆盖；按批准策略显示 | ⬜ 未实现（原型只有单 run；AC 需生产补） |
| 过滤/清单 filter 矛盾 | 不接受并显示原因 | ✅ 本次修复+单测 |
| 映射冲突（DOORS 链接 vs 源码 `@verifies`） | 两来源分别保留、标 conflict 交人工，不覆盖 | ⬜ 未实现（预留设计） |
| DOORS/代号缺失 vs 通过但无证据 | 缺键未知≠0；无验证关系≠未验证；原型 `no_tests` 仅本 run 无关联 | ✅ 报告口径有；生产 schema/UI 未做 |
| 原始失败消息泄漏 | 规范结果只含摘要；原始受限；导出脱敏 | ✅ 规范省略原文+哈希；⬜ 权限/脱敏管理未做 |

---

## 8. 风险、反模式与缓解

| 反模式 / 风险 | 为什么危险 | 控制 |
|---|---|---|
| 把 GTest 通过数/通过率画成“验证覆盖率”或总分 | 混淆声明存在、执行结果、覆盖充分；掩盖无测试/未运行 | §2.4 分离指标；UI 禁用合并分数；固定脚注 |
| 只读 `result="completed"` 或只看退出码 0 | 失败用例在 XML 中仍 `result=completed`；filter/repeat/全 skip 也能 rc=0；崩溃/截断另说 | 检查 `<failure>/<skipped>` 子节点+根计数+退出码矛盾；拒绝规则；见 §4 |
| 过滤少跑当全通过 / 未出现在 XML 当通过 | run 只覆盖子集；注册清单 9 实例、filtered XML 只有 2 条 | 用精确二进制 registry 做期望集合，缺席=notrun；展示 `expectedCount` |
| 把 `DISABLED_`、`GTEST_SKIP`、`notrun` 归为 passed 或“无需关注” | 未获得通过证据；静态禁用可能掩盖失修用例 | 独立枚举；Gap Radar；证明必须有过、skip 不计执行通过 |
| 重试/重跑只保留最后一次通过 | 掩盖不稳定与已失败记录；破坏证据历史 | 同 runId 不可变；attempt/run 分开保存；策略选主，禁止覆盖 |
| 陈旧二进制/旧提交结果补新源码；提交后手工改 XML | 结果与当前代码不绑定，哈希只证明字节相同不自证来源 | CI wrapper 绑定 commit/binary/硬件/配置；新鲜度/stale；只读存储与签名/审计；原型演示不声称真实认证 |
| 用测试名或函数名当需求号/永久 ID；重命名自动改号 | 名称随参数化/重构变，多对多被压成一对一；误关联 | 稳定 `verificationCaseId` 发放；registry/映射表；歧义即拒；运行联接用 `(binarySha256, fullName)` |
| 让 Doxygen 原生 `<verifies>` 被说成“GTest 原生追溯”或“直接得到运行实例” | 探针只是伪函数解码；无 TEST_P 实例；未知引用仍 rc0 | 报告写明 source-site 线索+独立扫描+registry；配置批准需求目录与告警门禁 |
| 未经评审的 `@verifies`/生成的测试自动成为“已批准验证关系” | 自证、复制实现误解、绕过独立评审与配置管理；可能构成需资格的工具用途 | 候选/批准分离；人工评审+审阅证据；生成器/模型/种子受控；预期来自需求 |
| 原始 `<failure>`/路径/数据直接进公开前端/导出 | 泄漏敏感信息或知识产权；哈希不是脱敏 | 规范结果只存 digest；原文受控留档；导出权限与脱敏；最小化保留 |
| 把“无测试关系”直接叫“未验证”，或把 `no_tests` 当唯一缺口 | 验证可由分析/评审等其它方式；缺测试数据≠没测试 | Gap Radar 用“无已批准验证测试关系”；缺键=unknown；人工判读 |
| 覆盖率/GTest/CI 工具默认可信；采用未验证的构建/并发/分片 | 工具资格与配置影响证据效力；分片重复/遗漏未验证 | PSAC/工具计划评估；先试点验收；分片/环境字段受控；不宣称未实测能力 |

---

## 9. 原型现状、核验、缺陷修订与交接

### 9.1 可复用文件清单（`research/gtest/`）

| 路径 | 用途 / 状态 |
|---|---|
| [`prototype/tw_gtest.py`](../../research/gtest/prototype/tw_gtest.py) | 纯标准库研究原型（修复后约 900 行），`scan`/`import-xml`/`report`；自述“不是生产代码/认证工具”，文档指向 README（本次补写 [`README.md`](../../research/gtest/README.md)） |
| [`tests/test_tw_gtest.py`](../../research/gtest/tests/test_tw_gtest.py) | 原 26 用例 + 新增 2 回归用例 = **28**；`python3 -m unittest discover -s tests -p 'test_*.py' -v` 全部 OK（日志 `verification/unittest_after_fix.log`） |
| [`fixtures/gtest_real/sample_tests.cpp`](../../research/gtest/fixtures/gtest_real/sample_tests.cpp) | 合成 GTest 夹具（80 行）：TEST/TEST_F/TEST_P、失败、skip、DISABLED_、未标注测试；非航电真实代码 |
| [`fixtures/doxygen_probe/Doxyfile`](../../research/gtest/fixtures/doxygen_probe/Doxyfile) | Doxygen 1.18 探针配置 |
| `fixtures/manifests/*.manifest.json`，`fixtures/synthetic/requirements.json` | 4 个运行清单（research scaffolding）与 6 条合成 LLR |
| `real_output/*.{xml,stdout.txt}`，`registered_tests.txt`，`toolchain.txt` | 4+ 种**真实本地 GTest 运行**原始产物、注册清单（9 实例）、工具链（Apple clang 17.0.0 / GoogleTest v1.18.0） |
| `real_output/doxygen_1.18_probe/` | Doxygen 1.18 probe 归档 XML、warning 9 行、元数据 |
| `demo_output/tests.json`、`run_*.json`、`report_*.json` | 原型生成的派生演示输出；`tests.json` 8 模板/7 带标注/1 未映射，`issues=[]` |
| `verification/repro/` | 本次重新运行二进制生成的 4 种 XML/stdout 与注册清单（时间戳为新值；归一化后与 `real_output/` 一致） |
| `verification/regenerated/`、`verification/unittest_after_fix.log` | 修复后 CLI 重新生成输出、单测日志 |
| `.build/sample_tests`，`.build/gtest`，`.sources/googletest-1.18.0*` | 本地二进制（hash 与 manifest `binarySha256` 一致）、CMake 构建目录、官方 1.18.0 发行包副本 |

### 9.2 已实现能力（精确到边界）

- **`scan`：** 手写状态机屏蔽 `//`、`/* */`、普通引号字符串/字符字面量后找紧邻文档注释的单行 `TEST/TEST_F/TEST_P`；`///`/`//!` 连续行合并；支持 `\verifies` 与 `@verifies` 同义；一条一个 ID（可括号描述）；产出稳定 `twtc_` UID、`caseIdAuthority`、`kind: "unspecified"`、`mappingStatus: candidate-unapproved`、`verifies[]`/`requirementIds`、`sourceHash`；输出 `issues`（未附着、畸形、重复、未知 LLR 在报告阶段）。不支持：多行宏、`TYPED_TEST*`、raw string、预处理条件求值、C++ 语义/重载；不调用编译器 AST。
- **`import-xml`：** 读取 XML+manifest → 规范化 run（`integrity.accepted`、`run` 元数据、`results[]`、`summary`、`issues[]`）；大小 32 MiB、UTF-8、拒绝 DTD/ENTITY、根校验、缺名/未知状态/重复名/计数等；失败消息不复制只存 SHA-256；manifest 必填格式校验与本次新增的 argv filter 一致性；`accepted=false` 时 `results=[]/summary=null`。
- **`report`：** 输入 `tests.json` + `run.json` + `requirements.json`（ID 列表/对象）+ 精确二进制 `registered_tests.txt` 文本；输出每 LLR `executionState/expectedCount/cases[]`、`unmappedTestCases`、`orphanVerificationLinks`、`metrics`、`issues`。`accepted` 仅在无 error issue 时为真；不生成任何“verified/满足”字段（测试断言检查了“verified”不出现）。
- **未做的（再次强调）：** 未抽取真实 token、未写 Engine/Web/Studio、未调用 GTest、不解析 Doxygen XML、不处理 GTest JSON/JUnit、不签名/新鲜度/重试/覆盖率/DOORS。`fixtures/manifests` commit 全零、时间人工推导，原型只验证清单内部一致性，**`accepted=true` 绝不应被引用为真实 CI 认证**。

### 9.3 原型修订记录与补测（研究原型范围内）

1. **真实缺陷：`filter` 摘要与命令不一致仍被接受。** 原 `fixtures/manifests/repeat_run.manifest.json` 写 `"filter": null`，但 command 含 `--gtest_filter=AltitudeTest.StepWithinRange`；`import_run` 原样接受并把 `run.filter:null` 写进 `demo_output/run_repeat_run.json`，与命令事实矛盾。修复：在 `_validate_manifest` 增加 `--gtest_filter=<v>`/两段式解析并与 `manifest.filter` 对账；不一致报 `TW-RUN-FILTER-MISMATCH`，command 自身冲突/缺值报 `TW-RUN-FILTER-COMMAND-CONFLICT`；修正该 manifest 的 `filter` 为 `AltitudeTest.StepWithinRange` 并用 CLI 重新生成全部 demo 输出。**经 diff：仅 `run_repeat_run.json` 的 `run.filter` 由 null 变正确字符串；其余 demo 输出与旧版一致。** 新增单测覆盖：manifest null vs command 有 filter 拒收、无 filter 却声称有拒收、两段式一致接受、缺值拒绝；report 仍 `accepted=true`（其余行为不变）。
2. **真实缺陷：`scan` 有 error 级 issue 仍退出 0。** CLI 原先永远返回 0，自动化门禁若只看退出码会漏掉畸形标注。修复：scan 输出仍写出完整 JSON，但只要存在 `severity=="error"` 即返回 1（仅 warning 返回 0）；新增 `CliGateTests` 用畸形 `@verifies` 覆盖 rc=1、真实夹具 rc=0。使测试数 26→28。

### 9.4 实测结果摘要（可复算）

- 单元测试：`python3 -m unittest discover -s tests -p 'test_*.py'` → `Ran 28 tests … OK`（Python 3.14.6；原 26 在修复前也全过）。本机没有 `pytest`，使用标准库 unittest。
- CLI 复跑：`scan`→8 模板，7 个 `verifies` 非空，`issues=[]`；`import-xml` 四次 accepted=true；`report` 四次 accepted=true，`report_basic_run.json` 指标 `requirements=6, templates=8, registeredInstances=9, unmappedRegisteredInstances=1`，状态 `{all_passed:3, failed:1, incomplete:1, no_tests:1}`（合成演示数据，非项目指标）。
- 真实 GTest 重跑（新目录 `verification/repro/`）：basic rc=1，filtered rc=0，repeat rc=0，disabled_enabled rc=1；`--gtest_list_tests` 9 条与归档一致；对 XML 仅归一化 `timestamp`/`time`、stdout 仅归一化 `(N ms …)` 后，四组与 `real_output/` **逐字一致**。`.build/sample_tests` SHA-256 `4ce2dd…233b` 与四份 manifest 的 `binarySha256` 一致。
- 真实关键数字：basic XML 9 条目 = passed 6 + failed 1 + skipped 1 + disabled 1；根 `failures=1/disabled=1/errors=0/tests=9`，与 stdout 相符（console “Running 8 tests” 不含禁用）。disabled_enabled XML 9 条目 = passed 7 + failed 1 + skipped 1 + disabled 0，根仍 `disabled=1`。filtered XML 仅 2 条 passed、根 tests=2。repeat XML 仅 1 条 passed、根 tests=1，stdout 两轮。归档哈希：sample_tests.cpp `7339ce…72b`；basic.xml `84a18f…b0e`；disabled_enabled.xml `2ffaef…3728`；filtered.xml `5589…19c8`；repeat.xml `90bc…21ea`；完整值见 `shasum`/manifest 与报告原始 JSON。
- Doxygen 探针：归档 XML 与 `.build/doxygen-probe/xml` 逐文件一致（`namespaceadm__fixture.xml` `21aece…5287`，`sample__tests_8cpp.xml` `1c2bbb…d8f0`），warnings 9 行、stderr 0 字节、rc=0；7 个带标注宏位点/9 条 `<verifies><requirement>`，第 8 个无标注无 verifies。**本次未重跑 Doxygen**（归档指向的可执行文件不在工作区），只做归档解析/哈希核对。

### 9.5 给架构 / 引擎 / 前端的交接建议（简洁）

- **给 `solution-architect` 与主方案：** 已在 2026-12-17 中途发送实测要点；请把 03 §9 中“具体以 gtest-trace 实测为准”的地方按本报告落定：Doxygen 1.18 原生确实解析 GTest 宏位点的 `@verifies`（伪函数，非 GTest 特性、不出实例、缺需求目录 9 警告 rc0）；GTest XML `failed` 仍 `result=completed`、skip/disabled 语义、filtered/repeat 数字。整体沿用 §9 的三域隔离与可选 `tests/testRuns/coverageRuns`；请明确“原型仅独立 CLI `tw.gtest-*`，canonical `tests/testRuns` 与 UI **尚未实现**”，避免总方案把演示原型写成已集成产品能力。若需要，在总方案引用本报告字段提案与风险表即可。
- **给 Engine：** v1 输出完全不动；在 schema 评审通过后按 03 §9.2 加可选 `tests`/`testCases`/`testRuns` 与独立校验/渲染索引，联接用 `(binarySha256, fullName)`，保留 `collection.status` 缺省语义；把本原型当**规则参考实现**（不是直接生产依赖）：移植/重写状态机、XML 严格校验、registry 对账、`TR-RUN-FILTER-*` 等规则时用现有 28 单测做回归基线，并补新鲜度/签名/重试/TYPED_TEST；不要在 Engine 运行时调用 GTest 二进制或执行源码。
- **给 Web/Studio：** 先做独立 Test Matrix/Overview 分栏卡/LLR 验证页签/Gap 测试缺口/证据包，不做合并总分；按 §5.2 的措辞和禁止项；原型 `demo_output/*.json` 可直接作为静态 mock 数据（保留 `demo`/candidate 标记）。实现前等待 canonical 字段与真实接入评审。

---

## 10. 资料来源与访问日期

以下外部资料均由本研究于 **2026-12-17** 访问并归档于 `research/gtest/.sources/`（本地副本 SHA 以文件为准）；本报告只引用公开信息，不把其当作项目符合性结论。

1. GoogleTest v1.18.0 官方发行包/文档：<https://github.com/google/googletest/releases/tag/v1.18.0>（归档 `googletest-1.18.0.tar.gz` 与 `gtest-release.json`）；`docs/advanced.md` 的 Skipping test execution、Temporarily Disabling Tests、Repeating the Tests、Running a Subset of the Tests、Generating an XML Report / JSON Report；源码 `googletest/src/gtest.cc` `XmlUnitTestResultPrinter::OutputXmlTestInfo`（约 L4311–4352）、`CMakeLists.txt` `GOOGLETEST_VERSION 1.18.0`。官方文档链接：<https://github.com/google/googletest/blob/v1.18.0/docs/advanced.md#generating-an-xml-report>。
2. Doxygen 官方手册：Special Commands `\requirement` / `\satisfies` / `\verifies`：<https://www.doxygen.nl/manual/commands.html#cmdrequirement>；Configuration `GENERATE_REQUIREMENTS` / `REQ_TRACEABILITY_INFO`：<https://www.doxygen.nl/manual/config.html>；本团队实测见 [02-doxygen-integration](./02-doxygen-integration.md) 与本研究 probe 归档（归档元数据 Doxygen 1.18.0 commit `8e7609…d29482`）。
3. FAA AC 20-115D（2017-07-21）《Airborne Software Development Assurance Using EUROCAE ED-12C and RTCA DO-178C》：<https://www.faa.gov/documentLibrary/media/Advisory_Circular/AC_20-115D.pdf>（归档 `faa_ac_20_115d.pdf` / `.txt`）：为可接受方法而非唯一方法、引用 DO-178C/ED-12C 与 DO-330/ED-215。
4. RTCA 官方公开页面（归档 `rtca_do178c.html`）：<https://www.rtca.org/>（DO-178C 产品页）；RTCA DO-330 / EUROCAE ED-215 工具资格过程公开介绍，详见 [04-assurance](./04-assurance.md) 的来源列表。标准正文受版权保护；本报告不复述目标编号条文，具体以正式标准及项目批准文件为准。
5. Rapita Systems, *DO-178C Verification* 公开文章（归档 `rapita_do178c_verification.pdf`/`.txt`）：关于独立性、正常/边界/鲁棒性验证与结构覆盖的公开实践说明，仅作背景参考，非监管文件。
6. 团队内部证据（均 2026-12-17）：[01-doors-integration](./01-doors-integration.md)、[02-doxygen-integration](./02-doxygen-integration.md)、[03-architecture](./03-architecture.md) §9、[04-assurance](./04-assurance.md) 及 `research/gtest/` 原始输出与 `research/gtest/verification/` 复现记录。内部来源为实测观察/研究材料，非外部权威证明。

---

*研究边界复述：本文所有“已实测”均指上文列出的本地合成夹具与归档证据；未完成项已在 §0.1、§9.2–9.5 明确标注，不应当作生产功能、工具资格或合规结论引用。*
