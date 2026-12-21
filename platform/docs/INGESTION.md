# TraceWeave 真实输入摄取层（platform ingestion）

> 范围：`platform/traceweave_platform/ingestion/**` 与 `platform/tests/ingestion/**`。
> 本层是**纯 Python 标准库**封装，不修改冻结的 `engine/**`、`project_import/**`、
> `hierarchy/**`，只把它们作为库/子进程 CLI 调用。本层不判定需求“已批准/已验证”，
> 只把真实导出的快照构建成可追溯模型。

## 1. 公共 API

```python
from traceweave_platform.ingestion import (
    IngestionError,
    scan_source,
    validate_requirements,
    build_evidence_bundle,
    derive_id_pattern,
)
```

### 1.1 `scan_source`

```python
scan_source(
    source_dir: str | Path,
    *,
    preset: str | None = None,
    generated_at: str | None = None,
    build_dir: str | Path | None = None,
    timeout: float = 300.0,     # 可选：configure 超时秒数
    cmake: str | None = None,   # 可选：CMake 可执行文件覆盖
) -> dict
```

- 调用冻结的 `traceweave_import.scan.scan_project`，执行真实 **CMake File API v1 /
  codemodel-v2** configure（只 configure，不 build/link/run 产物），返回
  canonical `traceweave.project-scan/v1` dict（`schemaVersion`, `project`,
  `cmake`, `config`, `presets`, `summary`, `sources`, `includedSources`,
  `excludedSources`, `targets`, `warnings`, `toolVersions`）。
- `preset`：`CMakePresets.json` 的 configurePreset 名。`preset=None` 时不猜测
  preset，按现有 importer CLI 的缺省路径直接让 CMake 使用本机默认
  generator/settings（可有可无 preset 文件的 CMake 工程都走这条路径）；需要
  可复现范围时显式传 preset。
- `build_dir=None`：在系统临时目录创建 `tw-ingest-scan-*` 私有 build 目录，
  传给 CMake，返回前**始终清理**。显式 `build_dir` 时由调用方拥有，缓存保留供复查。
- `project.sourceDir` 恒为逻辑 `"."`；`sources[].file`、`targets`、`compile`
  路径均为相对 POSIX 路径，不写本机绝对 source 路径。`cmake.binaryDir` 是相对
  build 目录路径（可能含 `..`；临时目录被清理后仅供审计）。
- 错误：底层 `TraceWeaveImportError` 转为 `IngestionError`，保留稳定 code
  （如 `SOURCE_NOT_FOUND`, `MISSING_CMAKELISTS`, `PRESET_NOT_FOUND`,
  `CMAKE_NOT_FOUND`, `CONFIGURE_FAILED`, `CONFIGURE_TIMEOUT`,
  `FILE_API_*`, `MULTI_CONFIG_REQUIRES_CONFIG` 等）。`CONFIGURE_FAILED.details`
  含 `exitCode`, `stdoutTail`, `stderrTail`（截断）。函数不写任何 out 文件。

### 1.2 `validate_requirements`

```python
validate_requirements(files: Mapping[str, bytes]) -> dict
# 返回 {"counts": {"top": n, "high": n, "low": n, "links": n},
#       "warnings": [...], "idPattern": "<derived regex>",
#       "idPatternSource": "derived"}
```

- `files` 必需 roles：`top`, `high`, `low`, `links`，值为**原始 CSV bytes**
  （保留 BOM/CRLF，不自动修复）。未知/缺失 role 报错。
- 复用冻结校验器：
  - `top`/`high`：`tw_hierarchy.csvio.parse_doors_snapshot`（严格
    `doors-csv-v1`：UTF-8 BOM、CRLF、九列、Module 为绝对 DOORS 路径、
    Absolute Number 正整数、Modified Unix 秒、文件内 ID 唯一等）；
  - `low`：冻结 engine 消费的九列 DOORS LLR 快照。历史 R4 LLR 快照使用展示型
    `Module`/`Modified`（见 `hierarchy/README.md`），因此这里重用了冻结的
    RFC4180/BOM/CRLF 解析规则，强制**九列精确表头、每行九列、ID 非空唯一**，
    不套用 TOP/HLR 的新式数值规则；
  - `links`：`tw_hierarchy.csvio.parse_trace_links`（BOM 可选、CRLF、表头唯一、
    必需 `SourceID`,`TargetID`,`Relation`；空数据行合法为零边图）。
