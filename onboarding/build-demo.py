#!/usr/bin/env python3
"""Rebuild the published onboarding demo bundles from real project_import artifacts.

Usage (repo root):
    python3 onboarding/build-demo.py            # fails if a target dir already exists
    python3 onboarding/build-demo.py --clean    # rebuild only onboarding/build/demo/<known scenario>/

Inputs are read-only real artifacts produced by the CMake import workstream:
    project_import/build/demo/scan-adm-{core,ext-diag,with-tests}.json
    project_import/build/demo/evidence-adm-{core,ext-diag,with-tests}.traceweave.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ONBOARDING = Path(__file__).resolve().parent
ROOT = ONBOARDING.parent
if str(ONBOARDING) not in sys.path:
    sys.path.insert(0, str(ONBOARDING))

from tw_onboarding import GENERATOR_NAME, HANDOFF_SCHEMA, __version__  # noqa: E402
from tw_onboarding.cli import generate_bundle  # noqa: E402

DEMO_ROOT = ONBOARDING / "build" / "demo"
INPUT_ROOT = ROOT / "project_import" / "build" / "demo"
DECISIONS = ONBOARDING / "fixtures" / "adm-ext-diag-decisions.json"
STAMP = "2026-12-17T06:00:00Z"

SCENARIOS = (
    {
        "id": "adm-core",
        "label": "ADM · adm-core 配置（未提供人工处置）",
        "scan": "scan-adm-core.json",
        "evidence": "evidence-adm-core.traceweave.json",
        "decisions": None,
        "summary": "已匹配 10、DOORS 缺口 008/009、代码未知引用仅 099（待人工核实）；不导出候选。",
    },
    {
        "id": "adm-ext-diag",
        "label": "ADM · adm-ext-diag 配置（未提供人工处置）",
        "scan": "scan-adm-ext-diag.json",
        "evidence": "evidence-adm-ext-diag.traceweave.json",
        "decisions": None,
        "summary": "在 core 基础上新增未知引用 013；099 与 013 均为 unreviewed，candidate CSV 0 行。",
    },
    {
        "id": "adm-ext-diag-reviewed",
        "label": "ADM · adm-ext-diag 配置（人工评审：013=真新增候选，099=疑似笔误）",
        "scan": "scan-adm-ext-diag.json",
        "evidence": "evidence-adm-ext-diag.traceweave.json",
        "decisions": str(DECISIONS.relative_to(ROOT)),
        "summary": "显式评审决策后：仅 013 进入候选 CSV 一行（PROPOSED_NOT_APPROVED，正文留空）；099 疑似笔误不导出；008/009 缺口永不进入候选。",
    },
    {
        "id": "adm-with-tests",
        "label": "ADM · adm-with-tests 配置（测试源码被排除，未提供人工处置）",
        "scan": "scan-adm-with-tests.json",
        "evidence": "evidence-adm-with-tests.traceweave.json",
        "decisions": None,
        "summary": "测试源码被排除、不计证据；证据仍是 core 口径：唯一未知引用 099，013 不是 unknown，不导出候选。",
    },
)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write(path: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--clean", action="store_true", help="delete and rebuild only the known generated scenario directories under onboarding/build/demo/")
    parser.add_argument("--generated-at", default=STAMP, help=f"fixed UTC generation time (default {STAMP})")
    args = parser.parse_args(argv)

    missing = [name for name in {s["scan"] for s in SCENARIOS} | {s["evidence"] for s in SCENARIOS} if not (INPUT_ROOT / name).is_file()]
    if missing or not DECISIONS.is_file():
        print("error: real project_import artifacts are not available yet: " + ", ".join(sorted(missing)), file=sys.stderr)
        return 2
    DEMO_ROOT.mkdir(parents=True, exist_ok=True)
    demo_root_resolved = DEMO_ROOT.resolve()

    for scenario in SCENARIOS:
        out_dir = DEMO_ROOT / scenario["id"]
        if out_dir.exists() or out_dir.is_symlink():
            if not args.clean:
                print(f"error: target exists, refusing to overwrite: {out_dir} (use --clean to rebuild known demo dirs)", file=sys.stderr)
                return 2
            resolved = out_dir.resolve()
            if resolved.parent != demo_root_resolved or scenario["id"] not in {s["id"] for s in SCENARIOS}:
                print(f"error: refusing to remove unexpected path: {resolved}", file=sys.stderr)
                return 2
            shutil.rmtree(out_dir)

    entries = []
    for scenario in SCENARIOS:
        out_dir = DEMO_ROOT / scenario["id"]
        result = generate_bundle(
            scan_path=str(INPUT_ROOT / scenario["scan"]),
            evidence_path=str(INPUT_ROOT / scenario["evidence"]),
            out_path=str(out_dir),
            decisions_path=str(ROOT / scenario["decisions"]) if scenario["decisions"] else None,
            generated_at=args.generated_at,
        )
        handoff_bytes = (out_dir / "doors-handoff.json").read_bytes()
        entries.append(
            {
                "id": scenario["id"],
                "label": scenario["label"],
                "summary": scenario["summary"],
                "handoff": f"{scenario['id']}/doors-handoff.json",
                "candidateCsv": f"{scenario['id']}/candidate-requirements.csv",
                "intakeInstructions": f"{scenario['id']}/doors-intake-instructions.md",
                "reviewChecklist": f"{scenario['id']}/handoff-review-checklist.md",
                "reviewDecisions": scenario["decisions"],
                "counts": result["counts"],
                "handoffSha256": _sha256(handoff_bytes),
                "candidateCsvSha256": result["files"]["candidate-requirements.csv"]["sha256"],
            }
        )
    index = {
        "schema": "traceweave.doors-handoff-index/v1",
        "generatedAt": args.generated_at,
        "generator": {"name": GENERATOR_NAME, "version": __version__},
        "handoffSchema": HANDOFF_SCHEMA,
        "note": "每份 doors-handoff.json 只对应一个编译配置；旗舰 UI 切换 preset 时加载对应场景文件。adm-ext-diag-reviewed 是显式人工评审决策后的演示，不代表默认自动导出。",
        "scenarios": entries,
    }
    _atomic_write(DEMO_ROOT / "index.json", (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    for e in entries:
        c = e["counts"]
        print(f"OK {e['id']}: matched={c['matchedRequirements']} gaps={c['doorsGaps']} unknown={c['unknownReferences']} candidates={c['candidateRows']} handoffSha256={e['handoffSha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
