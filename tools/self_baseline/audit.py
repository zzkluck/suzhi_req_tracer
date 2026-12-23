#!/usr/bin/env python3
"""Static audit of self-management annotation coverage against requirements/self."""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "engine"
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from traceweave_engine.polyglot import extract_model_annotations  # noqa: E402
from traceweave_engine.self_digest import collect_self_inputs  # noqa: E402

SUFFIX_LANGUAGE = {
    ".py": "python",
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".tsx": "typescript",
}
ID_PATTERN = re.compile(r"TW-LLR-\d+")


def _requirements() -> dict[str, str]:
    raw = (ROOT / "requirements/self/LLR.csv").read_text(encoding="utf-8-sig")
    rows = list(csv.reader(io.StringIO(raw)))
    return {row[0]: row[1] for row in rows[1:] if len(row) >= 2}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    requirements = _requirements()
    normal = {rid for rid, text in requirements.items() if not text.startswith("【")}
    satisfies: dict[str, list[dict]] = defaultdict(list)
    verifies: dict[str, list[dict]] = defaultdict(list)
    all_issues: list[dict] = []
    for rel in collect_self_inputs(ROOT):
        suffix = Path(rel).suffix.lower()
        language = SUFFIX_LANGUAGE.get(suffix)
        if not language:
            continue
        source = (ROOT / rel).read_text(encoding="utf-8-sig")
        result = extract_model_annotations(language, rel, source, ID_PATTERN)
        is_test = "/tests/" in f"/{rel}/" or "/test_" in rel
        for item in result.get("satisfies", []):
            if item.get("requirementId") in requirements and not is_test:
                satisfies[item["requirementId"]].append(item)
        for item in result.get("verifies", []):
            if item.get("requirementId") in requirements:
                verifies[item["requirementId"]].append(item)
        for issue in result.get("verifiesIssues", []):
            if "TW-LLR" in json.dumps(issue, ensure_ascii=False):
                all_issues.append({"file": rel, **issue})

    def _mapped(mapping: dict[str, list[dict]]) -> set[str]:
        return {rid for rid in normal if mapping.get(rid)}

    sat_normal = _mapped(satisfies)
    ver_normal = _mapped(verifies)
    both = sat_normal & ver_normal
    missing_sat = sorted(normal - sat_normal)
    missing_ver = sorted(normal - ver_normal)
    missing_both = sorted(normal - both)
    payload = {
        "normalPython": len(normal),
        "satisfiesNormal": len(sat_normal),
        "verifiesNormal": len(ver_normal),
        "bothNormal": len(both),
        "bothPct": round(100.0 * len(both) / max(1, len(normal)), 2),
        "missingSatisfies": missing_sat,
        "missingVerifies": missing_ver,
        "missingBoth": missing_both,
        "issuesRelatedToIds": all_issues[:100],
        "verifiesTestIds": {rid: sorted({x.get("testId") for x in verifies[rid] if x.get("testId")}) for rid in sorted(verifies)},
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not missing_both else 1


if __name__ == "__main__":
    raise SystemExit(main())
