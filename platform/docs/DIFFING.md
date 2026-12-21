# 基线语义差异与疑似候选（`traceweave.baseline-diff/v1`）

> 状态：P0 只读派生能力，v1 契约。实现位于 `platform/traceweave_platform/diffing.py`，只依赖 Python 标准库，不依赖平台后端、数据库或前端。
>
> 对应调研：[需求平台对标报告](../../docs/research/requirements-platform-benchmark.md) 的 **R2 基线差异工作台**（第 152–155 行）与 **R3 疑似受影响关系（suspect candidates）**（第 159–164 行），并遵循报告“事实与解释分层”“机器怀疑与人的结论分开”的建议（第 115–116 行）。本能力借鉴 DOORS Next 的“内容变化后标 suspect、由人确认”和 Jama 把 suspect 作为覆盖质量维度的做法，但**不调用任何外部服务、不做语义裁决、不自动批准或拒绝链接**。

## 1. 它是什么，不是什么

**是**：输入两个已经导入的 `traceweave/v1` canonical 模型（旧快照 A、新快照 B），做确定性、可重算、只读的：

1. 需求 artifact 的新增/删除/同 ID 字段级变化；
2. 显式层次链接（`hierarchy.links`）的新增/删除/同键状态变化；
3. 代码锚点（`codeLocations`）的新增/删除/同键状态变化；
4. 基于保守规则的**疑似候选关系**（机器候选，未确认）；
5. 缺失端点关系的独立诊断（`danglingRelations`）、维度可比性、警告。

**不是**：

- 不是“影响证明”“验证结论”“缺陷结论”或“链接已失效”。`suspectCandidates` 的状态只有 `machine-candidates-unconfirmed` / 单项 `unconfirmed`，从不输出 `invalid`、评分或批准结论；候选集合只是待人工复核的线索，不是完整影响集。
- 不写回 DOORS、不改代码、不改输入，也不把任何派生结果写回来源模型；不包含人工处置（disposition）、签批、工作流。
- 不按标题相似度或语义合并：相同 stable ID 才是同一 artifact；删旧增新与字段修改是不同事实。
- 不是 DO-330/DO-178C 等合格性工具或认证证据。仓库内 demo 是合成演示数据，不构成适航批准、符合性或认证依据。
- **集成交付（2026-12-22）**：本分支之上已接入只读 HTTP 端点 `GET /api/projects/{pid}/evidence-revisions/{fromId}/diff/{toId}`（直接返回本 v1 对象，不另包一层）与项目中心「版本差异 · 基线对比」只读工作台（summary、修改需求 old/new、未确认机器候选与触发字段）；见 `platform/README.md` §3.1 与 `platform/console/README.md`。端点不写回、不改 active/审计；本模块没有独立 `__init__.py` 的原始分支说明保留为历史。

## 2. 公开 API 与 CLI

```python
from traceweave_platform.diffing import (
    DiffError,
    derive_baseline_diff,
    derive_suspect_candidates,
    diff_models,  # derive_baseline_diff 的别名
)

diff = derive_baseline_diff(old_model, new_model)   # 完整 traceweave.baseline-diff/v1 dict
suspects = derive_suspect_candidates(old_model, new_model)  # 只返回 diff["suspectCandidates"]
suspects2 = derive_suspect_candidates(old_model, new_model, diff=diff)  # 校验 diff 后返回候选
```

- 两个模型均为 `collections.abc.Mapping`，通常就是 `json.loads` 的 dict。函数**只读**输入，返回全新 dict；参数顺序固定为旧、新。
- 所有校验在组装结果前完成；任何结构错误抛 `DiffError`（`ValueError` 子类，带 `code`、`message`、`path` 属性），**不返回部分结果**。`DiffError.path` 是出错位置，如 `old.requirements[3].id`、`new.hierarchy.links[0]`。
- `derive_suspect_candidates(..., diff=...)`：`diff` 必须与“对同样两模型重新调用 `derive_baseline_diff` 的完整结果”严格一致（按键排序后的 JSON 文本比较，区分 `true`/`1`）。不一致抛 `diff-mismatch`；非 Mapping 抛 `invalid-diff`。它只是校验，不是可绕过计算的缓存；传入 mapping 不会被修改。
- `diff_models` 是别名；`SCHEMA_VERSION = "traceweave.baseline-diff/v1"`、`SUSPECT_RULES_VERSION = "traceweave.suspect-rules/v1"` 等为模块常量。

CLI（stdlib argparse）：

```bash
PYTHONPATH=platform python3 -m traceweave_platform.diffing OLD.json NEW.json
PYTHONPATH=platform python3 -m traceweave_platform.diffing OLD.json NEW.json --out diff.json
```

- 默认把带 2 空格缩进的 UTF-8 JSON 打到 stdout；`--out -` 同 stdout。
- `--out PATH` 通过同目录临时文件 + `os.replace` 原子写入；拒绝把输出写到与任一输入同一个文件（`output-overwrites-input`），输入文件字节不变。
- 成功退出码 0；JSON 解析/读取/校验/写入等可预期错误退出码 2，stderr 形如 `diffing: <code>: <message>`，不写部分输出文件。`--out` 的父目录必须已存在。
- JSON 解析用 `json.loads(..., parse_constant=...)` 显式拒绝 `NaN` / `Infinity` / `-Infinity`（`non-finite-number`）；模型需为 UTF-8 JSON 对象。
- CLI 不访问网络/数据库/DOORS/代码，也不依赖后端。

## 3. 输入：canonical 模型、作用域与校验

