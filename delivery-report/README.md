# 交付评审报告 · 源文件与复跑说明

最终主交付是仓库根目录的 [`delivery-report.html`](../delivery-report.html)：单文件、离线自包含中文评审报告（8 章 + 封面，5 张内嵌 WebP 截图，无外部字体 / 脚本 / 网络请求）。

## 目录

| 路径 | 说明 |
|---|---|
| `../delivery-report.html` | 最终交付报告（约 1.05 MB，构建时 SHA-256 `614a6b0be794cb8e08a1c4eb0dba31ab3b23bb0cf6021bd6b5b73735bfe9e0b9`） |
| `template.html` | 报告正文模板（含全部章节、图注、450+ 内联 SVG 架构图）；构建时注入 CSS / JS / 5 张图 |
| `report.css` / `report.js` | 版式系统（含 1440 / 1024 / 390 响应式与 `@media print`）与渐进增强脚本（目录滚动定位、进度、移动端目录、复制哈希、打印按钮） |
| `build.py` | 构建 + 独立实测：计算工作区文件哈希、压缩截图、生成 HTML 与 `build-manifest.json` |
| `assets/*.webp` | 由 `docs/screenshots/premium-*.png` 与 VS Code 需求卡截图压缩得到的内嵌图源 |
| `build-manifest.json` | 本次构建登记：HTML / 模型 / 红队报告 / VSIX / QA / 资格自检 / 5 图指纹 |
| `qa.mjs` / `qa-results.json` | 真实 Chromium 验收脚本与结果（38/38 通过） |
| `preview-overview.png` | 1440×1000 首屏真实浏览器预览（含封面全部关键边界） |
| `preview-print.png` / `preview-print.pdf` | A4 打印版第 1 页预览与 23 页 PDF（实际导出）；`preview-print-pages-1/2.png` 为全页缩略总览 |
| `preview-1024.png` / `preview-mobile.png` / `preview-mobile-toc.png` | 1024 宽与 390 宽真实浏览器预览 |
| `rasterize.swift` / `review-shots.mjs` | 打印 PDF 栅格化与人工巡检截图辅助脚本（macOS，可选） |

## 重建

在仓库根目录（需要带 Pillow 的 Python；本机可用 DSH 运行时自带 Python）：

```bash
python3 delivery-report/build.py   # 需要 Pillow（任意带 Pillow 的 Python 3 环境）
node delivery-report/qa.mjs
```

`qa.mjs` 使用工作区已有 `studio/node_modules/playwright-core` 与 Playwright 缓存中的 `chromium_headless_shell-1208`（可用 `CHROME_BIN` 覆盖）。它会重新写出 `preview-overview.png`、`preview-1024.png`、`preview-mobile*.png`、`preview-print.pdf` 以及 `qa-results.json`，并重新截取 `qa-shots/` 供人工巡检；`preview-print.png` 是 `preview-print.pdf` 第 1 页的 2000px 栅格版。`qa.mjs` 在 `file://` 页面实测锚点/相对链接、5 张图解码、1440/1024/390 无横向溢出、无 console error / pageerror / 失败请求 / 外部网络、目录滚动联动、移动端目录 dialog、复制反馈、打印 CSS 与 PDF 导出。

## 内容口径（固化于 2026-12-17 终态）

- 最终 R4 冻结：`2026-12-17T04:53:24Z`；演示模型 `engine/build/demo/trace-model.json` SHA-256 `524f4012…716e39`，`generatedAt 2026-12-17T04:53:14Z`、`demo:true`、12 需求 / 10 covered / 2 gaps / 83.3% 标注覆盖 / 14 valid / 1 orphan / 15 annotations / issues 1。
- 引擎 **299 tests OK**（117 + 23 + 159 GTest 域）；独立红队最终检查 57/57 满足 + 强化探针 3/3 OK，RT-01..08 全部 Closed；Git 版本基线 N/A（无 git 仓库，按文件 SHA-256 固化）。
- Studio QA 121/121、web 30/30、VSIX 24/24 + 18/18；Doxygen 原生实测、XML 桥 27 tests 但主 engine verify 仍 rc1；DOORS/DXL 未实机（25 本地 tests 仅合成 CSV）；DO-330 为 DRAFT/TEMPLATE：13 份 Markdown、44 条 TW 需求底稿（自检 exit 0；开发候选 28 非资格通过率；无 TQL / 无批准）。
- 所有运行数字来自合成 ADM / 合成 lab / 合成 GTest fixtures；本报告不构成适航符合性声明、验证结论或工具鉴定。交付后新增的 CMake 项目导入与 DOORS 交接设计正在另行研发，不在本报告验收范围。

如工作区后续变更（模型、资格终态、界面重建等），请重新运行 `build.py` 与 `qa.mjs`，不要手工改 HTML 中的指纹或数字。
