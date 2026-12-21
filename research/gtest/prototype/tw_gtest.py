#!/usr/bin/env python3
"""TraceWeave GoogleTest traceability research prototype (Python standard library only).

Not production code and not a certification tool. It demonstrates three narrow,
auditable mappings:

1. scan: reviewed-intent annotations in Doxygen-style comments immediately before
   GoogleTest TEST / TEST_F / TEST_P macros -> static template records.
2. import-xml: GoogleTest XML report + CI-supplied run manifest -> normalised
   test-run evidence. Raw failure messages are never copied, only SHA-256 digests.
3. report: static templates + exact-binary --gtest_list_tests inventory + one
   normalised run -> per-requirement EXECUTION states (never a verification verdict).

Design limits are listed in research/gtest/README.md. In particular this is not a
C++ parser, not a JUnit importer, not a test runner, and not a source of approvals.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable

PROTOTYPE_VERSION = "0.1.0"
TESTS_SCHEMA = "tw.gtest-tests/0.1"
RUN_SCHEMA = "tw.gtest-run/0.1"
REPORT_SCHEMA = "tw.gtest-report/0.1"
MAX_XML_BYTES = 32 * 1024 * 1024
MAX_SOURCE_BYTES = 8 * 1024 * 1024
SOURCE_SUFFIXES = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx"}
OUTCOMES = ("passed", "failed", "skipped", "disabled", "notrun", "error")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _issue(code: str, severity: str, message: str, **subject: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"code": code, "severity": severity, "message": message}
    if subject:
        out["subject"] = subject
    return out


def _write_json(obj: Any, out_path: str | None) -> None:
    text = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    if out_path:
        Path(out_path).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


# ---------------------------------------------------------------------------
# 1. Source annotation scan
# ---------------------------------------------------------------------------

_DOC_TAG_RE = re.compile(r"^\s*(?:@|\\)verifies(?=$|\s)(.*)$")
_ID_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)(?:\s+\([^()\r\n]*\))?$")
# The prototype deliberately accepts only the three registrations exercised by
# the research fixture. TYPED_TEST family and multi-line macro heads are future work.
_MACRO_RE = re.compile(
    r"(?<![A-Za-z0-9_])(TEST|TEST_F|TEST_P)\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*,\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)\s*\{"
)


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _blank(chars: list[str], start: int, end: int) -> None:
    for k in range(start, end):
        if chars[k] != "\n":
            chars[k] = " "


def _mask_and_collect_doc_comments(text: str) -> tuple[str, list[dict[str, Any]]]:
    """Mask comments/string/char literals while collecting doc-comment blocks.

    This small state machine is intentionally conservative, not a C++ lexer. It
    handles //, /* */, ordinary quoted strings and char literals (with escapes).
    Raw string literals and line continuations are documented limitations.
    """
    chars = list(text)
    docs: list[dict[str, Any]] = []
    n = len(text)
    i = 0
    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            if j < 0:
                j = n
            raw = text[i:j]
            if raw.startswith("///") or raw.startswith("//!"):
                line = _line_of(text, i)
                docs.append({
                    "kind": "line", "start_line": line, "end_line": line,
                    "start": i, "end": j, "lines": [(line, raw[3:])],
                })
            _blank(chars, i, j)
            i = j
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            end = n if j < 0 else j + 2
            is_doc = text.startswith("/**", i) or text.startswith("/*!", i)
            if is_doc:
                start_line = _line_of(text, i)
                inner = text[i + 3:n if j < 0 else j]
                lines: list[tuple[int, str]] = []
                for idx, raw_line in enumerate(inner.split("\n")):
                    cleaned = raw_line.lstrip()
                    if cleaned.startswith("*"):
                        cleaned = cleaned[1:]
                    lines.append((start_line + idx, cleaned))
                docs.append({
                    "kind": "block", "start_line": start_line,
                    "end_line": _line_of(text, max(i, end - 1)),
                    "start": i, "end": end, "lines": lines,
                })
            _blank(chars, i, end)
            i = end
            continue
        if c in ('"', "'"):
            quote = c
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == quote:
                    j += 1
                    break
                if text[j] == "\n":  # unterminated literal; stop at EOL
                    break
                j += 1
            j = min(j, n)
            _blank(chars, i, j)
            i = j
            continue
        i += 1
    # Merge contiguous /// or //! line comments into one doc block.
    merged: list[dict[str, Any]] = []
    for block in docs:
        if (
            block["kind"] == "line" and merged and merged[-1]["kind"] == "line"
            and merged[-1]["end_line"] + 1 == block["start_line"]
            and text[merged[-1]["end"]:block["start"]].strip() == ""
        ):
            merged[-1]["end_line"] = block["end_line"]
            merged[-1]["end"] = block["end"]
            merged[-1]["lines"].extend(block["lines"])
        else:
            merged.append(block)
    return "".join(chars), merged


def _parse_doc_tags(block: dict[str, Any], rel: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    tags: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    for line_no, content in block["lines"]:
        m = _DOC_TAG_RE.match(content)
        if not m:
            continue
        value = m.group(1).strip()
        raw = f"@verifies {value}".rstrip()
        id_match = _ID_RE.match(value)
        if not id_match:
            issues.append(_issue(
                "TW-GTEST-VERIFIES-MALFORMED", "error",
                "验证标注不符合 '@verifies <单个编号> [(说明)]'；未形成关联（不会按逗号或空白猜测拆分）",
                file=rel, line=line_no, raw=raw,
            ))
            continue
        tags.append({"requirementId": id_match.group(1), "line": line_no, "raw": raw})
    return tags, issues


def _template_uid(repo_key: str, rel: str, suite: str, name: str) -> str:
    material = "\0".join(["tw.gtest-template/1", repo_key, rel, suite, name]).encode("utf-8")
    return "twtc_" + _sha256(material)[:24]


def scan_source_text(text: str, rel: str, repo_key: str, source_hash: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Scan one decoded source file; exposed separately to make tests readable."""
    masked, docs = _mask_and_collect_doc_comments(text)
    issues: list[dict[str, Any]] = []
    parsed: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    for block in docs:
        tags, own_issues = _parse_doc_tags(block, rel)
        issues.extend(own_issues)
        parsed.append((block, tags))
    used_blocks: set[int] = set()
    tests: list[dict[str, Any]] = []
    for m in _MACRO_RE.finditer(masked):
        registration, suite, name = m.group(1), m.group(2), m.group(3)
        start = m.start()
        line = _line_of(masked, start)
        # Attach only the nearest doc block when the bytes between it and the
        # macro contain whitespace exclusively. Regular code/comments break it.
        candidates = [
            (idx, block) for idx, (block, _tags) in enumerate(parsed)
            if block["end"] <= start and text[block["end"]:start].strip() == ""
        ]
        tags: list[dict[str, Any]] = []
        if candidates:
            idx, block = max(candidates, key=lambda pair: pair[1]["end"])
            used_blocks.add(idx)
            tags = parsed[idx][1]
        # Duplicate annotations are kept in evidence but collapsed in the relation.
        seen: dict[str, dict[str, Any]] = {}
        for tag in tags:
            rid = tag["requirementId"]
            if rid in seen:
                issues.append(_issue(
                    "TW-GTEST-VERIFIES-DUPLICATE", "warning",
                    "同一测试模板上重复出现同一 @verifies 编号；保留原始标注但只形成一条关联",
                    file=rel, tagLine=tag["line"], requirementId=rid, testLine=line,
                ))
                continue
            seen[rid] = tag
        uid = _template_uid(repo_key, rel, suite, name)
        record: dict[str, Any] = {
            "uid": uid,
            "caseId": uid,  # annotation-route surrogate, NOT an authority-issued test-case ID
            "caseIdAuthority": "platform-surrogate-not-approved",
            "suite": suite,
            "name": name,
            "registration": registration,
            "parameterized": registration == "TEST_P",
            "gtestName": None if registration == "TEST_P" else f"{suite}.{name}",
            "file": rel,
            "line": line,
            "symbol": None,  # no compiler symbol table is consulted by this prototype
            "kind": "unspecified",  # normal/robustness/boundary etc. must come from an approved design
            "verifies": list(seen.values()),
            "requirementIds": list(seen.keys()),
            "mappingStatus": "candidate-unapproved-research-prototype",
            "sourceHash": f"sha256:{source_hash}",
        }
        tests.append(record)
    for idx, (block, tags) in enumerate(parsed):
        if tags and idx not in used_blocks:
            for tag in tags:
                issues.append(_issue(
                    "TW-GTEST-VERIFIES-UNATTACHED", "warning",
                    "发现 @verifies，但注释后没有紧邻且可识别的 TEST/TEST_F/TEST_P 宏；未形成验证关系",
                    file=rel, line=tag["line"], requirementId=tag["requirementId"],
                ))
    return tests, issues


