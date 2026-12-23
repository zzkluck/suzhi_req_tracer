# r8 平台自管理基线验证记录

本记录对应 **2026-12-23** 的 r8 内部工程工具候选。它是可复核的构建/测试记录，不是认证、独立验证、签批或工具资格证据。

## 1. 冻结输入与真实 CI

| 项 | 实际值 |
| --- | --- |
| 源码提交 | `92a8578c7a91a6e7ca29a62fe3d463c1ca927667`（`main`） |
| GitHub Actions run | [51254147472](https://github.com/zzkluck/suzhi_req_tracer/actions/runs/51254147472)，`CI`，`completed/success` |
| 工作流/作业 | `CI` / `python-core (Python 3.12)`；`frontend-build` 的 web、studio、vscode-extension 三个作业也全部 success |
| 运行来源 | repository `zzkluck/suzhi_req_tracer`，ref `refs/heads/main`，runId `51254147472`，runAttempt `1`，producer `github-actions`，runnerOs `Linux`，Python `3.12.16` |
| 报告生成时间 | `2026-12-23T05:14:32.477Z` |
| CI `sourceDigest` | `sha256:96b2681dd29bd1ab931c295c6644d3d760c824100827ddd90fb05ca145cf8135` |
| 上传工件 | artifact `traceweave-ci-verification`：`junit-python.xml` 223233 B，SHA-256 `fb1234c312e20158903c94d72d38b504a0fd58cb8e7b7914fa0829b0b6b5072f`；`verification-metadata.json` 2961 B，SHA-256 `1ec09e4ea84851a00c3fbbd8ef44847b740faf7da96f3ed466cc0545a988a657` |
| 原始套件 | 13 个 raw suite：engine、hierarchy、project-import、onboarding、doors、doors-sync、doxygen-tools、bridge-doxygen-xml、gtest-research、scale-lab、platform、platform-ingestion、packaging-pilot |
| 机器结果 | **1058/1058 passed；failed=0、error=0、skipped=0**；其中 615 个用例静态映射到需求，443 个背景/未映射用例不计为任何需求通过 |

生成器不是直接信任工作树摘要：Windows 工作树可能有 CRLF，而同提交的 Git blob 是 LF。`tools/self_baseline/build.py` 先以 `git archive HEAD` 物化提交字节并核对其 `sourceDigest` 与 CI metadata 完全一致；不一致会拒绝生成。本次物化摘要与上表相同。

## 2. 真实自管理需求与标注闭环

需求来自冻结的 `requirements/self/`：TOP 9、HLR 31、LLR 169、links 200；每层连通、ID 全局唯一、无悬空/重复。分类保持经批准的基线口径：

| 类别 | LLR 数 | 占 169 |
| --- | ---: | ---: |
| 正常 Python 已实现 | 119 | 70.41% |
| `【前端验证未接入】` | 15 | 8.88% |
| `【计划】` | 22 | 13.02% |
| `【非目标·未来资格】` | 7 | 4.14% |
| `【待验证债务】` | 6 | 3.55% |
| **显式不计入通过口径的缺口合计** | **50** | **29.59%** |

实际标注与结果：

- 119 条正常 Python LLR 全部有真实生产 Python 函数/类 docstring `@satisfies` 锚点，并由真实 unittest 方法的 `@verifies` 映射到该次全绿 CI 的 JUnit 用例；119 条映射需求全部 `passed`（`failed=0、pending=0`）。即正常 Python LLR 中具备“实现锚点 + 实际 CI passed 验证”的比例为 **119/119 = 100%**；相对全部 169 条 LLR 为 **119/169 = 70.41%**。
- 实现口径只由 `@satisfies` 得到：`covered=119`、`gaps=50`、`coveragePct=70.4`、`validLocations=382`、`issues=0`、`orphanReferences=0`。`@verifies`/JUnit 用例不进入 `codeLocations`、不改变 `covered/gaps/coveragePct`。
- 验证口径独立：`mappedRequirements=119`、`passedRequirements=119`、`failedRequirements=0`、`pendingRequirements=0`；`testCasesTotal=1058`、`passed=1058`、`failed=0`、`error=0`、`skipped=0`、`mappedCases=615`、`unmappedCases=443`。只有所有静态映射均有用例结果且全部 `passed` 的需求才计入通过；静态有 link 但未运行、仅 skipped、failed/error 均按 pending/failed 处理。
- 新增自管理实现（多语言 scanner、报告导入、内置项目/只读/复制、验证视图）在 r8 中真实落地并由本次 CI/自检/回归测试覆盖；但需求分类文件保持冻结，这些能力对应的 LLR 仍保留 `【计划】`/`【前端验证未接入】`等标签，**不追溯计入上述 119 条通过口径**。这使演示有真实、可核查的 50 条缺口，而不是删除或浪漫化债务。
- JS/TS `@satisfies` 识别能力已实现，但本次未给 Studio/Console 前端逐条添加需求锚点，前端浏览器结果也未作为 `@verifies`/JUnit 进入此验证口径；旧 GTest 执行域仍是独立的可选研究/历史域，不等同于新 CI verification。

## 3. 由真实工件生成的内置只读基线

命令（从仓库根）：

```text
python tools/self_baseline/build.py \
  --junit <下载的 traceweave-ci-verification/junit-python.xml> \
  --metadata <下载的 traceweave-ci-verification/verification-metadata.json>
```

生成器经真实 `ingest` 规范化、冻结 engine 构建、hierarchy extended/overlay 和平台验证报告归一化；没有合成/手改模型。产物位于 `builtin/self_project/`：

| 项 | 实际值 |
| --- | --- |
| manifest schema / seedId | `traceweave.builtin-self-project/v1` / `self-fce178f13c8c30eca61c4538` |
| manifest SHA-256 | `60c72d2cb33a67e98e16fdffdf5687bbc2948bf1bb7461bbf57c89b6f5243840` |
| 固定内置 ID | `prj_builtin_self` / `src_builtin_self` / `req_builtin_self` / `ev_builtin_self` / `ver_builtin_self` |
| 基线文件 | manifest 列出 166 个文件（加 manifest 共 167 个）；源快照仅含 155 个受控 self 输入，manifest/证据/README 不计入源码摘要 |
| 模型 | `demo:false`；base 3429029 B SHA-256 `73b4936eb3e65c8d168ba61627e797b60b96f24ac53d956b2fce1a1fc4ba3ac8`；extended 3903510 B SHA-256 `d38be9ce35cbe57fdd847649209ff408e3b3cc5fee998383d76be5272e41d0f6` |
| 内置报告三件套 | 原始 `junit.xml`（与 CI 字节相同）、规范化 `metadata.json`、`normalized.json`；模型 `verification.run.reportSha256` 与 JUnit 字节 SHA 一致 |

平台自身读取结果：真实 HTTP 自检发现 `prj_builtin_self` 排在项目列表首位，`builtin=true/readOnly=true/builtinKey="self"`；源码 `src_builtin_self=ready`、需求快照 `req_builtin_self=active` 且计数 9/31/169/200、证据 `ev_builtin_self=ready/isActive`，报告 `ver_builtin_self=passed`（1058/1058）。旧数据目录/旧 schema 自动升级且不覆盖用户项目/审计。内置写 API（含需求导入、源码导入、预检、构建、激活、复制以外的写路径）由服务端统一拒绝 403 `BUILTIN_PROJECT_READONLY`；复制得到独立可写深拷贝并保留自报报告与验证结果。

## 4. 旗舰与打包实测

- **旗舰真实浏览器 QA**：以重建后的单文件 `studio/dist/index.html`（7707811 B，SHA-256 `08230f0abec5e28762868c99aefc6ccea1860fd02de83658607b5f92be737e10`）运行 `node studio/scripts/qa.mjs`，真实 Edge headless：**79/79 checks passed；failed=0；consoleErrors=0**。场景包括真实内嵌自管理基线（非旧 ADM 默认）、Overview/Studio/Coverage/EvidenceReport 的 collected/old/static-only/no-tests 状态、passed/failed/error/skipped/pending/unmapped 颜色与信任文案、两口径独立、有界消息/CSV 公式注入防护、旧 ADM 页面明确为非默认参考。详细报告写于忽略目录 `studio/qa-artifacts/`；测试使用 route 注入的确定性状态夹具覆盖真实基线未出现的失败/跳过/旧模型分支。
- **旗舰构建**：Vite 重建成功；GitHub Actions `frontend-build (studio, Node 22)` 也真实构建通过。为规避本机受限令牌不能创建 esbuild 子进程的问题，本地重建使用官方 `esbuild-wasm@0.28.2` 临时桥接（仅 `.local/` 忽略的构建辅助，不在交付源码/包内）；CI 使用正常 npm 工具链，不依赖该桥接。
- **打包**：`python packaging/platform_pilot/build_pilot.py --overwrite` 产出 `release/platform-pilot/traceweave-0.2.0-alpha-pilot-r8.zip`：**6,503,896 B，SHA-256 `c5757c313eab2d26439d4cd67ef61843c8fc521956371950d750eb6196d5ec09`**，284 个 zip 条目、283 个 SHA256SUMS 条目；随包携带重建 dist 与 167 个内置资产文件。构建报告记录 `sourceCommit=92a8578…`，因生成后的基线/文档在构建时尚未提交而诚实记录 `sourceTreeDirty:true`；包内运行时源码来自该提交，基线数据的来源提交/摘要绑定则独立记录于 manifest 与 CI metadata。
- **打包回归**：真实生成资产存在时运行 `python -m unittest discover -s packaging/platform_pilot/tests -t .`：**Ran 22 tests, OK**（含 fixture 失败/升级、r8 字段校验、无 CMake/Clang 硬门禁的自检助手）。
- **随包真实自检**：从发布目录执行 `SelfCheck.cmd`（本机无系统 Python，按文档设 `TRACEWEAVE_PYTHON` 为绝对路径；包内不捆绑 Python）：**SELF-CHECK PASS — 16 项检查全部通过，约 9.2 秒**，报告保存在 `release/platform-pilot/traceweave-0.2.0-alpha-pilot-r8/selfcheck-reports/selfcheck-20261223-051828.txt`。实际通过：包完整性/SHA256SUMS 交叉校验；默认 Python 标准库无 CMake/Clang 依赖；立即种入只读内置项目；报告/模型/摘要一致；实现覆盖 119/169=70.4% 与验证 1058/1058、119 映射需求全 passed 分离；只读查询不改审计/制品；审阅包 manifest 含 verification 投影、两模型 `codeContents` 已清空（脱敏 2 个字段条目）、两次构建字节相同；复制为可写项目；6 类内置写 API 全部 403 且无副作用；副本可写新需求快照且不影响内置；副本审阅包仍保留自报验证投影且确定；同 data 重启后内置项目/副本/active/审计/只读规则保持且不重复种入。

## 5. 信任边界与已知限制

- CI 报告是**自报工件**。平台做了 XML 结构/大小/禁 DTD、用例重复、SHA-256/长度、metadata 形状、sourceDigest 与源码快照绑定等完整性核验，并记录 producer/commit/workflow/run；**未做 OIDC 身份、签名验证或执行独立性验证**。`trust="self-reported-ci-artifact"`、`signatureVerified=false` 贯穿模型、覆盖、审阅包与 UI。
- 本次只把 Python GitHub Actions 测试结果接入该验证模型；未将前端自动化测试结果或旧 GTest 执行域混入。未接认证/独立验证/DO-330 资格证据，也不主张 TQL-5 或任何符合性；如未来主张资格，仅能作为另行资格活动的 TQL-5 假设起点，需独立计划/验证/配置索引/批准。
- 50 条缺口是显式口径：前端验证未接入、计划项、未来资格非目标、待验证债务；其中部分新能力代码已在 r8 落地，但未在本基线中追溯转类/计入通过。它们不得被口头或封面表述为“已全部验证”。
- 自检/QA 证明的是包内基线的内部一致性、只读隔离和 UI 状态语义；不证明需求本身正确、测试充分、CI 报告签发者可信或产品可作适航批准。详见 [DO330-TAILORING.md](DO330-TAILORING.md)、[GAP-REGISTER.md](GAP-REGISTER.md) 与 [TRACEABILITY.md](TRACEABILITY.md)。
