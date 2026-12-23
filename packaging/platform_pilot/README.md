# TraceWeave Windows 内网试用包构建器（r8）

本目录为 **0.2.0-alpha** 本地平台生成可重复的 Windows 内网手动试用包，并维护包内启动器、自检、模板与测试。它不是仓库原有的 rc1/rc2 冻结静态发布工具，也不会改写 `release/` 下任何既有 rc 归档或 GitHub Releases。

**r8 起默认内容为随包内置的只读自管理项目**：仓库根 `builtin/self_project/`（由自管理生成器产出并随仓库提交）被构建器原样复制到 staging `builtin/self_project/`；启动器把该目录交给平台服务，服务校验后种入固定只读项目 `prj_builtin_self`（源码、需求快照 TOP 9 / HLR 31 / LLR 169 / links 200、证据与随包自报 CI 验证报告均就绪并激活）。`samples/adm/` 仅保留为非默认 legacy 参考/回归夹具。默认项目/自检/审阅只需 Python 3.10+ 标准库，不依赖 CMake、Ninja 或 Clang。

> 真实 `builtin/self_project/` 目前由 lead 在真实 CI 报告/全部标注完成后生成（生成器/CI 不在本次打包改动内）。**构建器在缺少 `builtin/self_project/manifest.json` 时会明确 `BuildError` 并拒绝出包**；单测/端到端自检使用 `tests/` 自带的合成最小合法 builtin fixture（不写入真实 `builtin/`）。

## 一条命令出包

需要 Python ≥ 3.10；`--build-ui` 需要 Node/npm，否则复用已构建的 `studio/dist`。**先确保仓库根 `builtin/self_project/manifest.json` 已生成并提交**。

```powershell
# 仓库根；已有 studio/dist 时复用，加 --build-ui 会先 npm ci && npm run build
python packaging/platform_pilot/build_pilot.py --build-ui --overwrite

# 只重建包并复用已构建的 studio/dist 与现有 builtin
python packaging/platform_pilot/build_pilot.py --overwrite
```

默认产物（`release/` 已被 git 忽略）：

- `release/platform-pilot/traceweave-0.2.0-alpha-pilot-r8.zip`
- `release/platform-pilot/traceweave-0.2.0-alpha-pilot-r8.zip.sha256`
- `release/platform-pilot/traceweave-0.2.0-alpha-pilot-r8/`（解压形态 staging，便于审阅）
- `release/platform-pilot/traceweave-0.2.0-alpha-pilot-r8.build.json`（构建报告）

`--basename` 可自定义包名/顶层目录；`--timestamp` 或 `SOURCE_DATE_EPOCH` 可固定 `builtAtUtc`；zip 条目时间戳固定为 `2026-01-01`、文件排序固定，重复构建字节可比较。包不是签名的正式 release；不要命名为冻结 rc 或覆盖已有资产。

## 包内布局

```
traceweave-0.2.0-alpha-pilot-r8/
  START-HERE.md              r8 使用说明（自检 → 启动 → 查看/复制默认内置项目 → 旧 ADM 可选）
  SELF-MANAGEMENT.md         默认自管理基线、只读/复制、@satisfies/@verifies/CI 信任边界、70% 目标与真实缺口、legacy 说明、重建方法
  REQUIREMENTS-GUIDE.md      手动导入需求（简化可选 CSV、ID,Content；旧 DOORS 兼容）
  VERIFY.md                  r8 验收表、12 步自检说明、排障、带回信息
  pilot.config.json          sourcePath 本地源码根白名单（默认 ["sources"]）
  MANIFEST.json              packageName/appVersion/源提交/构建时间；默认内容、builtinSelfBaseline、legacy 标记、文件指纹；certified/signed=false
  SHA256SUMS.txt             除自身外的全部包内文件 SHA-256（含 MANIFEST.json）
  Start-TraceWeave.cmd       双击启动器（批处理 → tools/pilot_env.cmd → pilot_launcher.py）
  SelfCheck.cmd              双击 r8 默认自检
  LICENSE, THIRD_PARTY_NOTICES.md
  builtin/self_project/      ★ 默认只读自管理基线（manifest.json + source/ + requirements/files/ + evidence/ + verification-reports/…）
                             由构建器原样复制、不重写字节；服务启动时校验并种入
  app/
    platform/traceweave_platform/...   本地平台后端（含 builtin.py/verification.py/coverage.py/review_package.py 等 .py）
    platform/console/                  项目中心静态 SPA（index.html/styles.css/app.js）
    engine/traceweave_engine/...       引擎运行时（r8 默认路径不执行扫描/引擎命令，但平台导入链需要其包可导入）
    project_import/traceweave_import/...  CMake File API 读取
    hierarchy/tw_hierarchy/...         三层需求组合
    studio/dist/                       构建后的旗舰静态产物
  samples/
    README.md
    adm/...                  legacy ADM 合成样例源码/四份需求 CSV/上传用 cmake-adm.zip（仅手动兼容，非默认）
  tools/
    pilot_env.cmd           只找 Python、设置 UTF-8、启动对应工具；不碰 Visual Studio/PATH/编译器
    pilot_launcher.py       回环启动、--builtin-dir 传入包内基线、sourcePath 白名单、端口回退、实例锁、浏览器打开
    pilot_selfcheck.py      r8 默认自检（真实 HTTP；无 CMake/Clang 门禁；内置只读/复制/审阅/重启全链路）+ 报告
```

