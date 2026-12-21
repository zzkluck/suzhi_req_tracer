# SSY TraceWeave（溯织）技术架构方案（终态同步稿）

> 文档状态：架构稿 v0.5（R4 终态 + R4 后 rc1 历史/rc2 当前首选增量同步；主评审入口见 [`00-technical-proposal.md`](00-technical-proposal.md)）。  
> 范围：LLR ↔ 源代码的**声明式追溯证据**索引（v1 核心）；第 9 节给出后续**验证/测试追溯扩展域**（与实现关系分开的边与指标），不改变 v1 口径。航电软件 DO-178C Level C 语境。  
> 事实边界：本文是架构设计与交付事实摘要，不是验收报告。**真实 IBM Rational DOORS 8.3/9.2 尚未连接验证**；`doors/export_llr_csv.dxl` 是未经真实 DOORS 编译/加载/运行的参考模板，DOORS 侧本地通过只覆盖合成 CSV 的校验与静态检查；演示只使用明确标注的合成航电数据。引擎最终 R4 冻结终态为 **299 tests OK**（117 v1 + 23 红队回归 + 159 GTest 域），独立红队最终报告（SHA `30c5fb12c…f634d`）对 R4 核心验收范围通过、RT-01..08 Closed 无开放发现（不等于适航无缺陷/认证；详见 [`../verification/evidence-redteam-report.md`](../verification/evidence-redteam-report.md)）；真实 DOORS、Windows/Linux、目标平台与局方工具资格仍未验证。文中 IBM 官方在线文档主要来自 9.6/9.7 系，不代替 8.3/9.2 现场验证。  
> 一句话定位：**让 DOORS 管需求，让代码仓库管代码，让 TraceWeave 只做可复核的追溯证据编译与阅读。**

---

## 1. 执行摘要

### 1.1 推荐结论

采用 **“两侧各自权威 + 离线证据编译器 + 共享只读产物 + 多前端（Web 主、VS Code 薄壳可选）”**：

1. **需求侧权威在 DOORS。** 由经批准的只读 DXL 导出器在受控工作站上导出指定模块/基线的 LLR 清单，形成带哈希和来源信息的不可变 `doorsSnapshot`。TraceWeave 不写 DOORS、不替 DOORS 发号、不做“需求主数据”。
2. **代码侧权威在代码仓库与其 CI。** 对确定的提交（理想情况下是 CI 从提交检出的干净树）运行钉住版本的 Doxygen，产出符号、位置与文档绑定关系；按 Doxygen 版本采取**跨版本双策略**：可升级/新项目评估 1.18.0 原生 `@requirement`+`@satisfies`，旧内网 1.8/1.9 用 `ALIASES`+外部适配解析。同时保留原文标注扫描结果作为标注 token 的逐字证据。二者形成不可变 `codeSnapshot`；原生能力仍只是代码侧需求 ID 引用骨架，不是 DOORS 连接器。
3. **TraceWeave Engine 是离线编译器，不是第三套需求库。** 它用 Python 标准库读取两侧快照，归一、精确匹配、归类、算差异，输出版本化的 canonical trace model 及确定性 Web 索引。它没有网络依赖，也没有“自动猜匹配”。
4. **产物一次编译、多处只读消费。** 内容寻址的不可变产物包放在现有文件共享/制品库；Web 是纯静态前端；审计导出是同一产物的派生物；可选的 VS Code 薄壳只读同一份产物，不单独连接 DOORS，也不拥有第二套规则。
5. **冲突是证据，不是噪音。** 重复 LLR 编号、孤立引用、解析分歧、脏工作区、过时/未配对快照都显式进入问题清单，不隐藏、不模糊匹配、不自动改名。

### 1.2 五条不可妥协的边界

| 编号 | 边界 | 含义 |
|---|---|---|
| B1 | **`@satisfies` 是人工声明/线索** | 它最多证明“某提交的某个文档注释位置写了这个 LLR 引用”。它不证明实现满足需求，不证明测试充分，不证明验证完成，也不构成局方符合性结论。UI 用“已声明代码位置/未声明”等措辞，不用“已验证/合规”。 |
| B2 | **TraceWeave 不写权威源** | 不写 DOORS 对象/属性/链接，不提交代码，不修改 Doxygen 或 CI 结果；输出全部是只读索引与派生报告。 |
| B3 | **不做实时桥** | 不把 DXL/COM 会话变成在线业务依赖；DXL 只负责受控导出，失败不阻塞开发。 |
| B4 | **演示即演示，真实即真实** | 合成演示包必须由显式演示构建产生并带 `demo: true`；真实模型不得自动标演示。真实 DOORS 接入前不得用合成数字宣称现场效果。 |
| B5 | **资质判定不内置于产品结论** | 工具是否需按 DO-178C/DO-330 进行资格确认，取决于预期用途、是否替代人工验证活动及局方/质量体系判定。TraceWeave 厂商和团队不自行下结论。 |

### 1.3 原型契约快照（与主智能体决定对齐）

为尽快让各路线在同一数据上工作，canonical trace model 顶层采用统一契约：

`requirements`、`codeLocations`、`gaps`、`orphans`、`issues`、`stats`、`sources`、`tool`、`generatedAt`，另可选 `codeContents`、`demo`。本文第 5 节按此展开。

固定合成 ADM 演示工程为「**ADM 大气数据监控器（合成演示）**」，基线 `ADM-SYNTHETIC-1.0`，模块 `SSY_LowLevelRequirements@C.3`（合成演示字段，不是真实 DOORS 导出）。演示数据基线：**12 条 LLR、covered 10、gaps 2、validLocations 14、orphanReferences 1、totalAnnotations 15、coveragePct 83.3**。其中缺口为 `SSY-LLR-008`（看门狗服务窗口与喂狗要求）、`SSY-LLR-009`（配置表 CRC-16/CCITT 校验）；孤立引用为 `adm_fault_count_clear` 上故意写错的 `SSY-LLR-099`。这些数字是可回归的演示事实（10/12 = 83.333…%，显示一位小数 83.3），不是真实项目指标；权威期望文件为原型工程内的 `examples/air-data-monitor/expected-trace.json`，如与本文有出入以该文件及实际测试记录为准。

---

## 2. 目标、范围、利益方与约束

### 2.1 目标

| 目标 | 可检验的表述 |
|---|---|
| G1 双向可查 | 给定任一在范围 LLR，能列出其快照内全部有效 `@satisfies` 引用的代码位置；给定任一有效代码位置，能回到它声明的 LLR。 |
| G2 缺口可见 | 能列出在范围但没有任何有效代码声明的 LLR；能列出指向未知/歧义/范围外 LLR 的孤立引用及原因。 |
| G3 证据可核 | 界面上任一数字都能下钻到原始对象/代码位置、快照 ID、输入哈希、生成器版本与规则版本；同一输入重跑得到相同核心产物。 |
| G4 气隙可用 | 内网隔离环境完成导出、编译、浏览、审计导出全过程，无需外部服务、CDN、遥测或联网授权。 |
| G5 经得起审阅 | 现代美观但克制；状态不只靠颜色；支持键盘、打印/审计导出；明确显示快照、提交、基线/工作态与“非合规结论”声明。 |
| G6 快速见效 | 0–2 天用合成 ADM 数据跑通端到端；2–6 周在真实项目做最小试点并据实修正假设。 |

### 2.2 范围

**首版（v1）范围内**

- LLR 清单：在范围 formal module 中、经范围规则选中的需求管理对象（由配置声明哪些模块、哪些过滤条件/属性为 LLR）。导出关键业务字段：LLR 编号、标题、必要正文、对象定位信息、基线/模块版本元数据。
- 代码声明：C/C++（Doxygen 可解析的语言特性范围内）源码文档注释中的 `@satisfies` 标注；有效位置、孤立引用、缺口、数据质量问题。
- 产物：canonical trace model、静态 Web 索引、审计导出（自包含 HTML/CSV/JSON 与清单）、可选 VS Code 只读适配。
- 两条查询主线：**需求 → 代码位置**；**代码位置 → 需求**。
- 快照间差异：两个已发布包之间的需求集合、声明关系、缺口/孤立项变化（只报告、不自动处置）。

**v1 范围外（边界/扩展，不偷偷算进覆盖率分母）**

- HLR ↔ LLR 分解完整性、HLR 到 LLR 的追溯：将来以 DOORS 内部链接导出为独立声明关系，权威在 DOORS；不在本版。
- 测试用例、测试结果、验证活动、覆盖率（结构/需求/MC/DC 等）、评审记录、问题单关闭状态：v1 不读取、不推导、不宣称。后续验证/测试追溯扩展见第 9 节：必须是独立域的权威快照、独立验证关系与独立指标，不能由 `@satisfies` 推定，也不把测试数据计入 v1 的 12/10/2 声明口径。
- DOORS 内部链接（traceability links）的完整性或“links 是否闭合”：v1 不解析；基线集文档说明链接是基线集关闭时记录的数据，可作为未来扩展的权威来源。
- 代码正确性、需求质量、配置管理合规性、局方符合性判定：均不在产品结论范围。

### 2.3 利益方与各自关心点

| 角色 | 主要诉求 | 架构回应 |
|---|---|---|
| 需求工程师/系统工程师 | 当前基线里哪些 LLR 还没人在代码里声明？编号是否被写错？ | 缺口/孤立清单、按模块与基线查看、与 DOORS 对象精确定位；不替代 DOORS 编辑。 |
| 软件工程师 | 在自己的文件/函数旁看到关联 LLR，少翻 DOORS。 | Web 代码位置视图（演示含 `codeContents` 可点击 token）；可选 VS Code 只读提示；产物由 CI 生成，不在本地直连 DOORS。 |
| QA/SQA/审计/局方审阅者 | 数字从哪来？能重现吗？声明是否被误当成验证？ | 每个视图显示 bundle/快照/提交/哈希/生成器；审计导出；固定口径；禁止过度声称；只读与留痕。 |
| 工具管理员/DOORS 管理员 | DXL 是否符合现场策略、权限是否最小、是否碰生产库。 | 只读导出、独立低权限账户或管理员批准的运行方式、无写入、无在线服务依赖、失败隔离。 |
| CI/构建负责人 | 引入成本低、可重复、不拖慢主流水线。 | 独立离线工具链；钉住 Doxygen 与配置；引擎仅调用标准库；全量重算优先，不引入外部服务。 |
| 工程/局方决策者 | 是否值得试点、30 天能否看到可信东西、风险是什么。 | 0–2 天合成演示、2–6 周真实试点与退出标准；开放问题清单；资质判定另行处理。 |

### 2.4 约束与软化假设

- **口述转写歧义**：DOORS 不是 DOS；DXL 不是 DSL；DO-178C Level C 不是“CC 级”。官方产品名是 IBM Rational DOORS 经典客户端（用户现场声称 8.3/9.2）；具体版本、补丁、服务端/客户端拓扑待现场核实。
- **隔离环境**：无公网、无外部 SaaS、无 CDN、可能无包仓库；浏览器与 Python 版本由现场资产台账决定。不可假设能在线安装依赖。
- **存量平台**：DOORS 客户端为 Windows 桌面程序；DXL 只能在组织批准的客户端/自动化方式内运行。CI 可能为混合环境，未必能直接运行 DOORS 客户端。
- **已有注释**：源码“已按 Doxygen 风格注释”，并写 `@satisfies`。真实注释语法（是否 `{}` 参数、一个标签多编号、大小写、是否 Doxygen 自定义别名）未核实，不能把演示语法当现场事实。
- **无供应商可依赖**：外部工具可得性差，因此运行时依赖越少越好；但“零依赖”仅指 Engine 运行时，Doxygen 与 DOORS 客户端仍是必需的既有/受控工具。
- **数据敏感**：需求正文、源码、模块路径可能属受控技术资料；产物库的访问控制、留存、传递介质纳入组织既有制度。

---

## 3. 方案比较：为什么不是实时桥，也不是单一事实源

### 3.1 候选方案

| 维度 | A. DXL 实时/半实时桥（COM/客户端会话常驻，点开即查） | B. 定期/事件触发的不可变快照 ETL（推荐） | C. `@satisfies` / Doxygen 标签直接作为唯一事实源 |
|---|---|---|---|
| 事实来源 | DOORS 当前工作视图 + 代码现场/索引 | DOORS 指定快照 + 指定提交的 CI 产物；引擎派生 | 仅代码注释；DOORS 实体不存在或不独立保存 |
| 时效性 | 表面最高，实为“当时当前态” | 按发布节奏更新；每次产出带明确 ID，滞后可见 | 仅反映注释作者写了什么 |
| 可重复/可审计 | 差：会话状态、过滤条件、权限、客户端版本、未保存修改都可能改变结果 | 强：输入哈希 + 生成器版本 + 规则版本 → 同输入同产物；可回放 | 中：可复算代码事实，但缺需求侧基线，无法重建“应有清单” |
| 离线与可用性 | 差：读追溯依赖 DOORS 会话、桌面进程与许可；耦合开发和审阅 | 强：产物静态只读；生成失败不阻塞开发与审阅；断网可看 | 强，但信息不完整 |
| 安全与权限 | 暴露面大：常驻自动化会话、COM/DXL 调用、并发访问生产库 | 小：离线文件；导出权限与导出字段可单独控；无需服务账号常驻 | 小 |
| 关键盲区 | 实时视图不等于批准基线；“当前没显示”可能被误读为没有 | 需治理节奏与配对，滞后需显式标注 | **致命**：没有需求清单就不知道哪些 LLR 根本没被注释（只看到写了什么，看不到漏了什么）；错别字只能产生“未知 ID”，无法区分真实需求；标题/基线/范围都无从谈起 |
| 结论 | **不作为 v1 基线。** 可将来把“DXL 导出”做成受控定时触发，但不把在线桥接作为查询路径。 | **采纳。** 快照 + 编译器 + 只读产物。 | **拒绝作为唯一事实源。** Doxygen/注释只是代码侧线索与解析输入。 |

**DOORS 侧路线取舍（据 doors-dxl 调研与参考模板，详见 `01-doors-integration.md` 与 `doors/README.md`）。** 真实产品是 **DOORS Classic**（客户端/数据库服务器分离；客户端 Windows），不是浏览器形态的 DOORS Next，不能互借 CSV/ReqIF/Web 能力。推荐形态是**专用 Windows 导出站 + 低权限专用账户 + 受控包装器/计划任务以 `doors.exe -batch` 运行只读 DXL**（批处理入口来自当前 IBM 手册/社区用法，对 8.3/9.2 须实测）→ 冻结 `doors-csv-v1` CSV + 外部清单/哈希 → 经批准的单向摆渡 → 离线入库。首版**不直读数据库、不抓包、不搞在线 COM/DWA/OSLC 服务，也不把触发器作为权威导出主链**（触发器在交互会话内同步执行，难以保证基线与全局一致）。**不依赖 RIF/ReqIF**：调研记录显示 RIF 1.2 自 DOORS 9.2.0.1 引入且 9.2.0.0 有缺陷，ReqIF 1.0 到 9.4 才引入，8.3/9.2 均不可假设原生支持；GUI 原生 CSV/Spreadsheet 导出的列/格式/模板受本地化与配置影响，不宜当机器证据契约。自建薄 DXL 输出固定列与转义，换取确定性与可验证性。

### 3.2 Doxygen 能力实测与跨版本策略

**不能一刀切说“Doxygen 不支持需求追溯”，也不能把新版本原生能力说成“已连接 DOORS”。** 据 doxygen-trace 最终报告 `02-doxygen-integration.md`（实测日期 2026-12-17；**仅 macOS 26.3 arm64 运行官方构建**，目标 Windows/Linux、1.8.x、1.17.x 均未实测；只确认 1.18.0 有、1.9.8 无，不据此推断所有更早版本都无）：

