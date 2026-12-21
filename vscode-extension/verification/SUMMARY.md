# SSY TraceWeave VS Code shell — verification summary (2026-12-17, macOS arm64)

## Deliverable

- VSIX absolute path: `/Users/zzkluck/Projects/agent_workspace/vscode_ext/vscode-extension/dist/ssy-traceweave-shell-0.1.0.vsix`
- Size: `1,974,928` bytes (约 1.88 MB), 27 archive entries
- SHA-256: `720e1a78d78ad722a500ceebdde56109d05916751e447d333912b6304772cee1`
- Bundled `dist/extension.js` SHA-256: `36fe70331cfc6c9edd937e32ccbb7191517a55a07ce2e7f6a1ce83513fba56a4` (identical inside VSIX)
- Demo model copy SHA-256: `2edd708a7bc4b7aea0aecd1a55ba74f431a3bd6403d3f30fe546deb593c1db65` (byte-identical to `engine/build/demo/trace-model.json`, also identical inside VSIX)

> 历史记录（2026-12-17，作者机）与当前 tracked 文件的差异（2026-12-22 注）：本文件保留打包/验证当时的结果，VSIX/归档字节未改动。按当前仓库复核，`vscode-extension/demo-workspace/.traceweave/trace-model.json` 是较早演示副本，与 `engine/build/demo/trace-model.json` **仅 `generatedAt` 不同**（其余字段完全一致，SHA-256 分别为 `2edd708a…db65` 与 `524f4012…716e39`）。单元测试已改为验证“除 `generatedAt` 外全等”，并随 CI 运行，见 `vscode-extension/README.md`。

## Results

| Check | Result | Evidence |
| --- | --- | --- |
| TypeScript `tsc --noEmit -p tsconfig.json` | exit 0, 0 errors | `verification/typecheck.log` |
| esbuild bundle | exit 0, `dist/extension.js` 95.9 KB | `verification/build.log` |
| Unit tests (`node --test`) | **24 / 24 passed, 0 failed** | `verification/unit-tests.log` |
| Real VS Code extension-host integration (`@vscode/test-electron` 4.0.0; VS Code 1.151.0 stable arm64; Electron 43.8.13) | **18 / 18 checks passed**, runTests exit 0 | `verification/integration-vscode.log` |
| `vsce package` | exit 0, 27 files, 1.88 MB, unzip test OK | `verification/vsce-package.log`, `verification/vsix-contents.txt`, `verification/vsix-sha256.txt` |
| Real VS Code CLI installation of final VSIX in fresh `/tmp` profile | exit 0; lists `traceweave-local.ssy-traceweave-shell@0.1.0` | `verification/vsix-install.log` |

## Integration checks proven in real extension host

- Extension found/activated; actual state ready; model digest + stats `12 req / 10 covered / 2 gaps / 83.3% / 14 valid / 1 orphan / 15 annotations / 1 issue`.
- Contributed commands registered; status bar shows `$(shield) SSY Trace · 10/12 已锚定 · 2 缺口 · 1 孤立引用`.
- Real `vscode.executeCodeLensProvider`: 15 lenses (14 shield linked + 1 warning orphan) across 5 source files; all map to model `tagLine - 1`; `SSY-LLR-001` at `src/adm_input.c` zero-based line 23 with title `$(shield) SSY-LLR-001 · 查看低级需求`; two adjacent lenses at `src/adm_alert.c` line 91 (`SSY-LLR-005`, `SSY-LLR-011`); orphan `SSY-LLR-099` warning at `src/adm_health.c` line 42.
- Real `vscode.executeLinkProvider`: 2 links in adm_input.c, 4 in adm_alert.c (two on multi-ID line), 4 in adm_health.c; exact token ranges and `command:traceweave.openRequirement?...` targets; orphan link tooltip.
- Real `vscode.executeHoverProvider`: linked hover includes title/已锚定/summary/合成演示; orphan hover includes 孤立引用/未找到对应需求/reference.
- Commands `traceweave.openRequirement` (linked, gap, orphan, unknown), `traceweave.showOverview`: actual beside WebviewPanel alive, title set, `webview.html` assigned; actual HTML contains full card metadata/evidence/status, gap wording “需求存在但未找到代码锚点”, orphan references/issue, overview rows/search/filters, nonce CSP; no unsafe-inline.
- `traceweave.revealLocation('loc-0013')`: opens real `src/adm_input.c`, selects line 26 (zero-based 25); orphan `loc-0010` opens `src/adm_health.c` line 44 (zero-based 43); temporary decoration created and cleaned.
- Auto refresh: config → missing path transitions to `error` (`missing`), warning status bar, error Webview HTML, zero lenses; clearing config restores ready/2 lenses. External /tmp model copy (explicit `modelPath`) edit detected by file watcher: modified project name reloads; truncated JSON becomes `invalid-json`; cleanup restores canonical.
- Real VS Code 1.151.0 GUI screenshots in `screenshots/*.png` (2880×1698, light theme) captured from actual Electron window via CDP; opened by a temporary `/tmp` driver extension (not shipped).

## Not automated / limitations

- No real mouse / Ctrl+Click automation inside webview DOM: button wiring, command calls, provider values and real panel HTML assignment were verified instead. Opening for screenshots used a temporary test driver calling extension commands.
- VSIX was actually installed via VS Code CLI, while the integration host loaded the extension from `--extensionDevelopmentPath`; packaged `dist/extension.js` SHA-256 equals the tested bundle.
- Snapshot line numbers come from final model; unsaved source edits are not re-parsed into requirements. No Marketplace publication/signing/telemetry. Panel not persisted across window reload. Single reusable panel only. Multi-root path picker not specialized (first workspace folder for relative modelPath; sorted first auto-discovered model). See README for full product boundaries.
