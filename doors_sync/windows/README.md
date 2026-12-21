# Windows 导出站参考模板（`TEMPLATE_UNVERIFIED`）

> **状态：`TEMPLATE_UNVERIFIED` — 只是参考模板/脚本骨架，不是已在真实 Windows + DOORS 8.3/9.2 上验证的交付件。**
> 本次开发机是 macOS，没有 Windows、PowerShell、`doors.exe` 或 DOORS 许可。下面所有内容 **没有执行、没有在真实 DOORS 中编译 DXL、没有经过现场 ACL 测试**。上生产前必须按 [docs/proposal/08-automated-doors-snapshot-sync.md](../../docs/proposal/08-automated-doors-snapshot-sync.md) 和 `docs/proposal/01-doors-integration.md` 的验收清单在测试库验证，并由现场 IT/安全批准。

## 文件

| 文件 | 用途 | 验证边界 |
|---|---|---|
| `ExportAgent.ps1` | 计划任务调用的单次轮询代理模板：读 `queue/pending.json` → 按请求渲染 DXL → `doors.exe -batch` → 超时/日志/哈希/清单 → 原子发布 inbox → 写 outbox 进度/结果 | **TEMPLATE_UNVERIFIED；未真正运行或 PowerShell 语法检查** |
| `ExportAgent.config.sample.json` | 导出站配置样例（无密码/令牌）；占位符、角色、模板路径与 SHA-256、超时、本地 state/log 目录 | 需替换为现场批准值 |
| `task-schedule.template.xml` | Windows Task Scheduler 任务 XML 模板：专用低权限账户、最小权限、每 5 分钟、禁止并发、单次上限 20 分钟 | **未导入测试**；账户/路径为占位符；需管理员按现场策略调整 |

真实执行时还要把 `doors/export_llr_csv.dxl` 与 `doors/export_trace_links_csv.dxl` 以只读方式部署到配置的 `dxl_template` 路径；这两个 DXL 也是未实机验证的参考模板。配置里的 `dxl_sha256` 必须与现场批准版本一致（当前参考值：需求模板 `4b583215…5544`，链接模板 `313dc477…5ef0`，完整值见样例/`doors_sync/demo/doors-source/source-index.json`）。

## 脚本实际做什么

1. 以 `-Config <json> -Once` 启动（无 `-Once` 时循环轮询 `poll_interval_seconds`；计划任务用 `-Once` 每次新起进程）。
2. 读取 `%exchange_root%\queue\pending.json`，仅处理 `status=queued` 且本地 `processed.json` 中没有完成记录的请求；忽略非队列目录/隐藏 `.staging`。
3. 解析请求的基线模式：
   - `pinned-baseline`：仅当标签在导出站自己的 `approved_baselines` 中；否则结果 `failed / BASELINE_NOT_AVAILABLE`，**绝不回退 CURRENT**；
   - `latest-approved`：只在本站 `approved_baselines` 中取 `generation` 最大者，并把实际版本写入 manifest 的 `resolved`；请求意图写入 `requested="latest-approved"`；
   - `working-preview`：显式 CURRENT，manifest 记录 `kind=working-preview, requested=resolved=CURRENT, approved=false, generation=null`。
