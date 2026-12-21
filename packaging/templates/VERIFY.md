# VERIFY — rc2 校验、自检与复核

本包校验为**纯 Python 标准库**（`tools/verify_release.py`，随包 v1.1.0），不联网、不安装工具、不改包内容（`--json-out` 指定输出；子进程设 `PYTHONDONTWRITEBYTECODE=1`）。默认模式 < 5 秒；`--run-tests` 约 10–15 秒。

## 1. 一条命令

```bash
# 在解压后的包根 ssy-traceweave-{{VERSION}}/
python3 tools/verify_release.py
python3 tools/verify_release.py --run-tests
python3 tools/verify_release.py --run-tests --json-out selfcheck.json
python3 tools/verify_release.py --json | head -40
# Windows: py -3 tools\verify_release.py ...
```

末行 `RESULT: PASS in X.XXs`（退出码 0）或 `RESULT: FAIL`（1）。标记 `[ OK ]`/`[FAIL]`/`[WARN]`/`[SKIP]`/`[INFO]`；`[SKIP]` 仅用于**未执行**（如缺 CMake/Ninja 的 `project_import`），不计通过。

参数：`--run-tests`（追加 9 套 unittest）、`--json`、`--json-out PATH`、`--timeout N`（每套默认 300s）、`--root PATH`、`--help`。退出码 0=已执行检查全部通过（允许缺可选工具的 SKIP），1=任一失败。Python <3.8 不能跑脚本；组件要求 ≥3.10（实测 3.14.6），低于 3.10 时完整性可核对但测试标 SKIP（不算通过）。

## 2. 脚本检查什么（rc2 更新）

1. **Python 版本**（脚本 ≥3.8；组件 ≥3.10，实测 3.14.6）。
2. **MANIFEST.json**：schema/name/version；`fileCount`/`totalBytes` 与 `files[]` 一致；逐文件路径安全、存在、字节、SHA-256；无清单外意外文件（忽略 `.DS_Store`/`Thumbs.db`、`__pycache__`/`*.pyc`/`__MACOSX`）。有 `origin/source/sanitized/executable/section` 供审计。
3. **SHA256SUMS**：`<64hex>  <相对路径>`，必须恰好覆盖 `files[]` 全部 + `MANIFEST.json`（自身除外）。
4. **关键产物 pin**（rc2 更新）：`studio/dist/index.html` = `bea3892d5ad3aa6b9e337a0427d4c5622c8477796026d6f7a110411e6ed07172`；模型 `524f4012…716e39`、extended `e1b79708…36f7`、`hierarchy-model.json`、`hierarchy-demo.json`、VSIX `720e1a78…72cee1`、`delivery-report.html`、`engine/build/demo/trace-model.json`、`web/dist/index.html`（共 9 项）逐项比对。
5. **内容事实冒烟**：模型 `schemaVersion=traceweave/v1`、`demo=true`、stats 精确 `{requirements:12, covered:10, gaps:2, coveragePct:83.3, validLocations:14, orphanReferences:1, totalAnnotations:15, issues:1}`；extended hierarchy 3 层/24 需求/25 链接；旗舰 HTML 含 **rc2 标记**「总览/追溯工作台/覆盖与缺口/证据报告/**聚焦追溯**/导入项目/SSY-LLR-008/SSY-LLR-099」且无 `http(s)://` 的 src/href 远程引用。
6. **环境探测（只读不安装）**：OS/架构、Python；`cmake/ninja/doxygen/node/npm/git` 是否存在与版本；可探测的浏览器名（不影响 PASS）。
7. **引擎冒烟**：子进程 `python -m traceweave_engine verify --model engine/build/demo/trace-model.json`（PYTHONPATH 指到包内 engine），退出 0 且含 `OK`。
8. **`--run-tests` 9 套件**（未变更）：engine **299**、hierarchy **78**、onboarding **29**、doors **44**、doors_sync **48**、doxygen **12**、project_import **26**（需 CMake+Ninja；缺则 SKIP）、bridges_doxygen_xml **27**（包内 26 通过 +1 自动 SKIP，详见 §5 表）、research_gtest **28**。合计 **591**（核心无工具 6 套 510；+project_import 536；+桥/原型 591）。

## 3. rc2 干净解压实测与期望

本 rc2 在打包机（macOS arm64、Python 3.14.6、CMake 4.3.3、Ninja 1.13.2、Chromium 145.0.7632.6）从空临时目录解压最终 zip 后实际执行：**`RESULT: PASS`、21 检查通过/0 失败、9/9 套件退出 OK、590 项通过 + 1 项自动 SKIP、0 失败、固定关键产物 9/9、engine verify OK**；tar.gz 与 zip 逐文件一致；`file://` 浏览器冒烟 17/17 通过；`start-studio.sh` HTTP 200 字节一致。原始输出见发布目录 `release/SELFCHECK.md`、`release/evidence/{selfcheck.json,browser-smoke.json,browser-smoke.png}`。

