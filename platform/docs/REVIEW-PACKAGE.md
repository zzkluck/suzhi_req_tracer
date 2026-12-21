# 可复现审阅质量包（R6 / `traceweave.review-package/v1`）

> 状态：已实现。核心纯函数位于 `platform/traceweave_platform/review_package.py`（仅 Python 标准库）；服务层按需编排、只读生成；项目中心「审阅与交付」提供下载链接与可选对比基线。对应调研报告 R6「可复现审阅质量包」。

## 1. 它是什么，不是什么

**是**：项目中心对同一项目内**已就绪（`ready`）**证据版本生成一份只读、离线、确定性、可校验的 ZIP 审阅材料。评审专家可在不连内网的情况下带走模型（脱敏后）、追踪矩阵 CSV、自包含 HTML 摘要、原始/包内指纹、可选基线差异与可选审计投影，并用 `SHA256SUMS.txt` / `manifest.json` 独立复核字节完整性。

**不是**：

- 不是认证证书、适航/合规符合性报告、审批、签批、电子签名或质量结论；
- 不是来源真实性、发布者身份或可信时间戳的证明：`SHA-256` 只校验包内字节一致，包**未数字签名**；如需信任来源，请通过受控渠道核对包指纹；
- 不是写回、同步或重新激活：生成/下载不修改 `active` 指针、需求快照、审计日志、证据制品或索引，不持久化包缓存；
- 不把覆盖指标包装成「验证覆盖率」：`coveragePct` 仅表示存在有效代码锚点的需求比例，**不等于**需求已验证、测试通过或适航/合规；
- 不包含完整源代码正文：默认移除 `trace-model*.json` 的 `codeContents`；但**保留需求标题/正文/状态/模块、代码位置元数据**，可选差异包含需求旧/新正文。这些仍是审阅所需数据，分享范围请按数据分类要求处置。

## 2. 用户入口

### 2.1 HTTP API（只读）

```http
GET /api/projects/{pid}/evidence-revisions/{eid}/review-package
GET /api/projects/{pid}/evidence-revisions/{eid}/review-package?compareTo={old_ev_id}
```

- 成功：`200`，`Content-Type: application/zip`，`Cache-Control: no-store`，沿用 `X-Content-Type-Options: nosniff` / `Referrer-Policy: no-referrer` / `X-Frame-Options: DENY` / `Permissions-Policy` 等安全响应头，无 CORS 头。
- `Content-Disposition: attachment; filename="TraceWeave-review-<safe-short-project>-<eid>.zip"`。文件名为纯 ASCII 安全字符；项目名只保留 ASCII 字母数字并压缩为 `[a-z0-9-]`、最多 32 字符，纯中文/空名回退为 `project`；ID 中其它字符替换为 `-`。响应头不含非 ASCII、CR/LF 或引号。
- 当前 `eid` 必须属于 URL 的 `pid` 且状态为 `ready`，否则：
  - 项目不存在 / 当前证据不存在或跨项目：`404 NOT_FOUND`（JSON 错误信封，响应不泄漏跨项目存在性）；
  - 当前证据 `queued|building|failed`：`409 CONFLICT`，`details.status` 为实际状态。
- 可选 `compareTo`：
  - 省略/空 query：只生成当前版本包，**不含** `baseline-diff.json` 与 `manifest.compareTo`；
  - 给出同项目另一个 `ready` 证据：旧侧 = `compareTo`（基线），新侧 = 当前 `eid`；附 `baseline-diff.json`（`traceweave.baseline-diff/v1` 原样输出）与 `manifest.compareTo`。允许 `compareTo == eid`（零差异，合法）；
  - `compareTo` 未知/跨项目/空或含控制字符：`404 NOT_FOUND`（未知/跨项目）或 `400 VALIDATION_ERROR`（非法值）；`compareTo` 非 `ready`：`409 CONFLICT`，`details.side="compareTo"`、`details.status`、`details.evidenceRevisionId`。
