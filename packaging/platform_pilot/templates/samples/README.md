# ADM 合成样例说明（legacy · 非默认可选参考）

> ## r8 重要声明：本目录是 **legacy 非默认参考**，不是默认内容，也不参与 r8 默认自检
>
> - r8 试用包的默认内容是**随包内置的只读自管理项目** `prj_builtin_self`（`builtin/self_project/`）：自管理需求基线、真实源码标注与自报 CI 验证结果。默认启动项目中心/默认项目/默认自检都围绕它，详见包根 **`SELF-MANAGEMENT.md`**。
> - 本目录的 ADM 合成工程与四份旧格式需求 CSV 仅作为**非默认 legacy 参考/回归夹具**保留：用于旧格式/旧导入链路的手动对照或后续回归。`SelfCheck.cmd` **不再上传它、不运行 CMake/Clang、也不以它作为验收值**；默认 r8 自检只需要 Python 3.10+ 标准库。
> - 只有你想**手动**试旧样例时，才需要在已初始化的 CMake + Ninja + Clang（`clang` 在 PATH）终端里启动，并按本文上传。下文所有扫描/证据/计数数字（如 `1/1、8、1、9`、`12 / 10 / 2 / 83.3% / 14 / 1`、`4/8/12/25`）都只是这份旧合成样例的**手动兼容预期**，不是 r8 默认自管理基线的数字，也不代表真实项目通过或认证。
> - 旧默认 ADM 演示项目/演示入口不再默认展示；已有用户手动创建的 ADM 项目不会被迁移、改写或删除，它们是普通可写项目。

本目录是 Windows 内网试用包附带的 **ADM 合成样例（legacy）**：一份真实可配置的 CMake/C11 演示工程，加一套三层需求合成 CSV。用于手动把「上传源码 → 导入需求快照 → 生成证据」整条旧本机流程走通。

> **当前简化临时模式已生效：四份需求 CSV 不再必填，至少提供一份即可。** TOP/HLR/LLR 可改用简化两列 `ID,Content`（UTF-8、BOM 可选、LF/CRLF 均可、表头列名不区分大小写、多余列忽略）；links 没有两列版，省略即 0 条边，提供时仍须旧格式至少 `SourceID,TargetID,Relation`（CRLF）。任意非空角色子集都可生成证据；只导部分或没有 LLR 时，覆盖率/孤立引用只反映已导入集合，LLR 省略时引擎 LLR 基座为 0 条、TOP/HLR 仍可展示层级。**本目录四份旧格式 CSV 继续兼容，但不是必填四件套；简化规则与“仅 LLR / TOP+HLR / 含 links”示例见 [四份 CSV 填表指南](../REQUIREMENTS-GUIDE.md)。**

> **合成演示声明**：这里的源码、需求、状态与编号全部是为工具演示人工编写的合成数据，不是真实机载软件、真实 DOORS 导出或真实需求基线，不构成适航批准、符合性或认证证据。TOP/HLR 的 `Status=Synthetic-Demo`、LLR 的 `Status=Approved` 都只是演示字段值，不代表任何真实审批。

## 1. 目录里有什么

```text
samples/
├── README.md                       本说明
└── adm/
    ├── source/                     可直接查看和修改的 CMake 源码工程（15 个文件）
    │   ├── CMakeLists.txt
    │   ├── CMakePresets.json
    │   ├── README.md               原 cmake-adm 工程说明（随工程保留）
    │   ├── include/                adm.h、adm_ext_diag.h
    │   ├── src/                    9 个 C 源文件（8 个产品单元 + 1 个可选扩展诊断）
    │   └── tests/                  adm_cmake_smoke_test.c
    ├── requirements/               四份旧格式需求 CSV（原始字节，UTF-8 BOM + CRLF；简化模式下可选）
    │   ├── TOP.doors.csv
    │   ├── HLR.doors.csv
    │   ├── LLR.doors.csv
    │   └── TRACE_LINKS.doors.csv
    └── cmake-adm.zip               仅出现在打包后的试用包中：由打包器从 source/ 生成的上传用 ZIP
```

