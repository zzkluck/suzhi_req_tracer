# TraceWeave 平台自管理需求基线 · 追溯指南（TRACEABILITY）

> **r8 实际验证结果**：本文件的 119 条正常 Python LLR 已在 r8 冻结基线中全部建立真实生产 `@satisfies` 与 CI passed `@verifies` 映射；其余 50 条保持显式缺口、不计通过。实际比例、真实 run 工件哈希与限制见 [VALIDATION-r8.md](VALIDATION-r8.md)。下文分类表为生成标注前冻结的分类基线，不追改历史口径。

> 状态快照：2026-12-22，基线提交 `adbbfc5`（main）之上编写；本目录为新建，不改动代码、测试或其他文档。
> 定位：TraceWeave 是**内部工程工具**，本基线不主张 DO-330/TQL 资格信用；生命周期与证据组织仅参照 DO-330 裁剪。资格边界见 [DO330-TAILORING.md](DO330-TAILORING.md)，缺口与待验证债务见 [GAP-REGISTER.md](GAP-REGISTER.md)。

## 1. 层级与 ID 范围

| 层级 | ID 范围 | 数量 | 作用 |
| --- | --- | ---: | --- |
| TOP 顶层目标 | `TW-TOP-001` – `TW-TOP-009` | 9 | 平台自管理的 9 个目标域（定位、不可变证据、自管理闭环、预置只读项目、源码输入、分析交付、安全只读、性能恢复、质量与诚实交付） |
| HLR 高层需求 | `TW-HLR-001` – `TW-HLR-031` | 31 | 可独立验收的能力域；每条至少连到一个 TOP |
| LLR 低层需求 | `TW-LLR-001` – `TW-LLR-169` | 169 | 具体、可验证的单一职责条目；每条连到一个主 HLR；非 Python 条目以中文标签开头 |
| links 追溯链接 | — | 200 | TOP→HLR 用 `derives`（31 条），HLR→LLR 用 `refines`（169 条）；方向恒为高层→低层，无悬空 |

关系模型：`TOP --derives--> HLR --refines--> LLR`。LLR 的 Content 首部标签表示其证据类别；未带标签的即“Python 已实现（正常条目）”，预期可被生产 Python 代码的 `@satisfies TW-LLR-xxx` 与 CI 真实 `passed` 的 `@verifies TW-LLR-xxx` 覆盖。

## 2. 目录结构与文件格式

```text
requirements/self/
  TOP.csv            两列 ID,Content，UTF-8 无 BOM，LF，RFC4180 引号
  HLR.csv            同上
  LLR.csv            同上；非 Python 条目的 Content 以中文标签开头
  links.csv          三列 SourceID,TargetID,Relation；UTF-8 无 BOM，CRLF（兼容旧 links parser）
docs/self/
  TRACEABILITY.md    本文件：层级、ID、分类清单、标注/CI 回填方法
  DO330-TAILORING.md 定位/非资格声明、DO-330 参照裁剪、TQL-5 假设、信任边界
  GAP-REGISTER.md    计划项、非目标、前端验证未接入、待验证债务与预计缺口规模
.local/self_req_build/  作者自检与生成脚本（.local 不入库、不提交；仅作复现/审计便利）
```

- TOP/HLR/LLR 走平台简化导入：表头 `ID,Content`（大小写不敏感），UTF-8（BOM 可选），LF/CRLF 均可，字段含逗号/引号时按 RFC4180 加引号。
- `links.csv` 不参与简化：必须是旧 `doors-trace-links-v1` 三列 `SourceID,TargetID,Relation`，本基线写成 UTF-8 无 BOM + CRLF；平台 `ingestion.requirements.validate_requirements` 校验通过。
- 生成/自检脚本在 `.local/self_req_build/`，不属于交付物，不提交；交付物仅为 `requirements/self/**` 与 `docs/self/**`。

## 3. 分类统计（按 LLR Content 标签）

| 类别 | Content 标签前缀 | LLR 数 | 占全部 LLR | 是否预期本轮真实 pass |
| --- | --- | ---: | ---: | --- |
| Python 已实现（正常） | 无标签 | 119 | 70.41% | 是：需真实 `@satisfies` + CI `passed` 的 `@verifies` |
| 前端已实现、验证未接入 | `【前端验证未接入】` | 15 | 8.88% | 否（实现可标注，验证未接入） |
| 计划项 | `【计划】` | 22 | 13.02% | 否（计划/在研；待真实 CI 标注与验证闭环后转类） |
| 非目标·未来资格 | `【非目标·未来资格】` | 7 | 4.14% | 否（有意不做/仅未来资格假设） |
| 登记待验证债务 | `【待验证债务】` | 6 | 3.55% | 否（已登记缺口，待补证） |
| **合计** | — | **169** | **100.00%** | 正常可实现 Python 上限 119/169 = 70.41% |

- 目标口径：Python 已实现 LLR 中约 70% 同时具备 `@satisfies` 与 CI `passed` 的 `@verifies`。本基线正常 Python 条目 119 条，若全部通过则为 **70.41%**（119/169），实际比例以真实结果为准，允许略高或略低。
- 预计缺口规模（带标签条目）：**50 条，占 29.59%**；细分与理由见 [GAP-REGISTER.md](GAP-REGISTER.md)。
- 不得为了凑比例删除已有有效覆盖或把计划/非目标/债务改标为正常；能力落地后按第 6 节流程更新标签、文档与证据。
- 分类截止口径：正常 Python 仅包含基线代码中已实现、且纳入本轮真实 `@satisfies`/`@verifies` 标注与 CI 验证范围的条目。自管理新增能力（Python/JS/TS 标注解析、CI JUnit 导入、单一模型验证投影、预置自管理项目等）即使部分代码已在并行变更中开始落地，只要尚未完成真实 CI 标注/验证闭环与分类转类，仍按批准计划列 `【计划】` 或验证缺口，不计入通过；前端新增展示同样按验证缺口处理。

## 4. TOP → HLR 映射

### TW-TOP-001 · 平台定位为内部工程工具

> 平台定位为内部工程工具：TraceWeave 用于组织需求、实现标注与验证结果的追溯证据，不主张工具资格信用；生命周期与证据组织仅参照 DO-330 裁剪，未来如另行主张工具资格按 TQL-5 假设，本基线不构成合规声明。

- **TW-HLR-001**（LLR TW-LLR-001–003；非目标·未来资格 3）— 平台定位为内部工程工具，不主张 DO-330、DO-178C 或任何 TQL 资格信用；DO-330 仅作生命周期与证据组织的裁剪参照，TQL-5 仅在另行主张工具资格时作为假设，且不提供认证、签批或电子签名。
- **TW-HLR-002**（LLR TW-LLR-004；计划 1）— 平台对自身能力状态如实标注：区分已实现 Python、前端验证未接入、计划、待验证债务与非目标·未来资格，在内置自管理项目与文档中登记预计缺口规模，不夸大实现覆盖或验证结论。

### TW-TOP-002 · 以真实输入和不可变版本为基础

> 以真实输入和不可变版本为基础：支持多项目、源码与需求快照不可变、证据构建/激活/回退及只读基线差异，运行产物只写数据目录，不写源码树或发布树。

- **TW-HLR-003**（LLR TW-LLR-005–011；Python 已实现 7）— 支持多项目隔离与不可变需求快照：项目创建/列表/详情校验一致，TOP/HLR/LLR/links 任意非空子集可校验导入，失败零半写，快照字节不可变并可独立激活/回滚。
- **TW-HLR-004**（LLR TW-LLR-012–020；Python 已实现 9）— 支持证据版本全生命周期：后台构建产出三份模型制品与固定摘要，仅 ready 且制品完整合法的证据可激活/回退，构建失败不改变 active；提供模型下载与只读基线差异及未确认疑似候选。

### TW-TOP-003 · 建立自管理追溯闭环

> 建立自管理追溯闭环：引擎支持 Python/JS/TS 生产代码 @satisfies 与测试代码 @verifies（方法级多对多），CI 产出 JUnit XML 与来源元数据，平台严格导入并校验，将实现覆盖与验证结果并入单一 trace-model；只有真实 passed 才计通过，前端与审阅包如实展示并标明“自报，未验证签发者”。

- **TW-HLR-005**（LLR TW-LLR-021–024；计划 4）— 【自管理·引擎】引擎支持 Python/JS/TS 生产代码中 Doxygen/JSDoc 风格 @satisfies 与测试代码中 @verifies 的解析，按方法级建立实现与验证的多对多关系，并与既有 C/C++ 扫描隔离共存。
- **TW-HLR-006**（LLR TW-LLR-025–027；计划 3）— 【自管理·CI 与导入】GitHub Actions 在 Ubuntu/Python 环境运行真实 Python 测试，产出 JUnit XML 与来源元数据；平台严格导入并校验内容摘要/哈希/状态，仅接受可验证的报告。
- **TW-HLR-007**（LLR TW-LLR-028–031；计划 4）— 【自管理·单一模型】实现覆盖与验证结果并入单一 trace-model：保留既有标注口径，新增可重算的验证投影与信任边界；只有真实 passed 的映射测试才计通过，failed/error/skipped/缺失均不算通过。
- **TW-HLR-008**（LLR TW-LLR-032–033；前端验证未接入 1、计划 1）— 【自管理·展示】自管理项目的实现覆盖与验证结果在平台前端与审阅质量包中如实展示，包含失败/错误/跳过/缺失与验证缺口，并明确“自报，未验证签发者”，不表述为独立验证或资格信用。

### TW-TOP-004 · 预置只读自管理项目

> 预置只读自管理项目：自管理基线以 Git 受控、随包种入、启动自动补齐/升级且不动用户项目、服务端强制只读、可复制为可写项目、默认打开；旧 ADM 默认内容全面替换为自管理，ADM 仅保留为非默认参考/内部夹具。

- **TW-HLR-009**（LLR TW-LLR-034；计划 1）— 【自管理·预置】内置默认自管理项目以 Git 受控基线维护并随发行包种入；服务启动时自动补齐缺失预置内容并升级基线版本，幂等、可审计、失败安全，且绝不修改任何用户项目或用户数据。
- **TW-HLR-010**（LLR TW-LLR-035–037；计划 3）— 【自管理·只读】预置自管理项目由服务端强制只读，可复制为独立可写项目，并在空环境/首次访问时默认打开；旧 ADM 默认内容全面替换为自管理，ADM 仅保留为非默认参考与内部夹具。

### TW-TOP-005 · 源码输入受控

> 源码输入受控：支持安全归档与白名单 sourcePath 导入、单顶层目录自动去包装、多步只读预检、显式多配置选择、真实 CMake 扫描与资源限额；仅对可信源码运行，不提供沙箱。

- **TW-HLR-011**（LLR TW-LLR-038–043；Python 已实现 6）— 支持可信源码归档与白名单 sourcePath 导入：格式校验、安全解包、跳过规则、单顶层目录自动去包装（仅一层、失败回滚）、快照复制与确定性树摘要。
- **TW-HLR-012**（LLR TW-LLR-044–047；Python 已实现 4）— 提供多步只读源码预检与显式多配置选择：预检不执行 CMake、不落库，发现可见 configure presets 与配置候选；真实扫描以显式选择的 preset/configName 为准，不自动猜多配置。
- **TW-HLR-013**（LLR TW-LLR-048–050；Python 已实现 3）— 通过冻结 project_import 执行真实 CMake File API 扫描并记录生成器/构建类型/CMake 版本与汇总统计；后台作业由有界线程池执行并持久化，资源上限可配置，超限明确失败。

### TW-TOP-006 · 分析与审阅交付

> 分析与审阅交付：提供简化可选 CSV 与旧格式兼容摄取、三层需求模型、既有 C/C++ 与 GTest 追溯引擎、覆盖与缺口多口径只读工作台、可复现审阅质量包，以及项目中心/旗舰/备选 Web/VS Code 多前端入口。

