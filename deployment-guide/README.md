# SSY TraceWeave 溯织 · 离线部署与使用指南（源与 QA）

本目录是根 [DEPLOYMENT-AND-USAGE-GUIDE.html](../DEPLOYMENT-AND-USAGE-GUIDE.html) 的可重建源、离线素材、真实浏览器 QA 与预览。最终交付物是**一个自包含 HTML**：CSS、JS、7 幅 WebP 截图全部内联；`deployment-guide/**` 本身不随离线包分发。

## rc1 · 第一版内网试用候选（已锁定）

| 项 | 值 |
|---|---|
| Edition | `0.1.0-rc1` · 第一版内网试用候选 · 内网试用版 / Intranet Trial Edition |
| 包名 | `ssy-traceweave-0.1.0-rc1` |
| 归档内路径 | `ssy-traceweave-0.1.0-rc1/DEPLOYMENT-AND-USAGE-GUIDE.html`（包根） |
| 根文件 | `DEPLOYMENT-AND-USAGE-GUIDE.html` |
| 字节数 | **1,375,862 B** |
| SHA-256 | `ab8685a45abf732609ce36347faba1a3d870c0f73951212c77dc4c82e2261bdd` |
| rc1 不可变副本 | `deployment-guide/DEPLOYMENT-AND-USAGE-GUIDE-rc1.html`（同字节同哈希） |
| 范围口径 | 旗舰旧构建 `257101b1…e87a9e` / QA 无头 Chromium 247/247；需求全景仅四列 24 节点合成演示（TOP4/HLR8/LLR12，25 links），不支撑 5k–6k 真实全量；rc2 不在 rc1 包。Safari 打印按最终报告的 rc1 真实系统预览复测：Partially Fixed，可读但 3 页分页不均，且未实际打印/存 PDF；归档优先 Chromium。 |
| 归档哈希 | **不写入指南**（避免自引用循环）；以交付方最终 `release/LATEST.json` / 校验清单为准。rc1 最终归档由 release-packager 重算，部署后核对包内指南哈希应等于上值。 |

rc1 于 2026-12-17 16:13 CST 锁版；锁定后不再覆盖根或 rc1 副本。后续 rc2 使用独立文件名/edition，不改 rc1。

## rc2 · 第二版内网试用候选（独立文件，已锁版）

| 项 | 值 |
|---|---|
| Edition | `0.1.0-rc2` · 第二版内网试用候选 · 内网试用版 / Intranet Trial Edition |
| 包名 | `ssy-traceweave-0.1.0-rc2` |
| 交付源文件（本目录） | `deployment-guide/DEPLOYMENT-AND-USAGE-GUIDE-rc2.html`（release-packager 复制到 rc2 包根 `DEPLOYMENT-AND-USAGE-GUIDE.html`） |
| 字节数 | **1,411,699 B** |
| SHA-256 | `f6f8e42782a94cafff70b39ecb59ba503aaba674711f36c1c8597d381bcaef32` |
| 关联旗舰 | `studio/dist/index.html` 1,071,054 B SHA-256 `bea3892d5ad3aa6b9e337a0427d4c5622c8477796026d6f7a110411e6ed07172`；Studio QA 无头 Chromium **276/276**（旧核心 A–I 121 + 新/改写 155），0 console error；生成的 rc2 指南只陈述该事实，不代替主验收放行。 |
| 新主视图 | 第五导航 **聚焦追溯**（检索优先 · 局部展开），旧 rc1 四列 24 节点全图删除；路线 C 全部按 rc2 真实操作重写。 |
| 6k 实测 | 路线 C / 第 11 章写入最终 QA：6k 合成夹具（6000 需求/14559 链接/5208 代码位置/95 层间缺口）Chromium 首屏 474ms、搜索 29ms、选中 31ms、DOM 215→603；高扇出 HLR-0007 上游321/下游343/关联代码546/路径321 分页。明示 **QA 路由注入、不是随包 dist 默认内置真实项目**。 |
| 已知限制 | 搜索为关键词子串/AND 非语义；范围/状态/页码不写入 URL；仅浅色；doors_sync 同步中心 UI 未集成；rc2 真 Safari 打印/布局定向复测待完成（仅 rc1 报告记载 Partially Fixed，不冒称 rc2 Safari 已测）；6k 是合成夹具非真实客户数据；同 rc1 的未鉴定/DOORS/Doxygen/CMake 边界。 |
| 截图 | 8 幅 WebP 内嵌：rc2 最终总览、追溯工作台、聚焦追溯初始、HLR-005 局部证据链、adm_alert_update 代码多链、6k 合成夹具、DOORS 交接、证据报告。旧 `premium-lineage-*` 不引用；Visual Studio Code 需求卡在 rc2 指南仅文字说明（薄壳未改）。 |
| 真实 QA | `rc2/qa/qa-results.json`：**45/45 通过**，0 console/page error，0 外部 HTTP 请求；8 幅图全部 WebP data URI 且解码；1440/1024/768/390 无横向页面溢出；搜索/复制/勾选/重置/键盘可用。 |
| 打印 | `rc2/preview-print.pdf` 为最终 HTML 真实 Chromium A4 **36 页**，pypdf 每页 ≥316 字符无空白/窄列页，逐页 PNG 在 `rc2/qa/print-pages/`；目检路线 C 图片页、代码表/正文页、导入页均全宽可读、页脚页码 x/36。pdf 是自测输出，不是旗舰证据报告。 |

