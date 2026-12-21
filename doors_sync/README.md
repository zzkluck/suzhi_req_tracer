# TraceWeave · DOORS 快照自动化同步原型

> **一句话**：平台不直连 DOORS；离线侧 Sync Coordinator 把“立即同步/定时同步”写成 `queue/` 请求，Windows 导出站的专用低权限导出代理 `doors.exe -batch` 只读导出、自己算 SHA-256、把完整快照包原子放进 `inbox/`；平台 watcher 独立验收、幂等归档、**只 staged 不自动 active**，最后必须有权限的审阅人 `activate` 才成为当前证据基线。
>
> **已实测边界**：Python 3 stdlib 的协议/状态机/验收/审批原型（48 个 unittest，合成数据）。**未实测**：`windows/**` 的 PowerShell 导出代理、真实 Windows Task Scheduler、真实 `doors.exe -batch` 与 DXL 执行。`agent` 子命令是**合成导出代理模拟器**，不是真实 DOORS；所有 demo 数据都是合成的。真实上生产前清单见 [设计文档 §12 验收清单](../docs/proposal/08-automated-doors-snapshot-sync.md)。

## 1. 快速开始

从工作区根目录执行（纯 Python 3.10+ stdlib，无第三方依赖；本机 Python 3.14.6）：

```bash
export PYTHONPATH="$PWD/doors_sync"
R=doors_sync/build/manual
python3 -m tw_doors_sync --root "$R" init --now 2026-12-17T02:00:00Z

# 平台用户点“立即同步”：只写异步请求，不直连 DOORS
python3 -m tw_doors_sync --root "$R" request --mode pinned-baseline --baseline 1.2 \
  --requested-by alice --note "M1 基线证据" --request-id req-manual-0001 --now 2026-12-17T02:00:01Z
python3 -m tw_doors_sync --root "$R" status --now 2026-12-17T02:00:02Z        # queued，等待 Windows 导出代理

# 仅演示/测试：合成导出代理读取 doors_sync/demo/doors-source 的合成 1.2 数据
python3 -m tw_doors_sync --root "$R" agent --once --now 2026-12-17T02:00:05Z   # SYNTHETIC

# 平台 watcher：验哈希/大小/CSV/全部模块 → 不可变归档 → verified/staged（active 仍为空）
python3 -m tw_doors_sync --root "$R" sync --once --now 2026-12-17T02:00:06Z --json
python3 -m tw_doors_sync --root "$R" status --now 2026-12-17T02:00:07Z --json  # status_schema=...status.v1；输出含 active/staged/freshness

# 只有有权限的审阅人执行 activate 后才成为当前证据
python3 -m tw_doors_sync --root "$R" activate --snapshot snap-manual-0001 \
  --actor quality-reviewer --note "核对 CCB 记录" --now 2026-12-17T02:05:00Z
python3 -m tw_doors_sync --root "$R" status --now 2026-12-17T02:05:01Z
```

不想手敲：`bash doors_sync/scripts/demo.sh` 会用固定时钟/固定请求 ID 走完整确定性流程（1.2 → staged → activate；latest-approved→1.3 → staged 不自动 active → activate；显式 working-preview 不改 active；旧 1.2 无标志回退被拒绝）。生成物在 `doors_sync/build/demo/`：

| 输出 | 说明 |
|---|---|
| [build/demo/status.json](build/demo/status.json) | **UI 状态契约** `traceweave.doors.sync.status.v1` 最终态（固定时钟 2026-12-17T02:15:00Z） |
| [build/demo/summary.json](build/demo/summary.json) | 最终 active/working preview、各快照 manifest SHA-256、status/audit SHA-256、命令数 |
| [build/demo/exchange/](build/demo/exchange/) | 完整演示 exchange：`state.json`、`audit.jsonl`、`snapshots/`、`queue/`、`outbox/`、`config.json`、`agent/` |
| [build/demo/audit.jsonl](build/demo/audit.jsonl) | append-only 审计副本（16 条事件，seq 连续） |
| [build/demo/evidence/](build/demo/evidence/) | 分阶段状态：00 initial / 01 queued / 02 staged-1.2 / 03 active-1.2 / 04 staged-1.3（active 仍 1.2，含 diff）/ 05 active-1.3 / 06 preview-staged / 07 final，以及 `activate-old-1.2-refused.json` |
| [build/demo/command-log.txt](build/demo/command-log.txt) | 22 次真实 CLI 调用、退出码与输出 |

