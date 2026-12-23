#!/usr/bin/env python3
"""TraceWeave Windows 内网试用包（r8）的本机启动器。

只依赖 Python 标准库。启动器把数据写到解压目录下的 ``data/``，只监听
127.0.0.1，并在服务就绪后自动打开默认浏览器。r8 起默认内容为随包内置的
只读自管理基线 ``builtin/self_project/``：启动器把包内该目录通过
``--builtin-dir`` 交给平台服务，由后端校验后种入只读项目
``prj_builtin_self``。默认路径不需要 CMake/Ninja/Clang；旧 ADM 样例仅是
非默认 legacy 参考，由使用者在项目中心手动导入。

自检脚本复用同一个启动器，通过 ``--ready-file`` / ``--stop-file`` 在验证
生命周期内自动收尾；正常双击启动不支持这些隐藏参数。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any, Dict, Optional, Sequence


DEFAULT_SOURCE_ROOTS = ("sources",)
MAX_SOURCE_ROOTS = 64
BUILTIN_PROJECT_SUBDIR = ("builtin", "self_project")
BUILTIN_ARTIFACT_HINT = "内置只读自管理基线 builtin/self_project/manifest.json"


class SourceRootConfigError(ValueError):
    """Invalid pilot.config.json / source root selection."""


def bundle_root() -> Path:
    return Path(__file__).resolve().parents[1]


def app_root() -> Path:
    return bundle_root() / "app"


def packaged_builtin_dir(root: Optional[Path] = None) -> Optional[Path]:
    """Return the bundled read-only baseline directory when it is present."""

    candidate = (root if root is not None else bundle_root()).joinpath(*BUILTIN_PROJECT_SUBDIR)
    if (candidate / "manifest.json").is_file():
        return candidate.resolve()
    return None


def resolve_source_roots(
    root: Path,
    *,
    env: Optional[Dict[str, str]] = None,
    cli_roots: tuple[str, ...] = (),
) -> tuple[list[Path], list[str]]:
    """Resolve local roots explicitly enabled for the server's sourcePath mode.

    Configured roots come from ``pilot.config.json`` (``sourceRoots`` list of
    absolute paths or paths relative to the extracted bundle).  The env var
    ``TRACEWEAVE_ALLOW_SOURCE_ROOTS`` and repeated ``--allow-source-root`` CLI
    values extend that list.  No parent/drive root is added implicitly.
    """

    environ = env if env is not None else os.environ
    configured: list[str] = []
    config_path = root / "pilot.config.json"
    if config_path.exists():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise SourceRootConfigError(f"无法读取 pilot.config.json：{exc}") from None
        if not isinstance(data, dict):
            raise SourceRootConfigError("pilot.config.json 顶层必须是 JSON 对象")
        raw_roots = data.get("sourceRoots", list(DEFAULT_SOURCE_ROOTS))
        if not isinstance(raw_roots, list) or not all(isinstance(item, str) and item.strip() for item in raw_roots):
            raise SourceRootConfigError("pilot.config.json 的 sourceRoots 必须是非空字符串数组")
        configured.extend(raw_roots)
    else:
        configured.extend(DEFAULT_SOURCE_ROOTS)
    env_raw = str(environ.get("TRACEWEAVE_ALLOW_SOURCE_ROOTS", "") or "").strip()
    if env_raw:
        configured.extend(part.strip() for part in env_raw.split(os.pathsep) if part.strip())
    configured.extend(item for item in cli_roots if isinstance(item, str) and item.strip())
    if len(configured) > MAX_SOURCE_ROOTS:
        raise SourceRootConfigError(f"允许的源码根数量超过上限（最多 {MAX_SOURCE_ROOTS} 个）")

    roots: list[Path] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for raw in configured:
        expanded = os.path.expandvars(os.path.expanduser(raw.strip()))
        candidate = Path(expanded)
        if not candidate.is_absolute():
            candidate = root / candidate
        # Only the default bundled ``sources`` directory is created on demand;
        # a mistyped explicit root is reported instead of silently fabricated.
        if raw.strip() == "sources":
            try:
                candidate.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise SourceRootConfigError(f"无法创建默认源码目录 {candidate}：{exc}") from None
        try:
            resolved = candidate.resolve(strict=True)
        except (OSError, RuntimeError):
            warnings.append(f"源码根不存在或无法访问，已忽略：{candidate}")
            continue
        if not resolved.is_dir():
            warnings.append(f"源码根不是目录，已忽略：{resolved}")
            continue
        key = os.path.normcase(str(resolved))
        if key not in seen:
            seen.add(key)
            roots.append(resolved)
    if not roots:
        raise SourceRootConfigError(
            "没有可用的本地源码根；请检查 pilot.config.json 的 sourceRoots 或 TRACEWEAVE_ALLOW_SOURCE_ROOTS"
        )
    return roots, warnings


def build_serve_command(
    *,
    python_executable: str,
    port: int,
    data_dir: Path,
    app: Path,
    allowed_source_roots: Sequence[Path] = (),
    builtin_dir: Optional[Path] = None,
) -> list[str]:
    """Build the ``python -m traceweave_platform serve`` command line.

    ``builtin_dir`` is passed explicitly when the packaged baseline exists so
    the service seeds ``prj_builtin_self`` even though the launcher starts the
    child with ``cwd=<root>/app`` (the CLI's repository-checkout fallback would
    look for ``<cwd>/builtin/self_project``).  When ``builtin_dir`` is None the
    backend keeps its own resolution order (``TRACEWEAVE_BUILTIN_DIR`` /
    packaged layout auto-detection).  Source roots remain an explicit allowlist.

    @satisfies TW-LLR-133
    """

    command = [
        python_executable,
        "-X",
        "utf8",
        "-u",
        "-m",
        "traceweave_platform",
        "serve",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--data-dir",
        str(data_dir),
        "--studio-dist",
        str(app / "studio" / "dist"),
        "--console-dir",
        str(app / "platform" / "console"),
    ]
    if builtin_dir is not None:
        command += ["--builtin-dir", str(builtin_dir)]
    for allowed_root in allowed_source_roots:
        command += ["--allow-source-root", str(allowed_root)]
    return command


def build_env(app: Path) -> Dict[str, str]:
    env = os.environ.copy()
    platform_dir = str(app / "platform")
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = platform_dir + ((os.pathsep + existing) if existing else "")
    env["PYTHONUTF8"] = "1"
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def loopback_opener() -> urllib.request.OpenerDirector:
    """Do not send loopback traffic through a corporate HTTP proxy."""

    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def service_health(base_url: str, timeout: float = 1.5) -> Optional[Dict[str, Any]]:
    try:
        request = urllib.request.Request(base_url.rstrip("/") + "/api/health", method="GET")
        with loopback_opener().open(request, timeout=timeout) as response:
            if response.status != 200:
                return None
            payload = json.loads(response.read().decode("utf-8"))
        if isinstance(payload, dict) and payload.get("service") == "traceweave-platform":
            return payload
    except (OSError, ValueError, urllib.error.URLError):
        return None
    return None


def choose_port(preferred: int) -> int:
    """Use the preferred loopback port when free; otherwise ask the OS."""

    for candidate in (preferred, 0):
        family = socket.AF_INET
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", candidate))
                return int(probe.getsockname()[1])
            except OSError:
                continue
    raise RuntimeError("无法在本机 127.0.0.1 上分配空闲端口")


class InstanceLock:
    """Prevent two launchers from opening the same data directory concurrently."""

    def __init__(self, data_dir: Path) -> None:
        self.path = data_dir / ".traceweave-instance.lock"
        self.handle: Optional[Any] = None
        self.backend = ""

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.path, "a+b")
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                self.backend = "msvcrt"
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.backend = "fcntl"
        except OSError:
            handle.close()
            return False
        self.handle = handle
        return True

    def release(self) -> None:
        handle = self.handle
        self.handle = None
        if handle is None:
            return
        try:
            handle.seek(0)
            if self.backend == "msvcrt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            elif self.backend == "fcntl":
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            handle.close()


def _write_json_atomic(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _stop_child(proc: subprocess.Popen[Any]) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def print_environment(env: Dict[str, str]) -> None:
    print("TraceWeave 内网试用包 r8 · 本机启动检查", flush=True)
    print(f"  Python : {sys.version.split()[0]}  ({sys.executable})", flush=True)
    print("  默认内容：内置只读自管理项目（prj_builtin_self，可在项目中心只读查看并复制为可写项目）", flush=True)
    print("  默认自检/项目中心只需 Python 标准库，不需要 CMake/Ninja/Clang。", flush=True)
    optional: list[str] = []
    for tool in ("cmake", "ninja", "clang", "clang-20", "clang-cl", "cc", "gcc", "cl"):
        found = shutil.which(tool, path=env.get("PATH"))
        if found:
            optional.append(f"{tool}={found}")
    if optional:
        print("  可选旧 ADM 样例工具（仅在手动导入 legacy ADM 样例时才用到）：" + "；".join(optional), flush=True)
    else:
        print("  未发现 CMake/Ninja/C 编译器：不影响默认自管理项目与默认自检；仅旧 ADM 样例手动导入不可用。", flush=True)
    print("", flush=True)


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="启动 TraceWeave 本机离线试用服务")
    parser.add_argument("--host", default="127.0.0.1", help=argparse.SUPPRESS)
    parser.add_argument("--port", type=int, default=4320, help="首选本机端口（默认 4320；被占用时自动换空闲端口）")
    parser.add_argument("--data-dir", default=None, help="数据目录（默认是解压目录下的 data）")
    parser.add_argument(
        "--allow-source-root", action="append", default=[], metavar="DIR",
        help="增加允许 sourcePath 导入的本地源码根目录（可重复；也读取 pilot.config.json）",
    )
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器（自动化/排障用）")
    parser.add_argument("--ready-file", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--stop-file", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--quiet", action="store_true", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    """Launch the loopback trial service with the bundled read-only baseline.

    Default data lives under ``<extracted root>/data``.  Only ``127.0.0.1`` is
    accepted; the preferred port falls back to an OS-assigned free port.  One
    instance per data directory is enforced by :class:`InstanceLock`.  The
    bundled ``builtin/self_project`` (when present) is passed as
    ``--builtin-dir`` unless ``TRACEWEAVE_BUILTIN_DIR`` explicitly selects
    another baseline directory.  ``--ready-file`` / ``--stop-file`` exist only
    for the packaged selfcheck lifecycle.

    @satisfies TW-LLR-133
    """

    args = parse_args(argv)
    if os.environ.get("TRACEWEAVE_NO_BROWSER") == "1":
        args.no_browser = True
    if sys.version_info < (3, 10):
        print("错误：需要 Python 3.10 或更新版本；当前为 " + sys.version.split()[0], flush=True)
        return 2
    if not (0 <= args.port <= 65535):
        print("错误：--port 必须在 0–65535 之间", flush=True)
        return 2
    if args.host not in ("127.0.0.1", "localhost"):
        print("错误：试用包只允许监听本机回环地址；不提供联网共享模式。", flush=True)
        return 2

    root = bundle_root()
    app = app_root()
    data_dir = Path(args.data_dir).expanduser().resolve() if args.data_dir else (root / "data").resolve()
    try:
        allowed_source_roots, source_root_warnings = resolve_source_roots(
            root, cli_roots=tuple(args.allow_source_root)
        )
    except SourceRootConfigError as exc:
        print(f"错误：{exc}", flush=True)
        return 2
    ready_file = Path(args.ready_file).expanduser().resolve() if args.ready_file else None
    stop_file = Path(args.stop_file).expanduser().resolve() if args.stop_file else None
    env = build_env(app)

    for required in (app / "platform" / "traceweave_platform", app / "studio" / "dist" / "index.html", app / "platform" / "console" / "app.js"):
        if not required.exists():
            print(f"错误：试用包不完整，缺少 {required}；请重新完整解压压缩包，不要只复制启动脚本。", flush=True)
            return 2
    builtin_dir = packaged_builtin_dir(root)
    external_builtin = bool(os.environ.get("TRACEWEAVE_BUILTIN_DIR", "").strip())
    if builtin_dir is None and not external_builtin:
        print(
            "警告：包内缺少内置自管理基线 builtin/self_project（未找到 manifest.json）；"
            "服务仍可启动，但默认只读项目不可用。请重新完整解压 r8 包。",
            flush=True,
        )

    lock = InstanceLock(data_dir)
    instance_file = data_dir / ".traceweave-instance.json"
    if not lock.acquire():
        previous_url = ""
        try:
            previous = json.loads(instance_file.read_text(encoding="utf-8"))
            previous_url = str(previous.get("url", ""))
        except (OSError, ValueError):
            pass
        if previous_url and service_health(previous_url):
            print(f"检测到同一数据目录的实例已在运行：{previous_url}", flush=True)
            print("已直接打开现有页面；请勿重复启动。关闭原窗口或按 Ctrl+C 即可停止。", flush=True)
            if not args.no_browser:
                webbrowser.open(previous_url)
            return 0
        print("错误：同一数据目录正被另一个启动中的实例占用，请稍候重试。", flush=True)
        print(f"数据目录：{data_dir}", flush=True)
        return 1

    proc: Optional[subprocess.Popen[Any]] = None
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        port = choose_port(args.port)
        base_url = f"http://127.0.0.1:{port}"
        command = build_serve_command(
            python_executable=sys.executable,
            port=port,
            data_dir=data_dir,
            app=app,
            allowed_source_roots=allowed_source_roots,
            builtin_dir=None if external_builtin else builtin_dir,
        )
        if not args.quiet:
            print_environment(env)
            for warning in source_root_warnings:
                print(f"  警告：{warning}", flush=True)
            print("本地源码路径白名单（sourcePath 已启用）：", flush=True)
            for allowed_root in allowed_source_roots:
                print(f"  · {allowed_root}", flush=True)
            print(f"数据目录：{data_dir}", flush=True)
            if builtin_dir is not None and not external_builtin:
                print(f"内置只读自管理基线：{builtin_dir}", flush=True)
            elif external_builtin:
                print("内置自管理基线：使用 TRACEWEAVE_BUILTIN_DIR 指定的目录", flush=True)
            print("正在启动本机只读审阅服务…", flush=True)
        proc = subprocess.Popen(command, cwd=str(app), env=env)

        deadline = time.monotonic() + 30.0
        health: Optional[Dict[str, Any]] = None
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                print(f"错误：本机服务提前退出（退出码 {proc.returncode}）。请查看上方错误信息，或运行 SelfCheck.cmd。", flush=True)
                return 1
            if stop_file is not None and stop_file.exists():
                break
            health = service_health(base_url)
            if health is not None:
                break
            time.sleep(0.15)
        if stop_file is not None and stop_file.exists():
            return 0
        if health is None:
            print("错误：本机服务在 30 秒内没有就绪；没有打开浏览器。请运行 SelfCheck.cmd 或查看上方日志。", flush=True)
            return 1

        info = {
            "url": base_url + "/",
            "healthUrl": base_url + "/api/health",
            "pid": proc.pid,
            "launcherPid": os.getpid(),
            "dataDir": str(data_dir),
            "version": health.get("version"),
        }
        _write_json_atomic(instance_file, info)
        if ready_file is not None:
            _write_json_atomic(ready_file, info)
        print("", flush=True)
        print(f"TraceWeave {health.get('version', '')} 已就绪：{base_url}/", flush=True)
        print("  · 浏览器若没有自动打开，请把上面的地址复制到浏览器地址栏。", flush=True)
        print("  · 这是本机单人试用：数据只保存在上方数据目录；不要把服务开放到内网。", flush=True)
        print("  · 停止：在本窗口按 Ctrl+C，或直接关闭这个窗口。", flush=True)
        print("", flush=True)
        if not args.no_browser and not args.quiet:
            try:
                webbrowser.open(base_url + "/")
            except Exception as exc:  # browser launch is best-effort; URL stays visible
                print(f"未能自动打开浏览器（{type(exc).__name__}）；请手动打开上面的地址。", flush=True)

        while proc.poll() is None:
            if stop_file is not None and stop_file.exists():
                if not args.quiet:
                    print("收到自检停止请求，正在关闭本机服务…", flush=True)
                break
            time.sleep(0.25)
        if proc.poll() is None:
            _stop_child(proc)
        return 0
    except KeyboardInterrupt:
        print("\n正在停止本机服务…", flush=True)
        if proc is not None:
            _stop_child(proc)
        return 0
    finally:
        if proc is not None and proc.poll() is None:
            _stop_child(proc)
        try:
            if instance_file.exists() and json.loads(instance_file.read_text(encoding="utf-8")).get("launcherPid") == os.getpid():
                instance_file.unlink()
        except (OSError, ValueError):
            pass
        lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
