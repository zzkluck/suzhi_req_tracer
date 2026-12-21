# SSY TraceWeave（溯织）技术方案

**让每一条需求，都能沿着证据回到代码。**

| 文档信息 | 内容 |
|---|---|
| 版本/状态 | 主方案 v1.3（评审稿：R4 终态 + R4 后 rc1 历史、rc2 当前首选增量纳新），2026-12-17（Asia/Shanghai） |
| 适用对象 | 航电软件研制/验证/质量与适航接口、平台研发与运维、局方预审阅者 |
| 主题 | 面向 DO-178C Level C 语境、隔离内网的 **LLR ↔ 源代码声明式追溯证据平台**；IBM Rational DOORS Classic 8.3/9.2 为背景环境（口述可能作“DOS”） |
| 事实口径 | 本文区分**已在本机实测/独立验证的交付事实**、**设计决策**与**必须到现场验证的假设**。引擎最终 R4 冻结快照的 299 tests 与独立红队结论只覆盖其声明的核心验收范围；所有真实 DOORS 接入、DXL 运行、Windows/Linux、Doxygen 目标平台与真实项目结果尚未验证；合成演示不是适航证据，独立红队“通过”不等于适航无缺陷或认证。 |
| 阅读路径 | 第 1–4 节快速决策；第 5–8 节架构、契约与证据；第 9–12 节落地路线与风险。细节论证见 `01`–`05` 配套文档（见文末导读），本文不把它们整篇搬入。 |

---

## 1. 执行摘要

### 1.1 建议

采用 **“两侧各自权威 + 离线证据编译器 + 共享只读产物 + 多前端（Web 主、VS Code 薄壳可选）”**：

1. **DOORS 管需求。** 在专用 Windows 导出站以低权限专用账户、受控批处理只读 DXL 导出指定模块/基线，形成冻结的 `doors-csv-v1` 快照（固定九列、UTF-8 BOM CSV、外部清单/哈希），经批准的单向摆渡进入离线证据域。TraceWeave 不连接 DOORS 数据库、不写回、不做实时同步。
2. **代码仓库与 CI 管代码事实。** 对确定的干净提交运行钉住版本的 Doxygen 1.18.0（条件允许且经批准时），用其原生需求追溯 XML 得到成员/符号、`@satisfies` 关系、需求实体与缺口线索；旧内网只有 1.8/1.9 时使用无参数 `ALIASES`+`\xrefitem` 或独立扫描器**显式降级**，能力不等价。Doxygen 仍不是 DOORS 连接器。
3. **解决“源码只有 `@satisfies`、没有 `@requirement`”**：以**同一份受控 DOORS 快照**为唯一来源，构建流水线自动生成只含注释的独立 `requirements.dox`（`@requirement <id>` 声明覆盖全部 LLR，**包括代码缺口**），与业务源码一起加入 Doxygen `INPUT`；业务源码一字不改。该目录只让引用目标存在，不证明语义或与 DOORS 实时同步。
4. **TraceWeave Engine 是离线编译器。** 纯 Python 标准库、零第三方运行依赖、无网络：归一、按精确编号匹配、分类缺口/孤立、统计、校验与导出；输出确定性的 `traceweave/v1` canonical JSON。
5. **一次编译、多处只读消费。** 不可变产物进入只读文件共享/制品库；静态 Web 为主界面，审计导出可离线归档打印，可选 VS Code 薄壳只读同一产物。无 CDN、无遥测、无外部服务。
6. **守住语义边界。** `@satisfies LLR-xxx` 是**代码作者的人工声明线索**；`coveragePct=83.3%` 是“有至少一个有效代码声明的 LLR 占比”，不是验证覆盖率，更不是符合性结论。测试验证关系（如 Doxygen 1.18 `@verifies`、GTest 运行结果）是独立域，必须分边、分指标（第 8 节）。

### 1.2 最终验收交付事实（合成/研究输入；独立验证范围见 §7）

