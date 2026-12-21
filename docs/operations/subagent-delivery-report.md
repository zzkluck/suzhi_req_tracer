# 子智能体 `AMBIGUOUS_DELIVERY` 只读取证报告

- 调查日期：2026-12-17（Asia/Shanghai）；日志快照截至约 10:51:42，主会话状态核对到约 10:52:16。
- 范围：只读检查当前桌面安装、当前 profile、本工作区 DSH 会话存档和本机监听端口；未改安装、配置、服务、计划任务或任何 Agent 状态。日志只在 `/tmp` 解压副本上检索，报告不复述凭证或业务正文。

## 1. 摘要

1. **这是模型服务传输故障，不是 DSH 子智能体回传/落盘失败。** `AMBIGUOUS_DELIVERY` 不是 DSH 核心产生的错误码；它由当前桌面 profile 安装的模型提供方插件 `dsh-opencode-go@0.7.0` 的 `ambiguousDelivery()` 生成，原文是 `dsh-opencode-go/deepseek-v4.1-flash: WebSocket delivery uncertain. Check this turn before retrying.`。这里的 WebSocket 是**宿主到 OpenCode Go 模型网关的出站推理连接**，不是 GUI `http://127.0.0.1:60154` 的本地连接，也不是父子 Agent 的内部消息通道。**置信度：高。**
2. **触发的直接条件已还原（置信度高）：** 插件的 WebSocket 推理请求已经交给底层发送（`delivery.pending=true`），随后流以错误/非正常终止，插件无法确认网关是否已接收或已产生计费；为避免重复计费/重复执行，它**故意不自动重放或换号**，将整个模型 turn 以该错误终止。自动回退只允许 `not-sent`、明确 `rejected` 等可证明未受理的情况。
3. **具体是哪一种网络事件（对端断连、代理重置、异常帧、网关首帧超时等）没有留痕，不能下结论。** 持久化记录只有统一错误码与统一文案，没有 SDK 的 close code、phase 或 timing 明细。**对具体网络诱因的置信度：低/未知。**
4. **本工作区实际发生 3 次，不只两次：** `doxygen-trace` 10:25:07.930、`gtest-trace` 10:35:24.923、以及**主会话自己**在 turn 14 的 10:37:18.935。三次的 `turn/end` 都是 `kind:"error"`、同一 provider/model、同一错误码；同期大量其他模型调用正常，是间歇故障。
5. **“后来原始 doxygen-trace 的 closing message 又送到了”不是延迟补送。** 原 turn 1 在最后一步失败，从未产出提交的 closing message；10:26:46 它被另一子智能体 `solution-architect` 发来的普通消息唤醒，开始 **turn 2**，重新生成报告并完成，10:33:07.068 才正常结束。`gtest-trace` 同样在 10:42:21.940 被消息唤醒为 turn 2，**截至 10:51:42 仍在运行并正在写 `docs/proposal/05-test-traceability.md`**。
6. **当前最紧急的协调风险：** 10:51:28 的 `list_agents` 同时显示原 `gtest-trace` 与补派的 `gtest-recovery` 都在 running；前者此时正在用 `apply_patch` 写 `docs/proposal/05-test-traceability.md`。两者可能争同一交付物，应立刻明确单一写者/只读复核者，避免互相覆盖。

## 2. 事件时间线（均为 2026-12-17 Asia/Shanghai）

