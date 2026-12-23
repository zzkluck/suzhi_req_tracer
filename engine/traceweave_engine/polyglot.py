"""Annotation extraction for Python and JavaScript/TypeScript sources.

The C/C++ lexer in :mod:`traceweave_engine.cscan` is deliberately left
untouched; this module adds reliable, non-executing scanners for the
``@satisfies`` implementation anchor tags and the ``@verifies`` static
verification tags used by platform-managed (self-managed) repositories.

Tags recognised here
--------------------

``@satisfies`` (and the C-compatible ``\\satisfies`` / ``at satisfies``)
creates implementation anchors and is stored in ``codeLocations`` by the
builder exactly like C anchors.

``@verifies`` is only valid on a recognised test target in a recognised test
file:

* Python: files whose basename matches ``test_*.py``; tags are read from the
  docstring of a ``test*`` module-level function or of a ``test*`` method of a
  class.  Their stable test id is ``<repo-relative-file>::<ClassName>::<method>``
  for methods and ``<repo-relative-file>::<func>`` for module functions.
  Leading ``#`` comment blocks immediately above a declaration are also read
  (and a file-header comment block before the module docstring/first
  statement belongs to the module).
* JavaScript/TypeScript: files matching ``*.test.*`` / ``*.spec.*`` or living
  under a ``__tests__`` directory.  ``@verifies`` is read from JSDoc, block
  comments or consecutive line comments immediately attached to a recognised
  function/class/method/const-function declaration or to a ``test(...)`` /
  ``it(...)`` call.  The test must be a function whose name starts with
  ``test`` or a ``test()``/``it()`` call; the id is ``<file>::<symbol>``.

Ordinary string literals (Python strings that are not docstrings, JS/TS
strings, template literals and regex literals) never produce annotations.
Python code is parsed with :mod:`ast` and never imported or executed.

Tags are Doxygen-style commands: a tag is recognised at the start of a
comment/docstring content line (after indentation and decoration).  The first
line of a comment/docstring site may also carry prose before a tag when a
valid requirement ID follows (``/** Summary. @satisfies ID */`` and one-line
Python docstrings); a later line that merely mentions a tag name in prose is
not an annotation.  Tag-first lines with no valid ID still produce the
explicit ``EMPTY_SATISFIES`` / ``EMPTY_VERIFIES`` diagnostics.

Public entry point
------------------

``extract_model_annotations(language, rel_file, source, id_pattern)`` returns
a JSON-like dictionary with keys:

``language``, ``satisfies``, ``verifies``, ``unattachedSatisfies``,
``emptySatisfies``, ``verifiesIssues``, ``unterminatedComments`` and
``syntaxErrors``.  ``satisfies`` items carry the full declaration anchor
fields; ``verifies`` items additionally carry ``testId``.  Requirement-ID
existence is a builder concern (polyglot extraction does not know the
requirement snapshot), so ``verifies`` here may still contain orphan IDs.
"""

from __future__ import annotations

import ast
import io
import os
import re
import tokenize
import warnings
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Pattern, Sequence, Tuple, Union

from .config import DEFAULT_ID_PATTERN

PatternLike = Union[str, Pattern[str]]

#: Combined tag pattern for the polyglot languages.  Deliberately exact and
#: case-sensitive: unknown tags (``@verify``, ``@verifiesX``, ``@todo``) are
#: never recognised.
TAG_PATTERN = r"(?<![A-Za-z0-9_])(@satisfies|\\satisfies|at satisfies|@verifies)(?![A-Za-z0-9_])"
TAG_RE = re.compile(TAG_PATTERN)
_VERIFIES_TAG = "@verifies"
_SATISFIES_TAGS = {"@satisfies", "\\satisfies", "at satisfies"}

_PYTHON_ALIASES = {"python", "py"}
_TYPESCRIPT_ALIASES = {"typescript", "ts", "tsx"}
_JAVASCRIPT_ALIASES = {"javascript", "js", "jsx", "mjs", "cjs"}


def language_family(language: object) -> str:
    """Return ``python``, ``javascript-ts`` or ``c`` for a configured language."""
    low = str(language or "").strip().lower()
    if low in _PYTHON_ALIASES:
        return "python"
    if low in _JAVASCRIPT_ALIASES or low in _TYPESCRIPT_ALIASES:
        return "javascript-ts"
    return "c"


def canonical_language(language: object) -> str:
    """Canonical display name for a polyglot language value."""
    low = str(language or "").strip().lower()
    if low in _PYTHON_ALIASES:
        return "python"
    if low in _TYPESCRIPT_ALIASES:
        return "typescript"
    if low in _JAVASCRIPT_ALIASES:
        return "javascript"
    return low


def _normalize_rel_file(rel_file: object) -> str:
    return str(rel_file).replace("\\", "/")


def _normalize_newlines(source: str) -> str:
    return source.replace("\r\n", "\n").replace("\r", "\n")


def _id_finder(pattern: Pattern[str]) -> Pattern[str]:
    """Wrap a configured requirement ID regex with identifier boundaries."""
    return re.compile(r"(?<![A-Za-z0-9_-])(?:" + pattern.pattern + r")(?![A-Za-z0-9_-])")


# ---------------------------------------------------------------------------
# Result data types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AnnotationHit:
    """One valid ``tag -> requirement ID`` occurrence attached to a declaration."""

    tag: str
    requirement_id: str
    raw_value: str
    tag_line: int
    evidence: str
    symbol: str
    signature: str
    anchor_line: int
    end_line: int
    comment_start_line: int
    comment_end_line: int
    test_id: Optional[str] = None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "tag": self.tag,
            "requirementId": self.requirement_id,
            "rawValue": self.raw_value,
            "tagLine": self.tag_line,
            "evidence": self.evidence,
            "symbol": self.symbol,
            "signature": self.signature,
            "anchorLine": self.anchor_line,
            "endLine": self.end_line,
            "commentStartLine": self.comment_start_line,
            "commentEndLine": self.comment_end_line,
            "testId": self.test_id,
        }


@dataclass(frozen=True)
class EmptyHit:
    tag: str
    tag_line: int
    raw_value: str

    def as_dict(self) -> Dict[str, Any]:
        return {"tag": self.tag, "tagLine": self.tag_line, "rawValue": self.raw_value}


@dataclass(frozen=True)
class IssueHit:
    severity: str
    code: str
    message: str
    line: Optional[int]
    requirement_id: Optional[str]

    def as_dict(self) -> Dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "line": self.line,
            "requirementId": self.requirement_id,
        }


