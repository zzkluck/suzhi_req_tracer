#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SSY TraceWeave release self-check (pure standard library, cross-platform).

Default (fast, < 5 s):
  1. verify MANIFEST.json + SHA256SUMS against every file in this package
  2. pin the key artifacts and assert basic content facts (models, flagship HTML)
  3. report Python / OS / optionally installed tools (never installs anything)
  4. smoke-run `traceweave_engine verify` on the demo trace model

With --run-tests (adds ~10 s on a normal laptop):
  run the unpacked stdlib unittest suites (engine, hierarchy, onboarding, doors,
  doors_sync, doxygen, bridges, research/gtest and project_import when CMake+Ninja
  are present).  Suites whose external tools are missing are reported as skipped,
  never as passed, and are not counted in the passed-test total.

Usage:
    python3 tools/verify_release.py
    python3 tools/verify_release.py --run-tests
    python3 tools/verify_release.py --run-tests --json-out selfcheck.json
Exit code: 0 = all executed checks passed (skips allowed for missing optional tools),
           1 = at least one integrity/smoke/test check failed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_VERSION = "1.0.0"
MIN_PYTHON_INTEGRITY = (3, 8)
MIN_PYTHON_COMPONENTS = (3, 10)

PINNED_KEY_ARTIFACTS = {
    "studio/dist/index.html": "257101b1c638b0e2f414070e416a02ac872ed8e08c110bb804d98d5a56e87a9e",
    "studio/dist/trace-model.json": "524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39",
    "studio/dist/trace-model.extended.json": "e1b7970832949830c8f87dab408fb7d2a5510690a3ba8ce9293ac7df8cd736f7",
    "studio/dist/hierarchy-model.json": "338bcc5c74516a3c9cbf4336586cbe43187ca4c4a40989684f551f1f66083061",
    "studio/dist/hierarchy-demo.json": "327050691751606250a1f6d8aae3d944ccaf9587787f18d349281bf5a0166dce",
    "vscode-extension/dist/ssy-traceweave-shell-0.1.0.vsix": "720e1a78d78ad722a500ceebdde56109d05916751e447d333912b6304772cee1",
    "delivery-report.html": "614a6b0be794cb8e08a1c4eb0dba31ab3b23bb0cf6021bd6b5b73735bfe9e0b9",
    "engine/build/demo/trace-model.json": "524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39",
    "web/dist/index.html": "7d7d382b39df25ab8fa2ca585e5094418a9d1c0f4dfeda76e6a98b3dad69f557",
}

EXPECTED_MODEL_STATS = {
    "requirements": 12,
    "covered": 10,
    "gaps": 2,
    "coveragePct": 83.3,
    "validLocations": 14,
    "orphanReferences": 1,
    "totalAnnotations": 15,
    "issues": 1,
}

FLAGSHIP_MARKERS = ["总览", "追溯工作台", "覆盖与缺口", "证据报告", "需求全景", "导入项目", "SSY-LLR-008", "SSY-LLR-099"]

# id, title, cwd (relative to package root), unittest argv, expected tests, kind, required tools, python paths
SUITES = [
    {"id": "engine", "title": "engine (stdlib)", "cwd": "engine", "argv": ["-m", "unittest", "discover", "-s", "tests", "-q"],
     "expect": 299, "kind": "core", "tools": [], "pypaths": ["engine"]},
    {"id": "hierarchy", "title": "hierarchy (three-level overlay)", "cwd": "hierarchy", "argv": ["-m", "unittest", "discover", "-s", "tests", "-q"],
     "expect": 78, "kind": "core", "tools": [], "pypaths": ["hierarchy"]},
    {"id": "onboarding", "title": "onboarding (DOORS handoff)", "cwd": ".", "argv": ["-m", "unittest", "discover", "-s", "onboarding/tests", "-q"],
     "expect": 29, "kind": "core", "tools": [], "pypaths": ["onboarding", "engine"]},
    {"id": "doors", "title": "doors (DXL static references, synthetic CSV)", "cwd": ".", "argv": ["-m", "unittest", "discover", "-s", "doors/tests", "-q"],
     "expect": 44, "kind": "core", "tools": [], "pypaths": []},
    {"id": "doors_sync", "title": "doors_sync (Python protocol prototype only)", "cwd": "doors_sync", "argv": ["-m", "unittest", "discover", "-s", "tests", "-q"],
     "expect": 48, "kind": "core", "tools": [], "pypaths": ["doors_sync"]},
    {"id": "doxygen", "title": "doxygen tools (catalog generator)", "cwd": "doxygen", "argv": ["-m", "unittest", "tools/test_doors_csv_to_requirement_catalog.py", "-q"],
     "expect": 12, "kind": "core", "tools": [], "pypaths": []},
    {"id": "project_import", "title": "project_import (needs real CMake + Ninja)", "cwd": ".", "argv": ["-m", "unittest", "discover", "-s", "project_import/tests", "-q"],
     "expect": 26, "kind": "tool", "tools": ["cmake", "ninja"], "pypaths": ["project_import", "engine"]},
    {"id": "bridges_doxygen_xml", "title": "bridges/doxygen_xml (native bridge pending adaptation)", "cwd": ".", "argv": ["-m", "unittest", "discover", "-s", "bridges/doxygen_xml/tests", "-q"],
     "expect": 27, "kind": "supplemental", "tools": [], "pypaths": ["bridges/doxygen_xml", "engine"]},
    {"id": "research_gtest", "title": "research/gtest (prototype)", "cwd": "research/gtest", "argv": ["-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py", "-q"],
     "expect": 28, "kind": "supplemental", "tools": [], "pypaths": []},
]

