"""Deterministic, read-only review quality package (benchmark R6).

This module is intentionally stdlib-only and side-effect free: it reads the
three immutable evidence artifacts from an evidence directory, derives a
self-contained review bundle in memory and never writes to the source
directory, the database or the audit log.

The package is *analysis evidence*, not a certificate, airworthiness
compliance report, approval or electronic signature.  ``codeContents`` source
text is removed from the packaged models by default; requirement titles/text
and code-location metadata remain because they are what reviewers review.

Public helpers:

    build_review_package(...) -> (zip_bytes, manifest_dict)
    verify_review_package(zip_bytes) -> {"ok": True, ...}
    omit_code_contents(model) -> (sanitized_model, stats)
    review_package_filename(project_name, evidence_id) -> safe ASCII filename
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import io
import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from .diffing import derive_baseline_diff
from .verification import TRUST_STATEMENT as _VERIFICATION_TRUST_STATEMENT
from .verification import summarize_model_verification as _summarize_model_verification

SCHEMA_VERSION = "traceweave.review-package/v1"
PACKAGE_TYPE = "traceweave.review-package"
PACKAGE_VERSION = "1.0.0"
MODEL_FILENAMES = ("trace-model.json", "trace-model.extended.json", "hierarchy-overlay.json")
MODEL_ARTIFACT_KEYS = {
    "trace-model.json": "base",
    "trace-model.extended.json": "extended",
    "hierarchy-overlay.json": "hierarchy",
}
MODEL_ROLES = {
    "trace-model.json": "canonical-base-model",
    "trace-model.extended.json": "extended-model-with-hierarchy",
    "hierarchy-overlay.json": "hierarchy-overlay",
}
AUDIT_MAX_EVENTS = 200
AUDIT_MAX_STRING = 400
AUDIT_MAX_DEPTH = 4
AUDIT_MAX_ITEMS = 50
CSV_COLUMNS = (
    "Level",
    "RequirementID",
    "Title",
    "Status",
    "Module",
    "Baseline",
    "CodeAnchorCount",
    "OrphanRefs",
    "Text",
)
_FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
_LEVEL_ORDER = {"TOP": 0, "HLR": 1, "LLR": 2}
_LEVEL_LABEL_ZH = {"TOP": "顶层需求", "HLR": "高级需求", "LLR": "低级需求"}
_MAGIC_PREFIXES = "=+-@\t\r\n"
_ABS_PATH_RE = re.compile(r"^(?:/|\\\\|[A-Za-z]:[\\/])")

NOTICE_ZH = (
    "只读分析证据包：非认证、非适航符合性报告、未签批、非电子签名，不构成批准、符合性或质量结论。"
    "SHA-256 仅证明包内字节完整性，不是来源签名；机器候选未确认，不写回任何来源系统。"
)
NOTICE_EN = (
    "READ-ONLY ANALYSIS EVIDENCE - NOT CERTIFIED, NOT AN AIRWORTHINESS/COMPLIANCE REPORT, "
    "NOT SIGNED, NOT APPROVED, NOT AN E-SIGNATURE. SHA-256 proves byte integrity only, not origin."
)


class ReviewPackageError(ValueError):
    """Stable error raised for missing/invalid evidence inputs.

    @satisfies TW-LLR-085
    """

    def __init__(
        self,
        code: str,
        message: str,
        *,
        artifact: Optional[str] = None,
        details: Optional[Mapping[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.artifact = artifact
        self.details = dict(details or {})


# ---------------------------------------------------------------------------
# Small pure helpers
# ---------------------------------------------------------------------------


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _reject_constant(token: str) -> Any:
    raise ValueError(f"non-finite JSON number: {token}")


def _json_bytes(value: Any) -> bytes:
    """Deterministic canonical JSON used for every machine-readable package file.

    @satisfies TW-LLR-078
    """

    text = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
    return (text + "\n").encode("utf-8")


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return str(value)


def _e(value: Any) -> str:
    """HTML-escape every dynamic value (text or attribute context).

    @satisfies TW-LLR-082
    """

    return html.escape(_text(value), quote=True)


def _clip(value: Any, limit: int = 480) -> str:
    text = _text(value)
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _read_json_artifact(evidence_dir: Any, filename: str) -> tuple[bytes, dict[str, Any]]:
    """Read one evidence artifact as UTF-8 JSON without writing to the evidence directory.

    @satisfies TW-LLR-084
    """

    path = Path(evidence_dir) / filename
    try:
        raw = path.read_bytes()
    except OSError:
        raise ReviewPackageError("artifact-missing", f"证据制品缺失：{filename}", artifact=filename) from None
    try:
        value = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError):
        raise ReviewPackageError("artifact-invalid", f"证据制品不是有效的 UTF-8 JSON：{filename}", artifact=filename) from None
    if not isinstance(value, dict):
        raise ReviewPackageError("artifact-invalid", f"证据制品顶层不是 JSON 对象：{filename}", artifact=filename)
    return raw, value


def omit_code_contents(model: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return a deep copy of ``model`` with every ``codeContents`` value emptied.

    The replacement is always ``{}`` (the canonical field is an object), so the
    packaged model stays valid JSON and keeps the expected field type without
    carrying any source text.  Statistics record how many fields/entries were
    removed for the manifest; the input is never mutated.

    @satisfies TW-LLR-080
    """

    stats = {"fieldsReplaced": 0, "entriesRemoved": 0, "topLevelPresent": False}

    def walk(value: Any, *, top_level: bool = False) -> Any:
        if isinstance(value, Mapping):
            out: dict[str, Any] = {}
            for key, child in value.items():
                if key == "codeContents":
                    stats["fieldsReplaced"] += 1
                    if top_level:
                        stats["topLevelPresent"] = True
                    if isinstance(child, Mapping):
                        stats["entriesRemoved"] += len(child)
                    elif isinstance(child, list):
                        stats["entriesRemoved"] += len(child)
                    out[key] = {}
                else:
                    out[str(key)] = walk(child)
            return out
        if isinstance(value, list):
            return [walk(item) for item in value]
        return value

    if not isinstance(model, Mapping):
        raise ReviewPackageError("invalid-model", "模型必须是 JSON 对象")
    sanitized = walk(model, top_level=True)
    assert isinstance(sanitized, dict)
    return sanitized, stats


def review_package_filename(project_name: Any, evidence_id: Any) -> str:
    """ASCII/header-safe download filename; non-ASCII names fall back to ``project``.

    @satisfies TW-LLR-086
    """

    raw = unicodedata.normalize("NFKD", _text(project_name)).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^A-Za-z0-9]+", "-", raw).strip("-").lower()[:32].rstrip("-")
    if not slug:
        slug = "project"
    eid = re.sub(r"[^A-Za-z0-9_-]+", "-", _text(evidence_id))[:64].strip("-") or "evidence"
    return f"TraceWeave-review-{slug}-{eid}.zip"


# ---------------------------------------------------------------------------
# Traceability matrix (CSV, BOM UTF-8, RFC 4180, formula-injection safe)
# ---------------------------------------------------------------------------


def _matrix_requirements(base: Mapping[str, Any], extended: Mapping[str, Any]) -> tuple[list[Any], str]:
    """Prefer extended hierarchy requirements; missing/invalid values fall back to base.

    @satisfies TW-LLR-081
    """

    hierarchy = extended.get("hierarchy")
    if isinstance(hierarchy, Mapping):
        reqs = hierarchy.get("requirements")
        if isinstance(reqs, list) and reqs:
            return reqs, "hierarchy.requirements"
    reqs = base.get("requirements")
    if isinstance(reqs, list):
        return reqs, "base.requirements"
    return [], "base.requirements"


def _csv_safe_cell(value: Any) -> str:
    """Neutralize spreadsheet formula triggers (including after leading whitespace).

    @satisfies TW-LLR-081
    """

    text = "" if value is None else _text(value)
    if not text:
        return text
    first = text[0]
    stripped = text.lstrip(" \t\r\n")
    if first in _MAGIC_PREFIXES or (first in " \t\r\n" and stripped[:1] in _MAGIC_PREFIXES):
        return "'" + text
    return text


def _requirement_field(req: Mapping[str, Any], key: str) -> Any:
    """Resolve status/module from the requirement or its ``source`` fallback.

    @satisfies TW-LLR-081
    """

    source = req.get("source")
    if key == "status":
        if "status" in req:
            return req.get("status")
        return source.get("status") if isinstance(source, Mapping) else None
    if key == "module":
        for candidate in (req.get("module"), source.get("module") if isinstance(source, Mapping) else None):
            if isinstance(candidate, str) and candidate.strip():
                return candidate
        return ""
    return None


def _matrix_rows(
    base: Mapping[str, Any], extended: Mapping[str, Any], baseline: str
) -> tuple[list[list[str]], dict[str, int]]:
    """Project requirements into fixed matrix columns, sorted by level then ID.

    @satisfies TW-LLR-081
    """

    reqs, _source = _matrix_requirements(base, extended)
    code_locations = base.get("codeLocations") if isinstance(base.get("codeLocations"), list) else []
    orphans = base.get("orphans") if isinstance(base.get("orphans"), list) else []
    anchors: dict[str, int] = {}
    for loc in code_locations:
        if isinstance(loc, Mapping) and isinstance(loc.get("requirementId"), str):
            rid = loc["requirementId"]
            anchors[rid] = anchors.get(rid, 0) + 1
    orphan_counts: dict[str, int] = {}
    for orphan in orphans:
        if isinstance(orphan, Mapping) and isinstance(orphan.get("requirementId"), str):
            rid = orphan["requirementId"]
            orphan_counts[rid] = orphan_counts.get(rid, 0) + 1
    prepared: list[tuple[int, str, str, int, list[str]]] = []
    by_level: dict[str, int] = {}
    for idx, raw in enumerate(reqs):
        if not isinstance(raw, Mapping):
            continue
        level_raw = raw.get("level")
        level = level_raw.strip() if isinstance(level_raw, str) and level_raw.strip() else "LLR"
        rid = _text(raw.get("id"))
        by_level[level] = by_level.get(level, 0) + 1
        row = [
            level,
            rid,
            _text(raw.get("title")),
            _text(_requirement_field(raw, "status")),
            _text(_requirement_field(raw, "module")),
            baseline,
            str(anchors.get(rid, 0)),
            str(orphan_counts.get(rid, 0)),
            _text(raw.get("text")),
        ]
        rank = _LEVEL_ORDER.get(level.upper(), len(_LEVEL_ORDER))
        prepared.append((rank, level, rid, idx, row))
    prepared.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
    rows = [item[4] for item in prepared]
    return rows, by_level


