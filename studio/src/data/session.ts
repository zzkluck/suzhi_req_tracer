import type { ImportSession } from '../types';
import { onboardingDemo } from './onboarding';

const IMPORT_DRAFT_KEY = 'ssy-traceweave:import-draft:v1';
const STAGES = new Set(['scan', 'handoff']);
const FILE_FILTERS = new Set(['all', 'included', 'test', 'unconfigured', 'generated']);
const CATEGORIES = new Set(['unknown_reference', 'doors_gap', 'already_matched', 'unannotated_source']);
const DISPOSITIONS = new Set(['new_requirement_candidate', 'suspect_typo', 'snapshot_to_refresh', 'unreviewed']);

export const DEFAULT_IMPORT_SESSION: ImportSession = {
  presetName: onboardingDemo.presets[0]?.name ?? 'adm-core',
  stage: 'scan',
  fileFilter: 'all',
  expandedFile: null,
  reviews: {},
  activeCategory: 'unknown_reference',
};

export function defaultImportSession(): ImportSession {
  return { ...DEFAULT_IMPORT_SESSION, reviews: {} };
}

/**
 * A tab-scoped draft so switching views or refreshing does not silently drop a
 * reviewer's local choices. Only disposition choices for real unknown ids in
 * the demo are restored; everything else falls back to a clean default.
 * Nothing here is persisted to DOORS or to any generated handoff artifact.
 */
export function loadImportSession(): ImportSession {
  try {
    const raw = window.sessionStorage.getItem(IMPORT_DRAFT_KEY);
    if (!raw) return defaultImportSession();
    const parsed = JSON.parse(raw) as Partial<ImportSession> | null;
    if (!parsed || typeof parsed !== 'object') return defaultImportSession();
    const presetNames = new Set(onboardingDemo.presets.map((preset) => preset.name));
    const presetName = typeof parsed.presetName === 'string' && presetNames.has(parsed.presetName) ? parsed.presetName : DEFAULT_IMPORT_SESSION.presetName;
    const stage = STAGES.has(String(parsed.stage)) ? (parsed.stage as ImportSession['stage']) : 'scan';
    const fileFilter = FILE_FILTERS.has(String(parsed.fileFilter)) ? (parsed.fileFilter as ImportSession['fileFilter']) : 'all';
    const expandedFile = typeof parsed.expandedFile === 'string' ? parsed.expandedFile : null;
    const activeCategory = CATEGORIES.has(String(parsed.activeCategory)) ? String(parsed.activeCategory) : 'unknown_reference';
    const reviews: Record<string, string> = {};
    if (parsed.reviews && typeof parsed.reviews === 'object' && !Array.isArray(parsed.reviews)) {
      for (const [id, value] of Object.entries(parsed.reviews as Record<string, unknown>)) {
        if (/^[A-Za-z0-9_.:-]{1,128}$/.test(id) && typeof value === 'string' && DISPOSITIONS.has(value)) reviews[id] = value;
      }
    }
    return { presetName, stage, fileFilter, expandedFile, reviews, activeCategory };
  } catch {
    return defaultImportSession();
  }
}

export function saveImportSession(session: ImportSession): void {
  try {
    window.sessionStorage.setItem(IMPORT_DRAFT_KEY, JSON.stringify(session));
  } catch {
    // Storage may be unavailable (private mode / file://); the in-memory App state still works.
  }
}