@dataclass
class ExtractionResult:
    language: str
    satisfies: List[AnnotationHit] = field(default_factory=list)
    verifies: List[AnnotationHit] = field(default_factory=list)
    unattached: List[AnnotationHit] = field(default_factory=list)
    empty_satisfies: List[EmptyHit] = field(default_factory=list)
    issues: List[IssueHit] = field(default_factory=list)
    unterminated_comments: List[int] = field(default_factory=list)
    syntax_errors: List[Dict[str, Any]] = field(default_factory=list)
    saw_verifies: bool = False

    def as_dict(self) -> Dict[str, Any]:
        return {
            "language": self.language,
            "satisfies": [hit.as_dict() for hit in self.satisfies],
            "verifies": [hit.as_dict() for hit in self.verifies],
            "unattachedSatisfies": [hit.as_dict() for hit in self.unattached],
            "emptySatisfies": [hit.as_dict() for hit in self.empty_satisfies],
            "verifiesIssues": [issue.as_dict() for issue in self.issues],
            "unterminatedComments": list(self.unterminated_comments),
            "syntaxErrors": list(self.syntax_errors),
        }


@dataclass(frozen=True)
class _Decl:
    symbol: str
    signature: str
    anchor_line: int
    end_line: int
    test_id: Optional[str] = None
    is_test_target: bool = False


# ---------------------------------------------------------------------------
# Shared tag extraction over cleaned comment/docstring physical lines
# ---------------------------------------------------------------------------


def _process_site(
    result: ExtractionResult,
    rel_file: str,
    is_test_file: bool,
    decl: Optional[_Decl],
    comment_start_line: int,
    comment_end_line: int,
    lines: Sequence[Tuple[int, str]],
    finder: Pattern[str],
) -> None:
    """Read tags from one comment/docstring site and record hits or issues."""
    for line_index, (line_no, content) in enumerate(lines):
        matches = list(TAG_RE.finditer(content))
        if not matches:
            continue
        # Doxygen/JSDoc tags are commands at the start of a comment/docstring
        # line (after indentation and decoration).  The first line of a site
        # may carry prose before the tag (``/** Summary. @satisfies ID */`` and
        # one-line Python docstrings); later lines only accept a leading tag.
        # This keeps documentation prose that merely mentions a tag name out
        # of the annotation model while preserving all tag-first forms.
        leading = content[: matches[0].start()].strip() == ""
        if not leading and line_index != 0:
            continue
        for position, match in enumerate(matches):
            tag = match.group(1)
            value_end = matches[position + 1].start() if position + 1 < len(matches) else len(content)
            raw_segment = content[match.end():value_end]
            ids = [m.group(0) for m in finder.finditer(raw_segment)]
            if not ids and not leading:
                # Prose after the leading position on a first line is only a
                # tag when it carries a valid requirement ID.
                continue

            if tag == _VERIFIES_TAG:
                result.saw_verifies = True
                if not ids:
                    note = f" (value: {raw_segment.strip()!r})" if raw_segment.strip() else ""
                    result.issues.append(
                        IssueHit(
                            severity="warning",
                            code="EMPTY_VERIFIES",
                            message=(
                                f"Verifies label {tag!r} at {rel_file}:{line_no} has no valid requirement ID{note}; "
                                "annotation ignored"
                            ),
                            line=line_no,
                            requirement_id=None,
                        )
                    )
                    continue
                target_ok = decl is not None and decl.is_test_target and is_test_file
                if not target_ok:
                    if not is_test_file:
                        result.issues.append(
                            IssueHit(
                                severity="warning",
                                code="VERIFICATION_NOT_TEST",
                                message=(
                                    f"@verifies at {rel_file}:{line_no} is in a non-test file location; "
                                    "@verifies is only valid on test functions/methods in recognised test files"
                                ),
                                line=line_no,
                                requirement_id=ids[0],
                            )
                        )
                    else:
                        if decl is None:
                            subject = "an unattached comment"
                        else:
                            subject = f"symbol {decl.symbol!r}"
                        result.issues.append(
                            IssueHit(
                                severity="warning",
                                code="INVALID_VERIFIES_LOCATION",
                                message=(
                                    f"@verifies at {rel_file}:{line_no} is attached to {subject}, which is not a "
                                    "recognised test method/function; annotation ignored"
                                ),
                                line=line_no,
                                requirement_id=ids[0],
                            )
                        )
                    continue
                assert decl is not None and decl.test_id is not None
                for rid in ids:
                    result.verifies.append(
                        AnnotationHit(
                            tag=tag,
                            requirement_id=rid,
                            raw_value=rid,
                            tag_line=line_no,
                            evidence=f"{tag} {rid}",
                            symbol=decl.symbol,
                            signature=decl.signature,
                            anchor_line=decl.anchor_line,
                            end_line=decl.end_line,
                            comment_start_line=comment_start_line,
                            comment_end_line=comment_end_line,
                            test_id=decl.test_id,
                        )
                    )
                continue

            # Implementation-anchor tags (the three satisfies spellings in TAG_RE).
            if tag not in _SATISFIES_TAGS:  # defensive; TAG_RE only yields known tags
                continue
            if not ids:
                result.empty_satisfies.append(
                    EmptyHit(tag=tag, tag_line=line_no, raw_value=raw_segment.strip())
                )
                continue
            for rid in ids:
                hit = AnnotationHit(
                    tag=tag,
                    requirement_id=rid,
                    raw_value=rid,
                    tag_line=line_no,
                    evidence=f"{tag} {rid}",
                    symbol=decl.symbol if decl is not None else "",
                    signature=decl.signature if decl is not None else "",
                    anchor_line=decl.anchor_line if decl is not None else 0,
                    end_line=decl.end_line if decl is not None else 0,
                    comment_start_line=comment_start_line,
                    comment_end_line=comment_end_line,
                    test_id=None,
                )
                if decl is not None:
                    result.satisfies.append(hit)
                else:
                    result.unattached.append(hit)


# ---------------------------------------------------------------------------
# Python: ast docstrings + tokenize leading comments
# ---------------------------------------------------------------------------

_PY_TEST_BASENAME = re.compile(r"^test_.*\.py$")
_DOCSTRING_OPEN = re.compile(r"^[rRuU]{0,2}(?:'''|\"\"\"|'|\")")
_DOCSTRING_CLOSE = re.compile(r"(?:'''|\"\"\"|'|\")$")


def is_python_test_file(rel_file: str) -> bool:
    """Python test rule: basename ``test_*.py`` (in any directory)."""
    rel = _normalize_rel_file(rel_file)
    return bool(_PY_TEST_BASENAME.match(rel.rsplit("/", 1)[-1]))


def _byte_col_to_char(line_text: str, byte_col: int) -> int:
    """Convert a Python AST UTF-8 byte column to a character index."""
    try:
        prefix = line_text.encode("utf-8")[: max(0, byte_col)]
        return len(prefix.decode("utf-8", errors="ignore"))
    except Exception:
        return min(len(line_text), max(0, byte_col))


