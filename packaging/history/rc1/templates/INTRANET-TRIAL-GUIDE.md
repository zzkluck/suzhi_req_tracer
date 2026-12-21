# 内网实测指南 — SSY TraceWeave `{{PACKAGE_NAME}}`

> 给**内网实测人员/用户**：把这包拿进隔离内网后，按本文从解压校验走到核心路径试用、可选扩展/CLI/DOORS/Doxygen，并用统一模板回传结果。  
> 这是 **{{LABEL}}** 的试用，不是认证发布。**只用包内合成演示数据**；不要连接生产 DOORS，不要填真实项目/客户数据，不要带出任何 token/cookie/本机账号信息。

预计时间：必做 §1–§4 约 20–30 分钟；可选 §5–§8 每项 10–20 分钟。带图、可打印的图文版见包根 `DEPLOYMENT-AND-USAGE-GUIDE.html`（本文为详细文本版，二者互补）。

> **版本提示（rc1 / rc2）**：本指南对应第一版可交付内网试用候选 `ssy-traceweave-0.1.0-rc1`（旗舰构建 `257101b1…`/QA 247）。**rc1 的「需求全景」是四列 24 节点原型演示视图（TOP4/HLR8/LLR12、3 层 25 链接），仅验证该规模，不支撑 5,000–6,000 需求全量铺图/导航**。面向 5k–6k 的「检索优先 + 聚焦局部证据链」由并行开发的 rc2 交付并用 6k 合成规模验证，**不在本包内**；现场不要把 rc1 全景当规模化能力验收。rc1 定稿后冻结不覆盖，rc2 另名。

---

## 1. 接收、解包与完整性（必做）

**拿到两个文件**：`ssy-traceweave-{{VERSION}}.zip`（主推，Windows/macOS/Linux 通用）与 `ssy-traceweave-{{VERSION}}.tar.gz`（macOS/Linux 备选）。二者内容相同，任选其一。

1. 先核对**归档文件本身**的 SHA-256 与字节数（值见交付消息/`release/README.md`/`release/LATEST.json`）：
   - Windows PowerShell：`(Get-FileHash .\ssy-traceweave-{{VERSION}}.zip -Algorithm SHA256).Hash.ToLower()`
   - Windows cmd：`certutil -hashfile ssy-traceweave-{{VERSION}}.zip SHA256`
   - macOS：`shasum -a 256 ssy-traceweave-{{VERSION}}.zip`
   - Linux：`sha256sum ssy-traceweave-{{VERSION}}.zip`
2. **完整解压**到普通本地目录（不要只拖出单个 HTML）：
   - Windows：资源管理器右键「全部解压缩」，或 7-Zip；如遇路径过长，解到短目录如 `C:\tw\`。也可 `tar -xf ssy-traceweave-{{VERSION}}.zip -C C:\tw\`（Win10+ 自带 tar）。
   - macOS/Linux：`unzip ssy-traceweave-{{VERSION}}.zip -d ~/tw-trial` 或 `tar -xzf ssy-traceweave-{{VERSION}}.tar.gz -C ~/tw-trial`
   - 解出顶层目录 `ssy-traceweave-{{VERSION}}/`。
3. 在解出的包根目录运行**包内自检**（推荐；纯标准库，不联网、不安装任何东西）：

   ```bash
   python3 tools/verify_release.py            # Windows: py -3 tools\verify_release.py
   # 可选，跑全部 9 套单元测试（约十多秒；缺 CMake/Ninja 时 project_import 自动 SKIP）：
   python3 tools/verify_release.py --run-tests --json-out selfcheck.json
   ```

   期望最后一行 `RESULT: PASS`；`--run-tests` 期望：全工具具备时 `Tests: 591 passed / 591 expected if all suites run`、`suitesFailed=0 suitesSkipped=0`。如看到 `SKIP` 表示该套件未执行（不是通过），看输出原因。**没有 Python** 时可先手工校验文件哈希：macOS `shasum -a 256 -c SHA256SUMS`；Linux `sha256sum -c SHA256SUMS`；Windows PowerShell 可按 `SHA256SUMS` 逐行 `Get-FileHash`（或用 Python）。没有 Python 也能打开纯静态 Studio，但 CLI/测试/自检需要 Python ≥ 3.10。
4. 把 `selfcheck.json`、`python --version`、OS 版本记到回传结果里。

> 常见问题：`RESULT: FAIL` 若为 `sha256 mismatch`，说明解压不完整或归档传输损坏——重新完整解压/重新拷贝归档，不要继续用该副本；若为 `tests.*` 失败，保留输出按 §10 回传。不要为了让校验通过而修改 `MANIFEST.json`/`SHA256SUMS`。

---

## 2. 打开旗舰 Studio（必做）

1. **方式 A（最简）**：文件管理器双击 `studio/dist/index.html`，用系统默认浏览器打开。它是单文件应用，`file://` 下自动使用内嵌模型快照。
2. **方式 B（HTTP，推荐用于完整回归）**：包根目录执行其一：
   - Windows：双击 `tools\Start-Studio.cmd`，或 `py -3 -m http.server 4319 --bind 127.0.0.1 --directory studio\dist`
   - macOS/Linux：`sh tools/start-studio.sh`，或 `python3 -m http.server 4319 --bind 127.0.0.1 --directory studio/dist`
   - 浏览器打开 <http://127.0.0.1:4319/>；结束按 Ctrl+C。**仅监听 127.0.0.1，无外网/后端请求**；若页面加载失败，确认在包根执行且 `studio/dist/index.html` 存在。
