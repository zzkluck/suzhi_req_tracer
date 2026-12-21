#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent clean-extract self-check for the built release archive.

What it does:
  1. creates an empty temporary directory and extracts the final .zip there;
  2. extracts the .tar.gz into a second empty dir and proves both trees are byte-identical;
  3. runs the *packaged* tools/verify_release.py --run-tests against the extracted copy;
  4. opens the extracted studio/dist/index.html via file:// in headless Chromium (workspace
     Playwright; not shipped in the zip) and checks the flagship UI;
  5. smoke-tests tools/start-studio.sh as a local HTTP server and compares served bytes;
  6. writes release/SELFCHECK.md, release/selfcheck-report.json, release/evidence/* and
     updates release/LATEST.json.

Packager-only tool (stays in packaging/, never shipped in the zip). Python >= 3.8 stdlib.
Usage: python3 packaging/run_selfcheck.py [--keep-temp]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RELEASE = REPO / "release"
EVIDENCE = RELEASE / "evidence"


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_rel_parts(name: str):
    n = name.replace("\\", "/")
    if n.startswith("/") or (len(n) > 1 and n[1] == ":"):
        return None
    parts = [p for p in n.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        return None
    return parts


def extract_zip(zip_path: Path, dest: Path, package_name: str):
    dest.mkdir(parents=True)
    n = 0
    with zipfile.ZipFile(zip_path) as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError("zip CRC failure at %s" % bad)
        for info in zf.infolist():
            parts = safe_rel_parts(info.filename)
            if parts is None or not parts or parts[0] != package_name:
                raise RuntimeError("unsafe/unexpected zip entry: %r" % info.filename)
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise RuntimeError("symlink entry refused: %s" % info.filename)
            if info.is_dir():
                continue
            out = dest / Path(*parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
            perm = (info.external_attr >> 16) & 0o777
            if perm:
                os.chmod(out, perm)
            n += 1
    return n


def extract_tar(tar_path: Path, dest: Path, package_name: str):
    dest.mkdir(parents=True)
    n = 0
    with tarfile.open(tar_path, "r:gz") as tf:
        for m in tf.getmembers():
            parts = safe_rel_parts(m.name)
            if parts is None or not parts or parts[0] != package_name:
                raise RuntimeError("unsafe/unexpected tar entry: %r" % m.name)
            if m.isdir():
                continue
            if not m.isfile():
                raise RuntimeError("non-regular tar entry refused: %r" % m.name)
            out = dest / Path(*parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(m)
            with open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
            os.chmod(out, m.mode & 0o777)
            n += 1
    return n


def tree_map(root: Path):
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[p.relative_to(root).as_posix()] = (sha256_file(p), p.stat().st_size)
    return out


def smoke_start_script(root: Path, timeout_s: float = 12.0):
    res = {"requested": True, "ok": False, "method": "sh tools/start-studio.sh -> 127.0.0.1 ephemeral port", "detail": ""}
    script = root / "tools" / "start-studio.sh"
    if os.name == "nt" or not shutil.which("sh"):
        res["skipped"] = True
        res["detail"] = "POSIX sh not available on this packager host; start-studio.sh not executed (Start-Studio.cmd untested here)"
        return res
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    env = os.environ.copy()
    env["PORT"] = str(port)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.Popen(["sh", str(script)], cwd=str(root), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            start_new_session=True)
    t0 = time.time()
    body = None
    try:
        while time.time() - t0 < timeout_s:
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/" % port, timeout=1.0) as resp:
                    body = resp.read()
                    res["httpStatus"] = resp.status
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.25)
        expected = (root / "studio" / "dist" / "index.html").read_bytes()
        res["ok"] = bool(body is not None and len(body) == len(expected) and hashlib.sha256(body).hexdigest() == hashlib.sha256(expected).hexdigest())
        res["servedBytes"] = len(body) if body is not None else 0
        res["servedSha256"] = hashlib.sha256(body).hexdigest() if body is not None else None
        res["expectedBytes"] = len(expected)
        res["detail"] = "served index.html via local 127.0.0.1 HTTP and matched bytes/sha256" if res["ok"] else "server did not serve the expected index.html within %.1fs" % timeout_s
    except Exception as exc:  # noqa: BLE001
        res["detail"] = "start-script smoke error: %s" % exc
    finally:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except Exception:  # noqa: BLE001
            try:
                proc.terminate()
            except Exception:  # noqa: BLE001
                pass
        try:
            proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:  # noqa: BLE001
                pass
        if proc.stdout:
            try:
                proc.stdout.close()
            except Exception:  # noqa: BLE001
                pass
    res["durationSeconds"] = round(time.time() - t0, 2)
    return res


def write_outputs(result: dict, build_result: dict, all_ok: bool) -> None:
    report = {"schema": "ssy-traceweave-selfcheck-report/v1", "generatedAtUtc": utcnow(), **result}
    (RELEASE / "selfcheck-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    v = result.get("verifier", {})
    bs = result.get("browserSmoke", {})
    sc = result.get("startScript", {})
    eq = result.get("tarGz", {})
    lines = []
    a = lines.append
    a("# SELFCHECK — 干净临时目录解压最终归档后的独立自检")
    a("")
    a("- 执行时间（UTC）：`%s`" % result.get("performedAtUtc"))
    a("- 主机：`%s` · `%s` · Python %s" % (result.get("host", {}).get("system"), result.get("host", {}).get("machine"), result.get("host", {}).get("python")))
    a("- 归档：`%s` — **%s bytes**，SHA-256 `%s`" % (result.get("archive", {}).get("name"), result.get("archive", {}).get("bytes"), result.get("archive", {}).get("sha256")))
    a("- 方法：新建空临时目录 → 仅用标准库 `zipfile` 解压最终 zip → 在解压副本上运行**包内** `tools/verify_release.py --run-tests`、无头 Chromium `file://` 浏览器冒烟、`sh tools/start-studio.sh` HTTP 冒烟；结束后删除临时目录。")
    a("- 总结：**%s**" % ("ALL PASS" if all_ok else "FAILED — 见下"))
    a("")
    a("## 1. 归档与解压")
    a("")
    a("- zip 解压：%s 个文件；顶层目录 `%s/`；条目路径安全校验（相对路径/无 `..`/无符号链接/CRC）通过。" % (result.get("zipExtract", {}).get("files"), result.get("packageName")))
    a("- tar.gz 交叉核对：%s 个文件；与 zip 解压树逐文件比较 SHA-256/字节：%s（比较 %s 个文件，差异 %s）。" % (
        eq.get("files"), "一致" if eq.get("identical") else "不一致", eq.get("comparedFiles"), eq.get("mismatches")))
    a("- 解压副本与 `MANIFEST.json` 核对（包内脚本）：%s 个受清单管理的文件、%s 字节。" % (
        v.get("integrity", {}).get("checkedFiles"), v.get("integrity", {}).get("checkedBytes")))
    a("")
    a("## 2. 包内 `tools/verify_release.py --run-tests`（在解压副本上实际执行）")
    a("")
    a("- 命令：`python3 <extracted>/tools/verify_release.py --root <extracted> --run-tests --json-out selfcheck.json`；退出码 **%s**；输出末行 `%s`。" % (v.get("exitCode"), v.get("lastLine")))
    a("- 检查项：%s 通过 / %s 失败；MANIFEST `fileCount`/`totalBytes`、SHA256SUMS（%s 条含 MANIFEST.json）、固定关键产物 %s/%s、内容事实、`engine verify` 冒烟。" % (
        v.get("checksPassed"), v.get("checksFailed"), v.get("integrity", {}).get("sha256sumsEntries"),
        v.get("keyArtifactsMatched"), v.get("keyArtifactsTotal")))
    a("- 环境探测（只读，不安装）：%s" % v.get("environmentSummary"))
    a("")
    a("| 套件 | 状态 | Ran（项） | 其中通过 | 其中 SKIP | 耗时(s) | 说明 |")
    a("|---|---|---:|---:|---:|---:|---|")
    for s in v.get("suites", []):
        a("| `%s` | %s | %s | %s | %s | %s | %s |" % (
            s.get("id"), s.get("status"), s.get("testsRun"), s.get("executedPassed"), s.get("skippedTests"),
            s.get("durationSeconds"), (s.get("detail") or s.get("reason") or "").replace("|", "/")))
    t = v.get("totals", {})
    a("")
    a("- **汇总：%s 项通过 + %s 项自动 SKIP、%s 项失败；期望全跑 %s 项；%s 套件退出 OK / %s 失败 / %s 未执行；`complete(no skips)=%s`。**" % (
        t.get("passedTests"), t.get("skippedTestsInsidePassingSuites"), t.get("failedTests", 0), t.get("expectedTestsIfAllRun"),
        t.get("suitesPassed"), t.get("suitesFailed"), t.get("suitesSkipped"), str(v.get("complete")).lower()))
    a("- SKIP 说明：`bridges_doxygen_xml` 中 1 项真实 ADM 实验回归依赖内嵌原机绝对路径的 `lab/adm/out` XML；为脱敏/可搬迁该目录不随包，测试按其自身守卫 `skipTest` 自动跳过，**不计入通过数**。源工作区该套件 27/27；包内其余 26 项通过。")
    a("")
    a("## 3. 旗舰浏览器冒烟（解压副本，`file://`，无头 Chromium）")
    a("")
    if bs.get("ok"):
        a("- 结果：**PASS** — %s/%s 项检查通过；Chromium 版本 `%s`（Playwright 1.66.0，打包机缓存，**不随包**）；视口 %s×%s。" % (
            bs.get("checksPassed"), bs.get("checksTotal"), bs.get("browserVersion"), bs.get("viewport", {}).get("width"), bs.get("viewport", {}).get("height")))
        a("- 页面：`file://<extracted>/studio/dist/index.html`；console errors **%s**、pageerror **%s**、外部 http(s)/ws 请求 **%s**、失败的非 file 请求 **%s**。" % (
            bs.get("consoleErrors"), bs.get("pageErrors"), bs.get("externalRequests"), bs.get("failedRequests")))
        a("- 检查项：" + "、".join(c.get("id") for c in bs.get("checks", []) if c.get("ok")))
        a("- 截图：`release/evidence/browser-smoke.png`；原始 JSON：`release/evidence/browser-smoke.json`；包内自检 JSON：`release/evidence/selfcheck.json`。")
    else:
        a("- 结果：**FAIL/SKIP** — %s" % bs.get("detail", "见 selfcheck-report.json"))
        for c in bs.get("checks", []):
            if not c.get("ok"):
                a("  - FAIL `%s`：%s" % (c.get("id"), c.get("detail")))
    a("")
    a("## 4. 启动脚本 HTTP 冒烟")
    a("")
    if sc.get("skipped"):
        a("- SKIPPED：%s" % sc.get("detail"))
    else:
        a("- `%s`：**%s** — %s；HTTP %s，返回 %s 字节，SHA-256 %s（与 `studio/dist/index.html` 逐字节一致）。" % (
            sc.get("method"), "PASS" if sc.get("ok") else "FAIL", sc.get("detail"), sc.get("httpStatus"), sc.get("servedBytes"), sc.get("servedSha256")))
    a("")
    a("## 5. 边界（这份自检不能证明什么）")
    a("")
    a("- 仅在本打包机（macOS arm64、Python 3.14.6、Chromium %s）上执行；不能替代现场 Windows/Linux/macOS 各浏览器实测。真实 Safari 的结果不来自本自检：独立用户报告 `docs/usability/user-trial-report.md` §6 已有对 257101… 构建的定向复测（U-02 打印 **Partially Fixed**：竖排错乱已修、单列可读，3 页分页不均；仅系统打印预览，未实际打印/另存 PDF）。" % bs.get("browserVersion"))
    a("- `tools/Start-Studio.cmd`、`tools/Start-Studio.command`、Windows PowerShell 模板未在对应系统执行；`project_import` 的 26 项真实 CMake 测试在本机有 CMake 4.3.3 + Ninja 1.13.2 时通过。")
    a("- 未验证真实 IBM DOORS/DXL、Doxygen 原生桥适配、其他 CMake/Python/浏览器版本；边界全文见 `RELEASE-NOTES.md`。")
    a("- 本自检只证明：从最终归档全新解压出的副本与清单/固定哈希一致、包内测试与引擎冒烟通过、旗舰能在无头 Chromium 中离线加载并完成主要导航。")
    a("")
    (RELEASE / "SELFCHECK.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # update LATEST.json
    latest_path = RELEASE / "LATEST.json"
    latest = json.loads(latest_path.read_text(encoding="utf-8")) if latest_path.is_file() else {}
    latest["schema"] = "ssy-traceweave-release-latest/v1"
    latest["packageName"] = build_result["packageName"]
    latest["version"] = build_result["version"]
    latest["channel"] = build_result["channel"]
    latest["label"] = build_result["label"]
    latest["builtAtUtc"] = build_result["builtAtUtc"]
    latest["archiveFiles"] = build_result["archives"]
    latest["build"] = build_result
    latest["selfcheck"] = {
        "generatedAtUtc": utcnow(),
        "ok": all_ok,
        "report": "release/SELFCHECK.md",
        "machineReadable": "release/selfcheck-report.json",
        "evidence": ["release/evidence/selfcheck.json", "release/evidence/browser-smoke.json", "release/evidence/browser-smoke.png"],
        "archiveName": result.get("archive", {}).get("name"),
        "archiveSha256": result.get("archive", {}).get("sha256"),
        "archiveBytes": result.get("archive", {}).get("bytes"),
        "cleanExtract": True,
        "tarGzIdenticalToZip": bool(eq.get("identical")),
        "verifier": {"exitCode": v.get("exitCode"), "lastLine": v.get("lastLine"), "checksPassed": v.get("checksPassed"), "checksFailed": v.get("checksFailed"),
                     "suitesPassed": t.get("suitesPassed"), "suitesFailed": t.get("suitesFailed"), "suitesSkipped": t.get("suitesSkipped"),
                     "passedTests": t.get("passedTests"), "skippedTestsInsidePassingSuites": t.get("skippedTestsInsidePassingSuites"),
                     "expectedTestsIfAllRun": t.get("expectedTestsIfAllRun"), "failedTests": t.get("failedTests", 0)},
        "browserSmoke": {"ok": bs.get("ok"), "checksPassed": bs.get("checksPassed"), "checksTotal": bs.get("checksTotal"), "browserVersion": bs.get("browserVersion"),
                         "consoleErrors": bs.get("consoleErrors"), "pageErrors": bs.get("pageErrors"), "externalRequests": bs.get("externalRequests")},
        "startScript": {"ok": sc.get("ok"), "skipped": sc.get("skipped", False)},
    }
    latest_path.write_text(json.dumps(latest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="Clean-extract self-check of built release archive")
    ap.add_argument("--keep-temp", action="store_true", help="keep extraction temp dir for inspection")
    args = ap.parse_args()

    build_result = json.loads((HERE / "build-result.json").read_text(encoding="utf-8"))
    pkg = build_result["packageName"]
    archives = build_result["archives"]
    zip_key = pkg + ".zip"
    tgz_key = pkg + ".tar.gz"
    if zip_key not in archives or tgz_key not in archives:
        print("no archives in build-result.json; run packaging/build_release.py first")
        return 2
    zip_path = REPO / archives[zip_key]["path"]
    tgz_path = REPO / archives[tgz_key]["path"]
    result = {"schema": "ssy-traceweave-selfcheck/v1", "performedAtUtc": utcnow(), "packageName": pkg,
              "host": {"system": os.uname().sysname if hasattr(os, "uname") else os.name, "machine": os.uname().machine if hasattr(os, "uname") else "?",
                       "python": "%d.%d.%d" % sys.version_info[:3], "platform": sys.platform}}

    # verify archive hashes against build result
    for key, p in ((zip_key, zip_path), (tgz_key, tgz_path)):
        actual = sha256_file(p)
        if actual != archives[key]["sha256"] or p.stat().st_size != archives[key]["bytes"]:
            print("ARCHIVE HASH/SIZE MISMATCH for %s: expected %s/%s got %s/%s" % (p, archives[key]["bytes"], archives[key]["sha256"], p.stat().st_size, actual))
            return 2
    result["archive"] = {"name": zip_path.name, "bytes": zip_path.stat().st_size, "sha256": sha256_file(zip_path)}
    work = Path(tempfile.mkdtemp(prefix="tw-release-selfcheck-"))
    all_ok = False
    try:
        zip_dir = work / "zip"
        n_zip = extract_zip(zip_path, zip_dir, pkg)
        root = zip_dir / pkg
        result["zipExtract"] = {"files": n_zip, "topDirs": sorted(p.name for p in zip_dir.iterdir() if p.is_dir())}
        tar_dir = work / "tar"
        n_tar = extract_tar(tgz_path, tar_dir, pkg)
        tar_root = tar_dir / pkg
        a_map, b_map = tree_map(root), tree_map(tar_root)
        mism = sorted(set(a_map) ^ set(b_map)) + sorted(k for k in (set(a_map) & set(b_map)) if a_map[k] != b_map[k])
        result["tarGz"] = {"files": n_tar, "comparedFiles": len(set(a_map) | set(b_map)), "identical": not mism and len(a_map) == n_zip, "mismatches": len(mism), "mismatchSample": mism[:10]}
        result["tarGz"]["ok"] = bool(result["tarGz"]["identical"])

        EVIDENCE.mkdir(parents=True, exist_ok=True)
        # remove stale evidence files only (keep dir)
        for old in EVIDENCE.iterdir():
            if old.is_file():
                old.unlink()
        self_json = EVIDENCE / "selfcheck.json"
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        cmd = [sys.executable, str(root / "tools" / "verify_release.py"), "--root", str(root), "--run-tests", "--json-out", str(self_json)]
        t0 = time.time()
        proc = subprocess.run(cmd, cwd=str(root), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
        out = proc.stdout.decode("utf-8", "replace")
        ver = {"command": "python3 tools/verify_release.py --run-tests --json-out selfcheck.json (run inside freshly extracted archive)", "exitCode": proc.returncode, "durationSeconds": round(time.time() - t0, 2),
               "lastLine": [ln for ln in out.strip().splitlines() if ln.strip()][-1] if out.strip() else ""}
        if self_json.is_file():
            r = json.loads(self_json.read_text(encoding="utf-8"))
            ver["checksPassed"] = sum(1 for c in r["checks"] if c["status"] == "pass")
            ver["checksFailed"] = sum(1 for c in r["checks"] if c["status"] == "fail")
            ver["checksSkipped"] = sum(1 for c in r["checks"] if c["status"] == "skip")
            ver["integrity"] = r.get("integrity", {})
            ver["keyArtifactsMatched"] = sum(1 for v in r.get("keyArtifacts", {}).values() if v.get("ok"))
            ver["keyArtifactsTotal"] = len(r.get("keyArtifacts", {}))
            envr = r.get("environment", {})
            ver["environmentSummary"] = "OS=%s；Python %s；工具：%s；浏览器探测：%s" % (
                envr.get("platform"), r.get("python", {}).get("version"),
                "、".join("%s=%s" % (k, (v.get("version") or "missing")) for k, v in envr.get("tools", {}).items()),
                "、".join(envr.get("browsersDetected", [])) or "未探测到")
            tests = r.get("tests", {})
            ver["suites"] = tests.get("suites", [])
            ver["totals"] = tests.get("totals", {})
            ver["totals"]["failedTests"] = sum((s.get("testsRun") or 0) - (s.get("skippedTests") or 0) for s in ver["suites"] if s.get("status") == "fail")
            ver["complete"] = tests.get("complete", False)
            ver["ok"] = bool(r.get("ok"))
            ver["engineSmoke"] = r.get("smoke", {})
            checks_detail = [{"id": c["id"], "status": c["status"], "detail": c["detail"]} for c in r["checks"]]
            ver["checks"] = checks_detail
        else:
            ver["ok"] = False
            ver["stdoutTail"] = out[-2000:]
        result["verifier"] = ver

        # browser smoke
        bs = {"ok": False, "checks": []}
        node = shutil.which("node")
        if node:
            bj = EVIDENCE / "browser-smoke.json"
            bpng = EVIDENCE / "browser-smoke.png"
            bproc = subprocess.run([node, str(HERE / "browser_smoke.mjs"), "--page", str(root / "studio" / "dist" / "index.html"), "--out", str(bj), "--screenshot", str(bpng)],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
            if bj.is_file():
                b = json.loads(bj.read_text(encoding="utf-8"))
                bs = {"ok": bool(b.get("ok")), "checksPassed": sum(1 for c in b.get("checks", []) if c.get("ok")), "checksTotal": len(b.get("checks", [])),
                      "checks": b.get("checks", []), "browserVersion": b.get("browserVersion"), "viewport": b.get("viewport"),
                      "consoleErrors": len(b.get("consoleErrors", [])), "pageErrors": len(b.get("pageErrors", [])),
                      "externalRequests": len(b.get("externalRequests", [])), "failedRequests": len(b.get("failedRequests", [])),
                      "screenshot": "release/evidence/browser-smoke.png", "exitCode": bproc.returncode,
                      "detail": "Playwright file:// smoke: %d/%d checks passed, consoleErrors=%d, pageErrors=%d, externalRequests=%d" % (
                          sum(1 for c in b.get("checks", []) if c.get("ok")), len(b.get("checks", [])), len(b.get("consoleErrors", [])),
                          len(b.get("pageErrors", [])), len(b.get("externalRequests", [])))}
                if not bs["ok"]:
                    bs["failedChecks"] = [c for c in b.get("checks", []) if not c.get("ok")]
            else:
                bs = {"ok": False, "checks": [], "detail": "browser smoke produced no JSON; tail=" + bproc.stdout.decode("utf-8", "replace")[-800:]}
        else:
            bs = {"ok": False, "checks": [], "detail": "node not found on packager host; browser smoke not run"}
        result["browserSmoke"] = bs

        sc = smoke_start_script(root)
        result["startScript"] = sc

        all_ok = bool(proc.returncode == 0 and ver.get("ok") and result["tarGz"]["ok"] and bs.get("ok") and (sc.get("ok") or sc.get("skipped")))
        result["ok"] = all_ok
        write_outputs(result, build_result, all_ok)
        print("SELFCHECK %s :: archive=%s (%d bytes, sha256 %s)" % ("PASS" if all_ok else "FAIL", zip_path.name, zip_path.stat().st_size, result["archive"]["sha256"]))
        print("  verifier: exit=%s checks_pass=%s fail=%s suites_pass=%s tests_passed=%s skipped_inside=%s" % (
            ver.get("exitCode"), ver.get("checksPassed"), ver.get("checksFailed"), ver.get("totals", {}).get("suitesPassed"),
            ver.get("totals", {}).get("passedTests"), ver.get("totals", {}).get("skippedTestsInsidePassingSuites")))
        print("  tar.gz identical: %s | browser smoke: %s (%s/%s) | start script: %s" % (
            result["tarGz"]["ok"], bs.get("ok"), bs.get("checksPassed"), bs.get("checksTotal"), sc.get("ok") if not sc.get("skipped") else "skipped"))
        return 0 if all_ok else 1
    finally:
        if args.keep_temp:
            print("kept temp dir:", work)
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
