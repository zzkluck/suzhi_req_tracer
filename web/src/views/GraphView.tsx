import { useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';
import { Icon } from '../components/Icon';
import { buildGraphLayout, type GraphEdge, type GraphHeader, type GraphNodeItem } from '../lib/graphLayout';
import { SEVERITY_LABEL, type RawCodeLocation, type TraceModel, type ModelIndex, type RawRequirement } from '../lib/model';
import { useWorkspace } from '../state/workspace';

type GraphFilter = 'all' | 'covered' | 'gap' | 'orphan';

const truncate = (s: string, max: number): string => {
  const arr = Array.from(s);
  return arr.length > max ? `${arr.slice(0, max - 1).join('')}…` : s;
};

function nodePassesFilter(node: GraphNodeItem, filter: GraphFilter): boolean {
  if (filter === 'all') return true;
  if (filter === 'covered') return (node.kind === 'requirement' && node.status === 'covered') || (node.kind === 'location' && node.status === 'linked');
  if (filter === 'gap') return node.kind === 'requirement' && node.status === 'gap';
  return node.kind === 'ghost' || (node.kind === 'location' && node.status === 'orphan');
}

function edgePassesFilter(edge: GraphEdge, filter: GraphFilter): boolean {
  if (filter === 'all') return true;
  if (filter === 'covered') return edge.status === 'linked';
  if (filter === 'orphan') return edge.status === 'orphan';
  return false;
}

function nodeSearchText(node: GraphNodeItem): string {
  if (node.kind === 'requirement') return `${node.req.id} ${node.req.title} ${node.req.text} ${node.req.module} ${node.req.moduleVersion} ${node.status} 已锚定 追溯缺口`;
  if (node.kind === 'location') return `${node.loc.symbol} ${node.loc.file} ${node.loc.requirementId} ${node.loc.uid} ${node.loc.rawValue} ${node.loc.tag} ${node.loc.signature} ${node.loc.status} linked orphan 孤立引用`;
  return `${node.requirementId} 孤立引用 未解析 orphan ghost ${node.orphanUid} 不在基线`;
}

function graphNodeAria(node: GraphNodeItem, model: TraceModel, index: ModelIndex): string {
  if (node.kind === 'requirement') {
    const n = index.linkedByReq.get(node.id)?.length ?? 0;
    return `需求节点 ${node.req.id} ${node.req.title}，${n > 0 ? `已锚定，${n} 个有效代码锚点` : '追溯缺口，0 个锚点'}。按回车查看详情`;
  }
  if (node.kind === 'location') {
    return node.status === 'linked'
      ? `代码符号 ${node.loc.symbol}，有效锚点，${node.loc.file} 第 ${node.loc.tagLine} 行，解析到 ${node.loc.requirementId}。按回车查看详情`
      : `代码符号 ${node.loc.symbol}，孤立引用，${node.loc.file} 第 ${node.loc.tagLine} 行，标注值 ${node.loc.requirementId} 不在 DOORS 基线中。按回车查看详情`;
  }
  return `未解析的未知 LLR ${node.requirementId}，不在当前 DOORS 基线中。按回车查看详情`;
}

function selectedCheck(node: GraphNodeItem, focus: { kind: 'requirement' | 'location'; id: string } | null, selectedLoc: RawCodeLocation | null): boolean {
  if (!focus) return false;
  if (node.kind === 'requirement') return focus.kind === 'requirement' && node.id === focus.id;
  if (node.kind === 'location') return focus.kind === 'location' && node.id === focus.id;
  return focus.kind === 'location' && selectedLoc?.status === 'orphan' && selectedLoc.requirementId === node.requirementId;
}

export function GraphView() {
  const { model, index, graphFocus, setGraphFocus, openStudio, openRadar } = useWorkspace();
  const layout = useMemo(() => buildGraphLayout(model, index), [model, index]);
  const [filter, setFilter] = useState<GraphFilter>('all');
  const [query, setQuery] = useState('');
  const [hoverId, setHoverId] = useState<string | null>(null);
  const [hoverPos, setHoverPos] = useState<{ x: number; y: number } | null>(null);
  const [viewBox, setViewBox] = useState({ x: 0, y: 0, w: layout.width, h: layout.height });
  const [panning, setPanning] = useState(false);
  const stageRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const dragRef = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null);

  useEffect(() => {
    setViewBox({ x: 0, y: 0, w: layout.width, h: layout.height });
  }, [layout.width, layout.height]);

  // Validate focus against the current model; a stale focus simply behaves as "nothing selected".
  const validFocus = useMemo(() => {
    if (!graphFocus) return null;
    if (graphFocus.kind === 'requirement') return index.reqById.has(graphFocus.id) ? graphFocus : null;
    return index.locationByUid.has(graphFocus.id) ? graphFocus : null;
  }, [graphFocus, index]);

  const selectedLoc = validFocus?.kind === 'location' ? index.locationByUid.get(validFocus.id) ?? null : null;
  const selectedId = !validFocus ? null : validFocus.kind === 'requirement' ? `req:${validFocus.id}` : `loc:${validFocus.id}`;

  const nodeById = useMemo(() => new Map(layout.nodes.map((n) => [n.graphId, n])), [layout]);
  const adjacency = useMemo(() => {
    const map = new Map<string, string[]>();
    for (const e of layout.edges) {
      if (!map.has(e.from)) map.set(e.from, []);
      if (!map.has(e.to)) map.set(e.to, []);
      map.get(e.from)!.push(e.to);
      map.get(e.to)!.push(e.from);
    }
    return map;
  }, [layout]);

  const focusId = hoverId ?? selectedId;
  const relatedIds = useMemo(() => new Set(focusId ? adjacency.get(focusId) ?? [] : []), [focusId, adjacency]);

  const qTokens = useMemo(() => query.trim().toLowerCase().split(/\s+/).filter(Boolean), [query]);
  const searchMatches = useMemo<Set<string> | null>(() => {
    if (qTokens.length === 0) return null;
    const set = new Set<string>();
    for (const node of layout.nodes) {
      const hay = nodeSearchText(node).toLowerCase();
      if (qTokens.every((t) => hay.includes(t))) set.add(node.graphId);
    }
    return set;
  }, [qTokens, layout]);
  const searchKeep = useMemo<Set<string> | null>(() => {
    if (!searchMatches) return null;
    const keep = new Set(searchMatches);
    for (const e of layout.edges) {
      if (searchMatches.has(e.from)) keep.add(e.to);
      if (searchMatches.has(e.to)) keep.add(e.from);
    }
    return keep;
  }, [searchMatches, layout]);

  const filterCounts: Array<{ id: GraphFilter; label: string; count: number; tone: string }> = [
    { id: 'all', label: '全部', count: model.requirements.length + new Set(model.orphans.map((o) => o.requirementId)).size, tone: 'all' },
    { id: 'covered', label: '已锚定', count: model.stats.covered, tone: 'cyan' },
    { id: 'gap', label: '追溯缺口', count: model.gaps.length, tone: 'amber' },
    { id: 'orphan', label: '孤立引用', count: new Set(model.orphans.map((o) => o.requirementId)).size, tone: 'rose' },
  ];

  const hoveredNode = hoverId ? nodeById.get(hoverId) ?? null : null;

  const handleSelect = (node: GraphNodeItem) => {
    if (node.kind === 'requirement') setGraphFocus({ kind: 'requirement', id: node.id });
    else if (node.kind === 'location') setGraphFocus({ kind: 'location', id: node.id });
    else setGraphFocus({ kind: 'location', id: node.orphanUid });
  };

  const handleChangeFilter = (next: GraphFilter) => {
    setFilter(next);
    if (validFocus) {
      const selNode = nodeById.get(selectedId ?? '');
      const ghostSelected = validFocus.kind === 'location' && selectedLoc?.status === 'orphan';
      const stillVisible = selNode ? nodePassesFilter(selNode, next) : ghostSelected && next === 'orphan';
      if (!stillVisible) setGraphFocus(null);
    }
  };

  const zoomBy = (factor: number) => {
    setViewBox((prev) => {
      const nw = prev.w * factor;
      const nh = prev.h * factor;
      if (nw < layout.width * 0.5 || nw > layout.width * 1.5) return prev;
      const cx = prev.x + prev.w / 2;
      const cy = prev.y + prev.h / 2;
      return { x: cx - nw / 2, y: cy - nh / 2, w: nw, h: nh };
    });
    setHoverId(null);
  };
  const resetView = () => {
    setViewBox({ x: 0, y: 0, w: layout.width, h: layout.height });
    setHoverId(null);
  };
  const zoomPct = Math.round((layout.width / viewBox.w) * 100);

  const onPointerDown = (e: ReactPointerEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    if ((e.target as Element).closest('.gnode')) return;
    dragRef.current = { x: e.clientX, y: e.clientY, vx: viewBox.x, vy: viewBox.y };
    setPanning(true);
    setHoverId(null);
  };
  const onPointerMove = (e: ReactPointerEvent<SVGSVGElement>) => {
    const d = dragRef.current;
    if (!d) return;
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect) return;
    const dx = (e.clientX - d.x) * (viewBox.w / rect.width);
    const dy = (e.clientY - d.y) * (viewBox.h / rect.height);
    setViewBox((prev) => ({ ...prev, x: d.vx - dx, y: d.vy - dy }));
  };
  const endPan = () => {
    dragRef.current = null;
    setPanning(false);
  };

  useEffect(() => {
    if (!validFocus) return undefined;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      const el = document.activeElement;
      if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) return;
      setGraphFocus(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [validFocus, setGraphFocus]);

  const renderHeader = (h: GraphHeader) => {
    if (h.kind === 'column') {
      return (
        <g key={h.id} className="g-column-head" transform={`translate(${h.x} ${h.y})`} aria-hidden="true">
          <rect x={0} y={-8} width={10} height={10} rx={2.5} />
          <text className="g-column-title" x={17} y={2}>
            {h.title}
          </text>
          <text className="g-column-meta mono" x={h.width} y={2} textAnchor="end">
            {h.meta}
          </text>
          <line x1={0} y1={12} x2={h.width} y2={12} />
        </g>
      );
    }
    if (h.kind === 'file') {
      return (
        <g key={h.id} className="g-file-head" transform={`translate(${h.x} ${h.y})`} aria-hidden="true">
          <text className="g-file-title mono" x={0} y={13}>
            {h.title}
          </text>
          <text className="g-file-meta" x={h.width} y={13} textAnchor="end">
            {h.meta}
          </text>
          <line x1={0} y1={22} x2={h.width} y2={22} />
        </g>
      );
    }
    return (
      <g key={h.id} className="g-ghost-head" transform={`translate(${h.x} ${h.y})`} aria-hidden="true">
        <text className="g-ghost-title mono" x={0} y={10}>
          {h.title}
        </text>
      </g>
    );
  };

  return (
    <div className="view graph-view" aria-labelledby="graph-title">
      <header className="graph-head">
        <div className="studio-title-block">
          <div className="eyebrow">需求与代码锚点连线</div>
          <h1 id="graph-title" className="studio-title">
            证据图谱 <span className="studio-title-cn">辅助视图 · 从追溯工作台打开</span>
          </h1>
        </div>
        <div className="graph-head-metrics" aria-label="图谱统计">
          <span className="ghm-item">
            <i className="ghm-dot dot-cyan" aria-hidden="true" />
            <strong className="mono">{layout.edges.filter((e) => e.status === 'linked').length}</strong> 条已解析连线
          </span>
          <span className="ghm-item">
            <i className="ghm-dot dot-rose" aria-hidden="true" />
            <strong className="mono">{layout.edges.filter((e) => e.status === 'orphan').length}</strong> 条孤立连线
          </span>
          <span className="ghm-item">
            <i className="ghm-dot dot-amber" aria-hidden="true" />
            <strong className="mono">{model.gaps.length}</strong> 个缺口节点
          </span>
        </div>
      </header>

      <div className="graph-toolbar panel">
        <div className="graph-search">
          <span className="graph-search-ic">
            <Icon name="search" size={15} />
          </span>
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') setQuery('');
              if (e.key === 'Enter' && searchMatches) {
                const first = layout.nodes.find((n) => searchMatches.has(n.graphId));
                if (first) handleSelect(first);
              }
            }}
            placeholder="搜索 LLR、符号、文件或状态…"
            aria-label="在证据图谱中搜索需求、代码符号或状态"
            autoComplete="off"
            spellCheck={false}
          />
          {query && (
            <button type="button" className="graph-search-clear" onClick={() => setQuery('')} aria-label="清除图谱搜索">
              <Icon name="close" size={12} />
            </button>
          )}
          {searchMatches && (
            <span className={`graph-search-count${searchMatches.size === 0 ? ' is-empty' : ''}`} role="status">
              {searchMatches.size === 0 ? '无匹配节点' : `命中 ${searchMatches.size} 个节点`}
            </span>
          )}
        </div>
        <div className="graph-filters" role="group" aria-label="按节点状态筛选图谱">
          {filterCounts.map((f) => (
            <button
              key={f.id}
              type="button"
              className={`graph-filter tone-${f.tone}${filter === f.id ? ' is-active' : ''}`}
              aria-pressed={filter === f.id}
              onClick={() => handleChangeFilter(f.id)}
            >
              <i className="gf-dot" aria-hidden="true" />
              {f.label}
              <span className="mono">{f.count}</span>
            </button>
          ))}
        </div>
        <div className="graph-toolbar-spacer" />
        <div className="graph-edge-legend" aria-label="连线图例">
          <span><i className="gel-line gel-linked" aria-hidden="true" />@satisfies 已解析</span>
          <span><i className="gel-line gel-orphan" aria-hidden="true" />未解析引用</span>
        </div>
      </div>

      <div className={`graph-stage panel${panning ? ' is-panning' : ''}`} ref={stageRef} data-testid="graph-stage">
        <div className="graph-canvas-wrap">
          <svg
            ref={svgRef}
            className="graph-svg"
            viewBox={`${viewBox.x} ${viewBox.y} ${viewBox.w} ${viewBox.h}`}
            role="group"
            aria-label={`证据图谱：${layout.nodes.length} 个节点，${layout.edges.length} 条连线。可用 Tab 聚焦节点，回车查看详情；拖拽空白处平移。`}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={endPan}
            onPointerLeave={endPan}
            onPointerCancel={endPan}
          >
            <defs>
              <pattern id="tw-dotgrid" width="26" height="26" patternUnits="userSpaceOnUse">
                <circle cx="1" cy="1" r="0.72" fill="rgba(123,158,240,0.16)" />
              </pattern>
              <radialGradient id="tw-stage-glow" cx="28%" cy="36%" r="64%">
                <stop offset="0%" stopColor="#1c4a8a" stopOpacity="0.28" />
                <stop offset="58%" stopColor="#182b5e" stopOpacity="0.08" />
                <stop offset="100%" stopColor="#0a1122" stopOpacity="0" />
              </radialGradient>
              <linearGradient id="tw-ambient" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stopColor="#5be7ff" stopOpacity="0.05" />
                <stop offset="100%" stopColor="#8f7dff" stopOpacity="0.055" />
              </linearGradient>
            </defs>
            <rect x={-800} y={-800} width={layout.width + 1600} height={layout.height + 1600} fill="url(#tw-dotgrid)" aria-hidden="true" />
            <rect x={-800} y={-800} width={layout.width + 1600} height={layout.height + 1600} fill="url(#tw-stage-glow)" aria-hidden="true" pointerEvents="none" />
            <rect className="graph-svg-ambient" x={viewBox.x} y={viewBox.y} width={viewBox.w} height={viewBox.h} fill="url(#tw-ambient)" aria-hidden="true" pointerEvents="none" />

            <g className="graph-headers">{layout.headers.map(renderHeader)}</g>

            {/* Edges: base layer. Only connected edges light up for the focused node. */}
            <g className="graph-edges" aria-hidden="true">
              {layout.edges.map((edge) => {
                const inScope = edgePassesFilter(edge, filter);
                const isHi = !!focusId && (edge.from === focusId || edge.to === focusId);
                const searchState = searchMatches
                  ? searchMatches.has(edge.from) || searchMatches.has(edge.to)
                    ? 'is-search-hit'
                    : 'is-search-dim'
                  : '';
                const cls = [
                  'gedge',
                  `edge-${edge.status}`,
                  inScope ? '' : 'is-filtered-out',
                  focusId ? (isHi ? 'is-highlight' : 'is-dim') : '',
                  searchState,
                ]
                  .filter(Boolean)
                  .join(' ');
                return <path key={edge.id} d={edge.path} className={cls} data-edge-from={edge.from} data-edge-to={edge.to} />;
              })}
            </g>

            <g className="graph-nodes">
              {layout.nodes.map((node) => {
                const isSelected = selectedCheck(node, validFocus, selectedLoc);
                const isHovered = hoverId === node.graphId && !isSelected;
                const inScope = nodePassesFilter(node, filter);
                const isRelated = relatedIds.has(node.graphId);
                const isDim = !!focusId && !isSelected && !isHovered && !isRelated && node.graphId !== focusId;
                const searchCls = searchMatches
                  ? searchMatches.has(node.graphId)
                    ? 'is-search-hit'
                    : searchKeep?.has(node.graphId)
                      ? ''
                      : 'is-search-dim'
                  : '';
                const cls = [
                  'gnode',
                  node.kind === 'requirement' ? `gnode-req status-${node.status}` : node.kind === 'location' ? `gnode-loc status-${node.status}` : 'gnode-ghost',
                  inScope ? '' : 'is-filtered-out',
                  isSelected ? 'is-selected' : '',
                  isHovered ? 'is-hovered' : '',
                  isRelated && !isSelected ? 'is-related' : '',
                  isDim ? 'is-dim' : '',
                  searchCls,
                ]
                  .filter(Boolean)
                  .join(' ');
                const common = {
                  className: cls,
                  transform: `translate(${node.x} ${node.y})`,
                  role: 'button',
                  tabIndex: inScope ? 0 : -1,
                  'aria-pressed': isSelected,
                  'aria-label': graphNodeAria(node, model, index),
                  'data-node-id': node.kind === 'ghost' ? node.requirementId : node.id,
                  'data-node-kind': node.kind,
                  'data-graph-id': node.graphId,
                  onClick: (e: React.MouseEvent<SVGGElement>) => {
                    e.stopPropagation();
                    handleSelect(node);
                  },
                  onKeyDown: (e: React.KeyboardEvent<SVGGElement>) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      handleSelect(node);
                    }
                  },
                  onMouseEnter: (e: React.MouseEvent<SVGGElement>) => {
                    if (!inScope) return;
                    setHoverId(node.graphId);
                    const rect = stageRef.current?.getBoundingClientRect();
                    if (rect) setHoverPos({ x: e.clientX - rect.left, y: e.clientY - rect.top });
                  },
                  onMouseMove: (e: React.MouseEvent<SVGGElement>) => {
                    if (!inScope || hoverId !== node.graphId) return;
                    const rect = stageRef.current?.getBoundingClientRect();
                    if (rect) setHoverPos({ x: e.clientX - rect.left, y: e.clientY - rect.top });
                  },
                  onMouseLeave: () => {
                    setHoverId((cur) => (cur === node.graphId ? null : cur));
                  },
                  onFocus: () => {
                    setHoverId(node.graphId);
                    setHoverPos(null);
                  },
                  onBlur: () => {
                    setHoverId((cur) => (cur === node.graphId ? null : cur));
                  },
                } as const;

                if (node.kind === 'requirement') {
                  return (
                    <g key={node.graphId} {...common}>
                      <rect className="gnode-bg" width={node.w} height={node.h} rx={9} />
                      <rect className="gnode-accent" x={0} y={11} width={2.6} height={node.h - 22} rx={1.3} />
                      <text className="gnode-id mono" x={12} y={18}>
                        {node.req.id}
                      </text>
                      <circle className="gnode-state-dot" cx={node.w - 12} cy={16.5} r={3} />
                      <text className="gnode-title" x={12} y={33}>
                        {truncate(node.req.title, 13)}
                      </text>
                    </g>
                  );
                }
                if (node.kind === 'location') {
                  const orphan = node.status === 'orphan';
                  return (
                    <g key={node.graphId} {...common}>
                      <rect className="gnode-bg" width={node.w} height={node.h} rx={8} />
                      <circle className="gnode-loc-dot" cx={13} cy={node.h / 2} r={2.7} />
                      <text className={`gnode-symbol mono${orphan ? ' is-orphan' : ''}`} x={23} y={node.h / 2 + 3.6}>
                        {truncate(node.loc.symbol, orphan ? 22 : 26)}
                      </text>
                      {orphan && (
                        <text className="gnode-orphan-mark mono" x={node.w - 10} y={node.h / 2 + 3.6} textAnchor="end">
                          !
                        </text>
                      )}
                    </g>
                  );
                }
                return (
                  <g key={node.graphId} {...common}>
                    <rect className="gnode-bg" width={node.w} height={node.h} rx={9} strokeDasharray="5 4" />
                    <text className="gnode-id mono" x={12} y={17}>
                      {node.requirementId}
                    </text>
                    <circle className="gnode-state-dot" cx={node.w - 12} cy={15.5} r={3} />
                    <text className="gnode-title" x={12} y={31}>
                      未知 LLR · 不在当前基线
                    </text>
                  </g>
                );
              })}
            </g>
          </svg>
        </div>

        {/* ------------------------------- floating hints / zoom ------------------------------- */}
        <div className="graph-hint" aria-hidden="true">
          <span>
            <Icon name="compass" size={13} />
            悬浮预览相邻证据 · 点击节点查看详情
          </span>
          <span className="graph-hint-sep" />
          <span>拖动空白处平移</span>
        </div>
        <div className="graph-zoom" role="group" aria-label="图谱缩放">
          <button type="button" onClick={() => zoomBy(0.8)} aria-label="放大图谱" title="放大">
            <Icon name="zoomIn" size={16} />
          </button>
          <span className="graph-zoom-pct mono" aria-live="polite">
            {zoomPct}%
          </span>
          <button type="button" onClick={() => zoomBy(1.25)} aria-label="缩小图谱" title="缩小">
            <Icon name="zoomOut" size={16} />
          </button>
          <span className="graph-zoom-sep" aria-hidden="true" />
          <button type="button" onClick={resetView} aria-label="重置图谱视图" title="适应窗口">
            <Icon name="fit" size={15} />
          </button>
        </div>

        {hoveredNode && hoverPos && hoverNodeTooltip(hoveredNode, model, index, hoverPos, stageRef.current)}
        {validFocus ? <InspectorDock onClose={() => setGraphFocus(null)} /> : <EmptyDock />}
      </div>

      <span className="sr-only" role="status" aria-live="polite">
        {validFocus
          ? validFocus.kind === 'requirement'
            ? `已选中需求节点 ${validFocus.id}，详情已联动显示。`
            : `已选中代码符号节点，详情已联动显示。`
          : '未选中节点。'}
      </span>
    </div>
  );
}

