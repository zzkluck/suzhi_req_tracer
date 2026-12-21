# SSY TraceWeave · Scale Lab（6,000 条需求规模实验室）

> 目的：回答“真实项目有 5,000–6,000 条需求时，‘需求全景’的四列树/泳道图还可观察吗？应该怎样做？”并给出**本轮可运行、可复核的证明**。
> **全部数据为合成规模压测数据**，只用于工具性能与交互验证，不是真实需求、真实 DOORS 导出、适航批准或认证证据。
> 配套设计文档：[`docs/design/scalable-trace-navigation.md`](../docs/design/scalable-trace-navigation.md)（方案、线框、API、预算、风险、已实现 vs 建议）。

## 0. 一句话结论

旧式“四列全量泳道/树”只适合几十个节点的教学演示。**推荐并已在旗舰本轮落地：检索优先 + 聚焦证据链（Search-First, Focused Traceability）**——默认跨层检索，选中后只看当前需求、直接上下游分页表、完整链的精确计数 + 少量示例、关联代码位置；图只做默认收起的一跳限流辅助；旧的局部/全量拓扑不再作为默认主交互。

本实验室交付了：**6,000 条合成夹具 + stdlib 只读索引/API/基准 + 独立可运行聚焦原型（真实 Chromium 实测）+ 旧式全量 DOM 对照 + 回归测试**。旗舰 `studio/**` 不在本实验室写入范围；其聚焦追溯改造由 studio-finisher 完成，QA 产物（`studio/qa-artifacts/qa-summary.json`、`qa-report.json`）276/276、6k 场景 S 32/32。

---

## 1. 实际数据规模（`scale_lab/build/fixture-summary.json`）

生成器：`scale_lab/scale_data/generate.py`（纯 Python 标准库，固定 seed `20261217`，确定性；`--out-dir` 可改）。

| 项 | 实测值 |
|---|---:|
| 需求总数 | **6,000** = TOP **600** / HLR **1,800** / LLR **3,600**（ID：`SSY-TOP-0001…`、`SSY-HLR-0001…`、`SSY-LLR-0001…`） |
| 层间 links | **14,559**（TOP→HLR 5,284；HLR→LLR 9,275；相邻层有向 DAG；只存边） |
| codeLocations | **5,208** = linked **5,184** + orphan **24**；3,240 个 LLR 至少 1 个有效锚点（90.0%）；360 个 LLR 代码缺口；`codeContents={}`（只压导航，不压源码渲染） |
| 缺口 | 层间 traceGaps **95**：HLR 无上游 10 / LLR 无上游 30 / TOP 无子 5 / HLR 无子 50；有缺口需求 415，完整 5,585（代码缺口/层间缺口可有重叠） |
| 多父 / 多子 | 多父节点 **4,249**；多子节点 **2,335** |
| 高扇出 / 公共节点 | `SSY-HLR-0007` “动压分辨率设计要求”：直接 LLR 子 **343**、直接 TOP 父 **321**、经过它的完整 TOP→HLR→LLR 链 **110,103**；`SSY-TOP-0001`：直接 HLR 子 **489**、可达后代 **2,505**（HLR 489 + LLR 2,016） |
| 多父/多路径样本 | `SSY-LLR-0121`：5 个直接父、全部祖先去重 329、到顶层路径 **336**、代码位置 2；`SSY-LLR-0341`：3 个父 HLR-0526/0542/1325、8 条到顶路径、代码位置 2；全图 TOP→HLR→LLR 完整链实例 **134,903**（不物化） |
| 文本 | 每个需求标题（约 10–24 中文字符）+ 正文（约 80–160 中文字符，含数字/单位/边界/异常处理），航电领域词表 + 确定性数值模板；每条正文带“本条为合成规模压测数据”。 |
| 产物大小与 SHA-256 | `trace-model.extended.json` **12,031,381 B**，SHA-256 `61aaf554950e508d87fca846cc1bf48f748c5560ddaac3ca5c84f40281d1b108`；`trace-model.json`（base，3,600 LLR）**4,551,143 B**，SHA-256 `78976f39…d2d8485`（完整值见 summary） |

**给 UI 集成者的三个重要约定**

