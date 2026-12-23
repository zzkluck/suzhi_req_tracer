"""Command line entry point: ``python -m traceweave_platform serve``."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path
from typing import Optional, Sequence

from . import __version__
from .config import Limits, PlatformConfig
from .errors import PlatformError
from .server import create_server
from .service import PlatformService


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser with loopback defaults (127.0.0.1:4320) and limit flags.

    @satisfies TW-LLR-107
    """

    parser = argparse.ArgumentParser(
        prog="traceweave-platform",
        description="TraceWeave Platform Phase 1 — local single-node traceability service",
    )
    parser.add_argument("--version", action="version", version=f"traceweave-platform {__version__}")
    sub = parser.add_subparsers(dest="command")
    serve = sub.add_parser("serve", help="启动本地平台 HTTP 服务")
    serve.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1；仅本机使用，无认证）")
    serve.add_argument("--port", type=int, default=4320, help="监听端口（0 表示随机临时端口）")
    serve.add_argument("--data-dir", default=".local/platform-data", help="运行数据目录（默认 .local/platform-data）")
    serve.add_argument("--studio-dist", default="studio/dist", help="旗舰 studio 构建产物目录（默认 studio/dist）")
    serve.add_argument("--console-dir", default=None, help="项目中心静态目录（默认 platform/console）")
    serve.add_argument(
        "--builtin-dir",
        default=None,
        help="内置只读自管理基线资产目录（默认自动探测；也可用环境变量 TRACEWEAVE_BUILTIN_DIR）",
    )
    serve.add_argument(
        "--allow-source-root",
        action="append",
        default=[],
        metavar="DIR",
        help="允许服务端 sourcePath 导入的根目录，可重复；未提供则禁用 sourcePath 模式",
    )
    serve.add_argument("--workers", type=int, default=None, help="后台作业线程数（默认 2，可用 TRACEWEAVE_WORKERS 覆盖）")
    serve.add_argument("--max-body-bytes", type=int, default=None, help="JSON 请求体上限（默认 32 MiB）")
    serve.add_argument("--max-upload-bytes", type=int, default=None, help="base64 解码后的归档上限（默认 32 MiB）")
    serve.add_argument("--max-extracted-bytes", type=int, default=None, help="归档解压后总大小上限（默认 256 MiB）")
    serve.add_argument("--max-archive-files", type=int, default=None, help="归档成员数上限（默认 5000）")
    serve.add_argument("--log-level", default="INFO", help="日志级别（默认 INFO）")
    return parser


def _limits_from_args(args: argparse.Namespace) -> Limits:
    limits = Limits().with_env()
    overrides = {
        "max_body_bytes": args.max_body_bytes,
        "max_upload_bytes": args.max_upload_bytes,
        "max_extracted_bytes": args.max_extracted_bytes,
        "max_archive_files": args.max_archive_files,
    }
    values = {}
    for key, value in overrides.items():
        if value is not None:
            if value <= 0:
                raise ValueError(f"--{key.replace('_', '-')} 必须大于 0")
            values[key] = value
    if values:
        from dataclasses import replace

        limits = replace(limits, **values)
    return limits


def _console_default() -> Path:
    return Path(__file__).resolve().parent.parent / "console"


def _run_serve(args: argparse.Namespace) -> int:
    """Validate startup options, serve on the actual bound port, and close cleanly.

    Prints the real port after binding (including ``--port 0``), warns for
    non-loopback hosts, and closes the service on Ctrl-C.

    @satisfies TW-LLR-107
    @satisfies TW-LLR-123
    """

    if args.port < 0 or args.port > 65535:
        print("错误：--port 必须在 0–65535 之间", file=sys.stderr)
        return 2
    limits = _limits_from_args(args)
    roots = [Path(p).expanduser().resolve() for p in (args.allow_source_root or [])]
    for root in roots:
        if not root.is_dir():
            print(f"错误：--allow-source-root 不是已存在的目录：{root}", file=sys.stderr)
            return 2
    console_dir = Path(args.console_dir).expanduser().resolve() if args.console_dir else _console_default()
    builtin_dir_arg = None
    if args.builtin_dir:
        builtin_dir_arg = Path(args.builtin_dir).expanduser()
    elif not os.environ.get("TRACEWEAVE_BUILTIN_DIR", "").strip():
        # Developer checkout convenience: `serve` from the repository root picks
        # up the generated builtin baseline.  Directly constructed services in
        # tests keep explicit control (no implicit cwd lookup).
        candidate = Path.cwd() / "builtin" / "self_project"
        if (candidate / "manifest.json").is_file():
            builtin_dir_arg = candidate
    if args.workers is not None:
        workers = args.workers
    else:
        raw_workers = os.environ.get("TRACEWEAVE_WORKERS", "").strip()
        workers = int(raw_workers) if raw_workers else 2
    config = PlatformConfig(
        data_dir=Path(args.data_dir).expanduser(),
        studio_dist=Path(args.studio_dist).expanduser(),
        console_dir=console_dir,
        builtin_dir=builtin_dir_arg,
        allow_source_roots=tuple(roots),
        workers=workers,
        limits=limits,
    )
    if config.workers <= 0:
        print("错误：--workers 必须大于 0", file=sys.stderr)
        return 2
    service = PlatformService(config)
    try:
        try:
            server = create_server(service, host=args.host, port=args.port)
        except OSError as exc:
            print(f"错误：无法绑定 {args.host}:{args.port}：{exc.strerror or exc}", file=sys.stderr)
            return 1
        bound_host, bound_port = server.server_address[0], server.server_address[1]
        print(f"TraceWeave Platform {__version__} 已启动：http://{bound_host}:{bound_port}/", flush=True)
        print(f"数据目录：{service.data_dir}", flush=True)
        print(f"项目中心：http://{bound_host}:{bound_port}/  （static: {console_dir}）", flush=True)
        print(f"旗舰视图：/studio/{{projectId}}/index.html  （studio dist: {config.studio_dist}）", flush=True)
        if roots:
            print("sourcePath 白名单：" + ", ".join(str(r) for r in roots), flush=True)
        else:
            print("sourcePath 模式未启用（未提供 --allow-source-root）；仅支持 archiveBase64 上传", flush=True)
        if args.host not in ("127.0.0.1", "localhost", "::1"):
            print("警告：正在非回环地址监听；Phase 1 没有认证/TLS，请勿暴露到不受信任的网络", file=sys.stderr, flush=True)
        try:
            server.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            print("\n正在关闭…", flush=True)
        finally:
            server.server_close()
    finally:
        service.close()
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point mapping ``serve`` errors to stable exit codes.

    @satisfies TW-LLR-107
    """

    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 2
    if args.command == "serve":
        logging.basicConfig(
            level=getattr(logging, str(args.log_level).upper(), logging.INFO),
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
        try:
            return _run_serve(args)
        except ValueError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 2
        except PlatformError as exc:
            print(f"错误：{exc.message}", file=sys.stderr)
            return 1
    parser.print_help()
    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
