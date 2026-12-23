"""Build the deterministic ``traceweave/v1`` model from a workspace.

Workspace scanning is read-only and offline:

* every ``*.doors.csv`` anywhere under the workspace (outside excluded dirs) is
  a DOORS snapshot; the snapshot is authoritative for requirement IDs and is
  never modified;
* every ``requirements/**/*.md`` is an optional local Markdown adapter;
* every file with a configured code suffix is scanned for annotations:
  C/C++ through the original lexer, Python through ``ast`` docstrings and
  JavaScript/TypeScript through a comment-aware lexer.  Implementation
  anchors come from ``@satisfies``; ``@verifies`` in recognised test code
  produces optional static verification links and never enters
  ``codeLocations`` or coverage;
* an optional normalized verification run (``verification_run=``) is joined
  with the static links into the optional top-level ``verification`` block.

Sources, requirements, code locations and issues are emitted in a stable order
that depends only on workspace content and the configuration -- never on
filesystem enumeration order.  Only ``generatedAt`` reflects wall-clock time.
"""

from __future__ import annotations

import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from . import SCHEMA_VERSION, TOOL_NAME, __version__
from .config import EngineConfig, is_excluded_dir, relative_posix
from .cscan import (
    Declaration,
    extract_annotations,
    group_comments,
    in_function_body,
    lex_c,
    next_code_token,
    parse_declaration,
)
from .errors import ConfigError
from .models import IssueDraft, Requirement, coverage_percentage
from .polyglot import extract_model_annotations, language_family, scan_model_annotations
from .requirements import parse_doors_csv, parse_markdown_requirements, sha256_bytes
from .verification import build_verification

_ID_PATTERN_CACHE: Dict[str, re.Pattern[str]] = {}


def utc_now() -> str:
    """Current UTC timestamp in the contract's ISO-8601 ``...Z`` form (second resolution)."""
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_binary_bytes(raw: bytes) -> bool:
    """Whole-payload binary sniff: any NUL byte, or many non-text control bytes overall.

    The complete byte string is inspected.  Looking only at a leading sample
    would let a NUL/control suffix slip through into the model and codeContents.

    @satisfies TW-LLR-151
    """
    if not raw:
        return False
    if b"\x00" in raw:
        return True
    control = sum(1 for byte in raw if byte < 9 or byte in (11, 12) or 14 <= byte < 32 or byte == 127)
    return control / len(raw) > 0.30


def _walk_workspace(workspace: Path, config: EngineConfig) -> Tuple[List[str], List[str], List[str]]:
    """Return sorted relative POSIX paths for DOORS snapshots, Markdown docs, code files.

    Symlinked directories and file symlinks are never followed or listed.

    @satisfies TW-LLR-151
    """
    excluded = config.excluded_dirs
    doors: List[str] = []
    markdown: List[str] = []
    code: List[str] = []
    suffix_map = {ext.lower(): lang for ext, lang in config.code_extensions.items()}
    for current, dir_names, file_names in os.walk(str(workspace), topdown=True, followlinks=False):
        current_path = Path(current)
        # Prune in place, deterministically.  Symlinked directories are not followed.
        dir_names[:] = sorted(
            name
            for name in dir_names
            if not is_excluded_dir(name, excluded) and not os.path.islink(os.path.join(current, name))
        )
        for name in sorted(file_names):
            file_path = os.path.join(current, name)
            # Never follow a file symlink, even to a target inside the workspace:
            # read only regular files physically present in the scanned tree.
            if os.path.islink(file_path):
                continue
            full = current_path / name
            rel = relative_posix(full, workspace)
            lower = name.lower()
            if lower.endswith(".doors.csv"):
                doors.append(rel)
            elif lower.endswith(".md") and rel.startswith("requirements/"):
                markdown.append(rel)
            else:
                suffix = os.path.splitext(lower)[1]
                if suffix in suffix_map:
                    code.append(rel)
    return sorted(doors), sorted(markdown), sorted(code)


