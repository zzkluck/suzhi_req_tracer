# 试用包验收与排障（r8 · 默认内置自管理基线）

本页配合 `START-HERE.md` 与 `SELF-MANAGEMENT.md`。r8 的验收重点是：**包完整；默认只读自管理项目已随包种入；自检在只需 Python 的机器上全部通过；你能在浏览器里查看并复制它；审阅包脱敏、附带自报验证统计且可重复下载。** 旧 ADM 样例只作非默认 legacy 参考，不在默认验收门禁内。这不是真实项目验收、独立验证或产品认证。

## A. 先留档：包是否完整

在拿到压缩包的机器上记录：

- 压缩包文件名、字节数、SHA-256（`certutil -hashfile <压缩包> SHA256`）；包旁若带 `*.zip.sha256`，第一列应一致；
- 解压后的顶层目录名；解压路径是否含空格/中文；当前 Windows 用户是否有该目录写权限；
- 解压前后是否看到安全软件删除/隔离文件（尤其 `.cmd`、`tools\*.py`、`builtin\self_project\**`）；
- `MANIFEST.json` 中 `defaultContent` 应为 `builtin-self-management-baseline`，`builtinSelfBaseline.default=true`、`path="builtin/self_project"`，`certified=false`、`signed=false`；`sample.legacy=true`、`sample.default=false`。

## B. 自动自检（必须通过）

**在普通命令提示符或直接双击即可；默认 r8 自检不需要 CMake/Ninja/Clang 或任何开发终端。** 进入解压目录运行：

```bat
SelfCheck.cmd
```

成功标志：