演示固定时钟是**注入值**以保证可复现；正常使用省略 `--now` 即系统 UTC。`status --now` 只影响新鲜度计算，不写状态。

## 2. 命令一览

全局参数 `--root <exchange>` 必须放在子命令前；`--json` 在子命令上。错误时退出码非 0，stderr 写 `ERROR [CODE] message`（带 `--json` 时是 JSON `{"error","message","details"?}`）。

| 子命令 | 作用 |
|---|---|
| `init [--config PATH] [--now]` | 只初始化全新 exchange（已有 `state.json` 则 `ALREADY_INITIALIZED`，不覆盖）；默认用包内合成 demo 配置，生产用 `--config` 传站点配置 |
| `request --mode {pinned-baseline,latest-approved,working-preview} [--baseline LABEL] --requested-by WHO [--note] [--levels TOP,HLR,LLR,LINKS] [--request-id] [--now]` | 平台“立即同步”：生成 `req-<UTC>-<随机>`（或显式 id），原子写 `queue/requests/<id>.json`、`queue/pending.json`、state/audit（`queued`）。`pinned-baseline` 必须是平台配置里的已批准标签；`latest-approved` 只表达“由导出站解析其已配置的最新已批准基线”的意图；`working-preview` 显式 CURRENT。 |
| `agent --once [--watch --interval 0.25 --max-polls 20] [--source DIR_OR_INDEX] [--simulate-delay S] [--fault none|timeout|export-failed] [--agent-id] [--now]` | **合成导出代理模拟器（仅 demo/test）**。读 `queue/pending.json` 与 demo 源索引；按请求产出完整 bundle 到 `inbox/`，写 `outbox/progress`、`outbox/results`。不读平台 `state.json/snapshots`。 |
| `sync --once [--now]` | 平台 watcher 单次：收取 outbox 进度/结果 → 扫 `inbox/` 的 ready manifest → 校验并不可变归档到 `snapshots/<id>/` → `verified/staged`；拒绝隔离；处理平台请求超时；幂等去重。 |
| `watch [--once] [--interval 1.0] [--timeout 30] [--now]` | 轮询 `sync_once` 直到收到快照（verified/duplicate/rejected）或超时；超时无到达退出码 4，`--once` 单次。 |
| `status [--json] [--now] [--recent N]` | 只读状态投影。`--json` 即 UI 契约（见 §5）；人类模式中文摘要。 |
| `list [--json]` / `show --snapshot ID [--json]` | 已验收快照登记/单条完整记录（含 modules、artifact sha256）。 |
| `activate --snapshot ID --actor REVIEWER [--note] [--allow-downgrade] [--allow-working-preview] [--now]` | 仅已验证的 approved-baseline staged（或历史 superseded 重激活）可成为 active；未带 `--allow-downgrade` 且比当前 active 的 generation/capturedAt 更旧时退出码 4 `DOWNGRADE_REFUSED` 且状态/审计不变；显式标志成功会写审计。working-preview 默认被拒 `WORKING_PREVIEW_NOT_EVIDENCE`；`--allow-working-preview` 只设置独立 `working_preview` 指针，**永不改 active**。重复激活当前同一 active 幂等、不重复审计。 |
| `reject --snapshot ID --actor REVIEWER --reason TEXT [--now]` | 审阅人拒绝一个 staged 候选：lifecycle → `rejected`，请求 → `rejected/REVIEW_REJECTED`，字节仍留不可变归档但永不可激活。active 不可被此命令拒绝。 |

退出码：`0` 成功；`2` 参数/配置错误；`3` 领域拒绝（未初始化、基线未批准、角色未获准、未知快照、状态损坏等）；`4` 降级被拒或 `watch` 超时无到达。`activate --allow-downgrade` 成功返回 0。 

## 3. Exchange 目录（单个 root 参数）

