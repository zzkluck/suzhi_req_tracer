"""Read-only, deterministic coverage & gap workbench for TraceWeave (R4).

Pure standard-library domain layer over an immutable ``traceweave/v1``
canonical model (base-only or extended with a ``hierarchy`` overlay).  It
never mutates the input, never writes to source/requirements/audit state and
never computes a single "quality score".

The stable output schema is ``traceweave.coverage-workbench/v1``.  See
``platform/docs/COVERAGE.md`` for the full contract.  In short:

* A — LLR annotation coverage: LLR requirement IDs with >= 1 valid linked
  ``@satisfies`` code anchor.  This is *not* verification or approval.
* B — declared gaps: LLR requirement IDs with no valid code anchor.
* C — orphan references: source annotations whose ID is not a defined
  requirement; listed separately and never counted as requirements.
* D — hierarchy traceability gaps: from ``hierarchy.traceGaps`` only; never
  changes LLR coverage.  A base-only model is reported as not-present rather
  than as "zero gaps".
* E — test / execution evidence: reported as not-collected unless the model
  actually carries a GTest projection; no pass rate is invented.

Public API
----------
``derive_coverage_workbench(model, *, view="all", query="", level=None,
limit=100, offset=0)``
    Return a ``traceweave.coverage-workbench/v1`` dictionary.
``CoverageError``
    ``ValueError`` subclass with stable ``code`` / ``message`` / ``path``.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional

__all__ = [
    "SCHEMA_VERSION", "VIEWS", "LEVELS", "MAX_LIMIT", "MAX_QUERY", "CoverageError",
    "derive_coverage_workbench", "prepare_coverage_workbench", "query_coverage_workbench",
]

SCHEMA_VERSION = "traceweave.coverage-workbench/v1"
VIEWS = ("all", "annotated", "gaps", "orphan-references", "traceability-gaps")
LEVELS = ("TOP", "HLR", "LLR")
_LEVEL_ORDER = {"TOP": 0, "HLR": 1, "LLR": 2}
MAX_LIMIT = 200
DEFAULT_LIMIT = 100
MAX_QUERY = 200

DISCLAIMER = "标注覆盖≠验证通过；只读分析，不是适航批准"
NOT_COLLECTED_NOTE = "当前证据模型未包含测试执行投影"
ORPHAN_NOTE = "源码引用了需求快照中未定义的 ID；不是需求行，不计入覆盖率、缺口或总需求数"
NOTES = [
    "口径 A 标注覆盖：LLR 需求中存在至少一个有效 @satisfies 代码锚点；仅表示标注存在，不代表需求实现正确或验证通过。",
    "口径 B 声明缺口：LLR 需求没有任何有效 @satisfies 代码锚点；不评价需求文本、代码实现或测试充分性。",
    "口径 C 孤立引用：源码标注引用了需求快照中未定义的 ID；独立列出，不是需求行，不计入覆盖、缺口或总需求数。",
    "口径 D 层间缺口：仅来自 hierarchy.traceGaps 的层间追溯缺口；不改变 LLR 标注覆盖率；未提供层间数据不代表零缺口。",
    "口径 E 测试/执行证据：模型没有 GTest 执行投影时显示未采集/不适用；即使有计数也不构成验证充分性结论或通过率。",
    "不提供单一质量分或合规率；标注覆盖≠验证通过；只读分析，不是适航批准。",
]


class CoverageError(ValueError):
    """Stable whole-call failure for invalid model data or invalid options.
    @satisfies TW-LLR-071
    """

    def __init__(self, code: str, message: str, *, path: Optional[str] = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.path = path

    def __str__(self) -> str:
        if self.path:
            return f"{self.code} at {self.path}: {self.message}"
        return f"{self.code}: {self.message}"


# ---------------------------------------------------------------------------
# Validation / normalization helpers
# ---------------------------------------------------------------------------


def _fail(code: str, message: str, path: Optional[str] = None) -> None:
    raise CoverageError(code, message, path=path)


def _mapping(value: Any, path: str, code: str = "INVALID_MODEL") -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        _fail(code, "必须是 JSON 对象", path)
    return value


def _list(value: Any, path: str, code: str = "INVALID_MODEL") -> list[Any]:
    if not isinstance(value, list):
        _fail(code, "必须是数组", path)
    return value


def _text(value: Any, path: str, *, required_nonempty: bool = False) -> str:
    if value is None:
        if required_nonempty:
            _fail("INVALID_MODEL", "缺少必填字符串", path)
        return ""
    if not isinstance(value, str):
        _fail("INVALID_MODEL", "必须是字符串", path)
    if required_nonempty and not value.strip():
        _fail("INVALID_MODEL", "字符串不能为空", path)
    return value


def _opt_text(value: Any, path: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        _fail("INVALID_MODEL", "必须是字符串或 null", path)
    return value


def _opt_line(value: Any, path: str) -> Optional[int]:
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        _fail("INVALID_MODEL", "行号必须是整数或 null", path)
    return value


def _opt_int_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (str, int)):
        return str(value)
    return None


def _validate_options(view: Any, query: Any, level: Any, limit: Any, offset: Any) -> tuple[str, str, Optional[str], int, int]:
    """
    @satisfies TW-LLR-071
    """
    if not isinstance(view, str) or view not in VIEWS:
        _fail("INVALID_VIEW", "view 只支持 " + ", ".join(VIEWS), "view")
    if not isinstance(query, str):
        _fail("INVALID_QUERY", "query 必须是字符串", "query")
    normalized_query = query.strip()
    if len(normalized_query) > MAX_QUERY:
        _fail("INVALID_QUERY", f"query 去除首尾空白后不能超过 {MAX_QUERY} 个字符", "query")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in normalized_query):
        _fail("INVALID_QUERY", "query 不能包含控制字符", "query")
    if level is not None:
        if not isinstance(level, str) or level not in LEVELS:
            _fail("INVALID_LEVEL", "level 只支持 TOP、HLR、LLR", "level")
    if not isinstance(limit, int) or isinstance(limit, bool) or not (1 <= limit <= MAX_LIMIT):
        _fail("INVALID_LIMIT", f"limit 必须是 1..{MAX_LIMIT} 的整数", "limit")
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        _fail("INVALID_OFFSET", "offset 必须是非负整数", "offset")
    return view, normalized_query, level, limit, offset


def _coverage_pct(annotated: int, total: int) -> float:
    """Mirror engine.traceweave_engine.models.coverage_percentage (half-up, 1 dp).
    @satisfies TW-LLR-067
    """
    if total <= 0:
        return 0.0
    value = (Decimal(annotated) * Decimal(100) / Decimal(total)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return float(value)


def _matches(query: str, *fields: Any) -> bool:
    """
    @satisfies TW-LLR-072
    """
    if not query:
        return True
    needle = query.casefold()
    for value in fields:
        if isinstance(value, str) and needle in value.casefold():
            return True
    return False


# ---------------------------------------------------------------------------
# Requirement / hierarchy normalization
# ---------------------------------------------------------------------------


def _base_requirement(raw: Any, path: str) -> dict[str, Any]:
    """
    @satisfies TW-LLR-067
    """
    item = _mapping(raw, path)
    rid = _text(item.get("id"), path + ".id", required_nonempty=True)
    title = _text(item.get("title"), path + ".title")
    text = _text(item.get("text"), path + ".text")
    source_raw = item.get("source")
    source: Mapping[str, Any] = {}
    if source_raw is not None:
        source = _mapping(source_raw, path + ".source")
    status = source.get("status") if isinstance(source.get("status"), str) else None
    if status is None and isinstance(item.get("status"), str):
        status = item["status"]
    module = source.get("module") if isinstance(source.get("module"), str) else None
    if module is None and isinstance(item.get("module"), str):
        module = item["module"]
    source_file = source.get("file") if isinstance(source.get("file"), str) else None
    direct_level = item.get("level")
    explicit_level: Optional[str] = None
    if direct_level is not None:
        if not isinstance(direct_level, str) or direct_level.upper() not in LEVELS:
            _fail("INVALID_MODEL", "level 必须是 TOP、HLR 或 LLR", path + ".level")
        explicit_level = direct_level.upper()
    return {
        "id": rid,
        "title": title,
        "text": text,
        "status": status,
        "module": module,
        "sourceFile": source_file,
        "explicitLevel": explicit_level,
        "source": source,
    }


def _hierarchy_requirement(raw: Any, path: str) -> dict[str, Any]:
    item = _mapping(raw, path)
    rid = _text(item.get("id"), path + ".id", required_nonempty=True)
    level_raw = item.get("level")
    if not isinstance(level_raw, str) or level_raw.upper() not in LEVELS:
        _fail("INVALID_MODEL", "层间需求 level 必须是 TOP、HLR 或 LLR", path + ".level")
    parsed = _base_requirement(item, path)
    parsed["explicitLevel"] = level_raw.upper()
    parsed["level"] = level_raw.upper()
    return parsed


def _hierarchy(model: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and normalize the optional hierarchy overlay.

    Availability requires actual layer data (requirements/links/traceGaps).
    Missing, empty or metadata-only overlays are ``not-present`` — never
    reported as zero trace gaps.
    @satisfies TW-LLR-069
    """
    unavailable = {
        "available": False,
        "status": "not-present",
        "message": "未提供层间数据",
        "links": None,
        "traceGaps": None,
        "issues": None,
        "requirements": None,
    }
    if "hierarchy" not in model or model.get("hierarchy") is None:
        return {"available": False, "summary": unavailable, "requirements": [], "links": [], "traceGaps": []}
    h = _mapping(model.get("hierarchy"), "hierarchy")
    reqs_raw = _list(h.get("requirements", []), "hierarchy.requirements")
    links_raw = _list(h.get("links", []), "hierarchy.links")
    gaps_raw = _list(h.get("traceGaps", []), "hierarchy.traceGaps")
    issues_raw = _list(h.get("issues", []), "hierarchy.issues")
    if not reqs_raw and not links_raw and not gaps_raw:
        return {"available": False, "summary": unavailable, "requirements": [], "links": [], "traceGaps": []}

    requirements: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(reqs_raw):
        parsed = _hierarchy_requirement(raw, f"hierarchy.requirements[{index}]")
        if parsed["id"] in seen:
            _fail("INVALID_MODEL", "层间需求 ID 重复", f"hierarchy.requirements[{index}].id")
        seen.add(parsed["id"])
        requirements.append(parsed)

    links: list[dict[str, str]] = []
    for index, raw in enumerate(links_raw):
        item = _mapping(raw, f"hierarchy.links[{index}]")
        upstream = _text(item.get("upstreamId"), f"hierarchy.links[{index}].upstreamId", required_nonempty=True)
        downstream = _text(item.get("downstreamId"), f"hierarchy.links[{index}].downstreamId", required_nonempty=True)
        links.append({"upstreamId": upstream, "downstreamId": downstream})

    return {
        "available": True,
        "summary": {
            "available": True,
            "status": "present",
            "links": len(links),
            "traceGaps": len(gaps_raw),
            "issues": len(issues_raw),
            "requirements": len(requirements),
        },
        "requirements": requirements,
        "links": links,
        "traceGaps": gaps_raw,
    }


