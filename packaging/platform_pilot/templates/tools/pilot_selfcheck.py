#!/usr/bin/env python3
"""TraceWeave Windows 内网试用包的一键自检（只用 Python 标准库）。

在解压目录内用一份全新的临时数据目录启动真实平台，导入包内 ADM 合成样例，
验证：文件完整性 → 真实 CMake File API 扫描 → 需求校验 → 证据构建 →
激活 → 多口径覆盖 → 旗舰页面与模型托管 → 审阅 ZIP → 重启持久化。

自检不会连接外网，也不会改动真实项目或默认的 data/ 数据目录。
样例是仓库自带合成演示，不是真实客户数据，也不是适航证据。
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional, Tuple


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
APP = ROOT / "app"
SAMPLE = ROOT / "samples" / "adm"
SOURCE_ZIP = SAMPLE / "cmake-adm.zip"
REQUIREMENTS_DIR = SAMPLE / "requirements"
REPORT_DIR = ROOT / "selfcheck-reports"

EXPECTED_REQUIREMENTS = {"top": 4, "high": 8, "low": 12, "links": 25}
EXPECTED_SCAN = {
    "targetsTotal": 1,
    "targetsIncluded": 1,
    "translationUnits": 8,
    "headers": 1,
    "uniqueSourceFiles": 9,
}
EXPECTED_EVIDENCE = {
    "requirements": 12,
    "covered": 10,
    "gaps": 2,
    "coveragePct": 83.3,
    "validLocations": 14,
    "orphanReferences": 1,
    "totalAnnotations": 15,
    "issues": 1,
}
ROLE_FILES = {
    "top": "TOP.doors.csv",
    "high": "HLR.doors.csv",
    "low": "LLR.doors.csv",
    "links": "TRACE_LINKS.doors.csv",
}
ROLE_LABELS = {"top": "顶层需求", "high": "上层需求", "low": "底层需求", "links": "需求追溯链接"}


def sample_preset() -> str:
    """Use the packaged Ninja+Clang wrapper derived from ``adm-core``.

    The packaged sample's ``adm-core-clang`` inherits all options/scope from
    the original ``adm-core`` and only adds ``CMAKE_C_COMPILER=clang``.  This
    prevents CMake on Windows from silently choosing an unrelated installed
    MSVC ``cl.exe`` instead of the active Clang toolchain.  It never selects a
    Visual Studio generator and never changes PATH.
    """

    return "adm-core-clang"


class SelfCheckFailure(RuntimeError):
    pass


def expect(condition: Any, message: str) -> None:
    if not condition:
        raise SelfCheckFailure(message)


def short(value: Any, limit: int = 500) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + " …"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_sums(text: str) -> Dict[str, str]:
    entries: Dict[str, str] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip("\r")
        if not line:
            continue
        match = re.fullmatch(r"([0-9a-f]{64})  ([\x20-\x7e]+)", line)
        expect(match is not None, f"SHA256SUMS.txt 第 {number} 行格式非法")
        digest, rel = match.group(1), match.group(2)
        pure = PurePosixPath(rel)
        expect(not pure.is_absolute() and ".." not in pure.parts and "\\" not in rel, f"SHA256SUMS.txt 含非法路径：{rel}")
        expect(rel not in entries, f"SHA256SUMS.txt 含重复路径：{rel}")
        entries[rel] = digest
    return entries


def verify_sums_files(sums: Dict[str, str], reader) -> Tuple[int, str]:
    expected_hashes: Dict[str, str] = {}
    for rel, digest in sums.items():
        expected_hashes[rel] = digest
    for rel, digest in sorted(expected_hashes.items()):
        data = reader(rel)
        actual = sha256_bytes(data)
        expect(actual == digest, f"文件校验失败：{rel}（期望 {digest[:12]}…，实际 {actual[:12]}…）")
    return len(expected_hashes), sha256_bytes(
        json.dumps(expected_hashes, sort_keys=True, ensure_ascii=False).encode("utf-8")
    )


class Checker:
    def __init__(self) -> None:
        self.lines: List[str] = []
        self.passed = 0

    def say(self, text: str = "") -> None:
        self.lines.append(text)
        print(text, flush=True)

    def step(self, title: str) -> None:
        self.say("")
        self.say(f"[进行] {title}")

    def ok(self, detail: str) -> None:
        self.passed += 1
        self.say(f"[通过] {detail}")


class Api:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request(
        self,
        method: str,
        path: str,
        payload: Any = None,
        *,
        expect_status: Optional[int] = None,
        timeout: float = 90.0,
    ) -> Tuple[int, Dict[str, str], bytes]:
        headers: Dict[str, str] = {"Accept": "*/*"}
        data: Optional[bytes] = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        request = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=timeout) as response:
                status = int(response.status)
                response_headers = {key.lower(): value for key, value in response.headers.items()}
                body = response.read()
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            response_headers = {key.lower(): value for key, value in exc.headers.items()}
            body = exc.read()
            code = message = ""
            details: Any = None
            try:
                parsed = json.loads(body.decode("utf-8"))
                error = parsed.get("error", parsed) if isinstance(parsed, dict) else {}
                code, message, details = error.get("code", ""), error.get("message", ""), error.get("details")
            except (ValueError, UnicodeDecodeError, AttributeError):
                message = short(body.decode("utf-8", "replace"), 300)
            raise SelfCheckFailure(
                f"{method} {path} 返回 HTTP {status}：{message}（{code or '无错误码'}）"
                + (f"；详情：{short(details, 400)}" if details else "")
            ) from None
        except urllib.error.URLError as exc:
            raise SelfCheckFailure(f"无法访问本机服务 {method} {path}：{exc.reason}") from None
        if expect_status is not None and status != expect_status:
            raise SelfCheckFailure(f"{method} {path} 期望 HTTP {expect_status}，实际 HTTP {status}")
        return status, response_headers, body

    def json(self, method: str, path: str, payload: Any = None, *, expect_status: int = 200) -> Any:
        _status, _headers, body = self.request(method, path, payload, expect_status=expect_status)
        try:
            return json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise SelfCheckFailure(f"{method} {path} 的响应不是有效 UTF-8 JSON") from None

    def wait_job(self, jid: str, label: str, timeout: float = 240.0) -> Dict[str, Any]:
        deadline = time.monotonic() + timeout
        last: Dict[str, Any] = {}
        while time.monotonic() < deadline:
            last = self.json("GET", f"/api/jobs/{jid}")
            status = last.get("status")
            if status == "succeeded":
                return last
            if status == "failed":
                raise SelfCheckFailure(
                    f"{label}失败（任务 {jid}）：{short(last.get('error'), 900)}"
                )
            time.sleep(0.25)
        raise SelfCheckFailure(f"{label}超时（{timeout:.0f} 秒）；最后状态：{short(last, 500)}")


class RunningLauncher:
    def __init__(self, work: Path, data_dir: Path, name: str) -> None:
        self.work = work
        self.data_dir = data_dir
        self.ready = work / f"{name}-ready.json"
        self.stop = work / f"{name}-stop.txt"
        self.log = work / f"{name}-service.log"
        self.proc: Optional[subprocess.Popen[Any]] = None
        self.log_handle: Optional[Any] = None
        self.info: Dict[str, Any] = {}
        self.base_url = ""

    def start(self, timeout: float = 35.0) -> "RunningLauncher":
        self.log_handle = open(self.log, "wb")
        command = [
            sys.executable,
            "-X",
            "utf8",
            "-u",
            str(TOOLS / "pilot_launcher.py"),
            "--no-browser",
            "--quiet",
            "--port",
            "0",
            "--data-dir",
            str(self.data_dir),
            "--ready-file",
            str(self.ready),
            "--stop-file",
            str(self.stop),
        ]
        self.proc = subprocess.Popen(
            command,
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.ready.exists():
                try:
                    self.info = json.loads(self.ready.read_text(encoding="utf-8"))
                    self.base_url = str(self.info["url"]).rstrip("/")
                    return self
                except (OSError, ValueError, KeyError):
                    pass
            if self.proc.poll() is not None:
                raise SelfCheckFailure("本机启动器提前退出：\n" + self.log_tail())
            time.sleep(0.15)
        raise SelfCheckFailure("本机启动器在 35 秒内未报告就绪：\n" + self.log_tail())

    def log_tail(self, limit: int = 2500) -> str:
        try:
            if self.log_handle is not None:
                self.log_handle.flush()
            data = self.log.read_bytes()
            return data.decode("utf-8", "replace")[-limit:].strip() or "（启动器没有输出）"
        except OSError:
            return "（无法读取启动器日志）"

    def stop_launcher(self, timeout: float = 20.0) -> str:
        if self.proc is None:
            return "未启动"
        if self.proc.poll() is None:
            self.stop.write_text("stop\n", encoding="utf-8")
            try:
                self.proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=5)
        if self.log_handle is not None:
            try:
                self.log_handle.close()
            except OSError:
                pass
            self.log_handle = None
        return f"启动器退出码 {self.proc.returncode}；" + self.log_tail(600)


def has_nonempty_code_contents(value: Any) -> bool:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "codeContents" and item not in ({}, None):
                return True
            if has_nonempty_code_contents(item):
                return True
    elif isinstance(value, list):
        for item in value:
            if has_nonempty_code_contents(item):
                return True
    return False


def verify_review_package(data: bytes) -> Dict[str, Any]:
    expect(data.startswith(b"PK"), "审阅包不是 ZIP 文件")
    require_names = {
        "manifest.json",
        "trace-model.json",
        "trace-model.extended.json",
        "hierarchy-overlay.json",
        "traceability-matrix.csv",
        "summary.html",
        "README.txt",
        "SHA256SUMS.txt",
    }
    with zipfile.ZipFile(io.BytesIO(data), "r") as archive:
        expect(archive.testzip() is None, "审阅包 ZIP 内有损坏条目")
        names = archive.namelist()
        expect(len(names) == len(set(names)), "审阅包 ZIP 含重复条目")
        expect(require_names <= set(names), "审阅包缺少必需文件：" + ", ".join(sorted(require_names - set(names))))
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        expect(manifest.get("schemaVersion") == "traceweave.review-package/v1", "审阅包 manifest schema 不符")
        for flag, wanted in (("readOnly", True), ("readOnlyAnalysis", True), ("certified", False), ("signed", False), ("approval", False), ("eSign", False)):
            expect(manifest.get(flag) is wanted, f"审阅包 manifest 的 {flag} 应为 {wanted}")
        expect(manifest.get("codeContentsOmitted") is True, "审阅包 manifest 未声明移除 codeContents")
        expect(manifest.get("files") == sorted(names), "审阅包 manifest.files 与 ZIP 文件列表不一致")
        for model_name in ("trace-model.json", "trace-model.extended.json"):
            model = json.loads(archive.read(model_name).decode("utf-8"))
            expect(model.get("demo") is False, f"审阅包 {model_name} 的 demo 应为 false")
            expect(not has_nonempty_code_contents(model), f"审阅包 {model_name} 仍包含非空 codeContents")
        sums = parse_sums(archive.read("SHA256SUMS.txt").decode("utf-8"))
        expect(set(sums) == set(names) - {"SHA256SUMS.txt"}, "审阅包内部 SHA256SUMS.txt 文件集不匹配")
        verify_sums_files(sums, lambda rel: archive.read(rel))
        expect(b"text/html" not in archive.read("summary.html").lower() or b"<!doctype html" in archive.read("summary.html").lower(), "summary.html 不是离线 HTML")
        return {
            "fileCount": len(names),
            "matrixBytes": len(archive.read("traceability-matrix.csv")),
            "manifestFiles": len(manifest.get("files", [])),
        }


def run_checks(checker: Checker) -> None:
    # 1. Integrity ---------------------------------------------------------
    checker.step("1/10 检查解压目录是否完整（SHA256SUMS.txt）")
    sums_file = ROOT / "SHA256SUMS.txt"
    expect(sums_file.is_file(), "缺少 SHA256SUMS.txt；压缩包可能没有完整解压")
    sums = parse_sums(sums_file.read_text(encoding="utf-8"))
    expect(len(sums) >= 20, "SHA256SUMS.txt 列出的文件过少")
    for rel in sums:
        expect((ROOT / PurePosixPath(rel)).is_file(), f"缺少文件：{rel}")
    for required in (
        "app/platform/traceweave_platform/__init__.py",
        "app/platform/console/index.html",
        "app/studio/dist/index.html",
        "app/engine/traceweave_engine/__init__.py",
        "app/project_import/traceweave_import/__init__.py",
        "app/hierarchy/tw_hierarchy/__init__.py",
        "samples/adm/cmake-adm.zip",
        "pilot.config.json",
        "REQUIREMENTS-GUIDE.md",
    ):
        expect(required in sums, f"SHA256SUMS.txt 未登记必需文件：{required}")
    count, digest = verify_sums_files(sums, lambda rel: (ROOT / PurePosixPath(rel)).read_bytes())
    checker.ok(f"{count} 个文件 SHA-256 与清单一致（清单集合指纹 {digest[:16]}…）")

    # 2. Environment -------------------------------------------------------
    checker.step("2/10 检查本机 Python / CMake / Ninja / C 编译器")
    version = sys.version_info
    expect(version >= (3, 10), f"Python 需要 3.10+，当前 {version.major}.{version.minor}.{version.micro}")
    checker.ok(f"Python {version.major}.{version.minor}.{version.micro}（{sys.executable}）")
    env = os.environ.copy()
    tool_paths: Dict[str, Optional[str]] = {}
    compiler_candidates = ("clang", "clang-20", "clang++", "clang-cl", "cc", "gcc", "cl")
    for tool in ("cmake", "ninja") + compiler_candidates:
        tool_paths[tool] = shutil.which(tool, path=env.get("PATH"))
    expect(tool_paths["cmake"] is not None, "PATH 中找不到 cmake；请在已安装 CMake 的机器上从命令行运行 SelfCheck.cmd")
    expect(tool_paths["ninja"] is not None, "PATH 中找不到 ninja；请从已初始化 clang20 + Ninja 的开发终端运行本脚本，不要双击普通资源管理器图标")
    if sample_preset() == "adm-core-clang":
        expect(tool_paths["clang"] is not None, "PATH 中找不到 clang 可执行文件；样例预设 adm-core-clang 需要 Clang。请从已初始化 Clang20 + Ninja 的开发终端运行，本包不会改用 Visual Studio 的 cl.exe")
        compiler = "clang"
    else:
        compiler = next((name for name in compiler_candidates if tool_paths[name]), None)
        expect(compiler is not None, "PATH 中找不到 C 编译器；请从已初始化 Clang20 + Ninja 的开发终端运行本脚本（本包不会加载 Visual Studio 环境）")
    try:
        cmake_first = subprocess.run(
            [tool_paths["cmake"], "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", timeout=20, check=False,
        ).stdout.splitlines()[0].strip()
        ninja_version = subprocess.run(
            [tool_paths["ninja"], "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", timeout=20, check=False,
        ).stdout.strip().splitlines()[0]
    except (OSError, subprocess.TimeoutExpired, IndexError) as exc:
        raise SelfCheckFailure(f"无法执行 CMake/Ninja 版本检查：{exc}") from None
    checker.ok(f"{cmake_first}；Ninja {ninja_version}；首个可见编译器 {compiler} @ {tool_paths[compiler]}")
    checker.ok("样例预设固定为 adm-core-clang（继承原 adm-core 的 Ninja 预设，仅显式指定 CMAKE_C_COMPILER=clang）；本包不加载 Visual Studio、不改 PATH")
    expect((APP / "studio" / "dist" / "index.html").is_file(), "缺少旗舰前端产物 app/studio/dist/index.html")
    expect((APP / "platform" / "console" / "app.js").is_file(), "缺少项目中心 app/platform/console/app.js")
    checker.ok("项目中心与旗舰静态产物存在")

    # Keep run artifacts in the OS temp directory so nested package + long
    # project/snapshot paths stay below Windows' classic MAX_PATH.  The report
    # itself remains beside the package under selfcheck-reports/.
    work = Path(tempfile.mkdtemp(prefix="twself-"))
    data_dir = work / "data"
    launcher: Optional[RunningLauncher] = None
    passed_all = False
    try:
        # 3. launcher + health --------------------------------------------
        checker.step("3/10 启动本机服务并确认只绑定回环地址")
        launcher = RunningLauncher(work, data_dir, "first").start()
        expect(launcher.base_url.startswith("http://127.0.0.1:"), f"服务地址不是本机回环：{launcher.base_url}")
        api = Api(launcher.base_url)
        health = api.json("GET", "/api/health")
        expect(health.get("status") == "ok" and health.get("service") == "traceweave-platform", f"健康检查异常：{health}")
        expect(health.get("version") == "0.2.0-alpha", f"平台版本不是 0.2.0-alpha：{health.get('version')}")
        _s, _h, home = api.request("GET", "/", expect_status=200)
        expect("TraceWeave" in home.decode("utf-8", "replace"), "项目中心首页缺少 TraceWeave 页面标题")
        _s, _h, app_js = api.request("GET", "/app.js", expect_status=200)
        expect(len(app_js) > 10000, "项目中心 app.js 内容异常短")
        checker.ok(f"服务 {launcher.base_url} 健康，版本 {health['version']}，项目中心可访问")

        # 4. create project + source scan ---------------------------------
        checker.step("4/10 通过真实 HTTP 导入合成 ADM 源码并等待 CMake 扫描")
        project = api.json("POST", "/api/projects", {
            "name": "Windows 内网样例自检（合成）",
            "description": "包内 ADM 合成示例的运行验证；不是客户数据，不是适航证据。",
        }, expect_status=201)["project"]
        pid = project["id"]
        expect(re.fullmatch(r"prj_[0-9a-f]+", pid) is not None, f"项目 ID 格式异常：{pid}")
        expect(SOURCE_ZIP.is_file(), f"缺少样例源码归档：{SOURCE_ZIP}")
        source_bytes = SOURCE_ZIP.read_bytes()
        preset = sample_preset()
        expected_scan = EXPECTED_SCAN
        import_payload = {
            "archiveBase64": base64.b64encode(source_bytes).decode("ascii"),
            "archiveFilename": "cmake-adm.zip",
            "preset": preset,
            "displayName": "ADM 合成样例（包内）",
        }
        # Multi-step preflight is read-only and must offer preset choices before scanning.
        listing = api.json("POST", f"/api/projects/{pid}/source-inspections", {
            "archiveBase64": import_payload["archiveBase64"],
            "archiveFilename": import_payload["archiveFilename"],
        }, expect_status=200)["inspection"]
        expect(listing.get("hasCMakeLists") is True, f"只读预检未找到 CMakeLists：{short(listing)}")
        expect("adm-core-clang" in [item.get("name") for item in listing.get("presets", [])], "只读预检未列出派生预设 adm-core-clang")
        chosen = api.json("POST", f"/api/projects/{pid}/source-inspections", {
            "archiveBase64": import_payload["archiveBase64"],
            "archiveFilename": import_payload["archiveFilename"],
            "preset": preset,
        }, expect_status=200)["inspection"]
        expect(chosen.get("generator") == "Ninja", f"预检生成器应为 Ninja：{chosen.get('generator')}")
        expect(chosen.get("configurations") == ["Release"] and not chosen.get("requiresConfigurationSelection"), f"预检配置信息异常：{short(chosen)}")
        # Default packaged sourceRoots enables sourcePath mode without relocating the real repo.
        probe_dir = ROOT / "sources" / ("selfcheck-" + secrets.token_hex(4))
        try:
            shutil.copytree(SAMPLE / "source", probe_dir)
            path_info = api.json("POST", f"/api/projects/{pid}/source-inspections", {
                "sourcePath": str(probe_dir),
            }, expect_status=200)["inspection"]
            expect(path_info.get("origin") == "source_path" and path_info.get("hasCMakeLists") is True, f"sourcePath 预检失败：{short(path_info)}")
        finally:
            shutil.rmtree(probe_dir, ignore_errors=True)
        expect(api.json("GET", f"/api/projects/{pid}").get("sourceRevisions") == [], "只读预检不应创建源码版本")
        checker.ok("多步预检：列出候选预设，选择 adm-core-clang 后返回 Ninja/Release 单配置；包内默认源码根启用 sourcePath，且预检无副作用")
        imported = api.json("POST", f"/api/projects/{pid}/source-imports", import_payload, expect_status=202)
        sid = imported["sourceRevision"]["id"]
        try:
            scan_job = api.wait_job(imported["job"]["id"], "源码扫描")
        except SelfCheckFailure as exc:
            raise SelfCheckFailure(
                f"{exc}\n--- 本机服务日志尾部（含 CMake / 引擎原始诊断；请一并带回复核）---\n{launcher.log_tail(6000)}"
            ) from None
        expect(scan_job.get("resultId") == sid, "源码扫描任务 resultId 与源码版本不一致")
        detail = api.json("GET", f"/api/projects/{pid}")
        source_rev = next((row for row in detail["sourceRevisions"] if row["id"] == sid), None)
        expect(source_rev is not None and source_rev["status"] == "ready", f"源码版本未就绪：{short(source_rev)}")
        scan_summary = source_rev.get("summary") or {}
        for key, wanted in expected_scan.items():
            expect(scan_summary.get(key) == wanted, f"CMake 扫描摘要 {key} 期望 {wanted}，实际 {scan_summary.get(key)}；完整：{short(scan_summary)}")
        checker.ok(
            f"项目 {pid} 创建成功；预设 {preset}；CMake {source_rev.get('cmakeVersion')} / {source_rev.get('generator')} / "
            f"{source_rev.get('buildType')}；纳入目标 {scan_summary['targetsIncluded']}/{scan_summary['targetsTotal']}，"
            f"编译单元 {scan_summary['translationUnits']}，头文件 {scan_summary['headers']}，唯一源码 {scan_summary['uniqueSourceFiles']}"
        )

        # 5. requirements --------------------------------------------------
        checker.step("5/10 校验简化版可选 CSV 与四份原始 DOORS 样例（保留 BOM/CRLF 字节）")
        # Simplified manual mode: one ID,Content file only; omitted roles are zero.
        simple_probe = api.json("POST", f"/api/projects/{pid}/requirement-snapshots", {
            "label": "简化导入自检（仅 LLR，两列）",
            "files": {"low": {"filename": "LLR-simplified.csv", "content": "ID,Content\r\nSSY-LLR-001,\"Simplified probe, with comma\"\r\nSSY-LLR-002,Second simplified probe\r\n"}},
        }, expect_status=201)["requirementSnapshot"]
        expect(simple_probe.get("counts") == {"top": 0, "high": 0, "low": 2, "links": 0}, f"简化导入计数不符：{simple_probe.get('counts')}")
        expect([item.get("role") for item in simple_probe.get("files", [])] == ["low"], "简化导入文件元数据应只记录实际提供的 low")
        expect(simple_probe.get("files", [{}])[0].get("format") == "simplified", "简化导入格式标记应为 simplified")
        checker.ok("简化导入：只提供 low 一份两列 ID,Content 校验通过，计数 TOP 0 / HLR 0 / LLR 2 / links 0，不含补造需求")
        files_payload: Dict[str, Dict[str, str]] = {}
        for role, filename in ROLE_FILES.items():
            raw = REQUIREMENTS_DIR / filename
            expect(raw.is_file(), f"缺少样例需求文件：{raw}")
            raw_bytes = raw.read_bytes()
            expect(raw_bytes.startswith(b"\xef\xbb\xbf"), f"样例 {filename} 缺少 UTF-8 BOM")
            files_payload[role] = {"filename": filename, "content": raw_bytes.decode("utf-8")}
        snapshot_response = api.json("POST", f"/api/projects/{pid}/requirement-snapshots", {
            "label": "ADM 内网样例快照 A（合成）",
            "baseline": "ADM-PILOT-SAMPLE-A",
            "files": files_payload,
        }, expect_status=201)
        snapshot = snapshot_response["requirementSnapshot"]
        req_id = snapshot["id"]
        expect(snapshot.get("counts") == EXPECTED_REQUIREMENTS, f"需求计数不符：{snapshot.get('counts')}")
        checker.ok(
            "快照 " + req_id + " 校验通过：TOP 4 / HLR 8 / LLR 12 / links 25；"
            "只表示结构可导入，不代表需求已批准"
        )

        # 6. evidence build ------------------------------------------------
        checker.step("6/10 生成三层证据模型并核对声明覆盖、缺口与孤立引用")
        build_response = api.json("POST", f"/api/projects/{pid}/evidence-builds", {
            "sourceRevisionId": sid,
            "requirementSnapshotId": req_id,
        }, expect_status=202)
        eid = build_response["evidenceRevision"]["id"]
        try:
            build_job = api.wait_job(build_response["job"]["id"], "证据构建")
        except SelfCheckFailure as exc:
            raise SelfCheckFailure(
                f"{exc}\n--- 本机服务日志尾部（含 CMake / 引擎原始诊断；请一并带回复核）---\n{launcher.log_tail(6000)}"
            ) from None
        expect(build_job.get("resultId") == eid, "证据构建任务 resultId 与证据版本不一致")
        evidence = api.json("GET", f"/api/projects/{pid}/evidence-revisions/{eid}")["evidenceRevision"]
        expect(evidence.get("status") == "ready", f"证据版本未就绪：{short(evidence)}")
        summary = evidence.get("summary") or {}
        for key, wanted in EXPECTED_EVIDENCE.items():
            expect(summary.get(key) == wanted, f"证据摘要 {key} 期望 {wanted}，实际 {summary.get(key)}；完整：{short(summary)}")
        levels = summary.get("levels") or {}
        for key, wanted in {"top": 4, "high": 8, "low": 12, "links": 25, "traceGaps": 1}.items():
            expect(levels.get(key) == wanted, f"层级 {key} 期望 {wanted}，实际 {levels.get(key)}")
        model_headers, model_body = None, None
        _s, model_headers, model_body = api.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/model?kind=extended", expect_status=200)
        base_model = json.loads(model_body.decode("utf-8"))
        expect(base_model.get("demo") is False, "真实导入链路的模型 demo 应为 false")
        checker.ok(
            f"证据 {eid} 就绪：需求 {summary['requirements']}，有锚点 {summary['covered']}，缺口 {summary['gaps']}，"
            f"声明覆盖 {summary['coveragePct']}%，有效位置 {summary['validLocations']}，"
            f"孤立引用 {summary['orphanReferences']}，总标注 {summary['totalAnnotations']}，模型 demo=false"
        )
        checker.say("        注：83.3% 只表示 10/12 条 LLR 存在有效 @satisfies 代码锚点，不代表测试通过或适航符合。")

        # 7. coverage ------------------------------------------------------
        checker.step("7/10 查询多口径覆盖与缺口工作台")
        coverage = api.json("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/coverage?view=all&limit=100")
        expect(coverage.get("schemaVersion") == "traceweave.coverage-workbench/v1", f"覆盖工作台 schema 异常：{coverage.get('schemaVersion')}")
        cov_summary = coverage.get("summary") or {}
        expect(cov_summary.get("totalRequirements") == 24, f"需求总数应为 24，实际 {cov_summary.get('totalRequirements')}")
        expect(cov_summary.get("byLevel") == {"TOP": 4, "HLR": 8, "LLR": 12}, f"层级计数不符：{cov_summary.get('byLevel')}")
        low = cov_summary.get("lowLevel") or {}
        expect(low.get("annotated") == 10 and low.get("gaps") == 2 and low.get("coveragePct") == 83.3, f"LLR 覆盖口径不符：{low}")
        expect(cov_summary.get("orphanReferences") == 1 and cov_summary.get("orphanIds") == 1, f"孤立引用口径不符：{short(cov_summary.get('orphanReferences'))}")
        counts = cov_summary.get("counts") or {}
        expect(counts.get("traceabilityGaps") == 1, f"层间缺口应为 1，实际 {counts.get('traceabilityGaps')}")
        expect((cov_summary.get("testEvidence") or {}).get("status") == "not-collected", "测试证据应为 not-collected（未采集）")
        gap_view = api.json("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/coverage?view=gaps&limit=100")
        expect(gap_view["page"]["total"] == 2, f"缺口视图应返回 2 条需求，实际 {gap_view['page']['total']}")
        orphan_view = api.json("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/coverage?view=orphan-references&limit=100")
        expect(len(orphan_view.get("orphanReferences") or []) == 1, "孤立引用视图应返回 1 组引用")
        expect(orphan_view["page"]["total"] == 0, "孤立引用不应计入需求行数")
        trace_view = api.json("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/coverage?view=traceability-gaps&limit=100")
        expect(len(trace_view.get("traceabilityGaps") or []) == 1, "层间缺口视图应返回 1 条")
        checker.ok("总需求 24（TOP 4 / HLR 8 / LLR 12）；标注 10、缺口 2、孤立引用 1 组（不计需求）、层间缺口 1、测试未采集")

        # 8. activate + studio --------------------------------------------
        checker.step("8/10 人工激活该证据版本并确认旗舰页面/模型使用当前 active 版本")
        activated = api.json("POST", f"/api/projects/{pid}/evidence-revisions/{eid}/activate", {"actor": "selfcheck"}, expect_status=200)
        active = (activated.get("project") or activated).get("active") or {}
        expect(active.get("evidenceRevisionId") == eid, f"激活后 active 指针未指向该证据：{short(active)}")
        expect(active.get("studioUrl") == f"/studio/{pid}/index.html", f"旗舰入口异常：{active.get('studioUrl')}")
        _s, headers, studio_html = api.request("GET", f"/studio/{pid}/index.html", expect_status=200)
        expect("text/html" in headers.get("content-type", ""), "旗舰页面 Content-Type 不是 HTML")
        expect(len(studio_html) > 10000, "旗舰页面内容异常短")
        hosted_model = api.json("GET", f"/studio/{pid}/trace-model.extended.json")
        expect(hosted_model.get("demo") is False and hosted_model.get("generatedAt") == base_model.get("generatedAt"), "旗舰托管的 extended 模型与 active 证据不一致")
        project_after = api.json("GET", f"/api/projects/{pid}")
        expect(project_after["active"]["evidenceRevisionId"] == eid, "重新读取项目时 active 指针已变化")
        expect(any(item.get("isActive") for item in project_after["evidenceRevisions"] if item["id"] == eid), "证据列表未标记 isActive")
        checker.ok("active 指针与旗舰托管模型一致（读取/展示只读，不修改证据）")

        # 9. review package ------------------------------------------------
        checker.step("9/10 下载可复现审阅质量包并核对脱敏、标志与内部校验值")
        _s, headers, package = api.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/review-package", expect_status=200, timeout=120)
        expect("application/zip" in headers.get("content-type", ""), f"审阅包 Content-Type 异常：{headers.get('content-type')}")
        expect("attachment" in headers.get("content-disposition", "").lower(), "审阅包未声明 attachment 下载")
        pkg_info = verify_review_package(package)
        package_digest = sha256_bytes(package)
        checker.ok(
            f"审阅包 ZIP {len(package)} 字节，SHA-256 {package_digest}；{pkg_info['fileCount']} 个文件，"
            "内部校验全部一致；readOnly=true、certified=false、codeContents 已清空"
        )
        audit_before = api.json("GET", f"/api/projects/{pid}/audit?limit=200")
        _s, _h, package_again = api.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/review-package", expect_status=200, timeout=120)
        audit_after = api.json("GET", f"/api/projects/{pid}/audit?limit=200")
        expect(sha256_bytes(package_again) == package_digest, "相同输入两次生成的审阅包字节不一致")
        expect(len(audit_before["audit"]) == len(audit_after["audit"]), "下载审阅包意外新增了审计记录（应只读）")
        checker.ok("重复下载字节一致，且未改动审计记录")

        # 10. restart persistence -----------------------------------------
        checker.step("10/10 停止并重启本机服务，确认项目/证据/active 指针持久化")
        stop_message = launcher.stop_launcher()
        expect("退出码 0" in stop_message, "首次启动的实例未能正常收尾：" + stop_message)
        launcher = RunningLauncher(work, data_dir, "second").start()
        api2 = Api(launcher.base_url)
        health2 = api2.json("GET", "/api/health")
        expect(health2.get("status") == "ok", "重启后健康检查失败")
        restored = api2.json("GET", f"/api/projects/{pid}")
        expect((restored.get("active") or {}).get("evidenceRevisionId") == eid, "重启后 active 指针丢失")
        expect(restored.get("project", {}).get("name") == project["name"], "重启后项目名称不一致")
        hosted_again = api2.json("GET", f"/studio/{pid}/trace-model.extended.json")
        expect(hosted_again.get("generatedAt") == base_model.get("generatedAt") and hosted_again.get("demo") is False, "重启后旗舰模型内容变化")
        stop_message2 = launcher.stop_launcher()
        launcher = None
        expect("退出码 0" in stop_message2, "重启实例未能正常收尾：" + stop_message2)
        checker.ok("使用同一数据目录重启后，项目、证据版本与 active 指针仍在；服务关闭正常")

        passed_all = True
    finally:
        if launcher is not None:
            try:
                launcher.stop_launcher()
            except Exception:
                pass
        if passed_all:
            shutil.rmtree(work, ignore_errors=True)
        else:
            checker.say(f"        失败现场（日志与临时数据）保留在：{work}")


def main() -> int:
    started = datetime.now(timezone.utc)
    checker = Checker()
    checker.say("TraceWeave 内网试用包 · 一键自检（合成样例）")
    checker.say("边界：本自检只证明工具与样例链路，不是需求正确性、验证通过、认证或适航结论。")
    checker.say(f"时间（UTC）：{started.strftime('%Y-%m-%dT%H:%M:%SZ')}")
    checker.say(f"解压目录：{ROOT}")
    failure: Optional[BaseException] = None
    try:
        run_checks(checker)
    except SelfCheckFailure as exc:
        failure = exc
        checker.say("")
        checker.say(f"[失败] {exc}")
    except Exception as exc:  # keep a useful report even for unexpected errors
        failure = exc
        checker.say("")
        checker.say(f"[异常] {type(exc).__name__}: {exc}")
        checker.lines.extend(traceback.format_exc().splitlines())
    finished = datetime.now(timezone.utc)
    elapsed = (finished - started).total_seconds()
    checker.say("")
    if failure is None:
        checker.say(f"SELF-CHECK PASS — {checker.passed} 项检查全部通过，用时 {elapsed:.1f} 秒。")
    else:
        checker.say(f"SELF-CHECK FAIL — 已通过 {checker.passed} 项；用时 {elapsed:.1f} 秒。请把本报告和失败现场一起带回复核。")
    checker.say("提醒：样例与自检结果不代表真实项目通过，也不构成认证、签批或适航符合性。")
    report_name = f"selfcheck-{started.strftime('%Y%m%d-%H%M%S')}.txt"
    try:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        report_path = REPORT_DIR / report_name
        report_path.write_text("\n".join(checker.lines) + "\n", encoding="utf-8")
        print(f"\n报告已保存：{report_path}", flush=True)
        print("该报告在解压目录的 selfcheck-reports 文件夹中；可带回开发侧复核。", flush=True)
    except OSError as exc:
        print(f"\n警告：无法写入自检报告文件（{exc}）；屏幕输出仍完整。", flush=True)
    return 0 if failure is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
