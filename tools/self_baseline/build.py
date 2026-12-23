#!/usr/bin/env python3
"""Build the bundled, read-only TraceWeave self-management baseline.

The inputs are the Git-tracked self requirements, the platform's own source
and test files, and the JUnit XML + source metadata produced by GitHub Actions.
The evidence bundle is created through the real platform ingestion/engine/
hierarchy path. Nothing is fetched from the network here; pass downloaded CI
artifacts explicitly.

This tool is run by maintainers after CI has passed on the frozen self-input
tree. It is deliberately outside ``traceweave_engine.self_digest``'s input
selection so the generator itself does not change the digest it verifies.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "engine"
PLATFORM = ROOT / "platform"
IMPORTER = ROOT / "project_import"
HIERARCHY = ROOT / "hierarchy"
for item in (ENGINE, PLATFORM, IMPORTER, HIERARCHY):
    if str(item) not in sys.path:
        sys.path.insert(0, str(item))

from traceweave_engine.self_digest import source_digest, snapshot_files  # noqa: E402
from traceweave_platform.ingestion import normalize_requirement_inputs, validate_requirements  # noqa: E402
from traceweave_platform.ingestion.build import build_evidence_bundle  # noqa: E402
from traceweave_platform.service import normalize_evidence_summary  # noqa: E402
from traceweave_platform.verification import build_verification_run  # noqa: E402

PROJECT_NAME = "TraceWeave 平台自管理基线（内置）"
PROJECT_DESCRIPTION = (
    "随包内置的只读自管理基线：以 Git 受控的平台自身 TOP/HLR/LLR、Python/JS/TS "
    "生产 @satisfies 锚点、测试 @verifies 映射和真实 GitHub Actions JUnit 结果为输入，"
    "由平台真实 ingestion/engine/hierarchy 链路生成。CI 报告为自报工件，平台核验格式、"
    "哈希与内容摘要，不验证签发者或独立性；不是认证、适航批准或 TQ-5 资格证据。"
)
BASELINE = "TW-SELF-1.0"
PRODUCTION_PREFIXES = (
    "platform/traceweave_platform/",
    "engine/traceweave_engine/",
    "hierarchy/tw_hierarchy/",
    "project_import/traceweave_import/",
    "packaging/platform_pilot/",
    "platform/console/",
    "studio/src/",
)
CODE_SUFFIXES = (".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx")


class BuildError(RuntimeError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise BuildError(f"{path} must contain a JSON object")
    return value


def _is_included_source(rel: str) -> bool:
    if not rel.endswith(CODE_SUFFIXES):
        return False
    if not rel.startswith(PRODUCTION_PREFIXES):
        return False
    if "/tests/" in f"/{rel}/" or "/test_" in rel or rel.startswith("packaging/platform_pilot/tests/"):
        return False
    return True


def build_scan(snapshot_root: Path, *, generated_at: str) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    included = 0
    for path in sorted(p for p in snapshot_root.rglob("*") if p.is_file()):
        rel = path.relative_to(snapshot_root).as_posix()
        if _is_included_source(rel):
            included += 1
            entries.append({"file": rel, "included": True, "scope": "production", "generated": False})
        else:
            reason = "excluded:test" if "/tests/" in f"/{rel}/" or "/test_" in rel else "excluded:not-production-source"
            entries.append({"file": rel, "included": False, "scope": "excluded", "reason": reason})
    return {
        "schemaVersion": "traceweave.project-scan/v1",
        "generatedAt": generated_at,
        "project": {
            "name": PROJECT_NAME,
            "description": "平台自管理代码/测试快照（离线基线，无 CMake configure）",
            "sourceDir": ".",
        },
        "cmake": {"version": None, "generator": "self-managed-source-snapshot", "buildType": None, "preset": None},
        "summary": {
            "targetsTotal": 0,
            "targetsIncluded": 0,
            "translationUnits": 0,
            "headers": 0,
            "generated": 0,
            "excluded": 0,
            "uniqueSourceFiles": included,
        },
        "sources": entries,
    }


def _write_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _materialize_committed_tree(repo_root: Path, work_dir: Path) -> tuple[Path, str]:
    """Extract the committed ``HEAD`` tree bytes used by CI, independent of CRLF.

    CI checks out exact Git blobs. A Windows workstation can have CRLF bytes in
    its working tree for the same files, so digesting ``repo_root`` directly
    would falsely reject a real CI report. ``git archive`` materializes the
    committed blobs, and the digest is computed over that frozen tree.
    """

    try:
        head = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--verify", "HEAD^{commit}"],
            check=True, capture_output=True, text=True, encoding="utf-8",
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise BuildError("cannot resolve committed Git HEAD for self snapshot") from exc
    if len(head) != 40 or any(ch not in "0123456789abcdef" for ch in head):
        raise BuildError("committed Git HEAD is not a 40-character lowercase SHA-1")
    archive = work_dir / "committed-tree.tar"
    try:
        subprocess.run(
            ["git", "-C", str(repo_root), "archive", "--format=tar", f"--output={archive}", head],
            check=True, capture_output=True, text=True, encoding="utf-8",
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise BuildError("cannot materialize committed Git tree with git archive") from exc
    tree = work_dir / "committed-tree"
    tree.mkdir()
    try:
        with tarfile.open(archive, "r:") as handle:
            for member in handle.getmembers():
                pure = PurePosixPath(member.name)
                if pure.is_absolute() or ".." in pure.parts or not pure.parts:
                    raise BuildError(f"unsafe Git archive member: {member.name!r}")
                target = tree.joinpath(*pure.parts)
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                elif member.isfile():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    extracted = handle.extractfile(member)
                    if extracted is None:
                        raise BuildError(f"cannot read Git archive member: {member.name!r}")
                    target.write_bytes(extracted.read())
                else:
                    raise BuildError(f"unsupported Git archive member type: {member.name!r}")
    except (OSError, tarfile.TarError) as exc:
        raise BuildError("cannot extract committed Git tree") from exc
    return tree, head


def generate(*, junit_path: Path, metadata_path: Path, out_dir: Path, work_dir: Path) -> dict[str, Any]:
    repo_root = ROOT.resolve()
    junit_bytes = junit_path.read_bytes()
    metadata = _read_json(metadata_path)
    built = build_verification_run(junit_bytes, metadata)
    run = built["run"]
    metadata_bytes = built["metadataBytes"]
    normalized_bytes = built["normalizedBytes"]
    generated_at = str(metadata["generatedAt"])
    # Validate ISO UTC used by platform timestamps.
    try:
        datetime.strptime(generated_at.replace("Z", "+00:00"), "%Y-%m-%dT%H:%M:%S.%f%z")
    except ValueError:
        datetime.strptime(generated_at.replace("Z", "+00:00"), "%Y-%m-%dT%H:%M:%S%z")

    work_dir = work_dir.resolve()
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True)
    tmp = work_dir / "tmp"
    tmp.mkdir()
    prior_tempdir = tempfile.tempdir
    tempfile.tempdir = str(tmp)
    os.environ.setdefault("PYTHONPATH", os.pathsep.join(str(p) for p in (ENGINE, PLATFORM, IMPORTER, HIERARCHY)))

    out_dir = out_dir.resolve()
    staging = out_dir.parent / (out_dir.name + ".staging")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        frozen_tree, head = _materialize_committed_tree(repo_root, work_dir)
        expected_digest = source_digest(frozen_tree)
        declared_digest = metadata.get("sourceDigest")
        if declared_digest != expected_digest:
            raise BuildError(
                "CI metadata sourceDigest does not match committed HEAD self inputs: "
                f"declared={declared_digest!r} committed={expected_digest!r} commit={head!r}. "
                "Commit the final self inputs and run CI on that commit."
            )
        source_dir = staging / "source"
        snapshot_files(frozen_tree, source_dir)
        if source_digest(frozen_tree) != expected_digest:
            raise BuildError("committed self inputs changed while generating the baseline")
        scan = build_scan(source_dir, generated_at=generated_at)
        scan_bytes = (json.dumps(scan, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        _write_file(staging / "scan.json", scan_bytes)

        # Raw simplified/legacy requirements are canonicalized through the same
        # normalizer the live platform uses before storage.
        raw_requirements = {
            "top": (frozen_tree / "requirements/self/TOP.csv").read_bytes(),
            "high": (frozen_tree / "requirements/self/HLR.csv").read_bytes(),
            "low": (frozen_tree / "requirements/self/LLR.csv").read_bytes(),
            "links": (frozen_tree / "requirements/self/links.csv").read_bytes(),
        }
        normalized = normalize_requirement_inputs(raw_requirements)
        canonical_files: dict[str, bytes] = normalized["files"]
        validation = validate_requirements(canonical_files)
        counts = validation["counts"]
        req_paths: dict[str, Path] = {}
        req_files_meta: list[dict[str, Any]] = []
        for role in ("top", "high", "low", "links"):
            data = canonical_files[role]
            rel = f"files/{role}.csv"
            target = staging / "requirements" / rel
            _write_file(target, data)
            req_paths[role] = target
            req_files_meta.append(
                {
                    "role": role,
                    "filename": f"{role}.csv",
                    "sha256": sha256_bytes(raw_requirements[role]),
                    "bytes": len(raw_requirements[role]),
                    "format": normalized["formats"][role],
                    "storedSha256": sha256_bytes(data),
                    "storedBytes": len(data),
                }
            )

        report_rel = "verification-reports/ver_builtin_self"
        _write_file(staging / report_rel / "junit.xml", junit_bytes)
        _write_file(staging / report_rel / "metadata.json", metadata_bytes)
        _write_file(staging / report_rel / "normalized.json", normalized_bytes)

        bundle = build_evidence_bundle(
            source_dir=source_dir,
            scan=scan,
            requirement_files=req_paths,
            out_dir=staging / "evidence",
            project_name=PROJECT_NAME,
            baseline=BASELINE,
            generated_at=generated_at,
            verification_run=run,
        )
        base = _read_json(staging / "evidence/trace-model.json")
        if base.get("demo") is not False:
            raise BuildError("real self baseline must have demo=false")
        verification = base.get("verification")
        if not isinstance(verification, dict):
            raise BuildError("generated self base model lacks a verification block")
        summary = normalize_evidence_summary(bundle, base)

        seed_material = (
            expected_digest
            + sha256_bytes(junit_bytes)
            + sha256_bytes(metadata_bytes)
            + BASELINE
        ).encode("utf-8")
        seed_id = "self-" + sha256_bytes(seed_material)[:24]
        source_size = sum(p.stat().st_size for p in source_dir.rglob("*") if p.is_file())
        manifest: dict[str, Any] = {
            "schemaVersion": "traceweave.builtin-self-project/v1",
            "seedId": seed_id,
            "builtinKey": "self",
            "project": {
                "id": "prj_builtin_self",
                "name": PROJECT_NAME,
                "description": PROJECT_DESCRIPTION,
                "idPattern": None,
                "createdAt": generated_at,
                "updatedAt": generated_at,
            },
            "sourceRevision": {
                "id": "src_builtin_self",
                "displayName": "平台自管理源码与测试基线",
                "filename": "traceweave-self-source.snapshot",
                "sha256": expected_digest[len("sha256:"):],
                "sizeBytes": source_size,
                "preset": "builtin-self",
                "configName": None,
                "buildType": None,
                "generator": "self-managed-source-snapshot",
                "cmakeVersion": None,
                "createdAt": generated_at,
                "updatedAt": generated_at,
                "snapshotDir": "source",
                "scanFile": "scan.json",
                "snapshotDigest": expected_digest,
                "summary": scan["summary"],
            },
            "requirementSnapshot": {
                "id": "req_builtin_self",
                "label": "平台自管理需求基线（TOP 9 / HLR 31 / LLR 169）",
                "baseline": BASELINE,
                "status": "active",
                "createdAt": generated_at,
                "updatedAt": generated_at,
                "dir": "requirements",
                "counts": counts,
                "files": req_files_meta,
            },
            "evidenceRevision": {
                "id": "ev_builtin_self",
                "createdAt": generated_at,
                "updatedAt": generated_at,
                "dir": "evidence",
                "summary": summary,
            },
            "verificationReports": [
                {
                    "id": "ver_builtin_self",
                    "createdAt": generated_at,
                    "createdBy": "builtin-ci-import",
                    "sourceRevisionId": "src_builtin_self",
                    "junitFile": report_rel + "/junit.xml",
                    "metadataFile": report_rel + "/metadata.json",
                    "normalizedFile": report_rel + "/normalized.json",
                }
            ],
        }
        files = []
        for path in sorted(p for p in staging.rglob("*") if p.is_file()):
            data = path.read_bytes()
            files.append(
                {
                    "path": path.relative_to(staging).as_posix(),
                    "sha256": sha256_bytes(data),
                    "sizeBytes": len(data),
                }
            )
        manifest["files"] = files
        manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        _write_file(staging / "manifest.json", manifest_bytes)
        if out_dir.exists():
            shutil.rmtree(out_dir)
        os.replace(staging, out_dir)
    except BaseException:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        tempfile.tempdir = prior_tempdir
        shutil.rmtree(work_dir, ignore_errors=True)

    vs = verification["summary"]
    result = {
        "seedId": seed_id,
        "outDir": str(out_dir),
        "sourceDigest": expected_digest,
        "junitSha256": sha256_bytes(junit_bytes),
        "metadataSha256": sha256_bytes(metadata_bytes),
        "ci": {
            "repository": metadata.get("repository"),
            "commit": metadata.get("commit"),
            "runId": metadata.get("runId"),
            "workflow": metadata.get("workflow"),
            "generatedAt": generated_at,
            "status": built["status"],
            "counts": built["counts"],
        },
        "requirements": counts,
        "implementation": {
            "requirements": base["stats"]["requirements"],
            "covered": base["stats"]["covered"],
            "coveragePct": base["stats"]["coveragePct"],
            "validLocations": base["stats"]["validLocations"],
            "gaps": base["stats"]["gaps"],
        },
        "verification": {
            "status": vs.get("status"),
            "mappedRequirements": len(vs.get("mappedRequirements", [])),
            "passedRequirements": len(vs.get("passedRequirements", [])),
            "failedRequirements": len(vs.get("failedRequirements", [])),
            "pendingRequirements": len(vs.get("pendingRequirements", [])),
            "testCasesTotal": vs.get("testCasesTotal"),
            "passed": vs.get("passed"),
            "failed": vs.get("failed"),
            "error": vs.get("error"),
            "skipped": vs.get("skipped"),
            "mappedCases": vs.get("mappedCases"),
            "unmappedCases": vs.get("unmappedCases"),
        },
        "files": len(files),
    }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junit", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--out", default=str(ROOT / "builtin" / "self_project"))
    parser.add_argument("--work-dir", default=str(ROOT / ".local" / "self-baseline-work"))
    args = parser.parse_args(argv)
    try:
        result = generate(
            junit_path=Path(args.junit),
            metadata_path=Path(args.metadata),
            out_dir=Path(args.out),
            work_dir=Path(args.work_dir),
        )
    except Exception as exc:  # noqa: BLE001
        print(f"SELF BASELINE FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
