import type { CodeLocation, Requirement, TraceModel } from '../types';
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

export function shortHash(hash: string, head = 8, tail = 6): string {
  if (hash.length <= head + tail + 1) return hash;
  return `${hash.slice(0, head)}…${hash.slice(-tail)}`;
}

export function displayTimestamp(iso: string): string {
  return iso.replace('T', ' ').replace(/Z$/, ' UTC');
}

export function getLinkedLocations(model: TraceModel, requirementId: string): CodeLocation[] {
  return model.codeLocations.filter(
    (location) => location.requirementId === requirementId && location.status === 'linked',
  );
}

export function getOrphanLocations(model: TraceModel, requirementId = 'SSY-LLR-099'): CodeLocation[] {
  return model.codeLocations.filter(
    (location) => location.requirementId === requirementId && location.status !== 'linked',
  );
}

export function findRequirement(model: TraceModel, requirementId: string): Requirement | undefined {
  return model.requirements.find((requirement) => requirement.id === requirementId);
}

export function gapFor(model: TraceModel, requirementId: string) {
  return model.gaps.find((gap) => gap.requirementId === requirementId);
}

export function isOrphanId(requirementId: string): boolean {
  return /^SSY-LLR-099$/.test(requirementId);
}

export function ordinalFromId(id: string): string {
  const match = id.match(/LLR-(\d+)/);
  return match ? match[1] : id;
}

export function statusOf(model: TraceModel, requirementId: string): 'anchored' | 'gap' | 'orphan' {
  if (isOrphanId(requirementId)) return 'orphan';
  if (getLinkedLocations(model, requirementId).length > 0) return 'anchored';
  return 'gap';
}

function csvCell(value: string | number | boolean): string {
  const text = String(value);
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
    model.project.baseline,
    model.demo,
    model.generatedAt,
    model.tool.name,
    model.tool.version,
  ];
  const note = 'Synthetic demo. Annotation coverage is not verification or certification evidence.';

  for (const requirement of model.requirements) {
    const locations = getLinkedLocations(model, requirement.id);
    const base = [
      ...common,
      requirement.id,
      requirement.title,
      requirement.source.status,
      requirement.source.module,
      requirement.source.moduleVersion,
      requirement.source.absoluteNumber,
      requirement.source.objectId,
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
        loc.tagLine,
        loc.anchorLine,
        loc.rawValue,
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
      loc.tagLine,
      loc.anchorLine,
      loc.rawValue,
      'ORPHAN_REFERENCE',
      `${note} ${issue ? `${issue.code}: ${issue.message}` : 'Annotation references an undefined requirement.'}`,
    ]);
  }

  return rows.map((row) => row.map(csvCell).join(',')).join('\r\n');
}

export function triggerCsvDownload(model: TraceModel): string {
  const filename = `SSY-TraceWeave_${model.project.baseline}_trace-matrix.csv`;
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
