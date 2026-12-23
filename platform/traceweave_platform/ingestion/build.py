"""Build a real three-level evidence bundle (base model + hierarchy overlay).

Pipeline (all inputs are caller-supplied immutable snapshots; nothing is
fetched from the network and no source tree is modified):

1. validate raw TOP/HLR/LLR/link CSV bytes with :func:`validate_requirements`;
2. create a private temporary staging area and copy ONLY the scan's
   ``included`` human source files (never excluded tests/toolchain files,
   never generated artifacts, never paths escaping the source root);
3. stage only the LOW-level (LLR) CSV as the engine requirements snapshot,
   write a minimal ``traceweave.json`` (project name/description/baseline and
   the derived requirement-ID regex), and call the unchanged frozen
   ``traceweave_engine build`` CLI without ``--demo``;
4. explicitly mark the real base model ``"demo": false`` (the frozen
   hierarchy schema requires the optional base field to be present for a
   combined model), run its verifier, then call the frozen ``tw_hierarchy``
   CLI to combine TOP/HLR + base + links;
5. atomically publish ``trace-model.json``, ``trace-model.extended.json`` and
   ``hierarchy-overlay.json`` into ``out_dir`` as one directory rename.

On any failure no output directory/files are created or overwritten; all
temporary staging is removed in ``finally``.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from . import _frozen  # noqa: F401
from .errors import IngestionError, fail
from .requirements import REQUIRED_ROLES, _validate_low, validate_requirements

from tw_hierarchy.model import dump_json as dump_hierarchy_json  # type: ignore  # noqa: E402
from tw_hierarchy.model import verify_model as verify_hierarchy_model  # type: ignore  # noqa: E402
from traceweave_engine.modelio import dump_model_json  # type: ignore  # noqa: E402
from traceweave_engine.verify import verify_model as verify_engine_model  # type: ignore  # noqa: E402

SCAN_SCHEMA_VERSION = "traceweave.project-scan/v1"
BASE_FILENAME = "trace-model.json"
EXTENDED_FILENAME = "trace-model.extended.json"
OVERLAY_FILENAME = "hierarchy-overlay.json"
OUTPUT_FILENAMES: Tuple[str, ...] = (BASE_FILENAME, EXTENDED_FILENAME, OVERLAY_FILENAME)

DEFAULT_ENGINE_TIMEOUT = 120.0
DEFAULT_HIERARCHY_TIMEOUT = 120.0
DEFAULT_BASELINE = "Imported snapshot"
_MAX_PATTERN_LENGTH = 512
_GENERATED_AT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")


# --------------------------------------------------------------------------- helpers
def _tail(text: Optional[str], limit: int = 4000) -> str:
    """Return a bounded tail of child output for error details.

    @satisfies TW-LLR-058
    """

    if not text:
        return ""
    normalized = str(text).replace("\r\n", "\n").strip()
    return normalized if len(normalized) <= limit else "…" + normalized[-limit:]


def _child_env() -> Dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = _frozen.frozen_pythonpath(env.get("PYTHONPATH"))
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def _run_cli(command: List[str], *, cwd: Path, timeout: float, label: str) -> subprocess.CompletedProcess:
    """Run a frozen CLI as an argv array (never a shell) with captured stderr.

    @satisfies TW-LLR-058
    """

    name = label.upper()
    try:
        return subprocess.run(
            command,
            cwd=str(cwd),
            env=_child_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        raise IngestionError(
            f"{name}_TIMEOUT",
            f"the frozen {label} step did not finish before the timeout; no output was written",
            {"timeoutSeconds": timeout},
        ) from None
    except OSError as exc:
        raise IngestionError(
            f"{name}_EXEC_FAILED",
            f"could not start the frozen {label} step",
            {"reason": exc.strerror or type(exc).__name__},
        ) from None


def _check_generated_at(value: Optional[str]) -> Optional[str]:
    """Validate an optional ISO-8601 UTC ``...Z`` timestamp of at most 64 characters.

    @satisfies TW-LLR-060
    """

    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 64 or not _GENERATED_AT_RE.match(value):
        raise IngestionError("INVALID_GENERATED_AT", "generated_at must be an ISO-8601 UTC timestamp ending in Z")
    try:
        datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        raise IngestionError("INVALID_GENERATED_AT", "generated_at is not a valid date/time") from None
    return value


def _resolve_id_pattern(id_pattern: Optional[str], low_raw: bytes, derived: str) -> str:
    """Resolve the project ID pattern override and verify it covers every LLR ID.

    @satisfies TW-LLR-055
    @satisfies TW-LLR-060
    """

    if id_pattern is None:
        return derived
    if not isinstance(id_pattern, str) or not id_pattern:
        raise IngestionError("INVALID_ID_PATTERN", "id_pattern must be a non-empty regular expression string")
    if len(id_pattern) > _MAX_PATTERN_LENGTH:
        raise IngestionError("INVALID_ID_PATTERN", "id_pattern is too long", {"maxLength": _MAX_PATTERN_LENGTH})
    try:
        compiled = re.compile(id_pattern)
    except re.error as exc:
        raise IngestionError("INVALID_ID_PATTERN", "id_pattern is not a valid regular expression", {"reason": exc.msg}) from None
    # Fail closed when an explicit pattern does not cover the LLR IDs: every one
    # of them would otherwise be imported as nonconforming and never match code
    # annotations, silently producing misleading gaps.
    for identifier, row in _validate_low(low_raw):
        if compiled.fullmatch(identifier) is None:
            raise IngestionError(
                "INVALID_ID_PATTERN",
                f"id_pattern does not match the low-level requirement ID at row {row}",
                {"role": "low", "row": row, "column": "ID", "requirementId": identifier},
            )
    return id_pattern


def _check_out_dir_available(out_path: Path) -> None:
    """Refuse to publish over a symlink, non-directory or non-empty directory.

    @satisfies TW-LLR-059
    """

    if out_path.is_symlink():
        raise IngestionError("OUTPUT_EXISTS", "out_dir must not be a symbolic link", {})
    if out_path.exists():
        if not out_path.is_dir():
            raise IngestionError("OUTPUT_NOT_DIRECTORY", "out_dir exists and is not a directory", {})
        try:
            existing = sorted(entry.name for entry in out_path.iterdir())
        except OSError:
            raise IngestionError("OUTPUT_NOT_WRITABLE", "out_dir cannot be listed", {}) from None
        if existing:
            raise IngestionError(
                "OUTPUT_EXISTS",
                "out_dir is not empty; refusing to overwrite existing output",
                {"existing": existing[:32]},
            )


def _fsync_file(path: Path) -> None:
    """Best-effort fsync of a staging file or directory descriptor.

    @satisfies TW-LLR-059
    """

    try:
        fd = os.open(os.fspath(path), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _publish_directory(out_path: Path, artifacts: Mapping[str, bytes]) -> None:
    """Publish all three files atomically as one new directory (no partial set).

    @satisfies TW-LLR-059
    """

    _check_out_dir_available(out_path)
    parent = out_path.parent if str(out_path.parent) else Path(".")
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise IngestionError("OUTPUT_WRITE_FAILED", "cannot create the output parent directory", {"reason": exc.strerror or type(exc).__name__}) from None
    publish_tmp: Optional[Path] = None
    removed_empty = False
    try:
        try:
            publish_tmp = Path(tempfile.mkdtemp(prefix=f".{out_path.name}.", dir=str(parent)))
            os.chmod(publish_tmp, 0o755)
            for name in OUTPUT_FILENAMES:
                target = publish_tmp / name
                with open(target, "wb") as handle:
                    handle.write(artifacts[name])
                    handle.flush()
                    os.fsync(handle.fileno())
                os.chmod(target, 0o644)
            _fsync_file(publish_tmp)
        except OSError as exc:
            raise IngestionError("OUTPUT_WRITE_FAILED", "could not write staging output", {"reason": exc.strerror or type(exc).__name__}) from None
        # Re-check immediately before the atomic directory rename.
        _check_out_dir_available(out_path)
        try:
            if out_path.exists():
                os.rmdir(out_path)  # it was verified empty above
                removed_empty = True
            os.rename(publish_tmp, out_path)
            publish_tmp = None
        except OSError as exc:
            if removed_empty:
                try:
                    out_path.mkdir(mode=0o755, exist_ok=True)
                except OSError:
                    pass
            if out_path.exists():
                raise IngestionError("OUTPUT_EXISTS", "out_dir became occupied while publishing; refusing to overwrite", {}) from None
            raise IngestionError("OUTPUT_WRITE_FAILED", "could not publish output directory", {"reason": exc.strerror or type(exc).__name__}) from None
    finally:
        if publish_tmp is not None:
            shutil.rmtree(publish_tmp, ignore_errors=True)


# --------------------------------------------------------------------------- main API
def build_evidence_bundle(
    *,
    source_dir: Path,
    scan: Mapping,
    requirement_files: Mapping[str, Path],
    out_dir: Path,
    project_name: str,
    baseline: Optional[str] = None,
    id_pattern: Optional[str] = None,
    generated_at: Optional[str] = None,
    engine_timeout: float = DEFAULT_ENGINE_TIMEOUT,
    hierarchy_timeout: float = DEFAULT_HIERARCHY_TIMEOUT,
    verification_run: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Build and atomically publish a real evidence bundle into ``out_dir``.

    Required keyword-only contract:

    * ``source_dir``: the source tree the scan describes;
    * ``scan``: a ``traceweave.project-scan/v1`` mapping from :func:`scan_source`;
    * ``requirement_files``: mapping ``top``/``high``/``low``/``links`` to the
      immutable raw CSV paths;
    * ``out_dir``: absent or empty directory; existing non-empty output is
      never overwritten;
    * ``project_name``: real project name placed in ``model.project.name``;
    * ``baseline`` / ``id_pattern`` / ``generated_at``: optional overrides.
      When ``id_pattern`` is omitted it is derived from the actual LLR IDs.
    * ``verification_run``: optional normalized ``traceweave.verification-run/v1``
      mapping (already validated by the platform's verification-report import).
      It is written to a private staging file and handed to the engine via
      ``--verification-run``; when omitted the engine behaves exactly as before.

    Returns a summary dict whose numeric fields are read from the produced
    verified models.  Raises :class:`IngestionError` on any failure; temporary
    staging is always removed and no partial output is left behind.

    @satisfies TW-LLR-058
    @satisfies TW-LLR-060
    """

    # ---- validate scalar arguments / output destination before doing work
    if not isinstance(project_name, str) or not project_name.strip():
        raise IngestionError("INVALID_PROJECT_NAME", "project_name must be a non-empty string")
    project_name_out = project_name.strip()
    if baseline is None:
        baseline_out = DEFAULT_BASELINE
    elif not isinstance(baseline, str):
        raise IngestionError("INVALID_BASELINE", "baseline must be a string or None")
    else:
        baseline_out = baseline.strip() or DEFAULT_BASELINE
    generated_at_out = _check_generated_at(generated_at)
    for label, raw_timeout in (("engine_timeout", engine_timeout), ("hierarchy_timeout", hierarchy_timeout)):
        try:
            value = float(raw_timeout)
        except (TypeError, ValueError):
            raise IngestionError("INVALID_ARGUMENT", f"{label} must be a positive number of seconds") from None
        if not math.isfinite(value) or value <= 0:
            raise IngestionError("INVALID_ARGUMENT", f"{label} must be a positive number of seconds") from None
    verification_run_out: Optional[Dict[str, Any]] = None
    if verification_run is not None:
        if not isinstance(verification_run, Mapping):
            raise IngestionError(
                "INVALID_VERIFICATION_RUN",
                "verification_run must be a normalized traceweave.verification-run/v1 mapping",
            )
        if verification_run.get("schemaVersion") != "traceweave.verification-run/v1":
            raise IngestionError(
                "INVALID_VERIFICATION_RUN",
                "verification_run must have schemaVersion traceweave.verification-run/v1",
            )
        try:
            verification_run_out = json.loads(json.dumps(verification_run, ensure_ascii=False, allow_nan=False))
        except (TypeError, ValueError, RecursionError):
            raise IngestionError("INVALID_VERIFICATION_RUN", "verification_run is not valid finite JSON") from None

    try:
        out_path = Path(out_dir).expanduser()
    except (TypeError, ValueError, OSError):
        raise IngestionError("INVALID_ARGUMENT", "out_dir must be a filesystem directory path") from None
    _check_out_dir_available(out_path)

    # ---- validate scan shape
    if not isinstance(scan, Mapping):
        raise IngestionError("SCAN_INVALID", "scan must be a traceweave.project-scan/v1 mapping")
    scan_version = scan.get("schemaVersion")
    if scan_version != SCAN_SCHEMA_VERSION:
        raise IngestionError(
            "SCAN_UNSUPPORTED_SCHEMA",
            f"scan must have schemaVersion {SCAN_SCHEMA_VERSION!r}",
            {"found": scan_version if isinstance(scan_version, str) else None},
        )
    raw_sources = scan.get("sources")
    if not isinstance(raw_sources, list):
        raise IngestionError("SCAN_INVALID", "scan has no sources array")
    included_entries = [item for item in raw_sources if isinstance(item, Mapping) and item.get("included") is True]
    if not included_entries:
        raise IngestionError("SCAN_NO_INCLUDED_SOURCES", "scan has no included human sources to stage")

    # ---- source root
    try:
        source_path = Path(source_dir).expanduser().resolve(strict=True)
    except (TypeError, ValueError, OSError, RuntimeError):
        raise IngestionError("SOURCE_NOT_FOUND", "the source directory does not exist or cannot be resolved") from None
    if not source_path.is_dir():
        raise IngestionError("SOURCE_NOT_DIRECTORY", "source_dir is not a directory")

    # ---- requirement files: read raw bytes and validate structurally
    if not isinstance(requirement_files, Mapping):
        raise IngestionError("INVALID_ARGUMENT", "requirement_files must be a mapping of role -> path")
    missing_roles = [role for role in REQUIRED_ROLES if role not in requirement_files]
    if missing_roles:
        raise IngestionError("REQUIREMENTS_MISSING_ROLE", "missing requirement snapshot file(s)", {"missing": missing_roles})
    unknown_roles = [str(role) for role in requirement_files.keys() if role not in REQUIRED_ROLES]
    if unknown_roles:
        raise IngestionError("REQUIREMENTS_UNKNOWN_ROLE", "unknown requirement snapshot role(s)", {"roles": unknown_roles})
    raw_by_role: Dict[str, bytes] = {}
    for role in REQUIRED_ROLES:
        raw_path_value = requirement_files[role]
        if not isinstance(raw_path_value, (str, Path)) or not str(raw_path_value).strip():
            raise IngestionError("INVALID_ARGUMENT", f"{role} requirement file must be a filesystem path", {"role": role})
        req_path = Path(raw_path_value).expanduser()
        try:
            if not req_path.is_file():
                raise FileNotFoundError
            raw_by_role[role] = req_path.read_bytes()
        except FileNotFoundError:
            raise IngestionError(
                "REQUIREMENT_FILE_NOT_FOUND", f"the {role} requirement snapshot file does not exist", {"role": role}
            ) from None
        except OSError:
            raise IngestionError(
                "REQUIREMENT_FILE_UNREADABLE", f"the {role} requirement snapshot file could not be read", {"role": role}
            ) from None
    validation = validate_requirements(raw_by_role)
    resolved_pattern = _resolve_id_pattern(id_pattern, raw_by_role["low"], validation["idPattern"])
    scan_project = scan.get("project") if isinstance(scan.get("project"), Mapping) else {}
    description = scan_project.get("description") if isinstance(scan_project.get("description"), str) else ""

    stage_root: Optional[Path] = None
    try:
        stage_root = Path(tempfile.mkdtemp(prefix="tw-ingest-build-")).resolve()
        workspace = stage_root / "workspace"
        config_dir = stage_root / "config"
        hierarchy_dir = stage_root / "hierarchy"
        workspace.mkdir()
        config_dir.mkdir()
        hierarchy_dir.mkdir()

        # ---- stage ONLY scan.included human sources, with strict containment checks
        staged_files: List[str] = []
        for entry in included_entries:
            raw_file = entry.get("file")
            if not isinstance(raw_file, str) or not raw_file or raw_file != raw_file.strip() or "\x00" in raw_file:
                raise IngestionError("INCLUDED_SOURCE_UNSAFE_PATH", "an included source has an invalid file path")
            if "\\" in raw_file or raw_file.startswith("/"):
                raise IngestionError(
                    "INCLUDED_SOURCE_UNSAFE_PATH", "included source paths must be relative POSIX paths", {"file": raw_file[:200]}
                )
            parts = raw_file.split("/")
            if any(part in ("", ".", "..") for part in parts):
                raise IngestionError(
                    "INCLUDED_SOURCE_UNSAFE_PATH", "included source path escapes or is not canonical", {"file": raw_file[:200]}
                )
            relative = Path(*parts)
            if entry.get("generated") is True or entry.get("scope") == "generated":
                raise IngestionError(
                    "INCLUDED_SOURCE_GENERATED", "a generated artifact must not be marked included", {"file": relative.as_posix()}
                )
            scope = entry.get("scope")
            if scope not in (None, "production"):
                raise IngestionError(
                    "INCLUDED_SOURCE_SCOPE", "only production-scoped human sources may be staged", {"file": relative.as_posix(), "scope": str(scope)[:40]}
                )
            reason = entry.get("reason")
            if isinstance(reason, str) and reason.startswith("excluded:"):
                raise IngestionError(
                    "INCLUDED_SOURCE_SCOPE", "an excluded source must not be marked included", {"file": relative.as_posix()}
                )
            posix_name = relative.as_posix()
            if posix_name.endswith(".doors.csv") or (parts[0] == "requirements" and posix_name.lower().endswith(".md")):
                raise IngestionError(
                    "INCLUDED_SOURCE_RESERVED", "an included source collides with reserved requirements inputs", {"file": posix_name}
                )
            origin = source_path / relative
            if origin.is_symlink():
                raise IngestionError(
                    "INCLUDED_SOURCE_SYMLINK", "included sources must be regular files, not symbolic links", {"file": posix_name}
                )
            try:
                resolved_origin = origin.resolve(strict=True)
                resolved_origin.relative_to(source_path)
            except FileNotFoundError:
                raise IngestionError("INCLUDED_SOURCE_MISSING", "an included source file is missing on disk", {"file": posix_name}) from None
            except (ValueError, OSError, RuntimeError):
                raise IngestionError(
                    "INCLUDED_SOURCE_UNSAFE_PATH", "an included source resolves outside the source root", {"file": posix_name}
                ) from None
            if not resolved_origin.is_file():
                raise IngestionError("INCLUDED_SOURCE_MISSING", "an included source is not a regular file", {"file": posix_name})
            destination = workspace / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copyfile(resolved_origin, destination)
            except OSError:
                raise IngestionError("INCLUDED_SOURCE_MISSING", "an included source could not be copied to staging", {"file": posix_name}) from None
            staged_files.append(posix_name)

        # Stage ONLY the low-level snapshot for the base engine build.
        low_destination = workspace / "requirements" / "LLR.doors.csv"
        low_destination.parent.mkdir(parents=True, exist_ok=True)
        low_destination.write_bytes(raw_by_role["low"])

        engine_config = {
            "project": {
                "name": project_name_out,
                "description": description,
                "baseline": baseline_out,
            },
            "idPattern": resolved_pattern,
        }
        config_path = config_dir / "traceweave.json"
        config_path.write_text(json.dumps(engine_config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        # ---- base model via frozen engine CLI (no --demo)
        engine_base_tmp = stage_root / "engine-base.json"
        command = [
            sys.executable,
            "-m",
            "traceweave_engine",
            "build",
            "--workspace",
            str(workspace),
            "--config",
            str(config_path),
            "--out",
            str(engine_base_tmp),
        ]
        if generated_at_out is not None:
            command += ["--generated-at", generated_at_out]
        if verification_run_out is not None:
            verification_path = config_dir / "verification-run.json"
            verification_path.write_text(
                json.dumps(verification_run_out, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                encoding="utf-8",
            )
            command += ["--verification-run", str(verification_path)]
            # The staged workspace only holds production sources; tests (which
            # carry the static @verifies annotations) live in the full snapshot.
            # Let the engine scan that snapshot for @verifies links only — its
            # files never enter codeContents/codeLocations/coverage A–E.
            command += ["--verification-workspace", str(source_path)]
        completed = _run_cli(command, cwd=stage_root, timeout=float(engine_timeout), label="engine")
        if completed.returncode != 0:
            raise IngestionError(
                "ENGINE_BUILD_FAILED",
                "the frozen traceweave_engine build failed; no evidence model was written",
                {"exitCode": completed.returncode, "stdoutTail": _tail(completed.stdout), "stderrTail": _tail(completed.stderr)},
            )
        try:
            base = json.loads(engine_base_tmp.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            raise IngestionError("ENGINE_OUTPUT_INVALID", "the engine reported success but its output is not valid JSON") from None
        if not isinstance(base, dict) or base.get("schemaVersion") != "traceweave/v1":
            raise IngestionError("ENGINE_OUTPUT_INVALID", "the engine output is not a canonical traceweave/v1 model")
        if base.get("demo") is True:
            raise IngestionError("ENGINE_OUTPUT_INVALID", "real evidence must not be marked as synthetic demo data")
        problems = verify_engine_model(base)
        if problems:
            raise IngestionError("ENGINE_OUTPUT_INVALID", "the engine output failed its own verifier", {"problems": problems[:20]})
        # Explicit real marker: the frozen hierarchy validator requires the
        # optional `demo` key on the base model.  `false` states this bundle is
        # not synthetic demo data; it is not a claim of approval/verification.
        base["demo"] = False
        problems = verify_engine_model(base)
        if problems:
            raise IngestionError("ENGINE_OUTPUT_INVALID", "the engine output failed its verifier after explicit real marking", {"problems": problems[:20]})

        # ---- hierarchy overlay via frozen tw_hierarchy CLI on stable relative names
        (hierarchy_dir / "requirements").mkdir()
        (hierarchy_dir / "trace-model.json").write_bytes(dump_model_json(base).encode("utf-8"))
        (hierarchy_dir / "requirements" / "TOP.doors.csv").write_bytes(raw_by_role["top"])
        (hierarchy_dir / "requirements" / "HLR.doors.csv").write_bytes(raw_by_role["high"])
        (hierarchy_dir / "requirements" / "TRACE_LINKS.doors.csv").write_bytes(raw_by_role["links"])
        extended_tmp = stage_root / "hierarchy-extended.json"
        overlay_tmp = stage_root / "hierarchy-overlay.json"
        hierarchy_command = [
            sys.executable,
            "-m",
            "tw_hierarchy",
            "build",
            "--top",
            "requirements/TOP.doors.csv",
            "--high",
            "requirements/HLR.doors.csv",
            "--base-model",
            "trace-model.json",
            "--links",
            "requirements/TRACE_LINKS.doors.csv",
            "--out",
            str(extended_tmp),
            "--overlay-out",
            str(overlay_tmp),
        ]
        hierarchy_completed = _run_cli(
            hierarchy_command, cwd=hierarchy_dir, timeout=float(hierarchy_timeout), label="hierarchy"
        )
        if hierarchy_completed.returncode != 0:
            raise IngestionError(
                "HIERARCHY_BUILD_FAILED",
                "the frozen tw_hierarchy build failed; no output was written",
                {
                    "exitCode": hierarchy_completed.returncode,
                    "stdoutTail": _tail(hierarchy_completed.stdout),
                    "stderrTail": _tail(hierarchy_completed.stderr),
                },
            )
        try:
            extended = json.loads(extended_tmp.read_text(encoding="utf-8"))
            overlay = json.loads(overlay_tmp.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            raise IngestionError("HIERARCHY_OUTPUT_INVALID", "tw_hierarchy reported success but its output is not valid JSON") from None
        if not isinstance(extended, dict) or not isinstance(overlay, dict):
            raise IngestionError("HIERARCHY_OUTPUT_INVALID", "tw_hierarchy output is not a JSON object")
        hierarchy_problems = verify_hierarchy_model(extended, base=base, allow_partial=True)
        if not hierarchy_problems:
            if extended.get("hierarchy") != overlay:
                hierarchy_problems.append("overlay file differs from extended.hierarchy")
            stripped = {key: value for key, value in extended.items() if key != "hierarchy"}
            if stripped != base:
                hierarchy_problems.append("extended base fields differ from the base model outside hierarchy")
            if overlay.get("sources", {}).get("baseModel", {}).get("file") != BASE_FILENAME:
                hierarchy_problems.append("overlay baseModel source file is not the stable base filename")
        if hierarchy_problems:
            raise IngestionError(
                "HIERARCHY_OUTPUT_INVALID",
                "the hierarchy overlay failed verification; no output was written",
                {"problems": [str(problem) for problem in hierarchy_problems[:20]]},
            )

        base_bytes = dump_model_json(base).encode("utf-8")
        extended_bytes = dump_hierarchy_json(extended).encode("utf-8")
        overlay_bytes = dump_hierarchy_json(extended["hierarchy"]).encode("utf-8")
        _publish_directory(
            out_path,
            {BASE_FILENAME: base_bytes, EXTENDED_FILENAME: extended_bytes, OVERLAY_FILENAME: overlay_bytes},
        )

        stats = base["stats"]
        hstats = overlay["stats"]
        return {
            "requirements": stats["requirements"],
            "covered": stats["covered"],
            "gaps": stats["gaps"],
            "coveragePct": stats["coveragePct"],
            "validLocations": stats["validLocations"],
            "orphanReferences": stats["orphanReferences"],
            "totalAnnotations": stats["totalAnnotations"],
            "issues": stats["issues"],
            "levels": {
                "top": hstats["top"],
                "high": hstats["high"],
                "low": hstats["low"],
                "links": hstats["links"],
                "traceGaps": hstats["traceGaps"],
                "issues": hstats["issues"],
            },
            "files": {"base": BASE_FILENAME, "extended": EXTENDED_FILENAME, "hierarchy": OVERLAY_FILENAME},
            "projectName": base["project"]["name"],
            "baseline": base["project"]["baseline"],
            "generatedAt": base["generatedAt"],
            "idPattern": resolved_pattern,
            "demo": False,
            "warnings": list(validation.get("warnings") or []),
        }
    finally:
        if stage_root is not None:
            shutil.rmtree(stage_root, ignore_errors=True)