def _test_evidence(model: Mapping[str, Any]) -> dict[str, Any]:
    """Optional GTest facts; never derive pass rates or verification status.
    @satisfies TW-LLR-070
    """
    raw = model.get("tests")
    if raw is None:
        return {"status": "not-collected", "note": NOT_COLLECTED_NOTE}
    if not isinstance(raw, Mapping):
        _fail("INVALID_MODEL", "tests 必须是对象", "tests")
    cases = model.get("testCases")
    runs = model.get("testRuns")
    if cases is not None:
        _list(cases, "testCases")
    if runs is not None:
        _list(runs, "testRuns")
    if not raw or (not isinstance(cases, list) or not cases) and (not isinstance(runs, list) or not runs):
        return {"status": "not-collected", "note": NOT_COLLECTED_NOTE}
    case_count = len(cases) if isinstance(cases, list) else 0
    run_count = len(runs) if isinstance(runs, list) else 0
    accepted = 0
    if isinstance(runs, list):
        accepted = sum(1 for run in runs if isinstance(run, Mapping) and run.get("accepted") is True)
    snapshot_id: Optional[str] = None
    collection = raw.get("collection")
    if isinstance(collection, Mapping) and isinstance(collection.get("snapshotId"), str):
        snapshot_id = collection["snapshotId"]
    return {
        "status": "available",
        "note": "模型包含 GTest 执行事实计数；仅展示已采集数量，不代表验证通过、验证充分性或适航批准，不计算通过率。",
        "snapshotId": snapshot_id,
        "cases": case_count,
        "runs": run_count,
        "acceptedRuns": accepted,
    }


