# 01 · DOORS Classic 8.3 / 9.2 离线集成方案：DXL 只读快照桥

| 项目 | 内容 |
|---|---|
| 品牌工作名 | SSY TraceWeave（溯织） |
| 适用对象 | IBM Rational DOORS Classic **8.3 / 9.2**（用户口述可能写作“DOS”）；DO-178C **Level C**（用户口述“CC 级”）航电软件项目的 LLR↔源码追溯 |
| 文档状态 | 技术方案 + 未实测参考模板。调研日期 **2026-12-17**（Asia/Shanghai）；所有网页在该日访问 |
| 配套代码 | [`doors/export_llr_csv.dxl`](../../doors/export_llr_csv.dxl)、[`doors/README.md`](../../doors/README.md)、[`doors/validate_doors_csv.py`](../../doors/validate_doors_csv.py)、[合成样例](../../doors/fixtures/sample.doors.csv) |
| 结论摘要 | **推荐做“DOORS 客户端内只读 DXL → 冻结 CSV/清单 → 经批准的单向传递 → TraceWeave 离线入库”的定期快照桥。不实时连库，不直读数据库，不抓包，不依赖 8.3/9.2 的原生 ReqIF。** |

> **先看三点**
> 1. 这是 **DOORS Classic** 的客户端/服务器产品，不是浏览器形态的 DOORS Next。二者文档不能互借，尤其不能拿 DOORS Next 的 CSV/ReqIF 功能当作经典版能力。
> 2. 本次没有可用的真实 DOORS 环境：DXL 模板**未经 8.3/9.2 编译或运行验证**；本地通过的是合成 CSV 的格式、转义、校验与静态检查。它可作为快速试点资产，不能作为“已验证可生产”的证据。
> 3. 真实系统上的第一优先级不是写更多功能，而是做第 11 节验收：确认目标补丁版本的 DXL API、只读锁行为、UTF-8 BOM、基线读取和字段语义。验收前对外一律称“参考模板/原型”。

## 1. 要解决的问题与边界

LLR 是权威需求源，保存在内网 DOORS Classic 中；源代码用 Doxygen 风格注释里的自定义标签 `@satisfies SSY-LLR-001` 指向 LLR。TraceWeave 要回答两个方向的同一组问题：

- **需求 → 代码**：这条 LLR 被哪些源文件、符号、提交实现或测试覆盖？是否存在未实现、只被注释提到但无有效代码位置的需求？
- **代码 → 需求**：这个函数/变更声明满足哪些 LLR？引用了不存在的编号、重复 ID、空标签、未批准状态或已失效基线的需求时如何显式告警？

本方案只负责 **DOORS 侧的可信输入**：把内部需求变成 TraceWeave 可离线摄入、可校验、不可篡改改写的 LLR 快照。源码解析、代码↔LLR 关系图、UI、审批流不在本文范围，但文末给出接口契约与联调样例。

**非目标**：不修改客户 DOORS 数据库/架构/服务器安装；不在 DOORS 中创建需求、基线或状态；不直读 Oracle/SQL Server 表；不从网络抓包还原数据；不声称 TraceWeave 本身已满足 DO-178C 或已完成工具鉴定。

## 2. 已调研事实、推断与未验证项

标识含义：**[官]** 官方 IBM 文档原文或直接技术事实；**[社]** 社区/二手但可复核的工程证据；**[推]** 由事实推导的设计判断；**[未]** 本次未验证，必须在目标系统确认。

### 2.1 Classic 的架构决定了桥接应放在哪里

**[官] 9.2 是分离的客户端/数据库服务器产品。** IBM 的 *Rational DOORS 9.2.0.1 readme* 分别列出 “To run the Rational DOORS 9.2 Database Server” 与 “To run the Rational DOORS 9.2 Client” 的系统要求；明确给出客户端 Windows 系统（含 Terminal Server/Citrix 场景），数据库服务器则是另一独立安装组件。当前 IBM 9.7.2 文档仍写明 DOORS 客户端仅运行于 Windows，数据库服务器可独立部署于 Windows/Linux。[R1][R2][R3]

**[官] DXL 是 DOORS 自身用于控制与扩展功能的脚本语言。** 官方说明它可自动化重复/复杂任务、通过触发器响应事件、添加菜单项；其语法接近 C/C++。DXL 运行在 **DOORS 客户端运行时**，通过 DOORS 授权对象/属性 API 访问已打开模块，不是数据库存储过程或服务端插件。[R4][R5]

**[推] 因此自动化必须有“一个真正运行着的 Windows DOORS 客户端”。** 即使 TraceWeave 后端是 Linux 容器、浏览器或内网 Web 服务，也不能凭空执行 DXL；需要一台受控的 Windows 导出站/自动化主机，安装并获得许可的 DOORS 客户端，由它读取已授权数据。只读 DXL 也会消耗客户端许可，并受账户读权限、DXL 策略、模块打开方式与数据库服务器能力约束。

**[官/社] Web Access/互操作服务的边界。** 当前文档把 interoperation server 描述为从命令行运行的 DOORS 客户端实例；DXL 手册还注明 DWA 不支持触发器（此说明适用于此前版本）。[R4][R6] 本方案不需要 DWA、DXL 加密、OSLC、HTTP 回写或服务器插件；它们既增加部署面，也不能消除“仍要运行客户端”的事实。**[未]** 8.3 是否具备某些新式 Web/OSLC 接口不作假设，也不使用。

**不要直读数据库或抓包。** 经典 DOORS 的持久层是厂商内部组织的数据；绕过客户端意味着绕过对象版本、访问控制和历史语义，表结构/锁协议也未作为公开集成契约。离线只读 DXL 使用正式 API，保留权限边界，故障可定位到模块/属性，不需要 DBA 开放数据库口令。这是架构选择，不是因为“技术上绝对读不到”。

### 2.2 可自动化的接触点

