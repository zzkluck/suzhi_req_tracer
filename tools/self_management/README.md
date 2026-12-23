# CI 验证工件：JUnit XML 与来源元数据

本目录只使用 Python 标准库，负责把 `.github/workflows/ci.yml` 中 `python-core`
作业的 unittest 结果变成机器可读的 JUnit XML，并生成与源码摘要、JUnit 精确字节
绑定的来源元数据供 `actions/upload-artifact` 上传。`frontend-build` 作业保持
不变，也不进入 Python JUnit 报告。

## 文件

| 文件 | 作用 |
| --- | --- |
| `unittest_junit.py` | 标准库 unittest 运行器/适配器：按 `unittest discover` 相同范围运行测试，逐个 suite 写 JUnit XML；测试失败时仍先写报告再以非零退出。 |
| `make_ci_report.py` | 只在 `if: always()` 的汇总步骤运行：合并已存在的 raw suite 为 `junit-python.xml`，生成 `verification-metadata.json`。 |
| `common.py` | 仓库根解析、原子写入、SHA-256、XML 非法字符清理、时间格式等小工具。 |
| `test_ci_reporting.py` | 本目录工具自身的回归测试（28 项，含平台 `verification.py` 的解析/校验对接测试）。 |

## CI 中发生了什么

`python-core` 中原有的 12 个 Python 测试步骤全部改为调用
`unittest_junit.py`，发现范围（`start-dir` / `pattern` / `top-level` /
`working-directory` / `PYTHONPATH`）与原命令一一对应。原 `working-directory`
改为 `--cwd`，wrapper 在测试期间切换到该目录并模拟 `python -m unittest`
把该目录放在 `sys.path[0]`，同时保留原环境变量（含 `PYTHONPATH`）。

| raw 文件（`artifacts/ci/raw/`） | 原命令的等价参数 | 额外环境 |
| --- | --- | --- |
| `engine-tests.xml` | `--start-dir engine/tests` | — |
| `hierarchy-tests.xml` | `--cwd hierarchy --start-dir tests` | — |
| `project-import-tests.xml` | `--start-dir project_import/tests` | `PYTHONPATH=project_import` |
| `onboarding-tests.xml` | `--start-dir onboarding/tests` | — |
| `doors-tests.xml` | `--start-dir doors/tests` | — |
| `doors-sync-tests.xml` | `--cwd doors_sync --start-dir tests` | — |
| `doxygen-tools-tests.xml` | `--start-dir doxygen/tools --pattern 'test_*.py'` | — |
| `bridge-doxygen-xml-tests.xml` | `--start-dir bridges/doxygen_xml/tests` | — |
| `gtest-research-tests.xml` | `--cwd research/gtest --start-dir tests --pattern 'test_*.py'` | — |
| `scale-lab-tests.xml` | `--start-dir scale_lab/tests`（前面仍先生成 6k fixtures） | — |
| `platform-tests.xml` | `--start-dir platform/tests --top-level platform` | `PYTHONPATH=platform` |
| `platform-ingestion-tests.xml` | `--start-dir platform/tests/ingestion` | `PYTHONPATH=platform` |

每个测试步骤带 `--label`（等于 raw 文件名去掉 `.xml`）和 `-v`。步骤之间仍是普通
顺序依赖：**任何测试步骤非零退出，后续测试步骤默认被 GitHub Actions 跳过，作业
最终为失败**；不使用 `continue-on-error`，不掩盖失败。

随后两个步骤始终运行（`if: always()`）：

1. `Merge JUnit reports and generate verification metadata`：运行
   `make_ci_report.py --repo-root "$GITHUB_WORKSPACE" --workflow-dir "$GITHUB_WORKSPACE/artifacts/ci" --output "$GITHUB_WORKSPACE/artifacts/ci" --producer github-actions`。
   元数据由 Actions 提供的 `GITHUB_REPOSITORY` / `GITHUB_SHA` / `GITHUB_REF` /
   `GITHUB_WORKFLOW` / `GITHUB_RUN_ID` / `GITHUB_RUN_ATTEMPT` / `GITHUB_JOB` /
   `RUNNER_OS` 和当前 `python3` 版本填充。
