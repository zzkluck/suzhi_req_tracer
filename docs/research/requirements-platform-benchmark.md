# 需求管理与追溯平台竞争对标：DOORS Next 及现代/安全关键工具

> **调研日期／访问日期：2026-12-22。** 性质：公开资料桌面研究；未购买许可、未登录试用、未逐项实测。
> 范围：IBM Engineering Requirements Management DOORS Next（下称 DOORS Next 或 DNG；不是本仓库对接的 DOORS Classic）为主，兼看 Jama Connect、Siemens Polarion ALM、Perforce ALM（原 Helix ALM）、PTC Codebeamer、Visure ALM 和三个开源 docs-as-code 工具。
> 证据：正文 `[S#]` 是实际取得正文的官方页面，`[T#]` 是明确标注的第三方评论，文末给出版本、标题、URL。除明示“仅搜索摘要”者外未把检索摘要当全文。产品页是厂商自述，不是独立验证；功能随版本、区域、套餐、附加组件变化。

## 1. 执行摘要

1. **DOORS Next 不是“网页版 DOORS Classic”。** IBM 自己的对比把 Classic 定位为桌面、内置数据库、DXL 深度定制、高合规大型项目；把 Next 定位为 Jazz Team Server 上的 Web 协作平台，强在 rich-text／图形、跨 RM–QM–CCM 追溯、评审、仪表板、并行开发。IBM 在同一张表里对 Classic 的合规支持写 “Strong”，对 Next 写 “Moderate support with baselines and reviews” [S01]。这既是产品定位，也是对“整套照搬”的警告。TraceWeave 的权威需求端仍应兼容 DOORS Classic；Next 是另一个可读上游，不是我们要重建的引擎。
2. **DOORS Next 的核心骨架是“版本化需求库＋配置上下文＋人工责任”。** `artifact` 是可加类型的条目，`module` 是带编号层级的规格文档，`collection/view` 用于分组与复用；`stream` 可改，`baseline` 不可变，`change set` 将一组修改暂存后交付；链接有类型与语义有效性，内容变化可将链接标为 suspect，但最终 valid／invalid 由人确认 [S02][S06][S09][S14][S15]。这三条比任何界面皮肤都值得学：**明确权威对象、显式配置、把机器怀疑与人的结论分开。**
3. **基线比较是进入“变更审阅”的入口，不是全图。** DOORS Next 可比较同一项目区域的配置，找新增／缺失条目和同一条目的不同版本；但比较结果仅属于当前会话、不能共享 [S05]。官方还提示生成 Word 比较报告可能需要大量额外 JVM 堆，500 MB 数据在具体条件下可能需每并发报告 12–16 GB，堆不足可使服务器崩溃 [S16]。这暴露了重平台的可移植／可复现痛点。TraceWeave 应把**确定性的快照→快照差异产品化**：先回答“谁新增、删除、改了哪些字段、哪些关系变了”，再进入局部影响链。
4. **“suspect link”是待判断，不是失效证明；“link validity”是链接语义是否仍成立；“覆盖率”又是什么关系在工具定义的模型下齐全。** DOORS Next 在内容改变后自动标 suspect，人可设 valid／invalid，并以 validity summary 按上游／下游聚合；IBM 明确 validity 不能用来判断哪些 artifact 改变了，也不能替代配置比较 [S02][S15]。Jama 的 Live Trace 也同时问“覆盖是否完整”和“覆盖质量如何（suspect links）”，Trace Score 由项目关系规则定义 [S19][S20]。启示：TraceWeave 不应合成一个“真相分数”，应把**标注覆盖、执行证据、变更怀疑、人工判定**分栏显示，各自写清分母。
5. **评审与电子签名要在正确的对象上做。** DOORS Next 的评审可就 artifact、collection、module 发起，有 Approver／Reviewer／Optional Reviewer、草稿→进行中→已评审→定稿等状态；流中评审内容会变，所以正式冻结应在 baseline 上；电子签名签的是 baseline，记录签名人、时间、原因、评论，且当 Jazz Authorization Server 用 SCIM 时无法使用电子签名 [S03][S08]。TraceWeave 作为只读证据层，近期应做**认证后的审阅意见、处置、理由与不可变事件日志**，不伪造权威批准或电子签名；需签署的结论交回受控需求系统或组织规定的正式流程。
6. **互操作不是核心护城河，但对甲方是门槛。** DOORS Next 可导入 Word，导入导出 CSV、XLS／XLSX、DOORS migration packages、ReqIF，支持 OSLC RM 领域 v1/v2 的提供者与消费者、Reportable REST API 与 ETL [S04][S11][S12]。我们近期应守住有版本的 canonical JSON、CSV 防注入、HTML 自包含导出；把 ReqIF、OSLC、通用 Excel 映射当作**有真实项目需求才投入的适配层**，不要把有限工期花在重造协议栈。
7. **竞品的共同方向是“活追溯＋治理”，不是静态矩阵。** Jama 有 Traceability Information Model、Live Trace Explorer、suspect、baseline/reuse synchronization、categories、评审与签名；Polarion 有 LiveDocs、分支／派生复用、工作流审计、电子签名、时间机器、ReqIF；Perforce ALM 以需求–测试–缺陷–风险一体与基线合规见长 [S18][S19][S25][S26][S27]。TraceWeave 若只做“能搜索的连线图”很快同质化；机会在**可独立复核、离线冻结、低权限、不改权威源的证据包与变更审阅**。
8. **开源工具证明轻量路线可行，也暴露它不覆盖什么。** StrictDoc 用 SDoc／实验性 Markdown 存文本，导出 HTML、RST、ReqIF、PDF、JSON、Excel，支持需求关系和源码追溯（实验性）；Doorstop 每条是可进 Git 的 YAML；sphinx-needs 把需求当带类型、链接、可校验的 Sphinx 对象，但官方明说自身没有影响分析 [S30][S32][S35]。Git 擅长内容版本，不会自动给出“需求字段级语义 diff、关系嫌疑、评审责任”；这正是 TraceWeave 可加的薄层。
9. **最重要的产品判断：先补“可信变更闭环”，暂不补“全功能需求编辑器”。** 当前静态 demo→真实数据端到端已是首要缺口；并行中的 Phase1 项目中心／API／SQLite／ingestion／console 是承载。建议 Top 5：不可变快照台账与多快照导入（P0）、基线差异工作台（P0）、suspect 候选与局部影响（P0）、覆盖／缺口多口径处置台（P0）、有认证责任边界的评审批注与处置日志（P1）。可复现审阅质量包、配置化 profile、GTest 闭环等为后续候选，见 §6。**不要**先造 Jazz／GCM 式多流合并、富文本协同编辑、通用工作流 BPM、电子签章 CA、AI 自动确认链接；这不否定它们的价值，只是与我们的定位和现有能力不匹配。

## 2. 方法与来源

- **方法。** 用 `web_search` 发现官方域名下的文档，再 `web_fetch` 逐页读取；IBM 以 7.0.2／7.0.3／7.1.0／7.2.0 的公开帮助为据并标版本，未把 beta 当稳定特性；其他商业产品优先帮助中心与官方产品页，再用官方发布说明／价格页补充。对历史上功能名称变化（Helix ALM→Perforce ALM；Intland→PTC Codebeamer）以官方现名行文。来源以实际 URL 为准，不杜撰页码、版本号或价格。
- **证据分层。** ① 官方“怎么做”文档＝功能存在与机制证据，不代表质量、安全或合规通过；② 官方产品／价格页＝厂商定位与商业声明，尤其“覆盖”“合规模板”“AI”只记厂商说法；③ 第三方聚合评论 [T1][T2]＝样本自选、不可代表全体，只用于提示实施成本／学习曲线，不用于证明竞品“做不到”。未购买许可实测、未做招标级功能验证、未做许可法律意见。
- **限制与失败记录。** 本文不是认证或采购结论。IBM 产品营销页抓取只返回空壳／无关内容，不能据此报功能或价格；Jama 两个附件直连失败，仅搜索摘要提及的签名细节未当全文；PTC 支持页抓取返回“浏览器不受支持”的空正文，故 Codebeamer 的 suspect／基线比较细节只作“官方索引线索”，矩阵标未核实。PTC／Jama 等页面渲染可能有区域／套餐差异，未登录不能验证数据库行级行为。AI 仅记录官方页面明确存在的产品／附加组件，未评测模型、数据边界或效果。
- **调研基准（据任务给定与本分支实际文件）。** TraceWeave rc2 仍是以合成 ADM 为主的离线只读原型：R4 引擎有 canonical `traceweave/v1`、coverage（仅 `@satisfies` 标注覆盖率）、GTest 执行证据研究域；后续有 `hierarchy/**` 三层 overlay、`project_import/**` CMake 导入、`onboarding/**` 交接、`doors_sync/**` 排队与 staging、前端“聚焦追溯”与覆盖缺口等。真实 DOORS 8.3/9.2、DXL 模板与 Windows 代理未实机；工具未鉴定。并行开发的 Phase1 项目中心、API、SQLite、ingestion、console 是他人工作，本报告只把它们当作建议承载，不宣称已验收。

## 3. IBM DOORS Next 深度拆解

### 3.1 定位、部署以及与 DOORS Classic 的边界

