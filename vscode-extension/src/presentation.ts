import type { CodeLocation, ModelIssue, Requirement, TraceModel } from './types';

export const OPEN_REQUIREMENT_COMMAND = 'traceweave.openRequirement';

export type RelationState = 'linked' | 'gap';
export type CardKind = 'linked' | 'gap' | 'orphan' | 'unknown';

export interface RequirementView {
  requirement: Requirement;
  /** Locations that belong to this defined requirement (never orphans). */
  locations: CodeLocation[];
  state: RelationState;
}

export interface OrphanReference {
  requirementId: string;
  file: string;
  line: number;
  symbol?: string;
  evidence?: string;
  uid?: string;
  /** Present when the engine emitted a full codeLocations entry. */
  location?: CodeLocation;
}

export const RELATION_LABELS: Record<CardKind, string> = {
  linked: '已锚定',
  gap: '标注缺口',
  orphan: '孤立引用',
  unknown: '未知标识',
};

function isDefinedLocation(loc: CodeLocation, requirementIds: ReadonlySet<string>): boolean {
  return loc.status !== 'orphan' && requirementIds.has(loc.requirementId);
}

/** All requirements with their model-derived coverage relation. */
export function getRequirementViews(model: TraceModel): RequirementView[] {
  const requirementIds = new Set(model.requirements.map((req) => req.id));
  const byRequirement = new Map<string, CodeLocation[]>();
  for (const loc of model.codeLocations) {
    if (!isDefinedLocation(loc, requirementIds)) continue;
    const list = byRequirement.get(loc.requirementId);
    if (list) list.push(loc);
    else byRequirement.set(loc.requirementId, [loc]);
  }
  return model.requirements.map((requirement) => {
    const locations = byRequirement.get(requirement.id) ?? [];
    return {
      requirement,
      locations,
      state: locations.length > 0 ? 'linked' : 'gap',
    };
  });
}

export function getRequirementView(model: TraceModel, id: string): RequirementView | undefined {
  return getRequirementViews(model).find((view) => view.requirement.id === id);
}

/** Requirement identifiers that are referenced by code but not defined. */
export function getOrphanIds(model: TraceModel): string[] {
  const requirementIds = new Set(model.requirements.map((req) => req.id));
  const ids: string[] = [];
  const seen = new Set<string>();
  const add = (id: string): void => {
    if (!id || seen.has(id) || requirementIds.has(id)) return;
    seen.add(id);
    ids.push(id);
  };
  for (const loc of model.codeLocations) {
    if (loc.status === 'orphan' || !requirementIds.has(loc.requirementId)) add(loc.requirementId);
  }
  for (const orphan of model.orphans) add(orphan.requirementId);
  return ids;
}

/** All code references to an orphan, preserving model order and deduplicating. */
export function getOrphanReferences(model: TraceModel, id: string): OrphanReference[] {
  if (new Set(model.requirements.map((req) => req.id)).has(id)) return [];
  const refs: OrphanReference[] = [];
  const seenUid = new Set<string>();
  const seenRef = new Set<string>();
  const refKey = (file: string, line: number, symbol?: string): string => `${file}:${line}:${symbol ?? ''}`;
  for (const loc of model.codeLocations) {
    if (loc.requirementId !== id) continue;
    if (loc.status !== 'orphan' && seenUid.has(loc.uid)) continue;
    refs.push({
      requirementId: id,
      file: loc.file,
      line: loc.tagLine,
      symbol: loc.symbol,
      evidence: loc.evidence,
      uid: loc.uid,
      location: loc,
    });
    seenUid.add(loc.uid);
    seenRef.add(refKey(loc.file, loc.tagLine, loc.symbol));
  }
  for (const orphan of model.orphans) {
    if (orphan.requirementId !== id) continue;
    if (orphan.uid && seenUid.has(orphan.uid)) continue;
    const key = refKey(orphan.file, orphan.line, orphan.symbol);
    if (seenRef.has(key)) continue;
    refs.push({
      requirementId: id,
      file: orphan.file,
      line: orphan.line,
      symbol: orphan.symbol,
      evidence: orphan.evidence,
      uid: orphan.uid,
    });
    seenUid.add(orphan.uid ?? '');
    seenRef.add(key);
  }
  return refs;
}

export function getIssuesFor(model: TraceModel, id: string): ModelIssue[] {
  return model.issues.filter((issue) => issue.requirementId === id);
}

/** Relationship kind used to choose card title, badges and lens styling. */
export function classifyCard(model: TraceModel, id: string): CardKind {
  const requirement = model.requirements.find((req) => req.id === id);
  if (requirement) {
    const view = getRequirementView(model, id);
    return view && view.state === 'linked' ? 'linked' : 'gap';
  }
  return getOrphanIds(model).includes(id) ? 'orphan' : 'unknown';
}

/** Collapse whitespace and truncate by code points, for previews/hover/search. */
export function plainSummary(text: string, maxLength = 150): string {
  const normalized = String(text ?? '').replace(/\s+/g, ' ').trim();
  const chars = Array.from(normalized);
  if (chars.length <= maxLength) return normalized;
  return `${chars.slice(0, Math.max(0, maxLength)).join('')}…`;
}

export function normalizeSearchText(text: string): string {
  return String(text ?? '').replace(/\s+/g, ' ').trim().toLowerCase();
}

export function shortDigest(digest: string, length = 12): string {
  return digest.slice(0, length);
}

