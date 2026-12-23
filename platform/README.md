# TraceWeave Platform（真实输入平台 Phase 1 后端）

TraceWeave Platform 的本地单节点、离线、纯 Python 3.10+ 标准库服务。它不再提供静态演示数据，而是把**真实 CMake 源码**与**真实三层需求 CSV（TOP / HLR / LLR / links）**经由冻结的 `project_import` / `engine` / `hierarchy`（由 `platform-ingest` 工作流的 `traceweave_platform.ingestion` 封装）转换为不可变、可激活、可回滚的证据版本，并持久化为多个项目。

本目录只负责后端与 API；项目中心静态前端由 `platform/console/**`（platform-ui 工作流）提供，旗舰视图由既有 `studio` 构建产物提供并在 `/studio/{pid}/...` 下托管。没有调用任何外部网络或模型。

## 1. 快速启动

在仓库（或 worktree）根目录：

```bash
PYTHONPATH=platform python3 -m traceweave_platform serve \
  --host 127.0.0.1 --port 4320 \
  --data-dir .local/platform-data \
  --studio-dist studio/dist
```

- 默认 `--host 127.0.0.1`、`--port 4320`、`--data-dir .local/platform-data`、`--studio-dist studio/dist`；`--console-dir` 默认是本包上级目录的 `console/`（即 `platform/console`）。
- `--port 0` 绑定随机临时端口（启动日志会打印实际端口，测试用）。
- 所有运行产物（SQLite、源码快照、需求字节、证据制品、临时目录）只写入 `--data-dir`，不写源码树或发布树（`.local/` 已在根 `.gitignore` 中）。
- Python ≥ 3.10；无第三方运行时依赖（stdlib only）。
- 打开 `http://127.0.0.1:4320/` 是项目中心；某项目证据激活后，详情里的 `active.studioUrl`（`/studio/{pid}/index.html`）及其在项目中心中的入口会打开托管旗舰。
- 旗舰产物需先构建：`cd studio && npm ci && npm run build`（生成 `studio/dist`，已由仓库的 Vite 配置内联为单文件 HTML，但 `trace-model*.json`、`onboarding/` 等静态文件仍在 `dist`）。`--studio-dist` 可指向任意已构建目录。若未构建：无激活证据时 `/studio/{pid}/index.html` 返回 409 友好页；有激活证据但缺构建产物时返回 503 友好页（提示构建命令）；模型 API 不受影响。
- 项目中心目录不存在/尚未合入时，`GET /` 返回 503 中文友好 HTML 提示，不会崩溃。

