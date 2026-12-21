# SSY TraceWeave（溯织）· 离线 Web 功能基线

> 把每一条 LLR 的 **DOORS 来源 → `@satisfies` 标注 → 代码符号** 放在同一个可核对的工作台里。  
> 产品定位：**标注覆盖率 / 证据视图**，不是合规认证工具。标注覆盖率 ≠ 验证充分。

本目录（`web/**`）是可独立运行、完全离线的 **Quiet Precision 浅色功能验证基线**，用于验证完整交互链路、导出与验收脚本；视觉旗舰版本由 `studio/**` 另行负责，本目录不修改 `studio/**`。设计与重设计依据见 [`docs/design/ux-research-and-redesign-brief.md`](../docs/design/ux-research-and-redesign-brief.md)。

---

## 1. 立即预览（纯静态 · 离线）

```bash
# 在仓库根目录
python3 -m http.server 4173 --bind 127.0.0.1 --directory web/dist
# 浏览器打开 http://127.0.0.1:4173/
```

- `web/dist` 只有两个文件：`index.html`（JS/CSS 全部内联的单文件应用）与 `trace-model.json`（引擎最终 demo 模型）。无 CDN、无远程字体、无远程脚本、无遥测，所有事务在浏览器本地完成。
- 应用以**相对路径** `fetch('./trace-model.json')` 读取同目录模型；替换 `web/dist/trace-model.json` 后刷新即可，无需重新构建。资源 `base: './'`，可部署在内网任意子路径。
- 直接双击 `web/dist/index.html`（`file://`）时浏览器禁止读取本地 JSON，应用会自动回退到**内嵌的同版模型**并提示，仍可离线使用；正式预览请用上面的本地 HTTP 服务。
- 若同目录模型读取/解析失败，会回退到内嵌模型并在顶部显示提示条；模型彻底不可解析时显示中文错误页与重试按钮。

### 重新构建 / 开发

```bash
cd web
npm install                 # Node ≥ 20；本机曾使用 Node 24.13 / npm 11.12
npm run dev                 # http://127.0.0.1:5173/ （Vite 开发服务器）
npm run build               # tsc --noEmit && vite build → dist/index.html + dist/trace-model.json
npm run preview             # Vite preview，仅本地
```

- `npm run build` **不会**改写 `public/trace-model.json`，真实集成时先替换 `web/public/trace-model.json` 再构建。
- 仅当要恢复合成演示 fixture 时运行 `npm run sync-demo`：从 `engine/build/demo/trace-model.json` 复制到 `web/public/trace-model.json`（该脚本会覆盖现有模型）。
- 构建产物为单文件（`vite-plugin-singlefile`），所以刷新、子路径与无后端静态服务均可用。样式由 `src/styles/*.css` 生成并内联。

---

## 2. 当前集成模型与截图

集成的是 **引擎最终冻结演示模型** `engine/build/demo/trace-model.json`（sha256 `524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39`，已原样复制到 `web/public/` 与 `web/dist/`）：

| 项目 | 值 |
|---|---|
| schema / demo | `traceweave/v1` · `demo: true`（顶部“合成演示数据”徽标） |
| 项目 / 基线 | `ADM 大气数据监控器（合成演示）` / `ADM-SYNTHETIC-1.0` |
| DOORS 模块 | `SSY_LowLevelRequirements` · `C.3` · 快照 `requirements/LLR_Snapshot.doors.csv` |
| 统计 | requirements **12** · covered **10** · gaps **2**（SSY-LLR-008 看门狗窗口服务、009 配置表 CRC）· validLocations **14** · orphanReferences **1**（SSY-LLR-099，`src/adm_health.c:42`）· totalAnnotations **15** · coveragePct **83.3** |
| 引擎 | `TraceWeave Engine 0.1.0` · generatedAt `2026-12-17T04:53:14Z` |
| 代码全文 | `codeContents` 含 10 个扫描文件（8 个 `src/*.c` + `include/adm.h` + `tests/test_adm.c`），真实按行号显示并有 C 语法着色 |

真实 Chromium 重拍的最终浅色截图（1440×900，深色旧图已全部覆盖/替换）：

