#!/usr/bin/env python3
"""Real-service acceptance for the R6 read-only review package ZIP.

This is a black-box HTTP acceptance check (stdlib only). It does NOT call the
product's review_package verifier: ZIP extraction, SHA-256 checksums, CSV
parsing and manifest consistency checks are recomputed independently here.

Prerequisites: a real server seeded by ``real_acceptance.py full`` (three
projects; ADM has an active evidence A and a second ready evidence B) still
running, and its ``state.json`` / ``--data-dir``.

Usage::

    python3 platform/tests/e2e/review_package_acceptance.py \
      --base-url http://127.0.0.1:4329 \
      --state /tmp/tw-run/state.json \
      --data-dir /tmp/tw-run/data \
      --packages-dir /tmp/tw-run/review-packages \
      --report platform/tests/e2e/artifacts/review-package-report.json

It saves two real responses (without/with compareTo), validates both, checks
bad HTTP inputs and proves GETs did not change project detail, active pointer,
audit or model artifact hashes. Exit code 0 only if every check passes.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EXPECTED_CSV_HEADER = [
    "Level", "RequirementID", "Title", "Status", "Module", "Baseline",
    "CodeAnchorCount", "OrphanRefs", "Text",
]
ARTIFACT_FILES = {
    "base": "trace-model.json",
    "extended": "trace-model.extended.json",
    "hierarchy": "hierarchy-overlay.json",
}
EXPECTED_DIFF_SUMMARY = {
    "requirementsAdded": 0, "requirementsRemoved": 0, "requirementsChanged": 1,
    "linksAdded": 0, "linksRemoved": 0, "linksChanged": 0,
    "codeLocationsAdded": 0, "codeLocationsRemoved": 0, "codeLocationsChanged": 0,
    "totalChanges": 1, "suspectCandidateCount": 3,
}
DIFF_MARKER = "【验收差异注入：修订】"
LEVEL_RANK = {"TOP": 0, "HLR": 1, "LLR": 2}


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def error_code(raw: bytes) -> str:
    try:
        data = json.loads(raw.decode("utf-8"))
        return str((data.get("error") or {}).get("code", ""))
    except Exception:
        return ""


class Checks:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    def check(self, name: str, ok: bool, detail: Any = None) -> bool:
        row: dict[str, Any] = {"name": name, "ok": bool(ok)}
        if detail is not None:
            row["detail"] = detail if isinstance(detail, (int, float, bool)) else str(detail)[:1000]
        self.items.append(row)
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" :: {row.get('detail')}" if not ok and detail is not None else ""))
        return bool(ok)

    def summary(self) -> dict[str, int]:
        passed = sum(1 for c in self.items if c["ok"])
        return {"total": len(self.items), "passed": passed, "failed": len(self.items) - passed}


class Client:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")

    def request(self, method: str, path: str, body: Any = None, timeout: float = 30.0) -> tuple[int, dict[str, str], bytes]:
        data: bytes | None = None
        headers: dict[str, str] = {}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read()


def collect_source_sentinels(*documents: dict[str, Any]) -> list[str]:
    """Distinct raw C implementation lines from original codeContents.

    Only non-documentation, non-preprocessor lines of >=24 characters are used.
    Quotes/backslashes are excluded so the exact same spelling appears in a
    packaged JSON string if (and only if) the source text leaked.
    """
    sentinels: set[str] = set()
    for document in documents:
        code_contents = document.get("codeContents")
        if not isinstance(code_contents, dict):
            continue
        for text in code_contents.values():
            if not isinstance(text, str):
                continue
            for line in text.splitlines():
                s = line.strip()
                if len(s) < 24 or '"' in s or "\\" in s:
                    continue
                if s.startswith(("*", "/*", "//", "#", "@")):
                    continue
                if not any(token in s for token in ("return ", " = ", "if (", "ADM_", "ISA", ";")):
                    continue
                sentinels.add(s)
    return sorted(sentinels)


def check_zip_envelope(c: Checks, label: str, raw: bytes, headers: dict[str, str], eid: str) -> None:
    c.check(f"{label}: HTTP 200 PK zip", raw[:4] == b"PK\x03\x04", raw[:12].hex())
    content_type = headers.get("content-type", "").lower()
    c.check(f"{label}: Content-Type application/zip", content_type.split(";")[0].strip() == "application/zip", content_type)
    disposition = headers.get("content-disposition", "")
    filename = ""
    match = re.fullmatch(r'attachment; filename="([^"]+)"', disposition)
    if match:
        filename = match.group(1)
    safe_filename = bool(re.fullmatch(r"TraceWeave-review-[a-z0-9-]+-" + re.escape(eid) + r"\.zip", filename))
    c.check(f"{label}: attachment filename ASCII-safe", match is not None and safe_filename, disposition)
    c.check(f"{label}: Cache-Control no-store", "no-store" in headers.get("cache-control", "").lower(), headers.get("cache-control"))
    c.check(f"{label}: nosniff + frame denial + no-referrer", headers.get("x-content-type-options", "").lower() == "nosniff" and headers.get("x-frame-options", "").upper() == "DENY" and headers.get("referrer-policy", "").lower() == "no-referrer", {k: headers.get(k) for k in ("x-content-type-options", "x-frame-options", "referrer-policy")})
    c.check(f"{label}: no CORS exposure header", "access-control-allow-origin" not in headers, headers.get("access-control-allow-origin"))


def unpack_and_verify_file_integrity(c: Checks, label: str, raw: bytes) -> dict[str, Any]:
    """Extract into a fresh temp dir and independently recompute all hashes."""
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        bad = archive.testzip()
        c.check(f"{label}: zipfile testzip CRC/integrity", bad is None, bad)
        infos = archive.infolist()
        names = [info.filename for info in infos]
        c.check(f"{label}: unique zip member names", len(names) == len(set(names)), names)
        c.check(f"{label}: names strictly sorted", names == sorted(names), names)
        safe = all(not n.startswith(("/", "\\")) and ".." not in n.split("/") and "\\" not in n and not n.endswith("/") for n in names)
        c.check(f"{label}: names are flat/safe relative paths", safe, names)
        c.check(f"{label}: fixed 1980 timestamp and unix 0644 mode", all(info.date_time == (1980, 1, 1, 0, 0, 0) and (info.external_attr >> 16) == 0o100644 for info in infos), [(i.filename, i.date_time, oct(i.external_attr >> 16)) for i in infos])
    with tempfile.TemporaryDirectory(prefix="tw-review-package-extract-") as tmp:
        root = Path(tmp)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            archive.extractall(root)
        extracted_paths = sorted(p for p in root.rglob("*") if p.is_file())
        c.check(f"{label}: extracted regular files match member list", [p.relative_to(root).as_posix() for p in extracted_paths] == names, names)
        blobs = {p.relative_to(root).as_posix(): p.read_bytes() for p in extracted_paths}
    sums_blob = blobs.get("SHA256SUMS.txt")
    c.check(f"{label}: SHA256SUMS.txt present", sums_blob is not None)
    sums_text = (sums_blob or b"").decode("ascii", errors="replace")
    sums: dict[str, str] = {}
    parse_ok = True
    for line in sums_text.splitlines():
        m = re.fullmatch(r"([0-9a-f]{64})  ([^\r\n]+)", line)
        if not m or m.group(2) in sums:
            parse_ok = False
            break
        sums[m.group(2)] = m.group(1)
    c.check(f"{label}: SHA256SUMS format/sorted/unique", parse_ok and list(sums) == sorted(sums), f"{len(sums)} lines")
    expected_covered = {n: sha256_bytes(b) for n, b in blobs.items() if n != "SHA256SUMS.txt"}
    c.check(f"{label}: SHA256SUMS covers every other file incl manifest", sums == expected_covered, f"listed={len(sums)} actual={len(expected_covered)}")
    mismatches = [n for n, h in sums.items() if n not in blobs or sha256_bytes(blobs[n]) != h]
    c.check(f"{label}: independent SHA-256 recomputation all match", not mismatches and len(sums) >= 8, {"filesHashed": len(sums), "mismatches": mismatches})
    return {"names": names, "blobs": blobs, "sums": sums}


def validate_manifest(c: Checks, label: str, package: dict[str, Any], original_docs: dict[str, dict[str, Any]], disk_original_sha: dict[str, str]) -> dict[str, Any]:
    blobs, names = package["blobs"], package["names"]
    manifest = json.loads(blobs["manifest.json"].decode("utf-8"))
    c.check(f"{label}: manifest schema/type/version", manifest.get("schemaVersion") == "traceweave.review-package/v1" and manifest.get("packageType") == "traceweave.review-package" and manifest.get("formatVersion") == 1, {"schemaVersion": manifest.get("schemaVersion"), "packageVersion": manifest.get("packageVersion")})
    flags_ok = (manifest.get("readOnly") is True and manifest.get("readOnlyAnalysis") is True
                and manifest.get("certified") is False and manifest.get("signed") is False
                and manifest.get("approval") is False and manifest.get("eSign") is False
                and manifest.get("codeContentsOmitted") is True)
    c.check(f"{label}: manifest read-only/non-certified/non-signed/omitted flags", flags_ok, {k: manifest.get(k) for k in ("readOnly", "readOnlyAnalysis", "certified", "signed", "approval", "eSign", "codeContentsOmitted")})
    notice = str(manifest.get("notice", "")) + str(manifest.get("noticeEn", ""))
    c.check(f"{label}: manifest notice states non-certified boundaries", "非认证" in notice and "未签批" in notice and "NOT CERTIFIED" in notice.upper(), notice[:140])
    c.check(f"{label}: manifest demo=false and real project evidence ready+active", manifest.get("scope", {}).get("demo") is False and manifest.get("evidence", {}).get("id") == package["eid"] and manifest.get("evidence", {}).get("status") == "ready" and manifest.get("evidence", {}).get("isActive") is True, manifest.get("evidence"))
    c.check(f"{label}: manifest real project name/id/baseline", manifest.get("project", {}).get("id") == package["pid"] and manifest.get("project", {}).get("name") == package["project_name"] and manifest.get("project", {}).get("baseline") == package["baseline"], {k: manifest.get("project", {}).get(k) for k in ("id", "name", "baseline")})
    c.check(f"{label}: manifest files == actual ZIP names", manifest.get("files") == names and len(names) == manifest.get("contentSummary", {}).get("fileCount"), names)
    content = manifest.get("contents", [])
    payload_names = [str(x.get("path")) for x in content]
    c.check(f"{label}: contents list payload files only + hashes/sizes match", set(payload_names) == set(names) - {"manifest.json", "SHA256SUMS.txt"} and len(payload_names) == len(content) and all(x.get("sha256") == sha256_bytes(blobs[x["path"]]) and x.get("sizeBytes") == len(blobs[x["path"]]) for x in content), payload_names)
    c.check(f"{label}: contentSummary declared counts agree", manifest.get("contentSummary", {}).get("payloadFileCount") == len(content) and manifest.get("contentSummary", {}).get("fileCount") == len(names), manifest.get("contentSummary"))
    c.check(f"{label}: manifest does not embed own digest", "sha256" not in {k.lower() for k in manifest.keys() if k.lower() not in {"originalArtifactDigests", "packagedArtifactDigests"}} and manifest.get("selfDigest", {}).get("embeddedInManifest") is False and manifest.get("checksumManifest", {}).get("includesManifest") is True, manifest.get("selfDigest"))
    # Original artifact (pre-redaction) digests must equal actual bytes in the data-dir.
    original = manifest.get("originalArtifactDigests", {})
    c.check(f"{label}: originalArtifactDigests == raw on-disk evidence artifacts", original == disk_original_sha, {"manifest": original, "disk": disk_original_sha})
    packaged = manifest.get("packagedArtifactDigests", {})
    expected_packaged = {key: sha256_bytes(blobs[fname]) for key, fname in ARTIFACT_FILES.items()}
    c.check(f"{label}: packagedArtifactDigests == independently hashed extracted models", packaged == expected_packaged, {"manifest": packaged, "computed": expected_packaged})
    c.check(f"{label}: redaction changed base/extended raw hashes", original.get("base") != packaged.get("base") and original.get("extended") != packaged.get("extended"), {"originalBase": original.get("base"), "packagedBase": packaged.get("base")})
    origins = {a.get("name"): a for a in manifest.get("origins", {}).get("artifacts", [])}
    origins_ok = all(
        origins.get(fname, {}).get("originalSha256") == original.get(key)
        and origins.get(fname, {}).get("packagedSha256") == packaged.get(key)
        # The overlay normally has no top-level codeContents at all, so its
        # origins entry legitimately reports false when nothing was removed.
        and (origins.get(fname, {}).get("codeContentsOmitted") is True if key != "hierarchy"
             else origins.get(fname, {}).get("codeContentsEntriesRemoved") == 0)
        for key, fname in ARTIFACT_FILES.items()
    )
    c.check(f"{label}: origins trace original -> packaged digest per model", origins_ok, manifest.get("origins", {}).get("meaning"))
    # Model contents: parse packaged JSON; recursively require every codeContents is {}.
    def nonempty_code_contents(node: Any) -> int:
        count = 0
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "codeContents" and v != {}:
                    count += 1
                else:
                    count += nonempty_code_contents(v)
        elif isinstance(node, list):
            for item in node:
                count += nonempty_code_contents(item)
        return count

    for key, fname in ARTIFACT_FILES.items():
        model = json.loads(blobs[fname].decode("utf-8"))
        if key == "hierarchy":
            # Documented boundary: hierarchy-overlay.json usually has no
            # codeContents key; if present it must be empty too.
            contents_ok = ("codeContents" not in model or model.get("codeContents") == {}) and nonempty_code_contents(model) == 0
        else:
            contents_ok = model.get("codeContents") == {} and nonempty_code_contents(model) == 0
        c.check(f"{label}: {fname} carries no nonempty codeContents" + (" (absent or {})" if key == "hierarchy" else " == {} (recursive)"), contents_ok, {"topLevelPresent": "codeContents" in model, "topLevelType": type(model.get("codeContents")).__name__, "nonempty": nonempty_code_contents(model)})
        original_cc = original_docs[key].get("codeContents")
        if isinstance(original_cc, dict) and original_cc:
            c.check(f"{label}: raw {fname} really carried nonempty codeContents", any(isinstance(v, str) and len(v) > 100 for v in original_cc.values()), f"{len(original_cc)} files")
    redaction = manifest.get("redaction", {})
    code_red = redaction.get("codeContents", {})
    stats = manifest.get("statistics", {})
    c.check(f"{label}: redaction object + statistics report source omitted", code_red.get("mode") == "omitted" and code_red.get("replacement") == "{}" and code_red.get("sourceTextIncluded") is False and redaction.get("requirementTextIncluded") is True
            and isinstance(code_red.get("entriesRemoved"), int) and code_red.get("entriesRemoved", 0) > 0 and isinstance(code_red.get("fieldsRemoved"), int) and code_red.get("fieldsRemoved", 0) >= 2
            and stats.get("sourceCodeTextIncluded") is False and stats.get("requirementTextIncluded") is True and stats.get("codeContentEntriesRemovedTotal", 0) > 0,
            {"entriesRemoved": code_red.get("entriesRemoved"), "fieldsRemoved": code_red.get("fieldsRemoved"), "byModel": code_red.get("entriesRemovedByModel")})
    # Optional audit projection.
    audit_blob = blobs.get("audit-log.json")
    audit_doc = json.loads(audit_blob.decode("utf-8")) if audit_blob else {}
    events = audit_doc.get("events", []) if isinstance(audit_doc, dict) else audit_doc
    audit_meta = manifest.get("auditLog", {})
    c.check(f"{label}: bounded audit projection included and counted", audit_blob is not None and isinstance(events, list) and len(events) == audit_meta.get("eventCount") == stats.get("auditEvents") and audit_meta.get("included") is True, {"events": len(events), "manifest": audit_meta})
    text_no_leaks = audit_blob.decode("utf-8", errors="replace") if audit_blob else ""
    c.check(f"{label}: audit projection no local absolute paths/tracebacks", not any(x in text_no_leaks for x in ("/private/tmp/tw-final", "/tmp/tw-final", "/Users/zzkluck", str(package["data_dir"]), "Traceback")), audit_blob[:120] if audit_blob else None)
    return manifest


def validate_summary_html(c: Checks, label: str, html_bytes: bytes, manifest: dict[str, Any]) -> None:
    html = html_bytes.decode("utf-8")
    low = html.lower()
    c.check(f"{label}: summary.html real project name + real baseline + IDs", manifest["project"]["name"] in html and "FLIGHT-ACCEPTANCE-A" in html and manifest["evidence"]["id"] in html and manifest["project"]["id"] in html, {"length": len(html), "needles": ["ADM Real Input Acceptance", "FLIGHT-ACCEPTANCE-A"]})
    c.check(f"{label}: summary.html explicitly read-only/non-certified/non-approved/non-e-sign/not verification", all(t in html for t in ("只读", "非认证", "未签批", "非电子签名", "不等于验证")), "fixed boundary wording")
    c.check(f"{label}: summary.html no script/link/iframe/object/embed tags or inline handlers", not any(re.search(pattern, low) for pattern in (r"<script\b", r"<link\b", r"<iframe\b", r"<object\b", r"<embed\b", r"<form\b", r"\son[a-z]+\s*=")), "regex scan")
    c.check(f"{label}: summary.html offline/CSP and no active/external URLs", "http-equiv=\"content-security-policy\"" in low and "default-src 'none'" in low and not re.search(r"(?:src|href)\s*=", low) and not re.search(r"https?://|javascript:|@import|url\s*\(", low), "CSP meta + no src/href/url")
    c.check(f"{label}: summary.html has no <script> substring at all", "<script" not in low and "</script" not in low, low.count("<script"))


def validate_matrix_csv(c: Checks, label: str, raw_csv: bytes, manifest: dict[str, Any]) -> None:
    c.check(f"{label}: CSV starts UTF-8 BOM", raw_csv.startswith(b"\xef\xbb\xbf"), raw_csv[:3].hex())
    text = raw_csv.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    header, data = rows[0], rows[1:]
    c.check(f"{label}: CSV header exact 9 columns", header == EXPECTED_CSV_HEADER, header)
    c.check(f"{label}: CSV 24 data rows, each 9 cells", len(data) == 24 and all(len(row) == 9 for row in data), len(data))
    levels = Counter(row[0] for row in data)
    c.check(f"{label}: CSV level counts TOP 4 / HLR 8 / LLR 12", levels == Counter({"TOP": 4, "HLR": 8, "LLR": 12}), dict(levels))
    order = [(LEVEL_RANK.get(row[0], 3), row[1]) for row in data]
    c.check(f"{label}: CSV rows TOP -> HLR -> LLR, sorted by RequirementID", order == sorted(order), order[:6])
    unneutralised = []
    protected = 0
    for r_i, row in enumerate(data, start=2):
        for c_i, cell in enumerate(row):
            lead = cell.lstrip(" \u00a0")
            if lead and lead[0] in "=+-@\t\r\n":
                unneutralised.append([r_i, c_i, lead[:12]])
            if cell.startswith("'") and len(cell) > 1 and cell[1] in "=+-@\t\r\n":
                protected += 1
    c.check(f"{label}: CSV formula prefixes neutralised (no unneutralised = + - @ TAB CR LF)", not unneutralised, {"protectedCells": protected, "unneutralised": len(unneutralised)})
    stats = manifest.get("statistics", {})
    c.check(f"{label}: manifest statistics recomputed from CSV files", stats.get("matrixRows") == len(data) == manifest.get("contentSummary", {}).get("matrixRowCount") and stats.get("requirementsByLevel") == {"TOP": 4, "HLR": 8, "LLR": 12}, stats.get("requirementsByLevel"))
    by_id = {row[1]: row for row in data}
    # Both current active A packages describe A itself: its original LLR-003
    # text does not yet carry B's appended diff marker; the marker is reviewed
    # only in the optional B->A baseline-diff.json of the compareTo package.
    llr003 = by_id.get("SSY-LLR-003", [])
    c.check(f"{label}: CSV LLR-003 is active A's original text with real baseline", len(llr003) == 9 and DIFF_MARKER not in llr003[8] and "压力高度解算采用" in llr003[8] and llr003[5] == "FLIGHT-ACCEPTANCE-A" and llr003[0] == "LLR", {"id": "SSY-LLR-003", "baseline": llr003[5] if len(llr003) == 9 else None, "textLen": len(llr003[8]) if len(llr003) == 9 else None})


def source_leak_check(c: Checks, label: str, package: dict[str, Any], sentinels: list[str]) -> None:
    leaked: list[dict[str, str]] = []
    for name, blob in package["blobs"].items():
        for line in sentinels:
            if line.encode("utf-8") in blob:
                leaked.append({"entry": name, "lineShaPrefix": sha256_bytes(line.encode())[:12]})
                break
    c.check(f"{label}: no raw C implementation lines from original codeContents in ANY zip entry", not leaked and len(sentinels) >= 20, {"sentinels": len(sentinels), "entriesScanned": len(package["blobs"]), "leaked": leaked})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Black-box acceptance for real R6 review-package ZIP responses")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--state", required=True)
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--packages-dir", default=None, help="optional directory for saving the validated ZIPs")
    parser.add_argument("--report", default=str(Path(__file__).resolve().parent / "artifacts" / "review-package-report.json"))
    args = parser.parse_args(argv)
    started = time.monotonic()
    state = json.loads(Path(args.state).read_text(encoding="utf-8"))
    data_dir = Path(args.data_dir).resolve()
    adm = state["projects"]["admArchive"]
    pid, current, other = adm["id"], adm["evidenceRevisionId"], adm["evidenceB"]
    acme_pid, acme_eid = state["projects"]["acme"]["id"], state["projects"]["acme"]["evidenceRevisionId"]
    baseline = "FLIGHT-ACCEPTANCE-A"
    client = Client(args.base_url)
    checks = Checks()
    c = checks
    report: dict[str, Any] = {"ok": False, "startedAt": datetime.now(timezone.utc).isoformat(), "baseUrl": args.base_url, "projectId": pid, "currentEvidenceId": current, "compareToEvidenceId": other, "checks": checks.items}
    packages_dir = Path(args.packages_dir) if args.packages_dir else None
    if packages_dir:
        packages_dir.mkdir(parents=True, exist_ok=True)

    # --- read-only baseline snapshot ------------------------------------
    def snapshot() -> dict[str, Any]:
        status, _, detail_raw = client.request("GET", f"/api/projects/{pid}")
        detail = json.loads(detail_raw) if status == 200 else None
        status_a, _, audit_raw = client.request("GET", f"/api/projects/{pid}/audit")
        audit = json.loads(audit_raw).get("audit", []) if status_a == 200 else []
        models = {}
        for kind in ARTIFACT_FILES:
            s, _, mraw = client.request("GET", f"/api/projects/{pid}/evidence-revisions/{current}/model?kind={kind}")
            models[kind] = {"status": s, "sha256": sha256_bytes(mraw), "bytes": len(mraw)}
        return {"detail": detail, "detailRawSha": sha256_bytes(detail_raw), "activeId": (detail or {}).get("active", {}).get("evidenceRevisionId"), "audit": audit, "auditCount": len(audit), "auditRawSha": sha256_bytes(audit_raw), "models": models}

    before = snapshot()
    c.check("snapshot before: project detail/audit/3 models readable, ADM active is A", before["detail"] is not None and before["activeId"] == current and before["auditCount"] >= 1 and all(m["status"] == 200 for m in before["models"].values()), {"active": before["activeId"], "audit": before["auditCount"], "models": {k: (v["status"], v["sha256"][:16]) for k, v in before["models"].items()}})

    # --- original artifacts + raw source sentinels -----------------------
    ev_dir = data_dir / "projects" / pid / "evidence-revisions" / current
    disk_original_sha: dict[str, str] = {}
    original_docs: dict[str, dict[str, Any]] = {}
    for kind, fname in ARTIFACT_FILES.items():
        raw = (ev_dir / fname).read_bytes()
        disk_original_sha[kind] = sha256_bytes(raw)
        original_docs[kind] = json.loads(raw.decode("utf-8"))
        api_raw = None
        status_model = before["models"][kind]["status"]
        if status_model == 200:
            _, _, api_raw = client.request("GET", f"/api/projects/{pid}/evidence-revisions/{current}/model?kind={kind}")
        checks.check(f"raw {fname}: model API equals on-disk bytes and hash bound in manifest source", status_model == 200 and api_raw == raw, {"sha256": disk_original_sha[kind], "bytes": len(raw)})
    sentinels = collect_source_sentinels(original_docs["base"], original_docs["extended"])
    c.check("raw models carry real codeContents; independent leak sentinels extracted", bool(original_docs["base"].get("codeContents")) and bool(original_docs["extended"].get("codeContents")) and len(sentinels) >= 20, len(sentinels))
    # Sanity check the sentinels really are raw code lines: they occur in the original raw source,
    # but our real package assertions below require none to occur in any extracted ZIP entry.

    # --- positive downloads: no compareTo + compareTo ---------------------
    no_query_path = f"/api/projects/{pid}/evidence-revisions/{current}/review-package"
    compare_path = no_query_path + f"?compareTo={other}"
    status1, headers1, raw1 = client.request("GET", no_query_path)
    status2, headers2, raw2 = client.request("GET", no_query_path)
    check_zip_envelope(checks, "plain package", raw1, headers1, current)
    c.check("plain package: repeated GET is byte-identical", status1 == status2 == 200 and raw1 == raw2, {"bytes": len(raw1), "sha256": sha256_bytes(raw1)})
    status3, headers3, raw3 = client.request("GET", compare_path)
    status4, headers4, raw4 = client.request("GET", compare_path)
    check_zip_envelope(checks, "compareTo package", raw3, headers3, current)
    c.check("compareTo package: repeated GET is byte-identical", status3 == status4 == 200 and raw3 == raw4, {"bytes": len(raw3), "sha256": sha256_bytes(raw3)})
    c.check("compareTo package and plain package are distinct", raw1 != raw3, {"plainBytes": len(raw1), "compareBytes": len(raw3)})

    saved = {}
    if packages_dir and status1 == 200 and status3 == 200:
        for name, data in (("review-package-active.zip", raw1), ("review-package-active-compare.zip", raw3)):
            target = packages_dir / name
            target.write_bytes(data)
            saved[name] = {"bytes": len(data), "sha256": sha256_bytes(data)}
    report["packages"] = {
        "plain": {"bytes": len(raw1), "sha256": sha256_bytes(raw1)},
        "compareTo": {"bytes": len(raw3), "sha256": sha256_bytes(raw3)},
    }
    if saved:
        report["savedFiles"] = saved

    # --- plain package assertions -----------------------------------------
    def validate_package(label: str, raw: bytes, compare: bool) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        package = unpack_and_verify_file_integrity(checks, label, raw)
        package.update({"eid": current, "pid": pid, "project_name": adm["name"], "baseline": baseline, "data_dir": str(data_dir)})
        names = package["names"]
        blobs = package["blobs"]
        expected_names = {"README.txt", "SHA256SUMS.txt", "audit-log.json", "hierarchy-overlay.json", "manifest.json", "summary.html", "trace-model.extended.json", "trace-model.json", "traceability-matrix.csv"}
        if compare:
            expected_names.add("baseline-diff.json")
        checks.check(f"{label}: exact expected ZIP entry set", set(names) == expected_names and len(names) == len(expected_names), names)
        manifest = validate_manifest(checks, label, package, original_docs, disk_original_sha)
        if not compare:
            checks.check(f"{label}: no baseline-diff.json and no manifest.compareTo when omitted", "baseline-diff.json" not in names and "compareTo" not in manifest and manifest.get("contentSummary", {}).get("baselineDiffIncluded") is False and manifest.get("redaction", {}).get("baselineDiffContainsRequirementText") is False and manifest.get("statistics", {}).get("baselineDiffIncluded") is False and "baseline-diff.json" not in manifest.get("contentSummary", {}).get("optionalFiles", []), manifest.get("contentSummary", {}).get("optionalFiles"))
        else:
            checks.check(f"{label}: baseline-diff.json present only with compareTo + manifest.compareTo metadata", "baseline-diff.json" in names and isinstance(manifest.get("compareTo"), dict) and manifest.get("contentSummary", {}).get("baselineDiffIncluded") is True and "baseline-diff.json" in manifest.get("contentSummary", {}).get("optionalFiles", []) and manifest.get("redaction", {}).get("baselineDiffContainsRequirementText") is True and manifest.get("statistics", {}).get("baselineDiffIncluded") is True, manifest.get("contentSummary", {}).get("optionalFiles"))
        validate_summary_html(checks, label, blobs["summary.html"], manifest)
        validate_matrix_csv(checks, label, blobs["traceability-matrix.csv"], manifest)
        source_leak_check(checks, label, package, sentinels)
        readme = blobs["README.txt"].decode("utf-8")
        checks.check(f"{label}: README states read-only/non-certified and verification commands", "只读" in readme and "非认证" in readme and "SHA256SUMS.txt" in readme and ("shasum" in readme.lower() or "sha256sum" in readme.lower()), "fixed README notice")
        return package, manifest, original_docs

    plain_pkg, plain_manifest, _ = validate_package("plain package", raw1, compare=False)
    cmp_pkg, cmp_manifest, _ = validate_package("compareTo package", raw3, compare=True)
    if status3 == 200:
        live_diff_status, _, live_diff_raw = client.request("GET", f"/api/projects/{pid}/evidence-revisions/{other}/diff/{current}")
        live_diff = json.loads(live_diff_raw) if live_diff_status == 200 else {}
        packaged_diff = json.loads(cmp_pkg["blobs"].get("baseline-diff.json", b"{}").decode("utf-8"))
        cmeta = cmp_manifest.get("compareTo", {})
        sanity = live_diff.get("summary", {})
        checks.check("live diff baseline=B(current compareTo) -> new=active A has expected summary", live_diff_status == 200 and sanity == EXPECTED_DIFF_SUMMARY, {"status": live_diff_status, "summary": sanity})
        checks.check("compareTo: baseline-diff.json equals live diff API output for B -> A", packaged_diff == live_diff and packaged_diff.get("schemaVersion") == "traceweave.baseline-diff/v1", packaged_diff.get("schemaVersion"))
        checks.check("compareTo: manifest compares baseline B -> current A with expected summary and flags", cmeta.get("baselineEvidenceRevisionId") == other and cmeta.get("currentEvidenceRevisionId") == current and cmeta.get("summary") == EXPECTED_DIFF_SUMMARY and cmeta.get("schemaVersion") == "traceweave.baseline-diff/v1" and cmeta.get("containsRequirementText") is True and cmeta.get("containsSourceCode") is False and cmeta.get("artifact") == "baseline-diff.json", cmeta.get("summary"))
        changed = packaged_diff.get("requirements", {}).get("changed", [])
        text_change = changed[0].get("changes", {}).get("text", {}) if changed else {}
        checks.check("compareTo: only SSY-LLR-003 text changed with full old(B revised)/new(A original) values", len(changed) == 1 and changed[0].get("id") == "SSY-LLR-003" and changed[0].get("changedFields") == ["text"] and DIFF_MARKER in text_change.get("old", "") and DIFF_MARKER not in text_change.get("new", "") and len(text_change.get("old", "")) > 100 and len(text_change.get("new", "")) > 100, {"changedIds": [x.get("id") for x in changed], "oldLen": len(text_change.get("old", "")), "newLen": len(text_change.get("new", ""))})
        suspects = packaged_diff.get("suspectCandidates", {})
        items = suspects.get("items", [])
        checks.check("compareTo: 3 unconfirmed machine suspects, none confirmed/invalid", suspects.get("status") == "machine-candidates-unconfirmed" and len(items) == 3 and all(i.get("status") == "unconfirmed" for i in items) and all(i.get("status") not in ("invalid", "confirmed") for i in items), {"ids": [i.get("id") for i in items], "statuses": [i.get("status") for i in items], "rules": sorted({i.get("ruleId") for i in items})})
        checks.check("compareTo: no baseline-diff.json in plain package bytes (only expected optional diff)", b"baseline-diff.json" not in raw1, "diff marker absent from plain ZIP bytes")
    else:
        checks.check("compareTo live diff checks skipped because package GET failed", False, status3)

    # --- negative HTTP matrix ----------------------------------------------
    missing_eid = "ev_" + "0" * 16
    missing_pid = "prj_" + "0" * 16
    cases: list[tuple[str, str, str | None, int, str]] = [
        ("cross-project evidence ID", "GET", f"/api/projects/{pid}/evidence-revisions/{acme_eid}/review-package", 404, "NOT_FOUND"),
        ("missing evidence ID", "GET", f"/api/projects/{pid}/evidence-revisions/{missing_eid}/review-package", 404, "NOT_FOUND"),
        ("missing project ID", "GET", f"/api/projects/{missing_pid}/evidence-revisions/{current}/review-package", 404, "NOT_FOUND"),
        ("cross-project compareTo", "GET", f"{no_query_path}?compareTo={acme_eid}", 404, "NOT_FOUND"),
        ("unknown compareTo", "GET", f"{no_query_path}?compareTo={missing_eid}", 404, "NOT_FOUND"),
        ("unknown query download=1", "GET", f"{no_query_path}?download=1", 400, "VALIDATION_ERROR"),
        ("unknown extra query with compareTo", "GET", f"{compare_path}&download=1", 400, "VALIDATION_ERROR"),
        ("arbitrary query foo=bar", "GET", f"{no_query_path}?foo=bar", 400, "VALIDATION_ERROR"),
        ("empty compareTo", "GET", f"{no_query_path}?compareTo=", 400, "VALIDATION_ERROR"),
        ("whitespace-only compareTo", "GET", f"{no_query_path}?compareTo=+++", 400, "VALIDATION_ERROR"),
        ("duplicate compareTo", "GET", f"{no_query_path}?compareTo={other}&compareTo={other}", 400, "VALIDATION_ERROR"),
        ("control char in compareTo", "GET", f"{no_query_path}?compareTo=ev_bad%0Aid", 400, "VALIDATION_ERROR"),
        ("overlong compareTo >128", "GET", f"{no_query_path}?compareTo=" + "x" * 129, 400, "VALIDATION_ERROR"),
        ("POST not a write/read route", "POST", f"{no_query_path}", None, ""),
    ]
    negatives = []
    for name, method, path, expected_status, expected_code in cases:
        status, hdr, raw = client.request(method, path, {} if method != "GET" else None)
        code = error_code(raw)
        try:
            body = json.loads(raw.decode("utf-8"))
            has_error_envelope = isinstance(body.get("error"), dict) and isinstance(body.get("error", {}).get("message"), str)
        except Exception:
            has_error_envelope = False
        if expected_status is None:
            ok = status in (404, 405) and has_error_envelope and method == "POST"
        else:
            ok = status == expected_status and code == expected_code and has_error_envelope
        safe_error = has_error_envelope and not raw.startswith(b"PK") and all(x not in raw.decode("utf-8", errors="replace") for x in ("Traceback", "/Users/", "File \"", "/private/tmp/", "/tmp/tw-"))
        ok = ok and safe_error and "application/json" in hdr.get("content-type", "").lower()
        checks.check(f"negative {name}: HTTP {expected_status or '404/405'} JSON envelope, no zip/path/traceback", ok, {"status": status, "code": code, "contentType": hdr.get("content-type")})
        negatives.append({"case": name, "method": method, "status": status, "code": code, "ok": ok})
    report["negatives"] = negatives

    # --- read-only invariant after all GETs/errors -------------------------
    after = snapshot()
    checks.check("read-only: project detail raw bytes unchanged (active, revisions, audit embedded, etc.)", before["detailRawSha"] == after["detailRawSha"] and before["detail"] == after["detail"] and after["activeId"] == current, {"before": before["detailRawSha"], "after": after["detailRawSha"]})
    checks.check("read-only: audit endpoint raw bytes/count unchanged (no audit appended by downloads/errors)", before["auditRawSha"] == after["auditRawSha"] and before["audit"] == after["audit"] and before["auditCount"] == after["auditCount"], {"beforeCount": before["auditCount"], "afterCount": after["auditCount"]})
    checks.check("read-only: three model API hashes unchanged", before["models"] == after["models"], {k: v["sha256"][:16] for k, v in after["models"].items()})
    disk_after = {kind: sha256_bytes((ev_dir / fname).read_bytes()) for kind, fname in ARTIFACT_FILES.items()}
    checks.check("read-only: on-disk raw evidence artifact hashes unchanged", disk_after == disk_original_sha and disk_after == {k: v["sha256"] for k, v in before["models"].items()} and {k: {kk: vv for kk, vv in v.items() if kk != "status"} for k, v in before["models"].items()} == {k: {"sha256": v, "bytes": (ev_dir / ARTIFACT_FILES[k]).stat().st_size} for k, v in disk_after.items()}, disk_after)

    # Final repeated download after negatives must still be byte-identical.
    status5, _, raw5 = client.request("GET", compare_path)
    checks.check("after negatives: compareTo package repeats same bytes and does not modify state", status5 == 200 and raw5 == raw3 and snapshot()["detailRawSha"] == before["detailRawSha"] and snapshot()["auditRawSha"] == before["auditRawSha"], sha256_bytes(raw5))

    summary = checks.summary()
    report["summary"] = summary
    report["ok"] = summary["failed"] == 0
    report["elapsedMs"] = round((time.monotonic() - started) * 1000)
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\nREVIEW_PACKAGE_ACCEPTANCE {'PASS' if report['ok'] else 'FAIL'} passed={summary['passed']} failed={summary['failed']} total={summary['total']}")
    print(f"report: {report_path.resolve()}")
    if saved:
        print("saved: " + json.dumps(saved, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
