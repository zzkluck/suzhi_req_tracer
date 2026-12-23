# 覆盖与缺口多口径工作台（`traceweave.coverage-workbench/v1`，R4）

> 状态：只读纵向切片，v1 稳定契约。纯模块 `platform/traceweave_platform/coverage.py`（仅 Python 标准库）；后端只读端点 `GET /api/projects/{pid}/evidence-revisions/{eid}/coverage`；项目中心「覆盖与缺口工作台」。
>
> **标注覆盖≠验证通过；只读分析，不是适航批准。** 本工作台不提供单一“质量分/合规率”，不改需求、代码、链接、证据模型、active 指针、任务或审计，也不保存视图/人工处置结论。

## 1. 五个互不混淆的口径

| 口径 | 字段/视图 | 定义 | 明确不是什么 |
| --- | --- | --- | --- |
| A 代码标注覆盖 | `summary.lowLevel`、`view=annotated` | 有效层级 LLR 需求中，至少存在一个 `codeLocations[]` 条目 `status=="linked"` 且 `tag=="@satisfies"` 的条数 / LLR 总数，百分比按 half-up 保留 1 位（沿用引擎 `coverage_percentage`，0 分母为 `0.0`） | 不代表实现正确、测试通过、验证充分、需求质量或适航符合性 |
| B 声明缺口 | `summary.lowLevel.gaps`、`view=gaps`、`row.hasGap` | 有效层级 LLR 中没有任何有效 `@satisfies` 锚点的需求（`gapReason="no-code-anchor"`） | 不评价需求文本/人员；不是层间缺口；不从 `model.gaps`/`stats` 直接抄写 |
| C 孤立引用 | `summary.orphanReferences` / `orphanIds`、`orphanReferences[]`、`view=orphan-references` | 源码标注引用了需求快照未定义的 ID；来自 canonical `model.orphans[]`（与 `codeLocations` 中 `status=="orphan"` 一一对应），按未定义 ID 分组列出来源/符号/行/证据 | **不是需求行**；不计入覆盖率、声明缺口、总需求数；`view=orphan-references` 时 `rows=[]`、`page.total=0` |
| D 层间缺口 | `summary.hierarchy`、`traceabilityGaps[]`、`view=traceability-gaps`、`row.hierarchy` | 仅来自 `hierarchy.traceGaps`（如 TOP/HLR 无向下追溯、HLR 无向上追溯），原样保留 `missing`/`reason`，规范化为 `kind="missing-upstream"|"missing-downstream"` 与中文 `message` | 不改变 LLR `coveragePct`；不把 HLR/TOP 当成代码标注缺口；base-only/空 overlay 为 `not-present`，**不是零缺口** |
| E 测试/执行证据 | `summary.testEvidence` | 模型没有测试 overlay 时为 `{"status":"not-collected","note":"当前证据模型未包含测试执行投影"}`；若 canonical 模型自带 `tests` + `testCases`/`testRuns`（如 GTest demo），只展示 `cases`、`runs`、`acceptedRuns`、`snapshotId` 原始计数 | 不显示 0%/100% 通过率，不推断验证是否充分，不构成批准；行级 `testEvidence` v1 恒为 `null`（不把执行事实归因到单条需求） |

`summary.counts` 的 `annotated`/`gaps` 是 LLR 标签计数，`all` 是全部层级需求数；`orphanReferences` 是引用位置条数（`orphanIds` 是不同未知 ID 数，`orphanReferences[]` 按 ID 分组）；`traceabilityGaps` 在无层间数据时为 `null`。**各口径可同时命中**：一条 HLR 可以是 `traceability-gaps` 视图的行，但它既不是 `annotated` 也不是 `gaps`。孤立引用不参与这些需求计数。

## 2. 纯模块 API

```python
from traceweave_platform.coverage import (
    SCHEMA_VERSION, VIEWS, LEVELS, MAX_LIMIT, MAX_QUERY, CoverageError,
    derive_coverage_workbench,
)

result = derive_coverage_workbench(
    model, view="all", query="", level=None, limit=100, offset=0,
)
```

