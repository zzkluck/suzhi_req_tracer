# TraceWeave Windows 内网试用包构建器

本目录为当前 **0.2.0-alpha 本地平台**生成可重复的 Windows 内网手动试用包，并保留对应启动、自检、模板与测试。它不是仓库原有的 rc1/rc2 冻结静态发布工具，也不会改写 `release/` 下任何既有 rc 归档或 GitHub Releases。

## 一条命令出包

需要 Python ≥ 3.10；如果要让构建器顺便构建前端，还需要 Node/npm。

```powershell
# 仓库根；已有 studio/dist 时复用，加 --build-ui 会先 npm ci && npm run build
python packaging/platform_pilot/build_pilot.py --build-ui --overwrite

# 只重建包并复用已构建的 studio/dist
python packaging/platform_pilot/build_pilot.py --overwrite
```

默认产物（`release/` 已被 git 忽略）：

- `release/platform-pilot/traceweave-0.2.0-alpha-pilot-r7.zip`
- `release/platform-pilot/traceweave-0.2.0-alpha-pilot-r7.zip.sha256`
- `release/platform-pilot/traceweave-0.2.0-alpha-pilot-r7/`（解压形态 staging，便于审阅）
- `release/platform-pilot/traceweave-0.2.0-alpha-pilot-r7.build.json`（构建报告）

包不是签名的正式 release；不要把它命名为冻结 rc 或覆盖已有资产。使用 `--timestamp` 或 `SOURCE_DATE_EPOCH` 可固定 `builtAtUtc`；zip 条目时间戳固定为 `2026-01-01`，文件排序固定，便于比较。

## 包内布局

```
traceweave-0.2.0-alpha-pilot-r7/
  START-HERE.md              中文使用说明（自检 → 启动 → 手动走查 → 带回结果）
REQUIREMENTS-GUIDE.md      简化临时模式（可选 CSV、ID,Content）与旧 DOORS 格式精确说明
  VERIFY.md                  验收表、排障、带回信息
  pilot.config.json          本地源码根白名单（默认 sourceRoots=["sources"]）
  Start-TraceWeave.cmd       双击启动器（批处理 → tools/pilot_env.cmd → pilot_launcher.py）
  SelfCheck.cmd              双击一键自检
  MANIFEST.json              版本/来源/文件指纹/边界标志
  SHA256SUMS.txt             除自身外的全部包内文件 SHA-256
  LICENSE, THIRD_PARTY_NOTICES.md
  app/
    platform/traceweave_platform/...   本地平台后端 + 冻结 ingestion 封装（.py）
    platform/console/                  项目中心静态 SPA（index.html/styles.css/app.js）
    engine/traceweave_engine/...       冻结 engine 运行时
    project_import/traceweave_import/...  CMake File API 读取
    hierarchy/tw_hierarchy/...         三层需求组合
    studio/dist/                       构建后的旗舰静态产物
  samples/
    README.md
    adm/source/...           ADM 合成源码模板（不含 build 缓存）
    adm/requirements/        四份原始字节 CSV（BOM/CRLF）
    adm/cmake-adm.zip        构建器由样例源码生成的浏览器上传包
  tools/
    pilot_env.cmd           只找 Python、设置 UTF-8、启动对应工具；不碰 Visual Studio/PATH/编译器
    pilot_launcher.py       回环服务启动、源码根白名单解析、端口选择、实例锁、浏览器打开
    pilot_selfcheck.py      真实 HTTP 的样例全链路自检 + 报告
```

运行时 `app/` 作为冻结包根：`platform/traceweave_platform/ingestion/_frozen.py` 仍用 `Path(__file__)` 相对定位 `engine/`、`project_import/`、`hierarchy/`，不需要改冻结子系统源码。未分发 Node、npm、Git、Python/CMake/编译器运行时；也排除测试、缓存、`.git`、旧 rc 发布文档与演示截图。

## 模板与写入范围