接受现有 `engine/build/demo/trace-model.json`（base-only：仅 LLR 要求 + 代码锚点）和 `hierarchy/build/demo/trace-model.extended.json`（base + `hierarchy` overlay），以及未来 `platform-ingest.build_evidence_bundle` 输出中同 schema 的 `trace-model.extended.json`。**不写死任何 ID 前缀、数量、层级名或项目名**；任意 stable ID、任意层级字面值、孤立锚点、缺口（仅作为模型已有派生字段，不参与 diff）、空集合、缺某些层均可。

### 3.1 需求 artifact 的收集（不重复计数）

| 模型情况 | 参与比较的需求集合 | `level` 取值 |
|---|---|---|
| 有非 null 的 `hierarchy`（extended） | **只使用** `hierarchy.requirements`；其中已含 LLR，**不再把顶层 `requirements` 合并进来** | 每条必须有非空字符串 `level`（如 `TOP`/`HLR`/`LLR` 或任意其他名称） |
| 无 `hierarchy`（base-only 或省略） | 顶层 `requirements` 必须为非空/可为空的 list；`hierarchy` 为 null 视同没有 | 一律视为 `"LLR"`（忽略 base 条目上任何其他 level 字样） |

- extended 的顶层 `requirements` 是 overlay 的嵌入副本，**被 shadow**：只改该副本不会产生 diff；overlay 才是 extended 的权威需求集合。因此 demo extended 实际比较 24 条（4 TOP + 8 HLR + 12 LLR）而不是 36 条。
- snapshot scope `old.scope/new.scope = {"levels": [...], "hasHierarchy": bool}`；`levels` 是实际参与比较的需求条目的 `level` 去重集合，顺序为固定 `TOP, HLR, LLR` 优先，其余层级按 Unicode 码点排序追加。scope 不取自 `hierarchy.levels` 的展示元数据，因此重命名/重排级别元数据不会变化。
- 两快照 scope 不同（level 集不同或 `hasHierarchy` 不同）时仍比较各自选出的集合（`comparable: true`，requirements 始终 comparable），并输出 `scope-mismatch` 警告；此时新增/删除的高层需求可能是导入范围不同而非内容变化。例如 base→extended 会报告新增 12 条 TOP/HLR、`hierarchyLinks` 不可比。**不能把 scope 不一致的 requirements 计数单独当内容变更结论。**

### 3.2 需求字段与类型

对同 ID 两版条目逐字段比较，字段集合固定为 `title`、`text`、`status`、`level`，顺序即 `changedFields` 顺序。

- `title`、`text`：canonical 中为字符串；本函数也接受任意 JSON 标量（字符串、数值、布尔、null）以进行类型严格比较。缺省或非有限数值处理见下。
- `status`：优先取条目**顶层** `status`（只要键存在，即使值为 null）；否则取 `source.status`（`source` 为 Mapping 时）；否则 `null`。因此 `source.status`（如 `Approved`→`Draft`）的修改会在 `changes.status` 中以 `{"old": ..., "new": ...}` 报告。
- `level`：见上表；在同一 ID 从 LLR 改标为 HLR 时会报告 `changedFields: ["level"]`。
- **缺失字段投影为 null**：某字段在旧版缺失、新版为 `""` 时是真实差异（`old: null, new: ""`）；两边都缺失与显式 null 均投影为 null，视为相同。其他字段（`source` 除 `status` 外的所有键、`custom/扩展属性`、`demo` 标记等）**一律忽略**，不产生 `metadataChanges`。
- **换行规范化仅用于比较与报告**：`title`、`text` 中的 CRLF（`\r\n`）和孤立 CR（`\r`）规范成 LF（`\n`）；因此仅换行风格不同是零差异，差异报告 `old/new` 显示规范化后的值。除此之外不做任何变换：**不裁剪首尾空格，不做 Unicode NFC/大小写折叠、不做模糊/语义匹配**；多一个尾随空格就是真实文本差异。
- **类型严格比较**：`True != 1`、`False != 0`、`1 != 1.0`、`1 != "1"`、`null != ""`。仅接受 JSON 标量；list/dict 等复合值、非有限 `NaN/±Infinity` 在比较字段中出现时整次调用报错（`requirement-invalid` / `non-finite-number`）。被忽略的元数据不参与数值验证/输出。
- **仅 `title`、`text` 是实质字段**：二者（规范化后）的差异可触发疑似候选；`status`、`level` 的变化会如实报告为 `requirements.changed`，但**不触发** suspect。纯 metadata（如 `generatedAt`）不触发、不计入变化。

### 3.3 链接与代码锚点的身份

**层次链接**来自 `hierarchy.links`，仅当两快照都有 hierarchy 才比较。

