import type { LineageLevel } from './hierarchy';

/**
 * Normalized, read-only index for the search-first trace view. It accepts the
 * frozen R4 extended model (24 demo rows) or an injected large synthetic
 * fixture with the same requirement/link/code-block shape. Nothing is rendered
 * for the whole index: maps exist for O(1) lookups, DOM only gets one page.
 */
export interface FocusSource {
  kind?: string;
  module?: string;
  moduleVersion?: string;
  absoluteNumber?: string;
  objectId?: string;
  status?: string;
  modified?: string;
  file?: string;
  row?: number;
}

export interface FocusRequirement {
  id: string;
  level: LineageLevel;
  title: string;
  text: string;
  source?: FocusSource;
  order: number;
  /** Pre-folded search text built once with the dataset (never rendered). */
  search?: { id: string; title: string; text: string; hay: string };
}

export interface FocusLink {
  id: string;
  linkId?: string;
  upstreamId: string;
  downstreamId: string;
  relationLabel?: string;
}

export interface FocusCodeBlock {
  id: string;
  file: string;
  symbol: string;
  signature: string;
  anchorLine: number;
  endLine?: number;
  tagLines: number[];
  locationUids: string[];
  llrIds: string[];
  orphanIds: string[];
  status: 'linked' | 'orphan';
}

export interface FocusTraceGap {
  requirementId: string;
  level?: string;
  title?: string;
  missing?: 'upstream' | 'downstream' | string;
  reason?: string;
}

export interface FocusDataset {
  requirements: FocusRequirement[];
  links: FocusLink[];
  codeBlocks: FocusCodeBlock[];
  requirementById: Map<string, FocusRequirement>;
  codeById: Map<string, FocusCodeBlock>;
  parentsByReq: Map<string, FocusLink[]>;
  childrenByReq: Map<string, FocusLink[]>;
  codeByLlr: Map<string, FocusCodeBlock[]>;
  orphanCodeByRequirement: Map<string, FocusCodeBlock[]>;
  traceGaps: FocusTraceGap[];
  traceGapByReq: Map<string, FocusTraceGap>;
  hasCode: Map<string, boolean>;
  counts: { requirements: number; TOP: number; HLR: number; LLR: number; codeBlocks: number; linkedCodeBlocks: number; orphanCodeBlocks: number; links: number };
  meta: { generatedAt?: string; sourceLabel: string; scaled: boolean };
}

type RawRecord = Record<string, unknown>;

function isRecord(value: unknown): value is RawRecord {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function asString(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : typeof value === 'number' ? String(value) : fallback;
}

function asNumber(value: unknown, fallback = 0): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
}

function normalizeLevel(value: unknown): LineageLevel | null {
  const level = asString(value).toUpperCase();
  if (level === 'TOP' || level === 'HLR' || level === 'LLR') return level;
  if (level === 'TOP_LEVEL' || level === 'TOP-LEVEL') return 'TOP';
  if (level === 'HIGH' || level === 'HIGH_LEVEL') return 'HLR';
  if (level === 'LOW' || level === 'LOW_LEVEL') return 'LLR';
  return null;
}

function normalizeSource(value: unknown): FocusSource | undefined {
  if (!isRecord(value)) return undefined;
  return {
    kind: asString(value.kind) || undefined,
    module: asString(value.module) || undefined,
    moduleVersion: asString(value.moduleVersion ?? value.version) || undefined,
    absoluteNumber: asString(value.absoluteNumber) || undefined,
    objectId: asString(value.objectId) || undefined,
    status: asString(value.status) || undefined,
    modified: asString(value.modified) || undefined,
    file: asString(value.file) || undefined,
    row: asNumber(value.row, 0) || undefined,
  };
}

