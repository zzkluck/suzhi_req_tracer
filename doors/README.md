# SSY TraceWeave · DOORS Classic 只读快照与追溯链接导出模板

> **三层扩展（TOP → HLR → LLR）与 DOORS trace links：见 [`README-multilevel.md`](README-multilevel.md)。** `export_llr_csv.dxl` 虽保留历史文件名，实际是模块无关的九列 `doors-csv-v1` 模板；TOP/HLR 复用同一脚本与契约，层级角色由接收端文件/调用参数指定，不从 ID 前缀猜。新增的 `export_trace_links_csv.dxl`、校验器和合成样例是独立增量。

> **状态：未经真实 DOORS 验证的参考模板，不是已交付的插件，也不是 IBM 官方脚本。**
> 本次工作没有可用的 Windows + Rational DOORS 8.3/9.2 客户端，因此没有在 DOORS 中编译、加载或执行 `export_llr_csv.dxl`。DXL API 用法来自 IBM 官方手册，CSV/BOM 的本地测试只证明**合成文件与校验器符合约定**，不证明真实 DOORS 会得到相同结果。正式接入前必须完成 [技术方案](../docs/proposal/01-doors-integration.md) 中的真实验收清单。

## 1. 文件

| 文件 | 作用 | 验证边界 |
|---|---|---|
| `export_llr_csv.dxl` | 在 DOORS 客户端 DXL 运行时内执行的只读九列导出模板；用于 LLR，也可直接复用导出 HLR/TOP | **未在 DOORS 中执行**；仅有静态检查 |
| `export_trace_links_csv.dxl` | 新增：只读导出 DOORS 正式模块之间 trace links 的九列模板，`doors-trace-links-v1` | **未在 DOORS 中执行**；本地仅静态检查，合成 CSV 已实际经 `hierarchy-engine` 导入器联调 |
| `validate_doors_csv.py` | 零第三方依赖的 `doors-csv-v1` 严格校验器 | 已用本地测试验证 |
| `validate_trace_links_csv.py` | 新增：零第三方依赖的 `doors-trace-links-v1` 严格校验器 | 已用本地测试验证；不是实时 DOORS 校验 |
| `fixtures/sample.doors.csv` | 供 TraceWeave 原型联调的**合成** BOM CSV，不是 DOORS 实测产物 | 已通过校验器；文本自称“合成演示数据” |
| `fixtures/multilevel/` | 新增：合成的 `TOP.doors.csv`、`HLR.doors.csv`、`LLR.doors.csv` 与 `TRACE_LINKS.doors.csv`，用于三层摄入/链接格式联调 | 合成、非客户证据；见 `README-multilevel.md` |
| `tests/` | CSV 转义/负例/链接契约/静态模板断言，共 44 项（原 25 + 新 19） | `python3 -m unittest discover -s doors/tests -v` 已通过；不等于 DXL 编译/运行测试 |

## 2. 设计边界

- DXL 在 **Windows DOORS Classic 客户端进程**里运行，通过受支持的 DXL API 读取一个正式模块或一个显式基线；不直连数据库、不抓包、不改 DOORS 数据、不创建基线、不发网络请求。
- 模板**一次只导出一个模块版本**。多模块由外部编排逐模块产生独立快照；某个模块失败不会把未完成文件发布成最终 `.doors.csv`。
- 模板不做实时服务，不提供 HTTP 回调，也不安装触发器/菜单。生产调度与来源清单由导出站包装器完成（方案中设计，本次未交付完整包装器）。
- 原型采用固定九列 UTF-8 BOM CSV；完整生产契约（清单、哈希、幂等、版本）见方案。CSV 是“传输载荷”，单独一个 CSV 不足以证明来源、完整性和批准基线。

## 3. 最小配置

编辑 `export_llr_csv.dxl` 顶部 `SITE CONFIGURATION`。路径均为示例占位符，必须改为现场批准值。