| 规则 | 精确说明 |
|---|---|
| 身份 key | 有向三元组 `(upstreamId, downstreamId, relation)`，三者必须为非空字符串；`relation` 即关系类型（如 `derives`/`refines` 或任意自定名称）。key 以**紧凑 JSON 字符串数组**呈现：`["<upstreamId>","<downstreamId>","<relation>"]`（UTF-8、不转义非 ASCII、无空格）。例：`["SSY-TOP-001","SSY-HLR-001","derives"]`。 |
| 非 key 比较字段 | `status`：缺失时默认 `"active"`，显式 null 保持 null；同 key 两版 status 类型严格不等时记 `links.changed`（`changedFields: ["status"]`）。当前仅此一个属性。 |
| 忽略的元数据 | `id`、`linkId`、`sourceRow`、`linkType`、`relationLabel`、`origin`、`rawDirection`、`rawSourceId`、`rawTargetId`、`rawRelation`、`rawStatus`、`upstreamLevel`/`downstreamLevel`、`sourceModule`/`targetModule`/`linkModule` 等全部不比较。canonical schema 没有 qualifier 字段；v1 不支持。 |
| 新增/删除 | key 仅在一侧出现 → `links.added`/`links.removed`；因此**端点或 relation 类型变化**表现为旧 key removed + 新 key added（不是 changed）。同一对端点可以同时有多个不同 relation 的独立边。 |
| 重复 key | 同一快照中两个 link 映射到同一三元组 → `link-key-duplicate`，整次失败（不猜哪条是“同一链接”）。 |
| 可比性 | 两版均有 overlay：`status: "comparable"`。仅一侧缺 overlay：`links.status` 与 `dimensions.hierarchyLinks.status` 为 `"not-comparable"`，`links.added/removed/changed` 全空、summary 中 links* 为 0、计入 `notComparable` + warning，绝不伪造“全部链接被删除”。两侧都无 overlay：status `"not-present"`，同样全空、计入 `notComparable` + `hierarchy-links-not-present` warning——**0 不代表没有链接，只代表未导入/未比较**。 |

**代码锚点**来自顶层 `codeLocations`（必需 list，可为空）。

| 规则 | 精确说明 |
|---|---|
| 身份 key | 四元组 `(requirementId, file, symbol, tag)`，四项必须为非空字符串。输出为紧凑 JSON 数组字符串：`["<requirementId>","<file>","<symbol>","<tag>"]`。例：`["SSY-LLR-001","src/adm_input.c","adm_timestamp_is_fresh","@satisfies"]`。`tag` 是标注种类（如 `@satisfies`/`@verifies`/任意自定），区分同端点不同标注关系。 |
| 非 key 比较字段 | `status`：缺失默认 `"linked"`，显式 null 保持 null；同 key 两版类型严格不等记 `codeLocations.changed`（`changedFields: ["status"]`）。canonical demo 的 status 有 `linked`、`orphan`。 |
| 忽略的元数据 | `uid`（行局部标识）、`anchorLine`、`tagLine`、`commentStartLine`、`commentEndLine`、`endLine`、`signature`、`rawValue`、`evidence` 等不比较。因此仅代码行号平移、函数签名重命名、`uid` 重排或 evidence 文本格式变化是零变化。 |
| 包含范围 | **`codeLocations` 中所有显式记录都参与新增/删除/status 变化比较，包括 `status: "orphan"` 的锚点**；输出每条带 `status` 字段供 UI 区分。canonical demo 有 15 条（14 linked + 1 orphan loc-0010），`stats.validLocations`、`orphans`、`gaps`、`issues` 等派生字段被忽略、不重复计数。 |
| 新增/删除 | key 仅在一侧 → `codeLocations.added`/`removed`；**file、symbol、tag 或 requirementId 变化**是旧 anchor removed + 新 anchor added（不是 changed）。同一需求可对应多个不同 symbol 的锚点。 |
| 重复 key | 同一快照中两条映射到同一四元组 → `code-location-key-duplicate`，整次失败。 |

### 3.4 输入校验错误码（稳定）

所有校验失败抛 `DiffError`（`ValueError` 子类），不产生部分输出。下表 code 为稳定值，message 为可读诊断，不保证逐字不变。

| code | 条件（path 定位到第一个问题） |
|---|---|
| `model-not-mapping` | 模型根不是 Mapping（`side`，如 `old`） |
| `unsupported-schema-version` | 出现 `schemaVersion` 但顶层不是 `"traceweave/v1"`，或 hierarchy 中不是 `"traceweave.hierarchy/v1"`；省略该键允许 |
| `invalid-metadata` | `generatedAt` 非字符串/null、`project` 非 Mapping/字符串/null、`project.name` 非字符串/null |
| `requirements-invalid` | 无 hierarchy 时缺 `requirements` 或它不是 list |
| `hierarchy-invalid` / `hierarchy-requirements-invalid` / `hierarchy-links-invalid` | 有非 null `hierarchy` 但不是 Mapping / 其 `requirements` 不是 list / 其 `links` 不是 list（有 hierarchy 时不会回退到 base 需求） |
| `requirement-invalid` | 需求条目非 Mapping、id 非非空字符串、overlay 条目缺非空字符串 level、被比较标量字段非法/非标量类型 |
| `requirement-id-duplicate` | 同一有效需求集合内重复 stable ID |
| `non-finite-number` | 被比较标量（title/text/status 或链接/锚点的 status）为 NaN/±Infinity；CLI 解析到常量 NaN/Infinity 也报此码 |
| `link-invalid` | link 非 Mapping、缺/空 `upstreamId`/`downstreamId`/`relation`、status 非标量 |
| `link-key-duplicate` | 同快照重复链接三元组 |
| `code-locations-invalid` | 缺 `codeLocations` 或不是 list |
| `code-location-invalid` | 锚点非 Mapping、缺/空 `requirementId`/`file`/`symbol`/`tag`、status 非标量 |
| `code-location-key-duplicate` | 同快照重复锚点四元组 |
| `invalid-diff` / `diff-mismatch` | 仅 `derive_suspect_candidates`：传入 diff 非 Mapping/不可序列化，或不等于重新推导的完整结果 |

