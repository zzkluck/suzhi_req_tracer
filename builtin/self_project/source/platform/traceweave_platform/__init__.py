"""TraceWeave Platform Phase 1 backend.

Local, single-node, standard-library-only service that turns real CMake source
trees and three-level requirement snapshots into immutable, activatable
traceability evidence revisions.  It deliberately has no third-party runtime
dependencies.
"""

__version__ = "0.2.0-alpha"
SERVICE_NAME = "traceweave-platform"

__all__ = ["__version__", "SERVICE_NAME"]