- **跨层 ID 全局唯一**：TOP/HLR/LLR 任意两层重复即失败（不按 ID 前缀猜层级）。
- 失败抛 `IngestionError`，`code` 例如 `INVALID_LOW_CSV`, `INVALID_TOP_CSV`,
  `INVALID_HIGH_CSV`, `INVALID_LINKS_CSV`, `DUPLICATE_REQUIREMENT_ID`,
  `EMPTY_REQUIREMENTS`, `REQUIREMENTS_MISSING_ROLE`, `INVALID_REQUIREMENTS_INPUT`。
  `details` 含 `role`，可用时含 1 基 `row`（表头=1，数据行从 2 起）、`column`
  （如 `"header"`, `"ID"`, 缺失列名）、`expected`/`actual`/`missingColumns` 等；
  `message`/`details` 不回显原始单元格文本。
- 结构通过不代表需求被批准、验证或链接语义闭合：未知端点、同层链接、重复边等
  由后续冻结 hierarchy 计算并写入 `hierarchy.issues`/`stats`。
- `idPattern` 由 `low` 实际 ID 推导（见 §3），供构建时传给 engine。

### 1.3 `build_evidence_bundle`

```python
build_evidence_bundle(
    *,
    source_dir: Path,
    scan: Mapping,                           # traceweave.project-scan/v1
    requirement_files: Mapping[str, Path],   # top/high/low/links 原始 CSV 路径
    out_dir: Path,
    project_name: str,
    baseline: str | None = None,             # 缺省 "Imported snapshot"
    id_pattern: str | None = None,           # 缺省从 low 实际 ID 推导
    generated_at: str | None = None,         # ISO-8601 UTC "...Z"
    engine_timeout: float = 120.0,           # 可选
    hierarchy_timeout: float = 120.0,        # 可选
) -> dict
```

流程（全部在系统临时 staging 中完成，成功后一次性发布）：

1. 校验 `scan.schemaVersion == "traceweave.project-scan/v1"`；
2. 仅取 `scan.sources` 中 `included is True` 的人工/生产源码文件：
   - 拒绝 `generated:true` 或 `scope:generated`（`INCLUDED_SOURCE_GENERATED`）；
   - 拒绝 `scope` 非 `production` 或 `reason` 为 `excluded:*`
     （`INCLUDED_SOURCE_SCOPE`）；
   - 拒绝绝对路径、`..`、空段、反斜杠、符号链接、解析后逃出 `source_dir`
     的路径（`INCLUDED_SOURCE_UNSAFE_PATH` / `INCLUDED_SOURCE_SYMLINK`）；
   - 不复制 excluded 测试/工具链文件、不复制未列入 scan 的文件，不复制
     `*.doors.csv` 或 `requirements/*.md`（`INCLUDED_SOURCE_RESERVED`）；
3. 只把后端保存的 **low（LLR）CSV** 写为 staging 的
   `requirements/LLR.doors.csv`（TOP/HLR/links 不放入基础 engine 工作区）；
4. 在 staging 写最小 `traceweave.json`：
   `{"project":{"name":project_name,"description":scan.project.description,
   "baseline":...},"idPattern":...}`，调用冻结
   `python -m traceweave_engine build --workspace ... --config ... --out ...`
   （**不传 `--demo`**）。验证退出码、超时、stderr；用冻结
   `traceweave_engine.verify.verify_model` 自检；再显式写 `"demo": false`
   （见 §4），使真实模型不被标为合成演示，同时满足冻结 hierarchy 校验器对
   base 顶层 `demo` 键的要求；
5. 在另一 staging 目录按稳定相对文件名放置 base、TOP/HLR/links，调用冻结
   `python -m tw_hierarchy build --top requirements/TOP.doors.csv --high
   requirements/HLR.doors.csv --base-model trace-model.json --links
   requirements/TRACE_LINKS.doors.csv --out ... --overlay-out ...`，用冻结
   `tw_hierarchy.model.verify_model(extended, base=base)` 自检，并核对
   `extended.hierarchy == overlay`、extended 去掉 overlay 后 == base；