4. 写 `outbox\progress\<requestId>.json`（running）。
5. 为每个请求的 `levels` 角色在 `work_dir\run-<req>-<nonce>\<ROLE>\` 新建独立目录：核对 DXL 模板 SHA-256 → 将模板中的 `outputPath`（需求模板还包括 `modulePath`、`useBaseline`、`baselineMajor/Minor/Suffix`）替换成这次运行的值 → 启动 **仅一个由本脚本 `Process` 对象持有的** `doors.exe -batch <run.dxl> -project … -user …`。
6. `WaitForExit(timeout_seconds*1000)`；超时只 `Process.Kill()` 自己启动的 PID，记录 `EXPORT_TIMEOUT`，**不按映像名杀 `doors.exe`**，不发布半成品。不把退出码当作成功；必须在该次全新目录看到最终 `.doors.csv`，非空、BOM 正确、`Import-Csv` 能读出行数，再计算真实 SHA-256/字节数。模板按 `doors-dxl` 的 stdout 契约解析并写入清单：需求 `skippedWithoutId` → `skipped_without_id`；链接 `skippedMissingEndpointId`/`skippedUnresolvedTarget` → `skipped_missing_endpoint_id`/`skipped_unresolved_target`。这些跳过计数是对账元数据，**不得忽略**；批准 DXL 的 stdout 缺少这些计数时脚本 fail-closed（`EXPORT_FAILED`，不发布）。链接零匹配的 header-only 文件合法（平台 `W_EMPTY_LINKS` 警告），计数仍保留。
7. 任一角色失败/缺文件/CURRENT-only 角色误用于批准基线 → 不发布 manifest，只写 `outbox\results\<req>.json`：`failed|timeout` + `code/message`。
8. 全部角色成功：在 `inbox\.staging\<snapshotId>.<nonce>.partial\` 写入 `artifacts\*`（逐文件复核 SHA-256），**最后写 `manifest.json`**（UTF-8 无 BOM；平台拒绝带 BOM 的清单 JSON），然后把整个目录 rename 到 `inbox\<snapshotId>`；之后写 `outbox\results\<req>.json` `status=exported`。
9. 本地 `state_dir\processed.json` 记录已完成请求；日志只写事件、路径、行数、哈希、错误，不写密码/需求正文。

## 凭据与进程边界（必须由站点补齐）

- 模板**不实现凭据提供器**、不加 `-password`、不保存任何口令/token。`doors_extra_args` 仅允许非秘密开关，由 IT 审批。
- `Invoke-DoorsBatch` 目前只传 `-batch <dxl> -project <project> -user <dedicated-account>`。真实 8.3/9.2 如何在该专用账户下完成批处理认证（集成登录、批准的凭据代理、许可服务器策略等）需要现场按手册与安全要求实现；若只能交互式输入口令，计划任务会超时失败，不能用把口令写进脚本/参数来绕过。
- 只杀自己启动的 `Process`。若 `doors.exe` 会派生子进程，需在 `Start()` 后把自有进程加入 Windows Job Object 并只终止该 Job；该部分未包含、需现场验证。**禁止** `Stop-Process -Name doors`、`taskkill /IM doors.exe`、按会话/共享进程批量清理。
- 一个站点只允许一个代理实例写 `inbox`/`outbox`；任务模板 `MultipleInstancesPolicy=IgnoreNew` 只是其中一层，仍需现场验证。
- 脚本未实现自动重试：超时/失败写结果让平台展示，由人或下一次显式请求重试；不要无限重试抢许可/锁。

## `LINKS` / `TRACE_LINKS` 的重要限制

`doors/export_trace_links_csv.dxl` 只读 **CURRENT 工作版本模块**，没有基线加载开关。因此样例配置把 `LINKS` 标为 `"baseline_aware": false`：

- 模板不会把 CURRENT 链接塞进“已批准基线”快照：若批准基线请求的 `levels` 含 `LINKS`，脚本返回 `ROLE_NOT_BASELINE_AWARE` 失败结果，不发布。
- 平台侧应把生产 `config.json` 的 `roles.LINKS.baseline_aware` 也设为 `false`：`request` 会在创建前拒绝该组合（`ROLE_NOT_BASELINE_AWARE`），`sync` 也会拒绝带 LINKS 的 approved-baseline 清单（`E_ROLE_NOT_BASELINE_AWARE`）。演示配置是 `simulation`，其合成数据自带每个基线的链接文件，所以演示中为 `true`，**不可照搬到生产**。
- 在真实链接模板未支持基线前：批准基线请求只用 `--levels TOP,HLR,LLR`；链接可以单独以 `working-preview` 导出用于查看（未批准），或由现场把链接模板改造成显式加载基线版本并完成实机验收后，再把两边 `baseline_aware` 改为 `true` 并更新批准哈希。

## 部署步骤（建议，待现场验收）

1. **先读方案**：确认 8.3/9.2 确切补丁、认证、许可（批处理可能占一个许可）、模块路径、自定义属性真实名称、基线标签、DXL 旧版 API 可用性。先在测试库。
2. **账户与主机**：专用 Windows 导出站/受控自动化桌面；专用低权限只读账户（只读目标模块/基线，允许运行批准 DXL；不能编辑、建基线、改脚本）；个人账户不进入自动链路。
3. **目录与 ACL（最少权限、单向）**
   - `%exchange_root%\queue`：导出站账户只读；平台同步服务/协调器可写。`outbox`：导出站账户只写（及读自己结果可选）、平台读。`inbox`：导出站账户只写（含 `.staging` 建/改名）；平台账户读+移走/隔离，导出站账户不应有读/改权限更佳。
   - 摆渡若用受控共享/单向交换：摆渡进程身份单独设立；不要开放双向 SMB 到 DOORS 数据库网络，不把导出站做成域控/高权主机。生产最好把入站 `inbox` 再做一次单向拷贝/网闸批准。
   - 程序/模板目录（`C:\TraceWeave\doors-sync`、`C:\TraceWeave\doors-sync\templates`）管理员可写、代理账户只读；`ProgramData\TraceWeaveDoorsSyncAgent\{work,state,logs}` 只允许代理账户与管理员；日志/工作目录保留策略由站点定，防止磁盘写满。
   - 平台 `config.json`/`state.json`/`audit.jsonl`/`snapshots` 只允许平台同步服务与受权管理员写；导出站不应能写平台状态。共享目录要禁符号链接/重解析点（或平台检测到即拒绝并隔离）。
4. **放置文件**：参考模板经审阅、现场修改后部署；`ExportAgent.config.sample.json` 复制为 `C:\ProgramData\TraceWeaveDoorsSyncAgent\agent.config.json`（管理员/系统可写、代理只读），替换角色、路径、基线、哈希；**不写密码**。
5. **注册任务**：管理员在导出站用 Task Scheduler 导入 `task-schedule.template.xml`（或 `schtasks /Create /XML ... /RU DOMAIN\svc_traceweave_doors /RP *`，口令由现场 IT 以不回显方式输入，不进文件/历史）；确认运行账户、最小权限、每 5 分钟（可按现场改 1–15 分钟）、禁止并发、单次 ExecutionTimeLimit 大于脚本 `timeout_seconds` 余量。任务在用户未登录时运行需站点批准策略与许可；域 GMSA 等可按现场改 XML。
6. **先空跑**：`ExportAgent.ps1 -Config ... -Once` 在无 pending 时只写日志；确认不弹交互窗口。再在**测试库**用平台 `request` 一个最小模块，观察 progress/exported/result 与真实日志；检查真实 DXL 在确切补丁上是否可编译/导出、BOM/CRLF/表头/行数、基线模式 `load(...false)` 是否作用于指定版本而非碰巧 CURRENT。
7. **故障注入**：让模块被锁/改错路径/许可不可用/模板哈希错 → 应无最终快照、outbox `failed` visible、平台不显示 staged、不激活任何东西。人为让导出超过 `timeout_seconds` → 只终止自有 PID、`timeout/EXPORT_TIMEOUT`；验证其他工程师的 `doors.exe` 不受影响。磁盘只读/满/目录权限错 → 不得留下可被平台验收入口的 bundle。重复投递/重放 → 平台幂等或隔离，不重复入库。
8. **监控与运维**：计划任务 Last Run Result；`logs\agent-YYYYMMDD.log`；`outbox\results` 失败码；平台 `status.json` 的 `last_failure/requests.next_step`；定期核对任务未运行/许可过期/磁盘余量/模板哈希漂移。脚本不自动补跑或无限重试；失败由平台提示“重新发起同步”。

## 已知未验证/需现场修的点（逐条验收）

- 全部 PowerShell 语法、`ReadToEndAsync`/`WaitForExit`/`Process.Kill` 行为、`Import-Csv` 对含嵌入换行/逗号/引号字段的行数统计、ConvertTo-Json 的数值/数组/null 形状、路径/共享权限、Task Scheduler XML。
- `doors.exe -batch` 参数形状、`-project/-user`、授权登录、退出码语义（模板只看最终文件和清单）、旧版是否接受 `//` 注释、模板 regex 渲染是否与现场批准 DXL 文本完全一致（不一致应 fail closed）。
- DXL 模板本身 `doors/export_llr_csv.dxl` / `doors/export_trace_links_csv.dxl` 的编译、基线加载、属性存在性、BOM 写出、rename 行为（见 `doors/README.md` 与 `docs/proposal/01`）。
- 崩溃恢复：若发布 inbox 后、写 outbox result/本地 processed 前崩溃，重跑可能遇 `SNAPSHOT_ID_COLLISION`（不同 capturedAt 导致 manifest hash 不同）；需人工检查 inbox/outbox/quarantine，不能盲目删历史。若 `Process.Kill()` 后旧进程/许可未释放，需现场处理。
- 真实网络摆渡延迟、ACL/杀毒/EDR 对脚本和 `doors.exe` 子进程的影响、代理账户能否读取共享目录并原子 rename。
