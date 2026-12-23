"""Shared stdlib-only helpers for the engine unit tests."""

from __future__ import annotations

import io
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

ENGINE_DIR = Path(__file__).resolve().parents[1]
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from traceweave_engine.builder import build_model  # noqa: E402
from traceweave_engine.config import EngineConfig  # noqa: E402

FIXED_TIME = "2026-11-18T00:00:00Z"
HEADER = "ID,Title,Text,Module,Module Version,Absolute Number,Object ID,Status,Modified"


def csv_text(rows, header: str = HEADER) -> str:
    """Build a simple CSV document from rows of already CSV-ready strings."""
    return "\r\n".join([header, *rows]) + "\r\n"


def standard_csv(ids, *, module: str = "SSY_LLR", version: str = "C.1") -> str:
    rows = []
    for index, requirement_id in enumerate(ids, start=1):
        rows.append(f'{requirement_id},"Title {requirement_id}","Text for {requirement_id}",{module},{version},{1000 + index:04d},{7000 + index:04d},Approved,2026-11-18')
    return csv_text(rows)


def build_files(
    files: Dict[str, Any],
    config: Optional[EngineConfig] = None,
    *,
    generated_at: str = FIXED_TIME,
    demo: bool = False,
    verification_run: Optional[dict] = None,
    verification_files: Optional[Dict[str, Any]] = None,
) -> dict:
    """Create a temporary workspace from ``{relative_path: str|bytes}`` and return its model.

    Text values are written UTF-8 without newline translation, so tests control
    CRLF/BOM bytes exactly.  The temporary directory disappears before return;
    the model is a plain in-memory dictionary.
    """
    with tempfile.TemporaryDirectory(prefix="traceweave-test-") as tmp:
        root = Path(tmp)
        for relative, content in files.items():
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                target.write_bytes(content)
            else:
                target.write_text(content, encoding="utf-8", newline="")
        extra_workspace = None
        if verification_files is not None:
            # Hidden directory name: the main workspace walk skips it, while
            # scanning it directly yields the intended repo-relative paths.
            extra_workspace = root / ".verification-workspace"
            for relative, content in verification_files.items():
                target = extra_workspace / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                if isinstance(content, bytes):
                    target.write_bytes(content)
                else:
                    target.write_text(content, encoding="utf-8", newline="")
        kwargs: Dict[str, Any] = {}
        if verification_run is not None:
            kwargs["verification_run"] = verification_run
        if extra_workspace is not None:
            kwargs["verification_workspace"] = extra_workspace
        model = build_model(
            root,
            config or EngineConfig(),
            generated_at=generated_at,
            demo=demo,
            **kwargs,
        )
        return model


def scan_source(source: str, ids=("SSY-LLR-001",), *, extra_files: Optional[Dict[str, Any]] = None) -> dict:
    """Build a model for one C source plus a DOORS snapshot declaring ``ids``."""
    files: Dict[str, Any] = {
        "requirements/llr.doors.csv": standard_csv(ids),
        "src/sample.c": source,
    }
    if extra_files:
        files.update(extra_files)
    return build_files(files)


def run_cli(argv, *, expect_exception: bool = False) -> Tuple[int, str, str]:
    """Invoke ``traceweave_engine.cli.main`` in-process, capturing stdout/stderr."""
    from traceweave_engine.cli import main

    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = main(list(argv))
        except SystemExit as exc:  # argparse --help / bad usage
            code = int(exc.code) if isinstance(exc.code, int) else 2
            if expect_exception:
                raise
    return int(code), out.getvalue(), err.getvalue()