- **TW-HLR-014**（LLR TW-LLR-051–060；Python 已实现 10）— 摄取层兼容简化与旧格式：TOP/HLR/LLR 接受可选两列 ID,Content CSV，旧九列/三列 links 原样兼容；校验错误稳定明确，规范化与 ID 模式派生确定；真实 ingestion 子进程调用与原子制品发布受控。
- **TW-HLR-015**（LLR TW-LLR-061–066；Python 已实现 6）— 构建并校验三层需求模型：层级由来源决定，层间链接仅来自受控 links 并规范化方向，支持多对多；层间缺口与诊断独立于 LLR 覆盖，构建/校验原子且不丢失原始信息。
- **TW-HLR-016**（LLR TW-LLR-067–076；Python 已实现 10）— 提供覆盖与缺口多口径只读工作台：标注覆盖、声明缺口、孤立引用、层间缺口、测试证据互不混淆；选项/模型校验严格、查询确定，支持性能索引与有界缓存，结果与一次性派生等价。
- **TW-HLR-017**（LLR TW-LLR-077–087；Python 已实现 11）— 提供可复现审阅质量包：对同项目 ready 证据确定性生成只读脱敏 ZIP，包含模型、矩阵 CSV、离线 HTML、清单与校验和及可选审计/基线差异；可独立校验篡改，生成与下载无副作用。
- **TW-HLR-018**（LLR TW-LLR-088–103；前端验证未接入 14、待验证债务 2）— 提供项目中心、Studio 旗舰、Web 备用基线与 VS Code 只读扩展等前端入口，覆盖导入/证据/差异/覆盖/审阅交付与追溯查看；当前前端实现不接入真实 CI 验证回填，列为验证缺口。
- **TW-HLR-030**（LLR TW-LLR-145–161；Python 已实现 17）— 既有离线追溯引擎（Python 标准库）：C/C++ 词法扫描 @satisfies 并关联声明，读取 DOORS/Markdown 需求，产出确定性 traceweave/v1 模型；verify 重算自洽，export-csv/html 防注入/离线，CLI 与配置严格可复现。
- **TW-HLR-031**（LLR TW-LLR-162–169；Python 已实现 8）— 既有可选 GTest 测试追溯域：静态扫描 @verifies 到 TEST/TEST_F/TEST_P，严格导入 XML 与 CI run manifest，按 (binarySha256, fullName) 对账并投影执行事实；不改变 v1 覆盖统计，不表示已验证或批准。

### TW-TOP-007 · 本地单用户安全与只读边界

> 本地单用户安全与只读边界：仅回环、无认证、同源 JSON-only、安全响应头与统一错误信封、输入/归档/静态托管防护、追加式审计、只读分析无副作用，并如实声明残余风险。

- **TW-HLR-019**（LLR TW-LLR-104–109；Python 已实现 6）— 建立本地单用户安全边界：默认仅回环监听、无认证无 TLS（如实声明），同源无 CORS、JSON-only、安全响应头、统一错误信封、防响应头注入与请求构帧歧义，错误不泄漏堆栈/路径。
- **TW-HLR-020**（LLR TW-LLR-110–115；Python 已实现 5、待验证债务 1）— 对不可信输入做纵深防护：静态托管防穿越/符号链接逃逸，归档拒绝路径穿越/链接/设备/炸弹与超限，数据目录私有权限，CSV 公式注入中和，前端只读安全渲染，残余风险如实登记。
- **TW-HLR-021**（LLR TW-LLR-116–120；Python 已实现 5）— 审计日志追加式且不可改删，记录关键动作与 actor 标签；只读分析端点不改变 active/审计/制品；写入采用原子发布与事务，响应与日志脱敏，残余风险如实登记。

### TW-TOP-008 · 持久化、性能与可恢复性

> 持久化、性能与可恢复性：SQLite 持久化与事务化状态机、重启恢复、原子写、覆盖索引/有界缓存/前端窗口化，保证大数据量交互可用且不改变只读语义。

- **TW-HLR-022**（LLR TW-LLR-121–124；Python 已实现 4）— 基于 SQLite WAL 与进程内串行化事务持久化项目、版本、active、作业与审计；重启保留已就绪状态，遗留中断作业标 failed 不自动重排队；运行产物只写 --data-dir。
- **TW-HLR-023**（LLR TW-LLR-125–128；Python 已实现 3、待验证债务 1）— 面向大数据量提供性能保障：覆盖工作台预备/查询拆分、最多 3 个制品的只读索引 LRU、stat 缓存键失效、前端 O(需求+标注) 索引与窗口化；性能数字仅作单机合成夹具实测并登记为待验证债务。

### TW-TOP-009 · 质量保证与诚实交付

> 质量保证与诚实交付：GitHub Actions（Ubuntu/Python）执行真实 Python 测试并逐步产出 JUnit XML+来源元数据用于自管理验证回填，打包与随包自检，需求/链接/生命周期证据受控组织，独立验证缺口与待验证债务登记在案。

- **TW-HLR-024**（LLR TW-LLR-129–131；计划 3）— 【自管理·CI】CI 在 GitHub Actions Ubuntu/Python 环境执行真实 Python 测试并产出 JUnit XML 与来源元数据（commit、工作流/运行标识、命令、时间、内容摘要），作为自管理验证结果的第一阶段来源。
- **TW-HLR-025**（LLR TW-LLR-132–136；Python 已实现 5）— 提供可重复的 Windows 内网试用包与离线发布包构建/自检：白名单复制、MANIFEST/SHA256SUMS、固定时间戳 zip、回环启动器与实例锁、真实 HTTP 自检、禁止模式扫描与旧归档保护。
- **TW-HLR-026**（LLR TW-LLR-137；计划 1）— 以受控文本组织自管理需求基线、追溯文档与生命周期证据：requirements/self 四份 CSV 与 docs/self 三份文档随预置项目交付，说明层级、分类、标注与 CI 回填方法，并随能力变化同步维护。
- **TW-HLR-027**（LLR TW-LLR-138–142；非目标·未来资格 4、待验证债务 1）— 登记资格与独立验证缺口：不提供多用户认证/RBAC/TLS/HA、不连接或写回 DOORS、不提供 CMake 沙箱、不验证 CI 报告签发者；独立审查/红队覆盖有限，待验证债务在案。
- **TW-HLR-028**（LLR TW-LLR-143；待验证债务 1）— 以可重复的回归测试与测试证据支撑质量声明：既有 Python 测试在 CI 执行，测试结果与真实远端运行记录可追溯；当前远端 CI 运行记录/分支保护尚未由静态基线证明，登记为待验证债务。
- **TW-HLR-029**（LLR TW-LLR-144；计划 1）— 自管理能力分阶段交付：第一阶段只打通 Python CI 真实测试结果与自管理项目闭环；JS/TS 测试结果接入、前端验证回填等未接入项明确列为验证缺口，不把 @satisfies 或计划项当作已验证。

## 5. 分类清单（按类别列出全部 LLR）

标注/验证人员按以下清单找 ID；完整原文以 `requirements/self/LLR.csv` 为准（此处逐条列出，内容与 CSV 一致）。

### 5.1 Python 已实现（正常条目）（119 条）

> 无标签；以下条目为当前代码/测试真实已实现的 Python 能力，是本轮 `@satisfies`/`@verifies` 标注与 CI 验证的对象。括号内为实现模块/函数线索（便于定位，不是额外需求）。