| 维度 | DOORS Classic（IBM 对比文描述） | DOORS Next | 对 TraceWeave |
|---|---|---|---|
| 界面／平台 | 桌面客户端、专有服务器＋内嵌数据库 | Web；Jazz Team Server＋商业数据库，可选应用集成 | 我们对接 Classic 的只读摆渡；Next 原生 Web／OSLC 是另一入口 |
| 定制 | DXL：自动管理、指标、业务逻辑、UI、集成 | Jazz 共享类型、项目流程、扩展 API［S02］ | DXL 只读出口仍正确；不要假定 Next 可用 DXL 直取 |
| 协同 | 通过可选 Web Access 有限协作 | dashboards、reviews、comments；RM/QM/CCM 一体化 | 可学的不是重界面，而是评审责任与审计语义 |
| 合规定位 | IBM 称强项：基线、电子签名、往返导入导出 | IBM 自评 “Moderate support with baselines and reviews” | 说明 Next 不是按 DOORS 高合规位替代；也说明“厂商称支持”≠认证 |

两边共享追溯概念，可互链（OSLC RM），Classic 导出的 modules／objects 可导入 Next [S01]。IBM 确认 SaaS 与本地部署形态：本地版运行在 Jazz；SaaS 文档说明 ELM SaaS 按月／年预订、按授权用户或并发用户计、超额另计等机制 [S01][S14][S17]。**没有从官方读到可直接引用的公开单价**，不引用第三方估价当报价。配置管理（components/streams/baselines/change sets）在本地需管理员按注意事项取得 activation key，在 SaaS 是附加服务且须由服务提供商启用 [S14]；这说明 CM 并非所有部署开箱齐备。

### 3.2 对象模型、编辑、模块与视图

- **需求是有类型的 artifact。** DOORS Next 在共同库中存 stakeholder／business／system／product／hardware／software 等需求，格式可为图、表、表单和文本；需求关系可形成 web of dependencies。可在 grid 或 tree 查看顶层与下钻链接 [S02]。项目初始化用模板定义 artifact types、attributes、link types、folder；可扩展 rich-text、商业流程图、用例、故事板、界面草图等 [S01][S02]。
- **module 是结构化文档，不等于单独的需求记录。** module 内有可排序、可缩进编号的 artifact；支持在选中 artifact 前后或作为子项插入新／已有条目、批量设属性、移除、链接、评论、打标签、评审。存在不依赖模块的 base artifact，可被多个 module 复用；module 中链接对引用它的模块可见。可按 tag／类型／属性过滤并保存视图；可导出 PDF、Word、HTML 或 XSL-FO 文档式报告 [S09]。导入 Word／富文本时按结构、关键词或分隔符识别 artifact，属于便利也有切分错误风险，不能当语义正确的保证 [S09]。
- **collection 与 views。** artifacts／modules／collections 页面有筛选与保存视图；集合可整体送审（送审后条目列表由 collection 定义） [S03][S07]。Views 是可复用的内容子集（筛选条件＋列＋排序等）。共享 view 可由有权限者创建／修改，并按 process area／roles 控制可见；普通成员可建个人 view。保存的 view 可生成链接、报告或导出 CSV [S07]。
- **筛选有边界。** 可按 ID、文本、创建者、artifact type 等筛；字符串属性筛选只看前 449 个字符，全文搜索看全部；Db2 对字符串输入超 253 字符限制、Oracle 对 IN 列表 1000 个上限；模块分组支持基本属性 AND／OR／NOT，但枚举、tags、links、全文、workflow state 不支持部分否定组 [S07]。这些是实现“可配置视图”时应学的诚实边界说明：让用户知道筛了什么、漏了什么。tags 可用于模块内容组织，但本次未读取独立标签管理文档，不推断层级／继承。
- **导出≠往返同步。** 文档式报告便于分发审阅；CSV 等是交换方式；真正受控变更仍应在需求库内走版本／配置／评审。TraceWeave 的 HTML／CSV 应定位为**只读证据快照**，绝不包装成可回写需求的 XLSX。

### 3.3 追溯、suspect links、link validity 与影响分析

1. **显式类型链接。** 需求间可建 relationship，有 Link To／Link From／Elaborates／Satisfies／Validated By 等类型，也可自定义；权限可按 link type／attribute／location 控制 [S06][S10][S15]。链接存储于需求系统而非从相似标题猜测。
2. **自动标疑。** Overview 称 Links Explorer 图形化展示 artifact 间链接；artifact 改变后自动把其出发的链接标 suspect，沿 suspect links 可找受影响需求 [S02]。这是一套以变更为触发的人工复核工作流，不是自动推断语义是否成立。
3. **三态人工裁定。** Link validity 的 Suspect 是“无人明确确认”，Valid 是团队确认两版本内容满足链接意图，Invalid 是团队判定不再满足；Valid／Invalid 由人设置。内容改变可把状态重置为 suspect；报告不可达时可能 Undetermined [S15]。注意它明确不是：日期检查、配置比较、变更清单；不能单凭 validity 找哪些 artifact 改了 [S15]。
4. **聚合有方向。** validity summary 是 artifact 级汇总：非对称链改任一端影响下游 artifact 的 summary；对称链影响两端。DOORS Next 的 Validated By 链不计入上游 requirement 的 summary，影响下游测试端 [S15]。所以做“影响分析”至少要存储 source／target／direction／link type，不可只有无向边。我们仅从导出得到部分链接时需要标覆盖不全，不可显示成完整组织图。
5. **覆盖是模型相对的。** IBM 举的度量例是 “Requirements covered by test cases”；Jama 用关系规则定义覆盖与 Trace Score [S02][S19]。因此覆盖不是绝对真理。TraceWeave 现有 `coveragePct` 仅“有至少一个可解析有效 `@satisfies` 代码锚点的 LLR 占比”；未来测试域、人工确认域必须另名、另分母、另口径。

### 3.4 基线、流、变更集与配置比较

- **三层配置。** component 组织 artifact；stream 是可改的版本化工作环境；baseline 是不可变配置，是某时点项目快照、可作为新工作起点，创建新 stream 时自动建前一 stream 的 baseline；change set 可选，把相关变更与流隔离，交付后可见、可再交付其它流；流有 flow target，可从共同流接受变化 [S06][S14]。若安装 Global Configuration Management（GCM），配置主管可把多个应用局部配置组成全局配置，使跨工具链接解析到正确版本，服务跨产品线／变体重用 [S02][S06]。这是完整产品配置管理，远大于 Git branch。
- **能力一大半在治理。** 配置管理须管理员启用；可比较 stream、flow target、baseline、collection 或其它同项目区域配置，判断差异是不同 artifact（URI／name）还是同 artifact 的不同版本 [S05][S14]。修改历史可看谁何时改了什么并可恢复旧 revision [S02]。但这些功能的可靠使用依赖组件／权限／交付流程的配套，不能只复制按钮。
- **比较结果轻，报告重。** 会话内比较不可共享，其他成员要复现须自己执行 [S05]；另有 compare configuration report 可包含元素、属性、change sets 等并导 Word，但官方给出严重资源警告及可能需要大 JVM 堆，甚至使服务器崩溃 [S16]。这正给 TraceWeave 留下空间：把 diff 结果本身存为可寻址、可导出、可回放的版本化 JSON。
- **传给我们的反模式。** 不在第一阶段做多 writers stream／deliver／accept／merge；不把“线性时间线”伪装成并行配置管理；不把 Git commit 当作自动需求审批。先做不可变快照的身份、来源和差异。

### 3.5 评审、电子签名、审计与权限

- **正式评审。** 可对 artifacts、collections、整个 modules 发起；角色有 Approver（逐条 approve／disapprove／abstain）、Reviewer（review／abstain）、Optional Reviewer（不计总进度）；典型状态 Draft → In progress →（可暂停）→ Reviewed → Finalized，逾期在到期日午夜后自动 Overdue。定稿后不可修改；可生成评审报告、邮件通知、收集评论与投票 [S03]。这些是人工责任流程，不是自动质量证明。
- **在哪审很关键。** stream 中可编辑 artifacts，变化会反映到评审里，仅当内容不会大改时才在流上审；若不可配置管理又不想冻结，要从 baseline 审。模块评审可按保存 view 选定具体条目；批准／反对／弃权逐条记录 [S02][S03]。
- **电子签名限定对象。** 可配置 baseline 必须电子签名；管理员可设含义说明、是否强制 comment／reason 列表；签署时输入用户名密码，签后 baseline 显示 signed by、signed on、reason、comment [S08]。注意：签名附在 baseline，不是所有批注、每个编辑或导出；文档明确 SCIM 配置下不可用电子签名 [S08]。不是通用 CA／符合某法规的证明。
- **历史与审计。** DOORS Next 跟踪元数据如谁改了什么；artifact revisions 可回看／撤回 [S02]。Review 有参与状态和评论记录 [S03]。本文未独立验证其防篡改、留存年限、电子记录法规（如 21 CFR Part 11）符合性，不作此声明。
- **细粒度 RBAC。** 权限按项目／团队角色分配；可基于 artifact types、attributes、link types 和 folder／artifact／module 位置赋 create／modify／delete；项目流程可共享给其他项目复用 [S10]。启示：只读不是“没权限需求”；导出文件、评论、范围都可能敏感。TraceWeave 原型当前静态无认证，不能把浏览器输入的“reviewer”当可追责身份；生产化前应最小权限、服务账号只读、按项目隔离。

