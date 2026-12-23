import type { TraceModel } from '../types';
import { csvCell, csvFilenamePart, isDemoModel } from './model';

/**
 * CI verification (independent @verifies / test-result domain) adapter.
 *
 * The engine's `verification` block is optional and self-reported. This module
 * normalizes the raw block once per immutable snapshot (WeakMap cache), indexes
 * links, cases and per-requirement rollups, and never touches implementation
 * anchors, `covered`, `gaps` or `coveragePct`.
 *
 * Trust boundary:
 *  - Only `passed` cases count as passed.
 *  - A requirement is `passed` only when every mapped case passed.
 *  - Any failed/error case makes the requirement `failed`.
 *  - skipped / pending / unknown outcomes keep the requirement non-passing.
 *  - Mappings without a result are `not-run`; requirements without mappings are
 *    `unmapped`. Neither is a failure, and neither is a pass.
 *  - No display path treats an absent/uncollected report as 0% or green.
 */

export type VerificationOutcome =
  | 'passed'
  | 'failed'
  | 'pending'
  | 'skipped'
  | 'not-run'
  | 'unknown';

export type VerificationRequirementStatus =
  | 'passed'
  | 'failed'
  | 'pending'
  | 'not-run'
  | 'unmapped';

export type VerificationTone = 'passed' | 'failed' | 'pending' | 'skipped' | 'neutral';

export interface VerificationRunInfo {
  schemaVersion: string;
  source: string;
  workflow: string;
  repository: string;
  commit: string;
  ref: string;
  runId: string;
  runAttempt: string;
  job: string;
  runnerOs: string;
  pythonVersion: string;
  producer: string;
  reportedAt: string;
  note: string;
  url: string;
  reportSha256: string;
  junitSha256: string;
  metadataSha256: string;
  sourceDigest: string;
  hasValue: boolean;
}

export type VerificationOverallStatus = 'passed' | 'failed' | 'incomplete' | 'no-tests' | 'not-collected' | 'unknown';

export interface VerificationMappedTest {
  key: string;
  requirementId: string;
  testId: string;
  name: string;
  outcome: VerificationOutcome;
  rawStatus: string;
  durationMs: number | null;
  message: string;
  messageTruncated: boolean;
  /** `case` = result carries a direct requirement mapping; `link` / `link+case` = static @verifies link. */
  mappedBy: 'case' | 'link' | 'link+case';
}

export interface NormalizedCase {
  key: string;
  testId: string;
  name: string;
  outcome: VerificationOutcome;
  rawStatus: string;
  durationMs: number | null;
  message: string;
  messageTruncated: boolean;
  requirementIds: string[];
  joinKeys: string[];
}

export interface NormalizedLink {
  requirementId: string;
  testId: string;
  name: string;
  file: string;
  line: number | null;
  raw: string;
  joinKeys: string[];
}

export interface RequirementVerification {
  requirementId: string;
  status: VerificationRequirementStatus;
  tests: VerificationMappedTest[];
  total: number;
  passed: number;
  failed: number;
  pending: number;
  skipped: number;
  notRun: number;
  unknown: number;
  /** True when the status came from an engine summary but no per-case detail matched. */
  summaryOnly: boolean;
}

export interface VerificationIndex {
  state: 'collected' | 'not-collected';
  collected: boolean;
  /** True when the snapshot carries a `verification` block, even if it is only static links. */
  present: boolean;
  /** Engine `summary.status`: overall run verdict; never used as a requirement pass rate. */
  overallStatus: VerificationOverallStatus;
  run: VerificationRunInfo;
  summary: {
    totalRequirements: number;
    mappedRequirements: number;
    passed: number;
    failed: number;
    pending: number;
    notRun: number;
    unmapped: number;
    passedRequirements: string[];
    failedRequirements: string[];
    pendingRequirements: string[];
    notRunRequirements: string[];
    unmappedRequirements: string[];
    /** Pending requirements whose mapped tests all lack a result (linked but not run). */
    pendingNotRun: number;
    /** Pending requirements with at least one skipped case (and no failure). */
    pendingSkipped: number;
    casesTotal: number;
    casesPassed: number;
    casesFailed: number;
    casesError: number;
    casesSkipped: number;
    casesUnknown: number;
    mappedCases: number;
    unmappedCases: number;
    linksTotal: number;
    orphanLinks: number;
  };
  /** O(1) rollup for every requirement defined in the snapshot. */
  byRequirement: Map<string, RequirementVerification>;
  cases: NormalizedCase[];
  links: NormalizedLink[];
  unmappedCases: NormalizedCase[];
  orphanLinks: NormalizedLink[];
}

export const VERIFICATION_MESSAGE_LIMIT = 600;

type RawRecord = Record<string, unknown>;

function isRecord(value: unknown): value is RawRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function str(value: unknown): string {
  if (typeof value === 'string') return value.trim();
  if (typeof value === 'number' && Number.isFinite(value)) return String(value);
  return '';
}

function firstStr(record: RawRecord, keys: string[]): string {
  for (const key of keys) {
    const value = str(record[key]);
    if (value) return value;
  }
  return '';
}

/** Text may be a plain string or a structured error object such as `{ message }`. */
function textValue(value: unknown): string {
  const direct = str(value);
  if (direct) return direct;
  if (isRecord(value)) {
    return firstStr(value, ['message', 'detail', 'reason', 'text', 'summary', 'description', 'error']);
  }
  return '';
}

function firstText(record: RawRecord, keys: string[]): string {
  for (const key of keys) {
    const value = textValue(record[key]);
    if (value) return value;
  }
  return '';
}

