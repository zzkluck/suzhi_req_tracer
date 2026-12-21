#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Downscale and convert the final screenshots to compact offline WebP assets.

Authoring-time only (needs Pillow). Run with any Python 3 + Pillow from repo root:
    python3 deployment-guide/prepare_assets.py
The built guide embeds the resulting WebP files as data URIs; the offline HTML
itself has no dependency on Pillow, Node or any external file.
"""
from __future__ import annotations
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
ASSETS = ROOT / "assets"
SOURCES = {
    "overview": ("docs/screenshots/premium-overview.png", 1600, 84),
    "studio": ("docs/screenshots/premium-studio.png", 1600, 84),
    "lineage": ("docs/screenshots/premium-lineage-llr.png", 1600, 84),
    "lineage-code": ("docs/screenshots/premium-lineage-code.png", 1600, 84),
    "import-handoff": ("docs/screenshots/premium-import-doors-handoff.png", 1600, 84),
    "assurance": ("docs/screenshots/premium-assurance.png", 1600, 84),
    "vscode-card": ("vscode-extension/screenshots/requirement-SSY-LLR-001.png", 1600, 86),
}
RC2_SOURCES = {
    "overview": ("docs/screenshots/premium-overview.png", 1600, 84),
    "studio": ("docs/screenshots/premium-studio.png", 1600, 84),
    "focus-landing": ("docs/screenshots/premium-focus-search.png", 1600, 84),
    "focus-hlr005": ("docs/screenshots/premium-focus-evidence.png", 1600, 84),
    "focus-alert-code": ("docs/screenshots/premium-focus-code.png", 1600, 84),
    "focus-scale": ("docs/screenshots/premium-focus-scale-6000.png", 1600, 84),
    "import-handoff": ("docs/screenshots/premium-import-doors-handoff.png", 1600, 84),
    "assurance": ("docs/screenshots/premium-assurance.png", 1600, 84),
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quality", type=int, default=None, help="override per-image quality")
    ap.add_argument("--edition", choices=["rc1", "rc2"], default="rc1")
    args = ap.parse_args()
    try:
        from PIL import Image
    except Exception as exc:  # noqa: BLE001
        raise SystemExit("Pillow is required to prepare assets: %s" % exc)
    out_dir = ROOT / "rc2" / "assets" if args.edition == "rc2" else ASSETS
    out_dir.mkdir(parents=True, exist_ok=True)
    sources = RC2_SOURCES if args.edition == "rc2" else SOURCES
    total = 0
    for name, (rel, width, quality) in sources.items():
        src = REPO / rel
        if not src.is_file():
            raise SystemExit("missing source screenshot: %s" % rel)
        im = Image.open(src).convert("RGB")
        if im.width > width:
            h = round(im.height * width / im.width)
            im = im.resize((width, h), Image.Resampling.LANCZOS)
        out = out_dir / (name + ".webp")
        im.save(out, "WEBP", quality=args.quality or quality, method=6)
        total += out.stat().st_size
        print("%-16s %5dx%-5d %7d B  <- %s" % (out.name, im.width, im.height, out.stat().st_size, rel))
    print("total WebP: %.1f KiB" % (total / 1024.0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