def traceability_matrix_csv(base: Mapping[str, Any], extended: Mapping[str, Any]) -> tuple[bytes, int, dict[str, int]]:
    """Build the deterministic UTF-8-BOM CSV matrix; returns (bytes, row_count, by_level).

    @satisfies TW-LLR-081
    """

    baseline = _model_baseline(base, extended)
    if not baseline:
        raw_snapshot_scope = evidence.get("requirementSnapshot")
        if isinstance(raw_snapshot_scope, Mapping) and isinstance(raw_snapshot_scope.get("baseline"), str):
            baseline = raw_snapshot_scope["baseline"]
    if not baseline and isinstance(project.get("baseline"), str):
        baseline = project["baseline"]
    rows, by_level = _matrix_rows(base, extended, baseline)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL, doublequote=True)
    writer.writerow(CSV_COLUMNS)
    for row in rows:
        writer.writerow([_csv_safe_cell(cell) for cell in row])
    data = b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")
    return data, len(rows), by_level


# ---------------------------------------------------------------------------
# Audit log projection (optional, bounded, path-scrubbed)
# ---------------------------------------------------------------------------


def _scrub_string(value: Any, *, limit: int = AUDIT_MAX_STRING, source_dir: Optional[Path] = None) -> str:
    """Redact machine/absolute paths and control characters, then bound string length.

    @satisfies TW-LLR-083
    """

    text = _text(value)
    if source_dir is not None:
        for variant in {str(source_dir), str(source_dir).replace("\\", "/")}:
            if variant and variant not in (".", "/"):
                text = text.replace(variant, "[redacted-path]")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    if _ABS_PATH_RE.match(text.strip()):
        return "[redacted-path]"
    if len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def _scrub_json(value: Any, *, depth: int = 0, source_dir: Optional[Path] = None) -> Any:
    """Recursively bound audit detail depth, item/key counts and string lengths.

    @satisfies TW-LLR-083
    """

    if depth > AUDIT_MAX_DEPTH:
        return "[truncated-depth]"
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value if isinstance(value, int) or value == value else None
    if isinstance(value, str):
        return _scrub_string(value, source_dir=source_dir)
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for key in sorted(list(value.keys()), key=lambda k: _text(k))[:AUDIT_MAX_ITEMS]:
            key_text = _scrub_string(key, limit=100, source_dir=source_dir)
            out[key_text] = _scrub_json(value[key], depth=depth + 1, source_dir=source_dir)
        if len(value) > AUDIT_MAX_ITEMS:
            out["_truncated"] = f"+{len(value) - AUDIT_MAX_ITEMS} keys"
        return out
    if isinstance(value, (list, tuple)):
        items = [_scrub_json(item, depth=depth + 1, source_dir=source_dir) for item in value[:AUDIT_MAX_ITEMS]]
        if len(value) > AUDIT_MAX_ITEMS:
            items.append(f"[truncated +{len(value) - AUDIT_MAX_ITEMS} items]")
        return items
    return _scrub_string(value, source_dir=source_dir)


def _render_audit_log(events: Sequence[Any], source_dir: Optional[Path]) -> tuple[bytes, dict[str, Any]]:
    """Render the optional newest-first, bounded five-field audit projection.

    @satisfies TW-LLR-083
    """

    if isinstance(events, (str, bytes, Mapping)) or not isinstance(events, Sequence):
        raise ReviewPackageError("invalid-audit-events", "audit_events 必须是事件列表")
    total = len(events)
    selected = list(events[:AUDIT_MAX_EVENTS])
    projected: list[dict[str, Any]] = []
    for event in selected:
        if not isinstance(event, Mapping):
            continue
        detail = event.get("detail")
        projected.append(
            {
                "id": _scrub_string(event.get("id"), source_dir=source_dir),
                "ts": _scrub_string(event.get("ts"), source_dir=source_dir),
                "actor": _scrub_string(event.get("actor"), source_dir=source_dir),
                "action": _scrub_string(event.get("action"), source_dir=source_dir),
                "detail": _scrub_json(detail if isinstance(detail, Mapping) else {}, source_dir=source_dir),
            }
        )
    document = {
        "schemaVersion": "traceweave.review-audit-export/v1",
        "readOnly": True,
        "order": "newest-first",
        "eventCount": len(projected),
        "sourceEventCount": total,
        "truncated": total > AUDIT_MAX_EVENTS or len(projected) != len(selected),
        "maxEvents": AUDIT_MAX_EVENTS,
        "notice": "本地追加式审计日志的只读投影；actor 仅为标签，不是身份认证、批准或电子签名。",
        "events": projected,
    }
    info = {
        "included": True,
        "path": "audit-log.json",
        "eventCount": len(projected),
        "sourceEventCount": total,
        "maxEvents": AUDIT_MAX_EVENTS,
        "truncated": document["truncated"],
        "order": "newest-first",
        "notice": "审计事件可选导出；可能截断为最近若干条，actor 仅为标签、不是身份认证。",
    }
    return _json_bytes(document), info


# ---------------------------------------------------------------------------
# Scopes / facts
# ---------------------------------------------------------------------------


def _model_baseline(base: Mapping[str, Any], extended: Mapping[str, Any]) -> str:
    for model in (base, extended):
        project = model.get("project")
        if isinstance(project, Mapping) and isinstance(project.get("baseline"), str):
            return project["baseline"]
    return ""


