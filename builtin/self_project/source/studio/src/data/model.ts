import type {
  CodeLocation,
  Requirement,
  RequirementGap,
  SourceFile,
  StudioTarget,
  TraceIssue,
  TraceModel,
} from '../types';
import embeddedModel from './trace-model.json';

export const seedModel = embeddedModel as unknown as TraceModel;

const REQUIRED_ARRAYS = [
  'requirements',
  'codeLocations',
  'issues',
  'gaps',
  'orphans',
] as const;

export function isTraceModel(value: unknown): value is TraceModel {
  if (!value || typeof value !== 'object') return false;
  // `verification` is optional and forward-compatible: snapshots without it
  // stay valid, and a malformed optional domain must never hide implementation
  // evidence. `data/verification.ts` normalizes it defensively at read time.
  const m = value as Partial<TraceModel>;
  if (m.schemaVersion !== 'traceweave/v1') return false;
  if (!m.project || !m.stats || !m.sources || !m.codeContents) return false;
  if (!REQUIRED_ARRAYS.every((key) => Array.isArray(m[key]))) return false;
  return (
    typeof m.stats.requirements === 'number' &&
    typeof m.stats.coveragePct === 'number' &&
    typeof m.codeContents === 'object'
  );
}

export interface SnapshotLoad {
  model: TraceModel;
  origin: 'runtime-fetch' | 'embedded';
  warning?: string;
}

/**
 * Prefer the trace model published beside the document. The build also embeds a
 * byte-for-byte copy so the same UI opens from file:// or an air-gapped preview.
 */
export async function loadSnapshot(): Promise<SnapshotLoad> {
  if (typeof window !== 'undefined' && /^https?:$/.test(window.location.protocol)) {
    try {
      const response = await fetch('./trace-model.json', { cache: 'no-store' });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const json: unknown = await response.json();
      if (!isTraceModel(json)) throw new Error('schema mismatch');
      return { model: json, origin: 'runtime-fetch' };
    } catch (error) {
      if (!isTraceModel(seedModel)) {
        throw new Error(`无法读取证据快照：${String(error)}`);
      }
      return {
        model: seedModel,
        origin: 'embedded',
        warning: '运行时快照读取失败，已无缝回退到构建内嵌快照。',
      };
    }
  }
  if (!isTraceModel(seedModel)) throw new Error('内嵌证据快照校验失败');
  return { model: seedModel, origin: 'embedded' };
}

/**
 * Platform self-managed snapshots may omit legacy DOORS-only source lists or
 * carry compact codeFiles entries (plain path strings) while still being valid
 * traceweave/v1. Normalize source lists once per model for display without
 * changing the loaded snapshot or any coverage calculation.
 */
export interface NormalizedSources {
  doorsSnapshots: SourceFile[];
  codeFiles: SourceFile[];
  markdownDocuments: SourceFile[];
  /** Optional separate verification workspace; never counted as implementation code files. */
  verificationFiles: SourceFile[];
}

const SOURCES_CACHE = new WeakMap<TraceModel, NormalizedSources>();

function normalizeSourceList(value: unknown, kind: 'doors' | 'code' | 'markdown' | 'verification'): SourceFile[] {
  if (!Array.isArray(value)) return [];
  const out: SourceFile[] = [];
  for (const entry of value) {
    if (typeof entry === 'string') {
      if (entry.trim()) out.push({ file: entry.trim(), sha256: '' });
      continue;
    }
    if (!entry || typeof entry !== 'object') continue;
    const record = entry as Record<string, unknown>;
    const file =
      typeof record.file === 'string'
        ? record.file
        : typeof record.path === 'string'
          ? record.path
          : typeof record.name === 'string'
            ? record.name
            : '';
    if (!file) continue;
    const normalized: SourceFile = {
      ...(record as unknown as SourceFile),
      file,
      sha256: typeof record.sha256 === 'string' ? record.sha256 : '',
    };
    if ((kind === 'code' || kind === 'verification') && !normalized.language) {
      const ext = file.toLowerCase().split('.').pop() ?? '';
      if (['c', 'h'].includes(ext)) normalized.language = 'c';
      else if (['py'].includes(ext)) normalized.language = 'py';
      else if (['cpp', 'cc', 'cxx', 'hpp', 'hh', 'hxx'].includes(ext)) normalized.language = 'cpp';
    }
    out.push(normalized);
  }
  return out;
}

