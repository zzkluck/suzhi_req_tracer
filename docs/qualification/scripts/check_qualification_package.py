#!/usr/bin/env python3
"""Read-only consistency checks for docs/qualification (stdlib only).

This is a document-maintenance check, NOT tool qualification, independent
verification, approval, or evidence that any requirement is satisfied.
Run from the repository root:
    python3 docs/qualification/scripts/check_qualification_package.py
Exits 0 if structural checks pass, 1 otherwise. It never writes files.
"""
from __future__ import annotations
import csv
import hashlib
import pathlib
import re
import sys
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[3]
Q = ROOT / "docs" / "qualification"
EXPECTED = [
    "README.md", "00-qualification-strategy.md", "01-tool-qualification-plan.md",
    "02-tool-requirements-specification.md", "03-tool-verification-strategy-and-results.md",
    "04-tool-accomplishment-summary-template.md", "05-tool-configuration-index-template.md",
    "06-user-operational-guide-and-restrictions.md", "07-records-and-checklists.md",
    "08-tool-requirements-verification-matrix.csv", "09-reference-sources.md", "tc-template.md",
    "examples/sample-usage-decision-record.md", "scripts/check_qualification_package.py",
    "10-r4-final-verification-closure.md",
]
ALLOWED = {"DEV_CANDIDATE_PASS", "DEV_VERIFIED_REDTEAM_CLOSED", "PARTIAL_DEV_ONLY", "FAIL_OPEN", "NOT_VERIFIED", "NOT_IMPLEMENTED"}
# Final R4: only rows with direct independent closure evidence may carry the
# closed status. These are development-candidate closures, not qualification approval.
MUST_CLOSED_REDTEAM = {
    "TW-FUN-002", "TW-FUN-003", "TW-FUN-005", "TW-SAF-004", "TW-SAF-006",
    "TW-SAF-007", "TW-SAF-011",
}
MUST_NOT_IMPLEMENTED = {"TW-SAF-001", "TW-SAF-002", "TW-ENV-002", "TW-SEC-001"}
MUST_NOT_VERIFIED = {"TW-PERF-001", "TW-PERF-002", "TW-ENV-003", "TW-ENV-004", "TW-ENV-006", "TW-SEC-002", "TW-FUN-018"}
REQUIRED_COLS = ["RequirementID", "Category", "Title", "Statement", "SourceRationale",
                 "Priority", "SafetyRelated", "VerificationMethod", "CurrentStatus",
                 "ActualResultSummary", "EvidenceNames", "EvidencePaths",
                 "IndependenceStatus", "OpenIssue", "Notes"]

errors: list[str] = []
def fail(msg: str) -> None:
    errors.append(msg)

for rel in EXPECTED:
    if not (Q / rel).is_file():
        fail(f"missing expected file: {rel}")

md_files = sorted(Q.rglob("*.md"))
link_re = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
for f in md_files:
    text = f.read_text(encoding="utf-8")
    rel = f.relative_to(Q).as_posix()
    if not text.startswith("# "):
        fail(f"{rel}: missing H1 heading")
    head = text[:1600]
    for marker in ["文档类型", "工具工作名", "SSY TraceWeave", "0.1 DRAFT", "2026-12-17",
                   "TBD", "不得作符合性声明"]:
        if marker not in head:
            fail(f"{rel}: header missing status marker {marker!r}")
    if not any(x in head for x in ("DRAFT", "TEMPLATE", "EXAMPLE", "参考索引")):
        fail(f"{rel}: header missing draft/template status")
    # Ignore code blocks for links? Links in prose only; code blocks contain none.
    for match in link_re.finditer(text):
        target = match.group(1)
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        path_part = target.split("#", 1)[0]
        if not path_part:
            continue
        dest = (f.parent / path_part).resolve()
        try:
            dest.relative_to(ROOT.resolve())
        except ValueError:
            fail(f"{rel}: internal link escapes repository root: {target}")
            continue
        if not dest.exists():
            fail(f"{rel}: broken internal link: {target}")

