# SSY TraceWeave · 项目中心（platform/console）

零依赖静态 SPA，由平台服务在 `/` 提供。它把「真实输入平台」的三步流水线做成可操作的中文界面：

1. **输入源码（先只读预检，再提交扫描）**：上传 `.zip / .tar.gz / .tgz / .tar` 归档（浏览器读取为 base64）或填写服务器允许根目录内的本地路径；可传 CMake preset、多配置选择（`configName`，可选）与显示名。先点击步骤卡片内的「读取工程信息」（读取成功后按钮显示「重新读取」）调用只读 `POST /api/projects/{pid}/source-inspections`（不带 `preset`，不执行 CMake、不创建源码版本）：展示是否找到 `CMakeLists.txt`、`CMakePresets.json` 版本与错误；发现到的可见 configure presets 作为可点击选项列出（name/显示名、generator、buildType、架构/工具集、描述；单个预设解析失败时该项禁用并显示原因）。点选某个 preset 后自动填入 `#source-preset` 并再次 POST（带该 `preset`），展示真实 generator 与候选 configurations；多配置生成器（如 Visual Studio、Xcode、Ninja Multi-Config）需从候选按钮点选或手动填写 `#source-config-name`（即 `configName`），多配置工程留空不会自动猜测，单配置生成器可留空。更换归档、编辑服务器路径、切换输入标签页或切换项目会立即清除过期预检结果、候选与已选字段。确认后点击「开始扫描源码」提交真实 CMake configure 与扫描任务，界面轮询任务进度并展示扫描摘要。
2. **导入需求快照（可选 CSV，至少一份）**：四份 CSV 均可选：顶层 TOP、高级 HLR、低级 LLR 支持简化两列 UTF-8 CSV `ID,Content`（BOM 可选、首行表头、RFC 4180 引号/逗号/字段内换行，ID 非空且唯一、Content 非空），同时兼容旧 DOORS 九列快照；追溯链接可选，提供时保持 `doors-trace-links-v1` 的 `SourceID,TargetID,Relation`，不参与简化两列。省略角色 `counts=0` 且不合成需求行；省略 links 不生成追溯边；省略 LLR 仍可生成证据，但 LLR 覆盖/缺口等统计只按真实输入如实呈现（0 条 LLR 不等于“无缺口”或验证通过）。界面只为已选角色读取并提交 `files`；只保存与结构校验，**保存校验不等于批准或验证通过**，不写回 DOORS、不自动批准，也不会自动成为当前证据。
3. **生成并激活证据模型**：选择就绪源码版本与需求快照构建追溯模型，查看覆盖率、缺口与分层统计；由人工「设为当前生效版本」，顶部随即出现 **打开旗舰追溯平台 →**（`href = active.studioUrl`，新标签 + `rel="noopener"`）。
4. **审阅与交付（R6）**：每张 `ready` 证据卡底部提供「审阅与交付」块与 `<a download>` **「下载审阅质量包 ZIP」**（GET `/api/projects/{pid}/evidence-revisions/{eid}/review-package`）；≥2 个 ready 时每卡有「对比基线版本（可选）」下拉（排除自身；选另一 ready 时 href 追加 `?compareTo=<旧版本id>`；不选不含差异）；明示只读分析证据包、默认移除源代码正文 `codeContents`、非认证/未签批/非电子签名/不写回、包含脱敏模型/矩阵 CSV/自包含离线 HTML/`SHA256SUMS.txt` 及可选 `baseline-diff.json`。非 ready（failed 等）卡片仅显示禁用按钮（无 href）。详见 [REVIEW-PACKAGE.md](../docs/REVIEW-PACKAGE.md)。

5. **覆盖与缺口多口径只读工作台（调研 R4）**：每张就绪证据下提供独立只读面板，固定声明「标注覆盖≠验证通过；只读分析，不是适航批准」。摘要卡分开显示 LLR 标注覆盖（`3/4 · 75.0%` 仅指有效 `@satisfies` 锚点）、声明缺口、孤立引用（非需求行、不计入覆盖）、有效锚点/全部标注、层间缺口（base-only 显示未提供层间数据，不显示 0 缺口）、测试/执行证据（未采集/不适用，不伪装通过率）；不提供单一质量分/合规率。视图标签全部/已标注/声明缺口/孤立引用/层间缺口，搜索（ID/标题/正文）、层级、翻页、证据版本选择都调用真实 `GET /api/projects/{pid}/evidence-revisions/{eid}/coverage` 做服务端过滤分页；孤立引用与层间缺口为独立面板，不混入需求表；锚点可展开下钻文件/符号/证据；加载/空/错误可重试；所有模型文本经 `textContent`（`esc`）安全渲染。契约见 [COVERAGE.md](../docs/COVERAGE.md)、预览 [preview-console-coverage.png](../docs/preview-console-coverage.png)。

