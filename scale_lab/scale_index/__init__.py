"""Stdlib-only, read-only scale index and query prototype for TraceWeave.

    python3 -m scale_lab.scale_index build --source scale_lab/build/trace-model.extended.json --out scale_lab/build/scale-index.sqlite3
    python3 -m scale_lab.scale_index serve --db scale_lab/build/scale-index.sqlite3 --source scale_lab/build/trace-model.extended.json --port 8765 --static-dir scale_lab/prototype
    python3 -m scale_lab.scale_index benchmark --db scale_lab/build/scale-index.sqlite3 --source scale_lab/build/trace-model.extended.json --out scale_lab/build/benchmark-report.json
"""

from .db import INDEX_SCHEMA_VERSION, IndexBuilder, ScaleIndex

__all__ = ["INDEX_SCHEMA_VERSION", "IndexBuilder", "ScaleIndex"]
