# 03 工具验证策略与最终 R4 结果（草案）

| 项目 | 内容 |
|---|---|
| 文档类型 | 工具验证计划摘要 + 最终 R4 结果报告（Verification Strategy & Results） |
| 工具工作名 | SSY TraceWeave（溯织）— TraceWeave Engine 0.1.0，`traceweave/v1` |
| 文档状态 | **DRAFT 0.1；版本 0.1 DRAFT；最终 R4 回填；不得作符合性声明；不是正式资格报告或通过证书** |
| 日期 | 2026-12-17（Asia/Shanghai）；最终冻结 `2026-12-17T04:53:24Z`（UTC） |
| 项目 / 批准人 | TBD；正式验证规程 / 预期结果、TQP、TAS 未批准；独立红队报告与本包起草者非正式签批关系 |
| 效力声明 | 不得作符合性声明。最终 R4 红队对冻结快照核心验收范围结论“通过”属于限定范围的开发候选 / 独立红队验证证据，不等同正式工具资格、TQL、适航批准、需求正确或安全认证。 |

## 1. 证据体系与最终结论（先读到范围）

**最终事实**（依据 [R4 最终报告](../../docs/verification/evidence-redteam-report.md)，SHA-256 `30c5fb12c580cf90e9b471e181d1a98393fa00c4f2882e47bbae9a586d9f634d`；原件归档 `verification/redteam/**`）：

- **最终冻结**：`2026-12-17T04:53:24Z`，`04:54:38Z` 只读复制到 `verification/redteam/retest-r4/engine`；59 文件清单 SHA-256 `500bcbf7c8b7a4fda36ba637e3f1d1049b23f3ba8ce7b2bdcee9214bbddd85d6`。本包回填只读核对当前 `engine/` 与副本 59 文件一致。
- **最终独立探针**：`final_checks.json`（SHA `f51712e6370e44eb86f1f72766cb8ee82ca4907d3213b7f6a31aeca69e530362`）**57/57 = 52 OK + 5 RESOLVED（0 FINDING / 0 MISMATCH / 0 ERROR）**；原 R3 探针脚本对 R4 完整重跑，其中 FIFO 由 FINDING 转 RESOLVED（不超时 rc0 0.07s），4 CSV 防护保持 RESOLVED。R4 新建强化探针 `r4-extra-checks.json`（SHA `a3dde340d63ccb0fb0bc4d4ce3272df0a04d8388d831ab1595c8c4b1d100b403`）**3/3 OK**：同工作区正常 `real.c` + 无写端 FIFO + 已绑定 AF_UNIX socket 0.073s rc0，仅正常源码进入模型，FIFO/socket 被记 2 条 error `FILE_READ_ERROR`。最终报告结论 **核心验收通过，RT-01..08 全部 Closed，无开放 Blocker/High/Medium/Low FINDING**；覆盖 / 残余见 §4 / §6。
- **最终自带测试**：`retest-r4/logs/01-unittest.txt`（SHA `2ed35500eb78806a11c8ee86fdde5e6ecccc4a26881ddfe5d28474c82da3cb33`）**`Ran 299 tests in 0.722s / OK (skipped=1)`**：原基础 117 + 红队回归 23 + GTest 159；唯一 skip 为复制目录中外部 catalog parity 的环境跳过，不是失败。
- **三层证据不可混同**：
  1. 开发自测 / 设计断言：原 117、新增回归、GTest 159、演示对照等为开发证据；不足以自证。
  2. 独立红队最终 R4：对核心追溯 / 校验 / 导出的定向对抗关闭原 HIGH/MEDIUM/LOW，提供更强的**开发候选证据**；仍非正式 TQP 下全目标资格独立验证，不作认证声明。
  3. 正式资格：无批准 TQP / TOR、无正式独立验证报告、无资格数据签批、无 TQL。全部仍 DRAFT / Not Verified 的剩余项与生产目标继续保持；`DEV_VERIFIED_REDTEAM_CLOSED ≠ 资格批准`。
