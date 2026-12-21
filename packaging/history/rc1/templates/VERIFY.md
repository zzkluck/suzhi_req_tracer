# VERIFY — 校验、自检与复核

本包所有校验均为**纯 Python 标准库**（`tools/verify_release.py`），不联网、不安装工具、不修改包内容（除 `--json-out` 指定路径，或 Python 运行时在包内写 `__pycache__`——可用 `PYTHONDONTWRITEBYTECODE=1` 避免）。期望实际耗时：默认模式 < 5 秒；`--run-tests` 约 10–20 秒（视机器）。

## 1. 一条命令

```bash
# 在解压后的包根目录 ssy-traceweave-{{VERSION}}/
python3 tools/verify_release.py
# 完整自检（含 9 套 unittest）
python3 tools/verify_release.py --run-tests
# 机器可读输出 + 保存报告
python3 tools/verify_release.py --run-tests --json-out selfcheck.json
python3 tools/verify_release.py --json | head -40
# Windows: py -3 tools\verify_release.py ...
```

最后一行：`RESULT: PASS in X.XXs`（退出码 0）或 `RESULT: FAIL ...`（退出码 1）。常见检查行标记：`[ OK ]` / `[FAIL]` / `[WARN]` / `[SKIP]` / `[INFO]`。`[SKIP]` 仅用于**未执行**的可选套件（例如缺 CMake/Ninja 的 `project_import`），不会计入通过数；若你看到 SKIP，报告里请如实写"未执行"。

| 参数 | 说明 |
|---|---|
| （无） | 完整性 + 关键产物 + 环境探测 + `engine verify` 冒烟 |
| `--run-tests` | 追加运行 9 套包内 unittest，核对实际 `Ran N tests` 与期望项数，全部通过才 PASS |
| `--json` | 仅向 stdout 打印完整 JSON 报告 |
| `--json-out PATH` | 另存 JSON 报告（回传问题时可附） |
| `--timeout N` | 每套测试超时秒数，默认 300 |
| `--root PATH` | 指定包根（默认取脚本所在 `tools/` 的上一级） |
| `--help` | 帮助 |

退出码：`0` = 所有已执行检查通过（允许缺可选工具的 SKIP）；`1` = 任一完整性/关键产物/冒烟/已执行测试失败。Python < 3.8 无法运行脚本；组件代码与测试需要 **Python ≥ 3.10**（实测 3.14.6）。低于 3.10 时完整性仍可核对，但测试会标 SKIP（不会算通过）。

## 2. 脚本检查什么

1. **Python 版本**：完整性脚本需 ≥ 3.8；组件测试需 ≥ 3.10（实测 3.14.6；其他版本请记录）。
2. **MANIFEST.json**：schema/name/version；`fileCount`、`totalBytes` 与 `files[]` 一致；逐文件核对路径安全（相对、无 `..`）、存在、字节数、SHA-256；检测清单外的意外文件（忽略 OS 生成的 `.DS_Store`/`Thumbs.db` 与 Python 运行时 `__pycache__`/`*.pyc`）。
3. **SHA256SUMS**：按 `<64位hex>  <相对路径>` 核对全部条目，必须恰好覆盖 `files[]` 全部文件 + `MANIFEST.json`（`SHA256SUMS` 自身除外）。这样 MANIFEST 本身也被摘要固定。
4. **关键产物 pin**：`tools/verify_release.py` 内 `PINNED_KEY_ARTIFACTS` 固定了 `studio/dist/index.html`、四个 Studio 模型、VSIX、`delivery-report.html`、`engine/build/demo/trace-model.json`、`web/dist/index.html` 的 SHA-256（与 `RELEASE-NOTES.md` §2 一致）；逐项比对实际文件。可发现"清单与文件一起被误替换"之外的版本错配；故意篡改清单+文件仍可绕过同一归档内的自校验——所以请同时核对**归档本身**的 SHA-256（见 §3）。
5. **内容事实冒烟**：`trace-model.json` 的 `schemaVersion=traceweave/v1`、`demo=true`、stats 精确等于 `{requirements:12, covered:10, gaps:2, coveragePct:83.3, validLocations:14, orphanReferences:1, totalAnnotations:15, issues:1}`；extended 的 `hierarchy` 为 `traceweave.hierarchy/v1`、3 层/24 需求/25 链接；旗舰 HTML 含「总览/追溯工作台/覆盖与缺口/证据报告/需求全景/导入项目/SSY-LLR-008/SSY-LLR-099」标记且无 `http(s)://` 的 `src`/`href` 远程引用。
6. **环境探测（只读，不安装）**：OS/架构、Python 版本；`cmake/ninja/doxygen/node/npm/git` 是否存在及版本；系统里可探测到的浏览器名称（探测不到不影响 PASS）。**脚本绝不自动安装任何工具或下载任何东西。**
7. **引擎冒烟**：以子进程运行 `python -m traceweave_engine verify --model engine/build/demo/trace-model.json`（`PYTHONPATH` 指向包内 `engine/`，`PYTHONDONTWRITEBYTECODE=1`），要求退出 0 且 stdout 含 `OK`。
8. **`--run-tests` 套件**（每套用当前 Python 解释器 + 包内 `PYTHONPATH`，cwd 为对应子目录；检查退出码 0 **且**实际 `Ran N tests` 等于期望）：

