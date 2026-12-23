#!/usr/bin/env python3
"""Run the standard-library unittest discovery and emit deterministic JUnit XML.

This is a thin adapter around ``unittest.TestLoader.discover`` and
``unittest.TextTestRunner``.  It does not replace or reimplement unittest's
collection semantics: the same start directory, pattern and top-level directory
select the same tests, and the console output/exit status remain those of
unittest (non-zero for failures, errors and unexpected successes; skips and
expected failures do not fail the run).

The added value is a machine-readable report whose testcase identifiers are
stable across machines and working directories:

    classname = "<repo-relative-posix-test-file>::<class qualname>"
    name      = "<test method name>"

Top-level function tests use the file as their classname.  Class/module fixture
failures (``setUpClass``, ``tearDownClass``, ``setUpModule``, ``tearDownModule``)
and import failures become additional error (or skipped) testcases; no fixture
failure is lost just because the individual test methods never ran.

Usage (from the repository root):

    python3 tools/self_management/unittest_junit.py \
        --output artifacts/ci/raw/platform-tests.xml \
        --label platform-tests \
        --start-dir platform/tests --top-level platform -v

``--cwd hierarchy`` emulates a GitHub Actions ``working-directory: hierarchy``
without changing the directory the caller invokes the script from.  The report
is always written in a ``finally``-style path, including when tests fail.
"""

from __future__ import annotations

import argparse
import inspect
import math
import os
import re
import sys
import time
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence
from xml.etree import ElementTree as ET

try:  # imported as tools.self_management.unittest_junit
    from .common import (
        RepoRootError,
        atomic_write_text,
        format_seconds,
        resolve_repo_root,
        utc_now_iso,
        xml_safe,
    )
except ImportError:  # executed directly as tools/self_management/unittest_junit.py
    from common import (  # type: ignore[no-redef]
        RepoRootError,
        atomic_write_text,
        format_seconds,
        resolve_repo_root,
        utc_now_iso,
        xml_safe,
    )


XML_DECLARATION = '<?xml version="1.0" encoding="utf-8"?>\n'
SUBTEST_CLASS = getattr(unittest.case, "_SubTest", None)
ERROR_HOLDER_CLASS = getattr(unittest.suite, "_ErrorHolder", None)
FAILED_TEST_CLASS = getattr(unittest.loader, "_FailedTest", None)


def _is_subtest(obj: object) -> bool:
    return SUBTEST_CLASS is not None and isinstance(obj, SUBTEST_CLASS)


def _is_error_holder(obj: object) -> bool:
    return ERROR_HOLDER_CLASS is not None and isinstance(obj, ERROR_HOLDER_CLASS)


def _is_failed_test(obj: object) -> bool:
    return FAILED_TEST_CLASS is not None and isinstance(obj, FAILED_TEST_CLASS)


def _is_unittest_internal(filename: str) -> bool:
    try:
        path = Path(filename).resolve()
        unittest_dir = Path(unittest.__file__).resolve().parent
        return path == unittest_dir or unittest_dir in path.parents
    except (OSError, ValueError, TypeError):
        return False


# ---------------------------------------------------------------------------
# Canonical testcase identities
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TestIdentity:
    """Canonical, machine-independent identity of one reported testcase."""

    classname: str
    name: str
    file: str | None
    kind: str = "test"