层次 overlay 存在但缺失/有问题的 `requirements`/`links` 会失败而不是悄悄只用 base。需求条目缺 `title`/`text`/`status` 不算非法（投影 null）。`source` 不是 Mapping 时 `status` 视同不存在。无关元数据不受校验。注意：校验失败错误对象已抛出，函数不会返回/写入任何中间差异。

## 4. 输出 schema：`traceweave.baseline-diff/v1`

顶层键固定为（实现插入顺序；dict/JSON 比较不依赖键序，CLI 按此顺序输出）：

```json
{
  "schemaVersion": "traceweave.baseline-diff/v1",
  "old": {"modelGeneratedAt": null, "project": null, "scope": {"levels": [], "hasHierarchy": false}},
  "new": {"modelGeneratedAt": null, "project": null, "scope": {"levels": [], "hasHierarchy": false}},
  "comparable": true,
  "summary": {
    "requirementsAdded": 0, "requirementsRemoved": 0, "requirementsChanged": 0,
    "linksAdded": 0, "linksRemoved": 0, "linksChanged": 0,
    "codeLocationsAdded": 0, "codeLocationsRemoved": 0, "codeLocationsChanged": 0,
    "totalChanges": 0, "suspectCandidateCount": 0
  },
  "requirements": {"added": [], "removed": [], "changed": []},
  "links": {"status": "comparable", "reason": null, "added": [], "removed": [], "changed": []},
  "codeLocations": {"added": [], "removed": [], "changed": []},
  "suspectCandidates": {
    "rulesVersion": "traceweave.suspect-rules/v1",
    "status": "machine-candidates-unconfirmed",
    "note": "仅基于两个已导入快照中的显式关系和保守字段变更规则；不是 invalid、不是缺陷结论、不写回来源",
    "triggerFields": ["title", "text"],
    "rules": [],
    "coverage": {},
    "items": []
  },
  "danglingRelations": [],
  "dimensions": {
    "requirements": {"status": "comparable"},
    "hierarchyLinks": {"status": "comparable"},
    "codeLocations": {"status": "comparable"}
  },
  "notComparable": [],
  "warnings": []
}
```

### 4.1 元数据、摘要与维度

- `old` / `new`：`modelGeneratedAt` 取 `generatedAt`（缺省 null）；`project` 取 `project.name`（也接受 `project` 直接为字符串；缺省 null）；`scope` 见 3.1。它们只是快照标签，不参与变化判断。
- `comparable: true` 对任何通过校验的模型恒为 true：至少 requirements 与 codeLocations 按上述契约被计算；**逐维度是否可比看 `dimensions` / `notComparable` / `links.status`**，不要只看顶层布尔。
- `dimensions`：`requirements`、`codeLocations` 恒 `{"status":"comparable"}`；`hierarchyLinks` 为 `{"status":"comparable"}`，或 `{"status":"not-present"|"not-comparable","reason":"..."}`（两者均缺为 `not-present`，仅一侧缺为 `not-comparable`）。不可比时 `notComparable` 含 `{"dimension":"hierarchyLinks","reason":"..."}`，同样 reason 也出现在 `links.reason`。
- `notComparable`：按 dimension 排序（当前仅可能 `hierarchyLinks`）；可比时为空数组。
- `warnings`：对象数组 `{"code","dimension","message"}`，按 `(code, dimension, message)` 升序。可能的 code：`hierarchy-links-not-present`（两侧都无 overlay）、`hierarchy-links-not-comparable`（仅一侧有）、`scope-mismatch`（需求 scope 不同，dimension `requirements`，message 带 old/new levels）。纯 metadata 变化不产生 warning。
- `summary`：所有计数为 Python `int`（非 bool）。`totalChanges = requirementsAdded + requirementsRemoved + requirementsChanged + linksAdded + linksRemoved + linksChanged + codeLocationsAdded + codeLocationsRemoved + codeLocationsChanged`。**`suspectCandidateCount`、dangling 条目、warnings 不计入 `totalChanges`**（它们是派生审阅线索/诊断，不是额外变化）。`links*` 在不可比时为 0 且伴随 notComparable/warning。`codeLocationsChanged` 是本 v1 额外字段（调研提纲的 summary 只列了 Added/Removed；增列以保持 totalChanges 与明细一致）。

### 4.2 `requirements`

- `added[]` / `removed[]`：各一条投影 `{"id","level","title","text","status"}`；`title`/`text` 为规范化后值（可能 null）；`status` 为 3.2 提取值。按 `id` 升序（Unicode 码点，Python `sorted`），仅包含对应方向集合差。
- `changed[]`：同 ID 两版存在且至少一字段类型严格不等；每条：
  ```json
  {"id": "SSY-LLR-005", "level": "LLR", "title": "当前（新版）标题",
   "changedFields": ["status"],
   "changes": {"status": {"old": "Approved", "new": "Draft"}}}
  ```
  `level`、`title` 是新版投影（`title` 可能 null）；`changedFields` 固定按 `["title","text","status","level"]` 的子序列；`changes` 的键顺序同 `changedFields`，每项 `{"old": ..., "new": ...}` 保留 JSON 类型（bool/int/float/str/null 不混淆）；`old/new` 文本已做换行规范化。按 `id` 升序。仅 metadata 变、换行风格变、缺失↔null 不产生 changed。**值比较为完整旧/新值，不是文本 diff/patch**。

### 4.3 `links`

