# 默认自管理基线说明（SELF-MANAGEMENT）

> 适用：TraceWeave `0.2.0-alpha` Windows 内网试用包 **r8**（`traceweave-0.2.0-alpha-pilot-r8`）。
> 定位：**内部工程工具**，不主张 DO-330 / DO-178C / TQL 资格信用，不提供认证、签批、电子签名或适航批准。
> 一句话：r8 的默认内容是**随包内置的只读自管理项目**；旧 ADM 合成样例只保留为非默认 legacy 参考/回归夹具，不再是默认内容或默认自检路径。

## 1. 默认内容是什么

- 包根目录内置 `builtin/self_project/`：由仓库自管理基线生成器从 `requirements/self/`（TOP 9 / HLR 31 / LLR 169 / links 200）、`docs/self/`（本文档、追溯指南、缺口登记、裁剪说明）、真实源码/测试标注以及**真实的 CI 自报验证工件**生成的可校验资产目录。它带版本化 `seedId`、逐文件 SHA-256 清单和源码快照摘要。
- 平台启动（`Start-TraceWeave.cmd` / `tools/pilot_launcher.py`）时把包内 `builtin/self_project/` 交给本地服务；后端加载器先校验每个文件的路径包含、非符号链接、大小、SHA-256、源码快照摘要和验证工件哈希，再种入固定 ID 的**只读**项目：
  - 项目 `prj_builtin_self`（`builtin=true`、`readOnly=true`、`builtinKey="self"`）；
  - 源码版本 `src_builtin_self`、需求快照 `req_builtin_self`（计数 TOP 9 / HLR 31 / LLR 169 / links 200）、证据版本 `ev_builtin_self`（`ready` 且为当前 `active`）、随包验证报告（报告 ID 以包内 manifest 为准，通常为 `ver_builtin_self`）。
- 内置基线加载失败（缺失、损坏、哈希不符）时，后端只记警告并跳过种入，不会让平台崩溃，也不会破坏已有用户项目；但默认只读项目会缺失。此时请重新完整解压 r8 包，或按第 6 节重新构建。
- 同一 `seedId` 重复启动是幂等的（不重复种入、不重复写审计）；基线升级时只替换内置项目自身的文件/子行，**绝不修改、重命名或删除任何用户项目、用户快照或激活指针**。
- 已有用户项目（例如你以前手动导入的 ADM 项目）不会被迁移、改写或删除；它们仍是普通可写项目。

包内 `MANIFEST.json` 的 `builtinSelfBaseline` 声明了本包内置基线的 `seedId`、需求计数、验证报告 ID、只读/可复制属性与信任边界；`manifest.json`/`builtin/self_project/` 是实际资产。

## 2. 打开包后马上能看到什么

1. 运行 `SelfCheck.cmd`（或 `tools\pilot_selfcheck.py`）：**默认 r8 自检只需要 Python 3.10+ 标准库**，不要求 CMake、Ninja 或 Clang，也不会执行任何业务源码或运行旧 ADM 样例。它验证包完整性、服务启动、内置项目立即可见、只读/复制、审阅包脱敏与确定性、审计不变、重启持久化等（详见 `VERIFY.md`）。
2. 运行 `Start-TraceWeave.cmd`：项目中心默认列出内置只读项目 `prj_builtin_self`。它带有：
   - 自管理需求基线的源码快照、需求快照、证据版本与自报 CI 验证报告；
   - 实现覆盖口径（仅 `@satisfies` 代码锚点）与独立的验证结果口径；
   - 可下载的只读审阅质量包 ZIP（manifest 含 verification 统计，默认移除 `codeContents` 源码正文）。
3. 内置项目**只读**：项目中心不提供改写入按钮。需要试验写入时复制它（接口 `POST /api/projects/prj_builtin_self/copy`，成功后返回 201，新项目 `builtin=false/readOnly=false/builtinKey=null`，拥有全新项目 ID、源码/需求/证据/报告 ID 与私有制品目录）。副本是普通可写项目，可导入、构建、激活、删除/改名等；副本的任何改动不影响内置项目，内置基线升级也不会覆盖副本。

### 只读规则（服务端强制，不依赖前端隐藏按钮）

对内置项目调用以下写路径都会返回 **HTTP 403**，错误码 `BUILTIN_PROJECT_READONLY`，`details={"projectId":"prj_builtin_self","builtinKey":"self"}`，且不产生制品/数据库/审计副作用：