6. 原子发布：在 `out_dir` 父目录创建隐藏临时目录写全 3 文件、fsync，再
   `os.rename` 成 `out_dir`。`out_dir` 不存在或为已存在空目录时都可以；已存在
   非空目录立即失败（`OUTPUT_EXISTS`）且绝不覆盖已有文件。任何失败清理临时
   staging，不创建/不破坏 `out_dir`。

输出目录（文件名固定）：

| 文件 | 内容 |
| --- | --- |
| `trace-model.json` | 冻结 engine 的 canonical `traceweave/v1` base 模型（仅 LLR `requirements`；含真实 `codeLocations`/`gaps`/`orphans`/`issues`/`codeContents`；`project.name=project_name`，`project.baseline=baseline`；`demo:false`） |
| `trace-model.extended.json` | base 全部顶层字段原样 + 冻结 `tw_hierarchy` 生成的 `hierarchy` overlay（TOP/HLR/LLR 三层、links、index、traceGaps、issues、stats） |
| `hierarchy-overlay.json` | 仅 `extended.hierarchy`，与 extended 中的 overlay 深度相等 |

`hierarchy.sources` 只记录稳定相对文件名（`trace-model.json`,
`requirements/TOP.doors.csv`, `requirements/HLR.doors.csv`,
`requirements/TRACE_LINKS.doors.csv`），不写后端不可变目录、临时 staging 或
源目录的绝对路径；`hierarchy.sources.baseModel.sha256` 与实际
`trace-model.json` 字节一致。`codeContents` 按设计包含纳入源码文本（不包含被
排除的测试/生成文件）。

返回 summary（数字直接从已产出的模型读取，不编造）：

```json
{
  "requirements": 12, "covered": 10, "gaps": 2, "coveragePct": 83.3,
  "validLocations": 14, "orphanReferences": 1, "totalAnnotations": 15,
  "issues": 1,
  "levels": {"top": 4, "high": 8, "low": 12, "links": 25,
             "traceGaps": 1, "issues": 0},
  "files": {"base": "trace-model.json",
            "extended": "trace-model.extended.json",
            "hierarchy": "hierarchy-overlay.json"},
  "projectName": "...", "baseline": "...", "generatedAt": "...Z",
  "idPattern": "SSY-LLR-\\d+", "demo": false, "warnings": []
}
```

上例数字来自真实 ADM 演示（12 LLR + TOP4/HLR8/links25，见 §5），不是写死的
常量；实际运行从生成的 base 和 overlay 互验后读取。`levels.issues` 是
hierarchy 行级链接诊断数，顶层 `issues` 是 base engine 的源码/需求问题数，两者
语义不同。`idPattern`、`demo`、`warnings` 为附加信息，后端可并入 summary。

`build_evidence_bundle` 的 `IngestionError` codes 包括：`INVALID_PROJECT_NAME`,
`INVALID_BASELINE`, `INVALID_GENERATED_AT`, `INVALID_ID_PATTERN`,
`SCAN_INVALID`, `SCAN_UNSUPPORTED_SCHEMA`, `SCAN_NO_INCLUDED_SOURCES`,
`SOURCE_NOT_FOUND`, `SOURCE_NOT_DIRECTORY`, `REQUIREMENT_FILE_NOT_FOUND`,
`REQUIREMENT_FILE_UNREADABLE`, `INCLUDED_SOURCE_*`, `ENGINE_TIMEOUT`,
`ENGINE_BUILD_FAILED`, `ENGINE_EXEC_FAILED`, `ENGINE_OUTPUT_INVALID`,
`HIERARCHY_TIMEOUT`, `HIERARCHY_BUILD_FAILED`, `HIERARCHY_OUTPUT_INVALID`,
`OUTPUT_EXISTS`, `OUTPUT_NOT_DIRECTORY`, `OUTPUT_WRITE_FAILED` 以及
`validate_requirements` 的校验 codes。

### 1.4 `IngestionError`

```python
class IngestionError(Exception):
    code: str                      # 稳定大写蛇形 token
    message: str                   # 简短可读说明（不含原始单元格/源码）
    details: dict | None           # 结构化上下文：role,row,column,exitCode,...
    category: str                  # 可读分类
    def to_dict(self) -> dict: ... # {"error": {"code","message","category","details"}}
```