- [`docs/screenshots/web-overview.png`](../docs/screenshots/web-overview.png) — 任务首页：基线 + 合成演示徽标 + 需要关注 008/009/099 + 83.3% 线性覆盖 + 基线需求表
- [`docs/screenshots/web-studio.png`](../docs/screenshots/web-studio.png) — 追溯工作台：左列表 / 中需求卡 / 右侧宽代码证据（默认已滚到 L24 `@satisfies SSY-LLR-001`、L26 锚点行）
- [`docs/screenshots/web-graph.png`](../docs/screenshots/web-graph.png) — 次要视图“证据图谱”（从追溯工作台右上角“查看证据图谱”进入）
- [`docs/screenshots/web-radar.png`](../docs/screenshots/web-radar.png) — 覆盖与缺口（清单 + 证据与处置详情）
- [`docs/screenshots/web-evidence.png`](../docs/screenshots/web-evidence.png) — 证据报告（边界声明、R1–R5 规则、来源 SHA-256、导出）
- [`docs/screenshots/web-overview-mobile.png`](../docs/screenshots/web-overview-mobile.png) / [`web-studio-mobile.png`](../docs/screenshots/web-studio-mobile.png) — 390×844 移动端

---

## 3. 信息架构与功能（已实现并可交互）

当前默认主题为 **浅色 Quiet Precision**：中性画布 `#F6F7F9` / 白色 surface / 发丝边框 `#E3E6EB` / 单一强调色 `#1D5FD6` / 语义状态（已建立锚点 绿 · 缺口 琥珀 · 孤立引用 红），正文 13–15px，系统字体栈，无外部字体。旧暗色样式保留为底层，由 `src/styles/light.css` 覆盖为浅色默认。

### 主导航（4 个中文任务词，无英文副标签）

| 导航 | 作用 |
|---|---|
| **总览** | 任务首页：项目名 + “合成演示数据” + 基线 + 生成时间；一句话说明；**需要关注**逐条点名 2 个缺口（008/009）与孤立引用 099（可点直达）；标注覆盖率 83.3%（线性进度条 + 10/12）与有效锚点 14 / 缺口 2 / 孤立引用 1；`标注覆盖率 ≠ 验证充分` 紧邻覆盖率；主按钮“进入追溯工作台”、次按钮“查看缺口与孤立引用”；基线需求表支持全部/已建立锚点/缺口筛选。来源指纹与 SHA-256 不在首屏，收进证据报告。 |
| **追溯工作台** | 左：检索框（编号/标题/正文即时搜索，支持 `看门狗` 等中文）+ 全部/已锚定/有缺口筛选 + 需求/孤立引用列表（↑↓ 键浏览）。中上：选中需求（编号 + 中文标题、正文、状态、DOORS 来源模块/版本/行号）。**右侧（桌面默认大区域）**：完整真实源码证据，独立 sticky 行号列 + 分隔内边距；C 语法着色（注释/标签/关键字/类型/函数/常量/数字/字符串/预处理）；活动 `@satisfies` 行浅蓝高亮、锚点行浅紫高亮；**SSY-LLR-xxx 是真实 `<button>`**，点击一次即选中对应需求并把右侧滚回目标标签行、同步高亮；点未知 `SSY-LLR-099` 进入孤立引用审查；多代码位置（如 SSY-LLR-003 的 `adm_pressure_to_altitude_ft` 与 `adm_altitude_step`）可在中间滚动到“关联代码位置”真实切换；缺口显示中文原因、建议、本地处置状态与“无代码证据”空态；孤立引用有独立审查卡。右上“查看证据图谱”打开次要图谱。 |
| **覆盖与缺口** | “缺口 / 孤立引用 / 引擎提示”三类分卡与筛选；缺口与孤立引用方向对比（缺口=DOORS 有需求、代码无锚点；孤立引用=代码有标注、DOORS 无编号）；详情含证据、位置、建议下一步、本地处置状态选择（待评审 / 已确认问题 / 处置建议已提出 / 本地已关闭）；本地评审标记持久化于 `localStorage`，可重置；引擎提示明确标注“不计入覆盖率”。 |
| **证据报告** | 白底文档/审计版式：解释边界（“标注覆盖率只是证据视图，不是合规结论”、四个“≠”）；覆盖率等式 10 ÷ 12 = 83.3%；R1–R5 可解释规则；五个仍需人工评审的问题；模型来源（Schema、基线、引擎 0.1.0、UTC 生成时间、合成演示标记、快照日期）；DOORS 与 10 个源码文件的**完整 SHA-256**（单键复制）；当前模型计数摘要；导出区。 |