- `model`: 已解析的 `traceweave/v1` Mapping（base-only 或带 `hierarchy` 的 extended；也接受直接带 `tests/testCases/testRuns` 的 GTest canonical 模型）。**不修改输入**；返回全新结构，不别名输入列表/字典。
- 参数：`view ∈ VIEWS`；`query` 为字符串，先 `strip()`，最长 200 字符、不能含控制字符（`ord<32` 或 `127`）；`level ∈ {None,"TOP","HLR","LLR"}`；`limit` 为 `1..200` 的整数（拒绝 bool/float/str）；`offset` 为非负整数（同样拒绝 bool/float/str）。非法选项抛 `CoverageError`，带稳定 `code ∈ {INVALID_VIEW,INVALID_QUERY,INVALID_LEVEL,INVALID_LIMIT,INVALID_OFFSET}`、`message`、`path`。
- 稳定性：纯函数、无 I/O、无时钟/随机。需求行按 **TOP→HLR→LLR，再按 ID 字典序升序**；每行 `anchors` 按 `(file,line,symbol,uid)`；orphan 按 ID、其 references 按 `(file,line,symbol,uid)`；trace gaps 按 `requirementId`（同 ID 多条保留）。输入数组重排不改变输出。

### 2.1 输入校验（`CoverageError`，`code="INVALID_MODEL"`）

整次调用失败、不返回部分结果：模型/字段类型错误、需求 ID 缺失/重复、`codeLocations[].status` 非 `linked|orphan`、linked 锚点指向未定义或非 LLR 需求、orphan 状态位置数与 `orphans[]` 数不一致、孤立 ID 同时是已定义需求、层间链接或缺口指向未定义需求、`missing` 非 `upstream|downstream`、`tests` 非对象等。`stats`、`gaps` 只做类型存在性检查，**不信任其数值**：汇总由条目重算。有效层间数据要求 `hierarchy` 为 Mapping 且 `requirements`/`links`/`traceGaps` 至少一项非空；缺失、`{}`、全空或仅元数据的 overlay 一律 `not-present`。

### 2.2 输出 schema（顶层）

```jsonc
{
  "schemaVersion": "traceweave.coverage-workbench/v1",
  "sourceModel": {"generatedAt": "...|null", "demo": true|false|null, "projectName": "...|null", "baseline": "...|null"},
  "summary": {
    "totalRequirements": 24,                 // 有效需求全集（hierarchy 需求 ∪ base 需求；base-only=顶层 requirements）
    "byLevel": {"TOP": 4, "HLR": 8, "LLR": 12},
    "lowLevel": {"total": 12, "annotated": 10, "gaps": 2, "coveragePct": 83.3},
    "validLocations": 14,                    // linked 且 @satisfies 的有效锚点数
    "totalAnnotations": 15,                  // 全部 codeLocations 条数（含 orphan 位置）
    "orphanReferences": 1,                   // 孤立引用位置条数（原始引用数，不是需求数）
    "orphanIds": 1,                          // 不同未知 ID 数
    "issues": 1,                             // 顶层 model.issues 条数
    "hierarchy": {"available": true, "status": "present", "links": 25, "traceGaps": 1, "issues": 0, "requirements": 24},
    "testEvidence": {"status": "not-collected", "note": "当前证据模型未包含测试执行投影"},
    "counts": {"all": 24, "annotated": 10, "gaps": 2, "orphanReferences": 1, "traceabilityGaps": 1},
    "disclaimer": "标注覆盖≠验证通过；只读分析，不是适航批准"
  },
  "filters": {"view": "all", "query": "", "level": null, "limit": 100, "offset": 0},
  "rows": [ /* 当前页需求行，见 2.3 */ ],
  "page": {"total": 24, "limit": 100, "offset": 0, "returned": 24, "hasMore": false},
  "orphanReferences": [ /* 见 2.4；view=all|orphan-references 时有值，否则 [] */ ],
  "traceabilityGaps": [ /* 见 2.5；view=all|traceability-gaps 且有层间数据时有值，否则 [] */ ],
  "notes": ["...口径与免责声明..."],
  "limitations": ["...未提供层间数据/未采集时的显式限制..."]
}
```

`summary` **永远描述完整模型**，不受 `view/query/level/limit/offset` 影响；筛选只作用于 `rows`/`page` 与两个独立集合。base-only 时 `summary.hierarchy = {"available": false, "status": "not-present", "message": "未提供层间数据", "links": null, "traceGaps": null, "issues": null, "requirements": null}`、`counts.traceabilityGaps = null`；`rows[].hierarchy = null`。