### 命令行参数与环境变量

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--host` / `--port` | `127.0.0.1` / `4320` | 仅本机使用；非回环监听会打印警告（Phase 1 无认证/TLS） |
| `--data-dir` | `.local/platform-data` | 运行数据目录 |
| `--studio-dist` | `studio/dist` | 旗舰构建产物目录 |
| `--console-dir` | `platform/console` | 项目中心静态目录 |
| `--builtin-dir DIR` | 自动探测 | 内置只读自管理基线资产目录（`builtin/self_project`，含 `manifest.json`）；优先级：`--builtin-dir` → `TRACEWEAVE_BUILTIN_DIR` 环境变量 → 打包布局 `<console_dir>/../../builtin/self_project` → `serve` 启动时 `<cwd>/builtin/self_project`（仓库 dev 便利，直接构造 `PlatformService` 不会隐式取 cwd）。目录缺失/损坏只记警告并跳过种入，不影响服务启动 |
| `--allow-source-root DIR` | 无（禁用） | 允许 `sourcePath` 导入的根目录，可重复；不给则只能走 `archiveBase64` 上传 |
| `--workers` | `2` | 后台作业线程数（`TRACEWEAVE_WORKERS`） |
| `--max-body-bytes` | 32 MiB | JSON 请求体上限（`TRACEWEAVE_MAX_BODY_BYTES`） |
| `--max-upload-bytes` | 32 MiB | base64 解码后的归档字节上限（`TRACEWEAVE_MAX_UPLOAD_BYTES`） |
| `--max-extracted-bytes` | 256 MiB | 归档解压后总大小上限（`TRACEWEAVE_MAX_EXTRACTED_BYTES`） |
| `--max-archive-files` | 5000 | 归档成员数上限（`TRACEWEAVE_MAX_ARCHIVE_FILES`） |
| `--log-level` | `INFO` | `DEBUG` 可看到每个 HTTP 请求 |

另有环境变量 `TRACEWEAVE_MAX_SOURCE_FILES`（默认 5000）与 `TRACEWEAVE_MAX_SOURCE_BYTES`（默认 256 MiB）限制 `sourcePath` 快照复制；单源码文件上限固定 64 MiB。超过任一限制都会返回 413 或使后台作业失败（错误信息含“上限”）。

验证报告导入限制（环境变量可覆盖）：`TRACEWEAVE_MAX_VERIFICATION_REPORT_BYTES`（默认 8 MiB，JUnit XML 字节）、`TRACEWEAVE_MAX_VERIFICATION_CASES`（默认 20000）、`TRACEWEAVE_MAX_VERIFICATION_METADATA_BYTES`（默认 256 KiB）。

## 2. 功能边界：Phase 1 已实现 / 未实现

**Phase 1 已实现（本模块）**

- 空环境创建/列出/查看多个项目；持久化 SQLite + 文件制品；重启后项目、版本、激活指针、作业和审计仍在。
- 不可变源码版本：上传 zip / tar.gz / tgz / tar（可选 bz2/xz）或从白名单根 `sourcePath` 导入；后台 `source_scan` 真实调用 ingestion（CMake File API）；记录 generator / buildType / cmakeVersion / 汇总统计。
- **多步源码预检**：`POST /api/projects/{pid}/source-inspections` 是只读静态预检（不执行 CMake、不落库/审计）。先只传 `archiveBase64+archiveFilename` 或 `sourcePath`，返回 `hasCMakeLists`、`cmakeMinimumRequired`、可见 configure presets（name/displayName/description/generator/buildType/architecture/toolset）以及 `unwrappedTopDirectory`；用户选定后带 `preset` 再请求，返回解析后的 generator、是否多配置、候选 `configurations`、来源 `preset-cache|generator-default|single-config|unknown` 与推荐项。真正扫描仍以 `source-imports` 的 configure/File API 为准；平台不自动猜多配置名称。
- **单顶层目录归档自动去包装**：归档（以及复制的源码目录）解压/复制后若顶层只有一个含 `CMakeLists.txt` 的普通目录，自动去除这一层包装再扫描；`source_scanned` 审计记录 `unwrappedRoot`。只去一层，不递归，不丢文件。
- 不可变需求快照：TOP/HLR/LLR/links 四份角色**均可选，至少提交一份**；同步校验与计数（缺省角色为 0，不补造需求行）；失败 422 不落盘；`staged → active → superseded`；可单独激活/切回。
- **简化临时导入（r6）**：TOP/HLR/LLR 接受两列 `ID,Content` 的 UTF-8 CSV（BOM 可选、LF/CRLF、按 RFC4180 引用；表头大小写不敏感，额外列忽略；ID、Content 非空；同一角色 ID 不重复、三层间全局不重复）。导入时规范化成内部九列快照（Title 取 Content 首行前 160 字符、Text=Content，Module `/SimplifiedImport/<ROLE>`，Status `Imported` 等为平台占位元数据），原始上传的 SHA-256 与 `format:"simplified"` 留在 `files_json`，`storedSha256/storedBytes` 是规范化后落盘字节。links 不参与简化：若提供仍是 `SourceID,TargetID,Relation` 的 doors-trace-links-v1；省略时为空表、不产生关系边。旧九列快照/三列 links 字节原样兼容。部分导入的证据如实反映输入子集：未导入的代码标注会成为孤立引用/unknown issue，省略 LLR 时 LLR 覆盖不适用（0/0）而非“无缺口”；证据仍可生成。
- **大数据量交互（r7）**：覆盖工作台把一次模型校验/规范化（`prepare_coverage_workbench`）与每次过滤分页（`query_coverage_workbench`）拆开；后台证据构建成功即预热有界 LRU（最多 3 个制品，仅派生只读数据），后续翻页/搜索/切换视图只查内存索引。`stat(size,mtime_ns,ctime_ns)` 组成缓存键，证据制品被替换即失效；`derive_coverage_workbench`、HTTP 输出、错误码与模型只读语义保持不变。旗舰工作台 `studio/src/data/model.ts` 以 WeakMap 按快照建 O(需求+标注) 索引（需求、按状态/按文件/UID 的标注、gap/issue）；`Studio.tsx` 需求栏按 160 条窗口渲染，`CodeViewer.tsx` 缓存需求 ID token 正则，`Lineage.tsx`/`focusModel.ts` 复用运行期数据集与折叠搜索字段。修改前端后需 `cd studio && npm run build` 更新入包 `studio/dist`。
- 证据构建：后台 `evidence_build` 调用 ingestion 写出 `trace-model.json`、`trace-model.extended.json`、`hierarchy-overlay.json`；产出稳定摘要（requirements/covered/gaps/coveragePct/validLocations/orphanReferences/totalAnnotations/issues/levels）。
- 证据生效：只允许 `ready` 且制品完整合法的证据激活；`active` 指针指向证据（并给出对应源码、需求快照、actor、时间、`studioUrl`）；旧证据保留为 `ready` 并可再次激活（回滚）；需求快照随激活切换 `active` / `superseded`。
- 只读基线差异：`GET /api/projects/{pid}/evidence-revisions/{fromId}/diff/{toId}` 读取同项目两个 `ready` 证据的 `trace-model.extended.json`，直接返回 `derive_baseline_diff` 的 `traceweave.baseline-diff/v1` 对象（需求/链接/代码锚点的新增、删除、字段级变化与 `suspectCandidates` 未确认机器候选）；不改变 active、快照、文件或审计。项目中心已提供只读差异工作台。
- 可复现审阅质量包（R6）：`GET /api/projects/{pid}/evidence-revisions/{eid}/review-package[?compareTo={old_eid}]` 对本项目 `ready` 证据按需生成确定性只读 ZIP（`traceweave.review-package/v1`）。包内含 `manifest.json`（只读/非认证/未签名 flags、范围、计数、原始与脱敏指纹）、`trace-model.json` / `trace-model.extended.json` / `hierarchy-overlay.json`（**`codeContents` 默认移除为 `{}`**）、BOM UTF-8 防公式注入的 `traceability-matrix.csv`、自包含离线 `summary.html`、`README.txt`、`SHA256SUMS.txt`，可选 `audit-log.json` / `baseline-diff.json`。同输入同字节、不写源目录/SQLite/审计、不缓存；不泄漏 data-dir 绝对路径或 now。项目中心每张 ready 证据卡下提供「审阅与交付」下载链接与可选的「对比基线版本（可选）」（排除自身，非 ready 仅禁用按钮）。**只读分析证据，非认证/非适航符合性报告/未签批/非电子签名，覆盖率不等于验证**；详见 `platform/docs/REVIEW-PACKAGE.md`，样例 `platform/docs/sample-review-package.zip`。
- 覆盖与缺口多口径只读工作台（调研 R4）：`GET /api/projects/{pid}/evidence-revisions/{eid}/coverage` 读取本项目 `ready` 证据的不可变 `trace-model.extended.json`，直接返回纯模块 `coverage.derive_coverage_workbench(model, view=..., query=..., level=..., limit=..., offset=...)` 的 `traceweave.coverage-workbench/v1` 对象；`view` 支持 `all/annotated/gaps/orphan-references/traceability-gaps`，`q/level/limit/offset` 服务端过滤分页，未知/重复参数与非法值 400、跨项目/未知 404、未就绪/损坏 409。口径 A 标注覆盖（LLR 有效 `@satisfies` 锚点，83.3% 仅表示标注存在、不代表验证通过）与 B 声明缺口互斥；C 孤立引用独立分组、不是需求行、不计入覆盖/缺口/总需求数；D 层间缺口只来自 `hierarchy.traceGaps`，不改变 LLR `coveragePct`，base-only 为 `not-present` 而非零；E 测试证据无 overlay 时 `not-collected`，GTest canonical 仅可选展示原始计数。不提供单一质量分/合规率；只读、不写 active/审计/制品。项目中心在 ready 证据下展示「覆盖与缺口」只读工作台。契约见 `platform/docs/COVERAGE.md`。
- **CI 验证报告导入（自报工件）与单一验证模型**：`POST /api/projects/{pid}/verification-reports` 接收 JUnit XML + 来源 metadata，严格校验大小/用例数/XML 安全/元数据字段/`junit.sha256`/`sourceDigest`（与目标源码快照的 `traceweave_engine.self_digest.snapshot_digest` 一致），不可变落盘并审计。证据构建可传 `verificationReportId`，归一化 run 经 ingestion `--verification-run` 进入引擎单一 `verification` 模型；coverage 仅在模型含 `verification` 时新增独立顶层/行级验证投影（不改变 A–E），审阅包在 manifest/摘要 HTML 中声明自报信任边界。详见 §3.2.1。
- **内置只读自管理项目与复制**：发布包可随附 `builtin/self_project/`（由生成脚本产出，逐文件 SHA-256 清单）；服务启动时校验后种入固定 ID 的只读项目 `prj_builtin_self`，`seedId` 变化时只升级内置项目自身数据与制品，不触碰用户项目与追加式审计。内置项目所有写操作返回 403 `BUILTIN_PROJECT_READONLY`；`POST /api/projects/{pid}/copy` 深拷贝为全新可写项目（新 ID、独立制品目录）。详见 §3.2.2。
- 后台作业：`ThreadPoolExecutor` 有界线程池 + `jobs` 表；`queued → running → succeeded | failed`，进度/消息/错误/开始与结束时间均持久化；进程重启时把遗留 `queued/running` 作业与对应版本标为 `failed`（**不自动重排队**，原因见 §8）。
- 审计：追加式 `audit_log`（SQLite trigger 禁止 UPDATE/DELETE）；记录 actor（默认 `local-user`，可由请求体 `actor` 指定任意显示名，仅作审计标记，**不是认证**）。
- 旗舰托管：`/studio/{pid}/...` 静态服务 `--studio-dist`，四个模型名覆盖为该项目**当前 active 证据**的动态内容；无 active 时模型路径 404 `NO_ACTIVE_EVIDENCE`、页面 409 友好页；`/studio/{pid}/` 重定向 `index.html`。
- 安全基线：仅同源（无 CORS 头，`OPTIONS` 405）；JSON body 限制；安全响应头（nosniff、no-referrer、frame deny、CSP）；静态目录路径穿越拒绝；归档路径穿越/绝对路径/链接/设备/炸弹防护；后台与 API 状态事务化；异常不泄漏 traceback/绝对路径。

**Phase 2 及以后（明确未做，不要宣称已具备）**

- 登录、认证、会话、用户管理、RBAC/团队权限、按用户隔离数据；目前是**单用户本地工具**，`actor` 只是可伪造的审计标签。
- TLS/HTTPS、反向代理集成、CSRF token、API token、速率限制、IP 白名单；本服务默认仅回环且假定运行在受信主机上。
- 增量导入/增量构建、文件 watching、实时同步、DOORS 连接器、外部数据库/对象存储、多节点、高可用、任务队列跨进程。
- 项目/版本删除、制品 GC、保留策略、配额管理、审计导出/防篡改外部存证；审计只在本地 SQLite 里 append-only。
- 任意源码 CMake 安全沙箱/容器：scan 会在本机执行项目自己的 CMake 配置（可能执行任意 CMake 脚本/编译器探测）。只对可信源码运行；不可信源码请放在容器/独立低权限用户/一次性 VM 中并限制网络与文件系统（本模块不提供隔离）。
- 除覆盖工作台/API 的只读 `coverage` 端点提供 `q/level/limit/offset` 服务端过滤与分页外，无通用分页、全文搜索、大数据集流式响应或增量构建；`ProjectDetail` 每次返回该项目全部版本（Phase 1 本地规模可接受），`jobs`/`audit` 只内嵌最近 50 条。

## 3. HTTP API 契约（v0.2.0-alpha）

基址 `http://<host>:<port>`。请求/响应均为 UTF-8 JSON（`ensure_ascii=False`）；`POST` 必须 `Content-Type: application/json`（可带 `; charset=utf-8`）。时间均为 UTC ISO-8601 毫秒 `YYYY-MM-DDTHH:MM:SS.mmmZ`。ID 为不透明前缀字符串：`prj_`, `src_`, `req_`, `ev_`, `job_`, `aud_`。

错误统一信封（所有 4xx/5xx，含静态/路由错误）：

```json
{"error":{"code":"CONFLICT","message":"人类可读说明","details":{"可选":"上下文"}}}
```

| HTTP | code | 场景 |
| --- | --- | --- |
| 400 | `VALIDATION_ERROR` | 字段缺失/类型/长度/格式非法、Content-Type 非 JSON、JSON 无法解析、路径非法 |
| 404 | `NOT_FOUND` | 项目/版本/作业/接口/静态文件不存在（跨项目 ID 也按不存在处理） |
| 404 | `NO_ACTIVE_EVIDENCE` | `/studio/{pid}/<模型名>` 但项目没有 active 证据 |
| 405 | `METHOD_NOT_ALLOWED` | 不支持的方法（`PUT/PATCH/DELETE/OPTIONS/HEAD` 等）；无 CORS 头 |
| 403 | `BUILTIN_PROJECT_READONLY` | 对内置只读自管理项目调用任何写接口（导入源码/需求、构建/激活证据、导入验证报告等）；`details={projectId,builtinKey}`；请先 `POST .../copy` |
| 409 | `CONFLICT` | 重名项目；前置版本未就绪；对非 ready 证据激活/取模型；非法状态转换；制品缺失或损坏无法激活 |
| 409 | `SOURCE_REVISION_NOT_READY` / `NO_READY_SOURCE_REVISION` / `VERIFICATION_SOURCE_SNAPSHOT_MISSING` | 验证报告导入：显式指定的源码版本未就绪 / 项目没有 ready 源码可对齐 / 源码快照目录缺失 |
| 409 | `VERIFICATION_SOURCE_MISMATCH` | 构建证据时 `verificationReportId` 对应的源码版本与所选构建源码版本不一致 |
| 413 | `PAYLOAD_TOO_LARGE` | JSON body、解码后归档、解压后大小/文件数超过上限 |
| 413 | `VERIFICATION_JUNIT_TOO_LARGE` / `VERIFICATION_TOO_MANY_CASES` / `VERIFICATION_METADATA_TOO_LARGE` | JUnit XML 字节 >8 MiB / testcase >20000 / metadata 紧凑 JSON >256 KiB（可通过环境变量调整） |
| 422 | `VERIFICATION_METADATA_INVALID` / `VERIFICATION_JUNIT_INVALID` / `VERIFICATION_DUPLICATE_TEST_ID` / `VERIFICATION_JUNIT_HASH_MISMATCH` / `SOURCE_DIGEST_MISMATCH` | 验证报告 metadata 字段非法 / XML 畸形、DTD/ENTITY/PI、testcase 形状非法、嵌套过深 / `classname::name` 重复（不静默合并）/ `junit.sha256` 不匹配 / `sourceDigest` 与目标源码快照不一致。失败不落库、不残留文件 |
| 422 | `INGESTION_ERROR` | ingestion 校验/构建抛出的 `IngestionError`（`details.upstreamCode` 为 ingestion 稳定 code） |
| 500 | `INTERNAL_ERROR` | 未预期错误；消息为通用中文，不包含 traceback/路径 |
| 503 | `SERVICE_UNAVAILABLE` | ingestion 包未合入/接口缺失；控制台未部署时 `/` 为 HTML |