export function getModelSources(model: TraceModel): NormalizedSources {
  const cached = SOURCES_CACHE.get(model);
  if (cached) return cached;
  const raw = (model.sources ?? {}) as unknown as Record<string, unknown>;
  const normalized: NormalizedSources = {
    doorsSnapshots: normalizeSourceList(raw.doorsSnapshots, 'doors'),
    codeFiles: normalizeSourceList(raw.codeFiles, 'code'),
    markdownDocuments: normalizeSourceList(raw.markdownDocuments, 'markdown'),
    verificationFiles: normalizeSourceList(raw.verificationFiles, 'verification'),
  };
  SOURCES_CACHE.set(model, normalized);
  return normalized;
}

export function shortHash(hash: string | undefined | null, head = 8, tail = 6): string {
  const value = typeof hash === 'string' ? hash : '';
  if (!value) return '';
  if (value.length <= head + tail + 1) return value;
  return `${value.slice(0, head)}…${value.slice(-tail)}`;
}

export function displayTimestamp(iso: string | undefined | null): string {
  if (typeof iso !== 'string' || !iso) return '—';
  return iso.replace('T', ' ').replace(/Z$/, ' UTC');
}

/**
 * Per-snapshot lookup tables. Building them is O(requirements + anchors).
 * The model is immutable after loading, so every view can keep using the same
 * index instead of filtering all code locations once per requirement.
 */
export interface TraceModelIndex {
  requirementsById: Map<string, Requirement>;
  linkedByRequirement: Map<string, CodeLocation[]>;
  orphanByRequirement: Map<string, CodeLocation[]>;
  allByRequirement: Map<string, CodeLocation[]>;
  locationsByFile: Map<string, CodeLocation[]>;
  gapsByRequirement: Map<string, RequirementGap>;
  issuesByRequirement: Map<string, TraceIssue>;
  locationsByUid: Map<string, CodeLocation>;
  knownIds: Set<string>;
}

const MODEL_INDEX = new WeakMap<TraceModel, TraceModelIndex>();
const EMPTY_LOCATIONS: CodeLocation[] = [];

export function getModelIndex(model: TraceModel): TraceModelIndex {
  const cached = MODEL_INDEX.get(model);
  if (cached) return cached;
  const requirementsById = new Map<string, Requirement>();
  const linkedByRequirement = new Map<string, CodeLocation[]>();
  const orphanByRequirement = new Map<string, CodeLocation[]>();
  const allByRequirement = new Map<string, CodeLocation[]>();
  const locationsByFile = new Map<string, CodeLocation[]>();
  const locationsByUid = new Map<string, CodeLocation>();
  const knownIds = new Set<string>();
  for (const requirement of model.requirements) {
    requirementsById.set(requirement.id, requirement);
    knownIds.add(requirement.id);
  }
  for (const location of model.codeLocations) {
    locationsByUid.set(location.uid, location);
    knownIds.add(location.requirementId);
    const target = location.status === 'linked' ? linkedByRequirement : orphanByRequirement;
    const bucket = target.get(location.requirementId);
    if (bucket) bucket.push(location);
    else target.set(location.requirementId, [location]);
    const allBucket = allByRequirement.get(location.requirementId);
    if (allBucket) allBucket.push(location);
    else allByRequirement.set(location.requirementId, [location]);
    const fileBucket = locationsByFile.get(location.file);
    if (fileBucket) fileBucket.push(location);
    else locationsByFile.set(location.file, [location]);
  }
  for (const orphan of model.orphans) knownIds.add(orphan.requirementId);
  const gapsByRequirement = new Map<string, RequirementGap>();
  for (const gap of model.gaps) {
    if (!gapsByRequirement.has(gap.requirementId)) gapsByRequirement.set(gap.requirementId, gap);
  }
  const issuesByRequirement = new Map<string, TraceIssue>();
  for (const issue of model.issues) {
    if (!issuesByRequirement.has(issue.requirementId)) issuesByRequirement.set(issue.requirementId, issue);
  }
  const index: TraceModelIndex = {
    requirementsById,
    linkedByRequirement,
    orphanByRequirement,
    allByRequirement,
    locationsByFile,
    gapsByRequirement,
    issuesByRequirement,
    locationsByUid,
    knownIds,
  };
  MODEL_INDEX.set(model, index);
  return index;
}

