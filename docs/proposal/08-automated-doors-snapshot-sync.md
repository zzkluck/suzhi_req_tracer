# 08 · DOORS 快照自动化同步：可运行原型与可审阅设计

> 状态（2026-12-17）：**Python 协议层原型已实际运行并通过 48 项测试**；`doors_sync/windows/**` 是 **`TEMPLATE_UNVERIFIED`** 参考模板，未在真实 Windows / PowerShell / DOORS 8.3/9.2 上执行，也未做 PowerShell 语法检查。演示数据、清单和导出代理均为**合成**。本文不把合成协议验证当作真实 DOORS 验收。
>
> 关联：[01 DOORS 集成方案](01-doors-integration.md) §3–6/§10–11；[doors/README.md](../../doors/README.md)（DXL 模板，未实机）；[doors_sync/README.md](../../doors_sync/README.md)（命令/契约/快速开始）；[doors_sync/windows/README.md](../../doors_sync/windows/README.md)（Windows 模板与限制）。

## 1. 先回答用户：快照怎么获取，平台能不能自动拉？

**能自动化，但不是平台或 Mac 直连 DOORS，也不是实时抓取。** 推荐并已按此落盘的链路是：

`平台 Sync Coordinator（离线侧）→ queue/ 请求或计划 → Windows 导出站 Export Agent（专用低权限只读账户、独立 doors.exe -batch、只读参考 DXL）→ 单向落盘 inbox（共享/受控摆渡）→ 平台 watcher 验证、幂等归档、verified/staged 待审 → 有权限审阅人 activate 为当前证据基线`。

用户侧支持三种方式，底层都是同一个**异步文件请求队列**：

| 方式 | 谁触发 | 真实时延（设计目标，不是 SLA） | 状态怎么读 |
|---|---|---|---|
| **定时自动拉取** | 平台调度器按日/里程碑写 request；Windows Task Scheduler 每 5 分钟（可配）触发代理轮询 `queue/pending.json` | 调度周期 + 导出耗时 + 摆渡交付周期；分钟到小时级，取决于现场摆渡 | `status.requests.recent[]`：queued→running→exported→verified |
| **平台点“立即同步/拉取最新”** | 平台 `request` 写一个唯一 `requestId` 的异步请求，立即返回 queued | 同上，**不是直连、非秒级**；代理离线时一直 queued，超时可见 | `next_action_code=WAIT_FOR_WINDOWS_EXPORT_AGENT` 等 |
| **纯手动退化** | 操作员在导出站按批准步骤运行同一代理脚本/计划任务，或把请求文件按批准的摆渡流程送入 | 人工决定 | 同一 manifest/state/audit，无特殊旁路 |

**已交付的“可运行”是协议层**：`tw_doors_sync` CLI 实际走通 `init → request → agent(合成) → sync → status(staged) → activate → status(active)`，并生成确定性 `status.json`/`audit.jsonl`。真实 Windows 侧只有可审阅参考模板；上生产前必须在现场测试库完成 §13 验收。

## 2. 信任边界与设计原则

1. **DOORS 域只读**：导出站用专用低权限账户、独立客户端进程、只读 DXL（`read`/显式基线 `load(...,false)`）；不写需求、不建基线、不连库/不抓包。真实导出由 `doors.exe -batch` 完成；平台不执行 DXL。
2. **单向交付**：导出站只读 `queue/`、只写 `outbox/` 与 `inbox/`（含隐藏 `.staging`）；平台写 `queue/`、读 `outbox/`、验收 `inbox/` 并写 `snapshots/state/audit/quarantine`。跨网按批准网闸/单向交换/共享目录；不为方便开双向 SMB/DB 端口。
3. **哈希只证明完整性，不认证来源**：SHA-256 + 清单由导出包装器在 DXL close/rename **之后**对精确字节计算；不对等“谁生成/谁批准”。生产来源认证靠受控目录 ACL + 单向通道 + 已知哈希独立核对，可选站点签名/HMAC（原型未实现）。账号口令/token 不进配置、命令行、清单、日志。
4. **证据基线只能人工批准**：自动链路最多到 `verified/staged`；新的已批准基线快照不自动替换 `active`；`CURRENT` 只能显式 `working-preview`，永不成为 active 证据。
5. **全部成功才发布，失败不污染历史**：一个快照是一个 run 的多个模块产物的原子包；缺一个角色/字节不符/坏 CSV 就整包隔离，平台不会看到半更新的 TOP/HLR/LLR/links。旧快照不可变；修正只能新请求新快照或显式审计的降级。

## 3. 架构

```mermaid
flowchart LR
  subgraph P["TraceWeave 离线证据域（平台 Sync Coordinator）"]
    UI["同步中心 / 立即同步"] --> REQ["request:<br/>queue/requests/&lt;id&gt;.json<br/>queue/pending.json"]
    REQ --> WATCH["watcher: sync / watch"]
    ST["state.json + audit.jsonl<br/>active pointer / staged / requests"]
    WATCH --> ST
    UI --> STATUS["status 投影<br/>status_schema=v1"]
    ST --> STATUS
    ACT["activate / reject<br/>有权限审阅人/审批流程"] --> ST
    SNAP[("snapshots/&lt;id&gt;/<br/>不可变 manifest + artifacts")] --- ST
  end
  subgraph D["受控 DOORS 域（Windows 导出站）"]
    AGENT["Export Agent<br/>低权限专用账户<br/>TEMPLATE_UNVERIFIED"] --> DOORS["doors.exe -batch<br/>只读 DXL 模板"]
    DOORS --> FILES["每次全新目录<br/>TOP/HLR/LLR .doors.csv<br/>TRACE_LINKS.doors.csv"]
    FILES --> HASH["最终文件出现后<br/>校验 + SHA-256 + manifest"]
  end
  REQ -- "只读单向拉取" --> AGENT
  HASH -- "原子发布完整 bundle<br/>inbox/.staging→inbox/&lt;snapId&gt;" --> WATCH
  AGENT -- "outbox/progress + results<br/>exported / failed / timeout" --> WATCH
  WATCH -- "拒绝: 整包 moving" --> Q[("quarantine/<br/>rejection.json + 原包")]
```

