# THIRD-PARTY-NOTICES — SSY TraceWeave `{{PACKAGE_NAME}}`

本文件是**第三方组件与许可标识的汇总说明**，不是完整许可全文，也不构成法律意见。包内自研源码/构建/文档/脚本由 SSY TraceWeave 项目贡献者提供，根 `LICENSE` 取自 `vscode-extension/LICENSE`（MIT，"Copyright (c) 2026 SSY TraceWeave local prototype contributors"）。仓库根原本没有单独 LICENSE 文件。

## 1. 随分发产物内联/包含的第三方运行时组件

| 组件 | 版本 | 用途 / 出现位置 | 许可标识（取自本地包元数据） | 上游来源 |
|---|---|---|---|---|
| React | 19.3.1 | `studio/dist/index.html`、`web/dist/index.html` 内联的 UI 运行时（经 Vite 构建打包） | MIT | <https://github.com/facebook/react> · <https://www.npmjs.com/package/react> |
| React DOM | 19.3.1 | 同上（DOM 渲染） | MIT | <https://www.npmjs.com/package/react-dom> |
| scheduler | 0.28.0 | React DOM 的传递运行时依赖，随其一起内联 | MIT | <https://www.npmjs.com/package/scheduler> |

- `web/dist/trace-model.json`、`studio/dist/*.json`、各 demo/证据 JSON 为项目自研数据，不含第三方内容。
- VSIX `vscode-extension/dist/ssy-traceweave-shell-0.1.0.vsix` 仅含项目自研扩展代码（esbuild 打包）、`extension/LICENSE.txt`、README、截图、示例工作区；**没有第三方 npm 运行时依赖**（`dependencies` 为空）。其 `devDependencies` 仅参与构建/测试，不随 VSIX 分发。
- Python 引擎、层级、onboarding、doors/doors_sync/doxygen 工具、桥、研究原型均为**纯 Python 标准库**代码，无 pip 第三方运行时依赖；运行所需的 Python 解释器由现场系统提供（Python Software Foundation License，未随包捆绑）。
- **rc2 新增 `scale_lab/`**：Python 数据生成器/只读索引为项目自研 stdlib 代码，使用 Python 自带 SQLite / FTS5（SQLite 属公共领域，随系统 Python，不单独分发）；`prototype/` 为项目自研原生 JS/CSS/HTML（无第三方图表/图形库）；随附的 prototype `preview-*.png` 为自有原型截图。无新增第三方运行时组件或字体/图标包。
- 图片/截图/WEBP/内嵌图来自本项目应用截图、合成演示数据或自行绘制的 SVG；未发现随包的第三方图库/字体/图标资产（界面使用系统字体）。若源所有者认为有遗漏，以源资产清单为准。

> **许可文本保留情况（待办）**：`studio/dist/index.html` 与 `web/dist/index.html` 为压缩内联构建，未逐份附带 React/ReactDOM/scheduler 的 MIT 版权与许可全文；仓库中也没有面向发布的完整第三方 NOTICE 文件。本汇总表不等同于履行 MIT 的"保留版权与许可声明"义务。**正式对外分发前，请源 owner/法务在源 `studio/`、`web/` 构建产物中保留第三方许可文本并随包分发；或经法务确认此汇总方式足够。** 本次仅内部试用候选，特此如实标注。

## 2. 仅构建/测试期使用的直接开发依赖（`node_modules` 不随包分发）

以下来自 `studio/package.json`、`web/package.json`、`vscode-extension/package.json` 的 `devDependencies`；许可证标识取自本地 `package.json` 元数据。它们不进入 `dist/index.html` 运行时代码（打包器运行时辅助除外），也不随本包分发，列出供审计与重建参考。