2. `Upload CI verification artifact`：`actions/upload-artifact@v4`，名称
   `traceweave-ci-verification`，上传 `artifacts/ci/`，`if-no-files-found: error`，
   保留 14 天。

最终绿色运行时，上传工件包含：

```
artifacts/ci/
├── junit-python.xml                  # 合并后的单一 JUnit XML（平台导入用）
├── verification-metadata.json        # 来源元数据（平台导入用）
└── raw/
    ├── bridge-doxygen-xml-tests.xml
    ├── doors-sync-tests.xml
    ├── doors-tests.xml
    ├── doxygen-tools-tests.xml
    ├── engine-tests.xml
    ├── gtest-research-tests.xml
    ├── hierarchy-tests.xml
    ├── onboarding-tests.xml
    ├── platform-ingestion-tests.xml
    ├── platform-tests.xml
    ├── project-import-tests.xml
    └── scale-lab-tests.xml
```

下载示例：`gh run download <run-id> -n traceweave-ci-verification -D artifacts/ci`。

## 本地使用

在仓库根目录：

```bash
# 运行一个 suite（参数示例与 CI 的 platform 步骤相同）
python3 tools/self_management/unittest_junit.py \
  --output artifacts/ci/raw/platform-tests.xml \
  --label platform-tests \
  --start-dir platform/tests --top-level platform -v

# 模拟 CI 的 working-directory + PYTHONPATH
PYTHONPATH=platform python3 tools/self_management/unittest_junit.py \
  --output artifacts/ci/raw/platform-tests.xml --label platform-tests \
  --start-dir platform/tests --top-level platform -v

# 等价于在 hierarchy/ 中执行 python3 -m unittest discover -s tests -v
python3 tools/self_management/unittest_junit.py \
  --output artifacts/ci/raw/hierarchy-tests.xml --label hierarchy-tests \
  --cwd hierarchy --start-dir tests -v

# 自己调用 make_ci_report 时需要提供 CI 元数据（或改用 env/CI 环境）
python3 tools/self_management/make_ci_report.py \
  --repo-root . --workflow-dir artifacts/ci --output artifacts/ci \
  --repository owner/name \
  --commit 0123456789abcdef0123456789abcdef01234567 \
  --ref refs/heads/main --workflow CI \
  --run-id 12345 --run-attempt 1 --job python-core \
  --producer local --runner-os Linux --python-version 3.12.9
```

`unittest_junit.py` 参数：

| 参数 | 说明 |
| --- | --- |
| `--output PATH` | 必填；相对路径相对**调用目录**（不是 `--cwd`），自动创建父目录，临时文件 + `os.replace` 原子写入。 |
| `--label NAME` | `testsuite name`；缺省为输出文件名 stem。 |
| `--start-dir` / `-s` | 对应 `unittest discover -s`，相对测试工作目录；缺省 `.`。 |
| `--pattern` / `-p` | 对应 `-p`，缺省 `test*.py`。 |
| `--top-level` / `-t` | 对应 `-t`，相对测试工作目录；缺省交给 unittest 的隐式 top-level 规则。 |
| `--cwd` / `--working-directory` | 测试工作目录，相对仓库根（或绝对路径）；缺省为调用目录。仅在发现和运行测试期间切换，结束恢复。 |
| `--repo-root` | 规范 classname 的仓库根；缺省 `TW_CI_REPO_ROOT`，再缺省从调用目录向上找 `.git` 或 `pyproject.toml`。 |
| `--suite NAME` | 额外用 `TestLoader.loadTestsFromName` 加载模块/类/方法，可重复；只给 `--suite` 而不给 `--start-dir` 时不做目录发现。 |
| `-v` | 与 unittest `-v` 相同的控制台输出（缺省为普通 1 级）。 |
| `--timestamp ISO-8601` | 固定 suite `timestamp`，仅用于可复现测试；CI 不传，使用真实开始时间。 |

退出码与 unittest 对齐：`0` = 全部成功（跳过、expectedFailure 不算失败）；`1` =
存在 failure / error / unexpectedSuccess，或报告写入失败；`2` = 参数/仓库根/
测试工作目录/发现配置错误。测试失败、unexpectedSuccess、fixture 错误、导入错误
都会在退出前写报告。若测试进程被外部强杀（例如作业超时被杀）则无法补写，这是
原子“运行结束写报告”模型的边界。