```text
<exchange>/
  queue/
    requests/<requestId>.json     # 平台写；给导出站的请求 wire（无平台内部状态）
    pending.json                  # 平台维护的 queued 索引；导出站只读轮询
  outbox/                         # 导出站写、平台读
    progress/<requestId>.json     # running 心跳（单次进度，不是实时）
    results/<requestId>.json      # exported+snapshotId 或 failed/timeout+code
  inbox/                          # 导出站→平台单向交付区
    .staging/<snap>.<nonce>.partial/  # 隐藏未完成；平台忽略
    <snapshotId>/manifest.json + artifacts/<filename>  # 只有完整才可见
  snapshots/<snapshotId>/         # 平台验收后不可变归档（manifest + artifacts 同字节）
  quarantine/q-<UTC>-<bundle>-<rand>/
    rejection.json + bundle/      # 被拒原包（可能是符号链接本身，只保存不跟随）
  state.json                      # 平台唯一可变登记（snapshots/requests/active pointers/active_history/rejections）
  audit.jsonl                     # append-only 事件 {seq,at_utc,event,actor,data}
  config.json                     # 站点配置副本：已批准基线注册表、角色/filename/schema、新鲜度策略、限制
  agent/processed.json            # 仅模拟器本地状态；真实代理放 ProgramData
```

写入约定：JSON/CSV 先写同目录 `.*.partial` 再 `os.replace`（导出站 PowerShell 用临时文件 + File.Replace/Move）；导出包先在隐藏 staging 写全部 artifacts，**`manifest.json` 最后写**，再整目录 rename 到 `inbox/<snapshotId>`；平台只读取 `inbox` 下**非隐藏、非 `.partial` 的目录**且必须有 `manifest.json`；无 manifest 的可见目录按“尚在上传”忽略而非删除。处理成功的 bundle 平台移入/删除于 inbox（归档在 snapshots），重复同字节投递返回已有、**不重复入库、不追加审计**。

## 4. 快照契约摘要

**Manifest** `traceweave.doors.snapshot.v2`（多模块原子包；字段完整定义/校验见 `tw_doors_sync/verification.py` 和设计文档 §5）。顶层键：`manifest_schema, snapshot_id, request_id, captured_at_utc, export_mode, baseline{kind,requested,resolved,approved,generation}, source_system_id, source{product,export_host,agent_name,agent_id?}, agent_version, client_version, scripts[{role,name,sha256}], modules[{role,module_path,module_version,module_unique_id?,artifacts[{filename,path,schema,bytes,sha256,data_rows,skipped_without_id?,skipped_missing_endpoint_id?,skipped_unresolved_target?}]}]`。不接受未知顶层/嵌套字段、未知 schema；`snapshot_id` 必须等于 bundle 目录名；`artifact.path` 必须恰为 `artifacts/<配置的 filename>`；仅允许 manifest + 声明的 artifacts；拒绝符号链接/特殊文件。

**产物 CSV**：

- TOP/HLR/LLR：`doors-csv-v1` 固定九列 `ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified`；UTF-8 BOM `EF BB BF` + 严格 UTF-8 + 无引号表头 + CRLF + 字段全引号/`""` 转义。平台独立轻量校验（BOM/UTF-8/NUL/表头/CRLF/引号/列数/非空唯一 ID/正整数 Absolute Number/重复位置/Modified 范围/空告警等），并核对每行 `Module` == 配置路径、`Module Version` == 解析基线（或 CURRENT）、`data_rows` == 清单声明。不 import `doors/**`，无路径硬编码依赖。
- LINKS：`doors-trace-links-v1` 表头 `LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,LinkType,Status`（按 doors-dxl 最终契约；接受省略可选 `LinkType` 的 8 列变体并归一化）。LinkID/SourceID/TargetID/Relation 非空唯一/受控，模块路径须绝对路径；零链接合法但 `W_EMPTY_LINKS` 警告；链接端点未在本快照需求模块中找到只告警 `W_UNRESOLVED_LINK_ENDPOINTS`，不否决整包。
- 跳过计数不能忽略：`skipped_without_id`（需求模板 stdout `skippedWithoutId`）与 `skipped_missing_endpoint_id`/`skipped_unresolved_target`（链接模板 stdout `skippedMissingEndpointId`/`skippedUnresolvedTarget`）为非负整数可选字段；非零进入快照 `warnings[]`/`warning_count`（`W_SKIPPED_*`）须对账，负值/类型错 `E_SKIP_COUNT` 拒绝。`scripts[].version` 可选（doors-dxl 参考模板 1.0.0）。
- 所有产物精确字节 SHA-256/字节数必须与 manifest 一致；**SHA-256 只证明完整性，不是来源认证**。生产来源认证由现场决定：受控目录 ACL、摆渡单向性、独立已知哈希渠道、可选 manifest HMAC/签名（本原型未实现签名）。`scripts[].sha256` 与 config `expected_script_sha256` 比对，防模板掉包；不是代码签名。

