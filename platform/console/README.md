# SSY TraceWeave · 项目中心（platform/console）

零依赖静态 SPA，由平台服务在 `/` 提供。它把「真实输入平台」的三步流水线做成可操作的中文界面：

1. **输入源码**：上传 `.zip / .tar.gz / .tgz / .tar` 归档（浏览器读取为 base64）或填写服务器允许根目录内的本地路径；可传 CMake preset 与显示名。后台执行真实 CMake configure 与扫描，界面轮询任务进度并展示扫描摘要。
2. **导入需求快照**：提交顶层需求 TOP、高级需求 HLR、低级需求 LLR（DOORS 九列 CSV）与追溯链接（`doors-trace-links-v1` CSV）四份文本。只保存与校验，不写回 DOORS、不自动批准，也不会自动成为当前证据。
3. **生成并激活证据模型**：选择就绪源码版本与需求快照构建追溯模型，查看覆盖率、缺口与分层统计；由人工「设为当前生效版本」，顶部随即出现 **打开旗舰追溯平台 →**（`href = active.studioUrl`，新标签 + `rel="noopener"`）。

界面为 Quiet Precision 浅色风格：桌面两栏（左侧 284px 项目列表 + 右侧工作区），≤900px 堆叠为单栏，390px 无横向溢出；系统字体与内联 SVG，无 CDN、无远程字体/图片、无构建链。

## 文件

| 文件 | 说明 |
| --- | --- |
| `index.html` | 语义化页面骨架：顶栏、项目侧栏、空状态、三步卡片、新建项目对话框、toast 区域 |
| `styles.css` | 设计令牌、组件、响应式与 `prefers-reduced-motion` |
| `app.js` | 原生 ES2020 单文件应用：hash 路由、API 层、状态渲染、900ms 任务轮询、焦点/可访问性处理 |
| `tests/mock_server.py` | 仅用 Python 标准库的内存 Mock 服务，实现完整契约并静态服务本目录 |
| `tests/ui_check.mjs` | Playwright 真实浏览器端到端检查（103 项断言） |
| `tests/artifacts/` | 最近一次运行的报告 JSON 与桌面/移动端整页截图（由测试生成） |
| `../../docs/preview-console-empty.png` | 空状态 1280×900 预览（测试真实截图） |
| `../../docs/preview-console-project-ready.png` | 已激活项目 1280×900 预览（测试真实截图） |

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

脚本自动：用 `python3` 以随机端口启动 `mock_server.py` → 通过主工作区 `studio/node_modules/playwright-core` 与缓存 Chromium 打开页面 → 执行完整流程 → 关闭进程。可用环境变量覆盖 `PLAYWRIGHT_CORE`、`CHROMIUM_PATH`、`PYTHON_BIN`。运行结束打印 `UI_CHECK_RESULT PASS passed=103 failed=0 total=103`，报告写入 `tests/artifacts/ui-check-report.json`。

最近一次结果（2026-12-22，macOS arm64 / Node v24.13.0 / playwright-core 1.66.0 / Chromium headless shell 1208）：

