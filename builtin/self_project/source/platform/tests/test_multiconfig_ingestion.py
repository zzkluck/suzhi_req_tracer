"""Tests for explicit multi-configuration selection through source ingestion.

The platform wrapper never guesses a configuration: ``config_name`` defaults to
``None`` and is forwarded unchanged to the importer, which keeps its original
``MULTI_CONFIG_REQUIRES_CONFIG`` / ``UNKNOWN_CONFIG`` behaviour.

Run from the repository root with only the standard library::

    python -m unittest discover -s platform/tests -t platform -p "test_multiconfig_ingestion.py" -v

No real CMake executable is invoked: the integration cases patch the importer's
File API transport with an in-memory reply double.
"""

from __future__ import annotations

import inspect
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

_HERE = Path(__file__).resolve()
_PLATFORM_ROOT = _HERE.parents[1]
_REPO_ROOT = _PLATFORM_ROOT.parent
_PROJECT_IMPORT_ROOT = _REPO_ROOT / "project_import"
for _path in (str(_PLATFORM_ROOT), str(_PROJECT_IMPORT_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from traceweave_import import cmake_api  # noqa: E402
from traceweave_import.errors import TraceWeaveImportError  # noqa: E402
from traceweave_import.scan import SCAN_SCHEMA_VERSION  # noqa: E402
from traceweave_platform.ingestion import IngestionError, source_scan  # noqa: E402
from traceweave_platform.ingestion.source_scan import scan_source  # noqa: E402

_FIXED_TIME = "2026-06-01T00:00:00Z"
_MULTI_CONFIG_MESSAGE = (
    "this reply describes multiple configurations; pass --config <name> explicitly (the importer never guesses)"
)


def _fake_scan_document() -> dict:
    return {"schemaVersion": SCAN_SCHEMA_VERSION, "sources": [], "sentinel": "from-mocked-importer"}


def _make_temp_dir(prefix: str) -> Path:
    # Created with plain Path.mkdir rather than tempfile.mkdtemp so the suite
    # also runs under restricted Windows sandbox ACLs.
    root = Path(tempfile.gettempdir()) / f"{prefix}{uuid.uuid4().hex}"
    root.mkdir()
    return root


class TestScanSourceConfigNamePassThrough(unittest.TestCase):
    """The wrapper forwards config_name and leaves every other argument intact."""

    def setUp(self) -> None:
        self.temp = _make_temp_dir("tw-platform-config-")
        self.addCleanup(shutil.rmtree, str(self.temp), True)
        self.source = self.temp / "project"
        self.source.mkdir()
        self.build = self.temp / "build"
        self.build.mkdir()
        (self.source / "CMakeLists.txt").write_text(
            "cmake_minimum_required(VERSION 3.16)\nproject(config_name_wrapper_test NONE)\n",
            encoding="utf-8",
        )

    def test_explicit_config_name_is_forwarded_to_scan_project(self) -> None:
        """@verifies TW-LLR-047"""

        document = _fake_scan_document()
        observed = {}

        def fake_scan_project(source, **kwargs):
            observed["source"] = source
            observed["kwargs"] = kwargs
            observed["build_dir_exists_during_scan"] = Path(kwargs["build_dir"]).is_dir()
            return document

        with mock.patch.object(source_scan, "scan_project", side_effect=fake_scan_project) as scan_mock:
            result = scan_source(self.source, build_dir=self.build, config_name="Debug")

        self.assertIs(result, document)
        self.assertEqual(scan_mock.call_count, 1)
        self.assertEqual(observed["source"], str(self.source))
        self.assertEqual(observed["kwargs"]["config_name"], "Debug")
        self.assertTrue(observed["build_dir_exists_during_scan"])

    def test_omitted_config_name_is_forwarded_as_none_not_a_guessed_default(self) -> None:
        """@verifies TW-LLR-047"""

        with mock.patch.object(source_scan, "scan_project", return_value=_fake_scan_document()) as scan_mock:
            scan_source(self.source, build_dir=self.build)

        kwargs = scan_mock.call_args.kwargs
        self.assertIn("config_name", kwargs)
        self.assertIsNone(kwargs["config_name"])

    def test_signature_exposes_optional_keyword_only_config_name(self) -> None:
        """@verifies TW-LLR-047"""

        parameter = inspect.signature(scan_source).parameters["config_name"]
        self.assertEqual(parameter.kind, inspect.Parameter.KEYWORD_ONLY)
        self.assertIsNone(parameter.default)

    def test_existing_parameters_are_forwarded_unchanged(self) -> None:
        """@verifies TW-LLR-047
        @verifies TW-LLR-048
        """

        with mock.patch.object(source_scan, "scan_project", return_value=_fake_scan_document()) as scan_mock:
            scan_source(
                self.source,
                preset="adm-core",
                generated_at=_FIXED_TIME,
                build_dir=self.build,
                timeout=12.5,
                cmake="cmake-double",
                config_name="RelWithDebInfo",
            )

        kwargs = scan_mock.call_args.kwargs
        self.assertEqual(
            kwargs,
            {
                "preset": "adm-core",
                "build_dir": str(self.build),
                "generated_at": _FIXED_TIME,
                "timeout": 12.5,
                "cmake": "cmake-double",
                "config_name": "RelWithDebInfo",
            },
        )
        # The caller-owned build directory is neither replaced nor removed.
        self.assertTrue(self.build.is_dir())

    def test_importer_configuration_errors_keep_code_message_and_available_details(self) -> None:
        """@verifies TW-LLR-047
        @verifies TW-LLR-048
        """

        cases = [
            (
                "MULTI_CONFIG_REQUIRES_CONFIG",
                _MULTI_CONFIG_MESSAGE,
                {"available": ["Debug", "Release"], "generatorMultiConfig": True},
            ),
            (
                "UNKNOWN_CONFIG",
                "configuration 'Bogus' is not present in the codemodel reply",
                {"requested": "Bogus", "available": ["Debug", "Release"]},
            ),
        ]
        for code, message, details in cases:
            with self.subTest(code=code):
                importer_error = TraceWeaveImportError(code, message, dict(details))
                with mock.patch.object(source_scan, "scan_project", side_effect=importer_error):
                    with self.assertRaises(IngestionError) as caught:
                        scan_source(
                            self.source,
                            build_dir=self.build,
                            config_name=None if code.startswith("MULTI") else "Bogus",
                        )
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(caught.exception.message, message)
                self.assertEqual(caught.exception.details, details)
                self.assertEqual(caught.exception.category, "cmake-configure")


class TestSourceScanWithFileApiReplyDouble(unittest.TestCase):
    """End-to-end wrapper + importer selection against an in-memory reply double."""

    def setUp(self) -> None:
        self.temp = _make_temp_dir("tw-platform-config-reply-")
        self.addCleanup(shutil.rmtree, str(self.temp), True)
        self.source = self.temp / "project"
        self.source.mkdir()
        self.build = self.temp / "build"
        self.build.mkdir()
        (self.source / "CMakeLists.txt").write_text(
            "cmake_minimum_required(VERSION 3.16)\nproject(config_name_reply_test NONE)\n",
            encoding="utf-8",
        )

    def _scan_with_reply(self, configuration_names, **scan_kwargs):
        reply = cmake_api.FileApiReply(
            reply_dir=self.temp / "fake-reply",
            index={},
            codemodel={
                "kind": "codemodel",
                "configurations": [{"name": name, "targets": []} for name in configuration_names],
            },
            codemodel_file=self.temp / "fake-reply" / "codemodel.json",
        )
        with mock.patch.object(cmake_api, "run_configure", return_value={"exitCode": 0}) as run_mock, mock.patch.object(
            cmake_api, "read_reply", return_value=reply
        ) as read_mock:
            result = scan_source(self.source, build_dir=self.build, **scan_kwargs)
        return result, run_mock, read_mock

    def test_single_configuration_without_config_name_succeeds(self) -> None:
        """@verifies TW-LLR-046
        @verifies TW-LLR-048
        """

        scan, run_mock, read_mock = self._scan_with_reply(["Debug"], cmake="cmake-double")

        self.assertEqual(scan["schemaVersion"], SCAN_SCHEMA_VERSION)
        self.assertEqual(scan["config"]["configName"], "Debug")
        self.assertEqual(scan["cmake"]["buildType"], "Debug")
        self.assertEqual(scan["sources"], [])
        self.assertEqual(run_mock.call_count, 1)
        self.assertEqual(read_mock.call_count, 1)
        configure_kwargs = run_mock.call_args.kwargs
        self.assertEqual(configure_kwargs["cmake_exe"], "cmake-double")
        self.assertEqual(configure_kwargs["timeout"], 300.0)

    def test_multi_configuration_without_config_name_still_requires_explicit_choice(self) -> None:
        """@verifies TW-LLR-046
        @verifies TW-LLR-047
        @verifies TW-LLR-048
        """

        with self.assertRaises(IngestionError) as caught:
            self._scan_with_reply(["Debug", "Release"], cmake="cmake-double")

        error = caught.exception
        self.assertEqual(error.code, "MULTI_CONFIG_REQUIRES_CONFIG")
        self.assertEqual(error.message, _MULTI_CONFIG_MESSAGE)
        self.assertEqual(error.category, "cmake-configure")
        self.assertEqual(error.details, {"available": ["Debug", "Release"], "generatorMultiConfig": True})

    def test_multi_configuration_with_explicit_config_name_selects_that_configuration(self) -> None:
        """@verifies TW-LLR-047
        @verifies TW-LLR-048
        """

        for requested in ("Debug", "Release"):
            with self.subTest(config_name=requested):
                scan, run_mock, _read_mock = self._scan_with_reply(
                    ["Debug", "Release"], cmake="cmake-double", config_name=requested
                )
                self.assertEqual(scan["config"]["configName"], requested)
                self.assertEqual(scan["cmake"]["buildType"], requested)
                self.assertEqual(scan["schemaVersion"], SCAN_SCHEMA_VERSION)
                self.assertEqual(run_mock.call_count, 1)

    def test_unknown_explicit_config_name_reports_available_configurations(self) -> None:
        """@verifies TW-LLR-047
        @verifies TW-LLR-048
        """

        with self.assertRaises(IngestionError) as caught:
            self._scan_with_reply(["Debug", "Release"], cmake="cmake-double", config_name="Bogus")

        error = caught.exception
        self.assertEqual(error.code, "UNKNOWN_CONFIG")
        self.assertEqual(error.message, "configuration 'Bogus' is not present in the codemodel reply")
        self.assertEqual(error.details, {"requested": "Bogus", "available": ["Debug", "Release"]})
        self.assertEqual(error.category, "cmake-configure")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