- **历史保留**：R1 原 117 tests OK 同一基线有 HIGH 误锚等10 FINDING，不通过；R2 仅 RT-01 关闭；R3 原 RT-01..07 关闭但新 LOW RT-08 FIFO 开放，仅条件通过；R4 定向修 RT-08 后全部关闭。详细时间线 / 每缺陷最小复现 / 证据 SHA 见 [10-r4-final-verification-closure.md](10-r4-final-verification-closure.md)。

> **R4 后新增范围注记（2026-12-17）**：本报告与 [08 矩阵](08-tool-requirements-verification-matrix.csv) 的验证结论、59 文件 TCI 和 44 条状态只对应 R4 原冻结基线，**不覆盖 R4 之后新增的开发原型**：`project_import`（CMake 导入，开发测试通告 26）、`onboarding`（接入引导，29）、`hierarchy`（三层追溯，78）、`doors_sync`（DOORS 同步原型，48）、`rc1` 旗舰更新 / `rc2` 开发中（新旗舰 UX，`rc1` 旗舰开发测试通告 247，`rc2` 未提供 / 未验证）。这些计数是研发工作台账，不是本包独立验证证据；不改变旧 44 条计数 / 验收事实。若拟用于所需适航活动，须另行重新做工具角色 / 需求 / 验证 / 变更影响评估与必要的独立复测、审查方确认；评估前不得作为信用输出。详见 [README 边界说明](README.md) 与 [06 §0.1](06-user-operational-guide-and-restrictions.md)。

## 2. 验证目标、原则与层次

验证回答：在批准的预期用途 / TOR 范围内工具需求是否满足、错误输出风险能否充分检出与控制。**测试通过只说明已定义断言 / 探针在指定环境与快照满足，不证明需求语义正确或覆盖穷尽。**

**原则**：① 计划 / 预期先于执行且独立于实现；② 正常良品 + 边界 + 负向对抗，防止只测快乐路径或修复过度误杀合法声明；③ 不以测试总数 / 行覆盖替代需求覆盖；④ 失败如实记，不用改 README 掩盖实际错误；⑤ 修复后原攻击 + 邻近变体 + 合法正例 + 全量回归独立复测，保留早期失败历史；⑥ 哈希 / 日志固定证据，不证明充分性；⑦ 证据只对冻结字节 / 环境有效。

**历史与最终证据位置**：R1 `verification/redteam/logs/01-baseline.txt`、`logs/03-adversarial-run.txt`、`baseline-results/adversarial-results.json`（保留，不作最终状态）；中间 `verification/redteam/retest-p0/**`、`retest-final/**`；权威最终 `retest-r4/logs/01-unittest.txt`、`05-final-checks.txt`、`02-r4-extra-checks.txt`、`retest-r4/results/final-checks.json`、`r4-extra-checks.json` 与 `docs/verification/evidence-redteam-report.md`。

