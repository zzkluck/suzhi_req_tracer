"""Read-only, deterministic baseline diff and suspect candidates for TraceWeave.

This module is a pure, standard-library-only domain function layer.  It
compares two already-imported ``traceweave/v1`` canonical models (base only,
or extended with a ``hierarchy`` overlay) and never writes to either model,
to DOORS, or to source code.

Public API
----------
``derive_baseline_diff(old_model, new_model)``
    Return a ``traceweave.baseline-diff/v1`` dictionary.

``derive_suspect_candidates(old_model, new_model, *, diff=None)``
    Return only the ``suspectCandidates`` mapping of the same result.  When
    ``diff`` is supplied it is checked for exact agreement with a fresh
    derivation; it is never trusted as an unchecked input.

``diff_models``
    Alias of ``derive_baseline_diff``.

``DiffError``
    ``ValueError`` subclass carrying stable ``code`` / ``message`` / ``path``
    attributes.  Any validation failure aborts the whole call.

CLI::

    python3 -m traceweave_platform.diffing OLD.json NEW.json [--out diff.json]

The authoritative contract, key rules, ordering and limitations are in
``platform/docs/DIFFING.md``.  The suspect list is a machine-candidate
review aid, not a validity verdict, defect report, verification result or
impact proof.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

__all__ = [
    "SCHEMA_VERSION",
    "SUSPECT_RULES_VERSION",
    "SUSPECT_STATUS",
    "DiffError",
    "derive_baseline_diff",
    "derive_suspect_candidates",
    "diff_models",
    "main",
]

SCHEMA_VERSION = "traceweave.baseline-diff/v1"
SUSPECT_RULES_VERSION = "traceweave.suspect-rules/v1"
SUSPECT_STATUS = "machine-candidates-unconfirmed"
SUSPECT_NOTE = (
    "仅基于两个已导入快照中的显式关系和保守字段变更规则；"
    "不是 invalid、不是缺陷结论、不写回来源"
)

# Compared requirement attributes, in report order.  Only title/text are
# substantive and may trigger a suspect candidate; status/level are reported
# but never trigger one.
REQUIREMENT_FIELDS = ("title", "text", "status", "level")
SUBSTANTIVE_FIELDS = ("title", "text")

# Human-friendly hierarchy order, then any other level alphabetically.
_KNOWN_LEVEL_ORDER = ("TOP", "HLR", "LLR")


class DiffError(ValueError):
    """Stable, whole-call failure raised for invalid input or CLI I/O errors."""

    def __init__(self, code: str, message: str, *, path: Optional[str] = None) -> None:
        self.code = code
        self.message = message
        self.path = path
        super().__init__(message)


def _fail(code: str, path: str, detail: str) -> None:
    location = f"{path}: " if path else ""
    raise DiffError(code, location + detail, path=path)


# ---------------------------------------------------------------------------
# Scalar validation / normalization
# ---------------------------------------------------------------------------


def _normalize_newlines(value: Any) -> Any:
    """Normalize line endings for comparison/reporting, without touching spaces.

    Only CRLF and lone CR become LF.  Leading/trailing whitespace, Unicode
    normalization and every other string transformation are deliberately
    left alone: this is not a fuzzy text matcher.

    @satisfies TW-LLR-019
    """

    if isinstance(value, str):
        return value.replace("\r\n", "\n").replace("\r", "\n")
    return value


def _check_scalar(value: Any, code: str, path: str, what: str) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            _fail("non-finite-number", path, f"{what} must be a finite number")
        return value
    _fail(code, path, f"{what} must be a JSON scalar (string, number, boolean or null)")
    return None  # unreachable; keeps type checkers happy


def _require_nonempty_string(value: Any, code: str, path: str, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(code, path, f"{what} must be a non-empty string")
    return value


def _typed_equal(left: Any, right: Any) -> bool:
    """Type-tagged equality over JSON scalars: True != 1 and 1 != 1.0.

    @satisfies TW-LLR-019
    """

    return type(left) is type(right) and left == right


def _relation_key(parts: Sequence[str]) -> str:
    """Unambiguous printable key: compact JSON array of its string parts."""

    return json.dumps(list(parts), ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _sort_levels(levels: Any) -> List[str]:
    known = {name: index for index, name in enumerate(_KNOWN_LEVEL_ORDER)}
    return sorted(levels, key=lambda name: (known.get(name, len(known)), name))


# ---------------------------------------------------------------------------
# Input canonicalization (never mutates inputs)
# ---------------------------------------------------------------------------


def _requirement_status(raw: Mapping, path: str) -> Any:
    # A top-level ``status`` wins when the key is present, even if its value is
    # null; otherwise the canonical ``source.status`` is used.
    if "status" in raw:
        return _check_scalar(raw["status"], "requirement-invalid", path + ".status", "status")
    source = raw.get("source")
    if isinstance(source, Mapping) and "status" in source:
        return _check_scalar(
            source["status"], "requirement-invalid", path + ".source.status", "source.status"
        )
    return None


def _canonical_requirement(raw: Any, path: str, *, overlay: bool) -> Dict[str, Any]:
    """Validate and project title/text/status/level, treating base rows as LLR.

    @satisfies TW-LLR-018
    @satisfies TW-LLR-019
    """

    if not isinstance(raw, Mapping):
        _fail("requirement-invalid", path, "requirement must be a mapping")
    req_id = _require_nonempty_string(raw.get("id"), "requirement-invalid", path + ".id", "id")

    if overlay:
        level = _require_nonempty_string(
            raw.get("level"), "requirement-invalid", path + ".level", "hierarchy requirement level"
        )
    else:
        # The base model is the low-level snapshot: its requirements are LLRs.
        level = "LLR"

    title = None
    if "title" in raw:
        title = _check_scalar(
            raw["title"], "requirement-invalid", path + ".title", "title"
        )
        title = _normalize_newlines(title)
    text = None
    if "text" in raw:
        text = _check_scalar(raw["text"], "requirement-invalid", path + ".text", "text")
        text = _normalize_newlines(text)
    status = _requirement_status(raw, path)

    return {"id": req_id, "level": level, "title": title, "text": text, "status": status}


def _canonical_link(raw: Any, path: str) -> Dict[str, Any]:
    """Validate the (upstreamId, downstreamId, relation) link identity fields.

    @satisfies TW-LLR-019
    """

    if not isinstance(raw, Mapping):
        _fail("link-invalid", path, "link must be a mapping")
    upstream = _require_nonempty_string(
        raw.get("upstreamId"), "link-invalid", path + ".upstreamId", "upstreamId"
    )
    downstream = _require_nonempty_string(
        raw.get("downstreamId"), "link-invalid", path + ".downstreamId", "downstreamId"
    )
    relation = _require_nonempty_string(
        raw.get("relation"), "link-invalid", path + ".relation", "relation"
    )
    # Missing status is read as the canonical active state; explicit null stays null.
    status = _check_scalar(raw.get("status", "active"), "link-invalid", path + ".status", "status")
    return {"upstreamId": upstream, "downstreamId": downstream, "relation": relation, "status": status}


def _canonical_code_location(raw: Any, path: str) -> Dict[str, Any]:
    """Validate the (requirementId, file, symbol, tag) code-anchor identity fields.

    @satisfies TW-LLR-019
    """

    if not isinstance(raw, Mapping):
        _fail("code-location-invalid", path, "code location must be a mapping")
    requirement_id = _require_nonempty_string(
        raw.get("requirementId"),
        "code-location-invalid",
        path + ".requirementId",
        "requirementId",
    )
    file_name = _require_nonempty_string(raw.get("file"), "code-location-invalid", path + ".file", "file")
    symbol = _require_nonempty_string(
        raw.get("symbol"), "code-location-invalid", path + ".symbol", "symbol"
    )
    tag = _require_nonempty_string(raw.get("tag"), "code-location-invalid", path + ".tag", "tag")
    # Missing status is read as the canonical linked state; explicit null stays null.
    status = _check_scalar(raw.get("status", "linked"), "code-location-invalid", path + ".status", "status")
    return {
        "requirementId": requirement_id,
        "file": file_name,
        "symbol": symbol,
        "tag": tag,
        "status": status,
    }


def _canonicalize(model: Any, side: str) -> Dict[str, Any]:
    """Validate one whole snapshot before any output is produced.

    @satisfies TW-LLR-018
    @satisfies TW-LLR-019
    """

    if not isinstance(model, Mapping):
        _fail("model-not-mapping", side, "model must be a mapping (JSON object)")

    if "schemaVersion" in model:
        version = model["schemaVersion"]
        if version != "traceweave/v1":
            _fail(
                "unsupported-schema-version",
                side + ".schemaVersion",
                f"expected 'traceweave/v1', got {version!r}",
            )

    generated_at = model.get("generatedAt")
    if generated_at is not None and not isinstance(generated_at, str):
        _fail("invalid-metadata", side + ".generatedAt", "generatedAt must be a string or null")

    project_name: Optional[str]
    project = model.get("project")
    if project is None:
        project_name = None
    elif isinstance(project, str):
        project_name = project
    elif isinstance(project, Mapping):
        candidate = project.get("name")
        if candidate is not None and not isinstance(candidate, str):
            _fail("invalid-metadata", side + ".project.name", "project.name must be a string or null")
        project_name = candidate
    else:
        _fail("invalid-metadata", side + ".project", "project must be a mapping, string or null")

    hierarchy = model.get("hierarchy")
    if hierarchy is not None:
        if not isinstance(hierarchy, Mapping):
            _fail("hierarchy-invalid", side + ".hierarchy", "hierarchy must be a mapping")
        if "schemaVersion" in hierarchy and hierarchy["schemaVersion"] != "traceweave.hierarchy/v1":
            _fail(
                "unsupported-schema-version",
                side + ".hierarchy.schemaVersion",
                f"expected 'traceweave.hierarchy/v1', got {hierarchy['schemaVersion']!r}",
            )
        raw_requirements = hierarchy.get("requirements")
        if not isinstance(raw_requirements, list):
            _fail(
                "hierarchy-requirements-invalid",
                side + ".hierarchy.requirements",
                "hierarchy.requirements must be a list",
            )
        raw_links = hierarchy.get("links")
        if not isinstance(raw_links, list):
            _fail(
                "hierarchy-links-invalid",
                side + ".hierarchy.links",
                "hierarchy.links must be a list",
            )
        requirements_path = side + ".hierarchy.requirements"
        overlay = True
    else:
        raw_requirements = model.get("requirements")
        if not isinstance(raw_requirements, list):
            _fail(
                "requirements-invalid",
                side + ".requirements",
                "a base-only model requires a requirements list",
            )
        raw_links = None
        requirements_path = side + ".requirements"
        overlay = False

    requirements: Dict[str, Dict[str, Any]] = {}
    for index, raw in enumerate(raw_requirements):
        canonical = _canonical_requirement(raw, f"{requirements_path}[{index}]", overlay=overlay)
        req_id = canonical["id"]
        if req_id in requirements:
            _fail(
                "requirement-id-duplicate",
                f"{requirements_path}[{index}].id",
                f"duplicate requirement id {req_id!r}",
            )
        requirements[req_id] = canonical

    links: Optional[Dict[Tuple[str, str, str], Dict[str, Any]]] = None
    if raw_links is not None:
        links = {}
        for index, raw in enumerate(raw_links):
            path = f"{side}.hierarchy.links[{index}]"
            canonical = _canonical_link(raw, path)
            key = (canonical["upstreamId"], canonical["downstreamId"], canonical["relation"])
            if key in links:
                _fail("link-key-duplicate", path, f"duplicate link key {_relation_key(key)}")
            links[key] = canonical

    raw_code_locations = model.get("codeLocations")
    if not isinstance(raw_code_locations, list):
        _fail(
            "code-locations-invalid",
            side + ".codeLocations",
            "a canonical model requires a codeLocations list (it may be empty)",
        )
    code_locations: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {}
    for index, raw in enumerate(raw_code_locations):
        path = f"{side}.codeLocations[{index}]"
        canonical = _canonical_code_location(raw, path)
        key = (canonical["requirementId"], canonical["file"], canonical["symbol"], canonical["tag"])
        if key in code_locations:
            _fail("code-location-key-duplicate", path, f"duplicate code location key {_relation_key(key)}")
        code_locations[key] = canonical

    levels = _sort_levels({req["level"] for req in requirements.values()})
    return {
        "generated_at": generated_at,
        "project": project_name,
        "has_hierarchy": hierarchy is not None,
        "requirements": requirements,
        "links": links,
        "code_locations": code_locations,
        "levels": levels,
    }


# ---------------------------------------------------------------------------
# Projections of canonical records
# ---------------------------------------------------------------------------


def _public_requirement(req: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "id": req["id"],
        "level": req["level"],
        "title": req["title"],
        "text": req["text"],
        "status": req["status"],
    }


def _public_link(link: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "key": _relation_key((link["upstreamId"], link["downstreamId"], link["relation"])),
        "upstreamId": link["upstreamId"],
        "downstreamId": link["downstreamId"],
        "relation": link["relation"],
        "status": link["status"],
    }


def _public_code_location(location: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "key": _relation_key(
            (location["requirementId"], location["file"], location["symbol"], location["tag"])
        ),
        "requirementId": location["requirementId"],
        "file": location["file"],
        "symbol": location["symbol"],
        "tag": location["tag"],
        "status": location["status"],
    }


def _meta(snapshot: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "modelGeneratedAt": snapshot["generated_at"],
        "project": snapshot["project"],
        "scope": {"levels": list(snapshot["levels"]), "hasHierarchy": snapshot["has_hierarchy"]},
    }


# ---------------------------------------------------------------------------
# Diff dimensions
# ---------------------------------------------------------------------------


def _diff_requirements(old_snap: Mapping[str, Any], new_snap: Mapping[str, Any]) -> Dict[str, Any]:
    """Report added/removed/changed requirements over the canonical projections.

    @satisfies TW-LLR-019
    """

    old_reqs = old_snap["requirements"]
    new_reqs = new_snap["requirements"]
    old_ids = set(old_reqs)
    new_ids = set(new_reqs)
    added = [_public_requirement(new_reqs[req_id]) for req_id in sorted(new_ids - old_ids)]
    removed = [_public_requirement(old_reqs[req_id]) for req_id in sorted(old_ids - new_ids)]
    changed: List[Dict[str, Any]] = []
    for req_id in sorted(old_ids & new_ids):
        old_req = old_reqs[req_id]
        new_req = new_reqs[req_id]
        changed_fields: List[str] = []
        changes: Dict[str, Any] = {}
        for field in REQUIREMENT_FIELDS:
            if not _typed_equal(old_req[field], new_req[field]):
                changed_fields.append(field)
                changes[field] = {"old": old_req[field], "new": new_req[field]}
        if changed_fields:
            changed.append(
                {
                    "id": req_id,
                    "level": new_req["level"],
                    "title": new_req["title"],
                    "changedFields": changed_fields,
                    "changes": changes,
                }
            )
    return {"added": added, "removed": removed, "changed": changed}


def _diff_links(old_snap: Mapping[str, Any], new_snap: Mapping[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Diff links by triple key and mark missing hierarchy as not-comparable/not-present.

    @satisfies TW-LLR-019
    """

    warnings: List[Dict[str, str]] = []
    both = old_snap["has_hierarchy"] and new_snap["has_hierarchy"]
    if both:
        old_links = old_snap["links"]
        new_links = new_snap["links"]
        old_keys = set(old_links)
        new_keys = set(new_links)
        added = [_public_link(new_links[key]) for key in sorted(new_keys - old_keys)]
        removed = [_public_link(old_links[key]) for key in sorted(old_keys - new_keys)]
        changed: List[Dict[str, Any]] = []
        for key in sorted(old_keys & new_keys):
            old_link = old_links[key]
            new_link = new_links[key]
            if not _typed_equal(old_link["status"], new_link["status"]):
                changed.append(
                    {
                        "key": _relation_key(key),
                        "upstreamId": key[0],
                        "downstreamId": key[1],
                        "relation": key[2],
                        "changedFields": ["status"],
                        "old": _public_link(old_link),
                        "new": _public_link(new_link),
                        "changes": {"status": {"old": old_link["status"], "new": new_link["status"]}},
                    }
                )
        return {
            "status": "comparable",
            "reason": None,
            "added": added,
            "removed": removed,
            "changed": changed,
        }, warnings

    if not old_snap["has_hierarchy"] and not new_snap["has_hierarchy"]:
        status = "not-present"
        reason = "neither snapshot has a hierarchy overlay"
        warning_code = "hierarchy-links-not-present"
        warning_message = (
            "Hierarchy links are not present in either snapshot; link counts are zero because "
            "the dimension was not compared, not because no links exist."
        )
    elif not old_snap["has_hierarchy"]:
        status = "not-comparable"
        reason = "old snapshot has no hierarchy overlay"
        warning_code = "hierarchy-links-not-comparable"
        warning_message = (
            "Hierarchy links cannot be compared because the old snapshot has no hierarchy overlay; "
            "link counts are zero because the dimension was not compared."
        )
    else:
        status = "not-comparable"
        reason = "new snapshot has no hierarchy overlay"
        warning_code = "hierarchy-links-not-comparable"
        warning_message = (
            "Hierarchy links cannot be compared because the new snapshot has no hierarchy overlay; "
            "link counts are zero because the dimension was not compared."
        )
    warnings.append({"code": warning_code, "dimension": "hierarchyLinks", "message": warning_message})
    return {
        "status": status,
        "reason": reason,
        "added": [],
        "removed": [],
        "changed": [],
    }, warnings


