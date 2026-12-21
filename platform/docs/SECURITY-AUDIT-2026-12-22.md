# TraceWeave Platform Phase 1 独立安全与可靠性审计（2026-12-22）

> 审计角色：独立平台安全与可靠性审计员（红队）。不采信既有测试/文档的“安全”结论；下列结论来自本分支代码审阅和对真实 `ThreadingHTTPServer` / 临时数据目录 / 真实文件的黑盒探针。审计日期：2026-12-22（Asia/Shanghai）。

## 1. 范围、基线与环境

- **唯一工作树**：`/Users/zzkluck/Projects/agent_workspace/vscode_ext/.local/worktrees/hardening`
- **分支/基线**：`fix/platform-hardening`；`main` 基线 `def52c8983b7696f4635d4c55a17bb14c4648c01`（`def52c8 feat: add real-input platform Phase 1 with project console and baseline diff (#21)`）。
- **修复提交**：`921d4b9 fix(platform): harden redirects, upload framing and private storage`（本报告为紧随其后的独立文档提交；未推送 `main`）。
- **在白盒范围内阅读/探测**：`platform/README.md`、`platform/docs/{INGESTION,DIFFING,E2E-ACCEPTANCE}.md`、`platform/traceweave_platform/**`（server/service/storage/archive/jobs/util/config/pipeline/diffing/ingestion）、`platform/console/**`、`studio/src/**`、`studio/scripts/qa.mjs` 的导出断言、CI 配置。
- **不在范围/未声称**：Phase 2 的登录/RBAC/TLS/限流（本项目明确未实现）；第三方依赖 CVE 扫描（后端纯 stdlib）；对冻结 `engine/**`、`project_import/**`、`hierarchy/**` 做完整源码重审（只在调用边界核对命令参数/错误/路径行为）；真实桌面浏览器人工可用性。Node 仅用于执行从 Studio 源码提取的纯函数（`csvCell`/`csvFilenamePart`/`esc`/ID 转义），未在本轮重跑 Playwright 276 项 QA。
- **环境（实测）**：macOS arm64；Python 3.14.6；Node v24.13.0；npm 11.12.1；CMake 4.3.3；shell 默认 `umask 0022`。
- **方法**：
  1. 全量手工白盒阅读攻击面（HTTP 解析/路由/静态托管/响应头、归档解压、上传/解码、SQLite/线程/锁/恢复、前端 DOM sink/导出/正则）；
  2. 编写独立 stdlib `unittest` 红队探针 `platform/tests/security_audit/**`（34 个用例）：每个用例在 `/tmp` 下新建数据目录，启动真实 loopback `ThreadingHTTPServer`（临时端口），用真实 HTTP 请求（含 raw socket 手写请求行/头）驱动；除标注外使用 `FakePipeline` 隔离非审计变量；`test_real_integration.py` 使用真实 `RealPipeline` + 真实 CMake/Ninja 完成一次 archive→scan→CSV→build→activate→model。
  3. 对关键修复先用探针复现为失败，再修复并复跑；原有平台/摄取测试全部复跑防回归。

## 2. 结论摘要

- **未发现 Critical / High 级别问题。** 未找到可被上传内容直接触发的 XSS（React/TSX 未用 `dangerouslySetInnerHTML`/`innerHTML`/`eval`；Console 的动态插值均经 `esc()` 并配置严格 CSP；实测恶意 name/description/label/title/baseline 以 JSON 数据往返且响应为 `application/json` + `nosniff`）。未找到跨项目 IDOR（带项目范围的全部读写端点对跨项目 ID 返回 404 且状态不变）。归档路径穿越/绝对路径/反斜杠/NUL/控制字符/符号链接/硬链接/FIFO/设备/重复名/路径冲突/炸弹/嵌套归档在探测范围内均被拒绝或按普通数据处理。未找到模型的绝对路径/tmp 泄漏（真实 ingestion 的 base/extended 实测仅含相对路径，`demo:false`）。
- **已修复并补回归**：**2 个 Medium + 3 个 Low**，共 5 项：
  - F-01（Medium，已修）：`/studio/{pid}` 302 重定向对 URL 解码后的 `pid` 未再编码，可经 `%0d%0a` 注入任意响应头/拆分响应；非 Latin-1 `pid` 还会触发双状态行。
  - F-02（Medium，已修）：旗舰“导出追溯矩阵 CSV”的 `csvCell` 未中和电子表格公式前缀（`= + - @ TAB CR LF`），需求标题/ID/文件名等可注入 `=HYPERLINK(...)`/DDE 类公式；同时 baseline 派生的下载文件名未清洗。
  - F-03（Low，已修）：默认 `umask 022` 下数据目录 `0755`、SQLite/`-wal`/`-shm` 与上传敏感制品 `0644`，同机其他本地用户可读；单用户本地工具风险 Low。
  - F-04（Low，已修）：合法 JSON 但含未配对代理项（如 `{"name":"\ud800"}`）或极深嵌套数组时返回 500 `INTERNAL_ERROR`（日志带堆栈），应为 400 客户端错误。
  - F-05（Low，已修）：HTTP 构帧边界：重复 `Content-Length` 只取首个值；带声明体的 GET 其 body 未消费会作为下一请求被解析（keep-alive 连接内请求走私/响应错配）。