- **Doxygen 1.18.0 原生识别 `\requirement`、`\satisfies`、`\verifies` 等需求追溯命令**（实测构建 `8e760943e5d9581a444cf327f43a0b4d20d29482`；默认 `GENERATE_REQUIREMENTS=YES`）。源码只写 `@satisfies SSY-LLR-003` 而无对应需求声明时，告警 `Reference to unknown requirement 'SSY-LLR-003' found`；该成员仍写入悬空 `<satisfies><requirement refid="requirement__…-003"/></satisfies>`，但不会凭空产生需求实体、无聚合 `requirements.xml`、人类文档不显示。默认 `WARN_AS_ERROR=NO` 下 rc=0，**CI 必须显式设 `WARN_AS_ERROR=YES` 并检查 rc 与日志**。
- **XML 结构和 refid 形态（实测）**：代码成员 `<satisfies><requirement refid="requirement__s_s_y-_l_l_r-003">…</requirement></satisfies>` 中的 `refid` 是 Doxygen 内部派生的需求 compound id，**不是原始 LLR 编号，也不能靠解码/假设其命名规则得到原号**；须经需求 compound 的 `id`/`<compoundname>` 或聚合 `requirements.xml` 映射到原始 `SSY-LLR-003`。聚合列表的 `<requirement refid="SSY-LLR-003">` 用原始编号，列出全部已声明需求（含无引用缺口），被引用者带 `<satisfiedby refid="成员id">符号名</satisfiedby>`；`<satisfiedby>` 的 `refid` 是代码成员 id，不是需求号。适配层必须把“成员关系的内部 refid 能否解析到目录 → 原始 ID”和“目录中哪些需求没有 satisfiedby”两边都核对，不能只数 XML 标签。Doxygen 的哈希 id 只作当前运行外键，不作跨版本永久身份。
- **原生多 ID 陷阱（实测）**：原生每条 `@satisfies` 只认一个需求 ID；`@satisfies SSY-LLR-001 (描述)` 后另起一行再 `@satisfies SSY-LLR-002` 才会形成两个结构化关系；`@satisfies ID1, ID2` 只把 `ID1` 作为 refid、`, ID2` 成为元素文本（描述）；空格版同理只认第一个 ID，**第二个 ID 静默不形成关系**；括号里文字只是首个关系的可选链接描述。`\satisfies` 与 `@satisfies` 等价。旧版同理不按逗号/空格拆分。跨版本最稳约定是**一行一条、一条一个 ID**；已有逗号/空格多 ID 的存量必须先盘点并在导入/源码规范中显式处理，不能靠 Doxygen 原生默默拆开。
- **旧版 1.9.8（`c2fe5c3e…`）没有原生能力**：裸 `@satisfies` 报 unknown command，默认 rc=0/开告警门禁 rc=1，标识只是 `<briefdescription>` 里的普通字面文本，没有结构化节点。**把 1.18 的生成目录喂给 1.9.8 会 rc=0、无告警、无需求实体——静默无效**，不能只换二进制。唯一实测降级是旧版专用 `ALIASES += "satisfies=\xrefitem satisfies \"Satisfies\" \"Requirement References\""`（无参数）：输出成员 `<detaileddescription>` 下的 `<xrefsect>` 自由文本，没有需求号属性、需求实体、目录、`satisfiedby` 或缺口；适配层只能对受控语法逐段取“单 ID”文本，逗号/空格多 ID 不默默拆。带 `{1}` 的参数别名强制调用方写 `@satisfies{…}`，与存量无括号写法不兼容，不推荐。**1.18 若定义同名 `satisfies` 别名会无报错覆盖内建**，XML 悄悄退回 `<xrefsect>` 且无 `requirements.xml`，故原生 Doxyfile 必须显式留空 `ALIASES`，不得载入旧版片段。
- **两种模式都只是代码侧解析/绑定，不是 DOORS 连接器。** Doxygen 原生只有需求 ID 引用骨架与原生页面：它不知道 DOORS 中应有哪些 LLR，也没有 DOORS 对象绝对号、定制属性、基线、审批/链接语义；`@requirement` 声明来自我们由快照生成的只读目录或代码文档，**绝不拿代码内的 `@requirement` 定义 LLR 清单权威**（否则作者写什么就存在什么，漏注/错注/删除都发现不了）。LLR 权威始终是 `doorsSnapshot`；Doxygen XML 仅作代码结构与关系事实，最终仍由 Engine 对权威快照精确比对。它还识别 `\verifies`，测试验证域另见第 9 节，不改变此边界。
- **v1 兼容策略（版本化适配器、统一 canonical 输出）**：代码侧记录 `extractorMode`（`native-requirement-trace` / `legacy-alias-scan` / 独立扫描回退等）、Doxygen 精确版本与构建摘要、Doxyfile 哈希、生成目录哈希、提取器版本。若目标平台官方 Doxygen 1.18.0 可运行且组织批准，**优先评估**“只读生成需求目录 + 原生 `@requirement`/`@satisfies`”（见 3.3）：Doxygen XML 是成员/关系/缺口的权威代码侧证据，原文扫描仅作注释行号精确化、规范 lint 与对账，不覆盖原生结构化结果。旧内网 1.9.8 只能走 `ALIASES` 降级（无目录原生闭环）或升级到经目标平台复测的 1.18.0；若两者都不行，独立扫描器只能产出经严格验证的等价规范化结果并明确标为降级模式，不能把旧版 Doxygen 说成原生支持。不同模式不混用于同一 codeSnapshot，不将 macOS 实测外推到 Windows/Linux。Doxygen `GENERATE_XML=YES` 是机器消费入口，默认 HTML 不是集成契约。

### 3.3 自动生成 Doxygen 需求目录（requirement catalogue）

**背景与用户确认。** 现场约定业务源码**只有 `@satisfies`、没有 `@requirement`**。doxygen-trace 最终报告显示：Doxygen 1.18.0 原生需求追溯下，只有引用而无声明会告警 `Reference to unknown requirement ...`（成员 XML 有悬空引用，但无需求实体、无聚合 `requirements.xml`、详细文档不显示）。用户希望不改业务源码、不手工补声明，而是**直接从受控 DOORS 导出（CSV/文本快照）自动生成全部 `@requirement` 声明**。本节写法均据报告 §2–3 的实测；尚未在目标平台/真实 DOORS 上复测。

**已实测的合成闭环（doxygen-trace，非真实 DOORS）**：纯标准库离线生成器 `doxygen/tools/doors_csv_to_requirement_catalog.py` 读取合成 `doxygen/lab-require/doors_snapshot.doors.csv` → 输出只含注释的 `doxygen/lab-require/generated/requirements.dox` → Doxygen 1.18.0（macOS arm64）以 `INPUT = src generated/requirements.dox` 运行，rc=0、`warnings.log` 0 字节；`out/xml/requirements.xml` 列出全部 5 条需求，仅 `SSY-LLR-003` 带 `<satisfiedby refid="fuel__monitor_8c_…">fuel_monitor_update</satisfiedby>`，其余 4 条无子项为缺口；业务源码未改、无 `@requirement`/page。生成器 12 个离线回归测试通过（含确定性、注入转义、失败不覆盖旧输出）。证据在 `doxygen/lab-require/`、`doxygen/tools/`；此结果只证明生成器与 Doxygen 对该合成输入的行为，**不证明真实 DOORS 导出、DXL 运行或目标 OS 构建可用**。

**生成格式（实测可用）。** 每块为连续的 `///` Doxygen 文档行注释，块间一个空物理行，无函数/`page`/`group` 绑定；例如：

```cpp
/// @requirement SSY-LLR-001 (Low fuel caution)
///
/// When fuel quantity falls below the caution threshold, the crew shall receive a caution.
```

- 语法为 `@requirement <id>`，可带 `(title)`；无括号标题时 `<title>` 为空。实测括号标题进入 `<title>(Title)</title>`（Doxygen 保留外层括号），正文逐行放在空 `///` 后的注释段落进入 `<detaileddescription>`。每块独立，无 page 依赖。生成器仅对保守字符白名单标题使用内联标题；含 `@ \ & < > * "` 等 markup 风险时省略括号标题，将 `/// Title: <转义文本>` 放正文首段（实测无命令/HTML 告警，原 `<title>` 为空但标题数据保留）。
- `///` 行注释没有数据里的 `*/` 提前闭合块风险；生成器对正文每个 `@` 写成 `@@`、`\` 写成 `\\`，并转义 `& < >`，且每条数据行都强制加 `/// ` 前缀（空行成 `///`），实测注入样本未产生新需求/命令，`<script>` 等只显示为转义文本。`@requirement` 的标题槽会被 Doxygen 再按 markup/command 解析，故不能把任意快照文本直接塞进标题括号。
- **展示副本不是逐字节原文**：Doxygen XML 会规范化空白、解释/转义 markup，`*/` 在展示文本中可能成为 `*<zwj/>/`（插入零宽连接符）。精确的标题/正文、模块/版本/对象号/状态/时间仍以受控 `doorsSnapshot`/CSV 为准；Doxygen XML 的展示标题/正文适合人读与检索，不能当无损备份。目录生成的文本来自快照 CSV 的 `ID,Title,Text` 三列；其余六列只做结构校验不导入 Doxygen，Engine 仍通过原始 ID 回连快照取元数据；如只希望目录暴露 ID，可用生成器 `--ids-only`。

**Doxygen 配置（实测）。** 原生模板 `Doxyfile.template` 的关键项：`INPUT` 同时含业务源码根与生成的 `.dox`；`FILE_PATTERNS = *.c *.h *.dox`；`RECURSIVE=YES`、`EXTRACT_ALL=YES`、`EXTRACT_STATIC=YES`、`GENERATE_HTML=NO`、`GENERATE_LATEX=NO`、`GENERATE_XML=YES`、`XML_OUTPUT=xml`、`GENERATE_REQUIREMENTS=YES`、`REQ_TRACEABILITY_INFO=YES`、`WARN_LOGFILE` 独立路径、`WARN_AS_ERROR=YES`、**`ALIASES` 显式留空**。`GENERATE_REQUIREMENTS=NO` 实测仍解析标签并出单条需求 XML，但无聚合 `requirements.xml`（缺口/原始 ID 解析需要它），必须 YES；`REQ_TRACEABILITY_INFO` 默认 YES，未单独隔离其 NO 对 XML 影响，保持 YES。`EXCLUDE` 不得把生成 `.dox` 或输出根排除；输出目录与需求目录分离，避免自测中“输出包含需求目录被排除→unknown”。旧版 1.9.x 专用模板不把 `.dox` 加入 INPUT。

**确定性、只读与失败闭环（实测行为 + 架构约束）。**

- 生成器只读该份受控快照（与 Engine 同一 `doorsSnapshot`，不是手写清单/最新工作副本）；筛选范围后每个在范围 LLR（包括缺口）恰好一条声明。输出按 `(identifier.casefold(), identifier)` 稳定排序，与输入行顺序无关；无时间戳/随机数/宿主路径；同输入重复生成字节一致（实验合成 5 行快照哈希固定）。输出先写临时文件、fsync 后同目录原子 `os.replace`，失败不覆盖旧输出，生成成功返回 0、输入/写入校验失败返回 2 并在 stderr 指明行/列。
- **原型生成器提前拒绝**：空 ID、首尾空白、嵌入空白/换行、超出 `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`（如 `/`、`@`）、超过 128 字符、大小写折叠后重复 ID、标题/正文 NUL 与非法 C0 控制字符、错列数/坏表头/坏引号、只有表头或空文件 → rc=2、不创建/不覆盖目标。真实 DOORS ID 规则若更宽，必须作为显式接口变更并扩展测试，不能悄悄放宽。**不能绕过生成器把坏输入直接交 Doxygen**：实测手写重复 `@requirement` 只保留首条并告警（默认 rc=0）；空 `@requirement` 产生 cascade 告警并仍产出空名 `requirement_.xml` 坏产物（默认 rc=0）；Doxygen 不是 ID 校验器。
- **Doxygen 门禁**：成功 CI 用 `WARN_AS_ERROR=YES`、检查 rc==0、归档警告日志（QUIET 时告警只进 `WARN_LOGFILE`，stdout/stderr 可空）。未知引用（不在快照的 `@satisfies`，如故意错号）成员仍带悬空 refid、聚合目录无此需求，报 `Reference to unknown requirement ...`；默认 rc=0，`WARN_AS_ERROR=YES` rc=1 中止无可信 XML。它仍是孤立项，不能为消警告把未知 ID 加进目录。原生空标签/拼写错误等未逐一实测，必须规范语法 lint/原文扫描补足；不要以 Doxygen 返回 0 当全绿。
- 生成后校验“声明数 == 范围 LLR 数、每个编号恰好一次、输出哈希回读一致”，并把 `doorsSnapshotId`、生成器版本/摘要、语法模板版本与 `.dox` 哈希写入 codeSnapshot/`sources`/manifest；与 Engine 实际快照不一致 → 拒绝发布，陈旧目录不能让引用“看似有目标”。
- 默认生成目录不入业务源码库，不写入/不修改业务源码；随 CI 写独立只读构建目录（或按组织归档到受控证据仓），保留“自动生成、禁止手改”标记；手改破坏哈希并被校验拒绝。生成器不提交、不推送、不写 DB。不再沿用旧目录跨基线。

**职责边界：只解决“引用目标存在”。**

- 目录是 DOORS 快照的**只读派生视图**，不是第二需求权威、不是代码作者声明、不是 DOORS 写回；它让 Doxygen 原生链接有可解析目标并让每条 LLR（含缺口）出现在原生需求清单，仅此而已。
- **不证明语义或内容同步**：生成成功不代表实现满足 LLR、不代表 `@satisfies` 指得对、不代表测试/验证完成；目录机械来自所用快照，若 DOORS 当前工作库此后变化，目录只反映旧快照，绝无“已与 DOORS 同步”的含义。`@satisfies` 仍是人工线索，TraceWeave 的 covered/gap/orphan 判定仍以 Engine 对权威快照的精确比对为准，不能改成“Doxygen 没报 unknown requirement 就算有效”。
- **演示口径的特别说明（原型契约 vs 原生限制）**：固定合成 ADM 演示契约中 `adm_alert_update` 使用“一行 `@satisfies` 逗号分隔两个 ID 贡献 2 个有效位置”等用例，那是 **TraceWeave 自带解析契约/原型扫描器的回归要求，不是 Doxygen 1.18.0 原生行为**；原生对逗号/空格只会认第一个 ID。因此合成 ADM canonical 数值由原型引擎按既定抽取合同产生，不能宣称为 Doxygen 原生闭环输出，演示页/最终报告不得混淆；若真实试点采用 Doxygen 原生模式，必须按“一行一条一 ID”的规范做存量盘点/迁移，否则第二 ID 会静默漏掉。
- **版本策略**：对可升级或新项目，在目标平台官方 Doxygen 1.18.0 实测通过且组织批准后采用“生成目录 + 原生 `@requirement`/`@satisfies`”；旧版 1.9.8 没有原生追溯，**目录步骤对它无效、必须省去**，只能 `ALIASES`+`\xrefitem` 无参数降级或外部扫描，且都没有原生目录/结构化关系/自动缺口闭环，不能冒充；不同模式不混用于同一 codeSnapshot，记录所用模式与限制。
- **独立 Doxygen XML 桥的实测进展（终态）**：`bridges/doxygen_xml/**`（27 tests 通过）用官方 Doxygen 1.18.0 对 fuel（5 条）与 **ADM（12 条）真实重跑**，按 `requirements.xml` + 成员 `<satisfies>/<requirement>` 映射内部 refid→业务 ID、与直接扫描模型对账。ADM native 得 **13 valid / 2 gaps / 1 orphan / total14**（direct 14）；对账 11 match / 1 mismatch：逗号多 ID 仅认首 ID，native 缺 `adm_alert_update` 的 `SSY-LLR-011` 一条边；native/direct 各自孤儿按 symbol/file 对应。**桥自身契约验证 rc0，但主 `engine verify` 对桥模型仍 rc1**（每条位置 `tag="doxygen:satisfies"` 与 `tagLine/commentStartLine/commentEndLine=null` 不满足现有 v1 校验；ADM 56 条、lab 4 条 ERROR，非统计/哈希错误）。因此：**独立桥/原生 XML 能力已实测，不代表主流水线已接**；下一步由 engine 接受显式 `traceweave/v1+doxygen-native-xml` profile（允许该 tag 与可空精确行号）或加真实原文扫描补全层；在适配前主演示继续用自带扫描器 canonical，桥的 native 结果仅作独立证据/对账。桥限制另见 `bridges/doxygen_xml/README.md` §5–7。

### 3.4 `@satisfies` 的准确语义

建议在 UI、导出和培训中使用统一表述：

> **`@satisfies LLR-xxx` 是代码作者在文档注释中留下的“需求关联声明”，是人工线索。** TraceWeave 校验的是“该声明在给定快照内能否被精确解析并定位到代码位置”。它不验证实现是否满足 LLR，不验证声明是否完整或正确，不验证测试/评审/验证是否完成。追溯声明密度不是验证覆盖，也不自动成为符合性证据。

后续如引入局方证据，同样应把“人工声明”“工具索引”“验证证据”分栏呈现，不混称“coverage”。为兼容用户口头用语，原型 `stats.coveragePct` 字段可保留，但界面标题必须写“**声明覆盖率（LLR 有至少一个有效代码声明）**”，并加口径说明。

---

## 4. 逻辑与部署架构

### 4.1 逻辑架构总览

