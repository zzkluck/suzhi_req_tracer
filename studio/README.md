# SSY TraceWeave 溯织 · Quiet Precision 旗舰离线工作台（r8 · 平台自管理默认 + CI 验证展示）

面向 DO-178C Level C 风格航空航电需求—代码追溯的离线界面。浅色、克制、高对比的 **Quiet Precision** 设计：以任务、证据与当前焦点为中心。**默认内嵌数据由平台生成的自管理 trace-model 覆盖（`demo: false`），不再以 ADM 合成演示为默认体验。CI 验证（`@verifies` / CI 用例结果）为独立、自报口径，仅作执行事实展示，不代表独立验证、TQL-5 或适航认证。**

> **本 README 的阅读方式**：下方「0. 当前默认」是 r8 最新口径；其后的 rc2 章节（构建/截图/276 项旧 ADM QA 记录等）是历史记录，涉及“内嵌 24 条 ADM demo / 合成演示”的描述仅适用于旧 ADM 回归夹具，不再代表当前默认发布内容。

## 0. 当前默认：平台自管理项目 + CI 验证结果（r8）

### 0.1 默认数据来源与代码层替换

- **默认旗舰数据**：`studio/src/data/trace-model.json`（以及配套 `hierarchy-model.json` / `public/trace-model.json` / `public/trace-model.extended.json` 等）由平台后端用真实自管理项目生成后覆盖，来源是平台自管理的需求基线、源码 `@satisfies` 锚点、以及可选的 CI 验证运行（JUnit 报告 + 受控源码 `@verifies` 扫描）。它们仍是 `traceweave/v1` 结构；前端的 `seedModel` 与 embedded fallback 自动使用这份生成数据。**本仓库的 Studio 代码不手写/不修改 `studio/src/data/*.json` 或 `public/*.json` 等生成物**；若生成文件尚未替换，旧 ADM 数据仍可作为无 `verification` 的向后兼容快照工作。
- **默认入口**：总览、追溯工作台、覆盖与缺口、聚焦追溯、证据报告都读取当前加载的 `trace-model`；`defaultStudioTarget(model)` 动态取首个有 linked 锚点的 LLR（仅当旧 demo 行确实存在时才优先旧 ADM 目标），不会对自管理项目写死需求编号。
- **旧 ADM onboarding**：`src/data/onboarding/**`（`onboarding-demo.json`、handoffs、guides）保留为非默认旧 ADM 参考/回归夹具，仅由「旧 ADM 参考」入口的 `ProjectImport` 页消费；默认 landing / Overview / Studio / Coverage / EvidenceReport / Lineage 不读取它。该页顶部显示黄色「旧 ADM · 非默认参考」横幅，明确不读取当前项目数据，也不代表平台自管理项目的导入流程。
- **性能不回退**：r7 的 `model.ts` 索引（`getModelIndex`/WeakMap）、Studio 160 行 rail 窗口、`CodeViewer` 词法正则缓存、`Lineage` 运行时缓存均保留。验证数据走独立的 `getVerificationIndex` WeakMap 缓存，构建一次 O(需求 + links + cases)，各视图 O(1) 读取每需求状态；不进入 `codeLocations`，不重建 `TraceModelIndex`，不改变 `covered` / `gaps` / `coveragePct`。Studio 每需求最多先渲染 20 条映射测试（可“显示更多”）、消息有界（适配层上限 600 字符、UI 预览 280 字符）；Coverage 的验证表每页最多 60 行并可“显示更多”；报告仅预览前 20 条需关注需求、每行最多 3 个用例。

### 0.2 实际适配的 verification schema（engine final）

引擎在满足条件时输出可选顶层 `model.verification`（零 `@verifies` links 且未提供运行时可完全省略；旧模型无此字段仍完全合法）：

```jsonc
{
  "schemaVersion": "traceweave.verification/v1",
  "status": "collected" | "not-collected",   // 仅当提供 verification run 时为 collected
  "links": [{ "requirementId": "…", "file": "…", "symbol": "…", "signature": "…", "anchorLine": 1, "tagLine": 1, "testId": "…", "tag": "@verifies" }],
  "cases": [{ "testId": "…", "suite": "…", "classname": "…", "name": "…", "status": "passed" | "failed" | "error" | "skipped", "durationSeconds": 0.02, "message": "…", "requirementIds": ["…"] }],
  "run": null | { "schemaVersion": "traceweave.verification-run/v1", "reportSha256": "…", "junitSha256": "…", "metadataSha256": "…", "sourceDigest": "sha256:…", "commit": "…", "repository": "…", "ref": "…", "producer": "…", "workflow": "…", "runId": "…", "runAttempt": "…", "job": "…", "runnerOs": "…", "pythonVersion": "…", "generatedAt": "…Z" },
  "summary": {
    "status": "passed" | "failed" | "incomplete" | "not-collected" | "no-tests",
    "mappedRequirements": ["…"], "passedRequirements": ["…"], "failedRequirements": ["…"], "pendingRequirements": ["…"],
    "testCasesTotal": 0, "passed": 0, "failed": 0, "error": 0, "skipped": 0, "mappedCases": 0, "unmappedCases": 0
  }
}
```

- 适配器位于 `src/data/verification.ts`（`getVerificationIndex` / `getRequirementVerification`），并在 `src/types.ts` 增加可选 `TraceVerification` 类型。`isTraceModel` 仍只校验核心 v1 结构；无 `verification` 或验证块格式异常不会使模型失效，而是按“未采集”处理。
- 实际映射：`links[].testId` 与 `cases[].testId` 精确联接；`cases[].requirementIds` 也直接用于映射；`cases[].durationSeconds` × 1000 转为毫秒展示；`cases[].message` 在适配层截断到 600 字符并记录 `messageTruncated`，UI 再截到 280 字符（保留 `title` 可查看有界原文）；`error` 状态归入失败（红色），`skipped` 灰色，`pending` 琥珀色。
- 每需求状态以 `summary.passedRequirements` / `failedRequirements` / `pendingRequirements` 为准；未出现在这些数组的需求为“未映射”。此外有保守护栏：若逐用例明细出现失败，绝不显示通过；摘要声明 passed 但明细含 skipped/未运行时降为待验证。`summary.status` 作为整体运行结论（`passed` / `failed` / `incomplete` / `no-tests` / `not-collected`）独立展示，不换算成通过率。
- **未映射失败用例只影响整体结论**：当某次已采集运行的 failed/error 用例没有映射到任何需求时，engine 可能给出 `summary.status:"failed"` 且 `failedRequirements:[]`。Studio 的整体徽标仍按 `summary.status` 显示“存在失败”（红），但每需求状态严格按 passed/failed/pending 数组与映射推导：未映射需求保持“未映射”中性，不会被误标为失败或通过。
- **`not-collected` 也可能“存在但为空”**：源码含无效/孤立 `@verifies` 标注时，`verification` 可能存在且 `status:"not-collected"`、`links:[]`、`run:null`、`summary.status:"not-collected"`。Studio 将其显示为“未采集（无有效验证映射）”中性状态，不当作缺失般静默，也不显示为通过/失败；仅静态有效 links 时为“仅静态映射 / 未运行”。
- **可选 `sources.verificationFiles`**：engine 在独立验证工作区阶段可能输出 `sources.verificationFiles: [{file, sha256, language}]`。这些文件只承载 `@verifies` 映射扫描，不在 `sources.codeFiles`/`codeContents` 中，也不进入 `codeLocations` 或任何覆盖统计。Studio 类型与来源归一化已容忍该可选字段；总览来源详情单独列出“验证文件（仅 @verifies 映射，不计实现锚点）”，证据报告 provenance 以 `VERIFY` 单列，不混入源码文件数/覆盖率。