### 3.1 端点

公共：

| 方法 | 路径 | 成功响应 |
| --- | --- | --- |
| GET | `/api/health` | 200 `{"status":"ok","service":"traceweave-platform","version":"0.2.0-alpha"}`（不泄漏 dataDir） |
| GET | `/api/projects` | 200 `{"projects":[ProjectSummary...]}`，**内置项目排最前**，其余按 `updatedAt` 倒序 |
| POST | `/api/projects` | 201 `{"project": Project}`；body `{name, description?, idPattern?, actor?}` |
| GET | `/api/projects/{pid}` | 200 `ProjectDetail`（见下） |
| GET | `/api/jobs/{jid}` | 200 `Job`；未知 404 |
| GET | `/api/projects/{pid}/audit?limit=50` | 200 `{"audit":[AuditEntry...]}`，最新在前，`limit` 1–500（额外便利端点） |
| GET | `/api/projects/{pid}/source-revisions/{sid}` | 200 `{"sourceRevision": SourceRevision}`（额外便利端点） |
| GET | `/api/projects/{pid}/evidence-revisions/{eid}` | 200 `{"evidenceRevision": EvidenceRevision}`（额外便利端点） |
| GET | `/api/projects/{pid}/verification-reports` | 200 `{"verificationReports":[VerificationReportSummary...]}`（不含 `cases`，新→旧） |
| GET | `/api/projects/{pid}/verification-reports/{vid}` | 200 `{"verificationReport": VerificationReport}`（含归一化 `cases`）；不存在/跨项目 404 |

项目与版本：

- `Project`：`{id,name,description,idPattern,createdAt,updatedAt,builtin,readOnly,builtinKey}`；`builtin/readOnly` 为布尔（普通项目 `false/false/null`，内置只读项目 `true/true/"self"`）。`idPattern` 为 `null` 或用户提供的正则字符串（创建时用 Python `re.compile` 做合法性验证）。`null` 表示由 ingestion 从 LLR 快照自动派生（展示层保持 `null`）。项目名 trim 后 1–120 字符，**重名（忽略大小写/首尾空白）返回 409**；`description` 最长 4000；`idPattern` 最长 512。
- `ProjectSummary`：`{id,name,description,updatedAt,builtin,readOnly,builtinKey,activeSummary}`；`activeSummary` 为 `null` 或与 `ProjectDetail.active` 同形（见下）。
- `ProjectDetail`：

```json
{
  "project": {"id":"prj_…","name":"…","description":"…","idPattern":null,"createdAt":"…Z","updatedAt":"…Z","builtin":false,"readOnly":false,"builtinKey":null},
  "sourceRevisions": [SourceRevision...],
  "requirementSnapshots": [RequirementSnapshot...],
  "evidenceRevisions": [EvidenceRevision...],
  "verificationReports": [VerificationReportSummary...],
  "active": null,
  "jobs": [Job...],
  "audit": [AuditEntry...]
}
```

  各列表均 newest-first（`createdAt` 倒序）；`jobs`、`audit` 最多内嵌最近 50 条。`active` 为 `null` 或：
  `{"evidenceRevisionId","sourceRevisionId","requirementSnapshotId","activatedAt","actor","studioUrl":"/studio/{pid}/index.html"}`。

- `SourceRevision`：`{id,status:"queued|running|ready|failed",displayName,filename,sha256,sizeBytes,preset,configName,buildType,generator,cmakeVersion,createdAt,updatedAt,error,summary}`。`configName` 为显式选择或 `null`；旧 schema v1 数据目录启动时自动向前补列 `source_revisions.config_name`。`source_scanned` 审计记录实际 preset/configName（以及去过的 `unwrappedRoot`）。
  - `preset` 为提交值，或未提交/`null` 时为 `"auto"`（仅显示用；传给 ingestion 的是 `null`，即 CMake 默认配置、不猜 preset）。
  - `buildType/generator/cmakeVersion` 顶层字段，未就绪为 `null`；`summary` 未就绪为 `null`，ready 后为 `{targetsTotal,targetsIncluded,translationUnits,headers,generated,excluded,uniqueSourceFiles}`；`error` 恒在（`null|string`）。
  - 归档上传时 `sha256`/`sizeBytes` 是原始归档的 SHA-256 与字节数（创建时即有）；`sourcePath` 导入时是复制后源码快照的确定性树摘要（相对路径+文件哈希）与快照文件总字节数（就绪后填充）。
- `RequirementSnapshot`：`{id,label,baseline,status:"staged|active|superseded",createdAt,counts:{top,high,low,links},files:[{role,filename,sha256,bytes}]}`。`label` 必填 1–160；`baseline` 可选最长 160；`files` 恰好四角色 `top/high/low/links`，每个 `{filename?,content}`，`content` 为 UTF-8 文本；服务端按 `content.encode("utf-8")` 原样存字节（BOM/CRLF 保留），`filename` 仅作元数据不用于落盘路径。校验失败同步返回 422，不产生任何快照/制品/审计。`status=failed` 仅预留于 DB 约束，API 永不返回（失败不落库）。
- `EvidenceRevision`：`{id,status:"queued|building|ready|failed",sourceRevisionId,requirementSnapshotId,createdAt,updatedAt,sourceLabel,requirementLabel,error,summary,isActive,verificationReportId}`。
  - `summary` 未 ready 为 `null`；ready 后固定形状：`{requirements,covered,gaps,coveragePct,validLocations,orphanReferences,totalAnnotations,issues,levels:{top,high,low,links,traceGaps,issues}}`，所有计数为整数，`coveragePct` 为 0–100 的 float（保留两位），`levels.*` 六键均为数字。仅当证据模型 `trace-model.extended.json` 含可选 `verification` 对象时，`summary` 额外带 `verification`（`present,schemaVersion,status,overallStatus,collected,trust:"self-reported-ci-artifact",signatureVerified:false,trustStatement,run,reportSha256,metadataSha256,sourceDigest,…,summary{…}`），旧模型形状不变。`isActive` 是与项目 `active` 指针比较得到的额外布尔；**激活后 `status` 仍为 `ready`**，以 `active` 指针 + `isActive` 区分。`verificationReportId` 为构建时链接的验证报告 ID 或 `null`（旧证据为 `null`）。
- `Job`：`{id,projectId,kind:"source_scan"|"evidence_build",status:"queued|running|succeeded|failed",progress:int 0–100,message,error:null|string,resultId:string|null,createdAt,updatedAt,startedAt:string|null,finishedAt:string|null}`。成功时 `resultId` 为对应 `sourceRevision.id` 或 `evidenceRevision.id`。
- `AuditEntry`：`{id,ts,actor,action,detail}`，`detail` **始终是 JSON object**（可能为 `{}`）。

写端点：