- 结尾为 **`SELF-CHECK PASS`**，无 `[失败]`、`[异常]`；
- `selfcheck-reports\` 下生成新的 UTF-8 文本报告，写明 Python 版本、内置基线 `seedId`、验证报告 ID/哈希与结果。

自检 12 步自动核对（全部真实 HTTP；临时数据目录 `twself-…`，不改你的 `data\`）：

1. 解压文件 SHA-256 与 `SHA256SUMS.txt` 一致；`MANIFEST.json` 的 `files` 字节数/哈希与清单逐条一致；包声明非认证/未签名、默认内容为内置自管理基线、legacy ADM 非默认。
2. Python ≥ 3.10；包内平台运行时、`builtin/self_project/manifest.json`、项目中心与旗舰静态产物完整。**不要求/不调用 CMake、Ninja、Clang，不执行业务源码。**
3. 启动器只绑定 `127.0.0.1`；`/api/health` 正常；项目中心首页与 `/app.js` 可访问。
4. `GET /api/projects` 立即返回内置只读项目 `prj_builtin_self`（`builtin=true/readOnly=true/builtinKey=self`，列表首位）；详情中源码 `src_builtin_self=ready`、需求快照 `req_builtin_self=active` 且计数 **TOP 9 / HLR 31 / LLR 169 / links 200**、证据 `ev_builtin_self=ready` 且 `isActive=true`、`active` 指针与 `studioUrl` 正确。
5. 随包验证报告为 `passed`（全部用例 `passed`、failed/error/skipped=0）；模型 `verification.run.reportSha256` 与报告 `reportSha256`/`junitSha256`/`metadataSha256`/`sourceDigest`/`commit` 一致；`verification.summary.status=passed`、映射需求全部 passed、无 failed/pending；旗舰托管的 active 模型与证据模型一致。`trust=self-reported-ci-artifact`、`signatureVerified=false`。自检**不硬编码**具体通过用例数/需求通过数（随真实 CI 结果变化），但要求映射一致、无失败、无跳过。
6. 覆盖工作台：**实现覆盖**总需求 209 = TOP 9 / HLR 31 / LLR 169；LLR `annotated + gaps == 169`，`coveragePct` 按 half-up 1 位只由锚点数推导；gaps/annotated 视图一致。**自报验证**独立断言 overallStatus=passed、用例与需求计数自洽、逐需求 passed 仅限 linked+mapped 且映射测试全 passed、每行带自报信任字段；验证不改变实现覆盖数值。只读查询前后审计与内置制品不变。
7. 审阅包 ZIP：内部 `SHA256SUMS.txt` 全部一致、必需文件齐全、只读/非认证/未签名/未批准/非电子签名标志正确；`trace-model*.json` 的 `demo=false` 且 `codeContents` 均为空对象；`manifest.verification` 与 `manifest.statistics.verification` 一致（overallStatus=passed、trust/`signatureVerified=false`、reportSha256 同源）；`statistics.requirementsByLevel = HLR 31 / LLR 169 / TOP 9`；summary.html 无脚本并展示自报边界；重复下载字节一致且不改审计/制品。
8. `POST /api/projects/prj_builtin_self/copy` → 201：副本为新 `prj_…` ID、`builtin=false/readOnly=false/builtinKey=null`、独立 active 证据 ID；源码/需求/证据/报告全新 ID 与独立制品；报告哈希与自报信任边界保留；内置项目审计/制品/active 不变。
9. 内置项目 6 个写 API（源码导入、需求快照导入、证据构建、证据激活、需求快照激活、验证报告导入）全部返回 **HTTP 403 `BUILTIN_PROJECT_READONLY`**，`details={projectId:"prj_builtin_self",builtinKey:"self"}`；无新审计、无制品改动、详情与 active 不变。
10. 副本可写：提交一份简化两列 `ID,Content` 的 LLR 新需求快照返回 201、`staged`、计数 `0/0/2/0`；副本详情包含它，副本 active 证据不变；内置审计/制品不变。
11. 副本审阅包也可生成，manifest 验证统计与信任字段保留、重复字节一致、副本审计不变。
12. 停止并用同一数据目录重启：内置项目仍在列表首位且只读（写 API 仍 403）、需求/证据/报告/active/审计/制品与重启前一致（不重复种入）；覆盖与验证口径不变；副本及此前写入保留、active 不变、仍可继续写入新需求快照；正常收尾。

### 自检失败怎么排障

先看屏幕 `[失败]` 后面的原因。失败时保留临时现场 `twself-…` 并打印路径，其中有 `first-service.log` / `second-service.log`；报告写 `selfcheck-reports\`。

| 现象 | 先检查什么 | 处理 |
| --- | --- | --- |
| `没有找到可用的 Python 3.10+` / 版本过旧 | `py -3 --version`、`python --version` | 安装/切换 64 位 Python 3.10+；或 `set "TRACEWEAVE_PYTHON=C:\Path\To\python.exe"` 后重试。 |
| 缺少 `builtin/self_project/manifest.json` 或 `SHA256SUMS` 校验失败 | 是否完整解压？杀毒是否隔离？是否只复制了启动脚本？ | **重新完整解压 r8 包**；不要手工改 `builtin\self_project\` 或只复制 `.cmd`。 |
| 提示内置基线校验失败/未种入 | 查看报告/`twself-…` 日志中的 `BuiltinAssetError` 或警告；`builtin\self_project\manifest.json` 是否被改动 | 重新解压；内置资产必须与 `MANIFEST.json`/`SHA256SUMS.txt` 一致。若这是自建包，请重新生成内置基线后再打包。 |
| 写 API 没有得到 403 | 是否对 `prj_builtin_self` 操作；是否其实操作了副本 | 内置项目写操作按设计必须 403；需要写入请先复制。若内置可写，说明包或运行的不是 r8 后端，请停止使用并带回报告。 |
| 验证报告不是 passed / 映射不一致 | 报告中的 report ID、模型 `verification.run.reportSha256` 与实际 CI 结果 | 这不是可以“绕过”的自检错误：内置基线必须来自真实 CI 工件且内部一致。请重新生成并打包，不要手改工件或标签凑通过。 |
| `pilot.config.json` 无效 / 没有可用本地源码根 | 启动窗口打印的路径、JSON 语法、配置目录是否存在 | 只在你要手动导入自己的源码时需要；修正 JSON（反斜杠写 `\\`）或删掉不存在/非目录的根；默认自检不依赖它。 |
| 旧 ADM 样例导入报找不到 `cmake`/`ninja`/`clang` | 当前终端是否已初始化 CMake20/Ninja/Clang 环境 | 旧样例是可选 legacy 路径，不影响 r8 默认自检。请从平时构建 ADM 所用的**已初始化开发终端**启动后再手动导入；包不会加载 Visual Studio、不改 PATH。 |
| 端口/启动器提前退出 | `twself-…\first-service.log`；是否开了多个本包窗口 | 关闭重复窗口重试；首选 4320 被占用会自动换空闲端口。 |
| 自检通过但浏览器打不开 | 启动窗口打印的实际地址 | 手动复制 `http://127.0.0.1:<端口>/` 到 Edge/Chrome；不要用要求联网登录的代理页。 |

