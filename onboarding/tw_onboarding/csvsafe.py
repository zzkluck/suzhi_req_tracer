"""Reversible spreadsheet-formula-injection guard (CWE-1236).

Same semantics as ``traceweave_engine.exporters.protect_csv_cell``: the canonical
JSON handoff keeps the original text; only CSV presentation cells are guarded so
opening the file in Excel/LibreOffice cannot turn data into a formula.
"""

from __future__ import annotations

_FORMULA_PREFIXES = ("=", "+", "-", "@")
_FORMULA_TRIGGER_CHARS = "\t\r\n"


def csv_cell_has_formula_risk(value: str) -> bool:
    if not value:
        return False
    if value[0] in _FORMULA_TRIGGER_CHARS:
        return True
    return value.lstrip(" \t\r\n\f\v").startswith(_FORMULA_PREFIXES)


def protect_csv_cell(value: object) -> str:
    """Encode one CSV cell. Reversible with :func:`restore_csv_cell`."""
    text = str(value)
    if text.startswith("'") or csv_cell_has_formula_risk(text):
        return "'" + text
    return text


def restore_csv_cell(value: str) -> str:
    """Inverse of :func:`protect_csv_cell` for one parsed CSV cell."""
    if value.startswith("''"):
        return value[1:]
    if value.startswith("'") and csv_cell_has_formula_risk(value[1:]):
        return value[1:]
    return value