def _docstring_content_lines(
    source_lines: Sequence[str], value_node: ast.AST
) -> List[Tuple[int, str]]:
    """Return ``(physical_line, content)`` for the raw docstring literal.

    The AST constant's source span gives exact physical lines; only string
    delimiters are stripped.  Escape sequences are intentionally not decoded,
    so a tag is reported on the physical line where it is written.
    """
    start_line = getattr(value_node, "lineno", 1) or 1
    end_line = getattr(value_node, "end_lineno", start_line) or start_line
    start_byte = getattr(value_node, "col_offset", 0) or 0
    end_byte = getattr(value_node, "end_col_offset", 0) or 0
    if not (1 <= start_line <= len(source_lines)) or end_line < start_line:
        return []
    end_line = min(end_line, len(source_lines))
    start_col = _byte_col_to_char(source_lines[start_line - 1], start_byte)
    end_col = _byte_col_to_char(source_lines[end_line - 1], end_byte)
    rows: List[Tuple[int, str]] = []
    for line_no in range(start_line, end_line + 1):
        raw = source_lines[line_no - 1]
        if start_line == end_line:
            segment = raw[start_col:end_col]
        elif line_no == start_line:
            segment = raw[start_col:]
        elif line_no == end_line:
            segment = raw[:end_col]
        else:
            segment = raw
        rows.append((line_no, segment))
    first = _DOCSTRING_OPEN.sub("", rows[0][1], count=1)
    rows[0] = (rows[0][0], first)
    last_line_no, last = rows[-1]
    rows[-1] = (last_line_no, _DOCSTRING_CLOSE.sub("", last, count=1))
    return rows


def _python_docstring_node(node: ast.AST) -> Optional[ast.Constant]:
    body = getattr(node, "body", None)
    if not body:
        return None
    first = body[0]
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        return first.value
    return None


def _python_comment_groups(source: str, source_lines: Sequence[str]) -> List[List[Tuple[int, int, str, bool]]]:
    """Return ordered groups of ``(line, col, text, pure)`` Python ``#`` comments.

    Consecutive pure-comment lines form one group; an inline comment after code
    becomes its own non-attachable group.
    """
    raw: List[Tuple[int, int, str, bool]] = []
    try:
        generator = tokenize.generate_tokens(io.StringIO(source).readline)
        for tok in generator:
            if tok.type != tokenize.COMMENT:
                continue
            line_no, col = tok.start[0], tok.start[1]
            if not (1 <= line_no <= len(source_lines)):
                continue
            prefix = source_lines[line_no - 1][:col]
            pure = prefix.strip() == ""
            text = tok.string[1:] if tok.string.startswith("#") else tok.string
            raw.append((line_no, col, text, pure))
    except (tokenize.TokenError, IndentationError, SyntaxError, ValueError):
        pass
    groups: List[List[Tuple[int, int, str, bool]]] = []
    current: List[Tuple[int, int, str, bool]] = []
    for item in raw:
        if not item[3]:
            if current:
                groups.append(current)
                current = []
            groups.append([item])
            continue
        if current and item[0] == current[-1][0] + 1:
            current.append(item)
        else:
            if current:
                groups.append(current)
            current = [item]
    if current:
        groups.append(current)
    return groups


def _scan_python(rel_file: str, source: str, result: ExtractionResult, finder: Pattern[str]) -> None:
    lines = source.split("\n")
    try:
        with warnings.catch_warnings():
            # User code with legacy escapes in docstrings must not leak
            # SyntaxWarnings onto the CLI's stderr; parsing still succeeds.
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source, filename=rel_file)
    except SyntaxError as exc:
        result.syntax_errors.append(
            {"line": int(exc.lineno or 1), "message": str(exc.msg or exc)}
        )
        return
    except (ValueError, RecursionError, MemoryError) as exc:
        result.syntax_errors.append({"line": 1, "message": f"{type(exc).__name__}: {exc}"})
        return

    is_test_file = is_python_test_file(rel_file)
    parent: Dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent[child] = node

    defs: List[ast.AST] = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    defs.sort(key=lambda node: (getattr(node, "lineno", 1), getattr(node, "col_offset", 0), getattr(node, "name", "")))

    # sites: (start_line, end_line, decl_or_none, content_lines)
    sites: List[Tuple[int, int, Optional[_Decl], List[Tuple[int, str]]]] = []
    comment_targets: Dict[int, _Decl] = {}
    _all_scope_types = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)

    # Module declaration ------------------------------------------------------
    module_doc = _python_docstring_node(tree)
    module_doc_lines: Optional[List[Tuple[int, str]]] = None
    total_lines = max(1, source.count("\n") + 1)
    module_end = getattr(tree, "end_lineno", None)
    if module_end is None:
        body_ends = [int(getattr(stmt, "end_lineno", None) or stmt.lineno) for stmt in tree.body]
        module_end = max(body_ends) if body_ends else total_lines
    module_end = int(module_end)
    if module_doc is not None:
        module_doc_lines = _docstring_content_lines(lines, module_doc)
        doc_end = int(getattr(module_doc, "end_lineno", None) or module_doc.lineno)
        later = tree.body[1:]
        anchor = max(doc_end, int(later[0].lineno) if later else doc_end)
        module_attach_line: Optional[int] = int(module_doc.lineno)
    else:
        doc_end = 0
        anchor = int(tree.body[0].lineno) if tree.body else 1
        module_attach_line = int(tree.body[0].lineno) if tree.body else None
    module_symbol = os.path.splitext(rel_file.rsplit("/", 1)[-1])[0] or "module"
    module_decl = _Decl(
        symbol=module_symbol,
        signature=f"module {rel_file}",
        anchor_line=anchor,
        end_line=max(module_end, anchor),
        test_id=None,
        is_test_target=False,
    )
    if module_doc is not None and module_doc_lines is not None:
        sites.append((int(module_doc.lineno), int(module_doc.end_lineno or module_doc.lineno), module_decl, module_doc_lines))

    # Function / class declarations ------------------------------------------
    for node in defs:
        is_class = isinstance(node, ast.ClassDef)
        name = str(node.name)
        ancestors: List[ast.AST] = []
        current = parent.get(node)
        while current is not None and isinstance(current, _all_scope_types):
            ancestors.append(current)
            current = parent.get(current)
        qual_parts = [str(getattr(a, "name", "")) for a in reversed(ancestors)] + [name]
        qualname = ".".join(part for part in qual_parts if part)
        all_class_ancestors = all(isinstance(a, ast.ClassDef) for a in ancestors)
        is_test_target = False
        test_id: Optional[str] = None
        if (
            not is_class
            and is_test_file
            and name.startswith("test")
            and all_class_ancestors
        ):
            if ancestors and isinstance(ancestors[0], ast.ClassDef):
                class_qual = ".".join(str(getattr(a, "name", "")) for a in reversed(ancestors))
                test_id = f"{rel_file}::{class_qual}::{name}"
            else:
                test_id = f"{rel_file}::{name}"
            is_test_target = True
        lineno = int(getattr(node, "lineno", 1))
        end_line = int(getattr(node, "end_lineno", None) or lineno)
        signature = lines[lineno - 1].strip() if 1 <= lineno <= len(lines) else name
        decl = _Decl(
            symbol=qualname,
            signature=signature,
            anchor_line=lineno,
            end_line=max(end_line, lineno),
            test_id=test_id,
            is_test_target=is_test_target,
        )
        attach_candidates = [lineno]
        decorators = getattr(node, "decorator_list", None) or []
        if decorators:
            attach_candidates.append(min(int(getattr(d, "lineno", lineno)) for d in decorators))
        attach_line = min(attach_candidates)
        if attach_line not in comment_targets:
            comment_targets[attach_line] = decl
        doc = _python_docstring_node(node)
        if doc is not None:
            doc_lines = _docstring_content_lines(lines, doc)
            if doc_lines:
                sites.append(
                    (
                        int(doc.lineno),
                        int(getattr(doc, "end_lineno", None) or doc.lineno),
                        decl,
                        doc_lines,
                    )
                )

    # Leading / header `#` comment blocks -----------------------------------
    for group in _python_comment_groups(source, lines):
        if not group:
            continue
        g_start = group[0][0]
        g_end = group[-1][0]
        content = [(line_no, text) for line_no, _col, text, _pure in group]
        all_pure = all(item[3] for item in group)
        decl_attached: Optional[_Decl] = None
        if all_pure:
            target_line = g_end + 1
            if target_line in comment_targets:
                decl_attached = comment_targets[target_line]
            elif module_attach_line is not None and target_line == module_attach_line:
                decl_attached = module_decl
        sites.append((g_start, g_end, decl_attached, content))

    sites.sort(key=lambda item: (item[0], item[1], item[2].anchor_line if item[2] is not None else 0))
    for start_line, end_line, decl, content in sites:
        _process_site(result, rel_file, is_test_file, decl, start_line, end_line, content, finder)