IGNORED_RUNTIME_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_cmd(argv, cwd=None, env=None, timeout=60):
    proc = subprocess.run(
        argv,
        cwd=str(cwd) if cwd else None,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
    )
    out = proc.stdout.decode("utf-8", "replace") if proc.stdout else ""
    err = proc.stderr.decode("utf-8", "replace") if proc.stderr else ""
    return proc.returncode, out, err


class Checker:
    def __init__(self):
        self.checks = []
        self.warnings = []

    def add(self, cid, ok, detail, warn=False):
        self.checks.append({"id": cid, "status": "pass" if ok else ("warn" if warn else "fail"), "detail": detail})
        return ok

    def warn(self, message):
        self.warnings.append(message)
        self.checks.append({"id": "warning", "status": "warn", "detail": message})

    @property
    def ok(self):
        return all(c["status"] != "fail" for c in self.checks)


def detect_tool(name: str):
    path = shutil.which(name)
    if not path:
        return {"found": False, "path": None, "version": None}
    version = None
    args = [path, "--version"] if name != "ninja" else [path, "--version"]
    try:
        rc, out, err = run_cmd(args, timeout=10)
        first = (out or err or "").strip().splitlines()
        version = first[0][:160] if first else None
    except Exception as exc:  # noqa: BLE001
        version = "unavailable (%s)" % type(exc).__name__
    return {"found": True, "path": path, "version": version}


