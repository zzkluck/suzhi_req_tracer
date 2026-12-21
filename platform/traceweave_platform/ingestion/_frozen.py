"""Resolve the repository's frozen engine/importer/hierarchy modules as libraries.

The ingestion layer never edits or vendors those modules.  It puts their
existing package roots on ``sys.path`` (without shadowing already-importable
copies) and exposes the repository root plus the module directories.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Tuple

INGESTION_DIR = Path(__file__).resolve().parent
PLATFORM_DIR = INGESTION_DIR.parents[1]
REPO_ROOT = INGESTION_DIR.parents[2]

ENGINE_DIR = REPO_ROOT / "engine"
PROJECT_IMPORT_DIR = REPO_ROOT / "project_import"
HIERARCHY_DIR = REPO_ROOT / "hierarchy"

FROZEN_ROOTS: Tuple[Path, ...] = (ENGINE_DIR, PROJECT_IMPORT_DIR, HIERARCHY_DIR)


def ensure_frozen_paths() -> None:
    """Make the frozen packages importable, preserving caller path precedence."""

    for root in reversed(FROZEN_ROOTS):
        entry = str(root)
        if entry in sys.path:
            continue
        if root.is_dir():
            sys.path.insert(0, entry)


def frozen_pythonpath(extra_existing: str | None = None) -> str:
    """PYTHONPATH value for child processes using the frozen CLIs."""

    parts = [str(root) for root in FROZEN_ROOTS if root.is_dir()]
    if extra_existing:
        parts.append(extra_existing)
    return __import__("os").pathsep.join(parts)


ensure_frozen_paths()
