#!/usr/bin/env python3
"""Real-service acceptance driver for TraceWeave Platform Phase 1.

This is *not* a unit test: it expects a freshly started real server
(``python3 -m traceweave_platform serve``) with ``--allow-source-root`` pointed
at ``examples/`` and ``--studio-dist`` pointed at a built ``studio/dist``.
It drives the public HTTP API only, with real CMake configure, real frozen
engine/hierarchy builds and real ADM + synthetic ACME projects:

* ADM project 1: archive upload (zip) with preset ``adm-core``;
* ADM project 2: whitelisted ``sourcePath`` (``examples/cmake-adm``);
* ADM project 1: a second requirement snapshot with one changed LLR text,
  built as a second ready evidence revision and compared with the read-only
  baseline-diff endpoint (the first revision stays active);
* ACME project: a separately generated CMake project whose IDs use ACME-*
  prefixes only, uploaded as an archive with ACME requirement CSVs.

Usage::

    python3 platform/tests/e2e/real_acceptance.py full \
      --base-url http://127.0.0.1:PORT --data-dir /tmp/tw-data \
      --report /tmp/tw-acceptance.json --state /tmp/tw-state.json

    # after stopping and restarting the server on the same --data-dir:
    python3 platform/tests/e2e/real_acceptance.py verify-restart \
      --base-url http://127.0.0.1:PORT --data-dir /tmp/tw-data \
      --state /tmp/tw-state.json --report /tmp/tw-restart.json
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parents[3]
MISSING = object()
ROLES = ("top", "high", "low", "links")
REQ_FILES = {
    "top": "TOP_Snapshot.doors.csv",
    "high": "HLR_Snapshot.doors.csv",
    "low": "LLR_Snapshot.doors.csv",
    "links": "TRACE_LINKS.doors.csv",
}
ADM_OUTPUTS = ("trace-model.json", "trace-model.extended.json", "hierarchy-overlay.json")
EXPECTED_ADM_COUNTS = {"top": 4, "high": 8, "low": 12, "links": 25}
EXPECTED_ADM_SUMMARY = {
    "requirements": 12,
    "covered": 10,
    "gaps": 2,
    "coveragePct": 83.3,
    "validLocations": 14,
    "orphanReferences": 1,
    "totalAnnotations": 15,
    "issues": 1,
    "levels": {"top": 4, "high": 8, "low": 12, "links": 25, "traceGaps": 1, "issues": 0},
}
EXPECTED_ACME_SUMMARY = {
    "requirements": 3,
    "covered": 1,
    "gaps": 2,
    "coveragePct": 33.3,
    "validLocations": 1,
    "orphanReferences": 1,
    "totalAnnotations": 2,
    "issues": 1,
    "levels": {"top": 1, "high": 2, "low": 3, "links": 4, "traceGaps": 1, "issues": 0},
}


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class Client:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")

    def request(self, method: str, path: str, body: Any = MISSING, timeout: float = 120.0):
        data: Optional[bytes] = None
        headers: dict[str, str] = {}
        if body is not MISSING:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()

    def json(self, method: str, path: str, body: Any = MISSING, *, expect: Optional[int] = None) -> Any:
        status, headers, raw = self.request(method, path, body)
        if expect is not None and status != expect:
            raise AssertionError(f"{method} {path}: expected HTTP {expect}, got {status}: {raw[:800]!r}")
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            raise AssertionError(f"{method} {path}: response is not JSON (HTTP {status}): {raw[:400]!r}") from None

    def wait_job(self, jid: str, label: str, timeout: float = 240.0) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        last: Optional[dict[str, Any]] = None
        while time.monotonic() < deadline:
            last = self.json("GET", f"/api/jobs/{jid}", expect=200)
            if last["status"] in ("succeeded", "failed"):
                if last["status"] != "succeeded":
                    raise AssertionError(f"{label}: job {jid} failed: {last}")
                return last
            time.sleep(0.1)
        raise AssertionError(f"{label}: job {jid} did not finish; last={last}")


def zip_directory(root: Path) -> bytes:
    buf = io.BytesIO()
    skip_dirs = {"__pycache__", ".git", ".hg", ".svn", "CMakeFiles"}
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        files = sorted(p for p in root.rglob("*") if p.is_file())
        for file in files:
            rel = file.relative_to(root)
            if any(part in skip_dirs or part.startswith("cmake-build-") for part in rel.parts[:-1]):
                continue
            if file.name in {"CMakeCache.txt", ".DS_Store"}:
                continue
            zf.write(file, rel.as_posix())
    return buf.getvalue()


def create_project(client: Client, name: str, description: str) -> dict[str, Any]:
    payload = client.json("POST", "/api/projects", {"name": name, "description": description}, expect=201)
    project = payload["project"]
    assert project["name"] == name and project["id"].startswith("prj_"), project
    return project


def detail(client: Client, pid: str) -> dict[str, Any]:
    return client.json("GET", f"/api/projects/{pid}", expect=200)


def by_id(rows: list[dict[str, Any]], rid: str) -> dict[str, Any]:
    for row in rows:
        if row["id"] == rid:
            return row
    raise AssertionError(f"id {rid} not found in {[row['id'] for row in rows]}")


def import_source(
    client: Client,
    data_dir: Path,
    pid: str,
    archive: Optional[bytes] = None,
    filename: Optional[str] = None,
    source_path: Optional[str] = None,
    *,
    preset: Optional[str] = None,
    display_name: Optional[str] = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {}
    if archive is not None:
        body["archiveBase64"] = base64.b64encode(archive).decode("ascii")
        body["archiveFilename"] = filename
    if source_path is not None:
        body["sourcePath"] = source_path
    if preset is not None:
        body["preset"] = preset
    if display_name is not None:
        body["displayName"] = display_name
    payload = client.json("POST", f"/api/projects/{pid}/source-imports", body, expect=202)
    job = client.wait_job(payload["job"]["id"], "source_scan")
    sid = payload["sourceRevision"]["id"]
    assert job["resultId"] == sid, job
    rev = by_id(detail(client, pid)["sourceRevisions"], sid)
    assert rev["status"] == "ready", rev
    return rev


def import_snapshot(
    client: Client,
    data_dir: Path,
    pid: str,
    *,
    label: str,
    baseline: Optional[str] = None,
    files: dict[str, bytes],
    expect_counts: dict[str, int],
) -> dict[str, Any]:
    body_files = {}
    for role in ROLES:
        raw = files[role]
        body_files[role] = {"filename": REQ_FILES[role], "content": raw.decode("utf-8")}
    body: dict[str, Any] = {"label": label, "files": body_files, "actor": "acceptance"}
    if baseline is not None:
        body["baseline"] = baseline
    payload = client.json("POST", f"/api/projects/{pid}/requirement-snapshots", body, expect=201)
    snap = payload["requirementSnapshot"]
    assert snap["status"] == "staged", snap["status"]
    assert snap["counts"] == expect_counts, snap["counts"]
    assert snap["label"] == label and snap["baseline"] == baseline
    persisted = data_dir / "projects" / pid / "requirement-snapshots" / snap["id"] / "files"
    for role in ROLES:
        stored = (persisted / f"{role}.csv").read_bytes()
        assert stored == files[role], f"{role}: persisted bytes differ from submitted bytes"
        meta = next(item for item in snap["files"] if item["role"] == role)
        assert meta["sha256"] == sha256(files[role]) and meta["bytes"] == len(files[role]), meta
    return snap


def build_evidence(
    client: Client,
    pid: str,
    source_id: str,
    snapshot_id: str,
    *,
    generated_at: Optional[str] = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {"sourceRevisionId": source_id, "requirementSnapshotId": snapshot_id, "actor": "acceptance"}
    if generated_at is not None:
        body["generatedAt"] = generated_at
    payload = client.json("POST", f"/api/projects/{pid}/evidence-builds", body, expect=202)
    eid = payload["evidenceRevision"]["id"]
    job = client.wait_job(payload["job"]["id"], "evidence_build")
    assert job["resultId"] == eid, job
    rev = by_id(detail(client, pid)["evidenceRevisions"], eid)
    assert rev["status"] == "ready" and rev["error"] is None, rev
    return rev


def activate(client: Client, pid: str, eid: str, actor: str = "acceptance") -> dict[str, Any]:
    payload = client.json("POST", f"/api/projects/{pid}/evidence-revisions/{eid}/activate", {"actor": actor}, expect=200)
    project_detail = payload["project"]
    active = project_detail["active"]
    assert active is not None, project_detail
    assert active["evidenceRevisionId"] == eid, active
    assert active["studioUrl"] == f"/studio/{pid}/index.html", active
    assert active["actor"] == actor, active
    assert by_id(project_detail["evidenceRevisions"], eid)["isActive"] is True
    return project_detail


def verify_models(client: Client, data_dir: Path, pid: str, *, expect_name: str, expected_baseline: str, expected_summary: dict[str, Any], forbidden_prefix: str):
    project_detail = detail(client, pid)
    active = project_detail["active"]
    assert active and active["studioUrl"] == f"/studio/{pid}/index.html"
    eid = active["evidenceRevisionId"]
    artifact_dir = data_dir / "projects" / pid / "evidence-revisions" / eid
    disk = {name: (artifact_dir / name).read_bytes() for name in ADM_OUTPUTS}
    status, headers, base_raw = client.request("GET", f"/studio/{pid}/trace-model.json")
    assert status == 200 and base_raw == disk["trace-model.json"], status
    status, _, ext_raw = client.request("GET", f"/studio/{pid}/trace-model.extended.json")
    assert status == 200 and ext_raw == disk["trace-model.extended.json"], status
    for alias in ("hierarchy-model.json", "hierarchy-demo.json"):
        status, _, overlay_raw = client.request("GET", f"/studio/{pid}/{alias}")
        assert status == 200 and overlay_raw == disk["hierarchy-overlay.json"], (alias, status)
    base = json.loads(base_raw.decode("utf-8"))
    extended = json.loads(ext_raw.decode("utf-8"))
    overlay = json.loads(disk["hierarchy-overlay.json"].decode("utf-8"))
    assert base["schemaVersion"] == "traceweave/v1", base.get("schemaVersion")
    assert base["demo"] is False and base["project"]["name"] == expect_name, base["project"]
    assert base["project"]["baseline"] == expected_baseline, (base["project"], expected_baseline)
    assert extended["project"]["baseline"] == expected_baseline, (extended["project"], expected_baseline)
    assert extended["hierarchy"] == overlay, "extended hierarchy differs from hierarchy-overlay.json"
    assert extended["project"]["name"] == expect_name
    for name, raw in disk.items():
        assert forbidden_prefix.encode() not in raw, f"{name} unexpectedly contains {forbidden_prefix}"
    # Model convenience endpoint and download headers agree with the hosted bytes.
    status, _, dl = client.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/model?kind=base")
    assert status == 200 and dl == base_raw
    status, hdr, dl = client.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/model?kind=extended&download=1")
    assert status == 200 and dl == ext_raw and "attachment" in hdr.get("Content-Disposition", "")
    # The hosted flagship HTML is the built studio document.
    status, hdr, page = client.request("GET", f"/studio/{pid}/index.html")
    assert status == 200 and b"<!doctype html>" in page[:200].lower(), status
    status, hdr, _ = client.request("GET", f"/studio/{pid}/")
    # urllib follows redirects; final page should be non-empty HTML.
    assert status == 200
    return {
        "evidenceRevisionId": eid,
        "sha256": {name: sha256(raw) for name, raw in disk.items()},
        "bytes": {name: len(raw) for name, raw in disk.items()},
        "baseDemo": base["demo"],
        "baseProject": base["project"],
        "baseStats": base["stats"],
        "summary": by_id(project_detail["evidenceRevisions"], eid)["summary"],
        "extendedTopLevelKeys": sorted(extended.keys()),
        "overlayRequirementIds": [r["id"] for r in overlay.get("requirements", [])],
        "overlayLinkCount": len(overlay.get("links", [])),
    }


def full(client: Client, data_dir: Path, report_path: Path, state_path: Path) -> dict[str, Any]:
    repo = REPO_ROOT
    examples = repo / "examples"
    report: dict[str, Any] = {"ok": False, "projects": {}, "steps": []}
    state: dict[str, Any] = {"projects": {}, "dataDir": str(data_dir)}

    health = client.json("GET", "/api/health", expect=200)
    assert health["status"] == "ok" and health["service"] == "traceweave-platform", health
    assert client.json("GET", "/api/projects", expect=200) == {"projects": []}, "expected a fresh empty data-dir"
    report["health"] = health
    report["steps"].append("health ok; fresh data-dir lists zero projects")

    adm_req_paths = {
        "top": examples / "multi-level-adm" / "requirements" / REQ_FILES["top"],
        "high": examples / "multi-level-adm" / "requirements" / REQ_FILES["high"],
        "low": examples / "air-data-monitor" / "requirements" / REQ_FILES["low"],
        "links": examples / "multi-level-adm" / "requirements" / REQ_FILES["links"],
    }
    adm_files = {role: adm_req_paths[role].read_bytes() for role in ROLES}
    adm_llr_old = adm_files["low"].decode("utf-8")
    assert adm_files["low"].startswith(b"\xef\xbb\xbf") and b"\r\n" in adm_files["low"]
    adm_zip = zip_directory(examples / "cmake-adm")
    report["admArchiveBytes"] = len(adm_zip)

    # ---------------- ADM project 1: archive upload + active flagship -----
    name1 = "ADM Real Input Acceptance"
    p1 = create_project(client, name1, "real data pipeline test — archive upload")
    pid1 = p1["id"]
    src1 = import_source(client, data_dir, pid1, adm_zip, "cmake-adm.zip", preset="adm-core", display_name="ADM archive upload")
    assert src1["summary"] == {
        "targetsTotal": 1,
        "targetsIncluded": 1,
        "translationUnits": 8,
        "headers": 1,
        "generated": 0,
        "excluded": 0,
        "uniqueSourceFiles": 9,
    }, src1["summary"]
    assert src1["preset"] == "adm-core" and src1["generator"] == "Ninja" and src1["buildType"] == "Release", src1
    assert src1["cmakeVersion"], src1
    report["projects"]["admArchive"] = {
        "id": pid1, "name": name1, "sourceRevisionId": src1["id"], "sourceScan": src1["summary"],
        "generator": src1["generator"], "buildType": src1["buildType"], "cmakeVersion": src1["cmakeVersion"],
        "filename": src1["filename"], "sha256": src1["sha256"], "sizeBytes": src1["sizeBytes"],
        "preset": src1["preset"],
    }
    report["steps"].append("ADM archive zip scan ready: targets 1/1, TU 8, headers 1, unique files 9")

    snap1 = import_snapshot(client, data_dir, pid1, label="ADM 基线 A", baseline="FLIGHT-ACCEPTANCE-A", files=adm_files, expect_counts=EXPECTED_ADM_COUNTS)
    ev1 = build_evidence(client, pid1, src1["id"], snap1["id"], generated_at="2026-12-22T00:00:01Z")
    assert ev1["summary"] == EXPECTED_ADM_SUMMARY, ev1["summary"]
    d1 = activate(client, pid1, ev1["id"])
    assert d1["active"]["sourceRevisionId"] == src1["id"] and d1["active"]["requirementSnapshotId"] == snap1["id"], d1["active"]
    d1_after = detail(client, pid1)
    assert d1_after["active"] == d1["active"], "GET detail active pointer changed after activation"
    assert d1_after["active"]["studioUrl"] == f"/studio/{pid1}/index.html"
    m1 = verify_models(client, data_dir, pid1, expect_name=name1, expected_baseline="FLIGHT-ACCEPTANCE-A", expected_summary=EXPECTED_ADM_SUMMARY, forbidden_prefix="ACME")
    assert m1["summary"] == EXPECTED_ADM_SUMMARY, m1["summary"]
    assert "SSY-LLR-003" in " ".join(m1["overlayRequirementIds"])
    state["projects"]["admArchive"] = {"id": pid1, "evidenceRevisionId": ev1["id"], "name": name1, "modelSha": m1["sha256"]}
    report["projects"]["admArchive"].update({"requirementSnapshotA": snap1["id"], "evidenceA": ev1["id"], "summary": ev1["summary"], "model": m1, "active": d1["active"]})
    report["steps"].append("ADM snapshot A counts 4/8/12/25; evidence ready summary 12/10/2/83.3/14/1/15/1; active + studio models verified")

    # ---------------- ADM project 2: whitelisted sourcePath --------------
    name2 = "ADM Source Path Acceptance"
    p2 = create_project(client, name2, "real data pipeline test — allow-source-root sourcePath")
    pid2 = p2["id"]
    src2 = import_source(client, data_dir, pid2, source_path="examples/cmake-adm", preset="adm-core", display_name="ADM whitelist path")
    assert src2["summary"] == src1["summary"], (src2["summary"], src1["summary"])
    assert src2["generator"] == "Ninja" and src2["buildType"] == "Release", src2
    # Omit baseline on purpose: real ingestion must fall back to its neutral default, not a demo label.
    snap2 = import_snapshot(client, data_dir, pid2, label="ADM 路径基线 B", files=adm_files, expect_counts=EXPECTED_ADM_COUNTS)
    ev2 = build_evidence(client, pid2, src2["id"], snap2["id"])
    assert ev2["summary"] == EXPECTED_ADM_SUMMARY, ev2["summary"]
    d2 = activate(client, pid2, ev2["id"])
    m2 = verify_models(client, data_dir, pid2, expect_name=name2, expected_baseline="Imported snapshot", expected_summary=EXPECTED_ADM_SUMMARY, forbidden_prefix="ACME")
    assert m2["baseProject"]["name"] == name2
    # Studio output differs per project even for the same source/requirements (project name differs).
    assert m2["sha256"]["trace-model.json"] != m1["sha256"]["trace-model.json"]
    state["projects"]["admSourcePath"] = {"id": pid2, "evidenceRevisionId": ev2["id"], "name": name2, "modelSha": m2["sha256"]}
    report["projects"]["admSourcePath"] = {
        "id": pid2, "name": name2, "sourceRevisionId": src2["id"], "sourceScan": src2["summary"],
        "requirementSnapshotId": snap2["id"], "evidenceRevisionId": ev2["id"], "summary": ev2["summary"],
        "model": m2, "active": d2["active"],
    }
    report["steps"].append("ADM sourcePath import ready with identical scan summary; second project active and isolated by project name")

    # ---------------- Second ADM snapshot + second build + diff ----------
    rows_old = None
    adm_text = adm_llr_old
    # Locate the exact unescaped LLR-003 text inside the CSV and append a marker.
    import csv as _csv
    parsed = list(_csv.reader(io.StringIO(adm_llr_old.lstrip("\ufeff"))))
    target_row = next(row for row in parsed[1:] if row[0] == "SSY-LLR-003")
    old_text = target_row[2]
    new_text = old_text + "【验收差异注入：修订】"
    assert adm_llr_old.count(old_text) == 1, "LLR-003 text must be a single literal run in the CSV"
    revised_low = adm_llr_old.replace(old_text, new_text, 1).encode("utf-8")
    assert revised_low.startswith(b"\xef\xbb\xbf") and b"\r\n" in revised_low
    adm_files_b = dict(adm_files)
    adm_files_b["low"] = revised_low
    snap_b = import_snapshot(client, data_dir, pid1, label="ADM 基线 B（LLR-003 修订）", baseline="FLIGHT-ACCEPTANCE-B", files=adm_files_b, expect_counts=EXPECTED_ADM_COUNTS)
    ev_b = build_evidence(client, pid1, src1["id"], snap_b["id"], generated_at="2026-12-22T00:00:02Z")
    assert ev_b["summary"] == EXPECTED_ADM_SUMMARY, ev_b["summary"]
    before_diff = detail(client, pid1)
    assert before_diff["active"]["evidenceRevisionId"] == ev1["id"], "build must not change active"
    assert by_id(before_diff["evidenceRevisions"], ev_b["id"])["isActive"] is False
    audit_before = client.json("GET", f"/api/projects/{pid1}/audit", expect=200)
    status, hdrs, raw = client.request("GET", f"/api/projects/{pid1}/evidence-revisions/{ev1['id']}/diff/{ev_b['id']}")
    assert status == 200, (status, raw[:500])
    diff = json.loads(raw.decode("utf-8"))
    assert diff["schemaVersion"] == "traceweave.baseline-diff/v1", diff.get("schemaVersion")
    assert diff["summary"]["requirementsChanged"] == 1 and diff["summary"]["totalChanges"] == 1, diff["summary"]
    assert diff["summary"]["requirementsAdded"] == 0 and diff["summary"]["requirementsRemoved"] == 0
    changed = diff["requirements"]["changed"]
    assert len(changed) == 1 and changed[0]["id"] == "SSY-LLR-003" and changed[0]["changedFields"] == ["text"], changed
    assert changed[0]["changes"]["text"]["old"] == old_text and changed[0]["changes"]["text"]["new"] == new_text
    suspects = diff["suspectCandidates"]
    assert suspects["status"] == "machine-candidates-unconfirmed", suspects["status"]
    assert suspects["items"], "expected at least one suspect candidate for the changed LLR-003 text"
    assert diff["summary"]["suspectCandidateCount"] == len(suspects["items"])
    assert all(item["status"] == "unconfirmed" for item in suspects["items"])
    assert any("SSY-LLR-003" in json.dumps(item["triggers"], ensure_ascii=False) for item in suspects["items"])
    after_diff = detail(client, pid1)
    assert after_diff["active"] == before_diff["active"], "diff call changed active"
    assert after_diff == before_diff, "diff call changed public project detail"
    assert client.json("GET", f"/api/projects/{pid1}/audit", expect=200) == audit_before, "diff call wrote audit"
    status, _, raw_same = client.request("GET", f"/api/projects/{pid1}/evidence-revisions/{ev_b['id']}/diff/{ev_b['id']}")
    same = json.loads(raw_same.decode("utf-8"))
    assert status == 200 and same["summary"]["totalChanges"] == 0 and same["summary"]["suspectCandidateCount"] == 0, same["summary"]
    # Diff errors over real data: cross-project is 404, unknown is 404.
    status, _, raw_err = client.request("GET", f"/api/projects/{pid1}/evidence-revisions/{ev1['id']}/diff/{ev2['id']}")
    assert status == 404 and json.loads(raw_err.decode("utf-8"))["error"]["code"] == "NOT_FOUND", (status, raw_err[:200])
    report["diff"] = {
        "from": ev1["id"], "to": ev_b["id"], "summary": diff["summary"],
        "changedRequirements": [{"id": c["id"], "changedFields": c["changedFields"], "oldTitle": c["title"], "newTitle": c["title"]} for c in changed],
        "suspectCandidates": [
            {"id": item["id"], "relationKind": item["relationKind"], "ruleId": item["ruleId"], "status": item["status"], "triggers": item["triggers"],
             "upstreamId": item.get("upstreamId"), "downstreamId": item.get("downstreamId"), "relation": item.get("relation"),
             "requirementId": item.get("requirementId"), "codeLocationRef": item.get("codeLocationRef")}
            for item in suspects["items"]
        ],
        "sameRevisionTotalChanges": same["summary"]["totalChanges"],
        "crossProjectStatus": 404,
        "readOnly": True,
    }
    state["projects"]["admArchive"]["evidenceB"] = ev_b["id"]
    state["diff"] = {"from": ev1["id"], "to": ev_b["id"], "summary": diff["summary"]}
    report["projects"]["admArchive"]["requirementSnapshotB"] = snap_b["id"]
    report["projects"]["admArchive"]["evidenceB"] = ev_b["id"]
    report["projects"]["admArchive"]["evidenceBSummary"] = ev_b["summary"]
    report["steps"].append(
        f"second ADM snapshot (LLR-003 text revised) built as ready {ev_b['id']}; diff summary {diff['summary']}; active/audit unchanged"
    )

    # ---------------- ACME project: different ID prefix, real CMake ------
    sys.path.insert(0, str(repo / "platform"))
    sys.path.insert(0, str(repo / "platform" / "tests" / "ingestion"))
    from test_ingestion import _acme_requirement_bytes, _write_acme_project  # type: ignore

    temp = Path(tempfile.mkdtemp(prefix="tw-int-acme-"))
    try:
        _write_acme_project(temp)
        acme_zip = zip_directory(temp)
        acme_files = _acme_requirement_bytes()
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    name3 = "ACME Flight Controller Acceptance"
    p3 = create_project(client, name3, "non-SSY ID prefix acceptance project")
    pid3 = p3["id"]
    src3 = import_source(client, data_dir, pid3, acme_zip, "acme-demo.zip", display_name="ACME generated CMake source")
    report["projects"]["acme"] = {
        "id": pid3, "name": name3, "sourceRevisionId": src3["id"], "sourceScan": src3["summary"],
        "generator": src3["generator"], "buildType": src3["buildType"], "cmakeVersion": src3["cmakeVersion"],
    }
    acme_counts = {"top": 1, "high": 2, "low": 3, "links": 4}
    snap3 = import_snapshot(client, data_dir, pid3, label="ACME baseline A", baseline="ACME-B1", files=acme_files, expect_counts=acme_counts)
    ev3 = build_evidence(client, pid3, src3["id"], snap3["id"], generated_at="2026-12-22T00:00:03Z")
    assert ev3["summary"] == EXPECTED_ACME_SUMMARY, ev3["summary"]
    d3 = activate(client, pid3, ev3["id"])
    m3 = verify_models(client, data_dir, pid3, expect_name=name3, expected_baseline="ACME-B1", expected_summary=EXPECTED_ACME_SUMMARY, forbidden_prefix="SSY")
    assert m3["overlayRequirementIds"] == ["ACME-TOP-001", "ACME-HLR-001", "ACME-HLR-002", "ACME-SRS-001", "ACME-SRS-002", "ACME-SRS-003"], m3["overlayRequirementIds"]
    assert not any(item.startswith("SSY") for item in m3["overlayRequirementIds"])
    status, _, raw_same3 = client.request("GET", f"/api/projects/{pid3}/evidence-revisions/{ev3['id']}/diff/{ev3['id']}")
    assert status == 200 and json.loads(raw_same3.decode("utf-8"))["summary"]["totalChanges"] == 0
    state["projects"]["acme"] = {"id": pid3, "evidenceRevisionId": ev3["id"], "name": name3, "modelSha": m3["sha256"]}
    report["projects"]["acme"].update(
        {"requirementSnapshotId": snap3["id"], "evidenceRevisionId": ev3["id"], "summary": ev3["summary"], "model": m3, "active": d3["active"]}
    )
    report["steps"].append("ACME project scan/build/activate ready with ACME-* IDs only; outputs contain no SSY; diff same revision zero")

    # ---------------- isolation + persistence state ---------------------
    projects = client.json("GET", "/api/projects", expect=200)["projects"]
    assert {p["id"] for p in projects} == {pid1, pid2, pid3}, [p["id"] for p in projects]
    assert all(p["activeSummary"] for p in projects), "every project should have activeSummary"
    for pid, forbidden in ((pid1, b"ACME-"), (pid2, b"ACME-"), (pid3, b"SSY")):
        for model_name in ("trace-model.json", "trace-model.extended.json"):
            status, _, raw = client.request("GET", f"/studio/{pid}/{model_name}")
            assert status == 200 and forbidden not in raw, (pid, model_name, forbidden)
    # Be polite: a mismatched ID from another project under the studio route is not served.
    status, _, _ = client.request("GET", f"/api/projects/{pid1}/evidence-revisions/{ev3['id']}/model")
    assert status == 404, status
    report["isolation"] = {"projectCount": len(projects), "projectIds": [pid1, pid2, pid3]}
    report["steps"].append("three projects coexist; cross-project evidence IDs are 404 and project models are isolated")

    state["initialAuditCounts"] = {pid: len(detail(client, pid)["audit"]) for pid in (pid1, pid2, pid3)}
    state["initialModelSha"] = {pid: {name: sha256(client.request("GET", f"/studio/{pid}/{name}")[2]) for name in ("trace-model.json", "trace-model.extended.json", "hierarchy-model.json")} for pid in (pid1, pid2, pid3)}
    Path(state_path).write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    report["ok"] = True
    Path(report_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def verify_restart(client: Client, data_dir: Path, state_path: Path, report_path: Path) -> dict[str, Any]:
    state = json.loads(Path(state_path).read_text(encoding="utf-8"))
    report: dict[str, Any] = {"ok": False, "projects": {}}
    projects = client.json("GET", "/api/projects", expect=200)["projects"]
    assert len(projects) == 3, [p["id"] for p in projects]
    for key in ("admArchive", "admSourcePath", "acme"):
        saved = state["projects"][key]
        pid = saved["id"]
        d = detail(client, pid)
        assert d["project"]["name"] == saved["name"], d["project"]
        assert d["active"]["evidenceRevisionId"] == saved["evidenceRevisionId"], d["active"]
        assert d["active"]["studioUrl"] == f"/studio/{pid}/index.html"
        for name, expected_sha in state["initialModelSha"][pid].items():
            status, _, raw = client.request("GET", f"/studio/{pid}/{name}")
            assert status == 200 and sha256(raw) == expected_sha, (pid, name, status)
        assert len(d["audit"]) == state["initialAuditCounts"][pid], (len(d["audit"]), state["initialAuditCounts"][pid])
        ev_id = saved["evidenceRevisionId"]
        artifact = data_dir / "projects" / pid / "evidence-revisions" / ev_id
        assert all((artifact / name).is_file() for name in ADM_OUTPUTS)
        report["projects"][key] = {
            "id": pid, "name": saved["name"], "activeEvidenceRevisionId": ev_id,
            "modelSha256": state["initialModelSha"][pid], "auditCount": len(d["audit"]),
            "sourceRevisions": len(d["sourceRevisions"]), "requirementSnapshots": len(d["requirementSnapshots"]),
            "evidenceRevisions": len(d["evidenceRevisions"]),
        }
    # Diff state survived too: the second ready revision is still comparable after restart.
    diff_state = state["diff"]
    pid1 = state["projects"]["admArchive"]["id"]
    status, _, raw = client.request("GET", f"/api/projects/{pid1}/evidence-revisions/{diff_state['from']}/diff/{diff_state['to']}")
    assert status == 200, (status, raw[:300])
    diff = json.loads(raw.decode("utf-8"))
    assert diff["summary"] == diff_state["summary"], (diff["summary"], diff_state["summary"])
    assert diff["summary"]["requirementsChanged"] == 1 and diff["summary"]["suspectCandidateCount"] >= 1
    report["diffAfterRestart"] = diff["summary"]
    report["ok"] = True
    Path(report_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("full", "verify-restart"):
        p = sub.add_parser(name)
        p.add_argument("--base-url", required=True)
        p.add_argument("--data-dir", required=True)
        p.add_argument("--report", required=True)
        p.add_argument("--state", required=True)
    args = parser.parse_args(argv)
    if args.command == "full":
        # never overwrite an existing state file from a previous run
        if Path(args.state).exists():
            raise SystemExit(f"state file already exists: {args.state}")
        report = full(Client(args.base_url), Path(args.data_dir).resolve(), Path(args.report), Path(args.state))
    else:
        report = verify_restart(Client(args.base_url), Path(args.data_dir).resolve(), Path(args.state), Path(args.report))
    print(json.dumps({"ok": report["ok"], "report": args.report, "state": args.state}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