- **TW-LLR-005**（TW-HLR-003）后端项目管理（service.PlatformService.create_project/list_projects/project_detail）：项目名 trim 后 1–120 字符，重名（忽略大小写与首尾空白）返回 409；description ≤4000 字符、idPattern ≤512 且创建时经 re.compile 校验；成功创建写审计，列表按 updatedAt 倒序并含 activeSummary。
- **TW-LLR-006**（TW-HLR-003）项目详情与隔离（service.project_detail）：返回项目、sourceRevisions、requirementSnapshots、evidenceRevisions、active、最近 50 条 jobs 与 audit，各版本列表 newest-first；对未知或属于其他项目的版本/作业/证据 ID 一律按不存在返回 404，不泄漏跨项目存在性。
- **TW-LLR-007**（TW-HLR-003）需求快照导入（service.import_requirement_snapshot + ingestion.requirements.validate_requirements）：files 为 top/high/low/links 任意非空子集，同步校验并返回 counts（省略角色为 0、不补造需求行）；非对象/空 files/类型错误返回 400，校验失败返回 422 INGESTION_ERROR（details.upstreamCode 为 ingestion 稳定 code）。
- **TW-LLR-008**（TW-HLR-003）快照校验失败零半写（service.import_requirement_snapshot）：ingestion 校验抛错时同步返回 422，不创建 requirementSnapshot、不写制品/审计/临时残留；意外异常返回 500 通用错误且不泄漏堆栈或绝对路径。
- **TW-LLR-009**（TW-HLR-003）快照不可变存储（service.import_requirement_snapshot）：服务端按 content.encode("utf-8") 原样保存提交文本字节（BOM/CRLF 保留），旧九列与三列 links 原样兼容；简化 ID,Content 规范化后落盘，并在 files_json 记录 format=simplified 与原始上传 sha256/bytes。
- **TW-LLR-010**（TW-HLR-003）快照激活状态机（service.activate_requirement_snapshot）：staged→active⇄superseded；激活写审计并使旧 active 快照 superseded，对已 active 快照幂等 200 不重复审计，可再次激活旧快照回滚；未知/跨项目 404。
- **TW-LLR-011**（TW-HLR-003）多项目持久化与重启：项目、源码/需求/证据版本、active 指针、作业与审计存入 SQLite 与 data-dir 制品，服务重启后保持可读且模型字节不变；不同项目的数据与审计互不串扰。
- **TW-LLR-012**（TW-HLR-004）证据构建选择（service.create_evidence_build）：省略 sourceRevisionId 取最新 ready 源码版本、省略 requirementSnapshotId 取最新 staged 或 active 快照；显式传入须属于本项目且源码 ready/快照非 failed，否则 404/409；无可用返回 409；成功创建 queued 证据与 job 并返回 202。
- **TW-LLR-013**（TW-HLR-004）证据构建作业（service._run_evidence_build + pipeline.RealPipeline.build_evidence_bundle）：成功后证据 ready，写出 trace-model.json、trace-model.extended.json、hierarchy-overlay.json，summary 固定含 requirements/covered/gaps/coveragePct/validLocations/orphanReferences/totalAnnotations/issues/levels；构建不自动激活。
- **TW-LLR-014**（TW-HLR-004）构建失败隔离（service._run_evidence_build/_finalize_job_failure）：失败只将新建证据标 failed 并写 error、清理未发布暂存目录，不改变 active 指针、旧证据或已就绪制品；作业 failed 并持久化错误，允许重新发起构建。
- **TW-LLR-015**（TW-HLR-004）证据激活与回滚（service.activate_evidence）：仅 ready 且三份制品存在、为合法 JSON 且模型自洽的证据可激活；同一事务内更新项目 active、对应快照 active/其他非 failed 快照 superseded、activated_at/actor 并写审计；校验失败 409 且事务回滚；旧 ready 证据保留可再次激活回滚，已 active 幂等不重复审计。
- **TW-LLR-016**（TW-HLR-004）模型读取（service.get_evidence_model + server 路由）：GET .../model?kind=base|extended|hierarchy 返回裸模型 JSON（默认 extended），download=1 加 attachment 文件名；Cache-Control no-store；未知/跨项目 404，未 ready 409；不修改任何状态。
- **TW-LLR-017**（TW-HLR-004）只读基线差异端点（service.diff_evidence）：GET .../evidence-revisions/{fromId}/diff/{toId} 要求两端同项目且 ready，返回 traceweave.baseline-diff/v1（old=fromId,new=toId）；同 ID 零差异、反向互换；未知/跨项目 404、未就绪或模型损坏 409；调用前后 active/审计/制品不变。
- **TW-LLR-018**（TW-HLR-004）差异引擎输入契约（diffing.derive_baseline_diff）：extended 模型只以 hierarchy.requirements 为需求集合（不重复合并顶层 requirements），base-only 顶层 requirements 均视为 LLR；缺失/类型错误抛 DiffError（code/message/path）且不返回部分结果；不写死 ID 前缀/数量/层级名；输入只读。
- **TW-LLR-019**（TW-HLR-004）差异字段与身份规则（diffing）：需求按 ID 比较 title/text/status/level，CRLF/孤立 CR 规范为 LF，类型严格比较，缺失投影为 null，其它元数据忽略；层次链接按 (upstreamId,downstreamId,relation) 三元组、代码锚点按 (requirementId,file,symbol,tag) 四元组判增删/status 变化；重复 key 整次失败；仅一侧有 hierarchy 时 links 标 not-comparable、两侧皆无标 not-present 而非全部删除。
- **TW-LLR-020**（TW-HLR-004）疑似候选与差异 CLI（diffing.derive_suspect_candidates/main）：仅 title/text 实质变化触发下游/上游层次链接与代码锚点的 unconfirmed 机器候选，status/level 变化不触发；不输出 invalid/评分/批准；CLI 输出确定 JSON、--out 原子写且拒绝覆盖输入、预期错误退出 2；严格解析拒绝 NaN/Infinity。
- **TW-LLR-038**（TW-HLR-011）归档导入校验（service.import_source + archive.require_archive_kind）：仅接受 .zip/.tar.gz/.tgz/.tar 及 .tar.bz2/.tbz2/.tar.xz/.txz；请求必须二选一提供 archiveBase64+archiveFilename 或 sourcePath，纯 base64 非法/缺文件名/扩展名不支持返回 400；原始归档按 SHA-256 内容寻址保存到 blobs/archives，创建 queued 源码版本与 source_scan 作业并返回 202。
- **TW-LLR-039**（TW-HLR-011）安全解包（archive.extract_archive/_extract_zip/_extract_tar）：拒绝路径穿越（../、绝对路径、a/../../）、反斜杠/NUL/控制字符、符号链接/硬链接/设备/FIFO、重复名/路径冲突与嵌套炸弹；解压总量与成员数受 Limits 限制，超限抛错并使作业失败、清理暂存，失败后可重新导入。
- **TW-LLR-040**（TW-HLR-011）源码跳过规则（archive._skip_enabled/_skip_source_dir）：归档/源码复制跳过 .git/.hg/.svn/.idea/.vscode/__pycache__/.cache/.mypy_cache/.pytest_cache/.tox/node_modules/CMakeFiles/cmake-build-*/.venv/venv 与包含 CMakeCache.txt 的构建树，以及 .DS_Store/Thumbs.db；保留 CMakePresets.json、头文件、脚本与测试数据。
- **TW-LLR-041**（TW-HLR-011）单顶层目录自动去包装（archive.unwrap_single_top_directory）：仅当解压/复制后的顶层只有一个含 CMakeLists.txt 的普通目录时去除这一层包装，不递归、只去一层，保留空目录与隐藏目录；多顶层、无 CMakeLists.txt、目录名为 CMakeLists.txt 或链接不作为包装；重命名失败完整回滚不丢文件；去包装根记入 source_scanned 审计 unwrappedRoot。
- **TW-LLR-042**（TW-HLR-011）sourcePath 白名单导入（service._resolve_allowed_source_path/import_source）：仅当启动配置 --allow-source-root 启用；resolve(strict=True) 后须存在、为目录且位于某白名单根 realpath 之内，符号链接逃逸/越界/未启用/不存在/非目录统一 400 并给出 reason；成功复制为源码快照并记录确定性树摘要与总字节。
- **TW-LLR-043**（TW-HLR-011）源码快照复制（archive.copy_source_tree/tree_digest）：在 data-dir 内逐文件复制并跳过符号链接/硬链接/非普通文件（计数），遵守 max_source_files/max_source_bytes/max_source_file_bytes 上限（默认 5000 文件/256MiB/单文件 64MiB，可由环境变量覆盖），临时目录原子发布；树摘要按相对路径与文件哈希确定性计算。
- **TW-LLR-044**（TW-HLR-012）只读预检端点（service.inspect_source + source_inspection.inspect_project_tree）：POST /api/projects/{pid}/source-inspections 接收 archiveBase64+archiveFilename 或 sourcePath 二选一；不执行 CMake、不创建版本/作业/审计；返回 origin/filename/unwrappedTopDirectory/hasCMakeLists/cmakeListsPath/cmakeMinimumRequired/presetFile/presetError/presets（name/displayName/description/generator/buildType/architecture/toolset）等。
- **TW-LLR-045**（TW-HLR-012）预检 preset 解析（source_inspection.inspect_project_tree）：选定 preset 后返回解析后的 generator、generatorMultiConfig、候选 configurations、configurationsSource（preset-cache/generator-default/single-config/unknown）、defaultConfiguration、requiresConfigurationSelection 与 buildType；隐藏 preset 不作为可选，单个坏 preset 仅禁用该项并显示原因；未知 preset 返回 400 VALIDATION_ERROR 并带 available 列表。
- **TW-LLR-046**（TW-HLR-012）预检不自动猜配置：多配置生成器（Visual Studio/Xcode/Ninja Multi-Config）列出候选并要求显式选择，单配置按 preset 缓存/构建类型给出单一配置；真实扫描仍以 source-imports 的 CMake configure/File API 结果为准，预检只作只读辅助。
- **TW-LLR-047**（TW-HLR-012）显式 configName 全链路（service.import_source/_run_source_scan + ingestion.source_scan.scan_source + storage 迁移）：configName 仅用于多配置生成器且须来自预检/工程配置；显式值持久化到 source_revisions.config_name、传给扫描并记入 source_scanned 审计；单配置省略保持 NULL；多配置省略仍由导入器要求显式选择；未知配置返回 available；旧 schema 数据目录启动时自动补列 config_name。
- **TW-LLR-048**（TW-HLR-013）真实源码扫描（ingestion.source_scan.scan_source + pipeline.RealPipeline.scan_source）：后台 source_scan 作业调用冻结 project_import 的 CMake configure/File API，记录 generator/buildType/cmakeVersion 与 targetsTotal/targetsIncluded/translationUnits/headers/generated/excluded/uniqueSourceFiles 汇总；成功 ready 写 scan.json 与 source_scanned 审计，失败 failed 并持久化错误，不改变已有就绪版本。
- **TW-LLR-049**（TW-HLR-013）后台作业执行（jobs.JobManager + service._new_job/_progress/_submit_job）：ThreadPoolExecutor 有界线程池（默认 2，可由 --workers/TRACEWEAVE_WORKERS 配置）；作业 queued→running→succeeded|failed，进度 0–100、message、error、startedAt/finishedAt 持久化；worker 未预期异常被捕获、记录日志并调用 mark_job_crashed 将作业标 failed，不让线程静默死亡；shutdown 幂等。
- **TW-LLR-050**（TW-HLR-013）资源限额（config.Limits/PlatformConfig.create + server._read_json + CLI 参数）：JSON 请求体默认 32MiB、解码归档 32MiB、解压总量 256MiB、归档成员 5000、sourcePath 文件数 5000/总量 256MiB 等；可由 --max-body-bytes/--max-upload-bytes/--max-extracted-bytes/--max-archive-files 与环境变量覆盖，超限返回 413 PAYLOAD_TOO_LARGE 或作业失败且信息含“上限”。
- **TW-LLR-051**（TW-HLR-014）简化 CSV 解析（ingestion.simplified._decode_simplified/normalize_requirement_inputs）：TOP/HLR/LLR 接受两列表头 ID,Content 的 UTF-8 CSV（BOM 可选、LF/CRLF、RFC4180 引号/逗号/字段内换行），表头大小写不敏感且允许额外列（忽略），空白记录忽略；仅 low 或任意角色组合均可导入。
- **TW-LLR-052**（TW-HLR-014）简化校验：ID 与 Content trim 后均须非空，ID 不得含控制字符，同角色重复 ID 报 DUPLICATE_REQUIREMENT_ID（带 role/row/firstRow），三层之间 ID 全局唯一冲突报 DUPLICATE_REQUIREMENT_ID（带 firstRole/firstRow）；错误信息不回显原始单元格；非法 UTF-8/NUL/畸形 CSV/缺列返回稳定错误码与行/列。
- **TW-LLR-053**（TW-HLR-014）简化规范化（ingestion.simplified._canonical_snapshot）：将两列行规范化为内部九列快照：Title 取 Content 首行（非空）去首尾空白后前 160 字符、Text=Content、Module=/SimplifiedImport/<ROLE>、Module Version=simplified-1、Absolute Number 顺序号、Object ID=SIM-<ROLE>-000001 起、Status=Imported、Modified=-1；输出 UTF-8 BOM + CRLF。
- **TW-LLR-054**（TW-HLR-014）旧格式兼容（ingestion.requirements._validate_strict_snapshot/_validate_low/_validate_links）：旧九列 TOP/HLR 严格 doors-csv-v1（UTF-8 BOM、CRLF、精确表头、值规则、唯一 ID），LLR 九列按历史宽松值规则校验表头/9 字段/ID，links 仅接受三列 SourceID,TargetID,Relation 的 doors-trace-links-v1 且不参与简化；旧格式字节原样透传。
- **TW-LLR-055**（TW-HLR-014）ID 模式派生（ingestion.requirements._derive_with_warnings/derive_id_pattern）：从 LLR ID 的字面前缀+尾随数字生成正则，多模板生成交替并告警 id-pattern-alternation，无数字后缀回退字面量并告警 id-pattern-literal-fallback；验证模式覆盖全部导入 ID；无需求 ID 时返回不匹配任何 ID 的空模式并告警 no-requirement-ids；项目显式 idPattern 可覆盖派生值（长度/正则校验）。
- **TW-LLR-056**（TW-HLR-014）省略角色与部分导入（ingestion.simplified.canonical_empty_files + validate_requirements）：省略角色生成仅表头规范占位文件、counts 为 0 且不发明需求行；仅 LLR 或仅 TOP 等子集仍可构建证据；未导入代码标注按孤立引用/unknown issue 如实呈现，省略 LLR 时 LLR 覆盖不适用（0/0）而非“无缺口”。
- **TW-LLR-057**（TW-HLR-014）真实 ingestion 适配（pipeline.RealPipeline/_load_ingestion/_wrap_ingestion_error）：后端惰性导入 traceweave_platform.ingestion；IngestionError 转为 422 INGESTION_ERROR 并带 details.upstreamCode，后台作业失败时 error 为可读信息；ingestion 缺失时快照导入返回 503 SERVICE_UNAVAILABLE、后台作业失败且信息清晰；未预期异常不泄漏堆栈/路径。
- **TW-LLR-058**（TW-HLR-014）证据构建子进程调用（ingestion.build._run_cli/build_evidence_bundle）：以 argv 数组（不经 shell）调用冻结 engine 与 hierarchy CLI，设超时（默认 120s）并捕获有界 stderr；非零退出/超时转为 IngestionError 或作业失败，错误信息经截断且不含未受控绝对路径；不修改源码/需求原始输入。
- **TW-LLR-059**（TW-HLR-014）证据制品原子发布（ingestion.build._publish_directory/_check_out_dir_available/_fsync_file）：三份模型文件写入暂存并 fsync 后整体 rename 为新目录，不产生部分制品集合；out_dir 已存在时拒绝覆盖；发布失败清理暂存且不留下半成品。
- **TW-LLR-060**（TW-HLR-014）构建参数契约（ingestion.build.build_evidence_bundle）：project_name 透传；baseline 省略默认 "Imported snapshot"；generatedAt 可空、提供时须为 ISO-8601 UTC ...Z 且 ≤64 字符；idPattern 经长度/编译校验并保证覆盖 LLR ID；产出 summary 与 warnings 供后端规范化，不修改调用方输入。
- **TW-LLR-061**（TW-HLR-015）层级与权威来源（hierarchy model.build）：层级固定 TOP/HLR/LLR；TOP/HLR 节点只来自显式传入的九列 DOORS 快照，LLR 只来自 base 模型的 requirements，层级由来源参数决定而非 ID 前缀/标题/相似度；不按编号或标题自动补边；演示/合成数据仅在显式 demo 标记下作为演示。
- **TW-LLR-062**（TW-HLR-015）层间链接规范化（hierarchy model）：层间边只来自受控 links 导出，仅接受相邻层 TOP↔HLR、HLR↔LLR，方向规范化为 upstream=高一级、downstream=低一级；保留原始方向/ID/Relation 等原文；允许多对多与同一节点对的并行边（不同 Relation 为不同边）；未知端点/同层链接进入 hierarchy.issues 而不使构建崩溃。
- **TW-LLR-063**（TW-HLR-015）层级诊断与缺口（hierarchy model/related）：对 TOP/HLR 缺少下游、HLR/LLR 缺少上游生成 hierarchy.traceGaps（missing=upstream|downstream 与 reason）；层间缺口只作为独立诊断，不改变 base 的 LLR covered/gaps/coveragePct 或代码锚点；支持任意节点上下游/相关查询并返回真实链接。
- **TW-LLR-064**（TW-HLR-015）扩展模型构建与校验（hierarchy build/verify）：build 原子写出 trace-model.extended.json 与 hierarchy-overlay.json，extended 保留 base 全部顶层字段/统计并嵌入一致的 hierarchy overlay；verify 重算层级/链接/缺口/统计与引用一致性、校验 overlay 与 extended 深度一致及 base 等价，发现不一致非零退出并报告路径，不修改输入。
- **TW-LLR-065**（TW-HLR-015）层级 CSV 契约（hierarchy csvio + ingestion.requirements）：TOP/HLR 严格九列 doors-csv-v1（UTF-8 BOM、CRLF、精确表头、字段值规则、唯一 ID、最终 CRLF），links 三列 RFC4180（BOM 可选、CRLF、引号/换行、必填 SourceID/TargetID/Relation）；空快照/缺列/非法 UTF-8/重复 ID/行号定位等错误稳定且不回显敏感原文。
- **TW-LLR-066**（TW-HLR-015）层级覆盖边界与子集兼容：简化导入的 links 使用旧三列格式并保持 TOP→HLR→LLR 方向，关系值按 parser 规则保留（不静默丢弃未知关系）；层级构建与校验在仅有 TOP/HLR、仅有 LLR 或空层等子集下仍给出确定性结果或明确诊断，不伪造缺失层级。
- **TW-LLR-067**（TW-HLR-016）覆盖口径 A/B（coverage.prepare_coverage_workbench/_base_requirement 等）：仅对有效层级 LLR 统计：存在至少一个 status=linked 且 tag=@satisfies 的 codeLocations 锚点即标注覆盖；无有效锚点为声明缺口（gapReason=no-code-anchor）；annotated 与 hasGap 互斥且仅对 LLR 成立；不信任 model.stats/gaps 存储数值而从条目重算；coveragePct 按 half-up 保留 1 位，0 分母为 0.0。
- **TW-LLR-068**（TW-HLR-016）覆盖口径 C 孤立引用（coverage）：来自 canonical model.orphans 与 codeLocations 中 status=orphan 的位置，按未定义 ID 分组为 orphanReferences[]（references 含 file/symbol/line/uid/evidence）；孤立引用不是需求行、不出现在 rows、不计入覆盖/缺口/总需求数；view=orphan-references 时 rows=[]、page.total=0，其它视图该列表为 [] 而 summary 计数保留。
- **TW-LLR-069**（TW-HLR-016）覆盖口径 D 层间缺口（coverage）：仅从 hierarchy.traceGaps 提取并规范化为 kind=missing-upstream|missing-downstream 与固定中文 message，保留 missing/reason；不重新计算链接、不改变 LLR coveragePct；base-only/空 overlay 时 summary.hierarchy.status=not-present、counts.traceabilityGaps=null 而非 0；traceability-gaps 视图仅返回有缺口的行与独立集合。
- **TW-LLR-070**（TW-HLR-016）覆盖口径 E 测试证据（coverage._test_evidence）：模型无测试 overlay 时 summary.testEvidence={status:"not-collected",note:...}；含 GTest tests/testCases/testRuns 时只展示 cases/runs/acceptedRuns/snapshotId 原始计数，不显示通过率、不推断验证充分、不归因到单条需求（行级 testEvidence 为 null）。
- **TW-LLR-071**（TW-HLR-016）覆盖模型与选项校验（coverage._validate_options/prepare_coverage_workbench）：view ∈ all/annotated/gaps/orphan-references/traceability-gaps；query strip 后 ≤200 且无控制字符；level ∈ TOP/HLR/LLR 或 None；limit 1..200、offset ≥0 且拒绝 bool/float/str；非法抛 CoverageError（INVALID_VIEW/QUERY/LEVEL/LIMIT/OFFSET）；模型字段类型/重复 ID/未定义引用/孤儿数不一致等整次抛 INVALID_MODEL 不返回部分结果。
- **TW-LLR-072**（TW-HLR-016）覆盖查询语义与确定性（coverage.query_coverage_workbench）：summary 永远描述完整模型不受 view/query/level/limit/offset 影响；query 对需求 id/title/text 做 casefold 子串匹配（不解释正则/通配符）；需求行固定按 TOP→HLR→LLR 再 ID 升序，anchors 按 (file,line,symbol,uid)、orphan 按 ID 与引用键排序、trace gaps 按 requirementId 排序；输入数组重排不改变输出；输入不被修改。
- **TW-LLR-073**（TW-HLR-016）覆盖只读 HTTP 端点（server._handle_api_get + service.coverage_workbench）：GET .../evidence-revisions/{eid}/coverage 返回 traceweave.coverage-workbench/v1 裸对象并 Cache-Control no-store；查询参数白名单 view/q/level/limit/offset，未知/重复/非法 400 VALIDATION_ERROR；未知/跨项目 404，未 ready 409，制品缺失/损坏 409；不写 active/审计/制品、不缓存响应。
- **TW-LLR-074**（TW-HLR-016）覆盖预备/查询等价（coverage.prepare_coverage_workbench/query_coverage_workbench）：一次模型校验/规范化后，多次查询按 view/query/level/limit/offset 过滤分页；所有视图/搜索/分页/空结果/错误码/path 与一次性 derive_coverage_workbench 完全等价；预备与查询均不修改源模型；预备结果可重复查询且行/anchor 顺序稳定。
- **TW-LLR-075**（TW-HLR-016）覆盖缓存（service._prepared_coverage/_warm_coverage_cache/_warm_existing_coverage_cache）：后台证据构建成功即预热有界 LRU（最多 3 个制品，仅缓存只读派生索引）；以 stat(size,mtime_ns,ctime_ns) 为缓存键，制品替换即失效；命中/未命中返回与直接派生一致；预热失败不影响构建结果与响应；缓存不改变只读语义/错误码/HTTP 输出。
- **TW-LLR-076**（TW-HLR-016）覆盖规模与安全（coverage + tests/test_coverage.py）：6000 条需求合成夹具可完成派生、过滤、分页且结果正确；模型中的标题/正文/证据/符号按不可信数据原样放入 JSON 字符串，不执行/不解释为 HTML/Markdown；超长/畸形输入被稳定拒绝，不崩溃、不泄漏堆栈。
- **TW-LLR-077**（TW-HLR-017）审阅包端点（service.review_package + server._handle_api_get）：GET /api/projects/{pid}/evidence-revisions/{eid}/review-package 仅对本项目 ready 证据按需生成 ZIP；可选 compareTo 为同项目另一 ready 证据（允许同 ID 零差异），旧侧=compareTo、新侧=eid；未知/跨项目 404、非 ready 409（带 status/side）、查询参数仅允许单个 compareTo（其它/重复/空白/超长 400）。
- **TW-LLR-078**（TW-HLR-017）审阅包组成与确定性 ZIP（review_package.build_review_package/_zip_package）：固定条目 manifest.json、SHA256SUMS.txt、trace-model.json、trace-model.extended.json、hierarchy-overlay.json、traceability-matrix.csv、summary.html、README.txt，按条件附 audit-log.json 与 baseline-diff.json；ZIP 条目名字典序、固定 1980-01-01 时间戳、0644 权限、DEFLATE level 9；无目录条目/机器路径/now/随机数；同输入同字节，证据目录换机器路径仍同字节。
- **TW-LLR-079**（TW-HLR-017）审阅包 manifest（review_package）：schemaVersion=traceweave.review-package/v1，readOnly/readOnlyAnalysis=true，certified/signed/approval/eSign=false，含中英文边界 notice、项目/证据/范围、脱敏统计、originalArtifactDigests 与 packagedArtifactDigests、origins、contents（逐文件 sha256/sizeBytes）、files、contentSummary、statistics、auditLog、可选 compareTo、limitations；manifest 不嵌入自身摘要，由 SHA256SUMS 覆盖。
- **TW-LLR-080**（TW-HLR-017）审阅包脱敏（review_package.omit_code_contents）：深拷贝输入并递归把任何名为 codeContents 的值替换为 {}，统计移除字段数与文件条目数且不修改输入；包内任一文件（含模型、CSV、HTML、README、manifest、audit、diff）不含原始源码正文；保留需求正文与路径/哈希/符号/evidence 元数据；baseline-diff.json 仅含需求旧/新正文与元数据，不含 codeContents。
- **TW-LLR-081**（TW-HLR-017）追踪矩阵 CSV（review_package.traceability_matrix_csv/_csv_safe_cell）：UTF-8 带 BOM、RFC4180（CRLF、双引号加倍、字段内换行加引号），固定列 Level,RequirementID,Title,Status,Module,Baseline,CodeAnchorCount,OrphanRefs,Text；优先取 extended hierarchy.requirements，缺失/非法回退 base 并视为 LLR；行按 TOP→HLR→LLR→其它层（码点序）再同层 ID 排序；公式触发字符（= + - @ TAB CR LF，含前导空白后）前加单引号，原本以单引号开头的按策略前置；行数与各层计数同 manifest 一致。
- **TW-LLR-082**（TW-HLR-017）离线摘要 HTML（review_package._render_summary_html/_e）：summary.html 自包含，仅一个内联 style，无 script/link/外链/外部图片/url()/@import；CSP default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'；所有动态文本（项目名/描述/ID/基线/需求标题正文/缺口/孤立/元数据/差异计数等）经 html.escape(quote=True) 转义；含只读/非认证/非签批/非电子签名声明、统计表、可选对比卡与限制，不引用当前时间。
- **TW-LLR-083**（TW-HLR-017）审阅包审计投影（review_package._render_audit_log/_scrub_string/_scrub_json）：可选 audit-log.json 取最新在前最多 200 条，仅投影 id/ts/actor/action/detail 五字段；detail 递归限深 4、列表/键数 ≤50、字符串 ≤400 字符并带截断标记；目录/绝对路径特征替换为 [redacted-path]，机器证据目录绝对路径整体脱敏；事件超限标 truncated；不泄漏 data-dir 绝对路径。
- **TW-LLR-084**（TW-HLR-017）审阅包只读与无缓存（service.review_package + review_package.build_review_package）：只读 SQLite 的 project/evidence/source/snapshot/audit 与证据制品，不写源目录/data-dir/审计、不改 active/快照/作业、不持久化包缓存；GET 前后项目详情、审计、制品字节与目录文件集完全一致；相同状态重复请求字节相同（审计新增会改变输入从而改变包字节属预期）。
- **TW-LLR-085**（TW-HLR-017）审阅包独立校验（review_package.verify_review_package + CLI main）：重算 SHA256SUMS.txt（覆盖除自身外全部文件含 manifest，路径排序、64 位小写 hex+两空格）与 manifest.contents 的 sha256/sizeBytes、packagedArtifactDigests、statistics；拒绝缺文件/多余文件/重复条目/绝对或反斜杠路径/路径穿越/篡改 summary.html 或模型（即使重算 SHA256SUMS）/伪造 certified 等 flags/篡改 SHA256SUMS 本身；错误带稳定 code 且不修改包。
- **TW-LLR-086**（TW-HLR-017）审阅包文件名与 HTTP 响应（review_package.review_package_filename + server）：Content-Type application/zip、Content-Disposition attachment; filename="TraceWeave-review-<safe-short-project>-<eid>.zip"（纯 ASCII，项目名仅保留 ASCII 字母数字压缩为 [a-z0-9-] 最多 32 字符，中文/空回退 project，ID 其它字符替换为 -，无 CR/LF/引号）；Cache-Control no-store 与安全响应头；错误为统一 JSON 信封；制品缺失/损坏/差异结构错误 409 带 reason/artifact 或 path；意外异常 500 通用中文不含堆栈/路径。
- **TW-LLR-087**（TW-HLR-017）审阅包 README 与边界披露（review_package）：README.txt 说明只读、非认证、未签名、非批准/非电子签名、脱敏范围（codeContents 移除但需求正文与元数据保留）、离线校验命令（sha256sum/shasum/PowerShell）与可选文件；manifest 的 notice/noticeEn/limitations 固定披露同等边界；不把覆盖指标或包内校验和表述为验证通过、认证或签批。
- **TW-LLR-104**（TW-HLR-019）仅同源与 JSON-only（server.PlatformHandler.do_POST/_read_json/_send）：不输出任何 CORS 头，OPTIONS/PUT/PATCH/DELETE/HEAD 等不支持方法返回 405；POST 必须 Content-Type: application/json（可带 charset），否则 400；非法 JSON、未配对代理项、超深嵌套返回 400 VALIDATION_ERROR 而非 500。
- **TW-LLR-105**（TW-HLR-019）统一错误信封（errors.PlatformError.to_dict + server._send_platform_error/_send_error）：所有 4xx/5xx（含静态/路由错误）返回 {"error":{"code","message","details"?}}；400 VALIDATION_ERROR、404 NOT_FOUND、405 METHOD_NOT_ALLOWED、409 CONFLICT、413 PAYLOAD_TOO_LARGE、422 INGESTION_ERROR、500 INTERNAL_ERROR、503 SERVICE_UNAVAILABLE 映射稳定；500 消息为通用中文，不含 traceback/绝对路径。
- **TW-LLR-106**（TW-HLR-019）安全响应头（server._send/_send_html/_send_file）：所有响应含 X-Content-Type-Options nosniff、Referrer-Policy no-referrer、X-Frame-Options DENY、Permissions-Policy camera/microphone/geolocation 关闭；HTML 响应带 CSP（console 为 script-src 'self' 等严格策略，错误/友好页为 default-src 'none' 等）；API/模型响应 Cache-Control no-store；不输出 CORS 头。
- **TW-LLR-107**（TW-HLR-019）服务启动与健康（cli.build_parser/main + service.health + server.create_server）：默认监听 127.0.0.1:4320，--port 0 绑定随机端口并打印实际端口；非回环监听打印无认证/TLS 警告；/api/health 返回 {"status":"ok","service":"traceweave-platform","version":"0.2.0-alpha"} 且不泄漏 dataDir；运行产物只写 --data-dir。
- **TW-LLR-108**（TW-HLR-019）响应头注入与重定向（server._redirect/_handle_studio_get/_segments_and_query）：/studio/{pid} 与 /studio/{pid}/ 302 到 /studio/{pid}/index.html，Location 对 pid 做 percent-encoding；_redirect 拒绝 CR/LF/NUL，防响应拆分/任意头注入；非 ASCII/空格 pid 安全编码，不产生双状态行。
- **TW-LLR-109**（TW-HLR-019）HTTP 构帧边界（server.PlatformHandler._read_json/_reject_declared_body_on_get）：拒绝重复/歧义 Content-Length 等走私构帧；带声明体的 GET 被拒绝且不把未消费 body 留作下一 keep-alive 请求；body 读取遵守上限并在超限时返回 413，不无限占用内存。
- **TW-LLR-110**（TW-HLR-020）静态托管路径安全（server._resolve_static/_handle_console_get/_handle_studio_get + service.studio_model）：console 与 studio 静态文件仅从各自根目录解析，拒绝 ..、URL 编码穿越、反斜杠、符号链接逃逸与未知文件（404）；/studio/{pid}/ 的模型名始终由 active 证据动态覆盖（no-store），无 active 时模型路径 404 NO_ACTIVE_EVIDENCE。
- **TW-LLR-111**（TW-HLR-020）静态 MIME 与友好降级（server._mime_for/_send_html/_serve_studio_index）：按扩展名返回正确 MIME；console 目录缺失 GET / 返回 503 中文友好 HTML 不崩溃；/studio/{pid}/index.html 在项目不存在时 404、无 active 时 409、缺构建产物时 503（提示构建命令）且模型 API 不受影响；未知 console 路径 404 JSON。
- **TW-LLR-112**（TW-HLR-020）归档/上传边界与失败清理（archive.extract_archive/copy_source_tree/remove_tree + server）：坏 ZIP/tar、超限、路径穿越、符号链接/硬链接/设备/FIFO、嵌套归档/炸弹等使作业失败并清理暂存；原始归档 blob 按 SHA-256 内容寻址不覆盖；失败后同一项目可重新导入成功；临时目录在启动时清空。
- **TW-LLR-113**（TW-HLR-020）数据目录私有权限（service.PlatformService.__init__ + storage.Storage.__init__ + util.atomic_write_bytes）：data_dir/projects/blobs/blobs/archives/tmp 以 0700 创建并显式 chmod（忽略不支持文件系统错误），SQLite 及存在时的 -wal/-shm chmod 0600，不依赖进程 umask；敏感制品均位于私有目录祖先下，文档如实说明后代文件模式与专用低权限用户的建议。
- **TW-LLR-114**（TW-HLR-020）CSV/HTML 公式与脚本注入防护（engine exporters.protect_csv_cell/restore_csv_cell + review_package._csv_safe_cell/_e）：引擎 CSV 与审阅包矩阵对公式触发前缀的单元格加单引号并可逆还原；审阅包 summary.html 与 engine HTML 动态文本转义、离线无脚本；模型文本在 API 中保持 JSON 字符串不执行不解释；恶意项目名/需求正文不产生可执行内容。
- **TW-LLR-116**（TW-HLR-021）审计追加式（storage.SCHEMA 触发器 + service._audit/get_audit）：audit_log 由 BEFORE UPDATE/BEFORE DELETE 触发器拒绝改删，无修改/删除 API；记录 seq/id/project_id/ts/actor/action/detail_json；动作覆盖 create_project、source_import_started、source_scanned、source_scan_failed、snapshot_imported、snapshot_activated、evidence_build_started、evidence_ready、evidence_build_failed、evidence_activated、job_interrupted；系统动作 actor=system，写请求 actor 缺省 local-user 可指定任意显示名仅作标签。
- **TW-LLR-117**（TW-HLR-021）审计与详情读取（service.get_audit/project_detail）：GET /api/projects/{pid}/audit?limit=N 返回最新在前审计，limit 1–500（非法 400/未知项目 404）；ProjectDetail 内嵌 jobs/audit 各最多最近 50 条；AuditEntry.detail 始终为 JSON object（可为 {}）；跨项目审计不可见。
- **TW-LLR-118**（TW-HLR-021）只读保证（service.diff_evidence/coverage_workbench/review_package/get_evidence_model）：只读分析端点只 SELECT/读取不可变制品并派生，不写审计、不改 active/快照/作业、不写制品；测试验证调用前后项目详情、审计、证据版本、制品 SHA-256 完全一致；无缓存副作用（覆盖索引缓存为纯派生内存数据）。
- **TW-LLR-119**（TW-HLR-021）原子写与事务（util.atomic_write_bytes/atomic_write_json + storage.Storage.transaction + service）：文件先写同目录临时文件/暂存目录→fsync→os.replace 原子发布→DB BEGIN IMMEDIATE 事务提交；不原地修改已就绪制品；异常回滚/清理暂存，不发布半成品；激活/构建失败不破坏旧版本。
- **TW-LLR-120**（TW-HLR-021）脱敏与错误信息边界（server._send_platform_error + util.clean_* + review_package 脱敏）：响应错误为通用中文/结构化 details，不返回 traceback、堆栈或 data-dir 绝对路径；ingestion 诊断日志有界且只写本地日志；审阅包/审计投影按规则移除绝对路径；sourcePath 审计可能含绝对路径与 actor 可伪造的边界在文档中如实登记。
- **TW-LLR-121**（TW-HLR-022）SQLite 持久化与事务（storage.Storage）：WAL 模式、foreign_keys=ON、busy_timeout、synchronous=NORMAL；单连接由 RLock 串行化，transaction() 使用 BEGIN IMMEDIATE，异常回滚；schema 幂等 CREATE TABLE/TRIGGER IF NOT EXISTS，PRAGMA user_version=2，旧 v1 数据目录自动向前补 source_revisions.config_name 列；单进程单 data-dir，多进程共享不受支持并在文档声明。
- **TW-LLR-122**（TW-HLR-022）启动恢复（service._cleanup_tmp/_recover_interrupted）：启动清空 tmp/ 暂存目录；将遗留 queued/running 作业与对应 queued/running 源码版本、building 证据版本标为 failed、清理未发布暂存快照/制品并写 job_interrupted 审计；不自动重排队（CMake 会执行项目代码、未提交中间态不应擅自重跑）；已 ready 版本与 active 指针不受影响。
- **TW-LLR-123**（TW-HLR-022）关闭与生命周期（service.close + jobs.JobManager.shutdown + cli._run_serve）：服务关闭时 JobManager 幂等 shutdown、等待或中断进行中作业并释放 SQLite 连接；关闭后新提交被拒绝；CLI 优雅处理 Ctrl-C，重启后数据仍可读；不遗留半写状态。
- **TW-LLR-124**（TW-HLR-022）数据目录布局与隔离（service.PlatformService.__init__/_abs + config.PlatformConfig）：运行数据只写 data-dir：platform.sqlite3(+wal/shm)、projects/<pid>/source-revisions|requirement-snapshots|evidence-revisions、blobs/archives/<sha256>.bin、tmp/；版本制品按 ID 分开存放，不写源码树/发布树；测试用临时数据目录隔离，不污染仓库。
- **TW-LLR-125**（TW-HLR-023）覆盖预备与缓存预热（coverage.prepare_coverage_workbench + service._prepared_coverage/_warm_coverage_cache）：后台证据构建成功后对证据的覆盖工作台做一次模型校验/规范化并放入有界 LRU（最多 3 个制品，仅派生只读数据）；后续翻页/搜索/切换视图只查内存索引；缓存未命中回退到即时派生，结果与一次性派生一致。
- **TW-LLR-126**（TW-HLR-023）缓存键与失效（service._prepared_coverage + 制品 stat 缓存键）：以制品 stat(size,mtime_ns,ctime_ns) 组成缓存键，证据制品被替换/修改后旧缓存不被复用；LRU 淘汰/访问与多线程请求下缓存操作线程安全；预热或缓存异常被捕获不影响构建成功/响应/错误码/只读语义；不缓存响应字节、不落盘缓存。
- **TW-LLR-127**（TW-HLR-023）查询分页有界（coverage.query_coverage_workbench + service.coverage_workbench）：limit 默认 100、最大 200，offset 默认 0，page 返回 total/limit/offset/returned/hasMore；offset>total 返回空页且 hasMore=false；孤立引用与层间缺口集合不随 limit/offset 截断（文档声明边界）；查询/搜索在预备索引上执行且结果与一次性派生逐字段一致。
- **TW-LLR-132**（TW-HLR-025）平台试用包构建（packaging/platform_pilot/build_pilot.py）：以白名单复制 platform 后端、冻结 engine/project_import/hierarchy、console、studio/dist、样例与工具到 staging，不打包 node_modules/测试缓存/旧 rc；生成 MANIFEST.json、SHA256SUMS.txt、构建报告与 .zip/.sha256；不修改/覆盖 release/ 下既有 rc 归档。
- **TW-LLR-133**（TW-HLR-025）包内启动器（packaging/platform_pilot/templates/tools/pilot_launcher.py）：默认仅监听 127.0.0.1:4320，端口占用回退空闲端口；数据写解压目录 data/；同一数据目录实例锁防重复启动；自动启用 sourcePath 时只读取 pilot.config.json.sourceRoots 与 TRACEWEAVE_ALLOW_SOURCE_ROOTS/--allow-source-root，校验存在/目录/去重，不隐式放开父目录或整盘；支持 --ready-file/--stop-file 仅自检生命周期。
- **TW-LLR-134**（TW-HLR-025）随包自检（packaging/platform_pilot/templates/tools/pilot_selfcheck.py）：在系统临时目录的全新数据目录通过真实 HTTP 完成完整性/工具预检、健康、样例源码扫描、简化导入探测、旧格式四份 CSV、证据构建与激活、覆盖口径、旗舰托管、审阅 ZIP 脱敏/确定性、审计不变、重启持久；失败保留服务日志尾部/临时目录并写报告，成功清理临时目录；报告写解压目录 selfcheck-reports/。
- **TW-LLR-135**（TW-HLR-025）发布校验与自检（packaging/tools/verify_release.py + packaging/build_release.py + packaging/run_selfcheck.py）：校验 MANIFEST/SHA256SUMS、关键产物 pin 哈希与不可变文件；从白名单重建 staging 时固定源哈希/QA 事实守卫不符即中止；对最终归档在空临时目录解压运行 verify_release --run-tests、HTTP/浏览器冒烟并如实把 SKIP 排除在 passed 外；staging 后扫描本机路径/用户名/私钥头/云令牌前缀等禁止模式，0 命中才出包。
- **TW-LLR-136**（TW-HLR-025）打包确定性与模板一致性（packaging/platform_pilot/build_pilot.py + packaging/release_config.json）：--timestamp 或 SOURCE_DATE_EPOCH 可固定 builtAtUtc，zip 条目时间戳固定 2026-01-01、文件排序固定，使重复构建可比较；rc1 冻结后不得重打包覆盖，rc2 按模板/配置重建；包内文档模板与源版本事实（测试数/边界/命令）同步，不夸大未验证内容。
- **TW-LLR-145**（TW-HLR-030）C/C++ 注释词法扫描（engine.traceweave_engine.cscan）：手写字符级词法分析只从真正的注释（/** */、/*! */、///、//!、/* */、//）识别 @satisfies、\satisfies、at satisfies（大小写敏感）；字符串/字符/原始字符串中的伪标签与注释符不识别、不吞后续代码；未闭合块注释到 EOF 并记 UNTERMINATED_COMMENT warning；连续行注释合并为逻辑注释组并记录 commentStartLine/commentEndLine/tagLine。
- **TW-LLR-146**（TW-HLR-030）标签值解析（engine.cscan）：标签值仅取所在物理行内标签之后到下一个标签或行尾的文本，去除注释装饰；需求 ID 以空白/逗号/分号分隔并逐个完整匹配 idPattern 产生独立位置，rawValue 为该 ID token、evidence 规范化为 "<tag> <ID>"、tag 保留观察拼写；空值/TBD/无合法 ID 记 EMPTY_SATISFIES warning 不产生位置；不跨行续写；夹带普通文字时仅合法 ID 生效。
- **TW-LLR-147**（TW-HLR-030）声明关联与字段（engine.cscan 声明解析 + build）：含标签的逻辑注释组整体关联到其后下一个代码声明，支持 C/C++ 函数定义/原型、变量/数组/函数指针、typedef、struct/union/enum/class、#define 对象/函数宏、C++ 限定方法/构造析构/模板/尾置返回及函数体内无歧义局部声明；记录 uid(loc-NNNN 按源码顺序)、requirementId、rawValue、file(相对 POSIX)、symbol、signature(折叠空白声明头)、anchorLine、endLine、commentStartLine/EndLine、tag、tagLine、evidence、status(linked/orphan)。
- **TW-LLR-148**（TW-HLR-030）防语句误锚（engine.cscan 声明前缀校验）：标签后的 token 流须先通过声明文法前缀校验；赋值、自增、成员/方法调用、宏/函数调用、标签、控制流、三元/逗号等普通语句不当作声明，记 UNATTACHED_ANNOTATION warning，不创建位置、不猜 symbol、不计 covered；函数体内无显式说明符/内置类型的歧义指针式语句（如 a * b;）保守拒绝，带显式类型/说明符关键字的局部声明与文件作用域合法声明仍可附着。
- **TW-LLR-149**（TW-HLR-030）行号与身份不变量（engine verify + cscan）：verify 校验 commentStartLine ≤ tagLine ≤ commentEndLine ≤ anchorLine ≤ endLine、uid 按源码顺序且模型内唯一、codeLocations.status 与需求存在性一致、gaps/orphans/issues 与主数组对应；行号为 1-based 整数，相对路径使用 POSIX 分隔符；不满足时报告具体 path 并以非零退出。
- **TW-LLR-150**（TW-HLR-030）引擎需求导入（engine requirements 模块 + build）：只读导入 DOORS 风格 *.doors.csv（以及 requirements/**/*.md 本地适配器）；需求 ID 重复只保留首个并记诊断，缺 ID/空标签/非法行记 issues 不使 build 崩溃；按快照权威顺序输出 requirements；codeFiles 记录相对路径/SHA-256/language；codeContents 键集合与 codeFiles 完全一致（跳过二进制/非 UTF-8 文件）。
- **TW-LLR-151**（TW-HLR-030）扫描边界与文件安全（engine build 文件枚举）：不跟随符号链接；跳过含 NUL 或控制字节比例 >30% 的二进制/非 UTF-8 文件；无写端 FIFO、Unix socket、设备等非普通文件以 O_NONBLOCK 打开后由 fstat 拒绝并记 FILE_READ_ERROR error，不阻塞；FILE_READ_ERROR 进入 issues/stats.issues，其余有效内容仍产出；构建只读工作区，不修改源码。
- **TW-LLR-152**（TW-HLR-030）canonical JSON 输出（engine modelio + build）：traceweave/v1 顶层键顺序 schemaVersion, project, generatedAt, tool, sources, requirements, codeLocations, issues, gaps, orphans, stats, codeContents（显式 --demo 时最后附 demo:true）；UTF-8 无 BOM、两空格缩进、固定键顺序、末尾单个 LF；除 generatedAt 外同输入同字节，固定 --generated-at 时整体逐字节可复现；写文件同目录临时文件原子替换。
- **TW-LLR-153**（TW-HLR-030）统计自洽（engine stats 计算 + verify）：requirements=len(requirements)；covered=至少一个 status=linked 代码位置的不同需求数；gaps=requirements−covered 且仅列无代码锚点需求（reason=no-code-anchor）；coveragePct=covered/requirements×100 按 ROUND_HALF_UP 保留 1 位（无需求 0.0）；validLocations=linked 位置数、orphanReferences=orphans 数、totalAnnotations=codeLocations 总数、issues=issues 数；仅有孤立引用的需求仍为缺口。
- **TW-LLR-154**（TW-HLR-030）诊断与派生数组形状（engine issues/gaps/orphans 构建）：issues 按 (file,line 或 0,内部诊断类别顺序,产生顺序) 稳定排序并编号 ISSUE-0001 起四位，每条含 id/severity(info|warning|error)/code/message/file/line/requirementId 七键；orphans 按位置顺序含 requirementId/file/line(=tagLine)/symbol/uid/evidence；gaps 固定 requirementId/title/reason 三键；EMPTY_SATISFIES/UNATTACHED_ANNOTATION 不计入 totalAnnotations/validLocations/orphanReferences 但计入 issues。
- **TW-LLR-155**（TW-HLR-030）verify 自洽重算（engine verify.verify_model）：从主数组重算 gaps、orphans、stats 与 ORPHAN_REFERENCE 对应关系并与存储值比对，不信任模型存储统计；校验顶层/对象字段类型、schemaVersion、UTC generatedAt、tool、sources 路径/SHA-256 格式、需求 ID 唯一、source 字段、位置行号区间/status/需求存在性、issues 顺序、codeContents 与 codeFiles 一致、demo 为布尔；一致退出 0 打印 OK，不一致退出 1 逐条 ERROR: <path> 并 FAILED 汇总；模型缺失/非 JSON 退出 2；只验自洽不重读源码/不核验原始哈希。
- **TW-LLR-156**（TW-HLR-030）严格 JSON 与数值边界（engine modelio.load_model + verify/export）：按 RFC 8259 严格解析，拒绝 NaN/Infinity/-Infinity、溢出为无穷的浮点字面量（如 1e999）与超过 4300 位十进制数字的整数；配置同样严格；此类输入退出 2，stderr 单行 error 且无 traceback、不写输出；内存调用 verify_model 对非有限 stats 值拒绝；规范写出 allow_nan=False。
- **TW-LLR-157**（TW-HLR-030）export-csv（engine exporters + cli）：导出前完整验证模型，不一致退出 1 不写输出；UTF-8 带 BOM、RFC4180、CRLF、原子写；按需求每行（多代码位置合并在同一行）输出固定列；所有文本单元格若以 = + - @ TAB CR/LF 开头或前导 ASCII 空白后出现这些字符则展示层前置单引号，原本以单引号开头再前置一个单引号；restore_csv_cell 为 protect_csv_cell 的精确逆；canonical JSON 保持原文；默认不含测试列，仅 --include-tests 追加。
- **TW-LLR-158**（TW-HLR-030）export-html（engine exporters + cli）：导出前完整验证模型；输出自包含离线单 HTML，仅内联 CSS、无脚本/外链/CDN，动态文本 HTML 转义；包含覆盖口径与“覆盖≠验证/非认证”边界声明、需求与锚点/缺口/孤立/问题摘要及来源信息；--include-tests 才追加测试域且保留候选声明/执行事实声明；默认导出字节不受测试域影响。
- **TW-LLR-159**（TW-HLR-030）CLI 与配置（engine cli/config）：提供 build、verify、export-csv、export-html、generate-doxygen-catalog、import-gtest、report-gtest 子命令及 --help/--version；退出码 0 成功、1 verify/导出发现不一致、2 参数/配置/输入错误；错误为单行 error 且不打印堆栈、不等待输入；--out 自动建父目录并原子替换；--demo 仅在显式给出时写 demo:true；traceweave.json/--config 严格解析与字段校验，--name/--description/--baseline/--id-pattern 覆盖配置；--generated-at 可复现。
- **TW-LLR-160**（TW-HLR-030）Doxygen catalogue（generate-doxygen-catalog）：从同一份 DOORS 快照生成独立 .dox 纯注释块，包含每条 LLR（含无标注缺口），不修改业务源码、不回写快照、不编造源码中不存在的 @satisfies；--ids-only 等选项输出确定、原子写；与独立生成器在可用时逐字节一致（缺失时对应测试跳过并如实说明）。
- **TW-LLR-161**（TW-HLR-030）引擎回归与红队边界（engine tests）：stdlib unittest 覆盖词法/标签/声明附着/需求导入/verify/导出/CLI/配置；红队回归覆盖语句误锚（RT-01）、CSV 公式注入、严格 JSON、二进制/符号链接/非普通文件边界、未闭合注释、路径穿越/输出覆盖输入等；测试不依赖 examples/ 或网络，在临时目录自包含夹具上运行。
- **TW-LLR-162**（TW-HLR-031）GTest 静态扫描（gtest.scan）：仅识别紧邻 TEST/TEST_F/TEST_P 宏头的文档注释（///、//!、/** */、/*! */）中的 @verifies/\verifies；普通 // 与 /* */ 注释、字符串/字符/原始字符串中的伪标注不识别；支持括号说明、每条命令仅一个合法 ID（多 ID/空值/多余 token 记 MALFORMED，不拆猜）、同模板重复同 ID 保留一条关系并 warning；未附着、畸形、重复模板、未映射实例等产生结构化 issue；TEST_P 只把 @verifies 挂到模板；TYPED_TEST*、宏生成测试与多行续写不支持并如实诊断。
- **TW-LLR-163**（TW-HLR-031）GTest 模板与实例身份（gtest.scan/registry/domain）：为每个模板计算确定性 templateKey=twtc_+sha256(...)前24位，记录 registration/suite/name/gtestName/parameterized/kind=unspecified/file/line/sourceSha256/mappingStatus=candidate-unapproved 与 verifies[]；testCases 保存精确二进制注册实例 (binarySha256, fullName, templateKey)，来自 --gtest_list_tests；不同二进制同名 Suite.Name 不串；未知 LLR 的验证声明进 tests.orphanVerificationLinks 与 TW-TEST-VERIFIES-UNKNOWN-REQUIREMENT，不进入任何 LLR；tests.verificationCases 恒 [] 且 collection.verificationCases="not_collected"。
- **TW-LLR-164**（TW-HLR-031）GTest XML 严格导入（gtest.xmlimport.parse_gtest_xml）：严格解析 GTest XML 为每个实例 outcome：有 <failure> 子节点→failed（即使 status=run result=completed）；有 <error> 或缺/未知 status/result 或重复 fullName 毒化→error；<skipped> 或 result=skipped→skipped；status=notrun result=suppressed 且名称含 DISABLED_→disabled，否则 notrun；仅 status=run result=completed 且无 failure/error/skipped→passed（旧版无 result 的 run 兼容 passed 并带 compatibilityWarnings）；失败消息只保留摘要/哈希，不捕获 stdout/stderr 正文。
- **TW-LLR-165**（TW-HLR-031）GTest run manifest 校验（gtest.domain/import）：校验 run manifest 的 repoKey、commit(40/64 位小写 hex)、binarySha256/xmlSha256(裸 64 位小写 hex)、filter 与命令 --gtest_filter 一致、exitCode、计数/重复/时间等；摘要不匹配、计数矛盾、重复实例、filter 不一致等使该 run 被拒绝（accepted=false）并记 error issue；只有 accepted run 可被选为投影来源；不验证二进制/CI 的真实来源，不执行测试。
- **TW-LLR-166**（TW-HLR-031）GTest 注册对账与投影（gtest.domain + verify_domain）：testRuns[].results[] 以 (binarySha256, fullName) 与 testCases 联接；期望集合=该 run 二进制上模板 requirementIds 含该 LLR 的全部已注册实例（非仅 XML 出现项）；被过滤/未出现在 XML 的已注册实例投影为 notrun，不产生假通过；无注册实例的模板/无模板的注册实例/未映射实例按 TW-GTEST-SOURCE-WITHOUT-INSTANCE/TW-GTEST-REGISTERED-WITHOUT-SOURCE/TW-TEST-UNMAPPED 诊断；投影选择显式 --primary-run 或 startedAt 最新 accepted run，记录 selectionRule 与 freshness。
- **TW-LLR-167**（TW-HLR-031）GTest 每 LLR executionState 规则（gtest.domain 投影）：按优先级 no_tests（期望实例数为 0，仅表示未发现关联测试，不等于未验证）、failed（任一期望实例 failed）、error、incomplete（含 skipped/disabled/notrun/缺失等未全部通过）、notrun、all_passed（全部期望实例在所选 accepted run 中真实 passed）、stale（按新鲜度规则）；skipped/disabled/notrun 绝不计通过；executionState 只是某次运行事实，不表示 LLR 已验证/验证充分/批准。
- **TW-LLR-168**（TW-HLR-031）GTest 域隔离与向后兼容（gtest.cli + engine modelio/exporters/verify）：schemaVersion 仍为 traceweave/v1，仅在显式 import-gtest 时追加可选顶层 tests/testCases/testRuns 与 stats.tests；默认 build 不产生测试键且输出与旧契约逐字节相同；v1 的 requirements/codeLocations/gaps/orphans/stats 八字段不因测试域改变；verify 对含测试域模型重算并校验 tests.projection/requirementStates/unmappedTemplates/orphanVerificationLinks/collection/stats.tests 与模板/实例/运行联接；默认导出不回归，--include-tests 才追加测试列/内容。
- **TW-LLR-169**（TW-HLR-031）GTest 报告与演示边界（gtest.report + engine/demo/gtest）：report-gtest 输出确定性 Markdown 报告（模板/实例/运行/各 LLR 状态/诊断/边界声明）；所有 @verifies 关系为 candidate-unapproved 候选声明，无批准/评审流；demo 数据为合成夹具并保留 demo:true，不作为真实 CI 认证/批准记录；未实现项（GTest JSON/JUnit/CTest/Bazel 导入、执行测试、签名/证书/不可抵赖、重试/偶发聚合、受控 verificationCases、coverageRuns、Web/Studio 测试视图）如实列为非目标或后续计划。

