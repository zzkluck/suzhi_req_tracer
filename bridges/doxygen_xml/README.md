# tw-doxygen-bridge — Doxygen 1.18 原生 requirements XML → TraceWeave 离线适配器

纯 Python 标准库（实测 Python 3.14.6）。本目录是 `bridges/doxygen_xml/**` 的完整交付：解析器/适配器、CLI、27 个 unittest、最小合成 fixtures、真实 Doxygen 1.18.0 重跑原始输出、模型/对账 JSON 与证据。**未修改** `engine/**`、`doxygen/**`、其他 docs 或前端。

> 一句话：`DOORS CSV（受控标题/正文/来源） + Doxygen 1.18 requirements XML（原生代码↔需求边） → traceweave/v1 形状 JSON`；与独立直接扫描模型的差异由 `compare` 输出可审计对账报告。

## 1. 角色与接入位置

```
DOORS CSV 快照 ──(现有 doors_csv_to_requirement_catalog.py)──► generated/requirements.dox
                                                                       │
业务 C 源码（@satisfies，一行一条）────────────────────────────────────┤
                                                                       ▼
                                             Doxygen 1.18.0 原生 requirements
                                             XML: requirements.xml（聚合业务 ID /
                                               satisfiedby）+ requirement__*.xml
                                               （派生内部 refid）+ 成员/compound XML
                                                                       │
                                        tw-doxygen-bridge parse + build ▼
                                               models/*.traceweave.json (profile traceweave/v1+doxygen-native-xml)
                                                                       │
                                           compare ◄── engine/build/demo/trace-model.json（直接扫描器，仅 demo）
```

- **受控原文只来自 DOORS CSV**：`requirements[].title/text/source` 为快照原值；Doxygen 规范化/截断的 title/正文仅放 `doxygen.requirementCatalog[]`，绝不覆盖。
- **实现关系只来自 Doxygen XML 的结构化边**，不读代码注释：聚合 `requirements.xml` 的 `<satisfiedby refid=member>` 与成员 `<satisfies><requirement refid=内部需求 refid>` 取并集，并按 `(requirementId, memberRefid)` 去重；两侧都有=正常，只有一侧=保留边并加 `DOXYGEN_EDGE_ASYMMETRY` warning。
- **业务 ID 映射**：成员 XML 中是派生内部 refid（如 `requirement__s_s_y-_l_l_r-003`）；单需求 compound 的 `<compoundname>SSY-LLR-003</compoundname>` 是业务 ID，`requirements.xml` 聚合列表项 `refid` 实测也是业务 ID。桥两者都建映射，输出 `requirementId` 永远是业务 ID，内部 refid 只存 `doxygen` 扩展字段/证据。**悬空引用**在 XML 中只剩派生 refid、无 compound 可映射，孤儿 `requirementId` 原样使用该 refid，**不猜测/不解码**成业务号；可选 `--warning-log` 从 Doxygen 告警捕获原号（如 `SSY-LLR-099`）存 `doxygen.unresolvedRequirementWarnings`。
- `verifies`/`verifiedby` 与 `satisfies` 分开：前者只进 `doxygen.verificationEdges`，**不计实现覆盖**；真实 Doxygen 1.18.0 小探针已确认 XML 标签确为成员 `<verifies>/<requirement>` + 聚合 `<verifiedby>`（探针未入库，合成单测覆盖解析）。`\verifies` 未纳入 ADM/lab 覆盖统计。
- `codeLocations` 是 `linked`（requirementId 在受控快照中）或 `orphan`（不在）。Doxygen 目录自报但快照没有的需求不加入 `requirements[]`；指向它的边是 orphan，并加 `DOXYGEN_CATALOG_REQUIREMENT_NOT_IN_SNAPSHOT` warning。快照有而 Doxygen 目录没有的需求保留为 gap，并加 `DOXYGEN_REQUIREMENT_NOT_IN_CATALOG` warning（不静默当正常缺口）。
- 确定性：requirements 按 `(ID.casefold(), ID)` 排序（`source.row` 仍记 CSV 物理行）；codeLocations 按 `(requirementId, file, anchorLine, symbol, memberRefid)` 排序后 `loc-0001…`；XML 文件列表按文件名字典序；`uid`、`ISSUE-NNNN` 顺序固定；`generatedAt` 默认 `1970-01-01T00:00:00Z`（或 `SOURCE_DATE_EPOCH`/`--generated-at`），保证同输入字节级可复现。它是生成策略标记，不是实际构建时刻，已在 `doxygen.modelGeneration` 声明。