| 时间 | 证据（会话记录 seq） | 已确认事实 |
| --- | --- | --- |
| 09:53:53 起 | 主会话 `subagent/catalog` seq 127–133 | 首批 7 个后台子智能体启动，`doxygen-trace` 的子会话为 `83f9569d-96fe-40db-946b-7810cf116bf8`。 |
| 10:14:55 | 主会话 seq 291 | 启动 `gtest-trace`，子会话 `690cf6e1-37ab-4a9e-8d57-0856e1b6e441`。 |
| 10:25:07.929–.930 | `doxygen-trace` seq 493–496 | turn 1 step 70 的 `assistant/attempt` 只含 reasoning 起始与推理片段，随后 `finish.reason=error` → `turn/end reason=error`，code `AMBIGUOUS_DELIVERY`。**该步没有提交 `assistant/message`，没有 closing 文本。** 此后 session 无新事件，直到 10:26:46。 |
| 10:25:07.939 | 主会话 seq 325 `agent/inbox/spliced` | `subagent-settled` 通知：`doxygen-trace failed before it finished. It left no closing message. Subagent failure (code: AMBIGUOUS_DELIVERY)`。 |
| 10:26:00.339–.352 | 子会话 `ea1910d9…`；主会话 seq 350 | 主会话补派 `doxygen-recovery`（`ea1910d9-82c0-42da-b5fb-8ef8f9ead133`）。 |
| 10:26:46.645–.676 | `doxygen-trace` seq 497–500 | `session/end-seed`；`agent/inbox/spliced` 收到 **`solution-architect`** 的 agent 消息；`turn/start {"turn":2}`。这是新 turn，不是原 turn 重连或补送。 |
| 10:30:48；10:33:03 | 主会话 `list_agents` 结果 seq 411、439 | 两次都显示 `doxygen-trace [running]`。当时 turn 2 确实在运行，状态并非错误。 |
| 10:33:07.065–.083 | `doxygen-trace` seq 583–585；主会话 seq 442 | turn 2 提交完整 `assistant/message` 并 `turn/end completed`；主会话 inbox 当场收到 `doxygen-trace finished` 及约 4.4 KB 的 closing 内容。 |
| 10:35:24.919–.939 | `gtest-trace` seq 428–430；主会话 seq 443 | `gtest-trace` turn 1 step 65 `assistant/attempt` 只有 finish error，无提交文本；`turn/end error` 同码；主会话 inbox 收到同一格式失败通知。 |
| 10:37:18.935–.940 | 主会话 seq 444、446 | **主会话自身 turn 14** 的模型请求也以同码失败、turn error。该 attempt 已流式收到约 170 字符文本片段和 `subagent` 工具调用参数片段，但日志中没有对应的已提交 `assistant/message` 或 `tool/call`：**该步未生效，包括未执行那次 subagent 调用。** turn 14 始于 10:32:42.589，此后一直无新 committed 消息。 |
| 10:38:27.738–.760 | 主会话 seq 447–454 | 用户新消息开启 turn 15；此前 10:33:07 与 10:35:24 已进入 inbox 的两条通知，直到此时才一起成为模型可见的 `user/message`。所以主智能体在心流中“很晚才看到”通知，直接原因是它自己的 turn 14 也被同一故障打断。 |
| 10:41:13.939–.994 | 主会话 seq 467–475 | 主会话在 turn 15 补派 `gtest-recovery`、`visual-director`、`delivery-forensics`。 |
| 10:42:21.909–.940 | `gtest-trace` seq 431–433 | 原 `gtest-trace` 被 `solution-architect` 的 agent 消息唤醒，`turn/start {"turn":2}`。主会话此时并未向它发新消息。 |
| 10:43:34；10:51:28 | 主会话 `list_agents` seq 515、后续结果 | 10:43:34：`doxygen-trace [inactive]`、`gtest-trace [running]`、`gtest-recovery [running]`。10:51:28 同样三者并存 running 为原 gtest + recovery。前者 running 是真实的恢复运行，不能据旧失败通知判断为“状态卡住”。 |
| 10:51:28.677–.702 | `gtest-trace` turn 2 seq 445–447 | 原 `gtest-trace` 调用 `apply_patch` 写入 `docs/proposal/05-test-traceability.md`；10:51:42 仍 running。同窗口 `gtest-recovery` 也在运行。 |

## 3. 错误码的源码语义

### 3.1 产生位置（真实文件，可读）

