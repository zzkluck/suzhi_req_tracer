# SSY TraceWeave 溯织 · 内网试用包 {{VERSION}} — 从这里开始

> {{LABEL}}。本包只用于内网试用与评审：**不是认证产品，不是适航符合性结论，也不构成工具鉴定（无 TQL / DO-330 资格）**。全部数据为合成演示数据（ADM 大气数据监控器），不要拿真实项目/生产数据直接试。

> **版本线（rc1 可交付实测 / rc2 并行开发）**：本包是第一版内网试用候选 **`ssy-traceweave-0.1.0-rc1`**，可拿去实测；交付后冻结不覆盖，后续版本另名。`0.1.0-rc2` 不在本包内：其旗舰将换成面向 5,000–6,000 需求的「检索优先 + 聚焦局部证据链」并用 6k 合成规模验证。**rc1 的「需求全景」只是四列 24 节点演示原型（TOP4/HLR8/LLR12），仅验证该规模，不支撑 5k–6k 全量铺图/导航**——请按原型体验并记录，不要当规模化能力验收。

## 0. 先校验（约 30 秒）

1. 把整个 zip **完整解压**到一个本地目录（不要只拖出 `studio/dist/index.html`；示例、测试和文档都在包内）。
2. 在终端进入解压出的 `ssy-traceweave-{{VERSION}}/` 目录，运行：

   ```bash
   python3 tools/verify_release.py          # Windows 用: py -3 tools\verify_release.py
   ```

   看到最后一行 `RESULT: PASS` 即表示：MANIFEST.json / SHA256SUMS 逐文件核对通过、关键产物哈希匹配、`engine verify` 冒烟通过。
   想连单元测试一起跑（可选，约十多秒；需 Python ≥ 3.10）：

   ```bash
   python3 tools/verify_release.py --run-tests
   ```

   本包自检在 macOS arm64 + Python 3.14.6 上 9 套测试 0 失败：解压副本实跑 **590 项通过 + 1 项自动 SKIP**（源工作区 591/591；SKIP 是 `bridges_doxygen_xml` 依赖原机绝对路径实验 XML 的真实 ADM 回归，原文件不随包），详见 `VERIFY.md`。你在自己机器上的结果以实际输出为准（缺 CMake/Ninja 时 `project_import` 套件会标 `SKIP`，不会算通过）。
   没有 Python 也可先按 `VERIFY.md` 用系统 `sha256sum`/`shasum` 手工核对 `SHA256SUMS`。

## 1. 打开旗舰 Studio（5 分钟）

- **最简单**：双击 `studio/dist/index.html`，用浏览器直接打开（单文件、全内联；`file://` 下自动回退到内嵌快照，不联网）。
- **完整 HTTP 预览（推荐）**在包根目录执行：

  ```bash
  # macOS / Linux
  sh tools/start-studio.sh
  # 或: python3 -m http.server 4319 --bind 127.0.0.1 --directory studio/dist
  # Windows: 双击 tools\Start-Studio.cmd，或 py -3 -m http.server 4319 --bind 127.0.0.1 --directory studio\dist
  ```

  然后浏览器打开 <http://127.0.0.1:4319/>（仅本机回环地址；Ctrl+C 停止）。

- **看什么**：顶部五个主导航——总览 / 追溯工作台 / 覆盖与缺口 / 证据报告 / **需求全景**；右上「导入项目」。
  - 总览统计应为：**12 条 LLR、10 条已锚定、2 条缺口（SSY-LLR-008 / 009）、14 个有效代码位置、1 条孤立引用（SSY-LLR-099 → `src/adm_health.c:42`）、15 条标注、声明覆盖率 83.3%**。
  - 「导入项目」可切换 `adm-core` / `adm-ext-diag` / `adm-with-tests` 三个预设，查看纳入/排除范围、做本地处置、导出候选 CSV；这些是**预计算快照**，界面不会真的调用 CMake。
  - 「需求全景」：rc1 为 **3 层 / 24 条需求 / 25 条链接** 的四列原型演示视图（含 1 处层间缺口），用于验证表达与基本交互；**不是 5k–6k 规模方案**（规模版在 rc2，尚未并入）。
- 备选基线：`web/dist/index.html`（浅色 Web 功能基线，30/30 QA，可选）。
- **已验证边界**：旗舰自动化 QA 为无头 Chromium **247/247**（不含 Firefox/Safari 全量）。真实 Safari **定向**复测见 `docs/usability/user-trial-report.md` §6：CSV 真实下载（5,981 B/17 行全部 20 字段）、本地处置、hash 路由刷新/后退等已 Fixed；**Safari 打印版式为 Partially Fixed**（竖排/错乱已消除、单列可读，但 3 页分页留白/拥挤仍待优化；仅打印预览、未实际打印/另存 PDF）；U-10/U-12 等仍开放。详见 `RELEASE-NOTES.md`「已知限制」。

## 2. 其他入口（按需）

- **VS Code 扩展（只读需求查看器）**：

  ```bash
  code --install-extension vscode-extension/dist/ssy-traceweave-shell-0.1.0.vsix
  ```

  然后用 VS Code 打开示例文件夹 `vscode-extension/demo-workspace`。需要 VS Code ≥ 1.85；本包实测环境为 VS Code 1.151.0（macOS arm64）。详见 `INTRANET-TRIAL-GUIDE.md` §5。
- **命令行冒烟**（包根目录）：
  - macOS / Linux：`PYTHONPATH=engine python3 -m traceweave_engine verify --model engine/build/demo/trace-model.json` → 末行 `OK: ...`
  - Windows PowerShell：`$env:PYTHONPATH="engine"; py -3 -m traceweave_engine verify --model engine/build/demo/trace-model.json`
  - Windows cmd：`set PYTHONPATH=engine && py -3 -m traceweave_engine verify --model engine/build/demo/trace-model.json`
  - 更简单：`python3 tools/verify_release.py` 已自动做同样一步。其余示例见 `INTRANET-TRIAL-GUIDE.md` §6–§8。
- **离线交付评审报告**：双击 `delivery-report.html`（自包含单文件）；打印版 `delivery-report/preview-print.pdf`。注意它是 14:27 的历史快照，其中 Studio QA 仍写 121/121，早于最终 247/247，详见 `RELEASE-NOTES.md`。

## 3. 文档地图

| 文件 | 内容 |
|---|---|
| `DEPLOYMENT-AND-USAGE-GUIDE.html` | **HTML 版部署与使用指南（rc1 edition）**：带图、可打印，覆盖现场部署/首次试用/校验/排障，适合交付给内网同事或宣讲打印 |
| `START-HERE.md` | 本页：最短上手路径 |
| `README.md` | 包内组成、快速开始、关键哈希、验证摘要与边界速查 |
| `RELEASE-NOTES.md` | 版本、组成、已验证事实与证据、已知限制/未实机清单、自检汇总、脱敏与排除说明 |
| `INTRANET-TRIAL-GUIDE.md` | 给试用人员的逐步操作、核心试用路径、问题记录模板、回滚与清理 |
| `VERIFY.md` | 校验脚本用法、退出码、各测试套件期望项数、手工核验方法 |
| `THIRD-PARTY-NOTICES.md` | 第三方组件与许可说明（含遗留事项） |
| `docs/README.md` | 文档索引（提案 / 资格 / 验证 / 可用性 / 仓库 README 快照） |
