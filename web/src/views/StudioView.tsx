import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { CodeEvidence } from '../components/CodeEvidence';
import { CopyButton } from '../components/CopyButton';
import { DispositionControl } from '../components/DispositionControl';
import { Icon } from '../components/Icon';
import { SEVERITY_LABEL, normalizeSeverity, type RawCodeLocation, type RequirementStatus } from '../lib/model';
import { useWorkspace } from '../state/workspace';

type ReqFilter = 'all' | 'covered' | 'gap';

export function StudioView() {
  const { model, index, studioFocus, setStudioFocus, openRadar, openGraph, setView, notify } = useWorkspace();
  const cardScrollRef = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<ReqFilter>('all');
  const [activeUid, setActiveUid] = useState<string | null>(null);

  const firstReqId = model.requirements[0]?.id ?? '';
  const firstOrphan = model.orphans[0];

  // Normalise the externally supplied focus against the current model.
  let effectiveFocus = studioFocus;
  if (effectiveFocus.kind === 'requirement' && !index.reqById.has(effectiveFocus.reqId)) {
    effectiveFocus = { kind: 'requirement', reqId: firstReqId };
  } else if (effectiveFocus.kind === 'orphan' && !index.orphanByUid.has(effectiveFocus.uid)) {
    effectiveFocus = firstOrphan ? { kind: 'orphan', uid: firstOrphan.uid } : { kind: 'requirement', reqId: firstReqId };
  }
  const focusKind = effectiveFocus.kind;
  const focusReqId = effectiveFocus.kind === 'requirement' ? effectiveFocus.reqId : '';
  const focusLocUid = effectiveFocus.kind === 'requirement' ? effectiveFocus.locationUid ?? '' : '';
  const focusOrphanUid = effectiveFocus.kind === 'orphan' ? effectiveFocus.uid : '';

  // When the requirement/orphan changes, reset the active evidence location to
  // its first anchor (or the explicitly requested location when one was passed).
  useEffect(() => {
    if (focusKind === 'requirement') {
      const linked = index.linkedByReq.get(focusReqId) ?? [];
      const requested = focusLocUid ? index.locationByUid.get(focusLocUid) : undefined;
      const valid =
        requested && requested.status === 'linked' && requested.requirementId === focusReqId ? requested : undefined;
      setActiveUid(valid ? valid.uid : linked[0]?.uid ?? null);
    } else {
      const orphan = index.orphanByUid.get(focusOrphanUid);
      const loc = orphan?.location ?? index.locationByUid.get(focusOrphanUid);
      setActiveUid(loc?.uid ?? null);
    }
  }, [focusKind, focusReqId, focusLocUid, focusOrphanUid, index]);

  useEffect(() => {
    // Requirement switches always start at the top of the card; the evidence pane manages its own scroll.
    cardScrollRef.current?.scrollTo({ top: 0 });
  }, [focusKind, focusReqId, focusOrphanUid]);

  const selectedReq = focusKind === 'requirement' ? index.reqById.get(focusReqId) ?? null : null;
  const selectedOrphan = focusKind === 'orphan' ? index.orphanByUid.get(focusOrphanUid) ?? null : null;
  const activeLoc: RawCodeLocation | null = activeUid ? index.locationByUid.get(activeUid) ?? null : null;
  const linkedLocations = selectedReq ? index.linkedByReq.get(selectedReq.id) ?? [] : [];
  const linkedCount = linkedLocations.length;
  const reqStatus: RequirementStatus = selectedReq ? (linkedCount > 0 ? 'covered' : 'gap') : 'gap';
  const gap = selectedReq ? index.gapByReq.get(selectedReq.id) ?? null : null;
  const observations = selectedReq ? index.issuesByReq.get(selectedReq.id) ?? [] : [];
  const reqOrdinal = selectedReq ? model.requirements.findIndex((r) => r.id === selectedReq.id) + 1 : 0;

  const openFiles = useMemo(() => {
    if (focusKind === 'requirement') {
      const files: string[] = [];
      for (const loc of index.linkedByReq.get(focusReqId) ?? []) if (!files.includes(loc.file)) files.push(loc.file);
      if (activeLoc && activeLoc.file && !files.includes(activeLoc.file)) files.unshift(activeLoc.file);
      return files;
    }
    if (activeLoc?.file) return [activeLoc.file];
    return [];
  }, [focusKind, focusReqId, activeLoc, index]);

  // ------------------------------------------------------------------ left list
  const qTokens = useMemo(() => query.trim().toLowerCase().split(/\s+/).filter(Boolean), [query]);
  const matches = (...fields: Array<string | undefined | null>): boolean => {
    if (qTokens.length === 0) return true;
    const haystacks = fields.filter(Boolean).map((f) => String(f).toLowerCase());
    return qTokens.every((t) => haystacks.some((h) => h.includes(t)));
  };
  const filteredReqs = model.requirements.filter((r) => {
    const st = index.reqStatus.get(r.id) ?? 'gap';
    if (filter !== 'all' && st !== filter) return false;
    return matches(r.id, r.title, r.text, r.module);
  });
  const filteredOrphans = model.orphans.filter((o) => {
    if (filter !== 'all') return false;
    return matches(o.requirementId, o.symbol, o.file, '孤立引用', '未解析', 'orphan');
  });
  const hasAnyVisible = filteredReqs.length + filteredOrphans.length > 0;

  const filters: Array<{ id: ReqFilter; label: string; count: number }> = [
    { id: 'all', label: '全部', count: model.requirements.length },
    { id: 'covered', label: '已锚定', count: index.linkedLocations.length > 0 ? model.stats.covered : 0 },
    { id: 'gap', label: '有缺口', count: model.gaps.length },
  ];

  // ------------------------------------------------------------------ handlers
  const handleSelectRequirement = (reqId: string, locationUid?: string | null) => {
    setStudioFocus({ kind: 'requirement', reqId, locationUid: locationUid ?? null });
    if (locationUid) setActiveUid(locationUid);
  };

  const handleSelectOrphan = (uid: string) => {
    setStudioFocus({ kind: 'orphan', uid });
  };

  const handleChooseLocation = (loc: RawCodeLocation) => {
    setActiveUid(loc.uid);
    if (focusKind === 'requirement') {
      setStudioFocus({ kind: 'requirement', reqId: focusReqId, locationUid: loc.uid });
    }
  };

  const handleSelectFile = (file: string) => {
    if (activeLoc?.file === file) return;
    const candidate = linkedLocations.find((l) => l.file === file) ?? index.locationsByFile.get(file)?.find((l) => l.requirementId === focusReqId);
    if (candidate) handleChooseLocation(candidate);
  };

  /** The heart of the bidirectional experience: any visible SSY token jumps. */
  const handleTokenClick = (token: string, location?: RawCodeLocation) => {
    if (index.reqById.has(token)) {
      const loc =
        location && location.status === 'linked' && location.requirementId === token
          ? location
          : index.firstLinkedByReq.get(token);
      if (!loc) {
        notify({
          message: `${token} 未找到有效代码位置`,
          detail: '该编号存在于 DOORS 快照中，但当前没有关联的有效锚点。',
          tone: 'warn',
        });
        return;
      }
      handleSelectRequirement(token, loc.uid);
      const req = index.reqById.get(token);
      notify({
        message: `已反选 ${token} · ${req?.title ?? ''}`,
        detail: `从代码注释第 ${loc.tagLine} 行反向定位到需求，并在右侧高亮 ${loc.symbol} 的 @satisfies 标签行。`,
        tone: 'success',
      });
      return;
    }
    // Unknown SSY identifier written in a code annotation → orphan review.
    const candidate =
      (location && location.status === 'orphan' ? location : undefined) ??
      index.orphanLocations.find((l) => l.requirementId === token && l.uid === location?.uid) ??
      index.orphanLocations.find((l) => l.requirementId === token);
    if (candidate) {
      handleSelectOrphan(candidate.uid);
      notify({
        message: `${token} 不在当前 DOORS 基线中`,
        detail: '已转入孤立引用审查：该 @satisfies 标注无法解析到有效 LLR，不计入覆盖率。',
        tone: 'warn',
      });
    } else {
      notify({ message: `无法解析标注 ${token}`, detail: '模型中不存在对应的需求或孤立引用记录。', tone: 'warn' });
    }
  };

  const handleListKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    const container = e.currentTarget;
    const buttons = Array.from(container.querySelectorAll<HTMLButtonElement>('button.req-item'));
    const currentIndex = buttons.indexOf(document.activeElement as HTMLButtonElement);
    if (currentIndex < 0) return;
    e.preventDefault();
    const nextIndex = (currentIndex + (e.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length;
    const next = buttons[nextIndex];
    next.focus();
    next.click();
  };

  const clearAll = () => {
    setQuery('');
    setFilter('all');
  };

  const liveLabel = selectedReq
    ? `当前选中需求 ${selectedReq.id} ${selectedReq.title}，${linkedCount > 0 ? `已锚定，${linkedCount} 个代码位置` : '追溯缺口，暂无有效代码锚点'}`
    : selectedOrphan
      ? `当前选中孤立引用 ${selectedOrphan.requirementId}，位于 ${selectedOrphan.file} 第 ${selectedOrphan.line} 行`
      : '当前没有选中需求';

  return (
    <div className="view studio-view" aria-labelledby="studio-title">
      <p className="sr-only" role="status" aria-live="polite">
        {liveLabel}
      </p>

      <header className="studio-head">
        <div className="studio-title-block">
          <div className="eyebrow">双向追溯</div>
          <h1 id="studio-title" className="studio-title">
            追溯工作台 <span className="studio-title-cn">从需求到代码证据</span>
          </h1>
        </div>
        <div className="studio-head-right">
          <span className="studio-tip">点击代码中的 SSY 编号，可直接打开对应需求</span>
          <button type="button" className="btn btn-ghost btn-sm studio-graph-entry" onClick={() => setView('graph')}>
            <Icon name="graph" size={14} />
            查看证据图谱
          </button>
        </div>
      </header>

      <div className="studio-grid">
        {/* ================================================= LEFT: LLR INDEX */}
        <aside className="panel req-panel" aria-label="LLR 需求索引">
          <div className="req-panel-head">
            <div className="req-panel-title-row">
              <span className="eyebrow">LLR INDEX</span>
              <span className="req-total mono" aria-live="polite">
                {filteredReqs.length + (filter === 'all' ? filteredOrphans.length : 0)}
                <span className="req-total-sep">/</span>
                {model.requirements.length + (filter === 'all' ? model.orphans.length : 0)}
              </span>
            </div>
            <div className="req-search">
              <span className="req-search-ic">
                <Icon name="search" size={15} />
              </span>
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Escape') setQuery('');
                }}
                placeholder="搜索编号、标题或正文…"
                aria-label="搜索需求编号、标题或正文"
                autoComplete="off"
                spellCheck={false}
              />
              {query && (
                <button type="button" className="req-search-clear" onClick={() => setQuery('')} aria-label="清除搜索">
                  <Icon name="close" size={12} />
                </button>
              )}
              {!query && <kbd className="req-search-kbd">/</kbd>}
            </div>
            <div className="req-filters" role="group" aria-label="按锚定状态筛选需求">
              {filters.map((f) => (
                <button
                  key={f.id}
                  type="button"
                  className={`req-filter${filter === f.id ? ' is-active' : ''}${f.id === 'gap' ? ' is-amber' : ''}`}
                  aria-pressed={filter === f.id}
                  onClick={() => setFilter(f.id)}
                >
                  {f.label}
                  <span className="mono">{f.count}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="req-list" role="navigation" aria-label="需求与孤立引用列表，可用上下方向键切换" onKeyDown={handleListKeyDown} data-testid="req-list">
            {!hasAnyVisible && (
              <div className="empty-state req-empty" role="status">
                <span className="empty-icon">
                  <Icon name="search" size={20} />
                </span>
                <div className="empty-title">没有匹配的 LLR</div>
                <div className="empty-desc">试试搜索 <code>SSY-LLR-003</code>、<code>时间戳</code>、<code>ISA</code> 或 <code>告警</code>；也可以切换筛选条件。</div>
                <button type="button" className="btn btn-ghost btn-sm" onClick={clearAll}>
                  清除搜索与筛选
                </button>
              </div>
            )}

            {filteredReqs.map((req) => {
              const st = index.reqStatus.get(req.id) ?? 'gap';
              const n = index.linkedByReq.get(req.id)?.length ?? 0;
              const isActive = focusKind === 'requirement' && focusReqId === req.id;
              return (
                <button
                  key={req.id}
                  type="button"
                  className={`req-item status-${st}${isActive ? ' is-active' : ''}`}
                  aria-current={isActive ? 'true' : undefined}
                  onClick={() => handleSelectRequirement(req.id)}
                  data-req-id={req.id}
                >
                  <span className="req-item-rail" aria-hidden="true" />
                  <span className="req-item-top">
                    <span className="req-item-id mono">{req.id}</span>
                    <span className={`req-item-state state-${st}`}>
                      <Icon name={st === 'covered' ? 'shieldCheck' : 'shieldAlert'} size={12} />
                      {st === 'covered' ? '已锚定' : '追溯缺口'}
                    </span>
                  </span>
                  <span className="req-item-title">{req.title}</span>
                  <span className="req-item-meta">
                    <span className="req-item-count">
                      <Icon name="anchor" size={11} />
                      {st === 'covered' ? `${n} 个代码位置` : '0 个有效锚点'}
                    </span>
                    <span className="req-item-module mono" title={req.module}>
                      {req.moduleVersion ? `v${req.moduleVersion}` : req.module}
                    </span>
                  </span>
                </button>
              );
            })}

            {filter === 'all' && filteredOrphans.length > 0 && (
              <div className="req-orphan-group">
                <div className="req-group-label">
                  <span className="req-group-line" aria-hidden="true" />
                  <span>未解析引用 · ORPHANS</span>
                  <span className="req-group-count mono">{filteredOrphans.length}</span>
                </div>
                {filteredOrphans.map((orphan) => {
                  const isActive = focusKind === 'orphan' && focusOrphanUid === orphan.uid;
                  return (
                    <button
                      key={orphan.uid}
                      type="button"
                      className={`req-item is-orphan${isActive ? ' is-active' : ''}`}
                      aria-current={isActive ? 'true' : undefined}
                      onClick={() => handleSelectOrphan(orphan.uid)}
                      data-orphan-id={orphan.requirementId}
                    >
                      <span className="req-item-rail" aria-hidden="true" />
                      <span className="req-item-top">
                        <span className="req-item-id mono">{orphan.requirementId}</span>
                        <span className="req-item-state state-orphan">
                          <Icon name="alertOctagon" size={12} />
                          孤立引用
                        </span>
                      </span>
                      <span className="req-item-title">未知 LLR · 不在当前基线中</span>
                      <span className="req-item-meta">
                        <span className="req-item-count">
                          <Icon name="fileCode" size={11} />
                          {orphan.file.split('/').pop()}:{orphan.line}
                        </span>
                        <span className="req-item-symbol mono">{orphan.symbol}</span>
                      </span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <div className="req-panel-foot">
            <span className="req-foot-hint">
              <kbd>↑</kbd>
              <kbd>↓</kbd> 浏览
            </span>
            <span className="req-foot-sep" aria-hidden="true" />
            <span>点击即切换证据</span>
          </div>
        </aside>

        {/* ================================================= CENTER: REQUIREMENT CARD */}
        <section className="panel req-card-panel" aria-label="需求与证据链详情" data-testid="requirement-card">
          <div className="req-card-scroll" tabIndex={0} ref={cardScrollRef}>
            {selectedReq && (
              <article className={`req-card${reqStatus === 'gap' ? ' is-gap-card' : ''}`}>
                <div className="req-topline">
                  <span className="req-seq mono">
                    <span className="req-seq-k">REQUIREMENT</span>
                    <span className="req-seq-slash">/</span>
                    {String(reqOrdinal).padStart(2, '0')} of {String(model.requirements.length).padStart(2, '0')}
                  </span>
                  {reqStatus === 'covered' ? (
                    <span className="status-pill pill-covered pill-lg">
                      <Icon name="shieldCheck" size={14} />
                      已锚定
                    </span>
                  ) : (
                    <span className="status-pill pill-gap pill-lg">
                      <Icon name="shieldAlert" size={14} />
                      追溯缺口
                    </span>
                  )}
                </div>

                <div className="req-id-row">
                  <h2 className="req-id-big mono" data-testid="active-req-id">
                    {selectedReq.id}
                  </h2>
                  <CopyButton text={selectedReq.id} label={`需求编号 ${selectedReq.id}`} />
                  {selectedReq.doorsStatus && (
                    <span className="doors-status" title="DOORS 对象状态，不等同于代码覆盖或验证结论">
                      <span className="doors-dot" aria-hidden="true" />
                      {selectedReq.doorsStatus}
                    </span>
                  )}
                </div>
                <h3 className="req-title">{selectedReq.title}</h3>
                <p className={`req-text${selectedReq.text ? '' : ' is-empty'}`}>
                  {selectedReq.text || '模型未提供该需求的正文内容，请回到 DOORS 快照核对。'}
                </p>

                <section className="provenance-box" aria-label="DOORS 来源信息">
                  <header className="prov-head">
                    <span className="prov-head-title">
                      <Icon name="database" size={13} />
                      DOORS PROVENANCE
                    </span>
                    <span className="prov-rule" aria-hidden="true" />
                    <span className="prov-module mono" title={selectedReq.module}>
                      {selectedReq.module}
                    </span>
                  </header>
                  <dl className="prov-grid">
                    <div className="prov-cell prov-cell-wide">
                      <dt>模块 · Module</dt>
                      <dd className="mono" title={selectedReq.module}>{selectedReq.module}</dd>
                    </div>
                    <div className="prov-cell">
                      <dt>模块版本</dt>
                      <dd className="mono">{selectedReq.moduleVersion ? `v${selectedReq.moduleVersion}` : '—'}</dd>
                    </div>
                    <div className="prov-cell">
                      <dt>Absolute Number</dt>
                      <dd className="mono">{selectedReq.absoluteNumber || '—'}</dd>
                    </div>
                    <div className="prov-cell">
                      <dt>Object ID</dt>
                      <dd className="mono">{selectedReq.objectId || '—'}</dd>
                    </div>
                    <div className="prov-cell">
                      <dt>最近修改</dt>
                      <dd className="mono">{selectedReq.modified || '—'}</dd>
                    </div>
                  </dl>
                  <div className="prov-file">
                    <Icon name="fileCode" size={12} />
                    <span className="prov-file-label">快照文件</span>
                    <span className="mono prov-file-path" title={selectedReq.snapshotFile || '模型未提供快照文件'}>
                      {selectedReq.snapshotFile || '未提供'}
                    </span>
                    {selectedReq.row > 0 && <span className="prov-row mono">row {selectedReq.row}</span>}
                  </div>
                </section>

                <div
                  className={`evidence-chain${reqStatus === 'gap' ? ' is-broken' : ''}`}
                  role="group"
                  aria-label={`追溯链路：${selectedReq.id} → ${reqStatus === 'covered' ? `${linkedCount} 个有效 @satisfies 锚点` : '未找到有效 @satisfies 锚点'}`}
                >
                  <div className="chain-node chain-req">
                    <span className="chain-node-ic">
                      <Icon name="database" size={14} />
                    </span>
                    <span className="chain-node-copy">
                      <small>DOORS LLR</small>
                      <strong className="mono">{selectedReq.id}</strong>
                    </span>
                  </div>
                  <div className="chain-connector" aria-hidden="true">
                    <span className="chain-wire" />
                    <Icon name={reqStatus === 'covered' ? 'chevronRight' : 'close'} size={12} />
                    <span className="chain-wire" />
                  </div>
                  <div className={`chain-node chain-tag${reqStatus === 'gap' ? ' is-missing' : ''}`}>
                    <span className="chain-node-ic">
                      <Icon name={reqStatus === 'covered' ? 'anchor' : 'alertTriangle'} size={14} />
                    </span>
                    <span className="chain-node-copy">
                      <small>@satisfies</small>
                      <strong>{reqStatus === 'covered' ? `${linkedCount} 个有效锚点` : '未解析到锚点'}</strong>
                    </span>
                  </div>
                  <div className="chain-connector" aria-hidden="true">
                    <span className="chain-wire" />
                    <Icon name={reqStatus === 'covered' ? 'chevronRight' : 'close'} size={12} />
                    <span className="chain-wire" />
                  </div>
                  <div className={`chain-node chain-code${reqStatus === 'gap' ? ' is-missing' : ''}`}>
                    <span className="chain-node-ic">
                      <Icon name={reqStatus === 'covered' ? 'fileCode' : 'shieldAlert'} size={14} />
                    </span>
                    <span className="chain-node-copy">
                      <small>代码符号</small>
                      <strong className="mono" title={linkedCount === 1 ? linkedLocations[0].symbol : undefined}>
                        {reqStatus === 'covered'
                          ? linkedCount === 1
                            ? Array.from(linkedLocations[0].symbol).length <= 13
                              ? linkedLocations[0].symbol
                              : '1 个代码符号'
                            : `${linkedCount} 个位置`
                          : '无代码证据'}
                      </strong>
                    </span>
                  </div>
                </div>

                {reqStatus === 'covered' ? (
                  <section className="loc-section" aria-label="关联代码位置">
                    <header className="loc-head">
                      <div>
                        <div className="eyebrow">CODE LOCATIONS · 代码证据位置</div>
                        <h4 className="loc-title">
                          <span className="loc-count mono">{String(linkedCount).padStart(2, '0')}</span>
                          个关联位置
                        </h4>
                      </div>
                      <span className="loc-hint">
                        <Icon name="link" size={12} />
                        点击定位 · 右侧同步高亮
                      </span>
                    </header>
                    <div className="loc-list">
                      {linkedLocations.map((loc, i) => {
                        const isActive = activeUid === loc.uid;
                        return (
                          <button
                            key={loc.uid}
                            type="button"
                            className={`loc-card${isActive ? ' is-active' : ''}`}
                            aria-pressed={isActive}
                            onClick={() => handleChooseLocation(loc)}
                            data-loc-uid={loc.uid}
                          >
                            <span className="loc-index mono">{String(i + 1).padStart(2, '0')}</span>
                            <span className="loc-body">
                              <span className="loc-line1">
                                <span className="loc-symbol mono">{loc.symbol}</span>
                                <span className="loc-status">
                                  <span className="loc-status-dot" aria-hidden="true" />
                                  linked
                                </span>
                              </span>
                              <span className="loc-line2">
                                <span className="loc-file mono">
                                  <Icon name="fileCode" size={11} />
                                  {loc.file}:{loc.anchorLine}
                                </span>
                              </span>
                              <span className="loc-line3">
                                <span className="loc-tag-chip mono">
                                  {loc.tag} {loc.rawValue}
                                </span>
                                <span className="loc-lines mono">
                                  注释 L{loc.commentStartLine}–{loc.commentEndLine} · 锚点 L{loc.anchorLine}
                                </span>
                              </span>
                            </span>
                            <span className="loc-go" aria-hidden="true">
                              <Icon name={isActive ? 'activity' : 'chevronRight'} size={15} />
                            </span>
                          </button>
                        );
                      })}
                    </div>
                    <p className="loc-footnote">
                      <Icon name="info" size={12} />
                      多位置需求会同时保留全部锚点；切换位置只改变右侧当前高亮的标签行，不改变覆盖率。
                    </p>
                  </section>
                ) : (
                  gap && (
                    <section className="gap-callout" aria-label="追溯缺口说明与处置状态">
                      <div className="gap-callout-head">
                        <span className="gap-callout-ic">
                          <Icon name="shieldAlert" size={20} />
                        </span>
                        <div className="gap-callout-title-wrap">
                          <div className="eyebrow eyebrow-amber">TRACE GAP · 追溯缺口说明</div>
                          <h4 className="gap-callout-title">已批准的 LLR，在扫描范围内没有可解析的代码锚点</h4>
                        </div>
                        <span className={`sev-pill sev-${gap.severity}`}>
                          <span className="sev-dot" aria-hidden="true" />
                          {SEVERITY_LABEL[gap.severity]}
                        </span>
                      </div>
                      <p className="gap-reason">{gap.reason}</p>
                      {gap.impact && (
                        <div className="gap-impact">
                          <Icon name="alertTriangle" size={13} />
                          <span>{gap.impact}</span>
                        </div>
                      )}
                      <div className="gap-next">
                        <div className="gap-next-title">
                          <Icon name="arrowUpRight" size={13} />
                          建议下一步
                        </div>
                        <p>{gap.recommendation}</p>
                      </div>
                      <div className="gap-actions">
                        <button type="button" className="btn btn-secondary btn-sm" onClick={() => openRadar('gap', gap.id)}>
                          <Icon name="radar" size={14} />
                          在“覆盖与缺口”中查看
                        </button>
                        <button type="button" className="btn btn-ghost btn-sm" onClick={() => openGraph({ kind: 'requirement', id: selectedReq.id })}>
                          <Icon name="graph" size={14} />
                          在图谱中定位
                        </button>
                      </div>
                      <DispositionControl targetId={gap.id} />
                    </section>
                  )
                )}

                {observations.length > 0 && (
                  <section className="obs-section" aria-label="引擎评审提示">
                    <div className="obs-head">
                      <span className="eyebrow">ENGINE NOTES · 引擎提示</span>
                      <span className="obs-head-hint">不计入覆盖率</span>
                    </div>
                    <div className="obs-list">
                      {observations.map((issue) => (
                        <button
                          key={issue.id}
                          type="button"
                          className={`obs-card sev-${issue.severity}`}
                          onClick={() => openRadar('issue', issue.id)}
                        >
                          <span className="obs-ic">
                            <Icon name={issue.severity === 'minor' ? 'alertTriangle' : 'info'} size={14} />
                          </span>
                          <span className="obs-copy">
                            <span className="obs-title">{issue.title}</span>
                            <span className="obs-meta">
                              {SEVERITY_LABEL[issue.severity]} · {issue.id} · 点击查看证据与建议
                            </span>
                          </span>
                          <Icon name="chevronRight" size={14} />
                        </button>
                      ))}
                    </div>
                  </section>
                )}
              </article>
            )}

            {!selectedReq && selectedOrphan && (
              <article className="req-card orphan-card">
                <div className="req-topline">
                  <span className="req-seq mono">
                    <span className="req-seq-k">ANOMALY REVIEW</span>
                    <span className="req-seq-slash">/</span>
                    孤立引用审查
                  </span>
                  <span className="status-pill pill-orphan pill-lg">
                    <Icon name="alertOctagon" size={14} />
                    孤立引用
                  </span>
                </div>
                <div className="req-id-row">
                  <h2 className="req-id-big mono is-orphan" data-testid="active-orphan-id">
                    {selectedOrphan.requirementId}
                  </h2>
                  <CopyButton text={selectedOrphan.requirementId} label={`未知 LLR 编号 ${selectedOrphan.requirementId}`} />
                  <span className="orphan-tag-chip mono">不在当前 DOORS 基线</span>
                </div>
                <h3 className="req-title">代码写出了一个基线里不存在的 LLR 编号</h3>
                <p className="req-text">
                  标注 <code className="inline-code">{selectedOrphan.tag} {selectedOrphan.rawValue}</code> 出现在源代码中，但{' '}
                  <strong className="mono">{selectedOrphan.requirementId}</strong> 不在当前 DOORS 快照的 {model.stats.requirements} 个对象里。
                  孤立引用<strong>不会计入有效锚点</strong>，也无法归属到任何一条已批准需求。
                </p>

                <section className="orphan-evidence-box" aria-label="孤立引用证据">
                  <div className="prov-head">
                    <span className="prov-head-title">
                      <Icon name="alertOctagon" size={13} />
                      CITATION EVIDENCE · 引用证据
                    </span>
                    <span className="prov-rule" aria-hidden="true" />
                    <span className="hash-tag hash-tag-rose mono">ORPHAN</span>
                  </div>
                  <dl className="prov-grid orphan-grid">
                    <div className="prov-cell">
                      <dt>标注标签</dt>
                      <dd className="mono">{selectedOrphan.tag}</dd>
                    </div>
                    <div className="prov-cell">
                      <dt>原始标注值</dt>
                      <dd className="mono">{selectedOrphan.rawValue}</dd>
                    </div>
                    <div className="prov-cell">
                      <dt>代码位置</dt>
                      <dd className="mono">{selectedOrphan.file}:{selectedOrphan.line}</dd>
                    </div>
                    <div className="prov-cell">
                      <dt>所在符号</dt>
                      <dd className="mono">{selectedOrphan.symbol}</dd>
                    </div>
                  </dl>
                  <p className="orphan-evidence-text">{selectedOrphan.evidence}</p>
                </section>

                <div className="orphan-why">
                  <div className="eyebrow">通常意味着什么 · POSSIBLE CAUSES</div>
                  <ul className="orphan-why-list">
                    <li>
                      <span className="why-num mono">01</span>
                      <span>
                        <strong>旧版或已作废编号</strong>：DOORS 需求已改号、拆分或删除，但代码注释未同步更新。
                      </span>
                    </li>
                    <li>
                      <span className="why-num mono">02</span>
                      <span>
                        <strong>标注录入错误</strong>：@satisfies 的 ID 拼写错误，实际想指向基线内另一条需求。
                      </span>
                    </li>
                  </ul>
                </div>

                <div className="gap-next is-orphan-next">
                  <div className="gap-next-title">
                    <Icon name="arrowUpRight" size={13} />
                    建议下一步
                  </div>
                  <p>{selectedOrphan.recommendation}</p>
                </div>

                <div className="gap-actions">
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => openRadar('orphan', selectedOrphan.id)}>
                    <Icon name="radar" size={14} />
                    在“覆盖与缺口”中查看
                  </button>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => openGraph({ kind: 'location', id: selectedOrphan.location?.uid ?? selectedOrphan.uid })}>
                    <Icon name="graph" size={14} />
                    在图谱中定位
                  </button>
                </div>
                <DispositionControl targetId={selectedOrphan.id} />
              </article>
            )}

            {!selectedReq && !selectedOrphan && (
              <div className="empty-state req-empty" role="status">
                <span className="empty-icon">
                  <Icon name="layers" size={22} />
                </span>
                <div className="empty-title">模型中没有可显示的需求</div>
                <div className="empty-desc">请确认 trace-model.json 的 requirements 数组非空，然后重新载入页面或点此刷新。</div>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => window.location.reload()}>
                  重新载入
                </button>
              </div>
            )}
          </div>
        </section>

        {/* ================================================= RIGHT: CODE EVIDENCE */}
        <CodeEvidence
          activeLoc={activeLoc}
          openFiles={openFiles}
          onSelectFile={handleSelectFile}
          onTokenClick={handleTokenClick}
        />
      </div>
    </div>
  );
}