# CSV structure / uniqueness / allowed values.
csv_path = Q / "08-tool-requirements-verification-matrix.csv"
raw = csv_path.read_bytes()
if not raw.startswith(b"\xef\xbb\xbf"):
    fail("08 CSV: expected UTF-8 BOM for Excel-friendly consumption")
try:
    rows = list(csv.DictReader(raw.decode("utf-8-sig").splitlines(keepends=True)))
except Exception as exc:
    fail(f"08 CSV: parse error: {exc}")
    rows = []
if rows and list(rows[0].keys()) != REQUIRED_COLS:
    fail(f"08 CSV: columns differ from contract: {list(rows[0].keys())}")
ids = [r["RequirementID"] for r in rows]
if len(ids) != len(set(ids)):
    fail("08 CSV: duplicate RequirementID")
id_re = re.compile(r"^TW-(FUN|SAF|PERF|IO|ENV|SEC)-\d{3}$")
for r in rows:
    rid = r["RequirementID"]
    if not id_re.match(rid):
        fail(f"08 CSV: bad ID format {rid!r}")
    for col in REQUIRED_COLS:
        if not str(r.get(col, "")).strip():
            fail(f"08 CSV {rid}: empty cell {col}")
    if r["CurrentStatus"] not in ALLOWED:
        fail(f"08 CSV {rid}: disallowed status {r['CurrentStatus']!r}")
    if r["Priority"] not in {"P0", "P1", "P2"}:
        fail(f"08 CSV {rid}: disallowed priority {r['Priority']!r}")
    if r["SafetyRelated"] not in {"是", "否"}:
        fail(f"08 CSV {rid}: disallowed SafetyRelated {r['SafetyRelated']!r}")
    if not {x.strip() for x in r["VerificationMethod"].split(";")} <= {"Test", "Review", "Analysis", "Demo"}:
        fail(f"08 CSV {rid}: unexpected VerificationMethod {r['VerificationMethod']!r}")
if any(r["CurrentStatus"] == "FAIL_OPEN" for r in rows):
    fail("final R4 matrix must have no FAIL_OPEN row (reopen only with new evidence)")
for rid in MUST_CLOSED_REDTEAM:
    if rid not in ids or next(r for r in rows if r["RequirementID"] == rid)["CurrentStatus"] != "DEV_VERIFIED_REDTEAM_CLOSED":
        fail(f"{rid}: final closure status mismatch (must be DEV_VERIFIED_REDTEAM_CLOSED for R4 evidence)")
for rid in MUST_NOT_IMPLEMENTED:
    if rid not in ids or next(r for r in rows if r["RequirementID"] == rid)["CurrentStatus"] != "NOT_IMPLEMENTED":
        fail(f"{rid}: production goal must remain NOT_IMPLEMENTED")
for rid in MUST_NOT_VERIFIED:
    if rid not in ids or next(r for r in rows if r["RequirementID"] == rid)["CurrentStatus"] != "NOT_VERIFIED":
        fail(f"{rid}: unverified scope must remain NOT_VERIFIED")

# Every CSV ID and status label must be present in 02, and no extra TW-* IDs there.
spec = (Q / "02-tool-requirements-specification.md").read_text(encoding="utf-8")
spec_ids = set(re.findall(r"\bTW-(?:FUN|SAF|PERF|IO|ENV|SEC)-\d{3}\b", spec))
if spec_ids != set(ids):
    fail(f"ID mismatch 02 vs 08: only02={sorted(spec_ids-set(ids))} only08={sorted(set(ids)-spec_ids)}")
status_zh = {
    "DEV_CANDIDATE_PASS": "开发候选通过",
    "DEV_VERIFIED_REDTEAM_CLOSED": "开发候选证据经独立红队关闭",
    "PARTIAL_DEV_ONLY": "部分观察 / 总体未验",
    "FAIL_OPEN": "FAIL / OPEN", "NOT_VERIFIED": "Not Verified", "NOT_IMPLEMENTED": "Not Implemented",
}
for line in spec.splitlines():
    m = re.match(r"\| \*\*(TW-[A-Z]{3,4}-\d{3})\*\* \|", line)
    if m:
        rid = m.group(1)
        row = next(r for r in rows if r["RequirementID"] == rid)
        if f"**{status_zh[row['CurrentStatus']]}" not in line:
            fail(f"02 status for {rid} does not match 08 {row['CurrentStatus']}")