- **残余/已接受风险（未修复，均记录）**：R-01 Low（归档成员名接受 Unicode 双向覆盖/C1 控制字符）；R-02 Low（`TRACE`/自定义未知方法走 Python 默认 501 HTML，无 `nosniff`/CSP）；R-03 Low（用户显式 `idPattern` 可构造灾难性回溯，仅能拖慢到 engine 子进程超时，本地自 DoS）；R-04 Info（CMake configure 任意代码执行属已知设计限制，非新漏洞，但 UI 风险提示与进程组清理不足）；R-05 Info（Phase1 无认证/无 Host 校验，DNS rebinding/本机进程可控 API；`GET /api/jobs/{jid}` 设计上全局可读）；R-06 Info（`sourcePath` 审计记录含服务端绝对路径；`actor` 可伪造）。

| ID | 严重度 | 状态 | 一句话 |
|---|---|---|---|
| F-01 | Medium | 已修复（921d4b9） | `/studio/{pid}` 重定向 CRLF 响应头注入 / 响应拆分 |
| F-02 | Medium | 已修复（921d4b9） | Studio 追溯矩阵 CSV 公式注入（+ 下载文件名清洗） |
| F-03 | Low | 已修复（921d4b9） | 数据目录/SQLite 默认同机可读 |
| F-04 | Low | 已修复（921d4b9） | 未配对代理项/超深 JSON 导致 500 而非 400 |
| F-05 | Low | 已修复（921d4b9） | 重复 Content-Length / GET 带体导致 keep-alive 错配 |
| R-01 | Low | 未修复（残余） | 归档文件名允许 bidi/C1 格式控制字符 |
| R-02 | Low | 未修复（残余） | 未知 HTTP 方法 501 默认页缺安全头 |
| R-03 | Low | 已接受（本地） | 显式 `idPattern` 灾难性回溯，engine 子进程超时兜底 |
| R-04 | Info | 已接受风险 | CMake configure 执行任意代码、超时仅杀直接子进程；非沙箱 |
| R-05 | Info | 已接受风险 | 无认证/无 Host 校验；无 CORS/JSON-only 仅挡住简单 CSRF |
| R-06 | Info | 已接受风险 | sourcePath 审计含绝对路径；actor 非身份 |

### 回归/探针实际结果

```text
# 独立审计套件（新增 34 用例；真实 HTTP + 临时数据目录；含 1 个真实 CMake/ingestion 用例）
PYTHONPATH=platform python3 -m unittest discover -s platform/tests/security_audit -t platform
Ran 34 tests in 2.589s — OK

# 平台全套（原 96 + 审计新增 34 = 130）
PYTHONPATH=platform python3 -m unittest discover -s platform/tests -t platform
Ran 130 tests in 6.117s — OK

# ingestion 测试单独复跑
PYTHONPATH=platform python3 -m unittest discover -s platform/tests/ingestion
Ran 32 tests in 1.448s — OK

# Studio TypeScript/构建验证（本地 npm 缓存安装后）
(cd studio && npm run build)   # tsc --noEmit && vite build 成功，dist/index.html 1,077.27 kB
```

> 备注：测试运行会在 stderr 打印故意注入的异常日志（`unexpected failure in job`/`validate_requirements crashed` 等）及预期 4xx 的 Python 日志，不是失败；最终均 `OK`。测试输出不写入工作树（仅 `/tmp` 的 `TemporaryDirectory`）。工作树的 `studio/node_modules`、`studio/dist` 为 `.gitignore` 忽略的本地产物，未提交。

## 3. 已修复发现详情

### F-01（Medium，已修复）`/studio/{pid}` 302 重定向响应头注入 / 响应拆分

- **位置（基线 `def52c8`）**：`platform/traceweave_platform/server.py:285-288`（`_segments_and_query` 用 `unquote(part)` 得到已解码路径段）、`server.py:459-467`（`_handle_studio_get` 在验证项目存在前，直接用 `pid` 拼 `self._redirect(f"/studio/{pid}/index.html")`）、`server.py:223-230`（`_redirect` 原样 `send_header("Location", location)`）。Python 3.14 `BaseHTTPRequestHandler.send_header` 只做 Latin-1 编码，不拒绝 CR/LF。
- **影响**：未认证 loopback HTTP 客户端发送 `/studio/x%0d%0aX-Injected:%20yes%0d%0aSet-Cookie:%20a=b` 即让服务返回 302 并真实带出 `X-Injected: yes` 与 `Set-Cookie: ...`（实测见下）。可被用于缓存投毒（若未来部署在反向代理后）、注入 `Set-Cookie`/重定向相关头、或非 Latin-1 `pid`（如 `/studio/%E4%B8%AD%E6%96%87`）在已缓冲 302 状态行后抛 `UnicodeEncodeError`，写出 `HTTP/1.1 302` + `HTTP/1.1 500` 双状态行导致连接解析错乱。CWE-113/CWE-93。单用户回环默认部署降低实际风险，但属于确定的头部注入漏洞，定为 Medium。
- **复现/证据（已固化为回归）**：
  - 测试：`tests.security_audit.test_http_surface.HttpSurfaceTests.test_redirect_response_splitting_blocked`、`...test_redirect_non_ascii_and_space_pid_is_percent_encoded`。
  - 修复前 raw socket payload：
    ```
    GET /studio/x%0d%0aX-Injected:%20yes%0d%0aSet-Cookie:%20a=b HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n
    ```
    实际响应头片段（修复前）：`Location: /studio/x\r\nX-Injected: yes\r\nSet-Cookie: a=b/index.html`；修复后仅 1 个状态行、Location 为 `/studio/x%0D%0A.../index.html`、无 `X-Injected`/`Set-Cookie`。
  - 修复前 `/studio/%E4%B8%AD%E6%96%87` 返回 `HTTP/1.1 302` 紧跟 `HTTP/1.1 500`；修复后单个 `HTTP/1.1 302` 且 `Location: /studio/%E4%B8%AD%E6%96%87/index.html`；空格 pid 编码为 `%20`。
