# TraceWeave 内网试用包 r8 · 从这里开始

这是一份给 Windows 内网电脑准备的 **TraceWeave 0.2.0-alpha 本地试用包（r8）**。  
r8 的默认内容是**随包内置的只读自管理项目**：TraceWeave 用自己真实的需求基线、源码标注和自报 CI 验证结果来展示自己。旧 ADM 合成样例只保留为非默认的 **legacy 参考**，不再是默认项目，也不是默认自检路径。**真实项目的数据准备仍放在后续阶段，不要在内网试用包里直接放未脱敏的真实需求或源码。**

> 一句话边界：这是本地单机、单人的只读证据核对与追溯工具；不是正式发布、未认证、未签批、不能替代需求评审或适航符合性工作。覆盖率只表示有没有 `@satisfies` 代码标注线索；验证结果是自报 CI 工件，平台未验证签发者，不代表独立验证或测试充分性。

## r8 改了什么

- **默认内容全面换成自管理基线**：`builtin/self_project/` 随包内置，服务启动时校验并自动种入固定 ID 的只读项目 `prj_builtin_self`（需求快照 TOP 9 / HLR 31 / LLR 169 / links 200，源码/需求/证据/自报 CI 验证报告均就绪，证据已激活）。旧默认内容（ADM 演示项目、默认演示模型/入口/文案）不再作为默认。
- **默认只需要 Python**：默认自检、项目中心、覆盖与审阅包都只用 Python 3.10+ 标准库，不需要 CMake、Ninja 或 Clang，也不会执行任何业务源码。只有你**手动**去导入旧 ADM 样例时，才需要自己已初始化好的 CMake + Ninja + Clang 环境。
- **只读 + 复制**：内置项目由服务端强制只读（所有写 API 返回 403 `BUILTIN_PROJECT_READONLY`）；点“复制为可写项目”（`POST /api/projects/prj_builtin_self/copy`）会得到独立可写副本，随便改都不影响内置项目，内置基线升级也不会覆盖你的副本。
- **两个口径分开看**：实现覆盖只看 `@satisfies` 代码锚点；验证结果只看真实 CI passed 的 `@verifies` 映射，并固定标明“自报，未验证签发者”。测试通过不会混进标注覆盖率。
- **缺口如实展示**：70% 是目标，不是保证。详见 `SELF-MANAGEMENT.md` 与项目内展示/仓库 `docs/self/GAP-REGISTER.md`。

更详细的默认基线、只读规则、`@satisfies`/`@verifies`/CI 信任边界、70% 目标与真实缺口、如何重建，见随包 **`SELF-MANAGEMENT.md`**。

## 1. 包里有什么

