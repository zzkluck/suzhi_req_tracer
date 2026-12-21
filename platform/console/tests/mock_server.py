#!/usr/bin/env python3
"""SSY TraceWeave 项目中心 —— 零依赖本地 Mock 服务（仅用于前端交互测试 / 演示）。

只用 Python 标准库；所有状态保存在进程内存里，重启即清空。它按
`platform/README.md` 的 HTTP 契约实现项目、源码导入、需求快照、证据构建、
激活、任务进度与模型下载，并同时静态服务 `platform/console/` 下的 SPA。

用法：
    python3 platform/console/tests/mock_server.py --port 8787
    # 打开 http://127.0.0.1:8787/

与真实后端一致的约定：
  * 所有错误响应为 {"error": {"code", "message", "details"?}}。
  * 写接口只接受 Content-Type: application/json。
  * 任务（job）为内存状态机：每次 GET /api/jobs/{id} 推进一步，约 3 次后到达
    succeeded / failed（SPA 每 900ms 轮询一次，因此约 2.7 秒完成）。
  * 默认不创建任何演示项目（空环境启动）。

便于测试的确定性触发规则：
  * 源码 preset 或 sourcePath 含 "fail" / "missing" → 源码扫描任务失败。
  * 需求文件任一行含 BAD_ROW → 422 INGESTION_ERROR，details.issues 指出行/列。
  * 需求快照 label 含 "FAIL_BUILD" → 证据构建任务失败。
  * 归档扩展名仅支持 .zip / .tar.gz / .tgz / .tar；归档上限 24 MiB，请求体 32 MiB。
  * 服务器本地路径必须以 "/" 开头，且不能包含 "forbidden"。
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import html
import io
import json
import os
import re
import sys
import threading
import uuid
import zipfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

HERE = Path(__file__).resolve().parent
CONSOLE_DIR = HERE.parent
PLATFORM_ROOT = HERE.parents[1]
if str(PLATFORM_ROOT) not in sys.path:
    sys.path.insert(0, str(PLATFORM_ROOT))
from traceweave_platform.coverage import CoverageError, derive_coverage_workbench  # noqa: E402
MAX_BODY = 32 * 1024 * 1024
MAX_ARCHIVE = 24 * 1024 * 1024
ARCHIVE_EXT = re.compile(r"\.(zip|tar\.gz|tgz|tar)$", re.IGNORECASE)
ROLES = ("top", "high", "low", "links")
MIN_COLS = {"top": 5, "high": 5, "low": 5, "links": 3}
DEFAULT_ACTOR = "local-user"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def pub(record: dict) -> dict:
    """Strip internal (underscore-prefixed) keys before sending to clients."""
    return {k: v for k, v in record.items() if not k.startswith("_")}


class ApiErr(Exception):
    def __init__(self, status: int, code: str, message: str, details=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details

    def payload(self) -> dict:
        err = {"code": self.code, "message": self.message}
        if self.details is not None:
            err["details"] = self.details
        return {"error": err}


class Store:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.projects: dict[str, dict] = {}
        self.sources: dict[str, list[dict]] = {}
        self.snapshots: dict[str, list[dict]] = {}
        self.evidences: dict[str, list[dict]] = {}
        self.jobs: dict[str, list[dict]] = {}
        self.jobs_by_id: dict[str, dict] = {}
        self.audits: dict[str, list[dict]] = {}
        self.active: dict[str, dict | None] = {}

    # ── 基础 ──────────────────────────────────────────────────────────────

    def _project(self, pid: str) -> dict:
        p = self.projects.get(pid)
        if not p:
            raise ApiErr(404, "NOT_FOUND", "项目不存在或已被删除。")
        return p

    def _audit(self, pid: str, action: str, detail: dict, actor: str | None = None) -> None:
        entry = {
            "id": new_id("aud"),
            "ts": now_iso(),
            "actor": actor or DEFAULT_ACTOR,
            "action": action,
            "detail": detail if isinstance(detail, dict) else {},
        }
        self.audits.setdefault(pid, []).insert(0, entry)

    def _touch(self, pid: str) -> None:
        self.projects[pid]["updatedAt"] = now_iso()

    def _new_job(self, pid: str, kind: str, result_id: str) -> dict:
        now = now_iso()
        job = {
            "id": new_id("job"),
            "projectId": pid,
            "kind": kind,
            "status": "queued",
            "progress": 0,
            "message": "已进入队列，等待后台处理",
            "error": None,
            "resultId": result_id,
            "createdAt": now,
            "updatedAt": now,
            "startedAt": None,
            "finishedAt": None,
            "_polls": 0,
        }
        self.jobs.setdefault(pid, []).insert(0, job)
        self.jobs_by_id[job["id"]] = job
        return job

    def list_projects(self) -> dict:
        with self.lock:
            items = []
            for p in sorted(self.projects.values(), key=lambda x: x["createdAt"], reverse=True):
                active = self.active.get(p["id"])
                items.append({
                    "id": p["id"],
                    "name": p["name"],
                    "description": p["description"],
                    "updatedAt": p["updatedAt"],
                    "activeSummary": dict(active) if active else None,
                })
            return {"projects": items}

    def create_project(self, body: dict) -> tuple[int, dict]:
        with self.lock:
            name = body.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ApiErr(400, "VALIDATION_ERROR", "项目名称不能为空。")
            name = name.strip()
            if len(name) > 120:
                raise ApiErr(400, "VALIDATION_ERROR", "项目名称不能超过 120 个字符。")
            description = body.get("description", "")
            if description is None:
                description = ""
            if not isinstance(description, str):
                raise ApiErr(400, "VALIDATION_ERROR", "项目描述必须是文本。")
            id_pattern = body.get("idPattern", "")
            if id_pattern is None:
                id_pattern = ""
            if not isinstance(id_pattern, str):
                raise ApiErr(400, "VALIDATION_ERROR", "编号规则 idPattern 必须是正则表达式文本。")
            id_pattern = id_pattern.strip()
            if id_pattern:
                try:
                    re.compile(id_pattern)
                except re.error as exc:
                    raise ApiErr(400, "VALIDATION_ERROR", f"编号规则 idPattern 不是有效的正则表达式：{exc}。")
            if any(p["name"] == name for p in self.projects.values()):
                raise ApiErr(409, "CONFLICT", f"已存在名为「{name}」的项目，请换一个名称。")
            now = now_iso()
            pid = new_id("prj")
            project = {
                "id": pid,
                "name": name,
                "description": description.strip(),
                "idPattern": id_pattern,
                "createdAt": now,
                "updatedAt": now,
            }
            self.projects[pid] = project
            self.sources[pid] = []
            self.snapshots[pid] = []
            self.evidences[pid] = []
            self.jobs[pid] = []
            self.audits[pid] = []
            self.active[pid] = None
            self._audit(pid, "project.create", {"name": name})
            return 201, {"project": dict(project)}

    def detail(self, pid: str) -> dict:
        with self.lock:
            p = self._project(pid)
            active = self.active.get(pid)
            return {
                "project": dict(p),
                "sourceRevisions": [pub(s) for s in sorted(self.sources[pid], key=lambda x: x["createdAt"], reverse=True)],
                "requirementSnapshots": [pub(s) for s in sorted(self.snapshots[pid], key=lambda x: x["createdAt"], reverse=True)],
                "evidenceRevisions": [pub(e) for e in sorted(self.evidences[pid], key=lambda x: x["createdAt"], reverse=True)],
                "active": dict(active) if active else None,
                "jobs": [pub(j) for j in sorted(self.jobs[pid], key=lambda x: x["createdAt"], reverse=True)[:50]],
                "audit": [dict(a) for a in self.audits[pid][:50]],
            }

    # ── 源码导入 ──────────────────────────────────────────────────────────

    def create_source(self, pid: str, body: dict) -> tuple[int, dict]:
        with self.lock:
            self._project(pid)
            has_path = "sourcePath" in body and body.get("sourcePath") not in (None, "")
            has_archive = "archiveBase64" in body and body.get("archiveBase64") not in (None, "")
            if has_path == has_archive:
                raise ApiErr(400, "VALIDATION_ERROR", "必须且只能提供 sourcePath 或 archiveBase64（配合 archiveFilename）之一。")
            preset = body.get("preset", "")
            if preset is None:
                preset = ""
            if not isinstance(preset, str):
                raise ApiErr(400, "VALIDATION_ERROR", "preset 必须是文本。")
            preset = preset.strip()
            display_name = body.get("displayName", "")
            if display_name is None:
                display_name = ""
            if not isinstance(display_name, str):
                raise ApiErr(400, "VALIDATION_ERROR", "displayName 必须是文本。")
            display_name = display_name.strip()

            if has_path:
                source_path = body.get("sourcePath")
                if not isinstance(source_path, str) or not source_path.strip():
                    raise ApiErr(400, "VALIDATION_ERROR", "sourcePath 必须是非空字符串。")
                source_path = source_path.strip()
                if not source_path.startswith("/") or "\x00" in source_path:
                    raise ApiErr(400, "VALIDATION_ERROR", "sourcePath 必须是服务器上的绝对路径。")
                if "forbidden" in source_path:
                    raise ApiErr(400, "VALIDATION_ERROR", "路径不在管理员配置的允许源码根目录内。")
                filename = os.path.basename(source_path.rstrip("/")) or "source"
                raw_for_hash = source_path.encode("utf-8")
                size_bytes = 0
                fail = ("fail" in preset.lower() or "missing" in preset.lower() or "fail" in source_path.lower() or "missing" in source_path.lower())
                if fail:
                    fail_msg = (
                        f"CMake configure 失败：服务器路径 {source_path} 不存在，或该目录缺少可用的 CMakePresets.json。"
                        if "missing" in source_path.lower()
                        else f"CMake configure 失败：preset「{preset or 'auto'}」未在工程中找到，或服务端缺少对应工具链。"
                    )
            else:
                archive_b64 = body.get("archiveBase64")
                filename = body.get("archiveFilename")
                if not isinstance(archive_b64, str) or not isinstance(filename, str) or not filename.strip():
                    raise ApiErr(400, "VALIDATION_ERROR", "使用归档上传时必须同时提供 archiveBase64 与 archiveFilename。")
                filename = os.path.basename(filename.strip().replace("\\", "/"))
                if not ARCHIVE_EXT.search(filename):
                    raise ApiErr(400, "VALIDATION_ERROR", "不支持的归档格式，仅支持 .zip、.tar.gz、.tgz 或 .tar。")
                try:
                    raw = base64.b64decode(archive_b64, validate=True)
                except (binascii.Error, ValueError):
                    raise ApiErr(400, "VALIDATION_ERROR", "archiveBase64 不是有效的 Base64 文本。")
                if len(raw) == 0:
                    raise ApiErr(400, "VALIDATION_ERROR", "源码归档内容为空。")
                if len(raw) > MAX_ARCHIVE:
                    raise ApiErr(413, "PAYLOAD_TOO_LARGE", "源码归档超过 24 MiB 的浏览器上传上限，请改用服务器本地路径。")
                raw_for_hash = raw
                size_bytes = len(raw)
                fail = ("fail" in preset.lower() or "missing" in preset.lower())
                fail_msg = f"CMake configure 失败：未找到名为「{preset}」的 preset，或服务端缺少该 preset 需要的工具链。"
                # 只做轻量内容嗅探：真实后端会校验归档结构；mock 对文本内容更宽容。
                if filename.lower().endswith(".zip") and not raw.startswith(b"PK"):
                    raise ApiErr(422, "INGESTION_ERROR", "无法解压源码归档：文件不是有效的 ZIP 归档。", {"filename": filename})

            now = now_iso()
            if not display_name:
                display_name = re.sub(r"\.(zip|tar\.gz|tgz|tar)$", "", filename, flags=re.IGNORECASE)
            src = {
                "id": new_id("src"),
                "status": "queued",
                "displayName": display_name,
                "filename": filename,
                "sha256": hashlib.sha256(raw_for_hash).hexdigest(),
                "sizeBytes": size_bytes,
                "preset": preset or "auto",
                "buildType": None,
                "generator": None,
                "cmakeVersion": None,
                "createdAt": now,
                "updatedAt": now,
                "error": None,
                "summary": None,
                "_fail": fail_msg if fail else None,
            }
            self.sources[pid].insert(0, src)
            job = self._new_job(pid, "source_scan", src["id"])
            self._audit(pid, "source.import", {"sourceRevisionId": src["id"], "filename": filename, "preset": preset or "auto"})
            self._touch(pid)
            return 202, {"sourceRevision": pub(src), "job": pub(job)}

    # ── 需求快照 ──────────────────────────────────────────────────────────

    @staticmethod
    def _validate_requirements(body: dict) -> tuple[str, str, dict]:
        label = body.get("label")
        if not isinstance(label, str) or not label.strip():
            raise ApiErr(400, "VALIDATION_ERROR", "快照名称 label 不能为空。")
        label = label.strip()
        baseline = body.get("baseline", "")
        if baseline is None:
            baseline = ""
        if not isinstance(baseline, str):
            raise ApiErr(400, "VALIDATION_ERROR", "基线说明 baseline 必须是文本。")
        files = body.get("files")
        if not isinstance(files, dict):
            raise ApiErr(400, "VALIDATION_ERROR", "files 必须包含 top、high、low、links 四份文件。")
        issues = []
        parsed: dict[str, tuple[str, str]] = {}
        for role in ROLES:
            entry = files.get(role)
            if not isinstance(entry, dict):
                issues.append({"role": role, "message": f"缺少{role}需求文件。"})
                continue
            filename = entry.get("filename")
            content = entry.get("content")
            if not isinstance(filename, str) or not filename.strip():
                issues.append({"role": role, "column": "filename", "message": "文件名不能为空。"})
                continue
            if not isinstance(content, str):
                issues.append({"role": role, "column": "content", "message": "文件内容必须是文本。"})
                continue
            if not content.strip():
                issues.append({"role": role, "row": 1, "column": "文件内容", "message": "文件内容为空。"})
                continue
            parsed[role] = (os.path.basename(filename.strip()), content)
        if issues:
            raise ApiErr(422, "INGESTION_ERROR", "需求快照校验失败：" + issues[0].get("message", "文件不完整。"), {"issues": issues})

        for role in ROLES:
            filename, content = parsed[role]
            text = content.lstrip("\ufeff")
            lines = text.splitlines()
            header_idx = None
            header_cols = 0
            for idx, line in enumerate(lines, start=1):
                if not line.strip():
                    continue
                cols = len(line.split(","))
                if header_idx is None:
                    header_idx = idx
                    header_cols = cols
                    if cols < MIN_COLS[role]:
                        issues.append({
                            "role": role, "file": filename, "row": idx, "column": "表头",
                            "message": f"表头只有 {cols} 列，至少需要 {MIN_COLS[role]} 列（以逗号分隔）。",
                        })
                    continue
                if cols != header_cols:
                    issues.append({
                        "role": role, "file": filename, "row": idx, "column": "列数",
                        "message": f"该行有 {cols} 列，与表头的 {header_cols} 列不一致。",
                    })
                if "BAD_ROW" in line:
                    issues.append({
                        "role": role, "file": filename, "row": idx, "column": "需求编号",
                        "message": "需求编号为空或不符合编号规则。",
                    })
        if issues:
            first = issues[0]
            where = f"{first.get('file') or first.get('role', '').upper()} 第 {first.get('row', '?')} 行" if first.get("row") else (first.get("file") or str(first.get("role", "")).upper())
            raise ApiErr(422, "INGESTION_ERROR", f"需求快照校验失败：{where} {first.get('message', '')}".strip(), {"issues": issues})
        return label, baseline.strip(), parsed

    def create_snapshot(self, pid: str, body: dict) -> tuple[int, dict]:
        with self.lock:
            self._project(pid)
            label, baseline, parsed = self._validate_requirements(body)
            now = now_iso()
            files = []
            counts = {}
            for role in ROLES:
                filename, content = parsed[role]
                data = content.encode("utf-8")
                files.append({
                    "role": role,
                    "filename": filename,
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "bytes": len(data),
                })
                text = content.lstrip("\ufeff")
                data_lines = [ln for ln in text.splitlines()[1:] if ln.strip()]
                counts[role] = len(data_lines)
            snap = {
                "id": new_id("req"),
                "label": label,
                "baseline": baseline,
                "status": "staged",
                "createdAt": now,
                "counts": counts,
                "files": files,
            }
            self.snapshots[pid].insert(0, snap)
            self._audit(pid, "requirement.import", {"requirementSnapshotId": snap["id"], "label": label, "counts": counts})
            self._touch(pid)
            return 201, {"requirementSnapshot": pub(snap)}

    def activate_snapshot(self, pid: str, sid: str, body: dict) -> tuple[int, dict]:
        with self.lock:
            self._project(pid)
            snap = next((s for s in self.snapshots[pid] if s["id"] == sid), None)
            if not snap:
                raise ApiErr(404, "NOT_FOUND", "需求快照不存在。")
            actor = body.get("actor") if isinstance(body.get("actor"), str) and body.get("actor") else DEFAULT_ACTOR
            for s in self.snapshots[pid]:
                if s["id"] == sid:
                    s["status"] = "active"
                elif s["status"] == "active":
                    s["status"] = "superseded"
            self._audit(pid, "requirement_snapshot.activate", {"requirementSnapshotId": sid}, actor)
            self._touch(pid)
            return 200, {"requirementSnapshot": pub(snap)}

    # ── 证据构建与激活 ────────────────────────────────────────────────────

    def create_evidence(self, pid: str, body: dict) -> tuple[int, dict]:
        with self.lock:
            self._project(pid)
            sid = body.get("sourceRevisionId")
            rid = body.get("requirementSnapshotId")
            if sid in (None, ""):
                ready = [s for s in self.sources[pid] if s["status"] == "ready"]
                if not ready:
                    raise ApiErr(409, "CONFLICT", "还没有扫描就绪的源码版本，请先完成源码导入。")
                sid = ready[0]["id"]
            if rid in (None, ""):
                usable = [s for s in self.snapshots[pid] if s["status"] in ("staged", "active")]
                if not usable:
                    raise ApiErr(409, "CONFLICT", "还没有可用的需求快照，请先导入需求文件。")
                rid = usable[0]["id"]
            src = next((s for s in self.sources[pid] if s["id"] == sid), None)
            if not src:
                raise ApiErr(404, "NOT_FOUND", "所选的源码版本不存在。")
            if src["status"] != "ready":
                raise ApiErr(409, "CONFLICT", "所选的源码版本尚未就绪（当前状态：" + str(src["status"]) + "），请等待扫描完成或重新选择。")
            snap = next((s for s in self.snapshots[pid] if s["id"] == rid), None)
            if not snap:
                raise ApiErr(404, "NOT_FOUND", "所选的需求快照不存在。")
            if snap["status"] not in ("staged", "active"):
                raise ApiErr(409, "CONFLICT", "所选的需求快照不可用于构建（当前状态：" + str(snap["status"]) + "）。")
            now = now_iso()
            ev = {
                "id": new_id("ev"),
                "status": "queued",
                "sourceRevisionId": sid,
                "requirementSnapshotId": rid,
                "createdAt": now,
                "updatedAt": now,
                "error": None,
                "summary": None,
                "isActive": False,
                "_fail": "追溯模型构建失败：需求编号规则无法唯一匹配到需求节点，请检查编号规则或需求文件。" if "FAIL_BUILD" in snap["label"] else None,
            }
            self.evidences[pid].insert(0, ev)
            job = self._new_job(pid, "evidence_build", ev["id"])
            self._audit(pid, "evidence.build", {"evidenceRevisionId": ev["id"], "sourceRevisionId": sid, "requirementSnapshotId": rid})
            self._touch(pid)
            return 202, {"evidenceRevision": pub(ev), "job": pub(job)}

    def activate_evidence(self, pid: str, eid: str, body: dict) -> tuple[int, dict]:
        with self.lock:
            self._project(pid)
            ev = next((e for e in self.evidences[pid] if e["id"] == eid), None)
            if not ev:
                raise ApiErr(404, "NOT_FOUND", "证据模型版本不存在。")
            if ev["status"] != "ready":
                raise ApiErr(409, "CONFLICT", "只有就绪（ready）的证据版本可以设为当前生效版本。")
            actor = body.get("actor") if isinstance(body.get("actor"), str) and body.get("actor") else DEFAULT_ACTOR
            now = now_iso()
            self.active[pid] = {
                "evidenceRevisionId": eid,
                "sourceRevisionId": ev["sourceRevisionId"],
                "requirementSnapshotId": ev["requirementSnapshotId"],
                "activatedAt": now,
                "actor": actor,
                "studioUrl": f"/studio/{pid}/index.html",
            }
            for e in self.evidences[pid]:
                e["isActive"] = e["id"] == eid
            for s in self.snapshots[pid]:
                if s["id"] == ev["requirementSnapshotId"]:
                    s["status"] = "active"
                elif s["status"] == "active":
                    s["status"] = "superseded"
            self._audit(pid, "evidence.activate", {"evidenceRevisionId": eid, "sourceRevisionId": ev["sourceRevisionId"], "requirementSnapshotId": ev["requirementSnapshotId"]}, actor)
            self._touch(pid)
            return 200, {"project": self.detail(pid)}

    def model(self, pid: str, eid: str) -> dict:
        with self.lock:
            self._project(pid)
            ev = next((e for e in self.evidences[pid] if e["id"] == eid), None)
            if not ev:
                raise ApiErr(404, "NOT_FOUND", "证据模型版本不存在。")
            if ev["status"] != "ready" or not ev["summary"]:
                raise ApiErr(409, "CONFLICT", "该证据模型版本尚未就绪，暂时无法下载。")
            snap = next((s for s in self.snapshots[pid] if s["id"] == ev["requirementSnapshotId"]), None)
            src = next((s for s in self.sources[pid] if s["id"] == ev["sourceRevisionId"]), None)
            return {
                "schema": "traceweave-mock-model-v1",
                "projectId": pid,
                "evidenceRevisionId": eid,
                "sourceRevisionId": ev["sourceRevisionId"],
                "requirementSnapshotId": ev["requirementSnapshotId"],
                "generatedAt": ev["updatedAt"],
                "summary": ev["summary"],
                "source": {"displayName": src["displayName"] if src else None, "preset": src["preset"] if src else None, "generator": src["generator"] if src else None},
                "snapshot": {"label": snap["label"] if snap else None, "counts": snap["counts"] if snap else None},
                "isActive": ev["id"] == (self.active.get(pid) or {}).get("evidenceRevisionId"),
            }

    def diff_evidence(self, pid: str, old_id: str, new_id: str) -> dict:
        """Small deterministic UI fixture of traceweave.baseline-diff/v1.

        The real backend computes this from two ``trace-model.extended.json``
        artifacts. The mock keeps only summaries, so it synthesizes a changed
        LLR text + two unconfirmed candidates when the two revisions were
        built from different requirement snapshots, and a zero diff otherwise.
        """

        with self.lock:
            self._project(pid)
            pair: list[dict] = []
            for eid in (old_id, new_id):
                ev = next((e for e in self.evidences[pid] if e["id"] == eid), None)
                if not ev:
                    raise ApiErr(404, "NOT_FOUND", "证据模型版本不存在。")
                if ev["status"] != "ready":
                    raise ApiErr(409, "CONFLICT", "证据版本尚未就绪，无法比较差异。")
                pair.append(ev)
            old_ev, new_ev = pair
            old_snap = next((s for s in self.snapshots[pid] if s["id"] == old_ev["requirementSnapshotId"]), None)
            new_snap = next((s for s in self.snapshots[pid] if s["id"] == new_ev["requirementSnapshotId"]), None)
            old_label = old_snap["label"] if old_snap else ""
            new_label = new_snap["label"] if new_snap else ""
            changed = old_id != new_id and old_label != new_label
            summary = {
                "requirementsAdded": 0, "requirementsRemoved": 0, "requirementsChanged": 1 if changed else 0,
                "linksAdded": 0, "linksRemoved": 0, "linksChanged": 0,
                "codeLocationsAdded": 0, "codeLocationsRemoved": 0, "codeLocationsChanged": 0,
                "totalChanges": 1 if changed else 0, "suspectCandidateCount": 2 if changed else 0,
            }
            requirements = {
                "added": [],
                "removed": [],
                "changed": ([{
                    "id": "MOCK-LLR-001",
                    "title": "模拟需求：输出通道使能",
                    "text": f"新基线正文：{new_label}",
                    "status": "Draft",
                    "level": "LLR",
                    "changedFields": ["text"],
                    "changes": {"text": {"old": f"旧基线正文：{old_label}", "new": f"新基线正文：{new_label}"}},
                }] if changed else []),
            }
            items = ([
                {
                    "id": "suspect-0001", "relationKind": "hierarchy-link",
                    "ruleId": "hierarchy-link-endpoint-substantive-change", "status": "unconfirmed",
                    "upstreamId": "MOCK-HLR-001", "downstreamId": "MOCK-LLR-001", "relation": "refines",
                    "triggers": [{"side": "downstream", "changedArtifactId": "MOCK-LLR-001", "changedFields": ["text"]}],
                },
                {
                    "id": "suspect-0002", "relationKind": "code-location",
                    "ruleId": "code-location-requirement-substantive-change", "status": "unconfirmed",
                    "requirementId": "MOCK-LLR-001",
                    "codeLocationRef": {"requirementId": "MOCK-LLR-001", "file": "src/control.c", "symbol": "mock_enable_output", "tag": "@satisfies"},
                    "relation": "@satisfies",
                    "triggers": [{"side": "requirement", "changedArtifactId": "MOCK-LLR-001", "changedFields": ["text"]}],
                },
            ] if changed else [])
            return {
                "schemaVersion": "traceweave.baseline-diff/v1",
                "comparable": True,
                "summary": summary,
                "requirements": requirements,
                "links": {"status": "comparable", "added": [], "removed": [], "changed": []},
                "codeLocations": {"added": [], "removed": [], "changed": []},
                "suspectCandidates": {
                    "rulesVersion": "traceweave.suspect-rules/v1",
                    "status": "machine-candidates-unconfirmed",
                    "items": items,
                },
            }

    def _coverage_model(self, pid: str, ev: dict) -> dict:
        """Deterministic mock canonical model mirroring the R4 demo shape.

        Counts follow the mock snapshot's levels so the workbench is coherent
        with the project's own fixture. Labels containing ``XSS_COVERAGE``
        inject an HTML-looking requirement title to exercise safe rendering.
        """
        project = self.projects.get(pid, {})
        snap = next((s for s in self.snapshots.get(pid, []) if s["id"] == ev["requirementSnapshotId"]), None)
        levels = (ev.get("summary") or {}).get("levels") or {}
        n_top, n_high, n_low = int(levels.get("top", 0)), int(levels.get("high", 0)), int(levels.get("low", 0))
        links_count = int(levels.get("links", 0))
        xss = "XSS_COVERAGE" in str((snap or {}).get("label", ""))
        xss_payload = '<img src=x onerror="window.__coverageXss=1">'
        reqs: list[dict] = []
        hierarchy_reqs: list[dict] = []
        links: list[dict] = []
        for i in range(1, n_top + 1):
            item = {"id": f"MOCK-TOP-{i:03d}", "level": "TOP", "title": f"模拟顶层需求 {i:02d}：系统任务与边界", "text": "顶层任务级需求（合成 mock 数据）", "source": {"status": "Synthetic-Demo", "module": "MOCK_Top"}}
            reqs.append(item)
        for i in range(1, n_high + 1):
            reqs.append({"id": f"MOCK-HLR-{i:03d}", "level": "HLR", "title": f"模拟高级需求 {i:02d}：分解与接口约束", "text": "高级需求（合成 mock 数据）", "source": {"status": "Synthetic-Demo", "module": "MOCK_High"}})
            if n_top:
                links.append({"id": f"mock-link-top-{i}", "upstreamId": f"MOCK-TOP-{(i - 1) % n_top + 1:03d}", "downstreamId": f"MOCK-HLR-{i:03d}", "relation": "derives"})
        llr_titles = ["模拟低级需求一：采样输入校验", "模拟低级需求二：高度解算与限幅", "模拟低级需求三：告警输出与迟滞", "模拟低级需求四：监控诊断与恢复"]
        for i in range(1, n_low + 1):
            title = llr_titles[(i - 1) % len(llr_titles)] if i <= len(llr_titles) else f"模拟低级需求 {i:02d}"
            if xss and i == 1:
                title = xss_payload
            reqs.append({"id": f"MOCK-LLR-{i:03d}", "level": "LLR", "title": title, "text": f"低级需求正文：{title}。合成 mock 数据，仅用于界面验证。", "source": {"status": "Approved", "module": "MOCK_Low"}})
            if n_high:
                links.append({"id": f"mock-link-low-{i}", "upstreamId": f"MOCK-HLR-{(i - 1) % max(1, n_high - 1) + 1:03d}", "downstreamId": f"MOCK-LLR-{i:03d}", "relation": "satisfies"})
        locs: list[dict] = []
        uid = 0
        annotated = max(0, n_low - 1)
        for j in range(annotated):
            anchor_count = 2 if (j == 0 and n_low >= 3) else 1
            for k in range(anchor_count):
                uid += 1
                locs.append({"uid": f"mock-loc-{uid:04d}", "requirementId": f"MOCK-LLR-{j + 1:03d}", "file": "src/mock.c", "symbol": f"mock_fn_{j + 1}", "anchorLine": 10 + j * 5 + k, "tag": "@satisfies", "evidence": f"@satisfies MOCK-LLR-{j + 1:03d}", "status": "linked"})
        orphans: list[dict] = []
        if links_count > 0:
            orphans.append({"requirementId": "MOCK-LLR-099", "file": "src/mock_orphan.c", "line": 42, "symbol": "mock_orphan_symbol", "uid": "mock-loc-orphan", "evidence": "@satisfies MOCK-LLR-099"})
            locs.append({"uid": "mock-loc-orphan", "requirementId": "MOCK-LLR-099", "file": "src/mock_orphan.c", "symbol": "mock_orphan_symbol", "tagLine": 42, "tag": "@satisfies", "evidence": "@satisfies MOCK-LLR-099", "status": "orphan"})
        trace_gaps: list[dict] = []
        for i in range(1, n_high + 1):
            has_down = any(l["upstreamId"] == f"MOCK-HLR-{i:03d}" for l in links)
            if not has_down:
                trace_gaps.append({"requirementId": f"MOCK-HLR-{i:03d}", "level": "HLR", "title": f"模拟高级需求 {i:02d}：分解与接口约束", "missing": "downstream", "reason": "no-downstream-trace-link"})
        overlay = {"schemaVersion": "traceweave.hierarchy/v1", "generatedAt": ev.get("updatedAt"), "requirements": reqs, "links": links, "traceGaps": trace_gaps, "issues": []}
        base_reqs = [{"id": r["id"], "title": r["title"], "text": r["text"], "source": r["source"]} for r in reqs if r["level"] == "LLR"]
        extended = {"schemaVersion": "traceweave/v1", "generatedAt": ev.get("updatedAt"), "demo": True, "project": {"name": project.get("name", "Mock 项目"), "baseline": (snap or {}).get("baseline") or "MOCK-BASELINE"}, "requirements": base_reqs, "codeLocations": locs, "issues": [], "gaps": [], "orphans": orphans, "hierarchy": overlay}
        return extended

    def coverage_workbench(self, pid: str, eid: str, query: dict[str, list[str]]) -> dict:
        """Read-only mock for GET .../coverage using the real pure R4 module."""
        with self.lock:
            self._project(pid)
            ev = next((e for e in self.evidences.get(pid, []) if e["id"] == eid), None)
            if not ev:
                raise ApiErr(404, "NOT_FOUND", "证据模型版本不存在。")
            if ev["status"] != "ready":
                raise ApiErr(409, "CONFLICT", "证据版本尚未就绪，无法生成覆盖工作台。", {"status": ev["status"], "evidenceRevisionId": eid})
            allowed = ["view", "q", "level", "limit", "offset"]
            unknown = sorted(set(query) - set(allowed))
            if unknown:
                raise ApiErr(400, "VALIDATION_ERROR", "不支持的查询参数：" + ", ".join(unknown), {"allowed": allowed, "unknown": unknown})
            for key in allowed:
                if key in query and len(query[key]) != 1:
                    raise ApiErr(400, "VALIDATION_ERROR", f"查询参数 {key} 只能提供一个值", {"parameter": key, "reason": "DUPLICATE_PARAMETER"})
            view = query.get("view", ["all"])[0]
            q = query.get("q", [""])[0]
            level = query.get("level", [None])[0]
            limit, offset = 100, 0
            for name in ("limit", "offset"):
                raw_value = query.get(name, [None])[0]
                if raw_value is None:
                    continue
                if not re.fullmatch(r"-?[0-9]{1,9}", raw_value):
                    raise ApiErr(400, "VALIDATION_ERROR", f"{name} 必须是整数", {"parameter": name})
                if name == "limit":
                    limit = int(raw_value)
                else:
                    offset = int(raw_value)
            model = self._coverage_model(pid, ev)
            try:
                return derive_coverage_workbench(model, view=view, query=q, level=level, limit=limit, offset=offset)
            except CoverageError as exc:
                if exc.code in ("INVALID_VIEW", "INVALID_QUERY", "INVALID_LEVEL", "INVALID_LIMIT", "INVALID_OFFSET"):
                    raise ApiErr(400, "VALIDATION_ERROR", exc.message, {"reason": exc.code, "parameter": exc.path}) from None
                raise ApiErr(409, "CONFLICT", "证据模型无法生成覆盖工作台", {"reason": exc.code, "path": exc.path}) from None

    def review_package(self, pid: str, eid: str, compare_to: str | None = None) -> tuple[bytes, str]:
        """Deterministic fake read-only review package ZIP for console UI tests.

        Mirrors the real endpoint contract (ready-only, same-project baseline)
        without reproducing the full backend generator; bytes are stable for
        the same mock state and never modify active/audit state.
        """

        with self.lock:
            project = self._project(pid)
            ev = next((e for e in self.evidences[pid] if e["id"] == eid), None)
            if not ev:
                raise ApiErr(404, "NOT_FOUND", "证据模型版本不存在。")
            if ev["status"] != "ready":
                raise ApiErr(409, "CONFLICT", "证据版本尚未就绪，无法生成审阅质量包。", {"status": ev["status"], "evidenceRevisionId": eid})
            compare_section = None
            changed = False
            if compare_to is not None:
                old = next((e for e in self.evidences[pid] if e["id"] == compare_to), None)
                if not old:
                    raise ApiErr(404, "NOT_FOUND", "对比基线证据版本不存在。", {"evidenceRevisionId": compare_to, "side": "compareTo"})
                if old["status"] != "ready":
                    raise ApiErr(409, "CONFLICT", "对比基线证据版本尚未就绪，无法生成审阅质量包。", {"evidenceRevisionId": compare_to, "side": "compareTo", "status": old["status"]})
                old_snap = next((s for s in self.snapshots[pid] if s["id"] == old["requirementSnapshotId"]), None)
                new_snap = next((s for s in self.snapshots[pid] if s["id"] == ev["requirementSnapshotId"]), None)
                changed = old["id"] != ev["id"] and (old_snap or {}).get("label", "") != (new_snap or {}).get("label", "")
                compare_section = {
                    "baselineEvidenceRevisionId": old["id"],
                    "currentEvidenceRevisionId": eid,
                    "containsRequirementText": True,
                    "containsSourceCode": False,
                    "summary": {"requirementsChanged": 1 if changed else 0, "totalChanges": 1 if changed else 0, "suspectCandidateCount": 2 if changed else 0},
                }
            manifest = {
                "schemaVersion": "traceweave.review-package/v1",
                "packageType": "traceweave.review-package",
                "readOnly": True,
                "readOnlyAnalysis": True,
                "certified": False,
                "signed": False,
                "approval": False,
                "eSign": False,
                "codeContentsOmitted": True,
                "project": {"id": pid, "name": project["name"], "description": project["description"], "baseline": "MOCK-BL"},
                "evidence": {
                    "id": eid,
                    "status": ev["status"],
                    "sourceRevisionId": ev["sourceRevisionId"],
                    "requirementSnapshotId": ev["requirementSnapshotId"],
                    "generatedAt": ev["updatedAt"],
                },
                "files": ["manifest.json", "summary.html", "README.txt", "SHA256SUMS.txt"]
                + (["audit-log.json"] if self.audits.get(pid) else [])
                + (["baseline-diff.json"] if compare_to is not None else []),
                "limitations": ["只读分析证据；非认证、非适航符合性报告、未签批、非电子签名。"],
            }
            if compare_section is not None:
                manifest["compareTo"] = compare_section
            if changed:
                manifest["files"].append("baseline-diff.json")
            manifest["files"] = sorted(set(manifest["files"]))
            summary_html = (
                "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><title>TraceWeave 审阅证据包（Mock）</title></head><body>"
                "<h1>TraceWeave 审阅证据包</h1><p>只读分析证据 · 非适航符合性报告 · 未签批 · 非电子签名</p>"
                f"<p>项目：{html.escape(project['name'])} · 证据版本：{html.escape(eid)}</p>"
                + ("<p>基线对比：旧 " + html.escape(compare_to or "") + " → 新 " + html.escape(eid) + "</p>" if compare_to else "")
                + "</body></html>"
            )
            files: dict[str, bytes] = {
                "manifest.json": (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"),
                "summary.html": summary_html.encode("utf-8"),
                "README.txt": b"TraceWeave review package (mock fixture) - read-only analysis evidence, not certified, unsigned.\n",
            }
            if compare_to is not None:
                files["baseline-diff.json"] = (
                    json.dumps(
                        {
                            "schemaVersion": "traceweave.baseline-diff/v1",
                            "oldEvidenceRevisionId": compare_to,
                            "newEvidenceRevisionId": eid,
                            "summary": compare_section["summary"] if compare_section else {},
                            "requirements": {"changed": [{"id": "MOCK-LLR-001", "changedFields": ["text"], "changes": {"text": {"old": "旧基线正文", "new": "新基线正文"}}}] if changed else []},
                        },
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    )
                    + "\n"
                ).encode("utf-8")
            if self.audits.get(pid):
                files["audit-log.json"] = (json.dumps({"schemaVersion": "traceweave.review-audit-export/v1", "events": self.audits[pid][:200]}, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
            sums = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items()))
            files["SHA256SUMS.txt"] = sums.encode("utf-8")
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                for name in sorted(files):
                    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = 0o100644 << 16
                    archive.writestr(info, files[name])
            slug = re.sub(r"[^a-z0-9]+", "-", project["name"].lower()).strip("-") or "project"
            return buffer.getvalue(), f"TraceWeave-review-{slug[:24]}-{eid}.zip"

    # ── 任务 ──────────────────────────────────────────────────────────────

    def get_job(self, jid: str) -> dict:
        with self.lock:
            job = self.jobs_by_id.get(jid)
            if not job:
                raise ApiErr(404, "NOT_FOUND", "任务不存在。")
            if job["status"] in ("queued", "running"):
                job["_polls"] += 1
                polls = job["_polls"]
                now = now_iso()
                if job["status"] == "queued":
                    job["status"] = "running"
                    job["startedAt"] = now
                if job["kind"] == "source_scan":
                    stages = [(35, "正在执行 CMake configure…"), (70, "正在扫描源码并生成编译数据库…")]
                else:
                    stages = [(40, "正在解析需求快照与源码索引…"), (75, "正在关联标注与追溯链接…")]
                if polls <= len(stages):
                    job["progress"], job["message"] = stages[polls - 1]
                else:
                    self._finish_job(job)
                job["updatedAt"] = now
            return pub(job)

    def _finish_job(self, job: dict) -> None:
        pid = job["projectId"]
        now = now_iso()
        job["finishedAt"] = now
        job["updatedAt"] = now
        if job["kind"] == "source_scan":
            src = next((s for s in self.sources[pid] if s["id"] == job["resultId"]), None)
            if src is None:
                job.update(status="failed", error="内部错误：找不到任务对应的源码版本。", message="任务失败")
                return
            if src.get("_fail"):
                job.update(status="failed", progress=100, error=src["_fail"], message="源码扫描失败")
                src.update(status="failed", error=src["_fail"], updatedAt=now)
            else:
                job.update(status="succeeded", progress=100, error=None, message="源码扫描完成")
                src.update(
                    status="ready", updatedAt=now, error=None,
                    buildType="Release", generator="Ninja", cmakeVersion="3.29.6",
                    summary={
                        "targetsTotal": 7,
                        "targetsIncluded": 6,
                        "translationUnits": 42,
                        "headers": 58,
                        "generated": 3,
                        "excluded": 1,
                        "uniqueSourceFiles": 37,
                    },
                )
                self._audit(pid, "source.scan.completed", {"sourceRevisionId": src["id"], "targetsIncluded": 6, "targetsTotal": 7})
        else:
            ev = next((e for e in self.evidences[pid] if e["id"] == job["resultId"]), None)
            if ev is None:
                job.update(status="failed", error="内部错误：找不到任务对应的证据版本。", message="任务失败")
                return
            if ev.get("_fail"):
                job.update(status="failed", progress=100, error=ev["_fail"], message="证据模型构建失败")
                ev.update(status="failed", error=ev["_fail"], updatedAt=now, summary=None)
            else:
                job.update(status="succeeded", progress=100, error=None, message="追溯模型构建完成")
                snap = next((s for s in self.snapshots[pid] if s["id"] == ev["requirementSnapshotId"]), None)
                c = snap["counts"] if snap else {"top": 0, "high": 0, "low": 0, "links": 0}
                top, high, low, links = int(c.get("top", 0)), int(c.get("high", 0)), int(c.get("low", 0)), int(c.get("links", 0))
                reqs = top + high + low
                gaps = 1 if reqs > 0 else 0
                covered = max(0, reqs - gaps)
                pct = round((covered / reqs) * 100, 1) if reqs else 0.0
                valid_locations = covered + links
                orphan = 1 if links else 0
                ev.update(
                    status="ready", updatedAt=now, error=None,
                    summary={
                        "requirements": reqs,
                        "covered": covered,
                        "gaps": gaps,
                        "coveragePct": pct,
                        "validLocations": valid_locations,
                        "orphanReferences": orphan,
                        "totalAnnotations": valid_locations + covered,
                        "issues": 0,
                        "levels": {"top": top, "high": high, "low": low, "links": links, "traceGaps": gaps, "issues": 0},
                    },
                )
                self._audit(pid, "evidence.build.completed", {"evidenceRevisionId": ev["id"], "coveragePct": pct})
        self._touch(pid)

    # ── 路由 ──────────────────────────────────────────────────────────────

    def dispatch(self, method: str, path: str, raw_body: bytes, content_type: str) -> tuple[int, dict]:
        routes = [
            (re.compile(r"^/api/projects$"), {"GET": lambda m, b: (200, self.list_projects()), "POST": lambda m, b: self.create_project(self._json(raw_body, content_type))}),
            (re.compile(r"^/api/projects/([^/]+)$"), {"GET": lambda m, b: (200, self.detail(m.group(1)))}),
            (re.compile(r"^/api/projects/([^/]+)/source-imports$"), {"POST": lambda m, b: self.create_source(m.group(1), self._json(raw_body, content_type))}),
            (re.compile(r"^/api/projects/([^/]+)/requirement-snapshots$"), {"POST": lambda m, b: self.create_snapshot(m.group(1), self._json(raw_body, content_type))}),
            (re.compile(r"^/api/projects/([^/]+)/requirement-snapshots/([^/]+)/activate$"), {"POST": lambda m, b: self.activate_snapshot(m.group(1), m.group(2), self._json(raw_body, content_type, optional=True))}),
            (re.compile(r"^/api/projects/([^/]+)/evidence-builds$"), {"POST": lambda m, b: self.create_evidence(m.group(1), self._json(raw_body, content_type))}),
            (re.compile(r"^/api/projects/([^/]+)/evidence-revisions/([^/]+)/activate$"), {"POST": lambda m, b: self.activate_evidence(m.group(1), m.group(2), self._json(raw_body, content_type, optional=True))}),
            (re.compile(r"^/api/projects/([^/]+)/evidence-revisions/([^/]+)/diff/([^/]+)$"), {"GET": lambda m, b: (200, self.diff_evidence(m.group(1), m.group(2), m.group(3)))}),
            (re.compile(r"^/api/projects/([^/]+)/evidence-revisions/([^/]+)/model$"), {"GET": lambda m, b: (200, self.model(m.group(1), m.group(2)))}),
            (re.compile(r"^/api/jobs/([^/]+)$"), {"GET": lambda m, b: (200, self.get_job(m.group(1)))}),
        ]
        for pattern, handlers in routes:
            m = pattern.match(path)
            if not m:
                continue
            handler = handlers.get(method)
            if handler is None:
                raise ApiErr(405, "METHOD_NOT_ALLOWED", f"该接口不支持 {method} 方法。")
            try:
                return handler(m, raw_body)
            except ApiErr:
                raise
        raise ApiErr(404, "NOT_FOUND", "接口不存在，请确认后端版本与前端一致。")

    @staticmethod
    def _json(raw: bytes, content_type: str, optional: bool = False) -> dict:
        ctype = (content_type or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            raise ApiErr(400, "VALIDATION_ERROR", "写操作必须使用 Content-Type: application/json。")
        if not raw.strip():
            if optional:
                return {}
            raise ApiErr(400, "VALIDATION_ERROR", "请求体不能为空，必须是 JSON 对象。")
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiErr(400, "VALIDATION_ERROR", "请求体不是有效的 JSON。")
        if not isinstance(data, dict):
            raise ApiErr(400, "VALIDATION_ERROR", "请求体必须是 JSON 对象。")
        return data


STORE = Store()

STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


def _studio_stub(pid: str) -> tuple[int, bytes, str] | None:
    with STORE.lock:
        project = STORE.projects.get(pid)
        if not project:
            return None
        active = STORE.active.get(pid)
        name = html.escape(project["name"])
        if active:
            body = (
                f"<p>当前生效证据版本：<code>{html.escape(active['evidenceRevisionId'])}</code>"
                f"（激活于 {html.escape(active['activatedAt'])}，操作人 {html.escape(active['actor'])}）</p>"
            )
        else:
            body = "<p>该项目尚未激活任何证据版本。</p>"
        doc = (
            "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><title>旗舰追溯平台 · mock</title>"
            "<style>body{font-family:-apple-system,'PingFang SC',sans-serif;background:#f6f7f9;color:#17202e;margin:0;padding:48px}"
            "main{max-width:720px;margin:auto;background:#fff;border:1px solid #e3e6eb;border-radius:14px;padding:28px 32px}"
            "h1{font-size:24px;margin:0 0 8px}.tag{display:inline-block;font-size:12px;padding:2px 9px;border-radius:99px;background:#eef4ff;color:#1d5fd6;border:1px solid #bdd1f8}"
            "code{background:#f2f4f7;border:1px solid #e3e6eb;border-radius:5px;padding:1px 5px;font-size:13px}p{color:#4b5565;line-height:1.7}</style></head>"
            f"<body><main><span class=\"tag\">Mock Studio · 仅用于前端联调</span><h1>{name} · 旗舰追溯平台</h1>{body}"
            "<p>这是 mock 服务的占位页面。真实部署时该地址由后端提供旗舰追溯界面，并注入当前项目生效的证据模型。</p>"
            "</main></body></html>"
        )
        return 200, doc.encode("utf-8"), "text/html; charset=utf-8"


def serve_static(method: str, path: str) -> tuple[int, bytes, str]:
    if method not in ("GET", "HEAD"):
        return 405, json.dumps({"error": {"code": "METHOD_NOT_ALLOWED", "message": "静态资源只支持 GET。"}}, ensure_ascii=False).encode(), "application/json; charset=utf-8"
    if path == "/favicon.ico":
        return 204, b"", "image/x-icon"

    studio = re.match(r"^/studio/([^/]+)/(index\.html)?$", path)
    if studio:
        res = _studio_stub(studio.group(1))
        if res:
            return res
        return 404, json.dumps({"error": {"code": "NOT_FOUND", "message": "项目不存在。"}}, ensure_ascii=False).encode(), "application/json; charset=utf-8"
    model_path = re.match(r"^/studio/([^/]+)/(trace-model\.json|trace-model\.extended\.json|hierarchy-model\.json|hierarchy-demo\.json)$", path)
    if model_path:
        pid = model_path.group(1)
        with STORE.lock:
            active = STORE.active.get(pid)
        if not active:
            return 404, json.dumps({"error": {"code": "NO_ACTIVE_EVIDENCE", "message": "该项目尚未激活证据模型。"}}, ensure_ascii=False).encode(), "application/json; charset=utf-8"
        try:
            model = STORE.model(pid, active["evidenceRevisionId"])
        except ApiErr as exc:
            return exc.status, json.dumps(exc.payload(), ensure_ascii=False).encode(), "application/json; charset=utf-8"
        return 200, json.dumps(model, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8"

    rel = None
    if path in ("/", "/console", "/console/", "/console/index.html", "/index.html"):
        rel = "index.html"
    elif path in ("/styles.css", "/console/styles.css"):
        rel = "styles.css"
    elif path in ("/app.js", "/console/app.js"):
        rel = "app.js"
    elif path.startswith("/console/"):
        candidate = path[len("/console/"):]
        # 只暴露 console 顶层的静态文件；不暴露 tests/ 等子目录。
        if candidate and "/" not in candidate and not candidate.startswith("."):
            rel = candidate
    if rel:
        target = (CONSOLE_DIR / rel).resolve()
        if target.parent == CONSOLE_DIR and target.is_file():
            data = target.read_bytes()
            ctype = STATIC_TYPES.get(target.suffix.lower(), "application/octet-stream")
            return 200, data, ctype
    return 404, json.dumps({"error": {"code": "NOT_FOUND", "message": "资源不存在。"}}, ensure_ascii=False).encode(), "application/json; charset=utf-8"


class Handler(BaseHTTPRequestHandler):
    server_version = "TraceWeaveMock/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # noqa: A003 - BaseHTTPRequestHandler API
        if os.environ.get("MOCK_LOG"):
            sys.stderr.write("[mock] " + (fmt % args) + "\n")

    def _send(self, status: int, body: bytes, ctype: str = "application/json; charset=utf-8", extra_headers: dict | None = None) -> None:
        self.send_response(status)
        if status != 204:
            self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD" and body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _handle(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            if path.startswith("/api/"):
                review_match = re.match(r"^/api/projects/([^/]+)/evidence-revisions/([^/]+)/review-package$", path)
                if review_match:
                    try:
                        if method != "GET":
                            raise ApiErr(405, "METHOD_NOT_ALLOWED", "审阅质量包仅支持 GET 下载。")
                        query = parse_qs(parsed.query, keep_blank_values=True)
                        unknown = sorted(set(query) - {"compareTo"})
                        if unknown:
                            raise ApiErr(400, "VALIDATION_ERROR", "不支持的查询参数：" + ", ".join(unknown), {"allowed": ["compareTo"]})
                        compare_to = None
                        if "compareTo" in query:
                            values = query["compareTo"]
                            if len(values) != 1 or not values[0].strip() or values[0] != values[0].strip():
                                raise ApiErr(400, "VALIDATION_ERROR", "compareTo 必须提供单个非空证据版本 ID。")
                            compare_to = values[0]
                        zip_bytes, filename = STORE.review_package(review_match.group(1), review_match.group(2), compare_to)
                        self._send(200, zip_bytes, "application/zip", {"Content-Disposition": f'attachment; filename="{filename}"', "X-Review-Package": "mock"})
                    except ApiErr as exc:
                        self._send(exc.status, json.dumps(exc.payload(), ensure_ascii=False).encode("utf-8"))
                    return
                coverage_match = re.match(r"^/api/projects/([^/]+)/evidence-revisions/([^/]+)/coverage$", path)
                if coverage_match:
                    try:
                        if method != "GET":
                            raise ApiErr(405, "METHOD_NOT_ALLOWED", "覆盖工作台仅支持只读 GET。")
                        query = parse_qs(parsed.query, keep_blank_values=True)
                        result = STORE.coverage_workbench(coverage_match.group(1), coverage_match.group(2), query)
                        self._send(200, json.dumps(result, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", {"Cache-Control": "no-store"})
                    except ApiErr as exc:
                        self._send(exc.status, json.dumps(exc.payload(), ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
                    return
                length_raw = self.headers.get("Content-Length") or "0"
                try:
                    length = int(length_raw)
                except ValueError:
                    length = 0
                if length > MAX_BODY:
                    self.close_connection = True
                    payload = {"error": {"code": "PAYLOAD_TOO_LARGE", "message": "请求体超过 32 MiB 上限，请改用服务器本地路径或减小归档。"}}
                    self._send(413, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
                    return
                raw = self.rfile.read(length) if length > 0 else b""
                try:
                    status, obj = STORE.dispatch(method, path, raw, self.headers.get("Content-Type", ""))
                except ApiErr as exc:
                    status, obj = exc.status, exc.payload()
                except Exception as exc:  # noqa: BLE001 - mock 服务兜底
                    if os.environ.get("MOCK_LOG"):
                        import traceback
                        traceback.print_exc()
                    status, obj = 500, {"error": {"code": "INTERNAL_ERROR", "message": f"Mock 服务内部错误：{exc}"}}
                self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"))
            else:
                status, body, ctype = serve_static(method, path)
                self._send(status, body, ctype)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):  # noqa: N802
        self._handle("GET")

    def do_HEAD(self):  # noqa: N802
        self._handle("HEAD")

    def do_POST(self):  # noqa: N802
        self._handle("POST")

    def do_PUT(self):  # noqa: N802
        self._handle("PUT")

    def do_DELETE(self):  # noqa: N802
        self._handle("DELETE")

    def do_PATCH(self):  # noqa: N802
        self._handle("PATCH")


class Server(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> int:
    parser = argparse.ArgumentParser(description="SSY TraceWeave 项目中心 Mock 服务（stdlib）")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787, help="监听端口；0 表示随机端口")
    args = parser.parse_args()
    server = Server((args.host, args.port), Handler)
    port = server.server_address[1]
    print(f"MOCK_SERVER_READY http://{args.host}:{port}/", flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
