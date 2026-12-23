"""Generate a synthetic but contract-valid ``builtin/self_project`` baseline.

Only used by the packaging tests (never written into the repository's real
``builtin/`` directory).  The fixture mirrors the r8 default baseline's public
shape without copying real source or real CI artifacts:

* requirement snapshot counts TOP 9 / HLR 31 / LLR 169 / links 200;
* 209 hierarchy requirement rows, 200 trace links, no trace gaps;
* implementation coverage: 119 of 169 LLRs carry one ``@satisfies`` anchor
  (the remaining 50 are declaration gaps) so the 70%-style target and the
  independent verification perspective can be told apart;
* one self-reported CI verification report (129 passing cases, 119 mapped to
  the first 119 LLRs) whose ``reportSha256`` is also embedded in the model's
  ``verification.run`` and whose trust boundary is explicit.

The manifest and file digests follow ``traceweave.builtin-self-project/v1``.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Mapping


TOP_COUNT = 9
HLR_COUNT = 31
LLR_COUNT = 169
LINKS_COUNT = 200
ANNOTATED_LLR_COUNT = 119
MAPPED_TEST_COUNT = ANNOTATED_LLR_COUNT
UNMAPPED_TEST_COUNT = 10
TOTAL_TEST_COUNT = MAPPED_TEST_COUNT + UNMAPPED_TEST_COUNT

DEFAULT_SEED = "builtin-self-fixture-v1"
DEFAULT_TS = "2026-12-22T00:00:00.000Z"
DEFAULT_CREATED = "2026-12-22T00:00:00.000Z"
DEFAULT_COMMIT = "c" * 40
FIXTURE_CLASS = "packaging/platform_pilot/tests/test_pilot.py::PilotR8FixtureTests"
PROJECT_NAME = "TraceWeave 平台自管理基线（内置·自检夹具）"
REPORT_ID = "ver_builtin_self"
COUNTS = {"top": TOP_COUNT, "high": HLR_COUNT, "low": LLR_COUNT, "links": LINKS_COUNT}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")


def _tree_digest(root: Path) -> str:
    """Same canonical construction as ``traceweave_engine.self_digest.snapshot_digest``."""

    files: List[str] = []
    for base, dirs, names in __import__("os").walk(root):
        dirs.sort()
        for name in sorted(names):
            full = Path(base) / name
            if full.is_file() and not full.is_symlink():
                files.append(full.relative_to(root).as_posix())
    digest = hashlib.sha256()
    for rel in sorted(files):
        digest.update(json.dumps([rel, _sha((root / rel).read_bytes())], ensure_ascii=False).encode("utf-8"))
        digest.update(b"\n")
    return "sha256:" + digest.hexdigest()


def _req_csvs() -> Dict[str, bytes]:
    def rows(prefix: str, count: int) -> bytes:
        lines = ["ID,Content"]
        for index in range(1, count + 1):
            lines.append(f"TW-{prefix}-{index:03d},自检合成需求 {prefix}-{index:03d}（非真实基线）")
        return ("\n".join(lines) + "\n").encode("utf-8")

    links = ["SourceID,TargetID,Relation"]
    for index in range(1, HLR_COUNT + 1):
        top = ((index - 1) % TOP_COUNT) + 1
        links.append(f"TW-TOP-{top:03d},TW-HLR-{index:03d},derives")
    for index in range(1, LLR_COUNT + 1):
        high = ((index - 1) % HLR_COUNT) + 1
        links.append(f"TW-HLR-{high:03d},TW-LLR-{index:03d},refines")
    assert len(links) - 1 == LINKS_COUNT
    return {
        "top": rows("TOP", TOP_COUNT),
        "high": rows("HLR", HLR_COUNT),
        "low": rows("LLR", LLR_COUNT),
        "links": ("\r\n".join(links) + "\r\n").encode("utf-8"),
    }


def _source_files() -> Dict[str, bytes]:
    sample = (
        '"""Synthetic self-management baseline source (fixture only, not real code)."""\n\n'
        + "\n".join(
            f'def baseline_{index:03d}():\n    """@satisfies TW-LLR-{index:03d}"""\n    return {index}\n'
            for index in range(1, ANNOTATED_LLR_COUNT + 1)
        )
    )
    test = (
        '"""Synthetic verification tests (fixture only, never executed)."""\n\n'
        + "\n".join(
            f'def test_self_fixture_case_{index:03d}():\n    """@verifies TW-LLR-{index:03d}"""\n    assert True\n'
            for index in range(1, MAPPED_TEST_COUNT + 1)
        )
    )
    return {
        "README.md": b"# Fixture source snapshot\n\nSynthetic packaging-test fixture, not the real self-management baseline.\n",
        "platform/traceweave_platform/self_baseline_sample.py": sample.encode("utf-8"),
        "tests/test_self_baseline_sample.py": test.encode("utf-8"),
    }


def _junit_text(cases: List[Dict[str, Any]]) -> bytes:
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        f'<testsuites name="traceweave-self-fixture"><testsuite name="fixture-suite" tests="{len(cases)}">',
    ]
    for case in cases:
        lines.append(
            f'<testcase classname="{FIXTURE_CLASS}" name="{case["name"]}" time="0.01"/>'
        )
    lines.append("</testsuite></testsuites>")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _verification_artifacts(source_digest: str, ts: str, commit: str) -> Dict[str, Any]:
    """Build JUnit XML, metadata, normalized run, and the model verification block."""

    normalized_cases: List[Dict[str, Any]] = []
    model_cases: List[Dict[str, Any]] = []
    links: List[Dict[str, Any]] = []
    for index in range(1, TOTAL_TEST_COUNT + 1):
        name = f"test_self_fixture_case_{index:03d}"
        test_id = f"{FIXTURE_CLASS}::{name}"
        mapped = index <= MAPPED_TEST_COUNT
        req_id = f"TW-LLR-{index:03d}" if mapped else None
        normalized_cases.append(
            {
                "testId": test_id,
                "suite": "fixture-suite",
                "classname": FIXTURE_CLASS,
                "name": name,
                "status": "passed",
                "durationSeconds": 0.01,
                "message": "",
            }
        )
        model_cases.append(
            {
                "testId": test_id,
                "suite": "fixture-suite",
                "classname": FIXTURE_CLASS,
                "name": name,
                "status": "passed",
                "durationSeconds": 0.01,
                "message": "",
                "requirementIds": [req_id] if req_id else [],
            }
        )
        if req_id:
            links.append(
                {
                    "requirementId": req_id,
                    "file": "tests/test_self_baseline_sample.py",
                    "symbol": name,
                    "signature": name,
                    "anchorLine": index,
                    "tagLine": index,
                    "testId": test_id,
                    "tag": "@verifies",
                }
            )
    junit_bytes = _junit_text(normalized_cases)
    junit_sha = _sha(junit_bytes)
    metadata = {
        "schemaVersion": "traceweave.ci-verification-metadata/v1",
        "repository": "example/traceweave-fixture",
        "commit": commit,
        "ref": "refs/heads/main",
        "workflow": "ci.yml",
        "runId": "900000001",
        "runAttempt": "1",
        "job": "python-core (3.12)",
        "producer": "github-actions",
        "generatedAt": ts,
        "runnerOs": "Linux",
        "pythonVersion": "3.12.9",
        "sourceDigest": source_digest,
        "junit": {"filename": "junit-python.xml", "sha256": junit_sha},
    }
    metadata_bytes = _json_bytes(metadata)
    metadata_sha = _sha(metadata_bytes)
    run = {
        "schemaVersion": "traceweave.verification-run/v1",
        "reportSha256": junit_sha,
        "junitSha256": junit_sha,
        "metadataSha256": metadata_sha,
        "sourceDigest": source_digest,
        "repository": metadata["repository"],
        "ref": metadata["ref"],
        "commit": commit,
        "producer": metadata["producer"],
        "workflow": metadata["workflow"],
        "runId": metadata["runId"],
        "runAttempt": metadata["runAttempt"],
        "job": metadata["job"],
        "runnerOs": metadata["runnerOs"],
        "pythonVersion": metadata["pythonVersion"],
        "generatedAt": ts,
        "cases": normalized_cases,
    }
    normalized_bytes = _json_bytes(run)
    run_block = {key: value for key, value in run.items() if key != "cases"}
    mapped_ids = [f"TW-LLR-{index:03d}" for index in range(1, MAPPED_TEST_COUNT + 1)]
    summary = {
        "status": "passed",
        "mappedRequirements": mapped_ids,
        "passedRequirements": list(mapped_ids),
        "failedRequirements": [],
        "pendingRequirements": [],
        "testCasesTotal": TOTAL_TEST_COUNT,
        "passed": TOTAL_TEST_COUNT,
        "failed": 0,
        "error": 0,
        "skipped": 0,
        "mappedCases": MAPPED_TEST_COUNT,
        "unmappedCases": UNMAPPED_TEST_COUNT,
    }
    verification = {
        "schemaVersion": "traceweave.verification/v1",
        "status": "collected",
        "links": links,
        "cases": model_cases,
        "run": run_block,
        "summary": summary,
    }
    return {
        "junit": junit_bytes,
        "metadata": metadata_bytes,
        "normalized": normalized_bytes,
        "junitSha256": junit_sha,
        "metadataSha256": metadata_sha,
        "verification": verification,
        "summary": summary,
    }


def _base_model(ts: str, verification: Mapping[str, Any]) -> Dict[str, Any]:
    requirements: List[Dict[str, Any]] = []
    locations: List[Dict[str, Any]] = []
    gaps: List[Dict[str, Any]] = []
    for index in range(1, LLR_COUNT + 1):
        rid = f"TW-LLR-{index:03d}"
        requirements.append(
            {
                "id": rid,
                "title": f"Fixture LLR {index:03d}",
                "text": f"Synthetic fixture requirement {index:03d}; not a real requirement.",
                "status": "approved",
                "module": "self-fixture",
                "source": {"file": "requirements/self/LLR.csv", "status": "approved", "module": "self-fixture"},
            }
        )
        if index <= ANNOTATED_LLR_COUNT:
            locations.append(
                {
                    "requirementId": rid,
                    "file": "platform/traceweave_platform/self_baseline_sample.py",
                    "symbol": f"baseline_{index:03d}",
                    "line": index,
                    "anchorLine": index,
                    "tagLine": index,
                    "tag": "@satisfies",
                    "status": "linked",
                    "uid": f"loc-{index:03d}",
                    "evidence": f"@satisfies {rid}",
                }
            )
        else:
            gaps.append({"requirementId": rid, "reason": "no-code-anchor"})
    stats = {
        "requirements": LLR_COUNT,
        "covered": ANNOTATED_LLR_COUNT,
        "gaps": LLR_COUNT - ANNOTATED_LLR_COUNT,
        "coveragePct": 70.41,
        "validLocations": ANNOTATED_LLR_COUNT,
        "orphanReferences": 0,
        "totalAnnotations": ANNOTATED_LLR_COUNT,
        "issues": 0,
    }
    return {
        "schemaVersion": "traceweave/v1",
        "demo": False,
        "project": {"name": PROJECT_NAME, "baseline": "builtin-baseline-self-fixture", "idPattern": r"TW-[A-Z]+-\d+"},
        "generatedAt": ts,
        "stats": stats,
        "sources": {"codeFiles": ["platform/traceweave_platform/self_baseline_sample.py"]},
        "codeContents": {
            "platform/traceweave_platform/self_baseline_sample.py": "# fixture-only synthetic code; removed by review package\n"
        },
        "requirements": requirements,
        "codeLocations": locations,
        "issues": [],
        "gaps": gaps,
        "orphans": [],
        "verification": dict(verification),
    }


def _overlay(ts: str) -> Dict[str, Any]:
    requirements: List[Dict[str, Any]] = []
    links: List[Dict[str, Any]] = []
    for index in range(1, TOP_COUNT + 1):
        requirements.append(
            {"id": f"TW-TOP-{index:03d}", "level": "TOP", "title": f"Fixture TOP {index:03d}", "text": f"Synthetic TOP {index:03d}", "status": "approved", "module": "self-fixture"}
        )
    for index in range(1, HLR_COUNT + 1):
        requirements.append(
            {"id": f"TW-HLR-{index:03d}", "level": "HLR", "title": f"Fixture HLR {index:03d}", "text": f"Synthetic HLR {index:03d}", "status": "approved", "module": "self-fixture"}
        )
    for index in range(1, LLR_COUNT + 1):
        requirements.append(
            {"id": f"TW-LLR-{index:03d}", "level": "LLR", "title": f"Fixture LLR {index:03d}", "text": f"Synthetic LLR {index:03d}", "status": "approved", "module": "self-fixture"}
        )
    for index in range(1, HLR_COUNT + 1):
        top = ((index - 1) % TOP_COUNT) + 1
        links.append({"upstreamId": f"TW-TOP-{top:03d}", "downstreamId": f"TW-HLR-{index:03d}", "relation": "derives"})
    for index in range(1, LLR_COUNT + 1):
        high = ((index - 1) % HLR_COUNT) + 1
        links.append({"upstreamId": f"TW-HLR-{high:03d}", "downstreamId": f"TW-LLR-{index:03d}", "relation": "refines"})
    assert len(requirements) == TOP_COUNT + HLR_COUNT + LLR_COUNT
    assert len(links) == LINKS_COUNT
    return {
        "schemaVersion": "traceweave.hierarchy/v1",
        "generatedAt": ts,
        "requirements": requirements,
        "links": links,
        "traceGaps": [],
        "issues": [],
        "stats": {"top": TOP_COUNT, "high": HLR_COUNT, "low": LLR_COUNT, "links": LINKS_COUNT, "traceGaps": 0, "issues": 0},
    }


def build_self_fixture(
    dest: Path,
    *,
    seed_id: str = DEFAULT_SEED,
    ts: str = DEFAULT_TS,
    created_at: str = DEFAULT_CREATED,
    commit: str = DEFAULT_COMMIT,
    description: str = "内置只读自管理基线（打包测试合成夹具）：源码、需求、证据与自报 CI 验证报告；非真实基线。",
) -> Dict[str, Any]:
    """Create one complete baseline directory at ``dest``; returns facts about it."""

    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    reqs = _req_csvs()
    source_files = _source_files()
    for rel, data in source_files.items():
        path = dest / "source" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    source_digest = _tree_digest(dest / "source")
    artifacts = _verification_artifacts(source_digest, ts, commit)
    base = _base_model(ts, artifacts["verification"])
    overlay = _overlay(ts)
    extended = dict(base)
    extended["hierarchy"] = overlay

    files: Dict[str, bytes] = {}
    for rel, data in source_files.items():
        files[f"source/{rel}"] = data
    scan_doc = {
        "schemaVersion": "traceweave.project-scan/v1",
        "project": {"name": PROJECT_NAME, "description": description},
        "sources": [
            {"file": rel, "included": True, "scope": "production", "reason": "source"}
            for rel in sorted(source_files)
            if rel != "README.md"
        ],
        "summary": {
            "targetsTotal": 1,
            "targetsIncluded": 1,
            "translationUnits": 0,
            "headers": 0,
            "generated": 0,
            "excluded": 0,
            "uniqueSourceFiles": len(source_files),
        },
    }
    files["scan.json"] = _json_bytes(scan_doc)
    for role, data in reqs.items():
        files[f"requirements/files/{role}.csv"] = data
    files["evidence/trace-model.json"] = _json_bytes(base)
    files["evidence/trace-model.extended.json"] = _json_bytes(extended)
    files["evidence/hierarchy-overlay.json"] = _json_bytes(overlay)
    report_dir = f"verification-reports/{REPORT_ID}"
    files[f"{report_dir}/junit.xml"] = artifacts["junit"]
    files[f"{report_dir}/metadata.json"] = artifacts["metadata"]
    files[f"{report_dir}/normalized.json"] = artifacts["normalized"]

    for rel, data in files.items():
        path = dest.joinpath(*rel.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    req_files_meta = [
        {
            "role": role,
            "filename": f"{role}.csv",
            "sha256": _sha(reqs[role]),
            "storedSha256": _sha(reqs[role]),
            "bytes": len(reqs[role]),
            "storedBytes": len(reqs[role]),
            "format": "csv",
        }
        for role in ("top", "high", "low", "links")
    ]
    ev_summary = {
        "requirements": LLR_COUNT,
        "covered": ANNOTATED_LLR_COUNT,
        "gaps": LLR_COUNT - ANNOTATED_LLR_COUNT,
        "coveragePct": 70.41,
        "validLocations": ANNOTATED_LLR_COUNT,
        "orphanReferences": 0,
        "totalAnnotations": ANNOTATED_LLR_COUNT,
        "issues": 0,
        "levels": dict(overlay["stats"]),
    }

    listed: List[Dict[str, Any]] = []
    for path in sorted(dest.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(dest).as_posix()
        if rel == "manifest.json":
            continue
        data = path.read_bytes()
        listed.append({"path": rel, "sha256": _sha(data), "sizeBytes": len(data)})

    manifest: Dict[str, Any] = {
        "schemaVersion": "traceweave.builtin-self-project/v1",
        "seedId": seed_id,
        "builtinKey": "self",
        "project": {
            "id": "prj_builtin_self",
            "name": PROJECT_NAME,
            "description": description,
            "idPattern": None,
            "createdAt": created_at,
            "updatedAt": ts,
        },
        "sourceRevision": {
            "id": "src_builtin_self",
            "displayName": "TraceWeave 自管理源码基线（自检合成夹具）",
            "filename": "self-fixture-source",
            "sha256": source_digest[len("sha256:"):],
            "sizeBytes": sum(len(data) for data in source_files.values()),
            "preset": None,
            "configName": None,
            "buildType": None,
            "generator": None,
            "cmakeVersion": None,
            "createdAt": created_at,
            "updatedAt": ts,
            "snapshotDir": "source",
            "scanFile": "scan.json",
            "snapshotDigest": source_digest,
            "summary": dict(scan_doc["summary"]),
        },
        "requirementSnapshot": {
            "id": "req_builtin_self",
            "label": "平台自管理需求基线（自检合成夹具）",
            "baseline": "builtin-baseline-self-fixture",
            "status": "active",
            "createdAt": created_at,
            "updatedAt": ts,
            "dir": "requirements",
            "counts": dict(COUNTS),
            "files": req_files_meta,
        },
        "evidenceRevision": {
            "id": "ev_builtin_self",
            "createdAt": created_at,
            "updatedAt": ts,
            "dir": "evidence",
            "summary": ev_summary,
        },
        "verificationReports": [
            {
                "id": REPORT_ID,
                "createdAt": ts,
                "createdBy": "builtin",
                "sourceRevisionId": "src_builtin_self",
                "junitFile": f"{report_dir}/junit.xml",
                "metadataFile": f"{report_dir}/metadata.json",
                "normalizedFile": f"{report_dir}/normalized.json",
            }
        ],
        "files": listed,
    }
    (dest / "manifest.json").write_bytes(_json_bytes(manifest))
    return {
        "dir": dest,
        "seedId": seed_id,
        "sourceDigest": source_digest,
        "reportSha256": artifacts["junitSha256"],
        "metadataSha256": artifacts["metadataSha256"],
        "counts": dict(COUNTS),
        "listedFiles": len(listed),
        "annotatedLlrCount": ANNOTATED_LLR_COUNT,
        "verificationSummary": artifacts["summary"],
    }


if __name__ == "__main__":  # manual fixture build for local debugging only
    import sys

    target = Path(sys.argv[1] if len(sys.argv) > 1 else "builtin-fixture-out")
    print(json.dumps(build_self_fixture(target), ensure_ascii=False, indent=2, default=str))