- **根因/修复**：对 `Location` 中的不可信路径段重新做 percent-encoding：`self._redirect(f"/studio/{quote(pid, safe='')}/index.html")`（`server.py:503-507`）；`_redirect` 增加纵深防御，发现 `\r\n\x00` 直接抛 `ValidationError`（`server.py:223-227`）；`quote` 同时解决非 Latin-1 与空格/控制字符。修复后正常 hex 项目 ID 的既有重定向行为不变（原有测试通过）。
- **建议**：保持任何响应头中不放未经编码的 URL 数据；若未来加反向代理，让代理也拒绝畸形 Host/响应头。

### F-02（Medium，已修复）Studio 追溯矩阵 CSV 公式注入（+ 下载文件名清洗）

- **位置（基线 `def52c8`）**：`studio/src/data/model.ts:144-147` 的 `csvCell` 仅按 `[",\r\n]` 做 RFC4180 引号转义，没有公式前缀中和；`import { csvCell }` 被 `buildTraceMatrixCsv`（`model.ts:252`）用于所有导出单元格；`triggerCsvDownload`（`model.ts:253-255`）把用户提交的 `model.project.baseline` 原样拼进 `anchor.download`。对照：同仓 `studio/src/views/ProjectImport.tsx:210-213` 的 `quotedCsvCell` 已有 `^[=+\-@\t\r]` 守卫，追溯矩阵导出路径遗漏。
- **影响**：需求 CSV 的 ID/title/text/module/status、文件名、代码符号/raw 注解等由导入者控制；若以 `=HYPERLINK("http://attacker.example","click")`、`+cmd|...`、`@SUM(...)`、`-...` 或前导 TAB/CR/LF 开头，导出的 `TraceWeave_<baseline>_trace-matrix.csv` 被 Excel/LibreOffice 打开时会作为公式执行（可外联、数据外带、旧版 DDE 命令执行）；这是已被同仓另一导出路径认识并防护的真实遗漏，CWE-1236，定 Medium（需要用户打开导出文件）。
- **复现/证据（已固化）**：`tests.security_audit.test_content_injection.ContentInjectionTests.test_csv_formula_injection_in_trace_matrix_export_is_neutralised`。测试从 `studio/src/data/model.ts` 提取真实 `csvCell`/`csvFilenamePart` 函数并用 Node 执行（无浏览器假数据）：
  - 修复前：`csvCell('=HYPERLINK("http://attacker.example","click me")')` 返回 `"=HYPERLINK(""http://attacker.example"",""click me"")"`，Python `csv.reader` 解析出的单元格仍以 `=` 开头。
  - 修复后：同一输入输出被加前导单引号（`'=HYPERLINK...`），解析后单元格不以 `= + - @ TAB CR LF` 开头；普通 `normal title`、`quote " and, comma` 的 RFC4180 输出保持。
  - 修复前 baseline ``基线/../a:b*c?d"e<f>g|h\i\x00j`` 会进入下载名；修复后 `csvFilenamePart` 替换 `\ / : * ? " < > |` 与 C0/DEL 控制字符、截断 80 字符且空值回退 `baseline`；`ADM-SYNTHETIC-1.0`/`中文基线 A` 不受影响。
- **根因/修复**：`studio/src/data/model.ts:144-150` 在 CSV 转义前对字符串做 `if (/^[=+\-@\t\r\n]/.test(text)) text = \`'${text}\`;`（与 `quotedCsvCell` 同策略）；新增并导出 `csvFilenamePart`（`model.ts:255-257`），`triggerCsvDownload` 使用它计算 `baseline`（`model.ts:259-263`）。`npm run build`（`tsc --noEmit`）通过。
- **建议**：所有由用户数据生成的 CSV/XLSX 导出统一复用同一 `csvCell` 纯函数并加单元测试；不要把需求文本/ID 直接写入 CSV 公式单元格。

### F-03（Low，已修复）默认 `umask 022` 下数据目录与 SQLite/上传制品同机其他用户可读