运行时 `app/` 作为冻结包根：`platform/traceweave_platform/ingestion/_frozen.py` 仍按 `Path(__file__)` 相对定位 `engine/`、`project_import/`、`hierarchy/`。不打包 `node_modules`、测试、`__pycache__`、`.git`、旧 rc 发布文档/演示截图；也不内置 Node/npm/Git/CMake/编译器运行时。

## 构建器（build_pilot.py）行为

1. **先校验再清理输出**：要求全部模板（含 `SELF-MANAGEMENT.md`）存在；`_load_builtin_source()` 对仓库根 `builtin/self_project/` 做基本 fail-fast：目录与 `manifest.json` 存在、有效 UTF-8 JSON、`schemaVersion=traceweave.builtin-self-project/v1`、合法 `seedId`/`builtinKey`、`sourceRevision/requirementSnapshot/evidenceRevision` 为对象、`files` 非空；逐项校验相对 POSIX 路径（不含 `..`/盘符/反斜杠/隐藏项）、SHA-256 格式、大小、文件存在、非符号链接、位于基线目录内、实际大小与 SHA-256 匹配。缺失时给出明确 `BuildError`（提示先生成内置基线），不会产出缺少默认项目的包。完整语义校验仍由平台加载器种入时执行。
2. **白名单复制**：`platform/traceweave_platform`、`engine/traceweave_engine`、`project_import/traceweave_import`、`hierarchy/tw_hierarchy` 的 `.py`；`platform/console/{index.html,styles.css,app.js}`；`studio/dist` 全部文件；`templates/` 全部（排除缓存）；`LICENSE`/`THIRD_PARTY_NOTICES.md`。
3. **原样复制内置基线**：`builtin/self_project/**` → staging `builtin/self_project/`，校验复制数量 = manifest 列出文件数 + 1（manifest 自身）且 manifest 字节不变；不修改任何基线字节，不在基线内追加预设。
4. **legacy ADM 保留**：`samples/adm/source` 在 staging 副本中追加派生 Ninja+Clang 预设 `adm-core-clang`（仅 `CMAKE_C_COMPILER=clang`，继承 `adm-core`，不改模板/仓库原预设），生成 `samples/adm/cmake-adm.zip`；在 MANIFEST `sample` 中标 `legacy=true`、`default=false`。
5. **MANIFEST/SHA256SUMS**：`files` 列出除 `MANIFEST.json`/`SHA256SUMS.txt` 外的每个文件（路径/字节数/SHA-256）；`builtinSelfBaseline` 记录 `seedId`、项目 ID、需求计数、验证报告 ID、`readOnly=true`、`copyAllowed=true`、`trustBoundary={verification:"self-reported-ci-artifact", signatureVerified:false}`；`defaultContent="builtin-self-management-baseline"`；`readOnlyEvidence=true`、`certified=false`、`signed=false`、`bundlesRuntime=false`。`SHA256SUMS.txt` 覆盖除自身外全部文件（含 MANIFEST.json）。
6. **确定性 ZIP 与报告**：`_write_checksum_file`、`_bundle_timestamp`、`_deterministic_zip`；写 `*.zip.sha256` 与 `.build.json`（含 `builtinBaseline` 摘要、`archiveSha256`、条目数等）。