### 0.3 展示口径与信任边界

| 口径 | 数据来源 | 含义 | 不表示 |
|---|---|---|---|
| 实现锚定（`@satisfies`） | `codeLocations` / stats | 某 LLR 是否存在可定位、可解析的代码锚点；标注覆盖率 = 有锚点 LLR / 总 LLR | 实现正确、验证通过或适航批准 |
| CI 验证（`@verifies`） | 可选 `model.verification` | 某次自报 CI 运行中，静态 `@verifies` 映射到需求的测试用例状态 | 独立验证、签发者/提交来源真实、测试独立性、需求验证充分、TQL-5 或认证 |

- **仅 `passed` 计为通过**。需求只有在至少有一个映射用例结果且全部映射用例均为 `passed` 时才计为“通过”（绿色）。含任一 `failed`/`error` 为“失败”（红色）；仅有 skipped、部分 skipped/passed、或映射但无结果/未运行 为“待验证/未运行”（琥珀/灰）；没有 `@verifies` 映射为“未映射”（灰）；`verification` 缺失或 `status: "not-collected"` 为“未采集”（灰）。**未采集不是通过、不是失败，也不显示为 0% 或绿色**；`collected` 但 `summary.status: "no-tests"` 也不得显示通过或 0% 通过率。
- **两个口径完全分离**：`@verifies` 链接和 CI 用例结果绝不写入 `codeLocations`、不改变 `covered` / `gaps` / `orphanReferences` / `coveragePct`；实现锚定缺口不会因测试通过而消失。静态 `links` 存在但无运行结果时（`not-collected`）只在 Studio 显示为“仅静态映射 / 未运行”，不参与任何通过统计。
- **信任边界（每处展示均标注）**：CI 验证是**自报执行事实**；Studio 不验证签发者身份、提交来源、工件完整性或测试独立性；不证明测试 oracle 正确、覆盖充分或需求正确；非 TQL-5、非 DO-178C/适航符合性或认证证据。`run` 中的 producer/workflow/commit/时间/hash 仅作为报告自带元数据展示，未做独立验签或与当前源码树比对。
- **各视图位置**：
  - **总览 Overview**：右栏新增「CI 验证覆盖」卡片（`data-verification-card`，状态 `data-verification-state=collected|not-collected`）。显示映射需求数/总需求、通过/失败/待验证（含未运行 N）/未映射数量、用例计数、整体运行结论、运行来源与摘要；未采集/旧模型显示灰色“未采集”中性说明，无绿色无百分比。卡片带 `data-verify-count` 便于回归断言，并直接内嵌信任边界文案。
  - **追溯工作台 Studio**：需求证据头部同时显示实现锚定徽标和 `verify-badge`（`data-verification-badge` = passed/failed/pending/not-run/unmapped/uncollected）；「CI 验证映射」区（`data-verification-section`）按用例列出状态、`testId`、`name`、耗时、有界消息；默认每需求渲染 20 条并提供“显示更多”；失败/错误红、通过绿、跳过灰、待定/待验证琥珀、未映射/未运行/未采集中性灰。无映射显示“未映射到验证用例”，不误标失败/通过；旧模型或无报告显示“未采集”。实现锚点区仍只来自 `@satisfies`，验证不影响实现锚点列表或 coverage。
  - **覆盖与缺口 Coverage**：左侧上方仍是原有“实现锚定”异常清单（`data-coverage-scope="implementation"`，缺口/孤立筛选、计数、原覆盖数字全部不变）；左侧下方新增独立「CI 验证（@verifies）」卡片（`data-coverage-scope="verification"`，id `ci-verification`）。显示汇总（映射需求/通过/失败/待验证（未运行 · 跳过）/未映射 + 用例计数）、状态筛选（全部/失败/待验证/通过/未映射，`data-verify-filter`）、分页表（需求/CI 状态/映射测试/用例结果/操作，`data-verification-row`、`data-verification-status`）与“导出验证 CSV”。未采集/旧模型仅展示灰色“未采集”说明，不出现绿色或 0% 通过率。
  - **证据报告 EvidenceReport**：保留原 20 列追溯矩阵 CSV 的列定义、行类型与既有输出（`buildTraceMatrixCsv` / `triggerCsvDownload` 不增加验证列；仅为紧凑自管理模型缺少 legacy 来源字段时补空值回退，完整旧模型输出不变）；新增独立「CI 验证结果（独立口径）」屏显摘要（整体状态、运行元数据、映射/通过/失败/待验证/未映射数量、用例计数、需关注需求表最多 20 行、信任边界），并新增独立按钮「导出 CI 验证 CSV」（`data-action="export-verification-csv"`；未采集时禁用）。打印报告包含该摘要。原有 20 列 CSV 可继续被 QA/历史脚本逐格断言。
  - **可选验证 CSV 附件**：`buildVerificationCsv` / `triggerVerificationCsvDownload`，文件名为 `TraceWeave_<baseline>_ci-verification.csv`（旧 demo 前缀 `SSY-TraceWeave_`），列为 `requirement_id, requirement_title, requirement_verification_status, test_id, test_name, case_status, duration_ms, message, note`。一行对应“需求×映射用例”；未映射/仅摘要需求也有一行说明；消息使用有界文本并沿用公式注入防护（`csvCell`：前导 `= + - @ tab CR LF` 前置 `'`）；带 UTF-8 BOM、CRLF。它是独立附件，不替换也不追加到 20 列矩阵。未采集时不提供导出。