def _diff_code_locations(old_snap: Mapping[str, Any], new_snap: Mapping[str, Any]) -> Dict[str, Any]:
    """Diff code anchors by quadruple key, reporting added/removed/status changes.

    @satisfies TW-LLR-019
    """

    old_locs = old_snap["code_locations"]
    new_locs = new_snap["code_locations"]
    old_keys = set(old_locs)
    new_keys = set(new_locs)
    added = [_public_code_location(new_locs[key]) for key in sorted(new_keys - old_keys)]
    removed = [_public_code_location(old_locs[key]) for key in sorted(old_keys - new_keys)]
    changed: List[Dict[str, Any]] = []
    for key in sorted(old_keys & new_keys):
        old_loc = old_locs[key]
        new_loc = new_locs[key]
        if not _typed_equal(old_loc["status"], new_loc["status"]):
            changed.append(
                {
                    "key": _relation_key(key),
                    "requirementId": key[0],
                    "file": key[1],
                    "symbol": key[2],
                    "tag": key[3],
                    "changedFields": ["status"],
                    "old": _public_code_location(old_loc),
                    "new": _public_code_location(new_loc),
                    "changes": {"status": {"old": old_loc["status"], "new": new_loc["status"]}},
                }
            )
    return {"added": added, "removed": removed, "changed": changed}


