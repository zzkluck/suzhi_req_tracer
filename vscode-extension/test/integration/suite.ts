import * as assert from 'node:assert/strict';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import * as vscode from 'vscode';

interface ShellApi {
  getState(): {
    status: 'loading' | 'error' | 'ready';
    modelPath?: string;
    digest?: string;
    bytes?: number;
    schemaVersion?: string;
    demo?: boolean;
    projectName?: string;
    error?: { code: string; message: string; path?: string };
    stats?: Record<string, number>;
  };
  getLastRenderedHtml(): string;
  getStatusBarText(): string;
  isPanelOpen(): boolean;
  getPanelTitle(): string | undefined;
}

const EXTENSION_ID = 'traceweave-local.ssy-traceweave-shell';
const REAL_DIGEST = '2edd708a7bc4b7aea0aecd1a55ba74f431a3bd6403d3f30fe546deb593c1db65';
const results: Array<{ name: string; ok: boolean; error?: string }> = [];

function log(message: string): void {
  console.log(`[tw-shell integration] ${message}`);
}

async function waitFor<T>(
  label: string,
  predicate: () => T | undefined | false | null | Promise<T | undefined | false | null>,
  timeoutMs = 8000,
): Promise<T> {
  const deadline = Date.now() + timeoutMs;
  let lastError: unknown;
  while (Date.now() < deadline) {
    try {
      const value = await predicate();
      if (value) return value;
    } catch (error) {
      lastError = error;
    }
    await new Promise((resolve) => setTimeout(resolve, 60));
  }
  throw new Error(`timed out waiting for ${label}${lastError ? ` (${String(lastError)})` : ''}`);
}

async function check(name: string, fn: () => void | Promise<void>): Promise<void> {
  try {
    await fn();
    results.push({ name, ok: true });
    log(`PASS ${name}`);
  } catch (error) {
    const message = error instanceof Error ? error.stack ?? error.message : String(error);
    results.push({ name, ok: false, error: message });
    log(`FAIL ${name}: ${message}`);
  }
}

function hoverTexts(hovers: vscode.Hover[]): string[] {
  return hovers.map((hover) =>
    hover.contents
      .map((content) => (typeof content === 'string' ? content : content.value))
      .join('\n'),
  );
}

function ourLinks(links: Array<vscode.DocumentLink | vscode.DefinitionLink>): vscode.DocumentLink[] {
  return links.filter((link): link is vscode.DocumentLink =>
    'target' in link && link.target?.scheme === 'command' && link.target.toString().includes('traceweave.openRequirement'),
  );
}

function linkArgs(link: vscode.DocumentLink): string[] {
  const text = link.target?.toString() ?? '';
  const query = text.slice(text.indexOf('?') + 1);
  return JSON.parse(decodeURIComponent(query)) as string[];
}

async function provideLinks(doc: vscode.TextDocument): Promise<vscode.DocumentLink[]> {
  const links = (await vscode.commands.executeCommand<Array<vscode.DocumentLink | vscode.DefinitionLink>>(
    'vscode.executeLinkProvider',
    doc.uri,
  )) ?? [];
  return ourLinks(links);
}

async function provideLenses(doc: vscode.TextDocument): Promise<vscode.CodeLens[]> {
  const lenses = (await vscode.commands.executeCommand<vscode.CodeLens[]>('vscode.executeCodeLensProvider', doc.uri)) ?? [];
  return lenses.filter((lens) => lens.command?.command === 'traceweave.openRequirement');
}

async function provideHovers(doc: vscode.TextDocument, line: number, character: number): Promise<vscode.Hover[]> {
  const hovers = (await vscode.commands.executeCommand<vscode.Hover[]>(
    'vscode.executeHoverProvider',
    doc.uri,
    new vscode.Position(line, character),
  )) ?? [];
  return hovers;
}