`category` 取值：`invalid-input`, `invalid-source`, `cmake-configure`,
`invalid-requirements`, `model-build`, `hierarchy-overlay`, `output`, `timeout`,
`internal`（由 `classify_code(code)` 按稳定 code 推导）。所有错误 fail-closed：不写半成品、不覆盖
已有 out。

## 2. 真实 ADM 端到端复现

在仓库根执行（`PYTHONPATH=platform`）：

```bash
PYTHONPATH=platform python3 - <<'PY'
from pathlib import Path
from traceweave_platform.ingestion import scan_source, validate_requirements, build_evidence_bundle

root = Path('.').resolve()
# 真实 CMake File API configure（临时 build 目录自动清理）
scan = scan_source('examples/cmake-adm', preset='adm-core', generated_at='2026-11-18T00:00:00Z')
print('scan summary:', scan['summary'])

# 后端保存的四个不可变 CSV（这里为仓库真实示例文件）
req_files = {
    'top': root / 'examples/multi-level-adm/requirements/TOP_Snapshot.doors.csv',
    'high': root / 'examples/multi-level-adm/requirements/HLR_Snapshot.doors.csv',
    'low': root / 'examples/cmake-adm/requirements/LLR_Snapshot.doors.csv',
    'links': root / 'examples/multi-level-adm/requirements/TRACE_LINKS.doors.csv',
}
print('validate:', validate_requirements({k: p.read_bytes() for k, p in req_files.items()}))

summary = build_evidence_bundle(
    source_dir=root / 'examples/cmake-adm', scan=scan,
    requirement_files=req_files, out_dir=Path('/tmp/tw-adm-bundle'),
    project_name='ADM Air Data Monitor — imported snapshot',
    baseline='ADM-SYNTHETIC-1.0', generated_at='2026-11-18T00:00:00Z',
)
print(summary)
PY
```

测试也可直接用 tracked 的真实 scan（`project_import/build/demo/scan-adm-core.json`），
结果相同（`scan_source` 测试断言其 `summary` 与 tracked scan 一致）。

### 测试命令与实际结果（2026-12-22 本机，Python 3.14.6 / cmake 4.3.3）

```bash
PYTHONPATH=platform python3 -m unittest discover -s platform/tests/ingestion -v
# Ran 32 tests in ~1.5s — OK
```

覆盖：

- `ValidateRequirementsTests`：真实 ADM 四个 CSV counts `top=4,high=8,low=12,links=25`；
  非 SSY 的 ACME 快照 counts `1/2/3/4`、`idPattern=ACME-SRS-\d+`；低层缺列/表头错
  行号列号、无 BOM、层内重复、跨层 ID 冲突、links 缺必需列、TOP 严格值错误、
  role 缺失/类型错误。
- `ScanSourceTests`：真实 `examples/cmake-adm` `adm-core` configure 得到 8 TU +
  1 header = 9 included，与 tracked scan summary 一致，临时 build 目录清理，scan
  不含绝对路径；不存在 source、不存在 preset、CMake `FATAL_ERROR`（映射为
  `CONFIGURE_FAILED`，stderrTail 有诊断）、CMake 慢脚本超时（`CONFIGURE_TIMEOUT`）。
- `BuildEvidenceBundleAdmTests`：真实 `examples/cmake-adm` 低层 LLR 快照 +
  `examples/multi-level-adm` 的 TOP/HLR/links 走完整 `build_evidence_bundle`：
  summary 为 `requirements=12, covered=10, gaps=2, coveragePct=83.3,
  validLocations=14, orphanReferences=1, totalAnnotations=15, issues=1`，
  `levels={top:4, high:8, low:12, links:25, traceGaps:1, issues:0}`；输出三文件
  存在、`demo is False`、extended 去掉 hierarchy == base、overlay ==
  extended.hierarchy、冻结 verifier 均通过；base 仍是 12 LLR（仅 `SSY-LLR-*`），
  保留 15 codeLocations、gaps `SSY-LLR-008/009`、orphan `SSY-LLR-099`；
  hierarchy 25 links、traceGap `SSY-HLR-008`、stats 与 tracked
  `hierarchy/build/demo/trace-model.extended.json` 完全一致（topToHigh=10,
  highToLow=15, reversedLinks=2, multiUpstream=5, multiDownstream=10）；无
  `/Users/`、临时 staging 名等泄漏；非空 out_dir 拒绝覆盖且旧文件不变。
