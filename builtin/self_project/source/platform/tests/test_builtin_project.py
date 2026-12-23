"""Tests for the bundled read-only self-management project, its upgrade path,
read-only enforcement, deep copy, and list/detail ordering.
"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import copy
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from typing import Any, Mapping, Optional

try:  # `-t platform` discovery
    from .fakes import CMAKE_SOURCE, make_zip
    from .test_platform import PlatformCase
    from .test_verification_reports import VerificationFakePipeline, make_junit, make_metadata
except ImportError:  # `-s platform/tests` discovery
    from fakes import CMAKE_SOURCE, make_zip  # type: ignore[no-redef]
    from test_platform import PlatformCase  # type: ignore[no-redef]
    from test_verification_reports import VerificationFakePipeline, make_junit, make_metadata  # type: ignore[no-redef]

from traceweave_platform.builtin import (
    BUILTIN_EVIDENCE_ID,
    BUILTIN_PROJECT_ID,
    BUILTIN_REQUIREMENT_ID,
    BUILTIN_SCHEMA_VERSION,
    BUILTIN_SOURCE_ID,
    BuiltinAssetError,
    load_builtin_manifest,
)
from traceweave_platform.config import PlatformConfig
from traceweave_platform.review_package import verify_review_package
from traceweave_platform.server import create_server
from traceweave_platform.service import PlatformService
from traceweave_platform.verification import (
    TRUST,
    build_verification_run,
    snapshot_source_digest,
)

BUILTIN_NAME = "TraceWeave 平台自管理基线（内置）"
TS = "2026-12-22T00:00:00.000Z"
REPORT_ID = "ver_builtin_self"
COMMIT = "c" * 40
TEST_CLASS = "platform/tests/test_self_verification.py::TestSelfVerification"
BUILTIN_TEST_MAP = {
    "test_tw_llr_001_passes": ["TW-LLR-001"],
    "test_tw_llr_002_passes": ["TW-LLR-002"],
    "test_tw_platform_smoke": [],
}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _req_csvs() -> dict[str, bytes]:
    top = b"id,title,text\nTW-TOP-001,Top,Top requirement\n"
    high = b"id,title,text\nTW-HLR-001,High,High requirement\n"
    low = b"id,title,text\nTW-LLR-001,Low one,Low requirement one\nTW-LLR-002,Low two,Low requirement two\n"
    links = (
        b"upstream,downstream,relation\n"
        b"TW-TOP-001,TW-HLR-001,refines\n"
        b"TW-HLR-001,TW-LLR-001,satisfies\n"
        b"TW-HLR-001,TW-LLR-002,satisfies\n"
    )
    return {"top": top, "high": high, "low": low, "links": links}


def _builtin_projection(run: Mapping[str, Any]) -> dict[str, Any]:
    req_ids = ["TW-LLR-001", "TW-LLR-002"]
    links: list[dict[str, Any]] = []
    cases: list[dict[str, Any]] = []
    for case in run["cases"]:
        mapped = [rid for rid in BUILTIN_TEST_MAP.get(case["name"], []) if rid in req_ids]
        cases.append(
            {
                "testId": case["testId"],
                "suite": case.get("suite", ""),
                "classname": case["classname"],
                "name": case["name"],
                "status": case["status"],
                "durationSeconds": case.get("durationSeconds"),
                "message": case.get("message", ""),
                "requirementIds": mapped,
            }
        )
        for rid in mapped:
            links.append(
                {
                    "requirementId": rid,
                    "file": case["classname"].split("::")[0],
                    "symbol": case["name"],
                    "signature": case["name"],
                    "anchorLine": None,
                    "tagLine": None,
                    "testId": case["testId"],
                    "tag": "@verifies",
                }
            )
    mapped_reqs = sorted({link["requirementId"] for link in links})
    by_req: dict[str, list[str]] = {rid: [] for rid in req_ids}
    for case in cases:
        for rid in case["requirementIds"]:
            by_req[rid].append(case["status"])
    passed = sorted(rid for rid in mapped_reqs if by_req[rid] and all(s == "passed" for s in by_req[rid]))
    failed = sorted(rid for rid in mapped_reqs if any(s in ("failed", "error") for s in by_req[rid]))
    pending = sorted(rid for rid in mapped_reqs if rid not in passed and rid not in failed)
    any_failed = any(c["status"] in ("failed", "error") for c in cases)
    overall = "failed" if any_failed else ("passed" if mapped_reqs and not pending else ("no-tests" if not mapped_reqs else "incomplete"))
    run_subset = {
        key: run[key]
        for key in (
            "schemaVersion", "reportSha256", "junitSha256", "metadataSha256", "sourceDigest", "commit", "repository", "ref",
            "producer", "workflow", "runId", "runAttempt", "job", "runnerOs", "pythonVersion", "generatedAt",
        )
        if run.get(key) is not None
    }
    return {
        "schemaVersion": "traceweave.verification/v1",
        "status": "collected",
        "links": links,
        "cases": cases,
        "run": run_subset,
        "summary": {
            "status": overall,
            "mappedRequirements": mapped_reqs,
            "passedRequirements": passed,
            "failedRequirements": failed,
            "pendingRequirements": pending,
            "testCasesTotal": len(cases),
            "passed": sum(1 for c in cases if c["status"] == "passed"),
            "failed": sum(1 for c in cases if c["status"] == "failed"),
            "error": sum(1 for c in cases if c["status"] == "error"),
            "skipped": sum(1 for c in cases if c["status"] == "skipped"),
            "mappedCases": sum(1 for c in cases if c["requirementIds"]),
            "unmappedCases": sum(1 for c in cases if not c["requirementIds"]),
        },
    }


def _junit(case_rows: list[tuple[str, str]]) -> bytes:
    body = []
    for index, (name, inner) in enumerate(case_rows):
        body.append(f'<testsuite name="suite-{index}"><testcase classname="{TEST_CLASS}" name="{name}" time="0.0{index + 1}">{inner}</testcase></testsuite>')
    return ('<?xml version="1.0" encoding="utf-8"?><testsuites name="builtin-self-verification">' + "".join(body) + "</testsuites>").encode("utf-8")


def build_bundle(
    dest: Path,
    *,
    seed_id: str = "builtin-seed-v1",
    version: str = "v1",
    description: str = "内置只读自管理基线：源码、需求、证据与 CI 验证报告。",
    with_report: bool = True,
    report_cases: Optional[list[tuple[str, str]]] = None,
    project_name: str = BUILTIN_NAME,
) -> Path:
    """Generate a complete, self-consistent builtin baseline directory."""

    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    ts = TS if version == "v1" else "2026-12-22T06:00:00.000Z"
    reqs = _req_csvs()
    files: dict[str, bytes] = {}
    # ---- source snapshot files (hashed by snapshot_digest)
    source_files = {
        "CMakeLists.txt": f"cmake_minimum_required(VERSION 3.16)\nproject(BuiltinSelf C)\n# {version}\n".encode("utf-8"),
        "platform/traceweave_platform/sample.py": f"# TraceWeave self-management sample {version}\nSAMPLE = {version!r}\n".encode("utf-8"),
        "engine/traceweave_engine/sample.py": f"# Engine sample {version}\n".encode("utf-8"),
        "requirements/self/LLR.doors.csv": reqs["low"],
        "requirements/self/HLR.doors.csv": reqs["high"],
    }
    for rel, data in source_files.items():
        files[f"source/{rel}"] = data
    # ---- requirements snapshot
    for role, data in reqs.items():
        files[f"requirements/files/{role}.csv"] = data
    # ---- scan document
    scan_doc = {
        "schemaVersion": "traceweave.project-scan/v1",
        "project": {"name": project_name, "description": description},
        "sources": [{"file": "platform/traceweave_platform/sample.py", "included": True, "scope": "production", "reason": "source"}],
        "summary": {"targetsTotal": 1, "targetsIncluded": 1, "translationUnits": 0, "headers": 0, "generated": 0, "excluded": 0, "uniqueSourceFiles": len(source_files)},
    }
    files["scan.json"] = json.dumps(scan_doc, ensure_ascii=False, indent=2).encode("utf-8")
    # ---- evidence model
    covered = 1 if version == "v1" else 2
    gaps = 2 - covered
    pct = 50.0 if version == "v1" else 100.0
    requirements = [
        {"id": "TW-LLR-001", "title": "Low one", "text": "Low requirement one", "status": "approved", "module": "core", "source": {"file": "requirements/self/LLR.doors.csv"}},
        {"id": "TW-LLR-002", "title": "Low two", "text": "Low requirement two", "status": "approved", "module": "core", "source": {"file": "requirements/self/LLR.doors.csv"}},
    ]
    code = "# sample source with @satisfies TW-LLR-001\n" if version == "v1" else "# sample source with @satisfies TW-LLR-001 and TW-LLR-002\n"
    locs = [
        {"requirementId": "TW-LLR-001", "file": "platform/traceweave_platform/sample.py", "symbol": "SAMPLE", "line": 1, "tagLine": 1, "tag": "@satisfies", "status": "linked", "uid": "loc-1", "evidence": "@satisfies TW-LLR-001"}
    ]
    if version != "v1":
        locs.append({"requirementId": "TW-LLR-002", "file": "platform/traceweave_platform/sample.py", "symbol": "SAMPLE", "line": 2, "tagLine": 2, "tag": "@satisfies", "status": "linked", "uid": "loc-2", "evidence": "@satisfies TW-LLR-002"})
    base: dict[str, Any] = {
        "schemaVersion": "traceweave/v1",
        "demo": False,
        "project": {"name": project_name, "baseline": f"baseline-{version}", "idPattern": r"TW-[A-Z]+-\d+"},
        "generatedAt": ts,
        "stats": {"requirements": 2, "covered": covered, "gaps": gaps, "coveragePct": pct, "validLocations": covered, "orphanReferences": 0, "totalAnnotations": covered, "issues": 0},
        "sources": {"codeFiles": ["platform/traceweave_platform/sample.py"]},
        "codeContents": {"platform/traceweave_platform/sample.py": code},
        "requirements": requirements,
        "codeLocations": locs,
        "issues": [],
        "gaps": [{"requirementId": "TW-LLR-002"}] if gaps else [],
        "orphans": [],
    }
    overlay: dict[str, Any] = {
        "schemaVersion": "traceweave.hierarchy/v1",
        "generatedAt": ts,
        "requirements": [
            {"id": "TW-TOP-001", "level": "TOP", "title": "Top", "text": "Top requirement"},
            {"id": "TW-HLR-001", "level": "HLR", "title": "High", "text": "High requirement"},
            {"id": "TW-LLR-001", "level": "LLR", "title": "Low one", "text": "Low requirement one"},
            {"id": "TW-LLR-002", "level": "LLR", "title": "Low two", "text": "Low requirement two"},
        ],
        "links": [
            {"upstreamId": "TW-TOP-001", "downstreamId": "TW-HLR-001"},
            {"upstreamId": "TW-HLR-001", "downstreamId": "TW-LLR-001"},
            {"upstreamId": "TW-HLR-001", "downstreamId": "TW-LLR-002"},
        ],
        "traceGaps": [],
        "issues": [],
        "stats": {"top": 1, "high": 1, "low": 2, "links": 3, "traceGaps": 0, "issues": 0},
    }
    verification_reports: list[dict[str, Any]] = []
    report_files: dict[str, bytes] = {}
    verification_obj: Optional[dict[str, Any]] = None
    source_dir = dest / "source"
    for rel, data in files.items():
        if rel.startswith("source/"):
            path = dest / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    digest = snapshot_source_digest(source_dir)
    if with_report:
        cases = report_cases or [
            ("test_tw_llr_001_passes", ""),
            ("test_tw_llr_002_passes", ""),
            ("test_tw_platform_smoke", ""),
        ]
        junit_bytes = _junit(cases)
        metadata = {
            "schemaVersion": "traceweave.ci-verification-metadata/v1",
            "repository": "zzkluck/suzhi_req_tracer",
            "commit": COMMIT,
            "ref": "refs/heads/main",
            "workflow": "ci.yml",
            "runId": "900000001",
            "runAttempt": "1",
            "job": "python-core (3.12)",
            "producer": "github-actions",
            "generatedAt": ts,
            "runnerOs": "Linux",
            "pythonVersion": "3.12.7",
            "sourceDigest": digest,
            "junit": {"filename": "junit-python.xml", "sha256": _sha(junit_bytes)},
        }
        built = build_verification_run(junit_bytes, metadata)
        run = built["run"]
        report_dir = f"verification-reports/{REPORT_ID}"
        report_files[f"{report_dir}/junit.xml"] = junit_bytes
        report_files[f"{report_dir}/metadata.json"] = built["metadataBytes"]
        report_files[f"{report_dir}/normalized.json"] = built["normalizedBytes"]
        verification_obj = _builtin_projection(run)
        verification_reports.append(
            {
                "id": REPORT_ID,
                "createdAt": ts,
                "createdBy": "builtin",
                "sourceRevisionId": BUILTIN_SOURCE_ID,
                "junitFile": f"{report_dir}/junit.xml",
                "metadataFile": f"{report_dir}/metadata.json",
                "normalizedFile": f"{report_dir}/normalized.json",
            }
        )
    if verification_obj is not None:
        base["verification"] = verification_obj
    extended = dict(base)
    extended["hierarchy"] = overlay
    files["evidence/trace-model.json"] = json.dumps(base, ensure_ascii=False, indent=2).encode("utf-8")
    files["evidence/trace-model.extended.json"] = json.dumps(extended, ensure_ascii=False, indent=2).encode("utf-8")
    files["evidence/hierarchy-overlay.json"] = json.dumps(overlay, ensure_ascii=False, indent=2).encode("utf-8")
    files.update(report_files)
    for rel, data in files.items():
        if rel.startswith("source/"):
            continue
        path = dest / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    # ---- manifest
    summary = {
        "requirements": base["stats"]["requirements"],
        "covered": base["stats"]["covered"],
        "gaps": base["stats"]["gaps"],
        "coveragePct": base["stats"]["coveragePct"],
        "validLocations": base["stats"]["validLocations"],
        "orphanReferences": base["stats"]["orphanReferences"],
        "totalAnnotations": base["stats"]["totalAnnotations"],
        "issues": base["stats"]["issues"],
        "levels": dict(overlay["stats"]),
    }
    files_meta = [
        {"role": role, "filename": f"{role}.csv", "sha256": _sha(reqs[role]), "format": "csv", "storedSha256": _sha(reqs[role]), "storedBytes": len(reqs[role])}
        for role in ("top", "high", "low", "links")
    ]
    listed = []
    for path in sorted(dest.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(dest).as_posix()
        if rel == "manifest.json":
            continue
        data = path.read_bytes()
        listed.append({"path": rel, "sha256": _sha(data), "sizeBytes": len(data)})
    manifest: dict[str, Any] = {
        "schemaVersion": BUILTIN_SCHEMA_VERSION,
        "seedId": seed_id,
        "builtinKey": "self",
        "project": {
            "id": BUILTIN_PROJECT_ID,
            "name": project_name,
            "description": description,
            "idPattern": None,
            "createdAt": TS,
            "updatedAt": ts,
        },
        "sourceRevision": {
            "id": BUILTIN_SOURCE_ID,
            "displayName": f"TraceWeave 自管理源码基线 {version}",
            "filename": f"self-source-{version}",
            "sha256": digest[len("sha256:"):],
            "sizeBytes": sum(len(data) for rel, data in files.items() if rel.startswith("source/")),
            "preset": None,
            "configName": None,
            "buildType": None,
            "generator": None,
            "cmakeVersion": None,
            "createdAt": TS,
            "updatedAt": ts,
            "snapshotDir": "source",
            "scanFile": "scan.json",
            "snapshotDigest": digest,
            "summary": dict(scan_doc["summary"]),
        },
        "requirementSnapshot": {
            "id": BUILTIN_REQUIREMENT_ID,
            "label": f"平台自管理需求基线 {version}",
            "baseline": f"builtin-baseline-{version}",
            "status": "active",
            "createdAt": TS,
            "updatedAt": ts,
            "dir": "requirements",
            "counts": {"top": 1, "high": 1, "low": 2, "links": 2},
            "files": files_meta,
        },
        "evidenceRevision": {
            "id": BUILTIN_EVIDENCE_ID,
            "createdAt": TS,
            "updatedAt": ts,
            "dir": "evidence",
            "summary": summary,
        },
        "verificationReports": verification_reports,
        "files": listed,
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return dest


def tree_snapshot(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for path in sorted(Path(root).rglob("*")):
        if path.is_file():
            out[path.relative_to(root).as_posix()] = _sha(path.read_bytes())
    return out


class BuiltinManifestLoaderTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="tw-builtin-loader-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_loader_verifies_files_hashes_and_digest(self) -> None:
        bundle = build_bundle(self.root / "b", seed_id="seed-loader")
        loaded = load_builtin_manifest(bundle)
        self.assertEqual(loaded["schemaVersion"], BUILTIN_SCHEMA_VERSION)
        self.assertEqual(loaded["seedId"], "seed-loader")
        self.assertEqual(loaded["builtinKey"], "self")
        self.assertEqual(loaded["project"]["id"], BUILTIN_PROJECT_ID)
        self.assertEqual(loaded["sourceRevision"]["id"], BUILTIN_SOURCE_ID)
        self.assertEqual(loaded["sourceRevision"]["snapshotDigest"], snapshot_source_digest(bundle / "source"))
        self.assertEqual(len(loaded["verificationReports"]), 1)
        report = loaded["verificationReports"][0]
        self.assertEqual(report["id"], REPORT_ID)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["counts"], {"total": 3, "passed": 3, "failed": 0, "error": 0, "skipped": 0})
        self.assertEqual(report["reportSha256"], _sha((bundle / f"verification-reports/{REPORT_ID}/junit.xml").read_bytes()))
        self.assertEqual(report["metadataSha256"], _sha((bundle / f"verification-reports/{REPORT_ID}/metadata.json").read_bytes()))
        # Extra unlisted files are ignored (never copied or trusted) as long as
        # they are outside the source snapshot the manifest digest covers.
        (bundle / "unlisted-extra.txt").write_text("ignored", encoding="utf-8")
        loaded_with_extra = load_builtin_manifest(bundle)
        self.assertEqual(loaded_with_extra["sourceRevision"]["snapshotDigest"], loaded["sourceRevision"]["snapshotDigest"])
        self.assertNotIn("unlisted-extra.txt", {entry["path"] for entry in loaded_with_extra["files"]})
        (bundle / "unlisted-extra.txt").unlink()
        # Tampered listed file -> explicit error, no partial trust.
        target = bundle / "evidence" / "trace-model.json"
        original = target.read_bytes()
        # Same-size single-byte mutation -> SHA-256 mismatch (not a size mismatch).
        target.write_bytes(original[:-1] + (b"X" if original[-1:] != b"X" else b"Y"))
        with self.assertRaises(BuiltinAssetError) as ctx:
            load_builtin_manifest(bundle)
        self.assertIn("SHA-256", ctx.exception.message)
        target.write_bytes(original)
        # Manifest-declared snapshot digest mismatch -> error.
        manifest_path = bundle / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["sourceRevision"]["snapshotDigest"] = "sha256:" + "0" * 64
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaises(BuiltinAssetError):
            load_builtin_manifest(bundle)
        # Unsupported schema -> error.
        manifest["schemaVersion"] = "traceweave.builtin-self-project/v0"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaises(BuiltinAssetError):
            load_builtin_manifest(bundle)
        # Corrupt JSON / missing manifest -> error.
        manifest_path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(BuiltinAssetError):
            load_builtin_manifest(bundle)
        manifest_path.unlink()
        with self.assertRaises(BuiltinAssetError):
            load_builtin_manifest(bundle)
        with self.assertRaises(BuiltinAssetError):
            load_builtin_manifest(self.root / "does-not-exist")

    def test_loader_rejects_traversal_and_bad_ids(self) -> None:
        bundle = build_bundle(self.root / "b2")
        manifest_path = bundle / "manifest.json"
        base_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        variants: list[tuple[str, callable]] = [
            ("traversal", lambda m: m["files"].append({"path": "../escape.txt", "sha256": "0" * 64, "sizeBytes": 0})),
            ("absolute", lambda m: m["files"].append({"path": "/abs.txt", "sha256": "0" * 64, "sizeBytes": 0})),
            ("bad-sha", lambda m: m["files"].append({"path": "source/x.txt", "sha256": "xyz", "sizeBytes": 0})),
            ("wrong-project-id", lambda m: m["project"].update({"id": "prj_hacked"})),
            ("wrong-source-id", lambda m: m["sourceRevision"].update({"id": "src_other"})),
            ("bad-role-counts", lambda m: m["requirementSnapshot"].update({"counts": {"top": 1, "high": 1, "low": 2}})),
            ("bad-seed", lambda m: m.update({"seedId": "../bad seed"})),
            ("scan-inside-snapshot", lambda m: m["sourceRevision"].update({"scanFile": "source/scan.json"})),
            ("missing-manifest-file", lambda m: m["sourceRevision"].update({"scanFile": "not-listed.json"})),
        ]
        for label, mutate in variants:
            with self.subTest(case=label):
                manifest = json.loads(json.dumps(base_manifest))
                mutate(manifest)
                manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaises(BuiltinAssetError):
                    load_builtin_manifest(bundle)
        manifest_path.write_text(json.dumps(base_manifest), encoding="utf-8")
        self.assertEqual(load_builtin_manifest(bundle)["seedId"], "builtin-seed-v1")


class BuiltinProjectTests(PlatformCase):
    def setUp(self) -> None:
        super().setUp()
        self.fake = VerificationFakePipeline()
        self.bundles_root = self.root / "bundles"
        self.bundles_root.mkdir(exist_ok=True)
        self.bundle_v1 = build_bundle(self.bundles_root / "v1", seed_id="builtin-seed-v1", version="v1")
        self.bundle_v2 = build_bundle(self.bundles_root / "v2", seed_id="builtin-seed-v2", version="v2", description="内置只读自管理基线 v2（升级验证）")

    # -- harness ------------------------------------------------------------

    def start_builtin(self, builtin_dir: Any, *, data_dir: Optional[Path] = None, start_workers: bool = False) -> PlatformService:
        self.stop()
        if data_dir is not None:
            self.data_dir = data_dir
        config = PlatformConfig(
            data_dir=self.data_dir,
            studio_dist=self.studio_dir,
            console_dir=self.console_dir,
            builtin_dir=builtin_dir,
            workers=1,
        )
        self.service = PlatformService(config, pipeline=self.fake, start_workers=start_workers)
        self.httpd = create_server(self.service, "127.0.0.1", 0)
        self.port = self.httpd.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True, name="test-builtin-http")
        self.thread.start()
        return self.service

    def builtin_dir(self, pid: str = BUILTIN_PROJECT_ID) -> Path:
        return self.data_dir / "projects" / pid

    def builtin_public(self) -> dict[str, Any]:
        listed = self.request("GET", "/api/projects").json()["projects"]
        return [p for p in listed if p["id"] == BUILTIN_PROJECT_ID][0]

    # -- seeding / listing / detail -----------------------------------------

    def test_seed_builtin_project_public_shapes_and_idempotent_restart(self) -> None:
        service = self.start_builtin(self.bundle_v1)
        self.assertEqual(service.builtin_status["reason"], "seeded")
        self.assertIs(service.builtin_status["seeded"], True)
        listed = self.request("GET", "/api/projects").json()["projects"]
        self.assertEqual(len(listed), 1)
        item = listed[0]
        self.assertEqual(item["id"], BUILTIN_PROJECT_ID)
        self.assertEqual(item["name"], BUILTIN_NAME)
        self.assertIs(item["builtin"], True)
        self.assertIs(item["readOnly"], True)
        self.assertEqual(item["builtinKey"], "self")
        self.assertEqual(item["activeSummary"]["evidenceRevisionId"], BUILTIN_EVIDENCE_ID)
        self.assertEqual(item["activeSummary"]["sourceRevisionId"], BUILTIN_SOURCE_ID)
        self.assertEqual(item["activeSummary"]["requirementSnapshotId"], BUILTIN_REQUIREMENT_ID)
        detail = self.detail(BUILTIN_PROJECT_ID)
        project = detail["project"]
        self.assertIs(project["builtin"], True)
        self.assertIs(project["readOnly"], True)
        self.assertEqual(project["builtinKey"], "self")
        self.assertEqual(project["name"], BUILTIN_NAME)
        self.assertEqual(project["createdAt"], TS)
        self.assertEqual(project["updatedAt"], "2026-12-22T00:00:00.000Z")
        self.assertEqual(len(detail["sourceRevisions"]), 1)
        src = detail["sourceRevisions"][0]
        self.assertEqual(src["id"], BUILTIN_SOURCE_ID)
        self.assertEqual(src["status"], "ready")
        self.assertEqual(src["sha256"], snapshot_source_digest(self.bundle_v1 / "source")[len("sha256:"):])
        self.assertEqual(src["summary"]["targetsIncluded"], 1)
        self.assertEqual(len(detail["requirementSnapshots"]), 1)
        req = detail["requirementSnapshots"][0]
        self.assertEqual(req["id"], BUILTIN_REQUIREMENT_ID)
        self.assertEqual(req["status"], "active")
        self.assertEqual(req["counts"], {"top": 1, "high": 1, "low": 2, "links": 2})
        self.assertEqual({f["role"] for f in req["files"]}, {"top", "high", "low", "links"})
        self.assertEqual(len(detail["evidenceRevisions"]), 1)
        ev = detail["evidenceRevisions"][0]
        self.assertEqual(ev["id"], BUILTIN_EVIDENCE_ID)
        self.assertEqual(ev["status"], "ready")
        self.assertIs(ev["isActive"], True)
        self.assertEqual(ev["verificationReportId"], REPORT_ID)
        self.assertEqual(ev["summary"]["requirements"], 2)
        self.assertEqual(ev["summary"]["covered"], 1)
        self.assertEqual(ev["summary"]["coveragePct"], 50.0)
        vs = ev["summary"]["verification"]
        self.assertEqual(vs["overallStatus"], "passed")
        self.assertEqual(vs["trust"], TRUST)
        self.assertIs(vs["signatureVerified"], False)
        self.assertEqual(vs["summary"]["passedRequirements"], ["TW-LLR-001", "TW-LLR-002"])
        self.assertEqual(vs["reportSha256"], _sha((self.bundle_v1 / f"verification-reports/{REPORT_ID}/junit.xml").read_bytes()))
        # Verification reports list/detail are seeded and expose trust.
        reports = self.request("GET", f"/api/projects/{BUILTIN_PROJECT_ID}/verification-reports").json()["verificationReports"]
        self.assertEqual(len(reports), 1)
        rep = reports[0]
        self.assertEqual(rep["id"], REPORT_ID)
        self.assertEqual(rep["createdBy"], "builtin")
        self.assertEqual(rep["status"], "passed")
        self.assertEqual(rep["counts"], {"total": 3, "passed": 3, "failed": 0, "error": 0, "skipped": 0})
        self.assertEqual(rep["trust"], TRUST)
        self.assertIs(rep["signatureVerified"], False)
        self.assertEqual(rep["reportSha256"], vs["reportSha256"])
        self.assertEqual(rep["sourceRevisionId"], BUILTIN_SOURCE_ID)
        self.assertNotIn("cases", rep)
        detail_rep = self.request("GET", f"/api/projects/{BUILTIN_PROJECT_ID}/verification-reports/{REPORT_ID}").json()["verificationReport"]
        self.assertEqual(len(detail_rep["cases"]), 3)
        self.assertEqual(detail_rep["cases"][0]["testId"], f"{TEST_CLASS}::test_tw_llr_001_passes")
        self.assertEqual([r["id"] for r in detail["verificationReports"]], [REPORT_ID])
        self.assertEqual(detail["jobs"], [])
        # Audit actions recorded (seeded once).
        actions = [entry["action"] for entry in detail["audit"]]
        self.assertEqual(actions.count("builtin_project_seeded"), 1)
        self.assertNotIn("builtin_project_upgraded", actions)
        seeded = [entry for entry in detail["audit"] if entry["action"] == "builtin_project_seeded"][0]
        self.assertEqual(seeded["actor"], "system")
        self.assertEqual(seeded["detail"]["seedId"], "builtin-seed-v1")
        self.assertEqual(seeded["detail"]["evidenceRevisionId"], BUILTIN_EVIDENCE_ID)
        self.assertEqual(seeded["detail"]["verificationReportIds"], [REPORT_ID])
        # Artifact files exist under the standard data-dir layout.
        project_dir = self.builtin_dir()
        expected_files = [
            project_dir / "source-revisions" / BUILTIN_SOURCE_ID / "scan.json",
            project_dir / "source-revisions" / BUILTIN_SOURCE_ID / "snapshot" / "platform" / "traceweave_platform" / "sample.py",
            project_dir / "requirement-snapshots" / BUILTIN_REQUIREMENT_ID / "files" / "low.csv",
            project_dir / "evidence-revisions" / BUILTIN_EVIDENCE_ID / "trace-model.json",
            project_dir / "evidence-revisions" / BUILTIN_EVIDENCE_ID / "trace-model.extended.json",
            project_dir / "evidence-revisions" / BUILTIN_EVIDENCE_ID / "hierarchy-overlay.json",
            project_dir / "verification-reports" / REPORT_ID / "junit.xml",
            project_dir / "verification-reports" / REPORT_ID / "metadata.json",
            project_dir / "verification-reports" / REPORT_ID / "normalized.json",
        ]
        for path in expected_files:
            self.assertTrue(path.is_file(), str(path))
        # Source snapshot digest matches engine self_digest snapshot_digest.
        self.assertEqual(snapshot_source_digest(project_dir / "source-revisions" / BUILTIN_SOURCE_ID / "snapshot"), snapshot_source_digest(self.bundle_v1 / "source"))
        # No staging/tmp leftovers.
        self.assertEqual(list((self.data_dir / "tmp").iterdir()), [])
        evidence_bytes = (project_dir / "evidence-revisions" / BUILTIN_EVIDENCE_ID / "trace-model.json").read_bytes()

        # ---- idempotent restart: same seed, no changes, no duplicate audit
        before_files = tree_snapshot(project_dir)
        self.start_builtin(self.bundle_v1)
        self.assertEqual(self.service.builtin_status["reason"], "up_to_date")
        self.assertIs(self.service.builtin_status["seeded"], False)
        listed2 = self.request("GET", "/api/projects").json()["projects"]
        self.assertEqual([p["id"] for p in listed2], [BUILTIN_PROJECT_ID])
        detail2 = self.detail(BUILTIN_PROJECT_ID)
        self.assertEqual([e["action"] for e in detail2["audit"]].count("builtin_project_seeded"), 1)
        self.assertNotIn("builtin_project_upgraded", [e["action"] for e in detail2["audit"]])
        self.assertEqual(tree_snapshot(project_dir), before_files)
        self.assertEqual((project_dir / "evidence-revisions" / BUILTIN_EVIDENCE_ID / "trace-model.json").read_bytes(), evidence_bytes)
        self.assertEqual(list((self.data_dir / "tmp").iterdir()), [])

    def test_list_orders_builtin_first_and_normal_projects_are_writable_flags(self) -> None:
        self.start_builtin(self.bundle_v1, start_workers=True)
        first_user = self.create_project("用户项目 A")
        time.sleep(0.02)
        second_user = self.create_project("用户项目 B")
        listed = self.request("GET", "/api/projects").json()["projects"]
        self.assertEqual([p["id"] for p in listed], [BUILTIN_PROJECT_ID, second_user["id"], first_user["id"]])
        for user in (first_user, second_user):
            self.assertIs(user["builtin"], False)
            self.assertIs(user["readOnly"], False)
            self.assertIsNone(user["builtinKey"])
            detail = self.detail(user["id"])
            self.assertIs(detail["project"]["builtin"], False)
            self.assertIs(detail["project"]["readOnly"], False)
            self.assertIsNone(detail["project"]["builtinKey"])
            self.assertEqual(detail["verificationReports"], [])
        # Writing to a normal project still works while builtin is present.
        snap = self.import_snapshot_ok(first_user["id"])
        self.assertEqual(snap["status"], "staged")
        self.assertEqual(self.import_source_ok(first_user["id"])["sourceRevision"]["status"], "queued")
        # Normal projects can also be copied; flags stay false and it is a deep copy.
        copied = self.request("POST", f"/api/projects/{second_user['id']}/copy", {})
        self.assertEqual(copied.status, 201, copied.text[:400])
        clone = copied.json()["project"]
        self.assertIs(clone["builtin"], False)
        self.assertIs(clone["readOnly"], False)
        self.assertIsNone(clone["builtinKey"])
        self.assertEqual(self.request("GET", "/api/projects").json()["projects"][0]["id"], BUILTIN_PROJECT_ID)

    def test_upgrade_replaces_only_builtin_data_and_keeps_user_projects_and_audit(self) -> None:
        self.start_builtin(self.bundle_v1)
        user = self.create_project("用户的不可动项目", description="user owned")
        user_id = user["id"]
        self.import_snapshot_ok(user_id)
        time.sleep(0.02)
        before_user = self.detail(user_id)
        # Simulate stale artifacts from the old seed (must disappear on upgrade).
        stale = self.builtin_dir() / "evidence-revisions" / BUILTIN_EVIDENCE_ID / "stale-old-seed.txt"
        stale.write_text("stale", encoding="utf-8")
        old_audit_count = len(self.detail(BUILTIN_PROJECT_ID)["audit"])
        old_builtin_snapshot = tree_snapshot(self.builtin_dir())

        # Switch to the v2 bundle and restart against the same data dir.
        self.start_builtin(self.bundle_v2)
        self.assertEqual(self.service.builtin_status["reason"], "upgraded")
        self.assertIs(self.service.builtin_status["upgraded"], True)
        listed = self.request("GET", "/api/projects").json()["projects"]
        self.assertEqual([p["id"] for p in listed], [BUILTIN_PROJECT_ID, user_id])
        detail = self.detail(BUILTIN_PROJECT_ID)
        project = detail["project"]
        self.assertEqual(project["id"], BUILTIN_PROJECT_ID)
        self.assertEqual(project["description"], "内置只读自管理基线 v2（升级验证）")
        self.assertIs(project["readOnly"], True)
        ev = detail["evidenceRevisions"][0]
        self.assertEqual(ev["id"], BUILTIN_EVIDENCE_ID)
        self.assertEqual(ev["status"], "ready")
        self.assertIs(ev["isActive"], True)
        self.assertEqual(ev["summary"]["covered"], 2)
        self.assertEqual(ev["summary"]["gaps"], 0)
        self.assertEqual(ev["summary"]["coveragePct"], 100.0)
        self.assertEqual(ev["summary"]["verification"]["reportSha256"], _sha((self.bundle_v2 / f"verification-reports/{REPORT_ID}/junit.xml").read_bytes()))
        self.assertEqual(len(detail["sourceRevisions"]), 1)
        self.assertEqual(len(detail["requirementSnapshots"]), 1)
        self.assertEqual(len(detail["evidenceRevisions"]), 1)
        self.assertEqual(len(detail["verificationReports"]), 1)
        # Old builtin files/directories were wholly replaced (stale file gone).
        self.assertFalse(stale.exists())
        self.assertNotEqual(tree_snapshot(self.builtin_dir()), old_builtin_snapshot)
        self.assertIn("# TraceWeave self-management sample v2", (self.builtin_dir() / "source-revisions" / BUILTIN_SOURCE_ID / "snapshot" / "platform" / "traceweave_platform" / "sample.py").read_text(encoding="utf-8"))
        # Audit history of the builtin project is append-only: old entries kept + upgrade entry appended.
        actions = [entry["action"] for entry in detail["audit"]]
        self.assertEqual(actions.count("builtin_project_seeded"), 1)
        self.assertEqual(actions.count("builtin_project_upgraded"), 1)
        self.assertEqual(len(detail["audit"]), old_audit_count + 1)
        upgraded = [entry for entry in detail["audit"] if entry["action"] == "builtin_project_upgraded"][0]
        self.assertEqual(upgraded["detail"]["previousSeedId"], "builtin-seed-v1")
        self.assertEqual(upgraded["detail"]["seedId"], "builtin-seed-v2")
        # The user's project, its revisions, its files and its audit are untouched.
        after_user = self.detail(user_id)
        self.assertEqual(after_user, before_user)
        self.assertTrue((self.data_dir / "projects" / user_id / "requirement-snapshots").is_dir())
        self.assertEqual(self.request("GET", f"/api/projects/{user_id}/verification-reports").json()["verificationReports"], [])
        # Builtin remains usable read-only after upgrade.
        cov = self.request("GET", f"/api/projects/{BUILTIN_PROJECT_ID}/evidence-revisions/{BUILTIN_EVIDENCE_ID}/coverage")
        self.assertEqual(cov.status, 200, cov.text[:500])
        cov_json = cov.json()
        self.assertEqual(cov_json["verification"]["overallStatus"], "passed")
        self.assertEqual(cov_json["verification"]["requirements"]["TW-LLR-001"]["status"], "passed")
        self.assertEqual(cov_json["verification"]["requirements"]["TW-LLR-002"]["status"], "passed")
        self.assertEqual(cov_json["summary"]["lowLevel"]["coveragePct"], 100.0)
        self.assertEqual(cov_json["summary"]["lowLevel"]["annotated"], 2)
        self.assertEqual(list((self.data_dir / "tmp").iterdir()), [])

    def test_corrupt_or_missing_bundle_never_crashes_and_seeds_nothing(self) -> None:
        corrupt = build_bundle(self.bundles_root / "corrupt", seed_id="builtin-seed-corrupt")
        target = corrupt / "evidence" / "trace-model.extended.json"
        target.write_bytes(target.read_bytes() + b" tampered")
        service = self.start_builtin(corrupt)
        self.assertEqual(service.health()["status"], "ok")
        self.assertEqual(service.builtin_status["reason"], "invalid_assets")
        self.assertIs(service.builtin_status["seeded"], False)
        self.assertEqual(self.request("GET", "/api/projects").json()["projects"], [])
        self.assertEqual(self.request("GET", "/api/projects/missing").status, 404)
        self.assertFalse((self.data_dir / "projects" / BUILTIN_PROJECT_ID).exists())
        self.assertEqual(list((self.data_dir / "tmp").iterdir()), [])
        # The service is still fully usable for user projects.
        user = self.create_project("离线用户项目")
        self.assertIs(user["readOnly"], False)

        # Missing configured directory -> warning + no seed, still healthy.
        service = self.start_builtin(self.root / "no-such-bundle")
        self.assertEqual(service.builtin_status["reason"], "assets_missing")
        self.assertEqual([p["id"] for p in self.request("GET", "/api/projects").json()["projects"]], [user["id"]])
        self.assertEqual(service.health()["status"], "ok")

        # Manifest with wrong seed type / invalid JSON -> skipped without crash.
        broken = self.bundles_root / "broken-json"
        shutil.copytree(self.bundle_v1, broken)
        (broken / "manifest.json").write_text("{broken", encoding="utf-8")
        service = self.start_builtin(broken)
        self.assertEqual(service.builtin_status["reason"], "invalid_assets")
        self.assertEqual([p["id"] for p in self.request("GET", "/api/projects").json()["projects"]], [user["id"]])

        # A valid bundle still seeds afterwards into the same data directory.
        self.start_builtin(self.bundle_v1)
        self.assertEqual(self.service.builtin_status["reason"], "seeded")
        self.assertEqual([p["id"] for p in self.request("GET", "/api/projects").json()["projects"]], [BUILTIN_PROJECT_ID, user["id"]])

    def test_builtin_name_conflict_with_user_project_skips_instead_of_clobbering(self) -> None:
        # A user project already owns the builtin name -> seeding must fail cleanly.
        self.start_builtin(None)
        self.assertEqual(self.service.builtin_status["reason"], "not_bundled")
        user = self.create_project(BUILTIN_NAME)
        self.start_builtin(self.bundle_v1)
        self.assertEqual(self.service.builtin_status["reason"], "seed_failed")
        listed = self.request("GET", "/api/projects").json()["projects"]
        self.assertEqual([p["id"] for p in listed], [user["id"]])
        self.assertFalse((self.data_dir / "projects" / BUILTIN_PROJECT_ID).exists())
        self.assertEqual(self.detail(user["id"])["project"]["description"], "")
        self.assertEqual(list((self.data_dir / "tmp").iterdir()), [])

    # -- read-only enforcement ----------------------------------------------

    def test_readonly_enforced_for_all_write_paths_reads_and_copy_allowed(self) -> None:
        self.start_builtin(self.bundle_v1)
        pid = BUILTIN_PROJECT_ID
        before_files = tree_snapshot(self.data_dir / "projects" / pid)
        before_detail = self.detail(pid)
        xml_text = (self.bundle_v1 / f"verification-reports/{REPORT_ID}/junit.xml").read_text(encoding="utf-8")
        metadata = json.loads((self.bundle_v1 / f"verification-reports/{REPORT_ID}/metadata.json").read_text(encoding="utf-8"))
        archive_b64 = __import__("base64").b64encode(make_zip(CMAKE_SOURCE)).decode("ascii")

        def expect_readonly(resp: Any) -> None:
            err = self.assert_error(resp, 403, "BUILTIN_PROJECT_READONLY")
            self.assertEqual(err["details"], {"projectId": pid, "builtinKey": "self"})
            self.assertIn("只读", err["message"])

        expect_readonly(self.request("POST", f"/api/projects/{pid}/source-imports", {"archiveBase64": archive_b64, "archiveFilename": "repo.zip"}))
        expect_readonly(self.request("POST", f"/api/projects/{pid}/requirement-snapshots", {"label": "x", "files": {"top": {"content": "id,title,text\nA,B,C\n"}}}))
        expect_readonly(self.request("POST", f"/api/projects/{pid}/evidence-builds", {}))
        expect_readonly(self.request("POST", f"/api/projects/{pid}/evidence-builds", {"verificationReportId": REPORT_ID}))
        expect_readonly(self.request("POST", f"/api/projects/{pid}/requirement-snapshots/{BUILTIN_REQUIREMENT_ID}/activate", {}))
        expect_readonly(self.request("POST", f"/api/projects/{pid}/evidence-revisions/{BUILTIN_EVIDENCE_ID}/activate", {"actor": "mallory"}))
        expect_readonly(self.request("POST", f"/api/projects/{pid}/verification-reports", {"junitXml": xml_text, "metadata": metadata}))
        # Even an invalid report body on the builtin project is refused as read-only.
        expect_readonly(self.request("POST", f"/api/projects/{pid}/verification-reports", {}))
        # Direct service calls are protected too (not only the HTTP layer).
        for call in (
            lambda: self.service.import_source(pid, {"archiveBase64": archive_b64, "archiveFilename": "repo.zip"}),
            lambda: self.service.import_requirement_snapshot(pid, {"label": "x", "files": {"top": {"content": "id,title,text\nA,B,C\n"}}}),
            lambda: self.service.create_evidence_build(pid, {}),
            lambda: self.service.activate_requirement_snapshot(pid, BUILTIN_REQUIREMENT_ID, {}),
            lambda: self.service.activate_evidence(pid, BUILTIN_EVIDENCE_ID, {}),
            lambda: self.service.import_verification_report(pid, {"junitXml": xml_text, "metadata": metadata}),
        ):
            with self.assertRaises(Exception) as ctx:
                call()
            self.assertEqual(getattr(ctx.exception, "code", None), "BUILTIN_PROJECT_READONLY")
            self.assertEqual(getattr(ctx.exception, "status", None), 403)
        # Nothing changed: no files, no audit entries, no new revisions, active pointer intact.
        self.assertEqual(tree_snapshot(self.data_dir / "projects" / pid), before_files)
        after_detail = self.detail(pid)
        for key in ("sourceRevisions", "requirementSnapshots", "evidenceRevisions", "verificationReports", "jobs", "audit", "active", "project"):
            self.assertEqual(after_detail[key], before_detail[key], key)
        # Read-only endpoints keep working.
        self.assertEqual(self.request("GET", f"/api/projects/{pid}").status, 200)
        self.assertEqual(self.request("GET", f"/api/projects/{pid}/verification-reports").status, 200)
        self.assertEqual(self.request("GET", f"/api/projects/{pid}/verification-reports/{REPORT_ID}").status, 200)
        self.assertEqual(self.request("GET", f"/api/projects/{pid}/evidence-revisions/{BUILTIN_EVIDENCE_ID}/model").status, 200)
        cov = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{BUILTIN_EVIDENCE_ID}/coverage")
        self.assertEqual(cov.status, 200, cov.text[:400])
        self.assertIn("verification", cov.json())
        review = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{BUILTIN_EVIDENCE_ID}/review-package")
        self.assertEqual(review.status, 200, review.text[:300])
        self.assertEqual(review.headers.get("Content-Type"), "application/zip")
        # Read-only source inspection (staging only) is allowed on builtin.
        inspection = self.request("POST", f"/api/projects/{pid}/source-inspections", {"archiveBase64": archive_b64, "archiveFilename": "repo.zip"})
        self.assertEqual(inspection.status, 200, inspection.text[:400])
        self.assertIn("inspection", inspection.json())
        self.assertEqual(tree_snapshot(self.data_dir / "projects" / pid), before_files)
        self.assertEqual(self.detail(pid)["audit"], before_detail["audit"])
        self.assertEqual(list((self.data_dir / "tmp").iterdir()), [])

    # -- deep copy / writable clone -----------------------------------------

    def test_copy_builtin_is_deep_private_and_writable(self) -> None:
        self.start_builtin(self.bundle_v1)
        original_detail = self.detail(BUILTIN_PROJECT_ID)
        original_files = tree_snapshot(self.builtin_dir())
        resp = self.request("POST", f"/api/projects/{BUILTIN_PROJECT_ID}/copy", {"actor": "copier"})
        self.assertEqual(resp.status, 201, resp.text[:600])
        clone = resp.json()["project"]
        npid = clone["id"]
        self.assertNotEqual(npid, BUILTIN_PROJECT_ID)
        self.assertTrue(npid.startswith("prj_"))
        self.assertEqual(clone["name"], f"{BUILTIN_NAME} · 副本")
        self.assertEqual(clone["description"], original_detail["project"]["description"])
        self.assertIs(clone["builtin"], False)
        self.assertIs(clone["readOnly"], False)
        self.assertIsNone(clone["builtinKey"])
        self.assertTrue(clone["activeEvidenceId"].startswith("ev_"))
        self.assertNotEqual(clone["activeEvidenceId"], BUILTIN_EVIDENCE_ID)
        # Response project behaves like a normal project in list/detail.
        listed = self.request("GET", "/api/projects").json()["projects"]
        self.assertEqual([p["id"] for p in listed], [BUILTIN_PROJECT_ID, npid])
        clone_item = [p for p in listed if p["id"] == npid][0]
        self.assertIs(clone_item["builtin"], False)
        self.assertIs(clone_item["readOnly"], False)
        self.assertIsNone(clone_item["builtinKey"])
        detail = self.detail(npid)
        self.assertIs(detail["project"]["readOnly"], False)
        self.assertEqual(len(detail["sourceRevisions"]), 1)
        self.assertEqual(len(detail["requirementSnapshots"]), 1)
        self.assertEqual(len(detail["evidenceRevisions"]), 1)
        self.assertEqual(len(detail["verificationReports"]), 1)
        new_src = detail["sourceRevisions"][0]
        new_req = detail["requirementSnapshots"][0]
        new_ev = detail["evidenceRevisions"][0]
        new_rep = detail["verificationReports"][0]
        self.assertNotEqual(new_src["id"], BUILTIN_SOURCE_ID)
        self.assertNotEqual(new_req["id"], BUILTIN_REQUIREMENT_ID)
        self.assertNotEqual(new_ev["id"], BUILTIN_EVIDENCE_ID)
        self.assertNotEqual(new_rep["id"], REPORT_ID)
        self.assertEqual(new_ev["id"], clone["activeEvidenceId"])
        self.assertIs(new_ev["isActive"], True)
        self.assertEqual(new_ev["sourceRevisionId"], new_src["id"])
        self.assertEqual(new_ev["requirementSnapshotId"], new_req["id"])
        self.assertEqual(new_ev["verificationReportId"], new_rep["id"])
        self.assertEqual(new_req["status"], "active")
        self.assertEqual(new_req["label"], original_detail["requirementSnapshots"][0]["label"])
        self.assertEqual(new_req["counts"], original_detail["requirementSnapshots"][0]["counts"])
        self.assertEqual(new_src["sha256"], original_detail["sourceRevisions"][0]["sha256"])
        self.assertEqual(new_src["status"], "ready")
        self.assertEqual(new_rep["trust"], TRUST)
        self.assertEqual(new_rep["reportSha256"], original_detail["verificationReports"][0]["reportSha256"])
        self.assertEqual(new_rep["sourceDigest"], original_detail["verificationReports"][0]["sourceDigest"])
        self.assertEqual(new_rep["sourceRevisionId"], new_src["id"])
        self.assertEqual(new_ev["summary"]["verification"]["reportSha256"], new_rep["reportSha256"])
        self.assertEqual(detail["jobs"], [])
        self.assertEqual([e["action"] for e in detail["audit"]], ["project_copied"])
        copied = detail["audit"][0]
        self.assertEqual(copied["actor"], "copier")
        self.assertEqual(copied["detail"]["sourceProjectId"], BUILTIN_PROJECT_ID)
        self.assertEqual(copied["detail"]["newProjectId"], npid)
        self.assertEqual(copied["detail"]["activeEvidenceId"], new_ev["id"])
        # The new project has its own private artifact directory under its own id.
        clone_dir = self.data_dir / "projects" / npid
        self.assertTrue((clone_dir / "source-revisions" / new_src["id"] / "snapshot").is_dir())
        self.assertTrue((clone_dir / "source-revisions" / new_src["id"] / "scan.json").is_file())
        self.assertTrue((clone_dir / "requirement-snapshots" / new_req["id"] / "files" / "low.csv").is_file())
        self.assertTrue((clone_dir / "evidence-revisions" / new_ev["id"] / "trace-model.extended.json").is_file())
        self.assertTrue((clone_dir / "verification-reports" / new_rep["id"] / "junit.xml").is_file())
        # Content hashes are preserved, but no path is shared.
        original_snapshot = self.builtin_dir() / "source-revisions" / BUILTIN_SOURCE_ID
        clone_snapshot = clone_dir / "source-revisions" / new_src["id"]
        self.assertEqual(tree_snapshot(clone_snapshot), tree_snapshot(original_snapshot))
        self.assertEqual(tree_snapshot(clone_dir / "evidence-revisions" / new_ev["id"]), tree_snapshot(self.builtin_dir() / "evidence-revisions" / BUILTIN_EVIDENCE_ID))
        self.assertEqual(tree_snapshot(clone_dir / "verification-reports" / new_rep["id"]), tree_snapshot(self.builtin_dir() / "verification-reports" / REPORT_ID))
        # Builtin itself is unchanged (files, DB state, audit).
        self.assertEqual(tree_snapshot(self.builtin_dir()), original_files)
        self.assertEqual(self.detail(BUILTIN_PROJECT_ID), original_detail)

        # Second default copy gets a deterministic unique name; explicit names work; duplicates conflict.
        second = self.request("POST", f"/api/projects/{BUILTIN_PROJECT_ID}/copy", {})
        self.assertEqual(second.status, 201, second.text[:300])
        self.assertEqual(second.json()["project"]["name"], f"{BUILTIN_NAME} · 副本 2")
        self.assertNotEqual(second.json()["project"]["id"], npid)
        named = self.request("POST", f"/api/projects/{BUILTIN_PROJECT_ID}/copy", {"name": "我的自管理副本"})
        self.assertEqual(named.status, 201, named.text[:300])
        named_project = named.json()["project"]
        self.assertEqual(named_project["name"], "我的自管理副本")
        self.assertIs(named_project["readOnly"], False)
        dup = self.request("POST", f"/api/projects/{BUILTIN_PROJECT_ID}/copy", {"name": "我的自管理副本"})
        err = self.assert_error(dup, 409, "CONFLICT")
        self.assertEqual(err["details"]["conflictingProjectId"], named_project["id"])
        # Invalid copy requests.
        self.assert_error(self.request("POST", f"/api/projects/{BUILTIN_PROJECT_ID}/copy", {"bogus": 1}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", f"/api/projects/{BUILTIN_PROJECT_ID}/copy", {"name": "   "}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", f"/api/projects/{BUILTIN_PROJECT_ID}/copy", {"name": "x" * 121}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", f"/api/projects/{BUILTIN_PROJECT_ID}/copy", {"actor": "bad\nactor"}), 400, "VALIDATION_ERROR")
        self.assert_error(self.request("POST", "/api/projects/prj_missing/copy", {}), 404, "NOT_FOUND")

        # ---- the copy must not reference the original builtin directory
        original_backup = self.data_dir / "projects" / "_builtin_hidden_for_test"
        self.stop()
        # Move the original directory away and start a service that has NO bundle
        # so nothing is re-seeded; the copy must remain fully functional.
        self.data_dir.joinpath("projects", BUILTIN_PROJECT_ID).rename(original_backup)
        hidden = self.root / "no-builtin"
        hidden.mkdir(exist_ok=True)
        try:
            self.start_builtin(hidden, start_workers=True)
            self.assertEqual(self.service.builtin_status["reason"], "assets_missing")
            model = self.request("GET", f"/api/projects/{npid}/evidence-revisions/{new_ev['id']}/model")
            self.assertEqual(model.status, 200, model.text[:300])
            self.assertNotIn(str(original_backup), model.text)
            cov = self.request("GET", f"/api/projects/{npid}/evidence-revisions/{new_ev['id']}/coverage")
            self.assertEqual(cov.status, 200, cov.text[:400])
            self.assertEqual(cov.json()["verification"]["overallStatus"], "passed")
            review = self.request("GET", f"/api/projects/{npid}/evidence-revisions/{new_ev['id']}/review-package")
            self.assertEqual(review.status, 200, review.text[:300])
            self.assertEqual(self.request("GET", f"/api/projects/{npid}/verification-reports/{new_rep['id']}").status, 200)

            # ---- the copy is writable: new report import, build with report, activation
            snapshot_dir = clone_dir / "source-revisions" / new_src["id"] / "snapshot"
            digest = snapshot_source_digest(snapshot_dir)
            new_xml = (
                '<?xml version="1.0" encoding="utf-8"?><testsuites name="copy-ci">'
                f'<testsuite name="s"><testcase classname="{TEST_CLASS}" name="test_alpha" time="0.1"/>'
                f'<testsuite name="inner"><testcase classname="{TEST_CLASS}" name="test_beta" time="0.2"><failure message="failed">assert 1 == 2</failure></testcase></testsuite></testsuite></testsuites>'
            )
            from traceweave_platform.verification import VERIFICATION_METADATA_SCHEMA

            new_meta = {
                "schemaVersion": VERIFICATION_METADATA_SCHEMA,
                "repository": "zzkluck/suzhi_req_tracer",
                "commit": "d" * 40,
                "ref": "refs/heads/feature/copy",
                "workflow": "ci.yml",
                "runId": "42",
                "runAttempt": "2",
                "job": "python-core (3.12)",
                "producer": "github-actions",
                "generatedAt": "2026-12-22T13:00:00Z",
                "runnerOs": "Linux",
                "pythonVersion": "3.12.7",
                "sourceDigest": digest,
                "junit": {"filename": "junit-copy.xml", "sha256": _sha(new_xml.encode("utf-8"))},
            }
            imported = self.request("POST", f"/api/projects/{npid}/verification-reports", {"junitXml": new_xml, "metadata": new_meta, "actor": "copy-user"})
            self.assertEqual(imported.status, 201, imported.text[:500])
            new_report = imported.json()["verificationReport"]
            self.assertEqual(new_report["createdBy"], "copy-user")
            self.assertEqual(new_report["counts"], {"total": 2, "passed": 1, "failed": 1, "error": 0, "skipped": 0})
            # Build + activate new evidence on the writable clone.
            build = self.request("POST", f"/api/projects/{npid}/evidence-builds", {"verificationReportId": new_report["id"], "actor": "copy-user"})
            self.assertEqual(build.status, 202, build.text[:500])
            build_payload = build.json()
            job = self.wait_job(build_payload["job"]["id"])
            self.assertEqual(job["status"], "succeeded", job)
            new_eid = build_payload["evidenceRevision"]["id"]
            built_ev = self.request("GET", f"/api/projects/{npid}/evidence-revisions/{new_eid}").json()["evidenceRevision"]
            self.assertEqual(built_ev["status"], "ready")
            self.assertEqual(built_ev["verificationReportId"], new_report["id"])
            self.assertEqual(built_ev["summary"]["verification"]["overallStatus"], "failed")
            self.assertEqual(built_ev["summary"]["verification"]["reportSha256"], new_report["reportSha256"])
            self.assertEqual(self.fake.verification_runs[-1]["reportSha256"], new_report["reportSha256"])
            activated = self.request("POST", f"/api/projects/{npid}/evidence-revisions/{new_eid}/activate", {"actor": "copy-user"})
            self.assertEqual(activated.status, 200, activated.text[:400])
            self.assertEqual(activated.json()["project"]["active"]["evidenceRevisionId"], new_eid)
            self.assertEqual(self.request("GET", f"/api/projects/{npid}").json()["active"]["evidenceRevisionId"], new_eid)
            # Original builtin project row is still there (though its directory was hidden) and untouched.
            original_now = self.detail(BUILTIN_PROJECT_ID)
            self.assertEqual(original_now, original_detail)
        finally:
            self.stop()
            if (self.data_dir / "projects" / BUILTIN_PROJECT_ID).exists():
                shutil.rmtree(self.data_dir / "projects" / BUILTIN_PROJECT_ID)
            original_backup.rename(self.data_dir / "projects" / BUILTIN_PROJECT_ID)

    def test_copy_missing_source_artifact_fails_cleanly(self) -> None:
        self.start_builtin(self.bundle_v1)
        # Remove the builtin evidence artifact and copy -> 409, no new project/files.
        shutil.rmtree(self.builtin_dir() / "evidence-revisions" / BUILTIN_EVIDENCE_ID)
        resp = self.request("POST", f"/api/projects/{BUILTIN_PROJECT_ID}/copy", {})
        err = self.assert_error(resp, 409, "CONFLICT")
        self.assertEqual(err["details"]["artifact"], "evidence-revision")
        listed = self.request("GET", "/api/projects").json()["projects"]
        self.assertEqual([p["id"] for p in listed], [BUILTIN_PROJECT_ID])
        self.assertEqual(sorted(p.name for p in (self.data_dir / "projects").iterdir()), [BUILTIN_PROJECT_ID])
        self.assertEqual(list((self.data_dir / "tmp").iterdir()), [])

    def test_builtin_evidence_is_consistent_for_coverage_and_review_package(self) -> None:
        self.start_builtin(self.bundle_v1)
        pid = BUILTIN_PROJECT_ID
        cov = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{BUILTIN_EVIDENCE_ID}/coverage")
        self.assertEqual(cov.status, 200, cov.text[:500])
        data = cov.json()
        top = data["verification"]
        self.assertEqual(top["trust"], TRUST)
        self.assertEqual(top["overallStatus"], "passed")
        self.assertEqual(top["counts"]["requirements"], {"total": 4, "passed": 2, "failed": 0, "pending": 0, "unmapped": 2, "no-tests": 0, "not-collected": 0})
        by_id = {row["id"]: row for row in data["rows"]}
        self.assertEqual(by_id["TW-TOP-001"]["verification"]["status"], "unmapped")
        self.assertEqual(by_id["TW-HLR-001"]["verification"]["status"], "unmapped")
        self.assertEqual(by_id["TW-LLR-001"]["verification"]["status"], "passed")
        self.assertEqual(by_id["TW-LLR-002"]["verification"]["status"], "passed")
        self.assertEqual(by_id["TW-LLR-001"]["verification"]["testIds"], [f"{TEST_CLASS}::test_tw_llr_001_passes"])
        self.assertEqual(by_id["TW-LLR-002"]["verification"]["tests"][0]["status"], "passed")
        # A–E annotation coverage unchanged by verification.
        self.assertEqual(data["summary"]["lowLevel"]["annotated"], 1)
        self.assertEqual(data["summary"]["lowLevel"]["gaps"], 1)
        self.assertEqual(data["summary"]["lowLevel"]["coveragePct"], 50.0)
        self.assertEqual(data["summary"]["validLocations"], 1)
        # Review package: valid, trust declared, no source code or raw logs.
        review = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{BUILTIN_EVIDENCE_ID}/review-package")
        self.assertEqual(review.status, 200, review.text[:300])
        from traceweave_platform.review_package import verify_review_package

        verified = verify_review_package(review.raw)
        self.assertIs(verified["ok"], True)
        manifest = verified["manifest"]
        self.assertEqual(manifest["verification"]["trust"], TRUST)
        self.assertEqual(manifest["verification"]["overallStatus"], "passed")
        self.assertEqual(manifest["verification"]["summary"]["passedRequirements"], ["TW-LLR-001", "TW-LLR-002"])
        self.assertIs(manifest["verification"]["signatureVerified"], False)
        with zipfile.ZipFile(io.BytesIO(review.raw)) as archive:
            html_text = archive.read("summary.html").decode("utf-8")
            packaged = json.loads(archive.read("trace-model.extended.json").decode("utf-8"))
        self.assertEqual(packaged["codeContents"], {})
        self.assertIn('id="verification-title"', html_text)
        self.assertIn("self-reported-ci-artifact", html_text)
        self.assertIn(manifest["verification"]["reportSha256"], html_text)
        self.assertIn("TW-LLR-001", html_text)


class RealBuiltinAssetFlowTests(unittest.TestCase):
    """Generate a builtin bundle from a real engine build and exercise seed -> copy -> rebuild.

    This mirrors how the release asset is produced (real ingestion/engine with
    ``--verification-run`` + ``--verification-workspace``), then verifies the
    bundled baseline can be seeded, read, deep-copied and rebuilt on the copy
    using the real pipeline.  No CMake configure is required.
    """

    @classmethod
    def setUpClass(cls) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        cls.repo_root = repo_root
        for name in ("platform", "engine", "hierarchy", "project_import"):
            candidate = str(repo_root / name)
            if candidate not in sys.path:
                sys.path.insert(0, candidate)
        try:
            from traceweave_platform.ingestion import build_evidence_bundle as real_build
            from traceweave_platform.pipeline import RealPipeline
            from traceweave_engine.self_digest import snapshot_digest
        except Exception as exc:  # pragma: no cover - optional in sparse checkouts
            raise unittest.SkipTest(f"real engine/ingestion not importable: {type(exc).__name__}")
        cls.real_build = staticmethod(real_build)
        cls.RealPipeline = RealPipeline
        cls.engine_snapshot_digest = staticmethod(snapshot_digest)

    def test_real_engine_builtin_bundle_seed_copy_rebuild(self) -> None:
        repo = self.repo_root
        with tempfile.TemporaryDirectory(prefix="tw-real-builtin-") as tmp:
            root = Path(tmp)
            bundle = root / "bundle"
            bundle.mkdir()
            src = bundle / "source"
            shutil.copytree(repo / "examples" / "cmake-adm", src)
            (src / "tests").mkdir(exist_ok=True)
            (src / "tests" / "test_adm_verify.py").write_text(
                "class TestAdm:\n"
                "    def test_alpha(self):\n"
                '        """@verifies SSY-LLR-001"""\n'
                "        assert True\n"
                "\n"
                "    def test_beta(self):\n"
                '        """@verifies SSY-LLR-002"""\n'
                "        assert True\n",
                encoding="utf-8",
            )
            digest = self.engine_snapshot_digest(src)
            junit_xml = make_junit(
                [
                    ("test_alpha", "", {"classname": "tests/test_adm_verify.py::TestAdm", "time": "0.12"}),
                    (
                        "test_beta",
                        '<failure message="assertion failed at /home/alice/x.py:3">assert 1 == 2</failure>',
                        {"classname": "tests/test_adm_verify.py::TestAdm", "time": "0.34"},
                    ),
                ],
                root="testsuite",
            ).replace("</testsuite>", "<system-out>RAW_STDOUT_MARKER_BUILTIN</system-out></testsuite>")
            junit_bytes = junit_xml.encode("utf-8")
            metadata = make_metadata(junit_bytes, digest, repository="zzkluck/suzhi_req_tracer")
            built = build_verification_run(junit_bytes, metadata)
            run = built["run"]
            scan = copy.deepcopy(json.loads((repo / "project_import/build/demo/scan-adm-core.json").read_text(encoding="utf-8")))
            scan["sources"].append({"file": "tests/test_adm_verify.py", "included": False, "scope": "test", "reason": "excluded:test-target"})
            req_paths = {
                "top": repo / "examples/multi-level-adm/requirements/TOP_Snapshot.doors.csv",
                "high": repo / "examples/multi-level-adm/requirements/HLR_Snapshot.doors.csv",
                "low": repo / "examples/cmake-adm/requirements/LLR_Snapshot.doors.csv",
                "links": repo / "examples/multi-level-adm/requirements/TRACE_LINKS.doors.csv",
            }
            out = bundle / "evidence"
            out.mkdir()
            summary = self.real_build(
                source_dir=src,
                scan=scan,
                requirement_files=req_paths,
                out_dir=out,
                project_name="真实自管理基线",
                baseline="BL-REAL",
                generated_at="2026-12-22T12:00:00Z",
                verification_run=run,
            )
            extended = json.loads((out / "trace-model.extended.json").read_text(encoding="utf-8"))
            self.assertEqual(extended["verification"]["summary"]["passedRequirements"], ["SSY-LLR-001"])
            self.assertEqual(extended["verification"]["summary"]["failedRequirements"], ["SSY-LLR-002"])
            self.assertEqual(extended["verification"]["run"]["reportSha256"], built["junitSha256"])
            # requirement snapshot copies + files metadata
            req_dir = bundle / "requirements" / "files"
            req_dir.mkdir(parents=True)
            files_meta = []
            for role, path in req_paths.items():
                data = path.read_bytes()
                (req_dir / f"{role}.csv").write_bytes(data)
                files_meta.append(
                    {
                        "role": role, "filename": f"{role}.csv", "sha256": _sha(data), "format": "doors",
                        "storedSha256": _sha(data), "storedBytes": len(data),
                    }
                )
            rep_dir = bundle / "verification-reports" / REPORT_ID
            rep_dir.mkdir(parents=True)
            (rep_dir / "junit.xml").write_bytes(junit_bytes)
            (rep_dir / "metadata.json").write_bytes(built["metadataBytes"])
            (rep_dir / "normalized.json").write_bytes(built["normalizedBytes"])
            (bundle / "scan.json").write_text(json.dumps(scan, ensure_ascii=False, indent=2), encoding="utf-8")
            listed = []
            for path in sorted(bundle.rglob("*")):
                if path.is_file():
                    rel = path.relative_to(bundle).as_posix()
                    data = path.read_bytes()
                    listed.append({"path": rel, "sha256": _sha(data), "sizeBytes": len(data)})
            manifest = {
                "schemaVersion": BUILTIN_SCHEMA_VERSION,
                "seedId": "real-builtin-flow-v1",
                "builtinKey": "self",
                "project": {
                    "id": BUILTIN_PROJECT_ID, "name": "真实引擎自管理基线（测试）", "description": "真实引擎产物作为内置资产",
                    "idPattern": None, "createdAt": TS, "updatedAt": TS,
                },
                "sourceRevision": {
                    "id": BUILTIN_SOURCE_ID, "displayName": "ADM 真实源码基线", "filename": "real-self-source",
                    "sha256": digest[len("sha256:"):], "preset": None, "configName": None, "buildType": None,
                    "generator": None, "cmakeVersion": None, "createdAt": TS, "updatedAt": TS,
                    "snapshotDir": "source", "scanFile": "scan.json", "snapshotDigest": digest, "summary": scan["summary"],
                },
                "requirementSnapshot": {
                    "id": BUILTIN_REQUIREMENT_ID, "label": "ADM 真实需求基线", "baseline": "BL-REAL", "status": "active",
                    "createdAt": TS, "updatedAt": TS, "dir": "requirements",
                    "counts": {"top": 4, "high": 8, "low": 12, "links": 25}, "files": files_meta,
                },
                "evidenceRevision": {
                    "id": BUILTIN_EVIDENCE_ID, "createdAt": TS, "updatedAt": TS, "dir": "evidence", "summary": summary,
                },
                "verificationReports": [
                    {
                        "id": REPORT_ID, "createdAt": TS, "createdBy": "builtin", "sourceRevisionId": BUILTIN_SOURCE_ID,
                        "junitFile": f"verification-reports/{REPORT_ID}/junit.xml",
                        "metadataFile": f"verification-reports/{REPORT_ID}/metadata.json",
                        "normalizedFile": f"verification-reports/{REPORT_ID}/normalized.json",
                    }
                ],
                "files": listed,
            }
            (bundle / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            loaded = load_builtin_manifest(bundle)
            self.assertEqual(loaded["seedId"], "real-builtin-flow-v1")
            self.assertEqual(len(loaded["verificationReports"]), 1)

            service = PlatformService(
                PlatformConfig(data_dir=root / "data", studio_dist=root / "studio", console_dir=root / "console", builtin_dir=bundle),
                pipeline=self.RealPipeline(),
                start_workers=False,
            )
            try:
                self.assertEqual(service.builtin_status["reason"], "seeded")
                detail = service.project_detail(BUILTIN_PROJECT_ID)
                ev = detail["evidenceRevisions"][0]
                self.assertEqual(ev["summary"]["requirements"], 12)
                self.assertEqual(ev["summary"]["coveragePct"], 83.3)
                self.assertEqual(ev["summary"]["verification"]["overallStatus"], "failed")
                self.assertEqual(ev["verificationReportId"], REPORT_ID)
                cov = service.coverage_workbench(BUILTIN_PROJECT_ID, BUILTIN_EVIDENCE_ID)
                self.assertEqual(cov["verification"]["overallStatus"], "failed")
                rows = {row["id"]: row for row in cov["rows"]}
                self.assertEqual(rows["SSY-LLR-001"]["verification"]["status"], "passed")
                self.assertEqual(rows["SSY-LLR-002"]["verification"]["status"], "failed")
                self.assertEqual(cov["summary"]["lowLevel"]["coveragePct"], 83.3)
                package, _name = service.review_package(BUILTIN_PROJECT_ID, BUILTIN_EVIDENCE_ID)
                verified = verify_review_package(package)
                self.assertIs(verified["ok"], True)
                self.assertEqual(verified["manifest"]["verification"]["trust"], TRUST)
                self.assertEqual(verified["manifest"]["verification"]["reportSha256"], built["junitSha256"])
                # Deep copy with the real pipeline, then rebuild + activate on the copy.
                clone = service.copy_project(BUILTIN_PROJECT_ID, {"actor": "probe"})["project"]
                self.assertIs(clone["readOnly"], False)
                clone_detail = service.project_detail(clone["id"])
                copied_report_id = clone_detail["verificationReports"][0]["id"]
                self.assertNotEqual(copied_report_id, REPORT_ID)
                build = service.create_evidence_build(clone["id"], {"verificationReportId": copied_report_id, "actor": "probe"})
                job_id = build["job"]["id"]
                service.run_job(job_id)
                job = service.get_job(job_id)
                self.assertEqual(job["status"], "succeeded", job)
                new_eid = build["evidenceRevision"]["id"]
                rebuilt = service.get_evidence_revision(clone["id"], new_eid)["evidenceRevision"]
                self.assertEqual(rebuilt["status"], "ready")
                self.assertEqual(rebuilt["summary"]["verification"]["overallStatus"], "failed")
                rebuilt_model = json.loads(service.get_evidence_model(clone["id"], new_eid)[0])
                self.assertEqual(rebuilt_model["verification"]["summary"]["passedRequirements"], ["SSY-LLR-001"])
                self.assertEqual(rebuilt_model["verification"]["summary"]["failedRequirements"], ["SSY-LLR-002"])
                self.assertNotIn("tests/test_adm_verify.py", rebuilt_model["codeContents"])
                rebuilt_cov = service.coverage_workbench(clone["id"], new_eid)
                rebuilt_rows = {row["id"]: row for row in rebuilt_cov["rows"]}
                self.assertEqual(rebuilt_rows["SSY-LLR-001"]["verification"]["status"], "passed")
                self.assertEqual(rebuilt_rows["SSY-LLR-002"]["verification"]["status"], "failed")
                self.assertEqual(rebuilt_cov["summary"]["lowLevel"]["coveragePct"], 83.3)
                activated = service.activate_evidence(clone["id"], new_eid, {"actor": "probe"})
                self.assertEqual(activated["project"]["active"]["evidenceRevisionId"], new_eid)
                rebuilt_package, _ = service.review_package(clone["id"], new_eid)
                self.assertIs(verify_review_package(rebuilt_package)["ok"], True)
                # Original builtin remains read-only and unchanged.
                self.assertEqual(service.project_detail(BUILTIN_PROJECT_ID), detail)
            finally:
                service.close()


if __name__ == "__main__":
    unittest.main()