VERIFICATION_NOTES = [
    "验证口径独立于标注覆盖（A–E）：@verifies 静态链接与测试执行结果不计入 codeLocations、实现覆盖率、缺口或总需求数，也不改变 A–E 的任何数值。",
    "只有存在静态 @verifies 链接且全部映射用例均为 passed 的需求才标记为 passed；failed、error、skipped、未映射或未采集绝不显示为 passed。",
    "unmapped 表示测试已采集但该需求没有静态 @verifies 链接；no-tests 表示已采集运行但没有任何用例；pending 表示有静态链接但缺少映射执行结果或仅有 skipped；not-collected 表示模型未包含测试执行投影。",
]
VERIFICATION_DISCLAIMER = (
    "验证结果来自自报 CI 工件（self-reported-ci-artifact），平台未验证工件来源或签名；"
    "仅表示所报告测试的执行状态，不代表验证充分性、合规批准或适航结论。"
)
_VERIFICATION_OVERVIEW_KEYS = (
    "present",
    "schemaVersion",
    "status",
    "overallStatus",
    "collected",
    "trust",
    "signatureVerified",
    "trustStatement",
    "run",
    "reportSha256",
    "junitSha256",
    "metadataSha256",
    "sourceDigest",
    "commit",
    "generatedAt",
    "workflow",
    "runId",
    "runAttempt",
    "job",
    "producer",
    "summary",
    "counts",
)


