export interface RequirementSource {
  kind: string;
  module: string;
  moduleVersion: string;
  absoluteNumber: string;
  objectId: string;
  status: string;
  modified: string;
  file: string;
  row: number;
}

export interface Requirement {
  id: string;
  title: string;
  text: string;
  source: RequirementSource;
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
  tag: string;
  tagLine: number;
  rawValue: string;
  evidence: string;
  status: 'linked' | 'orphan' | string;
}

export interface TraceIssue {
  id: string;
  severity: string;
  code: string;
  message: string;
  file: string;
  line: number;
  requirementId: string;
}

export interface RequirementGap {
  requirementId: string;
  title: string;
  reason: string;
}

export interface OrphanReference {
  requirementId: string;
  file: string;
  line: number;
  symbol: string;
  uid: string;
  evidence: string;
}

export interface SourceFile {
  file: string;
  sha256: string;
  language?: string;
  module?: string;
  moduleVersion?: string;
}

export interface TraceModel {
  schemaVersion: string;
  project: {
    id: string;
    name: string;
    englishName: string;
    description: string;
    baseline: string;
    snapshotDate: string;
    targetStandardProfile: string;
  };
  generatedAt: string;
  tool: { name: string; version: string };
  sources: {
    doorsSnapshots: SourceFile[];
    codeFiles: SourceFile[];
    markdownDocuments: SourceFile[];
  };
  requirements: Requirement[];
  codeLocations: CodeLocation[];
  issues: TraceIssue[];
  gaps: RequirementGap[];
  orphans: OrphanReference[];
  stats: {
    requirements: number;
    covered: number;
    gaps: number;
    coveragePct: number;
    validLocations: number;
    orphanReferences: number;
    totalAnnotations: number;
    issues: number;
  };
  codeContents: Record<string, string>;
  demo: boolean;
}

export type ViewId = 'overview' | 'studio' | 'graph' | 'gaps' | 'assurance' | 'import' | 'lineage';

export interface ToastMessage {
  id: number;
  title: string;
  detail?: string;
  tone?: 'info' | 'success' | 'warning' | 'danger';
}

export interface StudioTarget {
  requirementId: string;
  locationUid?: string;
}

/** Locally persisted draft of the Import / DOORS handoff workspace. */
export interface ImportSession {
  presetName: string;
  stage: 'scan' | 'handoff';
  fileFilter: 'all' | 'included' | 'test' | 'unconfigured' | 'generated';
  expandedFile: string | null;
  /** Unknown-reference id -> local disposition value. Never written back to DOORS or artifacts. */
  reviews: Record<string, string>;
  activeCategory: string;
}