**组件职责**：`Sync Coordinator` = 请求登记/审批基线注册表/状态机/验证/不可变归档/激活/审计/状态投影；`Windows Export Agent` = 轮询/解析请求基线/渲染 DXL/启动和超时/收最终文件/哈希/清单/发布/结果；`DOORS 客户端` = 仅受支持的只读批处理导出。`agent` CLI 子命令是**合成导出代理模拟器**，只演练文件协议与信任边界（不读平台 state/snapshots、不运行 DXL）。

## 4. 两种同步模式的时序与状态机

### 4.1 “立即同步”实际是异步队列（时序）

```mermaid
sequenceDiagram
  autonumber
  actor U as 用户(平台)
  participant C as Sync Coordinator
  participant Q as queue/pending.json
  participant A as Windows Export Agent
  participant I as inbox/ + outbox/
  U->>C: request --mode pinned-baseline --baseline 1.2 --levels TOP,HLR,LLR,LINKS
  C->>C: 校验基线已批准/角色适用；原子写 request+state+audit
  C->>Q: pending(queued)
  C-->>U: 返回 requestId,status=queued（不等待导出，不直连）
  loop Windows Task Scheduler 周期/代理轮询
    A->>Q: 读 pending
  end
  A->>I: outbox/progress running
  A->>A: doors.exe -batch 只读导出（超时只终止自有 PID）
  A->>I: 完整 bundle 原子发布 inbox + outbox/results exported
  C->>I: sync/watch 扫到 ready manifest
  C->>C: 验清单/哈希/大小/CSV/模块齐套/路径/基线批准注册表/请求状态
  alt 全部通过且非重复
    C->>C: 不可变复制 snapshots/<id>；request→verified；snapshot lifecycle=staged
    C-->>U: status 显示 staged 新快照、与 active 的差异、等待谁批准
  else 任一项失败
    C->>C: 移入 quarantine；request→rejected/failed/timeout；不激活不覆盖历史
    C-->>U: status.last_failure 显示原因+下一步
  end
  Note over U,C: 之后只有有权限审阅人执行 activate；自动链路没有 active 写权限
```

定时模式：平台调度器（按日/里程碑）调用同样的 `request`；代理侧 Task Scheduler 每 5 分钟触发 `ExportAgent.ps1 -Once`。离线/冻结窗口可只暂停新请求，已有 staged/active 仍可审阅；不承诺“保存即同步”。

### 4.2 状态机

```text
请求 request:  queued ──(代理 progress)──▶ running ──(outbox exported)──▶ exported ──(验收通过)──▶ verified(已 staged，等审阅)
                 │                            │                              │
                 ├─(代理 failed/timeout result)┴──────────────────────────────┼──▶ failed / timeout
                 ├─(平台 request_timeout_seconds 到期)──────────────────────────┴──▶ timeout
                 └─(bundle 验收失败/冲突/迟到)────────────────────────────────────▶ rejected
              终态：verified / rejected / failed / timeout（verified 的请求可由审阅 reject → rejected/REVIEW_REJECTED）

快照 snapshot:  (验收通过) staged ──activate(批准基线)──▶ active ──(更新 active)──▶ superseded(不可变历史)
                 │                 └─reject(reviewer)──▶ rejected(字节归档，永不可激活)
                 └─(working-preview) staged ──activate --allow-working-preview──▶ active-preview（仅 working_preview 指针）
                                      active-preview ──(显式另选预览)──▶ superseded-preview
```

约束：`sync` 每次先收 outbox 进度/结果再验 inbox 再判平台超时；outbox 的 failed/timeout 使状态终态可见，不会无限 queued。已终态失败的请求迟到合法包也 `E_REQUEST_NOT_OPEN` 隔离。相同交付重复投递返回已有；`verified` 请求不被不同内容替换；`stage` 不等于 active。

## 5. “最新”的权威边界（最重要）

| 请求 `baseline.mode` | 请求携带 | 代理解析 `resolved` | 平台验收条件 | 能否成为 active 证据 |
|---|---|---|---|---|
| `pinned-baseline` | 明确标签如 `1.2` | 必须等于该标签；代理本地未批准/不存在 → `BASELINE_NOT_AVAILABLE` 失败，**绝不回退 CURRENT** | 标签在平台 `config.json.approved_baselines` 且 `approved:true`；manifest `requested=resolved=label`、`approved:true`、`generation` 等于平台注册表；基线已登记的自然键不得出现不同内容哈希 | 可以；仅 `activate` 后 |
| `latest-approved` | 不带标签，只表达“最新已批准”意图 | 代理只在本地配置的 `approved_baselines` 中取 generation 最大者 | `resolved` 必须仍在平台自己的已批准注册表中且 generation 匹配；`requested:"latest-approved"` 只记录意图，`resolved` 才是捕获到的实际版本 | 可以；仍先 staged，**不自动替换**当前 active |
| `working-preview` | 显式选择；故意不提供 `--baseline CURRENT` 的 pinned 入口 | 固定 `CURRENT`；`approved:false,generation:null` | manifest `export_mode=working-preview`、`kind=working-preview`、`requested=resolved=CURRENT`、`approved:false`；请求必须是 working-preview | **永不**成为 active；可保留为未批准 staged 预览或 `--allow-working-preview` 设独立 `working_preview` 指针，active 不变 |