- `POST /api/projects/prj_builtin_self/source-imports`（导入源码）；
- `POST /api/projects/prj_builtin_self/requirement-snapshots`（导入需求快照）；
- `POST /api/projects/prj_builtin_self/evidence-builds`（构建证据）；
- `POST /api/projects/prj_builtin_self/evidence-revisions/{eid}/activate`（激活证据）；
- `POST /api/projects/prj_builtin_self/requirement-snapshots/{rid}/activate`（激活需求快照）；
- `POST /api/projects/prj_builtin_self/verification-reports`（导入验证报告）。

仍允许（只读或复制）：项目列表/详情、模型读取、覆盖工作台、差异、验证报告列表/详情、审阅包下载、审计读取、只读源码预检 `source-inspections`，以及 `POST .../copy`。

## 3. 自管理追溯与信任边界

### 3.1 `@satisfies` 只是实现声明线索

- 生产源码（第一阶段主要是 Python，另可解析 JS/TS 的 Doxygen/JSDoc 风格标注）在函数/方法声明前写 `@satisfies TW-LLR-xxx`，平台据此统计**实现标注覆盖**（口径 A/B）：某条 LLR 是否存在有效 `@satisfies` 代码锚点。
- 它**不表示**需求正确、实现正确、测试通过、验证充分或需求已获批准；代码里写一个标注不等于该 LLR 被满足。
- 内置基线展示的 `coveragePct`/已锚定/声明缺口只针对已导入的 LLR 与源码标注对照，不把测试通过混入该口径。

### 3.2 `@verifies` + CI 结果是自报验证口径

- 测试代码（第一阶段只接 Python 测试的真实 CI 结果）在真实断言该 LLR 行为的测试方法前写 `@verifies TW-LLR-xxx`（方法级多对多）；只有该 LLR 至少有一个静态 `@verifies` 链接、且其映射测试的全部有效结果均为 `passed` 时，验证口径才把该 LLR 计为 `passed`。
- `failed` / `error` / `skipped` / `pending` / 未映射 / 未采集（`not-collected`） / 无测试（`no-tests`）都不计 `passed`；平台不会删除已有有效覆盖或伪造通过来凑比例。
- **信任边界**：CI 验证工件（JUnit XML + 来源元数据）由导入方**自报**。平台只校验格式、大小、用例形状、`junit.sha256`、元数据字段以及 `sourceDigest` 与源码快照内容摘要一致；**不验证工件是谁生成、是否被篡改、是否真的在 CI 跑过**，也不做数字签名、证书、可信时间戳或不可抵赖存证。
- 所有公开验证投影固定带：`trust="self-reported-ci-artifact"`、`signatureVerified=false` 及信任声明；前端与审阅包按“自报，未验证签发者”展示，不把自报 `passed` 说成独立验证或认证结论。
- 证据/覆盖/审阅包里的验证口径与实现覆盖口径**分开断言、分开展示**：验证投影不改变 `covered`/`gaps`/`coveragePct`、代码位置或孤立引用统计。

### 3.3 目标约 70%，与真实缺口

- 目标口径：**Python 已实现 LLR 中约 70% 同时具备 `@satisfies` 与 CI `passed` 的 `@verifies`**。基线正常 Python 条目为 **119 条**，即使全部真实通过，比例上限也是 `119/169 = 70.41%`（略高于 70%）；实际比例以真实 CI 结果为准，允许略高或略低。任何未标注、未映射、失败、错误、跳过、缺失或报告被拒绝的正常 Python 条目都会使实际比例低于该上限，并在项目/审阅包中如实呈现。
- 预计缺口规模（带标签 LLR，共 50 条，占 29.59%；详见仓库 `docs/self/GAP-REGISTER.md` 与 `docs/self/TRACEABILITY.md`，包内项目展示其生成快照）：

| 类别 | 标签 | LLR 数 | 占全部 169 条 LLR | 是否预期计入真实 pass |
| --- | --- | ---: | ---: | --- |
| 正常可实现 Python | 无标签 | 119 | 70.41% | 需真实 `@satisfies` + CI `passed` 的 `@verifies`；未达成按实际显示未通过/未覆盖 |
| 计划项 | `【计划】` | 22 | 13.02% | 否：已批准计划/在研，未纳入本轮真实 CI 验证 |
| 非目标·未来资格 | `【非目标·未来资格】` | 7 | 4.14% | 否：有意不做或仅未来资格假设 |
| 前端验证未接入 | `【前端验证未接入】` | 15 | 8.88% | 否：前端已实现，但第一阶段真实 CI 验证只接 Python |
| 登记待验证债务 | `【待验证债务】` | 6 | 3.55% | 否：已登记缺口，待补证 |
| **带标签缺口合计** | — | **50** | **29.59%** | 不计入 pass |

