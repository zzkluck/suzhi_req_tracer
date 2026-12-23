#!/usr/bin/env python3
"""TraceWeave Windows 内网试用包 r8 的一键自检（只用 Python 标准库）。

r8 的默认内容是随包内置的**只读自管理基线**（``builtin/self_project/``）。
本自检在解压目录内用一份全新的临时数据目录启动真实平台，全程走真实 HTTP：

1. 完整性：``SHA256SUMS.txt`` 与 ``MANIFEST.json`` 逐文件交叉校验；
2. 环境：只需要 Python ≥ 3.10（仅标准库）；默认自管理路径**不要求**
   CMake、Ninja 或 Clang，旧 ADM 样例只是非默认 legacy 参考；
3. 启动本机回环服务，确认健康与项目中心静态资源；
4. ``GET /api/projects`` 应立即出现随包种入的只读项目
   ``prj_builtin_self``，其源码/需求快照/证据/验证报告均为 ready/active；
5. 核对内置需求快照计数（TOP 9 / HLR 31 / LLR 169 / links 200）、自报 CI
   验证报告与模型 ``verification`` 投影：overallStatus=passed、无失败/错误/
   跳过用例，trust=self-reported-ci-artifact、signatureVerified=false；
6. 覆盖工作台：分别断言实现覆盖口径（仅 @satisfies 代码锚点）与自报验证
   口径（独立投影，不混入 covered/gaps/coveragePct），且只读查询不改审计；
7. 审阅包 ZIP：内部哈希自洽、manifest 含 verification 统计、codeContents
   已清空、相同输入两次字节一致、不新增审计；
8. ``POST /api/projects/prj_builtin_self/copy`` → 201 生成独立可写副本；
9. 内置项目全部写 API 返回 403 ``BUILTIN_PROJECT_READONLY``，无新审计、
   无制品改动；
10. 副本可正常写需求快照；副本审阅包仍保留验证统计且可重复生成；
11. 停止后用同一数据目录重启：内置项目、副本、active 指针、只读规则、
    验证口径与审计均保持不变。

边界：本自检只证明 r8 包的默认自管理链路可启动、可读、可复制、写保护有效、
审阅包脱敏/确定且自报工件内部一致；它**不验证 CI 工件签发者身份**，也不证明
需求正确、验证充分、认证、签批或适航符合。CI 验证结果是导入方自报工件。
自检不会连接外网，也不会改动解压目录下默认的 ``data/`` 数据目录。
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Mapping, Optional, Tuple


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
APP = ROOT / "app"
BUILTIN_DIR = ROOT / "builtin" / "self_project"
REPORT_DIR = ROOT / "selfcheck-reports"
#: Legacy ADM kit, kept only as a non-default reference/manual-import sample.
LEGACY_ADM = ROOT / "samples" / "adm"

#: Fixed identifiers of the bundled read-only self-management project.
BUILTIN_PROJECT_ID = "prj_builtin_self"
BUILTIN_SOURCE_ID = "src_builtin_self"
BUILTIN_REQUIREMENT_ID = "req_builtin_self"
BUILTIN_EVIDENCE_ID = "ev_builtin_self"
EXPECTED_BUILTIN_COUNTS = {"top": 9, "high": 31, "low": 169, "links": 200}
EXPECTED_LEVELS = {"TOP": 9, "HLR": 31, "LLR": 169}
EXPECTED_TOTAL_REQUIREMENTS = sum(EXPECTED_LEVELS.values())
TRUST = "self-reported-ci-artifact"
BUILTIN_SCHEMA_VERSION = "traceweave.builtin-self-project/v1"

#: Legacy ADM helpers kept for the old regression fixture/tests.  The r8
#: default selfcheck path does NOT invoke these or inspect any toolchain.
EXPECTED_SCAN = {
    "targetsTotal": 1,
    "targetsIncluded": 1,
    "translationUnits": 8,
    "headers": 1,
    "uniqueSourceFiles": 9,
}
EXPECTED_EVIDENCE = {
    "requirements": 12,
    "covered": 10,
    "gaps": 2,
    "coveragePct": 83.3,
    "validLocations": 14,
    "orphanReferences": 1,
    "totalAnnotations": 15,
    "issues": 1,
}
ROLE_FILES = {
    "top": "TOP.doors.csv",
    "high": "HLR.doors.csv",
    "low": "LLR.doors.csv",
    "links": "TRACE_LINKS.doors.csv",
}
ROLE_LABELS = {"top": "顶层需求", "high": "上层需求", "low": "底层需求", "links": "需求追溯链接"}


def sample_preset() -> str:
    """Legacy ADM sample preset name (kept for the legacy fixture tests only).

    The packaged copy of the optional legacy ADM sample derives
    ``adm-core-clang`` from the original ``adm-core`` preset.  It is NOT used
    by the r8 default selfcheck, which runs the bundled self-management
    baseline and needs no CMake preset, Clang or Ninja.
    """

    return "adm-core-clang"


class SelfCheckFailure(RuntimeError):
    pass


def expect(condition: Any, message: str) -> None:
    if not condition:
        raise SelfCheckFailure(message)


def short(value: Any, limit: int = 500) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + " …"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_sums(text: str) -> Dict[str, str]:
    entries: Dict[str, str] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip("\r")
        if not line:
            continue
        match = re.fullmatch(r"([0-9a-f]{64})  ([\x20-\x7e]+)", line)
        expect(match is not None, f"SHA256SUMS.txt 第 {number} 行格式非法")
        digest, rel = match.group(1), match.group(2)
        pure = PurePosixPath(rel)
        expect(not pure.is_absolute() and ".." not in pure.parts and "\\" not in rel, f"SHA256SUMS.txt 含非法路径：{rel}")
        expect(rel not in entries, f"SHA256SUMS.txt 含重复路径：{rel}")
        entries[rel] = digest
    return entries


def verify_sums_files(sums: Dict[str, str], reader) -> Tuple[int, str]:
    """Verify every listed package file against its declared SHA-256.

    @satisfies TW-LLR-135
    """

    expected_hashes: Dict[str, str] = {}
    for rel, digest in sums.items():
        expected_hashes[rel] = digest
    for rel, digest in sorted(expected_hashes.items()):
        data = reader(rel)
        actual = sha256_bytes(data)
        expect(actual == digest, f"文件校验失败：{rel}（期望 {digest[:12]}…，实际 {actual[:12]}…）")
    return len(expected_hashes), sha256_bytes(
        json.dumps(expected_hashes, sort_keys=True, ensure_ascii=False).encode("utf-8")
    )


class Checker:
    def __init__(self) -> None:
        self.lines: List[str] = []
        self.passed = 0

    def say(self, text: str = "") -> None:
        self.lines.append(text)
        print(text, flush=True)

    def step(self, title: str) -> None:
        self.say("")
        self.say(f"[进行] {title}")

    def ok(self, detail: str) -> None:
        self.passed += 1
        self.say(f"[通过] {detail}")


class Api:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request_raw(
        self,
        method: str,
        path: str,
        payload: Any = None,
        *,
        timeout: float = 90.0,
    ) -> Tuple[int, Dict[str, str], bytes]:
        """Send one loopback HTTP request; HTTP error statuses are returned, not raised."""

        headers: Dict[str, str] = {"Accept": "*/*"}
        data: Optional[bytes] = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        request = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            try:
                with self.opener.open(request, timeout=timeout) as response:
                    status = int(response.status)
                    response_headers = {key.lower(): value for key, value in response.headers.items()}
                    body = response.read()
            except urllib.error.HTTPError as exc:
                status = int(exc.code)
                response_headers = {key.lower(): value for key, value in exc.headers.items()}
                body = exc.read()
        except urllib.error.URLError as exc:
            raise SelfCheckFailure(f"无法访问本机服务 {method} {path}：{exc.reason}") from None
        return status, response_headers, body

    @staticmethod
    def _error_text(method: str, path: str, status: int, body: bytes) -> str:
        code = message = ""
        details: Any = None
        try:
            parsed = json.loads(body.decode("utf-8"))
            error = parsed.get("error", parsed) if isinstance(parsed, dict) else {}
            code, message, details = error.get("code", ""), error.get("message", ""), error.get("details")
        except (ValueError, UnicodeDecodeError, AttributeError):
            message = short(body.decode("utf-8", "replace"), 300)
        return (
            f"{method} {path} 返回 HTTP {status}：{message}（{code or '无错误码'}）"
            + (f"；详情：{short(details, 400)}" if details else "")
        )

    def request(
        self,
        method: str,
        path: str,
        payload: Any = None,
        *,
        expect_status: Optional[int] = None,
        timeout: float = 90.0,
    ) -> Tuple[int, Dict[str, str], bytes]:
        status, response_headers, body = self.request_raw(method, path, payload, timeout=timeout)
        if status >= 400:
            raise SelfCheckFailure(self._error_text(method, path, status, body))
        if expect_status is not None and status != expect_status:
            raise SelfCheckFailure(f"{method} {path} 期望 HTTP {expect_status}，实际 HTTP {status}")
        return status, response_headers, body

    def json(self, method: str, path: str, payload: Any = None, *, expect_status: int = 200, timeout: float = 90.0) -> Any:
        _status, _headers, body = self.request(method, path, payload, expect_status=expect_status, timeout=timeout)
        try:
            return json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise SelfCheckFailure(f"{method} {path} 的响应不是有效 UTF-8 JSON") from None

    def expect_error(
        self,
        method: str,
        path: str,
        payload: Any = None,
        *,
        status: int,
        code: str,
        timeout: float = 60.0,
    ) -> Dict[str, Any]:
        """Assert one HTTP error status and stable error code; return the error object."""

        got, _headers, body = self.request_raw(method, path, payload, timeout=timeout)
        detail = self._error_text(method, path, got, body)
        expect(got == status, f"{method} {path} 期望 HTTP {status}（{code}），实际：{detail}")
        try:
            parsed = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise SelfCheckFailure(f"{method} {path} 的错误响应不是有效的 UTF-8 JSON：{short(body, 300)}") from None
        error = parsed.get("error") if isinstance(parsed, dict) else None
        expect(isinstance(error, dict), f"{method} {path} 错误响应缺少 error 对象：{short(parsed, 300)}")
        expect(error.get("code") == code, f"{method} {path} 期望错误码 {code}，实际：{detail}")
        return error

    def wait_job(self, jid: str, label: str, timeout: float = 240.0) -> Dict[str, Any]:
        """Poll a background job until succeeded/failed (kept for auxiliary probes)."""

        deadline = time.monotonic() + timeout
        last: Dict[str, Any] = {}
        while time.monotonic() < deadline:
            last = self.json("GET", f"/api/jobs/{jid}")
            status = last.get("status")
            if status == "succeeded":
                return last
            if status == "failed":
                raise SelfCheckFailure(f"{label}失败（任务 {jid}）：{short(last.get('error'), 900)}")
            time.sleep(0.25)
        raise SelfCheckFailure(f"{label}超时（{timeout:.0f} 秒）；最后状态：{short(last, 500)}")


class RunningLauncher:
    def __init__(self, work: Path, data_dir: Path, name: str) -> None:
        self.work = work
        self.data_dir = data_dir
        self.ready = work / f"{name}-ready.json"
        self.stop = work / f"{name}-stop.txt"
        self.log = work / f"{name}-service.log"
        self.proc: Optional[subprocess.Popen[Any]] = None
        self.log_handle: Optional[Any] = None
        self.info: Dict[str, Any] = {}
        self.base_url = ""

    def start(self, timeout: float = 35.0) -> "RunningLauncher":
        self.log_handle = open(self.log, "wb")
        command = [
            sys.executable,
            "-X",
            "utf8",
            "-u",
            str(TOOLS / "pilot_launcher.py"),
            "--no-browser",
            "--quiet",
            "--port",
            "0",
            "--data-dir",
            str(self.data_dir),
            "--ready-file",
            str(self.ready),
            "--stop-file",
            str(self.stop),
        ]
        self.proc = subprocess.Popen(
            command,
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.ready.exists():
                try:
                    self.info = json.loads(self.ready.read_text(encoding="utf-8"))
                    self.base_url = str(self.info["url"]).rstrip("/")
                    return self
                except (OSError, ValueError, KeyError):
                    pass
            if self.proc.poll() is not None:
                raise SelfCheckFailure("本机启动器提前退出：\n" + self.log_tail())
            time.sleep(0.15)
        raise SelfCheckFailure("本机启动器在 35 秒内未报告就绪：\n" + self.log_tail())

    def log_tail(self, limit: int = 2500) -> str:
        try:
            if self.log_handle is not None:
                self.log_handle.flush()
            data = self.log.read_bytes()
            return data.decode("utf-8", "replace")[-limit:].strip() or "（启动器没有输出）"
        except OSError:
            return "（无法读取启动器日志）"

    def stop_launcher(self, timeout: float = 20.0) -> str:
        if self.proc is None:
            return "未启动"
        if self.proc.poll() is None:
            self.stop.write_text("stop\n", encoding="utf-8")
            try:
                self.proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=5)
        if self.log_handle is not None:
            try:
                self.log_handle.close()
            except OSError:
                pass
            self.log_handle = None
        return f"启动器退出码 {self.proc.returncode}；" + self.log_tail(600)


def has_nonempty_code_contents(value: Any) -> bool:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "codeContents" and item not in ({}, None):
                return True
            if has_nonempty_code_contents(item):
                return True
    elif isinstance(value, list):
        for item in value:
            if has_nonempty_code_contents(item):
                return True
    return False


def _mapping(value: Any, label: str) -> Mapping[str, Any]:
    expect(isinstance(value, Mapping), f"{label} 必须是 JSON 对象，实际：{short(value, 240)}")
    assert isinstance(value, Mapping)
    return value


def _hex64(value: Any, label: str) -> str:
    expect(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None, f"{label} 必须是 64 位小写十六进制 SHA-256，实际：{short(value, 120)}")
    assert isinstance(value, str)
    return value


def _int(value: Any, label: str) -> int:
    expect(isinstance(value, int) and not isinstance(value, bool) and value >= 0, f"{label} 必须是非负整数，实际：{short(value, 120)}")
    assert isinstance(value, int)
    return value


def _string_list(value: Any, label: str) -> List[str]:
    expect(isinstance(value, list) and all(isinstance(item, str) and item for item in value), f"{label} 必须是字符串数组")
    assert isinstance(value, list)
    return list(value)


def coverage_percentage(annotated: int, total: int) -> float:
    """Half-up 1-decimal percentage matching ``coverage._coverage_pct``."""

    if total <= 0:
        return 0.0
    return float((Decimal(annotated) * Decimal(100) / Decimal(total)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def tree_snapshot(root: Path) -> Dict[str, str]:
    """Map relative POSIX path -> SHA-256 for every regular file below ``root``."""

    result: Dict[str, str] = {}
    if not root.is_dir():
        return result
    for path in sorted(root.rglob("*")):
        if path.is_file():
            result[path.relative_to(root).as_posix()] = sha256_bytes(path.read_bytes())
    return result


# ---------------------------------------------------------------------------
# Field-level validators (pure; directly unit-testable without HTTP)
# ---------------------------------------------------------------------------


def validate_builtin_summary(item: Any) -> None:
    """Validate one ``GET /api/projects`` row for the bundled read-only project."""

    row = _mapping(item, "GET /api/projects 的项目条目")
    expect(row.get("id") == BUILTIN_PROJECT_ID, f"内置项目 id 应为 {BUILTIN_PROJECT_ID}，实际 {short(row.get('id'))}")
    expect(row.get("builtin") is True, "内置项目 builtin 应为 true")
    expect(row.get("readOnly") is True, "内置项目 readOnly 应为 true")
    expect(row.get("builtinKey") == "self", f"内置项目 builtinKey 应为 self，实际 {short(row.get('builtinKey'))}")
    expect(isinstance(row.get("name"), str) and row.get("name").strip(), "内置项目 name 不能为空")
    active = _mapping(row.get("activeSummary"), "内置项目 activeSummary")
    expect(active.get("evidenceRevisionId") == BUILTIN_EVIDENCE_ID, f"内置项目 active evidence 应为 {BUILTIN_EVIDENCE_ID}，实际 {short(active.get('evidenceRevisionId'))}")
    expect(active.get("sourceRevisionId") == BUILTIN_SOURCE_ID, f"内置项目 active source 应为 {BUILTIN_SOURCE_ID}，实际 {short(active.get('sourceRevisionId'))}")
    expect(active.get("requirementSnapshotId") == BUILTIN_REQUIREMENT_ID, f"内置项目 active requirement snapshot 应为 {BUILTIN_REQUIREMENT_ID}，实际 {short(active.get('requirementSnapshotId'))}")
    expect(active.get("studioUrl") == f"/studio/{BUILTIN_PROJECT_ID}/index.html", f"内置项目 studioUrl 异常：{short(active.get('studioUrl'))}")


def validate_builtin_detail(detail: Any) -> Dict[str, Any]:
    """Validate ``GET /api/projects/prj_builtin_self`` (ready + active + counts).

    Returns the matched public rows for source/requirement/evidence/report.

    @satisfies TW-LLR-134
    """

    body = _mapping(detail, "内置项目详情")
    project = _mapping(body.get("project"), "详情 project")
    expect(project.get("id") == BUILTIN_PROJECT_ID, f"详情项目 id 应为 {BUILTIN_PROJECT_ID}")
    expect(project.get("builtin") is True and project.get("readOnly") is True, "内置项目详情的 builtin/readOnly 均应为 true")
    expect(project.get("builtinKey") == "self", "内置项目详情 builtinKey 应为 self")
    expect(isinstance(project.get("name"), str) and project.get("name").strip(), "内置项目 name 不能为空")

    sources = body.get("sourceRevisions")
    expect(isinstance(sources, list), "sourceRevisions 必须是数组")
    source = next((item for item in sources if isinstance(item, Mapping) and item.get("id") == BUILTIN_SOURCE_ID), None)
    expect(source is not None, f"内置源码版本 {BUILTIN_SOURCE_ID} 未种入")
    assert isinstance(source, Mapping)
    expect(source.get("status") == "ready", f"内置源码版本应 ready，实际 {short(source.get('status'))}")

    reqs = body.get("requirementSnapshots")
    expect(isinstance(reqs, list), "requirementSnapshots 必须是数组")
    req = next((item for item in reqs if isinstance(item, Mapping) and item.get("id") == BUILTIN_REQUIREMENT_ID), None)
    expect(req is not None, f"内置需求快照 {BUILTIN_REQUIREMENT_ID} 未种入")
    assert isinstance(req, Mapping)
    expect(req.get("status") == "active", f"内置需求快照应为 active，实际 {short(req.get('status'))}")
    counts = _mapping(req.get("counts"), "内置需求快照 counts")
    for role, wanted in EXPECTED_BUILTIN_COUNTS.items():
        expect(counts.get(role) == wanted, f"内置需求快照 counts.{role} 期望 {wanted}，实际 {short(counts.get(role))}；完整：{short(counts)}")
    files = req.get("files")
    expect(isinstance(files, list), "内置需求快照 files 必须是数组")
    roles = {item.get("role") for item in files if isinstance(item, Mapping)}
    expect(roles == set(EXPECTED_BUILTIN_COUNTS), f"内置需求快照应含四角色文件 top/high/low/links，实际 {short(sorted(str(item) for item in roles))}")

    evs = body.get("evidenceRevisions")
    expect(isinstance(evs, list), "evidenceRevisions 必须是数组")
    evidence = next((item for item in evs if isinstance(item, Mapping) and item.get("id") == BUILTIN_EVIDENCE_ID), None)
    expect(evidence is not None, f"内置证据版本 {BUILTIN_EVIDENCE_ID} 未种入")
    assert isinstance(evidence, Mapping)
    expect(evidence.get("status") == "ready", f"内置证据版本应 ready，实际 {short(evidence.get('status'))}")
    expect(evidence.get("isActive") is True, "内置证据版本应标记 isActive=true")
    expect(evidence.get("sourceRevisionId") == BUILTIN_SOURCE_ID, "内置证据版本应引用内置源码版本")
    expect(evidence.get("requirementSnapshotId") == BUILTIN_REQUIREMENT_ID, "内置证据版本应引用内置需求快照")
    report_id = evidence.get("verificationReportId")
    expect(isinstance(report_id, str) and report_id.startswith("ver_"), f"内置证据版本应关联自报验证报告，实际 verificationReportId={short(report_id)}")
    summary = _mapping(evidence.get("summary"), "内置证据版本 summary")

    active = _mapping(body.get("active"), "详情 active")
    expect(active.get("evidenceRevisionId") == BUILTIN_EVIDENCE_ID, f"active.evidenceRevisionId 应为 {BUILTIN_EVIDENCE_ID}，实际 {short(active.get('evidenceRevisionId'))}")
    expect(active.get("sourceRevisionId") == BUILTIN_SOURCE_ID, "active.sourceRevisionId 应为内置源码版本")
    expect(active.get("requirementSnapshotId") == BUILTIN_REQUIREMENT_ID, "active.requirementSnapshotId 应为内置需求快照")
    expect(active.get("studioUrl") == f"/studio/{BUILTIN_PROJECT_ID}/index.html", f"active.studioUrl 异常：{short(active.get('studioUrl'))}")
    expect(active.get("actor") == "builtin", f"内置项目 active.actor 应为 builtin，实际 {short(active.get('actor'))}")

    reports = body.get("verificationReports")
    expect(isinstance(reports, list) and reports, "内置项目应随包种入至少一份验证报告")
    report = next((item for item in reports if isinstance(item, Mapping) and item.get("id") == report_id), None)
    expect(report is not None, f"内置证据关联的验证报告 {report_id} 未随项目种入；现有：{short([r.get('id') for r in reports if isinstance(r, Mapping)])}")
    assert isinstance(report, Mapping)

    return {"project": project, "source": source, "requirement": req, "evidence": evidence, "summary": summary, "report": report, "reports": reports}


def validate_verification_report(report: Any, *, source_revision_id: str, report_sha256: Optional[str] = None, require_cases: bool = False) -> Dict[str, Any]:
    """Validate a public verification-report projection (self-reported trust)."""

    item = _mapping(report, "verificationReport")
    expect(isinstance(item.get("id"), str) and item.get("id").startswith("ver_"), f"验证报告 id 异常：{short(item.get('id'))}")
    expect(item.get("sourceRevisionId") == source_revision_id, f"验证报告 sourceRevisionId 应为 {source_revision_id}，实际 {short(item.get('sourceRevisionId'))}")
    sha = _hex64(item.get("reportSha256"), "验证报告 reportSha256")
    expect(item.get("junitSha256") == sha, "验证报告 junitSha256 应与 reportSha256 一致（JUnit 原始字节哈希）")
    _hex64(item.get("metadataSha256"), "验证报告 metadataSha256")
    if report_sha256 is not None:
        expect(sha == report_sha256, f"验证报告 reportSha256 不一致：期望 {report_sha256[:16]}…，实际 {sha[:16]}…")
    expect(item.get("trust") == TRUST, f"验证报告 trust 应为 {TRUST}，实际 {short(item.get('trust'))}")
    expect(item.get("signatureVerified") is False, "验证报告 signatureVerified 应为 false（平台不验证签发者）")
    expect(isinstance(item.get("trustStatement"), str) and item.get("trustStatement").strip(), "验证报告缺少 trustStatement")
    expect(item.get("status") == "passed", f"内置验证报告状态应为 passed，实际 {short(item.get('status'))}")
    counts = _mapping(item.get("counts"), "验证报告 counts")
    total = _int(counts.get("total"), "counts.total")
    passed = _int(counts.get("passed"), "counts.passed")
    expect(total > 0, "验证报告 counts.total 必须大于 0")
    expect(passed == total, f"验证报告应全部 passed：passed={passed} total={total}")
    for key in ("failed", "error", "skipped"):
        expect(counts.get(key) == 0, f"验证报告 counts.{key} 应为 0，实际 {short(counts.get(key))}")
    if require_cases:
        cases = item.get("cases")
        expect(isinstance(cases, list), "验证报告详情 cases 必须是数组")
        expect(len(cases) == total, f"验证报告 cases 数（{len(cases)}）应与 counts.total（{total}）一致")
        for index, case in enumerate(cases):
            entry = _mapping(case, f"cases[{index}]")
            expect(isinstance(entry.get("testId"), str) and entry.get("testId"), f"cases[{index}].testId 不能为空")
            expect(entry.get("status") == "passed", f"cases[{index}].status 应为 passed，实际 {short(entry.get('status'))}")
    return {"id": item["id"], "reportSha256": sha, "junitSha256": item["junitSha256"], "metadataSha256": item["metadataSha256"], "sourceDigest": item.get("sourceDigest"), "counts": dict(counts)}


def _validate_engine_summary(summary: Any, label: str) -> Dict[str, Any]:
    """Assert the engine-style verification summary proves only all-passed mapping."""

    block = _mapping(summary, label)
    expect(block.get("status") == "passed", f"{label}.status 应为 passed，实际 {short(block.get('status'))}")
    mapped = _string_list(block.get("mappedRequirements"), f"{label}.mappedRequirements")
    passed = _string_list(block.get("passedRequirements"), f"{label}.passedRequirements")
    failed = _string_list(block.get("failedRequirements"), f"{label}.failedRequirements")
    pending = _string_list(block.get("pendingRequirements"), f"{label}.pendingRequirements")
    expect(mapped, f"{label}.mappedRequirements 不能为空（没有任何 @verifies 映射的验证不能算通过）")
    expect(len(set(mapped)) == len(mapped), f"{label}.mappedRequirements 含重复 ID")
    expect(set(passed) == set(mapped) and len(passed) == len(mapped), f"{label}：passedRequirements 应等于 mappedRequirements（全部映射需求真实 passed）；mapped={len(mapped)} passed={len(passed)}")
    expect(failed == [], f"{label}.failedRequirements 应为空")
    expect(pending == [], f"{label}.pendingRequirements 应为空")
    total = _int(block.get("testCasesTotal"), f"{label}.testCasesTotal")
    passed_cases = _int(block.get("passed"), f"{label}.passed")
    failed_cases = _int(block.get("failed"), f"{label}.failed")
    error_cases = _int(block.get("error"), f"{label}.error")
    skipped_cases = _int(block.get("skipped", 0), f"{label}.skipped")
    mapped_cases = _int(block.get("mappedCases"), f"{label}.mappedCases")
    unmapped_cases = _int(block.get("unmappedCases"), f"{label}.unmappedCases")
    expect(total > 0, f"{label}.testCasesTotal 必须大于 0")
    expect(passed_cases == total, f"{label}：passed（{passed_cases}）应等于 testCasesTotal（{total}）")
    expect(failed_cases == 0 and error_cases == 0 and skipped_cases == 0, f"{label}：failed/error/skipped 应全为 0，实际 {failed_cases}/{error_cases}/{skipped_cases}")
    expect(mapped_cases > 0, f"{label}.mappedCases 必须大于 0")
    expect(mapped_cases + unmapped_cases == total, f"{label}：mappedCases+unmappedCases 应等于 testCasesTotal")
    return {
        "mappedRequirements": mapped,
        "passedRequirements": passed,
        "failedRequirements": failed,
        "pendingRequirements": pending,
        "testCasesTotal": total,
        "passed": passed_cases,
        "failed": failed_cases,
        "error": error_cases,
        "skipped": skipped_cases,
        "mappedCases": mapped_cases,
        "unmappedCases": unmapped_cases,
    }


def check_verification_projection(value: Any, expected_report_sha: str, *, label: str) -> Dict[str, Any]:
    """Validate a public verification projection (evidence summary, coverage, review manifest)."""

    block = _mapping(value, label)
    expect(block.get("present") is True, f"{label}.present 应为 true")
    expect(block.get("schemaVersion") == "traceweave.verification/v1", f"{label}.schemaVersion 应为 traceweave.verification/v1")
    expect(block.get("status") == "collected", f"{label}.status 应为 collected，实际 {short(block.get('status'))}")
    expect(block.get("collected") is True, f"{label}.collected 应为 true")
    expect(block.get("overallStatus") == "passed", f"{label}.overallStatus 应为 passed，实际 {short(block.get('overallStatus'))}")
    expect(block.get("trust") == TRUST, f"{label}.trust 应为 {TRUST}，实际 {short(block.get('trust'))}")
    expect(block.get("signatureVerified") is False, f"{label}.signatureVerified 应为 false")
    expect(isinstance(block.get("trustStatement"), str) and block.get("trustStatement").strip(), f"{label} 缺少 trustStatement")
    sha = _hex64(block.get("reportSha256"), f"{label}.reportSha256")
    expect(sha == expected_report_sha, f"{label}.reportSha256（{sha[:16]}…）应等于验证报告哈希（{expected_report_sha[:16]}…）")
    run = _mapping(block.get("run"), f"{label}.run")
    expect(run.get("reportSha256") == expected_report_sha, f"{label}.run.reportSha256 应与报告哈希一致")
    info = _validate_engine_summary(block.get("summary"), f"{label}.summary")
    info["reportSha256"] = sha
    info["run"] = dict(run)
    return info


def validate_builtin_model(
    base_model: Any,
    extended_model: Any,
    detail: Dict[str, Any],
    report_detail: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Validate the builtin evidence models against the seeded report and summary.

    Returns normalized verification facts used by the coverage assertions.

    @satisfies TW-LLR-134
    """

    base = _mapping(base_model, "基础 trace-model.json")
    extended = _mapping(extended_model, "扩展 trace-model.extended.json")
    expect(base.get("demo") is False, "内置基础模型 demo 应为 false（真实自管理基线，不是合成演示）")
    expect(extended.get("demo") is False, "内置扩展模型 demo 应为 false")
    evidence = _mapping(detail.get("evidence"), "详情 evidence")
    report = _mapping(detail.get("report"), "详情 verificationReport")
    report_sha = _hex64(report.get("reportSha256"), "内置验证报告 reportSha256")
    expect(report.get("status") == "passed", f"内置验证报告状态应为 passed，实际 {short(report.get('status'))}")
    expect(report.get("trust") == TRUST and report.get("signatureVerified") is False, "内置验证报告缺少自报信任边界字段")
    expect(report.get("sourceRevisionId") == BUILTIN_SOURCE_ID, "内置验证报告应属于内置源码版本")

    raw = _mapping(extended.get("verification"), "扩展模型 verification")
    expect(raw.get("schemaVersion") == "traceweave.verification/v1", f"扩展模型 verification.schemaVersion 异常：{short(raw.get('schemaVersion'))}")
    expect(raw.get("status") == "collected", "扩展模型 verification.status 应为 collected")
    run = _mapping(raw.get("run"), "扩展模型 verification.run")
    expect(run.get("reportSha256") == report_sha, f"verification.run.reportSha256（{short(run.get('reportSha256'))}）与验证报告（{report_sha[:16]}…）不一致")
    expect(_hex64(run.get("junitSha256"), "verification.run.junitSha256") == report.get("junitSha256"), "verification.run.junitSha256 应与验证报告一致")
    expect(_hex64(run.get("metadataSha256"), "verification.run.metadataSha256") == report.get("metadataSha256"), "verification.run.metadataSha256 应与验证报告一致")
    if report.get("sourceDigest") is not None:
        expect(run.get("sourceDigest") == report.get("sourceDigest"), "verification.run.sourceDigest 应与验证报告一致")
    if report.get("commit"):
        expect(run.get("commit") == report.get("commit"), "verification.run.commit 应与验证报告一致")
    info = _validate_engine_summary(raw.get("summary"), "扩展模型 verification.summary")
    info["reportSha256"] = report_sha
    info["run"] = dict(run)

    cases = raw.get("cases")
    expect(isinstance(cases, list), "扩展模型 verification.cases 必须是数组")
    expect(len(cases) == info["testCasesTotal"], f"verification.cases 数量（{len(cases)}）应等于 testCasesTotal（{info['testCasesTotal']}）")
    mapped_from_cases: set[str] = set()
    mapped_cases = 0
    for index, case in enumerate(cases):
        entry = _mapping(case, f"verification.cases[{index}]")
        expect(entry.get("status") == "passed", f"verification.cases[{index}].status 应为 passed，实际 {short(entry.get('status'))}")
        req_ids = _string_list(entry.get("requirementIds"), f"verification.cases[{index}].requirementIds")
        if req_ids:
            mapped_cases += 1
            mapped_from_cases.update(req_ids)
    expect(mapped_cases == info["mappedCases"], f"verification.cases 中带 requirementIds 的用例数（{mapped_cases}）应等于 summary.mappedCases（{info['mappedCases']}）")
    expect(mapped_from_cases == set(info["mappedRequirements"]), "verification.cases 映射的需求集合应与 summary.mappedRequirements 一致")
    if report_detail is not None:
        detail_counts = report_detail.get("counts") or {}
        expect(detail_counts.get("total") == info["testCasesTotal"] and detail_counts.get("passed") == info["passed"], "验证报告病例计数与模型 verification.summary 不一致")

    summary = _mapping(evidence.get("summary"), "证据摘要")
    projection = check_verification_projection(summary.get("verification"), report_sha, label="证据摘要 verification")
    expect(projection["passedRequirements"] == info["passedRequirements"], "证据摘要 verification 的 passedRequirements 与模型 verification 不一致")
    expect(projection["mappedRequirements"] == info["mappedRequirements"], "证据摘要 verification 的 mappedRequirements 与模型 verification 不一致")
    expect(projection["testCasesTotal"] == info["testCasesTotal"] and projection["passed"] == info["passed"], "证据摘要 verification 的用例计数与模型 verification 不一致")
    return info