| 路径 | 说明 |
| --- | --- |
| `build_pilot.py` | 白名单复制、生成上传用样例 zip、MANIFEST/SHA256SUMS、确定 zip 与构建报告。 |
| `templates/START-HERE.md`, `VERIFY.md` | 用户手册、验收和排障。 |
| `templates/REQUIREMENTS-GUIDE.md` | 需求 CSV 填表指南（与样例素材一同维护）。 |
| `templates/SelfCheck.cmd`, `Start-TraceWeave.cmd`, `tools/pilot_env.cmd` | 纯 ASCII 批处理入口（入包归一为 CRLF）；只负责找 Python 并启动对应 `.py`，**从不调用 vcvars/vswhere、不修改 PATH、不选择编译器/生成器**。`TRACEWEAVE_PYTHON` 可覆盖 Python 路径；测试可设 `TRACEWEAVE_NO_BROWSER=1`/`TRACEWEAVE_NO_PAUSE=1`。必须从已初始化的 Clang20+Ninja 开发终端运行（或系统 PATH 已配置好），批处理继承调用者环境。 |
| `templates/tools/pilot_launcher.py` | 标准库启动器；默认只监听 `127.0.0.1:4320`（占用时回退空闲端口），数据写到解压目录 `data/`；同一数据目录用锁防止重复启动；支持 `--ready-file`/`--stop-file` 仅供自检生命周期使用。**r4 起自动启用 sourcePath**：读取 `pilot.config.json.sourceRoots`（默认相对解压目录的 `sources` 自动创建），可叠加 `TRACEWEAVE_ALLOW_SOURCE_ROOTS`（os.pathsep 分隔）与 `--allow-source-root`，校验存在/为目录/去重后逐一传给服务 `--allow-source-root`；不隐式放开父目录或整盘。 |
| `templates/tools/pilot_selfcheck.py` | 使用包内派生的 Ninja+Clang 预设 `adm-core-clang`（继承 `adm-core`，仅显式 `CMAKE_C_COMPILER=clang`），只在操作系统临时目录下的全新 `twself-*` 数据目录跑真实 HTTP 样例：完整性、工具、健康、源码扫描、简化导入探测（仅 low、ID,Content）、四份旧格式样例、证据、覆盖口径、激活/旗舰、审阅 ZIP 脱敏与确定性、审计不变、重启持久化。工具预检要求当前 PATH 有 `clang` 与 `ninja`。失败时把本机服务日志尾部（含 CMake/引擎原始诊断）打印并写入报告；成功清掉临时目录，失败保留并给出路径。报告写入解压目录 `selfcheck-reports/`。 |
| `templates/samples/**` | ADM 合成样例源码与四份需求 CSV、说明。 |
| `tests/` | 打包/启动/自检辅助逻辑的纯标准库回归测试。 |

## 验证

构建后的正式验证是在**干净解压副本**中运行包自己的 `SelfCheck.cmd`，再用真实浏览器手动走查；构建日志、校验值与实跑记录在交付报告中说明。开发自测：

```powershell
python -m unittest discover -s packaging/platform_pilot/tests -t . -v
```

注意事项：

