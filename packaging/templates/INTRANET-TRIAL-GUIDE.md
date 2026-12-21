# 内网实测指南 — SSY TraceWeave `{{PACKAGE_NAME}}`（rc2）

> 给**内网实测人员/用户**：把这包拿进隔离内网后，按本文从解压校验走到 rc2 核心路径试用；也可先看带图、可打印的 **`DEPLOYMENT-AND-USAGE-GUIDE.html`**（rc2 edition，与本文互补）。  
> 这是 **{{LABEL}}** 的试用，不是认证发布；**全部为合成演示/合成基准数据**。不要连接生产 DOORS、不要填真实项目/客户数据、不要带出 token/cookie/账号信息。  
> 预计：必做 §1–§4 约 20–30 分钟；可选 §5–§8 每项 10–20 分钟。**rc2 当前为新试用首选；rc1 归档仍可用但已冻结为历史，不建议新试用再用 rc1。**

## 0. rc2 有什么新变化（先读 30 秒）

- 第五导航从旧「需求全景」改为 **「聚焦追溯」**：**检索优先 + 聚焦局部证据链**。不再绘制全量节点/连线/四列泳道；打开先看到搜索框（支持需求编号、中文标题/正文关键词、代码符号、文件名）；结果分页（20 条/页），选中后右侧只展示该需求的局部证据链（身份/状态/正文、直接上下游与精确计数、少量路径示例、关联代码位置、层间缺口/孤立引用说明）。
- rc2 自动化 QA **276/276**（无头 Chromium；legacy 121 保留 + 新/改写 155，含 **S 6,000 条合成需求规模场景 32/32**）。当前包内 QA/README：`generatedAt 08:41:30.742Z`，`boot477ms / search15ms / hubSelect22ms / hubDetailEls603`；部署指南记录首次 run `474/29/31`（同 dist、同 276/276，单机波动非 SLA）。
- **dist 仍只带 24 条 demo 模型**；6,000 夹具只在 QA 中注入，不随本包（`scale_lab` 只带精简基准/生成器/源码，可现场生成复现）。
- **rc2 真实 Safari 复测尚未完成**（报告仅 rc1 历史）；见 §4 T4 与 `RELEASE-NOTES.md` §4。

---

## 1. 接收、解包与完整性（必做）

1. 核对**归档文件**字节数/SHA-256（值见 `release/README.md`、`release/LATEST.json` 或交付消息）：Windows PowerShell `(Get-FileHash .\ssy-traceweave-{{VERSION}}.zip -Algorithm SHA256).Hash.ToLower()`；cmd `certutil -hashfile ssy-traceweave-{{VERSION}}.zip SHA256`；macOS `shasum -a 256 …zip`；Linux `sha256sum …zip`。
2. **完整解压**到本地空目录（不要只拖出单个 HTML；Windows 路径过长可用 7-Zip 或 `tar -xf …zip -C C:\tw\` 到短目录）。解出顶层 `ssy-traceweave-{{VERSION}}/`。
3. 在包根运行自检（纯 stdlib，不联网不安装）：

   ```bash
   python3 tools/verify_release.py            # Windows: py -3 tools\verify_release.py
   python3 tools/verify_release.py --run-tests --json-out selfcheck.json
   ```

   期望末行 `RESULT: PASS`；`--run-tests` 期望 `Tests: 590 passed, 1 auto-skipped … 591 expected`、`suitesFailed=0 suitesSkipped=0`（或另见缺 CMake/Ninja 时 `project_import` 明确 SKIP，SKIP 不算通过）。没有 Python 可手工核对 `SHA256SUMS`（macOS `shasum -a 256 -c SHA256SUMS`；Linux `sha256sum -c SHA256SUMS`），静态 Studio 仍可直接打开。
4. 记录 `selfcheck.json`、OS、Python、浏览器版本。包内 Python 组件要求 ≥3.10（实测 3.14.6）。

---

## 2. 打开 rc2 旗舰 Studio（必做）

1. **方式 A（最简）**：双击 `studio/dist/index.html`（单文件；`file://` 自动回退内嵌 24 demo 快照，不联网）。
2. **方式 B（HTTP，推荐）**：包根执行其一：Windows 双击 `tools\Start-Studio.cmd` 或 `py -3 -m http.server 4319 --bind 127.0.0.1 --directory studio\dist`；macOS/Linux `sh tools/start-studio.sh` 或 `python3 -m http.server 4319 --bind 127.0.0.1 --directory studio/dist`；打开 <http://127.0.0.1:4319/>（仅回环；Ctrl+C 停）。
3. 先在总览确认基线：五个主导航 **总览 / 追溯工作台 / 覆盖与缺口 / 证据报告 / 聚焦追溯** + 右上「导入项目」；统计 **12 条 LLR、10 条已锚定、2 条缺口（SSY-LLR-008/009）、14 个有效代码位置、1 条孤立引用（SSY-LLR-099 → `src/adm_health.c:42`）、15 条标注、声明覆盖率 83.3%**；页面合成/非认证/“标注覆盖率≠验证覆盖”免责声明可读。**不应再看到旧「需求全景」四列全图**。
4. 记录：OS、浏览器名+版本、包版本 `{{VERSION}}`、打开方式、窗口尺寸、控制台是否无 error。