### 次要视图

- **证据图谱**（不是第 5 个导航）：从追溯工作台右上角按钮进入。自绘 SVG 分层布局（需求 12 节点、代码符号 15 节点、1 个未解析 ghost 节点，共 28 节点；14 条已解析连线 + 1 条孤立连线），悬浮提示 + 点击节点联动详情 + 搜索命中计数 + 状态筛选 + 缩放/拖拽/重置。作为辅助视图保留，不承担主任务。

### 全局能力

- **命令面板**：`⌘K` / `Ctrl+K` 打开，搜索 LLR 编号/标题/缺口/操作；↑↓ 选择、Enter 执行、Esc 关闭；输入 `SSY-LLR-009` 可选取缺口命令直达；输入“导出追溯矩阵”回车触发 CSV 下载。
- **导出（浏览器本地即时生成）**：
  - 追溯矩阵 CSV（UTF-8 BOM，CRLF）：12 条需求行 + 1 条孤立引用行；列含记录类型/需求编号/标题/正文/状态/DOORS 字段/锚点数/代码位置/原始标注/缺口原因与建议/本地评审标记/基线/引擎/生成与导出时间；公式注入前缀防护。
  - 证据包 JSON：原始模型（含 `codeContents`）+ 派生统计 + 边界声明 + 本地评审标记 + 导出时间。
  - 打印 / 另存 PDF：调用浏览器原生 `window.print()`；`print.css` 提供浅色打印版式。
- **本地处置标记**：仅浏览器 `localStorage`（key `traceweave.local-review-markers.v1`），不写回 DOORS，不构成评审批准或电子签名；每次变更弹出 toast 说明。
- **错误/空态**：模型加载失败（中文错误页 + 重试 + 恢复说明）、读取同目录 JSON 失败/`file://` 回退提示、搜索无结果、筛选无结果、空模型、无缺口记录均有明确下一步操作；不显示英文错误码占位。
- **无障碍**：语义化标题/按钮/表格 aria 属性、`aria-pressed/current/live`、跳转主内容链接、`:focus-visible` 2px 蓝色焦点环、SVG 节点可 Tab 聚焦并用 Enter/Space 选中、命令面板焦点管理、`prefers-reduced-motion` 下禁用过渡；状态一律图标 + 中文标签 + 颜色。
- **响应式**：1440×900 三栏优先（左 252px + 右侧主区；代码面板约占主区 74%）；1280×800 不出现页面横向溢出；≤1040 工作台改为纵向堆叠（需求列表横滑、代码在下方全宽）；≤900 左侧导航变为底部 4 项导航；390×844 已验证总览与工作台无页面横向滚动且代码可用。代码区域自身可横向滚动查看超长行。

---

## 4. 数据契约与容错

期望模型（`traceweave/v1`）：

```jsonc
{
  "schemaVersion": "traceweave/v1",
  "demo": true,                       // 合成演示标记（也兼容 project.demo / synthetic / project.synthetic）
  "project": { "name", "description", "baseline", "snapshotDate" },
  "generatedAt": "…Z",
  "tool": { "name", "version" },
  "sources": {
    "doorsSnapshots": [{ "file", "sha256", "module", "moduleVersion" }],
    "codeFiles": [{ "file", "sha256", "language" }]
  },
  "requirements": [{ "id", "title", "text", "source": {
    "kind": "doors", "module", "moduleVersion", "absoluteNumber", "objectId",
    "status", "modified", "file", "row"
  }}],
  "codeLocations": [{ "uid", "requirementId", "file", "symbol", "signature",
    "anchorLine", "commentStartLine", "commentEndLine", "endLine", "tag",
    "tagLine", "rawValue", "evidence", "status": "linked|orphan" }],
  "codeContents": { "src/adm_input.c": "/* 完整源码文本 */" },   // 可选；最终引擎 demo 已提供，键与 codeLocations.file 一致
  "gaps": [{ "requirementId", "title", "reason" }],
  "orphans": [{ "requirementId", "file", "line", "symbol", "uid", "evidence" }],
  "issues": [{ "id", "severity", "code|kind", "message|title", "file", "line", "requirementId" }],
  "stats": { "requirements", "covered", "gaps", "coveragePct", "validLocations",
             "orphanReferences", "totalAnnotations", "issues" }
}
```

