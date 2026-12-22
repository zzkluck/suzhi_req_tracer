# 试用包验收与排障（修正版 r7）

本页配合 `START-HERE.md`。第一包的验收只看两件事：**包能在内网 Windows、你们日常的 Clang + Ninja 环境里自检通过；你能在浏览器里手动走通合成样例。** 这不是真实项目验收或产品认证。

## A. 先留档：包是否完整

在拿到压缩包的机器上记录：

- 压缩包文件名、字节数、SHA-256（`certutil -hashfile <压缩包> SHA256`）；
- 解压后的顶层目录名；解压路径是否含空格/中文；当前 Windows 用户是否有该目录写权限；
- 解压前后是否看到安全软件删除/隔离文件（尤其 `.cmd` 或 `tools\*.py`）。

包旁若带 `*.zip.sha256`，第一列就是这个 SHA-256。

## B. 自动自检（必须通过）

**请在平时能运行你们 Clang20 + Ninja 构建的终端里**进入解压目录并运行：

```bat
SelfCheck.cmd
```

如果 Clang20 + Ninja 已在系统 PATH 中，直接双击也可以。自检固定使用包内派生的 Ninja+Clang 预设 `adm-core-clang`（继承原 `adm-core`，只显式指定 `CMAKE_C_COMPILER=clang`）；它不会加载 Visual Studio 环境、不会改 `PATH`、不会改选生成器。

成功标志：

