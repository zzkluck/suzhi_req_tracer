"""Command line interface for the three-level TraceWeave hierarchy backend."""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional

from . import TOOL_NAME, __version__
from .csvio import sha256_hex
from .export import export_links_csv
from .io_utils import IoError, atomic_write_bytes, atomic_write_text, read_json_file
from .model import (
    HierarchyBuildError,
    dump_json,
    build_extended_model,
    verify_against_recorded_base_sha,
    verify_model,
)
from .related import RelatedError, related_code, related_requirement


def _print_err(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)


def cmd_build(args: argparse.Namespace) -> int:
    """
    @satisfies TW-LLR-064
    @satisfies TW-LLR-066
    """
    try:
        extended = build_extended_model(args.top, args.high, args.base_model, args.links)
    except HierarchyBuildError as exc:
        _print_err(str(exc))
        print("build failed; no output was written", file=sys.stderr)
        return 1
    # The platform's simplified import may legitimately supply only some of
    # TOP/HLR/LLR; build must still validate all structural invariants.
    problems = verify_model(extended, allow_partial=True)
    if problems:
        _print_err("internal verification failed; refusing to write output")
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 4
    text = dump_json(extended)
    data = text.encode("utf-8")
    try:
        atomic_write_bytes(args.out, data)
        if args.overlay_out:
            overlay_data = dump_json(extended["hierarchy"]).encode("utf-8")
            atomic_write_bytes(args.overlay_out, overlay_data)
    except IoError as exc:
        _print_err(str(exc))
        return 1
    h = extended["hierarchy"]
    s = h["stats"]
    print(
        f"BUILT {args.out} bytes={len(data)} sha256={sha256_hex(data)}\n"
        f"levels: top={s['top']} high={s['high']} low={s['low']} total={s['requirements']}\n"
        f"links: valid={s['links']} topToHigh={s['topToHigh']} highToLow={s['highToLow']} "
        f"rawRows={s['rawLinkRows']} unresolved={s['unresolvedLinks']} reversed={s['reversedLinks']}\n"
        f"traceGaps: {s['traceGaps']}  diagnostics: {s['issues']} "
        f"(error={sum(1 for i in h['issues'] if i['severity'] == 'error')}, "
        f"warning={sum(1 for i in h['issues'] if i['severity'] == 'warning')})"
    )
    for issue in h["issues"]:
        print(f"  {issue['severity'].upper()} {issue['code']} line {issue['line']}: {issue['message']}")
    for gap in h["traceGaps"]:
        print(f"  GAP {gap['requirementId']} ({gap['level']}) missing {gap['missing']}: {gap['reason']}")
    if args.overlay_out:
        print(f"OVERLAY {args.overlay_out}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    """
    @satisfies TW-LLR-064
    """
    try:
        model, _ = read_json_file(args.model, "extended model")
    except IoError as exc:
        _print_err(str(exc))
        return 2
    base = None
    extra_error: Optional[str] = None
    if args.base_model:
        try:
            base, _ = read_json_file(args.base_model, "base model")
        except IoError as exc:
            _print_err(str(exc))
            return 2
    errors = verify_model(model, base=base)
    if args.base_model and isinstance(model, dict):
        sha_problem = verify_against_recorded_base_sha(model, args.base_model)
        if sha_problem:
            errors.append(sha_problem)
    valid = not errors
    hierarchy = model.get("hierarchy") if isinstance(model, dict) else None
    stats = hierarchy.get("stats") if isinstance(hierarchy, dict) else None
    if args.json:
        print(
            json.dumps(
                {
                    "valid": valid,
                    "model": args.model,
                    "hierarchySchema": hierarchy.get("schemaVersion") if isinstance(hierarchy, dict) else None,
                    "stats": stats,
                    "errors": errors,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(("VALID" if valid else "INVALID") + f": {args.model}")
        if isinstance(stats, dict):
            print(
                f"requirements={stats.get('requirements')} links={stats.get('links')} "
                f"traceGaps={stats.get('traceGaps')} issues={stats.get('issues')}"
            )
        for problem in errors:
            print(f"  ERROR {problem}")
    return 0 if valid else 1


def cmd_related(args: argparse.Namespace) -> int:
    try:
        model, _ = read_json_file(args.model, "extended model")
    except IoError as exc:
        _print_err(str(exc))
        return 2
    try:
        if args.id is not None:
            if args.file is not None or args.symbol is not None or args.line is not None:
                raise RelatedError("bad-selector", "--id cannot be combined with --file/--symbol/--line")
            result = related_requirement(model, args.id)
        elif args.file is not None:
            if (args.symbol is None) == (args.line is None):
                raise RelatedError("bad-selector", "--file requires exactly one of --symbol or --line")
            if args.symbol is not None:
                result = related_code(model, args.file, symbol=args.symbol)
            else:
                result = related_code(model, args.file, line=args.line)
        else:
            raise RelatedError("bad-selector", "supply --id ID, or --file FILE with --symbol or --line")
    except RelatedError as exc:
        _print_err(f"[{exc.code}] {exc}")
        if args.json_errors:
            print(json.dumps({"error": {"code": exc.code, "message": str(exc)}}, ensure_ascii=False))
        return 1
    text = dump_json(result)
    if args.out:
        try:
            atomic_write_text(args.out, text)
        except IoError as exc:
            _print_err(str(exc))
            return 1
        print(
            f"WROTE {args.out} status={result['status']} counts={json.dumps(result['counts'], ensure_ascii=False)}"
        )
    else:
        sys.stdout.write(text)
    return 0


def cmd_export_csv(args: argparse.Namespace) -> int:
    try:
        model, _ = read_json_file(args.model, "extended model")
    except IoError as exc:
        _print_err(str(exc))
        return 2
    if not isinstance(model, dict) or not isinstance(model.get("hierarchy"), dict):
        _print_err("model has no hierarchy overlay")
        return 1
    problems = verify_model(model)
    if problems:
        _print_err("model failed verification; refusing to export")
        return 1
    try:
        data = export_links_csv(model)
        atomic_write_bytes(args.out, data)
    except (KeyError, TypeError) as exc:
        _print_err(f"cannot render export: {exc}")
        return 1
    except IoError as exc:
        _print_err(str(exc))
        return 1
    print(f"EXPORTED {args.out} rows={len(model['hierarchy']['links'])} bytes={len(data)} sha256={sha256_hex(data)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=TOOL_NAME,
        description="SSY TraceWeave three-level (TOP -> HLR -> LLR) requirement hierarchy importer and query tool",
    )
    parser.add_argument("--version", action="version", version=f"{TOOL_NAME} {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("build", help="validate inputs and build the extended model (atomic, fail closed)")
    p.add_argument("--top", required=True, help="TOP snapshot doors-csv-v1 (.doors.csv)")
    p.add_argument("--high", required=True, help="HLR snapshot doors-csv-v1 (.doors.csv)")
    p.add_argument("--base-model", required=True, help="frozen base traceweave/v1 JSON providing LLR nodes and code data")
    p.add_argument("--links", required=True, help="DOORS trace-link export doors-trace-links-v1 CSV")
    p.add_argument("--out", required=True, help="extended trace-model JSON output")
    p.add_argument("--overlay-out", help="optional path to also write the hierarchy overlay alone")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("verify", help="verify hierarchy IDs, links, index, gaps, issues and statistics")
    p.add_argument("--model", required=True, help="extended trace-model JSON")
    p.add_argument("--base-model", help="optional original base model; proves every top-level field outside hierarchy is unchanged and matches the recorded sha256")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("related", help="find all related requirements and code from any requirement, code symbol or code line")
    p.add_argument("--model", required=True, help="extended trace-model JSON")
    p.add_argument("--id", help="requirement ID from TOP/HLR/LLR")
    p.add_argument("--file", help="code file key as stored in codeContents, e.g. src/adm_alert.c")
    p.add_argument("--symbol", help="exact annotated symbol in --file")
    p.add_argument("--line", type=int, help="1-based source line inside an annotation's [commentStartLine, endLine]")
    p.add_argument("--out", help="write result JSON atomically to this path instead of stdout")
    p.add_argument("--json-errors", action="store_true", help="also print a machine-readable error object on stdout")
    p.set_defaults(func=cmd_related)

    p = sub.add_parser("export-csv", help="export normalized inter-level links as a spreadsheet-friendly CSV")
    p.add_argument("--model", required=True)
    p.add_argument("--out", required=True, help="output BOM+CRLF CSV path")
    p.set_defaults(func=cmd_export_csv)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