## 模板与写入范围

| 路径 | 说明 |
| --- | --- |
| `build_pilot.py` | 白名单复制、内置基线校验/原样复制、legacy 样例 zip、MANIFEST/SHA256SUMS、确定性 zip 与报告。 |
| `templates/SELF-MANAGEMENT.md` | r8 默认自管理基线权威用户说明：只读/复制、`@satisfies`/`@verifies`/CI 自报信任边界、70% 目标与真实缺口 50 条、legacy ADM 边界、重建/复核。 |
| `templates/START-HERE.md`, `VERIFY.md` | r8 默认自管理路径的用户手册、验收/手动走查/排障；旧 ADM 仅作可选 legacy 章节。 |
| `templates/REQUIREMENTS-GUIDE.md` | 手动导入需求 CSV 填表指南；r8 默认内置项目无需填表，顶部有说明。 |
| `templates/SelfCheck.cmd`, `Start-TraceWeave.cmd`, `tools/pilot_env.cmd` | 纯 ASCII 批处理入口（入包归一为 CRLF）；只找 Python 并启动对应 `.py`，**从不调用 vcvars/vswhere、不修改 PATH、不选择编译器/生成器**。`TRACEWEAVE_PYTHON` 可覆盖 Python；测试可设 `TRACEWEAVE_NO_BROWSER=1`/`TRACEWEAVE_NO_PAUSE=1`。r8 默认不需要开发终端；只有手动导入 legacy ADM/真实源码时才需自行准备好工具链。 |
| `templates/tools/pilot_launcher.py` | 标准库启动器；仅监听 `127.0.0.1`（默认 4320，占用回退临时端口）；数据写解压目录 `data/`；实例锁；`build_serve_command()` 在包内存在 `builtin/self_project/manifest.json` 且未设 `TRACEWEAVE_BUILTIN_DIR` 时向 `serve` 追加 `--builtin-dir <root>/builtin/self_project`，并逐一传 `--allow-source-root`；`--ready-file`/`--stop-file` 仅供自检生命周期。默认 `print_environment` 说明默认路径只需 Python，CMake/Ninja/Clang 仅作可选 legacy 信息，不再告警为默认失败。 |
| `templates/tools/pilot_selfcheck.py` | **r8 重写**：默认只读自管理基线真实 HTTP 自检（12 步/16 项通过点，见下）；仅需 Python；旧 ADM helpers（如 `sample_preset()`）只留给旧回归/说明，不在默认路径调用。 |
| `templates/samples/**` | legacy ADM 合成源码/四份旧格式 CSV/说明；`samples/README.md` 顶部明确非默认。 |
| `tests/test_pilot.py` | 22 项纯标准库回归（原 17 项更新 + 5 项新增），含真实 HTTP 端到端打包自检。 |
| `tests/builtin_fixture.py`, `tests/package_fixture.py` | 测试专用：合成契约合法 builtin（9/31/169/200、129 passed、119 映射/119 锚点、50 缺口）与临时源码仓库根（复制真实平台运行时）用于 scratch 构建；不写真实 `builtin/`/`release/`。 |

### r8 默认自检（`pilot_selfcheck.py`）12 步