class TestIdentityResolver:
    """Map live unittest objects to repo-relative canonical testcase identities."""

    def __init__(
        self,
        repo_root: str | os.PathLike[str],
        *,
        module_search_dirs: Iterable[str | os.PathLike[str]] = (),
    ) -> None:
        self.repo_root = Path(repo_root).resolve()
        seen: list[Path] = []
        for directory in module_search_dirs:
            candidate = Path(directory).resolve()
            if candidate not in seen:
                seen.append(candidate)
        self.module_search_dirs = tuple(seen)

    # -- path helpers -----------------------------------------------------

    def _canonical_file(self, source: str | os.PathLike[str] | None) -> tuple[str, str | None]:
        """Return (classname file part, repo-relative ``file`` attribute).

        Files outside the repository never leak machine paths: they are mapped
        to ``<external>/<basename>`` and get no ``file`` attribute.
        """

        if not source:
            return "<unknown>", None
        try:
            path = Path(os.fspath(source))
        except TypeError:
            return "<unknown>", None
        try:
            if not path.is_absolute():
                path = Path.cwd() / path
            path = path.resolve()
        except OSError:
            path = Path(os.path.abspath(str(path)))
        try:
            relative = path.relative_to(self.repo_root).as_posix()
        except ValueError:
            return f"<external>/{path.name or 'unknown'}", None
        if not relative or "\\" in relative:
            return "<unknown>", None
        return relative, relative

    def _module_file_exact(self, module_name: str) -> str | None:
        module = sys.modules.get(module_name)
        if module is None:
            return None
        filename = getattr(module, "__file__", None)
        if isinstance(filename, str) and filename:
            return filename
        try:
            return inspect.getsourcefile(module)
        except (TypeError, OSError):
            return None

    def _guess_module_file(self, module_name: str) -> str | None:
        """Map a dotted module name onto a file below a discovery root."""

        if not module_name:
            return None
        parts = module_name.split(".")
        for base in self.module_search_dirs:
            candidate = base.joinpath(*parts)
            for path in (candidate.with_name(candidate.name + ".py"), candidate / "__init__.py"):
                try:
                    if path.is_file():
                        return str(path)
                except OSError:
                    continue
        return None

    def _split_module_class(self, dotted_parent: str) -> tuple[str | None, str]:
        """Split ``module[.submodule].Class[.Nested]`` into (module file, class path)."""

        parts = dotted_parent.split(".")
        for index in range(len(parts) - 1, 0, -1):
            module_name = ".".join(parts[:index])
            filename = self._module_file_exact(module_name)
            if filename:
                return filename, ".".join(parts[index:])
        for index in range(len(parts) - 1, 0, -1):
            module_name = ".".join(parts[:index])
            filename = self._guess_module_file(module_name)
            if filename:
                return filename, ".".join(parts[index:])
        return None, dotted_parent

    # -- public resolve ---------------------------------------------------

    def resolve(self, test: object) -> TestIdentity:
        try:
            if _is_error_holder(test):
                return self._resolve_error_holder(test)
            if _is_failed_test(test):
                return self._resolve_failed_test(test)
            if _is_subtest(test):
                parent = getattr(test, "test_case", None)
                if parent is not None:
                    return self._resolve_normal(parent)
            return self._resolve_normal(test)
        except Exception:
            # Reporting must never break test execution.  Fall back to a safe,
            # machine-independent identity that still produces valid XML.
            return self._fallback_identity(test)

    def _fallback_identity(
        self, test: object, *, name_override: str | None = None, kind: str = "fallback"
    ) -> TestIdentity:
        raw_name = (
            name_override
            or getattr(test, "_testMethodName", None)
            or getattr(test, "__name__", None)
            or type(test).__name__
        )
        name = str(raw_name).strip() or "test"
        return TestIdentity("<unknown>", name[:512], None, kind)

    def _resolve_callable(self, func: object) -> TestIdentity:
        raw = func
        for attribute in ("_testFunc", "test_func", "func", "__wrapped__"):
            candidate = getattr(raw, attribute, None)
            if callable(candidate):
                raw = candidate
                break
        try:
            target = inspect.unwrap(raw)
        except Exception:
            target = raw
        source: str | None = None
        try:
            source = inspect.getsourcefile(target)  # type: ignore[arg-type]
        except (TypeError, OSError):
            source = None
        if source is None:
            try:
                source = inspect.getsourcefile(type(raw))
            except (TypeError, OSError):
                source = None
        class_file, file_attr = self._canonical_file(source)
        name = getattr(raw, "__name__", None) or getattr(func, "_testFunc", None)
        if not isinstance(name, str) or not name:
            name = type(func).__name__
        return TestIdentity(class_file, name, file_attr, kind="function")

    def _resolve_normal(self, test: object) -> TestIdentity:
        if isinstance(test, unittest.FunctionTestCase):
            func = getattr(test, "_testFunc", None)
            if func is not None:
                return self._resolve_callable(func)
            return self._fallback_identity(test)
        if inspect.isfunction(test) or inspect.ismethod(test) or inspect.isbuiltin(test):
            return self._resolve_callable(test)
        if isinstance(test, unittest.TestCase):
            cls = type(test)
            method_name = getattr(test, "_testMethodName", None)
            method: object | None = None
            source: str | None = None
            if isinstance(method_name, str) and method_name:
                try:
                    method = getattr(cls, method_name)
                except AttributeError:
                    method = None
                if method is not None:
                    try:
                        target = inspect.unwrap(method)
                    except Exception:
                        target = method
                    try:
                        source = inspect.getsourcefile(target)  # type: ignore[arg-type]
                    except (TypeError, OSError):
                        source = None
            if not source:
                try:
                    source = inspect.getsourcefile(cls)
                except (TypeError, OSError):
                    source = None
            if not source:
                module = sys.modules.get(getattr(cls, "__module__", ""))
                filename = getattr(module, "__file__", None) if module is not None else None
                if isinstance(filename, str):
                    source = filename
            class_file, file_attr = self._canonical_file(source)
            parent_qualname = getattr(cls, "__qualname__", None) or getattr(
                cls, "__name__", ""
            )
            classname = (
                f"{class_file}::{parent_qualname}" if parent_qualname else class_file
            )
            name = method_name if isinstance(method_name, str) and method_name else (
                str(getattr(cls, "__name__", "")) or "<unknown>"
            )
            return TestIdentity(classname, name, file_attr, kind="method")

        # A custom callable test object (not a TestCase).  Prefer an explicit
        # wrapped function if it exposes one; otherwise use its class location.
        for attribute in ("_testFunc", "test_func", "func", "__wrapped__"):
            candidate = getattr(test, attribute, None)
            if callable(candidate):
                return self._resolve_callable(candidate)
        cls = type(test)
        try:
            source = inspect.getsourcefile(cls)
        except (TypeError, OSError):
            source = None
        class_file, file_attr = self._canonical_file(source)
        parent_qualname = getattr(cls, "__qualname__", cls.__name__)
        classname = f"{class_file}::{parent_qualname}" if parent_qualname else class_file
        name = getattr(test, "__name__", None) or getattr(cls, "__name__", "test")
        return TestIdentity(classname, str(name), file_attr, kind="callable")

    def _resolve_error_holder(self, holder: object) -> TestIdentity:
        description = getattr(holder, "description", None) or getattr(holder, "id", lambda: "")()
        description = str(description)
        match = re.match(
            r"^(setUpClass|tearDownClass|setUpModule|tearDownModule) \((.+)\)$",
            description,
        )
        if match is None:
            return TestIdentity("<unknown>", "fixture-error", None, kind="fixture")
        fixture, parent = match.group(1), match.group(2)
        if fixture in ("setUpModule", "tearDownModule"):
            filename = self._module_file_exact(parent) or self._guess_module_file(parent)
            class_file, file_attr = self._canonical_file(filename)
            return TestIdentity(class_file, fixture, file_attr, kind="fixture")
        filename, class_path = self._split_module_class(parent)
        class_file, file_attr = self._canonical_file(filename)
        classname = f"{class_file}::{class_path}" if class_file != "<unknown>" else "<unknown>"
        return TestIdentity(classname, fixture, file_attr, kind="fixture")

    def _resolve_failed_test(self, test: object) -> TestIdentity:
        module_name = getattr(test, "_testMethodName", None)
        if not isinstance(module_name, str):
            module_name = ""
        source: str | None = self._guess_module_file(module_name)
        if source is None:
            exception = getattr(test, "_exception", None)
            filename = getattr(exception, "filename", None)
            if isinstance(filename, str) and filename and not _is_unittest_internal(filename):
                source = filename
            elif exception is not None:
                traceback = getattr(exception, "__traceback__", None)
                while traceback is not None:
                    candidate = traceback.tb_frame.f_code.co_filename
                    if (
                        isinstance(candidate, str)
                        and candidate
                        and not candidate.startswith("<")
                        and not _is_unittest_internal(candidate)
                        and Path(candidate).is_file()
                    ):
                        source = candidate
                    traceback = traceback.tb_next
        class_file, file_attr = self._canonical_file(source)
        basename = module_name.rsplit(".", 1)[-1] if module_name else "<import-error>"
        return TestIdentity(class_file, basename, file_attr, kind="import-error")


