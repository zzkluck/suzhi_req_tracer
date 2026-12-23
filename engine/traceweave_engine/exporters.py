"""Human-facing exporters: traceability CSV and self-contained audit HTML.

Both exporters are pure functions of an already verified model and escape all
model-provided text.  The HTML output embeds its CSS and loads no scripts,
fonts, images or other external resources.
"""

from __future__ import annotations

import csv
import html
import io
from typing import Any, Dict, Iterable, List, Sequence

from . import TOOL_NAME, __version__

_PIPE = " | "

#: Leading characters that spreadsheet programs may interpret as formulas.
_FORMULA_PREFIXES = ("=", "+", "-", "@")
_FORMULA_TRIGGER_CHARS = "\t\r\n"

CSV_COLUMNS: Sequence[str] = (
    "Requirement ID",
    "Title",
    "Module",
    "Module Version",
    "Coverage",
    "Code Location Count",
    "Code Files",
    "Symbols",
    "Code Locations",
    "Evidence",
    "UIDs",
    "Source File",
    "Source Row",
    "Gap Reason",
)

#: Optional columns appended only when ``include_tests=True`` is requested.  They
#: are a separate test-execution view and never change the v1 implementation columns.
TEST_CSV_COLUMNS: Sequence[str] = (
    "Test Execution State",
    "Test Run ID",
    "Test Freshness",
    "Expected Test Count",
    "Linked Test Templates",
    "Test Case Outcomes",
)


def csv_cell_has_formula_risk(value: str) -> bool:
    """Whether a cell could be interpreted as a formula by a spreadsheet importer.

    Covers the classic ``= + - @`` prefixes, a leading tab/CR/LF, and those
    characters after leading ASCII whitespace (spreadsheet importers may trim
    leading whitespace before formula recognition).

    @satisfies TW-LLR-157
    """
    if not value:
        return False
    if value[0] in _FORMULA_TRIGGER_CHARS:
        return True
    return value.lstrip(" \t\r\n\f\v").startswith(_FORMULA_PREFIXES)


def protect_csv_cell(value: object) -> str:
    """Encode one CSV cell against spreadsheet formula injection (CWE-1236).

    The encoding is deterministic and reversible with :func:`restore_csv_cell`:

    * formula-risk text gets one leading apostrophe (``=1+1`` -> ``'=1+1``);
    * text already starting with ``'`` is doubled (``'foo`` -> ``''foo``) so
      an apostrophe added by this guard is always unambiguous;
    * every other cell is unchanged.

    The canonical JSON model stays the exact source of truth; the guard only
    affects CSV presentation cells.

    @satisfies TW-LLR-157
    """
    text = str(value)
    if text.startswith("'") or csv_cell_has_formula_risk(text):
        return "'" + text
    return text


def restore_csv_cell(value: str) -> str:
    """Inverse of :func:`protect_csv_cell` for one parsed CSV cell.

    @satisfies TW-LLR-157
    """
    if value.startswith("''"):
        return value[1:]
    if value.startswith("'") and csv_cell_has_formula_risk(value[1:]):
        return value[1:]
    return value