| 接触点 | 官方依据/能力 | 适用性判断 |
|---|---|---|
| DXL Interaction/手动运行 | 加载 `.dxl` 运行，适合小脚本调试与现场试点 [R4] | **试点/应急**：需人工在客户端操作，不作为批量证据链 |
| 菜单/Add-in DXL | 当前文档有 `-addins` 文件夹和菜单扩展机制；DXL 可添加菜单命令 [R3][R4] | **可选人工按需导出**：操作员可见，仍占交互客户端；本次模板未提供菜单包装 |
| 批处理 `-batch`/`-b` | 当前手册：无 GUI、不显示登录窗口和 Database Explorer，执行指定 DXL 后退出；通常配合 `-project`、`-user`、`-password` 等 [R3] | **推荐的生产自动化入口**：独立进程，适合包装器定时触发、隔离和超时 |
| 触发器（pre/post event triggers） | 由模块事件同步调用，可前置/后置，存在优先级；DWA 不支持 [R4] | **不用于权威导出**：在用户编辑会话内执行，可能影响/阻塞交互操作；依赖有人触发，难以保证捕获基线或全局一致视图，不适合气密单向落盘。仅可考虑“提示需要导出”的辅助标记，原型不装 |
| DXL 属性/布局列计算 | 打开/显示列时按需计算展示值 [R4] | **不用于抽取**：显示上下文触发、按需缓存，不是完整事务导出；也不应为了导出向客户模块加 DXL 属性 |
| 外部 COM/Automation、OSLC/DWA 服务 | 产品有自动化/服务扩展能力，但版本与许可依赖强 | **本期不用**：复杂度与暴露面高，8.3/9.2 可用性未验证；批处理 DXL 已够 MVP |

**[社]** 社区帖子展示了 8.3 使用 `-batch`、`-project`、`-user`、`-password`、`-logfile` 启动 `doors.exe` 的用法。[R10] 该证据只用于提示“旧版设计上存在批处理”，不能替代 IBM 8.3 手册或现场实测。

**[官] 旧版不能假设有内建 DXL 安全限制。** IBM 当前 *Setting up DXL security* 明确要求 DOORS **9.3 或更高**数据库服务器，并通过登录策略排除旧客户端；它允许限制谁可运行/编辑 DXL 及可运行脚本类型。[R12] 因此 8.3/9.2 的脚本治理主要依赖专用账户、Windows 目录与文件 ACL、受控导出站和模板审核，不能把“服务器有 DXL 安全开关”写成旧版既有前提。

### 2.3 原生交换/导出能力及版本陷阱

| 方式 | 确认的事实 | 结论 |
|---|---|---|
| **RIF（Requirements Interchange Format）** | IBM 当前文档：[R7] RIF 1.2 在 **DOORS 9.2.0.1** 引入；[R1] 9.2.0.1 readme 将 RIF 列为 9.2 功能，同时说明当时 RIF 仍需补丁扩展（如分散模块选择、基线、委托修改、布局 DXL、图片等），并在 “Defects fixed by 9.2.0.1” 列出 9.2.0.0 的 RIF 缺陷。 | **有 XML 交换标准不等于有稳定快照 API**。9.2.0.0 早期实现缺口多；即便后续补丁修复缺陷，RIF 为供应商间编辑交换设计，XML 结构/映射配置复杂，不适合作为第一版只读追溯契约。若现场启用，必须按确切补丁与 RIF 定义文件单独验收 |
| **ReqIF** | [R7] ReqIF 1.0 在 **DOORS 9.4** 引入，1.1 在 9.5.2 引入；9.4 及之后支持 ReqIF 1.0/1.1/1.2。9.2 文档中的是 RIF，不是 OMG ReqIF 1.x。 | **8.3/9.2 都不能假设有原生 ReqIF**。不能在方案中写“用 9.2 的 ReqIF 导出”，也不能把后续 9.4+ 导出 XML 当作现成能力。若升级到 9.4+，ReqIF 可作为未来独立评估项，仍需映射/基线/幂等设计 |
| **DOORS Classic GUI 原生 CSV/Excel（Spreadsheet）导出** | [社] 社区报告 GUI `Export → Spreadsheet`（其内部涉及加密的 `commas.dxl`）可按代码页 65001 产生带 UTF-8 BOM 的 CSV；该帖主要抱怨自写 DXL 不易复刻 BOM。[R9] 本次没有找到面向 8.3/9.2 的官方稳定“字段/转义/元数据”规范原文。 | **[推] 可用于人工交付，不建议作为机器证据契约**：列集合、模板/视图配置、格式选项与本地化相关，不能仅靠表头证明来源版本和完整性。具体限制属于 **[未]**，必须在现场对照原生导出实测。我们交付的 `.doors.csv` 是自定义 DXL 输出，不是 IBM 原生 CSV，也不宣称与 GUI 导出一致 |
| **DOORS Next 的 CSV/ReqIF/Web 功能** | DOORS Next 是另一条产品线，官方单独文档；其 Web 工程、视图和 CSV 导出规则不是 Classic 8.3/9.2 的文档。[R11] | **全部排除**。不把 DOORS Next 的 Web API、浏览器导出、CSV 导入限制、ReqIF 1.2 特性写成经典版已有能力 |

**为什么自建薄 DXL 导出仍优于原生交换：** 字段与转义由我们明确固定，输出是纯文本可审计、无需额外安装插件；不会修改 DOORS；版本绑定到显式基线；失败可表现为“没有最终文件”。**[推]** XML/ReqIF 的优势是标准化与富结构，但当期最缺的是端到端确定性、可验收和快速闭环，而不是供应商间交换。

## 3. 推荐架构：三隔离区、一条单向证据链

```text
┌──────────────── 受控 DOORS 域（核心不动） ────────────────┐
│  DOORS Database Server + 后端存储                         │
│          ▲                                                │
│          │ 正常授权客户端会话（只读打开）                 │
│  Windows 导出站：专用低权限账户 + 独立 doors.exe 批处理   │
│    └─ DXL：read(...) / 显式 load(baseline)                │
│         → 内存纯文本 → .partial(BOM+UTF-8 CSV) → close     │
│         → rename → 最终 .doors.csv                         │
│  受控包装器：认证注入/超时/只杀自有 PID/日志/校验/清单/哈希 │
└───────────────────────────┬───────────────────────────────┘
                            │ 仅批准的单向交换/文件摆渡
                            │ 原始载荷 + 清单；哈希经独立通道核对
                            ▼
┌──────────────── TraceWeave 离线证据域 ────────────────────┐
│ 不可变对象存储/快照登记 → 严格 CSV 校验 → LLR 索引         │
│ 源码 @satisfies 解析（关联 commit/OID）→ 匹配/差异引擎     │
│ UI、追溯矩阵、异常报告、审计导出；旧快照只增不改           │
└───────────────────────────────────────────────────────────┘
```

### 3.1 推荐部署形态