- **旧模型兼容**：没有 `verification` 的 trace-model 继续通过 `isTraceModel`；Overview/Coverage/Report 显示“未采集”中性状态，Studio 显示“验证未采集”，不显示绿色、0% 或失败；后续视图照常工作。`verification` 仅有静态 links（`not-collected`）时 Studio 显示对应 `@verifies` 测试为“未运行”，聚合仍为“未采集”。

### 0.4 验证与测试入口（r8）

```bash
# 类型检查（必须通过；本代理不运行构建，dist 由 lead/构建 agent 重建）
node studio/node_modules/typescript/bin/tsc --noEmit -p studio/tsconfig.json
```

- **当前基线浏览器 QA**：`node studio/scripts/qa.mjs`（在 dist 重建后运行）是 r8 自管理 + CI 验证基线，自带本地静态服务器（临时端口）与 Edge/Chromium 探测，使用 Playwright route 注入确定性自管理夹具（含 collected / 静态映射 / 旧模型无 verification / no-tests 四种状态）验证：总览卡片、Studio 徽标/映射测试/有界消息、Coverage 双口径筛选/排序/CSV、EvidenceReport 摘要/独立验证 CSV/原 20 列矩阵不变、以及旧 ADM onboarding 非默认提示；结果写入 `studio/qa-artifacts/qa-report.json` 与 `qa-summary.json`。可用 `CHROME_BIN=…` 指定浏览器、`QA_FILTER=verification` 只跑名称匹配场景。**本代理交付时 dist 尚未重建（由 lead/构建 agent 统一重建），因此该浏览器套件待重建后执行；本次已用 TypeScript 类型检查 + 真实 engine 生成 verification 块的适配器断言 + 全部视图的服务端渲染断言验证代码路径。**
- **旧 ADM 276 项 QA**：已原样保留为非默认参考 `studio/scripts/qa-legacy-adm.mjs`（仅将产物目录改为 `qa-artifacts-legacy-adm` 并在文件头注明 legacy）。它依赖旧 ADM 默认数据、旧合成文案、旧 Import 页文案与旧内嵌 fallback，**不适用于当前默认自管理 dist**；只应在旧 ADM 分发/夹具上作为历史回归参考运行，不要为让它通过而修改自管理生成数据。
- 生成数据、后端、平台 console、engine、requirements 均不在 Studio 前端修改范围；本目录仅负责离线 UI 展示与独立口径标注。

---

以下为 rc2 历史记录（保留供追溯；其中“内嵌 24 条 demo / 合成演示”等描述属于旧 ADM 参考夹具，不再是默认发布口径）。

> **rc2 发布阻断项已处理**：第五项主导航由旧「需求全景」改为 **「聚焦追溯」**（`ViewId` 与内部 deep-link 路径仍为 `lineage`，兼容旧链接/后退）。旧的四列全量节点/连线图已从渲染、文案、CSS 入口与最终截图中移除，只在 `data-focus` 检索结果页与选中项的局部证据链上建 DOM；真实 6,000 需求夹具实测通过。
>
> **最终真实浏览器 QA：276 / 276 通过，0 失败，0 console error / pageerror**（原核心 A–I **121/121** 全部保留；新增/改写 J–N,S **155/155**）。详见 [`qa-artifacts/qa-report.json`](qa-artifacts/qa-report.json) 与 [`qa-artifacts/qa-summary.json`](qa-artifacts/qa-summary.json)。

## 1. 预览、构建、验证命令

```bash
# 1) 离线预览（仓库根目录执行）
python3 -m http.server 4319 --bind 127.0.0.1 --directory studio/dist
# 浏览器打开 http://127.0.0.1:4319/

# 2) 从源码重建（tsc --noEmit && vite build，vite-plugin-singlefile）
cd studio
npm run build

# 3) 最终真实 Chromium/Playwright 回归（4319 服务需在跑）
node scripts/qa.mjs             # 276 项；写 qa-artifacts/qa-report.json + qa-summary.json（含 scaleMetrics）

# 4) 重拍最终交付截图（1600×1000 → ../docs/screenshots/premium-*.png）
node scripts/capture.mjs        # 15 张；写 qa-artifacts/capture-summary.json
```

- `dist/index.html` 为单文件内联应用，可 `file://` 直接打开（用构建内嵌 24 条 demo 快照，不发网络请求）。
- HTTP 模式：R4 base 由 `./trace-model.json` 读取，聚焦追溯索引由 `./trace-model.extended.json` 读取；读取失败回退内嵌快照。
- 脚本优先读取环境变量 `CHROME_BIN`；未设置时回退到当前用户主目录下的 Playwright 缓存 `~/Library/Caches/ms-playwright/chromium_headless_shell-1208/chrome-headless-shell-mac-arm64/chrome-headless-shell`。`studio/scripts/qa.mjs` 的可选 pypdf 文本抽取可用 `PYTHON_BIN` 指定 Python。
- QA 6k 场景通过 Playwright `route` 注入 `scale_lab/build/trace-model.extended.json` 与 `trace-model.json`；**6k 大夹具不打包进 dist**，生产 demo dist 仍很小（24 条 demo + 13 个代码块）。

### 真实导入模式（`model.demo === false`）与 demo 条件化（integration，2026-12-22）