1. `trace-model.extended.json` = TraceModel v1 base 全部顶层字段 + `hierarchy` overlay（`traceweave.hierarchy/v1`）；`hierarchy.requirements` 是 6,000 项，base `requirements` 是 3,600 LLR。旗舰 6k QA 已用它（或其冻结副本）通过。
2. **`hierarchy.index = {"byRequirement": {}}` 故意为空**（`fixture.indexOmitted=true`）。6k 下全量传递闭包会膨胀成几 MB～几十 MB 的派生冗余；请从 `hierarchy.links` 建直接邻接表，直接上下游分页/路径示例限深、总数用去重 BFS 或 DP。不要沿用演示模型里 `index.byRequirement[id].ancestorIds/descendantIds` 的假设。
3. `codeContents={}`、links 只保留 UI 所需字段（`id/upstreamId/downstreamId/upstreamLevel/downstreamLevel/relation/relationLabel/status/linkType`）；这是导航压测夹具，不是完整源码查看器数据包；`project.id=SSY-SCALE-6000`、`demo=true`、`project.baseline=ADM-SCALE-SYNTHETIC-6000`。`fixture-summary.json` 的 `landmarks` 列出推荐示例节点与计数。

---

## 2. 如何重建 / 运行 / 基准

以下命令在仓库根执行（`<repo>` 即含 `scale_lab/`、`studio/` 的目录）。Python 要求 ≥3.10，**只用标准库**（`sqlite3`、`http.server`、`json`、`hashlib`…）；本机实测 Python 3.14.6、SQLite 3.53.2（FTS5 trigram 可用）。

```bash
# 0) （可选）重建夹具；确定性，应复现同一个 SHA。12 MB/4.5 MB 大缓存不入精简发布包，可现场重建。
python3 scale_lab/scale_data/generate.py --out-dir scale_lab/build

# 1) 构建只读 SQLite 索引：生成 scale_lab/build/scale-index.sqlite3 + index-manifest.json
python3 -m scale_lab.scale_index build \
  --source scale_lab/build/trace-model.extended.json \
  --out scale_lab/build/scale-index.sqlite3

# 2) 查看索引元数据（derived、source sha、tokenizer、counts）
python3 -m scale_lab.scale_index info --db scale_lab/build/scale-index.sqlite3

# 3) 跑 Python 基准：检索 / 图操作 / 冷连接 / 整读 JSON 基线（子进程隔离 RSS）
python3 -m scale_lab.scale_index benchmark \
  --db scale_lab/build/scale-index.sqlite3 \
  --source scale_lab/build/trace-model.extended.json \
  --out scale_lab/build/benchmark-report.json --iterations 200

# 4) 启动本地只读 API + 聚焦工作台原型（静态文件从 scale_lab/prototype 提供）
python3 -m scale_lab.scale_index serve --port 8765 \
  --db scale_lab/build/scale-index.sqlite3 \
  --source scale_lab/build/trace-model.extended.json \
  --static-dir scale_lab/prototype
# 浏览器打开 http://127.0.0.1:8765/ （也可以带深链）：
#   /?q=SSY-LLR-0121&focus=SSY-LLR-0121
#   /?q=SSY-HLR-0007&focus=SSY-HLR-0007      ← 343 直接下游、321 直接上游、110,103 through
#   /?q=看门狗
#   /?level=CODE

# 5) 真实 Chromium 浏览器探针（需 API 已在 8765 运行；Node + playwright-core）
#    脚本自动复用 studio/node_modules/playwright-core 与 ~/Library/Caches/ms-playwright 的 Chromium；
#    也可显式 CHROMIUM_EXECUTABLE=/path/to/chrome-headless-shell 或 SCALE_BASE_URL=http://...
node scale_lab/tools/ui_probe.cjs
#    → scale_lab/build/ui-probe-report.json + scale_lab/prototype/preview-*.png（10 张）

# 6) 旧式“全量需求泳道”简化 DOM 压力对照（不是产品界面；仅基准；fixture 通过 Playwright route 注入）
node scale_lab/tools/legacy_full_probe.cjs
#    → scale_lab/build/legacy-full-dom-report.json + legacy-full-dom.png

# 7) 回归测试（19 个）
python3 -m unittest discover -s scale_lab/tests -v
```

说明：`serve` 默认只 bind `127.0.0.1`（拒绝非 loopback）；每个请求以 `mode=ro&immutable=1` 打开索引并校验 canonical `source_sha256`，索引/源不匹配 fail-closed。`build --tokenizer like` 可强制 LIKE fallback（本机冒烟：搜“看门狗”398、代码符号 1 正常；fallback 未作延迟基准）。`benchmark` 与 `ui_probe` 的原始报告就是下表数字来源；重跑会有正常波动。