1. **导出站最小化**：专用 Windows 主机/VM 或受控自动化桌面，不与工程师日常使用同一交互桌面。只安装经批准的 DOORS 客户端、许可与包装器依赖；禁止普通用户改导出脚本与输出目录 ACL。
2. **账户最小权限**：专用导出账户只对目标模块/基线有读取权，允许运行已批准 DXL；不能编辑、创建基线、删除、解密/修改脚本。个人账户退出自动化链路，避免人员调岗导致停摆，也便于日志归因。
3. **文件单向投递**：导出站写到仅该服务可写、TraceWeave 摄入器可读的隔离投递区；跨域时按单位批准的网闸/单向交换/一次性介质流程，禁止为了“方便”开放双向 SMB、数据库端口或远程桌面到 DOORS 网络。清单与哈希通过独立已知值渠道核对（如导出站日志、离线审批记录）。
4. **可重建而非实时**：导出是按计划/里程碑触发的拉取快照。UI 必须显示“来源 DOORS、模块、基线版本、捕获时间、清单”的状态，不能给用户“实时已同步”的暗示。
5. **证据与工作快照分层**：研发/原型可用当前工作版；进入评审、里程碑或正式追溯报告必须使用已批准基线快照。`CURRENT` 输出加显眼水印/标签，不进入受批准基线集合。

### 3.2 与 TraceWeave 后续闭环的接口

TraceWeave 摄入快照后建立 `req_id → (snapshot, module, baseline, absno)` 映射。源码索引按提交（Git commit/tree 或等价物）提取注释标签，归一化为 LLR 候选项；匹配结果区分：匹配到已批准 LLR、匹配到非批准/草稿 LLR、引用了快照中不存在 ID、重复 LLR ID、重复代码标签、已废止历史版本等。**源码侧不是本导出的范围，约定仅为接口清晰。**合规模板应把“无匹配”当可解释状态而不是自动忽略。

## 4. DXL 触发方式选型与“不卡住客户端”的工程措施

### 4.1 选型

**推荐：计划批处理生成本地快照。** 由 Windows 站点的受控包装器/计划任务在约定窗口启动专用客户端 `-batch export_llr_csv.dxl`。白天可手动按需，但正式证据以计划基线导出为准。故推荐采用“批处理 + 外部包装器”，不依赖触发器和常驻服务器插件。

**试点：手动 DXL。** 先在测试库由授权人员加载模板验证；优点是最快看到真实错误，不涉及服务账号。缺点是人为遗漏、没有统一清单。

**可选交互菜单。** 如果需求人员希望“现在导一份”，可把一个审核过的包装脚本放进合法 add-in 菜单，仅调用同一逻辑。不能把它当自动一致性保证，且菜单/批处理能力需按确切旧版验证。

**明确拒绝触发器主链路。** 保存事件发生在用户编辑会话中，回调延迟会直接变成用户等待；前置触发器还可能否决写操作，异常或弹窗会卡住编辑者。触发器只在客户端运行、DWA 不支持、事件与基线边界并不等同。若业务需要“变更后尽快提醒”，可让触发器仅写轻量标记，由外部包装器另行处理；本原型不写任何触发器。

### 4.2 不干扰、不阻塞

- **只读 API**：模板用 `read(path, false)` 不显示模块窗口；基线用 `load(ModuleVersion, false)` 只读加载。没有 `edit/share`、没有给属性赋值、没有 `save`、没有基线创建。只读不能被理解成“对数据库零资源影响”，但不会主动占用排他编辑权。
- **隔离进程 + 外层硬超时**：DOORS 的 DXL 循环限制(`pragma runLim`)在交互环境可提示用户 Continue/Halt；模板设 `pragma runLim, 0` 并把最坏耗时交给包装器 OS 级超时，避免依赖可能等人的交互提示。超时只杀包装器自己启动的 `doors.exe` 进程树。**绝不使用按进程名批量强杀**，否则会误伤其他工程师客户端。
- **不与服务端/交互用户抢锁**：先确认目标模块没有被独占编辑、数据库没有维护锁；导出失败按退避重试一次或等到窗口，不破解锁、不提升到 edit、不通过 DBA 杀会话。建议在非高峰/版本冻结窗口执行。**(V07/V08 实测锁行为)**
- **读而不写、失败无最终文件**：先写同目录 `.partial`，关闭流后再 rename；任何 DXL 错误、磁盘满、超时、属性缺失都使最终 `.doors.csv` 不存在。外层看到旧最终文件也不能当本次成功：每次运行用全新目录，旧文件归档只读。
- **错误无弹窗、输出不泄密**：模板用 `print` 到 stdout 和 `halt`，不调用 `ack/errorBox/confirm`。真实 DOORS 遇到解析错误/权限/锁可能自行弹窗或挂起，因此硬超时兜底；日志只保模块路径、版本、错误码/行数，不打印完整 LLR 正文或口令。
- **严格的凭据卫生**：批处理登录由站点机制提供；不把口令写成字面量、写入源码仓库、计划任务参数或日志。`-password` 可能出现在进程表/审计中，9.2 还出现命令行口令控制开关（官方手册新增功能说明）；最终以现场安全规范为准。

### 4.3 失败可诊断矩阵

| 现象 | 可能原因 | 模板/包装器行为与处置 |
|---|---|---|
| 进程退出但无最终 `.doors.csv` | DXL 解析/运行时错误、路径不存在、权限拒绝、超时 | **视为失败**；保留 stdout/stderr 日志和 `.partial` 隔离，不投递；查确切 DOORS 版本错误文本 |
| `FAILED: formal module not found...` 或 `FAILED: could not open the formal module read-only` | 路径错/大小写/项目选错/无读权/非正式模块/当前被锁 | 核对绝对路径、账户读权、模块是否被独占；不改成 edit/share 绕过 |
| `FAILED: ... attribute does not exist` | 属性名与现场不符，或只存在于某些版本 | 核对模块版本的实际属性定义/名称；不允许静默填空列 |
| 基线加载失败/基线版本为空 | 坐标错误、无后缀却给了空串、无基线权限、旧版不认 API | 确认批准基线坐标；修配置或兼容性后再跑，**禁止回退 CURRENT 冒充** |
| 进程挂起/超时 | 真实 DOORS 对错误弹窗、网络/许可/锁等待、长循环 | 包装器超时杀自有进程树，标记 `TIMEOUT`；排障先查许可、模块锁、输出可见性。不自动无限重试 |
| `could not publish finished snapshot` | 最终路径已存在、跨卷/权限、rename 失败 | 最终旧文件应原样未动；查 ACL/是否复用目录；`.partial` 不导入 |
| `.partial` 0/仅 BOM 字节或很短 | 二进制写/append 失败、磁盘满、写入中途异常 | 不发布、不猜测缺失行；检查磁盘/BOM写权限并用小模块手工复现 |
| 校验器 `E_*` | 编码/表头/引号/重复 ID/字段异常等 | 整包拒绝；修复来源或脚本，不能在校验失败后“自动清洗成通过” |
| 退出码 0 但无最终文件，或非 0 但文件完整 | DOORS 批处理退出码语义未验证、后台许可误报 | **[未]** 不单独信退出码；以最终文件+清单+严格校验+已知哈希作为成功证据，并记录该版本的退出码行为 |

