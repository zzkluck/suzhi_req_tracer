/**
 * Canonical read-only TraceWeave model types (schema traceweave/v1).
 * These mirror the final artifact emitted by the offline engine; the shell never
 * re-derives requirements, annotations, gaps, orphans or issues from source.
 */

export const SUPPORTED_SCHEMA = 'traceweave/v1';

export interface RequirementSource {
  kind?: string;
  module?: string;
  moduleVersion?: string;
  absoluteNumber?: string;
  objectId?: string;
  status?: string;
  modified?: string;
  file?: string;
  row?: number;
  [key: string]: unknown;
}

export interface Requirement {
  id: string;
  title: string;
  text: string;
  source?: RequirementSource;
}

export interface CodeLocation {
  uid: string;
  requirementId: string;
  file: string;
  symbol: string;
  signature: string;
  anchorLine: number;
  commentStartLine: number;
  commentEndLine: number;
  endLine: number;
  tagLine: number;
  tag: string;
  rawValue: string;
  evidence: string;
  status: string;
}

export interface Gap {
  requirementId: string;
  title?: string;
  reason?: string;
}

export interface Orphan {
  requirementId: string;
  file: string;
  line: number;
  symbol?: string;
  uid?: string;
  evidence?: string;
}

export interface ModelIssue {
  id?: string;
  severity?: string;
  code?: string;
  message: string;
  file?: string;
  line?: number;
  requirementId?: string;
}

export interface TraceStats {
  requirements: number;
  covered: number;
  gaps: number;
  coveragePct: number;
  validLocations: number;
  orphanReferences: number;
  totalAnnotations: number;
  issues: number;
}

export interface SourceInventory {
  doorsSnapshots?: Array<Record<string, unknown>>;
  codeFiles?: Array<Record<string, unknown>>;
  markdownDocuments?: Array<Record<string, unknown>>;
  [key: string]: unknown;
}

export interface ProjectInfo {
  name?: string;
  description?: string;
  baseline?: string;
  id?: string;
  englishName?: string;
  snapshotDate?: string;
  targetStandardProfile?: string;
}

export interface TraceModel {
  schemaVersion: string;
  project: ProjectInfo;
  generatedAt?: string;
  tool?: { name?: string; version?: string };
  sources: SourceInventory;
  requirements: Requirement[];
  codeLocations: CodeLocation[];
  issues: ModelIssue[];
  gaps: Gap[];
  orphans: Orphan[];
  stats?: Partial<TraceStats>;
  codeContents: Record<string, string>;
  demo?: boolean;
}

export type ModelErrorCode =
  | 'missing'
  | 'unreadable'
  | 'invalid-json'
  | 'unsupported-schema'
  | 'invalid-shape';

export interface ModelError {
  code: ModelErrorCode;
  /** Clear, user-facing Chinese message. */
  message: string;
  /** Attempted path or label, when one is known. */
  path?: string;
  /** Low-level parser / fs detail, never rendered as HTML. */
  detail?: string;
}

export interface LoadedModel {
  model: TraceModel;
  /** Absolute path of the artifact that was read. */
  filePath: string;
  bytes: number;
  /** SHA-256 hex digest of the exact bytes read. */
  digest: string;
}

export type ModelLoadResult =
  | ({ ok: true } & LoadedModel)
  | { ok: false; error: ModelError };

export type ShellState =
  | { status: 'loading' }
  | { status: 'error'; error: ModelError; attemptedPath?: string }
  | ({ status: 'ready' } & LoadedModel);

export interface PublicState {
  status: ShellState['status'];
  modelPath?: string;
  attemptedPath?: string;
  digest?: string;
  bytes?: number;
  schemaVersion?: string;
  demo?: boolean;
  projectName?: string;
  stats?: TraceStats;
  error?: ModelError;
}