界面为 Quiet Precision 浅色风格：桌面两栏（左侧 284px 项目列表 + 右侧工作区），≤900px 堆叠为单栏，390px 无横向溢出；系统字体与内联 SVG，无 CDN、无远程字体/图片、无构建链。

## 文件

| 文件 | 说明 |
| --- | --- |
| `index.html` | 语义化页面骨架：顶栏、项目侧栏、空状态、三步卡片（含步骤 1 工程信息预检按钮/结果面板的局部样式）、新建项目对话框、toast 区域 |
| `styles.css` | 设计令牌、组件、响应式与 `prefers-reduced-motion` |
| `app.js` | 原生 ES2020 单文件应用：hash 路由、API 层、状态渲染、900ms 任务轮询、焦点/可访问性处理、步骤 1 工程信息只读预检与多配置选择、只读版本差异工作台、「审阅与交付」审阅质量包下载与可选对比基线、覆盖与缺口多口径只读工作台（服务端过滤/分页/错误重试） |
| `tests/mock_server.py` | 仅用 Python 标准库的内存 Mock 服务，覆盖既有导入/需求/证据契约并静态服务本目录（仍为旧版四份必填需求与宽松列数校验，未实现简化子集/只读预检端点，见「已知边界」） |
| `tests/ui_check.mjs` | Playwright 真实浏览器端到端检查（172 项断言，含只读差异、审阅与交付/审阅质量包、覆盖与缺口工作台） |
| `tests/artifacts/` | 最近一次运行的报告 JSON 与桌面/移动端整页截图（由测试生成） |
| `../../docs/preview-console-empty.png` | 空状态 1280×900 预览（测试真实截图） |
| `../../docs/preview-console-project-ready.png` | 已激活项目 1280×900 预览（测试真实截图） |
| `../../docs/preview-console-coverage.png` | 覆盖与缺口多口径只读工作台预览（mock 真实截图，874×1015） |

## 运行

```bash
# 1) 仅前端 + mock（无需任何依赖安装）
python3 platform/console/tests/mock_server.py --port 8787
# 浏览器打开 http://127.0.0.1:8787/  —— 空环境启动，不会预置演示项目

# 2) 对接真实后端（由 lead 集成时执行；console 目录可显式指定）
python3 -m traceweave_platform serve --port 4320 \
  --data-dir .local/platform-data \
  --console-dir platform/console \
  --studio-dist studio/dist \
  --allow-source-root /path/to/allowed/source/root
# 打开 http://127.0.0.1:4320/
```

真实后端按契约在 `/`、`/console/` 提供本目录，映射 `/styles.css`、`/app.js`；`/studio/{pid}/index.html` 由后端静态服务并注入当前生效证据模型。SPA 使用 **hash 路由** `#/projects/{id}`，不依赖服务端 rewrite。

### 浏览器端到端检查

```bash
node platform/console/tests/ui_check.mjs
```

脚本自动：用 `python3` 以随机端口启动 `mock_server.py` → 通过主工作区 `studio/node_modules/playwright-core` 与缓存 Chromium 打开页面 → 执行完整流程 → 关闭进程。可用环境变量覆盖 `PLAYWRIGHT_CORE`、`CHROMIUM_PATH`、`PYTHON_BIN`。运行结束打印 `UI_CHECK_RESULT PASS passed=172 failed=0 total=172`，报告写入 `tests/artifacts/ui-check-report.json`。

最近一次结果（2026-12-22，macOS arm64 / Node v24.13.0 / playwright-core 1.66.0 / Chromium headless shell 1208）：