### 3.6 报告、API、OSLC 与导入导出

- **两套报告路径。** 有基于实时数据的 document-style reports，也有 data warehouse／Report Builder 指标与趋势。官方重要警告：启用配置管理的项目**不填充数据仓库**，所以不出现在数据仓库报告中；配置数据要另用 Report Builder 的配置报告路径 [S13]。这提醒我们：真正可信的报告应声明数据快照、配置和口径；“实时”与“可重现”常是张力，TraceWeave 选冻结语义是正确的。
- **集成协议。** OSLC RM 领域 v1/v2：DOORS Next 是 RM provider 与 consumer，可从 CM／QM 消费，提供 RM 链接与资源；有 delegated UI、compact／rich hover 等 [S02][S12]。Reportable REST API 可用于实时报告与数据采集作业，类型／属性变更需配套数据采集 job 刷新，某些字段可能要全量重载后才更新 [S11]。OSLC／REST 降低集成成本但不等于零配置；第三方评论甚至提生态绑定，但这是观点不是实测。
- **文件交换。** Word 可导入；CSV、XLS／XLSX、DOORS migration packages、ReqIF（.reqif／.reqifz）可导入及／或导出 [S04]。ReqIF 适合跨组织／不同工具交换规格；DOORS migration package 是迁移工具而非通用实时接口。对企业问“能否从 DOORS Next 导出给我们”时应先定义只读快照 schema、范围、权限与再分发规则，不能假设拿个 Excel 即完整关系／基线／审批语义。

### 3.7 最小可借鉴模式与重型能力取舍

| DOORS Next 能力强项 | 最小可借鉴内核 | 不照搬的重型部分 |
|---|---|---|
| typed artifacts／modules／views | 每种证据对象有类型、稳定 ID、字段语义、可保存且可解释过滤条件的视图 | 富文本所见即所得编辑、图片／故事板／文档生成平台 |
| links＋suspect＋validity | 不可变 links、变更触发的 suspect 候选、独立人工状态、方向／类型 | 全组织全图、自动语义裁决、庞大 Links Explorer |
| streams／baselines／change sets／GCM | 快照身份＋baseline-to-baseline 内容／链接 diff＋来源 lineage | 多流写入、deliver／merge／无限配置组合 |
| lifecycle reviews＋e-sign | 状态机、角色、到期、冻结基准、append-only 决策与理由 | 重 BPM、密码电子签、法定电子签章、飞书通知矩阵 |
| reports／OSLC／ReqIF | 有版本契约、可复现导出、声明口径；按需适配 | 先建全套 REST/OSRM 服务、data warehouse/ETL、需求编辑库 |

## 4. 竞品矩阵

> 读法：每格先记能核实的机制；**未核实＝本次未取得足够官方全文，不等于没有**。商业产品的价格均未取得可公开引用的权威数字；不要拿未标日期第三方便宜估价作预算。云／自托管以官方页面为准，法务／部署最终由甲方环境验证。

| 工具／定位 | 部署与许可线索 | 需求编写、组织与复用 | 追溯、覆盖、嫌疑 | 基线／版本比较 | 评审／签批／审计 | 合规／开放接口／Git 友好 |
|---|---|---|---|---|---|---|
| **IBM DOORS Next**：商业 ELM 需求管理，Jazz Web | 本地 JTS／商业库；SaaS（授权／并发、超额机制）；CM 在本地需 activation key、SaaS 是附加服务；无公开单价核实 [S01][S14][S17] | rich-text／图形；artifact、module、collection、视图；Word／CSV／XLSX／ReqIF 交换 [S02][S04][S09] | links 多类型；改变自动 suspect；valid／invalid／suspect＋summary；度量例“需求被测试覆盖” [S02][S15][S13] | streams、immutable baselines、changesets、GCM 可选；比较会话不可共享；比较报告重堆内存警告 [S05][S14][S16] | 三类评审角色、生命周期、Finalized；baseline 电子签名可强制 reason／comment，SCIM 时不可用；细粒度 RBAC [S03][S08][S10] | OSLC RM v1/v2 provider／consumer；Reportable REST；合规定位 IBM 自评 moderate；非 Git 原生 [S01][S11][S12] |
| **Jama Connect**：商业端到端需求、验证与风险 | 有云托管与自托管；自托管发布说明含 K8s Helm、联网／air-gapped 部署；价格页列 Creator／Stakeholder／Reviewer／Test Runner，无公开数字 [S21][S22] | item 为基本单位、Explorer 树；模板；Reviews；Word／Excel 自定义模板导出；Categories 管变体；Reuse＋synchronization [S18] | Traceability Information Model 定义所需关系；Live Trace Explorer 按关系规则算覆盖与质量；suspect links 单列；测试计划／执行回溯 [S18][S19][S20] | baseline 冻结所选条目当前版本及关系，可恢复／复用／导出；reuse 比较同步项差异；未核实内置 baseline diff 的机制 [S18] | 结构化 Reviews；电子签名用于审批与签收；Reviewer／Stakeholder 等角色权限由官方价格页描述 [S18][S22] | 官方 Airborne Systems 称 ARP4754A／ARP4761A／DO-178C／DO-254／DO-326A 对齐框架模板；ReqIF／Jira 同步是 Interchange 附加组件；REST API（定价页称 Creator 可用） [S18][S23][S24][S22] |
| **Siemens Polarion ALM**：商业统一 ALM，需求＋测试＋发布 | 官方产品页称 100% 浏览器、小团队至千人；本次未核实具体托管选项／价格 [S25] | LiveDocs 共同编辑规格，文档可派生／复用／分支；工作流管理；Word／Excel 规则导入、离线导出回导；内置 ReqIF [S25] | 需求到测试用例及单条测试记录；逐层追溯；影响分析树；需求质量问题关联 [S25] | 文档复用、派生、分支及主规范到分支文档变更分发；时间机器回看历史；配置版本控制 [S25] | 可定义工作流强制状态；完整审计跟踪、电子签名、安全；电子签审批规格、故事审批 [S25] | 内置模板；审计／合规厂商称；Java Open API、Web services API、插件；Git／SVN／Jira／Azure DevOps／Simulink 连接器；非 Git 原生 [S25] |
| **Perforce ALM**（原 Helix ALM）：商业需求／测试／缺陷／风险一体 | 商业；本次产品页未核实部署与价；曾是 Perforce 收购 Helix ALM 现名 [S26] | 需求捕获／追踪、复用跨项目、评审、可配置工作流；测试用例、测试运行、缺陷、风险一体 [S26] | 自动／端到端追溯、统一追溯矩阵；需求–测试–问题链；风险 FMEA／影响分析；suspect 链接未核实 [S26] | 可比较基线、生成追溯矩阵；合规选项对基线变更记详细审计与电子签 [S26][S27] | 基线合规可要求修改基线时输入电子签、可选原因／密码组件；AD／LDAP／IdP 校验；审计仅基线基本元数据，不含源条目或链接选项 [S27]；其他评审产品页声称 [S26] | REST API；Jira／Jenkins／Slack 集成；具体标准认证／模板未核实；非 Git 原生 [S26] |
| **PTC Codebeamer**：商业 ALM＋产品线工程／变体 | 官方 FAQ：cloud-ready、on-premises、SaaS-enabled Codebeamer+；按角色／用量弹性许可，联系 PTC；无公开价格 [S28] | Requirements & traceability、测试质量、软件风险合规、产品变体；模板；AI 为单独附加 [S28] | 官方页称端到端需求–风险–测试–变体数字线程、实时追溯；suspect 具体机制本次未从全文核实（仅官方索引摘要提及 propagate suspects） [S28] | 官方 FAQ 称 immutable baselines、Streams、baseline、Delta Merge（Beta）等；基线对比细节只有官方索引标题线索，页面未渲染全文 [S28] | 官方 FAQ 称 reviews、audit-ready doc、review histories；电子签细节未核实 [S28] | 模板列 ISO 26262、ASPICE、IEC 62304、DO-178C 等；OTA 等平台集成官方声称；API／许可证细则本次未核实；非 Git 原生 [S28] |
| **Visure ALM**：商业一体化 ALM（requirements/risk/test/change） | 官方页称云或自有基础设施，乃至 on-prem LLM 供 air-gapped；14 天试用；无公开价格 [S29] | 需求 structured capture、模块／自定义属性／版本历史；Word／Excel／IBM DOORS 导入；需求与测试／风险／变更同模型 [S29] | 双向链接、覆盖缺口、影响分析偏批准前；风险 FMEA 关联；是否自动 suspect 本次未核实 [S29] | baselines、跨 release 比较、signed release baselines；具体 diff 机制未实测 [S29] | 角色审批门、person-attributed approval、决策记录、审计；RBAC、SSO、SAML 2.0；电子签具体实现未核实 [S29] | 官方称 DO-178C／DO-254、ISO 26262、IEC 62304、EN 50128、ASPICE 等标准对齐流程；ReqIF、API/SDK、REST 注释、Jira／Azure DevOps／GitLab 集成；Vivia AI 厂商声明未评测 [S29] |
| **StrictDoc**：开源文本化需求与规格 | Python CLI／Docker 等；Apache-2.0 [S30][S31] | SDoc（.sdoc）＋Markdown（实验）；文档树、需求节点、可扩展 grammar 自定义字段；Web UI 可看编但 WIP；可导出 HTML／RST／ReqIF／PDF／JSON／Excel [S30] | 需求父子关系、Requirements Traceability、Documentation Coverage；需求到源码追溯为实验性；suspect／基线 diff 未核实 [S30] | 文本可放 Git；未核实内置基线、审批、电子签名；官方安全警告：Web 服务未加固，不能当共享公网服务器 [S30] | 未核实内建电子签／正式审批；官方提供模板线索 DO-178C／ECSS 但需逐项评估 [S30] | 开放格式 ReqIF／JSON／Excel 等；本地优先、离线可跑；Git 友好来自纯文本与 CI，不是内建 Git 流程 [S30][S31] |
| **Doorstop**：开源 Git/YAML 驱动需求管理 | Python 3.10+、pip；LGPLv3 [S32][S33] | 每项需求／测试 YAML 文件；目录组成 document；父子 document 构成层级树；CLI create／add／link [S32][S33] | 校验条目与链接、完整性检查、发布文档；可追溯矩阵等输出文档见索引摘要［非本文全文］ [S32][S33] | 依赖外部 VCS 做历史；未核实内建 baseline 比较／签名 | 未核实正式评审、电子签、RBAC／SSO；不是企业审计产品 | 无强制云；文本放 Git；无官方 REST API 证据；维护状态有冲突：v1.1 RTD 顶部称 1.0 起不再活跃开发，当前 GitHub README 称 active，需自行核验版本／分支 [S32][S33] |
| **sphinx-needs**：开源 Sphinx 文档即代码追溯 | Python Sphinx 扩展；开源；官方仓库清单检索摘要标 MIT，未取得独立许可全文 [S34][S36] | 在 Sphinx 文档里定义 typed needs、字段、链接；模板、needtable／needflow／needpie；从 needs.json 导入及发布；可导入 Jira／GitHub／表格数据 [S34][S35] | typed links、backlinks、schema validation、JUnit 等测试知道结果转 needs（配套扩展）；官方明说自身没有影响分析，ubCode 才提供 diff [S34][S35] | needs builder 保存各文档版本 needs.json 并列；Git 存源；非专用语义基线／签名系统 [S34][S35] | 未核实正式签批、电子签名、RBAC；质量门可由构建警告／schema 规则实现，不是法定批准 [S35] | 能定义适配 ISO 26262／DO-178B/C 的对象模型是灵活配置，不等于预先认证；needs.json 集成；Git／CI 友好 [S34][S35] |