- **不再对真实模型写死 SSY demo 默认**：`src/data/model.ts` 的 `defaultStudioTarget(model)` 在模型确实含 `SSY-LLR-003` 时保留旧 demo 默认（`SSY-LLR-003` + `loc-0005` 若存在）；否则按需求数组顺序选首个有 linked 代码锚点的需求（无锚点选首条需求），并取首个 linked 锚点；空模型返回 `null`，App 渲染明确空态「当前项目快照没有可展示的需求」而不是报错 ID。显式 hash/路由目标若存在于当前模型则优先保留。
- **不再依赖 `SSY-LLR-` 前缀**：Studio 需求 ID 显示由 `splitRequirementId` 拆 prefix/ordinal；CodeViewer 注释 token 按当前模型的需求与 codeLocations ID 构建匹配（不再固定 `SSY-LLR-\d{3}`）；孤立引用/`getOrphanLocations` 按模型判断；Lineage 示例自动取当前模型的 HLR/LLR/真实 symbol；CommandPalette 的缺口/孤立计数、导出行数、空态示例均从模型计算；session 处置键正则放宽为通用安全 ID。
- **文案按 `model.demo` 条件化**：`demo:true` 保留旧「合成演示」徽标/页脚/`DO-178C Level C 风格 · 合成演示` 与旧导出文件名/说明（demo QA **276/276** 全保留）；`demo:false` 时 Header 显示 `.snapshot-pill`（真实 `project.name · 基线 baseline`）、Overview 显示「当前项目快照 / 基线 / 本地导入 · 非认证证据」、页脚/覆盖与缺口/Studio 证据信任条/证据报告（含打印）/聚焦追溯页脚改为“数据来自当前项目快照，本地导入 · 非认证证据”，不出现合成演示/DO-178C 风格 UI 标签；导出 CSV/报告仍保留「覆盖率 ≠ 验证通过、非认证证据」边界声明。Header 在真实模式使用紧凑布局避免长项目名/基线挤压导航。
- **基线来源**：真实 `project.baseline` 来自用户提交需求快照的 `baseline`；省略时真实 ingestion 默认 `Imported snapshot`（不是 `ADM-SYNTHETIC-*`）。验收确认 ADM 提交 `FLIGHT-ACCEPTANCE-A`、sourcePath 项目省略→`Imported snapshot`、ACME `ACME-B1`。
- **验收**：`npm run build` 后 `CHROME_BIN=… node scripts/qa.mjs`（4319 服务 `studio/dist`）→ demo **276/276**，failed=0，consoleErrors=0，legacy=121/121。真实后端+真 ingestion 的 `platform/tests/e2e/browser_acceptance.mjs` → **67/67 PASS**：真实 ADM 总览无合成标签、基线 `FLIGHT-ACCEPTANCE-A`；ACME 非 SSY 项目点旗舰「追溯工作台」不传路由即默认 `ACME-SRS-001`，显示 `Increment`、`src/engine.c`、`acme_next @satisfies ACME-SRS-001`，五视图正常，无「未找到需求标识 SSY-LLR-003」；截图 `platform/docs/preview-e2e-flagship.png`、`preview-e2e-flagship-acme.png`、`preview-e2e-flagship-acme-studio.png`，细节 `platform/docs/E2E-ACCEPTANCE.md`。独立「导入项目」离线 onboarding 示例页（`ProjectImport`/`onboardingDemo`）仍是内置合成示例并保持明确标注，不读取当前模型。

### 最终构建指纹（rc2）

| 产物 | 大小 | SHA-256 |
|---|---:|---|
| `studio/dist/index.html`（integration 动态真实模式重建后；原 rc2 demo 指纹 1,071,054 B `bea3892d…d07172`） | 1,077,141 B | `e67e31acfd1a7229183af081d8efc27f8ea55b4b55d3719e1be6ef81f5a0f006` |
| `studio/dist/trace-model.json`（= `src/data/trace-model.json` = `public/trace-model.json`） | 116,462 B | `524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39` |
| `studio/dist/trace-model.extended.json`（= `src/data/hierarchy-model.json` = `public/trace-model.extended.json`） | 177,845 B | `e1b7970832949830c8f87dab408fb7d2a5510690a3ba8ce9293ac7df8cd736f7` |

模型哈希保持冻结不变：R4 base `524f4012…716e39`（engine final），extended overlay `e1b79708…36f7`（hierarchy final；仅 HLR 正文补合成声明后的最终字节，统计/links 未变）。正式 dist **不包含** `scale_lab` 压测夹具；6k 仅 QA/压测注入。

## 2. rc2 新旗舰视图：聚焦追溯（`src/views/Lineage.tsx` + `src/data/focusModel.ts` + `src/styles-focus.css`）

### 2.1 设计转变：从「全图」到「检索优先 · 局部证据链」
真实 6,000 需求不能靠一张全量四列图/全节点 DOM 来表达。rc2 的 **聚焦追溯** 是检索优先工作台：

- **首屏搜索栏为核心**：输入框聚焦高亮，支持搜需求编号、中文标题/正文关键词、代码函数符号、文件名；按相关度排序（精确 ID/符号优先）。`/` 全局聚焦搜索；输入即时筛选；`Enter` 选中当前高亮首条；`↑/↓` 在结果页内循环高亮；`Esc` 清空/失焦；结果行和所有可点元素为原生 button，可 Tab/Enter。
- **层级 scope chips**：全部 / 顶层需求 / 高级需求 / 低级需求 / 代码位置（显示各范围计数）；**状态筛选**：全部状态 / 有代码锚点 / 缺口或无代码 / 孤立引用。
- **结果分页，绝不铺全量行**：每页 **20** 条，摘要显示「共 N 条 · 第 x–y 条」「第 p / q 页」，提供首页/上一页/下一页/末页。空查询默认显示「输入一条需求或代码位置，开始聚焦追溯」提示、真实可点示例（24 demo：`SSY-HLR-005`、`SSY-LLR-001`、`adm_alert_update`；6k 夹具自动取公共 TOP `SSY-TOP-0001`、首 LLR、真实代码函数 `adm_scale_00001`）与索引总数，不渲染全量结果；选择 scope/状态或输入关键词即出结果列表。
- **无结果空态**：明确「没有找到匹配的需求或代码位置」、不强猜关联、可清除检索与筛选。
- **旧全图已移除**：不渲染所有节点/所有边，没有旧四列泳道、节点 SVG/connector DOM。QA 断言 `.lineage-board/.lineage-links/[data-lineage-node]` 等计数为 0；旧 `premium-lineage-*.png` 已从 `docs/screenshots/` 撤下，不再作为 release 截图。

### 2.2 选中任一需求/代码项 → 只围绕它展开局部证据链
右侧详情（`.focus-detail`，自然滚动，无 fixed/sticky 覆盖条）：