| 方法 | 路径 | body | 成功响应 |
| --- | --- | --- | --- |
| POST | `/api/projects/{pid}/source-inspections` | `{archiveBase64, archiveFilename, preset?}` 或 `{sourcePath, preset?}`（**二选一**） | 200 `{"inspection": {origin,filename,unwrappedTopDirectory,hasCMakeLists,cmakeListsPath,cmakeMinimumRequired,presetFile,presetError,presets[],preset,generator,generatorMultiConfig,configurations[],configurationsSource,defaultConfiguration,requiresConfigurationSelection,buildType}}`；只读静态预检，不执行 CMake、不创建版本/审计。未知预设等错误返回 400 `VALIDATION_ERROR`（`details.available`/`upstreamCode`）。 |
| POST | `/api/projects/{pid}/source-imports` | `{archiveBase64, archiveFilename, preset?, configName?, displayName?, actor?}` 或 `{sourcePath, preset?, configName?, displayName?, actor?}`（**二选一**） | 202 `{"sourceRevision": SourceRevision, "job": Job}`，后台 `source_scan`。`configName` 仅用于多配置生成器（如 Visual Studio），必须来自预检/实际工程配置；不传不会自动猜，单配置工程保持省略。 |
| POST | `/api/projects/{pid}/requirement-snapshots` | `{label, baseline?, files:{任意非空的 top/high/low/links 子集: {filename?,content}}, actor?}`；TOP/HLR/LLR 为 `ID,Content` 简化表或旧九列，links 仅旧三列 | 201 `{"requirementSnapshot": RequirementSnapshot, "project": ProjectDetail}`；`counts[省略角色]=0`，`files` 只列实际提交文件（含 `format/sha256/bytes/storedSha256/storedBytes`）；空 files 返回 400 |
| POST | `/api/projects/{pid}/requirement-snapshots/{sid}/activate` | `{actor?}`（可空 body） | 200 `{"project": ProjectDetail}`；已 active 幂等 200（不重复审计）；未知/跨项目 404 |
| POST | `/api/projects/{pid}/evidence-builds` | `{sourceRevisionId?, requirementSnapshotId?, verificationReportId?, generatedAt?, actor?}` | 202 `{"evidenceRevision": EvidenceRevision, "job": Job}`，后台 `evidence_build`。`verificationReportId` 必须属于本项目（否则 404）；其归一化 run 不可变且完整性校验通过，报告对应源码版本必须等于构建所选源码（否则 409 `VERIFICATION_SOURCE_MISMATCH`） |
| POST | `/api/projects/{pid}/evidence-revisions/{eid}/activate` | `{actor?}`（可空 body） | 200 `{"project": ProjectDetail}`；已 active 幂等 200（不重复审计）；非 ready / 制品损坏 409 |
| POST | `/api/projects/{pid}/verification-reports` | `{junitXml?, junitBase64?, metadata:{…}, sourceRevisionId?, actor?}`：`junitXml`（UTF-8 文本）与 `junitBase64` **二选一**；顶层未知字段 400 | 201 `{"verificationReport": VerificationReport}`。目标源码版本：显式 `sourceRevisionId`（不存在 404、未 ready 409）否则最新 ready（无则 409 `NO_READY_SOURCE_REVISION`）。`metadata.sourceDigest` 必须等于该源码版本快照的 `sha256:<64hex>`（否则 422 `SOURCE_DIGEST_MISMATCH`） |
| POST | `/api/projects/{pid}/copy` | `{name?, actor?}`（可空 body；未知字段 400） | 201 `{"project": Project}`（新 ID、`builtin:false,readOnly:false,builtinKey:null`，附 `activeEvidenceId` 为新证据 ID 或 `null`）。默认名 `原名 · 副本`（重名自动追加 ` 2`、` 3`…）；显式 `name` 重名 409 `CONFLICT`（`details.conflictingProjectId`）。未知项目 404 |
| GET | `/api/projects/{pid}/evidence-revisions/{eid}/model?kind=extended&download=1` | — | 200 裸模型 JSON（默认 extended 即 `trace-model.extended.json`）。`kind=base|extended|hierarchy`（额外）；`download=1` 加 `Content-Disposition: attachment; filename="traceweave-{eid}-{kind}.json"`；`Cache-Control: no-store`。未 ready 409，未知 404 |
| GET | `/api/projects/{pid}/evidence-revisions/{fromId}/diff/{toId}` | — | 200 裸 `traceweave.baseline-diff/v1` JSON（`summary`/`requirements`/`links`/`codeLocations`/`suspectCandidates`/`danglingRelations`/`dimensions`/`notComparable`/`warnings`；`old` 为 `fromId`，`new` 为 `toId`，方向固定）。两端必须属于同项目（跨项目/未知 404 `NOT_FOUND`）且状态均为 `ready`（否则 409 `CONFLICT`，`details.status/side/evidenceRevisionId`）；制品缺失/损坏或模型结构非法同样 409 `CONFLICT`（`details.reason/path` 或 `details.artifact`）。只读：不改 active/审计/制品，无缓存副作用，`Cache-Control: no-store`。`fromId == toId` 返回零差异。 |
| GET | `/api/projects/{pid}/evidence-revisions/{eid}/review-package[?compareTo={old_eid}]` | — | 200 `application/zip`，`Content-Disposition: attachment; filename="TraceWeave-review-{safe-short-project}-{eid}.zip"`（纯 ASCII），`Cache-Control: no-store`。`eid` 必须属于本 `pid` 且 `ready`（未知/跨项目 404；未就绪 409，`details.status`）。查询参数白名单仅 `compareTo`（其它/重复/空白/超长 400 `VALIDATION_ERROR`）；`compareTo` 为同项目另一 `ready` 版本时旧侧为它、新侧为当前 `eid`，附 `baseline-diff.json` 与 `manifest.compareTo`（未知/跨项目 404、未就绪 409 `details.side="compareTo"`）；允许同 ID 零差异。每次确定性 on-demand 生成，只读无副作用、不缓存；制品缺失/损坏 409，意外异常 500 通用错误不泄漏堆栈。包结构与边界见 `platform/docs/REVIEW-PACKAGE.md`。 |

`source-imports` 细节：
- `archiveBase64` 为纯 base64（忽略空白；不要 data URL 前缀），`archiveFilename` 必填且扩展名为 `.zip` / `.tar.gz` / `.tgz` / `.tar`（也接受 `.tar.bz2`/`.tbz2`/`.tar.xz`/`.txz`），其它 400。归档字节按 SHA-256 内容寻址保存到 `data-dir/blobs/archives/{sha256}.bin`；解压/复制在后台完成。
- `sourcePath` 仅在启动时给了 `--allow-source-root` 才启用；路径 `resolve(strict=True)` 后必须存在、是目录且位于某个白名单根的 realpath 之内（符号链接逃逸会解析到根外而拒绝）。未启用或越界统一 400（`details.reason` 为 `source_path_disabled` / `outside_allowed_roots` / `not_found` / `not_directory`）。
- `preset` 可选，最长 64，只允许 `[A-Za-z0-9_.:-]`；`displayName` 可选最长 160；都只作展示/透传，不用于落盘路径。
- 归档/源码快照的跳过规则：目录名 `.git .hg .svn .idea .vscode __pycache__ .cache .mypy_cache .pytest_cache .tox node_modules CMakeFiles .venv venv`、`cmake-build-*`，以及**包含 `CMakeCache.txt` 的目录（CMake build tree）**；文件 `.DS_Store`、`Thumbs.db`、源码树的 `CMakeCache.txt`。其它文件（含 `CMakePresets.json`、头文件、脚本、测试数据）保留。归档/源码树中的符号链接、硬链接、设备、FIFO 等非普通文件一律不落地（归档直接拒绝并令作业失败；`sourcePath` 树中静默跳过并计数）。

`evidence-builds` 选择规则（省略时）：
- `sourceRevisionId`：取最新 `ready` 源码版本；`requirementSnapshotId`：取最新 `staged` 或 `active` 的需求快照。没有可用源码/快照返回 409。显式传入时：ID 必须属于本项目（否则 404）；源码必须 `ready`（否则 409）；需求快照只要不是 `failed` 即可（允许对旧的 `superseded` 快照重建，便于回滚/重现）。`generatedAt` 可选字符串（≤64，无控制字符）原样传给 ingestion；不传则 `null`。
- 构建失败只把**新建的**该 `EvidenceRevision` 标为 `failed` 并写入 `error`，**绝不改变** `active` 指针或旧证据；干净失败不留下证据制品目录。构建成功也不会自动激活。
- 激活证据时在同一事务内：校验证据 `ready`、基础/扩展模型（及 overlay）存在且结构合法 → 对应需求快照置 `active`，其它非 failed 快照置 `superseded` → 项目 `active_evidence_id/activated_at/actor` 更新 → 写审计。旧证据保留 `ready`，可通过再次调用其 activate 回滚。失败时事务回滚/不修改 active。

### 3.2 状态机与审计动作

```
SourceRevision:    queued → running → ready | failed
RequirementSnapshot: staged → active ⇄ superseded
EvidenceRevision:  queued → building → ready | failed        (active 指针独立；ready 证据才可被激活)
Job:               queued → running → succeeded | failed
Project.active:    null ⇄ evidenceRevisionId (仅 ready 证据)
```

审计动作（`action`）：`create_project`、`project_copied`、`source_import_started`、`source_scanned`、`source_scan_failed`、`snapshot_imported`、`snapshot_activated`、`evidence_build_started`、`evidence_ready`、`evidence_build_failed`、`evidence_activated`、`verification_report_imported`、`builtin_project_seeded`、`builtin_project_upgraded`、`job_interrupted`。写请求的 `actor` 记录为该请求体中的 `actor`（缺省 `local-user`）；后台系统动作（扫描完成/构建完成/失败/重启中断、内置项目种入/升级）actor 为 `system`。审计只含 ID/哈希/计数/状态等有界元数据，不含 JUnit 正文、用例列表或原始日志。

### 3.2.1 CI 验证报告（自报工件）与单一验证模型

**信任边界**：验证报告属于**自报 CI 工件**。平台只校验格式、大小、用例形状、`junit.sha256`（等于实际上传 JUnit 字节的 SHA-256）、`metadata` 字段、重复 `testId` 以及 `metadata.sourceDigest` 与目标源码快照内容摘要的一致性；**不验证工件由谁生成、是否被篡改、是否真的在 CI 运行过**。所有公开投影带 `trust:"self-reported-ci-artifact"`、`signatureVerified:false` 与 `trustStatement`；任何验证结果都不是认证、合规批准或验证充分性结论。