def scan_sources(source_root: str | os.PathLike[str], repo_key: str) -> dict[str, Any]:
    root = Path(source_root)
    if not repo_key or not repo_key.strip():
        raise ValueError("repo_key must be non-empty")
    tests: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    files: list[dict[str, Any]] = []
    root_resolved = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        for filename in sorted(filenames):
            path = Path(dirpath) / filename
            if path.suffix.lower() not in SOURCE_SUFFIXES:
                continue
            if path.is_symlink() or not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            try:
                raw = path.read_bytes()
            except OSError as exc:
                issues.append(_issue("TW-GTEST-SOURCE-UNREADABLE", "error", f"无法读取源文件：{exc.__class__.__name__}", file=rel))
                continue
            files.append({"file": rel, "sha256": f"sha256:{_sha256(raw)}", "bytes": len(raw)})
            if len(raw) > MAX_SOURCE_BYTES:
                issues.append(_issue("TW-GTEST-SOURCE-TOO-LARGE", "error", "源文件超过原型的单文件大小上限；未扫描", file=rel))
                continue
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                issues.append(_issue("TW-GTEST-SOURCE-ENCODING", "error", "源文件不是无替换的 UTF-8；未扫描", file=rel))
                continue
            if "\x00" in text or "\ufffd" in text:
                issues.append(_issue("TW-GTEST-SOURCE-ENCODING", "error", "源文件包含 NUL 或替换字符；未扫描", file=rel))
                continue
            # Normalise CRLF only for parsing lines; hashes are over original bytes.
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            found, own_issues = scan_source_text(text, rel, repo_key, _sha256(raw))
            tests.extend(found)
            issues.extend(own_issues)
    # Duplicate template identities in one scan cannot be resolved by name alone.
    counts: dict[str, int] = {}
    for t in tests:
        if t["registration"] in ("TEST", "TEST_F"):
            counts[t["gtestName"]] = counts.get(t["gtestName"], 0) + 1
    for t in tests:
        if counts.get(t["gtestName"], 0) > 1:
            issues.append(_issue(
                "TW-GTEST-DUPLICATE-TEMPLATE", "error",
                "同一扫描范围内出现同名测试模板；不得按名称任取其一，需按测试二进制和源码位置消歧",
                gtestName=t["gtestName"], file=t["file"], line=t["line"],
            ))
    tests.sort(key=lambda t: (t["file"], t["line"], t["suite"], t["name"]))
    return {
        "schema": TESTS_SCHEMA,
        "extractor": {"name": "tw_gtest.prototype", "version": PROTOTYPE_VERSION, "method": "utf8-source-scan"},
        "repoKey": repo_key,
        "files": files,
        "tests": tests,
        "issues": issues,
    }