| 路径 | 用途 |
| --- | --- |
| `Start-TraceWeave.cmd` | **日常启动**：在本机启动服务并打开项目中心；默认列出内置只读自管理项目。 |
| `SelfCheck.cmd` | **先跑这个**：用全新临时数据目录验证 r8 默认自管理链路（完整性 → 种入 → 自报验证/覆盖 → 审阅包 → 复制 → 只读 → 副本可写 → 重启保留）。 |
| `builtin\self_project\` | 随包内置的只读自管理基线资产（`manifest.json` 逐文件哈希清单）；由启动器交给服务校验种入，**不要手动修改**。 |
| `SELF-MANAGEMENT.md` | 默认自管理基线、只读/复制、实现与验证两种口径、自报信任边界、70% 目标与真实缺口、旧 ADM legacy 说明、重建方法。 |
| `samples\adm\` | **非默认 legacy 参考**：旧 ADM 合成样例源码包 `cmake-adm.zip` 与四份旧格式需求 CSV；默认自检不运行它。详见 `samples\README.md`。 |
| `REQUIREMENTS-GUIDE.md` | 以后人工整理真实需求（简化临时模式：可选 CSV、`ID,Content`）或旧 DOORS 格式时看的填表指南。 |
| `VERIFY.md` | 自检验收表、手动走查、排障与需带回的信息。 |
| `app\` | 程序本体（本机服务、项目中心、旗舰页面等）；由启动脚本调用，不需要手动打开。 |
| `pilot.config.json`、`sources\` | 本地源码路径白名单及默认允许的源码根目录；`sourcePath` 默认启用，只影响你手动导入可信本地源码。 |
| `data\` | 第一次启动后才会创建；你的项目、副本、证据和审计保存在这里。升级或重装前可先备份。 |
| `MANIFEST.json`、`SHA256SUMS.txt` | 包内版本、文件清单和校验值；默认内容/内置基线/legacy 样例声明。 |

包内基线和样例都是合成或自管理演示/自报数据；本工具不调用外部模型、不上传数据、不访问互联网。

## 2. 运行前确认

- Windows 10/11（64 位）；
- **Python 3.10 或更高版本**（仅标准库，不需要 `pip install`）；
- 现代浏览器（Edge/Chrome 等）用于界面；不需要 Node、npm 或 Git；
- **默认自管理路径不需要 CMake/Ninja/Clang**。只有你手动导入旧 ADM 样例或自己的真实 CMake 工程时，才需要在已初始化的开发终端里准备它们。

启动脚本只负责找 Python 和运行本工具，**不会调用 `vcvars`、`vswhere` 或更改你的编译器环境/PATH**。若 Python 不在默认位置，可先执行 `set "TRACEWEAVE_PYTHON=C:\Path\To\python.exe"`。

## 3. 第一次使用：先自检

1. 把整个压缩包解压到一个**可写目录**，例如 `D:\TraceWeave\`。不要只复制启动脚本；不要放在 `C:\Program Files` 或只读网络共享里。
2. 进入解压目录（普通命令提示符即可；不需要工具链终端），运行 **`SelfCheck.cmd`**（或在已配置好环境时直接双击）。窗口会依次显示 `[进行]`、`[通过]`。
3. 看到结尾 **`SELF-CHECK PASS`** 才表示自动验收通过。窗口会停留，按任意键关闭。报告保存在 `selfcheck-reports\selfcheck-日期时间.txt`；失败时报告会带本机服务日志尾部，请把报告与失败现场一起带回。
4. r8 自检预期核对（全部走真实 HTTP，不需要 CMake/Clang）：
   - 包内文件 SHA-256 与 `MANIFEST.json`/`SHA256SUMS.txt` 一致；默认内容为内置只读自管理基线；
   - 服务仅在 `127.0.0.1` 可用，项目中心可访问；
   - `GET /api/projects` 立刻出现 `prj_builtin_self`（`builtin=true/readOnly=true/builtinKey=self`），详情中源码 ready、需求快照 active 且计数 **TOP 9 / HLR 31 / LLR 169 / links 200**、证据 ready 且激活；
   - 随包验证报告为 **passed**（全部用例 passed、无 failed/error/skipped），模型 `verification.run.reportSha256` 与报告一致，`trust=self-reported-ci-artifact`、`signatureVerified=false`；具体用例/通过需求数以包内真实 CI 结果为准，自检只断言无失败且映射一致；
   - 覆盖工作台的**实现覆盖口径**（只由 `@satisfies` 锚点推导）与**独立验证口径**分别核对，验证不改变 `covered/gaps/coveragePct`；
   - 审阅包 ZIP 的 `manifest.statistics.verification` 与 `manifest.verification` 一致、两模型 `codeContents` 已清空、重复下载字节一致，下载不改审计；
   - `POST .../copy` 得到 201 可写副本；内置项目 6 个写 API 全部 403 `BUILTIN_PROJECT_READONLY` 且无审计/制品变化；副本可正常写入需求快照；
   - 停止后用同一数据目录重启：内置项目/副本/active 指针保留，内置仍只读、副本仍可写。

自检使用系统临时目录下的独立数据目录（`twself-…`），不会改动以后创建的 `data\` 项目；成功时保留报告并清掉临时数据，失败保留临时现场并打印路径。

## 4. 启动并查看默认自管理项目

运行 **`Start-TraceWeave.cmd`**。等待窗口出现“已就绪”，浏览器自动打开项目中心（通常 `http://127.0.0.1:4320/`；端口被占用时自动换空闲本机端口，以窗口为准）。启动窗口会显示 Python 版本、内置只读自管理项目提示，以及当前终端**可选**发现的 CMake/Ninja/Clang（仅手动 legacy 导入会用到，缺失不影响默认路径）。

**使用期间不要关闭启动窗口。** 关闭窗口或按 `Ctrl+C` 停止服务。下次启动，之前的项目和副本还在。