# ---------------------------------------------------------------------------
# JavaScript / TypeScript lexer
# ---------------------------------------------------------------------------


@dataclass
class _JsToken:
    kind: str  # ident | number | string | template | regex | punct
    text: str
    start: int
    end: int
    line: int
    end_line: int


@dataclass
class _JsComment:
    kind: str  # block | line
    doc: bool
    start: int
    end: int
    start_line: int
    end_line: int
    text: str


@dataclass
class _JsLexResult:
    tokens: List[_JsToken] = field(default_factory=list)
    comments: List[_JsComment] = field(default_factory=list)
    unterminated: List[_JsComment] = field(default_factory=list)


_JS_REGEX_PREV_KEYWORDS = {
    "return", "typeof", "instanceof", "in", "of", "new", "delete", "void",
    "throw", "case", "do", "else", "yield", "await", "extends", "default",
}
_JS_REGEX_PREV_PUNCT = set("([{,;:=!?&|+-*%^~<>")
_JS_IDENT_START = re.compile(r"[A-Za-z_$\u0080-\uffff]")
_JS_IDENT_CONT = re.compile(r"[A-Za-z0-9_$\u0080-\uffff]")
_JS_MULTI_OPERATORS = (
    ">>>=", "===", "!==", "**=", "&&=", "||=", "??=", ">>=", "<<=", "...",
    "=>", "==", "!=", "<=", ">=", "&&", "||", "??", "?.", "++", "--", "**",
    "+=", "-=", "*=", "%=", "&=", "|=", "^=", "<<", ">>", ">>>",
)


def _regex_allowed(tokens: Sequence[_JsToken]) -> bool:
    if not tokens:
        return True
    prev = tokens[-1]
    if prev.kind == "ident":
        return prev.text in _JS_REGEX_PREV_KEYWORDS
    if prev.kind in ("number", "string", "template", "regex"):
        return False
    if prev.text in (")", "]", "++", "--"):
        return False
    if prev.text in _JS_REGEX_PREV_PUNCT:
        return True
    if prev.text == "}":
        return True
    return not (prev.text in (")", "]"))


def _lex_js(source: str) -> _JsLexResult:
    """Small JavaScript/TypeScript lexer: comments, strings, templates, regexes."""
    result = _JsLexResult()
    text = source
    n = len(text)
    i = 0
    line = 1

    def add_token(kind: str, start: int, end: int, start_line: int) -> None:
        value = text[start:end]
        result.tokens.append(
            _JsToken(kind, value, start, end, start_line, start_line + value.count("\n"))
        )

    while i < n:
        ch = text[i]
        if ch == "\n":
            line += 1
            i += 1
            continue
        if ch in " \t\r\f\v\ufeff":
            i += 1
            continue

        # Line comment -----------------------------------------------------
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            start = i
            newline = text.find("\n", i + 2)
            end = n if newline == -1 else newline
            value = text[start:end]
            is_doc = value.startswith("///") or value.startswith("//!")
            result.comments.append(_JsComment("line", is_doc, start, end, line, line, value))
            i = end
            continue

        # Block / JSDoc comment --------------------------------------------
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            start = i
            close = text.find("*/", i + 2)
            if close == -1:
                end = n
                closed = False
            else:
                end = close + 2
                closed = True
            value = text[start:end]
            is_doc = value.startswith("/**") or value.startswith("/*!")
            comment = _JsComment(
                "block", is_doc, start, end, line, line + value.count("\n"), value
            )
            result.comments.append(comment)
            if not closed:
                result.unterminated.append(comment)
            i = end
            line += value.count("\n")
            continue

        # String literals ---------------------------------------------------
        if ch in ("'", '"'):
            start = i
            j = i + 1
            while j < n:
                c = text[j]
                if c == "\\":
                    j += 2
                    continue
                if c == ch:
                    j += 1
                    break
                if c in "\r\n":
                    break
                j += 1
            j = min(j, n)
            add_token("string", start, j, line)
            line += text[start:j].count("\n")
            i = j
            continue

        # Template literals -------------------------------------------------
        if ch == "`":
            start = i
            j = i + 1
            while j < n:
                c = text[j]
                if c == "\\":
                    j += 2
                    continue
                if c == "`":
                    j += 1
                    break
                j += 1
            j = min(j, n)
            value = text[start:j]
            result.tokens.append(_JsToken("template", value, start, j, line, line + value.count("\n")))
            line += value.count("\n")
            i = j
            continue

        # Regex literal (heuristic) or division ----------------------------
        if ch == "/":
            if i + 1 < n and text[i + 1] == "=":
                add_token("punct", i, i + 2, line)
                i += 2
                continue
            if _regex_allowed(result.tokens):
                j = i + 1
                in_class = False
                closed = False
                while j < n:
                    c = text[j]
                    if c == "\\":
                        j += 2
                        continue
                    if c == "\n":
                        break
                    if in_class:
                        if c == "]":
                            in_class = False
                    else:
                        if c == "[":
                            in_class = True
                        elif c == "/":
                            closed = True
                            j += 1
                            break
                    j += 1
                if closed:
                    while j < n and text[j].isalpha():
                        j += 1
                    add_token("regex", i, j, line)
                    i = j
                    continue
            add_token("punct", i, i + 1, line)
            i += 1
            continue

        # Identifiers -------------------------------------------------------
        if _JS_IDENT_START.match(ch):
            start = i
            j = i + 1
            while j < n and _JS_IDENT_CONT.match(text[j]):
                j += 1
            add_token("ident", i, j, line)
            i = j
            continue

        # Numbers -----------------------------------------------------------
        if ch.isdigit() or (ch == "." and i + 1 < n and text[i + 1].isdigit()):
            start = i
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] in "._"):
                j += 1
            add_token("number", i, j, line)
            i = j
            continue

        # Multi-character operators (notably ``=>``) are single tokens; the
        # declaration recogniser relies on them.
        matched_operator: Optional[str] = None
        for operator in _JS_MULTI_OPERATORS:
            if text.startswith(operator, i):
                matched_operator = operator
                break
        if matched_operator is not None:
            add_token("punct", i, i + len(matched_operator), line)
            i += len(matched_operator)
            continue
        add_token("punct", i, i + 1, line)
        i += 1

    return result


