"""Tests for the deterministic read-only review quality package (R6).

Stdlib ``unittest`` only.  The first half exercises the pure stdlib module
``traceweave_platform.review_package`` directly with synthetic canonical
models; the second half drives the real ThreadingHTTPServer through the
FakePipeline test double, like ``test_platform.py``.
"""

from __future__ import annotations

import contextlib
import csv
import hashlib
import io
import json
import re
import tempfile
import threading
import time
import unittest
import warnings
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Mapping, Optional

try:  # `-t platform` discovery
    from .fakes import CMAKE_SOURCE, FakePipeline, requirement_payload
    from .test_platform import PlatformCase, Response
except ImportError:  # pragma: no cover - direct discovery fallback
    from fakes import CMAKE_SOURCE, FakePipeline, requirement_payload  # type: ignore[no-redef]
    from test_platform import PlatformCase, Response  # type: ignore[no-redef]

from traceweave_platform.diffing import derive_baseline_diff
from traceweave_platform.errors import IngestionError
from traceweave_platform.review_package import (
    SCHEMA_VERSION,
    ReviewPackageError,
    _scrub_json,
    _scrub_string,
    build_review_package,
    main,
    omit_code_contents,
    review_package_filename,
    traceability_matrix_csv,
    verify_review_package,
)


SECRET_ALPHA = "TOP_SECRET_REVIEW_SOURCE_alpha_7c1e9d"
SECRET_BETA = "TOP_SECRET_REVIEW_SOURCE_beta_4a8f2b"


def _project(**overrides: Any) -> dict[str, Any]:
    value: dict[str, Any] = {"id": "prj_review", "name": "审阅验收项目", "description": "确定性只读审阅包验收"}
    value.update(overrides)
    return value


def _evidence(**overrides: Any) -> dict[str, Any]:
    value: dict[str, Any] = {
        "id": "ev_current",
        "status": "ready",
        "isActive": True,
        "sourceRevisionId": "src_review",
        "requirementSnapshotId": "req_review",
        "sourceLabel": "核心源码",
        "requirementLabel": "基线 A",
        "createdAt": "2026-12-22T00:00:01.000Z",
        "updatedAt": "2026-12-22T00:00:03.000Z",
        "sourceMetadata": {
            "id": "src_review",
            "displayName": "核心源码",
            "filename": "core.zip",
            "sha256": "a" * 64,
            "sizeBytes": 1234,
            "preset": "adm-core",
            "buildType": "Release",
            "generator": "Ninja",
            "cmakeVersion": "3.28.3",
            "summary": {"targetsTotal": 2, "targetsIncluded": 2, "translationUnits": 3},
        },
        "requirementSnapshot": {
            "id": "req_review",
            "label": "基线 A",
            "baseline": "BL-1.0",
            "status": "active",
            "counts": {"top": 1, "high": 1, "low": 2, "links": 2},
            "files": [{"role": "top", "filename": "TOP.csv", "sha256": "b" * 64, "bytes": 10}],
        },
    }
    value.update(overrides)
    return value