### 2.3 需求行 `rows[]`

```jsonc
{
  "id": "SSY-LLR-003", "level": "LLR", "title": "压力高度 ISA 解算与四舍五入", "text": "……",
  "status": "Approved|null", "module": "SSY_LowLevelRequirements|null", "sourceFile": "requirements/LLR_Snapshot.doors.csv|null",
  "baseline": "ADM-SYNTHETIC-1.0|null",
  "codeAnchorCount": 2, "annotated": true, "hasGap": false, "gapReason": null,
  "anchors": [{"uid": "loc-0005", "file": "src/adm_altitude.c", "symbol": "adm_pressure_altitude_ft", "line": 25, "evidence": "@satisfies SSY-LLR-003"}],
  "hierarchy": {"upstream": ["SSY-HLR-002"], "downstream": [], "hasTraceabilityGap": false, "gapKinds": []},
  "testEvidence": null
}
```

`annotated` 与 `hasGap` 只对 LLR 成立且互斥；TOP/HLR 两者皆 `false`、`codeAnchorCount=0`、`anchors=[]`、`gapReason=null`。base-only 无层间数据时 `hierarchy=null`；有层间数据时上行/下行直接邻居 ID 升序、`hasTraceabilityGap`/`gapKinds` 来自规范化后的 trace gaps。`row` 不包含原始需求正文以外的执行结论、不写回。

### 2.4 孤立引用 `orphanReferences[]`

```jsonc
{"id": "SSY-LLR-099", "referenceCount": 1,
 "references": [{"file": "src/adm_health.c", "symbol": "adm_fault_count_clear", "line": 42, "uid": "loc-0010", "evidence": "@satisfies SSY-LLR-099"}],
 "note": "源码引用了需求快照中未定义的 ID；不是需求行，不计入覆盖率、缺口或总需求数"}
```

按未知 ID 分组，`summary.orphanReferences` 是 `references` 总数，`summary.orphanIds` 是组数。它们永远不出现在 `rows` 中，`view=orphan-references` 返回 `rows=[]`（`page.total=0`）而把可下钻对象放在 `orphanReferences`；`view` 为其他时该列表为 `[]`（但 summary 始终保留计数）。`view=all|orphan-references` 时响应 `query`（匹配 ID、file、symbol、evidence，忽略大小写）；`level` 与分页不作用于孤立引用。

### 2.5 层间缺口 `traceabilityGaps[]`

```jsonc
{"requirementId": "SSY-HLR-008", "level": "HLR", "title": "维护诊断记录与趋势上报", "missing": "downstream",
 "kind": "missing-downstream", "reason": "no-downstream-trace-link", "message": "SSY-HLR-008（HLR）缺少下游追溯链接"}
```

只从 `hierarchy.traceGaps` 提取，不重新计算链接缺口、不改写链接；`message` 是展示用固定中文模板，原始 `missing`/`reason` 保留。`view=all|traceability-gaps` 且 `available=true` 时响应 `query`（匹配 requirementId/title/kind/reason/message）与 `level`（按缺口自身层级）；无层间数据时为空且 summary 明确 `not-present`。

### 2.6 视图、搜索与分页

| `view` | `rows` 过滤 | 独立集合返回 |
| --- | --- | --- |
| `all`（默认） | 全部层级，按 query/level 过滤 | `orphanReferences`（query 过滤）+ `traceabilityGaps`（query/level 过滤，若可用） |
| `annotated` | LLR 且 `annotated=true` | 均为 `[]` |
| `gaps` | LLR 且 `hasGap=true` | 均为 `[]` |
| `orphan-references` | **无需求行**（`rows=[]`, `page.total=0`） | `orphanReferences`（query 过滤）；`traceabilityGaps=[]` |
| `traceability-gaps` | 有层间数据时 `row.hierarchy.hasTraceabilityGap=true`（再按 query/level） | `traceabilityGaps`（query/level 过滤）；`orphanReferences=[]` |