| 层次 | 验证什么 | 方法 / 技术 | 最终可用证据 | 仍缺 / 边界 |
|---|---|---|---|---|
| VR-1 需求 / 预期评审 | `TW-*` 完整、正确、可验证；预期独立 | Review、追溯检查 | 02 / 08 开发者起草 + 红队探针预期 | 未经正式独立需求评审、无批准 TOR / 验证规程；不因 R4 自动完成 |
| VR-2 单元 / 组件正确性 | 解析、词法、锚定、统计、catalog、verify、export | 白盒 + 黑盒、等价类、边界、错误推断 | 原 117 + 新增 23 回归候选；最终 299 dev tests | 自动化测试不能代替需求覆盖 / 独立资格；GTest 159 领域正确性未红队级审查 |
| VR-3 集成 / 端到端 | CSV / MD / 源码 → model → verify → CSV / HTML / catalog（可选 GTest） | 合成 ADM / GTest demo、golden、端到端、字段 / 行号 / 哈希 | 最终 demo 四产物重建与交付逐字节一致；HTML / CSV 防护；原 ADM 12/10/2/14/1/83.3 语义不变；新增 GTest demo 开发测试 | 合成 / 研究夹具；真实项目、上游 Doxygen XML 与 Engine 未组同一条真实流水线；真实 DOORS 未接；GTest 域仅辅助回归 |
| VR-4 边界 / 畸形 / 对抗 | 异常输入不静默错 / 不崩 / 不阻塞、不误读越界 | 定向对抗语料、独立探针、回归、部分大字段 | R4 final 57 + extra 3；RT-01..08 关闭；正常正例防误伤 | 非穷尽 fuzz / 形式化；复杂 C++ 仍可能误锚漏锚；极端性能 / 深层 / 长时间未测 |
| VR-5 确定性 / 原子性 | 同输入 / 固定时间字节一致；失败不破坏旧输出 | 重复构建、字节比较、哨兵旧输出、错误路径、catalog parity | R4 独立确认确定性 / 原子写 / catalog E32 等；最终 demo 重建逐字节一致 | 未模拟电源故障 / 内核崩溃 / 并发写；复制目录唯一 skip 环境因素；其他平台未验 |
| VR-6 性能 / 资源 | 目标规模时延 / 内存 / 超时 / 上限 | 基准 / 压力 / 阈值分析 | 仅局部 10M 字符字段、1MiB catalog、FIFO/socket 即时返回观察 | **TW-PERF-001/002 Not Verified；无大仓库 / 长稳 / 一般资源阈值** |
| VR-7 安全 / 隐私 / 离线 | CSV / HTML 注入、数值绕过、NUL / symlink / 特殊文件、数据最小化 | 对抗输入、独立探针、代码审阅 | R4 关闭 RT-02..07；HTML 独立 hostile payload 未发现可利用 XSS / 外链；基础包纯 stdlib 无网络观察 | 未真实 Excel/LibreOffice、非 ASCII / 零宽特例；无 CSP 属纵深建议；**codeContents 默认全量源码仍无最小化开关**；无独立渗透 / 网络抓包认证 |
| VR-8 安装 / 运行确认 / 现场 | 真实环境正确安装、全流程 TOR 可用、限制有效 | 安装确认、现场 Pilot、受训人员人工对照、回退演练 | 无正式资格现场验收；仅开发 macOS 26.3 arm64 Python 3.14.6 本地红队探针 | **全部 Not Verified**：真实 DOORS、目标 Windows/Linux / Python、真实 Doxygen、真实项目规模、现场 / 训练 / 回退 |

**结构与覆盖策略（正式资格待执行）**：每条 `TW-*` 定义正 / 边 / 负或异常用例；安全相关至少 Test + Review / Analysis；批准工具量测语句 / 分支或项目要求覆盖并分析未覆盖。**仍无正式结构覆盖率或需求覆盖百分比可报；299/299 或红队探针通过不是覆盖 100%。**

## 3. 最终需求—证据映射与状态（与 02 / 08 同源）

最终 R4 回填共 **44 条**工具需求（新增 `TW-SAF-011` 对应 RT-08、`TW-FUN-018` 记录最终产品可选 GTest 域及未验证边界）：

| CurrentStatus | 条数 | 含义 / 最终处理 |
|---|---:|---|
| `DEV_CANDIDATE_PASS` | 21 | 开发自测 / 独立红队边界或探针支持有限候选；无正式资格通过含义（含原 HTML / Markdown 边界经 R4 确认候选）。 |
| `DEV_VERIFIED_REDTEAM_CLOSED` | 7 | `TW-FUN-002/003/005`、`TW-SAF-004/006/007/011`：**原开放缺陷有直接独立 R4 关闭证据**；R4 报告 RT-01/03/04/05/06/07/08 对应。仅开发候选证据经独立红队关闭，非正式资格批准。 |
| `PARTIAL_DEV_ONLY` | 5 | `TW-FUN-016`、`TW-SAF-005/009/010`、`TW-ENV-005`：部分能力 / 已知缺陷关闭，但总体需求仍有只读边界、资源下限 / 错误策略、披露或离线证明限制；不称整体通过。 |
| `NOT_VERIFIED` | 7 | 无直接充分验证证据：`TW-PERF-001/002`、`TW-ENV-003/004/006`、`TW-SEC-002`、`TW-FUN-018`（GTest 域）。 |
| `NOT_IMPLEMENTED` | 4 | 生产目标未实现：`TW-SAF-001` fail-closed（R4 认定现行 fail-open + issues 是设计，不是开放漏洞但更严目标未实现）、`TW-SAF-002` build 重复 ID 阻断、`TW-ENV-002` 完整配置指纹、`TW-SEC-001` 数据最小化。 |
| `FAIL_OPEN` | **0** | 最终 R4 无开放必然失败项；保留为未来回归异常状态，不表示资格全部满足。 |