def validate_coverage(coverage: Any, model_info: Dict[str, Any]) -> Dict[str, Any]:
    """Assert implementation coverage and the independent verification perspective.

    Implementation coverage (A/B: @satisfies anchors) is asserted purely from the
    coverage workbench summary.  The self-reported verification projection is
    asserted separately from ``coverage.verification`` / ``summary.verification``
    and must not alter implementation counts.  Returns the normalized facts.

    @satisfies TW-LLR-134
    """

    body = _mapping(coverage, "覆盖工作台响应")
    expect(body.get("schemaVersion") == "traceweave.coverage-workbench/v1", f"覆盖工作台 schemaVersion 异常：{short(body.get('schemaVersion'))}")
    summary = _mapping(body.get("summary"), "覆盖工作台 summary")
    expect(summary.get("totalRequirements") == EXPECTED_TOTAL_REQUIREMENTS, f"覆盖工作台总需求应为 {EXPECTED_TOTAL_REQUIREMENTS}，实际 {short(summary.get('totalRequirements'))}")
    expect(summary.get("byLevel") == EXPECTED_LEVELS, f"覆盖工作台 byLevel 应为 {EXPECTED_LEVELS}，实际 {short(summary.get('byLevel'))}")
    low = _mapping(summary.get("lowLevel"), "覆盖工作台 lowLevel")
    expect(low.get("total") == EXPECTED_BUILTIN_COUNTS["low"], f"lowLevel.total 应为 {EXPECTED_BUILTIN_COUNTS['low']}，实际 {short(low.get('total'))}")
    annotated = _int(low.get("annotated"), "lowLevel.annotated")
    gaps = _int(low.get("gaps"), "lowLevel.gaps")
    expect(annotated + gaps == low.get("total"), f"lowLevel.annotated（{annotated}）+ gaps（{gaps}）应等于 lowLevel.total（{low.get('total')}）")
    expected_pct = coverage_percentage(annotated, low.get("total", 0))
    expect(isinstance(low.get("coveragePct"), (int, float)) and not isinstance(low.get("coveragePct"), bool), "lowLevel.coveragePct 必须是数字")
    expect(abs(float(low.get("coveragePct")) - expected_pct) < 1e-9, f"lowLevel.coveragePct 应为 {expected_pct}（{annotated}/{low.get('total')} half-up 1 位），实际 {low.get('coveragePct')}")
    counts = _mapping(summary.get("counts"), "覆盖工作台 summary.counts")
    expect(counts.get("all") == EXPECTED_TOTAL_REQUIREMENTS, f"summary.counts.all 应为 {EXPECTED_TOTAL_REQUIREMENTS}，实际 {short(counts.get('all'))}")
    expect(counts.get("annotated") == annotated and counts.get("gaps") == gaps, "summary.counts 的 annotated/gaps 与 lowLevel 不一致")
    hierarchy = _mapping(summary.get("hierarchy"), "覆盖工作台 summary.hierarchy")
    expect(isinstance(hierarchy, Mapping), "summary.hierarchy 必须是对象")
    disclaimer = str(summary.get("disclaimer") or "")
    expect("标注" in disclaimer or "覆盖" in disclaimer, "覆盖工作台缺少标注覆盖边界声明")

    # ---- independent verification perspective -----------------------------
    report_sha = model_info["reportSha256"]
    top = _mapping(body.get("verification"), "覆盖工作台 verification")
    top_info = check_verification_projection(top, report_sha, label="覆盖工作台 verification")
    overview = _mapping(summary.get("verification"), "覆盖工作台 summary.verification")
    overview_info = check_verification_projection(overview, report_sha, label="覆盖工作台 summary.verification")
    for key in ("overallStatus", "status", "collected", "present", "trust", "signatureVerified", "trustStatement", "reportSha256", "run", "summary", "counts"):
        expect(overview.get(key) == top.get(key), f"summary.verification.{key} 与顶层 verification 投影不一致")
    expect(top_info["passedRequirements"] == model_info["passedRequirements"], "覆盖工作台 passedRequirements 与模型 verification 不一致")
    expect(set(top_info["passedRequirements"]) == set(model_info["passedRequirements"]), "覆盖工作台 passedRequirements 集合与模型 verification 不一致")
    expect(top_info["testCasesTotal"] == model_info["testCasesTotal"] and top_info["passed"] == model_info["passed"], "覆盖工作台用例计数与模型 verification 不一致")

    vcounts = _mapping(top.get("counts"), "覆盖工作台 verification.counts")
    test_counts = _mapping(vcounts.get("testCases"), "verification.counts.testCases")
    req_counts = _mapping(vcounts.get("requirements"), "verification.counts.requirements")
    for key in ("total", "passed", "failed", "error", "skipped", "mapped", "unmapped"):
        _int(test_counts.get(key), f"verification.counts.testCases.{key}")
    expect(test_counts.get("total") == model_info["testCasesTotal"], f"验证口径 testCases.total 应为 {model_info['testCasesTotal']}，实际 {short(test_counts.get('total'))}")
    expect(test_counts.get("passed") == model_info["testCasesTotal"], f"验证口径 testCases.passed 应为 {model_info['testCasesTotal']}，实际 {short(test_counts.get('passed'))}")
    expect(test_counts.get("failed") == 0 and test_counts.get("error") == 0 and test_counts.get("skipped") == 0, "验证口径 testCases 的 failed/error/skipped 应全为 0")
    expect(test_counts.get("mapped") == model_info["mappedCases"], f"验证口径 mapped 用例数应为 {model_info['mappedCases']}，实际 {short(test_counts.get('mapped'))}")
    expect(test_counts.get("mapped", 0) + test_counts.get("unmapped", 0) == test_counts.get("total"), "验证口径 mapped+unmapped 应等于 total")
    for key in ("total", "passed", "failed", "pending", "unmapped", "no-tests", "not-collected"):
        _int(req_counts.get(key), f"verification.counts.requirements.{key}")
    expect(req_counts.get("total") == EXPECTED_TOTAL_REQUIREMENTS, f"验证口径需求总数应为 {EXPECTED_TOTAL_REQUIREMENTS}，实际 {short(req_counts.get('total'))}")
    expect(req_counts.get("passed") == len(model_info["passedRequirements"]), f"验证口径 passed 需求数应为 {len(model_info['passedRequirements'])}，实际 {short(req_counts.get('passed'))}")
    expect(req_counts.get("failed") == 0 and req_counts.get("pending") == 0 and req_counts.get("not-collected") == 0, "验证口径 requirements 的 failed/pending/not-collected 应全为 0")
    category_total = sum(int(req_counts.get(key, 0)) for key in ("passed", "failed", "pending", "unmapped", "no-tests", "not-collected"))
    expect(category_total == EXPECTED_TOTAL_REQUIREMENTS, f"验证口径 requirements 各状态合计（{category_total}）应等于总需求 {EXPECTED_TOTAL_REQUIREMENTS}")

    rows = _mapping(top.get("requirements"), "覆盖工作台 verification.requirements")
    expect(set(rows) == {str(rid) for rid in rows}, "verification.requirements 键必须是字符串")
    # The verification projection spans every requirement row (TOP+HLR+LLR).
    expect(len(rows) == EXPECTED_TOTAL_REQUIREMENTS, f"verification.requirements 应覆盖全部 {EXPECTED_TOTAL_REQUIREMENTS} 条需求行，实际 {len(rows)}")
    passed_ids = set(model_info["passedRequirements"])
    passed_rows = 0
    for rid, row in rows.items():
        entry = _mapping(row, f"verification.requirements[{rid}]")
        expect(entry.get("trust") == TRUST, f"verification.requirements[{rid}].trust 应为 {TRUST}")
        expect(entry.get("signatureVerified") is False, f"verification.requirements[{rid}].signatureVerified 应为 false")
        status = entry.get("status")
        expect(status in ("passed", "failed", "pending", "unmapped", "no-tests", "not-collected"), f"verification.requirements[{rid}].status 非法：{short(status)}")
        if status == "passed":
            passed_rows += 1
            expect(rid in passed_ids, f"需求 {rid} 被标记 passed 但不在 passedRequirements 中")
            expect(entry.get("linked") is True and entry.get("mapped") is True, f"passed 需求 {rid} 应同时 linked+mapped")
            test_ids = _string_list(entry.get("testIds"), f"verification.requirements[{rid}].testIds")
            expect(test_ids, f"passed 需求 {rid} 应有映射测试")
            tests = entry.get("tests")
            expect(isinstance(tests, list) and tests, f"passed 需求 {rid} 应有测试执行结果")
            for test in tests:
                test_entry = _mapping(test, f"verification.requirements[{rid}].tests[]")
                expect(test_entry.get("status") == "passed", f"passed 需求 {rid} 的映射测试应全部 passed")
        else:
            expect(rid not in passed_ids, f"需求 {rid} 在 passedRequirements 中但逐需求状态为 {status}")
    expect(passed_rows == len(passed_ids), f"逐需求 passed 行数（{passed_rows}）应等于 passedRequirements 数（{len(passed_ids)}）")
    return {
        "totalRequirements": EXPECTED_TOTAL_REQUIREMENTS,
        "lowLevel": {"total": low["total"], "annotated": annotated, "gaps": gaps, "coveragePct": low["coveragePct"]},
        "verification": {
            "overallStatus": top.get("overallStatus"),
            "trust": top.get("trust"),
            "signatureVerified": top.get("signatureVerified"),
            "reportSha256": report_sha,
            "passedRequirements": len(passed_ids),
            "testCases": dict(test_counts),
            "requirements": dict(req_counts),
        },
    }