**版本/幂等**：`snapshotId` 相同且 manifest hash 相同 → duplicate；同 id 不同 manifest → `E_SNAPSHOT_ID_CONFLICT` 隔离；同 requestId 已验证但内容指纹不同 → `E_REQUEST_CONTENT_CONFLICT` 隔离；同 request 同内容 → duplicate；**已批准基线**自然键 `(source_system_id, resolved)`：同内容指纹返回既有快照并让新请求指向它，不同内容指纹 → `E_BASELINE_CONTENT_CONFLICT` 隔离（不静默作为新修订）。working-preview 不跨请求按基线去重，只按 request/snapshot 幂等。 

`content_fingerprint = sha256(canonical_json(sorted [[role, filename, artifact_sha256], ...]))`。`manifest_sha256 = sha256(exact manifest.json bytes)`。

## 5. `status --json` 契约（visual/UI 直接用，无前端改动）

`status_schema = "traceweave.doors.sync.status.v1"`。最终示例见 [build/demo/status.json](build/demo/status.json)。主要字段：

- `generated_at_utc`, `source{kind:"DOORS Classic",source_system_id,exchange_mode}`, `realtime:false`, `coordinator_version`, `audit_seq`, `snapshots_total`；
- `freshness_policy{warn_after_hours,stale_after_hours,warn_after_seconds,stale_after_seconds}`；`freshness{state:"fresh"|"aging"|"stale"|"no_active", code:"FRESH"|"AGING"|"STALE"|"NO_ACTIVE_EVIDENCE", stale:bool, age_seconds, age_hours, evaluated_at_utc, based_on_snapshot_id}` — 只按 active 的 `captured_at_utc` 与阈值提示，不是实时心跳；
- `active`: null 或快照摘要（`snapshot_id, request_id, baseline{kind,requested,resolved,approved,generation}, captured_at_utc, verified_at_utc, age_seconds, age_hours, freshness, stale, manifest_sha256, content_fingerprint, artifact_count, total_bytes, row_counts, modules[{role,module_path,module_version,artifacts[{filename,schema,sha256,bytes,data_rows}]}], artifact_hashes[{role,filename,schema,sha256,bytes,data_rows}], export_agent{name,version,client_version,export_host,product,simulated}, requested_by, approval{status,approved_by,approved_at_utc,note,allow_downgrade}, is_evidence_eligible, is_working_preview, awaiting_activation ...`）；
- `working_preview`: null 或显式选中的未批准 CURRENT 预览摘要（独立指针，**不是 active**）；`staged`: 待激活候选数组（含工作预览候选，`is_evidence_eligible:false`），每个带 `diff{against_snapshot_id,against_baseline,candidate_baseline,baseline_generation_from,to,summary{changed,added,removed,unchanged},changed_artifacts[{role,filename,from_sha256,to_sha256,from_rows,to_rows}],added_artifacts,removed_artifacts,unchanged_artifacts,note_code:"NO_ACTIVE_BASELINE"|"COMPARED_WITH_ACTIVE"}`；
- `requests{counts{queued,running,exported,verified,rejected,failed,timeout},total,recent[最多 N，按 updated_at 倒序]}`；每个 request 含 `request_id,status,baseline{mode,label?},levels,requested_by,note,created_at_utc,updated_at_utc,age_seconds,snapshot_id,agent_id,exported_at_utc,verified_at_utc,error{code,message,at_utc,source,quarantine_id?,codes?},next_action_code,next_step(中文提示),status_history[{status,at_utc,detail?}]`；
- `last_successful_sync{at_utc,snapshot_id,request_id}`, `last_sync{...counts}`, `last_failure{at_utc,kind,request_id,code,codes,quarantine_id,message,next_step}`（`bundle_rejected`/`request_failed`/`request_timeout`/`request_rejected` 中最新）, `quarantine{count_total,recent[]}`, `rejected_snapshots[]`。

`next_action_code` 枚举：`WAIT_FOR_WINDOWS_EXPORT_AGENT`（queued）、`WINDOWS_EXPORT_AGENT_EXPORTING`（running）、`WAIT_FOR_PLATFORM_VERIFICATION`（exported）、`AWAITING_REVIEWER_ACTIVATION`（staged 等审阅）、`ACTIVATED_AS_ACTIVE`、`SUPERSEDED_ARCHIVE`、`WORKING_PREVIEW_VIEW_ONLY`/`WORKING_PREVIEW_NOT_APPROVED`/`WORKING_PREVIEW_ARCHIVED`、失败时等于错误码（`EXPORT_FAILED`,`EXPORT_TIMEOUT`,`BASELINE_NOT_AVAILABLE`,`PLATFORM_REQUEST_TIMEOUT`,`E_HASH_MISMATCH`,`E_BASELINE_CONTENT_CONFLICT`,`REVIEW_REJECTED` 等）。UI 文案映射/完整 wireframe 说明见 [设计文档 §7](../docs/proposal/08-automated-doors-snapshot-sync.md)。