## 2. 文件地图

| 路径 | 内容 |
|---|---|
| [tw_doxygen_bridge/__init__.py](tw_doxygen_bridge/__init__.py) | 全部实现：快照读取、DTD/大小/symlink 防护 XML 解析、模型构建、`verify_model`、对账 `compare_models`、CLI |
| [traceweave_doxygen_bridge.py](traceweave_doxygen_bridge.py) / `tw_doxygen_bridge/__main__.py` | 免安装 CLI 入口 |
| [tests/test_bridge.py](tests/test_bridge.py) | 27 个 stdlib unittest（详见 §6） |
| [models/](models/) | 已生成模型与 ADM 对账报告（§4 哈希） |
| [lab/fuel_monitor/](lab/fuel_monitor/) | 用官方 Doxygen 1.18.0 **真实重跑** 5 条燃料 lab 的 Doxyfile、XML、rc、空 warnings.log |
| [lab/adm/](lab/adm/) | 用官方 Doxygen 1.18.0 真实重跑 ADM 12 条快照：生成 requirements.dox、Doxyfile、XML、rc、warnings.log |
| [lab/engine-verify/](lab/engine-verify/) | `traceweave_engine verify` 真实输出与 rc（见 §5，两个 rc=1） |
| [lab/REAL_RUN_ENV.txt](lab/REAL_RUN_ENV.txt) | 二进制版本/哈希、命令、rc、警告计数、环境 |
| [tools/run_real_doxygen_lab.sh](tools/run_real_doxygen_lab.sh) | 给定 `DOXYGEN_BIN` 复跑上述两个真实 lab 并重建模型/对账；不下载二进制 |

上游归档 `doxygen/lab-require/out/xml` 保持只读未改；另用其生成 `models/lab-require.traceweave.json` 作为“仅归档 XML”对照。`doxygen/lab/adm` 真实输出写入本目录。Doxygen 官方二进制只在 `/tmp/tw-doxygen-1.18.0`，**未入库**。

## 3. 真实命令

在仓库根执行（`BR=bridges/doxygen_xml`）：

```sh
# (a) 归档 XML + 受控快照：不依赖 Doxygen 二进制
python3 bridges/doxygen_xml/traceweave_doxygen_bridge.py build \
  --snapshot doxygen/lab-require/doors_snapshot.doors.csv \
  --doxygen-xml doxygen/lab-require/out/xml \
  --code-root doxygen/lab-require --snapshot-label doors_snapshot.doors.csv \
  --generated-at 2026-12-17T04:00:00Z \
  --out bridges/doxygen_xml/models/lab-require.traceweave.json
python3 bridges/doxygen_xml/traceweave_doxygen_bridge.py verify \
  --model bridges/doxygen_xml/models/lab-require.traceweave.json

# (b) 官方 Doxygen 1.18.0 真实重跑（本次实测二进制）
DOXYGEN_BIN=/tmp/tw-doxygen-1.18.0/extracted/doxygen-1.18.0/doxygen \
  bash bridges/doxygen_xml/tools/run_real_doxygen_lab.sh

# (c) 或不跑脚本，真实重跑后手工建模
python3 bridges/doxygen_xml/traceweave_doxygen_bridge.py build \
  --snapshot examples/air-data-monitor/requirements/LLR_Snapshot.doors.csv \
  --doxygen-xml bridges/doxygen_xml/lab/adm/out/xml \
  --code-root examples/air-data-monitor \
  --project-json engine/demo/adm.traceweave.json \
  --snapshot-label requirements/LLR_Snapshot.doors.csv \
  --warning-log bridges/doxygen_xml/lab/adm/warnings.log \
  --generated-at 2026-12-17T04:00:00Z \
  --out bridges/doxygen_xml/models/adm-native.traceweave.json

# (d) 与直接扫描 canonical 模型对账（默认恒 rc0，报告为信息性；加 --strict 有差异则 rc1 适合 CI）
python3 bridges/doxygen_xml/traceweave_doxygen_bridge.py compare \
  --native bridges/doxygen_xml/models/adm-native.traceweave.json \
  --direct engine/build/demo/trace-model.json \
  --out bridges/doxygen_xml/models/adm-native-vs-direct.reconciliation.json

# (e) 测试
python3 -m unittest discover -s bridges/doxygen_xml/tests -v
```