| 证据 | 最终结果 | 证据位置 |
|---|---|---|
| 离线引擎与合成 ADM 演示（R4 冻结） | **299 个 stdlib 测试通过** = 原 v1 117 + 红队回归 23 + GTest 测试域 159；实际构建合成「ADM 大气数据监控器（合成演示）」与期望逐项差异 0：**12 条 LLR、covered 10、gaps 2（SSY-LLR-008/009）、validLocations 14、orphanReferences 1（SSY-LLR-099 @ `adm_fault_count_clear`）、totalAnnotations 15、coveragePct 83.3**；最终模型 SHA-256 `524f4012…716e39`（`demo:true`，`generatedAt 2026-12-17T04:53:14Z`） | `engine/README.md` §1/§8、`engine/build/demo/trace-model.json`、`examples/air-data-monitor/expected-trace.json` |
| 独立红队验证闭环（最终 R4） | 独立 `evidence-redteam` 四阶段对抗后：**仅最终冻结快照（04:53:24Z）核心验收范围通过，无开放发现；RT-01..08 全 Closed**。R1 曾复现 HIGH RT-01 普通语句误锚（缺口静默变 covered）及 MEDIUM/LOW 等缺陷；修复经 R2–R4 独立复测关闭，过程与原始证据保留。红队报告 232 行，SHA-256 `30c5fb12c…f634d`。**不是适航无缺陷/认证声明** | `docs/verification/evidence-redteam-report.md`、`verification/redteam/**`、`engine/README.md` §8.1 |
| 引擎可选 GTest 测试追溯域 | **已接入 engine 并实测**：`import-gtest`/`report-gtest`/`verify`/`export-* --include-tests` 消费可选 `tests`/`testCases`/`testRuns` 与 `stats.tests`；159 个 GTest 域测试（总 299）。关系仍为 `candidate` 候选声明，执行状态≠验证结论；**未接 Web/真实 CI/DOORS 测试模块，`verificationCases` 未收集、`coverageRuns` 未实现**。独立研究原型 28 tests 保留 | `engine/README.md` §11、`05-test-traceability.md`、`research/gtest/`、`engine/build/gtest-demo/` |
| 自动生成 Doxygen 需求目录 | 引擎 `generate-doxygen-catalog` 从演示快照生成 12 条声明（含 gaps），与独立生成器逐字节一致，SHA-256 `24d237e7…073f` | `engine/README.md` §9、`engine/build/demo/doxygen/requirements.dox` |
| Doxygen 1.18.0 原生闭环（独立合成 lab） | 官方 macOS arm64 1.18.0：5 条合成 LLR 生成 `.dox` 后 `INPUT=src generated/requirements.dox`，rc=0、告警日志 0 字节；5 条全入 `requirements.xml`，仅 `SSY-LLR-003` 有 `<satisfiedby>`，其余 4 条为缺口；生成器 12 个离线测试通过 | `02-doxygen-integration.md` §1–3、`doxygen/lab-require/` |
| Doxygen 1.9.8 对照 | 无原生 requirements；裸 `@satisfies` 为 unknown command；把 1.18 的 `.dox` 目录喂给它 **rc=0、无告警、无需求实体（静默无效）**；旧版 alias 只产生自由文本 `<xrefsect>` | `02-doxygen-integration.md` §5、`doxygen/lab/probes/` |
| Doxygen 原生 XML 独立桥 | `bridges/doxygen_xml/**` **27 tests 通过**、用真实 Doxygen 1.18.0 重跑 ADM：native **13 valid vs direct 14**，丢 `SSY-LLR-011` 的 `adm_alert_update` 一条边（对账 11 match/1 mismatch，得 `6ba87934…` 模型）；桥自验 rc0，但**主 `engine verify` 对桥模型仍 rc1**（`tag="doxygen:satisfies"`、`tagLine/commentStartLine/commentEndLine=null` 与 v1 schema 不兼容），待适配 profile/合并，不称主流水线已接通 | `bridges/doxygen_xml/README.md`、`docs/verification/doxygen-xml-adapter-notes.md`、`bridges/doxygen_xml/models/adm-native-vs-direct.reconciliation.json` |
| DOORS 侧参考模板 | `doors/export_llr_csv.dxl` 是**未经真实 DOORS 编译/加载/运行的参考模板**；rc1 的 `doors` 套件 44 项测试通过（R4 时 25）；仍仅覆盖合成 CSV 格式/转义/校验与静态断言 | `01-doors-integration.md`、`doors/README.md` |
| 旗舰静态界面 / 备选基线 / VS Code 薄壳 | `studio/**` 浅色 Quiet Precision **rc2 当前**五导航（总览/追溯工作台/覆盖与缺口/证据报告/**聚焦追溯**）+「导入项目」，独立 QA **276/276** 通过（generatedAt 2026-12-17T08:41:30.742Z；rc1 历史 247/247、R4 四视图 121/121）；`web/**` 功能基线 **30/30**；`vscode-extension/**` 可安装 VSIX（SHA `720e1a78…`），真实 VS Code 1.151.0 CLI 安装成功、单测 **24/24**、集成 **18/18**，只读模型薄壳 | `studio/README.md`、`studio/qa-artifacts/qa-report.json`、`web/README.md`、`vscode-extension/README.md`、`vscode-extension/verification/SUMMARY.md` |
| DO-330 材料包（最终 R4 回填） | `docs/qualification/**` **13 份 Markdown 文档 + 1 个只读自检脚本**（另有矩阵 CSV/examples）；**44 条唯一 `TW-*` 需求**：`DEV_CANDIDATE_PASS 21 + DEV_VERIFIED_REDTEAM_CLOSED 7 = 开发候选证据 28`、`PARTIAL_DEV_ONLY 5`、`NOT_VERIFIED 7`、`NOT_IMPLEMENTED 4`、`FAIL_OPEN 0`；自检 exit 0。新增 `10-r4-final-verification-closure.md` 保留 R1→R4 缺陷闭环，新增 `TW-SAF-011`（FIFO/socket）closed、`TW-FUN-018`（GTest 域未经红队独立领域审查）仍 `NOT_VERIFIED`。**仍全部 DRAFT/TEMPLATE/EXAMPLE，未评审/未签批、未获正式资格/TQL/批准，不是资格证据；7 条 redteam closed 不等于正式资格独立验证** | `docs/qualification/README.md`、`docs/qualification/10-r4-final-verification-closure.md` |

**必须同时看到的限制**：Doxygen 实验只在 **macOS 26.3 arm64** 跑官方 1.18.0/1.9.8 构建，Windows/Linux、1.8.x、1.17.x 未测，**不推断最低引入版本，只确认“1.18.0 有、1.9.8 无”**；引擎的合成 ADM 由自带词法扫描器按 TraceWeave 解析契约产生，**不是 Doxygen 原生 XML 输出**；独立 `bridges/doxygen_xml` 已在 ADM 上真实重跑 Doxygen 原生 XML，但 native 得 13 valid（比 direct 少 `SSY-LLR-011` 一条边）且主 `engine verify` 对其模型仍 rc1（待适配 profile），故**不能称 Doxygen 原生已接入主引擎/主演示**。GTest 域已接入引擎，但未接 Web/真实 CI/DOORS，仍是候选声明与执行事实。真实 DOORS 8.3/9.2 从未接入。

---

## 2. 背景、问题与范围

### 2.1 用户问题与口述澄清

需求工程师在隔离内网的 **IBM Rational DOORS Classic** 中管理 LLR（8.3/9.2 为现场口述版本，并非常核实），源码用 Doxygen 风格注释并以自定义 `@satisfies` 标注关联 LLR。团队最初想做“点 SSY 弹 LLR”的 VS Code 插件，随后扩展为利用 Doxygen/DXL 自动化并评估可在局方审阅场合使用的离线 Web 平台。口述中的 “DOS” 是 DOORS、“DSL” 是 DXL、“DO-178 CC 级” 是 DO-178C **Level C**（按用户语境转写，非标准原文引用）。

**核心痛点不是“看不到一个链接”，而是：**

- 翻查成本高：工程师与审阅者要在 DOORS、源码、CI 之间手工交叉核对；
- 容易漏：不知道哪些 LLR 根本没在代码里被声明（只看代码标签只能看到“写了什么”，看不到“漏了什么”）；
- 容易误读：把一条人工注释声明、一个“绿色百分比”或一次测试通过当成验证充分/符合性结论；
- 证据不可复核：现场说不清来自哪个基线、哪个提交、哪个工具版本、哪份输入哈希；
- 环境硬约束：气隙内网、旧客户端与旧工具、外部服务不可得、数据受控。

### 2.2 平台目标与三句话边界

**目标**：用最低运行依赖，把受控需求快照与受控代码提交变成**双向可查、缺口/孤立可见、可重算、可审计**的声明式追溯证据索引，并让它在隔离环境中好用、耐看、经得起审阅。

1. **只读、不越权**：不写 DOORS、不提交源码、不替代验证/评审/局方判定。
2. **只做声明关联**：`@satisfies` 是人工线索；有效关联只表示“该标注在给定快照内被精确解析到范围内 LLR 与代码位置”。不证明实现正确、测试充分、验证完成或符合 DO-178C。
3. **不隐藏**：数据质量、解析分歧、缺口、孤立引用、范围与版本均显式呈现；不模糊匹配、不自动改名、不自动“洗绿”。

### 2.3 范围与边界

| 范围 | v1 核心（本次原型与方案主体） | 边界/后续扩展 |
|---|---|---|
| 追溯关系 | **LLR ↔ 源代码位置/符号（实现声明）**；双向查询、缺口、孤立引用、声明覆盖率、差异报告 | HLR↔LLR、需求分配、DOORS 内部链接/审批流：不在 v1，不推导；将来作为独立受控关系导入 |
| 验证测试 | 不纳入 v1 核心统计 | **独立扩展域**：测试用例/规程/期望结果↔测试代码↔GTest 执行结果；独立边与指标，见第 8 节与 `05` |
| 需求源 | 受控 DXL 快照（`doors-csv-v1`，固定九列）；原型也支持 `requirements/**/*.md` 本地适配 | 真实 DOORS 8.3/9.2 字段/权限/基线待现场验收 |
| 代码源 | C/C++ 注释与常见声明形态；优先评估 Doxygen 1.18 原生，旧版显式降级 | 完整编译器语义、宏展开/重载/模板实例、多语言不在保证；未验证平台待实测 |
| 输出 | canonical `traceweave/v1` JSON、静态 Web、自包含审计 HTML、追溯矩阵 CSV、Doxygen 需求目录 | 有签名的正式审定数据包、审批流、结构覆盖工具集成等属生产化/另行批准 |

---

## 3. 关键决策与取舍

| 决策 | 选择 | 为什么 | 不选什么 |
|---|---|---|---|
| D1 更新模式 | **不可变快照 ETL**（周期/里程碑触发） | 输入/哈希/工具版本可回放，同输入同产物；可离线审阅；基线可归档 | 不做 DXL/COM 实时在线桥：依赖客户端会话/许可/当前态，实时视图不等于批准基线，审计不可复现 |
| D2 权威划分 | **DOORS 快照 = 需求权威；Git 提交+CI 解析 = 代码事实权威；TraceWeave = 派生证据编译器** | 不制造第三套需求库，不以代码注释定义“应该有哪些 LLR” | 拒绝 `@satisfies`/Doxygen 标签作唯一事实源：无需求清单就发现不了漏注，错号/范围/标题都无据 |
| D3 与 DOORS 的接口 | **只读 DXL 导出 → 固定 CSV + 清单 → 单向摆渡 → 离线入库**；专用 Windows 导出站、低权限账户、受控包装器 | 遵从客户端/服务器架构与权限边界；无网络/DB 直连暴露 | 不直读数据库、不抓包、不以触发器为主链、不做在线 COM/DWA/OSLC；不依赖 RIF/ReqIF（RIF 1.2 自 9.2.0.1 且 9.2.0.0 有缺陷；ReqIF 1.0 到 9.4 才引入，8.3/9.2 不可假设支持） |
| D4 Doxygen 版本策略 | **跨版本双策略**：可升级/新项目评估官方 1.18.0 原生；旧内网 1.9.8 用无参 `ALIASES`+`\xrefitem`/独立扫描显式降级 | 1.18 原生结构化关系真实可用；旧版无原生，喂新目录会静默无效；不能假装等价 | 不假设“Doxygen 原生认识 @satisfies”跨所有版本；不把旧版 alias 与 1.18 原生模板混用（同名 alias 会静默覆盖内建） |
| D5 只有 `@satisfies` 的源码 | **从同一 DOORS 快照自动生成只读 `requirements.dox` 需求目录**，作为额外 `INPUT`；源码不改 | 满足“无 @requirement 也能原生链接”；含缺口声明，目录不丢失未实现需求；确定性、哈希绑定、失败闭环 | 不手写需求目录、不在业务源码插 `@requirement`、不把目录当需求权威；旧版不喂该目录 |
| D6 匹配规则 | **业务编号精确匹配 + 版本化规则；歧义/冲突显式化** | 可解释、可复算；不把相似编号/标题误连 | 不做模糊/语义匹配、不自动改名/自动修复、不挑选重复 ID 中“看起来对”的那个 |
| D7 前端 | **纯静态 Web 为主 + 审计导出；VS Code 薄壳可选只读同一产物** | 气隙可托管、低依赖、体验一致；VS Code 不单独连 DOORS/不维护第二套规则 | 不做在线服务依赖，不要求桌面客户端常驻，不把插件当唯一入口 |
| D8 证据与资质口径 | **只读索引与声明覆盖；分三层结论（机器事实/工程判定/适航符合性）**；资格由申请人/QA/局方按预期用途判定 | 防止声明被误当验证证明；把人工复核放回正确位置 | 不输出“已验证/合规”结论、不自行宣称工具已鉴定；`@satisfies` 不等于验证，测试通过不等于验证充分 |
| D9 演示/真实隔离 | **显式 `--demo` 才 `demo:true`；真实构建不自动标演示，演示不冒真实** | 合成数据便于尽快演示、便于审阅；不得当适航证据 | 不从目录名/内容自动推断，不用演示数字对外称现场效果 |
| D10 验证/测试追溯 | **与实现域分开的边、指标、可选字段 `tests`/`testCases`/`testRuns`（可选 `coverageRuns`）** | 实现声明与验证证据是不同问题；测试通过只是某次执行证据；用 `(binarySha256, fullName)` join，不用裸 Suite.Name | 不把 `@verifies` 写入 `codeLocations`，不把测试结果混入 v1 的 covered/coveragePct，不用测试通过推“verified” |

---

## 4. 目标架构与端到端数据流

### 4.1 分层架构图

```text
┌──────────────────────────── 受控需求域（只读，权限/流程隔离）────────────────────────────┐
│  DOORS Classic 数据库/服务器（需求权威；不在本工具内）                                   │
│      ▲ 授权客户端会话（只读基线/模块）                                                   │
│  Windows 导出站：低权限专用账户 + 受控包装器计划任务 + doors.exe -batch 只读 DXL         │
│    → doors-csv-v1（固定九列、UTF-8 BOM、.partial→rename） → 外部清单/哈希（SHA-256）      │
└─────────────────────────────────────┬───────────────────────────────────────────────────┘
                                      │ 仅批准的单向摆渡 + 清单/哈希（无网络写回）
                                      ▼
                      ┌──────────────────────────────┐
                      │ doorsSnapshot（不可变只读）  │──────┐（同一快照、同一哈希）
                      └──────────────┬───────────────┘      │
                                     │                      ▼
