# SSY TraceWeave · 项目中心（platform/console）

零依赖静态 SPA，由平台服务在 `/` 提供。它把「真实输入平台」的三步流水线做成可操作的中文界面：

1. **输入源码**：上传 `.zip / .tar.gz / .tgz / .tar` 归档（浏览器读取为 base64）或填写服务器允许根目录内的本地路径；可传 CMake preset 与显示名。后台执行真实 CMake configure 与扫描，界面轮询任务进度并展示扫描摘要。
2. **导入需求快照**：提交顶层需求 TOP、高级需求 HLR、低级需求 LLR（DOORS 九列 CSV）与追溯链接（`doors-trace-links-v1` CSV）四份文本。只保存与校验，不写回 DOORS、不自动批准，也不会自动成为当前证据。
3. **生成并激活证据模型**：选择就绪源码版本与需求快照构建追溯模型，查看覆盖率、缺口与分层统计；由人工「设为当前生效版本」，顶部随即出现 **打开旗舰追溯平台 →**（`href = active.studioUrl`，新标签 + `rel="noopener"`）。
4. **审阅与交付（R6）**：每张 `ready` 证据卡底部提供「审阅与交付」块与 `<a download>` **「下载审阅质量包 ZIP」**（GET `/api/projects/{pid}/evidence-revisions/{eid}/review-package`）；≥2 个 ready 时每卡有「对比基线版本（可选）」下拉（排除自身；选另一 ready 时 href 追加 `?compareTo=<旧版本id>`；不选不含差异）；明示只读分析证据包、默认移除源代码正文 `codeContents`、非认证/未签批/非电子签名/不写回、包含脱敏模型/矩阵 CSV/自包含离线 HTML/`SHA256SUMS.txt` 及可选 `baseline-diff.json`。非 ready（failed 等）卡片仅显示禁用按钮（无 href）。详见 [REVIEW-PACKAGE.md](../docs/REVIEW-PACKAGE.md)。

5. **覆盖与缺口多口径只读工作台（调研 R4）**：每张就绪证据下提供独立只读面板，固定声明「标注覆盖≠验证通过；只读分析，不是适航批准」。摘要卡分开显示 LLR 标注覆盖（`3/4 · 75.0%` 仅指有效 `@satisfies` 锚点）、声明缺口、孤立引用（非需求行、不计入覆盖）、有效锚点/全部标注、层间缺口（base-only 显示未提供层间数据，不显示 0 缺口）、测试/执行证据（未采集/不适用，不伪装通过率）；不提供单一质量分/合规率。视图标签全部/已标注/声明缺口/孤立引用/层间缺口，搜索（ID/标题/正文）、层级、翻页、证据版本选择都调用真实 `GET /api/projects/{pid}/evidence-revisions/{eid}/coverage` 做服务端过滤分页；孤立引用与层间缺口为独立面板，不混入需求表；锚点可展开下钻文件/符号/证据；加载/空/错误可重试；所有模型文本经 `textContent`（`esc`）安全渲染。契约见 [COVERAGE.md](../docs/COVERAGE.md)、预览 [preview-console-coverage.png](../docs/preview-console-coverage.png)。

界面为 Quiet Precision 浅色风格：桌面两栏（左侧 284px 项目列表 + 右侧工作区），≤900px 堆叠为单栏，390px 无横向溢出；系统字体与内联 SVG，无 CDN、无远程字体/图片、无构建链。

## 文件