真实下载记录（2026-12-17）：官方 GitHub release `Release_1_18_0` 资产 / `https://www.doxygen.nl/files/doxygen-1.18.0-mac-arm.zip`，zip SHA-256 `31d1c74467a9f6f456b4e6a4eff0c03e93d1ffa92da5fdf2d53a2f14ebaabbd7`（46,879,516 bytes），解压 `doxygen --version` → `1.18.0 (8e760943e5d9581a444cf327f43a0b4d20d29482)`。二进制 sha256 `e3ac617dbecfe770492cd5d55d0334560bde39de9895f8c7713b88f037a23692`。Doxygen 1.18.0 实际运行 **rc=0**：fuel_monitor `out/xml` rc0、warnings 0 字节；ADM `out/xml` rc0、warnings 1106 bytes / 6 行（1 条 `Reference to unknown requirement 'SSY-LLR-099' found` + 5 条既有源码 “documented return type … does not return anything”）。**ADM 运行特意 `WARN_AS_ERROR=NO`** 才能保留悬空边并产出 XML；生产应 `WARN_AS_ERROR=YES` 并在源码/目录端清零。fuel_monitor 用 `WARN_AS_ERROR=YES` 仍 rc0。原归档 lab XML 未被覆盖；重跑写本目录 `lab/*/out`。

## 4. 已实测结果与哈希

模型哈希（`shasum -a 256`）：

| 模型 | SHA-256 | 结果 |
|---|---|---|
| `models/lab-require.traceweave.json`（归档真实 XML） | `b7380e75d0b62359a83d804b58b9976fd66fb27c8af23d9983cc6dcd5f18b13a` | 5 req / covered 1 / gaps 4 / 20.0% / valid 1 / orphan 0 / totalAnnotations 1 / issues 0 |
| `models/lab-require.rerun.traceweave.json`（真实重跑 XML） | `1c0c71505838520609f2a0f0a18c3f4fe3b2df16c3b5665a42490cf0cf20afe4` | 同上：5/1/4/20.0%，唯一 linked `SSY-LLR-003 ← fuel_monitor_update`，anchorLine 5、endLine 10；gaps `SSY-LLR-001/002/004/005` |
| `models/adm-native.traceweave.json`（真实重跑 XML） | `6ba8793402a92bcc889506fbb818ea37466f97724b4258bf44713a51e618ccc5` | 12 req / covered 10 / gaps 2（008,009）/ 83.3% / valid 13 / orphan 1 / totalAnnotations 14 / issues 1 |
| `models/adm-native-vs-direct.reconciliation.json` | `19ce713656a89ac754d69c4372873fcf873292c37e802508ce0504503d877521` | 12 比 12，11 match / 1 mismatch（SSY-LLR-011，native 少 `adm_alert_update` 1 个位置）；native valid 13 vs direct 14；orphan 两边各 1 且按 symbol+file 匹配 |

对账报告核心字段：`summary`、`stats.{native,direct,deltaNativeMinusDirect}`、逐需求 `nativeValidLocations/directValidLocations/deltaValidLocations/nativeSymbols/directSymbols/missingInNative/extraInNative/nativeIsGap/directIsGap/status/classification/warning`、`orphanReferences`（native 原始 refid vs direct 业务号，标明仅按 symbol+file 匹配）、`missingInNativeSummary`、`knownNativeSemantics`。对账是**信息性**：默认 rc0；`--strict` 有差异 rc1。ADM 唯一 mismatch：`adm_alert_update` 源码行 `@satisfies SSY-LLR-005, SSY-LLR-011`；真实 XML `<requirement refid="requirement__s_s_y-_l_l_r-005">, SSY-LLR-011</requirement>`，第二个 ID 变成 link description，**不形成第二条 satisfiedby**。故 native 少 `SSY-LLR-011 ← adm_alert_update` 一条；`SSY-LLR-011` 仍由 `adm_alert_level` 覆盖，covered 不变。`SSY-LLR-099` 在 XML 无需求 compound，native 孤儿 `requirementId="requirement__s_s_y-_l_l_r-099"`、symbol `adm_fault_count_clear`、file `src/adm_health.c`、anchorLine 44；`warningLog.unknownRequirementWarnings=["SSY-LLR-099"]`。直接扫描 canonical `validLocations=14,totalAnnotations=15`，差 1 条完全由此逗号多 ID 原生语义损失解释。

