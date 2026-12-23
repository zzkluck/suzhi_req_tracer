"""Assemble and project the optional Google Test traceability domain.

Canonical additive shape (all three top-level keys appear together or not at all)::

    tests      collection + sourceFiles + sourceTemplates + verificationCases
               + unmappedTemplates + orphanVerificationLinks + projection
               + requirementStates + issues
    testCases  registered instances from --gtest_list_tests, joined by (binarySha256, fullName)
    testRuns   accepted/rejected run evidence; raw failure messages are NEVER stored

``stats.tests`` is a separate nested summary.  None of these values touch the
v1 implementation-annotation statistics (``covered`` / ``gaps`` /
``coveragePct`` ...), and ``all_passed`` is an execution state, never a verdict.
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ..errors import ConfigError, InputError
from .common import (
    HEX40_OR_64,
    HEX64,
    MEANING_NOTE,
    OUTCOMES,
    REQUIREMENT_STATES,
    SHA256_PREFIXED,
    TEMPLATE_KEY,
    has_error,
    is_int,
    issue,
    parse_tz_datetime,
    parse_utc_seconds,
    safe_relative,
    sha_prefixed,
)
from .registry import MAX_REGISTRY_BYTES, match_template_to_registered, parse_gtest_list_tests
from .scan import scan_workspace_sources
from .xmlimport import (
    MAX_XML_BYTES,
    import_gtest_run,
    load_manifest_file,
    parse_command_repeat,
    read_bounded_bytes,
)

DEFAULT_SCOPE = "workspace GTest sources and supplied run evidence"

# --------------------------------------------------------------------------- sorting
def _run_sort_key(run: Dict[str, Any]) -> Tuple[Any, str]:
    parsed = parse_tz_datetime(run.get("startedAt"))
    return (parsed or datetime.min.replace(tzinfo=timezone.utc), str(run.get("runId") or ""))


def sort_test_runs(runs: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Canonical testRuns order: startedAt (UTC instant, null first), then runId."""
    return sorted(runs, key=_run_sort_key)


def _template_sort_key(template: Dict[str, Any]) -> Tuple[Any, ...]:
    return (
        str(template.get("file") or ""),
        template.get("line") if is_int(template.get("line")) else 0,
        str(template.get("suite") or ""),
        str(template.get("name") or ""),
        str(template.get("templateKey") or ""),
    )


# --------------------------------------------------------------------------- projection
def _base_execution_state(cases: Sequence[Dict[str, Any]]) -> str:
    """Derive one LLR execution state from its expected-instance cases by priority.

    @satisfies TW-LLR-167
    """
    if not cases:
        return "no_tests"
    outcomes = [case["outcome"] for case in cases]
    if "failed" in outcomes:
        return "failed"
    if "error" in outcomes:
        return "error"
    if all(outcome == "passed" for outcome in outcomes):
        return "all_passed"
    if all(outcome == "notrun" for outcome in outcomes):
        return "notrun"
    return "incomplete"


