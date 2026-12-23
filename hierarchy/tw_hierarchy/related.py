"""Explainable bidirectional related-content queries over the extended model."""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import HIERARCHY_SCHEMA, MODEL_SCHEMA, RELATED_SCHEMA


MAX_TRACED_PATHS = 2000


class RelatedError(ValueError):
    """Query could not be evaluated (bad selector, unknown id/file/symbol/line)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _index_maps(model: Dict[str, Any]):
    if not isinstance(model, dict) or model.get("schemaVersion") != MODEL_SCHEMA:
        raise RelatedError("invalid-model", "model is not a traceweave/v1 JSON object")
    hierarchy = model.get("hierarchy")
    if not isinstance(hierarchy, dict) or hierarchy.get("schemaVersion") != HIERARCHY_SCHEMA:
        raise RelatedError("missing-hierarchy", "model has no traceweave.hierarchy/v1 overlay")
    reqs = hierarchy.get("requirements")
    links = hierarchy.get("links")
    if not isinstance(reqs, list) or not isinstance(links, list):
        raise RelatedError("invalid-model", "hierarchy.requirements/links must be arrays")
    req_by_id: Dict[str, Dict[str, Any]] = {}
    req_order: Dict[str, int] = {}
    for index, req in enumerate(reqs):
        rid = req.get("id")
        if isinstance(rid, str):
            req_by_id[rid] = req
            req_order[rid] = index
    down_edges: Dict[str, List[Tuple[str, str]]] = {rid: [] for rid in req_by_id}
    up_edges: Dict[str, List[Tuple[str, str]]] = {rid: [] for rid in req_by_id}
    for link in links:
        key = (link.get("upstreamId"), link.get("downstreamId"))
        if key[0] not in req_by_id or key[1] not in req_by_id:
            raise RelatedError("invalid-model", f"link {link.get('id')!r} references an unknown requirement")
        down_edges[key[0]].append((key[1], link["id"]))
        up_edges[key[1]].append((key[0], link["id"]))
    level_by_id = {rid: req["level"] for rid, req in req_by_id.items()}
    return hierarchy, reqs, req_by_id, req_order, level_by_id, down_edges, up_edges


def _closure(start: str, edges: Dict[str, List[Tuple[str, str]]]) -> set:
    seen: set = set()
    stack = [start]
    while stack:
        node = stack.pop()
        for neighbor, _lid in edges[node]:
            if neighbor not in seen:
                seen.add(neighbor)
                stack.append(neighbor)
    return seen


def _shortest_edge_path(
    start: str, target: str,
    down_edges: Dict[str, List[Tuple[str, str]]],
    up_edges: Dict[str, List[Tuple[str, str]]],
    req_order: Dict[str, int],
) -> Optional[Tuple[List[str], List[str]]]:
    """Deterministic shortest directed path start->target as (nodeIds, linkIds).

    Tie-break: at each hop prefer the next requirement in hierarchy order, then
    the lexicographically smallest link id.  Returns None when unreachable.
    """
    if start == target:
        return ([start], [])
    # BFS over reversed edges gives exact edge distance from every node to target.
    dist: Dict[str, int] = {target: 0}
    queue = [target]
    head = 0
    while head < len(queue):
        node = queue[head]
        head += 1
        for previous, _lid in up_edges.get(node, []):
            if previous not in dist:
                dist[previous] = dist[node] + 1
                queue.append(previous)
    if start not in dist:
        return None
    nodes = [start]
    link_ids: List[str] = []
    cur = start
    while cur != target:
        candidates = [
            (req_order.get(nxt, 10**9), lid, nxt)
            for nxt, lid in down_edges[cur]
            if nxt in dist and dist[nxt] == dist[cur] - 1
        ]
        if not candidates:
            return None
        _order, lid, nxt = min(candidates)
        nodes.append(nxt)
        link_ids.append(lid)
        cur = nxt
    return (nodes, link_ids)


def _count_paths(
    start: str, target: str, down_edges: Dict[str, List[Tuple[str, str]]]
) -> int:
    """Number of distinct directed edge paths start->target (parallel edges count)."""
    memo: Dict[str, int] = {}

    def visit(node: str) -> int:
        if node == target:
            return 1
        if node in memo:
            return memo[node]
        memo[node] = 0  # guards against malformed cyclic input
        total = 0
        for nxt, _lid in down_edges.get(node, []):
            total += visit(nxt)
        memo[node] = total
        return total

    return visit(start)


def _enumerate_edge_paths(
    start: str, target: str,
    down_edges: Dict[str, List[Tuple[str, str]]],
    limit: int,
) -> Tuple[List[Tuple[List[str], List[str]]], bool]:
    results: List[Tuple[List[str], List[str]]] = []
    truncated = False

    def dfs(node: str, nodes: List[str], link_ids: List[str]) -> None:
        nonlocal truncated
        if truncated:
            return
        if node == target:
            if len(results) >= limit:
                truncated = True
                return
            results.append((list(nodes), list(link_ids)))
            return
        for nxt, lid in down_edges.get(node, []):
            if nxt in nodes:
                continue
            nodes.append(nxt)
            link_ids.append(lid)
            dfs(nxt, nodes, link_ids)
            link_ids.pop()
            nodes.pop()
            if truncated:
                return

    dfs(start, [start], [])
    results.sort(key=lambda pair: (tuple(pair[0]), tuple(pair[1])))
    return results, truncated


def _entry_exit_paths(
    selected: str,
    reqs: Sequence[Dict[str, Any]],
    req_order: Dict[str, int],
    down_edges: Dict[str, List[Tuple[str, str]]],
    up_edges: Dict[str, List[Tuple[str, str]]],
    limit: int = MAX_TRACED_PATHS,
):
    """All root->selected paths and selected->leaf paths (edge-level)."""
    upstream = _closure(selected, up_edges)
    downstream = _closure(selected, down_edges)
    roots = [rid for rid in req_order if (rid == selected or rid in upstream) and not up_edges[rid]]
    leaves = [rid for rid in req_order if (rid == selected or rid in downstream) and not down_edges[rid]]
    entries: List[Tuple[List[str], List[str]]] = []
    exits: List[Tuple[List[str], List[str]]] = []
    truncated = False
    remaining = limit + 1
    for root in roots:
        found, cut = _enumerate_edge_paths(root, selected, down_edges, remaining)
        entries.extend(found)
        truncated = truncated or cut
        remaining = limit + 1 - len(entries)
        if remaining <= 0:
            truncated = True
            break
    if not truncated:
        remaining = limit + 1
        for leaf in leaves:
            found, cut = _enumerate_edge_paths(selected, leaf, down_edges, remaining)
            exits.extend(found)
            truncated = truncated or cut
            remaining = limit + 1 - len(exits)
            if remaining <= 0:
                truncated = True
                break
    entries.sort(key=lambda pair: (tuple(pair[0]), tuple(pair[1])))
    exits.sort(key=lambda pair: (tuple(pair[0]), tuple(pair[1])))
    return entries, exits, truncated


def _trace_record(
    nodes: List[str], link_ids: List[str], req_by_id: Dict[str, Dict[str, Any]],
    leaf_code_uids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    leaf = nodes[-1]
    if leaf_code_uids is None:
        leaf_code_uids = []
    return {
        "requirementIds": nodes,
        "levels": [req_by_id[node]["level"] for node in nodes],
        "linkIds": link_ids,
        "leafId": leaf,
        "leafLevel": req_by_id[leaf]["level"],
        "codeLocationUids": list(leaf_code_uids),
    }


def _combine_through(
    selected: str,
    entries: List[Tuple[List[str], List[str]]],
    exits: List[Tuple[List[str], List[str]]],
    req_by_id: Dict[str, Dict[str, Any]],
    code_uids_for_leaf,
    limit: int = MAX_TRACED_PATHS,
) -> Tuple[List[Dict[str, Any]], bool]:
    traces: List[Dict[str, Any]] = []
    truncated = False
    seen: set = set()
    for entry_nodes, entry_links in entries:
        for exit_nodes, exit_links in exits:
            nodes = entry_nodes + exit_nodes[1:]
            link_ids = entry_links + exit_links
            leaf = nodes[-1]
            record = _trace_record(nodes, link_ids, req_by_id, code_uids_for_leaf(leaf))
            key = (tuple(nodes), tuple(link_ids))
            if key in seen:
                continue
            seen.add(key)
            if len(traces) >= limit:
                truncated = True
                break
            traces.append(record)
        if truncated:
            break
    traces.sort(key=lambda t: (tuple(t["requirementIds"]), tuple(t["linkIds"])))
    return traces, truncated


def _counts(result: Dict[str, Any]) -> Dict[str, int]:
    return {
        "ancestors": len(result["ancestors"]),
        "descendants": len(result["descendants"]),
        "codeLocations": len(result["codeLocations"]),
        "tracedPaths": len(result["tracedPaths"]),
        "unresolvedAnnotations": len(result["unresolvedAnnotations"]),
    }


def _finish(result: Dict[str, Any]) -> Dict[str, Any]:
    result["counts"] = _counts(result)
    ordered = {
        "schemaVersion": RELATED_SCHEMA,
        "status": result["status"],
        "selected": result["selected"],
        "ancestors": result["ancestors"],
        "descendants": result["descendants"],
        "codeLocations": result["codeLocations"],
        "tracedPaths": result["tracedPaths"],
        "tracedPathsTruncated": result["tracedPathsTruncated"],
        "unresolvedAnnotations": result["unresolvedAnnotations"],
        "counts": result["counts"],
        "note": result["note"],
    }
    return ordered


def related_requirement(model: Dict[str, Any], requirement_id: str) -> Dict[str, Any]:
    """
    @satisfies TW-LLR-063
    """
    hierarchy, reqs, req_by_id, req_order, level_by_id, down_edges, up_edges = _index_maps(model)
    if requirement_id not in req_by_id:
        raise RelatedError(
            "requirement-not-found",
            f"requirement {requirement_id!r} is not in hierarchy.requirements (TOP/HLR/LLR)",
        )
    selected = req_by_id[requirement_id]
    index = hierarchy.get("index", {}).get("byRequirement", {})
    try:
        base_code_locations = model.get("codeLocations", [])
    except Exception:
        base_code_locations = []
    upstream = _closure(requirement_id, up_edges)
    downstream = _closure(requirement_id, down_edges)

    ancestors: List[Dict[str, Any]] = []
    for rid in sorted(upstream, key=lambda x: req_order[x]):
        path = _shortest_edge_path(rid, requirement_id, down_edges, up_edges, req_order)
        if path is None:
            continue
        ancestors.append(
            {
                "id": rid,
                "level": level_by_id[rid],
                "title": req_by_id[rid]["title"],
                "distance": len(path[0]) - 1,
                "pathIds": path[0],
                "pathCount": _count_paths(rid, requirement_id, down_edges),
            }
        )
    ancestors.sort(key=lambda item: (item["distance"], req_order[item["id"]]))

    descendants: List[Dict[str, Any]] = []
    for rid in sorted(downstream, key=lambda x: req_order[x]):
        path = _shortest_edge_path(requirement_id, rid, down_edges, up_edges, req_order)
        if path is None:
            continue
        descendants.append(
            {
                "id": rid,
                "level": level_by_id[rid],
                "title": req_by_id[rid]["title"],
                "distance": len(path[0]) - 1,
                "pathIds": path[0],
                "pathCount": _count_paths(requirement_id, rid, down_edges),
            }
        )
    descendants.sort(key=lambda item: (item["distance"], req_order[item["id"]]))

    # Code locations reachable from this requirement: linked annotations of each
    # reachable LLR (the selected LLR included).  Preserve base location order.
    reachable_llrs = {
        rid for rid in [requirement_id] + list(downstream) if level_by_id.get(rid) == "LLR"
    }
    code_locations: List[Dict[str, Any]] = []
    for loc in base_code_locations:
        rid = loc.get("requirementId") if isinstance(loc, dict) else None
        if rid in reachable_llrs and loc.get("status") == "linked":
            item = copy.deepcopy(loc)
            path = _shortest_edge_path(requirement_id, rid, down_edges, up_edges, req_order)
            item["viaRequirementIds"] = path[0] if path else [requirement_id]
            code_locations.append(item)

    entries, exits, truncated = _entry_exit_paths(
        requirement_id, reqs, req_order, down_edges, up_edges
    )

    def leaf_code_uids(leaf: str) -> List[str]:
        return list(index.get(leaf, {}).get("codeLocationUids", []))

    traced_paths, cut = _combine_through(
        requirement_id, entries, exits, req_by_id, leaf_code_uids
    )
    note = (
        f"以 {requirement_id}（{level_by_id[requirement_id]}）为选中节点：向上列出全部可达祖先，"
        "向下列出全部可达后代及这些 LLR 的已链接代码位置；tracedPaths 为穿过选中节点的完整链路。"
    )
    if level_by_id[requirement_id] != "LLR" and not descendants:
        note += " 该需求没有下游层间追溯（trace gap），仅保留其上游关联。"
    if not code_locations:
        note += " 没有已链接的代码位置（LLR 代码覆盖缺口），不等同于无代码实现。"
    result = {
        "status": "ok",
        "selected": {
            "kind": "requirement",
            "id": requirement_id,
            "level": level_by_id[requirement_id],
            "title": selected["title"],
        },
        "ancestors": ancestors,
        "descendants": descendants,
        "codeLocations": code_locations,
        "tracedPaths": traced_paths,
        "tracedPathsTruncated": bool(truncated or cut),
        "unresolvedAnnotations": [],
        "note": note,
    }
    return _finish(result)


def related_code(
    model: Dict[str, Any],
    file: str,
    symbol: Optional[str] = None,
    line: Optional[int] = None,
) -> Dict[str, Any]:
    """
    @satisfies TW-LLR-063
    """
    hierarchy, reqs, req_by_id, req_order, level_by_id, down_edges, up_edges = _index_maps(model)
    if (symbol is None) == (line is None):
        raise RelatedError("bad-selector", "exactly one of symbol or line must be supplied with --file")
    code_contents = model.get("codeContents")
    if not isinstance(code_contents, dict) or file not in code_contents:
        raise RelatedError("file-not-found", f"code file {file!r} is not in model.codeContents")
    text = code_contents[file]
    if not isinstance(text, str):
        raise RelatedError("invalid-model", f"codeContents[{file!r}] is not text")
    line_count = len(text.splitlines())
    if line is not None:
        if not isinstance(line, int) or isinstance(line, bool) or line < 1:
            raise RelatedError("bad-line", "line must be a positive integer")
        if line > line_count:
            raise RelatedError(
                "line-out-of-range",
                f"line {line} exceeds {file} which has {line_count} lines",
            )
        selected = {
            "kind": "code", "id": f"{file}:{line}", "file": file, "symbol": None, "line": line
        }
    else:
        assert symbol is not None
        if not symbol.strip():
            raise RelatedError("bad-symbol", "symbol must be a non-empty string")
        selected = {
            "kind": "code", "id": f"{file}#{symbol}", "file": file, "symbol": symbol, "line": None
        }

    base_code_locations = model.get("codeLocations", [])
    matched: List[Dict[str, Any]] = []
    for loc in base_code_locations:
        if not isinstance(loc, dict) or loc.get("file") != file:
            continue
        if symbol is not None:
            if loc.get("symbol") == symbol:
                matched.append(loc)
        else:
            start = loc.get("commentStartLine")
            end = loc.get("endLine")
            if isinstance(start, int) and isinstance(end, int) and start <= line <= end:
                matched.append(loc)

    if symbol is not None and not matched:
        present = re.search(
            r"(?<![A-Za-z0-9_])" + re.escape(symbol) + r"(?![A-Za-z0-9_])", text
        )
        if not present:
            raise RelatedError(
                "symbol-not-found",
                f"symbol {symbol!r} was not found in {file} and has no annotation location",
            )

    resolved = [
        loc for loc in matched
        if loc.get("requirementId") in req_by_id and loc.get("status") == "linked"
    ]
    unresolved: List[Dict[str, Any]] = []
    for loc in matched:
        if loc in resolved:
            continue
        rid = loc.get("requirementId")
        if rid not in req_by_id:
            reason = "requirement-not-in-hierarchy"
        else:
            reason = f"annotation-status-{loc.get('status')}"
        unresolved.append(
            {
                "uid": loc.get("uid"),
                "requirementId": rid,
                "status": loc.get("status"),
                "file": file,
                "symbol": loc.get("symbol"),
                "line": loc.get("tagLine"),
                "reason": reason,
            }
        )

    resolved_llrs = sorted(
        {loc["requirementId"] for loc in resolved}, key=lambda rid: req_order[rid]
    )
    uid_by_llr: Dict[str, List[str]] = {}
    for loc in resolved:
        uid_by_llr.setdefault(loc["requirementId"], []).append(loc["uid"])

    if not matched:
        status = "no-annotation"
        ancestors: List[Dict[str, Any]] = []
        descendants: List[Dict[str, Any]] = []
        code_locations: List[Dict[str, Any]] = []
        traced_paths: List[Dict[str, Any]] = []
        truncated = False
        note = (
            f"代码块 {selected['id']} 没有任何 @satisfies 标注，未关联到已导入需求；"
            "no-annotation，平台不按名称或邻近性推断关联。"
        )
    elif not resolved_llrs:
        status = "unresolved-only"
        ancestors = []
        descendants = []
        code_locations = [copy.deepcopy(loc) for loc in matched]
        traced_paths = []
        truncated = False
        note = (
            f"代码块 {selected['id']} 的标注引用了未导入/未链接的需求 "
            f"({', '.join(sorted({str(loc.get('requirementId')) for loc in matched}))})；"
            "unresolved-only，未建立到三层层级图的追溯，详见 unresolvedAnnotations。"
        )
    else:
        status = "ok"
        # Ancestors: matched LLRs first (distance 0, matched=True), then every
        # upstream requirement with its distance to the nearest matched LLR.
        ancestor_entries: Dict[str, Dict[str, Any]] = {}
        for rid in resolved_llrs:
            ancestor_entries[rid] = {
                "id": rid,
                "level": level_by_id[rid],
                "title": req_by_id[rid]["title"],
                "distance": 0,
                "pathIds": [rid],
                "pathCount": 1,
                "matched": True,
            }
        reachable: set = set()
        for rid in resolved_llrs:
            reachable |= _closure(rid, up_edges)
        for aid in sorted(reachable, key=lambda x: req_order[x]):
            if aid in ancestor_entries:
                continue
            best = None
            total = 0
            for mrid in resolved_llrs:
                path = _shortest_edge_path(aid, mrid, down_edges, up_edges, req_order)
                if path is None:
                    continue
                count = _count_paths(aid, mrid, down_edges)
                total += count
                key = (len(path[0]) - 1, req_order[mrid])
                if best is None or key < best[0]:
                    best = (key, path)
            if best is None:
                continue
            ancestor_entries[aid] = {
                "id": aid,
                "level": level_by_id[aid],
                "title": req_by_id[aid]["title"],
                "distance": best[0][0],
                "pathIds": best[1][0],
                "pathCount": total,
                "matched": False,
            }
        ancestors = sorted(
            ancestor_entries.values(), key=lambda item: (item["distance"], req_order[item["id"]])
        )
        descendants = []
        code_locations = [copy.deepcopy(loc) for loc in matched]
        traced_paths = []
        truncated = False
        for mrid in resolved_llrs:
            entries, _c1, cut = _entry_exit_paths(
                mrid, reqs, req_order, down_edges, up_edges, limit=MAX_TRACED_PATHS
            )
            truncated = truncated or cut
            uids = uid_by_llr.get(mrid, [])
            for nodes, link_ids in entries:
                if len(traced_paths) >= MAX_TRACED_PATHS:
                    truncated = True
                    break
                traced_paths.append(_trace_record(nodes, link_ids, req_by_id, uids))
            if truncated and len(traced_paths) >= MAX_TRACED_PATHS:
                break
        traced_paths.sort(key=lambda t: (tuple(t["requirementIds"]), tuple(t["linkIds"])))
        note_parts = [
            f"代码块 {selected['id']} 直接标注的需求为 "
            + "、".join(resolved_llrs)
            + "；已列出这些需求及其全部上游祖先与完整溯源链，代码本身没有需求意义上的下游。"
        ]
        if unresolved:
            note_parts.append(f"另有 {len(unresolved)} 条未解析标注，见 unresolvedAnnotations。")
        note = "".join(note_parts)

    result = {
        "status": status,
        "selected": selected,
        "ancestors": ancestors,
        "descendants": descendants,
        "codeLocations": code_locations,
        "tracedPaths": traced_paths,
        "tracedPathsTruncated": truncated,
        "unresolvedAnnotations": unresolved,
        "note": note,
    }
    return _finish(result)