- **覆盖工作台 R4 之前的历史结果：117 / 117 断言通过**，覆盖：原 103 项（空状态、新建项目（空名称/非法正则/重名 409）、刷新保留选中、源码归档上传（真实 base64 + 大小/哈希校验）与服务器路径两种模式、任务 queued→running→ready 进度、失败任务错误与建议、需求快照缺文件/表头/坏行 422 错误定位、成功快照计数与哈希、证据构建进度、覆盖率与分层统计、模型下载链接、激活 503 失败横幅 + 重试、激活成功、CTA `href/target/rel` 与新标签打开、刷新后保持、第二项目隔离与切换、1280/390 无横向溢出、移动端按钮高度、表单标签、reduced-motion、标签页方向键）以及新增 14 项只读差异检查：单就绪版本提示「需要两个版本」且无比较按钮、第二快照构建就绪后出现双版本选择器（默认 active→另一 ready）、只读/机器候选边界文案、摘要（修改 1 / 总变化 1 / 候选 2）、修改需求 ID/字段/旧值 old/新值 new 完整显示、两条候选均「未确认」且无 invalid/批准按钮、层次链接与代码位置规则及 trigger 字段、同版本零差异、查看差异不改 active/审计。
- 差异 UI 说明：每个证据卡片下方是「版本差异 · 基线对比」只读工作台；`GET /api/projects/{pid}/evidence-revisions/{from}/diff/{to}` 的 `summary` 以网格显示（新增/删除/修改需求、链接、代码位置、`totalChanges` 与单独高亮的 `suspectCandidateCount`），`requirements.changed` 用可展开行并排显示 `changes[field].old/new`；`suspectCandidates.items` 每条以「未确认 · 机器候选」展示规则、关系端点（层次链接 `upstreamId --relation--> downstreamId` 或代码位置 `requirementId → file · symbol（tag）`）和全部 `triggers`（side/changedArtifactId/changedFields）。没有写回/确认/拒绝操作；页面文案明示「不是 invalid、不计入总变化、不改变当前生效版本」。
- **最新 UI 检查（合并安全加固、R6 与覆盖工作台 R4 后）：172 / 172 断言通过**，新增 37 项覆盖与缺口工作台检查：固定免责声明与无单一质量分；独立口径卡（标注覆盖 3/4·75.0% 不代表验证通过、声明缺口 1、孤立引用 1 非需求行不计覆盖、有效锚点 4/5、层间缺口 1 不改变 LLR 覆盖、测试未采集/不适用不伪装通过率）；完整摘要与只读控件（无激活/保存/处置按钮）；五视图标签和 all 选中；就绪双版本证据选择默认 active；服务端分页第 1 页 5 条（TOP2+HLR3）/下一页 4 条 LLR（offset=5、limit=5、上一页可用/下一页禁用）；已标注 LLR 行锚点可展开下钻文件/符号/证据，缺口行 `声明缺口`/`no-code-anchor` 无锚点；已标注视图 3 条、声明缺口视图 1 条 MOCK-LLR-004；level=HLR 3 条/LLR 4 条且摘要不变；清空条件恢复；中文标题搜索「高度解算」返回 MOCK-LLR-002、大小写不敏感去空白回车提交、无结果空状态保留摘要；孤立引用独立面板（MOCK-LLR-099、文件:行、符号、原始证据、非需求行、不计入覆盖/缺口/总需求数），不产生需求行/分页，搜索筛选及空态保留摘要；层间缺口独立面板（MOCK-HLR-003 missing-downstream/no-downstream-trace-link/缺少下游追溯链接/不改变 LLR coveragePct）不混入需求表；切换证据版本重新请求新 revision 并重置分页；coverage 503 时显示错误 code/HTTP/消息与重试、不显示陈旧行，重试恢复；恶意需求标题原样纯文本显示（无 img/script 节点、无脚本执行）；读取/切换不改 active/审计/证据状态；mock coverage 端点 400 非法 view 与 v1 schema/五口径 summary 校验。仍保持 console 非预期错误 0、pageerror 0、外部请求 0。
- **R6 阶段历史结果：135 / 135 断言通过**，新增 18 项审阅与交付检查：单就绪版本显示「审阅与交付」/下载链接（href 仅当前端点，无 `compareTo`）/下载属性/边界文案（只读分析证据包、默认移除源代码正文、`codeContents`、非认证、未签批、非电子签名、不写回、追踪矩阵 CSV、自包含离线摘要 HTML、`SHA256SUMS.txt`）、仅一个就绪无基线选择器及说明、mock ZIP 返回 `attachment` + `application/zip` + PK 魔数；两个就绪版本各有选择器且选项排除自身（首项「不对比」）、默认无 query、选择另一 ready 后当前卡 href 编码 `compareTo` 且提示更新、另一卡不变、反向选择同样排除自身、选择回“不对比”恢复无 query、读取/选择不改 active/审计/证据状态；失败证据卡仅显示禁用的「下载审阅质量包 ZIP」按钮（无 href、无选择器）并说明仅 ready 可生成。仍保持 console 非预期错误 0、pageerror 0、外部请求 0。
- 浏览器 **非预期 console error = 0**、未捕获 pageerror = 0、外部网络请求 = 0。负向用例故意触发的 400/409/422/503 会被 Chromium 记为资源加载日志，报告单独统计为 `expectedHttpFailureLogs`，不计入非预期错误。
- 另做了一次**真实后端全链路联调**（本地临时拼装 backend `c95b08c` + ingestion `da676b2` + 本 console，非提交脚本，真实 Chromium）：真实 CMake 工程 `examples/cmake-adm` 以 preset `adm-core` 扫描就绪（纳入目标 1/1、翻译单元 8、头文件 1、生成器 Ninja、CMake 4.3.3）；真实 ADM 四份 DOORS CSV 校验保存成功（TOP 4 / HLR 8 / LLR 12 / 链接 25）；证据构建就绪，界面显示 `12 / 10 / 2 / 83.3% / 14 / 1 / 15 / 1` 与分层 `top 4 / high 8 / low 12 / links 25 / traceGaps 1 / issues 0`；激活成功，CTA `href=/studio/{pid}/index.html`；console 错误 0、pageerror 0、外部请求 0。该联调暴露并修复了前端 `file.text()` 吞掉 DOORS CSV UTF-8 BOM 的问题（现保留 BOM），后端 `sources` 字段兼容问题已在 backend 最终提交修复。
- **integration 最终真实服务验收（2026-12-22）**：脚本 `platform/tests/e2e/browser_acceptance.mjs` 对真后端（`/tmp` 新 data-dir）+ 真 `studio/dist` 运行 **67/67** 通过：控制台空环境通过 UI 新建项目并持久化、真实三项目列表、选中 `ADM Real Input Acceptance` 后详情显示 `83.3%` / `10 / 12`、CTA `href=/studio/{pid}/index.html`、第二 ADM 快照与真实差异工作台渲染 `总变化 1 条` / `疑似候选 3 条`、`SSY-LLR-003` 旧/新正文与 3 条未确认候选；另验证真实旗舰 `demo:false` 动态语义：ADM 页头/总览显示真实基线 `FLIGHT-ACCEPTANCE-A` 与当前项目快照（无合成标签），ACME 项目点击「追溯工作台」动态默认 `ACME-SRS-001` 显示真实需求/源码 `acme_next` 且五视图正常（含 ACME 截图 `platform/docs/preview-e2e-flagship-acme*.png`）；console error 0、pageerror 0、外部请求 0。截图见 `platform/docs/preview-e2e-console.png` 等，报告见 `platform/tests/e2e/artifacts/browser-acceptance-report.json`。