# ---------------------------------------------------------------------------
# JavaScript / TypeScript comment formatting and declaration recognition
# ---------------------------------------------------------------------------

_JS_BLOCK_OPEN = re.compile(r"^/\*+!?")
_JS_BLOCK_DECORATION = re.compile(r"^[ \t]*\*+!?/?")
_JS_LINE_PREFIX = re.compile(r"^[ \t]*//+!?/?")


def _group_js_comments(comments: Sequence[_JsComment]) -> List[List[_JsComment]]:
    groups: List[List[_JsComment]] = []
    for comment in comments:
        if (
            comment.kind == "line"
            and groups
            and groups[-1][-1].kind == "line"
            and groups[-1][-1].end_line + 1 == comment.start_line
        ):
            groups[-1].append(comment)
        else:
            groups.append([comment])
    return groups


def _group_range(group: Sequence[_JsComment]) -> Tuple[int, int]:
    if not group:
        return (0, 0)
    if len(group) == 1 and group[0].kind == "block":
        return (group[0].start_line, group[0].end_line)
    return (group[0].start_line, group[-1].end_line)


def _comment_content_lines(group: Sequence[_JsComment]) -> List[Tuple[int, str]]:
    """Cleaned content lines for one block comment or consecutive line group."""
    rows: List[Tuple[int, str]] = []
    if len(group) == 1 and group[0].kind == "block":
        comment = group[0]
        raw_lines = comment.text.split("\n")
        last = len(raw_lines) - 1
        for index, raw in enumerate(raw_lines):
            content = raw
            if index == 0:
                content = _JS_BLOCK_OPEN.sub("", content, count=1)
            else:
                content = _JS_BLOCK_DECORATION.sub("", content, count=1)
            if index == last:
                content = re.sub(r"\*/[ \t]*$", "", content)
            rows.append((comment.start_line + index, content))
    else:
        for comment in group:
            rows.append((comment.start_line, _JS_LINE_PREFIX.sub("", comment.text, count=1)))
    return rows


def _is_js_test_file(rel_file: str) -> bool:
    rel = _normalize_rel_file(rel_file)
    parts = rel.split("/")
    base = parts[-1]
    if "__tests__" in parts[:-1]:
        return True
    return bool(re.search(r"\.(?:test|spec)\.[A-Za-z0-9]+$", base))


def _match_pair(tokens: Sequence[_JsToken], index: int) -> Optional[int]:
    """Index of the token closing the bracket opened at ``index``."""
    if index >= len(tokens):
        return None
    opening = tokens[index].text
    closing = {"(": ")", "[": "]", "{": "}"}.get(opening)
    if closing is None:
        return None
    depth = 0
    for j in range(index, len(tokens)):
        value = tokens[j].text
        if value == opening:
            depth += 1
        elif value == closing:
            depth -= 1
            if depth == 0:
                return j
    return None


def _skip_angles(tokens: Sequence[_JsToken], index: int) -> Optional[int]:
    """Index of the matching ``>`` for a generic/type argument list at ``index``."""
    if index >= len(tokens) or tokens[index].text != "<":
        return None
    depth = 0
    j = index
    while j < len(tokens):
        value = tokens[j].text
        if value == "<":
            depth += 1
        elif value == ">":
            depth -= 1
            if depth == 0:
                return j
        elif value in (";", "{"):
            return None
        elif value == "(":
            close = _match_pair(tokens, j)
            if close is None:
                return None
            j = close
        j += 1
    return None


def _collapse(text: str) -> str:
    return " ".join(text.split())


def _js_signature(source: str, start_offset: int, end_offset: int, fallback_start: int) -> str:
    if end_offset <= start_offset:
        newline = source.find("\n", max(0, fallback_start))
        end_offset = len(source) if newline == -1 else newline
    signature = _collapse(source[start_offset:end_offset])
    if not signature:
        newline = source.find("\n", max(0, fallback_start))
        signature = _collapse(source[fallback_start: len(source) if newline == -1 else newline])
    return signature


def _unquote_js_string(literal: str) -> str:
    if len(literal) >= 2 and literal[0] in ("'", '"', "`") and literal[-1] == literal[0]:
        body = literal[1:-1]
    else:
        body = literal
    # Light deterministic unescape for common escapes; never execute code.
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t", "r": "\r"}.get(m.group(1), m.group(1)), body)


def _statement_end_index(tokens: Sequence[_JsToken], start_idx: int) -> int:
    """Index of the last token of a statement starting at ``start_idx``."""
    paren = bracket = brace = 0
    last = start_idx
    for j in range(start_idx, len(tokens)):
        tok = tokens[j]
        value = tok.text
        if value in ("(", "[", "{"):
            if value == "(":
                paren += 1
            elif value == "[":
                bracket += 1
            else:
                brace += 1
        elif value in (")", "]", "}"):
            if value == ")":
                if paren == 0:
                    return last
                paren -= 1
            elif value == "]":
                if bracket == 0:
                    return last
                bracket -= 1
            else:
                if brace == 0:
                    return last
                brace -= 1
        if paren == 0 and bracket == 0 and brace == 0:
            if value == ";":
                return j
            if j > start_idx and tok.line > tokens[j - 1].end_line:
                prev = tokens[j - 1].text
                if prev not in (
                    ",", "=", "+", "-", "*", "/", "%", "&&", "||", "??", "?", ":", ".",
                    "&", "|", "^", "!", "<", ">", "=>", "return", "extends", "in", "of",
                ) and value not in (
                    ".", "?", ":", "+", "-", "*", "/", "%", "&&", "||", "??", "=>",
                    ")", "]", "}", ",", ";", "(", "[", "{",
                ):
                    return j - 1
        last = j
    return last


def _brace_body_end(tokens: Sequence[_JsToken], brace_idx: int) -> Optional[int]:
    close = _match_pair(tokens, brace_idx)
    if close is None:
        return None
    if close + 1 < len(tokens) and tokens[close + 1].text == ";" and tokens[close + 1].line == tokens[close].end_line:
        return close + 1
    return close


