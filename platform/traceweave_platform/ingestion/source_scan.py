"""Real CMake source discovery: thin wrapper over ``traceweave_import.scan``.

SECURITY BOUNDARY: a fresh scan runs ``cmake -S ... -B ...`` which executes
the project's CMakeLists.txt and any scripts it includes/toolchains it loads.
That is arbitrary project code.  This wrapper only adds a bounded subprocess
timeout and an auto-cleaned private build directory; it is NOT an OS sandbox.
Production deployments must run scans in a low-privilege, credential-free
worker/container with CPU/memory/network limits.
"""

from __future__ import annotations

import math
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict

from . import _frozen  # noqa: F401  (ensures sys.path)
from .errors import IngestionError, fail

try:  # pragma: no cover - exercised via import in tests
    from traceweave_import.errors import TraceWeaveImportError
    from traceweave_import.scan import SCAN_SCHEMA_VERSION, scan_project
except Exception as exc:  # pragma: no cover - defensive packaging failure
    raise ImportError(
        "TraceWeave ingestion requires the repository's project_import package next to platform/"
    ) from exc

DEFAULT_SCAN_TIMEOUT = 300.0


def _translate_importer_error(exc: "TraceWeaveImportError") -> IngestionError:
    """Translate an importer error into the stable ingestion error contract.

    @satisfies TW-LLR-048
    """

    details = dict(exc.details) if isinstance(exc.details, dict) else None
    return IngestionError(exc.code or "IMPORT_FAILED", exc.message or "project scan failed", details)


def scan_source(
    source_dir: "str | Path",
    *,
    preset: "str | None" = None,
    generated_at: "str | None" = None,
    build_dir: "str | Path | None" = None,
    timeout: float = DEFAULT_SCAN_TIMEOUT,
    cmake: "str | None" = None,
    config_name: "str | None" = None,
) -> Dict[str, Any]:
    """Scan a real CMake project and return a ``traceweave.project-scan/v1`` dict.

    Parameters are the agreed backend contract plus two optional tuning knobs:
    ``timeout`` (seconds, default 300) and ``cmake`` (executable override).
    ``config_name`` explicitly selects one codemodel configuration for a
    multi-config generator; it defaults to ``None`` and is never guessed.  A
    single-configuration reply works without it.  A multi-configuration reply
    without it fails with the importer's ``MULTI_CONFIG_REQUIRES_CONFIG``
    (``details.available`` lists the advertised names), and an unknown explicit
    name fails with ``UNKNOWN_CONFIG``.

    ``preset=None`` means "run CMake with its own default generator/settings",
    exactly like the existing importer CLI without ``--preset``.  No preset is
    silently guessed; pass a configure preset name explicitly for reproducible
    scope.  When ``build_dir`` is omitted a private temporary directory is
    created, passed to CMake and always removed afterwards.  When it is given
    the caller owns that directory and its cache is kept for inspection.

    The returned scan never contains the absolute source path: its
    ``project.sourceDir`` is the logical ``"."`` and source/build paths are
    relative.  CMake configure failures are mapped to :class:`IngestionError`
    (``CONFIGURE_FAILED`` / ``CONFIGURE_TIMEOUT`` ...), never partial output.

    @satisfies TW-LLR-047
    @satisfies TW-LLR-048
    """

    if not isinstance(source_dir, (str, Path)) or not str(source_dir).strip():
        raise fail("INVALID_ARGUMENT", "source_dir must be a filesystem directory path")
    if preset is not None and (not isinstance(preset, str) or not preset.strip()):
        raise fail("INVALID_ARGUMENT", "preset must be a non-empty string or None")
    if generated_at is not None and not isinstance(generated_at, str):
        raise fail("INVALID_GENERATED_AT", "generated_at must be an ISO-8601 UTC string ending in Z")
    if build_dir is not None and (not isinstance(build_dir, (str, Path)) or not str(build_dir).strip()):
        raise fail("INVALID_ARGUMENT", "build_dir must be a filesystem directory path or None")
    try:
        timeout_value = float(timeout)
    except (TypeError, ValueError):
        raise fail("INVALID_ARGUMENT", "timeout must be a positive number of seconds") from None
    if not math.isfinite(timeout_value) or timeout_value <= 0:
        raise fail("INVALID_ARGUMENT", "timeout must be a positive number of seconds")

    own_temp: "Path | None" = None
    effective_build_dir: "Path | None" = None
    try:
        if build_dir is None:
            own_temp = Path(tempfile.mkdtemp(prefix="tw-ingest-scan-"))
            effective_build_dir = own_temp
        else:
            effective_build_dir = Path(build_dir).expanduser()
        try:
            document = scan_project(
                str(source_dir),
                preset=preset,
                build_dir=str(effective_build_dir),
                generated_at=generated_at,
                timeout=timeout_value,
                cmake=cmake,
                config_name=config_name,
            )
        except TraceWeaveImportError as exc:
            raise _translate_importer_error(exc) from None
        except KeyboardInterrupt:
            raise IngestionError("SCAN_INTERRUPTED", "project scan was interrupted") from None
        except OSError as exc:
            raise IngestionError(
                "SCAN_EXEC_FAILED",
                "project scan failed before producing a result",
                {"reason": exc.strerror or type(exc).__name__},
            ) from None

        if not isinstance(document, dict) or document.get("schemaVersion") != SCAN_SCHEMA_VERSION:
            raise IngestionError("SCAN_INVALID_OUTPUT", "the importer returned an unexpected scan document")
        if not isinstance(document.get("sources"), list):
            raise IngestionError("SCAN_INVALID_OUTPUT", "the importer scan has no sources array")
        return document
    finally:
        if own_temp is not None:
            shutil.rmtree(own_temp, ignore_errors=True)