## 5. 快照契约 `doors-csv-v1`

### 5.1 物理格式

- UTF-8 严格编码；文件首三字节必须 `EF BB BF`；不得重复 BOM。
- 记录分隔 CRLF；最后一行也 CRLF；空正文合法但警告；NUL 不允许。
- 表头逐字节固定、无引号：`ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified`。
- 每个数据字段一律用 `"` 包围；内部 `"` → `""`；逗号、CR、LF、Tab 留在引号内，不裁剪。字段的 CR/LF 保留为正文，不被当作记录分隔。
- 所有字段逻辑上是文本；数字列为便于跨工具解析用无千分位、无前导零的十进制（`Absolute Number` 正整数；`Modified` 为 `-1` 或 Unix 秒）。
- 行顺序沿用该模块版本的 DOORS 遍历顺序，仅作为再现线索；消费者按模块/绝对号排序，不赋予业务优先级。

### 5.2 字段语义与来源

| 列（固定顺序） | 来源/配置 | 含义、示例与限制 |
|---|---|---|
| `ID` | `o.(idAttr)`，默认属性名 `ID` | **业务需求编号**，如 `SSY-LLR-001`，是源码 `@satisfies` 的匹配键。必须映射到 DOORS 中真实的自定义属性名；不是数据库内部 ID，不是 `Object Identifier`，也不能用标题正文推导。非空且唯一由下游把关 |
| `Title` | 默认 `Object Heading`，`unicodeString` 转纯文本 | 人类标题；可含逗号/引号/Unicode。若标题在自定义 `Title` 属性，改配置 |
| `Text` | 默认 `Object Text`，`unicodeString` 转纯文本 | LLR 正文纯文本；保留换行/制表/标点，丢弃 RTF 样式；嵌入对象/图片/复杂表格布局可能丢失或扁平化，须评估是否充分 |
| `Module` | `fullName(m)` | DOORS 正式模块绝对路径，如 `/项目/.../LLR`。同一项目内区分模块；跨库/跨实例仍需 `source_system_id`（清单） |
| `Module Version` | 基线：`versionString(moduleVersion(m))`；当前：`CURRENT` | 官方格式：基线无后缀为 `<major>.<minor>`，有后缀为 `<major>.<minor>(<suffix>)`；当前工作版官方返回 null，模板规范化为 `CURRENT`。基线标签才是版本，不要用捕获日期替代 |
| `Absolute Number` | `o."Absolute Number"` | 模块内对象绝对号，十进制整数；与模块版本共同定位对象。DOORS 永久对象身份不应只靠标题/正文/显示编号 |
| `Object ID` | `identifier(o)` | 官方：由对象绝对号和模块前缀组成的标识串（显示/核对用），不是自定义 LLR 键，也不保证跨库全局唯一。模板不把它当主键 |
| `Status` | `o.(statusAttr)`，默认 `Status` | 状态/生命周期。枚举→显示文本；空值警告不自动判为批准。审批语义由 TraceWeave 按项目配置判定，模板不发明“已批准” |
| `Modified` | `intOf(lastModifiedTime(o))` | DOORS 对象/模块最后修改时间（含时刻）转 UTC Unix 秒。手册明确早于 1970 或 **2037 年起**可能返回 `-1`；模板保留 `-1` 并告警。仅审计辅助，不是完整性哈希，也不假定跨机器时钟完美 |

**身份四层分清：**

1. `ID`：业务/代码匹配键，由流程分配，可能人工维护，可能被改号或重复。
2. `(source_system_id, Module 路径, baseline 版本, Absolute Number)`：建议的权威位置身份；基线坐标钉住不可变版本。模块路径可能重命名，因此生产清单应另存 DOORS `uniqueID(m)`/`qualifiedUniqueID` 等系统身份或经批准映射表，作为更稳的源标识（模板固定九列未输出这些附加标识）。[R5] 官方说明 `uniqueID` 对 Item 在生命周期内不变、复制产生新 ID；`qualifiedUniqueID` 用于跨库唯一。对象则用其绝对号和所属模块版本关联，不能把显示 `Object ID` 当全局 GUID。
3. `Object ID`：DOORS 组合显示标识，用于与客户界面/报表对账，不是全局不可变主键。
4. `artifact_sha256`：整份传输字节的完整性，不是需求业务身份。

### 5.3 模板有意省略的行与无法表达的元数据

- 没有 `idAttr` 值的对象（章节标题、容器等）**不写出行**，但 stdout 报 `skippedWithoutId=N`，清单应保存该值供对账。风险是“本应有 ID 的叶子需求漏填”也会被跳过；上线前必须用同版本对象总数、预期标题结构、抽查空白 ID 的叶子来证明被跳过的只有非需求结构。若业务要求连孤立文字段落也可追溯，要新增受控的 `include/filter` 规则，不可靠猜 ID 自动补救。
- 模板保留重复 ID（下游校验器报 `E_DUPLICATE_ID`），不会任意保留第一条；零有效行报 `E_EMPTY`。
- 模板的九列没有：数据库/实例身份、捕获发起者、任务号、运行时间、模板/清单版本、行数/哈希、基线批准记录、附件、链接、父子层次。其中来源/运行/哈希等元数据必须由清单承载；层次与链接若将来需要应作为 `v2` 扩展，而不是在 Title/Text 里拼不可解析的标记。
- `Modified` 是限定整数秒，不是高精度纳秒时间；不要用它决定“自上次后哪些变了”作为权威增量依据，见第 6 节。

## 6. 版本、增量、幂等与哈希

### 6.1 不可变来自哪里

- **DOORS 基线是需求含义的冻结版本**：由客户既有基线评审/冻结流程产生，本工具只读取，不创建/删除/修改。基线坐标 `major.minor(suffix)` 是 `Module Version` 的来源。
- **TraceWeave 摄入后的快照不可变**：对象存储写入后 WORM/保留策略或内容寻址，只增不改；数据库只存指向 digest 的元数据。相同基线重导不覆盖原证据。
- **当前工作版只做“工作快照”**：`Module Version=CURRENT` 明确标记可变来源。每次都是一个以 `run_id` 区分的不可变文件，但不能宣称代表已批准基线；界面必须说明。
- **修正走新版本**：发现导出错误/基线替换时新建任务与新资产并 `supersedes` 链，不原地改字节；批准状态由独立审查记录绑定到 digest。

