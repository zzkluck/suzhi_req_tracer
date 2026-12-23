"""Parser for ``--gtest_list_tests`` output and the template-matching heuristic."""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional

from .common import issue

MAX_REGISTRY_BYTES = 4 * 1024 * 1024
_SUITE_RE = re.compile(r"^(\S+)\.\s*$")
_VALUE_PARAM_RE = re.compile(r"GetParam\(\)\s*=\s*(.*)$")


def parse_gtest_list_tests(text: str) -> Dict[str, Any]:
    """Parse stdout of ``<binary> --gtest_list_tests`` (never executed by this engine).

    @satisfies TW-LLR-163

    Returns ``{"entries": [{fullName, suite, name, listComment, valueParam}], "issues": [...]}``.
    Unparsed lines are surfaced as warnings; a test line without a suite or an
    empty test name is an error because the expected set would be wrong.
    """
    entries: List[Dict[str, Any]] = []
    issues: List[Dict[str, Any]] = []
    current: Optional[str] = None
    for line_no, line in enumerate(text.splitlines(), start=1):
        if not line.strip() or line.startswith("Running main()"):
            continue
        if not line[0].isspace():
            match = _SUITE_RE.match(line)
            if match:
                current = match.group(1)
            else:
                issues.append(
                    issue(
                        "TW-GTEST-LIST-UNPARSED-LINE",
                        "warning",
                        "unrecognised --gtest_list_tests line ignored",
                        line=line_no,
                    )
                )
                current = None
            continue
        if current is None:
            issues.append(
                issue(
                    "TW-GTEST-LIST-ORPHAN-TEST-LINE",
                    "error",
                    "--gtest_list_tests test line has no preceding suite; registry cannot be used",
                    line=line_no,
                )
            )
            continue
        stripped = line.strip()
        name, sep, comment = stripped.partition("  #")
        name = name.strip()
        if not name:
            issues.append(
                issue("TW-GTEST-LIST-EMPTY-NAME", "error", "--gtest_list_tests test name is empty", line=line_no)
            )
            continue
        list_comment = comment.strip() if sep else None
        value_param = None
        if list_comment:
            value_match = _VALUE_PARAM_RE.search(list_comment)
            if value_match:
                value_param = value_match.group(1).strip()
        entries.append(
            {
                "fullName": f"{current}.{name}",
                "suite": current,
                "name": name,
                "listComment": list_comment,
                "valueParam": value_param,
            }
        )
    seen: Dict[str, int] = {}
    for entry in entries:
        seen[entry["fullName"]] = seen.get(entry["fullName"], 0) + 1
    for full_name in sorted(seen):
        if seen[full_name] > 1:
            issues.append(
                issue(
                    "TW-TEST-REGISTRY-DUPLICATE",
                    "error",
                    "duplicate fullName in the registered-test inventory; expected set is ambiguous",
                    test=full_name,
                    occurrences=seen[full_name],
                )
            )
    return {"entries": entries, "issues": issues}


def match_template_to_registered(full_name: str, templates: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Map one runtime GTest name to candidate source templates (heuristic subset).

    @satisfies TW-LLR-163
    @satisfies TW-LLR-166

    * ``TEST`` / ``TEST_F``: exact ``Suite.Name``.
    * ``TEST_P``: runtime suite is ``<Instantiation>/<Suite>`` and runtime test
      name is ``<Test>/<ParamName>``; only those generated affixes are stripped.
      Custom instantiations / multiple instantiation prefixes remain ambiguous
      and are reported by the caller rather than guessed.
    """
    templates = list(templates)
    matches = [t for t in templates if t.get("registration") != "TEST_P" and t.get("gtestName") == full_name]
    if matches:
        return matches
    if "." not in full_name:
        return []
    suite, name = full_name.split(".", 1)
    if "/" not in name or "/" not in suite:
        return []
    base_suite = suite.rsplit("/", 1)[-1]
    base_test = name.split("/", 1)[0]
    return [
        t
        for t in templates
        if t.get("registration") == "TEST_P" and t.get("suite") == base_suite and t.get("name") == base_test
    ]