| 配置 | 默认 | 说明 |
|---|---|---|
| `modulePath` | `/YourProject/YourFolder/LLR` | DOORS 项目内正式模块绝对路径，一次一个 |
| `outputPath` | `C:\TraceWeave\outbox\run-placeholder\llr.doors.csv` | 最终文件；**必须不存在**，推荐每次运行使用新目录 |
| `idAttr` | `ID` | **装有自定义需求编号**（如 `SSY-LLR-001`）的属性名；不是 DOORS 的 `Object ID` / `Absolute Number`。现场若叫 `Requirement ID` 等，必须改这里 |
| `titleAttr` | `Object Heading` | 标题；若是名为 `Title` 的自定义属性则修改 |
| `textAttr` | `Object Text` | 正文，模板转成纯文本 |
| `statusAttr` | `Status` | 状态属性；现场名称/枚举类型可能不同 |
| `useBaseline` | `false` | `true` 时只读加载指定已存在基线；证据快照应使用基线模式 |
| `baselineMajor/Minor/Suffix` | `1/0/null` | 显式基线坐标；无后缀时 `baselineSuffix = null`，有后缀写字符串 |

模板以属性存在性校验和 DXL 运行时报错作为第一道闸门。若现场字段类型不是文本/枚举，或属性由 DXL 计算、继承、未加载到视图，先在测试库验证其返回值；不要假设。

## 4. 输出约定（`doors-csv-v1`）

1. 文件以 `EF BB BF`（UTF-8 BOM）开头；正文严格 UTF-8；记录以 CRLF 结束。
2. 第一行无引号、逐字节固定为：

   ```text
   ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified
   ```

3. 每条数据记录九个字段**全部**加双引号；字段内 `"` 写成 `""`；逗号、CR、LF、制表符原样保留在引号内；不裁剪正文。实现见 `csvField`。
4. `ID` 非空才输出。无该 ID 的结构标题/容器对象被跳过，DXL stdout 打印 `skippedWithoutId=`；**这是需要人工对账的省略，不是静默保证**。重复 ID、重复对象位置由下游校验器拒绝，模板不擅自“去重”。零数据行视为无效 LLR 快照。
5. `Modified` 是 DOORS `intOf(lastModifiedTime(o))` 得到的 UTC Unix 秒（十进制）。手册说明 1970 前或 2037 年起可能返回 `-1`；`-1` 会原样输出并触发校验警告，不拿它作内容身份。
6. `Module Version` 在基线模式取 `versionString(moduleVersion(m))`；当前工作版无 DOORS 版本串时输出固定标记 `CURRENT`。`CURRENT` 导出是可重复读取的工作副本，**不是不可变基线证据**。
7. 模板不生成 SHA-256、签名、捕获时间或行数清单文件；它只在成功时 stdout 打印 `TraceWeave DOORS export OK ... rows=...`。这些运行元数据应由外部包装器生成受控清单。

字段映射与更多边界见方案第 6 节。

## 5. 执行方式

### 5.1 先在测试库手动冒烟

将模板复制到 Windows DOORS 导出站（不要直接在生产库试）。编辑顶部配置，在一个可丢弃/测试模块上，用 DOORS 客户端 DXL Interaction 加载并运行。模板不调用 `ack`、`errorBox` 或确认框；失败只 `print` 并 `halt`，避免故意弹窗等人点击。真实 DOORS 对某些错误可能自行报错或等待输入，因此仍需外部进程超时。

### 5.2 只读批处理（生产方向）

IBM 当前手册给出的批处理开关是 `-batch` / `-b`：无登录界面和 Database Explorer 显示，运行指定 DXL 后退出；通常配合 `-project`、`-user`、`-password`。下面只是形状示例，`doors.exe` 位置、认证开关、许可和 8.3 行为以现场为准：

```bat
"C:\Program Files\IBM\Rational\DOORS\9.2\bin\doors.exe" ^
  -batch "C:\TraceWeave\doors\export_llr_csv.dxl" ^
  -project "YOUR_PROJECT" -user "svc_traceweave"
```