---

## 3. 实测数字（本机参考基线，不是 SLA）

### 3.1 环境

- 机器：macOS 26.3 arm64（Apple Silicon），`os.cpu_count()` 10；本地 loopback；轻后台负载。**不是内网低端终端，不是手机真机。**
- Python：CPython 3.14.6 / SQLite 3.53.2 FTS5 trigram / 单进程热只读连接（warmup 3 次后计 200 次/类；p50/p95/p99 nearest-rank）。直接整读 JSON 的基线在独立子进程跑 3–5 次。
- 浏览器：Playwright 驱动 Chromium headless_shell **145.0.7632.6**，1440×900 dpr=1（响应式另测 1280×800、1024×768、390×844），Node 24.13.0；时间用页面 `performance.now()` 标记或 Node 计时（下表注明）。单轮小样本，无 throttling、非 Lighthouse/WCAG 全审。
- 所有数字本机实测、合成夹具；**目标预算不是实测，实测不是对外承诺**。

### 3.2 Python 只读索引：构建、体积、查询延迟（`build/benchmark-report.json`，2026-12-17T08:07Z）

| 指标 | 实测 |
|---|---:|
| 索引构建（`IndexBuilder.build`，含解析 12.03 MB canonical、写表、FTS、ANALYZE/VACUUM、原子改名） | **0.209 s** |
| 索引文件 | **12,320,768 B**（约有 12.03 MB canonical 的 1.024×）；`tokenizer=trigram`；`chmod 0444`；`source_sha256` 与 canonical 一致 |
| 冷开连接 + 首次搜索（新 `ScaleIndex`，30 次） | p50 **8.378 ms** / p95 **8.727 ms**（仅 open 0.228 ms） |
| 索引进程峰值 RSS（含 Python 解释器） | **47.42 MB** |

**检索延迟（每类 200 次、共 1,800 次；ms）**

| 工作负载（查询示例） | p50 | p95 | p99 | 命中总数范围 |
|---|---:|---:|---:|---:|
| ID 精确 `SSY-LLR-0121` 等 | 9.430 | 9.714 | 9.854 | 1–1 |
| ID 前缀 `SSY-LLR-12` 等 | 9.502 | 9.855 | 9.952 | 99–100 |
| 中文 2 字：校验/周期/超时/阈值/边界 | 12.202 | 13.959 | 14.126 | 1,019–5,655 |
| 中文 3+ 字：看门狗/交叉校验/新鲜度/低通滤波 | 11.804 | 12.038 | 12.161 | 398–512 |
| 中英数字混搜：`CRC 校验`/`16 位`/`CRC` | 13.470 | 14.717 | 14.845 | 1,376–1,468 |
| 代码符号 `adm_scale_01234` 等 | 7.867 | 8.217 | 8.529 | 1–1 |
| 代码文件名 `adm_042.c` 等 | 6.701 | 8.038 | 8.090 | 0–54 |
| 无结果 | 7.315 | 8.073 | 9.402 | 0–0 |
| 浏览过滤：空 q + LLR + 有缺口 | 1.058 | 1.234 | 1.363 | 360–360 |

**最差 p95 = 14.72 ms**（目标 <200 ms，达成于本机）。其他：`facets("")` p95 1.578 ms、`facets("校验")` p95 5.727 ms；`get_requirement` p95 0.0044 ms。

**图操作（80 次 warm；ms）**

| 操作 | p50 | p95 | 返回/总数 |
|---|---:|---:|---|
| HLR-0007 下游第 0 页（pageSize 25） | 0.248 | 0.262 | 25 / **343** |
| HLR-0007 下游最后页（第 13 页） | 0.338 | 0.367 | 18 / 343（hasMore false） |
| HLR-0007 上游第 0 页 | 0.279 | 0.289 | 25 / **321** |
| TOP-0001 下游第 0 页 | 0.346 | 0.365 | 25 / 489 |
| TOP-0001 全部后代去重计数 | 0.398 | 0.419 | **2,505**（HLR 489 · LLR 2,016） |
| HLR-0007 后代计数 / LLR-0121 祖先计数 | 0.048 / 0.047 | 0.054 / 0.049 | 343 / 329 |
| `paths(LLR-0121, up, limit 10)` | 0.069 | 0.112 | total **336**，returned 10，truncated；**首次调用 15.196 ms**（含 DP 准备） |
| `paths(HLR-0007, down, limit 10)` | 0.067 | 0.111 | total 343，throughTotal **110,103** |
| `paths(TOP-0001, down, limit 10)` | 0.590 | 1.848 | total 2,785，returned 10，budgetHit false |