1. **看内置项目**：项目中心列表首位是内置只读自管理项目（`prj_builtin_self`）。它没有可用的写按钮；可直接打开详情、查看需求/源码/覆盖、下载模型与审阅包。界面固定显示“自报，未验证签发者”等边界提示，非 passed 状态不会显示成绿色“通过”。
2. **看覆盖与验证**：在就绪证据卡下打开「覆盖与缺口 · 多口径工作台」，确认实现标注覆盖（总需求 209 = TOP 9 / HLR 31 / LLR 169；LLR 已锚定/声明缺口/`coveragePct`）与验证口径（passed 需求、用例计数、failed/error/skipped/pending/unmapped 等）分开显示；不要把标注覆盖当成验证通过率，也不要把自报 passed 当成认证。
3. **看审阅包**：在证据卡「审阅与交付」下载审阅质量包 ZIP；应包含 `manifest.json`、`trace-model.json`、`trace-model.extended.json`、`hierarchy-overlay.json`、`traceability-matrix.csv`、`summary.html`、`README.txt`、`SHA256SUMS.txt`。manifest 的 `verification`/`statistics.verification` 含自报验证统计与信任字段；默认清空 `codeContents` 源码正文，但仍含需求标题/正文、源码路径等，分享前按单位数据分类要求处理。只读、非认证、未签批、未电子签名。
4. **复制为可写项目**：点击内置项目的复制入口（或接口 `POST /api/projects/prj_builtin_self/copy`，可带 `{"name": "我的副本"}`），得到新的普通项目（`builtin=false/readOnly=false`）。在副本里可按常规步骤导入需求快照、构建证据、激活、查看或继续审阅；副本的写入、激活变化不会影响内置项目。内置项目本身永远不可直接修改，若界面/接口仍尝试写入应返回 403 `BUILTIN_PROJECT_READONLY`。
5. **尝试写保护（可选，接口级）**：对内置项目调用 `source-imports`、`requirement-snapshots`、`evidence-builds`、激活或 `verification-reports` 应得到 403 与只读提示；复制（`copy`）与只读 GET 仍可用。自检已自动覆盖。
6. **停止并确认保留**：关闭启动窗口或 `Ctrl+C`。再次运行 `Start-TraceWeave.cmd`，内置项目、你创建的副本、副本的 active 证据与审阅包仍可用；内置仍只读。备份数据时先停止服务，再复制整个 `data\` 文件夹。

## 5. 旧 ADM 合成样例（非默认 legacy，可选）

旧 ADM 样例保留在 `samples\adm\`，用于旧格式/旧导入链路的参考与回归对照，**不是 r8 默认内容，默认自检不运行它**。只有在你想手动试旧样例时：

- 请在已经能使用 CMake + Ninja + Clang 的终端启动 `Start-TraceWeave.cmd`（启动器不替你加载 VS 或改 PATH）；
- 在项目中心新建一个普通项目，按 `samples\README.md` 上传 `samples\adm\cmake-adm.zip`，预设选打包副本派生出的 `adm-core-clang`（继承原 `adm-core`，仅显式指定编译器 `clang`，仍为 Ninja）；
- 需求 CSV 可只用简化两列 `ID,Content`（至少一份），也可四份全传旧格式样例；旧样例四份全传时计数 `4 / 8 / 12 / 25`，证据摘要 `12 / 10 / 2 / 83.3% / 14 / 1`；
- 这些数字只是旧合成样例的兼容预期，不是自管理基线的验收值，也不代表真实项目、验证通过或认证；更多见 `samples\README.md` 与 `REQUIREMENTS-GUIDE.md`。

## 6. 把结果带回来

请记录 `VERIFY.md` 要求的结果：解压路径、Windows/Python 版本（以及你实际用到的浏览器）、自检是否全部通过、手动走查每一步是否通过、任何报错原文或截图，以及生成的 `selfcheck-reports\selfcheck-*.txt`。若你另外试了旧 ADM 样例，请单独注明这是 legacy 手动导入，并附当时的工具链版本/结果，不要与 r8 默认自检混在一起。

真实项目下一阶段再做：真实工程有自己的 `CMakePresets.json`、真实需求可能来自 DOORS 或人工整理；请先用脱敏/合成的最小样张确认导入器能识别你们的 preset 结构与需求格式，再考虑真实项目。

## 7. 先说清楚的限制

- **本地单机单人**：没有登录、认证、RBAC、TLS、加密传输或防篡改外部存证；启动器强制只监听 `127.0.0.1`，不要把端口转发或共享给多人/其他电脑。
- **自报验证 ≠ 独立验证**：CI 工件只做格式/哈希/源码摘要一致性校验；平台未验证签发者、签名或 CI 运行真实性。`@satisfies` 是开发声明线索，不是需求正确、实现正确或验证通过的证明。
- **70% 是目标上限参考**：基线正常 Python 119/169 = 70.41% 是目标口径上限；实际通过比例取决于真实标注与 CI 结果，未覆盖/未映射/失败/跳过/缺失/未接入会如实拉低并在项目与审阅包中展示。
- **不是生产平台**：无团队协作、多用户权限、增量构建、删除/回收站/保留策略；不要直接用于正式交付或作为适航/认证证据。
- **手动导入真实源码会执行项目自己的 CMake 配置脚本**（不是安全沙箱）；只对可信内网源码运行。默认自检不导入真实源码、不执行项目代码。
- 缺口与待验证债务的权威说明见仓库 `docs/self/GAP-REGISTER.md` 与 `docs/self/TRACEABILITY.md`；本包 `SELF-MANAGEMENT.md` 给出摘要，随包内置项目展示其生成时快照。
