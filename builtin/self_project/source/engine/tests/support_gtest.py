"""Shared helpers for the optional Google Test domain engine tests (stdlib only)."""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

ENGINE_DIR = Path(__file__).resolve().parents[1]
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

DEMO_ROOT = ENGINE_DIR / "demo" / "gtest"
DEMO_WORKSPACE = DEMO_ROOT / "workspace"
DEMO_INPUT = DEMO_ROOT / "input"
RUN_NAMES = ("basic_run", "filtered_run", "repeat_run", "disabled_enabled_run")
COMMIT = "0" * 40
PRIMARY_BASIC = "research-fixture-basic_run-20261217"
PRIMARY_FILTERED = "research-fixture-filtered_run-20261217"
PRIMARY_REPEAT = "research-fixture-repeat_run-20261217"
PRIMARY_DISABLED = "research-fixture-disabled_enabled_run-20261217"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def demo_run_specs(names: Iterable[str] = RUN_NAMES) -> List[Dict[str, str]]:
    """Run triples pointing at the checked-in synthetic demo inputs (real GTest 1.18.0 outputs)."""
    return [
        {
            "xml": str(DEMO_INPUT / f"{name}.xml"),
            "manifest": str(DEMO_INPUT / "manifests" / f"{name}.manifest.json"),
            "registered": str(DEMO_INPUT / "registered_tests.txt"),
        }
        for name in names
    ]


def spec(xml: str, manifest: str, registered: str) -> Dict[str, str]:
    return {"xml": str(xml), "manifest": str(manifest), "registered": str(registered)}


def load_demo_manifest(name: str) -> dict:
    return json.loads((DEMO_INPUT / "manifests" / f"{name}.manifest.json").read_text(encoding="utf-8"))