- 查询参数白名单仅 `compareTo`：其它参数（如 `download=1`、`foo=bar`）、重复 `compareTo`、空白/超长（>128）值返回 `400 VALIDATION_ERROR`，错误仍是统一 JSON 信封。仅支持 `GET`（`POST` 无写路由，`PUT/PATCH/DELETE/OPTIONS` 按原有约定 405）。
- 只读无副作用：不写审计、不改变 active/快照/制品，不缓存；同一输入重复请求**同字节**。
- 生成时若证据制品缺失/损坏：`409 CONFLICT`（`details.reason` 为 `artifact-missing` / `artifact-invalid`，`details.artifact` 为文件名）；diff 结构错误：`409 CONFLICT`（`details.reason`、`details.path`）；未预期内部异常：`500 INTERNAL_ERROR` 通用中文信封，日志记录，响应不包含堆栈或绝对路径。
- 当前未提供独立的 `GET .../review-package/manifest` JSON 便利端点；清单在 ZIP 的 `manifest.json` 中（可用 Python `zipfile` 读取，无需落盘）。

### 2.2 项目中心 UI（「审阅与交付」）

位于每个证据版本卡片底部（步骤 03「生成并激活证据模型」的版本列表内）：

- 每个 `ready` 版本有「审阅与交付」块和可点击/键盘聚焦的 `<a download>` **「下载审阅质量包 ZIP」**，指向上面端点（未选基线时无查询串）；浏览器普通 GET 直接下载，不由 JS 拉取大二进制；
- 提示文字明示：只读分析证据包；默认移除源代码正文（`codeContents`）；非认证、未签批、非电子签名、不写回；包含脱敏模型、追踪矩阵 CSV、自包含离线摘要 HTML、`SHA256SUMS.txt`，可选附加 `baseline-diff.json`（含需求旧/新正文）；
- 当前项目有 ≥2 个 `ready` 证据时，每个就绪卡出现「对比基线版本（可选）」下拉：首项「不对比（仅当前版本）」，其余选项为**其它**就绪版本（排除自身），每张卡的选择相互独立；选择后该卡下载链接变为 `?compareTo=<编码后的旧版本 id>` 并更新提示，改回「不对比」则恢复无查询串。未选择不产生差异；
- 非 `ready`（`queued` / `building` / `failed`）证据卡只显示**禁用**的「下载审阅质量包 ZIP」按钮（`disabled`、无 href、无下拉），并说明只有 ready 可生成；
- 普通下载若失败，浏览器会导航到 JSON 错误页（前端不做 fetch/预检）；按钮仅对 ready 渲染，正常使用不会触发 409。

## 3. 包结构（schemaVersion `traceweave.review-package/v1`）

所有 ZIP 条目名按字典序排列，固定时间戳 `1980-01-01 00:00:00`、Unix 权限 `0644`（`create_system=3`）、DEFLATE 压缩级别 9；无目录条目、无机器路径、不写源目录。

| 条目 | 角色 role | 必需 | 说明 |
| --- | --- | --- | --- |
| `manifest.json` | manifest（信封） | 是 | 机器可读清单；不嵌入自己的摘要，由 `SHA256SUMS.txt` 覆盖 |
| `SHA256SUMS.txt` | checksum-manifest（信封） | 是 | 除自身外所有文件（包括 `manifest.json`）按路径排序的 `"<64位hex>  <相对路径>\n"` |
| `trace-model.json` | `canonical-base-model` | 是 | base canonical `traceweave/v1` 模型，`codeContents` 置为 `{}` |
| `trace-model.extended.json` | `extended-model-with-hierarchy` | 是 | base + `hierarchy` overlay，`codeContents` 置为 `{}` |
| `hierarchy-overlay.json` | `hierarchy-overlay` | 是 | overlay；通常无 `codeContents` 时语义原样（仅规范化 JSON 输出）；若含则同样清除 |
| `traceability-matrix.csv` | `traceability-matrix` | 是 | UTF-8 BOM、RFC 4180、防公式注入矩阵 |
| `summary.html` | `human-readable-summary` | 是 | 自包含离线静态摘要（见 §5） |
| `README.txt` | `readme` | 是 | 包内说明、校验命令、脱敏与边界声明 |
| `audit-log.json` | `audit-log-export-optional` | 条件 | 服务层总传入最近最多 200 条审计投影（可为空事件列表）；直接调用 builder 传 `audit_events=None` 则不含 |
| `baseline-diff.json` | `baseline-diff-optional` | 条件 | 仅 `compareTo` 给出时；`derive_baseline_diff(old, new)` 的完整 v1 结果，原样 JSON |