你的机器若 Python <3.10、缺 CMake/Ninja，则实跑总数少于 590 并明确 SKIP——报告照实写，不冒充全部通过。

## 4. 手工核验（不依赖脚本）

- **归档外层 SHA-256/字节**：用 `release/README.md` / `release/LATEST.json` 的值。macOS `shasum -a 256 …zip`；Linux `sha256sum`；Windows PowerShell `Get-FileHash … -Algorithm SHA256`。
- **包内逐文件**（在包根）：macOS `shasum -a 256 -c SHA256SUMS`（全 OK）；Linux `sha256sum -c SHA256SUMS`；Windows PowerShell 逐行：

  ```powershell
  Get-Content SHA256SUMS | ForEach-Object {
    $h,$p = $_ -split '  ',2
    $a = (Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToLower()
    if ($a -ne $h) { "MISMATCH $p" } else { "OK $p" }
  }
  ```

- `MANIFEST.json` 的 `fileCount`/`totalBytes` 与 `files[]` 每项 `path/bytes/sha256/section/origin/source/sanitized/executable`；`SHA256SUMS` 含 `MANIFEST.json`。

## 5. 测试套件表（未变更）

| 套件 id | cwd | 期望项数 | 工具 | 说明 |
|---|---|---:|---|---|
| `engine` | `engine/` | 299 | 无 | v1 117 + 红队 23 + GTest 159 |
| `hierarchy` | `hierarchy/` | 78 | 无 | 三层 overlay |
| `onboarding` | 包根 | 29 | 无 | DOORS 交接 |
| `doors` | 包根 | 44 | 无 | 合成 CSV/静态模板（非真实 DXL/DOORS） |
| `doors_sync` | `doors_sync/` | 48 | 无 | Python 协议原型（合成） |
| `doxygen` | `doxygen/` | 12 | 无 | catalog 工具 |
| `project_import` | 包根 | 26 | **CMake + Ninja**（实测 4.3.3/1.13.2） | 真实 configure+engine；缺任一工具 SKIP |
| `bridges_doxygen_xml` | 包根 | 27 | 无 | 源工作区 27/27；包内 `lab/adm/out`、`warnings.log`（原机绝对路径）不随包，1 项真实 ADM lab 回归由测试 `skipTest` 自动 SKIP → 26 通过 +1 SKIP；对桥模型 engine verify 仍 rc1 待适配 |
| `research_gtest` | `research/gtest/` | 28 | 无 | 研究原型 |

`verify_release.py` 的 `passedTests` 不含 SKIP；`complete(no skips)=false` 对包内 1 个 bridge SKIP 属预期。`scale_lab/tests` 不在上述 9 套件内（见 §7）。

## 6. 手动浏览器复核（自检脚本不做浏览器自动化）

自检脚本**不**启动浏览器（只探测环境）。请在真实桌面复核：
1. 浏览器打开解压后 `studio/dist/index.html`（`file://`）与 `http://127.0.0.1:4319/`：加载正常、Console 无 error；记录 OS/浏览器版本/窗口尺寸。
2. 对照 `INTRANET-TRIAL-GUIDE.md` §3：五项导航 **总览/追溯工作台/覆盖与缺口/证据报告/聚焦追溯**（旧“需求全景”不在）；总览统计 12/10/2 缺口 008,009/14/1 孤立 099/15/83.3%；点「聚焦追溯」→ 搜 `SSY-HLR-005`、`SSY-LLR-001`、`adm_alert_update`，看结果分页/空态；Enter 后看局部证据链（上下游、路径示例、关联代码）而不是全量图；点上下游/代码换焦点、刷新/后退前进验证 hash；点导入项目切三预设；证据报告导出 CSV（20 列、17 行、14 VALID_ANCHOR/2 GAP/1 ORPHAN）并试打印预览/另存 PDF。
3. **Safari rc2 真实复测尚未完成**：包内报告/截图是 rc1 历史（§6 记 rc1 的 U-02 Safari 打印 Partially Fixed 等，不等于 rc2）。请在 Safari 记录 rc2 实际结果；正式归档优先用 Chromium A4 PDF，勿把 Chromium PDF 当 Safari 实测。

> 打包机另用无头 Chromium 对解压副本做过 17 项 `file://` 冒烟（打开总览→五导航→追溯/缺口/报告→**聚焦追溯**（检索优先首屏，输入 `SSY-HLR-005` 有结果，Enter 显示局部证据链）→返回总览→导入项目；全程 console error 0/pageerror 0/外部请求 0）。这只是打包机冒烟，不替代现场浏览器。

