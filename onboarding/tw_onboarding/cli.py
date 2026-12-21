"""Command-line entry point and atomic bundle writer for tw-onboarding."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from typing import Any, Dict, List, Optional

from . import CANDIDATE_STATUS, GENERATOR_LABEL, HANDOFF_SCHEMA, __version__
from .core import build_handoff, validate_generated_at
from .errors import OnboardingError
from .inputs import (
    MAX_DECISIONS_BYTES,
    MAX_EVIDENCE_BYTES,
    MAX_SCAN_BYTES,
    normalize_evidence,
    normalize_scan,
    parse_decisions,
    read_regular_file,
    strict_json_bytes,
)
from .render import candidate_csv_bytes, render_checklist, render_intake_instructions

HANDOFF_JSON_NAME = "doors-handoff.json"
CANDIDATE_CSV_NAME = "candidate-requirements.csv"
INTAKE_MD_NAME = "doors-intake-instructions.md"
CHECKLIST_MD_NAME = "handoff-review-checklist.md"
OUTPUT_NAMES = (HANDOFF_JSON_NAME, CANDIDATE_CSV_NAME, INTAKE_MD_NAME, CHECKLIST_MD_NAME)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_bundle_atomically(out_path: str, files: Dict[str, bytes]) -> None:
    """Create ``out_path`` as a fresh directory; never overwrite anything."""
    if not isinstance(out_path, str) or not out_path or "\x00" in out_path:
        raise OnboardingError("E_OUTPUT_PATH", "--out must be a non-empty directory path")
    out_abs = os.path.abspath(out_path)
    if os.path.lexists(out_abs):
        raise OnboardingError("E_OUTPUT_EXISTS", f"--out already exists and will not be overwritten: {out_path!r}")
    parent = os.path.dirname(out_abs) or os.curdir
    tmp: Optional[str] = None
    try:
        os.makedirs(parent, exist_ok=True)
        tmp = tempfile.mkdtemp(prefix=".tw-onboarding-tmp-", dir=parent)
        for name in OUTPUT_NAMES:
            data = files[name]
            target = os.path.join(tmp, name)
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
        if os.path.lexists(out_abs):
            raise OnboardingError("E_OUTPUT_EXISTS", f"--out appeared while generating and will not be overwritten: {out_path!r}")
        os.rename(tmp, out_abs)
        tmp = None
    except OnboardingError:
        raise
    except OSError as exc:
        raise OnboardingError("E_OUTPUT_WRITE", f"cannot write output bundle: {exc.strerror or exc}") from None
    finally:
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)


def generate_bundle(
    *,
    scan_path: str,
    evidence_path: str,
    out_path: str,
    decisions_path: Optional[str] = None,
    generated_at: Optional[str] = None,
    include_unannotated_sources: bool = False,
) -> Dict[str, Any]:
    """Validate inputs, classify, render all four files and publish them atomically."""
    stamp = validate_generated_at(generated_at)

    # Check the destination early (fail fast) and again right before rename.
    if not isinstance(out_path, str) or not out_path or "\x00" in out_path:
        raise OnboardingError("E_OUTPUT_PATH", "--out must be a non-empty directory path")
    if os.path.lexists(os.path.abspath(out_path)):
        raise OnboardingError("E_OUTPUT_EXISTS", f"--out already exists and will not be overwritten: {out_path!r}")

    scan_raw = read_regular_file(scan_path, "scan", MAX_SCAN_BYTES)
    scan_root = strict_json_bytes(scan_raw, "scan")
    scan = normalize_scan(scan_root, scan_raw)

    evidence_raw = read_regular_file(evidence_path, "evidence model", MAX_EVIDENCE_BYTES)
    evidence_root = strict_json_bytes(evidence_raw, "evidence model")
    evidence = normalize_evidence(evidence_root, evidence_raw, os.path.basename(evidence_path))

    decisions = None
    decisions_sha: Optional[str] = None
    if decisions_path is not None:
        decisions_raw = read_regular_file(decisions_path, "review decisions", MAX_DECISIONS_BYTES)
        suffix = os.path.splitext(decisions_path)[1].lower()
        decisions, decisions_sha = parse_decisions(decisions_raw, suffix)

    handoff = build_handoff(
        scan,
        evidence,
        decisions,
        decisions_sha,
        stamp,
        include_unannotated_sources=include_unannotated_sources,
    )

    csv_bytes = candidate_csv_bytes(handoff)
    intake_bytes = render_intake_instructions(handoff).encode("utf-8")
    checklist_bytes = render_checklist(handoff).encode("utf-8")

    handoff["candidateCsv"] = {
        "filename": CANDIDATE_CSV_NAME,
        "sha256": _sha256(csv_bytes),
        "bytes": len(csv_bytes),
        "rowCount": len(handoff["candidates"]),
        "statusValue": CANDIDATE_STATUS,
    }
    handoff["documents"] = {
        "files": [
            {"path": INTAKE_MD_NAME, "sha256": _sha256(intake_bytes), "bytes": len(intake_bytes)},
            {"path": CHECKLIST_MD_NAME, "sha256": _sha256(checklist_bytes), "bytes": len(checklist_bytes)},
        ],
        "intakeInstructions": INTAKE_MD_NAME,
        "reviewChecklist": CHECKLIST_MD_NAME,
    }
    handoff_bytes = (json.dumps(handoff, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")

    files = {
        HANDOFF_JSON_NAME: handoff_bytes,
        CANDIDATE_CSV_NAME: csv_bytes,
        INTAKE_MD_NAME: intake_bytes,
        CHECKLIST_MD_NAME: checklist_bytes,
    }
    _write_bundle_atomically(out_path, files)
    return {
        "out": os.path.abspath(out_path),
        "files": {name: {"sha256": _sha256(data), "bytes": len(data)} for name, data in files.items()},
        "counts": handoff["counts"],
        "schema": HANDOFF_SCHEMA,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tw-onboarding",
        description=(
            "TraceWeave DOORS 交接包生成器：读取一份 CMake 项目扫描 JSON、一份 canonical 证据模型和可选的人工评审处置文件，"
            "生成 doors-handoff.json、candidate-requirements.csv、doors-intake-instructions.md、handoff-review-checklist.md。"
        ),
        epilog=(
            "只有 kind=unknown_reference 且人工处置为 new_requirement_candidate 的项才会进入候选 CSV（Status=PROPOSED_NOT_APPROVED，正文留空）。"
            "工具只读输入、不连接 DOORS、不写回 DOORS；输出目录必须不存在，失败不会留下半成品。"
        ),
    )
    parser.add_argument("--scan", required=True, metavar="SCAN_JSON", help="traceweave.project-scan/v1 CMake 项目扫描 JSON")
    parser.add_argument("--evidence", required=True, metavar="EVIDENCE_JSON", help="canonical traceweave/v1 证据模型 JSON（冻结 engine 产物）")
    parser.add_argument("--out", required=True, metavar="OUT_DIR", help="输出目录（必须不存在；成功时原子创建）")
    parser.add_argument("--decisions", default=None, metavar="DECISIONS_FILE", help="可选人工处置文件（.json 或 .csv，由评审人显式提供）")
    parser.add_argument("--generated-at", default=None, metavar="UTC_TIME", help="固定生成时间，形如 2026-12-17T06:00:00Z（便于确定性复现）")
    parser.add_argument(
        "--include-unannotated-sources",
        action="store_true",
        help="可选 P1：把纳入范围但无标注的源码列为 kind=unannotated_source（仅提示，永不导出）",
    )
    parser.add_argument("--version", action="version", version=f"{GENERATOR_LABEL} {__version__}")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        result = generate_bundle(
            scan_path=args.scan,
            evidence_path=args.evidence,
            out_path=args.out,
            decisions_path=args.decisions,
            generated_at=args.generated_at,
            include_unannotated_sources=args.include_unannotated_sources,
        )
    except OnboardingError as exc:
        print(f"error: [{exc.code}] {exc.message}", file=sys.stderr)
        return 2
    counts = result["counts"]
    print(
        "OK: {out} | items={items} candidates={cand} matched={matched} gaps={gaps} unknownRefs={unk}"
        " (unreviewed={unr}, candidate={new}, typo={typo}, refresh={ref}) | handoff sha256={sha}".format(
            out=result["out"],
            items=counts["unknownReferences"] + counts["doorsGaps"] + counts["matchedRequirements"] + counts["unannotatedSources"],
            cand=counts["candidateRows"],
            matched=counts["matchedRequirements"],
            gaps=counts["doorsGaps"],
            unk=counts["unknownReferences"],
            unr=counts["unknownUnreviewed"],
            new=counts["unknownNewRequirementCandidates"],
            typo=counts["unknownSuspectTypo"],
            ref=counts["unknownSnapshotToRefresh"],
            sha=result["files"][HANDOFF_JSON_NAME]["sha256"],
        )
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