# Real evidence names must be actual unittest methods in engine/tests, not invented.
defined = set()
for tf in sorted((ROOT / "engine" / "tests").glob("test_*.py")):
    defined.update(re.findall(r"^\s+def (test_[A-Za-z0-9_]+)\(", tf.read_text(encoding="utf-8"), re.M))
for r in rows:
    names = [x.strip() for x in r["EvidenceNames"].split(";") if x.strip()]
    for name in names:
        if name.startswith("（"):
            continue
        if name not in defined:
            fail(f"08 CSV {r['RequirementID']}: evidence test not found: {name}")
    if "..." in r["ActualResultSummary"] or "…" in r["ActualResultSummary"]:
        fail(f"08 CSV {r['RequirementID']}: ambiguous ellipsis in result/evidence summary")

# Real baseline hash manifest entries must be preserved exactly in TCI.
s = (Q / "05-tool-configuration-index-template.md").read_text(encoding="utf-8")
manifest = ROOT / "verification" / "redteam" / "retest-r4" / "engine-sha256.txt"
if manifest.is_file():
    mlines = [x for x in manifest.read_text(encoding="utf-8").splitlines() if x.strip()]
    if len(mlines) != 59:
        fail(f"R4 manifest expected 59 entries, got {len(mlines)}")
    for line in mlines:
        digest, path = line.strip().split("  ", 1)
        norm = path[2:] if path.startswith("./") else path
        if digest not in s or f"`{norm}`" not in s:
            fail(f"05 TCI: R4 manifest hash/path missing: {norm}")
        disk = ROOT / "engine" / norm
        if disk.exists() and hashlib.sha256(disk.read_bytes()).hexdigest() != digest:
            fail(f"current engine differs from final R4 manifest: {norm}")
else:
    fail("final R4 manifest not found for TCI hash cross-check")

# Counts quoted in prose must match CSV working inventory (still NOT qualification pass counts).
counts = Counter(r["CurrentStatus"] for r in rows)
if rows and len(rows) != 44:
    fail(f"unexpected requirement count {len(rows)} (prose states 44)")
for label, n in counts.items():
    if f"{n}" not in (Q / "04-tool-accomplishment-summary-template.md").read_text(encoding="utf-8"):
        fail(f"04 TAS draft counters may be stale for {label}={n}")
for txt in [f for f in md_files if f.relative_to(Q).as_posix() not in {"scripts/check_qualification_package.py"}]:
    t = txt.read_text(encoding="utf-8")
    for stale in ("OK 133", "redteam 133", "FINDING 8", "FINDING-AVOIDED 1"):
        if stale in t:
            fail(f"{txt.relative_to(Q)}: stale redteam count {stale!r}")

# Simple red-flag exact wording check (not semantic approval of negated sentences).
for f in md_files:
    t = f.read_text(encoding="utf-8")
    for claim in ("本工具已通过 DO-330 鉴定", "本工具已获得 TQL-", "已符合 DO-330 的证明", "本文件已获批准"):
        if claim in t:
            fail(f"{f.relative_to(Q)}: appears to contain an unsupported positive claim {claim!r}")

if errors:
    print("QUALIFICATION PACKAGE CHECK: FAIL")
    for e in errors:
        print(" -", e)
    sys.exit(1)
print(f"QUALIFICATION PACKAGE CHECK: OK (structural only; NOT qualification/approval)")
print(f"Markdown documents checked: {len(md_files)}; CSV requirements: {len(rows)}; unique IDs: {len(set(ids))}")
print("Working status inventory (draft ledger, NOT pass rate): " + ", ".join(f"{k}={counts[k]}" for k in sorted(counts)))
print("Final R4 closed defects = development-candidate evidence only; NOT a qualification approval or TQL.")
