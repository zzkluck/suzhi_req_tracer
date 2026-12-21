"""Measured benchmarks for the stdlib scale index prototype.

Run via CLI:

    python3 -m scale_lab.scale_index benchmark --db scale_lab/build/scale-index.sqlite3 \
        --source scale_lab/build/trace-model.extended.json --out scale_lab/build/benchmark-report.json

Every number in the report is observed on this machine at run time.  Nothing is
estimated or filled in by hand.  The full-JSON baseline runs in separate
subprocesses so its parse time and peak RSS are not mixed with the index process.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from .db import ScaleIndex, sha256_file


def _rss_mb() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes; Linux reports kilobytes.
    return round(r / (1024 * 1024) if sys.platform == "darwin" else r / 1024, 2)


def _stats(values_ms: list[float]) -> dict[str, float]:
    xs = sorted(values_ms)
    if not xs:
        return {}

    def pct(p: float) -> float:
        # nearest-rank; robust for small n and matches common latency dashboards
        k = max(1, min(len(xs), int((p / 100.0) * len(xs) + 0.9999999)))
        return xs[k - 1]

    return {
        "n": len(xs),
        "min": round(xs[0], 4),
        "p50": round(pct(50), 4),
        "p95": round(pct(95), 4),
        "p99": round(pct(99), 4),
        "mean": round(statistics.fmean(xs), 4),
        "max": round(xs[-1], 4),
    }


def _timed(fn: Callable[[], Any], iterations: int, warmup: int = 3) -> tuple[list[float], Any]:
    for _ in range(warmup):
        fn()
    times: list[float] = []
    result = None
    for _ in range(iterations):
        t0 = time.perf_counter_ns()
        result = fn()
        times.append((time.perf_counter_ns() - t0) / 1e6)
    return times, result


def _machine() -> dict[str, Any]:
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", ""),
        "python": sys.version.split()[0],
        "pythonImplementation": platform.python_implementation(),
        "sqlite": __import__("sqlite3").sqlite_version,
        "cpuCount": os.cpu_count(),
    }


# ---- workload definitions (shared by index & in-memory baseline) --------------
SEARCH_WORKLOADS: dict[str, dict[str, Any]] = {
    "id_exact": {
        "queries": ["SSY-LLR-0121", "SSY-HLR-0007", "SSY-TOP-0001", "SSY-LLR-3241", "SSY-TOP-0596"],
        "kwargs": {},
    },
    "id_prefix": {
        "queries": ["SSY-LLR-12", "SSY-HLR-07", "SSY-TOP-00", "SSY-LLR-33"],
        "kwargs": {},
    },
    "zh_keyword_2char": {
        "queries": ["校验", "周期", "超时", "阈值", "边界"],
        "kwargs": {},
    },
    "zh_keyword_3plus": {
        "queries": ["看门狗", "交叉校验", "新鲜度", "低通滤波"],
        "kwargs": {},
    },
    "mixed_alnum_zh": {
        "queries": ["CRC 校验", "16 位", "CRC"],
        "kwargs": {},
    },
    "code_symbol": {
        "queries": ["adm_scale_01234", "adm_scale_05000", "adm_scale_orphan_001"],
        "kwargs": {},
    },
    "code_file": {
        "queries": ["adm_042.c", "src/scale/adm_096.c"],
        "kwargs": {},
    },
    "no_result": {
        "queries": ["量子纠缠XYZ不存在", "zz_no_such_token_9981"],
        "kwargs": {},
    },
    "browse_filtered_llr_gap": {
        "queries": [""],
        "kwargs": {"levels": "LLR", "status": "gap", "page_size": 50},
    },
}


def run_search_workload(index: ScaleIndex, queries: list[str], kwargs: dict[str, Any], iterations: int) -> dict[str, Any]:
    times: list[float] = []
    hit_counts: list[int] = []
    first_items: list[Any] = []
    # warm each query once
    for q in queries:
        index.search(q, **kwargs)
    for i in range(iterations):
        q = queries[i % len(queries)]
        t0 = time.perf_counter_ns()
        res = index.search(q, **kwargs)
        times.append((time.perf_counter_ns() - t0) / 1e6)
        hit_counts.append(res["total"])
        if i < len(queries):
            first = res["items"][0] if res["items"] else None
            first_items.append(
                None if first is None else {"query": q, "type": first.get("type"), "id": first.get("id") or first.get("symbol"), "total": res["total"]}
            )
    return {
        "queries": queries,
        "kwargs": kwargs,
        "iterations": iterations,
        "latencyMs": _stats(times),
        "hits": {"min": min(hit_counts), "max": max(hit_counts), "byQuery": {q: c for q, c in zip(queries, hit_counts[: len(queries)])}},
        "firstResultPerQuery": first_items,
    }


def _worker(source: str, mode: str) -> dict[str, Any]:
    """Subprocess entry for full-JSON baselines (keeps its RSS separate)."""
    if mode in ("json-load", "json-materialize", "json-query"):
        t0 = time.perf_counter_ns()
        with open(source, "rb") as fh:
            raw = fh.read()
        t_read = (time.perf_counter_ns() - t0) / 1e6
        t1 = time.perf_counter_ns()
        data = json.loads(raw)
        t_parse = (time.perf_counter_ns() - t1) / 1e6
        # The base-only file has no hierarchy overlay; measuring its load still
        # gives a useful "base payload" baseline, with an empty edge set.
        h = data.get("hierarchy") or {"requirements": data.get("requirements", []), "links": []}
        out: dict[str, Any] = {
            "mode": mode, "sourceBytes": len(raw), "readMs": round(t_read, 4), "parseMs": round(t_parse, 4),
            "loadTotalMs": round(t_read + t_parse, 4), "peakRssMB": _rss_mb(),
            "requirementsInHierarchy": len(h["requirements"]), "links": len(h.get("links", [])),
        }
        if mode in ("json-materialize", "json-query"):
            t2 = time.perf_counter_ns()
            by_id = {r["id"]: r for r in h["requirements"]}
            adjacency: dict[str, list[str]] = {rid: [] for rid in by_id}
            reverse: dict[str, list[str]] = {rid: [] for rid in by_id}
            for e in h["links"]:
                adjacency[e["upstreamId"]].append(e["downstreamId"])
                reverse[e["downstreamId"]].append(e["upstreamId"])
            materialize_ms = (time.perf_counter_ns() - t2) / 1e6
            out["materializeMs"] = round(materialize_ms, 4)
            out["fullLoadMaterializeMs"] = round(t_read + t_parse + materialize_ms, 4)
            out["peakRssMB"] = _rss_mb()
        if mode == "json-query":
            reqs = h["requirements"]

            def scan(q: str):
                return [r for r in reqs if q in r["title"] or q in r["text"] or q in r["id"]]

            query_work: dict[str, Any] = {}
            for name in ("id_exact", "zh_keyword_2char", "zh_keyword_3plus", "mixed_alnum_zh", "no_result"):
                queries = SEARCH_WORKLOADS[name]["queries"]
                for q in queries:
                    scan(q)
                times: list[float] = []
                hits: list[int] = []
                for i in range(300):
                    q = queries[i % len(queries)]
                    a = time.perf_counter_ns()
                    res = scan(q)
                    times.append((time.perf_counter_ns() - a) / 1e6)
                    hits.append(len(res))
                query_work[name] = {
                    "queries": queries, "iterations": 300, "latencyMs": _stats(times),
                    "hits": {"min": min(hits), "max": max(hits), "byQuery": {q: c for q, c in zip(queries, hits[: len(queries)])}},
                    "semantics": "single substring in title OR text OR id (in-memory Python list scan)",
                }
            out["linearScan"] = query_work
            out["peakRssMB"] = _rss_mb()
        return out
    raise SystemExit(f"unknown worker mode: {mode}")


def _run_worker(source: str, mode: str) -> dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, "-m", "scale_lab.scale_index.benchmark", "_worker", "--source", source, "--mode", mode],
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"baseline worker {mode} failed ({proc.returncode}): {proc.stderr[-2000:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def run_benchmark(
    db: str | os.PathLike[str],
    source: str | os.PathLike[str],
    out: str | os.PathLike[str],
    *,
    iterations: int = 200,
    skip_baseline: bool = False,
    source_base: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    db_path = Path(db).resolve()
    source_path = Path(source).resolve()
    out_path = Path(out).resolve()
    manifest_path = db_path.with_name("index-manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else None
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    idx = ScaleIndex(db_path, source_path=source_path)
    report: dict[str, Any] = {
        "reportSchema": "scale_lab.benchmark/v1",
        "startedAtUtc": started,
        "machine": _machine(),
        "inputs": {
            "dbPath": str(db_path), "sourcePath": str(source_path),
            "sourceSha256": sha256_file(source_path), "sourceBytes": source_path.stat().st_size,
            "indexMetaSourceSha256": idx.meta.get("source_sha256"),
            "indexMatchesSourceSha": idx.meta.get("source_sha256") == sha256_file(source_path),
            "indexSchema": idx.meta.get("schema_version"),
            "tokenizer": idx.tokenizer,
        },
        "build": manifest,
        "protocol": {
            "iterationsPerSearchWorkload": iterations,
            "timing": "time.perf_counter_ns around one Index.search() call on a hot read-only immutable connection; warmup calls excluded",
            "percentile": "nearest-rank; p50/p95/p99 from sorted observed samples",
            "honesty": "本机、合成夹具、原型实测；内网低端终端、真实数据分布、浏览器主线程需另测。不是认证或 SLA。",
        },
    }
    # ---- search workloads ----------------------------------------------------
    report["search"] = {}
    for name, spec in SEARCH_WORKLOADS.items():
        report["search"][name] = run_search_workload(idx, spec["queries"], spec["kwargs"], iterations)

    # ---- facets / detail / cold connection ------------------------------------
    times, facets = _timed(lambda: idx.facets(""), max(50, iterations // 2))
    report["facetsColdQueryEmpty"] = {"latencyMs": _stats(times), "facets": facets}
    times, _ = _timed(lambda: idx.facets("校验"), max(50, iterations // 2))
    report["facetsColdQueryKeyword"] = {"latencyMs": _stats(times), "query": "校验"}
    times, detail = _timed(lambda: idx.get_requirement("SSY-LLR-0121"), max(50, iterations // 2))
    report["detail"] = {"latencyMs": _stats(times), "id": "SSY-LLR-0121", "counts": detail["counts"]}
    idx.close()

    # New connection + first query = what a cold API request pays after process start.
    cold_times: list[float] = []
    for _ in range(30):
        t0 = time.perf_counter_ns()
        j = ScaleIndex(db_path)
        j.search("看门狗", levels="LLR")
        cold_times.append((time.perf_counter_ns() - t0) / 1e6)
        j.close()
    t0 = time.perf_counter_ns()
    j = ScaleIndex(db_path)
    open_only_ms = (time.perf_counter_ns() - t0) / 1e6
    j.close()
    report["coldConnection"] = {"openAndFirstQueryMs": _stats(cold_times), "openOnlyMs": round(open_only_ms, 4), "repeats": 30}

    # ---- graph operations: high fan-out, counts, bounded paths ----------------
    idx = ScaleIndex(db_path, source_path=source_path)
    graph: dict[str, Any] = {}

    def graph_op(name: str, fn: Callable[[], Any], iters: int = 80, summarise: Callable[[Any], dict[str, Any]] | None = None) -> None:
        t, res = _timed(fn, iters, warmup=3)
        entry: dict[str, Any] = {"latencyMs": _stats(t), "iterations": iters}
        if summarise:
            entry.update(summarise(res))
        graph[name] = entry

    graph_op("hubDownstreamPage0", lambda: idx.neighbors("SSY-HLR-0007", "downstream", 0, 25),
             summarise=lambda r: {"total": r["total"], "returned": len(r["items"]), "hasMore": r["hasMore"], "focusId": r["focusId"]})
    graph_op("hubDownstreamLastPage", lambda: idx.neighbors("SSY-HLR-0007", "downstream", 13, 25),
             summarise=lambda r: {"total": r["total"], "returned": len(r["items"]), "hasMore": r["hasMore"]})
    graph_op("hubUpstreamPage0", lambda: idx.neighbors("SSY-HLR-0007", "upstream", 0, 25),
             summarise=lambda r: {"total": r["total"], "returned": len(r["items"]), "hasMore": r["hasMore"]})
    graph_op("publicTopDownstreamPage0", lambda: idx.neighbors("SSY-TOP-0001", "downstream", 0, 25),
             summarise=lambda r: {"total": r["total"], "returned": len(r["items"]), "hasMore": r["hasMore"]})
    graph_op("topDescendantCount", lambda: idx.reach_counts("SSY-TOP-0001", "downstream"),
             summarise=lambda r: {"total": r["total"], "byLevel": r["byLevel"]})
    graph_op("hubDescendantCount", lambda: idx.reach_counts("SSY-HLR-0007", "downstream"),
             summarise=lambda r: {"total": r["total"], "byLevel": r["byLevel"]})
    graph_op("llr121AncestorCount", lambda: idx.reach_counts("SSY-LLR-0121", "upstream"),
             summarise=lambda r: {"total": r["total"], "byLevel": r["byLevel"]})
    # First path call has to prepare DP ways for all nodes; record it before warm iterations.
    fresh = ScaleIndex(db_path)
    t0 = time.perf_counter_ns()
    p_first = fresh.paths("SSY-LLR-0121", "up", 10)
    first_path_ms = (time.perf_counter_ns() - t0) / 1e6
    fresh.close()
    graph_op("pathsUpLLR0121", lambda: idx.paths("SSY-LLR-0121", "up", 10),
             summarise=lambda r: {"total": r["total"], "upTotal": r["upTotal"], "downTotal": r["downTotal"],
                                  "throughTotal": r["throughTotal"], "returned": r["returned"], "truncated": r["truncated"]})
    graph["pathsUpLLR0121"]["firstCallMs"] = round(first_path_ms, 4)
    graph_op("pathsDownHubHLR0007", lambda: idx.paths("SSY-HLR-0007", "down", 10),
             summarise=lambda r: {"total": r["total"], "throughTotal": r["throughTotal"], "returned": r["returned"], "truncated": r["truncated"]})
    graph_op("pathsUpSamplePaths", lambda: idx.paths("SSY-LLR-0121", "up", 10), iters=10,
             summarise=lambda r: {"samplePaths": [p["ids"] for p in r["paths"][:3]]})
    graph_op("pathsDownPublicTop", lambda: idx.paths("SSY-TOP-0001", "down", 10),
             summarise=lambda r: {"total": r["total"], "returned": r["returned"], "truncated": r["truncated"], "budgetHit": r["budgetHit"]})
    graph_op("codeLocationsLLR0121", lambda: idx.code_locations("SSY-LLR-0121"),
             summarise=lambda r: {"total": r["total"], "returned": len(r["items"])})
    report["graph"] = graph
    report["indexProcessPeakRssMB"] = _rss_mb()
    idx.close()

    # ---- baselines in isolated subprocesses -----------------------------------
    if not skip_baseline:
        baseline: dict[str, Any] = {"method": "separate Python subprocess per run; same machine; sequential runs"}
        for mode in ("json-load", "json-materialize", "json-query"):
            runs = [_run_worker(str(source_path), mode) for _ in range(3 if mode == "json-query" else 5)]
            summary: dict[str, Any] = {
                "runs": len(runs),
                "loadTotalMs": _stats([r["loadTotalMs"] for r in runs]),
                "readMs": _stats([r["readMs"] for r in runs]),
                "parseMs": _stats([r["parseMs"] for r in runs]),
                "peakRssMB": max(r["peakRssMB"] for r in runs),
                "process": "subprocess peak RSS (ru_maxrss) incl. Python runtime",
            }
            if "materializeMs" in runs[0]:
                summary["materializeMs"] = _stats([r["materializeMs"] for r in runs])
                summary["fullLoadMaterializeMs"] = _stats([r["fullLoadMaterializeMs"] for r in runs])
            if "linearScan" in runs[0]:
                summary["linearScan"] = runs[0]["linearScan"]
                summary["linearScanPeakRssMB"] = max(r["peakRssMB"] for r in runs)
            baseline[mode] = summary
        if source_base is not None and Path(source_base).is_file():
            runs = [_run_worker(str(Path(source_base).resolve()), "json-materialize") for _ in range(5)]
            baseline["baseOnlyJsonMaterialize"] = {
                "source": str(Path(source_base).resolve()),
                "loadTotalMs": _stats([r["loadTotalMs"] for r in runs]),
                "materializeMs": _stats([r["materializeMs"] for r in runs]),
                "fullLoadMaterializeMs": _stats([r["fullLoadMaterializeMs"] for r in runs]),
                "peakRssMB": max(r["peakRssMB"] for r in runs),
            }
        report["baseline"] = baseline
    report["finishedAtUtc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark scale index (or run internal baseline worker).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run", help="run benchmark against a built index")
    p.add_argument("--db", required=True)
    p.add_argument("--source", required=True)
    p.add_argument("--source-base", default=None)
    p.add_argument("--out", required=True)
    p.add_argument("--iterations", type=int, default=200)
    p.add_argument("--skip-baseline", action="store_true")
    w = sub.add_parser("_worker", help="internal full-JSON baseline worker")
    w.add_argument("--source", required=True)
    w.add_argument("--mode", required=True)
    args = parser.parse_args(argv)
    if args.cmd == "_worker":
        print(json.dumps(_worker(args.source, args.mode), ensure_ascii=False))
        return 0
    report = run_benchmark(args.db, args.source, args.out, iterations=args.iterations,
                           skip_baseline=args.skip_baseline, source_base=args.source_base)
    for name, block in report["search"].items():
        s = block["latencyMs"]
        print(f"search {name:26s} n={s['n']:4d} p50={s['p50']:.3f}ms p95={s['p95']:.3f}ms p99={s['p99']:.3f}ms hits={block['hits']['min']}..{block['hits']['max']}")
    print("graph:")
    for name, block in report["graph"].items():
        s = block["latencyMs"]
        print(f"  {name:26s} p50={s['p50']:.3f}ms p95={s['p95']:.3f}ms " + " ".join(f"{k}={block[k]}" for k in ("total", "returned", "truncated") if k in block))
    print(f"indexProcessPeakRssMB={report.get('indexProcessPeakRssMB')} write={args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(["run", *sys.argv[1:]] if len(sys.argv) > 1 and sys.argv[1] not in ("run", "_worker") else None))