# ---------------------------------------------------------------------------
# 2. GoogleTest XML + manifest -> normalised test run
# ---------------------------------------------------------------------------

class GTestImportError(ValueError):
    """The XML cannot be interpreted safely. Callers must not turn this into a pass."""


def _required_attr(elem: ET.Element, name: str) -> str:
    value = elem.get(name)
    if value is None or not value.strip():
        raise GTestImportError(f"missing required attribute {name!r} on <{elem.tag}>")
    return value


def parse_gtest_xml(data: bytes) -> dict[str, Any]:
    """Parse one already-captured GTest XML report. Never accepts DTD/ENTITY."""
    if len(data) > MAX_XML_BYTES:
        raise GTestImportError(f"XML exceeds prototype limit ({MAX_XML_BYTES} bytes)")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise GTestImportError("XML is not UTF-8") from exc
    if re.search(r"<!\s*(DOCTYPE|ENTITY)\b", text, flags=re.IGNORECASE):
        raise GTestImportError("DTD/ENTITY declarations are not accepted")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise GTestImportError(f"XML parse error: {exc}") from exc
    if root.tag != "testsuites":
        raise GTestImportError("root element is not <testsuites>")
    results: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    compat_warnings: list[str] = []
    declared_attrs = {k: root.get(k) for k in ("tests", "failures", "disabled", "errors", "time", "timestamp", "name")}
    for suite_idx, suite in enumerate(root):
        if suite.tag != "testsuite":
            issues.append(_issue("TW-GTEST-UNEXPECTED-ELEMENT", "warning", f"忽略未知根子元素 <{suite.tag}>", index=suite_idx))
            continue
        suite_name_raw = suite.get("name")
        suite_name = suite_name_raw if suite_name_raw and suite_name_raw.strip() else ""
        if not suite_name:
            issues.append(_issue("TW-GTEST-MISSING-SUITE-NAME", "error", "testsuite 缺少 name；其子测试不能按名称联接", index=suite_idx))
        for case_idx, case in enumerate(suite):
            if case.tag != "testcase":
                if case.tag == "testsuite":
                    issues.append(_issue("TW-GTEST-NESTED-SUITE-UNSUPPORTED", "error", "原型不支持嵌套 testsuite；结果不完整", suite=suite_name))
                continue
            name = case.get("name", "").strip()
            classname = (case.get("classname") or "").strip()
            use_classname = classname or suite_name
            compat: list[str] = []
            if not suite_name or not name or not use_classname:
                issues.append(_issue("TW-GTEST-MISSING-TEST-NAME", "error", "testcase 缺少可用的 classname/testsuite.name；不能建立唯一联接", suite=suite_name, index=case_idx))
                results.append({
                    "fullName": f"<malformed:{suite_idx}:{case_idx}>", "suite": suite_name, "name": name,
                    "outcome": "error", "durationSeconds": None, "failureCount": 0,
                    "failureMessageDigests": [], "compatibility": compat,
                    "reason": "missing_name_or_suite",
                })
                continue
            full_name = f"{use_classname}.{name}"
            # Old googleTest reports omitted classname on some testcases. The
            # outer testsuite name is the authoritative suite in that shape.
            if not classname:
                compat.append("classname_filled_from_testsuite")
            status = case.get("status")
            result = case.get("result")
            if status is None and result is None:
                outcome, reason = "error", "missing_status_and_result"
                issues.append(_issue("TW-GTEST-MISSING-STATUS", "error", "testcase 同时缺少 status 与 result；不能推断为通过", test=full_name))
            failures = list(case.findall("failure"))
            errors = list(case.findall("error"))
            skipped_nodes = list(case.findall("skipped"))
            failure_digests: list[str] = []
            for failure in failures:
                # message attribute is what GTest exposes; fall back to element text.
                msg = failure.get("message")
                if msg is None:
                    msg = failure.text or ""
                failure_digests.append("sha256:" + _sha256(msg.encode("utf-8")))
            if failures:
                outcome = "failed"
            elif errors:
                outcome = "error"
            elif skipped_nodes or result == "skipped":
                outcome = "skipped"
            elif status is None:
                outcome = "error"
                issues.append(_issue("TW-GTEST-MISSING-STATUS", "error", "testcase 缺少 status；不能仅凭存在 result 推断为通过", test=full_name, result=result))
            elif status == "notrun":
                if result == "suppressed" and (name.startswith("DISABLED_") or use_classname.startswith("DISABLED_") or "/DISABLED_" in use_classname):
                    outcome = "disabled"
                elif result == "suppressed":
                    outcome = "notrun"
                else:
                    outcome = "error"
                    issues.append(_issue("TW-GTEST-INCONSISTENT-OUTCOME", "error", "status=notrun 的 result 形状不在已知支持范围；不猜测通过", test=full_name, result=result))
            elif status == "run":
                if result == "completed":
                    outcome = "passed"
                elif result is None:
                    outcome = "passed"
                    compat.append("legacy_run_without_result")
                    if "legacy_run_without_result" not in compat_warnings:
                        compat_warnings.append("legacy_run_without_result")
                else:
                    outcome = "error"
                    issues.append(_issue("TW-GTEST-UNKNOWN-RESULT", "error", "status=run 的 result 值未知；不猜测通过", test=full_name, result=result))
            else:
                outcome = "error"
                issues.append(_issue("TW-GTEST-UNKNOWN-STATUS", "error", "未知的 status/result 组合；不猜测通过", test=full_name, status=status, result=result))
            duration: float | None
            raw_time = case.get("time")
            try:
                duration = float(raw_time) if raw_time is not None else None
                if duration is not None and (duration < 0 or duration != duration or duration == float("inf")):
                    duration = None
            except (TypeError, ValueError):
                duration = None
            if duration is None and raw_time is not None:
                issues.append(_issue("TW-GTEST-INVALID-DURATION", "warning", "testcase time 不是有限的非负数；durationSeconds 记为 null", test=full_name))
            results.append({
                "fullName": full_name,
                "suite": use_classname,
                "name": name,
                "outcome": outcome,
                "durationSeconds": duration,
                "failureCount": len(failures),
                "failureMessageDigests": failure_digests,
                "compatibility": compat,
            })
    # Duplicate result names are ambiguous; poison every duplicate, never pick one.
    seen_names: dict[str, int] = {}
    for r in results:
        seen_names[r["fullName"]] = seen_names.get(r["fullName"], 0) + 1
    for r in results:
        if seen_names.get(r["fullName"], 0) > 1:
            r["outcome"] = "error"
            r["reason"] = "duplicate_fullname_in_one_xml"
            issues.append(_issue("TW-GTEST-DUPLICATE-RESULT", "error", "同一 XML 中 fullName 重复；所有重复项记为 error，不选择最后一条", test=r["fullName"], occurrences=seen_names[r["fullName"]]))
    counts = {k: 0 for k in OUTCOMES}
    for r in results:
        if r["outcome"] in counts:
            counts[r["outcome"]] += 1
    total = len(results)
    # Cross-check declared counters. tests in GTest includes disabled entries.
    for attr in ("tests", "failures", "disabled", "errors"):
        raw = declared_attrs.get(attr)
        if raw is None:
            issues.append(_issue("TW-GTEST-ROOT-COUNT-MISSING", "warning", f"testsuites 缺少计数属性 {attr}；不从测试条数反推该字段", attribute=attr))
            continue
        try:
            declared_attrs[attr] = int(raw)
            if declared_attrs[attr] < 0:
                raise ValueError
        except ValueError:
            issues.append(_issue("TW-GTEST-ROOT-COUNT-INVALID", "error", f"testsuites.{attr} 不是非负整数", attribute=attr, value=raw))
    if isinstance(declared_attrs.get("tests"), int) and declared_attrs["tests"] != total:
        issues.append(_issue("TW-GTEST-COUNT-MISMATCH", "error", "testsuites tests 计数与实际 testcase 条目数不一致；报告可能不完整", declared=declared_attrs["tests"], parsed=total))
    if isinstance(declared_attrs.get("failures"), int) and declared_attrs["failures"] != counts["failed"]:
        issues.append(_issue("TW-GTEST-COUNT-MISMATCH", "error", "testsuites failures 与解析出的 failed 数不一致", declared=declared_attrs["failures"], parsed=counts["failed"]))
    if isinstance(declared_attrs.get("errors"), int) and declared_attrs["errors"] > 0:
        issues.append(_issue("TW-GTEST-REPORT-DECLARES-ERRORS", "error", "testsuites errors > 0；该次运行不能作为全通过证据", declared=declared_attrs["errors"]))
    declared_disabled_by_name = sum(1 for r in results if r["name"].startswith("DISABLED_") or r["suite"].startswith("DISABLED_") or "/DISABLED_" in r["suite"])
    if isinstance(declared_attrs.get("disabled"), int) and declared_attrs["disabled"] != declared_disabled_by_name:
        issues.append(_issue("TW-GTEST-DISABLED-COUNT-MISMATCH", "warning", "testsuites disabled 与带 DISABLED_ 标记的条目数不一致；保留原值待核", declared=declared_attrs["disabled"], parsed=declared_disabled_by_name))
    return {
        "results": results,
        "issues": issues,
        "declared": declared_attrs,
        "compatibilityWarnings": compat_warnings,
        "counts": counts,
    }


