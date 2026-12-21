# Real-service acceptance scripts（手动/本地）

这两个脚本不纳入 `unittest discover` 或 GitHub CI 的无浏览器步骤：它们需要一个**真实运行中的** `traceweave_platform` 服务、已构建的 `studio/dist`、已安装的 `cmake` / `ninja`，以及本机 Playwright Chromium。默认调用方是仓库（或 integration worktree）根目录。

## 前置

```bash
(cd studio && npm ci --no-audit --no-fund && npm run build)   # 生成 ignored studio/dist
```

## 1) 真实 API 工作流 `real_acceptance.py`

用全新临时 data-dir 启动两个真实服务（一个被数据填充，一个保持空环境供控制台空态检查）：

```bash
RUN=$(mktemp -d /tmp/tw-e2e.XXXXXX)
PYTHONPATH=platform python3 -m traceweave_platform serve --host 127.0.0.1 --port 4329 \
  --data-dir "$RUN/data" --allow-source-root "$PWD/examples" --studio-dist "$PWD/studio/dist" &
echo $! > "$RUN/server.pid"
PYTHONPATH=platform python3 -m traceweave_platform serve --host 127.0.0.1 --port 4330 \
  --data-dir "$RUN/fresh-data" --allow-source-root "$PWD/examples" --studio-dist "$PWD/studio/dist" &
echo $! > "$RUN/fresh.pid"

# 等 /api/health 200 后：
python3 platform/tests/e2e/real_acceptance.py full \
  --base-url http://127.0.0.1:4329 --data-dir "$RUN/data" \
  --report "$RUN/acceptance.json" --state "$RUN/state.json"

# 停掉 4329 服务进程（仅自有 PID）并用同一 data-dir 重启，验证持久化：
kill -TERM "$(cat "$RUN/server.pid")"
PYTHONPATH=platform python3 -m traceweave_platform serve --host 127.0.0.1 --port 4329 \
  --data-dir "$RUN/data" --allow-source-root "$PWD/examples" --studio-dist "$PWD/studio/dist" &
echo $! > "$RUN/server.pid"
python3 platform/tests/e2e/real_acceptance.py verify-restart \
  --base-url http://127.0.0.1:4329 --data-dir "$RUN/data" \
  --state "$RUN/state.json" --report "$RUN/restart.json"
```

`full` 只走真实 HTTP API：ADM `examples/cmake-adm` 的 zip 上传（项目 1）和 `examples/cmake-adm` 白名单 `sourcePath`（项目 2）；真实 ADM 四份 CSV（`examples/multi-level-adm/requirements/{TOP,HLR,TRACE_LINKS}` + `examples/air-data-monitor/requirements/LLR`）原始字节提交；真实证据构建/激活/模型托管断言；第二份仅改 `SSY-LLR-003` 正文的 ADM 快照构建第二个 ready 版本并调用 diff API（断言 active/审计/detail 未变）；生成的 ACME 前缀 CMake 项目（复用 `platform/tests/ingestion/test_ingestion.py` 的 fixture helper）zip 导入 + ACME 需求 CSV，确认输出无 `SSY`。脚本还检查请求/落盘 CSV 字节一致、模型哈希与落盘制品一致、三项目模型相互隔离。

## 2) 真实浏览器 `browser_acceptance.mjs`

在上面的服务仍运行时，把两个 URL 与 `state.json` 传入：

```bash
node platform/tests/e2e/browser_acceptance.mjs \
  --base-url http://127.0.0.1:4329 --fresh-base-url http://127.0.0.1:4330 \
  --state "$RUN/state.json"
```

- 可用 `PLAYWRIGHT_CORE` 指向 `studio/node_modules/playwright-core`；脚本从 `~/Library/Caches/ms-playwright` 自动找 Chromium headless shell（或设 `CHROMIUM_PATH`）。
- 输出 `BROWSER_ACCEPTANCE PASS passed=67 failed=0 total=67`，报告写入 `platform/tests/e2e/artifacts/browser-acceptance-report.json`，截图写入 `platform/docs/preview-e2e-*.png`（含 ACME 旗舰 `preview-e2e-flagship-acme.png` / `preview-e2e-flagship-acme-studio.png`）。
- 空环境服务只应被此脚本创建一次项目；重跑前请用新的空 data-dir/端口重启第二个服务。

实际结果与边界见 [platform/docs/E2E-ACCEPTANCE.md](../../docs/E2E-ACCEPTANCE.md)。脚本不修改源码树（只写 `platform/docs/preview-e2e-*.png` 与自身 `artifacts/`，均可追踪/审阅），运行数据全部在临时目录。
