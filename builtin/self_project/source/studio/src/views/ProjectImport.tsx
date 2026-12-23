import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ImportSession, ToastMessage, ViewId } from '../types';
import {
  HANDOFFS,
  HANDOFF_GUIDES,
  ONBOARDING_LEGACY_ADM,
  ONBOARDING_LEGACY_LABEL,
  onboardingDemo,
  type DispositionOption,
  type DoorsHandoff,
  type HandoffItem,
  type OnboardingPreset,
  type ScanSource,
} from '../data/onboarding';
import { Icon, type IconName } from '../components/Icons';

type ImportStage = 'scan' | 'handoff';
type FileBucket = 'included' | 'test' | 'unconfigured' | 'generated';
type FileFilter = 'all' | FileBucket;

const FILE_STATUS: Record<FileBucket, { label: string; icon: IconName; short: string }> = {
  included: { label: '纳入证据源', icon: 'check', short: '产品编译输入' },
  test: { label: '仅测试排除', icon: 'slash', short: '测试代码不进产品证据' },
  unconfigured: { label: '未含当前配置', icon: 'slash', short: '当前配置不会编译' },
  generated: { label: '生成文件', icon: 'file', short: '构建生成，非手写源码证据' },
};

function bucketOf(source: ScanSource): FileBucket {
  if (source.included) return 'included';
  if (source.scope === 'test') return 'test';
  if (source.generated || source.scope === 'generated') return 'generated';
  return 'unconfigured';
}

function reasonFor(source: ScanSource, bucket: FileBucket): string {
  if (bucket === 'included') return '位于当前配置的产品编译范围内，因此纳入证据源';
  if (bucket === 'test') return '仅用于测试目标，不进入产品证据范围';
  if (bucket === 'generated') return '构建系统生成，不作为手写源码证据';
  if (source.scope === 'production') return '属于生产源码，但当前 CMake 配置不会编译它';
  if (source.scope === 'toolchain') return '工具链或构建辅助输入，不进入产品证据';
  return '当前 CMake 配置的证据范围不包含此文件';
}

function scopeLabel(scope: string): string {
  const map: Record<string, string> = {
    production: '产品源码',
    test: '测试源码',
    toolchain: '工具链 / 构建辅助',
    generated: '生成文件',
    other: '其他',
  };
  return map[scope] ?? scope;
}

function roleLabel(role: string): string {
  const map: Record<string, string> = {
    translation_unit: '翻译单元',
    header: '头文件',
    other_source: '其他源码',
  };
  return map[role] ?? role;
}

function prettifyLabel(value: string | undefined, fallback: string): string {
  if (!value) return fallback;
  const map: Record<string, string> = {
    unknown_reference: '待核实编号',
    already_matched: '已匹配',
    doors_gap: '缺代码证据',
    unannotated_source: '未标注源文件',
    unreviewed: '未审查',
    new_requirement_candidate: '真新增候选（待回填 DOORS）',
    suspect_typo: '疑似笔误',
    snapshot_to_refresh: '仅需补导 DOORS 快照',
  };
  return map[value] ?? value;
}

function instructionValue(instructions: unknown, keys: string[]): unknown {
  if (!instructions || typeof instructions !== 'object') return undefined;
  const record = instructions as Record<string, unknown>;
  for (const key of keys) {
    if (record[key] !== undefined) return record[key];
  }
  return undefined;
}

function extractTextLines(value: unknown): string[] {
  if (!value) return [];
  if (typeof value === 'string') return [value];
  if (Array.isArray(value)) {
    return value.flatMap((entry) => extractTextLines(entry));
  }
  if (typeof value === 'object') {
    const record = value as Record<string, unknown>;
    const candidates = ['text', 'detail', 'description', 'summary', 'label', 'title', 'note', 'body', 'statement'];
    for (const key of candidates) {
      if (typeof record[key] === 'string') return [record[key] as string];
    }
  }
  return [];
}

function downloadBlob(filename: string, content: string, mime: string, bom = false) {
  const blob = new Blob([bom ? `\uFEFF${content}` : content], { type: mime });
  const href = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = href;
  anchor.download = filename;
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(href), 1500);
}