- `BuildEvidenceBundleAcmeTests`：临时创建第二个真实 CMake C 工程（`ACME-*`
  前缀，完全不使用 `SSY` 或 ADM），现场 `scan_source(preset=None)` →
  `build_evidence_bundle`：LLR `ACME-SRS-001/002/003`、TOP `ACME-TOP-001`、
  HLR `ACME-HLR-001/002`、links 4；源码 `src/engine.c` 的 `@satisfies
  ACME-SRS-001` 有效 1 处、孤立引用 `ACME-SRS-999` 1 处、gaps 2、totalAnnotations
  2、issues 1；`tests/test_acme.c` 虽含 `ACME-SRS-002` 标注且目标名为
  `acme_tests` 被 scan 标为 test/excluded，构建后 base 仍 `covered=1`、
  `validLocations=1` 且 `codeContents` 无测试文件；派生 `idPattern=ACME-SRS-\d+`；
  summary levels `top=1,high=2,low=3,links=4,traceGaps=1,issues=0`。显式
  `idPattern` 覆盖生效，不匹配/非法 regex 报 `INVALID_ID_PATTERN`。这证明没有
  写死 ADM/SSY 前缀或固定数量。
- `FailureIsolationTests` / `IngestionErrorTests`：不存在 source、生成物被标
  included、test scope 被标 included、`../`/绝对路径逃逸、scan schema 不符、
  需求文件缺失、低层 CSV 结构无效、engine 超时、generated_at/project_name 非法，
  全部抛 `IngestionError` 且不产生 out/发布临时目录；engine timeout 后无
  `tw-ingest-build-*` 残留；错误分类与 `to_dict` 结构。

## 3. ID pattern 推导（不写死前缀）

- 只用 **low（LLR）快照的实际 ID** 推导，不按 TOP/HLR 前缀猜层级。
- 每个 ID 取末尾连续数字前的字面前缀，转义正则元字符后接 `\d+`：
  `ACME-SRS-001`/`ACME-SRS-002` → `ACME-SRS-\d+`；`ACME-HLR-0100`/`ACME-HLR-101`
  → `ACME-HLR-\d+`（按模板而不是过窄的字面公共前缀）。
- 多个不同模板 → 观察到家族的 alternation（如 `(?:SRS_\d+|ABC-\d+)`）；
  无末尾数字的 ID → 转义字面量，避免误匹配注释 token。
- 推导结果传给 staging 内 `traceweave.json` 的 `idPattern`（engine 顶层配置键），
  同时用于冻结 engine 的注释扫描。调用方传入 `id_pattern` 时原样优先；会先校验
  regex 可编译、非空、长度 ≤512，并要求覆盖全部 low ID，否则
  `INVALID_ID_PATTERN`（fail-closed，避免 typo 造成静默全缺口）。
- 引擎缺省 pattern 为 `SSY[-_][A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*`（`engine/traceweave_engine/config.py`）
  并非通用；本层真实项目必须依赖推导或显式传入，不能假定 SSY 前缀。

## 4. 关于 `demo:false` 与真实/合成标识

- `build_evidence_bundle` 调用 engine 时**不传 `--demo`**，因此不会把真实项目
  标成合成演示；`--demo` 仅用于仓库已有合成演示。
- 冻结的 `engine` 在未传 `--demo` 时不输出 `demo` 键；但冻结的
  `hierarchy/tw_hierarchy/model.py` 的 `BASE_TOP_KEYS` 要求 base 顶层必须有
  `demo` 键（`_validate_base_model_shape` / `verify_model`）。因此本层在
  engine 成功并自检后，把真实 base 显式写为 `"demo": false`（再自检），让
  hierarchy 能消费并保持 base/extended 一致。这是本层对产物的唯一显式标记，
  不改变任何统计/代码位置/需求/链接；`demo:false` 只表示“非合成演示”，**不是
  批准、验证、认证或适航结论**。
- 仓库已有 `engine/build/demo/trace-model.json` 和
  `hierarchy/build/demo/trace-model.extended.json` 是 `demo:true` 的合成演示
  产物，本层不会在真实构建中复制它们的元数据；真实构建的项目名/基线由
  `project_name`/`baseline` 参数决定。若要用 `examples/cmake-adm` 生成同样的
  真实示例，base 统计与 demo 文件一致，但 project 名称/基线是调用方传入的真实
  字符串（测试用 `ADM Air Data Monitor — imported snapshot` / `ADM-IMPORT-1.0`），
  hierarchy 统计与 demo extended 完全一致（见测试）。

