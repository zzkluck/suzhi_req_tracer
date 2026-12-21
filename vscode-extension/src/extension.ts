import { existsSync, statSync } from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import * as vscode from 'vscode';
import { TraceWeavePanel, type PanelHost } from './panel';
import {
  getSourceBaseDirs,
  getStats,
  loadModelFile,
  resolveConfiguredPath,
  resolveSourceFileFromBases,
} from './model';
import { getOrphanIds, getRequirementViews, jumpLineFor, lensLineFor } from './presentation';
import { TraceCodeLensProvider, TraceDocumentLinkProvider, TraceHoverProvider, type ProviderContext } from './providers';
import type { PublicState, ShellState, TraceModel } from './types';
import type { PanelView } from './render';

export const EXTENSION_ID = 'traceweave-local.ssy-traceweave-shell';

export interface TraceWeaveApi {
  /** Read-only snapshot for diagnostics/tests. */
  getState(): PublicState;
  /** Exact HTML last assigned to the actual WebviewPanel ('' before first open). */
  getLastRenderedHtml(): string;
  lastRenderedHtml?: string;
  /** Actual status bar text, exposed for extension-host verification. */
  getStatusBarText(): string;
  /** Diagnostics describing the actual beside WebviewPanel. */
  isPanelOpen(): boolean;
  getPanelTitle(): string | undefined;
}

class TraceWeaveController implements vscode.Disposable, ProviderContext, PanelHost {
  private state: ShellState = { status: 'loading' };
  private sourceBases: string[] = [];
  private reloadGeneration = 0;
  private disposed = false;
  private readonly onDidChangeEmitter = new vscode.EventEmitter<void>();
  public readonly onDidChange: vscode.Event<void> = this.onDidChangeEmitter.event;

  private readonly statusBar: vscode.StatusBarItem;
  private readonly panel: TraceWeavePanel;
  private readonly disposables: vscode.Disposable[] = [];
  private watchers: vscode.FileSystemWatcher[] = [];
  private debounceTimer: NodeJS.Timeout | undefined;
  private highlightTimer: NodeJS.Timeout | undefined;
  private activeDecoration: vscode.TextEditorDecorationType | undefined;
  private lastNoticeKey: string | undefined;

  public constructor(private readonly extensionContext: vscode.ExtensionContext) {
    this.statusBar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
    this.statusBar.name = 'SSY TraceWeave';
    this.statusBar.command = 'traceweave.showOverview';
    this.statusBar.show();
    this.panel = new TraceWeavePanel(this);
    this.updateStatusBar();

    this.disposables.push(
      vscode.workspace.onDidChangeConfiguration((event) => {
        if (event.affectsConfiguration('traceweave')) this.scheduleReload();
      }),
      vscode.workspace.onDidChangeWorkspaceFolders(() => this.scheduleReload()),
    );
  }

  public async initialize(): Promise<void> {
    await this.reloadModel();
  }

  public getModel(): TraceModel | null {
    return this.state.status === 'ready' ? this.state.model : null;
  }

  public getShellState(): ShellState {
    return this.state;
  }

  public getPublicState(): PublicState {
    if (this.state.status === 'ready') {
      return {
        status: 'ready',
        modelPath: this.state.filePath,
        digest: this.state.digest,
        bytes: this.state.bytes,
        schemaVersion: this.state.model.schemaVersion,
        demo: this.state.model.demo === true,
        projectName: this.state.model.project.name,
        stats: getStats(this.state.model),
      };
    }
    if (this.state.status === 'error') {
      return { status: 'error', error: this.state.error, attemptedPath: this.state.attemptedPath };
    }
    return { status: 'loading' };
  }

  public getPanel(): TraceWeavePanel {
    return this.panel;
  }

  public getStatusBarText(): string {
    return this.statusBar.text;
  }

  public isPanelOpen(): boolean {
    return this.panel.currentPanel !== undefined;
  }

  public getPanelTitle(): string | undefined {
    return this.panel.currentPanel?.title;
  }

  public resolveSource(relativeFile: string): string | undefined {
    return resolveSourceFileFromBases(relativeFile, this.sourceBases);
  }

  public scheduleReload(delayMs = 180): void {
    if (this.disposed) return;
    if (this.debounceTimer) clearTimeout(this.debounceTimer);
    this.debounceTimer = setTimeout(() => {
      this.debounceTimer = undefined;
      void this.reloadModel().catch((error: unknown) => {
        console.error('[SSY TraceWeave] model reload failed', error);
      });
    }, delayMs);
  }