测试发现范围不扩大也不缩小：仍是 `unittest.TestLoader.discover`。顶层函数测试
只有在模块通过标准库 `load_tests` 协议（例如返回 `unittest.FunctionTestCase`）
进入 suite 时才运行；裸 `def test_x()` 不会被 `unittest discover` 收集，本 wrapper
也不额外收集。`FunctionTestCase` / 传入 suite 的函数对象按顶层函数规则命名。

## 本目录测试

```bash
python3 -m unittest discover -s tools/self_management -p 'test_*.py' -v
# 或
python3 tools/self_management/test_ci_reporting.py -v
```

测试在系统临时目录创建微型仓库并真实启动子进程，覆盖：通过/失败/错误/跳过、
expectedFailure/unexpectedSuccess、docstring 与 XML 特殊字符、子测试（同父多失败、
断言失败 + 异常混合、仅跳过子测试）、setUpClass/tearDownClass/setUpModule/
tearDownModule 失败、tearDown 在断言失败后再报错、模块导入/语法错误、顶层函数、
退出码、`--cwd` + `PYTHONPATH`、`TW_CI_REPO_ROOT`/向上搜索、时间外确定性、空 suite，
以及合并、partial、空报告、重复 testId、坏 XML、计数不一致、元数据校验、实际
`self_digest.source_digest`、哈希绑定与平台解析器/校验器对接。这些测试是工具自检，
当前**没有**加入 CI 的 Python 测试步骤，因此不会改变 raw suite 列表与平台计数。

## JUnit XML 约定

### 结构

- raw 文件：根为单个 `<testsuite name="<label>" tests="..." failures="..."
  errors="..." skipped="..." time="..." timestamp="...">`，含 `<properties>`（`ci.label`）
  与 `<testcase>`。
- 合并文件：`<testsuites name="traceweave-ci-python" tests="..." failures="..."
  errors="..." skipped="..." time="..." timestamp="...">`，按 raw 文件名字典序包含各
  `<testsuite>`（每个 raw 的 `timestamp`、`time` 保留；根的 `timestamp` 等于元数据
  `generatedAt`，根的 `time` 是各 raw suite `time` 之和）。
- XML 声明固定为 `<?xml version="1.0" encoding="utf-8"?>`；输出 UTF-8、LF，无
  DOCTYPE/ENTITY/处理指令/注释/CDATA。ElementTree 负责 `& < > " '` 转义；XML 1.0
  不允许的控制字符（NUL、ESC 等）替换为 U+FFFD，`\r\n`/`\r` 规范化为 `\n`。
- 确定性：testcase 按 `(classname, name)` 排序；同一输入重复运行时除 `time` 和
  `timestamp` 外字节一致。固定 `--timestamp` 时 `make_ci_report` 的 JUnit 与元数据
  逐字节一致。注意 failure/error 的 message/正文保留 unittest 原始 traceback 文本，
  其中可能含运行机绝对路径或用户名（`classname`/`name` 永不包含）；平台导入时会对
  该文本截断并脱敏。若在本机失败后分享 raw XML，请把它当作内部调试材料。

### testcase 身份（规范）

每个 testcase 有 `classname`、`name`、`time`，可解析时附带 `file`（仓库相对 POSIX
路径）。规范 `testId = "<classname>::<name>"`，同一份报告中唯一。

- 普通测试方法：`classname = "<repo-relative-posix-test-file>::<ClassQualName>"`，
  `name = "<test method name>"`。例如
  `platform/tests/test_coverage.py::CoverageApiTests` + `test_xxx`，平台合并后得到
  `platform/tests/test_coverage.py::CoverageApiTests::test_xxx`；engine 的顶层
  `engine/tests/test_x.py` 模块中 `classname = "engine/tests/test_x.py::Class"`，
  不会出现 `tests.` 或机器前缀。
- 顶层函数：`classname = "<repo-relative-posix-file>"`，`name = "<function name>"`
  （平台得到 `file::function`）。