def _make_models(
    *,
    llr_text: str = "低级需求正文：采样输入必须经过范围校验。",
    project_name: str = "审阅验收项目",
    description: str = "用于验证审阅证据包的合成项目",
    baseline: str = "BL-1.0",
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Return (base, extended, hierarchy) small but structurally realistic models."""

    base_reqs = [
        {
            "id": "REQ-LLR-001",
            "title": "输入范围校验",
            "text": llr_text,
            "source": {"kind": "doors", "module": "LLR_MODULE", "status": "Approved"},
        },
        {
            "id": "REQ-LLR-002",
            "title": "健康状态上报",
            "text": "健康状态必须在每个周期上报。",
            "source": {"kind": "doors", "module": "LLR_MODULE", "status": "Draft"},
        },
    ]
    base: dict[str, Any] = {
        "schemaVersion": "traceweave/v1",
        "demo": False,
        "project": {"name": project_name, "description": description, "baseline": baseline},
        "generatedAt": "2026-12-22T00:00:01Z",
        "tool": {"name": "traceweave-engine", "version": "test"},
        "sources": {"codeFiles": [{"file": "src/main.c", "sha256": "c" * 64, "language": "c"}]},
        "stats": {
            "requirements": 2,
            "covered": 1,
            "gaps": 1,
            "coveragePct": 50.0,
            "validLocations": 3,
            "orphanReferences": 1,
            "totalAnnotations": 3,
            "issues": 1,
        },
        "codeContents": {
            "src/main.c": f"/* {SECRET_ALPHA} */\nint main(void) {{ return 0; }}\n",
            "src/util.c": f"// {SECRET_BETA}\nint util(void) {{ return 42; }}\n",
        },
        "requirements": base_reqs,
        "codeLocations": [
            {"uid": "loc-1", "requirementId": "REQ-LLR-001", "file": "src/main.c", "symbol": "main", "tag": "@satisfies", "status": "linked", "anchorLine": 2},
            {"uid": "loc-2", "requirementId": "REQ-LLR-002", "file": "src/util.c", "symbol": "util", "tag": "@satisfies", "status": "linked", "anchorLine": 2},
            {"uid": "loc-3", "requirementId": "REQ-LLR-002", "file": "src/main.c", "symbol": "main", "tag": "@verifies", "status": "linked", "anchorLine": 2},
            {"uid": "loc-4", "requirementId": "REQ-LLR-999", "file": "src/util.c", "symbol": "util", "tag": "@satisfies", "status": "orphan", "anchorLine": 2},
        ],
        "issues": [{"id": "ISS-001", "severity": "warning", "code": "ORPHAN_REFERENCE", "message": "孤立引用：REQ-LLR-001", "requirementId": "REQ-LLR-001"}],
        "gaps": [{"requirementId": "REQ-LLR-002", "title": "健康状态上报", "reason": "no valid code anchor"}],
        "orphans": [{"requirementId": "REQ-LLR-001", "file": "src/util.c", "line": 2, "symbol": "util"}],
    }
    hierarchy: dict[str, Any] = {
        "schemaVersion": "traceweave.hierarchy/v1",
        "tool": {"name": "tw-hierarchy", "version": "test"},
        "levels": [
            {"id": "TOP", "name": "顶层需求", "englishName": "Top-Level Requirements", "order": 1},
            {"id": "HLR", "name": "高级需求", "englishName": "High-Level Requirements", "order": 2},
            {"id": "LLR", "name": "低级需求", "englishName": "Low-Level Requirements", "order": 3},
        ],
        # Deliberately scrambled: matrix output must sort TOP, HLR, LLR then ID.
        "requirements": [
            {"id": "REQ-LLR-002", "level": "LLR", "title": "健康状态上报", "text": "健康状态必须在每个周期上报。", "source": {"module": "LLR_MODULE", "status": "Draft"}},
            {"id": "REQ-TOP-001", "level": "TOP", "title": "可信大气数据", "text": "系统应提供可信的大气数据输出。", "source": {"module": "TOP_MODULE", "status": "Approved"}},
            {"id": "REQ-LLR-001", "level": "LLR", "title": "输入范围校验", "text": llr_text, "source": {"module": "LLR_MODULE", "status": "Approved"}},
            {"id": "REQ-HLR-002", "level": "HLR", "title": "高度解算", "text": "系统应解算并输出压力高度。", "source": {"module": "HLR_MODULE", "status": "Approved"}},
        ],
        "links": [
            {"id": "LNK-1", "upstreamId": "REQ-TOP-001", "downstreamId": "REQ-HLR-002", "relation": "derives", "status": "active"},
            {"id": "LNK-2", "upstreamId": "REQ-HLR-002", "downstreamId": "REQ-LLR-001", "relation": "refines", "status": "active"},
        ],
        "traceGaps": [{"requirementId": "REQ-LLR-002", "level": "LLR", "missing": "downstream", "reason": "no-downstream-trace-link"}],
        "issues": [],
        "stats": {
            "top": 1,
            "high": 1,
            "low": 2,
            "requirements": 4,
            "links": 2,
            "topToHigh": 1,
            "highToLow": 1,
            "rawLinkRows": 2,
            "unresolvedLinks": 0,
            "traceGaps": 1,
            "issues": 0,
            "reversedLinks": 0,
        },
    }
    extended = dict(base)
    extended["hierarchy"] = hierarchy
    return base, extended, hierarchy


def _write_evidence(
    root: Path,
    base: Mapping[str, Any],
    extended: Mapping[str, Any],
    overlay: Optional[Mapping[str, Any]] = None,
) -> tuple[Path, dict[str, bytes]]:
    root.mkdir(parents=True, exist_ok=True)
    if overlay is None:
        overlay = extended.get("hierarchy") if isinstance(extended.get("hierarchy"), Mapping) else {}
    raw: dict[str, bytes] = {}
    for name, value in (
        ("trace-model.json", base),
        ("trace-model.extended.json", extended),
        ("hierarchy-overlay.json", overlay),
    ):
        data = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
        (root / name).write_bytes(data)
        raw[name] = data
    return root, raw


def _independent_verify(data: bytes) -> tuple[zipfile.ZipFile, dict[str, Any]]:
    """Independent test-side verifier; does not call the module verifier."""

    archive = zipfile.ZipFile(io.BytesIO(data))
    names = archive.namelist()
    assert names == sorted(names), "entries must be sorted"
    assert len(names) == len(set(names)), "entries must be unique"
    assert all("/" not in n and "\\" not in n and n not in ("..", ".") for n in names)
    sums = archive.read("SHA256SUMS.txt").decode("utf-8")
    listed: dict[str, str] = {}
    for line in sums.splitlines():
        digest, path = line.split("  ", 1)
        assert re.fullmatch(r"[0-9a-f]{64}", digest), line
        assert path not in listed
        listed[path] = digest
    assert list(listed) == sorted(listed), "SHA256SUMS must be sorted"
    assert set(listed) == set(names) - {"SHA256SUMS.txt"}
    for path, digest in listed.items():
        assert hashlib.sha256(archive.read(path)).hexdigest() == digest, path
    manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
    assert manifest["schemaVersion"] == SCHEMA_VERSION
    contents = {c["path"]: c for c in manifest["contents"]}
    assert set(contents) == set(names) - {"manifest.json", "SHA256SUMS.txt"}
    for path, entry in contents.items():
        assert entry["sha256"] == hashlib.sha256(archive.read(path)).hexdigest()
        assert entry["sizeBytes"] == len(archive.read(path))
    assert manifest["files"] == names
    return archive, manifest


def _rewrite_zip(data: bytes, *, replace: Optional[Mapping[str, bytes]] = None, recompute_sums: bool = False) -> bytes:
    archive = zipfile.ZipFile(io.BytesIO(data))
    files = {name: archive.read(name) for name in archive.namelist()}
    archive.close()
    if replace:
        files.update(replace)
    if recompute_sums:
        lines = [f"{hashlib.sha256(files[name]).hexdigest()}  {name}" for name in sorted(files) if name != "SHA256SUMS.txt"]
        files["SHA256SUMS.txt"] = ("\n".join(lines) + "\n").encode("utf-8")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as rebuilt:
        for name in sorted(files):
            rebuilt.writestr(name, files[name])
    return out.getvalue()


class ReviewPackageUnitTests(unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="tw-review-unit-")
        self.root = Path(self._tmp.name)
        self.base, self.extended, self.hierarchy = _make_models()
        self.dir, self.raw = _write_evidence(self.root / "current", self.base, self.extended, self.hierarchy)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def build(self, **overrides: Any) -> tuple[bytes, dict[str, Any]]:
        kwargs: dict[str, Any] = {
            "project": _project(),
            "evidence": _evidence(),
            "evidence_dir": self.dir,
        }
        kwargs.update(overrides)
        return build_review_package(**kwargs)

    # -- structure / integrity ---------------------------------------------

    def test_zip_entries_manifest_flags_and_roles(self) -> None:
        """Package layout, deterministic ZIP metadata, manifest schema/flags/scope and roles.

        @verifies TW-LLR-078
        @verifies TW-LLR-079
        """

        data, manifest = self.build()
        archive = zipfile.ZipFile(io.BytesIO(data))
        self.assertIsNone(archive.testzip())
        names = archive.namelist()
        self.assertEqual(
            names,
            [
                "README.txt",
                "SHA256SUMS.txt",
                "hierarchy-overlay.json",
                "manifest.json",
                "summary.html",
                "trace-model.extended.json",
                "trace-model.json",
                "traceability-matrix.csv",
            ],
        )
        for info in archive.infolist():
            self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))
            self.assertEqual(info.compress_type, zipfile.ZIP_DEFLATED)
            self.assertFalse(info.is_dir())
            self.assertTrue(info.filename.startswith("trace-model") or info.filename[:1].isupper() or info.filename in ("manifest.json", "hierarchy-overlay.json", "traceability-matrix.csv", "summary.html"))
        self.assertEqual(manifest["schemaVersion"], "traceweave.review-package/v1")
        self.assertEqual(manifest["packageType"], "traceweave.review-package")
        self.assertIs(manifest["readOnlyAnalysis"], True)
        self.assertIs(manifest["readOnly"], True)
        for flag in ("certified", "signed", "approval", "eSign"):
            self.assertIs(manifest[flag], False, flag)
        self.assertIs(manifest["codeContentsOmitted"], True)
        self.assertEqual(manifest["project"]["name"], "审阅验收项目")
        self.assertEqual(manifest["project"]["baseline"], "BL-1.0")
        self.assertEqual(manifest["evidence"]["id"], "ev_current")
        self.assertEqual(manifest["evidence"]["status"], "ready")
        self.assertEqual(manifest["evidence"]["sourceRevisionId"], "src_review")
        self.assertEqual(manifest["evidence"]["requirementSnapshotId"], "req_review")
        self.assertEqual(manifest["evidence"]["generatedAt"], "2026-12-22T00:00:01Z")
        self.assertEqual(manifest["scope"]["source"]["preset"], "adm-core")
        self.assertEqual(manifest["scope"]["source"]["cmakeVersion"], "3.28.3")
        self.assertEqual(manifest["scope"]["requirementSnapshot"]["label"], "基线 A")
        self.assertEqual(manifest["contentSummary"]["fileCount"], len(names))
        self.assertEqual(manifest["contentSummary"]["payloadFileCount"], 6)
        self.assertFalse(manifest["contentSummary"]["auditLogIncluded"])
        self.assertFalse(manifest["contentSummary"]["baselineDiffIncluded"])
        self.assertEqual(manifest["contentSummary"]["matrixRowCount"], 4)
        self.assertIs(manifest["auditLog"]["included"], False)
        self.assertNotIn("compareTo", manifest)
        roles = {entry["path"]: entry["role"] for entry in manifest["contents"]}
        self.assertEqual(roles["trace-model.json"], "canonical-base-model")
        self.assertEqual(roles["trace-model.extended.json"], "extended-model-with-hierarchy")
        self.assertEqual(roles["hierarchy-overlay.json"], "hierarchy-overlay")
        self.assertEqual(roles["traceability-matrix.csv"], "traceability-matrix")
        self.assertEqual(roles["summary.html"], "human-readable-summary")
        self.assertEqual(roles["README.txt"], "readme")
        self.assertEqual(manifest["checksumManifest"]["path"], "SHA256SUMS.txt")
        self.assertIs(manifest["checksumManifest"]["selfExcluded"], True)
        self.assertIs(manifest["selfDigest"]["embeddedInManifest"], False)
        # contents do not list the envelope files; SHA256SUMS covers manifest.
        self.assertNotIn("manifest.json", roles)
        self.assertNotIn("SHA256SUMS.txt", roles)

    def test_sha256sums_and_verifier_are_independent_and_detect_tampering(self) -> None:
        """SHA256SUMS coverage/order and verifier rejection of tampered files, flags and checksums.

        @verifies TW-LLR-085
        """

        data, manifest = self.build()
        archive, independent = _independent_verify(data)
        self.assertEqual(independent, manifest)
        result = verify_review_package(data)
        self.assertIs(result["ok"], True)
        self.assertEqual(result["fileCount"], len(archive.namelist()))
        self.assertEqual(result["manifest"], manifest)
        self.assertEqual(archive.read("README.txt")[:1], b"T")  # plain UTF-8, no BOM
        # SHA256SUMS covers every other file, sorted, and lists manifest.json.
        lines = archive.read("SHA256SUMS.txt").decode("utf-8").splitlines()
        paths = [line.split("  ", 1)[1] for line in lines]
        self.assertEqual(paths, sorted(paths))
        self.assertIn("manifest.json", paths)
        self.assertNotIn("SHA256SUMS.txt", paths)
        self.assertEqual(set(paths), set(archive.namelist()) - {"SHA256SUMS.txt"})
        # Changing any data file breaks SHA256SUMS.
        tampered = _rewrite_zip(data, replace={"summary.html": b"<html>tampered</html>"})
        with self.assertRaises(ReviewPackageError) as caught:
            verify_review_package(tampered)
        self.assertEqual(caught.exception.code, "checksum-mismatch")
        self.assertEqual(caught.exception.artifact, "summary.html")
        # Even if the attacker recomputes SHA256SUMS, manifest contents disagree.
        recomputed = _rewrite_zip(data, replace={"trace-model.json": archive.read("trace-model.json") + b"\n"}, recompute_sums=True)
        with self.assertRaises(ReviewPackageError) as caught:
            verify_review_package(recomputed)
        self.assertEqual(caught.exception.code, "manifest-content")
        # Changing manifest flags with recomputed sums is rejected by policy check.
        forged_manifest = dict(manifest)
        forged_manifest["certified"] = True
        forged = _rewrite_zip(data, replace={"manifest.json": json.dumps(forged_manifest).encode("utf-8")}, recompute_sums=True)
        with self.assertRaises(ReviewPackageError) as caught:
            verify_review_package(forged)
        self.assertEqual(caught.exception.code, "manifest-flags")
        # Corrupting SHA256SUMS itself is rejected.
        with self.assertRaises(ReviewPackageError):
            verify_review_package(_rewrite_zip(data, replace={"SHA256SUMS.txt": b"not a checksum list\n"}))

    def test_deterministic_same_bytes_across_builds_and_directories(self) -> None:
        """Repeated builds and evidence directories at other machine paths yield identical bytes.

        @verifies TW-LLR-078
        @verifies TW-LLR-084
        """

        old_base, old_ext, old_hier = _make_models(llr_text="旧版需求正文")
        old_dir, _ = _write_evidence(self.root / "old", old_base, old_ext, old_hier)
        compare = {"evidence": _evidence(id="ev_old", isActive=False, requirementLabel="旧基线"), "evidence_dir": old_dir}
        events = [{"id": "aud_1", "ts": "2026-12-22T00:00:02.000Z", "actor": "local-user", "action": "evidence_ready", "detail": {"evidenceRevisionId": "ev_current"}}]
        first, m1 = self.build(audit_events=events, compare_to=compare)
        time.sleep(0.02)
        second, m2 = self.build(audit_events=events, compare_to=compare)
        self.assertEqual(first, second)
        self.assertEqual(m1, m2)
        # A byte-identical copy of the evidence directory at a different machine
        # path yields the exact same package (no machine path is embedded).
        other = self.root / "another-machine-path" / "evidence-copy"
        other.mkdir(parents=True)
        for name in ("trace-model.json", "trace-model.extended.json", "hierarchy-overlay.json"):
            (other / name).write_bytes(self.raw[name])
        old_copy = self.root / "old-copy"
        old_copy.mkdir()
        for name in ("trace-model.json", "trace-model.extended.json", "hierarchy-overlay.json"):
            (old_copy / name).write_bytes((old_dir / name).read_bytes())
        third, m3 = self.build(
            evidence_dir=other,
            audit_events=events,
            compare_to={"evidence": compare["evidence"], "evidence_dir": old_copy},
        )
        self.assertEqual(first, third)
        self.assertEqual(m1, m3)

    def test_manifest_has_no_now_or_absolute_paths(self) -> None:
        """Manifest and every ZIP entry avoid packaging-time ``now`` and machine absolute paths.

        @verifies TW-LLR-078
        @verifies TW-LLR-079
        """

        old_base, old_ext, old_hier = _make_models(llr_text="旧")
        old_dir, _ = _write_evidence(self.root / "old-abs-check", old_base, old_ext, old_hier)
        data, manifest = self.build(
            compare_to={"evidence": _evidence(id="ev_old", isActive=False), "evidence_dir": old_dir},
            audit_events=[{"id": "aud_1", "ts": "2026-12-22T00:00:02.000Z", "actor": "local-user", "action": "create_project", "detail": {"evidenceDir": str(old_dir), "note": str(self.dir)}}],
        )
        manifest_text = json.dumps(manifest, ensure_ascii=False)
        self.assertEqual(manifest["evidence"]["generatedAt"], "2026-12-22T00:00:01Z")
        self.assertNotIn("generatedNow", manifest_text)
        self.assertNotIn("packagedAt", manifest_text)
        self.assertNotIn(str(self.root), manifest_text)
        self.assertNotIn("/Users/", manifest_text)
        self.assertNotIn("\\Users\\", manifest_text)
        archive = zipfile.ZipFile(io.BytesIO(data))
        for name in archive.namelist():
            raw = archive.read(name)
            self.assertNotIn(str(self.root).encode("utf-8"), raw, name)
            self.assertNotIn(str(self.dir).encode("utf-8"), raw, name)
            self.assertNotIn(str(old_dir).encode("utf-8"), raw, name)
            # No wall-clock packaging time anywhere (checked by fixed schema metadata).
        self.assertEqual(set(manifest["project"]), {"id", "name", "description", "baseline"})

    def test_code_contents_stripped_original_digests_and_source_dir_unmodified(self) -> None:
        """Source bodies are stripped while requirement data, digests and the source directory stay intact.

        @verifies TW-LLR-079
        @verifies TW-LLR-080
        @verifies TW-LLR-084
        """

        before_listing = sorted((p.name, p.read_bytes()) for p in self.dir.iterdir())
        self.assertIn(SECRET_ALPHA, self.raw["trace-model.json"].decode("utf-8"))
        data, manifest = self.build()
        archive = zipfile.ZipFile(io.BytesIO(data))
        for name in archive.namelist():
            raw = archive.read(name)
            self.assertNotIn(SECRET_ALPHA.encode("utf-8"), raw, name)
            self.assertNotIn(SECRET_BETA.encode("utf-8"), raw, name)
        pkg_base = json.loads(archive.read("trace-model.json").decode("utf-8"))
        pkg_ext = json.loads(archive.read("trace-model.extended.json").decode("utf-8"))
        pkg_overlay = json.loads(archive.read("hierarchy-overlay.json").decode("utf-8"))
        self.assertEqual(pkg_base["codeContents"], {})
        self.assertEqual(pkg_ext["codeContents"], {})
        self.assertNotIn("codeContents", pkg_overlay)
        # Everything except source bodies is preserved.
        self.assertEqual(pkg_base["requirements"], self.base["requirements"])
        self.assertEqual(pkg_base["codeLocations"], self.base["codeLocations"])
        self.assertEqual(pkg_base["gaps"], self.base["gaps"])
        self.assertEqual(pkg_base["orphans"], self.base["orphans"])
        self.assertEqual(pkg_base["stats"], self.base["stats"])
        self.assertEqual(pkg_ext["hierarchy"], self.hierarchy)
        self.assertEqual(set(pkg_base), set(self.base))
        self.assertEqual(archive.read("hierarchy-overlay.json"), self.raw["hierarchy-overlay.json"])
        # Original digests are the raw evidence-file SHA-256 values.
        self.assertEqual(manifest["originalArtifactDigests"]["base"], hashlib.sha256(self.raw["trace-model.json"]).hexdigest())
        self.assertEqual(manifest["originalArtifactDigests"]["extended"], hashlib.sha256(self.raw["trace-model.extended.json"]).hexdigest())
        self.assertEqual(manifest["originalArtifactDigests"]["hierarchy"], hashlib.sha256(self.raw["hierarchy-overlay.json"]).hexdigest())
        self.assertEqual(manifest["packagedArtifactDigests"]["base"], hashlib.sha256(archive.read("trace-model.json")).hexdigest())
        self.assertEqual(set(manifest["originalArtifactDigests"]), {"base", "extended", "hierarchy"})
        self.assertEqual(set(manifest["packagedArtifactDigests"]), {"base", "extended", "hierarchy"})
        origins = {item["name"]: item for item in manifest["origins"]["artifacts"]}
        self.assertEqual(origins["trace-model.json"]["codeContentsEntriesRemoved"], 2)
        self.assertEqual(origins["trace-model.extended.json"]["codeContentsEntriesRemoved"], 2)
        self.assertEqual(origins["hierarchy-overlay.json"]["codeContentsEntriesRemoved"], 0)
        self.assertIs(origins["trace-model.json"]["codeContentsOmitted"], True)
        self.assertIs(origins["hierarchy-overlay.json"]["codeContentsOmitted"], False)
        stats = manifest["statistics"]
        self.assertEqual(stats["codeContentEntriesRemovedTotal"], 4)
        self.assertEqual(stats["codeContentFieldsRemoved"], 2)
        self.assertIs(stats["sourceCodeTextIncluded"], False)
        self.assertEqual(manifest["redaction"]["codeContents"]["replacement"], "{}")
        # Source directory is read-only and input objects are not mutated.
        after_listing = sorted((p.name, p.read_bytes()) for p in self.dir.iterdir())
        self.assertEqual(before_listing, after_listing)
        self.assertIn(SECRET_ALPHA, self.base["codeContents"]["src/main.c"])

    def test_omit_code_contents_helper_is_pure_and_recursively_counts(self) -> None:
        """``omit_code_contents`` deep-copies, empties nested fields and reports removed counts.

        @verifies TW-LLR-080
        """

        model = {"codeContents": {"a.c": "secret-a"}, "nested": {"codeContents": {"b.c": "secret-b", "c.c": "secret-c"}}, "requirements": [{"text": "keep-me"}]}
        out, stats = omit_code_contents(model)
        self.assertEqual(out["codeContents"], {})
        self.assertEqual(out["nested"]["codeContents"], {})
        self.assertEqual(out["requirements"], [{"text": "keep-me"}])
        self.assertEqual(stats, {"fieldsReplaced": 2, "entriesRemoved": 3, "topLevelPresent": True})
        self.assertEqual(model["codeContents"], {"a.c": "secret-a"})
        self.assertIn("secret-b", model["nested"]["codeContents"]["b.c"])

    def test_counts_and_sizes_are_recomputable_from_manifest(self) -> None:
        """Manifest contents digests/sizes, statistics and matrix layer counts are independently recomputable.

        @verifies TW-LLR-079
        @verifies TW-LLR-081
        """

        data, manifest = self.build()
        archive, _ = _independent_verify(data)
        for entry in manifest["contents"]:
            self.assertEqual(entry["sizeBytes"], len(archive.read(entry["path"])))
            self.assertEqual(entry["sha256"], hashlib.sha256(archive.read(entry["path"])).hexdigest())
        stats = manifest["statistics"]
        self.assertEqual(stats["matrixRows"], 4)
        self.assertEqual(stats["requirementsByLevel"], {"HLR": 1, "LLR": 2, "TOP": 1})
        self.assertEqual(stats["codeLocations"], len(self.base["codeLocations"]))
        self.assertEqual(stats["gaps"], len(self.base["gaps"]))
        self.assertEqual(stats["orphans"], len(self.base["orphans"]))
        self.assertEqual(stats["issues"], len(self.base["issues"]))
        self.assertEqual(stats["traceGaps"], len(self.hierarchy["traceGaps"]))
        matrix_text = archive.read("traceability-matrix.csv").decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(matrix_text)))[1:]
        self.assertEqual(len(rows), manifest["statistics"]["matrixRows"])
        self.assertEqual(manifest["contentSummary"]["matrixRowCount"], len(rows))
        self.assertEqual(sum(manifest["statistics"]["requirementsByLevel"].values()), len(rows))
        self.assertEqual(manifest["baseModelStats"]["coveragePct"], 50.0)
        self.assertEqual(manifest["hierarchyStats"]["requirements"], 4)

    # -- optional audit log -------------------------------------------------

    def test_audit_log_optional_bounded_newest_first_and_path_safe(self) -> None:
        """Optional audit projection is newest-first, capped at 200 five-field events and path-scrubbed.

        @verifies TW-LLR-083
        """

        plain, manifest_plain = self.build()
        self.assertNotIn("audit-log.json", zipfile.ZipFile(io.BytesIO(plain)).namelist())
        self.assertIs(manifest_plain["auditLog"]["included"], False)
        empty, manifest_empty = self.build(audit_events=[])
        empty_zip = zipfile.ZipFile(io.BytesIO(empty))
        self.assertIn("audit-log.json", empty_zip.namelist())
        empty_doc = json.loads(empty_zip.read("audit-log.json"))
        self.assertEqual(empty_doc["eventCount"], 0)
        self.assertIs(empty_doc["truncated"], False)
        self.assertIs(manifest_empty["auditLog"]["included"], True)
        events = []
        for i in range(204, -1, -1):
            events.append(
                {
                    "id": f"aud_{i:03d}",
                    "ts": "2026-12-22T00:00:02.000Z",
                    "actor": "local-user" if i else "/abs/actor",
                    "action": "evidence_ready",
                    "detail": {
                        "evidenceRevisionId": f"ev_{i}",
                        "tag": "x" * 1200,
                        "absolute": "/Users/someone/secret/path",
                        "machine": str(self.dir),
                        "unknownField": "should be dropped",
                    },
                    "extraTopLevel": "should be dropped",
                }
            )
        data, manifest = self.build(audit_events=events)
        archive = zipfile.ZipFile(io.BytesIO(data))
        doc = json.loads(archive.read("audit-log.json").decode("utf-8"))
        self.assertEqual(doc["schemaVersion"], "traceweave.review-audit-export/v1")
        self.assertIs(doc["readOnly"], True)
        self.assertEqual(doc["eventCount"], 200)
        self.assertEqual(doc["sourceEventCount"], 205)
        self.assertIs(doc["truncated"], True)
        self.assertEqual(doc["order"], "newest-first")
        self.assertEqual(doc["maxEvents"], 200)
        self.assertEqual(len(doc["events"]), 200)
        self.assertEqual(doc["events"][0]["id"], "aud_204")
        self.assertEqual(doc["events"][-1]["id"], "aud_005")
        first = doc["events"][0]
        self.assertEqual(set(first), {"id", "ts", "actor", "action", "detail"})
        self.assertEqual(set(first["detail"]), {"evidenceRevisionId", "tag", "absolute", "machine", "unknownField"})
        self.assertLessEqual(len(first["detail"]["tag"]), 400)
        self.assertTrue(first["detail"]["tag"].endswith("…"))
        self.assertEqual(first["detail"]["absolute"], "[redacted-path]")
        self.assertEqual(first["detail"]["machine"], "[redacted-path]")
        self.assertIn("[redacted-path]", json.dumps(doc, ensure_ascii=False))
        # The last included event (aud_005) has a normal actor; aud_000 was cut.
        self.assertEqual(manifest["auditLog"]["eventCount"], 200)
        self.assertEqual(manifest["auditLog"]["sourceEventCount"], 205)
        self.assertIs(manifest["auditLog"]["truncated"], True)
        self.assertEqual(manifest["statistics"]["auditEvents"], 200)
        self.assertEqual(manifest["redaction"]["auditLogIncluded"], True)
        # Redacted content does not leak machine paths.
        for name in archive.namelist():
            raw = archive.read(name)
            self.assertNotIn(str(self.dir).encode("utf-8"), raw)
            self.assertNotIn(b"/Users/someone/secret/path", raw)
        self.assertIs(verify_review_package(data)["ok"], True)

    # -- matrix -------------------------------------------------------------

    def test_matrix_bom_columns_sorted_rows_and_metadata_counts(self) -> None:
        """Matrix is UTF-8 BOM, fixed columns, TOP/HLR/LLR then ID ordered, with counts in the manifest.

        @verifies TW-LLR-081
        """

        data, manifest = self.build()
        archive = zipfile.ZipFile(io.BytesIO(data))
        raw = archive.read("traceability-matrix.csv")
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        text = raw.decode("utf-8-sig")
        self.assertIn("\r\n", text)
        rows = list(csv.reader(io.StringIO(text)))
        self.assertEqual(
            rows[0],
            ["Level", "RequirementID", "Title", "Status", "Module", "Baseline", "CodeAnchorCount", "OrphanRefs", "Text"],
        )
        self.assertEqual([r[:2] for r in rows[1:]], [["TOP", "REQ-TOP-001"], ["HLR", "REQ-HLR-002"], ["LLR", "REQ-LLR-001"], ["LLR", "REQ-LLR-002"]])
        by_id = {r[1]: r for r in rows[1:]}
        self.assertEqual(by_id["REQ-TOP-001"][3:7], ["Approved", "TOP_MODULE", "BL-1.0", "0"])
        self.assertEqual(by_id["REQ-HLR-002"][5], "BL-1.0")
        # LLR-001 has one direct anchor + one orphan-reference row; LLR-002 has 2 anchors.
        self.assertEqual(by_id["REQ-LLR-001"][6], "1")
        self.assertEqual(by_id["REQ-LLR-001"][7], "1")
        self.assertEqual(by_id["REQ-LLR-002"][6], "2")
        self.assertEqual(by_id["REQ-LLR-002"][7], "0")
        self.assertEqual(by_id["REQ-LLR-001"][8], "低级需求正文：采样输入必须经过范围校验。")
        self.assertEqual(manifest["statistics"]["requirementsByLevel"], {"HLR": 1, "LLR": 2, "TOP": 1})

    def test_matrix_falls_back_to_base_requirements_with_llr(self) -> None:
        """Empty extended hierarchy requirements fall back to base requirements as LLR rows.

        @verifies TW-LLR-081
        """

        base, extended, hierarchy = _make_models()
        extended["hierarchy"] = dict(hierarchy)
        extended["hierarchy"]["requirements"] = []
        d, _raw = _write_evidence(self.root / "fallback", base, extended)
        data, manifest = self.build(evidence_dir=d)
        rows = list(csv.reader(io.StringIO(zipfile.ZipFile(io.BytesIO(data)).read("traceability-matrix.csv").decode("utf-8-sig"))))
        self.assertEqual(len(rows), 3)
        self.assertEqual([r[0] for r in rows[1:]], ["LLR", "LLR"])
        self.assertEqual([r[1] for r in rows[1:]], ["REQ-LLR-001", "REQ-LLR-002"])
        self.assertEqual(manifest["statistics"]["requirementsByLevel"], {"LLR": 2})
        self.assertEqual(rows[2][3], "Draft")  # source.status fallback

    def test_matrix_formula_injection_neutralized_and_rfc4180_roundtrip(self) -> None:
        """Formula triggers are apostrophe-prefixed and quoted commas/quotes/newlines survive CSV round-trip.

        @verifies TW-LLR-081
        """

        base, extended, hierarchy = _make_models()
        dangerous = [
            {"id": "REQ-LLR-001", "title": '=HYPERLINK("http://evil.example","x")', "text": "@SUM(A1:A2)", "source": {"module": "\tCMD", "status": "-Approved"}},
            {"id": "REQ-LLR-002", "title": "+1+1", "text": '"quoted", line1\n=2+3\r\n@cmd', "source": {"module": " -module", "status": "\r\n=1"}},
        ]
        base["requirements"] = dangerous
        extended["hierarchy"] = dict(hierarchy)
        extended["hierarchy"]["requirements"] = [dict(item, level="LLR") for item in dangerous]
        d, _raw = _write_evidence(self.root / "formula", base, extended)
        data, manifest = self.build(evidence_dir=d)
        raw = zipfile.ZipFile(io.BytesIO(data)).read("traceability-matrix.csv")
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
        self.assertEqual(rows[0], ["Level", "RequirementID", "Title", "Status", "Module", "Baseline", "CodeAnchorCount", "OrphanRefs", "Text"])
        for row in rows[1:]:
            self.assertEqual(len(row), 9)
            for cell in row:
                # No data cell may begin (after optional whitespace) with a formula trigger.
                self.assertNotIn(cell.lstrip(" \t\r\n")[:1], "=+-@\t\r\n", cell)
        by_id = {r[1]: r for r in rows[1:]}
        self.assertEqual(by_id["REQ-LLR-001"][2], "'" + '=HYPERLINK("http://evil.example","x")')
        self.assertEqual(by_id["REQ-LLR-001"][3], "'-Approved")
        self.assertEqual(by_id["REQ-LLR-001"][4], "'\tCMD")
        self.assertEqual(by_id["REQ-LLR-001"][8], "'@SUM(A1:A2)")
        self.assertEqual(by_id["REQ-LLR-002"][2], "'+1+1")
        self.assertEqual(by_id["REQ-LLR-002"][4], "' -module")
        self.assertEqual(by_id["REQ-LLR-002"][3], "'\r\n=1")
        # Embedded quotes, commas and newlines survive a csv.reader round-trip.
        # A leading double quote is not a formula trigger; csv.writer quotes/doubles it per RFC 4180.
        self.assertEqual(by_id["REQ-LLR-002"][8], '"quoted", line1\n=2+3\r\n@cmd')
        raw_text = raw.decode("utf-8-sig")
        self.assertIn('"""quoted"", line1\n=2+3\r\n@cmd"', raw_text)

    # -- HTML / README ------------------------------------------------------

    def test_summary_html_escapes_all_dynamic_text_and_is_offline(self) -> None:
        """Summary HTML escapes all dynamic text and stays offline with one inline style, no script or links.

        @verifies TW-LLR-082
        """

        base, extended, hierarchy = _make_models(
            project_name="</title><script>alert('p')</script>",
            description='<img src=x onerror="alert(1)">',
        )
        base["requirements"][0]["title"] = '<script>alert("req")</script>'
        base["requirements"][0]["text"] = "<svg onload=alert(1)>"
        base["gaps"][0]["title"] = '"><iframe src=javascript:alert(1)></iframe>'
        extended["hierarchy"] = dict(hierarchy)
        extended["hierarchy"]["requirements"] = [dict(hierarchy["requirements"][0], title="<script>alert('hier')</script>"), *hierarchy["requirements"][1:]]
        d, _raw = _write_evidence(self.root / "xss", base, extended)
        data, manifest = self.build(
            project=_project(name="</title><script>alert('p')</script>", description='<img src=x onerror="alert(1)">'),
            evidence=_evidence(id='ev_<script>alert("id")</script>'),
            evidence_dir=d,
        )
        archive = zipfile.ZipFile(io.BytesIO(data))
        page = archive.read("summary.html").decode("utf-8")
        lowered = page.lower()
        self.assertNotRegex(lowered, r"<script\b")
        self.assertNotRegex(lowered, r"<img\b")
        self.assertNotRegex(lowered, r"<svg\b")
        self.assertNotRegex(lowered, r"<iframe\b")
        self.assertNotIn('onerror="alert', lowered)
        self.assertNotIn("<script", lowered)
        self.assertIn("&lt;script&gt;alert(&#x27;p&#x27;)&lt;/script&gt;", page)
        self.assertIn("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;", page)
        self.assertIn("&lt;script&gt;alert(&quot;id&quot;)&lt;/script&gt;", page)
        # Requirement titles live in the JSON/CSV payloads, not the summary table;
        # the gap title above exercises escaping of hierarchy-derived dynamic text.
        self.assertIn("&lt;iframe", page)
        # Self-contained offline static report: no scripts, links, images, external URLs.
        self.assertNotRegex(lowered, r"<link\b")
        self.assertNotIn("url(", lowered)
        self.assertNotIn("@import", lowered)
        self.assertNotIn("http://", lowered)
        self.assertNotIn("https://", lowered)
        # Parse real markup: no executable tags, event-handler attributes or URL-bearing attributes.
        class _Markup(HTMLParser):
            def __init__(self) -> None:
                super().__init__()
                self.tags: list[tuple[str, list[tuple[str, Optional[str]]]]] = []

            def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
                self.tags.append((tag, attrs))

        markup = _Markup()
        markup.feed(page)
        allowed_tags = {"html", "head", "meta", "title", "style", "body", "div", "header", "p", "span", "h1", "h2", "h3", "section", "strong", "code", "table", "thead", "tbody", "tr", "th", "td", "ul", "li", "footer"}
        self.assertTrue({tag for tag, _attrs in markup.tags} <= allowed_tags, {tag for tag, _ in markup.tags} - allowed_tags)
        for tag, attrs in markup.tags:
            for attr, _value in attrs:
                self.assertFalse(attr.lower().startswith("on"), (tag, attr))
                self.assertNotIn(attr.lower(), {"src", "href", "action", "formaction", "poster", "background", "srcdoc"}, (tag, attr))
        self.assertIn("Content-Security-Policy", page)
        self.assertIn("default-src 'none'", page)
        self.assertIn("style-src 'unsafe-inline'", page)
        self.assertEqual(len(re.findall(r"<style\b", lowered)), 1)
        for marker in ("TraceWeave 审阅证据包", "只读分析证据", "非适航符合性报告", "未签批", "非电子签名", "未批准", "不等于", "codeContentsOmitted"):
            self.assertIn(marker, page, marker)
        self.assertNotIn(SECRET_ALPHA, page)
        self.assertIs(verify_review_package(data)["ok"], True)

    def test_readme_and_notices_disclose_readonly_and_verification_steps(self) -> None:
        """README and manifest notices/limitations disclose read-only boundaries and offline verification steps.

        @verifies TW-LLR-079
        @verifies TW-LLR-087
        """

        data, manifest = self.build()
        archive = zipfile.ZipFile(io.BytesIO(data))
        readme = archive.read("README.txt").decode("utf-8")
        for marker in ("sha256sum -c SHA256SUMS.txt", "shasum -a 256 -c SHA256SUMS.txt", "Get-FileHash", "codeContents", "非认证", "未签批", "不证明来源真实性", "baseline-diff.json", "audit-log.json"):
            self.assertIn(marker, readme, marker)
        self.assertIn("只读分析证据", manifest["notice"])
        self.assertIn("非适航符合性报告", manifest["notice"])
        self.assertIn("未签批", manifest["notice"])
        self.assertIn("NOT CERTIFIED", manifest["noticeEn"])
        self.assertIn("NOT SIGNED", manifest["noticeEn"])
        self.assertGreaterEqual(len(manifest["limitations"]), 5)
        self.assertTrue(any("SHA-256" in item for item in manifest["limitations"]))
        self.assertTrue(any("codeContents" in item for item in manifest["limitations"]))
        self.assertIn("非适航符合性报告", archive.read("summary.html").decode("utf-8"))

    # -- compareTo / baseline diff -----------------------------------------

    def test_baseline_diff_only_with_compare_to_and_matches_diff_module(self) -> None:
        """Optional baseline-diff keeps only old/new requirement text, reports compareTo and shows the compare card.

        @verifies TW-LLR-077
        @verifies TW-LLR-079
        @verifies TW-LLR-080
        @verifies TW-LLR-082
        """

        current_dir = self.dir
        old_base, old_ext, old_hier = _make_models(llr_text="旧版需求正文")
        old_dir, _old_raw = _write_evidence(self.root / "old", old_base, old_ext, old_hier)
        current_base, current_ext, current_hier = _make_models(llr_text="新版需求正文")
        cur_dir, _cur_raw = _write_evidence(self.root / "new", current_base, current_ext, current_hier)
        compare = {"evidence": _evidence(id="ev_old", isActive=False, requirementLabel="旧基线"), "evidence_dir": old_dir}
        without, manifest_without = self.build(evidence_dir=cur_dir)
        self.assertNotIn("baseline-diff.json", zipfile.ZipFile(io.BytesIO(without)).namelist())
        self.assertNotIn("compareTo", manifest_without)
        data, manifest = self.build(evidence_dir=cur_dir, compare_to=compare)
        archive = zipfile.ZipFile(io.BytesIO(data))
        self.assertIn("baseline-diff.json", archive.namelist())
        stored_diff = json.loads(archive.read("baseline-diff.json").decode("utf-8"))
        expected_diff = derive_baseline_diff(json.loads((old_dir / "trace-model.extended.json").read_text("utf-8")), json.loads((cur_dir / "trace-model.extended.json").read_text("utf-8")))
        self.assertEqual(stored_diff, expected_diff)
        self.assertEqual(stored_diff["schemaVersion"], "traceweave.baseline-diff/v1")
        self.assertEqual(stored_diff["summary"]["requirementsChanged"], 1)
        self.assertEqual(stored_diff["summary"]["totalChanges"], 1)
        self.assertEqual(stored_diff["summary"]["suspectCandidateCount"], 2)
        changed = stored_diff["requirements"]["changed"][0]
        self.assertEqual(changed["id"], "REQ-LLR-001")
        self.assertEqual(changed["changes"]["text"], {"old": "旧版需求正文", "new": "新版需求正文"})
        compare_meta = manifest["compareTo"]
        self.assertEqual(compare_meta["baselineEvidenceRevisionId"], "ev_old")
        self.assertEqual(compare_meta["currentEvidenceRevisionId"], "ev_current")
        self.assertEqual(compare_meta["summary"], stored_diff["summary"])
        self.assertEqual(compare_meta["suspectCandidateCount"], 2)
        self.assertIs(compare_meta["containsRequirementText"], True)
        self.assertIs(compare_meta["containsSourceCode"], False)
        self.assertEqual(compare_meta["artifact"], "baseline-diff.json")
        self.assertIs(manifest["contentSummary"]["baselineDiffIncluded"], True)
        self.assertEqual(manifest["redaction"]["baselineDiffContainsRequirementText"], True)
        self.assertIn("旧版需求正文", archive.read("baseline-diff.json").decode("utf-8"))
        # Requirement text is intentionally present in the diff; source bodies never.
        for name in archive.namelist():
            raw = archive.read(name)
            self.assertNotIn(SECRET_ALPHA.encode("utf-8"), raw, name)
            self.assertNotIn(SECRET_BETA.encode("utf-8"), raw, name)
        page = archive.read("summary.html").decode("utf-8")
        self.assertIn("基线对比", page)
        self.assertIn("ev_old", page)
        self.assertIn("未确认机器候选", page)
        self.assertEqual(manifest["statistics"]["baselineDiffIncluded"], True)
        self.assertIs(verify_review_package(data)["ok"], True)
        roles = {entry["path"]: entry["role"] for entry in manifest["contents"]}
        self.assertEqual(roles["baseline-diff.json"], "baseline-diff-optional")
        # A package built without compareTo has no diff text and different bytes.
        self.assertNotEqual(data, without)

    def test_diff_engine_is_injectable_and_receives_original_models(self) -> None:
        """Injected diff engine receives the old (compare_to) and new (current) original models.

        @verifies TW-LLR-077
        """

        old_base, old_ext, old_hier = _make_models(llr_text="旧引擎输入")
        old_dir, _r = _write_evidence(self.root / "old-engine", old_base, old_ext, old_hier)
        calls: list[tuple[str, str]] = []
        custom = {
            "schemaVersion": "traceweave.baseline-diff/v1",
            "summary": {"totalChanges": 0, "suspectCandidateCount": 0, "requirementsChanged": 0},
            "marker": "INJECTED_DIFF_ENGINE",
        }

        def engine(old_model: Mapping[str, Any], new_model: Mapping[str, Any]) -> Mapping[str, Any]:
            calls.append((old_model["hierarchy"]["requirements"][2]["text"], new_model["hierarchy"]["requirements"][2]["text"]))
            # The diff engine receives the original (unsanitized) canonical models.
            self.assertIn(SECRET_ALPHA, new_model["codeContents"]["src/main.c"])
            self.assertIn(SECRET_BETA, old_model["codeContents"]["src/util.c"])
            return custom

        data, manifest = self.build(compare_to={"evidence": _evidence(id="ev_old", isActive=False), "evidence_dir": old_dir}, diff_engine=engine)
        self.assertEqual(calls, [("旧引擎输入", "低级需求正文：采样输入必须经过范围校验。")])
        stored = json.loads(zipfile.ZipFile(io.BytesIO(data)).read("baseline-diff.json"))
        self.assertEqual(stored, custom)
        self.assertEqual(manifest["compareTo"]["summary"], custom["summary"])

    # -- failures / verifier negative cases --------------------------------

    def test_missing_or_corrupt_artifacts_raise_stable_review_package_errors(self) -> None:
        """Missing/invalid evidence artifacts raise stable error codes and artifact names without mutating inputs.

        @verifies TW-LLR-086
        """

        target = self.dir / "trace-model.extended.json"
        original = target.read_bytes()
        target.write_text("{not-json", encoding="utf-8")
        with self.assertRaises(ReviewPackageError) as caught:
            self.build()
        self.assertEqual(caught.exception.code, "artifact-invalid")
        self.assertEqual(caught.exception.artifact, "trace-model.extended.json")
        target.write_text("[]", encoding="utf-8")
        with self.assertRaises(ReviewPackageError) as caught:
            self.build()
        self.assertEqual(caught.exception.code, "artifact-invalid")
        target.unlink()
        with self.assertRaises(ReviewPackageError) as caught:
            self.build()
        self.assertEqual(caught.exception.code, "artifact-missing")
        self.assertEqual(caught.exception.artifact, "trace-model.extended.json")
        target.write_bytes(original)
        overlay = self.dir / "hierarchy-overlay.json"
        overlay_original = overlay.read_bytes()
        overlay.unlink()
        with self.assertRaises(ReviewPackageError) as caught:
            self.build()
        self.assertEqual(caught.exception.code, "artifact-missing")
        self.assertEqual(caught.exception.artifact, "hierarchy-overlay.json")
        overlay.write_bytes(overlay_original)
        # A bad baseline model is reported the same way; the current directory is untouched.
        old_base, old_ext, old_hier = _make_models()
        old_dir, _raw = _write_evidence(self.root / "bad-old", old_base, old_ext, old_hier)
        (old_dir / "trace-model.extended.json").unlink()
        with self.assertRaises(ReviewPackageError) as caught:
            self.build(compare_to={"evidence": _evidence(id="ev_old", isActive=False), "evidence_dir": old_dir})
        self.assertEqual(caught.exception.code, "artifact-missing")
        self.assertEqual(caught.exception.artifact, "trace-model.extended.json")
        self.assertEqual((self.dir / "trace-model.extended.json").read_bytes(), original)
        # With restored files the package builds again.
        self.assertIs(verify_review_package(self.build()[0])["ok"], True)

    def test_verifier_rejects_unsafe_or_incomplete_archives(self) -> None:
        """Independent verifier rejects non-ZIP input, unsafe entry paths, missing entries and dropped files.

        @verifies TW-LLR-085
        """

        data, _manifest = self.build()
        with self.assertRaises(ReviewPackageError) as caught:
            verify_review_package(b"not a zip")
        self.assertEqual(caught.exception.code, "invalid-zip")
        with self.assertRaises(ReviewPackageError) as caught:
            verify_review_package("not bytes")  # type: ignore[arg-type]
        self.assertEqual(caught.exception.code, "invalid-input")
        for unsafe in ("../evil.txt", "/abs.txt", "dir/file.txt", "a\\b.txt"):
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as bad:
                bad.writestr(unsafe, b"x")
            with self.assertRaises(ReviewPackageError, msg=unsafe) as caught:
                verify_review_package(buffer.getvalue())
            self.assertEqual(caught.exception.code, "unsafe-entry")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as incomplete:
            incomplete.writestr("README.txt", b"x")
        with self.assertRaises(ReviewPackageError) as caught:
            verify_review_package(buffer.getvalue())
        self.assertEqual(caught.exception.code, "missing-entry")
        # A zip that drops an optional file without updating manifest/SHA256SUMS fails integrity.
        archive = zipfile.ZipFile(io.BytesIO(data))
        files = {n: archive.read(n) for n in archive.namelist() if n != "README.txt"}
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as broken:
            for n in sorted(files):
                broken.writestr(n, files[n])
        with self.assertRaises(ReviewPackageError) as caught:
            verify_review_package(out.getvalue())
        self.assertIn(caught.exception.code, ("missing-entry", "checksum-coverage", "checksum-mismatch"))

    def test_filename_is_ascii_header_safe(self) -> None:
        """Download filename is ASCII/header-safe with project/evidence fallbacks and bounded length.

        @verifies TW-LLR-086
        """

        self.assertEqual(review_package_filename("纯中文项目", "ev_abc"), "TraceWeave-review-project-ev_abc.zip")
        self.assertEqual(review_package_filename("Core Avionics v2", "ev_abc"), "TraceWeave-review-core-avionics-v2-ev_abc.zip")
        weird = review_package_filename('A/B\\C\r\n"<script> 飞控', "ev_abc/../x")
        self.assertRegex(weird, r"^[A-Za-z0-9._-]+$")
        self.assertTrue(weird.startswith("TraceWeave-review-"))
        self.assertTrue(weird.endswith(".zip"))
        self.assertFalse(any(ch in weird for ch in '<>"\\\r\n'))
        self.assertLessEqual(len(weird), 110)
        long_name = review_package_filename("A" * 300, "ev_" + "b" * 300)
        self.assertRegex(long_name, r"^[A-Za-z0-9._-]+$")
        self.assertLessEqual(len(long_name), 120)
        self.assertEqual(review_package_filename("", ""), "TraceWeave-review-project-evidence.zip")

    # -- bounded scrub / verifier hardening / fallback gaps ------------------

    def test_audit_detail_scrub_caps_depth_items_keys_and_strings(self) -> None:
        """Audit detail scrubbing bounds depth, list items and keys to 50, strings to 400 and redacts absolute paths.

        @verifies TW-LLR-083
        """

        self.assertEqual(
            _scrub_json({"a": {"b": {"c": {"d": {"e": 1}}}}}),
            {"a": {"b": {"c": {"d": {"e": "[truncated-depth]"}}}}},
        )
        listed = _scrub_json({"items": list(range(60))})["items"]
        self.assertEqual(len(listed), 51)
        self.assertEqual(listed[:50], list(range(50)))
        self.assertEqual(listed[50], "[truncated +10 items]")
        keyed = _scrub_json({"keys": {f"k{i:02d}": i for i in range(60)}})["keys"]
        self.assertEqual(len(keyed), 51)
        self.assertEqual(keyed["_truncated"], "+10 keys")
        self.assertEqual(sorted(k for k in keyed if k != "_truncated"), [f"k{i:02d}" for i in range(50)])
        long_text = "x" * 401
        self.assertEqual(_scrub_string(long_text), "x" * 399 + "…")
        self.assertEqual(len(_scrub_string(long_text)), 400)
        self.assertEqual(_scrub_string("y" * 400), "y" * 400)
        self.assertEqual(_scrub_string("/Users/someone/secret/file.py"), "[redacted-path]")
        self.assertEqual(_scrub_string("C:\\Users\\someone\\file.py"), "[redacted-path]")

    def test_verifier_rejects_extra_duplicate_and_manifest_tampering(self) -> None:
        """Verifier rejects extra/duplicate entries and tampered manifest contents, digest or statistics even with recomputed sums.

        @verifies TW-LLR-085
        """

        data, _manifest = self.build()
        archive = zipfile.ZipFile(io.BytesIO(data))
        files = {name: archive.read(name) for name in archive.namelist()}
        archive.close()
        with self.assertRaises(ReviewPackageError) as caught:
            verify_review_package(_rewrite_zip(data, replace={"unexpected.txt": b"not declared"}))
        self.assertEqual(caught.exception.code, "unexpected-entry")
        duplicate = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(duplicate, "w", zipfile.ZIP_DEFLATED) as rebuilt:
                for name in sorted(files):
                    rebuilt.writestr(name, files[name])
                    if name == "README.txt":
                        rebuilt.writestr(name, files[name])
        with self.assertRaises(ReviewPackageError) as caught:
            verify_review_package(duplicate.getvalue())
        self.assertEqual(caught.exception.code, "duplicate-entry")
        manifest = verify_review_package(data)["manifest"]

        def forged_with(mutate: Any) -> bytes:
            forged = json.loads(json.dumps(manifest))
            mutate(forged)
            payload = json.dumps(forged, ensure_ascii=False, sort_keys=True).encode("utf-8")
            return _rewrite_zip(data, replace={"manifest.json": payload}, recompute_sums=True)

        def wrong_size(candidate: dict[str, Any]) -> None:
            entry = next(item for item in candidate["contents"] if item["path"] == "README.txt")
            entry["sizeBytes"] += 1

        with self.assertRaises(ReviewPackageError) as caught:
            verify_review_package(forged_with(wrong_size))
        self.assertEqual(caught.exception.code, "manifest-content")
        self.assertEqual(caught.exception.artifact, "README.txt")

        def wrong_packaged_digest(candidate: dict[str, Any]) -> None:
            candidate["packagedArtifactDigests"]["base"] = "0" * 64

        with self.assertRaises(ReviewPackageError) as caught:
            verify_review_package(forged_with(wrong_packaged_digest))
        self.assertEqual(caught.exception.code, "manifest-content")

        def wrong_statistics(candidate: dict[str, Any]) -> None:
            candidate["statistics"]["matrixRows"] += 1

        with self.assertRaises(ReviewPackageError) as caught:
            verify_review_package(forged_with(wrong_statistics))
        self.assertEqual(caught.exception.code, "manifest-content")
        self.assertIs(verify_review_package(data)["ok"], True)

    def test_matrix_missing_or_invalid_hierarchy_requirements_fallback_to_base(self) -> None:
        """Missing, invalid or empty hierarchy requirements fall back to base rows and default absent levels to LLR.

        @verifies TW-LLR-081
        """

        base, extended, hierarchy = _make_models()
        for requirement in base["requirements"]:
            requirement.pop("level", None)
        missing = dict(extended)
        missing.pop("hierarchy", None)
        raw, count, by_level = traceability_matrix_csv(base, missing)
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
        self.assertEqual(count, 2)
        self.assertEqual([r[:2] for r in rows[1:]], [["LLR", "REQ-LLR-001"], ["LLR", "REQ-LLR-002"]])
        self.assertEqual(by_level, {"LLR": 2})
        for invalid in (None, {"not": "a list"}, "BAD", []):
            extended["hierarchy"] = dict(hierarchy)
            extended["hierarchy"]["requirements"] = invalid
            raw, count, by_level = traceability_matrix_csv(base, extended)
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
            self.assertEqual(count, 2)
            self.assertEqual([r[:2] for r in rows[1:]], [["LLR", "REQ-LLR-001"], ["LLR", "REQ-LLR-002"]])
            self.assertEqual(by_level, {"LLR": 2})

    def test_cli_main_verifies_valid_zip_and_reports_stable_failure_code(self) -> None:
        """CLI ``--verify`` returns 0 with a summary for a valid package and 2 with a stable code for tampering.

        @verifies TW-LLR-085
        """

        data, manifest = self.build()
        good = self.root / "review-good.zip"
        good.write_bytes(data)
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(["--verify", str(good)])
        self.assertEqual(code, 0)
        summary = json.loads(stdout.getvalue())
        self.assertIs(summary["ok"], True)
        self.assertEqual(summary["schemaVersion"], manifest["schemaVersion"])
        self.assertEqual(summary["evidenceRevisionId"], "ev_current")
        self.assertEqual(summary["fileCount"], len(manifest["files"]))
        self.assertEqual(summary["files"], sorted(manifest["files"]))
        bad = self.root / "review-bad.zip"
        bad.write_bytes(_rewrite_zip(data, replace={"summary.html": b"<html>tampered</html>"}))
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(["--verify", str(bad)])
        self.assertEqual(code, 2)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("review_package: checksum-mismatch", stderr.getvalue())
        self.assertNotIn(str(self.root), stdout.getvalue() + stderr.getvalue())
        self.assertIs(verify_review_package(data)["ok"], True)


# ---------------------------------------------------------------------------
# HTTP API tests
# ---------------------------------------------------------------------------


class _ReviewPipeline(FakePipeline):
    """FakePipeline that writes hierarchy models with real source secrets and variants."""

    def __init__(self) -> None:
        super().__init__()
        self.llr_text = "原始审阅需求正文"

    def build_evidence_bundle(self, **kwargs: Any) -> dict[str, Any]:
        summary = super().build_evidence_bundle(**kwargs)
        out_dir = Path(kwargs["out_dir"])
        base_path = out_dir / "trace-model.json"
        ext_path = out_dir / "trace-model.extended.json"
        base = json.loads(base_path.read_text(encoding="utf-8"))
        extended = json.loads(ext_path.read_text(encoding="utf-8"))
        code_contents = {
            "src/main.c": "int main(void) { /* API_SECRET_SOURCE_BODY_7d2a */ return 0; }\n",
            "src/only_source.c": "/* API_SECRET_SECOND_BODY_1f0c */\n",
        }
        base["codeContents"] = dict(code_contents)
        extended["codeContents"] = dict(code_contents)
        hierarchy = extended["hierarchy"]
        hierarchy.update(
            {
                "schemaVersion": "traceweave.hierarchy/v1",
                "levels": [
                    {"id": "TOP", "name": "顶层", "order": 0},
                    {"id": "HLR", "name": "高层", "order": 1},
                    {"id": "LLR", "name": "底层", "order": 2},
                ],
                "requirements": [
                    {"id": "FAKE-TOP-001", "title": "顶层目标", "text": "顶层正文", "level": "TOP", "status": "Approved"},
                    {"id": "FAKE-HLR-001", "title": "高层需求", "text": "高层正文", "level": "HLR", "status": "Approved"},
                    {"id": "FAKE-LLR-001", "title": "底层需求一", "text": self.llr_text, "level": "LLR", "status": "Draft"},
                    {"id": "FAKE-LLR-002", "title": "底层需求二", "text": "不变正文", "level": "LLR", "status": "Draft"},
                ],
                "links": [
                    {"id": "LNK-1", "upstreamId": "FAKE-HLR-001", "downstreamId": "FAKE-LLR-001", "relation": "refines", "status": "active"}
                ],
                "index": {"byRequirement": {}},
                "traceGaps": [],
                "issues": [],
                "stats": {"top": 1, "high": 1, "low": 2, "requirements": 4, "links": 1, "topToHigh": 0, "highToLow": 1, "rawLinkRows": 1, "unresolvedLinks": 0, "traceGaps": 0, "issues": 0, "reversedLinks": 0},
            }
        )
        extended["codeLocations"] = [
            {
                "uid": "loc-0001",
                "requirementId": "FAKE-LLR-001",
                "file": "src/main.c",
                "symbol": "main",
                "tag": "@satisfies",
                "status": "linked",
                "anchorLine": 1,
            }
        ]
        base_path.write_text(json.dumps(base, ensure_ascii=False, indent=2), encoding="utf-8")
        ext_path.write_text(json.dumps(extended, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "hierarchy-overlay.json").write_text(json.dumps(hierarchy, ensure_ascii=False, indent=2), encoding="utf-8")
        return summary


class ReviewPackageApiTests(PlatformCase):
    """Read-only review-package endpoint through the real service + HTTP server."""

    def _pipeline(self) -> _ReviewPipeline:
        pipeline = _ReviewPipeline()
        self.start(fake=pipeline)
        return pipeline

    def _build(self, pid: str, pipeline: _ReviewPipeline, text: str, generated_at: str) -> str:
        pipeline.llr_text = text
        resp = self.request("POST", f"/api/projects/{pid}/evidence-builds", {"generatedAt": generated_at})
        self.assertEqual(resp.status, 202, resp.text[:500])
        payload = resp.json()
        job = self.wait_job(payload["job"]["id"])
        self.assertEqual(job["status"], "succeeded", job)
        return payload["evidenceRevision"]["id"]

    def _ready(self, *, name: str = "审阅交付验收", description: str = "R6 API test") -> tuple[str, _ReviewPipeline, str]:
        pipeline = _ReviewPipeline()
        self.start(fake=pipeline)
        project = self.create_project(name, description=description)
        pid = project["id"]
        self.import_source_ok(pid, preset="adm-core", display_name="核心源码")
        self.import_snapshot_ok(pid)
        eid = self._build(pid, pipeline, "原始审阅需求正文", "2026-12-22T00:00:01Z")
        activated = self.request("POST", f"/api/projects/{pid}/evidence-revisions/{eid}/activate", {"actor": "reviewer"})
        self.assertEqual(activated.status, 200, activated.text[:500])
        return pid, pipeline, eid

    def _package(self, pid: str, eid: str, query: str = "") -> Response:
        return self.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/review-package{query}")

    def test_download_headers_deterministic_valid_and_readonly(self) -> None:
        """Real HTTP GET returns an attached, no-store review ZIP with redaction and byte-identical read-only repeats.

        @verifies TW-LLR-077
        @verifies TW-LLR-080
        @verifies TW-LLR-083
        @verifies TW-LLR-084
        @verifies TW-LLR-086
        """

        pipeline = _ReviewPipeline()
        self.start(fake=pipeline)
        project = self.create_project("ADM Review Project", description="header / determinism / readonly")
        pid = project["id"]
        src = self.import_source_ok(pid, preset="adm-core", display_name="ADM 核心源码")
        snap = self.import_snapshot_ok(pid)
        eid = self._build(pid, pipeline, "审阅需求正文：新鲜度判定", "2026-12-22T00:00:01Z")
        self.assertEqual(self.request("POST", f"/api/projects/{pid}/evidence-revisions/{eid}/activate", {"actor": "reviewer"}).status, 200)
        artifact_dir = self.data_dir / "projects" / pid / "evidence-revisions" / eid
        original = {p.name: p.read_bytes() for p in artifact_dir.iterdir() if p.is_file()}
        before_detail = self.detail(pid)
        before_audit = self.request("GET", f"/api/projects/{pid}/audit").json()

        resp = self._package(pid, eid)
        self.assertEqual(resp.status, 200, resp.text[:300])
        self.assertEqual(resp.headers.get("Content-Type"), "application/zip")
        self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
        self.assertIsNone(resp.headers.get("Access-Control-Allow-Origin"))
        filename = review_package_filename("ADM Review Project", eid)
        self.assertEqual(resp.headers.get("Content-Disposition"), f'attachment; filename="{filename}"')
        self.assertRegex(resp.headers.get("Content-Disposition"), r'^attachment; filename="[A-Za-z0-9._-]+"$')
        result = verify_review_package(resp.raw)
        self.assertIs(result["ok"], True)
        archive = zipfile.ZipFile(io.BytesIO(resp.raw))
        self.assertEqual(archive.namelist(), sorted(archive.namelist()))
        manifest = result["manifest"]
        self.assertEqual(manifest["schemaVersion"], "traceweave.review-package/v1")
        self.assertEqual(manifest["project"]["id"], pid)
        self.assertEqual(manifest["project"]["name"], "ADM Review Project")
        self.assertIn("adm-core", manifest["scope"]["source"]["preset"])
        self.assertEqual(manifest["scope"]["source"]["cmakeVersion"], "3.28.3")
        self.assertEqual(manifest["scope"]["requirementSnapshot"]["id"], snap["id"])
        self.assertEqual(manifest["evidence"]["id"], eid)
        self.assertEqual(manifest["evidence"]["status"], "ready")
        self.assertIs(manifest["evidence"]["isActive"], True)
        self.assertEqual(manifest["evidence"]["generatedAt"], "2026-12-22T00:00:01Z")
        self.assertEqual(manifest["evidence"]["sourceRevisionId"], src["sourceRevision"]["id"])
        self.assertEqual(manifest["evidence"]["requirementSnapshotId"], snap["id"])
        # Source bodies are absent from every file; requirement text remains.
        for name in archive.namelist():
            raw = archive.read(name)
            self.assertNotIn(b"API_SECRET_SOURCE_BODY_7d2a", raw, name)
            self.assertNotIn(b"API_SECRET_SECOND_BODY_1f0c", raw, name)
        for model_name in ("trace-model.json", "trace-model.extended.json"):
            self.assertEqual(json.loads(archive.read(model_name))["codeContents"], {})
        rows = list(csv.reader(io.StringIO(archive.read("traceability-matrix.csv").decode("utf-8-sig"))))
        self.assertEqual(len(rows), 5)
        self.assertEqual([r[0] for r in rows[1:]], ["TOP", "HLR", "LLR", "LLR"])
        self.assertIn("审阅需求正文：新鲜度判定", archive.read("traceability-matrix.csv").decode("utf-8-sig"))
        self.assertEqual(manifest["originalArtifactDigests"]["base"], hashlib.sha256(original["trace-model.json"]).hexdigest())
        self.assertEqual(manifest["originalArtifactDigests"]["extended"], hashlib.sha256(original["trace-model.extended.json"]).hexdigest())
        self.assertNotIn("baseline-diff.json", archive.namelist())
        self.assertNotIn("compareTo", manifest)
        self.assertEqual(manifest["auditLog"]["included"], True)
        self.assertGreater(manifest["auditLog"]["eventCount"], 0)
        audit_doc = json.loads(archive.read("audit-log.json"))
        self.assertEqual(audit_doc["events"][0]["action"], "evidence_activated")
        self.assertEqual(audit_doc["sourceEventCount"], len(before_audit["audit"]))
        self.assertIs(audit_doc["truncated"], False)
        # SHA/isActive etc. never expose the data-dir absolute path.
        for name in archive.namelist():
            self.assertNotIn(str(self.data_dir).encode("utf-8"), archive.read(name), name)
        # Same input -> identical bytes; repeated GET is read-only.
        again = self._package(pid, eid)
        self.assertEqual(again.status, 200)
        self.assertEqual(again.raw, resp.raw)
        self.assertEqual(self.detail(pid), before_detail)
        self.assertEqual(self.request("GET", f"/api/projects/{pid}/audit").json(), before_audit)
        for name, raw in original.items():
            self.assertEqual((artifact_dir / name).read_bytes(), raw)
        self.assertEqual(sorted(p.name for p in artifact_dir.iterdir() if p.is_file()), sorted(original))
        self.assertIsNone(self.detail(pid)["evidenceRevisions"][0]["error"])

    def test_compare_to_selects_baseline_and_reports_diff_only_when_requested(self) -> None:
        """HTTP compareTo selects the old baseline, keeps the requested revision as new, and allows a same-ID zero diff.

        @verifies TW-LLR-077
        """

        pid, pipeline, e1 = self._ready()
        e2 = self._build(pid, pipeline, "修改后的审阅需求正文", "2026-12-22T00:00:02Z")
        self.assertEqual(self._package(pid, e2).status, 200)
        current = self._package(pid, e2)
        self.assertNotIn("baseline-diff.json", zipfile.ZipFile(io.BytesIO(current.raw)).namelist())
        # e1 is selected as old/baseline, e2 is the current/new side.
        resp = self._package(pid, e2, f"?compareTo={e1}")
        self.assertEqual(resp.status, 200, resp.text[:300])
        self.assertEqual(resp.headers.get("Content-Type"), "application/zip")
        archive = zipfile.ZipFile(io.BytesIO(resp.raw))
        self.assertIn("baseline-diff.json", archive.namelist())
        stored = json.loads(archive.read("baseline-diff.json"))
        self.assertEqual(stored["schemaVersion"], "traceweave.baseline-diff/v1")
        self.assertEqual(stored["summary"]["requirementsChanged"], 1)
        self.assertEqual(stored["summary"]["totalChanges"], 1)
        self.assertEqual(stored["summary"]["suspectCandidateCount"], 2)
        self.assertEqual(stored["requirements"]["changed"][0]["id"], "FAKE-LLR-001")
        self.assertEqual(stored["requirements"]["changed"][0]["changes"]["text"], {"old": "原始审阅需求正文", "new": "修改后的审阅需求正文"})
        manifest = verify_review_package(resp.raw)["manifest"]
        self.assertEqual(manifest["compareTo"]["baselineEvidenceRevisionId"], e1)
        self.assertEqual(manifest["compareTo"]["currentEvidenceRevisionId"], e2)
        self.assertEqual(manifest["compareTo"]["summary"], stored["summary"])
        self.assertIs(manifest["compareTo"]["containsRequirementText"], True)
        self.assertIs(manifest["compareTo"]["containsSourceCode"], False)
        self.assertIs(manifest["contentSummary"]["baselineDiffIncluded"], True)
        self.assertEqual({c["path"]: c["role"] for c in manifest["contents"]}["baseline-diff.json"], "baseline-diff-optional")
        self.assertIn("原始审阅需求正文".encode("utf-8"), archive.read("baseline-diff.json"))
        for name in archive.namelist():
            self.assertNotIn(b"API_SECRET_SOURCE_BODY_7d2a", archive.read(name), name)
        page = archive.read("summary.html").decode("utf-8")
        self.assertIn("基线对比", page)
        self.assertIn("未确认机器候选", page)
        # Reverse direction: e2 becomes old, e1 becomes new.
        rev = self._package(pid, e1, f"?compareTo={e2}")
        self.assertEqual(rev.status, 200)
        rev_diff = json.loads(zipfile.ZipFile(io.BytesIO(rev.raw)).read("baseline-diff.json"))
        self.assertEqual(rev_diff["requirements"]["changed"][0]["changes"]["text"], {"old": "修改后的审阅需求正文", "new": "原始审阅需求正文"})
        # Comparing a revision with itself is a valid zero diff.
        same = self._package(pid, e2, f"?compareTo={e2}")
        self.assertEqual(same.status, 200)
        same_diff = json.loads(zipfile.ZipFile(io.BytesIO(same.raw)).read("baseline-diff.json"))
        self.assertEqual(same_diff["summary"]["totalChanges"], 0)
        self.assertEqual(same_diff["summary"]["suspectCandidateCount"], 0)
        self.assertNotEqual(resp.raw, current.raw)
        # Query encoding survives URL percent-encoding of the id.
        encoded = self._package(pid, e2, f"?compareTo={e1.replace('_', '%5F')}")
        self.assertEqual(encoded.status, 200)
        self.assertEqual(encoded.raw, resp.raw)

    def test_not_found_cross_project_not_ready_and_bad_compare_errors(self) -> None:
        """HTTP review package returns 404 for unknown/cross-project IDs and 409 with status/side for non-ready evidence.

        @verifies TW-LLR-077
        """

        pid, pipeline, e1 = self._ready()
        self.import_source_ok(pid)
        # A second project with its own ready evidence.
        project_b = self.create_project("审阅 B 项目")
        pid_b = project_b["id"]
        self.import_source_ok(pid_b)
        self.import_snapshot_ok(pid_b)
        eb = self._build(pid_b, pipeline, "B 项目正文", "2026-12-22T00:00:01Z")
        self.assert_error(self._package("prj_missing", e1), 404, "NOT_FOUND")
        self.assert_error(self._package(pid, "ev_missing"), 404, "NOT_FOUND")
        self.assert_error(self._package(pid_b, e1), 404, "NOT_FOUND")
        self.assert_error(self._package(pid, eb), 404, "NOT_FOUND")
        self.assertEqual(self._package(pid_b, eb).status, 200)
        self.assert_error(self._package(pid, e1, f"?compareTo={eb}"), 404, "NOT_FOUND")
        self.assert_error(self._package(pid, e1, "?compareTo=ev_missing"), 404, "NOT_FOUND")
        self.assert_error(self._package(pid, e1, f"?compareTo={e1}&compareTo={e1}"), 400, "VALIDATION_ERROR")

        # Non-ready current evidence (queued/building) and non-ready baseline are 409.
        gate = threading.Event()
        pipeline.build_gate = gate
        try:
            pending = self.request("POST", f"/api/projects/{pid}/evidence-builds", {"generatedAt": "2026-12-22T00:00:03Z"})
            self.assertEqual(pending.status, 202, pending.text[:300])
            e_pending = pending.json()["evidenceRevision"]["id"]
            job_id = pending.json()["job"]["id"]
            err = self.assert_error(self._package(pid, e_pending), 409, "CONFLICT")
            self.assertEqual(err["details"]["evidenceRevisionId"], e_pending)
            self.assertIn(err["details"]["status"], ("queued", "building"))
            err = self.assert_error(self._package(pid, e1, f"?compareTo={e_pending}"), 409, "CONFLICT")
            self.assertEqual(err["details"]["side"], "compareTo")
            self.assertEqual(err["details"]["evidenceRevisionId"], e_pending)
            self.assertIn(err["details"]["status"], ("queued", "building"))
        finally:
            gate.set()
            pipeline.build_gate = None
        job = self.wait_job(job_id)
        self.assertEqual(job["status"], "succeeded", job)
        self.assertEqual(self._package(pid, e_pending).status, 200)
        # A failed evidence revision is also not downloadable (409).
        pipeline.build_error = IngestionError("构建故意失败（审阅包 409 测试）", upstream_code="REVIEW_TEST_FAIL")
        try:
            failed = self.request("POST", f"/api/projects/{pid}/evidence-builds", {"generatedAt": "2026-12-22T00:00:04Z"})
            self.assertEqual(failed.status, 202, failed.text[:300])
            e_failed = failed.json()["evidenceRevision"]["id"]
            self.assertEqual(self.wait_job(failed.json()["job"]["id"])["status"], "failed")
            err = self.assert_error(self._package(pid, e_failed), 409, "CONFLICT")
            self.assertEqual(err["details"]["status"], "failed")
        finally:
            pipeline.build_error = None
        # The earlier ready evidence remains usable and no active pointer changed.
        self.assertEqual(self._package(pid, e1).status, 200)
        self.assertEqual(self.detail(pid)["active"]["evidenceRevisionId"], e1)

    def test_invalid_query_parameters_and_non_get_are_rejected_with_json_envelope(self) -> None:
        """Invalid/duplicate/blank/overlong query parameters and non-GET methods return JSON error envelopes.

        @verifies TW-LLR-077
        @verifies TW-LLR-086
        """

        pid, _pipeline, eid = self._ready()
        cases = [
            "?foo=bar",
            "?download=1",
            f"?compareTo={eid}&download=1",
            "?compareTo=",
            f"?compareTo={eid}&compareTo={eid}",
            "?compareTo=+++",
            "?compareTo=" + "x" * 129,
            "?compareTo=ev_bad%0Aid",
        ]
        for query in cases:
            resp = self._package(pid, eid, query)
            err = self.assert_error(resp, 400, "VALIDATION_ERROR")
            self.assertIsInstance(err.get("message"), str)
            self.assertIn("application/json", resp.headers.get("Content-Type", ""))
            self.assertNotIn("Traceback", resp.text)
            self.assertNotIn("File \"", resp.text)
        # The plain endpoint still works after rejected variants.
        self.assertEqual(self._package(pid, eid).status, 200)
        # POST/PUT/DELETE are not review-package writes (there are no write routes).
        post = self.request("POST", f"/api/projects/{pid}/evidence-revisions/{eid}/review-package", {})
        self.assertIn(post.status, (404, 405))
        self.assertIsInstance(post.json().get("error"), dict)
        put = self.request("PUT", f"/api/projects/{pid}/evidence-revisions/{eid}/review-package", {})
        self.assertEqual(put.status, 405)

    def test_corrupt_missing_artifacts_409_and_unexpected_failure_500_generic(self) -> None:
        """Missing/corrupt artifacts return 409 with artifact details; unexpected failures return a generic 500 envelope.

        @verifies TW-LLR-086
        """

        pid, _pipeline, eid = self._ready()
        artifact_dir = self.data_dir / "projects" / pid / "evidence-revisions" / eid
        base = artifact_dir / "trace-model.json"
        original_base = base.read_bytes()
        before = self.detail(pid)
        try:
            base.write_text("{ broken json", encoding="utf-8")
            err = self.assert_error(self._package(pid, eid), 409, "CONFLICT")
            self.assertEqual(err["details"]["artifact"], "trace-model.json")
            self.assertNotIn(str(self.data_dir), json.dumps(err, ensure_ascii=False))
            self.assertNotIn("Traceback", json.dumps(err))
            base.unlink()
            err = self.assert_error(self._package(pid, eid), 409, "CONFLICT")
            self.assertEqual(err["details"]["artifact"], "trace-model.json")
            base.write_bytes(original_base)
            ext = artifact_dir / "trace-model.extended.json"
            ext_original = ext.read_bytes()
            ext.write_text("[]", encoding="utf-8")
            err = self.assert_error(self._package(pid, eid), 409, "CONFLICT")
            self.assertEqual(err["details"]["artifact"], "trace-model.extended.json")
            ext.write_bytes(ext_original)
            self.assertEqual(self.detail(pid), before)
            self.assertEqual(self._package(pid, eid).status, 200)
        finally:
            base.write_bytes(original_base)
            if not ext.exists() or ext.read_bytes() != ext_original:  # pragma: no cover
                ext.write_bytes(ext_original)
        # An unexpected generation failure becomes a generic 500 JSON envelope,
        # never a traceback or internal message.
        service = self.service
        assert service is not None
        original_method = service.review_package

        def boom(*args: Any, **kwargs: Any) -> tuple[bytes, str]:
            raise RuntimeError("SECRET_INTERNAL_STACK /Users/private/machine/path.py")

        service.review_package = boom  # type: ignore[method-assign]
        try:
            with self.assertLogs("traceweave_platform.server", level="ERROR"):
                resp = self._package(pid, eid)
            self.assertEqual(resp.status, 500)
            self.assertIn("application/json", resp.headers.get("Content-Type", ""))
            self.assertEqual(resp.json(), {"error": {"code": "INTERNAL_ERROR", "message": "服务器内部错误"}})
            self.assertNotIn("SECRET_INTERNAL_STACK", resp.text)
            self.assertNotIn("Traceback", resp.text)
            self.assertNotIn(str(self.data_dir), resp.text)
        finally:
            service.review_package = original_method  # type: ignore[method-assign]
        self.assertEqual(self._package(pid, eid).status, 200)

    def test_filename_fallback_for_unicode_project_name_and_audit_not_grown(self) -> None:
        """Unicode project names yield ASCII fallback download filenames and downloading does not grow the audit log.

        @verifies TW-LLR-084
        @verifies TW-LLR-086
        """

        pipeline = _ReviewPipeline()
        self.start(fake=pipeline)
        project = self.create_project("飞控审阅 / 核心 <\"v1\">", description="中文项目名 fallback")
        pid = project["id"]
        self.import_source_ok(pid)
        self.import_snapshot_ok(pid)
        eid = self._build(pid, pipeline, "中文项目名审阅正文", "2026-12-22T00:00:01Z")
        audit_before = self.request("GET", f"/api/projects/{pid}/audit").json()
        self.assertEqual(len(audit_before["audit"]), len(self.detail(pid)["audit"]))
        resp = self._package(pid, eid)
        self.assertEqual(resp.status, 200, resp.text[:300])
        disposition = resp.headers.get("Content-Disposition", "")
        self.assertRegex(disposition, r'^attachment; filename="TraceWeave-review-[A-Za-z0-9._-]+\.zip"$')
        self.assertEqual(disposition, f'attachment; filename="{review_package_filename(project["name"], eid)}"')
        self.assertNotIn("飞控", disposition)
        self.assertNotIn("<", disposition)
        self.assertIs(verify_review_package(resp.raw)["ok"], True)
        # Read-only: download neither appends audit rows nor changes detail.
        self.assertEqual(self.request("GET", f"/api/projects/{pid}/audit").json(), audit_before)
        detail = self.detail(pid)
        self.assertIsNone(detail["active"])
        self.assertEqual([e["status"] for e in detail["evidenceRevisions"]], ["ready"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main(verbosity=2)