安装版本：`DSH_INSTALL_DIR=/Applications/DeepSeek Harness.app/Contents/Resources/app.asar/dsh/node_modules/@deepseek-ai/dsh`，其 `package.json` 为 `@deepseek-ai/dsh 0.3.0-rc.3`。问题插件是桌面 profile 的真实文件（不在 asar 内）：`~/.dsh/profiles/desktop/node_modules/dsh-opencode-go`，`package.json` 与 `lib/build-info.json` 均为 **0.7.0**。profile 的 `cordis.patch.yml` 把 `agent-default-model` 指向 `provider: dsh-opencode-go`、`model: deepseek-v4.1-flash`，`opencode-go.config` 未写 `transport` 或超时覆盖；插件 README 第 164 行说明未设置时默认 `websocket`。

`~/.dsh/profiles/desktop/node_modules/dsh-opencode-go/lib/index.js` 是压缩后的**单行**文件（约 204 KB）。关键点以字符偏移定位：

| 字符偏移（约） | 保留的函数名/代码 | 语义 |
| --- | --- | --- |
| 81,102 | `ambiguousDelivery()` → `Le()` | 返回 `sn.fromFailure({code:"AMBIGUOUS_DELIVERY", message:"WebSocket delivery uncertain. Check this turn before retrying."})`。错误码原文只在这里出现。 |
| 80,070 | `assertSafeReplay(u, error)` → `Uc` | 根据 SDK 网络错误的 `reason.delivery` 及首帧分类：只有确认 `not-sent`、`rejected`，或首帧是明确的、未带 output/usage 的网关拒绝时，才允许安全回退/恢复；其余（包括已发出请求后状态未知、已收到过流式数据、无法解析首帧）抛统一不确定错误。 |
| 约 82,300 | `Inference` 的 `onSend` 回调 | 真正送出 WebSocket 帧时执行 `request.delivery.pending = true`。只有后续被判定为可安全重放时才清零。 |
| 约 88,200–88,500 | `stream()` / `streamGoAccounts()` 的 catch | 捕获到不确定投递后直接向上抛 `AMBIGUOUS_DELIVERY`，不换账号、不 HTTP 重试。 |

插件 README（真实文件 `~/.dsh/profiles/desktop/node_modules/dsh-opencode-go/README.md`）：

- 第 40 行：0.7.0 默认优先 WebSocket 增量传输，握手失败或协议不支持时回退 HTTP SSE；**“发送后状态不明停止重试以避免重复计费”**。
- 第 168–169 行：`websocket`（默认）用于稳定会话的官方 Go OpenAI 端点；`http` 始终走 HTTP SSE、每轮发送完整上下文。
- 第 173 行：确认未发出/首帧明确拒绝可自动回退 HTTP 最多一次；**“发送后状态不明时，插件停止自动重放，请先核对本轮是否已执行。”**
- 第 160 行：排查可在启动前设 `DSH_GO_TIMING=1`，宿主日志记录 `llm-opencode-go timing`（模型、传输方式、连接复用、各阶段毫秒，不含正文/凭证）。当前调查未启用、也未改环境；现有日志没有这些 timing。

底层 `~/.dsh/profiles/desktop/node_modules/@opencode/ai/dist/route/transport/websocket-pool.js` 约 50 行、252 行、268–270 行以及 `websocket.js` 约 274–289 行显示：SDK 对“已开始发送但未收到可确认的 provider 首帧/终态就关闭或不完整结束”的网络错误标记为 `ambiguous`；插件再把这种状态映射成上述错误码。SDK 也区分 `not-sent` / `rejected` / `accepted`。

### 3.2 DSH 核心只是报信者

在 `app.asar` 的 23,275 个可扫描条目中检索不到 `AMBIGUOUS_DELIVERY` 字面量（asar 内为虚拟路径，经 Electron 的 ASAR-aware `fs` 只读访问）。DSH 核心 `app.asar/dsh/node_modules/@deepseek-ai/dsh-subagent/lib/index.js`：

- 第 469 行 `settlementSummary()`：子级结算 `stopReason === "error"` 时生成 `Background subagent <name> failed before it finished.`。
- 第 1239 行 `endingDiagnostic()`：只取子级最终错误的 `code` 生成 `Subagent failure (code: …)`，**故意不输出原始 message**（避免响应正文泄漏）。
- 同一文件的结算通知构造：若最终输出无文本块，就写 `It left no closing message.`。