**“最新”不等于“最新批准”**：代理/平台各自维护批准注册表（平台 `config.json.approved_baselines` 是权威；代理本地批准列表只用于解析）。还有更新的未批准工作版、或基线只在 DOORS 里创建但未加入平台注册表时，`latest-approved` 不会把它当批准；`CURRENT` 只能显式预览。`captured_at_utc` 是包装器时钟/审计元数据，**不是需求批准时间**；快照 manifest 同时记录 `requested` 与 `resolved`，UI 必须显示实际 `resolved` 基线、捕获时间、清单哈希。

**active 仅人工**：`activate --snapshot --actor --note` 只接受 verified 的 approved-baseline staged（或历史 superseded 显式重激活）。若候选 `generation` 小于当前 active，或 `captured_at_utc` 早于当前 active，即判更旧并拒绝（退出码 4 `DOWNGRADE_REFUSED`，state/audit 不变）；只有显式 `--allow-downgrade` 才成功，并在快照 `approval.allow_downgrade=true`、`active_history`、审计 `snapshot_activated.data.allow_downgrade=true` 留痕。旧 active 变 `superseded` 仍不可变归档，旧快照不删除。

**真实 LINKS 的基线边界**：`doors/export_trace_links_csv.dxl` 当前只读 **CURRENT 工作版本**，无基线加载开关；所以生产不能把它的输出假装成“批准基线 1.2 的链接”。原型两处 fail-closed：平台 `roles.LINKS.baseline_aware=false` 时 `request` 拒绝 approved 请求包含 LINKS（`ROLE_NOT_BASELINE_AWARE`），`sync` 也拒绝带 LINKS 的 approved-baseline 清单（`E_ROLE_NOT_BASELINE_AWARE`）；Windows 模板样例同样 `baseline_aware:false` 并返回失败结果。**演示配置为 simulation 且合成源按基线提供链接，故为 true，不可照搬生产**。生产临时方案：批准请求只 `--levels TOP,HLR,LLR`，链接单独 `working-preview`（未批准）；长期由现场把链接 DXL 改成基线感知并在真实 DOORS 验证后更新哈希/两边标志。

## 6. 一个快照原子包含什么：契约

### 6.1 快照包与 manifest `traceweave.doors.snapshot.v2`

一个 `requestId` 对应一个 `snapshotId`（模拟器为 `snap-<requestId 去掉 req->`，真实代理可等价生成安全 ID），**同一个 run 一起 ready**。`modules` 必须恰为请求 `levels` 中的全部角色、每个角色恰一个产物；缺失/多余/重复、未知角色、未请求角色都整包拒绝。真实导出站一次 `doors.exe -batch` 只导一个模块版本，由包装器逐角色执行、全部成功后再发布一个 manifest。

```json
{
  "manifest_schema": "traceweave.doors.snapshot.v2",
  "snapshot_id": "snap-req-demo-0002",
  "request_id": "req-demo-0002",
  "captured_at_utc": "2026-12-17T02:06:05Z",
  "export_mode": "baseline",
  "baseline": {"kind": "approved-baseline", "requested": "latest-approved", "resolved": "1.3", "approved": true, "generation": 2},
  "source_system_id": "doors-prod-01",
  "source": {"product": "IBM Rational DOORS Classic", "export_host": "WIN-EXPORT-01", "agent_name": "tw-doors-export-agent", "agent_id": "WIN-DOORS-EXPORT-01"},
  "agent_version": "tw-doors-export-agent/0.1.0-template",
  "client_version": "9.2.0.x-exact-build-from-site",
  "scripts": [{"role": "TOP", "name": "export_llr_csv.dxl", "version": "1.0.0", "sha256": "<64 lower hex>"}],
  "modules": [
    {"role": "TOP", "module_path": "/Project/TOP", "module_version": "1.3",
     "artifacts": [{"filename": "TOP.doors.csv", "path": "artifacts/TOP.doors.csv", "schema": "doors-csv-v1", "bytes": 700, "sha256": "<sha256 over exact bytes>", "data_rows": 3, "skipped_without_id": 1}]},
    {"role": "HLR", "module_path": "/Project/HLR", "module_version": "1.3", "artifacts": ["…同形…"]},
    {"role": "LLR", "module_path": "/Project/LLR", "module_version": "1.3", "artifacts": ["…同形…"]},
    {"role": "LINKS", "module_path": "/Project/TRACE_LINKS", "module_version": "1.3",
     "artifacts": [{"filename": "TRACE_LINKS.doors.csv", "path": "artifacts/TRACE_LINKS.doors.csv", "schema": "doors-trace-links-v1", "bytes": 1813, "sha256": "<sha256>", "data_rows": 14}]}
  ]
}
```

（上面 modules 数组仅示形，非完整逐行 JSON；真实完整示例见 `doors_sync/build/demo/exchange/snapshots/snap-demo-0002/manifest.json`。）字段约束：`manifest_schema` 必须精确等于 v2，否则 `E_UNKNOWN_MANIFEST_SCHEMA`；无未知顶层/嵌套字段（拒绝额外 `trust` 类声明）；`captured_at_utc` 严格 UTC `…Z`，不得晚于平台时间 + `max_clock_skew_seconds`，也不得早于请求创建时间 - skew；`scripts[]` 含 `role,name,sha256` 和可选 `version`（参考模板 1.0.0），`scripts[].sha256` 与平台 `expected_script_sha256` 对比（TOP/HLR/LLR 参考 `4b5832…5544`，LINKS `313dc4…5ef0`）；`source_system_id` 必须匹配请求与平台配置。`artifact.path` 必须恰为 `artifacts/<配置 filename>`，bundle 仅可含 `manifest.json` 与声明 artifacts，任何 symlink/特殊文件/未列文件拒绝。`source` 字段只作审计信息，不代表身份加密证明。