| 文件 | 说明 |
| --- | --- |
| `index.html` | 语义化页面骨架：顶栏、项目侧栏、空状态、三步卡片、新建项目对话框、toast 区域 |
| `styles.css` | 设计令牌、组件、响应式与 `prefers-reduced-motion` |
| `app.js` | 原生 ES2020 单文件应用：hash 路由、API 层、状态渲染、900ms 任务轮询、焦点/可访问性处理、只读版本差异工作台、「审阅与交付」审阅质量包下载与可选对比基线、覆盖与缺口多口径只读工作台（服务端过滤/分页/错误重试） |
| `tests/mock_server.py` | 仅用 Python 标准库的内存 Mock 服务，实现完整契约并静态服务本目录 |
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
- `POST /api/projects/{pid}/source-imports`：JSON 恰好提供 `sourcePath` 或 `archiveBase64`+`archiveFilename`，可选 `preset`、`displayName` → 202 `{sourceRevision,job}`。浏览器端归档上限 24 MiB（请求体 32 MiB 限制内），更大请用服务器路径。
- `POST /api/projects/{pid}/requirement-snapshots`：`{label,baseline?,files:{top,high,low,links:{filename,content}}}` → 201 `{requirementSnapshot,...}`。**前端用 `file.arrayBuffer()` + `new TextDecoder('utf-8',{ignoreBOM:true})` 读取文本以保留 UTF-8 BOM**：真实 ingestion 的 DOORS 九列 CSV 严格校验要求 BOM，而 `file.text()` 会吞掉它导致 422。422 的 `details.issues[]`（`role/file/row/column/message`）与通用 `message/details` 都会被格式化展示。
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
- **差异工作台**：`state.diff` 在项目切换时重置；默认 `from` 为当前 active（无 active 时取较旧 ready），`to` 为另一 ready。只有 `evs` 全部为 `ready` 的版本才出现在选择器；少于两个 ready 时仅提示需要两个版本。结果只在所选的 `(from,to)` 与加载结果一致时显示，切换任一端后旧结果隐藏；`same version` 允许并显示零差异；请求中禁用按钮/选择器，失败显示错误横幅；本功能不触发详情/轮询状态修改。
- **审阅与交付**：`state.reviewBase` 按证据 id 记住每张卡的对比基线选择，项目切换/重置时清空；`reviewDeliveryHtml` 仅对 `ready` 渲染可用 `<a data-review-package download>`（默认无 query），≥2 ready 时渲染 `select[data-review-baseline]`，选项为除自身的其它 ready 版本；`onDocumentChange` 只更新该卡链接 href（`reviewPackageUrl` 用 `encodeURIComponent` 编码 `pid/eid/compareTo`）与提示文本，不触发 fetch/详情刷新；非 ready 渲染 `button[data-review-package-disabled][disabled]` 且不渲染 href/选择器。提示文字来自静态模板，动态标签经既有 `esc()` 转义。
- **防重复提交**：提交中或同类型任务进行中时按钮禁用并显示「正在提交… / 扫描进行中… / 构建进行中…」；每个源码任务/证据任务各自独立追踪，切换项目会清空该项目的轮询与临时状态。
- **错误呈现**：每个步骤卡片顶部与全局各有 `role="alert"` 错误横幅，含标题、中文消息、可折叠的 `<pre>` 详情（逐条格式化 `details.issues`）、「重试」与「关闭」。客户端前置校验（缺文件、空名称、非法正则、不支持扩展名、空归档、超 24 MiB）也给出明确中文提示。失败任务（非 HTTP 错误）同样显示服务端 error 与排查建议，失败版本保留在列表中。
- **成功 toast** 4.8s 自动消失，可手动关闭；`#sr-status` 为 `aria-live=polite` 的屏幕阅读器播报区。长文件名/哈希/ID 使用省略号 + `title` 全量 + 复制按钮（`navigator.clipboard`，回退 `execCommand`）。
- **可访问性**：语义化标题/landmark、`label` 关联所有输入、`role=tablist` 标签页支持 ←/→/Home/End、原生 `<dialog>`（Esc 关闭、焦点进入名称框）、`:focus-visible` 2px 主色轮廓、进度条 `role=progressbar` + `aria-valuenow/valuetext`、装饰 SVG `aria-hidden`、跳至主内容链接、颜色对比度按浅色工作台设计、`prefers-reduced-motion` 下关闭动画与过渡。
- **响应式**：≤1120px 侧栏收窄；≤900px 侧栏变为顶部块、项目列表换行、布局单栏；≤640px 表单两列变一列、步骤头/标签页/操作区自适应；长文本 `overflow-wrap:anywhere`，按钮最小高度 32px（主按钮 40–46px）。

## 已知边界（残余）

- Phase 1 为本地单用户、无登录/鉴权；`actor` 默认由后端记为本地用户，界面不提供身份输入。
- 浏览器上传归档上限按 24 MiB 做前置提示（后端 JSON 请求体 32 MiB）；更大归档请走服务器本地路径。浏览器不解析 CMake 或需求 CSV 结构，全部交给后端校验。
- 需求快照在 mock 中采用宽松的列数校验以便小文本测试；真实后端使用 DOORS 九列 / `doors-trace-links-v1` 严格校验，前端只负责传文本与展示错误。
- 版本差异工作台为**只读精简版**：展示 `summary` 计数、`requirements.changed` 旧/新值、增删需求折叠明细、链接/代码位置明细条数及前 40 条、`suspectCandidates` 前 50 条（未确认机器候选 + triggers）；未做页签式全量工作台、搜索过滤、分页、`danglingRelations` 独立诊断栏、基线/规则版本切换或任何人工处置/确认/写回操作；`notComparable`/`warnings` 仅在 `comparable:false` 时显示不可比较标记，未完整渲染所有 scope 警告。机器候选未确认，仅作复核提示，不是 invalid/缺陷/影响结论。
- 审阅质量包前端只负责提供正确的只读下载 href 与可选 `compareTo` 选择；不解析/渲染 ZIP 内容、不校验 SHA256、不提供包内摘要预览；原生 GET 下载失败显示浏览器 JSON 错误页而非页内横幅；非 ready 版本在刷新后只显示禁用按钮；不提供手动 ZIP 文件名输入、包历史记录/下载审计、“包含完整源码”开关或包内脱敏配置；包生成大小受服务端内存/本地规模限制，详见 `platform/docs/REVIEW-PACKAGE.md`。
- 打开旗舰界面依赖后端 `--studio-dist` 正确配置；mock 提供占位页仅用于验证链接可打开。真实后端联调时 `studio/dist` 未构建，仅验证了 CTA 地址/新标签与激活后的 active 指针；旗舰页面本身由 lead 用构建产物做最终集成验证。
