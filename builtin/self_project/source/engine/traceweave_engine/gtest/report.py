"""Short, human-readable Markdown report of the optional Google Test domain."""

from __future__ import annotations

from typing import Any, Dict, List


def _md(value: object) -> str:
    """Escape a value for a Markdown table cell / inline code.

    @satisfies TW-LLR-169
    """
    return str(value if value is not None else "").replace("|", "\\|").replace("\n", " ")


def gtest_has_domain(model: Dict[str, Any]) -> bool:
    """True only when the model carries all three additive test-domain keys.

    @satisfies TW-LLR-169
    """
    return all(key in model for key in ("tests", "testCases", "testRuns"))


def build_gtest_markdown(model: Dict[str, Any]) -> str:
    """Return a concise Markdown summary of test-domain facts for ``model``.

    @satisfies TW-LLR-169
    """
    if not gtest_has_domain(model):
        raise ValueError("model has no tests/testCases/testRuns domain")
    project = model.get("project", {}) or {}
    tests = model["tests"]
    states = tests["requirementStates"]
    projection = tests["projection"]
    stats_tests = (model.get("stats") or {}).get("tests", {})
    lines: List[str] = []
    add = lines.append
    add(f"# GTest 测试执行追溯摘要 — {_md(project.get('name', ''))}")
    add("")
    if model.get("demo") is True:
        add("> **SYNTHETIC DEMO / 合成演示数据**：非适航证据，未连接真实 CI。")
        add("")
    add(
        "> **执行结果仅说明该次运行中 GTest 报告的事实；不等于需求验证充分、独立验证完成或适航批准。**"
        " `all_passed` 只是所选运行中全部期望已注册实例通过，不是“已验证/合规”。"
    )
    add("")
    collection = tests["collection"]
    add("## 收集与运行概览")
    add("")
    add(f"- 收集状态 collection.status: `{_md(collection['status'])}`")
    add(f"- snapshotId: `{_md(collection.get('snapshotId'))}` · repoKey: `{_md(collection['repoKey'])}`")
    add(f"- commit: `{_md(collection['commit'])}` · collectedAt: `{_md(collection['collectedAt'])}`")
    add(f"- scope: {_md(collection.get('scope', ''))}")
    add(f"- 已接收/拒绝运行: {stats_tests.get('acceptedRuns', 0)} / {stats_tests.get('rejectedRuns', 0)}")
    add(
        f"- 模板 {stats_tests.get('templates', 0)}（有 @verifies 声明 {stats_tests.get('annotatedTemplates', 0)}，"
        f"未映射模板 {stats_tests.get('unmappedTemplates', 0)}）；注册实例 {stats_tests.get('registeredInstances', 0)}"
        f"（已映射 {stats_tests.get('mappedInstances', 0)}）；孤立验证声明 {stats_tests.get('orphanVerificationLinks', 0)}；诊断 {stats_tests.get('issues', 0)}"
    )
    add(
        f"- 当前投影 selectedRunId: `{_md(projection.get('selectedRunId'))}` · selectionRule: `{_md(projection.get('selectionRule'))}`"
        f" · freshness: `{_md(projection.get('freshness'))}` · status: `{_md(projection.get('status'))}`"
    )
    add(f"- 声明: {projection.get('meaning', '')}")
    add("")
    add("所有验证关系目前只是**候选声明（candidate-unapproved）**；本引擎不含评审/批准工作流，`@verifies` 标签存在不等于已批准。")
    add("")

    add("## 需求级执行状态（所选运行，仅执行事实）")
    add("")
    if states:
        add("| LLR | executionState | 期望实例数 | 已观测通过 | 已观测失败 | 未观测(notrun) | skipped | disabled | 关联模板 |")
        add("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |")
        for state in states:
            cases = state.get("cases", [])
            outcome_counts: Dict[str, int] = {}
            for case in cases:
                outcome_counts[case["outcome"]] = outcome_counts.get(case["outcome"], 0) + 1
            add(
                "| {rid} | `{exec_state}` | {n} | {passed} | {failed} | {notrun} | {skipped} | {disabled} | {links} |".format(
                    rid=_md(state["requirementId"]),
                    exec_state=_md(state["executionState"]),
                    n=state.get("expectedCount", len(cases)),
                    passed=outcome_counts.get("passed", 0),
                    failed=outcome_counts.get("failed", 0),
                    notrun=outcome_counts.get("notrun", 0),
                    skipped=outcome_counts.get("skipped", 0),
                    disabled=outcome_counts.get("disabled", 0),
                    links=_md(", ".join(state.get("linkedTemplateKeys", [])) or "—"),
                )
            )
    else:
        add(f"无可用的已接受运行（projection.status = `{_md(projection.get('status'))}`）；不显示为 0 个测试或通过。")
    add("")
    add("状态含义：`all_passed`=所选运行中全部期望注册实例通过；`failed`=至少一个失败；`incomplete`=通过/跳过/禁用/未运行混合；"
        "`notrun`=期望实例全部未出现在 XML；`no_tests`=该二进制没有关联到本 LLR 的已注册实例；`stale`=所选运行绑定 commit 与收集 commit 不一致。")
    add("")

    add("## 运行（testRuns）")
    add("")
    if model["testRuns"]:
        add("| runId | accepted | commit | freshness | filter | repeat | exitCode | XML summary | error/warning issues |")
        add("| --- | --- | --- | --- | --- | ---: | ---: | --- | --- |")
        for run in model["testRuns"]:
            summary = run.get("summary")
            if isinstance(summary, dict):
                sum_text = f"passed={summary['passed']}, failed={summary['failed']}, skipped={summary['skipped']}, disabled={summary['disabled']}"
            else:
                sum_text = "— (rejected: no outcomes)"
            issues = run.get("issues", [])
            error_n = sum(1 for item in issues if item.get("severity") == "error")
            warn_n = sum(1 for item in issues if item.get("severity") == "warning")
            add(
                f"| `{_md(run['runId'])}` | {str(run['accepted']).lower()} | `{_md((run.get('binding') or {}).get('commit'))}` | "
                f"`{_md((run.get('binding') or {}).get('freshness'))}` | `{_md(run.get('filter'))}` | {run.get('repeat')} | "
                f"{_md(run.get('exitCode'))} | {sum_text} | {error_n} error / {warn_n} warning |"
            )
    else:
        add("未提供运行。")
    add("")

    add("## 测试诊断（tests.issues）")
    add("")
    if tests["issues"]:
        add("| severity | code | message | subject |")
        add("| --- | --- | --- | --- |")
        for item in tests["issues"]:
            subject = item.get("subject")
            subject_text = ", ".join(f"{k}={v}" for k, v in subject.items()) if isinstance(subject, dict) else ""
            add(f"| {_md(item['severity'])} | `{_md(item['code'])}` | {_md(item.get('message'))} | {_md(subject_text)} |")
    else:
        add("无 tests.issues。")
    add("")

    rejected = [run for run in model["testRuns"] if not run.get("accepted")]
    if rejected:
        add("## 被拒绝的运行（accepted=false，不产生需求执行状态）")
        add("")
        for run in rejected:
            codes = ", ".join(sorted({item.get("code", "?") for item in run.get("issues", []) if item.get("severity") == "error"}))
            add(f"- `{_md(run['runId'])}`: {codes or '—'}")
        add("")

    add("## 边界")
    add("")
    add("- 原始 `<failure>` / `<skipped>` 文本不进入规范结果；只保留失败消息 SHA-256 摘要、计数与时长。")
    add("- `accepted=true` 仅指本次 XML/manifest 内部一致（哈希、参数过滤、退出码、计数）；不是 CI 签名、真实二进制溯源或新鲜度证明。")
    add("- 没有连接到 DOORS 测试模块、没有批准工作流、没有覆盖率导入、没有重试聚合（`--gtest_repeat>1` 只给 warning，XML 仍只一条）。")
    add("")
    return "\n".join(lines) + "\n"