> 具体逐条 `ActualResultSummary`、真实测试名 `EvidenceNames`、`EvidencePaths`、独立性、开放问题、备注见 [08 CSV](08-tool-requirements-verification-matrix.csv)。状态计数是工作台账不是通过率。

**测试名不能瞎映射的示例（最终更新）**：

- `test_scanner.py::DirectDeclarationTests::test_functions` 等原正例只证有限声明；R1 红队证实原 117 未覆盖语句前误锚（TW-FUN-003 曾 FAIL_OPEN）。最终 R2 修后 R4 独立复测关闭，新增 `test_redteam_regressions.py` 23 回归及独立扩展 51/51、7 歧义指针拒绝、9/9 合法声明 / 4 显式局域指针正例，因此改为 `DEV_VERIFIED_REDTEAM_CLOSED`；不因原正例改绿，也不把 23 开发回归当红队独立证据。
- CSV 映射 `test_rfc4180...` 只证合法引号 / 换行；公式防护另由 R4 独立探针确认可逆保护、1501 字符串往返、`--include-tests` 20 列安全，因此 `TW-SAF-007` 由 FAIL_OPEN → `DEV_VERIFIED_REDTEAM_CLOSED`；原 `TW-IO-001/010` 候选仍通过。
- `test_verify.py` 普通有限值单测不证 NaN / 巨整数；最终 R4 严格 JSON 8 类 ×3 CLI rc2 + 内存 nan/inf 拒绝，`TW-SAF-004` → `DEV_VERIFIED_REDTEAM_CLOSED`。`TW-SAF-005/009` 仅降到 `PARTIAL_DEV_ONLY`：已知 RT-04 关闭，但一般资源预算 / 部分输入仍 fail-open rc0 另在 TW-SAF-001 NOT_IMPLEMENTED，不整体宣称通过。
- catalog `test_catalog...` fail-closed 只证生成器；不外推 build CSV / 重复 ID。最终 R4 报告仍将 build 畸形需求导入描述为已披露 fail-open + upstream issues 设计；本包更严 `TW-SAF-001` 保持 `NOT_IMPLEMENTED`，重复 build 阻断 `TW-SAF-002` 保持 `NOT_IMPLEMENTED`；`TW-ENV-002` / `TW-SEC-001` 同样。
- GTest 的 159 个开发测试与最终 299 OK 是事实；R4 仅辅助运行和 `--include-tests` 回归，未做该域红队级独立正确性审查，故 `TW-FUN-018` **NOT_VERIFIED**，不借核心通过升格。

## 4. 原红队缺陷最终处置摘要（证据详见 10 与原件）