- `name` 永远取方法/函数名，不取 docstring、`shortDescription()` 或带参数的
  `str(test)`；docstring 只影响控制台描述。
- 源文件通过 `inspect.getsourcefile` 解析测试方法/函数（及类、模块回退）；`_SubTest`
  归并到父测试。仓库根优先级：`--repo-root` > `TW_CI_REPO_ROOT` > 从调用目录向上
  查找。所有 classname 用 `/` 分隔、相对仓库根，不含盘符、`..` 段、反斜杠、用户名
  或机器绝对路径。仓库外源文件降级为 `<external>/<basename>` 且不带 `file` 属性。

### 结果映射

| unittest 结果 | JUnit 子元素 | 退出码影响 | 计入 |
| --- | --- | --- | --- |
| 通过 | 无 | 0 | 通过 |
| 断言失败 failure | 每个失败一个 `<failure type="AssertionError" message="...">traceback</failure>` | 非 0 | 该 testcase 为 failures（若同时有 error 则为 errors） |
| 异常 error | 每个异常一个 `<error type="..." message="...">traceback</error>` | 非 0 | 该 testcase 为 errors |
| `skip` / `skipTest` | `<skipped message="原因"/>` | 不计失败 | skipped |
| `expectedFailure` 按预期失败 | `<skipped type="expectedFailure" message="Expected failure">traceback</skipped>` | 不计失败 | skipped |
| `unexpectedSuccess` | `<failure type="UnexpectedSuccess" message="Unexpected success: ...">...</failure>` | 非 0（与 unittest 一致） | failures |

- **subTest**：仍是一个以父方法为 `name` 的 testcase（不产生带 `(i=1)` 的额外
  testId）。每个失败子测试生成一个独立 `<failure>`/`<error>` 子元素，`message` 带
  `[subtest 描述]`，正文以 `Subtest <描述>` 开头并保留各自 traceback；`errors`
  子元素排在 `failures` 前。一个 testcase 可同时有多个 failure/error 子元素（例如
  两个子测试失败、或断言失败后 tearDown 又报错），**不丢失任何失败详情**。按平台
  约定，有 `<error>` 时该 testcase 为 error，否则有 `<failure>` 为 failed。
- 子测试内 `skipTest`：父方法继续执行；若没有其他失败，unittest 视为 OK，本报告把
  父 testcase 记为通过（不加 `<skipped>` 子元素）。若整个父方法或类被跳过，则正常
  记 skipped。
- **fixture 失败**：`setUpClass` 失败 → `classname="<file>::<Class>"`,
  `name="setUpClass"`，`<error>`；`tearDownClass` 同理（`name="tearDownClass"`）。
  `setUpModule`/`tearDownModule` 失败 → `classname="<file>"`,
  `name="setUpModule"`/`"tearDownModule"`，`<error>`；若 fixture 抛 `SkipTest` 则
  对应 `<skipped>`。因 fixture 失败而未执行的测试方法不会出现（不会被误报为通过）。
- **导入失败**：`classname="<解析到的测试文件>"`，`name="<模块名最后一段>"`，
  `<error type="ImportError">` 保留导入/语法错误 traceback；文件无法定位时
  `classname="<unknown>"`、`name="<模块最后一段>"`，仍不泄露机器路径。
- **重复 testId**：unittest 在同一 suite 内对同一测试对象重复执行、或同一 fixture
  产生多个同名错误 holder 时，raw 生成阶段按 `testId` 折叠为一个 testcase（duration
  相加，所有 failure/error 子元素保留）；跨 raw suite 的重复 testId 由
  `make_ci_report.py` 直接拒绝，不静默合并、不生成会被平台整份拒绝的报告。

### 计数与时间

- `tests` = 唯一 testcase 元素数（含 fixture/导入错误 testcase；正常情况下等于
  unittest 运行的方法数，fixture 失败时可能多出错误 testcase）。
- `failures` / `errors` / `skipped` 按 testcase 的最终状态计数，**error 优先**：
  testcase 同时含 `<failure>` 与 `<error>` 时只计 errors；xfail 计 skipped；xpass
  计 failures。因此 `tests = failures + errors + skipped + passed`。