**与整读大 JSON / 线性扫描对比（诚实结论）**

| 基线 | 实测 |
|---|---|
| 子进程整读 + `json.loads` 12.03 MB extended（5 次） | 读取 1.27 ms + 解析 43.52 ms = **44.84 ms**；进程峰值 **88.25 MB**（含 Python） |
| 再建 `by_id` + 邻接字典（5 次） | 全流程 **47.46 ms**；峰值 **90.11 MB** |
| 仅 base 4.55 MB 读+物化（5 次） | **17.01 ms**；峰值 **51.11 MB** |
| 数据已全在内存时的 Python 线性扫描（300 次/类） | ID 精确 p50 0.60/p95 0.64 ms；中文 2 字 p50 0.81/p95 1.03 ms；中文 3+ p50 0.82/p95 0.89 ms；无结果 p50 0.51/p95 0.54 ms |

- **6k 规模热内存线性扫描 0.5–1 ms，比 SQLite 快**：6k 客户端数组 + 分页/虚拟列表完全够用（旗舰本轮即如此，QA 通过）。索引的价值是**冷启动 8.7 ms vs 整读 44.8 ms（~5×）、内存 47 MB vs 90 MB（~省一半）、不整读正文/来源、更大规模与低端终端扩展性**，不是“热查询更快”，更不是“6k 必须上索引”。不要写成索引查询优于内存扫描。

### 3.3 浏览器聚焦原型（`build/ui-probe-report.json`；36/36 检查通过，console/page error 0）

| 指标 | 实测 |
|---|---:|
| 落地数据就绪（`performance.now()` 出现结果总数） | **32.9 ms**；Node goto→结果 40 ms；落地整页 **383** 元素，已载入 200 条结果只挂 **12** 个 `.result-row` |
| 输入“看门狗”→ 结果可见 | **212.4 ms**（含 110 ms 输入防抖）；fetch 38.6 ms；服务端单次 `tookMs` **28.46 ms**；命中 **398** 条 → 显示前 200；整页 395 元素 |
| 虚拟滚动 0→25→50→75→100% | 渲染行 **12 / 16 / 16 / 16 / 12**；索引 0–11 → … → 188–199；**最大 16 行 / 已载入 200**；整页仍 383 元素（从不挂 200 全行或 6,000） |
| ↓ + Enter 聚焦 | 选中第 2 行 `SSY-LLR-3247`；Enter→聚焦内容可见 **77.7 ms**；聚焦后 DOM **540** 元素；`aria-activedescendant=row-1` |
| 代码入口 `adm_scale_01234` | 找到 1 条 CODE 项；点击 → 焦点 `SSY-LLR-0771`，高亮 `src/scale/adm_081.c:257` 代码位置 1 项 |
| 筛选：低级 / 低级+有缺口 | 共 3,600 / 共 360 条，各显示前 200；缺口首行 `SSY-LLR-3241` 有 `.r-status.gap` |
| 高扇出深链 `SSY-HLR-0007` | `dataReady` 53.0 ms；`focusReady`（导航开始→聚焦内容可见，9 个本地请求并发）**86.9 ms**；stats 321/343/0；上下游各 8 行；`共 343 条` `第 1 / 43 页`；路径 8 条示例（共 321），through **110,103**；DOM **549** 元素，无横向溢出 |
| 高扇出翻页 / 行聚焦 | 下一页 `第 9–16 条` `第 2 / 43 页`、仍 8 行，首行 `SSY-LLR-0009`；点该行“聚焦 →”焦点变为该 LLR |
| 全部后代（按需按钮） | 显示“全部后代去重共 343 个（LLR 343）”；不去递归渲染全部后代 |
| 局部关系图 | 默认 `open=false`、0 节点；点开高扇出 HLR：**17 个节点 / 16 条边**，提示“超出图形上限：共 664 个直接关联，本图只显示 17 个节点（上游 8 / 下游 8）→ 后续 648 个不在图中，请在上方分页列表查看完整计数与条目。” 声明上限 24 |
| 聚焦深链 `SSY-LLR-0121` | `dataReady` 46.3 ms、`focusReady` **80.1 ms**；stats 5/0/2；到顶层路径 **336** 仅展示前 8 条；上游 5 行；全部上游去重 **329**（TOP 324 · HLR 5）；下游空态“已是 LLR 叶层”；代码位置 2；DOM **425** 元素 |
| 响应式（页面无横向溢出） | 1440/1280/1024 hub 与 390 落地/聚焦：`documentScrollWidth == innerWidth`；DOM hub549/LLR425/390 落地319、聚焦425；≤720 隐藏表格“代码锚点”列、≤540 隐藏顶栏数据 chip |
| 其他 | 打开/关闭“完整正文与来源”弹层、范围说明弹层；无结果/重试；`prefers-reduced-motion` CSS；deep link `focus/q/level` 用 `history.replaceState` |