| 缺陷 / 历史发现 | R1–R3 轨迹 | **R4 最终验证结果（直接证据）** | 关联需求最终状态 |
|---|---|---|---|
| RT-01 HIGH 非声明语句前误锚成 symbol / linked，缺口静默变 covered | R1 六形态复现；R2 关闭；R3 保持 | 六 exploit 均仅 `UNATTACHED_ANNOTATION` warning、无位置、covered 0；扩展 51/51 语句 no loc、9/9 合法 linked；7 歧义指针拒绝；显式局部 4 linked；无绕过 | TW-FUN-003 / 005 / 002 相关 `DEV_VERIFIED_REDTEAM_CLOSED` |
| RT-02 MEDIUM CSV 公式注入 | R1/R2 复现；R3 关闭 | 展示层可逆 guard 覆盖所有文本 / evidence / `--include-tests` 列；1501 对抗串 protect→restore 全等、输出风险 0；JSON 原值不变 | TW-SAF-007 `DEV_VERIFIED_REDTEAM_CLOSED` |
| RT-03 MEDIUM verify 接受 NaN / Infinity；RT-04 LOW 巨整数 traceback | R1/R2 复现；R3 关闭 | 严格 JSON / 有限数；8 类坏 token × verify/export-csv/export-html rc2 无 Traceback / OK/Wrote，旧输出哨兵不变；4301/5000 位整数干净拒绝；合法有限数字不误拒 | TW-SAF-004 `DEV_VERIFIED_REDTEAM_CLOSED`；SAF-005/009 PARTIAL；SAF-001 NI |
| RT-05 LOW 后段 NUL / 控制比例只查 8192；RT-07 LOW CSV NUL | R1 观察；R3 关闭 | 全文件检测；晚 NUL / 高控制比例 / NUL CSV / MD 整文件跳过不导入；正常长 padding 仍 linked | TW-SAF-006 `DEV_VERIFIED_REDTEAM_CLOSED` |
| RT-06 LOW 文件 symlink 越界读 / 泄漏 | R1 观察；R3 关闭 | 文件 / 目录 / broken / 内外目标 symlink 全跳过；唯一正常 `real.c` 进入，模型无外部秘密 | TW-SAF-006 同上 |
| RT-08 LOW 无写端 FIFO 阻塞（R3 新） | R3 发现，当时唯一开放，仅条件通过；R4 定向热修 | final_checks FIFO RESOLVED（rc0 0.07s）；extra 3/3 OK：real.c + FIFO + socket 同场 0.073s rc0，仅 real.c 模型，2 条 FILE_READ_ERROR，stats.issues=2 | 新增 TW-SAF-011 `DEV_VERIFIED_REDTEAM_CLOSED` |
| 旧「其它边界」：char/nested、HTML、Markdown | R1 旧 harness 为旧契约写的观察，部分为期望差异或修复后契约变化 | R4 报告 §4：char 转义 / raw / 相邻真实块注释等 A43 全 OK；嵌套注释按最近 `*/` 不崩；HTML hostile 注入仅合法静态标签、无脚本事件外链、未发现可利用 XSS；Markdown 围栏 / 子标题 / 装饰行为符合最终文档且无 HTML 注入；无 CSP 为纵深建议非缺陷 | TW-FUN-002 关闭；FUN-011 / SAF-008 / IO-002 候选通过；FUN-002 原 MISMATCH 不抹历史 |

> 未解决 / 残余不是靠文档消除：R4 报告 §6 明列未做穷尽 fuzz、复杂 C++ 语法边界、性能压力、真实 DOORS/Doxygen/Excel/目标平台；GTest 159 只辅助回归未独立审查；数据最小化未实现。已在本报告 §6 与 08 保持相关 Not Verified / Not Implemented / Partial。

## 5. 最终真实证据清单（不填假通过数字）