---

## 3. rc2 核心试用路径（必做；逐项记录）

### T1 · 总览与边界
同 rc1 基线（见上）：统计一致、筛选/查看缺口/孤立引用可达；合成演示/非认证/覆盖≠验证文案清楚；发现夸大表述请记为问题。

### T2 · 追溯工作台（未变）
进入「追溯工作台」：选 `SSY-LLR-005` 看多锚点切换；点源码内 `@satisfies SSY-LLR-…` 跳转；搜索 `SSY-LLR-001/008` 与不存在编号；`Ctrl+K`/`⌘K` 命令面板搜「聚焦」「导出」等并跳转；工作台顶部层级上下文面包屑与「聚焦追溯」入口可往返（rc2 命名已从“需求全景”改为“聚焦追溯”，旧 U-19 深链 hash 在 rc2 应已同步，见 `studio/README.md` §2）。

### T3 · 覆盖与缺口（未变）
「覆盖与缺口」> `SSY-LLR-008/009` 显示缺口空态与说明，不伪造实现；孤立引用 `SSY-LLR-099` 标为未知引用给解释；不当作正式需求。

### T4 · 证据报告：CSV 导出与打印（UI 未变；Safari rc2 待测）
「证据报告」> 展开矩阵；点「导出追溯矩阵 CSV」：**表头 20 列、17 数据行、每行 20 字段；14 VALID_ANCHOR + 2 GAP_NO_CODE_ANCHOR（008/009）+ 1 ORPHAN_REFERENCE**（参考 `studio/qa-artifacts/exported-trace-matrix.csv`）。打印 A4 纵向：自动化有无头 Chromium 的 A4 2 页 PDF / 版式截图；**rc1** 独立用户在真实 Safari 的定向复测判定 **U-02 打印 Partially Fixed**（竖排已修、单列可读；3 页分页不均；仅预览未实际打印/存PDF）。**rc2 的真实 Safari 打印/界面复测尚未完成**——请在你的浏览器（至少 Chrome/Edge + Safari）实际预览/另存 PDF 并记录：来源与校验是否全宽可读、12 来源文件与完整 DOORS SHA-256 是否可抽取、是否竖排/遮挡/孤页、页数。**不要写“Safari rc2 已验证/完全修复”**；若发现竖排等严重问题请附实际预览截图/PDF。

### T5 · 聚焦追溯（rc2 新旗舰核心；重点）
1. 点顶部「聚焦追溯」：首屏应是**搜索框 + 层级范围 chips + 状态 facets + 检索提示/示例**，而不是全量图/全量列表。默认应显示「检索优先 · 局部展开」说明、`24 条需求 / 13 个代码位置`、层间缺口 1 处提示；**没有旧四列泳道/全局节点连线 DOM**。
2. 在搜索框输入 `SSY-HLR-005`（或点示例 `SSY-HLR-005`/`SSY-LLR-001`/`adm_alert_update`）：应返回分页检索结果（摘要显示共 N 条/第 x–y 条/第 p/q 页）；试空查询/无结果关键词（如 `ZZZ-NOT-EXIST`）看空态与清除；试中英文关键词（如 `看门狗`）、代码符号（`adm_alert_update`）、文件名。
3. 按 `Enter` 或点击结果：右侧只展开该条目的**局部证据链**：身份/状态/正文、直接上下游及精确计数、少量路径示例、关联代码位置、缺口/孤立说明；点上下游项或代码位置可把焦点切到新条目；地址 hash 随焦点同步，刷新/后退/前进应恢复（试 `SSY-LLR-005` 等）。检查高扇出/多父：demo 里可试 `SSY-LLR-011` 多父（HLR-003/HLR-007）或 `SSY-HLR-005` 上下游；24 demo 的规模小是预期。
4. **6,000 规模说明**：dist 只含 24 demo，无法直接在旗舰里加载 6k 夹具；6k 由 QA 场景 S（32/32 通过，`scaleMetrics` 见 §0）在专项注入下验证。若你要独立复核 6k：按 `VERIFY.md` §7 在包内生成 `scale_lab` 大 fixture（`scale_lab/scale_data/generate.py`，几秒，确定性 SHA `61aaf554…d1b108`）再运行 `scale_lab` 测试/索引基准；不要用真实 5k–6k 项目数据压测。
5. 检查键盘可达（↑↓ 选择、Enter 聚焦、Esc 清空）、响应式窄屏（390 宽）与 reduced-motion；记录任何空白/卡顿/结果计数可疑。

