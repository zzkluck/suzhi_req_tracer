# GTest 测试执行追溯摘要 — SSY TraceWeave GTest 合成演示（非适航证据）

> **SYNTHETIC DEMO / 合成演示数据**：非适航证据，未连接真实 CI。

> **执行结果仅说明该次运行中 GTest 报告的事实；不等于需求验证充分、独立验证完成或适航批准。** `all_passed` 只是所选运行中全部期望已注册实例通过，不是“已验证/合规”。

## 收集与运行概览

- 收集状态 collection.status: `complete`
- snapshotId: `gtest-demo-20261217` · repoKey: `ADM-RESEARCH-FIXTURE`
- commit: `0000000000000000000000000000000000000000` · collectedAt: `2026-12-17T00:00:00Z`
- scope: synthetic research fixture: 4 real local GTest 1.18.0 runs (basic/filtered/repeat=2/disabled+also_run_disabled), not CI attestation
- 已接收/拒绝运行: 4 / 0
- 模板 8（有 @verifies 声明 7，未映射模板 1）；注册实例 9（已映射 9）；孤立验证声明 0；诊断 1
- 当前投影 selectedRunId: `research-fixture-basic_run-20261217` · selectionRule: `explicit-primary-run` · freshness: `current` · status: `available`
- 声明: GTest execution facts only: all_passed means every expected registered instance passed in the selected run; it is not verification sufficiency, approval or certification.

所有验证关系目前只是**候选声明（candidate-unapproved）**；本引擎不含评审/批准工作流，`@verifies` 标签存在不等于已批准。

## 需求级执行状态（所选运行，仅执行事实）

| LLR | executionState | 期望实例数 | 已观测通过 | 已观测失败 | 未观测(notrun) | skipped | disabled | 关联模板 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| SSY-LLR-003 | `all_passed` | 4 | 4 | 0 | 0 | 0 | 0 | twtc_a0e588fe60c34e525fee1e9e, twtc_0d7e6a91872eb5ed5ece78dd, twtc_dbe98240760d1f64a983a7f4 |
| SSY-LLR-004 | `all_passed` | 1 | 1 | 0 | 0 | 0 | 0 | twtc_0d7e6a91872eb5ed5ece78dd |
| SSY-LLR-005 | `failed` | 2 | 1 | 1 | 0 | 0 | 0 | twtc_3d14dbbe0cdf9669ad2ef6b2, twtc_6e59f3ed40e9722263790a81 |
| SSY-LLR-006 | `incomplete` | 2 | 0 | 0 | 0 | 1 | 1 | twtc_964f786e0d4af6f206707ef9, twtc_15ce68a47ffe3e88f578ac6d |
| SSY-LLR-007 | `all_passed` | 1 | 1 | 0 | 0 | 0 | 0 | twtc_6e59f3ed40e9722263790a81 |
| SSY-LLR-008 | `no_tests` | 0 | 0 | 0 | 0 | 0 | 0 | — |

状态含义：`all_passed`=所选运行中全部期望注册实例通过；`failed`=至少一个失败；`incomplete`=通过/跳过/禁用/未运行混合；`notrun`=期望实例全部未出现在 XML；`no_tests`=该二进制没有关联到本 LLR 的已注册实例；`stale`=所选运行绑定 commit 与收集 commit 不一致。

## 运行（testRuns）

| runId | accepted | commit | freshness | filter | repeat | exitCode | XML summary | error/warning issues |
| --- | --- | --- | --- | --- | ---: | ---: | --- | --- |
| `research-fixture-basic_run-20261217` | true | `0000000000000000000000000000000000000000` | `current` | `` | 1 | 1 | passed=6, failed=1, skipped=1, disabled=1 | 0 error / 0 warning |
| `research-fixture-disabled_enabled_run-20261217` | true | `0000000000000000000000000000000000000000` | `current` | `` | 1 | 1 | passed=7, failed=1, skipped=1, disabled=0 | 0 error / 0 warning |
| `research-fixture-filtered_run-20261217` | true | `0000000000000000000000000000000000000000` | `current` | `AltitudeTest.*` | 1 | 0 | passed=2, failed=0, skipped=0, disabled=0 | 0 error / 0 warning |
| `research-fixture-repeat_run-20261217` | true | `0000000000000000000000000000000000000000` | `current` | `AltitudeTest.StepWithinRange` | 2 | 0 | passed=1, failed=0, skipped=0, disabled=0 | 0 error / 1 warning |

## 测试诊断（tests.issues）

| severity | code | message | subject |
| --- | --- | --- | --- |
| warning | `TW-TEST-UNMAPPED` | registered/executed test has no usable @verifies relation to a known LLR; kept as an unmapped test, not assumed to be verification evidence | test=UnannotatedTest.PassesButHasNoVerificationAnnotation, file=tests/gtest/sample_tests.cpp, line=76, templateKey=twtc_9385a8dc9b17f25bcfc6e876 |

## 边界

- 原始 `<failure>` / `<skipped>` 文本不进入规范结果；只保留失败消息 SHA-256 摘要、计数与时长。
- `accepted=true` 仅指本次 XML/manifest 内部一致（哈希、参数过滤、退出码、计数）；不是 CI 签名、真实二进制溯源或新鲜度证明。
- 没有连接到 DOORS 测试模块、没有批准工作流、没有覆盖率导入、没有重试聚合（`--gtest_repeat>1` 只给 warning，XML 仍只一条）。