/* ------------------------------------------------------------------ hover tooltip */

function hoverNodeTooltip(node: GraphNodeItem, model: TraceModel, index: ModelIndex, pos: { x: number; y: number }, stage: HTMLDivElement | null) {
  void model;
  const width = stage?.clientWidth ?? 1000;
  const height = stage?.clientHeight ?? 600;
  const left = Math.max(8, Math.min(pos.x + 18, width - 258));
  const top = Math.max(8, Math.min(pos.y + 20, height - 108));
  if (node.kind === 'requirement') {
    const n = index.linkedByReq.get(node.id)?.length ?? 0;
    const covered = n > 0;
    return (
      <div className="graph-tooltip" style={{ left, top }} role="tooltip">
        <div className="gtt-top">
          <i className={`gtt-dot ${covered ? 'dot-cyan' : 'dot-amber'}`} />
          <span className="mono gtt-id">{node.req.id}</span>
          <span className={`gtt-status ${covered ? 'is-cyan' : 'is-amber'}`}>{covered ? '已锚定' : '追溯缺口'}</span>
        </div>
        <div className="gtt-title">{node.req.title}</div>
        <div className="gtt-meta">{covered ? `${n} 个有效代码锚点 · 来自 @satisfies 标签` : '无有效代码锚点 · 存在追溯缺口'}</div>
        <div className="gtt-hint">点击联动详情并高亮相邻连线</div>
      </div>
    );
  }
  if (node.kind === 'location') {
    const orphan = node.status === 'orphan';
    return (
      <div className="graph-tooltip" style={{ left, top }} role="tooltip">
        <div className="gtt-top">
          <i className={`gtt-dot ${orphan ? 'dot-rose' : 'dot-cyan'}`} />
          <span className="mono gtt-id gtt-symbol">{node.loc.symbol}</span>
        </div>
        <div className="gtt-title">{orphan ? `孤立引用：@satisfies ${node.loc.rawValue} 不在 DOORS 基线中` : `@satisfies ${node.loc.rawValue} · 解析到 ${node.loc.requirementId}`}</div>
        <div className="gtt-meta mono">{node.loc.file} · 标签 L{node.loc.tagLine} → 锚点 L{node.loc.anchorLine}</div>
        <div className="gtt-hint">点击查看符号证据与下一步</div>
      </div>
    );
  }
  return (
    <div className="graph-tooltip" style={{ left, top }} role="tooltip">
      <div className="gtt-top">
        <i className="gtt-dot dot-rose" />
        <span className="mono gtt-id">{node.requirementId}</span>
        <span className="gtt-status is-rose">未知 LLR</span>
      </div>
      <div className="gtt-title">被代码 @satisfies 标注引用，但不在当前 DOORS 基线中</div>
      <div className="gtt-meta">孤立引用不计入有效锚点，也无法归属任何已批准需求</div>
      <div className="gtt-hint">点击定位到对应的代码符号</div>
    </div>
  );
}

