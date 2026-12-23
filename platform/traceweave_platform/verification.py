"""Pure parsing / validation for self-reported CI verification artifacts.

Trust boundary
--------------
A verification report is a *self-reported CI artifact*: the caller supplies a
JUnit XML document plus a metadata JSON document.  The platform verifies the
artifact's internal consistency (format, bounded sizes, SHA-256 of the JUnit
bytes, source digest matching the selected source snapshot) but it cannot and
does not verify who produced the artifact.  Every public projection therefore
carries ``trust="self-reported-ci-artifact"`` and ``signatureVerified=false``.

This module is deliberately free of filesystem/database writes except for the
read-only snapshot digest adapter, so it can be unit tested in isolation.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from .errors import PlatformError, ValidationError

VERIFICATION_RUN_SCHEMA = "traceweave.verification-run/v1"
VERIFICATION_METADATA_SCHEMA = "traceweave.ci-verification-metadata/v1"
TRUST = "self-reported-ci-artifact"
TRUST_STATEMENT = (
    "CI 验证工件由导入方自报（self-reported-ci-artifact）；平台仅校验格式、"
    "哈希一致性与源码快照摘要匹配，未验证工件来源、签名或 CI 运行真实性。"
)

#: Hard defaults (also mirrored in ``config.Limits`` so deployments can tune).
MAX_JUNIT_BYTES = 8 * 1024 * 1024
MAX_CASES = 20000
MAX_METADATA_BYTES = 256 * 1024
MAX_SUITE_DEPTH = 4
MAX_ELEMENTS = 1_000_000
MAX_NAME_LEN = 512
MAX_CLASSNAME_LEN = 768
MAX_SUITE_NAME_LEN = 200
MAX_MESSAGE_LEN = 400
MAX_STORED_JUNIT_FILENAME = 255

SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
SOURCE_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?$")
REPOSITORY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
PRODUCER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
WORKFLOW_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
REF_RE = re.compile(r"^refs/[A-Za-z0-9._/-]{1,250}$")
PYTHON_VERSION_RE = re.compile(r"^[0-9][0-9A-Za-z._+-]{0,31}$")
RUNNER_OS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._()/-]{0,63}$")
JOB_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._:/()\[\],+-]{0,159}$")
RUN_NUMBER_RE = re.compile(r"^[0-9]{1,32}$")
GENERATED_AT_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:\d{2})$"
)

_DTD_MARKUP_RE = re.compile(r"<!\s*(DOCTYPE|ENTITY|ELEMENT|ATTLIST|NOTATION)\b", re.IGNORECASE)
_XML_DECL_RE = re.compile(r"^\s*<\?xml\s+([^?]*?)\?>", re.IGNORECASE)
_ENCODING_ATTR_RE = re.compile(r"""encoding\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_OTHER_ESCAPE_RE = re.compile(r"\x1b[@-_]")
# Local absolute paths are redacted from free-form failure messages.
_POSIX_HOME_PATH_RE = re.compile(r"/(?:home|Users|root)/[^\s\"'<>:,;)\]]+")
_WINDOWS_USER_PATH_RE = re.compile(r"[A-Za-z]:\\Users\\[^\s\"'<>:,;)\]]+", re.IGNORECASE)
_WINDOWS_ABS_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s\"'<>:,;)\]]+")
_FILE_URI_RE = re.compile(r"file://[^\s\"'<>]+", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"\s+")

_CONTROL_TRANSLATION = {code: " " for code in list(range(0, 9)) + list(range(11, 32)) + [127]}


class VerificationError(PlatformError):
    """Structured verification-artifact failure (stable codes for clients)."""

    status = 422
    code = "VERIFICATION_INVALID"


def _verr(
    code: str,
    message: str,
    *,
    status: int = 422,
    details: Optional[Mapping[str, Any]] = None,
) -> None:
    raise VerificationError(message, code=code, status=status, details=details)


# ---------------------------------------------------------------------------
# Small validation helpers
# ---------------------------------------------------------------------------


def _has_forbidden_text_chars(value: str) -> bool:
    for ch in value:
        if ord(ch) < 32 or ord(ch) == 127:
            return True
        if unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zl", "Zp"):
            return True
    return False


