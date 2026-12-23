"""Typed errors shared by the service and the HTTP layer."""

from __future__ import annotations

from typing import Any, Mapping, Optional


class PlatformError(Exception):
    """An expected, user-reportable error.

    ``status`` and ``code`` map directly onto the JSON error envelope:
    ``{"error": {"code": ..., "message": ..., "details": {...}}}``.

    @satisfies TW-LLR-105
    """

    status = 400
    code = "VALIDATION_ERROR"

    def __init__(
        self,
        message: str,
        *,
        code: Optional[str] = None,
        status: Optional[int] = None,
        details: Optional[Mapping[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.message = str(message)
        if code is not None:
            self.code = code
        if status is not None:
            self.status = int(status)
        self.details = dict(details) if details else None

    def to_dict(self) -> dict[str, Any]:
        """Render the stable ``{"error": {"code", "message", "details"?}}`` envelope.

        @satisfies TW-LLR-105
        """

        err: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details:
            err["details"] = self.details
        return {"error": err}


class ValidationError(PlatformError):
    status = 400
    code = "VALIDATION_ERROR"


class NotFoundError(PlatformError):
    status = 404
    code = "NOT_FOUND"


class ConflictError(PlatformError):
    status = 409
    code = "CONFLICT"


class PayloadTooLargeError(PlatformError):
    status = 413
    code = "PAYLOAD_TOO_LARGE"


class IngestionError(PlatformError):
    """An ingestion validation/build failure surfaced as a user-facing 422."""

    status = 422
    code = "INGESTION_ERROR"

    def __init__(
        self,
        message: str,
        *,
        details: Optional[Mapping[str, Any]] = None,
        upstream_code: Optional[str] = None,
    ) -> None:
        merged: dict[str, Any] = dict(details or {})
        if upstream_code:
            merged.setdefault("upstreamCode", upstream_code)
        super().__init__(message, details=merged or None)


class IngestionUnavailable(PlatformError):
    status = 503
    code = "SERVICE_UNAVAILABLE"


class InternalError(PlatformError):
    status = 500
    code = "INTERNAL_ERROR"
