#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rebuild the SSY TraceWeave intranet-trial release from a whitelist.

Only paths listed in packaging/release_config.json are copied from the
workspace into release/<packageName>/; nothing is rsynced wholesale.
Source files are never modified. Text copies may have local user paths
redacted (see config.sanitize); immutable key artifacts are checked to be
byte-identical to source.

Usage (from anywhere):
    python3 packaging/build_release.py
    python3 packaging/build_release.py --no-archives   # staging only
    python3 packaging/build_release.py --skip-guards   # not recommended

Python >= 3.8, standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RELEASE = REPO / "release"
CONFIG_PATH = HERE / "release_config.json"
ZIP_EPOCH = (2026, 12, 17, 0, 0, 0)
TAR_EPOCH = 1797465600  # 2026-12-17T00:00:00Z
GENERATED_TOP = ("MANIFEST.json", "SHA256SUMS")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def log(msg: str) -> None:
    print("[build] " + msg, flush=True)


def load_config(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def posix_rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def guard_sources(cfg: dict, root: Path) -> None:
    """Fail loudly if pinned source artifacts changed since this release was prepared."""
    problems = []
    for rel, expected in cfg["expectedSourceHashes"].items():
        p = root / rel
        if not p.is_file():
            problems.append("missing pinned source artifact: %s" % rel)
            continue
        actual = sha256_file(p)
        if actual != expected:
            problems.append(
                "pinned source artifact changed: %s\n    expected %s\n    actual   %s"
                % (rel, expected, actual)
            )
    for rel, fields in cfg.get("guards", {}).items():
        p = root / rel
        try:
            with open(p, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception as exc:  # noqa: BLE001
            problems.append("cannot read guard file %s: %s" % (rel, exc))
            continue
        for k, want in fields.items():
            if data.get(k) != want:
                problems.append(
                    "guard mismatch in %s: %s expected %r, got %r" % (rel, k, want, data.get(k))
                )
    if problems:
        raise SystemExit(
            "SOURCE GUARD FAILED - the snapshot moved or facts need updating:\n  - "
            + "\n  - ".join(problems)
            + "\nUpdate packaging/release_config.json and the release templates before rebuilding."
        )


def excluded_by_patterns(rel: str, patterns) -> bool:
    for pat in patterns or []:
        if pat.endswith("/**"):
            prefix = pat[:-3]
            if rel == prefix or rel.startswith(prefix + "/"):
                return True
        elif pat.endswith("**"):
            prefix = pat[:-2]
            if rel.startswith(prefix):
                return True
        elif rel == pat or rel.startswith(pat + "/"):
            return True
    return False


def excluded_file(name: str, cfg: dict) -> bool:
    if name in cfg["excludeFileNames"]:
        return True
    for pre in cfg.get("excludeFilePrefixes", []):
        if name.startswith(pre):
            return True
    for suf in cfg["excludeFileSuffixes"]:
        if name.endswith(suf):
            return True
    return False


def collect_source_files(root: Path, entry: dict, cfg: dict, errors: list):
    """Yield (abs_path, rel_inside_source) for one whitelist entry."""
    src = root / entry["source"]
    if not src.exists():
        errors.append("whitelist source missing: %s" % entry["source"])
        return
    if src.is_symlink():
        errors.append("whitelist source is a symlink (refused): %s" % entry["source"])
        return
    if src.is_file():
        if excluded_file(src.name, cfg) or excluded_by_patterns(src.name, entry.get("exclude")):
            return
        yield src, src.name
        return
    src_str = str(src)
    for dirpath, dirnames, filenames in os.walk(src, followlinks=False):
        d = Path(dirpath)
        # prune excluded directories in place (sorted for deterministic walk)
        dirnames[:] = sorted(
            dn for dn in dirnames
            if dn not in cfg["excludeDirNames"]
            and not excluded_by_patterns(posix_rel(d / dn, src), entry.get("exclude"))
        )
        for dn in dirnames:
            if (d / dn).is_symlink():
                errors.append("symlink directory refused: %s" % posix_rel(d / dn, root))
        for fn in sorted(filenames):
            p = d / fn
            if p.is_symlink():
                errors.append("symlink file refused: %s" % posix_rel(p, root))
                continue
            r = posix_rel(p, src)
            if excluded_file(fn, cfg) or excluded_by_patterns(r, entry.get("exclude")):
                continue
            if not p.is_file():
                errors.append("non-regular file refused: %s" % posix_rel(p, root))
                continue
            yield p, r


def is_text_path(path: str, cfg: dict) -> bool:
    low = path.lower()
    return any(low.endswith(s) for s in cfg["textSuffixes"])


def normalize_mode(rel: str, cfg: dict) -> int:
    name = rel.rsplit("/", 1)[-1]
    low = rel.lower()
    if name in cfg.get("executableNames", []):
        return 0o755
    for suffix in cfg.get("executableSuffixes", []):
        if low.endswith(suffix):
            return 0o755
    return 0o644


def render_tokens(text: str, cfg: dict, build_date: str) -> str:
    return (
        text.replace("{{VERSION}}", cfg["version"])
        .replace("{{PACKAGE_NAME}}", cfg["packageName"])
        .replace("{{LABEL}}", cfg["label"])
        .replace("{{BUILD_DATE}}", build_date)
    )


def sanitize_text(text: str, cfg: dict) -> tuple:
    count = 0
    for rule in cfg["sanitize"]:
        n = text.count(rule["from"])
        if n:
            text = text.replace(rule["from"], rule["to"])
            count += n
    return text, count


RC2_PROPOSAL_NOTE = (
    "> **rc2 发布副本注**：本文保留 rc1 交付时定稿的正文（其中 rc1 归档哈希/状态为历史有效记录，rc1 仍可从 `release/` 历史取得）。"
    "rc2 已将旗舰第五导航升级为「聚焦追溯」（检索优先 + 聚焦局部证据链），并完成 6,000 条合成需求规模验证；"
    "rc2 当前事实与归档以包根 `README.md` / `RELEASE-NOTES.md` / `studio/README.md` 与 `docs/design/scalable-trace-navigation.md` 为准。\n\n"
)
RC2_ADAPT_NOTES = {
    "docs/proposal/00-technical-proposal.md": RC2_PROPOSAL_NOTE,
    "docs/proposal/03-architecture.md": RC2_PROPOSAL_NOTE,
}


def adapt_copied_text(dest_rel: str, text: str) -> str:
    """Release-copy-only contextual notes for docs whose source body predates rc2.
    Source files are never modified."""
    note = RC2_ADAPT_NOTES.get(dest_rel)
    if note and "rc2 发布副本注" not in text:
        return note + text
    return text


def write_bytes(path: Path, data: bytes, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    os.chmod(path, mode)


def build_staging(cfg: dict, root: Path, stage: Path, build_dt: datetime) -> dict:
    build_date = build_dt.strftime("%Y-%m-%d")
    meta = {}  # dest rel -> record
    errors = []
    sanitized_files = []
    skipped = []

    if stage.exists():
        # Safety: only ever remove the configured staging directory inside release/.
        if stage.parent != RELEASE or stage.name != cfg["packageName"]:
            raise SystemExit("refusing to remove unexpected staging path: %s" % stage)
        shutil.rmtree(stage)
    stage.mkdir(parents=True)

    # 1) copied whitelist sources
    for entry in cfg["copy"]:
        dest_root = entry["dest"]
        src_root = root / entry["source"]
        for abs_src, rel_inside in collect_source_files(root, entry, cfg, errors):
            if src_root.is_file():
                dest_rel = dest_root
            else:
                dest_rel = (dest_root.rstrip("/") + "/" + rel_inside).lstrip("/")
            raw = abs_src.read_bytes()
            sanitized_count = 0
            if is_text_path(dest_rel, cfg):
                try:
                    text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    text = None
                if text is not None:
                    new_text, sanitized_count = sanitize_text(text, cfg)
                    new_text = adapt_copied_text(dest_rel, new_text)
                    if sanitized_count:
                        raw = new_text.encode("utf-8")
                    elif new_text != text:
                        raw = new_text.encode("utf-8")
            out = stage / dest_rel
            write_bytes(out, raw, normalize_mode(dest_rel, cfg))
            meta[dest_rel] = {
                "origin": "copied",
                "source": posix_rel(abs_src, root),
                "sanitized": sanitized_count > 0,
                "sanitizedReplacements": sanitized_count,
            }
            if sanitized_count:
                sanitized_files.append(dest_rel)

    if errors:
        raise SystemExit("COPY ERRORS:\n  - " + "\n  - ".join(errors))

    # 2) release-authored docs rendered from templates
    for dest_rel, tmpl_rel in cfg["templates"].items():
        tmpl = root / tmpl_rel
        if not tmpl.is_file():
            raise SystemExit("template missing: %s" % tmpl_rel)
        text = render_tokens(tmpl.read_text(encoding="utf-8"), cfg, build_date).replace(
            "{{SANITIZED_COUNT}}", str(len(sanitized_files))
        )
        if "{{" in text:
            raise SystemExit("unresolved template placeholder in %s (%s)" % (dest_rel, tmpl_rel))
        out = stage / dest_rel
        write_bytes(out, text.encode("utf-8"), normalize_mode(dest_rel, cfg))
        meta[dest_rel] = {
            "origin": "release-authored",
            "source": tmpl_rel,
            "sanitized": False,
            "sanitizedReplacements": 0,
        }

    # 3) packaged tools (verify_release.py, start scripts)
    for dest_rel, src_rel in cfg["tools"].items():
        src = root / src_rel
        if not src.is_file():
            raise SystemExit("tool source missing: %s" % src_rel)
        data = src.read_bytes()
        if is_text_path(dest_rel, cfg):
            try:
                text, n = sanitize_text(data.decode("utf-8"), cfg)
                data = text.encode("utf-8")
            except UnicodeDecodeError:
                pass
        out = stage / dest_rel
        write_bytes(out, data, 0o755 if dest_rel.lower().endswith((".sh", ".command", ".py")) else 0o644)
        meta[dest_rel] = {
            "origin": "release-authored",
            "source": src_rel,
            "sanitized": False,
            "sanitizedReplacements": 0,
        }

    # 4) root LICENSE copied from the vscode-extension MIT license
    lic = root / cfg["licenseSource"]
    if not lic.is_file():
        raise SystemExit("license source missing: %s" % cfg["licenseSource"])
    write_bytes(stage / cfg["licenseDest"], lic.read_bytes(), 0o644)
    meta[cfg["licenseDest"]] = {
        "origin": "copied",
        "source": cfg["licenseSource"],
        "sanitized": False,
        "sanitizedReplacements": 0,
    }

    # 4b) optional HTML deployment & usage guide (authored by the deployment-guide owner
    #     at the repository root; included at package root when it is present at build time)
    guide_rel = cfg.get("guideSource", "DEPLOYMENT-AND-USAGE-GUIDE.html")
    guide_src = root / guide_rel
    guide_info = {"included": False, "source": guide_rel, "bytes": None, "sha256": None}
    if guide_src.is_file():
        raw = guide_src.read_bytes()
        n = 0
        try:
            text, n = sanitize_text(raw.decode("utf-8"), cfg)
            raw = text.encode("utf-8")
        except UnicodeDecodeError:
            pass
        dest_rel = cfg.get("guideDest", guide_rel)
        write_bytes(stage / dest_rel, raw, 0o644)
        meta[dest_rel] = {
            "origin": "release-authored",
            "source": guide_rel,
            "sanitized": n > 0,
            "sanitizedReplacements": n,
        }
        guide_info = {"included": True, "source": guide_rel, "dest": dest_rel, "bytes": len(raw),
                      "sha256": sha256_bytes(raw), "sanitizedReplacements": n}
    else:
        log("NOTE: %s not present at build time - guide not included in this staging" % guide_rel)
    # 5) immutable key artifacts must be byte-identical to source
    for rel in cfg["immutableFiles"]:
        p = stage / rel
        if not p.is_file():
            raise SystemExit("immutable key artifact missing from staging: %s" % rel)
        src_p = root / rel
        if sha256_file(p) != sha256_file(src_p):
            raise SystemExit("immutable key artifact was modified during staging: %s" % rel)

    # 6) sensitive-pattern scan over staged text
    hits = []
    for p in sorted(stage.rglob("*")):
        if not p.is_file():
            continue
        rel = posix_rel(p, stage)
        for pat in cfg["forbiddenTextPatterns"]:
            if pat.lower() in rel.lower():
                hits.append("%s (filename) :: %s" % (rel, pat))
        if is_text_path(rel, cfg):
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                continue
            for pat in cfg["forbiddenTextPatterns"]:
                if pat.lower() in text.lower():
                    hits.append("%s :: %s" % (rel, pat))
    if hits:
        raise SystemExit(
            "SENSITIVE PATTERN SCAN FAILED after staging (%d hits):\n  - %s"
            % (len(hits), "\n  - ".join(hits[:40]))
        )

    return {
        "meta": meta,
        "sanitizedFiles": sorted(sanitized_files),
        "skipped": skipped,
        "buildDate": build_date,
        "guide": guide_info,
    }


def write_manifest(cfg: dict, stage: Path, build_dt: datetime, build_info: dict) -> dict:
    files = []
    total = 0
    meta = build_info["meta"]
    for p in sorted(stage.rglob("*")):
        if not p.is_file():
            continue
        rel = posix_rel(p, stage)
        if rel in GENERATED_TOP:
            continue
        data_len = p.stat().st_size
        total += data_len
        m = meta.get(rel, {})
        files.append(
            {
                "path": rel,
                "bytes": data_len,
                "sha256": sha256_file(p),
                "section": rel.split("/", 1)[0] if "/" in rel else "(root)",
                "origin": m.get("origin", "unknown"),
                "source": m.get("source"),
                "sanitized": bool(m.get("sanitized", False)),
                "executable": bool(p.stat().st_mode & 0o111),
            }
        )
    manifest = {
        "schema": "ssy-traceweave-release-manifest/v1",
        "name": cfg["packageName"],
        "version": cfg["version"],
        "channel": cfg["channel"],
        "label": cfg["label"],
        "notCertified": True,
        "builtAtUtc": build_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "snapshotDate": build_info["buildDate"],
        "fileCount": len(files),
        "totalBytes": total,
        "generatedFiles": {
            "MANIFEST.json": "this file (not listed in files[])",
            "SHA256SUMS": "sha256sum-compatible list of every file except itself (includes MANIFEST.json)",
        },
        "verificationCommands": [
            "python3 tools/verify_release.py",
            "python3 tools/verify_release.py --run-tests",
        ],
        "sanitization": {
            "policy": "Text copies only: local repo prefix replaced by '.', local user home by '~'. "
                      "Immutable key artifacts (dist HTML/models, VSIX, PDF, delivery-report.html) unchanged.",
            "filesChanged": len(build_info["sanitizedFiles"]),
            "files": build_info["sanitizedFiles"],
        },
        "immutableKeyArtifactsUnchanged": sorted(cfg["immutableFiles"]),
        "keyArtifacts": cfg["keyArtifacts"],
        "files": files,
    }
    data = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    (stage / "MANIFEST.json").write_bytes(data)
    os.chmod(stage / "MANIFEST.json", 0o644)

    lines = []
    for p in sorted(stage.rglob("*")):
        if not p.is_file():
            continue
        rel = posix_rel(p, stage)
        if rel == "SHA256SUMS":
            continue
        lines.append("%s  %s\n" % (sha256_file(p), rel))
    (stage / "SHA256SUMS").write_bytes("".join(lines).encode("utf-8"))
    os.chmod(stage / "SHA256SUMS", 0o644)
    return manifest


def make_zip(stage: Path, cfg: dict, out: Path) -> None:
    tmp = out.with_suffix(out.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.comment = ("ssy-traceweave %s intranet trial candidate (not certified)" % cfg["version"]).encode("ascii")
        for p in sorted(stage.rglob("*")):
            if not p.is_file():
                continue
            rel = posix_rel(p, stage)
            arc = cfg["packageName"] + "/" + rel
            zi = zipfile.ZipInfo(arc, date_time=ZIP_EPOCH)
            zi.create_system = 3  # unix, so external_attr permissions are honoured by unzip
            mode = p.stat().st_mode & 0o777
            zi.external_attr = ((0o100000 | mode) & 0xFFFF) << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.flag_bits |= 0x800  # UTF-8 names
            with open(p, "rb") as fh:
                zf.writestr(zi, fh.read(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    os.replace(tmp, out)


def make_targz(stage: Path, cfg: dict, out: Path) -> None:
    tmp = out.with_suffix(out.suffix + ".tmp")
    with open(tmp, "wb") as raw_fh:
        import gzip

        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_fh, mtime=0, compresslevel=9) as gz:
            with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tf:
                for p in sorted(stage.rglob("*")):
                    if not p.is_file():
                        continue
                    rel = posix_rel(p, stage)
                    arc = cfg["packageName"] + "/" + rel
                    data = p.read_bytes()
                    ti = tarfile.TarInfo(arc)
                    ti.size = len(data)
                    ti.mtime = TAR_EPOCH
                    ti.mode = p.stat().st_mode & 0o777
                    ti.uid = 0
                    ti.gid = 0
                    ti.uname = ""
                    ti.gname = ""
                    tf.addfile(ti, io.BytesIO(data))
    os.replace(tmp, out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Build SSY TraceWeave intranet-trial release")
    ap.add_argument("--config", default=str(CONFIG_PATH))
    ap.add_argument("--no-archives", action="store_true", help="staging + manifest only, skip zip/tar.gz")
    ap.add_argument("--skip-guards", action="store_true", help="skip pinned source hash guards (not recommended)")
    args = ap.parse_args()

    cfg = load_config(Path(args.config))
    started = time.time()
    build_dt = datetime.now(timezone.utc).replace(microsecond=0)
    RELEASE.mkdir(exist_ok=True)
    stage = RELEASE / cfg["packageName"]

    if not args.skip_guards:
        guard_sources(cfg, REPO)
        log("source guards OK (%d pinned artifacts + QA report facts)" % len(cfg["expectedSourceHashes"]))
    else:
        log("WARNING: source guards skipped")

    build_info = build_staging(cfg, REPO, stage, build_dt)
    manifest = write_manifest(cfg, stage, build_dt, build_info)
    log(
        "staged %s: %d files, %.2f MiB, %d sanitized text copies"
        % (cfg["packageName"], manifest["fileCount"], manifest["totalBytes"] / 1048576.0,
           manifest["sanitization"]["filesChanged"])
    )

    archives = {}
    if not args.no_archives:
        zpath = RELEASE / (cfg["packageName"] + ".zip")
        tpath = RELEASE / (cfg["packageName"] + ".tar.gz")
        make_zip(stage, cfg, zpath)
        log("zip written: %s (%d bytes)" % (zpath.name, zpath.stat().st_size))
        make_targz(stage, cfg, tpath)
        log("tar.gz written: %s (%d bytes)" % (tpath.name, tpath.stat().st_size))
        for p in (zpath, tpath):
            archives[p.name] = {"path": "release/" + p.name, "bytes": p.stat().st_size, "sha256": sha256_file(p)}

    result = {
        "schema": "ssy-traceweave-release-build/v1",
        "packageName": cfg["packageName"],
        "version": cfg["version"],
        "channel": cfg["channel"],
        "label": cfg["label"],
        "builtAtUtc": build_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "buildDurationSeconds": round(time.time() - started, 1),
        "stagingDir": "release/" + cfg["packageName"],
        "fileCount": manifest["fileCount"],
        "totalBytes": manifest["totalBytes"],
        "manifestSha256": sha256_file(stage / "MANIFEST.json"),
        "sha256sumsSha256": sha256_file(stage / "SHA256SUMS"),
        "sanitizedFiles": manifest["sanitization"]["filesChanged"],
        "sanitizedFileList": manifest["sanitization"]["files"],
        "immutableKeyArtifactsUnchanged": manifest["immutableKeyArtifactsUnchanged"],
        "htmlGuide": build_info.get("guide"),
        "keyArtifacts": {k: sha256_file(stage / k) for k in cfg["keyArtifacts"] if (stage / k).is_file()},
        "archives": archives,
    }
    (HERE / "build-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    # LATEST.json is refreshed by run_selfcheck.py after clean-extract verification;
    # store the build section now so a failed/absent selfcheck is visible, not stale.
    latest_path = RELEASE / "LATEST.json"
    old = {}
    if latest_path.is_file():
        try:
            old = json.loads(latest_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            old = {}
    latest = {
        "schema": "ssy-traceweave-release-latest/v1",
        "packageName": cfg["packageName"],
        "version": cfg["version"],
        "channel": cfg["channel"],
        "label": cfg["label"],
        "archiveFiles": archives,
        "build": result,
        "selfcheck": old.get("selfcheck") if old.get("packageName") == cfg["packageName"] else None,
    }
    latest_path.write_text(json.dumps(latest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "packageName": cfg["packageName"], "archives": archives,
                      "fileCount": manifest["fileCount"], "totalBytes": manifest["totalBytes"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