function numberValue(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value.trim());
    if (Number.isFinite(parsed)) return parsed;
  }
  return null;
}

function normalizeToken(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replace(/[\s_]+/g, '-');
}

export function normalizeVerificationOutcome(rawStatus: string): VerificationOutcome {
  const token = normalizeToken(rawStatus);
  if (!token) return 'unknown';
  if (['passed', 'pass', 'passing', 'success', 'succeeded', 'successful', 'ok', 'green'].includes(token)) return 'passed';
  if (
    [
      'failed', 'fail', 'failure', 'error', 'errored', 'broken', 'timedout', 'timed-out', 'timeout',
      'red', 'crashed', 'unexpected', 'invalid',
    ].includes(token)
  ) {
    return 'failed';
  }
  if (['skipped', 'skip', 'disabled', 'ignored', 'excluded', 'not-applicable', 'notapplicable', 'na', 'n/a'].includes(token)) {
    return 'skipped';
  }
  if (['pending', 'running', 'queued', 'in-progress', 'waiting', 'blocked', 'partial', 'incomplete'].includes(token)) {
    return 'pending';
  }
  if (
    ['not-run', 'notrun', 'unrun', 'not-executed', 'unexecuted', 'not-tested', 'missing', 'absent', 'no-result', 'none'].includes(token)
  ) {
    return 'not-run';
  }
  return 'unknown';
}

export function normalizeRequirementStatus(value: unknown): VerificationRequirementStatus | null {
  if (typeof value !== 'string') return null;
  const token = normalizeToken(value);
  if (!token) return null;
  if (['passed', 'pass', 'passing', 'success', 'succeeded', 'ok', 'green'].includes(token)) return 'passed';
  if (['failed', 'fail', 'failure', 'error', 'errored', 'broken', 'red', 'timeout', 'timed-out'].includes(token)) return 'failed';
  if (['pending', 'skipped', 'skip', 'incomplete', 'partial', 'blocked', 'amber', 'running', 'queued'].includes(token)) return 'pending';
  if (['not-run', 'notrun', 'unrun', 'not-executed', 'unexecuted', 'missing', 'absent', 'no-result'].includes(token)) return 'not-run';
  if (
    ['unmapped', 'unverified', 'not-mapped', 'no-tests', 'no-test', 'no-verification', 'not-collected', 'uncollected', 'not-applicable'].includes(token)
  ) {
    return 'unmapped';
  }
  return null;
}

const OUTCOME_LABEL: Record<VerificationOutcome, string> = {
  passed: '通过',
  failed: '失败',
  pending: '待定',
  skipped: '已跳过',
  'not-run': '未运行',
  unknown: '状态未知',
};

const REQUIREMENT_STATUS_LABEL: Record<VerificationRequirementStatus, string> = {
  passed: 'CI 用例通过',
  failed: 'CI 用例失败',
  pending: '待验证',
  'not-run': '未运行',
  unmapped: '未映射测试',
};

export function verificationOutcomeLabel(outcome: VerificationOutcome): string {
  return OUTCOME_LABEL[outcome];
}

export function verificationRequirementLabel(status: VerificationRequirementStatus): string {
  return REQUIREMENT_STATUS_LABEL[status];
}

export function verificationTone(status: VerificationRequirementStatus | VerificationOutcome | 'uncollected'): VerificationTone {
  switch (status) {
    case 'passed':
      return 'passed';
    case 'failed':
      return 'failed';
    case 'pending':
      return 'pending';
    case 'skipped':
      return 'skipped';
    default:
      return 'neutral';
  }
}

/** Only http(s) URLs are ever rendered as links (report data is untrusted text). */
export function safeVerificationUrl(value: string): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.toString() : null;
  } catch {
    return null;
  }
}

function boundedMessage(value: unknown): { message: string; truncated: boolean } {
  const message = textValue(value);
  if (message.length <= VERIFICATION_MESSAGE_LIMIT) return { message, truncated: false };
  return { message: `${message.slice(0, VERIFICATION_MESSAGE_LIMIT).trimEnd()}…`, truncated: true };
}

function readDuration(record: RawRecord): number | null {
  for (const key of ['durationMs', 'duration_ms', 'elapsedMs', 'elapsed_ms', 'timeMs', 'time_ms']) {
    const value = numberValue(record[key]);
    if (value !== null) return Math.max(0, value);
  }
  for (const key of ['durationSeconds', 'duration_seconds', 'durationSec', 'duration_sec', 'duration', 'elapsed', 'time', 'seconds']) {
    const raw = record[key];
    const numeric = numberValue(raw);
    if (numeric !== null) {
      // Engine schema uses `durationSeconds`. A bare `time` in JUnit XML is also
      // seconds; `duration`/`elapsed` without a unit are treated as milliseconds.
      return Math.max(0, key === 'time' || key === 'seconds' || /sec/i.test(key) ? numeric * 1000 : numeric);
    }
    if (typeof raw === 'string') {
      const match = /^(\d+(?:\.\d+)?)\s*(ms|s|m|min)?$/i.exec(raw.trim());
      if (match) {
        const amount = Number(match[1]);
        const unit = (match[2] ?? '').toLowerCase();
        const factor = unit === 's' ? 1000 : unit === 'm' || unit === 'min' ? 60000 : 1;
        return Math.max(0, amount * factor);
      }
    }
  }
  return null;
}

function collectIds(record: RawRecord, keys: string[]): string[] {
  const out: string[] = [];
  const push = (value: unknown) => {
    const direct = str(value);
    if (direct) {
      if (!out.includes(direct)) out.push(direct);
      return;
    }
    if (isRecord(value)) {
      const nested = firstStr(value, ['requirementId', 'requirement_id', 'llrId', 'llr_id', 'id', 'target']);
      if (nested && !out.includes(nested)) out.push(nested);
      return;
    }
    if (Array.isArray(value)) {
      for (const item of value) push(item);
    }
  };
  for (const key of keys) {
    if (key in record) push(record[key]);
  }
  return out;
}