### 3.1 `manifest.json` 字段

```json
{
  "schemaVersion": "traceweave.review-package/v1",
  "packageType": "traceweave.review-package",
  "packageVersion": "1.0.0",
  "formatVersion": 1,
  "readOnly": true,
  "readOnlyAnalysis": true,
  "certified": false,
  "signed": false,
  "approval": false,
  "eSign": false,
  "notice": "只读分析证据包：非认证、非适航符合性报告、未签批、非电子签名……",
  "noticeEn": "READ-ONLY ANALYSIS EVIDENCE - NOT CERTIFIED …",
  "project": {"id": "prj_…", "name": "…", "description": "…", "baseline": "…"},
  "evidence": {"id": "ev_…", "status": "ready", "isActive": true, "sourceRevisionId": "src_…", "requirementSnapshotId": "req_…", "sourceLabel": "…", "requirementLabel": "…", "generatedAt": "模型 generatedAt 或 null", "createdAt": "…", "updatedAt": "…"},
  "scope": {"source": {"preset": "…", "cmakeVersion": "…", "generator": "…", "buildType": "…", "displayName": "…", "filename": "…", "sha256": "…", "sizeBytes": 0, "summary": {}}, "requirementSnapshot": {"id": "…", "label": "…", "baseline": "…", "status": "…", "counts": {}, "files": []}, "modelSchemaVersion": "traceweave/v1", "extendedSchemaVersion": "traceweave/v1", "hierarchySchemaVersion": "traceweave.hierarchy/v1", "hasHierarchy": true, "demo": false},
  "codeContentsOmitted": true,
  "redaction": {"codeContents": {"mode": "omitted", "replacement": "{}", "fieldsRemoved": 2, "entriesRemoved": 20, "entriesRemovedByModel": {}, "sourceTextIncluded": false}, "requirementTextIncluded": true, "baselineDiffContainsRequirementText": false, "auditLogIncluded": true},
  "originalArtifactDigests": {"base": "sha256", "extended": "sha256", "hierarchy": "sha256"},
  "packagedArtifactDigests": {"base": "sha256", "extended": "sha256", "hierarchy": "sha256"},
  "origins": {"algorithm": "SHA256", "meaning": "byte-integrity-only; not an origin signature or trusted timestamp", "artifacts": [{"name": "trace-model.json", "artifactKey": "base", "originalSha256": "…", "originalSizeBytes": 1, "packagedSha256": "…", "packagedSizeBytes": 1, "codeContentsEntriesRemoved": 10, "codeContentsOmitted": true}]},
  "contents": [{"path": "…", "role": "…", "description": "…", "mediaType": "…", "sha256": "…", "sizeBytes": 0}],
  "files": ["README.txt", "SHA256SUMS.txt", "manifest.json", "…"],
  "contentSummary": {"fileCount": 10, "payloadFileCount": 7, "envelopeFiles": ["manifest.json", "SHA256SUMS.txt"], "matrixRowCount": 24, "auditLogIncluded": true, "baselineDiffIncluded": false, "optionalFiles": ["audit-log.json"]},
  "statistics": {"matrixRows": 24, "requirementsByLevel": {"HLR": 8, "LLR": 12, "TOP": 4}, "codeLocations": 15, "gaps": 2, "orphans": 1, "issues": 1, "traceGaps": 1, "codeContentFieldsRemoved": 2, "codeContentEntriesRemovedTotal": 20, "codeContentEntriesRemovedByModel": {}, "sourceCodeTextIncluded": false, "requirementTextIncluded": true, "auditEvents": 3, "baselineDiffIncluded": false},
  "baseModelStats": {}, "hierarchyStats": {}, "auditLog": {"included": true, "path": "audit-log.json", "eventCount": 3, "sourceEventCount": 3, "maxEvents": 200, "truncated": false, "order": "newest-first"},
  "compareTo": {"baselineEvidenceRevisionId": "ev_old", "currentEvidenceRevisionId": "ev_new", "baselineStatus": "ready", "schemaVersion": "traceweave.baseline-diff/v1", "summary": {}, "suspectCandidateCount": 0, "containsRequirementText": true, "containsSourceCode": false, "artifact": "baseline-diff.json"},
  "checksumManifest": {"path": "SHA256SUMS.txt", "algorithm": "SHA256", "selfExcluded": true, "includesManifest": true, "sorted": true},
  "selfDigest": {"path": "manifest.json", "embeddedInManifest": false, "coveredBy": "SHA256SUMS.txt"},
  "limitations": ["…"]
}
```