export function getLinkedLocations(model: TraceModel, requirementId: string): CodeLocation[] {
  return getModelIndex(model).linkedByRequirement.get(requirementId) ?? EMPTY_LOCATIONS;
}

export function getOrphanLocations(model: TraceModel, requirementId: string): CodeLocation[] {
  return getModelIndex(model).orphanByRequirement.get(requirementId) ?? EMPTY_LOCATIONS;
}

export function findRequirement(model: TraceModel, requirementId: string): Requirement | undefined {
  return getModelIndex(model).requirementsById.get(requirementId);
}

/** True only for the explicit synthetic demo snapshot. Real imported evidence sets demo:false. */
export function isDemoModel(model: Pick<TraceModel, 'demo'>): boolean {
  return model.demo === true;
}

/** True when an id is a defined requirement or an explicit orphan reference in this snapshot. */
export function hasKnowableRequirementId(model: TraceModel, requirementId: string): boolean {
  return getModelIndex(model).knownIds.has(requirementId);
}

/**
 * Stable default requirement for the flagship workbench, derived from the loaded
 * model (never from a hard-coded requirement id unless that legacy demo row is
 * actually present): preserve the demo's SSY-LLR-003/loc-0005 when present,
 * otherwise prefer the first LLR (in model order) with a linked code anchor,
 * falling back to the first requirement or null for an empty model.
 */
export function defaultStudioTarget(model: TraceModel): StudioTarget | null {
  if (!Array.isArray(model.requirements) || model.requirements.length === 0) return null;
  const legacy = model.requirements.find((requirement) => requirement.id === 'SSY-LLR-003');
  if (legacy) {
    const linked = getLinkedLocations(model, legacy.id);
    const location = linked.find((entry) => entry.uid === 'loc-0005') ?? linked[0];
    return { requirementId: legacy.id, ...(location ? { locationUid: location.uid } : {}) };
  }
  const anchored = model.requirements.find((requirement) => getLinkedLocations(model, requirement.id).length > 0);
  const chosen = anchored ?? model.requirements[0];
  const location = getLinkedLocations(model, chosen.id)[0];
  return { requirementId: chosen.id, ...(location ? { locationUid: location.uid } : {}) };
}

export function splitRequirementId(id: string): { prefix: string; ordinal: string } {
  const match = /^(.*?)(\d+)$/.exec(id);
  if (!match || !match[1]) return { prefix: '', ordinal: id };
  return { prefix: match[1], ordinal: match[2] };
}

export function gapFor(model: TraceModel, requirementId: string) {
  return getModelIndex(model).gapsByRequirement.get(requirementId);
}

export function isOrphanId(model: TraceModel, requirementId: string): boolean {
  const index = getModelIndex(model);
  return !index.requirementsById.has(requirementId) && index.orphanByRequirement.has(requirementId);
}

export function ordinalFromId(id: string): string {
  const match = id.match(/(\d+)$/);
  return match ? match[1] : id;
}

export function statusOf(model: TraceModel, requirementId: string): 'anchored' | 'gap' | 'orphan' {
  if (isOrphanId(model, requirementId)) return 'orphan';
  if (getLinkedLocations(model, requirementId).length > 0) return 'anchored';
  return 'gap';
}

/** Compact platform snapshots may carry only `line`; prefer engine `anchorLine` when present. */
function effectiveAnchorLine(loc: CodeLocation): number | string {
  if (typeof loc.anchorLine === 'number') return loc.anchorLine;
  const line = (loc as unknown as { line?: unknown }).line;
  return typeof line === 'number' ? line : '';
}