**与 doors-dxl 最终字段的映射**：`artifact_kind` → 模块 `role` + 产物 `schema`（`doors-csv-v1`/`doors-trace-links-v1`）；`run_id` → `request_id`（`snapshot_id` 为不可变快照键）；`capturedAt` → `captured_at_utc`；`template版本/哈希` → `scripts[].version`/`scripts[].sha256`；源模块/版本 → `modules[].module_path/module_version`。**跳过计数不能忽略**：artifact 可带 `skipped_without_id`（需求模板 `skippedWithoutId`）、`skipped_missing_endpoint_id`（链接 `skippedMissingEndpointId`）、`skipped_unresolved_target`（链接 `skippedUnresolvedTarget`）；非负整数且非零时平台在快照 `warnings[]`/`warning_count` 产生 `W_SKIPPED_*` 告警供对账，负值/类型错 `E_SKIP_COUNT` 拒绝。链接零匹配仍合法（header-only，`W_EMPTY_LINKS`），但必须保留三个计数；Windows 模板在 DXL stdout 缺少计数行时 fail-closed。

### 6.2 文件与哈希

- 需求 TOP/HLR/LLR 是普通 `*.doors.csv`：`doors-csv-v1` 九列 `ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified`，UTF-8 BOM+严格 UTF-8+CRLF+RFC4180 引号。平台独立校验（不 import `doors/**`、不硬编码路径）；还核对行内 `Module` 等于配置路径、`Module Version` 等于解析基线（working-preview 为 `CURRENT`）、解析行数等于 manifest `data_rows`。
- 链接是普通 `TRACE_LINKS.doors.csv`：`doors-trace-links-v1`，表头 `LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,LinkType,Status`（doors-dxl 最终契约；可选 `LinkType` 省略变体也接受）；真实模板 LinkID 是 run-local `link-1…`（非 DOORS 键，跨版本不能靠它对齐），Relation/LinkType 是配置的逻辑标签，Status 默认空（仅配置了 link attr 才读）；平台校验 LinkID 唯一、端点/关系非空、模块路径为绝对 DOORS 路径；零链接合法但警告；端点未出现在本快照需求模块中只警告。已用 doors-dxl 的真实格式合成 fixture（`doors/fixtures/multilevel/`）通过校验；演示的 `LNK-*` 是合成固定 ID，不宣称等于真实模板输出；未在 DOORS 内执行模板。
- `artifact_sha256 = SHA-256(artifact 精确字节含 BOM/CRLF/引号)`；`manifest_sha256 = SHA-256(manifest.json 精确字节)`；`content_fingerprint = SHA-256(canonical_json(sorted [[role, filename, artifact_sha256],…]))`。`row_content_sha256` 语义摘要未在原型实现，后续可加，不能替代字节哈希。DXL 不算哈希；包装器在最终文件出现后算。

## 7. 幂等、冲突、失败与隔离

完整错误码表（`codes[]` 的第 1 个进入 `request.error.code`，`status.last_failure` 给中文下一步）：

| 触发 | 代码 | 平台动作 / 下一步（UI 可显示） |
|---|---|---|
| artifact 字节/清单声明不一致 | `E_HASH_MISMATCH` / `E_SIZE_MISMATCH` | 整包隔离不激活；提示“哈希校验失败，不激活；请管理员核查导出站与传输链路后重新导出” |
| 坏 CSV：缺 BOM/非法 UTF-8/NUL/错误表头/裸 LF/重复 ID/重复位置/字段数字不合法/行数不符/行内版本或模块不符 | `E_CSV_*`、`E_ROW_COUNT_MISMATCH`、`E_ROW_VERSION_MISMATCH`、`E_ROW_MODULE_MISMATCH` | 整包隔离，不自动清洗成通过；修模板/源数据后重新导出 |
| 清单缺模块/缺产物/多出产物/重复角色/未知角色 | `E_MISSING_MODULE`、`E_ARTIFACT_MISSING`、`E_ARTIFACT_COUNT`、`E_DUPLICATE_MODULE`、`E_UNEXPECTED_MODULE` | 整包拒绝；不会拿半更新 TOP/HLR/links 入库 |
| 未知 manifest/artifact schema 或字段 | `E_UNKNOWN_MANIFEST_SCHEMA`、`E_UNKNOWN_SCHEMA`、`E_MANIFEST_UNKNOWN_FIELD` | 隔离；统一代理/模板/平台版本，禁止静默猜测 |
| 路径穿越、绝对路径、反斜线、嵌套目录、未列文件 | `E_UNSAFE_PATH`、`E_UNEXPECTED_ENTRY` | 隔离，不读取/不写到 bundle 外；不修改指向的外界文件 |
| bundle/manifest/artifact 为符号链接 | `E_SYMLINK` | 隔离链接本身，不跟随、不读目标；顶层 symlink 也拒绝 |
| 同 request 不同内容；同 snapshotId 不同 manifest；同批准基线不同内容哈希 | `E_REQUEST_CONTENT_CONFLICT`、`E_SNAPSHOT_ID_CONFLICT`、`E_BASELINE_CONTENT_CONFLICT` | 隔离告警；保留既有快照/历史；同批准基线不同哈希必须人工调查，不默默作为同基线新修订 |
| 同字节重复投递；同批准基线同内容的新请求 | 不开隔离、不重复入库；duplicate | 返回既有快照；不重复加审计/登记；`request_verified_existing_snapshot` 仅记录新请求指向已有 |
| 基线未获平台/代理批准、请求/解析版本不符、generation 不符 | `E_BASELINE_NOT_APPROVED`、`E_BASELINE_REQUEST_MISMATCH`、`E_BASELINE_GENERATION_MISMATCH`、`E_BASELINE_MODE_MISMATCH`；代理 `BASELINE_NOT_AVAILABLE` | 不发布/隔离；提示管理员在 DOORS 与两边注册表确认基线；不回退 CURRENT |
| 批准基线请求含非基线感知角色（如 LINKS） | `ROLE_NOT_BASELINE_AWARE`（request 拒绝）/ `E_ROLE_NOT_BASELINE_AWARE`（验收拒绝） | 从 `--levels` 移除该角色或改 `working-preview`；不会把 CURRENT 链接冒充批准基线 |
| 代理超时/失败；平台等待超时；迟到包；脚本哈希不符；模板完整性错 | `EXPORT_TIMEOUT`、`EXPORT_FAILED`、`PLATFORM_REQUEST_TIMEOUT`；`E_REQUEST_NOT_OPEN`、`E_REQUEST_CLOSED`、`E_SCRIPT_HASH_MISMATCH`、`E_SCRIPT_HASH_MISSING` | `requests` 显示 failed/timeout/rejected 与下一步；平台超时按 `request_timeout_seconds`（默认 3600）只标提示；不无限 queued；不把超时当成功 |
| 激活候选比当前 active 旧 | `DOWNGRADE_REFUSED`（CLI 退出码 4） | 无状态/审计变化；如确需回退由审阅人显式 `--allow-downgrade` 并留痕 |
| 未初始化/state 损坏/锁超时/未知快照/未验证审阅人字符串 | `NOT_INITIALIZED`、`STATE_CORRUPT`、`LOCK_TIMEOUT`、`SNAPSHOT_NOT_FOUND`、`INVALID_ACTOR` 等 | 退出码非 0；不猜测覆盖；检查服务/参数/ACL |

