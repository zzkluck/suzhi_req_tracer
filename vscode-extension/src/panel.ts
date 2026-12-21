import * as vscode from 'vscode';
import { renderCardHtml, renderErrorHtml, renderLoadingHtml, renderOverviewHtml } from './render';
import type { RenderOptions, PanelView } from './render';
import type { ShellState } from './types';

export interface PanelHost {
  getShellState(): ShellState;
  revealLocation(uid: string): Promise<boolean>;
  reloadModel(): Promise<void>;
  openModelPathSettings(): Promise<void>;
}

function themeClass(): string {
  switch (vscode.window.activeColorTheme.kind) {
    case vscode.ColorThemeKind.Dark:
      return 'vscode-dark';
    case vscode.ColorThemeKind.HighContrast:
      return 'vscode-high-contrast';
    case vscode.ColorThemeKind.HighContrastLight:
      return 'vscode-high-contrast-light';
    default:
      return 'vscode-light';
  }
}

function renderOptions(state: ShellState): RenderOptions {
  const options: RenderOptions = { themeClass: themeClass() };
  if (state.status === 'ready') {
    options.digest = state.digest;
    options.modelPath = state.filePath;
  }
  return options;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/**
 * Single reusable beside-panel for requirement cards, orphan cards and the
 * overview. All dynamic content goes through the pure, escaped renderers.
 */
export class TraceWeavePanel implements vscode.Disposable {
  private panel: vscode.WebviewPanel | undefined;
  private panelSubscriptions: vscode.Disposable[] = [];
  private currentView: PanelView = { kind: 'overview' };
  private html = '';
  private readonly themeSubscription: vscode.Disposable;
  private disposed = false;

  public constructor(private readonly host: PanelHost) {
    this.themeSubscription = vscode.window.onDidChangeActiveColorTheme(() => this.rerender());
  }

  /** The exact HTML most recently assigned to the actual webview. */
  public get lastRenderedHtml(): string {
    return this.html;
  }

  public get currentPanel(): vscode.WebviewPanel | undefined {
    return this.panel;
  }

  public get view(): PanelView {
    return this.currentView;
  }

  private ensurePanel(): vscode.WebviewPanel {
    if (this.panel) return this.panel;
    const panel = vscode.window.createWebviewPanel(
      'traceweave.panel',
      'SSY TraceWeave',
      { viewColumn: vscode.ViewColumn.Beside, preserveFocus: false },
      {
        enableScripts: true,
        enableCommandUris: false,
        localResourceRoots: [],
        retainContextWhenHidden: false,
      },
    );
    this.panel = panel;
    this.panelSubscriptions = [
      panel.onDidDispose(() => {
        if (this.panel === panel) {
          this.panel = undefined;
          this.panelSubscriptions = [];
        }
      }),
      panel.webview.onDidReceiveMessage((message: unknown) => {
        void this.handleMessage(message);
      }),
    ];
    return panel;
  }

  /** Open/reveal the panel and immediately render the requested view. */
  public async show(view: PanelView): Promise<void> {
    if (this.disposed) return;
    this.currentView = view.kind === 'overview' ? { kind: 'overview' } : { kind: 'requirement', id: view.id };
    const panel = this.ensurePanel();
    panel.reveal(undefined, false);
    this.rerender();
  }

  /** Re-render the current view after a model reload or theme change. */
  public refresh(): void {
    this.rerender();
  }

  private rerender(): void {
    if (!this.panel || this.disposed) return;
    const state = this.host.getShellState();
    const options = renderOptions(state);
    let html: string;
    let title = 'SSY TraceWeave';
    if (state.status === 'loading') {
      html = renderLoadingHtml(options);
      title = 'SSY TraceWeave · 加载模型';
    } else if (state.status === 'error') {
      html = renderErrorHtml(state.error, options);
      title = 'SSY TraceWeave · 模型不可用';
    } else if (this.currentView.kind === 'overview') {
      html = renderOverviewHtml(state.model, options);
      title = 'SSY TraceWeave · 需求总览';
    } else {
      html = renderCardHtml(state.model, this.currentView.id, options);
      // Panel titles are plain text; strip markup characters from unknown IDs.
      title = `SSY TraceWeave · ${this.currentView.id.replace(/[<>&"]/g, '').slice(0, 80) || '未知标识'}`;
    }
    this.html = html;
    this.panel.title = title;
    this.panel.webview.html = html;
  }

  private async handleMessage(raw: unknown): Promise<void> {
    if (!isRecord(raw) || typeof raw.type !== 'string') return;
    try {
      switch (raw.type) {
        case 'open':
          if (typeof raw.id === 'string' && raw.id.length > 0 && raw.id.length <= 512) {
            await this.show({ kind: 'requirement', id: raw.id });
          }
          break;
        case 'overview':
          await this.show({ kind: 'overview' });
          break;
        case 'reveal':
          if (typeof raw.uid === 'string' && raw.uid.length <= 512) {
            await this.host.revealLocation(raw.uid);
          }
          break;
        case 'reload':
          await this.host.reloadModel();
          break;
        case 'openSettings':
          await this.host.openModelPathSettings();
          break;
        default:
          break;
      }
    } catch (error) {
      const detail = error instanceof Error ? error.message : String(error);
      void vscode.window.showErrorMessage(`SSY TraceWeave：面板操作失败（${detail}）。`);
    }
  }

  public dispose(): void {
    this.disposed = true;
    this.themeSubscription.dispose();
    for (const subscription of this.panelSubscriptions) subscription.dispose();
    this.panelSubscriptions = [];
    if (this.panel) {
      this.panel.dispose();
      this.panel = undefined;
    }
  }
}
