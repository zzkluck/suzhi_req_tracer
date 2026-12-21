# 第三方组件与许可声明（Third-Party Notices）

本文件是**仓库级入口与待复核清单**，不是完整许可全文，不构成法律意见，也不声明已完成合规审查。发布前请源所有者与法务复核。

## 项目原创内容

- 根 [LICENSE](LICENSE) 为 MIT License，逐字节复制自 `vscode-extension/LICENSE`：`Copyright (c) 2026 SSY TraceWeave local prototype contributors`。它覆盖项目贡献者原创的源码、脚本、文档，不替代任何第三方许可。
- 该版权行/许可适用性、以及是否把根 LICENSE 统一到全部目录，**待源所有者与法务复核**。本仓库未添加其他许可证、版权人、CLA 或商标声明。
- 演示模型、CSV/XML/GTest 夹具、lab 输出均为**合成/研究数据**，不是第三方客户数据。历史研究目录 `research/gtest/` 引用的 GoogleTest 1.18.0 上游源码/构建物位于本机忽略目录 `.sources/`、`.build/`，**不在本仓库**；其许可以上游发布为准。

## 随发布产物分发的第三方运行时

打包时的完整汇总表在 [`packaging/templates/THIRD-PARTY-NOTICES.md`](packaging/templates/THIRD-PARTY-NOTICES.md)（会随发布包渲染为包内说明，含版本、用途、许可标识与上游来源）。已知要点：

| 组件 | 版本 | 出现位置 | 许可标识（元数据） |
|---|---|---|---|
| React / React DOM | 19.3.1 | `studio/dist/index.html`、`web/dist/index.html` 的内联运行时（构建产物本地生成，不入库） | MIT |
| scheduler | 0.28.0 | React DOM 传递运行时，同上 | MIT |

- 构建/测试期开发依赖（Vite、TypeScript、Playwright、esbuild、vsce 等）见各 `package.json`/`package-lock.json` 与上述汇总表；`node_modules/**` 不入库、不随包。
- 纯 Python 组件只用标准库；可选外部工具（Python、CMake、Ninja、C 编译器、Doxygen、VS Code、IBM Rational DOORS）由使用方自备，不随仓库分发二进制。
- **待办（法律/源 owner）**：内联 `dist` 中 React/ReactDOM/scheduler 的 MIT 版权与许可全文保留方式；完整 NOTICE 的生成与随包分发；确认根 LICENSE 的统一适用。详见模板第 4、5 节。

## 引用与证据

- 技术文档引用的标准、工具与产品名称属于各自权利人，仅作说明/比较；不表示背书或授权。
- 如你认为仓库缺少某第三方许可文本或有错误，请按 [SECURITY.md](SECURITY.md) 的私密渠道或由维护者内部渠道联系，不要公开粘贴真实客户数据。