def _field_str(
    container: Mapping[str, Any],
    key: str,
    *,
    label: Optional[str] = None,
    min_len: int = 1,
    max_len: int = 200,
    pattern: Optional[re.Pattern[str]] = None,
) -> str:
    name = label or key
    value = container.get(key)
    if not isinstance(value, str):
        _verr("VERIFICATION_METADATA_INVALID", f"metadata.{name} 必须是字符串", details={"field": name})
    if value != value.strip():
        _verr("VERIFICATION_METADATA_INVALID", f"metadata.{name} 不能包含首尾空白", details={"field": name})
    if not (min_len <= len(value) <= max_len):
        _verr(
            "VERIFICATION_METADATA_INVALID",
            f"metadata.{name} 长度必须在 {min_len}–{max_len} 之间",
            details={"field": name, "minLength": min_len, "maxLength": max_len},
        )
    if _has_forbidden_text_chars(value):
        _verr("VERIFICATION_METADATA_INVALID", f"metadata.{name} 不能包含控制字符或方向控制符", details={"field": name})
    if pattern is not None and pattern.fullmatch(value) is None:
        _verr("VERIFICATION_METADATA_INVALID", f"metadata.{name} 格式不合法", details={"field": name})
    return value


def _run_number(container: Mapping[str, Any], key: str, label: str) -> str:
    value = container.get(key)
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        _verr("VERIFICATION_METADATA_INVALID", f"metadata.{label} 必须是数字字符串或整数", details={"field": label})
    text = str(value)
    if RUN_NUMBER_RE.fullmatch(text) is None or int(text) <= 0:
        _verr("VERIFICATION_METADATA_INVALID", f"metadata.{label} 必须是正整数字符串", details={"field": label})
    return text


def parse_generated_at(value: Any) -> str:
    """Validate an ISO-8601 UTC timestamp (``Z`` or ``+00:00``)."""

    if not isinstance(value, str):
        _verr("VERIFICATION_METADATA_INVALID", "metadata.generatedAt 必须是 ISO-8601 UTC 字符串", details={"field": "generatedAt"})
    if value != value.strip() or len(value) > 40:
        _verr("VERIFICATION_METADATA_INVALID", "metadata.generatedAt 格式不合法", details={"field": "generatedAt"})
    match = GENERATED_AT_RE.fullmatch(value)
    if match is None:
        _verr("VERIFICATION_METADATA_INVALID", "metadata.generatedAt 必须是带时区的 ISO-8601 UTC 时间", details={"field": "generatedAt"})
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _verr("VERIFICATION_METADATA_INVALID", "metadata.generatedAt 不是有效日期时间", details={"field": "generatedAt"})
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        _verr("VERIFICATION_METADATA_INVALID", "metadata.generatedAt 必须是 UTC 时间（Z 或 +00:00）", details={"field": "generatedAt"})
    return value


def _json_canonical_bytes(value: Any) -> bytes:
    try:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        return text.encode("utf-8")
    except (TypeError, ValueError, RecursionError, UnicodeEncodeError):
        raise ValidationError("metadata 必须是可编码为 UTF-8 JSON 的对象") from None


# ---------------------------------------------------------------------------
# Metadata validation
# ---------------------------------------------------------------------------