因此主智能体收到的整句只是对“子会话自己的 turn 以 error 结束”的忠实摘要。核心没有“回传超时/ACK 丢失”的 `AMBIGUOUS_DELIVERY` 分支，也没有证据表明它把已成功结算的消息延迟重送。**把该码解释成“子智能体投递失败”是错误码命名加核心只显示 code 造成的归因误导。**

### 3.3 为什么不是超时、超大 final 或高并发直接导致

- **不是默认超时。** 插件默认 `streamIdleTimeoutMs=300000`（5 分钟）、`requestTimeoutMs=1800000`（30 分钟）、`requestPreparationTimeoutMs=60000`（准备阶段，出错只会是 `TIMEOUT`，且此时 `pending=false`）；SDK 默认 idle 30 分钟。三次从该 step 开始到错误分别约 **32.7 s、71.4 s、255.0 s**；主会话那次总时长都短于 300 s，且已经流式收到多块内容，不可能由默认 idle 或总超时触发。profile 未见超时覆盖。
- **不是超大的 closing message 压垮回传。** `doxygen-trace` 失败步只收到 reasoning 起始；`gtest-trace` 失败步只有 finish error；两者都没有产出待发送的 closing 文本。主会话那次反而是**已收到部分文本/工具调用增量后**中断。成功送达的 `doxygen-trace` closing 通知（10:33:07，约 4.4 KB 内容）正常。故障发生点在**模型生成的流式响应**，不是最后的父子消息帧大小。
- **高并发/共享网关拥塞是合理怀疑但不能证实。** 故障窗口 10:25–10:37 同时有多个子智能体活跃，10:30 左右 running=7；但同窗口多数 turn 正常完成，三个错误分散在两个子会话和主会话，且无网关侧日志、无时序因果检验。降低并发最多是低风险预防措施，不应宣称为根因或保证有效。

## 4. 根因判断与置信度

| 命题 | 结论 | 置信度 | 依据/为何不能更高 |
| --- | --- | --- | --- |
| 错误来自 `dsh-opencode-go@0.7.0` 的出站模型 WebSocket 推理传输，不是 DSH 核心子智能体投递、不是 GUI 本地 WS | 确认 | **高** | 精确文案和错误码在插件源码唯一匹配；三个错误对象都带 `dsh-opencode-go/deepseek-v4.1-flash:` 前缀；该插件默认 WebSocket；核心只是格式化 `stopReason=error`。 |
| 触发状态是“请求已送出后、无法确认服务端是否受理/完成”的 fail-closed 路径 | 确认 | **高** | `onSend` 置 `pending=true`；`assertSafeReplay`/catch 只在 pending 且非安全类别时返回 `ambiguousDelivery()`；与日志中部分输出后失败、无提交一致。 |
| 三次都是同一底层故障、与负载/并发有关 | 只能确认同码同 provider；共同诱因未知 | **低** | 错误对象未保留 cause/close code，插件 runtime timing 默认关闭，无网关侧数据，无法做因果。 |
| 默认超时或大 closing 消息是原因 | 证据不支持/基本排除 | **中高（排除）** | 见 3.3；缺失的底层原因无法完全排除某些非默认网络超时。 |
| 子智能体状态列表与结算通知存在 DSH 状态竞争 bug | 证据不支持 | **中高（排除为本次解释）** | 所有可查 `list_agents` 快照与子会话是否正在运行 turn 相符；表面矛盾由 peer 消息重启新 turn 解释。未直接读取 GUI 渲染层，无法解释用户看到的每个 UI 瞬间。 |
| DSH 核心或插件存在明确可复现的代码 bug | 未确认 | **低/未知** | 观察到的是有意设计的保守不重放语义和错误信息可观测性缺陷；缺底层网络事件，无法指出应改哪条条件。 |