  /**
   * Resolve the configured/discovered model and replace the shell state.
   * Generation tokens make concurrent reloads last-write-wins only, so stale
   * results never overwrite a newer config or file change.
   */
  public async reloadModel(): Promise<void> {
    if (this.disposed) return;
    const generation = ++this.reloadGeneration;
    const folders = (vscode.workspace.workspaceFolders ?? [])
      .filter((folder) => folder.uri.scheme === 'file')
      .map((folder) => folder.uri.fsPath);
    const resource = vscode.workspace.workspaceFolders?.[0]?.uri;
    const configuration = vscode.workspace.getConfiguration('traceweave', resource);
    const configuredPath = String(configuration.get<string>('modelPath') ?? '').trim();
    const sourceRoot = String(configuration.get<string>('sourceRoot') ?? '').trim();
    const homeDir = os.homedir();

    let modelPath: string | undefined;
    if (configuredPath) {
      modelPath = resolveConfiguredPath(configuredPath, folders, homeDir);
    } else {
      for (const folder of folders) {
        const candidate = path.join(folder, '.traceweave', 'trace-model.json');
        try {
          if (statSync(candidate).isFile()) {
            modelPath = candidate;
            break;
          }
        } catch {
          // Try the next workspace folder.
        }
      }
      if (!modelPath) {
        try {
          const found = await vscode.workspace.findFiles('**/.traceweave/trace-model.json', '**/{node_modules,.git}/**', 20);
          if (found[0]) modelPath = found[0].fsPath;
        } catch {
          // No workspace or discovery unavailable: handled as missing below.
        }
      }
    }
    if (this.disposed || generation !== this.reloadGeneration) return;

    const result = loadModelFile(modelPath);
    if (this.disposed || generation !== this.reloadGeneration) return;

    if (result.ok) {
      this.sourceBases = getSourceBaseDirs(result.filePath, sourceRoot, folders, homeDir);
      this.state = { status: 'ready', ...result };
      this.lastNoticeKey = undefined;
    } else {
      this.sourceBases = [];
      this.state = { status: 'error', error: result.error, attemptedPath: modelPath };
    }
    this.updateWatchers(modelPath);
    this.updateStatusBar();
    this.onDidChangeEmitter.fire();
    this.panel.refresh();
    if (!result.ok) this.notifyModelError(result.error);
  }