- 第一阶段明确列为验证缺口、不能计为 `passed` 的还包括：JS/TS 测试结果接入、前端真实 CI 验证、Playwright/浏览器 QA、VS Code 扩展宿主集成；以及独立红队/第三方复核、真实远端 CI 持续运行记录等债务。历史本地测试、浏览器 QA 数字或手工演示结果不替代持续真实 CI 证据。
- 即使未来比例达到约 70%，也只表示这部分 LLR 有 `@satisfies` 与自报 CI `passed` 的 `@verifies` 证据，**不表示**其余 30% 无效、工具已通过资格、需求正确、验证充分、独立验证完成或可替代适航批准。
- 不要为了凑比例删除已有有效覆盖、把计划/非目标/债务条目改标为正常、或把计划项预填为通过；能力真实落地后再按 `docs/self/TRACEABILITY.md` 第 6.4 节转类，并同步更新需求标签、缺口登记、文档与内置基线。

## 4. 旧 ADM 样例：non-default legacy only

- `samples/adm/`（源码 `source/`、四份旧格式需求 CSV、打包生成的上传用 `cmake-adm.zip`）**保留为非默认 legacy 参考/手动回归夹具**：供兼容旧 DOORS 格式/旧导入链路的对照与后续回归使用。
- r8 默认项目、默认自检、`Start-TraceWeave.cmd` 初始体验都**不再依赖**它；`SelfCheck.cmd` 不会上传它，也不要求 CMake/Ninja/Clang。旧默认 ADM 演示内容不再作为默认项目/默认模型/默认入口。
- 如确需手动试用旧样例：需在你已初始化的 CMake + Ninja + Clang 终端中启动，按 `samples/README.md` 与 `REQUIREMENTS-GUIDE.md` 的旧兼容说明操作（上传 `samples\adm\cmake-adm.zip`，预设选打包副本派生的 `adm-core-clang`；四份旧 CSV 全传时计数 `4/8/12/25`，证据摘要 `12 / 10 / 2 / 83.3% / 14 / 1`）。这些是旧合成样例的预期值，不是默认自管理基线的验收值，也不代表真实项目或认证。

## 5. 如何复核包内默认自检