**metadata（`traceweave.ci-verification-metadata/v1`）**：必填 `schemaVersion, repository(owner/name), commit(40/64 hex), ref(refs/…), workflow, runId(正整数), runAttempt(正整数), job, producer, generatedAt(ISO-8601 UTC，Z 或 +00:00), runnerOs, pythonVersion, sourceDigest(sha256:<64 小写 hex>), junit:{filename(纯文件名 .xml), sha256(裸 64 位小写 hex)}`。`runId/runAttempt` 可传字符串或整数；允许扩展字段（如 `workflowFile/suites`），整个 metadata 规范 JSON ≤256 KiB。

**JUnit 约束**：仅 UTF-8；根 `<testsuites>` 或 `<testsuite>`；suite 嵌套 ≤4 层；`testcase` 必须有非空 `name`（≤512）与 `classname`（≤768），`classname` 必须是仓库相对位置（不得以 `/`、`\\`、盘符开头，不得含 `..` 段或控制字符）；`testId = f"{classname}::{name}"`，重复 `testId` 整份拒绝（不静默合并）。状态映射：有 `<error>` → `error`；否则 `<failure>` → `failed`；否则 `<skipped>` → `skipped`；否则 `passed`（同一 testcase 的多个 failure/error 子元素聚合，`error` 优先）。`time` 非负有限数字则记 `durationSeconds`，否则 `null`。`<system-out>/<system-err>/<properties>` 被忽略且永不存储；仅保留有界（≤400 字符）的 failure/skip 消息，并去除 ANSI 转义/控制字符/本地绝对路径（替换为 `<path>`）。禁止 `<!DOCTYPE`、`<!ENTITY`、其他 DTD 声明与处理指令；注释与 CDATA 允许；原始 JUnit 字节 >8 MiB 或 testcase >20000 拒绝。空报告合法但状态为 `empty`，绝不显示为 `passed`。

**归一化 run（`normalized.json`，内部/引擎输入 `traceweave.verification-run/v1`）**：`{schemaVersion, reportSha256, junitSha256, metadataSha256, sourceDigest, repository, ref, commit, producer, workflow, runId, runAttempt, job, runnerOs, pythonVersion, generatedAt, cases:[{testId, classname, name, suite?, status, durationSeconds, message}]}`。`reportSha256` 为 JUnit XML 字节的 SHA-256；`metadataSha256` 为落盘规范 metadata 字节的 SHA-256。

**持久化**：每个报告不可变保存于 `projects/<pid>/verification-reports/<vid>/{junit.xml,metadata.json,normalized.json}`（staging → 原子 rename，先发布目录后事务写库，失败回滚清理）；DB 表 `verification_reports` 保存哈希、`metadata_json`、`normalized_json`、`normalized_sha256`、目标 `source_revision_id`、计数/状态、创建者与时间。没有修改/删除报告的 API。构建证据时服务重新校验 `junit.xml`/`normalized.json` 字节哈希与记录一致，被篡改即 409 拒绝。

**公开形状**：

- `VerificationReportSummary`：`{id,projectId,sourceRevisionId,reportSha256,junitSha256,metadataSha256,sourceDigest,repository,ref,commit,producer,workflow,runId,runAttempt,job,runnerOs,pythonVersion,generatedAt,counts:{total,passed,failed,error,skipped},status:"passed|failed|skipped|incomplete|empty",createdAt,createdBy,trust,signatureVerified,trustStatement}`。
- `VerificationReport`：上述全部字段 + `cases`（归一化用例列表）。项目详情 `verificationReports` 仅含 summary 列表。
- `EvidenceRevision.summary.verification`（仅当模型含 `verification`）：`{present:true,schemaVersion,status:"collected|not-collected",overallStatus:"passed|failed|incomplete|not-collected|no-tests",collected,trust,signatureVerified,trustStatement,run,reportSha256?,metadataSha256?,sourceDigest?,commit?,…,summary:{status,mappedRequirements,passedRequirements,failedRequirements,pendingRequirements,testCasesTotal,passed,failed,error,skipped,mappedCases,unmappedCases}}`。

**单一模型与透传**：构建证据时 `verificationReportId` 被写入构建 payload 与 `evidence_revisions.verification_report_id`；后台读取不可变 `normalized.json` 并校验后，作为 `verification_run=` 经 `RealPipeline` → `ingestion.build_evidence_bundle(..., verification_run=...)` → engine `build --verification-run <file>` 进入模型。模型顶层可选 `verification`：`{schemaVersion:"traceweave.verification/v1", status, links, cases, run, summary}`（详见 engine 文档/模型本身）。若指定了报告但管线未产出验证投影，或投影的 `reportSha256/sourceDigest` 与报告不一致，构建失败（不发布半成品）。未指定报告时旧行为与旧模型字段完全不变。

**coverage 验证口径**（仅模型含 `verification` 时出现，旧模型输出逐键不变；不影响 A–E）：

- 顶层 `verification` = 上述 summary 投影 + `counts:{testCases:{total,passed,failed,error,skipped,mapped,unmapped},requirements:{total,passed,failed,pending,unmapped,no-tests,not-collected}}` + `requirements:{<reqId>:{status,trust,signatureVerified,linked,mapped,testIds,tests:[{testId,status,durationSeconds}]}}`（含全部有效需求）+ `notes` + `disclaimer`；`summary.verification` 为去掉 `requirements/notes/disclaimer` 的概览。
- 每行 `rows[].verification` 与顶层 `requirements[reqId]` 同对象。状态：未采集运行（`status:"not-collected"`，无 `run`）→ 全部 `not-collected`；有用例映射：任一 `failed/error` → `failed`，全部 `passed` → `passed`，否则（仅有 skipped 或混合）→ `pending`；无用例映射但有静态 `@verifies` 链接 → `pending`；无链接且已采集用例数 >0 → `unmapped`；无链接且用例数为 0 → `no-tests`。失败/错误/跳过/未映射/未采集**绝不**显示为 `passed`；`@verifies` 静态链接与用例结果不进入 `codeLocations`、`lowLevel.coveragePct`、缺口或孤立引用统计。

**审阅包**：模型含 `verification` 时，`manifest.json` 新增 `verification`（同一自报摘要 + `run`、原始 `reportSha256`/`metadataSha256`/`sourceDigest`、`rawJunitIncluded:false`、`rawLogsIncluded:false`、信任声明与 `note`），`statistics.verification` 给出概览，`limitations` 增加自报/非充分性声明；`summary.html` 增加「CI 验证结果（自报工件）」章节（总体状态、用例计数、需求通过/失败/待定/已链接列表、原始工件哈希、`trust` 与 `signatureVerified=false`）。原始 JUnit/metadata 与 stdout/stderr 不写入审阅包。

### 3.2.2 内置只读自管理项目与复制

- 发布包/仓库可随附 `builtin/self_project/`（生成脚本产出）；`manifest.json`（`traceweave.builtin-self-project/v1`）含 `seedId`、`project/sourceRevision/requirementSnapshot/evidenceRevision` 字段与目录、可选 `verificationReports`、以及覆盖全部数据文件的 `files:[{path,sha256,sizeBytes}]` 清单。加载器逐文件校验路径包含/非符号链接/大小/SHA-256，并校验 `sourceRevision.snapshotDigest`（及可选 `sha256`）等于 `source/` 目录的 self_digest 快照摘要、内置验证报告哈希与 `sourceDigest`；任何缺失/篡改/格式错误只记警告并跳过种入（服务仍正常启动，用户项目可用）。
- 种入为固定 ID：项目 `prj_builtin_self`、源码 `src_builtin_self`、需求 `req_builtin_self`、证据 `ev_builtin_self`、可选验证报告 `ver_builtin_self`；文件复制到标准 `projects/prj_builtin_self/...` 布局（整目录 staging → 备份旧目录 → 原子 rename → DB 事务；DB 失败恢复旧目录/清理新目录，无半成品/陈旧 tmp）。
- `seedId` 与现有内置项目一致且关键制品存在时为幂等 no-op（`up_to_date`）；`seedId` 变化时在同一项目 ID 下整体替换内置子记录与制品（旧临时文件随目录替换消失），追加 `builtin_project_upgraded` 审计（含 `previousSeedId`），保留原 `builtin_project_seeded` 等历史；用户项目、其制品与审计完全不受影响。若内置名称已被用户项目占用或固定 ID 被非内置项目占用，则跳过种入并告警，不覆盖用户数据。
- 内置项目只读：所有写接口（源码导入、需求快照导入/激活、证据构建、证据激活、验证报告导入）返回 **403 `BUILTIN_PROJECT_READONLY`**，`details={projectId:"prj_builtin_self",builtinKey:"self"}`；只读预检 `source-inspections`、GET 详情/模型/coverage/review-package/审计与复制允许。
- 复制：`POST /api/projects/{pid}/copy` 对任意项目执行深拷贝（内置项目同样允许）：新项目 `prj_*`、新源码/需求/证据/验证报告 ID，全部制品目录逐文件复制到新项目自己的目录（重写所有 rel 路径；不复用或引用源项目可变路径）；源项目未完成（queued/running/building）的版本不复制。新项目 `active_evidence_id` 指向映射后的新证据（原项目无 active 时 `null`），需求状态随之校正为激活/替代；不复制 jobs/审计历史，只在新项目写入 `project_copied` 审计（`sourceProjectId,newProjectId,name,activeEvidenceId`）。副本 `builtin:false,readOnly:false`，可继续导入验证报告、构建证据、激活与再次复制；源项目文件与 DB 不变。源项目 ready 制品缺失时 409 `CONFLICT`（`details.artifact`），不产生半拷贝。

