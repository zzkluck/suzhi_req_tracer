"""Shared fixtures/helpers for the stdlib unittest suite."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence


ROOT = Path(__file__).resolve().parents[2]
HIERARCHY = ROOT / "hierarchy"
if str(HIERARCHY) not in sys.path:
    sys.path.insert(0, str(HIERARCHY))

DEMO_REQ = ROOT / "examples" / "multi-level-adm" / "requirements"
TOP = DEMO_REQ / "TOP_Snapshot.doors.csv"
HIGH = DEMO_REQ / "HLR_Snapshot.doors.csv"
LINKS = DEMO_REQ / "TRACE_LINKS.doors.csv"
BASE = ROOT / "engine" / "build" / "demo" / "trace-model.json"
EXT = HIERARCHY / "build" / "demo" / "trace-model.extended.json"
OVERLAY = HIERARCHY / "build" / "demo" / "hierarchy-demo.json"
EXPECTED = ROOT / "examples" / "multi-level-adm" / "expected-hierarchy.json"
LLR_SNAPSHOT = ROOT / "examples" / "air-data-monitor" / "requirements" / "LLR_Snapshot.doors.csv"
BASE_SHA256 = "524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39"

LINK_HEADER = [
    "LinkID", "SourceID", "TargetID", "Relation", "SourceModule", "TargetModule",
    "LinkModule", "LinkType", "Status",
]


def read_model() -> Dict[str, Any]:
    return json.loads(EXT.read_text(encoding="utf-8"))


def render_links(rows: Sequence[Dict[str, str]], header: Optional[Sequence[str]] = None,
                 bom: bool = True) -> bytes:
    """Build a quoted BOM+CRLF links CSV from row dicts (missing cells -> '')."""
    from tw_hierarchy.csvio import BOM, csv_field

    cols = list(header) if header is not None else list(LINK_HEADER)
    lines = [",".join(csv_field(c) for c in cols)]
    for row in rows:
        lines.append(",".join(csv_field(str(row.get(c, ""))) for c in cols))
    data = ("\r\n".join(lines) + "\r\n").encode("utf-8")
    return (BOM + data) if bom else data


def write_links(path: Path, rows: Sequence[Dict[str, str]], **kwargs: Any) -> Path:
    path.write_bytes(render_links(rows, **kwargs))
    return path


def standard_row(src: str, tgt: str, relation: str = "derives", **extra: str) -> Dict[str, str]:
    row = {
        "LinkID": "",
        "SourceID": src,
        "TargetID": tgt,
        "Relation": relation,
        "SourceModule": "",
        "TargetModule": "",
        "LinkModule": "",
        "LinkType": "",
        "Status": "active",
    }
    row.update(extra)
    return row


def run_cli(*args: str, cwd: Optional[Path] = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(HIERARCHY) + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "tw_hierarchy", *args],
        cwd=str(cwd or ROOT),
        env=env,
        capture_output=True,
        text=True,
    )


@contextlib.contextmanager
def temp_dir():
    with tempfile.TemporaryDirectory(prefix="tw_hierarchy_test_") as name:
        yield Path(name)


def sha256_file(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()