def _verification_projection(
    raw: Any, ordered_requirement_ids: list[str]
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, Any]]:
    """Project the optional model ``verification`` object onto requirement rows.

    This is a *separate* verification perspective: it never touches the A–E
    annotation-coverage numbers, anchors, gaps or orphan references.  An
    unknown/malformed model status is treated conservatively (never ``passed``).
    """

    from .verification import summarize_model_verification

    if not isinstance(raw, Mapping):
        _fail("INVALID_MODEL", "verification 必须是对象", "verification")
    base = summarize_model_verification(raw)
    if base is None:  # pragma: no cover - raw is a Mapping here
        _fail("INVALID_MODEL", "verification 必须是对象", "verification")
    requirement_ids = set(ordered_requirement_ids)
    links_raw = raw.get("links")
    links = [item for item in links_raw if isinstance(item, Mapping)] if isinstance(links_raw, list) else []
    cases_raw = raw.get("cases")
    cases = [item for item in cases_raw if isinstance(item, Mapping)] if isinstance(cases_raw, list) else []

    linked: dict[str, set[str]] = {}
    for link in links:
        rid = link.get("requirementId")
        if not isinstance(rid, str) or rid not in requirement_ids:
            continue
        test_id = link.get("testId")
        linked.setdefault(rid, set())
        if isinstance(test_id, str) and test_id:
            linked[rid].add(test_id)
    raw_summary = raw.get("summary")
    if isinstance(raw_summary, Mapping):
        mapped_reqs = raw_summary.get("mappedRequirements")
        if isinstance(mapped_reqs, list):
            for rid in mapped_reqs:
                if isinstance(rid, str) and rid in requirement_ids:
                    linked.setdefault(rid, set())

    collected = bool(base.get("collected"))
    cases_by_req: dict[str, list[dict[str, Any]]] = {}
    test_counts = {"total": 0, "passed": 0, "failed": 0, "error": 0, "skipped": 0, "mapped": 0, "unmapped": 0}
    for case in cases:
        raw_status = case.get("status")
        # Unknown/missing statuses are never optimistic: count them as error.
        status = raw_status if raw_status in ("passed", "failed", "error", "skipped") else "error"
        raw_duration = case.get("durationSeconds")
        duration: Optional[float] = None
        if isinstance(raw_duration, (int, float)) and not isinstance(raw_duration, bool):
            value = float(raw_duration)
            if value == value and value not in (float("inf"), float("-inf")) and value >= 0:
                duration = value
        test_id = case.get("testId")
        entry = {
            "testId": test_id if isinstance(test_id, str) else "",
            "status": status,
            "durationSeconds": duration,
        }
        test_counts["total"] += 1
        test_counts[status] += 1
        raw_req_ids = case.get("requirementIds")
        req_ids: list[str] = []
        if isinstance(raw_req_ids, list):
            seen_ids: set[str] = set()
            for rid in raw_req_ids:
                if isinstance(rid, str) and rid in requirement_ids and rid not in seen_ids:
                    seen_ids.add(rid)
                    req_ids.append(rid)
        if req_ids:
            test_counts["mapped"] += 1
            for rid in req_ids:
                cases_by_req.setdefault(rid, []).append(dict(entry))
        else:
            test_counts["unmapped"] += 1

    requirement_counts = {
        "total": len(ordered_requirement_ids),
        "passed": 0,
        "failed": 0,
        "pending": 0,
        "unmapped": 0,
        "no-tests": 0,
        "not-collected": 0,
    }
    row_verification: dict[str, dict[str, Any]] = {}
    for rid in ordered_requirement_ids:
        is_linked = rid in linked
        mapped_cases = cases_by_req.get(rid, []) if collected else []
        tests: list[dict[str, Any]] = []
        if not collected:
            status = "not-collected"
        elif mapped_cases:
            statuses = [item["status"] for item in mapped_cases]
            if any(value in ("failed", "error") for value in statuses):
                status = "failed"
            elif all(value == "passed" for value in statuses):
                status = "passed"
            else:
                status = "pending"
            tests = mapped_cases
        elif is_linked:
            status = "pending"
        elif test_counts["total"] == 0:
            status = "no-tests"
        else:
            status = "unmapped"
        requirement_counts[status] += 1
        row_verification[rid] = {
            "status": status,
            "trust": base["trust"],
            "signatureVerified": False,
            "linked": is_linked,
            "mapped": bool(mapped_cases),
            "testIds": [item["testId"] for item in tests],
            "tests": [dict(item) for item in tests],
        }

    counts = {"testCases": test_counts, "requirements": requirement_counts}
    top = dict(base)
    top["counts"] = counts
    top["requirements"] = row_verification
    top["notes"] = list(VERIFICATION_NOTES)
    top["disclaimer"] = VERIFICATION_DISCLAIMER
    overview = {key: top[key] for key in _VERIFICATION_OVERVIEW_KEYS if key in top}
    return top, row_verification, overview