### 3.3 旗舰托管 `/studio/{pid}/...`

- `GET /studio/{pid}/` 或 `/studio/{pid}` → `302` 到 `/studio/{pid}/index.html`。
- `GET /studio/{pid}/index.html`：项目不存在 → 404 友好 HTML；项目存在但无 active 证据 → **409 友好 HTML**（提示先在项目中心激活）；有 active 但 `--studio-dist` 下无 `index.html` → **503 友好 HTML**（提示 `cd studio && npm ci && npm run build`）；否则返回该目录的 `index.html`（`Cache-Control: no-store`，CSP 允许内联脚本/样式以兼容 Vite 单文件构建）。
- `GET /studio/{pid}/trace-model.json` → active 证据的 `trace-model.json`；`trace-model.extended.json` → active 的 `trace-model.extended.json`；`hierarchy-model.json` 与 `hierarchy-demo.json` → active 的 `hierarchy-overlay.json`。这些路径**总是**覆盖 `studio/dist` 内同名演示文件，`Cache-Control: no-store`；无 active → 404 JSON `NO_ACTIVE_EVIDENCE`。
- 其它 `/studio/{pid}/<path>` 从 `--studio-dist` 安全静态服务（含 `onboarding/*` 等相对 fetch 资源）；`index.html` 之外的 HTML/静态资源不强制要求 active；拒绝 `..`/编码穿越/符号链接逃逸/未知文件 404。
- 现有旗舰前端通过相对 `./trace-model.json` 与 `./trace-model.extended.json` fetch（`studio/src/data/model.ts`、`studio/src/views/Lineage.tsx`），所以打开 `/studio/{pid}/index.html` 即可命中上述动态模型；其构建产物内嵌的 `hierarchy-model.json` 用于内联层级数据，运行时若新增对应 fetch 也由上述覆盖支持。
- **真实/演示模式**：`studio` 前端按模型 `demo` 布尔值条件渲染。`demo:true` 仅用于内嵌/合成 demo（保留原合成演示徽标、`SSY-LLR-003` 默认与 demo QA 276/276）；`demo:false`（真实 ingestion 输出）显示真实 `project.name`/用户或中性基线（省略 baseline → `Imported snapshot`）、「当前项目快照 / 本地导入 · 非认证证据」，不显示合成演示文案。默认追溯目标由已加载模型推导（`defaultStudioTarget`：模型确有 `SSY-LLR-003` 时保留旧默认，否则按需求顺序首个有 linked 代码锚点的需求，空模型显示明确空态）；请求 ID 前缀、代码 token 高亮、孤立引用判定、聚焦示例、命令面板提示均动态读取模型，不依赖 `SSY-LLR-` 前缀。集成验收（ADM + ACME 非 SSY 项目）见 `platform/docs/E2E-ACCEPTANCE.md`。

### 3.4 项目中心静态服务

- `GET /`、`GET /console/`、`GET /console/index.html` → `platform/console/index.html`；`/styles.css`、`/app.js` 等根级资产与 `/console/<同名>` 都映射到 console 目录；其它 console 下文件按相对路径服务；未知路径 404 JSON（SPA 请用 hash 路由，不做 history fallback）。
- 目录不存在或 `index.html` 缺失 → `GET /` 返回 503 中文友好 HTML。MIME 正确；HTML 响应带较严格的 CSP（`script-src 'self'`，样式允许 inline），API 与模型响应仅 `no-store` 等安全头。

## 4. 样例 curl 流程

```bash
BASE=http://127.0.0.1:4320
curl -s $BASE/api/health

# 1) 建项目
PID=$(curl -s -X POST $BASE/api/projects -H 'Content-Type: application/json' \
  -d '{"name":"ADM 演示","description":"真实 CMake + 三层需求"}' | python3 -c 'import sys,json; print(json.load(sys.stdin)["project"]["id"])')

# 2) 上传真实源码归档（zip 根目录含 CMakeLists.txt；preset 可省略，省略时用 CMake 默认配置）
ARCHIVE_B64=$(python3 -c 'import base64;print(base64.b64encode(open("adm-src.zip","rb").read()).decode())')
curl -s -X POST $BASE/api/projects/$PID/source-imports -H 'Content-Type: application/json' \
  -d "{\"archiveBase64\":\"$ARCHIVE_B64\",\"archiveFilename\":\"adm-src.zip\",\"preset\":\"adm-core\"}"
# → 202 {"sourceRevision":{...,"id":"src_…","status":"queued"},"job":{"id":"job_…"}}
# 轮询作业直到 succeeded：
curl -s $BASE/api/jobs/<jobId>

# 3) 需求快照：四份 CSV 按原始 UTF-8 文本提交（下面用 jq 读原始文件；没有 jq 可用 python 构造同样 JSON）
jq -n --rawfile top TOP_Snapshot.doors.csv --rawfile high HLR_Snapshot.doors.csv \
      --rawfile low LLR_Snapshot.doors.csv --rawfile links TRACE_LINKS.doors.csv \
  '{label:"ADM 基线 A", baseline:"FLIGHT-ACCEPTANCE-A", files:{
     top:{filename:"TOP_Snapshot.doors.csv",content:$top}, high:{filename:"HLR_Snapshot.doors.csv",content:$high},
     low:{filename:"LLR_Snapshot.doors.csv",content:$low}, links:{filename:"TRACE_LINKS.doors.csv",content:$links}}}' \
  | curl -s -X POST $BASE/api/projects/$PID/requirement-snapshots -H 'Content-Type: application/json' --data-binary @-
# → 201 {"requirementSnapshot":{"id":"req_…","status":"staged","counts":{"top":4,"high":8,"low":12,"links":25},...},"project":{...}}
# 注意：用程序读 CSV 文本时不要做换行符转换（read_text 会把 CRLF 变成 LF，导致 ingestion 拒绝）；
# 应使用原始字节 decode("utf-8")（如 Python: path.read_bytes().decode("utf-8")）。

# 4) 构建证据（省略 version id → 自动取最新 ready 源码 + 最新 staged/active 需求快照）
curl -s -X POST $BASE/api/projects/$PID/evidence-builds -H 'Content-Type: application/json' -d '{}'
# → 202 {"evidenceRevision":{"id":"ev_…","status":"queued"},"job":{...}}；轮询 job → succeeded

# 5) 激活（只有 ready 证据能激活；再次激活旧版可回滚）
curl -s -X POST $BASE/api/projects/$PID/evidence-revisions/<eid>/activate \
  -H 'Content-Type: application/json' -d '{"actor":"alice"}'

curl -s $BASE/api/projects/$PID | python3 -m json.tool | less
curl -s -OJ "$BASE/api/projects/$PID/evidence-revisions/<eid>/model?download=1"
# 浏览器打开 http://127.0.0.1:4320/studio/$PID/index.html （或项目中心里的旗舰入口）
```

`sourcePath` 模式示例（启动时加了 `--allow-source-root examples`）：

```bash
curl -s -X POST $BASE/api/projects/$PID/source-imports -H 'Content-Type: application/json' \
  -d '{"sourcePath":"examples/cmake-adm","preset":"adm-core","displayName":"ADM 示例源码"}'
```

## 5. 数据目录、备份与恢复

```
<data-dir>/
  platform.sqlite3 (+ -wal/-shm)          # projects, revisions, jobs, audit_log；WAL 模式
  projects/<pid>/
    source-revisions/<sid>/snapshot/...   # 过滤后的不可变源码快照（复制/解压后原子 rename 发布）
    source-revisions/<sid>/scan.json      # ingestion scan 文档（ready 后才存在）
requirement-snapshots/<rid>/files/{top,high,low,links}.csv   # 旧格式为原始字节；简化格式为规范化九列；省略角色为仅表头占位
    requirement-snapshots/<rid>/validation.json                  # ingestion 校验结果（含 warnings/idPattern）
    evidence-revisions/<eid>/trace-model.json
    evidence-revisions/<eid>/trace-model.extended.json
    evidence-revisions/<eid>/hierarchy-overlay.json
    evidence-revisions/<eid>/build-info.json
    verification-reports/<vid>/junit.xml       # 自报 CI 工件原始字节（不可变，= reportSha256）
    verification-reports/<vid>/metadata.json   # 规范化 metadata（metadataSha256 覆盖）
    verification-reports/<vid>/normalized.json # traceweave.verification-run/v1 归一化 run（normalized_sha256 覆盖）
  blobs/archives/<sha256>.bin             # 内容寻址的归档原始字节
  tmp/                                    # 进行中的暂存目录；启动时清空
```

