/**
 * SSY TraceWeave — trace-model normalization.
 *
 * The engine contract is `traceweave/v1` (see README). Everything here is
 * defensive: missing or slightly different fields degrade to readable
 * defaults, never to a blank screen. All UI numbers are derived from the
 * normalized evidence arrays so the headline coverage can never disagree
 * with the lists the reviewer clicks through.
 */

export type Severity = 'critical' | 'major' | 'minor' | 'info';
export type RequirementStatus = 'covered' | 'gap';
export type LocationStatus = 'linked' | 'orphan';

export interface RawRequirement {
  id: string;
  title: string;
  text: string;
  module: string;
  moduleVersion: string;
  absoluteNumber: string;
  objectId: string;
  doorsStatus: string;
  modified: string;
  snapshotFile: string;
  row: number;
  raw: Record<string, unknown>;
}

export interface RawCodeLocation {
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
  status: LocationStatus;
  snippet?: string;
  raw: Record<string, unknown>;
}

export interface GapItem {
  id: string;
  requirementId: string;
  title: string;
  reason: string;
  severity: Severity;
  recommendation: string;
  impact: string;
  category: string;
  raw: Record<string, unknown>;
}

export interface OrphanItem {
  id: string;
  uid: string;
  requirementId: string;
  title: string;
  file: string;
  line: number;
  symbol: string;
  evidence: string;
  tag: string;
  rawValue: string;
  severity: Severity;
  recommendation: string;
  category: string;
  location?: RawCodeLocation;
  raw: Record<string, unknown>;
}

export interface IssueItem {
  id: string;
  title: string;
  detail: string;
  severity: Severity;
  kind: string;
  evidence: string;
  recommendation: string;
  requirementId: string;
  requirementIds: string[];
  file: string;
  line: number;
  raw: Record<string, unknown>;
}

export interface DoorsSnapshot {
  file: string;
  sha256: string;
  module: string;
  moduleVersion: string;
}

export interface CodeFileSource {
  file: string;
  sha256: string;
  language: string;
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

export interface TraceModel {
  schemaVersion: string;
  demo: boolean;
  project: {
    name: string;
    description: string;
    baseline: string;
    snapshotDate: string;
  };
  generatedAt: string;
  tool: { name: string; version: string };
  sources: { doorsSnapshots: DoorsSnapshot[]; codeFiles: CodeFileSource[] };
  requirements: RawRequirement[];
  codeLocations: RawCodeLocation[];
  codeContents: Record<string, string>;
  gaps: GapItem[];
  orphans: OrphanItem[];
  issues: IssueItem[];
  stats: TraceStats;
  raw: Record<string, unknown>;
}

export interface ModelIndex {
  reqById: Map<string, RawRequirement>;
  locationByUid: Map<string, RawCodeLocation>;
  locationsByReq: Map<string, RawCodeLocation[]>;
  linkedByReq: Map<string, RawCodeLocation[]>;
  firstLinkedByReq: Map<string, RawCodeLocation>;
  locationsByFile: Map<string, RawCodeLocation[]>;
  gapByReq: Map<string, GapItem>;
  orphanByUid: Map<string, OrphanItem>;
  orphansByReq: Map<string, OrphanItem[]>;
  issuesByReq: Map<string, IssueItem[]>;
  reqStatus: Map<string, RequirementStatus>;
  orphanLocations: RawCodeLocation[];
  linkedLocations: RawCodeLocation[];
  modules: Array<{ module: string; moduleVersion: string; total: number; covered: number; pct: number }>;
  totalFindings: number;
}

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v);

const asString = (v: unknown, fallback = ''): string => {
  if (typeof v === 'string') return v;
  if (typeof v === 'number' && Number.isFinite(v)) return String(v);
  if (typeof v === 'boolean') return String(v);
  return fallback;
};

const asNumber = (v: unknown, fallback = 0): number => {
  if (typeof v === 'number' && Number.isFinite(v)) return v;
  if (typeof v === 'string') {
    const n = Number(v);
    if (Number.isFinite(n)) return n;
  }
  return fallback;
};

const asRecord = (v: unknown): Record<string, unknown> => (isRecord(v) ? v : {});
const asArray = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