export function csvCell(value: string | number | boolean): string {
  let text = String(value);
  // Spreadsheet formula injection guard (same policy as ProjectImport's quotedCsvCell):
  // values from imported requirements are untrusted and may begin with = + - @ TAB CR LF.
  if (/^[=+\-@\t\r\n]/.test(text)) text = `'${text}`;
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

/**
 * Deterministic, spreadsheet-safe traceability matrix derived from trace-model.json.
 * One row per (requirement, annotation) edge; gap and orphan rows are explicit.
 */
export function buildTraceMatrixCsv(model: TraceModel): string {
  const header = [
    'baseline',
    'demo',
    'generated_at',
    'engine',
    'engine_version',
    'requirement_id',
    'requirement_title',
    'doors_status',
    'doors_module',
    'module_version',
    'absolute_number',
    'object_id',
    'annotation_uid',
    'source_file',
    'symbol',
    'tag_line',
    'anchor_line',
    'raw_satisfies',
    'row_class',
    'note',
  ];
  const rows: Array<Array<string | number | boolean>> = [header];
  const common = [
    model.project?.baseline ?? '',
    model.demo === true,
    model.generatedAt ?? '',
    model.tool?.name ?? 'TraceWeave',
    model.tool?.version ?? '',
  ];
  const demo = isDemoModel(model);
  const note = demo
    ? 'Synthetic demo. Annotation coverage is not verification or certification evidence.'
    : 'Imported snapshot. Annotation coverage is not verification or certification evidence.';

  for (const requirement of model.requirements) {
    const locations = getLinkedLocations(model, requirement.id);
    const base = [
      ...common,
      requirement.id,
      requirement.title,
      requirement.source?.status ?? '',
      requirement.source?.module ?? '',
      requirement.source?.moduleVersion ?? '',
      requirement.source?.absoluteNumber ?? '',
      requirement.source?.objectId ?? '',
    ];
    if (locations.length === 0) {
      rows.push([
        ...base,
        // Exactly six empty anchor fields: annotation_uid, source_file,
        // symbol, tag_line, anchor_line, raw_satisfies. row_class and note
        // must stay in columns 19 and 20 for every record type.
        '', '', '', '', '', '',
        'GAP_NO_CODE_ANCHOR',
        `${note} Requirement exists in the DOORS snapshot with no valid @satisfies code anchor.`,
      ]);
    }
    for (const loc of locations) {
      rows.push([
        ...base,
        loc.uid,
        loc.file,
        loc.symbol,
        loc.tagLine ?? '',
        effectiveAnchorLine(loc),
        loc.rawValue ?? loc.evidence ?? '',
        'VALID_ANCHOR',
        note,
      ]);
    }
  }

  for (const loc of model.codeLocations.filter((location) => location.status === 'orphan')) {
    const issue = model.issues.find((it) => it.requirementId === loc.requirementId);
    rows.push([
      ...common,
      loc.requirementId,
      '',
      'UNDEFINED_IN_SNAPSHOT',
      '',
      '',
      '',
      '',
      loc.uid,
      loc.file,
      loc.symbol,
      loc.tagLine ?? '',
      effectiveAnchorLine(loc),
      loc.rawValue ?? loc.evidence ?? '',
      'ORPHAN_REFERENCE',
      `${note} ${issue ? `${issue.code}: ${issue.message}` : 'Annotation references an undefined requirement.'}`,
    ]);
  }

  return rows.map((row) => row.map(csvCell).join(',')).join('\r\n');
}

export function csvFilenamePart(value: unknown): string {
  return String(value ?? '').replace(/[\\/:*?"<>|\x00-\x1f\x7f]/g, '_').slice(0, 80) || 'baseline';
}

export function triggerCsvDownload(model: TraceModel): string {
  const baseline = csvFilenamePart(model.project?.baseline);
  const filename = isDemoModel(model)
    ? `SSY-TraceWeave_${baseline}_trace-matrix.csv`
    : `TraceWeave_${baseline}_trace-matrix.csv`;
  const csv = `\uFEFF${buildTraceMatrixCsv(model)}\r\n`;
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
  const href = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = href;
  anchor.download = filename;
  anchor.rel = 'noopener';
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(href), 1500);
  return filename;
}