export function buildFocusDataset(rawInput: unknown): FocusDataset {
  const raw = isRecord(rawInput) ? rawInput : {};
  const rawHierarchy = isRecord(raw.hierarchy) ? raw.hierarchy : {};
  // The full extended model carries only the base LLR rows in top-level
  // `requirements`; the three-level list lives in `hierarchy.requirements`.
  const rawRequirements = asArray(rawHierarchy.requirements).length ? asArray(rawHierarchy.requirements) : asArray(raw.requirements);
  const rawLinks = asArray(raw.links).length ? asArray(raw.links) : asArray(rawHierarchy.links);
  const rawCodeBlocks = asArray(raw.codeBlocks).length ? asArray(raw.codeBlocks) : asArray(rawHierarchy.codeBlocks);
  const rawCodeLocations = asArray(raw.codeLocations);
  const rawGaps = asArray(raw.traceGaps).length ? asArray(raw.traceGaps) : asArray(rawHierarchy.traceGaps);

  const requirements: FocusRequirement[] = [];
  const requirementById = new Map<string, FocusRequirement>();
  for (const entry of rawRequirements) {
    if (!isRecord(entry)) continue;
    const id = asString(entry.id ?? entry.requirementId ?? entry.requirement_id);
    const level = normalizeLevel(entry.level ?? entry.kind);
    if (!id || !level || requirementById.has(id)) continue;
    const title = asString(entry.title ?? entry.name, id);
    const text = asString(entry.text ?? entry.statement ?? entry.body);
    const search = (
      (idLower: string, titleLower: string, textLower: string) => ({
        id: idLower,
        title: titleLower,
        text: textLower,
        hay: `${idLower} ${titleLower} ${textLower}`,
      })
    )(id.toLowerCase(), title.toLowerCase(), text.toLowerCase());
    const requirement: FocusRequirement = {
      id,
      level,
      title,
      text,
      source: normalizeSource(entry.source),
      order: requirements.length,
      search,
    };
    requirements.push(requirement);
    requirementById.set(id, requirement);
  }

  const links: FocusLink[] = [];
  const parentsByReq = new Map<string, FocusLink[]>();
  const childrenByReq = new Map<string, FocusLink[]>();
  for (const entry of rawLinks) {
    if (!isRecord(entry)) continue;
    const upstreamId = asString(entry.upstreamId ?? entry.parentId ?? entry.sourceId ?? entry.from);
    const downstreamId = asString(entry.downstreamId ?? entry.childId ?? entry.targetId ?? entry.to);
    if (!requirementById.has(upstreamId) || !requirementById.has(downstreamId)) continue;
    const link: FocusLink = {
      id: asString(entry.id ?? entry.linkId ?? entry.link_id) || `${upstreamId}>${downstreamId}`,
      linkId: asString(entry.linkId ?? entry.link_id) || undefined,
      upstreamId,
      downstreamId,
      relationLabel: asString(entry.relationLabel ?? entry.relation) || undefined,
    };
    links.push(link);
    const incoming = parentsByReq.get(downstreamId) ?? [];
    incoming.push(link);
    parentsByReq.set(downstreamId, incoming);
    const outgoing = childrenByReq.get(upstreamId) ?? [];
    outgoing.push(link);
    childrenByReq.set(upstreamId, outgoing);
  }

  let codeBlocks: FocusCodeBlock[] = [];
  if (rawCodeBlocks.length) {
    for (const entry of rawCodeBlocks) {
      if (!isRecord(entry)) continue;
      const file = asString(entry.file ?? entry.filePath ?? entry.path);
      const symbol = asString(entry.symbol ?? entry.name ?? entry.symbolName);
      if (!file || !symbol) continue;
      const llrIds = [...new Set(asArray(entry.llrIds ?? entry.llr_ids ?? entry.requirements).map((value) => asString(value)).filter((id) => requirementById.get(id)?.level === 'LLR'))];
      const orphanIds = [...new Set(asArray(entry.orphanIds ?? entry.orphan_ids ?? entry.orphans).map((value) => asString(value)).filter(Boolean))];
      const tagLines = asArray(entry.tagLines ?? entry.tag_lines).map((value) => asNumber(value)).filter((value) => value > 0);
      const anchorLine = asNumber(entry.anchorLine ?? entry.anchor_line ?? entry.line, tagLines[0] ?? 1);
      const id = asString(entry.id) || `${file}::${symbol}`;
      codeBlocks.push({
        id,
        file,
        symbol,
        signature: asString(entry.signature ?? entry.symbolSignature, `${symbol}()`),
        anchorLine,
        endLine: asNumber(entry.endLine ?? entry.end_line, anchorLine) || undefined,
        tagLines: tagLines.length ? tagLines : [anchorLine],
        locationUids: asArray(entry.locationUids ?? entry.location_uids ?? entry.uids).map((value) => asString(value)).filter(Boolean),
        llrIds,
        orphanIds,
        status: llrIds.length > 0 ? 'linked' : 'orphan',
      });
    }
  } else {
    const grouped = new Map<string, FocusCodeBlock>();
    for (const entry of rawCodeLocations) {
      if (!isRecord(entry)) continue;
      const file = asString(entry.file);
      const symbol = asString(entry.symbol);
      const anchorLine = asNumber(entry.anchorLine, 0);
      if (!file || !symbol) continue;
      const id = `${file}::${symbol}`;
      let block = grouped.get(id);
      if (!block) {
        block = {
          id,
          file,
          symbol,
          signature: asString(entry.signature, `${symbol}()`),
          anchorLine,
          endLine: asNumber(entry.endLine, 0) || undefined,
          tagLines: [],
          locationUids: [],
          llrIds: [],
          orphanIds: [],
          status: 'orphan',
        };
        grouped.set(id, block);
      }
      const tagLine = asNumber(entry.tagLine, 0);
      if (tagLine > 0 && !block.tagLines.includes(tagLine)) block.tagLines.push(tagLine);
      const uid = asString(entry.uid);
      if (uid) block.locationUids.push(uid);
      const requirementId = asString(entry.requirementId);
      const requirement = requirementById.get(requirementId);
      if (requirement && requirement.level === 'LLR' && entry.status !== 'orphan') {
        if (!block.llrIds.includes(requirementId)) block.llrIds.push(requirementId);
      } else if (requirementId && !block.orphanIds.includes(requirementId)) {
        block.orphanIds.push(requirementId);
      }
    }
    codeBlocks = Array.from(grouped.values()).map((block) => ({
      ...block,
      tagLines: [...block.tagLines].sort((a, b) => a - b),
      llrIds: [...block.llrIds].sort(),
      orphanIds: [...block.orphanIds].sort(),
      status: block.llrIds.length > 0 ? ('linked' as const) : ('orphan' as const),
    }));
  }
  codeBlocks.sort((a, b) => a.file.localeCompare(b.file) || a.anchorLine - b.anchorLine || a.symbol.localeCompare(b.symbol));

  const codeById = new Map<string, FocusCodeBlock>();
  const codeByLlr = new Map<string, FocusCodeBlock[]>();
  const orphanCodeByRequirement = new Map<string, FocusCodeBlock[]>();
  for (const block of codeBlocks) {
    codeById.set(block.id, block);
    for (const llrId of block.llrIds) {
      const list = codeByLlr.get(llrId) ?? [];
      list.push(block);
      codeByLlr.set(llrId, list);
    }
    for (const orphanId of block.orphanIds) {
      const list = orphanCodeByRequirement.get(orphanId) ?? [];
      list.push(block);
      orphanCodeByRequirement.set(orphanId, list);
    }
  }

  const traceGaps: FocusTraceGap[] = [];
  const traceGapByReq = new Map<string, FocusTraceGap>();
  for (const entry of rawGaps) {
    if (!isRecord(entry)) continue;
    const requirementId = asString(entry.requirementId ?? entry.id);
    if (requirementId) {
      const missing = asString(entry.missing);
      const gap: FocusTraceGap = {
        requirementId,
        level: asString(entry.level) || undefined,
        title: asString(entry.title) || undefined,
        missing: missing || undefined,
        reason: asString(entry.reason) || undefined,
      };
      traceGaps.push(gap);
      if (!traceGapByReq.has(requirementId)) traceGapByReq.set(requirementId, gap);
    }
  }

  // Boolean reachability of at least one real code anchor, bottom-up. This is
  // O(V+E), lets result rows show truthful status labels without rendering or
  // walking the graph again on each keystroke.
  const hasCode = new Map<string, boolean>();
  for (const requirement of requirements) {
    if (requirement.level === 'LLR') hasCode.set(requirement.id, (codeByLlr.get(requirement.id)?.length ?? 0) > 0);
  }
  for (const level of ['HLR', 'TOP'] as const) {
    for (const requirement of requirements) {
      if (requirement.level !== level) continue;
      const children = childrenByReq.get(requirement.id) ?? [];
      hasCode.set(requirement.id, children.some((link) => hasCode.get(link.downstreamId) === true));
    }
  }

  const counts = {
    requirements: requirements.length,
    TOP: requirements.filter((requirement) => requirement.level === 'TOP').length,
    HLR: requirements.filter((requirement) => requirement.level === 'HLR').length,
    LLR: requirements.filter((requirement) => requirement.level === 'LLR').length,
    codeBlocks: codeBlocks.length,
    linkedCodeBlocks: codeBlocks.filter((block) => block.status === 'linked').length,
    orphanCodeBlocks: codeBlocks.filter((block) => block.status === 'orphan').length,
    links: links.length,
  };
  const tool = isRecord(raw.tool) ? raw.tool : isRecord(rawHierarchy.tool) ? rawHierarchy.tool : {};
  return {
    requirements,
    links,
    codeBlocks,
    requirementById,
    codeById,
    parentsByReq,
    childrenByReq,
    codeByLlr,
    orphanCodeByRequirement,
    traceGaps,
    traceGapByReq,
    hasCode,
    counts,
    meta: {
      generatedAt: asString(raw.generatedAt) || undefined,
      sourceLabel: [asString(tool.name), asString(tool.version)].filter(Boolean).join(' ') || 'traceweave extended index',
      scaled: counts.requirements > 1000,
    },
  };
}

