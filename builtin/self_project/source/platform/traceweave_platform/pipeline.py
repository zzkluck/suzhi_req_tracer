"""Adapter around the separately-owned ingestion package.

The ingestion implementation lives in ``traceweave_platform.ingestion`` and is
provided by the platform-ingest workstream.  It is imported lazily so the API,
storage and job layers remain importable and testable without it (tests inject a
fake pipeline with the same three methods).

Agreed interface:
    scan_source(source_dir, *, preset=None, generated_at=None, config_name=None, build_dir=None) -> dict
    validate_requirements(files: Mapping[str, bytes]) -> dict
    build_evidence_bundle(*, source_dir: Path, scan: Mapping, requirement_files:
        Mapping[str, Path], out_dir: Path, project_name: str, baseline: str|None,
        id_pattern: str|None, generated_at: str|None,
        verification_run: Mapping|None = None) -> dict
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Optional

from .errors import IngestionError, IngestionUnavailable


def _load_ingestion() -> Any:
    """Lazily import the ingestion package and check its required callables.

    @satisfies TW-LLR-057
    """

    try:
        from traceweave_platform import ingestion as module  # type: ignore[attr-defined]
    except Exception as exc:  # ImportError, or a partially merged module error
        raise IngestionUnavailable(
            "导入管线不可用：未找到 traceweave_platform.ingestion（请确认 platform-ingest 模块已合入）",
            details={"reason": type(exc).__name__},
        ) from exc
    missing = [
        name
        for name in ("scan_source", "validate_requirements", "build_evidence_bundle")
        if not callable(getattr(module, name, None))
    ]
    if missing:
        raise IngestionUnavailable(
            "导入管线接口不完整：缺少 " + ", ".join(missing),
            details={"missing": missing},
        )
    return module


def _wrap_ingestion_error(exc: BaseException) -> None:
    """Translate an ingestion-owned exception into our HTTP-facing error.

    @satisfies TW-LLR-057
    """

    if isinstance(exc, IngestionError):
        raise exc
    if isinstance(exc, IngestionUnavailable):
        raise exc
    code = getattr(exc, "code", None)
    message = getattr(exc, "message", None)
    if isinstance(code, str) and isinstance(message, str) and message:
        details = getattr(exc, "details", None)
        if not isinstance(details, Mapping):
            details = {"detail": str(details)} if details is not None else {}
        raise IngestionError(message, details=dict(details), upstream_code=code) from exc
    raise exc


class RealPipeline:
    """Thin, tolerant wrapper over the real ingestion functions.

    @satisfies TW-LLR-057
    """

    def scan_source(
        self,
        source_dir: Path,
        *,
        preset: Optional[str] = None,
        generated_at: Optional[str] = None,
        config_name: Optional[str] = None,
    ) -> tuple[dict, dict]:
        """Run the real source scanner and normalize its result for the service.

        @satisfies TW-LLR-048
        @satisfies TW-LLR-057
        """

        module = _load_ingestion()
        try:
            result = module.scan_source(Path(source_dir), preset=preset, generated_at=generated_at, config_name=config_name)
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as exc:
            _wrap_ingestion_error(exc)
            raise
        info: dict = {}
        if isinstance(result, tuple):
            if len(result) == 2:
                scan, raw_info = result
                info = dict(raw_info) if isinstance(raw_info, Mapping) else {}
            elif len(result) == 1:
                scan = result[0]
            else:
                raise IngestionError("导入管线 scan_source 返回值格式无效")
        else:
            scan = result
        if not isinstance(scan, Mapping):
            raise IngestionError("导入管线 scan_source 未返回扫描文档")
        return dict(scan), info

    def validate_requirements(self, files: Mapping[str, bytes]) -> dict:
        """Validate requirement bytes through the lazily imported ingestion layer.

        @satisfies TW-LLR-057
        """

        module = _load_ingestion()
        try:
            result = module.validate_requirements(dict(files))
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as exc:
            _wrap_ingestion_error(exc)
            raise
        if not isinstance(result, Mapping):
            raise IngestionError("导入管线 validate_requirements 未返回统计结果")
        return dict(result)

    def build_evidence_bundle(
        self,
        *,
        source_dir: Path,
        scan: Mapping[str, Any],
        requirement_files: Mapping[str, Path],
        out_dir: Path,
        project_name: str,
        baseline: Optional[str] = None,
        id_pattern: Optional[str] = None,
        generated_at: Optional[str] = None,
        verification_run: Optional[Mapping[str, Any]] = None,
    ) -> dict:
        """Build an evidence bundle through the lazily imported ingestion layer.

        @satisfies TW-LLR-057
        """

        module = _load_ingestion()
        kwargs: dict[str, Any] = {
            "source_dir": Path(source_dir),
            "scan": dict(scan),
            "requirement_files": {key: Path(value) for key, value in requirement_files.items()},
            "out_dir": Path(out_dir),
            "project_name": project_name,
            "baseline": baseline,
            "id_pattern": id_pattern,
            "generated_at": generated_at,
        }
        # Only pass the optional verification projection when a report was
        # explicitly linked, so fake/legacy pipelines keep their old signature.
        if verification_run is not None:
            kwargs["verification_run"] = verification_run
        try:
            result = module.build_evidence_bundle(**kwargs)
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as exc:
            _wrap_ingestion_error(exc)
            raise
        if isinstance(result, tuple) and result and isinstance(result[0], Mapping):
            result = result[0]
        if not isinstance(result, Mapping):
            raise IngestionError("导入管线 build_evidence_bundle 未返回摘要结果")
        return dict(result)
