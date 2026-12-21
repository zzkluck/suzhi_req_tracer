# SSY TraceWeave · VS Code 只读需求查看器（最小产品原型）

> 在 VS Code 的 `@satisfies` 标注上直接看到一个可点击的 SSY 需求入口：点一下，旁边就出现需求卡片。
>
> **只读查看器薄壳，不是第二套需求解析器，也不是 DOORS/Doxygen 连接器。**

![需求卡片：SSY-LLR-001](screenshots/requirement-SSY-LLR-001.png)

![真实编辑器内的 CodeLens 与多 ID 标签](screenshots/codelens-adm_alert.png)

## 这是什么

一个真实可安装的 VS Code 扩展（TypeScript → esbuild → `dist/extension.js` → `.vsix`）。它读取 **SSY TraceWeave 离线引擎最终产出的** canonical `trace-model.json`（`schemaVersion: "traceweave/v1"`），只做展示与导航：

- **CodeLens**：在含 `@satisfies` 标签的源代码行上方显示可点击入口，例如 `$(shield) SSY-LLR-001 · 查看低级需求`。每个最终模型 `codeLocations[]` 条目一条；同一行两个 ID（真实模型 `src/adm_alert.c:91`：`SSY-LLR-005, SSY-LLR-011`）会显示两条独立 CodeLens。
- **孤立引用警示**：最终模型中找不到需求定义的引用（真实演示 `SSY-LLR-099`）使用 `$(warning)` 并标为“未找到对应需求（孤立引用）”；点击打开孤立引用卡片，展示未知/孤立状态、引用位置与模型 `issues`。
- **点击立即看需求**：复用单个 `ViewColumn.Beside` WebviewPanel。需求卡片包含 ID、关系状态徽标、标题、完整正文（转义并保留换行）、DOORS 来源模块/模块版本/Absolute Number/Object ID/来源状态/来源文件行、代码实现位置（符号、签名、`file:anchorLine`、标签行、evidence）以及“跳转到代码位置”。
- **缺口语义**：有需求但没有代码锚点的条目（演示 `SSY-LLR-008`、`SSY-LLR-009`）显示明确的 **“需求存在但未找到代码锚点”**。
- **反向入口**：`DocumentLinkProvider` 把标签行中每个模型认识的 SSY token 变成 `command:` 链接（Ctrl+Click / 命令面板均可打开同一张需求卡片）；`HoverProvider` 在 token 上显示标题、关系状态、来源快照状态与正文摘要。
- **状态栏 + 轻量总览**：状态栏按真实模型统计显示 `$(shield) SSY Trace · 10/12 已锚定 · 2 缺口 · 1 孤立引用`，可点击；总览面板列出全部需求与孤立引用，支持按 ID/标题/正文搜索和 `全部 / 已锚定 / 缺口 / 孤立引用` 筛选。
- **自动刷新**：监听 `traceweave.modelPath` / `traceweave.sourceRoot` 配置变化、工作区文件夹变化，以及模型文件（显式路径或自动发现路径）的创建/修改/删除；去抖 180ms 后重载，触发 provider 事件刷新 CodeLens/DocumentLink/Hover，并刷新状态栏与已打开面板。并发重载用 generation token 防止旧结果覆盖新结果；旧 watcher、计时器、事件订阅和面板在重载/停用时释放。
- **错误不崩**：模型路径缺失、无法读取、JSON 损坏、`schemaVersion` 不支持、结构不符合 v1 时给出清晰中文通知（可点“设置模型路径 / 重新加载”）、状态栏警告、空 provider 结果以及可读的错误面板；模型路径恢复后自动回到正常视图。

## 这不是什么

- **不直接连接 DOORS、Doxygen 或任何需求数据库/文档生成器**；不导入需求，不生成 DOORS 快照。
- **不重新扫描、解析源码来产生需求/缺口/孤立引用/覆盖率**。`requirements`、`codeLocations`、`gaps`、`orphans`、`issues`、`stats` 全部取自离线引擎的最终 JSON。扩展仅根据模型中的 `tagLine` 在当前打开的源码文本里定位 token 字符位置（用于 DocumentLink/Hover）；不修改源码、不写入模型。
- **不替代真正的产品主战场 Web 平台**；这是可选的轻量编辑器入口，范围有意克制。
- **不是验证/确认/适航合规工具**。标注覆盖 ≠ 验证通过；来源快照状态 `Approved` 也只是快照元数据，不是代码被验证的结论。演示数据是合成航电需求，仅用于工具验证，不构成符合性、审定或认证证据。

## 安装