- `adm/source/` 的 15 个文件来自仓库的合成工程 `examples/cmake-adm`，**没有任何 `build/`、CMake 缓存、编译产物或本机路径**。其中 14 个文件与仓库原件逐字节一致；`CMakePresets.json` 仅由构建器向**打包副本**追加一个 Ninja 预设 `adm-core-clang`，模板和仓库原件都不改。
- 四份 CSV 是仓库现有合成原件的逐字节副本，只把文件名改成了试用包统一使用的短名（内容、BOM、CRLF、哈希均未变）；详见第 3 节。
- `adm/source/README.md` 是原工程说明，里面提到的仓库内其他目录（如 `project_import/`、验证日志）不随本试用包分发，其命令和链接仅作原仓库背景参考；在本试用包内上传源码请直接使用 `adm/cmake-adm.zip`。

## 2. 怎么对应上传

### 2.1 源码：选择 `adm/cmake-adm.zip`

在项目中心的「上传源码归档」选择 `samples\adm\cmake-adm.zip`；界面询问 CMake preset 时填 **`adm-core-clang`**（未填时平台走 CMake 默认配置，不保证与样例预设一致）。ZIP 根目录直接就是 `CMakeLists.txt`，**外面没有也不需要再套一层文件夹**。扫描只做 CMake 配置来识别参与构建的源文件，不编译、不运行业务代码。

`adm-core` 是仓库原有预设：`generator: Ninja`、`CMAKE_BUILD_TYPE=Release`、外部诊断 OFF、测试 OFF，但它**不指定编译器**。在 Windows 上即使 PATH 第一位是 Clang，CMake 的 Ninja 自动探测也可能优先选中已安装的 MSVC `cl.exe`（内网 r2 实测正是如此：选了 VS2019 的旧 x86 `cl`，配置失败）。因此打包副本追加 `adm-core-clang`：`inherits: adm-core`，只多一条 `cacheVariables.CMAKE_C_COMPILER=clang`，仍用 Ninja。它从你在当前终端里的 PATH 取 `clang`（你们的是 Clang20），不写死安装路径，不加载 VS、不改 PATH。

使用 `adm-core-clang` 的预期扫描摘要：纳入目标 `1/1`、编译单元 `8`、头文件 `1`、唯一源码文件 `9`，生成器为 Ninja。后续证据摘要应为 `12 / 10 / 2 / 83.3% / 14 / 1`。

### 2.2 需求：四个槽位按需选择（本目录是旧格式完整样例）

需求快照不是上传一个压缩包，而是按界面上的四个角色槽位分别选择文件。**当前简化临时模式下四个槽位全部可选，至少选择一份即可；未选角色按 0 条处理，平台不伪造需求或关系边。** 本目录四份旧格式样例可用来走旧完整路径：可以四份全选（得到下面的完整预期）；也可以只选其中一个或几个做部分导入。若想试简化两列 `ID,Content`，请不要改随包 CSV，按指南另存一个/几个很小的新例子上传即可。

本目录旧样例与槽位的对应关系不变：

