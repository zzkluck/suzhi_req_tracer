import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CodeLocation, StudioTarget, ToastMessage, TraceModel } from '../types';
import {
  findRequirement,
  gapFor,
  getLinkedLocations,
  getModelIndex,
  getModelSources,
  getOrphanLocations,
  isDemoModel,
  isOrphanId,
  ordinalFromId,
  splitRequirementId,
} from '../data/model';
import { Icon } from '../components/Icons';
import { CodeViewer } from '../components/CodeViewer';
import { CaseStatusBadge, VerificationBadge } from '../components/Verification';
import {
  boundedVerificationMessage,
  formatVerificationDuration,
  getVerificationIndex,
  type VerificationMappedTest,
} from '../data/verification';
import { lineageById, linksByDownstream } from '../data/hierarchy';

type FilterId = 'all' | 'anchored' | 'gap' | 'orphan';

interface RailEntry {
  id: string;
  title: string;
  status: 'anchored' | 'gap' | 'orphan';
  anchorCount: number;
}

const FILTERS: Array<{ id: FilterId; label: string; dot: string }> = [
  { id: 'all', label: '全部', dot: 'all' },
  { id: 'anchored', label: '已锚定', dot: 'anchored' },
  { id: 'gap', label: '缺口', dot: 'gap' },
  { id: 'orphan', label: '孤立', dot: 'orphan' },
];

/** Keep the workbench rail responsive for large real projects (6000+ LLRs). */
const RAIL_PAGE_SIZE = 160;
/** Bound mapped-test DOM per requirement; long message bodies stay bounded in the adapter. */
const VERIFICATION_TEST_PAGE = 20;
const TEST_MESSAGE_PREVIEW = 280;

const STATUS_LABEL = {
  anchored: { zh: '已锚定', en: 'ANCHORED' },
  gap: { zh: '覆盖缺口', en: 'GAP' },
  orphan: { zh: '孤立引用', en: 'ORPHAN' },
} as const;