- 文件制品按版本 ID 分开存放，写入采用“同目录临时文件/暂存目录 → `os.replace` 原子 rename → 事务提交”的顺序，不原地修改已就绪制品；DB 事务为 `BEGIN IMMEDIATE`（进程内 RLock 序列化单连接，SQLite WAL + 外键开启）。
- **备份**：停止服务（Ctrl-C，等待正在进行的作业结束/中断），整体复制 `<data-dir>`（包含 `platform.sqlite3` 及 `-wal/-shm`、`projects/`、`blobs/`）；或使用 `sqlite3 <data-dir>/platform.sqlite3 ".backup 'backup.sqlite3'"` 后再复制 `projects/`、`blobs/`。推荐停服冷备。
- **恢复**：把复制的整个目录放回同一个 `--data-dir`（或新目录并让 `--data-dir` 指向它）后启动。若只恢复 DB 而丢失制品，ready 证据在激活/读取模型时会因制品缺失返回 409/404，不会把损坏版本设为 active。
- **崩溃恢复**：启动时 `tmp/` 清空；所有留在 `jobs.status IN ('queued','running')` 的作业被标为 `failed`（`error` 说明服务在作业完成前重启），对应的 `queued/running` 源码版本/`building` 证据版本也标为 `failed` 并清理未发布完的暂存快照/制品；写 `job_interrupted` 审计。**选择不自动重排队**：CMake 配置会执行项目代码，而且未提交的中间态不应在用户不知情时重跑；用户重新发起导入/构建即可。已 `ready` 的版本与 `active` 指针不受重启影响，重启后继续服务。
- SQLite schema 用 `CREATE TABLE IF NOT EXISTS` / `CREATE TRIGGER IF NOT EXISTS` 幂等初始化（当前 `PRAGMA user_version=3`；v1/v2 旧库启动时自动向前补齐 `source_revisions.config_name`、`projects.builtin_key/builtin_seed_id`、`evidence_revisions.verification_report_id`、`verification_reports` 表及其 `normalized_sha256` 列，不破坏旧数据）；`audit_log` 的 UPDATE/DELETE 触发器强制只追加。项目当前不支持通过 API 删除；手工清理数据目录时请整体处理。内置项目可在启动时按 `seedId` 自动重建/升级。

## 6. 与 ingestion 的接口（`traceweave_platform.ingestion`）

本后端在 `pipeline.RealPipeline` 中**惰性导入** `traceweave_platform.ingestion`（因此无 ingestion 时 API/存储/测试仍可导入运行）；调用契约（与 platform-ingest 确认的最终接口）：

```python
from traceweave_platform.ingestion import (
    IngestionError, scan_source, validate_requirements, build_evidence_bundle, derive_id_pattern,
)

scan = scan_source(source_dir, *, preset=None, generated_at=None, build_dir=None)  # -> traceweave.project-scan/v1 dict
result = validate_requirements(files: Mapping[str, bytes])
# -> {"counts":{"top","high","low","links"},"warnings":[...],"idPattern":"<regex>","idPatternSource":"derived"}
summary = build_evidence_bundle(*, source_dir, scan, requirement_files, out_dir,
                                project_name, baseline=None, id_pattern=None, generated_at=None,
                                verification_run=None)
# 写出 trace-model.json / trace-model.extended.json / hierarchy-overlay.json；返回 summary dict
# （顶层 requirements, covered, gaps, coveragePct, validLocations, orphanReferences,
#   totalAnnotations, issues, levels{top,high,low,links,traceGaps,issues}, files, warnings, ...）
# verification_run 为已校验的 traceweave.verification-run/v1 映射：写入 staging 文件并传给 engine `build --verification-run`；省略时行为不变。
```

- `IngestionError(code, message, details)` 属性由 `pipeline._wrap_ingestion_error` 转成我方 `IngestionError`（HTTP 422，`details.upstreamCode=code`）或作业 `error` 文本；未预期异常只记日志并给出通用错误，不泄漏堆栈。
- 后端传给 `build_evidence_bundle` 的 `scan` 是 `scan_source` 返回的 dict 原样（存入 `scan.json` 再读回）；`requirement_files` 是每角色已持久化 CSV 文件的路径；`source_dir` 是 data-dir 内快照；`project_name`、`baseline`、`id_pattern`（项目 `idPattern`，`null` 时由 ingestion 从 LLR 派生）、`generated_at` 来自请求。
- 后端校验输出：`trace-model.json` 必须符合 `traceweave/v1`（数组/对象字段和 `stats.requirements`、`stats.coveragePct` 数字；`sources` 接受真实 engine 的 object 或旧式 array），`trace-model.extended.json` 是 base 加 `hierarchy` 对象且与 `hierarchy-overlay.json` 一致（overlay 可选）；不满足则视为构建失败、不发布、不影响 active。
- 如果将来 ingestion 缺失或不完整：需求快照接口返回 503 `SERVICE_UNAVAILABLE`（信息提示未合入 ingestion），源码/证据后台作业失败并在 job.error 中给出清晰提示。合入 `platform-ingest` 分支的 `platform/traceweave_platform/ingestion/` 即接通（同一 `PYTHONPATH=platform`）。

## 7. 测试与验证记录

测试仅用 stdlib `unittest`，位于 `platform/tests/`（`fakes.FakePipeline` 实现同一三函数契约，后端/API 与 diff 测试不依赖 CMake）。运行：

```bash
PYTHONPATH=platform python3 -m unittest discover -s platform/tests -t platform -v
```

**实际结果（合入安全加固、R6 审阅质量包与覆盖工作台 R4 后）：`Ran 185 tests — OK`**（原平台 96：`test_platform.py` 34 个 = 原 32 个 + 2 个只读 diff 端点测试，`test_diffing.py` 62 个；安全审计 `platform/tests/security_audit` 34 个；R6 `test_review_package.py` 24 个 = 18 个纯函数/builder/verifier + 6 个 HTTP API 只读/错误；R4 新增 `test_coverage.py` 31 个 = 22 个真实模型/选项/畸形/规模纯派生测试 + 9 个真实 HTTP 只读/过滤/错误测试）；另真实 ingestion `platform/tests/ingestion` **32 tests OK**。浏览器 UI 检查 `node platform/console/tests/ui_check.mjs` **172/172 PASS**（原 135 + 37 项覆盖与缺口工作台；mock coverage 端点复用真实纯模块）。原后端 32 个测试的覆盖：

- 空项目 create/list/detail、400 校验（name/description/idPattern/actor）、重名 409、多项目隔离、updatedAt 排序、UTF-8 `ensure_ascii=False`；
- 归档上传（zip 与 tar.gz）后台 `source_scan` 状态流转、跳过 `.git`/build 规则、内容寻址 blob、scan.json、preset/displayName；
- `sourcePath` 默认禁用、白名单根、越界/不存在/非目录/符号链接逃逸拒绝、真实复制快照与树摘要；
- 归档请求校验、坏 ZIP、路径穿越（`../`、绝对路径、`a/../../`）、ZIP 符号链接、解压大小与成员数上限、失败清理与失败后仍可重新导入；
- 需求快照 201 计数/文件字节不可变（含 BOM/CRLF）、422 ingestion 失败零半写、请求形状 400、意外异常 500 不泄漏、需求快照 `staged→active→superseded` 与幂等/回滚；
- evidence 默认/显式选择、`generatedAt`、summary 字段、model `extended/base/hierarchy` 与下载、激活/回滚/幂等、`isActive`、`activeSummary`、失败构建不改 active、意外管道异常被包含、损坏制品拒绝激活、重试恢复、跨项目 ID 404；
- 重启持久（项目/版本/active/模型/审计）、重启恢复中断作业（failed 不重排队）、手动驱动队列；
- 上传/请求 body 上限 413、Content-Type/JSON 解析 400、405 与方法/无 CORS、安全头、静态 console 与路径穿越、缺失 console 503 友好、studio 重定向/无 active 409 友好/四模型覆盖/静态资源/穿越拒绝、缺 studio-dist 503 但模型仍可用；
- 审计只追加（DB 触发器拒绝 UPDATE/DELETE）、actor 记录与审计动作。

**基线差异端点（2 个新增后端测试）**：用带小型真实 hierarchy overlay 的 `_RichDiffPipeline` 对同项目两次 ready 构建比较：第二版仅改一条 LLR 正文 → `requirementsChanged=1`、`totalChanges=1`、`suspectCandidateCount=2`（1 条层次链接 + 1 条代码锚点，均 `unconfirmed`），`changes.text.old/new` 完整；反向旧新互换；同版本零差异且输出确定；GET 前后项目详情/active/审计/制品字节完全相同；未知/跨项目/非 ready（queued/building）返回稳定 404/409，损坏/非法模型 409 并带 `reason`/`artifact` 详情。真实 HTTP 端到端结果见 `platform/docs/E2E-ACCEPTANCE.md`。