> 注意：`focusReady` 是导航开始到聚焦内容可见（含 detail、上下游首页、代码位置、路径、祖先计数等全部并发请求）；不是单次 RPC。浏览器输入“看门狗”的服务端单次 28.46 ms 与 Python 基准热连接 p95 14.72 ms 是不同运行/缓存条件（首查 vs 热），均如实列出。

### 3.4 旧式全量对照（`build/legacy-full-dom-report.json`；`legacy-full.html` 只是简化压力页，不是产品）

把 6,000 个需求卡片 + 14,559 条相邻层 SVG 边一次性挂到 DOM（**三列需求、不含代码列、精简卡片**，因此是全量真实四列图代价的**下界**）；Chromium 145 headless 1440×900 跑 3 次：

| 指标 | 实测范围 / 值 |
|---|---:|
| fetch + `JSON.parse` 12.03 MB（本地 loopback） | 103–108 ms + 9.5–9.7 ms |
| 拼字符串 / 一次 `innerHTML` 同步挂载 | 10.8–11.3 ms / 20.7–21.2 ms |
| 强制布局 / 到第二帧总计 | **70.8–72.6 ms / 248.1–250.7 ms** |
| DOM 元素 / CDP Nodes | **38,577** / **56,615** |
| 卡片 / SVG 边路径 | 6,000 / 14,559 |
| JS heap used（CDP） | 19.57–19.58 MB（`performance.memory` 29.75 MB） |
| 画布高度 / 文档滚动高度 / 宽度 | **176,000 px** / 180,107 px / 1520 px（>1440 视口） |
| 只改一个标题文字文本后强制重排 | **6.4–6.6 ms** |

**对照聚焦原型**：落地 **383** DOM 元素 vs 38,577（约 **101×**）；数据就绪 32.9 ms vs 第二帧 ~250 ms。**诚实口径**：旧式全图在 6k、本机快机、简化卡片下并非“画不出来”（~250 ms 能出第二帧，JS heap 19.6 MB）；真正的问题是**画出来也没有可观察性**——176,000 px ≈196 屏、14,559 条线、无主次、无搜索/缺口定位；且 DOM/重排代价高一个数量级，真实 React 卡片/代码列/旧 `allPaths` 枚举（同夹具按现算法估计 213,776 个路径对象）只会更差。**不要宣称“旧式渲染崩溃/浏览器无法渲染”**；要宣称“不可观察 + 不应作为默认交互”。

### 3.5 旗舰本轮 QA 摘录（引自 `studio/qa-artifacts/`，非本实验室重测）

`studio/qa-artifacts/qa-summary.json`（2026-12-17T08:35:19.906Z）：**total 276 / passed 276 / failed 0 / consoleErrors 0**；S“6,000 真实规模夹具”32/32。摘要 `scaleMetrics`：**bootMs 474、searchMs 29、hubSelectMs 31、hubDetailEls 603**；6k 首屏总 DOM 215、旧全图节点/SVG 0；层级 scope TOP/HLR/LLR/CODE 各只渲染 20 行×分页；`SSY-HLR-0007` 选中后上游 321 / 下游 343 / 代码 546 / 路径 321，高扇出下游 343 行 18 页；公共 TOP-0001 下游 489 个；多父 `SSY-LLR-0341` 三父 8 路径（第 2 页 4 条）；无上游 `SSY-LLR-3600`、代码缺口 `SSY-LLR-3241`、孤立 `adm_scale_orphan_001`、无结果空态等全部通过。完整明细见其 `qa-report.json`；旗舰实现由 studio-finisher 负责，本实验室只引用 QA 产物。