function csvCell(value: unknown): string {
  const text = value === null || value === undefined ? '' : String(value);
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

function optionValue(option: DispositionOption): string {
  return String(option.value ?? option.disposition ?? option.id ?? '');
}

function optionLabel(option: DispositionOption): string {
  return String(option.label ?? option.dispositionLabel ?? option.name ?? prettifyLabel(optionValue(option), optionValue(option)));
}

function optionExportable(option: DispositionOption): boolean {
  return Boolean(option.exportable) || optionValue(option) === 'new_requirement_candidate';
}

const OPTION_HELP: Record<string, string> = {
  suspect_typo: '代码标注可能写错编号；不生成补录，后续在代码侧修正。',
  new_requirement_candidate: '人工核实后确认真实新增需求；只有这一项会进入 Proposed 补录清单。',
  snapshot_to_refresh: '编号对应已有需求但未在当前快照；补导快照后重新对账，不新建候选。',
};

const WORKFLOW_STEPS = [
  { title: '候选评审', detail: '人工确认未知编号确为新增需求；本地处置仅为演示状态，不写回 DOORS。' },
  { title: 'DOORS 人工创建', detail: '在 DOORS 中创建 Draft/Proposed 条目；标题与正文由需求作者填写。' },
  { title: '审批', detail: '按组织流程评审；Proposed 清单不代表已批准需求。' },
  { title: '导出新快照', detail: '审批通过后从 DOORS 导出更新的离线快照并带回平台。' },
  { title: '重新对账', detail: '重新运行导入与追溯，未知引用转为已匹配后才计入覆盖。' },
];

function readNumber(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  return null;
}

function scanMetric(preset: OnboardingPreset, keys: string[], fallback: number): number {
  const candidates: unknown[] = [preset.summary, preset.scan.summary];
  for (const container of candidates) {
    if (!container || typeof container !== 'object') continue;
    for (const key of keys) {
      const value = readNumber((container as Record<string, unknown>)[key]);
      if (value !== null) return value;
    }
  }
  return fallback;
}

interface TokenUse {
  id: string;
  count: number;
}

function collectTokens(sources: ScanSource[]): TokenUse[] {
  const map = new Map<string, number>();
  for (const source of sources) {
    for (const annotation of source.annotations ?? []) {
      for (const id of annotation.llrIds ?? []) {
        map.set(id, (map.get(id) ?? 0) + 1);
      }
    }
  }
  return Array.from(map.entries())
    .map(([id, count]) => ({ id, count }))
    .sort((a, b) => a.id.localeCompare(b.id));
}

function annotationCount(sources: ScanSource[]): number {
  return sources.reduce((total, source) => total + (source.annotations ?? []).length, 0);
}

function firstIncludedFile(preset: OnboardingPreset): string | null {
  return (
    preset.scan.sources.find((source) => source.included && (source.roles ?? []).includes('translation_unit'))?.file ??
    preset.scan.sources.find((source) => source.included)?.file ??
    null
  );
}

function contextHint(item: HandoffItem): string {
  const raw = item.titleHint ?? '';
  if (!raw) return '';
  const origin = item.titleHintOrigin === 'doxygen_brief' ? 'Doxygen @brief' : item.titleHintOrigin || 'code context';
  return `[code-context hint · ${origin}; non-normative] ${raw}`;
}

function candidateNote(item: HandoffItem): string {
  return (
    'SuggestedTitleHint 仅为代码上下文提示，不是需求标题；ProposedRequirementText 留空，须由需求作者在 DOORS 正规流程中撰写；' +
    'Status=PROPOSED_NOT_APPROVED 仅表示候选建议未审批，不代表 DOORS 中已存在或已批准。 ' +
    '本文件由旗舰演示 UI 按本地评审处置生成候选预览，未写回 DOORS、未改动原始交接快照；正式导出须将处置交回生成器重跑。' +
    `本地评审对象：${item.id}。`
  );
}

function quotedCsvCell(value: string): string {
  const safe = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value;
  return `"${safe.replace(/"/g, '""')}"`;
}

/**
 * 项目导入 / DOORS 交接.
 *
 * Runs entirely on the real snapshots produced by the local Import Helper and
 * the DOORS handoff generator. Local review choices are React state only: they
 * are never written back to DOORS or to the generated artifact until a human
 * hands decisions to the real generator/CI again.
 */
export function ProjectImport({
  onOpenRequirement,
  onNavigate,
  onNotify,
  session,
  onSessionChange,
}: {
  onOpenRequirement: (requirementId: string, locationUid?: string) => void;
  onNavigate: (view: ViewId) => void;
  onNotify: (title: string, detail?: string, tone?: ToastMessage['tone']) => void;
  /** App-owned draft: survives switching views and refreshes within this tab. */
  session: ImportSession;
  onSessionChange: (updater: (previous: ImportSession) => ImportSession) => void;
}) {
  const { presetName, stage, fileFilter, expandedFile, reviews, activeCategory } = session;
  const patchSession = useCallback((patch: Partial<ImportSession>) => {
    onSessionChange((previous) => ({ ...previous, ...patch }));
  }, [onSessionChange]);
  const setFileFilter = useCallback((value: FileFilter) => patchSession({ fileFilter: value }), [patchSession]);
  const setExpandedFile = useCallback((value: string | null) => patchSession({ expandedFile: value }), [patchSession]);
  const setActiveCategory = useCallback((value: string) => patchSession({ activeCategory: value }), [patchSession]);
  const [candidateMessage, setCandidateMessage] = useState<string | null>(null);
  const [guideOpen, setGuideOpen] = useState(false);
  const viewRef = useRef<HTMLElement>(null);

  const preset = onboardingDemo.presets.find((entry) => entry.name === presetName) ?? onboardingDemo.presets[0];
  const handoff: DoorsHandoff = HANDOFFS[presetName] ?? HANDOFFS[onboardingDemo.presets[0].name];
  const guide = HANDOFF_GUIDES[presetName] ?? '';
  const scan = preset.scan;
  const sources = scan.sources ?? [];
  const includedSources = sources.filter((source) => source.included);
  const excludedSources = sources.filter((source) => !source.included);
  const bucketCounts = useMemo(() => {
    const base: Record<FileBucket, number> = { included: 0, test: 0, unconfigured: 0, generated: 0 };
    for (const source of sources) base[bucketOf(source)] += 1;
    return base;
  }, [sources]);
  const filteredSources = useMemo(
    () => sources.filter((source) => fileFilter === 'all' || bucketOf(source) === fileFilter),
    [fileFilter, sources],
  );
  const activeTokens = useMemo(() => collectTokens(includedSources), [includedSources]);
  const excludedTokens = useMemo(() => collectTokens(excludedSources), [excludedSources]);
  const includedAnnotationCount = useMemo(() => annotationCount(includedSources), [includedSources]);
  const excludedAnnotationCount = useMemo(() => annotationCount(excludedSources), [excludedSources]);

  const counts = handoff.counts ?? {};
  const items = handoff.items ?? [];
  const alreadyMatched = items.filter((item) => item.kind === 'already_matched');
  const doorsGaps = items.filter((item) => item.kind === 'doors_gap');
  const unknowns = items.filter((item) => item.kind === 'unknown_reference');
  const unannotated = items.filter((item) => item.kind === 'unannotated_source');
  const [handoffPreset, setHandoffPreset] = useState(presetName);

  const firstDispositions: DispositionOption[] = handoff.review?.dispositions ?? [];

  const resetForPreset = useCallback((nextName: string) => {
    onSessionChange((previous) => ({ ...previous, presetName: nextName, reviews: {}, fileFilter: 'all', expandedFile: null }));
    setCandidateMessage(null);
    setGuideOpen(false);
  }, [onSessionChange]);

  const choosePreset = (nextName: string) => {
    if (nextName === presetName) return;
    resetForPreset(nextName);
  };

  const selectHandoffPreset = (nextName: string) => {
    if (nextName === presetName) return;
    resetForPreset(nextName);
  };

  const reloadDemo = () => {
    const first = onboardingDemo.presets[0];
    if (!first) return;
    resetForPreset(first.name);
    onSessionChange((previous) => ({ ...previous, presetName: first.name, stage: 'scan', activeCategory: 'unknown_reference', reviews: {}, fileFilter: 'all', expandedFile: null }));
    setCandidateMessage(null);
    onNotify(
      '已重新载入旧 ADM 合成示例（非默认参考）',
      '旧 ADM 参考夹具 · examples/cmake-adm · 3 个配置 · 不读取当前项目数据',
      'info',
    );
    window.requestAnimationFrame(() => viewRef.current?.scrollTo({ top: 0 }));
  };

  const goStage = (next: ImportStage) => {
    const patch: Partial<ImportSession> = { stage: next };
    if (next === 'handoff') {
      patch.activeCategory = unknowns.length > 0 ? 'unknown_reference' : doorsGaps.length > 0 ? 'doors_gap' : alreadyMatched.length > 0 ? 'already_matched' : 'unannotated_source';
    }
    patchSession(patch);
    window.requestAnimationFrame(() => viewRef.current?.scrollTo({ top: 0 }));
  };

  useEffect(() => {
    setHandoffPreset(presetName);
  }, [presetName]);

  useEffect(() => {
    if (!guideOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        setGuideOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [guideOpen]);

  const selectedCandidates = unknowns.filter((item) => {
    const value = reviews[item.id];
    if (!value) return false;
    const options = firstDispositions;
    const option = options.find((entry) => optionValue(entry) === value);
    return option ? optionExportable(option) : value === 'new_requirement_candidate';
  });

  const setDisposition = (itemId: string, value: string) => {
    onSessionChange((previous) => ({ ...previous, reviews: { ...previous.reviews, [itemId]: value } }));
    setCandidateMessage(null);
  };

  const clearReviews = () => {
    patchSession({ reviews: {} });
    setCandidateMessage(null);
  };

  const downloadCandidates = () => {
    if (selectedCandidates.length === 0) {
      const message = '当前没有可导出的候选需求。未审查、疑似笔误、快照未含（仅补导快照）的编号都不会生成补录清单；请先把至少一个未知引用标为「真新增候选（待回填 DOORS）」。';
      setCandidateMessage(message);
      onNotify('暂无可导出的候选需求', '只有标为「真新增候选（待回填 DOORS）」的编号才会进入 Proposed 补录清单。', 'warning');
      return;
    }
    const header = [
      'CandidateID', 'ObservedLLRID', 'SuggestedTitleHint', 'ProposedRequirementText',
      'DOORSTargetModule', 'EvidenceFile', 'EvidenceSymbol', 'EvidenceLine',
      'AnnotationEvidence', 'Status', 'ReviewDisposition', 'SourceConfig',
      'GeneratedAt', 'Notes',
    ];
    const targetModule =
      handoff.doorsSnapshot?.targetModuleForCandidates ??
      handoff.doorsSnapshot?.modules?.[0] ??
      '';
    const rows = selectedCandidates.map((item) => {
      const site = item.sites?.[0];
      const id = `CAND-${item.id}`;
      const hint = contextHint(item);
      return [
        id,
        item.id,
        hint,
        '',
        targetModule,
        site?.file ?? '',
        site?.symbol ?? '',
        site ? String(site.line) : '',
        site?.evidence ?? `@satisfies ${item.id}`,
        'PROPOSED_NOT_APPROVED',
        'new_requirement_candidate',
        presetName,
        handoff.generatedAt ?? '',
        candidateNote(item),
      ];
    });
    const csv = [header, ...rows].map((row) => row.map((cell) => quotedCsvCell(String(cell))).join(',')).join('\r\n');
    const filename = `TraceWeave-proposed-candidates-${presetName}.csv`;
    downloadBlob(filename, `${csv}\r\n`, 'text/csv;charset=utf-8', true);
    const message = `已生成 ${selectedCandidates.length} 条候选，仅包含标为「真新增候选」的编号；ProposedRequirementText 留空，正式标题与正文由需求作者回填。`;
    setCandidateMessage(message);
    onNotify('候选需求补录清单已生成（本地预览）', `${filename} · ${selectedCandidates.length} 条 · PROPOSED_NOT_APPROVED`, 'success');
  };

  const downloadGuide = () => {
    const filename = `SSY-TraceWeave_${presetName}_DOORS-handoff-guide.md`;
    downloadBlob(filename, guide, 'text/markdown;charset=utf-8');
    onNotify('DOORS 处理指引已下载', `${filename} · 真实交接设计文档`, 'success');
  };

  const previewGuide = () => setGuideOpen(true);

  // ── Scan metrics: prefer authoritative summary values, fall back to facts derived from real scan arrays ──
  const targetsTotal = scanMetric(preset, ['targets', 'targetsTotal', 'targetCount', 'totalTargets'], scan.targets.length);
  const includedTargetCount = scan.targets.filter((target) => target.included).length;
  const excludedTargets = scan.targets.filter((target) => !target.included);
  const excludedTestTargets = excludedTargets.filter((target) => target.scope === 'test').length;
  const excludedOtherTargets = excludedTargets.length - excludedTestTargets;
  const targetHint =
    excludedTargets.length > 0
      ? `共 ${targetsTotal} 个：其中纳入产品证据 ${includedTargetCount} 个，${excludedTestTargets > 0 ? `测试目标 ${excludedTestTargets} 个已排除` : ''}${excludedTestTargets > 0 && excludedOtherTargets > 0 ? '，' : ''}${excludedOtherTargets > 0 ? `其他目标 ${excludedOtherTargets} 个已排除` : ''}`
      : `共 ${targetsTotal} 个，全部纳入产品证据`;
  const translationUnitCount = includedSources.filter((source) => (source.roles ?? []).includes('translation_unit')).length;
  const headerCount = includedSources.filter((source) => (source.roles ?? []).includes('header')).length;
  const generatedCount = sources.filter((source) => source.generated || source.scope === 'generated').length;
  const metrics: Array<{ key: string; label: string; value: number; hint: string; tone: string }> = [
    { key: 'included', label: '纳入证据源', value: bucketCounts.included, hint: '产品编译输入', tone: 'success' },
    { key: 'targets', label: '构建目标 Targets', value: targetsTotal, hint: targetHint, tone: 'neutral' },
    { key: 'tu', label: '翻译单元', value: translationUnitCount, hint: 'C 源文件编译单元', tone: 'neutral' },
    { key: 'headers', label: '头文件', value: headerCount, hint: '纳入范围的声明输入', tone: 'neutral' },
    { key: 'generated', label: '生成文件', value: generatedCount, hint: '构建生成，不计证据', tone: 'muted' },
    { key: 'excluded', label: '已排除', value: sources.length - bucketCounts.included, hint: '不进入证据范围', tone: 'muted' },
  ];

  const activeCategoryItems: HandoffItem[] =
    activeCategory === 'already_matched'
      ? alreadyMatched
      : activeCategory === 'doors_gap'
        ? doorsGaps
        : activeCategory === 'unknown_reference'
          ? unknowns
          : unannotated;

  const categoryDefs: Array<{
    key: string;
    label: string;
    count: number;
    note: string;
    icon: IconName;
    tone: string;
    doImport: string;
  }> = [
    { key: 'already_matched', label: '已匹配的 LLR', count: alreadyMatched.length, note: '无需导入，可直接进入追溯', icon: 'check', tone: 'matched', doImport: '已在快照' },
    { key: 'doors_gap', label: '缺代码证据的需求', count: doorsGaps.length, note: 'DOORS 中已有；不要导入，下一步补代码锚点', icon: 'warning', tone: 'gap', doImport: '不导入' },
    { key: 'unknown_reference', label: '待核实的未知编号', count: unknowns.length, note: '代码中发现、快照没有；先逐项选择处置', icon: 'slash', tone: 'unknown', doImport: '仅新增候选可补录' },
  ];
  if (unannotated.length > 0) {
    categoryDefs.push({ key: 'unannotated_source', label: '未标注的源文件', count: unannotated.length, note: '有实现但无 @satisfies 线索，需人工判断', icon: 'file', tone: 'neutral', doImport: '不自动导入' });
  }

  const guideSteps = (() => {
    const instructions = handoff.instructions;
    const raw = instructionValue(instructions, ['steps', 'workflow', 'officialWorkflow', 'process', 'intakeSteps']);
    const lines = extractTextLines(raw);
    if (lines.length >= 2) return lines.slice(0, 7).map((line, index) => ({ title: `${index + 1}`, detail: line }));
    return WORKFLOW_STEPS;
  })();
  const guidanceLines = extractTextLines(instructionValue(handoff.instructions, ['cautions', 'boundaries', 'principles', 'reviewChecklist']));
  const guidanceText = guidanceLines.join(' ') || '平台不自动写回 DOORS。本地处置只影响本次候选清单预览与下载，不会改动快照或生成已批准需求。';

  return (
    <main className="view import-view page-view" data-view="import" ref={viewRef}>
      <div className="import-container">
        <header className="import-heading">
          <div className="import-heading-main">
            <h1>旧 ADM 参考：导入与 DOORS 交接</h1>
            <p>旧 ADM 合成示例（非默认）：按构建配置确定源码证据范围，再把需要人工处理的需求变更交给 DOORS 的交接参考。</p>
          </div>
          <div className="import-helper-line" aria-label="旧 ADM 参考夹具扫描">
            <span className="import-helper-badge"><Icon name="check" size={13} strokeWidth={2} />旧 ADM 夹具已有本地 Import Helper 扫描</span>
            <span className="import-helper-note">旧 ADM 合成示例 · 非默认 · examples/cmake-adm</span>
          </div>
        </header>

        <div className="import-legacy-banner" role="note" data-import-legacy={ONBOARDING_LEGACY_ADM ? 'adm' : 'none'}>
          <span className="import-legacy-tag">{ONBOARDING_LEGACY_LABEL}</span>
          <p>
            <strong>本页已不是旗舰默认体验。</strong>
            默认的总览、追溯工作台、覆盖与缺口、证据报告读取平台自管理的当前项目快照；此页仅保留旧 ADM 合成 CMake 与 DOORS 交接夹具作为回归参考，<strong>不读取当前项目数据</strong>，也不代表平台自管理项目的导入流程。
          </p>
        </div>

        {stage === 'scan' && <section className="import-sourcebar" aria-label="项目来源与诚实说明">
          <span className="import-source-icon"><Icon name="folder" size={19} /></span>
          <div className="import-source-copy">
            <div className="import-source-title">
              <strong>{onboardingDemo.project.displayName || onboardingDemo.project.name || '旧 ADM CMake 合成示例（非默认）'}</strong>
              <code>{onboardingDemo.sourceRoot}</code>
              <span className="import-scope-chip">{presetName}</span>
              <span className="import-scope-chip import-scope-chip-neutral">{preset.buildType}</span>
            </div>
            <p>
              <strong>旧 ADM 参考夹具，非默认。</strong>
              本页读取的是本地 Import Helper 对旧 ADM 合成示例运行 CMake File API 的扫描产物；真实自管理项目须在受控本机或 CI 中运行 helper 后再查看快照，不会因上传文件而在后台扫描。
            </p>
          </div>
          <button type="button" className="btn btn-secondary btn-sm import-reload-btn" onClick={reloadDemo} data-action="reload-demo">
            <Icon name="refresh" size={14} />
            重新载入旧 ADM 示例（非默认）
          </button>
        </section>}

        <nav className="import-steps" aria-label="导入步骤">
          <button
            type="button"
            className={`import-step ${stage === 'scan' ? 'is-active' : ''}`}
            onClick={() => goStage('scan')}
            aria-current={stage === 'scan' ? 'step' : undefined}
            data-import-step="scan"
          >
            <span className="import-step-num">1</span>
            <span className="import-step-copy"><strong>选择配置并确认证据范围</strong><small>读取 CMakePresets 与源文件范围</small></span>
          </button>
          <span className="import-step-bridge" aria-hidden="true" />
          <button
            type="button"
            className={`import-step ${stage === 'handoff' ? 'is-active' : ''}`}
            onClick={() => goStage('handoff')}
            aria-current={stage === 'handoff' ? 'step' : undefined}
            data-import-step="handoff"
          >
            <span className="import-step-num">2</span>
            <span className="import-step-copy"><strong>DOORS 交接</strong><small>确认哪些要补录、哪些不要导入</small></span>
          </button>
          <span className="import-step-context">
            扫描快照 <code>{presetName}</code>
            <i />
            CMake <strong>{scan.cmake.version}</strong>
            <i />
            {scan.cmake.generator}
          </span>
        </nav>

        {stage === 'scan' ? (
          <div className="import-scan-stage" data-stage="scan">
            <section className="import-presets" aria-labelledby="import-presets-title">
              <div className="import-section-head">
                <div>
                  <h2 id="import-presets-title">选择编译配置</h2>
                  <p>同一份 CMakeLists.txt，不同 CMakePreset 会编译不同目标，因而改变可观察的源码证据范围。</p>
                </div>
                <span className="import-detected"><Icon name="layers" size={14} />检测到 {onboardingDemo.presets.length} 个可用预设</span>
              </div>
              <div className="import-preset-grid" role="group" aria-label="可用 CMakePresets">
                {onboardingDemo.presets.map((entry) => {
                  const selected = entry.name === presetName;
                  return (
                    <button
                      key={entry.name}
                      type="button"
                      className={`import-preset-card ${selected ? 'is-selected' : ''}`}
                      onClick={() => choosePreset(entry.name)}
                      aria-pressed={selected}
                      data-preset={entry.name}
                    >
                      <span className="import-preset-top">
                        <span className="import-radio" aria-hidden="true">{selected && <i />}</span>
                        <span className="import-preset-names">
                          <strong>{entry.displayName || entry.name}</strong>
                          <code>{entry.name}</code>
                        </span>
                        {selected && <span className="import-preset-selected"><Icon name="check" size={12} strokeWidth={2} />当前配置</span>}
                      </span>
                      <span className="import-preset-desc">{entry.description}</span>
                      <span className="import-preset-foot">
                        <span className="import-preset-build">构建类型 <strong>{entry.buildType}</strong></span>
                        <span className="import-preset-defines">
                          {(entry.defines?.length ?? 0) === 0 ? (
                            <span className="import-define import-define-none">未显式设置缓存变量</span>
                          ) : (
                            entry.defines.map((define) => <code key={define} className="import-define">{define}</code>)
                          )}
                        </span>
                      </span>
                    </button>
                  );
                })}
              </div>
            </section>

            <section className="overview-card import-summary-card" aria-label="当前配置扫描摘要">
              <header className="import-summary-head">
                <div className="import-summary-title">
                  <h2>扫描确认：{preset.displayName || preset.name}</h2>
                  <span className="import-summary-caption">预设配置 {preset.name} · 配置文件范围由 CMake File API 回答</span>
                </div>
                <div className="import-summary-actions">
                  <span className="import-cmake-meta"><Icon name="layers" size={14} />CMake <strong>{scan.cmake.version}</strong><i />{scan.cmake.generator}</span>
                  <button type="button" className="btn btn-primary import-next-btn" onClick={() => goStage('handoff')} data-action="go-handoff">
                    下一步：DOORS 交接
                    <Icon name="arrowRight" size={15} />
                  </button>
                </div>
              </header>
              <div className="import-metrics">
                {metrics.map((metric) => (
                  <div key={metric.key} className={`import-metric import-metric-${metric.tone}`} data-metric={metric.key}>
                    <span className="import-metric-label">{metric.label}</span>
                    <strong className="import-metric-value">{metric.value}</strong>
                    <span className="import-metric-hint">{metric.hint}</span>
                  </div>
                ))}
              </div>
            </section>

            <div className="import-scan-lower">
              <section className="overview-card import-files-card" aria-labelledby="import-files-title">
                <header className="import-files-head">
                  <div>
                    <h2 id="import-files-title">源文件与证据范围</h2>
                    <p>点击任意文件行，查看它所在的目标、语言与来自扫描结果的关键编译定义。</p>
                  </div>
                  <span className="import-files-total">共 {sources.length} 个文件</span>
                </header>
                <div className="import-file-tabs seg-control" role="group" aria-label="按证据范围筛选文件">
                  <button type="button" className={`seg-btn ${fileFilter === 'all' ? 'is-active' : ''}`} onClick={() => setFileFilter('all')} aria-pressed={fileFilter === 'all'} data-file-filter="all">全部 <span>{sources.length}</span></button>
                  {(Object.keys(FILE_STATUS) as FileBucket[]).map((bucket) => (
                    <button
                      key={bucket}
                      type="button"
                      className={`seg-btn import-file-tab ${fileFilter === bucket ? 'is-active' : ''}`}
                      onClick={() => setFileFilter(bucket)}
                      aria-pressed={fileFilter === bucket}
                      data-file-filter={bucket}
                    >
                      <i className={`import-file-dot dot-${bucket}`} aria-hidden="true" />
                      {FILE_STATUS[bucket].label}
                      <span>{bucketCounts[bucket]}</span>
                    </button>
                  ))}
                </div>
                <div className="import-file-list" role="list" aria-label="源文件范围">
                  {filteredSources.length === 0 ? (
                    <div className="import-file-empty">
                      <strong>此分类下没有文件</strong>
                      <span>切换上方分类查看其他源文件。</span>
                    </div>
                  ) : (
                    filteredSources.map((source) => {
                      const bucket = bucketOf(source);
                      const status = FILE_STATUS[bucket];
                      const expanded = expandedFile === source.file;
                      const defineCandidates = source.compile?.defines ?? Array.from(new Set((source.targets ?? []).flatMap((targetName) => scan.targets.find((target) => target.name === targetName)?.compileGroups?.flatMap((group) => group.defines ?? []) ?? [])));
                      const recordedLanguages = [...new Set([...(source.languages ?? []), source.compile?.language ?? ''].filter(Boolean))].join(' / ');
                      const languageText = recordedLanguages || ((source.roles ?? []).includes('header') ? '由包含它的翻译单元编译' : '未记录');
                      const annotationTags = (source.annotations ?? []).flatMap((annotation) => annotation.llrIds.map((id) => ({ id, tag: annotation.tag, line: annotation.line })));
                      return (
                        <div key={source.file} className={`import-file-row bucket-${bucket} ${expanded ? 'is-expanded' : ''}`} data-source-file={source.file} data-source-bucket={bucket}>
                          <button
                            type="button"
                            className="import-file-summary"
                            onClick={() => setExpandedFile(expanded ? null : source.file)}
                            aria-expanded={expanded}
                            data-source-toggle={source.file}
                          >
                            <Icon name="chevronRight" size={15} className="import-file-chev" />
                            <span className={`import-status-ico status-ico-${bucket}`}><Icon name={status.icon} size={13} strokeWidth={bucket === 'included' ? 2 : 1.7} /></span>
                            <code className="import-file-path">{source.file}</code>
                            <span className={`import-file-badge badge-${bucket}`}>{status.label}</span>
                            <span className="import-file-reason">{reasonFor(source, bucket)}</span>
                            <span className="import-file-targets-preview">{source.targets.length > 0 ? source.targets.join(' · ') : '无目标'}</span>
                          </button>
                          {expanded && (
                            <div className="import-file-detail" data-source-detail={source.file}>
                              <dl className="import-detail-grid">
                                <div>
                                  <dt>所在目标 Targets</dt>
                                  <dd className="import-chip-line">
                                    {source.targets.length > 0 ? source.targets.map((target) => <code key={target} className="import-detail-chip">{target}</code>) : <span className="import-detail-none">当前配置没有编译它的 target</span>}
                                  </dd>
                                </div>
                                <div>
                                  <dt>语言与角色</dt>
                                  <dd className="import-chip-line">
                                    <code className="import-detail-chip">{languageText}</code>
                                    {(source.roles ?? []).map((role) => <span key={role} className="import-detail-plain">{roleLabel(role)}</span>)}
                                  </dd>
                                </div>
                                <div>
                                  <dt>扫描归类</dt>
                                  <dd><span className="import-detail-plain">{scopeLabel(source.scope)}</span><code className="import-detail-raw">{source.reason}</code></dd>
                                </div>
                              </dl>
                              <div className="import-detail-defines">
                                <span className="import-detail-label">关键编译定义</span>
                                <div className="import-chip-line">
                                  {defineCandidates.length > 0 ? defineCandidates.map((define) => <code key={define} className="import-define import-define-strong">{define}</code>) : <span className="import-detail-none">该文件在当前扫描中没有编译定义记录{source.compile ? '' : '（头文件不单独编译）'}</span>}
                                </div>
                                {source.compile?.compiler && <span className="import-compiler">编译器 · {source.compile.compiler}</span>}
                              </div>
                              {annotationTags.length > 0 && (
                                <div className="import-detail-annotations">
                                  <span className="import-detail-label">源码中的 @satisfies 线索</span>
                                  <div className="import-chip-line">
                                    {annotationTags.map((tag) => <code key={`${tag.id}-${tag.line}`} className="import-annotation-chip">{tag.tag} {tag.id} · L{tag.line}</code>)}
                                  </div>
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })
                  )}
                </div>
                <footer className="import-files-foot">
                  <Icon name="info" size={14} />
                  <span>证据范围 = 当前配置实际编译并归属产品目标的手写源码；仅测试、未配置和生成文件不进入观察。</span>
                </footer>
              </section>

              <aside className="import-observe-col" aria-label="当前配置的证据观察">
                <section className="overview-card import-observe-card">
                  <header className="import-observe-head">
                    <h2>当前配置观察到什么</h2>
                    <span className="import-observe-preset">{preset.name}</span>
                  </header>
                  <div className="import-observe-block">
                    <div className="import-observe-label">
                      <span className="import-observe-dot dot-observed" aria-hidden="true" />
                      <strong>活动证据范围内的 @satisfies</strong>
                      <span>{includedAnnotationCount} 条标注 · {activeTokens.length} 个编号</span>
                    </div>
                    <div className="import-token-cloud" aria-label="活动范围内观察到的需求编号">
                      {activeTokens.length > 0 ? activeTokens.map((token) => (
                        <code key={token.id} className="import-token-chip">{token.id}<i>×{token.count}</i></code>
                      )) : <span className="import-detail-none">当前范围的源码中没有 @satisfies 标注。</span>}
                    </div>
                  </div>
                  <div className="import-observe-block import-observe-excluded">
                    <div className="import-observe-label">
                      <span className="import-observe-dot dot-excluded" aria-hidden="true" />
                      <strong>被排除源文件中的 @satisfies</strong>
                      <span>{excludedAnnotationCount} 条标注 · {excludedTokens.length} 个编号</span>
                    </div>
                    {excludedTokens.length > 0 ? (
                      <div className="import-token-cloud">
                        {excludedTokens.map((token) => <code key={token.id} className="import-token-chip import-token-chip-excluded">{token.id}<i>×{token.count}</i></code>)}
                      </div>
                    ) : (
                      <p className="import-observe-empty">被排除的测试、未配置或生成文件里没有可观察的 @satisfies；即使存在，也不会进入下一步交接。</p>
                    )}
                  </div>
                  <p className="import-observe-note"><Icon name="info" size={14} />编译配置只决定本次证据观察范围；它不会改写 DOORS 快照或已冻结的项目追溯模型。</p>
                </section>

                <section className="import-next-card">
                  <div className="import-next-copy">
                    <span className="import-next-kicker">扫描完成后下一步</span>
                    <strong>先对照 DOORS 快照，再决定什么值得导入。</strong>
                    <p>不要把源码注释直接当成需求导出。交接中心已按当前配置整理：已匹配、缺代码证据、待核实编号。</p>
                  </div>
                  <button type="button" className="btn btn-primary import-next-btn" onClick={() => goStage('handoff')} data-action="go-handoff-secondary">
                    查看 DOORS 交接
                    <Icon name="arrowRight" size={15} />
                  </button>
                </section>
              </aside>
            </div>
          </div>
        ) : (
          <div className="import-handoff-stage" data-stage="handoff">
            <section className="overview-card import-handoff-top">
              <div className="import-handoff-intro">
                <span className="import-handoff-eyebrow"><Icon name="shield" size={15} />DOORS 交接中心</span>
                <h2>先确认要交给 DOORS 的是什么，再走人工评审。</h2>
                <p>代码注释不是需求。这里只把<strong>已确认为新增需求候选</strong>的未知编号整理成 Proposed 补录清单；其余情况应走代码修复或补导快照。</p>
              </div>
              <div className="import-handoff-scope">
                <span className="import-handoff-scope-label">当前交接范围</span>
                <div className="import-handoff-presets" role="group" aria-label="切换交接的编译配置">
                  {onboardingDemo.presets.map((entry) => (
                    <button
                      key={entry.name}
                      type="button"
                      className={`import-handoff-preset ${presetName === entry.name ? 'is-active' : ''}`}
                      onClick={() => selectHandoffPreset(entry.name)}
                      aria-pressed={presetName === entry.name}
                      data-handoff-preset={entry.name}
                    >
                      <code>{entry.name}</code>
                      {presetName === entry.name && <Icon name="check" size={12} strokeWidth={2.1} />}
                    </button>
                  ))}
                </div>
                <span className="import-handoff-readonly" data-import-readonly><Icon name="lock" size={13} />本地演示处置 · 仅保存于当前标签页 · 不写回 DOORS</span>
              </div>
            </section>

            <section
              className="import-handoff-categories"
              aria-label="DOORS 交接四类结论"
              style={{ gridTemplateColumns: `repeat(${categoryDefs.length}, minmax(0, 1fr))` }}
            >
              {categoryDefs.map((category) => (
                <button
                  key={category.key}
                  type="button"
                  className={`import-cat-card import-cat-${category.tone} ${activeCategory === category.key ? 'is-active' : ''}`}
                  onClick={() => setActiveCategory(category.key)}
                  aria-pressed={activeCategory === category.key}
                  data-handoff-category={category.key}
                >
                  <span className="import-cat-top">
                    <span className="import-cat-icon"><Icon name={category.icon} size={16} strokeWidth={1.8} /></span>
                    <span className="import-cat-count">{category.count}</span>
                  </span>
                  <strong className="import-cat-title">{category.label}</strong>
                  <span className="import-cat-note">{category.note}</span>
                  <span className="import-cat-do">{category.doImport}</span>
                </button>
              ))}
            </section>

            <div className="import-handoff-grid">
              <section className="overview-card import-handoff-main" aria-label="当前类别的交接明细">
                <header className="import-handoff-main-head">
                  <div>
                    <h2>{categoryDefs.find((category) => category.key === activeCategory)?.label}</h2>
                    <p>
                      {activeCategory === 'already_matched' && '这些编号已在 DOORS 快照中且有活动范围内代码证据；无需再次导入，可直接进入追溯。'}
                      {activeCategory === 'doors_gap' && '需求已在 DOORS 中存在，但当前配置没有观察到有效代码证据。不要导入新需求；下一步是在代码侧补锚点或人工确认。'}
                      {activeCategory === 'unknown_reference' && '源码 @satisfies 引用了当前 DOORS 快照没有定义的编号。请逐项确认性质：只有人工标为“真新增候选”的编号才进入待补录清单。'}
                      {activeCategory === 'unannotated_source' && '这些源码有实现但没有需求标注；是否补标注应由代码与需求负责人人工判断，不自动生成需求。'}
                    </p>
                  </div>
                  <span className="import-handoff-total">本类 {activeCategoryItems.length} 项</span>
                </header>

                {activeCategory === 'unknown_reference' ? (
                  <div className="import-unknown-list">
                    {activeCategoryItems.length === 0 ? (
                      <div className="import-handoff-empty import-handoff-empty-good">
                        <span className="import-empty-icon"><Icon name="check" size={20} strokeWidth={1.9} /></span>
                        <strong>当前配置没有待核实的未知编号</strong>
                        <span>所有观察到的 @satisfies 都能对应当前 DOORS 快照或属于已单列的缺口。切换其他配置可复核额外源码。</span>
                      </div>
                    ) : (
                      activeCategoryItems.map((item) => {
                        const options = firstDispositions;
                        const selectedValue = reviews[item.id] ?? '';
                        const selectedOption = options.find((option) => optionValue(option) === selectedValue);
                        const sites = item.sites ?? [];
                        return (
                          <article key={item.id} className={`import-unknown-item ${selectedValue ? 'is-reviewed' : ''}`} data-unknown-id={item.id}>
                            <header className="import-unknown-head">
                              <div className="import-unknown-identity">
                                <span className="import-unknown-warning"><Icon name="slash" size={16} /></span>
                                <div>
                                  <div className="import-unknown-idline">
                                    <code className="import-unknown-id">{item.id}</code>
                                    <span className="import-unknown-kind">{item.kindLabel ?? '待核实未知编号'}</span>
                                  </div>
                                  <p className="import-unknown-summary" title={item.summary || item.reason || ''}>{item.summary || item.reason || '代码标注引用了当前 DOORS 快照中没有定义的编号。'}</p>
                                </div>
                              </div>
                              <span className={`import-unknown-status ${selectedValue ? 'is-done' : ''}`}>
                                <i aria-hidden="true" />
                                {selectedOption ? `本地已选 · ${optionLabel(selectedOption)}` : item.statusLabel || '未审查'}
                              </span>
                            </header>
                            <div className="import-site-list" aria-label={`${item.id} 的源码证据位置`}>
                              {sites.map((site, index) => (
                                <div key={`${site.file}-${site.line}-${index}`} className="import-site-row">
                                  <span className="import-site-label">证据</span>
                                  <code className="import-site-file">{site.file}:{site.line}</code>
                                  <span className="import-site-sep">→</span>
                                  <code className="import-site-symbol">{site.symbol}</code>
                                  <span className="import-site-sep">·</span>
                                  <code className="import-site-tag">{site.evidence || `@satisfies ${item.id}`}</code>
                                  {site.anchorLine && <span className="import-site-anchor">函数锚点 L{site.anchorLine}</span>}
                                </div>
                              ))}
                              {sites.length === 0 && <span className="import-detail-none">交接数据未附源码位置，请回到扫描结果检查活动范围。</span>}
                              {item.titleHint && (
                                <div className="import-site-hint" title={item.titleHint}>
                                  <span>代码上下文提示 · 非规范</span>
                                  <q>{item.titleHint}</q>
                                  <em>{item.titleHintOrigin === 'doxygen_brief' ? 'Doxygen @brief' : item.titleHintOrigin || 'code context'}</em>
                                </div>
                              )}
                            </div>
                            <fieldset className="import-dispositions">
                              <legend>如何处置 <code>{item.id}</code> <span>本地演示，不写回 DOORS</span></legend>
                              <div className="import-disposition-grid">
                                {options.map((option) => {
                                  const value = optionValue(option);
                                  const checked = selectedValue === value;
                                  const exportable = optionExportable(option);
                                  const label = optionLabel(option) || prettifyLabel(value, value);
                                  const help = option.help || option.description || option.meaning || OPTION_HELP[value] || (exportable ? '进入 Proposed 补录清单。' : '不生成补录清单。');
                                  return (
                                    <label key={value} className={`import-disposition-option ${checked ? 'is-checked' : ''} ${exportable ? 'is-candidate' : ''}`} data-disposition-option={value}>
                                      <input
                                        type="radio"
                                        name={`disposition-${item.id}`}
                                        value={value}
                                        checked={checked}
                                        onChange={() => setDisposition(item.id, value)}
                                        data-disposition-for={item.id}
                                        data-disposition-value={value}
                                      />
                                      <span className="import-radio" aria-hidden="true">{checked && <i />}</span>
                                      <span className="import-disposition-copy">
                                        <strong>{label}{exportable && <span className="sr-only">，进入补录清单</span>}</strong>
                                        <small>{help}</small>
                                        {selectedValue === value && (
                                          <span className="import-disposition-next">
                                            {exportable
                                              ? '后续：需求管理员核实、人工撰写正文、评审审批；批准后导出新快照回平台重扫。'
                                              : value === 'suspect_typo'
                                                ? '后续：在源码修正标注，重新评审并扫描；不新建、不导出。'
                                                : '后续：由需求管理员从 DOORS 重导正确模块快照；不改代码，不新建 LLR。'}
                                          </span>
                                        )}
                                      </span>
                                    </label>
                                  );
                                })}
                              </div>
                              {selectedValue && (
                                <p className="import-disposition-feedback" role="status">
                                  <Icon name={selectedOption && optionExportable(selectedOption) ? 'check' : 'info'} size={14} />
                                  {selectedOption && optionExportable(selectedOption)
                                    ? '此项会以“Proposed（未批准）”进入右侧候选补录清单；标题与正文保持待需求作者填写。'
                                    : '此项不会进入候选补录清单，也不会生成任何 DOORS 新需求。'}
                                </p>
                              )}
                            </fieldset>
                          </article>
                        );
                      })
                    )}
                  </div>
                ) : (
                  <div className="import-item-list">
                    {activeCategoryItems.length === 0 ? (
                      <div className="import-handoff-empty">
                        <span className="import-empty-icon"><Icon name="check" size={19} /></span>
                        <strong>此类别当前为空</strong>
                        <span>当前编译配置下没有这一类条目。</span>
                      </div>
                    ) : (
                      activeCategoryItems.map((item) => {
                        const sites = item.sites ?? [];
                        const matched = item.kind === 'already_matched';
                        const gap = item.kind === 'doors_gap';
                        return (
                          <div key={item.id} className={`import-simple-item import-simple-${matched ? 'matched' : gap ? 'gap' : 'neutral'}`} data-handoff-item={item.id}>
                            <span className={`import-simple-icon ${matched ? 'ok' : gap ? 'warn' : 'neutral'}`}><Icon name={matched ? 'check' : gap ? 'warning' : 'file'} size={15} strokeWidth={matched ? 2 : 1.8} /></span>
                            <div className="import-simple-copy">
                              <div className="import-simple-title">
                                <code>{item.id}</code>
                                <strong>{item.title || item.titleHint || item.kindLabel || prettifyLabel(item.kind, item.kind)}</strong>
                                <span className={`import-simple-status ${matched ? 'matched' : gap ? 'gap' : 'neutral'}`}>{item.statusLabel || item.kindLabel || (matched ? '已匹配' : gap ? '缺口 · 缺代码证据' : '未标注')}</span>
                              </div>
                              {item.summary && <p>{item.summary}</p>}
                              {sites.length > 0 && (
                                <div className="import-simple-sites">
                                  {sites.slice(0, 3).map((site, index) => (
                                    <code key={`${site.uid ?? site.id ?? index}`}>{site.file}:{site.line}<i>·</i>{site.symbol}</code>
                                  ))}
                                  {sites.length > 3 && <span>等 {sites.length} 处</span>}
                                </div>
                              )}
                              {gap && <div className="import-simple-next"><Icon name="arrowRight" size={13} />下一步：代码侧补充或确认有效 @satisfies 标注；不要导入 DOORS 新需求。</div>}
                            </div>
                            {(matched || gap) && (
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm import-simple-action"
                                onClick={() => onOpenRequirement(item.id, sites[0]?.uid)}
                                data-handoff-open={item.id}
                              >
                                {matched ? '进入追溯' : '查看需求'}
                                <Icon name="arrowRight" size={13} />
                              </button>
                            )}
                          </div>
                        );
                      })
                    )}
                  </div>
                )}
              </section>

              <aside className="import-candidate-col" aria-label="候选需求补录与处理指引">
                <section className="overview-card import-candidate-card">
                  <header className="import-candidate-head">
                    <div>
                      <h2>候选需求补录清单</h2>
                      <p>仅包含人工标为“真新增候选”的未知编号</p>
                    </div>
                    <span className="import-proposed-badge">Proposed <i>未批准</i></span>
                  </header>
                  <div className="import-candidate-summary">
                    <div className="import-candidate-stat import-candidate-stat-main"><span>将进入补录清单</span><strong>{selectedCandidates.length}</strong><small>真新增候选</small></div>
                    <div className="import-candidate-stat"><span>未审查</span><strong>{unknowns.filter((item) => !reviews[item.id]).length}</strong><small>不会导出</small></div>
                    <div className="import-candidate-stat"><span>其他本地处置</span><strong>{unknowns.filter((item) => reviews[item.id] && !selectedCandidates.some((candidate) => candidate.id === item.id)).length}</strong><small>不会导出</small></div>
                  </div>
                  <div className="import-candidate-preview" aria-live="polite">
                    {selectedCandidates.length === 0 ? (
                      <div className="import-candidate-empty">
                        <span className="import-empty-doc"><Icon name="file" size={19} /></span>
                        <strong>尚无拟补录的候选需求</strong>
                        <p>在上方把某个未知编号标为「真新增候选（待回填 DOORS）」。未审查、疑似笔误、快照未含（仅补导快照）的编号都不会导出。</p>
                      </div>
                    ) : (
                      <>
                        <div className="import-candidate-preview-head"><span>清单预览</span><small>标题与正文不自动生成</small></div>
                        {selectedCandidates.map((item) => {
                          const site = item.sites?.[0];
                          return (
                            <article key={item.id} className="import-candidate-item" data-candidate-id={item.id}>
                              <div className="import-candidate-item-head">
                                <code>CAND-{item.id}</code>
                                <span>PROPOSED_NOT_APPROVED</span>
                              </div>
                              <dl>
                                {contextHint(item) && (
                                  <div><dt>上下文提示</dt><dd>{contextHint(item)} <small>非规范，不是需求标题</small></dd></div>
                                )}
                                <div><dt>正式标题</dt><dd className="import-todo-value">待需求作者填写</dd></div>
                                <div><dt>需求正文</dt><dd className="import-todo-value">待需求作者填写 <small>留空，不伪造正文</small></dd></div>
                                <div><dt>来源证据</dt><dd>{site ? `${site.file}:${site.line} · ${site.symbol}` : '见交接原始记录'}</dd></div>
                                <div><dt>目标模块</dt><dd>{handoff.doorsSnapshot?.targetModuleForCandidates ?? handoff.doorsSnapshot?.modules?.[0] ?? '由需求管理员确认'}</dd></div>
                              </dl>
                            </article>
                          );
                        })}
                      </>
                    )}
                  </div>
                  {candidateMessage && (
                    <p className={`import-candidate-message ${selectedCandidates.length === 0 ? 'is-warning' : 'is-success'}`} role="status">
                      <Icon name={selectedCandidates.length === 0 ? 'info' : 'check'} size={14} />
                      <span>{candidateMessage}</span>
                    </p>
                  )}
                  <div className="import-candidate-actions">
                    <button
                      type="button"
                      className={`btn import-candidate-download ${selectedCandidates.length > 0 ? 'btn-primary' : 'btn-secondary is-awaiting'}`}
                      onClick={downloadCandidates}
                      data-action="download-candidates"
                      aria-label="下载候选需求补录清单 CSV"
                    >
                      <Icon name="download" size={15} />
                      下载候选补录 CSV
                    </button>
                    {Object.keys(reviews).length > 0 && (
                      <button type="button" className="text-btn import-clear-reviews" onClick={clearReviews}>重置本地处置</button>
                    )}
                  </div>
                  <p className="import-local-note"><Icon name="lock" size={13} />本地处置只影响本次预览与下载；不会写回 DOORS，也不会改动生成器的交接快照。</p>
                  <p className="import-local-note import-draft-note" data-import-draft-note><Icon name="info" size={13} />本页草稿仅保存于当前标签页；新标签或关闭后不保留，不是 DOORS 批准记录。</p>
                </section>

                <section className="overview-card import-guide-card">
                  <header className="import-guide-head">
                    <div>
                      <h2>正规闭环：候选评审，不是自动导入</h2>
                      <p>平台不自动写回 DOORS。候选清单产出一份 <strong>Proposed（未批准）</strong> 输入，由需求作者在 DOORS 中完成创建与审批。</p>
                    </div>
                  </header>
                  <ol className="import-workflow">
                    {WORKFLOW_STEPS.map((step, index) => (
                      <li key={step.title}>
                        <span className="import-workflow-num">{index + 1}</span>
                        <div><strong>{step.title}</strong><p>{step.detail}</p></div>
                      </li>
                    ))}
                  </ol>
                  <div className="import-guide-actions">
                    <button type="button" className="btn btn-secondary btn-sm" onClick={previewGuide} data-action="preview-guide">
                      <Icon name="eye" size={15} />
                      查看 DOORS 处理指引
                    </button>
                    <button type="button" className="text-btn import-guide-download" onClick={downloadGuide} data-action="download-guide">
                      <Icon name="download" size={14} />
                      下载处理指引
                    </button>
                  </div>
                </section>

              </aside>
            </div>
          </div>
        )}

        <footer className="overview-foot import-page-foot">
          <span>Quiet Precision · 旧 ADM 合成参考示例（非默认）· 非真实航电软件，不构成适航或认证证据；默认体验为平台自管理项目与独立 CI 验证口径。</span>
          <button type="button" className="text-btn import-back-overview" onClick={() => onNavigate('overview')}>返回总览</button>
        </footer>
      </div>

      {guideOpen && (
        <div
          className="imp-guide-overlay"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setGuideOpen(false);
          }}
        >
          <section className="imp-guide-dialog" role="dialog" aria-modal="true" aria-labelledby="imp-guide-title">
            <header className="imp-guide-dialog-head">
              <div>
                <span className="import-handoff-eyebrow"><Icon name="shield" size={15} />DOORS 处理指引</span>
                <h2 id="imp-guide-title">{presetName} · 交接与人工处理说明</h2>
                <p>来源：旧 ADM 参考夹具中 doors-handoff 生成器的 instructions 文档（非默认示例）。平台不自动写回 DOORS。</p>
              </div>
              <button type="button" className="icon-btn imp-guide-close" onClick={() => setGuideOpen(false)} aria-label="关闭处理指引">✕</button>
            </header>
            <div className="imp-guide-body">
              <pre>{guide || guidanceText}</pre>
            </div>
            <footer className="imp-guide-dialog-foot">
              <span>本地只读文档 · 旧 ADM 非默认参考</span>
              <div>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setGuideOpen(false)}>关闭</button>
                <button type="button" className="btn btn-primary btn-sm" onClick={downloadGuide}><Icon name="download" size={14} />下载 Markdown 指引</button>
              </div>
            </footer>
          </section>
        </div>
      )}
    </main>
  );
}
