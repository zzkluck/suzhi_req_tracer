"""CLI commands for the optional Google Test traceability domain."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List

from ..errors import TraceWeaveError
from ..modelio import load_model, write_model_json, write_text_atomic
from ..verify import verify_model
from .common import parse_utc_seconds
from .domain import DEFAULT_SCOPE, build_gtest_model
from .report import build_gtest_markdown, gtest_has_domain


def _print_problems(problems: List[str]) -> None:
    for problem in problems:
        print(f"ERROR: {problem}", file=sys.stderr)


def _domain_error_count(model: Dict[str, Any]) -> int:
    """Count error-severity issues across the test domain and its runs.

    @satisfies TW-LLR-168
    """
    count = sum(1 for item in model["tests"]["issues"] if item.get("severity") == "error")
    for run in model["testRuns"]:
        count += sum(1 for item in run.get("issues", []) if item.get("severity") == "error")
    return count


def command_import_gtest(args: argparse.Namespace) -> int:
    """Run ``import-gtest``: verify the base model, add the explicit test domain and write JSON.

    @satisfies TW-LLR-168
    @satisfies TW-LLR-169
    """
    workspace = Path(args.workspace)
    if not workspace.exists():
        raise TraceWeaveError(f"workspace does not exist: {workspace}")
    if not workspace.is_dir():
        raise TraceWeaveError(f"workspace is not a directory: {workspace}")
    base_model = load_model(args.model)
    base_errors = verify_model(base_model)
    if base_errors:
        _print_problems(base_errors)
        print(
            f"FAILED: base model {args.model} is not a consistent traceweave/v1 model ({len(base_errors)} problem(s))",
            file=sys.stderr,
        )
        return 1
    if not args.run:
        raise TraceWeaveError("at least one --run XML MANIFEST REGISTERED triple is required")
    if args.generated_at is not None and parse_utc_seconds(args.generated_at) is None:
        raise TraceWeaveError(
            f"invalid --generated-at {args.generated_at!r}; expected an ISO-8601 UTC timestamp such as 2026-11-18T00:00:00Z"
        )
    run_specs = [{"xml": xml, "manifest": manifest, "registered": registered} for (xml, manifest, registered) in args.run]
    model = build_gtest_model(
        base_model,
        workspace,
        run_specs,
        args.repo_key,
        args.commit,
        snapshot_id=args.snapshot_id,
        collected_at=args.collected_at,
        scope=args.scope if args.scope is not None else DEFAULT_SCOPE,
        primary_run_id=args.primary_run,
        test_source_dirs=args.test_source_dir,
        generated_at=args.generated_at,
        demo=bool(args.demo),
    )
    problems = verify_model(model)
    if problems:
        raise TraceWeaveError(
            "internal consistency check failed for the freshly built test-augmented model: " + "; ".join(problems)
        )
    output = Path(args.out)
    write_model_json(output, model)
    st = model["stats"]["tests"]
    state_text = ", ".join(f"{key}={value}" for key, value in st["requirementStates"].items() if value)
    print(
        f"Built traceweave/v1 + GTest test domain for {model['project']['name']}: "
        f"{st['templates']} template(s), {st['registeredInstances']} registered instance(s), "
        f"{st['acceptedRuns']} accepted / {st['rejectedRuns']} rejected run(s), "
        f"{st['issues']} test-domain issue(s), requirement execution states: {state_text or 'none'}."
    )
    print(f"Wrote {output}")
    print(
        "Note: test execution states describe GTest run facts only; they are not verification sufficiency, approval or certification."
    )
    error_count = _domain_error_count(model)
    if error_count:
        print(
            f"WARNING: the model contains {error_count} error-severity test-domain issue(s); see tests.issues and testRuns[].issues"
        )
        return 1
    return 0


def command_report_gtest(args: argparse.Namespace) -> int:
    """Run ``report-gtest``: write Markdown only for a verified model carrying the test domain.

    @satisfies TW-LLR-169
    """
    model = load_model(args.model)
    problems = verify_model(model)
    if problems:
        _print_problems(problems)
        print(
            f"FAILED: {args.model} is not a consistent traceweave/v1 model ({len(problems)} problem(s))",
            file=sys.stderr,
        )
        return 1
    if not gtest_has_domain(model):
        raise TraceWeaveError(f"{args.model} has no tests/testCases/testRuns domain to report")
    text = build_gtest_markdown(model)
    target = Path(args.out)
    write_text_atomic(target, text, encoding="utf-8")
    print(f"Wrote GTest traceability report ({len(model['tests']['requirementStates'])} requirement rows) to {target}")
    return 0


def register_gtest_commands(subparsers: Any) -> None:
    """Attach ``import-gtest`` and ``report-gtest`` to the main CLI parser.

    @satisfies TW-LLR-168
    @satisfies TW-LLR-169
    """
    gtest = subparsers.add_parser(
        "import-gtest",
        help="augment a verified traceweave/v1 model with the optional Google Test domain (scan, strict XML import, reconciliation)",
        description=(
            "Scan GTest test sources for @verifies doc-comment annotations, strictly import the given GTest XML reports "
            "with their CI run manifests and --gtest_list_tests inventories, reconcile templates/instances/runs, and write "
            "a traceweave/v1 model with optional tests/testCases/testRuns and stats.tests keys. v1 implementation statistics "
            "are never modified. Exit 0 when no error-severity test-domain issue exists, 1 when the written model contains "
            "error-level test-domain issues, 2 on fatal input/argument errors."
        ),
    )
    gtest.add_argument("--workspace", required=True, metavar="DIR", help="project workspace directory (read-only) containing test sources")
    gtest.add_argument("--model", required=True, metavar="FILE", help="base traceweave/v1 JSON model built by `build` (must not already contain test-domain keys)")
    gtest.add_argument("--out", required=True, metavar="FILE", help="path of the test-augmented canonical JSON model to write")
    gtest.add_argument("--repo-key", required=True, metavar="KEY", help="repository/project key bound into template identities and testRun bindings")
    gtest.add_argument("--commit", required=True, metavar="HEX", help="full lower-case 40- or 64-hex commit the test sources/collection belong to")
    gtest.add_argument(
        "--run",
        action="append",
        nargs=3,
        metavar=("XML", "MANIFEST", "REGISTERED"),
        help="repeatable run triple: GTest XML report, CI run manifest JSON, and --gtest_list_tests output for that exact binary",
    )
    gtest.add_argument(
        "--test-source-dir",
        action="append",
        metavar="DIR",
        default=None,
        help="workspace-relative directory to scan for GTest sources (repeatable; default: whole workspace)",
    )
    gtest.add_argument("--snapshot-id", default=None, metavar="ID", help="optional identifier for this test evidence snapshot")
    gtest.add_argument("--collected-at", default=None, metavar="UTC", help="ISO-8601 UTC collection timestamp (default: base generatedAt / --generated-at)")
    gtest.add_argument("--scope", default=None, metavar="TEXT", help="human description of the collected test scope")
    gtest.add_argument("--primary-run", default=None, metavar="RUN_ID", help="explicit accepted runId used for tests.requirementStates (default: latest startedAt among accepted runs)")
    gtest.add_argument("--generated-at", default=None, metavar="UTC", help="override generatedAt in the output model (ISO-8601 UTC ...Z)")
    gtest.add_argument("--demo", action="store_true", help="explicitly mark the output as synthetic demo data with \"demo\": true")
    gtest.set_defaults(func=command_import_gtest)

    report = subparsers.add_parser(
        "report-gtest",
        help="write a short Markdown summary of the optional Google Test domain of a verified model",
    )
    report.add_argument("--model", required=True, metavar="FILE", help="verified traceweave/v1 model carrying tests/testCases/testRuns")
    report.add_argument("--out", required=True, metavar="FILE", help="Markdown report path to write")
    report.set_defaults(func=command_report_gtest)