### 3.6 目标预算 vs 本机实测（简表，详见设计文档 §5.5）

| 维度 | 目标预算（验收目标，内网复测） | 本机原型 / 旗舰 QA 实测 | 状态 |
|---|---|---|---:|
| 首屏可交互 | 参考桌面 <1 s | 原型 dataReady 32.9 ms / DOM 383；旗舰 QA 6k 首屏 474 ms / DOM 215 | 参考机达成 |
| 检索 P95 | <200 ms（处理）；输入到可见目标 <400 ms 含防抖 | Python 索引最差 p95 14.72 ms；浏览器单次服务 28.5 ms / 输入到可见 212.4 ms；旗舰 QA 29 ms/次 | 参考机达成（非 SLA） |
| 聚焦 <100 ms | 点击/回车到内容可见 | 原型 Enter→可见 77.7 ms（单次）；高扇出深链 86.9 ms；旗舰 QA hubSelect 31 ms | 参考机达成（小样本） |
| 结果 DOM | 虚拟化任何时刻 ≤24 行 | 原型 12–16 行（载入 200）；旗舰 20 行/页 | 达成 |
| 整页 DOM | 原型聚焦 <1600；旗舰 <2000 首屏 / <2500 详情 | 原型 383–549；旗舰 215 / 603 | 达成 |
| 局部图 | 默认不渲染；展开 ≤24（硬上限 ≤80），超限提示；不参与计数 | 原型默认 0；高扇出展开 17 节点/16 边，提示 664→17、后续648；旗舰无全局旧图 | 达成 |
| 横向溢出 | 1440/1280/1024/390 无；320 待测 | 原型四宽实测无；旗舰 QA 1600/1440/1280/390×844 通过 | 各范围达成 |
| 内存 | 索引进程峰值 <150 MB（含解释器） | 47.42 MB；整读 extended 基线 90.11 MB；浏览器堆未测（不宣称） | Python 索引达成 |
| 可访问性 | 键盘全流程、焦点可见、状态非仅颜色、reduced-motion | 原型 36 项自动检查；未做 axe/Lighthouse/读屏人工全审 | 部分，残余 |

---

## 4. 已实现 vs 建议（后续）vs 残余

### 已实现（本轮，可复跑）

- **夹具**：`scale_lab/scale_data/generate.py` → `build/trace-model.json`、`build/trace-model.extended.json`、`build/fixture-summary.json`（6,000/14,559/5,208；seed 20261217；SHA 见 §1）。
- **标准库索引**：`scale_lab/scale_index/db.py`（SQLite/FTS5 trigram，fallback LIKE；meta source sha；只读 URI；`requirements`/`links`/`code_locations`/`req_fts`；search 排名、facets、详情、邻接分页、代码位置、BFS 去重计数、DP 路径 exactly counts + limit 示例；参数校验）；`server.py`（本地只读 HTTP API + 静态原型；仅 loopback；错误语义）；`benchmark.py`；`__main__.py`（CLI `build|serve|benchmark|info`）。
- **聚焦原型**：`scale_lab/prototype/index.html` + `app.js` + `styles.css`（纯静态、无第三方运行库/无外网字体；Quiet Precision 浅色；跨层搜索/层级+状态 facets/200 结果虚拟列表/键盘 ↑↓ Enter Esc、⌘K/Ctrl K `/`/中文 IME 保护/聚焦工作台/路径示例限流 + 方向切换/直接上下游 8 条一页分页/全部上游去重计数/按需全部后代计数/代码位置卡 + 代码入口高亮/完整正文与来源弹层/范围说明弹层/局部关系图默认收起限 24/深链 `focus/q/level`/空态错态）；`preview-*.png` 10 张。
- **对照**：`tools/legacy_full_probe.cjs` + `prototype/legacy-full.html`（仅基准、非产品）→ `build/legacy-full-dom-report.json`。
- **浏览器实测**：`tools/ui_probe.cjs` → `build/ui-probe-report.json`：**36/36**，console/page error 0。
- **单测**：`scale_lab/tests/test_scale.py`：**19/19**（夹具契约/哈希/高扇出/缺口/索引 build/只读拒写/ID 精确/前缀/中文短长词/混搜/筛选/分页/代码入口/详情/邻接/计数/路径/ facets）。
- **本轮旗舰**：`studio/src/views/Lineage.tsx` 的聚焦追溯改造（studio-finisher 完成）+ 276/276、S32/32 QA；不是本实验室修改。