- **位置（基线 `def52c8`）**：`platform/traceweave_platform/service.py:369-376`（`mkdir(... )` 依赖进程 umask，未设私有权限）；`platform/traceweave_platform/storage.py:140-153`（SQLite 连接未 `chmod`）；`util.atomic_write_bytes`、`archive.py` 的 `open(..., "xb")`/`mkdir` 均走默认 0666/0777 与 umask。`--data-dir` 默认 `.local/platform-data`，包含 SQLite（项目/审计/需求计数元数据）、`blobs/archives/*.bin` 原始源码归档、源码快照、完整需求 CSV、`trace-model*.json`（含 `codeContents` 源码全文）。
- **影响**：本机其他本地用户（同机多账户/共享宿主机）在默认 `umask 022` 下可读 `data_dir`（实测 `0755`）、`platform.sqlite3` 与 `-wal`（实测 `0644`）、`atomic_write` 临时文件/归档 blob/需求快照（`0644`），泄漏私有需求与源码。Phase1 定位“本地单用户工具”，故按题述记 Low；修复成本极低。
- **复现/证据（已固化）**：`tests.security_audit.test_storage_concurrency.StorageConcurrencyTests.test_default_data_permissions_are_private` 在测试内临时设 `umask 0o022` 后启动真实服务并完成上传/快照/构建/激活。修复前直接探针输出：
  ```text
  data dir 0o755 db 0o644 wal 0o644 atomic file 0o644
  ```
  修复后测试断言 `data_dir`、`projects/`、`blobs/`、`blobs/archives/`、`tmp/` 的 group/other 位为 0（实测 0700），`platform.sqlite3` 及存在的 `-wal`/`-shm` group/other 位为 0（0600）；并确认敏感制品均位于该私有数据目录祖先下。
- **根因/修复**：`service.py:369-389` 使用 `mkdir(..., mode=0o700)` 并显式对 `data_dir`、`projects`、`blobs`、`blobs/archives`、`tmp` `chmod 0o700`（忽略不支持 chmod 的文件系统错误）；`storage.py:155-162` 在初始化后 `chmod` 数据库及 `-wal`/`-shm` 为 `0600`。修复不依赖 CLI 入口，直接构造 `PlatformService` 也生效；不改变数据内容/API/正常功能。后代制品文件仍可能保留 0644 模式，但全部目录祖先中对其他用户无 `x` 权限，无法遍历读取；已在文档中如实说明。
- **建议**：生产部署仍用专用低权限 OS 用户 + 独立挂载目录 + 磁盘加密；不要把 `--data-dir` 放在共享可写目录。

### F-04（Low，已修复）未配对 Unicode 代理项与超深嵌套 JSON 导致 500 `INTERNAL_ERROR`

- **位置（基线 `def52c8`）**：`platform/traceweave_platform/server.py:271-281` 的 `_read_json` 用 `json.loads(text)` 仅捕 `ValueError`；`json.loads` 对 `{"name":"\ud800"}` 成功产出含孤立代理项的 Python str，随后 `service.create_project` 在 SQLite 绑定参数时抛 `UnicodeEncodeError`；对 200,000 层数组 `json.loads` 抛 `RecursionError`（非 `ValueError`）。`do_POST` 兜底 `except Exception` 只回通用 500 并 `logger.exception` 打堆栈。实测修复前：
  - `POST /api/projects` body `{"name":"\ud800"}` → HTTP 500 `{"error":{"code":"INTERNAL_ERROR","message":"服务器内部错误"}}`；服务端日志 `UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' ...`。
  - 200,000 层嵌套 `[`/`]` body → HTTP 500；日志 `RecursionError: Stack overflow ... while decoding a JSON array`。
- **影响**：低：未泄漏 traceback/路径（响应仍为通用中文），无状态变化；但攻击者可稳定触发 500 与高成本异常日志/16MB 级栈峰值，违反接口“400 畸形输入”契约，也掩盖真实 500 告警。定 Low。
- **复现/证据（已固化）**：`tests.security_audit.test_http_surface.HttpSurfaceTests.test_lone_surrogate_and_deeply_nested_json_are_client_errors`；修复后上述输入均 HTTP 400 `VALIDATION_ERROR`，`{"name":"ok","description":"\udfff"}`、`actor` 代理项同样 400，项目数为 0。
- **根因/修复**：`server.py:286-297`：`json.loads` 捕 `(ValueError, RecursionError)` → 400；解析为 dict 后立即做 `json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")`，捕获 `(UnicodeEncodeError, ValueError, RecursionError)` → 400 `请求体包含无法编码的 Unicode 字符或非有限数值`。这同时提前拒绝 `NaN`/`Infinity` 非有限数。正常请求行为/既有 400/413 用例不变。
- **建议**：接口层统一做严格 JSON 清洗；若未来引入流式/大 body，注意额外 `dumps` 往返的 CPU/内存开销（默认 32 MiB 上限内可接受）。

### F-05（Low，已修复）重复 `Content-Length` 与 GET 带声明请求体导致连接内请求走私 / 响应错配