| 组件 | 版本 | 用途 | 许可标识 | 来源 |
|---|---|---|---|---|
| vite | 7.3.8 | studio/web 构建/开发服务器 | MIT | <https://www.npmjs.com/package/vite> |
| @vitejs/plugin-react | 5.2.0 | React JSX 构建插件 | MIT | <https://www.npmjs.com/package/@vitejs/plugin-react> |
| vite-plugin-singlefile | 2.3.4 | 将 JS/CSS 内联为单文件 | MIT | <https://www.npmjs.com/package/vite-plugin-singlefile> |
| typescript | 5.9.3 | 类型检查/编译（studio、web、vscode-extension） | Apache-2.0 | <https://www.npmjs.com/package/typescript> |
| playwright-core | 1.66.0 | 无头 Chromium 自动 QA（仅测试，不随包） | Apache-2.0 | <https://www.npmjs.com/package/playwright-core> |
| rollup | 4.71.1 | Vite 传递打包器（dev 链） | MIT | <https://www.npmjs.com/package/rollup> |
| esbuild | 0.28.2 | VS Code 扩展打包（dev）；Vite 传递依赖 | MIT | <https://www.npmjs.com/package/esbuild> |
| @types/react | 19.2.14 | TypeScript 类型声明（dev） | MIT | <https://www.npmjs.com/package/@types/react> |
| @types/react-dom | 19.2.3 | TypeScript 类型声明（dev） | MIT | <https://www.npmjs.com/package/@types/react-dom> |
| @types/node | ^22.10.0 | 类型声明（vscode-extension dev） | MIT | <https://www.npmjs.com/package/@types/node> |
| @types/vscode | 1.85.0 | VS Code API 类型声明（dev） | MIT | <https://www.npmjs.com/package/@types/vscode> |
| @vscode/vsce | 4.1.1 | 打包 VSIX（dev） | MIT | <https://www.npmjs.com/package/@vscode/vsce> |
| @vscode/test-electron | 4.0.0 | 真实 VS Code 扩展宿主集成测试（dev） | MIT | <https://www.npmjs.com/package/@vscode/test-electron> |

- 本地 `node_modules` 实际还包含上述包的传递依赖（如 `@babel/*`、`postcss`、`nanoid`、`picocolors` 等），其许可证未逐一列在此表；它们同样**不随包分发**，完整清单与文本见源工作区各 `package-lock.json` / `node_modules/*/LICENSE`。
- 各包的具体版本以源 `package-lock.json` 锁定为准；本表版本为交付快照时 `node_modules/*/package.json` 的读数值。

## 3. 现场可选外部工具（不随包、由使用方自备）

| 工具 | 说明 | 许可提示 |
|---|---|---|
| Python 3.10+ | 运行包内 CLI/自检；纯标准库 | PSF License 2.0（以官方发布为准） |
| 现代浏览器（Chromium/Chrome/Edge/Safari/Firefox 等） | 打开纯静态 Studio/报告 | 各自许可，不随包 |
| CMake、Ninja、C/C++ 工具链 | 仅当现场重跑 `project_import` 真实测试/示例需要 | 各自许可（CMake BSD-3-Clause、Ninja Apache-2.0 等，以官方为准） |
| Doxygen 1.18.x | 可选、现场自备官方版本；包内不含二进制 | GPL-2.0（以官方发布为准；仅作为独立进程使用，不链接分发） |
| VS Code ≥ 1.85 | 安装可选 VSIX | Microsoft 许可/开源组件各自许可 |
| IBM Rational DOORS | 未随包，未实测 | 商业软件，使用方自有许可 |

## 4. 来源与核对方式

- 本表的版本/许可证标识读取自交付快照的 `studio/node_modules/{react,react-dom,scheduler,vite,...}/package.json`、`vscode-extension/node_modules/.../package.json` 的 `version`/`license` 字段，以及对应 `package.json` 的依赖声明。原始字段可通过源工作区复核；发布包不包含 `node_modules`。
- 未逐一核验每个包内 `LICENSE` 全文与 npm registry 当前页；本表不编造未读到的许可正文，不把"MIT 标识"当完整义务履行。正式外发/法务审查请以各组件原始 `LICENSE` 全文为准（源工作区 `node_modules/*/LICENSE*` 可查，或按上表来源地址获取）。
- `LICENSE`（包根）只覆盖本项目贡献者原创内容（取自 `vscode-extension/LICENSE`）；它不替代任何第三方许可。

## 5. 待办（给源 owner，不阻塞内部试用）

1. 在 `studio/dist/index.html`、`web/dist/index.html` 的分发物中随附 React/ReactDOM/scheduler 的 MIT 许可与版权行；或在仓库根/构建产物中建立完整 `THIRD-PARTY-NOTICES` 文本并让构建自动保留。
2. 由源 owner/法务确认项目根 LICENSE 是否统一（当前仅 `vscode-extension/LICENSE` 有 MIT 文本，仓库根无独立 LICENSE；本包根 `LICENSE` 是从该文件复制的副本）。rc2 的 `scale_lab` 无新增第三方运行时依赖，但若原型预览/设计文档引用了外部资产请一并核对。
3. 如未来引入任何第三方运行时/字体/图标/测试数据，请同步更新本文件与源 NOTICE。