说明：

- `contents[]` 只列数据文件（不含信封 `manifest.json`/`SHA256SUMS.txt`），每项含 `sha256`、`sizeBytes` 可逐项复算；`files[]` 是包内完整文件列表；`contentSummary.fileCount == len(files)`、`payloadFileCount == len(contents)`。
- `statistics` 计数可由包内数据复算：`matrixRows` 等于 CSV 数据行数；`requirementsByLevel` 等于 CSV 按 Level 分组计数；`codeLocations/gaps/orphans/issues/traceGaps` 等于对应 canonical 模型数组长度；`codeContentEntriesRemovedTotal` 等于原始模型要移除的 `codeContents` 键总数（base+extended+overlay）；`auditEvents` 等于 `audit-log.json.eventCount`（仅 included 时）。
- `originalArtifactDigests` 是**原始证据制品文件原始字节**的 SHA-256（脱敏前），`packagedArtifactDigests` 是包内脱敏后文件字节的 SHA-256；二者都记录但不把原始源码正文装进包。`origins.artifacts` 提供逐模型细节。
- `compareTo` 仅在有 `compareTo` 时出现；此时 `contentSummary.baselineDiffIncluded=true`、`redaction.baselineDiffContainsRequirementText=true`。`auditLog` 始终存在，`included` 表示是否附带文件。
- `limitations[]` 固定列出只读/非认证/非签名/覆盖不等于验证/脱敏边界/可选差异与审计限制/无 now 与绝对路径/确定性说明。

### 3.2 脱敏与 `codeContents`

- 实现：`omit_code_contents(model)` 深拷贝并递归把任何名为 `codeContents` 的值替换为 `{}`（统计移除字段数与文件条目数；输入不修改）。base/extended 顶层必有；overlay 通常没有。`trace-model*.json` 其余顶层键集合不变，`requirements`、`codeLocations`、`gaps`、`orphans`、`issues`、`stats`、`sources`（路径/哈希元数据）保留。
- 包内任一文件（含 `summary.html`、CSV、README、manifest、audit、diff）都不应含原始 `codeContents` 源码正文；回归测试用带唯一秘密 token 的源码验证所有条目。注意 `trace-model.sources.codeFiles` 中的相对源文件路径、SHA-256、`codeLocations` 的 `symbol` / `signature` / `evidence`（如 `@satisfies SSY-LLR-001`）及需求正文仍在，这是审阅所需的元数据而不是完整源码正文。
- **可选 `baseline-diff.json` 明确包含需求 `title` / `text` 的旧/新值**（否则无法审阅字段变化），还可能含文件相对路径、符号、标注 tag 等；不包含 `codeContents`。若未指定 `compareTo`，不生成该文件。
- 审计日志：`audit-log.json` 取最新在前的前 200 条（服务层取最近 200，再传给 builder；builder 再按 `AUDIT_MAX_EVENTS=200` 截断），仅投影 `id/ts/actor/action/detail` 五字段；`detail` 递归限深 4、列表/键数最多 50、字符串最多 400 字符（截断加 `…`），含目录/绝对路径特征的字符串替换为 `[redacted-path]`，机器证据目录绝对路径整体脱敏。`actor` 只是本地标签，不是身份认证；审计是本地 SQLite 追加式日志的可选投影，不是外部防篡改存证，可能截断。
- 本包不做凭据/密钥扫描、不判断需求正文或代码标识符是否敏感、不加密 ZIP；需求正文/代码位置元数据本身就是审阅材料。分享前请按你方数据分类、访问控制与保留策略处置。