def detect_browsers():
    found = []
    candidates = [
        ("Chrome (macOS)", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        ("Chromium (macOS)", "/Applications/Chromium.app/Contents/MacOS/Chromium"),
        ("Microsoft Edge (macOS)", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
        ("Firefox (macOS)", "/Applications/Firefox.app/Contents/MacOS/firefox"),
        ("Safari (macOS)", "/Applications/Safari.app"),
        ("Chrome (Windows)", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        ("Chrome (Windows x86)", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        ("Microsoft Edge (Windows)", r"C:\Program Files (x86)\Microsoft Edge\Application\msedge.exe"),
        ("Firefox (Windows)", r"C:\Program Files\Mozilla Firefox\firefox.exe"),
    ]
    for label, path in candidates:
        if Path(path).exists():
            found.append(label)
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "firefox"):
        p = shutil.which(name)
        if p:
            found.append("%s (%s)" % (name, p))
    return sorted(set(found))


def check_integrity(root: Path, ck: Checker):
    manifest_path = root / "MANIFEST.json"
    sums_path = root / "SHA256SUMS"
    info = {"manifestSha256": None, "sha256sumsSha256": None, "checkedFiles": 0, "checkedBytes": 0}
    if not manifest_path.is_file():
        ck.add("manifest.present", False, "MANIFEST.json is missing next to tools/")
        return None, info
    if not sums_path.is_file():
        ck.add("sha256sums.present", False, "SHA256SUMS is missing next to tools/")
        return None, info
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        ck.add("manifest.parse", False, "MANIFEST.json is not valid JSON: %s" % exc)
        return None, info
    ck.add("manifest.schema", manifest.get("schema") == "ssy-traceweave-release-manifest/v1",
           "schema=%r name=%r version=%r" % (manifest.get("schema"), manifest.get("name"), manifest.get("version")))
    if root.name != manifest.get("name"):
        ck.warn("package directory is named %r but manifest name is %r (renamed after extraction is fine)" % (root.name, manifest.get("name")))

    files = manifest.get("files") or []
    by_path = {}
    bad = []
    total = 0
    for rec in files:
        rel = rec.get("path", "")
        if rel in by_path:
            bad.append("duplicate manifest entry: %s" % rel)
            continue
        by_path[rel] = rec
        parts = rel.split("/")
        if rel.startswith("/") or "\\" in rel or ".." in parts or rel in ("", "MANIFEST.json", "SHA256SUMS"):
            bad.append("unsafe manifest path: %r" % rel)
            continue
        p = root / rel
        if not p.is_file():
            bad.append("missing file: %s" % rel)
            continue
        size = p.stat().st_size
        if size != rec.get("bytes"):
            bad.append("size mismatch: %s (manifest %s, actual %s)" % (rel, rec.get("bytes"), size))
        if sha256_file(p) != rec.get("sha256"):
            bad.append("sha256 mismatch: %s" % rel)
        total += size
    if len(files) != manifest.get("fileCount"):
        bad.append("fileCount field (%r) != len(files) (%d)" % (manifest.get("fileCount"), len(files)))
    if total != manifest.get("totalBytes"):
        bad.append("totalBytes field (%r) != sum of listed bytes (%d)" % (manifest.get("totalBytes"), total))
    ck.add("manifest.files", not bad, "%d files, %d bytes%s" % (len(files), total, "" if not bad else "; " + "; ".join(bad[:8])))
    info["checkedFiles"] = len(files) - len([b for b in bad if b.startswith("missing file")])
    info["checkedBytes"] = total

    # unexpected files on disk
    extras = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if rel in ("MANIFEST.json", "SHA256SUMS") or rel in by_path:
            continue
        parts = rel.split("/")
        if p.name in IGNORED_RUNTIME_NAMES or "__pycache__" in parts or rel.endswith((".pyc", ".pyo")) or parts[0] == "__MACOSX":
            continue
        extras.append(rel)
    ck.add("manifest.noUnexpectedFiles", not extras, "no unexpected files" if not extras else "unexpected files: %s" % ", ".join(extras[:10]))

    # SHA256SUMS (covers MANIFEST.json too, everything except SHA256SUMS itself)
    sums_bad = []
    sums_seen = {}
    for lineno, line in enumerate(sums_path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if not line.strip():
            continue
        m = re.match(r"^([0-9a-fA-F]{64})  (.+)$", line)
        if not m:
            sums_bad.append("line %d: bad format" % lineno)
            continue
        digest, rel = m.group(1).lower(), m.group(2)
        sums_seen[rel] = digest
    for rel, digest in sums_seen.items():
        p = root / rel
        if rel.startswith("/") or ".." in rel.split("/"):
            sums_bad.append("unsafe path %r" % rel)
            continue
        if not p.is_file():
            sums_bad.append("missing file %s" % rel)
        elif sha256_file(p) != digest:
            sums_bad.append("sha256 mismatch %s" % rel)
    expected_sums_paths = set(by_path) | {"MANIFEST.json"}
    if set(sums_seen) != expected_sums_paths:
        missing = sorted(expected_sums_paths - set(sums_seen))
        extra = sorted(set(sums_seen) - expected_sums_paths)
        if missing:
            sums_bad.append("not listed in SHA256SUMS: %s" % ", ".join(missing[:8]))
        if extra:
            sums_bad.append("listed in SHA256SUMS but not in manifest: %s" % ", ".join(extra[:8]))
    ck.add("sha256sums.verify", not sums_bad,
           "%d entries verified (including MANIFEST.json)%s" % (len(sums_seen), "" if not sums_bad else "; " + "; ".join(sums_bad[:8])))
    info["manifestSha256"] = sha256_file(manifest_path)
    info["sha256sumsSha256"] = sha256_file(sums_path)
    info["sha256sumsEntries"] = len(sums_seen)
    return manifest, info


def check_key_artifacts(root: Path, manifest: dict, ck: Checker):
    results = {}
    bad = []
    for rel, expected in PINNED_KEY_ARTIFACTS.items():
        p = root / rel
        actual = sha256_file(p) if p.is_file() else None
        ok = actual == expected
        results[rel] = {"expected": expected, "actual": actual, "ok": ok}
        if not ok:
            bad.append(rel)
    ck.add("keyArtifacts.pinned", not bad,
           "%d/%d pinned key artifacts match their expected SHA-256%s" % (len(PINNED_KEY_ARTIFACTS) - len(bad), len(PINNED_KEY_ARTIFACTS),
                                                                           "" if not bad else "; mismatch: " + ", ".join(bad)))
    # manifest-declared key artifacts must agree with pinned values / files
    mbad = []
    for rel in (manifest.get("keyArtifacts") or {}):
        p = root / rel
        if not p.is_file():
            mbad.append("missing " + rel)
            continue
        rec = next((f for f in manifest["files"] if f["path"] == rel), None)
        if rec is None or rec["sha256"] != sha256_file(p):
            mbad.append("manifest sha mismatch " + rel)
    ck.add("keyArtifacts.manifest", not mbad, "manifest keyArtifacts consistent" if not mbad else "; ".join(mbad[:6]))

    # lightweight content facts
    try:
        model = json.loads((root / "studio/dist/trace-model.json").read_text(encoding="utf-8"))
        facts_ok = model.get("schemaVersion") == "traceweave/v1" and model.get("demo") is True and model.get("stats") == EXPECTED_MODEL_STATS
        ck.add("facts.studioModel", facts_ok,
               "schemaVersion=%r demo=%r stats match=%r" % (model.get("schemaVersion"), model.get("demo"), model.get("stats") == EXPECTED_MODEL_STATS))
    except Exception as exc:  # noqa: BLE001
        ck.add("facts.studioModel", False, "cannot read studio/dist/trace-model.json: %s" % exc)
    try:
        ext = json.loads((root / "studio/dist/trace-model.extended.json").read_text(encoding="utf-8"))
        h = ext.get("hierarchy") or {}
        ok = (h.get("schemaVersion") == "traceweave.hierarchy/v1" and len(h.get("requirements") or []) == 24
              and len(h.get("links") or []) == 25 and len(h.get("levels") or []) == 3)
        ck.add("facts.hierarchyOverlay", ok, "levels=%s requirements=%s links=%s" % (
            len(h.get("levels") or []), len(h.get("requirements") or []), len(h.get("links") or [])))
    except Exception as exc:  # noqa: BLE001
        ck.add("facts.hierarchyOverlay", False, "cannot read extended model: %s" % exc)
    try:
        html = (root / "studio/dist/index.html").read_text(encoding="utf-8", errors="replace")
        missing = [m for m in FLAGSHIP_MARKERS if m not in html]
        ck.add("facts.flagshipMarkers", not missing,
               "all %d flagship labels/markers present in studio/dist/index.html" % len(FLAGSHIP_MARKERS) if not missing else "missing: %s" % ", ".join(missing))
        external = re.findall(r"""(?:src|href)\s*=\s*["']https?://""", html, flags=re.I)
        ck.add("facts.flagshipNoRemoteScripts", not external, "no remote src/href found in flagship HTML" if not external else "remote src/href count %d" % len(external))
    except Exception as exc:  # noqa: BLE001
        ck.add("facts.flagshipMarkers", False, "cannot read studio/dist/index.html: %s" % exc)
    return results


def run_engine_smoke(root: Path, ck: Checker):
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(root / "engine"), env.get("PYTHONPATH", "")]).rstrip(os.pathsep)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    arg = "engine/build/demo/trace-model.json"
    try:
        rc, out, err = run_cmd([sys.executable, "-m", "traceweave_engine", "verify", "--model", arg], cwd=root, env=env, timeout=60)
        text = (out + ("\n" + err if err.strip() else "")).strip()
        ok = rc == 0 and "OK" in out
        ck.add("smoke.engineVerify", ok, "exit=%d :: %s" % (rc, " | ".join(text.splitlines()[:4])[:600]))
        return {"argv": ["python", "-m", "traceweave_engine", "verify", "--model", arg], "returncode": rc, "ok": ok,
                "stdoutHead": "\n".join(out.splitlines()[:6])[:1000], "stderrHead": err.strip()[:600]}
    except Exception as exc:  # noqa: BLE001
        ck.add("smoke.engineVerify", False, "could not run engine verify: %s" % exc)
        return {"ok": False, "error": str(exc)}


def run_suites(root: Path, ck: Checker, timeout: int):
    result = {"requested": True, "suites": [], "totals": {}}
    py_ok = sys.version_info[:2] >= MIN_PYTHON_COMPONENTS
    for s in SUITES:
        entry = {"id": s["id"], "title": s["title"], "kind": s["kind"], "expectedTests": s["expect"],
                 "testsRun": None, "skippedTests": None, "executedPassed": None, "status": "skipped",
                 "reason": None, "durationSeconds": None, "exitCode": None, "detail": None}
        if not py_ok:
            entry["reason"] = "Python >= 3.10 required by components (running %d.%d)" % sys.version_info[:2]
            result["suites"].append(entry)
            continue
        missing = [t for t in s["tools"] if not shutil.which(t)]
        if missing:
            entry["reason"] = "missing external tool(s): %s (not installed by this script)" % ", ".join(missing)
            result["suites"].append(entry)
            continue
        env = os.environ.copy()
        paths = [str(root / p) for p in s["pypaths"]]
        old = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = os.pathsep.join(paths + ([old] if old else []))
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        argv = [sys.executable] + s["argv"]
        t0 = time.time()
        entry["status"] = "fail"
        try:
            rc, out, err = run_cmd(argv, cwd=root / s["cwd"], env=env, timeout=timeout)
            entry["exitCode"] = rc
            combined = (out or "") + "\n" + (err or "")
            m = re.search(r"Ran (\d+) tests? in ", combined)
            ran = int(m.group(1)) if m else None
            entry["testsRun"] = ran
            ms = re.search(r"OK \(skipped=(\d+)\)", combined)
            skipped_inside = int(ms.group(1)) if ms else 0
            entry["skippedTests"] = skipped_inside if rc == 0 else None
            entry["executedPassed"] = (ran - skipped_inside) if (rc == 0 and ran is not None) else None
            tail = " | ".join([ln.strip() for ln in combined.strip().splitlines() if ln.strip()][-2:])[:400]
            if rc == 0 and ran == s["expect"]:
                entry["status"] = "pass"
                entry["detail"] = "Ran %d tests, OK%s" % (ran, (" (skipped=%d)" % skipped_inside) if skipped_inside else "")
            elif rc == 0 and ran is not None and ran != s["expect"]:
                entry["status"] = "fail"
                entry["detail"] = "Ran %d tests but %d expected; %s" % (ran, s["expect"], tail)
            else:
                entry["status"] = "fail"
                entry["detail"] = "exit=%s testsRun=%s; %s" % (rc, ran, tail)
        except subprocess.TimeoutExpired:
            entry["status"] = "fail"
            entry["detail"] = "timeout after %ss" % timeout
        except Exception as exc:  # noqa: BLE001
            entry["status"] = "fail"
            entry["detail"] = "failed to launch: %s" % exc
        entry["durationSeconds"] = round(time.time() - t0, 2)
        result["suites"].append(entry)
        ck.add("tests." + s["id"], entry["status"] == "pass",
               ("%s: %s (expected %d)" % (entry["status"].upper(), entry.get("detail") or entry.get("reason"), s["expect"])))
        # skipped entries were not added above; add informational check rows
    # add explicit rows for skipped suites (kept out of pass/fail totals)
    for entry in result["suites"]:
        if entry["status"] == "skipped":
            ck.checks.append({"id": "tests." + entry["id"], "status": "skip", "detail": "SKIPPED: %s" % entry["reason"]})
    pass_tests = sum((e["testsRun"] or 0) - (e["skippedTests"] or 0) for e in result["suites"] if e["status"] == "pass")
    skipped_inside_tests = sum((e["skippedTests"] or 0) for e in result["suites"] if e["status"] == "pass")
    executed_tests = sum((e["testsRun"] or 0) for e in result["suites"] if e["status"] == "pass")
    expected_all = sum(s["expect"] for s in SUITES)
    expected_core = sum(s["expect"] for s in SUITES if s["kind"] == "core")
    expected_with_project_import = expected_core + sum(s["expect"] for s in SUITES if s["id"] == "project_import")
    result["totals"] = {
        "passedTests": pass_tests,
        "executedTests": executed_tests,
        "skippedTestsInsidePassingSuites": skipped_inside_tests,
        "expectedTestsIfAllRun": expected_all,
        "expectedCoreNoToolsTests": expected_core,
        "expectedCorePlusProjectImportTests": expected_with_project_import,
        "suitesPassed": sum(1 for e in result["suites"] if e["status"] == "pass"),
        "suitesFailed": sum(1 for e in result["suites"] if e["status"] == "fail"),
        "suitesSkipped": sum(1 for e in result["suites"] if e["status"] == "skipped"),
    }
    result["complete"] = (result["totals"]["suitesFailed"] == 0 and result["totals"]["suitesSkipped"] == 0
                          and skipped_inside_tests == 0)
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify the SSY TraceWeave release package (stdlib only)")
    ap.add_argument("--root", default=None, help="package root (default: parent of this tools/ directory)")
    ap.add_argument("--run-tests", action="store_true", help="also run unpacked unittest suites (opt-in, slower)")
    ap.add_argument("--timeout", type=int, default=300, help="timeout per unittest suite in seconds (default 300)")
    ap.add_argument("--json", action="store_true", help="print only the JSON report to stdout")
    ap.add_argument("--json-out", default=None, help="write the JSON report to this path as well")
    args = ap.parse_args()

    started = time.time()
    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    ck = Checker()
    report = {
        "schema": "ssy-traceweave-verify/v1",
        "tool": "tools/verify_release.py",
        "toolVersion": SCRIPT_VERSION,
        "startedAtUtc": utcnow(),
        "packageRoot": root.name,
    }

    py = sys.version_info
    report["python"] = {"version": "%d.%d.%d" % (py.major, py.minor, py.micro), "implementation": platform.python_implementation(),
                        "minIntegrity": "%d.%d" % MIN_PYTHON_INTEGRITY, "minComponents": "%d.%d" % MIN_PYTHON_COMPONENTS}
    ck.add("python.version", py[:2] >= MIN_PYTHON_INTEGRITY,
           "Python %s (integrity checker needs >= %d.%d; component suites were validated on Python 3.14.6, require >= %d.%d)" % (
               report["python"]["version"], MIN_PYTHON_INTEGRITY[0], MIN_PYTHON_INTEGRITY[1],
               MIN_PYTHON_COMPONENTS[0], MIN_PYTHON_COMPONENTS[1]))
    if py[:2] < MIN_PYTHON_COMPONENTS:
        ck.warn("Python < 3.10: component code/tests are expected to require >= 3.10 and will be skipped")

    manifest, integrity = check_integrity(root, ck)
    report["integrity"] = integrity
    report["keyArtifacts"] = check_key_artifacts(root, manifest, ck) if manifest is not None else {}

    tools = {}
    for name in ("cmake", "ninja", "doxygen", "node", "npm", "git"):
        tools[name] = detect_tool(name)
    report["environment"] = {
        "platform": platform.platform(),
        "system": platform.system(),
        "machine": platform.machine(),
        "tools": {k: {"found": v["found"], "version": v["version"]} for k, v in tools.items()},
        "browsersDetected": detect_browsers(),
    }
    ck.checks.append({"id": "environment", "status": "info",
                      "detail": "OS=%s | python=%s | tools: %s | browsers: %s" % (
                          platform.platform(), report["python"]["version"],
                          ", ".join("%s=%s" % (k, (v["version"] or "missing")) for k, v in tools.items()),
                          ", ".join(report["environment"]["browsersDetected"]) or "none detected (not required for integrity)")})

    report["smoke"] = run_engine_smoke(root, ck)

    if args.run_tests:
        report["tests"] = run_suites(root, ck, args.timeout)
    else:
        report["tests"] = {"requested": False, "suites": [], "note": "run with --run-tests to execute the unpacked unittest suites"}

    report["checks"] = ck.checks
    report["warnings"] = ck.warnings
    report["ok"] = ck.ok
    report["finishedAtUtc"] = utcnow()
    report["durationSeconds"] = round(time.time() - started, 2)

    if args.json_out:
        outp = Path(args.json_out)
        if outp.parent and str(outp.parent) not in ("", "."):
            outp.parent.mkdir(parents=True, exist_ok=True)
        outp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("SSY TraceWeave release self-check :: package=%s" % root.name)
        for c in ck.checks:
            label = {"pass": "[ OK ]", "fail": "[FAIL]", "warn": "[WARN]", "skip": "[SKIP]", "info": "[INFO]"}.get(c["status"], "[????]")
            print("%s %-32s %s" % (label, c["id"], c["detail"]))
        t = report["tests"]
        if t.get("requested"):
            tot = t["totals"]
            print("\nTests: %d passed, %d auto-skipped inside passing suites, %d expected if all suites run / all tests executed; "
                  "suites pass=%d fail=%d skip=%d; complete(no skips)=%s" % (
                      tot["passedTests"], tot["skippedTestsInsidePassingSuites"], tot["expectedTestsIfAllRun"],
                      tot["suitesPassed"], tot["suitesFailed"], tot["suitesSkipped"], t["complete"]))
        else:
            print("\nTests: not requested (use --run-tests)")
        print("RESULT: %s in %.2fs" % ("PASS" if report["ok"] else "FAIL", report["durationSeconds"]))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