def _draft(
    severity: str,
    code: str,
    message: str,
    *,
    file: Optional[str] = None,
    line: Optional[int] = None,
    requirement_id: Optional[str] = None,
    origin: int = 0,
) -> IssueDraft:
    return IssueDraft(
        severity=severity,
        code=code,
        message=message,
        file=file,
        line=line,
        requirement_id=requirement_id,
        origin=origin,
    )


def _finalize_issues(drafts: Sequence[IssueDraft]) -> List[Dict[str, Any]]:
    """Sort, number (``ISSUE-NNNN``) and project issue drafts to the seven-key shape.

    @satisfies TW-LLR-154
    """
    ordered = sorted(
        enumerate(drafts),
        key=lambda pair: (
            pair[1].file or "",
            pair[1].line if pair[1].line is not None else 0,
            pair[1].origin,
            pair[0],
        ),
    )
    result: List[Dict[str, Any]] = []
    for index, (_sequence, draft) in enumerate(ordered, start=1):
        result.append(
            {
                "id": f"ISSUE-{index:04d}",
                "severity": draft.severity,
                "code": draft.code,
                "message": draft.message,
                "file": draft.file,
                "line": draft.line,
                "requirementId": draft.requirement_id,
            }
        )
    return result


def _read_bytes(path: Path, rel: str, drafts: List[IssueDraft], origin: int) -> Optional[bytes]:
    """Read one regular, non-symlink file without ever blocking on a FIFO or following links.

    @satisfies TW-LLR-151
    """
    fd = -1
    try:
        # O_NONBLOCK is essential: opening a FIFO O_RDONLY without a writer
        # would block before fstat can reject it as non-regular.  O_NOFOLLOW
        # refuses symlinks; O_CLOEXEC avoids leaking the descriptor to children.
        flags = (
            os.O_RDONLY
            | getattr(os, "O_BINARY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_CLOEXEC", 0)
        )
        fd = os.open(os.fspath(path), flags)
        mode = os.fstat(fd).st_mode
        if not stat.S_ISREG(mode):
            os.close(fd)
            fd = -1
            draft = _draft(
                "error", "FILE_READ_ERROR", f"Could not read {rel}: not a regular file; skipped", file=rel, origin=origin
            )
            drafts.append(draft)
            return None
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            return handle.read()
    except OSError as exc:
        drafts.append(
            _draft(
                "error",
                "FILE_READ_ERROR",
                f"Could not read {rel}: {exc.strerror or exc}; file skipped",
                file=rel,
                origin=origin,
            )
        )
        return None
    finally:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass


