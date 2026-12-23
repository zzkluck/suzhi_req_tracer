"""Build a frozen-engine traceability model from a project scan's included scope.

This module is intentionally an isolation boundary:

* start from a successful ``traceweave.project-scan/v1`` document;
* copy ONLY its ``included`` human files into a fresh temporary workspace,
  preserving relative paths, plus the project's DOORS requirements inputs;
* call the unchanged frozen ``traceweave_engine build`` CLI on that stage;
* atomically place the canonical ``traceweave/v1`` output at ``--out`` and
  delete the stage.

No excluded file (tests, toolchain targets, generated artifacts, disabled
optional sources) is copied, so it cannot influence the evidence model.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Union

from .errors import TraceWeaveImportError
from .scan import SCAN_SCHEMA_VERSION


def _fail(code: str, message: str, **details: Any) -> TraceWeaveImportError:
    return TraceWeaveImportError(code, message, details or None)


def _tail(text: Optional[str], limit: int = 4000) -> str:
    if not text:
        return ""
    text = text.replace("\r\n", "\n").strip()
    return text if len(text) <= limit else "…" + text[-limit:]


def default_engine_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "engine"


def _load_scan(scan: Union[str, Path, Mapping[str, Any]]) -> Dict[str, Any]:
    if isinstance(scan, Mapping):
        document = dict(scan)
    else:
        try:
            document = json.loads(Path(scan).expanduser().read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise _fail("SCAN_NOT_FOUND", "the project scan file does not exist") from None
        except (OSError, UnicodeDecodeError) as exc:
            raise _fail("SCAN_UNREADABLE", "the project scan file could not be read", reason=str(getattr(exc, "strerror", None) or exc)) from None
        except json.JSONDecodeError as exc:
            raise _fail("SCAN_INVALID_JSON", "the project scan file is not valid JSON", reason=exc.msg) from None
    if not isinstance(document, dict) or document.get("schemaVersion") != SCAN_SCHEMA_VERSION:
        raise _fail(
            "SCAN_UNSUPPORTED_SCHEMA",
            f"expected a {SCAN_SCHEMA_VERSION} project scan document",
            found=document.get("schemaVersion") if isinstance(document, dict) else None,
        )
    if not isinstance(document.get("sources"), list):
        raise _fail("SCAN_INVALID", "the project scan has no sources array")
    return document


def _safe_relative(raw: Any) -> Path:
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        raise _fail("UNSAFE_SOURCE_PATH", "an included source path is not a non-empty relative path")
    candidate = Path(raw)
    if candidate.is_absolute() or ".." in candidate.parts or raw.startswith("/"):
        raise _fail("UNSAFE_SOURCE_PATH", "an included source path must stay below the source root", path=raw)
    return candidate


def build_evidence(
    scan: Union[str, Path, Mapping[str, Any]],
    *,
    source: str | Path,
    out: str | Path,
    engine_dir: Optional[str | Path] = None,
    engine_config: Optional[str | Path] = None,
    generated_at: Optional[str] = None,
    name: Optional[str] = None,
    python_executable: Optional[str] = None,
    engine_timeout: float = 120.0,
    _context_sink: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Stage the scan's included scope and run the frozen engine ``build`` CLI."""

    document = _load_scan(scan)
    try:
        source_root = Path(source).expanduser().resolve(strict=True)
    except (OSError, RuntimeError):
        raise _fail("SOURCE_NOT_FOUND", "the source root for staging does not exist") from None
    if not source_root.is_dir():
        raise _fail("SOURCE_NOT_DIRECTORY", "the source root for staging is not a directory")

    included = [item for item in document["sources"] if isinstance(item, dict) and item.get("included") is True]
    if not included:
        raise _fail("EVIDENCE_NO_INCLUDED_SOURCES", "the scan has no included sources to stage")

    engine_root = Path(engine_dir).expanduser().resolve() if engine_dir is not None else default_engine_dir()
    if not (engine_root / "traceweave_engine" / "__main__.py").is_file():
        raise _fail("ENGINE_NOT_FOUND", "engine_dir does not contain traceweave_engine/__main__.py")
    if engine_config is not None:
        config_path: Optional[Path] = Path(engine_config).expanduser().resolve()
        if not config_path.is_file():
            raise _fail("ENGINE_CONFIG_NOT_FOUND", "the engine demo/config JSON does not exist")
    else:
        candidate = engine_root / "demo" / "adm.traceweave.json"
        config_path = candidate.resolve() if candidate.is_file() else None

    out_path = Path(out).expanduser()
    if out_path.exists() and out_path.is_dir():
        raise _fail("OUTPUT_NOT_FILE", "--out points to a directory")
    out_parent = out_path.parent if str(out_path.parent) else Path(".")

    stage = Path(tempfile.mkdtemp(prefix="traceweave-import-stage-")).resolve()
    temp_out: Optional[Path] = None
    try:
        staged_files: List[str] = []
        for item in included:
            raw_file = item.get("file")
            relative = _safe_relative(raw_file)
            if item.get("generated") is True:
                raise _fail("EVIDENCE_GENERATED_INCLUDED", "a generated artifact must not be marked included for evidence staging", path=str(raw_file))
            origin = (source_root / relative).resolve()
            try:
                origin.relative_to(source_root)
            except ValueError:
                raise _fail("UNSAFE_SOURCE_PATH", "an included source resolves outside the source root", path=str(raw_file)) from None
            if not origin.is_file():
                raise _fail("EVIDENCE_SOURCE_MISSING", "an included source file is missing on disk", path=str(raw_file))
            destination = stage / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origin, destination)
            staged_files.append(relative.as_posix())

        requirements_sources: List[str] = []
        doors_snapshots: List[str] = []
        for root_snapshot in sorted(source_root.glob("*.doors.csv")):
            if root_snapshot.is_file():
                shutil.copy2(root_snapshot, stage / root_snapshot.name)
                requirements_sources.append(root_snapshot.name)
                doors_snapshots.append(root_snapshot.name)
        requirements_dir = source_root / "requirements"
        if requirements_dir.is_dir():
            req_resolved = requirements_dir.resolve()
            for requirement_file in sorted(requirements_dir.rglob("*")):
                if not requirement_file.is_file():
                    continue
                origin = requirement_file.resolve()
                try:
                    origin.relative_to(req_resolved)
                except ValueError:
                    # Do not follow a requirements symlink outside the source tree.
                    continue
                relative_req = requirement_file.relative_to(source_root)
                destination = stage / relative_req
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(origin, destination)
                requirements_sources.append(relative_req.as_posix())
                if requirement_file.name.endswith(".doors.csv"):
                    doors_snapshots.append(relative_req.as_posix())
        if not doors_snapshots:
            raise _fail(
                "EVIDENCE_NO_DOORS_SNAPSHOT",
                "no *.doors.csv snapshot was found in the source root or its requirements/ tree",
            )

        out_parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=str(out_parent), prefix=".tw-evidence-", suffix=".tmp", delete=False
        ) as handle:
            temp_out = Path(handle.name)
        env = os.environ.copy()
        existing_pythonpath = env.get("PYTHONPATH")
        env["PYTHONPATH"] = str(engine_root) + (os.pathsep + existing_pythonpath if existing_pythonpath else "")
        command: List[str] = [
            python_executable or sys.executable,
            "-m",
            "traceweave_engine",
            "build",
            "--workspace",
            str(stage),
            "--out",
            str(temp_out),
            "--demo",
        ]
        if config_path is not None:
            command += ["--config", str(config_path)]
        if generated_at is not None:
            command += ["--generated-at", generated_at]
        if name is not None:
            command += ["--name", name]
        elif config_path is None:
            command += ["--name", str(document.get("project", {}).get("name") or "CMake project")]

        try:
            completed = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=engine_timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise _fail("ENGINE_TIMEOUT", "the frozen traceweave_engine build did not finish before the timeout") from None
        except OSError as exc:
            raise _fail("ENGINE_EXEC_FAILED", "could not start the frozen traceweave_engine build", reason=exc.strerror or str(exc)) from None
        if completed.returncode != 0:
            raise _fail(
                "ENGINE_BUILD_FAILED",
                "the frozen traceweave_engine build failed; no evidence model was written",
                exitCode=completed.returncode,
                stdoutTail=_tail(completed.stdout),
                stderrTail=_tail(completed.stderr),
            )
        try:
            model = json.loads(temp_out.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            raise _fail("ENGINE_OUTPUT_INVALID", "the engine returned success but its output is not valid JSON") from None
        if not isinstance(model, dict) or model.get("schemaVersion") != "traceweave/v1" or model.get("demo") is not True:
            raise _fail("ENGINE_OUTPUT_INVALID", "the engine output is not a canonical demo traceweave/v1 model")
        os.replace(temp_out, out_path)
        temp_out = None
        if _context_sink is not None:
            _context_sink.update(
                {
                    "stagedIncludedFiles": staged_files,
                    "stagedRequirementsFiles": requirements_sources,
                    "doorsSnapshots": doors_snapshots,
                    "engineDir": str(engine_root),
                    "engineConfig": str(config_path) if config_path is not None else None,
                    "stage": str(stage),
                    "stats": model.get("stats"),
                }
            )
        return model
    finally:
        if temp_out is not None:
            try:
                temp_out.unlink()
            except OSError:
                pass
        shutil.rmtree(stage, ignore_errors=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="traceweave_import.evidence",
        description=(
            "Copy the included human files of a traceweave.project-scan/v1 document into an isolated "
            "temporary staging workspace and call the unchanged frozen traceweave_engine build CLI. "
            "Never stages excluded tests/toolchain/generated files."
        ),
    )
    parser.add_argument("--scan", required=True, metavar="FILE", help="input project scan JSON")
    parser.add_argument("--source", required=True, metavar="DIR", help="the original source root the scan describes")
    parser.add_argument("--out", required=True, metavar="FILE", help="output canonical traceweave/v1 evidence model")
    parser.add_argument("--engine-dir", metavar="DIR", help="frozen engine directory (default: <repo>/engine)")
    parser.add_argument("--engine-config", metavar="FILE", help="engine build --config JSON (default: <engine>/demo/adm.traceweave.json when present)")
    parser.add_argument("--generated-at", metavar="UTC", help="engine --generated-at override for deterministic models")
    parser.add_argument("--name", metavar="TEXT", help="engine --name override")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        args = _parser().parse_args(argv)
        model = build_evidence(
            args.scan,
            source=args.source,
            out=args.out,
            engine_dir=args.engine_dir,
            engine_config=args.engine_config,
            generated_at=args.generated_at,
            name=args.name,
        )
    except TraceWeaveImportError as exc:
        sys.stderr.write(json.dumps(exc.to_dict(), ensure_ascii=False, sort_keys=True) + "\n")
        return 2
    stats = model.get("stats", {})
    sys.stdout.write(
        f"evidence written: {args.out} — requirements={stats.get('requirements')} covered={stats.get('covered')} "
        f"gaps={stats.get('gaps')} validLocations={stats.get('validLocations')} "
        f"orphanReferences={stats.get('orphanReferences')} totalAnnotations={stats.get('totalAnnotations')} "
        f"coveragePct={stats.get('coveragePct')} issues={stats.get('issues')}\n"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
