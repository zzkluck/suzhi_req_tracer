# 10 独立红队 R1→R4：缺陷发现、修复与关闭史（最终 R4 回填依据）

| 项目 | 内容 |
|---|---|
| 文档类型 | 独立红队验证关闭史摘要（R4 Final Closure History） |
| 工具工作名 | SSY TraceWeave（溯织）— TraceWeave Engine 0.1.0，`traceweave/v1` |
| 文档状态 | **DRAFT 0.1；版本 0.1 DRAFT — 事实回填摘要；不得作符合性声明；不是正式资格批准、不是适航结论** |
| 日期 | 2026-12-17（Asia/Shanghai）；报告时间为 UTC，见各阶段 |
| 项目 / 批准人 | TBD；本史由资格材料起草人整理，原报告由独立 evidence-redteam 出具，非双方签批记录 |
| 依据 | `docs/verification/evidence-redteam-report.md`（232 行，SHA-256 `30c5fb12c580cf90e9b471e181d1a98393fa00c4f2882e47bbae9a586d9f634d`）及 `verification/redteam/**` 归档 |
| 效力声明 | 不得作符合性声明。R4 结论仅限最终冻结快照核心验收范围；不授予 TQL、不代表正式资格活动完成、需求正确或适航认证。 |

## 1. 最终结论与三层含义

- **独立红队最终 R4 结论**：在 `2026-12-17T04:53:24Z` 冻结副本上，核心追溯 / 校验 / 导出验收**通过**；原基线 RT-01..07 与 R3 新增 LOW RT-08 全部 **Closed**；最终快照无开放 Blocker / High / Medium / Low FINDING。最终独立 `final_checks`：**57/57 = 52 OK + 5 RESOLVED + 0 FINDING / 0 MISMATCH / 0 ERROR**；R4 新建强化探针 `r4_extra_checks`：**3/3 OK**。最终自带测试：**299 tests OK，0.722s，skipped=1**（原基础 117 + 红队回归 23 + GTest 159；唯一 skip 是环境造成的 catalog 外部 parity 跳过，不是失败）。
- **资格材料含义**：这只把原先有直接反例的开发候选需求从 `FAIL_OPEN` 更新为 `DEV_VERIFIED_REDTEAM_CLOSED`（或对未形成正式 RT 的边界确认后适当归类）；证明开发缺陷已按独立复测关闭，**不表示工具正式通过 DO-330 资格、不表示已获 TQL、不表示全部 44 条需求通过**。当前无资格信用，全部文档仍 DRAFT / TEMPLATE。
- **未覆盖仍保留**：不把 R4 结果外推到真实 DOORS 8.3 / 9.2、Doxygen 原生真实流水线、Windows / Linux / 其他 Python、真实 Excel、性能压力、长时间稳定性、Web / Studio / VS Code、GTest 域的独立正确性审查、形式化/穷尽 fuzz 或资格 / 认证。详见 §4 与 03 / 08。

## 2. 四阶段时间线（历史不抹除）

| 阶段 | 冻结 / 副本 | 独立观察与裁决 | 证据 |
|---|---|---|---|
| **R1 原基线** | 2026-12-17T03:10:44Z；原始 26 文件清单 `verification/redteam/snapshot/engine-sha256.txt` SHA-256 `b4c0b36cc4f2d06e77ad01f73cd24b96276a2edb21e233a88206b825cc20f2cc`；快照时间 `time.txt` SHA `21a31e8e416e44bf1afb30815f04d7a2a5f8a2091fc653b2f9e603368de1b399` | 原 117 tests OK 但独立对抗发现 **HIGH RT-01 误锚假覆盖；MEDIUM RT-02 CSV 注入、RT-03 NaN 通过 verify；LOW RT-04 巨整数 traceback、RT-05 尾部 NUL、RT-06 symlink 外读、RT-07 CSV NUL**；旧 redteam `SUMMARY {'OK': 134, 'FINDING': 10}`。**R1 不通过**。 | `verification/redteam/logs/01-baseline.txt`、`logs/03-adversarial-run.txt`、`baseline-results/adversarial-results.json`；旧 demo 模型 `2edd708a…c1db65` |
| **R2 P0 热修** | 2026-12-17T04:24:46Z 只读复制到 `verification/redteam/retest-p0/engine`（58 文件） | 仅 **RT-01 六形态关闭（RESOLVED）**；RT-02/03/04/05 仍 FINDING；整体 R2 不放行。R2 harness 144 = 134 OK + 6 RESOLVED + 4 FINDING。 | `verification/redteam/retest-p0/**`、报告 §3.1 |
| **R3 冻结** | 2026-12-17T04:38:12Z 冻结，04:39:36Z 复制 `verification/redteam/retest-final/engine`（59 文件） | RT-01..07 原缺陷均关闭（CSV 防护、严格 JSON、NUL、symlink 等修复落地）；但红队新发现 **LOW RT-08 无写端普通 FIFO 使 build 无限阻塞**（最终 57=52 OK+4 RESOLVED+1 FINDING）。**R3 当时仅有条件通过，RT-08 开放，不放行最终。** | `verification/redteam/retest-final/**`；报告 §3.2；该阶段结果仅作历史 |
| **R4 最终冻结** | **2026-12-17T04:53:24Z 冻结；04:54:38Z 复制 `verification/redteam/retest-r4/engine`**；59 文件清单 `retest-r4/engine-sha256.txt` SHA `500bcbf7c8b7a4fda36ba637e3f1d1049b23f3ba8ce7b2bdcee9214bbddd85d6` | 仅对 RT-08 定向热修（`builder.py`、回归测试、README、demo 时间戳重生成）；R4 完整重跑 57 项原探针全满足（5 RESOLVED），强化 FIFO/socket 3/3 OK，原六 exploit 与扩展正反例保持关闭；自带 299 tests OK；**RT-01..08 全部 Closed，无开放 FINDING；核心验收通过**。 | `verification/redteam/retest-r4/**`、报告 §3.3；本文件 §3 |