# ---------------------------------------------------------------------------
# Result collection
# ---------------------------------------------------------------------------


@dataclass
class OutcomeEntry:
    """One failure or error recorded against a testcase."""

    message: str
    type_name: str
    text: str
    label: str | None = None  # subTest description, when applicable


@dataclass
class CaseRecord:
    """Accumulated outcome for one invocation of one test object."""

    test: object
    seq: int
    classname: str
    name: str
    file: str | None
    duration: float = 0.0
    has_duration: bool = False
    failures: list[OutcomeEntry] = field(default_factory=list)
    errors: list[OutcomeEntry] = field(default_factory=list)
    skipped_reason: str | None = None
    expected_failure_text: str | None = None
    unexpected_success: bool = False
    succeeded: bool = False
    skipped_subtests: int = 0
    duration_reported: bool = False


@dataclass
class AggregatedCase:
    """A unique ``classname::name`` testcase ready to serialize."""

    classname: str
    name: str
    file: str | None
    records: list[CaseRecord]
    duration: float
    outcome: str  # passed | failure | error | skipped
    unfinished: bool = False


def _exception_type_name(exc_type: type[BaseException] | None) -> str:
    if exc_type is None:
        return "Error"
    module = getattr(exc_type, "__module__", "") or ""
    qualname = getattr(exc_type, "__qualname__", None) or getattr(
        exc_type, "__name__", "Error"
    )
    return qualname if module in ("", "builtins") else f"{module}.{qualname}"