**第三方评论仅作实施风险提示。** PeerSpot IBM 页的匿名列述：旧 DOORS 迁 Next 的过程“horrible”、需要持续升级／补丁与专职团队、界面重而点击多、许可证不便宜但质量高；也有用户明确只建议先培训、尽量保持开箱配置，且有人称 Classic 特有功能仍必须用 Classic [T1]。Polarion 页评论称赞灵活工作流与追溯，同时提到配置／安装难、界面负担、升级与大更新维护成本、GUI 无正式验证用户时学习曲线 [T2]。这些是投诉样本，不是统计结论；共同指向重平台的总拥有成本不止许可证，还含实施、培训、管理员和升级。

## 5. 关键能力：最佳实践与对 TraceWeave 的用法

### 5.1 追溯与影响分析 UX：从问题进入局部证据，不先铺全图

- **竞品共同模式。** DOORS Next 用 grid／tree 给链接上钻下钻，用 Links Explorer 沿 suspect 展开受影响项 [S02]；Jama 的 Live Trace Explorer 在项目树选中一项才生成聚焦图，以项目关系规则计算覆盖、用 suspect links 衡量覆盖质量；它是保存／编辑图表的活动视图，功能需管理员启用，不是默认将全项目永远铺成一张图 [S19][S20]。Visure 官方页面把“双向链路、批准前影响分析、提前标覆盖缺口并关联风险”放在核心叙事 [S29]；Polarion 则把实时影响分析树接到变更请求与原计划／资源 [S25]。
- **要学。** 入口是用户问题：这条 LLR 的证据在哪、这个源码文件影响哪些需求、这条测试失败会回溯到谁、这个变更下游需谁看。默认展示聚焦节点的一层或受控若干层，按关系方向／类型分组，每跳有可回溯来源；扩展时按需加载、保持上下文。Jama 的 Trace Score 是把规则化关系 completeness 汇总；值得学的是**规则可说明**，不是照搬一个百分数。Polarion 时间机器提醒版本上下文要随图一起显示。
- **不要学。** 大而全血缘图、用颜色或力导向布局代替解释、边没有类型／方向／时间、以“全部需求都在一张图”作为完成标准。TraceWeave 现有旗舰检索优先＋局部证据链、6k 合成压测是正确方向；6k 非真实 SLA，真实项目规模仍需另行验证。
- **TraceWeave 形态。** 一套统一对象头（需求 ID、快照 digest、项目、层级、状态限于非权威词汇），五个入口汇合：搜索需求、源码文件／函数、测试名、覆盖缺口行、基线 diff 行。核心卡片先答“凭什么连这里”：标注原文、注释种类、代码位置、解析状态、signature 摘要或 diff 原因；再提供上下游分组。证据候选与正式证明分色／分标签，不只靠颜色。**源码反向**要能由文件／函数回到候选锚点与 LLR；**测试反向**由运行记录回到候选验证关系；**需求正向**由 LLR 到声明锚点、疑似受影响下游、缺口。没有导出的顶层链接时停止并明说“链接数据未采集”，不得由编号猜。

### 5.2 变更、基线与版本：先保存事实，再做影响与怀疑

- **事实与解释分层。** 基线是同一时点的一组“对象版本＋关系版本”，不只是压缩包或 commit ID。先记录不可变输入、scope、类型／profile 版本与指纹，再产出 diff；“疑似受变更影响”是从 diff×链接×profile 推导的候选，可重算、可给规则版本；人的处置另写日志。三层不可混成同一个 `status`。
- **diff 的对象。** ① artifact 集：新增／删除／仍存在；② 同 ID 的内容／属性：标题、陈述、状态、自定义字段等逐字段旧新值；③ links：新增／删除／同键但类型或方向／限定词变化、端点消失（dangling）；④ 文档结构：module 顺序、父子层级若在契约内则单列，不在就不假装可比较。移动的 ID 不作语义匹配；“删旧增新”与“字段修改”不是同一事实。每条差异带稳定目标键与来源 digest，页面可过滤、导出，别只给红色总数字。
- **怀疑的逻辑。** 学 DOORS Next“上游内容改→关联下游 suspect→由人决定 valid／invalid” [S02][S15] 和 Jama“suspect 是覆盖质量维度” [S19][S20]。TraceWeave 可先落地保守规则：两快照中都存在且有显式关系的边，若其 profile 定义的实质 upstream 内容字段改变，则出候选；对称类型两端任一变化可候选；端点上新／移除／断链单列 dangling；仅 metadata／导入时间变不触发。绝不把候选叫 invalid、缺陷或验证失败。覆盖不到的关系比假联动更危险，要显示“仅对已导入链接可分析，非完整影响集”。
- **基线与变体。** DOORS Next 的完整 CM 含可写 streams、changesets、交付、GCM；Jama baselines 是当前选中 items 及 relationships 的冻结，可恢复、复用、导出，并用 reuse synchronization 看库与变体差异；Categories 是 Jama 的变体组织方式 [S06][S14][S18]。TraceWeave 不先做多 writers 合并／分支回写，可做**只读基线谱系**：快照有 parent、label、scope、tags；比较同项目或授权跨项目同 profile 的两冻结版本。变体管理先以标签＋独立快照存在，不承诺自动派生继承。

### 5.3 评审、签批、审计：人工责任边界就是产品边界

- **机制对标。** DOORS Next 把评审设于 artifact／collection／module，有角色、状态、到期、逐项判断与定稿冻结；流中可变、baseline 冻结，所以正式验证要冻结对象。电子签名施加于 baseline，要求身份再验证、reason／comment，记录谁何时签；文档明确 SCIM 配置无法用 e-sign。Perforce 的“合规选项”也是基线 add／modify／delete 时要求签名与记录原因，且其审计只含基线基本字段、不含源条目或链接选项 [S03][S08][S27]。Jama 官方价格页把 Reviewer 描述为可反馈并电子签收，并区分 Creator／Stakeholder／Test Runner 能力 [S22]。这些差异说明：**先定义要签哪个字节级的对象、谁负责、能证明到什么范围。**
- **TraceWeave 该做。** 只读不改 DOORS 是长期原则，但审阅者可在 TraceWeave 对冻结的证据快照做**非权威工作记录**：评论挂到对象／字段／链接／证据行、主题线程、待办、处置建议、理由、决定时间、依据 digest。在尚无认证身份时只能叫本地草稿／匿名备注，不可计入“审阅完成”；Phase1 若提供账号，使用服务器会话识别 actor、角色分离、项目隔离和 append-only 事件（更正追加不覆盖，管理员也不是普通用户）。导出记录注明“TraceWeave 内的分析处置，不修改需求，不是 DOORS 批准或电子签名”。
- **近期别做。** 法域级电子签章／证书／长期验签、21 CFR Part 11 或 DO-330 合格声明、可代办批准、自动把审阅意见写回需求库、全员大工作流。认证、留存、身份核验、电子记录要求须组织法务／质量／适航确认。安全关键不等于 TraceWeave 自动有资格；审计日志也不自动证明内容正确。

