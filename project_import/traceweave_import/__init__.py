"""TraceWeave CMake project importer (pure Python standard library).

The importer asks a real CMake configure run to write File API codemodel-v2
replies, reads those replies, and turns the active configuration's targets
and sources into the stable ``traceweave.project-scan/v1`` JSON document.
It never builds, links or runs project executables itself.
"""

from .errors import TraceWeaveImportError
from .scan import SCAN_SCHEMA_VERSION, scan_project

__all__ = [
    "SCAN_SCHEMA_VERSION",
    "TraceWeaveImportError",
    "scan_project",
]

__version__ = "0.1.0"