3. 先确认页面可正常加载：无白屏/无错误提示；浏览器控制台（F12）应无 error。记录：OS、浏览器名+版本、包版本、打开方式（file:// 或 http://）、窗口尺寸。

**旗舰应见基线**（总览首屏）：

- 顶部五项主导航：**总览 / 追溯工作台 / 覆盖与缺口 / 证据报告 / 需求全景**；右上「导入项目」。
- 顶部/全景注意：**rc1 的「需求全景」是刻意缩小的 24 节点四列原型演示（3 层、24 条需求、25 条链接）**，只验证表达与小数据交互，不是面向数千条需求的规模方案；不要把 5,000–6,000 条真实/合成需求灌进来考核它（大规模「检索优先+聚焦局部证据链」界面在 rc2，未随本包）。
- 统计：**12 条 LLR、10 条已锚定、2 条缺口（SSY-LLR-008、SSY-LLR-009）、14 个有效代码位置、1 条孤立引用（SSY-LLR-099 → `src/adm_health.c:42`）、15 条标注、声明覆盖率 83.3%**。页面上应有"标注覆盖率不等于验证覆盖/非适航证据"类免责声明，不要把它当验证结论。
- 样本是合成 ADM 大气数据监控器，`demo:true`，模型生成时间 `2026-12-17T04:53:14Z`。

---

## 3. 五个核心路径（必做；逐项打勾并记录异常）

> 不要求记住所有细节，重点看「能否看懂、能否完成、结果是否与说明一致」。遇到问题不要只写"不好用"——记录点击/键盘步骤、期望、实际、截图（§10）。

### T1 · 总览与免责声明
- 确认统计与 §2 基线一致；筛选/搜索（如有）能工作；点「查看缺口/需要关注」能进入对应需求。
- 检查页面是否把"标注覆盖率/证据视图"和"验证结论"区分清楚；发现 cualquier 夸大为"验证通过/认证"的文案请记为问题。

### T2 · 追溯工作台（双向追溯）
- 进入「追溯工作台」；在左侧需求列表选 **SSY-LLR-005**（`adm_alert_update`）：应能看到它对应多个代码位置/锚点，切换第 1/第 2 个锚点时代码面板与高亮随之变化（`src/adm_alert.c` 附近，第二锚点约 L91）。
- 点击代码中的 `@satisfies SSY-LLR-…` 标注/需求编号，应跳到对应需求；在需求搜索框输入 `SSY-LLR-001`、`SSY-LLR-008` 与不存在的编号，检查命中/空态。
- 按 `Ctrl+K` / `⌘K` 打开命令面板，搜「全景」「上游」「导出」，确认能出现对应动作并能跳转。

### T3 · 覆盖与缺口（不伪造实现）
- 进「覆盖与缺口」（或从总览点缺口）：找到 **SSY-LLR-008** 与 **SSY-LLR-009**；进入工作台时应明确显示"缺口/无代码证据"的空态与说明，**不能**伪造代码锚点或把空态显示为已实现。
- 找到孤立引用 **SSY-LLR-099**（`src/adm_health.c:42`，`adm_fault_count_clear`）：应标为未知/孤立引用并给出解释，不当作正式需求。