- `status` / `reason` 见 3.3、4.1。`added[]` / `removed[]` 每条投影：
  ```json
  {"key": "[\"SSY-TOP-001\",\"SSY-HLR-001\",\"derives\"]",
   "upstreamId": "SSY-TOP-001", "downstreamId": "SSY-HLR-001",
   "relation": "derives", "status": "active"}
  ```
  `key` 是字符串形式的 JSON 数组（见 3.3；JSON 中引号转义）。按 `(upstreamId, downstreamId, relation)` 元组升序，输出顺序等价于按该 key 数组逐项排序。
- `changed[]`：同 key 两版都存在且 status 类型严格不等；每条：
  ```json
  {"key": "[\"SSY-TOP-001\",\"SSY-HLR-001\",\"derives\"]",
   "upstreamId": "SSY-TOP-001", "downstreamId": "SSY-HLR-001", "relation": "derives",
   "changedFields": ["status"],
   "old": {"key": "...", "upstreamId": "...", "downstreamId": "...", "relation": "...", "status": "active"},
   "new": {"key": "...", "upstreamId": "...", "downstreamId": "...", "relation": "...", "status": "inactive"},
   "changes": {"status": {"old": "active", "new": "inactive"}}}
  ```
  `old/new` 是完整投影（含 key）；按三元组升序。`changedFields` 当前恒 `["status"]`（schema 只有这一个非 key 属性）。端点或 relation 变化不在此列表，而在 removed+added。

### 4.4 `codeLocations`

- `added[]` / `removed[]` 每条投影：
  ```json
  {"key": "[\"SSY-LLR-001\",\"src/adm_input.c\",\"adm_timestamp_is_fresh\",\"@satisfies\"]",
   "requirementId": "SSY-LLR-001", "file": "src/adm_input.c",
   "symbol": "adm_timestamp_is_fresh", "tag": "@satisfies", "status": "linked"}
  ```
  按 `(requirementId, file, symbol, tag)` 元组升序。包括 `status: "orphan"` 的显式锚点（按 status 值原样输出；缺失默认 `"linked"`）。
- `changed[]`：同 key 两版存在且 status 严格不等；每条 `{"key","requirementId","file","symbol","tag","changedFields":["status"],"old": {投影},"new": {投影},"changes":{"status":{"old":...,"new":...}}}`；按四元组升序。`file/symbol/tag/requirementId` 变化走 removed+added。没有 `codeLocations.changed` 时数组为空（字段始终存在）。

### 4.5 `danglingRelations`（独立诊断，不是 suspect 也不是变化计数）

`danglingRelations[]`：某快照中**仍声称可用**的显式关系（层次 link `status == "active"`；代码锚点 `status == "linked"`；缺省已补默认值），但其引用的需求 ID 在该快照的需求集合里不存在。用于避免把“端点消失/引用断开”误标成 suspect 或影响证明。

- 层次 link 行：`{"relationKind":"hierarchy-link","relationKey":"[...]","snapshot":"old"|"new","upstreamId","downstreamId","relation","status":"active","missingEndpoints":[{"side":"upstream"|"downstream","id":"..."}]}`；仅缺失的一侧（或两侧）列入 `missingEndpoints`，顺序 upstream 再 downstream。
- 代码锚点行：`{"relationKind":"code-location","relationKey":"[...]","snapshot":"old"|"new","requirementId","codeLocationRef":{"requirementId","file","symbol","tag"},"status":"linked","missingEndpoints":[{"side":"requirement","id":"..."}]}`。
- 排序：`snapshot` 先 old 后 new，再 `relationKind` 先 hierarchy-link 后 code-location，再按对应 key 元组升序。同一未解析关系在两快照都存在时会各有 old/new 一行。已有 `status:"orphan"` 的代码锚点与 `status` 非 active 的 link 不在此重复（它们已被状态字段分类）；已删除需求但关系仍留在新版会出现在 new 行，不会产生 suspect。`danglingRelations` 不计入 summary/totalChanges；纯 dangling 的差异不会自动生成候选。
- 这只是对“快照内部显式记录端点缺失”的确定性诊断，不是完整性或影响结论；`status` 非 active/linked 的关系被故意排除，不推断其有效性。

### 4.6 `suspectCandidates`

顶层字段：

| 字段 | 值 |
|---|---|
| `rulesVersion` | `"traceweave.suspect-rules/v1"` |
| `status` | `"machine-candidates-unconfirmed"` |
| `note` | `"仅基于两个已导入快照中的显式关系和保守字段变更规则；不是 invalid、不是缺陷结论、不写回来源"` |
| `triggerFields` | `["title","text"]`（仅实质字段） |
| `rules` | 规则目录（见 5 节），固定顺序 `hierarchy-link-endpoint-substantive-change`、`code-location-requirement-substantive-change` |
| `coverage` | `{"onlyExplicitRelationsInBothSnapshots": true, "completeImpactSet": false, "hierarchyLinksAnalyzed": bool, "codeLocationsAnalyzed": true, "danglingRelationsReportedSeparately": true, "note": "..."}`；`hierarchyLinksAnalyzed` 仅在两快照都有 overlay 时为 true |
| `items` | 候选数组，见下 |

候选条目两种形态：

```json
{
  "id": "suspect-0001",
  "relationKind": "hierarchy-link",
  "relationKey": "[\"SSY-HLR-001\",\"SSY-LLR-001\",\"refines\"]",
  "ruleId": "hierarchy-link-endpoint-substantive-change",
  "upstreamId": "SSY-HLR-001", "downstreamId": "SSY-LLR-001",
  "relation": "refines", "direction": "upstream-to-downstream",
  "triggers": [
    {"side": "upstream", "changedArtifactId": "SSY-HLR-001", "changedFields": ["text"]},
    {"side": "downstream", "changedArtifactId": "SSY-LLR-001", "changedFields": ["title", "text"]}
  ],
  "status": "unconfirmed",
  "trigger": {"side": "upstream", "changedArtifactId": "SSY-HLR-001", "changedFields": ["text"]}
}
```

