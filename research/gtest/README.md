# Google Test ↔ LLR 测试追溯研究资产

本目录是 **Google Test 与低级需求（LLR）测试追溯** 专项的研究原型与实测证据，不是生产代码、不是工具资格证据、也不是适航符合性证据。
完整方案、适用边界与集成建议见 [`docs/proposal/05-test-traceability.md`](../../docs/proposal/05-test-traceability.md)。

## 目录

| 路径 | 内容 |
|---|---|
| `prototype/tw_gtest.py` | 纯 Python 标准库研究原型；三个子命令 `scan` / `import-xml` / `report` |
| `tests/test_tw_gtest.py` | 28 个 `unittest` 用例（26 个原用例 + 2 个本次补的回归用例） |
| `fixtures/gtest_real/sample_tests.cpp` | **合成** 的 80 行 GTest 夹具（不是航电代码、不是真实需求）；含 TEST / TEST_F / TEST_P、失败、运行时跳过、DISABLED_、未标注测试 |
| `fixtures/doxygen_probe/Doxyfile` | Doxygen 1.18.0 探针配置 |
| `fixtures/manifests/*.manifest.json` | 研究用运行清单；commit 为全零占位、时间是人工推导，**不是 CI 认证** |
| `fixtures/synthetic/requirements.json` | 合成 LLR 清单 `SSY-LLR-003..008` |
| `real_output/*.xml`, `*.stdout.txt` | 本地编译的 GTest 1.18.0 真实运行原始输出（4 种运行）+ `--gtest_list_tests` + 工具链 |
| `real_output/doxygen_1.18_probe/` | 归档的 Doxygen 1.18.0 probe XML、告警日志与运行元数据（与 `.build/doxygen-probe/xml/` 对应文件哈希一致） |
| `demo_output/tests.json` | `scan` 产出：`tw.gtest-tests/0.1`，8 个模板/7 个带标注/1 个未映射 |
| `demo_output/run_*.json` | `import-xml` 产出：`tw.gtest-run/0.1`，4 次运行 |
| `demo_output/report_*.json` | `report` 产出：`tw.gtest-report/0.1`，基于合成 LLR 快照的执行状态 |
| `.build/sample_tests` | 本地编译的测试二进制（SHA-256 与 manifest 的 `binarySha256` 一致） |
| `.sources/` | googletest 1.18.0 官方发行包解压副本、官方文档抓取、FAA AC 20-115D、RTCA 公开页、Rapita 公开文章；来源清单以报告为准 |
| `verification/repro/` | 2026-12-17 再次运行 `.build/sample_tests` 生成的 4 种 XML/stdout 与注册清单（时间字段与归档不同，归一化后与 `real_output/` 一致） |
| `verification/regenerated/` | 修复后重新用原型 CLI 生成的中间产物，已同步到 `demo_output/` |
| `verification/unittest_after_fix.log` | 修复后 `unittest -v` 原始输出，28 tests OK |

> 读取 `fixtures/`、`real_output/`、`demo_output/` 时请始终记住：**需求与夹具是合成研究数据，运行是真实的本地 GTest 运行；清单的管理字段是研究脚手架，不是 CI 签名/批准记录。**

## 原型命令（从 `research/gtest` 目录运行）

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v

python3 prototype/tw_gtest.py scan \
  --source-root fixtures/gtest_real --repo-key ADM-RESEARCH --out demo_output/tests.json

python3 prototype/tw_gtest.py import-xml \
  --xml real_output/basic_run.xml \
  --manifest fixtures/manifests/basic_run.manifest.json \
  --out demo_output/run_basic_run.json

python3 prototype/tw_gtest.py report \
  --tests demo_output/tests.json --run demo_output/run_basic_run.json \
  --requirements fixtures/synthetic/requirements.json \
  --registered real_output/registered_tests.txt \
  --out demo_output/report_basic_run.json