rc2 源与构建：`rc2/template.html`（由 rc1 模板 fork，仅改版本与 rc2 事实/操作；A–F 路线结构沿用）、`rc2/route-c.html`（新路线 C 源，应用时嵌入）、`rc2/guide.js`（只改搜索提示默认词）、共享 `report.css`、`rc2/assets/*.webp`。构建只写独立输出，不触碰根或 rc1 副本：

```bash
python3 deployment-guide/build.py --edition rc2 \
  --config deployment-guide/rc2/release-config.preview.json \
  --out deployment-guide/DEPLOYMENT-AND-USAGE-GUIDE-rc2.html \
  --result-json deployment-guide/rc2/build-result.json
node deployment-guide/rc2/qa/qa-guide.cjs
```

`rc2/release-config.preview.json` 仅提供版本/包名/标签令牌（由 rc1 配置复制并改 rc2 字段）；不修改 `packaging/**`。rc2 截图源由 `prepare_assets.py --edition rc2` 取自 `docs/screenshots/premium-{overview,studio,assurance,focus-search,focus-evidence,focus-code,premium-focus-scale-6000,import-handoff}.png`。验证完成后 rc2 HTML 锁定为上述 SHA，不再修改。

### 2026-12-17 16:45 CST 最终锁版备注（rc2）

- 指南正文补充最终事实：6k 由 QA 路由注入（不是 dist 内置真实项目）；检索为关键词子串/AND 非语义、scope/status/page 不入 URL、仅浅色主题、同步中心 UI 未做；Safari rc2 打印/布局定向复测尚待完成，报告最新追加可覆盖此注。
- rc2 路径与哈希以本条和 release-packager 的 rc2 LATEST/README 为准；rc1 根 `DEPLOYMENT-AND-USAGE-GUIDE.html`、`deployment-guide/DEPLOYMENT-AND-USAGE-GUIDE-rc1.html` 及 rc1 归档保持 ab8685… 不变。

## 重建

排版源在 `template.html`、`report.css`、`guide.js`；截图源映射在 `prepare_assets.py`；`assets/*.webp` 是已压好的内嵌素材（合计 832,312 B）。

```bash
# 仅重建自包含 HTML：系统 Python 3 标准库即可；版本/包名从 packaging/release_config.json 读取
python3 deployment-guide/build.py --result-json deployment-guide/qa/build-result.json

# 仅在需要重压截图时（作者机需 Pillow）：源：最终 docs/screenshots/premium-*.png 与 vscode-extension/screenshots/requirement-SSY-LLR-001.png
python3 deployment-guide/prepare_assets.py
```