def _exception_message(err: tuple[Any, Any, Any]) -> str:
    exc_type, exc_value, _traceback = err
    if exc_value is None:
        return _exception_type_name(exc_type)
    try:
        text = str(exc_value)
    except Exception:
        text = repr(exc_value)
    text = (text or "").strip()
    return text or _exception_type_name(exc_type)


def _subtest_label(subtest: object) -> str:
    describe = getattr(subtest, "_subDescription", None)
    if callable(describe):
        try:
            label = describe()
            if label:
                return str(label)
        except Exception:
            pass
    return str(subtest)


class JUnitTestResult(unittest.TextTestResult):
    """TextTestResult that additionally tracks canonical per-test outcomes."""

    def __init__(
        self,
        stream: Any,
        descriptions: bool,
        verbosity: int,
        *,
        repo_root: str | os.PathLike[str],
        resolver: TestIdentityResolver | None = None,
    ) -> None:
        super().__init__(stream, descriptions, verbosity)
        self.resolver = resolver or TestIdentityResolver(repo_root)
        self.records: list[CaseRecord] = []
        self._records_by_obj: dict[int, CaseRecord] = {}
        self._started: dict[int, float] = {}

    # -- record bookkeeping ----------------------------------------------

    def _new_record(self, test: object) -> CaseRecord:
        identity = self.resolver.resolve(test)
        record = CaseRecord(
            test=test,
            seq=len(self.records),
            classname=identity.classname,
            name=identity.name,
            file=identity.file,
        )
        self.records.append(record)
        return record

    def _ensure_record(self, test: object) -> CaseRecord:
        if _is_subtest(test):
            parent = getattr(test, "test_case", None)
            if parent is not None:
                test = parent
        key = id(test)
        record = self._records_by_obj.get(key)
        if record is None:
            record = self._new_record(test)
            self._records_by_obj[key] = record
        return record

    def _entry(self, err: tuple[Any, Any, Any], text: str, label: str | None) -> OutcomeEntry:
        exc_type = err[0]
        return OutcomeEntry(
            message=_exception_message(err),
            type_name=_exception_type_name(exc_type),
            text=text if isinstance(text, str) else str(text),
            label=label,
        )

    # -- unittest hooks ---------------------------------------------------

    def startTest(self, test: Any) -> None:
        super().startTest(test)
        record = self._new_record(test)
        self._records_by_obj[id(test)] = record
        self._started[id(test)] = time.perf_counter()

    def stopTest(self, test: Any) -> None:
        record = self._records_by_obj.get(id(test))
        started = self._started.pop(id(test), None)
        if record is not None and not record.has_duration and started is not None:
            record.duration = max(0.0, time.perf_counter() - started)
            record.has_duration = True
        super().stopTest(test)

    def addDuration(self, test: Any, elapsed: float) -> None:
        record = self._ensure_record(test)
        try:
            duration = float(elapsed)
        except (TypeError, ValueError):
            duration = 0.0
        if not math.isfinite(duration) or duration < 0.0:
            duration = 0.0
        record.duration = duration
        record.has_duration = True
        record.duration_reported = True
        try:
            super().addDuration(test, elapsed)
        except Exception:
            pass

    def addSuccess(self, test: Any) -> None:
        super().addSuccess(test)
        self._ensure_record(test).succeeded = True

    def addError(self, test: Any, err: tuple[Any, Any, Any]) -> None:
        super().addError(test, err)
        text = self.errors[-1][1] if self.errors else ""
        record = self._ensure_record(test)
        record.errors.append(self._entry(err, text, None))

    def addFailure(self, test: Any, err: tuple[Any, Any, Any]) -> None:
        super().addFailure(test, err)
        text = self.failures[-1][1] if self.failures else ""
        record = self._ensure_record(test)
        record.failures.append(self._entry(err, text, None))

    def addSubTest(self, test: Any, subtest: Any, err: tuple[Any, Any, Any] | None) -> None:
        if err is None:
            super().addSubTest(test, subtest, None)
            return
        # Let TextTestResult update its console progress and inherited lists.
        super().addSubTest(test, subtest, err)
        text = self._exc_info_to_string(err, test)
        entry = self._entry(err, text, _subtest_label(subtest))
        record = self._ensure_record(test)
        failure_exception = getattr(test, "failureException", AssertionError)
        if failure_exception is not None and issubclass(err[0], failure_exception):
            record.failures.append(entry)
        else:
            record.errors.append(entry)

    def addSkip(self, test: Any, reason: str) -> None:
        super().addSkip(test, reason)
        if _is_subtest(test):
            # A skipped subTest does not skip its parent test, which continues
            # and may pass.  unittest then finishes the parent without calling
            # addSuccess (the skip makes the internal outcome unsuccessful even
            # though wasSuccessful() stays true), so remember the skipped
            # subtest to classify a finished parent as passed below.  It is
            # intentionally not emitted as a separate JUnit testcase.
            self._ensure_record(test).skipped_subtests += 1
            return
        record = self._ensure_record(test)
        if record.skipped_reason is None:
            record.skipped_reason = str(reason)

    def addExpectedFailure(self, test: Any, err: tuple[Any, Any, Any]) -> None:
        super().addExpectedFailure(test, err)
        text = self.expectedFailures[-1][1] if self.expectedFailures else ""
        record = self._ensure_record(test)
        if record.expected_failure_text is None:
            record.expected_failure_text = text if isinstance(text, str) else str(text)

    def addUnexpectedSuccess(self, test: Any) -> None:
        super().addUnexpectedSuccess(test)
        self._ensure_record(test).unexpected_success = True