```

退出码：`scan` 有 `error` 级 issue 返回 1（只有 warning 返回 0）；`import-xml` / `report` 仅 `accepted=true` 返回 0。输出 JSON 始终写出，便于查看具体 `issues`。

重跑真实 GTest（输出写到新目录，避免覆盖归档）：

```bash
.build/sample_tests --gtest_list_tests
.build/sample_tests --gtest_output=xml:verification/repro/basic_run.xml
.build/sample_tests --gtest_filter='AltitudeTest.*' --gtest_output=xml:verification/repro/filtered_run.xml
.build/sample_tests --gtest_filter=AltitudeTest.StepWithinRange --gtest_repeat=2 --gtest_output=xml:verification/repro/repeat_run.xml
.build/sample_tests --gtest_also_run_disabled_tests --gtest_output=xml:verification/repro/disabled_enabled_run.xml
```

## 原型已实现（仅此范围）

1. **静态扫描**：用一个小状态机屏蔽 `//`、`/* */`、普通字符串/字符字面量，仅把紧邻 `TEST/TEST_F/TEST_P` 单行宏头之前的 Doxygen 风格文档注释（`///`、`//!`、`/** */`）里的 `@verifies <单个 LLR-ID>` 关联到源码模板。多行宏头、`TYPED_TEST*`、原始字符串字面量、预处理条件编译求值均**不支持**；不是 C++ 解析器。
2. **GTest XML 导入并规范化**：接受 XSD 之外的严格子集校验（大小上限、UTF-8、拒绝 DTD/ENTITY、根元素/计数对账、逐用例状态规则、重复 fullName 毒化）；只把失败消息的 SHA-256 摘要放进规范化结果。
3. **清单一致性与对账**：检查 `xmlSha256`、退出码与结果自相矛盾、manifest 基本身份字段；本次补上 `filter` 与 `command` 中 `--gtest_filter` 必须一致。将精确二进制的 `--gtest_list_tests` 注册清单与源码模板、XML 结果对账，生成每个合成 LLR 的 `executionState`（`all_passed/failed/error/incomplete/notrun/no_tests`）。

## 明确未实现（不要对外宣称）

- 不是产品、未接入 Engine/Web、未接 DOORS/DXL、未实现评审工作流或批准状态管理。
- 不验证 `binarySha256` 对应的真实二进制、不查 Git commit、不判新鲜度/过期、不验证 manifest 签名或 CI 认证；`accepted` 只表示原型内部自洽。
- 不导入 GTest JSON、JUnit、CTest、Bazel；不执行测试；不处理覆盖率（gcov/LLVM 等）；不计算孤儿测试以外的验证覆盖率指标。
- 不把 Doxygen XML 纳入原型（Doxygen 1.18 probe 是独立归档实验）；不把注释当作运行时强制。
- `TEST_P` 的匹配按 `Prefix/Suite` 与 `Name/Param` 命名形态剥离，属于启发式子集；不处理 `TYPED_TEST*`，不能承诺所有自定义参数名/多实例化形态。
- 没有处理重试/`--gtest_repeat` 的多次迭代聚合（只实测到：重复 2 轮 stdout 有 2 轮、XML 只有 1 条 testcase，原型按 XML 的 1 条计，并仍按全量注册清单把未跑测试标 `notrun`）。

## 复现、核验与修订摘要

- 原 26 个用例全过；本次修复两处真实缺陷并补 2 个回归用例后 28 个全过：
  1. `fixtures/manifests/repeat_run.manifest.json` 原 `filter: null` 与 command 内 `--gtest_filter=AltitudeTest.StepWithinRange` 不一致仍被接受 → 修正 manifest，并在 prototype 增加 argv 过滤器一致性校验（`TW-RUN-FILTER-MISMATCH` / `TW-RUN-FILTER-COMMAND-CONFLICT`）。重新生成后只有 `demo_output/run_repeat_run.json` 的 `run.filter` 变化。
  2. `scan` 在输出含 error 级 issue 时仍返回 0 → 现在返回 1，并补 CLI 退出码测试。
- 复跑 `.build/sample_tests` 四种运行退出码分别 1/0/0/1，归一化时间字段后 XML 与 stdout 和 `real_output/` 逐字一致。
- Doxygen 1.18.0 探针：归档 XML 与 `.build/doxygen-probe/xml` 哈希一致，7 个带标注宏位点有原生 `<verifies>`（9 条 requirement ref），第 8 个未标注 `TEST` 无 verifies；9 条 `unknown requirement` 告警、无 `requirements.xml`。Doxygen 把宏当伪函数 `TEST/TEST_F/TEST_P`，**没有**生成 TEST_P 的运行实例；GTest 本身完全不解析注释。归档形成后未重跑 Doxygen，只核验了归档 XML/日志与两份副本的 SHA-256。