function joinKey(value: string): string {
  return value.trim().toLowerCase();
}

function uniqueKeys(values: string[]): string[] {
  const out: string[] = [];
  for (const value of values) {
    const key = joinKey(value);
    if (key && !out.includes(key)) out.push(key);
  }
  return out;
}

function normalizeRun(rawRoot: RawRecord): VerificationRunInfo {
  const rawRun = rawRoot.run;
  const run: RawRecord = isRecord(rawRun) ? rawRun : {};
  const rootFallback = rawRun === undefined || rawRun === null ? rawRoot : {};
  const source =
    firstStr(run, ['source', 'kind', 'provider', 'type', 'mode', 'origin', 'tool', 'system', 'producer']) ||
    str(rawRun) ||
    firstStr(rootFallback, ['source', 'runSource', 'reportedBy', 'provider', 'producer']);
  const info: VerificationRunInfo = {
    schemaVersion: firstStr(run, ['schemaVersion', 'schema_version']),
    source,
    workflow: firstStr(run, ['workflow', 'workflowName', 'workflow_name', 'pipeline', 'job', 'jobName', 'job_name']),
    repository: firstStr(run, ['repository', 'repo', 'project', 'repositoryFullName']) || firstStr(rootFallback, ['repository', 'repo', 'project']),
    commit: firstStr(run, ['commit', 'commitSha', 'commit_sha', 'sha', 'headSha', 'head_sha', 'revision', 'gitCommit']) || firstStr(rootFallback, ['commit', 'commitSha', 'sha']),
    ref: firstStr(run, ['ref', 'branch', 'gitRef', 'headRef', 'git_ref']),
    runId: firstStr(run, ['runId', 'run_id', 'buildId', 'build_id', 'number', 'id']),
    runAttempt: firstStr(run, ['runAttempt', 'run_attempt', 'attempt']),
    job: firstStr(run, ['job', 'jobName', 'job_name']),
    runnerOs: firstStr(run, ['runnerOs', 'runner_os', 'os']),
    pythonVersion: firstStr(run, ['pythonVersion', 'python_version']),
    producer: firstStr(run, ['producer', 'reporter', 'reportedBy', 'reported_by', 'author', 'actor', 'uploadedBy', 'uploaded_by', 'sender', 'generatedBy']),
    reportedAt: firstStr(run, ['generatedAt', 'generated_at', 'reportedAt', 'reported_at', 'timestamp', 'completedAt', 'completed_at', 'createdAt', 'created_at', 'date']),
    note: firstText(run, ['note', 'notes', 'disclaimer', 'trustBoundary', 'trust_boundary', 'caveat', 'boundary', 'message', 'description']),
    url: firstStr(run, ['url', 'htmlUrl', 'html_url', 'webUrl', 'web_url', 'runUrl', 'run_url', 'link']),
    reportSha256: firstStr(run, ['reportSha256', 'report_sha256']),
    junitSha256: firstStr(run, ['junitSha256', 'junit_sha256']),
    metadataSha256: firstStr(run, ['metadataSha256', 'metadata_sha256']),
    sourceDigest: firstStr(run, ['sourceDigest', 'source_digest']),
    hasValue: false,
  };
  info.hasValue = Object.entries(info).some(([key, value]) => key !== 'hasValue' && typeof value === 'string' && value.length > 0);
  return info;
}

interface RawCase {
  key: string;
  testId: string;
  name: string;
  outcome: VerificationOutcome;
  rawStatus: string;
  durationMs: number | null;
  message: string;
  messageTruncated: boolean;
  requirementIds: string[];
  joinKeys: string[];
}

function collectRawCases(raw: RawRecord): RawRecord[] {
  for (const key of ['cases', 'testCases', 'results', 'caseResults']) {
    const value = raw[key];
    if (Array.isArray(value)) return value.filter(isRecord);
  }
  return [];
}