| 界面角色 | 后台 role | 选择的样例文件（相对 `samples\adm\requirements\`） | 格式 |
| --- | --- | --- | --- |
| 顶层需求 TOP | `top` | `TOP.doors.csv` | 严格 `doors-csv-v1` 九列快照，4 条数据 |
| 高级需求 HLR | `high` | `HLR.doors.csv` | 严格 `doors-csv-v1` 九列快照，8 条数据 |
| 低级需求 LLR | `low` | `LLR.doors.csv` | 九列 DOORS 风格快照（沿用旧版展示值口径），12 条数据 |
| 追溯链接 LINKS | `links` | `TRACE_LINKS.doors.csv` | `doors-trace-links-v1` 链接导出，25 条数据 |

- 四份是**可选**的，不是必须全部选中；全部选中只是复现本目录的旧完整合成基线。快照名称、基线说明只是本地标签，可自行填写（例如快照名称「ADM 合成样例 A」）。
- **角色由上传槽位决定，不由文件名或 ID 前缀决定**。后台接口对应 `files.top`、`files.high`、`files.low`、`files.links`；文件名只作为元数据展示。请勿把 TOP 与 HLR 对调。
- 本目录四份是**旧九列 / 旧 links 三列格式**：直接选择随包原件即可；**不要先用 Excel/WPS 打开再另存**，以免被改编码、去掉 BOM 或改变引号/换行。若复制后编辑过，请用 `Get-FileHash -Algorithm SHA256` 对照第 3 节哈希，或按 [四份 CSV 填表指南](../REQUIREMENTS-GUIDE.md) 附录 A 检查。
- 若只选其中一部分：未选角色计 0 条且不产生其节点/边，也不会自动补链接。旧样例文件都带 BOM/CRLF，不需要改字节；例如只选 `LLR.doors.csv` 进入 `low` 槽位时只计 LLR 12 条，层间缺口与孤立引用只反映这次部分导入。

## 3. 四份 CSV 的来源与 SHA-256

以下均为随包最终文件的精确字节数与原文件哈希（复制后实测一致）：

| 样例文件 | 原始合成原件 | 字节数 | SHA-256 |
| --- | --- | ---: | --- |
| `TOP.doors.csv` | `examples/multi-level-adm/requirements/TOP_Snapshot.doors.csv` | 2130 | `0376490ce0c55df73d166f997a2975c17fa0aba9e490fbfbc59c1b5fcf5571aa` |
| `HLR.doors.csv` | `examples/multi-level-adm/requirements/HLR_Snapshot.doors.csv` | 4038 | `14f5fbea0f55063e686a9c86100154630576e68f1ce3788e0a7e9ccc63ff5ca8` |
| `LLR.doors.csv` | `examples/air-data-monitor/requirements/LLR_Snapshot.doors.csv` | 11948 | `d35269af685fce1cca621961abe9a93038356a34fd22467949d940bea75fe990` |
| `TRACE_LINKS.doors.csv` | `examples/multi-level-adm/requirements/TRACE_LINKS.doors.csv` | 4576 | `d93784121cb02c6521ae30f0ffbc269354fbdeb6f1e970eb1127a1c5a1ee7113` |

- 四份都以 `EF BB BF`（UTF-8 BOM）开头，全部记录以 CRLF 结束，文件末尾有 CRLF；其中前三份的 BOM 是硬要求，链接表的 BOM 可选但样例保留了它。
- `LLR.doors.csv` 与 `examples/cmake-adm/requirements/LLR_Snapshot.doors.csv` 原件也逐字节相同（同一 SHA-256）。
- 可在试用包根目录用 `Get-FileHash -Algorithm SHA256 .\samples\adm\requirements\LLR.doors.csv` 复核快照哈希。

## 4. 旧样例四份全传时的预期结果（兼容路径）

- **仅在四份旧样例全部上传时**，结构校验通过并显示计数：**TOP 4 / HLR 8 / LLR 12 / links 25**；自动推导的 LLR 编号正则为 `SSY-LLR-\d+`，没有告警。这只说明四份文件结构上可导入，不代表需求获批或链接语义已经全部正确。
- 链接表是逐条写明的 25 条层间边：10 条 TOP→HLR（`derives`）、15 条 HLR→LLR（`refines`），其中 2 条是故意按低→高方向导出的反向行，导入时会被规范化。样例没有未知端点、同层、自环、跨层或重复边，层间诊断为 0 条。
- 样例故意保留 1 个层间缺口：`SSY-HLR-008` 只有上游 `SSY-TOP-004`、没有下游 LLR，因此生成证据后会报告 `traceGaps=1`（`missing: downstream`）。这是演示用设计，不是 CSV 格式错误，也不会导致上传 422。
- 以上为合成样例的固定预期；换成你自己的数据后，计数、覆盖率和诊断都会随内容变化。
- 若只上传其中一部分，不要套用上述完整预期：未选角色 counts 为 0（例如只选旧 LLR：`top 0 / high 0 / low 12 / links 0`）；links 省略时 0 条边且不猜关系，层级缺口会按已导入节点自然出现。部分导入/无 LLR 的覆盖率、孤立引用与层级展示口径见指南第 6、8 节；简化两列规则与示例见指南第 2、4 节。

更完整的字段含义、取值规则、链接写法与 422 排错，请阅读随包根目录的 [四份 CSV 填表指南](../REQUIREMENTS-GUIDE.md)。
