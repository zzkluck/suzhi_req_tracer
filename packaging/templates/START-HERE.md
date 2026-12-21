# SSY TraceWeave 溯织 · 内网试用包 {{VERSION}} — 从这里开始

> {{LABEL}} · **rc2（当前内网试用候选）**。本包用于隔离/气隙内网实测：**不是认证产品、不是适航符合性结论、不构成工具鉴定（无 TQL / DO-330 资格）**。全部数据为合成演示数据；不要填真实项目/生产数据。

> **版本线（rc2 当前 / rc1 历史冻结）**：本包 `{{PACKAGE_NAME}}` 是 **rc2**，新实测请用本版；它**取代 rc1 作为新试用首选**，但 **rc1（`ssy-traceweave-0.1.0-rc1`，旗舰 257101…/QA 247）已冻结、归档原样保留、不删除不覆盖**（归档在发布目录 `release/`，可用性仍有效）。rc2 的旗舰第五导航由旧「需求全景」改为 **「聚焦追溯」**：检索优先 + 聚焦局部证据链，文档与截图已按新界面更新；旧四列全量图仅作历史，不再在 rc2 界面/截图出现。

## 0. 先校验（约 30 秒）

1. 把整个 zip **完整解压**到本地目录（不要只拖出单个 `index.html`）。
2. 在终端进入解压出的 `{{PACKAGE_NAME}}/` 目录运行：

   ```bash
   python3 tools/verify_release.py          # Windows: py -3 tools\verify_release.py
   ```

   末行 `RESULT: PASS` 表示 MANIFEST/SHA256SUMS 逐文件核对、关键产物固定哈希、内容事实、`engine verify` 冒烟全部通过。可选完整测试（约十多秒；Python ≥ 3.10）：

   ```bash
   python3 tools/verify_release.py --run-tests
   ```

   打包方从干净临时目录解压最终 zip 实测：9/9 套件退出 OK、**590 项通过 + 1 项自动 SKIP、0 失败**（期望全跑 591；SKIP 为 `bridges_doxygen_xml` 依赖原机绝对路径实验 XML 的 1 项，原目录不随包，不计通过数）；你的环境以实际输出为准（缺 CMake/Ninja 时 `project_import` 明确 SKIP，不会算通过）。详见 `VERIFY.md`。

## 1. 打开 rc2 旗舰 Studio（5 分钟）

- **最简单**：双击 `studio/dist/index.html`（单文件应用，`file://` 离线回退内嵌 24 条 demo 快照，不联网）。
- **HTTP 预览（推荐）**在包根执行：

  ```bash
  # macOS / Linux
  sh tools/start-studio.sh
  # 或: python3 -m http.server 4319 --bind 127.0.0.1 --directory studio/dist
  # Windows: 双击 tools\Start-Studio.cmd，或 py -3 -m http.server 4319 --bind 127.0.0.1 --directory studio\dist
  ```

  浏览器打开 <http://127.0.0.1:4319/>（仅回环；Ctrl+C 停止）。

- **看什么**：顶部五个主导航——总览 / 追溯工作台 / 覆盖与缺口 / 证据报告 / **聚焦追溯**；右上「导入项目」。
  - 总览统计应为：**12 条 LLR、10 条已锚定、2 条缺口（SSY-LLR-008 / 009）、14 个有效代码位置、1 条孤立引用（SSY-LLR-099 → `src/adm_health.c:42`）、15 条标注、声明覆盖率 83.3%**。
  - **聚焦追溯（rc2 新旗舰视图）**：以搜索栏为核心，按编号/中文标题正文/代码函数符号/文件名检索；支持层级范围与状态筛选、**分页（20 条/页）**；选中需求只显示它的局部证据链（身份/正文、直接上下游、精确计数与少量路径示例、关联代码位置），**不再渲染全量节点/连线图**。24 条 demo 可直接体验；6,000 条规模由 QA 以注入夹具验证（见下），**6k 大夹具不在 dist/本包内**。
  - 「导入项目」可切 `adm-core`/`adm-ext-diag`/`adm-with-tests` 预计算快照，做本地处置、导出候选 CSV；界面不执行真实 CMake。