### T4 · 证据报告：CSV 导出与打印
- 进入「证据报告」：展开需求—锚点矩阵，检查 12 条 LLR 与 14 有效锚点/2 缺口/1 孤立引用的呈现。
- 点「导出追溯矩阵 CSV」，允许浏览器下载，打开下载文件检查：**表头 20 列，17 条数据行，每行严格 20 个字段**；应为 **14 条 VALID_ANCHOR + 2 条 GAP_NO_CODE_ANCHOR（SSY-LLR-008/009，缺口行 `row_class` 正确、`note` 为说明文本）+ 1 条 ORPHAN_REFERENCE**。包内参考产物：`studio/qa-artifacts/exported-trace-matrix.csv`（5,978 B）。
- **打印**：在**你的浏览器**打印预览或另存 PDF，选 A4 纵向。自动化已验证无头 Chromium 的 A4 2 页 PDF（`studio/qa-artifacts/evidence-report-A4.pdf`）及 WebKit-safe 版式截图；独立用户报告 §6 已在真实 Safari 对修复版做定向复测：**U-02 判定 Partially Fixed**——右栏竖排/跨页错乱已消除，来源与校验为全宽单列可读，但 3 页分布不均（第 1 页约上 1/3 后大片留白、第 2 页挤完全部表格+来源、第 3 页仅一行页脚），且只看了系统打印预览、**未实际打印/另存 PDF**。请在你现场继续验证实际打印/另存 PDF 的版式与分页（含 12 个来源文件与完整 DOORS SHA-256 是否可抽取、是否出现竖排单字）；附实际预览截图或 PDF（不要只写"正常"）。Firefox/Edge 也请记录结果。
- 若 CSV 行数与表头不符、缺口行错列，或打印出现竖排单字：这属于已知历史缺陷类别（最终 QA 已在 Chromium 回归修复），请保留**实际下载的 CSV/PDF** 与浏览器版本回传。

### T5 · 需求全景（rc1 原型演示：三层 24 节点；不代表 5k–6k 规模能力）
- 点顶部「需求全景」（也可从总览的全景入口）：应显示 **3 层、24 条需求、25 条层间链接**（TOP 4 / HLR 8 / LLR 12；含 1 处层间缺口）；检查多父/多子关系、全路径展开、搜索筛选、键盘可达，以及缺口/孤立节点的空态说明。**rc1 仅以这 24 节点验证原型表达/小规模交互**；面向 5,000–6,000 需求的检索优先/局部证据链版本（rc2）尚未交付，本项不作为大规模性能/可观测性验收。
- 从全景选中一条需求应能联动进入追溯工作台并保持上下文；返回后筛选是否保留记录下即可（不同版本可能不同）。

### T6 · 项目导入（预计算快照，本地处置）
- 点「导入项目」：有三个配置 **adm-core / adm-ext-diag / adm-with-tests**。逐个切换，查看各自纳入/排除的文件范围与说明。
- 在 **adm-ext-diag** 中把 `SSY-LLR-013` 标为「真新增候选（待回填 DOORS）」类处置，检查右侧 Proposed/候选清单即时出现，并导出候选 CSV 查看内容；然后切去总览/证据报告/需求全景再回「导入项目」、以及刷新页面，观察本地草稿/处置是否保留（历史缺陷 U-03 类别：不保留属已修回归项，若丢失请记录）。提示：这只是**本机草稿/未写回 DOORS**，界面应清楚说明，不要误当已批准。
- 参考产物：`studio/qa-artifacts/proposed-candidates-adm-ext-diag.csv`、`onboarding/build/demo/`、`project_import/build/demo/`。**界面导入只读预计算快照，不会在本机执行真实 CMake。**

> 以上 T1–T6 对应 `studio/README.md` §3 的最终 247 项 QA 场景（A–N）；完整断言列表见 `studio/qa-artifacts/qa-report.json`。你无需逐条复演 247 项，但请覆盖这六条主路径并在回传中标明浏览器差异。

---

## 4. 记录现场环境（与 §3 同步填写）

| 项 | 你的值 |
|---|---|
| 包版本 / 归档名 / 归档 SHA-256 | |
| 解压方式与目录（是否出现乱码/路径过长/文件缺失） | |
| OS 版本（含位数） / 架构 | |
| Python 版本（`python3 --version` 或 `py -3 --version`） | |
| 浏览器名 + 版本（主测） / 其他已试浏览器 | |
| 窗口尺寸（如 1440×900 / 1280×800 / 390×844 模拟） | |
| 打开方式（file:// 双击 或 http://127.0.0.1:4319/） | |
| `verify_release.py` 结果（含 `--run-tests` 的统计/跳过） | |
| 是否离线/气隙环境（有无外网） | |