- 与 unittest 控制台的区别：控制台的 `errors=N` 会把每个失败子测试、以及每个
  fixture holder 分开计数；JUnit 把它们聚合到归属 testcase，故 N 可能不同，但
  所有详情都保留在 XML 子元素中，且控制台退出码逻辑不变。
- testcase `time`：优先取 unittest `addDuration` 报告的耗时，否则用 start/stop
  计时回退；格式固定 6 位小数、非负。suite `time` 是整次运行墙钟耗时；合并根
  `time` 为 raw suite `time` 之和。

## 来源元数据 `verification-metadata.json`

字段顺序与内容如下（`runId`/`runAttempt` 以字符串输出；JSON UTF-8、2 空格缩进）：

```json
{
  "schemaVersion": "traceweave.ci-verification-metadata/v1",
  "repository": "owner/name",
  "commit": "0123456789abcdef0123456789abcdef01234567",
  "ref": "refs/heads/main",
  "workflow": "CI",
  "runId": "12345",
  "runAttempt": "1",
  "job": "python-core",
  "producer": "github-actions",
  "generatedAt": "2026-12-24T00:00:00.000Z",
  "runnerOs": "Linux",
  "pythonVersion": "3.12.9",
  "workflowFile": "ci.yml",
  "sourceDigest": "sha256:<64 lowercase hex>",
  "junit": {
    "filename": "junit-python.xml",
    "sha256": "<64 lowercase hex>"
  },
  "suites": [
    {
      "name": "alpha-tests",
      "file": "raw/alpha-tests.xml",
      "sha256": "<64 lowercase hex>"
    }
  ]
}
```

约定与平台 `traceweave_platform.verification.validate_metadata` 对齐：

- `schemaVersion` 固定为 `traceweave.ci-verification-metadata/v1`。
- `repository` 为 `owner/name`；`commit` 为 40 或 64 位十六进制；`ref` 以 `refs/`
  开头且无 `..` 段；`workflow`、`job`、`producer`、`runnerOs`、`pythonVersion`
  符合平台字段规则；`runId`/`runAttempt` 为正整数；`generatedAt` 为 ISO-8601 UTC
  （`...Z` 或 `+00:00`）；缺失/非法字段直接报错，不生成非法元数据。
- `sourceDigest` **只**来自 `traceweave_engine.self_digest.source_digest(repo_root)`
  （脚本动态把 `<repo>/engine` 加入 `sys.path` 后调用），格式 `sha256:<64 hex>`。
  若 `engine/traceweave_engine/self_digest.py` 不存在、导入失败或返回值不合法，脚本
  以非零退出并明确报错，**不会**用本地备用算法伪造摘要。其覆盖范围是 engine 的
  `collect_self_inputs` 集合（`requirements/self/**/*.csv`、平台/引擎/层次/
  项目导入/studio 源码与部分测试源码、console 三个显式文件等）；按引擎定义，
  `.github/workflows/ci.yml`、`tools/self_management/**` 不在摘要内——因此
  `sourceDigest` 绑定的是自管理输入，不是对 CI 工作流或本报告生成器本身的证明。
- `junit.filename` 是纯文件名 `junit-python.xml`；`junit.sha256` 是**合并后
  JUnit 文件精确字节**的裸 64 位小写十六进制 SHA-256（不带 `sha256:` 前缀）。
  脚本先把 JUnit 原子写入磁盘，再读回校验字节与哈希，最后原子写入元数据；上传方
  必须保持 `junit-python.xml` 原始字节不变（不 Trim、不改换行、不加 BOM）。
- `suites` 按 raw 文件名字典序，`name` 为 raw testsuite 名（同 `--label`），
  `file` 为相对工件根目录的 `raw/<label>.xml`，`sha256` 为该 raw 文件的裸 hex
  摘要。只列出**实际产生且通过自检**的 raw suite；`tests`/`failures`/`errors`/
  `skipped` 采用 raw testsuite 声明并与其中 testcase 重新计算的结果核对，不一致
  视为损坏并拒绝。