## 4. 追踪矩阵 CSV

`traceability-matrix.csv` 为 UTF-8 **带 BOM**（文件头 `EF BB BF`），`csv.writer` RFC 4180 风格（CRLF 行结束、逗号分隔、字段内双引号加倍，含换行的文本字段用引号包裹）。列固定为：

`Level,RequirementID,Title,Status,Module,Baseline,CodeAnchorCount,OrphanRefs,Text`

- 需求来源：优先 `trace-model.extended.json` 的 `hierarchy.requirements`（含 TOP/HLR/LLR 三层）；若 hierarchy 缺失或 requirements 为空/非法，则回退 base 模型的 `requirements`，此时所有行的 Level 视为 `LLR`（与 diffing v1 的 base-only 约定一致）。
- 行顺序确定：固定层级顺序 **TOP → HLR → LLR → 其它层（按层名 Unicode 码点排序）**，同层按 `RequirementID` 排序，重复/缺失 ID 保持原序号稳定。
- 列取值：`Title`/`Text` 取需求字段；`Status` 优先需求顶层 `status`，否则 `source.status`；`Module` 优先 `source.module`；`Baseline` 取模型 `project.baseline`（缺失为空）；`CodeAnchorCount` 为该需求 ID 在 base `codeLocations` 中的锚点条数（含 `status=orphan` 的显式锚点，列的是元数据不求源码）；`OrphanRefs` 为该需求 ID 在 base `orphans` 中的条数。
- **公式注入防护**：任何数据单元格若首字符（或前导空白后首字符）属于 `= + - @ TAB CR LF`，在值前加英文单引号 `'`（如 `=HYPERLINK(...)` → `'=HYPERLINK(...)`、`@SUM(...)` → `'@SUM(...)`、`-Approved` → `'-Approved`）。CSV 读取器解析后仍保留原始文本（前缀单引号可见）；表头不加工。空白/普通文本/负号数字按同一规则防护（宁可保守）。
- 矩阵行数等于 `manifest.statistics.matrixRows` 与 `manifest.contentSummary.matrixRowCount`，可由 CSV 复算；每层计数与 `manifest.statistics.requirementsByLevel` 一致。

## 5. `summary.html` 离线静态报告

- 一个自包含 HTML 文件，**唯一**内联 `<style>`（系统字体、无外部字体/CSS/JS/图片/CDN），无 `<script>`、无 `<link>`、无 `src`/`href` 等资源引用；`<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">`；无 `url(...)`/`@import`/外部 http(s) 链接。
- 所有动态文本（项目名、项目 ID、描述、证据/源码/需求快照 ID、基线、标签、需求标题/正文、缺口/孤立条目、元数据、文件名、摘要、差异计数等）都经 `html.escape(..., quote=True)` 转义；文本/属性上下文均安全。回归测试用 `<script>`、`<img onerror=...>`、`<svg onload=...>`、`<iframe src=javascript:...>` 注入项目名/描述/ID/需求/缺口验证不会产生可执行标签/事件属性，只会看到转义文本。
- 内容区：页首「TraceWeave 审阅证据包」及水印/徽标「只读分析证据 · 非适航符合性报告 · 未签批 · 非电子签名 · 未批准」；边界声明中英文；项目/基线与证据身份；覆盖指标卡（标注覆盖口径、不等于验证/测试/适航）；三层统计表（hierarchy 存在时；缺省时说明仅 base LLR 不可给三层）；缺口/孤立引用/追溯缺口/问题摘要（各列前 200 条，计数全量）；有 compareTo 时显示基线对比卡（旧/新 ID、总变化、修改需求、增删需求、未确认机器候选数）；矩阵行数与源/快照范围元数据；原始→包内制品指纹表、脱敏说明与包内文件清单；限制列表；页脚。
- 摘要不重复需求正文（见模型/CSV）；固定模板文字含「不等同于验证」「非认证」等；不引用当前时间/打包机器时间，模型 `generatedAt` 若存在则展示，否则显示未提供。