## API 契约假设（与 platform-backend 对齐）

- `GET /api/projects` → `{projects:[{id,name,description,updatedAt,activeSummary?}]}`；`POST /api/projects` `{name,description?,idPattern?}` → 201 `{project}`；重名 409。
- `GET /api/projects/{pid}` → `ProjectDetail`：`project`、`sourceRevisions`、`requirementSnapshots`、`evidenceRevisions`、`active`、`jobs`、`audit`。所有列表按创建时间倒序展示（前端自行排序，不依赖顺序）。
- `GET /api/jobs/{jid}` → Job；`status` 为 `queued|running|succeeded|failed`，`error` 兼容字符串或 `{code,message,details?}`。
- `POST /api/projects/{pid}/source-inspections`：**只读静态预检**，不执行 CMake、不持久化源码版本、不写审计。body 与源码提交同源选择：恰好提供 `sourcePath`（服务器允许根目录内的源码目录）或 `archiveBase64`+`archiveFilename`；额外可选 `preset`（指定要解析的 configure preset）→ 200 `{inspection}`。`inspection` 字段：`origin`（`archive|source_path`）、`filename`、`unwrappedTopDirectory`（自动去一层包装目录时返回原顶层目录名，否则 `null`）、`hasCMakeLists`、`cmakeListsPath`、`cmakeMinimumRequired`、`presetFile:{present,version}`、`presetError`、`presets:[{name,displayName,description,generator,buildType,architecture,toolset,inherits,error?}]`、`preset`（未选时为 `null`，选中时为该预设摘要）、`generator`、`generatorMultiConfig`、`configurations`、`configurationsSource`、`defaultConfiguration`、`requiresConfigurationSelection`、`buildType`、`availablePresetNames`。不带 `preset`：仅返回静态候选 `presets`（隐藏预设不列出；单个解析失败的预设带 `error`），不解析生成器/配置；带指定 `preset`：额外解析该预设的真实 `generator`、是否多配置、候选 `configurations` 及 `configurationsSource`（`preset-cache` 来自预设 `CMAKE_CONFIGURATION_TYPES`、`generator-default` 来自生成器默认候选、`single-config` 来自单配置构建类型、`unknown|unselected` 为无法推断/未选择）。`requiresConfigurationSelection` 在多配置生成器且候选多于一个时为 `true`；前端不自动回填配置，由用户点击候选或手动填写 `configName`。预检失败（归档/路径非法、预设不存在或非法等）返回统一错误信封，前端用 `source` 错误横幅展示并可重试同一阶段请求。
- `POST /api/projects/{pid}/source-imports`：JSON 恰好提供 `sourcePath` 或 `archiveBase64`+`archiveFilename`，可选 `preset`、`configName`、`displayName` → 202 `{sourceRevision,job}`。浏览器端归档上限 24 MiB（请求体 32 MiB 限制内），更大请用服务器路径。`configName` 为多配置生成器的可选配置名（如 `Debug`、`RelWithDebInfo`），对上传归档与服务器本地路径两种源码输入方式均生效；前端对输入做 `trim()`，非空时才随 payload 提交。多配置工程应从只读预检返回的候选中显式选择配置（留空不会自动猜测）；单配置工程忽略该字段。`preset`/`configName` 仍按表单现有值原样进入源码提交 payload，预检不替代真实 configure/扫描校验。
- `POST /api/projects/{pid}/requirement-snapshots`：`{label,baseline?,files}` → 201 `{requirementSnapshot,...}`。`files` 必须是 `top/high/low/links` 的**任意非空子集**，每个已选角色为 `{filename,content}`；前端至少选择一份才提交，且只为已选角色读取并发送 `files`（省略角色不出现在请求体中）。响应 `requirementSnapshot.counts` 四角色齐全，省略角色为 `0`；`requirementSnapshot.files` 只列实际提交的角色（`format` 可为 `simplified|doors|trace-links`）。**TOP/HLR/LLR 支持简化两列 `ID,Content`**：UTF-8 CSV，BOM 可选，LF/CRLF 均可，首行必须为表头（包含 `ID` 与 `Content` 列，大小写/首尾空白不敏感）；ID 非空且同一快照内唯一，Content 非空；Content 可含逗号、换行、双引号，含这些字符时须按 RFC 4180 用双引号包裹整个字段，字段内双引号写成 `""`，换行写在引号内（如 `REQ-001,"含逗号, 内容"`、`REQ-002,"第一行\r\n第二行"`）。后端将简化行规范化为内部九列结构，`files[].sha256/bytes` 仍对应原始提交，`storedSha256/storedBytes` 对应规范化存储；**旧 `doors-csv-v1` 九列 TOP/HLR/LLR 仍兼容**并沿用原严格校验（如旧格式的 BOM/CRLF 要求不变）。**links 不参与简化两列**：若提供仍须为 `doors-trace-links-v1`，保持 `SourceID,TargetID,Relation` 三列语义。**省略角色**只写内部规范空表头占位，`counts=0`，不合成任何需求行；省略 links 不生成追溯边；省略 LLR 仍可生成并激活证据模型，LLR 标注覆盖/声明缺口等按真实 0 条 LLR 如实统计（0/0），不表示“无缺口”或验证通过。**前端用 `file.arrayBuffer()` + `new TextDecoder('utf-8',{ignoreBOM:true})` 读取文本以保留原始 UTF-8 BOM**：简化格式可省 BOM，但旧九列仍可能需要 BOM，`file.text()` 会吞掉它导致 422。422 的 `details.issues[]`（`role/file/row/column/message`）与通用 `message/details` 都会被格式化展示。保存与结构校验仅证明可导入，不等于批准或验证通过。
- `POST /api/projects/{pid}/requirement-snapshots/{sid}/activate`（可选次要按钮「激活快照」）→ 200；仅切换需求基线，不改变已生效证据，界面提示需重新构建并激活。
- `POST /api/projects/{pid}/evidence-builds` `{sourceRevisionId?,requirementSnapshotId?,actor?}` → 202 `{evidenceRevision,job}`；`POST .../evidence-revisions/{eid}/activate` `{actor?}` → 200 `{project}`（前端随后重新 `GET` 详情，不依赖该响应形状）。
- `GET /api/projects/{pid}/evidence-revisions/{eid}/model` 作为下载链接直接使用。
- `GET /api/projects/{pid}/evidence-revisions/{fromId}/diff/{toId}` → 200 裸 `traceweave.baseline-diff/v1`（差异 UI 读取 `summary`、`requirements.changed[].changedFields/changes[field].old/new`、`suspectCandidates.items[].relationKind/ruleId/status/triggers/...`）；404（未知/跨项目）与 409（未 ready、制品缺失或模型不可比）在差异工作台内显示错误横幅，可重新选择后重试。只读无副作用，不写审计/active。
- `GET /api/projects/{pid}/evidence-revisions/{eid}/review-package[?compareTo=<old_eid>]` → 200 `application/zip` attachment（纯 ASCII `Content-Disposition`），服务端确定性只读生成；`compareTo` 可选，旧侧为它、新侧为当前版本，附 `baseline-diff.json` 与 `manifest.compareTo`；`href` 用 `encodeURIComponent`；`<a download>` 原生下载，不经 JS fetch。错误为 JSON 信封（未知/跨项目 404、非 ready 409、query 非白名单 400、意外 500），原生导航失败时浏览器显示 JSON 错误页，前端不做页内错误横幅/预检。
- 错误体统一 `{error:{code,message,details?}}`；网络错误/超时/非 JSON 响应/HTTP 非 2xx 均转为中文错误横幅并提供「重试」按钮。写请求均带 `Content-Type: application/json`。
- `evidenceRevision.summary`：`requirements, covered, gaps, coveragePct(0-100 float), validLocations, orphanReferences, totalAnnotations, issues, levels:{top,high,low,links,traceGaps,issues}`（backend 确认为六个数字）；渲染同时兼容层级值为对象或数字。未就绪时 `summary` 为 `null`。
- `active`：`{evidenceRevisionId, sourceRevisionId, requirementSnapshotId, activatedAt, actor, studioUrl}`；`studioUrl` 仅接受站内绝对路径或 http(s)，其它值降级为 `#`。`evidenceRevision.isActive` 与 `active.evidenceRevisionId` 任一匹配即视为当前生效。
- `audit` 条目 `{id,ts,actor,action,detail}`，`detail` 为对象；`jobs`/`audit` 仅展示（折叠的「操作记录与任务历史」）。