```text
┌────────────────────── 需求侧（受控 DOORS 工作站）──────────────────────┐
│ DOORS 8.3/9.2 客户端 + 经批准的只读 DXL 导出器                           │
│  读：指定模块/基线、LLR 编号/标题/必要属性、对象绝对号、模块版本元数据  │
│  写：仅本地导出文件（不写 DOORS、不发网络请求）                         │
│  输出：doors-raw 记录流；外部打包器计算哈希并封为 doorsSnapshot（只读）  │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ 受控文件交换（介质/内网文件区），带清单与 SHA-256
┌────────────────────── 代码侧（现有 CI 或隔离构建机）────────────────────┐
│ 已确定 commit 的干净检出 → 钉住版本 Doxygen（GENERATE_XML=YES）          │
│  + 原文标注 token 扫描 → codeSnapshot（XML、配置哈希、标注记录、提交元数据）│
└───────────────────────────────┬─────────────────────────────────────────┘
                                │
                    ┌───────────▼────────────┐
                    │ TraceWeave Engine CLI   │  纯 Python 标准库；无网络、无服务、只读输入
                    │ 校验 → 归一 → 精确关联  │
                    │ → 分类 → 差异 → 打包    │
                    └───────────┬────────────┘
                                │ 不可变、内容寻址的只读产物包
              ┌─────────────────┼───────────────────────────────┐
              ▼                 ▼                               ▼
   静态 Web 应用（主）      审计导出（HTML/CSV/JSON+清单）   可选 VS Code 薄壳
   现有内网静态托管或       可离线归档、打印、复核           只读本地产物目录
   Engine 自带 127.0.0.1                                     不直连 DOORS/不重算规则
   静态文件服务
```

关键部署特征：

- **逻辑三段、权限分离**：需求导出、代码构建、证据编译三条流水线可以由不同角色在不同机器完成，仅通过文件产物交接。任何一段不可用都不会把 TraceWeave 变成在线单点。
- **无业务后端**：Web 不连接 DOORS、不调用数据库、不接收写入、不执行用户上传脚本。查询能力由编译时生成的只读索引提供，因此可在隔离内网静态托管。
- **不假设 DXL 能直接写现代 JSON/UTF-8 或计算强哈希**。DXL 负责确定性地写出转义记录流；由受控打包步骤做格式规范化、编码检查与 SHA-256。具体能力在试点首日实测；不能实测时以最保守的 ASCII 转义记录格式为准。

### 4.2 组件职责与输入输出

| 组件 | 输入 | 职责 | 明确不做 | 输出 |
|---|---|---|---|---|
| **DOORS DXL 导出器**（现场适配层；当前交付为未实测参考模板 `doors/export_llr_csv.dxl`） | 批准的范围配置：模块绝对路径、基线坐标（`useBaseline`）、自定义编号/标题/正文/状态属性名等；一次只导出一个模块版本 | 在 Windows DOORS 客户端运行时内用受支持 DXL API 只读加载指定正式模块或显式基线；输出首版 `doors-csv-v1`：固定九列（`ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified`）、UTF-8 BOM CSV、CRLF、全字段双引号转义；low-level 二进制写 BOM + `CPUTF8`，先写同卷 `.partial` 再 rename 成最终文件；只输出 `ID` 非空对象，跳过数在 stdout 报告；基线模式版本取真实版本串，工作版输出 `CURRENT`；不生成哈希/时间/清单（模板只在成功时打印含 rows 的完成行） | 不写库、不建基线、不自动改状态、不联网、不弹确认框、不“去重”重复 ID、不声称跳过对象=无需求；脚本不内嵌口令 | 中间 `.partial`（失败残留仅诊断）→ 最终 `.doors.csv` + stdout/日志；外部包装器生成清单后成 `doorsSnapshot` |
| **快照打包/校验器**（可与 Engine 子命令同一安装；`doors/validate_doors_csv.py` 为本地已验证的严格校验器） | 原始导出 CSV、现场配置、外部包装器记录：起止时间、自有子进程 PID/超时、stdout/stderr、退出码、认证注入的非秘密标识、行数 | 校验 BOM/严格 UTF-8/固定表头/CRLF/引号转义/列数；ID 非空且无首尾空白且唯一；模块路径/版本非空、绝对号正整数、`(Module, Module Version, Absolute Number)` 唯一；`Modified` 范围；对空标题/正文/状态、`-1` 时间等给告警；外部包装器计算原始文件 SHA-256、行数、捕获时间与清单（模板本身不产出这些）；生成 `doorsSnapshot` 清单（`snapshotId` 由内容哈希得到） | 不访问 DOORS；不“清洗”异常记录、不把坏行默默丢弃、不把“校验有效”当“来源真实/基线已批准”；不把 `CURRENT` 当基线证据；CSV 字段视为纯文本不当电子表格公式 | 通过校验的 `.doors.csv` + 受控清单 → 不可变 `doorsSnapshot` 目录/归档；失败最终文件不存在，`.partial` 隔离不导入 |
| **代码侧 CI 生产者** | Git 提交、固定 Doxyfile、钉住版本 Doxygen、标注语法适配配置 | 干净检出指定提交；运行 Doxygen 出 XML；采集告警；对源码文档注释做逐字标注扫描；记录 repo、完整 commit、路径、Doxygen 版本/配置哈希/告警、工具摘要 | 不定义“哪些 LLR 存在”；不做需求匹配；不从网络拉插件 | `codeSnapshot`（XML、结构化/原始标注记录、清单、构建信息） |
| **需求目录生成器**（仅 1.18.0 原生追溯模式；详见 3.3） | 经完整性校验的 `doorsSnapshot`（与 Engine 同一份）、钉住版本的生成器/声明语法模板 | 把范围内每条 LLR（含缺口）逐一投影为独立 `.dox` 中的只读注释声明；确定性排序、失败闭环；记录快照 ID/生成器版本/输出哈希 | 不写业务源码或 DOORS、不手工补条目、不从代码/最新工作副本取需求、不证明语义或内容同步、不静默跳过坏编号 | 只读生成目录（如 `build/generated/doxygen/requirement-catalogue/*.dox`）+ 哈希/来源记录；交 Doxygen `INPUT` 与 codeSnapshot |
| **TraceWeave Engine** | 一个 `doorsSnapshot`、一个 `codeSnapshot`、范围/规则配置、可选上一版 trace model | 输入完整性与版本检查；需求范围筛选；LLR 业务键归一与重复检查；Doxygen 符号/位置绑定与原文扫描对账；精确匹配；缺口/孤立/问题分类；统计不变量；快照差异；生成 canonical trace model、索引、审计导出；`verify` 重算校验 | 不读 DOORS、不访问网络、不调用任意脚本、不模糊匹配、不自动改名/自动修复、不给定性结论 | `trace-model.json`、`manifest.json`、`index/*`、可选报告；全部只读、版本化 |
| **不可变产物库** | Engine 产物包 | 按 `bundleId` 存放；发布即不可改；`latest` 等指针仅作便利 | 不用可变“最新版”覆盖旧包；不把指针当身份 | 只读目录/归档；建议只读共享或制品库 |
| **静态 Web 前端**（主前端） | `index/*`、`manifest.json`、可选 `codeContents` | 总览/需求→代码/代码→需求/缺口/孤立/问题/差异/溯源；筛选、搜索、下钻；可点击 SSY 标注 token 查看源码上下文；审计导出入口 | 不直接解析原始 DOORS 导出；不承担唯一规则实现；不联网 | 只读审阅体验；打印/导出 |
| **审计导出器** | 已发布产物的子集/视图定义 | 生成自包含 HTML（含打印样式）、CSV、JSON 清单、校验和清单；嵌入查询范围、生成信息、口径声明 | 不生成“符合 DO-178C”证书；不隐藏未选中范围外的问题 | 可归档的审计包 |
| **VS Code 薄壳（可选）** | 本地解包的只读产物（或 `codeContents` 兼容片段） | 打开文件时按相对路径/行号显示需求徽标、悬浮/侧栏、跳转 Web 报告 | 不连 DOORS、不重新解释规则、不修改模型；不是 v1 验收前置 | 可选开发体验增强 |

### 4.3 端到端流程

1. **定范围与配对**：发布负责人确定需求冻结（例如 DOORS 基线集关闭）与代码冻结（例如里程碑标签 + CI 构建号），或明确声明这是工作态预览。
2. **需求导出**：在受控 DOORS 工作站运行批准的只读 DXL 导出器，产出原始记录；离线打包器校验并生成 `doorsSnapshot`（含 `snapshotId`、范围、基线/模块版本与捕获元数据）。
3. **代码构建**：CI 对目标 commit 的干净检出运行钉住版本 Doxygen（XML）与标注扫描，产出 `codeSnapshot`（含完整 commit、文件清单哈希、Doxygen 版本/配置哈希、告警摘要与所用适配模式）。若采用 1.18.0 原生追溯路径，先由同一 `doorsSnapshot` 自动生成只读需求目录 `.dox`，把业务源码与生成目录一起纳入 Doxygen `INPUT`；目录哈希、快照 ID、生成器版本写入构建证据。旧版 Doxygen 不执行该步，使用 `ALIASES`+外部适配。
4. **离线编译**：Engine 在隔离工作站校验两个快照的清单与哈希、归一、关联、分类、按规则集派生缺口/孤立/问题/统计、可选计算与上一包的差异；输出 canonical trace model 与静态索引。
5. **验证与发布**：发布前运行 `verify`（重算核心内容并比对 manifest 中的哈希），通过后以 `bundleId` 原子发布到只读产物库，并写入审计记录。失败或存在完整性错误时拒绝发布（数据质量告警可按策略发布但必须显著显示）。
6. **消费**：Web 从静态托管读取；审阅者从总览下钻到 LLR 或代码位置与原始证据；导出审计包；可选 VS Code 从同一产物读。
7. **下一轮**：新的 DOORS 快照或代码提交产生新包；旧包不覆盖；需要“最新”引用时由独立指针指向某个不可变 `bundleId`。两份快照绝不各自取“最新”临时拼接。

### 4.4 气隙内网的文件流转与打包

- **交接单位是带清单的目录/归档**：`doorsSnapshot`、`codeSnapshot`、Engine 发布包、demo 包。每个输入包含 `manifest.json`（格式版本、角色、文件相对路径/字节数/SHA-256、生成器、配置、时间、母包或范围标识）。Engine 在读取任何业务记录前先完整校验清单；任何缺失/哈希不符/未声明文件 → 完整性错误并拒绝编译（不发布部分产物）。
- **DOORS 导出站落地细节（建议，全部以实测验收为准）**：专用 Windows 导出站、专用低权限账户与独立客户端进程，不与工程师交互编辑会话共用；凭据由站点批准的注入机制提供，禁止写入 `.dxl`/批处理/计划任务参数；外部包装器设失效安全超时且只终止本次拥有的进程树，绝不按映像名杀所有 `doors.exe`；成功判定必须同时看到最终 `.doors.csv` 出现、严格校验器通过、外部清单哈希一致，不能只看退出码；同卷 `.partial` 失败残留只隔离诊断不当快照。一次只导一个模块版本，多模块由外部编排分别产生快照并汇总；当前模板与校验器的本地通过只证明合成文件/静态约定，**不是 DXL 在 8.3/9.2 上编译运行通过的证据**（详见 `01-doors-integration.md`、`doors/README.md`）。
- **介质/通道**按组织批准方式（例如单向数据交换区、只读共享、受控介质）。传输层安全不是本工具发明的；产物本身不加密以冒充传输保护。SWIFT/标记等如适用由组织流程处理，工具不越权打标。
- **离线安装包**：Engine 为 Python 3 标准库实现（目标为受控的 Python 3.10+ 基线，最终版本以试点环境为准），无第三方运行时依赖；打包为可校验的 wheel/zipapp 或同内容的目录归档，随附许可证、命令帮助、样例与哈希清单。纯静态前端把 HTML/CSS/JS/图标/字体全部随包携带、无构建时远程依赖。可选再提供受控签名的单文件可执行封装，但它是分发便利，不改变“Engine 无网络依赖”的约束。
- **纯静态的打开方式**：现代浏览器通常限制 `file://` 直接 `fetch` 本地 JSON，因此默认由现有内网静态 Web 服务托管，或由 Engine 附带的只读静态服务命令绑定 `127.0.0.1` 提供；它没有业务 API、没有数据库、没有上传端点。审计 HTML 要能独立归档打开，打包时内联其所需数据/样式，不依赖外部网络。
- **无外部服务**：无 CDN、无远程字体、无遥测、无在线更新检查、无外部认证服务、无 SaaS 分析。前端依赖（若有）全部版本锁定并随包审查；首版倾向零框架或极少经审查的本地库，降低气隙环境供应链面。

---

## 5. 数据与身份设计

### 5.1 身份分层：绝不把“编号”当“身份证”

| 概念 | 定义 | 稳定性/作用域 | 用法与陷阱 |
|---|---|---|---|
| **数据库/仓库键** `repoKey` / `doorsDbKey` | 由部署配置给定的不透明逻辑键（不是路径猜测） | 部署期稳定 | 同一实例克隆/复制要按组织身份重新登记；不要用机器绝对路径做全局身份。 |
| **模块身份** `moduleKey` | DOORS 库键 + 模块的持久标识组合（优先工具提供的模块标识，如无则用受控的项目/目录/模块名与模块 UUID 类信息登记），随包记录模块名、路径作展示 | 对同一模块谱系稳定；复制/迁移/重建不保证 | `moduleKey` 不靠“当前显示名”单独确定；重名模块必须靠配置消歧。 |
| **需求对象身份** `objectKey` | `(moduleKey, 对象绝对号 absoluteNumber)`；由配置给出模块谱系映射 | DOORS 官方文档说明创建对象会分配唯一绝对号；它只在模块范围内有意义，跨模块/复制谱系不能裸比 | DXL 的 `object(absno)` 按绝对号取对象；`identifier(o)` 返回绝对号+模块前缀的组合，作为 `doorsIdentifier` 原样记录、不是跨迁移保证。**`number(o)` 的层级号（如 2.1.1-0.1）会随结构编辑变化，只作显示、不作身份/匹配。**（见 DXL Reference Manual、IBM 文档） |
| **需求业务编号** `requirementId`（原文）/ `requirementIdNorm`（按规则归一） | 来自 DOORS 定制属性（字段名/类型现场配置），如用户约定 LLR 编号 | 业务上期望唯一稳定，但工具不能假设：可能重复、空缺、改号、前后空格、全半角/大小写差异 | **跨 DOORS↔代码的关联键只用版本化规则下的编号精确匹配**。存原文与归一值；归一规则有版本号且变更要报告影响。默认最保守：去首尾空白后按配置的规范化（如大小写不敏感等）比对，不做编辑距离/语义/标题匹配。重复编号全部标歧义，不挑一个。 |
| **DOORS“Object ID / identifier”** | 现场口述可能指对象绝对号、DXL `identifier`、或界面显示的对象标识 | 含义依上下文而变 | 模型分别存 `absoluteNumber: int`、`doorsIdentifier: string`、`displayNumber: string`；**不设一个含糊的 `objectId` 作主键**。证据展示时并列说明。 |
| **基线/版本** `baselineSet`、`moduleBaseline`、模块版本号、是否基线模块、捕获的当前视图标记 | DOORS 在某一时刻对模块/基线集的定义与内容；基线集是项目按阶段创建的数据快照，关闭时记录其中模块及链接当时状态 | 一个模块可有多个基线；基线集名/版本不等于不可变身份本身 | 快照 ID 才是 TraceWeave 的不可变身份；基线信息是快照的来源语义。必须区分“工作态导出”与“具名基线导出”，前者不得被 UI 呈现为批准基线。基线可访问性/如何由 DXL 打开导出待实测。 |
| **代码提交身份** `commit` + `repoKey` | Git 完整提交哈希（SHA-1/SHA-256 按仓库格式）+ 逻辑仓库键；附 CI 构建号、分支/标签仅展示 | 提交内容寻址、不可变 | 发布包要求干净检出；脏工作区源码只可作原型/调试，真实发布必须拒绝或被明确标非基线且不得发布。 |
| **代码位置身份** `uid`（原型 `traceweave/v1`） | 按源码顺序为每个需求 ID 标注位置确定性编号 `loc-0001…`；发布到提交绑定的构建包后其身份与 commit+路径+符号+行范围/证据一同固定。生产化可另派生内容稳定键 | 模型内唯一；换提交即新构建；跨版本不靠 `uid` 或 Doxygen refid 继承 | 不把 Doxygen `refid` 当跨版本永久身份；成员 `<satisfies>` 里的 `requirement refid` 是内部派生 compound id，**不是原始 LLR 编号**，须经聚合列表/compound 映射（见 3.2）。路径用仓库根相对 POSIX 风格，禁止 `..` 逃逸。 |
| **声明（claim）身份** | 对一条扫描到的 `@satisfies` 标注位置条目，原型由 `codeLocations[].uid` 标识（并保留原始 `rawValue`/`evidence`/`tagLine`） | 每次提交重新计算 | 一个注释块/函数可有多个位置；关联有效性是“相对某个 doorsSnapshot”的关系，不是声明自身永久属性。 |
| **包身份** `snapshotId` / `bundleId` | 分别对规范化 `doorsSnapshot` / `codeSnapshot` 内容、`trace-model` 核心内容的 SHA-256；`bundleId` 由 manifest 引用 | 内容寻址、不可变 | `latest` 仅指针；报告同时写出完整 ID/短前缀方便人读。 |