def _accepted_runs(test_runs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return only runs explicitly marked accepted; rejected evidence never feeds projection.

    @satisfies TW-LLR-165
    @satisfies TW-LLR-166
    """
    return [run for run in test_runs if isinstance(run, dict) and run.get("accepted") is True]


def choose_latest_accepted_run(test_runs: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Pick the accepted run with the latest ``startedAt`` (ties by ``runId``).

    @satisfies TW-LLR-165
    @satisfies TW-LLR-166
    """
    accepted = _accepted_runs(test_runs)
    if not accepted:
        return None
    return sorted(accepted, key=_run_sort_key)[-1]


def compute_projection(
    requirement_ids: Sequence[str],
    source_templates: Sequence[Dict[str, Any]],
    test_cases: Sequence[Dict[str, Any]],
    test_runs: Sequence[Dict[str, Any]],
    collection: Dict[str, Any],
    primary_run_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Derive ``projection`` + per-LLR ``requirementStates`` for one selected run.

    @satisfies TW-LLR-166
    @satisfies TW-LLR-167

    Selection: the explicit ``primary_run_id`` (must name an accepted run), else
    the accepted run with the latest ``startedAt`` (ties by runId).  The default
    is a presentation choice only; every run stays in ``testRuns``.
    """
    accepted = _accepted_runs(test_runs)
    accepted_by_id: Dict[str, Dict[str, Any]] = {}
    for run in accepted:
        accepted_by_id.setdefault(str(run.get("runId")), run)

    selected: Optional[Dict[str, Any]] = None
    if primary_run_id is not None:
        selected = accepted_by_id.get(primary_run_id)
        if selected is None:
            raise ConfigError(f"--primary-run {primary_run_id!r} does not name an accepted test run")
        rule = "explicit-primary-run"
    else:
        selected = choose_latest_accepted_run(test_runs)
        rule = "latest-startedAt-among-accepted" if selected is not None else "none"

    if selected is None:
        return {
            "projection": {
                "status": "no_accepted_run",
                "selectedRunId": None,
                "selectionRule": "none",
                "freshness": None,
                "meaning": MEANING_NOTE,
            },
            "requirementStates": [],
        }

    run_id = str(selected["runId"])
    run_binary = selected["binding"]["binarySha256"]
    freshness = "current" if selected["binding"]["commit"] == collection.get("commit") else "stale"
    result_by_name: Dict[str, Dict[str, Any]] = {}
    for result in selected.get("results", []):
        result_by_name[result["fullName"]] = result

    states: List[Dict[str, Any]] = []
    for requirement_id in requirement_ids:
        linked_keys = [
            template["templateKey"]
            for template in source_templates
            if requirement_id in template.get("requirementIds", [])
        ]
        linked_set = set(linked_keys)
        cases: List[Dict[str, Any]] = []
        for test_case in test_cases:
            if test_case.get("binarySha256") != run_binary:
                continue
            template_key_value = test_case.get("templateKey")
            if template_key_value not in linked_set:
                continue
            result = result_by_name.get(test_case["fullName"])
            cases.append(
                {
                    "fullName": test_case["fullName"],
                    "templateKey": template_key_value,
                    "outcome": result["outcome"] if result is not None else "notrun",
                    "observedInXml": result is not None,
                    "durationSeconds": result.get("durationSeconds") if result is not None else None,
                }
            )
        base_state = _base_execution_state(cases)
        final_state = "stale" if base_state != "no_tests" and freshness != "current" else base_state
        states.append(
            {
                "requirementId": requirement_id,
                "executionState": final_state,
                "expectedCount": len(cases),
                "linkedTemplateKeys": linked_keys,
                "runId": run_id,
                "freshness": freshness,
                "cases": cases,
            }
        )
    return {
        "projection": {
            "status": "available",
            "selectedRunId": run_id,
            "selectionRule": rule,
            "freshness": freshness,
            "meaning": MEANING_NOTE,
        },
        "requirementStates": states,
    }


def compute_stats_tests(
    tests_section: Dict[str, Any],
    test_cases: Sequence[Dict[str, Any]],
    test_runs: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Derive ``stats.tests`` from the stored test-domain arrays.

    @satisfies TW-LLR-168
    """
    state_counts = {state: 0 for state in REQUIREMENT_STATES}
    for state in tests_section.get("requirementStates", []):
        name = state.get("executionState")
        if name in state_counts:
            state_counts[name] += 1
    runs = list(test_runs)
    accepted = sum(1 for run in runs if isinstance(run, dict) and run.get("accepted") is True)
    templates = tests_section.get("sourceTemplates", [])
    return {
        "collectionStatus": tests_section["collection"]["status"],
        "templates": len(templates),
        "annotatedTemplates": sum(1 for template in templates if template.get("verifies")),
        "unmappedTemplates": len(tests_section.get("unmappedTemplates", [])),
        "registeredInstances": len(test_cases),
        "mappedInstances": sum(1 for case in test_cases if case.get("templateKey") is not None),
        "runs": len(runs),
        "acceptedRuns": accepted,
        "rejectedRuns": len(runs) - accepted,
        "orphanVerificationLinks": len(tests_section.get("orphanVerificationLinks", [])),
        "requirementStates": state_counts,
        "issues": len(tests_section.get("issues", [])),
    }


def derive_orphan_links(
    source_templates: Sequence[Dict[str, Any]], requirement_ids: Iterable[str]
) -> List[Dict[str, Any]]:
    """Collect verification declarations whose requirement id is outside the snapshot.

    @satisfies TW-LLR-163
    """
    known = set(requirement_ids)
    links: List[Dict[str, Any]] = []
    for template in source_templates:
        for verify in template.get("verifies", []):
            rid = verify.get("requirementId")
            if rid not in known:
                links.append(
                    {
                        "requirementId": rid,
                        "templateKey": template["templateKey"],
                        "file": template["file"],
                        "line": verify["line"],
                    }
                )
    return links


def derive_unmapped_templates(source_templates: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """List source templates that carry no verification declaration.

    @satisfies TW-LLR-166
    """
    return [
        {"templateKey": template["templateKey"], "reason": "no_verifies_annotation"}
        for template in source_templates
        if not template.get("verifies")
    ]


# --------------------------------------------------------------------------- assemble
def assemble_test_domain(
    base_model: Dict[str, Any],
    scan: Dict[str, Any],
    run_inputs: Sequence[Dict[str, Any]],
    repo_key: str,
    commit: str,
    *,
    snapshot_id: Optional[str] = None,
    collected_at: str,
    scope: str = DEFAULT_SCOPE,
    primary_run_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Reconcile scanned templates, registered instances and imported runs.

    @satisfies TW-LLR-163
    @satisfies TW-LLR-166
    @satisfies TW-LLR-167

    ``run_inputs`` is a list of ``{"run": <canonical testRun>, "registry":
    <parse_gtest_list_tests result>}``.  Pure function: does not touch the disk.
    """
    requirement_ids = [requirement["id"] for requirement in base_model["requirements"]]
    requirement_set = set(requirement_ids)
    templates: List[Dict[str, Any]] = list(scan["templates"])
    source_files: List[Dict[str, Any]] = list(scan["sourceFiles"])
    issues: List[Dict[str, Any]] = list(scan["issues"])

    ordered_inputs = sorted(
        enumerate(run_inputs),
        key=lambda pair: (_run_sort_key(pair[1]["run"]), pair[0]),
    )
    runs: List[Dict[str, Any]] = [pair[1]["run"] for pair in ordered_inputs]

    # ---- runId uniqueness (all supplied runs, accepted or not)
    run_id_counts: Dict[str, int] = {}
    for run in runs:
        run_id_counts[run["runId"]] = run_id_counts.get(run["runId"], 0) + 1
    for run in runs:
        if run_id_counts[run["runId"]] > 1:
            issues.append(
                issue(
                    "TW-RUN-DUPLICATE-RUNID",
                    "error",
                    "runId is not unique in this model; a run id must never be reused",
                    runId=run["runId"],
                    occurrences=run_id_counts[run["runId"]],
                )
            )

    # ---- registered inventories per binary (accepted runs only)
    registry_by_binary: Dict[str, List[Dict[str, Any]]] = {}
    registry_reported_binaries: set = set()
    for indexed, pair in enumerate(ordered_inputs):
        run = pair[1]["run"]
        registry = pair[1].get("registry") or {"entries": [], "issues": []}
        if run.get("accepted") is not True:
            continue
        binary_sha = run["binding"]["binarySha256"]
        entries = registry.get("entries", [])
        signature = [
            (e.get("fullName"), e.get("suite"), e.get("name"), e.get("listComment"), e.get("valueParam")) for e in entries
        ]
        if binary_sha not in registry_by_binary:
            registry_by_binary[binary_sha] = entries
            registry_reported_binaries.add(binary_sha)
            for registry_issue in registry.get("issues", []):
                if isinstance(registry_issue, dict):
                    item = copy.deepcopy(registry_issue)
                    if isinstance(item.get("subject"), dict):
                        item["subject"].setdefault("binarySha256", binary_sha)
                    issues.append(item)
        else:
            reference = [
                (e.get("fullName"), e.get("suite"), e.get("name"), e.get("listComment"), e.get("valueParam"))
                for e in registry_by_binary[binary_sha]
            ]
            if signature != reference:
                issues.append(
                    issue(
                        "TW-GTEST-REGISTRY-INCONSISTENT",
                        "error",
                        "two accepted runs for the same binary supplied different --gtest_list_tests inventories; the first inventory is kept and this conflict is reported",
                        binarySha256=binary_sha,
                        runId=run["runId"],
                    )
                )

    # ---- registered instances -> source templates
    test_cases: List[Dict[str, Any]] = []
    for binary_sha in sorted(registry_by_binary):
        for entry in registry_by_binary[binary_sha]:
            candidates = match_template_to_registered(entry["fullName"], templates)
            if len(candidates) == 1:
                template = candidates[0]
                template_key_value: Optional[str] = template["templateKey"]
                registration: Optional[str] = template["registration"]
            else:
                template_key_value = None
                registration = None
                code = "TW-GTEST-TEMPLATE-AMBIGUOUS" if len(candidates) > 1 else "TW-GTEST-REGISTERED-WITHOUT-SOURCE"
                message = (
                    "registered test instance maps to more than one source template; no verification relation is assigned"
                    if len(candidates) > 1
                    else "registered test instance has no matching source template; no verification relation is assigned"
                )
                issues.append(
                    issue(
                        code,
                        "error",
                        message,
                        test=entry["fullName"],
                        binarySha256=binary_sha,
                        candidates=[c["templateKey"] for c in candidates],
                    )
                )
            test_cases.append(
                {
                    "binarySha256": binary_sha,
                    "fullName": entry["fullName"],
                    "suite": entry["suite"],
                    "name": entry["name"],
                    "valueParam": entry.get("valueParam"),
                    "templateKey": template_key_value,
                    "registration": registration,
                    "listComment": entry.get("listComment"),
                }
            )
    test_cases.sort(key=lambda case: (case["binarySha256"], case["fullName"]))

    if registry_by_binary:
        mapped_template_keys = {case["templateKey"] for case in test_cases if case["templateKey"] is not None}
        for template in templates:
            if template["templateKey"] not in mapped_template_keys:
                issues.append(
                    issue(
                        "TW-GTEST-SOURCE-WITHOUT-INSTANCE",
                        "warning",
                        "source template has no registered instance in the supplied exact-binary inventory; may be excluded by conditional compilation or unsupported by this scanner",
                        template=template["templateKey"],
                        file=template["file"],
                        line=template["line"],
                    )
                )

    # ---- XML results must be in the registered inventory of the same binary
    for run in runs:
        if run.get("accepted") is not True:
            continue
        binary_sha = run["binding"]["binarySha256"]
        registered_names = {entry["fullName"] for entry in registry_by_binary.get(binary_sha, [])}
        for result in run.get("results", []):
            if result["fullName"] not in registered_names:
                issues.append(
                    issue(
                        "TW-GTEST-RESULT-NOT-REGISTERED",
                        "error",
                        "XML result is not in the registered inventory of the exact binary; binary, inventory and report do not belong together",
                        runId=run["runId"],
                        test=result["fullName"],
                        outcome=result["outcome"],
                    )
                )

    # ---- verification declarations pointing outside the requirement snapshot
    orphan_links = derive_orphan_links(templates, requirement_ids)
    for link in orphan_links:
        issues.append(
            issue(
                "TW-TEST-VERIFIES-UNKNOWN-REQUIREMENT",
                "error",
                "@verifies points to an id absent from the current requirement snapshot; kept as an orphan verification link and never counted for any LLR",
                requirementId=link["requirementId"],
                templateKey=link["templateKey"],
                file=link["file"],
                line=link["line"],
            )
        )

    # ---- registered instances with no usable verification relation
    templates_by_key = {template["templateKey"]: template for template in templates}
    for case in test_cases:
        template = templates_by_key.get(case["templateKey"]) if case["templateKey"] is not None else None
        valid = template is not None and any(rid in requirement_set for rid in template.get("requirementIds", []))
        if not valid:
            subject: Dict[str, Any] = {"test": case["fullName"]}
            if template is not None:
                subject.update({"file": template["file"], "line": template["line"], "templateKey": template["templateKey"]})
            issues.append(
                issue(
                    "TW-TEST-UNMAPPED",
                    "warning",
                    "registered/executed test has no usable @verifies relation to a known LLR; kept as an unmapped test, not assumed to be verification evidence",
                    **subject,
                )
            )

    orphan_links_derived = orphan_links
    unmapped_templates = derive_unmapped_templates(templates)
    unresolved = not any(
        # collection is partial when any error-severity collection/reconciliation issue exists
        isinstance(item, dict) and item.get("severity") == "error"
        for item in issues
    )
    collection = {
        "status": "complete" if unresolved else "partial",
        "snapshotId": snapshot_id,
        "repoKey": repo_key,
        "commit": commit,
        "collectedAt": collected_at,
        "scope": scope,
        "verificationCases": "not_collected",
    }
    tests_section: Dict[str, Any] = {
        "collection": collection,
        "sourceFiles": source_files,
        "sourceTemplates": templates,
        "verificationCases": [],
        "unmappedTemplates": unmapped_templates,
        "orphanVerificationLinks": orphan_links_derived,
    }
    projection = compute_projection(requirement_ids, templates, test_cases, runs, collection, primary_run_id=primary_run_id)
    tests_section["projection"] = projection["projection"]
    tests_section["requirementStates"] = projection["requirementStates"]
    tests_section["issues"] = issues
    stats_tests = compute_stats_tests(tests_section, test_cases, runs)
    return {"tests": tests_section, "testCases": test_cases, "testRuns": runs, "statsTests": stats_tests}


# --------------------------------------------------------------------------- end-to-end build
def build_gtest_model(
    base_model: Dict[str, Any],
    workspace: Path | str,
    run_specs: Sequence[Dict[str, Any]],
    repo_key: str,
    commit: str,
    *,
    snapshot_id: Optional[str] = None,
    collected_at: Optional[str] = None,
    scope: str = DEFAULT_SCOPE,
    primary_run_id: Optional[str] = None,
    test_source_dirs: Optional[Sequence[str]] = None,
    generated_at: Optional[str] = None,
    demo: bool = False,
    excluded_dirs: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Build a test-augmented model from a verified base model and on-disk evidence.

    @satisfies TW-LLR-168
    @satisfies TW-LLR-169

    Fatal input problems raise :class:`ConfigError` / :class:`InputError`; per-run
    evidence problems stay structured in the returned model (``accepted=false``,
    issues) so callers can inspect them.
    """
    for key in ("tests", "testCases", "testRuns"):
        if key in base_model:
            raise ConfigError(f"base model already contains optional test-domain key {key!r}; pass a model built by `build`")
    if not isinstance(repo_key, str) or not repo_key.strip():
        raise ConfigError("--repo-key must be a non-empty string")
    if not isinstance(commit, str) or not HEX40_OR_64.fullmatch(commit):
        raise ConfigError("--commit must be a full lower-case Git object hash (40 or 64 hex)")
    effective_collected = collected_at if collected_at is not None else (generated_at or base_model.get("generatedAt"))
    if parse_utc_seconds(effective_collected) is None:
        raise ConfigError(f"--collected-at must be an ISO-8601 UTC timestamp ending in Z, got {effective_collected!r}")
    if generated_at is not None and parse_utc_seconds(generated_at) is None:
        raise ConfigError(f"invalid --generated-at {generated_at!r}; expected an ISO-8601 UTC timestamp ending in Z")
    workspace_path = Path(workspace).resolve()
    if not workspace_path.is_dir():
        raise ConfigError(f"workspace is not a directory: {workspace}")

    scan = scan_workspace_sources(workspace_path, repo_key, test_source_dirs, excluded_dirs=excluded_dirs)
    run_inputs: List[Dict[str, Any]] = []
    for index, spec in enumerate(run_specs):
        xml_bytes = read_bounded_bytes(spec["xml"], MAX_XML_BYTES, "GTest XML")
        manifest = load_manifest_file(spec["manifest"])
        registry_bytes = read_bounded_bytes(spec["registered"], MAX_REGISTRY_BYTES, "registered test list")
        try:
            registry_text = registry_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise InputError(f"registered test list {spec['registered']} is not valid UTF-8") from exc
        run = import_gtest_run(xml_bytes, manifest, collection_commit=commit, source_snapshot_id=snapshot_id)
        registry = parse_gtest_list_tests(registry_text)
        run_inputs.append({"run": run, "registry": registry, "index": index})

    assembled = assemble_test_domain(
        base_model,
        scan,
        run_inputs,
        repo_key,
        commit,
        snapshot_id=snapshot_id,
        collected_at=effective_collected,
        scope=scope,
        primary_run_id=primary_run_id,
    )

    model: Dict[str, Any] = {}
    had_demo = base_model.get("demo") is True
    for key, value in base_model.items():
        if key == "demo":
            continue
        if key == "stats":
            stats = dict(value)
            stats["tests"] = assembled["statsTests"]
            model[key] = stats
        else:
            model[key] = copy.deepcopy(value)
    if generated_at is not None:
        model["generatedAt"] = generated_at
    model["tests"] = assembled["tests"]
    model["testCases"] = assembled["testCases"]
    model["testRuns"] = assembled["testRuns"]
    if had_demo or demo:
        model["demo"] = True
    return model