const pick = (obj: Record<string, unknown>, keys: string[], fallback: unknown = undefined): unknown => {
  for (const key of keys) {
    if (obj[key] !== undefined && obj[key] !== null && obj[key] !== '') return obj[key];
  }
  return fallback;
};

export const normalizeSeverity = (v: unknown, fallback: Severity = 'info'): Severity => {
  if (typeof v !== 'string') return fallback;
  const s = v.trim().toLowerCase();
  if (['critical', 'blocker', 'fatal', 'severe', '严重', '致命'].includes(s)) return 'critical';
  if (['major', 'high', 'error', '重要', '高', 'warning', 'warn'].includes(s)) return 'major';
  if (['minor', 'medium', 'moderate', '一般', '中', 'low'].includes(s)) return 'minor';
  if (['info', 'informational', 'note', 'hint', '提示', '信息'].includes(s)) return 'info';
  return fallback;
};

export const SEVERITY_LABEL: Record<Severity, string> = {
  critical: '严重',
  major: '重要',
  minor: '一般',
  info: '提示',
};

const GAP_REASON_TEXT: Record<string, string> = {
  'no-code-anchor':
    '扫描范围内的源代码中没有发现指向该需求的有效 @satisfies 锚点；该 LLR 存在于 DOORS 基线快照中，但没有任何可解析的代码标注为它提供追溯证据。',
  'no-requirement-text': 'DOORS 快照中的该需求对象缺少正文文本，无法核对需求内容与实现语义。',
  'source-missing': '生成模型时未能读取该需求对应的全部来源，证据范围不完整。',
};

/** Engine gap reasons may be short machine codes (e.g. "no-code-anchor"). Translate those for reviewers. */
function humanizeGapReason(rawReason: string, requirementId: string): string {
  const r = rawReason.trim();
  if (!r) {
    return `在扫描范围内未发现指向 ${requirementId || '该需求'} 的有效代码锚点。`;
  }
  const key = r.toLowerCase();
  if (GAP_REASON_TEXT[key]) return GAP_REASON_TEXT[key];
  if (/^(?:[a-z0-9]+[-_])*[a-z0-9]+$/i.test(r) && !/\s/.test(r)) {
    if (/no.*(?:code|anchor|trace)/i.test(r) || /missing/i.test(r)) return GAP_REASON_TEXT['no-code-anchor'];
    return `引擎将缺口原因标记为「${r}」，但该模型未附带进一步的自然语言说明；请结合 DOORS 对象与扫描范围人工确认。`;
  }
  return r;
}

const evidenceToText = (v: unknown): string => {
  if (v === null || v === undefined) return '';
  if (typeof v === 'string') return v;
  try {
    return JSON.stringify(v, null, 2);
  } catch {
    return String(v);
  }
};

const firstLlrToken = (v: unknown): string => {
  const s = asString(v);
  const m = s.match(/SSY-[A-Z0-9]+-\d+|[A-Z]{2,}[A-Z0-9]*-(?:LLR-)?\d+/i);
  return m ? m[0] : s;
};