def validate_metadata(
    metadata: Any,
    junit_sha256: str,
    *,
    max_metadata_bytes: int = MAX_METADATA_BYTES,
) -> tuple[dict[str, Any], bytes]:
    """Validate metadata against the JUnit artifact hash.

    Returns ``(stored_metadata, canonical_metadata_bytes)``.  Only the
    whitelisted core fields are normalized; unknown top-level extension keys
    are preserved verbatim inside the bounded canonical JSON object.
    """

    if not isinstance(metadata, Mapping):
        raise ValidationError("metadata 必须是 JSON 对象")
    raw = dict(metadata)
    canonical_probe = _json_canonical_bytes(raw)
    if len(canonical_probe) > max_metadata_bytes:
        _verr(
            "VERIFICATION_METADATA_TOO_LARGE",
            f"metadata 超过大小上限（最多 {max_metadata_bytes} 字节）",
            status=413,
            details={"limit": max_metadata_bytes},
        )
    schema_version = raw.get("schemaVersion")
    if not isinstance(schema_version, str) or schema_version != VERIFICATION_METADATA_SCHEMA:
        _verr(
            "VERIFICATION_METADATA_INVALID",
            f"metadata.schemaVersion 必须为 {VERIFICATION_METADATA_SCHEMA}",
            details={"field": "schemaVersion"},
        )
    repository = _field_str(raw, "repository", max_len=200, pattern=REPOSITORY_RE)
    commit_raw = _field_str(raw, "commit", max_len=64, pattern=COMMIT_RE)
    commit = commit_raw.lower()
    ref = _field_str(raw, "ref", max_len=256, pattern=REF_RE)
    if ".." in ref.split("/"):
        _verr("VERIFICATION_METADATA_INVALID", "metadata.ref 格式不合法", details={"field": "ref"})
    workflow = _field_str(raw, "workflow", max_len=128, pattern=WORKFLOW_RE)
    run_id = _run_number(raw, "runId", "runId")
    run_attempt = _run_number(raw, "runAttempt", "runAttempt")
    job = _field_str(raw, "job", max_len=160, pattern=JOB_RE)
    producer = _field_str(raw, "producer", max_len=64, pattern=PRODUCER_RE)
    generated_at = parse_generated_at(raw.get("generatedAt"))
    runner_os = _field_str(raw, "runnerOs", max_len=64, pattern=RUNNER_OS_RE)
    python_version = _field_str(raw, "pythonVersion", max_len=32, pattern=PYTHON_VERSION_RE)
    source_digest = _field_str(raw, "sourceDigest", max_len=71, pattern=SOURCE_DIGEST_RE)
    junit_raw = raw.get("junit")
    if not isinstance(junit_raw, Mapping):
        _verr("VERIFICATION_METADATA_INVALID", "metadata.junit 必须是包含 filename 与 sha256 的对象", details={"field": "junit"})
    filename = _field_str(junit_raw, "filename", label="junit.filename", max_len=MAX_STORED_JUNIT_FILENAME)
    if filename in (".", "..") or "/" in filename or "\\" in filename or not filename.lower().endswith(".xml"):
        _verr("VERIFICATION_METADATA_INVALID", "metadata.junit.filename 必须是不含路径的 .xml 文件名", details={"field": "junit.filename"})
    declared_sha = _field_str(junit_raw, "sha256", label="junit.sha256", max_len=64, pattern=SHA256_HEX_RE)
    if declared_sha != junit_sha256:
        _verr(
            "VERIFICATION_JUNIT_HASH_MISMATCH",
            "metadata.junit.sha256 与实际 JUnit XML 字节的 SHA-256 不一致",
            details={"declaredSha256": declared_sha, "actualSha256": junit_sha256},
        )
    stored = dict(raw)
    stored.update(
        {
            "schemaVersion": VERIFICATION_METADATA_SCHEMA,
            "repository": repository,
            "commit": commit,
            "ref": ref,
            "workflow": workflow,
            "runId": run_id,
            "runAttempt": run_attempt,
            "job": job,
            "producer": producer,
            "generatedAt": generated_at,
            "runnerOs": runner_os,
            "pythonVersion": python_version,
            "sourceDigest": source_digest,
            "junit": {"filename": filename, "sha256": declared_sha},
        }
    )
    canonical = _json_canonical_bytes(stored)
    if len(canonical) > max_metadata_bytes:
        _verr(
            "VERIFICATION_METADATA_TOO_LARGE",
            f"metadata 超过大小上限（最多 {max_metadata_bytes} 字节）",
            status=413,
            details={"limit": max_metadata_bytes},
        )
    return stored, canonical


# ---------------------------------------------------------------------------
# JUnit parsing
# ---------------------------------------------------------------------------