| 套件 id | 目录 | 期望项数 | 外部工具要求 | 说明 |
|---|---|---:|---|---|
| `engine` | `engine/` | **299** | 无 | v1 117 + 红队回归 23 + GTest 域 159 |
| `hierarchy` | `hierarchy/` | **78** | 无 | 三层 overlay |
| `onboarding` | 包根 | **29** | 无 | DOORS 交接/项目接入 |
| `doors` | 包根 | **44** | 无 | CSV/静态模板（**非真实 DXL/DOORS**） |
| `doors_sync` | `doors_sync/` | **48** | 无 | Python 协议原型（合成） |
| `doxygen` | `doxygen/` | **12** | 无 | catalog 工具 |
| `project_import` | 包根 | **26** | **CMake + Ninja 在 PATH**（实测 CMake 4.3.3、Ninja 1.13.2） | 真实 configure + engine；缺任一工具 → SKIP |
| `bridges_doxygen_xml` | 包根 | **27** | 无 | 桥自身测试；**对桥模型 engine verify 仍 rc1，未适配**。包内 `lab/adm/out` 与 `lab/adm/warnings.log` 含原机绝对路径未随包，1 项真实 ADM 实验回归由测试自身 `skipTest` 自动跳过（`Ran 27 tests, OK (skipped=1)`；生效 26 通过）。源工作区 27/27 |
| `research_gtest` | `research/gtest/` | **28** | 无 | 研究原型 |

合计：**核心无工具 6 套 = 510**；+ `project_import` = **536**；+ `bridges_doxygen_xml` 与 `research_gtest` = **591**。本包 rc1 在打包方干净解压副本上实跑：**9/9 套件退出 OK、590 项通过 + 1 项自动 SKIP、0 失败**（SKIP 为 `bridges_doxygen_xml` 中依赖原机绝对路径实验 XML 的 1 项；`tests.totals.passedTests` 不把 SKIP 计为通过，`complete(no skips)=False` 属预期；源工作区 591/591）。记录见发布目录 `release/SELFCHECK.md`。你的机器上若 Python < 3.10 或缺 CMake/Ninja，则实跑总数会进一步少于 590，报告会明确 SKIP 原因——**不要把它说成全部通过**。

## 3. 手工核验（不依赖自检脚本时）

- **归档外层哈希**（拿到 zip/tar.gz 后先做）：比较 `release/README.md`、`release/LATEST.json` 中给出的 SHA-256/字节数。
  - macOS `shasum -a 256 ssy-traceweave-{{VERSION}}.zip`；Linux `sha256sum ssy-traceweave-{{VERSION}}.zip`；Windows PowerShell `Get-FileHash .\ssy-traceweave-{{VERSION}}.zip -Algorithm SHA256`。
- **包内逐文件哈希**（解压后在包根）：
  - macOS：`shasum -a 256 -c SHA256SUMS`（全部 `OK`）
  - Linux：`sha256sum -c SHA256SUMS`
  - Windows PowerShell（逐行示例）：

    ```powershell
    Get-Content SHA256SUMS | ForEach-Object {
      $h,$p = $_ -split '  ',2
      $a = (Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToLower()
      if ($a -ne $h) { "MISMATCH $p" } else { "OK $p" }
    }
    ```

- **文件数/字节**：`MANIFEST.json` 的 `fileCount`、`totalBytes`；`items` 每项有 `path/bytes/sha256/section/origin/source/sanitized/executable`。
- 包内 `SHA256SUMS` 覆盖 `MANIFEST.json`，`MANIFEST.json` 的 `files[]` 覆盖其余文件（`SHA256SUMS` 自身除外）。