---

## 5. VS Code 扩展（可选，建议试）

1. 前提：已安装 VS Code ≥ 1.85，`code` 命令在 PATH（或 VS Code 内「扩展… → 从 VSIX 安装…」选择文件）。
2. 安装：`code --install-extension vscode-extension/dist/ssy-traceweave-shell-0.1.0.vsix`（Windows 路径用反斜杠）。预期提示 `traceweave-local.ssy-traceweave-shell@0.1.0` 安装成功。
3. 打开示例工作区：VS Code → 文件 → 打开文件夹 → `vscode-extension/demo-workspace`。预期：状态栏显示类似 `SSY Trace · 10/12 已锚定 · 2 缺口 · 1 孤立引用`；打开 `src/adm_input.c` 等文件可见 CodeLens/链接（如 `SSY-LLR-001 · 查看低级需求`、隔离引用 099 的 warning）；点 CodeLens 打开只读需求卡片/总览 Webview，展示证据、缺口、孤立引用。
4. 观察：不做修改也能用；修改源文件不会重新解析需求；切换窗口/重载后面板不持久（已知边界）。可试 `SSY-LLR-099` 的孤立工具提示。
5. 卸载：`code --uninstall-extension traceweave-local.ssy-traceweave-shell`（回滚见 §11）。
6. 已知：仅在 VS Code 1.151.0 macOS arm64 上验证；webview 内真实鼠标点击未自动化，其他版本/OS 请如实记录差异。

---

## 6. Python CLI 冒烟（可选）

在包根目录执行（Windows PowerShell 用 `$env:PYTHONPATH="engine"`；cmd 用 `set PYTHONPATH=engine` 后再执行；或直接跑 `tools/verify_release.py` 已覆盖第一项）：

```bash
# 1) 引擎自检最终演示模型（应输出 OK: ... 且退出 0）
PYTHONPATH=engine python3 -m traceweave_engine verify --model engine/build/demo/trace-model.json

# 2) 导出追溯矩阵 CSV 到临时目录（包内别写脏；用你自选的临时目录）
mkdir -p "$HOME/tw-trial-out"
PYTHONPATH=engine python3 -m traceweave_engine export-csv --model engine/build/demo/trace-model.json --out "$HOME/tw-trial-out/trace-matrix.csv"

# 3) 三层 overlay 校验 + 关联查询（可选）
PYTHONPATH=hierarchy python3 -m tw_hierarchy verify --model hierarchy/build/demo/trace-model.extended.json --base-model engine/build/demo/trace-model.json
PYTHONPATH=hierarchy python3 -m tw_hierarchy related --model hierarchy/build/demo/trace-model.extended.json --id SSY-HLR-005

# 4) 全部 9 套本地单测汇总（最省事）
python3 tools/verify_release.py --run-tests --json-out selfcheck.json
```

看 `engine/README.md` 可试 `build`/`export-html` 等更多命令；`--help` 查看参数。预期：engine 测试 299、hierarchy 78、onboarding 29、doors 44、doors_sync 48、doxygen 12、project_import 26（需 CMake+Ninja）、bridges 27（桥自身）、research gtest 28。

---

## 7. CMake 示例与自导入（可选；需要本机 CMake + Ninja）

**先确认工具**：`cmake --version` 与 `ninja --version`。已验证组合：CMake 4.3.3 + Ninja 1.13.2（macOS arm64）；其他版本请记录结果，不作保证。

- **UI 路径**（无需本机 CMake）：直接做 §3 T6，消费的是 `project_import/build/demo/` 的预计算快照。
- **只读查看已有真实产物**（不运行 CMake）：打开 `project_import/README.md`、`project_import/verification/SUMMARY.md`、`project_import/build/demo/scan-*.json`、`evidence-*.traceweave.json`、`onboarding-demo.json`，核对三个预设范围/统计差异。
- **亲自跑真实 scan**（**会执行 `cmake` configure，即会执行示例 `CMakeLists.txt`；只对包内合成示例，且在隔离临时目录/专用无凭证环境进行**）：

  ```bash
  # 在包根；输出写到包外临时目录，构建缓存也放包外临时目录
  PYTHONPATH=project_import python3 -m traceweave_import \
    --source examples/cmake-adm --preset adm-ext-diag \
    --build-dir "$HOME/tw-trial-out/cmake-work-ext" \
    --out "$HOME/tw-trial-out/scan-ext.json" \
    --generated-at 2026-11-18T00:00:00Z
  ```

  预期退出 0，生成与 `project_import/build/demo/scan-adm-ext-diag.json` 同构的 scan（纳入/排除范围见 README；adm-with-tests 的测试文件应被列为 excluded）。再用 evidence 生成模型（可选）：

  ```bash
  PYTHONPATH=project_import python3 -m traceweave_import.evidence \
    --scan "$HOME/tw-trial-out/scan-ext.json" --source examples/cmake-adm \
    --engine-dir engine --engine-config engine/demo/adm.traceweave.json \
    --generated-at 2026-11-18T00:00:00Z \
    --out "$HOME/tw-trial-out/evidence-ext.traceweave.json"
  ```

