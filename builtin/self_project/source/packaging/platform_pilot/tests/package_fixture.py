"""Scratch-repository fixture for packaging tests.

Builds a *synthetic repository root* that the real ``build_pilot.py`` can
package.  It contains the repository's real ``platform/traceweave_platform``
Python runtime (so the packaged launcher/selfcheck exercise the real HTTP
backend), tiny stand-ins for the frozen engine/import/hierarchy packages, a
minimal built console/studio-dist, the real packaging templates, and a
contract-valid synthetic ``builtin/self_project`` baseline from
``builtin_fixture.py``.

Nothing here touches the real ``builtin/`` or ``release/`` directories; every
path lives under the test's ``workspace_dir`` scratch folder.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional


PACKAGING = Path(__file__).resolve().parents[1]
REPO_ROOT = PACKAGING.parents[1]
TESTS_DIR = Path(__file__).resolve().parent


def _load_local(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, TESTS_DIR / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


builtin_fixture = _load_local("pilot_builtin_fixture_for_pkg", "builtin_fixture.py")


def _ignore_caches(directory: str, names: list[str]) -> set[str]:
    return {name for name in names if name in ("__pycache__", ".pytest_cache", ".mypy_cache") or name.endswith(".pyc")}


def make_source_root(dest: Path, *, seed_id: str = "builtin-self-fixture-pkg-v1") -> Dict[str, Any]:
    """Create one synthetic repo root under ``dest``; returns fixture facts."""

    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    # Real stdlib-only platform runtime (the code under test by the packaged selfcheck).
    shutil.copytree(
        REPO_ROOT / "platform" / "traceweave_platform",
        dest / "platform" / "traceweave_platform",
        ignore=_ignore_caches,
    )
    # Real sibling Python packages imported by the platform runtime modules
    # (e.g. ingestion imports tw_hierarchy/project_import).  The builder copies
    # only their .py files into the package, exactly as for a real build.
    for rel in ("engine/traceweave_engine", "project_import/traceweave_import", "hierarchy/tw_hierarchy"):
        shutil.copytree(
            REPO_ROOT.joinpath(*rel.split("/")),
            dest.joinpath(*rel.split("/")),
            ignore=_ignore_caches,
        )
    # Console + Studio static assets: only what the packaged selfcheck/launcher reads.
    console = dest / "platform" / "console"
    console.mkdir(parents=True, exist_ok=True)
    (console / "index.html").write_text(
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>TraceWeave 项目中心</title></head>'
        '<body><div id="app">TraceWeave 项目中心（打包测试夹具）</div></body></html>\n',
        encoding="utf-8",
    )
    (console / "styles.css").write_text("body{margin:0}\n", encoding="utf-8")
    (console / "app.js").write_text("/* TraceWeave fixture console (packaging tests only) */\n" + "// padding\n" * 1200, encoding="utf-8")
    dist = dest / "studio" / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><head><title>TraceWeave 旗舰（打包测试夹具）</title></head><body>"
        + ("<div>fixture</div>" * 800)
        + "</body></html>\n",
        encoding="utf-8",
    )
    # Real user-facing templates (docs, launcher, selfcheck, legacy ADM kit).
    shutil.copytree(
        PACKAGING / "templates",
        dest / "packaging" / "platform_pilot" / "templates",
        ignore=_ignore_caches,
    )
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copyfile(REPO_ROOT / name, dest / name)
    facts = builtin_fixture.build_self_fixture(dest / "builtin" / "self_project", seed_id=seed_id)
    facts["source_root"] = dest
    return facts


def run_packaged(script_rel: str, package_root: Path, *args: str, timeout: float = 180.0) -> subprocess.CompletedProcess[str]:
    """Run one packaged tool/script with the current Python interpreter."""

    command = [sys.executable, "-X", "utf8", "-u", str(package_root.joinpath(*script_rel.split("/"))), *args]
    env = dict(__import__("os").environ)
    # Keep the packaged run hermetic from any ambient REA/harness vars.
    for key in ("TRACEWEAVE_BUILTIN_DIR", "TRACEWEAVE_ALLOW_SOURCE_ROOTS", "TRACEWEAVE_NO_BROWSER", "TRACEWEAVE_PYTHON"):
        env.pop(key, None)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        command,
        cwd=str(package_root),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