export async function run(): Promise<void> {
  log(`VS Code ${vscode.version}; Electron ${process.versions.electron}; Node ${process.versions.node}`);
  log(`ELECTRON_RUN_AS_NODE=${String(process.env.ELECTRON_RUN_AS_NODE)}`);
  const workspaceRoot = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
  const rootFromEnv = process.env.TW_SHELL_ROOT;
  let extension: vscode.Extension<ShellApi> | undefined;
  let api: ShellApi;
  let config = vscode.workspace.getConfiguration('traceweave');

  await check('extension is installed in real VS Code extension host and activates to ready', async () => {
    assert.ok(workspaceRoot, 'extension host must open demo-workspace');
    log(`workspace=${workspaceRoot}`);
    extension = vscode.extensions.getExtension<ShellApi>(EXTENSION_ID);
    assert.ok(extension, `extension ${EXTENSION_ID} not found`);
    log(`extensionPath=${extension.extensionPath}`);
    const exported = await extension.activate();
    assert.ok(exported, 'activate() must return the diagnostic API');
    api = exported;
    const state = await waitFor('ready model state', () => {
      const current = api.getState();
      return current.status === 'ready' ? current : undefined;
    });
    log(`state=${JSON.stringify(state)}`);
    assert.equal(state.schemaVersion, 'traceweave/v1');
    assert.equal(state.demo, true);
    assert.equal(state.digest, REAL_DIGEST);
    assert.equal(state.bytes, 116462);
    assert.equal(state.projectName, 'ADM 大气数据监控器（合成演示）');
    assert.deepEqual(state.stats, {
      requirements: 12, covered: 10, gaps: 2, coveragePct: 83.3,
      validLocations: 14, orphanReferences: 1, totalAnnotations: 15, issues: 1,
    });
    assert.equal(path.normalize(state.modelPath ?? ''), path.join(workspaceRoot!, '.traceweave', 'trace-model.json'));
  });
  if (!api!) throw new Error('cannot continue: extension did not activate');

  const demoRoot = workspaceRoot!;
  const modelFile = path.join(demoRoot, '.traceweave', 'trace-model.json');
  const realModel = JSON.parse(readFileSync(modelFile, 'utf8')) as {
    requirements: Array<{ id: string }>;
    codeLocations: Array<{ uid: string; requirementId: string; file: string; tagLine: number; anchorLine: number; status: string; symbol: string }>;
    codeContents: Record<string, string>;
  };

  await check('manifest contributes commands/configuration and all commands are registered at runtime', async () => {
    assert.ok(extension);
    const manifest = extension.packageJSON as {
      main: string;
      activationEvents: string[];
      contributes: { commands: Array<{ command: string; title: string }>; configuration: { properties: Record<string, unknown> } };
    };
    assert.equal(manifest.main, './dist/extension.js');
    assert.ok(manifest.activationEvents.includes('onStartupFinished'));
    const contributed = manifest.contributes.commands.map((item) => item.command);
    for (const id of ['traceweave.openRequirement', 'traceweave.showOverview', 'traceweave.reloadModel', 'traceweave.openDemoWorkspace']) {
      assert.ok(contributed.includes(id), `missing contributed command ${id}`);
    }
    assert.ok(manifest.contributes.configuration.properties['traceweave.modelPath']);
    assert.ok(manifest.contributes.configuration.properties['traceweave.sourceRoot']);
    const registered = await vscode.commands.getCommands(true);
    for (const id of [...contributed, 'traceweave.revealLocation']) assert.ok(registered.includes(id), `command not registered: ${id}`);
  });

  await check('status bar reports the real model statistics and demo semantics', async () => {
    assert.equal(api.getStatusBarText(), '$(shield) SSY Trace · 10/12 已锚定 · 2 缺口 · 1 孤立引用');
  });

  // Open every model file as a real text document and collect provider output.
  const documents = new Map<string, vscode.TextDocument>();
  const lensesByFile = new Map<string, vscode.CodeLens[]>();
  await check('all 5 source files with locations open; CodeLens totals 15 at exact 1-based→0-based tag lines', async () => {
    const files = [...new Set(realModel.codeLocations.map((loc) => loc.file))].sort();
    assert.equal(files.length, 5);
    for (const file of files) {
      const abs = path.join(demoRoot, file);
      assert.ok(existsSync(abs), `demo source missing: ${abs}`);
      const doc = await vscode.workspace.openTextDocument(abs);
      documents.set(file, doc);
      await provideLenses(doc);
      lensesByFile.set(file, await provideLenses(doc));
    }
    let total = 0;
    let shields = 0;
    let warnings = 0;
    for (const loc of realModel.codeLocations) {
      const doc = documents.get(loc.file);
      assert.ok(doc, `document not opened for ${loc.file}`);
      const matching = (lensesByFile.get(loc.file) ?? []).filter((lens) =>
        (lens.command?.arguments?.[0] === loc.requirementId) && lens.range.start.line === loc.tagLine - 1,
      );
      assert.ok(matching.length >= 1, `no CodeLens for ${loc.requirementId} ${loc.file}:${loc.tagLine}`);
      total += matching.length;
    }
    for (const file of files) {
      const doc = documents.get(file)!;
      const lenses = lensesByFile.get(file) ?? [];
      assert.equal(lenses.length, realModel.codeLocations.filter((loc) => loc.file === file).length, `lens count mismatch in ${file}`);
      for (const lens of lenses) {
        assert.equal(lens.range.start.line, lens.range.end.line);
        assert.equal(lens.range.start.character, 0);
        assert.equal(lens.command?.command, 'traceweave.openRequirement');
        const title = lens.command?.title ?? '';
        if (title.startsWith('$(shield) ')) shields += 1;
        if (title.startsWith('$(warning) ')) warnings += 1;
      }
    }
    assert.equal(total, 15);
    assert.equal(shields, 14);
    assert.equal(warnings, 1);
    log(`lens totals: ${total} annotations = ${shields} shield + ${warnings} warning`);
  });

  await check('SSY-LLR-001 CodeLens appears at src/adm_input.c line 24 (0-based 23) and is clickable via command', async () => {
    const doc = documents.get('src/adm_input.c');
    assert.ok(doc);
    const lenses = lensesByFile.get('src/adm_input.c') ?? [];
    assert.equal(lenses.length, 2);
    const lens = lenses.find((item) => item.command?.arguments?.[0] === 'SSY-LLR-001');
    assert.ok(lens, 'missing SSY-LLR-001 lens');
    assert.equal(lens.command?.title, '$(shield) SSY-LLR-001 · 查看低级需求');
    assert.equal(lens.range.start.line, 23);
    assert.deepEqual(lens.command?.arguments, ['SSY-LLR-001']);
    assert.equal(doc.lineAt(23).text.trim(), '* @satisfies SSY-LLR-001');
    const second = lenses.find((item) => item.command?.arguments?.[0] === 'SSY-LLR-002');
    assert.equal(second?.range.start.line, 41);
    log(`SSY-LLR-001 lens: line0=${lens.range.start.line} title=${lens.command?.title}`);
  });

  await check('multi-ID @satisfies line yields two distinct CodeLenses (SSY-LLR-005 and SSY-LLR-011 at line 91)', async () => {
    const doc = documents.get('src/adm_alert.c');
    assert.ok(doc);
    const atLine = (lensesByFile.get('src/adm_alert.c') ?? []).filter((lens) => lens.range.start.line === 90);
    assert.deepEqual(atLine.map((lens) => lens.command?.arguments?.[0]).sort(), ['SSY-LLR-005', 'SSY-LLR-011']);
    for (const lens of atLine) {
      assert.equal(lens.command?.command, 'traceweave.openRequirement');
      assert.ok((lens.command?.title ?? '').startsWith('$(shield) '));
    }
    assert.equal(doc.lineAt(90).text.trim(), '* @satisfies SSY-LLR-005, SSY-LLR-011');
  });

  await check('orphan SSY-LLR-099 gets a warning CodeLens at src/adm_health.c line 42 and opens the orphan card', async () => {
    const doc = documents.get('src/adm_health.c');
    assert.ok(doc);
    const orphanLens = (lensesByFile.get('src/adm_health.c') ?? []).find((lens) => lens.command?.arguments?.[0] === 'SSY-LLR-099');
    assert.ok(orphanLens, 'missing orphan lens');
    assert.equal(orphanLens.command?.title, '$(warning) SSY-LLR-099 · 未找到对应需求（孤立引用）');
    assert.equal(orphanLens.range.start.line, 41);
    assert.equal(doc.lineAt(41).text.trim(), '* @satisfies SSY-LLR-099');
    await vscode.commands.executeCommand('traceweave.openRequirement', 'SSY-LLR-099');
    const html = await waitFor('orphan card html', () => {
      const current = api.getLastRenderedHtml();
      return current.includes('SSY-LLR-099') && current.includes('孤立引用') ? current : undefined;
    });
    assert.ok(html.includes('未找到对应需求'));
    assert.ok(html.includes('孤立引用 · 未知标识符 SSY-LLR-099'));
    assert.ok(html.includes('src/adm_health.c'));
    assert.ok(html.includes('adm_fault_count_clear'));
    assert.ok(html.includes('data-action="reveal" data-uid="loc-0010"'));
    assert.ok(html.includes('ORPHAN_REFERENCE'));
    assert.ok(html.includes('ISSUE-0001'));
    assert.ok(!html.includes('DOORS 模块'));
    log(`orphan card rendered: ${html.length} chars`);
  });

  await check('gap SSY-LLR-008 command opens a clear "需求存在但未找到代码锚点" card', async () => {
    await vscode.commands.executeCommand('traceweave.openRequirement', 'SSY-LLR-008');
    const html = api.getLastRenderedHtml();
    assert.ok(html.includes('SSY-LLR-008'));
    assert.ok(html.includes('看门狗服务窗口与喂狗要求'));
    assert.ok(html.includes('标注缺口'));
    assert.ok(html.includes('需求存在但未找到代码锚点'));
    assert.ok(html.includes('尚无实现位置'));
    assert.ok(!html.includes('data-action="reveal"'));
    assert.ok(html.includes('requirements/LLR_Snapshot.doors.csv:9'));
  });

  await check('command traceweave.openRequirement(SSY-LLR-001) opens a real side WebviewPanel with complete card', async () => {
    await vscode.commands.executeCommand('traceweave.openRequirement', 'SSY-LLR-001');
    const html = api.getLastRenderedHtml();
    assert.ok(html.includes('SSY-LLR-001'));
    assert.ok(html.includes('采样时间戳新鲜度判定'));
    assert.ok(html.includes('已锚定'));
    assert.ok(html.includes('ADM 对每个采样执行时间戳新鲜度判定。'));
    assert.ok(html.includes('adm_timestamp_is_fresh'));
    assert.ok(html.includes('data-action="reveal" data-uid="loc-0013"'));
    assert.ok(html.includes('SSY_LowLevelRequirements'));
    assert.ok(html.includes('requirements/LLR_Snapshot.doors.csv:2'));
    assert.ok(html.includes('Object ID'));
    assert.ok(html.includes('482101'));
    assert.ok(html.includes('Absolute Number'));
    assert.ok(html.includes('1021'));
    assert.ok(html.includes('标注覆盖 ≠ 验证通过'));
    assert.ok(html.includes('合成演示数据'));
    assert.ok(html.includes("Content-Security-Policy\" content=\"default-src 'none'; style-src 'nonce-"));
    assert.ok(!html.includes('unsafe-inline'));
    assert.equal(api.isPanelOpen(), true, 'actual WebviewPanel object must be alive');
    assert.equal(api.getPanelTitle(), 'SSY TraceWeave · SSY-LLR-001');
    const tabs = vscode.window.tabGroups.all.flatMap((group) => group.tabs);
    log(`tabGroups diagnostic: ${JSON.stringify(tabs.map((item) => ({ label: item.label, input: (item.input as { constructor?: { name?: string } } | undefined)?.constructor?.name, viewType: (item.input as { viewType?: string } | undefined)?.viewType })))}`);
    const tab = tabs.find((item) => item.label.includes('SSY TraceWeave') || ((item.input as { viewType?: string } | undefined)?.viewType ?? '').includes('traceweave'));
    if (tab) {
      log(`real webview tab: label=${tab.label} viewType=${(tab.input as { viewType?: string }).viewType}`);
      assert.ok(tab.label.includes('SSY-LLR-001'), `unexpected panel tab label ${tab.label}`);
    }
  });

  await check('unknown ID handled gracefully with safe explanatory card', async () => {
    await vscode.commands.executeCommand('traceweave.openRequirement', '<b>not-a-real-id</b>');
    const html = api.getLastRenderedHtml();
    assert.ok(html.includes('模型中没有这个标识符'));
    assert.ok(html.includes('&lt;b&gt;not-a-real-id&lt;/b&gt;'));
    assert.ok(!html.includes('<b>not-a-real-id</b>'));
  });

  await check('DocumentLinks: SSY-LLR-001 Ctrl+Click target, symbols and multi-ID line produce working command URIs', async () => {
    const inputLinks = await provideLinks(documents.get('src/adm_input.c')!);
    assert.equal(inputLinks.length, 2);
    const doc = documents.get('src/adm_input.c')!;
    const link = inputLinks.find((item) => item.range.start.line === 23);
    assert.ok(link, 'no link on SSY-LLR-001 line');
    const line = doc.lineAt(23).text;
    const start = line.indexOf('SSY-LLR-001');
    assert.equal(link.range.start.character, start);
    assert.equal(link.range.end.character, start + 'SSY-LLR-001'.length);
    assert.deepEqual(linkArgs(link), ['SSY-LLR-001']);
    assert.match(link.tooltip ?? '', /采样时间戳新鲜度判定/);
    assert.match(link.tooltip ?? '', /已锚定/);
    const alertLinks = await provideLinks(documents.get('src/adm_alert.c')!);
    assert.equal(alertLinks.length, 4);
    const multi = alertLinks.filter((item) => item.range.start.line === 90);
    assert.deepEqual(multi.map((item) => linkArgs(item)[0]).sort(), ['SSY-LLR-005', 'SSY-LLR-011']);
    const alertLine = documents.get('src/adm_alert.c')!.lineAt(90).text;
    const link011 = multi.find((item) => linkArgs(item)[0] === 'SSY-LLR-011');
    assert.equal(alertLine.slice(link011!.range.start.character, link011!.range.end.character), 'SSY-LLR-011');
    const healthLinks = await provideLinks(documents.get('src/adm_health.c')!);
    const orphanLink = healthLinks.find((item) => item.range.start.line === 41);
    assert.ok(orphanLink);
    assert.deepEqual(linkArgs(orphanLink), ['SSY-LLR-099']);
    assert.match(orphanLink.tooltip ?? '', /孤立引用/);
    log(`links: adm_input=${inputLinks.length}, adm_alert=${alertLinks.length}, adm_health=${healthLinks.length}, sample=${link.target?.toString()}`);
  });

  await check('Hover shows title/status/summary for SSY-LLR-001 and orphan warning for SSY-LLR-099', async () => {
    const inputDoc = documents.get('src/adm_input.c')!;
    const line = inputDoc.lineAt(23).text;
    const hovers = await provideHovers(inputDoc, 23, line.indexOf('SSY-LLR-001') + 3);
    const allText = hoverTexts(hovers).join('\n---\n');
    log(`linked hover raw=${allText.slice(0, 420).replace(/\n/g, ' / ')}`);
    assert.ok(allText.includes('采样时间戳新鲜度判定'), 'hover must include requirement title');
    assert.ok(allText.includes('已锚定'), 'hover must include linked status');
    assert.ok(allText.includes('ADM 对每个采样执行'), 'hover must include summary');
    assert.ok(allText.includes('合成演示'), 'hover must mark demo data');
    const healthDoc = documents.get('src/adm_health.c')!;
    const healthLine = healthDoc.lineAt(41).text;
    const orphanText = hoverTexts(await provideHovers(healthDoc, 41, healthLine.indexOf('SSY-LLR-099') + 2)).join('\n');
    log(`orphan hover raw=${orphanText.slice(0, 360).replace(/\n/g, ' / ')}`);
    assert.ok(orphanText.includes('孤立引用'));
    assert.ok(orphanText.includes('未找到对应需求'));
    assert.ok(orphanText.includes('src/adm_health.c:42'));
  });

  await check('overview command renders all requirements, search, status filters, gaps and orphans', async () => {
    await vscode.commands.executeCommand('traceweave.showOverview');
    const html = api.getLastRenderedHtml();
    assert.ok(html.includes('id="tw-search"'));
    assert.ok(html.includes('data-action="filter" data-filter="gap"'));
    assert.ok(html.includes('data-action="filter" data-filter="orphan"'));
    assert.ok(html.includes('ADM 大气数据监控器（合成演示）'));
    for (const req of realModel.requirements) assert.ok(html.includes(req.id), `overview missing ${req.id}`);
    assert.ok(html.includes('SSY-LLR-099'));
    assert.equal((html.match(/data-action="open" data-kind="linked"/g) ?? []).length, 10);
    assert.equal((html.match(/data-action="open" data-kind="gap"/g) ?? []).length, 2);
    assert.equal((html.match(/data-action="open" data-kind="orphan"/g) ?? []).length, 1);
    assert.ok(html.includes('标注覆盖率 83.3% · 按需求条数计，≠ 验证通过率'));
    assert.ok(html.includes('class="progress" max="12" value="10"'));
    assert.equal(api.isPanelOpen(), true);
    assert.equal(api.getPanelTitle(), 'SSY TraceWeave · 需求总览');
    // tabGroups can lag behind panel.title in the extension-test host; the
    // authoritative beside WebviewPanel title is checked above. Log the tab when visible.
    await new Promise((resolve) => setTimeout(resolve, 250));
    const tab = vscode.window.tabGroups.all.flatMap((group) => group.tabs).find((item) => item.label.includes('SSY TraceWeave') || ((item.input as { viewType?: string } | undefined)?.viewType ?? '').includes('traceweave'));
    log(`overview tab diagnostic: ${tab ? `${tab.label} (${(tab.input as { viewType?: string }).viewType ?? 'unknown-view-type'})` : 'not enumerated by tabGroups in test host'}`);
    log(`overview rows rendered: linked=10 gap=2 orphan=1; html=${html.length} chars`);
  });

  await check('jump to location opens the real source file, selects/reveals anchor line and returns true', async () => {
    const jumped = await vscode.commands.executeCommand<boolean>('traceweave.revealLocation', 'loc-0013');
    assert.equal(jumped, true);
    const editor = await waitFor('active editor on adm_input.c', () => {
      const current = vscode.window.activeTextEditor;
      return current && current.document.uri.fsPath.endsWith('/src/adm_input.c') ? current : undefined;
    });
    assert.equal(editor.selection.active.line, 25);
    assert.equal(editor.selection.anchor.line, 25);
    assert.equal(editor.document.lineAt(25).text, 'bool adm_timestamp_is_fresh(uint32_t now_ms, uint32_t sample_ms)');
    assert.equal(editor.document.lineAt(25).text.slice(editor.selection.start.character, editor.selection.end.character), editor.document.lineAt(25).text);
    const missing = await vscode.commands.executeCommand<boolean>('traceweave.revealLocation', 'not-a-uid');
    assert.equal(missing, false);
    log(`jump success: active=${path.basename(editor.document.uri.fsPath)} line0=${editor.selection.active.line} (anchorLine 26)`);
  });

  await check('orphan reference jump uses loc-0010 anchorLine (src/adm_health.c:44)', async () => {
    const jumped = await vscode.commands.executeCommand<boolean>('traceweave.revealLocation', 'loc-0010');
    assert.equal(jumped, true);
    const editor = await waitFor('active editor on adm_health.c', () => {
      const current = vscode.window.activeTextEditor;
      return current && current.document.uri.fsPath.endsWith('/src/adm_health.c') ? current : undefined;
    });
    assert.equal(editor.selection.active.line, 43);
    assert.match(editor.document.lineAt(43).text, /adm_fault_count_clear/);
  });

  // Auto refresh: config change → error state → recovered; file watcher → changed model reload.
  const tempDir = mkdtempSync(path.join(os.tmpdir(), 'tw-shell-refresh-'));
  const missingPath = path.join(tempDir, 'does-not-exist.json');
  let badConfigApplied = false;
  try {
    await check('config change to missing model triggers clear error state + error panel; restoring reloads', async () => {
      config = vscode.workspace.getConfiguration('traceweave');
      await config.update('modelPath', missingPath, vscode.ConfigurationTarget.Global);
      badConfigApplied = true;
      const info = await waitFor('error state after config update', () => {
        const current = api.getState();
        return current.status === 'error' ? current : undefined;
      }, 10000);
      assert.equal(info.error?.code, 'missing');
      assert.match(info.error?.message ?? '', /找不到模型文件/);
      assert.ok((info.error?.message ?? '').includes(missingPath));
      assert.equal(api.getStatusBarText(), '$(warning) SSY Trace · 模型不可用');
      const html = api.getLastRenderedHtml();
      assert.ok(html.includes('模型暂时不可用'), 'open panel should rerender to error view');
      assert.ok(html.includes('data-action="reload"'));
      assert.ok(html.includes('traceweave.modelPath'));
      const lenses = await provideLenses(documents.get('src/adm_input.c')!);
      assert.equal(lenses.length, 0);
      log('missing-config error state verified; first line=' + (info.error?.message ?? '').slice(0, 110));
      await config.update('modelPath', undefined, vscode.ConfigurationTarget.Global);
      badConfigApplied = false;
      const ready = await waitFor('ready state after clearing modelPath', () => {
        const current = api.getState();
        return current.status === 'ready' && current.digest === REAL_DIGEST ? current : undefined;
      }, 10000);
      assert.equal(ready.demo, true);
      assert.equal(api.getStatusBarText(), '$(shield) SSY Trace · 10/12 已锚定 · 2 缺口 · 1 孤立引用');
      const restored = await waitFor('CodeLens provider resumes after reload', async () => {
        const lenses = await provideLenses(documents.get('src/adm_input.c')!);
        return lenses.length === 2 ? lenses : undefined;
      });
      assert.equal(restored.length, 2);
      // Re-open overview for the next check's error view observation.
      await vscode.commands.executeCommand('traceweave.showOverview');
    });

    const tempModel = path.join(tempDir, 'trace-model.json');
    const originalText = readFileSync(modelFile, 'utf8');
    await check('explicit traceweave.modelPath works and external model file watcher auto-reloads edits', async () => {
      writeFileSync(tempModel, originalText, 'utf8');
      config = vscode.workspace.getConfiguration('traceweave');
      await config.update('modelPath', tempModel, vscode.ConfigurationTarget.Global);
      badConfigApplied = true;
      const first = await waitFor('ready on explicit temp copy', () => {
        const current = api.getState();
        return current.status === 'ready' && path.normalize(current.modelPath ?? '') === tempModel ? current : undefined;
      }, 10000);
      assert.equal(first.digest, REAL_DIGEST);
      // Change model metadata only; all required structure stays canonical.
      const modified = JSON.parse(originalText) as { project: { name: string } };
      modified.project.name = 'ADM 刷新验证（修改副本）';
      writeFileSync(tempModel, JSON.stringify(modified, null, 1), 'utf8');
      const refreshed = await waitFor('watcher-driven reload after temp model edit', () => {
        const current = api.getState();
        return current.status === 'ready' && current.projectName === 'ADM 刷新验证（修改副本）' ? current : undefined;
      }, 12000);
      assert.notEqual(refreshed.digest, REAL_DIGEST);
      const html = api.getLastRenderedHtml();
      assert.ok(html.includes('ADM 刷新验证（修改副本）'), 'open overview should re-render from refreshed model');
      // Broken JSON in the watched file transitions to a clear error state.
      writeFileSync(tempModel, '{ "schemaVersion": "traceweave/v1", "requirements": [', 'utf8');
      const broken = await waitFor('watcher-driven invalid-json error state', () => {
        const current = api.getState();
        return current.status === 'error' && current.error?.code === 'invalid-json' ? current : undefined;
      }, 12000);
      assert.match(broken.error?.message ?? '', /无法解析 trace-model\.json/);
      assert.ok(api.getLastRenderedHtml().includes('模型暂时不可用'));
      log('file watcher refresh verified: edited metadata reloaded, broken JSON became invalid-json');
    });
  } finally {
    try {
      config = vscode.workspace.getConfiguration('traceweave');
      await config.update('modelPath', undefined, vscode.ConfigurationTarget.Global);
    } catch {
      // Best effort cleanup in temporary test profile.
    }
    try {
      rmSync(tempDir, { recursive: true, force: true });
    } catch {
      // Temporary directory cleanup is best-effort.
    }
    if (badConfigApplied) log('cleanup attempted');
  }

  await check('after all refresh tests the extension recovers the canonical demo model and lenses again', async () => {
    const state = await waitFor('ready canonical model after cleanup', () => {
      const current = api.getState();
      return current.status === 'ready' && current.digest === REAL_DIGEST ? current : undefined;
    }, 10000);
    assert.equal(state.demo, true);
    assert.equal(api.getStatusBarText(), '$(shield) SSY Trace · 10/12 已锚定 · 2 缺口 · 1 孤立引用');
    const lenses = await waitFor('2 lenses restored', async () => {
      const current = await provideLenses(documents.get('src/adm_input.c')!);
      return current.length === 2 ? current : undefined;
    });
    assert.equal(lenses.length, 2);
    await vscode.commands.executeCommand('traceweave.openRequirement', 'SSY-LLR-001');
    assert.ok(api.getLastRenderedHtml().includes('采样时间戳新鲜度判定'));
  });

  const failed = results.filter((item) => !item.ok);
  log(`RESULT ${results.length - failed.length}/${results.length} checks passed; failures=${failed.length}`);
  for (const failure of failed) log(`FAILED_CHECK ${failure.name}: ${(failure.error ?? '').slice(0, 1000)}`);
  if (failed.length > 0) {
    throw new Error(`${failed.length}/${results.length} integration checks failed: ${failed.map((item) => item.name).join('; ')}`);
  }
  log('ALL_INTEGRATION_CHECKS_PASSED');
}
