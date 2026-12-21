# 真实输入平台 Phase 1 · 真实服务端到端验收记录（2026-12-22）

本记录是 `feat/platform-integration` 集成后在本机 **macOS arm64 / Python 3.14.6 / Node v24.13.0 / npm 11.12.1 / CMake 4.3.3 / Ninja 1.13.2** 上实际运行的结果；不是单元测试推断，也不是在 FakePipeline 上跑出的数字。数据目录、服务进程均为本次验收自建（仅使用 `/tmp/tw-int-e2e-run` 临时目录与自有 PID，验收结束停掉两个自有服务）。

## 1. 被验收的真实服务

```bash
(cd studio && npm_config_cache=/tmp/tw-int-npm-cache npm ci --no-audit --no-fund && npm run build)
# rc 0；dist/index.html 1,077.14 kB；生成 ignored studio/dist

PYTHONPATH=platform python3 -m traceweave_platform serve \
  --host 127.0.0.1 --port <free-loopback-port> \
  --data-dir /tmp/tw-int-e2e-run/data \
  --allow-source-root "$PWD/examples" --studio-dist "$PWD/studio/dist"
```

- 没有 FakePipeline；服务通过 `traceweave_platform.ingestion` 调真实冻结 `project_import` → `engine` → `hierarchy`。
- 真实服务 `/api/health` → `{"status":"ok","service":"traceweave-platform","version":"0.2.0-alpha"}`；全新 data-dir 的 `/api/projects` 为 `{"projects":[]}`。
- 真实 API 驱动脚本：`platform/tests/e2e/real_acceptance.py`；真实浏览器脚本：`platform/tests/e2e/browser_acceptance.mjs`。复跑步骤见 `platform/tests/e2e/README.md`。

## 2. 真实 HTTP 流程结果（`real_acceptance.py full`）

| 项目 | 导入方式 | 源码扫描 summary | 需求计数 top/high/low/links | 证据 summary（requirements/covered/gaps/coveragePct/validLocations/orphanReferences/totalAnnotations/issues） |
|---|---|---|---|---|
| `ADM Real Input Acceptance`（`prj_115e8ce999518e35`） | zip 归档上传 `cmake-adm.zip`，`preset=adm-core`，`displayName=ADM archive upload`；快照 A 基线=用户提交 `FLIGHT-ACCEPTANCE-A` | `targetsTotal 1 / targetsIncluded 1 / translationUnits 8 / headers 1 / generated 0 / excluded 0 / uniqueSourceFiles 9`；generator `Ninja`、buildType `Release`、CMake `4.3.3` | `4 / 8 / 12 / 25` | `12 / 10 / 2 / 83.3 / 14 / 1 / 15 / 1`；levels `{top:4, high:8, low:12, links:25, traceGaps:1, issues:0}` |
| `ADM Source Path Acceptance`（`prj_8f2f2a814cd1e637`） | 白名单 `sourcePath=examples/cmake-adm`，`preset=adm-core`；**省略 baseline 字段**以验证真实 ingestion 的中性默认 `Imported snapshot` | 同上（同一 summary） | `4 / 8 / 12 / 25` | 同上 |
| `ACME Flight Controller Acceptance`（`prj_abae1fe058dbc1f9`） | 脚本生成的 ACME 前缀 CMake 工程 zip 上传；快照基线=`ACME-B1` | `targetsTotal 2 / targetsIncluded 1 / translationUnits 1 / headers 1 / generated 0 / excluded 1 / uniqueSourceFiles 3` | `1 / 2 / 3 / 4` | `3 / 1 / 2 / 33.3 / 1 / 1 / 2 / 1`；levels `{top:1, high:2, low:3, links:4, traceGaps:1, issues:0}` |