## 7. `scale_lab` 规模实验室（rc2 新增；可选复现）

包内 `scale_lab` 是精简版：README、设计引用的精简基准 JSON（`scale_lab/build/benchmark-report.json`、`fixture-summary.json`、`index-manifest.json`、`ui-probe-report.json`、`legacy-full-dom-report.json`）、数据生成器 `scale_data/generate.py`、只读索引 `scale_index/*.py`、`tests/test_scale.py`、`tools/*.cjs`、`prototype/` 源码+预览（2MB）。**不含**大 fixture `build/trace-model.extended.json`(12,031,381 B)/`trace-model.json`(4,551,143 B)、`build/scale-index.sqlite3`(12,320,768 B) 及部分对照 PNG。`scale_lab/tests` 中依赖大 fixture 的 19 项在精简包内 `skipUnless` 自动跳过（不是 fail，不在默认 9 套件计分）。

如需复核 6k（在包根、解压副本内；会生成大文件到 `scale_lab/build/`，请用一次性副本；stdlib 数秒）：

```bash
python3 scale_lab/scale_data/generate.py --out-dir scale_lab/build     # 确定性生成；extended sha256 期望 61aaf554…d1b108（12,031,381 B）
python3 -m unittest discover -s scale_lab/tests -v                      # 期望 19/19 OK（生成 fixture 后）
# 可选基准/原型：见 scale_lab/README.md（索引 build/benchmark/只读查询；原型静态页）
```

`scale_lab` 的 6k 基准/原型是独立规模实验（合成夹具 seed 20261217，本机）；旗舰 QA 场景 S 32/32 由 Playwright route 注入大模型完成，均**不是真实项目/SLA/认证**。详见 `scale_lab/README.md`、`docs/design/scalable-trace-navigation.md`。不要将巨大 fixture 放进 `studio/dist` 或提交回源。

## 8. 常见问题

| 现象 | 处理 |
|---|---|
| `manifest.files` missing/sha mismatch | 解压不完整/传输损坏/解压工具改了字节（如强制换行）。用系统 unzip/资源管理器/7-Zip/tar 原样重新解压，核对归档外层 SHA。不要改清单 |
| `sha256sums.verify` mismatch | 同上；`SHA256SUMS` 覆盖 `MANIFEST.json` |
| `manifest.noUnexpectedFiles` 报文件 | 你/工具在包内加了文件；`verify` 忽略 `__pycache__`/`*.pyc`/`.DS_Store`，其它请移出包外再复核 |
| `tests.project_import` SKIPPED: missing cmake, ninja | 正常；该套件未执行，需自行安装受管 CMake+Ninja 再跑（脚本不自动装） |
| `tests.bridges_doxygen_xml` OK (skipped=1) | 预期：原机绝对路径 lab 未随包，1 项真实 ADM lab 回归自动 SKIP；26 项通过，SKIP 不计通过 |
| 其它 tests fail / `Ran N` 与表不同 | 保留 `--json-out` 与 stderr 摘要回传；确认 Python ≥3.10、完整解包、路径合法 |
| `python3: command not found` | Windows 用 `py -3`；确认 Python 3.10+ 在 PATH。没有 Python 仍可手工核哈希并打开静态 Studio |
| 端口 4319 被占 | `PORT=4320 sh tools/start-studio.sh`；Windows `set PORT=4320`；或直接 `file://` |
| `file://` 加载慢/功能异常 | `file://` 回退内嵌快照；优先用本地 HTTP 方式，记录浏览器/控制台错误 |
| 6k 场景在我这里怎么看不到 | dist 只带 24 demo；6k 是 QA 注入/`scale_lab` 基准，不在 dist 数据中。需要时按 §7 生成 scale_lab 大 fixture 复核 |
| rc2 Safari 打印是否修好？ | **未知/待复测**。包内 rc1 报告的 U-02 Partially Fixed 不是 rc2 结果；Chromium 276/276 不替 Safari。请现场记录实际预览/PDF |

## 9. 边界

- 自检只证明解压副本与清单/固定哈希一致、包内测试/冒烟可运行；不证明认证/适航，不证明未实测平台/浏览器/Safari、真实 DOORS/Doxygen/其他 CMake 版本可用。边界全文见 `RELEASE-NOTES.md` §4。
- `tools/verify_release.py` 为发布方新写 stdlib 脚本（未签名）；请同时按 `release/README.md`/`LATEST.json` 核对归档外层 SHA-256。rc2 的 `LATEST.json` 同时保留 rc1 历史归档信息（`history`/`versionState`）。