若要自己运行工具：`python -X utf8 tools\pilot_selfcheck.py`（默认自检）；`python -X utf8 tools\pilot_launcher.py --no-browser --port 4320`（观察服务日志时）。设置 `TRACEWEAVE_NO_PAUSE=1` 可避免批处理结尾暂停。

> 不要为了“跑通”修改 `builtin/self_project/`、包内需求/源码/报告或配置绕过校验。若确实必须修改，请记录原因并把修改带回复核；那不再是原始验收结果。

## C. 手动走查（必须亲手做）

启动 `Start-TraceWeave.cmd` 后按 `START-HERE.md` 操作，并逐项记录：

| # | 要看到什么 | 结果（通过/失败/备注） |
| --- | --- | --- |
| 1 | `SelfCheck.cmd` 在**未初始化工具链**的普通终端也能结尾 `SELF-CHECK PASS`；报告写明 Python、seedId、报告哈希与自报边界 | |
| 2 | `Start-TraceWeave.cmd` 自动打开项目中心；初始列表首位是内置只读自管理项目 `prj_builtin_self`，不是 ADM 演示项目 | |
| 3 | 内置项目详情可见需求/源码/证据与验证结果；界面固定标明“自报，未验证签发者”，非 passed 不以绿色“通过”显示 | |
| 4 | 覆盖与缺口工作台把实现标注覆盖（总需求 209、TOP 9/HLR 31/LLR 169、LLR 已锚定/缺口/覆盖率）与验证口径（passed/failed/error/skipped/pending/unmapped/未采集等）分开显示；不显示单一质量总分 | |
| 5 | 内置项目没有可用写按钮；若通过接口尝试写应得到 403 `BUILTIN_PROJECT_READONLY` 的友好提示，不提供重试写入 | |
| 6 | 下载审阅质量包 ZIP 成功，可看到 manifest、模型、矩阵 CSV、HTML、README、SHA256SUMS；manifest 含 verification 统计；`codeContents` 已清空；提示只读/非认证/未签批/非电子签名 | |
| 7 | 将内置项目复制为可写项目成功（新名称/副本）；副本可正常打开、可写入（如导入简化 `ID,Content` 需求快照） | |
| 8 | 副本写入/激活不影响内置项目；重启服务后内置项目与副本、副本写入及 active 状态仍在 | |
| 9 | 可选 legacy：若手动试旧 ADM 样例，另记工具链版本、预设 `adm-core-clang`、计数 `4/8/12/25` 与证据摘要 `12/10/2/83.3%/14/1`；明确这是 legacy，不代表 r8 默认验收 | |

补充记录：任何按钮无响应、文字乱码、排版溢出、下载被拦截、报错或明显卡顿，请写清步骤并截图/复制原文。

## D. 带回复核的最小信息

1. 压缩包文件名和 SHA-256；
2. Windows 版本/架构、`python --version`（默认路径无需 CMake/Clang 版本；若试了 legacy 再附 `where cmake`/`where ninja`/`where clang` 输出）；
3. `selfcheck-reports\selfcheck-*.txt`；如失败，一并带屏幕打印的 `twself-…` 现场与日志（先确认不含你不愿外传的路径信息）；
4. 本页 C 表结果、任何报错原文/截图；
5. 真实项目下一步：不要先带完整敏感工程或需求；用脱敏/合成的小样张验证 preset 与需求格式即可。

## E. 这份验收不证明什么

- 不证明真实客户项目、真实 DOORS 接入或所有 CMake 工程可用；
- 不证明 CI 工件签发者身份、测试充分性、需求正确、实现正确、独立验证完成或适航符合性；
- 不是认证、签批、电子签名或不可抵赖存证；自报 CI 结果的 `trust`/`signatureVerified=false` 是固定边界；
- `@satisfies` 标注覆盖与自报 `@verifies` 验证口径都不等于需求质量；70% 是目标上限参考，不是承诺或资格信用；
- 审阅包 SHA-256 只保证包内字节自洽与内部清单一致，整套哈希可被重算；不是来源真实性证明。