┌────────────── 受控代码构建域（现有 CI/隔离构建机）─────────────┐  ┌────────────────────────────────────┐
│ 干净检出目标 commit（Git） → 钉住版 Doxygen 1.18.0 等       │  │ 需求目录生成器（纯 stdlib、确定性）│
│   INPUT = 业务源码 + 生成 requirements.dox（只读、未改源码） │◄─┤ 仅读 doorsSnapshot →              │
│   → 原生 @requirement/@satisfies XML（含缺口/内部 refid）     │  │ 只注释 requirements.dox（全部 LLR）│
│   + 源码感知扫描/对账（精确 tag 行/注释范围、lint）         │  └────────────────┬───────────────────┘
│   + 其它输入/配置/哈希 → codeSnapshot                       │                   │ 目录哈希/版本/ID 入证
└───────────────────────────────────┬────────────────────────┘                   │
                                    ▼                                            │
┌───────────────────────── TraceWeave 离线证据编译器（纯 Python 标准库）──────────┴────────────┐
│ 校验输入/哈希/模式 → 读取权威 DOORS 需求清单 → 解析/映射关系（内部 refid→原ID）             │
│ → 精确匹配业务编号 → 缺口/孤立/问题/统计不变量 → 快照差异（可选）→ verify → 打包           │
└───────────────────────────────────┬────────────────────────────────────────────────────────┘
                                    │ 不可变、内容寻址的只读产物包（traceweave/v1 JSON + manifest/索引）
              ┌─────────────────────┼───────────────────────────────┐
              ▼                     ▼                               ▼
  静态 Web 界面（主前端）     审计导出（自包含 HTML/CSV/JSON）   可选 VS Code 薄壳
  只读模型/源码，无后端       可离线归档、打印、重算比对          只读本地产物，不直连 DOORS

（独立验证测试域，非 v1 核心，见第 8 节）
 GTest 源码/受控测试规格 + 受评审 @verifies 映射 → 测试注册清单 + 真实运行 GTest XML/日志/哈希
 → 独立 tests/testCases/testRuns（可选 coverageRuns）→ 验证关系/执行证据分栏，绝不混入上面的声明覆盖
```

### 4.2 数据流各段（谁生产、谁权威、产出什么）

| 段 | 生产/责任 | 输入 → 输出 | 权威/边界 |
|---|---|---|---|
| ① DOORS 导出 | 受控 Windows 导出站 + DXL 参考模板（待实测）+ 外部包装器 | DOORS 正式模块/显式基线 → `doors-csv-v1` → 清单/哈希 → `doorsSnapshot` | DOORS 为需求权威；模板只读、不写库、不创建基线、不内嵌口令；参考模板未在真实 8.3/9.2 编译运行 |
| ② 需求目录自动生成 | 需求目录生成器（独立 `doors_csv_to_requirement_catalog.py` / 引擎 `generate-doxygen-catalog`，输出逐字节一致） | `doorsSnapshot` → 只读 `requirements.dox`（`/// @requirement id (title)` 块、含全部缺口、转义、确定性） | 仅把快照投影成 Doxygen 原生声明，不是第二需求库；失败 rc=2 不覆盖旧输出；哈希/版本/快照 ID 入证 |
| ③ 代码构建 | CI/隔离构建机，钉住 Doxygen 与配置 | 干净 commit + 生成目录 + 源码 → Doxygen XML + 扫描对账 → `codeSnapshot` | 代码事实权威是仓库提交；Doxygen 仅代码侧解析，不定义 LLR 清单、不连 DOORS；旧版走显式降级 |
| ④ 归并编译 | TraceWeave Engine（stdlib CLI） | `doorsSnapshot` + `codeSnapshot` + 配置 → canonical `traceweave/v1` model + 审计导出/索引 | 引擎只做派生与校验；`verify` 检查模型自洽/统计/引用一致，不重读源码或证明需求正确；不联网不写源 |
| ⑤ 只读发布与消费 | 制品库/文件共享 + 静态前端；VS Code 可选 | 不可变包 → Web 双向查询、缺口/孤立/问题/差异、审计导出、可选 IDE 预览 | 发布后不变；`latest` 仅指针；所有页面显示来源/版本/哈希/demo 标；前端不作为唯一规则实现 |

**部署形态**：离线单机或隔离内网均可；Engine 纯 Python ≥3.10 标准库（当前开发/测试环境 Python 3.14.6），无需安装、无网络、无交互；静态前端资源全部随包，无 CDN/外部字体/遥测；可用现有静态托管，或由 Engine 附带只读本地静态服务（仅 127.0.0.1，无业务 API/数据库/上传）。目标生产机 Python/浏览器/Windows-Linux 兼容性由现场资产台账确认。

---

## 5. 数据与身份：统一契约与口径

### 5.1 身份层次（不可混淆）

| 概念 | 含义与用法 | 陷阱 |
|---|---|---|
| 模块/基线/版本 | DOORS 模块及其版本/基线集信息、导出时点信息 | 基线集名/模块版本≠TraceWeave 包身份；`CURRENT` 工作版不得当批准基线；基线可导出性/权限待实测 |
| 对象绝对号 `Absolute Number` / DXL `identifier` | 模块内唯一绝对号（标识概念上为模块前缀+绝对号）；作为对象定位元数据 | 不是 LLR 业务编号；**界面/DXL 的 “Object ID” 含义要分清，原型 CSV 字段 `Object ID` 与 `Absolute Number` 分列保存为字符串**；不设含糊 `objectId` 主键 |
| 层级号（如 2.1.1-0.1） | 显示/定位用 | 随结构变化，绝不作身份或匹配 |
| LLR 业务编号 `id` | 受控 DOORS 快照中装有 LLR 编号的属性（如 `SSY-LLR-001`） | 跨 DOORS↔代码只用版本化规则下精确编号匹配；重复/空/非法必须告警，不猜；改号只出审阅线索不自动重绑 |
| 代码位置身份 `uid` | 原型在模型中按源码/标签顺序确定性编号 `loc-0001…`，绑定 `requirementId/rawValue/file/symbol/signature/anchorLine/endLine/commentStartLine/commentEndLine/tag/tagLine/evidence/status` | 换提交即新构建；Doxygen 内部 refid 不能当原号或永久身份 |
| 构建包身份 | 模型哈希/SHA-256 模型文件（合成 ADM 最终模型：`524f4012…716e39`，`generatedAt 2026-12-17T04:53:14Z`）、`sources` 各文件 SHA-256、演示目录哈希；生产建议内容寻址 `bundleId` + 不可变 manifest | `latest` 只是指针；`generatedAt` 只展示，不入内容身份；需同时记录 Doxygen/生成器/规则版本。旧哈希 `2edd708a…` 属 R1 基线/早期演示快照，不再代表当前交付 |

### 5.2 Canonical Trace Model：`traceweave/v1`

**已实现**于 `engine/traceweave_engine`（详见 `engine/README.md` §6）：UTF-8 无 BOM、两空格缩进、固定键顺序、末尾 LF；除 `generatedAt` 外相同输入/配置逐字节一致（固定 `--generated-at` 则整体一致）。顶层：

```jsonc
{
  "schemaVersion": "traceweave/v1",
  "project": {"name": "…", "baseline": "…", "description": "…"},
  "generatedAt": "2026-11-18T00:00:00Z",
  "tool": {"name": "TraceWeave Engine", "version": "0.1.0"},
  "sources": {"doorsSnapshots": [{"file": "…", "sha256": "…", "module": "…", "moduleVersion": "…"}],
              "codeFiles": [{"file": "…", "sha256": "…", "language": "c"}], "markdownDocuments": []},
  "requirements": [{"id": "SSY-LLR-001", "title": "…", "text": "…", "source": {"kind": "doors", "module": "…", "moduleVersion": "…", "absoluteNumber": "…", "objectId": "…", "status": "…", "modified": "…", "file": "…", "row": 2}}],
  "codeLocations": [{"uid": "loc-0001", "requirementId": "SSY-LLR-001", "rawValue": "…", "file": "src/adm_input.c", "symbol": "…", "signature": "…", "anchorLine": 120, "endLine": 140, "commentStartLine": 112, "commentEndLine": 118, "tag": "@satisfies", "tagLine": 114, "evidence": "@satisfies SSY-LLR-001", "status": "linked"}],
  "issues": [{"id": "ISSUE-0001", "severity": "warning", "code": "ORPHAN_REFERENCE", "message": "…", "file": "…", "line": 210, "requirementId": "SSY-LLR-099"}],
  "gaps": [{"requirementId": "SSY-LLR-008", "title": "…", "reason": "no-code-anchor"}],
  "orphans": [{"requirementId": "SSY-LLR-099", "file": "…", "line": 210, "symbol": "…", "uid": "loc-0008", "evidence": "@satisfies SSY-LLR-099"}],
  "stats": {"requirements": 12, "covered": 10, "gaps": 2, "coveragePct": 83.3, "validLocations": 14, "orphanReferences": 1, "totalAnnotations": 15, "issues": 1},
  "codeContents": {"src/…": "完整源码文本（演示采用）"}
  // "demo": true 仅显式 --demo 时出现
}
```