在解压目录运行 `SelfCheck.cmd`（或 `python -X utf8 tools\pilot_selfcheck.py`）。它使用系统临时目录中的全新数据目录（`twself-…`），不会改动你以后使用的 `data\`，也不会联网。12 步覆盖：

1. `SHA256SUMS.txt` 全部文件哈希，并与 `MANIFEST.json` 文件清单/字节数交叉校验；校验包声明（非认证、未签名、默认内置基线、legacy ADM 非默认）。
2. 运行环境只需 Python ≥ 3.10；确认包内基线/静态产物存在；不调用 CMake/Ninja/Clang。
3. 启动器只绑定 `127.0.0.1`，健康检查与项目中心可访问。
4. `GET /api/projects` 立即可见 `prj_builtin_self`（`builtin=true`、`readOnly=true`、`builtinKey=self`，列表首位）；详情中源码 ready、需求快照 active 且计数 `9/31/169/200`、证据 ready + `isActive`、`active` 指针与 `studioUrl` 正确。
5. 随包验证报告 `passed`、全部用例 passed、无 failed/error/skipped；模型 `verification.run.reportSha256` 及 `junitSha256`/`metadataSha256`/`sourceDigest` 与报告一致；`summary.status=passed`，映射需求全部 passed、无 failed/pending；旗舰托管的 active 模型 verification 与证据模型一致；`trust=self-reported-ci-artifact`、`signatureVerified=false`。
6. 覆盖工作台：分别断言实现覆盖（总需求 209、TOP 9/HLR 31/LLR 169，LLR 已锚定/缺口/`coveragePct` 只由锚点推导）与独立验证口径（passed 需求数、用例计数、逐需求 linked+mapped、自报信任字段）；验证不改变实现口径；只读查询前后审计与内置制品不变。
7. 审阅包 ZIP：内部 `SHA256SUMS.txt`/必需文件/只读与非认证标志；两模型 `codeContents` 为空对象；`manifest.verification` 与 `manifest.statistics.verification` 一致且 `overallStatus=passed`、`trust`/`signatureVerified` 正确；重复下载字节一致且不改审计/制品。
8. `POST .../copy` → 201：副本为新 ID、`builtin=false/readOnly=false/builtinKey=null`，独立制品目录，报告摘要与信任边界保留；内置项目审计/制品/active 不变。
9. 内置项目 6 个写 API 全部 403 `BUILTIN_PROJECT_READONLY`（details 含 `projectId`/`builtinKey=self`），无新审计、无制品改动、active/详情不变。
10. 在副本上写入一份简化两列新需求快照成功（201，`staged`，计数正确），副本 active 与内置项目均不受影响。
11. 副本审阅包同样保留 verification 统计/信任字段、可重复生成、副本审计不变。
12. 停止并用同一数据目录重启：内置项目仍为列表首位且只读（写 API 仍 403），需求/证据/报告/active/审计/制品与重启前一致，未重复种入；副本及此前写入保留、仍可继续写入；覆盖与验证口径不变。

自检报告写入解压目录 `selfcheck-reports\selfcheck-<UTC 时间>.txt`。失败时保留临时现场 `twself-…` 并在报告中给出服务日志尾部；请连同报告与现场一起带回。

## 6. 如何重建内置基线与 r8 包（开发/发布人员）

**内置基线**（`builtin/self_project/`）由自管理生成器在仓库根生成：汇总 `requirements/self/`、`docs/self/`、真实源码/测试的 `@satisfies`/`@verifies` 标注及真实 CI 报告，逐文件写 `manifest.json`（`traceweave.builtin-self-project/v1`）。生成的 `builtin/self_project/` 随仓库提交；`packaging/platform_pilot/build_pilot.py` **只校验并原样复制**它，不重写其字节，也不在构建时伪造/重算验证结果。基线内容变更（需求/标注/CI 报告/文档）后必须重新生成并提交基线，再重新打包。

**r8 包**（Python 3.10+ 标准库即可打包；`--build-ui` 才需要 Node/npm）：

```powershell
# 仓库根。先确保 builtin/self_project/manifest.json 已由生成器产出并提交
python packaging/platform_pilot/build_pilot.py --build-ui --overwrite   # 需要时先重建 studio/dist
python packaging/platform_pilot/build_pilot.py --overwrite              # 复用已构建的 studio/dist 与现有 builtin
```

默认输出到 `release/platform-pilot/`：`traceweave-0.2.0-alpha-pilot-r8.zip`、`.zip.sha256`、同名 staging 目录与 `.build.json`。构建器会：

- 白名单复制运行时 Python 包（platform 后端、冻结 engine/project_import/hierarchy）、项目中心静态文件、`studio/dist`、模板与工具；排除测试、缓存、`node_modules`、旧 rc 资产。
- 校验内置基线 `manifest.json`（schema、seedId、files 非空、每个文件存在、大小与 SHA-256 匹配）后完整复制到 staging `builtin/self_project/`；**若仓库根缺少 `builtin/self_project/`，构建器会明确失败并提示先生成内置基线**，不会产出缺少默认项目的包。
- 保留 `samples/adm/` 为非默认 legacy 参考（仍生成 `cmake-adm.zip` 并在打包副本追加派生 `adm-core-clang` 预设，仓库模板不改）。
- 生成 `MANIFEST.json`（含 `builtinSelfBaseline` 声明、`defaultContent="builtin-self-management-baseline"`、legacy sample 标记与非认证/未签名标志）、`SHA256SUMS.txt`、确定性 ZIP（固定条目顺序与 2026-01-01 时间戳）及外部 `.sha256`/构建报告。
- `--timestamp` 或环境变量 `SOURCE_DATE_EPOCH` 可固定 `builtAtUtc`，使相同输入可重复比较；不会修改或覆盖 `release/` 下既有 rc 归档。

**测试**（仓库根）：

```powershell
python -m unittest discover -s packaging/platform_pilot/tests -t . -v
```

测试自带合成的最小合法 `builtin/self_project` 夹具（9/31/169/200 计数、自报 passed 报告），在临时目录构建并运行打包后的真实 HTTP 自检，不依赖真实 CI 资产或 CMake/Clang；仓库真实 `builtin/self_project` 由生成流程落地后同样直接兼容。

## 7. 边界与不主张什么

- 不自称认证、DO-330 / TQL 资格、适航批准、签批、电子签名或不可抵赖；`actor` 只是可伪造的审计标签。
- 本机单人工具：仅回环监听、无登录/RBAC/TLS/防篡改外部存证；不要把服务暴露到不可信网络。
- 自报 CI 验证结果不证明签发者、测试充分性、需求正确性或独立验证完成；SHA-256 只证明字节一致。
- 旧 ADM 样例是合成演示数据，不是真实机载软件、真实 DOORS 导出或适航证据。
- 完整缺口、计划与待验证债务见仓库 `docs/self/GAP-REGISTER.md` / `docs/self/TRACEABILITY.md`；其生成时快照随内置基线展示于项目中心与审阅包。
