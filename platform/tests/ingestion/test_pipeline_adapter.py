"""Pure stdlib tests for the real ingestion pipeline adapter (TW-LLR-057).

This adapter is the boundary between the HTTP/job service and the separately
owned ingestion package.  These tests inject fake ingestion modules so no
CMake, HTTP server or background worker is required.
"""

from __future__ import annotations

import builtins
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

_HERE = Path(__file__).resolve()
_PLATFORM_DIR = _HERE.parents[2]
if str(_PLATFORM_DIR) not in sys.path:
    sys.path.insert(0, str(_PLATFORM_DIR))

import traceweave_platform  # noqa: E402
from traceweave_platform import pipeline as pipeline_module  # noqa: E402
from traceweave_platform.errors import (  # noqa: E402
    IngestionError as PlatformIngestionError,
    IngestionUnavailable,
)
from traceweave_platform.pipeline import RealPipeline, _load_ingestion  # noqa: E402


class _UpstreamError(Exception):
    """Mimic an ingestion-owned exception carrying code/message/details."""

    def __init__(self, code: str, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


class _FakeIngestion:
    def __init__(self, exc: BaseException) -> None:
        self.exc = exc
        self.calls: list[tuple[str, dict]] = []

    def scan_source(self, source_dir, **kwargs):
        self.calls.append(("scan_source", {"source_dir": source_dir, **kwargs}))
        raise self.exc

    def validate_requirements(self, files):
        self.calls.append(("validate_requirements", {"files": files}))
        raise self.exc

    def build_evidence_bundle(self, **kwargs):
        self.calls.append(("build_evidence_bundle", kwargs))
        raise self.exc


class PipelineAdapterTests(unittest.TestCase):
    def test_load_ingestion_is_lazy_and_reports_missing_or_incomplete_package(self) -> None:
        """Lazy loader returns the real package and maps missing/incomplete imports to 503.

        @verifies TW-LLR-057
        """
        real_module = _load_ingestion()
        self.assertEqual(real_module.__name__, "traceweave_platform.ingestion")
        for name in ("scan_source", "validate_requirements", "build_evidence_bundle"):
            self.assertTrue(callable(getattr(real_module, name, None)), name)

        real_import = builtins.__import__

        def missing_hook(name, globals=None, locals=None, fromlist=(), level=0):
            if name == "traceweave_platform" and fromlist and "ingestion" in fromlist:
                raise ImportError("simulated missing ingestion module")
            return real_import(name, globals, locals, fromlist, level)

        with mock.patch("builtins.__import__", side_effect=missing_hook):
            with self.assertRaises(IngestionUnavailable) as caught:
                _load_ingestion()
        err = caught.exception
        self.assertEqual(err.status, 503)
        self.assertEqual(err.code, "SERVICE_UNAVAILABLE")
        self.assertIn("traceweave_platform.ingestion", err.message)
        self.assertEqual(err.details, {"reason": "ImportError"})
        self.assertEqual(err.to_dict()["error"]["code"], "SERVICE_UNAVAILABLE")

        incomplete = types.SimpleNamespace(
            scan_source=lambda *args, **kwargs: {},
            validate_requirements=lambda files: {},
        )
        with mock.patch.object(traceweave_platform, "ingestion", incomplete, create=True):
            with self.assertRaises(IngestionUnavailable) as caught:
                _load_ingestion()
        err = caught.exception
        self.assertEqual(err.status, 503)
        self.assertEqual(err.code, "SERVICE_UNAVAILABLE")
        self.assertEqual(err.details, {"missing": ["build_evidence_bundle"]})
        self.assertIn("build_evidence_bundle", err.message)
        # Patching the package attribute must not corrupt the real lazy import.
        self.assertIs(_load_ingestion(), real_module)

    def test_real_pipeline_imports_ingestion_lazily_and_normalizes_results(self) -> None:
        """Constructing RealPipeline does not import; methods import and return plain dicts.

        @verifies TW-LLR-057
        """
        with mock.patch.object(pipeline_module, "_load_ingestion", wraps=_load_ingestion) as load_mock:
            pipeline = RealPipeline()
            load_mock.assert_not_called()
            result = pipeline.validate_requirements({"low": b"ID,Content\r\nREQ-1,Hello\r\n"})
            load_mock.assert_called_once_with()
        self.assertIsInstance(result, dict)
        self.assertEqual(result["counts"], {"top": 0, "high": 0, "low": 1, "links": 0})
        self.assertEqual(result["idPattern"], r"REQ-\d+")

        # Mapping-like ingestion results are normalized to a plain dict for the service.
        class _MappingResult(dict):
            pass

        fake = types.SimpleNamespace(
            scan_source=lambda *args, **kwargs: ({"schemaVersion": "scan"}, {"info": 1}),
            validate_requirements=lambda files: _MappingResult(counts={"low": 1}),
            build_evidence_bundle=lambda **kwargs: _MappingResult(requirements=1),
        )
        with mock.patch.object(traceweave_platform, "ingestion", fake, create=True):
            pipeline = RealPipeline()
            scan, info = pipeline.scan_source(Path("."))
            self.assertEqual(scan, {"schemaVersion": "scan"})
            self.assertEqual(info, {"info": 1})
            normalized = pipeline.validate_requirements({"low": b"x"})
            self.assertIs(type(normalized), dict)
            self.assertEqual(normalized, {"counts": {"low": 1}})
            built = pipeline.build_evidence_bundle(
                source_dir=Path("."),
                scan={"schemaVersion": "scan"},
                requirement_files={"low": Path("low.csv")},
                out_dir=Path("out"),
                project_name="Demo",
            )
            self.assertIs(type(built), dict)
            self.assertEqual(built, {"requirements": 1})

    def test_real_pipeline_wraps_ingestion_errors_as_422_with_upstream_code(self) -> None:
        """Ingestion-owned errors become 422 INGESTION_ERROR with details.upstreamCode.

        @verifies TW-LLR-057
        """
        cases = [
            (
                "scan_source",
                lambda pipeline: pipeline.scan_source("/tmp/source"),
                _UpstreamError("CONFIGURE_FAILED", "CMake configure failed", {"exitCode": 1}),
                {"exitCode": 1},
            ),
            (
                "validate_requirements",
                lambda pipeline: pipeline.validate_requirements({"low": b"SECRET-CELL"}),
                _UpstreamError(
                    "INVALID_SIMPLIFIED_CSV",
                    "low requirements CSV is invalid: malformed CSV",
                    {"role": "low", "row": 2, "column": "raw"},
                ),
                {"role": "low", "row": 2, "column": "raw"},
            ),
            (
                "build_evidence_bundle",
                lambda pipeline: pipeline.build_evidence_bundle(
                    source_dir=Path("."),
                    scan={},
                    requirement_files={},
                    out_dir=Path("."),
                    project_name="Demo",
                ),
                _UpstreamError(
                    "ENGINE_TIMEOUT",
                    "the frozen engine step did not finish before the timeout; no output was written",
                    {"timeoutSeconds": 1.0},
                ),
                {"timeoutSeconds": 1.0},
            ),
        ]
        for method_name, invoke, upstream, expected_details in cases:
            with self.subTest(method=method_name):
                fake = _FakeIngestion(upstream)
                with mock.patch.object(traceweave_platform, "ingestion", fake, create=True):
                    pipeline = RealPipeline()
                    with self.assertRaises(PlatformIngestionError) as caught:
                        invoke(pipeline)
                err = caught.exception
                self.assertIsInstance(err, PlatformIngestionError)
                self.assertNotIsInstance(err, IngestionUnavailable)
                self.assertEqual(err.status, 422)
                self.assertEqual(err.code, "INGESTION_ERROR")
                self.assertEqual(err.message, upstream.message)
                self.assertEqual(err.details["upstreamCode"], upstream.code)
                for key, value in expected_details.items():
                    self.assertEqual(err.details[key], value)
                envelope = err.to_dict()["error"]
                self.assertEqual(envelope["code"], "INGESTION_ERROR")
                self.assertEqual(envelope["message"], upstream.message)
                self.assertEqual(envelope["details"]["upstreamCode"], upstream.code)
                self.assertEqual([call[0] for call in fake.calls], [method_name])

    def test_real_pipeline_preserves_unexpected_exceptions_without_wrapping(self) -> None:
        """Unexpected ingestion failures pass through unchanged for generic backend handling.

        @verifies TW-LLR-057
        """
        boom = RuntimeError("unexpected failure")
        fake = _FakeIngestion(boom)
        with mock.patch.object(traceweave_platform, "ingestion", fake, create=True):
            pipeline = RealPipeline()
            calls = [
                lambda: pipeline.scan_source("/tmp/source"),
                lambda: pipeline.validate_requirements({"low": b"x"}),
                lambda: pipeline.build_evidence_bundle(
                    source_dir=Path("."),
                    scan={},
                    requirement_files={},
                    out_dir=Path("."),
                    project_name="Demo",
                ),
            ]
            for invoke in calls:
                with self.assertRaises(RuntimeError) as caught:
                    invoke()
                self.assertIs(caught.exception, boom)
                self.assertNotIsInstance(caught.exception, PlatformIngestionError)
                self.assertEqual(caught.exception.message if hasattr(caught.exception, "message") else str(caught.exception), "unexpected failure")

        # Platform-level ingestion errors/unavailability are never double-wrapped.
        already = PlatformIngestionError("readable message", details={"role": "low"}, upstream_code="INVALID_LOW_CSV")
        with self.assertRaises(PlatformIngestionError) as caught:
            pipeline_module._wrap_ingestion_error(already)
        self.assertIs(caught.exception, already)
        unavailable = IngestionUnavailable("missing ingestion")
        with self.assertRaises(IngestionUnavailable) as caught:
            pipeline_module._wrap_ingestion_error(unavailable)
        self.assertIs(caught.exception, unavailable)


if __name__ == "__main__":
    unittest.main(verbosity=2)