### 5.2 前端已实现、验证未接入（15 条）

> Content 以 `【前端验证未接入】` 开头；前端（console/studio/web/vscode-extension，含新增的验证结果展示）已实现，可在前端代码标注 `@satisfies`，但第一阶段真实 CI 验证只接 Python，故列为验证缺口，不计通过。

- **TW-LLR-032**（TW-HLR-008）前端已实现（项目中心 console 与 Studio 的 Verification 组件/验证数据投影）展示自管理项目的实现覆盖与验证结果：按 LLR 显示实现方法、@verifies 测试、CI 状态（passed/failed/error/skipped/pending/unmapped/未采集）与验证缺口汇总；非 passed 状态不以绿色或“通过”呈现，并固定显示“自报，未验证签发者”；前端实现可标注 @satisfies，但真实 CI 验证未接入，列为验证缺口。
- **TW-LLR-088**（TW-HLR-018）项目中心 SPA（platform/console/app.js/index.html）：hash 路由与 localStorage 仅记选中项目，支持项目列表/新建项目对话框/项目详情与步骤卡片、任务轮询；所有动态文本经 esc()/textContent 安全渲染，CSP 禁止内联脚本，模型/需求文本不写入 innerHTML。
- **TW-LLR-089**（TW-HLR-018）项目中心步骤 1：归档上传（保留 base64）与 sourcePath 标签切换，调用只读预检并展示 CMakeLists/预设/解析结果，支持选择 preset、候选 configurations 或手填 configName；切换归档/路径/标签或项目即清除过期预检与候选；确认后提交源码导入并轮询作业进度。
- **TW-LLR-090**（TW-HLR-018）项目中心步骤 2：四角色文件均可选，按文件读取为文本并保留开头 UTF-8 BOM 与 CRLF 原字节，仅提交已选角色；支持简化 ID,Content 与旧九列/旧 links，显示导入/校验错误，不把保存校验呈现为批准或验证通过。
- **TW-LLR-091**（TW-HLR-018）项目中心步骤 3：展示源码/需求快照/证据版本列表与摘要、构建证据表单、设置 active/回滚入口、就绪证据的模型下载与旗舰打开链接（rel=noopener）、失败错误与重试；非 ready 版本不提供激活或审阅包下载。
- **TW-LLR-092**（TW-HLR-018）项目中心只读基线差异工作台：选择两个 ready 证据调用 diff 端点，展示 summary、修改需求的 old/new 正文与字段、未确认机器候选及触发详情，明确候选不等于失效/缺陷，不提供写回或处置。
- **TW-LLR-093**（TW-HLR-018）项目中心覆盖与缺口只读工作台：六项摘要分开显示（标注覆盖/声明缺口/孤立引用/有效锚点/层间缺口/测试证据），固定“标注覆盖≠验证通过”声明；五个视图标签、搜索防抖、层级筛选与翻页调用服务端 coverage API；孤立引用与层间缺口为独立面板不混入需求表；加载/空/错误可重试，不显示单一质量分。
- **TW-LLR-094**（TW-HLR-018）项目中心「审阅与交付」：每个 ready 证据卡提供下载审阅质量包 ZIP 的 <a download> 链接，可选对比基线下拉（仅列其它 ready 证据并排除自身，选择后 href 追加 ?compareTo=<旧版本 id>），非 ready 仅显示禁用按钮；提示只读、脱敏、非认证/未签批/非电子签名。
- **TW-LLR-095**（TW-HLR-018）Studio 旗舰五视图（总览/追溯工作台/覆盖与缺口/证据报告/聚焦追溯）在真实 demo:false 模型下渲染真实项目名/基线并显示“本地导入·非认证证据”，不显示合成演示徽标/文案；空模型给出明确空态，不报错或伪造需求。
- **TW-LLR-096**（TW-HLR-018）Studio 默认目标与 ID 处理（data/model.ts defaultStudioTarget/splitRequirementId 等）：模型含 SSY-LLR-003 时保留旧默认，否则选首个有 linked 代码锚点的需求，空模型返回 null；需求 ID 前缀/代码 token 高亮/孤立引用/示例从当前模型推导，不写死 SSY-LLR- 前缀。
- **TW-LLR-097**（TW-HLR-018）Studio 聚焦追溯（views/Lineage.tsx + data/focusModel.ts）：搜索优先，按 ID/标题/正文/符号/文件匹配并排序；范围 chips（全部/TOP/HLR/LLR/代码）与状态筛选；结果每页 20 条、上下游/路径/代码分页；选中项展开局部证据链、多父路径计数与代码可达，不铺全量图；hash/deep link（#/lineage/<reqId> 或 code:<file::symbol>）支持刷新/后退/前进恢复。
- **TW-LLR-098**（TW-HLR-018）Studio 追溯矩阵 CSV 导出（data/model.ts csvCell/csvFilenamePart/buildTraceMatrixCsv）：RFC4180 引号转义并对以 = + - @ TAB CR LF 开头的单元格前置单引号中和公式注入；下载文件名中的基线清理非法文件名字符、控制字符并截断、空值回退；该逻辑由 Node 提取函数测试与本地 QA 覆盖，不在真实 CI 验证回填范围。
- **TW-LLR-099**（TW-HLR-018）Studio 规模优化（data/model.ts getModelIndex、views/Studio.tsx 等）：以 WeakMap 按模型快照建立 O(需求+标注) 索引（按状态/按文件/按 UID），需求栏按 160 条窗口渲染，CodeViewer 缓存需求 ID token 正则，Lineage/focusModel 复用数据集与折叠搜索字段；6000 条合成夹具下加载/搜索/选择可用且无全量图 DOM。
- **TW-LLR-100**（TW-HLR-018）Web 备用基线（web/**）：相对路径读取 ./trace-model.json，file:// 或读取失败时回退内嵌模型并提示，提供总览、追溯工作台、证据图谱、覆盖与缺口、证据报告及本地导出；作为独立功能验证基线保留，不作为平台主入口或第二套数据源。
- **TW-LLR-101**（TW-HLR-018）VS Code 只读扩展（vscode-extension/**）：读取 canonical trace-model.json，在含 @satisfies 的源码行显示 CodeLens、孤立引用警示、需求卡片、DocumentLink/Hover、状态栏与可搜索/筛选总览，模型变化去抖重载，错误不崩；仅读模型不解析源码/不直连 DOORS；单元测试在 CI 运行，真实扩展宿主集成与浏览器 QA 未进 CI。

### 5.3 计划项（22 条）

> Content 以 `【计划】` 开头；为已批准计划中的自管理能力（引擎多语言标注、CI JUnit 导入、单一模型验证投影、预置只读自管理项目与升级、展示等）。基线快照时这些能力未纳入正常 Python 验证范围；部分代码可能在并行变更中已开始落地，但尚未完成真实 CI 标注/验证闭环与分类转类，故不得作为本轮已实现/已验证证据。

- **TW-LLR-004**（TW-HLR-002）内置自管理项目与 docs/self/GAP-REGISTER.md 按“Python 已实现 / 前端验证未接入 / 计划 / 待验证债务 / 非目标·未来资格”分类展示能力状态、缺口条目与预计缺口规模；目标为 Python 已实现 LLR 中约 70% 同时具备 @satisfies 与 CI passed 的 @verifies，实际比例以真实结果为准（允许略高或略低），不夸大。
- **TW-LLR-021**（TW-HLR-005）引擎新增 Python 生产代码 @satisfies 解析：识别 .py 文件中 Doxygen 风格注释（注释块/文档字符串中的 @satisfies）并关联到其后下一个函数或类方法声明，记录文件、方法限定名、签名与行号，支持方法级一对多/多对一。
- **TW-LLR-022**（TW-HLR-005）引擎新增 JS/TS 生产代码 @satisfies 解析：识别 .js/.jsx/.ts/.tsx 中 JSDoc 风格 /** ... @satisfies ... */ 注释并关联到其后下一个函数、箭头函数绑定或类方法声明，记录文件、方法/符号、签名与行号；前端已实现的 @satisfies 标注可被识别，但在真实 CI 验证接入前只计实现标注、不计验证通过。
- **TW-LLR-023**（TW-HLR-005）引擎新增 Python/JS/TS 测试代码 @verifies 解析：识别测试函数/方法（如 unittest 的 test_* 方法、JS/TS 测试用例）前 Doxygen/JSDoc 风格 @verifies <LLR-ID>，形成测试用例到 LLR 的方法级多对多映射；@verifies 不写入实现 codeLocations、不改变既有标注覆盖口径。
- **TW-LLR-024**（TW-HLR-005）引擎保证方法级多对多与确定性：同一 LLR 可关联多个实现方法与多个测试，同一方法/测试可标注多个 LLR；多 ID 分隔、重复标注、空值/畸形标注、未附着标注、未知 LLR 均产生结构化诊断且不静默丢弃；输出顺序与 uid/key 确定。
- **TW-LLR-025**（TW-HLR-006）平台严格导入自管理 CI 报告：校验 XML 良构、testsuite/testcase 必填属性、状态互斥与取值、重名/缺失用例、计数一致性；结构非法、字段缺失或计数矛盾时拒绝并返回稳定错误码，不落半成品、不产生验证记录。
- **TW-LLR-026**（TW-HLR-006）平台重算报告内容摘要（SHA-256）与来源元数据中的提交/测试源码树摘要并比对；不匹配、元数据缺项或报告被篡改时拒绝导入并保留可审计的拒绝原因；通过校验的报告与元数据保存为不可变快照（报告哈希、提交 SHA、工作流/运行标识、测试命令、时间与环境），重复导入同一报告幂等且不覆盖原快照；仅接受显式提交的报告/元数据，不从任意 URL 拉取或执行报告内容，不凭报告自报字段直接信任其来源。
- **TW-LLR-027**（TW-HLR-006）平台对导入状态做规范化：仅 passed 计为通过，failed/error/skipped 及报告缺失的期望用例均不计通过并分别保留原因；被拒绝或摘要不匹配的报告不产生任何验证通过记录。
- **TW-LLR-028**（TW-HLR-007）单一 trace-model：平台把既有 C/C++ 与新增 Python/JS/TS @satisfies 实现锚点、@verifies 测试映射与已导入 CI 结果并入同一 traceweave 模型/扩展，保留原 covered/gaps/coveragePct 仅表示标注覆盖，不把测试通过混入该口径。
- **TW-LLR-029**（TW-HLR-007）trace-model 验证投影按 LLR 汇总：实现方法列表、验证测试列表、各测试最近一次有效 CI 状态（passed/failed/error/skipped/missing）与 LLR 级结论；仅当至少有一个有效 @verifies 映射测试且所有映射测试均真实 passed 时该 LLR 计为验证通过，否则为失败/错误/跳过/缺失/未映射等非通过状态。
- **TW-LLR-030**（TW-HLR-007）模型可重算与诊断：验证投影由导入的 CI 结果与测试映射确定性重算，verify 重算并比对存储值；未知 LLR 的 @verifies、指向不存在测试的验证映射、未被任何测试覆盖的 LLR 分别进入孤儿/缺失诊断，不静默计入通过或丢弃。
- **TW-LLR-031**（TW-HLR-007）信任边界字段：模型与 API 对自管理 CI 验证结果标注 trustBoundary=self-reported、issuerVerified=false，并附“自报，未验证签发者；passed 仅表示该次 CI 执行中测试通过，不代表独立验证或资格信用”的声明，供前端与审阅包原样展示。
- **TW-LLR-033**（TW-HLR-008）审阅质量包体现自管理结果：manifest、追踪矩阵 CSV 与 summary.html 增加实现方法/测试映射/CI 状态与自报信任边界字段，仅含 passed 的通过计数并列出失败/跳过/缺失；仍默认移除 codeContents、保持只读/确定性/脱敏，并说明 CI 结果未经签发者验证。
- **TW-LLR-034**（TW-HLR-009）内置自管理项目以 Git 受控基线维护（需求 requirements/self、文档 docs/self、源码、测试与 CI 工作流同源），随发行包种入平台数据目录或只读基线区，内容带版本号与摘要并可追溯到仓库提交；服务启动时自动补齐缺失的预置内容并在内置基线版本升级时更新预置内容/证据，操作幂等、可审计、失败不破坏已有数据，且绝不修改、重命名或删除任何用户创建的项目、用户快照或激活指针。
- **TW-LLR-035**（TW-HLR-010）预置自管理项目由服务端强制只读：所有导入、构建、激活、快照/证据写操作与删除/改名等写路径均被拒绝并返回稳定错误（如 403/409），不依赖前端隐藏按钮或只读提示；读取、覆盖/验证展示、审阅包与复制不受影响。
- **TW-LLR-036**（TW-HLR-010）预置自管理项目可复制为独立可写项目：复制项目元数据、只读基线快照/源码或证据引用，副本为普通用户项目并可使用全部写能力；副本的修改、构建与删除不影响预置项目，预置升级不覆盖副本。
- **TW-LLR-037**（TW-HLR-010）预置自管理项目在空环境或首次访问时默认打开；旧 ADM 默认内容（默认项目/演示入口/默认模型与文案）全面替换为自管理，ADM 仅作为非默认参考或内部夹具保留，已有用户 ADM 项目不被迁移、改写或删除。
- **TW-LLR-129**（TW-HLR-024）GitHub Actions 在 ubuntu-latest 上以 Python 运行真实 Python 测试（unittest 等）并产出 JUnit XML 报告；报告须来自真实执行而非手写或模拟，保留测试类名、用例名、耗时、失败/错误/跳过信息；测试失败时仍产出报告并使工作流如实失败。
- **TW-LLR-130**（TW-HLR-024）工作流随 JUnit XML 产出并留存来源元数据：仓库与提交 SHA、工作流与运行标识、测试命令、执行时间、Python/OS 环境、报告 SHA-256 与测试源码树摘要；CI 以最小权限运行（如 contents: read），不推送代码、不发布 release；JUnit XML 与来源元数据作为可下载工件上传（失败运行也保留），不将源码全文、凭据或未脱敏日志打入报告；工件留存策略/期限由工作流明示。
- **TW-LLR-131**（TW-HLR-024）CI 真实执行自管理 Python 测试套件（覆盖平台后端、安全、审阅包、覆盖、差异、导入/摄取与缓存等 Python 测试及本次新增自管理 Python 模块测试）；测试选择与命令在仓库中可复核，不以模拟结果、手写 XML 或仅本地记录替代。
- **TW-LLR-137**（TW-HLR-026）自管理需求基线与追溯文档（requirements/self 四份 CSV 与 docs/self 三份文档）纳入预置只读项目的展示与复制模板，并随能力变化同步维护分类、缺口与标注指南；平台摄取校验须通过，文档/需求更新不破坏既有用户项目。
- **TW-LLR-144**（TW-HLR-029）分阶段接入验证并以自身为 dogfood：第一阶段仅打通 Python 测试的 GitHub Actions 真实结果→JUnit XML→平台严格导入→单一 trace-model→前端/审阅包展示；JS/TS 测试结果、前端真实 CI 验证、Playwright 浏览器 QA 与 VS Code 集成结果不在第一阶段接入，必须在内置项目/文档中列为验证缺口；内置自管理项目展示 TraceWeave 自身 Python 测试真实 CI 结果，LLR 通过仅由真实 passed 的 @verifies + CI 导入决定，未映射/未接入/失败/跳过/缺失与债务如实显示，不删减已有有效覆盖或伪造通过凑比例。

