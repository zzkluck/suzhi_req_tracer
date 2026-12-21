"""Non-normative code-context title hints for unknown code references.

A hint comes from the Doxygen ``@brief`` that documents the annotated code symbol
(when the evidence model carries ``codeContents``), otherwise from the symbol name.
It is *code context only*: it is never a DOORS title, never requirement text and
never evidence that a requirement exists or is approved.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional, Tuple

_BRIEF_START_RE = re.compile(r"[@\\]brief[ \t]+(.*)$")
_TAG_START_RE = re.compile(r"^[ \t]*[@\\][A-Za-z]")
_MAX_HINT = 300


def _normalize(text: str) -> str:
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > _MAX_HINT:
        text = text[: _MAX_HINT - 1].rstrip() + "…"
    return text


def _brief_from_code(code: str, anchor_line: int) -> Optional[str]:
    lines = code.splitlines()
    if anchor_line < 1 or anchor_line > len(lines):
        return None
    anchor_idx = anchor_line - 1
    end_idx = None
    lower = max(0, anchor_idx - 80)
    for j in range(anchor_idx - 1, lower - 1, -1):
        if "*/" in lines[j]:
            end_idx = j
            break
    if end_idx is None:
        return None
    # Only trivia (blank lines / preprocessor lines) may sit between the block
    # comment and the declaration line; otherwise the comment belongs elsewhere.
    for j in range(end_idx + 1, anchor_idx):
        s = lines[j].strip()
        if s and not s.startswith("#"):
            return None
    start_idx = None
    for j in range(end_idx, lower - 1, -1):
        if "/**" in lines[j] or "/*!" in lines[j]:
            start_idx = j
            break
        if "/*" in lines[j]:
            return None
    if start_idx is None:
        return None
    block = lines[start_idx : end_idx + 1]
    cleaned = []
    for k, raw in enumerate(block):
        s = raw.strip()
        if s.startswith("/**"):
            s = s[3:]
        elif s.startswith("/*!"):
            s = s[3:]
        elif s.startswith("/*"):
            s = s[2:]
        if s.endswith("*/"):
            s = s[:-2]
        s = re.sub(r"^[ \t]*\*+[ \t]?", "", s)
        cleaned.append(s)
    # Re-split the block on Doxygen tag starts so a brief may span lines and stop
    # at the next tag.
    buf = ""
    collecting = False
    found = False
    for s in cleaned:
        if _TAG_START_RE.match(s):
            m = _BRIEF_START_RE.match(s.strip())
            if m:
                if found:
                    break
                collecting = True
                found = True
                buf += " " + m.group(1)
            elif collecting:
                break
            else:
                collecting = False
        elif collecting:
            buf += " " + s
    text = _normalize(buf)
    return text or None


def title_hint_for(model: Dict[str, Any], loc: Dict[str, Any]) -> Tuple[Optional[str], str]:
    """Return (hint text, origin). origin is doxygen_brief | symbol_name | none."""
    contents = model.get("codeContents") or {}
    code = contents.get(loc["file"]) if isinstance(contents, dict) else None
    if isinstance(code, str):
        brief = _brief_from_code(code, loc["anchorLine"])
        if brief:
            return brief, "doxygen_brief"
    symbol = loc.get("symbol") or ""
    if symbol.strip():
        return _normalize(symbol), "symbol_name"
    return None, "none"