def _find_next_top_level(tokens: Sequence[_JsToken], start_idx: int, targets: set[str]) -> Optional[int]:
    """Find a target token at bracket depth zero, skipping balanced groups."""
    j = start_idx
    while j < len(tokens):
        value = tokens[j].text
        if value in targets:
            return j
        if value in ("(", "[", "{"):
            close = _match_pair(tokens, j)
            if close is None:
                return None
            j = close + 1
            continue
        if value in (";",):
            return None if ";" not in targets else j
        j += 1
    return None


_JS_RESERVED = {
    "if", "for", "while", "switch", "catch", "with", "function", "return", "typeof",
    "new", "delete", "throw", "else", "do", "try", "finally", "class", "const", "let",
    "var", "import", "export", "super", "this", "void", "yield", "await", "case",
    "default", "break", "continue", "debugger", "instanceof", "in", "of", "static",
}
_JS_METHOD_MODIFIERS = {
    "public", "private", "protected", "static", "async", "readonly", "override",
    "abstract", "accessor", "get", "set",
}


def _parse_js_test_call(
    tokens: Sequence[_JsToken], idx: int, source: str, rel_file: str
) -> Optional[_Decl]:
    if idx >= len(tokens) or tokens[idx].kind != "ident" or tokens[idx].text not in ("test", "it"):
        return None
    callee = tokens[idx].text
    k = idx + 1
    while (
        k + 1 < len(tokens)
        and tokens[k].text == "."
        and tokens[k + 1].kind == "ident"
        and tokens[k + 1].text in ("only", "skip", "todo", "concurrent", "sequential", "fails")
    ):
        callee = callee + "." + tokens[k + 1].text
        k += 2
    if k >= len(tokens) or tokens[k].text != "(":
        return None
    close = _match_pair(tokens, k)
    if close is None:
        return None
    symbol: Optional[str] = None
    if k + 1 < close and tokens[k + 1].kind in ("string", "template"):
        title = _unquote_js_string(tokens[k + 1].text).strip()
        if title:
            symbol = title
    if symbol is None:
        symbol = callee
    # Header ends at the arrow / callback function if present, else at the
    # call's closing parenthesis.
    header_end = tokens[close].end
    for j in range(k + 1, close):
        if tokens[j].text in ("=>", "function"):
            header_end = tokens[j].end
            if tokens[j].text == "=>" and j + 1 < close and tokens[j + 1].text == "{":
                header_end = tokens[j + 1].end
            break
    end_idx = close
    if close + 1 < len(tokens) and tokens[close + 1].text == ";":
        end_idx = close + 1
    return _Decl(
        symbol=symbol,
        signature=_js_signature(source, tokens[idx].start, header_end, tokens[idx].start),
        anchor_line=tokens[idx].line,
        end_line=max(tokens[idx].line, tokens[end_idx].end_line),
        test_id=f"{rel_file}::{symbol}",
        is_test_target=True,
    )


def _parse_js_callable_rhs(
    tokens: Sequence[_JsToken], r: int, source: str
) -> Optional[Tuple[int, int]]:
    """Parse a function expression or arrow function at ``r``.

    Returns ``(header_end_offset, end_token_index)`` or ``None`` when the
    tokens do not form a callable value.
    """
    n = len(tokens)
    if r < n and tokens[r].text == "async":
        r += 1
    if r >= n:
        return None
    if tokens[r].text == "function":
        j = r + 1
        if j < n and tokens[j].text == "*":
            j += 1
        if j < n and tokens[j].kind == "ident":
            j += 1
        if j < n and tokens[j].text == "<":
            close_angle = _skip_angles(tokens, j)
            if close_angle is None:
                return None
            j = close_angle + 1
        if j >= n or tokens[j].text != "(":
            return None
        close_paren = _match_pair(tokens, j)
        if close_paren is None:
            return None
        body_idx = _find_next_top_level(tokens, close_paren + 1, {"{", ";"})
        if body_idx is None or tokens[body_idx].text != "{":
            return None
        end_idx = _brace_body_end(tokens, body_idx)
        if end_idx is None:
            return None
        return (tokens[body_idx].start, end_idx)
    arrow_idx: Optional[int] = None
    if r + 1 < n and tokens[r].kind == "ident" and tokens[r + 1].text == "=>":
        arrow_idx = r + 1
    elif tokens[r].text == "(":
        close_paren = _match_pair(tokens, r)
        if close_paren is None:
            return None
        j = close_paren + 1
        if j < n and tokens[j].text == ":":
            p = b = c = a = 0
            while j < n:
                value = tokens[j].text
                if value == "(":
                    p += 1
                elif value == ")":
                    p = max(0, p - 1)
                elif value == "[":
                    b += 1
                elif value == "]":
                    b = max(0, b - 1)
                elif value == "{":
                    c += 1
                elif value == "}":
                    c = max(0, c - 1)
                elif value == "<":
                    a += 1
                elif value == ">" and a > 0:
                    a -= 1
                elif value == "=>" and p == 0 and b == 0 and c == 0 and a == 0:
                    break
                elif value == ";" and p == 0 and b == 0 and c == 0:
                    return None
                j += 1
        if j < n and tokens[j].text == "=>":
            arrow_idx = j
    if arrow_idx is None:
        return None
    header_end_offset = tokens[arrow_idx].end
    after = arrow_idx + 1
    if after >= n:
        return (header_end_offset, arrow_idx)
    if tokens[after].text == "{":
        end_idx = _brace_body_end(tokens, after)
        if end_idx is None:
            return None
        return (header_end_offset, end_idx)
    end_idx = _statement_end_index(tokens, after)
    return (header_end_offset, end_idx)