const toLine = (v: unknown): number => Math.max(0, Math.round(asNumber(v, 0)));
const normalizePath = (v: unknown): string => asString(v).replace(/\\/g, '/').replace(/^\.\//, '');
const hashText = (s: string): string => s.slice(0, 12);

export function normalizeModel(input: unknown): TraceModel {
  const raw = asRecord(input);
  const project = asRecord(raw.project);
  const tool = asRecord(raw.tool);
  const rawSources = asRecord(raw.sources);
  const rawStats = asRecord(raw.stats);
  const explicitDemo =
    raw.demo === true ||
    raw.synthetic === true ||
    project.demo === true ||
    project.synthetic === true ||
    raw.demo === 'true';

  // ------------------------------------------------------------------ requirements
  const requirements: RawRequirement[] = [];
  const seenReqIds = new Set<string>();
  asArray(raw.requirements).forEach((item, index) => {
    const r = asRecord(item);
    let id = asString(pick(r, ['id', 'requirementId', 'llrId', 'label']), '');
    if (!id) id = `LLR-${String(index + 1).padStart(3, '0')}`;
    if (seenReqIds.has(id)) return;
    seenReqIds.add(id);
    const source = asRecord(pick(r, ['source', 'doors', 'provenance'], {}));
    requirements.push({
      id,
      title: asString(pick(r, ['title', 'name', 'summary']), id),
      text: asString(pick(r, ['text', 'requirement', 'description', 'statement', 'body']), ''),
      module: asString(
        pick(source, ['module', 'moduleName', 'doorsModule'], pick(r, ['module', 'moduleName'], '未标注模块')),
      ),
      moduleVersion: asString(
        pick(source, ['moduleVersion', 'version', 'moduleRevision'], pick(r, ['moduleVersion', 'version'], '')),
      ),
      absoluteNumber: asString(pick(source, ['absoluteNumber', 'absNumber', 'absoluteNo'], pick(r, ['absoluteNumber'], ''))),
      objectId: asString(pick(source, ['objectId', 'objectID', 'object_id'], pick(r, ['objectId'], ''))),
      doorsStatus: asString(pick(source, ['status', 'doorsStatus', 'objectStatus'], '')) || '未标注',
      modified: asString(pick(source, ['modified', 'lastModified', 'modifiedAt'], '')),
      snapshotFile: normalizePath(pick(source, ['file', 'snapshotFile'], '')),
      row: toLine(pick(source, ['row', 'line'], 0)),
      raw: r,
    });
  });

  // ------------------------------------------------------------------ code contents
  const codeContents: Record<string, string> = {};
  const rawContents = asRecord(raw.codeContents);
  for (const [k, v] of Object.entries(rawContents)) {
    if (typeof v === 'string') codeContents[normalizePath(k)] = v.replace(/\r\n/g, '\n');
  }
  const collectContents = (files: unknown) => {
    asArray(files).forEach((f) => {
      const rec = asRecord(f);
      const path = normalizePath(pick(rec, ['file', 'path', 'name'], ''));
      const content = pick(rec, ['content', 'source', 'text', 'code']);
      if (path && typeof content === 'string' && !(path in codeContents)) {
        codeContents[path] = content.replace(/\r\n/g, '\n');
      }
    });
  };
  collectContents(raw.codeFiles);
  collectContents(rawSources.codeFiles);
  collectContents(raw.sources);

  // ------------------------------------------------------------------ code locations
  const rawLocations = asArray(pick(raw, ['codeLocations', 'locations', 'annotations'], []));
  const codeLocations: RawCodeLocation[] = [];
  const seenUids = new Set<string>();
  rawLocations.forEach((item, index) => {
    const l = asRecord(item);
    const rawValue = asString(pick(l, ['rawValue', 'value', 'matchedValue', 'llrId', 'requirementId'], ''));
    let requirementId = asString(pick(l, ['requirementId', 'llrId', 'requirement', 'requirementID'], ''));
    if (!requirementId) requirementId = firstLlrToken(rawValue);
    const file = normalizePath(pick(l, ['file', 'path', 'sourceFile'], ''));
    const anchor = toLine(pick(l, ['anchorLine', 'line', 'anchor', 'signatureLine'], 0));
    const tagLine = toLine(pick(l, ['tagLine', 'annotationLine', 'markerLine'], anchor));
    let uid = asString(pick(l, ['uid', 'id', 'locationId', 'key'], ''));
    if (!uid || seenUids.has(uid)) uid = `loc-${String(index + 1).padStart(3, '0')}-${requirementId || 'x'}`;
    seenUids.add(uid);
    const linked = seenReqIds.has(requirementId);
    const statusRaw = asString(pick(l, ['status', 'resolution'], ''), '').toLowerCase();
    const status: LocationStatus =
      statusRaw === 'orphan' || statusRaw === 'unresolved' || (!statusRaw && !linked)
        ? 'orphan'
        : statusRaw === 'linked' || linked
          ? 'linked'
          : 'orphan';
    const snippetRaw = pick(l, ['snippet', 'sourceSnippet']);
    codeLocations.push({
      uid,
      requirementId,
      file,
      symbol: asString(pick(l, ['symbol', 'function', 'name', 'functionName'], ''), '未命名符号'),
      signature: asString(pick(l, ['signature', 'declaration'], ''), ''),
      anchorLine: anchor,
      commentStartLine: toLine(pick(l, ['commentStartLine', 'docStartLine', 'commentStart'], 0)),
      commentEndLine: toLine(pick(l, ['commentEndLine', 'docEndLine', 'commentEnd'], 0)),
      endLine: toLine(pick(l, ['endLine', 'functionEndLine', 'bodyEndLine'], 0)),
      tag: asString(l.tag, '@satisfies') || '@satisfies',
      tagLine,
      rawValue: rawValue || requirementId,
      evidence: evidenceToText(pick(l, ['evidence', 'detail', 'message'], '')),
      status,
      snippet: typeof snippetRaw === 'string' ? snippetRaw.replace(/\r\n/g, '\n') : undefined,
      raw: l,
    });
  });

  // ------------------------------------------------------------------ gaps
  const linkedReqIds = new Set(
    codeLocations.filter((l) => l.status === 'linked' && seenReqIds.has(l.requirementId)).map((l) => l.requirementId),
  );
  const reqById = new Map(requirements.map((r) => [r.id, r]));
  const gaps: GapItem[] = [];
  const seenGapReq = new Set<string>();
  asArray(raw.gaps).forEach((item, index) => {
    const rec = isRecord(item) ? item : {};
    let requirementId = asString(pick(rec, ['requirementId', 'llrId', 'requirement', 'id'], ''));
    if (!requirementId && typeof item === 'string') requirementId = firstLlrToken(item);
    // Some exports use {requirement:{id}} for nested shapes.
    if (!requirementId) requirementId = asString(asRecord(rec.requirement).id, '');
    const req = reqById.get(requirementId);
    const title = asString(pick(rec, ['title', 'name'], ''), '') || req?.title || requirementId || '未命名追溯缺口';
    const rawReason =
      asString(pick(rec, ['reason', 'detail', 'description', 'message', 'explanation'], ''), '') ||
      (typeof item === 'string' && !/^[A-Z0-9-]+$/.test(item.trim()) ? item : '');
    const reason = humanizeGapReason(rawReason, requirementId);
    const reasonCode = rawReason.trim() && !/\s/.test(rawReason.trim()) ? rawReason.trim() : 'missing-anchor';
    const key = requirementId || `gap-${index}`;
    if (seenGapReq.has(key)) return;
    seenGapReq.add(key);
    gaps.push({
      id: `gap-${key}`,
      requirementId: requirementId || key,
      title,
      reason,
      severity: normalizeSeverity(pick(rec, ['severity', 'level', 'priority']), 'major'),
      recommendation:
        asString(pick(rec, ['recommendation', 'suggestion', 'nextStep', 'nextAction', 'remediation'], ''), '') ||
        '确认该需求是否由当前扫描范围实现：若实现位于其他单元、BSP 或供应方，应补充受控证据映射；若由本软件实现但标注遗漏，请评审后补充有效的 @satisfies 锚点并重新扫描；若确实尚未实现，按变更流程补齐实现与验证证据。',
      impact: asString(pick(rec, ['impact', 'risk', 'note'], ''), ''),
      category: asString(pick(rec, ['category', 'kind', 'type'], ''), '') || reasonCode,
      raw: rec,
    });
  });
  // Defensive: any uncovered requirement without an explicit gap entry still shows up.
  for (const req of requirements) {
    if (!linkedReqIds.has(req.id) && !seenGapReq.has(req.id)) {
      seenGapReq.add(req.id);
      gaps.push({
        id: `gap-${req.id}`,
        requirementId: req.id,
        title: req.title,
        reason: `在扫描范围内未发现指向 ${req.id} 的有效代码锚点（由覆盖结果推导）。`,
        severity: 'major',
        recommendation:
          '确认该需求是否分配到其他实现单元；若由当前扫描范围实现，请补充有效的 @satisfies 锚点或更新需求基线，并在人工评审中记录结论。',
        impact: '',
        category: 'missing-anchor',
        raw: {},
      });
    }
  }

  // ------------------------------------------------------------------ orphans
  const orphanLocations = codeLocations.filter((l) => l.status === 'orphan');
  const orphans: OrphanItem[] = [];
  const seenOrphanUid = new Set<string>();
  const rawOrphans = asArray(pick(raw, ['orphans', 'orphanReferences', 'unresolved'], []));
  const consumeOrphan = (rec: Record<string, unknown>, fallbackIdx: number, location?: RawCodeLocation) => {
    const uidFromRaw = asString(pick(rec, ['uid', 'locationUid', 'id'], ''));
    const requirementId =
      asString(pick(rec, ['requirementId', 'rawValue', 'llrId', 'unknownId', 'value'], '')) ||
      location?.requirementId ||
      firstLlrToken(rec.requirementId);
    const file = normalizePath(pick(rec, ['file', 'sourceFile'], '')) || location?.file || '';
    const line = toLine(pick(rec, ['line', 'tagLine', 'tagLineNumber'], 0)) || location?.tagLine || 0;
    const symbol = asString(pick(rec, ['symbol', 'function'], ''), '') || location?.symbol || '';
    let matchedLocation = location;
    if (!matchedLocation) {
      matchedLocation =
        orphanLocations.find((l) => l.uid === uidFromRaw) ||
        orphanLocations.find((l) => l.requirementId === requirementId && l.file === file && l.tagLine === line) ||
        orphanLocations.find((l) => l.requirementId === requirementId && l.file === file) ||
        orphanLocations.find((l) => l.requirementId === requirementId);
    }
    const uid = matchedLocation?.uid || uidFromRaw || `orphan-${String(fallbackIdx + 1).padStart(3, '0')}`;
    if (seenOrphanUid.has(uid)) return;
    seenOrphanUid.add(uid);
    const rawOrphanEvidence =
      evidenceToText(pick(rec, ['evidence', 'detail', 'message'], '')) || matchedLocation?.evidence || '';
    const orphanTag = asString(pick(rec, ['tag', 'field', 'marker'], ''), '') || matchedLocation?.tag || '@satisfies';
    const orphanRawValue =
      asString(pick(rec, ['rawValue', 'value'], ''), '') || matchedLocation?.rawValue || requirementId;
    const thinEvidence = !rawOrphanEvidence || rawOrphanEvidence.length < 40 || /^@satisfies\b/i.test(rawOrphanEvidence.trim());
    const orphanEvidence = thinEvidence
      ? `Doxygen 注释块中的标注「${orphanTag} ${orphanRawValue}」位于 ${file || '源文件'}:${line || '—'} 的符号 ${symbol || '未知符号'}，但编号 ${requirementId || orphanRawValue} 在当前 DOORS 基线快照中解析不到对应的需求对象，无法建立有效追溯链路。原始证据：${rawOrphanEvidence || `${orphanTag} ${orphanRawValue}`}。`
      : rawOrphanEvidence;
    orphans.push({
      id: `orphan-${uid}`,
      uid,
      requirementId: requirementId || matchedLocation?.requirementId || '未知 LLR',
      title: asString(pick(rec, ['title', 'name', 'note'], ''), '') || '代码引用了当前 DOORS 基线中不存在的 LLR',
      file,
      line,
      symbol,
      evidence: orphanEvidence,
      tag: orphanTag,
      rawValue: orphanRawValue,
      severity: normalizeSeverity(pick(rec, ['severity', 'level', 'priority']), 'major'),
      recommendation:
        asString(pick(rec, ['recommendation', 'suggestion', 'nextStep', 'nextAction', 'remediation'], ''), '') ||
        '对照受控的 DOORS 基线核对编号：若属于旧版/作废编号或录入错误，请评审后修正或移除对应的 @satisfies 标注并重新扫描；若确有新需求，请先通过需求变更流程纳入基线，再建立锚点。',
      category: asString(pick(rec, ['category', 'kind', 'type'], ''), 'unknown-llr') || 'unknown-llr',
      location: matchedLocation,
      raw: rec,
    });
  };
  rawOrphans.forEach((item, index) => {
    consumeOrphan(isRecord(item) ? item : { requirementId: firstLlrToken(item) }, index);
  });
  orphanLocations.forEach((loc, index) => {
    if (!orphans.some((o) => o.uid === loc.uid)) {
      // Look for a raw orphan descriptor that referenced this annotation by ID/file/line.
      const descriptor = rawOrphans
        .map((o) => asRecord(o))
        .find(
          (o) =>
            (asString(pick(o, ['requirementId', 'rawValue', 'id'], '')) === loc.requirementId &&
              (!asString(pick(o, ['file'], '')) || normalizePath(o.file) === loc.file)),
        );
      consumeOrphan(descriptor ?? {}, index, loc);
    }
  });

  // ------------------------------------------------------------------ issues
  const issues: IssueItem[] = [];
  asArray(pick(raw, ['issues', 'findings', 'observations'], [])).forEach((item, index) => {
    const rec = isRecord(item) ? item : { title: asString(item) };
    const rawSeverity = pick(rec, ['severity', 'level', 'priority'], undefined);
    const title =
      asString(pick(rec, ['title', 'summary', 'message', 'name'], ''), '') ||
      asString(pick(rec, ['detail', 'description'], ''), '').slice(0, 80) ||
      '引擎观察';
    const detailRaw = asString(pick(rec, ['detail', 'description', 'message', 'explanation'], ''), '');
    const reqIdsRaw = asArray(pick(rec, ['requirementIds', 'llrs'], []))
      .map((v) => asString(v))
      .filter(Boolean);
    const oneReq = asString(pick(rec, ['requirementId', 'llrId', 'requirement'], ''), '');
    const requirementIds = reqIdsRaw.length ? reqIdsRaw : oneReq ? [oneReq] : [];
    const issueMessage = asString(pick(rec, ['message', 'detail', 'description', 'explanation'], ''), '');
    const issueTitleFallback =
      asString(pick(rec, ['title', 'summary', 'name'], ''), '') || issueMessage.slice(0, 96) || '引擎观察';
    const issueCode = asString(pick(rec, ['kind', 'type', 'category', 'rule', 'code'], ''), '');
    let issueTitle = issueTitleFallback;
    let issueDetail = detailRaw === title ? '' : detailRaw;
    let issueRecommendation = asString(pick(rec, ['recommendation', 'suggestion', 'nextStep', 'nextAction', 'remediation'], ''), '');
    let issueEvidence = evidenceToText(pick(rec, ['evidence', 'proof'], ''));
    if (issueCode === 'ORPHAN_REFERENCE') {
      issueTitle = `孤立引用：标注 ${oneReq || '的 LLR 编号'} 未被任何需求快照或文档定义`;
      issueDetail = issueMessage || '代码中的 @satisfies 标注引用了当前导入的需求快照与文档均未定义的 LLR 编号。';
      issueEvidence = issueMessage || issueEvidence;
      issueRecommendation =
        issueRecommendation ||
        '核对该编号是否为旧版或作废需求编号、或属录入错误：若标注失效，请评审后更新或移除对应代码注释并重新扫描；若属于有效需求，请先通过需求变更流程纳入基线。';
    }
    issues.push({
      id: asString(pick(rec, ['id', 'code', 'issueId'], ''), '') || `OBS-${String(index + 1).padStart(3, '0')}`,
      title: issueTitle,
      detail: issueDetail,
      severity: normalizeSeverity(rawSeverity, 'info'),
      kind: issueCode || 'observation',
      evidence: issueEvidence,
      recommendation: issueRecommendation,
      requirementId: requirementIds[0] || '',
      requirementIds,
      file: normalizePath(pick(rec, ['file', 'path'], '')),
      line: toLine(pick(rec, ['line', 'anchorLine'], 0)),
      raw: rec,
    });
  });

  // ------------------------------------------------------------------ sources
  const doorsSnapshots: DoorsSnapshot[] = [];
  asArray(rawSources.doorsSnapshots).forEach((item) => {
    const rec = asRecord(item);
    doorsSnapshots.push({
      file: normalizePath(pick(rec, ['file', 'path', 'name'], '')),
      sha256: asString(pick(rec, ['sha256', 'hash', 'digest', 'contentHash'], '')).toLowerCase(),
      module: asString(pick(rec, ['module', 'moduleName'], '')),
      moduleVersion: asString(pick(rec, ['moduleVersion', 'version'], '')),
    });
  });
  if (doorsSnapshots.length === 0 && requirements.length > 0) {
    const seen = new Set<string>();
    for (const r of requirements) {
      const key = r.snapshotFile || r.module || 'snapshot';
      if (seen.has(key)) continue;
      seen.add(key);
      doorsSnapshots.push({
        file: r.snapshotFile || 'DOORS 快照（模型未提供文件名）',
        sha256: '',
        module: r.module,
        moduleVersion: r.moduleVersion,
      });
    }
  }
  const codeFiles: CodeFileSource[] = [];
  const seenCodeFile = new Set<string>();
  const addCodeFile = (file: string, sha256: string, language: string) => {
    if (seenCodeFile.has(file)) return;
    seenCodeFile.add(file);
    codeFiles.push({ file, sha256, language });
  };
  asArray(rawSources.codeFiles).forEach((item) => {
    const rec = asRecord(item);
    const path = normalizePath(pick(rec, ['file', 'path', 'name'], ''));
    if (path) addCodeFile(path, asString(pick(rec, ['sha256', 'hash', 'digest'], '')).toLowerCase(), asString(rec.language, ''));
  });
  // Also surface files known from the actual evidence if the manifest omitted them.
  for (const l of codeLocations) if (l.file) addCodeFile(l.file, '', '');
  for (const p of Object.keys(codeContents)) addCodeFile(p, '', '');
  for (const f of codeFiles) {
    if (!f.sha256 && codeContents[f.file]) f.sha256 = hashText(codeContents[f.file]);
    if (!f.language) {
      if (/\.(c|h)$/i.test(f.file)) f.language = /\.h$/i.test(f.file) ? 'c-header' : 'c';
      else if (/\.(cpp|cc|cxx|hpp)$/i.test(f.file)) f.language = 'c++';
      else f.language = '';
    }
  }

  // ------------------------------------------------------------------ stats (derived)
  const covered = linkedReqIds.size;
  const requirementCount = requirements.length;
  const coveragePct = requirementCount > 1
    ? Math.round((covered / requirementCount) * 1000) / 10
    : requirementCount === 1
      ? covered === 1
        ? 100
        : 0
      : 0;
  const validLocations = codeLocations.filter((l) => l.status === 'linked').length;
  const orphanReferences = orphanLocations.length;
  const stats: TraceStats = {
    requirements: requirementCount,
    covered,
    gaps: gaps.length,
    coveragePct,
    validLocations,
    orphanReferences,
    totalAnnotations: validLocations + orphanReferences,
    issues: issues.length,
  };
  // Keep a read-only copy of the supplied stats for diagnostics without ever using it for display maths.
  void rawStats;

  const schemaVersion = asString(raw.schemaVersion, '') || '未提供（按 traceweave/v1 容错解析）';
  const generatedAt = asString(pick(raw, ['generatedAt', 'generated_at', 'generated', 'timestamp'], ''), '');
  const projectName = asString(pick(project, ['name', 'title', 'projectName'], ''), '') || '未命名项目';
  const baseline = asString(pick(project, ['baseline', 'version', 'baselineId'], ''), '') || '未标注基线';
  const version = asString(pick(tool, ['version', 'toolVersion'], ''), '');
  return {
    schemaVersion,
    demo: explicitDemo,
    project: {
      name: projectName,
      description: asString(project.description, ''),
      baseline,
      snapshotDate: asString(pick(project, ['snapshotDate', 'snapshot_date', 'date'], ''), ''),
    },
    generatedAt,
    tool: {
      name: asString(pick(tool, ['name', 'toolName', 'engine'], ''), '') || '未提供',
      version,
    },
    sources: { doorsSnapshots, codeFiles },
    requirements,
    codeLocations,
    codeContents,
    gaps,
    orphans,
    issues,
    stats,
    raw,
  };
}

/** Build lookup tables once per normalized model. */
export function buildIndex(model: TraceModel): ModelIndex {
  const reqById = new Map(model.requirements.map((r) => [r.id, r]));
  const locationByUid = new Map(model.codeLocations.map((l) => [l.uid, l]));
  const locationsByReq = new Map<string, RawCodeLocation[]>();
  const linkedByReq = new Map<string, RawCodeLocation[]>();
  const firstLinkedByReq = new Map<string, RawCodeLocation>();
  const locationsByFile = new Map<string, RawCodeLocation[]>();
  for (const req of model.requirements) {
    locationsByReq.set(req.id, []);
    linkedByReq.set(req.id, []);
  }
  for (const loc of model.codeLocations) {
    if (!locationsByReq.has(loc.requirementId)) locationsByReq.set(loc.requirementId, []);
    locationsByReq.get(loc.requirementId)!.push(loc);
    if (!locationsByFile.has(loc.file)) locationsByFile.set(loc.file, []);
    locationsByFile.get(loc.file)!.push(loc);
    if (loc.status === 'linked') {
      if (!linkedByReq.has(loc.requirementId)) linkedByReq.set(loc.requirementId, []);
      linkedByReq.get(loc.requirementId)!.push(loc);
      if (!firstLinkedByReq.has(loc.requirementId)) firstLinkedByReq.set(loc.requirementId, loc);
    }
  }
  const gapByReq = new Map(model.gaps.map((g) => [g.requirementId, g]));
  const orphanByUid = new Map(model.orphans.map((o) => [o.uid, o]));
  const orphansByReq = new Map<string, OrphanItem[]>();
  for (const o of model.orphans) {
    if (!orphansByReq.has(o.requirementId)) orphansByReq.set(o.requirementId, []);
    orphansByReq.get(o.requirementId)!.push(o);
  }
  const issuesByReq = new Map<string, IssueItem[]>();
  for (const issue of model.issues) {
    for (const rid of issue.requirementIds) {
      if (!issuesByReq.has(rid)) issuesByReq.set(rid, []);
      issuesByReq.get(rid)!.push(issue);
    }
  }
  const reqStatus = new Map<string, RequirementStatus>();
  const modulesMap = new Map<string, { module: string; moduleVersion: string; total: number; covered: number }>();
  for (const r of model.requirements) {
    const linked = (linkedByReq.get(r.id) ?? []).length > 0;
    reqStatus.set(r.id, linked ? 'covered' : 'gap');
    const key = `${r.module}::${r.moduleVersion}`;
    if (!modulesMap.has(key)) modulesMap.set(key, { module: r.module, moduleVersion: r.moduleVersion, total: 0, covered: 0 });
    const m = modulesMap.get(key)!;
    m.total++;
    if (linked) m.covered++;
  }
  const modules = [...modulesMap.values()].map((m) => ({
    ...m,
    pct: m.total ? Math.round((m.covered / m.total) * 1000) / 10 : 0,
  }));
  return {
    reqById,
    locationByUid,
    locationsByReq,
    linkedByReq,
    firstLinkedByReq,
    locationsByFile,
    gapByReq,
    orphanByUid,
    orphansByReq,
    issuesByReq,
    reqStatus,
    orphanLocations: model.codeLocations.filter((l) => l.status === 'orphan'),
    linkedLocations: model.codeLocations.filter((l) => l.status === 'linked'),
    modules,
    totalFindings: model.gaps.length + model.orphans.length + model.issues.length,
  };
}

export const shortSha = (sha: string, length = 10): string => {
  if (!sha) return '未提供';
  return sha.length > length ? `${sha.slice(0, length)}…` : sha;
};

export function formatUtc(value: string): string {
  if (!value) return '未提供';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())} UTC`;
}

export function formatLocalNow(d = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

export function fileLanguageLabel(lang: string): string {
  const l = lang.toLowerCase();
  if (['c', 'c-header', 'c11'].includes(l)) return l === 'c-header' ? 'C Header' : 'C';
  if (['cpp', 'c++', 'cxx'].includes(l)) return 'C++';
  if (l === 'python' || l === 'py') return 'Python';
  if (l === 'json') return 'JSON';
  if (!l) return 'SRC';
  return l.toUpperCase();
}