# ---------------------------------------------------------------------------
# Diagnostic dangling records (kept apart from suspects)
# ---------------------------------------------------------------------------


def _collect_dangling(snapshot: Mapping[str, Any]) -> List[Tuple[int, Tuple[str, ...], Dict[str, Any]]]:
    """Relation records that claim to be usable but name an absent endpoint.

    Records already marked ``orphan`` (code) or non-``active`` (links) are not
    repeated here.  This is a diagnostic, not an impact or validity claim.
    """

    reqs = snapshot["requirements"]
    rows: List[Tuple[int, Tuple[str, ...], Dict[str, Any]]] = []

    links = snapshot["links"]
    if links is not None:
        for key in sorted(links):
            link = links[key]
            if link["status"] != "active":
                continue
            missing: List[Dict[str, str]] = []
            if key[0] not in reqs:
                missing.append({"side": "upstream", "id": key[0]})
            if key[1] not in reqs:
                missing.append({"side": "downstream", "id": key[1]})
            if missing:
                rows.append(
                    (
                        0,
                        key,
                        {
                            "relationKind": "hierarchy-link",
                            "relationKey": _relation_key(key),
                            "snapshot": snapshot["name"],
                            "upstreamId": key[0],
                            "downstreamId": key[1],
                            "relation": key[2],
                            "status": link["status"],
                            "missingEndpoints": missing,
                        },
                    )
                )

    for key in sorted(snapshot["code_locations"]):
        location = snapshot["code_locations"][key]
        if location["status"] != "linked":
            continue
        if key[0] not in reqs:
            rows.append(
                (
                    1,
                    key,
                    {
                        "relationKind": "code-location",
                        "relationKey": _relation_key(key),
                        "snapshot": snapshot["name"],
                        "requirementId": key[0],
                        "codeLocationRef": {
                            "requirementId": key[0],
                            "file": key[1],
                            "symbol": key[2],
                            "tag": key[3],
                        },
                        "status": location["status"],
                        "missingEndpoints": [{"side": "requirement", "id": key[0]}],
                    },
                )
            )
    return rows