- 结尾为 **`SELF-CHECK PASS`**；
- 没有 `[失败]`、`[异常]`；
- `selfcheck-reports\` 下生成新的 UTF-8 文本报告，其中写明了实际预设 `adm-core-clang` 和你的工具版本。

自检自动核对：

1. 包内文件 SHA-256 与 `SHA256SUMS.txt` 一致；
2. 当前 PATH 中能找到 Python ≥ 3.10、CMake、Ninja 和 `clang`；核对版本并显示 `clang` 路径；
3. 启动器只绑定 `127.0.0.1`，项目中心可访问；
4. 真实 HTTP 建项目、上传 `samples\adm\cmake-adm.zip`、用 `adm-core-clang`（Ninja 生成器 + `CMAKE_C_COMPILER=clang`）执行真实 CMake 配置；
5. 扫描摘要：纳入目标 `1/1`、编译单元 `8`、头文件 `1`、唯一源码文件 `9`；
6. 简化导入探测：只提交一份两列 `ID,Content` 的 LLR，校验成功且计数 `0 / 0 / 2 / 0`；四份旧格式样例原样提交校验 `TOP 4 / HLR 8 / LLR 12 / links 25`；
7. 生成三层证据：`requirements 12 / covered 10 / gaps 2 / coveragePct 83.3 / validLocations 14 / orphanReferences 1 / totalAnnotations 15 / issues 1`，`demo:false`；
8. 覆盖工作台五口径摘要和筛选视图正确；
9. 人工激活接口后 active 指针、旗舰 HTML 和动态模型一致；
10. 审阅 ZIP 内部文件、标志、脱敏、校验值正确；同样输入重复下载字节一致，且不新增审计；
11. 停止后以同一数据目录重启，项目/证据/active/旗舰模型仍一致。

**r4 新增自动检查**：自检还会调用只读预检接口，确认候选预设含 `adm-core-clang`、选择后返回 Ninja/Release 单配置；并确认启动器默认已打开 `sourcePath`（把包内样例临时复制到 `sources\selfcheck-*` 再预检）。自检不会改动你以后建立的 `data\` 或真实工程。

**r6 新增自动检查**：通过真实 HTTP 提交一份仅含 low、两列 `ID,Content` 的简化需求 CSV，确认计数 `TOP 0 / HLR 0 / LLR 2 / links 0`、响应仅记录实际提供的 low；随后原来的四份完整样例路径继续跑完证据、覆盖和审阅包。

**r7 性能验收建议（真实工程）**：生成证据后，在旗舰「追溯工作台」连续点击不同 LLR/同一文件不同锚点，应只渲染当前批最多 160 条需求、底/顶部出现「显示更多」或「回到开头」；在项目中心覆盖工作台连续翻页/切换已锚定/缺口/搜索，第二次起不再重新读取解析整份模型。若升级前已存在证据，覆盖索引首次查询会建立一次，之后复用；新构建的证据在构建完成时即预热。

自检不会替代浏览器手工点击；第 C 节仍要做。

### 自检失败怎么排障

先看屏幕 `[失败]` 后面的原因。**r2 起，第 4 步或第 6 步失败时会把本机服务日志尾部（CMake/引擎原始错误）一并打印并写入报告。** 报告在 `selfcheck-reports\`；失败现场在屏幕打印的系统临时目录 `twself-…` 中（不要把它和包内 `data\` 混淆），其中有 `first-service.log` / `second-service.log`。

| 现象 | 先检查什么 | 处理 |
| --- | --- | --- |
| `没有找到可用的 Python 3.10+` 或版本过旧 | 在命令行运行 `py -3 --version`、`python --version` | 安装/切换到 64 位 Python 3.10+；或先 `set "TRACEWEAVE_PYTHON=C:\Path\To\python.exe"`。 |
| `PATH 中找不到 ninja` 或 `clang` | 在当前终端运行 `where ninja`、`where clang` | 这里用的是**启动 SelfCheck.cmd 的同一个终端环境**，且 `adm-core-clang` 明确要求 `clang.exe` 在 PATH 中。先在当前终端执行你们平时启用 Clang20 + Ninja 的脚本/快捷方式，再运行 `SelfCheck.cmd`。包不加载 Visual Studio、不替你改 PATH；普通资源管理器双击看不到只在开发终端设置的环境变量。 |
| 启动报 `pilot.config.json` 无效 / “没有可用的本地源码根” | 看启动窗口打印的配置文件路径、`sourceRoots` JSON 语法及列出的缺失目录 | 修正 JSON（Windows 反斜杠写 `\\`）或删掉不存在/非目录的根；至少保留一个存在的可信源码根（默认 `sources`）。验证根目录存在且当前用户可读。 |
| 使用服务器本地路径时提示“未启用 sourcePath”或“不在允许的源码根目录白名单内” | 看启动窗口“本地源码路径白名单”实际打印的目录，与填写路径比较 | 确保启动器是新版 r6、路径在打印的根目录之下且真实存在；在 `pilot.config.json.sourceRoots`、`TRACEWEAVE_ALLOW_SOURCE_ROOTS` 或 `--allow-source-root` 加入正确根后重启。不要用包外的未知绝对路径绕过白名单。 |
| 第 4 步 `CMake configure failed` | 看失败下方打印的服务日志 `details` 字段，里面应有 `upstreamCode`、`exitCode`、`stderrTail`/`stdoutTail` | 根据真实 CMake 报错处理。正常情况下 `stdoutTail` 应显示 The C compiler identification is Clang（20.x）且生成器为 Ninja；如果再看到 `MSVC ... cl.exe`，说明自定义环境覆盖了 `CMAKE_C_COMPILER` 或 `clang` 指向异常，请检查 `where clang` 和 preset 环境变量。把报告中的实际预设、工具版本与日志尾部带回即可。 |
| CMake 报预设/版本 | 当前终端 `cmake --version`；样例要求 CMakePresets version 6，通常应 ≥ 3.25（你们的 CMake 4.1 满足）；确认没有自定义 `CMAKE_GENERATOR`/环境变量把它指向不兼容配置 | 使用你平时构建 ADM/同类工程的已初始化环境。不要改包内样例去掩盖错误；记录报告与日志。 |
| 自检卡在“第 4 步正在扫描”数分钟 | 看窗口或失败现场日志是否停在 `Detecting C compiler ABI info`，检查 `ninja --version`、`clang --version` 与失败现场日志 | 退出并用干净的 Clang20 + Ninja 开发终端重试；把报告（含日志尾部）带回。若日志明确指向其他工具，不要修改包内预设。 |
| `[失败] ... 依赖缺失`、模板文件不对 | 是否完整解压、杀毒软件是否隔离文件 | 重新解压整包；核对 `SHA256SUMS.txt`；不要只复制 `.cmd`。 |
| 端口/启动器提前退出 | 看 `twself-…\first-service.log`；是否同时开了多个启动窗口 | 关闭所有本包窗口后重试；服务默认 4320，被别的程序占用会自动换端口。 |
| 自检通过但浏览器打不开 | 看启动窗口打印的实际地址 | 手动复制 `http://127.0.0.1:<实际端口>/` 到 Edge/Chrome；不要用要求联网登录的代理页。 |