- 不想手打：`python3 tools/verify_release.py --run-tests` 会自动跑 `project_import` 的 26 项真实 CMake 测试；缺 CMake 或 Ninja 时会明确显示 `SKIPPED: missing external tool(s)`。

---

## 8. DOORS 侧模板与 Doxygen 1.18（可选，均为未实机研究/参考路径）

> 这两块**没有经过真实产品实机验证**，不是本次试用通过与否的门槛，也不构成生产承诺。不要在有真实项目权限的机器上直接试验。

### 8.1 DOORS（需要 Windows + 有权限的 DOORS 客户端，仅合成/副本）
- 包内 `doors/*.dxl` 是**只读参考模板**，未在真实 DOORS 编译/运行；`doors_sync/windows/ExportAgent.ps1`、`ExportAgent.config.sample.json`、`task-schedule.template.xml` 是模板，未在 Windows 执行。
- 若现场有低权限测试环境：使用**合成/副本 DOORS 模块**与**最低权限只读账号**，参照 `doors/README.md`、`doors/README-multilevel.md`、`doors_sync/README.md` 与 `docs/proposal/01-doors-integration.md`、`08-automated-doors-snapshot-sync.md` 手工导出 CSV（不修改/不回写 DOORS；不把 DXL 当已验证产物）；把导出的 CSV 放到包外临时目录，必要时用 `doors/validate_llr_csv.py` / `doors/validate_trace_links_csv.py`（名称以目录实际文件为准）与 `doors_sync` Python 原型做格式/协议检查。**不得**在真实生产模块执行未经验证的 DXL，不要安装/运行未审计的 PowerShell 脚本。
- 回传：Windows/DOORS 版本、DXL 文件哈希、执行方式、原始错误/输出、是否成功；如果不具备环境，直接记录"未测（无可用 DOORS 环境）"即可。

### 8.2 Doxygen 1.18（需自备官方二进制；包内不含）
- 包内不附带 Doxygen 可执行文件/下载缓存；`doxygen/lab*` 与 `bridges/doxygen_xml/lab` 是研究环境已跑出的证据。现场如要复跑：从官方渠道获取 Doxygen 1.18.x，放到**包外**工具目录并自行确认来源/哈希；按 `doxygen/README.md` 用模板生成/比对，或读 `bridges/doxygen_xml/README.md` 了解 XML 桥的用法与边界。
- **已知未完成**：`bridges/doxygen_xml` 27 项自身测试通过，但对桥模型运行 `engine verify` 仍返回 rc1（字段待适配）；所以它当前只能作为研究/验证素材，不要当成完整的生产 Doxygen 追溯链路，也不要把 rc1 当通过。记录你的 Doxygen 版本、命令与结果即可。

---

## 9. 可选：看离线报告与文档

- `delivery-report.html` / `delivery-report/preview-print.pdf`：离线交付评审报告。**注意它是 14:27 的历史快照**（报告正文仍写 Studio QA 121/121，未涵盖之后的 CMake 导入/DOORS 同步）；最终状态以 `RELEASE-NOTES.md` 与 `studio/README.md`（247/247）为准。报告本身可作为交付叙事/边界说明阅读。
- `docs/proposal/`：00–08 提案/设计；`docs/qualification/`：DRAFT/TEMPLATE 资格方法学，**不是资格通过**；`docs/verification/`：红队/适配说明；`docs/usability/`：独立用户试用完整报告（§1–§5 旧构建首次观察 + **§6 修复版定向复测**，15:16–15:53 CST，对象即本包 257101… 构建；定向非全量；Safari 打印 Partially Fixed）；`docs/design/`、`docs/operations/`、`docs/screenshots/`。索引见 `docs/README.md`。

---