1. `SHA256SUMS.txt` 全文件哈希；`MANIFEST.json` 自身哈希 + `files` 路径/字节数/SHA-256 与清单交叉一致；声明非认证/未签名、`defaultContent` 与内置基线路径/信任边界、legacy sample 非默认。
2. Python ≥ 3.10；静态产物与 `builtin/self_project/manifest.json` 存在；显式不要求 CMake/Ninja/Clang。
3. 启动器仅回环；健康检查/版本、项目中心首页与 `app.js`。
4. `GET /api/projects` 立即有 `prj_builtin_self`（`builtin/readOnly=true`、`builtinKey=self`、列表首位、activeSummary 指向内置版本）；详情中源码 ready、需求快照 active 且计数 `{"top":9,"high":31,"low":169,"links":200}`、四角色文件齐全、证据 ready/isActive、active 指针正确、随包验证报告关联。
5. 验证报告列表/详情 `passed`、全部用例 passed、failed/error/skipped=0、trust/`signatureVerified=false`；模型 `verification.run.reportSha256/junitSha256/metadataSha256/sourceDigest/commit` 与报告一致；`summary.status=passed`、`mappedRequirements` 非空且全部在 `passedRequirements`、无 failed/pending、用例与映射集合一致；证据摘要投影、旗舰托管 active 模型与证据模型一致。
6. 覆盖 `?view=all&limit=200` 实现覆盖：总需求 209、byLevel 9/31/169、LLR `annotated+gaps=169`、`coveragePct` 按 half-up 1 位由锚点推导、counts/边界声明；gaps/annotated 视图与拓扑一致。独立验证投影：`overallStatus=passed`、`status=collected`、`collected/present=true`、trust、`signatureVerified=false`、reportSha 同源、顶层与 `summary.verification` 一致；逐需求 `passed` 仅当 linked+mapped 且映射测试全部 passed；验证不混入实现覆盖数值。两次覆盖查询 summary 一致；只读查询前后审计与内置项目制品文件哈希不变。
7. 内置审阅包：ZIP 完整/无重复、内部 SHA256SUMS 全一致、flags（只读/非认证/未签名/未批准/非电子签名）、`redaction.codeContents.sourceTextIncluded=false`、两模型 `demo=false` 且 `codeContents=={}` 无非空项、`summary.html` 无脚本并展示自报边界；`manifest.verification` 与 `statistics.verification` 一致且 passed/自报；`statistics.requirementsByLevel` 9/31/169、codeContents 移除计数 ≥1；重复下载字节一致；审计与制品不变。
8. `POST .../copy` 201：副本新 `prj_` ID、可写标志、active 新证据；副本详情验证独立源码/需求/证据/报告 ID、ready/active、计数、报告哈希与自报信任保留、唯一审计 `project_copied` actor=selfcheck；内置审计/制品/active 不变。
9. 6 个内置写 API（source-imports、requirement-snapshots、evidence-builds、evidence-revisions/{eid}/activate、requirement-snapshots/{rid}/activate、verification-reports）均 403 `BUILTIN_PROJECT_READONLY`，details `{projectId,builtinKey:"self"}`、消息含“只读”；内置详情/active/子列表/审计/制品全部不变。
10. 副本写入简化两列 LLR 需求快照 201、`staged`、计数 `{"top":0,"high":0,"low":2,"links":0}`；副本详情包含新快照、数量 +1、active 证据不变；内置审计/制品不变。
11. 副本审阅包保留 verification 统计/passed/reportSha/trust，重复字节一致，副本审计不变。
12. 停止（退出码 0）→ 同数据目录重启：内置仍在列表首位且只读；详情/active/子列表/审计/制品与重启前一致（同 seed 幂等）；写 API 仍 403 且不改审计；副本及写入保留、active 不变、可继续写入新快照；覆盖/验证口径不变；正常收尾。

自检在系统临时目录下创建 `twself-*` 工作目录（`first/second-service.log`、临时 data）；成功清理并写报告到解压目录 `selfcheck-reports/`；失败保留临时现场并打印路径/报告日志尾部。自检只验证自报工件的内部一致性与信任字段，不验证 CI 签发者，也不宣称认证/签批/适航批准。

## 需求标注（@satisfies / @verifies）

- `build_pilot.py`：`build_package`（及 `_load_builtin_source`）标注 `@satisfies TW-LLR-132`；`_write_checksum_file` 标注 `@satisfies TW-LLR-135`；`_bundle_timestamp`、`_deterministic_zip`（及 legacy `_make_sample_zip` 相关测试）覆盖 `TW-LLR-136`。
- `templates/tools/pilot_launcher.py`：`build_serve_command`、`main` 标注 `@satisfies TW-LLR-133`（启动器/回环/白名单/实例锁/内置目录传递）。
- `templates/tools/pilot_selfcheck.py`：`verify_sums_files`、`verify_review_package`、`run_checks`、`main` 等标注 `@satisfies TW-LLR-134` / `TW-LLR-135`。
- `tests/test_pilot.py`：22 个真实 unittest 方法中与 132–136 相关的方法 docstring 含 `@verifies TW-LLR-132..136`（如构建/确定性/校验/启动器/自检辅助/端到端）。