## 5. 安全边界与已知限制（必须知悉）

- **CMake configure 会执行任意项目代码**：`scan_source` 的 fresh 模式调用
  `cmake -S <source> -B <build>`，会运行 `CMakeLists.txt`、被 `include()` 的脚本、
  工具链探测等。当前原型只在**服务进程子进程中加 timeout、私有临时 build 目录
  并在结束后清理**（`subprocess.run(..., shell=False)` 参数数组，捕获
  stdout/stderr）；它**不是 OS 安全沙箱**，不能防恶意/资源耗尽代码。生产环境
  必须把扫描放入隔离的低权限、无凭证、受 CPU/内存/网络/文件系统限制的
  worker/容器，且不应在同一服务进程中执行不可信真实项目 configure。
- **不运行项目编译产物**：importer 仅 configure，不 build/link/run 目标；但
  configure 本身已足够执行项目 CMake 代码，见上条。
- **离线/已有 reply**：本封装面向 fresh `scan_source`；冻结 importer 另支持
  `--from-existing-reply`/`--no-configure`（不启动 CMake），本层未暴露这些参数，
  可由受控 CI 先生成 File API reply 再使用冻结 importer。
- **支持范围沿用现有 importer**：源发现来自 CMake File API codemodel-v2，当前
  真实测试覆盖 C/C++（`examples/cmake-adm` C11），其它语言/混合目标、多配置
  generator（`Ninja Multi-Config`）、真实交叉工具链、VS/Xcode 未在本层现场验证；
  `CMakePresets.json` 仅支持冻结 `presets.py` 的显式子集（`include`/`conditions`
  等不支持并会明确报错）。`preset=None` 时用 CMake 本机默认 generator/settings，
  不自动猜 preset。
- **需求快照边界**：`low` 按冻结 engine 消费的九列 DOORS LLR 快照校验；
  TOP/HLR 按 `doors-csv-v1` 严格校验；links 必需列及行级结构按
  `doors-trace-links-v1`。真实企业 DOORS 模板/导出格式未实机验证；若实际列名/
  格式不同需扩展适配器而非绕过校验。`validate_requirements` 成功只代表结构可导入，
  不代表需求完整、正确、已批准或已验证；未知端点/同层/重复链接保留为 hierarchy
  issues，不被静默接受为边。
- **ID pattern**：engine engine `DEFAULT_ID_PATTERN` 的 SSY 风格只适用于合成演示；
  本层用 low ID 推导或显式 `id_pattern`。若真实 ID 无末尾数字或混合家族，推导会
  采用字面 fallback/alternation（`warnings` 标明），可能无法覆盖需求外的新型
  孤立标注 token；请显式提供合适的 `id_pattern`。
- **`codeContents` 按设计保存纳入源码文本**：不会包含 excluded/generated 文件；
  但它是完整源码文本，后端存储/展示需按源码敏感级别管控。错误 `details` 仅含
  角色/行列/退出码等，不含原始 CSV 单元格/源码；`ENGINE_BUILD_FAILED` 等
  `stdoutTail`/`stderrTail` 可能含工具诊断（截断），生产错误响应建议只暴露
  `code`/`message`/分类，不直接回传完整 stderr。
- **性能/超时**：`scan_source` 默认 configure timeout 300s；engine/hierarchy 构建
  各默认 120s（可参数覆盖）；超时映射 `CONFIGURE_TIMEOUT`/`ENGINE_TIMEOUT`/
  `HIERARCHY_TIMEOUT` 并清理 staging。`scan_source` 临时 build 目录自动删除；
  显式传 `build_dir` 时目录归调用方所有，不自动删除。
- **并发/原子性**：`build_evidence_bundle` 在 `out_dir` 父目录用隐藏临时目录 +
  单次目录 rename 发布三文件；不支持覆盖已有非空 out_dir；同一 out_dir 并发
  发布只有一方成功，另一方 `OUTPUT_EXISTS`/`OUTPUT_WRITE_FAILED`。`scan_source`
  各次扫描使用独立临时 build 目录，可并发调用；引擎子进程使用独立 staging，
  不依赖进程级 chdir。