/* ------------------------------------------------------------------ inspector dock */

function EmptyDock() {
  return (
    <aside className="graph-dock graph-dock-empty" aria-label="图谱节点检查器提示">
      <div className="gde-eyebrow eyebrow">NODE INSPECTOR</div>
      <div className="gde-art" aria-hidden="true">
        <span className="gde-orbit gde-orbit-a" />
        <span className="gde-orbit gde-orbit-b" />
        <span className="gde-art-ic">
          <Icon name="compass" size={24} />
        </span>
      </div>
      <h2 className="gde-title">点一个节点，沿着证据走</h2>
      <p className="gde-desc">悬浮可预览相邻连线；点击 LLR、代码符号或孤立引用节点，在此联动查看来源、状态与下一步动作。</p>
      <div className="gde-legend">
        <div className="gde-leg-row"><i className="gde-swatch sw-cyan" /><span>已锚定 LLR</span><small>≥1 个有效 @satisfies 锚点</small></div>
        <div className="gde-leg-row"><i className="gde-swatch sw-amber" /><span>追溯缺口</span><small>DOORS 有 LLR，代码无锚点</small></div>
        <div className="gde-leg-row"><i className="gde-swatch sw-rose sw-dashed" /><span>孤立引用</span><small>标注值不在 DOORS 基线中</small></div>
      </div>
      <div className="gde-foot">
        <Icon name="info" size={12} />
        连线只表示 @satisfies 标注的解析关系，不代表实现正确或验证充分。
      </div>
    </aside>
  );
}

