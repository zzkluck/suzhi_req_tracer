#!/usr/bin/env python3
"""Regenerate ``platform/docs/sample-review-package.zip`` from the synthetic demo models.

Usage (from the repository/worktree root):

    PYTHONPATH=platform python3 platform/docs/generate_sample_review_package.py

The package is byte-for-byte deterministic for this script.  It uses only the
frozen synthetic ADM demo models already in the repository plus a deliberately
modified synthetic "old" copy to demonstrate the optional baseline diff.  It
contains no real customer data; codeContents source text is omitted by the
builder.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from traceweave_platform.review_package import build_review_package, verify_review_package  # noqa: E402

OUT = ROOT / "platform" / "docs" / "sample-review-package.zip"
BASE_PATH = ROOT / "engine" / "build" / "demo" / "trace-model.json"
EXTENDED_PATH = ROOT / "hierarchy" / "build" / "demo" / "trace-model.extended.json"


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main() -> int:
    base = json.loads(BASE_PATH.read_text(encoding="utf-8"))
    extended = json.loads(EXTENDED_PATH.read_text(encoding="utf-8"))
    overlay = extended["hierarchy"]
    demo_baseline = "ADM-SYNTHETIC-1.0"
    project = {
        "id": "prj_demo_sample",
        "name": extended["project"]["name"],
        "description": extended["project"]["description"],
    }
    evidence = {
        "id": "ev_demo_sample",
        "status": "ready",
        "isActive": True,
        "sourceRevisionId": "src_demo_sample",
        "requirementSnapshotId": "req_demo_sample",
        "sourceLabel": "ADM 合成演示源码",
        "requirementLabel": "ADM 合成演示基线",
        "createdAt": "2026-12-22T00:00:00.000Z",
        "updatedAt": "2026-12-22T00:00:03.000Z",
        "sourceMetadata": {
            "id": "src_demo_sample",
            "displayName": "ADM 合成演示源码",
            "filename": "adm-demo-source.zip",
            "sha256": hashlib.sha256(BASE_PATH.read_bytes()).hexdigest(),
            "sizeBytes": BASE_PATH.stat().st_size,
            "preset": "adm-core",
            "buildType": "Release",
            "generator": "Ninja",
            "cmakeVersion": "3.28.3",
            "summary": {
                "targetsTotal": 1,
                "targetsIncluded": 1,
                "translationUnits": 8,
                "headers": 1,
                "generated": 0,
                "excluded": 0,
                "uniqueSourceFiles": 9,
            },
        },
        "requirementSnapshot": {
            "id": "req_demo_sample",
            "label": "ADM 合成演示基线",
            "baseline": demo_baseline,
            "status": "active",
            "counts": {"top": 4, "high": 8, "low": 12, "links": 25},
        },
    }
    # Deliberately modified *synthetic* old revision used only to illustrate the
    # optional baseline-diff.json (old -> current).  The current model is the
    # repository's frozen synthetic demo model, unmodified.
    old_extended = copy.deepcopy(extended)
    for req in old_extended["hierarchy"]["requirements"]:
        if req.get("id") == "SSY-LLR-001":
            req["text"] = "【合成示例旧版正文】旧版对采样时间戳新鲜度的描述与当前版本不同，仅用于演示只读基线差异。"
            break
    else:  # pragma: no cover - frozen demo fixture expected to contain this ID
        raise SystemExit("demo fixture missing SSY-LLR-001")
    old_evidence = {
        "id": "ev_demo_baseline_sample",
        "status": "ready",
        "isActive": False,
        "sourceRevisionId": "src_demo_sample",
        "requirementSnapshotId": "req_demo_sample",
        "sourceLabel": "ADM 合成演示源码",
        "requirementLabel": "ADM 合成演示基线（示例旧版）",
    }
    audit_events = [
        {"id": "aud_demo_003", "ts": "2026-12-22T00:00:03.000Z", "actor": "local-user", "action": "evidence_activated", "detail": {"evidenceRevisionId": "ev_demo_sample", "previousEvidenceRevisionId": None}},
        {"id": "aud_demo_002", "ts": "2026-12-22T00:00:02.000Z", "actor": "system", "action": "evidence_ready", "detail": {"evidenceRevisionId": "ev_demo_sample"}},
        {"id": "aud_demo_001", "ts": "2026-12-22T00:00:00.000Z", "actor": "local-user", "action": "create_project", "detail": {"name": project["name"]}},
    ]
    with tempfile.TemporaryDirectory(prefix="tw-review-sample-") as td:
        root = Path(td)
        current_dir = root / "current"
        current_dir.mkdir()
        (current_dir / "trace-model.json").write_text(_dump(base), encoding="utf-8")
        (current_dir / "trace-model.extended.json").write_text(_dump(extended), encoding="utf-8")
        (current_dir / "hierarchy-overlay.json").write_text(_dump(overlay), encoding="utf-8")
        old_dir = root / "old-baseline"
        old_dir.mkdir()
        (old_dir / "trace-model.extended.json").write_text(_dump(old_extended), encoding="utf-8")
        data, manifest = build_review_package(
            project=project,
            evidence=evidence,
            evidence_dir=current_dir,
            audit_events=audit_events,
            compare_to={"evidence": old_evidence, "evidence_dir": old_dir},
        )
    result = verify_review_package(data)
    assert result["ok"] is True
    assert manifest["redaction"]["codeContents"]["sourceTextIncluded"] is False
    OUT.write_bytes(data)
    print(f"wrote {OUT.relative_to(ROOT)} ({len(data)} bytes)")
    print(f"sha256 {hashlib.sha256(data).hexdigest()}")
    print("entries " + ", ".join(result["files"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
