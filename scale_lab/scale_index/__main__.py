"""CLI for the scale index prototype: build | serve | benchmark | info."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .db import IndexBuilder, IndexError_, ScaleIndex

_LAB_DIR = Path(__file__).resolve().parent.parent
_BUILD = _LAB_DIR / "build"


def _cmd_build(args: argparse.Namespace) -> int:
    source = Path(args.source).resolve()
    out = Path(args.out).resolve() if args.out else _BUILD / "scale-index.sqlite3"
    force = {"auto": "auto", "trigram": "trigram", "like": "like"}[args.tokenizer]
    try:
        manifest = IndexBuilder(source, out, force_tokenizer=force).build()
    except (IndexError_, OSError, ValueError) as exc:
        print(f"build failed: {exc}", file=sys.stderr)
        return 1
    print(f"built {manifest['dbPath']} ({manifest['dbBytes']} bytes) in {manifest['buildSeconds']}s")
    print(f"tokenizer={manifest['tokenizer']} sqlite={manifest['sqliteVersion']} source_sha256={manifest['sourceSha256']}")
    print("counts=" + json.dumps(manifest["counts"], ensure_ascii=False))
    print(f"manifest={out.with_name('index-manifest.json')}")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    from .server import serve

    db = Path(args.db).resolve() if args.db else _BUILD / "scale-index.sqlite3"
    source = Path(args.source).resolve() if args.source else _BUILD / "trace-model.extended.json"
    static_dir = str(Path(args.static_dir).resolve()) if args.static_dir else str(_LAB_DIR / "prototype")
    try:
        serve(str(db), str(source) if source.is_file() or args.source else None, args.host, args.port, static_dir, verbose=args.verbose)
    except (IndexError_, OSError) as exc:
        print(f"serve failed: {exc}", file=sys.stderr)
        return 1
    return 0


def _cmd_benchmark(args: argparse.Namespace) -> int:
    from .benchmark import run_benchmark

    db = Path(args.db).resolve() if args.db else _BUILD / "scale-index.sqlite3"
    source = Path(args.source).resolve() if args.source else _BUILD / "trace-model.extended.json"
    out = Path(args.out).resolve() if args.out else _BUILD / "benchmark-report.json"
    source_base = Path(args.source_base).resolve() if args.source_base else source.with_name("trace-model.json")
    try:
        report = run_benchmark(db, source, out, iterations=args.iterations, skip_baseline=args.skip_baseline,
                               source_base=source_base if source_base.is_file() else None)
    except (IndexError_, OSError, RuntimeError) as exc:
        print(f"benchmark failed: {exc}", file=sys.stderr)
        return 1
    for name, block in report["search"].items():
        s = block["latencyMs"]
        print(f"search {name:26s} n={s['n']:4d} p50={s['p50']:.3f}ms p95={s['p95']:.3f}ms p99={s['p99']:.3f}ms hits={block['hits']['min']}..{block['hits']['max']}")
    print("graph:")
    for name, block in report["graph"].items():
        s = block["latencyMs"]
        extra = " ".join(f"{k}={block[k]}" for k in ("total", "returned", "truncated") if k in block)
        print(f"  {name:26s} p50={s['p50']:.3f}ms p95={s['p95']:.3f}ms {extra}")
    print(f"indexProcessPeakRssMB={report.get('indexProcessPeakRssMB')} -> {out}")
    return 0


def _cmd_info(args: argparse.Namespace) -> int:
    db = Path(args.db).resolve() if args.db else _BUILD / "scale-index.sqlite3"
    index = ScaleIndex(db)
    try:
        print(json.dumps(index.info(), ensure_ascii=False, indent=2))
        print(f"sqlite={__import__('sqlite3').sqlite_version}")
    finally:
        index.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m scale_lab.scale_index", description="TraceWeave stdlib scale index prototype")
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build read-only SQLite index from canonical extended JSON")
    b.add_argument("--source", default=str(_BUILD / "trace-model.extended.json"))
    b.add_argument("--out", default=str(_BUILD / "scale-index.sqlite3"))
    b.add_argument("--tokenizer", choices=["auto", "trigram", "like"], default="auto")
    b.set_defaults(func=_cmd_build)
    s = sub.add_parser("serve", help="serve local read-only API + optional prototype static UI")
    s.add_argument("--db", default=None)
    s.add_argument("--source", default=None)
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--static-dir", default=None)
    s.add_argument("--verbose", action="store_true")
    s.set_defaults(func=_cmd_serve)
    m = sub.add_parser("benchmark", help="measure build/index/query/graph/baseline numbers")
    m.add_argument("--db", default=None)
    m.add_argument("--source", default=None)
    m.add_argument("--source-base", default=None)
    m.add_argument("--out", default=None)
    m.add_argument("--iterations", type=int, default=200)
    m.add_argument("--skip-baseline", action="store_true")
    m.set_defaults(func=_cmd_benchmark)
    i = sub.add_parser("info", help="print index metadata and counts")
    i.add_argument("--db", default=None)
    i.set_defaults(func=_cmd_info)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
