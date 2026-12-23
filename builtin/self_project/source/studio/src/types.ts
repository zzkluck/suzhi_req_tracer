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

/**
 * Optional CI verification domain for traceweave/v1 models.
 *
 * The raw engine schema is intentionally kept open here: older snapshots have no
 * `verification` key at all, and the UI normalizes every field defensively in
 * `data/verification.ts`. Verification never contributes to implementation
 * `codeLocations`, `covered`, `gaps` or `coveragePct`.
 */
export interface VerificationRun {
  source?: string;
  workflow?: string;
  repository?: string;
  commit?: string;
  ref?: string;
  runId?: string;
  url?: string;
  reportedAt?: string;
  collectedAt?: string;
  producer?: string;
  note?: string;
  [key: string]: unknown;
}

export interface VerificationLink {
  requirementId: string;
  testId?: string;
  name?: string;
  file?: string;
  line?: number;
  raw?: string;
  [key: string]: unknown;
}

export interface VerificationCaseResult {
  testId?: string;
  name?: string;
  status?: string;
  outcome?: string;
  durationMs?: number;
  duration?: number | string;
  message?: string;
  requirementId?: string;
  requirementIds?: string[];
  [key: string]: unknown;
}

export interface VerificationSummary {
  passed?: number | string[];
  failed?: number | string[];
  pending?: number | string[];
  notRun?: number | string[];
  mappedRequirements?: number | string[];
  passedRequirements?: string[];
  failedRequirements?: string[];
  pendingRequirements?: string[];
  notRunRequirements?: string[];
  [key: string]: unknown;
}

/** Self-reported CI verification results. Absence means "not collected", never "passed". */
export interface TraceVerification {
  status?: 'collected' | 'not-collected' | string;
  run?: VerificationRun | string | null;
  links?: VerificationLink[];
  cases?: VerificationCaseResult[];
  summary?: VerificationSummary;
  [key: string]: unknown;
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
    /**
     * Optional separate verification workspace (e.g. CI test sources scanned for
     * `@verifies` links). These files are not implementation codeContents and
     * never contribute to codeLocations or coverage; engines that stage test
     * sources separately may emit this list.
     */
    verificationFiles?: SourceFile[];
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
  /** Optional independent verification domain (CI test results). Never part of implementation coverage. */
  verification?: TraceVerification;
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
