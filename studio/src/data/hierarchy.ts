import extendedRaw from './hierarchy-model.json';
import type { CodeLocation, TraceModel } from '../types';

export type LineageLevel = 'TOP' | 'HLR' | 'LLR';

export interface LineageRequirement {
  id: string;
  level: LineageLevel;
  title: string;
  text: string;
  source: {
    kind: string;
    module: string;
    moduleVersion: string;
    absoluteNumber: string;
    objectId: string;
    status: string;
    modified: string;
    file: string;
    row: number;
  };
}

export interface LineageLink {
  id: string;
  linkId?: string;
  upstreamId: string;
  downstreamId: string;
  upstreamLevel: LineageLevel;
  downstreamLevel: LineageLevel;
  relation: string;
  relationLabel?: string;
  origin?: string;
  sourceRow?: number;
  status?: string;
  linkType?: string;
  [key: string]: unknown;
}

export interface LineageIndexEntry {
  level: LineageLevel;
  upstreamIds: string[];
  downstreamIds: string[];
  upstreamLinkIds?: string[];
  downstreamLinkIds?: string[];
  ancestorIds: string[];
  descendantIds: string[];
  codeLocationUids: string[];
}

export interface LineageTraceGap {
  requirementId: string;
  level: LineageLevel;
  title: string;
  missing: 'downstream' | 'upstream' | string;
  reason: string;
}

export interface HierarchyOverlay {
  schemaVersion: string;
  levels: Array<{ id: LineageLevel; name: string; englishName?: string; order: number; shortName?: string }>;
  requirements: LineageRequirement[];
  links: LineageLink[];
  index: { byRequirement: Record<string, LineageIndexEntry> };
  traceGaps: LineageTraceGap[];
  issues: Array<Record<string, unknown>>;
  stats: {
    top: number;
    high: number;
    low: number;
    requirements: number;
    links: number;
    topToHigh: number;
    highToLow: number;
    rawLinkRows?: number;
    unresolvedLinks?: number;
    traceGaps: number;
    issues: number;
    reversedLinks?: number;
    multiUpstreamRequirements?: number;
    multiDownstreamRequirements?: number;
    [key: string]: unknown;
  };
  sources?: Array<{ file: string; sha256?: string; rows?: number }>;
  tool?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface ExtendedTraceModel extends TraceModel {
  hierarchy: HierarchyOverlay;
}

export const extendedModel = extendedRaw as unknown as ExtendedTraceModel;
export const hierarchy = extendedModel.hierarchy;

export const lineageById = new Map(hierarchy.requirements.map((requirement) => [requirement.id, requirement]));

export const linkedLocationsByRequirement = new Map<string, CodeLocation[]>();
for (const location of extendedModel.codeLocations) {
  if (location.status !== 'linked') continue;
  const list = linkedLocationsByRequirement.get(location.requirementId) ?? [];
  list.push(location);
  linkedLocationsByRequirement.set(location.requirementId, list);
}

export const linksByDownstream = new Map<string, LineageLink[]>();
export const linksByUpstream = new Map<string, LineageLink[]>();
for (const link of hierarchy.links) {
  const incoming = linksByDownstream.get(link.downstreamId) ?? [];
  incoming.push(link);
  linksByDownstream.set(link.downstreamId, incoming);
  const outgoing = linksByUpstream.get(link.upstreamId) ?? [];
  outgoing.push(link);
  linksByUpstream.set(link.upstreamId, outgoing);
}

/**
 * A code block is one function definition in the frozen R4 base model. A
 * function can carry several `@satisfies` annotations (for example
 * `adm_alert_update` satisfies both SSY-LLR-005 and SSY-LLR-011), so all base
 * locations that share file + symbol + definition line are grouped together.
 * Nothing here invents anchors: groups are derived only from base codeLocations.
 */
export interface LineageCodeBlock {
  id: string;
  file: string;
  symbol: string;
  signature: string;
  anchorLine: number;
  endLine: number;
  tagLines: number[];
  locationUids: string[];
  /** LLR ids that exist in the three-level hierarchy. */
  llrIds: string[];
  /** `@satisfies` targets outside the hierarchy (for example SSY-LLR-099). */
  orphanIds: string[];
  status: 'linked' | 'orphan';
}

const llrLevelIds = new Set(
  hierarchy.requirements.filter((requirement) => requirement.level === 'LLR').map((requirement) => requirement.id),
);

const codeBlockAccumulator = new Map<string, LineageCodeBlock>();
for (const location of extendedModel.codeLocations) {
  const id = `${location.file}::${location.symbol}`;
  let block = codeBlockAccumulator.get(id);
  if (!block) {
    block = {
      id,
      file: location.file,
      symbol: location.symbol,
      signature: location.signature,
      anchorLine: location.anchorLine,
      endLine: location.endLine,
      tagLines: [],
      locationUids: [],
      llrIds: [],
      orphanIds: [],
      status: 'orphan',
    };
    codeBlockAccumulator.set(id, block);
  }
  if (!block.tagLines.includes(location.tagLine)) block.tagLines.push(location.tagLine);
  block.locationUids.push(location.uid);
  if (location.status === 'linked' && llrLevelIds.has(location.requirementId)) {
    if (!block.llrIds.includes(location.requirementId)) block.llrIds.push(location.requirementId);
  } else if (!block.orphanIds.includes(location.requirementId)) {
    block.orphanIds.push(location.requirementId);
  }
}

export const lineageCodeBlocks: LineageCodeBlock[] = Array.from(codeBlockAccumulator.values())
  .map((block) => ({
    ...block,
    tagLines: [...block.tagLines].sort((a, b) => a - b),
    llrIds: [...block.llrIds].sort(),
    orphanIds: [...block.orphanIds].sort(),
    status: block.llrIds.length > 0 ? ('linked' as const) : ('orphan' as const),
  }))
  .sort((a, b) => a.file.localeCompare(b.file) || a.anchorLine - b.anchorLine);

export const codeBlocksByLlr = new Map<string, LineageCodeBlock[]>();
export const codeBlocksByOrphan = new Map<string, LineageCodeBlock[]>();
for (const block of lineageCodeBlocks) {
  for (const llrId of block.llrIds) {
    const list = codeBlocksByLlr.get(llrId) ?? [];
    list.push(block);
    codeBlocksByLlr.set(llrId, list);
  }
  for (const orphanId of block.orphanIds) {
    const list = codeBlocksByOrphan.get(orphanId) ?? [];
    list.push(block);
    codeBlocksByOrphan.set(orphanId, list);
  }
}

/** Which LLRs an orphan `@satisfies` belongs to, according to the frozen base model. */
export const orphanIdsInBase: string[] = Array.from(
  new Set(extendedModel.codeLocations.filter((location) => location.status === 'orphan').map((location) => location.requirementId)),
);
