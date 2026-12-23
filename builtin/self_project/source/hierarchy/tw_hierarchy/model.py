"""Build, index and verify the three-level traceability overlay."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import (
    HIERARCHY_SCHEMA,
    LEVEL_ORDER,
    LEVELS,
    MODEL_SCHEMA,
    RELATION_LABELS,
    TOOL_NAME,
    __version__,
)
from .csvio import (
    CsvContractError,
    parse_doors_snapshot,
    parse_trace_links,
    sha256_hex,
)


HIER_ISSUE_CODES = {
    "UNKNOWN_ENDPOINT",
    "SELF_LOOP",
    "SAME_LEVEL_LINK",
    "CROSS_LEVEL_SKIP",
    "DUPLICATE_LINK",
    "DUPLICATE_LINK_ID",
}
BASE_TOP_KEYS = (
    "schemaVersion",
    "project",
    "generatedAt",
    "tool",
    "sources",
    "requirements",
    "codeLocations",
    "issues",
    "gaps",
    "orphans",
    "stats",
    "codeContents",
    "demo",
)


class HierarchyBuildError(ValueError):
    """Fatal build error. No output is written when this is raised."""


def _posix_display(path: str) -> str:
    return Path(path).as_posix()


def _unique(values: Iterable[str]) -> List[str]:
    seen: set = set()
    out: List[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            out.append(value)
    return out


def _read_bytes(path: str, role: str) -> bytes:
    try:
        return Path(path).read_bytes()
    except OSError as exc:
        raise HierarchyBuildError(f"cannot read {role} file {path!r}: {exc}") from exc


def _read_json_object(path: str, role: str) -> Tuple[Dict[str, Any], bytes]:
    data = _read_bytes(path, role)
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HierarchyBuildError(f"{role} file {path!r} is not valid UTF-8 JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise HierarchyBuildError(f"{role} file {path!r} must contain one JSON object")
    return value, data


def _validate_base_model_shape(base: Dict[str, Any], path: str, *, allow_empty_requirements: bool = False) -> None:
    missing = [key for key in BASE_TOP_KEYS if key not in base]
    if missing:
        raise HierarchyBuildError(
            f"base model {path!r} is missing required top-level field(s): {', '.join(missing)}"
        )
    if base.get("schemaVersion") != MODEL_SCHEMA:
        raise HierarchyBuildError(
            f"base model {path!r} schemaVersion must be {MODEL_SCHEMA!r}; "
            f"got {base.get('schemaVersion')!r}"
        )
    reqs = base.get("requirements")
    if not isinstance(reqs, list) or (not reqs and not allow_empty_requirements):
        raise HierarchyBuildError(f"base model {path!r} must contain a non-empty requirements array")
    seen: set = set()
    for index, req in enumerate(reqs):
        if not isinstance(req, dict):
            raise HierarchyBuildError(f"base model requirement #{index} is not an object")
        rid = req.get("id")
        if not isinstance(rid, str) or not rid:
            raise HierarchyBuildError(f"base model requirement #{index} has no usable id")
        if rid in seen:
            raise HierarchyBuildError(f"base model has duplicate requirement id {rid!r}")
        seen.add(rid)
        for key in ("title", "text", "source"):
            if key not in req:
                raise HierarchyBuildError(f"base model requirement {rid!r} lacks {key!r}")
    if not isinstance(base.get("codeLocations"), list):
        raise HierarchyBuildError(f"base model {path!r} codeLocations must be an array")


def _relation_label(relation: str) -> str:
    return RELATION_LABELS.get(relation.strip().lower(), relation.strip())


def _issue(
    seq: int,
    severity: str,
    code: str,
    message: str,
    links_file: str,
    row: int,
    source_id: str,
    target_id: str,
    relation: str,
    **extra: Any,
) -> Dict[str, Any]:
    issue: Dict[str, Any] = {
        "id": f"HIER-ISSUE-{seq:04d}",
        "severity": severity,
        "code": code,
        "message": message,
        "file": links_file,
        "line": row,
        "sourceId": source_id,
        "targetId": target_id,
        "relation": relation,
    }
    for key, value in extra.items():
        if value is not None:
            issue[key] = value
    return issue


def build_extended_model(
    top_path: str, high_path: str, base_path: str, links_path: str
) -> Dict[str, Any]:
    """Read four inputs and return the extended model without writing anything.

    Fatal input-format failures raise HierarchyBuildError.  Row-level trace-link
    semantics problems are recorded as explicit ``hierarchy.issues`` entries
    (error = rejected row, warning = admitted with caveat) and never silently
    dropped.
    @satisfies TW-LLR-061
    @satisfies TW-LLR-062
    @satisfies TW-LLR-064
    @satisfies TW-LLR-066
    """
    top_display = _posix_display(top_path)
    high_display = _posix_display(high_path)
    links_display = _posix_display(links_path)
    base_display = _posix_display(base_path)

    base, base_bytes = _read_json_object(base_path, "base model")
    _validate_base_model_shape(base, base_path, allow_empty_requirements=True)
    top_bytes = _read_bytes(top_path, "TOP snapshot")
    high_bytes = _read_bytes(high_path, "HLR snapshot")
    link_bytes = _read_bytes(links_path, "trace-link")
    try:
        top = parse_doors_snapshot(top_bytes, top_display, level="TOP", allow_empty=True)
        high = parse_doors_snapshot(high_bytes, high_display, level="HLR", allow_empty=True)
        links_file_parsed = parse_trace_links(link_bytes, links_display)
    except CsvContractError as exc:
        raise HierarchyBuildError(str(exc)) from exc

    # Cross-file ID collisions are fatal: no silent overwrite or prefix guessing.
    owners: Dict[str, str] = {}
    for req in base["requirements"]:
        owners[req["id"]] = "LLR(base model)"
    for kind, snapshot in (("TOP", top), ("HLR", high)):
        for req in snapshot["requirements"]:
            rid = req["id"]
            if rid in owners:
                raise HierarchyBuildError(
                    f"{kind} snapshot {snapshot['file']}: ID {rid!r} collides with "
                    f"{owners[rid]}; requirement IDs must be globally unique"
                )
            owners[rid] = f"{kind} snapshot {snapshot['file']} row {req['source']['row']}"

    hierarchy_requirements: List[Dict[str, Any]] = []
    for level, snapshot in (("TOP", top), ("HLR", high)):
        for req in snapshot["requirements"]:
            hierarchy_requirements.append(
                {
                    "id": req["id"],
                    "level": level,
                    "title": req["title"],
                    "text": req["text"],
                    "source": req["source"],
                }
            )
    # LLR nodes come verbatim from the frozen base model (no field rewriting).
    for req in base["requirements"]:
        hierarchy_requirements.append(
            {
                "id": req["id"],
                "level": "LLR",
                "title": req["title"],
                "text": req["text"],
                "source": req["source"],
            }
        )
    level_by_id = {req["id"]: req["level"] for req in hierarchy_requirements}
    req_order = {req["id"]: index for index, req in enumerate(hierarchy_requirements)}

    links: List[Dict[str, Any]] = []
    issues: List[Dict[str, Any]] = []
    seen_edges: Dict[Tuple[str, str, str], str] = {}
    seen_link_ids: Dict[str, int] = {}
    issue_seq = 0

    def add_issue(severity: str, code: str, message: str, record: Dict[str, Any],
                  source_id: str, target_id: str, relation: str, **extra: Any) -> None:
        nonlocal issue_seq
        issue_seq += 1
        issues.append(
            _issue(issue_seq, severity, code, message, links_display, record["row"],
                   source_id, target_id, relation, **extra)
        )

    for record in links_file_parsed["records"]:
        raw = record["raw"]
        row = record["row"]
        raw_src = raw["SourceID"]
        raw_tgt = raw["TargetID"]
        raw_rel = raw["Relation"]
        src = raw_src.strip()
        tgt = raw_tgt.strip()
        rel = raw_rel.strip()
        raw_link_id = raw.get("LinkID", "").strip()

        if raw_link_id:
            if raw_link_id in seen_link_ids:
                add_issue(
                    "warning",
                    "DUPLICATE_LINK_ID",
                    f"trace-link row {row}: LinkID {raw_link_id!r} already used at row "
                    f"{seen_link_ids[raw_link_id]}; the edge is still evaluated on its own merits",
                    record, src, tgt, rel, duplicateOf=raw_link_id,
                )
            else:
                seen_link_ids[raw_link_id] = row

        unknown = [side for side, value in (("SourceID", src), ("TargetID", tgt))
                   if value not in level_by_id]
        if unknown:
            add_issue(
                "error", "UNKNOWN_ENDPOINT",
                f"trace-link row {row}: {', '.join(unknown)} not defined in TOP/HLR snapshots "
                f"or the base LLR model (SourceID={src!r}, TargetID={tgt!r}); row rejected "
                "without fuzzy matching or ID repair",
                record, src, tgt, rel,
            )
            continue
        if src == tgt:
            add_issue(
                "error", "SELF_LOOP",
                f"trace-link row {row}: {src!r} links to itself; self-loops are not traceability edges",
                record, src, tgt, rel,
            )
            continue
        src_level = level_by_id[src]
        tgt_level = level_by_id[tgt]
        if src_level == tgt_level:
            add_issue(
                "error", "SAME_LEVEL_LINK",
                f"trace-link row {row}: {src!r} ({src_level}) and {tgt!r} ({tgt_level}) are on the "
                "same level; only adjacent-level TOP<->HLR and HLR<->LLR links are admitted",
                record, src, tgt, rel,
            )
            continue
        diff = LEVEL_ORDER[tgt_level] - LEVEL_ORDER[src_level]
        if abs(diff) != 1:
            add_issue(
                "error", "CROSS_LEVEL_SKIP",
                f"trace-link row {row}: {src!r} ({src_level}) -> {tgt!r} ({tgt_level}) skips a "
                "level; TOP<->LLR links are not admitted (decompose through HLR instead)",
                record, src, tgt, rel,
            )
            continue

        if diff > 0:
            upstream_id, downstream_id = src, tgt
            raw_direction = "as-exported"
        else:
            upstream_id, downstream_id = tgt, src
            raw_direction = "reversed"
        edge_key = (upstream_id, downstream_id, rel)
        if edge_key in seen_edges:
            add_issue(
                "warning", "DUPLICATE_LINK",
                f"trace-link row {row}: duplicate of {seen_edges[edge_key]} "
                f"({upstream_id} -> {downstream_id}, relation={rel!r}); only the first row is kept",
                record, src, tgt, rel, duplicateOf=seen_edges[edge_key],
            )
            continue

        raw_status = raw.get("Status", "")
        status = raw_status.strip().lower() or "active"
        link_id = f"link-{len(links) + 1:04d}"
        seen_edges[edge_key] = link_id
        links.append(
            {
                "id": link_id,
                "linkId": raw_link_id,
                "upstreamId": upstream_id,
                "downstreamId": downstream_id,
                "upstreamLevel": level_by_id[upstream_id],
                "downstreamLevel": level_by_id[downstream_id],
                "relation": rel,
                "relationLabel": _relation_label(rel),
                "origin": "doors-trace-link",
                "sourceRow": row,
                "rawDirection": raw_direction,
                "rawSourceId": raw_src,
                "rawTargetId": raw_tgt,
                "rawRelation": raw_rel,
                "status": status,
                "rawStatus": raw_status,
                "linkType": raw.get("LinkType", ""),
                "sourceModule": raw.get("SourceModule", ""),
                "targetModule": raw.get("TargetModule", ""),
                "linkModule": raw.get("LinkModule", ""),
            }
        )

    base_code_locations = base["codeLocations"]
    index = compute_index(hierarchy_requirements, links, base_code_locations)
    trace_gaps = compute_trace_gaps(hierarchy_requirements, links)
    stats = compute_stats(
        hierarchy_requirements, links, trace_gaps, issues, links_file_parsed["rows"]
    )
    hierarchy = {
        "schemaVersion": HIERARCHY_SCHEMA,
        "tool": {"name": TOOL_NAME, "version": __version__},
        "sources": {
            "baseModel": {"file": base_display, "sha256": sha256_hex(base_bytes)},
            "top": {"file": top["file"], "sha256": top["sha256"], "rows": top["rows"]},
            "high": {"file": high["file"], "sha256": high["sha256"], "rows": high["rows"]},
            "links": {
                "file": links_file_parsed["file"],
                "sha256": links_file_parsed["sha256"],
                "rows": links_file_parsed["rows"],
            },
        },
        "levels": copy.deepcopy(LEVELS),
        "requirements": hierarchy_requirements,
        "links": links,
        "index": {"byRequirement": index},
        "traceGaps": trace_gaps,
        "issues": issues,
        "stats": stats,
    }
    extended = copy.deepcopy(base)
    extended["hierarchy"] = hierarchy
    return extended


def compute_index(
    requirements: Sequence[Dict[str, Any]],
    links: Sequence[Dict[str, Any]],
    base_code_locations: Sequence[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    order = {req["id"]: index for index, req in enumerate(requirements)}
    up: Dict[str, List[Tuple[str, str]]] = {req["id"]: [] for req in requirements}
    down: Dict[str, List[Tuple[str, str]]] = {req["id"]: [] for req in requirements}
    for link in links:
        up[link["downstreamId"]].append((link["upstreamId"], link["id"]))
        down[link["upstreamId"]].append((link["downstreamId"], link["id"]))

    def closure(start: str, adjacency: Dict[str, List[Tuple[str, str]]]) -> List[str]:
        seen: set = set()
        stack = [start]
        while stack:
            node = stack.pop()
            for neighbor, _link_id in adjacency[node]:
                if neighbor not in seen:
                    seen.add(neighbor)
                    stack.append(neighbor)
        return sorted(seen, key=lambda rid: order[rid])

    by_requirement: Dict[str, Dict[str, Any]] = {}
    for req in requirements:
        rid = req["id"]
        code_uids: List[str] = []
        if req["level"] == "LLR":
            code_uids = [
                location["uid"]
                for location in base_code_locations
                if location.get("requirementId") == rid and location.get("status") == "linked"
            ]
        by_requirement[rid] = {
            "level": req["level"],
            "upstreamIds": _unique(n for n, _ in up[rid]),
            "downstreamIds": _unique(n for n, _ in down[rid]),
            "upstreamLinkIds": [link_id for _, link_id in up[rid]],
            "downstreamLinkIds": [link_id for _, link_id in down[rid]],
            "ancestorIds": closure(rid, up),
            "descendantIds": closure(rid, down),
            "codeLocationUids": code_uids,
        }
    return by_requirement


def compute_trace_gaps(
    requirements: Sequence[Dict[str, Any]], links: Sequence[Dict[str, Any]]
) -> List[Dict[str, str]]:
    """
    @satisfies TW-LLR-063
    """
    incoming = {req["id"]: 0 for req in requirements}
    outgoing = {req["id"]: 0 for req in requirements}
    for link in links:
        outgoing[link["upstreamId"]] += 1
        incoming[link["downstreamId"]] += 1
    gaps: List[Dict[str, str]] = []
    for req in requirements:
        rid = req["id"]
        level = req["level"]
        if level != "TOP" and incoming[rid] == 0:
            gaps.append(
                {
                    "requirementId": rid,
                    "level": level,
                    "title": req["title"],
                    "missing": "upstream",
                    "reason": "no-upstream-trace-link",
                }
            )
        if level != "LLR" and outgoing[rid] == 0:
            gaps.append(
                {
                    "requirementId": rid,
                    "level": level,
                    "title": req["title"],
                    "missing": "downstream",
                    "reason": "no-downstream-trace-link",
                }
            )
    return gaps


def compute_stats(
    requirements: Sequence[Dict[str, Any]],
    links: Sequence[Dict[str, Any]],
    trace_gaps: Sequence[Dict[str, Any]],
    issues: Sequence[Dict[str, Any]],
    raw_link_rows: int,
) -> Dict[str, int]:
    top = sum(1 for req in requirements if req["level"] == "TOP")
    high = sum(1 for req in requirements if req["level"] == "HLR")
    low = sum(1 for req in requirements if req["level"] == "LLR")
    upstream: Dict[str, set] = {req["id"]: set() for req in requirements}
    downstream: Dict[str, set] = {req["id"]: set() for req in requirements}
    top_to_high = 0
    high_to_low = 0
    reversed_links = 0
    for link in links:
        upstream[link["downstreamId"]].add(link["upstreamId"])
        downstream[link["upstreamId"]].add(link["downstreamId"])
        if link["upstreamLevel"] == "TOP" and link["downstreamLevel"] == "HLR":
            top_to_high += 1
        elif link["upstreamLevel"] == "HLR" and link["downstreamLevel"] == "LLR":
            high_to_low += 1
        if link.get("rawDirection") == "reversed":
            reversed_links += 1
    return {
        "top": top,
        "high": high,
        "low": low,
        "requirements": len(requirements),
        "links": len(links),
        "topToHigh": top_to_high,
        "highToLow": high_to_low,
        "rawLinkRows": raw_link_rows,
        "unresolvedLinks": raw_link_rows - len(links),
        "traceGaps": len(trace_gaps),
        "issues": len(issues),
        "reversedLinks": reversed_links,
        "multiUpstreamRequirements": sum(1 for s in upstream.values() if len(s) > 1),
        "multiDownstreamRequirements": sum(1 for s in downstream.values() if len(s) > 1),
    }


def dump_json(value: Any) -> str:
    """Canonical pretty JSON text with a final newline; no volatile fields."""
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
LINK_ID_RE = re.compile(r"^link-[0-9]{4,}$")
ISSUE_ID_RE = re.compile(r"^HIER-ISSUE-[0-9]{4,}$")


def verify_model(model: Any, base: Optional[Dict[str, Any]] = None, *, allow_partial: bool = False) -> List[str]:
    """Return every structural/statistical inconsistency found; [] means valid.

    This is a pure self-consistency check of the extended artifact.  Supplying
    the original base model additionally proves that every top-level field
    outside ``hierarchy`` is unchanged and byte-semantically identical.
    @satisfies TW-LLR-064
    @satisfies TW-LLR-066
    """
    errors: List[str] = []

    def err(message: str) -> None:
        errors.append(message)

    if not isinstance(model, dict):
        return ["model must be a JSON object"]
    if model.get("schemaVersion") != MODEL_SCHEMA:
        err(f"top-level schemaVersion must be {MODEL_SCHEMA!r}")
    for key in BASE_TOP_KEYS:
        if key not in model:
            err(f"top-level base field {key!r} is missing")
    if not isinstance(model.get("requirements"), list):
        err("top-level requirements must be an array")
    if not isinstance(model.get("codeLocations"), list):
        err("top-level codeLocations must be an array")
    if not isinstance(model.get("issues"), list):
        err("top-level issues must be an array")
    if not isinstance(model.get("gaps"), list):
        err("top-level gaps must be an array")
    if not isinstance(model.get("orphans"), list):
        err("top-level orphans must be an array")
    if not isinstance(model.get("stats"), dict):
        err("top-level stats must be an object")
    if not isinstance(model.get("codeContents"), dict):
        err("top-level codeContents must be an object")
    hierarchy = model.get("hierarchy")
    if not isinstance(hierarchy, dict):
        return errors + ["hierarchy overlay is missing or is not an object"]
    if hierarchy.get("schemaVersion") != HIERARCHY_SCHEMA:
        err(f"hierarchy.schemaVersion must be {HIERARCHY_SCHEMA!r}")
    if hierarchy.get("levels") != LEVELS:
        err("hierarchy.levels must equal the fixed TOP/HLR/LLR level table")

    tool = hierarchy.get("tool")
    if not isinstance(tool, dict) or tool.get("name") != TOOL_NAME or not isinstance(tool.get("version"), str):
        err("hierarchy.tool must be {name:'tw_hierarchy', version:string}")
    sources = hierarchy.get("sources")
    if not isinstance(sources, dict) or set(sources) != {"baseModel", "top", "high", "links"}:
        err("hierarchy.sources must contain baseModel, top, high, links")
    else:
        for name, entry in sources.items():
            if not isinstance(entry, dict):
                err(f"hierarchy.sources.{name} must be an object")
                continue
            if not isinstance(entry.get("file"), str) or not entry.get("file"):
                err(f"hierarchy.sources.{name}.file must be a non-empty string")
            if not isinstance(entry.get("sha256"), str) or not SHA256_RE.match(entry.get("sha256", "")):
                err(f"hierarchy.sources.{name}.sha256 must be 64 lowercase hex characters")
            if name != "baseModel":
                rows = entry.get("rows")
                if not isinstance(rows, int) or isinstance(rows, bool) or rows < 0:
                    err(f"hierarchy.sources.{name}.rows must be a non-negative integer")

    reqs = hierarchy.get("requirements")
    if not isinstance(reqs, list) or (not reqs and not allow_partial):
        return errors + ["hierarchy.requirements must be a non-empty array"]
    req_by_id: Dict[str, Dict[str, Any]] = {}
    group_sequence: List[str] = []
    last_rank = 0
    for pos, req in enumerate(reqs):
        where = f"hierarchy.requirements[{pos}]"
        if not isinstance(req, dict):
            err(f"{where} must be an object")
            continue
        rid = req.get("id")
        level = req.get("level")
        if not isinstance(rid, str) or not rid:
            err(f"{where}.id must be a non-empty string")
            continue
        if rid in req_by_id:
            err(f"hierarchy.requirements has duplicate id {rid!r}")
            continue
        if level not in LEVEL_ORDER:
            err(f"{where} ({rid}): level must be TOP, HLR or LLR")
            continue
        req_by_id[rid] = req
        rank = LEVEL_ORDER[level]
        if rank < last_rank:
            err(f"{where} ({rid}): hierarchy.requirements must be ordered TOP, HLR, LLR")
        if rank != last_rank:
            group_sequence.append(level)
        last_rank = rank
        for key in ("title", "text"):
            if not isinstance(req.get(key), str) or not req.get(key, "").strip():
                err(f"{where} ({rid}): {key} must be a non-empty string")
        src = req.get("source")
        if not isinstance(src, dict):
            err(f"{where} ({rid}): source must be an object")
        else:
            for key in ("kind", "module", "moduleVersion", "absoluteNumber", "objectId",
                        "status", "modified", "file"):
                if key not in src or not isinstance(src[key], str):
                    err(f"{where} ({rid}): source.{key} must be a string")
            row = src.get("row")
            if not isinstance(row, int) or isinstance(row, bool) or row < 2:
                err(f"{where} ({rid}): source.row must be an integer >= 2")
            if src.get("kind") != "doors":
                err(f"{where} ({rid}): source.kind must be 'doors'")
        if set(req) != {"id", "level", "title", "text", "source"}:
            err(f"{where} ({rid}): unexpected requirement fields {sorted(set(req) - {'id','level','title','text','source'})}")
    base_reqs = model.get("requirements") if isinstance(model.get("requirements"), list) else []
    base_by_id = {r.get("id"): r for r in base_reqs if isinstance(r, dict)}
    llr_ids = [r["id"] for r in reqs if isinstance(r, dict) and r.get("level") == "LLR"]
    if llr_ids != [r.get("id") for r in base_reqs if isinstance(r, dict)]:
        err("hierarchy LLR requirements must equal base requirements in the same order")
    for rid in llr_ids:
        hreq = req_by_id.get(rid)
        breq = base_by_id.get(rid)
        if not hreq or not breq:
            continue
        if hreq.get("title") != breq.get("title") or hreq.get("text") != breq.get("text") \
                or hreq.get("source") != breq.get("source") or hreq.get("level") != "LLR":
            err(f"hierarchy LLR {rid!r} title/text/source must match the base requirement exactly")
    expected_levels = ["TOP", "HLR", "LLR"]
    if group_sequence != expected_levels and reqs:
        # If some level is absent the sequence is shorter; still report the order issue.
        if any(seq not in expected_levels for seq in group_sequence) or group_sequence != [
            lvl for lvl in expected_levels if any(isinstance(r, dict) and r.get("level") == lvl for r in reqs)
        ]:
            err("hierarchy.requirements level groups are not in TOP, HLR, LLR order")
    if not allow_partial:
        for required_level in ("TOP", "HLR", "LLR"):
            if not any(isinstance(r, dict) and r.get("level") == required_level for r in reqs):
                err(f"hierarchy.requirements contains no {required_level} requirement")

    links = hierarchy.get("links")
    if not isinstance(links, list):
        return errors + ["hierarchy.links must be an array"]
    seen_link_ids: set = set()
    seen_edges: set = set()
    prev_row = 1
    level_by_id = {rid: req["level"] for rid, req in req_by_id.items()}
    for pos, link in enumerate(links):
        where = f"hierarchy.links[{pos}]"
        if not isinstance(link, dict):
            err(f"{where} must be an object")
            continue
        lid = link.get("id")
        if not isinstance(lid, str) or not LINK_ID_RE.match(lid):
            err(f"{where}.id must look like link-0001")
        elif lid != f"link-{pos + 1:04d}":
            err(f"{where}.id must be link-{pos + 1:04d} (accepted-edge sequence)")
        elif lid in seen_link_ids:
            err(f"{where}: duplicate link id {lid!r}")
        else:
            seen_link_ids.add(lid)
        up_id = link.get("upstreamId")
        down_id = link.get("downstreamId")
        if up_id not in req_by_id or down_id not in req_by_id:
            err(f"{where}: upstreamId/downstreamId must reference hierarchy.requirements")
            continue
        up_level = level_by_id[up_id]
        down_level = level_by_id[down_id]
        if link.get("upstreamLevel") != up_level or link.get("downstreamLevel") != down_level:
            err(f"{where}: upstreamLevel/downstreamLevel do not match referenced requirement levels")
        if LEVEL_ORDER[up_level] + 1 != LEVEL_ORDER[down_level]:
            err(f"{where}: only adjacent upstream->downstream edges (TOP->HLR, HLR->LLR) are valid")
        relation = link.get("relation")
        if not isinstance(relation, str) or not relation.strip():
            err(f"{where}.relation must be a non-empty string")
        if not isinstance(link.get("relationLabel"), str) or not link.get("relationLabel", "").strip():
            err(f"{where}.relationLabel must be a non-empty string")
        if link.get("origin") != "doors-trace-link":
            err(f"{where}.origin must be 'doors-trace-link'")
        if link.get("rawDirection") not in ("as-exported", "reversed"):
            err(f"{where}.rawDirection must be 'as-exported' or 'reversed'")
        if link.get("rawDirection") == "as-exported":
            if link.get("rawSourceId") != up_id or link.get("rawTargetId") != down_id:
                err(f"{where}: as-exported raw ids must equal upstreamId/downstreamId")
        elif link.get("rawDirection") == "reversed":
            if link.get("rawSourceId") != down_id or link.get("rawTargetId") != up_id:
                err(f"{where}: reversed raw ids must equal downstreamId/upstreamId")
        if not isinstance(link.get("status"), str) or not link.get("status", "").strip():
            err(f"{where}.status must be a non-empty string")
        for key in ("linkId", "rawStatus", "linkType", "sourceModule", "targetModule", "linkModule"):
            if not isinstance(link.get(key), str):
                err(f"{where}.{key} must be a string (possibly empty)")
        if not isinstance(link.get("rawRelation"), str):
            err(f"{where}.rawRelation must be a string")
        row = link.get("sourceRow")
        if not isinstance(row, int) or isinstance(row, bool) or row < 2:
            err(f"{where}.sourceRow must be an integer >= 2")
        elif row <= prev_row:
            err(f"{where}.sourceRow must strictly increase in CSV order")
        else:
            prev_row = row
        if isinstance(up_id, str) and isinstance(down_id, str) and isinstance(relation, str):
            edge = (up_id, down_id, relation.strip())
            if edge in seen_edges:
                err(f"{where}: duplicate normalized edge {edge!r}")
            seen_edges.add(edge)
        if not isinstance(link.get("id"), str) or not isinstance(link.get("sourceRow"), int):
            pass

    issues = hierarchy.get("issues")
    if not isinstance(issues, list):
        return errors + ["hierarchy.issues must be an array"]
    seen_issue_ids: set = set()
    for pos, issue in enumerate(issues):
        where = f"hierarchy.issues[{pos}]"
        if not isinstance(issue, dict):
            err(f"{where} must be an object")
            continue
        iid = issue.get("id")
        if not isinstance(iid, str) or not ISSUE_ID_RE.match(iid):
            err(f"{where}.id must look like HIER-ISSUE-0001")
        elif iid != f"HIER-ISSUE-{pos + 1:04d}":
            err(f"{where}.id must be HIER-ISSUE-{pos + 1:04d}")
        elif iid in seen_issue_ids:
            err(f"{where}: duplicate issue id {iid!r}")
        else:
            seen_issue_ids.add(iid)
        if issue.get("severity") not in ("error", "warning"):
            err(f"{where}.severity must be 'error' or 'warning'")
        code = issue.get("code")
        if code not in HIER_ISSUE_CODES:
            err(f"{where}.code {code!r} is not a known hierarchy diagnostic code")
        if not isinstance(issue.get("message"), str) or not issue.get("message"):
            err(f"{where}.message must be a non-empty string")
        if not isinstance(issue.get("file"), str) or not issue.get("file"):
            err(f"{where}.file must be a non-empty string")
        line = issue.get("line")
        if not isinstance(line, int) or isinstance(line, bool) or line < 2:
            err(f"{where}.line must be an integer >= 2")
        else:
            admitted_rows = {l.get("sourceRow") for l in links if isinstance(l, dict)}
            if code == "DUPLICATE_LINK_ID":
                if line not in admitted_rows:
                    err(f"{where}.line {line} for DUPLICATE_LINK_ID must be an admitted link sourceRow")
            elif line in admitted_rows:
                err(f"{where}.line {line} collides with an admitted link sourceRow")
        for key in ("sourceId", "targetId", "relation"):
            if not isinstance(issue.get(key), str):
                err(f"{where}.{key} must be a string")
        if code == "DUPLICATE_LINK":
            if issue.get("duplicateOf") not in {l.get("id") for l in links if isinstance(l, dict)}:
                err(f"{where}.duplicateOf must reference an admitted link id")
        if code in ("SAME_LEVEL_LINK", "CROSS_LEVEL_SKIP", "SELF_LOOP", "DUPLICATE_LINK"):
            pass
        allowed_issue_keys = {"id", "severity", "code", "message", "file", "line",
                              "sourceId", "targetId", "relation", "duplicateOf"}
        extra = set(issue) - allowed_issue_keys
        if extra:
            err(f"{where}: unexpected issue fields {sorted(extra)}")

    stats = hierarchy.get("stats")
    if not isinstance(stats, dict):
        err("hierarchy.stats must be an object")
        return errors
    raw_rows = stats.get("rawLinkRows")
    if not isinstance(raw_rows, int) or isinstance(raw_rows, bool) or raw_rows < len(links):
        err("hierarchy.stats.rawLinkRows must be an integer >= links count")
        raw_rows = len(links)
    # Recompute only over well-formed requirements/links so a tampered dangling
    # reference produces an error report instead of crashing verification.
    valid_reqs = [r for r in reqs if isinstance(r, dict) and r.get("id") in req_by_id]
    valid_links = [
        l for l in links
        if isinstance(l, dict) and l.get("id") in seen_link_ids
        and l.get("upstreamId") in req_by_id and l.get("downstreamId") in req_by_id
    ]
    try:
        expected_gaps = compute_trace_gaps(valid_reqs, valid_links)
        if hierarchy.get("traceGaps") != expected_gaps:
            err("hierarchy.traceGaps does not match links/requirements recomputation")
    except Exception as exc:
        err(f"could not recompute hierarchy.traceGaps: {exc}")
        expected_gaps = []
    try:
        expected_index = compute_index(
            valid_reqs,
            valid_links,
            model.get("codeLocations", []) if isinstance(model.get("codeLocations"), list) else [],
        )
        if hierarchy.get("index") != {"byRequirement": expected_index}:
            err("hierarchy.index.byRequirement does not match links/requirements/codeLocations recomputation")
    except Exception as exc:  # malformed structures already reported individually
        err(f"could not recompute hierarchy.index: {exc}")
    try:
        expected_stats = compute_stats(valid_reqs, valid_links, expected_gaps,
                                       [i for i in issues if isinstance(i, dict)], raw_rows)
        if stats != expected_stats:
            err(f"hierarchy.stats mismatch: stored={stats!r} expected={expected_stats!r}")
    except Exception as exc:
        err(f"could not recompute hierarchy.stats: {exc}")
    if isinstance(stats.get("issues"), int) and stats.get("issues") != len(issues):
        err("hierarchy.stats.issues must equal len(hierarchy.issues)")
    if isinstance(stats.get("traceGaps"), int) and stats.get("traceGaps") != len(hierarchy.get("traceGaps", [])):
        err("hierarchy.stats.traceGaps must equal len(hierarchy.traceGaps)")
    if isinstance(stats.get("requirements"), int) and stats.get("requirements") != len(reqs):
        err("hierarchy.stats.requirements must equal len(hierarchy.requirements)")
    if isinstance(model.get("stats"), dict) and isinstance(model.get("requirements"), list):
        if model["stats"].get("requirements") != len(model["requirements"]):
            err("top-level stats.requirements must equal base requirements count")

    if base is not None:
        if not isinstance(base, dict):
            err("supplied base model must be a JSON object")
        else:
            stripped = {k: v for k, v in model.items() if k != "hierarchy"}
            if stripped != base:
                differing = sorted(
                    k for k in set(stripped) | set(base) if stripped.get(k, object()) != base.get(k, object())
                )
                err(
                    "extended model differs from the supplied base outside hierarchy: "
                    + ", ".join(differing)
                )
            sources = hierarchy.get("sources")
            if isinstance(sources, dict):
                recorded = sources.get("baseModel", {}).get("sha256") if isinstance(sources.get("baseModel"), dict) else None
                actual = sha256_hex(json.dumps(base, ensure_ascii=False).encode("utf-8"))
                # Canonical re-serialization is not required to round-trip byte-for-byte;
                # the build records the raw-file hash.  Only shape is checked here.
                del actual, recorded
    return errors


def verify_against_recorded_base_sha(model: Dict[str, Any], base_file: str) -> Optional[str]:
    """Optional helper comparing the raw base file hash with hierarchy.sources.baseModel."""
    try:
        data = Path(base_file).read_bytes()
    except OSError as exc:
        return f"cannot read base file {base_file!r}: {exc}"
    recorded = (
        model.get("hierarchy", {}).get("sources", {}).get("baseModel", {}).get("sha256")
    )
    actual = sha256_hex(data)
    if recorded != actual:
        return f"base model file sha256 {actual} does not match hierarchy.sources.baseModel.sha256 {recorded}"
    return None