> **改号如何处理。** 同一 `moduleKey` 内两次 DOORS 快照间，若同一 `objectKey` 的业务编号变化，差异报告标为“对象 identity 未变但 requirementId 变更，待人工确认”；不把旧快照中指向旧号的代码声明自动算到新号，也不自动重写代码。若因模块复制/重建导致 `objectKey` 变化，同样不假设自动可继承。编号治理是组织流程，工具只把事实和候选线索摆出来。

### 5.2 范围口径先于覆盖率

- 范围规则是**配置对象**，随包记录版本/哈希：包含哪些 `moduleKey`，在模块内哪些对象属于 LLR 管理对象（例如按属性/类型/过滤条件；真实字段现场决定，不硬编码“所有行都是需求”）。
- 只有 `inScope` 的 LLR 进入分母。标题/说明行/已删除对象等非 LLR 对象不算缺口；若配置无法可靠区分 → 报配置/口径问题，不猜。
- 在范围对象缺业务编号、编号非法、重复：进 `issues`，**不得静默丢弃或擅自只取第一条**。演示固定数据没有这类杂音；真实模型必须有明确口径并在统计中可见（建议 `stats` 扩展字段区分“有编号的范围内 LLR”与“范围对象总数”，扩展字段不改变固定契约字段含义）。
- 归属代码范围：Doxygen 输入根目录与排除规则写入 code snapshot；范围之外的文件不假装被检查。空输入/零文件属配置错误或显式告警，不发布“0 缺口”的误导报告。

### 5.3 Canonical Trace Model（契约概念结构）

**已实现契约 `traceweave/v1`（以 `engine/README.md` §6 为准）**：UTF-8 无 BOM、两空格缩进、键顺序固定、末尾 LF；除 `generatedAt` 外相同输入/配置逐字节相同（固定 `--generated-at` 则整体逐字节相同）。顶层键顺序：`schemaVersion`, `project`, `generatedAt`, `tool`, `sources`, `requirements`, `codeLocations`, `issues`, `gaps`, `orphans`, `stats`, `codeContents`，显式 `--demo` 时附加 `"demo": true`。以下是原型字段的架构摘要（非替代 README/schema）：

```jsonc
{
  "schemaVersion": "traceweave/v1",
  "project": { "name": "ADM 大气数据监控器（合成演示）", "baseline": "ADM-SYNTHETIC-1.0", "description": "…" },
  "generatedAt": "2026-11-18T00:00:00Z",
  "tool": { "name": "TraceWeave Engine", "version": "0.1.0" },
  "sources": {
    "doorsSnapshots": [{ "file": "requirements/LLR_Snapshot.doors.csv", "sha256": "…64 hex…", "module": "…", "moduleVersion": "…" }],
    "codeFiles": [{ "file": "src/adm_input.c", "sha256": "…64 hex…", "language": "c" }],
    "markdownDocuments": []                         // 本地 Markdown 适配器来源，可为空
  },
  "requirements": [{ "id": "SSY-LLR-001", "title": "…", "text": "…",
    "source": { "kind": "doors", "module": "…", "moduleVersion": "…", "absoluteNumber": "…", "objectId": "…", "status": "…", "modified": "…", "file": "…", "row": 2 } }],
  "codeLocations": [{ "uid": "loc-0001", "requirementId": "SSY-LLR-001", "rawValue": "SSY-LLR-001",
    "file": "src/adm_input.c", "symbol": "adm_timestamp_is_fresh", "signature": "…",
    "anchorLine": 120, "endLine": 140, "commentStartLine": 112, "commentEndLine": 118,
    "tag": "@satisfies", "tagLine": 114, "evidence": "@satisfies SSY-LLR-001", "status": "linked | orphan" }],
  "issues": [{ "id": "ISSUE-0001", "severity": "warning", "code": "ORPHAN_REFERENCE", "message": "…", "file": "src/adm_health.c", "line": 210, "requirementId": "SSY-LLR-099" }],
  "gaps": [{ "requirementId": "SSY-LLR-008", "title": "…", "reason": "no-code-anchor" }],
  "orphans": [{ "requirementId": "SSY-LLR-099", "file": "src/adm_health.c", "line": 210, "symbol": "adm_fault_count_clear", "uid": "loc-0008", "evidence": "@satisfies SSY-LLR-099" }],
  "stats": { "requirements": 12, "covered": 10, "gaps": 2, "coveragePct": 83.3, "validLocations": 14, "orphanReferences": 1, "totalAnnotations": 15, "issues": 1 },
  "codeContents": { "src/adm_input.c": "完整解码源码文本（演示采用）" }
  // "demo": true 仅显式 --demo 时出现
}
```

约定：

- **`requirements`**：从受控快照导入的 LLR 记录（`id/title/text/source`）；`source` 保存模块/版本、绝对号、Object ID、状态、修改时间、来源文件/行等快照字段。原型 v1 将“范围筛选/编号归一”置于导入配置（`idPattern`、选定的 `.doors.csv`、`--config`），不设每对象 `inScope` 字段；重复 ID 原型保留首次并记 `DUPLICATE_REQUIREMENT_ID` warning，属于需要在评审中处理的诊断而非静默权威裁决。正文/标题是否完整导出、脱敏粒度由数据分类与配置决定；原型用合成文本。
- **`codeLocations`**：每个 `uid` 对应一个有效/孤立标注位置条目（成功锚定到代码声明的需求 ID 取值）。演示口径：一条 `@satisfies` 逗号分隔两个 ID 各产生一个位置；同一注释块多行标签、同一需求多处标注各保留。每项有 `requirementId/rawValue/file/symbol/signature/anchorLine/endLine/commentStartLine/commentEndLine/tag/tagLine/evidence/status`；`status:"linked"` 计入 `validLocations`，`status:"orphan"` 的条目同时投影到 `orphans` 列表、**不进入** `validLocations`，但仍属于 `totalAnnotations`。原型扫描器只从真正注释读取 `@satisfies`/`\satisfies`/`at satisfies`，支持常见 C/C++ 声明并报告 `UNATTACHED_ANNOTATION` 等诊断；不是完整编译器前端。逐标签精确行号/注释范围来自该自有扫描器（自研引擎是原型实际采用的解析器）；若试点改用 Doxygen 原生模式，见 3.2/5.4 的限制与对账要求，schema 的锚点语义以所选 `extractorMode` 为准。
- **`gaps`**：无任何 `status=="linked"` 位置的派生投影，固定 `{requirementId,title,reason:"no-code-anchor"}`；`len(gaps) = stats.requirements − stats.covered`。`gaps` 与 `orphans` 都由主数组重算、不手改。
- **`orphans`**：`codeLocations[status=="orphan"]` 的投影，含 `requirementId/file/line/symbol/uid/evidence`；原型语义仅未知编号（`ORPHAN_REFERENCE` warning），一般模型其他原因（空标签、未附着、重复等）分别入 `issues`，不把孤立引用混进有效位置。
- **`issues`**：原型诊断稳定 ID 为 `ISSUE-0001…`，七字段 `id,severity,code,message,file,line,requirementId`；`severity ∈ {info,warning,error}`，典型码 `ORPHAN_REFERENCE`、`EMPTY_SATISFIES`、`UNATTACHED_ANNOTATION`、`DUPLICATE_REQUIREMENT_ID`、`MISSING_REQUIREMENT_ID`、`NONCONFORMING_REQUIREMENT_ID`、`UNTERMINATED_COMMENT`、`MISSING_ID_COLUMN`、`INVALID_CSV`、`INPUT_DECODE_ERROR` 等（以 README §6.2 为准）。数据质量/范围/配对级问题码见 5.5 作为生产化建议；v1 原型 build 对 warning 不失败，是否阻断由上游门禁/评审决定，`stats.issues` 必须展示与评估。
- **`stats`**：字段及口径见 5.4；`verify` 从主数组重算并核对存储值，前端不得维护第二套计数。
- **`sources`**：原型为对象，按 `doorsSnapshots/codeFiles/markdownDocuments` 记录相对路径与原始字节 SHA-256、模块/版本/语言等（`codeFiles` 同时是 `codeContents` 键集合）；生产化扩展的 manifest/运行元数据（基线集、完整 commit、Doxygen/生成器版本、摘要、捕获时间）应进入发布包 manifest 并在 UI/审计中显示，不能只凭单个 CSV 宣称来源与批准状态。`tool` 为 `{name,version}`；生产化建议扩展 digest/规则集版本。`generatedAt` ISO-8601 UTC，仅展示/审计，不参与内容寻址。
- **`codeContents`（可选，原型演示开启）**：`相对路径 → 完整解码源码文本`（键与 `sources.codeFiles[].file` 一致，含所有扫描到的源码文件，不限于有标注者），供离线 Web 代码视图与可点击 SSY token。它**不是权威源**，只是演示派生副本；真实环境必须回到“是否允许把完整源码进包”的数据分类/批准决定，可去掉、只保留受控片段或不打包；不得把演示便利当生产默认。它体积/泄露面更大，且 Doxygen 的展示正文可能规范化文本，源码证据以原始文件哈希对应快照为准。
- **`demo`**：仅显式 `--demo`（或显式演示配置）才为 `true`，默认产物不含该字段，绝不从目录名/文件名/内容猜测；为 true 时 Web 每页常驻“合成演示数据”横幅，审计导出同样带标。

### 5.4 分类口径、统计不变量与演示回归值

**标注 → 关联的判定（确定性、保守）**

1. 仅处理位于文档注释内、由配置语法识别的 `@satisfies` 标注；原始文本、路径、行号、出现序号保留。
2. 语法不合规/无法拆出完整编号 → 问题（`TW-CLAIM-MALFORMED`），不当有效位置，不计入有效关联。
3. 编号按当前版本规则归一后，与 `doorsSnapshot` 的范围内需求业务编号集合精确比对：恰好 1 条且该 LLR 自身无编号冲突 → **有效解析**；0 条 → **`orphan`（未知编号）**；多于 1 条或目标编号在需求侧重复 → **歧义**，不猜；存在于范围外 → 问题标范围外，不混作有效关联（是否列孤立引用由口径配置，默认列“范围外引用”问题类）。
4. **Doxygen 结构化关系优先，原文扫描只做对账/定位，不覆盖它。** 原生 1.18.0 XML 提供成员级 `<satisfies>/<requirement refid>` 与聚合 `requirements.xml`（内部 refid → compound `id`/`compoundname` → 原始 LLR 编号；聚合目录含缺口，`<satisfiedby>` 是成员 id）。实测 Doxygen XML 不提供每条标签的源码行/列或注释跨度，`XML_PROGRAMLISTING` 省略纯注释行，不能靠它恢复注释跨度；canonical model 的逐条原文/行号/`commentRange` 由 TraceWeave 原文扫描适配层补充，仅作定位与规范 lint，缺失或尚未验证绑定时只声明成员级证据、不伪造精确行号。扫描与 Doxygen 关系集合不一致、文档注释无法绑定符号、解析失败、编码替换字符等 → 问题；受影响声明不“自动算有效”。只有通过结构绑定、对账一致且编号经权威快照精确命中的声明才进入 `codeLocations`；旧版 1.9.8 的 `<xrefsect>` 自由文本无结构化 ID，只能按版本化受控语法提取并在结果中注明降级模式。
5. 不按标题、相似度、出现顺序、位置邻近或“只错一个字符”自动修复孤立引用；可为人工提供“查看相似 LLR 编号”的只读候选，但永不写成关联。

**两项独立统计（口径以 `expected-trace.json` 的 `definitions` 为准）：**

- **需求口径**：需求总数 `stats.requirements`；至少有一条 `status=="linked"` 位置命中的不同需求数为 `covered`；未覆盖为 `gaps = requirements − covered`（仅有孤立引用的需求仍算缺口）。`coveragePct = covered / requirements × 100`，按十进制 ROUND_HALF_UP 到 1 位小数；演示 10/12 = 83.333… → 83.3；无需求时原型为 0.0，但 UI/报告必须标明空集/不适用，不能把它宣传为 100% 覆盖。
- **标注/位置口径**：源中所有 `@satisfies` 的**标签取值位置**总数 `totalAnnotations`；演示定义为 `totalAnnotations = validLocations + orphanReferences = 14 + 1 = 15`（逗号分隔一行中的每个 ID 各算一个取值位置）。`validLocations` 是有效解析的取值位置数（演示 14，形成 `codeLocations` 的 14 条有效记录，不是去重后的物理行数）；`orphanReferences` 是命中不到 LLR 快照的取值位置数（演示 1）。格式不合法、重复声明等一般情况另由 `issues` 与扩展统计说明，不改变演示定义。

**演示固定断言（fixtures/测试必须硬校验）**：`stats.requirements=12`、`covered=10`、`gaps=2`、`validLocations=14`、`orphanReferences=1`、`totalAnnotations=15`、`coveragePct=83.3`；缺口成员为 `SSY-LLR-008`、`SSY-LLR-009`；孤立引用为函数 `adm_fault_count_clear` 上指向 `SSY-LLR-099` 的取值位置；且 `gaps.length == stats.gaps == 2`、`orphans.length == stats.orphanReferences == 1`、`len(codeLocations) == stats.totalAnnotations == 15`、其中 `status=="linked"` 数 == `stats.validLocations == 14`、`coveragePct == 83.3`、每个 `covered` 需求至少有一个 `linked` 记录、任一缺口不在 linked 记录中出现。`adm_alert_update` 一行逗号分隔 `SSY-LLR-005, SSY-LLR-011` 贡献 2 条有效记录，`adm_altitude_step` 两行独立标签分别贡献 `SSY-LLR-003`、`SSY-LLR-004` 各 1 条，是防“按行去重/只取首 ID”的回归用例。原型 `codeLocations` 含 14 linked + 1 orphan = `totalAnnotations=15` 条；旧稿“codeLocations 仅含有效位置”的说法以实际契约为准修正。这些是合成 ADM 的回归规格，不能为“好看”调数。engine 实际构建与 expected-trace 逐项核对差异为 0，见 engine/README.md §1。

**术语**：对外可称“声明覆盖/声明缺口/孤立引用”；报告脚注写明“仅表示注释声明与需求清单的可解析对应关系，不代表验证覆盖”。字段 `coveragePct` 的用户可见标题必须带“声明”限定。

### 5.5 问题（issues）的最低分类建议

| 类别 | 示例稳定码（建议） | 默认处理 |
|---|---|---|
| 需求侧数据 | `TW-REQ-DUPLICATE-ID`、`TW-REQ-MISSING-ID`、`TW-REQ-INVALID-ID`、`TW-REQ-AMBIGUOUS-MATCH`、`TW-REQ-EMPTY-SCOPE` | 展示影响的需求/标注；重复/缺失编号不自动消歧；空范围阻断。 |
| 代码标注 | `TW-CLAIM-MALFORMED`、`TW-CLAIM-ORPHAN-UNKNOWN-ID`、`TW-CLAIM-OUT-OF-SCOPE`、`TW-CLAIM-DUPLICATE`（同一位置同 ID 重复声明，可提示冗余但不擅自删） | 孤立项进 `orphans` 下钻；格式错不形成有效位置。 |
| 两侧解析对账 | `TW-BIND-MISSING-SYMBOL`、`TW-BIND-DOXYGEN-SCAN-MISMATCH`、`TW-DOXYGEN-WARNING-ON-SCOPE-FILE`、`TW-CODE-PARSE-ERROR` | 不把“Doxygen 没解析到”当“代码没写”；受影响文件显著警示，按策略阻断发布。 |
| 输入/配置/完整性 | `TW-INPUT-HASH-MISMATCH`、`TW-INPUT-SCHEMA-UNSUPPORTED`、`TW-INPUT-DIRTY-WORKTREE`、`TW-INPUT-MISSING-MANIFEST`、`TW-ENCODING-REPLACEMENT`、`TW-CONFIG-SCOPE-UNKNOWN` | 完整性错误拒绝发布；配置错误需修正后重跑。 |
| 版本/配对 | `TW-PAIR-NOT-BASELINE`、`TW-PAIR-STALENESS-NOTE`、`TW-ID-CHANGE-REVIEW` | 展示为提示/审阅项，不伪装成需求或代码错误；是否阻断由发布策略决定。 |

每项 `issue` 至少含：稳定 ID（由类别+主体+证据哈希派生）、code、severity、面向人的中文说明、主体引用（需求/标注/位置/路径）、机器可核对的证据片段与来源角色。问题码表随 schema 版本维护，新增不改变既有含义。

### 5.6 双向查询模型