- `--build-ui` 需要网络/可用 npm 缓存安装前端依赖；没有 Node 的构建机应先在别处生成 `studio/dist` 再 `--overwrite`。
- **r1→r2→r3 修正史**：r1 把构建机上的临时绕法（Visual Studio 生成器 `adm-core-win`）放进默认包，内网 VS2019 机器失败。r2 删除全部 VS 自动探测/vcvars/生成器预设，但直接使用原 `adm-core`：该预设不指定编译器，CMake 在 Windows 上仍自动选中了机器里残留的 VS2019 x86 `cl.exe` 而不是 PATH 中的 Clang20，r2 第 4 步再次失败。r3 在**打包副本**中追加 `adm-core-clang`（继承 `adm-core`，仅增加 `CMAKE_C_COMPILER=clang`，仍为 Ninja 生成器），自检和手动样例显式用 `clang`，不再让 CMake 猜 MSVC；模板/仓库原预设不改。包仍完全不加载 Visual Studio、不改 PATH；工具链取自调用者已初始化的 Clang20+Ninja 终端。
- **本地验证限制**：当前 DSH 构建机沙箱内直接运行 Ninja（无论 MSVC/GCC 探针）都会卡在 CMake 的 `Detecting C compiler ABI info`，因此 r3 默认 Clang+Ninja 自检只能在真实内网开发终端验证；构建机上的新改动以纯标准库单测、批处理/预设静态检查、scratch-only 证据链冒烟验证。不要把本机 VS scratch 验证冒充为 Clang20+Ninja 实跑结果。
- 平台新增本机服务日志诊断：后台 ingestion 错误（含 CMake stderr/stdout tail）以有界详情写入服务日志，HTTP/任务状态仍保持原来的短错误消息；自检失败时展示该日志尾部，便于下一次内网排障。
- **r4 三项实际导入修正**：① 启动器启用本地源码根白名单（`pilot.config.json`/环境变量/CLI，默认 `sources`）；② 归档/复制源码若只有一个含 `CMakeLists.txt` 的顶层文件夹，自动去一层包装并审计 `unwrappedRoot`；③ 导入改为多步：`source-inspections` 只读预检列出 CMake preset/生成器/候选配置，项目中心展示选择后再带 `preset`+`configName` 扫描；平台不自动猜多配置，`configName` 审计透传并落库（schema v2 自动补列）。新增后端回归与预检测试；真实项目 preset 仍需脱敏样张验证。
- **r5 修正 CMake preset 继承**：按 CMake 官方语义，`hidden:true` 只表示该预设本身不能直接选择，可被可见子预设继承；`name/hidden/inherits/description/displayName` 不从父预设继承。修复预检把继承隐藏基础预设的可见工程预设误报 `PRESET_HIDDEN` 的问题。`project_import/presets.py` 修改并新增 3 项继承回归测试，平台预检测试同步覆盖隐藏基础预设。
- **r6 简化需求导入**：四份 CSV 全部可选（至少一份），TOP/HLR/LLR 支持两列 `ID,Content`；links 保持旧三列、可省略；旧九列仍兼容。规范化在平台 ingestion 层完成，省略角色是零行的内部占位快照而非伪造需求；证据生成支持部分角色甚至无 LLR（层级/覆盖如实显示为空/不适用，未导入代码标注计为孤立/未知，不解读为真实缺口）。引擎零 LLR 行为未改；hierarchy 仅新增可选的空快照/空 base 与 `allow_partial` 校验。新增 7 项简化/部分证据测试，更新表单、指南、样例说明与自检探测。
- **r7 大数据量交互性能**：旗舰 `studio/dist/index.html` 重建。按快照建模 O(需求+标注) 一次索引替代逐需求全量扫 `codeLocations`；代码查看器的需求 ID 点击正则每模型只构建一次，按文件/需求定位复用索引；需求列表按 160 条窗口渲染（更多/回到开头），搜索词折叠一次；聚焦追溯的运行期拉取与索引在页面周期内复用。项目中心覆盖工作台改为证据构建完成即预热一份只读规范化索引，翻页/搜索/切视图只查询内存索引（O(需求) 过滤），制品替换按 stat 失配自动失效；直接推导 API/完整模型校验语义不变。新增覆盖准备/查询等价与缓存失效测试。
- 样例为合成研究数据，`coveragePct 83.3%` 只表示 LLR 代码锚点声明覆盖，不代表验证/认证；真实 DOORS 与真实项目未包含在第一包验收。
- 平台原本只在 macOS 上验收；Windows 真实 Clang20+Ninja 路径以目标内网机器的自检报告为准。若需为 Windows 兼容修复产品代码，应单独最小修改并附回归测试，不用改模板绕过真实校验。
- 不要直接覆盖 `packaging/build_release.py` 的 rc 资产或 `release/ssy-traceweave-*`；本构建器只写 `release/platform-pilot/`。
