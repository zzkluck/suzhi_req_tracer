"""Command-line entry point for ``python3 -m traceweave_import``."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional, Sequence

from .errors import TraceWeaveImportError
from .scan import SCAN_SCHEMA_VERSION, scan_project


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise TraceWeaveImportError("INVALID_ARGUMENTS", message)


def build_parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="traceweave_import",
        description=(
            "Discover CMake targets and sources from a real CMake File API codemodel-v2 reply "
            "and emit traceweave.project-scan/v1 JSON. Fresh mode runs only a CMake configure "
            "(it executes the project's CMake code); it never builds, links or runs project code. "
            "--from-existing-reply / --no-configure read an existing reply without starting CMake."
        ),
    )
    parser.add_argument("--source", required=True, metavar="DIR", help="CMake project source directory (or its CMakeLists.txt)")
    parser.add_argument("--preset", metavar="NAME", help="configure preset from CMakePresets.json")
    parser.add_argument("--out", required=True, metavar="FILE", help="path of the project-scan JSON to write atomically")
    parser.add_argument("--build-dir", metavar="DIR", help="configure cache/File API directory (fresh) or existing reply directory (offline)")
    parser.add_argument("--generator", metavar="NAME", help="CMake generator, overrides the preset (for example Ninja)")
    parser.add_argument("--build-type", metavar="NAME", help="CMAKE_BUILD_TYPE, overrides the preset")
    parser.add_argument("-D", dest="defines", action="append", default=[], metavar="NAME=VALUE", help="CMake cache setting, overrides the preset; repeatable")
    parser.add_argument("--include-target", action="append", default=[], metavar="GLOB", help="force a matching target into production evidence (repeatable; exclude wins)")
    parser.add_argument("--exclude-target", action="append", default=[], metavar="GLOB", help="exclude a matching target from evidence (repeatable)")
    parser.add_argument("--config-name", metavar="NAME", help="required for a multi-configuration reply; selects the codemodel configuration explicitly")
    parser.add_argument("--cmake", metavar="EXE", help="CMake executable (default: $CMAKE or cmake on PATH); unused offline")
    parser.add_argument("--timeout", type=float, default=300.0, metavar="SECONDS", help="configure timeout (default 300)")
    parser.add_argument("--generated-at", metavar="UTC", help="override generatedAt for reproducible demo output")
    offline = parser.add_argument_group("offline mode (never starts CMake)")
    offline.add_argument("--from-existing-reply", metavar="DIR", help="read .cmake/api/v1/reply from this existing build directory without configuring")
    offline.add_argument("--no-configure", action="store_true", help="do not configure; read an existing reply from --build-dir")
    return parser


def write_json_atomic(out: str | Path, document: Any) -> None:
    """Write UTF-8 JSON via a same-directory temporary file + os.replace."""

    destination = Path(out).expanduser()
    if destination.exists() and destination.is_dir():
        raise TraceWeaveImportError("OUTPUT_NOT_FILE", "--out points to a directory")
    parent = destination.parent if str(destination.parent) else Path(".")
    temp_name: Optional[str] = None
    try:
        parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=str(parent), prefix=f".{destination.name}.", suffix=".tmp", delete=False
        ) as handle:
            temp_name = handle.name
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, destination)
        temp_name = None
    except OSError as exc:
        raise TraceWeaveImportError(
            "OUTPUT_WRITE_FAILED", "could not write the project scan output", {"reason": exc.strerror or str(exc)}
        ) from None
    finally:
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except OSError:
                pass


def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        document = scan_project(
            args.source,
            preset=args.preset,
            build_dir=args.build_dir,
            generator=args.generator,
            build_type=args.build_type,
            defines=args.defines,
            include_targets=args.include_target,
            exclude_targets=args.exclude_target,
            config_name=args.config_name,
            cmake=args.cmake,
            from_existing_reply=args.from_existing_reply,
            no_configure=args.no_configure,
            timeout=args.timeout,
            generated_at=args.generated_at,
        )
        if document.get("schemaVersion") != SCAN_SCHEMA_VERSION:
            raise TraceWeaveImportError("INTERNAL_ERROR", "assembled scan has an unexpected schema version")
        write_json_atomic(args.out, document)
    except TraceWeaveImportError as exc:
        sys.stderr.write(json.dumps(exc.to_dict(), ensure_ascii=False, sort_keys=True) + "\n")
        return 2
    except KeyboardInterrupt:
        sys.stderr.write(json.dumps({"error": {"code": "INTERRUPTED", "message": "interrupted", "details": {}}}) + "\n")
        return 130
    except Exception as exc:  # defensive CLI boundary: no traceback, no partial output
        if os.environ.get("TRACEWEAVE_IMPORT_DEBUG"):
            raise
        sys.stderr.write(
            json.dumps(
                {"error": {"code": "INTERNAL_ERROR", "message": f"{type(exc).__name__}: {exc}", "details": {}}},
                ensure_ascii=False,
                sort_keys=True,
            )
            + "\n"
        )
        return 1
    summary = document["summary"]
    sys.stdout.write(
        f"scan written: {args.out} — preset={document['cmake'].get('preset')!r} "
        f"targets included {summary['targetsIncluded']}/{summary['targetsTotal']}, "
        f"translation units {summary['translationUnits']}, headers {summary['headers']}, "
        f"excluded source files {summary['excluded']}\n"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
