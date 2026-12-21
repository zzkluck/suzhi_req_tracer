import { createHash } from 'node:crypto';
import { readFileSync, statSync } from 'node:fs';
import * as path from 'node:path';
import { SUPPORTED_SCHEMA } from './types';
import type {
  CodeLocation,
  Gap,
  LoadedModel,
  ModelError,
  ModelLoadResult,
  Orphan,
  TraceModel,
  TraceStats,
} from './types';

/** Path shown in an error when no explicit candidate existed. */
export const AUTO_DISCOVERY_HINT = '.traceweave/trace-model.json';

export function missingModelError(attemptedPath?: string): ModelError {
  if (attemptedPath) {
    return {
      code: 'missing',
      path: attemptedPath,
      message: `找不到模型文件：${attemptedPath}。请检查设置 traceweave.modelPath，或运行离线引擎生成 trace-model.json。`,
    };
  }
  return {
    code: 'missing',
    message: `未找到模型文件。已检查设置 traceweave.modelPath（未设置）和工作区自动发现路径 ${AUTO_DISCOVERY_HINT}；请指定离线引擎最终产出的 trace-model.json。`,
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === 'string' && value.length > 0;
}

function isLineNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1;
}

function validateOptionalArray(root: Record<string, unknown>, key: string): string | undefined {
  if (root[key] !== undefined && !Array.isArray(root[key])) {
    return `${key} 必须是数组`;
  }
  return undefined;
}

function validateRequirement(value: unknown, index: number): string | undefined {
  if (!isRecord(value)) return `requirements[${index}] 必须是对象`;
  for (const key of ['id', 'title', 'text'] as const) {
    if (!isNonEmptyString(value[key])) return `requirements[${index}].${key} 必须是非空字符串`;
  }
  if (value.source !== undefined && !isRecord(value.source)) {
    return `requirements[${index}].source 必须是对象`;
  }
  return undefined;
}

const LOCATION_STRING_FIELDS = [
  'uid',
  'requirementId',
  'file',
  'symbol',
  'signature',
  'tag',
  'rawValue',
  'evidence',
  'status',
] as const;
const LOCATION_NUMBER_FIELDS = [
  'anchorLine',
  'commentStartLine',
  'commentEndLine',
  'endLine',
  'tagLine',
] as const;

function validateLocation(value: unknown, index: number): string | undefined {
  if (!isRecord(value)) return `codeLocations[${index}] 必须是对象`;
  for (const key of LOCATION_STRING_FIELDS) {
    if (!isNonEmptyString(value[key])) return `codeLocations[${index}].${key} 必须是非空字符串`;
  }
  for (const key of LOCATION_NUMBER_FIELDS) {
    if (!isLineNumber(value[key])) return `codeLocations[${index}].${key} 必须是 ≥ 1 的整数行号`;
  }
  const loc = value as unknown as CodeLocation;
  if (loc.anchorLine < loc.commentStartLine) {
    return `codeLocations[${index}].anchorLine 不能早于 commentStartLine`;
  }
  if (loc.tagLine < loc.commentStartLine || loc.tagLine > loc.commentEndLine) {
    return `codeLocations[${index}].tagLine 必须位于注释起止行内`;
  }
  return undefined;
}

function validateArray(
  root: Record<string, unknown>,
  key: string,
  validate: (value: unknown, index: number) => string | undefined,
): string | undefined {
  const optional = validateOptionalArray(root, key);
  if (optional) return optional;
  const value = root[key];
  if (value === undefined) return undefined;
  if (!Array.isArray(value)) return `${key} 必须是数组`;
  for (let i = 0; i < value.length; i += 1) {
    const problem = validate(value[i], i);
    if (problem) return problem;
  }
  return undefined;
}

/**
 * Validate the structural contract the UI relies on. Returns a readable reason
 * for the first violation, or null when the canonical shape is usable.
 */