**为何根因不能给“高”到具体网络原因：** 持久化 `assistant/attempt` 的 finish 只有 `code + message`；DSH 日志不保存被吞掉的底层异常，`DSH_GO_TIMING` 默认关闭，当前无抓包/代理日志/网关请求 ID；只读约束下不能重放或注入来复现。故能高置信定位到**传输层不确定投递、服务方/网络侧或连接稳定性方向**，不能宣称是 DNS、代理、某 close code、网关 bug、或 DSH 某行逻辑错误。

## 5. 对已完成工作的影响

- 失败只抹掉**当前未提交的模型 step/attempt**；此前每个成功 `tool/call → tool/result` 已写入会话日志并实际落盘。`doxygen-trace` 在 turn 1 的 step 69 已完成最后工具调用，10:24:35 还有提交的 assistant/tool 记录，随后 step 70 才失败；其生成器、真实 XML、报告内容素材已在盘。`gtest-trace` 此前 64 个 step 的原型、测试与真实输出同理保留，缺的是最后成文。
- 被中断的 attempt 未提交：主会话 turn14 的 `assistant/attempt` 有 170 字符 text 增量（拆成 49 个流式片段）及一个 `subagent` 工具调用的参数增量，但**没有提交的 `assistant/message`、没有 `tool/call` 事件、也没有新子会话 catalog**，所以那次 subagent 没有启动；不能把“流出来过”当成已执行。
- 后续：`doxygen-trace` turn2 10:30:55 写报告、10:33:07 正常完成并向主会话结清；`doxygen-recovery` 10:43:29 完成。`gtest-trace` turn2 10:51:28 正在写 `docs/proposal/05-test-traceability.md`，同时 `gtest-recovery` 也 running——**存在重复写同一文件/两套结论不一致的现实风险，最终质量尚未核验。**
- 未发现工作区产物丢失或 DSH 自动重复执行工具的证据；不对业务文件内容质量背书。

## 6. 可执行缓解

### 6.1 现在就能做（不改 DSH/配置）

1. **立刻去重 gtest 写者。** 通过现有协调消息指定 `gtest-trace` 与 `gtest-recovery` 中仅一个负责写 `docs/proposal/05-test-traceability.md`，另一个只读复核或停止写；待两者稳定后核对报告完整性/版本（是否有半截表格或覆盖，10:51:42 原 trace 自己就发现刚写的报告尾部可能被截断）。不要因为旧失败通知把 running 的原 trace 当僵尸。
2. **把 `AMBIGUOUS_DELIVERY` 当作“本轮模型结果不确定、需对账”，不是“任务失败”。** 收到通知先看：(a) 该子会话最新记录时间/最后提交 step；(b) 工作区产物与测试；(c) `list_agents` 当前是否被别人的消息唤醒成新 turn。若已有产物且子级继续可用，优先给原会话发短的继续/收口消息；只有确认原会话 inactive 且欠交付时才派 recovery，并在 handoff 明确“先读已有产物、不要重写”。本次主会话正是在原 `gtest-trace` 于 10:42:21 被唤醒之前派了 recovery，随后形成双写者，应作为流程教训。
3. **子智能体交付协议：先落盘、后短回执。** 每个阶段用工具调用把报告/结果写入文件（工具结果会持久化）；结束前再用一次工具调用给主智能体发短消息，只含“产物路径 + 验证命令/关键数字”，最终答复保持短小并指向文件。这样最后一步模型请求即使再次 ambiguous，主会话仍有可用的持久交付。该措施是**降低再发生时的损失**，不是已证实的根因修复（本次失败并非大消息造成）。
4. **补跑/继续按新 turn 进行，但不要盲目重放副作用。** DSH 已把失败的 attempt 丢弃，所以本次两次子级失败步未执行的工具调用不会重复；但上游可能已经生成/计费，`README` 明确提醒先核对。恢复时用“检查现有文件/已完成哪些外发动作”开头；写操作保持幂等、先检查再写。对 read-only 调研可大胆继续；对外发送、支付、提交等副作用动作先核实是否已发生。不要为了“补回来”直接重发旧 closing 文本或手工重放网络请求。
5. **可选配置缓解（由用户决定，本次未改）：** 在 DSH Go 高级设置→传输协议把 `transport` 从默认 `websocket` 改为 `http` 并保存（或由用户编辑 profile 的 `opencode-go.config.transport`）。README 明确 `http` 始终走 HTTP SSE，代码里这条 `AMBIGUOUS_DELIVERY` 只在 WebSocket 推理路径产生，因此后续请求可绕开该类故障；HTTP 仍有自己的超时/错误，不能保证不出错。若继续用 WebSocket 做复现，下次启动前可设 `DSH_GO_TIMING=1` 收集阶段耗时；这只是 README 的提示，本次未启用。降低并发只能是观察期预防，非证据证明。