def _parse_js_decl(
    tokens: Sequence[_JsToken], idx: int, source: str, rel_file: str, is_test_file: bool
) -> Optional[_Decl]:
    if idx >= len(tokens):
        return None
    n = len(tokens)

    # test("title", ...) / it("title", ...) calls in test files -------------
    if is_test_file:
        test_decl = _parse_js_test_call(tokens, idx, source, rel_file)
        if test_decl is not None:
            return test_decl

    # function declarations --------------------------------------------------
    k = idx
    saw_default = False
    while k < n and tokens[k].kind == "ident" and tokens[k].text in ("export", "default", "declare", "abstract"):
        if tokens[k].text == "default":
            saw_default = True
        k += 1
    if k < n and tokens[k].text == "async":
        k += 1
    if k < n and tokens[k].text == "function":
        k += 1
        if k < n and tokens[k].text == "*":
            k += 1
        name: Optional[str] = None
        if k < n and tokens[k].kind == "ident":
            name = tokens[k].text
            k += 1
        else:
            name = "default" if saw_default else "anonymous"
        if k < n and tokens[k].text == "<":
            close_angle = _skip_angles(tokens, k)
            if close_angle is None:
                return None
            k = close_angle + 1
        if k >= n or tokens[k].text != "(":
            return None
        close_paren = _match_pair(tokens, k)
        if close_paren is None:
            return None
        body_idx = _find_next_top_level(tokens, close_paren + 1, {"{", ";"})
        if body_idx is not None and tokens[body_idx].text == "{":
            end_idx = _brace_body_end(tokens, body_idx)
            if end_idx is None:
                end_idx = close_paren
            end_line = tokens[end_idx].end_line
            signature = _js_signature(source, tokens[idx].start, tokens[body_idx].start, tokens[idx].start)
        else:
            semi = _statement_end_index(tokens, close_paren)
            end_line = tokens[semi].end_line
            signature = _js_signature(
                source, tokens[idx].start, source.find("\n", tokens[close_paren].end) if "\n" in source[tokens[close_paren].end:] else len(source), tokens[idx].start
            )
        is_test = bool(is_test_file and name.startswith("test"))
        return _Decl(
            symbol=name,
            signature=signature,
            anchor_line=tokens[idx].line,
            end_line=max(tokens[idx].line, end_line),
            test_id=f"{rel_file}::{name}" if is_test else None,
            is_test_target=is_test,
        )

    # class declarations -----------------------------------------------------
    k = idx
    while k < n and tokens[k].kind == "ident" and tokens[k].text in ("export", "default", "declare", "abstract"):
        k += 1
    if k < n and tokens[k].text == "class":
        k += 1
        name = tokens[k].text if k < n and tokens[k].kind == "ident" else "anonymous"
        brace = _find_next_top_level(tokens, k, {"{"})
        if brace is None:
            return None
        end_idx = _brace_body_end(tokens, brace)
        if end_idx is None:
            return None
        signature = _js_signature(source, tokens[idx].start, tokens[brace].start, tokens[idx].start)
        return _Decl(
            symbol=name,
            signature=signature,
            anchor_line=tokens[idx].line,
            end_line=max(tokens[idx].line, tokens[end_idx].end_line),
            test_id=None,
            is_test_target=False,
        )

    # const / let / var function expressions and arrow functions ------------
    k = idx
    while k < n and tokens[k].kind == "ident" and tokens[k].text in ("export", "declare"):
        k += 1
    if k < n and tokens[k].kind == "ident" and tokens[k].text in ("const", "let", "var"):
        decl_start = idx
        k += 1
        if k >= n or tokens[k].kind != "ident":
            return None
        name = tokens[k].text
        k += 1
        # Skip an optional TypeScript type annotation up to the top-level '='.
        assignment: Optional[int] = None
        j = k
        paren = bracket = brace = angle = 0
        while j < n:
            value = tokens[j].text
            if value == "(":
                paren += 1
            elif value == ")":
                paren = max(0, paren - 1)
            elif value == "[":
                bracket += 1
            elif value == "]":
                bracket = max(0, bracket - 1)
            elif value == "{":
                brace += 1
            elif value == "}":
                brace = max(0, brace - 1)
            elif value == "<" and paren == 0 and bracket == 0 and brace == 0:
                angle += 1
            elif value == ">" and angle > 0:
                angle -= 1
            elif value == "=" and paren == 0 and bracket == 0 and brace == 0 and angle == 0:
                assignment = j
                break
            elif value == ";" and paren == 0 and bracket == 0 and brace == 0:
                return None
            j += 1
        if assignment is None:
            return None
        rhs = assignment + 1
        r = rhs
        if r < n and tokens[r].text == "async":
            r += 1
        header_end_offset = tokens[assignment].end
        end_line: Optional[int] = None
        is_function = False

        if r < n and tokens[r].text == "function":
            is_function = True
            j = r + 1
            if j < n and tokens[j].text == "*":
                j += 1
            if j < n and tokens[j].kind == "ident":
                j += 1
            if j < n and tokens[j].text == "<":
                close_angle = _skip_angles(tokens, j)
                if close_angle is not None:
                    j = close_angle + 1
            if j >= n or tokens[j].text != "(":
                return None
            close_paren = _match_pair(tokens, j)
            if close_paren is None:
                return None
            body_idx = _find_next_top_level(tokens, close_paren + 1, {"{", ";"})
            if body_idx is None or tokens[body_idx].text != "{":
                return None
            end_idx = _brace_body_end(tokens, body_idx)
            if end_idx is None:
                return None
            end_line = tokens[end_idx].end_line
            header_end_offset = tokens[body_idx].start
        elif r < n and (
            (tokens[r].kind == "ident" and r + 1 < n and tokens[r + 1].text == "=>")
            or tokens[r].text == "("
        ):
            # Arrow function: ident => ... or (params) [: ReturnType] => ...
            arrow_idx: Optional[int] = None
            if tokens[r].kind == "ident" and r + 1 < n and tokens[r + 1].text == "=>":
                arrow_idx = r + 1
            else:
                close_paren = _match_pair(tokens, r)
                if close_paren is None:
                    return None
                j = close_paren + 1
                if j < n and tokens[j].text == ":":
                    # Skip the TypeScript return type up to the top-level '=>'.
                    p = b = c = a = 0
                    while j < n:
                        value = tokens[j].text
                        if value == "(":
                            p += 1
                        elif value == ")":
                            p = max(0, p - 1)
                        elif value == "[":
                            b += 1
                        elif value == "]":
                            b = max(0, b - 1)
                        elif value == "{":
                            c += 1
                        elif value == "}":
                            c = max(0, c - 1)
                        elif value == "<":
                            a += 1
                        elif value == ">" and a > 0:
                            a -= 1
                        elif value == "=>" and p == 0 and b == 0 and c == 0 and a == 0:
                            break
                        elif value == ";" and p == 0 and b == 0 and c == 0:
                            return None
                        j += 1
                if j < n and tokens[j].text == "=>":
                    arrow_idx = j
            if arrow_idx is None:
                return None
            is_function = True
            header_end_offset = tokens[arrow_idx].end
            after = arrow_idx + 1
            if after < n and tokens[after].text == "{":
                end_idx = _brace_body_end(tokens, after)
                if end_idx is None:
                    return None
                end_line = tokens[end_idx].end_line
            elif after < n:
                end_idx = _statement_end_index(tokens, after)
                end_line = tokens[end_idx].end_line
            else:
                end_line = tokens[arrow_idx].end_line
        if not is_function or end_line is None:
            return None
        is_test = bool(is_test_file and name.startswith("test"))
        return _Decl(
            symbol=name,
            signature=_js_signature(source, tokens[decl_start].start, header_end_offset, tokens[decl_start].start),
            anchor_line=tokens[decl_start].line,
            end_line=max(tokens[decl_start].line, end_line),
            test_id=f"{rel_file}::{name}" if is_test else None,
            is_test_target=is_test,
        )

    # class / object methods: [modifiers] name [<T>] (params) [: type] { ... }
    k = idx
    if tokens[k].kind != "ident" and tokens[k].text != "#":
        return None
    while k < n and tokens[k].kind == "ident" and tokens[k].text in _JS_METHOD_MODIFIERS:
        # Only consume a modifier when another identifier/hash still follows;
        # `get()` can itself be a method name.
        if k + 1 < n and (tokens[k + 1].kind == "ident" or tokens[k + 1].text == "#"):
            k += 1
            continue
        break
    private_prefix = ""
    if k < n and tokens[k].text == "#":
        private_prefix = "#"
        k += 1
    if k >= n or tokens[k].kind != "ident":
        return None
    name = private_prefix + tokens[k].text
    if name in _JS_RESERVED:
        return None
    k += 1
    if k < n and tokens[k].text == "?":
        k += 1
    if k < n and tokens[k].text == "<":
        close_angle = _skip_angles(tokens, k)
        if close_angle is None:
            return None
        k = close_angle + 1
    # Class field initialised with an arrow/function expression:
    # ``static make = (a) => { ... }`` or ``handler: Handler = async () => ...``.
    if k < n and tokens[k].text in ("=", ":"):
        eq: Optional[int] = None
        if tokens[k].text == "=":
            eq = k
        else:
            j = k + 1
            p = b = c = a = 0
            while j < n:
                value = tokens[j].text
                if value == "(":
                    p += 1
                elif value == ")":
                    p = max(0, p - 1)
                elif value == "[":
                    b += 1
                elif value == "]":
                    b = max(0, b - 1)
                elif value == "{":
                    c += 1
                elif value == "}":
                    c = max(0, c - 1)
                elif value == "<":
                    a += 1
                elif value == ">" and a > 0:
                    a -= 1
                elif value == "=" and p == 0 and b == 0 and c == 0 and a == 0:
                    eq = j
                    break
                elif value == ";" and p == 0 and b == 0 and c == 0:
                    break
                j += 1
        if eq is not None:
            parsed = _parse_js_callable_rhs(tokens, eq + 1, source)
            if parsed is not None:
                header_end_offset, end_idx = parsed
                is_test = bool(is_test_file and name.startswith("test"))
                return _Decl(
                    symbol=name,
                    signature=_js_signature(source, tokens[idx].start, header_end_offset, tokens[idx].start),
                    anchor_line=tokens[idx].line,
                    end_line=max(tokens[idx].line, tokens[end_idx].end_line),
                    test_id=f"{rel_file}::{name}" if is_test else None,
                    is_test_target=is_test,
                )
    if k >= n or tokens[k].text != "(":
        return None
    close_paren = _match_pair(tokens, k)
    if close_paren is None:
        return None
    j = close_paren + 1
    if j < n and tokens[j].text == ":":
        # Skip a TypeScript return type to the method body's opening brace.
        p = b = a = 0
        j += 1
        while j < n:
            value = tokens[j].text
            if value == "(":
                p += 1
            elif value == ")":
                p = max(0, p - 1)
            elif value == "[":
                b += 1
            elif value == "]":
                b = max(0, b - 1)
            elif value == "<":
                a += 1
            elif value == ">" and a > 0:
                a -= 1
            elif value == "{" and p == 0 and b == 0 and a == 0:
                break
            elif value == ";" and p == 0 and b == 0 and a == 0:
                return None
            j += 1
    if j >= n or tokens[j].text != "{":
        return None
    end_idx = _brace_body_end(tokens, j)
    if end_idx is None:
        return None
    signature = _js_signature(source, tokens[idx].start, tokens[j].start, tokens[idx].start)
    is_test = bool(is_test_file and name.startswith("test"))
    return _Decl(
        symbol=name,
        signature=signature,
        anchor_line=tokens[idx].line,
        end_line=max(tokens[idx].line, tokens[end_idx].end_line),
        test_id=f"{rel_file}::{name}" if is_test else None,
        is_test_target=is_test,
    )


