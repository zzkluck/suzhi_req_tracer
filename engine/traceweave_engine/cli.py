"""Command line interface for the SSY TraceWeave offline engine.

Run either ``python3 -m traceweave_engine --help`` or
``python3 -m traceweave_engine.cli --help`` from the engine directory (or put the
engine directory on ``PYTHONPATH``).  No third-party packages are used.
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from . import SCHEMA_VERSION, TOOL_NAME, __version__
from .builder import build_model
from .config import EngineConfig, load_config, with_overrides
from .errors import ModelError, TraceWeaveError
from .exporters import build_audit_html, build_trace_csv
from .modelio import load_model, write_model_json, write_text_atomic
from .verify import verify_model

_GENERATED_AT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")


def _resolve_generated_at(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    if not _GENERATED_AT_RE.match(value):
        raise TraceWeaveError(
            f"invalid --generated-at {value!r}; expected an ISO-8601 UTC timestamp such as 2026-11-18T00:00:00Z"
        )
    try:
        datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise TraceWeaveError(f"invalid --generated-at {value!r}: {exc}") from exc
    return value


def _print_model_errors(errors: List[str]) -> None:
    for problem in errors:
        print(f"ERROR: {problem}", file=sys.stderr)


def _load_verified(path: str) -> "tuple[Optional[dict], int]":
    """Load and verify; print diagnostics and return (model_or_None, exit_code)."""
    model = load_model(path)
    errors = verify_model(model)
    if errors:
        _print_model_errors(errors)
        print(f"FAILED: {path} is not a consistent {SCHEMA_VERSION} model ({len(errors)} problem(s))", file=sys.stderr)
        return None, 1
    return model, 0


def command_build(args: argparse.Namespace) -> int:
    workspace = Path(args.workspace)
    if not workspace.exists():
        raise TraceWeaveError(f"workspace does not exist: {workspace}")
    if not workspace.is_dir():
        raise TraceWeaveError(f"workspace is not a directory: {workspace}")
    workspace = workspace.resolve()
    config_path = Path(args.config) if args.config else None
    config: EngineConfig = load_config(workspace, config_path)
    config = with_overrides(
        config,
        name=args.name,
        description=args.description,
        baseline=args.baseline,
        id_pattern=args.id_pattern,
    )
    generated_at = _resolve_generated_at(args.generated_at)
    model = build_model(workspace, config, generated_at=generated_at, demo=bool(args.demo))
    # Never emit a model that our own verifier would reject: fail loudly instead.
    problems = verify_model(model)
    if problems:
        raise TraceWeaveError("internal consistency check failed for the freshly built model: " + "; ".join(problems))
    output = Path(args.out)
    write_model_json(output, model)
    stats = model["stats"]
    print(
        f"Built {SCHEMA_VERSION} model for {model['project']['name']}: "
        f"{stats['requirements']} requirements, {stats['covered']} covered ({stats['coveragePct']}%), "
        f"{stats['gaps']} gap(s), {stats['validLocations']} valid location(s), "
        f"{stats['orphanReferences']} orphan reference(s), {stats['issues']} issue(s)."
    )
    print(f"Wrote {output}")
    print("Note: coverage is annotation coverage only; it is not verification or certification.")
    return 0


def command_verify(args: argparse.Namespace) -> int:
    model = load_model(args.model)
    errors = verify_model(model)
    if errors:
        _print_model_errors(errors)
        print(f"FAILED: {args.model} is not a consistent {SCHEMA_VERSION} model ({len(errors)} problem(s))", file=sys.stderr)
        return 1
    stats = model["stats"]
    test_note = ""
    if "tests" in model:
        test_stats = stats.get("tests", {})
        test_note = (
            f" Test domain: {test_stats.get('templates', 0)} templates, {test_stats.get('registeredInstances', 0)} registered instances, "
            f"{test_stats.get('acceptedRuns', 0)} accepted / {test_stats.get('rejectedRuns', 0)} rejected runs."
        )
    print(
        f"OK: {args.model} is a consistent {SCHEMA_VERSION} model "
        f"({stats['requirements']} requirements, {stats['covered']} covered, {stats['gaps']} gaps, "
        f"{stats['validLocations']} valid locations, {stats['orphanReferences']} orphan references, "
        f"{stats['issues']} issues).{test_note}"
    )
    return 0


def command_export_csv(args: argparse.Namespace) -> int:
    model, code = _load_verified(args.model)
    if model is None:
        return code
    if args.include_tests and "tests" not in model:
        raise TraceWeaveError("--include-tests requires a model carrying the optional tests/testCases/testRuns domain")
    text = build_trace_csv(model, include_tests=bool(args.include_tests))
    target = Path(args.out)
    # UTF-8 with BOM makes Chinese titles open cleanly in spreadsheet programs,
    # while remaining valid UTF-8 for the csv module and command-line tools.
    write_text_atomic(target, text, encoding="utf-8-sig")
    print(f"Wrote traceability matrix ({len(model['requirements'])} requirement rows) to {target}")
    return 0


def command_export_html(args: argparse.Namespace) -> int:
    model, code = _load_verified(args.model)
    if model is None:
        return code
    if args.include_tests and "tests" not in model:
        raise TraceWeaveError("--include-tests requires a model carrying the optional tests/testCases/testRuns domain")
    text = build_audit_html(model, include_tests=bool(args.include_tests))
    target = Path(args.out)
    write_text_atomic(target, text, encoding="utf-8")
    print(f"Wrote self-contained audit summary to {target}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="traceweave",
        description=(
            "SSY TraceWeave (溯织) offline requirements-to-code traceability engine. "
            "Pure Python standard library; reads DOORS CSV snapshots read-only and never uses the network."
        ),
    )
    parser.add_argument("--version", action="version", version=f"{TOOL_NAME} {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    build = subparsers.add_parser(
        "build",
        help="scan a workspace and write a canonical traceweave/v1 JSON model",
        description=(
            "Scan *.doors.csv snapshots, requirements/**/*.md documents and C/C++ sources under WORKSPACE, "
            "then write the canonical traceweave/v1 JSON model."
        ),
    )
    build.add_argument("--workspace", required=True, metavar="DIR", help="project workspace directory to scan (read-only)")
    build.add_argument("--out", required=True, metavar="FILE", help="path of the canonical JSON model to write")
    build.add_argument(
        "--config",
        metavar="FILE",
        help="optional JSON config (defaults to <workspace>/traceweave.json when that file exists)",
    )
    build.add_argument("--name", default=None, help="project.name (overrides config / workspace basename)")
    build.add_argument("--description", default=None, help="project.description (overrides config)")
    build.add_argument("--baseline", default=None, help="project.baseline (overrides config)")
    build.add_argument("--id-pattern", default=None, metavar="REGEX", help="requirement ID token regex (overrides config idPattern)")
    build.add_argument("--demo", action="store_true", help="explicitly mark the output as synthetic demo data with \"demo\": true")
    build.add_argument("--generated-at", default=None, metavar="UTC", help="override generatedAt (ISO-8601 UTC, e.g. 2026-11-18T00:00:00Z) for reproducible builds")
    build.set_defaults(func=command_build)

    verify = subparsers.add_parser("verify", help="check schema, statistics and reference consistency of a model")
    verify.add_argument("--model", required=True, metavar="FILE", help="traceweave/v1 JSON model to check")
    verify.set_defaults(func=command_verify)

    csv_cmd = subparsers.add_parser(
        "export-csv",
        help="export a bidirectional traceability matrix (one row per requirement, multiple locations kept on that row)",
    )
    csv_cmd.add_argument("--model", required=True, metavar="FILE", help="verified traceweave/v1 JSON model")
    csv_cmd.add_argument("--out", required=True, metavar="FILE", help="CSV file to write (UTF-8 with BOM, RFC 4180)")
    csv_cmd.add_argument(
        "--include-tests",
        action="store_true",
        help="append optional test-execution columns (requires a model with tests/testCases/testRuns); default output is unchanged",
    )
    csv_cmd.set_defaults(func=command_export_csv)

    html_cmd = subparsers.add_parser("export-html", help="export a self-contained, offline audit summary HTML")
    html_cmd.add_argument("--model", required=True, metavar="FILE", help="verified traceweave/v1 JSON model")
    html_cmd.add_argument("--out", required=True, metavar="FILE", help="HTML file to write")
    html_cmd.add_argument(
        "--include-tests",
        action="store_true",
        help="append a separate test-execution section (requires a model with tests/testCases/testRuns); default output is unchanged",
    )
    html_cmd.set_defaults(func=command_export_html)

    # Optional extra generator (registered lazily so the core commands have no dependency on it).
    try:
        from .catalog import register_catalog_command

        register_catalog_command(subparsers)
    except ImportError:  # pragma: no cover - only while the optional generator is absent
        pass

    # Optional Google Test traceability domain (optional top-level tests/testCases/testRuns).
    from .gtest.cli import register_gtest_commands

    register_gtest_commands(subparsers)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except TraceWeaveError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return int(getattr(exc, "exit_code", 2))
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (ValueError, OverflowError, RecursionError) as exc:
        # E.g. an oversized integer or non-finite value reaching a writer: never leak a traceback.
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except BrokenPipeError:  # pragma: no cover - pipes closed by the caller
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
