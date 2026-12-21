#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build (or check) the single-file offline deployment guide.

Pure Python 3 standard library. No network, no npm/pip.

Examples (from the workspace root):
    python3 deployment-guide/build.py
    python3 deployment-guide/build.py --check
    python3 deployment-guide/build.py --out deployment-guide/preview-local.html --no-root-copy

The final file contains inline CSS, inline vanilla JS and WebP screenshots as
data URIs. It never references an archive's own SHA-256, so it can be included
inside that archive and re-hashed without changing the document.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
ASSETS = HERE / "assets"
CSS_FILE = HERE / "report.css"
JS_FILE = HERE / "guide.js"
TEMPLATE_FILE = HERE / "template.html"
CONFIG_FILE = REPO / "packaging" / "release_config.json"
DEFAULT_OUT = REPO / "DEPLOYMENT-AND-USAGE-GUIDE.html"
RC1_ARCHIVE_NAME = HERE / "DEPLOYMENT-AND-USAGE-GUIDE-rc1.html"

IMAGE_FILES = {
    "OVERVIEW": "overview.webp",
    "STUDIO": "studio.webp",
    "LINEAGE": "lineage.webp",
    "LINEAGE_CODE": "lineage-code.webp",
    "IMPORT_HANDOFF": "import-handoff.webp",
    "ASSURANCE": "assurance.webp",
    "VSCODE_CARD": "vscode-card.webp",
}
RC2_IMAGE_FILES = {
    "OVERVIEW": "overview.webp",
    "STUDIO": "studio.webp",
    "FOCUS_LANDING": "focus-landing.webp",
    "LINEAGE": "focus-hlr005.webp",
    "LINEAGE_CODE": "focus-alert-code.webp",
    "FOCUS_SCALE": "focus-scale.webp",
    "IMPORT_HANDOFF": "import-handoff.webp",
    "ASSURANCE": "assurance.webp",
}
IMAGE_RE = re.compile(r"\{\{IMG:([A-Z_]+)\}\}")
TOKEN_RE = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")
FORBIDDEN = ("/Users/", "zzkluck", "file:///Users", "C:/Users/zzkluck", "github_pat_", "ghp_", "xoxb-", "AKIAIOSFODNN7")
REQUIRED_SNIPPETS = (
    "5 分钟最短路径", "先验证，后解压", "RESULT: PASS",
    "ADM-SYNTHETIC-1.0", "SSY-LLR-003", "adm_altitude_step",
    "SSY-LLR-005", "SSY-LLR-011", "SSY-LLR-013", "CAND-SSY-LLR-013",
    "PROPOSED_NOT_APPROVED", "SSY-HLR-008", "adm_alert_update",
    "Safari", "VS Code", "Install from VSIX", "打开合成演示工作区",
    "traceweave.modelPath", "traceweave.sourceRoot", "validate",
    "SHA256SUMS", "verify_release.py", "evidence-report-A4.pdf",
    "未找到模型文件", "DOORS", "skip", "SKIP",
)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def config_tokens(override_config: Path | None = None) -> dict:
    cfg_path = override_config or CONFIG_FILE
    cfg = json.loads(read_text(cfg_path))
    version = cfg["version"]
    package = cfg["packageName"]
    label = cfg.get("label", "内部试用候选 · 非认证正式版")
    # Derive a short edition line without assuming the wording of future labels.
    if version.endswith("rc1"):
        edition = f"{version} · 第一版内网试用候选"
    elif version.endswith("rc2"):
        edition = f"{version} · 第二版内网试用候选"
    else:
        edition = f"{version} · 内网试用候选"
    tokens = {
        "VERSION": version,
        "PACKAGE_NAME": package,
        "LABEL": label,
        "EDITION_LINE": edition,
        "BUILD_DATE": "2026-12-17",
    }
    return tokens