export function Studio({
  model,
  target,
  onTargetChange,
  onOpenGaps,
  onOpenLineage,
  onNotify,
}: {
  model: TraceModel;
  target: StudioTarget;
  onTargetChange: (target: StudioTarget) => void;
  onOpenGaps: () => void;
  onOpenLineage: (id?: string) => void;
  onNotify: (title: string, detail?: string, tone?: ToastMessage['tone']) => void;
}) {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<FilterId>('all');
  const [railLimit, setRailLimit] = useState(RAIL_PAGE_SIZE);
  const [scrollSignal, setScrollSignal] = useState(0);
  const [focusCode, setFocusCode] = useState(false);
  const [testLimit, setTestLimit] = useState(VERIFICATION_TEST_PAGE);
  const searchRef = useRef<HTMLInputElement>(null);
  const evidenceBodyRef = useRef<HTMLDivElement>(null);
  const isDemo = isDemoModel(model);

  useEffect(() => {
    evidenceBodyRef.current?.scrollTo({ top: 0 });
    setTestLimit(VERIFICATION_TEST_PAGE);
  }, [target.requirementId, model]);

  useEffect(() => {
    setRailLimit(RAIL_PAGE_SIZE);
  }, [model]);

  const toggleFocusCode = useCallback(() => {
    setFocusCode((value) => !value);
    setScrollSignal((value) => value + 1);
  }, []);

  const entries = useMemo<RailEntry[]>(() => {
    const index = getModelIndex(model);
    const defined: RailEntry[] = model.requirements.map((requirement) => {
      const count = index.linkedByRequirement.get(requirement.id)?.length ?? 0;
      return {
        id: requirement.id,
        title: requirement.title,
        status: count > 0 ? 'anchored' : 'gap',
        anchorCount: count,
      };
    });
    const undefinedIds = Array.from(index.orphanByRequirement.keys()).filter(
      (id) => !index.requirementsById.has(id),
    );
    return [
      ...defined,
      ...undefinedIds.map((id) => ({
        id,
        title: '未定义引用（快照外）',
        status: 'orphan' as const,
        anchorCount: index.orphanByRequirement.get(id)?.length ?? 0,
      })),
    ];
  }, [model]);

  const counts = useMemo(() => {
    return {
      all: entries.length,
      anchored: entries.filter((entry) => entry.status === 'anchored').length,
      gap: entries.filter((entry) => entry.status === 'gap').length,
      orphan: entries.filter((entry) => entry.status === 'orphan').length,
    };
  }, [entries]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return entries.filter((entry) => {
      if (filter !== 'all' && entry.status !== filter) return false;
      if (!needle) return true;
      return (
        entry.id.toLowerCase().includes(needle) ||
        entry.title.toLowerCase().includes(needle) ||
        STATUS_LABEL[entry.status].zh.includes(needle)
      );
    });
  }, [entries, filter, query]);

  const selectedIndex = filtered.findIndex((entry) => entry.id === target.requirementId);
  const railStart = selectedIndex >= railLimit ? Math.floor(selectedIndex / RAIL_PAGE_SIZE) * RAIL_PAGE_SIZE : 0;
  const railEnd = Math.min(filtered.length, railStart + railLimit);
  const visibleEntries = filtered.slice(railStart, railEnd);

  const requirement = findRequirement(model, target.requirementId);
  const orphanMode = !requirement && isOrphanId(model, target.requirementId);
  const orphanLocations = orphanMode ? getOrphanLocations(model, target.requirementId) : [];
  const locations = requirement
    ? getLinkedLocations(model, target.requirementId)
    : orphanLocations;
  const activeLocation: CodeLocation | undefined =
    (target.locationUid ? locations.find((location) => location.uid === target.locationUid) : undefined) ??
    locations[0];
  const status: RailEntry['status'] = orphanMode
    ? 'orphan'
    : requirement && locations.length > 0
      ? 'anchored'
      : 'gap';
  const gap = gapFor(model, target.requirementId);
  const issue = getModelIndex(model).issuesByRequirement.get(target.requirementId);
  const orphanSnapshot = getModelSources(model).doorsSnapshots[0];

  // Verification is a separate, indexed domain: O(1) per selected requirement,
  // never derived from codeLocations and never mixed into anchoring status.
  const verification = getVerificationIndex(model);
  const verificationRecord = requirement ? verification.byRequirement.get(requirement.id) : undefined;
  const verificationTests: VerificationMappedTest[] = verificationRecord?.tests ?? [];
  const visibleVerificationTests = verificationTests.slice(0, testLimit);
  const hiddenVerificationTests = Math.max(0, verificationTests.length - visibleVerificationTests.length);
  const verificationCountText = !verification.collected
    ? verificationTests.length > 0
      ? `仅静态映射 · ${verificationTests.length} 条`
      : '未采集报告'
    : verificationRecord && verificationTests.length > 0
      ? `${verificationTests.length} 个映射测试`
      : verificationRecord?.summaryOnly
        ? '仅摘要状态 · 无逐用例明细'
        : '0 个映射测试';
  const verificationCountTone = !verification.collected || !verificationRecord
    ? 'section-count'
    : verificationRecord.status === 'failed'
      ? 'section-count section-count-coral'
      : verificationRecord.status === 'pending' || verificationRecord.status === 'not-run'
        ? 'section-count section-count-amber'
        : verificationRecord.status === 'passed'
          ? 'section-count section-count-ice'
          : 'section-count';

  const selectRequirement = useCallback(
    (requirementId: string, locationUid?: string) => {
      let preferred = locationUid;
      if (!preferred) {
        if (isOrphanId(model, requirementId) && !findRequirement(model, requirementId)) {
          preferred = getOrphanLocations(model, requirementId)[0]?.uid;
        } else {
          preferred = getLinkedLocations(model, requirementId)[0]?.uid;
        }
      }
      onTargetChange({ requirementId, locationUid: preferred });
      setScrollSignal((value) => value + 1);
    },
    [model, onTargetChange],
  );

  const selectLocation = useCallback(
    (locationUid: string) => {
      onTargetChange({ requirementId: target.requirementId, locationUid });
      setScrollSignal((value) => value + 1);
    },
    [onTargetChange, target.requirementId],
  );

  // Any SSY-LLR token in a comment is a live edge of the traceability graph.
  const handleTokenClick = useCallback(
    (token: string, fromLocationUid: string, lineNo: number) => {
      const fromLocation = getModelIndex(model).locationsByUid.get(fromLocationUid);
      const defined = Boolean(findRequirement(model, token));
      const candidates = defined
        ? getLinkedLocations(model, token)
        : getOrphanLocations(model, token);
      // First prefer the annotation that actually sits on the clicked line.
      // A file can show sibling annotations for other requirements; clicking
      // one of their tokens must land on that specific code location.
      const preferred =
        candidates.find(
          (location) =>
            fromLocation &&
            location.file === fromLocation.file &&
            location.tagLine === lineNo &&
            location.requirementId === token,
        ) ??
        candidates.find((location) => location.uid === fromLocationUid) ??
        candidates[0];
      if (!preferred) {
        onNotify(`无法定位 ${token}`, '该标识没有与之对应的有效标注位置。', 'warning');
        return;
      }
      selectRequirement(token, preferred.uid);
      if (!defined) {
        onNotify(
          `孤立引用 · ${token}`,
          `${preferred.file}:${preferred.tagLine} 的 ${preferred.tag} 指向未定义的需求标识。`,
          'danger',
        );
      } else {
        onNotify(
          `已沿标注跳转到 ${token}`,
          `${preferred.file}:${preferred.tagLine} · ${preferred.evidence}`,
          'info',
        );
      }
    },
    [model, onNotify, selectRequirement],
  );

  const handleCopyCoordinate = useCallback(
    (location: CodeLocation) => {
      const text = `${location.file}:${location.tagLine} · ${location.evidence} · ${location.symbol}`;
      const clipboard = navigator.clipboard;
      if (!clipboard?.writeText) {
        onNotify('无法访问剪贴板', `${text}`, 'warning');
        return;
      }
      clipboard
        .writeText(text)
        .then(() => onNotify('证据坐标已复制', text, 'success'))
        .catch(() => onNotify('复制未成功', '浏览器拒绝了剪贴板访问，可在源码区选择文本。', 'warning'));
    },
    [onNotify],
  );

  // Lightweight in-workspace shortcuts: / focuses search, [ and ] walk the visible index.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const element = event.target as HTMLElement | null;
      const typing =
        element &&
        (element.tagName === 'INPUT' ||
          element.tagName === 'TEXTAREA' ||
          element.tagName === 'SELECT' ||
          element.isContentEditable);
      if (event.key === '/' && !typing) {
        event.preventDefault();
        searchRef.current?.focus();
        return;
      }
      if (event.key === 'Escape' && focusCode && !typing) {
        event.preventDefault();
        setFocusCode(false);
        setScrollSignal((value) => value + 1);
        return;
      }
      if ((event.key === '[' || event.key === ']') && !typing && filtered.length > 0) {
        event.preventDefault();
        const currentIndex = filtered.findIndex((entry) => entry.id === target.requirementId);
        let nextIndex: number;
        if (currentIndex === -1) nextIndex = event.key === ']' ? 0 : filtered.length - 1;
        else
          nextIndex =
            (currentIndex + (event.key === ']' ? 1 : -1) + filtered.length) % filtered.length;
        const next = filtered[nextIndex];
        const defaultLocation =
          next.status === 'orphan'
            ? getOrphanLocations(model, next.id)[0]
            : getLinkedLocations(model, next.id)[0];
        onTargetChange({ requirementId: next.id, locationUid: defaultLocation?.uid });
        setScrollSignal((value) => value + 1);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [filtered, focusCode, model, onTargetChange, target.requirementId]);

  if (!requirement && !orphanMode) {
    return (
      <main className="view studio-view">
        <div className="studio-missing">
          <Icon name="warning" size={22} />
          <h1>未找到需求标识 {target.requirementId}</h1>
          <p>该标识不在当前证据快照中，请从需求索引或命令面板重新选择。</p>
        </div>
      </main>
    );
  }

  const targetLabel = activeLocation
    ? `${activeLocation.file}:${activeLocation.tagLine}`
    : 'NO CODE ANCHOR';

  // Compact ancestry breadcrumb in the reading workbench (LLR -> HLR -> TOP).
  // With multiple parent paths, one exact path is shown and the count links
  // back to 聚焦追溯, where every alternative path remains visible.
  const lineageNode = lineageById.get(target.requirementId);
  const ancestryChains: Array<{ top: string; hlr: string }> = [];
  if (lineageNode && lineageNode.level === 'LLR') {
    for (const parentLink of linksByDownstream.get(lineageNode.id) ?? []) {
      const high = lineageById.get(parentLink.upstreamId);
      if (!high || high.level !== 'HLR') continue;
      const tops = (linksByDownstream.get(high.id) ?? []).map((link) => link.upstreamId).filter((id) => lineageById.get(id)?.level === 'TOP');
      if (tops.length === 0) ancestryChains.push({ top: '', hlr: high.id });
      else for (const top of tops) ancestryChains.push({ top, hlr: high.id });
    }
  }
  const ancestry = lineageNode && lineageNode.level === 'LLR' && ancestryChains.length > 0 ? { primary: ancestryChains[0], total: ancestryChains.length, all: ancestryChains } : null;

  return (
    <main className={`view studio-view tone-${status}`} data-view="studio" data-selected={target.requirementId}>
      <header className="studio-head">
        <div className="studio-head-title">
          <h1>追溯工作台</h1>
          <span className="studio-head-zh">需求、源码与标注，一屏对照</span>
        </div>
        <div className="studio-head-actions">
          <div className="studio-context" aria-live="polite">
            <span className="context-label">当前证据</span>
            <strong className="context-id">{target.requirementId}</strong>
            <Icon name="arrowRight" size={13} />
            <span className={`context-target ${activeLocation ? '' : 'is-empty'}`}>{targetLabel}</span>
            <span className={`status-badge status-${status}`}>
              <i aria-hidden="true" />
              {STATUS_LABEL[status].zh}
            </span>
          </div>
          <button
            type="button"
            className="studio-lineage-link"
            onClick={() => onOpenLineage(target.requirementId)}
            data-action="open-lineage"
            title={`在聚焦追溯中定位 ${target.requirementId} 及其完整上下游`}
          >
            <Icon name="layers" size={14} />
            {status === 'orphan' ? '聚焦查看孤立引用' : '查看聚焦追溯'}
          </button>
        </div>
      </header>

      <div className={`studio-grid ${focusCode ? 'is-code-focus' : ''}`}>
        {/* ── requirement index rail ─────────────────────────────── */}
        <aside className="studio-rail" aria-label="LLR 需求索引">
          <div className="rail-head">
            <div className="micro-label">
              需求列表 <span>LLR</span>
            </div>
            <span className="rail-register">共 {counts.all} 条</span>
          </div>
          <div className="rail-search">
            <Icon name="search" size={15} />
            <input
              ref={searchRef}
              type="search"
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                setRailLimit(RAIL_PAGE_SIZE);
              }}
              onKeyDown={(event) => {
                if (event.key === 'Escape') {
                  setQuery('');
                  setRailLimit(RAIL_PAGE_SIZE);
                  event.currentTarget.blur();
                }
              }}
              placeholder="搜索编号或标题"
              aria-label="搜索需求 ID 或标题"
              autoComplete="off"
              spellCheck={false}
            />
            {query ? (
              <button
                type="button"
                className="search-clear"
                aria-label="清空搜索"
                onClick={() => {
                  setQuery('');
                  setRailLimit(RAIL_PAGE_SIZE);
                  searchRef.current?.focus();
                }}
              >
                <Icon name="close" size={11} />
              </button>
            ) : (
              <kbd className="search-slash">/</kbd>
            )}
          </div>
          <div className="filter-row" role="group" aria-label="按锚定状态筛选">
            {FILTERS.map((item) => (
              <button
                key={item.id}
                type="button"
                className={`filter-chip ${filter === item.id ? 'is-active' : ''} filter-${item.id}`}
                aria-pressed={filter === item.id}
                onClick={() => {
                  setFilter(item.id);
                  setRailLimit(RAIL_PAGE_SIZE);
                }}
                data-filter={item.id}
              >
                <span className={`chip-dot chip-dot-${item.dot}`} aria-hidden="true" />
                <span className="chip-label">{item.label}</span>
                <span className="chip-count">{counts[item.id]}</span>
              </button>
            ))}
          </div>

          <div className="llr-list" role="list" aria-label="需求列表">
            {filtered.length === 0 ? (
              <div className="rail-empty">
                <div className="rail-empty-orbit" aria-hidden="true" />
                <strong>没有匹配的条目</strong>
                <span>尝试其他关键字，或清除当前筛选条件。</span>
                <button
                  type="button"
                  className="text-btn"
                  onClick={() => {
                    setQuery('');
                    setFilter('all');
                    setRailLimit(RAIL_PAGE_SIZE);
                  }}
                >
                  清除搜索与筛选
                </button>
              </div>
            ) : (
              <>
                {railStart > 0 && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm rail-more"
                    onClick={() => selectRequirement(filtered[0].id)}
                  >
                    回到开头（前面还有 {railStart} 条）
                  </button>
                )}
                {visibleEntries.map((entry) => {
                const selected = entry.id === target.requirementId;
                return (
                  <div role="listitem" key={entry.id}>
                    <button
                      type="button"
                      className={`llr-row status-${entry.status} ${selected ? 'is-selected' : ''}`}
                      onClick={() => selectRequirement(entry.id)}
                      aria-current={selected ? 'true' : undefined}
                      data-llr={entry.id}
                      title={`${entry.id} · ${entry.title}`}
                    >
                      <span className="llr-dot" aria-hidden="true" />
                      <span className="llr-num">{ordinalFromId(entry.id)}</span>
                      <span className="llr-title">{entry.title}</span>
                      {entry.status === 'anchored' && entry.anchorCount > 1 && (
                        <span className="llr-tail llr-multi" aria-label={`${entry.anchorCount} 个代码锚点`}>
                          ×{entry.anchorCount}
                        </span>
                      )}
                      {entry.status === 'gap' && (
                        <span className="llr-tail llr-gap-mark" aria-label="无有效代码标注">
                          <Icon name="warning" size={12} />
                        </span>
                      )}
                      {entry.status === 'orphan' && (
                        <span className="llr-tail llr-orphan-mark" aria-label="孤立引用">
                          <Icon name="warning" size={12} />
                        </span>
                      )}
                      {selected && entry.status === 'anchored' && (
                        <Icon name="chevronRight" size={12} className="llr-selected-arrow" />
                      )}
                    </button>
                  </div>
                );
                })}
                {railEnd < filtered.length && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm rail-more"
                    onClick={() => setRailLimit((value) => value + RAIL_PAGE_SIZE)}
                  >
                    显示更多（剩余 {filtered.length - railEnd} 条）
                  </button>
                )}
              </>
            )}
          </div>

          <div className="rail-foot">
            <span>
              <kbd>/</kbd> 搜索
            </span>
            <span>
              <i className="foot-dot foot-dot-ice" />已锚定
              <i className="foot-dot foot-dot-amber" />缺口
              <i className="foot-dot foot-dot-coral" />孤立
            </span>
          </div>
        </aside>

        {/* ── requirement evidence card ───────────────────────────── */}
        <article className={`evidence-card tone-${status}`} aria-label="需求证据卡" data-requirement={target.requirementId}>
          <div className="card-edge" aria-hidden="true" />
          <header className="evidence-head">
            <div className="evidence-overline">
              <div className="micro-label">
                {orphanMode ? '引用诊断' : '需求证据'}
              </div>
              <div className="evidence-badges">
                <span className={`status-badge status-${status}`}>
                  <i aria-hidden="true" />
                  {STATUS_LABEL[status].zh}
                </span>
                {!orphanMode && (
                  <VerificationBadge
                    status={verificationRecord?.status ?? 'unmapped'}
                    uncollected={!verification.collected}
                  />
                )}
              </div>
            </div>
            <div className="req-id" aria-label={`需求标识 ${target.requirementId}`}>
              <span className="req-id-prefix">{splitRequirementId(target.requirementId).prefix}</span>
              <span className="req-id-num">{splitRequirementId(target.requirementId).ordinal}</span>
            </div>
            <h2 className="req-title">
              {orphanMode ? '未定义的引用标识' : requirement!.title}
            </h2>
          </header>

          {ancestry && (
            <nav
              className="studio-ancestry"
              aria-label="当前需求的层级上下文"
              data-ancestry-for={lineageNode!.id}
              title={ancestry.all.map((chain) => `${chain.top || '（未见顶层）'} → ${chain.hlr} → ${lineageNode!.id}`).join('\n')}
            >
              <span className="studio-ancestry-label"><Icon name="layers" size={13} strokeWidth={1.8} />层级上下文</span>
              <span className="studio-ancestry-path">
                {ancestry.primary.top && (
                  <>
                    <button type="button" className="ancestry-node ancestry-top" data-ancestry-node={ancestry.primary.top} onClick={() => onOpenLineage(ancestry.primary.top)} title={`在聚焦追溯查看顶层需求 ${ancestry.primary.top}`}>
                      <small>顶层</small><code>{ancestry.primary.top}</code>
                    </button>
                    <span className="ancestry-arrow" aria-hidden="true">→</span>
                  </>
                )}
                <button type="button" className="ancestry-node ancestry-hlr" data-ancestry-node={ancestry.primary.hlr} onClick={() => onOpenLineage(ancestry.primary.hlr)} title={`在聚焦追溯查看高级需求 ${ancestry.primary.hlr}`}>
                  <small>高级</small><code>{ancestry.primary.hlr}</code>
                </button>
                <span className="ancestry-arrow" aria-hidden="true">→</span>
                <span className="ancestry-node ancestry-current" data-ancestry-current={lineageNode!.id}>
                  <small>当前 LLR</small><code>{lineageNode!.id}</code>
                </span>
              </span>
              {ancestry.total > 1 && (
                <button type="button" className="studio-ancestry-more" onClick={() => onOpenLineage(lineageNode!.id)} title={ancestry.all.map((chain) => `${chain.top || '（未见顶层）'} → ${chain.hlr} → ${lineageNode!.id}`).join('\n')}>
                  共 {ancestry.total} 条上游路径
                </button>
              )}
              <button type="button" className="studio-ancestry-open" data-action="open-lineage-from-studio" onClick={() => onOpenLineage(lineageNode!.id)}>
                聚焦追溯 <Icon name="arrowUpRight" size={13} />
              </button>
            </nav>
          )}

          <div className="evidence-body" ref={evidenceBodyRef}>
            {orphanMode ? (
              <>
                <div className="orphan-alert">
                  <span className="orphan-alert-icon">
                    <Icon name="warning" size={18} />
                  </span>
                  <div>
                    <h3>源码标注指向了一个不存在的需求</h3>
                    <p>
                      {isDemo ? (
                        <>
                          <code>@satisfies {target.requirementId}</code> 出现在真实源码中，但该标识既不在 DOORS 离线快照中，
                          也不在任何已导入的 Markdown 文档中。它不能计入有效覆盖。
                        </>
                      ) : (
                        <>
                          <code>@satisfies {target.requirementId}</code> 出现在源码中，但该编号既不在当前项目需求快照中，
                          也未在任何已导入的文档中定义。它不能计入有效覆盖。
                        </>
                      )}
                    </p>
                  </div>
                </div>

                <section className="orphan-compare" aria-label="证据冲突对照">
                  <div className="section-head">
                    <div className="micro-label">
                      证据对照
                    </div>
                    <span className="section-count">1 项未闭合</span>
                  </div>
                  <div className="conflict-side conflict-code">
                    <div className="conflict-rail">
                      <span className="conflict-tag">源码侧</span>
                      <i />
                    </div>
                    <div>
                      <div className="conflict-title">源码侧 · 标注存在</div>
                      <div className="conflict-detail">
                        <code>{activeLocation?.file}:{activeLocation?.tagLine}</code>
                        <span>·</span>
                        <code>@{activeLocation?.tag}</code>
                        <span>on</span>
                        <strong>{activeLocation?.symbol}</strong>
                      </div>
                    </div>
                    <span className="conflict-mark"><Icon name="check" size={13} /></span>
                  </div>
                  <div className="conflict-side conflict-snapshot">
                    <div className="conflict-rail">
                      <span className="conflict-tag">快照侧</span>
                      <i />
                    </div>
                    <div>
                      <div className="conflict-title">需求侧 · 标识未定义</div>
                      <div className="conflict-detail">
                        <code>{orphanSnapshot?.module ?? '需求快照（当前未附带 DOORS 模块信息）'}</code>
                        <span>·</span>
                        <code>{orphanSnapshot ? `v${orphanSnapshot.moduleVersion}` : '未提供版本'}</code>
                        <span>→ 0 matches</span>
                      </div>
                    </div>
                    <span className="conflict-mark conflict-mark-none"><Icon name="slash" size={13} /></span>
                  </div>
                </section>

                <section className="issue-quote" aria-label="引擎诊断原文">
                  <div className="section-head">
                    <div className="micro-label">
                      引擎诊断
                    </div>
                    <span className="issue-code">{issue?.id} · {issue?.code}</span>
                  </div>
                  <blockquote>
                    “{issue?.message ?? `Requirement ${target.requirementId} is not defined by any imported requirement snapshot or Markdown document.`}”
                  </blockquote>
                </section>

                <section className="anchor-section">
                  <div className="section-head">
                    <div className="micro-label">
                      源码标注
                    </div>
                    <span className="section-count section-count-coral">1 条孤立标注 · 0 个有效锚点</span>
                  </div>
                  <div className="anchor-list">
                    {orphanLocations.map((location, index) => (
                      <button
                        type="button"
                        key={location.uid}
                        className={`anchor-item is-orphan ${activeLocation?.uid === location.uid ? 'is-active' : ''}`}
                        onClick={() => selectLocation(location.uid)}
                        aria-pressed={activeLocation?.uid === location.uid}
                        data-anchor={location.uid}
                      >
                        <span className="anchor-index">{String(index + 1).padStart(2, '0')}</span>
                        <span className="anchor-icon"><Icon name="warning" size={15} /></span>
                        <span className="anchor-main">
                          <span className="anchor-symbol">{location.symbol}</span>
                          <span className="anchor-file">
                            {location.file}:<strong>{location.tagLine}</strong>
                            <i>·</i> {location.evidence}
                          </span>
                        </span>
                        <Icon name="locate" size={14} className="anchor-locate" />
                      </button>
                    ))}
                  </div>
                </section>

                <p className="evidence-trust evidence-trust-orphan">
                  <Icon name="slash" size={13} />
                  <span>孤立引用不是已覆盖需求：没有可追溯的 LLR 定义可闭合这条证据链。</span>
                </p>
              </>
            ) : (
              <>
                <section className="req-section" aria-label="需求正文">
                  <div className="section-head">
                    <div className="micro-label">
                      需求原文
                    </div>
                    <span className="section-count">完整正文 · {requirement!.text.length} 字符</span>
                  </div>
                  <p className="req-text">{requirement!.text}</p>
                </section>

                <section className="meta-section" aria-label="需求来源元数据">
                  <div className="section-head">
                    <div className="micro-label">
                      来源信息
                    </div>
                    <span className="section-count">{isDemo ? 'DOORS 快照' : '来源快照'} · 第 {requirement!.source?.row ?? '—'} 行</span>
                  </div>
                  <dl className="meta-grid">
                    <div className="meta-item meta-item-module">
                      <dt>模块</dt>
                      <dd className="meta-mono">{requirement!.source?.module || '—'}</dd>
                    </div>
                    <div className="meta-item">
                      <dt>版本</dt>
                      <dd className="meta-mono">{requirement!.source?.moduleVersion || '—'}</dd>
                    </div>
                    <div className="meta-item">
                      <dt>Absolute No.</dt>
                      <dd className="meta-mono">{requirement!.source?.absoluteNumber || '—'}</dd>
                    </div>
                    <div className="meta-item">
                      <dt>Object ID</dt>
                      <dd className="meta-mono">{requirement!.source?.objectId || '—'}</dd>
                    </div>
                    <div className="meta-item">
                      <dt>状态</dt>
                      <dd className="meta-status">
                        <i aria-hidden="true" />
                        {requirement!.source?.status || '—'}
                      </dd>
                    </div>
                    <div className="meta-item meta-item-modified">
                      <dt>修改时间</dt>
                      <dd className="meta-mono">{requirement!.source?.modified || '—'}</dd>
                    </div>
                  </dl>
                </section>

                <section className="anchor-section" aria-label="实现代码位置">
                  <div className="section-head">
                    <div className="micro-label">
                      实现锚点
                    </div>
                    {locations.length > 0 ? (
                      <span className="section-count section-count-ice">
                        {locations.length} 个代码位置
                      </span>
                    ) : (
                      <span className="section-count section-count-amber">未建立代码锚点</span>
                    )}
                  </div>
                  {locations.length > 0 ? (
                    <div className="anchor-list">
                      {locations.map((location, index) => {
                        const active = activeLocation?.uid === location.uid;
                        return (
                          <button
                            type="button"
                            key={location.uid}
                            className={`anchor-item ${active ? 'is-active' : ''}`}
                            onClick={() => selectLocation(location.uid)}
                            aria-pressed={active}
                            data-anchor={location.uid}
                            title={`定位 ${location.file}:${location.tagLine} 的 @satisfies 标注`}
                          >
                            <span className="anchor-index">{String(index + 1).padStart(2, '0')}</span>
                            <span className="anchor-icon"><Icon name="anchor" size={15} /></span>
                            <span className="anchor-main">
                              <span className="anchor-symbol">{location.symbol}</span>
                              <span className="anchor-file">
                                {location.file}:<strong>{location.tagLine}</strong>
                                <i>·</i> @{location.tag} · L{location.commentStartLine}–L{location.endLine}
                              </span>
                            </span>
                            <span className="anchor-action">
                              <span className="anchor-tag">{active ? '当前' : '定位'}</span>
                              {active ? <Icon name="eye" size={14} /> : <Icon name="locate" size={14} />}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="anchor-gap-row">
                      <span className="anchor-gap-ring" aria-hidden="true"><i /></span>
                      <div className="anchor-gap-copy">
                        <strong>需求已定义，但没有有效代码标注</strong>
                        <span>
                          {gap?.reason === 'no-code-anchor'
                            ? `有效锚点 0 · 已检索 ${Object.keys(model.codeContents).length} 个源码文件，未发现指向此需求的 @satisfies`
                            : '未找到有效代码锚点'}
                        </span>
                      </div>
                      <button type="button" className="text-btn text-btn-amber" onClick={onOpenGaps}>
                        查看缺口 <Icon name="arrowRight" size={12} />
                      </button>
                    </div>
                  )}
                </section>

                <section
                  className="verify-section"
                  aria-label="CI 验证映射"
                  data-verification-section
                  data-verification-state={
                    !verification.collected ? 'not-collected' : verificationRecord?.status ?? 'unmapped'
                  }
                >
                  <div className="section-head">
                    <div className="micro-label">
                      CI 验证映射
                      <span className="verify-section-tag">@verifies · 独立口径</span>
                    </div>
                    <span className={verificationCountTone}>{verificationCountText}</span>
                  </div>

                  {!verification.collected ? (
                    verificationTests.length > 0 ? (
                      <div className="verify-state-box" data-verification-empty="not-collected">
                        <Icon name="info" size={15} />
                        <div>
                          <strong>未采集 CI 运行结果（仅有静态 @verifies 映射）</strong>
                          当前快照只声明了测试映射，没有可用的执行结果；下列测试保持“未运行”，不会显示为通过。
                        </div>
                      </div>
                    ) : (
                      <div className="verify-state-box" data-verification-empty="not-collected">
                        <Icon name="slash" size={15} />
                        <div>
                          <strong>{verification.present ? '未采集 CI 运行结果（无有效验证映射）' : '未采集 CI 验证结果'}</strong>
                          {verification.present
                            ? '当前快照标记为未采集：没有附带 CI 运行结果，也没有有效且可映射的 @verifies 声明；无效或孤立标注不等于通过或失败。'
                            : '当前快照未包含验证运行结果（旧模型或报告尚未导入）。'}
                          该需求不显示为通过、也不误标为失败；实现锚定仍只看 <code>@satisfies</code>。
                        </div>
                      </div>
                    )
                  ) : verificationRecord && verificationRecord.summaryOnly ? (
                    <div className="verify-state-box" data-verification-empty="summary-only">
                      <Icon name="info" size={15} />
                      <div>
                        <strong>报告摘要标记为「{verificationRecord.status === 'passed' ? '通过' : verificationRecord.status === 'failed' ? '失败' : verificationRecord.status === 'pending' ? '待验证' : '未运行'}」</strong>
                        该快照未提供此需求的逐用例明细；状态取自验证摘要，请以验证 CSV 或 CI 原始报告为准。
                      </div>
                    </div>
                  ) : verificationRecord && verificationRecord.status === 'unmapped' ? (
                    <div className="verify-state-box" data-verification-empty="unmapped">
                      <Icon name="slash" size={15} />
                      <div>
                        <strong>未映射到验证用例</strong>
                        本次 CI 报告中没有指向该需求的 <code>@verifies</code> 声明或用例结果；不标记为通过，也不标记为失败。
                      </div>
                    </div>
                  ) : null}

                  {visibleVerificationTests.length > 0 && (
                    <div className="verify-test-list" data-verification-list>
                      {visibleVerificationTests.map((test) => {
                        const preview = boundedVerificationMessage(test.message, TEST_MESSAGE_PREVIEW);
                        return (
                          <div
                            key={test.key}
                            className="verify-test-row"
                            data-verification-test={test.testId}
                            data-case-status={test.outcome}
                            data-mapped-by={test.mappedBy}
                          >
                            <div className="verify-test-head">
                              <CaseStatusBadge outcome={test.outcome} rawStatus={test.rawStatus} />
                              <code className="verify-test-id" title={test.testId}>{test.testId}</code>
                              <span className="verify-test-name" title={test.name}>{test.name}</span>
                              <span
                                className="verify-test-duration"
                                title="CI 自报耗时（来自所选运行）"
                              >
                                {formatVerificationDuration(test.durationMs)}
                              </span>
                            </div>
                            {preview.text && (
                              <p className="verify-test-message" title={test.message}>{preview.text}</p>
                            )}
                            {(preview.truncated || test.messageTruncated) && (
                              <span className="verify-test-flag">失败/日志消息已按显示上限截断，仅展示有界摘要。</span>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}

                  {hiddenVerificationTests > 0 && (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm verify-more"
                      onClick={() => setTestLimit((value) => value + VERIFICATION_TEST_PAGE)}
                      data-action="show-more-verification-tests"
                    >
                      显示更多验证用例（剩余 {hiddenVerificationTests} 条）
                    </button>
                  )}

                  <p className="verify-section-note">
                    CI 验证与实现锚定分开：<code>@verifies</code> 不改写 <code>@satisfies</code> 的代码位置，也不改变覆盖缺口或标注覆盖率。
                  </p>
                  {verification.collected && (
                    <p className="verify-trust" data-verification-boundary>
                      <Icon name="info" size={13} />
                      <span>
                        CI 自报结果，仅表示所选运行中映射用例的执行状态；不验证签发者、提交来源或测试独立性，非 TQL-5，不等同于需求已验证或适航符合。
                      </span>
                    </p>
                  )}
                </section>

                <p className="evidence-trust">
                  <Icon name="info" size={13} />
                  <span>
                    锚定仅表示存在源码标注，<strong>不等于验证充分或适航批准</strong>。
                    {isDemo ? '合成演示，非认证证据。' : '数据来自当前项目快照，本地导入 · 非认证证据。'}
                  </span>
                </p>
              </>
            )}
          </div>
        </article>

        {/* ── real source evidence ────────────────────────────────── */}
        <CodeViewer
          model={model}
          requirement={
            requirement ?? {
              id: target.requirementId,
              title: '',
              text: '',
              source: {
                kind: '',
                module: '',
                moduleVersion: '',
                absoluteNumber: '',
                objectId: '',
                status: '',
                modified: '',
                file: '',
                row: 0,
              },
            }
          }
          activeLocation={activeLocation}
          scrollSignal={scrollSignal}
          onTokenClick={handleTokenClick}
          onSelectLocation={selectLocation}
          onCopyCoordinate={handleCopyCoordinate}
          onOpenGaps={onOpenGaps}
          focusMode={focusCode}
          onToggleFocus={toggleFocusCode}
        />
      </div>
    </main>
  );
}
