"""Small C/C++ lexer, ``@satisfies`` annotation reader and declaration anchor.

The lexer is deliberately a real scanner rather than a line-oriented regular
expression: comments are recognised only in lexical context, so ``"/* @"`` inside
a string or character literal is never mistaken for an annotation.  Comments are
attached to the next code declaration by a token-level declaration reader that
understands functions (definitions and prototypes), variables, typedefs,
struct/union/enum/class definitions and ``#define`` macros.

Relevant labels inside *any* comment (doc or ordinary) are the three Doxygen
spellings of the satisfies label -- at-sign, backslash, and ``at satisfies``
(exact patterns live in ``TAG_PATTERN`` below).

The value is the remainder of that physical comment line up to the next label.
Whitespace, commas and semicolons may separate several IDs.  One block may carry
several labels on different lines.  Each ID token yields one code location.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Lexer
# ---------------------------------------------------------------------------

_IDENT_START = re.compile(r"[A-Za-z_]")
_IDENT_CONT = re.compile(r"[A-Za-z0-9_$]")
_RAW_PREFIX = re.compile(r"(?:u8|u|U|L)?R\"")

#: Tags accepted in comments.  Kept deliberately small and exact (lower-case).
TAG_PATTERN = r"(?<![A-Za-z0-9_])(@satisfies|\\satisfies|at satisfies)(?![A-Za-z0-9_])"
TAG_RE = re.compile(TAG_PATTERN)


@dataclass
class Comment:
    kind: str  # "block" | "line"
    doc: bool
    start: int
    end: int
    start_line: int
    end_line: int
    text: str


@dataclass
class Token:
    kind: str  # ident | number | string | char | punct
    text: str
    start: int
    end: int
    line: int
    end_line: int


@dataclass
class LexResult:
    tokens: List[Token] = field(default_factory=list)
    comments: List[Comment] = field(default_factory=list)
    unterminated_comments: List[Comment] = field(default_factory=list)


def _skip_quoted(text: str, i: int, quote: str) -> int:
    """Return the offset just after a quoted literal starting at ``i``.

    Stops before an unescaped newline (malformed literal) so recovery is local.
    Backslash escapes the next character, including a newline continuation.
    """
    n = len(text)
    j = i + 1
    while j < n:
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == quote:
            return j + 1
        if ch == "\n":
            return j
        j += 1
    return n


def _raw_string_end(text: str, i: int) -> Optional[int]:
    """If a C++ raw string literal starts at ``i`` return its end offset."""
    match = _RAW_PREFIX.match(text, i)
    if not match:
        return None
    j = match.end()
    paren = text.find("(", j)
    if paren == -1 or paren - j > 16:
        return None
    delimiter = text[j:paren]
    if any(ch in delimiter for ch in " \t\r\n\\()"):
        return None
    terminator = ")" + delimiter + '"'
    end = text.find(terminator, paren + 1)
    if end == -1:
        return None
    return end + len(terminator)


def lex_c(source: str) -> LexResult:
    """Tokenize normalized source (``\\n`` line endings), retaining comments separately.

    The scanner is lenient with malformed C: unterminated comments run to EOF and
    are recorded in ``unterminated_comments`` for a warning; unterminated string
    and character literals stop at the newline.  It never raises on source text.

    @satisfies TW-LLR-145
    @satisfies TW-LLR-149
    """
    result = LexResult()
    text = source
    n = len(text)
    i = 0
    line = 1

    def add_token(kind: str, start: int, end: int, start_line: int, text_value: Optional[str] = None) -> None:
        value = text[start:end] if text_value is None else text_value
        result.tokens.append(Token(kind, value, start, end, start_line, start_line + value.count("\n")))

    while i < n:
        ch = text[i]
        if ch == "\n":
            line += 1
            i += 1
            continue
        if ch in " \t\r\f\v":
            i += 1
            continue

        # Comments -----------------------------------------------------------
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            start = i
            newline = text.find("\n", i + 2)
            end = n if newline == -1 else newline
            value = text[start:end]
            is_doc = value.startswith("///") or value.startswith("//!")
            result.comments.append(Comment("line", is_doc, start, end, line, line, value))
            i = end
            continue

        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            start = i
            search_from = i + 2
            # A block comment may itself start with a run of '*' (e.g. /***);
            # searching for the first '*/' is still correct because '**/' ends it.
            close = text.find("*/", search_from)
            if close == -1:
                end = n
                closed = False
            else:
                end = close + 2
                closed = True
            value = text[start:end]
            is_doc = value.startswith("/**") or value.startswith("/*!")
            comment = Comment("block", is_doc, start, end, line, line + value.count("\n"), value)
            result.comments.append(comment)
            if not closed:
                result.unterminated_comments.append(comment)
            i = end
            line += value.count("\n")
            continue

        # String and character literals -------------------------------------
        if ch == '"':
            end = _skip_quoted(text, i, '"')
            value = text[i:end]
            add_token("string", i, end, line)
            line += value.count("\n")
            i = end
            continue
        if ch == "'":
            end = _skip_quoted(text, i, "'")
            value = text[i:end]
            add_token("char", i, end, line)
            line += value.count("\n")
            i = end
            continue

        # Identifiers, including raw string prefixes ------------------------
        if _IDENT_START.match(ch):
            raw_end = _raw_string_end(text, i)
            if raw_end is not None:
                value = text[i:raw_end]
                add_token("string", i, raw_end, line)
                line += value.count("\n")
                i = raw_end
                continue
            j = i + 1
            while j < n and _IDENT_CONT.match(text[j]):
                j += 1
            add_token("ident", i, j, line)
            i = j
            continue

        # Preprocessing numbers ---------------------------------------------
        if ch.isdigit() or (ch == "." and i + 1 < n and text[i + 1].isdigit()):
            j = i + 1
            while j < n:
                cj = text[j]
                if cj.isalnum() or cj in "._'":
                    # exponent sign: 1e+10 / 0x1p-3
                    if cj in "+-" and j > i and text[j - 1] in "eEpP":
                        j += 1
                        continue
                    j += 1
                elif cj in "+-" and text[j - 1] in "eEpP":
                    j += 1
                else:
                    break
            add_token("number", i, j, line)
            i = j
            continue

        # Punctuation: one code point per token keeps declaration reading simple.
        add_token("punct", i, i + 1, line)
        i += 1

    return result


# ---------------------------------------------------------------------------
# Comment groups and annotation extraction
# ---------------------------------------------------------------------------


@dataclass
class CommentGroup:
    """A block comment, or a run of line comments on consecutive physical lines."""

    kind: str
    doc: bool
    comments: List[Comment]

    @property
    def start_line(self) -> int:
        return self.comments[0].start_line

    @property
    def end_line(self) -> int:
        return self.comments[-1].end_line

    @property
    def start(self) -> int:
        return self.comments[0].start

    @property
    def end(self) -> int:
        return self.comments[-1].end


def group_comments(comments: Sequence[Comment]) -> List[CommentGroup]:
    """Merge contiguous ``//`` comments into groups; each block comment stays one group.

    @satisfies TW-LLR-145
    """
    groups: List[CommentGroup] = []
    for comment in comments:
        if (
            comment.kind == "line"
            and groups
            and groups[-1].kind == "line"
            and groups[-1].end_line + 1 == comment.start_line
        ):
            # Only join lines that are physically consecutive with nothing else
            # between them; the lexer's line numbers guarantee adjacency.
            groups[-1].comments.append(comment)
        else:
            groups.append(CommentGroup(comment.kind, comment.doc, [comment]))
    return groups


@dataclass
class Annotation:
    """One ``tag -> requirement ID`` occurrence inside a comment group."""

    tag: str  # "@satisfies" | "\\satisfies" | "at satisfies"
    requirement_id: str
    raw_value: str
    tag_line: int
    evidence: str


@dataclass
class EmptySatisfies:
    """A recognised label whose value contained no valid requirement ID."""

    tag: str
    tag_line: int
    raw_value: str


@dataclass
class GroupAnnotations:
    annotations: List[Annotation] = field(default_factory=list)
    empty: List[EmptySatisfies] = field(default_factory=list)


_BLOCK_OPEN = re.compile(r"^/\*+!?")
_BLOCK_DECORATION = re.compile(r"^[ \t]*\*+!?/?")
_LINE_PREFIX = re.compile(r"^[ \t]*//+!?/?")


def _content_lines(group: CommentGroup) -> List[Tuple[int, str]]:
    """Return ``(physical_line, cleaned_content)`` pairs for one comment group."""
    result: List[Tuple[int, str]] = []
    if group.kind == "block":
        comment = group.comments[0]
        raw_lines = comment.text.split("\n")
        last = len(raw_lines) - 1
        for index, raw in enumerate(raw_lines):
            content = raw
            if index == 0:
                content = _BLOCK_OPEN.sub("", content, count=1)
            else:
                content = _BLOCK_DECORATION.sub("", content, count=1)
            if index == last:
                # Remove the closing delimiter (possibly with trailing spaces).
                content = re.sub(r"\*/[ \t]*$", "", content)
            result.append((comment.start_line + index, content))
    else:
        for comment in group.comments:
            raw = comment.text
            content = _LINE_PREFIX.sub("", raw, count=1)
            result.append((comment.start_line, content))
    return result


def _id_finder(pattern: re.Pattern[str]) -> re.Pattern[str]:
    """Wrap a configured token pattern with identifier boundaries."""
    return re.compile(r"(?<![A-Za-z0-9_-])(?:" + pattern.pattern + r")(?![A-Za-z0-9_-])")


def extract_annotations(group: CommentGroup, id_pattern: re.Pattern[str]) -> GroupAnnotations:
    """Read every relevant label in a logical comment group.

    The value of a label is the rest of its physical line, cut short at the next
    recognised label (so ``@satisfies A @satisfies B`` on one line is two tags).
    Only ID tokens in that value are consequential; other words are ignored when
    at least one valid ID exists.

    @satisfies TW-LLR-146
    """
    out = GroupAnnotations()
    finder = _id_finder(id_pattern)
    for line_no, content in _content_lines(group):
        tag_matches = list(TAG_RE.finditer(content))
        if not tag_matches:
            continue
        for position, match in enumerate(tag_matches):
            tag = match.group(1)
            value_end = tag_matches[position + 1].start() if position + 1 < len(tag_matches) else len(content)
            raw_segment = content[match.end():value_end]
            ids = list(finder.finditer(raw_segment))
            if not ids:
                out.empty.append(EmptySatisfies(tag=tag, tag_line=line_no, raw_value=raw_segment.strip()))
                continue
            for id_match in ids:
                rid = id_match.group(0)
                out.annotations.append(
                    Annotation(
                        tag=tag,
                        requirement_id=rid,
                        raw_value=rid,
                        tag_line=line_no,
                        evidence=f"{tag} {rid}",
                    )
                )
    return out


# ---------------------------------------------------------------------------
# Declaration anchor reader
# ---------------------------------------------------------------------------

_PAIRS = {"(": ")", "[": "]", "{": "}"}

#: Words that may trail a function declarator's parameter list.
_FUNCTION_SUFFIX_WORDS = {
    "const",
    "volatile",
    "noexcept",
    "override",
    "final",
    "mutable",
    "throw",
    "requires",
    "try",
    "&",
    "&&",
}
_GROUP_SUFFIX_WORDS = {"noexcept", "throw", "requires", "alignas", "__attribute__", "__declspec", "decltype"}
_ATTRIBUTE_WORDS = {"__attribute__", "__declspec", "alignas", "__asm__", "asm"}

# A broad keyword set used only to avoid calling a keyword a symbol name.
_KEYWORDS = {
    "auto", "break", "case", "char", "const", "continue", "default", "do", "double",
    "else", "enum", "extern", "float", "for", "goto", "if", "inline", "int", "long",
    "register", "restrict", "return", "short", "signed", "sizeof", "static", "struct",
    "switch", "typedef", "union", "unsigned", "void", "volatile", "while", "_Bool",
    "_Complex", "_Imaginary", "_Alignas", "_Alignof", "_Atomic", "_Generic",
    "_Noreturn", "_Static_assert", "_Thread_local", "alignas", "alignof", "and",
    "and_eq", "asm", "bitand", "bitor", "bool", "catch", "char8_t", "char16_t",
    "char32_t", "class", "compl", "concept", "consteval", "constexpr", "constinit",
    "const_cast", "co_await", "co_return", "co_yield", "decltype", "delete",
    "dynamic_cast", "explicit", "export", "false", "friend", "mutable", "namespace",
    "new", "noexcept", "not", "not_eq", "nullptr", "operator", "or", "or_eq",
    "private", "protected", "public", "reinterpret_cast", "requires", "static_assert",
    "static_cast", "template", "this", "thread_local", "throw", "true", "try",
    "typeid", "typename", "using", "virtual", "wchar_t", "xor", "xor_eq", "override",
    "final", "import", "module", "transaction_safe", "transaction_safe_dynamic",
    "__attribute__", "__declspec", "__typeof__", "__extension__", "__inline",
    "__inline__", "__restrict", "__restrict__", "__asm__", "__asm", "__volatile__",
    "far", "near",
}

_STATEMENT_KEYWORDS = {
    "if", "else", "for", "while", "do", "switch", "case", "default", "return", "goto",
    "break", "continue", "try", "catch", "throw", "namespace", "using", "public",
    "private", "protected", "static_assert", "asm", "__asm__", "delete", "new",
    "co_return", "co_yield", "co_await",
}
_TYPE_KEYWORDS = {"struct", "union", "enum", "class"}

# Declaration-specifier vocabulary used to tell a real declaration header from
# an ordinary expression statement.  This is intentionally conservative: an
# annotation before a statement must never invent a variable/function anchor.
_DECL_TYPE_WORDS = {
    "void", "char", "short", "int", "long", "float", "double", "signed", "unsigned",
    "_Bool", "_Complex", "_Imaginary", "wchar_t", "char8_t", "char16_t", "char32_t",
    "bool", "auto", "struct", "union", "enum", "class", "typename", "decltype",
    "typeof", "__typeof__", "__typeof", "__auto_type", "_Float16", "_Float32",
    "_Float64", "_Float128", "__int128", "__signed__",
}
_DECL_NON_TYPE_WORDS = {
    "typedef", "extern", "static", "thread_local", "_Thread_local", "register",
    "inline", "__inline", "__inline__", "__extension__", "constexpr", "consteval",
    "constinit", "explicit", "friend", "virtual", "mutable", "const", "volatile",
    "restrict", "__restrict", "__restrict__", "__volatile__", "__volatile",
    "__thread", "export",
}
_DECL_SPECIFIER_WORDS = _DECL_TYPE_WORDS | _DECL_NON_TYPE_WORDS
_DECL_CALL_TYPE_WORDS = {"decltype", "typeof", "__typeof__", "__typeof"}
_DECL_ATTRIBUTE_CALL_WORDS = {
    "__attribute__", "__attribute", "__declspec", "alignas", "__declspec",
}


@dataclass
class Declaration:
    symbol: str
    signature: str
    anchor_line: int
    end_line: int
    anchor_offset: int
    end_offset: int
    #: True when the declaration prefix contains an explicit specifier keyword
    #: (built-in type, storage/cv keyword, typedef, attribute, ...).
    explicit_type_evidence: bool = True
    #: True for pointer/reference syntax in a prefix with no explicit keyword:
    #: top-level this is a valid declaration, but inside a function body the
    #: same tokens can be an ordinary multiplication/logical expression.
    pointer_ambiguous: bool = False


def _match_group(tokens: Sequence[Token], index: int) -> Optional[int]:
    """Index of the token closing the bracket opened at ``index``, or None."""
    if index >= len(tokens):
        return None
    opening = tokens[index].text
    closing = _PAIRS.get(opening)
    if closing is None:
        return None
    depth = 0
    for j in range(index, len(tokens)):
        text = tokens[j].text
        if text == opening:
            depth += 1
        elif text == closing:
            depth -= 1
            if depth == 0:
                return j
    return None


def _top_level_positions(tokens: Sequence[Token], start: int, end: int) -> Tuple[Optional[int], List[int], List[int]]:
    """Find the first top-level ``{``/``;`` boundary plus ``=`` and ``,`` positions before it."""
    paren = bracket = 0
    boundary: Optional[int] = None
    equals: List[int] = []
    commas: List[int] = []
    i = start
    while i < end:
        text = tokens[i].text
        if text == "(":
            paren += 1
        elif text == ")":
            paren = max(0, paren - 1)
        elif text == "[":
            bracket += 1
        elif text == "]":
            bracket = max(0, bracket - 1)
        elif paren == 0 and bracket == 0:
            if text in ("{", ";"):
                boundary = i
                break
            if text == "=":
                equals.append(i)
            elif text == ",":
                commas.append(i)
        i += 1
    return boundary, equals, commas


def _function_declarator(tokens: Sequence[Token], h_start: int, h_end: int) -> Optional[Tuple[int, int, int]]:
    """Recognise ``... name(params) suffix`` in a header.

    Returns ``(name_index, qualified_name_start, parameter_open_index)`` or None.
    """
    # A single top-level ':' introduces a C++ constructor member-initialiser
    # list; it is not part of the declarator.  Pairs of ':' belong to a
    # qualified name such as Alert::update and are kept.
    colon_cut: Optional[int] = None
    depth = 0
    for k in range(h_start, h_end):
        text = tokens[k].text
        if text in ("(", "["):
            depth += 1
        elif text in (")", "]"):
            depth = max(0, depth - 1)
        elif depth == 0 and text == ":":
            previous_colon = k - 1 >= h_start and tokens[k - 1].text == ":"
            next_colon = k + 1 < h_end and tokens[k + 1].text == ":"
            if not previous_colon and not next_colon:
                colon_cut = k
                break
    if colon_cut is not None:
        h_end = colon_cut

    # Top-level parenthesised groups in the header.
    groups: List[Tuple[int, int]] = []
    i = h_start
    while i < h_end:
        if tokens[i].text == "(":
            close = _match_group(tokens, i)
            if close is None or close >= h_end:
                break
            groups.append((i, close))
            i = close + 1
            continue
        i += 1
    if not groups:
        return None

    # Top-level '=' positions (not inside parentheses/brackets).
    top_equals: List[int] = []
    paren = bracket = 0
    for k in range(h_start, h_end):
        text = tokens[k].text
        if text == "(":
            paren += 1
        elif text == ")":
            paren = max(0, paren - 1)
        elif text == "[":
            bracket += 1
        elif text == "]":
            bracket = max(0, bracket - 1)
        elif paren == 0 and bracket == 0 and text == "=":
            top_equals.append(k)

    for open_idx, close_idx in reversed(groups):
        if open_idx - 1 < h_start:
            continue
        name_token = tokens[open_idx - 1]
        if name_token.kind != "ident" or name_token.text in _KEYWORDS:
            continue
        if name_token.text in _GROUP_SUFFIX_WORDS or name_token.text in _FUNCTION_SUFFIX_WORDS:
            continue
        if any(eq < open_idx for eq in top_equals):
            continue
        # The text between name and '(' must be empty (the immediate preceding
        # token is the name).  A qualified name is handled below.
        if not _valid_function_suffix(tokens, close_idx + 1, h_end):
            continue
        name_idx = open_idx - 1
        start_idx = name_idx
        # Qualified name: ns::Class::method, ~Class::~Class.  The lexer emits
        # punctuation one code point at a time, so '::' is two ':' tokens.
        while True:
            if start_idx - 1 >= h_start and tokens[start_idx - 1].text == "~":
                start_idx -= 1
            if (
                start_idx - 3 >= h_start
                and tokens[start_idx - 1].text == ":"
                and tokens[start_idx - 2].text == ":"
                and tokens[start_idx - 3].kind == "ident"
            ):
                start_idx -= 3
                continue
            break
        symbol = "".join(t.text for t in tokens[start_idx:name_idx + 1])
        return name_idx, start_idx, open_idx
    return None


def _valid_function_suffix(tokens: Sequence[Token], k: int, h_end: int) -> bool:
    """Whether tokens ``[k, h_end)`` may legally follow a parameter list."""
    while k < h_end:
        text = tokens[k].text
        if text in ("&", "&&", "..."):
            k += 1
            continue
        if text == "[":
            # C++ [[attribute]] or array of a function? Attributes only here.
            close = _match_group(tokens, k)
            if close is None or close >= h_end:
                return False
            k = close + 1
            continue
        if text == "-" and k + 1 < h_end and tokens[k + 1].text == ">":
            # Trailing return type: accept any remaining type tokens (balanced).
            return k + 2 < h_end
        if text == "=":
            # = 0, = default, = delete (pure virtual / special members)
            rest = [t.text for t in tokens[k + 1:h_end]]
            return rest in (["0"], ["default"], ["delete"])
        if text == ":":
            # Constructor member-initialiser list; only valid before a '{' body.
            # The caller decides whether the boundary was a brace.  We accept it
            # here and let the caller verify boundary kind when needed.
            return k + 1 < h_end and tokens[k + 1].text != ":"
        if tokens[k].kind == "ident":
            if text in _FUNCTION_SUFFIX_WORDS or text in _GROUP_SUFFIX_WORDS or text in _ATTRIBUTE_WORDS:
                k += 1
                if k < h_end and tokens[k].text == "(":
                    close = _match_group(tokens, k)
                    if close is None or close >= h_end:
                        return False
                    k = close + 1
                continue
            # Possibly a macro attribute with parentheses, e.g. REQUIRES_NO_THROW.
            if k + 1 < h_end and tokens[k + 1].text == "(":
                close = _match_group(tokens, k + 1)
                if close is None or close >= h_end:
                    return False
                k = close + 1
                continue
            return False
        return False
    return True


def _normalize_raw(source: str, start_offset: int, end_offset: int) -> str:
    return " ".join(source[start_offset:end_offset].split())


def _directive_end_line(source_lines: Sequence[str], start_line: int) -> int:
    """Last physical line of a preprocessor directive beginning at ``start_line`` (1-based)."""
    index = start_line - 1
    last = index
    while index < len(source_lines):
        last = index
        stripped = source_lines[index].rstrip()
        if stripped.endswith("\\"):
            index += 1
            continue
        break
    return last + 1


def _parse_macro(tokens: Sequence[Token], source: str, start: int, source_lines: Sequence[str]) -> Optional[Declaration]:
    if start + 2 >= len(tokens) or tokens[start].text != "#" or tokens[start + 1].text != "define":
        return None
    name_token = tokens[start + 2]
    if name_token.kind != "ident":
        return None
    end_line = _directive_end_line(source_lines, tokens[start].line)
    raw = "\n".join(source_lines[tokens[start].line - 1:end_line])
    signature = " ".join(raw.replace("\\\n", " ").split())
    return Declaration(
        symbol=name_token.text,
        signature=signature,
        anchor_line=tokens[start].line,
        end_line=end_line,
        anchor_offset=tokens[start].start,
        end_offset=len(raw) + tokens[start].start,
    )


def _variable_declarator_name(tokens: Sequence[Token], h_start: int, limit: int) -> Optional[int]:
    """Heuristic name picker for variables / typedef aliases before initializer or ``;``."""
    # Function-pointer style: last top-level (...) group containing '*' before limit.
    i = h_start
    last_star_ident: Optional[int] = None
    while i < limit:
        if tokens[i].text == "(":
            close = _match_group(tokens, i)
            if close is not None and close < limit:
                inner = tokens[i + 1:close]
                if any(t.text == "*" for t in inner):
                    # pick the identifier immediately following the last '*' in this group
                    star_at = max(k for k, t in enumerate(inner) if t.text == "*")
                    for k in range(star_at + 1, len(inner)):
                        if inner[k].kind == "ident" and inner[k].text not in _KEYWORDS:
                            last_star_ident = i + 1 + k
                            break
                    if last_star_ident is not None:
                        i = close + 1
                        continue
        i += 1
    if last_star_ident is not None:
        return last_star_ident

    # Stop at the first top-level '[' (array declarator), ':' (bitfield), ','
    # (further declarators), or '=' (initializer).
    paren = bracket = 0
    stop = limit
    for k in range(h_start, limit):
        text = tokens[k].text
        if text == "(":
            paren += 1
        elif text == ")":
            paren = max(0, paren - 1)
        elif text == "[":
            if paren == 0 and bracket == 0:
                stop = k
                break
            bracket += 1
        elif text == "]":
            bracket = max(0, bracket - 1)
        elif paren == 0 and bracket == 0 and text in (":", ","):
            stop = k
            break
    candidate: Optional[int] = None
    for k in range(h_start, stop):
        if tokens[k].kind == "ident" and tokens[k].text not in _KEYWORDS:
            candidate = k
    # If the only candidate sits inside a parenthesised group it is likely a
    # macro attribute or expression; still better than no symbol.
    return candidate


def _skip_balanced_angles(tokens: Sequence[Token], index: int, end: int) -> Optional[int]:
    """Index just after a ``<...>`` template group starting at ``index`` (nested angles allowed)."""
    if index >= end or tokens[index].text != "<":
        return None
    depth = 0
    j = index
    while j < end:
        text = tokens[j].text
        if text == "<":
            depth += 1
        elif text == ">":
            depth -= 1
            if depth == 0:
                return j + 1
        elif text in (";", "{", "}", "=", "(") and depth > 0:
            # Parentheses can occur inside template arguments (e.g. sizeof(T)); only
            # reject obvious statement/initializer terminators here.
            if text != "(":
                return None
        j += 1
    return None


def _valid_declaration_prefix(tokens: Sequence[Token], start: int, end: int) -> bool:
    """Whether ``tokens[start:end]`` can be a declaration-specifier / return-type prefix.

    This is the core defence against mis-anchoring annotations to ordinary
    expression statements.  A bare call such as ``helper();`` or ``LOG("hi");``
    has an empty prefix; ``obj.reset();`` has a ``.`` in its prefix; ``x = 1;``
    has no type specifier at all.  All of those are rejected here.  What is
    accepted is a declaration-like prefix: at least one type atom (built-in type
    keyword, ``struct``/``enum``/..., or a user-defined type identifier), plus
    storage/cv qualifiers, pointer/reference markers, qualified names,
    templates, ``extern "C"`` and attribute/``decltype`` groups.

    The check is syntactic and deliberately conservative.  C's classic
    lexer-hack ambiguity (``a * b;`` can be a multiplication statement or a
    pointer declaration if ``a`` names a type) cannot be resolved without a
    type table; ambiguous token sequences are treated as declarations only
    when they really match declaration grammar.

    @satisfies TW-LLR-148
    """
    if end <= start:
        return False
    type_atoms = 0
    saw_extern = False
    i = start
    while i < end:
        tok = tokens[i]
        if tok.kind == "ident":
            text = tok.text
            if text == "template":
                j = _skip_balanced_angles(tokens, i + 1, end)
                if j is None:
                    return False
                i = j
                continue
            if text in _DECL_ATTRIBUTE_CALL_WORDS or text in _DECL_CALL_TYPE_WORDS:
                if i + 1 >= end or tokens[i + 1].text != "(":
                    return False
                close = _match_group(tokens, i + 1)
                if close is None or close >= end:
                    return False
                if text in _DECL_CALL_TYPE_WORDS:
                    type_atoms += 1
                i = close + 1
                continue
            if text in _DECL_SPECIFIER_WORDS:
                if text == "extern":
                    saw_extern = True
                if text in _DECL_TYPE_WORDS:
                    type_atoms += 1
                i += 1
                continue
            if text in _KEYWORDS or text in _STATEMENT_KEYWORDS:
                return False
            # An identifier that is not a reserved word is a plausible typedef /
            # class / namespace component in a declaration specifier.
            type_atoms += 1
            i += 1
            continue
        if tok.kind == "string":
            if saw_extern:
                i += 1
                continue
            return False
        text = tok.text
        if text in ("*", "&"):
            i += 1
            continue
        if text == ":":
            if i + 1 < end and tokens[i + 1].text == ":":
                i += 2
                continue
            return False
        if text == "<":
            j = _skip_balanced_angles(tokens, i, end)
            if j is None:
                return False
            i = j
            continue
        # Any other punctuation (=, +, -, ., ->, ++, (, ?, [, etc.) is not part
        # of a declaration-specifier prefix.  Attribute/template groups with
        # parentheses or commas were already skipped as balanced units above.
        return False
    return type_atoms > 0


def _valid_variable_declarator_prefix(tokens: Sequence[Token], start: int, name_idx: int) -> bool:
    """Validate the prefix before a variable/typedef/function-pointer declarator name."""
    if name_idx <= start:
        return False
    if _valid_declaration_prefix(tokens, start, name_idx):
        return True
    # Parenthesised pointer declarator: ``static int (*handler)(int)``,
    # ``typedef void (*callback_t)(int)``.  Only '*'/'&' plus cv qualifiers may
    # sit between the opening '(' and the name, and a '*' must be present.
    for open_idx in range(name_idx - 1, start - 1, -1):
        if tokens[open_idx].text != "(":
            continue
        between = [t.text for t in tokens[open_idx + 1:name_idx]]
        pointer_ok = bool(between) and "*" in between and all(
            t in {"*", "&", "const", "volatile", "restrict", "__restrict", "__restrict__"} for t in between
        )
        return pointer_ok and _valid_declaration_prefix(tokens, start, open_idx)
    return False


def _prefix_evidence(tokens: Sequence[Token], start: int, end: int) -> Tuple[bool, bool]:
    """Return ``(has_explicit_specifier_keyword, ambiguous_pointer_syntax)`` for a prefix."""
    prefix = tokens[start:end]
    explicit = any(t.text in _DECL_SPECIFIER_WORDS for t in prefix)
    pointer = any(t.text in ("*", "&") for t in prefix)
    return explicit, bool(pointer and not explicit)


def _function_prefix_is_valid(
    tokens: Sequence[Token], start: int, name_idx: int, name_start: int, terminator: str
) -> bool:
    if name_start > start:
        return _valid_declaration_prefix(tokens, start, name_start)
    # Out-of-line constructor/destructor definitions have no return type:
    #   Foo::Foo(int x) : ... { ... }      ns::Foo::~Foo() { ... }
    preview = "".join(t.text for t in tokens[name_start:name_idx + 1])
    parts = preview.replace("~", "").split("::")
    return bool(
        terminator == "{"
        and len(parts) >= 2
        and all(parts)
        and (
            (len(parts[-1]) > 0 and parts[-1] == parts[-2] and parts[-1][0].isalpha())
            or preview.startswith("~")
        )
    )


def parse_declaration(tokens: Sequence[Token], source: str, start: int, source_lines: Optional[Sequence[str]] = None) -> Optional[Declaration]:
    """Read the declaration beginning at token index ``start``.

    Returns None when the token stream at ``start`` does not look like a
    declaration this small reader can name.  The caller reports such an
    annotation as unattached.

    @satisfies TW-LLR-147
    """
    if source_lines is None:
        source_lines = source.split("\n")
    n = len(tokens)
    if start < 0 or start >= n:
        return None

    # Skip non-defining preprocessor lines that may sit between docs and the
    # declaration (#ifdef, #endif, ...).  #define itself is a declaration.
    while start < n and tokens[start].text == "#":
        if start + 1 < n and tokens[start + 1].text == "define":
            return _parse_macro(tokens, source, start, source_lines)
        line = tokens[start].line
        end_line = _directive_end_line(source_lines, line)
        j = start
        while j < n and tokens[j].line <= end_line:
            j += 1
        start = j
    if start >= n:
        return None

    first = tokens[start]
    if first.kind != "ident" or first.text in _STATEMENT_KEYWORDS:
        return None

    boundary, equals, _commas = _top_level_positions(tokens, start, n)
    if boundary is None:
        return None
    terminator = tokens[boundary].text
    header_end = boundary

    func = _function_declarator(tokens, start, header_end)
    if func is not None:
        name_idx_candidate, name_start_candidate, _param_open_candidate = func
        if not _function_prefix_is_valid(
            tokens, start, name_idx_candidate, name_start_candidate, terminator
        ):
            func = None

    if terminator == "{" and func is not None:
        # Function definition (possibly with ctor initialiser list or trailing
        # qualifiers).  If ':' appears before the parameter list it is a
        # bit-field-ish construct rather than a normal function; ignore.
        name_idx, name_start, _param_open = func
        close_body = _match_group(tokens, boundary)
        if close_body is None:
            return None
        symbol = "".join(t.text for t in tokens[name_start:name_idx + 1])
        signature = _normalize_raw(source, first.start, tokens[boundary - 1].end)
        explicit, pointer_ambiguous = _prefix_evidence(tokens, start, name_start)
        # Constructor initializer list is part of the raw header; normalise it.
        return Declaration(
            symbol=symbol,
            signature=signature,
            anchor_line=first.line,
            end_line=tokens[close_body].end_line,
            anchor_offset=first.start,
            end_offset=tokens[close_body].end,
            explicit_type_evidence=explicit,
            pointer_ambiguous=pointer_ambiguous,
        )

    if terminator == ";" and func is not None:
        name_idx, name_start, _param_open = func
        symbol = "".join(t.text for t in tokens[name_start:name_idx + 1])
        signature = _normalize_raw(source, first.start, tokens[boundary - 1].end)
        explicit, pointer_ambiguous = _prefix_evidence(tokens, start, name_start)
        return Declaration(
            symbol, signature, first.line, tokens[boundary].line, first.start, tokens[boundary].end,
            explicit_type_evidence=explicit, pointer_ambiguous=pointer_ambiguous,
        )

    # Type definitions: struct/union/enum/class ... { ... } [alias] ;
    type_word_index = None
    if terminator == "{" and not equals:
        depth = 0
        for k in range(start, boundary):
            text = tokens[k].text
            if text in ("(", "["):
                depth += 1
            elif text in (")", "]"):
                depth = max(0, depth - 1)
            elif depth == 0 and text in _TYPE_KEYWORDS:
                type_word_index = k
                break
    if type_word_index is not None:
        close = _match_group(tokens, boundary)
        if close is None:
            return None
        # End at the following semicolon when present (struct {...} var;).
        end_idx = close
        k = close + 1
        while k < n and tokens[k].text != ";":
            if tokens[k].text in ("(", "[", "{"):
                skip = _match_group(tokens, k)
                if skip is not None:
                    k = skip + 1
                    continue
            k += 1
        if k < n and tokens[k].text == ";":
            end_idx = k
        # Alias or variable after the closing brace?
        alias_idx: Optional[int] = None
        paren = 0
        k = close + 1
        while k < end_idx:
            text = tokens[k].text
            if text == "(":
                paren += 1
            elif text == ")":
                paren = max(0, paren - 1)
            elif paren == 0 and tokens[k].kind == "ident" and tokens[k].text not in _KEYWORDS:
                alias_idx = k
                break
            k += 1
        if alias_idx is not None:
            symbol = tokens[alias_idx].text
        else:
            k = type_word_index + 1
            while k < boundary and (tokens[k].kind != "ident" or tokens[k].text in _KEYWORDS):
                k += 1
            if k >= boundary:
                return None
            symbol = tokens[k].text
        signature = _normalize_raw(source, first.start, tokens[boundary - 1].end)
        return Declaration(
            symbol=symbol,
            signature=signature,
            anchor_line=first.line,
            end_line=tokens[end_idx].end_line,
            anchor_offset=first.start,
            end_offset=tokens[end_idx].end,
        )

    # Variable / typedef-alias declaration, optionally with a brace initializer.
    limit = equals[0] if equals else boundary
    if limit <= start:
        return None
    name_idx = _variable_declarator_name(tokens, start, limit)
    if name_idx is None:
        return None
    if not _valid_variable_declarator_prefix(tokens, start, name_idx):
        return None
    symbol = tokens[name_idx].text
    sig_end = tokens[limit - 1].end if limit > start else tokens[boundary - 1].end
    signature = _normalize_raw(source, first.start, sig_end)
    if not signature:
        return None
    explicit, pointer_ambiguous = _prefix_evidence(tokens, start, name_idx)
    if terminator == ";":
        return Declaration(
            symbol, signature, first.line, tokens[boundary].line, first.start, tokens[boundary].end,
            explicit_type_evidence=explicit, pointer_ambiguous=pointer_ambiguous,
        )
    close = _match_group(tokens, boundary)
    if close is None:
        return None
    end_idx = close
    # Optional trailing ';' after a brace initializer.
    if close + 1 < n and tokens[close + 1].text == ";":
        end_idx = close + 1
    return Declaration(
        symbol, signature, first.line, tokens[end_idx].end_line, first.start, tokens[end_idx].end,
        explicit_type_evidence=explicit, pointer_ambiguous=pointer_ambiguous,
    )


def _brace_opens_scope_only(tokens: Sequence[Token], start: int, brace: int, parent_executable: bool) -> bool:
    """Whether a ``{`` inherits its parent's executable/non-executable nature.

    Namespace / class / struct / union / enum / extern-"C" braces are scope
    containers, not executable bodies.  Every other non-function brace (control
    blocks, lambdas, initializers) is treated conservatively as executable.
    """
    if parent_executable:
        return True
    header = tokens[start:brace]
    candidate = _function_declarator(tokens, start, brace)
    if candidate is not None:
        name_idx, name_start, _param_open = candidate
        if _function_prefix_is_valid(tokens, start, name_idx, name_start, "{"):
            return False  # a real function body is executable
    if any(t.text in ("namespace", "class", "struct", "union", "enum") for t in header):
        return True
    if len(header) == 2 and header[0].text == "extern" and header[1].kind == "string":
        return True
    return False


def in_function_body(tokens: Sequence[Token], token_index: int) -> bool:
    """Whether ``tokens[token_index]`` lies inside an executable (function) body.

    Used as a second line of defence against the classic C lexer-hack ambiguity
    ``a * b;``: at file scope that token sequence can be a declaration, but
    inside a function body an annotation before it must not steal coverage.
    """
    stack: List[bool] = []
    limit = max(0, min(token_index, len(tokens)))
    for index in range(limit):
        text = tokens[index].text
        if text == "{":
            parent = stack[-1] if stack else False
            container = _brace_opens_scope_only(tokens, _header_start(tokens, index), index, parent)
            stack.append(parent or not container)
        elif text == "}" and stack:
            stack.pop()
    return bool(stack and stack[-1])


def _header_start(tokens: Sequence[Token], boundary: int) -> int:
    """First token after the previous top-level ``;``/``{``/``}`` before ``boundary``."""
    k = boundary - 1
    while k >= 0 and tokens[k].text not in (";", "{", "}"):
        k -= 1
    return k + 1


def next_code_token(tokens: Sequence[Token], after_offset: int) -> int:
    """Index of the first code token starting at/after ``after_offset`` (binary search)."""
    lo, hi = 0, len(tokens)
    while lo < hi:
        mid = (lo + hi) // 2
        if tokens[mid].start < after_offset:
            lo = mid + 1
        else:
            hi = mid
    return lo


__all__ = [
    "Annotation",
    "Comment",
    "CommentGroup",
    "Declaration",
    "EmptySatisfies",
    "GroupAnnotations",
    "LexResult",
    "TAG_RE",
    "Token",
    "extract_annotations",
    "group_comments",
    "in_function_body",
    "lex_c",
    "next_code_token",
    "parse_declaration",
]