> **禁止倒推**：不能把 R4 结论说成 R1/R2/R3 当时已经通过；R1 是真实失败基线，R2 / R3 中间状态保留用于证明修复迭代与回归。资格证据只对最终 R4 冻结字节有效；之后工作树或文档变化需重新评估。本包回填时只读核对当前 `engine/` 与 `retest-r4/engine` 59 文件哈希全部一致。

## 3. RT-01..08 逐项处置与最终直接证据

| 缺陷（R1 严重度） | R1 发现 / 影响 | 修复 / 关闭阶段 | R4 最终独立证据（报告 §3.2–§3.3） | 关联需求最终状态 |
|---|---|---|---|---|
| **RT-01 HIGH** 非声明语句前 `@satisfies` 误锚 | 赋值 `x=1`、`x++`、成员 / 宏 / 独立调用、标签等被猜成 symbol `x` / `x++` / `reset` / `LOG` / `helper` 并 linked，缺口伪 covered、issues 0。核心正确性。 | 变量 / 函数声明保守判定修复；R2 首闭，R3/R4 保持。 | 原六 exploit 全部 `UNATTACHED_ANNOTATION` warning、无 codeLocation / orphan，covered=0；扩展 51/51 语句 no loc、9/9 合法声明 linked；7 条歧义指针语句（`a*b;` 等）拒绝 linked，显式局部 `int *p;` 等 4 条仍 linked；函数作用域歧义保守边界写入 README。 | TW-FUN-002 相关词法也确认；TW-FUN-003 => `DEV_VERIFIED_REDTEAM_CLOSED`；TW-FUN-005 => 同；`TW-FUN-004/007` 候选仍成立 |
| **RT-02 MEDIUM** CSV 公式注入 | 标题 / 字段以 `= + - @` 或 TAB 开头原样进 CSV，Excel 等可能执行公式；受影响所有文本单元格。 | CSV 展示层可逆防护；R1/R2 复现，R3 关闭，R4 保持。 | 1501 对抗随机串 `restore(protect(s))==s` 全过、保护后无公式风险；hostile trace 全部解析单元格风险 0；Title `=1+1` 保护为前导 `'` 并可还原；JSON 模型原值不变（保护只在 CSV 展示层）；`--include-tests` 追加 6 列共 20 列同样安全、前 14 列不变；demo CSV `a57a408b…e668`。 | TW-SAF-007 => `DEV_VERIFIED_REDTEAM_CLOSED`；TW-FUN-010 数据映射候选仍通过（红队确认） |
| **RT-03 MEDIUM** verify 接受 NaN / Infinity | `stats.coveragePct=NaN` 经 verify rc0 且 export HTML 输出 `nan%`；浮点比较恒 false 绕过自洽门禁。 | 严格 JSON / `math.isfinite`；R1/R2 复现，R3 关闭，R4 保持。 | NaN / Infinity / -Infinity / 1e999 / -1e999 / 1e309 / 4301 位正负整数等 8 类 × verify / export-csv / export-html 均 rc2、stderr 单行严格 JSON 错误、无 Traceback / OK: / Wrote、旧输出哨兵不变；直接 `verify_model` 对 nan/+inf/-inf 返回 error；合法有限数字与字符串不误拒。 | TW-SAF-004 => `DEV_VERIFIED_REDTEAM_CLOSED` |
| **RT-04 LOW** 超长整数 traceback | 4301+ 位整数在 json 解析抛未捕获 `ValueError`，rc1 + traceback，非干净单行错误。 | 同严格 JSON 修复；R3 关闭，R4 保持。 | 4301 / 5000 位正整数与负整数经模型和 config 均 rc2 干净无 traceback；输出 / 旧文件不破坏。 | TW-SAF-004 包含；TW-SAF-005 从 FAIL_OPEN 降为 `PARTIAL_DEV_ONLY`（极端输入已修，一般资源预算仍未验证）；TW-SAF-009 同降 PARTIAL（traceback 已闭，fail-open 错误策略仍为设计边界） |
| **RT-05 LOW** 后段 NUL / 控制比例仅查前 8192 | 9000 字节后出现 NUL / 高控制字节的源码仍进入 codeFiles / codeContents 并可 linked。 | 全文件 NUL / 控制比例检测；R3 关闭，R4 保持。 | 尾部 NUL / 9000 字节后 >30% 控制字节的 code / md / CSV 均整文件跳过、不进 sources / codeContents / locations；合法 20KB padding 仍 linked；NUL CSV / Markdown 不导入。 | TW-SAF-006 => `DEV_VERIFIED_REDTEAM_CLOSED` |
| **RT-06 LOW** 文件 symlink 越界 | 显式 `.c` symlink 被跟随、工作区外 full text 进 codeContents 并 linked；目录 symlink 本来阻止。 | 所有 symlink 不跟随，`O_NOFOLLOW` + `fstat`；R3 关闭，R4 保持。 | 外部目录 symlink、指向内外普通文件的文件 symlink、broken symlink 全跳过；唯一进 codeContents 是真实普通 `src/real.c`；模型无外部秘密 / 外部 ID；无目录泄漏。 | TW-SAF-006 同上 |
| **RT-07 LOW** CSV NUL 进入 ID / 标题 | 带 NUL CSV ID / Title 被接受（NUL 嵌模型 / 问题 / 导出），仅不规则 ID warning，Title 无 warning。 | 全文件二进制规则覆盖需求快照 / Markdown；R3 关闭，R4 保持。 | NUL 注入 `.doors.csv` / Markdown 整文件跳过、不进 sources / 模型、不导入含 NUL ID / 标题、不崩；合法 good.md 仍解析。 | TW-SAF-006 同上 |
| **RT-08 LOW** 无写端 FIFO 使 build 阻塞（R3 新发现） | 普通无写端 FIFO 候选源码使 `build` 阻塞 ≥2.5s 被外部杀；无 README 承诺的 `FILE_READ_ERROR` 跳过，属本机输入健壮性 / 文档声明不符。 | R4 仅 `builder.py` 使用 `O_NONBLOCK` 等 + `fstat S_ISREG` 立即拒绝非普通文件；新增 2 个 FIFO / socket 回归；R4 独立关闭。 | 原 FIFO 探针 RESOLVED `timed_out=False rc=0 0.07s`；新强化探针同 workspace `real.c` + FIFO `pipe.c` + 已绑定 Unix socket `sock.c`：0.073s rc0，codeFiles / codeContents 仅 `src/real.c`，唯一 `real_fn` linked、covered=1；`issues` 恰 2 条 error `FILE_READ_ERROR`（pipe.c / sock.c），`stats.issues=2`；无内容读取、无悬挂。 | **新增 TW-SAF-011 => `DEV_VERIFIED_REDTEAM_CLOSED`**；历史 entry 不抹掉 |