**隔离**：拒绝的整包移到 `quarantine/q-<UTC>-<bundle>-<rand>/bundle/` 并写 `rejection.json`（codes/messages/manifest_sha256/request_id/quarantine_id）；`state.rejections` 留摘要（有界 500），`audit.jsonl` 记 `bundle_rejected`。隔离包永无激活资格，仅供管理员调查；不要手动放回 inbox 当历史。

**幂等**：至少一次投递语义；同 `snapshotId+manifest hash` 已验证同字节重复直接返回既有；同 request 同内容映射回既有；同批准基线同内容新请求复用既有快照并让新请求 `verified` 指向它；不重复入库、不重复追加审计（新请求指向已有记一条请求状态审计）。不同内容冲突绝不择一覆盖。

## 8. 平台可理解的状态 / Sync Center UI 契约与文案

**无需改前端即可接的数据**：`python3 -m tw_doors_sync --root <exchange> status --json` → `status_schema="traceweave.doors.sync.status.v1"`；最终 demo 在 `doors_sync/build/demo/status.json`（确定性固定时钟）。visual 可直接使用；字段清单见 [doors_sync/README.md §5](../../doors_sync/README.md)。建议 wireframe（卡片顺序）：

```text
示意时刻 2026-12-17T02:06:07Z（对应 doors_sync/build/demo/evidence/status-04-staged-1.3.json）
┌─ DOORS 快照同步中心 ─────────────────────────────── [立即同步（最新已批准）▾] ─┐
│ 数据源：DOORS Classic · doors-demo-01 · 交换模式 simulation(合成) · 非实时     │
│ ┌ 当前 active 证据基线 ────────────────────────────────────────────────┐ │
│ │ 基线 1.2（已批准，generation 1）  快照 snap-demo-0001  捕获 02:00:05Z │ │
│ │ 新鲜度：新鲜（age 0.101h；策略 24h 注意 / 72h 陈旧；只提示，不是心跳）│ │
│ │ 审阅：quality-reviewer 02:05:00Z 已激活                            │ │
│ │ 模块哈希  TOP d8fd…  HLR d5d2…  LLR 8e07…  LINKS ce35…（各带 bytes/行数）│ │
│ └────────────────────────────────────────────────────────────────────┘ │
│ ┌ staged 待审（1） ─ 相对当前 active：变 4 · 增 0 · 删 0 · 同 0 ───────┐ │
│ │ snap-demo-0002 目标基线 1.3 · 捕获 02:06:05Z · 清单 b624a0f3… [查差异]│ │
│ │ 状态：已验收，等待质量负责人/CCB 授权审阅人 activate；当前 active 不变 │ │
│ └────────────────────────────────────────────────────────────────────┘ │
│ ┌ 最近一次同步请求 ──────────────────────────────────────────────────────┐ │
│ │ req-demo-0002 · verified · latest-approved → 实际 1.3 · bob 02:06:00Z │ │
│ │ 下一步：已验收并 staged，等待有权限的审阅人/审批流程执行 activate       │ │
│ └────────────────────────────────────────────────────────────────────┘ │
│ ┌ 失败/隔离（有则置顶红色；本例 count=0） ───────────────────────────────┐ │
│ │ [E_HASH_MISMATCH] 快照哈希校验失败，已隔离不激活。下一步：…（文案示例）│ │
│ └────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────┘
```

**UI 文案映射（按 `request.next_action_code` / `freshness.code` / `last_failure.kind`）**：

