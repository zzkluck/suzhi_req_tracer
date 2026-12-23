"""SSY TraceWeave (溯织) offline traceability engine.

Pure Python 3 standard library.  The public entry point is the ``traceweave_engine``
module (``python3 -m traceweave_engine --help``); the JSON contract is
``traceweave/v1``.  Coverage means "a requirement has at least one annotation
anchored to a code declaration" -- it is never a verification or certification
claim.
"""

__version__ = "0.1.0"
TOOL_NAME = "TraceWeave Engine"
SCHEMA_VERSION = "traceweave/v1"

__all__ = ["__version__", "TOOL_NAME", "SCHEMA_VERSION"]