# ---------------------------------------------------------------------------
# JUnit XML rendering
# ---------------------------------------------------------------------------


def _aggregate(records: Sequence[CaseRecord]) -> list[AggregatedCase]:
    """Group records by canonical testId, sorted deterministically.

    Normally every testId appears once.  Repeated executions of the same test
    (or repeated fixture-error holders with the same description) are folded
    into one testcase: durations add up and every failure/error entry is kept.
    This guarantees the single-report invariant required by JUnit consumers
    and by the platform importer: ``classname::name`` is unique.
    """

    groups: dict[tuple[str, str], list[CaseRecord]] = {}
    for record in records:
        groups.setdefault((record.classname, record.name), []).append(record)
    aggregated: list[AggregatedCase] = []
    for classname, name in sorted(groups):
        group = sorted(groups[(classname, name)], key=lambda item: item.seq)
        file_attr = next((item.file for item in group if item.file), None)
        duration = 0.0
        for item in group:
            if math.isfinite(item.duration) and item.duration > 0.0:
                duration += item.duration
        has_errors = any(item.errors for item in group)
        has_failures = any(item.failures for item in group)
        has_xpass = any(item.unexpected_success for item in group)
        def record_succeeded(item: CaseRecord) -> bool:
            if item.succeeded:
                return True
            # A test whose only "failure" is a skipped subTest completes
            # without addSuccess(); unittest still reports the run as OK.
            return (
                item.duration_reported
                and item.skipped_subtests > 0
                and not item.errors
                and not item.failures
                and not item.unexpected_success
                and item.skipped_reason is None
                and item.expected_failure_text is None
            )

        any_succeeded = any(record_succeeded(item) for item in group)
        any_skipped = any(
            item.skipped_reason is not None or item.expected_failure_text is not None
            for item in group
        )
        unfinished = not (has_errors or has_failures or has_xpass or any_succeeded or any_skipped)
        if has_errors or unfinished:
            outcome = "error"
        elif has_failures or has_xpass:
            outcome = "failure"
        elif any_succeeded:
            outcome = "passed"
        elif any_skipped:
            outcome = "skipped"
        else:
            outcome = "error"
            unfinished = True
        aggregated.append(
            AggregatedCase(
                classname=classname,
                name=name,
                file=file_attr,
                records=group,
                duration=duration,
                outcome=outcome,
                unfinished=unfinished,
            )
        )
    return aggregated


def _entry_summary(entry: OutcomeEntry) -> str:
    message = entry.message
    if entry.label:
        message = f"[{entry.label}] {message}"
    message = re.sub(r"\s+", " ", message).strip()
    if len(message) > 4000:
        message = message[:3997] + "..."
    return message or entry.type_name


def _entry_body(entry: OutcomeEntry) -> str:
    text = (entry.text or "").rstrip("\n")
    if entry.label:
        return f"Subtest {entry.label}\n{text}".rstrip("\n")
    return text