def verify_review_package(data: bytes) -> Dict[str, Any]:
    """Validate a r8 review ZIP: integrity, flags, redaction, verification stats.

    Returns normalized facts from ``manifest.json`` for further assertions.
    Raises :class:`SelfCheckFailure` on any structural, trust-flag, redaction,
    hash or verification-consistency mismatch.

    @satisfies TW-LLR-135
    @satisfies TW-LLR-134
    """

    expect(data.startswith(b"PK"), "审阅包不是 ZIP 文件")
    require_names = {
        "manifest.json",
        "trace-model.json",
        "trace-model.extended.json",
        "hierarchy-overlay.json",
        "traceability-matrix.csv",
        "summary.html",
        "README.txt",
        "SHA256SUMS.txt",
    }
    with zipfile.ZipFile(io.BytesIO(data), "r") as archive:
        expect(archive.testzip() is None, "审阅包 ZIP 内有损坏条目")
        names = archive.namelist()
        expect(len(names) == len(set(names)), "审阅包 ZIP 含重复条目")
        expect(require_names <= set(names), "审阅包缺少必需文件：" + ", ".join(sorted(require_names - set(names))))
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        expect(isinstance(manifest, dict), "审阅包 manifest.json 顶层必须是对象")
        expect(manifest.get("schemaVersion") == "traceweave.review-package/v1", "审阅包 manifest schema 不符")
        for flag, wanted in (
            ("readOnly", True),
            ("readOnlyAnalysis", True),
            ("certified", False),
            ("signed", False),
            ("approval", False),
            ("eSign", False),
            ("codeContentsOmitted", True),
        ):
            expect(manifest.get(flag) is wanted, f"审阅包 manifest 的 {flag} 应为 {wanted}")
        expect(manifest.get("files") == sorted(names), "审阅包 manifest.files 与 ZIP 文件列表不一致")
        redaction = _mapping(manifest.get("redaction"), "审阅包 manifest.redaction")
        code_redaction = _mapping(redaction.get("codeContents"), "审阅包 manifest.redaction.codeContents")
        expect(code_redaction.get("mode") == "omitted" and code_redaction.get("sourceTextIncluded") is False, "审阅包未声明移除 codeContents 源文本")
        code_models: Dict[str, Any] = {}
        for model_name in ("trace-model.json", "trace-model.extended.json"):
            model = json.loads(archive.read(model_name).decode("utf-8"))
            expect(isinstance(model, dict), f"审阅包 {model_name} 顶层必须是对象")
            code_models[model_name] = model
            expect(model.get("demo") is False, f"审阅包 {model_name} 的 demo 应为 false")
            expect(not has_nonempty_code_contents(model), f"审阅包 {model_name} 仍包含非空 codeContents")
            expect(model.get("codeContents", {}) == {}, f"审阅包 {model_name} 的顶层 codeContents 应为空对象（默认脱敏）")
        sums = parse_sums(archive.read("SHA256SUMS.txt").decode("utf-8"))
        expect(set(sums) == set(names) - {"SHA256SUMS.txt"}, "审阅包内部 SHA256SUMS.txt 文件集不匹配")
        verify_sums_files(sums, lambda rel: archive.read(rel))
        html = archive.read("summary.html")
        lowered = html.lower()
        expect(b"<!doctype html" in lowered, "summary.html 不是离线 HTML")
        expect(b"<script" not in lowered, "summary.html 不应包含脚本")
        expect("self-reported-ci-artifact".encode("utf-8") in html or "自报".encode("utf-8") in html, "summary.html 未展示自报验证信任边界")

        statistics = _mapping(manifest.get("statistics"), "审阅包 manifest.statistics")
        expect(statistics.get("sourceCodeTextIncluded") is False, "审阅包 statistics.sourceCodeTextIncluded 应为 false")
        expect(statistics.get("requirementTextIncluded") is True, "审阅包 statistics.requirementTextIncluded 应为 true（需求文本保留供审阅）")
        expect(_int(statistics.get("codeContentFieldsRemoved"), "statistics.codeContentFieldsRemoved") >= 1, "审阅包 statistics 应记录已移除 codeContents 字段")
        verification = _mapping(manifest.get("verification"), "审阅包 manifest.verification")
        verification_info = check_verification_projection(verification, _hex64(verification.get("reportSha256"), "审阅包 manifest.verification.reportSha256"), label="审阅包 manifest.verification")
        stats_verification = _mapping(statistics.get("verification"), "审阅包 manifest.statistics.verification")
        for key in ("overallStatus", "status", "trust", "signatureVerified", "reportSha256", "metadataSha256", "sourceDigest", "run", "summary"):
            expect(stats_verification.get(key) == verification.get(key), f"审阅包 statistics.verification.{key} 与 manifest.verification 不一致")
        expect(stats_verification.get("overallStatus") == "passed", "审阅包 statistics.verification.overallStatus 应为 passed")
        expect(stats_verification.get("trust") == TRUST, f"审阅包 statistics.verification.trust 应为 {TRUST}")
        expect(stats_verification.get("signatureVerified") is False, "审阅包 statistics.verification.signatureVerified 应为 false")
        limitations = manifest.get("limitations")
        expect(isinstance(limitations, list) and any("self-reported-ci-artifact" in str(item) for item in limitations), "审阅包 manifest.limitations 未说明自报验证信任边界")
        extended_verification = _mapping(code_models["trace-model.extended.json"].get("verification"), "审阅包扩展模型 verification")
        expect(extended_verification.get("run", {}).get("reportSha256") == verification_info["reportSha256"], "审阅包模型的 verification.run.reportSha256 与 manifest 不一致")
        return {
            "fileCount": len(names),
            "matrixBytes": len(archive.read("traceability-matrix.csv")),
            "manifestFiles": len(manifest.get("files", [])),
            "verification": {
                **verification_info,
                "overallStatus": verification.get("overallStatus"),
                "trust": verification.get("trust"),
                "signatureVerified": verification.get("signatureVerified"),
            },
            "requirementsByLevel": statistics.get("requirementsByLevel"),
            "matrixRows": statistics.get("matrixRows"),
            "codeContentFieldsRemoved": statistics.get("codeContentFieldsRemoved"),
            "codeContentEntriesRemovedTotal": statistics.get("codeContentEntriesRemovedTotal"),
        }