function normalizeCases(raw: RawRecord): RawCase[] {
  const out: RawCase[] = [];
  const seen = new Set<string>();
  for (const [index, entry] of collectRawCases(raw).entries()) {
    const testId =
      firstStr(entry, ['testId', 'test_id', 'caseId', 'case_id', 'templateKey', 'templateId', 'fullName', 'full_name', 'name', 'title', 'id']) ||
      `case-${index + 1}`;
    const name = firstStr(entry, ['name', 'title', 'fullName', 'full_name', 'testName', 'displayName', 'testId', 'test_id', 'caseId', 'case_id']) || testId;
    let rawStatus = firstStr(entry, ['status', 'outcome', 'result', 'state', 'verdict', 'conclusion']);
    if (!rawStatus) {
      if (entry.passed === true) rawStatus = 'passed';
      else if (entry.failed === true || entry.error === true) rawStatus = 'failed';
      else if (entry.skipped === true) rawStatus = 'skipped';
      else if (entry.pending === true) rawStatus = 'pending';
    }
    const outcome = normalizeVerificationOutcome(rawStatus);
    const durationMs = readDuration(entry);
    const bounded = boundedMessage(
      firstText(entry, ['message', 'failureMessage', 'failure_message', 'errorMessage', 'error_message', 'error', 'details', 'detail', 'systemOut', 'systemErr', 'failure', 'reason']),
    );
    const requirementIds = collectIds(entry, [
      'requirementIds', 'requirement_ids', 'requirements', 'requirementId', 'requirement_id',
      'llrId', 'llrIds', 'verifies', 'mappedRequirements', 'covers', 'verificationRequirementIds',
    ]);
    const joinKeys = uniqueKeys([
      testId,
      name,
      firstStr(entry, ['caseId', 'case_id']),
      firstStr(entry, ['testId', 'test_id']),
      firstStr(entry, ['templateKey', 'template_key']),
      firstStr(entry, ['templateId', 'template_id']),
      firstStr(entry, ['fullName', 'full_name']),
      firstStr(entry, ['testName', 'test_name']),
      firstStr(entry, ['id']),
    ]);
    const key = `${testId}::${name}::${index}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({
      key,
      testId,
      name,
      outcome,
      rawStatus: rawStatus || '',
      durationMs,
      message: bounded.message,
      messageTruncated: bounded.truncated,
      requirementIds,
      joinKeys,
    });
  }
  return out;
}

interface RawLinkEntry {
  requirementId: string;
  testId: string;
  name: string;
  file: string;
  line: number | null;
  raw: string;
  joinKeys: string[];
}

function normalizeLinks(raw: RawRecord): NormalizedLink[] {
  const rawLinks = raw.links;
  const entries: RawRecord[] = [];
  const mapEntries: Array<{ requirementId: string; test: unknown }> = [];
  if (Array.isArray(rawLinks)) {
    for (const item of rawLinks) if (isRecord(item)) entries.push(item);
  } else if (isRecord(rawLinks)) {
    for (const [requirementId, value] of Object.entries(rawLinks)) {
      if (Array.isArray(value)) for (const test of value) mapEntries.push({ requirementId, test });
      else mapEntries.push({ requirementId, test: value });
    }
  }

  const out: NormalizedLink[] = [];
  const pushLink = (entry: RawRecord, requirementId: string, overrideTestId?: string, overrideName?: string) => {
    const testId =
      overrideTestId ||
      firstStr(entry, ['testId', 'test_id', 'caseId', 'case_id', 'templateKey', 'template_key', 'templateId', 'template_id', 'testName', 'fullName', 'full_name', 'name', 'title', 'id']);
    const name =
      overrideName ||
      firstStr(entry, ['name', 'title', 'testName', 'test_name', 'fullName', 'full_name', 'displayName', 'symbol']) ||
      firstStr(entry, ['testId', 'test_id', 'caseId', 'case_id']);
    if (!testId && !name) return;
    const joinKeys = uniqueKeys([
      testId,
      name,
      overrideTestId ?? '',
      overrideName ?? '',
      firstStr(entry, ['testId', 'test_id']),
      firstStr(entry, ['caseId', 'case_id']),
      firstStr(entry, ['templateKey', 'template_key']),
      firstStr(entry, ['templateId', 'template_id']),
      firstStr(entry, ['testName', 'test_name']),
      firstStr(entry, ['fullName', 'full_name']),
      firstStr(entry, ['name', 'title']),
    ]);
    const lineNumber = numberValue(entry.line ?? entry.tagLine ?? entry.row);
    out.push({
      requirementId,
      testId: testId || name,
      name: name || testId,
      file: firstStr(entry, ['file', 'sourceFile', 'source_file', 'path']),
      line: lineNumber !== null && lineNumber > 0 ? Math.floor(lineNumber) : null,
      raw: firstText(entry, ['raw', 'annotation', 'evidence', 'rawValue', 'raw_value']),
      joinKeys,
    });
  };

  for (const entry of entries) {
    const requirementIds = collectIds(entry, [
      'requirementIds', 'requirement_ids', 'requirements', 'requirementId', 'requirement_id',
      'llrId', 'llrIds', 'llr_id', 'targetRequirementId', 'verifies', 'requirement', 'llr',
    ]);
    if (requirementIds.length === 0) continue;
    // A link record may bundle several test templates (`testIds` / `tests`).
    let bundled: unknown[] | null = null;
    for (const key of ['testIds', 'test_ids', 'tests', 'cases', 'testCases']) {
      if (Array.isArray(entry[key])) {
        bundled = entry[key] as unknown[];
        break;
      }
    }
    for (const requirementId of requirementIds) {
      if (bundled) {
        for (const item of bundled) {
          if (typeof item === 'string') pushLink(entry, requirementId, item, '');
          else if (isRecord(item)) pushLink({ ...entry, ...item }, requirementId);
        }
      } else {
        pushLink(entry, requirementId);
      }
    }
  }
  for (const [index, mapped] of mapEntries.entries()) {
    const requirementId = mapped.requirementId.trim();
    if (!requirementId) continue;
    if (typeof mapped.test === 'string') {
      pushLink({}, requirementId, mapped.test, '');
    } else if (isRecord(mapped.test)) {
      pushLink(mapped.test, requirementId);
    }
    void index;
  }
  return out;
}

function applyStatusGroup(
  target: Map<string, VerificationRequirementStatus>,
  value: unknown,
  groupStatus: VerificationRequirementStatus,
) {
  const items = Array.isArray(value) ? value : null;
  if (!items) return;
  for (const item of items) {
    const id =
      str(item) ||
      (isRecord(item) ? firstStr(item, ['requirementId', 'requirement_id', 'llrId', 'llr_id', 'id']) : '');
    if (!id) continue;
    const explicit = isRecord(item)
      ? normalizeRequirementStatus(item.status ?? item.verificationStatus ?? item.result ?? item.state)
      : null;
    // A summary list is authoritative for membership; a per-item status may refine it.
    const status = explicit ?? groupStatus;
    if (!target.has(id)) target.set(id, status);
  }
}

function applyStatusContainer(target: Map<string, VerificationRequirementStatus>, container: unknown) {
  if (Array.isArray(container)) {
    for (const item of container) {
      if (!isRecord(item)) continue;
      const id = firstStr(item, ['requirementId', 'requirement_id', 'llrId', 'llr_id', 'id']);
      const status = normalizeRequirementStatus(item.status ?? item.verificationStatus ?? item.verification_status ?? item.result ?? item.state);
      if (id && status && !target.has(id)) target.set(id, status);
    }
    return;
  }
  if (!isRecord(container)) return;
  for (const [id, value] of Object.entries(container)) {
    if (!id.trim()) continue;
    const status = isRecord(value)
      ? normalizeRequirementStatus(value.status ?? value.verificationStatus ?? value.verification_status ?? value.result ?? value.state)
      : normalizeRequirementStatus(value);
    if (status && !target.has(id)) target.set(id, status);
  }
}

function collectExplicitStatuses(raw: RawRecord): Map<string, VerificationRequirementStatus> {
  const explicit = new Map<string, VerificationRequirementStatus>();
  const summary = isRecord(raw.summary) ? raw.summary : {};
  const scopes: RawRecord[] = [raw, summary];

  for (const scope of scopes) {
    for (const key of ['requirements', 'requirementStatuses', 'requirementStatus', 'statusByRequirement', 'statuses', 'byRequirement']) {
      applyStatusContainer(explicit, scope[key]);
    }
    const groups: Array<[string[], VerificationRequirementStatus]> = [
      [['passedRequirements', 'passed_requirements', 'passedReqs', 'passed_requirement_ids'], 'passed'],
      [['failedRequirements', 'failed_requirements', 'failedReqs', 'failed_requirement_ids', 'erroredRequirements'], 'failed'],
      [['pendingRequirements', 'pending_requirements', 'pendingReqs', 'pending_requirement_ids', 'skippedRequirements', 'incompleteRequirements'], 'pending'],
      [['notRunRequirements', 'not_run_requirements', 'notRun', 'not_run', 'unrun', 'unrunRequirements', 'notExecutedRequirements', 'notRunReqs'], 'not-run'],
      [['unmappedRequirements', 'unmapped_requirements', 'unmapped', 'unverifiedRequirements', 'noVerificationRequirements'], 'unmapped'],
    ];
    for (const [keys, status] of groups) {
      for (const key of keys) {
        if (key in scope) applyStatusGroup(explicit, scope[key], status);
      }
    }
  }
  // `passed` / `failed` / `pending` may be arrays of requirement ids in some
  // producers, or plain counts. Only arrays carry per-requirement membership.
  for (const [key, status] of [['passed', 'passed'], ['failed', 'failed'], ['pending', 'pending'], ['notRun', 'not-run']] as const) {
    if (Array.isArray(summary[key])) applyStatusGroup(explicit, summary[key], status);
  }
  return explicit;
}

function emptyRun(): VerificationRunInfo {
  return {
    schemaVersion: '', source: '', workflow: '', repository: '', commit: '', ref: '', runId: '', runAttempt: '',
    job: '', runnerOs: '', pythonVersion: '', producer: '', reportedAt: '', note: '', url: '', reportSha256: '',
    junitSha256: '', metadataSha256: '', sourceDigest: '', hasValue: false,
  };
}

function emptySummary(totalRequirements: number): VerificationIndex['summary'] {
  return {
    totalRequirements,
    mappedRequirements: 0,
    passed: 0,
    failed: 0,
    pending: 0,
    notRun: 0,
    unmapped: totalRequirements,
    passedRequirements: [],
    failedRequirements: [],
    pendingRequirements: [],
    notRunRequirements: [],
    unmappedRequirements: [],
    pendingNotRun: 0,
    pendingSkipped: 0,
    casesTotal: 0,
    casesPassed: 0,
    casesFailed: 0,
    casesError: 0,
    casesSkipped: 0,
    casesUnknown: 0,
    mappedCases: 0,
    unmappedCases: 0,
    linksTotal: 0,
    orphanLinks: 0,
  };
}

function makeEmptyRequirement(requirementId: string): RequirementVerification {
  return {
    requirementId,
    status: 'unmapped',
    tests: [],
    total: 0,
    passed: 0,
    failed: 0,
    pending: 0,
    skipped: 0,
    notRun: 0,
    unknown: 0,
    summaryOnly: false,
  };
}

function emptyIndex(model: TraceModel): VerificationIndex {
  const byRequirement = new Map<string, RequirementVerification>();
  const summary = emptySummary(model.requirements.length);
  for (const requirement of model.requirements) {
    byRequirement.set(requirement.id, makeEmptyRequirement(requirement.id));
    summary.unmappedRequirements.push(requirement.id);
  }
  return {
    state: 'not-collected',
    collected: false,
    present: false,
    overallStatus: 'not-collected',
    run: emptyRun(),
    summary,
    byRequirement,
    cases: [],
    links: [],
    unmappedCases: [],
    orphanLinks: [],
  };
}

/**
 * A snapshot may carry static `@verifies` links while no CI run was collected.
 * Surface those declarations as mapped-but-not-run tests so Studio can show
 * them honestly, while every aggregate remains "not collected" (never a pass
 * or a 0% rate).
 */
function uncollectedIndex(model: TraceModel, raw: RawRecord | null, rawStatus = ''): VerificationIndex {
  const index = emptyIndex(model);
  if (!raw) return index;
  const hasVerificationShape = Boolean(
    rawStatus ||
      firstStr(raw, ['schemaVersion', 'schema_version', 'collectionStatus']) ||
      Array.isArray(raw.links) ||
      Array.isArray(raw.cases) ||
      isRecord(raw.summary) ||
      raw.run != null,
  );
  if (!hasVerificationShape) return index;
  index.present = true;
  index.overallStatus = 'not-collected';
  const links = normalizeLinks(raw);
  const definedIds = new Set(model.requirements.map((requirement) => requirement.id));
  index.links = links;
  for (const link of links) {
    if (!definedIds.has(link.requirementId)) {
      index.orphanLinks.push(link);
      continue;
    }
    const record = index.byRequirement.get(link.requirementId);
    if (!record) continue;
    const key = `link:${link.testId}:${link.name}`;
    if (record.tests.some((test) => test.key === key)) continue;
    record.tests.push({
      key,
      requirementId: link.requirementId,
      testId: link.testId,
      name: link.name,
      outcome: 'not-run',
      rawStatus: 'not-run',
      durationMs: null,
      message: '',
      messageTruncated: false,
      mappedBy: 'link',
    });
    record.total += 1;
    record.notRun += 1;
  }
  for (const record of index.byRequirement.values()) {
    record.tests.sort((a, b) => a.name.localeCompare(b.name) || a.testId.localeCompare(b.testId));
    if (record.tests.length > 0) record.status = 'not-run';
  }
  index.summary.linksTotal = links.length;
  index.summary.orphanLinks = index.orphanLinks.length;
  return index;
}

function normalizeOverallStatus(value: unknown): VerificationOverallStatus {
  const token = normalizeToken(str(value));
  if (token === 'passed' || token === 'failed' || token === 'incomplete' || token === 'no-tests' || token === 'not-collected') {
    return token;
  }
  return 'unknown';
}

function buildIndex(model: TraceModel): VerificationIndex {
  const candidate = (model as { verification?: unknown }).verification;
  if (!isRecord(candidate)) return emptyIndex(model);

  const rawStatus = normalizeToken(firstStr(candidate, ['status', 'collectionStatus', 'state']));
  const hasData =
    Array.isArray(candidate.cases) ||
    Array.isArray(candidate.links) ||
    isRecord(candidate.summary);
  const collected =
    typeof candidate.collected === 'boolean'
      ? candidate.collected
      : rawStatus
        ? rawStatus === 'collected' || rawStatus === 'complete' || rawStatus === 'available' || rawStatus === 'ready'
        : hasData;
  const raw = candidate as RawRecord;
  if (!collected) return uncollectedIndex(model, raw, rawStatus);

  const cases = normalizeCases(raw);
  const links = normalizeLinks(raw);
  const definedIds = new Set(model.requirements.map((requirement) => requirement.id));

  // Index cases by every identity a link may legitimately carry.
  const casesByKey = new Map<string, NormalizedCase[]>();
  for (const item of cases) {
    for (const key of item.joinKeys) {
      const bucket = casesByKey.get(key);
      if (bucket) {
        if (!bucket.includes(item)) bucket.push(item);
      } else {
        casesByKey.set(key, [item]);
      }
    }
  }

  const perRequirement = new Map<string, Map<string, VerificationMappedTest>>();
  const mappedCaseKeys = new Set<string>();
  const orphanLinks: NormalizedLink[] = [];

  const addMappedTest = (requirementId: string, test: VerificationMappedTest) => {
    if (!definedIds.has(requirementId)) return;
    let bucket = perRequirement.get(requirementId);
    if (!bucket) {
      bucket = new Map<string, VerificationMappedTest>();
      perRequirement.set(requirementId, bucket);
    }
    const previous = bucket.get(test.key);
    if (!previous) {
      bucket.set(test.key, test);
      return;
    }
    // Prefer real case details over a link-only placeholder and keep both origins visible.
    if (previous.mappedBy === 'link' && test.mappedBy !== 'link') bucket.set(test.key, test);
    else if (previous.mappedBy !== 'link' && test.mappedBy === 'link') bucket.set(test.key, { ...previous, mappedBy: 'link+case' });
    else if (previous.mappedBy !== 'link+case' && test.mappedBy !== previous.mappedBy) {
      bucket.set(test.key, { ...previous, mappedBy: 'link+case' });
    }
  };

  // 1) Cases that carry their own requirement ids (if the producer emits them).
  for (const item of cases) {
    for (const requirementId of item.requirementIds) {
      if (!definedIds.has(requirementId)) continue;
      mappedCaseKeys.add(item.key);
      addMappedTest(requirementId, {
        key: item.key,
        requirementId,
        testId: item.testId,
        name: item.name,
        outcome: item.outcome,
        rawStatus: item.rawStatus,
        durationMs: item.durationMs,
        message: item.message,
        messageTruncated: item.messageTruncated,
        mappedBy: 'case',
      });
    }
  }
  // 2) Static @verifies links joined to cases by testId / name / template keys.
  for (const link of links) {
    if (!definedIds.has(link.requirementId)) {
      orphanLinks.push(link);
      continue;
    }
    const matches: NormalizedCase[] = [];
    for (const key of link.joinKeys) {
      for (const item of casesByKey.get(key) ?? []) {
        if (!matches.includes(item)) matches.push(item);
      }
    }
    if (matches.length === 0) {
      const key = `link:${link.testId}:${link.name}`;
      addMappedTest(link.requirementId, {
        key,
        requirementId: link.requirementId,
        testId: link.testId,
        name: link.name,
        outcome: 'not-run',
        rawStatus: 'not-run',
        durationMs: null,
        message: '',
        messageTruncated: false,
        mappedBy: 'link',
      });
      continue;
    }
    for (const item of matches) {
      mappedCaseKeys.add(item.key);
      addMappedTest(link.requirementId, {
        key: item.key,
        requirementId: link.requirementId,
        testId: item.testId,
        name: item.name,
        outcome: item.outcome,
        rawStatus: item.rawStatus,
        durationMs: item.durationMs,
        message: item.message,
        messageTruncated: item.messageTruncated,
        mappedBy: 'link+case',
      });
    }
  }

  const explicit = collectExplicitStatuses(raw);
  const byRequirement = new Map<string, RequirementVerification>();
  const passedRequirements: string[] = [];
  const failedRequirements: string[] = [];
  const pendingRequirements: string[] = [];
  const notRunRequirements: string[] = [];
  const unmappedRequirements: string[] = [];

  const OUTCOME_ORDER: Record<VerificationOutcome, number> = {
    failed: 0,
    pending: 1,
    skipped: 2,
    unknown: 3,
    'not-run': 4,
    passed: 5,
  };

  for (const requirement of model.requirements) {
    const tests = Array.from(perRequirement.get(requirement.id)?.values() ?? []).sort(
      (a, b) =>
        OUTCOME_ORDER[a.outcome] - OUTCOME_ORDER[b.outcome] ||
        a.name.localeCompare(b.name) ||
        a.testId.localeCompare(b.testId) ||
        a.key.localeCompare(b.key),
    );
    let passed = 0;
    let failed = 0;
    let pending = 0;
    let skipped = 0;
    let notRun = 0;
    let unknown = 0;
    for (const test of tests) {
      if (test.outcome === 'passed') passed += 1;
      else if (test.outcome === 'failed') failed += 1;
      else if (test.outcome === 'pending') pending += 1;
      else if (test.outcome === 'skipped') skipped += 1;
      else if (test.outcome === 'not-run') notRun += 1;
      else unknown += 1;
    }
    let derived: VerificationRequirementStatus;
    if (failed > 0) derived = 'failed';
    else if (pending > 0 || skipped > 0 || unknown > 0) derived = 'pending';
    else if (notRun > 0) derived = 'not-run';
    else if (passed > 0) derived = 'passed';
    else derived = 'unmapped';

    const reported = explicit.get(requirement.id);
    // Engine summary arrays are authoritative for the per-requirement verdict.
    // Only guard against ever turning a non-passing run into a pass.
    let status: VerificationRequirementStatus;
    if (reported) {
      status = reported;
      if (derived === 'failed') status = 'failed';
      else if (reported === 'passed' && derived !== 'passed' && derived !== 'unmapped') status = 'pending';
      else if (reported === 'failed') status = 'failed';
      else if (reported === 'unmapped' && derived !== 'unmapped') status = derived;
    } else {
      status = derived;
    }

    const summaryOnly = tests.length === 0 && Boolean(reported) && status !== 'unmapped';
    const record: RequirementVerification = {
      requirementId: requirement.id,
      status,
      tests,
      total: tests.length,
      passed,
      failed,
      pending,
      skipped,
      notRun,
      unknown,
      summaryOnly,
    };
    byRequirement.set(requirement.id, record);
    if (status === 'passed') passedRequirements.push(requirement.id);
    else if (status === 'failed') failedRequirements.push(requirement.id);
    else if (status === 'pending') pendingRequirements.push(requirement.id);
    else if (status === 'not-run') notRunRequirements.push(requirement.id);
    else unmappedRequirements.push(requirement.id);
  }

  let casesPassed = 0;
  let casesFailed = 0;
  let casesError = 0;
  let casesSkipped = 0;
  let casesUnknown = 0;
  for (const item of cases) {
    if (item.outcome === 'passed') casesPassed += 1;
    else if (item.outcome === 'failed') {
      casesFailed += 1;
      if (normalizeToken(item.rawStatus) === 'error') casesError += 1;
    } else if (item.outcome === 'skipped') casesSkipped += 1;
    else if (item.outcome === 'unknown') casesUnknown += 1;
    // `pending` and `not-run` do not occur in the engine case statuses; they
    // remain non-passing if a future producer emits them.
  }
  const unmappedCases = cases.filter((item) => !mappedCaseKeys.has(item.key));
  let pendingNotRun = 0;
  let pendingSkipped = 0;
  for (const requirementId of pendingRequirements) {
    const record = byRequirement.get(requirementId);
    if (!record) continue;
    if (record.tests.length > 0 && record.tests.every((test) => test.outcome === 'not-run')) pendingNotRun += 1;
    else if (record.tests.some((test) => test.outcome === 'skipped')) pendingSkipped += 1;
  }
  const summaryRecord = isRecord(raw.summary) ? raw.summary : {};
  const mappedRequirementsCount =
    passedRequirements.length + failedRequirements.length + pendingRequirements.length + notRunRequirements.length;
  let overallStatus = normalizeOverallStatus(summaryRecord.status);
  if (overallStatus === 'unknown') {
    // Fallback for producers that omit summary.status: derive conservatively.
    if (failedRequirements.length > 0 || casesFailed > 0) overallStatus = 'failed';
    else if (mappedRequirementsCount === 0) overallStatus = 'no-tests';
    else if (pendingRequirements.length > 0 || notRunRequirements.length > 0) overallStatus = 'incomplete';
    else overallStatus = 'passed';
  }

  return {
    state: 'collected',
    collected: true,
    present: true,
    overallStatus,
    run: normalizeRun(raw),
    summary: {
      totalRequirements: model.requirements.length,
      mappedRequirements: mappedRequirementsCount,
      passed: passedRequirements.length,
      failed: failedRequirements.length,
      pending: pendingRequirements.length,
      notRun: notRunRequirements.length,
      unmapped: unmappedRequirements.length,
      passedRequirements,
      failedRequirements,
      pendingRequirements,
      notRunRequirements,
      unmappedRequirements,
      pendingNotRun,
      pendingSkipped,
      casesTotal: cases.length,
      casesPassed,
      casesFailed,
      casesError,
      casesSkipped,
      casesUnknown,
      mappedCases: mappedCaseKeys.size,
      unmappedCases: unmappedCases.length,
      linksTotal: links.length,
      orphanLinks: orphanLinks.length,
    },
    byRequirement,
    cases,
    links,
    unmappedCases,
    orphanLinks,
  };
}

const VERIFICATION_INDEX = new WeakMap<TraceModel, VerificationIndex>();

/** Cached O(1) verification lookup index; absent/invalid blocks mean "not collected". */
export function getVerificationIndex(model: TraceModel): VerificationIndex {
  const cached = VERIFICATION_INDEX.get(model);
  if (cached) return cached;
  const index = buildIndex(model);
  VERIFICATION_INDEX.set(model, index);
  return index;
}

/** Convenience for one requirement; callers must still check `collected`. */
export function getRequirementVerification(model: TraceModel, requirementId: string): RequirementVerification | undefined {
  return getVerificationIndex(model).byRequirement.get(requirementId);
}

/** Short display labels for the trust boundary shown beside every verification summary. */
export const VERIFICATION_TRUST_LINE =
  'CI 自报结果 · 未验证签发者、提交来源或测试独立性 · 仅代表所选运行中的用例状态 · 非 TQL-5，不代表需求验证充分或适航符合性';

export const VERIFICATION_TRUST_LINE_SHORT =
  'CI 自报结果，仅表示所选运行的用例状态；不验证签发者或独立性，非 TQL-5，不等同于需求已验证。';

export const VERIFICATION_CSV_NOTE = 'CI self-reported execution facts only; not independent verification, TQL-5 or certification';

/** Bound a case message for a compact UI cell without changing the underlying data. */
export function boundedVerificationMessage(message: string, limit = 280): { text: string; truncated: boolean } {
  if (message.length <= limit) return { text: message, truncated: false };
  return { text: `${message.slice(0, limit).trimEnd()}…`, truncated: true };
}

/** Format a millisecond duration compactly for test rows. */
export function formatVerificationDuration(durationMs: number | null): string {
  if (durationMs === null || !Number.isFinite(durationMs)) return '—';
  if (durationMs === 0) return '0 ms';
  if (durationMs < 1) return `${Math.round(durationMs * 1000)} µs`;
  if (durationMs < 1000) return `${Math.round(durationMs)} ms`;
  if (durationMs < 60000) {
    const seconds = durationMs / 1000;
    return `${seconds >= 10 ? Math.round(seconds) : seconds.toFixed(2).replace(/\.?0+$/, '')} s`;
  }
  const minutes = Math.floor(durationMs / 60000);
  const seconds = Math.round((durationMs % 60000) / 1000);
  return `${minutes} min ${seconds} s`;
}

/**
 * Optional, independent CI-verification CSV attachment. It is deliberately
 * separate from the 20-column traceability matrix, whose columns/rows stay
 * byte-for-byte unchanged. Case-level rows carry bounded messages and the
 * spreadsheet-formula guard from model.csvCell.
 */
export const VERIFICATION_CSV_HEADER = [
  'requirement_id',
  'requirement_title',
  'requirement_verification_status',
  'test_id',
  'test_name',
  'case_status',
  'duration_ms',
  'message',
  'note',
] as const;

export interface VerificationCsvResult {
  csv: string;
  rows: number;
}

export function buildVerificationCsv(model: TraceModel): VerificationCsvResult {
  const index = getVerificationIndex(model);
  const rows: Array<Array<string | number>> = [];
  if (index.collected) {
    for (const requirement of model.requirements) {
      const record = index.byRequirement.get(requirement.id);
      if (!record) continue;
      if (record.tests.length === 0) {
        const note =
          record.status === 'unmapped'
            ? `no @verifies mapping or matched CI result; ${VERIFICATION_CSV_NOTE}`
            : `status taken from verification summary; no per-case detail provided; ${VERIFICATION_CSV_NOTE}`;
        rows.push([
          requirement.id,
          requirement.title,
          record.status,
          '',
          '',
          '',
          '',
          '',
          note,
        ]);
        continue;
      }
      for (const test of record.tests) {
        rows.push([
          requirement.id,
          requirement.title,
          record.status,
          test.testId,
          test.name,
          test.outcome,
          test.durationMs === null ? '' : Math.round(test.durationMs * 1000) / 1000,
          test.message,
          `${VERIFICATION_CSV_NOTE}${test.messageTruncated ? '; message truncated for display/export' : ''}`,
        ]);
      }
    }
  }
  return {
    csv: [Array.from(VERIFICATION_CSV_HEADER), ...rows].map((row) => row.map((cell) => csvCell(cell)).join(',')).join('\r\n'),
    rows: rows.length,
  };
}

export function triggerVerificationCsvDownload(model: TraceModel): { filename: string; rows: number } | null {
  const index = getVerificationIndex(model);
  if (!index.collected) return null;
  const result = buildVerificationCsv(model);
  const baseline = csvFilenamePart(model.project.baseline);
  const prefix = isDemoModel(model) ? 'SSY-TraceWeave' : 'TraceWeave';
  const filename = `${prefix}_${baseline}_ci-verification.csv`;
  const blob = new Blob([`\uFEFF${result.csv}\r\n`], { type: 'text/csv;charset=utf-8' });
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
  return { filename, rows: result.rows };
}