关键源/真实输出哈希（用于复核未改上游）：归档 `doxygen/lab-require/out/xml/requirements.xml` `670b61bc…`；`adm` 快照 CSV `d35269af…`；直接扫描模型 `2edd708a…`；真实重跑 fuel `lab/fuel_monitor/out/xml/requirements.xml` `38239110…`；真实重跑 ADM `lab/adm/out/xml/requirements.xml` `2bca5826…`、`adm__alert_8c.xml` `466eadae…`、`lab/adm/generated/requirements.dox` `24d237e7…`（完整哈希见 notes 与模型 `sources.doxygenXml`/`sources.doorsSnapshots`）。`lab/adm` XML 由 Doxygen 输出绝对 `location/@file`；桥用 `--code-root` 相对化并拒绝越界/未给 root 的绝对路径（`UNSAFE_MEMBER_FILE`）。

## 5. `traceweave_engine verify` 兼容状态：**当前 rc=1，需后续 engine 适配**

`bridge verify`（本包）三条模型都 rc0。真实运行现有 `engine`：

```sh
PYTHONPATH=engine python3 -m traceweave_engine verify --model bridges/doxygen_xml/models/lab-require.rerun.traceweave.json
PYTHONPATH=engine python3 -m traceweave_engine verify --model bridges/doxygen_xml/models/adm-native.traceweave.json
```

实际 **rc=1**（日志 `lab/engine-verify/{lab-require.rerun,adm-native}.{stderr,stdout,rc}.log`）：lab 4 条 ERROR；ADM 56 条 = 14 个 codeLocation × 4。每条 location 只有下面 4 项，**没有** stats/gaps/orphans/issues/来源哈希/UID 等其它错误：

1. `tag`：期望 `@satisfies` / `\satisfies` / `at satisfies` 之一，桥输出 `doxygen:satisfies`；
2. `commentStartLine`：期望正整数，桥输出 `null`；
3. `commentEndLine`：期望正整数，桥输出 `null`；
4. `tagLine`：期望正整数，桥输出 `null`。