- **位置（基线 `def52c8`）**：`server.py:238-263` 的 `_read_json` 用 `self.headers.get("Content-Length")` 只取首个头，`Content-Length: 15` + 第二个 `Content-Length: 99` 时读首值 `15`，剩余字节留在 keep-alive 连接被 HTTP 解析器当下一请求；`Transfer-Encoding` 也只取首个头，多个 TE 头可绕过 `!= "identity"` 的拒绝。`do_GET`（`server.py:290-298`）完全不检查请求体声明，`GET /api/health` 带 `Content-Length: N` 的 body 被忽略，body 被解析成第二个请求。实测修复前 raw socket：一次发送 `GET /api/health`（带 `Content-Length: 72`）+ 其后的 `GET /api/health` body，收到 `2` 个 `HTTP/1.1 200` 响应（`raw.count(b"HTTP/1.1 ") == 2`）。
- **影响**：低：无认证/无反向代理的 Phase1 中，攻击者仅能让自己的连接产生错配请求/响应，不能跨用户或提权；但若部署在代理后或不支持 HTTP 流水线假设的客户端/中间件，重复 CL 与 TE 歧义可升级为请求走私。修复后解析器明确拒绝并 `Connection: close`。
- **复现/证据（已固化）**：`tests.security_audit.test_http_surface.HttpSurfaceTests.test_duplicate_content_length_and_chunked_requests_rejected`（重复 `Content-Length: 15` + `Content-Length: 99`，body 为合法 `{"name":"dup"}` 后接 `GET /api/health`：断言只有 1 个 `HTTP/1.1 400`、`connection: close`、项目未创建；`Transfer-Encoding: chunked` 同样 400 + close）、`...test_get_with_declared_body_does_not_desync_connection`（GET 带 CL 返回单 400+close；正常无 body 的流水线 GET 仍两个 200）；`...test_methods_are_rejected_without_cors` 覆盖正常方法拒绝。
- **根因/修复**：`server.py:239-253` 用 `headers.get_all("Transfer-Encoding")` 合并所有值并以 `", "` 拼接后再与 `identity` 比较；`get_all("Content-Length")` 多于一个直接 400 + close。`server.py:307-329` 新增 `_reject_declared_body_on_get()`：GET 若有多个 CL、非 identity TE、CL>0 或 CL 非法，则 400 + `Connection: close` 不再处理。包括 POST 空体 `allow_empty` 的既有行为未受影响；全部原有 130/32 测试通过。
- **建议**：保持只接受单一明确 `Content-Length`（或未来只由成熟 WSGI/ASGI 服务器解析 HTTP）；若暴露到反代后，同时限制/规范化上游头。

## 4. 残余风险与已接受设计限制

### R-01（Low，未修复，残余）归档成员名接受 Unicode 双向覆盖 / C1 控制字符

- **位置**：`platform/traceweave_platform/archive.py:88-108` `_bad_name` 只拒绝 `ord(ch) < 0x20`、`0x7F`、`\x00`、反斜杠、绝对/`..`、盘符；未拒绝 `U+202A–U+202E`（bidi override）、`U+2066–U+2069`、C1 `U+0080–U+009F`。`util.clean_filename`（`util.py:129-141`）同样只用 `_CONTROL`（0x00–1F/7F）。
- **影响**：低。无法路径穿越；但源码快照/后续模型 `file` 展示可能出现视觉上倒序或含不可见 C1 的文件名，造成文件名伪装/日志不可读（CWE-1007 类）。
- **复现**（纯函数临时 zip）：
  ```bash
  PYTHONPATH=platform python3 - <<'PY'
  import io, zipfile, tempfile
  from pathlib import Path
  from traceweave_platform.archive import extract_archive
  from traceweave_platform.config import Limits
  b=io.BytesIO()
  with zipfile.ZipFile(b,'w') as z:
      z.writestr('ok.txt',b'x'); z.writestr('a\u202eb.txt',b'y'); z.writestr('c1\u0085d.txt',b'z')
  with tempfile.TemporaryDirectory() as d:
      p=Path(d); (p/'a.zip').write_bytes(b.getvalue())
      print(extract_archive(p/'a.zip','a.zip',p/'out',limits=Limits()))
      print([repr(x.name) for x in (p/'out').iterdir()])
  PY
  # 实测输出包含 '\u202e' 与 '\u0085' 成员，accepted 3
  ```
- **建议**：`_bad_name`/`clean_filename` 对 `unicodedata.category(ch) == "Cc"`（含 C1）与 bidi 控制集合拒绝或规范化提示；该轮未改以保持最小修复范围并避免误伤合法含 ZWJ 的 Unicode 文件名。

### R-02（Low，未修复，残余）未知 HTTP 方法返回 BaseHTTPRequestHandler 默认 501 HTML，缺安全头

- **位置**：`platform/traceweave_platform/server.py:332-356` 仅实现 `do_GET/do_POST/do_PUT/do_PATCH/do_DELETE/do_OPTIONS/do_HEAD`；`TRACE`、`FOO`、`CONNECT` 等由 `BaseHTTPRequestHandler` 默认 `send_error(501, "Unsupported method (...)")` 输出 HTML，未经过本服务 `_SECURITY_HEADERS`，实测响应无 `X-Content-Type-Options: nosniff`、无 CSP。
- **影响**：低/信息。响应为 `Content-Type: text/html;charset=utf-8` 且方法名被 Python 转义，不执行脚本、不改变状态；仅头不一致/可能被旧浏览器 MIME 嗅探。Server banner 仍为 `TraceWeavePlatform `（不含 Python 版本，实测正常响应）。
- **复现**：`curl -i -X TRACE http://127.0.0.1:PORT/` → `HTTP/1.1 501 Unsupported method ('TRACE')` HTML，无 `nosniff`/CSP；正常 `PUT/DELETE/OPTIONS/HEAD` 为 405 JSON+安全头（已由审计用例覆盖）。
- **建议**：覆写 `send_error` 或 `do_TRACE/do_CONNECT` 走统一 JSON 错误信封 + `_SECURITY_HEADERS`。

### R-03（Low，已接受，本地自 DoS）显式 `idPattern` 灾难性回溯，仅由子进程超时兜底