- **需求 → 代码位置**：`requirementId → requirements[]` 中的需求记录 ← 过滤 `codeLocations[]` 中 `requirementId` 相同且 `status=="linked"` 的位置（按 `uid` 排序）；每位置显示相对文件、符号、签名、tagLine/anchorLine/endLine、原始 evidence；生产包附 commit 短哈希。演示开启 `codeContents` 时可直接跳到代码、高亮注释与可点击 SSY token；生产片段模式下展示批准片段/上下文。一个位置只对应其 `requirementId`；若需看同函数“还声明了哪些 LLR”，按 `file`+`symbol`/锚点范围聚合即可。
- **代码位置 → 需求**：按 `uid` 或 `file`+行/符号/标注 token 找到 `codeLocations[]` 项 → 其 `requirementId` → `requirements[]`；有效者显示 LLR 与 DOORS 来源定位（模块/版本/绝对号/Object ID/状态）；`status=="orphan"` 显示为未命中快照的孤立项（同时出现在 `orphans` 与对应 `ORPHAN_REFERENCE` issue）。
- **索引**：编译时生成按需求编号、模块、路径/符号、问题码的排序键与分片索引；静态前端只做查表、过滤、分页，不在浏览器里重算规则。搜索输入仅作字符串匹配，不发送到任何地方。
- **差异查询**：对两个不可变包 `A → B` 展示需求新增/移除/变号候选、声明新增/消失、新缺口/已消缺口、新孤立/已消孤立、问题变化；每个变化带两侧证据引用。它是派生报告，不能反向修改任一包。

---

## 6. 更新策略与权威边界

### 6.1 权威矩阵

| 事实/问题 | 唯一权威 | TraceWeave 的行为 | 冲突/缺失时 |
|---|---|---|---|
| 有哪些 LLR、编号/标题/正文、属于哪个模块/基线 | 指定的 `doorsSnapshot`（源头 DOORS） | 原样读入并记录来源；不自行增删或生成需求 | 缺字段→问题；重复编号→歧义/问题；范围外→不计分母。 |
| 源码在哪个提交、哪个文件/符号/行、文档绑定 | 指定 commit 的代码树 + 该次 `codeSnapshot`（Doxygen XML 与原文对账） | 使用该快照的绑定结果与原始标注文本；不编辑源码 | Doxygen 告警/绑定分歧/脏工作区→问题，不猜绑定。 |
| 作者写了哪个 `@satisfies` 指向哪个编号 | 提交中原始文档注释的逐字文本（由源码扫描保存，Doxygen 解析绑定） | 记录原文与位置；把它当声明线索 | 格式错误/无法绑定→问题；不改写、不推断意图。 |
| “这条声明有效对应到范围内某 LLR”的判定 | TraceWeave 引擎按版本化规则派生 | 确定性计算、可重算、可解释 | 未知/歧义/范围外→孤立或问题；不模糊匹配。 |
| 代码是否满足 LLR、验证是否充分、能否取证 | 组织的人、评审、验证过程与局方；不在 TraceWeave 数据模型中 | **不计算、不输出、不暗示** | 若有人把声明当验证，UI/报告/培训共同纠偏。 |
| HLR 分解、DOORS 内部链接、测试关系 | v1 范围外；未来各自权威（DOORS links 导出、测试管理系统/CI 独立来源） | v1 不读取、不汇总、不计算 | 不可从 `@satisfies` 推导。 |

### 6.2 更新节奏与配对

| 触发 | 需求快照 | 代码快照 | 典型产物/标签 |
|---|---|---|---|
| 日常开发/夜间 CI（可选） | 最近一次批准的 DOORS 导出（工作态） | 主干/集成分支某提交 | 工作态预览包；显式标 `working`，非基线可用。 |
| 里程碑/评审冻结（推荐主节奏） | 关闭的 DOORS 基线集/模块基线导出的具名快照 | 对应里程碑标签的干净构建提交 | 基线配对包；作为评审/审计主要引用对象。 |
| 仅需求变更或仅代码变更 | 新快照 | 沿用指定旧代码快照或等待下一次配对 | 允许生成“单边更新预览”，但必须显著标配对时间与两侧来源；不得称同步完成。 |
| 紧急修复/事故调查 | 指定历史快照（若仍可导出/已归档） | 指定历史提交重跑或已归档代码快照 | 重放包；归档缺失如实列为限制，不伪造。 |

**配对是显式输入，不是数据库连接。** 一个 bundle manifest 固定写清需求快照 ID、代码快照 ID、规则集/配置版本、引擎版本、生成时间。UI 每页显示：DOORS 快照（基线名/工作态、捕获时间）、代码提交（短哈希、时间、是否干净）、bundleId、`generatedAt`、`demo` 标志。发布策略要求基线包只由具名基线与干净提交配对；工作态或原型调试包必须在产物和 UI 上显式标记。

### 6.3 时间与版本对齐

- **对齐单位是“包”而非时钟。** 不要求 DOORS 工作站与 CI 机器时钟同步；两侧捕获时间原样记录，时钟偏差是展示信息。判断两份输入是否属于同一评审点由显式配对/发布记录决定。
- **滞后可见。** 页面与审计报告同时显示两侧快照的时间与标识；“最新代码 vs 上次需求快照”不等于需求已更新。没有自动“已同步/未过期”的结论；可显示“距捕获已 N 天”等中性信息。
- **不自动取最新。** 不允许前端或触发器把最新 DOORS 快照与最新代码快照临时拼成未发布包。`latest` 只是指向某个已验收 bundle 的便利指针，报告永远引用不可变 ID。
- **版本化一切影响结果的规则**：Engine、schema、Doxygen 版本与 Doxyfile、DXL 导出器、范围/归一规则、标注语法配置。`sources`/`tool`/manifest 必须能重建出“谁在什么版本下得到这个结果”；升级 Doxygen/规则后重算出的差异作为新包发布，不覆盖旧包。
- **基线快照可用性待验证。** IBM 9.7 系文档可见 DXL 面向 Module 的基线函数和 Baseline Sets 相关能力，且基线集关闭时记录其中模块及当时链接；但 8.3/9.2 的客户端/服务端是否允许本方案的只读脚本打开并导出指定基线、需要何种权限与耗时，必须真实环境 smoke test。参考模板按 `module -> moduleVersion(modRef, baseline(...)) -> load(mv, false)` 只读加载并取 `versionString(moduleVersion(m))`；若基线不存在/无权限/旧版 API 不可用必须失败，**不得回退到当前工作版冒充基线**。若现场只能从当前视图导出，则“基线包”必须由管理员在批准时点导出并妥善归档，不能假装可从任意旧基线回读；`CURRENT` 导出带工作态水印/标签，不进入批准基线集合。

### 6.4 冲突处理原则

1. **保留原始证据**：原文编号、原始字段、两部分解析结果、哈希、告警均入包；派生归一值另存，不覆盖原文。
2. **确定性规则 + 失败闭环**：同一规则版本下相同输入结果相同；任何无法确定的情况成为 `issue`/`orphan`，不是“best effort 关联”。
3. **不做隐式优先级**：需求侧不改写代码声明；代码侧不改写需求编号；两者冲突只呈现。需要人工裁决的去 DOORS 或代码评审流程，回来后产生新快照/新包。
4. **不删不利数字**：排除范围、无法解析的标注、范围外引用、被阻断发布的原因都留痕并在报告口径中说明；只有经版本化范围规则排除且被标注为范围外的对象才不进入分母。

---

## 7. 非功能架构