| 场景/字段 | 主文案 | 辅助文案/下一步 |
|---|---|---|
| queued `WAIT_FOR_WINDOWS_EXPORT_AGENT` | 等待 Windows 导出代理 | “平台已登记请求，导出站在隔离网络，不是实时直连；请稍后刷新。” |
| running | Windows 导出代理正在导出 | “正在只读导出，不是实时抓取；完成后会自动验收。” |
| exported | 等待平台验收 | “导出站已发布快照，平台正在核对清单/哈希/CSV。” |
| verified 且 staged `AWAITING_REVIEWER_ACTIVATION` | 已验收，等待人工激活 | “新快照已 staged；等待有权限的质量负责人/CCB 审阅人 activate，当前 active 不变。” |
| active `ACTIVATED_AS_ACTIVE` / superseded `SUPERSEDED_ARCHIVE` | 当前证据基线 / 已归档历史 | “由审阅人 … 于 … 激活”；“已被更新基线替代，保留不可变存档。” |
| working preview | 工作预览（未批准） | “来源 DOORS CURRENT，仅供查看，不是证据基线，不会替换 active。” |
| freshness FRESH / AGING / STALE / NO_ACTIVE_EVIDENCE | 新鲜 / 接近陈旧 / 已陈旧 / 暂无当前证据基线 | “捕获于 …，距现在 … h；策略阈值 …；超过阈值只提示，不伪造最新时间。” |
| `EXPORT_FAILED` / `EXPORT_TIMEOUT` / `BASELINE_NOT_AVAILABLE` | 导出失败 / 导出超时 / 基线不可用 | “未产生快照；请导出站管理员检查日志/许可/基线后在平台重新发起同步。” |
| `E_HASH_MISMATCH` / `E_SIZE_MISMATCH` | 完整性校验失败，不激活 | “已隔离；请管理员核查导出站与传输链路后重新导出。” |
| `E_BASELINE_CONTENT_CONFLICT` / `E_REQUEST_CONTENT_CONFLICT` | 内容冲突，已隔离 | “同一批准基线/请求出现不同哈希，不替换既有证据；请管理员调查。” |
| `PLATFORM_REQUEST_TIMEOUT` | 平台等待超时 | “策略时限内未收到可验收快照；检查导出站/摆渡后重新发起同步。” |
| `REVIEW_REJECTED` | 审阅未通过 | “当前 active 不变；如需更新请修正后重新同步。” |

永远显示：**来源、请求/实际基线、捕获时间、快照 ID、各模块文件名/字节数/行数/SHA-256、清单 SHA-256、激活人/时间/备注、是否为合成/演示、非实时标识**；数字/哈希用等宽字体可复制。不要显示“实时已同步/秒级/最新批准已自动切换”之类误导。

## 9. Windows 导出站部署步骤与运维（模板未实测）

1. **先试点后自动化**：记录 8.3/9.2 精确补丁、认证方式、许可（批处理可能占一客户端许可）、目标正式模块绝对路径/属性/基线标签；在测试库按 01 文档先手跑 DXL。模板脚本全部占位符由现场替换，模板目录只读、脚本/任务 XML 由管理员导入。
2. **专用低权限账户**：只读目标模块/基线，允许运行批准 DXL，不能编辑/建基线/改脚本；专用导出站或受控自动化桌面不与工程师交互桌面混用；个人账户不进入自动链路。Task Scheduler `task-schedule.template.xml` 示例用 `DOMAIN\svc_traceweave_doors` 最小权限、每 5 分钟、`MultipleInstancesPolicy=IgnoreNew`、`ExecutionTimeLimit PT20M`（> 脚本 `timeout_seconds` 900 s 留余量）；口令由现场 IT 以 `/RP *` 交互输入或批准的服务账户机制提供，不进文件/任务参数/日志。**未导入验证**。
3. **目录 ACL（建议，现场 IT 定）**：`queue/` 代理只读、平台写；`outbox/`、`inbox/`（含 `.staging`）代理只写、平台读/移走/隔离；平台 `state.json/config.json/audit.jsonl/snapshots/quarantine/` 仅平台服务与受权管理员可写，代理不得写；程序/模板只读。跨域严格单向批准摆渡，禁双向 DB/SMB 直达。共享目录禁用 symlink/重解析点（平台也会检测拒绝）。真实代理本地 `ProgramData\TraceWeaveDoorsSyncAgent\{work,state,logs}` 仅代理/管理员可读写，按日轮转/保留，工作目录每次运行新建。
4. **配置**：`ExportAgent.config.sample.json` 复制到受保护路径；无密码/令牌；`approved_baselines` 是导出站自己的已批准视图；角色 `module_path/artifact/schema/dxl_template/dxl_sha256/render_mode/baseline_aware`。需求角色用 `export_llr_csv.dxl`（按角色改 `modulePath` 与输出路径）；平台期望产物名 TOP/HLR/LLR 的 `*.doors.csv`、`TRACE_LINKS.doors.csv` 与参考模板一致。**生产 `LINKS.baseline_aware` 两边都设 false，直到基线感知链接模板实机验证**。
5. **运行/超时/失败**：Task Scheduler 每次 `-Once`；脚本逐角色新目录渲染 DXL 副本→仅启动自有 `Process` `doors.exe -batch`→超时只 `Process.Kill()` 自有 PID（子树需 Job Object 另行验证）→看最终文件是否出现（不单信退出码）→BOM/Import-Csv 行数→Sha256→manifest→隐藏 staging `manifest.json` 最后写→整目录 rename inbox→outbox exported；失败/超时写 outbox results，无 manifest 不发布。模板不做自动无限重试；失败由平台显示并人工/下一次请求重试；许可/锁/磁盘满/模板哈希变化要监控。**不要按映像名杀 `doors.exe`**。
6. **监控**：Task Scheduler Last Run Result；`logs\agent-YYYYMMDD.log`；平台 `status.last_failure/next_step` 与 `requests.counts.failed/timeout/rejected`；每日核对任务启用、专用账户/许可有效、磁盘余量、模板哈希未漂移、出口队列未积压、隔离区/迟到包。
7. **崩溃恢复**：若 inbox 已 rename 但 outbox result/本地 processed 未写，重跑可能因 capturedAt 不同哈希而 `SNAPSHOT_ID_COLLISION`；操作员检查 inbox/outbox/quarantine 后按流程处理，不能盲删历史或手改权威状态。