### 6.2 全量导出，逻辑增量

**本期不实现“只导上次修改对象”的物理增量。** 每次对选定基线导出完整模块版本，原因：对象删除只能由全量差异可靠发现；链接/继承/状态/权限等变化不一定体现在每个对象的粗粒度时间中；社区报告旧版 `Last Modified On` 属性存在仅日期精度问题，不能当可靠变更游标。全量输出使基线重复导出可校验，也让“缺一行”成为明确表格不一致。

TraceWeave 离线做逻辑增量：以模块+基线+绝对号（并对账业务 ID）对齐前后两次快照；行内容摘要变化标修改，旧行缺失标删除（需与基线/对象总数核对防截断），增加新行标新增。跨基线比较是“批准版本 A→B”差异，不能描述成同一基线上的实时编辑历史。

### 6.3 三层摘要

| 摘要 | 输入 | 用途 |
|---|---|---|
| `artifact_sha256`（强制） | `.doors.csv` 的**精确字节**，含 BOM、引号、CRLF | 传输/存储完整性；配合独立批准记录绑定“这份文件就是被审批的这份”。DXL 不计算，由包装器在 close/rename 后算 |
| `row_content_sha256`（建议） | 规范化 UTF-8 的固定字段元组，如包含 ID、Title、Text、Module、Version、AbsNumber、ObjectID、Status（可排除/单列 Modified） | 语义变化检测/幂等去重。明确域分隔与长度前缀，避免拼接歧义；是否 NFC 归一化要全链一致并保留原始字节 |
| `manifest_sha256` / 可选签名（建议） | 清单规范 JSON 字节；签名由站点 PKI 或代码签名服务提供 | 把来源、基线、工具版本、行数、哈希绑定为一条声明；SHA-256 只证明完整性，单独不证明“谁批准/谁生成”。没有签名服务时用独立审批记录绑定 digest，不伪装成签名 |

只做原始文件 SHA 就能完整验证不可篡改；规范化摘要不能替代 artifact 哈希作证据指纹。相同文件重复传输直接按 sha 去重内容存储。

### 6.4 幂等与版本冲突

- **交付语义假设至少一次**：网闸/摆渡可能重复投递同一运行包。TraceWeave 先算哈希、解析清单、在单一事务登记；重复 `run_id + artifact_sha256` 返回既有结果（HTTP 200/幂等成功），不重复插入 LLR、不重复加审计事件。若同 `run_id` 出现不同哈希/清单，拒绝为 `RUN_ID_CONFLICT` 并告警，不择一覆盖。
- **基线自然快照键**：`(source_system_id, Module 路径及稳定标识, baseline 版本)`。首次封存成功即锁；同键同哈希的重导是幂等重复；同键不同哈希是严重完整性冲突（同一不可变基线应可重现同一语义输出）。调查工具版本、导出环境 locale/编码、遍历顺序、脏数据；**不把新文件默默作为该基线的新修订**，除非经批准的勘误流程显式 supersedes。
- **当前工作版键**：`(source_system_id, Module, run_id)`，或内容相同去重但保留每次捕获记录；不继承基线自然键。同一 run_id 不同内容同上冲突。
- 导入失败（校验失败、崩溃、超时）不产生可见快照；原子发布/事务或 staging+tombstone 清理保证重试安全。配额/恶意大文件外层先限大小/行数。

### 6.5 建议的来源清单（生产包装器生成；当前未实现）

清单是 CSV 之外的必需证据 envelope。建议字段（`traceweave.doors.snapshot.v1`，示意，不是已交付 JSON Schema）：

```json
{
  "manifest_schema": "traceweave.doors.snapshot.v1",
  "run_id": "uuid-or-approved-unique-id",
  "captured_at_utc": "2026-12-17T02:00:00Z",
  "export_mode": "baseline",
  "source_system_id": "doors-prod-01",
  "source": {
    "product": "IBM Rational DOORS Classic",
    "client_version": "exact version/build observed on target",
    "export_host": "controlled-host-id"
  },
  "module_path": "/Project/Folder/LLR",
  "module_unique_id": "record from target acceptance, not invented by DXL",
  "baseline": {"major": 1, "minor": 2, "suffix": null, "label": "from DOORS"},
  "artifact": {
    "filename": "llr.doors.csv",
    "schema": "doors-csv-v1",
    "template_version": "1.0.0",
    "bytes": 874,
    "sha256": "hex-over-exact-file-bytes",
    "data_rows": 3,
    "skipped_without_id": 0
  },
  "wrapper": {"version": "site-wrapper-id", "stdout_log_sha256": "hex-or-null"},
  "approval_reference": "site-approved-record-or-pending"
}
```

`captured_at_utc` 是包装器时钟/审计元数据，不等同于需求批准时间；`client_version` 范围必须精确到补丁/构建，不能只写“9.2”。清单本身须与文件一起受哈希/签名/ACL 保护；散落未认证清单不能证明来源。

## 7. 部署步骤（先试点，后自动化）