### 建议 / 未实现（不要写成已交付）

- **P1**：把 `scale_lab/scale_index` 的 SQLite/FTS5 本地只读 API 产品化并纳入离线部署包（构建/签名/版本 manifest、DOORS 同步后原子重建与 stale 失败关闭、loopback-only 服务、部署脚本校验 SHA）；纯 `file://` 的 compact manifest + 分片/Web Worker 搜索 + 大字段按需；真实脱敏项目/10 万级/低端内网机压测；FTS5 不可用 fallback 的延迟基准；axe/Lighthouse/读屏人工审计。
- **P2**：审阅者批量矩阵表格化/虚拟化 + 一键导出筛选结果；影响分析按层/缺口类型面板；最近查看/书签/保存筛选；同义词/繁体/纠错；跨基线变更对比。
- 原型未做：真实源码高亮渲染（只读代码位置元数据）、编辑/写入、用户偏好持久化、服务端鉴权、移动真机/软键盘触屏、Firefox/Safari/旧 Chromium、浏览器进程堆精确统计（仅 DOM/耗时；Python 内存有测；旧压力页有 CDP heap）、Lighthouse/axe 分数。

### 残余与诚实边界

- 数字为**本机原型/本轮旗舰 QA 的一次或小样本基线**，不是内网验收、不是 P95 统计（Python 查询是 200 次/类；浏览器交互是单次），不是 SLA。低端终端、真实大文本/编码异常、真实 DOORS 同步延迟、杀毒/磁盘扫描、其他浏览器版本都可能不同，需内网复测。
- 6k 合成夹具是**紧凑结构**（12.03 MB，`codeContents={}`、links 精简、闭包 index 省略）；真实项目含完整 base、源码正文、原始元数据可能明显更大；本实验室只压导航，不压源码查看器整体。
- 中文搜索只用 trigram ≥3 字 + LIKE 短词；无同义词/繁简/词边界/纠错；2 字查询在 6k 是 LIKE 全扫（本机 p95 13.96 ms 可接受）；10 万级需重估倒排/n-gram。
- 路径总数是精确 DP；示例最多 limit（原型 UI 8、API≤50）；极大/更深 DAG 未压；超大整数展示需产品处理。
- 旧式全图实测是简化三列需求压力页（不含代码列/真实 React 卡片），且在本机快机 ~250 ms 也能挂载；**不要宣称“浏览器渲染不了/崩溃”**，只宣称“即使能画也没有可观察性、DOM/重排代价 ~100×、不该作为默认交互”。
- `scale_lab` 是独立实验室，不修改 `studio/**`、`hierarchy/**`、`engine/**`、`release/**`、`deployment-guide/**`；旗舰文件与 QA 由其作者维护。

---

## 5. 交付物与发布包精简清单

### 5.1 建议随 rc2 的精简内容（约 2.5 MB，不含大缓存）

| 路径 | 大小（约） | 说明 |
|---|---:|---|
| `docs/design/scalable-trace-navigation.md` | 75 KB | 设计文档（方案+线框+数据层+API+预算/实测+风险+路线）；**可随包**（由主智能体/发布负责人最终定） |
| `scale_lab/README.md` | 约 29 KB | 本文件 |
| `scale_lab/scale_data/generate.py`、`scale_lab/scale_data/__init__.py` | 30 KB | 生成器（运行 `generate.py` 可重建大缓存） |
| `scale_lab/scale_index/*.py` | 90 KB | 索引/服务/基准/CLI（纯 stdlib） |
| `scale_lab/prototype/{index.html,app.js,styles.css,legacy-full.html}` | 120 KB | 聚焦原型 + 仅基准的压力对照页；**不含** build 注入大文件 |
| `scale_lab/prototype/preview-*.png`（10 张） | 约 1.9 MB | 人可读截图：desktop-landing/focus/hub/tables/hub-1280/local-graph/search-zh/code-entry/mobile-landing/mobile-focus |
| `scale_lab/tools/{ui_probe.cjs,legacy_full_probe.cjs}` | 44 KB | 浏览器实测/压力脚本（复用 studio 的 playwright-core，仅开发/验收用） |
| `scale_lab/tests/*.py` | 32 KB | 单测（若随包不含 build 大缓存，需先运行生成器再跑） |
| `scale_lab/build/{fixture-summary.json,index-manifest.json,benchmark-report.json,ui-probe-report.json,legacy-full-dom-report.json}` | 72 KB | 小体积原始实测/摘要（审计证据，可随包；数字可重跑复核） |