## 10. 与 DXL 多层导出、平台层级导入、审计材料的衔接

- **DXL 层**：`doors/export_llr_csv.dxl` 保持不动且实际是通用九列需求模板；TOP/HLR/LLR 各用一行 `modulePath+outputPath` 分别运行，层级不在 CSV 内、由接收端角色/文件名确定，不按 ID 前缀猜。`doors/export_trace_links_csv.dxl` 新模板列契约如上（LinkID 为 run-local 序号、Relation/LinkType 是配置的逻辑标签，不是 DB 原生枚举；Status 可选配置）；**只读 CURRENT 的局限**见 §5。两者均未经真实 DOORS 编译/执行，现场先按 01 文档验收。
- **平台层级导入/证据层**：本原型是快照**来源与验收层**，不修改 `engine/**`、`hierarchy/**`、`studio/**`。`snapshots/<snapshotId>/manifest.json + artifacts/TOP/HLR/LLR/TRACE_LINKS` 是给层级导入的可追溯输入：manifest 固定了 source_system_id、解析基线、捕获/验收时间与每文件哈希；后继导入器应只从 verified/staged（审阅时）或 active（正式证据）快照读取，绝不直读 inbox/`.partial` 或导出站原目录。`working_preview` 不应进入已批准证据索引。行级 `ID` 与 `Module Version` 已是层级/LLR 匹配键。
- **审计链**：`audit.jsonl` append-only，seq 连续，事件：`exchange_initialized`、`request_created/started/exported/failed/timeout/rejected`、`request_verified_existing_snapshot`、`bundle_rejected`、`snapshot_verified`、`snapshot_activated`（含 previous/allow_downgrade/reasons/manifest_sha256）、`working_preview_activated`、`snapshot_rejected`。`state.active_history` 与快照 `approval` 共同给出“谁在何时激活了哪份哈希”；`status.last_successful_sync`/`freshness` 供审计导出。生产可对 audit/status 做离线签名归档（本原型未做）。

## 11. 已实测 vs 未实测与复现证据

| 项目 | 证据/边界 |
|---|---|
| Python 协议/状态机/CLI/验证/幂等/隔离/审批/超时/确定性 | `cd doors_sync && python3 -m unittest discover -s tests -v`：**48 tests OK**（约 2 秒，stdlib；固定/注入时钟，不访问网络）。 |
| 合成端到端 demo | `bash doors_sync/scripts/demo.sh`：22 次真实 CLI 调用，固定时钟 02:00:00Z–02:15:00Z、固定 ID；最终 `active=snap-demo-0002`（实际 1.3，generation 2，captured 02:06:05Z），`working_preview=snap-demo-0003`（CURRENT，approved=false），`staged=[]`、`requests.counts.verified=3`、隔离 0、审计 16 事件（seq 1–16）。输出在 `doors_sync/build/demo/`；状态/审计哈希与快照 manifest 哈希见 `summary.json`。重复运行字节一致。 |
| 测试覆盖 | 初始化/队列 wire/校验；staged 不自动 active、人工 activate、幂等/重复投递不重复审计；同批准基线同内容去重与不同哈希隔离；同请求冲突/同 snapshot ID 冲突；哈希/大小/CSV/行版本/行数/缺模块/缺文件/多余文件/未知 schema/字段/脚本哈希；跳过计数与模板版本入清单/告警/非法计数值拒绝；非基线感知角色拒绝；路径穿越多形态、symlink artifact/manifest/顶层；partial/隐藏/无 manifest 忽略；working preview 永不替换；降级拒绝/`--allow-downgrade` 审计；审阅 reject；失败/超时/迟到包；新鲜度阈值/注入 now 只读；确定性；CLI 退出码/watch 轮询；锁/损坏 state。 |
| 真实 Windows ExportAgent.ps1 / Task Scheduler XML | **未执行，未做 PowerShell 语法检查**（开发机 macOS 无 `pwsh`/Windows/DOORS）。全部为 `TEMPLATE_UNVERIFIED` 参考。 |
| 真实 `doors.exe -batch`、DXL 编译/运行、基线 load、旧版 API、认证/许可、ACL/共享符号链接策略 | **未执行/未取得**；仅据公开手册/既有静态参考模板，不等于现场可用。 |
| 来源加密认证、签名/HMAC、多 coordinator 分布式锁 | 未实现；当前仅哈希完整性 + 受控目录信任 + 单 host 文件锁（SMB 上不可靠，生产由服务单实例/ACL约束）。 |

## 12. 上生产前现场验收清单（逐项有证据才可启用）