### 方式 A：Extensions → Install from VSIX

1. 打开 VS Code（Stable）。
2. 命令面板：`Extensions: Install from VSIX...`，选择 `dist/ssy-traceweave-shell-0.1.0.vsix`。
3. 重新加载窗口（如被提示）。扩展在 `onStartupFinished` 激活。
4. 命令面板执行 **`SSY TraceWeave: 打开合成演示工作区`**，会在新窗口打开扩展内置的合成演示工作区；或手动打开仓库中的 `vscode-extension/demo-workspace` 文件夹。

### 方式 B：命令行（需要 `code` CLI）

```bash
code --install-extension /绝对路径/vscode-extension/dist/ssy-traceweave-shell-0.1.0.vsix
code /绝对路径/vscode-extension/demo-workspace
```

macOS 如未把 `code` 加入 PATH，可在 VS Code 命令面板执行 `Shell Command: Install 'code' command in PATH`。私有原型未发布到 Marketplace，未做签名/上架。

本交付的 VSIX 为 `dist/ssy-traceweave-shell-0.1.0.vsix`（27 个归档条目、约 1.9 MB；最终大小与 SHA-256 见 `verification/vsix-sha256.txt`）。已用 VS Code 1.151.0 自带 CLI 在全新 `/tmp` profile 中实际安装：退出码 0，`--list-extensions --show-versions` 输出 `traceweave-local.ssy-traceweave-shell@0.1.0`（见 `verification/vsix-install.log`）。这证明 VSIX 可被真实 VS Code 解包、识别并安装；扩展在真实扩展宿主中被加载激活的实测见下文。

## 演示工作区与配置

演示工作区结构：

```
vscode-extension/demo-workspace/
├── .traceweave/trace-model.json     ← 较早生成的演示模型副本（与引擎最终模型仅 generatedAt 不同）
├── include/adm.h
├── src/*.c                          ← 与 engine/build/demo 的 codeContents 一致的真实源文件
├── requirements/                    ← DOORS 快照 CSV / Markdown 说明
└── tests/
```

`.traceweave/trace-model.json` 是 `engine/build/demo/trace-model.json` 的较早演示副本：除 `generatedAt`（副本 `2026-12-17T02:38:25Z`，引擎最终模型 `2026-12-17T04:53:14Z`）外，schema、project identity、requirements、codeLocations、issues、gaps、orphans、stats、tool 元数据与 codeContents 逐项相同；未改统计，保留 `demo: true`、`schemaVersion: "traceweave/v1"`。副本原始字节 SHA-256：

`2edd708a7bc4b7aea0aecd1a55ba74f431a3bd6403d3f30fe546deb593c1db65`

单元测试解析两份模型，断言 `generatedAt` 都是合法时间戳且其余字段完全一致（不是逐字节相同）；任一侧的内容漂移都会失败。

模型：12 条需求、10 条已锚定、2 个缺口、14 个有效位置 + 1 个孤立引用 = 15 个标注；`stats.coveragePct = 83.3`。演示源代码是合成航电示例，不是真实适航软件。

扩展设置（`settings.json`）：

```jsonc
{
  // 绝对路径，或相对于首个工作区文件夹；留空则自动发现工作区 **/.traceweave/trace-model.json
  "traceweave.modelPath": "/绝对路径/engine/build/demo/trace-model.json",
  // 可选：源码根目录（绝对路径或相对首个工作区文件夹）；留空时依次尝试 .traceweave 父目录、模型目录、工作区文件夹
  "traceweave.sourceRoot": ""
}
```

使用真实引擎模型但源码在工作区外时，把 `traceweave.modelPath` 指向最终 `trace-model.json`；只要模型里的相对 `file` 能在工作区/`sourceRoot` 下找到对应源码，CodeLens、链接、Hover 与跳转即可工作。模型是最终产物，扩展不关心它是如何生成的。

## 使用方式