export type FocusSelection = { kind: 'req'; requirement: FocusRequirement } | { kind: 'code'; block: FocusCodeBlock };

export function requirementStatus(dataset: FocusDataset, requirement: FocusRequirement): { code: 'ok' | 'gap' | 'decompose-gap' | 'upstream-gap' | 'top-decompose-gap' | 'orphan'; label: string; tone: 'ok' | 'gap' | 'danger' } {
  const gap = dataset.traceGapByReq.get(requirement.id);
  if (gap?.missing === 'downstream') {
    return requirement.level === 'HLR'
      ? { code: 'decompose-gap', label: '未分解到 LLR', tone: 'gap' }
      : { code: 'top-decompose-gap', label: '未分解到 HLR', tone: 'gap' };
  }
  if (gap?.missing === 'upstream') return { code: 'upstream-gap', label: '无上游链接', tone: 'gap' };
  if (dataset.hasCode.get(requirement.id)) return { code: 'ok', label: '有代码锚点', tone: 'ok' };
  return { code: 'gap', label: '无代码锚点', tone: 'gap' };
}

/** Distinct ancestor requirement ids (transitive, excluding self). */
export function ancestorIds(dataset: FocusDataset, requirementId: string): string[] {
  const seen = new Set<string>();
  const queue = [requirementId];
  while (queue.length) {
    const current = queue.pop()!;
    for (const link of dataset.parentsByReq.get(current) ?? []) {
      if (!seen.has(link.upstreamId)) {
        seen.add(link.upstreamId);
        queue.push(link.upstreamId);
      }
    }
  }
  return [...seen];
}