实现（`src/lib/model.ts`）对所有字段做防御性归一化，并在界面中**用归一化证据数组重新计算**派生统计（`stats` 仅作参考，界面显示值始终与列表一致）：

- 兼容 `codeLocations[].snippet` 或 `sources.codeFiles[].content` 作为源码兜底；若完全没有源码正文，代码面板会显示明确标注为“证据窗口（据锚点元数据重建）”的降级视图，不伪装成完整源码。
- 兼容 `gaps` 为字符串数组或对象数组；引擎实际输出的 `reason: "no-code-anchor"` 机器码会翻译为可读中文解释，未知机器码显式说明“引擎未提供进一步说明”；缺失缺口会由未覆盖需求推导补齐。
- 引擎 demo 中 `issues` 的实际形状 `{id, severity:"warning", code:"ORPHAN_REFERENCE", message, file, line, requirementId}` 已正常显示为“引擎提示”，并给出“不计入覆盖率”的说明与关联孤立引用入口；未知 `code` 会作为通用评审观察展示。
- `orphans[].evidence` 若只是标签原文（如 `@satisfies SSY-LLR-099`），归一化时补充位置/符号/原因说明并保留原始证据文本；孤立引用列表与 `codeLocations` 中 `status="orphan"` 的项会按 uid 合并去重。
- 字段缺失/空模型/统计不一致均不会白屏；`stats` 全部由数据推导（如 `coveragePct = round(covered / requirements × 100, 1)`）。
- 模型里 **没有任何写死的演示数字**：12、10、2、14、1、15、83.3 均来自注入的 `trace-model.json`。演示徽标只由 `demo:true` 等标记触发，真实模型不带该字段即不显示。

集成真实模型：替换 `web/public/trace-model.json`（或仅替换 `web/dist/trace-model.json`）→ 重新构建/刷新即可。最终集成以引擎的 `trace-model.json` 为准。

---

## 5. 验收（真实 Chromium · 可复现）

QA 脚本：[`web/scripts/qa.mjs`](./scripts/qa.mjs)。依赖已装的 `playwright-core` 与本机 Chromium headless（可用 `CHROME_BIN` 覆盖路径）：

```bash
cd web
# 终端 A：先启动静态服务
python3 -m http.server 4173 --bind 127.0.0.1 --directory dist
# 终端 B：运行验收（默认 http://127.0.0.1:4173/，可用 BASE_URL 覆盖）
npm run qa
```

**最近一次运行结果：`qa exit=0`，30 项检查全部 PASS，浏览器 console 0 errors / 0 warnings / 0 pageerror。** 同时重拍 `docs/screenshots/web-*.png`。检查覆盖：