def _append_outcome(tc: ET.Element, tag: str, entry: OutcomeEntry) -> None:
    element = ET.SubElement(
        tc,
        tag,
        {
            "message": xml_safe(_entry_summary(entry)),
            "type": xml_safe(entry.type_name),
        },
    )
    body = _entry_body(entry)
    if body:
        element.text = xml_safe(body)


def _append_case_outcome(tc: ET.Element, case: AggregatedCase) -> None:
    for record in case.records:
        for entry in record.errors:
            _append_outcome(tc, "error", entry)
        for entry in record.failures:
            _append_outcome(tc, "failure", entry)
        if record.unexpected_success:
            element = ET.SubElement(
                tc,
                "failure",
                {
                    "message": "Unexpected success: test marked as expected failure passed",
                    "type": "UnexpectedSuccess",
                },
            )
            element.text = (
                "The test was decorated with unittest.expectedFailure but passed; "
                "unittest treats this as an unsuccessful run."
            )
    if case.unfinished:
        element = ET.SubElement(
            tc,
            "error",
            {
                "message": "Test did not report an outcome (incomplete execution)",
                "type": "IncompleteTest",
            },
        )
        element.text = (
            "The test runner recorded no pass, failure, error or skip for this "
            "testcase. The run was interrupted or the test object did not report "
            "through unittest's result API."
        )
    if case.outcome != "skipped":
        return
    skip_record = next(
        (record for record in case.records if record.skipped_reason is not None), None
    )
    if skip_record is not None:
        ET.SubElement(
            tc,
            "skipped",
            {"message": xml_safe(skip_record.skipped_reason or "skipped")},
        )
        return
    xfail_record = next(
        (record for record in case.records if record.expected_failure_text is not None),
        None,
    )
    if xfail_record is not None:
        element = ET.SubElement(
            tc,
            "skipped",
            {"message": "Expected failure", "type": "expectedFailure"},
        )
        text = (xfail_record.expected_failure_text or "").rstrip("\n")
        if text:
            element.text = xml_safe(text)
        return
    ET.SubElement(tc, "skipped", {"message": "skipped"})


def build_testsuite(
    records: Sequence[CaseRecord],
    *,
    label: str,
    timestamp: str,
    elapsed: float,
) -> ET.Element:
    """Build a ``<testsuite>`` element from collected records."""

    cases = _aggregate(records)
    failures = sum(1 for case in cases if case.outcome == "failure")
    errors = sum(1 for case in cases if case.outcome == "error")
    skipped = sum(1 for case in cases if case.outcome == "skipped")
    suite = ET.Element(
        "testsuite",
        {
            "name": xml_safe(label),
            "tests": str(len(cases)),
            "failures": str(failures),
            "errors": str(errors),
            "skipped": str(skipped),
            "time": format_seconds(elapsed),
            "timestamp": xml_safe(timestamp),
        },
    )
    properties = ET.SubElement(suite, "properties")
    ET.SubElement(
        properties,
        "property",
        {"name": "ci.label", "value": xml_safe(label)},
    )
    for case in cases:
        attributes = {
            "classname": xml_safe(case.classname),
            "name": xml_safe(case.name),
            "time": format_seconds(case.duration),
        }
        if case.file:
            attributes["file"] = xml_safe(case.file)
        tc = ET.SubElement(suite, "testcase", attributes)
        _append_case_outcome(tc, case)
    return suite


def serialize_xml(root: ET.Element) -> str:
    """Serialize *root* as deterministic, UTF-8, DTD-free JUnit XML."""

    ET.indent(root, space="  ", level=0)
    body = ET.tostring(root, encoding="unicode", short_empty_elements=True)
    return XML_DECLARATION + body + "\n"


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