**R6 审阅质量包（24 个新增测试：18 纯函数/verifier + 6 HTTP API）**：ZIP 固定条目/角色/flags 与独立 `SHA256SUMS`/manifest 复算；改任意文件（含重算 SHA256SUMS/伪造 certified/SHA256SUMS 自身）校验失败；带审计/diff 的同输入重复构建、跨机器路径副本同字节；无 now/数据目录绝对路径；`codeContents` 从 base/extended 与非空嵌套彻底移除（秘密 token 不出现在任何条目），原始/脱敏 SHA 与原文件字节正确且源目录/输入未变；矩阵 BOM/列/TOP→HLR→LLR→ID 排序/base 回退/锚点计数/RFC4180 引号换行/公式注入前缀 `'`；HTML 全动态文本转义（script/img onerror/svg/iframe 不可执行）+ CSP `default-src 'none'` 离线无外部资源；可选审计最多 200 条、截断标记、绝对路径脱敏；可选 `baseline-diff.json` 仅 `compareTo` 时存在、等于 `derive_baseline_diff`、旧→新方向/反转/自比较零差异/注入引擎收到原始模型；缺失/损坏 409 错误稳定；verifier 拒绝 Zip slip/绝对/反斜杠/重复/缺失；ASCII 文件名回退；HTTP 头/文件名/确定性/只读（详情、审计、制品字节不变）；`compareTo` 编码/排除自比较 UI 见 console；未知跨项目 404、not ready 409、参数白名单 400、损坏 409、意外 500 通用无堆栈。样例 `platform/docs/sample-review-package.zip` SHA-256 `75c78f808dfab91e59e191dd04b5358e6cef9a1772db4cc3b3a79abffa1940e6` 两次生成同字节、`verify_review_package`/CLI 通过。完整说明见 `platform/docs/REVIEW-PACKAGE.md`。

**R4 覆盖与缺口工作台（31 个新增测试）**：纯模块只用 stdlib、输入不改、输出确定性；真实 extended demo 汇总 24 条（TOP4/HLR8/LLR12）、LLR 10 标注/2 声明缺口/83.3%、有效锚点 14/全部标注 15、孤立引用 1（独立分组、不是需求行）、层间缺口 1（HLR-008，不改变 LLR 覆盖）、issues 1、测试证据未采集；base-only 与空 overlay 标 `not-present` 且 `traceGaps/counts.traceabilityGaps=null` 而非零；GTest canonical 可选计数不生成通过率；多锚点、顺序无关、`stats/gaps` 不被信任、非 `@satisfies` 不计有效、half-up 百分比、视图/大小写不敏感搜索/层级/分页/非法参数/畸形模型（`CoverageError` 稳定 code）、XSS 原文保留、6000 需求规模。HTTP：ready 200 全量、view/level/q/limit/offset 过滤、未知/重复/非法查询 400 无泄漏、未知/跨项目 404、未就绪 409、损坏/缺失制品 409、只读（详情/审计/制品 SHA 前后相同）、不可信标题以 JSON 返回。完整契约与 UI 说明见 `platform/docs/COVERAGE.md`。

**真实服务/浏览器验收（integration，2026-12-22）**：`platform/tests/e2e/real_acceptance.py` 真实 HTTP 工作流 `ok:true`（ADM zip + sourcePath、ACME、第二快照 diff、重启持久）；`browser_acceptance.mjs` **67/67 PASS**：真实 `demo:false` 旗舰不再显示合成演示标签（ADM 页头/总览显示 `ADM Real Input Acceptance` / `FLIGHT-ACCEPTANCE-A`；省略 baseline 的 sourcePath 项目输出中性 `Imported snapshot`），ACME 非 SSY 项目点击追溯工作台动态默认 `ACME-SRS-001` + `src/engine.c:acme_next @satisfies ACME-SRS-001`，五视图正常；原旗舰 demo QA 276/276 仍通过。截图 `platform/docs/preview-e2e-*.png`，细节 `platform/docs/E2E-ACCEPTANCE.md`。

另做了**真实 ingestion 临时合入烟测**（未写入本分支源码；把本分支 `platform/traceweave_platform` 与 platform-ingest 分支 `feat/platform-ingest` 的 `da676b2`（含 `ingestion/`）复制到 `/tmp` 临时目录，符号链接冻结的 `engine/project_import/hierarchy` 与 `examples`）：

- 真实 CMake 配置（`examples/cmake-adm`, `preset=adm-core`）→ `source_scan` succeeded，`generator=Ninja`, `cmakeVersion=4.3.3`, `buildType=Release`，summary `targetsTotal=1, targetsIncluded=1, translationUnits=8, headers=1, generated=0, excluded=0, uniqueSourceFiles=9`；
- 真实 ADM 四份 CSV（原始字节）`validate_requirements` → `counts {top:4, high:8, low:12, links:25}`；
- 真实 `build_evidence_bundle` → succeeded，`summary {"requirements":12,"covered":10,"gaps":2,"coveragePct":83.3,"validLocations":14,"orphanReferences":1,"totalAnnotations":15,"issues":1,"levels":{"top":4,"high":8,"low":12,"links":25,"traceGaps":1,"issues":0}}`；
- 激活后 `studio_model("trace-model.json")` 80,310 字节（schemaVersion `traceweave/v1`）、extended 141,435 字节、hierarchy 57,943 字节均来自真实 active 证据。

该烟测发现并修正了一个真实兼容点：冻结 engine 的 `trace-model.json` 中 `sources` 是 object（`doorsSnapshots/codeFiles/markdownDocuments`）而非数组，后端校验现已同时接受（真实 object 优先），并以真实 ingestion 复验通过。

## 8. 已知限制与集成注意

- integration 分支已合入 `platform/console/**`（platform-ui）与 `platform/traceweave_platform/ingestion/**`（platform-ingest）；`traceweave_platform` 顶层已是普通包。真实端到端验收使用真 ingestion、真 `studio/dist` 与真实浏览器，见 `platform/docs/E2E-ACCEPTANCE.md`。
- 单进程内 SQLite 连接由 RLock 串行化（WAL 开启）；多个服务进程指向同一 data-dir 未受支持。`workers=2` 可同时跑两个作业，但同一项目的激活/构建状态写入为事务化的。
- `ProjectDetail` 无分页，适合 Phase 1 本地规模；作业结果只保留在 DB 中，不额外做历史归档。
- 归档/源码中跳过 `node_modules`、含 `CMakeCache.txt` 的 build tree 等；若合法的 CMake 工程把 `CMakeCache.txt` 作为源码数据（罕见）会被跳过；源目录若根下已有 in-source build 结果会被忽略，configure 会在临时 build dir 重新生成。
- 真实 ingestion 的 `scan_source` 会执行项目 CMake 代码（configure）；安全边界依赖“只导入可信源码 + 主机/容器隔离”，本服务不是沙箱。
- 所有用户输入文本（项目名、标签、错误消息）在 API 中为 JSON 字符串；项目中心必须以 textContent 渲染而非 innerHTML（前端职责）。静态响应头含 CSP 与 nosniff。API 没有 CSRF token，但仅接受 `application/json`（简单跨站表单不能直接发送）且无 CORS；不构成对恶意本机页面的完整防护，生产化见 Phase 2。
- `actor` 只是审计标签（默认 `local-user`），不校验身份；不要据此声称有 RBAC 或不可抵赖。

## 9. 模块一览

| 文件 | 职责 |
| --- | --- |
| `traceweave_platform/cli.py`, `__main__.py` | `python -m traceweave_platform serve` 参数解析、启动/优雅关闭 |
| `traceweave_platform/server.py` | `ThreadingHTTPServer`、路由、JSON 信封、安全头、静态/旗舰托管 |
| `traceweave_platform/service.py` | 业务校验、状态机、激活/回滚、制品发布、审计、重启恢复 |
| `traceweave_platform/storage.py` | SQLite schema/事务/append-only 审计触发器 |
| `traceweave_platform/jobs.py` | 线程池作业执行器 |
| `traceweave_platform/archive.py` | 安全 zip/tar 解压、源码树复制/摘要/清理 |
| `traceweave_platform/pipeline.py` | 惰性导入并包装真实 ingestion 三函数 |
| `traceweave_platform/config.py`, `errors.py`, `util.py` | 配置/上限、错误类型、时间/ID/原子写等工具 |
| `traceweave_platform/verification.py` | 纯函数：JUnit XML/metadata 校验、状态映射、去标识/截断、normalized run、self_digest 快照摘要适配、模型 verification 公共投影 |
| `traceweave_platform/builtin.py` | 内置只读自管理基线 `builtin/self_project/manifest.json` 加载/逐文件校验/摘要核对（不写库） |
| `tests/test_verification_reports.py`, `tests/test_builtin_project.py` | 验证报告解析/导入/构建透传/coverage/审阅包；内置种入/升级/只读/深拷贝/列表默认字段测试 |
| `tests/fakes.py`, `tests/test_platform.py` | FakePipeline 与 34 个 API/状态机/安全/差异端点测试 |
| `diffing.py`, `docs/DIFFING.md` | 确定性只读基线差异与疑似候选规则（`derive_baseline_diff`）；已接入只读 HTTP 端点与项目中心差异工作台 |
| `coverage.py`, `docs/COVERAGE.md`, `tests/test_coverage.py` | 只读覆盖与缺口多口径工作台（`derive_coverage_workbench`，`traceweave.coverage-workbench/v1`）：A 标注覆盖、B 声明缺口、C 孤立引用、D 层间缺口、E 测试/执行证据；`service.coverage_workbench` + `GET .../evidence-revisions/{eid}/coverage` + 项目中心工作台；无单一质量分，不改权威判断 |
| `review_package.py`, `docs/REVIEW-PACKAGE.md`, `tests/test_review_package.py` | 确定性只读审阅质量包（`build_review_package`/`verify_review_package`/`review_package_filename`/`omit_code_contents`）；`service.review_package` + 只读 ZIP 端点 + 项目中心「审阅与交付」；样例与依赖说明见文档 |
