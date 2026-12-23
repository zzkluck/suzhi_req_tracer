"""Static scanner for reviewed-intent ``@verifies`` annotations on GoogleTest macros.

Only Doxygen-style documentation comments (``///``, ``//!``, ``/** ... */``,
``/*! ... */``) that immediately precede a ``TEST`` / ``TEST_F`` / ``TEST_P``
macro head (separated only by whitespace) are attached.  The C/C++ lexer from
:mod:`traceweave_engine.cscan` masks comments and string/character/raw-string
literals first, so ``@verifies`` inside a string or a regular ``//`` comment is
never mistaken for an annotation.

Supported value syntax (one command, one identifier)::

    /// @verifies SSY-LLR-003
    /// \\verifies SSY-LLR-003 (normal range note)

Comma/space separated multi-ID values, empty values and extra tokens are
reported as ``TW-GTEST-VERIFIES-MALFORMED`` (error) and never split-guessed.
``TYPED_TEST`` / ``TYPED_TEST_P`` and arbitrary macro-generating code are NOT
supported.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ..config import EXCLUDED_DIRS, is_excluded_dir, relative_posix
from ..errors import ConfigError
from ..cscan import Comment, CommentGroup, _content_lines, lex_c
from .common import is_int, issue, sha256_hex

SCANNER_NAME = "traceweave_engine.gtest.scan"
SCANNER_VERSION = "1.0.0"
SCANNER_ID = f"{SCANNER_NAME}/{SCANNER_VERSION}"
MAPPING_STATUS = "candidate-unapproved"

MAX_SOURCE_BYTES = 8 * 1024 * 1024
GTEST_SOURCE_SUFFIXES = (".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx")
REGISTRATIONS = ("TEST", "TEST_F", "TEST_P")

_TAG_RE = re.compile(r"^\s*(@|\\)verifies(?=$|\s)(.*)$")
_ID_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)(?:\s+\([^()\r\n]*\))?$")


def template_key(repo_key: str, rel_path: str, suite: str, name: str) -> str:
    """Deterministic platform-surrogate identity for one source template.

    @satisfies TW-LLR-163

    The material is the same as the research prototype (``tw.gtest-template/1``)
    so keys are stable across products; callers must NOT present ``twtc_*`` as an
    authority-issued verification case id.
    """
    material = "\x00".join(["tw.gtest-template/1", repo_key, rel_path, suite, name]).encode("utf-8")
    return "twtc_" + sha256_hex(material)[:24]


def _doc_groups(comments: Sequence[Comment]) -> List[CommentGroup]:
    """Collect only documentation comments; contiguous doc line comments merge.

    @satisfies TW-LLR-162
    """
    groups: List[CommentGroup] = []
    for comment in comments:
        if not comment.doc:
            continue
        if (
            comment.kind == "line"
            and groups
            and groups[-1].kind == "line"
            and groups[-1].end_line + 1 == comment.start_line
        ):
            groups[-1].comments.append(comment)
        else:
            groups.append(CommentGroup(comment.kind, True, [comment]))
    return groups


def _find_macros(lexed: Any) -> List[Dict[str, Any]]:
    """Token-level detection of ``TEST|TEST_F|TEST_P (Suite, Name) {`` macro heads.

    @satisfies TW-LLR-162
    """
    tokens = lexed.tokens
    found: List[Dict[str, Any]] = []
    total = len(tokens)
    for index in range(total - 6):
        tok = tokens[index]
        if tok.kind != "ident" or tok.text not in REGISTRATIONS:
            continue
        if not (
            tokens[index + 1].kind == "punct"
            and tokens[index + 1].text == "("
            and tokens[index + 2].kind == "ident"
            and tokens[index + 3].kind == "punct"
            and tokens[index + 3].text == ","
            and tokens[index + 4].kind == "ident"
            and tokens[index + 5].kind == "punct"
            and tokens[index + 5].text == ")"
            and tokens[index + 6].kind == "punct"
            and tokens[index + 6].text == "{"
        ):
            continue
        found.append(
            {
                "registration": tok.text,
                "suite": tokens[index + 2].text,
                "name": tokens[index + 4].text,
                "start": tok.start,
                "start_line": tok.line,
            }
        )
    return found


def _parse_doc_tags(group: CommentGroup, rel_path: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Parse verification tags from one doc comment group; malformed values never form relations.

    @satisfies TW-LLR-162
    """
    tags: List[Dict[str, Any]] = []
    issues: List[Dict[str, Any]] = []
    for line_no, content in _content_lines(group):
        match = _TAG_RE.match(content)
        if not match:
            continue
        spelling = match.group(1) + "verifies"  # "@verifies" or "\\verifies"
        value = match.group(2).strip()
        raw = f"{spelling} {value}".rstrip()
        id_match = _ID_RE.match(value)
        if not id_match:
            issues.append(
                issue(
                    "TW-GTEST-VERIFIES-MALFORMED",
                    "error",
                    "verification annotation must be '<@verifies|\\verifies> <single id> [ (note)]'; no relation formed",
                    file=rel_path,
                    line=line_no,
                    raw=raw,
                )
            )
            continue
        tags.append(
            {
                "requirementId": id_match.group(1),
                "line": line_no,
                "raw": raw,
                "tag": spelling,
            }
        )
    return tags, issues


def scan_source_text(
    text: str, rel_path: str, repo_key: str, source_sha256_hex: str
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Scan one decoded, LF-normalised source file.

    @satisfies TW-LLR-162
    @satisfies TW-LLR-163
    @satisfies TW-LLR-169

    Returns ``(templates, issues)``; never raises on malformed C/C++ text.
    """
    lexed = lex_c(text)
    groups = _doc_groups(lexed.comments)
    parsed: List[Tuple[CommentGroup, List[Dict[str, Any]]]] = []
    issues: List[Dict[str, Any]] = []
    for group in groups:
        tags, own = _parse_doc_tags(group, rel_path)
        issues.extend(own)
        parsed.append((group, tags))

    used: set = set()
    templates: List[Dict[str, Any]] = []
    for macro in _find_macros(lexed):
        start = macro["start"]
        candidates = [
            (idx, group)
            for idx, (group, _tags) in enumerate(parsed)
            if idx not in used and group.end <= start and text[group.end:start].strip() == ""
        ]
        tags: List[Dict[str, Any]] = []
        if candidates:
            idx, group = max(candidates, key=lambda pair: pair[1].end)
            used.add(idx)
            tags = parsed[idx][1]
        seen: Dict[str, Dict[str, Any]] = {}
        verifies: List[Dict[str, Any]] = []
        for tag in tags:
            rid = tag["requirementId"]
            if rid in seen:
                issues.append(
                    issue(
                        "TW-GTEST-VERIFIES-DUPLICATE",
                        "warning",
                        "the same @verifies id is repeated on one test template; raw annotation kept, one relation formed",
                        file=rel_path,
                        line=tag["line"],
                        requirementId=rid,
                        testLine=macro["start_line"],
                    )
                )
                continue
            seen[rid] = tag
            verifies.append(
                {
                    "requirementId": rid,
                    "raw": tag["raw"],
                    "line": tag["line"],
                    "tag": tag["tag"],
                    "reviewStatus": "candidate",
                    "source": "sourceAnnotation",
                    "verificationCaseRefs": [],
                }
            )
        suite, name, registration = macro["suite"], macro["name"], macro["registration"]
        templates.append(
            {
                "templateKey": template_key(repo_key, rel_path, suite, name),
                "registration": registration,
                "suite": suite,
                "name": name,
                "gtestName": None if registration == "TEST_P" else f"{suite}.{name}",
                "parameterized": registration == "TEST_P",
                "kind": "unspecified",
                "file": rel_path,
                "line": macro["start_line"],
                "sourceSha256": "sha256:" + source_sha256_hex,
                "scanner": SCANNER_ID,
                "mappingStatus": MAPPING_STATUS,
                "verifies": verifies,
                "requirementIds": list(seen.keys()),
            }
        )

    for idx, (_group, tags) in enumerate(parsed):
        if idx in used:
            continue
        for tag in tags:
            issues.append(
                issue(
                    "TW-GTEST-VERIFIES-UNATTACHED",
                    "warning",
                    "@verifies found in a doc comment that is not immediately followed by a recognised TEST/TEST_F/TEST_P macro; no relation formed",
                    file=rel_path,
                    line=tag["line"],
                    requirementId=tag["requirementId"],
                )
            )

    templates.sort(key=lambda item: (item["file"], item["line"], item["suite"], item["name"], item["templateKey"]))
    return templates, issues


def duplicate_template_issues(templates: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Same ``Suite.Name`` declared more than once among non-parameterised templates.

    @satisfies TW-LLR-162
    """
    counts: Dict[str, int] = {}
    for template in templates:
        if template.get("registration") in ("TEST", "TEST_F"):
            name = template.get("gtestName")
            if isinstance(name, str):
                counts[name] = counts.get(name, 0) + 1
    out: List[Dict[str, Any]] = []
    for template in templates:
        name = template.get("gtestName")
        if template.get("registration") in ("TEST", "TEST_F") and isinstance(name, str) and counts.get(name, 0) > 1:
            out.append(
                issue(
                    "TW-GTEST-DUPLICATE-TEMPLATE",
                    "error",
                    "the same non-parameterised test template name occurs more than once in the scan; instances cannot be matched uniquely by name",
                    gtestName=name,
                    file=template.get("file"),
                    line=template.get("line"),
                )
            )
    return out


def _resolve_source_dirs(workspace: Path, test_source_dirs: Optional[Sequence[str]]) -> List[Tuple[str, Path]]:
    """Resolve and validate ``--test-source-dir`` roots inside the workspace.

    @satisfies TW-LLR-162
    """
    requested = list(test_source_dirs) if test_source_dirs else ["."]
    resolved: List[Tuple[str, Path]] = []
    seen = set()
    for raw in requested:
        if not isinstance(raw, str) or not raw.strip():
            raise ConfigError("--test-source-dir must be a non-empty workspace-relative directory")
        value = raw.replace("\\", "/")
        if value in (".", "./"):
            value = "."
        elif value.startswith("./"):
            value = value[2:]
        if value != "." and not all(part not in ("", ".", "..") for part in value.split("/")):
            raise ConfigError(f"--test-source-dir must be a relative path inside the workspace, got {raw!r}")
        if value.startswith("/") or "\\" in raw:
            raise ConfigError(f"--test-source-dir must be a relative path inside the workspace, got {raw!r}")
        target = (workspace / value).resolve()
        if target != workspace and workspace not in target.parents:
            raise ConfigError(f"--test-source-dir escapes the workspace: {raw!r}")
        if not target.exists():
            raise ConfigError(f"test source directory does not exist: {raw}")
        if not target.is_dir():
            raise ConfigError(f"test source directory is not a directory: {raw}")
        key = str(target)
        if key in seen:
            continue
        seen.add(key)
        resolved.append((value, target))
    return resolved


def scan_workspace_sources(
    workspace: Path | str,
    repo_key: str,
    test_source_dirs: Optional[Sequence[str]] = None,
    *,
    excluded_dirs: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Scan GTest test sources under ``workspace`` (read-only, no symlink following).

    @satisfies TW-LLR-162
    @satisfies TW-LLR-163

    Returns ``{"templates": [...], "sourceFiles": [...], "issues": [...],
    "sourceRoots": [...]}`` where every path is workspace-relative POSIX.
    """
    if not isinstance(repo_key, str) or not repo_key.strip():
        raise ConfigError("repo key must be a non-empty string")
    workspace_path = Path(workspace).resolve()
    if not workspace_path.is_dir():
        raise ConfigError(f"workspace is not a directory: {workspace}")
    excluded = frozenset(EXCLUDED_DIRS) | frozenset(excluded_dirs or ())
    roots = _resolve_source_dirs(workspace_path, test_source_dirs)
    source_files: List[Dict[str, Any]] = []
    templates: List[Dict[str, Any]] = []
    issues: List[Dict[str, Any]] = []
    seen_files: set = set()
    for _requested, root in roots:
        for current, dir_names, file_names in os.walk(str(root), topdown=True, followlinks=False):
            current_path = Path(current)
            dir_names[:] = sorted(
                name for name in dir_names
                if not is_excluded_dir(name, excluded) and not os.path.islink(os.path.join(current, name))
            )
            for name in sorted(file_names):
                path = current_path / name
                if path.suffix.lower() not in GTEST_SOURCE_SUFFIXES:
                    continue
                if path.is_symlink() or not path.is_file():
                    continue
                rel = relative_posix(path, workspace_path)
                if rel in seen_files:
                    continue
                seen_files.add(rel)
                try:
                    raw = path.read_bytes()
                except OSError as exc:
                    issues.append(
                        issue(
                            "TW-GTEST-SOURCE-UNREADABLE",
                            "error",
                            f"cannot read test source file: {exc.__class__.__name__}",
                            file=rel,
                        )
                    )
                    continue
                digest = sha256_hex(raw)
                source_files.append({"file": rel, "sha256": digest, "bytes": len(raw)})
                if len(raw) > MAX_SOURCE_BYTES:
                    issues.append(
                        issue(
                            "TW-GTEST-SOURCE-TOO-LARGE",
                            "error",
                            f"test source file exceeds the scanner limit of {MAX_SOURCE_BYTES} bytes; not scanned",
                            file=rel,
                            bytes=len(raw),
                        )
                    )
                    continue
                try:
                    decoded = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    issues.append(
                        issue(
                            "TW-GTEST-SOURCE-ENCODING",
                            "error",
                            "test source file is not valid UTF-8; not scanned",
                            file=rel,
                        )
                    )
                    continue
                if "\x00" in decoded or "\ufffd" in decoded:
                    issues.append(
                        issue(
                            "TW-GTEST-SOURCE-ENCODING",
                            "error",
                            "test source file contains NUL or U+FFFD; not scanned",
                            file=rel,
                        )
                    )
                    continue
                normalized = decoded.replace("\r\n", "\n").replace("\r", "\n")
                found, own = scan_source_text(normalized, rel, repo_key, digest)
                templates.extend(found)
                issues.extend(own)
    templates.sort(key=lambda item: (item["file"], item["line"], item["suite"], item["name"], item["templateKey"]))
    source_files.sort(key=lambda item: item["file"])
    issues.extend(duplicate_template_issues(templates))
    return {
        "templates": templates,
        "sourceFiles": source_files,
        "issues": issues,
        "sourceRoots": [requested for requested, _target in roots],
    }
