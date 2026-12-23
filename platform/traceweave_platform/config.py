"""Runtime configuration and limits (environment overridable)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Iterable, Optional


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"环境变量 {name} 必须是整数") from exc
    if value <= 0:
        raise ValueError(f"环境变量 {name} 必须大于 0")
    return value


@dataclass(frozen=True)
class Limits:
    """Resource limits.  All byte limits are generous for local Phase 1 use."""

    max_body_bytes: int = 32 * 1024 * 1024          # JSON request body
    max_upload_bytes: int = 32 * 1024 * 1024        # decoded archive upload
    max_extracted_bytes: int = 256 * 1024 * 1024    # archive extraction total
    max_archive_files: int = 5000
    max_source_files: int = 5000                    # server-path snapshot copy
    max_source_bytes: int = 256 * 1024 * 1024
    max_source_file_bytes: int = 64 * 1024 * 1024
    max_verification_report_bytes: int = 8 * 1024 * 1024   # JUnit XML bytes
    max_verification_cases: int = 20000                    # JUnit testcase count
    max_verification_metadata_bytes: int = 256 * 1024      # metadata JSON bytes

    def with_env(self) -> "Limits":
        return replace(
            self,
            max_body_bytes=_env_int("TRACEWEAVE_MAX_BODY_BYTES", self.max_body_bytes),
            max_upload_bytes=_env_int("TRACEWEAVE_MAX_UPLOAD_BYTES", self.max_upload_bytes),
            max_extracted_bytes=_env_int("TRACEWEAVE_MAX_EXTRACTED_BYTES", self.max_extracted_bytes),
            max_archive_files=_env_int("TRACEWEAVE_MAX_ARCHIVE_FILES", self.max_archive_files),
            max_source_files=_env_int("TRACEWEAVE_MAX_SOURCE_FILES", self.max_source_files),
            max_source_bytes=_env_int("TRACEWEAVE_MAX_SOURCE_BYTES", self.max_source_bytes),
            max_verification_report_bytes=_env_int("TRACEWEAVE_MAX_VERIFICATION_REPORT_BYTES", self.max_verification_report_bytes),
            max_verification_cases=_env_int("TRACEWEAVE_MAX_VERIFICATION_CASES", self.max_verification_cases),
            max_verification_metadata_bytes=_env_int("TRACEWEAVE_MAX_VERIFICATION_METADATA_BYTES", self.max_verification_metadata_bytes),
        )


@dataclass
class PlatformConfig:
    """Runtime configuration rooted at the single private ``data_dir``.

    @satisfies TW-LLR-124
    """

    data_dir: Path
    studio_dist: Optional[Path] = None
    console_dir: Optional[Path] = None
    builtin_dir: Optional[Path] = None
    allow_source_roots: tuple[Path, ...] = ()
    workers: int = 2
    limits: Limits = field(default_factory=Limits)

    def __post_init__(self) -> None:
        self.data_dir = Path(self.data_dir)
        self.studio_dist = Path(self.studio_dist) if self.studio_dist is not None else None
        self.console_dir = Path(self.console_dir) if self.console_dir is not None else None
        if self.builtin_dir is None:
            raw_builtin = os.environ.get("TRACEWEAVE_BUILTIN_DIR", "").strip()
            if raw_builtin:
                self.builtin_dir = Path(raw_builtin).expanduser().resolve()
        else:
            self.builtin_dir = Path(self.builtin_dir).expanduser().resolve()
        self.allow_source_roots = tuple(Path(p) for p in self.allow_source_roots)
        self.workers = max(1, int(self.workers))

    @classmethod
    def create(
        cls,
        data_dir: str | os.PathLike[str],
        *,
        studio_dist: Optional[str | os.PathLike[str]] = None,
        console_dir: Optional[str | os.PathLike[str]] = None,
        builtin_dir: Optional[str | os.PathLike[str]] = None,
        allow_source_roots: Iterable[str | os.PathLike[str]] = (),
        workers: Optional[int] = None,
        limits: Optional[Limits] = None,
        use_env: bool = True,
    ) -> "PlatformConfig":
        resolved_limits = limits if limits is not None else Limits()
        if use_env:
            resolved_limits = resolved_limits.with_env()
        resolved_workers = workers if workers is not None else _env_int("TRACEWEAVE_WORKERS", 2)
        return cls(
            data_dir=Path(data_dir),
            studio_dist=Path(studio_dist) if studio_dist is not None else None,
            console_dir=Path(console_dir) if console_dir is not None else None,
            builtin_dir=Path(builtin_dir) if builtin_dir is not None else None,
            allow_source_roots=tuple(Path(p) for p in allow_source_roots),
            workers=resolved_workers,
            limits=resolved_limits,
        )
