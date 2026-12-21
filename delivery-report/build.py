#!/usr/bin/env python3
"""Build the self-contained SSY TraceWeave delivery review report.

Usage (from repository root):
    <python-with-Pillow> delivery-report/build.py

Only writes inside delivery-report/ and delivery-report.html. Reads every fact
fresh from the workspace's final artifacts and records them in build-manifest.json.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import subprocess
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "delivery-report"
ASSETS = SRC / "assets"
OUT = ROOT / "delivery-report.html"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def rel(path: Path) -> str:
    return str(path.relative_to(ROOT))


def optimise_image(src: Path, name: str, quality: int, max_width: int | None = None) -> dict:
    """Encode a review screenshot as a compact WebP for embedding only."""
    with Image.open(src) as im:
        im.load()
        original_size = im.size
        if im.mode in ("RGBA", "LA", "P"):
            background = Image.new("RGB", im.size, (255, 255, 255))
            rgba = im.convert("RGBA")
            background.paste(rgba, mask=rgba.split()[-1])
            im = background
        else:
            im = im.convert("RGB")
        if max_width and im.width > max_width:
            ratio = max_width / im.width
            im = im.resize((max_width, round(im.height * ratio)), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        im.save(buffer, format="WEBP", quality=quality, method=6)
        data = buffer.getvalue()
        target = ASSETS / f"{name}.webp"
        target.write_bytes(data)
    return {
        "key": name,
        "source": rel(src),
        "source_sha256": sha256_file(src),
        "embedded_bytes": len(data),
        "source_dimensions": list(original_size),
        "sha256": hashlib.sha256(data).hexdigest(),
        "data_uri": "data:image/webp;base64," + base64.b64encode(data).decode("ascii"),
    }


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    css = (SRC / "report.css").read_text(encoding="utf-8")
    js = (SRC / "report.js").read_text(encoding="utf-8")
    html = (SRC / "template.html").read_text(encoding="utf-8")

    images = [
        optimise_image(ROOT / "docs/screenshots/premium-overview.png", "overview", 88),
        optimise_image(ROOT / "docs/screenshots/premium-studio.png", "studio", 90),
        optimise_image(ROOT / "docs/screenshots/premium-graph.png", "graph", 88),
        optimise_image(ROOT / "docs/screenshots/premium-assurance.png", "assurance", 89),
        optimise_image(ROOT / "vscode-extension/screenshots/requirement-SSY-LLR-001.png", "vscode", 88, max_width=1800),
    ]
    for item in images:
        html = html.replace("{{IMG_" + item["key"].upper() + "}}", item["data_uri"])
    html = html.replace("{{CSS}}", css).replace("{{JS}}", js)

    leftover = re.findall(r"\{\{[A-Z0-9_]+\}\}", html)
    if leftover:
        raise SystemExit(f"Unresolved template placeholders: {sorted(set(leftover))}")

    OUT.write_text(html, encoding="utf-8")

    # ---- assemble independently measured facts for the manifest -----------------
    model_path = ROOT / "engine/build/demo/trace-model.json"
    model = json.loads(model_path.read_text(encoding="utf-8"))
    gtest_path = ROOT / "engine/build/gtest-demo/trace-model.json"
    gtest = json.loads(gtest_path.read_text(encoding="utf-8"))
    qa = json.loads((ROOT / "studio/qa-artifacts/qa-report.json").read_text(encoding="utf-8"))
    redteam = ROOT / "docs/verification/evidence-redteam-report.md"
    vsix = ROOT / "vscode-extension/dist/ssy-traceweave-shell-0.1.0.vsix"
    qual_readme = ROOT / "docs/qualification/README.md"
    qual_selfcheck = None
    try:
        p = subprocess.run(
            [sys.executable, str(ROOT / "docs/qualification/scripts/check_qualification_package.py")],
            cwd=ROOT, text=True, capture_output=True, timeout=30, check=False,
        )
        qual_selfcheck = {"exit_code": p.returncode, "tail": [l for l in p.stdout.strip().splitlines() if l.strip()][-4:]}
    except Exception as exc:  # pragma: no cover - diagnostic only
        qual_selfcheck = {"error": str(exc)}

    facts = {
        "built_at_local": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        "report_html": {"path": str(OUT), "bytes": OUT.stat().st_size, "sha256": sha256_file(OUT)},
        "report_version": "1.0",
        "model": {
            "path": rel(model_path), "sha256": sha256_file(model_path), "bytes": model_path.stat().st_size,
            "generatedAt": model.get("generatedAt"), "demo": model.get("demo"), "stats": model.get("stats"),
        },
        "redteam_report": {"path": rel(redteam), "sha256": sha256_file(redteam), "bytes": redteam.stat().st_size,
                           "lines": len(redteam.read_text(encoding="utf-8").splitlines())},
        "vsix": {"path": rel(vsix), "sha256": sha256_file(vsix), "bytes": vsix.stat().st_size},
        "gtest_model": {"path": rel(gtest_path), "sha256": sha256_file(gtest_path), "stats": gtest.get("stats")},
        "studio_qa": {k: qa.get(k) for k in ("generatedAt", "total", "passed", "failed", "consoleErrors", "httpRequests")},
        "qualification": {"readme_sha256": sha256_file(qual_readme), "selfcheck": qual_selfcheck},
        "images": [{k: v for k, v in item.items() if k != "data_uri"} for item in images],
    }
    manifest = SRC / "build-manifest.json"
    manifest.write_text(json.dumps(facts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Built {OUT} ({OUT.stat().st_size:,} bytes) sha256={facts['report_html']['sha256']}")
    for item in facts["images"]:
        print(f"  embedded {item['key']}: {item['embedded_bytes']:,} bytes from {item['source']}")
    print(f"  manifest: {manifest}")
    if qual_selfcheck:
        print("  qualification self-check:", qual_selfcheck.get("exit_code"), qual_selfcheck.get("tail", qual_selfcheck))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