## 交互与健壮性

- **localStorage 仅保存上次选中的项目 id**（`traceweave.console.selectedProjectId`）；数据一律来自 API。刷新后用 API 列表校验该 id 是否仍存在，不存在则回退到 hash / 首个项目；hash 与选中同步，支持浏览器返回。新建成功后自动选中新项目。
- **轮询**：所有 `queued/running` 任务约每 900ms 拉取一次 `/api/jobs/{jid}`，同步刷新详情以更新列表摘要；任务终态后停止并 toast。`visibilitychange` 隐藏时 `clearTimeout`，回到前台恢复；`pagehide/beforeunload` 清理定时器。轮询失败会停下并显示带「重试」的横幅，重试恢复轮询。已终态 job id 记录在 `finishedJobs`，避免详情滞后时重复 toast。
- **简化需求导入（步骤 2）**：四份文件均可选、至少选择一份；`submitRequirements()` 只检查 `state.reqFiles` 至少有一个非空文件，不再要求或提示缺少其他角色；仅对已选角色调用保留 BOM 的 `readFileText()`，并按已选角色组装 `payload.files`（未选角色不发送）。请求失败保留既有 `state.lastReqPayload` 与错误横幅「重试」；重试沿用已读取的 payload，成功后才重置表单。成功 toast 明示“已保存并通过结构校验；保存校验不等于批准或验证通过，不会写回 DOORS，也尚未成为当前证据”。空快照提示与每张快照卡（`data-omitted-roles`）会列出未提供角色并注明计数为 0、不补造需求行；省略 LLR 时注明仍可生成证据但 LLR 覆盖/缺口按真实输入如实呈现，省略 links 时注明不生成追溯边。证据卡与覆盖工作台在 `requirements/LLR` 为 0 时不再把 0 缺口标为绿色“良好”，而是注明 LLR 0 条、标注覆盖/声明缺口统计不适用且不等于“无缺口”或验证通过。
- **工程信息只读预检**：`state.sourceInspect` 保存 `root`（不带 preset 的候选结果）与 `resolved/resolvedPreset`（带 preset 的生成器/候选配置结果）；每次读取或失效递增 `token`，在途响应/文件读取完成时若 `token` 或选中项目已变则丢弃。读取中「读取工程信息/重新读取」按钮禁用并显示「正在读取…」，预检面板显示加载提示；预检面板的 `#source-preset` 选项与候选配置按钮带 `aria-pressed` 表示当前选中，点击预设会填入现有 `#source-preset` 并以该预设重新请求，点击候选配置会写入现有 `#source-config-name` 并同步按钮选中态（手动输入配置名同样同步）。`#source-config-name` 保持可见可选，hint 为「仅多配置工程需要，从读取出的候选中选择；单配置忽略」；单配置仅提示可留空，多配置展示真实 generator 与候选配置并要求显式选择。更换文件/拖入新文件、输入 `sourcePath`、切换上传/路径标签页或切换项目会取消在途读取并清空预检结果、候选、`#source-preset` 与 `#source-config-name`；上传成功接受任务后文件输入被重置时关闭旧预检面板，但保留 preset/configName 字段。手动改写 `#source-preset` 时丢弃已解析的预设详情并清空配置字段。API 失败走既有 `source` 作用域错误横幅（标题「源码操作失败」）与「重试」，重试重发同一阶段（根读取或指定 preset）请求。所有预检动态字段（文件名、路径、preset 名/显示名/描述/generator/configurations/错误文本等）均经 `esc()` 转义渲染，播报与按钮文案更新走 `textContent`。
- **差异工作台**：`state.diff` 在项目切换时重置；默认 `from` 为当前 active（无 active 时取较旧 ready），`to` 为另一 ready。只有 `evs` 全部为 `ready` 的版本才出现在选择器；少于两个 ready 时仅提示需要两个版本。结果只在所选的 `(from,to)` 与加载结果一致时显示，切换任一端后旧结果隐藏；`same version` 允许并显示零差异；请求中禁用按钮/选择器，失败显示错误横幅；本功能不触发详情/轮询状态修改。
- **审阅与交付**：`state.reviewBase` 按证据 id 记住每张卡的对比基线选择，项目切换/重置时清空；`reviewDeliveryHtml` 仅对 `ready` 渲染可用 `<a data-review-package download>`（默认无 query），≥2 ready 时渲染 `select[data-review-baseline]`，选项为除自身的其它 ready 版本；`onDocumentChange` 只更新该卡链接 href（`reviewPackageUrl` 用 `encodeURIComponent` 编码 `pid/eid/compareTo`）与提示文本，不触发 fetch/详情刷新；非 ready 渲染 `button[data-review-package-disabled][disabled]` 且不渲染 href/选择器。提示文字来自静态模板，动态标签经既有 `esc()` 转义。
- **防重复提交**：提交中或同类型任务进行中时按钮禁用并显示「正在提交… / 扫描进行中… / 构建进行中…」；每个源码任务/证据任务各自独立追踪，切换项目会清空该项目的轮询与临时状态。
- **错误呈现**：每个步骤卡片顶部与全局各有 `role="alert"` 错误横幅，含标题、中文消息、可折叠的 `<pre>` 详情（逐条格式化 `details.issues`）、「重试」与「关闭」。客户端前置校验（缺文件、空名称、非法正则、不支持扩展名、空归档、超 24 MiB）也给出明确中文提示。失败任务（非 HTTP 错误）同样显示服务端 error 与排查建议，失败版本保留在列表中。
- **成功 toast** 4.8s 自动消失，可手动关闭；`#sr-status` 为 `aria-live=polite` 的屏幕阅读器播报区。长文件名/哈希/ID 使用省略号 + `title` 全量 + 复制按钮（`navigator.clipboard`，回退 `execCommand`）。
- **可访问性**：语义化标题/landmark、`label` 关联所有输入、`role=tablist` 标签页支持 ←/→/Home/End、原生 `<dialog>`（Esc 关闭、焦点进入名称框）、`:focus-visible` 2px 主色轮廓、进度条 `role=progressbar` + `aria-valuenow/valuetext`、装饰 SVG `aria-hidden`、跳至主内容链接、颜色对比度按浅色工作台设计、`prefers-reduced-motion` 下关闭动画与过渡。
- **响应式**：≤1120px 侧栏收窄；≤900px 侧栏变为顶部块、项目列表换行、布局单栏；≤640px 表单两列变一列、步骤头/标签页/操作区自适应；长文本 `overflow-wrap:anywhere`，按钮最小高度 32px（主按钮 40–46px）。