1. **总览**：项目名/合成演示徽标/基线 ADM-SYNTHETIC-1.0/生成时间；需要关注按顺序点名 008、009、099（`src/adm_health.c:42`）；83.3%、10/12、14、2、1；“标注覆盖率 ≠ 验证充分”；状态筛选（全部 12 / 已建立锚点 10 / 缺口 2）；主按钮键盘聚焦；点击缺口 008 直达工作台并显示缺口解释、处置状态与无代码证据空态。
2. **追溯工作台**：初始选中 SSY-LLR-001 时活动标签行 L24 与锚点 L26 均在代码滚动视口内、`scrollLeft=0`；行号列宽 58px + 左内边距 16px 与代码文本分离；代码面板占主区 **74.3%**（≥60%）；语法着色实际 computed color 至少 4 类；`SSY-LLR-001` 为 `<button>`，命中区约 **96×25px**；搜索“看门狗”→仅 008，无结果空态与一键清除；筛选有缺口 2 条；切换需求 003 的两个代码位置（`adm_pressure_to_altitude_ft` → `adm_altitude_step`）；**点击源码内 `SSY-LLR-004` 一次点击选中 004 并滚到其标签行**；点击未知 `SSY-LLR-099` 标签进入孤立引用审查；缺口处置状态选“已确认问题”并写入 `localStorage`，刷新后保留。
3. **证据图谱**（次要）：28 个节点可见，点击 LLR 联动详情，hover 显示 tooltip，搜索“看门狗”命中 1 个节点，状态筛选“孤立引用”只留 2 个节点（孤立符号 + 未知 LLR）。
4. **覆盖与缺口**：4 条发现项；选中 008 显示证据/建议；切到孤立引用 099 显示“与追溯缺口方向相反”及位置；本地标记选择“处置建议已提出”后底部计数更新。
5. **证据报告与导出**：边界声明、R1–R5、DOORS 完整 SHA-256 `d35269…5fe990`、引擎 0.1.0；点击导出 CSV 真实下载并校验：UTF-8 BOM、文件名含基线、`"需求"` 行 12 条 + `"孤立引用"` 行 1 条、缺口原因已中文化；导出 JSON 可解析且含原始模型/codeContents/stats/本地标记；打印按钮调用原生 `window.print()`（QA 用计数桩验证）；哈希复制按钮存在。
6. **命令面板/键盘**：Ctrl+K 打开并自动聚焦输入；输入 `SSY-LLR-009` 有需求与缺口两个结果，↓ 选缺口命令回车直达覆盖与缺口详情 009；搜索“导出追溯矩阵”回车触发下载；Esc 关闭；键盘焦点环 2px 实线可见。
7. **可读性与稳定性**：浅色关键文本对白底对比度实测 `.ov-pct` 16.37、`.ov-meta` 16.37、`.ov-stat-note` 5.43（均 ≥4.5）；console 零错误；1280×800 无页面横向溢出、代码面板仍占 74%、活动标签行可见；390×844 移动端 4 项底部导航、无页面横向溢出、代码证据可用；`prefers-reduced-motion: reduce` 下过渡/动画禁用。

> 这是功能基线的自动化实测摘要，不等同于对 WCAG/适航的第三方认证；完整 Lighthouse/axe 审计与真实用户可用性测试未在本仓库运行。

---

## 6. 源码结构与设计说明

```
web/
├─ dist/                       # 构建产物：index.html（单文件）+ trace-model.json
├─ public/trace-model.json     # 当前集成模型（引擎最终 demo）
├─ src/
│  ├─ App.tsx                  # 应用壳、状态路由、命令面板、导出/triage 编排、启动/错误态
│  ├─ main.tsx                 # React 根 + 渲染错误边界
│  ├─ views/OverviewView.tsx   # 任务首页（Quiet Precision 浅色重构）
│  ├─ views/StudioView.tsx     # 追溯工作台（筛选/搜索/需求卡/位置切换/缺口与孤立卡）
│  ├─ views/GraphView.tsx      # 次要证据图谱（SVG）
│  ├─ views/RadarView.tsx      # 覆盖与缺口（现 UI 文案见 light.css 覆盖）
│  ├─ views/EvidenceView.tsx   # 证据报告
│  ├─ components/CodeEvidence.tsx  # 源码证据面板（高亮、自动滚动、可点 SSY 按钮、降级证据窗口）
│  ├─ components/Icon.tsx      # 全部内联 SVG 图标 + BrandMark（无图标字体）
│  ├─ components/DispositionControl.tsx / CommandPalette.tsx / CopyButton.tsx / Sidebar.tsx / Topbar.tsx / ToastStack.tsx
│  ├─ lib/model.ts             # 归一化、防御默认值、派生统计、索引
│  ├─ lib/syntax.ts            # 零依赖 C 语法 tokenizer（无损、行导向）
│  ├─ lib/graphLayout.ts       # 确定性分层布局（需求/文件分组/孤立 ghost）
│  ├─ lib/export.ts            # CSV / JSON 导出、文件名、localStorage 持久化
│  ├─ lib/loadModel.ts         # 相对 fetch → 解析/失败 → 内嵌 demo 回退与提示
│  ├─ lib/triage.ts / nav.ts / hooks.ts
│  ├─ state/workspace.ts       # Context / View 与 Focus 类型
│  └─ styles/                  # tokens/base/shell/… 为原始暗色层；light.css 最后导入，覆盖为浅色默认；print.css 负责打印版式
└─ scripts/qa.mjs              # Playwright 实际浏览器验收；sync-demo-model.mjs 恢复 demo 模型
```