- **位置**：`platform/traceweave_platform/service.py:588-590`（`create_project` 仅 `re.compile(pattern)` 验语法，长度≤512，不拒绝 `(a+)+$` 类模式）；`ingestion/build.py:_resolve_id_pattern` 用 `compiled.fullmatch` 校验低层 ID 后把用户 pattern 传给冻结 engine；`engine/traceweave_engine/cscan.py:330-332` 将 pattern 包装后对注释行 `finditer`。`ingestion/build.py` 对 engine 子进程默认 `engine_timeout=120s`，超时 kill 直接子进程并清理 staging。
- **影响**：低：单用户本地工具里，能创建项目的人本来就能上传 CMake 源码并触发任意 configure 代码；恶意/手滑的正则只会让后台构建 worker 最长占满约 120s（期间同项目锁被持有，其他项目可能排队）然后失败。未作为新漏洞修复；若 Phase2 多用户需限制 pattern 语法/复杂度或沙箱 worker。
- **复现/建议**：创建项目 `{"name":"x","idPattern":"(a+)+$"}` 被接受（合法正则）；上传带长 `a` 注释的源码并构建会耗时到 engine 超时。建议限制 `idPattern` 为简单字符类+量词/白名单，或对 pattern 做回溯安全检测。

### R-04（Info，已接受设计限制）CMake configure 执行任意项目代码；超时只杀直接子进程；UI 提示不够显著

- **位置/事实**：`platform/README.md:65`、`platform/README.md:321-322`、`platform/docs/INGESTION.md:315-324` 均明确“configure 会执行任意 CMake 代码、不是沙箱、只对可信源码、生产须容器/低权限”；`ingestion/source_scan.py:4-8` 头注释同。白盒检查：`project_import/traceweave_import/cmake_api.py:78-103` 以 argv 列表 `subprocess.run([...], shell=False)` 调 `cmake -S -B`，preset 仅 regex `[A-Za-z0-9_.:-]+` 并作为数据传给 preset 解析，未发现 shell/命令参数注入；`CMakePresets.json` 里的 `cacheVariables`/`environment` 可影响 `cmake` 子进程环境（如动态链接器变量），但其能力不超过项目本来可执行的任意 CMake 脚本。**残余细节**：`subprocess.run(timeout=...)` 超时仅 kill 直接 `cmake` 子进程，不建进程组/不杀孙进程；恶意 `execute_process(... &)` 可在作业失败后留下后台子进程（configure 本身已可任意代码，故非新漏洞）。Console 上传区只说明会执行真实 configure，未在上传前以醒目文字警告“不可信归档=本机任意代码”。服务非回环绑定只在 stderr 打警告。
- **结论/建议**：不把已知设计限制当新漏洞；风险披露（README/INGESTION）充分到“文档”，但建议产品化前：① 在 Console 上传页醒目风险提示并二次确认，默认仅回环；② 生产部署使用一次性低权限无网容器/独立用户，CPU/内存/进程数限额；③ 子进程加进程组/超时强杀（`start_new_session` + `killpg`）与更短超时；④ 不要把不可信归档放入高权限服务进程。

### R-05（Info，已接受设计限制）无认证/无 Host 校验；CORS 与 JSON-only 只挡简单 CSRF；`/api/jobs/{jid}` 全局可查询

- **位置**：`platform/README.md:61-64, 322-323` 明示无登录/认证/RBAC、无 TLS/CSRF token/限流、`actor` 仅标签；`server.py` 无 `Origin`/`Host` 允许列表校验。实测无 `Access-Control-Allow-Origin`/`Allow-Methods`，`OPTIONS` 405；简单表单 `text/plain` POST 被 400 拒绝，浏览器需 CORS 预检的 `application/json` 跨站请求被无 CORS 挡住。但：无 Host 校验+无认证意味着**恶意网页可通过 DNS rebinding**（站点自身 origin 解析到 127.0.0.1）同源访问 API；任何本机同用户进程本来就可调用 API/写数据目录。`GET /api/jobs/{jid}` 按文档是全局便利端点（不带 pid），能读任意随机 job id 的元数据（job_ 为 64bit 随机 hex，不可猜）；`project_id` 仍只由服务端从路径约束。`GET /api/projects/{pid}/audit` 等仅项目内范围。
- **结论/建议**：作为 Phase1 单用户本地工具接受，不能宣称有安全隔离；若监听非回环、多人共享主机或运行不可信浏览器环境，需先加认证/Host 白名单/CSRF token/反向代理并保持 loopback 绑定。

### R-06（Info，已接受）`sourcePath` 审计含绝对路径；`actor` 可伪造；本地文件系统篡改不在 API 边界内

- **位置**：`service.py:823-831` 的 `source_import_started` detail 带 `sourceRoot: str(source_resolved)` 绝对路径；`actor` 经 `clean_actor` 只校验长度/控制字符，任何调用者可填任意显示名。模型/错误响应不泄漏 data_dir/临时目录/`/Users/`（审计用例实测）。另外 `blobs/archives/<sha>.bin` 在导入时按内容寻址保存但后台提取前不重新核对 blob 哈希；源快照/制品为本地文件，有 data_dir 写权限者可篡改（已 ready 证据激活前会重新校验模型结构；本机同用户攻击者本就拥有同等权限）。
- **结论/建议**：本地审计是“append-only 本地记录”非不可抵赖外部存证（README 已述）；Phase2 多用户请脱敏绝对路径、加 HMAC/远程审计。