- `query`：去除首尾空白后，对需求行 `id`/`title`/`text` 做不区分大小写的子串匹配（`casefold()`）；空或全空白表示不筛选。不会解释正则/通配符。`filters.query` 返回规范化后的值。
- `level`：只筛需求行及层间缺口集合（`TOP|HLR|LLR`），不改变 summary；对孤立引用无意义（orphan 视图忽略）。
- 分页只作用于 `rows`：`limit` 默认 100、最大 200；`offset` 默认 0。`page.total` 是当前 view+query+level 过滤后的需求行总数（不是全模型总数，也不是 orphan 数）；`returned=len(rows)`，`hasMore = offset+returned < total`；`offset>total` 返回空页且 `hasMore=false`。`orphanReferences`/`traceabilityGaps` 不随 limit/offset 截断（demo 规模小；如需分页可后续迭代，不在本切片）。
- 安全：模型中的标题、正文、证据、符号等一律视为不可信数据原样放在 JSON 字符串里，不执行、不解释为 HTML/Markdown；控制台只用 `textContent`/安全 DOM 节点渲染。

## 3. HTTP API（只读）

```
GET /api/projects/{pid}/evidence-revisions/{eid}/coverage
    ?view=all|annotated|gaps|orphan-references|traceability-gaps
    &q=<≤200 字符，可空>&level=TOP|HLR|LLR&limit=<1..200>&offset=<≥0>
```

- 成功 `200`，`Content-Type: application/json; charset=utf-8`，`Cache-Control: no-store`，响应体**直接是**上述 v1 对象（不另包 `data`）。`limit` 默认 100、`offset` 默认 0；`q` 默认空；`view` 默认 `all`。
- 查询参数白名单 `view,q,level,limit,offset`；未列参数、重复同名参数（即使值相同）、非法值统一 `400` `VALIDATION_ERROR`（稳定错误 envelope `{"error":{"code","message","details"?}}`）。`limit/offset` 只接受十进制整数串；负数/越界由纯模块校验为 `INVALID_LIMIT/INVALID_OFFSET`。`q` 经 URL 解码后校验（含 `%0A/%00/%7F` 等控制字符拒绝）。
- 归属/就绪与 diff/model 一致：项目不存在、证据版本不存在或属于其他项目 → `404 NOT_FOUND`；未 `ready` → `409 CONFLICT`（details 含证据版本 ID 与状态）；已 ready 但 `trace-model.extended.json` 缺失/非 JSON/结构异常 → `409 CONFLICT`（稳定中文消息，details 只含 `reason`/`path`，不泄露数据目录或异常栈）。不读取 base 或 database 中缓存 summary 作为结果来源；只读不可变 `trace-model.extended.json` 并派生。
- 只读保证：`PlatformService.coverage_workbench(pid,eid,view=...,query=...,level=...,limit=...,offset=...)` 仅 `SELECT` 证据版本 + 读取制品；不改变 active 指针/快照/任务，不写审计；测试通过前后 project detail、audit、evidence revision、制品 SHA-256 完全相同验证。`POST/PUT/PATCH/DELETE` 没有该写路由（非写操作返回既有 404/405 语义）。

## 4. 项目中心只读工作台

证据版本 `ready` 后，项目中心在现有流程下提供「覆盖与缺口」工作台（独立只读卡片，使用当前选中的 ready 证据版本或最新 ready 版本；加载/错误/重试状态明确）：

- 摘要卡分开显示：**标注覆盖** `10/12 · 83.3%`（副标题锚点覆盖，不代表验证通过）、**声明缺口** `2`、**孤立引用** `1`、**有效锚点** `14/15`、**层间缺口** `1`（无层间数据时显示“未提供层间数据”，不显示 `0`）、**测试/执行证据** “未采集/不适用”（来自 `summary.testEvidence.status`）。
- 固定免责声明：“标注覆盖≠验证通过；只读分析，不是适航批准”，且不出现任何单一质量分/合规率。
- 视图标签：全部 / 已标注 / 声明缺口 / 孤立引用 / 层间缺口；搜索框（服务端 `q`，失焦或提交时请求并防抖）、层级下拉（全部/TOP/HLR/LLR）、每页 100 条，上一页/下一页按 `page.hasMore`。筛选/搜索/翻页/切证据版本都用真实 HTTP API，由服务端过滤与分页。
- 需求表列：ID、层级、标题、状态/模块、代码锚点数+锚点文件/符号文件下钻、标注/声明缺口徽标、层间关系（上游/下游数，缺失标签）、证据口径（`未采集`）。行只读，无处置/编辑按钮。孤立引用与层间缺口各自用独立面板/列表（ID、来源文件/符号/行/证据；缺口 kind/reason/message），绝不混进需求表；空状态文案明确，未知不被隐藏。所有模型文本经 `textContent` 插入，防 XSS。
- 如果所选证据版本不存在/未就绪/接口异常，卡片显示可读错误和“重试”，不影响其余项目中心功能。

