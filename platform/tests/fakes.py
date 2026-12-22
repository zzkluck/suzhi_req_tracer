"""Fake ingestion pipeline and small fixtures used by the backend API tests.

The fake mirrors the agreed ``traceweave_platform.ingestion`` signatures so
the API/state-machine tests do not depend on CMake or on the platform-ingest
workstream being merged yet.
"""

from __future__ import annotations

import csv
import io
import json
import threading
import zipfile
from pathlib import Path
from typing import Any, Mapping, Optional

from traceweave_platform.errors import IngestionError

ROLES = ("top", "high", "low", "links")


def row_count(raw: bytes) -> int:
    text = raw.decode("utf-8").lstrip("\ufeff")
    rows = list(csv.reader(io.StringIO(text)))
    return max(0, len([row for row in rows[1:] if any(cell.strip() for cell in row)]))


def requirement_contents(top: int = 2, high: int = 2, low: int = 2, links: int = 2) -> dict[str, str]:
    """Return four small valid CSV texts with the requested number of data rows."""

    out: dict[str, str] = {}
    for role, count in (("top", top), ("high", high), ("low", low)):
        lines = ["id,title,text"]
        for i in range(1, count + 1):
            lines.append(f"FAKE-{role.upper()}-{i:03d},Title {i},Requirement text {i}")
        out[role] = "\n".join(lines) + "\n"
    link_lines = ["upstream,downstream,relation"]
    for i in range(1, links + 1):
        link_lines.append(f"FAKE-HIGH-{(i - 1) % max(1, high) + 1:03d},FAKE-LLR-{(i - 1) % max(1, low) + 1:03d},satisfies")
    out["links"] = "\n".join(link_lines) + "\n"
    return out


def requirement_payload(*, label: str = "基线快照 A", baseline: Optional[str] = "BL-1.0", **counts: Any) -> dict[str, Any]:
    contents = requirement_contents(**counts) if counts else requirement_contents()
    files = {
        role: {"filename": f"{role.upper()}_Snapshot.csv", "content": contents[role]}
        for role in ROLES
    }
    body: dict[str, Any] = {"label": label, "files": files}
    if baseline is not None:
        body["baseline"] = baseline
    return body