  private updateWatchers(modelPath: string | undefined): void {
    for (const watcher of this.watchers) watcher.dispose();
    this.watchers = [];
    const add = (base: vscode.Uri, pattern: string): void => {
      try {
        const watcher = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(base, pattern));
        const fire = (): void => this.scheduleReload();
        watcher.onDidChange(fire);
        watcher.onDidCreate(fire);
        watcher.onDidDelete(fire);
        this.watchers.push(watcher);
      } catch {
        // Watchers are a best-effort refresh mechanism; manual reload still works.
      }
    };
    if (modelPath) add(vscode.Uri.file(path.dirname(modelPath)), path.basename(modelPath));
    for (const folder of vscode.workspace.workspaceFolders ?? []) {
      if (folder.uri.scheme === 'file') add(folder.uri, '**/.traceweave/trace-model.json');
    }
  }

  private updateStatusBar(): void {
    if (this.state.status === 'ready') {
      const stats = getStats(this.state.model);
      this.statusBar.text = `$(shield) SSY Trace · ${stats.covered}/${stats.requirements} 已锚定 · ${stats.gaps} 缺口 · ${stats.orphanReferences} 孤立引用`;
      this.statusBar.backgroundColor = undefined;
      this.statusBar.color = undefined;
      this.statusBar.tooltip = [
        'SSY TraceWeave · 只读需求查看器（点击打开总览）',
        this.state.model.project.name ?? '',
        this.state.model.demo === true ? '合成演示数据，仅用于工具验证，不构成适航或认证证据' : '',
        `已锚定 ${stats.covered}/${stats.requirements} · 标注缺口 ${stats.gaps} · 孤立引用 ${stats.orphanReferences}`,
        '标注覆盖 ≠ 验证通过',
        `模型：${this.state.filePath}`,
      ].filter(Boolean).join('\n');
      this.statusBar.accessibilityInformation = {
        label: `SSY TraceWeave：${stats.covered}/${stats.requirements} 已锚定，${stats.gaps} 个缺口，${stats.orphanReferences} 个孤立引用。点击打开需求总览。`,
      };
    } else if (this.state.status === 'error') {
      this.statusBar.text = '$(warning) SSY Trace · 模型不可用';
      this.statusBar.backgroundColor = new vscode.ThemeColor('statusBarItem.warningBackground');
      this.statusBar.color = undefined;
      this.statusBar.tooltip = `SSY TraceWeave：${this.state.error.message}\n点击打开总览查看诊断与修复方式。`;
      this.statusBar.accessibilityInformation = { label: 'SSY TraceWeave：模型不可用。点击查看诊断。' };
    } else {
      this.statusBar.text = '$(sync~spin) SSY Trace · 加载模型中…';
      this.statusBar.backgroundColor = undefined;
      this.statusBar.color = undefined;
      this.statusBar.tooltip = 'SSY TraceWeave 正在读取 trace-model.json';
    }
  }

  private notifyModelError(error: { code: string; message: string; path?: string; detail?: string }): void {
    const key = `${error.code}:${error.path ?? ''}:${error.detail ?? ''}:${error.message}`;
    if (this.lastNoticeKey === key) return;
    this.lastNoticeKey = key;
    const actions = ['设置模型路径', '重新加载'];
    const show = error.code === 'missing' || error.code === 'unreadable'
      ? vscode.window.showWarningMessage(`SSY TraceWeave：${error.message}`, ...actions)
      : vscode.window.showErrorMessage(`SSY TraceWeave：${error.message}`, ...actions);
    void show.then((choice) => {
      if (choice === '设置模型路径') void this.openModelPathSettings();
      if (choice === '重新加载') void this.reloadModel();
    });
  }

  public async openModelPathSettings(): Promise<void> {
    await vscode.commands.executeCommand('workbench.action.openSettings', 'traceweave.modelPath');
  }

  public async openRequirement(idOrArg?: unknown): Promise<void> {
    let id: string | undefined;
    if (typeof idOrArg === 'string' && idOrArg.trim()) id = idOrArg.trim();
    else if (typeof idOrArg === 'object' && idOrArg !== null) {
      const candidate = (idOrArg as { id?: unknown }).id;
      if (typeof candidate === 'string' && candidate.trim()) id = candidate.trim();
    }
    if (!id) {
      const model = this.getModel();
      if (!model) {
        await this.panel.show({ kind: 'overview' });
        return;
      }
      type Item = vscode.QuickPickItem & { id: string };
      const items: Item[] = [
        ...getRequirementViews(model).map((view): Item => ({
          id: view.requirement.id,
          label: view.requirement.id,
          description: view.state === 'linked' ? '已锚定' : '标注缺口',
          detail: view.requirement.title,
        })),
        ...getOrphanIds(model).map((orphanId): Item => ({
          id: orphanId,
          label: orphanId,
          description: '孤立引用',
          detail: '未找到对应需求',
        })),
      ];
      const picked = await vscode.window.showQuickPick(items, {
        placeHolder: '选择一条需求查看卡片（可按 ID、标题搜索）',
        matchOnDescription: true,
        matchOnDetail: true,
      });
      if (!picked) return;
      id = picked.id;
    }
    await this.panel.show({ kind: 'requirement', id });
  }

  public async showOverview(): Promise<void> {
    await this.panel.show({ kind: 'overview' });
  }

  public async openDemoWorkspace(): Promise<void> {
    const demoDir = path.join(this.extensionContext.extensionPath, 'demo-workspace');
    if (!existsSync(path.join(demoDir, '.traceweave', 'trace-model.json'))) {
      void vscode.window.showWarningMessage('SSY TraceWeave：当前安装中未找到合成演示工作区。请克隆仓库并打开 vscode-extension/demo-workspace，或设置 traceweave.modelPath。');
      return;
    }
    await vscode.commands.executeCommand('vscode.openFolder', vscode.Uri.file(demoDir), { forceNewWindow: true });
  }

  /**
   * Open the resolved source file, reveal and select the declaration line, and
   * apply a temporary whole-line highlight covering tag + declaration.
   */
  public async revealLocation(uid: string): Promise<boolean> {
    const model = this.getModel();
    if (!model) {
      void vscode.window.showWarningMessage('SSY TraceWeave：模型尚不可用，无法跳转到代码位置。');
      return false;
    }
    const loc = model.codeLocations.find((candidate) => candidate.uid === uid);
    if (!loc) {
      void vscode.window.showWarningMessage(`SSY TraceWeave：模型中找不到代码位置 ${uid}。`);
      return false;
    }
    const absolute = this.resolveSource(loc.file);
    if (!absolute) {
      void vscode.window.showWarningMessage(`SSY TraceWeave：无法打开 ${loc.file}。在本地源码中未找到该文件，请检查 traceweave.sourceRoot 或工作区。`);
      return false;
    }
    try {
      const document = await vscode.workspace.openTextDocument(vscode.Uri.file(absolute));
      const line = jumpLineFor(loc, document.lineCount);
      const lineRange = new vscode.Range(line, 0, line, document.lineAt(line).range.end.character);
      const editor = await vscode.window.showTextDocument(document, {
        viewColumn: vscode.ViewColumn.One,
        preview: true,
        preserveFocus: false,
      });
      editor.selection = new vscode.Selection(line, 0, line, document.lineAt(line).range.end.character);
      editor.revealRange(lineRange, vscode.TextEditorRevealType.InCenterIfOutsideViewport);
      this.applyTemporaryHighlight(editor, document, loc.tagLine, loc.anchorLine);
      return true;
    } catch (error) {
      const detail = error instanceof Error ? error.message : String(error);
      void vscode.window.showErrorMessage(`SSY TraceWeave：无法跳转到 ${loc.file}:${loc.anchorLine}（${detail}）。`);
      return false;
    }
  }

  private applyTemporaryHighlight(
    editor: vscode.TextEditor,
    document: vscode.TextDocument,
    tagLineOneBased: number,
    anchorLineOneBased: number,
  ): void {
    if (this.highlightTimer) clearTimeout(this.highlightTimer);
    if (this.activeDecoration) {
      this.activeDecoration.dispose();
      this.activeDecoration = undefined;
    }
    const tagLine = lensLineFor(tagLineOneBased, document.lineCount);
    const anchorLine = lensLineFor(anchorLineOneBased, document.lineCount);
    const start = Math.min(tagLine ?? anchorLine ?? 0, anchorLine ?? tagLine ?? 0);
    const end = Math.max(tagLine ?? anchorLine ?? 0, anchorLine ?? tagLine ?? 0);
    const decoration = vscode.window.createTextEditorDecorationType({
      isWholeLine: true,
      backgroundColor: new vscode.ThemeColor('editor.findMatchHighlightBackground'),
      border: '1px solid',
      borderColor: new vscode.ThemeColor('editor.findMatchBorder'),
      borderRadius: '3px',
      overviewRulerColor: new vscode.ThemeColor('editorOverviewRuler.findMatchForeground'),
      overviewRulerLane: vscode.OverviewRulerLane.Center,
    });
    this.activeDecoration = decoration;
    editor.setDecorations(decoration, [
      new vscode.Range(start, 0, end, document.lineAt(end).range.end.character),
    ]);
    this.highlightTimer = setTimeout(() => {
      this.highlightTimer = undefined;
      try {
        editor.setDecorations(decoration, []);
      } catch {
        // Editor may already have been closed.
      }
      decoration.dispose();
      if (this.activeDecoration === decoration) this.activeDecoration = undefined;
    }, 1800);
  }

  public dispose(): void {
    this.disposed = true;
    this.reloadGeneration += 1;
    if (this.debounceTimer) clearTimeout(this.debounceTimer);
    if (this.highlightTimer) clearTimeout(this.highlightTimer);
    this.debounceTimer = undefined;
    this.highlightTimer = undefined;
    this.activeDecoration?.dispose();
    this.activeDecoration = undefined;
    for (const watcher of this.watchers) watcher.dispose();
    this.watchers = [];
    for (const subscription of this.disposables) subscription.dispose();
    this.disposables.length = 0;
    this.onDidChangeEmitter.dispose();
    this.panel.dispose();
    this.statusBar.dispose();
  }
}

