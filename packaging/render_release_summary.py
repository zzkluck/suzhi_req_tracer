#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render release/README.md from final build + selfcheck results and enrich LATEST.json.

Run after packaging/build_release.py and packaging/run_selfcheck.py:
    python3 packaging/render_release_summary.py
Pure stdlib.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RELEASE = REPO / "release"
TEMPLATE = HERE / "templates" / "RELEASE-SUMMARY.md"


def human(n: int) -> str:
    return "{:,}".format(int(n))


def main() -> int:
    build = json.loads((HERE / "build-result.json").read_text(encoding="utf-8"))
    selfcheck = json.loads((RELEASE / "selfcheck-report.json").read_text(encoding="utf-8"))
    latest = json.loads((RELEASE / "LATEST.json").read_text(encoding="utf-8"))
    pkg = build["packageName"]
    zip_key, tgz_key = pkg + ".zip", pkg + ".tar.gz"
    az, at = build["archives"][zip_key], build["archives"][tgz_key]
    zip_path = REPO / az["path"]
    tgz_path = REPO / at["path"]
    v = selfcheck.get("verifier", {})
    t = v.get("totals", {})
    bs = selfcheck.get("browserSmoke", {})
    guide = build.get("htmlGuide") or {}
    if not guide.get("included"):
        raise SystemExit("HTML guide was NOT included in the final build; cannot render final release summary")
    if not selfcheck.get("ok"):
        raise SystemExit("selfcheck is not ok; refusing to render final release summary")
    tokens = {
        "PACKAGE_NAME": pkg,
        "VERSION": build["version"],
        "LABEL": build["label"],
        "BUILD_DATE": build.get("builtAtUtc", "")[:10],
        "BUILT_AT_UTC": build.get("builtAtUtc", ""),
        "ZIP_ABS": str(zip_path),
        "ZIP_BYTES": human(az["bytes"]),
        "ZIP_MIB": "%.2f" % (az["bytes"] / 1048576.0),
        "ZIP_SHA256": az["sha256"],
        "TGZ_ABS": str(tgz_path),
        "TGZ_BYTES": human(at["bytes"]),
        "TGZ_MIB": "%.2f" % (at["bytes"] / 1048576.0),
        "TGZ_SHA256": at["sha256"],
        "ARCHIVE_FILES": str(selfcheck.get("zipExtract", {}).get("files")),
        "TOTAL_MIB": "%.2f" % (build["totalBytes"] / 1048576.0),
        "FILE_COUNT": human(build["fileCount"]),
        "TOTAL_BYTES": human(build["totalBytes"]),
        "RELEASE_DIR": str(RELEASE),
        "GUIDE_BYTES": human(guide.get("bytes") or 0),
        "GUIDE_SHA256": guide.get("sha256") or "",
        "SELF_CHECK_TIME": selfcheck.get("performedAtUtc", ""),
        "ZIP_EXTRACT_FILES": str(selfcheck.get("zipExtract", {}).get("files")),
        "TESTS_PASSED": str(t.get("passedTests")),
        "TESTS_SKIPPED": str(t.get("skippedTestsInsidePassingSuites")),
        "TESTS_EXPECTED": str(t.get("expectedTestsIfAllRun")),
        "BROWSER_VERSION": bs.get("browserVersion") or "",
        "BROWSER_CHECKS_PASSED": str(bs.get("checksPassed")),
        "BROWSER_CHECKS_TOTAL": str(bs.get("checksTotal")),
    }
    text = TEMPLATE.read_text(encoding="utf-8")
    for k, val in tokens.items():
        text = text.replace("{{" + k + "}}", str(val))
    if "{{" in text:
        raise SystemExit("unresolved token remaining in rendered release README")
    (RELEASE / "README.md").write_text(text, encoding="utf-8")

    # Enrich LATEST.json: rc2 is current; rc1 history stays available and untouched.
    rc1_hist_path = RELEASE / "history" / "rc1" / "LATEST.json"
    rc1_hist = json.loads(rc1_hist_path.read_text(encoding="utf-8")) if rc1_hist_path.is_file() else {}
    rc1_arch = rc1_hist.get("archiveFiles") or {}
    latest["deliverables"] = {
        "zip": {"absolutePath": str(zip_path), "relativePath": az["path"], "bytes": az["bytes"], "sha256": az["sha256"], "recommended": True},
        "tarGz": {"absolutePath": str(tgz_path), "relativePath": at["path"], "bytes": at["bytes"], "sha256": at["sha256"], "recommended": False},
        "deploymentGuideInPackage": {"path": guide.get("dest"), "bytes": guide.get("bytes"), "sha256": guide.get("sha256")},
        "releaseSummary": str(RELEASE / "README.md"),
        "selfcheckReport": str(RELEASE / "SELFCHECK.md"),
        "latestIndex": str(RELEASE / "LATEST.json"),
        "rc1History": str(RELEASE / "history" / "rc1"),
    }
    rc1_record = {
        "packageName": rc1_hist.get("packageName", "ssy-traceweave-0.1.0-rc1"),
        "version": "0.1.0-rc1",
        "status": "final-frozen-deliverable",
        "current": False,
        "deliverable": True,
        "immutable": True,
        "supersededForNewTrialsBy": "0.1.0-rc2",
        "builtAtUtc": rc1_hist.get("builtAtUtc"),
        "archiveFiles": rc1_arch,
        "deliverables": rc1_hist.get("deliverables"),
        "selfcheck": rc1_hist.get("selfcheck"),
        "packageDir": "release/ssy-traceweave-0.1.0-rc1",
        "releaseSummarySnapshot": "release/history/rc1/README.md",
        "selfcheckReportSnapshot": "release/history/rc1/SELFCHECK.md",
        "evidenceDirSnapshot": "release/history/rc1/evidence",
        "latestSnapshot": "release/history/rc1/LATEST.json",
        "note": "第一版内网试用候选，已交付并冻结保留、原样可下载，不重建/不覆盖/不删除。旗舰 257101…e87a9e / 无头 Chromium QA 247/247；第五导航旧需求全景=四列24节点原型演示（不支撑5k–6k）；真实 Safari 报告 §6 仅针对 rc1。新试用首选 rc2。",
    }
    rc2_record = {
        "packageName": pkg,
        "version": build["version"],
        "status": "final-frozen-deliverable",
        "current": True,
        "deliverable": True,
        "immutable": True,
        "supersedesForNewTrials": "0.1.0-rc1",
        "builtAtUtc": build.get("builtAtUtc"),
        "archiveFiles": build["archives"],
        "deliverables": latest["deliverables"],
        "selfcheck": latest.get("selfcheck"),
        "packageDir": "release/" + pkg,
        "releaseSummary": "release/README.md",
        "selfcheckReport": "release/SELFCHECK.md",
        "note": "当前内网试用候选，新试用首选；自定稿起冻结不覆盖。旗舰 bea3892d…e07172（1,071,054 B）/ 无头 Chromium QA 276/276 @2026-12-17T08:41:30.742Z；第五导航聚焦追溯（检索优先+局部证据链）；6k 合成规模 QA S 32/32（boot477/search15/hubSelect22/DOM603）；Safari rc2 实机复测尚未形成最终结论；rc1 历史归档仍可用且未变。",
    }
    latest["currentVersion"] = build["version"]
    latest["previousReleases"] = {"0.1.0-rc1": rc1_record}
    latest["releases"] = {"0.1.0-rc1": rc1_record, "0.1.0-rc2": rc2_record}
    latest["versionState"] = {
        "0.1.0-rc1": {"status": "final-frozen-deliverable", "channel": "intranet-trial-candidate", "deliverable": True,
                      "current": False, "immutable": True, "supersededForNewTrialsBy": "0.1.0-rc2",
                      "archiveFiles": rc1_arch, "builtAtUtc": rc1_hist.get("builtAtUtc"),
                      "note": "第一版内网试用候选，已交付并冻结保留（不重建/不覆盖/不删除，仍可下载）。旗舰 257101…e87a9e/QA247；需求全景24节点原型不支撑5k–6k；新试用首选 rc2。"},
        "0.1.0-rc2": {"status": "final-frozen-deliverable", "channel": "intranet-trial-candidate", "deliverable": True,
                      "current": True, "immutable": True, "supersedesForNewTrials": "0.1.0-rc1",
                      "archiveFiles": build["archives"], "builtAtUtc": build.get("builtAtUtc"),
                      "note": "当前内网试用候选（新试用首选）：聚焦追溯（检索优先+局部证据链）+6k合成规模验证（QA S 32/32，boot477ms/search15ms/hubSelect22ms/DOM603）；旗舰 bea3892d…/QA276；定稿冻结不覆盖；Safari rc2 真实复测待补。"},
    }
    latest["qualification"] = "Not certified. Internal intranet trial candidate only; no DO-330/DO-178C/TQL claim. Synthetic demo data only."
    latest["rc1HistoryNote"] = "rc1 archives/package directory/guide are untouched; rc1 release docs/evidence snapshots are preserved under release/history/rc1/."
    (RELEASE / "LATEST.json").write_text(json.dumps(latest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("rendered release/README.md and updated release/LATEST.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