| 证据 | 最终实际结果 / 哈希 | 支持 | 限制 |
|---|---|---|---|
| 最终 Engine 自带测试 | `Ran 299 tests in 0.722s / OK (skipped=1)`；日志 SHA `2ed35500…cb33`；模块 117+23+159 | 开发 / 回归候选，覆盖原断言 + 新回归 + GTest 自带 | 非正式独立资格全部目标；skip 1 环境；GTest 领域未红队审查 |
| 最终独立探针 | 57=52 OK+5 RESOLVED；extra 3/3 OK；报告原件 SHA `30c5fb12…f634d` | 原关键缺陷独立关闭的直接证据（定向范围） | 不等于正式独立资格验证或穷尽正确性 |
| 最终合成 ADM demo | `trace-model.json` SHA `524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39`；generatedAt `2026-12-17T04:53:14Z`；CSV `a57a408b…e668`；dox `24d237e7…073f`；HTML `fc014a5e…069c`；**demo:true**，12 LLR / covered 10 / gaps 2（008/009）/ valid 14 / orphan 1（099 @ adm_fault_count_clear）/ issues 1 / 83.3% | 合成演示 / 可重建字节级一致，修复未改变追溯统计语义 | 合成演示，不是项目结果、验证覆盖率或资格通过数；模型 codeContents 含完整源码，受控 |
| Doxygen 原生 lab | `doxygen/README.md` / `doxygen/lab-require/`：macOS 26.3 arm64 官方 1.18.0 独立合成 5 LLR；1.9.8 不等价 | 外部版本行为可行性；最终 demo dox 哈希不变且 catalog parity | 非最终资格独立复跑的真实 Doxygen/DOORS；目标 OS 未验；若入信用链另行评估 |
| 配套测试 | R1 报告核对：doxygen/tools 12 OK、doors 25 OK、research/gtest 28 OK；最终 299 中 GTest 域 159 dev tests | 候选 / 开发事实 | 不计入 299 的重复加总；研究 28 ≠ 产品 159；不是核心红队独立验证 |
| 真实 DOORS/DXL、真实项目 / OS 矩阵、性能 / 长稳 | **无直接最终证据** | — | TW-ENV-003/004/006、TW-PERF-001/002 等保持 Not Verified；DOORS 模板真实客户端未运行 |

**确定性 / 原子性候选**：R4 独立确认固定时间 / 不同创建顺序字节一致、默认仅 generatedAt 变、无效模型导出失败保留旧哨兵、无临时残留；成功原子替换未能模拟断电 / 内核崩溃，仅实现 / 失败路径观察，不形式化保证；TW-SAF-003 仍开发候选。

## 6. 残余未覆盖与后续正式资格验证建议

1. **先做用途 / TQP / TOR 批准**：R4 不改变“无正式资格、无 TQL”。如走正式路径，填 01 TQP；如只作 S1 无信用辅助，应保留独立人工复核、书面评估与配置控制；不要因核心通过宣称可作验证信用。
2. **项目独立验证复核（非自动继承）**：对最终 TCI 的冻结副本、报告、探针 / tests 可复用性、独立性与预期做评审；若项目要求正式资格，仍须按 TQP 由项目独立验证人执行规定活动 / 确认红队证据是否满足，并留存独立性 / 批准记录。本材料不构成资格数据批准。
3. **补正式需求覆盖 / 结构覆盖 / 独立预期**：建议每 `TW-*` 建立受控 TC 正反 / 边界、批准覆盖工具量测、解释未覆盖；现在无正式覆盖百分比，不把探针数量当全覆盖。
4. **补残余风险验证**：更丰富 C/C++ 声明差分 / 随机 fuzz / 属性；CSV 真实 Excel/LibreOffice 与编码特例；目标 Windows/Linux / Python patch 重跑；性能 / 内存 / 长稳基准；完整二进制 / 发行物哈希与目标安装确认；真实 DOORS DXL 8.3/9.2 现场使用受控代表性数据验收；真实 Doxygen 原生闭环 / 旧版降级不等价训练；GTest 域如需信用另做独立正确性验证。
5. **数据保护**：最终 R4 仍显示模型含全源码 `codeContents`、无最小化开关；按受控信息 / 权限 / 脱敏，生产目标 `TW-SEC-001` 另实现与验证；不公开上传。
6. **回归 / 变更**：R4 只对最终冻结字节有效；任何修复 / 配置 / 依赖 / 环境变更按 07 CIA、重新冻结 TCI、重跑独立回归；发现新反例重新打开问题，不删历史。

**最终结论**：**核心验收范围在最终 R4 冻结快照通过，原 RT-01..08 全部关闭；开发候选证据显著增强。但正式资格活动仍未完成，TAS 结论保持“未完成 / 未通过正式资格总结”，仍无任何 TQL / 资格信用。** 不得把本最终回填写成资格合格证；残余边界、未验证和生产目标按 00 / 02 / 04 / 06 / 08 / 10 保留。