- **103 / 103 断言通过**，覆盖：空状态、新建项目（空名称/非法正则/重名 409）、刷新保留选中、源码归档上传（真实 base64 + 大小/哈希校验）与服务器路径两种模式、任务 queued→running→ready 进度、失败任务错误与建议、需求快照缺文件/表头/坏行 422 错误定位、成功快照计数与哈希、证据构建进度、覆盖率与分层统计、模型下载链接、激活 503 失败横幅 + 重试、激活成功、CTA `href/target/rel` 与新标签打开、刷新后保持、第二项目隔离与切换、1280/390 无横向溢出、移动端按钮高度、表单标签、reduced-motion、标签页方向键。
- 浏览器 **非预期 console error = 0**、未捕获 pageerror = 0、外部网络请求 = 0。负向用例故意触发的 400/409/422/503 会被 Chromium 记为资源加载日志，报告单独统计为 `expectedHttpFailureLogs`，不计入非预期错误。
- 另做了一次**真实后端全链路联调**（本地临时拼装 backend `c95b08c` + ingestion `da676b2` + 本 console，非提交脚本，真实 Chromium）：真实 CMake 工程 `examples/cmake-adm` 以 preset `adm-core` 扫描就绪（纳入目标 1/1、翻译单元 8、头文件 1、生成器 Ninja、CMake 4.3.3）；真实 ADM 四份 DOORS CSV 校验保存成功（TOP 4 / HLR 8 / LLR 12 / 链接 25）；证据构建就绪，界面显示 `12 / 10 / 2 / 83.3% / 14 / 1 / 15 / 1` 与分层 `top 4 / high 8 / low 12 / links 25 / traceGaps 1 / issues 0`；激活成功，CTA `href=/studio/{pid}/index.html`；console 错误 0、pageerror 0、外部请求 0。该联调暴露并修复了前端 `file.text()` 吞掉 DOORS CSV UTF-8 BOM 的问题（现保留 BOM），后端 `sources` 字段兼容问题已在 backend 最终提交修复。

## API 契约假设（与 platform-backend 对齐）

- `GET /api/projects` → `{projects:[{id,name,description,updatedAt,activeSummary?}]}`；`POST /api/projects` `{name,description?,idPattern?}` → 201 `{project}`；重名 409。
- `GET /api/projects/{pid}` → `ProjectDetail`：`project`、`sourceRevisions`、`requirementSnapshots`、`evidenceRevisions`、`active`、`jobs`、`audit`。所有列表按创建时间倒序展示（前端自行排序，不依赖顺序）。
- `GET /api/jobs/{jid}` → Job；`status` 为 `queued|running|succeeded|failed`，`error` 兼容字符串或 `{code,message,details?}`。
- `POST /api/projects/{pid}/source-imports`：JSON 恰好提供 `sourcePath` 或 `archiveBase64`+`archiveFilename`，可选 `preset`、`displayName` → 202 `{sourceRevision,job}`。浏览器端归档上限 24 MiB（请求体 32 MiB 限制内），更大请用服务器路径。
- `POST /api/projects/{pid}/requirement-snapshots`：`{label,baseline?,files:{top,high,low,links:{filename,content}}}` → 201 `{requirementSnapshot,...}`。**前端用 `file.arrayBuffer()` + `new TextDecoder('utf-8',{ignoreBOM:true})` 读取文本以保留 UTF-8 BOM**：真实 ingestion 的 DOORS 九列 CSV 严格校验要求 BOM，而 `file.text()` 会吞掉它导致 422。422 的 `details.issues[]`（`role/file/row/column/message`）与通用 `message/details` 都会被格式化展示。
- `POST /api/projects/{pid}/requirement-snapshots/{sid}/activate`（可选次要按钮「激活快照」）→ 200；仅切换需求基线，不改变已生效证据，界面提示需重新构建并激活。
- `POST /api/projects/{pid}/evidence-builds` `{sourceRevisionId?,requirementSnapshotId?,actor?}` → 202 `{evidenceRevision,job}`；`POST .../evidence-revisions/{eid}/activate` `{actor?}` → 200 `{project}`（前端随后重新 `GET` 详情，不依赖该响应形状）。
- `GET /api/projects/{pid}/evidence-revisions/{eid}/model` 作为下载链接直接使用。
- 错误体统一 `{error:{code,message,details?}}`；网络错误/超时/非 JSON 响应/HTTP 非 2xx 均转为中文错误横幅并提供「重试」按钮。写请求均带 `Content-Type: application/json`。
- `evidenceRevision.summary`：`requirements, covered, gaps, coveragePct(0-100 float), validLocations, orphanReferences, totalAnnotations, issues, levels:{top,high,low,links,traceGaps,issues}`（backend 确认为六个数字）；渲染同时兼容层级值为对象或数字。未就绪时 `summary` 为 `null`。
- `active`：`{evidenceRevisionId, sourceRevisionId, requirementSnapshotId, activatedAt, actor, studioUrl}`；`studioUrl` 仅接受站内绝对路径或 http(s)，其它值降级为 `#`。`evidenceRevision.isActive` 与 `active.evidenceRevisionId` 任一匹配即视为当前生效。
- `audit` 条目 `{id,ts,actor,action,detail}`，`detail` 为对象；`jobs`/`audit` 仅展示（折叠的「操作记录与任务历史」）。