- **身份/标题/状态/原文**：层级 badge、ID、状态、标题；长正文默认 3 行折叠「展开完整原文（N 字）」可展开/收起（短文本直接显示）。状态明确 `有代码锚点` / `无代码锚点` / `未分解到 LLR` / `未分解到 HLR` / `无上游链接` / 孤立引用未定义。
- **汇总卡**：`上游`（总数 + 直接父数）、`下游`（总数 + 直接子数）、`关联代码`（可达函数块数）、`路径`（从顶层到当前焦点的祖先路径数）。
- **上游关系**：直接父需求列表（分页，6 条/页，展示真实 LinkID，可点）/ 对代码项展示 `@satisfies` 直接标注的 LLR；**祖先路径面包屑**（最多先列 4 条/页、标总条数、可翻页；最多枚举 600 条并在超出时标「共 N 条，仅列举前 K 条」）；每个需求/代码节点是可点 breadcrumb，点任一上层设为新焦点。无上游样本（如 6k `SSY-LLR-3600`）不把自身伪造成路径：父 0、路径 0、上游 0，并显示「上游追溯缺口」。
- **下游分页表格**：列为 `ID / 标题 / 状态 / 代码锚点数`，每页 **20** 条，显示 `共 N 个直接子项 · 第 x–y 条 · 第 p / q 页`，首页/上一页/下一页/末页。高扇出 HLR 343 子项只渲染 20 行；任何行可点/Enter 设为新焦点。无下游按 LLR/HLR/TOP 给出不同空态，不推断。
- **关联代码位置**：直接代码锚点（LLR 的 `@satisfies`）与经下游 LLR 可达的间接代码；每页最多 8 条并列总数/分页；每行 `函数符号 + src/file.c:anchorLine + @satisfies LLR` 可点设焦点，右侧「源码 ↗」直接进 Trace Studio；另对代码项列共享同一 LLR 的其他代码位置。
- **代码项详情**：函数签名、函数锚点行、`@satisfies` 行；每个 `@satisfies LLR` 是独立可点芯片；比如 demo `adm_alert_update` 同时标注 `SSY-LLR-005` 与 `SSY-LLR-011`，展示 2 个 LLR、上游需求 6、4 条完整 `TOP→HLR→LLR→代码` 路径（面包屑逐步可点），并可分别「在追溯工作台查看 LLR-005/011」。代码项若只指向未定义编号 → 孤立卡/0 路径，不猜测归属。
- **诚实缺口**：`SSY-HLR-008`（24 demo）标「未分解到 LLR」，解释「未分解到 LLR ≠ 代码缺陷」、需负责人核实、不推断子需求/代码；`SSY-LLR-008/009` 标代码缺口/不推测实现；`adm_fault_count_clear` / 6k 孤立函数显示 `@satisfies SSY-LLR-099/9001` 未定义、不能归入任何 LLR/HLR/TOP、不连接其他需求。6k 夹具 95 处追溯缺口按 `missing` 分类：50 个 HLR 未分解到 LLR、5 个 TOP 未分解到 HLR、10 个 HLR 无上游、30 个 LLR 无上游；横幅/详情按真实类别说明（不把上游缺口当层间分解缺口）。
- **与 Trace Studio 双向联动**：LLR 详情主按钮「在追溯工作台查看正文与源码」打开对应需求/锚点；代码行「源码 ↗」直达；工作台顶部 `studio-ancestry` 面包屑 `顶层 TOP-001 → 高级 HLR-001 → 当前 LLR-001 → 聚焦追溯` 可点回/回当前 LLR 焦点，集中入口改叫「聚焦追溯」/「聚焦查看孤立引用」。工作台原双向 token 跳转/筛选/专注代码/孤儿证据卡/切需求回正文顶部均保留。
- **U-19 hash/deep link**：用户点击结果/上下游项/路径 breadcrumb/代码项/示例后，`location.hash` 显式同步为 `#/lineage/<reqId>`（需求）或 `#/lineage/code%3A<file%3A%3Asymbol>`（代码）；`history.pushState` 每次设焦点生成历史，后退/前进通过原生 popstate 从 URL 同步还原焦点与查询，不造成重复 history 或回退丢失。刷新/复制深链可按 `initialRoute` 还原需求或代码焦点；`file://` 同样可用。覆盖范围仅聚焦追溯的焦点/需求/代码与 Studio 既有 hash；搜索 scope/status/页码不写入 URL（刷新后回到该焦点的检索列表页 1）。
- **无障碍/响应式**：1600×1000、1440×900、1280×800 无横向溢出、关键内容可读、无 fixed/sticky 遮挡；≤1180 结果区/详情纵向叠放，≤899 范围 chips 横滑/摘要两列；390×844 模拟下无横向溢出、首屏提示和局部详情可读、reduced-motion 无动画。仅浅色主题。

### 2.3 规模数据架构（为什么 6k 仍轻）
- 生产/压测共用一个 `buildFocusDataset(raw)` 归一层：从 `hierarchy.requirements`（三层 6000/24 条）与 `hierarchy.links` 现建 `parentsByReq/childrenByReq/codeByLlr/...` **数组 Map**；不依赖 `hierarchy.index.byRequirement`（6k 夹具故意留空；全量传递闭包在 6k 下指数膨胀）。直接上下游 O(E) 建表；祖先路径只对选中项做 **入度深度受限 DP 枚举**，总数用 count DP；后代/可达代码用去重 BFS + 缓存；`hasCode` 自底向上 O(V+E) 预计算用于结果行状态；不构造全量图 DOM/SVG、不建全节点虚拟列表。
- **真实 6k 夹具**（`scale_lab/build/trace-model.extended.json`，12,031,381 B，sha256 `61aaf554…d1b108`；base `78976f39…d8485`，来自 `scale-lineage`，seed 20261217）：**6,000 需求（TOP600/HLR1800/LLR3600）/ 14,559 links / 5,208 codeLocations（5,184 linked + 24 orphan）/ 3,240 LLR 有锚点、360 代码缺口 / 95 traceGaps / 4,249 多父节点、2,335 多子节点**。地标：公共 TOP `SSY-TOP-0001` 直接 489 HLR 子、向下 2,505 节点；高扇出 `SSY-HLR-0007`（“动压分辨率设计要求”）直接 343 LLR 子、321 TOP 父、321 上游路径、关联代码 546；多父 `SSY-LLR-0341`（父 HLR-0526/0542/1325、8 条祖先路径、2 个代码锚点）；无上游 `SSY-LLR-3600`；代码缺口 `SSY-LLR-3241`；孤立函数 `adm_scale_orphan_001` / `SSY-LLR-9001`。夹具及完整摘要归 `scale_lab/**`，studio 仅测试读取，不改其内容、不打包。
- **实测（Chromium headless 1208，1600×1000，本机，QA S 场景最终 run）**：首屏 goto→`data-focus-ready` **477 ms**（含注入 12MB extended + 4.5MB base 的解析）；输入 `SSY-HLR-0007` → 结果计数刷新 **15 ms**；回车 → 焦点详情就绪 **22 ms**；选中后全页 **603** 个 DOM 元素（其中详情子项：父行 6/321 第1/54页，路径行4/321 第1/81页，下游行20/343 第1/18页，代码行8/546 第1/69页）；未选中时总 DOM **215**，旧全图节点/SVG **0**。浏览器完整 QA 276 项总耗时约数十秒；数值为单机 headless 实测，不是所有低端设备保证。