**不建议放进精简包的大缓存（可脚本重建）**：`scale_lab/build/trace-model.extended.json`（12,031,381 B）、`trace-model.json`（4,551,143 B）、`scale-index.sqlite3`（12,320,768 B）、`legacy-full-dom.png`（412 KB，可由 legacy probe 重画）；以及本实验室 smoke 调试图 `build/smoke-*.png`。**如果给 QA/开发做 6k 复现，可单独带 `trace-model.extended.json`（11.5 MiB）或让 QA 跑 `python3 scale_lab/scale_data/generate.py` 现场重建（约 1 秒内，SHA 应与摘要一致）**；正式用户包不必带。旗舰 6k QA 自己使用其 `studio/qa-artifacts/scale` 下的冻结副本，不依赖 `scale_lab/build`。

### 5.2 截图索引（`scale_lab/prototype/preview-*.png`，均 Chromium 145 真实原型生成）

| 文件 | 展示 |
|---|---|
| `preview-desktop-landing.png` | 1440×900 默认落地：检索入口 + facets + 虚拟结果（200 载入/12 行）/ 右侧空态教学；无全图 |
| `preview-search-zh.png` | 输入中文“看门狗”：找到 398 条显示前 200，左栏虚拟列表 |
| `preview-desktop-focus.png` | 聚焦 `SSY-LLR-0121`：身份/状态/正文/统计 + 路径共 336 条只显示 8 条示例 |
| `preview-desktop-tables.png` | 聚焦下半部：全部上游去重329、直接上游 5 行表、LLR 叶层下游空态、关联代码位置 2 项 |
| `preview-desktop-hub.png` | 聚焦高扇出 `SSY-HLR-0007`：321 上游/343 下游，路径共321只显示8、through 110,103；分页表 |
| `preview-desktop-1280-hub.png` | 1280×800 同结构无横向溢出 |
| `preview-code-entry.png` | 从代码符号 `adm_scale_01234` 进入 LLR-0771 并高亮 `src/scale/adm_081.c:257` |
| `preview-desktop-local-graph.png` | 可选局部图展开：仅 17 节点/16 边，提示“共664、只显示17、后续648回列表” |
| `preview-mobile-landing.png` | 390×844 落地：检索在上、单列堆叠、虚拟列表 |
| `preview-mobile-focus.png` | 390×844 聚焦 LLR-0121：单列、次要列隐藏、无横向溢出 |

（`legacy-full-dom.png` 在 `build/`，是密集的旧式全量压力对照图，不是产品预览。）

### 5.3 文件清单（完整实验室）

```text
scale_lab/
├─ README.md                         ← 本文件
├─ scale_data/generate.py            ← 6k 夹具生成器（stdlib）
├─ scale_index/{__init__,db,server,benchmark,__main__}.py  ← 索引/API/基准/CLI（stdlib）
├─ prototype/{index.html,app.js,styles.css,legacy-full.html,preview-*.png}
├─ tools/{ui_probe.cjs,legacy_full_probe.cjs}
├─ tests/{__init__.py,test_scale.py}
└─ build/（可重建产物）
   ├─ trace-model.extended.json / trace-model.json（大，可重建）
   ├─ fixture-summary.json / index-manifest.json
   ├─ scale-index.sqlite3（大，可重建）
   ├─ benchmark-report.json / ui-probe-report.json / legacy-full-dom-report.json / legacy-full-dom.png
   └─ smoke-*.png（调试，可忽略）
```

**最终建议供决策**：本轮已经把默认“需求全景”从全局图换成检索优先的聚焦追溯，并用 6k 真实规模夹具在旗舰 QA 与独立原型上双重验证；后续只需按价值决定是否把标准库只读索引产品化到 P1 内网部署及做 P2 审阅批量视图——不要把可选后续写成当前缺失，也不要把合成压测机数字当内网 SLA。