- **6k 规模实测（合成夹具，QA 注入，不是 dist 自带数据）**：旗舰 QA 新增/改写场景 S **32/32** 通过，6,000 条合成需求（600 TOP / 1,800 HLR / 3,600 LLR、14,559 层间 links、5,208 代码位置、4,249 多父节点、覆盖率 90%、95 层间缺口、134,903 路径）下 `bootMs 474 / searchMs 29 / hubSelectMs 31 / hubDetailEls 603`。数据来源：`studio/qa-artifacts/qa-summary.json`、`studio/README.md`、`docs/design/scalable-trace-navigation.md`、`scale_lab/`。**这是本机合成基准，不是真实项目规模/SLA 认证；真实 Safari rc2 复测仍待做。**

## 2. 其他入口（按需）

- **HTML 版部署与使用指南**：包根 `DEPLOYMENT-AND-USAGE-GUIDE.html`（rc2 edition，自包含、带图、可打印）——现场部署与首次试用图文版；与 `INTRANET-TRIAL-GUIDE.md`（详细文本）互补。
- **VS Code 扩展（只读需求查看器，未变更，与 rc1 同）**：`code --install-extension vscode-extension/dist/ssy-traceweave-shell-0.1.0.vsix`，再用 VS Code 打开 `vscode-extension/demo-workspace`。需 VS Code ≥1.85；实测 VS Code 1.151.0 arm64 macOS。详见 `INTRANET-TRIAL-GUIDE.md` §5。
- **CLI 冒烟**（包根）：macOS/Linux `PYTHONPATH=engine python3 -m traceweave_engine verify --model engine/build/demo/trace-model.json` → `OK: ...`；Windows PowerShell `$env:PYTHONPATH="engine"; py -3 -m traceweave_engine verify --model engine/build/demo/trace-model.json`。更简单：`python3 tools/verify_release.py` 已自动做。
- **规模实验室复现（可选）**：`scale_lab/README.md`；本包只带文档/精简基准 JSON/生成器/索引源码/原型源码与预览图，不含 12MB 大 fixture 与 SQLite 大索引；生成命令见 `VERIFY.md` §7（在解压副本内生成到 `scale_lab/build/`，确定性 SHA `61aaf554…d1b108`）。
- **离线交付评审报告（14:27 历史快照）**：`delivery-report.html`、`delivery-report/preview-print.pdf`；它仍写 Studio 121/121 且早于 rc1/rc2，只作过程证据，不是当前口径。

## 3. 文档地图

| 文件 | 内容 |
|---|---|
| `START-HERE.md` | 本页：最短上手路径 |
| `README.md` | rc2 包内组成、快速开始、关键哈希、验证摘要与边界速查 |
| `RELEASE-NOTES.md` | rc2 版本、组成、已验证事实与证据、已知限制/未实机清单、rc1→rc2 差异、自检、脱敏与排除 |
| `INTRANET-TRIAL-GUIDE.md` | 给试用人员的逐步操作（含 rc2 聚焦追溯测试路径）、问题记录模板、回滚与清理 |
| `VERIFY.md` | 校验脚本用法、退出码、测试套件期望项数、手工核验、scale_lab 复现 |
| `THIRD-PARTY-NOTICES.md` | 第三方组件与许可说明（含遗留待办） |
| `DEPLOYMENT-AND-USAGE-GUIDE.html` | rc2 图文/可打印部署使用指南（自包含） |
| `docs/README.md` | 文档索引（设计/提案/资格/验证/可用性/截图）；重点新增 `docs/design/scalable-trace-navigation.md`、`scale_lab/README.md` |