# ---------------------------------------------------------------------------
# Derivation
# ---------------------------------------------------------------------------


def prepare_coverage_workbench(model: Mapping[str, Any]) -> dict[str, Any]:
    """Validate one immutable model once and build its normalized query index.

    The returned object contains only plain values derived from the snapshot:
    sorted requirement rows, full/global summary, sorted orphan groups, trace
    gaps, notes and limitations.  :func:`query_coverage_workbench` can then
    answer any view/search/level/page in O(requirements + anchors) without
    re-reading or re-validating the original model.  Callers must treat the
    prepared mapping as read-only.
    @satisfies TW-LLR-067
    @satisfies TW-LLR-068
    @satisfies TW-LLR-069
    @satisfies TW-LLR-071
    @satisfies TW-LLR-072
    @satisfies TW-LLR-074
    @satisfies TW-LLR-075
    @satisfies TW-LLR-076
    @satisfies TW-LLR-125
    """

    if not isinstance(model, Mapping):
        _fail("INVALID_MODEL", "模型必须是 JSON 对象", "model")
    requirements_raw = _list(model.get("requirements"), "requirements")
    locations_raw = _list(model.get("codeLocations"), "codeLocations")
    orphans_raw = _list(model.get("orphans", []), "orphans")
    _list(model.get("issues", []), "issues")
    _list(model.get("gaps", []), "gaps")

    hierarchy = _hierarchy(model)
    h_available = hierarchy["available"]

    # Effective requirement universe: hierarchy requirements (TOP/HLR/LLR)
    # merged with the base canonical requirements (LLR).  Base-only models use
    # the base requirements with level inferred as LLR.
    base_requirements: list[dict[str, Any]] = []
    seen_base: set[str] = set()
    for index, raw in enumerate(requirements_raw):
        parsed = _base_requirement(raw, f"requirements[{index}]")
        if parsed["id"] in seen_base:
            _fail("INVALID_MODEL", "需求 ID 重复", f"requirements[{index}].id")
        seen_base.add(parsed["id"])
        base_requirements.append(parsed)

    effective: dict[str, dict[str, Any]] = {}
    if h_available:
        for parsed in hierarchy["requirements"]:
            effective[parsed["id"]] = dict(parsed)
    for parsed in base_requirements:
        rid = parsed["id"]
        if rid in effective:
            # Hierarchy metadata is authoritative for layered rows; fill only
            # absent fields from the base canonical entry.
            current = effective[rid]
            for key in ("title", "text", "status", "module", "sourceFile"):
                if current.get(key) in (None, "") and parsed.get(key) not in (None, ""):
                    current[key] = parsed[key]
            continue
        parsed["level"] = parsed["explicitLevel"] or "LLR"
        effective[rid] = parsed
    if h_available:
        for rid, item in effective.items():
            if item.get("level") not in LEVELS:
                _fail("INVALID_MODEL", "无法确定需求层级", f"requirements.{rid}.level")

    requirement_ids = set(effective)

    # Validate hierarchy endpoints now that the requirement universe is known.
    links = hierarchy["links"]
    gaps_raw = hierarchy["traceGaps"]
    adjacency_up: dict[str, set[str]] = {rid: set() for rid in requirement_ids}
    adjacency_down: dict[str, set[str]] = {rid: set() for rid in requirement_ids}
    if h_available:
        for index, link in enumerate(links):
            up, down = link["upstreamId"], link["downstreamId"]
            if up not in requirement_ids or down not in requirement_ids:
                _fail("INVALID_MODEL", "层间链接指向未定义的需求", f"hierarchy.links[{index}]")
            adjacency_down[up].add(down)
            adjacency_up[down].add(up)

    # Normalize trace gaps (hierarchy-only; independent of code anchors).
    trace_gaps: list[dict[str, Any]] = []
    gap_kinds_by_req: dict[str, set[str]] = {}
    if h_available:
        for index, raw in enumerate(gaps_raw):
            path = f"hierarchy.traceGaps[{index}]"
            item = _mapping(raw, path)
            rid = _text(item.get("requirementId"), path + ".requirementId", required_nonempty=True)
            target = effective.get(rid)
            if target is None:
                _fail("INVALID_MODEL", "层间缺口指向未定义的需求", path + ".requirementId")
            missing_raw = item.get("missing")
            if missing_raw not in ("upstream", "downstream"):
                _fail("INVALID_MODEL", "missing 必须是 upstream 或 downstream", path + ".missing")
            missing = str(missing_raw)
            item_level = item.get("level")
            if item_level is None:
                item_level = target["level"]
            elif not isinstance(item_level, str) or item_level not in LEVELS:
                _fail("INVALID_MODEL", "level 必须是 TOP、HLR 或 LLR", path + ".level")
            title = item.get("title") if isinstance(item.get("title"), str) else target["title"]
            reason = item.get("reason") if isinstance(item.get("reason"), str) else ""
            kind = "missing-" + missing
            message = f"{rid}（{item_level}）缺少{'上游' if missing == 'upstream' else '下游'}追溯链接"
            trace_gaps.append(
                {
                    "requirementId": rid,
                    "level": item_level,
                    "title": title,
                    "missing": missing,
                    "kind": kind,
                    "reason": reason,
                    "message": message,
                }
            )
            gap_kinds_by_req.setdefault(rid, set()).add(kind)
        trace_gaps.sort(key=lambda gap: gap["requirementId"])

    # Validate annotations and count valid linked @satisfies anchors per LLR.
    anchors_by_req: dict[str, list[dict[str, Any]]] = {}
    orphan_locations = 0
    valid_locations = 0
    for index, raw in enumerate(locations_raw):
        path = f"codeLocations[{index}]"
        item = _mapping(raw, path)
        status = item.get("status")
        if status not in ("linked", "orphan"):
            _fail("INVALID_MODEL", "status 必须是 linked 或 orphan", path + ".status")
        rid = _text(item.get("requirementId"), path + ".requirementId", required_nonempty=True)
        tag = item.get("tag", "@satisfies")
        if tag is None:
            tag = "@satisfies"
        if not isinstance(tag, str):
            _fail("INVALID_MODEL", "tag 必须是字符串", path + ".tag")
        if status == "orphan":
            orphan_locations += 1
            continue
        target = effective.get(rid)
        if target is None:
            _fail("INVALID_MODEL", "linked 代码锚点指向未定义的需求", path + ".requirementId")
        if target["level"] != "LLR":
            _fail("INVALID_MODEL", "代码锚点只能指向 LLR 需求", path + ".requirementId")
        if tag != "@satisfies":
            continue
        valid_locations += 1
        anchors_by_req.setdefault(rid, []).append(
            {
                "uid": _opt_text(item.get("uid"), path + ".uid"),
                "file": _text(item.get("file"), path + ".file"),
                "symbol": _text(item.get("symbol"), path + ".symbol"),
                "line": _opt_line(item.get("anchorLine"), path + ".anchorLine")
                if item.get("anchorLine") is not None
                else _opt_line(item.get("tagLine"), path + ".tagLine"),
                "evidence": _text(item.get("evidence"), path + ".evidence"),
            }
        )

    # Normalize orphans: grouped by undefined ID; never requirement rows.
    orphan_groups: dict[str, list[dict[str, Any]]] = {}
    for index, raw in enumerate(orphans_raw):
        path = f"orphans[{index}]"
        item = _mapping(raw, path)
        rid = _text(item.get("requirementId"), path + ".requirementId", required_nonempty=True)
        if rid in requirement_ids:
            _fail("INVALID_MODEL", "孤立引用 ID 不应是已定义需求", path + ".requirementId")
        ref = {
            "file": _text(item.get("file"), path + ".file"),
            "symbol": _text(item.get("symbol"), path + ".symbol"),
            "line": _opt_line(item.get("line"), path + ".line"),
            "uid": _opt_text(item.get("uid"), path + ".uid"),
            "evidence": _text(item.get("evidence"), path + ".evidence"),
        }
        orphan_groups.setdefault(rid, []).append(ref)
    if orphan_locations != len(orphans_raw):
        _fail("INVALID_MODEL", "codeLocations 中 orphan 状态条目与 orphans 列表数量不一致", "orphans")

    # Build requirement rows with independent flags per口径.
    project = model.get("project") if isinstance(model.get("project"), Mapping) else {}
    baseline = project.get("baseline") if isinstance(project.get("baseline"), str) else None
    rows: list[dict[str, Any]] = []
    for rid, item in effective.items():
        level_value = item["level"]
        is_llr = level_value == "LLR"
        anchors = sorted(
            anchors_by_req.get(rid, []),
            key=lambda a: (a.get("file") or "", a.get("line") if a.get("line") is not None else -1, a.get("symbol") or "", a.get("uid") or ""),
        )
        anchor_count = len(anchors) if is_llr else 0
        annotated = bool(is_llr and anchor_count > 0)
        has_gap = bool(is_llr and anchor_count == 0)
        row_hierarchy: Optional[dict[str, Any]] = None
        if h_available:
            kinds = sorted(gap_kinds_by_req.get(rid, set()))
            row_hierarchy = {
                "upstream": sorted(adjacency_up.get(rid, set())),
                "downstream": sorted(adjacency_down.get(rid, set())),
                "hasTraceabilityGap": bool(kinds),
                "gapKinds": kinds,
            }
        rows.append(
            {
                "id": rid,
                "level": level_value,
                "title": item.get("title") or "",
                "text": item.get("text") or "",
                "status": item.get("status"),
                "module": item.get("module"),
                "sourceFile": item.get("sourceFile"),
                "baseline": baseline,
                "codeAnchorCount": anchor_count,
                "annotated": annotated,
                "hasGap": has_gap,
                "gapReason": "no-code-anchor" if has_gap else None,
                "anchors": anchors,
                "hierarchy": row_hierarchy,
                "testEvidence": None,
            }
        )
    rows.sort(key=lambda row: (_LEVEL_ORDER[row["level"]], row["id"]))

    # Optional independent verification projection.  Only present when the
    # model actually carries a ``verification`` object; legacy models keep the
    # exact previous output (rows and top-level keys unchanged).
    verification_top: Optional[dict[str, Any]] = None
    verification_rows: dict[str, dict[str, Any]] = {}
    verification_overview: Optional[dict[str, Any]] = None
    if "verification" in model and model.get("verification") is not None:
        verification_top, verification_rows, verification_overview = _verification_projection(
            model.get("verification"), [row["id"] for row in rows]
        )

    # ---- global summary (never filtered by query/view/level/pagination) ----
    by_level = {key: 0 for key in LEVELS}
    for row in rows:
        by_level[row["level"]] += 1
    llr_total = by_level["LLR"]
    annotated_count = sum(1 for row in rows if row["annotated"])
    gap_count = sum(1 for row in rows if row["hasGap"])
    orphan_refs = sum(len(refs) for refs in orphan_groups.values())
    test_evidence = _test_evidence(model)
    summary = {
        "totalRequirements": len(rows),
        "byLevel": by_level,
        "lowLevel": {
            "total": llr_total,
            "annotated": annotated_count,
            "gaps": gap_count,
            "coveragePct": _coverage_pct(annotated_count, llr_total),
        },
        "validLocations": valid_locations,
        "totalAnnotations": len(locations_raw),
        "orphanReferences": orphan_refs,
        "orphanIds": len(orphan_groups),
        "issues": len(model.get("issues", [])),
        "hierarchy": hierarchy["summary"],
        "testEvidence": test_evidence,
        "counts": {
            "all": len(rows),
            "annotated": annotated_count,
            "gaps": gap_count,
            "orphanReferences": orphan_refs,
            "traceabilityGaps": len(trace_gaps) if h_available else None,
        },
        "disclaimer": DISCLAIMER,
    }
    if verification_overview is not None:
        summary["verification"] = verification_overview

    # Orphan groups and limitations depend only on the model, not on the
    # current view/query/page, so prepare them once with the row index.
    orphan_list: list[dict[str, Any]] = []
    for rid in sorted(orphan_groups):
        refs = sorted(
            orphan_groups[rid],
            key=lambda r: (r.get("file") or "", r.get("line") if r.get("line") is not None else -1, r.get("symbol") or "", r.get("uid") or ""),
        )
        orphan_list.append({"id": rid, "referenceCount": len(refs), "references": refs, "note": ORPHAN_NOTE})

    limitations = [
        "标注覆盖仅表示 LLR 源码存在有效 @satisfies 代码锚点，不衡量实现正确性、测试充分性、需求质量或适航符合性。",
        "声明缺口仅表示缺少有效 @satisfies 代码锚点，不评价需求文本、代码或人员。",
        "结果完全由已导入的不可变快照静态推导；忽略模型内的 stats 冗余字段，不执行代码、不写回来源。",
        "孤立引用独立于需求行与分页，不计入覆盖率、声明缺口或总需求数。",
        "层间缺口仅来自 hierarchy.traceGaps，不改变 LLR coveragePct；本工作台不重新判定或修改层间链接。",
    ]
    if not h_available:
        limitations.append("当前证据模型未提供层间数据（base-only、缺失或空 overlay）；层间状态为 not-present，不代表零缺口。")
    if test_evidence["status"] == "not-collected":
        limitations.append("口径 E 测试/执行证据未采集/不适用；不显示 0% 或 100% 通过率。")
    else:
        limitations.append("口径 E 仅展示模型自带的 GTest 事实计数，不计算通过率，也不代表验证通过或适航批准。")
    notes = list(NOTES)
    if verification_top is not None:
        limitations.append(
            "新增的 verification 口径来自自报 CI 工件（self-reported-ci-artifact），仅展示所报告测试的执行状态；"
            "不验证工件来源/签名，不代表验证充分性、合规批准或适航结论，也不改变 A–E 口径或数值。"
        )
        notes.extend(VERIFICATION_NOTES)

    prepared: dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        "sourceModel": {
            "generatedAt": model.get("generatedAt") if isinstance(model.get("generatedAt"), str) else None,
            "demo": model.get("demo") if isinstance(model.get("demo"), bool) else None,
            "projectName": project.get("name") if isinstance(project.get("name"), str) else None,
            "baseline": baseline,
        },
        "summary": summary,
        "rows": rows,
        "orphanReferences": orphan_list,
        "traceabilityGaps": trace_gaps if h_available else [],
        "notes": notes,
        "limitations": limitations,
    }
    if verification_top is not None:
        prepared["verification"] = {"top": verification_top, "rows": verification_rows}
    return prepared