- 不输出 `complete`/`status` 等额外状态字段（平台后端约定不需要）：**若早期测试
  失败导致后续步骤被跳过，`suites` 与 JUnit 只含已完成 suite；缺失 suite 直接
  不在列表中**。最终绿色运行应包含全部 12 个 raw suite。若一个 raw 都没有（例如
  测试前步骤失败），仍生成合法的空 `<testsuites name="traceweave-ci-python"
  tests="0" ...>` 与 `suites: []` 的元数据，而不是虚构 suite。
- 元数据紧凑 JSON 与 JUnit 文件分别受平台 256 KiB / 8 MiB / 20000 用例上限约束；
  脚本在写元数据前按平台规则自检大小、testId 唯一性、classname 仓库相对性、计数
  一致性、XML 良构与禁止 DTD/ENTITY；不通过则非零退出且不发布元数据。

## 失败与部分工件语义

- 测试失败（断言失败、异常、fixture 失败、unexpectedSuccess）不会阻止 raw 报告
  写入；wrapper 在 TextTestRunner 返回/抛错后都尝试原子写 XML，再以非零退出。
- 早期测试步骤失败 → 后续测试步骤跳过；`if: always()` 的汇总步骤合并已产生的
  raw 并生成自洽的元数据；`if: always()` 的上传步骤仍上传 raw + merged + metadata。
  作业状态仍是失败（原失败步骤未设置 `continue-on-error`）。
- `make_ci_report.py` 对坏 raw（非良构 XML、DTD/ENTITY、缺失/过长 name/classname、
  非仓库相对 classname、suite 声明计数与实际不符、跨 suite 重复 testId、过大）采取
  fail-closed：打印具体错误并以 1 退出，不写（或不用新内容覆盖）元数据。上传步骤
  仍会尝试上传已存在文件；此时可能只有部分 raw 或没有元数据，平台不可导入，这是
  有意的显式失败而非伪造成功。

## 信任边界

- 这些工件是 **CI 自报的验证证据（self-reported）**：元数据由 CI 作业自己填写，
  **没有数字签名、证书、Sigstore/in-toto 证明或 GitHub Artifact Attestation**；
  仅依赖 GitHub Actions 运行环境与 artifact 访问控制。能改工作流、能重跑并上传
  伪造工件的人可以伪造元数据内容。
- 平台 `traceweave_platform` 的导入校验能验证：JUnit/metadata 格式与大小、
  `junit.sha256` 与上传 XML 字节一致、metadata 字段合法、`sourceDigest` 与上传的
  源码快照（`self_digest.snapshot_files(repo_root, dest)` 复制的 collected inputs）
  的 `snapshot_digest` 一致、testId 唯一、classname 相对等结构约束。它**不能**
  证明 CI 运行真实性、测试未被篡改、执行环境可信或工件上传者身份；平台以
  `trust = "self-reported-ci-artifact"` 记录该边界。
- `sourceDigest` 不覆盖 `.github/workflows/ci.yml` 与 `tools/self_management/**`；
  因此它不能证明报告由未修改的流程/脚本生成。需要更强保证时，应在仓库外另行
  引入签名/证明与受保护分支、环境审批等控制。
- raw/merged JUnit 的失败正文保留本机绝对路径（平台导入时脱敏并截断）；工件本身
  按 GitHub 仓库的 Actions 工件权限可见，保留 14 天。不要把它当作公开脱敏报告。

## 维护提示

- 新增/拆分 Python 测试步骤：复制现有 wrapper 命令，保证 `--label` 唯一且与
  `--output` 的 `artifacts/ci/raw/<label>.xml` 一致，并保持原发现参数与
  `PYTHONPATH`；不要在测试步骤加 `continue-on-error`。步骤名中的历史测试计数
  （如 `(299)`）仅作描述，真实结果以 raw/merged JUnit 为准。
- 不要修改 `frontend-build` 作业；它不参与 Python JUnit 报告。
- 元数据生成失败先看 `make_ci_report` stderr（字段缺失、raw 损坏、重复 testId、
  `self_digest` 缺失/异常等明确信息）；不要在脚本里添加“备用摘要算法”或静默跳过
  坏 raw。
- 改动本目录后运行上面的本目录测试；若平台 `verification.py` 的公开入口变化，
  `test_ci_reporting.py` 中的对接测试会提示（平台模块不可导入时该部分会 skip）。