## 交互与健壮性

- **localStorage 仅保存上次选中的项目 id**（`traceweave.console.selectedProjectId`）；数据一律来自 API。刷新后用 API 列表校验该 id 是否仍存在，不存在则回退到 hash / 首个项目；hash 与选中同步，支持浏览器返回。新建成功后自动选中新项目。
- **轮询**：所有 `queued/running` 任务约每 900ms 拉取一次 `/api/jobs/{jid}`，同步刷新详情以更新列表摘要；任务终态后停止并 toast。`visibilitychange` 隐藏时 `clearTimeout`，回到前台恢复；`pagehide/beforeunload` 清理定时器。轮询失败会停下并显示带「重试」的横幅，重试恢复轮询。已终态 job id 记录在 `finishedJobs`，避免详情滞后时重复 toast。
- **防重复提交**：提交中或同类型任务进行中时按钮禁用并显示「正在提交… / 扫描进行中… / 构建进行中…」；每个源码任务/证据任务各自独立追踪，切换项目会清空该项目的轮询与临时状态。
- **错误呈现**：每个步骤卡片顶部与全局各有 `role="alert"` 错误横幅，含标题、中文消息、可折叠的 `<pre>` 详情（逐条格式化 `details.issues`）、「重试」与「关闭」。客户端前置校验（缺文件、空名称、非法正则、不支持扩展名、空归档、超 24 MiB）也给出明确中文提示。失败任务（非 HTTP 错误）同样显示服务端 error 与排查建议，失败版本保留在列表中。
- **成功 toast** 4.8s 自动消失，可手动关闭；`#sr-status` 为 `aria-live=polite` 的屏幕阅读器播报区。长文件名/哈希/ID 使用省略号 + `title` 全量 + 复制按钮（`navigator.clipboard`，回退 `execCommand`）。
- **可访问性**：语义化标题/landmark、`label` 关联所有输入、`role=tablist` 标签页支持 ←/→/Home/End、原生 `<dialog>`（Esc 关闭、焦点进入名称框）、`:focus-visible` 2px 主色轮廓、进度条 `role=progressbar` + `aria-valuenow/valuetext`、装饰 SVG `aria-hidden`、跳至主内容链接、颜色对比度按浅色工作台设计、`prefers-reduced-motion` 下关闭动画与过渡。
- **响应式**：≤1120px 侧栏收窄；≤900px 侧栏变为顶部块、项目列表换行、布局单栏；≤640px 表单两列变一列、步骤头/标签页/操作区自适应；长文本 `overflow-wrap:anywhere`，按钮最小高度 32px（主按钮 40–46px）。

## 已知边界（残余）

- Phase 1 为本地单用户、无登录/鉴权；`actor` 默认由后端记为本地用户，界面不提供身份输入。
- 浏览器上传归档上限按 24 MiB 做前置提示（后端 JSON 请求体 32 MiB）；更大归档请走服务器本地路径。浏览器不解析 CMake 或需求 CSV 结构，全部交给后端校验。
- 需求快照在 mock 中采用宽松的列数校验以便小文本测试；真实后端使用 DOORS 九列 / `doors-trace-links-v1` 严格校验，前端只负责传文本与展示错误。
- 未实现版本对比/差异视图（`platform-diff` 的 `derive_baseline_diff` 尚无后端端点）；本控制台聚焦项目中心与导入向导。
- 打开旗舰界面依赖后端 `--studio-dist` 正确配置；mock 提供占位页仅用于验证链接可打开。真实后端联调时 `studio/dist` 未构建，仅验证了 CTA 地址/新标签与激活后的 active 指针；旗舰页面本身由 lead 用构建产物做最终集成验证。