def _clean_source_scope(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {}
    out: dict[str, Any] = {}
    for key in (
        "id",
        "displayName",
        "filename",
        "sha256",
        "sizeBytes",
        "preset",
        "buildType",
        "generator",
        "cmakeVersion",
    ):
        if key in raw and isinstance(raw.get(key), (str, int, float)) and not isinstance(raw.get(key), bool) or raw.get(key) is None:
            if key in raw:
                out[key] = raw.get(key)
    summary = raw.get("summary")
    if isinstance(summary, Mapping):
        out["summary"] = {
            str(k): value
            for k, value in sorted(summary.items())
            if isinstance(value, (int, float, str)) and not isinstance(value, bool) or value is None
        }
    return out


def _clean_snapshot_scope(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {}
    out: dict[str, Any] = {}
    for key in ("id", "label", "baseline", "status"):
        if key in raw:
            out[key] = raw.get(key) if isinstance(raw.get(key), str) else None
    counts = raw.get("counts")
    if isinstance(counts, Mapping):
        out["counts"] = {
            str(k): v for k, v in sorted(counts.items()) if isinstance(v, int) and not isinstance(v, bool)
        }
    files = raw.get("files")
    if isinstance(files, list):
        cleaned: list[dict[str, Any]] = []
        for item in files:
            if isinstance(item, Mapping):
                cleaned.append(
                    {
                        key: item.get(key)
                        for key in ("role", "filename", "sha256", "bytes")
                        if isinstance(item.get(key), (str, int)) and not isinstance(item.get(key), bool)
                    }
                )
        out["files"] = cleaned
    return out


def _list_of_mappings(value: Any) -> list[Mapping[str, Any]]:
    return [item for item in value if isinstance(item, Mapping)] if isinstance(value, list) else []


# ---------------------------------------------------------------------------
# Static README and self-contained HTML summary
# ---------------------------------------------------------------------------


README_TEXT = """TraceWeave 审阅证据包 · READ ONLY REVIEW EVIDENCE PACKAGE
============================================================

定位 / What this is
-------------------
本 ZIP 是 TraceWeave 从已就绪（ready）证据版本确定性派生的只读分析证据，
用于离线复核。它是分析证据，不是认证证书、适航/合规符合性报告、审批、
未签批、非电子签名材料，也不写回 DOORS、代码或任何来源系统。

This is read-only analysis evidence, NOT a certified or airworthiness
compliance report, NOT signed, NOT approved and NOT an e-signature.

包内文件 / Contents
-------------------
manifest.json                 机器可读清单：schema、只读/非认证标志、范围、
                              原始与脱敏后的 SHA-256、条目计数与限制。
trace-model.json              基础 canonical 模型（codeContents 已移除）。
trace-model.extended.json     含 hierarchy overlay 的扩展模型（codeContents 已移除）。
hierarchy-overlay.json        hierarchy overlay（同样不含 codeContents）。
traceability-matrix.csv       UTF-8 BOM + RFC 4180 CSV；危险公式前缀已加单引号隔离。
summary.html                  自包含离线摘要报告（内联 CSS，无脚本、无外部资源）。
audit-log.json                （可选）本地审计事件的有界只读投影，可能截断为最近若干条。
baseline-diff.json            （可选，仅当指定 compareTo）旧/新版本语义差异，
                              包含需求标题/正文的旧/新值；不含 codeContents 源码正文。
README.txt                    本说明。
SHA256SUMS.txt                除自身外所有包内文件的 SHA-256 清单。

如何校验 / Verification
-----------------------
先完整解压包，再在包根目录运行（不要只校验 ZIP 外层文件）：

  Linux:            sha256sum -c SHA256SUMS.txt
  macOS:            shasum -a 256 -c SHA256SUMS.txt
  Windows PowerShell:
    Get-FileHash -Algorithm SHA256 .\\trace-model.json
    将输出的 Hash 与 SHA256SUMS.txt / manifest.json 中对应条目比较。

SHA256SUMS.txt 每行格式为 "<64位SHA256><两个空格><相对路径>"，覆盖除自身外的
所有文件（包括 manifest.json）。manifest.json 无法嵌入自己的摘要，因此由
SHA256SUMS.txt 覆盖。manifest.json 的 contents[] 列出每个数据文件的 SHA-256
与字节数，可与实际解压文件复算。任何文件被改动（含 manifest.json 或
SHA256SUMS.txt）都应导致校验失败。可选的独立校验器：
  PYTHONPATH=platform python3 -m traceweave_platform.review_package --verify <file>.zip

边界 / Limits
-------------
* SHA-256 只证明字节完整性/指纹一致；本包未数字签名，哈希不证明来源真实性、
  发布者身份或权威批准。若需信任来源，请通过你方受控渠道核对本包指纹。
* 覆盖率只表示具有有效代码锚点的需求比例，不等于需求已被验证、测试通过或
  适航/合规符合。
* 默认脱敏：trace-model*.json 的顶层 codeContents 源码正文全部移除（替换为
  空对象 {}）；需求标题、正文、状态、模块、代码位置元数据（文件/符号/行号等）
  以及缺口、孤立引用统计保留。这表示包内仍含需求正文和代码标识符；如分享范围
  受限，请按你方数据分类要求处置。
* 若包含 baseline-diff.json：它含需求 title/text 的旧/新值（审阅所需），
  suspectCandidates 是未确认机器候选，不是链接失效或完整影响结论。
* 若包含 audit-log.json：来自本地 SQLite 追加式日志，actor 只是标签、不是身份
  认证；导出可能有界截断，不能视为防篡改的外部存证。
* 包内不含打包机器的绝对路径、数据目录路径或打包时刻的 now 时间；生成时间
  （如有）取自证据模型自身的 generatedAt。
* 审计、审批、签批和权威状态仍以你方受控需求系统/正式流程为准。
"""


_SUMMARY_CSS = """
:root{color-scheme:light;--bg:#f3f5f8;--surface:#fff;--ink:#17202e;--ink2:#344054;--muted:#5c687a;--border:#dde3eb;--soft:#f7f9fc;--accent:#1d5fd6;--accent-soft:#eef4ff;--good:#18794e;--good-soft:#ecf8f1;--warn:#925600;--warn-soft:#fff5e0;--bad:#b42318;--bad-soft:#fdecea;--mono:"SFMono-Regular",Consolas,"Liberation Mono",Menlo,monospace}
*{box-sizing:border-box}
html{background:var(--bg)}
body{margin:0;color:var(--ink);background:var(--bg);font:14px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC",sans-serif;-webkit-font-smoothing:antialiased}
.page{max-width:1120px;margin:0 auto;padding:32px 24px 56px}
.hero{position:relative;overflow:hidden;background:#132139;color:#f4f7fc;border-radius:16px;padding:32px 34px 28px;box-shadow:0 14px 34px -22px rgba(14,30,58,.6)}
.hero:after{content:"READ ONLY · 只读";position:absolute;right:-10px;bottom:-22px;font-size:70px;font-weight:800;letter-spacing:.02em;color:rgba(255,255,255,.055);transform:rotate(-8deg);pointer-events:none;white-space:nowrap}
.eyebrow{margin:0 0 8px;color:#8fb5ff;font-size:12px;font-weight:700;letter-spacing:.14em;text-transform:uppercase}
.hero h1{margin:0;font-size:32px;line-height:1.25;font-weight:750;letter-spacing:-.01em}
.hero .sub{margin:8px 0 18px;color:#c4d2e8;font-size:15px}
.badges{display:flex;flex-wrap:wrap;gap:8px;position:relative;z-index:1}
.badge{display:inline-flex;align-items:center;border:1px solid rgba(255,255,255,.22);border-radius:999px;padding:4px 11px;font-size:12px;font-weight:650;color:#eef4ff;background:rgba(255,255,255,.07)}
.badge.read{background:#2b5fbe;border-color:#5d8ce0;color:#fff}
.badge.warn{background:#6b4309;border-color:#b07a2c;color:#ffe2ae}
.watermark{margin:18px 0 0;font-size:13px;color:#ffe2ae;font-weight:650;position:relative;z-index:1}
.notice{margin:18px 0 0;background:#fff8e7;border:1px solid #ecd4a0;border-left:5px solid #c88a21;border-radius:12px;padding:15px 18px;color:#53370b;font-size:13.5px}
.notice strong{color:#3f2904}
.notice p{margin:0}
.notice p+p{margin-top:6px;font-size:12.5px;color:#6b4e1e}
h2{font-size:19px;margin:0 0 14px;letter-spacing:-.005em}
h3{font-size:14px;margin:0 0 8px;color:var(--ink2)}
.section{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:22px 24px;margin-top:18px;box-shadow:0 1px 2px rgba(16,24,40,.03)}
.section-note{margin:-6px 0 14px;color:var(--muted);font-size:12.5px}
.grid{display:grid;gap:12px}
.identity{grid-template-columns:repeat(3,minmax(0,1fr))}
.fact{background:var(--soft);border:1px solid var(--border);border-radius:10px;padding:11px 13px;min-width:0}
.fact .k{display:block;color:var(--muted);font-size:11.5px;font-weight:650;letter-spacing:.03em;text-transform:uppercase;margin-bottom:3px}
.fact .v{display:block;font-size:14px;font-weight:600;overflow-wrap:anywhere;word-break:break-word}
.fact.wide{grid-column:1/-1}
.metrics{grid-template-columns:repeat(4,minmax(0,1fr))}
.metric{border:1px solid var(--border);border-radius:12px;padding:14px 15px;background:var(--soft)}
.metric .k{font-size:12px;color:var(--muted);font-weight:600}
.metric .v{font-size:27px;line-height:1.25;font-weight:750;margin-top:4px;letter-spacing:-.02em}
.metric .s{font-size:12px;color:var(--muted);margin-top:2px}
.metric.good .v{color:var(--good)}
.metric.warn{background:var(--warn-soft);border-color:#eed7ae}.metric.warn .v{color:var(--warn)}
.metric.bad{background:var(--bad-soft);border-color:#f0c2bd}.metric.bad .v{color:var(--bad)}
.metric.accent{background:var(--accent-soft);border-color:#c5d6fa}.metric.accent .v{color:var(--accent)}
.two-col{display:grid;grid-template-columns:1fr 1fr;gap:18px}
.table-wrap{overflow-x:auto;border:1px solid var(--border);border-radius:10px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;vertical-align:top;padding:9px 11px;border-bottom:1px solid var(--border);overflow-wrap:anywhere}
th{background:var(--soft);color:var(--muted);font-size:11.5px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;white-space:nowrap}
tr:last-child td{border-bottom:0}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
code,.mono{font-family:var(--mono);font-size:12px}
.digest{display:block;font-family:var(--mono);font-size:11.5px;line-height:1.5;overflow-wrap:anywhere;word-break:break-all;color:var(--ink2);background:var(--soft);border:1px solid var(--border);border-radius:6px;padding:5px 7px}
.tag{display:inline-block;border:1px solid var(--border);border-radius:999px;padding:1px 8px;font-size:11.5px;font-weight:650;background:var(--soft);color:var(--ink2);white-space:nowrap}
.tag.good{background:var(--good-soft);border-color:#b9dfca;color:var(--good)}
.tag.warn{background:var(--warn-soft);border-color:#ecd2a2;color:var(--warn)}
.list{margin:0;padding:0;list-style:none;display:grid;gap:8px}
.list li{border:1px solid var(--border);border-radius:9px;padding:9px 11px;background:var(--soft);overflow-wrap:anywhere}
.list .lead{font-weight:650;margin-right:6px}
.muted{color:var(--muted)}
.empty{padding:12px 14px;border:1px dashed var(--border);border-radius:10px;color:var(--muted);background:var(--soft)}
.callout{border-radius:10px;padding:12px 14px;background:var(--accent-soft);border:1px solid #c5d6fa;color:#1a3d79;font-size:13px}
.callout.warn{background:var(--warn-soft);border-color:#ecd2a2;color:#5c3c09}
.callout p{margin:0}.callout p+p{margin-top:5px}
.limits{margin:0;padding-left:20px;color:var(--ink2);font-size:13px}
.limits li{margin:0 0 6px}
.foot{margin-top:18px;color:var(--muted);font-size:12px;display:flex;flex-wrap:wrap;gap:6px 14px;justify-content:space-between}
@media(max-width:820px){.identity,.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.two-col{grid-template-columns:1fr}.page{padding:16px 12px 36px}.hero{padding:24px 20px}.hero h1{font-size:25px}}
@media(max-width:480px){.identity,.metrics{grid-template-columns:1fr}}
@media print{body{background:#fff}.page{padding:0;max-width:none}.section,.hero{box-shadow:none}.section{break-inside:avoid}}
"""


def _fact(label: str, value: Any, *, wide: bool = False, small: bool = False) -> str:
    """Render one escaped identity fact card.

    @satisfies TW-LLR-082
    """

    cls = "fact wide" if wide else "fact"
    content = f'<code class="mono">{_e(value)}</code>' if small else _e(value)
    return f'<div class="{cls}"><span class="k">{_e(label)}</span><span class="v">{content}</span></div>'


def _metric(label: str, value: Any, sub: str = "", tone: str = "") -> str:
    """Render one escaped coverage metric card.

    @satisfies TW-LLR-082
    """

    tone_cls = f" {tone}" if tone else ""
    sub_html = f'<div class="s">{_e(sub)}</div>' if sub else ""
    return f'<div class="metric{tone_cls}"><div class="k">{_e(label)}</div><div class="v">{_e(value)}</div>{sub_html}</div>'


def _unordered_lookup_items(items: Sequence[Mapping[str, Any]], kind: str, limit: int = 200) -> str:
    """Render an escaped, bounded list of gap/orphan/issue lookup items.

    @satisfies TW-LLR-082
    """

    if not items:
        return f'<div class="empty">没有{_e(kind)}记录。</div>'
    parts: list[str] = []
    for item in items[:limit]:
        rid = item.get("requirementId") or item.get("id") or "—"
        bits: list[str] = []
        for key in ("title", "reason", "file", "line", "symbol", "message"):
            if key in item and item.get(key) not in (None, ""):
                if key == "file" and "line" in item and item.get("line") not in (None, ""):
                    bits.append(f'{_e(item.get("file"))}:{_e(item.get("line"))}')
                elif key == "line":
                    continue
                else:
                    bits.append(_e(item.get(key)))
        parts.append(f'<li><span class="lead">{_e(rid)}</span>{" · ".join(bits) if bits else "<span class=muted>（无更多字段）</span>"}</li>')
    if len(items) > limit:
        parts.append(f'<li class="muted">仅列出前 {limit} 条，共 {len(items)} 条；完整数据见 trace-model.json。</li>')
    return '<ul class="list">' + "".join(parts) + "</ul>"


def _render_summary_html(manifest: Mapping[str, Any], base: Mapping[str, Any], extended: Mapping[str, Any]) -> bytes:
    """Render the offline static report. Every dynamic value goes through ``_e``.

    @satisfies TW-LLR-082
    """

    p = manifest.get("project") or {}
    ev = manifest.get("evidence") or {}
    scope = manifest.get("scope") or {}
    stats = base.get("stats") if isinstance(base.get("stats"), Mapping) else {}
    hierarchy = extended.get("hierarchy") if isinstance(extended.get("hierarchy"), Mapping) else {}
    hstats = hierarchy.get("stats") if isinstance(hierarchy.get("stats"), Mapping) else {}
    levels = hierarchy.get("levels") if isinstance(hierarchy.get("levels"), list) else []
    counts = manifest.get("statistics") or {}
    origins = manifest.get("origins") or {}
    artifacts = origins.get("artifacts") if isinstance(origins.get("artifacts"), list) else []
    baseline = _text(p.get("baseline"))
    generated = _text(ev.get("generatedAt")) or "未提供（模型中 generatedAt 为空）"

    def val(source: Mapping[str, Any], key: str) -> Any:
        v = source.get(key)
        return "—" if v is None else v

    identity = "".join(
        [
            _fact("项目 Project", val(p, "name") or "—"),
            _fact("基线 Baseline", baseline or "—"),
            _fact("项目 ID Project ID", val(p, "id") or "—", small=True),
            _fact("证据版本 Evidence revision", val(ev, "id") or "—", small=True),
            _fact("证据状态 Status", val(ev, "status") or "—"),
            _fact("模型生成时间 Model generatedAt", generated),
            _fact("源码版本 Source revision", val(ev, "sourceRevisionId") or "—", small=True),
            _fact("需求快照 Requirement snapshot", val(ev, "requirementSnapshotId") or "—", small=True),
            _fact("包 schema / 版本", f'{manifest.get("schemaVersion", "")} · {manifest.get("packageVersion", "")}', small=True),
        ]
    )
    if p.get("description"):
        identity += _fact("项目描述 Description", p.get("description"), wide=True)

    cov_raw = stats.get("coveragePct", 0)
    try:
        cov = f"{float(cov_raw):.1f}%"
    except (TypeError, ValueError):
        cov = _text(cov_raw)
    metrics = "".join(
        [
            _metric("需求覆盖率（标注覆盖口径）", cov, "不等于验证通过、测试通过或适航符合性", "accent"),
            _metric("需求总数 Requirements", val(stats, "requirements"), "模型统计口径"),
            _metric("已覆盖 Covered", val(stats, "covered"), "至少有一个有效代码锚点", "good" if not stats.get("gaps") else ""),
            _metric("缺口 Gaps", val(stats, "gaps"), "无有效代码锚点的需求", "warn" if stats.get("gaps") else "good"),
            _metric("有效位置 Valid locations", val(stats, "validLocations"), "有效代码锚点位置"),
            _metric("标注总数 Total annotations", val(stats, "totalAnnotations"), "代码内追溯标注"),
            _metric("孤立引用 Orphan references", val(stats, "orphanReferences"), "引用不存在/未匹配需求的标注", "warn" if stats.get("orphanReferences") else "good"),
            _metric("问题 Issues", val(stats, "issues"), "模型诊断问题", "bad" if stats.get("issues") else "good"),
        ]
    )

    # Three-layer statistics, derived from hierarchy overlay if present.
    if hierarchy:
        level_name = {str(item.get("id")): _text(item.get("name") or item.get("englishName") or "") for item in levels if isinstance(item, Mapping)}
        layer_rows: list[str] = []
        for key, code in (("top", "TOP"), ("high", "HLR"), ("low", "LLR")):
            if key in hstats or code in level_name:
                layer_rows.append(
                    f"<tr><td>{_e(level_name.get(code) or _LEVEL_LABEL_ZH[code])}</td><td><code>{_e(code)}</code></td><td class=\"num\">{_e(hstats.get(key, 0))}</td></tr>"
                )
        layer_rows.append(f'<tr><td>需求合计</td><td><code>ALL</code></td><td class="num">{_e(hstats.get("requirements", stats.get("requirements", 0)))}</td></tr>')
        layer_rows.append(f'<tr><td>显式层次链接</td><td><code>LINKS</code></td><td class="num">{_e(hstats.get("links", 0))}</td></tr>')
        layer_rows.append(f'<tr><td>追溯缺口 Trace gaps</td><td><code>GAPS</code></td><td class="num">{_e(hstats.get("traceGaps", 0))}</td></tr>')
        layer_rows.append(f'<tr><td>层级问题 Issues</td><td><code>ISSUES</code></td><td class="num">{_e(hstats.get("issues", 0))}</td></tr>')
        extra_bits = []
        for key, label in (("topToHigh", "TOP→HLR 链接"), ("highToLow", "HLR→LLR 链接"), ("rawLinkRows", "原始链接行"), ("unresolvedLinks", "未解析链接"), ("reversedLinks", "反向链接")):
            if key in hstats:
                extra_bits.append(f'<span class="tag">{_e(label)} {_e(hstats.get(key))}</span>')
        layers_html = (
            '<div class="table-wrap"><table><thead><tr><th>层级</th><th>层代码</th><th class="num">条目数</th></tr></thead><tbody>'
            + "".join(layer_rows)
            + "</tbody></table></div>"
            + (f'<p class="section-note" style="margin:12px 0 0">{" ".join(extra_bits)}</p>' if extra_bits else "")
        )
    else:
        layers_html = (
            '<div class="callout warn"><p>本证据模型未包含 hierarchy overlay，仅包含 base canonical 模型（LLR 层）。'
            f'需求条目数：{_e(stats.get("requirements", 0))}；无法给出 TOP / HLR / LLR 三层统计。</p></div>'
        )

    gaps = _list_of_mappings(base.get("gaps"))
    orphans = _list_of_mappings(base.get("orphans"))
    trace_gaps = _list_of_mappings(hierarchy.get("traceGaps")) if hierarchy else []
    issues = _list_of_mappings(base.get("issues"))
    gaps_html = _unordered_lookup_items(gaps, "缺口")
    orphans_html = _unordered_lookup_items(orphans, "孤立引用")
    trace_gaps_html = _unordered_lookup_items(trace_gaps, "追溯缺口") if trace_gaps else '<div class="empty">没有追溯缺口记录。</div>'
    issues_html = _unordered_lookup_items(issues, "问题") if issues else '<div class="empty">没有模型问题记录。</div>'

    source_scope = scope.get("source") if isinstance(scope.get("source"), Mapping) else {}
    snap_scope = scope.get("requirementSnapshot") if isinstance(scope.get("requirementSnapshot"), Mapping) else {}
    scope_rows: list[str] = []
    for key, label in (
        ("displayName", "源码显示名"),
        ("filename", "归档文件名"),
        ("preset", "CMake preset"),
        ("cmakeVersion", "CMake 版本"),
        ("generator", "生成器 Generator"),
        ("buildType", "构建类型 Build type"),
        ("sha256", "源码指纹 SHA-256"),
        ("sizeBytes", "源码大小 bytes"),
    ):
        if key in source_scope and source_scope.get(key) not in (None, ""):
            scope_rows.append(f'<tr><td>{_e(label)}</td><td><code>{_e(source_scope.get(key))}</code></td></tr>')
    for key, label in (("label", "快照标签 Label"), ("baseline", "快照基线 Baseline"), ("status", "快照状态 Status")):
        if key in snap_scope and snap_scope.get(key) not in (None, ""):
            scope_rows.append(f'<tr><td>{_e(label)}</td><td>{_e(snap_scope.get(key))}</td></tr>')
    snap_counts = snap_scope.get("counts") if isinstance(snap_scope.get("counts"), Mapping) else {}
    if snap_counts:
        scope_rows.append(
            "<tr><td>快照文件行数</td><td>"
            + " · ".join(f"{_e(k)} {_e(v)}" for k, v in snap_counts.items())
            + "</td></tr>"
        )
    if not scope_rows:
        scope_rows.append('<tr><td colspan="2" class="muted">未提供额外范围元数据。</td></tr>')

    # Original vs packaged artifact fingerprints.
    artifact_rows: list[str] = []
    for item in artifacts:
        if not isinstance(item, Mapping):
            continue
        artifact_rows.append(
            "<tr>"
            f'<td><code>{_e(item.get("name"))}</code><div class="muted" style="font-size:12px">{_e(item.get("role"))}</div></td>'
            f'<td><span class="digest">{_e(item.get("originalSha256"))}</span><div class="muted" style="font-size:12px">{_e(item.get("originalSizeBytes"))} bytes</div></td>'
            f'<td><span class="digest">{_e(item.get("packagedSha256"))}</span><div class="muted" style="font-size:12px">{_e(item.get("packagedSizeBytes"))} bytes · codeContents 移除 {_e(item.get("codeContentsEntriesRemoved", 0))} 项</div></td>'
            "</tr>"
        )
    artifacts_html = "".join(artifact_rows)

    contents_rows: list[str] = []
    for entry in manifest.get("contents") or []:
        if not isinstance(entry, Mapping) or entry.get("path") == "summary.html":
            continue
        contents_rows.append(
            "<tr>"
            f'<td><code>{_e(entry.get("path"))}</code></td><td>{_e(entry.get("role"))}</td>'
            f'<td class="num">{_e(entry.get("sizeBytes"))}</td><td><span class="digest">{_e(entry.get("sha256"))}</span></td>'
            "</tr>"
        )
    contents_rows.append('<tr><td><code>summary.html</code></td><td>human-readable-summary</td><td class="num">—</td><td class="muted">本报告；其摘要见 manifest.json / SHA256SUMS.txt</td></tr>')
    contents_rows.append('<tr><td><code>manifest.json</code></td><td>manifest</td><td class="num">—</td><td class="muted">由 SHA256SUMS.txt 覆盖；不嵌入自身摘要</td></tr>')
    contents_rows.append('<tr><td><code>SHA256SUMS.txt</code></td><td>checksum-manifest</td><td class="num">—</td><td class="muted">除自身外所有文件的 SHA-256 清单</td></tr>')

    compare = manifest.get("compareTo") if isinstance(manifest.get("compareTo"), Mapping) else None
    if compare:
        ds = compare.get("summary") if isinstance(compare.get("summary"), Mapping) else {}
        compare_html = (
            '<section class="section" aria-labelledby="compare-title"><h2 id="compare-title">基线对比 · Baseline comparison</h2>'
            '<div class="grid identity">'
            + _fact("对比基线（旧）Baseline evidence", val({"v": compare.get("baselineEvidenceRevisionId")}, "v") or "—", small=True)
            + _fact("当前版本（新）Current evidence", val({"v": compare.get("currentEvidenceRevisionId")}, "v") or "—", small=True)
            + _fact("差异 schema", compare.get("schemaVersion") or "—", small=True)
            + "</div>"
            + '<p class="section-note" style="margin-top:12px">以下为机器派生的只读差异摘要，详见 baseline-diff.json。差异含需求标题/正文的旧/新值；suspectCandidates 是未确认机器候选，不是链接失效或完整影响结论。</p>'
            + '<div class="grid metrics">'
            + _metric("总变化 Total changes", ds.get("totalChanges", 0), "需求 / 链接 / 代码位置字段变化")
            + _metric("修改需求 Requirements changed", ds.get("requirementsChanged", 0), "同 ID 字段级变化")
            + _metric("新增 / 删除需求", f'{_text(ds.get("requirementsAdded", 0))} / {_text(ds.get("requirementsRemoved", 0))}', "新增 / 删除")
            + _metric("疑似候选（未确认）", ds.get("suspectCandidateCount", 0), "机器候选，未确认，不计入总变化", "warn")
            + "</div></section>"
        )
    else:
        compare_html = ""

    audit_info = manifest.get("auditLog") if isinstance(manifest.get("auditLog"), Mapping) else {}
    audit_note = (
        f'<p class="section-note" style="margin-top:12px">已附带 audit-log.json：{_e(audit_info.get("eventCount", 0))} 条事件'
        f'（来源 {_e(audit_info.get("sourceEventCount", 0))} 条，最新在前，最多 {AUDIT_MAX_EVENTS} 条；'
        f'{"已截断" if audit_info.get("truncated") else "未截断"}）。actor 仅为本地标签，不是身份认证、批准或电子签名。</p>'
        if audit_info.get("included")
        else ""
    )

    limitations = manifest.get("limitations") if isinstance(manifest.get("limitations"), list) else []
    limits_html = "".join(f"<li>{_e(item)}</li>" for item in limitations)

    verification = manifest.get("verification") if isinstance(manifest.get("verification"), Mapping) else None
    if verification:
        vrun = verification.get("run") if isinstance(verification.get("run"), Mapping) else {}
        vsummary = verification.get("summary") if isinstance(verification.get("summary"), Mapping) else {}
        vrows: list[str] = []
        for key, label in (
            ("reportSha256", "原始 JUnit 报告 SHA-256（reportSha256）"),
            ("metadataSha256", "metadata SHA-256（metadataSha256）"),
            ("sourceDigest", "源码快照摘要（sourceDigest）"),
            ("commit", "提交 Commit"),
            ("producer", "生产者 Producer（自报）"),
            ("workflow", "工作流 Workflow（自报）"),
            ("runId", "运行 Run ID（自报）"),
            ("runAttempt", "尝试 Run attempt（自报）"),
            ("job", "作业 Job（自报）"),
            ("runnerOs", "Runner OS（自报）"),
            ("pythonVersion", "Python 版本（自报）"),
            ("generatedAt", "工件生成时间（自报）"),
        ):
            value = verification.get(key)
            if value in (None, "") and key in ("reportSha256", "metadataSha256", "sourceDigest", "commit"):
                value = vrun.get(key)
            if value not in (None, ""):
                vrows.append(f"<tr><td>{_e(label)}</td><td><code>{_e(value)}</code></td></tr>")
        vrows.append(f'<tr><td>信任声明 Trust</td><td><code>{_e(verification.get("trust") or "self-reported-ci-artifact")}</code> · signatureVerified = <code>false</code></td></tr>')
        vrows.append('<tr><td>原始工件 Original artifacts</td><td>未纳入本审阅包（rawJunitIncluded = false · rawLogsIncluded = false）；原始工件哈希仅供与导入记录核对</td></tr>')

        def _req_ids(listing: Any, limit: int = 30) -> str:
            if not isinstance(listing, list):
                return "—"
            ids = [_text(item) for item in listing if isinstance(item, str) and item]
            shown = ", ".join(f"<code>{_e(item)}</code>" for item in ids[:limit])
            if len(ids) > limit:
                shown += f" …（共 {len(ids)} 项，详见 trace-model.extended.json）"
            return shown or "—"

        verification_html = (
            '<section class="section" aria-labelledby="verification-title">'
            '<h2 id="verification-title">CI 验证结果（自报工件）· Self-reported verification</h2>'
            '<div class="callout warn"><p><strong>信任边界：</strong>'
            + _e(verification.get("trustStatement") or _VERIFICATION_TRUST_STATEMENT)
            + "</p><p>以下结果来自导入方自报的 CI 工件，平台未验证其来源、签名或 CI 运行真实性；"
            "总体状态由引擎按自报用例计算，<strong>不代表需求已被充分验证、全部测试通过或符合适航/合规要求</strong>。"
            "验证口径独立于标注覆盖率（A–E），@verifies 不计入 codeLocations、实现覆盖率、缺口或总需求数。</p></div>"
            '<div class="grid metrics">'
            + _metric("验证总体状态（自报）", _text(verification.get("overallStatus")) or "—", "来自所报告测试执行，不等于合规结论")
            + _metric("用例总数 Test cases", val(vsummary, "testCasesTotal"), "自报 JUnit 用例")
            + _metric(
                "通过 / 失败 / 错误 / 跳过",
                f'{_text(vsummary.get("passed", 0))} / {_text(vsummary.get("failed", 0))} / {_text(vsummary.get("error", 0))} / {_text(vsummary.get("skipped", 0))}',
                "按自报 testcase 状态映射",
            )
            + _metric("已映射 / 未映射用例", f'{_text(vsummary.get("mappedCases", 0))} / {_text(vsummary.get("unmappedCases", 0))}', "通过静态 @verifies 链接映射")
            + "</div>"
            '<div class="table-wrap" style="margin-top:14px"><table><tbody>'
            + "".join(vrows)
            + "</tbody></table></div>"
            '<div class="table-wrap" style="margin-top:14px"><table><thead><tr><th>需求验证状态（自报）</th><th>需求 ID</th></tr></thead><tbody>'
            f"<tr><td>已映射且全部通过 passed</td><td>{_req_ids(vsummary.get('passedRequirements'))}</td></tr>"
            f"<tr><td>存在失败/错误 failed</td><td>{_req_ids(vsummary.get('failedRequirements'))}</td></tr>"
            f"<tr><td>待定 pending（仅有 skipped 或缺少结果）</td><td>{_req_ids(vsummary.get('pendingRequirements'))}</td></tr>"
            f"<tr><td>已静态链接 mapped（全部）</td><td>{_req_ids(vsummary.get('mappedRequirements'))}</td></tr>"
            "</tbody></table></div>"
            '<p class="section-note" style="margin-top:10px">未出现在上述列表中的需求没有静态 @verifies 链接（未映射）或没有对应用例；'
            "失败、错误、跳过、未映射或未采集的需求绝不显示为通过。完整逐需求状态与用例映射见 trace-model.extended.json 的 verification 对象及证据工作台。</p>"
            "</section>"
        )
    else:
        verification_html = ""

    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">
<meta name="color-scheme" content="light">
<meta name="traceweave-package-schema" content="{_e(manifest.get("schemaVersion"))}">
<title>TraceWeave 审阅证据包 · {_e(p.get("name") or "未命名项目")} · {_e(ev.get("id") or "")}</title>
<style>{_SUMMARY_CSS}</style>
</head>
<body>
<div class="page">
<header class="hero">
  <p class="eyebrow">TraceWeave · Review Evidence Package</p>
  <h1>TraceWeave 审阅证据包</h1>
  <p class="sub">{_e(p.get("name") or "未命名项目")} · 基线 {_e(baseline or "未指定")} · 证据版本 <code>{_e(ev.get("id") or "")}</code></p>
  <div class="badges">
    <span class="badge read">只读分析证据 · Read-only</span>
    <span class="badge warn">非认证 / 非适航符合性报告</span>
    <span class="badge warn">未签批 · Not signed</span>
    <span class="badge">非电子签名 · Not an e-signature</span>
    <span class="badge">未批准 · Not approved</span>
  </div>
  <p class="watermark">只读分析证据 · 非适航符合性报告 · 未签批 · 不构成批准、认证或符合性结论</p>
</header>

<div class="notice" role="note">
  <p><strong>边界声明：</strong>{_e(NOTICE_ZH)}</p>
  <p lang="en">{_e(NOTICE_EN)}</p>
</div>

<section class="section" aria-labelledby="identity-title">
  <h2 id="identity-title">证据范围 · Scope &amp; identity</h2>
  <p class="section-note">离线静态摘要；本文件无脚本、无外部资源。生成时间取自证据模型的 generatedAt，不使用打包机器的当前时间。</p>
  <div class="grid identity">{identity}</div>
</section>

<section class="section" aria-labelledby="metrics-title">
  <h2 id="metrics-title">覆盖指标 · Coverage snapshot</h2>
  <p class="section-note">需求覆盖率（<code>coveragePct</code>）只表示具有有效代码锚点的需求比例；<strong>不等于</strong>需求已经验证、测试通过、质量合格或适航符合性。</p>
  <div class="grid metrics">{metrics}</div>
</section>

<section class="section" aria-labelledby="layers-title">
  <h2 id="layers-title">三层需求统计 · Requirement layers</h2>
  {layers_html}
</section>

{verification_html}

<section class="section" aria-labelledby="gaps-title">
  <h2 id="gaps-title">缺口、孤立引用与问题 · Gaps, orphans &amp; issues</h2>
  <div class="two-col">
    <div><h3>缺口 Gaps（{_e(len(gaps))}）</h3>{gaps_html}</div>
    <div><h3>孤立引用 Orphans（{_e(len(orphans))}）</h3>{orphans_html}</div>
  </div>
  <div class="two-col" style="margin-top:16px">
    <div><h3>追溯缺口 Trace gaps（{_e(len(trace_gaps))}）</h3>{trace_gaps_html}</div>
    <div><h3>模型问题 Issues（{_e(len(issues))}）</h3>{issues_html}</div>
  </div>
  <p class="section-note" style="margin:14px 0 0">条目计数可由 manifest.json 的 statistics 与 trace-model.json 复算；此处只列前 200 条明细。</p>
</section>

{compare_html}

<section class="section" aria-labelledby="matrix-title">
  <h2 id="matrix-title">追踪矩阵与范围元数据 · Matrix &amp; scopes</h2>
  <p class="section-note">traceability-matrix.csv 共 {_e(counts.get("matrixRows", 0))} 行数据（UTF-8 BOM、RFC 4180 引号/换行规则、公式危险前缀加单引号）；需求正文见 trace-model / CSV，不在此摘要中重复。</p>
  <div class="two-col">
    <div>
      <h3>源码范围 Source scope</h3>
      <div class="table-wrap"><table><tbody>{"".join(scope_rows)}</tbody></table></div>
    </div>
    <div>
      <h3>模型摘要 Statistics</h3>
      <div class="table-wrap"><table><tbody>
        <tr><td>矩阵需求行数</td><td class="num">{_e(counts.get("matrixRows", 0))}</td></tr>
        <tr><td>代码锚点 codeLocations</td><td class="num">{_e(counts.get("codeLocations", 0))}</td></tr>
        <tr><td>缺口 / 孤立 / 问题</td><td class="num">{_e(counts.get("gaps", 0))} / {_e(counts.get("orphans", 0))} / {_e(counts.get("issues", 0))}</td></tr>
        <tr><td>已移除 codeContents 源文件条目</td><td class="num">{_e(counts.get("codeContentEntriesRemovedTotal", 0))}</td></tr>
        <tr><td>原始模型制品数</td><td class="num">3</td></tr>
      </tbody></table></div>
      {audit_note}
    </div>
  </div>
</section>

<section class="section" aria-labelledby="fingerprints-title">
  <h2 id="fingerprints-title">指纹与脱敏 · Fingerprints &amp; redaction</h2>
  <div class="callout"><p><strong>原始模型制品 → 包内模型制品</strong>：下面的 SHA-256 可用于确认“包内脱敏版本”与“原始证据制品”的对应关系。原始制品不在包内；哈希只证明字节指纹一致，<strong>不是来源签名或可信时间戳</strong>。</p></div>
  <div class="table-wrap" style="margin-top:14px"><table>
    <thead><tr><th>制品 Artifact</th><th>原始 SHA-256 / bytes</th><th>包内脱敏后 SHA-256 / bytes</th></tr></thead>
    <tbody>{artifacts_html}</tbody>
  </table></div>
  <div class="callout warn" style="margin-top:14px"><p><strong>默认脱敏（codeContentsOmitted: true）：</strong>原始 trace-model*.json 中的顶层 <code>codeContents</code> 源代码正文已全部移除并替换为 <code>{{}}</code>，共移除 {_e(counts.get("codeContentEntriesRemovedTotal", 0))} 个源文件条目。需求标题/正文、代码位置元数据（文件/符号/行号/标注）仍保留供审阅；如需对外分享请按你方数据分类要求处置。源码目录、数据目录的绝对路径不写入本包。</p></div>
  <h3 style="margin-top:18px">包内文件清单 · Packaged files</h3>
  <div class="table-wrap"><table>
    <thead><tr><th>路径 Path</th><th>角色 Role</th><th class="num">字节 Bytes</th><th>包内 SHA-256</th></tr></thead>
    <tbody>{"".join(contents_rows)}</tbody>
  </table></div>
  <p class="section-note" style="margin-top:10px">SHA256SUMS.txt 覆盖除自身外的所有文件（包括 manifest.json）；manifest.json 不嵌入自己的摘要。</p>
</section>

<section class="section" aria-labelledby="limits-title">
  <h2 id="limits-title">限制与使用边界 · Limitations</h2>
  <ul class="limits">{limits_html}</ul>
</section>

<footer class="foot">
  <span>TraceWeave 审阅证据包 · <code>{_e(manifest.get("schemaVersion"))}</code></span>
  <span>只读分析证据 · 非适航符合性报告 · 未签批 · 非认证 · 非电子签名</span>
</footer>
</div>
</body>
</html>
"""
    return doc.encode("utf-8")


# ---------------------------------------------------------------------------
# Package assembly
# ---------------------------------------------------------------------------


def _payload_entry(path: str, data: bytes, role: str, description: str, media_type: str) -> dict[str, Any]:
    """Describe one packaged file with its role, media type, SHA-256 and byte size.

    @satisfies TW-LLR-079
    """

    return {
        "path": path,
        "role": role,
        "description": description,
        "mediaType": media_type,
        "sha256": _sha256(data),
        "sizeBytes": len(data),
    }


def _zip_package(files: Mapping[str, bytes]) -> bytes:
    """Write sorted entries with fixed 1980-01-01 timestamps, 0644 mode and DEFLATE level 9.

    @satisfies TW-LLR-078
    """

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in sorted(files):
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
                raise ReviewPackageError("unsafe-entry-name", f"包内条目名不安全：{name!r}")
            info = zipfile.ZipInfo(name, date_time=_FIXED_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (0o100644 & 0xFFFF) << 16
            archive.writestr(info, files[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return buffer.getvalue()


def _checksum_manifest(files: Mapping[str, bytes]) -> bytes:
    """Build the sorted ``sha256  path`` listing covering every file except itself.

    @satisfies TW-LLR-085
    """

    lines = [f"{_sha256(files[name])}  {name}" for name in sorted(files) if name != "SHA256SUMS.txt"]
    return ("\n".join(lines) + "\n").encode("utf-8")


_LIMITATIONS = [
    "只读分析证据包：不是认证证书、适航/合规符合性报告、审批、签批或电子签名材料，不构成质量或适航结论。",
    "SHA-256 只证明包内字节与 manifest.json / SHA256SUMS.txt 一致，不证明来源真实性或发布者身份；本包未数字签名，也无可信时间戳。",
    "需求覆盖率只表示存在有效代码锚点的需求比例，不等于需求已被验证、测试通过或满足适航/合规要求。",
    "默认移除 trace-model*.json 的 codeContents 源代码正文（替换为空对象）；需求标题/正文、状态、模块、代码位置元数据、缺口/孤立引用统计保留。",
    "可选 baseline-diff.json 包含需求 title/text 的旧/新值；suspectCandidates 仅为未确认机器候选，不是链接失效、缺陷或完整影响结论。",
    "可选 audit-log.json 是本地追加式 SQLite 审计日志的有界投影（最多最近 200 条、字段可能截断、绝对路径脱敏）；actor 只是标签，非身份认证，不是防篡改外部存证。",
    "包内不含打包机器时间 now、数据目录或源码目录的绝对路径；生成时间（如有）取自证据模型 generatedAt。",
    "同一输入（项目/证据视图、原始制品字节、审计事件）确定性生成相同字节；包内 ZIP 条目按名称排序并使用固定时间戳 1980-01-01。",
]


def _safe_generated_at(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value else None


def build_review_package(
    *,
    project: Mapping[str, Any],
    evidence: Mapping[str, Any],
    evidence_dir: Any,
    audit_events: Optional[Sequence[Any]] = None,
    compare_to: Optional[Mapping[str, Any]] = None,
    diff_engine: Any = derive_baseline_diff,
) -> tuple[bytes, dict[str, Any]]:
    """Build the deterministic read-only review package in memory.

    ``project`` / ``evidence`` are public-shaped mappings (no filesystem paths
    are required beyond ``evidence_dir``).  ``evidence`` may carry
    ``sourceMetadata`` and ``requirementSnapshot`` for scope metadata.
    ``compare_to`` is ``None`` or ``{"evidence": <public old revision>,
    "evidence_dir": <old evidence artifact directory>}``; the old revision is
    the baseline (``baseline-diff`` old side) and the current evidence is the
    new side.  Returns ``(zip_bytes, manifest_dict)``.  Reads only; never writes.

    @satisfies TW-LLR-077
    @satisfies TW-LLR-078
    @satisfies TW-LLR-079
    @satisfies TW-LLR-080
    @satisfies TW-LLR-084
    @satisfies TW-LLR-087
    """

    if not isinstance(project, Mapping) or not isinstance(evidence, Mapping):
        raise ReviewPackageError("invalid-argument", "project 与 evidence 必须是映射")
    source_dir = Path(evidence_dir)
    originals: dict[str, bytes] = {}
    parsed: dict[str, dict[str, Any]] = {}
    for filename in MODEL_FILENAMES:
        raw, obj = _read_json_artifact(source_dir, filename)
        originals[filename] = raw
        parsed[filename] = obj
    base_original = parsed["trace-model.json"]
    extended_original = parsed["trace-model.extended.json"]
    overlay_original = parsed["hierarchy-overlay.json"]

    base, base_stats = omit_code_contents(base_original)
    extended, extended_stats = omit_code_contents(extended_original)
    overlay, overlay_stats = omit_code_contents(overlay_original)
    sanitized_bytes = {
        "trace-model.json": _json_bytes(base),
        "trace-model.extended.json": _json_bytes(extended),
        "hierarchy-overlay.json": _json_bytes(overlay),
    }
    sanitized_stats = {
        "trace-model.json": base_stats,
        "trace-model.extended.json": extended_stats,
        "hierarchy-overlay.json": overlay_stats,
    }

    baseline = _model_baseline(base, extended)
    project_meta = {
        "id": _text(project.get("id")),
        "name": _text(project.get("name")),
        "description": _text(project.get("description")),
        "baseline": baseline or None,
    }
    model_generated_at = (
        _safe_generated_at(base.get("generatedAt"))
        or _safe_generated_at(extended.get("generatedAt"))
        or _safe_generated_at(evidence.get("generatedAt"))
    )
    evidence_meta: dict[str, Any] = {
        "id": _text(evidence.get("id")),
        "status": _text(evidence.get("status")),
        "isActive": bool(evidence.get("isActive")),
        "sourceRevisionId": _text(evidence.get("sourceRevisionId")),
        "requirementSnapshotId": _text(evidence.get("requirementSnapshotId")),
        "sourceLabel": _text(evidence.get("sourceLabel")) or None,
        "requirementLabel": _text(evidence.get("requirementLabel")) or None,
        "generatedAt": model_generated_at,
        "createdAt": _safe_generated_at(evidence.get("createdAt")),
        "updatedAt": _safe_generated_at(evidence.get("updatedAt")),
    }
    if _text(evidence.get("verificationReportId")):
        evidence_meta["verificationReportId"] = _text(evidence.get("verificationReportId"))
    source_scope = _clean_source_scope(evidence.get("sourceMetadata"))
    snapshot_scope = _clean_snapshot_scope(evidence.get("requirementSnapshot"))
    if not snapshot_scope.get("baseline") and baseline:
        snapshot_scope["baseline"] = baseline

    # Optional baseline diff (old = compare_to, new = current).  Diff runs on
    # the original canonical models; its own v1 projection never includes
    # codeContents, while requirement title/text old/new values are retained.
    diff_bytes: Optional[bytes] = None
    compare_meta: Optional[dict[str, Any]] = None
    if compare_to is not None:
        if not isinstance(compare_to, Mapping):
            raise ReviewPackageError("invalid-compare-to", "compare_to 必须是包含 evidence 与 evidence_dir 的映射")
        old_evidence = compare_to.get("evidence")
        old_dir = compare_to.get("evidence_dir")
        if not isinstance(old_evidence, Mapping) or old_dir is None:
            raise ReviewPackageError("invalid-compare-to", "compare_to 必须提供 evidence 与 evidence_dir")
        _old_raw, old_extended = _read_json_artifact(old_dir, "trace-model.extended.json")
        diff_value = diff_engine(old_extended, extended_original)
        if not isinstance(diff_value, Mapping):
            raise ReviewPackageError("diff-invalid", "diff_engine 未返回 JSON 对象")
        diff_bytes = _json_bytes(diff_value)
        diff_summary = diff_value.get("summary") if isinstance(diff_value.get("summary"), Mapping) else {}
        compare_meta = {
            "baselineEvidenceRevisionId": _text(old_evidence.get("id")),
            "currentEvidenceRevisionId": _text(evidence.get("id")),
            "baselineStatus": _text(old_evidence.get("status")),
            "schemaVersion": _text(diff_value.get("schemaVersion")),
            "summary": dict(diff_summary),
            "suspectCandidateCount": diff_summary.get("suspectCandidateCount", 0),
            "containsRequirementText": True,
            "containsSourceCode": False,
            "containsSuspectCandidates": True,
            "artifact": "baseline-diff.json",
            "notice": "差异包含需求标题/正文的旧/新值；不含 codeContents 源码正文。suspectCandidates 为未确认机器候选，不表示链接失效或已确认影响。",
        }

    audit_bytes: Optional[bytes] = None
    audit_info: dict[str, Any] = {"included": False}
    if audit_events is not None:
        audit_bytes, audit_info = _render_audit_log(audit_events, source_dir)

    matrix_bytes, matrix_rows, by_level = traceability_matrix_csv(base, extended)

    # Payload files before manifest / checksums.
    payload_files: dict[str, bytes] = {}
    roles: dict[str, tuple[str, str, str]] = {
        "trace-model.json": (
            "canonical-base-model",
            "canonical base traceweave/v1 model with codeContents omitted",
            "application/json",
        ),
        "trace-model.extended.json": (
            "extended-model-with-hierarchy",
            "extended canonical model with hierarchy overlay and codeContents omitted",
            "application/json",
        ),
        "hierarchy-overlay.json": (
            "hierarchy-overlay",
            "hierarchy overlay (codeContents omitted when present)",
            "application/json",
        ),
        "traceability-matrix.csv": (
            "traceability-matrix",
            "UTF-8 BOM RFC 4180 matrix; formula-injection safe",
            "text/csv; charset=utf-8",
        ),
        "summary.html": (
            "human-readable-summary",
            "self-contained offline HTML summary with inline CSS only",
            "text/html; charset=utf-8",
        ),
        "audit-log.json": (
            "audit-log-export-optional",
            "bounded read-only projection of local audit events",
            "application/json",
        ),
        "baseline-diff.json": (
            "baseline-diff-optional",
            "traceweave.baseline-diff/v1 old->new comparison; contains requirement text",
            "application/json",
        ),
        "README.txt": (
            "readme",
            "verification steps, contents, scope and non-certification notice",
            "text/plain; charset=utf-8",
        ),
    }
    payload_files["trace-model.json"] = sanitized_bytes["trace-model.json"]
    payload_files["trace-model.extended.json"] = sanitized_bytes["trace-model.extended.json"]
    payload_files["hierarchy-overlay.json"] = sanitized_bytes["hierarchy-overlay.json"]
    payload_files["traceability-matrix.csv"] = matrix_bytes
    payload_files["README.txt"] = README_TEXT.encode("utf-8")
    if audit_bytes is not None:
        payload_files["audit-log.json"] = audit_bytes
    if diff_bytes is not None:
        payload_files["baseline-diff.json"] = diff_bytes

    original_digests = {
        "base": _sha256(originals["trace-model.json"]),
        "extended": _sha256(originals["trace-model.extended.json"]),
        "hierarchy": _sha256(originals["hierarchy-overlay.json"]),
    }
    packaged_digests = {
        "base": _sha256(sanitized_bytes["trace-model.json"]),
        "extended": _sha256(sanitized_bytes["trace-model.extended.json"]),
        "hierarchy": _sha256(sanitized_bytes["hierarchy-overlay.json"]),
    }
    artifacts_info: list[dict[str, Any]] = []
    for filename in MODEL_FILENAMES:
        key = MODEL_ARTIFACT_KEYS[filename]
        stats = sanitized_stats[filename]
        artifacts_info.append(
            {
                "name": filename,
                "artifactKey": key,
                "role": MODEL_ROLES[filename],
                "originalSha256": original_digests[key],
                "originalSizeBytes": len(originals[filename]),
                "packagedPath": filename,
                "packagedSha256": packaged_digests[key],
                "packagedSizeBytes": len(sanitized_bytes[filename]),
                "codeContentsOmitted": bool(stats["fieldsReplaced"]),
                "codeContentsFieldsReplaced": stats["fieldsReplaced"],
                "codeContentsEntriesRemoved": stats["entriesRemoved"],
            }
        )
    removed_by_model = {filename: sanitized_stats[filename]["entriesRemoved"] for filename in MODEL_FILENAMES}
    removed_total = sum(removed_by_model.values())
    fields_total = sum(sanitized_stats[filename]["fieldsReplaced"] for filename in MODEL_FILENAMES)

    # Optional CI verification projection (only when the extended model carries
    # ``verification``).  Raw JUnit/metadata/stdout/stderr are never copied into
    # the package; only the bounded self-reported summary and raw artifact
    # hashes are surfaced, with explicit trust fields.
    verification_meta: Optional[dict[str, Any]] = None
    verification_limitations: list[str] = []
    raw_verification = extended_original.get("verification")
    if raw_verification is not None:
        summarized_verification = _summarize_model_verification(raw_verification)
        if summarized_verification is not None:
            verification_meta = dict(summarized_verification)
            verification_meta["rawJunitIncluded"] = False
            verification_meta["rawLogsIncluded"] = False
            verification_meta["note"] = (
                "验证结果来自自报 CI 工件（self-reported-ci-artifact）；平台未验证工件来源、签名或 CI 运行真实性，"
                "原始 JUnit、元数据与 stdout/stderr 未纳入本审阅包，仅展示所报告测试的执行状态与原始工件哈希。"
            )
            verification_limitations = [
                "新增 verification 口径来自自报 CI 工件（self-reported-ci-artifact）：平台未验证工件来源、签名或 CI 运行真实性；仅展示所报告测试的执行状态，不代表需求已被充分验证、测试通过或符合适航/合规要求。",
                "verification 不计入 codeLocations、标注覆盖率（coveragePct）、缺口或孤立引用统计；@verifies 是独立的验证口径，不是 @satisfies 实现锚点。",
            ]

    def count_list(value: Any) -> int:
        return len(value) if isinstance(value, list) else 0

    statistics = {
        "matrixRows": matrix_rows,
        "requirementsByLevel": dict(sorted(by_level.items())),
        "codeLocations": count_list(base.get("codeLocations")),
        "gaps": count_list(base.get("gaps")),
        "orphans": count_list(base.get("orphans")),
        "issues": count_list(base.get("issues")),
        "traceGaps": count_list(hierarchy_trace_gaps(extended)),
        "codeContentFieldsRemoved": fields_total,
        "codeContentEntriesRemovedTotal": removed_total,
        "codeContentEntriesRemovedByModel": removed_by_model,
        "sourceCodeTextIncluded": False,
        "requirementTextIncluded": True,
        "auditEvents": audit_info.get("eventCount", 0) if audit_info.get("included") else 0,
        "baselineDiffIncluded": diff_bytes is not None,
    }
    if verification_meta is not None:
        statistics["verification"] = {
            "overallStatus": verification_meta.get("overallStatus"),
            "status": verification_meta.get("status"),
            "trust": verification_meta.get("trust"),
            "signatureVerified": verification_meta.get("signatureVerified"),
            "reportSha256": verification_meta.get("reportSha256"),
            "metadataSha256": verification_meta.get("metadataSha256"),
            "sourceDigest": verification_meta.get("sourceDigest"),
            "run": verification_meta.get("run"),
            "summary": verification_meta.get("summary"),
        }

    base_stats_view = _numeric_stats(base.get("stats"))
    hierarchy_stats_view = _numeric_stats((extended.get("hierarchy") or {}).get("stats") if isinstance(extended.get("hierarchy"), Mapping) else None)

    def assemble(contents: list[dict[str, Any]]) -> dict[str, Any]:
        optional = {
            name: (name in payload_files)
            for name in ("audit-log.json", "baseline-diff.json")
        }
        all_names = sorted(set(payload_files) | {"summary.html", "manifest.json", "SHA256SUMS.txt"})
        manifest: dict[str, Any] = {
            "schemaVersion": SCHEMA_VERSION,
            "packageType": PACKAGE_TYPE,
            "packageVersion": PACKAGE_VERSION,
            "formatVersion": 1,
            "readOnly": True,
            "readOnlyAnalysis": True,
            "certified": False,
            "signed": False,
            "approval": False,
            "eSign": False,
            "notice": NOTICE_ZH,
            "noticeEn": NOTICE_EN,
            "project": project_meta,
            "evidence": evidence_meta,
            "scope": {
                "source": source_scope,
                "requirementSnapshot": snapshot_scope,
                "modelSchemaVersion": _text(base.get("schemaVersion")),
                "extendedSchemaVersion": _text(extended.get("schemaVersion")),
                "hierarchySchemaVersion": _text(overlay.get("schemaVersion")),
                "hasHierarchy": isinstance(extended.get("hierarchy"), Mapping) and isinstance(extended.get("hierarchy"), dict) and bool(extended.get("hierarchy")),
                "demo": base.get("demo") if isinstance(base.get("demo"), bool) else None,
            },
            "codeContentsOmitted": True,
            "redaction": {
                "codeContents": {
                    "mode": "omitted",
                    "replacement": "{}",
                    "fieldsRemoved": fields_total,
                    "entriesRemoved": removed_total,
                    "entriesRemovedByModel": removed_by_model,
                    "sourceTextIncluded": False,
                    "note": "所有 codeContents 值替换为空对象 {}；原始模型制品保留在证据目录中、未写入本包。",
                },
                "requirementTextIncluded": True,
                "baselineDiffContainsRequirementText": diff_bytes is not None,
                "auditLogIncluded": audit_info.get("included", False),
            },
            "originalArtifactDigests": original_digests,
            "packagedArtifactDigests": packaged_digests,
            "origins": {
                "algorithm": "SHA256",
                "meaning": "byte-integrity-only; not an origin signature or trusted timestamp",
                "artifacts": artifacts_info,
            },
            "contents": contents,
            "files": all_names,
            "contentSummary": {
                "fileCount": len(all_names),
                "payloadFileCount": len(contents),
                "envelopeFiles": ["manifest.json", "SHA256SUMS.txt"],
                "matrixRowCount": matrix_rows,
                "auditLogIncluded": bool(optional["audit-log.json"]),
                "baselineDiffIncluded": bool(optional["baseline-diff.json"]),
                "optionalFiles": sorted(k for k, present in optional.items() if present),
            },
            "statistics": statistics,
            "baseModelStats": base_stats_view,
            "hierarchyStats": hierarchy_stats_view,
            "auditLog": audit_info,
            "checksumManifest": {
                "path": "SHA256SUMS.txt",
                "algorithm": "SHA256",
                "lineFormat": "<64-hex-sha256><two spaces><relative path>",
                "selfExcluded": True,
                "includesManifest": True,
                "sorted": True,
            },
            "selfDigest": {
                "path": "manifest.json",
                "embeddedInManifest": False,
                "coveredBy": "SHA256SUMS.txt",
                "note": "manifest.json cannot embed its own SHA-256; SHA256SUMS.txt lists it.",
            },
            "limitations": list(_LIMITATIONS) + list(verification_limitations),
        }
        if compare_meta is not None:
            manifest["compareTo"] = compare_meta
        if verification_meta is not None:
            manifest["verification"] = verification_meta
        return manifest

    # Build a provisional manifest (summary placeholder) so the HTML report can
    # read the same facts as manifest.json; then finalize real digests.
    placeholder_contents = [
        _payload_entry(
            name, data, roles[name][0], roles[name][1], roles[name][2]
        )
        for name, data in sorted(payload_files.items())
    ]
    placeholder_contents.append(
        _payload_entry("summary.html", b"", roles["summary.html"][0], roles["summary.html"][1], roles["summary.html"][2])
    )
    placeholder_contents.sort(key=lambda item: item["path"])
    provisional_manifest = assemble(placeholder_contents)
    summary_bytes = _render_summary_html(provisional_manifest, base, extended)
    payload_files["summary.html"] = summary_bytes
    final_contents = [
        _payload_entry(name, data, roles[name][0], roles[name][1], roles[name][2])
        for name, data in sorted(payload_files.items())
    ]
    manifest = assemble(final_contents)
    manifest_bytes = _json_bytes(manifest)

    all_files = dict(payload_files)
    all_files["manifest.json"] = manifest_bytes
    sums = _checksum_manifest(all_files)
    all_files["SHA256SUMS.txt"] = sums
    zip_bytes = _zip_package(all_files)
    return zip_bytes, manifest


def hierarchy_trace_gaps(extended: Mapping[str, Any]) -> Any:
    hierarchy = extended.get("hierarchy")
    return hierarchy.get("traceGaps") if isinstance(hierarchy, Mapping) else None


def _numeric_stats(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {}
    return {
        str(k): v
        for k, v in sorted(raw.items())
        if isinstance(v, (int, float, str)) and not isinstance(v, (bool, float)) or (isinstance(v, float) and v == v)
    }


# ---------------------------------------------------------------------------
# Independent verification helper / CLI
# ---------------------------------------------------------------------------


_SAFE_ENTRY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_SUM_LINE_RE = re.compile(r"^([0-9a-f]{64})  ([A-Za-z0-9][A-Za-z0-9._-]*)$")
_REQUIRED_ENTRIES = {
    "manifest.json",
    "SHA256SUMS.txt",
    "trace-model.json",
    "trace-model.extended.json",
    "hierarchy-overlay.json",
    "traceability-matrix.csv",
    "summary.html",
    "README.txt",
}
_OPTIONAL_ENTRIES = {"audit-log.json", "baseline-diff.json"}


def _has_nonempty_code_contents(value: Any) -> bool:
    """Detect any non-empty ``codeContents`` value left in a packaged model.

    @satisfies TW-LLR-085
    """

    if isinstance(value, Mapping):
        for key, child in value.items():
            if key == "codeContents" and child:
                return True
            if _has_nonempty_code_contents(child):
                return True
    elif isinstance(value, list):
        for item in value:
            if _has_nonempty_code_contents(item):
                return True
    return False


def verify_review_package(data: bytes) -> dict[str, Any]:
    """Independently re-check ZIP entry safety, SHA256SUMS, manifest digests and flags.

    This checks internal byte integrity and package policy flags.  It does not
    and cannot verify the provenance, signer, authoritativeness or correctness
    of the evidence (the package is explicitly unsigned, uncertified analysis
    evidence).  Raises :class:`ReviewPackageError` with a stable code on any
    mismatch; returns a small summary dict on success.

    @satisfies TW-LLR-085
    """

    if not isinstance(data, (bytes, bytearray)):
        raise ReviewPackageError("invalid-input", "verify_review_package 需要 bytes")
    try:
        archive = zipfile.ZipFile(io.BytesIO(bytes(data)))
        infos = archive.infolist()
    except (zipfile.BadZipFile, OSError):
        raise ReviewPackageError("invalid-zip", "不是有效的 ZIP 归档") from None
    names: list[str] = []
    files: dict[str, bytes] = {}
    try:
        for info in infos:
            name = info.filename
            if info.is_dir() or not _SAFE_ENTRY_RE.fullmatch(name) or name in (".", ".."):
                raise ReviewPackageError("unsafe-entry", f"不安全的 ZIP 条目：{name!r}")
            if name in files:
                raise ReviewPackageError("duplicate-entry", f"重复的 ZIP 条目：{name}")
            names.append(name)
            try:
                files[name] = archive.read(info)
            except (zipfile.BadZipFile, OSError, RuntimeError):
                raise ReviewPackageError("corrupt-entry", f"ZIP 条目损坏或无法读取：{name}") from None
    finally:
        archive.close()
    if names != sorted(names):
        raise ReviewPackageError("unsorted-entries", "ZIP 条目未按名称排序")
    missing = sorted(_REQUIRED_ENTRIES - set(files))
    if missing:
        raise ReviewPackageError("missing-entry", "缺少必需条目：" + ", ".join(missing))
    unexpected = sorted(set(files) - _REQUIRED_ENTRIES - _OPTIONAL_ENTRIES)
    if unexpected:
        raise ReviewPackageError("unexpected-entry", "存在未声明的条目：" + ", ".join(unexpected))

    # 1) SHA256SUMS.txt covers every other file, sorted, no gaps/duplicates.
    try:
        sums_text = files["SHA256SUMS.txt"].decode("utf-8")
    except UnicodeDecodeError:
        raise ReviewPackageError("checksum-format", "SHA256SUMS.txt 不是 UTF-8") from None
    listed: dict[str, str] = {}
    for line_no, line in enumerate(sums_text.splitlines(), 1):
        if not line:
            raise ReviewPackageError("checksum-format", f"SHA256SUMS.txt 第 {line_no} 行为空")
        match = _SUM_LINE_RE.match(line)
        if match is None:
            raise ReviewPackageError("checksum-format", f"SHA256SUMS.txt 第 {line_no} 行格式无效")
        digest, path = match.group(1), match.group(2)
        if path in listed:
            raise ReviewPackageError("checksum-format", f"SHA256SUMS.txt 重复列出：{path}")
        if path == "SHA256SUMS.txt":
            raise ReviewPackageError("checksum-format", "SHA256SUMS.txt 不得列出自身")
        listed[path] = digest
    expected_listed = set(files) - {"SHA256SUMS.txt"}
    if set(listed) != expected_listed:
        missing_sum = sorted(expected_listed - set(listed))
        extra_sum = sorted(set(listed) - expected_listed)
        raise ReviewPackageError(
            "checksum-coverage",
            "SHA256SUMS.txt 条目与包内文件不一致"
            + (f"；缺少 {missing_sum}" if missing_sum else "")
            + (f"；多出 {extra_sum}" if extra_sum else ""),
        )
    sum_paths = [m.group(2) for m in (_SUM_LINE_RE.match(line) for line in sums_text.splitlines()) if m]
    if sum_paths != sorted(sum_paths):
        raise ReviewPackageError("checksum-format", "SHA256SUMS.txt 条目未排序")
    for path, digest in listed.items():
        if _sha256(files[path]) != digest:
            raise ReviewPackageError("checksum-mismatch", f"文件 SHA-256 不匹配：{path}", artifact=path)

    # 2) Manifest schema/flags/digests.
    try:
        manifest = json.loads(files["manifest.json"].decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError):
        raise ReviewPackageError("manifest-invalid", "manifest.json 不是有效 JSON") from None
    if not isinstance(manifest, dict):
        raise ReviewPackageError("manifest-invalid", "manifest.json 顶层不是对象")
    if manifest.get("schemaVersion") != SCHEMA_VERSION:
        raise ReviewPackageError("manifest-schema", "manifest.json schemaVersion 不匹配")
    if manifest.get("packageType") != PACKAGE_TYPE:
        raise ReviewPackageError("manifest-schema", "manifest.json packageType 不匹配")
    if not (
        manifest.get("readOnlyAnalysis") is True
        and manifest.get("readOnly") is True
        and manifest.get("certified") is False
        and manifest.get("signed") is False
        and manifest.get("approval") is False
        and manifest.get("eSign") is False
        and manifest.get("codeContentsOmitted") is True
    ):
        raise ReviewPackageError("manifest-flags", "只读/未认证/脱敏标志不符合约定")
    contents = manifest.get("contents")
    if not isinstance(contents, list):
        raise ReviewPackageError("manifest-content", "manifest.json contents 不是数组")
    seen_content: set[str] = set()
    for entry in contents:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise ReviewPackageError("manifest-content", "manifest.json contents 条目无效")
        path = entry["path"]
        if path in seen_content:
            raise ReviewPackageError("manifest-content", f"manifest.json contents 重复：{path}")
        seen_content.add(path)
        if path not in files or path in ("manifest.json", "SHA256SUMS.txt"):
            raise ReviewPackageError("manifest-content", f"manifest.json contents 指向未知/信封文件：{path}")
        if entry.get("sha256") != _sha256(files[path]) or entry.get("sizeBytes") != len(files[path]):
            raise ReviewPackageError("manifest-content", f"manifest.json contents 摘要/大小与实际不符：{path}", artifact=path)
    expected_content = set(files) - {"manifest.json", "SHA256SUMS.txt"}
    if seen_content != expected_content:
        raise ReviewPackageError("manifest-content", "manifest.json contents 未完整列出所有数据文件")
    if manifest.get("files") != sorted(files):
        raise ReviewPackageError("manifest-content", "manifest.json files 清单与实际 ZIP 条目不一致")
    packaged_digests = manifest.get("packagedArtifactDigests")
    if not isinstance(packaged_digests, dict):
        raise ReviewPackageError("manifest-content", "manifest.json 缺少 packagedArtifactDigests")
    for key, filename in (("base", "trace-model.json"), ("extended", "trace-model.extended.json"), ("hierarchy", "hierarchy-overlay.json")):
        if packaged_digests.get(key) != _sha256(files[filename]):
            raise ReviewPackageError("manifest-content", f"packagedArtifactDigests.{key} 与包内文件不符")
        if not isinstance((manifest.get("originalArtifactDigests") or {}).get(key), str) or not re.fullmatch(r"[0-9a-f]{64}", manifest["originalArtifactDigests"][key]):
            raise ReviewPackageError("manifest-content", f"originalArtifactDigests.{key} 缺失或格式无效")
    stats = manifest.get("statistics") if isinstance(manifest.get("statistics"), dict) else {}
    try:
        matrix_text = files["traceability-matrix.csv"].decode("utf-8-sig")
        matrix_rows = list(csv.reader(io.StringIO(matrix_text)))
    except UnicodeDecodeError:
        raise ReviewPackageError("manifest-content", "traceability-matrix.csv 不是有效 UTF-8") from None
    if not matrix_rows or tuple(matrix_rows[0]) != CSV_COLUMNS:
        raise ReviewPackageError("manifest-content", "traceability-matrix.csv 表头不符合约定")
    data_rows = matrix_rows[1:]
    if stats.get("matrixRows") != len(data_rows):
        raise ReviewPackageError("manifest-content", "statistics.matrixRows 与 CSV 行数不一致")
    level_counts: dict[str, int] = {}
    for row in data_rows:
        if len(row) != len(CSV_COLUMNS):
            raise ReviewPackageError("manifest-content", "traceability-matrix.csv 列数不一致")
        level_counts[row[0]] = level_counts.get(row[0], 0) + 1
    if stats.get("requirementsByLevel") != dict(sorted(level_counts.items())):
        raise ReviewPackageError("manifest-content", "statistics.requirementsByLevel 与 CSV 不一致")

    # 3) Models carry no source text in codeContents.
    for filename in MODEL_FILENAMES:
        try:
            model = json.loads(files[filename].decode("utf-8"), parse_constant=_reject_constant)
        except (UnicodeDecodeError, ValueError):
            raise ReviewPackageError("model-invalid", f"包内模型不是有效 JSON：{filename}", artifact=filename) from None
        if not isinstance(model, dict):
            raise ReviewPackageError("model-invalid", f"包内模型顶层不是对象：{filename}", artifact=filename)
        if _has_nonempty_code_contents(model):
            raise ReviewPackageError("code-contents-leak", f"包内模型仍含非空 codeContents：{filename}", artifact=filename)
    if "baseline-diff.json" in files and not isinstance(manifest.get("compareTo"), dict):
        raise ReviewPackageError("manifest-content", "包含 baseline-diff.json 但 manifest 无 compareTo")
    if "audit-log.json" in files and not (isinstance(manifest.get("auditLog"), dict) and manifest["auditLog"].get("included") is True):
        raise ReviewPackageError("manifest-content", "包含 audit-log.json 但 manifest.auditLog 未声明")
    return {
        "ok": True,
        "schemaVersion": manifest["schemaVersion"],
        "projectId": (manifest.get("project") or {}).get("id"),
        "evidenceRevisionId": (manifest.get("evidence") or {}).get("id"),
        "files": sorted(files),
        "fileCount": len(files),
        "manifest": manifest,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Verify a review package ZIP from the command line; exit 0/2 with stable error codes.

    @satisfies TW-LLR-085
    """

    parser = argparse.ArgumentParser(
        prog="python -m traceweave_platform.review_package",
        description="Verify a TraceWeave review quality package (SHA256SUMS + manifest integrity; not a signature check).",
    )
    parser.add_argument("--verify", metavar="ZIP", required=True, help="path to a review package ZIP")
    args = parser.parse_args(argv)
    try:
        data = Path(args.verify).read_bytes()
        result = verify_review_package(data)
    except OSError:
        print("review_package: read-error: cannot read ZIP", file=sys.stderr)
        return 2
    except ReviewPackageError as exc:
        print(f"review_package: {exc.code}: {exc.message}", file=sys.stderr)
        return 2
    summary = {key: result[key] for key in ("ok", "schemaVersion", "projectId", "evidenceRevisionId", "fileCount", "files")}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