def make_zip(entries: Mapping[str, Any]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, value in entries.items():
            archive.writestr(name, value if isinstance(value, (bytes, str)) else value)
    return buffer.getvalue()


def make_tar_gz(entries: Mapping[str, Any]) -> bytes:
    import gzip
    import tarfile

    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as archive:
        for name, value in entries.items():
            data = value.encode("utf-8") if isinstance(value, str) else value
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return gzip.compress(raw.getvalue())


CMAKE_SOURCE = {
    "CMakeLists.txt": (
        "cmake_minimum_required(VERSION 3.16)\n"
        "project(FakeDemo C)\n"
        "add_executable(fake_demo src/main.c)\n"
    ),
    "src/main.c": "int main(void) { return 0; }\n",
}


class FakePipeline:
    """In-process ingestion double.  Errors are raised as Platform IngestionError."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.scan_calls: list[dict[str, Any]] = []
        self.validate_calls: list[dict[str, bytes]] = []
        self.build_calls: list[dict[str, Any]] = []
        self.scan_error: Optional[BaseException] = None
        self.validate_error: Optional[BaseException] = None
        self.build_error: Optional[BaseException] = None
        self.scan_gate: Optional[threading.Event] = None
        self.build_gate: Optional[threading.Event] = None
        self.blocked = threading.Event()

    # -- scan --------------------------------------------------------------
    def scan_source(
        self,
        source_dir: Path,
        *,
        preset: Optional[str] = None,
        generated_at: Optional[str] = None,
        config_name: Optional[str] = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        source_dir = Path(source_dir)
        with self.lock:
            self.scan_calls.append({
                "sourceDir": source_dir,
                "preset": preset,
                "generatedAt": generated_at,
                "configName": config_name,
            })
        if self.scan_gate is not None:
            self.blocked.set()
            self.scan_gate.wait(5)
        if self.scan_error is not None:
            raise self.scan_error
        files: list[str] = []
        for path in sorted(source_dir.rglob("*")):
            if path.is_file():
                files.append(path.relative_to(source_dir).as_posix())
        if "CMakeLists.txt" not in files:
            raise IngestionError("源码目录缺少 CMakeLists.txt", upstream_code="NO_CMAKE_LISTS")
        scan = {
            "schemaVersion": "traceweave.project-scan/v1",
            "generatedAt": generated_at,
            "project": {"name": "fake", "sourceDir": "."},
            "cmake": {
                "version": "3.28.3",
                "generator": "Ninja",
                "buildType": "Debug",
                "preset": preset,
            },
            "summary": {
                "targetsTotal": 2,
                "targetsIncluded": 2,
                "translationUnits": 1,
                "headers": 1,
                "generated": 0,
                "excluded": 0,
                "uniqueSourceFiles": len(files),
                "includedSourceFiles": len(files),
                "excludedSourceFiles": 0,
            },
            "sources": files,
        }
        info = {"generator": "Ninja", "cmakeVersion": "3.28.3", "buildType": "Debug"}
        return scan, info

    # -- requirements ------------------------------------------------------
    def validate_requirements(self, files: Mapping[str, bytes]) -> dict[str, Any]:
        copied = {key: bytes(value) for key, value in files.items()}
        with self.lock:
            self.validate_calls.append(copied)
        if self.validate_error is not None:
            raise self.validate_error
        if set(copied) != set(ROLES):
            raise IngestionError("需求文件角色不完整", details={"roles": sorted(copied)})
        counts: dict[str, int] = {}
        for role in ROLES:
            raw = copied[role]
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                raise IngestionError(f"{role} 文件不是 UTF-8", upstream_code="INVALID_ENCODING") from None
            if not text.strip():
                raise IngestionError(f"{role} 文件为空", upstream_code="EMPTY_REQUIREMENTS")
            counts[role] = row_count(raw)
        if counts["top"] == 0 or counts["high"] == 0 or counts["low"] == 0:
            raise IngestionError("需求文件没有有效数据行", upstream_code="EMPTY_REQUIREMENTS")
        return {"counts": counts, "warnings": [], "idPattern": "FAKE-LLR-\\d+", "idPatternSource": "derived"}

    # -- evidence ----------------------------------------------------------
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
    ) -> dict[str, Any]:
        source_dir = Path(source_dir)
        out_dir = Path(out_dir)
        req_bytes = {role: Path(path).read_bytes() for role, path in requirement_files.items()}
        with self.lock:
            self.build_calls.append(
                {
                    "sourceDir": source_dir,
                    "scan": dict(scan),
                    "requirementFiles": {role: str(path) for role, path in requirement_files.items()},
                    "requirementBytes": req_bytes,
                    "outDir": out_dir,
                    "projectName": project_name,
                    "baseline": baseline,
                    "idPattern": id_pattern,
                    "generatedAt": generated_at,
                }
            )
        if self.build_gate is not None:
            self.blocked.set()
            self.build_gate.wait(5)
        if self.build_error is not None:
            raise self.build_error
        if not source_dir.is_dir():
            raise IngestionError("source_dir 不存在", upstream_code="SOURCE_MISSING")
        if not (source_dir / "CMakeLists.txt").is_file():
            raise IngestionError("源码快照缺少 CMakeLists.txt")
        out_dir.mkdir(parents=True, exist_ok=True)
        counts = {role: row_count(req_bytes[role]) for role in ROLES}
        requirements = counts["top"]
        gaps = min(1, requirements) if requirements else 0
        covered = max(0, requirements - gaps)
        coverage_pct = round(100.0 * covered / requirements, 1) if requirements else 0.0
        base = {
            "schemaVersion": "traceweave/v1",
            "demo": False,
            "project": {"name": project_name, "baseline": baseline, "idPattern": id_pattern},
            "generatedAt": generated_at,
            "stats": {
                "requirements": requirements,
                "covered": covered,
                "gaps": gaps,
                "coveragePct": coverage_pct,
                "validLocations": counts["high"],
                "orphanReferences": 1 if counts["links"] >= 3 else 0,
                "totalAnnotations": counts["low"],
                "issues": 0,
            },
            "sources": [baseline or "fake-source"],
            "codeContents": {"src/main.c": "int main(void) { return 0; }\n"},
            "requirements": [{"id": f"FAKE-TOP-{i:03d}"} for i in range(1, requirements + 1)],
            "codeLocations": [],
            "issues": [],
            "gaps": [],
            "orphans": [],
        }
        overlay = {
            "schemaVersion": "traceweave.hierarchy/v1",
            "generatedAt": generated_at,
            "requirements": [],
            "links": [],
        }
        # The real ingestion layer emits the extended model as the base model
        # plus a "hierarchy" object equal to hierarchy-overlay.json.
        extended = dict(base)
        extended["hierarchy"] = overlay
        for name, value in (
            ("trace-model.json", base),
            ("trace-model.extended.json", extended),
            ("hierarchy-overlay.json", overlay),
        ):
            (out_dir / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        summary = {
            "requirements": requirements,
            "covered": covered,
            "gaps": gaps,
            "coveragePct": coverage_pct,
            "validLocations": counts["high"],
            "orphanReferences": base["stats"]["orphanReferences"],
            "totalAnnotations": counts["low"],
            "issues": 0,
            "levels": {
                "top": counts["top"],
                "high": counts["high"],
                "low": counts["low"],
                "links": counts["links"],
                "traceGaps": gaps,
                "issues": 0,
            },
            "files": {
                "base": "trace-model.json",
                "extended": "trace-model.extended.json",
                "hierarchy": "hierarchy-overlay.json",
            },
            "projectName": project_name,
            "baseline": baseline,
            "generatedAt": generated_at,
            "idPattern": id_pattern or "FAKE-LLR-\\d+",
            "demo": False,
            "warnings": [],
        }
        return summary
