"""Optional Google Test traceability domain for the TraceWeave offline engine.

Public building blocks (pure standard library):

* :mod:`traceweave_engine.gtest.scan` -- static ``@verifies`` / ``\\verifies``
  doc-comment scanner for ``TEST`` / ``TEST_F`` / ``TEST_P`` templates;
* :mod:`traceweave_engine.gtest.xmlimport` -- strict GTest XML + CI manifest
  import (one canonical ``testRuns`` entry);
* :mod:`traceweave_engine.gtest.registry` -- ``--gtest_list_tests`` parser;
* :mod:`traceweave_engine.gtest.domain` -- reconciliation, per-LLR projection
  and ``build_gtest_model``;
* :mod:`traceweave_engine.gtest.verify_domain` -- integrity checks wired into
  ``traceweave_engine.verify.verify_model``.

Execution states are observations of one run.  They are never a verification
verdict, approval, or certification claim.
"""

from .common import MEANING_NOTE, OUTCOMES, REQUIREMENT_STATES, TEST_DOMAIN_KEYS
from .domain import (
    assemble_test_domain,
    build_gtest_model,
    choose_latest_accepted_run,
    compute_projection,
    compute_stats_tests,
)
from .registry import match_template_to_registered, parse_gtest_list_tests
from .scan import scan_source_text, scan_workspace_sources, template_key
from .xmlimport import GTestImportError, import_gtest_run, parse_gtest_xml

__all__ = [
    "MEANING_NOTE",
    "OUTCOMES",
    "REQUIREMENT_STATES",
    "TEST_DOMAIN_KEYS",
    "GTestImportError",
    "assemble_test_domain",
    "build_gtest_model",
    "choose_latest_accepted_run",
    "compute_projection",
    "compute_stats_tests",
    "import_gtest_run",
    "match_template_to_registered",
    "parse_gtest_list_tests",
    "parse_gtest_xml",
    "scan_source_text",
    "scan_workspace_sources",
    "template_key",
]