## 5. 负向/通过项（探针实测的安全属性）

以下均在 `platform/tests/security_audit/**` 中为可重复断言，**修复前即通过**，说明这些攻击向量在当前基线已被有效控制：

| 领域 | 探针（测试名） | 结论 |
|---|---|---|
| HTTP 安全头 | `test_security_headers_on_api_console_errors_and_server_banner` | API/错误 JSON 带 `nosniff`/`no-referrer`/`DENY`/`Permissions-Policy`/`Cache-Control: no-store`；无 `Access-Control-Allow-Origin`；Server banner 不含 Python 版本；Console CSP `script-src 'self'` 无 `unsafe-inline`；Studio CSP 禁 `object-src`/frame |
| 方法/CORS | `test_methods_are_rejected_without_cors` | `PUT/PATCH/DELETE/OPTIONS/HEAD`=405 且无 CORS；POST 到只读路由/studio 被拒；`text/plain` 简单跨站 POST 不能建项目 |
| 路径穿越/静态 | `test_static_traversal_variants_and_symlink_boundary` | `%2e%2e`、`..%2f`、`..%5c`、双编码、`%00`、`/console/%2e%2e`、Console/Studio 内符号链接逃逸、文件后 NUL 等均 404/400 且不泄密；正常静态资源 200 |
| JSON/body | `test_json_content_type_malformed_utf8_and_body_limit` | 错 Content-Type、坏 JSON/UTF-8、非对象、空体 400；超限 413 且无状态变化；`application/json; charset=utf-8` 正常 |
| 查询污染/下载头 | `test_query_pollution_and_download_headers_are_safe` | 重复 `kind`/`download`/`limit` 取首值或钳制；未知 `kind`/非法 `limit`（含 5000 位数）400；`Content-Disposition` 文件名固定由服务端 ID/固定 kind 生成，不接受 `filename` 查询注入/CRLF |
| 错误/日志泄漏 | `test_errors_and_failed_jobs_do_not_leak_paths_tracebacks_or_details` | 404/400/异常路径、pipeline RuntimeError（消息含 `/private/.../secret` 路径）→ 响应/job.error/审计仅通用中文，不含根路径、`/Users/`、`Traceback` |
| 跨项目 IDOR | `test_cross_project_idor_matrix_all_404_and_state_unchanged` | source/evidence/snapshot/model/diff/activate/evidence-build 显式跨项目 ID 全部 404，A active 不变、B detail 逐字段不变；Studio 无 active 模型 404 `NO_ACTIVE_EVIDENCE` |
| 归档 zip | `test_zip_traversal_absolute_backslash_nul_and_control_names_rejected` | `../`、绝对路径、`..` 路径、反斜杠、NUL、C0/DEL、盘符全部 job failed，无落盘/无残留；`_assert_failed_clean` 同时校验 `data/tmp` 为空、无发布快照 |
| 归档 tar | `test_tar_symlink_hardlink_fifo_char_device_and_traversal_rejected` | symlink/hardlink/FIFO/chr/blk 设备及 `../`/绝对/反斜杠全部拒绝，临时清理 |
| zip 模式/重复 | `test_zip_symlink_and_special_modes_duplicates_and_path_conflicts_rejected` | zip unix mode 符号链接、FIFO、字符设备、重复文件、`a` 与 `a/b` 冲突、`./a` 与 `a` 规范化重复全部拒绝 |
| 压缩炸弹/限额 | `test_archive_size_file_count_and_compression_bomb_limits` | 100 KB 零字节（高压缩比）超 per-file 上限、成员数>max_archive_files、声明总大小>max_extracted、tar.gz 同攻击均 job failed 含“上限”；小正常归档同限额下成功 |
| base64/文件名/上传 | `test_base64_archive_filename_and_upload_limit_validation` | 非法/空白/base64 data URL/超限/非字符串、文件名带路径分隔/控制/`..`/错误扩展名、sourcePath+archive 同时/都无 → 400/413，无 revision/job 残留 |
| sourcePath | `test_source_path_whitelist_prefix_symlink_null_and_file_checks` | 前缀混淆 `allowed-evil`/`allowed/../allowed-evil`、内部符号链接指向根外、NUL、不存在、文件而非目录全 400；合法目录导入只复制普通文件，树内 symlink 被跳过；无 allow root 时 `source_path_disabled` |
| 嵌套/长名 | `test_nested_archive_is_plain_data_and_overlong_unicode_name_fails_cleanly` | 内层 zip 中 `../` 不会被递归解压（按普通字节保存）；单组件 264 字符超 FS 限制干净 job failed（非 500） |
| 重复上传/blob | `test_repeated_upload_is_content_addressed_and_does_not_overwrite_blob` | 同内容 sha256 一致、blob 目录只一份、字节不被覆盖；两次导入独立 src 版本 |
| 并发激活 | `test_concurrent_evidence_activation_is_serialised_and_consistent` | 12 线程交替激活两 ready 证据全 200；最终唯一 active、唯一 requirementSnapshot active 其余 superseded、isActive 唯一且与 active 指向一致；审计重放交替（无重复 no-op 记录）、无 500/部分状态 |
| 同项目作业串行 | `test_same_project_jobs_are_serialised_even_with_two_workers` | 2 workers + 同项目 2 个并发 build，pipeline 最大并发=1，两作业均 succeeded（`_project_lock` 覆盖全作业） |
| 失败隔离/重试 | `test_failed_build_is_isolated_and_retry_works` | 构建异常只使新 evidence failed、旧 active 不变、错误与审计不含异常文本/路径；清除故障后重建成功且不自动激活 |
| 重启恢复 | `test_restart_marks_inflight_jobs_failed_without_requeue` | 重启将 queued/running job/revision 标 failed 并写 1 次 `job_interrupted`；不自动重排队，第二次重启不重复写 |
| 审计只追加 | `test_audit_log_cannot_be_modified_through_db_or_api` | SQLite UPDATE/DELETE 触发器拒绝；API PUT/PATCH/DELETE 405、POST audit 404；读取与之前完全相同；审计无路径/内部表名 |
| ID/哈希/篡改 | `test_ids_are_random_hex_and_artifact_hashes_bind_content` | `prj/src/req/ev/job/aud` 均 `前缀_16 hex` 随机唯一（20 项目无碰撞）；archive sha256/内容寻址 blob 精确匹配；需求文件 sha256 64 位；篡改 ready 证据模型后激活 409 且 active 不变 |
| 内容注入静态 | `test_console_and_studio_sources_have_no_dangerous_raw_html_sinks` / `test_escaped_console_escaper_neutralises_html_and_quotes` | 全仓 grep `dangerouslySetInnerHTML`/`innerHTML`/`document.write`/`eval`/`new Function` 无危险 sink（Studio TS/TSX 零命中；Console 仅经 `esc()` 的模板字符串）；`esc` 实际执行把 `<img onerror>`/`<script>`/`'"&<>` 转成实体，正常中文不变；`esc` 用于 error message/details、项目名、快照标签、错误、diff 标题/ID 等 |
| 正则高亮注入 | `test_requirement_ids_with_regex_metacharacters_do_not_break_token_highlighter` | `CodeViewer.commentTokenPattern` 用 `escape`（`replace(/[.*+?^${}()|[\]\\]/g, '\\$&')`）再 `.map(escape)`；Node 实测 `(a+)+$`/`A|B.*`/`X[Y]` 作为字面量匹配，不形成嵌套量词/不 crash（ID 排序按长度也降低回溯） |
| 恶意文案往返 | `test_malicious_project_and_snapshot_strings_round_trip_as_json_not_html` | `<img ...>`/`<svg onload>`/`<script>` in name/description/label/baseline/title 存为原样 JSON 数据；API Content-Type JSON + nosniff 非 HTML；Console 转义路径已单测 |
| 模型下载头 | `test_model_json_download_headers_cannot_be_header_injected` | `Content-Disposition` 固定 `attachment; filename="traceweave-{ev_id}-extended.json"`、字符集受限；`filename=../../evil%0d%0aX:1` 查询无效；`Cache-Control: no-store` |
| 真实旗舰链路 | `test_real_pipeline_model_has_no_absolute_paths_and_is_marked_non_demo` | 真实 CMake/Ninja：examples/cmake-adm zip scan 成功、真实四 CSV counts 4/8/12/25、真实 engine/hierarchy 构建成功并激活；base/extended `demo:false`、`project.name` 精确（含 `<b>`/`&` 文案仍为数据）、`baseline=AUDIT-B1`；模型/详情无 `data_dir`、repo 根、`/Users/`、`/private/var/folders/` 泄漏 |
| 其余负向探测 | 见各测试断言 | `sourcePath` root 本身解析及 symlink 目标限制、归档/上传路径不落盘、重复审计/重启不重复、diff 非 ready/跨项目只读无副作用、异常不泄漏等均符合文档 |