### 2.4 其余视图保持/增强
- **总览 / 覆盖与缺口 / 证据报告**：原 R4 核心全部回归通过（见 QA A–H）。顶部第五导航改名「聚焦追溯」。
- **追溯工作台**：原双向追溯/多实现切换/源码 token 跳转/专注代码/搜索筛选/键盘均保留；顶部新增层级上下文条；集中入口、按钮用新名称；Q/K 验证刷新仍回原需求/锚点，浏览器后退/前进在应用内。
- **项目导入 / DOORS 交接**：原 rc1 修复全部保留并回归（J 33 项）：三预设真实切换文件范围/证据、with-tests 排除测试且无 013 未知、逐项处置 013/099、未审查不导出、缺口 008/009 不进候选、候选 CSV 严格 14 列仅 `CAND-SSY-LLR-013`/`PROPOSED_NOT_APPROVED`/`ProposedRequirementText=""`/标题仅非规范 hint；指引预览/下载；诚实边界。**U-20**：右上 readonly 文案改为「本地演示处置 · 仅保存于当前标签页 · 不写回 DOORS」，候选卡旁新增「本页草稿仅保存于当前标签页；新标签或关闭后不保留，不是 DOORS 批准记录。」（QA K 断言 `data-import-draft-note`/`data-import-readonly`）。
- **证据报告 CSV（U-01 已修）**：缺口行 21→20 列；QA N 严格解析表头与 17 行逐格，14 VALID / 2 GAP / 1 ORPHAN 映射正确；产物 `qa-artifacts/exported-trace-matrix.csv` 5,978 B。
- **证据报告打印（U-02 rc2 调整）**：rc1 的保守 A4 单列文档流已消除竖排；本次针对 Safari 仍「p1大片空白/p2挤完/p3仅页脚」的分页问题，把大块 `.report-issues`、`.report-provenance`、`.report-matrix-wrap` 从整块 `break-inside:avoid` 改为 **auto 可跨页拆分**，只在表头/行/来源行/指标卡/页脚等小原子用 `break-inside/after:avoid`，保留 `thead` 跨页重复与白底 exact。最终 Chromium `page.pdf` 仍 **2 页**（`qa-artifacts/evidence-report-A4.pdf`，896KB 级；`pypdf` 抽取 12 来源文件名与完整 DOORS SHA-256 完整，页数/字符断言通过）；A4 屏幕像素宽 794 下计算样式：`.report-lower/issues/provenance` block 全宽、来源行全宽不截断。**真实 Safari 打印分页仍待 user-trial 复测确认**（自动化环境 WebKit 版本不匹配；不宣称 Safari fixed 已实测）。

## 3. 最终真实 QA 结果（276 / 276）

```text
276/276 checks passed; failed=0; consoleErrors=0; legacy=121/121
generatedAt: 2026-12-17T08:41:30.742Z（UTC；Asia/Shanghai 16:41:30）
scaleMetrics (最终落盘报告): bootMs=477, searchMs=15, hubSelectMs=22, hubDetailEls=603
```

| 场景 | 断言数 | 结果 | 说明 |
|---|---:|---:|---|
| A–I 原核心 | 121 | 121 | 总览/缺口/孤立/工作台双向/证据报告/命令面板/响应式/离线/无障碍；仅更新第五导航及聚焦入口文案断言，原行为保留 |
| J 项目导入 | 33 | 33 | 见 §2.4，真实快照/候选 CSV/边界 |
| K 状态·历史·层级上下文 | 15 | 15 | 导入草稿跨视图+刷新、后退前进、Studio 锚点刷新、U-06 面包屑到聚焦追溯、正文完整 |
| L 聚焦追溯（24 demo） | 44 | 44 | 新检索首屏/真实示例/局部 HLR-005 双父三子/多父 LLR-011/代码 adm_alert_update 多链/中文与符号搜索/结果分页/范围与状态/Hash/刷新/后退/缺口与孤立空态/进 Studio/源码按钮 |
| M 聚焦追溯响应式/离线 | 15 | 15 | 1600×1000/1440×900/1280×800 无溢出且首屏/详情可读；390×844 单列 + reduced-motion；file:// `#/lineage/SSY-LLR-001` 深链 |
| S 6,000 真实规模 | 32 | 32 | 夹具哈希/加载/首屏DOM/scope 计数/孤儿状态/唯一ID/符号/文件名/高扇出分页与首末页/多父路径/无上游/代码缺口/孤立/无结果/console；真实耗时见上 |
| N CSV·打印·哈希 | 16 | 16 | 严格 RFC4180 逐行逐格；打印计算样式 + Chromium PDF + pypdf 抽取；base/extended 哈希与 dist 新鲜度；含 U-01/U-02 回归 |
| **合计** | **276** | **276** | `failed=0`, `consoleErrors=0`；HTTP 仅本地同源 `trace-model.json`/`trace-model.extended.json`/`/` |

- 详细结果：[`qa-artifacts/qa-report.json`](qa-artifacts/qa-report.json)（276 条含 scenario/name/pass/detail）、[`qa-artifacts/qa-summary.json`](qa-artifacts/qa-summary.json)（含 `legacyCore`/`newCoverage`/`scaleMetrics`）；产物：[`qa-artifacts/exported-trace-matrix.csv`](qa-artifacts/exported-trace-matrix.csv)（5,978 B）、[`qa-artifacts/proposed-candidates-adm-ext-diag.csv`](qa-artifacts/proposed-candidates-adm-ext-diag.csv)（1,055 B）、[`qa-artifacts/evidence-report-A4.pdf`](qa-artifacts/evidence-report-A4.pdf)、[`qa-artifacts/capture-summary.json`](qa-artifacts/capture-summary.json)。
- 数字说明：**276 = 121 旧核心 + 155 新/改写（J33+K15+L44+M15+S32+N16）**；旧 121 未被新 155 稀释或冒名。旧 L/M“整图/全节点”断言已按新设计合理改写为 L/M 聚焦检索局部证据链；不以旧 121 充新总测。
- 端到端真实：QA 使用真实浏览器下载读文件、真实 `reload()/goBack()/goForward()`、真实 DOM 读取断言、真实 6k fixture route 注入、真实 `page.pdf()` + pypdf；不是快照 mock。
- 截图独立由 `node scripts/capture.mjs` 在最终构建重拍；`capture-summary.json` errors `[]`，包含 scale 截图 bootMs=468ms（单独 run 的自然波动），最终 QA 报告（08:41:30.742Z）的 477ms 为口径。