### 3.1 最终 R4 自带测试与独立验证计数

| 证据 | 最终观察 | 正确使用 |
|---|---|---|
| `verification/redteam/retest-r4/logs/01-unittest.txt` SHA `2ed35500eb78806a11c8ee86fdde5e6ecccc4a26881ddfe5d28474c82da3cb33` | `Ran 299 tests in 0.722s / OK (skipped=1)`；模块：原基础 117（scanner / requirements / build_model / catalog / verify / cli_exports 均通过）+ `test_redteam_regressions.py` 23（原 21 + R4 FIFO/socket 2）+ GTest 159（scan 44 + xml 63 + domain 32 + cli 20）。 | 开发 / 复测自带证据；不能把 299 全算核心 117，也不能用 299 OK 替代独立资格验证。 |
| `retest-r4/results/final-checks.json` SHA `f51712e6370e44eb86f1f72766cb8ee82ca4907d3213b7f6a31aeca69e530362`；日志 `retest-r4/logs/05-final-checks.txt` SHA `f325a4826667f350ebdbb7cdcc5851062d1666d0c75f453fabb3d08d806aa3eb` | `summary: {RESOLVED:5, OK:52}` = 57/57，无 FINDING / MISMATCH / ERROR；其中 5 RESOLVED 为 4 CSV 类 + 1 FIFO；R3 原探针同一脚本重跑。 | 独立红队最终核心验收权威结果之一；不是正式证书。 |
| `retest-r4/results/r4-extra-checks.json` SHA `a3dde340d63ccb0fb0bc4d4ce3272df0a04d8388d831ab1595c8c4b1d100b403`；日志 `retest-r4/logs/02-r4-extra-checks.txt` SHA `0c6adb9623003283f1738419fa51dc06f2e7414c2a9d938426e31277a887a354` | R4 强化探针 3/3 OK（正常源码仍工作 + FIFO/socket 拒绝 + 恰 2 条 FILE_READ_ERROR）。 | 不采信开发测试的自写独立探针；强化 RT-08 正向 / 负向。 |
| 最终报告 `docs/verification/evidence-redteam-report.md` | 232 行 SHA `30c5fb12c580cf90e9b471e181d1a98393fa00c4f2882e47bbae9a586d9f634d`；R4 最终裁决核心验收通过、无开放 Blocker/High/Medium/Low。 | 关键原文；本摘要若与报告或归档 JSON 冲突，以原件为准。 |