**口径（引擎 `verify` 从主数组重算核对）**：`stats.requirements = len(requirements)`；`covered` = 至少有一个 `status=="linked"` 位置的**不同需求数**；`gaps = requirements − covered = len(gaps)`；`coveragePct = covered/requirements×100`（ROUND_HALF_UP 一位小数；空集为 0.0 但 UI 必须标不适用/空集，不得当 100%）；`codeLocations` 含每个被锚定的需求 ID 取值（linked + orphan）。合成 ADM：14 linked + 1 orphan = `len(codeLocations)=totalAnnotations=15`，`validLocations=14`、`orphanReferences=len(orphans)=1`、`issues=1`（ORPHAN_REFERENCE）。`codeLocations` 是逐 ID 取值位置，不是去重物理行：`adm_alert_update` 一行逗号分隔 `SSY-LLR-005, SSY-LLR-011` 贡献 2 条；`adm_altitude_step` 两行独立标签各贡献 1 条。

**`codeContents` 与 `demo`**：`codeContents`（相对路径→完整解码源码）是可选演示便利，用于离线 Web 源码上下文与可点击 SSY token；**生产上能否打包完整源码由数据分类/批准决定，可去掉或改受控片段**。`demo:true` 只能由显式 `--demo` 写入，绝不自动推断；合成演示页/导出必须常驻演示标识，不得用于真实项目或符合性判断。引擎 `verify` 只验证模型自洽（schema、统计、引用、哈希格式），**不重读原源码、不证明哈希来源真实性、不证明需求正确**；生产发布还须用独立清单/哈希校验原始输入。

---

## 6. Doxygen 集成：实测事实、自动目录与版本陷阱

### 6.1 已实测的能力（doxygen-trace，详见 `02-doxygen-integration.md`）

- **1.18.0 原生**识别 `\requirement`、`\satisfies`、`\verifies`；本机官方 macOS arm64 构建 `8e760943…`。默认 `GENERATE_REQUIREMENTS=YES`。有引用无声明：成员 XML 保留悬空 `<satisfies><requirement refid="…"/></satisfies>`，告警 `Reference to unknown requirement '<id>' found`，无实体/无聚合 `requirements.xml`/详细文档不显示；默认 `WARN_AS_ERROR=NO` 仍 rc=0，**CI 必须 `WARN_AS_ERROR=YES` 并查 rc 与日志**。
- **结构映射**：代码成员里的 `refid="requirement__…-003"` 是 Doxygen 内部派生 compound id，**不是原始 LLR 编号**，必须经需求 compound `id`/`compoundname` 或聚合列表映射到 `SSY-LLR-003`。聚合 `<requirement refid="SSY-LLR-003">` 用原始编号，列全部声明需求；仅被引用者带 `<satisfiedby refid="成员id">符号</satisfiedby>`（成员 id 不是需求号）。缺口由快照全量清单减去已解析边得到，不能只数标签。
- **多 ID 陷阱**：原生每条 `@satisfies` 只认一个 ID；两行重复两个 `@satisfies` 才产生两个关系；`@satisfies ID1, ID2` 或空格分隔只认 `ID1`，后续被当元素描述文字，**第二个 ID 静默漏掉**。`\satisfies` 与 `@satisfies` 等价；`(短描述)` 只是首个关系的描述。跨版本最稳规范：**一行一条、一条一个 ID**；存量逗号/空格多 ID 必须先盘点、显式迁移/处理，不能靠 Doxygen 原生拆。
- **XML 定位边界**：XML 给文件/成员/函数体位置、符号名/签名、规范化文档；**不提供每条 `@satisfies` 的源码行号/注释跨度**，`XML_PROGRAMLISTING` 实测省略纯注释行。精确标签行、注释范围、规范 lint 须独立源码感知扫描补充，且不得覆盖 Doxygen 结构化关系；本机合成 ADM 的逐标签行号由引擎自带扫描器产生（不是 Doxygen 原生输出）。
- **1.9.8 无原生**：裸 `@satisfies` 报 unknown command（默认 rc=0；`WARN_AS_ERROR=YES` rc=1）；把 1.18 的生成目录喂它 **rc=0/无告警/无实体，静默无效**。旧版唯一实测降级：无参数别名 `ALIASES += "satisfies=\xrefitem satisfies \"Satisfies\" \"Requirement References\""` → `<xrefsect>` 自由文本，无 ID 属性/需求实体/目录/`satisfiedby`/缺口。带 `{1}` 参数别名需 `@satisfies{…}` 花括号写法与存量不兼容，不推荐。**1.18 若载入同名 `satisfies` 别名会静默覆盖内建**，原生 Doxygenfile 必须显式 `ALIASES` 空。只确认 1.18.0 有、1.9.8 无，不外推 1.17/1.8。

### 6.2 自动生成 Doxygen 需求目录（用户新需求）

**做法已实测可行**：业务源码只保留 `@satisfies`，不改一行；在受控快照上用纯标准库生成器产出独立、只含注释的 `.dox`，纳入 Doxygen `INPUT`。真实合成 lab 的生成结果形状（不是伪代码）：

```doxygen
/// @requirement SSY-LLR-001 (Low fuel caution)
///
/// When fuel quantity falls below the caution threshold, the crew shall receive a caution.
```

- 每个范围内 LLR（含缺口、无 `@satisfies` 的）恰好一条 `///` 块声明，块间空行；无需函数/`page`/`symbol`、不生成假 `.h`。实测 `INPUT=src generated/requirements.dox`、`FILE_PATTERNS=*.c *.h *.dox`、`RECURSIVE=YES`、`EXTRACT_ALL/STATIC=YES`、`GENERATE_HTML/LATEX=NO`、`GENERATE_XML=YES`、`XML_OUTPUT=xml`、`GENERATE_REQUIREMENTS=YES`、`REQ_TRACEABILITY_INFO=YES`、独立 `WARN_LOGFILE`、`WARN_AS_ERROR=YES`、`ALIASES` 空，得到 rc=0、告警 0 字节；聚合 `requirements.xml` 列全部声明，`<satisfiedby>` 仅给被引用者。`GENERATE_REQUIREMENTS=NO` 实测不生成聚合 `requirements.xml`，故必须 YES；`REQ_TRACEABILITY_INFO=NO` 对 XML 影响未单独隔离，保持 YES。生成 `.dox` 与输出目录分离，禁止被 `EXCLUDE` 排除。
- **安全与确定性**：标题 `(title)` 只对白名单字符内联；有 markup 风险的标题/正文用 `/// Title: …`/正文转义（`@→@@`、`\→\\`、`&<> → &amp;&lt;&gt;`），每行强制 `/// ` 前缀，实测不产生伪 `@requirement`/命令/`<script>`；`*/` 不会闭合行注释。展示 XML 会规范化空白/可能插入零宽字符，**不是原 CSV 逐字节备份**；精确标题/正文/模块/版本/对象号/状态/时间以 `doorsSnapshot` 为准。生成器按 `(ID.casefold(), ID)` 排序、无时间/随机、同输入同字节，输入行序无关；合成实验快照生成哈希 `1830fc90…`，ADM 演示快照生成 12 条 `requirements.dox` 哈希 `24d237e7…` 与独立生成器逐字节一致。
- **失败闭环（实测）**：原型生成器拒绝空/空白/非法/超长 ID、大小写折叠重复、非法控制字符、坏 CSV/错表头/坏引号，rc=2、不创建/不覆盖旧输出；Doxygen 自身对重复声明只保留首条并告警（默认 rc0），空 `@requirement` 会 cascade 且产出空名坏文件（默认 rc0）——**不能绕过生成器把坏输入直接交 Doxygen**。`WARN_AS_ERROR=YES` 对未知引用 rc=1、中止无可信 XML。快照 ID、生成器版本/摘要、`.dox` 哈希须入 codeSnapshot/manifest；与 Engine 实际快照不符拒绝发布。
- **职责边界**：目录只解决“引用目标存在”/让 Doxygen 原生实体覆盖全部 LLR；**不证明语义或与 DOORS 内容同步**、不是需求权威、不是代码作者声明、不是 DOORS 写回；目录失效/陈旧不得使 Engine 判定从“权威快照精确匹配”改为“Doxygen 没报 unknown 就算有效”。缺口/孤立仍由 Engine 对权威快照算。

---

## 7. 最终实测状态、独立验证闭环与仍待现场验证的边界

### 7.1 最终交付状态（截至 R4 冻结终态）