### 5.4 非目标·未来资格（7 条）

> Content 以 `【非目标·未来资格】` 开头；为有意不做或仅在另行主张资格时按 TQL-5 假设处理的范围，不计入实现/验证通过。

- **TW-LLR-001**（TW-HLR-001）不主张平台已符合 DO-330、DO-178C 或取得任何 TQL/工具资格信用；docs/self/DO330-TAILORING.md 仅说明内部参照裁剪，不构成 compliance matrix、认证声明或适航批准依据。
- **TW-LLR-002**（TW-HLR-001）未来如另行主张工具资格，仅以 TQL-5 为假设并须另行完成资格计划、工具需求、验证、配置索引与批准；本基线与现有 CI 结果不预判、不替代该等资格活动。
- **TW-LLR-003**（TW-HLR-001）不提供认证证书、适航批准、签批、电子签名或不可抵赖；actor 仅为可伪造的审计标签，审阅包与导出物均未签名，不得作为批准记录。
- **TW-LLR-138**（TW-HLR-027）不提供多用户登录、认证、会话、用户管理、RBAC/团队权限、按用户数据隔离、TLS/HTTPS、反向代理集成、CSRF token、API token、速率限制、IP 白名单、多节点/HA 或跨进程任务队列；平台是单用户本地回环工具，actor 可伪造、无 Host 校验的边界如实声明。
- **TW-LLR-139**（TW-HLR-027）不连接 DOORS 或外部数据库/对象存储，不做实时同步、自动批准或自动回写；不执行测试，除 CMake configure 探测外不编译用户代码；不把标注覆盖、GTest executionState 或 CI passed 表述为需求正确、验证充分、独立验证完成或适航批准。
- **TW-LLR-140**（TW-HLR-027）不提供任意源码的 CMake 安全沙箱/容器/低权限隔离；source_scan 在本机执行项目 CMake 配置（可能执行任意脚本/编译器探测），仅对可信源码在受控主机运行，隔离由使用方容器、低权限用户或一次性 VM 承担。
- **TW-LLR-141**（TW-HLR-027）不验证 CI 报告签发者身份，不提供数字签名、证书、可信时间戳或不可抵赖证明；自管理 CI 结果按“自报，未验证签发者”处理，SHA-256 仅证明包内字节一致，独立验证与评审由平台外有资质人员/流程承担。