- 需求 CSV 以原始字节 decode UTF-8 提交（保留 BOM 与 CRLF）；脚本还校验 `data/projects/<pid>/requirement-snapshots/<rid>/files/{top,high,low,links}.csv` 落盘字节与提交字节逐字节相等，以及 `RequirementSnapshot.counts` 和 `files[].sha256/bytes`。
- ADM 激活证据 `ev_5219123f6805d151`：模型输出 `demo:false`、`project.name="ADM Real Input Acceptance"`、`project.baseline="FLIGHT-ACCEPTANCE-A"`；base `trace-model.json` 80,315 B、extended 141,440 B、overlay `hierarchy-overlay.json` 57,943 B。`/studio/<pid>/trace-model.json`、`/studio/<pid>/trace-model.extended.json`、`/studio/<pid>/hierarchy-model.json` 与 `/studio/<pid>/hierarchy-demo.json` 均与磁盘制品逐字节相等（SHA-256：base `5ece6702…6ba8bc4`、extended `9ecd00fa…83af25`、overlay `2801a97b…63e948`）；`GET .../model?kind=base|extended|hierarchy&download=1` 与之一致，下载头含 attachment。
- **基线字段来源核对**：`project.baseline` 不是前端写死；用户提交需求快照的 `baseline` → 后端 SQLite `requirement_snapshots.baseline` → `service._run_evidence_build(baseline=req["baseline"])` → `ingestion.build.build_evidence_bundle`。`baseline=None` 时 ingestion `DEFAULT_BASELINE="Imported snapshot"`（中性，不含 ADM-SYNTHETIC）；本验收已实测 `ADM Source Path Acceptance` 省略 baseline 的模型输出恰为 `Imported snapshot`，`ADM Real Input Acceptance` 为提交值 `FLIGHT-ACCEPTANCE-A`，ACME 为 `ACME-B1`。验收脚本/报告不再使用旧 demo 的 `ADM-SYNTHETIC-*`。
- `/studio/<pid>/index.html` 是构建出的真实 `studio/dist/index.html`；`/studio/<pid>/` 重定向后 HTTP 200。
- 三项目同时存在（`GET /api/projects` 3 项且均有 `activeSummary`）；跨项目 evidence ID 访问/取模型/比较 diff 返回 404；各项目模型互不串数据：ADM 输出不含 `ACME-`，ACME 的 base/extended/overlay 原始字节均不含 `SSY`，overlay requirement IDs 恰为 `ACME-TOP-001, ACME-HLR-001, ACME-HLR-002, ACME-SRS-001, ACME-SRS-002, ACME-SRS-003`。

## 3. 真实 diff 端点结果（同一真实服务，真实第二构建）

在 `ADM Real Input Acceptance` 项目上再提交第二份需求快照（label `ADM 基线 B（LLR-003 修订）`，baseline `FLIGHT-ACCEPTANCE-B`；仅把 `SSY-LLR-003` 正文末尾追加 `【验收差异注入：修订】`，保留 BOM/CRLF；其余三份与第一版相同，校验计数仍 `4/8/12/25`），构建第二证据 `ev_6b235cd3d726ff54`（ready，不激活；`generatedAt=2026-12-22T00:00:02Z`，第一版为 `…01Z`）。

`GET /api/projects/prj_115e8ce999518e35/evidence-revisions/ev_5219123f6805d151/diff/ev_6b235cd3d726ff54` → **HTTP 200**，`schemaVersion=traceweave.baseline-diff/v1`：

- `summary`: `requirementsAdded 0, requirementsRemoved 0, requirementsChanged 1, linksAdded/Removed/Changed 0, codeLocationsAdded/Removed/Changed 0, totalChanges 1, suspectCandidateCount 3`。
- `requirements.changed[0]`: `id SSY-LLR-003`、`title 压力高度 ISA 解算与四舍五入`、`changedFields ["text"]`；`changes.text.old` 为原正文、`changes.text.new` 为追加标记后的正文（完整值，不是文本 patch）。
- `suspectCandidates.status = machine-candidates-unconfirmed`，3 条均 `status:"unconfirmed"`、均未输出 `invalid`：
  1. `hierarchy-link` · `hierarchy-link-endpoint-substantive-change` · `SSY-HLR-002 --refines--> SSY-LLR-003` · trigger `downstream / SSY-LLR-003 / ["text"]`（id `suspect-0001`，`relationKey ["SSY-HLR-002","SSY-LLR-003","refines"]`）。
  2. `code-location` · `code-location-requirement-substantive-change` · `SSY-LLR-003 → src/adm_altitude.c · adm_altitude_step (@satisfies)`。
  3. 同规则 · `SSY-LLR-003 → src/adm_altitude.c · adm_pressure_to_altitude_ft (@satisfies)`。
- 反向 diff（`ev_b → ev_a`）旧/新互换；同版本（`ev_b → ev_b`）`totalChanges 0 / suspectCandidateCount 0`；跨项目 `to` 为 ACME 证据返回 404 `NOT_FOUND`。
- **只读验证**：调用 diff 前后 `GET /api/projects/<pid>` 完全相等（active 仍 `ev_5219123f6805d151`，仅它 `isActive:true`，快照 B 仍 `staged`），`GET .../audit` 数组与条数不变，两版 `trace-model.extended.json` 文件字节不变。