| 想做的事 | 操作 |
| --- | --- |
| 查看某条代码标注对应的低级需求 | 打开 `src/adm_input.c` 等源文件，在 `@satisfies` 行上方点击 `$(shield) SSY-LLR-001 · 查看低级需求`，旁边打开需求卡片 |
| 查看孤立引用 | 打开 `src/adm_health.c`，点击第 42 行上方 `$(warning) SSY-LLR-099 · 未找到对应需求（孤立引用）`，查看“未知/孤立”与引用位置 |
| 从注释中反向进入卡片 | 在标签行的 SSY token 上 Ctrl+Click（macOS Command+Click）；或把光标放在 token 上运行命令 `SSY TraceWeave: 打开需求卡片`（Quick Pick 可按 ID/标题搜索） |
| 快速预览 | 鼠标悬停在标签行 SSY token 上：标题、已锚定/缺口/孤立状态、来源状态、摘要 |
| 看全部需求/缺口 | 点击状态栏 `SSY Trace · 10/12 已锚定 · 2 缺口 · 1 孤立引用`，或运行 `SSY TraceWeave: 显示需求总览`；总览可搜索、按状态筛选、点击任一条进入卡片 |
| 跳到实现 | 卡片中“跳转到代码位置 →”：在编辑器打开源文件、选中并 reveal 函数声明 `anchorLine`，临时高亮标签行到声明行（约 1.8 秒，下次跳转/停用会清理） |
| 重新读取模型 | 点击面板右上角“重新加载”，或运行 `SSY TraceWeave: 重新加载模型`；正常保存模型文件会自动刷新 |
| 合成演示 | 命令面板 `SSY TraceWeave: 打开合成演示工作区`（打开 VSIX 内置工作区副本） |

命令贡献：`traceweave.openRequirement`、`traceweave.showOverview`、`traceweave.reloadModel`、`traceweave.openDemoWorkspace`。运行时另有内部命令 `traceweave.revealLocation(uid)`（供面板按钮/测试调用，不显示在命令面板）。

### 截图

下列截图来自真实 VS Code 1.151.0 扩展开发宿主（真实 Electron 窗口，浅色 Default Light Modern 主题）里的 WebviewPanel / 编辑器，而非独立仿制的网页：

- `screenshots/codelens-adm_alert.png`：真实编辑器里的 CodeLens（`src/adm_alert.c:91` 同时显示 `SSY-LLR-005` 与 `SSY-LLR-011` 两条）
- `screenshots/requirement-SSY-LLR-001.png`：已锚定需求卡片（完整正文、来源、代码实现位置）
- `screenshots/overview.png`：总览（真实统计、搜索与筛选）
- `screenshots/gap-SSY-LLR-008.png`：缺口卡片
- `screenshots/orphan-SSY-LLR-099.png`：孤立引用卡片

## 安全与实现要点

- **单一数据源**：运行时只 `readFile` 最终 `trace-model.json`；不执行模型中的任何内容，不联网，不写工作区源码。校验 `schemaVersion === "traceweave/v1"` 以及 UI 依赖的字段形状（如 `tagLine` 位于 `[commentStartLine, commentEndLine]`）。
- **Webview 安全**：严格 CSP `default-src 'none'; style-src 'nonce-…'; script-src 'nonce-…'; base-uri 'none'; form-action 'none'`；所有内联 style/script 带每次渲染的随机 nonce；无远程资源、无 `unsafe-inline`/`unsafe-eval`。所有模型动态内容（ID、标题、正文、符号、签名、文件名、来源字段、issue 等）先经 `escapeHtml` 进入文本或属性；Markdown hover 经 `escapeMarkdown` 且 `isTrusted=false`。网页内脚本为静态代码，不插值模型数据，只通过白名单 `postMessage`（open/overview/reveal/reload/openSettings）与扩展通信。
- **主题**：使用 VS Code 主题变量（`--vscode-editor-background`、`--vscode-editor-foreground`、`--vscode-descriptionForeground`、`--vscode-textLink-foreground`、字体等），并提供 light/dark/high-contrast class；监听 `onDidChangeActiveColorTheme` 重绘。浅色默认高对比、克制。
- **只读**：没有写文件、改源码、注入源码装饰持久化；临时高亮仅为编辑器 decoration，不落盘。
- **代码规模**：入口 `src/extension.ts`（激活、命令、状态、自动刷新、跳转）、`src/providers.ts`（CodeLens/DocumentLink/Hover）、`src/panel.ts`（真实单面板与消息）、`src/render.ts`（转义 HTML/CSS/总览/错误页）、`src/model.ts`（加载与校验）、`src/presentation.ts`（关系推导、行号、token、hover）、`src/types.ts`。esbuild 打包为单个 `dist/extension.js`，运行时零第三方依赖。

## 实际验证（2026-12-17，macOS arm64）

所有验证均在 `vscode-extension/` 目录执行，日志保存在 `verification/`：