function InspectorDock({ onClose }: { onClose: () => void }) {
  const { model, index, graphFocus, setGraphFocus, openStudio, openRadar } = useWorkspace();
  if (!graphFocus) return null;

  if (graphFocus.kind === 'requirement') {
    const req: RawRequirement | undefined = index.reqById.get(graphFocus.id);
    if (!req) return null;
    const linked = index.linkedByReq.get(req.id) ?? [];
    const covered = linked.length > 0;
    const gap = index.gapByReq.get(req.id);
    return (
      <aside className="graph-dock graph-detail" role="region" aria-label="图谱选中需求节点详情" data-testid="graph-detail">
        <header className="gd-head">
          <div>
            <div className="eyebrow">NODE INSPECTOR · 需求节点</div>
            <div className="gd-kind">DOORS LLR</div>
          </div>
          <button type="button" className="gd-close" onClick={onClose} aria-label="关闭节点详情">
            <Icon name="close" size={15} />
          </button>
        </header>
        <div className="gd-id-row">
          <span className="gd-id mono">{req.id}</span>
          <span className={`status-pill ${covered ? 'pill-covered' : 'pill-gap'}`}>
            <Icon name={covered ? 'shieldCheck' : 'shieldAlert'} size={13} />
            {covered ? '已锚定' : '追溯缺口'}
          </span>
        </div>
        <h2 className="gd-title">{req.title}</h2>
        <p className="gd-text">{req.text || '模型未提供需求正文。'}</p>
        <div className="gd-stats">
          <div className="gd-stat">
            <span>有效代码锚点</span>
            <strong className={`mono${covered ? '' : ' is-amber'}`}>{linked.length}</strong>
          </div>
          <div className="gd-stat">
            <span>DOORS 模块版本</span>
            <strong className="mono">{req.moduleVersion ? `v${req.moduleVersion}` : '—'}</strong>
          </div>
          <div className="gd-stat">
            <span>对象状态</span>
            <strong>{req.doorsStatus || '—'}</strong>
          </div>
        </div>

        <div className="gd-section">
          <div className="gd-section-head">
            <span className="eyebrow">CONNECTED EVIDENCE · 相邻证据</span>
            <span className="mono gd-count">{covered ? linked.length : 0}</span>
          </div>
          {covered ? (
            <div className="gd-links">
              {linked.map((loc) => (
                <button
                  key={loc.uid}
                  type="button"
                  className="gd-link"
                  onClick={() => setGraphFocus({ kind: 'location', id: loc.uid })}
                  title={`在图中选中代码符号 ${loc.symbol}`}
                >
                  <span className="gd-link-dot" aria-hidden="true" />
                  <span className="gd-link-copy">
                    <span className="gd-link-name mono">{loc.symbol}</span>
                    <span className="gd-link-file mono">{loc.file} · L{loc.tagLine} → 锚点 L{loc.anchorLine}</span>
                  </span>
                  <Icon name="chevronRight" size={13} />
                </button>
              ))}
            </div>
          ) : (
            <div className="gd-noedge">
              <Icon name="alertTriangle" size={14} />
              <span>此节点没有相邻的代码符号节点。没有连线本身就是缺口信号，而非“无需追溯”。</span>
            </div>
          )}
        </div>

        {!covered && gap && (
          <div className="gd-gap-note">
            <div className="gd-gap-note-head">
              <span>缺口说明</span>
              <span className={`sev-pill sev-${gap.severity}`}>
                <span className="sev-dot" />
                {SEVERITY_LABEL[gap.severity]}
              </span>
            </div>
            <p>{gap.reason}</p>
          </div>
        )}

        <div className="gd-actions">
          <button type="button" className="btn btn-primary btn-sm btn-glow gd-primary" onClick={() => openStudio(req.id)}>
            <Icon name="studio" size={14} />
            在 Trace Studio 中打开
            <Icon name="arrowRight" size={13} />
          </button>
          {!covered && gap && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => openRadar('gap', gap.id)}>
              <Icon name="radar" size={14} />
              查看缺口处置
            </button>
          )}
        </div>
        <div className="gd-foot">Esc 或点击 × 关闭 · 打开工作台后会带上当前选中节点</div>
      </aside>
    );
  }

  const loc = index.locationByUid.get(graphFocus.id);
  if (!loc) return null;
  const orphan = loc.status === 'orphan';
  const req = index.reqById.get(loc.requirementId);
  const orphanItem = index.orphanByUid.get(loc.uid);
  return (
    <aside className={`graph-dock graph-detail${orphan ? ' is-orphan' : ''}`} role="region" aria-label="图谱选中代码符号节点详情" data-testid="graph-detail">
      <header className="gd-head">
        <div>
          <div className="eyebrow">NODE INSPECTOR · 代码符号节点</div>
          <div className="gd-kind">CODE SYMBOL</div>
        </div>
        <button type="button" className="gd-close" onClick={onClose} aria-label="关闭节点详情">
          <Icon name="close" size={15} />
        </button>
      </header>
      <div className="gd-id-row">
        <span className={`gd-id gd-symbol-id mono${orphan ? ' is-orphan' : ''}`}>{loc.symbol}</span>
      </div>
      <div className="gd-pill-row">
        <span className={`status-pill ${orphan ? 'pill-orphan' : 'pill-covered'}`}>
          <Icon name={orphan ? 'alertOctagon' : 'anchor'} size={13} />
          {orphan ? '孤立引用' : '有效代码锚点'}
        </span>
        <span className="gd-tag-chip mono">{loc.tag} {loc.rawValue}</span>
      </div>
      <h2 className="gd-title gd-title-sm">{orphan ? '代码标注指向了基线之外的 LLR' : `由 @satisfies ${loc.rawValue} 解析到需求 ${loc.requirementId}`}</h2>

      <div className="gd-code-card">
        <div className="gd-code-row">
          <span className="gd-code-k">文件位置</span>
          <span className="mono gd-code-v">{loc.file}</span>
        </div>
        <div className="gd-code-lines">
          <span><i>L{loc.tagLine}</i> 标签行</span>
          <Icon name="arrowRight" size={11} />
          <span><i>L{loc.anchorLine}</i> 函数锚点</span>
          <Icon name="arrowRight" size={11} />
          <span><i>L{loc.endLine}</i> 结束</span>
        </div>
        {loc.signature && <div className="gd-code-signature mono" title={loc.signature}>{loc.signature}</div>}
      </div>

      <div className="gd-section">
        <div className="gd-section-head">
          <span className="eyebrow">{orphan ? 'UNRESOLVED REFERENCE · 未解析引用' : 'LINKED REQUIREMENT · 命中需求'}</span>
          <span className="mono gd-count">{orphan ? '0' : '1'}</span>
        </div>
        {orphan ? (
          <div className="gd-noedge is-orphan">
            <Icon name="alertOctagon" size={14} />
            <span>
              标注值 <strong className="mono">{loc.requirementId}</strong> 没有对应的 DOORS 对象。该符号未被计入任何 LLR 的有效锚点，覆盖率也不会因为它而增加。
            </span>
          </div>
        ) : (
          req && (
            <button type="button" className="gd-link gd-link-req" onClick={() => setGraphFocus({ kind: 'requirement', id: req.id })} title="在图中选中命中的需求节点">
              <span className="gd-link-dot is-violet" aria-hidden="true" />
              <span className="gd-link-copy">
                <span className="gd-link-name mono">{req.id}</span>
                <span className="gd-link-file">{req.title}</span>
              </span>
              <Icon name="chevronRight" size={13} />
            </button>
          )
        )}
        <p className={`gd-evidence-text${orphan ? ' is-orphan' : ''}`}>{loc.evidence || (orphanItem?.evidence ?? '模型未提供额外证据说明。')}</p>
      </div>

      {orphan && orphanItem && (
        <div className="gd-gap-note is-orphan">
          <div className="gd-gap-note-head">
            <span>建议下一步</span>
            <span className="sev-pill sev-major">
              <span className="sev-dot" />
              {SEVERITY_LABEL[orphanItem.severity]}
            </span>
          </div>
          <p>{orphanItem.recommendation}</p>
        </div>
      )}

      <div className="gd-actions">
        <button
          type="button"
          className="btn btn-primary btn-sm btn-glow gd-primary"
          onClick={() => openStudio(orphan ? undefined : loc.requirementId, orphan ? { orphanUid: loc.uid } : { locationUid: loc.uid })}
        >
          <Icon name="studio" size={14} />
          {orphan ? '在 Trace Studio 中审查孤立引用' : '在 Trace Studio 中定位源码'}
          <Icon name="arrowRight" size={13} />
        </button>
        {orphan && orphanItem && (
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => openRadar('orphan', orphanItem.id)}>
            <Icon name="radar" size={14} />
            打开孤立引用审查
          </button>
        )}
      </div>
      <div className="gd-foot">Esc 或点击 × 关闭 · 打开工作台后会带上当前选中节点</div>
    </aside>
  );
}