1. **盘点与冻结范围**：记录实际客户端/服务端完整版本与补丁（8.3、9.2.0.x 分别记录；勿假定相同）、数据库/许可/认证方式、DXL 限制策略、目标正式模块绝对路径、自定义属性真实名称/类型、基线命名规则、LLR 状态语义、是否含嵌入对象/图表。确认许可允许自动化只读批处理；明确只对已批准基线出正式证据。
2. **测试库/测试模块**：准备一个非生产测试库或可丢弃模块，至少含中文/空格路径、带逗号/引号/换行的标题正文、特殊状态、无 ID 标题、一个批准基线，并另有一份只读账户。不要在唯一生产副本上首次试跑。
3. **账户/目录基线化**：创建专用导出账户，只授予需要的读权限和运行审核脚本权限；限制输出目录写为仅该账户/包装器；脚本目录只读并计算版本摘要。若环境有可用 DXL 策略（官方内建 DXL security 自 9.3+，旧版不假设具备），由管理员按变更流程仅放行审核模板/账户，不全局放开任意 DXL；旧版以 OS ACL/受控主机补足。
4. **手工冒烟**：在副本编辑模板顶部配置，用 DXL Interaction 跑当前工作版（`useBaseline=false`）。先看是否解析/API 错误，再检查最终文件和 `.partial`。用 `python3 doors/validate_doors_csv.py <file> --json` 与 `xxd` 验 BOM；对账 DOORS 中真实少量行；记录确切错误/退出行为。
5. **基线冒烟**：选已存在非关键基线设置 `useBaseline=true` 和坐标；在基线之后故意改工作副本一个样本，验证导出仍是基线值；尝试不存在基线/无后缀规则，确认无最终文件且无回退。核验 `Module Version` 精确格式。
6. **建立外部包装器**：每次新 run 目录、随机/唯一 run_id、受控凭据、只读访问、硬超时、仅杀自有进程、收集 stdout/stderr、先校验再计算 SHA、生成清单、写成功标记/清单原子发布。**本次仓库只有参考 DXL 与本地校验器，包装器/清单生成器是待实现的生产组件。**
7. **注入与传递演练**：测试一次成功、重复投递、改一字节、截断、清单哈希不匹配、失败残留 `.partial`；确认 TraceWeave 只接受全通过包且重复调用幂等。哈希核对值通过独立于数据通道的方式传达。
8. **小范围试点与审批**：先一个 LLR 模块的批准基线；记录第 11 节证据，由质量/需求管理/安全共同签字。再扩大模块清单；每次只导一个模块版本，局部失败不回滚其他成功模块，不发布部分拼凑为“完整基线”。
9. **运行监控**：看最后一次成功基线、最近尝试错误、快照年龄/陈旧阈值、待处理对账差异、DXL/客户端版本漂移。任何工具升级（8.3→9.2、补丁升级、账户策略）重跑相关验收，不直接继承旧结论。

## 8. 与 TraceWeave 原型的联调接口

- 可直接把 [`doors/fixtures/sample.doors.csv`](../../doors/fixtures/sample.doors.csv) 当合成上传样本：BOM、三行、中文、逗号、双引号、字段内 CRLF/LF/Tab、前导零编号形式。它明确含“合成演示数据，非真实项目需求”，不得当客户证据；sha256 固定为 `c2159f65ea16e3a4e13b029e259be7ddf3817da59b1caf29baf5e2c28f530106`（874 bytes）。
- 入站最低闸门：字节上限 → BOM/UTF-8/固定表头/严格 CSV → 唯一 ID/位置/数值 → 清单存在且哈希、行数、模块/基线一致 → 认证/审批状态 → 入库。任何 `E_*` 拒绝整包，不把坏行悄悄丢弃；警告随元数据保存供审查。
- UI 建议同时显示业务状态和来源状态：例如 `SSY-LLR-001 · 已批准 · LLR基线1.2 · 2026-12-17捕获 · 来源已验证`；工作快照标 `CURRENT·非基线证据`。源码引用与需求快照分别保留来源，不把“注释存在”当成实现/验证通过的充分证据。

## 9. 风险与缓解

| 风险 | 严重度 | 说明与缓解 |
|---|---|---|
| 模板未实测、旧版 API 差异 | **高** | 最大不确定性。先手工在 8.3 与 9.2 具体补丁各跑验收；若个别元数据 API 不可用，可先保留经过验证的核心身份/文本列，不能静默填错值；未通过不得称生产可用 |
| DXL 脚本是高权限供应链入口 | 高 | 只部署审核固定哈希的模板，脚本目录管理员只写；专用只读账户；脚本无网络/无数据库调用；变更走评审与回归。DXL 若可被普通用户改，可借客户端权限做破坏性操作，不因“只读模板”忽略宿主授权 |
| 批处理认证/许可不可靠 | 中高 | 口令不进脚本；确认许可、服务账户登录、锁屏/会话策略；外部超时与明确失败，不无限循环消耗许可。若站点不能非交互登录，回退人工触发+受控清单并明确非实时 |
| 快照陈旧、误当实时 | 高 | UI 显式显示基线/捕获时间/年龄；发布门禁用最新批准的基线快照；保留未更新告警。离线桥天然非实时，不承诺秒级同步 |
| 锁/超时/资源占用影响用户 | 中高 | 独立客户端/账户，只读、非高峰、硬超时只终止自有进程；不自动解锁。大模块 DXL 内存/时间需压测，可拆分不同正式模块、限制审批窗口，不拆单个需求对象造不完整基线 |
| 文本/格式丢失 | 中高 | RTF→纯文本、嵌入图片/OLE/复杂表格可能丢。抽检含格式样本；若 LLR 语义依赖图/表，采用生产增强（DOCX/PDF 附件作为受控附加物或更强结构化导出），不能仅靠扁平 CSV 宣称内容等价 |
| CSV 解析/公式注入/跨工具差异 | 中 | 严格解析器（非 Excel 导入代替验证），整文件拒绝坏格式；全字段引号、BOM、固定 UTF-8。消费端当不可执行数据；导出报表到 Excel 时防公式解释，不把原始 CSV 直接给不可信公式执行 |
| 重复 ID、漏填 ID、人工维护错误 | 中高 | 唯一性硬失败、空白跳过计数并对账对象总数；需求流程治理 ID 分配与批准状态；关联异常可见，不自动改号/自动猜匹配 |
| 时间/时区/2037 限制 | 中 | Modified 为 UTC 秒或 -1；仅展示/审计，不用于身份、顺序或唯一权威变更探测；升级时消除 2037 限制或另存格式 |
| 基线/流程不健全、重导不可重现 | 中高 | 工具不制造流程合规；没有真实基线则 CURRENT 只可研发用。批准基线固定后重复导出核验字节哈希；不静默替换，建立冲突调查/勘误 supersedes |
| 认证与单向传递偷工减料 | 高 | 不开放双向数据库端口/共享凭证；清单+独立哈希核对+ACL+签审。只加密传输而不核对来源/批准不等于可信证据 |
| 误称 DO-178C 合规 | 高 | 追溯结果是客观证据的一部分，不等于完成验证/确认或局方批准；工具角色、独立性、工具鉴定/确认由项目软件质量计划与适航当局/DER 评估。文档/UI 用“支持/生成审计证据”，不写“自动认证 DO-178C Level C” |

## 10. 生产增强路线（先 CSV 闭环，再按证据需求升级）