def _scan_verification_workspace(
    verification_root: Path,
    config: EngineConfig,
    pattern: "re.Pattern[str]",
    known_ids: Set[str],
    already_scanned: Set[str],
    drafts: List[IssueDraft],
    links: List[Dict[str, Any]],
    file_entries: List[Dict[str, Any]],
) -> bool:
    """Scan an extra source tree for ``@verifies`` links only.

    Used when ingestion stages only production files in its build workspace
    while the full source snapshot is available separately.  Files already
    scanned in the main workspace (same repo-relative path) are skipped so no
    link or issue is emitted twice.  Files scanned here are recorded only in
    ``sources.verificationFiles``; they never enter ``sources.codeFiles``,
    ``codeContents``, ``codeLocations``, gaps or coverage.  ``@satisfies``
    annotations in this extra tree are ignored.
    """
    _doors, _markdown, extra_files = _walk_workspace(verification_root, config)
    language_by_suffix = {ext.lower(): lang for ext, lang in config.code_extensions.items()}
    saw_verifies = False
    for rel in extra_files:
        if rel in already_scanned:
            continue
        language = language_by_suffix.get(os.path.splitext(rel.lower())[1], "c")
        if language_family(language) == "c":
            continue
        raw = _read_bytes(verification_root / rel, rel, drafts, 70)
        if raw is None:
            continue
        if is_binary_bytes(raw):
            continue
        try:
            decoded = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            drafts.append(
                _draft(
                    "error",
                    "INPUT_DECODE_ERROR",
                    f"Source file {rel} is not valid UTF-8: {exc}; file skipped",
                    file=rel,
                    origin=70,
                )
            )
            continue
        file_entries.append({"file": rel, "sha256": sha256_bytes(raw), "language": language})
        normalized = decoded.replace("\r\n", "\n").replace("\r", "\n")
        result = scan_model_annotations(language, rel, normalized, pattern)
        for start_line in result.unterminated_comments:
            drafts.append(
                _draft(
                    "warning",
                    "UNTERMINATED_COMMENT",
                    f"Block comment starting at {rel}:{start_line} is not closed before end of file",
                    file=rel,
                    line=start_line,
                    origin=72,
                )
            )
        for syntax in result.syntax_errors:
            syntax_line = syntax.get("line")
            drafts.append(
                _draft(
                    "error",
                    "PYTHON_SYNTAX_ERROR" if language_family(language) == "python" else "SOURCE_SYNTAX_ERROR",
                    (
                        f"Source file {rel} could not be parsed at line {syntax_line}: "
                        f"{syntax.get('message')}; annotations in this file were not scanned"
                    ),
                    file=rel,
                    line=syntax_line if isinstance(syntax_line, int) else None,
                    origin=72,
                )
            )
        for issue in result.issues:
            drafts.append(
                _draft(
                    issue.severity,
                    issue.code,
                    issue.message,
                    file=rel,
                    line=issue.line,
                    requirement_id=issue.requirement_id,
                    origin=75,
                )
            )
        for hit in result.verifies:
            if hit.requirement_id not in known_ids:
                drafts.append(
                    _draft(
                        "warning",
                        "ORPHAN_VERIFICATION",
                        (
                            f"Verification annotation {hit.evidence!r} at {rel}:{hit.tag_line} on test "
                            f"{hit.test_id!r} refers to requirement {hit.requirement_id} which is not defined "
                            "by any imported requirement snapshot or Markdown document; link ignored"
                        ),
                        file=rel,
                        line=hit.tag_line,
                        requirement_id=hit.requirement_id,
                        origin=76,
                    )
                )
                continue
            links.append(
                {
                    "requirementId": hit.requirement_id,
                    "file": rel,
                    "symbol": hit.symbol,
                    "signature": hit.signature,
                    "anchorLine": hit.anchor_line,
                    "tagLine": hit.tag_line,
                    "testId": hit.test_id,
                    "tag": hit.tag,
                }
            )
        if result.saw_verifies:
            saw_verifies = True
    return saw_verifies