def _command_gtest_filter(command: list[str]) -> tuple[bool, str | None, str | None]:
    """Return (declared, value, conflict) for --gtest_filter in a recorded argv.

    GTest accepts both ``--gtest_filter=VALUE`` and the two-token form. A
    manifest's optional ``filter`` field is a summary of the real command; it
    must agree with the argv, otherwise the normalised run metadata would
    describe a different execution than the one that produced the XML.
    """
    values: list[str] = []
    i = 0
    while i < len(command):
        token = command[i]
        if token.startswith("--gtest_filter="):
            values.append(token.split("=", 1)[1])
        elif token == "--gtest_filter":
            if i + 1 >= len(command):
                return True, None, "missing value after --gtest_filter"
            values.append(command[i + 1])
            i += 1
        i += 1
    if not values:
        return False, None, None
    if any(v != values[0] for v in values[1:]):
        return True, None, "conflicting --gtest_filter values in command"
    return True, values[0], None


def _validate_manifest(manifest: Any) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    if not isinstance(manifest, dict):
        return [_issue("TW-RUN-MANIFEST-SHAPE", "error", "run manifest 不是 JSON 对象")]
    def req_string(key: str) -> str | None:
        value = manifest.get(key)
        if not isinstance(value, str) or not value.strip():
            issues.append(_issue("TW-RUN-MANIFEST-FIELD", "error", f"run manifest 缺少非空字符串字段 {key}", field=key))
            return None
        return value
    for key in ("runId", "repoKey", "commit", "startedAt", "binarySha256", "xmlSha256"):
        req_string(key)
    commit = manifest.get("commit")
    if isinstance(commit, str) and not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
        issues.append(_issue("TW-RUN-COMMIT-FORMAT", "error", "commit 必须是完整的小写 Git 对象哈希（40/64 hex），不接受短哈希", field="commit"))
    for key in ("binarySha256", "xmlSha256"):
        val = manifest.get(key)
        if isinstance(val, str) and not re.fullmatch(r"[0-9a-f]{64}", val):
            issues.append(_issue("TW-RUN-HASH-FORMAT", "error", f"{key} 必须是 64 位小写 SHA-256 hex", field=key))
    started = manifest.get("startedAt")
    if isinstance(started, str) and started.strip():
        try:
            parsed = _dt.datetime.fromisoformat(started.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                issues.append(_issue("TW-RUN-TIME-NO-TZ", "error", "startedAt 必须带时区（建议 UTC Z）；无时区时间不可比较", field="startedAt"))
        except ValueError:
            issues.append(_issue("TW-RUN-TIME-FORMAT", "error", "startedAt 不是 RFC 3339/ISO-8601 时间", field="startedAt"))
    framework = manifest.get("framework")
    if not isinstance(framework, dict) or framework.get("name") != "GoogleTest" or not isinstance(framework.get("version"), str) or not framework.get("version", "").strip():
        issues.append(_issue("TW-RUN-FRAMEWORK", "error", "framework 必须为 {name:'GoogleTest', version:'<非空>'}；其他框架走独立适配器", field="framework"))
    if not isinstance(manifest.get("exitCode"), int) or isinstance(manifest.get("exitCode"), bool):
        issues.append(_issue("TW-RUN-EXITCODE", "error", "exitCode 必须是整数（由 CI 运行包装器记录，不从 XML 猜）", field="exitCode"))
    command = manifest.get("command")
    if not isinstance(command, list) or not command or not all(isinstance(x, str) for x in command):
        issues.append(_issue("TW-RUN-COMMAND", "error", "command 必须是非空字符串数组，用于记录实际执行参数与过滤", field="command"))
    if "filter" in manifest and manifest["filter"] is not None and not isinstance(manifest["filter"], str):
        issues.append(_issue("TW-RUN-FILTER", "error", "filter 必须是字符串或 null", field="filter"))
    if isinstance(command, list) and command and all(isinstance(x, str) for x in command):
        declared_filter, command_filter, conflict = _command_gtest_filter(command)
        manifest_filter = manifest.get("filter")
        if declared_filter and conflict:
            issues.append(_issue(
                "TW-RUN-FILTER-COMMAND-CONFLICT", "error",
                "command 中的 --gtest_filter 自身冲突或缺少取值；无法确定实际执行的测试范围",
                conflict=conflict, command=command,
            ))
        elif declared_filter:
            if manifest_filter != command_filter:
                issues.append(_issue(
                    "TW-RUN-FILTER-MISMATCH", "error",
                    "manifest.filter 与 command 中实际出现的 --gtest_filter 不一致；规范化运行元数据不得与原始命令矛盾",
                    filter=manifest_filter, commandFilter=command_filter, command=command,
                ))
        elif manifest_filter not in (None, ""):
            issues.append(_issue(
                "TW-RUN-FILTER-MISMATCH", "error",
                "manifest.filter 非空但 command 中没有 --gtest_filter；无法确认该过滤实际生效",
                filter=manifest_filter, command=command,
            ))
    if not isinstance(manifest.get("compiler"), str) or not manifest.get("compiler", "").strip():
        issues.append(_issue("TW-RUN-COMPILER", "error", "compiler 必须是非空字符串（建议同时含目标/优化选项）", field="compiler"))
    return issues


def import_run(xml_path: str | os.PathLike[str], manifest: dict[str, Any]) -> dict[str, Any]:
    manifest_issues = _validate_manifest(manifest)
    try:
        data = Path(xml_path).read_bytes()
    except OSError as exc:
        return {
            "schema": RUN_SCHEMA, "importer": {"name": "tw_gtest.prototype", "version": PROTOTYPE_VERSION},
            "integrity": {"accepted": False}, "issues": manifest_issues + [_issue("TW-RUN-XML-UNREADABLE", "error", str(exc.__class__.__name__))],
            "run": None, "results": [], "summary": None,
        }
    computed_xml = _sha256(data)
    issues = list(manifest_issues)
    if isinstance(manifest, dict) and manifest.get("xmlSha256") != computed_xml:
        issues.append(_issue("TW-RUN-XML-HASH-MISMATCH", "error", "GTest XML 实际 SHA-256 与 run manifest 不一致", expected=manifest.get("xmlSha256"), actual=computed_xml))
    parsed: dict[str, Any] | None = None
    try:
        parsed = parse_gtest_xml(data)
        issues.extend(parsed["issues"])
    except GTestImportError as exc:
        issues.append(_issue("TW-GTEST-XML-REJECTED", "error", f"GTest XML 被拒绝：{exc}"))
    # An XML hash mismatch or malformed manifest means this evidence is rejected.
    if parsed is not None and isinstance(manifest, dict):
        exit_code = manifest.get("exitCode")
        counts = parsed["counts"]
        has_bad = counts["failed"] > 0 or counts["error"] > 0
        if isinstance(exit_code, int) and exit_code == 0 and has_bad:
            issues.append(_issue("TW-GTEST-EXIT0-WITH-BAD-OUTCOMES", "error", "CI exitCode=0 但 XML 中存在 failed/error；证据自相矛盾，拒绝", exitCode=exit_code, counts=counts))
        if isinstance(exit_code, int) and exit_code != 0 and not has_bad:
            issues.append(_issue("TW-GTEST-NONZERO-EXIT-UNEXPLAINED", "error", "CI exitCode 非零但 XML 没有 failed/error；可能崩溃/被截断，拒绝当作完成运行", exitCode=exit_code, counts=counts))
    accepted = not any(i["severity"] == "error" for i in issues) and parsed is not None and isinstance(manifest, dict)
    # Never emit absolute host paths from XML. Manifest paths are recorded only as supplied optional metadata.
    run_meta: dict[str, Any] = {}
    if isinstance(manifest, dict):
        for key in ("runId", "repoKey", "commit", "startedAt", "finishedAt", "binarySha256", "framework", "compiler", "exitCode", "filter", "command", "environment", "ci", "provenance", "logRef"):
            if key in manifest:
                run_meta[key] = manifest[key]
        run_meta["xmlSha256"] = f"sha256:{computed_xml}"
        run_meta["outputRef"] = f"sha256:{computed_xml}"
    summary = None
    if parsed is not None:
        summary = {
            "testcaseEntriesInXml": len(parsed["results"]),
            "outcomeCounts": parsed["counts"],
            "executedNonSkipped": parsed["counts"]["passed"] + parsed["counts"]["failed"],
            "compatibilityWarnings": parsed["compatibilityWarnings"],
            "declaredCounts": parsed["declared"],
        }
    return {
        "schema": RUN_SCHEMA,
        "importer": {"name": "tw_gtest.prototype", "version": PROTOTYPE_VERSION},
        "integrity": {"accepted": accepted},
        "run": run_meta if accepted else run_meta,
        "results": parsed["results"] if parsed is not None and accepted else [],
        "summary": summary if accepted else None,
        "issues": issues,
    }


# ---------------------------------------------------------------------------
# 3. Registered inventory + per-requirement execution projection (single run)
# ---------------------------------------------------------------------------

def parse_gtest_list_tests(text: str) -> dict[str, Any]:
    """Parse stdout of `binary --gtest_list_tests` (not executed by this module)."""
    entries: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    current: str | None = None
    for line_no, line in enumerate(text.splitlines(), start=1):
        if not line.strip() or line.startswith("Running main()"):
            continue
        if not line[0].isspace():
            m = re.fullmatch(r"(\S+)\.\s*", line)
            if m:
                current = m.group(1)
            else:
                issues.append(_issue("TW-GTEST-LIST-UNPARSED-LINE", "warning", "未识别的 --gtest_list_tests 行；忽略", line=line_no))
                current = None
            continue
        if current is None:
            issues.append(_issue("TW-GTEST-LIST-ORPHAN-TEST-LINE", "error", "--gtest_list_tests 测试行没有所属 suite；清单不可用", line=line_no))
            continue
        stripped = line.strip()
        name, sep, comment = stripped.partition("  #")
        name = name.strip()
        if not name:
            issues.append(_issue("TW-GTEST-LIST-EMPTY-NAME", "error", "--gtest_list_tests 测试名为空", line=line_no))
            continue
        entries.append({"fullName": f"{current}.{name}", "suite": current, "name": name, "listComment": comment.strip() if sep else None})
    seen: dict[str, int] = {}
    for e in entries:
        seen[e["fullName"]] = seen.get(e["fullName"], 0) + 1
    for full, n in seen.items():
        if n > 1:
            issues.append(_issue("TW-TEST-REGISTRY-DUPLICATE", "error", "注册清单中 fullName 重复；不能确定期望测试集合", test=full, occurrences=n))
    return {"entries": entries, "issues": issues}


def match_template_to_registered(full_name: str, tests: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Map a runtime GTest name to a source template.

    TEST/TEST_F: exact Suite.Name. TEST_P: runtime suite is
    `<Instantiation>/<Suite>` and runtime test name is `<Test>/<ParamName>`;
    the prototype strips only those generated affixes when both are present.
    Ambiguous or unknown mappings return zero/multiple candidates; callers flag them.
    """
    tests = list(tests)
    matches = [t for t in tests if t["registration"] != "TEST_P" and t.get("gtestName") == full_name]
    if matches:
        return matches
    if "." not in full_name:
        return []
    suite, name = full_name.split(".", 1)
    if "/" not in name or "/" not in suite:
        return []
    base_suite = suite.rsplit("/", 1)[-1]
    base_test = name.split("/", 1)[0]
    return [t for t in tests if t["registration"] == "TEST_P" and t["suite"] == base_suite and t["name"] == base_test]


def build_report(
    tests_doc: dict[str, Any], run_doc: dict[str, Any], requirement_ids: Iterable[str], registered_text: str,
) -> dict[str, Any]:
    req_ids = list(dict.fromkeys(str(x) for x in requirement_ids))
    req_set = set(req_ids)
    issues: list[dict[str, Any]] = []
    tests = tests_doc.get("tests", [])
    if not run_doc.get("integrity", {}).get("accepted"):
        return {"schema": REPORT_SCHEMA, "prototype": PROTOTYPE_VERSION, "accepted": False, "issues": run_doc.get("issues", []) + [_issue("TW-GTEST-RUN-NOT-ACCEPTED", "error", "测试运行证据未被接受，不生成需求执行状态")], "requirements": []}
    registry = parse_gtest_list_tests(registered_text)
    issues.extend(registry["issues"])
    by_template: dict[str, list[dict[str, Any]]] = {}
    unregistered_instances: list[dict[str, Any]] = []
    for entry in registry["entries"]:
        candidates = match_template_to_registered(entry["fullName"], tests)
        if len(candidates) != 1:
            code = "TW-GTEST-TEMPLATE-AMBIGUOUS" if len(candidates) > 1 else "TW-GTEST-REGISTERED-WITHOUT-SOURCE"
            issues.append(_issue(code, "error", "注册实例不能唯一映射到一个测试源码模板；不分配验证关系", test=entry["fullName"], candidates=[c["uid"] for c in candidates]))
            unregistered_instances.append({**entry, "mapping": "ambiguous" if candidates else "unmapped"})
            continue
        by_template.setdefault(candidates[0]["uid"], []).append(entry)
    for t in tests:
        if not by_template.get(t["uid"]):
            issues.append(_issue("TW-GTEST-SOURCE-WITHOUT-INSTANCE", "warning", "源码中识别到测试模板，但精确二进制的注册清单没有实例；可能被条件编译排除或多行宏/原型解析差异", template=t["uid"], file=t["file"], line=t["line"]))
    results_by_name: dict[str, dict[str, Any]] = {}
    for r in run_doc.get("results", []):
        results_by_name[r["fullName"]] = r
    registry_names = {e["fullName"] for e in registry["entries"]}
    for r in run_doc.get("results", []):
        if r["fullName"] not in registry_names:
            issues.append(_issue("TW-GTEST-RESULT-NOT-REGISTERED", "error", "XML 结果不在精确二进制的注册清单中；二进制/清单/报告不配对", test=r["fullName"], outcome=r["outcome"]))
    # Unknown requirement references are orphans, never counted as requirement coverage.
    orphan_links: list[dict[str, Any]] = []
    for t in tests:
        for v in t.get("verifies", []):
            if v["requirementId"] not in req_set:
                orphan_links.append({"caseId": t["caseId"], "requirementId": v["requirementId"], "file": t["file"], "line": v["line"], "testLine": t["line"]})
                issues.append(_issue("TW-TEST-VERIFIES-UNKNOWN-REQUIREMENT", "error", "@verifies 指向当前需求快照中不存在的编号；作为孤立验证声明，不计入任何 LLR 的测试集合", file=t["file"], line=v["line"], requirementId=v["requirementId"], caseId=t["caseId"]))
    # Build per-requirement expected test set from registered instances only.
    req_cases: dict[str, list[dict[str, Any]]] = {rid: [] for rid in req_ids}
    for t in tests:
        instances = by_template.get(t["uid"], [])
        for rid in t["requirementIds"]:
            if rid not in req_set:
                continue
            for inst in instances:
                r = results_by_name.get(inst["fullName"])
                outcome = r["outcome"] if r is not None else "notrun"
                req_cases[rid].append({
                    "caseId": t["caseId"], "templateUid": t["uid"], "fullName": inst["fullName"],
                    "outcome": outcome, "observedInXml": r is not None,
                    "durationSeconds": r.get("durationSeconds") if r is not None else None,
                })
    requirements: list[dict[str, Any]] = []
    for rid in req_ids:
        cases = req_cases[rid]
        outcomes = [c["outcome"] for c in cases]
        if not cases:
            state = "no_tests"
        elif any(o == "failed" for o in outcomes):
            state = "failed"
        elif any(o == "error" for o in outcomes):
            state = "error"
        elif all(o == "passed" for o in outcomes):
            state = "all_passed"
        elif all(o == "notrun" for o in outcomes):
            state = "notrun"
        else:
            state = "incomplete"  # any mix incl. skipped/disabled/notrun with passes
        requirements.append({
            "requirementId": rid, "executionState": state, "expectedCount": len(cases),
            "cases": cases,
        })
    # Every concrete registered case that is not linked to any known requirement is unmapped.
    mapped_uids = {rid: set() for rid in req_ids}
    for t in tests:
        for rid in t["requirementIds"]:
            if rid in req_set:
                mapped_uids[rid].add(t["uid"])
    all_mapped_uids = set().union(*mapped_uids.values()) if mapped_uids else set()
    unmapped_cases: list[dict[str, Any]] = []
    for t in tests:
        if t["uid"] in all_mapped_uids:
            continue
        for inst in by_template.get(t["uid"], []):
            r = results_by_name.get(inst["fullName"])
            unmapped_cases.append({"fullName": inst["fullName"], "caseId": t["caseId"], "file": t["file"], "line": t["line"], "outcome": r["outcome"] if r else "notrun"})
            issues.append(_issue("TW-TEST-UNMAPPED", "warning", "已注册/已执行测试没有有效 @verifies 关系；保留为未映射测试，不推定为验证证据", test=inst["fullName"], file=t["file"], line=t["line"]))
    # Results for registered instances mapped only to unknown LLRs are also unmapped
    # for in-scope statistics; the unknown link already raised an orphan error.
    for inst in unregistered_instances:
        r = results_by_name.get(inst["fullName"])
        unmapped_cases.append({"fullName": inst["fullName"], "caseId": None, "file": None, "line": None, "outcome": r["outcome"] if r else "notrun", "mapping": inst["mapping"]})
    state_counts = {s: sum(1 for r in requirements if r["executionState"] == s) for s in ("no_tests", "failed", "error", "incomplete", "notrun", "all_passed")}
    metrics = {
        "requirements": len(req_ids),
        "requirementExecutionStates": state_counts,
        "templates": len(tests),
        "templatesWithAnyValidAnnotation": sum(1 for t in tests if t["verifies"]),
        "registeredInstances": len(registry["entries"]),
        "unmappedRegisteredInstances": len(unmapped_cases),
        "orphanVerificationLinks": len(orphan_links),
    }
    return {
        "schema": REPORT_SCHEMA,
        "prototype": PROTOTYPE_VERSION,
        "accepted": not any(i["severity"] == "error" for i in issues),
        "basis": {
            "runId": run_doc.get("run", {}).get("runId"),
            "xmlSha256": run_doc.get("run", {}).get("xmlSha256"),
            "mappingStatus": "candidate-unapproved-research-prototype",
            "meaning": "只描述本快照中已注册测试的执行结果；all_passed 不是验证充分、需求满足或适航批准",
        },
        "requirements": requirements,
        "unmappedTestCases": unmapped_cases,
        "orphanVerificationLinks": orphan_links,
        "metrics": metrics,
        "issues": issues,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _requirement_ids_from_file(path: str) -> list[str]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return [str(x) for x in data]
    reqs = data.get("requirements", []) if isinstance(data, dict) else []
    ids: list[str] = []
    for r in reqs:
        if isinstance(r, str):
            ids.append(r)
        elif isinstance(r, dict) and isinstance(r.get("id"), str):
            ids.append(r["id"])
    if not ids:
        raise ValueError("requirements file contains no requirement ids")
    return ids


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_scan = sub.add_parser("scan", help="scan annotated GTest source files")
    p_scan.add_argument("--source-root", required=True)
    p_scan.add_argument("--repo-key", required=True)
    p_scan.add_argument("--out")
    p_import = sub.add_parser("import-xml", help="normalise one GTest XML report using a CI manifest")
    p_import.add_argument("--xml", required=True)
    p_import.add_argument("--manifest", required=True)
    p_import.add_argument("--out")
    p_report = sub.add_parser("report", help="join templates, registry and one run into execution states")
    p_report.add_argument("--tests", required=True)
    p_report.add_argument("--run", required=True)
    p_report.add_argument("--requirements", required=True)
    p_report.add_argument("--registered", required=True)
    p_report.add_argument("--out")
    args = parser.parse_args(argv)
    if args.command == "scan":
        out = scan_sources(args.source_root, args.repo_key)
        _write_json(out, args.out)
        print(f"templates={len(out['tests'])} issues={len(out['issues'])}", file=sys.stderr)
        # Error-severity scan issues must be visible to a caller that gates on
        # the exit code; warnings stay non-blocking. The JSON report is still
        # written so the caller can inspect every issue.
        return 0 if not any(i["severity"] == "error" for i in out["issues"]) else 1
    if args.command == "import-xml":
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        out = import_run(args.xml, manifest)
        _write_json(out, args.out)
        print(f"accepted={out['integrity']['accepted']} results={len(out['results'])} issues={len(out['issues'])}", file=sys.stderr)
        return 0 if out["integrity"]["accepted"] else 1
    if args.command == "report":
        out = build_report(
            json.loads(Path(args.tests).read_text(encoding="utf-8")),
            json.loads(Path(args.run).read_text(encoding="utf-8")),
            _requirement_ids_from_file(args.requirements),
            Path(args.registered).read_text(encoding="utf-8"),
        )
        _write_json(out, args.out)
        print(f"accepted={out['accepted']} requirements={len(out['requirements'])}", file=sys.stderr)
        return 0 if out["accepted"] else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