def query_coverage_workbench(
    prepared: Mapping[str, Any],
    *,
    view: str = "all",
    query: str = "",
    level: Optional[str] = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> dict[str, Any]:
    """Filter and paginate a prepared coverage index without touching the model.
    @satisfies TW-LLR-072
    @satisfies TW-LLR-073
    @satisfies TW-LLR-074
    @satisfies TW-LLR-076
    @satisfies TW-LLR-125
    @satisfies TW-LLR-127
    """

    view, normalized_query, level, limit, offset = _validate_options(view, query, level, limit, offset)
    rows: list[dict[str, Any]] = prepared["rows"]  # type: ignore[assignment]
    searched = [
        row
        for row in rows
        if (level is None or row["level"] == level) and _matches(normalized_query, row["id"], row["title"], row["text"])
    ]
    if view == "annotated":
        selected = [row for row in searched if row["annotated"]]
    elif view == "gaps":
        selected = [row for row in searched if row["hasGap"]]
    elif view == "traceability-gaps":
        selected = [
            row for row in searched if row["hierarchy"] is not None and row["hierarchy"]["hasTraceabilityGap"]
        ]
    elif view == "orphan-references":
        selected = []
    else:
        selected = searched
    total = len(selected)
    page_rows = selected[offset : offset + limit]
    has_more = offset + len(page_rows) < total

    orphan_list: list[dict[str, Any]] = []
    if view in ("all", "orphan-references"):
        for group in prepared["orphanReferences"]:  # type: ignore[union-attr]
            refs = group["references"]
            if _matches(
                normalized_query,
                group["id"],
                *[value for ref in refs for value in (ref.get("file"), ref.get("symbol"), ref.get("evidence"))],
            ):
                orphan_list.append(group)
    trace_gap_list: list[dict[str, Any]] = []
    if view in ("all", "traceability-gaps"):
        trace_gap_list = [
            gap
            for gap in prepared["traceabilityGaps"]  # type: ignore[union-attr]
            if (level is None or gap["level"] == level)
            and _matches(normalized_query, gap["requirementId"], gap["title"], gap["kind"], gap["reason"], gap["message"])
        ]
    result: dict[str, Any] = {
        "schemaVersion": prepared["schemaVersion"],
        "sourceModel": prepared["sourceModel"],
        "summary": prepared["summary"],
        "filters": {
            "view": view,
            "query": normalized_query,
            "level": level,
            "limit": limit,
            "offset": offset,
        },
        "rows": page_rows,
        "page": {
            "total": total,
            "limit": limit,
            "offset": offset,
            "returned": len(page_rows),
            "hasMore": has_more,
        },
        "orphanReferences": orphan_list,
        "traceabilityGaps": trace_gap_list,
        "notes": prepared["notes"],
        "limitations": prepared["limitations"],
    }
    verification_index = prepared.get("verification")
    if verification_index is not None:
        row_map = verification_index["rows"]
        result["rows"] = [
            {**row, "verification": row_map.get(row["id"])} for row in page_rows
        ]
        result["verification"] = verification_index["top"]
    return result


def derive_coverage_workbench(
    model: Mapping[str, Any],
    *,
    view: str = "all",
    query: str = "",
    level: Optional[str] = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> dict[str, Any]:
    """Derive a filtered, paginated, read-only coverage & gap workbench.

    The input model is never modified.  ``summary`` always describes the full
    model (all requirements / orphans / trace gaps); only ``rows`` and the
    separate orphan/trace-gap collections are filtered by view/query/level.
    Options are validated before any model work.  Repeated browser queries
    should use :func:`prepare_coverage_workbench` once plus
    :func:`query_coverage_workbench` per request.
    @satisfies TW-LLR-074
    """

    _validate_options(view, query, level, limit, offset)
    return query_coverage_workbench(
        prepare_coverage_workbench(model),
        view=view, query=query, level=level, limit=limit, offset=offset,
    )
