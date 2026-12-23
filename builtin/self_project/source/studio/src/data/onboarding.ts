import demoRaw from './onboarding/onboarding-demo.json';
import coreRaw from './onboarding/handoffs/doors-handoff-adm-core.json';
import extRaw from './onboarding/handoffs/doors-handoff-adm-ext-diag.json';
import testsRaw from './onboarding/handoffs/doors-handoff-adm-with-tests.json';
import coreGuide from './onboarding/guides/adm-core.md?raw';
import extGuide from './onboarding/guides/adm-ext-diag.md?raw';
import testsGuide from './onboarding/guides/adm-with-tests.md?raw';

export interface ScanAnnotation {
  tag: string;
  llrIds: string[];
  line: number;
}

export interface ScanCompile {
  language?: string;
  compiler?: string;
  defines?: string[];
  includes?: string[];
  flags?: string[];
}

export interface ScanSource {
  file: string;
  roles: string[];
  languages: string[];
  targets: string[];
  scope: string;
  included: boolean;
  reason: string;
  generated: boolean;
  annotations: ScanAnnotation[];
  compile?: ScanCompile;
}

export interface ScanTarget {
  name: string;
  type: string;
  scope: string;
  included: boolean;
  reason: string;
  sources: string[];
  artifacts?: unknown[];
  compileGroups?: Array<{
    language?: string;
    compiler?: string;
    includes?: string[];
    defines?: string[];
    flags?: string[];
  }>;
}

export interface ScanSummary {
  [key: string]: unknown;
}

export interface ProjectScan {
  schemaVersion: string;
  generatedAt: string;
  project: { name: string; description?: string; sourceDir?: string };
  cmake: {
    version: string;
    generator: string;
    preset: string;
    buildType?: string;
    binaryDir?: string;
    system?: string;
  };
  config: { preset: string; defines?: string[]; compiler?: string; configName?: string };
  presets: Array<{
    name: string;
    displayName?: string;
    description?: string;
    generator?: string;
    buildType?: string;
    defines?: string[];
    hidden?: boolean;
    selected?: boolean;
  }>;
  summary: ScanSummary;
  sources: ScanSource[];
  includedSources: ScanSource[];
  excludedSources: ScanSource[];
  targets: ScanTarget[];
  warnings?: unknown[];
  toolVersions?: Record<string, string>;
}

export interface OnboardingPreset {
  name: string;
  displayName: string;
  description: string;
  buildType: string;
  defines: string[];
  definesDetail?: Array<{ name: string; value: string }>;
  scanPath?: string;
  evidencePath?: string;
  scan: ProjectScan;
  evidenceSummary?: Record<string, unknown>;
  stats?: Record<string, unknown>;
  summary?: Record<string, unknown>;
}

export interface OnboardingDemo {
  schemaVersion: string;
  generatedAt: string;
  project: { name?: string; displayName?: string; description?: string; sourceDir?: string };
  sourceRoot: string;
  presets: OnboardingPreset[];
}

export interface HandoffSite {
  id?: string;
  uid?: string;
  file: string;
  symbol: string;
  line: number;
  anchorLine?: number;
  evidence: string;
  rawValue?: string;
  tag?: string;
  titleHint?: string;
  titleHintOrigin?: string;
}

export interface DispositionOption {
  disposition?: string;
  value?: string;
  id?: string;
  label?: string;
  dispositionLabel?: string;
  name?: string;
  exportable?: boolean;
  description?: string;
  help?: string;
  meaning?: string;
  [key: string]: unknown;
}

export interface HandoffReview {
  disposition?: string | null;
  dispositionLabel?: string | null;
  reviewed?: boolean;
  exportable?: boolean;
  note?: string | null;
  reviewer?: string | null;
  dispositions?: DispositionOption[];
  [key: string]: unknown;
}

export interface HandoffItem {
  id: string;
  kind: string;
  kindLabel?: string;
  title?: string;
  titleHint?: string;
  titleHintOrigin?: string;
  summary?: string;
  reason?: string;
  recommendedAction?: string;
  suggestedAction?: string;
  priority?: string;
  status?: string;
  statusLabel?: string;
  review?: HandoffReview;
  sites?: HandoffSite[];
  siteCount?: number;
  [key: string]: unknown;
}

export interface DoorsHandoff {
  schema: string;
  generatedAt: string;
  project: Record<string, unknown>;
  scope: {
    config?: string;
    preset?: string;
    targets?: string[] | unknown[];
    includedSources?: Array<string | ScanSource>;
    excludedSources?: Array<string | ScanSource>;
    [key: string]: unknown;
  };
  counts: Record<string, number | unknown>;
  doorsSnapshot?: {
    modules?: string[];
    targetModuleForCandidates?: string;
    snapshots?: Array<Record<string, unknown>>;
    [key: string]: unknown;
  };
  review?: {
    dispositions?: DispositionOption[];
    defaultDisposition?: string;
    defaultDispositionLabel?: string;
    exportableValues?: string[];
    exportRule?: string;
    localUiNote?: string;
    [key: string]: unknown;
  };
  items: HandoffItem[];
  candidates: Array<Record<string, unknown>>;
  instructions: Record<string, unknown>;
  [key: string]: unknown;
}

/**
 * Legacy, non-default ADM onboarding reference fixtures.
 *
 * These snapshots are consumed only by the ProjectImport reference page. The
 * flagship default experience (Overview / Studio / Coverage / EvidenceReport /
 * Lineage) reads the platform self-managed trace model instead; nothing here
 * is used as the default project, and none of it is generated from the active
 * snapshot.
 */
export const ONBOARDING_LEGACY_ADM = true;
export const ONBOARDING_LEGACY_LABEL = '旧 ADM · 非默认参考';

export const onboardingDemo = demoRaw as unknown as OnboardingDemo;

export const HANDOFFS: Record<string, DoorsHandoff> = {
  'adm-core': coreRaw as unknown as DoorsHandoff,
  'adm-ext-diag': extRaw as unknown as DoorsHandoff,
  'adm-with-tests': testsRaw as unknown as DoorsHandoff,
};

export const HANDOFF_GUIDES: Record<string, string> = {
  'adm-core': coreGuide,
  'adm-ext-diag': extGuide,
  'adm-with-tests': testsGuide,
};