1. **短期（本仓库）**：DXL 输出九列 UTF-8 BOM CSV；包装器补清单+哈希+超时；TraceWeave 严格入库/幂等。足以在一个模块上验证“LLR 快照↔@satisfies”闭环。
2. **上生产前**：编写并在真实 Windows 环境测试包装器与清单生成；将验收证据、模板版本、测试输出哈希、批准记录一并归档。若 8.3/9.2 API 缺陷无法工作，先修导出模板的最小兼容分支，再谈调度。
3. **结构化增强**：若需要链接、父子层次、多值属性、长文本长度限制/附件，采用新 schema（如明确的 NDJSON 或 XML envelope，带 run header、每条记录类型/长度/转义、末尾计数/摘要或由包装器重建清单）。保留原 JSON/CSV 字节和 `schema_version`，不要把附加信息硬塞进九列。XML/JSON 的转义和旧 DXL 字符串/内存限制更复杂，不建议未验证就替换当前薄 CSV。
4. **富内容与升级路线**：LLR 含图片/表格是语义必需时，评估受控富文本导出与附件内容寻址；若客户升级到 9.4+，可独立评估 ReqIF 1.x 原生交换，但按本方案同样的来源、基线、清单、幂等合同封装，而不是直接信任厂商 XML。

## 11. 真实 8.3 / 9.2 上必须做的验收清单

**规则：8.3 与 9.2 各选实际部署/拟部署的精确补丁与构建独立执行；不能用 9.7.2 文档或另一版本通过来替代。** 每项记录：日期、操作者、完整客户端构建、服务器构建/库、模块、夹具、命令、预期/实际、日志、产物 sha256、缺陷/修复/审批。虽然通过标准很高，核心必须项是 V01–V04、V09–V12、V15、V17–V19；其余按上线范围，但任何标“高”失败应阻断生产声明。

| ID | 验收项目 | 操作/样本 | 通过标准 |
|---|---|---|---|
| V01 | 版本指纹 | 客户端 About/安装与服务器/数据库版本；记录实际构建和补丁 | 记录可追溯的精确构建；8.3/9.2 分组，不写笼统“DOORS” |
| V02 | 无侵入只读性 | 在测试库导出前后比对对象/属性/标题正文/Modified、模块历史与审计；只读账户尝试写被拒 | 导出不改变需求数据/历史/基线；不需要提权。不能靠直读数据库来“证明” |
| V03 | DXL 解析/执行 | 交互方式分别在 8.3/9.2 加载模板，跑 `CURRENT` 与各一条基线 | 无未知函数/语法/类型错误、无挂起/弹窗；真实生成最终文件（否则仅记未验证） |
| V04 | DXL 执行边界/许可 | 在受控账户、OS ACL/站点策略下试跑批处理；若环境有内建 DXL security，记录其版本与规则 | 只允许专用低权限账户与审核模板运行；记录许可消耗/并发限制/认证行为，不绕许可；旧版无同等内建开关时由主机/目录控制兜底 |
| V05 | 非 ASCII 路径/标题/正文 | 模块路径含中文/空格，标题正文含中文、符号、重音；批处理运行 | 能找到正确模块；输出严格 UTF-8，读回与 DOORS 属性一致，不出现乱码/截断 |
| V06 | 缺失路径/权限/属性失败安全 | 错路径、无读权模块、缺 `idAttr`/`statusAttr`、空输出目录名 | 无最终 `.doors.csv`；有可定位日志；无无限重试/卡住；无自动回退到错误模块或 `CURRENT` |
| V07 | 并发/锁行为 | 他用户以 read/edit/share 等打开目标模块时导出；分别在忙闲时试 | 无数据损坏、无非预期排他锁、不弹窗卡住别人。若只读也长期阻止编辑或导不出，记录限制并调整窗口/方案，不破解锁 |
| V08 | 超时隔离 | 包装器对挂起/慢导出施加超时；同时另开无关交互 DOORS 客户端 | 只终止自有批处理进程树，无关客户端不受影响；无最终文件；日志/告警可定位 |
| V09 | BOM/表头逐字节 | 十六进制检查真实输出开头；严格解码整文件 | 首三字节 `EF BB BF`，无重复 BOM；表头逐字节契约；全文件严格 UTF-8；校验器通过 |
| V10 | CSV 困难字符往返 | 逗号、单/双引号、连续引号、字段内 LF/CRLF、Tab、前后空格、长行、空标题/空正文、公式起始字符如 `=`/`+`/`-`/`@` | 每个字段读回与 DOORS `unicodeString` 预期逐字符相等；引号只按 `""` 加倍；记录内换行不裂行；公式字符不被执行/擅改 |
| V11 | 纯文本语义与损失边界 | 加粗/颜色/符号字体、表格、行内图/OLE、特殊 Unicode 的 LLR | 不含 RTF 控制标记；文本顺序与 `unicodeString` 文档一致；明确记录表格/图丢失是否可接受，不可接受则升级格式 |
| V12 | 状态/空值/Modified | 已批准/草稿/空枚举；对比 DOORS 时间与 UTC 秒；测试 2037 边界或已知不可表示值 | 状态文本与 DOORS 显示/语义映射明确；空值警告不误判批准；时间正常值一致，边界 `-1` 原样告警，不用于身份 |
| V13 | 无 ID 对账、重复 ID | 构造章节头+N 条有 ID 需求+一条空 ID 的叶子；重复业务 ID | `skippedWithoutId` 与预期跳过对象数一致并查明空 ID 叶子；重复 ID 整包被下游拒绝，不是模板静默去重 |
| V14 | 当前版语义 | `useBaseline=false` 导出后改工作版再导 | 版本列 `CURRENT`、界面标非基线证据；不同字节/新快照，不覆盖基线 |
| V15 | 基线钉定 | 批准基线 B 后修改当前工作副本；`useBaseline=true` 导 B；再导错误/不存在基线 | 导出是 B 的原值不是当前值；版本坐标与 DOORS 精确一致；错误基线失败无最终文件、无回退 |
| V16 | 重导可重现/同键冲突 | 同一环境同一已批准基线连续导出两次，比较字节 sha256；另换 locale/工具版本试 | 同环境 byte-identical 是目标；若否，记录差异原因并修到确定，不得默默覆盖同一基线；不同哈希按冲突流程处理 |
| V17 | 原子发布/磁盘异常 | 预先制造已有最终文件；模拟权限拒绝/磁盘满/中断（测试机） | 已有最终文件保持原字节；新最终只有完整 close 后才出现；失败残留 `.partial` 被隔离且绝不导入 |
| V18 | 目标旧版 API 可用性矩阵 | 检查/运行：`read(path,false)`、动态 `o.(name)`、`find`、`unicodeString(attrRef)`、`identifier`、`lastModifiedTime`、`intOf(Date)`、`versionString`、`moduleVersion(ModName_,Baseline)`、`load(ModuleVersion,bool)`、`write(filename,CP_UTF8)`、`append`、`write binary`、`charOf` | 每个 API 在实际构建可用且结果符合；不可用的记录缺失及替代，模板不能声称已兼容该构建 |
| V19 | 端到端证据闭环 | 用真实导出（非仅合成样例）过校验器→TraceWeave 摄入→源码样本 `@satisfies` 匹配；再重复投递/改一字节/截断 | 双向列表正确；异常 ID/状态可见；重复投递幂等；坏哈希/截断拒绝；UI 显示基线、捕获时间与来源 digest |
| V20 | 规模、退出码与运维 | 选最大/最慢真实形态测试模块，测时间、内存、是否超时；记录失败/成功退出码和日志；演练人员按 SOP 排障 | 在批准窗口内完成并有容量余量；退出码行为有记录且成功判定不单靠它；操作者可据日志定位至少主要失败类别 |