确认 Python 路径的备选写法（在同一个已初始化工具链的命令提示符里）：

```bat
set "TRACEWEAVE_PYTHON=C:\Path\To\Python\python.exe"
SelfCheck.cmd
```

若要在终端自己运行并按回车结束，可先 `set "TRACEWEAVE_NO_PAUSE=1"`。要直接观察服务日志，可在已初始化工具链的终端运行：

```bat
python -X utf8 tools\pilot_selfcheck.py
python -X utf8 tools\pilot_launcher.py --no-browser --port 4320
```

> 不要为了“跑通”修改需求 CSV、删样例或改预设绕过校验。若确实必须修改，请记录原因并把修改带回复核；那不再是原始验收结果。

## C. 手动走查（必须亲手做）

在已初始化的同一个终端运行 `Start-TraceWeave.cmd` 并按 `START-HERE.md` 操作样例，然后逐项勾选：

| # | 要看到什么 | 结果（通过/失败/备注） |
| --- | --- | --- |
| 1 | `SelfCheck.cmd` 结尾 `SELF-CHECK PASS`，报告文件写明预设 `adm-core-clang` 与 Clang/Ninja 版本 | |
| 2 | `Start-TraceWeave.cmd` 自动打开项目中心；页面初始为空（没有预置项目） | |
| 3 | 新建项目成功，选中后显示三步卡片 | |
| 4 | 上传 `cmake-adm.zip`、preset `adm-core-clang`，扫描就绪且摘要 `1/1、8、1、9`，生成器为 Ninja、编译器为 Clang | |
| 4a | 上传样例或真实源码后先点“读取工程信息”，能看到 CMakeLists/CMakePresets 识别结果和可选 preset；点选预设后出现解析到的生成器/配置信息，再开始扫描 | |
| 5 | 任意子集可保存；简化 `ID,Content`（TOP/HLR/LLR）校验通过，省略角色计数 0；四份旧样例保存成功、计数 `4/8/12/25`；至少一份的下限生效 | |
| 6 | 生成证据成功，摘要 `12 / 10 / 2 / 83.3% / 14 / 1` | |
| 7 | 点击“设为当前生效版本”后，顶部出现“打开旗舰追溯平台”并可打开 | |
| 8 | 覆盖与缺口工作台显示：LLR `10/12`、缺口 `2`、孤立引用 `1`、层间缺口 `1`、测试未采集；无单一质量总分 | |
| 9 | 下载审阅 ZIP 成功，可解压看到 manifest、模型、矩阵 CSV、HTML、README、SHA256SUMS | |
| 10 | 关闭启动窗口并重启后，项目/active 证据仍在 | |
| 11 | 若验证本地路径：把可信工程放在允许的根目录（或加进 `pilot.config.json`）填写服务器本地路径，能读取工程信息并开始扫描；越界路径被拒绝 | |

补充记录：每一步若有按钮无响应、文字乱码、排版溢出、下载被浏览器拦截、报错或明显卡顿，请写清步骤并截图/复制原文。内网真实浏览器结果以你这次手动记录为准。

## D. 带回复核的最小信息

1. 压缩包文件名和 SHA-256；
2. Windows 版本、CPU 架构、启动 SelfCheck 的终端里 `where clang` / `where ninja` / `where cmake` / `python --version` 的输出；自检报告已含探测到的工具版本与日志尾部；
3. `selfcheck-reports\selfcheck-*.txt`；如失败，一并带屏幕打印的 `twself-…` 失败现场（先确认不含你不愿外传的路径信息）；
4. 本页 C 表结果、任何报错原文/截图；
5. 真实项目下一步：不要先带完整敏感工程或需求。若要适配真实 preset，带一份脱敏的 preset 结构（可隐藏内网路径/用户名，仅保留字段关系）和最小非敏感源码/需求样张即可。

## E. 这份验收不证明什么

- 不能证明真实客户项目、真实 DOORS 接入或所有 CMake 工程可用；
- 不能证明需求正确、实现正确、测试充分、验证覆盖或适航符合性；
- 不是认证、签批、电子签名或不可抵赖存证；审阅包的 SHA-256 只保证包内字节自洽，整套哈希可被重算。