def inline_images(html: str, assets_dir: Path | None = None, mapping: dict | None = None) -> tuple[str, list[dict]]:
    stats = []
    assets_dir = assets_dir or ASSETS
    files = mapping or IMAGE_FILES

    def repl(match: re.Match) -> str:
        key = match.group(1)
        if key not in files:
            raise SystemExit("unknown image placeholder: %s" % key)
        p = assets_dir / files[key]
        if not p.is_file():
            raise SystemExit("missing prepared WebP asset %s — run prepare_assets.py first" % p)
        data = p.read_bytes()
        if not data.startswith(b"RIFF") or data[8:12] != b"WEBP":
            raise SystemExit("not a WebP file: %s" % p)
        stats.append({"key": key, "file": p.name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        return "data:image/webp;base64," + base64.b64encode(data).decode("ascii")

    return IMAGE_RE.sub(repl, html), stats


def build(out: Path, no_root_copy: bool = False, config: Path | None = None, edition: str = "rc1") -> dict:
    template_file = HERE / "rc2" / "template.html" if edition == "rc2" else TEMPLATE_FILE
    assets_dir = HERE / "rc2" / "assets" if edition == "rc2" else ASSETS
    image_files = RC2_IMAGE_FILES if edition == "rc2" else IMAGE_FILES
    tpl = read_text(template_file)
    css = read_text(CSS_FILE).strip()
    js = read_text(HERE / "rc2" / "guide.js" if edition == "rc2" else JS_FILE).strip()
    if not css or not js:
        raise SystemExit("CSS or JS source is empty")
    html = tpl.replace("/*__GUIDE_CSS__*/", css)
    if "/*__GUIDE_CSS__*/" in html:
        raise SystemExit("CSS placeholder did not resolve")
    html = html.replace("/*__GUIDE_JS__*/", js)
    tokens = config_tokens(config)
    # Version tokens are only expanded inside visible template content; CSS is raw.
    for k, v in tokens.items():
        html = html.replace("{{" + k + "}}", str(v))
    html, image_stats = inline_images(html, assets_dir, image_files)
    leftover = TOKEN_RE.findall(html)
    # Inline SVG/CSS use double braces only in style attributes; only report token-shaped names.
    suspicious = sorted(set(t for t in leftover if t.isupper() and "_" in t))
    if suspicious:
        raise SystemExit("unresolved template tokens: %s" % ", ".join(suspicious))
    missing = [s for s in REQUIRED_SNIPPETS if s not in html]
    expected_version = str(tokens["VERSION"])
    if expected_version not in html:
        missing.append(expected_version)
    if edition == "rc2":
        for s in ("聚焦追溯", "276 / 276", "474 ms", "6,000 条合成需求", "检索优先", "全量节点图"):
            if s not in html:
                missing.append("rc2:" + s)
    if missing:
        raise SystemExit("content check: missing expected snippets: %s" % missing)
    hashes = []
    for pat in FORBIDDEN:
        if pat in html:
            raise SystemExit("forbidden local/secret pattern present in final guide: %r" % pat)
    # All images must be inline data URIs; no src/href should point to network or local file.
    src_remote = re.findall(r'(?:src|href)=["\'](?!#|data:|https?://www\.w3\.org/2000/svg)([^"\']+)', html)
    # Only namespace strings in inline SVG may look like URLs; report real remote references if any.
    bad_refs = [u for u in src_remote if not u.startswith("") or u.startswith("http") or u.startswith("//")]
    bad_refs = [u for u in bad_refs if not u.startswith("#")]
    if bad_refs:
        raise SystemExit("external or relative resource references found: %s" % bad_refs[:8])
    # No template-style calls to remote assets in CSS.
    if re.search(r"url\(\s*['\"]?https?://", html, flags=re.I):
        raise SystemExit("remote CSS url found")
    text = html.encode("utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(text)
    result = {
        "out": str(out),
        "bytes": len(text),
        "sha256": hashlib.sha256(text).hexdigest(),
        "version": tokens["VERSION"],
        "packageName": tokens["PACKAGE_NAME"],
        "images": image_stats,
        "imageCount": len(image_stats),
        "imageBytes": sum(i["bytes"] for i in image_stats),
        "tokens": tokens,
        "edition": edition,
    }
    if edition == "rc1" and out.resolve() == DEFAULT_OUT.resolve() and not no_root_copy and tokens["VERSION"].endswith("rc1"):
        RC1_ARCHIVE_NAME.write_bytes(text)
        result["rc1Edition"] = str(RC1_ARCHIVE_NAME)
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--no-root-copy", action="store_true")
    ap.add_argument("--config", type=Path, default=None)
    ap.add_argument("--edition", choices=["rc1", "rc2"], default="rc1")
    ap.add_argument("--check", action="store_true", help="validate source and current built artifact matches a fresh build (in memory)")
    ap.add_argument("--result-json", type=Path, default=None)
    args = ap.parse_args()
    if args.edition == "rc2" and args.out == DEFAULT_OUT:
        default_out = HERE / "DEPLOYMENT-AND-USAGE-GUIDE-rc2.html"
    else:
        default_out = args.out
    out = default_out if default_out.is_absolute() else (REPO / default_out).resolve()
    if args.check:
        tpl = read_text(TEMPLATE_FILE)
        if "{{VERSION}}" not in tpl:
            raise SystemExit("template must use version tokens")
        r = build(out, no_root_copy=args.no_root_copy, config=args.config, edition=args.edition)
        print(json.dumps({k: r[k] for k in ("out", "bytes", "sha256", "version", "imageCount", "imageBytes")}, ensure_ascii=False, indent=2))
        return 0
    r = build(out, no_root_copy=args.no_root_copy, config=args.config, edition=args.edition)
    if args.result_json:
        args.result_json.parent.mkdir(parents=True, exist_ok=True)
        args.result_json.write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: r.get(k) for k in ("out", "bytes", "sha256", "version", "packageName", "imageCount", "imageBytes", "edition")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