- [ ] 确定目标 DOORS 8.3/9.2 精确客户端/服务端 build 与补丁、许可允许无人值守只读批处理；专用低权限只读账户可 `-batch` 登录（认证由站点批准，不用明文口令）。
- [ ] 真实测试库确认 `export_llr_csv.dxl` 在确切版本可编译/加载；`load(moduleVersion(mod,baseline),false)` 对指定已批准基线生效；错误/锁/弹窗/超时行为、BOM、CRLF、九列/转义、无 ID 跳过计数、`Modified` 范围；与真实导出比对。
- [ ] 真实测试库确认 `export_trace_links_csv.dxl` 只读 CURRENT，规则/属性名/LinkID/LinkType 行为；决定改造基线感知方案并重新验收，或生产批准请求排除 LINKS（`baseline_aware:false`）且 UI 明示链接为未批准工作预览。
- [ ] 在目标 Windows PowerShell 5.1（或批准版本）解析/执行 `ExportAgent.ps1`（含 `-Once` 空跑、正常请求、`Import-Csv` 含嵌入换行行数、ConvertTo-Json 形状/无 BOM manifest、目录 rename、File.Replace）；核对 manifest 通过平台真实验收且不需要手工改字节。
- [ ] 模板哈希/审批注册表：`dxl_sha256`、平台 `expected_script_sha256`、批准基线列表两边一致；`LINKS.baseline_aware` 不符时确实 fail-closed。
- [ ] ACL 实测：低权限账户不能改脚本/模板/平台 state；只能读 queue、写 outbox/inbox；单向摆渡重复/延迟/乱序/中断后平台只入完整包；符号链接/重解析点/路径穿越被拒；隔离目录取证链保留。
- [ ] 故障注入：模块锁、路径错、权限拒、许可不可用、磁盘满/只读、模板缺字段、CSV 重复 ID、哈希篡改、超时（只杀自有 PID，其他工程师 `doors.exe` 不受影响）、代理崩溃/重跑、平台停机后追赶；每种有平台状态/插队失败原因/下一步且 active 不变。
- [ ] 审批与权限：只能有权限审阅人/流程运行 `activate`（原型仅校验非空 actor 字符串，生产由 OS 账户 ACL 或上层认证强制）；working-preview 永不成为 active；旧/迟到快照无 `--allow-downgrade` 必拒；审批记录绑定 manifest/artifact 哈希并归档。
- [ ] 调度/监控/备份：Task Scheduler 登录类型/启动/时限/并发/重试策略、日志轮转与保留、磁盘配额、许可监控、audit/state 备份恢复演练；`status --json` 接入真实同名契约字段并验 UI 明示“非实时/捕获时间/来源/哈希/等待谁批准/失败下一步”。
- [ ] 安全签核与还原演练：DOORS 库未被写；快照能否从纯归档 + 审计重建 active；灾难恢复后旧 inbox 重放仍幂等/隔离。

## 13. 风险与缓解台账

| 风险 | 影响 | 缓解/残余 |
|---|---|---|
| 把 `agent` 模拟器当成真实 DOORS 能力 | 用户误以为已打通生产 | README/status `export_agent.simulated=true`、`exchange_mode=simulation`、demo 数据全合成；真实模板 `TEMPLATE_UNVERIFIED`；上生产验收前不宣称已实测 |
| 真实的 LINKS 只读 CURRENT 被塞进批准基线 | 链接与基线不同步却被当证据 | 平台/代理 `baseline_aware:false` 双重拒绝；临时排除或改模板重新验收；演示 true 仅因合成基线链接 fixture |
| 时钟偏差/陈旧/“最新”误读 | 错误降级或把工作版当基线 | capturedAt 来自包装器审计；请求/解析基线分开记录；只接受注册表批准的 resolved；active 仅人工 activate；陈旧只提示；allow-downgrade 审计 |
| 捣坏/重放/路径/符号链接/共享目录被攻破 | 注入伪造包或写到外部 | 严格清单/CSV/路径/符号链接/大小行数限额；隔离不改历史；哈希仅完整性，来源认证靠 ACL/单向通道/站点签名；生产禁共享重解析点 |
| 同一批准基线重导内容不同 | 证据冲突或悄悄错版 | `E_BASELINE_CONTENT_CONFLICT` 隔离，同内容复用既有；调查模板/locale/遍历顺序/脏数据；不静默新修订 |
| PowerShell 模板未实测/旧版 DOORS 不兼容 | 生产失败或卡住许可/进程 | 测试库先验收、超时/失败可见不发布；不按映像名杀进程；不接受仅退出码；现场按手册修模板；残余现场验收风险 |
| 进程/许可/磁盘/网络摆渡故障或代理崩溃恢复 | queued 长期/半成品/孤儿 | outbox failed/timeout visible、平台超时；只发布完整隐藏 staging rename；inbox processed 移除；崩溃窗口需人工查 quarantine，不盲删；监控许可/磁盘/任务 |
| 单 host 文件锁/SMB 不可靠、审阅人身份仅字符串 | 并发写或越权激活 | 生产单实例 coordinator、OS ACL/上层认证；原型不宣称完整身份授权；审计 actor 供追溯 |
| 哈希不认证来源/无签名 | 内部恶意有写权限者可伪造清单 | 受控目录单向交付、独立已知哈希渠道核对；可选站点 PKI/HMAC 作为生产增强（未实现）；不把 SHA 当签名 |

## 14. 复现命令与交付物

```bash
bash doors_sync/scripts/demo.sh
# demo OK · 22 CLI calls · final active snap-demo-0002 (1.3) · staging cleared · working preview snap-demo-0003
cat doors_sync/build/demo/summary.json          # status.json / audit.jsonl 的 SHA-256、3 个快照 manifest SHA-256
cd doors_sync && python3 -m unittest discover -s tests -v   # Ran 48 tests ... OK
```

主要交付：`doors_sync/tw_doors_sync/`（CLI/协调器/验证/模拟器/状态投影）；`doors_sync/demo/doors-source/`（合成数据）；`doors_sync/scripts/{build_demo_source.py,demo.py,demo.sh}`；`doors_sync/build/demo/{status.json,summary.json,audit.jsonl,command-log.txt,evidence/,exchange/}`；`doors_sync/tests/`（48 tests）；`doors_sync/windows/{ExportAgent.ps1,ExportAgent.config.sample.json,task-schedule.template.xml,README.md}`（**TEMPLATE_UNVERIFIED**）；`doors_sync/README.md`、本文。最终结论：**离线自动化方案可落地、协议原型已跑通可审阅；现在可演示“定时/立即同步→真实 SHA 清单→staged 差异→人工激活→审计”，但真实 Windows DOORS 导出站仍需按 §12 现场验收，不能声称已经实测或实时。**
