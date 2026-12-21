"""One end-to-end probe through the real ingestion pipeline (real CMake configure)."""

from __future__ import annotations

import io
import json
import shutil
import unittest
import zipfile
from pathlib import Path

try:
    from ._support import REPO_ROOT, AuditCase
except ImportError:  # direct execution
    from _support import REPO_ROOT, AuditCase  # type: ignore[no-redef]

ROLES = ("top", "high", "low", "links")


def zip_directory(root: Path) -> bytes:
    buf = io.BytesIO()
    skip_dirs = {"__pycache__", ".git", ".hg", ".svn", "CMakeFiles"}
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file in sorted(p for p in root.rglob("*") if p.is_file()):
            rel = file.relative_to(root)
            if any(part in skip_dirs or part.startswith("cmake-build-") for part in rel.parts[:-1]):
                continue
            if file.name in {"CMakeCache.txt", ".DS_Store"}:
                continue
            zf.write(file, rel.as_posix())
    return buf.getvalue()


class RealIntegrationTests(AuditCase):
    def test_real_pipeline_model_has_no_absolute_paths_and_is_marked_non_demo(self) -> None:
        if not shutil.which("cmake"):
            self.skipTest("cmake is not installed")
        adm = REPO_ROOT / "examples" / "cmake-adm"
        multi = REPO_ROOT / "examples" / "multi-level-adm"
        if not (adm / "CMakeLists.txt").is_file() or not (multi / "requirements").is_dir():
            self.skipTest("repository examples are unavailable")
        self.start(fake=None)
        project_name = "<b>Real Audit</b> & 审计"
        status, _headers, data, raw = self.json_request(
            "POST", "/api/projects", {"name": project_name, "description": "<script>alert(1)</script>"}
        )
        self.assertEqual(status, 201, raw[:300])
        pid = data["project"]["id"]
        # Real archive upload + real CMake File API configure in the background job.
        status, _headers, data, raw = self.upload_archive(pid, zip_directory(adm), "adm.zip", preset="adm-core")
        self.assertEqual(status, 202, raw[:300])
        job = self.wait_job(data["job"]["id"], timeout=60)
        self.assertEqual(job["status"], "succeeded", job)
        src_id = data["sourceRevision"]["id"]
        status, _headers, rev, raw = self.json_request("GET", f"/api/projects/{pid}/source-revisions/{src_id}")
        self.assertEqual(status, 200)
        self.assertEqual(rev["sourceRevision"]["status"], "ready")
        self.assertIsNotNone(rev["sourceRevision"]["summary"])
        self.assertNotIn(str(self.root), json.dumps(rev, ensure_ascii=False))
        # Real requirement snapshots (raw bytes with BOM/CRLF kept).
        files = {
            "top": (multi / "requirements" / "TOP_Snapshot.doors.csv").read_bytes().decode("utf-8"),
            "high": (multi / "requirements" / "HLR_Snapshot.doors.csv").read_bytes().decode("utf-8"),
            "low": (adm / "requirements" / "LLR_Snapshot.doors.csv").read_bytes().decode("utf-8"),
            "links": (multi / "requirements" / "TRACE_LINKS.doors.csv").read_bytes().decode("utf-8"),
        }
        body = {
            "label": "真实审计基线",
            "baseline": "AUDIT-B1",
            "files": {r: {"filename": f"{r}.csv", "content": files[r]} for r in ROLES},
        }
        status, _headers, snap, raw = self.json_request("POST", f"/api/projects/{pid}/requirement-snapshots", body)
        self.assertEqual(status, 201, raw[:500])
        self.assertEqual(snap["requirementSnapshot"]["counts"], {"top": 4, "high": 8, "low": 12, "links": 25})
        # Real engine/hierarchy evidence build.
        status, _headers, build, raw = self.json_request("POST", f"/api/projects/{pid}/evidence-builds", {})
        self.assertEqual(status, 202, raw[:300])
        job2 = self.wait_job(build["job"]["id"], timeout=60)
        self.assertEqual(job2["status"], "succeeded", job2)
        eid = build["evidenceRevision"]["id"]
        status, _headers, activated, raw = self.json_request(
            "POST", f"/api/projects/{pid}/evidence-revisions/{eid}/activate", {"actor": "audit"}
        )
        self.assertEqual(status, 200, raw[:300])
        self.assertEqual(activated["project"]["active"]["evidenceRevisionId"], eid)
        # Model JSON served by studio is the real model: demo:false, exact project
        # name, no absolute build/data/source-root/tmp path leakage.
        for name in ("trace-model.json", "trace-model.extended.json"):
            status, headers, raw = self.request("GET", f"/studio/{pid}/{name}")
            self.assertEqual(status, 200, raw[:300])
            self.assertEqual(headers.get("cache-control"), "no-store")
            self.assertEqual(headers.get("x-content-type-options"), "nosniff")
            model = json.loads(raw.decode("utf-8"))
            self.assertIs(model.get("demo"), False, (name, model.get("demo")))
            self.assertEqual(model["project"]["name"], project_name)
            self.assertEqual(model["project"]["baseline"], "AUDIT-B1")
            for needle in (str(self.root), str(REPO_ROOT), "/Users/", "/private/var/folders/"):
                self.assertNotIn(needle.encode("utf-8"), raw, (name, needle))
        # API detail also carries only relative/no host paths; raw error responses for
        # missing artifacts never reveal the data dir.
        status, _headers, _data, raw = self.json_request("GET", f"/api/projects/{pid}")
        self.assertEqual(status, 200)
        self.assertNotIn(str(self.root).encode(), raw)
        self.assertNotIn(str(REPO_ROOT).encode(), raw)
        self.assertNotIn(b"/Users/", raw)


if __name__ == "__main__":
    unittest.main()