export function findShapeProblem(root: Record<string, unknown>): string | null {
  if (!Array.isArray(root.requirements)) return 'requirements 必须是数组';
  if (!Array.isArray(root.codeLocations)) return 'codeLocations 必须是数组';
  for (let i = 0; i < root.requirements.length; i += 1) {
    const problem = validateRequirement(root.requirements[i], i);
    if (problem) return problem;
  }
  for (let i = 0; i < root.codeLocations.length; i += 1) {
    const problem = validateLocation(root.codeLocations[i], i);
    if (problem) return problem;
  }
  const issuesProblem = validateArray(root, 'issues', (value, i) => {
    if (!isRecord(value)) return `issues[${i}] 必须是对象`;
    return isNonEmptyString(value.message) ? undefined : `issues[${i}].message 必须是非空字符串`;
  });
  if (issuesProblem) return issuesProblem;
  const gapsProblem = validateArray(root, 'gaps', (value, i) => {
    if (!isRecord(value)) return `gaps[${i}] 必须是对象`;
    return isNonEmptyString(value.requirementId) ? undefined : `gaps[${i}].requirementId 必须是非空字符串`;
  });
  if (gapsProblem) return gapsProblem;
  const orphansProblem = validateArray(root, 'orphans', (value, i) => {
    if (!isRecord(value)) return `orphans[${i}] 必须是对象`;
    if (!isNonEmptyString(value.requirementId)) return `orphans[${i}].requirementId 必须是非空字符串`;
    if (!isNonEmptyString(value.file)) return `orphans[${i}].file 必须是非空字符串`;
    if (!isLineNumber(value.line)) return `orphans[${i}].line 必须是 ≥ 1 的整数`;
    return undefined;
  });
  if (orphansProblem) return orphansProblem;
  for (const key of ['project', 'sources', 'stats', 'codeContents', 'tool'] as const) {
    if (root[key] !== undefined && !isRecord(root[key])) return `${key} 必须是对象`;
  }
  if (root.codeContents !== undefined) {
    for (const [file, contents] of Object.entries(root.codeContents as Record<string, unknown>)) {
      if (typeof contents !== 'string') return `codeContents[${file}] 必须是字符串`;
    }
  }
  if (root.stats !== undefined) {
    for (const key of [
      'requirements',
      'covered',
      'gaps',
      'coveragePct',
      'validLocations',
      'orphanReferences',
      'totalAnnotations',
      'issues',
    ] as const) {
      const value = (root.stats as Record<string, unknown>)[key];
      if (value !== undefined && (typeof value !== 'number' || !Number.isFinite(value))) {
        return `stats.${key} 必须是有限数字`;
      }
    }
  }
  return null;
}

function asGaps(value: unknown): Gap[] {
  return Array.isArray(value) ? (value as Gap[]) : [];
}

function asOrphans(value: unknown): Orphan[] {
  return Array.isArray(value) ? (value as Orphan[]) : [];
}

/**
 * Parse and validate JSON text. Never throws: malformed JSON, unsupported
 * versions and broken shapes become typed errors with clear messages.
 */
export function parseModelText(text: string, label = '<memory>'): ModelLoadResult {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    return {
      ok: false,
      error: {
        code: 'invalid-json',
        path: label,
        detail,
        message: `无法解析 trace-model.json：JSON 格式损坏或不完整（${detail}）。请让离线引擎重新生成模型，或检查 traceweave.modelPath 是否指向了正确的 JSON。`,
      },
    };
  }
  if (!isRecord(parsed)) {
    return {
      ok: false,
      error: {
        code: 'invalid-shape',
        path: label,
        message: '模型结构无效：顶层必须是 JSON 对象。请确认这是离线引擎最终产出的 trace-model.json。',
      },
    };
  }
  if (parsed.schemaVersion !== SUPPORTED_SCHEMA) {
    const seen =
      parsed.schemaVersion === undefined ? '缺少 schemaVersion' : `收到 ${JSON.stringify(parsed.schemaVersion)}`;
    return {
      ok: false,
      error: {
        code: 'unsupported-schema',
        path: label,
        message: `不支持的模型版本：${seen}；此扩展仅支持 ${SUPPORTED_SCHEMA}。请升级扩展或让离线引擎输出受支持的 schema。`,
      },
    };
  }
  const problem = findShapeProblem(parsed);
  if (problem) {
    return {
      ok: false,
      error: {
        code: 'invalid-shape',
        path: label,
        message: `模型结构无效：${problem}。请确认这是离线引擎最终产出的 trace-model.json。`,
      },
    };
  }
  const model: TraceModel = {
    schemaVersion: SUPPORTED_SCHEMA,
    project: isRecord(parsed.project) ? parsed.project : {},
    generatedAt: typeof parsed.generatedAt === 'string' ? parsed.generatedAt : undefined,
    tool: isRecord(parsed.tool) ? parsed.tool : undefined,
    sources: isRecord(parsed.sources) ? parsed.sources : {},
    requirements: parsed.requirements as TraceModel['requirements'],
    codeLocations: parsed.codeLocations as CodeLocation[],
    issues: Array.isArray(parsed.issues) ? (parsed.issues as TraceModel['issues']) : [],
    gaps: asGaps(parsed.gaps),
    orphans: asOrphans(parsed.orphans),
    stats: isRecord(parsed.stats) ? (parsed.stats as Partial<TraceStats>) : undefined,
    codeContents: isRecord(parsed.codeContents) ? (parsed.codeContents as Record<string, string>) : {},
    demo: parsed.demo === true,
  };
  // LoadedModel fields are attached by loaders that have the raw bytes; text-only
  // parsing exposes a digest of the exact text for callers that need identity.
  return {
    ok: true,
    model,
    filePath: label,
    bytes: Buffer.byteLength(text, 'utf8'),
    digest: createHash('sha256').update(text, 'utf8').digest('hex'),
  };
}