### T6 · 项目导入（预计算快照，未变）
「导入项目」三个配置 `adm-core`/`adm-ext-diag`/`adm-with-tests`；adm-ext-diag 里把 `SSY-LLR-013` 标「真新增候选（待回填 DOORS）」类本地处置，确认候选清单即时出现、导出候选 CSV（14 列 1 行，正文留空，`PROPOSED_NOT_APPROVED`）；切路由再回/刷新应保留草稿（当前标签 sessionStorage）；新开标签不共享且无提示为已知残留（rc1 报告 U-20，rc2 是否改善请记录）。界面只读预计算快照，不执行真实 CMake，不写回 DOORS。

---

## 4. 现场环境记录

| 项 | 你的值 |
|---|---|
| 包版本 / 归档名 / 归档 SHA-256 | rc2 `{{VERSION}}` |
| 解压方式/目录；是否乱码/路径过长/文件缺失 | |
| OS 版本/架构；Python 版本；浏览器名+版本；窗口尺寸 | |
| 打开方式（file:// 或 http://127.0.0.1:4319/） | |
| `verify_release.py` / `--run-tests` 结果与统计 | |
| 是否纯离线/气隙 | |

---

## 5. VS Code 扩展（可选，未变更）
`code --install-extension vscode-extension/dist/ssy-traceweave-shell-0.1.0.vsix`（或扩展面板从 VSIX 安装），打开 `vscode-extension/demo-workspace`；预期状态栏 `SSY Trace · 10/12 已锚定 · 2 缺口 · 1 孤立引用`、`src/adm_input.c` 等 CodeLens/链接、点开只读需求卡/总览。已在 VS Code 1.151.0 arm64 macOS 验证 24/24 单元 +18/18 集成；其他版本/平台如实记录。卸载：`code --uninstall-extension traceweave-local.ssy-traceweave-shell`。

## 6. Python CLI 冒烟（可选）
```bash
# 包根；Windows PowerShell 先 $env:PYTHONPATH="engine"; cmd 先 set PYTHONPATH=engine
PYTHONPATH=engine python3 -m traceweave_engine verify --model engine/build/demo/trace-model.json   # 输出 OK: ...
PYTHONPATH=engine python3 -m traceweave_engine export-csv --model engine/build/demo/trace-model.json --out "$HOME/tw-trial-out/trace-matrix.csv"
PYTHONPATH=hierarchy python3 -m tw_hierarchy verify --model hierarchy/build/demo/trace-model.extended.json --base-model engine/build/demo/trace-model.json
python3 tools/verify_release.py --run-tests --json-out selfcheck.json
```
更多命令见 `engine/README.md`、`hierarchy/README.md`；生成物写到包外临时目录。

## 7. CMake 示例/自导入（可选；需本机 CMake + Ninja）
- **UI 路径**无需本机 CMake：T6 读取 `project_import/build/demo/` 预计算快照。
- **真实 scan**（会执行示例 `CMakeLists.txt` 的 configure；只对包内合成示例、隔离临时目录/无凭证环境）：`PYTHONPATH=project_import python3 -m traceweave_import --source examples/cmake-adm --preset adm-ext-diag --build-dir "$HOME/tw-trial-out/cmake-work-ext" --out "$HOME/tw-trial-out/scan-ext.json" --generated-at 2026-11-18T00:00:00Z`；或直接 `python3 tools/verify_release.py --run-tests` 自动跑 `project_import` 26 项。实测组合 macOS arm64 + CMake 4.3.3 + Ninja 1.13.2；其他版本请记录结果。