def _test_states_by_requirement(model: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    tests = model.get("tests")
    if not isinstance(tests, dict):
        return {}
    return {
        state["requirementId"]: state
        for state in tests.get("requirementStates", [])
        if isinstance(state, dict) and isinstance(state.get("requirementId"), str)
    }


def _locations_by_requirement(model: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for location in model["codeLocations"]:
        # Orphan references are not valid anchors and never count toward coverage.
        if location.get("status") != "linked":
            continue
        grouped.setdefault(location["requirementId"], []).append(location)
    return grouped


def build_trace_csv(model: Dict[str, Any], include_tests: bool = False) -> str:
    """Return one RFC-4180 record per requirement in model order.

    All linked code locations of a requirement stay on its single row.  Parallel
    multi-value cells use ``" | "`` as separator and share the same location
    order, so the i-th entry of Code Files / Symbols / Code Locations / Evidence /
    UIDs describes the same anchor.  Cells containing commas, quotes or newlines
    are quoted by the csv module.  Lines end with CRLF.

    @satisfies TW-LLR-157
    """
    if include_tests and "tests" not in model:
        raise ValueError("include_tests=True requires a model with the optional tests/testCases/testRuns domain")
    grouped = _locations_by_requirement(model)
    test_states = _test_states_by_requirement(model) if include_tests else {}
    columns = list(CSV_COLUMNS)
    if include_tests:
        columns.extend(TEST_CSV_COLUMNS)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(columns)
    for requirement in model["requirements"]:
        rid = requirement["id"]
        locations = grouped.get(rid, [])
        source = requirement.get("source", {}) or {}
        covered = bool(locations)
        row = [
                rid,
                requirement.get("title", ""),
                source.get("module", ""),
                source.get("moduleVersion", ""),
                "covered" if covered else "gap",
                str(len(locations)),
                _PIPE.join(str(loc["file"]) for loc in locations),
                _PIPE.join(str(loc["symbol"]) for loc in locations),
                _PIPE.join(f"{loc['file']}:{loc['anchorLine']}" for loc in locations),
                _PIPE.join(str(loc["evidence"]) for loc in locations),
                _PIPE.join(str(loc["uid"]) for loc in locations),
                str(source.get("file", "")),
                str(source.get("row", "")),
                "" if covered else "no-code-anchor",
            ]
        if include_tests:
            state = test_states.get(rid)
            if state is None:
                row.extend(["", "", "", "", "", ""])
            else:
                cases = state.get("cases", [])
                row.extend(
                    [
                        str(state.get("executionState", "")),
                        str(state.get("runId", "")),
                        str(state.get("freshness", "")),
                        str(state.get("expectedCount", len(cases))),
                        _PIPE.join(str(key) for key in state.get("linkedTemplateKeys", [])),
                        _PIPE.join(f"{case.get('fullName')}={case.get('outcome')}" for case in cases),
                    ]
                )
        # Spreadsheet formula-injection guard (CWE-1236): every text cell,
        # including optional test metadata columns, is encoded consistently.
        writer.writerow([protect_csv_cell(cell) for cell in row])
    return buffer.getvalue()


_CSS = """
:root { color-scheme: light; --ink:#132238; --muted:#52647a; --line:#d5deea; --bg:#f4f7fb; --card:#ffffff; --accent:#0b5cab; --ok:#0d6b45; --warn:#9a4b00; }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font: 14px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; }
main { max-width: 1180px; margin: 0 auto; padding: 28px 24px 56px; }
header { border-bottom: 3px solid var(--accent); padding-bottom: 16px; margin-bottom: 18px; }
h1 { margin: 0 0 4px; font-size: 26px; letter-spacing: .2px; }
h2 { margin: 30px 0 10px; font-size: 18px; }
.sub { color: var(--muted); margin: 2px 0; }
.badge { display:inline-block; padding: 2px 9px; border-radius: 999px; font-size: 12px; font-weight: 600; white-space: nowrap; }
.badge.linked { background:#e2f3ea; color:var(--ok); }
.badge.gap { background:#fff0dc; color:var(--warn); }
.badge.orphan { background:#fde8e8; color:#9b1c1c; }
.cards { display:flex; flex-wrap:wrap; gap:10px; margin:14px 0 8px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:8px; padding:10px 16px; min-width:118px; }
.card b { display:block; font-size:22px; line-height:1.25; }
.card span { color:var(--muted); font-size:12px; }
.notice { background:#fff8e6; border:1px solid #e9d39a; border-left:4px solid #b7791f; padding:9px 13px; border-radius:4px; margin:12px 0; }
.panel { background:var(--card); border:1px solid var(--line); border-radius:8px; overflow:auto; }
table { width:100%; border-collapse:collapse; font-size:13px; }
th, td { text-align:left; vertical-align:top; padding:8px 10px; border-bottom:1px solid var(--line); }
th { background:#eaf0f7; font-weight:600; white-space:nowrap; }
tr:last-child td { border-bottom:0; }
code, .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace; font-size:12px; }
code { background:#eef2f7; border-radius:3px; padding:1px 4px; overflow-wrap:anywhere; }
ul.loc { list-style:none; margin:0; padding:0; }
ul.loc li { margin:0 0 4px; }
.muted { color:var(--muted); }
.tiny { font-size:12px; }
.empty { color:var(--muted); font-style:italic; }
.footer { margin-top:28px; color:var(--muted); font-size:12px; border-top:1px solid var(--line); padding-top:12px; }
h2 .count { color:var(--muted); font-weight:400; font-size:13px; margin-left:6px; }
pre { margin:0; white-space:pre-wrap; overflow-wrap:anywhere; font:12px/1.5 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
"""


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _badge(status: str, label: str | None = None) -> str:
    return f'<span class="badge {_esc(status)}">{_esc(label if label is not None else status)}</span>'


def _tests_html(model: Dict[str, Any]) -> List[str]:
    """Separate test-execution section appended only for ``include_tests=True``.

    @satisfies TW-LLR-158
    """
    out: List[str] = []
    add = out.append
    tests = model.get("tests", {})
    stats_tests = model.get("stats", {}).get("tests", {})
    projection = tests.get("projection", {})
    tests_issues = tests.get("issues", [])
    add('<h2>测试执行快照（独立域，仅执行事实）<span class="count">非 v1 覆盖统计，不是验证结论</span></h2>')
    add(
        '<div class="notice"><strong>执行结果仅说明该次运行中 GTest 报告的事实；不等于需求验证充分、独立验证完成或适航批准。</strong> '
        '测试状态不进入上方 <code>covered/gaps/coveragePct</code>；<code>all_passed</code> 只表示所选运行中全部期望已注册实例通过。'
        '所有 <code>@verifies</code> 关系当前均为 candidate-unapproved 候选声明，没有批准工作流。</div>'
    )
    add(
        f'<p class="muted tiny">collection.status=<code>{_esc(tests.get("collection", {}).get("status", ""))}</code> · '
        f'snapshotId=<code>{_esc(tests.get("collection", {}).get("snapshotId"))}</code> · '
        f'repoKey=<code>{_esc(tests.get("collection", {}).get("repoKey", ""))}</code> · '
        f'commit=<code>{_esc(tests.get("collection", {}).get("commit", ""))}</code> · '
        f'投影运行=<code>{_esc(projection.get("selectedRunId"))}</code> · selectionRule=<code>{_esc(projection.get("selectionRule"))}</code> · '
        f'freshness=<code>{_esc(projection.get("freshness"))}</code></p>'
    )
    add(
        f'<p class="muted tiny">模板 {_esc(stats_tests.get("templates", 0))}（有标注 {_esc(stats_tests.get("annotatedTemplates", 0))}）· '
        f'注册实例 {_esc(stats_tests.get("registeredInstances", 0))}（已映射 {_esc(stats_tests.get("mappedInstances", 0))}）· '
        f'已接受/拒绝运行 {_esc(stats_tests.get("acceptedRuns", 0))}/{_esc(stats_tests.get("rejectedRuns", 0))} · '
        f'孤立验证声明 {_esc(stats_tests.get("orphanVerificationLinks", 0))} · 测试诊断 {_esc(stats_tests.get("issues", 0))}</p>'
    )
    states = tests.get("requirementStates", [])
    if states:
        add('<h3>每需求执行状态（所选运行）</h3>')
        add('<div class="panel"><table><thead><tr><th>需求 ID</th><th>executionState</th><th>期望实例</th><th>通过 / 失败 / 未运行 / 跳过 / 禁用</th><th>已观测实例</th><th>关联模板</th></tr></thead><tbody>')
        for state in states:
            cases = state.get("cases", [])
            counts = {"passed": 0, "failed": 0, "notrun": 0, "skipped": 0, "disabled": 0, "error": 0}
            for case in cases:
                name = case.get("outcome")
                if name in counts:
                    counts[name] += 1
            observed = "; ".join(
                f"{case.get('fullName')} = {case.get('outcome')}" for case in cases if case.get("observedInXml")
            ) or "—"
            add("<tr>")
            add(f'<td class="mono">{_esc(state.get("requirementId"))}</td>')
            add(f'<td><code>{_esc(state.get("executionState"))}</code></td>')
            add(f'<td>{_esc(state.get("expectedCount", len(cases)))}</td>')
            add(
                f'<td>{counts["passed"]} / {counts["failed"]} / {counts["notrun"]} / {counts["skipped"]} / {counts["disabled"]}</td>'
            )
            add(f'<td class="tiny mono">{_esc(observed)}</td>')
            add(f'<td class="tiny mono">{_esc(", ".join(state.get("linkedTemplateKeys", [])) or "—")}</td>')
            add("</tr>")
        add("</tbody></table></div>")
    else:
        add('<p class="empty">没有已接受的运行（projection.status = ' + _esc(projection.get("status", "no_accepted_run")) + '）；不显示为通过或 0 个测试。</p>')
    runs = model.get("testRuns", [])
    if runs:
        add('<h3>运行证据 testRuns</h3>')
        add('<div class="panel"><table><thead><tr><th>runId</th><th>accepted</th><th>commit</th><th>freshness</th><th>filter</th><th>repeat</th><th>exitCode</th><th>XML 摘要</th><th>证据哈希</th></tr></thead><tbody>')
        for run in runs:
            summary = run.get("summary")
            if isinstance(summary, dict):
                summary_text = (
                    f"passed={summary.get('passed')}, failed={summary.get('failed')}, skipped={summary.get('skipped')}, "
                    f"disabled={summary.get('disabled')}, notrun={summary.get('notrun')}, error={summary.get('error')}"
                )
            else:
                summary_text = "— (rejected: no outcomes)"
            raw_evidence = run.get("rawEvidence", {}) or {}
            binding = run.get("binding", {}) or {}
            add("<tr>")
            add(f'<td class="mono">{_esc(run.get("runId"))}</td>')
            add(f'<td>{_esc(str(run.get("accepted")).lower())}</td>')
            add(f'<td class="mono tiny">{_esc(binding.get("commit"))}</td>')
            add(f'<td><code>{_esc(binding.get("freshness"))}</code></td>')
            add(f'<td class="mono tiny">{_esc(run.get("filter"))}</td>')
            add(f'<td>{_esc(run.get("repeat"))}</td>')
            add(f'<td>{_esc(run.get("exitCode"))}</td>')
            add(f'<td class="tiny">{_esc(summary_text)}</td>')
            add(f'<td class="tiny mono">{_esc(raw_evidence.get("xmlSha256"))}</td>')
            add("</tr>")
        add("</tbody></table></div>")
    if tests_issues:
        add('<h3>测试域诊断 tests.issues</h3>')
        add('<div class="panel"><table><thead><tr><th>级别</th><th>代码</th><th>消息</th></tr></thead><tbody>')
        for item in tests_issues:
            add(
                f'<tr><td>{_esc(item.get("severity"))}</td><td class="mono">{_esc(item.get("code"))}</td><td>{_esc(item.get("message"))}</td></tr>'
            )
        add("</tbody></table></div>")
    return out


def build_audit_html(model: Dict[str, Any], include_tests: bool = False) -> str:
    """Return a complete standalone HTML audit summary (inline CSS, no scripts/network assets).

    Every model-provided value is HTML-escaped; the report carries the
    coverage-is-not-verification boundary, requirement/anchor/gap/orphan/issue
    summaries and source hashes.  Test-domain content is appended only when
    ``include_tests=True``.

    @satisfies TW-LLR-158
    """
    project = model.get("project", {}) or {}
    if include_tests and "tests" not in model:
        raise ValueError("include_tests=True requires a model with the optional tests/testCases/testRuns domain")
    stats = model["stats"]
    sources = model.get("sources", {}) or {}
    grouped = _locations_by_requirement(model)
    parts: List[str] = []
    add = parts.append

    add("<!DOCTYPE html>")
    add('<html lang="zh-CN">')
    add("<head>")
    add('<meta charset="utf-8">')
    add('<meta name="viewport" content="width=device-width, initial-scale=1">')
    add(f"<title>{_esc(project.get('name', 'TraceWeave'))} · TraceWeave 审计摘要</title>")
    add(f"<style>{_CSS}</style>")
    add("</head>")
    add("<body><main>")

    # Header
    add("<header>")
    add(f"<h1>{_esc(project.get('name', ''))}</h1>")
    if project.get("englishName"):
        add(f'<p class="sub">{_esc(project["englishName"])}</p>')
    if project.get("description"):
        add(f"<p>{_esc(project['description'])}</p>")
    baseline = project.get("baseline") or "（未设置）"
    add(
        f'<p class="sub">基线 <strong>{_esc(baseline)}</strong>'
        + (f" · 快照日期 {_esc(project['snapshotDate'])}" if project.get("snapshotDate") else "")
        + f" · 生成时间 {_esc(model.get('generatedAt', ''))} UTC</p>"
    )
    if model.get("demo") is True:
        add('<p><span class="badge orphan">SYNTHETIC DEMO · 合成演示</span></p>')
    add("</header>")

    add('<div class="notice"><strong>覆盖 ≠ 验证。</strong> 本报告的覆盖率只表示需求是否被至少一个能解析到代码声明的 '
        '<code>@satisfies</code> 标注覆盖；它不表示需求正确、完整、已验证或已获适航审定。人工评审、测试、'
        '结构覆盖与工具鉴定均不在此报告结论之内。</div>')

    # Stat cards
    add('<div class="cards">')
    cards = [
        ("需求总数", stats["requirements"]),
        ("已标注覆盖 covered", stats["covered"]),
        ("缺口 gaps", stats["gaps"]),
        ("标注覆盖率", f"{stats['coveragePct']}%"),
        ("有效标注位置", stats["validLocations"]),
        ("孤立引用 orphan", stats["orphanReferences"]),
        ("标注总数", stats["totalAnnotations"]),
        ("Issues", stats["issues"]),
    ]
    for label, value in cards:
        add(f'<div class="card"><b>{_esc(value)}</b><span>{_esc(label)}</span></div>')
    add("</div>")

    # Requirements table
    add(f'<h2>需求 → 代码<span class="count">{len(model["requirements"])} 条</span></h2>')
    add('<div class="panel"><table><thead><tr><th>需求 ID / 标题</th><th>来源</th><th>标注状态</th><th>有效代码位置</th></tr></thead><tbody>')
    for requirement in model["requirements"]:
        rid = requirement["id"]
        locations = grouped.get(rid, [])
        source = requirement.get("source", {}) or {}
        add("<tr>")
        add(f'<td><strong class="mono">{_esc(rid)}</strong><br>{_esc(requirement.get("title", ""))}</td>')
        module_text = " · ".join(x for x in (str(source.get("module", "")), str(source.get("moduleVersion", ""))) if x)
        add(
            f'<td class="tiny">{_esc(module_text or "—")}<br><span class="muted mono">{_esc(source.get("file", ""))}:{_esc(source.get("row", ""))}</span></td>'
        )
        if locations:
            add(f"<td>{_badge('linked', 'covered')}</td><td>")
            add('<ul class="loc">')
            for loc in locations:
                add(
                    f'<li><code>{_esc(loc["file"])}:{_esc(loc["anchorLine"])}</code> '
                    f'<strong>{_esc(loc["symbol"])}</strong> <span class="muted mono">{_esc(loc["uid"])}</span><br>'
                    f'<span class="tiny muted">{_esc(loc["evidence"])} · 标签行 {_esc(loc["tagLine"])} · 声明 {_esc(loc["anchorLine"])}–{_esc(loc["endLine"])} · <code>{_esc(loc["signature"])}</code></span></li>'
                )
            add("</ul></td>")
        else:
            add(f'<td>{_badge("gap", "gap")}</td><td><span class="empty">未发现有效代码锚点（no-code-anchor）</span></td>')
        add("</tr>")
    add("</tbody></table></div>")

    # Gaps
    add(f'<h2>缺口 Gaps<span class="count">{len(model["gaps"])} 条</span></h2>')
    if model["gaps"]:
        add('<div class="panel"><table><thead><tr><th>需求 ID</th><th>标题</th><th>原因</th></tr></thead><tbody>')
        for gap in model["gaps"]:
            add(
                f'<tr><td class="mono">{_esc(gap["requirementId"])}</td><td>{_esc(gap["title"])}</td><td>{_badge("gap", gap["reason"])}</td></tr>'
            )
        add("</tbody></table></div>")
    else:
        add('<p class="empty">无缺口。</p>')

    # Orphans
    add(f'<h2>孤立引用 Orphans<span class="count">{len(model["orphans"])} 条</span></h2>')
    add('<p class="muted tiny">源码注释引用了需求快照中不存在的 ID；这些位置不计入有效覆盖，并已生成 ORPHAN_REFERENCE 警告。</p>')
    if model["orphans"]:
        add('<div class="panel"><table><thead><tr><th>引用 ID</th><th>位置</th><th>符号</th><th>证据</th><th>UID</th></tr></thead><tbody>')
        for orphan in model["orphans"]:
            add(
                f'<tr><td class="mono">{_esc(orphan["requirementId"])}</td><td class="mono">{_esc(orphan["file"])}:{_esc(orphan["line"])}</td>'
                f'<td>{_esc(orphan["symbol"])}</td><td><code>{_esc(orphan["evidence"])}</code></td><td class="mono">{_esc(orphan["uid"])}</td></tr>'
            )
        add("</tbody></table></div>")
    else:
        add('<p class="empty">无孤立引用。</p>')

    # Issues
    add(f'<h2>诊断 Issues<span class="count">{len(model["issues"])} 条</span></h2>')
    if model["issues"]:
        add('<div class="panel"><table><thead><tr><th>ID / 级别</th><th>代码</th><th>位置</th><th>消息</th></tr></thead><tbody>')
        for issue in model["issues"]:
            place = ""
            if issue.get("file"):
                place = str(issue["file"]) + (f":{issue['line']}" if issue.get("line") is not None else "")
            add(
                f'<tr><td class="mono">{_esc(issue["id"])}<br><span class="tiny">{_esc(issue["severity"])}</span></td>'
                f'<td class="mono">{_esc(issue["code"])}</td><td class="mono">{_esc(place or "—")}</td><td>{_esc(issue["message"])}</td></tr>'
            )
        add("</tbody></table></div>")
    else:
        add('<p class="empty">无诊断。</p>')

    # Optional separate test-execution domain (never mixed into v1 statistics).
    if include_tests:
        parts.extend(_tests_html(model))

    # Sources
    add("<h2>输入来源 Sources</h2>")
    snapshots = sources.get("doorsSnapshots", []) or []
    if snapshots:
        add("<h3>DOORS CSV 快照（只读）</h3>")
        add('<div class="panel"><table><thead><tr><th>文件</th><th>模块 / 版本</th><th>SHA-256</th></tr></thead><tbody>')
        for entry in snapshots:
            module = " / ".join(x for x in (str(entry.get("module", "")), str(entry.get("moduleVersion", ""))) if x)
            add(
                f'<tr><td class="mono">{_esc(entry["file"])}</td><td>{_esc(module or "—")}</td><td class="mono tiny">{_esc(entry["sha256"])}</td></tr>'
            )
        add("</tbody></table></div>")
    markdown_docs = sources.get("markdownDocuments", []) or []
    if markdown_docs:
        add("<h3>Markdown 本地需求文档</h3>")
        add('<div class="panel"><table><thead><tr><th>文件</th><th>SHA-256</th></tr></thead><tbody>')
        for entry in markdown_docs:
            add(f'<tr><td class="mono">{_esc(entry["file"])}</td><td class="mono tiny">{_esc(entry.get("sha256", ""))}</td></tr>')
        add("</tbody></table></div>")
    code_files = sources.get("codeFiles", []) or []
    add(f"<h3>已扫描源码文件（{len(code_files)}）</h3>")
    if code_files:
        add('<div class="panel"><table><thead><tr><th>文件</th><th>语言</th><th>SHA-256</th></tr></thead><tbody>')
        for entry in code_files:
            add(
                f'<tr><td class="mono">{_esc(entry["file"])}</td><td>{_esc(entry["language"])}</td><td class="mono tiny">{_esc(entry["sha256"])}</td></tr>'
            )
        add("</tbody></table></div>")
    else:
        add('<p class="empty">未发现源码文件。</p>')

    add(
        f'<div class="footer">{_esc(TOOL_NAME)} v{_esc(__version__)} · schema {_esc(model.get("schemaVersion", ""))} · '
        f'生成时间 {_esc(model.get("generatedAt", ""))} · 本文件为离线自包含审计摘要，不加载任何外部资源。</div>'
    )
    add("</main></body></html>")
    return "\n".join(parts) + "\n"


__all__ = [
    "CSV_COLUMNS",
    "TEST_CSV_COLUMNS",
    "build_audit_html",
    "build_trace_csv",
    "csv_cell_has_formula_risk",
    "protect_csv_cell",
    "restore_csv_cell",
]