## 4. 数据来源与冻结口径
- **R4 base**：`engine/build/demo/trace-model.json` 冻结，未被本工作修改：`schemaVersion traceweave/v1`、`generatedAt 2026-12-17T04:53:14Z`、基线 `ADM-SYNTHETIC-1.0`、12 LLR/10 covered/83.3%/14 valid/2 gaps/1 orphan/15 annotations/1 issue；哈希 `524f4012…716e39`。三处 `src/data/public/dist` 一致。
- **三层 demo extended**：`hierarchy/build/demo/trace-model.extended.json` 最终 177,845 B，哈希 `e1b79708…36f7`；24 需求 = TOP4/HLR8/LLR12、25 links（TOP→HLR 10、HLR→LLR15、规范化 reversed2）、HLR-008 traceGap、issues0；`codeLocations` 15 个（14 linked + 1 orphan）；正文每条有明显合成声明。三处副本一致。仅用于演示/回归。
- **6k 压测**：`scale_lab/build/{trace-model.extended.json,trace-model.json,fixture-summary.json}`，哈希/统计见 §2.3；`scale_lab` 只读借用，不修改、不进 dist。若 QA 不拦截 route，正式页面只读 demo extended（24 条）。QA S 校验注入夹具 SHA-256 `61aaf554…d1b108` 与 base `78976f39…d8485`。
- **项目导入/交接**：`project_import/build/demo/**` 与 `onboarding/build/demo/**`；三预设真实引导/交接/候选 reviewed 参照；UI 本地候选是由真实处置合成预览，非后端正式 artifact。

## 5. 最终截图索引（`docs/screenshots/`，全部 1600×1000，真实最终 dist，capture errors=[]）

| 文件 | 画面 |
|---|---|
| [`premium-overview.png`](../docs/screenshots/premium-overview.png) | 最终总览：五项主导航（总览/追溯工作台/覆盖与缺口/**聚焦追溯**/证据报告）、需要关注 3 项、83.3% 边界、12 行 LLR |
| [`premium-studio.png`](../docs/screenshots/premium-studio.png) | 最终追溯工作台：SSY-LLR-003 默认、正文顶部层级上下文条与「查看聚焦追溯」入口 |
| [`premium-graph.png`](../docs/screenshots/premium-graph.png) | 覆盖与缺口：008/009 缺口 + 099 孤立 |
| [`premium-assurance.png`](../docs/screenshots/premium-assurance.png) | 证据报告（屏显）；打印版见 qa-artifacts 的 PDF |
| [`premium-import-core.png`](../docs/screenshots/premium-import-core.png) / [`premium-import-ext-diag.png`](../docs/screenshots/premium-import-ext-diag.png) / [`premium-import-doors-handoff.png`](../docs/screenshots/premium-import-doors-handoff.png) | 最终导入：adm-core / adm-ext-diag / DOORS 交接本地 013→真新增、099→疑似笔误预览（含当前标签页草稿提示） |
| [`premium-focus-search.png`](../docs/screenshots/premium-focus-search.png) | **新增**聚焦追溯首屏：搜索栏、范围 chips、真实示例、未选择焦点空态；无旧全图 |
| [`premium-focus-evidence.png`](../docs/screenshots/premium-focus-evidence.png) | 选中示例 HLR-005：结果 1 条、上游双父、下游 3 行分页表、路径 2 条、关联代码 1 |
| [`premium-focus-llr.png`](../docs/screenshots/premium-focus-llr.png) | 搜 `SSY-LLR-011`：多父 HLR-003/007、3 条祖先 breadcrumb、2 个直接代码锚点 |
| [`premium-focus-code.png`](../docs/screenshots/premium-focus-code.png) | 搜 `adm_alert_update`：相关度首条代码，2 个 @satisfies 芯片，4 条完整多链与共享 LLR 代码位置，可分别进工作台 |
| [`premium-focus-gap.png`](../docs/screenshots/premium-focus-gap.png) | SSY-HLR-008 层间缺口：未分解到 LLR、≠代码缺陷、不推断下游 |
| [`premium-focus-code-gap.png`](../docs/screenshots/premium-focus-code-gap.png) | SSY-LLR-008 无代码锚点：LLR→代码缺口、不推测实现 |
| [`premium-focus-orphan.png`](../docs/screenshots/premium-focus-orphan.png) | 搜 SSY-LLR-099 孤立引用：代码项非需求、0 路径、不猜测归属 |
| [`premium-focus-scale-6000.png`](../docs/screenshots/premium-focus-scale-6000.png) | **真实 6k 夹具**（route 注入）高扇出 SSY-HLR-0007：首屏 6,000/14,559/5,208/95；焦点上游 321/下游 343/关联代码 546/路径 321；父行6、路径4行、下游20行分页 |

旧 `premium-lineage-{overview,llr,code,gap,code-gap,orphan}.png` 已从 docs 删除，不再作为最终展示；旧 `premium-*` 全部重拍替换；非 `premium-*` 历史 web/engine 截图不属本轮最终构建。QA 小图文案在 `studio/qa-artifacts/`（focus-*.png / report-print-webkit-safe.png / evidence-report-A4.pdf 等）。

## 6. 用户试用缺陷单处置状态（rc1 历史 + rc2 增量）
| 缺陷 | 状态 | 说明 |
|---|---|---|
| U-01 P0 CSV 20/21 列 | rc1 已修，rc2 回归 | `model.ts`；QA N 严格逐格；导出 CSV 5,978 B。 |
| U-02 Safari 打印 | rc1 竖排已消；rc2 继续下调分页策略；**Chromium PDF 2页通过，真实 Safari 待复测** | 大块 issues/provenance/matrix `break-inside:auto`，小原子行/表头/卡片 avoid；pypdf 完整可抽取。user-trial 报告 rc1 Safari 仍 3 页留白，本环境无匹配 WebKit 自动验证，不能称已验证 Safari rc2。 |
| U-03 导入草稿切页丢失 | rc1 已修，rc2 回归 | App `ImportSession`+tab `sessionStorage`；QA K。 |
| U-04 刷新/后退丢现场 | rc1 已修，rc2 回归 | hash routing/history/popstate；QA K 003/loc-0007；rc2 焦点内 Back 也通过。 |
| U-05 Targets 2 vs 1 | rc1 已修，rc2 回归 | 动态目标文案；QA J。 |
| U-06 工作台层级上下文 | rc1 已修，rc2 更新名称 | Studio `studio-ancestry`；入口统一「聚焦追溯」；QA K/L。 |
| U-07 重复全景 CTA | rc1 已修，rc2 保持 | 仅一个第五导航「聚焦追溯」，无 `.lineage-trigger`/重复按钮；QA M 三档宽度 + 6k 首屏。 |
| U-08 右栏被固定条遮挡 | rc1 设计 + rc2 简化 | 右栏自然独立滚动、无 fixed/sticky；详情内数据局部量、不需要全图。原长路径必内滚问题由「局部详情+分页/限量」自然改善。 |
| U-09 切需求正文档回顶 | rc1 已修 | Studio `evidenceBodyRef.scrollTo(0)`；工作台回归。 |
| U-19 新视图切换更新 hash/深链/后退 | **rc2 已修+QA L/S 自动断言** | 需求 `#/lineage/<id>`；代码 `#/lineage/code%3A<file%3A%3Asymbol>`；示例/结果/上下游/代码/路径/父面包屑均更新；刷新/复制/Back/Forward 同步；旧全景旧 ID 问题随旧视图删除消失。限制 scope/status/页码未入 URL。 |
| U-20 草稿仅当前标签提示 | **rc2 已加+QA K** | readonly 行「仅保存于当前标签页」；候选卡旁 `data-import-draft-note` 完整说明「新标签或关闭后不保留，不是 DOORS 批准记录」。 |
| P3 其他（正文内 SSY 可点、快照年龄、待处理措辞等） | 未全做 | 如实留作后续，不在本轮声称完成。 |