### 5.5 登记待验证债务（6 条）

> Content 以 `【待验证债务】` 开头；为有意登记、尚待补证的缺口（浏览器/集成 QA 未入 CI、跨浏览器与无障碍、独立审查、残余安全风险、性能与真实远端 CI 记录等）。

- **TW-LLR-102**（TW-HLR-018）Playwright/Chromium 浏览器 QA（Studio 276 项、项目中心 172 项、真实服务浏览器验收 67 项等）与真实 VS Code 扩展宿主集成仅在作者或本地环境人工执行，未纳入 GitHub Actions、未产出 JUnit XML 或回填平台验证结果；历史通过数字不作为持续 CI 证据。
- **TW-LLR-103**（TW-HLR-018）Safari/WebKit 打印分页、跨浏览器一致性与真实用户可用性/无障碍（WCAG/axe/Lighthouse）未经自动化复测；现有 Chromium PDF 与截图证据不覆盖 Safari，不宣称全量无障碍或跨浏览器符合。
- **TW-LLR-115**（TW-HLR-020）安全审计已登记残余风险：R-01 归档成员名允许 Unicode bidi/C1 格式控制字符（未修复）、R-02 未知 HTTP 方法走 Python 默认 501 HTML 缺安全头（未修复）、R-03 显式 idPattern 可构造灾难性回溯拖慢引擎（已接受本地风险）等；本基线未关闭这些残余，不宣称完全消除，仅在文档/缺口登记中如实披露。
- **TW-LLR-128**（TW-HLR-023）性能数据（如 6000 条合成夹具 boot 477ms/search 15ms、覆盖工作台规模测试）为单机/合成夹具实测，不是 SLA 或真实项目规模保证；缺少持续性能回归门禁与低端设备基准，性能退化不被 CI 自动阻断。
- **TW-LLR-142**（TW-HLR-027）独立红队/第三方审查目前主要覆盖平台后端安全加固与部分既有模块；GTest 可选域、审阅包/覆盖工作台新增细节、本次自管理新增的 @satisfies/@verifies 解析、JUnit 导入、预置项目/升级/只读/复制等能力未完成独立审查或第三方验证，不能作为资格信用。
- **TW-LLR-143**（TW-HLR-028）GitHub Actions 真实远端运行记录、运行日志/JUnit 产物留存、分支保护与所需检查未由本仓库静态基线证明；当前仅有工作流定义与本地/历史测试记录，首次远端运行结果与持续绿灯待补证。