### 5.4 可配置性与数据交换：版本化适配，不把协议当核心

- 对标发现所有成熟工具都有“可配置”神话背后的边界：Jama 的项目关系规则决定覆盖分母与 suspect 质量；DOORS Next views 保存筛选／列，但模块复杂条件只支持某些字段类型、有数据库字符／ID 数限制 [S07][S19][S20]。因此可配置的第一要求是**可解释与可测试**：每项目 profile 版本化（ID 解析、字段别名、链接类型、方向／对称、哪些状态算人工确认、哪些字段变动触发 suspect、分母是什么）；导入前预览列映射、未识别列、重复 ID、行号、被跳过行，不静默降级。
- **交换优先级。** 已有 CSV（UTF-8 BOM、RFC 4180、公式注入防护）、自包含 HTML、Doxygen 注释目录、DOORS 九列快照／trace-links 受控导出、GTest XML 是资产，先统一成有 schema 版本与来源清单的只读输入。Excel 只在真实用户样本驱动下加适配；ReqIF 可在 Later 评估导入（以及有明确需要才导出），OSLC 尽量作为上游集成协议而非自建全套；DOORS Next 目前仅调研，不声称已集成，也不直接读其生产数据库。DXL 只属 Classic，不能想当然用在 Next。
- **导出。** 不应只给 PDF／截图；提供 canonical JSON＋manifest＋校验和＋自包含 HTML／CSV。报告标 `generatedAt`、工具版本、profile 版本、输入 digest、范围、缺口定义、已知限制、demo 标识（合成时）。竞品报告动辄重 JVM／多组件 [S16]；我们的轻量可复现是应守住的工程契约。

### 5.5 AI 与开源 docs-as-code 的可学之处

- **AI：官方只确认存在，不等于适合本场景。** Jama 帮助称 Advisor 是附加组件，用于需求提炼与自动生成测试用例；Codebeamer 官方 FAQ 说 AI 是单独 add-on，能力含需求／测试生成、歧义检测；Visure 宣传 Vivia 治理式 AI、每条建议须人工接受，可在自有基础设施用 on-prem LLM [S18][S28][S29]。本文未评测任何模型的准确性、隐私或审计效果。建议 TraceWeave 近期不将 AI 放入声明／判定路径；若未来做离线摘要检索，也必须可关闭、数据不出内网、每项 AI 输出带不确定性／来源并可拒绝，不得自动新建、确认或消除 suspect。
- **StrictDoc：文本是一等公民。** Python ≥3.10、Apache-2.0；需求文档以人类可读 SDoc 或实验性 Markdown 存储；文件树→文档树，需求可链接成 parent-child 以派生追溯与覆盖；自定义字段可表达 ASIL／验证方法；可导出 HTML／RST／ReqIF／PDF／JSON／Excel；需求→源码追溯尚实验性。官方警告 Web 服务未加固，不宜作为公网共享服务器；2k–3k 需求增量性能是作者自报经验非我们 SLA [S30][S31]。可学：schema／grammar、plaintext 可审、多 exporter、实验功能明标；不可把 StrictDoc 当现成带审批和基线审计的产品。
- **Doorstop：Git-native 最小核。** 每需求／测试一个 YAML，目录是文档，文档有父子关系；CLI 创建、加条目、链接，校验完整性与发布。LGPLv3，Python 3.10+ [S32][S33]。适合最小团队把需求放代码版本旁；基线、评审、电子签、RBAC 未见内建证据。注意维护口径不一：RTD v1.1 首页称 1.0 起不再活跃开发，而当前 GitHub README 称 active development，可能文档版本／分支不同 [S32][S33]；采购／引入前必须向维护方核实，不能把旧博客当现状。启示：Git commit 提供历史与来源，但字段级语义 diff、审批状态、链接怀疑需上层工具。
- **sphinx-needs：把要求变成可验证的图。** 用于 Sphinx 文档的 Python 扩展；`needs_types`、链接类型、字段 schema 校验、反向链接、needtable／needflow／needpie、needs.json 导出，全在构建时从文档派生 [S34][S35]。社区配套可把 JUnit 等报告转 needs，官方明确 sphinx-needs 自身没有 change impact analysis，ubCode 才提供 diff [S35]。可学：规则违反可让 CI warning／error（`-W`）、需要对象可带状态／版本、needs.json 提供交换。需区分“构建校验”与“法定审查通过”；工具不能证明测试已执行或需求正确。

## 6. 对 TraceWeave 的产品路线建议

> 优先级是产品建议，不是交付承诺。`Now`＝Phase1 真实后端可用后立即切的纵向能力；`Next`＝依赖 Now 数据／身份后下一阶段；`Later`＝观察／条件触发。所有建议仍须另开设计、实现、独立评审；本报告没有实施任何一项，也未验证 Phase1 完成状态。编号可作后续 issues 的主题。每组中“验收”是建议的下游测试／验收条件，不是目前测试结果。

### 6.1 Top 5（先做，按价值／依赖排序）

**R1〔Now · P0〕不可变快照台账与多快照导入。**

- **用户问题／形态：** 单份 demo 模型不能回答“和上个基线比变了什么”；项目页设“快照台账”：快照名、来源系统／格式、模块或工程范围、编译 preset 等范围元数据、生成时间、导入时间、digest、需求／链接／锚点计数、parent。可并列选择两快照；当前正式证据／工作候选分开，导入不自动替换生效指针。
- **数据／API／实现：** 放在 Phase1 SQLite 持久层；新版本化 manifest `traceweave.snapshot-manifest/v1`，持久化“原始冻结字节 blob（或含哈希的受控留存引用）＋规范化 evidence 投影”，内容寻址不可覆盖；`(project_id, sha256)` 幂等唯一；API `list/get/import` 返回 digest、大小、profile、来源、计数、解析诊断。导入走已隔离读取，缺范围／profile 不猜；先支持既有 `traceweave/v1`、受控 `doors-csv-v1`／trace-links，记号 `demo:true` 原样保留。
- **价值／风险／边界：** 是差异、审阅、导出的共同地基；风险是只存“已解析 JSON”丢失原文、导入时钟被误当来源认证时间、长期留存敏感源码。SHA 只证明字节指纹，不证明来源真实；不替代 DOORS 基线或 Git tag。
- **验收：** 同一 manifest 重导幂等；两个版本并存且原始 hash 不变；异常／重复 ID 整单拒绝不部分入库；能按 digest 取回且诊断可解释；无静默篡改 active；存储访问受项目权限限制。

**R2〔Now · P0〕基线差异工作台（semantic snapshot diff）。**

- **用户问题／形态：** 变更评审者拿到两个版本只有全文或普通文本 diff，看不出字段级、对象级、关系级变化。新页面／工作台选 A（旧）、B（新），摘要“新增 n／删除 n／修改 n／关系新增 n／删除 n／类型或端点改变 n”，页签按对象种类及 relations；点击修改看并排旧新值、变更字段、稳定 ID、值摘要；空差异必须注明两 scope／profile 是否可比、链接导出是否完整。
- **数据／API／实现：** 独立纯函数／契约 `traceweave.baseline-diff/v1`（宜位于不依赖 UI 的引擎层或后端 domain，不改已冻结 R4 模型语义）：artifacts 以命名空间内稳定 ID 匹配、typed attributes 分别比较、list 属性明确有序性或集合语义；links 以类型＋两端＋限定符为键；输出排序确定、可被金样测试，API 按两 digest 计算／缓存并可供 UI、导出复用。模型不支持的层级变化标 not-comparable，不靠字符串相似合并。
- **价值／风险／边界：** 把 TraceWeave 从“单时点说明书”变“可复核变更证据”，也比对话式不可分享比较更适合离线质量记录 [S05]。风险：ID 重用、属性缺失等同空值、多 profile 混比、链接集合不全、把变更错称“影响”；它只陈述差异，不判断需求正确或验证通过。
- **验收：** 同快照自比空差异；A↔B 交换新增／删除对称；输入顺序不影响输出；标题改、正文改、仅元数据改、关系重定向各有金样；无链接导出时显示不可比／不完整而非零影响；大 fixture 分页／消解在限值内，严格 JSON 拒 NaN。

**R3〔Now · P0〕疑似受影响关系（suspect candidates）与局部影响浏览。**