- **不要**把口令写进 `.dxl`、批处理或计划任务参数；由站点批准的凭据注入/服务账户机制提供。若命令行口令被禁用，按现场认证方式设计。
- 使用专用低权限导出账户和专用客户端进程；不与交互用户共用正在编辑的客户端。单次批处理可能占用一个客户端许可。
- IBM 官方的内建 DXL security 功能要求数据库服务器 9.3+；8.3/9.2 不能假设有同类开关。旧版尤其要靠专用账户、主机/脚本目录 ACL、只读挂载或受控软件分发来限制谁能替换/运行 DXL。
- 外部包装器为每次运行创建新输出目录，记录失效安全超时、stdout/stderr 日志、起止时间和自己的子进程 PID。超时只终止**本次拥有**的进程树，绝不按映像名杀所有 `doors.exe`。
- 判断成功不能只看进程退出码：必须同时看到最终 `.doors.csv` 出现、校验器通过、外部清单哈希一致。失败时最终文件不存在；同卷 `.partial` 可能残留用于诊断，隔离而非当快照导入。

### 5.3 基线模式

先由 DOORS 正式变更/基线流程创建已批准基线，再设置例如：

```dxl
bool useBaseline = true
int baselineMajor = 1
int baselineMinor = 2
string baselineSuffix = null
```

模板用 `module -> moduleVersion(modRef, baseline(...)) -> load(mv, false)` 只读加载。基线不存在、无权限、旧版 API 不可用都会导致失败，不能回退到当前工作版冒充基线。验收必须证明导出内容是指定版本，而不是“碰巧当前内容相同”。

## 6. 本地校验

```bash
python3 doors/validate_doors_csv.py doors/fixtures/sample.doors.csv
# VALID: schema=doors-csv-v1 rows=3 bytes=874 sha256=c2159f...

python3 doors/validate_doors_csv.py <真实导出.doors.csv> --json
python3 doors/validate_trace_links_csv.py doors/fixtures/multilevel/TRACE_LINKS.doors.csv
python3 -m unittest discover -s doors/tests -v
```

校验器检查 BOM、严格 UTF-8、固定表头、CRLF、引号/转义/列数、非空且无首尾空白的唯一 ID、绝对模块路径、非空版本、正整数 `Absolute Number`、`(Module, Module Version, Absolute Number)` 唯一、Object ID 非空、Modified 整数范围，以及空标题/空正文/空状态警告。它不访问 DOORS；输出有效不等于 DOORS 来源真实或证据已批准。CSV 字段只是数据，消费端不得把 DOORS 文本当电子表格公式执行。

## 7. 已知不确定项（必须在真实 8.3/9.2 上闭环）

- 模板未在真实 DXL 解析器/运行器中编译；应首先验证 `pragma encoding`、函数内局部声明、动态属性 `o.(attrName)`、`null` 检查、`char` 索引/拼接及 `write binary` 语法在你方确切补丁上成立。
- DXL 手册以 9.7.2 为主，9.2 旧手册的原始下载地址本次不可达，8.3 官方 DXL 手册本次未取得。尤其 `moduleVersion(ModName_, Baseline)`、`load(ModuleVersion, bool)`、`lastModifiedTime`、`unicodeString(attrRef)`、`identifier`、`write(filename, CP_UTF8)` 在 8.3/9.2 的可用性必须以目标环境为准。
- BOM 配方（二进制流写三字节后 `append(..., CP_UTF8)`）来自 DXL 社区而不是 IBM 官方示例；需十六进制检查实际文件头。若旧版本不支持，先修模板再上线，不可把无 BOM 文件伪装成通过。
- `unicodeString` 抹掉 RTF 格式；表格、OLE/嵌入图片、修订标记可能变平或丢失。若 LLR 的语义依赖图片/表格布局，这个 CSV 原型不够，应走 DOCX/XML/受控附件等更强导出，见方案。
- 模板不回写、不创建基线、不自动改状态；导出后人工改 DOORS 不改变已有文件，但会改变下一次导出结果。请用基线、清单、不可变存储和发布审查固定证据链。
- 新增 trace-links 模板的 `read(...false)`、`module(l)`/`target(l)`/`targetAbsNo(l)`、`object(absno, targetModule)`、`fullName(Module)`、链接自定义属性读取等同样未实机验证；它仅导出当前工作版本间配置的出向链接，不含基线钉定、入向反向索引或原生稳定 Link 主键。详见 [`README-multilevel.md`](README-multilevel.md)。

完整架构、选项比较、幂等/哈希、部署与验收清单：[docs/proposal/01-doors-integration.md](../docs/proposal/01-doors-integration.md)。