class JUnitTextRunner(unittest.TextTestRunner):
    """TextTestRunner that always attempts to write the JUnit XML report."""

    def __init__(
        self,
        *,
        output_path: str | os.PathLike[str],
        label: str,
        repo_root: str | os.PathLike[str],
        resolver: TestIdentityResolver | None = None,
        verbosity: int = 2,
        stream: Any = None,
        timestamp: str | None = None,
    ) -> None:
        super().__init__(
            stream=stream,
            descriptions=True,
            verbosity=verbosity,
            failfast=False,
            buffer=False,
            resultclass=None,
            warnings=None,
            tb_locals=False,
        )
        self.output_path = Path(output_path)
        self.label = label
        self.repo_root = Path(repo_root)
        self.resolver = resolver
        self.timestamp = timestamp
        self.report_error: BaseException | None = None
        self.elapsed: float | None = None
        self._last_result: JUnitTestResult | None = None

    def _makeResult(self) -> JUnitTestResult:  # type: ignore[override]
        result = JUnitTestResult(
            self.stream,
            self.descriptions,
            self.verbosity,
            repo_root=self.repo_root,
            resolver=self.resolver,
        )
        self._last_result = result
        return result

    def write_report(self, result: JUnitTestResult, *, timestamp: str, elapsed: float) -> None:
        suite = build_testsuite(
            result.records, label=self.label, timestamp=timestamp, elapsed=elapsed
        )
        atomic_write_text(self.output_path, serialize_xml(suite))

    def run(self, test: Any) -> unittest.TestResult:
        self._last_result = None
        self.report_error = None
        timestamp = self.timestamp or utc_now_iso()
        started = time.perf_counter()
        run_error: BaseException | None = None
        result: unittest.TestResult | None = None
        try:
            result = super().run(test)
        except BaseException as exc:  # KeyboardInterrupt and unexpected runner errors
            run_error = exc
        elapsed = max(0.0, time.perf_counter() - started)
        self.elapsed = elapsed
        report_result = result if isinstance(result, JUnitTestResult) else self._last_result
        if report_result is None:
            report_result = JUnitTestResult(
                self.stream,
                self.descriptions,
                self.verbosity,
                repo_root=self.repo_root,
                resolver=self.resolver,
            )
        try:
            self.write_report(report_result, timestamp=timestamp, elapsed=elapsed)
        except BaseException as exc:
            self.report_error = exc
            try:
                print(
                    f"unittest_junit: failed to write JUnit XML report "
                    f"{self.output_path}: {type(exc).__name__}: {exc}",
                    file=sys.stderr,
                )
            except Exception:
                pass
        if run_error is not None:
            raise run_error
        if self.report_error is not None:
            raise RuntimeError(
                f"failed to write JUnit XML report {self.output_path}: {self.report_error}"
            ) from self.report_error
        assert result is not None
        return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="unittest_junit.py",
        description=(
            "Run unittest discovery (stdlib only) and write a deterministic "
            "JUnit XML report with repo-relative canonical testcase names."
        ),
    )
    parser.add_argument(
        "--output",
        required=True,
        help="JUnit XML output path, relative to the invocation directory.",
    )
    parser.add_argument(
        "--label",
        default=None,
        help="testsuite name (defaults to the output filename stem).",
    )
    parser.add_argument(
        "--start-dir",
        "-s",
        default=None,
        help="unittest discover start directory, relative to the test working directory.",
    )
    parser.add_argument(
        "--pattern",
        "-p",
        default="test*.py",
        help="unittest discover test filename pattern (default: test*.py).",
    )
    parser.add_argument(
        "--top-level",
        "-t",
        default=None,
        help="unittest discover top-level directory, relative to the test working directory.",
    )
    parser.add_argument(
        "--cwd",
        "--working-directory",
        dest="cwd",
        default=None,
        help=(
            "Working directory for discovery and test execution (relative to the "
            "repository root). Defaults to the invocation directory."
        ),
    )
    parser.add_argument(
        "--repo-root",
        default=None,
        help=(
            "Repository root for canonical relative paths. Defaults to "
            "TW_CI_REPO_ROOT or an upward search for .git/pyproject.toml."
        ),
    )
    parser.add_argument(
        "--suite",
        action="append",
        default=[],
        metavar="NAME",
        help=(
            "Explicit test name (module, class, method or callable) to load with "
            "unittest.TestLoader.loadTestsFromName; may be repeated. When given "
            "without --start-dir, no directory discovery is performed."
        ),
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Verbose unittest console output (same as unittest -v).",
    )
    parser.add_argument(
        "--timestamp",
        default=None,
        help=(
            "Override the suite timestamp (ISO-8601 UTC). Intended for "
            "reproducible reports in tests; CI uses the real start time."
        ),
    )
    return parser


def _absolutize_sys_path(base: Path) -> None:
    for index, entry in enumerate(sys.path):
        if entry == "":
            sys.path[index] = str(base)
        elif not os.path.isabs(entry):
            sys.path[index] = str((base / entry).resolve())


def _configure_import_path(test_cwd: Path, script_dir: Path) -> None:
    """Approximate ``python -m unittest`` run from *test_cwd* as sys.path[0].

    The script's own directory is removed so it cannot shadow a project module;
    the original PYTHONPATH entries are preserved in their original order.
    """

    script_dir_str = str(script_dir)
    cleaned: list[str] = []
    for entry in sys.path:
        try:
            if Path(entry).resolve() == script_dir:
                continue
        except OSError:
            pass
        cleaned.append(entry)
    test_cwd_str = str(test_cwd)
    cleaned = [entry for entry in cleaned if entry != test_cwd_str]
    sys.path[:] = [test_cwd_str] + cleaned