def _scan_javascript(
    rel_file: str, source: str, result: ExtractionResult, finder: Pattern[str]
) -> None:
    lexed = _lex_js(source)
    for comment in lexed.unterminated:
        result.unterminated_comments.append(comment.start_line)
    is_test_file = _is_js_test_file(rel_file)
    tokens = lexed.tokens
    token_starts = [token.start for token in tokens]
    # Import bisect lazily to keep the public surface small.
    import bisect

    for group in _group_js_comments(lexed.comments):
        if not group:
            continue
        group_end = group[-1].end
        token_index = bisect.bisect_left(token_starts, group_end)
        decl: Optional[_Decl] = None
        if token_index < len(tokens):
            decl = _parse_js_decl(tokens, token_index, source, rel_file, is_test_file)
        start_line, end_line = _group_range(group)
        content = _comment_content_lines(group)
        _process_site(result, rel_file, is_test_file, decl, start_line, end_line, content, finder)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def scan_model_annotations(
    language: str,
    rel_file: str,
    source: str,
    id_pattern: PatternLike = DEFAULT_ID_PATTERN,
) -> ExtractionResult:
    """Extract polyglot annotations as structured :class:`ExtractionResult` hits.

    ``language`` accepts ``python``/``py``, ``javascript``/``js``/``jsx`` and
    ``typescript``/``ts``/``tsx`` (aliases are normalised in the result).
    ``rel_file`` is the repo-relative POSIX path used for test-location rules
    and stable Python test ids.  ``source`` is UTF-8 text (newlines are
    normalised; nothing is executed).  Requirement-ID existence is checked by
    the builder, so ``verifies`` may include IDs not yet known.
    Raises ``ValueError`` for non-polyglot languages.
    """
    family = language_family(language)
    if family == "c":
        raise ValueError(f"unsupported polyglot language: {language!r}")
    pattern = re.compile(id_pattern) if isinstance(id_pattern, str) else id_pattern
    finder = _id_finder(pattern)
    rel = _normalize_rel_file(rel_file)
    text = _normalize_newlines(str(source))
    result = ExtractionResult(language=canonical_language(language))
    if family == "python":
        _scan_python(rel, text, result, finder)
    else:
        _scan_javascript(rel, text, result, finder)
    return result


def extract_model_annotations(
    language: str,
    rel_file: str,
    source: str,
    id_pattern: PatternLike = DEFAULT_ID_PATTERN,
) -> Dict[str, Any]:
    """Extract polyglot ``@satisfies`` / ``@verifies`` annotations as a dict.

    Public JSON-like convenience wrapper around :func:`scan_model_annotations`;
    see the module docstring for the dictionary keys.
    """
    return scan_model_annotations(language, rel_file, source, id_pattern).as_dict()


__all__ = [
    "AnnotationHit",
    "EmptyHit",
    "ExtractionResult",
    "IssueHit",
    "TAG_PATTERN",
    "TAG_RE",
    "canonical_language",
    "extract_model_annotations",
    "is_python_test_file",
    "language_family",
    "scan_model_annotations",
]