- **用户问题／形态：** 需求文本改了以后，哪些关联证据／测试／下游需求值得复核？在 R2 差异行上给“需复核的候选关系”，每项展示关系类型、方向、两端对象及版本 digest、触发字段、规则版本、状态“机器候选未确认”；点开仅在证据侧栏／聚焦视图展开受控 1–2 跳，可按关系类型与方向过滤，显示“仅基于已导入链接”。
- **数据／API／实现：** `traceweave.suspect-candidate/v1` 为派生物，永不写回 source link。输入=旧／新快照及显式关系；规则 profile 定义实质字段集、对称／非对称与方向；初版仅保守规则“端点在两版存在且关系显式，若上游实质字段变化→下游关联边候选”，dangling 端点消失、link defect 另型。影响遍历只沿授权关系，迭代/分页；使用现有 `@satisfies`／hierarchy links 作为不同来源，不混层。人工“已解释／需跟进”只能由 R5 另存，不覆盖机器候选；本机匿名 dispositions 不纳入证据结论。
- **价值／风险／边界：** 对应用户痛点 suspect links、影响分析，是差异化“轻量变更审计”的核心。风险是假阳性致告警疲劳、假阴性制造虚假安全感；不得将缺链接、未导出字段或 weak annotation 藏掉；未做语义判断，非自动批准／拒绝链接。
- **验收：** 上游正文变→相关边候选且计数稳定；只改导入时间／展示元数据不触发；对称／非对称方向金样；新增边不误称 suspect；删除端点显示 dangling 而非影响证明；输出可重算、有规则版本；界面明确未确认。

**R4〔Now · P0〕覆盖与缺口处置台：多口径并列、可保存视图、矩阵增量。**

- **用户问题／形态：** 现在知道总数和缺口，仍需按角色快速筛出该看什么。工作台保留现有入口但将口径分离：标注覆盖（现有 `coveragePct`，注明只表示有有效 `@satisfies` 锚点）、测试证据候选／执行状态（仅有 GTest 数据时）、待复核候选（R3）、人工处置进度（R5 后）；可切换“全部／声明缺口／孤立引用／未标注源码／测试失败或缺失映射／关系待复核”。提供按需求行的覆盖矩阵：LLR／上层 ID × 各独立证据列，不用单一红绿总分。筛选器、列、排序保存为个人／团队视图，URL 可复现。
- **数据／API／实现：** 从 canonical traceweave/v1 与可选 hierarchy/tests overlay 派生读取投影，不在前端重算核心统计；保存视图入 Phase1 SQLite（名称、项目、profile、过滤 DSL 版本、列、owner／共享）；导出作用于此过滤结果。`coveragePct` 现有定义不变不改写；新增指标独立命名与公式，分母零显式。大表虚拟化／服务端分页。
- **价值／风险／边界：** 把“统计卡”变日常审阅入口，直接缓解批量审阅、缺口分派。风险是又一个管理层 KPI 数字被当质量结论、报喜隐藏 orphans 或未映射测试；不显示“验证覆盖率／合规率”。无真实用户前不宣称可用性达标。
- **验收：** 各口径独立金样；任何汇总可下钻到每条并回原证据；保存视图同 digest 重开同结果；未知数据与零分开显示；CSV 注入防护、UTF‑8 BOM、分页超限不静默丢行；无测试域不伪装 0% 失败而是未采集。

**R5〔Next · P1〕有身份边界的评审批注、处置与冻结基准。**

- **用户问题／形态：** 评审结论与理由散在邮件、聊天或口头，无法问“谁在哪个证据版本上提出什么、是否已解释、后续谁负责”。在 R2/R3/R4 的条目／字段／关系上开线程、@同事、设待处理／已解释／建议跟进等**非权威**处置与理由，筛选未解决；批注头显示 `basisDigest`，材料换版即标“原审阅基于旧版”；可按冻结视图发起一轮 Review batch、分配负责人和截止日、看完成百分比（完成仅指本工具记录完备，不代表需求获批）。
- **数据／API／实现：** 依赖 Phase1 已验收的登录、项目成员隔离；服务端会话识别 actor，不能只信客户端传 reviewer 字符串。SQLite schema：review_thread/review_comment/review_disposition/review_batch，只追加；更正为 supersede 新事件，保留删除前内容（软隐藏不物理删）；记录 UTC 服务端时间、角色、目标类型／ID、basisDigest、理由、上一事件摘要。关键操作权限分角色，普通作者不得自授 Reviewer 处置。导出 R6 只列明确身份绑定活动；匿名本地模式永不进入正式审阅进度。
- **价值／风险／边界：** 这是最接近竞品治理但坚持只读边界的增量，可留存人工判断脉络；风险是身份共享／伪造、时间戳不可信、事后勾连、日志本身被管理员改、过度标记为正式批准。它不是 e-sign，不做密码／证书签章；权威状态、批准、电子签名仍由 DOORS／Jama／组织正式流程负责。
- **验收：** 已写事件不可 PATCH／DELETE，冲突与新更正均留痕；跨项目 actor 被拒；改快照后原处置仍可查但标旧 basis；未登录只能本地草稿且导出分离；正文永不出现“已获 DOORS 批准”；至少覆盖身份模拟、重复提交、越权、并发写入、审计导出校验。

### 6.2 Next／Later 候选（补全路线，不抢 Top 5 前置）

| 编号／优先 | 用户问题、形态与数据／实现 | 价值、风险边界与验收 |
|---|---|---|
| **R6〔Next·P1〕可复现审阅质量包** | 评审专家不能连内网时，需要带走一份可验证、有范围的证据而非散截图。向导选项目／快照或 A、B 对／R4 保存视图，生成可归档包：`manifest.json`（schema、工具／profile 版本、输入 digest、生成时间或固定时间、范围、口径、限制、条目数）、`SHA256SUMS`、canonical 数据、自包含 HTML、CSV、差异／审阅事件选配；敏感源码默认排除或脱敏。复用现有 CSV／HTML 生成思路，新包在服务层编排，不动冻结 rc2 归档。 | 价值：可交 QA／客户作独立复核，体现离线优势。风险：被误称认证包、ZIP slip／公式注入／绝对路径泄密。验收：双跑固定输入同字节；任意改一文件校验失败；包内无绝对路径／凭据；每项计数可由 manifest 复算；包首页和 HTML 水印标“只读分析证据，非适航符合性报告／未签批”。 |
| **R7〔Next·P1〕可配置 Trace Profile 与导入体检** | 真实项目 ID／属性列、关系类型等不可能只有 ADM 九列。先 JSON profile 配置：ID 正则与命名空间、列别名、必需字段、link type 方向／对称、实质变更字段、状态语义、覆盖分母；模块化版本＋hash。导入 dry-run 报每条未映射列、缺必填、重复 ID、被丢弃候选；原始列保留。不要自动按编号／标题猜类型或补关系。 | 价值：从单 demo 走向多项目通用适配。风险：错映射静默放宽覆盖率、profile 迁移破坏旧证据。验收：profile 变更生成新版本不覆写旧结果；缺列降级／拒绝有明确诊断；每类错误 fixture；导入原子不部分成功；未识别语义不进正式结果。 |
| **R8〔Next·P1〕GTest 验证候选闭环视图** | 引擎已能读 GTest XML／manifest／注册清单，但用户仍需逐处看候选验证声明、实际执行结果、运行与 commit 绑定。把 GTest 作为 R4 独立可筛列：需求→测试模板→运行记录→结果 passed／failed／skipped／disabled／notrun，保留 `candidate-unapproved`、重复运行 warning、不可对账状态；不以测试通过直接推断满足需求。接真实 CI 待后续。 | 价值：需求—测试—执行证据三向可读，比纯覆盖率更进一步。风险：把“执行过”当“验证过”、二进制／commit 过期、启发式映射误称证明。验收：复用 engine tests 投影金样；原始 XML／commit digest 可追；映射候选／人员认可分离；不实际执行外部测试；过期或未映射清晰告警。 |
| **R9〔Next·P1，R5 后〕批量审阅活动与分派** | 项目经理需要“对这批 12 个缺口／28 条 suspect 分给 A、B，周五前完成”，而不是逐条点。基于冻结 view／diff 生成 Review batch，按组分配、主题、截止日、进度漏斗和未解决项导出；经理看的是活动完成度与阻塞原因。复用 R5 事件 schema、R6 包；通知可先离线导出清单，不先做邮件 SaaS。 | 价值：覆盖竞品评审批量运营核心，让研发经理愿持续用。风险：批量“已读”冒充实质评审、进度游戏、越权分配。验收：只能在有权限项目分配；改 view 不影响已启动 batch 的基准（另建）；进度=明确动作汇总不含匿名；撤销／改派留事件。 |
| **R10〔Later·P2〕只读配置谱系与变体标签** | 多个产品变体、按里程碑冻结的许多快照需要导航，但还不需要写回或合并。快照 parent 关系树／图（只读），项目／变体标签、profile；允许按标签筛、对比同 source 派生的两个变体基线；并发冲突不处理因无写入。 | 价值：留给配置管理需求的演进接口，不冒充 GCM。风险：谱系显示暗示继承内容自动生效、命名混乱。验收：parent 环拒绝；跨 profile 不可比警告；删除策略不破坏审计链；对比仍只读。
| **R11〔Later·P2 条件触发〕CI 建议式质量门与机器门禁报告** | 用户想把证据变化挡在合并前，但不能在水深时阻断全工程。先提供离线 CI 命令：输入两 manifest／diff、按 profile 阈值，输出确定 JSON／Markdown 摘要与退出码（warn／出错区分）；默认提示不 gate，只有用户显式配置可阻断，按规则版本审计。 | 价值：接入现有 Git／CI 日常。风险：阈值制造虚假合规、flake 阻断、CI 日志泄露。验收：同输入确定；只评估显式范围不宣称全仓；退出码测试；缺失数据 fail-closed 为“不确定”而非通过；默认不阻塞。 |
| **R12〔Later·P2 部署条件触发〕多用户企业化：SSO／细粒度 RBAC／留存** | 从单团队离线试用走向企业内网多项目时，身份、权限、备份、审计留存是前提，不是锦上添花。基于 Phase1 的用户／项目鉴权演进 OIDC 或 SAML SSO（以实际买方 IdP 为准）、项目／角色／动作最小权限、审计管理员与普通管理员分权、密钥与数据库静态数据保护、留存／合法删除策略。SSO 产品证据见 Visure 自述 [S29]。 | 价值：可采购、可运维。风险：过度承诺“企业级”; 自签 token 假认证、单机 SQLite 备份损坏。验收：越权矩阵、会话失效、服务账号不可做人类签批、恢复演练、日志导出可验；只在真实部署需求与安全评审后做，不因竞品都有就盲加。 |
| **R13〔Later·P2，有客户驱动才立项〕标准交换／上游连接器** | 真实客户要求将证据或需求从别的工具批量往返时才做。先做 ReqIF **导入研究原型与丢失矩阵**（ID、类型、rich text、关系、附件、扩展属性），OSLC／DOORS Next 只读适配另行取得测试实例与许可后评估；Excel 映射与导出扩展从 R7 实际样本迭代。 | 价值：降低导入成本，避免每个项目写死。风险：协议巨大、一轮全兼容不可能、数据写回越界、NOASSERTION 等许可需法务。验收：公开样例往返差异有量化；不支持项显式；永不默认写回；DOORS Next 无实测不宣称支持；不因竞品有 OSLC 但无客户需求就投入重研发。 |