### 6.2 给 DSH / 插件维护者的长期修复

- **可观测性（最小且高价值）：** `dsh-opencode-go` 的 `ambiguousDelivery()` 把所有底层原因压成同一句，且未把 SDK 的 `Network` error `code`/phase/close code、SDK `delivery` 值、是否已见首帧/增量等写入会话诊断。建议在保留报错文案兼容的同时，把脱敏的结构化 cause 与 timing 记录到宿主结构化错误/日志；上述字段本来不包含提示正文或密钥。这样“网络断了/网关首帧拒绝/本地取消/超时”才能区分。
- **策略建议（需产品评估）：** 同一会话发生一次 ambiguous 后，**本轮不重放**是对的；可考虑对**后续新 turn**自动切换 HTTP SSE 一段时间（或提供“严格不重试”/“改用 HTTP”快捷开关），避免连续踩同一连接栈。SDK 已有 `streamFailures`/sticky HTTP 概念，但本次插件路径是否接入足以规避此问题未验证，不应直接宣称已修复。
- **DSH 核心诊断：** `endingDiagnostic()` 只显示 `Subagent failure (code: AMBIGUOUS_DELIVERY)`，用户自然理解成子智能体回传失败。建议保留 code 同时附上 provider 来源或安全的原始 message/错误命名空间（如 `dsh-opencode-go/UPSTREAM_WS_DELIVERY_UNCERTAIN`）；这是可读性/归因缺陷，删除正文消息的做法本身有隐私理由，不应简单恢复原 message 全文。
- **若要修根因：** 目前没有任何依据改 DSH 核心的 subagent 状态机；应拿着开启 timing 后复现的 SDK 底层错误再去修连接稳定/重试边界。`ambiguousDelivery`、`assertSafeReplay` 是有意 fail-closed，不是可直接判定错误的 bug 位置。

## 7. 局限与未验证项

- 只分析了当前工作区 13 个会话文件的只读解压副本（主会话 + 子会话；Zstd 原档未被修改）及必要的安装/插件文件；未读其他 workspace 的聊天，未导出凭证。证据引用使用 seq/时间而非无关正文。
- 未取得底层 WebSocket close code、目标 URL 的 DNS/连接质量、代理状态、网关服务端日志或请求 ID；不能区分服务端主动断流、网络路径问题或 SDK 协议细节。`DSH_GO_TIMING` 未开启，历史 timing 已不可补。
- 未真实重放或故障注入；对 HTTP 切换后的可靠性、降低并发是否有效均为未知，只给出基于源码/README 的机制判断。
- 未直接检查 GUI 渲染层“running/inactive”显示；结论仅限可验证的 `list_agents` 工具返回和会话事件。用户观察到的某瞬间 UI 不一致可能由事件到达/刷新延迟造成，不能据此断定后端状态竞争。
- 快照后仍在演进的 `gtest-trace`/`gtest-recovery` 最终完成情况、overlap 后果未在本报告截稿时验证；`gtest-trace` 报告可能尚未完整。
- 本报告只读；唯一写入是 `docs/operations/subagent-delivery-report.md`，`/tmp` 仅存本次分析脚本和会话解压副本（分析结束清理）。