`build.py` 做严格占位替换、白名单路径检查、禁用本机路径/秘密样式检查、7 张 WebP data URI 内嵌、必需事实片段检查，源模板必须使用版本令牌。构建不联网。`deprecated` 的早期编号仅出现在内部 QA 留档，不进入最终 HTML。

## 设计与阅读功能

- 深墨色现场手册书脊 + 暖纸正文 + 深青主强调 + 暖铜边界提醒；衬线大标题/章节号、无衬线正文、等宽命令形成编辑层次，不照搬交付评审报告的双栏封面。
- 单文件自包含，`file://` 与完全断网可用。零 CDN、零远程字体、零遥测、零账号。
- 顶部阅读进度、桌面 sticky 章节目录与滚动高亮、窄屏 off-canvas 目录（Esc 可关并还原焦点）。
- 本地快速搜索对话框（Ctrl/⌘ K，↑/↓/Enter/Esc），只索引本文件 DOM；深链均为合法页内锚点。
- 代码块可复制（Clipboard API + 旧式降级，中文“已复制”反馈 + live 状态）。
- 六条路线 A–F 的“核对后勾选/已核对”可键盘操作，仅存 `localStorage`（键 `ssy-tw-guide:checks:v1`）；刷新保留；第 10 章可清除，打印隐藏控件。
- 语义标题层级、跳至正文链接、ARIA 状态、`:focus-visible`、`prefers-reduced-motion`、颜色不单通道（标签/图标/文本类别同时表达）。
- 打印 @page A4；隐藏交互控件/侧栏；章首新页；线性化代码/表格/提示；避头尾与重复表头；正文块均为自然宽，不出现把正文挤成单字的栅格列。

## 真实浏览器 QA（rc1 锁定字节）

在真实 Chromium（`chrome-headless-shell` cached 1208，经工作区 `studio/node_modules/playwright-core` 1.66 驱动）以 `file://` 打开根 HTML；不用服务器、不执行页面外远端代码。

- 结果：`qa/qa-results.json` — **45 / 45 通过，0 失败；consoleErrors=0；pageErrors=0；failedRequests=0；externalHttpRequests=0**。唯一 `request` 为 `file://` 文档自身。
- 截图：`preview-overview.png`（1440×1000 首屏），`preview-tablet-1024.png`、`preview-tablet-768.png`、`preview-mobile.png`（390×844）、`preview-mobile-toc.png`（目录开）均为真实 Chromium 渲染。`qa/scroll-*.png` 为屏幕滚动抽查样本。
- 1440×1000：侧栏 288px，工作区 1152px，双列封面，5 分钟启动卡全部在首屏内；文档宽 = 视口宽。
- 1024×900 / 768×900 / 390×844：侧栏离屏且工作区满宽，全部无横向页面溢出；390 菜单可开、`aria-expanded` true、Esc 关并还焦点、提到 `#sidebarClose`。
- 7 张图均为 `data:image/webp;base64,…` 并实际解码 >0，alt 文本 ≥24 字符；当前非懒加载，打印一定带图。
- DOM：1 个 h1；h2=12（11 章+启动卡）、h3≥18、h4≥10；11 个 chapter + 6 个 route；25 个可复制示例（实际计数见 results）；页内 `href="#…"` 全部命中，无外部/相对资源；无重复非空 id。
- 交互：搜索 “Safari” 返回多个章节，Esc 关闭，Ctrl/⌘K 再开；复制按钮给出即时反馈；勾选 2 项后计数与 localStorage 可用，reload 后恢复，reset 后归零。`prefers-reduced-motion` 下 `scroll-behavior:auto` 且页面可用。

### 打印验收（rc1 最终版）