**设计取舍（Quiet Precision）**

- **先任务，后修饰**：总览首屏按“基线 → 需要关注 → 数字 → 行动”的顺序；不出现环形仪表、深空/星盘装饰、英文口号、微缩技术标签墙；来源指纹与 SHA 收进证据报告。
- **一个强调色 + 克制语义色**：强调蓝只用于链接、选中、焦点、主按钮；绿/琥珀/红仅表达锚点状态；所有状态配图标与中文文字，不只靠颜色。
- **可读性优先**：正文 13–15px、标题 16–28px、行高 ≥1.5；浅色使审阅、打印与截图给质量/局方时无需解释深色主题；系统字体栈零下载。
- **诚实边界**：`标注覆盖率 ≠ 验证充分` 紧邻覆盖率而非页脚；合成演示徽标在所有主视图顶部；导出与打印件带边界声明；本地处置标记明确标记“仅本地工作区、不写回 DOORS、不构成批准”。
- **可逆、可核对**：代码中 SSY 编号为真实按钮（一次点击打开需求并同步高亮/滚动）；导出由当前模型即时生成，测试可重新生成比对。

---

## 7. 已知局限与残余事项（诚实清单）

1. **定位**：本目录是功能验证备选基线，不是最终视觉旗舰；视觉旗舰由 `studio/**`（visual-director 负责）另行交付。本目录只负责 `web/**`。
2. **主题**：目前只有浅色默认主题，未提供深色主题切换/跟随系统设置（旧暗色层仍保留在底层 CSS，但界面不暴露开关）。用户若要求深色偏好，可作为 P1 补齐。
3. **非核心图谱**：证据图谱为次要辅助视图，布局只对本 demo（28 节点）与中等规模做过设计；>100 节点未做性能/碰撞压力测试；小屏提供横向滚动。已从主导航移除，避免成为第 5 个抽象概念。
4. **滚动状态**：切换需求时左列表与右侧代码保持各自滚动容器（左列表保留浏览位置；右代码自动回目标标签行并把横向滚回 0；中栏滚动按设计回到顶部）。需求卡“返回原代码位置”的历史回退栈未实现；中栏不会保留每个需求的旧滚动偏移。
5. **本地处置标记**：只存在当前浏览器 `localStorage`，无多用户/电子签名/审计日志；“本地已关闭”不是正式关闭，界面与导出均如此标注。清除浏览器数据会丢失。
6. **审计/可读性覆盖范围**：QA 检查了关键文本对比度、焦点环、键盘路径、reduced motion 与 1280/390 视口；未运行完整 Lighthouse/axe，不宣称 WCAG 全量符合；个别辅助元数据（如 demo 徽标内英文小字、若干 micro 标签）仍小于 12px，P0 的“所有微字 ≥12px”未逐项审计清零。视觉旗舰版本不以此为准。
7. **打印**：已提供 `print.css` 并经按钮调用验证，但未在物理打印机/不同浏览器的“另存为 PDF”中做逐页分页目视验收；建议正式归档前在目标浏览器检查分页。
8. **file://**：可直接打开但会使用内嵌模型回退（无法读取外部 `trace-model.json`）；这是浏览器安全限制，不是应用错误。正式使用请走本地 HTTP 服务。
9. **fixture 维护**：`web/public/trace-model.json` 当前等于 `engine/build/demo/trace-model.json` 的最终版本；若引擎 demo 后续更新，需重新 `npm run sync-demo && npm run build` 或直接用新模型替换后构建。真实模型不要带 `demo:true`。