# ---------------------------------------------------------------------------
# Full real-HTTP r8 default check
# ---------------------------------------------------------------------------


def run_checks(checker: Checker) -> None:
    """Run the r8 default real-HTTP selfcheck against the extracted package.

    @satisfies TW-LLR-134
    @satisfies TW-LLR-135
    """

    # 1. Integrity ---------------------------------------------------------
    checker.step("1/12 检查解压目录完整性（SHA256SUMS.txt 与 MANIFEST.json 逐文件交叉校验）")
    sums_file = ROOT / "SHA256SUMS.txt"
    expect(sums_file.is_file(), "缺少 SHA256SUMS.txt；压缩包可能没有完整解压")
    sums = parse_sums(sums_file.read_text(encoding="utf-8"))
    expect(len(sums) >= 20, "SHA256SUMS.txt 列出的文件过少")
    for required in (
        "app/platform/traceweave_platform/__init__.py",
        "app/platform/traceweave_platform/server.py",
        "app/platform/traceweave_platform/service.py",
        "app/platform/traceweave_platform/builtin.py",
        "app/platform/traceweave_platform/verification.py",
        "app/platform/traceweave_platform/coverage.py",
        "app/platform/traceweave_platform/review_package.py",
        "app/platform/console/index.html",
        "app/platform/console/styles.css",
        "app/platform/console/app.js",
        "app/studio/dist/index.html",
        "app/engine/traceweave_engine/__init__.py",
        "app/project_import/traceweave_import/__init__.py",
        "app/hierarchy/tw_hierarchy/__init__.py",
        "builtin/self_project/manifest.json",
        "pilot.config.json",
        "SELF-MANAGEMENT.md",
        "REQUIREMENTS-GUIDE.md",
        "START-HERE.md",
        "VERIFY.md",
        "tools/pilot_env.cmd",
        "tools/pilot_launcher.py",
        "tools/pilot_selfcheck.py",
    ):
        expect(required in sums, f"SHA256SUMS.txt 未登记必需文件：{required}")
    for rel in sums:
        expect((ROOT / PurePosixPath(rel)).is_file(), f"缺少文件：{rel}")
    count, digest = verify_sums_files(sums, lambda rel: (ROOT / PurePosixPath(rel)).read_bytes())
    checker.ok(f"{count} 个文件 SHA-256 与清单一致（清单集合指纹 {digest[:16]}…）")

    manifest_path = ROOT / "MANIFEST.json"
    expect(manifest_path.is_file(), "缺少 MANIFEST.json；压缩包可能没有完整解压")
    expect("MANIFEST.json" in sums, "SHA256SUMS.txt 未登记 MANIFEST.json")
    verify_sums_files({"MANIFEST.json": sums["MANIFEST.json"]}, lambda rel: manifest_path.read_bytes())
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SelfCheckFailure(f"MANIFEST.json 无法解析：{exc}") from None
    expect(isinstance(manifest, dict), "MANIFEST.json 顶层必须是 JSON 对象")
    for flag, wanted in (("readOnlyEvidence", True), ("certified", False), ("signed", False), ("bundlesRuntime", False)):
        expect(manifest.get(flag) is wanted, f"MANIFEST.json 的 {flag} 应为 {wanted}（本包非认证、未签名）")
    expect(manifest.get("schemaVersion") == "traceweave.platform-pilot-package/v1", f"MANIFEST.json schemaVersion 异常：{short(manifest.get('schemaVersion'))}")
    expect(manifest.get("defaultContent") == "builtin-self-management-baseline", "MANIFEST.json 未声明默认内容为内置自管理基线")
    baseline_decl = _mapping(manifest.get("builtinSelfBaseline"), "MANIFEST.json builtinSelfBaseline")
    expect(baseline_decl.get("default") is True and baseline_decl.get("path") == "builtin/self_project", "MANIFEST.json 未声明随包内置的默认自管理基线路径 builtin/self_project")
    expect(baseline_decl.get("readOnly") is True and baseline_decl.get("copyAllowed") is True, "MANIFEST.json 内置基线应声明只读且可复制")
    expect(baseline_decl.get("verificationReportIds"), "MANIFEST.json 内置基线应列出随包验证报告")
    trust_decl = _mapping(baseline_decl.get("trustBoundary"), "MANIFEST.json builtinSelfBaseline.trustBoundary")
    expect(trust_decl.get("verification") == TRUST and trust_decl.get("signatureVerified") is False, "MANIFEST.json 内置验证信任边界声明不符（应为自报、未验证签发者）")
    file_rows = manifest.get("files")
    expect(isinstance(file_rows, list) and file_rows, "MANIFEST.json files 必须是非空数组")
    manifest_paths: set[str] = set()
    for row in file_rows:
        entry = _mapping(row, "MANIFEST.json files[]")
        rel = entry.get("path")
        expect(isinstance(rel, str) and rel and rel not in manifest_paths, f"MANIFEST.json files 路径非法或重复：{short(rel)}")
        manifest_paths.add(rel)
        expect(rel in sums, f"MANIFEST.json 列出的文件未出现在 SHA256SUMS.txt：{rel}")
        expect(entry.get("sha256") == sums[rel], f"MANIFEST.json 与 SHA256SUMS.txt 对 {rel} 的 SHA-256 不一致")
        expect(entry.get("bytes") == (ROOT / PurePosixPath(rel)).stat().st_size, f"MANIFEST.json 记录的 {rel} 字节数与解压文件不一致")
    expect(manifest_paths == set(sums) - {"MANIFEST.json"}, "MANIFEST.json.files 应恰好列出 SHA256SUMS.txt 中除 MANIFEST.json 外的全部文件")
    _mapping(manifest.get("sample"), "MANIFEST.json sample")
    expect(manifest["sample"].get("legacy") is True and manifest["sample"].get("default") is False, "MANIFEST.json 应声明 ADM 样例为 legacy 非默认参考")
    checker.ok(f"MANIFEST.json {len(file_rows)} 条文件指纹与 SHA256SUMS.txt 一致；包名 {manifest.get('packageName')}，appVersion {manifest.get('appVersion')}，非认证/未签名；默认内容为内置只读自管理基线")

    # 2. Environment / bundled prerequisites ------------------------------
    checker.step("2/12 检查运行前提：默认自管理路径只需 Python 3.10+ 标准库（不要求 CMake/Ninja/Clang）")
    version = sys.version_info
    expect(version >= (3, 10), f"Python 需要 3.10+，当前 {version.major}.{version.minor}.{version.micro}")
    checker.ok(f"Python {version.major}.{version.minor}.{version.micro}（{sys.executable}）")
    for required_file, label in (
        (APP / "studio" / "dist" / "index.html", "旗舰静态产物 app/studio/dist/index.html"),
        (APP / "platform" / "console" / "app.js", "项目中心静态脚本 app/platform/console/app.js"),
        (APP / "platform" / "traceweave_platform" / "builtin.py", "内置自管理加载器 app/platform/traceweave_platform/builtin.py"),
        (BUILTIN_DIR / "manifest.json", "内置只读自管理基线 builtin/self_project/manifest.json（请完整解压 r8 包）"),
    ):
        expect(required_file.is_file(), f"缺少{label}")
    builtin_manifest = json.loads((BUILTIN_DIR / "manifest.json").read_text(encoding="utf-8"))
    expect(isinstance(builtin_manifest, dict) and builtin_manifest.get("schemaVersion") == BUILTIN_SCHEMA_VERSION, f"内置基线 manifest schemaVersion 应为 {BUILTIN_SCHEMA_VERSION}")
    expect(builtin_manifest.get("seedId") == baseline_decl.get("seedId"), "内置基线 seedId 与包 MANIFEST.json 声明不一致")
    checker.ok(f"随包内置基线 seedId={builtin_manifest.get('seedId')}（schema {BUILTIN_SCHEMA_VERSION}），内置项目由平台启动时校验并种入")
    optional_tools = [name for name in ("cmake", "ninja", "clang") if shutil.which(name)]
    checker.ok(
        "默认自管理项目、复制、覆盖/审阅与自检均只需 Python 标准库，不调用 CMake/Ninja/Clang，也不执行任何业务源码；"
        "旧 ADM 样例仅为非默认 legacy 参考，本自检不运行它。"
        + (f" 当前终端可选发现：{', '.join(optional_tools)}（仅供手动 legacy 导入，非门禁）。" if optional_tools else " 当前终端未发现 CMake/Ninja/Clang，不影响默认路径。")
    )

    # Keep run artifacts in the OS temp directory so nested package/data paths
    # stay below Windows' classic MAX_PATH.  The report itself remains beside
    # the package under selfcheck-reports/.
    work = Path(tempfile.mkdtemp(prefix="twself-"))
    data_dir = work / "data"
    launcher: Optional[RunningLauncher] = None
    passed_all = False
    try:
        # 3. launcher + health --------------------------------------------
        checker.step("3/12 启动本机服务并确认只监听回环地址、项目中心可访问")
        launcher = RunningLauncher(work, data_dir, "first").start()
        expect(launcher.base_url.startswith("http://127.0.0.1:"), f"服务地址不是本机回环：{launcher.base_url}")
        api = Api(launcher.base_url)
        health = api.json("GET", "/api/health")
        expect(health.get("status") == "ok" and health.get("service") == "traceweave-platform", f"健康检查异常：{short(health)}")
        expect(health.get("version") == "0.2.0-alpha", f"平台版本不是 0.2.0-alpha：{short(health.get('version'))}")
        _s, _h, home = api.request("GET", "/", expect_status=200)
        expect("TraceWeave" in home.decode("utf-8", "replace"), "项目中心首页缺少 TraceWeave 页面标题")
        _s, _h, app_js = api.request("GET", "/app.js", expect_status=200)
        expect(len(app_js) > 10000, "项目中心 app.js 内容异常短")
        checker.ok(f"服务 {launcher.base_url} 健康，版本 {health['version']}；项目中心可访问（app.js {len(app_js)} 字节）")

        # 4. bundled read-only project seeded immediately ------------------
        checker.step("4/12 确认 GET /api/projects 立即可见内置只读自管理项目 prj_builtin_self 及 ready+active 详情")
        listed = api.json("GET", "/api/projects").get("projects")
        expect(isinstance(listed, list) and listed, f"GET /api/projects 应返回项目列表，实际：{short(listed)}")
        matches = [item for item in listed if isinstance(item, Mapping) and item.get("id") == BUILTIN_PROJECT_ID]
        expect(len(matches) == 1, f"GET /api/projects 应恰有一个 {BUILTIN_PROJECT_ID}（内置基线未种入或重复），实际 {len(matches)} 个；列表：{short(listed, 420)}")
        builtin_item = matches[0]
        validate_builtin_summary(builtin_item)
        expect(listed[0].get("id") == BUILTIN_PROJECT_ID, "内置只读项目应排在 GET /api/projects 列表最前")
        detail_before = api.json("GET", f"/api/projects/{BUILTIN_PROJECT_ID}")
        ctx = validate_builtin_detail(detail_before)
        pid = BUILTIN_PROJECT_ID
        sid = ctx["source"]["id"]
        rid = ctx["requirement"]["id"]
        eid = ctx["evidence"]["id"]
        report_id = ctx["report"]["id"]
        ctx["report_info"] = validate_verification_report(ctx["report"], source_revision_id=sid)
        report_sha = ctx["report_info"]["reportSha256"]
        checker.ok(
            f"内置项目 {pid} 已自动种入（builtin=true/readOnly=true/builtinKey=self，列表首位）；"
            f"源码 {sid}=ready、需求快照 {rid}=active 且计数 TOP {EXPECTED_BUILTIN_COUNTS['top']} / HLR {EXPECTED_BUILTIN_COUNTS['high']} / "
            f"LLR {EXPECTED_BUILTIN_COUNTS['low']} / links {EXPECTED_BUILTIN_COUNTS['links']}、证据 {eid}=ready/isActive、"
            f"active 指针指向 {eid}；随包验证报告 {report_id}=passed（{ctx['report_info']['counts']['passed']}/{ctx['report_info']['counts']['total']}）"
        )

        # 5. self-reported verification report + model --------------------
        checker.step("5/12 核对自报 CI 验证报告、模型 verification.run.reportSha256 与证据/旗舰投影")
        reports_list = api.json("GET", f"/api/projects/{pid}/verification-reports").get("verificationReports")
        expect(isinstance(reports_list, list) and reports_list, "内置项目验证报告列表为空")
        listed_report = next((item for item in reports_list if isinstance(item, Mapping) and item.get("id") == report_id), None)
        expect(listed_report is not None, f"验证报告列表中缺少证据关联的 {report_id}")
        validate_verification_report(listed_report, source_revision_id=sid, report_sha256=report_sha)
        report_detail = api.json("GET", f"/api/projects/{pid}/verification-reports/{report_id}").get("verificationReport")
        report_info = validate_verification_report(report_detail, source_revision_id=sid, report_sha256=report_sha, require_cases=True)
        _s, _h, base_body = api.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/model?kind=base", expect_status=200)
        base_model = json.loads(base_body.decode("utf-8"))
        _s, _h, ext_body = api.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/model?kind=extended", expect_status=200)
        extended_model = json.loads(ext_body.decode("utf-8"))
        # ``ctx`` carries the matched public evidence row and verification report
        # projection from validate_builtin_detail (not the raw HTTP envelope).
        model_info = validate_builtin_model(base_model, extended_model, ctx, report_detail=report_detail)
        expect(model_info["reportSha256"] == report_sha, "模型 verification.run.reportSha256 与验证报告不一致")
        hosted = api.json("GET", f"/studio/{pid}/trace-model.extended.json")
        hosted_verification = _mapping(hosted.get("verification"), "旗舰托管模型 verification")
        expect(hosted_verification == extended_model.get("verification"), "旗舰托管的 active 扩展模型 verification 与证据模型不一致")
        expect(hosted.get("generatedAt") == extended_model.get("generatedAt"), "旗舰托管的 active 扩展模型 generatedAt 与证据模型不一致")
        _s, studio_headers, studio_html = api.request("GET", f"/studio/{pid}/index.html", expect_status=200)
        expect("text/html" in studio_headers.get("content-type", "").lower(), "旗舰页面 Content-Type 不是 HTML")
        expect(len(studio_html) > 10000, "旗舰页面内容异常短；app/studio/dist 可能不完整")
        checker.ok(
            f"验证报告 {report_id}：status=passed，{report_info['counts']['passed']}/{report_info['counts']['total']} 用例 passed、failed/error/skipped=0；"
            f"模型 verification.run.reportSha256={report_sha[:16]}… 与报告 junitSha256/metadataSha256/sourceDigest 一致；"
            f"summary.status=passed，mappedRequirements={len(model_info['mappedRequirements'])} 且全部 passed（无 failed/pending）；"
            "trust=self-reported-ci-artifact、signatureVerified=false（平台未验证签发者）；旗舰托管的 active 模型与证据模型一致"
        )

        # 6. coverage: implementation vs verification + audit stability ----
        checker.step("6/12 分别核对实现覆盖口径与自报验证口径，并确认只读查询不改审计/制品")
        audit_before = api.json("GET", f"/api/projects/{pid}/audit?limit=200").get("audit")
        expect(isinstance(audit_before, list) and audit_before, "内置项目审计记录为空")
        builtin_project_dir = data_dir / "projects" / pid
        files_before = tree_snapshot(builtin_project_dir)
        expect(files_before, f"未找到种入的内置项目制品目录：{builtin_project_dir}")
        coverage = api.json("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/coverage?view=all&limit=200")
        cov_info = validate_coverage(coverage, model_info)
        gaps_view = api.json("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/coverage?view=gaps&limit=10")
        expect(gaps_view.get("page", {}).get("total") == cov_info["lowLevel"]["gaps"], f"gaps 视图 total 应等于 lowLevel.gaps（{cov_info['lowLevel']['gaps']}），实际 {short(gaps_view.get('page'))}")
        for row in gaps_view.get("rows", []):
            expect(row.get("annotated") is False and row.get("hasGap") is True, f"gaps 视图混入非缺口行：{short(row.get('id'))}")
        annotated_view = api.json("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/coverage?view=annotated&limit=10")
        expect(annotated_view.get("page", {}).get("total") == cov_info["lowLevel"]["annotated"], f"annotated 视图 total 应等于 lowLevel.annotated（{cov_info['lowLevel']['annotated']}），实际 {short(annotated_view.get('page'))}")
        for row in annotated_view.get("rows", []):
            expect(row.get("annotated") is True and row.get("hasGap") is False, f"annotated 视图混入未标注行：{short(row.get('id'))}")
        coverage_again = api.json("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/coverage?view=all&limit=200")
        expect(coverage_again.get("summary") == coverage.get("summary"), "连续两次只读覆盖查询的 summary 不一致")
        audit_after_reads = api.json("GET", f"/api/projects/{pid}/audit?limit=200").get("audit")
        expect(audit_after_reads == audit_before, "只读详情/模型/覆盖查询意外新增或改动了审计记录")
        expect(tree_snapshot(builtin_project_dir) == files_before, "只读查询意外改动了内置项目制品文件")
        low = cov_info["lowLevel"]
        vinfo = cov_info["verification"]
        checker.ok(
            f"实现覆盖（仅 @satisfies 代码锚点）：总需求 {cov_info['totalRequirements']} = TOP 9 / HLR 31 / LLR 169；"
            f"LLR 已锚定 {low['annotated']}、声明缺口 {low['gaps']}、标注覆盖 {low['coveragePct']}%（{low['annotated']}/{low['total']}）；"
            "该比例不代表测试通过或验证充分。"
        )
        checker.ok(
            f"自报验证（独立投影，不计入上面 covered/gaps/coveragePct）：overallStatus=passed，"
            f"{vinfo['testCases']['passed']}/{vinfo['testCases']['total']} 用例 passed（failed/error/skipped=0），"
            f"{vinfo['passedRequirements']}/{vinfo['requirements']['total']} 条需求行 passed；"
            "逐需求 passed 仅出现在同时 linked+mapped 且映射测试全部 passed 的行；trust=self-reported-ci-artifact、signatureVerified=false；"
            "gaps/annotated 视图与实现口径一致；只读查询前后审计与内置制品未变"
        )

        # 7. review package on builtin -------------------------------------
        checker.step("7/12 下载内置项目审阅包：manifest 含 verification 统计、codeContents 清空、重复字节一致、审计不变")
        _s, pkg_headers, package = api.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/review-package", expect_status=200, timeout=120)
        expect("application/zip" in pkg_headers.get("content-type", "").lower(), f"审阅包 Content-Type 异常：{short(pkg_headers.get('content-type'))}")
        expect("attachment" in pkg_headers.get("content-disposition", "").lower(), "审阅包未声明 attachment 下载")
        pkg_info = verify_review_package(package)
        package_digest = sha256_bytes(package)
        expect(pkg_info["verification"]["reportSha256"] == report_sha, "审阅包 manifest.verification.reportSha256 与验证报告不一致")
        expect(pkg_info["requirementsByLevel"] == EXPECTED_LEVELS, f"审阅包 statistics.requirementsByLevel 应为 {EXPECTED_LEVELS}，实际 {short(pkg_info['requirementsByLevel'])}")
        _s, _h, package_again = api.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/review-package", expect_status=200, timeout=120)
        expect(sha256_bytes(package_again) == package_digest, "相同输入两次生成的审阅包字节不一致")
        audit_after_review = api.json("GET", f"/api/projects/{pid}/audit?limit=200").get("audit")
        expect(audit_after_review == audit_before, "下载审阅包意外新增或改动了审计记录")
        expect(tree_snapshot(builtin_project_dir) == files_before, "生成审阅包意外改动了内置项目制品")
        checker.ok(
            f"审阅包 {len(package)} 字节，SHA-256 {package_digest[:16]}…；{pkg_info['fileCount']} 个文件、内部 SHA256SUMS 全部一致；"
            "readOnly=true/certified=false/signed=false/approval=false/eSign=false；"
            f"manifest.verification 与 statistics.verification 一致（overallStatus=passed、trust={TRUST}、signatureVerified=false、reportSha256 同源）；"
            f"两个模型的 codeContents 均为空对象（移除 {pkg_info['codeContentFieldsRemoved']} 个字段条目）；"
            "summary.html 为离线无脚本 HTML；重复下载字节一致且未改审计/制品"
        )

        # 8. copy builtin -> independent writable project -------------------
        checker.step("8/12 将内置只读项目复制为独立可写项目（POST /api/projects/prj_builtin_self/copy → 201）")
        copied = api.json("POST", f"/api/projects/{pid}/copy", {"actor": "selfcheck"}, expect_status=201)
        clone = _mapping(copied.get("project"), "copy 响应 project")
        clone_id = clone.get("id")
        expect(isinstance(clone_id, str) and re.fullmatch(r"prj_[0-9a-f]+", clone_id) is not None, f"副本项目 ID 格式异常：{short(clone_id)}")
        expect(clone_id != pid, "副本不应复用内置项目 ID")
        expect(clone.get("builtin") is False and clone.get("readOnly") is False and clone.get("builtinKey") is None, "副本应为普通可写项目（builtin=false/readOnly=false/builtinKey=null）")
        expect(isinstance(clone.get("name"), str) and clone.get("name").strip() and clone_id != pid, "副本缺少名称")
        clone_active = clone.get("activeEvidenceId")
        expect(isinstance(clone_active, str) and clone_active.startswith("ev_") and clone_active != BUILTIN_EVIDENCE_ID, f"副本 activeEvidenceId 异常：{short(clone_active)}")
        clone_detail = api.json("GET", f"/api/projects/{clone_id}")
        clone_ctx = validate_clone_detail(
            clone_detail, clone, expected_counts=EXPECTED_BUILTIN_COUNTS,
            original_report_sha=report_sha, original_report_id=report_id,
        )
        audit_after_copy = api.json("GET", f"/api/projects/{pid}/audit?limit=200").get("audit")
        expect(audit_after_copy == audit_before, "复制内置项目意外改动了内置项目的审计记录")
        expect(tree_snapshot(builtin_project_dir) == files_before, "复制内置项目意外改动了内置项目的制品")
        expect(api.json("GET", f"/api/projects/{pid}").get("active") == detail_before.get("active"), "复制后内置项目 active 指针发生变化")
        checker.ok(
            f"复制成功：副本 {clone_id}（name={clone.get('name')!r}，builtin=false/readOnly=false/builtinKey=null），activeEvidenceId={clone_active}；"
            "副本源码/需求快照/证据/验证报告均为全新 ID 且各自落在副本私有目录，报告哈希与 passed/自报信任边界原样保留；"
            "内置项目审计、制品与 active 指针未受复制影响"
        )

        # 9. read-only enforcement on builtin ------------------------------
        checker.step("9/12 验证内置项目写 API 全部返回 403 BUILTIN_PROJECT_READONLY，且无任何副作用")
        probe_zip = base64.b64encode(b"PK\x05\x06" + b"\x00" * 18).decode("ascii")  # empty zip, structurally valid
        readonly_probes = [
            ("POST", f"/api/projects/{pid}/source-imports", {"archiveBase64": probe_zip, "archiveFilename": "selfcheck-readonly-probe.zip"}, "导入源码"),
            ("POST", f"/api/projects/{pid}/requirement-snapshots", {"label": "自检只读探测（应被拒绝）", "files": {"low": {"filename": "LLR-readonly.csv", "content": "ID,Content\r\nSELFCHECK-RO-001,probe\r\n"}}}, "导入需求快照"),
            ("POST", f"/api/projects/{pid}/evidence-builds", {}, "构建证据"),
            ("POST", f"/api/projects/{pid}/evidence-revisions/{eid}/activate", {"actor": "selfcheck"}, "激活证据"),
            ("POST", f"/api/projects/{pid}/requirement-snapshots/{rid}/activate", {"actor": "selfcheck"}, "激活需求快照"),
            ("POST", f"/api/projects/{pid}/verification-reports", {}, "导入验证报告"),
        ]
        for method, path, payload, label in readonly_probes:
            error = api.expect_error(method, path, payload, status=403, code="BUILTIN_PROJECT_READONLY")
            details = _mapping(error.get("details"), f"{label} 403 details")
            expect(details.get("projectId") == pid and details.get("builtinKey") == "self", f"{label} 的 403 details 应为 {{projectId:{pid},builtinKey:self}}，实际 {short(details)}")
            expect("只读" in str(error.get("message", "")), f"{label} 的 403 消息应说明只读：{short(error.get('message'))}")
        detail_after_probes = api.json("GET", f"/api/projects/{pid}")
        expect(detail_after_probes.get("project") == detail_before.get("project"), "只读拒绝后内置项目元数据发生变化")
        expect(detail_after_probes.get("active") == detail_before.get("active"), "只读拒绝后内置项目 active 指针发生变化")
        for key in ("sourceRevisions", "requirementSnapshots", "evidenceRevisions", "verificationReports"):
            expect(detail_after_probes.get(key) == detail_before.get(key), f"只读拒绝后内置项目 {key} 发生变化")
        expect(api.json("GET", f"/api/projects/{pid}/audit?limit=200").get("audit") == audit_before, "被拒绝的写请求意外新增或改动了审计记录")
        expect(tree_snapshot(builtin_project_dir) == files_before, "被拒绝的写请求意外改动了内置项目制品")
        checker.ok("6 个写路径全部返回 HTTP 403 + code=BUILTIN_PROJECT_READONLY + details={projectId:prj_builtin_self,builtinKey:self}；无新审计、无制品改动、项目详情与 active 指针不变")

        # 10. writable clone -----------------------------------------------
        checker.step("10/12 在副本上正常写入新需求快照并确认不影响内置项目")
        new_snap = api.json("POST", f"/api/projects/{clone_id}/requirement-snapshots", {
            "label": "自检副本追加需求（简化两列 ID,Content）",
            "files": {"low": {"filename": "LLR-selfcheck-clone.csv", "content": "ID,Content\r\nSELFCHECK-CLONE-001,副本可写探测\r\nSELFCHECK-CLONE-002,副本第二行\r\n"}},
        }, expect_status=201).get("requirementSnapshot")
        new_snap = _mapping(new_snap, "副本新增 requirementSnapshot")
        new_snap_id = new_snap.get("id")
        expect(isinstance(new_snap_id, str) and new_snap_id.startswith("req_") and new_snap_id != clone_ctx["requirement"]["id"], f"副本新增需求快照 ID 异常：{short(new_snap_id)}")
        expect(new_snap.get("counts") == {"top": 0, "high": 0, "low": 2, "links": 0}, f"副本新增简化需求快照计数不符：{short(new_snap.get('counts'))}")
        expect(new_snap.get("status") == "staged", f"副本新增需求快照初始状态应为 staged，实际 {short(new_snap.get('status'))}")
        clone_after_write = api.json("GET", f"/api/projects/{clone_id}")
        snapshot_ids = [item.get("id") for item in clone_after_write.get("requirementSnapshots", []) if isinstance(item, Mapping)]
        expect(new_snap_id in snapshot_ids, "副本新增需求快照未出现在副本详情中")
        expect(len(snapshot_ids) == len(clone_detail.get("requirementSnapshots", [])) + 1, f"副本需求快照数量应增加 1，实际 {len(clone_detail.get('requirementSnapshots', []))} → {len(snapshot_ids)}")
        expect(clone_after_write.get("active", {}).get("evidenceRevisionId") == clone_active, "副本写入需求快照后 active 证据指针被意外改变")
        expect(api.json("GET", f"/api/projects/{pid}/audit?limit=200").get("audit") == audit_before, "副本写入意外改动了内置项目审计")
        expect(tree_snapshot(builtin_project_dir) == files_before, "副本写入意外改动了内置项目制品")
        checker.ok(f"副本 {clone_id} 成功写入新需求快照 {new_snap_id}（staged，TOP 0 / HLR 0 / LLR 2 / links 0），副本详情已包含且 active 证据仍为 {clone_active}；内置项目审计与制品未变")

        # 11. review package on clone --------------------------------------
        checker.step("11/12 副本审阅包仍含 verification 统计、可重复生成且不新增副本审计")
        clone_audit_before = api.json("GET", f"/api/projects/{clone_id}/audit?limit=200").get("audit")
        expect(isinstance(clone_audit_before, list) and clone_audit_before, "副本审计记录为空")
        clone_eid = clone_ctx["evidence"]["id"]
        _s, _h, clone_pkg = api.request("GET", f"/api/projects/{clone_id}/evidence-revisions/{clone_eid}/review-package", expect_status=200, timeout=120)
        clone_pkg_info = verify_review_package(clone_pkg)
        expect(clone_pkg_info["verification"]["reportSha256"] == report_sha, "副本审阅包 verification.reportSha256 与原件不一致")
        expect(clone_pkg_info["verification"]["overallStatus"] == "passed", "副本审阅包 verification.overallStatus 应为 passed")
        expect(clone_pkg_info["verification"]["trust"] == TRUST and clone_pkg_info["verification"]["signatureVerified"] is False, "副本审阅包 trust 字段应保持自报、未验证签发者")
        _s, _h, clone_pkg_again = api.request("GET", f"/api/projects/{clone_id}/evidence-revisions/{clone_eid}/review-package", expect_status=200, timeout=120)
        expect(sha256_bytes(clone_pkg_again) == sha256_bytes(clone_pkg), "副本审阅包重复生成的字节不一致")
        expect(api.json("GET", f"/api/projects/{clone_id}/audit?limit=200").get("audit") == clone_audit_before, "副本审阅包生成意外新增或改动了副本审计")
        checker.ok(
            f"副本审阅包 {len(clone_pkg)} 字节：manifest.verification/statistics.verification 保留 overallStatus=passed、"
            f"reportSha256={report_sha[:16]}…、trust={TRUST}、signatureVerified=false；codeContents 清空；两次字节一致，副本审计未变"
        )

        # 12. restart persistence ------------------------------------------
        checker.step("12/12 停止并用同一数据目录重启：内置项目、副本、active 指针、只读规则与验证口径保持")
        stop_message = launcher.stop_launcher()
        expect("退出码 0" in stop_message, "首次启动的实例未能正常收尾：" + stop_message)
        launcher = RunningLauncher(work, data_dir, "second").start()
        api2 = Api(launcher.base_url)
        health2 = api2.json("GET", "/api/health")
        expect(health2.get("status") == "ok" and health2.get("service") == "traceweave-platform", f"重启后健康检查失败：{short(health2)}")
        listed2 = api2.json("GET", "/api/projects").get("projects")
        expect(isinstance(listed2, list), "重启后 GET /api/projects 响应异常")
        ids2 = [item.get("id") for item in listed2 if isinstance(item, Mapping)]
        expect(ids2 and ids2[0] == BUILTIN_PROJECT_ID, f"重启后内置项目应仍在列表首位，实际：{short(ids2)}")
        expect(clone_id in ids2, f"重启后副本项目 {clone_id} 丢失；列表：{short(ids2)}")
        builtin_after_restart = next(item for item in listed2 if item.get("id") == BUILTIN_PROJECT_ID)
        validate_builtin_summary(builtin_after_restart)
        detail2 = api2.json("GET", f"/api/projects/{pid}")
        ctx2 = validate_builtin_detail(detail2)
        expect(detail2.get("project") == detail_before.get("project"), "重启后内置项目元数据发生变化")
        expect(detail2.get("active") == detail_before.get("active"), "重启后内置项目 active 指针发生变化")
        for key in ("sourceRevisions", "requirementSnapshots", "evidenceRevisions", "verificationReports"):
            expect(detail2.get(key) == detail_before.get(key), f"重启后内置项目 {key} 发生变化")
        expect(api2.json("GET", f"/api/projects/{pid}/audit?limit=200").get("audit") == audit_before, "重启后内置项目审计记录发生变化（同 seed 应幂等，不重复种入）")
        expect(tree_snapshot(builtin_project_dir) == files_before, "重启后内置项目制品文件发生变化")
        # Restart verification projections still identical.
        cov2 = api2.json("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/coverage?view=all&limit=200")
        cov2_info = validate_coverage(cov2, model_info)
        expect(cov2_info["lowLevel"] == cov_info["lowLevel"], f"重启后实现覆盖口径变化：{short(cov2_info['lowLevel'])}")
        expect(cov2["summary"].get("verification") == coverage["summary"].get("verification"), "重启后验证口径 overview 发生变化")
        # Builtin remains read-only after restart.
        error2 = api2.expect_error("POST", f"/api/projects/{pid}/evidence-builds", {}, status=403, code="BUILTIN_PROJECT_READONLY")
        details2 = _mapping(error2.get("details"), "重启后只读拒绝 details")
        expect(details2.get("projectId") == pid and details2.get("builtinKey") == "self", "重启后只读拒绝 details 不符")
        expect(api2.json("GET", f"/api/projects/{pid}/audit?limit=200").get("audit") == audit_before, "重启后的只读拒绝探测意外改动了内置项目审计")
        # Clone persists its earlier write and remains writable after restart.
        clone2 = api2.json("GET", f"/api/projects/{clone_id}")
        expect(clone2.get("project", {}).get("readOnly") is False and clone2.get("project", {}).get("builtin") is False, "重启后副本应仍为普通可写项目")
        clone2_snap_ids = [item.get("id") for item in clone2.get("requirementSnapshots", []) if isinstance(item, Mapping)]
        expect(new_snap_id in clone2_snap_ids, "重启后副本之前写入的需求快照丢失")
        expect(clone2.get("active", {}).get("evidenceRevisionId") == clone_active, "重启后副本 active 证据指针发生变化")
        new_snap2 = api2.json("POST", f"/api/projects/{clone_id}/requirement-snapshots", {
            "label": "重启后副本仍可写",
            "files": {"low": {"filename": "LLR-selfcheck-restart.csv", "content": "ID,Content\r\nSELFCHECK-RESTART-001,重启后写入\r\n"}},
        }, expect_status=201).get("requirementSnapshot")
        new_snap2 = _mapping(new_snap2, "重启后副本写入的 requirementSnapshot")
        expect(new_snap2.get("counts") == {"top": 0, "high": 0, "low": 1, "links": 0}, f"重启后副本写入计数不符：{short(new_snap2.get('counts'))}")
        expect(new_snap2.get("id") not in (new_snap_id, clone_ctx["requirement"]["id"]), "重启后副本新增需求快照 ID 未使用新 ID")
        stop_message2 = launcher.stop_launcher()
        launcher = None
        expect("退出码 0" in stop_message2, "重启实例未能正常收尾：" + stop_message2)
        checker.ok(
            "同一数据目录重启后：内置项目仍为列表首位且只读（写 API 仍 403 BUILTIN_PROJECT_READONLY），"
            "其源码/需求/证据/报告/active/审计/制品与重启前一致，覆盖与验证口径不变且未重复种入；"
            f"副本 {clone_id} 仍在，之前写入的需求快照 {new_snap_id} 保留、active 仍为 {clone_active}，并可继续写入 {new_snap2.get('id')}；服务正常关闭"
        )

        passed_all = True
    finally:
        if launcher is not None:
            try:
                launcher.stop_launcher()
            except Exception:
                pass
        if passed_all:
            shutil.rmtree(work, ignore_errors=True)
        else:
            checker.say(f"        失败现场（日志与临时数据）保留在：{work}")