## 4. 手动浏览器复核（自检脚本不做浏览器自动化）

自动自检**不**启动浏览器；请在真实桌面手动确认（脚本环境探测会列出发现的浏览器）：

1. 用默认浏览器直接打开解压后的 `studio/dist/index.html`（`file://`）→ 能加载、无白屏；打开开发者工具 Console 无 error（可截首屏图）。再按 `START-HERE.md` 用 `http://127.0.0.1:4319/` 方式复核。
2. 对照 `INTRANET-TRIAL-GUIDE.md` §2–§3 核对：五项导航（总览/追溯工作台/覆盖与缺口/证据报告/需求全景）+「导入项目」；统计 12/10/2 缺口(008,009)/14/1 孤立(099)/15/83.3%；点击需求全景（rc1 为四列 24 节点原型演示，**不代表 5k–6k 规模能力**；规模版在 rc2，不随本包）、打开导入项目切换三预设；证据报告导出 CSV（20 列、17 行、14 VALID_ANCHOR/2 GAP/1 ORPHAN）并试打印预览（独立用户报告 §6 已在真实 Safari 定向复测：**U-02 Partially Fixed**——竖排已修、单列可读，3 页分页仍待优化，且未实际打印/另存 PDF；请现场补实际打印/另存结果，见 RELEASE-NOTES §4）。
3. 可选：`web/dist/index.html` 备选基线；VSIX 安装见 INTRANET-TRIAL-GUIDE §5。

> 打包时已用无头 Chromium 的 Playwright 对新解压副本额外做过 `file://` 冒烟（五导航、需求全景、项目导入、统计、0 console error），结果见 `release/SELFCHECK.md`。这不能替代你现场所用浏览器的实测。

## 5. 常见问题

| 现象 | 处理 |
|---|---|
| `RESULT: FAIL`，`manifest.files` 报 missing/sha mismatch | 解压不完整/传输损坏。重新完整解压（Windows 注意路径过长/杀软隔离），必要时重新拷贝归档并核对归档 SHA-256。不要改清单 |
| `sha256sums.verify` 报 mismatch | 同上；或解压工具改动了文件（例如强制 CRLF 转换）。请用系统 unzip/资源管理器/7-Zip/tar 原样解压，不要用会改行尾的编辑器"另存" |
| `manifest.noUnexpectedFiles` 报某个文件 | 你或工具在包内新增了文件；`verify` 会忽略 `__pycache__`/`.pyc`/`.DS_Store`，其他新文件请先移到包外再复核（不要直接忽略） |
| `tests.project_import` = `SKIPPED: missing external tool(s): cmake, ninja` | 正常。本机没有所需工具，该套件未执行；不是失败也不是通过。可安装受管的 CMake+Ninja 后重跑（脚本不会自动装） |
| `tests.*` fail、`Ran N tests` 与期望不同 | 保留 `--json-out` 输出与 stderr 摘要，按 `INTRANET-TRIAL-GUIDE.md` §10 回传；先确认 Python 版本 ≥ 3.10、路径未含会破坏相对路径的字符、完整解包 |
| `python3: command not found` | Windows 试 `py -3`；macOS/Linux 确认 Python ≥ 3.10 在 PATH。没有 Python 仍可手工核对哈希并打开静态 Studio，但 CLI/测试需要它 |
| 端口 4319 被占用 | `PORT=4320 sh tools/start-studio.sh`（脚本读取 `PORT`）；Windows `set PORT=4320` 后运行 `tools\Start-Studio.cmd`；或直接用 `file://` 打开 |
| 双击 index.html 有功能缺失/模型读不到 | `file://` 自动回退内嵌快照；请改用本地 HTTP 方式确认完整行为。若仍异常，记录浏览器/控制台错误回传 |
| 中文显示为乱码（Windows 旧 cmd） | 终端代码页问题；可用 Windows Terminal 或 PowerShell，`chcp 65001`；不影响自检 PASS/FAIL 判定（脚本输出为 ASCII 关键词） |

## 6. 边界

- 自检只能证明"这份解压副本与清单/固定哈希一致且可运行包内测试"，不证明产品认证、不证明未实测平台/浏览器通过、不证明真实 DOORS/Doxygen/CMake 其他版本可用。其余见 `RELEASE-NOTES.md` §4。
- `tools/verify_release.py` 为发布方新写的 stdlib 脚本（未签名）；请同时用 `release/README.md`/`LATEST.json` 的归档 SHA-256 或你的受控传输校验确认归档完整。