# ---------------------------------------------------------------------------
# Suspect candidates
# ---------------------------------------------------------------------------


def _rule_catalogue() -> List[Dict[str, Any]]:
    return [
        {
            "id": "hierarchy-link-endpoint-substantive-change",
            "relationKind": "hierarchy-link",
            "triggerFields": list(SUBSTANTIVE_FIELDS),
            "triggerSides": ["upstream", "downstream"],
            "condition": (
                "same directed relation key (upstreamId, downstreamId, relation) present with "
                "status 'active' in both snapshots; the referenced upstream and/or downstream "
                "requirement exists in both snapshots and its title or text changed"
            ),
        },
        {
            "id": "code-location-requirement-substantive-change",
            "relationKind": "code-location",
            "triggerFields": list(SUBSTANTIVE_FIELDS),
            "triggerSides": ["requirement"],
            "condition": (
                "same code anchor key (requirementId, file, symbol, tag) present with status "
                "'linked' in both snapshots; the referenced requirement exists in both "
                "snapshots and its title or text changed"
            ),
        },
    ]


def _suspect_candidates(
    old_snap: Mapping[str, Any],
    new_snap: Mapping[str, Any],
    substantive_changes: Mapping[str, Sequence[str]],
) -> Dict[str, Any]:
    """Build unconfirmed machine candidates from title/text changes only.

    @satisfies TW-LLR-020
    """

    hierarchy_analyzed = old_snap["has_hierarchy"] and new_snap["has_hierarchy"]
    raw_items: List[Tuple[int, Tuple[str, ...], Dict[str, Any]]] = []

    if hierarchy_analyzed:
        old_links = old_snap["links"]
        new_links = new_snap["links"]
        for key in sorted(set(old_links) & set(new_links)):
            old_link = old_links[key]
            new_link = new_links[key]
            if old_link["status"] != "active" or new_link["status"] != "active":
                continue
            upstream_id, downstream_id, relation = key
            triggers: List[Dict[str, Any]] = []
            if upstream_id in substantive_changes:
                triggers.append(
                    {
                        "side": "upstream",
                        "changedArtifactId": upstream_id,
                        "changedFields": list(substantive_changes[upstream_id]),
                    }
                )
            if downstream_id in substantive_changes:
                triggers.append(
                    {
                        "side": "downstream",
                        "changedArtifactId": downstream_id,
                        "changedFields": list(substantive_changes[downstream_id]),
                    }
                )
            if triggers:
                raw_items.append(
                    (
                        0,
                        key,
                        {
                            "relationKind": "hierarchy-link",
                            "relationKey": _relation_key(key),
                            "ruleId": "hierarchy-link-endpoint-substantive-change",
                            "upstreamId": upstream_id,
                            "downstreamId": downstream_id,
                            "relation": relation,
                            "direction": "upstream-to-downstream",
                            "triggers": triggers,
                        },
                    )
                )

    old_locs = old_snap["code_locations"]
    new_locs = new_snap["code_locations"]
    for key in sorted(set(old_locs) & set(new_locs)):
        if old_locs[key]["status"] != "linked" or new_locs[key]["status"] != "linked":
            continue
        requirement_id, file_name, symbol, tag = key
        if requirement_id not in substantive_changes:
            continue
        raw_items.append(
            (
                1,
                key,
                {
                    "relationKind": "code-location",
                    "relationKey": _relation_key(key),
                    "ruleId": "code-location-requirement-substantive-change",
                    "requirementId": requirement_id,
                    "codeLocationRef": {
                        "requirementId": requirement_id,
                        "file": file_name,
                        "symbol": symbol,
                        "tag": tag,
                    },
                    "relation": tag,
                    "direction": "requirement-to-code",
                    "triggers": [
                        {
                            "side": "requirement",
                            "changedArtifactId": requirement_id,
                            "changedFields": list(substantive_changes[requirement_id]),
                        }
                    ],
                },
            )
        )

    # ``raw_items`` is already in canonical order: hierarchy links by relation
    # tuple, then code locations by anchor tuple.  IDs are positional only.
    items: List[Dict[str, Any]] = []
    for ordinal, (_, _, payload) in enumerate(raw_items, start=1):
        item: Dict[str, Any] = {"id": f"suspect-{ordinal:04d}"}
        item.update(payload)
        item["status"] = "unconfirmed"
        # ``trigger`` is a compatibility convenience equal to the first trigger;
        # ``triggers`` is the complete, authoritative trigger list.
        item["trigger"] = payload["triggers"][0]
        items.append(item)

    return {
        "rulesVersion": SUSPECT_RULES_VERSION,
        "status": SUSPECT_STATUS,
        "note": SUSPECT_NOTE,
        "triggerFields": list(SUBSTANTIVE_FIELDS),
        "rules": _rule_catalogue(),
        "coverage": {
            "onlyExplicitRelationsInBothSnapshots": True,
            "completeImpactSet": False,
            "hierarchyLinksAnalyzed": hierarchy_analyzed,
            "codeLocationsAnalyzed": True,
            "danglingRelationsReportedSeparately": True,
            "note": (
                "仅分析两个已导入快照中均存在的显式关系；未导入的关系、未采集的层次和快照外影响不可见。"
                "候选不等同于完整影响集，需人工复核。"
            ),
        },
        "items": items,
    }