建议验收夹具最小集：普通纯文本 2 条、困难字符/多行 1 条、富格式/嵌入对象 1 条、空 ID 章节头 1 条、重复 ID 临时异常副本 1 组、空状态 1 条；另建一个正式测试模块基线做 V15/V16。验收只对脱敏/合成样本操作，不把真实敏感 LLR 内容写进公开测试记录。

## 12. 交付物与交接

- [`doors/export_llr_csv.dxl`](../../doors/export_llr_csv.dxl)：只读 DXL 参考模板；当前版/显式基线两模式；写 `.partial` 后 rename；stdout 摘要。**未经真实 DOORS 验证。**
- [`doors/README.md`](../../doors/README.md)：配置字段、运行方式、限制、本地校验说明。
- [`doors/validate_doors_csv.py`](../../doors/validate_doors_csv.py)：严格格式/语义校验器（仅标准库）。
- [`doors/fixtures/sample.doors.csv`](../../doors/fixtures/sample.doors.csv)：原型合成样例（BOM+三行）；非客户真实数据。
- [`doors/tests/test_contract.py`](../../doors/tests/test_contract.py)、[`doors/tests/test_template_static.py`](../../doors/tests/test_template_static.py)：本地 25 项测试已通过；静态模板检查不冒充 DXL 编译/运行测试。

## 13. 参考证据（均于 2026-12-17 访问）

- **[R1]** IBM，*Rational DOORS version 9.2.0.1 readme*，2009-09-18：系统要求分列 Database Server/Client，RIF 功能、当时计划补丁与 9.2.0.1 修复说明。 <https://download4.boulder.ibm.com/sar/CMA/RAA/00mdl/6/ratlDOORS_9-2-0-1_Readme.htm>
- **[R2]** IBM Docs，*Installing the client to administer DOORS*（9.7.2 当前文档；说明客户端平台和与数据库服务器分离安装）。 <https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors/9.7.2?topic=doors-installing-client-administration>
- **[R3]** IBM Docs，*Command line switches for the DOORS client and interoperation server*（9.7.2；`-batch/-b`、`-addins/-a` 等）。 <https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors/9.7.2?topic=client-command-line-switches-doors-interoperation-server>
- **[R4]** IBM Docs，*Extending DOORS with DXL*、*DXL attributes and layout DXL columns*、触发器更新说明（DWA 不支持触发器）。 <https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors/9.7.2?topic=function-extending-doors-dxl>
- **[R5]** IBM，*DXL Reference Manual*（文档版本 9.7.2；PDF 1014 页；本次下载核对：编码 pragma、Stream/binary、`read`、Baseline/`moduleVersion`/`load`/`versionString`、`identifier`、`unicodeString(attrRef)`、`lastModifiedTime`、`intOf(Date)`、`uniqueID`/`qualifiedUniqueID`、`halt` 等）。 <https://www.ibm.com/docs/en/SSYQBZ_9.7.2/com.ibm.doors.requirements.doc/topics/dxl_reference_manual.pdf> 。**版本边界：这是 9.7.2 手册，不是 8.3/9.2 实测或许可其全部 API 在旧版存在。**
- **[R6]** IBM，*IBM DOORS Documentation Library*（归档入口；页面列有 Rational DOORS 9.2 的 DXL Reference Manual、readme 等；本次成功取得 9.7.2 PDF，9.2 旧 PDF 原下载域名连接失败，故 9.2 API 以目标环境验收为准）。 <https://www.ibm.com/support/pages/ibm-doors-documentation-library>
- **[R7]** IBM Docs，*Exchanging requirements with other databases*（9.7.2；RIF 1.2 在 9.2.0.1、ReqIF 1.0 在 9.4、ReqIF 1.1 在 9.5.2，9.4+ 支持 ReqIF 1.0/1.1/1.2）。 <https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors/9.7.2?topic=administering-exchanging-requirements-other-databases>
- **[R8]** IBM，*Rational DOORS 9.2.0.1 Known Problems* 等归档文档入口（用于版本风险定位；未作为本文功能肯定证据）。见 [R6] 页面。
- **[R9]** jazz.net DXL 社区，*DXL write file with UTF-8 encoding*（2015–2017；社区专家给出 `write binary` 写 BOM 三字节 + `append(..., CP_UTF8)` 的配方，并讨论 DOORS GUI CSV 同样带 BOM）。**社区证据，非 IBM 正式规范。** <https://jazz.net/dxl/html/794%20-%20DXL%20write%20file%20with%20UTF-8%20encoding.html>
- **[R10]** jazz.net DXL 社区，*Passing Command Line Parameters to a DXL Script*（用户报告 DOORS 8.3 批处理调用形态）；仅作旧版存在批处理的旁证，不作为 8.3 官方手册替代。 <https://jazz.net/dxl/html/2021%20-%20Passing%20Command%20Line%20Parameters%20to%20a%20DXL%20Script.html>
- **[R11]** IBM Docs，*IBM Engineering Requirements Management DOORS Next* 产品文档（独立产品线，仅用于划清边界，不把其 Web/CSV/ReqIF 功能移用经典版）。 <https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors-next>
- **[R12]** IBM Docs，*Setting up DXL security*（9.7.2；内建 DXL 安全功能要求数据库服务器 9.3 或更高、可排除旧客户端，不把该功能回推为 8.3/9.2 已具备）。 <https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors/9.7.2?topic=dxl-setting-up-security>

**证据局限声明**：以上网页/手册用于技术事实核对；未安装任何 IBM 软件，未接触用户内网/数据库，未生成任何真实 DOORS 日志或截图。`doors/` 下所有真实字节均为自制模板、校验器、测试与合成夹具；任何“VALID”只表示符合本方案定义的契约，不声称 IBM 已验证或认证。