/** Distinct descendant requirement ids (transitive, excluding self). */
export function descendantIds(dataset: FocusDataset, requirementId: string): string[] {
  const seen = new Set<string>();
  const queue = [requirementId];
  while (queue.length) {
    const current = queue.pop()!;
    for (const link of dataset.childrenByReq.get(current) ?? []) {
      if (!seen.has(link.downstreamId)) {
        seen.add(link.downstreamId);
        queue.push(link.downstreamId);
      }
    }
  }
  return [...seen];
}

/** All TOP → … → selected requirement paths (small fan-in per node). */
export function ancestorPathsFor(dataset: FocusDataset, requirementId: string, enumerationCap = 800): string[][] {
  const memo = new Map<string, string[][]>();
  const build = (id: string): string[][] => {
    const cached = memo.get(id);
    if (cached) return cached;
    const parents = dataset.parentsByReq.get(id) ?? [];
    let result: string[][];
    if (parents.length === 0) result = dataset.requirementById.get(id)?.level === 'TOP' ? [[id]] : [];
    else {
      result = [];
      for (const link of parents) {
        for (const prefix of build(link.upstreamId)) {
          result.push([...prefix, id]);
          if (result.length >= enumerationCap) break;
        }
        if (result.length >= enumerationCap) break;
      }
    }
    memo.set(id, result);
    return result;
  };
  return build(requirementId);
}

/** Exact count of TOP → … → selected requirement paths, capped to stay cheap. */
export function ancestorPathCount(dataset: FocusDataset, requirementId: string, cap = 1000000): number {
  const memo = new Map<string, number>();
  const count = (id: string): number => {
    const cached = memo.get(id);
    if (cached !== undefined) return cached;
    const parents = dataset.parentsByReq.get(id) ?? [];
    const total = parents.length === 0 ? (dataset.requirementById.get(id)?.level === 'TOP' ? 1 : 0) : Math.min(cap, parents.reduce((sum, link) => sum + count(link.upstreamId), 0));
    memo.set(id, total);
    return total;
  };
  return count(requirementId);
}

/** Lazy distinct reachable code blocks for a requirement (cached arrays). */
export function makeCodeReachability(dataset: FocusDataset): (requirementId: string) => FocusCodeBlock[] {
  const cache = new Map<string, FocusCodeBlock[]>();
  const reach = (requirementId: string): FocusCodeBlock[] => {
    const cached = cache.get(requirementId);
    if (cached) return cached;
    const requirement = dataset.requirementById.get(requirementId);
    if (!requirement) return [];
    const result: FocusCodeBlock[] = [];
    if (requirement.level === 'LLR') {
      result.push(...(dataset.codeByLlr.get(requirementId) ?? []));
    } else {
      const seen = new Set<string>();
      for (const descendantId of descendantIds(dataset, requirementId)) {
        for (const block of dataset.codeByLlr.get(descendantId) ?? []) {
          if (!seen.has(block.id)) {
            seen.add(block.id);
            result.push(block);
          }
        }
      }
    }
    cache.set(requirementId, result);
    return result;
  };
  return reach;
}