# ---------------------------------------------------------------------------
# Main derivation
# ---------------------------------------------------------------------------


def derive_baseline_diff(old_model: Mapping[str, Any], new_model: Mapping[str, Any]) -> Dict[str, Any]:
    """Compare two canonical models and return a deterministic diff mapping.

    The call is pure with respect to its arguments: inputs are only read.
    Validation covers both complete models before any result is assembled, so
    an invalid input always raises :class:`DiffError` (a ``ValueError``) and
    never yields a partial diff.

    @satisfies TW-LLR-018
    @satisfies TW-LLR-019
    @satisfies TW-LLR-020
    """

    old_snap = _canonicalize(old_model, "old")
    new_snap = _canonicalize(new_model, "new")
    old_snap["name"] = "old"
    new_snap["name"] = "new"

    requirements = _diff_requirements(old_snap, new_snap)
    links, warnings = _diff_links(old_snap, new_snap)
    code_locations = _diff_code_locations(old_snap, new_snap)

    substantive_changes: Dict[str, List[str]] = {}
    for item in requirements["changed"]:
        substantive = [field for field in item["changedFields"] if field in SUBSTANTIVE_FIELDS]
        if substantive:
            substantive_changes[item["id"]] = substantive

    suspects = _suspect_candidates(old_snap, new_snap, substantive_changes)

    dangling_raw = _collect_dangling(old_snap) + _collect_dangling(new_snap)
    dangling_raw.sort(key=lambda row: (0 if row[2]["snapshot"] == "old" else 1, row[0], row[1]))
    dangling_relations = [row[2] for row in dangling_raw]

    if old_snap["levels"] != new_snap["levels"] or old_snap["has_hierarchy"] != new_snap["has_hierarchy"]:
        old_levels = ", ".join(old_snap["levels"]) or "(none)"
        new_levels = ", ".join(new_snap["levels"]) or "(none)"
        warnings.append(
            {
                "code": "scope-mismatch",
                "dimension": "requirements",
                "message": (
                    "Snapshots were compared over different requirement scopes "
                    f"(old levels: {old_levels}; new levels: {new_levels}); "
                    "added or removed requirements may reflect import scope rather than changed content."
                ),
            }
        )
    warnings.sort(key=lambda warning: (warning["code"], warning["dimension"], warning["message"]))

    links_status = links["status"]
    dimensions: Dict[str, Dict[str, Any]] = {
        "requirements": {"status": "comparable"},
        "hierarchyLinks": {"status": links_status},
        "codeLocations": {"status": "comparable"},
    }
    not_comparable: List[Dict[str, str]] = []
    if links_status != "comparable":
        reason = links["reason"]
        assert isinstance(reason, str)
        dimensions["hierarchyLinks"]["reason"] = reason
        not_comparable.append({"dimension": "hierarchyLinks", "reason": reason})

    summary = {
        "requirementsAdded": len(requirements["added"]),
        "requirementsRemoved": len(requirements["removed"]),
        "requirementsChanged": len(requirements["changed"]),
        "linksAdded": len(links["added"]),
        "linksRemoved": len(links["removed"]),
        "linksChanged": len(links["changed"]),
        "codeLocationsAdded": len(code_locations["added"]),
        "codeLocationsRemoved": len(code_locations["removed"]),
        "codeLocationsChanged": len(code_locations["changed"]),
        "totalChanges": (
            len(requirements["added"])
            + len(requirements["removed"])
            + len(requirements["changed"])
            + len(links["added"])
            + len(links["removed"])
            + len(links["changed"])
            + len(code_locations["added"])
            + len(code_locations["removed"])
            + len(code_locations["changed"])
        ),
        "suspectCandidateCount": len(suspects["items"]),
    }

    return {
        "schemaVersion": SCHEMA_VERSION,
        "old": _meta(old_snap),
        "new": _meta(new_snap),
        "comparable": True,
        "summary": summary,
        "requirements": requirements,
        "links": links,
        "codeLocations": code_locations,
        "suspectCandidates": suspects,
        "danglingRelations": dangling_relations,
        "dimensions": dimensions,
        "notComparable": not_comparable,
        "warnings": warnings,
    }