## 6. 复跑方式

在修复分支工作树根目录：

```bash
cd /Users/zzkluck/Projects/agent_workspace/vscode_ext/.local/worktrees/hardening

# 独立审计探针（34 tests，约 2.6s；含真实 CMake 一个用例）
PYTHONPATH=platform python3 -m unittest discover -s platform/tests/security_audit -t platform -v

# 平台全套（130 tests，应 OK；含原 96 + 审计 34）
PYTHONPATH=platform python3 -m unittest discover -s platform/tests -t platform

# 摄取层（32 tests，真实 CMake）
PYTHONPATH=platform python3 -m unittest discover -s platform/tests/ingestion -v

# 可选：Studio 类型检查/构建（需先 npm ci；node_modules/dist 被忽略）
(cd studio && npm run build)
```

## 7. 审计限制与声明

- 本审计是时间盒的 Phase1 攻击性验证，不构成零漏洞证明、第三方认证或生产安全背书；没有做 fuzzing 覆盖全部解析器、真实多浏览器/代理部署测试、同机多用户隔离实验、长期 DoS 或供应链 CVE 扫描。
- 所有修复仅涉及 4 个必要文件（`server.py`/`service.py`/`storage.py`/`studio/src/data/model.ts`）+ 新增独立 `platform/tests/security_audit/**` + 本报告；未改根其他目录/冻结 rc 归档/既有测试，未改现有测试断言以减少覆盖，未推送 `main`。
- 对已知限制（无认证/无 TLS/无沙箱/无配额）的判断是“已披露且符合 Phase1 本地单用户定位”，不是声称不存在风险；上线到任何共享或不可信环境前必须先落地 R-04/R-05 与 Phase2 安全边界。