**暂不建议（不是永久否定）：** 通用富文本协同编辑、与权威库双向同步、复杂状态流 BPM、手机 App、云端 LLM 自动判定、通用插件市场。每一项都需独立产品论证；当前 Top 5 的证据可信度与真实数据闭环价值更高。

## 7. 差异化定位：能守住的优势与必须承认的不足

### 7.1 相对优势是组合，不是“竞品做不到”

| 维度 | 可验证的 TraceWeave 资产／方向 | 对标事实与诚恳边界 | 可对用户/客户怎么说 |
|---|---|---|---|
| 只读证据层，不夺权威 | R4 只读 canonical 模型；DOORS 始终需求权威；交接候选默认零、不自动写回；只读 DXL 路线 | DOORS Next 自己也在 ELM 内改需求、评审、签批、测试、变更；Jama／Polarion／Perforce／Visure 都是编辑型治理平台。它们并非不能只读集成，只是产品中心是受控写入。 | “我们补充需求权威之外的独立代码证据审阅，不替换您的受控需求库，也不要求迁移。” |
| 声明→位置→原因的证据链 | 有效 `@satisfies` 锚点、覆盖缺口、孤立引用，后续 Doxygen／GTest 候选；表意来自源码标注，不是标题相似 | Polarion 宣传可从代码行追到需求、DOORS Next／ELM 通过 OSLC／集成与测试／变更链接 [S02][S25]；竞品也能做端到端，不能宣称“只有我们连代码”。我们的细度是把有风险启发式的 C/C++ 注释声明逐位置呈现并保留局限。 | “我们不是通用端到端平台；我们专做一条需求到具体代码声明的可复核证据链，并把不能证明的留白显示出来。” |
| 离线、轻、确定性 | Python 标准库引擎、无网络、冻结 JSON、HTML 自包含、CSV／HTML 导出、版本化 manifest 建议；软件运行不需数据库 | Jama 官方自托管发布支持 air-gapped [S21]，Visure 称可 on-prem 含本地 LLM [S29]；DOORS Next 可本地 [S01]，强离线/内网不是法律意义的唯一。且这些是部署选项不是已实测我们的企业运维。 | “相比重平台默认多组件，我们的离线定位是低依赖、证据快照能单独打开复核；不能把内网需求等同于竞品完全做不到。” |
| 轻量低总成本潜力 | 单机浏览器、静态 dist、小模型即可展示；重端到端留待真实项目验证 | 竞品第三方评论提示培训、配置、升级、管理员负担 [T1][T2]；但评论非独立基准，它们也有成熟实施与支持，我们尚无企业部署记录；不要报无来源的 TCO 数字。 | “先用低成本试用验证一条真实变更链，再决定是否扩大；未证明的 ROI 不写成既成事实。” |
| Git／开放契约友好 | JSON Schema、冻结字节 hash、确定性导出、diff 可入 Git；未来 manifest／profile 版本化 | StrictDoc／Doorstop／sphinx-needs 本来就是文本开源；商业竞品有 CSV／Excel／ReqIF／REST／OSLC [S04][S11][S12][S25][S26][S28][S29]。Git 不是我们独占。 | “我们让语义审阅证据能像代码一样版本化；不把普通文本 diff 冒充需求语义 diff。” |
| 适航/安全关键语境的诚实措辞 | 合成 demo 标识、候选未批准、未鉴定、不输出符合性结论；容易做独立复核 | 各竞品有成熟合规模板和审计营销（Jama Airborne、Visure、Codebeamer、Polarion）且可能拥有我们未获取的认证、客户与实施经验；我们没有任何 TQL／认证。 | “我们提供可检查的证据组织方式与边界，不售‘自动适航合规’，不把工具测试或覆盖率当认证。” |

### 7.2 不足、证据缺口与竞争风险

- **产品成熟度差距是真实的。** rc2 旗舰是合成 ADM 的静态只读展示，没有真实项目端到端、生产多用户后端、身份 RBAC、持久审阅、正式基线 diff；Phase1 是并行开发中非本报告已验证成果。DOORS Next 等具备多年企业部署与完整作者—评审—批准—报告生命周期 [S01][S18][S25]；StrictDoc／Doorstop 虽轻，却在作者工具、Git、导出上已可用，我们必须尽快展示真实数据闭环，否则容易被定位为“演示型插件”。
- **不要用贬义“重”掩盖功能差距。** 竞品覆盖变体重用、电子签名、OSLC 多域、测试管理、指标趋势、管理员权限；我们的 Top 5 只补证据变更审阅，距替代它们很远。正确策略是**共存与补位**：客户已有 DOORS Classic 或 Next／Jama／Polarion 时，我们消费经批准的只读快照／导出，与其权威流程并用；对尚无预算上重平台的小团队，可用开源文本需求工具＋TraceWeave 研究原型逐步验证，但不能把后者包装成已认证的商业替代。
- **“只读”既是优势也有天花板。** 我们无权批准、修复链接、发布需求；处置只留在 TraceWeave 分析记录。用户若要一站式编辑、测试执行、正式签批，仍须权威系统。需把局限变明确工作流：TraceWeave 审阅→导出有责任记录的包→有权限人员在 DOORS／正式流程决定→新批准基线重新导出→TraceWeave 自动 diff 看是否已处理（未来只读闭环，不是自动写入）。
- **证据可信本身需要工程化。** 今天的 6k 合成压测、红队封闭是候选技术证据，不是真实客户 SLA；加入真实数据后必须守严格 JSON、确定性、无路径泄漏、权限与保留、独立评审；否则“可信”差异化反成风险。长期竞争力取决于真实用户是否认为 Top 5 节省了审阅时间并减少漏看，不是功能清单比竞品多。
- **一句话定位。** *TraceWeave（溯织）是气隙内网里、权威需求库之外的离线声明式证据编译与只读变更审阅层：让每个“已覆盖”都有具体声明位置，让每次变更只展开到有依据的局部，让未证明的保持可见，让人来决定而不是让图替人签字。* 这一定位在本次公开资料中未发现被任一家作为完整产品中心主打的相同组合；只能说“未发现／待验证”，不是排他结论。

## 8. 参考来源

访问日期均为 **2026-12-22**。以下 S 为官方一手文档或官方产品／帮助页（S23、S24 为厂商博客／方案页，S21 为厂商支持发布文）；T 为独立第三方评论聚合，只作意见。部分 IBM 页面标题注明最后更新日，其余以访问日为准。产品功能宣传不是独立测试结论。

### 8.1 IBM Engineering Requirements Management DOORS Next（官方）