原因：`engine/traceweave_engine/verify.py` 的 `traceweave/v1` 契约要求这 3 个行号为 ≥1 整数且 `commentStartLine ≤ tagLine ≤ commentEndLine ≤ anchorLine ≤ endLine`、`tag` 限于注释原文拼写集合。**Doxygen XML 不提供精确注释起止/标签行**（`programlisting` 不含纯注释行，成员 `<location line>` 是定义/声明锚点行），XML 也不告诉原标签是 `@` 还是 `\`。把 `anchorLine` 填进 `tagLine`/注释范围或写成 `@satisfies` 都等于伪造证据，所以桥按任务要求如实输出 `null` 和 `doxygen:satisfies`，并保留 `schemaVersion:"traceweave/v1"` 与 stats/gaps/orphans/sources 全部兼容。**未改 engine，也未隐藏 rc=1。**

后续整合建议（二选一，由 release-integrator/engine owner 决定）：(A) engine 接受 `profile:"traceweave/v1+doxygen-native-xml"`，允许 `tag=="doxygen:satisfies"` 且该 profile 下 `tagLine/commentStartLine/commentEndLine` 可为 null，导出/统计按 linked 照旧；(B) engine 增加可选 source scan 补全层用直接扫描的真实注释行 cross-check 后合并，桥的 native 模型做关系权威、行号标记为外部补全。当前 **engine verify/HTML/CSV 导出未验证通过，不能宣称现成 engine 可直接消费**；stats、requirements、gaps、orphans 形状和值已按 `verify.py` 重算规则实现。

## 6. 测试（27 个，全部通过）

`python3 -m unittest discover -s bridges/doxygen_xml/tests -v` → **Ran 27 tests in 0.618s — OK**。覆盖：

- 真实归档 lab XML：5 条需求、003 唯一 satisfiedby fuel_monitor_update、4 gap、受控中文/HTML 标题正文、sha、内部 refid 不泄漏、XML 文件列表含 12 个；
- 真实重跑 ADM（提交在 `lab/adm/out/xml`）：13 valid / 2 gap / 1 orphan / total 14、逗号多 ID 仅首 ID 的 linkDescription 证据、对账 11 match/1 mismatch 与 missing symbol；
- 聚合 ID 映射、satisfiedby、多成员多需求、缺目录 gap、空 requirement compound 名错误、未知需求 orphan 原始 refid + warning log 原号、目录外需求、`verifies` 不计覆盖、单侧边并集+asymmetry warning；
- 确定性重复字节、CLI 两次同哈希、排序与 uid；
- malformed XML、DOCTYPE 外部实体/ENTITY 拒绝且不展开、缺失 requirements.xml/目录、缺少版本属性、1.9.8 不支持版本、混合版本、超大文件、symlink XML、缺失 satisfiedby 成员 fail-closed、CSV 坏表头/重复 ID、bad generatedAt；
- 失败 rc2 不覆盖旧输出、无残留临时文件、stderr 无 traceback；`compare` 相同/差异、`--strict` rc0/1、非 native 左模型拒绝；
- engine verify 测试：仅断言 rc1 且恰好 4 类桥故意留空的字段，无 stats/sha 等错误（不掩盖，见 §5）。

## 7. 原生限制与未验证范围

- **一行多 ID 的坑**：Doxygen 1.18 原生每条 `@satisfies` 只认第一个 ID；逗号/空格后面的被当描述文字，不产生结构化第二条边。正式规范应“一行一个 `@satisfies <单个ID>`，可重复多行”；本桥只读结构化 `refid`，**不会**从描述文字猜测更多 ID。ADM 合成 demo 的逗号写法是直接扫描自有的宽松契约，不是原生契约；实测差 1 条位置如上。未提供源码改写/自动修复配置。
- **无精确 tag/注释行**：`tagLine/commentStartLine/commentEndLine` 在 native 模型恒 null；`anchorLine`=成员 `<location line>`（定义锚点），`endLine`=`bodyend` 若 ≥ anchor 否则 anchor；`signature`=`definition + argsstring`（lab 得 `int fuel_monitor_update(int fuel_quantity)`）。`rawValue` 为解析后的目标需求 ID，不代表源码原始拼写。
- **未知引用默认 rc0**：Doxygen `WARN_AS_ERROR` 默认 NO，未知需求仍保留悬空 `<satisfies>` 边但 rc0；可选 `--warning-log` 只捕获/哈希不改退出码。CI 必须自己设 `WARN_AS_ERROR=YES` 并检查 Doxygen rc/日志。ADM 真实 run 为保留 XML 用 NO，日志已记录 6 warnings。
- **旧版 1.9.8**：无原生 requirements 实体；新式 `.dox` 静默忽略、裸标签 unknown command。桥通过强制 `requirements.xml` 存在且 XML `version` 必须 `1.18.x` 明确失败（`MISSING_REQUIREMENTS_XML` / `UNSUPPORTED_DOXYGEN_VERSION`），不会把“无 XML 边”误报成全覆盖 gap。1.9.8 本身本次**未**重跑，依据仓库既有报告证据。
- **安全/健壮性**：stdlib ElementTree 本身不解析外部实体，桥另在解析前拒绝任何 `DOCTYPE`/`ENTITY`（`XML_DTD_FORBIDDEN`）；限制单 XML 默认 8 MiB、最多 5000 个 `.xml`、快照 64 MiB；拒绝 symlink XML、非 regular、坏根/坏版本/坏整数/空 compoundname。错误统一 `BridgeError`，CLI `error: [CODE] …` rc2，失败不写/不覆盖输出、原子替换。未知悬空 reference 是正常可报告 orphan（非结构坏 XML），缺 satisfiedby 对应 memberdef 则 fail-closed（不静默变 gap）。
- **Doxygen XML 无源码字节**：`sources.codeFiles[].sha256` 仅当提供 `--code-root` 时实算；否则 null + `digestState:"unavailable-doxygen-xml-only"` + warning，不编造 64 hex。成员源文件按 XML `location/@file` 去重列出；未列未引用源码。
- **未验证**：Windows/Linux 官方 Doxygen 二进制、Doxygen 其他语言输出/重载函数命名边界、多个 XML 版本混合的真实产物、engine 侧任何改动或导出 HTML/CSV、GB 级 XML；没有真实 DOORS 连接（只用 CSV 快照）。测试 fixture 是合成最小 XML 与仓库真实归档/重跑 XML；官方 Doxygen 真实运行只覆盖本机 macOS arm64 1.18.0 与两个 lab。