## 8. DOORS / Doxygen（可选，未实机研究/参考路径）
- **DOORS**：真实 DOORS 8.3/9.2 未接入/未实测；`doors/*.dxl` 只读参考模板未编译/运行；`doors_sync/windows/**` PowerShell/任务计划模板未执行。若现场有低权限副本环境，只能按 `doors/README.md`、`doors_sync/README.md` 用合成/副本模块与只读账号人工验证，不修改/回写 DOORS；不做就写“未测（无环境）”。
- **Doxygen 1.18**：包内不带 Doxygen 可执行文件；`doxygen/README.md`、`bridges/doxygen_xml/README.md` 的 XML 桥自身 27 测试通过但 engine verify 对桥模型仍 rc1、待适配，不是生产链路。现场自备官方 1.18.x 的实测仅作研究记录；记录版本/命令/原始输出。

## 9. 文档与报告
- `docs/design/scalable-trace-navigation.md`（rc2 新增：为什么旧全量图不适合数千条、检索优先/聚焦证据链设计、实测与残余）；`scale_lab/README.md`（6k 合成夹具/索引/基准/复现/已实现 vs 建议）；`studio/README.md`（rc2 UI 与 QA 276）；`docs/proposal/`（rc1 定稿正文 + rc2 副本注）；`docs/qualification/`（DRAFT/TEMPLATE 非资格）；`docs/usability/user-trial-report.md`（rc1 报告 431 行 + §6 rc1 复测，**不是 rc2 结果**）；`delivery-report.html`（14:27 历史快照，121 数字早于一切）。
- 指南：`DEPLOYMENT-AND-USAGE-GUIDE.html`（rc2 edition）与本文互补；发现问题按 §10 模板回传。

## 10. 问题与结果采集模板
| 字段 | 说明 |
|---|---|
| ID/时间 | Q-01 / 2026-12-17 17:05（时区） |
| 严重度 | P0 阻塞/错误结果；P1 主要路径受阻/结果不可用；P2 明显摩擦；P3 建议 |
| 环境 | OS+版本、浏览器/VS Code 版本、包版本 `{{VERSION}}`、归档 SHA 前12位、file://或http |
| 路径/步骤 | T1–T6 编号；逐次点击/键盘；是否刷新/后退/新标签 |
| 期望 / 实际 | 数字、文案、空态、是否丢状态、耗时（若性能，注 demo 24 或 6k scale_lab） |
| 证据 | 截图/导出 CSV/PDF 名、控制台 error、`selfcheck.json`（重命名去掉个人路径） |
| 复现性 | 每次/偶发/一次；刷新后仍现？ |

```
包版本: {{VERSION}}   归档SHA-256(前16):              日期/时区:
环境: OS/架构 / Python / 浏览器主测+其他 / 是否纯离线:
§1 归档校验: 通过/失败   verify_release.py: PASS/FAIL   --run-tests: N passed, X skipped, Y failed
§3 核心路径: T1[ ] T2[ ] T3[ ] T4[CSV/打印] T5[聚焦追溯] T6[导入]
§5 VSIX / §6 CLI / §7 CMake / §8 DOORS/Doxygen: 结果或"未测(原因)"
问题列表: (按上表)
总体结论: 可进入下一轮 / 需修复后重试 / 阻塞（一句话）
```

**回传**：模板 + `selfcheck.json` + 截图/导出文件 + 控制台日志；**不要**包含个人路径、浏览器 profile、cookie/token、真实项目数据或整机目录。

## 11. 停止、回滚、清理
Ctrl+C 停本地服务；关闭标签。卸载 VSIX `code --uninstall-extension traceweave-local.ssy-traceweave-shell`；删除解压目录、包外临时输出与下载的试验文件。本包不写注册表/系统目录、不装服务、不联网、无遥测；VSIX 仅装用户扩展目录。回滚=删除本包目录（rc1 历史包不受影响）。

## 12. 安全边界
只用包内合成数据；页面不需要登录/无后端/无外联；真实 CMake scan 会执行示例 CMake 脚本只在隔离环境；不要执行未批准的 DXL/PowerShell；`scale_lab` 生成大 fixture 仅合成数据（seed 20261217）。发现包内含本机路径/密钥/cookie/非合成数据请停止并反馈（预期 0；已脱敏扫描）。
