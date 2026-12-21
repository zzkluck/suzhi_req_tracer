#!/usr/bin/env python3
"""Convenience launcher: ``python3 project_import/tw_project_import.py --source ...``.

Equivalent to ``PYTHONPATH=project_import python3 -m traceweave_import``.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from traceweave_import.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