export async function activate(context: vscode.ExtensionContext): Promise<TraceWeaveApi> {
  const controller = new TraceWeaveController(context);
  context.subscriptions.push(controller);

  const selector: vscode.DocumentSelector = [{ scheme: 'file' }];
  const codeLensProvider = new TraceCodeLensProvider(controller);
  const documentLinkProvider = new TraceDocumentLinkProvider(controller);
  const hoverProvider = new TraceHoverProvider(controller);
  context.subscriptions.push(
    vscode.languages.registerCodeLensProvider(selector, codeLensProvider),
    vscode.languages.registerDocumentLinkProvider(selector, documentLinkProvider),
    vscode.languages.registerHoverProvider(selector, hoverProvider),
    vscode.commands.registerCommand('traceweave.openRequirement', (arg?: unknown) => controller.openRequirement(arg)),
    vscode.commands.registerCommand('traceweave.showOverview', () => controller.showOverview()),
    vscode.commands.registerCommand('traceweave.reloadModel', () => controller.reloadModel()),
    vscode.commands.registerCommand('traceweave.openDemoWorkspace', () => controller.openDemoWorkspace()),
    // Internal command used by webview buttons/tests; not shown in the palette.
    vscode.commands.registerCommand('traceweave.revealLocation', (uid?: unknown) =>
      typeof uid === 'string' ? controller.revealLocation(uid) : Promise.resolve(false),
    ),
  );

  await controller.initialize();
  return {
    getState: () => controller.getPublicState(),
    getLastRenderedHtml: () => controller.getPanel().lastRenderedHtml,
    getStatusBarText: () => controller.getStatusBarText(),
    isPanelOpen: () => controller.isPanelOpen(),
    getPanelTitle: () => controller.getPanelTitle(),
    get lastRenderedHtml(): string {
      return controller.getPanel().lastRenderedHtml;
    },
  };
}

export function deactivate(): void {
  // VS Code disposes subscriptions (including the controller) registered in activate().
}