## 4. 停服重启持久性

对同一 `/tmp/tw-int-e2e-run/data` 停止真实服务进程并重启后运行 `real_acceptance.py verify-restart`：

- `ok: true`；三个项目（`prj_115e8ce999518e35`, `prj_8f2f2a814cd1e637`, `prj_abae1fe058dbc1f9`）仍存在，active evidence ID 均为原值（`ev_5219123f6805d151` / `ev_bdf20a18b6eecd8c` / `ev_2a0d4031e50b565c`）；`trace-model.json`、`trace-model.extended.json`、`hierarchy-model.json` 的 SHA-256 与重启前完全一致；审计条数 `10 / 7 / 7`、版本数 `1源+2快照+2证据 / 1+1+1 / 1+1+1` 保留；重启后再次调用真实 diff 端点仍返回同一 summary（`requirementsChanged 1 / suspectCandidateCount 3`）。

## 5. 真实浏览器验收（`browser_acceptance.mjs`，Playwright + 缓存的 Chromium headless shell）

**`BROWSER_ACCEPTANCE PASS passed=67 failed=0 total=67`**，报告 `platform/tests/e2e/artifacts/browser-acceptance-report.json`（`ok:true`，`ranAt 2026-12-21T17:33:11.187Z`）。每个浏览器上下文单独监听 console/pageerror/requestfailed/response≥400：

| 上下文 | 检查内容 | 结果 |
|---|---|---|
| 空环境真实服务（新 data-dir） | `/` 空态（无预置项目）→ 通过 UI「新建项目」创建 `Console Browser Acceptance` → 三步空/无 CTA → 真实 API 持久化 → 刷新后保留选中/描述 | 8 项 PASS；网络请求 14 次全本地；console error 0、pageerror 0、失败/4xx 0 |
| 已填充真实服务——项目中心 `/` | 三个真实项目列出、选中 `ADM Real Input Acceptance`、详情/描述/ID、CTA `href=/studio/prj_115e8ce999518e35/index.html target=_blank rel含noopener`、2 证据/2 快照/1 源码、`83.3% / 10 of 12`、差异默认 active→第二就绪版本、点击比较显示 `总变化 1 条` / `疑似候选 3 条`、展开 `SSY-LLR-003` 旧/新正文（新含修订标记、旧不含）、3 条候选均未确认且无 invalid/批准按钮、triggers/规则详情、查看 diff 前后 active/审计不变 | 18 项 PASS；网络请求 7 次全本地；console error 0、pageerror 0、失败/4xx 0 |
| 已填充真实服务——旗舰 `/studio/prj_115e8ce999518e35/index.html`（`demo:false`） | HTTP 200、标题含 `SSY TraceWeave`、`.overview-project`=`ADM Real Input Acceptance`、runtime `trace-model.json` 为 `demo:false` 12 需求/83.3%、确有 `./trace-model.json` 请求无回退；页头 `.snapshot-pill` 显示真实项目名+`FLIGHT-ACCEPTANCE-A` 且 `.demo-pill` 0；无 `合成演示/DO-178C Level C` 标签；总览/追溯工作台/覆盖与缺口/聚焦追溯/证据报告五视图逐项渲染，默认选中真实 `SSY-LLR-003` 与代码锚点；证据报告显示项目名/83.3%/基线并标本地导入非认证；聚焦追溯搜索并选中 `SSY-LLR-003` 展示 `adm_pressure_to_altitude_ft`/`adm_altitude_step` 局部证据链，页脚为当前项目 extended 快照 | 27 项 PASS；网络请求 5 次仅本平台 `/studio/<pid>/`（runtime `trace-model.json`、`trace-model.extended.json`）；console error 0、pageerror 0、失败/4xx 0、外部请求 0 |
| 已填充真实服务——另一真实项目 + ACME 旗舰 | `ADM Source Path Acceptance` 总览显示自身项目名且基行为中性 `Imported snapshot`（无合成标签）；`ACME Flight Controller Acceptance` 总览/页头显示自身项目名+`ACME-B1`、`ACME-SRS-*` 与 `3 条低层需求`、无合成演示标签；runtime `demo:false` 原始 JSON 无 `SSY`。**点击「追溯工作台」不传路由：动态默认选中 `ACME-SRS-001`（.evidence-card data-requirement / .req-id 文本一致）、显示标题 `Increment` 与真实源码 `src/engine.c` 的 `acme_next` `@satisfies ACME-SRS-001`，无「未找到需求标识 SSY-LLR-003」**；ACME 五视图逐个可渲染且无错误合成标签/未找到 SSY 提示；聚焦追溯动态示例含 `ACME-SRS-001`；ACME 证据报告显示项目名/基线非合成 | 14 项 PASS；网络请求 6 次全本地；console error 0、pageerror 0、失败/4xx 0 |

