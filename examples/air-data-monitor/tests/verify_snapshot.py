#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件
"""Self-check the synthetic ADM snapshot, expected-trace.json and C source tags.

Standard library only. The check is intentionally independent of the web UI:
it parses the BOM CSV with Python's csv module, scans every Doxygen block in
the production C sources for requirement tag values, attaches each tagged block
to the immediately following function definition, and compares the result with
expected-trace.json. Exit status is zero only when every assertion passes.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path


BANNER = "SYNTHETIC DEMO — NOT CERTIFIED AVIONICS SOFTWARE / 仅用于工具演示，非真实适航软件"
ROOT = Path(__file__).resolve().parents[1]
EXPECTED_PATH = ROOT / "expected-trace.json"
SNAPSHOT_PATH = ROOT / "requirements" / "LLR_Snapshot.doors.csv"

EXPECTED_HEADER = [
    "ID",
    "Title",
    "Text",
    "Module",
    "Module Version",
    "Absolute Number",
    "Object ID",
    "Status",
    "Modified",
]
EXPECTED_PREFIX = "SSY-LLR-"
TAG_RE = re.compile(r"[@\\]satisfies[ \t]+([^\r\n]+)")
BLOCK_RE = re.compile(r"/\*\*(.*?)\*/", re.DOTALL)
FUNCTION_START_RE = re.compile(
    r"\s*(?:[A-Za-z_][A-Za-z0-9_]*[\s*]+)+([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
ID_RE = re.compile(r"SSY-LLR-\d{3}")
TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def expect(condition: bool, message: str) -> None:
    if not condition:
        fail(message)


def load_snapshot() -> list[dict[str, str]]:
    raw = SNAPSHOT_PATH.read_bytes()
    expect(raw.startswith(b"\xef\xbb\xbf"), "snapshot must start with a UTF-8 BOM")
    expect(not raw.startswith(b"\xef\xbb\xbf\xef\xbb\xbf"), "snapshot has a duplicate BOM")
    with SNAPSHOT_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        rows = list(reader)
    expect(len(rows) == 13, f"CSV must contain one header plus 12 data rows, got {len(rows)} rows")
    expect(rows[0] == EXPECTED_HEADER, f"CSV header mismatch: {rows[0]!r}")
    expect(all(len(row) == len(EXPECTED_HEADER) for row in rows), "every CSV row must have 9 columns")
    records = [dict(zip(EXPECTED_HEADER, row)) for row in rows[1:]]
    return records


def scan_sources(expected: dict) -> tuple[list[dict], int, int, list[str]]:
    """Return one entry per tagged Doxygen block, raw tag-line count, tag-value count, files."""
    selected = []
    for root_name in expected["sourceRoots"]:
        directory = ROOT / root_name
        expect(directory.is_dir(), f"missing source root {root_name}")
        selected.extend(path for path in directory.rglob("*") if path.is_file() and path.suffix in {".c", ".h"})
    selected.sort(key=lambda path: path.relative_to(ROOT).as_posix())
    expect(bool(selected), "no production C sources found")

    blocks: list[dict] = []
    raw_tag_lines = 0
    for path in selected:
        text = path.read_text(encoding="utf-8")
        expect(BANNER in text[:800], f"{path.relative_to(ROOT)} lacks the synthetic banner at the top")
        for block_match in BLOCK_RE.finditer(text):
            block = block_match.group(1)
            tag_matches = list(TAG_RE.finditer(block))
            if not tag_matches:
                continue
            suffix = text[block_match.end():]
            function_match = FUNCTION_START_RE.match(suffix)
            expect(
                function_match is not None,
                f"tagged Doxygen block in {path.relative_to(ROOT)} is not immediately followed by a function definition",
            )
            function_name = function_match.group(1)
            ids: list[str] = []
            for tag_match in tag_matches:
                raw_value = tag_match.group(1).split("*/", 1)[0].strip()
                expect(bool(raw_value), f"empty tag value on {function_name}")
                for piece in raw_value.split(","):
                    tag_id = piece.strip()
                    expect(
                        ID_RE.fullmatch(tag_id) is not None,
                        f"malformed requirement ID {tag_id!r} on {function_name}",
                    )
                    ids.append(tag_id)
            raw_tag_lines += len(tag_matches)
            blocks.append(
                {
                    "file": path.relative_to(ROOT).as_posix(),
                    "function": function_name,
                    "ids": ids,
                    "raw_tag_line_count": len(tag_matches),
                }
            )
    total_values = sum(len(block["ids"]) for block in blocks)
    files = [path.relative_to(ROOT).as_posix() for path in selected]
    return blocks, raw_tag_lines, total_values, files


def main() -> int:
    expected = json.loads(EXPECTED_PATH.read_text(encoding="utf-8"))
    records = load_snapshot()

    # ---- snapshot shape and DOORS-style fields --------------------------------
    snapshot_ids = [record["ID"] for record in records]
    wanted_ids = [f"SSY-LLR-{index:03d}" for index in range(1, 13)]
    expect(snapshot_ids == wanted_ids, f"snapshot IDs are not 001..012 in order: {snapshot_ids}")
    object_ids = [record["Object ID"] for record in records]
    expect(all(value.isdigit() and value.isascii() for value in object_ids), "Object ID must be numeric strings")
    expect(len(set(object_ids)) == 12, "Object IDs must be unique")
    for index, record in enumerate(records):
        expect(record["Module"] == expected["module"]["name"], f"{record['ID']}: unexpected Module")
        expect(record["Module Version"] == expected["module"]["version"], f"{record['ID']}: unexpected Module Version")
        expect(record["Absolute Number"] == str(1021 + index), f"{record['ID']}: Absolute Number must start at 1021 and be consecutive")
        expect(record["Status"] == "Approved", f"{record['ID']}: Status must be Approved")
        expect(TIME_RE.fullmatch(record["Modified"]) is not None, f"{record['ID']}: Modified is not a fixed timestamp string")
        expect(len(record["Text"]) > 100, f"{record['ID']}: Text looks empty")
        expect("合成演示需求" in record["Text"] and "非真实适航软件需求" in record["Text"], f"{record['ID']}: row must be marked as synthetic demo text")
        expect(all(record[column] for column in EXPECTED_HEADER), f"{record['ID']}: empty CSV field")
    expect(
        [record["Title"] for record in records] == [item["title"] for item in expected["requirements"]],
        "CSV titles and expected-trace.json titles differ",
    )
    expect(
        [record["ID"] for record in records] == [item["id"] for item in expected["requirements"]],
        "CSV requirement order and expected-trace.json order differ",
    )

    # ---- scan tagged Doxygen blocks in production C sources --------------------
    blocks, raw_tag_lines, total_values, files = scan_sources(expected)
    snapshot_id_set = set(snapshot_ids)
    hits: list[tuple[str, str, str]] = []  # (ID, function, file)
    actual_by_function: dict[str, dict] = defaultdict(lambda: {"file": "", "ids": []})
    for block in blocks:
        entry = actual_by_function[block["function"]]
        if entry["file"]:
            expect(entry["file"] == block["file"], f"tagged function {block['function']} appears in two files")
        else:
            entry["file"] = block["file"]
        for tag_id in block["ids"]:
            hits.append((tag_id, block["function"], block["file"]))
            entry["ids"].append(tag_id)

    valid_hits = [hit for hit in hits if hit[0] in snapshot_id_set]
    orphan_hits = [hit for hit in hits if hit[0] not in snapshot_id_set]
    covered_ids = {hit[0] for hit in valid_hits}
    gap_ids = [req_id for req_id in snapshot_ids if req_id not in covered_ids]

    valid_by_requirement: dict[str, list[str]] = defaultdict(list)
    for tag_id, function, _ in valid_hits:
        valid_by_requirement[tag_id].append(function)

    # Every requirement's expected locations must match the actual anchors exactly.
    for item in expected["requirements"]:
        req_id = item["id"]
        actual_functions = sorted(valid_by_requirement.get(req_id, []))
        listed_functions = sorted(location["function"] for location in item["locations"])
        expect(actual_functions == listed_functions, f"{req_id}: source anchors {actual_functions} != expected {listed_functions}")
        expect(len(item["locations"]) == item["validLocations"], f"{req_id}: validLocations does not equal locations length")
        if item["covered"]:
            expect(req_id in covered_ids and item["status"] == "covered", f"{req_id}: expected covered but not found in source")
        else:
            expect(req_id in gap_ids and item["status"] == "gap", f"{req_id}: expected gap but found a valid anchor")
        for location in item["locations"]:
            expect(
                actual_by_function[location["function"]]["file"] == location["file"],
                f"{req_id}: file for {location['function']} differs from expected-trace.json",
            )

    # Every tagged function in expected annotatedFunctions must match actual IDs
    # (including the orphan) and there must be no unlisted tagged function.
    listed_symbols = {entry["symbol"] for entry in expected["annotatedFunctions"]}
    expect(set(actual_by_function) == listed_symbols, f"tagged function set differs: actual={sorted(actual_by_function)} expected={sorted(listed_symbols)}")
    for entry in expected["annotatedFunctions"]:
        actual = actual_by_function[entry["symbol"]]
        actual_valid = [tag_id for tag_id in actual["ids"] if tag_id in snapshot_id_set]
        actual_orphan = [tag_id for tag_id in actual["ids"] if tag_id not in snapshot_id_set]
        expect(actual["file"] == entry["file"], f"{entry['symbol']}: file mismatch")
        expect(actual_valid == entry["validIds"], f"{entry['symbol']}: valid IDs {actual_valid} != expected {entry['validIds']}")
        expect(len(actual_valid) == entry["validCount"], f"{entry['symbol']}: validCount mismatch")
        expect(actual_orphan == entry["orphanIds"], f"{entry['symbol']}: orphan IDs {actual_orphan} != expected {entry['orphanIds']}")
        expect(len(actual_orphan) == entry["orphanCount"], f"{entry['symbol']}: orphanCount mismatch")

    # The orphan is deliberate: only this one function/ID pair may be unresolved.
    actual_orphans = []
    for entry in expected["annotatedFunctions"]:
        for orphan_id in entry["orphanIds"]:
            actual_orphans.append(
                {
                    "id": orphan_id,
                    "function": entry["symbol"],
                    "file": entry["file"],
                    "locationCount": entry["orphanCount"],
                }
            )
    declared_orphans = [
        {key: entry[key] for key in ("id", "function", "file", "locationCount")}
        for entry in expected["orphanReferences"]
    ]
    expect(actual_orphans == declared_orphans, "orphanReferences differ from actual orphan IDs grouped by function")
    expect(all(entry["id"] not in snapshot_id_set for entry in actual_orphans), "an orphan reference ID unexpectedly exists in the snapshot")
    expect(len(actual_orphans) == 1 and actual_orphans[0]["id"] == "SSY-LLR-099", "the demo must have exactly one orphan reference to SSY-LLR-099")

    # Raw occurrences: a comma-separated line is one tag line but contributes
    # one value per ID. The demo also has two independent tag lines in one block.
    expect(raw_tag_lines == 14, f"expected 14 raw tag lines, found {raw_tag_lines}")
    expect(total_values == 15, f"expected 15 tag ID values, found {total_values}")
    comma_line_functions = []
    multi_tag_block_functions = []
    for block in blocks:
        if block["raw_tag_line_count"] > 1:
            multi_tag_block_functions.append(block["function"])
        if block["raw_tag_line_count"] == 1 and len(block["ids"]) > 1:
            comma_line_functions.append(block["function"])
    expect(comma_line_functions == ["adm_alert_update"], f"comma-separated multi-ID tag line should be on adm_alert_update only, got {comma_line_functions}")
    expect(multi_tag_block_functions == ["adm_altitude_step"], f"two independent tag lines in one block should be on adm_altitude_step only, got {multi_tag_block_functions}")
    update_block = next(block for block in blocks if block["function"] == "adm_alert_update")
    expect(update_block["ids"] == ["SSY-LLR-005", "SSY-LLR-011"], "adm_alert_update comma-separated tag IDs must be 005 then 011")

    # Actual orphan token occurrences in production sources must be exactly one.
    token_text = "\n".join((ROOT / name).read_text(encoding="utf-8") for name in files)
    expect(token_text.count("SSY-LLR-099") == 1, "SSY-LLR-099 must occur exactly once in the production sources (inside the orphan tag)")

    # ---- summary arithmetic -----------------------------------------------------
    computed = {
        "requirements": len(snapshot_ids),
        "covered": len(covered_ids),
        "gaps": len(gap_ids),
        "validLocations": len(valid_hits),
        "orphanReferences": len(orphan_hits),
        "totalAnnotations": len(hits),
        "coveragePct": round(len(covered_ids) * 100.0 / len(snapshot_ids), 1),
    }
    expect(computed == expected["summary"], f"summary mismatch: computed={computed} expected={expected['summary']}")
    expect(computed == {"requirements": 12, "covered": 10, "gaps": 2, "validLocations": 14, "orphanReferences": 1, "totalAnnotations": 15, "coveragePct": 83.3}, "the agreed 12/10/2/14/1/15/83.3 contract changed")
    expect(gap_ids == expected["gaps"], f"gap IDs mismatch: actual={gap_ids} expected={expected['gaps']}")
    expect(computed["validLocations"] + computed["orphanReferences"] == computed["totalAnnotations"], "valid + orphan must equal totalAnnotations")
    expect(computed["covered"] + computed["gaps"] == computed["requirements"], "covered + gaps must equal requirements")
    expect(expected["project"]["name"] in (ROOT / "README.md").read_text(encoding="utf-8"), "README must mention the final project name")

    print(f"ADM synthetic demo trace verification — {expected['project']['name']} @ {expected['project']['baseline']}")
    print(f"Snapshot : {SNAPSHOT_PATH.relative_to(ROOT)} | UTF-8 BOM + exact 9-column header | 12 LLR rows read back with Python csv")
    print(f"Sources  : {len(files)} production files scanned | {len(blocks)} tagged Doxygen blocks attached to functions")
    print(f"Counts   : requirements={computed['requirements']} covered={computed['covered']} gaps={computed['gaps']} validLocations={computed['validLocations']} orphanReferences={computed['orphanReferences']} totalAnnotations={computed['totalAnnotations']} coveragePct={computed['coveragePct']}")
    print(f"Tag lines: {raw_tag_lines} raw tag lines carry {total_values} tag ID values = {len(valid_hits)} valid + {len(orphan_hits)} orphan")
    print(f"Gaps     : {', '.join(gap_ids)}")
    print(f"Orphans  : {actual_orphans[0]['id']} -> {actual_orphans[0]['function']} ({actual_orphans[0]['file']})")
    print("PASS: snapshot fields, titles, function mappings and summary agree with the actual source annotations.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