## 6. 确定性、只读与校验

### 6.1 确定性

- 相同输入（项目/证据公开视图、三份原始制品字节、审计事件序列、可选对比旧制品/旧证据视图）→ **相同 ZIP 字节**：JSON 以 `sort_keys=True, ensure_ascii=False, indent=2` + 换行输出；ZIP 条目排序、固定 1980 时间戳与固定权限、固定压缩级别；不含 `now`/随机数/机器路径；`generatedAt` 仅取模型原值。
- 证据目录换到另一机器路径但文件字节相同，输出字节相同（回归测试验证）。
- 注意：审计事件是输入的一部分（服务层从可变审计表读最近 200 条）；新增审计后同一证据的包字节会变化。`compareTo` 旧目录/旧证据 ID 也是输入；重复 GET 在状态不变时字节相同。

### 6.2 只读（无副作用）

- `build_review_package` 只在内存中运行，读取 `evidence_dir` 三文件与可选旧 `trace-model.extended.json`，不写文件、不删文件、不改输入对象；
- `PlatformService.review_package(pid, eid, compare_to=None) -> (zip_bytes, filename)` 只读 SQLite 的 project/evidence/source/snapshot/audit 最近 200 行，不调用 `_audit`、不更新 active、不缓存包；测试验证 GET 前后详情、审计、制品字节、目录文件集完全一致，且 `compareTo` 选择/重复下载不改 active/审计。

### 6.3 独立校验

1. 解压后在包根运行：
   - Linux：`sha256sum -c SHA256SUMS.txt`
   - macOS：`shasum -a 256 -c SHA256SUMS.txt`
   - Windows PowerShell：`Get-FileHash -Algorithm SHA256 .\trace-model.json` 后与 `SHA256SUMS.txt`/`manifest.json` 比较。
2. `SHA256SUMS.txt` 每行 `64位小写hex + 两个空格 + 相对路径`，路径排序、无重复、覆盖除自身外全部文件（含 `manifest.json`）；`manifest.json` 不嵌入自己的摘要（否则自引用不可能），由 `SHA256SUMS.txt` 覆盖。
3. `manifest.json.contents[]` 每项 `sha256`/`sizeBytes` 与实际文件复算；`packagedArtifactDigests` 与包内三模型复算一致；`originalArtifactDigests` 记录脱敏前原始值（不与包内文件相等是预期，因为已移除 `codeContents`）；`statistics` 计数与 CSV/模型/audit 一致。
4. 任改一个文件（含 manifest 或 SHA256SUMS）校验失败；测试中篡改 `summary.html`、篡改模型后重算 SHA256SUMS、伪造 `certified: true` 并重算 SHA256SUMS、篡改 SHA256SUMS 本身、删文件等均被拒绝（`checksum-mismatch`/`manifest-content`/`manifest-flags`/`missing-entry` 等稳定 code）。
5. 内置独立校验器（只读、stdlib）：

```bash
PYTHONPATH=platform python3 -m traceweave_platform.review_package --verify sample-review-package.zip
# Python: from traceweave_platform.review_package import verify_review_package
#         result = verify_review_package(zip_bytes)  # -> {"ok": True, "schemaVersion", "files", "manifest", ...}
```

`verify_review_package` 检查 ZIP 条目安全（拒绝 `../`、绝对路径、子目录、反斜杠、重复、未排序、未知/缺失条目，CRC/读取损坏）、`SHA256SUMS.txt` 格式与覆盖、清单内容/大小/标志（只读/未认证/未签名/未批准/脱敏）以及包内模型无非空 `codeContents`；失败抛 `ReviewPackageError(code, message, artifact?)`。它**只**验证包内字节完整性与策略标志，不验证来源真实性、签名或结论正确性。

