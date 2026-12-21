# GTest 测试追溯合成演示输入（engine/demo/gtest）

**全部是合成数据，不是适航证据、不是真实 CI、不是 DOORS 导出。**

- `workspace/requirements/LLR_Snapshot.doors.csv`：6 条合成 LLR `SSY-LLR-003..008`。
- `workspace/src/gtest_demo.c`：合成实现源码，仅用 `@satisfies` 标注 003/004/005，用来展示 v1 实现覆盖统计不受测试域影响。
- `workspace/tests/gtest/sample_tests.cpp`：从 `research/gtest/fixtures/gtest_real/sample_tests.cpp` **原样复制**的合成 GTest 夹具（8 个模板：TEST/TEST_F/TEST_P；1 个故意失败、1 个 GTEST_SKIP、1 个 DISABLED_、1 个未标注）。
- `input/*.xml`、`input/manifests/*.json`、`input/registered_tests.txt`：从 `research/gtest/real_output` 与 `research/gtest/fixtures/manifests` 原样复制的真实 GTest 1.18.0 本地运行输出与研究清单。commit 是全零占位，时间/环境字段是研究脚手架，**不是 CI 签名或批准记录**。

重新生成演示产物见 `engine/README.md` 的 GTest 章节。