def validate_clone_detail(
    detail: Any,
    clone: Mapping[str, Any],
    *,
    expected_counts: Dict[str, int],
    original_report_sha: str,
    original_report_id: str,
) -> Dict[str, Any]:
    """Validate the writable deep copy of the builtin baseline."""

    body = _mapping(detail, "副本详情")
    project = _mapping(body.get("project"), "副本 project")
    clone_id = clone.get("id")
    expect(project.get("id") == clone_id, f"副本详情项目 id 应为 {clone_id}")
    expect(project.get("builtin") is False and project.get("readOnly") is False and project.get("builtinKey") is None, "副本应为普通可写项目")
    expect(project.get("name") == clone.get("name"), "副本详情名称与 copy 响应不一致")
    clone_active = clone.get("activeEvidenceId")
    active = _mapping(body.get("active"), "副本 active")
    expect(active.get("evidenceRevisionId") == clone_active, "副本 active.evidenceRevisionId 应等于 copy 响应的 activeEvidenceId")
    sources = body.get("sourceRevisions")
    expect(isinstance(sources, list) and sources, "副本源码版本列表为空")
    src = _mapping(sources[0], "副本 sourceRevisions[0]")
    expect(src.get("id") != BUILTIN_SOURCE_ID and isinstance(src.get("id"), str) and src.get("id"), "副本源码版本应使用全新 ID")
    expect(src.get("status") == "ready", f"副本源码版本应 ready，实际 {short(src.get('status'))}")
    expect(active.get("sourceRevisionId") == src.get("id"), "副本 active.sourceRevisionId 应指向副本源码版本")

    reqs = body.get("requirementSnapshots")
    expect(isinstance(reqs, list) and reqs, "副本需求快照列表为空")
    req_id = active.get("requirementSnapshotId")
    req = next((item for item in reqs if isinstance(item, Mapping) and item.get("id") == req_id), None)
    expect(req is not None, f"副本 active 需求快照 {short(req_id)} 未出现在 requirementSnapshots 中")
    assert isinstance(req, Mapping)
    expect(req.get("id") != BUILTIN_REQUIREMENT_ID and req.get("status") == "active", "副本需求快照应使用全新 ID 且为 active")
    expect(req.get("counts") == expected_counts, f"副本需求快照 counts 应保持 {expected_counts}，实际 {short(req.get('counts'))}")
    roles = {item.get("role") for item in req.get("files", []) if isinstance(item, Mapping)}
    expect(roles == set(expected_counts), f"副本需求快照应含四角色文件，实际 {short(sorted(str(item) for item in roles))}")

    evs = body.get("evidenceRevisions")
    expect(isinstance(evs, list) and evs, "副本证据版本列表为空")
    ev = next((item for item in evs if isinstance(item, Mapping) and item.get("id") == clone_active), None)
    expect(ev is not None, "副本 active 证据版本未出现在 evidenceRevisions 中")
    assert isinstance(ev, Mapping)
    expect(ev.get("id") != BUILTIN_EVIDENCE_ID and ev.get("status") == "ready" and ev.get("isActive") is True, "副本证据版本应使用全新 ID、ready 且 isActive")
    expect(ev.get("sourceRevisionId") == src.get("id") and ev.get("requirementSnapshotId") == req.get("id"), "副本证据版本应指向副本自有源码/需求快照")
    report_id = ev.get("verificationReportId")
    expect(isinstance(report_id, str) and report_id.startswith("ver_"), "副本证据应关联复制出的验证报告")
    reports = body.get("verificationReports")
    expect(isinstance(reports, list) and reports, "副本验证报告列表为空")
    report = next((item for item in reports if isinstance(item, Mapping) and item.get("id") == report_id), None)
    expect(report is not None, f"副本关联的验证报告 {short(report_id)} 未出现")
    assert isinstance(report, Mapping)
    expect(report_id != original_report_id, "副本验证报告应使用全新 ID，不能复用原件报告 ID")
    expect(report.get("projectId") == clone_id, "副本验证报告 projectId 应为副本项目 ID")
    rep_info = validate_verification_report(report, source_revision_id=src.get("id"), report_sha256=original_report_sha)
    expect(rep_info["reportSha256"] == original_report_sha, "副本验证报告 reportSha256 应与原件一致")
    # Read-only trust status still holds even though the copy is writable.
    expect(report.get("trust") == TRUST and report.get("signatureVerified") is False, "副本验证报告的信任边界字段应保持自报、未验证签发者")
    # Audit: a fresh copy has only its own copy audit, actor passed through.
    audit = body.get("audit")
    expect(isinstance(audit, list) and len(audit) == 1 and audit[0].get("action") == "project_copied", f"新副本审计应只有 project_copied，实际：{short(audit)}")
    expect(audit[0].get("actor") == "selfcheck", f"副本审计 actor 应为 selfcheck，实际 {short(audit[0].get('actor'))}")
    return {"project": project, "source": src, "requirement": req, "evidence": ev, "report": report, "report_info": rep_info}


