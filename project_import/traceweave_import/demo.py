"""Regenerate the real ADM CMake synthetic-demo artifacts.

Run from the repository root:

    PYTHONPATH=project_import python3 -m traceweave_import.demo

The script performs three real CMake configures (adm-core, adm-ext-diag,
adm-with-tests), builds three real frozen-engine evidence models from the
included scope only, writes the frontend aggregate and verification logs, and
removes the configure cache directories afterwards.  Raw File API replies are
kept under ``project_import/verification/file-api-raw`` as local audit evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .cli import write_json_atomic
from .errors import TraceWeaveImportError
from .evidence import build_evidence
from .scan import scan_project

DEMO_PRESETS = ("adm-core", "adm-ext-diag", "adm-with-tests")
DEMO_GENERATED_AT = "2026-11-18T00:00:00Z"
ONBOARDING_SCHEMA_VERSION = "traceweave.onboarding-demo/v1"
SYNTHETIC_NOTICE = "SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件"
SYNTHETIC_NOTICE_EN = "SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / for tool demonstration only, not real avionics software"
DEMO_DISPLAY_NAME = "ADM 大气数据监控器 · CMake 合成演示"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rel(path: Path, root: Path) -> str:
    return os.path.relpath(str(path), str(root)).replace(os.sep, "/")


def _engine_verify(engine_dir: Path, model_path: Path) -> Dict[str, Any]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(engine_dir)
    completed = subprocess.run(
        [sys.executable, "-m", "traceweave_engine", "verify", "--model", str(model_path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )
    if completed.returncode != 0:
        raise TraceWeaveImportError(
            "ENGINE_VERIFY_FAILED",
            "frozen traceweave_engine verify rejected an evidence model",
            {"model": model_path.name, "exitCode": completed.returncode, "stdout": completed.stdout[-2000:], "stderr": completed.stderr[-2000:]},
        )
    return {"exitCode": 0, "stdout": completed.stdout.strip(), "stderr": completed.stderr.strip()}


def _evidence_summary(model: Dict[str, Any]) -> Dict[str, Any]:
    stats = model.get("stats", {})
    return {
        "schemaVersion": model.get("schemaVersion"),
        "demo": model.get("demo") is True,
        "generatedAt": model.get("generatedAt"),
        "projectName": (model.get("project") or {}).get("name"),
        **stats,
    }


def run_demo(repo_root: Optional[Path] = None, *, keep_cache: bool = False, echo: bool = True) -> Dict[str, Any]:
    repo = (repo_root or Path(__file__).resolve().parents[2]).resolve()
    importer_dir = repo / "project_import"
    demo_dir = importer_dir / "build" / "demo"
    verification_dir = importer_dir / "verification"
    cache_root = importer_dir / "build" / "cmake-work"
    raw_root = verification_dir / "file-api-raw"
    source_root = repo / "examples" / "cmake-adm"
    engine_dir = repo / "engine"
    demo_dir.mkdir(parents=True, exist_ok=True)
    verification_dir.mkdir(parents=True, exist_ok=True)
    log_lines: List[str] = []

    def log(message: str = "") -> None:
        log_lines.append(message)
        if echo:
            print(message, flush=True)

    log("TraceWeave CMake project import — real synthetic-demo run")
    log(f"generatedAt (fixed for reproducible artifacts): {DEMO_GENERATED_AT}")
    log(f"source root (repo-relative): {_rel(source_root, repo)}")
    log(f"engine (repo-relative, read-only): {_rel(engine_dir, repo)}")
    log("")
    if cache_root.exists():
        shutil.rmtree(cache_root)
    if raw_root.exists():
        shutil.rmtree(raw_root)
    raw_root.mkdir(parents=True, exist_ok=True)

    results: List[Dict[str, Any]] = []
    summary: Dict[str, Any] = {
        "schemaVersion": "traceweave.import-demo-summary/v1",
        "generatedAt": DEMO_GENERATED_AT,
        "syntheticDemo": True,
        "notice": SYNTHETIC_NOTICE,
        "sourceRoot": _rel(source_root, repo),
        "presets": {},
        "files": {},
    }
    try:
        for preset in DEMO_PRESETS:
            build_dir = cache_root / preset
            scan_path = demo_dir / f"scan-{preset}.json"
            evidence_path = demo_dir / f"evidence-{preset}.traceweave.json"
            log(f"=== preset {preset} ===")
            log(
                "scan: real CMake configure + File API codemodel-v2 query "
                f"(equivalent CLI: PYTHONPATH=project_import python3 -m traceweave_import --source {_rel(source_root, repo)} "
                f"--preset {preset} --build-dir {_rel(build_dir, repo)} --out {_rel(scan_path, repo)} --generated-at {DEMO_GENERATED_AT})"
            )
            scan_context: Dict[str, Any] = {}
            scan = scan_project(
                source_root,
                preset=preset,
                build_dir=build_dir,
                generated_at=DEMO_GENERATED_AT,
                _context_sink=scan_context,
            )
            write_json_atomic(scan_path, scan)
            # Preserve the raw local File API reply (contains machine paths;
            # audit-only verification evidence, never the UI scan contract).
            shutil.copytree(scan_context["replyDir"], raw_root / preset)
            s = scan["summary"]
            log(
                f"scan summary: targets {s['targetsIncluded']}/{s['targetsTotal']} included; "
                f"translationUnits={s['translationUnits']} headers={s['headers']} generated={s['generated']} "
                f"excluded={s['excluded']} uniqueSourceFiles={s['uniqueSourceFiles']} "
                f"includedSourceFiles={s['includedSourceFiles']} llrIdsObserved={s['llrIdsObserved']} "
                f"annotationsObserved={s['annotationsObserved']}"
            )
            log(
                f"cmake: version={scan['cmake']['version']} generator={scan['cmake']['generator']} "
                f"preset={scan['cmake']['preset']} buildType={scan['cmake']['buildType']} system={scan['cmake']['system']}"
            )
            log(f"config defines: {', '.join(scan['config']['defines']) or '(none)'}; compiler={scan['config']['compiler']}")
            log("included sources: " + ", ".join(item["file"] for item in scan["includedSources"]))
            log("excluded sources: " + (", ".join(f"{item['file']} ({item['reason']})" for item in scan["excludedSources"]) or "(none)"))
            for target in scan["targets"]:
                log(f"target {target['name']}: type={target['type']} scope={target['scope']} included={str(target['included']).lower()} reason={target['reason']} artifacts={target['artifacts']}")
            if scan["warnings"]:
                log("warnings: " + "; ".join(scan["warnings"]))
            log(
                "evidence: isolated staging of only included human files + requirements; "
                f"PYTHONPATH=engine python3 -m traceweave_engine build --workspace <stage> --config engine/demo/adm.traceweave.json "
                f"--demo --generated-at {DEMO_GENERATED_AT} --out {_rel(evidence_path, repo)}"
            )
            evidence_context: Dict[str, Any] = {}
            model = build_evidence(
                scan,
                source=source_root,
                out=evidence_path,
                engine_dir=engine_dir,
                generated_at=DEMO_GENERATED_AT,
                _context_sink=evidence_context,
            )
            verify = _engine_verify(engine_dir, evidence_path)
            stats = model.get("stats", {})
            log("staged files: " + ", ".join(evidence_context["stagedIncludedFiles"]))
            log("staged requirement inputs: " + ", ".join(evidence_context["stagedRequirementsFiles"]))
            log("evidence stats: " + json.dumps(stats, ensure_ascii=False, sort_keys=True))
            log(
                "orphans: " + ", ".join(str(item) for item in ([o.get("requirementId") for o in model.get("orphans", []) if isinstance(o, dict)] or []))
                + "; gaps: " + ", ".join(str(item) for item in ([g.get("requirementId") for g in model.get("gaps", []) if isinstance(g, dict)] or []))
            )
            log("engine verify: exit " + str(verify["exitCode"]) + ((" — " + (verify["stdout"] or verify["stderr"]).splitlines()[0]) if (verify["stdout"] or verify["stderr"]) else ""))
            log("")
            results.append(
                {
                    "preset": preset,
                    "scan": scan,
                    "model": model,
                    "stats": stats,
                    "scanPath": scan_path,
                    "evidencePath": evidence_path,
                    "scanSha256": _sha256_file(scan_path),
                    "evidenceSha256": _sha256_file(evidence_path),
                    "evidenceSummary": _evidence_summary(model),
                }
            )

        for item in results:
            preset = item["preset"]
            scan = item["scan"]
            meta = next(entry for entry in scan["presets"] if entry["name"] == preset)
            summary["presets"][preset] = {
                "displayName": meta["displayName"],
                "description": meta["description"],
                "generator": scan["cmake"]["generator"],
                "buildType": scan["cmake"]["buildType"],
                "defines": meta["defines"],
                "summary": scan["summary"],
                "stats": item["stats"],
                "scanSha256": item["scanSha256"],
                "evidenceSha256": item["evidenceSha256"],
            }
            summary["files"][_rel(item["scanPath"], repo)] = {"role": "project-scan", "preset": preset, "sha256": item["scanSha256"], "bytes": item["scanPath"].stat().st_size}
            summary["files"][_rel(item["evidencePath"], repo)] = {"role": "evidence-model", "preset": preset, "sha256": item["evidenceSha256"], "bytes": item["evidencePath"].stat().st_size}

        aggregate_presets: List[Dict[str, Any]] = []
        for item in results:
            preset = item["preset"]
            scan = item["scan"]
            model = item["model"]
            meta = next(entry for entry in scan["presets"] if entry["name"] == preset)
            cache = meta.get("cacheVariables", {})
            aggregate_presets.append(
                {
                    "name": preset,
                    "displayName": meta["displayName"],
                    "description": meta["description"],
                    "generator": scan["cmake"]["generator"],
                    "buildType": scan["cmake"]["buildType"],
                    "defines": meta["defines"],
                    "definesDetail": [
                        {"name": key, "value": value}
                        for key, value in cache.items()
                        if not key.startswith("CMAKE_")
                    ],
                    "cacheVariables": cache,
                    "scanPath": _rel(item["scanPath"], repo),
                    "evidencePath": _rel(item["evidencePath"], repo),
                    "scanSha256": item["scanSha256"],
                    "evidenceSha256": item["evidenceSha256"],
                    "scan": scan,
                    "evidenceSummary": item["evidenceSummary"],
                    "stats": item["stats"],
                    "summary": scan["summary"],
                }
            )

        aggregate: Dict[str, Any] = {
            "schemaVersion": ONBOARDING_SCHEMA_VERSION,
            "generatedAt": DEMO_GENERATED_AT,
            "syntheticDemo": True,
            "notice": SYNTHETIC_NOTICE,
            "project": {
                "name": results[0]["scan"]["project"]["name"],
                "displayName": DEMO_DISPLAY_NAME,
                "description": results[0]["scan"]["project"]["description"],
                "sourceDir": ".",
            },
            "sourceRoot": _rel(source_root, repo),
            "scanSchemaVersion": results[0]["scan"]["schemaVersion"],
            "evidenceSchemaVersion": results[0]["model"]["schemaVersion"],
            "presetNames": [item["preset"] for item in results],
            "presets": aggregate_presets,
            "files": [entry for entry in summary["files"].keys()],
        }
        aggregate_path = demo_dir / "onboarding-demo.json"
        write_json_atomic(aggregate_path, aggregate)
        summary["files"][_rel(aggregate_path, repo)] = {
            "role": "onboarding-demo-aggregate",
            "sha256": _sha256_file(aggregate_path),
            "bytes": aggregate_path.stat().st_size,
        }
        log("=== aggregate ===")
        log(f"onboarding aggregate: {_rel(aggregate_path, repo)}")
        log("sha256:")
        for rel_path, info in summary["files"].items():
            log(f"  {info['sha256']}  {rel_path}  ({info['bytes']} bytes)")
        log("")
        log("raw local File API replies (audit evidence, contains machine paths): project_import/verification/file-api-raw/<preset>/")
        log("configure cache directories were removed after reading the replies." if not keep_cache else f"configure cache kept at {_rel(cache_root, repo)} (not for delivery).")
        write_json_atomic(verification_dir / "demo-summary.json", summary)
        return {"aggregate": aggregate, "results": results, "summary": summary, "log": "\n".join(log_lines) + "\n"}
    finally:
        # Verification logs are written even if a later preset fails.
        try:
            (verification_dir / "demo-run.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
        except OSError:
            pass
        if not keep_cache and cache_root.exists():
            shutil.rmtree(cache_root, ignore_errors=True)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Regenerate TraceWeave's real CMake synthetic-demo scan/evidence artifacts.")
    parser.add_argument("--keep-cache", action="store_true", help="keep project_import/build/cmake-work configure caches for local debugging")
    args = parser.parse_args(argv)
    try:
        run_demo(keep_cache=args.keep_cache)
    except TraceWeaveImportError as exc:
        sys.stderr.write(json.dumps(exc.to_dict(), ensure_ascii=False, sort_keys=True) + "\n")
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