- `preview-print.pdf` 为从最终根 HTML 用 Chromium `page.pdf` 生成的真实 **A4 35 页** PDF（约 12.1 MB，嵌入截图；用 `preferCSSPageSize` 与 `displayHeaderFooter` 在页脚加工作手册标题和 `当前页 / 35` 页码；用户浏览器直接打印时页眉页脚由浏览器决定，页数可因软件/字体略变）。
- pypdf 对全 35 页文本抽取：总约 5.7 万字符，**每页均 ≥329 字符，无空白页/孤行页/单字窄列页**；页码 `x / 35` 正常；关键文本可抽取（`5 分钟最短路径`、`先验证，后解压`、`RESULT: PASS`、`SSY-LLR-003`、`SSY-LLR-011`、`CAND-SSY-LLR-013`、`PROPOSED_NOT_APPROVED`、`SSY-HLR-008`、`traceweave.modelPath`、`Safari 打印` 等；中文全角/兼容字形会由 PDF 抽取规范化，故关键词比对去空白并做字形归一）。
- `qa/print-pages/page-*.png` 为逐页真实光栅（PDFKit）；人工目检第 1 页（单页封面+完整最短路径卡）、第 2 页（目录树表）、第 14 页（路线 C 40 行表格/正文全宽）、第 21 页（路线 F 全宽）等关键页，确认无旧版窄列问题。最终版通过两轮修复：① 屏幕 `.route-block` 直接子项显式归第二列并移除懒加载；② 打印态 `.route-block`/`.meaning`/`.callout` 完全线性化为 block，消除续页把正文挤入首列的残留。
- 早期 73 页和 36 页中间 PDF 已被最终 35 页版本覆盖，不随交付；其发现记录在对话与 QA 脚本演进中，不进入指南。`preview-print.pdf` 为生成物，不应与包内旗舰证据报告参考 PDF 混淆——后者是 `studio/qa-artifacts/evidence-report-A4.pdf`。

### 重新跑 QA

```bash
node deployment-guide/qa/qa-guide.cjs
# 重新生成 PDF 的页面 PNG（macOS 可选，需 Swift/PDFKit）：
swift -module-cache-path /tmp/tw-swift-cache delivery-report/rasterize.swift deployment-guide/preview-print.pdf deployment-guide/qa/print-pages page 900
```

脚本里的可执行文件路径只存在于 QA 脚本与本说明的构建环境，不进入最终 HTML；QA 截图/源和构建脚本在本目录，不随离线包。

## 源文件清单

| 路径 | 作用 |
|---|---|
| `template.html` | 全部正文、导航、对话框、版本占位 `{{VERSION}}`/`{{PACKAGE_NAME}}` 等 |
| `report.css` | 屏幕/响应式/打印样式 |
| `guide.js` | 零依赖本地交互 |
| `prepare_assets.py`、`assets/*.webp` | 截图压缩源映射与 7 幅最终 WebP |
| `build.py`、`qa/build-result.json` | 纯标准库构建、最终字节/哈希/内嵌图元数据 |
| `DEPLOYMENT-AND-USAGE-GUIDE-rc1.html` | rc1 锁版副本（保存交付字节，不受未来 rc2 源更新影响） |
| `preview-overview.png`、`preview-print.pdf`、`preview-mobile*.png`、`preview-tablet-*.png` | 真实浏览器与真实 PDF 预览 |
| `qa/qa-guide.cjs`、`qa/qa-results.json`、`qa/print-pages/` | 真实验收脚本、45 项结果与逐页打印证据 |
| `qa/scroll-*.png`、`qa/probe-workbench.png` | 排版/路由滚动抽查；`probe-*` 为探索时留存，不用于验收 |

## 证明与使用边界

指南复述并编排本快照的作者文档、最终 QA 与最终独立用户报告，不新增产品功能、不改变认证/资格状态。截图均为合成数据。任何现场适配（其他 CMake 版本/OS、真实 DOORS、Doxygen 闭环等）都按指南第 06/09 章标为条件性/未实机；工具鉴定未进行、无 TQL。真实内网反馈按第 09 章模板脱敏回传。