### 4.1 可选 CI 验证投影（`verification`，独立于 A–E）

仅当不可变模型 `trace-model.extended.json` 顶层含 `verification` 对象时（由证据构建链接 `verificationReportId` 经引擎并入），coverage 输出才额外包含顶层 `verification`、`summary.verification` 概览与每行 `rows[].verification`；不含 `verification` 的旧模型输出逐键不变。它**不是**第六种标注覆盖口径，不修改 A–E 的任何需求计数、`lowLevel.coveragePct`、缺口、孤立引用或 `codeLocations`；`@verifies` 静态链接与测试执行结果永远不计入实现覆盖率。

- 顶层 `verification` = `{present,schemaVersion,status:"collected|not-collected",overallStatus:"passed|failed|incomplete|not-collected|no-tests",collected,trust:"self-reported-ci-artifact",signatureVerified:false,trustStatement,run,reportSha256?,metadataSha256?,sourceDigest?,commit?,generatedAt?,workflow?,runId?,runAttempt?,job?,producer?,summary:{…引擎 verification.summary…},counts:{testCases:{total,passed,failed,error,skipped,mapped,unmapped},requirements:{total,passed,failed,pending,unmapped,no-tests,not-collected}},requirements:{<reqId>:RowVerification},notes,disclaimer}`；`summary.verification` 是同值概览（去掉 `requirements/notes/disclaimer`）。
- `RowVerification` = `{status,trust:"self-reported-ci-artifact",signatureVerified:false,linked,mapped,testIds:[…],tests:[{testId,status,durationSeconds}]}`；`rows[].verification` 与顶层 `requirements[reqId]` 相同，`requirements` 含全部有效需求 ID。
- 需求状态：`not-collected`（模型 `status!="collected"` 或无运行）；否则看映射到该需求的用例：任一 `failed/error` → `failed`，全部 `passed` → `passed`，否则（仅有 `skipped`、部分跳过或未知状态）→ `pending`；无用例映射：存在静态 `@verifies` 链接 → `pending`，无链接且已采集用例数 > 0 → `unmapped`，无链接且用例数为 0 → `no-tests`。失败、错误、跳过、未映射、未采集**绝不**显示为 `passed`；未知用例状态按 `error` 保守计数。
- 数据来源为**自报 CI 工件**（`trust="self-reported-ci-artifact"`、`signatureVerified=false`）；平台只校验工件格式、哈希与源码快照摘要匹配，不验证来源/签名。`summary.status`/`overallStatus` 来自引擎对自报用例的汇总，不代表验证充分性、合规批准或适航结论；原始 stdout/stderr 不入模型，coverage 行只投影 `testId/status/durationSeconds`，不包含失败消息文本。
- 该投影与审阅包（manifest.verification / summary.html 的「CI 验证结果（自报工件）」章节）及项目中心验证视图同源；契约测试见 `platform/tests/test_verification_reports.py`。

## 5. 测试与边界

- `platform/tests/test_coverage.py`（stdlib unittest）：真实 extended/base/GTest demo 派生、五口径、多锚点、孤立引用分组独立、层间缺口不改变 LLR 覆盖、base-only/空 overlay、测试证据未采集、视图/搜索/层级/分页、非法参数与畸形模型、`stats` 不被信任、XSS 数据原样、输入不修改/顺序无关、6000 需求规模；以及真实 HTTP 栈上的 ready 200、筛选、404、409、损坏制品、只读（detail/audit/artifacts 前后相等）、非法/重复/未知参数 400。
- 运行：`PYTHONPATH=platform python3 -m unittest discover -s platform/tests -t platform -q`；控制台：`node platform/console/tests/ui_check.mjs`。
- 本切片不做：保存视图、人工处置/签批、质量评分/合规率、层间链接修复、写回 DOORS/代码、修改权威判断、GTest 通过率/验证归因。只读分析不构成适航批准。