/** 1-based model line → 0-based editor line, clamped defensively. */
export function toZeroBasedLine(oneBasedLine: number): number {
  if (!Number.isFinite(oneBasedLine)) return 0;
  return Math.max(0, Math.trunc(oneBasedLine) - 1);
}

/** A 0-based editor line for a CodeLens, or null when it is out of range. */
export function lensLineFor(oneBasedLine: number, lineCount: number): number | null {
  if (!Number.isInteger(oneBasedLine) || oneBasedLine < 1 || oneBasedLine > lineCount) return null;
  return oneBasedLine - 1;
}

/** Target line for "jump to code": the reviewed function declaration anchor. */
export function jumpLineFor(location: CodeLocation, lineCount: number): number {
  const anchor = lensLineFor(location.anchorLine, lineCount);
  if (anchor !== null) return anchor;
  return Math.min(Math.max(0, lineCount - 1), toZeroBasedLine(location.anchorLine));
}

/**
 * Every literal identifier the model knows about: requirement IDs, orphaned
 * references and raw tag values. Sorted longest-first for regex alternation.
 */
export function collectKnownIds(model: TraceModel): string[] {
  const ids = new Set<string>();
  const add = (value: string | undefined): void => {
    if (!value) return;
    const trimmed = value.trim();
    if (trimmed) ids.add(trimmed);
  };
  for (const req of model.requirements) add(req.id);
  for (const orphan of model.orphans) add(orphan.requirementId);
  for (const loc of model.codeLocations) {
    add(loc.requirementId);
    add(loc.rawValue);
    for (const piece of loc.rawValue.split(/[\s,;]+/)) add(piece);
  }
  return [...ids].sort((a, b) => b.length - a.length || a.localeCompare(b));
}

export interface TokenSpan {
  id: string;
  start: number;
  end: number;
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/**
 * Locate every model-known identifier in one line of source text. Boundaries
 * prevent SSY-LLR-001 from matching inside a longer identifier.
 */
export function findModelIdTokens(lineText: string, knownIds: string[]): TokenSpan[] {
  const ids = knownIds.filter((id) => id.length > 0).sort((a, b) => b.length - a.length || a.localeCompare(b));
  if (ids.length === 0 || lineText.length === 0) return [];
  const pattern = new RegExp(`(^|[^A-Za-z0-9_-])(${ids.map(escapeRegExp).join('|')})(?![A-Za-z0-9_-])`, 'g');
  const spans: TokenSpan[] = [];
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(lineText)) !== null) {
    const prefix = match[1] ?? '';
    const id = match[2] ?? '';
    if (!id) continue;
    const start = match.index + prefix.length;
    spans.push({ id, start, end: start + id.length });
  }
  return spans;
}

/** Native VS Code command URI used as the DocumentLink target. */
export function buildCommandUri(id: string): string {
  return `command:${OPEN_REQUIREMENT_COMMAND}?${encodeURIComponent(JSON.stringify([id]))}`;
}

export function buildLinkTooltip(model: TraceModel, id: string): string {
  const req = model.requirements.find((item) => item.id === id);
  if (req) {
    const view = getRequirementView(model, id);
    return view?.state === 'linked'
      ? `查看 ${id} · ${req.title}（已锚定）`
      : `查看 ${id} · ${req.title}（标注缺口：未找到代码锚点）`;
  }
  if (getOrphanIds(model).includes(id)) return `孤立引用 ${id}：未找到对应需求，点击查看引用位置`;
  return `查看 ${id}`;
}

/** Escape dynamic text for a MarkdownString used by HoverProvider. */
export function escapeMarkdown(text: string): string {
  return String(text ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/[\\`*_{}[\]()#+\-.!|~]/g, '\\$&');
}

/**
 * Compact hover content. Dynamic model text is escaped and the string is never
 * trusted HTML; full text lives in the webview card.
 */
export function buildHoverMarkdown(model: TraceModel, id: string): string {
  const req = model.requirements.find((item) => item.id === id);
  if (req) {
    const view = getRequirementView(model, id);
    const state =
      view?.state === 'linked'
        ? '已锚定（找到代码锚点）'
        : '标注缺口（需求存在，但未找到代码锚点）';
    const sourceStatus = req.source?.status ? ` · 来源快照状态：${escapeMarkdown(req.source.status)}` : '';
    const demo = model.demo === true ? ' · 合成演示' : '';
    return [
      `**${escapeMarkdown(req.id)} · ${escapeMarkdown(req.title)}**`,
      '',
      `状态：**${state}**${sourceStatus}${demo}`,
      '',
      escapeMarkdown(plainSummary(req.text, 140)),
    ].join('\n');
  }
  const refs = getOrphanReferences(model, id);
  if (refs.length > 0) {
    const lines = [
      `**孤立引用 · ${escapeMarkdown(id)}**`,
      '',
      '未找到对应需求：需求快照中未定义这个 ID。',
      '',
    ];
    for (const ref of refs.slice(0, 3)) {
      const symbol = ref.symbol ? ` · 符号 \`${String(ref.symbol).replace(/`/g, "'")}\`` : '';
      lines.push(`引用位置：\`${ref.file.replace(/`/g, "'")}:${ref.line}\`${symbol}`);
    }
    if (refs.length > 3) lines.push('', `另有 ${refs.length - 3} 处引用，点击卡片查看全部。`);
    return lines.join('\n');
  }
  return `**${escapeMarkdown(id)}**`;
}