def build_model(
    workspace: Path | str,
    config: Optional[EngineConfig] = None,
    *,
    generated_at: Optional[str] = None,
    demo: bool = False,
    verification_run: Optional[Mapping[str, Any]] = None,
    verification_workspace: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Scan ``workspace`` and return the canonical model dictionary.

    ``generated_at`` may be supplied by callers/tests for byte-for-byte
    reproducibility; otherwise the current UTC time is used.  ``demo`` emits the
    explicit ``"demo": true`` marker only when the caller asked for it -- it is
    never inferred from content or workspace names.

    ``verification_run`` is an optional normalized
    ``traceweave.verification-run/v1`` mapping (not a path).  When supplied it
    is validated and joined with static ``@verifies`` links into the optional
    top-level ``verification`` block; without it, static links alone yield a
    ``not-collected`` verification block, and with neither links nor run the
    block is omitted entirely.

    ``verification_workspace`` is an optional additional source tree (for
    example the complete uploaded source snapshot when ``workspace`` only
    contains staged production files).  It is scanned read-only for
    ``@verifies`` links and verification validation issues only; its files are
    recorded as ``sources.verificationFiles`` and never enter
    ``sources.codeFiles``, ``codeContents``, ``codeLocations``, gaps or
    coverage.  Paths already scanned from ``workspace`` are skipped.

    @satisfies TW-LLR-147
    @satisfies TW-LLR-148
    @satisfies TW-LLR-150
    @satisfies TW-LLR-152
    @satisfies TW-LLR-153
    @satisfies TW-LLR-154
    """
    workspace_path = Path(workspace)
    if not workspace_path.exists():
        raise ConfigError(f"workspace does not exist: {workspace_path}")
    if not workspace_path.is_dir():
        raise ConfigError(f"workspace is not a directory: {workspace_path}")
    workspace_path = workspace_path.resolve()
    if config is None:
        config = EngineConfig()
    pattern = config.compiled_id_pattern()
    verification_root: Optional[Path] = None
    if verification_workspace is not None:
        candidate = Path(verification_workspace)
        if not candidate.exists():
            raise ConfigError(f"verification workspace does not exist: {candidate}")
        if not candidate.is_dir():
            raise ConfigError(f"verification workspace is not a directory: {candidate}")
        verification_root = candidate.resolve()

    doors_files, markdown_files, code_files = _walk_workspace(workspace_path, config)
    drafts: List[IssueDraft] = []

    # ------------------------------------------------------------------ requirements
    requirements: List[Requirement] = []
    seen: Dict[str, Tuple[str, int]] = {}
    doors_snapshots: List[Dict[str, Any]] = []
    markdown_documents: List[Dict[str, Any]] = []

    for rel in doors_files:
        path = workspace_path / rel
        raw = _read_bytes(path, rel, drafts, 10)
        if raw is None:
            continue
        if is_binary_bytes(raw):
            continue
        parsed = parse_doors_csv(raw, rel, pattern)
        drafts.extend(parsed.issues)
        doors_snapshots.append(
            {
                "file": rel,
                "sha256": parsed.sha256,
                "module": parsed.module,
                "moduleVersion": parsed.module_version,
            }
        )
        for requirement in parsed.requirements:
            row = int(requirement.source.get("row") or 0)
            if requirement.id in seen:
                first_file, first_row = seen[requirement.id]
                drafts.append(
                    _draft(
                        "warning",
                        "DUPLICATE_REQUIREMENT_ID",
                        (
                            f"Duplicate requirement ID {requirement.id} at {rel}:{row}; first definition at "
                            f"{first_file}:{first_row} is kept and this occurrence is ignored"
                        ),
                        file=rel,
                        line=row,
                        requirement_id=requirement.id,
                        origin=60,
                    )
                )
                continue
            seen[requirement.id] = (rel, row)
            requirements.append(requirement)

    for rel in markdown_files:
        path = workspace_path / rel
        raw = _read_bytes(path, rel, drafts, 30)
        if raw is None:
            continue
        if is_binary_bytes(raw):
            continue
        parsed_requirements, parsed_issues = parse_markdown_requirements(raw, rel, pattern)
        drafts.extend(parsed_issues)
        markdown_documents.append({"file": rel, "sha256": sha256_bytes(raw)})
        for requirement in parsed_requirements:
            row = int(requirement.source.get("row") or 0)
            if requirement.id in seen:
                first_file, first_row = seen[requirement.id]
                drafts.append(
                    _draft(
                        "warning",
                        "DUPLICATE_REQUIREMENT_ID",
                        (
                            f"Duplicate requirement ID {requirement.id} at {rel}:{row}; first definition at "
                            f"{first_file}:{first_row} is kept and this occurrence is ignored"
                        ),
                        file=rel,
                        line=row,
                        requirement_id=requirement.id,
                        origin=60,
                    )
                )
                continue
            seen[requirement.id] = (rel, row)
            requirements.append(requirement)

    known_ids: Set[str] = {requirement.id for requirement in requirements}

    # ------------------------------------------------------------------ code
    code_file_entries: List[Dict[str, Any]] = []
    code_contents: Dict[str, str] = {}
    locations: List[Dict[str, Any]] = []
    verification_links: List[Dict[str, Any]] = []
    verification_file_entries: List[Dict[str, Any]] = []
    saw_verifies = False
    language_by_suffix = {ext.lower(): lang for ext, lang in config.code_extensions.items()}

    for rel in code_files:
        path = workspace_path / rel
        raw = _read_bytes(path, rel, drafts, 40)
        if raw is None:
            continue
        if is_binary_bytes(raw):
            continue  # binary payloads are skipped silently, never decoded or listed
        try:
            decoded = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            drafts.append(
                _draft(
                    "error",
                    "INPUT_DECODE_ERROR",
                    f"Source file {rel} is not valid UTF-8: {exc}; file skipped",
                    file=rel,
                    origin=40,
                )
            )
            continue
        language = language_by_suffix.get(os.path.splitext(rel.lower())[1], "c")
        code_file_entries.append({"file": rel, "sha256": sha256_bytes(raw), "language": language})
        # Full decoded source for editor line colouring.  Keep original line endings.
        code_contents[rel] = decoded

        # The lexer works on normalized newlines; all reported lines are 1-based.
        normalized = decoded.replace("\r\n", "\n").replace("\r", "\n")

        # Python / JavaScript / TypeScript annotations ------------------------
        family = language_family(language)
        if family != "c":
            result = scan_model_annotations(language, rel, normalized, pattern)
            for start_line in result.unterminated_comments:
                drafts.append(
                    _draft(
                        "warning",
                        "UNTERMINATED_COMMENT",
                        f"Block comment starting at {rel}:{start_line} is not closed before end of file",
                        file=rel,
                        line=start_line,
                        origin=42,
                    )
                )
            for syntax in result.syntax_errors:
                syntax_line = syntax.get("line")
                drafts.append(
                    _draft(
                        "error",
                        "PYTHON_SYNTAX_ERROR" if family == "python" else "SOURCE_SYNTAX_ERROR",
                        (
                            f"Source file {rel} could not be parsed at line {syntax_line}: "
                            f"{syntax.get('message')}; annotations in this file were not scanned"
                        ),
                        file=rel,
                        line=syntax_line if isinstance(syntax_line, int) else None,
                        origin=42,
                    )
                )
            for hit in result.satisfies:
                exists = hit.requirement_id in known_ids
                uid = f"loc-{len(locations) + 1:04d}"
                locations.append(
                    {
                        "uid": uid,
                        "requirementId": hit.requirement_id,
                        "file": rel,
                        "symbol": hit.symbol,
                        "signature": hit.signature,
                        "anchorLine": hit.anchor_line,
                        "commentStartLine": hit.comment_start_line,
                        "commentEndLine": hit.comment_end_line,
                        "endLine": hit.end_line,
                        "tag": hit.tag,
                        "tagLine": hit.tag_line,
                        "rawValue": hit.raw_value,
                        "evidence": hit.evidence,
                        "status": "linked" if exists else "orphan",
                    }
                )
            for hit in result.unattached:
                drafts.append(
                    _draft(
                        "warning",
                        "UNATTACHED_ANNOTATION",
                        (
                            f"Annotation {hit.evidence!r} at {rel}:{hit.tag_line} is not attached to a "
                            "recognisable code declaration; no code location was created"
                        ),
                        file=rel,
                        line=hit.tag_line,
                        requirement_id=hit.requirement_id,
                        origin=48,
                    )
                )
            for empty in result.empty_satisfies:
                value_note = f" (value: {empty.raw_value!r})" if empty.raw_value else ""
                drafts.append(
                    _draft(
                        "warning",
                        "EMPTY_SATISFIES",
                        (
                            f"Satisfies label {empty.tag!r} at {rel}:{empty.tag_line} has no valid requirement ID"
                            f"{value_note}; annotation ignored"
                        ),
                        file=rel,
                        line=empty.tag_line,
                        origin=45,
                    )
                )
            for issue in result.issues:
                drafts.append(
                    _draft(
                        issue.severity,
                        issue.code,
                        issue.message,
                        file=rel,
                        line=issue.line,
                        requirement_id=issue.requirement_id,
                        origin=55,
                    )
                )
            for hit in result.verifies:
                if hit.requirement_id not in known_ids:
                    drafts.append(
                        _draft(
                            "warning",
                            "ORPHAN_VERIFICATION",
                            (
                                f"Verification annotation {hit.evidence!r} at {rel}:{hit.tag_line} on test "
                                f"{hit.test_id!r} refers to requirement {hit.requirement_id} which is not defined "
                                "by any imported requirement snapshot or Markdown document; link ignored"
                            ),
                            file=rel,
                            line=hit.tag_line,
                            requirement_id=hit.requirement_id,
                            origin=56,
                        )
                    )
                    continue
                verification_links.append(
                    {
                        "requirementId": hit.requirement_id,
                        "file": rel,
                        "symbol": hit.symbol,
                        "signature": hit.signature,
                        "anchorLine": hit.anchor_line,
                        "tagLine": hit.tag_line,
                        "testId": hit.test_id,
                        "tag": hit.tag,
                    }
                )
            if result.saw_verifies:
                saw_verifies = True
            continue

        # C / C++ annotations (original lexer, unchanged semantics) ----------
        lexed = lex_c(normalized)
        for comment in lexed.unterminated_comments:
            drafts.append(
                _draft(
                    "warning",
                    "UNTERMINATED_COMMENT",
                    f"Block comment starting at {rel}:{comment.start_line} is not closed before end of file",
                    file=rel,
                    line=comment.start_line,
                    origin=42,
                )
            )

        declaration_cache: Dict[int, Optional[Declaration]] = {}

        for group in group_comments(lexed.comments):
            extracted = extract_annotations(group, pattern)
            if not extracted.annotations and not extracted.empty:
                continue

            declaration: Optional[Declaration] = None
            if extracted.annotations:
                token_index = next_code_token(lexed.tokens, group.end)
                if token_index < len(lexed.tokens):
                    if token_index not in declaration_cache:
                        declaration_cache[token_index] = parse_declaration(lexed.tokens, normalized, token_index)
                    declaration = declaration_cache[token_index]
                    if (
                        declaration is not None
                        and declaration.pointer_ambiguous
                        and not declaration.explicit_type_evidence
                        and in_function_body(lexed.tokens, token_index)
                    ):
                        # Classic C lexer-hack ambiguity inside executable code:
                        # `a * b;` / `a && b;` look like pointer declarations but
                        # are ordinary expressions when the first name is not a
                        # known type.  Never turn such a statement into an anchor.
                        declaration = None

            for annotation in extracted.annotations:
                if declaration is None:
                    drafts.append(
                        _draft(
                            "warning",
                            "UNATTACHED_ANNOTATION",
                            (
                                f"Annotation {annotation.evidence!r} at {rel}:{annotation.tag_line} is not followed by "
                                "a recognisable code declaration; no code location was created"
                            ),
                            file=rel,
                            line=annotation.tag_line,
                            requirement_id=annotation.requirement_id,
                            origin=48,
                        )
                    )
                    continue
                exists = annotation.requirement_id in known_ids
                uid = f"loc-{len(locations) + 1:04d}"
                locations.append(
                    {
                        "uid": uid,
                        "requirementId": annotation.requirement_id,
                        "file": rel,
                        "symbol": declaration.symbol,
                        "signature": declaration.signature,
                        "anchorLine": declaration.anchor_line,
                        "commentStartLine": group.start_line,
                        "commentEndLine": group.end_line,
                        "endLine": declaration.end_line,
                        "tag": annotation.tag,
                        "tagLine": annotation.tag_line,
                        "rawValue": annotation.raw_value,
                        "evidence": annotation.evidence,
                        "status": "linked" if exists else "orphan",
                    }
                )

            for empty in extracted.empty:
                value_note = f" (value: {empty.raw_value!r})" if empty.raw_value else ""
                drafts.append(
                    _draft(
                        "warning",
                        "EMPTY_SATISFIES",
                        (
                            f"Satisfies label {empty.tag!r} at {rel}:{empty.tag_line} has no valid requirement ID"
                            f"{value_note}; annotation ignored"
                        ),
                        file=rel,
                        line=empty.tag_line,
                        origin=45,
                    )
                )

    if verification_root is not None:
        extra_saw_verifies = _scan_verification_workspace(
            verification_root,
            config,
            pattern,
            known_ids,
            set(code_files),
            drafts,
            verification_links,
            verification_file_entries,
        )
        saw_verifies = saw_verifies or extra_saw_verifies

    verification = build_verification(verification_links, verification_run, saw_verifies=saw_verifies)

    # Orphan diagnostics are emitted after every requirement source was seen.
    for location in locations:
        if location["status"] != "orphan":
            continue
        drafts.append(
            _draft(
                "warning",
                "ORPHAN_REFERENCE",
                (
                    f"Requirement {location['requirementId']} referenced at {location['file']}:{location['tagLine']} "
                    f"on symbol {location['symbol']} is not defined by any imported requirement snapshot or Markdown document"
                ),
                file=location["file"],
                line=location["tagLine"],
                requirement_id=location["requirementId"],
                origin=50,
            )
        )

    issues = _finalize_issues(drafts)

    # ------------------------------------------------------------------ derived views
    requirement_dicts: List[Dict[str, Any]] = [
        {"id": requirement.id, "title": requirement.title, "text": requirement.text, "source": requirement.source}
        for requirement in requirements
    ]
    covered_ids: Set[str] = {location["requirementId"] for location in locations if location["status"] == "linked"}
    gaps: List[Dict[str, Any]] = [
        {"requirementId": requirement.id, "title": requirement.title, "reason": "no-code-anchor"}
        for requirement in requirements
        if requirement.id not in covered_ids
    ]
    valid_locations = sum(1 for location in locations if location["status"] == "linked")
    orphans: List[Dict[str, Any]] = [
        {
            "requirementId": location["requirementId"],
            "file": location["file"],
            "line": location["tagLine"],
            "symbol": location["symbol"],
            "uid": location["uid"],
            "evidence": location["evidence"],
        }
        for location in locations
        if location["status"] == "orphan"
    ]
    covered = len(requirements) - len(gaps)
    stats = {
        "requirements": len(requirements),
        "covered": covered,
        "gaps": len(gaps),
        "coveragePct": coverage_percentage(covered, len(requirements)),
        "validLocations": valid_locations,
        "orphanReferences": len(orphans),
        "totalAnnotations": len(locations),
        "issues": len(issues),
    }

    project: Dict[str, Any] = {
        "name": config.name if config.name is not None else workspace_path.name,
        "description": config.description,
        "baseline": config.baseline,
    }
    # Extra project metadata from configuration is passed through untouched.
    for key, value in config.project_extras.items():
        if key not in project:
            project[key] = value

    sources_block: Dict[str, Any] = {
        "doorsSnapshots": doors_snapshots,
        "codeFiles": code_file_entries,
        "markdownDocuments": markdown_documents,
    }
    if verification_file_entries:
        sources_block["verificationFiles"] = verification_file_entries

    model: Dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        "project": project,
        "generatedAt": generated_at if generated_at is not None else utc_now(),
        "tool": {"name": TOOL_NAME, "version": __version__},
        "sources": sources_block,
        "requirements": requirement_dicts,
        "codeLocations": locations,
        "issues": issues,
        "gaps": gaps,
        "orphans": orphans,
        "stats": stats,
    }
    if verification is not None:
        model["verification"] = verification
    model["codeContents"] = code_contents
    if demo:
        model["demo"] = True
    return model