## 10. 问题与结果采集模板（请回传）

建议每个问题一段（可复制到表格/文本）：

| 字段 | 填写说明 |
|---|---|
| 问题 ID / 发现时间 | 如 Q-01 / 2026-12-17 16:05（含时区） |
| 严重度 | P0 阻塞/错误结果；P1 主要路径受阻或结果不可用；P2 明显摩擦；P3 建议 |
| 环境 | OS+版本、浏览器/VS Code 版本、包版本 `{{VERSION}}`、归档 SHA-256 前 12 位、打开方式（file:// 或 http） |
| 路径/步骤 | 从哪开始，逐次点击或按键（T1–T6 编号；键盘/鼠标）；是否刷新/后退 |
| 期望 | 你按界面/说明预期看到什么 |
| 实际 | 实际看到什么（数字、文案、空态、是否丢状态等） |
| 证据 | 截图文件名、导出的 CSV/PDF 文件名、控制台 error 文本、`selfcheck.json`；放在回传附件单独目录，重命名避免本机用户名/邮箱 |
| 可复现性 | 每次/偶发/仅一次；刷新后是否仍复现 |

**结果汇总模板**：

```
包版本: {{VERSION}}   归档SHA-256(前16):                日期/时区:
实测环境: OS / 架构 / Python / 浏览器(主测+其他) / 是否纯离线:
§1 归档校验: 通过/失败(详情)   包内 verify_release.py: PASS/FAIL    --run-tests: N passed, X skipped, Y failed
§3 核心路径: T1 总览 [通过/问题]  T2 工作台 [...]  T3 缺口 [...]  T4 报告/CSV/打印 [...]  T5 全景 [...]  T6 导入 [...]
§5 VSIX: 安装成功/失败 / 观察(状态栏、CodeLens、卡片) / 是否试过卸载
§6 CLI: verify 输出末行 / export-csv 结果 / 其他
§7 CMake: 是否安装 cmake/ninja 及版本 / scan 成功? / 错误原文
§8 DOORS/Doxygen: 是否具备环境(是/否)；若未测写"未测-原因"；若测附原始输出与版本
问题列表: (按 §10 表)
总体结论: 可进入下一轮实测 / 需修复后重试 / 阻塞（一句话理由）
```

**回传包（不要包含敏感信息）**：本模板 + `selfcheck.json` + 问题截图/导出文件（重命名去除个人路径）+ 控制台日志。不要把整机目录、浏览器 profile、cookie、token 或真实项目文件打包回传。发送给交付对接人（由主智能体/项目联系人指定渠道）。

---

## 11. 停止、回滚与清理

- 停本地服务器：在运行 `start-studio.sh`/`Start-Studio.cmd`/`http.server` 的终端按 `Ctrl+C`；关闭浏览器标签即可。
- 卸载 VS Code 扩展：`code --uninstall-extension traceweave-local.ssy-traceweave-shell`；如用图形界面安装，在扩展面板卸载。
- 删除解压目录 `ssy-traceweave-{{VERSION}}/` 与你在 `~/tw-trial-out`（或自选目录）生成的 CSV/scan/PDF/截图等试用产物；清空下载目录里的试验导出文件。
- 本包不写注册表/系统目录、不装服务/驱动、不联网、不发遥测；VS Code 扩展仅安装到你的用户扩展目录（可一键卸载）。若在隔离机测试，按你们内网规定在测试后清除/重置该机器上的试用副本与产物。
- 回滚版本：删除本包目录即可；不影响其他系统配置。

---

## 12. 安全与数据边界（请遵守）

- 只使用包内合成数据（ADM 合成演示、合成 GTest/DOORS 样本），不要将真实 DOORS 模块、真实源码仓库、真实姓名/邮箱/主机名写入报告或截图。
- 不要向页面输入任何真实凭证/token；本包不需要登录、没有后端、没有遥测/外联（自检脚本同样不联网、不安装工具）。
- CMake 真实扫描会执行示例的 `CMakeLists.txt`/工具链探测：只在隔离临时目录/专用无凭证环境对包内合成示例运行；优先用预计算快照或 `--from-existing-reply` 离线模式。
- 不要执行未经你们组织批准的 DXL/PowerShell；`doors_sync/windows` 与 `doors/*.dxl` 仅为未实机模板。
- 发现包中疑似含本机用户路径、密钥、cookie/token 或非合成数据：停止使用并立即反馈交付对接人（预期为 0；打包已扫描并脱敏）。