```json
{
  "id": "suspect-0002",
  "relationKind": "code-location",
  "relationKey": "[\"SSY-LLR-001\",\"src/adm_input.c\",\"adm_timestamp_is_fresh\",\"@satisfies\"]",
  "ruleId": "code-location-requirement-substantive-change",
  "requirementId": "SSY-LLR-001",
  "codeLocationRef": {"requirementId": "SSY-LLR-001", "file": "src/adm_input.c", "symbol": "adm_timestamp_is_fresh", "tag": "@satisfies"},
  "relation": "@satisfies",
  "direction": "requirement-to-code",
  "triggers": [{"side": "requirement", "changedArtifactId": "SSY-LLR-001", "changedFields": ["text"]}],
  "status": "unconfirmed",
  "trigger": {"side": "requirement", "changedArtifactId": "SSY-LLR-001", "changedFields": ["text"]}
}
```

- 层次候选字段：`upstreamId`、`downstreamId`、`relation`、`direction:"upstream-to-downstream"`；`triggers` **按 side 固定 upstream 在前、downstream 在后**；每项 `{"side":"upstream"|"downstream","changedArtifactId":<需求ID>,"changedFields":[...]}`，`changedFields` 仅为该需求 `changedFields` 中属于 `["title","text"]` 的子序列（按 title、text 顺序）——即使该需求 status 也变了，trigger 的 `changedFields` 仍只列实质字段。若两端都变，**同一关系只出一条候选**，`triggers` 有两个元素。
- 代码候选字段：`requirementId`、`codeLocationRef`（`requirementId/file/symbol/tag`）、`relation`（即 `tag` 标注类型）、`direction:"requirement-to-code"`；`triggers` 恒一项 `side:"requirement"`，指向被锚定且实质字段变化的需求。代码候选不包含 `upstreamId/downstreamId`。
- `trigger` 是兼容便捷字段，**恒等于 `triggers[0]`**；当两端都变化时它只含 upstream 一个触发，**权威完整列表是 `triggers`**，消费方应显示 `triggers` 全部项（可把 `trigger` 当第一条摘要）。
- `status` 单项恒 `"unconfirmed"`；`id` 只是按排序分配的展示序号 `suspect-0001`、`suspect-0002`…（4 位零填充，超过 9999 自然变宽），**不是跨版本稳定身份**；稳定身份是 `(relationKind, relationKey)`。
- `rulesVersion` 与 `status` 在 `suspectCandidates` 顶层；单独存一个 item 时应连同顶层规则版本一起保存。不提供/不输出 `invalid`、有效分数、human disposition。

## 5. 疑似候选的保守规则（`traceweave.suspect-rules/v1`）

仅当**同一显式关系 key 在旧、新快照都存在且可用**，且其引用的需求在两版都存在并被规则定义的实质字段变化时才生成候选：

| ruleId | relationKind | 资格 | 触发条件 | side |
|---|---|---|---|---|
| `hierarchy-link-endpoint-substantive-change` | `hierarchy-link` | 有向三元组 key 同在两版；两版 link `status == "active"`（缺省 active；任一侧非 active 则无候选） | 两端需求中任一在 `requirements.changed` 且 `changedFields∩{title,text}` 非空 | `upstream` / `downstream`；两端都改仍一条候选、两个 triggers |
| `code-location-requirement-substantive-change` | `code-location` | 四元组 key 同在两版；两版 anchor `status == "linked"`（缺省 linked；orphan/null/其他无候选） | 引用的 `requirementId` 在两版需求中存在且实质字段变化 | `requirement` |

明确**不触发**候选的情况（均有测试）：新增的 link/anchor（旧版无同 key，即使端点正文在同一次变更中改变）；被删除的 link/anchor；relation 类型/端点/file/symbol/tag 改名（旧 key removed、新 key added）；仅有 `status`（需求来源状态、link 或 anchor 状态）变化；仅有 `level` 变化；只有 `generatedAt`、`project.name`、`tool`、`sources`、`stats`、`issues`、`gaps`、`orphans`、`hierarchy.stats/index/traceGaps/levels/sources`、需求 `source.module/moduleVersion/objectId/modified/file/row`、link 行元数据、锚点行号/uid/signature/evidence 等元数据变化；新增/删除但无两版显式关系的孤立需求；dangling 诊断本身。**没有任何语义理解/相似度推断，也不声称覆盖未导入关系或快照外影响。**

`rules[]` 精确内容为：

```json
[
  {"id": "hierarchy-link-endpoint-substantive-change", "relationKind": "hierarchy-link",
   "triggerFields": ["title", "text"], "triggerSides": ["upstream", "downstream"],
   "condition": "same directed relation key (upstreamId, downstreamId, relation) present with status 'active' in both snapshots; the referenced upstream and/or downstream requirement exists in both snapshots and its title or text changed"},
  {"id": "code-location-requirement-substantive-change", "relationKind": "code-location",
   "triggerFields": ["title", "text"], "triggerSides": ["requirement"],
   "condition": "same code anchor key (requirementId, file, symbol, tag) present with status 'linked' in both snapshots; the referenced requirement exists in both snapshots and its title or text changed"}
]
```