/** Read one local canonical model file. Never throws. */
export function loadModelFile(filePath: string | undefined | null): ModelLoadResult {
  if (!filePath || !filePath.trim()) {
    return { ok: false, error: missingModelError() };
  }
  const abs = path.resolve(filePath);
  let bytes: Buffer;
  try {
    const stat = statSync(abs);
    if (!stat.isFile()) {
      return {
        ok: false,
        error: {
          code: 'unreadable',
          path: abs,
          message: `无法读取模型文件：${abs} 不是一个普通文件。请将 traceweave.modelPath 指向离线引擎产出的 trace-model.json。`,
        },
      };
    }
    bytes = readFileSync(abs);
  } catch (error) {
    const errno = error as NodeJS.ErrnoException;
    if (errno.code === 'ENOENT' || errno.code === 'ENOTDIR') {
      return { ok: false, error: missingModelError(abs) };
    }
    return {
      ok: false,
      error: {
        code: 'unreadable',
        path: abs,
        detail: errno.code,
        message: `无法读取模型文件：${abs}（${errno.code ?? '读取失败'}）。请检查路径、权限，以及 traceweave.modelPath 设置。`,
      },
    };
  }
  const parsed = parseModelText(bytes.toString('utf8'), abs);
  if (!parsed.ok) return parsed;
  const loaded: LoadedModel = {
    model: parsed.model,
    filePath: abs,
    bytes: bytes.byteLength,
    digest: createHash('sha256').update(bytes).digest('hex'),
  };
  return { ok: true, ...loaded };
}

/**
 * Expand a configured path. Relative values resolve against the first
 * workspace folder; `~/` expands to the user's home directory.
 */
export function resolveConfiguredPath(raw: string, workspaceFolders: string[], homeDir: string): string {
  let p = raw.trim();
  if (p === '~' || p.startsWith('~/')) p = path.join(homeDir, p.slice(1));
  if (!path.isAbsolute(p)) p = path.resolve(workspaceFolders[0] ?? process.cwd(), p);
  return path.resolve(p);
}

/**
 * Candidate directories for resolving model codeLocations[].file. Explicit
 * sourceRoot wins; otherwise the parent of `.traceweave`, the model directory
 * and finally workspace folders are tried in that order.
 */
export function getSourceBaseDirs(
  modelPath: string,
  configuredSourceRoot: string,
  workspaceFolders: string[],
  homeDir: string,
): string[] {
  const bases: string[] = [];
  const push = (dir: string): void => {
    const abs = path.resolve(dir);
    if (!bases.includes(abs)) bases.push(abs);
  };
  const modelDir = path.dirname(path.resolve(modelPath));
  const trimmedRoot = configuredSourceRoot.trim();
  if (trimmedRoot) push(resolveConfiguredPath(trimmedRoot, workspaceFolders, homeDir));
  if (path.basename(modelDir) === '.traceweave') push(path.dirname(modelDir));
  push(modelDir);
  for (const folder of workspaceFolders) push(folder);
  return bases;
}

/** Resolve a model-relative source file to an existing local file, if any. */
export function resolveSourceFileFromBases(relativeFile: string, baseDirs: string[]): string | undefined {
  if (!relativeFile.trim()) return undefined;
  const candidates = path.isAbsolute(relativeFile)
    ? [path.resolve(relativeFile)]
    : baseDirs.map((base) => path.resolve(base, relativeFile));
  for (const candidate of candidates) {
    try {
      if (statSync(candidate).isFile()) return candidate;
    } catch {
      // Try the next candidate directory.
    }
  }
  return undefined;
}

/**
 * Effective statistics. The final model's own stats object is authoritative;
 * fallbacks only keep the UI functional for a partial but valid model.
 */
export function getStats(model: TraceModel): TraceStats {
  const raw = model.stats ?? {};
  const linkedReqIds = new Set(
    model.codeLocations.filter((loc) => loc.status !== 'orphan').map((loc) => loc.requirementId),
  );
  const reqIds = new Set(model.requirements.map((req) => req.id));
  const fallbackCovered = model.requirements.filter((req) => linkedReqIds.has(req.id)).length;
  const fallbackOrphans = new Set<string>();
  for (const loc of model.codeLocations) {
    if (loc.status === 'orphan' || !reqIds.has(loc.requirementId)) fallbackOrphans.add(loc.requirementId);
  }
  for (const orphan of model.orphans) fallbackOrphans.add(orphan.requirementId);
  const numberOr = (value: number | undefined, fallback: number): number =>
    typeof value === 'number' && Number.isFinite(value) ? value : fallback;
  const requirements = numberOr(raw.requirements, model.requirements.length);
  const covered = numberOr(raw.covered, fallbackCovered);
  return {
    requirements,
    covered,
    gaps: numberOr(raw.gaps, Math.max(0, requirements - covered)),
    coveragePct: numberOr(
      raw.coveragePct,
      requirements > 0 ? Math.round((covered / requirements) * 1000) / 10 : 0,
    ),
    validLocations: numberOr(
      raw.validLocations,
      model.codeLocations.filter((loc) => loc.status !== 'orphan' && reqIds.has(loc.requirementId)).length,
    ),
    orphanReferences: numberOr(raw.orphanReferences, fallbackOrphans.size),
    totalAnnotations: numberOr(raw.totalAnnotations, model.codeLocations.length),
    issues: numberOr(raw.issues, model.issues.length),
  };
}