| 属性 | 设计选择 | 验证方式 / 边界 |
|---|---|---|
| **离线** | Engine 运行时纯 Python 标准库、不导入网络客户端、不解析远程 URL；静态前端零外部资源、零遥测、零在线更新/字体/CDN；构建产物自带全部资源；允许通过文件/目录交接。 | 隔离断网机端到端演示；静态检查禁用的导入/URL；浏览器网络面板/抓包断言无外联；从零安装文档走查。 |
| **安全与数据保护** | DOORS 只读、最小权限、专用账户/批准方式；不把密码/token 写入配置样例或产物；需求/源码字段按最小必要导出；`codeContents` 默认仅在演示批准开启，真实环境按数据分类决定省略或使用受控片段；产物库继承只读权限与备份制度；把输入当不可信文本处理（转义、不用 `innerHTML` 注入原始字段、严格 CSP、无远程脚本、禁用内联事件）；归档解包拒绝绝对路径/`..`/符号链接逃逸；依赖/许可清单。 | 权限评审、秘密扫描、XSS/路径穿越负例测试、CSP 与断网验证；无签名的 SHA-256 用于完整性，不冒充抗抵赖；如组织要求发布签名/审批由既有 PKI/流程承担。 |
| **可复现与可审计** | 规范 JSON、稳定排序、内容寻址 ID；核心模型不含墙上时钟/绝对路径等易变值（`generatedAt` 单列）；输入 + 工具版本 + 规则版本确定 → 核心产物逐字节一致；`verify` 重算；manifest 记录每个输出哈希；保留生成日志（输入校验、计数、告警、耗时）与配置摘要；版本化 schema 与迁移策略测试。 | 同输入两次构建比较哈希（除注明的时间字段）；篡改输入/输出负例被 `verify` 拒绝；审计包可独立打开并显示完整 provenance；用历史 demo 回归。 |
| **规模/性能** | 首版**全量重算**，不做增量状态机（减少错算风险）。Engine 用流式 XML/逐行扫描，避免把巨大中间结构反复放大；模型只保留界面上可解释的粒度。前端预计算排序键与分片索引，列表虚拟化/分页，按需加载详情与 `codeContents`。 | 设计目标（**非已测指标**）：试点范围内 10^4 量级 LLR、10^5 量级标注/位置、普通办公机内存/分钟级构建可用；实际以试点测量。超越目标再评估分片存储/外部排序，不提前引入数据库依赖。 |
| **可用性与审阅体验** | “现代、美观、克制、Quiet Precision”：最终旗舰采用浅色高对比工作台（`studio/**` R4 四视图 → rc1 五导航含旧需求全景 → **rc2 当前**五导航：总览/追溯工作台/覆盖与缺口/证据报告/**聚焦追溯**+导入项目），深色仅代码工作表面，**首版不提供全站深色主题切换**；高信息密度但不拥挤、清晰层级与留白；打印/审计用高对比浅色；“已声明锚点/缺口/孤立/问题”图标+文字+颜色多通道编码，不只靠颜色；总览关键数字全部可下钻；详情同时展示双向关联与 provenance；键盘导航、响应式与打印样式；系统字体栈，不远程加载。功能备选 `web/**` 保留独立验证链路。 | 已跑真实 Chromium QA：R4 studio 121/121、rc1 247/247、**rc2 当前 276/276**（generatedAt 2026-12-17T08:41:30.742Z），web 30/30（自动断言，不等同完整 WCAG/Lighthouse 或真实用户研究；rc2 仅无头Chromium/6k 合成，Safari 真实复测未形成结论）；与需求工程师/QA/局方预审代表任务走查、无障碍/打印检查仍在试点/生产评审推进。 |
| **可移植与可维护** | Engine 为纯标准库 Python，单目录/zipapp 和 wheel 任选离线分发；前端为纯静态文件，无运行时 Node 构建需求（若用构建工具，仅开发机、产物入包）；I/O 适配层隔离 DXL/CI 差异；schema 版本化并有迁移/拒绝策略；小核心、清晰错误码、确定性 golden 测试。 | 在隔离 Windows/Linux 目标各做一次安装运行（具体版本以试点环境为准）；无网环境能按文档从原始输入生成 demo 包；升级回归套件通过。 |
| **可用性与降级** | 静态产物可多副本只读托管；新包失败不覆盖旧包，指针回退即可；导出失败只影响新一轮更新，不影响开发或已发布审阅；包存储建议保留审计周期内所有发布包。 | 失败注入（坏哈希、缺文件、Doxygen 失败、DOORS 导出中断）应阻断发布且不影响已有包；回退演练。 |

### 7.1 关键非功能取舍说明

- **不做增量更新**：增量会引入“上版孤儿这版变有效”“改号继承”等复杂状态与错误风险。首版全量重算足够简单、可验证；差异报告是在两个完整包之间计算，不改变包内事实。
- **不引入数据库/搜索服务/向量索引**：隔离内网多一个服务就多一个审批、部署、故障点。静态分片 + 确定性精确匹配契合规模与审计；模糊/语义检索不是本阶段目标，且容易制造错误关联。
- **不在产物里默认复制完整源码**：Demo 为离线展示与可点击 token 方便而带 `codeContents`，这是演示便利性；真实环境源码可能受控，默认方案支持仅存位置/哈希与批准片段，Web 通过路径/行号和受控片段展示。若不允许片段，界面仍可用位置+原始标注文本完成追溯。
- **质量门槛前置**：完整性校验、核心不变量、重复 ID、对账分歧在发布前由 Engine/CI 机械检查；美观的前端不能掩盖坏数据。

---

## 8. 分期路线图与退出标准

> “0–2 天/2–6 周”是目标时间盒；**截至 2026-12-17，阶段 0 已交付终态，阶段 1 真实环境试点仍未完成**。退出标准是客观检查项；任何真实 DOORS 结论都需现场验证后写入试点记录。

### 8.1 阶段 0：0–2 天合成 ADM 端到端演示

**目标**：用最薄但真实的“离线编译器 + 只读产物 + 静态 Web”跑通闭环，证明交互与证据链值得继续。

**交付终态（R4 冻结，2026-12-17）**：engine **299 stdlib tests OK**（原 v1 117 + 红队回归 23 + GTest 可选域 159）；合成 ADM 与 `expected-trace.json` 差异 0，固定断言 12/10/2(008,009)/14/1/15/83.3，最终模型 SHA-256 `524f4012…716e39`、`generatedAt 2026-12-17T04:53:14Z`；独立红队最终 R4 核心验收范围通过、RT-01..08 全 Closed（R1 曾现 HIGH 语句误锚等并修复复测，详见 §10 风险/`00` §7.2），报告 SHA `30c5fb12c…f634d`。界面：`studio/**` R4 四视图独立 QA 121/121（其后 rc1 最终为五导航+导入项目 **247/247**，见下）；`web/**` 功能基线 **30/30**；`vscode-extension/**` 可安装 VSIX 实际 VS Code CLI 安装成功、unit 24/24、integration 18/18（只读 canonical 模型）。`bridges/doxygen_xml/**` 27 tests、真实 Doxygen 1.18.0 重跑 ADM native 13 valid vs direct 14（丢 `SSY-LLR-011` 一条边），但主 engine `verify` 对桥模型仍 rc1、待适配 profile，**不是主流水线已接通**。DO-330 材料包 `docs/qualification/**` 最终回填：13 Markdown + 1 自检脚本（另有 CSV/examples），**44 条唯一需求**，`DEV_CANDIDATE_PASS 21 + DEV_VERIFIED_REDTEAM_CLOSED 7 = 28` 开发候选、`PARTIAL_DEV_ONLY 5`、`NOT_VERIFIED 7`、`NOT_IMPLEMENTED 4`、`FAIL_OPEN 0`，自检 exit0；全部 DRAFT/TEMPLATE，**未获正式资格/TQL**。真实 DOORS 仍未连接。

**R4 后新增工作流（rc1 引入、rc2 当前首选沿用；不改变 R4 冻结事实、不构成工具资格扩展）**：**当前首选** `ssy-traceweave-0.1.0-rc2`（`builtAtUtc 2026-12-17T08:56:45Z`，`final-frozen-deliverable`、`current:true`、`deliverable:true`；zip **49,775,340 B** SHA-256 `e88e72af3e9202a427ee327fa18543bd5728cc8b789d426f44dfb2cebe68e8fb`、tar.gz **49,337,779 B** SHA-256 `38687524b3ce313e9e9153b66f93f0d2f96314892d17ae59c6a08827de298fe0`；包内指南 **1,411,699 B** SHA-256 `f6f8e42782a94cafff70b39ecb59ba503aaba674711f36c1c8597d381bcaef32`；`current rc2, supersedes rc1 for new trials`）与**历史冻结仍可下载** `ssy-traceweave-0.1.0-rc1`（`builtAtUtc 2026-12-17T08:19:38Z`，immutable、`current:false`；zip 48,518,411 B SHA-256 `756347d0aed7a6ca9935b4462f888a99b0b5169fbb979a13878e9e9f617d42e2`、tar.gz 48,096,062 B SHA-256 `3373aa480c830c869e3246eee178ab3a9f9b3fd712dfae3dc39b307b918bb508`、指南 1,375,862 B SHA-256 `ab8685a45abf732609ce36347faba1a3d870c0f73951212c77dc4c82e2261bdd`，历史快照见 `release/history/rc1/README.md`）见 [`release/LATEST.json`](../../release/LATEST.json) 与 [`release/README.md`](../../release/README.md)。两包均打包同一 R4 冻结引擎/模型（299 tests、`524f4012…` 不变）与下列候选增量；**不改变 R4 冻结事实/红队结论，不构成 DO-330 资格基线或范围扩展，全部仍 DRAFT/原型/候选、未鉴定**。rc2 已定稿冻结、后续修改另起 rc3+，不得重打 rc1/rc2。

| 增量能力（R4 后） | 已交付/实测 | 边界（全部仍 DRAFT/原型/候选、未鉴定） |
|---|---|---|
| CMake 项目导入 `project_import/**`（提案 06） | **26 tests**：真实 CMake configure/File API 按 preset 选 targets 与纳入/排除源码，隔离 stage 调冻结 engine 生成证据 | 仅 macOS + CMake4.3.3 + Ninja1.13.2 合成 ADM；未验证 Windows/其它生成器/真实项目；不替代正式 build evidence |
| DOORS 交接 `onboarding/**`（提案 06） | **29 tests**：四类对账分流；只对人工判定的“真新增候选”导出待回填候选补录建议（`PROPOSED_NOT_APPROVED`，默认零候选） | 不向 DOORS 写入/自动审批，不是可导入 DOORS 文件；未知引用必须人工判定；无真实 DOORS 对接 |
| 三层需求/层级 `hierarchy/**` | **78 tests**：R4 base + 只读 `hierarchy` overlay，合成 **TOP 4 / HLR 8 / LLR 12（24 节点、3 层、25 links）**；links 仅受控 trace-links 导出，base LLR/@satisfies/统计不改 | `hierarchy/` 自带样例为 24 节点合成演示（不当作全量铺图）；rc2 的 **6,000 条合成需求**规模由独立 `scale_lab`+「聚焦追溯」验证（QA S 32/32，非真实项目/SLA）；不按相似自动补边；未连真实 DOORS links；非资格范围扩展 |
| DOORS 同步原型 `doors_sync/**`（提案 08） | **48 tests**：异步 `queue/` 请求（立即/定时）→导出代理 `inbox/`→watcher 验哈希/CSV/全模块→`verified/staged`→人工 `activate` 才 active | 仅合成协议层；`doors_sync/windows/**`/PowerShell/任务计划/`doors.exe -batch` 为 `TEMPLATE_UNVERIFIED`，真实 Windows/DOORS 未实机；非实时直连/来源认证；`CURRENT` 仅 working-preview；Safari rc2 真实复测未形成结论 |
| rc2 当前集成与继承验收 | rc2 旗舰 dist **1,071,054 B** SHA-256 `bea3892d5ad3aa6b9e337a0427d4c5622c8477796026d6f7a110411e6ed07172`、QA **276/276**（generatedAt 2026-12-17T08:41:30.742Z；legacy 121 + 新/改写155）、浏览器冒烟 **17/17**、干净解压自检 **9/9 套件 590 通过 + 1 项环境相关 SKIP、0 失败**；第五导航改 **「聚焦追溯」**（检索优先+局部证据链/分页，撤下旧四列全景）；6k 合成（600 TOP/1800 HLR/3600 LLR、14,559 links、5,208 代码位置）QA S 32/32，参考 boot477/search15/hubSelect22/DOM603 同 dist（指南首次run474/29/31，非 SLA；6k 大夹具不随包，demo dist 仍 24 条）；`doors` 套件 **44 tests**（R4时25，仍合成/静态，非实机） | 自动/6k 合成基准/试用不等同完整 WCAG、真实用户研究、真实项目 SLA 或适航证据；[用户试用报告](../usability/user-trial-report.md) 431 行为 **rc1 历史**（Safari 打印 Partially Fixed 等），不能当作 rc2 已验证；新功能不纳入 R4 红队/DO-330 资格结论。rc1 历史 QA247、浏览器 15/15 保留，不删除不覆盖。 |

**范围**

- 合成 ADM 工程「ADM 大气数据监控器（合成演示）」fixtures：基线 `ADM-SYNTHETIC-1.0`、模块 `SSY_LowLevelRequirements@C.3`、C11 源码与 Doxygen 风格注释；固定 12 条 LLR、覆盖 10 条（`SSY-LLR-008` 看门狗与 `SSY-LLR-009` CRC 为 2 条缺口）、14 个有效标签取值位置（按契约计，含单标签多 ID 逗号行与同一块多行独立标签）、1 个孤立引用 `SSY-LLR-099`（`adm_fault_count_clear`）、`totalAnnotations 15`、`coveragePct 83.3`。包含标题/中文文本/模块与绝对号等演示字段；全部名称与数字显式标“合成/演示”，不含真实项目内容，期望值以 `examples/air-data-monitor/expected-trace.json` 为准。
- 固定契约的 `trace-model.json`（含 `sources`、`tool`、`generatedAt`、显式演示构建的 `demo: true`、经批准演示 profile 的 `codeContents`）；固定 golden 预期与重算校验。
- Engine CLI 最小闭环：校验输入→关联/分类→统计→产出 canonical model、静态索引、最小审计导出（自包含 HTML/CSV/JSON 或合理子集）。输入侧可用合成 `doorsSnapshot`/`codeSnapshot` 与明确标注的测试夹具模拟，不写“已解析 DXL/真实 Doxygen”的结论。
- 静态 Web（纯静态、无外部资源）：总览六项关键数字（12/10/2/14/1/15 与 83.3% 声明覆盖口径）、需求→代码位置下钻（`codeContents` 中可点击 SSY token）、代码位置→需求、缺口/孤立/问题/溯源面板；每页 `demo` 横幅与“非验证覆盖/非合规结论”声明；无外部请求。
- VS Code 薄壳已交付为可安装 VSIX（只读同一 canonical 模型、不连 DOORS/不重算规则）；审计导出样式/自包含 HTML 已交付（仍是可选消费端，不影响引擎验收）。
- **与代码侧微验证并列而不混淆**：doxygen-trace 已用独立合成 5 条 LLR 实验（`doxygen/lab-require/`）实测 Doxygen 1.18.0 原生 + 自动生成 `.dox` 闭环（5 条入清单、1 条 satisfiedby、4 条缺口、告警 0；macOS arm64），生成器 12 个离线测试通过。它证明该技术路线在合成输入上可行，**不接入 ADM 原型固定 12/10/2/14/1/15 数值**（ADM 的逗号多 ID 由 TraceWeave 解析契约处理，原生 Doxygen 不支持，见 3.3），更不等于真实 DOORS/目标平台验证。

**退出标准**

1. 在隔离断网环境按文档从原始夹具重跑 Engine、校验、打开 Web 全流程成功；浏览器网络记录无外部请求；无 CDN/遥测。
2. 固定演示断言全部硬校验通过：`12/10/2/14/1/15/83.3`，明细数与汇总数一致，缺口/孤立/有效位置集合与 golden 一致；篡改输入或模型时 `verify`/校验失败。
3. 两个独立重跑得到相同核心模型哈希（或明确只排除 `generatedAt` 的哈希字段，报告不留歧义）；包内 `demo: true` 且 UI 常驻合成演示标志。
4. 利益方能在演示中不靠开发者口述完成：找到某 LLR 的全部代码位置；从代码 token 返回 LLR；说出为何某条是缺口、某条是孤立；指出溯源信息。
5. 演示材料明确写：**合成数据；真实 DOORS 8.3/9.2 未连接验证；`@satisfies` 非验证证明**。不以演示数字对外称现场覆盖。

### 8.2 阶段 1：2–6 周真实环境最小试点

**目标**：用真实 DOORS 8.3/9.2、真实仓库与真实 Doxygen 替换合成输入，验证或推翻架构假设，形成是否生产化的证据。

**工作流**

1. **第 1 周发现与冒烟**：核对 DOORS 实际版本/补丁/客户端-服务端拓扑；LLR 所在模块/基线集、定制字段名/类型/取值、范围判定；用测试/非生产模块验证只读 DXL 能否按绝对号/identifier 读取并导出目标字段、编码是否保真、基线能否打开导出、权限/耗时/是否需客户端批处理；逐项验证参考模板的 DXL API、动态属性、BOM 写入、`-batch` 与基线加载；记录 DXL 安全策略（IBM 9.3+ 才在官方文档中有 DXL security 控制；8.3/9.2 不得假设有同等内建控制，靠 OS ACL/专用低权限账户/受控分发）。同时核对真实 Doxygen 版本/语言范围、目标 OS 官方二进制与哈希、`@satisfies` 实际语法与是否存在逗号/空格多 ID；若组织批准，在目标 CI 复测 Doxygen 1.18.0 原生+生成目录闭环，否则明确降级模式与局限。
2. **第 2–3 周 真实适配**：完成现场化只读 DXL 导出器、外部包装器与打包校验；CI 侧 Doxygen（按实测模式）与原文扫描生产者；1.18 原生路径接入“同一快照生成只读 `.dox` → 校验哈希 → 纳入 INPUT → WARN_AS_ERROR 门禁”；Engine 读取真实输入（不改变核心规则）；把试点项目范围配置、归一规则、语法配置、`extractorMode` 版本化。若现场只支持最保守导出/旧 Doxygen，缩减到可运行子集并明确局限，不伪装能力。
3. **第 4 周 基线包与人工核对**：选一个实际里程碑/基线或明确工作态，生成一份真实包。需求/QA 抽样核对 LLR 清单、编号、位置/符号、所有缺口与孤立；与手工检索对照，记录差异根因。测量规模/耗时/体积，评估 UI 可用性并修正高优先问题。
4. **第 5–6 周 评审与生产化决策**：安全/权限/数据分类评审；发布回退与重算演练；形成试点报告、已知限制、生产化清单与 go/no-go；若关键真实环境仍不可得，扩展时间盒但不得以合成结果冒充通过。

**退出标准（建议作为 pilot gate）**

- 在真实环境完成至少一次只读 DXL 导出，**无任何 DOORS 写入**（操作前后核对/管理员确认/审计记录）；权限符合现场政策，遇到不支持的版本/基线能力有记录与替代路径。
- 真实 Doxygen 在钉住版本/配置下（含目标 OS 复测、实际 `extractorMode` 说明）产出 codeSnapshot，Engine 对其真实仓库可生成完整包；对人工核对样本，LLR 清单与代码位置/关联/缺口/孤立分类**无未解释的差异**（差异均有 issue/根因/结论，样本量由 QA 认可并记录）。若启用自动需求目录：已核对“生成声明数 == 范围 LLR 数”、快照/目录/哈希绑定、`WARN_AS_ERROR=YES` 实际 rc/日志；生成器已用真实导出负例验证（坏 ID/重复/空范围/注入样式字符不产生坏目录）。
- 至少一份真实基线配对包完整走通：校验、生成、verify、只读托管、双向查询、审计导出、重算哈希一致；全流程无外部网络依赖。
- 数据质量门、失败注入（坏哈希/缺文件/Doxygen 失败/导出中断）与回退演练通过；规模耗时目标被实际测量并记录。
- 发布包/UI 措辞经 QA/局方预审代表检查，明确是声明式追溯辅助而非验证证据/符合性结论；确定 `codeContents` 在真实项目允许的形态（省略、片段或受控全文）。
- 试点报告据实写明已验证/未验证/开放问题，形成“可进入生产化/需修订/不适用”的明确建议。

### 8.3 阶段 2：生产化（试点通过后按组织计划）

**范围**

- 固化工具自身的配置管理、版本化、发布说明与升级/回退；schema 冻结/兼容策略与迁移测试。
- 加固安装与运行：离线分发包校验/签名（若需要）、许可证与依赖清单、安全扫描、日志与产物留存策略、管理员/操作员/审阅者指南与培训；建立服务负责人、发布节奏、备份与恢复。
- 真实数据治理：DOORS 导出频率与责任人、基线与代码标签配对流程、编号规则治理（重复/改号）、异常 triage 路径；将缺口/孤立处理接入组织既有评审/问题流程（TraceWeave 只提供只读线索，不自动派单也可由流程完成）。
- 性能与容量按实测优化；如确需增量或更大分片，先有基准与正确性回归，保持核心模型口径不变。
- 局方/质量工具资质判定：向申请人/QA/局方提交预期用途、输入输出、人工复核点、已知限制与使用指南，由组织决定是否以及如何做工具资格确认/独立验证；在判定前维持“辅助索引，不替代验证活动、不产生符合性结论”的定位。

**生产化退出标准**

1. 经组织批准的生产部署与支持模型存在：安装包/哈希、配置基线、操作手册、培训记录、事件响应与版本升级流程齐全。
2. 生产规模下性能、可用性、备份恢复、回退与完整性演练达标；真实项目至少一个完整发布周期的连续包可重现并被审阅。
3. 安全/数据分类/权限评审通过；`codeContents`/片段策略按现场批准执行；审计包能在隔离环境独立打开并重算。
4. QA/局方对预期用途、措辞与限制签字认可；工具资质判定按组织结论落实或不适用理由留档。
5. 运维有明确发布节奏与 owner，旧包保留可追溯；输入源变更（DOORS 升级、Doxygen 升级、规则更新）有影响评估和重验证流程。

---

## 9. 验证/测试追溯扩展：与实现声明分域、分边、分指标

> 定位：用户确认要纳入 Google Test 与 LLR 的测试追溯，因此平台把“验证关系”作为独立域。本节给出架构契约，不改变第 1–8 节 v1 的 LLR↔代码口径。**交付终态**：该域已作为 **engine 可选增量**实现并实测（`import-gtest`/`report-gtest`/`verify`/`export-* --include-tests`，可选 `tests`/`testCases`/`testRuns` 与 `stats.tests`，**159 个 GTest 域测试**，总 **299**；真实四份 GTest 1.18.0 XML/manifest/注册清单与 `engine/build/gtest-demo/`）。上游独立研究原型 `research/gtest/prototype/tw_gtest.py`（纯标准库）**28 个 unittest 通过**（恢复核验修复两处缺陷并复测：manifest `filter` 与命令 `--gtest_filter` 一致、scan 含 error issue 时 CLI 返回 1），其真实 GoogleTest v1.18.0（2026-08-10 release）编译运行与 Doxygen 1.18.0 `@verifies` probe 仍为实测依据。**已实现**：严格 XML 导入/注册清单对账/六态投影/`(binarySha256, fullName)` 联接/引擎 verify/附加导出。**所有 `@verifies` 关系仍为 `candidate-unapproved` 候选声明；未接 Web/Studio 测试视图、真实 CI/目标 Windows、DOORS 测试模块、批准评审工作流、CI 签名、重试/新鲜度/TTL 治理、GTest JSON/JUnit/CTest/Bazel、执行测试、`verificationCases` 收集（恒空 `not_collected`）与 `coverageRuns`。**执行结果仅执行事实，不是“已验证”；不构成工具批准。详见 [`05-test-traceability.md`](05-test-traceability.md)、`engine/README.md` §11、`research/gtest/README.md`。

### 9.1 两条关系必须分开：实现声明 ≠ 验证证据

| 关系 | 典型人工声明/来源 | 两端 | 能说明什么 | **不能**自动推出 |
|---|---|---|---|---|
| **实现关系**（v1 核心） | 代码文档注释的 `@satisfies LLR-ID` | LLR ↔ `codeLocations` 代码位置 | 作者声明此代码位置实现/承载该 LLR（人工线索） | 实现正确、测试存在、测试通过、验证充分 |
| **验证关系**（本节扩展） | Doxygen 1.18.0 原生识别的 `@verifies <requirement-id> [(short description)]`（实测放在 `TEST`/`TEST_F`/`TEST_P` 宏前可从 XML 得到 `<verifies><requirement refid="内部id">`），或经评审的受控映射/DOORS 测试模块关联；映射须受评审，不是有标签即批准 | LLR ↔ 受评审的测试用例/测试代码/测试规程 | 评审者声明某（组）测试旨在验证该 LLR（人工/受控线索） | 测试通过、预期结果正确、oracle 充分、验证完整、独立或满足结构覆盖目标 |
| **执行证据**（本节扩展） | 受控 CI 产生并与测试代码、二进制、配置绑定的 GTest XML/日志/哈希 | 某次运行 ↔ 每个测试实例的通过/失败/跳过等结果 | 在记录的环境与构建下，测试二进制报告的断言结果 | 需求正确实现、预期结果正确、覆盖所有场景、未来/其它配置同样通过 |
| **覆盖度量证据**（可选 `coverageRuns`） | 经批准的结构覆盖工具产出并受控导入的原始结果 | 代码/测试范围 ↔ 语句/分支/条件等度量 | 特定工具在特定版本/配置/范围报告的覆盖数据 | 需求验证充分、测试质量高；与“有 LLR 代码声明”的百分比不是同一指标 |

**硬规则：**

- `@satisfies` 只用于实现关系，**不得同时拿来充当测试验证 LLR 的证据**；`@verifies` 等验证标注也不得写入 `codeLocations` 或改变 v1 的 covered/gaps 数字。
- 平台不把实现声明覆盖率、验证关联覆盖率、执行通过率、结构覆盖率合成一个“总覆盖率/可信度分数”。界面和报告分栏、分母写明、各自口径脚注写明。
- 仅有“测试通过”只算**某次运行的执行证据**。它不自动等于该 LLR 已被充分验证；验证是否充分由人按批准的验证策略、预期结果、评审与局方要求判断。
- “未收集测试数据” ≠ “没有测试”；“测试未映射到 LLR” ≠ “该需求无测试”；“跳过/禁用/未运行” ≠ “通过”；“测试失败” ≠ “需求不满足”。每类分别显示，不合并成二元好坏。

### 9.2 对象与向后兼容增量 `tests` / `testRuns`（可选 `coverageRuns`）

在 **v1 顶层契约之外**以可选、向后兼容的方式增量扩展（建议 minor schema 版本演进；旧消费者忽略可选键仍能正确读取 v1 字段；**缺键表示“未接入/未收集”，不得渲染成 0 或 100%**）：

| 可选顶层键 | 概念内容 | 身份与来源要求 |
|---|---|---|
| **`tests`**（engine 可选域已实现，`traceweave/v1` 可选键） | `tests` 保存 GTest 源层模板/注解与收集元数据/派生投影（研究原型扫 8 模板、7 有标注；engine 扫描 `@verifies`/`\verifies` 文档注释到 `TEST`/`TEST_F`/`TEST_P` 模板，有候选/孤儿/malformed 诊断）；**`testCases`** 保存从实际测试二进制 `--gtest_list_tests` 注册清单得到的精确运行实例（参数化展开后的 `fullName`、`binarySha256`）及模板映射；`tests.verificationCases` 为受控稳定验证用例提案（`verificationCaseId`），当前 engine 恒 `[]` + `collection.verificationCases="not_collected"`，**不得当“无已批准用例”**。验证关系声明挂到模板或精确实例，经评审后生效。 | 验证关系来源可为 Doxygen 1.18 `@verifies` XML + 原文扫描/受控审阅映射；**只用 `@verifies` 标签存在不等于批准，当前全部 `candidate-unapproved`**。实测 LLR 投影（合成夹具）：003 all_passed、004 all_passed、005 failed、006 incomplete、007 all_passed、008 no_tests，证明“未注册/被过滤不能当通过”。 |
| **`testRuns`** | 每次受控运行的执行证据：`runId`、测试代码 commit、测试二进制 SHA-256（join 必要键）、运行配置/环境、runner 版本、开始结束时间、原始 GTest XML/日志定位与 SHA-256、逐测试实例 `outcome` 六态 **passed / failed / skipped / disabled / notrun / error**、时长、可选重试/重复运行元数据。 | **join 键必须是 `(binarySha256, fullName)`，不能只用裸 `Suite.Name`（跨二进制可重名）**。运行必须由 CI 绑定到实际二进制/配置；注册清单为期望集，XML 中不存在的已注册实例标 `notrun`，过滤掉的根本不在 XML 里不能当 passed；一 LLR 的状态是执行证据汇总（如 all_passed/failed/incomplete/no_tests），**不叫 verified**。 |
| **`coverageRuns`**（可选，v2 以后按需） | 经批准的结构覆盖工具（如组织已有的 gcov/lcov 类流程）的原始报告摘要、工具/版本/配置/范围、代码提交、与 `testRuns` 的关联（若可得）、度量结果与哈希 | 仅作为独立覆盖证据域呈现；工具类型/资质、覆盖目标（语句/分支/条件等）及与验证策略的关系由组织定义。没有受控原始报告就不显示数字；不与 LLR 声明覆盖率混算。 |

**兼容与隔离约束**

- v1 `requirements`、`codeLocations`、`gaps`、`orphans`、`issues`、`stats` 等字段含义不变；测试数据放在独立可选键与对应独立索引/视图。`sources` 可增加测试规格快照、测试运行快照等角色，`tool`/manifest 记录测试适配器版本与模式。未经批准的实验性键不进入发布模型。
- `tests`/`testRuns` 的存在是**全量或明确标记收集范围/收集状态**：若只收集部分测试或部分 LLR，报告中必须显示覆盖率口径与未收集范围，不能默认为空即没有测试。`demo` 标志仍适用：合成测试演示数据只能 `demo: true`，真实运行结果不得伪装成演示，反之演示不得当作真实执行证据。
- **gtest-trace 实测的 GTest XML 边界（GoogleTest v1.18.0，本机真实编译运行）**：正常运行 XML 的 9 条中 passed 6 / failed 1 / skipped 1 / disabled 1；**failed 条目的 `status="run" result="completed"`，必须检查 `<failure>` 子元素，不能看 status/result 当通过**；`GTEST_SKIP()` 为 `status="run" result="skipped"` + `<skipped>`；`DISABLED_` 为 `status="notrun" result="suppressed"` 且 timestamp=1970、根 `disabled=1`；加 `--gtest_also_run_disabled_tests` 后 disabled 项 `status="run" result="completed"` 真通过但根 `disabled` 仍=1；`TEST_P` 实例 `classname="BoundaryValues/ParamAltitude"`、`name="ClampHonorsBoundaries/Bound0"`、`value_param="0"`，模板注释适用全部实例；`--gtest_filter=AltitudeTest.*` 的 XML 只含 2 条（被滤掉者根本不在 XML，绝不能当 passed）；`--gtest_repeat=2` 控制台两次 Repeating 但 XML 仍只 1 条 testcase，不能靠合并 XML 重建重试。注册清单对照才是“未运行”判断依据；重试/多次运行/时效/交叉覆盖需另存运行元数据，研究原型未实现这些生产功能。
- **Doxygen 1.18.0 对 `@verifies` 的实测与身份限制**：命令页原生有 `\verifies <requirement-id> [(short description)]`；gtest-trace 实测 `/// @verifies SSY-LLR-003` 放在 `TEST/TEST_F/TEST_P` 前、未声明 `@requirement` 时 rc=0、有 9 个未知 requirement 告警（可用自动目录解决），XML 在 namespace 下生成 `<verifies><requirement refid="内部id">`。但 **Doxygen 把宏当伪函数**（`<memberdef kind="function"><name>TEST</name><argsstring>(AltitudeTest, StepWithinRange)</argsstring>`），不是 GTest 运行时全名、不能区分参数化实例；旧版仅能 ALIASES/原文扫描（未在本次验证）。因此 Doxygen 关系只作 LLR↔测试模板层的静态线索/符号定位，**平台运行时 join 仍用源码感知扫描 + 精确二进制注册清单**，不按 Doxygen 伪函数签名当运行身份。

### 9.3 验证关系的治理与分类（独立于实现追溯）

- 验证关联口径与实现声明口径分表：例如可按“LLR 有至少一条经评审验证关系”“LLR 无已评审验证关系（验证缺口）”“未评审候选关系”“验证关系指向未知 LLR（验证侧孤立）”“测试规格已关联但未找到对应测试代码/运行”等呈现。名称待 UX/QA 确认，原则是每个数字可下钻并说明分母；不得把“无验证关系”直接判为“未验证”（可能由分析/评审等其它方式验证，超出本工具）。
- 执行结果按 `testRunSnapshot` 单独呈现：每次运行的时间、commit、二进制哈希、配置、通过/失败/跳过/禁用/未运行计数与明细；需求—测试—运行链只在身份精确一致时展示。出现同一测试多次重试通过、仅运行部分测试、运行 commit 与当前测试快照不同、XML 被截断/工具报错 → 明确问题/状态，不能取“最后一次通过”自动覆盖失败。
- 若未来接入验证/评审状态或结构覆盖，同样各自独立域、各自权威；TraceWeave 输出索引与派生视图，不判断“验证充分”“满足 DO-178C”。

### 9.4 DOORS 测试模块与传统追溯链接的边界

- DOORS 现场可能用 formal modules 管理测试规格、测试用例、测试步骤、预期结果及测试追溯链接；也可能没有或结构不同。v1 **不读取、不推导、不纳入**任何测试模块或内部链接。扩展时使用**单独的、经批准的只读 `doorsTestSnapshot`**（指定测试模块/基线集/字段），与 LLR 需求快照分开版本、分开角色、可在不同时间捕获；不得把测试对象混进 `requirements` 的 LLR 分母。
- 若 DOORS 测试模块 links 与代码里的 `@verifies` 对同一 LLR↔测试给出不同说法：两者分别保留来源，进冲突/评审清单，不静默合并、不按优先级覆盖；哪一方是批准验证关系的权威由组织流程决定并在配置中记录。DOORS 链接若只是测试管理意图、未经评审，同样只能算声明，不等于验证结果。
- 测试证据链的权威分层：测试规程/用例/预期结果 → 经批准的 DOORS 测试规格或测试管理基线；测试代码及验证标注 → 代码提交；测试运行结果 → 受控 CI 的原始报告与构建绑定；覆盖数据 → 批准工具的原始报告。TraceWeave 仅关联并呈现，不写回 DOORS、不修改测试、不自动关闭评审项。

### 9.5 GTest 证据边界、工具资质与生成测试可控性

- **GTest 是测试框架，不是需求追溯或合规性引擎。** 它运行断言并报告结果，不理解 LLR/DOORS、没有原生 `@verifies` 标签语义；`@verifies` 是 Doxygen 1.18.0 的原生命令（经 1.18 实测，见上）还是项目受控标注/映射，取决于解析工具，但都不是 GTest 内置。GTest XML 是测试二进制的一种报告产物，不自动是可信验证证据；必须有 9.2 的来源、构建/配置绑定、原始文件哈希与留档。engine 可选域已实现上述严格导入/六态/注册对账/verify/附加导出，但未接 Web、真实 CI/DOORS、批准流、TTL/重试/交叉覆盖；研究原型自身仅 `TEST`/`TEST_F`/`TEST_P` 单文件扫描，二者均不等于生产验证体系或工具鉴定。
- **工具资质不由供应商/框架自证。** GTest 及 CI harness、结果转换器、覆盖工具、TraceWeave 的测试扩展是否、以何种程度需按组织质量体系/DO-178C 相关工具考量进行确认，取决于预期用途与使用方式，由申请人/QA/局方判定；综合方案据 gtest-trace 报告给出注意事项，但不在本文下符合性结论。用于“形成验证证据”的自动转换/汇总工具，应比只读检索辅助接受更严格的配置管理、独立验证与人工核对。
- **生成测试可控性。** 若使用模板、脚本或生成式 AI 辅助编写 GTest 测试或 `@verifies` 映射：生成物只是待评审草稿。必须由具备资格的人员按批准的流程评审/修改/纳入配置管理；pin 生成器/模型版本与参数（组织有要求时记录 provenance）、输入范围与可复现性，禁止自动提交、自动改需求、自动写 DOORS；不得让生成测试自动获得“经评审验证关系”状态，也不能因为“AI 生成且通过”就主张独立验证。由实现代码直接反推的测试可能复制同一误解、oracle 与实现同源；期望结果应来自受控的 LLR/测试规程，保持测试与被测实现的独立性与可审查性。若组织禁止生成式工具接触受控数据，则离线平台也不启用这类生成步骤。
- **证据卫生与最终实现边界。** 测试结果可被跳过、条件编译、随机性/环境、陈旧二进制、手工改 XML 影响：CI 必须从干净提交构建并钉住二进制/配置、保存原始报告及日志哈希；平台按实测 GTest XML 语义逐项解析 failure/skipped/disabled、查注册清单补 notrun、不把“XML 没有失败记录”当“全部通过”。engine 可选域已实现严格 XML/manifest 校验、注册清单对账、六态结果与 `(binarySha256, fullName)` join，并以 **159 个 GTest 域测试**（总 299）回归；上游研究原型 **28 tests 通过**（四份真实输出导入/报告；`python3 -m unittest discover -s research/gtest/tests`）保留可复跑。**未接 Web/Studio 测试视图、真实 CI/目标平台、DOORS 测试模块导入、批准评审流、CI 签名、TTL/重试/交叉覆盖治理、`coverageRuns`；不执行测试、不验证二进制/commit 真实来源，`all_passed` 只是某次报告的执行状态，不宣称完成需求验证或工具鉴定。** 字段与限制见 [`05-test-traceability.md`](05-test-traceability.md)、`engine/README.md` §11、`research/gtest/README.md`。

### 9.6 测试追溯视图、分期与退出方向

- **视图**：在现有“实现追溯”之外独立标签/分区：①验证关系矩阵（LLR ↔ 已评审验证声明 ↔ 测试规格/用例 ↔ 测试代码位置，可双向查、显示评审来源）；②执行结果（按运行批次：commit/二进制/配置/哈希、通过/失败/跳过/禁用/未运行等计数、逐测试明细、跨运行差异）；③（可选）覆盖报告摘要（工具/范围/口径分栏）。每条都显示数据来源角色、快照/运行 ID、生成器版本、证据哈希与口径脚注；页面固定声明“测试通过仅为该次运行证据，不自动等于需求验证充分或符合性结论”。实现视图的 `demo` 横幅与独立口径不得被测试视图复用为“验证通过”。
- **分期/接入边界**：v1 核心 LLR↔代码快照口径不变；测试追溯域已作为 engine 可选向后兼容增量实现（数据/CLI/Markdown 报告/附加导出），未改变任何 v1 covered/gaps/coveragePct。Web/Studio 测试视图、受控测试规格导入、批准评审工作流、真实 CI 集成、重试/新鲜度/TTL 与 `coverageRuns` 仍是后续独立工作，须经 QA/局方按用途评估；生成测试辅助不属于首版必需能力。推广到生产前继续用未知 LLR、重复/不一致映射、参数化匹配、跳过/禁用/失败/重试、陈旧运行、缺失/截断 XML、demo 与真实隔离等正反用例核对；研究/合成夹具成功不等于真实项目测试证据。

---

## 10. 风险、开放问题与待决策项

| ID | 风险/开放问题 | 影响 | 最便宜的早期验证 | 默认决策（待确认） |
|---|---|---|---|---|
| R1 | **真实 DOORS 版本与拓扑**：口述 8.3/9.2；补丁、服务端版本、客户端是否可自动化未明。IBM 在线文档现多为 9.6/9.7 系，API 概念可见不代表 8.3/9.2 完全一致。 | DXL 语法/函数、基线导出、编码、权限都可能与文档不同 | 试点第 1 周在真实（非生产优先）客户端用最小只读脚本导出指定模块对象、绝对号/identifier；记录版本与输出 | 不写死版本依赖；适配层与现场配置降级到实测子集；不可得则停在合成演示不冒充现场。 |
| R2 | **定制字段/编号规则**：LLR 编号所在属性名、类型、唯一性、前后空格、大小写、全半角、多值、范围如何识别（哪些模块/行是 LLR）。 | 匹配错误、分母错误、误报缺口/孤立 | 用真实模块抽样与字段元数据核对，需求/QA 给出范围与归一规则；做重复/异常统计 | 字段/范围/语法全部配置化、版本化，不硬编码；默认精确保守匹配；异常显式呈现。 |
| R3 | **DXL 执行政策**：是否允许自定义 DXL、批处理、导出到本地文件；谁有 Edit DXL 权限；老旧版本是否没有 DXL security 控制。 | 方案落地成本/周期；安全审批 | 咨询管理员与安全；查现场策略；在批准环境试跑只读脚本 | 只走批准的只读导出；不在生产库尝试绕过；不假定 8.3/9.2 具备 9.3+ 的 DXL 安全设置能力。 |
| R4 | **基线可导出性/不可变性**：能否用 DXL 打开指定基线导出；只读账户是否可读基线；导出耗时；基线归档。 | 基线配对包能否按需重放/审计 | 第 1 周真实基线 smoke test；若不可行演练“关闭时点导出并归档” | 必须显式区分具名基线与工作态；若旧基线不可回读，及时归档已导出快照，不伪造回放。 |
| R5 | **Doxygen 版本/平台差异与语法迁移**：doxygen-trace 仅在 macOS arm64 实测 1.18.0 有原生需求追溯、1.9.8 无；Windows/Linux、1.8.x、1.17.x 未测（不推断最低版本）。1.18 原生每条只认一个 ID，逗号/空格第二 ID 静默不关联；`ALIASES` 同名会静默覆盖内建；1.9.8 把原生目录静默忽略；Doxygen XML 缺逐标签注释行、展示文本非逐字节原文；Doxygen 仍不是 DOORS 连接器。 | 选错提取策略导致代码绑定失败、静默漏追溯、告警淹没/误当全部有效；演示逗号多 ID 合同与原生行为不一致被误称原生结论 | 在目标平台/CI 用同一 lab 复测目标 Doxygen 官方构建与哈希；核对真实仓库 Doxygen 版本与存量多 ID 写法；按实测模式选择、检查 XML/日志/rc；自动目录用例在真实导出上测 | 只在目标平台复测且批准后把 1.18 原生+生成目录作首选；旧版只能显式降级 `ALIASES`(仅无参 `\xrefitem`)+外部扫描并标明无原生目录闭环，或升级到经复测的 1.18；v1 原生模板 ALIASES 留空、GENERATE_REQUIREMENTS/WARN_AS_ERROR YES；原生路径不得取代 DOORS 快照权威；合成 ADM 数值由 TraceWeave 解析契约产生，不称原生 Doxygen 输出。 |
| R6 | **编码与中文文本**：DOORS 导出/Windows 代码页/Doxygen/浏览器之间的 UTF-8 保真、全半角标点、路径大小写。 | 编号比对失败、标题乱码、假孤立 | 真实导出包含中文和特殊字符的样本出入端比对；扫描替换字符；记录编码元数据 | 端到端显式 UTF-8 + 可验证转义；发现替换字符即问题；绝不静默“清洗”编号。 |
| R7 | **数据分类与产物扩散**：完整源码进 `codeContents`、需求正文进静态包是否被允许；产物库访问范围。 | 合规/保密风险 | 安全/数据管理员评审；先做最小字段 + 位置/哈希，演示才带完整源码 | Demo 可用 `codeContents`；真实默认不含完整源码，按批准改受控片段或省略；导出字段最小化。 |
| R8 | **工具资质与用途边界**：是否被用于替代人工验证活动、局方是否要求工具资格确认；团队不应自行判定。 | 误用导致合规风险、项目返工 | 试点前向 QA/局方确认预期用途与人工复核点，展示原型与报告措辞 | 定位为只读追溯检索/审计辅助，不输出符合性结论；资格判定由申请人/QA/局方按用途决定。 |
| R9 | **规模/性能/长期维护**：真实模块/仓库远大于演示；全量重算或导出耗时未知；隔离环境 Python/浏览器版本未知。 | 体验差、无法按节奏更新 | 试点用真实规模测导出/Doxygen/Engine/前端；检查目标机 Python 与浏览器；记录数据量 | 首版全量重算与静态分片；目标未达按实测优化；Engine 纯标准库，目标版本现场确认。 |
| R10 | **编号治理非技术问题**：LLR 改号、复制模块导致身份变化、多个模块复用编号格式。 | 旧声明与新清单失配；跨模块误合并 | 与需求/配置管理确认编号唯一作用域与变更流程；比较两个真实快照观察改号/新增 | 关联只在包内精确匹配；默认以模块范围口径处理；跨快照只报告候选，不自动重绑。 |
| R11 | **两种“Object ID”语义混用**：口述/界面/DXL 返回值可能不一致。 | 找错对象或错误展示证据 | 现场确认导出字段与 DOORS 界面定位方式；原型枚举清楚 | 模型分开 absoluteNumber/doorsIdentifier/displayNumber，不设含糊主键；展示并列标签。 |

**需要在试点启动前得到的关键输入（其余可默认先行）**

1. 真实 DOORS 版本/补丁与可用的非生产测试模块（谁协助导出验证、DXL 政策）。
2. LLR 的模块范围、编号定制属性名/类型/示例取值、归一规则；真实 `@satisfies` 注释样例（至少含多编号/异常案例）。
3. 目标代码仓库/语言范围、真实 Doxygen 版本，以及 CI 可用性与期望更新节奏。
4. 数据分类/可导出字段/产物托管位置与访问人群；是否允许演示便利的全源码 `codeContents` 仅留在演示。
5. QA/局方对该工具预期用途与报告措辞的预审意见（可作为试点并行项，不阻塞合成演示）。

---

## 11. 原型边界、证据声明与参考

### 11.1 当前能说什么、不能说什么

| 声明 | 当前是否成立 | 备注 |
|---|---|---|
| 本文给出了可执行的目标架构、数据契约概念、比较取舍与分期退出标准 | 成立（设计） | 设计文档不等同于代码已实现；实现与测试结果见综合方案/原型材料。 |
| 合成 ADM 演示规格固定为 12 条 LLR / covered 10 / gaps 2 / validLocations 14 / orphanReferences 1 / totalAnnotations 15 / coveragePct 83.3 | **已实测达标（R4 冻结；299 tests OK）**：与 `expected-trace.json` 差异 0，最终模型 SHA-256 `524f4012…716e39`、`generatedAt 2026-12-17T04:53:14Z` | 不将规格数字当现场数据。旧 `2edd708a…` 为 R1 基线历史模型哈希，不用于最终验收。 |
| 已连接真实 DOORS 8.3/9.2 并验证导出、基线、编码或权限 | **未验证，不成立** | 必须待真实环境 smoke test；官方文档只是概念参考。 |
| 参考 DXL 模板/校验器证明 8.3/9.2 可运行，或合成 `sample.doors.csv` 是真实 DOORS 导出 | **不成立** | 模板未编译/运行；校验器/模板本地 doors 套件 44 项（R4 时 25）的静态/合成负例只证明 `doors-csv-v1` 约定和校验行为；真实字段类型、动态属性、自绑定、BOM 写入、`-batch`、基线加载等仍须现场验收。 |
| Doxygen 1.18.0/1.9.8 对合成 C 输入的原生/旧版行为已经实测；自动生成 5 条需求目录的合成闭环已跑通 | **已验证（限 doxygen-trace 合成实验，macOS 26.3 arm64 官方构建）** | 见 `02-doxygen-integration.md` §1–3、`doxygen/lab-require/`；真实 DOORS、真实仓库、目标 Windows/Linux、1.8.x/1.17.x 未验证，不外推最低版本。 |
| 合成 ADM 的 canonical 数字由 Doxygen 原生 `requirements.xml` 产出 | **不成立** | ADM 契约含逗号多 ID（第二 ID 原生不识别），其数值由 TraceWeave 原型解析契约计算；Doxygen 原生实验是另一份 5 条合成 lab，两者不得混称。 |
| 独立 Doxygen XML 桥已可生成同形模型，但已接入主 engine/主 Web | **前半实测成立，后半不成立** | 桥 27 tests、真实 Doxygen 1.18.0 重跑 ADM native 13 valid vs direct 14（缺 `SSY-LLR-011` 一边）、对账 11 match/1 mismatch；桥自验 rc0，主 `engine verify` 因 `doxygen:satisfies` 与可空 tag/注释行号 schema 仍 rc1（ADM 56 条 ERROR）。待 profile/适配，不称主流水线已接通。 |
| 最终交付已通过独立红队与界面/扩展验证 | **成立，但仅限各自声明范围** | 红队 R4 最终核心范围通过、RT-01..08 Closed（报告 SHA `30c5fb12c…f634d`，R1 HIGH 语句误锚等修复复测历史不隐去），不是适航无缺陷；studio rc1 QA 247/247（R4 四视图 121/121）、web 30/30、VSIX 真实安装 + 24/24 + 18/18；GTest 域 159 tests 已接 engine、仍是候选声明且未接 Web/真实 CI/DOORS。 |
| R4 后新增工作流（project_import/onboarding/hierarchy/doors_sync、CMake 导入与三层追溯、用户试用、rc1/rc2 发布）改变 R4 冻结模型/红队结论、构成资格扩展，或把 rc2 说成仍在开发、不可交付 | **不成立** | 新功能随同一 `ssy-traceweave-0.1.0-rc1`（历史冻结）引入并为当前 `0.1.0-rc2`（final-frozen、current、supersedes rc1 for new trials；`builtAtUtc 2026-12-17T08:56:45Z`，zip `e88e72af…`、tar `38687524…`、指南 `f6f8e427…`）沿用；rc1 包 `756347d0…` 保持 immutable 仍可下载。R4 引擎/模型 `524f4012…`/299 tests 不变，新功能不纳入 R4 红队/DO-330 资格范围。project_import 26、onboarding 29、hierarchy 78、doors 44、doors_sync 48 tests；rc2 旗舰 dist `bea3892d…`/QA **276/276**（generatedAt 2026-12-17T08:41:30.742Z；rc1 历史 247/247、R4 121/121）、浏览器冒烟 **17/17**、自检 9/9 套件 590 通过+1 自动 SKIP/0 失败；rc2 第五导航改「聚焦追溯」，6k 合成（600TOP/1800HLR/3600LLR、14,559 links）QA S32/32，参考 boot477/search15/hubSelect22/DOM603（同 dist，首次run474/29/31，非 SLA，大夹具不随包）；`doors_sync/windows/**`、PowerShell/任务计划、`doors.exe -batch` 与真实 Windows/DOORS 未实机（`TEMPLATE_UNVERIFIED`）；rc2 仅无头 Chromium/6k 合成，Safari 真实复测未形成结论；全部新功能 DRAFT/原型/候选、未鉴定。 |
| DO-330 资格材料包代表已获资格/TQL，或材料包自检通过=资格通过 | **不成立** | `docs/qualification/**` 最终 R4 回填：13 Markdown + 1 自检脚本，44 条唯一需求，`DEV_CANDIDATE_PASS 21 + DEV_VERIFIED_REDTEAM_CLOSED 7 = 28` 开发候选、`PARTIAL_DEV_ONLY 5`、`NOT_VERIFIED 7`、`NOT_IMPLEMENTED 4`、`FAIL_OPEN 0`，自检 exit0；`TW-SAF-011` closed、`TW-FUN-018` GTest 域未经红队独立领域审查仍 NOT_VERIFIED。仍全 DRAFT/TEMPLATE/EXAMPLE、未评审/未签批、未获正式资格/TQL；7 条 redteam closed 是开发候选证据非正式资格独立验证。资格由申请人/PSAC/局方决定。详见 `docs/qualification/README.md`、`10-r4-final-verification-closure.md`。 |
| `@satisfies` 证明实现满足 LLR/验证充分/符合 DO-178C | **不成立** | 它只是人工声明线索；TraceWeave 不做也不应做这种结论。 |
| 原型演示数据可用于真实项目或符合性判断 | **不成立** | 合成 ADM 数据显式 `demo: true`，每页告警，仅供演示。 |
| 本方案可替代局方工具资质判定 | **不成立** | 由申请人/QA/局方按预期用途决定。 |

### 11.2 参考资料（外部公开资料，查阅日期 2026-12-17）

以下官方资料用于核对概念与约束；**不是对现场 8.3/9.2 行为的验证**。IBM 链接的在线版本可能随产品更新而指向 9.6/9.7 系文档。

1. Doxygen — Custom Commands（`ALIASES` 自定义别名/命令；带参数别名语法等）：<https://doxygen.nl/manual/custcmd.html>
2. Doxygen — Output Formats（`GENERATE_XML` 等）：<https://doxygen.nl/manual/output.html>
3. IBM Engineering Requirements Management DOORS 9.7.2 文档 — Baseline set definitions and baseline sets（基线集定义、按阶段创建、关闭时记录数据与当时链接）：<https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors/9.7.2?topic=requirements-baseline-set-definitions-baseline-sets>
4. IBM Engineering Requirements Management DOORS 9.7.2 — DXL Reference Manual（PDF；如 `object(absno)`、`identifier(Object o)` 为绝对号与模块前缀组合、`number(Object o)` 为层级号、Module 的 baseline 函数与 Baseline Sets 章节）：<https://www.ibm.com/docs/en/SSYQBZ_9.7.2/com.ibm.doors.requirements.doc/topics/dxl_reference_manual.pdf>
5. IBM Engineering Requirements Management DOORS 9.7.0 — Setting up DXL security（DXL 安全控制需 9.3 或更高数据库服务器并排除 9.0–9.2 客户端；说明旧客户端不能假定具备同等内建控制）：<https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors/9.7.0?topic=dxl-setting-up-security>
6. IBM Engineering Requirements Management DOORS — Creating objects（每个对象有唯一绝对号；用于说明绝对号在模块内分配的概念）：<https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors/9.7.0?topic=objects-creating>
7. Doxygen — Special Commands: requirement / satisfies / verifies（doxygen-trace 报告引用）：<https://www.doxygen.nl/manual/commands.html#cmdrequirement>；Configuration: `GENERATE_REQUIREMENTS` / `REQ_TRACEABILITY_INFO`：<https://www.doxygen.nl/manual/config.html>

**团队内部实测/调研材料（据实引用，非外部证明；终态）**：[`01-doors-integration.md`](01-doors-integration.md)（DOORS 8.3/9.2 离线方案与未实测 DXL 参考模板边界）、[`02-doxygen-integration.md`](02-doxygen-integration.md)（Doxygen 1.18.0 vs 1.9.8 实测，2026-12-17）、`doors/README.md` 与 `doors/export_llr_csv.dxl`（本地校验/静态检查参考模板，未在真实 DOORS 运行）、`doxygen/lab-require/` 与 `doxygen/lab/probes/`（原始 XML、日志、生成器、负例；本机路径不写入产物）、[`05-test-traceability.md`](05-test-traceability.md) 与 `research/gtest/README.md`（GTest v1.18.0 实测与研究原型 28 tests）、`engine/README.md`（终态 299 tests、§11 GTest 可选域、§8.1 红队热修）、`engine/build/demo/` 与 `engine/build/gtest-demo/`、`bridges/doxygen_xml/README.md` 与 `docs/verification/doxygen-xml-adapter-notes.md`（独立桥 27 tests、ADM native 13 vs direct14、engine verify rc1）、[`../verification/evidence-redteam-report.md`](../verification/evidence-redteam-report.md)（232 行，SHA `30c5fb12c…f634d`；R4 核心验收通过、RT-01..08 Closed，报告 §6 残余边界）、`studio/README.md`/`qa-artifacts/qa-report.json`（rc2 **276/276**，generatedAt 2026-12-17T08:41:30.742Z；rc1 历史 247/247、R4 121/121）、`web/README.md`（30/30）、`vscode-extension/README.md`/`verification/SUMMARY.md`（VSIX 真实安装、24/24、18/18）、[`../qualification/README.md`](../qualification/README.md) 与 [`10-r4-final-verification-closure.md`](../qualification/10-r4-final-verification-closure.md)（DO-330 材料包最终 R4 回填：13 Markdown + 1 自检脚本、44 条唯一需求；28 开发候选证据 = 21 `DEV_CANDIDATE_PASS` + 7 `DEV_VERIFIED_REDTEAM_CLOSED`，5 `PARTIAL_DEV_ONLY`，7 `NOT_VERIFIED`，4 `NOT_IMPLEMENTED`，0 `FAIL_OPEN`；自检 exit0；仍全部 DRAFT/TEMPLATE、未获正式资格/TQL，redteam closed 仅开发候选证据）。**R4 后 rc1 引入/rc2 当前增量**：[`06-project-import-and-doors-handoff.md`](06-project-import-and-doors-handoff.md)（251 行，CMake 导入/DOORS 交接）、[`08-automated-doors-snapshot-sync.md`](08-automated-doors-snapshot-sync.md)（300 行，快照同步原型）、[`../design/scalable-trace-navigation.md`](../design/scalable-trace-navigation.md)（75,045 B，SHA `3d86ecac…`，rc2 聚焦追溯设计）、[`../scale_lab/README.md`](../../scale_lab/README.md)（28,766 B，SHA `8041f584…`，6k 合成实验；大夹具不随包）、[`../usability/user-trial-report.md`](../usability/user-trial-report.md)（431 行，rc1 历史试用，rc2 Safari 复测未形成结论）、[`../release/README.md`](../../release/README.md) 与 [`../release/LATEST.json`](../../release/LATEST.json)（**当前 rc2 final-frozen/current**，`builtAtUtc 2026-12-17T08:56:45Z`，zip SHA `e88e72af…`、tar `38687524…`、包内指南 `f6f8e427…`；rc1 历史冻结 `756347d0…` 仍可下载）、[`../DEPLOYMENT-AND-USAGE-GUIDE-rc2.html`](../../DEPLOYMENT-AND-USAGE-GUIDE-rc2.html)（rc2 指南；根旧 [`DEPLOYMENT-AND-USAGE-GUIDE.html`](../../DEPLOYMENT-AND-USAGE-GUIDE.html) 仍为 rc1 历史；[`rc1 指南`](../../deployment-guide/DEPLOYMENT-AND-USAGE-GUIDE-rc1.html) 保留）；配套代码 `project_import/README.md`（26 tests）、`onboarding/README.md`（29 tests）、`hierarchy/README.md`（78 tests，TOP4/HLR8/LLR12 合成）、`doors_sync/README.md`（48 tests；Windows 模板未实测）。所有合成/研究结果不得当真实适航证据。

> 备注：上述 IBM 页面链接曾通过在线文档抓取核对；PDF 手册内容来自官方文档检索摘要（`identifier`/`number`/`object`/baseline 等条目）。试点时应使用现场对应版本的官方文档与实际运行结果作为最终依据。

---

*本文为终态同步后的架构说明；评审入口见 [`00-technical-proposal.md`](00-technical-proposal.md)。实测结论以 `engine/README.md`、独立红队报告、各实测报告与原型产物为准；真实 DOORS/DXL、目标平台、局方资格仍未验证。*