| 验证 | 命令 | 实际结果 |
| --- | --- | --- |
| TypeScript 类型检查 | `npm run typecheck`（`tsc --noEmit -p tsconfig.json`） | 通过，0 错误（见 `verification/typecheck.log`） |
| esbuild 打包 | `npm run build` | 成功产出 `dist/extension.js`（约 100 KB，见 `verification/build.log`） |
| 单元测试 | `npm run test:unit`（Node 24 `node --test`） | **24 / 24 通过**：真实模型加载/摘要校验、缺失/坏 JSON/不支持版本/错误形状、1-based→0-based 行号、多 ID token、DocumentLink command URI、Hover、HTML 转义/XSS、三类卡片、总览、错误页、统计回退、路径解析（见 `verification/unit-tests.log`） |
| 真实扩展宿主集成测试 | `npm run test:integration`（`@vscode/test-electron` 4.0.0 启动 VS Code **1.151.0** stable，Electron 43.8.13；真实 `--extensionDevelopmentPath` + `ExtensionTestsPath`） | **18 / 18 检查通过**（见 `verification/integration-vscode.log`，含每次 PASS 与退出码） |
| VSIX 打包与内容核对 | `npm run package` / `unzip -t` / 解压比对 | **成功**：`dist/ssy-traceweave-shell-0.1.0.vsix`，27 个条目、约 1.9 MB；`unzip -t` 无错误；仅含 `extension/dist/extension.js`、`package.json`、`README`、`LICENSE`、`screenshots/` 与 `demo-workspace/`，**不含** `node_modules`、`.vscode-test`、`src`、`test`、`scripts`、`verification`。解压后的 `extension/dist/extension.js` 与工作区 bundle SHA-256 相同，包内模型副本 SHA-256 仍为 `2edd…db65`。日志：`verification/vsce-package.log`、`verification/vsix-contents.txt`、`verification/vsix-sha256.txt` |
| VSIX 真实安装 | VS Code 1.151.0 CLI：`--user-data-dir=/tmp/tw-install-u --extensions-dir=/tmp/tw-install-e --install-extension dist/ssy-traceweave-shell-0.1.0.vsix --force` | **成功，退出码 0**：`Extension 'ssy-traceweave-shell-0.1.0.vsix' was successfully installed.`；`--list-extensions --show-versions` 输出 `traceweave-local.ssy-traceweave-shell@0.1.0`；安装目录含 `dist/`、`screenshots/`、`demo-workspace/`（见 `verification/vsix-install.log`） |

2026-12-22 更新：`npm run test:unit` 已纳入 CI（vscode-extension 的 `frontend-build` job：typecheck + build + unit）。原断言误要求已过时的内置 demo 副本与 `engine/build/demo/trace-model.json` 逐字节相同；两者只差 `generatedAt`。现改为验证除 `generatedAt` 外所有字段完全一致；本地 Node v24.13.0 实测 **24/24 通过**。未改 demo 数据、扩展产品代码、VSIX 或冻结产物。

真实扩展宿主里 **实测** 的内容（不是单测替代）：