## 6. 如何添加 @satisfies / @verifies / CI 报告

### 6.1 实现标注 `@satisfies`（生产代码）

- **Python（第一阶段真实可用，待引擎 Python 解析落地后计实现覆盖）**：在生产函数/类方法定义之前，用 Doxygen 风格文档字符串或注释块写 `@satisfies TW-LLR-xxx`；一个方法可写多个 ID，一个 LLR 可由多个方法标注。标注应贴近真正实现该 LLR 行为的方法，不为凑数把无关方法标注为满足。
- **JS/TS（已实现前端/计划接入）**：在函数、箭头函数绑定或类方法前用 JSDoc `/** ... @satisfies TW-LLR-xxx ... */`；前端已实现的 console/studio 能力可先补 `@satisfies`，但在 JS/TS CI 验证接入前仅计实现标注、不计验证通过。
- **既有 C/C++**：继续使用 `@satisfies`/`\satisfies`/`at satisfies`（既有引擎规则），不纳入本轮自管理 Python CI 结果。
- 只对无标签的正常 Python LLR 与 `【前端验证未接入】` 的前端实现补 `@satisfies`；`【计划】` 在实现落地前不得标注为已满足；`【非目标·未来资格】` 与 `【待验证债务】` 不作为已实现目标。

### 6.2 验证标注 `@verifies`（测试代码）