def main() -> int:
    """Entry point of the packaged r8 selfcheck (bundled read-only self baseline).

    @satisfies TW-LLR-134
    @satisfies TW-LLR-135
    """

    started = datetime.now(timezone.utc)
    checker = Checker()
    checker.say("TraceWeave 内网试用包 r8 · 一键自检（内置只读自管理基线）")
    checker.say("边界：本自检只证明包内默认自管理项目可种入/只读/复制、审阅包脱敏确定且自报 CI 工件内部一致；")
    checker.say("      不验证 CI 工件签发者身份，不证明需求正确、验证充分、认证、签批或适航符合。")
    checker.say(f"时间（UTC）：{started.strftime('%Y-%m-%dT%H:%M:%SZ')}")
    checker.say(f"解压目录：{ROOT}")
    failure: Optional[BaseException] = None
    try:
        run_checks(checker)
    except SelfCheckFailure as exc:
        failure = exc
        checker.say("")
        checker.say(f"[失败] {exc}")
    except Exception as exc:  # keep a useful report even for unexpected errors
        failure = exc
        checker.say("")
        checker.say(f"[异常] {type(exc).__name__}: {exc}")
        checker.lines.extend(traceback.format_exc().splitlines())
    finished = datetime.now(timezone.utc)
    elapsed = (finished - started).total_seconds()
    checker.say("")
    if failure is None:
        checker.say(f"SELF-CHECK PASS — {checker.passed} 项检查全部通过，用时 {elapsed:.1f} 秒。")
    else:
        checker.say(f"SELF-CHECK FAIL — 已通过 {checker.passed} 项；用时 {elapsed:.1f} 秒。请把本报告和失败现场一起带回复核。")
    checker.say("提醒：自报 CI 验证结果不能替代独立验证；本自检结果不代表真实项目通过，也不构成认证、签批或适航符合性。")
    report_name = f"selfcheck-{started.strftime('%Y%m%d-%H%M%S')}.txt"
    try:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        report_path = REPORT_DIR / report_name
        report_path.write_text("\n".join(checker.lines) + "\n", encoding="utf-8")
        print(f"\n报告已保存：{report_path}", flush=True)
        print("该报告在解压目录的 selfcheck-reports 文件夹中；可带回开发侧复核。", flush=True)
    except OSError as exc:
        print(f"\n警告：无法写入自检报告文件（{exc}）；屏幕输出仍完整。", flush=True)
    return 0 if failure is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
