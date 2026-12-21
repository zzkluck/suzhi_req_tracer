import {
  formatLocalNow,
  type ModelIndex,
  type TraceModel,
} from './model';
import { dispositionMeta, type Disposition } from './triage';

export type TriageMap = Record<string, Disposition>;

const csvCell = (value: unknown): string => {
  const s = value === null || value === undefined ? '' : String(value);
  // Guard against spreadsheet formula injection in free-text audit fields.
  const safe = /^[=+\-@\t\r]/.test(s) ? `'${s}` : s;
  return `"${safe.replace(/"/g, '""')}"`;
};

const compactNow = (d = new Date()): string => {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`;
};

const safeName = (s: string): string => s.replace(/[^\w.\-]+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '').slice(0, 48) || 'baseline';

export const EXPORT_DISCLAIMER =
  '标注覆盖率是证据视图，仅反映 @satisfies 追溯声明与 LLR 的解析关系；不代表需求正确、完整、可验证，也不证明代码实现符合需求，不构成 DO-178C 符合性、适航审定或认证证据。真实项目须由具备资质的人员完成独立评审、验证与构型管理。';

/**
 * Traceability matrix as an Excel-friendly UTF-8 CSV (BOM included).
 * One row per requirement plus one row per orphan annotation, so unresolved
 * code references cannot silently disappear from the exported matrix.
 */
export function buildTraceMatrixCsv(model: TraceModel, index: ModelIndex, triage: TriageMap, exportedAt = new Date()): string {
  const headers = [
    '记录类型',
    '需求编号',
    '需求标题',
    '需求正文',
    '追溯状态',
    'DOORS 模块',
    '模块版本',
    'Absolute Number',
    'Object ID',
    'DOORS 对象状态',
    '需求修改时间',
    '有效锚点数',
    '代码位置（file::symbol@anchorLine）',
    '命中标签',
    '原始标注值',
    '标注状态',
    '缺口原因 / 证据',
    '建议下一步',
    '本地评审标记（非批准记录）',
    '基线',
    '模型 Schema',
    '生成引擎',
    '模型生成时间（UTC）',
    '导出时间（本地）',
  ];
  const lines: string[] = [headers.map(csvCell).join(',')];
  const exportedLocal = formatLocalNow(exportedAt);

  const baseMeta = [
    model.project.baseline,
    model.schemaVersion,
    `${model.tool.name}${model.tool.version ? ` ${model.tool.version}` : ''}`,
    model.generatedAt || '',
    exportedLocal,
  ];

  for (const req of model.requirements) {
    const linked = index.linkedByReq.get(req.id) ?? [];
    const gap = index.gapByReq.get(req.id);
    const status = linked.length > 0 ? '已锚定（covered）' : '追溯缺口（gap）';
    const triageMark = gap ? dispositionMeta(triage[gap.id]).label : '';
    const row = [
      '需求',
      req.id,
      req.title,
      req.text,
      status,
      req.module,
      req.moduleVersion,
      req.absoluteNumber,
      req.objectId,
      req.doorsStatus,
      req.modified,
      linked.length,
      linked.map((l) => `${l.file}::${l.symbol}@${l.anchorLine}`).join(' | '),
      linked.map((l) => l.tag).join(' | '),
      linked.map((l) => l.rawValue).join(' | '),
      linked.length > 0 ? 'linked' : '无锚点',
      gap ? gap.reason : '',
      gap ? gap.recommendation : '',
      triageMark,
      ...baseMeta,
    ];
    lines.push(row.map(csvCell).join(','));
  }

  for (const orphan of model.orphans) {
    const row = [
      '孤立引用',
      orphan.requirementId,
      orphan.title,
      '',
      '孤立引用（orphan）',
      '',
      '',
      '',
      '',
      '不在当前 DOORS 基线中',
      '',
      0,
      `${orphan.file}::${orphan.symbol}@${orphan.line}`,
      orphan.tag,
      orphan.rawValue,
      'orphan',
      orphan.evidence,
      orphan.recommendation,
      dispositionMeta(triage[orphan.id]).label,
      ...baseMeta,
    ];
    lines.push(row.map(csvCell).join(','));
  }

  return '\uFEFF' + lines.join('\r\n') + '\r\n';
}

export function buildAuditPackage(model: TraceModel, triage: TriageMap, exportedAt = new Date()) {
  const triageRows: Array<{ targetType: 'gap' | 'orphan' | 'issue'; targetId: string; targetLabel: string; disposition: Disposition; dispositionLabel: string }> = [];
  for (const gap of model.gaps) {
    triageRows.push({ targetType: 'gap', targetId: gap.id, targetLabel: `${gap.requirementId} · ${gap.title}`, disposition: triage[gap.id] ?? 'pending', dispositionLabel: dispositionMeta(triage[gap.id]).label });
  }
  for (const orphan of model.orphans) {
    triageRows.push({ targetType: 'orphan', targetId: orphan.id, targetLabel: `${orphan.requirementId} · ${orphan.symbol} (${orphan.file}:${orphan.line})`, disposition: triage[orphan.id] ?? 'pending', dispositionLabel: dispositionMeta(triage[orphan.id]).label });
  }
  for (const issue of model.issues) {
    triageRows.push({ targetType: 'issue', targetId: issue.id, targetLabel: `${issue.id} · ${issue.title}`, disposition: triage[issue.id] ?? 'pending', dispositionLabel: dispositionMeta(triage[issue.id]).label });
  }
  return {
    exportFormat: 'ssy-traceweave-audit-package/1',
    exportedAt: exportedAt.toISOString(),
    exportedAtLocal: formatLocalNow(exportedAt),
    exportedBy: 'SSY TraceWeave Web（离线静态前端）',
    disclaimer: EXPORT_DISCLAIMER,
    syntheticDemo: model.demo,
    derivedStats: model.stats,
    localReviewMarkers: {
      note: '以下标记仅保存在当前浏览器 localStorage，属于评审工作草稿，不是电子签名、批准记录或构型受控数据。',
      rows: triageRows,
    },
    model: model.raw,
  };
}

export function downloadText(filename: string, content: string, mime: string): void {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.style.display = 'none';
  document.body.appendChild(a);
  a.click();
  window.setTimeout(() => {
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }, 1200);
}

export function exportTraceMatrixCsv(model: TraceModel, index: ModelIndex, triage: TriageMap): string {
  const now = new Date();
  const filename = `traceweave-trace-matrix_${safeName(model.project.baseline)}_${compactNow(now)}.csv`;
  downloadText(filename, buildTraceMatrixCsv(model, index, triage, now), 'text/csv;charset=utf-8');
  return filename;
}

export function exportAuditPackage(model: TraceModel, triage: TriageMap): string {
  const now = new Date();
  const filename = `traceweave-audit-package_${safeName(model.project.baseline)}_${compactNow(now)}.json`;
  downloadText(filename, JSON.stringify(buildAuditPackage(model, triage, now), null, 2) + '\n', 'application/json;charset=utf-8');
  return filename;
}

export function saveTriageToStorage(triage: TriageMap): void {
  try {
    window.localStorage.setItem('traceweave.local-review-markers.v1', JSON.stringify(triage));
  } catch {
    /* private mode / file:// restrictions — local markers remain in memory */
  }
}

export function loadTriageFromStorage(): TriageMap {
  try {
    const raw = window.localStorage.getItem('traceweave.local-review-markers.v1');
    if (!raw) return {};
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {};
    const out: TriageMap = {};
    for (const [k, v] of Object.entries(parsed as Record<string, unknown>)) {
      if (v === 'pending' || v === 'confirmed' || v === 'proposed' || v === 'closed') out[k] = v;
    }
    return out;
  } catch {
    return {};
  }
}