- `vscode.extensions.getExtension('traceweave-local.ssy-traceweave-shell')` 找到并 `activate()`，真实读取演示工作区的 `.traceweave/trace-model.json`，`getState()` 为 `ready`、digest 与真实模型一致、stats `12/10/2/83.3/14/1/15/1`。
- manifest 的 commands/configuration 贡献存在，`vscode.commands.getCommands(true)` 确认命令已注册；状态栏文本与真实统计一致。
- 打开 5 个含标注的源文件，真实调用 `vscode.commands.executeCommand('vscode.executeCodeLensProvider', uri)`：总计 **15** 条（14 `$(shield)` + 1 `$(warning)`），行号逐条与最终模型 `tagLine - 1` 一致；`SSY-LLR-001` 在 `src/adm_input.c` 0-based 第 23 行（对应 1-based 第 24 行 `* @satisfies SSY-LLR-001`），标题 `$(shield) SSY-LLR-001 · 查看低级需求`，`command=traceweave.openRequirement`，`arguments=['SSY-LLR-001']`；`src/adm_alert.c` 第 91 行（0-based 90）确实同时返回 `SSY-LLR-005` 与 `SSY-LLR-011` 两条；`SSY-LLR-099` 返回 warning CodeLens 且点击后打开孤立卡片。
- 真实调用 `vscode.executeLinkProvider`：`adm_input.c` 2 个链接、`adm_alert.c` 4 个（第 91 行两个 token 各自独立）、`adm_health.c` 4 个；`SSY-LLR-001` 的 range 字符区间精确覆盖 token，target 是 `command:traceweave.openRequirement?%5B%22SSY-LLR-001%22%5D`，tooltip 带标题与状态。
- 真实调用 `vscode.executeHoverProvider`（token 位置）：返回 Markdown 含标题、`已锚定`、正文摘要、`合成演示`；孤立 token 返回 `孤立引用`、`未找到对应需求`、`src/adm_health.c:42`。
- 真实执行 `traceweave.openRequirement`（`SSY-LLR-001`、缺口 `SSY-LLR-008`、孤立 `SSY-LLR-099`、未知 ID）、`traceweave.showOverview`：命令成功创建/复用真实的 beside `WebviewPanel`（控制器里实际 panel 对象 `isPanelOpen()===true`，`panel.title` 被设置，`webview.html` 实际被赋值），测试读取到的实际 HTML 包含完整正文、来源元数据、位置、evidence、缺口/孤立/未知提示、总览所有行与搜索/筛选；CSP 头与转义断言通过（真实模型值与该次 HTML 的转义文本）。
- 真实 `traceweave.revealLocation('loc-0013')`：`showTextDocument` 后 `activeTextEditor.document` 为 `src/adm_input.c`，selection 落在 0-based 第 25 行（`anchorLine=26`，函数声明）；孤立 `loc-0010` 落到 `src/adm_health.c` 0-based 第 43 行（`anchorLine=44`）。临时高亮 decoration 创建并定时清理。
- 自动刷新：通过 `workspace.getConfiguration('traceweave').update('modelPath', <不存在路径>)` 改配置 → 8 秒内状态变 `error`（`missing`，通知文案含路径与设置提示）、状态栏变 `$(warning) SSY Trace · 模型不可用`、原面板自动重绘“模型暂时不可用”错误页、CodeLens 变 0；清除设置后自动恢复 `ready` 与 2 条 lens。把 `modelPath` 指向 `/tmp` 的模型副本（模型目录不在工作区时仍由工作区文件夹回退解析源码）并直接改写该文件 → 文件 watcher 自动重载出现新 project 名；写入截断 JSON → 自动转 `invalid-json` 错误状态；恢复后回到 canonical 模型。
- 测试用 VS Code 为官方 stable zip（`https://update.code.visualstudio.com/latest/darwin-arm64/stable`，解压到 `/tmp/vscode-shell-app`）；临时 profile 放在短 `/tmp/twsv-*` 路径以避开 macOS Unix socket 路径长度限制（日志已记录）。测试不修改真实演示模型，仅用 `/tmp` 临时副本验证刷新。

**未在集成测试中自动化的部分（如实说明）**：

- 没有用真实鼠标/键盘自动化在 Webview DOM 里点按钮或实际 Ctrl+Click；验证的是这些按钮发出的同一套 `postMessage` 协议在扩展侧对应的命令/HTML 已接通、真实 provider 返回值、命令可执行、面板真实创建与 HTML 实际赋值。截图来自真实 VS Code 1.151.0 Electron 窗口（2880×1698 PNG，通过远程调试 `Page.captureScreenshot` 抓取，浅色 Default Light Modern 主题、全新临时 profile）；打开卡片的动作由 `/tmp` 下不随 VSIX 交付的临时测试驱动扩展调用本扩展命令完成。
- 未在 Marketplace 发布，未做代码签名、遥测、多语言 UI；窗口重开后 beside 面板不自动恢复（再次点击 CodeLens/状态栏即可）。
- 模型行号是最终模型快照；若用户在编辑器修改源码但尚未让离线引擎重新产出模型，标注位置可能暂时偏移（扩展不偷偷用未保存内容重新推导需求/覆盖率）。
- 多根工作区未提供专门选择器：`modelPath` 为相对路径时按首个工作区文件夹解析；自动发现取排序后的第一个匹配文件。可在工作区设置显式指定。
- DocumentLink/Hover 只在最终模型 `tagLine` 指向的行上识别**模型认识的 ID**；未标注的注释/任意字符串、未纳入模型的未知 token 不会凭空变成链接。

## 从源码构建/复验

```bash
cd vscode-extension
npm ci                # 或 npm install（需 npm registry）
npm run typecheck
npm run build
npm run test:unit
# 集成测试需要 VS Code stable 可执行文件；可设置 VSCODE_EXECUTABLE 指向 Code/Electron
# 本机按上文下载解压到 /tmp/vscode-shell-app 后：
npm run test:integration
npm run package      # 生成 dist/ssy-traceweave-shell-0.1.0.vsix
```

`@vscode/test-electron` 仅用于测试，不是运行时依赖；esbuild 只打包 `src/` 到 `dist/extension.js`。`.vscodeignore` 只把运行时需要的 JS、README、LICENSE 与演示工作区打进 VSIX，源码/测试/验证日志不打包。许可证 MIT（见 `LICENSE`）。
