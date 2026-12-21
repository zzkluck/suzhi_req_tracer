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

    # Enrich LATEST.json with the delivery-facing absolute paths and rc2 placeholder state.
    latest["deliverables"] = {
        "zip": {"absolutePath": str(zip_path), "relativePath": az["path"], "bytes": az["bytes"], "sha256": az["sha256"], "recommended": True},
        "tarGz": {"absolutePath": str(tgz_path), "relativePath": at["path"], "bytes": at["bytes"], "sha256": at["sha256"], "recommended": False},
        "deploymentGuideInPackage": {"path": guide.get("dest"), "bytes": guide.get("bytes"), "sha256": guide.get("sha256")},
        "releaseSummary": str(RELEASE / "README.md"),
        "selfcheckReport": str(RELEASE / "SELFCHECK.md"),
        "latestIndex": str(RELEASE / "LATEST.json"),
    }
    latest["versionState"] = {
        "0.1.0-rc1": {"status": "final-frozen-deliverable", "channel": "intranet-trial-candidate", "deliverable": True,
                      "note": "第一版内网试用候选，可交付实测；定稿后不覆盖。旗舰 257101…/QA247；需求全景为24节点原型演示，不支撑5k–6k规模。"},
        "0.1.0-rc2": {"status": "planned-in-development", "deliverable": False, "archive": None,
                      "note": "并行开发中：检索优先+聚焦局部证据链 UI，6k（5,000–6,000）合成规模验证；完成后另发归档，不覆盖 rc1。"},
    }
    latest["qualification"] = "Not certified. Internal intranet trial candidate only; no DO-330/DO-178C/TQL claim. Synthetic demo data only."
    (RELEASE / "LATEST.json").write_text(json.dumps(latest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("rendered release/README.md and updated release/LATEST.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
