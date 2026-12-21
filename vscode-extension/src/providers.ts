import * as path from 'node:path';
import * as vscode from 'vscode';
import {
  OPEN_REQUIREMENT_COMMAND,
  buildCommandUri,
  buildHoverMarkdown,
  buildLinkTooltip,
  collectKnownIds,
  findModelIdTokens,
  getOrphanIds,
  lensLineFor,
} from './presentation';
import type { CodeLocation, TraceModel } from './types';

export interface ProviderContext {
  getModel(): TraceModel | null;
  /** Absolute path of a model-relative source file, if it can be resolved. */
  resolveSource(relativeFile: string): string | undefined;
  onDidChange: vscode.Event<void>;
}

function normalizeFsPath(fsPath: string): string {
  const resolved = path.resolve(fsPath);
  return process.platform === 'win32' ? resolved.toLowerCase() : resolved;
}

/** Model code locations whose source file is the given open document. */
export function locationsInDocument(
  model: TraceModel,
  document: vscode.TextDocument,
  resolveSource: (relativeFile: string) => string | undefined,
): CodeLocation[] {
  if (document.uri.scheme !== 'file') return [];
  const docPath = normalizeFsPath(document.uri.fsPath);
  return model.codeLocations.filter((loc) => {
    const resolved = resolveSource(loc.file);
    return resolved !== undefined && normalizeFsPath(resolved) === docPath;
  });
}

/** Model line numbers are 1-based; VS Code positions are 0-based. */
export function locationLensLine(loc: CodeLocation, document: vscode.TextDocument): number | null {
  return lensLineFor(loc.tagLine, document.lineCount);
}

/**
 * One clickable CodeLens per final-model codeLocations entry, positioned above
 * its tagLine. Multi-ID lines (e.g. two tags on one line) yield one lens per
 * location, never a single collapsed lens.
 */
export class TraceCodeLensProvider implements vscode.CodeLensProvider {
  public constructor(private readonly context: ProviderContext) {}

  public get onDidChangeCodeLenses(): vscode.Event<void> {
    return this.context.onDidChange;
  }

  public provideCodeLenses(document: vscode.TextDocument): vscode.CodeLens[] {
    const model = this.context.getModel();
    if (!model) return [];
    const lenses: vscode.CodeLens[] = [];
    for (const loc of locationsInDocument(model, document, (file) => this.context.resolveSource(file))) {
      const line = locationLensLine(loc, document);
      if (line === null) continue;
      const hasRequirement = model.requirements.some((req) => req.id === loc.requirementId);
      const isLinked = loc.status !== 'orphan' && hasRequirement;
      const title = isLinked
        ? `$(shield) ${loc.requirementId} · 查看低级需求`
        : `$(warning) ${loc.requirementId} · 未找到对应需求（孤立引用）`;
      const tooltip = isLinked
        ? `查看 ${loc.requirementId} 的需求卡片 · ${loc.symbol} · ${loc.file}:${loc.tagLine}`
        : `孤立引用 ${loc.requirementId}：需求快照中没有对应定义 · ${loc.file}:${loc.tagLine}`;
      const range = new vscode.Range(line, 0, line, document.lineAt(line).range.end.character);
      lenses.push(
        new vscode.CodeLens(range, {
          title,
          tooltip,
          command: OPEN_REQUIREMENT_COMMAND,
          arguments: [loc.requirementId],
        }),
      );
    }
    return lenses;
  }
}

/**
 * Every model-known SSY token on a model tagLine becomes a command link. The
 * actual characters are scanned from the open document, so multi-ID lines such
 * as `@satisfies SSY-LLR-005, SSY-LLR-011` produce two independently clickable
 * tokens. IDs are never hardcoded.
 */
export class TraceDocumentLinkProvider implements vscode.DocumentLinkProvider {
  public constructor(private readonly context: ProviderContext) {}

  public provideDocumentLinks(document: vscode.TextDocument): vscode.DocumentLink[] {
    const model = this.context.getModel();
    if (!model) return [];
    const locations = locationsInDocument(model, document, (file) => this.context.resolveSource(file));
    if (locations.length === 0) return [];
    const knownIds = collectKnownIds(model);
    const links: vscode.DocumentLink[] = [];
    const seen = new Set<string>();
    for (const loc of locations) {
      const line = lensLineFor(loc.tagLine, document.lineCount);
      if (line === null) continue;
      const lineText = document.lineAt(line).text;
      for (const span of findModelIdTokens(lineText, knownIds)) {
        const key = `${line}:${span.start}:${span.end}:${span.id}`;
        if (seen.has(key)) continue;
        seen.add(key);
        const range = new vscode.Range(line, span.start, line, span.end);
        const link = new vscode.DocumentLink(range, vscode.Uri.parse(buildCommandUri(span.id)));
        link.tooltip = buildLinkTooltip(model, span.id);
        links.push(link);
      }
    }
    return links;
  }
}

/** Compact hover on a known SSY token in a model tagLine. */
export class TraceHoverProvider implements vscode.HoverProvider {
  public constructor(private readonly context: ProviderContext) {}

  public provideHover(document: vscode.TextDocument, position: vscode.Position): vscode.Hover | null {
    const model = this.context.getModel();
    if (!model) return null;
    const locations = locationsInDocument(model, document, (file) => this.context.resolveSource(file));
    if (locations.length === 0) return null;
    const tagLines = new Set<number>();
    for (const loc of locations) {
      const line = lensLineFor(loc.tagLine, document.lineCount);
      if (line !== null) tagLines.add(line);
    }
    if (!tagLines.has(position.line)) return null;
    const lineText = document.lineAt(position.line).text;
    const span = findModelIdTokens(lineText, collectKnownIds(model)).find(
      (candidate) => position.character >= candidate.start && position.character <= candidate.end,
    );
    if (!span) return null;
    const markdown = new vscode.MarkdownString(buildHoverMarkdown(model, span.id));
    markdown.isTrusted = false;
    const range = new vscode.Range(position.line, span.start, position.line, span.end);
    return new vscode.Hover(markdown, range);
  }
}

export { getOrphanIds };