def write_json(path: Path, obj: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def prepare_workspace(root: Path) -> Path:
    """Copy the checked-in demo workspace to ``root/workspace`` and return that path."""
    workspace = root / "workspace"
    if not workspace.exists():
        shutil.copytree(DEMO_WORKSPACE, workspace)
    return workspace


def base_config():
    from traceweave_engine.config import EngineConfig

    return EngineConfig(name="GTest Test Demo", description="Synthetic test fixture", baseline="T.0")


def build_base(workspace: Path, *, generated_at: str = "2026-12-17T00:00:00Z", demo: bool = True):
    from traceweave_engine.builder import build_model

    return build_model(workspace, base_config(), generated_at=generated_at, demo=demo)


def build_demo_model(
    root: Path,
    *,
    primary: Optional[str] = PRIMARY_BASIC,
    names: Iterable[str] = RUN_NAMES,
    commit: str = COMMIT,
    specs: Optional[List[Dict[str, str]]] = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Build a complete test-augmented model from the demo workspace in ``root``."""
    from traceweave_engine.gtest.domain import build_gtest_model

    workspace = prepare_workspace(root)
    base = build_base(workspace)
    model = build_gtest_model(
        base,
        workspace,
        specs if specs is not None else demo_run_specs(names),
        kwargs.pop("repo_key", "ADM-RESEARCH-FIXTURE"),
        commit,
        snapshot_id=kwargs.pop("snapshot_id", "test-snapshot"),
        collected_at=kwargs.pop("collected_at", "2026-12-17T00:00:00Z"),
        scope=kwargs.pop("scope", "synthetic unit-test scope"),
        primary_run_id=primary,
        test_source_dirs=kwargs.pop("test_source_dirs", ["tests/gtest"]),
        **kwargs,
    )
    return model


def make_xml_report(
    testcases: List[Dict[str, Any]],
    *,
    tests: Optional[int] = None,
    failures: Optional[int] = None,
    disabled: Optional[int] = None,
    errors: Optional[int] = None,
    root_extra: str = "",
    suite_name: str = "SuiteA",
) -> str:
    """Build a minimal GTest-shaped XML report for unit tests.

    Each testcase dict supports: name, classname (default suite_name), status,
    result, failure (raw message string or None), skipped (bool), time (str).
    """
    failure_count = sum(1 for case in testcases if case.get("failure") is not None)
    disabled_count = sum(1 for case in testcases if str(case.get("name", "")).startswith("DISABLED_"))
    total = len(testcases) if tests is None else tests
    fail_attr = failure_count if failures is None else failures
    dis_attr = disabled_count if disabled is None else disabled
    err_attr = 0 if errors is None else errors
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<testsuites tests="{total}" failures="{fail_attr}" disabled="{dis_attr}" errors="{err_attr}" time="0.001" name="AllTests"{root_extra}>',
        f'  <testsuite name="{suite_name}" tests="{len(testcases)}" failures="{failure_count}" disabled="{disabled_count}" skipped="0" errors="0" time="0.001">',
    ]
    for case in testcases:
        name = case.get("name", "Case")
        classname = case.get("classname", suite_name)
        attrs = [f'name="{name}"', f'classname="{classname}"']
        if case.get("status") is not None:
            attrs.append(f'status="{case["status"]}"')
        if case.get("result") is not None:
            attrs.append(f'result="{case["result"]}"')
        if case.get("value_param") is not None:
            attrs.append(f'value_param="{case["value_param"]}"')
        attrs.append(f'time="{case.get("time", "0.001")}"')
        inner = ""
        if case.get("failure") is not None:
            msg = str(case["failure"]).replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
            inner += f'<failure message="{msg}" type="">raw-failure-body-not-retained</failure>'
        if case.get("skipped"):
            inner += '<skipped message="not retained either"></skipped>'
        if case.get("error"):
            inner += f'<error message="{case["error"]}"></error>'
        if inner:
            lines.append(f"    <testcase {' '.join(attrs)}>{inner}</testcase>")
        else:
            lines.append(f"    <testcase {' '.join(attrs)} />")
    lines.extend(["  </testsuite>", "</testsuites>", ""])
    return "\n".join(lines)


def make_manifest(
    xml_bytes: bytes,
    *,
    run_id: str = "unit-run-1",
    exit_code: Optional[int] = None,
    command: Optional[List[str]] = None,
    filter_value: Any = "sentinel",
    **overrides: Any,
) -> Dict[str, Any]:
    """Build a complete valid-ish CI manifest for ``xml_bytes``."""
    root = xml_bytes.decode("utf-8")
    import xml.etree.ElementTree as ET

    failures = failed = 0
    try:
        parsed = ET.fromstring(root)
        failures = int(parsed.get("failures", "0") or 0)
        failed = failures
    except Exception:
        pass
    manifest: Dict[str, Any] = {
        "runId": run_id,
        "repoKey": "UNIT-REPO",
        "commit": COMMIT,
        "startedAt": "2026-12-17T02:00:00.000Z",
        "finishedAt": "2026-12-17T02:00:01.000Z",
        "binarySha256": "a" * 64,
        "framework": {"name": "GoogleTest", "version": "1.18.0"},
        "compiler": "unit-cc 1.0",
        "command": command if command is not None else ["./tests", "--gtest_output=xml:out.xml"],
        "filter": None,
        "exitCode": (1 if failed else 0) if exit_code is None else exit_code,
        "xmlSha256": sha256_hex(xml_bytes),
        "xmlPath": "evidence/out.xml",
    }
    if filter_value != "sentinel":
        manifest["filter"] = filter_value
    manifest.update(overrides)
    return manifest


def import_real_run(name: str) -> Dict[str, Any]:
    from traceweave_engine.gtest.xmlimport import import_gtest_run

    xml_bytes = (DEMO_INPUT / f"{name}.xml").read_bytes()
    manifest = load_demo_manifest(name)
    return import_gtest_run(xml_bytes, manifest, collection_commit=COMMIT, source_snapshot_id="s")