| 事项 | 状态（据实） | 说明/仍待验证 |
|---|---|---|
| 引擎在合成 ADM 上的构建/校验（R4 冻结） | **已实测**：**299 stdlib tests OK**（原 v1 117 + 红队回归 23 + GTest 域 159）；与 `expected-trace.json` 逐项差异 0；固定断言 12/10/2(008,009)/14/1/15/83.3；最终模型 SHA `524f4012…716e39`、`generatedAt 2026-12-17T04:53:14Z`；`verify` 对该模型 rc0 | 由**引擎自带词法扫描器**直接扫描合成源码；是实际运行的合成数据，不是真实 DOORS/适航证据。旧 R1 基线 117 时模型哈希 `2edd708a…` 仅历史证据 |
| 独立红队验证（最终 R4） | **独立复测通过（限核心验收范围）**：RT-01..08 全部 Closed，无开放发现；R1 曾发现 HIGH 语句误锚（6 个 exploit + 扩展 corpus）与 MEDIUM CSV 公式注入、`verify` NaN/超长整数等及 LOW 问题，R2–R4 独立多轮复测关闭；详见 §7.2 | 独立报告 SHA `30c5fb12c…f634d`，对应 R4 最终冻结快照 04:53:24Z；不是需求正确性、目标平台/真实 DOORS、认证或“适航无缺陷”声明；其范围外项目见报告 §6 |
| 引擎自动需求目录 | **已实测**：12 条声明含 gaps；与独立生成器逐字节一致（SHA `24d237e7…073f`）；`generate-doxygen-catalog` 失败闭环与测试保持 | `doxygen/tools` 独立生成器 12 tests，`doors` 44 tests（rc1 终态；R4 时 25），`research/gtest` 28 tests（红队基线抽样可复现） |
| Doxygen 1.18.0 原生/目录/1.9.8 对照 | **已实测（仅 macOS 26.3 arm64 官方构建）**：5 条独立合成 lab 原生闭环；ADM 真实重跑由独立桥完成，见下行 | Windows/Linux、目标 CI 包、1.8/1.17、C++ 外语言未测；不得外推最低版本/目标平台。ADM 逗号多 ID 不是原生行为：原生只认首 ID，故 native 比 direct 少一边 |
| 独立 Doxygen XML 桥 `bridges/doxygen_xml/**` | **已实测独立交付，尚未接入主引擎**：27 tests 通过；用官方 Doxygen 1.18.0 真实重跑 fuel（5 条）与 **ADM（12 条）**；ADM native **13 valid / 2 gaps / 1 orphan / total 14**，对账 direct：11 match / 1 mismatch（`SSY-LLR-011` 的 `adm_alert_update` 位置在 native 丢失），native vs direct valid 13 vs14；模型 `6ba87934…`、对账报告 SHA `19ce7136…` | **主 `engine verify` 对桥模型仍 rc1**：桥的 `tag="doxygen:satisfies"` 与 `tagLine/commentStartLine/commentEndLine=null` 不满足 v1 schema（ADM 56 条、lab 4 条 ERROR；不是统计/哈希问题）。桥自验 rc0 只证明其独立契约；待 engine 兼容 `profile: traceweave/v1+doxygen-native-xml` 或源码扫描补全层。**不宣称主流水线已接 Doxygen 原生/XML 桥**；桥的更多范围限制见 `bridges/doxygen_xml/README.md` §5–7 |
| 引擎可选 GTest 测试追溯域 | **已实现并实测（engine 内部，非 v1 核心覆盖）**：`import-gtest`/`report-gtest`/`verify`/`export-* --include-tests`；可选 `tests`/`testCases`/`testRuns` 与 `stats.tests`；159 个 GTest 域测试通过（总 299）；四份真实 GTest 1.18.0 XML/注册清单和 `engine/demo/gtest` 合成数据使用；研究原型 28 tests 独立保留 | 所有 `@verifies` 仍是 `candidate-unapproved` 候选声明，无批准/评审流；`tests.verificationCases` 恒空+`not_collected`，`coverageRuns` 未实现；**未接 Web/真实 CI/DOORS 测试模块**，不验证二进制真实来源或 commit，不执行测试；执行状态 `all_passed` 等仅执行事实，不是“已验证”。原生桥缺 profile 与 GTest 域无关，GTest 域是另一项已接入能力 |
| GTest 独立研究原型与报告 | `research/gtest/**`：官方 GoogleTest v1.18.0 真编译运行四份 XML/注册清单，`tw_gtest.py` **28 unittest OK**；报告 05 定稿 404 行；恢复核验修复两处缺陷（repeat manifest filter 与 `--gtest_filter` 不一致拒绝、scan 有 error issue 时 CLI rc1）并补测通过 | 研究原型是 engine 可选域的上游依据之一，但二者非同一实现；真实目标 CI/Windows/航电测试证据/工具鉴定未验证；`05` 与 `engine/README.md` §11 为准 |
| DOORS Classic 8.3/9.2 接入 | **未验证（仍未实机）** | 无真实 DOORS 环境；`doors/export_llr_csv.dxl` 是未编译/未运行的参考模板；rc1 `doors` 44 tests（R4 时 25）仅证明合成 CSV 约定/静态检查，不证明 DXL 运行/BOM 写入/动态属性/基线加载/`-batch`。须按 `01` §11 现场验收；不因引擎/前端验收通过而改变 |
| DXL 路线事实（官方/调研） | 已核对官方/公开资料：DOORS Classic 客户端/服务器分离；DXL 运行在 Windows 客户端运行时；推荐 `-batch`+受控外部包装器；不直读 DB/抓包/触发主链；RIF 1.2 自 9.2.0.1（9.2.0.0 缺陷多）；ReqIF 1.0 到 9.4 才引入；DXL 内建 security 官方要求 9.3+，旧版靠 OS ACL/专用低账户 | 8.3/9.2 具体 API/补丁行为须现场实测；不把 9.7 文档当 8.3/9.2 运行结果 |
| 界面与可选 VS Code 薄壳 | **rc2 当前交付已实测**：`studio/**` Quiet Precision 浅色 rc2 五导航（总览/追溯工作台/覆盖与缺口/证据报告/**聚焦追溯**）+「导入项目」，独立 QA **276/276** 通过（generatedAt 2026-12-17T08:41:30.742Z；R4 四视图 121/121、rc1 五导航含旧需求全景 247/247 为历史）；6k 合成用例 S 32/32、boot 477/search 15/hubSelect 22/DOM 603 为同 dist 参考（指南首次 run 474/29/31，非 SLA）。旧模型 `524f4012…` 仍为基础；`web/**` 功能基线 **30/30**；`vscode-extension/**` 真实可安装 VSIX（`dist/ssy-traceweave-shell-0.1.0.vsix`，27 条目约 1.88 MB，SHA `720e1a78…`），真实 VS Code 1.151.0 CLI 安装成功、unit `24/24`、extension-host integration `18/18`；只读 canonical 模型 | 不宣称完整 Lighthouse/axe/WCAG 全量符合或真实用户研究；studio 为浅色旗舰、**无独立深色主题切换**（代码区为唯一深色工作表面），web 是备选功能基线。VSIX 私有原型未 Marketplace 上架/签名，薄壳不直连 DOORS/Doxygen、不重算规则；其分发副本如仍是旧哈希模型，以最终 `engine/build/demo` 与 studio/web 集成为准 |
| DO-330 工具资格材料包（最终回填） | `docs/qualification/**`：13 Markdown + 1 自检脚本（另有 `08-…matrix.csv` 与 examples）；自检 exit0；矩阵 **44 条唯一需求**：`DEV_CANDIDATE_PASS 21`、`DEV_VERIFIED_REDTEAM_CLOSED 7`（开发候选证据合计 **28**）、`PARTIAL_DEV_ONLY 5`、`NOT_VERIFIED 7`、`NOT_IMPLEMENTED 4`、`FAIL_OPEN 0`。`10-r4-final-verification-closure.md` 保留 R1→R4 关闭史；`TW-SAF-011` closed、`TW-FUN-018` NOT_VERIFIED（GTest 域仅辅助运行/导出自带测试，未受红队独立领域审查）。**全部 DRAFT/TEMPLATE/EXAMPLE，未评审/未签批、未获正式资格/TQL、非资格证据；redteam closed 只是开发候选证据** | 资格由申请人/PSAC/QA/局方按用途与正式独立验证判定；材料包自检通过≠资格通过 |
| 真实项目规模/性能、目标平台与真实证据 | **未验证** | 仅合成/研究输入；Windows/Linux 官方 Doxygen/DXL 运行、真实 CI、真实仓库规模性能、真实航电测试证据均待现场试点；红队范围只覆盖 R4 engine 核心验收，不认证产品整体 |

### 7.2 独立验证闭环：R1 发现问题 → 定向修复 → R4 复测关闭（值得保留的工程案例）

- **独立性**：`evidence-redteam` 不参与开发，只写自有 `verification/redteam/**` 与报告；对比原始只读快照、P0 修复快照、R3 冻结快照与 R4 最终快照，逐轮复测不混用 worktree。**R1 基线未通过**：当时 `117 tests OK`，但红队自写对抗探针复现 HIGH **RT-01 普通语句误锚**——`@satisfies` 写在 `x = 1;`、`x++`、`obj.reset()`、`LOG("hi")`、`retry:` 等前被误认为变量/函数声明并计入 linked，缺口静默变 covered、issues=0；“全绿”不证明声明成立，这正是保留独立对抗测试的原因。
- **修复与复测**：R2 首先关闭 RT-01；R3 复测关闭 RT-02 CSV 公式注入（导出文本可逆保护，模型不改）、RT-03/04 `verify` 非有限数/超长整数、RT-05/06/07 尾部 NUL/symlink/CSV NUL 等，并新发现 LOW RT-08 无写端 FIFO 阻塞（当时有条件通过）；engine-dev 针对 RT-08 做 `O_NONBLOCK`/仅普通文件拒绝定向热修后，**R4（最终 04:53:24Z 冻结/04:54:38Z 只读复制）**红队独立探针与自带 **299 tests OK**、demo 四产物重建逐字节一致、确定性/原子写/catalog 正例均通过：**RT-01..08 全部 Closed，无开放 Blocker/High/Medium/Low 发现，核心验收结论“通过”**。代码修复落点包括 `tests/test_redteam_regressions.py`（23 tests）与 `engine/README.md` §8.1；历史基线与全部证据保留在 `verification/redteam/**` 和 [独立红队最终报告](../verification/evidence-redteam-report.md)（232 行，SHA-256 `30c5fb12c580cf90e9b471e181d1a98393fa00c4f2882e47bbae9a586d9f634d`）。
- **结论的边界**：通过仅指最终 R4 冻结快照在红队核心验收范围（引擎 CLI/导入/安全/导出等）可验收，不等同需求正确性、适航/认证、真实 DOORS/Doxygen/Windows、其他模块（studio/web/VSIX）质量或未来快照。未覆盖与残余限制见报告 §6。本条是团队工程验证闭环，不是局方审定发现。

**交付边界三不**：不接触真实 DOORS；不执行真实 DXL；不构成 DO-178C Level C 工具鉴定、需求覆盖证明或适航批准。合成 ADM、Doxygen 合成 lab、GTest 合成夹具/演示、桥的 ADM 对账都是演示/研究数据，不得用于真实项目或符合性判断。

### 7.3 R4 后新增工作流（rc1 引入、rc2 当前首选沿用；不改变 R4 冻结事实、不构成工具资格扩展）

**发布终态（rc2 当前，rc1 历史冻结）**：`ssy-traceweave-0.1.0-rc2`（当前内网试用首选，非认证正式版；`builtAtUtc 2026-12-17T08:56:45Z`；`final-frozen-deliverable`、`current:true`、`deliverable:true`，supersedes rc1 for new trials）主归档 [release/ssy-traceweave-0.1.0-rc2.zip](../../release/ssy-traceweave-0.1.0-rc2.zip)：**49,775,340 B**，SHA-256 `e88e72af3e9202a427ee327fa18543bd5728cc8b789d426f44dfb2cebe68e8fb`；备选 tar.gz **49,337,779 B**，SHA-256 `38687524b3ce313e9e9153b66f93f0d2f96314892d17ae59c6a08827de298fe0`；rc2 包内指南 **1,411,699 B**，SHA-256 `f6f8e42782a94cafff70b39ecb59ba503aaba674711f36c1c8597d381bcaef32`（[包内](../../release/ssy-traceweave-0.1.0-rc2/DEPLOYMENT-AND-USAGE-GUIDE.html)、[根副本](../../DEPLOYMENT-AND-USAGE-GUIDE-rc2.html)、[构建源](../../deployment-guide/DEPLOYMENT-AND-USAGE-GUIDE-rc2.html)）；机器索引 [`release/LATEST.json`](../../release/LATEST.json)、摘要 [`release/README.md`](../../release/README.md)。rc2 旗舰 dist `studio/dist/index.html` **1,071,054 B、SHA-256 `bea3892d…e07172`**、QA **276/276**（generatedAt 08:41:30.742Z；legacy 121 + 新/改写155）；干净解压自检 **9/9 套件 590 通过 + 1 项环境相关自动 SKIP、0 失败、浏览器冒烟 17/17**；第五导航以 **「聚焦追溯」**（检索优先+局部证据链/分页）取代旧四列全景，并做 **6,000 条合成需求**规模验证（QA S32/32；参考 boot477/search15/hubSelect22/DOM603 同 dist，指南首次run474/29/31，均非SLA；大夹具不随 dist/包）。
**历史冻结（rc1，immutable，仍可下载，不重建/不覆盖）**：`ssy-traceweave-0.1.0-rc1`，`builtAtUtc 2026-12-17T08:19:38Z`；zip 48,518,411 B SHA-256 `756347d0aed7a6ca9935b4462f888a99b0b5169fbb979a13878e9e9f617d42e2`；tar.gz 48,096,062 B SHA-256 `3373aa480c830c869e3246eee178ab3a9f9b3fd712dfae3dc39b307b918bb508`；指南 1,375,862 B SHA-256 `ab8685a45abf732609ce36347faba1a3d870c0f73951212c77dc4c82e2261bdd`（历史快照见 [release/history/rc1/README.md](../../release/history/rc1/README.md)）。rc1/rc2 打包同一 R4 冻结引擎/模型（299 tests、`524f4012…` 不变）；**不改变 R4 冻结事实/红队结论，不构成 DO-330 资格基线或范围扩展，全部新工作流仍 DRAFT/原型/候选、未鉴定**。

| R4 后新增工作流 | 已交付/实测 | 状态与边界 |
|---|---|---|
| **CMake 项目导入** `project_import/**` | **26 tests**；真实 CMake configure + File API 读取按选定 preset 的编译配置，映射 targets/纳入与排除源码，隔离 stage 后调用冻结 engine 生成证据 | 实测限本机 macOS + CMake 4.3.3 + Ninja 1.13.2 的合成 ADM 三套 preset；未验证 Windows/其它生成器/真实项目；不执行不可信任意构建、不替代正式 build evidence |
| **DOORS 交接 / Onboarding** `onboarding/**`（提案 06） | **29 tests**；四类对账（已匹配/DOORS 需求缺口/代码未知引用/未标注源码）；仅对人工判定的“真新增候选”导出待回填候选补录建议（`PROPOSED_NOT_APPROVED`，默认零候选） | 不是向 DOORS 导入/写入，不自动创建、修改、审批需求，不是可导入 DOORS 文件；未知引用必须人工判定，不自动猜笔误或新需求；未连真实 DOORS |
| **三层需求与层级追溯** `hierarchy/**` | **78 tests**；R4 base 上只读叠加 `hierarchy` overlay：合成 **TOP 4 / HLR 8 / LLR 12（24 节点、3 层、25 条 trace links）**；层间 links 仅取自受控 `doors-trace-links-v1` 导出，base 的 LLR、`@satisfies` 与统计原样不动 | `hierarchy/` 自带样例为 24 节点合成演示（不当作全量铺图）；rc2 的 6k 合成规模验证由独立 `scale_lab`+「聚焦追溯」完成（QA S 32/32，非真实项目/SLA）；不按 ID/标题相似自动补边；未连真实 DOORS trace links；不是对 R4 模型或资格范围的改写 |
| **DOORS 快照自动化同步原型** `doors_sync/**`（提案 08） | **48 tests** 的 Python 协议/状态机/幂等验收/审计原型：离线 Sync Coordinator 以异步 `queue/` 请求（立即/定时共用）→ Windows 导出代理回写 `inbox/` → watcher 验哈希/CSV/全模块后 `verified/staged` → **有权限审阅人 `activate` 才成 active** | 仅合成协议层实测；`doors_sync/windows/**`、PowerShell/任务计划、`doors.exe -batch` 与 DXL 为 **`TEMPLATE_UNVERIFIED`**，真实 Windows/DOORS 8.3/9.2 未实机；不是实时/直连、不认证来源；`CURRENT` 仅显式 working-preview、不自动成 active |
| **rc2 当前集成与继承验收** | 旗舰 **QA 276/276**（rc2，generatedAt 08:41:30.742Z；旧 R4 四视图 121/121、rc1 247/247 保留为历史）；浏览器冒烟 **17/17**、干净解压自检 **9/9 套件 590 通过 + 1 项环境相关自动 SKIP、0 失败**；rc2 第五导航改「聚焦追溯」，6k（5,000–6,000）合成需求验证 QA S 32/32、参考指标 boot477/search15/hubSelect22/DOM603（同 dist；首次 run 474/29/31，非 SLA，6k 大夹具不随包）；`doors` 套件 **44 tests**（R4 时25，仍合成/静态非实机）；独立用户试用报告 431 行为 **rc1 历史**（rc2 Safari 真实复测未形成最终结论；rc2 仅无头 Chromium/6k 合成） | 自动/6k 合成基准/试用不等同完整 WCAG、真实用户研究、真实项目 SLA 或适航证据；新功能仍开发候选，不计入 R4 红队/DO-330 资格结论。**rc2 为当前 final-frozen；rc1 历史冻结仍可下载；后续修改另起 rc3+，不再重打 rc1/rc2**。 |

---

## 8. 验证/测试追溯：独立扩展域（不与实现声明混算）

> 最终状态：已作为 **engine 的可选测试追溯域**实现（159 个 GTest 域测试，合计 299）；研究原型 `research/gtest/**` 28 tests 保留为独立上游佐证。v1 核心数字不含测试数据；[`05-test-traceability.md`](05-test-traceability.md)（定稿）与 `engine/README.md` §11 是详细来源。以下为关键事实/边界。

- **两条关系、两套指标**：实现 `@satisfies`（LLR↔代码位置）与验证 `@verifies`（LLR↔测试用例/测试代码）**分开的边、分开的统计口径**。`@satisfies` 不能充当测试证据；`@verifies` 不写入 `codeLocations`、不改 v1 的 covered/gaps/coveragePct。测试通过是某次运行的执行证据，**不自动等于需求验证充分**；未收集≠无测试，已映射未运行≠通过，跳过/禁用≠通过。
- **GTest v1.18.0（2026-08-10 release）本机真编译运行 XML 的坑**（gtest-trace 实测，非文档推测）：正常 9 条 = passed 6/failed 1/skipped 1/disabled 1；**failed 条目仍 `status="run" result="completed"`，必须看 `<failure>` 子元素**；`GTEST_SKIP()`=`status="run" result="skipped"`+`<skipped>`；`DISABLED_`=`status="notrun" result="suppressed"`+timestamp 1970、根 `disabled=1`；加 `--gtest_also_run_disabled_tests` 后该项可 `status="run" result="completed"` 真通过但根 `disabled` 仍=1；`TEST_P` 实例 `classname="BoundaryValues/ParamAltitude"`、`name="ClampHonorsBoundaries/Bound0"`、`value_param="0"`，模板注解适用全部实例；`--gtest_filter=AltitudeTest.*` 的 XML 只含 2 条，**被滤掉者根本不在 XML，绝不能当 passed**；`--gtest_repeat=2` 控制台两次 Repeating 但 XML 仍只 1 条 testcase，不能靠合并 XML 重建重试。
- **Doxygen 1.18 的 `@verifies`**：原生命令 `\verifies <req-id> [(short description)]` 实测放在 `TEST/TEST_F/TEST_P` 宏前可从 XML 得 `<verifies><requirement refid="内部id">`（无 `@requirement` 会告警，可用需求目录补声明）；但它把宏当伪函数（`<name>TEST</name><argsstring>(AltitudeTest, StepWithinRange)</argsstring>`），**不是 GTest 运行时全名、不区分子实例**。所以 Doxygen 静态关系只作模板层线索；运行时 join 必须用源码感知扫描 + 真实二进制 `--gtest_list_tests` 注册清单。
- **数据契约与实现状态（最终）**：`tests` / `testCases` / `testRuns` 已作为向后兼容可选顶层键接入 engine（`import-gtest` 写出，`schemaVersion` 仍 `traceweave/v1`，`verify` 重算校验，`report-gtest` 出 Markdown，`export-csv/html --include-tests` 附加输出且默认导出逐字节不变；顶层既有键顺序与 v1 统计保持）。`tests` 放 GTest 源模板/注解、收集元数据与派生投影；`testCases` 放精确二进制注册实例（`fullName`、`binarySha256`）；`testRuns` 放运行 XML/日志哈希、manifest、逐实例 outcome 六态 **passed/failed/skipped/disabled/notrun/error**。**join 必须 `(binarySha256, fullName)`，不能全局裸 `Suite.Name`**（跨二进制可重名）；被过滤掉的已注册实例必须由注册清单期望集投影为 `notrun`。稳定“验证用例身份” **`verificationCaseId`** 仅为字段提案（放 `tests.verificationCases`），当前该数组为空且 `collection.verificationCases="not_collected"`（受控测试规格导入未实现，不能把空数组当“没有已批准用例”）。研究原型实测 LLR 投影（合成夹具）：003 all_passed、004 all_passed、005 failed、006 incomplete(skipped+disabled)、007 all_passed、008 no_tests；过滤运行仍期望 9 实例，003 incomplete、005/006/007 notrun，不出现假通过。**已实测：engine GTest 域 159 tests（总 299）、四份真实 GTest 1.18.0 XML/manifest/注册清单导入、`engine/build/gtest-demo/`；未实现/不宣称：Web/Studio 测试视图、真实 CI/目标 Windows、DOORS 测试模块或受控映射导入、批准/评审工作流（全部 candidate）、CI 签名、重试/新鲜度/TTL/交叉覆盖治理、GTest JSON/JUnit/CTest/Bazel 导入、执行测试、`coverageRuns` 结构覆盖导入。** 仍全部是候选声明+执行事实，不叫“已验证”。
- **DOORS 测试模块/链接边界**：测试规程/用例/预期结果若有 DOORS formal modules，需单独的只读 `doorsTestSnapshot`，与 LLR 快照分开；DOORS links 与 `@verifies` 冲突并存呈报，不静默合并；未经评审的标签/链接只是候选，不等于验证结果。
- **GTest 资质与生成测试可控性**：GTest 只是编写/执行框架，不自动合格；若仅辅助测试且输出仍由人工审阅/独立确认，通常不因此单独认证；若替代人工验证或审定直接依赖其判定/输出，项目需按 DO-178C/DO-330 做工具评估/资格，TQL 与范围由 PSAC/当局确定。生成式 AI/模板辅助测试只能是待评审草稿：受控模板/生成器版本、种子、输入记录、人工审核、配置管理、可复现，期望结果应来自 LLR/测试规程而非实现自身；**不得自动获得“经评审验证关系”状态，不得因“AI 生成且通过”就主张独立验证**；不得自动改需求/自动写 DOORS。研究原型只支持 `TEST/TEST_F/TEST_P` 单文件扫描，不做批准评审流/多运行时效/重试/交叉覆盖，不能当生产。
- **实现边界与下一步**：引擎可选域与 Markdown/CSV/HTML 附加导出已落地；独立 Web 测试视图、批准评审流、真实 CI 运行、DOORS 测试模块/受控映射、`coverageRuns` 与结构覆盖仍是后续。Web 将来实现测试视图时须与实现追溯分标签/分口径，显示数据来源/运行哈希和“执行事实≠验证结论”，禁止绿色一键“已验证”；QA/局方按用途决定是否及如何用于验证证据，GTest/TraceWeave 均不自动获得资格。

---

## 9. 合规、安全与审计定位（摘要）

- **三层结论分离**（详见 `04-assurance.md`）：L1 机器可观察事实（来源/哈希/标签/符号/行/缺口）由平台计算呈现；L2 工程判定（LLR 已由代码实现、缺口处置合理、验证充分）由具名、独立、有资质人员按批准流程作出；L3 适航符合性由局方/授权代表依据适用法规和审定基础判断。平台只提供 L1 材料，不把 L1 渲染成 L3 结论。
- **Level C 语境**：团队口述 DO-178C Level C；公开框架（FAA AC 20-115D 等）与标准正文适用性以正式标准/项目 PSAC 为准。TraceWeave 只覆盖 **LLR↔源码锚点** 这一证据切片，不能宣称 HLR↔LLR、需求↔测试、结构覆盖或其他生命周期数据完整。工具是否需独立资格（DO-330/TQL）取决于用途，由申请人/QA/局方判定；本报告/原型不是工具鉴定或适航批准。
- **安全设计**（详见 `04`）：气隙静态前端无 CDN/无遥测/无外部字体或请求；严格 CSP；需求正文、DOORS 字段、源码注释、CSV/XML 全当不可信文本转义/不执行；原型引擎不访问网络；DXL 只读/最低权限/凭据不写脚本或计划任务；产物只读、原子发布、内容哈希、回退不覆盖旧包。`codeContents` 演示便利≠生产默认；完整源码打包由分类批准。SHA-256 只保证内容一致性，不等于真实性/防抵赖；发布审批/签名按组织既有机制另行提供。
- **审计可复核**：报告/UI 每个数字可下钻到来源模型记录与快照/提交/工具版本/哈希；`verify` 重算模型自洽与统计；正式审计包宜含原始输入、清单、生成器/规则版本、原始警告日志与复算命令。合成演示模型带 `demo:true` 与每页合成标识；真实构建不得自动带演示标。

---

## 10. 路线图与退出标准

| 阶段 | 内容 | 退出标准 |
|---|---|---|
| **0–2 天：合成 ADM 端到端演示（已交付，R4 终态）** | 合成 ADM 夹具 + 引擎 CLI（最终 299 tests，含 GTest 可选域 159）+ `traceweave/v1` canonical model + 最终 `studio/**`/备选 `web/**`/审计导出 + VSIX 薄壳；独立 Doxygen 1.18/1.9.8 合成 lab + 独立 Doxygen XML 桥；DOORS 参考模板与 CSV 校验器；GTest 研究原型 | 最终模型 SHA `524f4012…716e39`、ADM expected 差异 0、固定断言/哈希可复算；独立红队 R4 核心范围通过 RT-01..08 Closed；studio QA 121/121、web 30/30、VSIX 24/24+18/18；演示显式 `demo:true`/横幅；Doxygen 原生桥独立实测但主 engine verify 未适配（rc1），未接主流水线；所有材料明确**合成、未连接真实 DOORS、声明≠验证、非认证** |
| **2–6 周：真实环境最小试点** | 用真实非生产优先 DOORS 测试模块验证只读 DXL（API/BOM/动态属性/基线/权限/耗时）与 `-batch`；确定 LLR 属性/范围/编号规则；核对真实仓库/真实 Doxygen 版本与目标 OS 官方构建；若获准则复测 Doxygen 1.18 原生+自动目录，否则明确降级模式；真实基线+CI 干净提交配对包、人工抽样核对、性能测量、失败注入/回退/安全/数据分类评审 | 真实 DOORS 只读导出成功且无写入、权限合规；真实 Doxygen codeSnapshot 可用；人工核对样本无未解释差异（差异均 issue/根因）；至少一份真实基线配对包全流程/重算/只读托管/审计导出通过；坏输入/失败注入不产坏包且可回退；QA/局方预审措辞；据实 go/no-go；关键真实环境不可得则不得以合成结果代替通过 |
| **生产化（试点通过后）** | 工具自身配置管理/版本化/迁移、离线包校验/签名（按需）/SBOM/许可、安装与运维/培训/支持；DOORS 导出与基线-代码标签配对治理、异常 triage 接入既有评审；性能容量按实测优化；向申请人/QA/局方提交预期用途/限制/人工复核点，落实工具资质判定结论；测试域独立批准后并入 | 生产部署支持/回退/备份/完整性演练达标；至少一个完整发布周期连续包可重现审阅；安全/分类/权限评审通过；QA/局方对预期用途/措辞/限制认可并留档资质判定；变更（DOORS/Doxygen/规则升级）有影响评估与重验证流程 |

---

## 11. 主要风险与开放问题（需现场/决策闭环）

| 风险/开放问题 | 影响 | 最低成本验证/默认对策 |
|---|---|---|
| 真实 DOORS 8.3/9.2 可用性未测：DXL API/动态属性/自绑定/BOM 写入/`-batch`/基线加载/补丁差异/性能 | 整套需求输入可能需改模板或降级 | 第 1 周非生产测试库由管理员协助只读 smoke test；模板明确为参考资产，不把本地 doors 测试（rc1 44 项）当 DOORS 验证；不直读 DB/不抓包 |
| DXL 政策与安全：8.3/9.2 无官方 9.3+ DXL security 控制；谁可运行/修改脚本；专用账户/许可 | 无法运行或安全不批准 | 用 OS ACL/受控目录/低权限专用账户/独立导出站；凭据注入不写脚本；管理员批准 |
| LLR 定制属性/范围/编号治理：字段名/类型、重复/改号/空、模块/基线 | 错配/误报缺口或孤立 | 字段/范围/序号规则现场配置版本化；重复/歧义显式；默认精确匹配不猜；需求/QA 抽样对账 |
| Doxygen 版本/平台与多 ID：仅 macOS 1.18/1.9.8 实测；Windows/Linux、旧版、存量逗号多 ID 或 `@requirement` 用法不明 | 选错路径、静默漏关系、告警误判 | 目标 OS 官方二进制复测；目标仓库版本/语法盘点；原生需一行一 ID；旧版只能显式降级；`WARN_AS_ERROR=YES`+扫描 lint；合成 ADM 数字不称原生输出 |
| 自动目录的失效/漂移/注入：目录快照旧、坏 ID、标题正文 markup、Doxygen 静默忽略/覆盖 | 看似有目标/坏产物 | 生成器 fail-closed/转义/确定性与 12 测试；快照 ID/哈希/版本绑定；`GENERATE_REQUIREMENTS=YES`、`ALIASES` 空、`WARN_AS_ERROR=YES`；不绕过生成器；目录不证明语义/同步 |
| GTest/测试追溯误用：测试通过/跳过/被过滤/禁用/重试误判；生成测试独立性；资质 | 假验证、审计风险 | engine 可选域已做 XML 六态、注册清单期望集、`(binarySha256, fullName)` join；与实现域分离；关系仍 candidate、执行事实不叫“verified”；未接 Web/真实 CI/DOORS，批准流/TTL/重试治理仅后续；QA/局方定资质；生成测试只作待审草稿 |
| 数据分类与源码扩散：`codeContents`/DOORS 文本/路径进产物 | 泄密/合规 | 演示才含完整源码；真实按批准删/换受控片段；最小字段导出；产物库只读权限/留存；无外联 |
| 工具资质与过度声称：`coveragePct`/“追溯完成”误读 | 审定/信誉风险 | 所有 UI/导出写明只为声明覆盖；三层结论分离；资格由 PSAC/QA/局方；`04` 清单与评审 |
| 规模/目标机兼容/长期维护：真实模块大、旧 Python/浏览器、CI 限制 | 体验与上线节奏 | 首版全量重算、静态分片；试点实测导出/Doxygen/引擎耗时；Engine 仅 stdlib 目标 Python≥3.10；生产化配置管理/回退 |

---

## 12. 结论与建议下一步

SSY TraceWeave 的价值不在于“多一个漂亮弹窗”，而在于把**人工标注线索变成可核验、可复算、可审计、可双向阅读的证据索引**，并把它的能力边界写在每一个像素里：**声明的归声明，执行的归执行，判定的归有权限的人。** 现有原型已用合成数据证明离线引擎、固定契约、自动目录与 Doxygen 1.18 原生能力的技术可行性；尚无任何真实 DOORS 8.3/9.2、Windows 或目标项目接入结论。

建议立即启动的下一步：

1. **批准 2–6 周真实环境最小试点**，优先安排非生产 DOORS 模块的只读 DXL smoke test 与真实仓库/目标 CI 的 Doxygen 版本复测；关键验收项见 `01` §11 与 `02` §7。
2. **提供四项现场输入**：真实 DOORS 版本/补丁与管理联系人、LLR 模块/编号属性/范围示例、目标代码仓库/语言/实际 Doxygen 版本与 CI 条件、数据分类/产物托管/可展示字段与 QA/局方对措辞的预审意见。
3. **先锁定主口径再扩展**：v1 仅 LLR↔代码声明追溯；自动需求目录与 Doxygen 1.18 原生路径按试点平台实测决定启用/降级；测试验证域按 `05` 与 QA 意见单独立项，不进入 v1 覆盖数字。任何真实结果回来前继续保留显式 `demo` 与合成标识，不对外把原型当现场效果。

---

## 配套章节导读（完整论证、实测原始证据与责任边界）

| 文档 | 内容 | 何时读 |
|---|---|---|
| [`01-doors-integration.md`](01-doors-integration.md) | DOORS Classic 8.3/9.2 离线集成：DXL 只读快照桥、`doors-csv-v1`、批处理/基线/权限、版本陷阱与现场验收清单；`doors/README.md` 为参考模板状态 | 部署试点/DOORS 管理员/安全 |
| [`02-doxygen-integration.md`](02-doxygen-integration.md) | Doxygen 1.18.0 vs 1.9.8 实测：原生 `@requirement/@satisfies/@verifies`、自动生成目录、XML/refid、安全转义、失败用例、旧版 ALIASES 降级；`doxygen/lab-require/`、`doxygen/lab/probes/` | 代码构建/CI/平台工程 |
| [`03-architecture.md`](03-architecture.md) | 架构详细草案：方案比较、逻辑/部署、数据身份/契约、权威边界、非功能、路线图、风险、验证测试扩展；本主方案由其浓缩 | 架构评审/实现 |
| [`04-assurance.md`](04-assurance.md) | 适航合规与安全：Level C 定位、三层结论、工具资格、人员/变更控制、证据完整性、离线 Web 安全、局方验收展示、红队风险 | QA/适航/局方/安全 |
| [`05-test-traceability.md`](05-test-traceability.md)（定稿，404 行）与 `research/gtest/`、`engine/README.md` §11 | GTest v1.18.0 实测 XML 行为、Doxygen `@verifies`、注册清单/运行对账、研究原型（28 tests）与资质/生成测试建议；最终 engine 可选 `tests`/`testCases`/`testRuns` 域（159 tests）以及未接 Web/真实 CI/DOORS、approval 候选等边界 | 测试验证/平台扩展评审 |
| [`06-project-import-and-doors-handoff.md`](06-project-import-and-doors-handoff.md)（251 行）与 `onboarding/README.md`、`project_import/README.md` | **R4 后新增**：CMake 项目导入（26 tests）→ 四类对账 → DOORS 交接中心/候选补录建议（onboarding 29 tests）；合成 ADM、无写 DOORS、不是自动导入 | 平台/需求管理/DOORS 管理员 |
| [`08-automated-doors-snapshot-sync.md`](08-automated-doors-snapshot-sync.md)（300 行）与 `doors_sync/README.md` | **R4 后新增**：DOORS 快照异步同步原型（48 tests）：请求队列、Windows 导出代理参考模板、watcher 验收 staged、人工 activate；真实 Windows/DXL 未实测 | 平台/DOORS 管理员/安全试点 |
| [`../usability/user-trial-report.md`](../usability/user-trial-report.md)（431 行，**rc1 历史报告**，不可当作 rc2 Safari 已验证）、[`../release/README.md`](../../release/README.md)、[`../release/LATEST.json`](../../release/LATEST.json) 与 [`../DEPLOYMENT-AND-USAGE-GUIDE-rc2.html`](../../DEPLOYMENT-AND-USAGE-GUIDE-rc2.html)（或 [`release 包内 rc2 指南`](../../release/ssy-traceweave-0.1.0-rc2/DEPLOYMENT-AND-USAGE-GUIDE.html)） | **当前 rc2 首选**发布摘要/机器索引与离线部署使用指南（`builtAtUtc 2026-12-17T08:56:45Z`，zip SHA `e88e72af…`、tar `38687524…`、指南 SHA `f6f8e427…`；rc2 `final-frozen-deliverable/current`，rc1 `756347d0…` 为历史冻结）；用户试用/复测为 rc1 历史（rc2 Safari 真实复测未形成最终结论） | 试用者/发布管理/局方预审 |
| [`../verification/evidence-redteam-report.md`](../verification/evidence-redteam-report.md)（232 行，SHA `30c5fb12c…f634d`）与 `verification/redteam/**` | 独立红队四阶段与 R4 最终核心验收结论；R1 HIGH 语句误锚等发现、修复与多轮复测关闭、残余未覆盖 §6；问题报告与回归证据 | QA/独立验证/局方预审 |
| [`../qualification/README.md`](../qualification/README.md)、[`../qualification/10-r4-final-verification-closure.md`](../qualification/10-r4-final-verification-closure.md) 与 `docs/qualification/**` | DO-330 材料包入口/最终回填：13 Markdown + 自检脚本、44 条需求终态（开发候选 28：21 PASS + 7 redteam closed；PARTIAL 5；NOT_VERIFIED 7；NOT_IMPLEMENTED 4；FAIL_OPEN 0）；仍 DRAFT/TEMPLATE、未获正式资格/TQL、不代表符合性 | 适航/质量/工具资格准备 |
| [`../design/ux-research-and-redesign-brief.md`](../design/ux-research-and-redesign-brief.md)、[`../design/scalable-trace-navigation.md`](../design/scalable-trace-navigation.md)（75,045 B，SHA `3d86ecac…`）、[`../scale_lab/README.md`](../../scale_lab/README.md)（28,766 B，SHA `8041f584…`）、`studio/README.md`、`web/README.md`、`vscode-extension/README.md` | Quiet Precision 设计依据与 rc2 可扩展“聚焦追溯”设计/6k 合成规模实验（大夹具不随包，非真实 SLA）；rc2 旗舰五导航+导入项目 QA **276/276**（rc1 历史 247/247、R4 四视图 121/121）；web 备选 30/30；VSIX 真实安装/单测24/集成18；仅浅色旗舰、无全站深色切换（代码区深色工作表面除外） | 产品/前端/局方预审 |
| 代码与产物证据 | `engine/README.md`（最终 299 测试、`traceweave/v1` 契约/CLI/边界/GTest 域 §11）、`engine/build/demo/*`（最终 SHA `524f4012…`）、`engine/build/gtest-demo/*`、`bridges/doxygen_xml/README.md`（27 tests，native 13 vs direct14，engine verify rc1）、`examples/air-data-monitor/expected-trace.json`、`doors/`、`doxygen/tools/`、`studio/`、`web/`、`vscode-extension/` | 复现/独立验证 |

*本主方案为决策与评审入口；凡与各章实测原始记录有出入，以原始证据与相应章节的最终记录为准，并在评审记录中勘正。*