截图（已提交）：

- `platform/docs/preview-e2e-console.png` — 真实项目中心，ADM 项目 83.3% 与「版本差异 · 基线对比」真实结果（`总变化 1 条`，`疑似候选（未确认）3`，只读提示）。
- `platform/docs/preview-e2e-console-empty.png` — 空环境真实项目中心空态。
- `platform/docs/preview-e2e-console-full.png` — 真实控制台整页。
- `platform/docs/preview-e2e-flagship.png` — 真实旗舰总览，项目名 `ADM Real Input Acceptance`，真实 ADM 统计，页头显示 `ADM Real Input Acceptance · 基线 FLIGHT-ACCEPTANCE-A`，无合成演示标签/徽标。
- `platform/docs/preview-e2e-flagship-lineage.png` — 真实旗舰「聚焦追溯」中聚焦 `SSY-LLR-003` 的局部证据链。
- `platform/docs/preview-e2e-flagship-acme.png` — 真实 ACME（非 SSY 前缀）旗舰总览：`ACME Flight Controller Acceptance` / `ACME-B1` / `ACME-SRS-*`，无合成标签。
- `platform/docs/preview-e2e-flagship-acme-studio.png` — 真实 ACME 旗舰「追溯工作台」默认：`ACME-SRS-001` / `Increment` / `src/engine.c` / `acme_next` 与 `@satisfies ACME-SRS-001`，无「未找到 SSY-LLR-003」。

- 原旗舰 **demo QA 276/276** 仍通过：重新 `npm run build` 后对 `studio/dist`（4319）跑 `CHROME_BIN=… node studio/scripts/qa.mjs` → `276/276 checks passed; failed=0; consoleErrors=0; legacy=121/121`（`scale_lab/build` 由 `scale_lab/scale_data/generate.py` 重新生成，ignored）。`model.demo===true` 时所有旧标签/默认 `SSY-LLR-003` 保持；`demo:false` 时才走真实模式。

## 6. 已知边界 / 残余（与本次结果一致）

- Phase 1 没有登录、认证、RBAC、团队隔离；`actor` 只是审计标签（验收脚本传 `acceptance`/`reviewer`，不构成身份认证）。无 TLS/CSRF token/限流；默认仅回环使用。
- SQLite 单库 + 文件制品，单服务进程使用；重启后保留 ready/active/审计/快照，但重启会中断未完成 job（标 failed 不自动重跑，由用户重新发起）。无删除/GC/分页/增量导入。
- scan 会执行导入工程的 CMake 脚本（真实 configure），仅适用于可信源码；不是沙箱/容器隔离。
- 差异机器候选是确定性的保守规则输出，只是待人工复核线索，不是完整影响集、不是 invalid/验证结论；没有人工处置/确认/写回。UI 只做了精简只读展示（见 `platform/console/README.md` 边界）。
- 既有旗舰已按 `model.demo===true` 条件化：demo 快照保留旧「合成演示」徽标/页脚与 `SSY-LLR-003` 默认；真实 `demo:false` 项目显示真实项目名+用户/中性基线、`当前项目快照 / 本地导入 · 非认证证据`，无合成演示标签；默认目标由 `defaultStudioTarget(model)` 从已加载模型推导（模型确实含 `SSY-LLR-003` 时保留旧默认；否则按需求顺序选首个有 linked 代码锚点的需求，无锚点则首条需求，空模型返回 null 显示「当前项目快照没有可展示的需求」空态）；ID 显示/评论 token 高亮/Orphan 判断/Lineage 示例/命令面板均按模型动态，不依赖 `SSY-LLR-` 前缀。仅剩独立「导入项目」离线 onboarding 示例页（`ProjectImport`/`onboardingDemo`）仍是内置合成示例且明确标注演示，不读取当前真实模型，不属真实项目快照视图；本次未改该独立示例的静态内容。
- 本次未重跑原有 engine / hierarchy / onboarding / doors / bridges / scale_lab 全量套件；它们由 `.github/workflows/ci.yml` 原有步骤在 PR 的 GitHub Actions 中运行（见仓库根 `docs/operations/repository-verification.md` 的历史记录与本次追加的 CI 结果）。