> 旧 R1 harness 在最终 R4 上的若干 ERROR/MISMATCH 是**旧 oracle 对已改安全契约过期**（严格 JSON 错误码从旧 rc1 改 rc2、symlink 从旧漏洞读改跳过、坏 CSV 从导入改跳过等），报告的权威 R4 判定由红队为最终行为另写并跑通的 `final_checks.py` + `r4_extra_checks.py` 给出，不能把旧 harness 原始日志误报为回归，也不隐去该历史。

## 4. R4 后残余边界（不因无开放缺陷而删除）

1. **不是资格 / 适航 / 需求正确性**：结论仅核心验收范围，不是认证、适航批准、需求正确或验证充分性。未执行正式 DO-330 活动、无 TQP/TOR 批准、无 TQL。
2. **未穷尽 fuzz / 形式化**：R1 144 项 + R4 编写探针是定向高价值语料；更复杂 C/C++（宏生成、条件编译、模板特化、lambda、运算符重载、命名空间别名、用户定义字面量、多声明符、位域、复杂属性等）可能仍误锚 / 漏锚；建议后续 statement-vs-declaration 差分、随机 fuzz、静态 / 内存分析。已验证具体攻击关闭，不等于所有输入正确。
3. **性能 / 资源**：只测个别 10,000,001 字符字段、catalog 1 MiB、FIFO/socket 本地探针，不代表大仓库、10^5 标注、深度嵌套、长时间稳定性；无通用超时 / 内存保证；PERF 两项仍 Not Verified。
4. **平台 / 真实环境**：仅在 macOS 26.3 arm64、Python 3.14.6 本地合成输入 / 红队探针；Windows/Linux、其他 Python patch、真实 DOORS 8.3/9.2 与 DXL、真实 Doxygen 原生流水线、真实 Excel/LibreOffice、真实目标仓库、Windows 特殊文件行为未实测。CSV 防公式按前缀语义与可逆规则，不保证所有表格软件非 ASCII 空白 / 零宽字符特例；Doxygen 1.18 仅 macOS 合成 lab，1.9.8 不等价。
5. **隐私 / 数据分类残余**：模型 `codeContents` 默认嵌入全部扫描源（含普通非 demo build 未标注源码），R4 将其视为已披露设计边界与生产数据最小化建议，不是要扩大到外界；基础引擎目前无关闭该内容的开关。仍须受控目录、低权限、脱敏 / 数据分类、不公开传模型 / HTML / CSV。
6. **GTest 域**：最终 R4 的 299 含 GTest 159 自带测试；红队只辅助运行并检查 `--include-tests` CSV / 模型不回归，未对 GTest XML / 注册表 / 参数化对账 / 状态映射做红队级独立审查，非核心原始验收范围、不给资格信用。`TW-FUN-018` Not Verified；旧 `research/gtest` 28 tests 是先前研究资产，不是 159 个产品证据。
7. **其它模块 / 未来声明**：Web / Studio / 扩展、发布 bundle / 流程审批 / 签名、凭据、权限、服务器 / 多用户威胁、长期维护、真实项目试点不在本次红队范围；`TW-SAF-001` 更严格 fail-closed 非零不发布、`TW-SAF-002` build 重复 ID 阻断、`TW-ENV-002` 完整配置指纹、`TW-SEC-001` 数据最小化仍是 `NOT_IMPLEMENTED` 生产目标，不因 R4 核心通过变为已实现。
8. **状态可变性**：红队结论仅对应最终冻结哈希。新代码 / 配置 / 环境变更或新反例须重新打开 PR、回归、独立复测；本包自检只维护结构，不重新执行红队或验证工具。