## 6. 演示数据

`demo/doors-source/` 是**完全合成**的航电演示需求（明确标注，不含客户数据），由 `scripts/build_demo_source.py` 生成：

```
source-index.json
baseline-1.2/{TOP,HLR,LLR}.doors.csv + TRACE_LINKS.doors.csv   # TOP 3 / HLR 5 / LLR 7 / links 12
baseline-1.3/...                                              # TOP 3 / HLR 6 / LLR 8 / links 14（HLR-003 修订、新增 HLR-006/LLR-008、LLR-002/005 修订）
working-preview/...                                           # Module Version=CURRENT，未批准草案（含新增 LLR-009）
```

CSV 含中文、逗号、引号、嵌入换行转义样本。`source-index.json` 把 `1.2(gen1)`、`1.3(gen2)` 标为 `approved:true`，`CURRENT` 不批准；它是导出站自己的视图，平台 `config.json` 的 `approved_baselines` 独立校验。合成路线里每个基线都有对应的 links fixture，故演示配置 `LINKS.baseline_aware=true`；**真实链接 DXL 只读 CURRENT，生产配置应设 `baseline_aware:false` 并从批准请求排除 LINKS**，详见 `windows/README.md`。 

## 7. 真实 Windows 代理模板（未实测）

见 [windows/README.md](windows/README.md)、[windows/ExportAgent.ps1](windows/ExportAgent.ps1)、[windows/ExportAgent.config.sample.json](windows/ExportAgent.config.sample.json)、[windows/task-schedule.template.xml](windows/task-schedule.template.xml)。反复强调：**`TEMPLATE_UNVERIFIED`**；未在 Windows/PowerShell/真实 DOORS 上执行，也未做 PowerShell 语法检查；凭据提供、DXL 旧版 API、Process.Kill 子树/Job Object、ACL 与 Task Scheduler 均需现场按 8.3/9.2 手册与 IT 安全批准补齐。脚本不按映像名杀进程，不保存口令，不算 DXL 哈希（DXL 只写文件；哈希/清单/超时/日志由包装器在最终文件出现后处理）。

## 8. 测试与复现

```bash
bash doors_sync/scripts/demo.sh                          # 确定性协议 demo；重建 build/demo
python3 doors_sync/scripts/build_demo_source.py          # 重新生成合成 CSV（可复现）
cd doors_sync && python3 -m unittest discover -s tests -v # 48 tests（stdlib，~2s）
```

覆盖：初始化/请求 wire/校验错误；跳过计数/模板版本告警；非基线感知角色拒绝；完整 staged→人工 activate 流程；latest-approved 解析请求/实际基线；working-preview 未批准且不能替换 active/需显式标志；暂存不自动 active；重复投递不重复入库不重复审计；同批准基线同内容返回既有快照、不同哈希隔离；同请求不同内容冲突；同 snapshotId 冲突；SHA/大小篡改；坏 CSV（BOM/UTF-8/CRLF/重复 ID/行版本/行数）；缺模块/缺文件/多余文件/未知 schema/未知字段/脚本哈希不符；路径穿越多形态；符号链接（artifact/manifest/顶层）；hidden/partial/无 manifest 忽略；stale/错误基线/agent 失败/超时/平台超时/迟到包；降级拒绝与显式 allow（含审计）；审阅拒绝；损坏 state、未初始化、锁超时/陈旧锁回收；strict JSON/原子写；CLI 退出码/JSON；watch 轮询；固定时钟/固定 ID 输出逐字节确定性。

**没有测**：真实 `doors.exe`/DXL/PowerShell/Task Scheduler/Windows ACL/真实网闸；签名/HMAC；多 coordinator 并发（仅单 host 文件锁，SMB 上不可靠）；需求正文语义正确性；真实 DOORS 行顺序/Modified 精度。设计、状态机、UI 文案、上生产验收清单见 [docs/proposal/08-automated-doors-snapshot-sync.md](../docs/proposal/08-automated-doors-snapshot-sync.md)。
