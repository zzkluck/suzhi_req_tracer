# 真实输入平台 Phase 1 · 真实服务端到端验收记录（2026-12-22）

本记录是 `feat/platform-integration` 集成后在本机 **macOS arm64 / Python 3.14.6 / Node v24.13.0 / npm 11.12.1 / CMake 4.3.3 / Ninja 1.13.2** 上实际运行的结果；不是单元测试推断，也不是在 FakePipeline 上跑出的数字。数据目录、服务进程均为本次验收自建（仅使用 `/tmp/tw-int-e2e-run` 临时目录与自有 PID，验收结束停掉两个自有服务）。

## 1. 被验收的真实服务

```bash
(cd studio && npm_config_cache=/tmp/tw-int-npm-cache npm ci --no-audit --no-fund && npm run build)
# rc 0；dist/index.html 1,071.05 kB；生成 ignored studio/dist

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
| `ADM Real Input Acceptance`（`prj_4fe2475d9c2e779c`） | zip 归档上传 `cmake-adm.zip`，`preset=adm-core`，`displayName=ADM archive upload` | `targetsTotal 1 / targetsIncluded 1 / translationUnits 8 / headers 1 / generated 0 / excluded 0 / uniqueSourceFiles 9`；generator `Ninja`、buildType `Release`、CMake `4.3.3` | `4 / 8 / 12 / 25` | `12 / 10 / 2 / 83.3 / 14 / 1 / 15 / 1`；levels `{top:4, high:8, low:12, links:25, traceGaps:1, issues:0}` |
| `ADM Source Path Acceptance`（`prj_8f2c8f3f00f1bf3a`） | 白名单 `sourcePath=examples/cmake-adm`，`preset=adm-core` | 同上（同一 summary） | `4 / 8 / 12 / 25` | 同上 |
| `ACME Flight Controller Acceptance`（`prj_9c467bb8ce82aedc`） | 脚本生成的 ACME 前缀 CMake 工程 zip 上传 | `targetsTotal 2 / targetsIncluded 1 / translationUnits 1 / headers 1 / generated 0 / excluded 1 / uniqueSourceFiles 3` | `1 / 2 / 3 / 4` | `3 / 1 / 2 / 33.3 / 1 / 1 / 2 / 1`；levels `{top:1, high:2, low:3, links:4, traceGaps:1, issues:0}` |

- 需求 CSV 以原始字节 decode UTF-8 提交（保留 BOM 与 CRLF）；脚本还校验 `data/projects/<pid>/requirement-snapshots/<rid>/files/{top,high,low,links}.csv` 落盘字节与提交字节逐字节相等，以及 `RequirementSnapshot.counts` 和 `files[].sha256/bytes`。
- ADM 激活证据 `ev_f6fe1482b00a545a`：模型输出 `demo:false`、`project.name="ADM Real Input Acceptance"`；base `trace-model.json` 80,313 B、extended 141,438 B、overlay `hierarchy-overlay.json` 57,943 B。`/studio/<pid>/trace-model.json`、`/studio/<pid>/trace-model.extended.json`、`/studio/<pid>/hierarchy-model.json` 与 `/studio/<pid>/hierarchy-demo.json` 均与磁盘制品逐字节相等（SHA-256：base `aecd853c…7c8a7d`、extended `ee335c47…c691d4`、overlay `bd5628ae…37708`）；`GET .../model?kind=base|extended|hierarchy&download=1` 与之一致，下载头含 attachment。
- `/studio/<pid>/index.html` 是构建出的真实 `studio/dist/index.html`；`/studio/<pid>/` 重定向后 HTTP 200。
- 三项目同时存在（`GET /api/projects` 3 项且均有 `activeSummary`）；跨项目 evidence ID 访问/取模型/比较 diff 返回 404；各项目模型互不串数据：ADM 输出不含 `ACME-`，ACME 的 base/extended/overlay 原始字节均不含 `SSY`，overlay requirement IDs 恰为 `ACME-TOP-001, ACME-HLR-001, ACME-HLR-002, ACME-SRS-001, ACME-SRS-002, ACME-SRS-003`。

## 3. 真实 diff 端点结果（同一真实服务，真实第二构建）

在 `ADM Real Input Acceptance` 项目上再提交第二份需求快照（label `ADM 基线 B（LLR-003 修订）`，baseline `ADM-SYNTHETIC-1.1`；仅把 `SSY-LLR-003` 正文末尾追加 `【验收差异注入：修订】`，保留 BOM/CRLF；其余三份与第一版相同，校验计数仍 `4/8/12/25`），构建第二证据 `ev_3523dad2990429dd`（ready，不激活；`generatedAt=2026-12-22T00:00:02Z`，第一版为 `…01Z`）。

`GET /api/projects/prj_4fe2475d9c2e779c/evidence-revisions/ev_f6fe1482b00a545a/diff/ev_3523dad2990429dd` → **HTTP 200**，`schemaVersion=traceweave.baseline-diff/v1`：

- `summary`: `requirementsAdded 0, requirementsRemoved 0, requirementsChanged 1, linksAdded/Removed/Changed 0, codeLocationsAdded/Removed/Changed 0, totalChanges 1, suspectCandidateCount 3`。
- `requirements.changed[0]`: `id SSY-LLR-003`、`title 压力高度 ISA 解算与四舍五入`、`changedFields ["text"]`；`changes.text.old` 为原正文、`changes.text.new` 为追加标记后的正文（完整值，不是文本 patch）。
- `suspectCandidates.status = machine-candidates-unconfirmed`，3 条均 `status:"unconfirmed"`、均未输出 `invalid`：
  1. `hierarchy-link` · `hierarchy-link-endpoint-substantive-change` · `SSY-HLR-002 --refines--> SSY-LLR-003` · trigger `downstream / SSY-LLR-003 / ["text"]`（id `suspect-0001`，`relationKey ["SSY-HLR-002","SSY-LLR-003","refines"]`）。
  2. `code-location` · `code-location-requirement-substantive-change` · `SSY-LLR-003 → src/adm_altitude.c · adm_altitude_step (@satisfies)`。
  3. 同规则 · `SSY-LLR-003 → src/adm_altitude.c · adm_pressure_to_altitude_ft (@satisfies)`。
- 反向 diff（`ev_b → ev_a`）旧/新互换；同版本（`ev_b → ev_b`）`totalChanges 0 / suspectCandidateCount 0`；跨项目 `to` 为 ACME 证据返回 404 `NOT_FOUND`。
- **只读验证**：调用 diff 前后 `GET /api/projects/<pid>` 完全相等（active 仍 `ev_f6fe1482b00a545a`，仅它 `isActive:true`，快照 B 仍 `staged`），`GET .../audit` 数组与条数不变，两版 `trace-model.extended.json` 文件字节不变。

## 4. 停服重启持久性

对同一 `/tmp/tw-int-e2e-run/data` 停止真实服务进程并重启后运行 `real_acceptance.py verify-restart`：

- `ok: true`；三个项目（`prj_4fe2475d9c2e779c`, `prj_8f2c8f3f00f1bf3a`, `prj_9c467bb8ce82aedc`）仍存在，active evidence ID 均为原值；`trace-model.json`、`trace-model.extended.json`、`hierarchy-model.json` 的 SHA-256 与重启前完全一致；审计条数 `10 / 7 / 7`、版本数 `1源+2快照+2证据 / 1+1+1 / 1+1+1` 保留；重启后再次调用真实 diff 端点仍返回同一 summary（`requirementsChanged 1 / suspectCandidateCount 3`）。

## 5. 真实浏览器验收（`browser_acceptance.mjs`，Playwright + 缓存的 Chromium headless shell）

**`BROWSER_ACCEPTANCE PASS passed=47 failed=0 total=47`**，报告 `platform/tests/e2e/artifacts/browser-acceptance-report.json`。每个浏览器上下文单独监听 console/pageerror/requestfailed/response≥400：

| 上下文 | 检查内容 | 结果 |
|---|---|---|
| 空环境真实服务（新 data-dir） | `/` 空态（无预置项目）→ 通过 UI「新建项目」创建 `Console Browser Acceptance` → 三步空/无 CTA → 真实 API 持久化 → 刷新后保留选中/描述 | 8 项 PASS；网络请求 14 次全本地；console error 0、pageerror 0、失败/4xx 0 |
| 已填充真实服务——项目中心 `/` | 三个真实项目列出、选中 `ADM Real Input Acceptance`、详情/描述/ID、CTA `href=/studio/prj_4fe2475d9c2e779c/index.html target=_blank rel含noopener`、2 证据/2 快照/1 源码、`83.3% / 10 of 12`、差异默认 active→第二就绪版本、点击比较显示 `总变化 1 条` / `疑似候选 3 条`、展开 `SSY-LLR-003` 旧/新正文（新含修订标记、旧不含）、3 条候选均未确认且无 invalid/批准按钮、triggers/规则详情、查看 diff 前后 active/审计不变 | 17 项 PASS；网络请求 7 次全本地；console error 0、pageerror 0、失败/4xx 0 |
| 已填充真实服务——旗舰 `/studio/prj_4fe2475d9c2e779c/index.html` | HTTP 200、标题 `SSY TraceWeave 溯织 · 需求—代码追溯`、`.overview-project` 显示 `ADM Real Input Acceptance`、`fetch('./trace-model.json')` 为真实 `demo:false`、12 需求/83.3%、网络确有 `./trace-model.json` 请求（非内嵌回退）、总览展示真实 `SSY-LLR-003/008/099`；五个主导航（总览/追溯工作台/覆盖与缺口/聚焦追溯/证据报告）逐个点击渲染；追溯工作台默认显示真实 `SSY-LLR-003` 标题与代码锚点；证据报告显示项目名/83.3%；聚焦追溯输入 `SSY-LLR-003`→结果列表→点选需求→`data-focus-detail="req:SSY-LLR-003"` 展示局部证据链（`adm_pressure_to_altitude_ft` / `adm_altitude_step`） | 17 项 PASS；网络请求 5 次仅本平台 `/studio/<pid>/` 资源（含 runtime `trace-model.json`、`trace-model.extended.json`）；console error 0、pageerror 0、失败/4xx 0、外部请求 0 |
| 已填充真实服务——另一真实项目 + ACME | `ADM Source Path Acceptance` 总览显示自己的项目名；`ACME Flight Controller Acceptance` 总览动态显示自己的项目名 + `ACME-SRS-*`、`3 条低层需求`；runtime model `demo:false` 且原始 JSON 无 `SSY`；无 console/page 错误、无外部请求 | 5 项 PASS；网络请求 5 次全本地；console error 0、pageerror 0、失败/4xx 0 |

截图（已提交）：

- `platform/docs/preview-e2e-console.png` — 真实项目中心，ADM 项目 83.3% 与「版本差异 · 基线对比」真实结果（`总变化 1 条`，`疑似候选（未确认）3`，只读提示）。
- `platform/docs/preview-e2e-console-empty.png` — 空环境真实项目中心空态。
- `platform/docs/preview-e2e-console-full.png` — 真实控制台整页。
- `platform/docs/preview-e2e-flagship.png` — 真实旗舰总览，项目名 `ADM Real Input Acceptance`，真实 ADM 统计。
- `platform/docs/preview-e2e-flagship-lineage.png` — 真实旗舰「聚焦追溯」中聚焦 `SSY-LLR-003` 的局部证据链。

## 6. 已知边界 / 残余（与本次结果一致）

- Phase 1 没有登录、认证、RBAC、团队隔离；`actor` 只是审计标签（验收脚本传 `acceptance`/`reviewer`，不构成身份认证）。无 TLS/CSRF token/限流；默认仅回环使用。
- SQLite 单库 + 文件制品，单服务进程使用；重启后保留 ready/active/审计/快照，但重启会中断未完成 job（标 failed 不自动重跑，由用户重新发起）。无删除/GC/分页/增量导入。
- scan 会执行导入工程的 CMake 脚本（真实 configure），仅适用于可信源码；不是沙箱/容器隔离。
- 差异机器候选是确定性的保守规则输出，只是待人工复核线索，不是完整影响集、不是 invalid/验证结论；没有人工处置/确认/写回。UI 只做了精简只读展示（见 `platform/console/README.md` 边界）。
- 既有旗舰（studio）的界面外壳仍保留「合成演示数据」等演示文案及默认目标 `SSY-LLR-003`、部分 `SSY-LLR-` 前缀显示逻辑。真实 ADM 项目的动态模型/项目名/统计/五导航/聚焦均正常；ACME 项目总览与 API 正常，但旗舰「追溯工作台」默认目标不是 ACME 需求，会提示「未找到需求标识 SSY-LLR-003」，需从需求索引/命令面板另选或后续让 studio 完全泛化（本次未改冻结旗舰的规则/展示代码）。
- 本次未重跑原有 engine / hierarchy / onboarding / doors / bridges / scale_lab 全量套件；它们由 `.github/workflows/ci.yml` 原有步骤在 PR 的 GitHub Actions 中运行（见仓库根 `docs/operations/repository-verification.md` 的历史记录与本次追加的 CI 结果）。