## 7. 公开 Python API

```python
from traceweave_platform.review_package import (
    SCHEMA_VERSION, ReviewPackageError, build_review_package, verify_review_package,
    omit_code_contents, traceability_matrix_csv, review_package_filename,
)

zip_bytes, manifest = build_review_package(
    project={...},              # 公开形状：id,name,description
    evidence={...},             # 公开 EvidenceRevision 形状，可带 sourceMetadata / requirementSnapshot
    evidence_dir=Path(...),     # 包含 trace-model.json / trace-model.extended.json / hierarchy-overlay.json
    audit_events=None,          # None=不附审计；[]=附带空 audit-log.json；列表=有界投影
    compare_to=None,            # None 或 {"evidence": 旧公开视图, "evidence_dir": 旧证据制品目录}
    diff_engine=derive_baseline_diff,  # 可注入（测试用）；默认 diffing.derive_baseline_diff
)
```

- 返回 `(zip_bytes: bytes, manifest: dict)`；纯标准库、无第三方依赖，不依赖 SQLite/HTTP/前端；`project`/`evidence` 只读取明确白名单字段，不把任意额外字段拷入 manifest。
- `compare_to` 存在时 diff 引擎收到**原始（未脱敏）canonical extended 模型**（`old=compare_to`, `new=当前`），输出原样写入 `baseline-diff.json`；其 v1 输出不投影 `codeContents`。`DiffError` 由调用方（service）映射为 409；builder 对缺失/非法制品抛 `ReviewPackageError`（`artifact-missing`/`artifact-invalid`），旧目录缺失同样。
- 服务层集成：`PlatformService.review_package(pid, eid, compare_to=None)`；server 路由 `_handle_api_get` 负责 query 白名单校验与 `application/zip`/`Content-Disposition` 响应；所有错误沿用 `PlatformError` 信封。未改动冻结 `engine/`/`hierarchy/`/`project_import/`/`rc` 归档或其他组件。

## 8. 样例包与复现

- `platform/docs/sample-review-package.zip`（合成 ADM 演示数据，54,792 bytes）：
  - SHA-256 `75c78f808dfab91e59e191dd04b5358e6cef9a1772db4cc3b3a79abffa1940e6`（连续生成两次一致；`verify_review_package` 与 CLI 均 `ok:true`）；
  - 10 个条目：`README.txt`、`SHA256SUMS.txt`、`audit-log.json`、`baseline-diff.json`、`hierarchy-overlay.json`、`manifest.json`、`summary.html`、`trace-model.extended.json`、`trace-model.json`、`traceability-matrix.csv`；
  - 由 `PYTHONPATH=platform python3 platform/docs/generate_sample_review_package.py` 从仓库冻结的合成演示模型 `engine/build/demo/trace-model.json` + `hierarchy/build/demo/trace-model.extended.json` 及一份仅用于演示差异的合成旧版副本确定性再生；含 24 行三层矩阵、合成审计 3 条示例事件、旧→新基线差异；`codeContents` 已置空，原始 demo 源码正文不在包内。
- 样例仅用于展示格式与边界；不是真实客户/适航数据，不构成认证或适航依据。

## 9. 测试与验收记录

```bash
PYTHONPATH=platform python3 -m unittest discover -s platform/tests -t platform -v
PYTHONPATH=platform python3 platform/tests/ingestion/test_ingestion.py
node platform/console/tests/ui_check.mjs
```