## 已知边界（残余）

- Phase 1 为本地单用户、无登录/鉴权；`actor` 默认由后端记为本地用户，界面不提供身份输入。
- 浏览器上传归档上限按 24 MiB 做前置提示（后端 JSON 请求体 32 MiB）；更大归档请走服务器本地路径。浏览器不执行 CMake，也不解析 CMake 或需求 CSV 结构；工程信息预检、需求校验与真实源码扫描均由后端完成。
- 工程信息预检是**后端只读静态分析**，不替代真实 configure/扫描；`configurations` 可能来自预设缓存或生成器默认候选，真实可用性以 configure 结果为准。预检读取服务器本地路径时后端要求 `sourcePath` 指向允许根内的源码目录（服务器上的归档文件路径仍可直接提交扫描，或改用浏览器上传归档）。本地 `tests/mock_server.py` 若尚未实现 `source-inspections`，预检会显示服务端错误横幅；完整多步预检流程以真实平台后端为准。
- 需求快照：真实后端支持 `top/high/low/links` 任意非空子集，TOP/HLR/LLR 支持简化两列 `ID,Content` 并兼容旧 DOORS 九列；links 若提供仍只接受 `doors-trace-links-v1`（`SourceID,TargetID,Relation`），不参与简化两列。保存校验只证明结构可导入，不等于批准或验证通过；省略角色 `counts=0`、只写内部空表头占位，不合成需求行；省略 links 不生成追溯边；省略 LLR 仍可生成证据模型，但 LLR 标注覆盖/声明缺口等按真实 0 条 LLR 如实统计（不显示为“无缺口”或验证通过）。前端只负责读取原始文本（保留 BOM）与展示错误。本地 `tests/mock_server.py` 仍采用旧版四份必填与宽松列数校验，且未实现 `source-inspections`；在 mock 下只选部分角色会被其旧契约 422 拒绝，完整简化导入/预检需对接真实平台后端。
- 版本差异工作台为**只读精简版**：展示 `summary` 计数、`requirements.changed` 旧/新值、增删需求折叠明细、链接/代码位置明细条数及前 40 条、`suspectCandidates` 前 50 条（未确认机器候选 + triggers）；未做页签式全量工作台、搜索过滤、分页、`danglingRelations` 独立诊断栏、基线/规则版本切换或任何人工处置/确认/写回操作；`notComparable`/`warnings` 仅在 `comparable:false` 时显示不可比较标记，未完整渲染所有 scope 警告。机器候选未确认，仅作复核提示，不是 invalid/缺陷/影响结论。
- 审阅质量包前端只负责提供正确的只读下载 href 与可选 `compareTo` 选择；不解析/渲染 ZIP 内容、不校验 SHA256、不提供包内摘要预览；原生 GET 下载失败显示浏览器 JSON 错误页而非页内横幅；非 ready 版本在刷新后只显示禁用按钮；不提供手动 ZIP 文件名输入、包历史记录/下载审计、“包含完整源码”开关或包内脱敏配置；包生成大小受服务端内存/本地规模限制，详见 `platform/docs/REVIEW-PACKAGE.md`。
- 打开旗舰界面依赖后端 `--studio-dist` 正确配置；mock 提供占位页仅用于验证链接可打开。真实后端联调时 `studio/dist` 未构建，仅验证了 CTA 地址/新标签与激活后的 active 指针；旗舰页面本身由 lead 用构建产物做最终集成验证。