def _run(args: argparse.Namespace) -> int:
    invocation_cwd = Path.cwd()
    original_cwd = os.getcwd()
    original_sys_path = list(sys.path)
    original_dont_write_bytecode = sys.dont_write_bytecode

    try:
        repo_root = resolve_repo_root(args.repo_root, cwd=invocation_cwd)
    except RepoRootError as exc:
        print(f"unittest_junit: error: {exc}", file=sys.stderr)
        return 2

    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = invocation_cwd / output_path
    output_path = output_path.resolve()
    label = (args.label or output_path.stem or "tests").strip() or "tests"

    if args.cwd is None:
        test_cwd = invocation_cwd.resolve()
    else:
        cwd_path = Path(args.cwd)
        if not cwd_path.is_absolute():
            cwd_path = repo_root / cwd_path
        test_cwd = cwd_path.resolve()
    if not test_cwd.is_dir():
        print(
            f"unittest_junit: error: test working directory does not exist: {test_cwd}",
            file=sys.stderr,
        )
        return 2

    if args.top_level is not None:
        top_level_abs = Path(args.top_level)
        if not top_level_abs.is_absolute():
            top_level_abs = test_cwd / top_level_abs
        top_level_abs = top_level_abs.resolve()
    else:
        top_level_abs = None

    run_discovery = bool(args.start_dir is not None or not args.suite)
    start_dir = args.start_dir if args.start_dir is not None else "."
    start_dir_abs = Path(start_dir)
    if not start_dir_abs.is_absolute():
        start_dir_abs = test_cwd / start_dir_abs
    start_dir_abs = start_dir_abs.resolve()

    script_dir = Path(__file__).resolve().parent
    # Python would otherwise try to write __pycache__ next to the test sources
    # (fine in CI, noisy locally).  Keep the checked-out tree clean while
    # preserving all other interpreter behaviour.
    sys.dont_write_bytecode = True
    try:
        _absolutize_sys_path(invocation_cwd)
        os.chdir(test_cwd)
        _configure_import_path(test_cwd, script_dir)

        loader = unittest.TestLoader()
        suite = unittest.TestSuite()
        try:
            if run_discovery:
                discover_top = str(top_level_abs) if top_level_abs is not None else None
                discovered = loader.discover(
                    start_dir, pattern=args.pattern, top_level_dir=discover_top
                )
                suite.addTests(discovered)
            for name in args.suite:
                if top_level_abs is not None and str(top_level_abs) not in sys.path:
                    sys.path.insert(0, str(top_level_abs))
                suite.addTests(loader.loadTestsFromName(name))
        except Exception as exc:
            print(
                f"unittest_junit: error: test discovery failed: "
                f"{type(exc).__name__}: {exc}",
                file=sys.stderr,
            )
            return 2

        effective_top_level = getattr(loader, "_top_level_dir", None)
        module_search_dirs: list[Path] = []
        if isinstance(effective_top_level, str) and effective_top_level:
            module_search_dirs.append(Path(effective_top_level))
        if top_level_abs is not None:
            module_search_dirs.append(top_level_abs)
        if run_discovery:
            module_search_dirs.append(start_dir_abs)
        module_search_dirs.append(test_cwd)
        resolver = TestIdentityResolver(repo_root, module_search_dirs=module_search_dirs)

        runner = JUnitTextRunner(
            output_path=output_path,
            label=label,
            repo_root=repo_root,
            resolver=resolver,
            verbosity=2 if args.verbose else 1,
            timestamp=args.timestamp,
        )
        result = runner.run(suite)
        if runner.report_error is None:
            try:
                relative_output = output_path
                try:
                    relative_output = output_path.relative_to(repo_root)
                except ValueError:
                    pass
                print(f"JUnit XML report written to {relative_output.as_posix()}", file=sys.stderr)
            except Exception:
                pass
        return 0 if result.wasSuccessful() else 1
    except KeyboardInterrupt:
        raise
    except Exception as exc:
        print(
            f"unittest_junit: error: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 1
    finally:
        sys.dont_write_bytecode = original_dont_write_bytecode
        try:
            os.chdir(original_cwd)
        except OSError:
            pass
        sys.path[:] = original_sys_path


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return _run(args)


if __name__ == "__main__":
    raise SystemExit(main())