`PYTHONPATH=engine python tools/self_baseline/audit.py` 可复核自管理标注覆盖（真实 builtin 生成时用）。

## 验证

构建后的正式验证是在**干净解压副本**中运行包自己的 `SelfCheck.cmd`（r8 只需 Python，无需工具链终端），再按 `START-HERE.md` 用真实浏览器手动走查；构建日志、校验值与实跑记录在交付报告中说明。

开发自测（仓库根）：

```powershell
python -m unittest discover -s packaging/platform_pilot/tests -t . -v
```

当前 22 项全部通过（约 9 秒）：原 17 项更新后全部保留并通过；新增 5 项为 builtin 缺失 fail-fast、builtin 非法/篡改拒绝、launcher `--builtin-dir` 命令、r8 字段校验，以及**从合成源码根真实打包并在打包后的解压目录运行 `tools/pilot_selfcheck.py`，真实 HTTP 走完 12 步并通过**。测试不需要真实 `builtin/self_project`、真实 CI 资产、CMake、Ninja 或 Clang（只要求仓库平台运行时/templates 存在；测试仅用 Python 标准库）。

### r1→r7 修正史（保留摘要；详见仓库历史与 docs）

- **r1–r3**：移除构建机 VS 自动探测/`adm-core-win`；r3 为打包副本的 ADM 样例追加派生 `adm-core-clang`（Ninja + PATH 中 clang），不改仓库原预设；自检曾固定运行旧 ADM 样例。
- **r4–r6**：启动器启用 `sourcePath` 白名单；归档单根去包装；多步只读预检/选择预设；隐藏基础预设可被可见子预设继承；简化两列 `ID,Content` 需求 CSV（四份可选至少一份）。
- **r7**：Studio 模型一次建索引/覆盖工作台预热只读索引/需求分窗渲染等性能优化；打包默认仍是 ADM 演示样例。
- **r8（本版）**：默认内容全面换为随包内置只读自管理项目 `prj_builtin_self`（`builtin/self_project/`）；builder 校验并原样复制、缺失明确报错；launcher 传 `--builtin-dir`；默认自检重写为真实 HTTP 自管理主路径（只读/复制/覆盖率与自报验证分开/审阅脱敏确定/审计不变/重启），**无 CMake/Clang/Ninja 门禁**；旧 ADM 样例降为 legacy 非默认参考与回归夹具；文档 `SELF-MANAGEMENT.md` 新增、`START-HERE`/`VERIFY`/`samples/README`/`REQUIREMENTS-GUIDE` 头注/本 README 同步；22 项测试全绿；`@satisfies/@verifies` 覆盖 TW-LLR-132..136。真实 `builtin/self_project` 待 lead 以真实 CI 报告生成后最终打 r8。

## 注意事项

- 包不是签名的正式 release；不要覆盖 `release/ssy-traceweave-*` 或既有 rc 归档；本构建器只写 `release/platform-pilot/`。
- 真实 `builtin/self_project/` 由生成器在仓库根产出并提交；不要让构建脚本重写/伪造其中标注或 CI 报告。更换基线内容（需求/标注/CI 报告/文档）后需要重新生成并提交基线，再重新打包。
- 手动导入真实源码/legacy ADM 会执行项目自己的 CMake 配置脚本（不是安全沙箱）；只在可信内网主机、由调用者已初始化的工具链环境操作；默认自检不导入/执行任何项目源码。
- 自管理验证结果按自报 CI 工件处理（`trust="self-reported-ci-artifact"`、`signatureVerified=false`）；70% 是目标上限参考（正常 Python 119/169=70.41%，带标签缺口 50 条 29.59%），实际 pass 以真实结果为准，不夸大、不删除有效覆盖凑比例。完整口径见 `templates/SELF-MANAGEMENT.md` 与仓库 `docs/self/GAP-REGISTER.md`。
- 本机为单机单人回环工具，无登录/RBAC/TLS/防篡改外部存证；不要把服务暴露到不可信网络。