def derive_suspect_candidates(
    old_model: Mapping[str, Any],
    new_model: Mapping[str, Any],
    *,
    diff: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Return the ``suspectCandidates`` mapping for two canonical models.

    When ``diff`` is provided it must be a mapping strictly equal to the full
    result of :func:`derive_baseline_diff` for these same two models; it is
    verified against a fresh derivation and a mismatch raises
    :class:`DiffError` with code ``diff-mismatch``.  The supplied mapping is
    never modified.  Suspects are derived only from explicit relations present
    in both snapshots and title/text changes; they are unconfirmed candidates.

    @satisfies TW-LLR-020
    """

    computed = derive_baseline_diff(old_model, new_model)
    if diff is not None:
        if not isinstance(diff, Mapping):
            raise DiffError("invalid-diff", "diff must be a mapping returned by derive_baseline_diff")
        try:
            supplied_text = json.dumps(
                diff, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
            )
            expected_text = json.dumps(
                computed, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
            )
        except (TypeError, ValueError) as exc:
            raise DiffError("invalid-diff", f"diff is not a JSON-serializable mapping: {exc}") from None
        if supplied_text != expected_text:
            raise DiffError(
                "diff-mismatch",
                "the supplied diff does not exactly match derive_baseline_diff(old_model, new_model)",
            )
    return computed["suspectCandidates"]


# ``diff_models`` reads as a verb alias for callers that prefer it.
diff_models = derive_baseline_diff


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _reject_json_constant(token: str) -> Any:
    """Reject NaN/Infinity tokens during strict JSON parsing.

    @satisfies TW-LLR-020
    """

    raise DiffError("non-finite-number", f"non-finite JSON number {token!r} is not accepted")


def _load_model_file(path_text: str, label: str) -> Any:
    path = Path(path_text)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise DiffError("input-read-error", f"cannot read {label} model {path_text!r}: {exc.strerror or exc}") from None
    except UnicodeDecodeError as exc:
        raise DiffError("invalid-json", f"{label} model {path_text!r} is not valid UTF-8: {exc}") from None
    try:
        return json.loads(text, parse_constant=_reject_json_constant)
    except DiffError:
        raise
    except json.JSONDecodeError as exc:
        raise DiffError("invalid-json", f"{label} model {path_text!r} is not valid JSON: {exc}") from None


def _same_file(candidate: Path, existing: Path) -> bool:
    try:
        if candidate.resolve() == existing.resolve():
            return True
        return candidate.exists() and existing.exists() and os.path.samefile(candidate, existing)
    except OSError:
        return False


def _write_atomic(target: Path, text: str) -> None:
    """Atomically write diff output via a same-directory temp file and replace.

    @satisfies TW-LLR-020
    """

    parent = target.parent if str(target.parent) else Path(".")
    temp_name: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(parent),
            prefix=".traceweave-diff-",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temp_name = handle.name
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
    except OSError as exc:
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
        raise DiffError("output-write-error", f"cannot write diff output {str(target)!r}: {exc.strerror or exc}") from None


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m traceweave_platform.diffing",
        description=(
            "Read-only deterministic baseline diff of two TraceWeave canonical models. "
            "Prints traceweave.baseline-diff/v1 JSON; suspect candidates are unconfirmed review aids."
        ),
    )
    parser.add_argument("old_model", metavar="OLD.json", help="path to the older canonical model JSON")
    parser.add_argument("new_model", metavar="NEW.json", help="path to the newer canonical model JSON")
    parser.add_argument(
        "--out",
        metavar="PATH",
        default=None,
        help="write the diff JSON atomically to PATH instead of stdout ('-' means stdout)",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point.  Returns 0 on success, 2 on invalid input or I/O error.

    @satisfies TW-LLR-020
    """

    args = _build_parser().parse_args(argv)
    try:
        old_model = _load_model_file(args.old_model, "old")
        new_model = _load_model_file(args.new_model, "new")
        result = derive_baseline_diff(old_model, new_model)
        text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.out is None or args.out == "-":
            sys.stdout.write(text)
        else:
            target = Path(args.out)
            old_path = Path(args.old_model)
            new_path = Path(args.new_model)
            if _same_file(target, old_path) or _same_file(target, new_path):
                raise DiffError(
                    "output-overwrites-input",
                    "--out must not name either input model; inputs are read-only",
                )
            _write_atomic(target, text)
    except DiffError as exc:
        sys.stderr.write(f"diffing: {exc.code}: {exc.message}\n")
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised through subprocess in tests
    raise SystemExit(main())