## 7. 已知限制与残余
1. **仅浅色 Quiet Precision**，无暗色/高对比；无全量屏幕阅读器审计（有语义基础检查）。
2. **合成数据**：demo 24 与 6k 都是合成压测，非真实航电/非批准证据；每页持续标注。
3. **6k 是 QA/压测注入，不是生产 dist 内置**：正式 dist 只带 24 demo；如需生产 6k，应以同 schema 部署更大 `trace-model.extended.json` 并改 `./trace-model.json` base（需完整 `codeContents` 才能用 Studio 源码；6k 夹具 `codeContents={}` 仅导航压测，不用于源码视图）。6k 的 `hierarchy.index.byRequirement` 故意为空，新 `focusModel` 不依赖它；旧代码/其他消费者若依赖 index 需适配。
4. **性能数字是单机 headless Chromium**（477ms boot / 15ms search / 22ms select / DOM603），不含所有低端移动设备/慢网络；6k fixture 未 gzip，实际服务器压缩会变化。不构成 SLA。
5. **真实 Safari rc2 未自动重测**：Playwright 缓存 WebKit2248 与本机 playwright-core1.66 期望 2405 不匹配；`page.pdf()` 为 Chromium、WebKit-safe 样式按保守文档流编写。Safari 的 rc2 打印分页与聚焦布局仍需 user-trial 真机复测；Chrome/Firefox/Windows/触屏/VoiceOver 未实测。
6. **原文折叠阈值**：短文本（如 HLR-005 124 字）直接显示不出现展开按钮；长文本（LLR-011/6k HLR-0007 136 字等）默认 3 行折叠可展开。原文完整存在于 DOM 文本，仅视觉折叠，无后端 lazy fetch。
7. **聚焦追溯范围**：搜索是大小写无关的 AND 子串匹配 + 智能排序（ID/符号精确优先、标题其次、正文/文件命中），不是 BM25/语义/拼音/同义词；巨型结果计数仅表示匹配条数，不导出 CSV。祖先路径枚举上限 600 条（总数精确由 DP 计数，超过标「仅列举前 K 条」）；直接父/路径每页 4–6 条，下游每页20，代码每页8；单页检索20条；6k 全量节点不渲染。子项 `代码锚点` 列对 HLR/TOP 子节点显示其可达代码块数（对 LLR 是直接块数）。
8. **hash 路由**：只序列化视图/焦点需求或代码/Studio锚点；搜索关键词、scope、status、页码、覆盖筛选不写入 URL；刷新回到该焦点的默认检索列表。代码 hash 用百分号编码含 `%3A/%2F`，复制/浏览器地址栏可还原。
9. **导入**：不是浏览器执行 CMake，不写回 DOORS、不生成正式完整 reviewed envelope/不声称 DOORS 已存在候选；本地候选 CSV 是演示预览；草稿仅当前标签 sessionStorage，新标签/关闭不保留（界面已明确提示），不是审批记录。
10. **未集成/不属交付**：doors-sync UI 未做；旧星盘/深空/旧四列全景组件与截图撤出；`scale_lab/**`、`docs/**` 非本代理写域只读引用；历史 user-trial rc1 文档未改，rc2 复测需另记；`premium-assets` 旧非 premium 图是历史。旧 121 原 QA 已被本轮 276 取代，实际报告是 276 项（不是旧 121 充新总测）。

## 8. 与收尾相关目录（rc2）
```
studio/
  src/views/Lineage.tsx        # 新 聚焦追溯（检索优先、局部证据链、分页、键盘、hash 同步、6k 可加载）
  src/data/focusModel.ts       # 归一 Builder：Map 邻接、code 分组、hasCode、BFS/DP 工具
  src/styles-focus.css         # 聚焦追溯专属 Quiet Precision 样式 + 响应式 + 移动端
  src/styles-lineage.css       # 保留 Studio 层级上下文条 + 保守打印 CSS（含 rc2 break 调整）
  src/data/hierarchy.ts        # extended demo 静态导入（只用于内置回退/旧导出）
  src/data/hierarchy-model.json / trace-model.json  # 24 demo / R4 冻结副本（不变）
  src/views/Studio.tsx         # 原工作台 + 层级条 + 名称改聚焦追溯 + 正文档顶
  src/views/ProjectImport.tsx  # 导入 UI + App 级 session + U-20 草稿提示
  src/data/session.ts          # 本标签 sessionStorage 草稿清洗/保存
  src/data/model.ts            # R4 + CSV 导出（U-01 20列修复）
  scripts/qa.mjs               # 276 项真实 QA（A–N,S；含 6k route 注入实测）
  scripts/capture.mjs          # 重拍 docs/screenshots/premium-*.png（15张，含 6k 截图）
  scripts/sync-import-snapshots.sh
  qa-artifacts/                # qa-report.json(276)/qa-summary.json/scaleMetrics/CSV/PDF/focus-*.png/capture-summary.json
docs/screenshots/premium-*.png # 15张最终截图（旧 premium-lineage-* 已撤下）
scale_lab/**                   # 只读 6k 压测夹具/基准（不打包、不属于 studio 交付修改）
```

**一句话**：rc2 旗舰把旧全图改成「聚焦追溯」——首屏搜索+分页结果，选中后只展示真实局部上下游/代码链；真实 6k 夹具下 boot **477ms**、搜索 **15ms**、高扇出 HLR-0007 详情 **22ms / DOM 603 / 下游 343 分页20行**；最终 QA **276/276**，模型哈希 `524f4012…716e39` / `e1b79708…36f7` 不变。integration 加入 `model.demo` 条件化/动态默认后重新构建：dist SHA-256 `e67e31ac…a0f006`（1,077,141 B），demo QA 仍 **276/276**。
