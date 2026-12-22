"""TraceWeave real-input ingestion layer (pure Python standard library).

Public API (agreed with platform backend):

* :func:`scan_source` -- real CMake File API scan via frozen ``project_import``;
* :func:`validate_requirements` -- structural validation of raw TOP/HLR/LLR/link
  CSV bytes, returning counts and a derived requirement-ID pattern;
* :func:`build_evidence_bundle` -- stage included sources, build the frozen
  engine base model and the frozen three-level hierarchy overlay, and
  atomically publish ``trace-model.json`` / ``trace-model.extended.json`` /
  ``hierarchy-overlay.json``;
* :class:`IngestionError` -- structured fail-closed error with ``code``,
  ``message``, ``details`` and readable ``category``.

This layer never edits the frozen engine/importer/hierarchy packages; it only
imports/calls them.  Scan configure executes project CMake code -- see
``platform/docs/INGESTION.md`` for the security boundary.
"""

from .build import (
    BASE_FILENAME,
    EXTENDED_FILENAME,
    OUTPUT_FILENAMES,
    OVERLAY_FILENAME,
    build_evidence_bundle,
)
from .errors import CATEGORIES, IngestionError, classify_code
from .requirements import REQUIRED_ROLES, derive_id_pattern, validate_requirements
from .simplified import normalize_requirement_inputs
from .source_scan import scan_source

__all__ = [
    "CATEGORIES",
    "IngestionError",
    "classify_code",
    "scan_source",
    "validate_requirements",
    "normalize_requirement_inputs",
    "derive_id_pattern",
    "build_evidence_bundle",
    "REQUIRED_ROLES",
    "BASE_FILENAME",
    "EXTENDED_FILENAME",
    "OVERLAY_FILENAME",
    "OUTPUT_FILENAMES",
]