`coverage.note`：`"仅分析两个已导入快照中均存在的显式关系；未导入的关系、未采集的层次和快照外影响不可见。候选不等同于完整影响集，需人工复核。"`

### 排序与确定性汇总

- requirements added/removed/changed：`id` 升序；links added/removed/changed：`(upstreamId, downstreamId, relation)` 升序；codeLocations added/removed/changed：`(requirementId, file, symbol, tag)` 升序；danglingRelations：`(snapshot old<new, relationKind hierarchy<code, key tuple)`；candidates：先全部 `hierarchy-link`（按三元组升序），再全部 `code-location`（按四元组升序），随后从 1 起分配 `id`。
- 输出仅依赖模型语义内容：输入数组中需求、链接、锚点、levels 任意重排；link 的 `id/linkId/sourceRow`、锚点 `uid` 与行号任意重排；不改变结果。仅 metadata 变时 diff 的 `old/new` 标签会反映快照标签（generatedAt/project），但所有变化列表为空、计数为 0、suspect 0。`old→new` 与 `new→old` 的 added/removed 互换、changed 的 old/new 值互换、totalChanges 与候选 items 相同（仅不可比 reason 中 old/new 字样随之互换）。
- 输入只读、输出全新对象；不依赖全局可变状态/时间/随机数/网络；同输入重复调用 dict 深度相等，JSON 可序列化且无 NaN/Infinity。stdlib-only，复杂度以哈希查找为主，O((n+m) log(n+m)) 排序。单元测试的 6000 需求/5999 链接/6000 锚点快速冒烟用例通过（本机非正式 benchmark）。

## 6. 真实 demo 的参考结果

用仓库两模型直接推导（无任何修改）的摘要：

| 输入 | requirements | links | codeLocations | dimensions.hierarchyLinks | warnings |
|---|---|---|---|---|---|
| extended vs extended | 0/0/0 | 0/0/0 | 0/0/0 | comparable | `[]` |
| base vs base | 0/0/0 | 0/0/0 | 0/0/0 | not-present（`reason: "neither snapshot has a hierarchy overlay"`） | `hierarchy-links-not-present` |
| base→extended | 新增 12（4 TOP + 8 HLR） | 不计（全 0） | 0/0/0 | not-comparable（`reason: "old snapshot has no hierarchy overlay"`） | `hierarchy-links-not-comparable`, `scope-mismatch` |

三者 `comparable` 均 true、`totalChanges` 分别为 0、0、12，`suspectCandidateCount` 均 0。extended 基线有 24 条需求（TOP 4、HLR 8、LLR 12）和 25 条层次链接（10 derives、15 refines），`codeLocations` 15（14 linked + 1 orphan），最初 `danglingRelations` 为空（孤儿已有 orphan 标记，不重复为 dangling）。示例：仅把 extended 的 `SSY-LLR-001.text` 改为新正文，`requirementsChanged=1`、`totalChanges=1`、`suspectCandidateCount=2`：一条 `SSY-HLR-001 --refines--> SSY-LLR-001` 的 `downstream` 触发 + 一条 `SSY-LLR-001/src/adm_input.c/adm_timestamp_is_fresh/@satisfies` 的 `requirement` 触发。仅改 `SSY-LLR-005.source.status` 为 Draft 时 `requirementsChanged=1`、`totalChanges=1`、候选 0。

复现：

```bash
PYTHONPATH=platform python3 -m traceweave_platform.diffing \
  hierarchy/build/demo/trace-model.extended.json hierarchy/build/demo/trace-model.extended.json \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["summary"])'
```

## 7. 非目标与已知边界

- 只做两快照派生比较；不导入、不验证快照来源/哈希、不合并多流、不做三方合并/重放/缓存/持久化。调用方需自己保留输入快照及其摘要与这一派生结果的绑定关系。
- 只经 `get`/只读索引读取映射，不修改嵌套输入；不保证对非 Mapping 的自定义对象或并发被其他线程修改的同一对象有快照隔离。
- 需求仅比较固定四个字段；自定义属性、富文本内部结构、module 顺序、评审状态以外的流程状态不在 v1；无从比较则按第 3 节报错或忽略，不猜。
- `hierarchy.links` 没有 qualifier 维度；若未来 schema 新增，应升级规则/schema 版本而不是静默并入旧 key。方向由 `upstreamId→downstreamId` 显式给定；对称关系类型仍按该有向 key 配对（两端任一变化都是候选），不做反向映射规范化。
- 代码锚点身份不含行号与签名：代码移动/重命名签名不产生 diff；file/symbol/tag/requirementId 任何变化都当作 anchor 被替换（removed+added），不会声称同一 anchor 修改。`codeLocations.status="orphan"` 等非 linked 锚点仍会报告集合/状态变化，但不产生候选；`danglingRelations` 仅诊断声称 active/linked 的缺失端点，不是缺陷列表。
- `status`/`level` 是报告字段而非候选触发条件；这是有意的保守规则，不表示这些变化“无关”。语义是否仍成立、链接是 valid 还是 invalid 由人工/未来工作流（R5 disposition）另存，不在此模块。
- 没有为每次 diff 嵌入规则外影响遍历、路径枚举、人工处置、UI 文本、机器门禁；不给候选打分/排序优先级。`id` 不是稳定身份（见 4.6）。
- 不构成 DO-330 工具鉴定、DO-178C/ISO 26262 等合格性声明或认证证据；demo 为合成演示数据，不构成适航批准或符合性依据。

