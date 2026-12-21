#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Finalize the frozen rc1 staging directory with the HTML guide WITHOUT re-reading source artifacts.

Why this exists: after rc1's staging/archives were built, the workspace flagship (studio/dist)
moved on to rc2 development. rc1 is frozen and must keep its original flagship build
(257101...) + old models/VSIX. This script therefore never copies from source again for
existing files; it only refreshes release-authored docs/tools from packaging/ templates and
adds the root DEPLOYMENT-AND-USAGE-GUIDE.html, then rewrites MANIFEST/SHA256SUMS/archives.

Safety: asserts all pinned key artifacts inside the existing staging still match rc1's
expected hashes before and after; refuses if staging is missing or changed.
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_release as br  # noqa: E402

REPO = HERE.parent
RELEASE = REPO / "release"


def main() -> int:
    started = time.time()
    cfg = br.load_config(HERE / "release_config.json")
    pkg = cfg["packageName"]
    if pkg != "ssy-traceweave-0.1.0-rc1":
        raise SystemExit("this frozen-staging finalizer is only for rc1 (config says %s)" % pkg)
    stage = RELEASE / pkg
    stage_manifest_path = stage / "MANIFEST.json"
    if not stage_manifest_path.is_file():
        raise SystemExit("frozen staging missing: %s" % stage)
    old_manifest = json.loads(stage_manifest_path.read_text(encoding="utf-8"))
    if old_manifest.get("name") != pkg or len(old_manifest.get("files", [])) < 100:
        raise SystemExit("unexpected staging MANIFEST identity/content")

    # 1) staging must still be the old rc1 flagship snapshot, never the newer rc2 source build
    for rel, expected in cfg["expectedSourceHashes"].items():
        p = stage / rel
        if not p.is_file():
            raise SystemExit("pinned rc1 artifact missing from frozen staging: %s" % rel)
        actual = br.sha256_file(p)
        if actual != expected:
            raise SystemExit("FROZEN STAGING VIOLATION: %s is %s, expected rc1 %s" % (rel, actual, expected))
    src_now = REPO / "studio/dist/index.html"
    if src_now.is_file():
        cur = br.sha256_file(src_now)
        print("[finalize] note: current workspace studio/dist/index.html sha=%s (may be rc2/newer; NOT copied into frozen rc1)" % cur[:16])
    guide_rel = cfg.get("guideSource", "DEPLOYMENT-AND-USAGE-GUIDE.html")
    guide_src = REPO / guide_rel
    if not guide_src.is_file():
        raise SystemExit("root guide missing: %s" % guide_rel)
    guide_raw = guide_src.read_bytes()
    guide_src_sha = br.hashlib.sha256(guide_raw).hexdigest()
    build_dt = datetime.now(timezone.utc).replace(microsecond=0)
    snapshot_date = old_manifest.get("snapshotDate", "2026-12-17")
    sanitized_files = list(old_manifest.get("sanitization", {}).get("files", []))

    # 2) rebuild metadata map from the frozen manifest
    meta = {}
    for f in old_manifest["files"]:
        meta[f["path"]] = {"origin": f.get("origin", "copied"), "source": f.get("source"),
                           "sanitized": bool(f.get("sanitized", False)), "sanitizedReplacements": 0}

    # 2b) refresh selected working documents that were updated for rc1 after the initial staging
    #     (docs/qualification/**, docs/proposal/** and root README -> docs/repository-overview.md).
    #     Never any asset; never adds a file that was not already part of the rc1 staging (so rc2-only
    #     design docs cannot leak into rc1).
    for aux_dir in ("docs/qualification", "docs/proposal"):
        errors = []
        aux_files = {}
        for abs_src, rel_inside in br.collect_source_files(REPO, {"source": aux_dir}, cfg, errors):
            drel = aux_dir + "/" + rel_inside
            if drel not in meta:
                continue  # only refresh files that were in the frozen rc1 staging
            raw = abs_src.read_bytes()
            n = 0
            if br.is_text_path(drel, cfg):
                try:
                    txt, n = br.sanitize_text(raw.decode("utf-8"), cfg)
                    if aux_dir == "docs/proposal":
                        # Proposal/architecture docs were updated by their owner while an earlier
                        # provisional archive (49ed…/1692…, builtAt 08:12:38Z) was on disk. A package
                        # cannot embed its own final archive hash, so in the release copy only these
                        # provisional archive metadata values are replaced by a pointer to LATEST.
                        txt = re.sub(r"builtAtUtc 2026-12-17T08:12:38Z", "builtAtUtc 以 release/LATEST.json 为准", txt)
                        txt = re.sub(r"48,513,727 B", "最终字节数见 release/LATEST.json", txt)
                        txt = re.sub(r"48,088,250 B", "最终字节数见 release/LATEST.json", txt)
                        txt = re.sub(r"49ed5390(?:[0-9a-f]{56}|…[0-9a-f]+)?", "见 release/LATEST.json（最终 SHA-256）", txt)
                        txt = re.sub(r"1692aa13(?:[0-9a-f]{56}|…[0-9a-f]+)?", "见 release/LATEST.json（最终 SHA-256）", txt)
                    raw = txt.encode("utf-8")
                except UnicodeDecodeError:
                    pass
            br.write_bytes(stage / drel, raw, br.normalize_mode(drel, cfg))
            meta[drel] = {"origin": "copied", "source": br.posix_rel(abs_src, REPO), "sanitized": n > 0, "sanitizedReplacements": n}
            aux_files[drel] = n
        if errors:
            raise SystemExit("aux refresh errors in %s: %r" % (aux_dir, errors))
        print("[finalize] refreshed %s from source: %d existing staging files" % (aux_dir, len(aux_files)))

    readme_src = REPO / "README.md"
    rtext = readme_src.read_text(encoding="utf-8")
    # The updated workspace README quotes the earlier provisional archive hash/size/builtAt.
    # A package cannot embed its own archive hash (self-reference), so in the release copy only
    # these provisional archive metadata strings are replaced by a pointer to release/LATEST.json.
    replaced_readme = rtext
    # 1) archive/guide metadata in the "内网试用首选归档" paragraph (generic: whatever provisional
    #    hashes/sizes/builtAt the workspace README currently quotes, a package cannot embed its own
    #    archive hash nor a build-time guide hash). Replace the whole parenthetical with a pointer.
    out_lines = []
    meta_re = re.compile(r"（[0-9][0-9,]* B，SHA-256.*?）。\*\*rc1 自检：")
    built_re = re.compile(r"（`builtAtUtc [0-9T:\-Z]+`，定稿后冻结）")
    n_archive = n_built = 0
    for line in replaced_readme.splitlines(keepends=True):
        if "内网试用首选归档（rc1 已定稿冻结）" in line and meta_re.search(line):
            line = meta_re.sub("（最终归档字节数 / SHA-256 / builtAtUtc 与包内指南 SHA 以发布目录 `release/LATEST.json`、`release/README.md` 为准；包内不嵌归档自身哈希或构建期临时值）。**rc1 自检：", line)
            n_archive += 1
        if built_re.search(line):
            line = built_re.sub("（定稿后冻结；最终归档元数据见 `release/LATEST.json`）", line)
            n_built += 1
        out_lines.append(line)
    replaced_readme = "".join(out_lines)
    stale = re.findall(r"(?:49ed5390|1692aa13|d2af20c1|8a52e0c8|61ba6f5e|619a4ac8|08:12:38Z|08:05:56Z)", replaced_readme)
    if stale:
        print("[finalize] WARN stale provisional metadata tokens still in README release copy: %s" % sorted(set(stale)))
    print("[finalize] README archive paragraph neutralized=%d, builtAt references neutralized=%d" % (n_archive, n_built))
    rtext2, rn = br.sanitize_text(replaced_readme, cfg)
    drel = "docs/repository-overview.md"
    br.write_bytes(stage / drel, rtext2.encode("utf-8"), br.normalize_mode(drel, cfg))
    meta[drel] = {"origin": "copied", "source": "README.md (release copy: archive self-reference strings replaced by release/LATEST.json pointer)",
                  "sanitized": rn > 0, "sanitizedReplacements": rn}
    print("[finalize] refreshed docs/repository-overview.md from root README (%d chars, sanitizedReplacements=%d)" % (len(rtext2), rn))

    # 4) refresh packaged tools
    for dest_rel, src_rel in cfg["tools"].items():
        data = (REPO / src_rel).read_bytes()
        try:
            text, _n = br.sanitize_text(data.decode("utf-8"), cfg)
            data = text.encode("utf-8")
        except UnicodeDecodeError:
            pass
        br.write_bytes(stage / dest_rel, data, 0o755 if dest_rel.lower().endswith((".sh", ".command", ".py")) else 0o644)
        meta[dest_rel] = {"origin": "release-authored", "source": src_rel, "sanitized": False, "sanitizedReplacements": 0}

    # 5) add HTML deployment & usage guide at package root (text-sanitized if needed)
    dest_rel = cfg.get("guideDest", guide_rel)
    try:
        gtext, gn = br.sanitize_text(guide_raw.decode("utf-8"), cfg)
        graw = gtext.encode("utf-8")
    except UnicodeDecodeError:
        gn, graw = 0, guide_raw
    br.write_bytes(stage / dest_rel, graw, 0o644)
    meta[dest_rel] = {"origin": "release-authored", "source": guide_rel, "sanitized": gn > 0, "sanitizedReplacements": gn}
    guide_info = {"included": True, "source": guide_rel, "dest": dest_rel, "bytes": len(graw),
                  "sha256": br.sha256_bytes(graw), "sanitizedReplacements": gn}
    print("[finalize] guide %s: %d bytes sha256=%s sanitizedReplacements=%d" % (dest_rel, len(graw), guide_info["sha256"], gn))

    sanitized_files = sorted([k for k, v in meta.items() if v.get("sanitized")])

    # 3) refresh release-authored templates (after all copied content so SANITIZED_COUNT is final)
    for dest_rel, tmpl_rel in cfg["templates"].items():
        tmpl = REPO / tmpl_rel
        text = br.render_tokens(tmpl.read_text(encoding="utf-8"), cfg, snapshot_date).replace(
            "{{SANITIZED_COUNT}}", str(len(sanitized_files)))
        if "{{" in text:
            raise SystemExit("unresolved template placeholder in %s" % dest_rel)
        out = stage / dest_rel
        br.write_bytes(out, text.encode("utf-8"), br.normalize_mode(dest_rel, cfg))
        meta[dest_rel] = {"origin": "release-authored", "source": tmpl_rel, "sanitized": False, "sanitizedReplacements": 0}

    # 6) scan staged text/filenames for forbidden patterns
    hits = []
    for p in sorted(stage.rglob("*")):
        if not p.is_file():
            continue
        rel = br.posix_rel(p, stage)
        for pat in cfg["forbiddenTextPatterns"]:
            if pat.lower() in rel.lower():
                hits.append("%s (filename) :: %s" % (rel, pat))
        if br.is_text_path(rel, cfg):
            text = p.read_text(encoding="utf-8", errors="replace")
            for pat in cfg["forbiddenTextPatterns"]:
                if pat.lower() in text.lower():
                    hits.append("%s :: %s" % (rel, pat))
    if hits:
        raise SystemExit("SENSITIVE PATTERN SCAN FAILED (%d hits):\n  - %s" % (len(hits), "\n  - ".join(hits[:30])))

    # 7) immutable check: pinned key artifacts still identical to rc1 expected hashes
    for rel, expected in cfg["expectedSourceHashes"].items():
        if br.sha256_file(stage / rel) != expected:
            raise SystemExit("pinned artifact changed during finalize: %s" % rel)

    build_info = {"meta": meta, "sanitizedFiles": sanitized_files, "buildDate": snapshot_date, "guide": guide_info}
    manifest = br.write_manifest(cfg, stage, build_dt, build_info)
    print("[finalize] manifest rewritten: %d files, %d bytes, guideIncluded=%s" % (manifest["fileCount"], manifest["totalBytes"], guide_info["included"]))

    zpath = RELEASE / (pkg + ".zip")
    tpath = RELEASE / (pkg + ".tar.gz")
    br.make_zip(stage, cfg, zpath)
    br.make_targz(stage, cfg, tpath)
    archives = {}
    for p in (zpath, tpath):
        archives[p.name] = {"path": "release/" + p.name, "bytes": p.stat().st_size, "sha256": br.sha256_file(p)}
        print("[finalize] %s: %d bytes sha256=%s" % (p.name, archives[p.name]["bytes"], archives[p.name]["sha256"]))

    result = {
        "schema": "ssy-traceweave-release-build/v1",
        "packageName": pkg, "version": cfg["version"], "channel": cfg["channel"], "label": cfg["label"],
        "builtAtUtc": build_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), "buildDurationSeconds": round(time.time() - started, 1),
        "stagingDir": "release/" + pkg, "fileCount": manifest["fileCount"], "totalBytes": manifest["totalBytes"],
        "manifestSha256": br.sha256_file(stage / "MANIFEST.json"), "sha256sumsSha256": br.sha256_file(stage / "SHA256SUMS"),
        "sanitizedFiles": manifest["sanitization"]["filesChanged"], "sanitizedFileList": manifest["sanitization"]["files"],
        "immutableKeyArtifactsUnchanged": manifest["immutableKeyArtifactsUnchanged"],
        "htmlGuide": guide_info,
        "keyArtifacts": {k: br.sha256_file(stage / k) for k in cfg["keyArtifacts"] if (stage / k).is_file()},
        "archives": archives,
        "frozenStagingReused": True,
        "frozenStagingNote": "rc1 frozen staging built from old flagship 257101...; finalized by adding HTML guide + refreshed release docs/tools only. No source dist was re-read.",
    }
    (HERE / "build-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    latest_path = RELEASE / "LATEST.json"
    old = {}
    if latest_path.is_file():
        try:
            old = json.loads(latest_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            old = {}
    latest = {
        "schema": "ssy-traceweave-release-latest/v1", "packageName": pkg, "version": cfg["version"],
        "channel": cfg["channel"], "label": cfg["label"], "archiveFiles": archives, "build": result,
        "selfcheck": None if old.get("packageName") != pkg else None,
    }
    latest_path.write_text(json.dumps(latest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