- 在真实执行该测试的测试函数/方法（如 `unittest` 的 `test_*` 方法；JS/TS 测试用例在第二阶段）之前，用 Doxygen/JSDoc 风格注释写 `@verifies TW-LLR-xxx`；一条测试可验证多个 LLR，一个 LLR 可由多条测试验证（方法级多对多）。
- `@verifies` 只写在真实断言该 LLR 行为的测试上；仅有标签不等于通过，必须由 CI 真实运行该测试且结果为 `passed` 才计通过；`failed`/`error`/`skipped`/缺失均不算通过。
- `@verifies` 不写入实现 `codeLocations`，不改变既有 `covered/gaps/coveragePct` 标注覆盖口径。

### 6.3 CI 报告（第一阶段仅 Python）

1. GitHub Actions 在 `ubuntu-latest` + Python 环境真实执行 Python 测试，产出 JUnit XML 与来源元数据（commit SHA、工作流/运行标识、测试命令、时间、环境、报告 SHA-256、测试源码树摘要）。
2. 平台严格导入：校验 XML 结构/必填属性/状态取值/重名与缺失用例/计数；重算报告与源码摘要并与元数据比对，不匹配或非法即拒绝且不落半成品。
3. 平台仅把 `passed` 计为通过；`failed`/`error`/`skipped`/缺失按原因保留且不计通过；结果并入单一 `trace-model`，并在前端与审阅包展示。
4. 信任边界：CI 结果标记为**自报，未验证签发者**（`issuerVerified=false`），SHA-256 仅证明字节一致，不证明签发者身份、独立验证或资格信用。
5. JS/TS 测试结果、前端真实 CI 验证、Playwright 浏览器 QA 与 VS Code 集成结果不在第一阶段接入，继续列为验证缺口；不得把计划中的导入能力写成已实现。

### 6.4 把 `【计划】` 条目转为已实现时

1. 确认对应生产 Python/JS/TS 代码、测试与 CI 报告链路真实落地并通过回归。
2. 将 LLR Content 的 `【计划】` 标签移除（Python 已实现且可被真实 CI 验证）或改为 `【前端验证未接入】`（仅前端实现）；同步更新本文件、GAP-REGISTER 与统计。
3. 为新实现补 `@satisfies` 与真实测试的 `@verifies`，提交 CI 运行，导入 JUnit 报告后按真实结果统计；不得预先把计划项计为通过。
4. 若只完成部分子能力，拆分/保留未完成部分为带标签缺口，不把部分实现写成全部满足。

## 7. 自检与复核

作者自检脚本位于 `.local/self_req_build/build.py` 与 `.local/self_req_build/check.py`（不入库），复核内容：

- 独立 `csv.reader` 解析 TOP/HLR/LLR/links；TOP/HLR/LLR 恰为两列且表头 `ID,Content`，links 恰为三列且表头 `SourceID,TargetID,Relation`；LLR 每行 Content 以预期标签或正常文本开头。
- ID 全局唯一、按三位顺序编号、无缺号；links 端点全部存在、方向正确、每个 HLR 至少连一个 TOP、每个 LLR 至少连一个 HLR、每个 TOP 至少连一个 HLR；无重复链接。
- 调用平台真实摄取校验：`PYTHONPATH=platform python -c "from pathlib import Path; from traceweave_platform.ingestion import validate_requirements; ..."`，将四份文件原始字节传入 `validate_requirements`；返回 counts 应与本基线统计一致、无 warnings 或仅有预期告警。
- 统计输出：总 LLR、各标签数量、正常 Python 条数、预计缺口条数与比例。

复核命令示例（在仓库根执行；Windows 下可用仓库自带或系统 Python 3.10+）：

```bash
PYTHONPATH=platform python .local/self_req_build/check.py
PYTHONPATH=platform python -c "from pathlib import Path; from traceweave_platform.ingestion import validate_requirements; r=Path('requirements/self'); print(validate_requirements({k:(r/f'{k}.csv').read_bytes() for k in ('TOP','HLR','LLR')} | {'links':(r/'links.csv').read_bytes()}))"
```

## 8. 维护规则

- ID 一经分配不复用、不重排；新增 LLR 追加在末尾并顺延三位编号；删除需求需在变更说明中留痕，不静默改号。
- 每条 LLR 单一职责、可验证、不空泛；正常 Python 条目不得带缺口标签；带标签条目须在 GAP-REGISTER 有对应理由。
- 能力状态变化（实现落地/回退、前端验证接入、债务关闭）时同步更新 LLR 标签、GAP-REGISTER、本文件统计与自检输出；`docs/self` 与 `requirements/self` 同提交维护。
- 本文件是内部追溯与标注指南，不是认证/批准记录，也不是 DO-330 符合性矩阵；资格相关声明以 DO330-TAILORING 为准。