## 8. 给后端 / 前端集成者的建议（契约设计；只读端点与 UI 展示已在 integration 落地，其余为后续 backlog）

> 集成状态：后端 `PlatformService.diff_evidence` 仅接受同项目两个 `ready` 证据版本并读取其 `trace-model.extended.json`；`404/409` 稳定映射见 `platform/README.md`。项目中心展示摘要、requirement changed 的 `changes[field].old/new` 与 `suspectCandidates`（未确认机器候选）的规则/触发字段，未实现页签式完整工作台、人工处置或写回；这些仍是 backlog。

**后端（platform-backend）**：

- 建议新增只读端点（命名可调整）：`GET /api/projects/{project_id}/evidence-revisions/{old_revision_id}/diff/{new_revision_id}`。加载两 revision 的 canonical 模型 JSON（base-only 用 `trace-model.json`，base+hierarchy 用 `trace-model.extended.json` 或经 API 组装为同 schema），直接 `return derive_baseline_diff(old_model, new_model)`；把结果视为**派生缓存/导出对象**，可按 `(project, old_digest, new_digest, diff_schema_version, suspect_rules_version)` 不可变寻址，不写回 evidence 表或来源。`old_revision` 和 `new_revision` 方向固定，不要自动交换；需要反向结果时再计算，不能用简单取反代替（reason/旧新标签等）。
- 导入常量：`from traceweave_platform.diffing import DiffError, derive_baseline_diff, SCHEMA_VERSION, SUSPECT_RULES_VERSION`。捕获 `DiffError` 映射 4xx（建议 code=`invalid_evidence_model` 或原样携带 `error.code`），不要返回部分 diff；输入模型不是合法 canonical 模型时 fail-closed。文件 I/O 用 `read_bytes`→`json.loads` 时不接受 NaN/Infinity（本 CLI 的 `parse_constant` 做法可复用/自定）。
- 返回体就是本 v1 object（不要再包一层改变字段名）；建议同时给 UI `old.digest`/`new.digest` 在你自己的响应外层包装，本模块不计算 digest。可让 `GET .../diff/{new}` 省略旧默认上一 revision，但保持 diff 函数纯函数。
- 若为演示预计算基线：只能说明“由哪两版 canonical 模型推导”，不要把候选存成人类确认状态；候选状态只有未确认。

**前端（platform-ui）**：

- R2 基线差异工作台：两个快照选择器 → 端点 → 顶部摘要用 `summary` 计数（新增/删除/修改；链接新增/删除/类型/端点变化；代码锚点）；页签 `requirements` / `links` / `codeLocations` / `suspectCandidates`（+ 可选 `danglingRelations` 独立诊断栏）。修改行并排显示 `changes[field].old/new` 与 `changedFields`；added/removed 行用条目投影。不要自行将 relation/file/symbol 改名重算为 changed——契约是 removed+added。
- 空差异时仍显示 `old.scope/new.scope`、`dimensions`、`notComparable`、`warnings`：base-only 两侧会显示“层次链接未导入（not-present），0 不代表无链接”；一侧无 overlay 时禁用链接页签并显示 reason，不要显示“0 条链接”。scope-mismatch 时在需求页签提示新增/删除高层需求可能来自导入范围。`comparable` 为 true 不等于所有维度可比。
- R3 在差异行/侧栏显示“机器候选未确认”：每项用 `relationKind/relationKey/ruleId/status:"unconfirmed"`、端点和 `triggers` 全部触发字段（`trigger` 仅第一条摘要），不要显示成 `invalid`、缺陷、验证失败、批准/拒绝或“影响范围已证明”；文案用“待复核候选（仅基于已导入的显式关系）”。规则版本显示 `rulesVersion`。新增/删除的边不是候选；`danglingRelations` 单独标“端点缺失诊断”，不要混入候选计数。不要提供在本模块/本端点写回 DOORS/代码或覆盖候选为 confirmed 的操作；未来人工处置必须在独立记录层。
- 只把 `summary.totalChanges` 当变化总数；`suspectCandidateCount` 与 dangling 不是变化数。`id` 只用于列表 key 的稳定排序，不要持久化为跨 revision 身份；用 `relationKind + relationKey`。
- 没有 `__init__.py` 的 branch 在工作区以 `PYTHONPATH=platform` 运行测试/CLI；等 platform-backend 的 `__init__.py` 合并后按普通包导入即可，本模块无需改动。

## 9. 变更与测试

- 文件所有权：仅 `platform/traceweave_platform/diffing.py`、`platform/tests/test_diffing.py`、`platform/docs/DIFFING.md`。不修改 `__init__.py`、后端、前端、引擎、样例或调研文档。
- 测试：`PYTHONPATH=platform python3 -m unittest discover -s platform/tests -p 'test_diffing.py' -v`（或直接 `PYTHONPATH=platform python3 platform/tests/test_diffing.py`）。62 个 stdlib unittest 用例/断言组覆盖真实 demo 恒等/基线差异/scope 不可比、字段与类型、CRLF、链接/锚点 key 与状态、候选保守规则/双侧触发/metadata/status/level 不触发、dangling、顺序无关、对称性、无输入变更、校验错误、CLI、6000 条规模冒烟。测试只使用仓库 demo 的 deep copy 与内存最小模型，不写工作树文件（CLI 用临时目录）。
- 规则/契约版本独立：diff 输出形 `traceweave.baseline-diff/v1`；候选规则 `traceweave.suspect-rules/v1`。如改变 key 语义、归一化、筛选资格或输出字段，升级相应版本并在文档/金样测试中记录。