- 合并安全加固 main（`89cc812`）后的 `platform/tests`：**154 tests OK** = 原平台 96 + 安全审计 34 + R6 新增 `test_review_package.py` **24**（18 个纯函数/builder/verifier 测试 + 6 个 HTTP API/只读/错误测试；具体覆盖：条目/角色/标志、独立 SHA 校验与篡改、确定性、无 now/路径、codeContents 脱敏与原摘要、CSV BOM/列/排序/回退/公式注入/RFC4180、HTML 转义与离线、README 声明、可选审计截断/脱敏、可选 diff 与方向/自比较/引擎注入、缺失/损坏稳定错误、ZIP 不安全条目、文件名 ASCII 安全、API 头/只读/compareTo/错误/损坏 409/意外 500 通用/中文项目名回退）。
- 真实 ingestion 目录测试 **32 tests OK**（原有，未改）。
- 浏览器 UI 检查 **135/135 PASS**（原 117 + 18 项审阅与交付新增：单版本链接/提示/无非 ready 选择器、mock ZIP `attachment`+PK、双版本选择器排除自身/可选/默认不对比、切换基线更新 `href` 编码 `compareTo` 且仅影响当前卡、反向选择、恢复不对比、读取不改 active/审计、failed 卡片禁用按钮无 href、就绪版本仍可用；浏览器 console 非预期错误 0、pageerror 0、外部请求 0）。截图与报告在 `platform/console/tests/artifacts/`，1280 预览 `platform/docs/preview-console-project-ready.png` 已更新。
- 样例包两次构建哈希一致；独立校验器复算示例通过（见 §8）。

## 10. 已知限制与未做（残余）

- **不签名/不认证**：包内没有数字签名、可信时间戳、证书链或来源证明；`manifest`/`SHA256SUMS` 只能证明包内字节自洽，攻击者可重做整套哈希；信任来源需外部受控渠道核对指纹/保管链。包页头/README/HTML 明确写「只读分析证据 · 非认证 · 非适航符合性报告 · 未签批 · 非电子签名」。
- **无身份/RBAC**：沿用 Phase1 本地单用户模型，任何能访问本地服务的人都能下载同一项目 ready 证据的包（按项目 ID 归属检查）；`actor` 非认证，审计投影不是不可抵赖记录。
- **只包含当前证据版本范围**：未实现 R4 保存视图过滤、R5 人工评论/处置/签批、test/GTest 域独立列、多包批量导出或配置 profile；`compareTo` 仅 A/B 单基线；包不可配置为“含完整源码”（本版本有意始终移除 `codeContents`）。
- **不是包缓存/持久归档**：每次按需生成，不落盘/不记录“谁在何时下载”；管理员停服冷备仍依赖数据目录；如需归档请自行保存 ZIP 与指纹/保管链。
- **可选审计有界**：只取最近 200 条、字段截断、无分页/全量导出；`audit-log.json` 本身也是被 `SHA256SUMS` 覆盖的只读投影，但本地 SQLite 审计仍可被机器管理员在库层旁路（仅 trigger 阻止常规 UPDATE/DELETE）。
- **大小/性能**：manifest/SHA 全量内存构建，ZIP 单份 `writestr`；面向 Phase1 本地规模（真实 ADM 约 50KB 包），未做超大模型/大量审计流式处理、分卷、加密、压缩字典调优或配额；极大模型/矩阵可能耗费内存/CPU。
- **不扫凭据/不替代数据分级**：只移除 `codeContents`；需求正文、状态、模块、代码路径/符号/签名/行号、可选差异正文、可选审计 actor/detail 仍可能敏感；包内 `sources`/`hierarchy.sources` 包含原模型自带的相对来源路径（如演示 `../../engine/...`）与哈希，不含本次生成的 doc/data-dir 绝对路径或 now；使用方需自行验证来源路径语义。
- **HTML/CSV 边界**：HTML 自包含纯静态、无 JS，不提供交互筛选/可访问性完整 WCAG 审计；CSV 公式防护是保守前缀单引号，仍应使用支持 UTF-8 的表格工具并核实显示；CSV 不是回写格式。
- **UI 错误呈现**：下载是原生 `<a>` GET，若服务端在点击后返回 409/404/500，浏览器展示 JSON 错误页而非页内横幅；UI 只对 ready 显示可用链接，未做前端预检/重试弹窗；同版本自比较允许但 UI 下拉排除自身（通过 API 可传同 ID 得零差异）。