def sanitize_message(value: Any, *, limit: int = MAX_MESSAGE_LEN) -> str:
    """Bound and de-identify free-form failure/skip text.

    Raw stdout/stderr is never stored; only the bounded failure ``message``
    attribute/text is kept, with ANSI escapes, control characters and local
    absolute paths removed.
    """

    if not isinstance(value, str) or not value:
        return ""
    text = _ANSI_RE.sub("", value)
    text = _OTHER_ESCAPE_RE.sub("", text)
    text = _FILE_URI_RE.sub("<path>", text)
    text = _WINDOWS_USER_PATH_RE.sub("<path>", text)
    text = _WINDOWS_ABS_PATH_RE.sub("<path>", text)
    text = _POSIX_HOME_PATH_RE.sub("<path>", text)
    text = text.translate(_CONTROL_TRANSLATION)
    # Strip remaining format/control characters (bidi overrides, zero-width…).
    text = "".join(
        " " if (ord(ch) == 127 or unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zl", "Zp")) else ch
        for ch in text
    )
    text = _WHITESPACE_RE.sub(" ", text).strip()
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def _local_tag(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _attr_text(element: ET.Element, name: str, *, max_len: int) -> Optional[str]:
    value = element.attrib.get(name)
    if value is None:
        return None
    return value[: max_len + 1] if isinstance(value, str) else None


def _duration(raw: Any) -> Optional[float]:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text or len(text) > 32:
        return None
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return round(value, 6)


def parse_junit_xml(
    junit_bytes: bytes,
    *,
    max_junit_bytes: int = MAX_JUNIT_BYTES,
    max_cases: int = MAX_CASES,
    max_suite_depth: int = MAX_SUITE_DEPTH,
) -> list[dict[str, Any]]:
    """Parse bounded Python pytest/unittest JUnit XML into normalized cases.

    Raises :class:`VerificationError` with stable codes for oversized input,
    malformed XML, forbidden DTD/entity/PI markup, invalid testcase shapes and
    duplicate ``testId`` values.  Duplicates are never silently merged.
    """

    if not isinstance(junit_bytes, (bytes, bytearray)):
        raise ValidationError("junitXml 必须是字符串")
    data = bytes(junit_bytes)
    if not data:
        _verr("VERIFICATION_JUNIT_INVALID", "JUnit XML 不能为空", details={"reason": "empty"})
    if len(data) > max_junit_bytes:
        _verr(
            "VERIFICATION_JUNIT_TOO_LARGE",
            f"JUnit XML 超过大小上限（最多 {max_junit_bytes} 字节）",
            status=413,
            details={"limit": max_junit_bytes, "actualBytes": len(data)},
        )
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        _verr("VERIFICATION_JUNIT_INVALID", "JUnit XML 必须是 UTF-8 编码", details={"reason": "invalid_utf8"})
    declaration = _XML_DECL_RE.match(text)
    if declaration is not None:
        body = declaration.group(1)
        encoding_match = _ENCODING_ATTR_RE.search(body)
        if encoding_match is not None and encoding_match.group(1).strip().lower() not in ("utf-8", "utf8"):
            _verr("VERIFICATION_JUNIT_INVALID", "JUnit XML 仅支持 UTF-8 编码声明", details={"reason": "unsupported_encoding"})
        text = text[declaration.end():]
    # Markup safety checks work on a copy with comments and CDATA removed, so
    # literal text such as "<!DOCTYPE" inside a failure message or CDATA is
    # treated as data, never as markup.  Real DTD/ENTITY declarations and
    # processing instructions outside comments/CDATA are rejected before the
    # parser runs (defence in depth alongside expat's own entity handling).
    scan_text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    scan_text = re.sub(r"<!\[CDATA\[.*?\]\]>", "", scan_text, flags=re.DOTALL)
    if _DTD_MARKUP_RE.search(scan_text):
        _verr(
            "VERIFICATION_JUNIT_INVALID",
            "JUnit XML 不允许包含 DOCTYPE、ENTITY 或其他 DTD 声明",
            details={"reason": "dtd_or_entity_forbidden"},
        )
    if "<?" in scan_text:
        _verr("VERIFICATION_JUNIT_INVALID", "JUnit XML 不允许处理指令", details={"reason": "processing_instruction_forbidden"})
    for _match in re.finditer(r"<!(?!--|\[CDATA\[)", scan_text):
        _verr("VERIFICATION_JUNIT_INVALID", "JUnit XML 不允许 DTD 或标记声明", details={"reason": "markup_declaration_forbidden"})
    if scan_text.count("<") > MAX_ELEMENTS:
        _verr("VERIFICATION_JUNIT_INVALID", "JUnit XML 元素数量超过上限", details={"reason": "too_many_elements"})
    if not text.strip():
        _verr("VERIFICATION_JUNIT_INVALID", "JUnit XML 不能为空", details={"reason": "empty"})
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        position = getattr(exc, "position", None)
        details: dict[str, Any] = {"reason": "malformed_xml"}
        if isinstance(position, tuple) and len(position) == 2:
            details["line"], details["column"] = int(position[0]), int(position[1])
        _verr("VERIFICATION_JUNIT_INVALID", "JUnit XML 不是格式良好的 XML", details=details)
    except (ValueError, RecursionError, MemoryError):
        _verr("VERIFICATION_JUNIT_INVALID", "JUnit XML 无法解析", details={"reason": "unparseable"})

    root_tag = _local_tag(root.tag)
    if root_tag not in ("testsuites", "testsuite"):
        _verr(
            "VERIFICATION_JUNIT_INVALID",
            "JUnit XML 根元素必须是 testsuites 或 testsuite",
            details={"reason": "unexpected_root", "root": root_tag[:32]},
        )

    cases: list[dict[str, Any]] = []
    seen: set[str] = set()

    def emit(testcase: ET.Element, suite_path: list[str]) -> None:
        raw_name = testcase.attrib.get("name")
        raw_classname = testcase.attrib.get("classname")
        if not isinstance(raw_name, str) or not raw_name.strip():
            _verr("VERIFICATION_JUNIT_INVALID", "testcase 缺少非空 name 属性", details={"reason": "testcase_missing_name"})
        if not isinstance(raw_classname, str) or not raw_classname.strip():
            _verr(
                "VERIFICATION_JUNIT_INVALID",
                "testcase 缺少非空 classname 属性",
                details={"reason": "testcase_missing_classname"},
            )
        name = raw_name.strip()
        classname = raw_classname.strip()
        if len(name) > MAX_NAME_LEN:
            _verr("VERIFICATION_JUNIT_INVALID", f"testcase name 超过 {MAX_NAME_LEN} 字符", details={"reason": "name_too_long"})
        if len(classname) > MAX_CLASSNAME_LEN:
            _verr(
                "VERIFICATION_JUNIT_INVALID",
                f"testcase classname 超过 {MAX_CLASSNAME_LEN} 字符",
                details={"reason": "classname_too_long"},
            )
        if _has_forbidden_text_chars(name) or _has_forbidden_text_chars(classname):
            _verr("VERIFICATION_JUNIT_INVALID", "testcase name/classname 不能包含控制字符", details={"reason": "testcase_control_char"})
        # classname must identify a repo-relative test location (never an
        # absolute path, drive path or traversal segment).
        if (
            classname.startswith(("/", "\\"))
            or "\\" in classname
            or re.match(r"^[A-Za-z]:", classname) is not None
            or ".." in classname.split("/")
            or classname.startswith("~")
        ):
            _verr(
                "VERIFICATION_JUNIT_INVALID",
                "testcase classname 必须是仓库相对路径（不得是绝对路径或包含 ..）",
                details={"reason": "classname_not_relative"},
            )
        test_id = f"{classname}::{name}"
        if test_id in seen:
            _verr(
                "VERIFICATION_DUPLICATE_TEST_ID",
                "JUnit XML 中存在重复的 testId（不会静默合并）",
                details={"testId": test_id[:300]},
            )
        if len(cases) + 1 > max_cases:
            _verr(
                "VERIFICATION_TOO_MANY_CASES",
                f"JUnit 用例数超过上限（最多 {max_cases} 个）",
                status=413,
                details={"limit": max_cases},
            )
        # Aggregate every failure/error child (pytest subTest failures become
        # multiple children of one testcase).  ``error`` is more severe than
        # ``failure`` when both appear; a skipped child never masks a failure.
        failure_error_children: list[ET.Element] = []
        skipped_children: list[ET.Element] = []
        has_error = False
        for child in list(testcase):
            tag = _local_tag(child.tag)
            if tag == "failure":
                failure_error_children.append(child)
            elif tag == "error":
                failure_error_children.append(child)
                has_error = True
            elif tag == "skipped":
                skipped_children.append(child)
        if failure_error_children:
            status = "error" if has_error else "failed"
            outcomes = failure_error_children
        elif skipped_children:
            status = "skipped"
            outcomes = skipped_children[:1]
        else:
            status = "passed"
            outcomes = []
        message = ""
        if outcomes:
            pieces: list[str] = []
            seen_text: set[str] = set()
            for outcome in outcomes:
                attr_message = outcome.attrib.get("message")
                body_text = outcome.text or ""
                for piece in (attr_message, body_text):
                    if isinstance(piece, str):
                        cleaned_piece = piece.strip()
                        if cleaned_piece and cleaned_piece not in seen_text:
                            seen_text.add(cleaned_piece)
                            pieces.append(cleaned_piece)
            message = sanitize_message(" | ".join(pieces))
        seen.add(test_id)
        case: dict[str, Any] = {
            "testId": test_id,
            "classname": classname,
            "name": name,
        }
        if suite_path:
            suite_name = " / ".join(suite_path)
            if len(suite_name) > MAX_SUITE_NAME_LEN:
                suite_name = suite_name[: MAX_SUITE_NAME_LEN - 1] + "…"
            case["suite"] = suite_name
        case["status"] = status
        case["durationSeconds"] = _duration(testcase.attrib.get("time"))
        case["message"] = message
        cases.append(case)

    suite_depth = 0

    def walk_suite(suite: ET.Element, ancestors: list[str], depth: int) -> None:
        nonlocal suite_depth
        if depth > max_suite_depth:
            _verr(
                "VERIFICATION_JUNIT_INVALID",
                f"testsuite 嵌套超过 {max_suite_depth} 层",
                details={"reason": "suite_nesting_too_deep", "limit": max_suite_depth},
            )
        suite_depth = max(suite_depth, depth)
        raw_suite_name = suite.attrib.get("name")
        suite_name = ""
        if isinstance(raw_suite_name, str):
            cleaned = sanitize_message(raw_suite_name, limit=MAX_SUITE_NAME_LEN)
            suite_name = cleaned
        path = ancestors + ([suite_name] if suite_name else [])
        for child in list(suite):
            tag = _local_tag(child.tag)
            if tag == "testsuite":
                walk_suite(child, path, depth + 1)
            elif tag == "testcase":
                emit(child, path)
            # system-out / system-err / properties / unknown metadata are
            # intentionally ignored and never stored.

    if root_tag == "testsuites":
        for child in list(root):
            if _local_tag(child.tag) == "testsuite":
                walk_suite(child, [], 1)
    else:
        walk_suite(root, [], 1)
    return cases


# ---------------------------------------------------------------------------
# Normalized run object
# ---------------------------------------------------------------------------


def run_counts(cases: Any) -> dict[str, int]:
    counts = {"total": 0, "passed": 0, "failed": 0, "error": 0, "skipped": 0}
    if not isinstance(cases, list):
        return counts
    for case in cases:
        if not isinstance(case, Mapping):
            continue
        counts["total"] += 1
        status = case.get("status")
        if status in ("passed", "failed", "error", "skipped"):
            counts[status] += 1
    return counts


def run_status(counts: Mapping[str, Any]) -> str:
    """Overall self-reported status; never returns ``passed`` for empty runs."""

    total = int(counts.get("total") or 0)
    passed = int(counts.get("passed") or 0)
    failed = int(counts.get("failed") or 0) + int(counts.get("error") or 0)
    skipped = int(counts.get("skipped") or 0)
    if total <= 0:
        return "empty"
    if failed > 0:
        return "failed"
    if passed == total:
        return "passed"
    if skipped == total:
        return "skipped"
    return "incomplete"


def build_verification_run(
    junit_bytes: bytes,
    metadata: Any,
    *,
    max_junit_bytes: int = MAX_JUNIT_BYTES,
    max_cases: int = MAX_CASES,
    max_metadata_bytes: int = MAX_METADATA_BYTES,
    max_suite_depth: int = MAX_SUITE_DEPTH,
) -> dict[str, Any]:
    """Validate artifacts and return the normalized run plus canonical bytes.

    Returned mapping::

        {
          "run": <normalized run object>,          # traceweave.verification-run/v1
          "metadata": <normalized metadata object>, # stored as metadata.json
          "metadataBytes": <canonical UTF-8 JSON bytes>,
          "normalizedBytes": <canonical UTF-8 JSON bytes>,
          "counts": {"total", "passed", "failed", "error", "skipped"},
          "status": "passed"|"failed"|"skipped"|"incomplete"|"empty",
        }
    """

    if not isinstance(junit_bytes, (bytes, bytearray)):
        raise ValidationError("junitXml 必须是字符串")
    data = bytes(junit_bytes)
    if len(data) > max_junit_bytes:
        _verr(
            "VERIFICATION_JUNIT_TOO_LARGE",
            f"JUnit XML 超过大小上限（最多 {max_junit_bytes} 字节）",
            status=413,
            details={"limit": max_junit_bytes, "actualBytes": len(data)},
        )
    junit_sha = hashlib.sha256(data).hexdigest()
    stored_metadata, metadata_bytes = validate_metadata(metadata, junit_sha, max_metadata_bytes=max_metadata_bytes)
    metadata_sha = hashlib.sha256(metadata_bytes).hexdigest()
    cases = parse_junit_xml(
        data,
        max_junit_bytes=max_junit_bytes,
        max_cases=max_cases,
        max_suite_depth=max_suite_depth,
    )
    counts = run_counts(cases)
    status = run_status(counts)
    run: dict[str, Any] = {
        "schemaVersion": VERIFICATION_RUN_SCHEMA,
        "reportSha256": junit_sha,
        "junitSha256": junit_sha,
        "metadataSha256": metadata_sha,
        "sourceDigest": stored_metadata["sourceDigest"],
        "repository": stored_metadata["repository"],
        "ref": stored_metadata["ref"],
        "commit": stored_metadata["commit"],
        "producer": stored_metadata["producer"],
        "workflow": stored_metadata["workflow"],
        "runId": stored_metadata["runId"],
        "runAttempt": stored_metadata["runAttempt"],
        "job": stored_metadata["job"],
        "runnerOs": stored_metadata["runnerOs"],
        "pythonVersion": stored_metadata["pythonVersion"],
        "generatedAt": stored_metadata["generatedAt"],
        "cases": cases,
    }
    normalized_bytes = json.dumps(run, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    return {
        "run": run,
        "metadata": stored_metadata,
        "metadataBytes": metadata_bytes,
        "normalizedBytes": normalized_bytes,
        "counts": counts,
        "status": status,
        "junitSha256": junit_sha,
        "metadataSha256": metadata_sha,
    }


# ---------------------------------------------------------------------------
# Source snapshot digest adapter
# ---------------------------------------------------------------------------


def _fallback_tree_digest(root: Path) -> str:
    """Same canonical algorithm as ``archive.tree_digest`` plus ``sha256:``.

    Kept as a fallback for environments where the engine package is not
    importable; CI and the engine's ``self_digest.snapshot_digest`` must agree
    on this exact construction.
    """

    root = Path(root)
    files: list[str] = []
    for base, dirs, names in os.walk(root):
        dirs.sort()
        for name in sorted(names):
            full = Path(base) / name
            if full.is_file() and not full.is_symlink():
                files.append(full.relative_to(root).as_posix())
    digest = hashlib.sha256()
    for rel in sorted(files):
        h = hashlib.sha256()
        with open(root.joinpath(*rel.split("/")), "rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
        digest.update(json.dumps([rel, h.hexdigest()], ensure_ascii=False).encode("utf-8"))
        digest.update(b"\n")
    return "sha256:" + digest.hexdigest()


def _normalize_digest(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if SHA256_HEX_RE.fullmatch(text):
        return "sha256:" + text
    if SOURCE_DIGEST_RE.fullmatch(text):
        return text
    return None


#: Preferred engine entry points, in order.  ``snapshot_digest(path)`` is the
#: agreed contract; the aliases keep the adapter tolerant of naming drift.
_SNAPSHOT_DIGEST_FUNCTIONS = ("snapshot_digest", "source_digest_of_dir", "files_digest_for_snapshot", "source_digest")


def snapshot_source_digest(snapshot_dir: Path) -> str:
    """Return ``sha256:<64hex>`` content digest of a source snapshot directory.

    Prefers ``traceweave_engine.self_digest.snapshot_digest`` (shared with CI)
    and falls back to the identical canonical tree digest when the engine
    package is unavailable or does not expose the helper yet.
    """

    root = Path(snapshot_dir)
    try:
        from traceweave_engine import self_digest as engine_self_digest  # type: ignore[import-not-found]
    except Exception:
        engine_self_digest = None
    if engine_self_digest is not None:
        for name in _SNAPSHOT_DIGEST_FUNCTIONS:
            func = getattr(engine_self_digest, name, None)
            if callable(func):
                try:
                    normalized = _normalize_digest(func(root))
                except TypeError:
                    continue
                if normalized is not None:
                    return normalized
    return _fallback_tree_digest(root)


# ---------------------------------------------------------------------------
# Public summary helpers
# ---------------------------------------------------------------------------


def public_trust_fields() -> dict[str, Any]:
    return {"trust": TRUST, "signatureVerified": False, "trustStatement": TRUST_STATEMENT}


_MODEL_RUN_KEYS = (
    "schemaVersion",
    "reportSha256",
    "junitSha256",
    "metadataSha256",
    "sourceDigest",
    "commit",
    "repository",
    "ref",
    "producer",
    "workflow",
    "runId",
    "runAttempt",
    "job",
    "runnerOs",
    "pythonVersion",
    "generatedAt",
)
_MODEL_SUMMARY_LIST_KEYS = ("mappedRequirements", "passedRequirements", "failedRequirements", "pendingRequirements")
_MODEL_SUMMARY_INT_KEYS = ("testCasesTotal", "passed", "failed", "error", "skipped", "mappedCases", "unmappedCases")
_MODEL_SUMMARY_STATUSES = ("passed", "failed", "incomplete", "not-collected", "no-tests")


def summarize_model_verification(raw: Any) -> Optional[dict[str, Any]]:
    """Compact public projection of a model's ``verification`` object.

    Returns ``None`` when the model carries no verification object, so legacy
    models keep exactly their old public summaries.  The projection never
    invents a pass state: the overall status comes from the engine's own
    ``summary.status`` (or is conservatively derived when absent).
    """

    if not isinstance(raw, Mapping):
        return None
    run_raw = raw.get("run") if isinstance(raw.get("run"), Mapping) else None
    run_out: Optional[dict[str, Any]] = None
    if run_raw is not None:
        run_out = {}
        for key in _MODEL_RUN_KEYS:
            value = run_raw.get(key)
            if value is not None and isinstance(value, (str, int, float)) and not isinstance(value, bool):
                run_out[key] = value
    summary_raw = raw.get("summary") if isinstance(raw.get("summary"), Mapping) else {}
    summary_out: dict[str, Any] = {}
    summary_status = summary_raw.get("status")
    if isinstance(summary_status, str) and summary_status in _MODEL_SUMMARY_STATUSES:
        summary_out["status"] = summary_status
    for key in _MODEL_SUMMARY_LIST_KEYS:
        value = summary_raw.get(key)
        if isinstance(value, list):
            summary_out[key] = [item for item in value if isinstance(item, str)]
    for key in _MODEL_SUMMARY_INT_KEYS:
        value = summary_raw.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            summary_out[key] = value
    collected = bool(run_out is not None and run_out.get("reportSha256"))
    raw_status = raw.get("status")
    status = raw_status if raw_status in ("collected", "not-collected") else ("collected" if collected else "not-collected")
    overall = summary_out.get("status")
    if overall is None:
        if not collected:
            overall = "not-collected"
        elif isinstance(summary_out.get("failed"), int) and summary_out["failed"] > 0:
            overall = "failed"
        elif isinstance(summary_out.get("passed"), int) and isinstance(summary_out.get("testCasesTotal"), int) and summary_out["testCasesTotal"] > 0 and summary_out["passed"] == summary_out["testCasesTotal"] and summary_out.get("failedRequirements") == [] and summary_out.get("pendingRequirements") == [] and summary_out.get("mappedRequirements"):
            overall = "passed"
        else:
            overall = "incomplete"
        summary_out["status"] = overall
    result: dict[str, Any] = {
        "present": True,
        "schemaVersion": raw.get("schemaVersion") if isinstance(raw.get("schemaVersion"), str) else "traceweave.verification/v1",
        "status": status,
        "overallStatus": overall,
        "collected": collected,
        "trust": TRUST,
        "signatureVerified": False,
        "trustStatement": TRUST_STATEMENT,
        "run": run_out,
        "summary": summary_out,
    }
    if run_out is not None:
        for key in ("reportSha256", "junitSha256", "metadataSha256", "sourceDigest", "commit", "generatedAt", "workflow", "runId", "runAttempt", "job", "producer"):
            if key in run_out:
                result[key] = run_out[key]
    return result
