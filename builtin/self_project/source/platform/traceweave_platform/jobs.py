"""Background job execution over a bounded thread pool."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:  # pragma: no cover
    from .service import PlatformService

logger = logging.getLogger("traceweave_platform.jobs")


class JobManager:
    """Submits job IDs to a worker pool; all state lives in SQLite.

    With ``enabled=False`` (used by deterministic tests) ``submit`` is a no-op
    and the service's ``run_job`` can be driven manually.
    """

    def __init__(self, service: "PlatformService", *, workers: int = 2, enabled: bool = True) -> None:
        self._service = service
        self._enabled = enabled
        self._lock = threading.Lock()
        self._closed = False
        self._executor: Optional[ThreadPoolExecutor] = None
        if enabled:
            self._executor = ThreadPoolExecutor(
                max_workers=max(1, int(workers)),
                thread_name_prefix="tw-job",
            )

    @property
    def enabled(self) -> bool:
        return self._enabled

    def submit(self, job_id: str) -> None:
        """Queue a job, refusing new submissions once shutdown has started.

        @satisfies TW-LLR-123
        """

        executor = self._executor
        if not self._enabled or executor is None:
            return
        with self._lock:
            if self._closed:
                raise RuntimeError("job manager is closed")
            executor.submit(self._execute, job_id)

    def _execute(self, job_id: str) -> None:
        try:
            self._service.run_job(job_id)
        except BaseException:  # never let a worker die silently
            logger.exception("unhandled error while running job %s", job_id)
            try:
                self._service.mark_job_crashed(job_id)
            except Exception:
                logger.exception("could not mark crashed job %s as failed", job_id)

    def submit_many(self, job_ids: list[str]) -> None:
        for job_id in job_ids:
            self.submit(job_id)

    def shutdown(self, *, wait: bool = True) -> None:
        """Idempotently close the pool, waiting for or interrupting running jobs.

        @satisfies TW-LLR-123
        """

        with self._lock:
            if self._closed:
                return
            self._closed = True
            executor = self._executor
        if executor is not None:
            executor.shutdown(wait=wait, cancel_futures=False)