- **[S01]** IBM Docs — *Comparison of DOORS and DOORS Next*，DOORS Next 7.2.0，页面更新 2026-09-24。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.2.0?topic=overview-comparison-doors-doors-next
- **[S02]** IBM Docs — *Overview of DOORS Next*，7.1.0，页面更新 2026-09-24。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.1.0?topic=overview-doors-next
- **[S03]** IBM Docs — *Reviews*，7.1.0，页面更新 2026-09-24。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.1.0?topic=artifacts-reviews
- **[S04]** IBM Docs — *Importing and exporting files*，7.0.3，页面更新 2026-11-05。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.0.3?topic=requirements-importing-exporting-files
- **[S05]** IBM Docs — *Comparing configurations*，7.2.0，页面更新 2026-04-06。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.2.0?topic=configurations-comparing
- **[S06]** IBM Docs — *Managing artifacts by using configurations*，7.0.3，页面更新 2025-11-12。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.0.3?topic=requirements-managing-artifacts-by-using-configurations
- **[S07]** IBM Docs — *Filters and views for artifacts in requirements projects*，7.2.0，页面更新 2026-09-24。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.2.0?topic=requirements-filters-views-artifacts-in-projects
- **[S08]** IBM Docs — *Signing a baseline electronically*，7.1.0，页面更新 2026-09-24。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.1.0?topic=artifacts-signing-baseline-electronically
- **[S09]** IBM Docs — *Modules*，7.1.0，页面更新 2026-09-24。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.1.0?topic=modules-
- **[S10]** IBM Docs — *Permissions for IBM Engineering Requirements Management DOORS Next projects*，7.0.3，页面更新 2026-11-05。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.0.3?topic=components-permissions
- **[S11]** IBM Docs — *Reportable REST API and ETL*，7.2.0，页面更新 2026-09-24。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.2.0?topic=reporting-reportable-rest-api-etl
- **[S12]** IBM Docs — *Extending DOORS Next by using OSLC services*，7.0.2，页面更新 2023-12-04。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.0.2?topic=function-extending-by-using-oslc-services
- **[S13]** IBM Docs — *Reporting*，7.2.0，页面更新 2026-09-24。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.2.0?topic=reporting
- **[S14]** IBM Docs — *Configuration management*，7.2.0，页面更新 2026-09-24。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.2.0?topic=overview-configuration-management
- **[S15]** IBM Docs — *Link validity*，7.0.2，页面更新 2023-08-31；其中 Suspect／Valid／Invalid、summary 与配置共享。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.0.2?topic=SSUVLZ_7.0.2/com.ibm.jazz.vvc.doc/topics/c_linkval.htm
- **[S16]** IBM Docs — *Creating compare configuration report*，7.2.0，页面更新 2026-04-06；JVM 堆与崩溃警告在此页。
  https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next/7.2.0?topic=reporting-creating-compare-configuration-report
- **[S17]** IBM Docs（中文，机器翻译声明）— *许可证发放、预订和超额*，Engineering Lifecycle Management 7.0.3，更新 2026-01-09；SaaS 版本机制，无数值报价。
  https://www.ibm.com/docs/zh/engineering-lifecycle-management-suite/lifecycle-management/7.0.3?topic=offerings-licensing-subscription-overages

### 8.2 Jama Connect（官方帮助、价格页、官方发布内容）

- **[S18]** Jama Connect Help — *Getting to know Jama Connect features*（官方帮助；含 reviews、electronic signatures、baselines、reuse、categories、导出、Advisor／Interchange 说明）。
  https://help.jamasoftware.com/ah/en/getting-to-know-jama-connect-features.html
- **[S19]** Jama Connect Help — *Live Trace Explorer*（覆盖、suspect 质量、Trace Score、权限、启用条件）。
  https://help.jamasoftware.com/ah/en/manage-content/coverage-and-traceability/live-trace-explorer.html
- **[S20]** Jama Connect Help — *Understanding the diagram*（Trace Score、specification／test tiles、suspect links 示例）。
  https://help.jamasoftware.com/ah/en/manage-content/coverage-and-traceability/live-trace-explorer/understanding-the-diagram.html
- **[S21]** Jama Support — *Version 9.35.3 — Self-hosted Kubernetes-Native & KOTS*，发布日期 2026-08-21（官方发布说明；自托管含 air-gapped）。
  https://support.jamasoftware.com/hc/en-us/articles/47710850788877-Version-9-35-3-Self-hosted-Kubernetes-Native-KOTS
- **[S22]** Jama Software — *Jama Connect Pricing. One Platform. One Simple Licensing Model.*（官方价格页；列角色能力，无单价数字）。
  https://www.jamasoftware.com/platform/pricing/
- **[S23]** Jama Software 官方博客 — *Jama Software Delivers Major Enhancements to the Jama Connect for Airborne Systems Solution*（厂商新闻／营销稿，非独立审计；标准对齐、数据集、Data Exchange 附加）。
  https://www.jamasoftware.com/blog/jama-software-delivers-major-enhancements-to-the-jama-connect-for-airborne-systems-solution/
- **[S24]** Jama Software 中文官网 — *Jama Connect for Airborne Systems 解决方案概览*（厂商营销；列出标准框架模板范围）。
  https://cn.jamasoftware.com/aerospace-defense-solution-overview

### 8.3 其他商业平台（官方产品页／帮助说明）

- **[S25]** Siemens — *Polarion ALM：应用程序生命周期管理 ALM*（官方中文产品页；对齐标准的声明属厂商营销，非认证）。
  https://www.siemens.com/zh-cn/products/polarion/application-lifecycle-management-alm/
- **[S26]** Perforce — *Perforce ALM*（官方产品页；formerly Helix ALM，功能宣传与客户问卷数字均为厂商自述）。
  https://www.perforce.com/a/alm/application-lifecycle-management
- **[S27]** Perforce Help — *Setting baseline compliance project options*，Helix ALM 2024.2.0（官方管理帮助；审计记录范围与电子签名行为）。
  https://help.perforce.com/helix-alm/helixalm/2024.2.0/client/Content/User/Admin/SettingBaselineComplianceProjectOptions.htm
- **[S28]** PTC — *Codebeamer: ALM Software for Complex Product and Software Engineering*（官方产品页及 FAQ；模板、部署、AI add-on、许可联系方式等为厂商自述）。
  https://www.ptc.com/en/products/codebeamer
- **[S29]** Visure Solutions — *Application Lifecycle Management Software for Complex Products*（官方 ALM 产品页；标准、Vivia AI、部署、集成、客户证言均属厂商内容）。
  https://visuresolutions.com/alm/

### 8.4 开源工具（官方文档与官方仓库）

- **[S30]** StrictDoc Documentation — *User Guide*（stable；介绍、导出、覆盖、源码追溯、Web 安全警告）。
  https://strictdoc.readthedocs.io/en/stable/stable/docs/strictdoc_01_user_guide.html
- **[S31]** StrictDoc 官方 GitHub 仓库 README（Apache License 2.0；Python ≥3.10；CLI 安装）。
  https://github.com/strictdoc-project/strictdoc
- **[S32]** Doorstop Documentation — *Overview*，v1.1（YAML、树、校验、发布；页顶维护状态声明）。
  https://doorstop.readthedocs.io/en/v1.1/
- **[S33]** Doorstop 官方 GitHub 仓库当前 README（LGPLv3、Python 3.10+、使用示例；称 under active development，与 S32 口径需核对）。
  https://github.com/doorstop-dev/doorstop
- **[S34]** Sphinx-Needs Documentation — *Introduction*，stable（扩展定位、typed objects、集成、PlantUML、相关扩展）。
  https://sphinx-needs.readthedocs.io/en/stable/
- **[S35]** Sphinx-Needs Documentation — *Sphinx-Needs across the V-model*，stable（定义／实现／验证／迭代／证明；schema、backlinks、needs.json、无自身影响分析）。
  https://sphinx-needs.readthedocs.io/en/stable/v_model.html
- **[S36]** sphinx-needs 官方 GitHub 仓库（monorepo、扩展包与文档；本报告仅引用全文页面，MIT 许可来自官方清单搜索索引，未做法务复核）。
  https://github.com/useblocks/sphinx-needs

### 8.5 独立第三方评论（只作意见，不作功能／价格事实）

- **[T1]** PeerSpot — *IBM DOORS Next Other Advice*（用户评论聚合；页面称 Buyer’s Guide October 2026； anecdotal，样本自选）。
  https://www.peerspot.com/products/ibm-doors-next-other-advice
- **[T2]** PeerSpot — *Polarion ALM Reviews*（用户评论聚合，updated Apr 26 2026；含厂商伙伴披露；观点不具代表性）。
  https://www.peerspot.com/products/polarion-alm-reviews

### 8.6 未能全文读取或仅搜索摘要（不充作已核全文）

- PTC Codebeamer User Guide，*Baseline Comparison in Document View*（官方索引标题／摘要可见；`web_fetch` HTTP 200 但只返回浏览器不受支持空壳，未读到正文）— https://support.ptc.com/help/codebeamer/r3.3/en/codebeamer/cbx_user_guide/cbx_baseline/cbx_ug_baseline_comparison_doc_view.html 。另有 *Tracker Item Reference Settings*（索引摘要提 baselines／versions／propagate suspects；直取为空壳）— https://support.ptc.com/help/codebeamer/r3.1/de/codebeamer/cbx_user_guide/cbx_trackers/cbx_ug_tracker_item_ref_settings.html 。
- Jama，*SOLUTION OVERVIEW: Jama Connect for Airborne Systems*（官方 PDF；搜索索引列 ARP4754A／ARP4761A／DO-178C／DO-254／DO-326／SEBoK；直取 HTTP 404；本文相关结论改用可读的 S23、S24）。尝试 URL — https://www.jamasoftware.com/media/2023/12/jama-connect-for-airborne-systems.pdf 。
- Jama Support 的电子签名细则附件两次直取失败；本文只引用可读的 S18、S22 与 S23，不声称读到附件全文。
- IBM 官方产品营销 URL `https://www.ibm.com/products/engineering-requirements-management-doors-next` 抓取只返回无关商店壳，未作为来源；价格／版本商业条款以 S14、S17 可读的官方文档为限。
- 搜索还出现 G2 评论、第三方价格博客（估计值、年度合同数字各异）与厂商营销转述；因未读取完整原文、口径不明或含商业推广，不纳入事实依据，不报竞品具体售价。
