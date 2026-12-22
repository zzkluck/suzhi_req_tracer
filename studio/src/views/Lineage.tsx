import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ViewId } from '../types';
import { Icon } from '../components/Icons';
import { extendedModel } from '../data/hierarchy';
import {
  ancestorIds,
  ancestorPathCount,
  ancestorPathsFor,
  buildFocusDataset,
  descendantIds,
  makeCodeReachability,
  requirementStatus,
  type FocusCodeBlock,
  type FocusDataset,
  type FocusRequirement,
} from '../data/focusModel';

export interface LineageIntent {
  id?: string;
  nonce: number;
}

let embeddedFocusDataset: FocusDataset | null = null;
let runtimeFocusLoad: Promise<{ dataset: FocusDataset; fellBack: boolean }> | null = null;

function getEmbeddedFocusDataset(): FocusDataset {
  if (!embeddedFocusDataset) embeddedFocusDataset = buildFocusDataset(extendedModel);
  return embeddedFocusDataset;
}

/**
 * The active snapshot URL is constant for a workbench page. Reuse one runtime
 * download/parse/index across visits to 聚焦追溯 instead of refetching the
 * multi-megabyte index and rebuilding every map on each navigation.
 */
function loadRuntimeFocusDataset(): Promise<{ dataset: FocusDataset; fellBack: boolean }> {
  if (!runtimeFocusLoad) {
    runtimeFocusLoad = fetch('./trace-model.extended.json', { cache: 'no-store' })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json() as Promise<unknown>;
      })
      .then((json) => ({ dataset: buildFocusDataset(json), fellBack: false }))
      .catch(() => ({ dataset: getEmbeddedFocusDataset(), fellBack: true }));
  }
  return runtimeFocusLoad;
}

type Scope = 'all' | 'TOP' | 'HLR' | 'LLR' | 'CODE';
type StatusFilter = 'all' | 'covered' | 'gap' | 'orphan';
type HitKind = 'req' | 'code';

interface SearchHit {
  key: string;
  kind: HitKind;
  id: string;
  score: number;
  order: number;
}

interface PathStep {
  kind: HitKind;
  id: string;
}

const PAGE_SIZE = 20;
const CHILD_PAGE_SIZE = 20;
const CODE_PAGE_SIZE = 8;
const PARENT_PAGE_SIZE = 6;
const PATH_PAGE_SIZE = 4;
const PATH_ENUM_CAP = 600;

const LEVEL_TEXT: Record<FocusRequirement['level'], string> = { TOP: '顶层需求', HLR: '高级需求', LLR: '低级需求' };
const LEVEL_SHORT: Record<FocusRequirement['level'], string> = { TOP: 'TOP', HLR: 'HLR', LLR: 'LLR' };

const EMPTY_COUNTS = { requirements: 0, TOP: 0, HLR: 0, LLR: 0, codeBlocks: 0, linkedCodeBlocks: 0, orphanCodeBlocks: 0, links: 0 };

function statusMatches(dataset: FocusDataset, kind: HitKind, id: string, status: StatusFilter): boolean {
  if (status === 'all') return true;
  if (kind === 'req') {
    const has = dataset.hasCode.get(id) === true && !dataset.traceGapByReq.has(id);
    if (status === 'covered') return has;
    if (status === 'gap') return !has;
    return false;
  }
  const block = dataset.codeById.get(id);
  if (!block) return false;
  if (status === 'orphan') return block.orphanIds.length > 0 && block.llrIds.length === 0;
  if (status === 'covered') return block.llrIds.length > 0;
  return false;
}

/**
 * Pure in-memory search over the normalized index. No DOM, no graph walk beyond
 * the requirement/code arrays. Exact IDs/symbols rank above partial matches.
 */
export function searchFocus(dataset: FocusDataset, rawQuery: string, scope: Scope, status: StatusFilter): SearchHit[] {
  const query = rawQuery.trim().toLowerCase();
  const tokens = query ? query.split(/\s+/).filter(Boolean) : [];
  const hits: SearchHit[] = [];
  if (scope === 'all' || scope === 'TOP' || scope === 'HLR' || scope === 'LLR') {
    for (const requirement of dataset.requirements) {
      if (scope !== 'all' && requirement.level !== scope) continue;
      if (!statusMatches(dataset, 'req', requirement.id, status)) continue;
      const folded = requirement.search ?? {
        id: requirement.id.toLowerCase(),
        title: requirement.title.toLowerCase(),
        text: requirement.text.toLowerCase(),
        hay: `${requirement.id} ${requirement.title} ${requirement.text}`.toLowerCase(),
      };
      if (tokens.length) {
        if (!tokens.every((token) => folded.hay.includes(token))) continue;
      }
      let score = 0;
      if (query) {
        const idLower = folded.id;
        const titleLower = folded.title;
        const textLower = folded.text;
        if (idLower === query) score += 1200;
        else if (idLower.includes(query)) score += 420;
        if (titleLower === query) score += 700;
        else if (titleLower.includes(query)) score += 170;
        if (textLower.includes(query)) score += 45;
        for (const token of tokens) {
          if (idLower.includes(token)) score += 50;
          if (titleLower.includes(token)) score += 22;
          if (textLower.includes(token)) score += 4;
        }
      }
      hits.push({ key: `req:${requirement.id}`, kind: 'req', id: requirement.id, score, order: requirement.order });
    }
  }
  if (scope === 'all' || scope === 'CODE') {
    for (let index = 0; index < dataset.codeBlocks.length; index += 1) {
      const block = dataset.codeBlocks[index];
      if (!statusMatches(dataset, 'code', block.id, status)) continue;
      if (tokens.length) {
        const hay = `${block.id} ${block.file} ${block.symbol} ${block.signature} ${block.llrIds.join(' ')} ${block.orphanIds.join(' ')}`.toLowerCase();
        if (!tokens.every((token) => hay.includes(token))) continue;
      }
      let score = 0;
      if (query) {
        const symbol = block.symbol.toLowerCase();
        const file = `${block.file}:${block.anchorLine}`.toLowerCase();
        const ids = `${block.llrIds.join(' ')} ${block.orphanIds.join(' ')}`.toLowerCase();
        if (symbol === query) score += 1400;
        else if (symbol.includes(query)) score += 560;
        if (file.includes(query) || block.file.toLowerCase() === query) score += 240;
        if (ids.split(/\s+/).includes(query)) score += 90;
        if (`${block.file}::${block.symbol}`.toLowerCase().includes(query)) score += 200;
        if (block.signature.toLowerCase().includes(query)) score += 25;
        for (const token of tokens) {
          if (symbol.includes(token)) score += 45;
          if (block.file.toLowerCase().includes(token)) score += 20;
          if (ids.includes(token)) score += 6;
        }
      }
      hits.push({ key: `code:${block.id}`, kind: 'code', id: block.id, score, order: 100000 + index });
    }
  }
  hits.sort((a, b) => b.score - a.score || a.order - b.order);
  return hits;
}

function formatNumber(value: number): string {
  return value.toLocaleString('en-US');
}

function snippetFor(requirement: FocusRequirement, query: string): string {
  const text = requirement.text;
  const needle = query.trim().toLowerCase().split(/\s+/)[0] ?? '';
  if (!needle) return text.length > 92 ? `${text.slice(0, 92)}…` : text;
  const at = text.toLowerCase().indexOf(needle);
  if (at < 0) return text.length > 92 ? `${text.slice(0, 92)}…` : text;
  const start = Math.max(0, at - 30);
  const end = Math.min(text.length, start + 104);
  return `${start > 0 ? '…' : ''}${text.slice(start, end)}${end < text.length ? '…' : ''}`;
}

function codeLabel(block: FocusCodeBlock): string {
  return `${block.file}:${block.anchorLine} ${block.symbol}`;
}

/** Canonical hash for a local focus (requirement id plain; code block prefixed). */
function selectionRouteHash(key: string | null): string {
  if (!key) return '#/lineage';
  const raw = key.startsWith('req:') ? key.slice(4) : key;
  return `#/lineage/${encodeURIComponent(raw)}`;
}

/**
 * 聚焦追溯 — search-first traceability for both the 24-row demo snapshot and
 * injected 6,000-row stress fixtures. Only one result page and the selected
 * item's local evidence chain are ever rendered; there is no whole-graph view.
 */
export function Lineage({
  onOpenRequirement,
  onNavigate,
  intent,
  demo = false,
}: {
  onOpenRequirement: (requirementId: string, locationUid?: string) => void;
  onNavigate: (view: ViewId) => void;
  intent?: LineageIntent | null;
  demo?: boolean;
}) {
  const [dataset, setDataset] = useState<FocusDataset | null>(() =>
    typeof window !== 'undefined' && !/^https?:$/.test(window.location.protocol) ? getEmbeddedFocusDataset() : null,
  );
  const [loadWarning, setLoadWarning] = useState<string | null>(null);
  const [query, setQuery] = useState(intent?.id ?? '');
  const [scope, setScope] = useState<Scope>('all');
  const [status, setStatus] = useState<StatusFilter>('all');
  const [page, setPage] = useState(1);
  const [highlight, setHighlight] = useState(0);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [textExpanded, setTextExpanded] = useState(false);
  const [parentPage, setParentPage] = useState(1);
  const [childPage, setChildPage] = useState(1);
  const [codePage, setCodePage] = useState(1);
  const [pathPage, setPathPage] = useState(1);
  const searchRef = useRef<HTMLInputElement>(null);
  const detailRef = useRef<HTMLElement>(null);

  // Prefer the sibling runtime index so a test/release can substitute a larger
  // snapshot by serving another trace-model.extended.json; file:// uses what is
  // embedded in the single HTML document.
  useEffect(() => {
    if (!/^https?:$/.test(window.location.protocol)) return;
    let alive = true;
    loadRuntimeFocusDataset().then(({ dataset: loaded, fellBack }) => {
      if (!alive) return;
      setDataset(loaded);
      if (fellBack) setLoadWarning('运行时索引读取失败，已回退到内嵌的快照索引。');
    });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (!dataset) return;
    setScope('all');
    setStatus('all');
    setPage(1);
    setHighlight(0);
    const rawId = intent?.id;
    if (!rawId) return;
    const key = rawId.startsWith('req:') || rawId.startsWith('code:')
      ? rawId
      : dataset.requirementById.has(rawId)
        ? `req:${rawId}`
        : dataset.codeById.has(rawId)
          ? `code:${rawId}`
          : null;
    if (!key) {
      setSelectedKey(null);
      setQuery(rawId);
      return;
    }
    if (key.startsWith('req:')) {
      setQuery(key.slice(4));
      setSelectedKey(key);
    } else {
      const block = dataset.codeById.get(key.slice(5));
      setQuery(block?.symbol ?? key.slice(5));
      setSelectedKey(key);
    }
  }, [dataset, intent?.id, intent?.nonce]);

  useEffect(() => {
    if (!dataset) return;
    const syncFromHash = () => {
      const hash = window.location.hash;
      if (!hash.startsWith('#/lineage')) return;
      const raw = hash.slice('#/lineage'.length).replace(/^\//, '').split('?')[0];
      let segment = '';
      try {
        segment = decodeURIComponent(raw);
      } catch {
        segment = '';
      }
      setScope('all');
      setStatus('all');
      setPage(1);
      setHighlight(0);
      if (!segment) {
        setSelectedKey(null);
        setQuery('');
        return;
      }
      if (segment.startsWith('code:')) {
        const block = dataset.codeById.get(segment.slice(5));
        if (block) {
          setSelectedKey(segment);
          setQuery(block.symbol);
          return;
        }
      }
      if (dataset.requirementById.has(segment)) {
        setSelectedKey(`req:${segment}`);
        setQuery(segment);
        return;
      }
      setSelectedKey(null);
      setQuery(segment);
    };
    window.addEventListener('popstate', syncFromHash);
    window.addEventListener('hashchange', syncFromHash);
    return () => {
      window.removeEventListener('popstate', syncFromHash);
      window.removeEventListener('hashchange', syncFromHash);
    };
  }, [dataset]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== '/' || event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT' || target.isContentEditable)) return;
      event.preventDefault();
      searchRef.current?.focus();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  useEffect(() => {
    setParentPage(1);
    setChildPage(1);
    setCodePage(1);
    setPathPage(1);
    setTextExpanded(false);
    if (detailRef.current) detailRef.current.scrollTop = 0;
  }, [selectedKey]);

  const reachCode = useMemo(() => (dataset ? makeCodeReachability(dataset) : null), [dataset]);

  const selection = useMemo(() => {
    if (!dataset || !selectedKey) return null;
    if (selectedKey.startsWith('req:')) {
      const requirement = dataset.requirementById.get(selectedKey.slice(4));
      return requirement ? ({ kind: 'req', requirement } as const) : null;
    }
    const block = dataset.codeById.get(selectedKey.slice(5));
    return block ? ({ kind: 'code', block } as const) : null;
  }, [dataset, selectedKey]);

  const orderedHits = useMemo<SearchHit[]>(() => (dataset ? searchFocus(dataset, query, scope, status) : []), [dataset, query, scope, status]);
  const totalHits = orderedHits.length;
  const pageCount = Math.max(1, Math.ceil(totalHits / PAGE_SIZE));
  const safePage = Math.min(Math.max(1, page), pageCount);
  const startMode = query.trim() === '' && scope === 'all' && status === 'all';
  const pageHits = startMode ? [] : orderedHits.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);
  const rangeStart = totalHits === 0 ? 0 : (safePage - 1) * PAGE_SIZE + 1;
  const rangeEnd = Math.min(totalHits, safePage * PAGE_SIZE);

  useEffect(() => {
    if (page > pageCount) setPage(pageCount);
  }, [page, pageCount]);

  // U-19: user-initiated focus changes explicitly push the canonical hash.
  // Browser popstate only syncs state from the URL (never pushes back), so Back
  // and Forward are never raced or rewritten. Hash forms: requirement id plain,
  // code blocks prefixed with `code:`.
  const syncLocationForSelection = useCallback((key: string | null) => {
    const desired = selectionRouteHash(key);
    if (window.location.hash === desired) return;
    try {
      window.history.pushState(null, '', desired);
    } catch {
      window.location.hash = desired;
    }
  }, []);

  const changeQuery = useCallback((value: string) => {
    setQuery(value);
    setScope('all');
    setStatus('all');
    setPage(1);
    setHighlight(0);
    setSelectedKey(null);
    syncLocationForSelection(null);
  }, [syncLocationForSelection]);

  const changeScope = useCallback((next: Scope) => {
    setScope(next);
    setPage(1);
    setHighlight(0);
    setSelectedKey(null);
    syncLocationForSelection(null);
  }, [syncLocationForSelection]);

  const changeStatus = useCallback((next: StatusFilter) => {
    setStatus(next);
    setPage(1);
    setHighlight(0);
    setSelectedKey(null);
    syncLocationForSelection(null);
  }, [syncLocationForSelection]);

  const clearSearch = useCallback(() => {
    setQuery('');
    setScope('all');
    setStatus('all');
    setPage(1);
    setHighlight(0);
    setSelectedKey(null);
    syncLocationForSelection(null);
    searchRef.current?.focus();
  }, [syncLocationForSelection]);

  const selectKey = useCallback((key: string | null) => {
    setSelectedKey(key);
    syncLocationForSelection(key);
  }, [syncLocationForSelection]);

  const chooseExample = useCallback(
    (value: string) => {
      if (!dataset) return;
      const first = searchFocus(dataset, value, 'all', 'all')[0];
      setQuery(value);
      setScope('all');
      setStatus('all');
      setPage(1);
      setHighlight(0);
      const key = first ? first.key : null;
      setSelectedKey(key);
      syncLocationForSelection(key);
      searchRef.current?.focus();
    },
    [dataset, syncLocationForSelection],
  );

  const detail = useMemo(() => {
    if (!dataset || !reachCode || !selection) return null;
    if (selection.kind === 'req') {
      const requirement = selection.requirement;
      const parentLinks = dataset.parentsByReq.get(requirement.id) ?? [];
      const childLinks = dataset.childrenByReq.get(requirement.id) ?? [];
      const ancestors = ancestorIds(dataset, requirement.id);
      const descendants = descendantIds(dataset, requirement.id);
      const rawPaths = ancestorPathsFor(dataset, requirement.id, PATH_ENUM_CAP);
      const pathTotal = ancestorPathCount(dataset, requirement.id);
      const upstreamPaths: PathStep[][] = rawPaths.map((path) => path.map((id) => ({ kind: 'req', id })));
      const allCode = requirement.level === 'LLR' ? dataset.codeByLlr.get(requirement.id) ?? [] : reachCode(requirement.id);
      const directCode = requirement.level === 'LLR' ? allCode : [];
      const indirectCode = requirement.level === 'LLR' ? [] : allCode;
      return {
        kind: 'req' as const,
        requirement,
        block: null,
        statusInfo: requirementStatus(dataset, requirement),
        traceGap: dataset.traceGapByReq.get(requirement.id) ?? null,
        directParents: parentLinks.map((link) => ({ id: link.upstreamId, requirement: dataset.requirementById.get(link.upstreamId)!, linkId: link.linkId ?? link.id })),
        directChildren: childLinks.map((link) => ({ id: link.downstreamId, requirement: dataset.requirementById.get(link.downstreamId)!, linkId: link.linkId ?? link.id })),
        directUpstreamForCode: [] as Array<{ id: string; requirement: FocusRequirement }>,
        upstreamPaths,
        upstreamPathCount: pathTotal,
        upstreamCount: ancestors.length,
        downstreamCount: descendants.length,
        directUpstreamCount: parentLinks.length,
        directDownstreamCount: childLinks.length,
        codeCount: allCode.length,
        directCode: directCode.map((block) => ({ block, relation: 'direct' as const })),
        indirectCode: indirectCode.map((block) => ({ block, relation: 'indirect' as const })),
        siblingBlocks: [] as FocusCodeBlock[],
        pathCount: pathTotal,
      };
    }
    const block = selection.block;
    const llrNodes = block.llrIds.map((id) => dataset.requirementById.get(id)).filter((value): value is FocusRequirement => Boolean(value));
    const upstreamSet = new Set<string>();
    const upstreamPaths: PathStep[][] = [];
    let pathTotal = 0;
    for (const llrId of block.llrIds) {
      upstreamSet.add(llrId);
      for (const ancestor of ancestorIds(dataset, llrId)) upstreamSet.add(ancestor);
      pathTotal += ancestorPathCount(dataset, llrId);
      for (const path of ancestorPathsFor(dataset, llrId, PATH_ENUM_CAP)) {
        if (upstreamPaths.length >= PATH_ENUM_CAP) break;
        upstreamPaths.push([...path.map((id) => ({ kind: 'req' as const, id })), { kind: 'code' as const, id: block.id }]);
      }
    }
    const seenBlocks = new Set<string>();
    const siblingBlocks: FocusCodeBlock[] = [];
    for (const llrId of block.llrIds) {
      for (const candidate of dataset.codeByLlr.get(llrId) ?? []) {
        if (candidate.id !== block.id && !seenBlocks.has(candidate.id)) {
          seenBlocks.add(candidate.id);
          siblingBlocks.push(candidate);
        }
      }
    }
    return {
      kind: 'code' as const,
      requirement: null,
      block,
      statusInfo: block.llrIds.length > 0 ? { code: 'ok' as const, label: '已标注代码锚点', tone: 'ok' as const } : { code: 'orphan' as const, label: '孤立引用 · 未定义', tone: 'danger' as const },
      traceGap: null,
      directParents: [],
      directChildren: [],
      directUpstreamForCode: llrNodes.map((requirement) => ({ id: requirement.id, requirement })),
      upstreamPaths,
      upstreamPathCount: pathTotal,
      upstreamCount: upstreamSet.size,
      downstreamCount: 0,
      directUpstreamCount: llrNodes.length,
      directDownstreamCount: 0,
      codeCount: 1,
      directCode: [] as Array<{ block: FocusCodeBlock; relation: 'direct' | 'indirect' }>,
      indirectCode: [] as Array<{ block: FocusCodeBlock; relation: 'direct' | 'indirect' }>,
      siblingBlocks,
      pathCount: pathTotal,
    };
  }, [dataset, reachCode, selection]);

  // paging slices — every collection rendered in the DOM is bounded.
  const parentSlice = detail?.kind === 'req' ? detail.directParents.slice((parentPage - 1) * PARENT_PAGE_SIZE, parentPage * PARENT_PAGE_SIZE) : [];
  const parentPages = Math.max(1, Math.ceil((detail?.kind === 'req' ? detail.directParents.length : 0) / PARENT_PAGE_SIZE));
  const childSlice = detail?.kind === 'req' ? detail.directChildren.slice((childPage - 1) * CHILD_PAGE_SIZE, childPage * CHILD_PAGE_SIZE) : [];
  const childPages = Math.max(1, Math.ceil((detail?.kind === 'req' ? detail.directChildren.length : 0) / CHILD_PAGE_SIZE));
  const pathSlice = detail ? detail.upstreamPaths.slice((pathPage - 1) * PATH_PAGE_SIZE, pathPage * PATH_PAGE_SIZE) : [];
  const pathPages = Math.max(1, Math.ceil((detail?.upstreamPaths.length ?? 0) / PATH_PAGE_SIZE));
  const displayCodeBlocks: Array<{ block: FocusCodeBlock; relation: 'direct' | 'indirect' | 'sibling' }> = detail
    ? detail.kind === 'req'
      ? [...detail.directCode, ...detail.indirectCode]
      : detail.siblingBlocks.map((block) => ({ block, relation: 'sibling' as const }))
    : [];
  const codeSlice = displayCodeBlocks.slice((codePage - 1) * CODE_PAGE_SIZE, codePage * CODE_PAGE_SIZE);
  const codePages = Math.max(1, Math.ceil(displayCodeBlocks.length / CODE_PAGE_SIZE));

  const counts = dataset?.counts ?? EMPTY_COUNTS;
  const scopeOptions: Array<[Scope, string, number]> = [
    ['all', '全部', counts.requirements + counts.codeBlocks],
    ['TOP', '顶层需求', counts.TOP],
    ['HLR', '高级需求', counts.HLR],
    ['LLR', '低级需求', counts.LLR],
    ['CODE', '代码位置', counts.codeBlocks],
  ];
  const examples = [
    dataset?.requirementById.has('SSY-HLR-005') ? 'SSY-HLR-005' : dataset?.requirements.find((requirement) => requirement.level === (dataset.meta.scaled ? 'TOP' : 'HLR'))?.id,
    dataset?.requirementById.has('SSY-LLR-001') ? 'SSY-LLR-001' : dataset?.requirements.find((requirement) => requirement.level === 'LLR')?.id,
    dataset?.codeBlocks.some((block) => block.symbol === 'adm_alert_update')
      ? 'adm_alert_update'
      : dataset?.codeBlocks.find((block) => block.status === 'linked')?.symbol,
  ].filter((value): value is string => Boolean(value));
  const decompositionGaps = dataset?.traceGaps ?? [];
  const primaryDecomposeGaps = decompositionGaps.filter((gap) => gap.missing === 'downstream' && (gap.level ?? (dataset?.requirementById.get(gap.requirementId)?.level) ?? '') === 'HLR');

  const openStudioForLlr = (llrId: string, block?: FocusCodeBlock) => {
    if (!dataset) return;
    const candidates = block ? [block] : dataset.codeByLlr.get(llrId) ?? [];
    let uid: string | undefined;
    for (const candidate of candidates) {
      const match = candidate.locationUids.find((locationUid) => dataset.requirementById.get(llrId)?.id === llrId);
      if (match) {
        uid = match;
        break;
      }
    }
    onOpenRequirement(llrId, uid);
  };

  const openStudioForBlock = (block: FocusCodeBlock) => {
    if (!dataset) return;
    if (block.llrIds.length > 0) onOpenRequirement(block.llrIds[0], block.locationUids[0]);
    else if (block.orphanIds.length > 0) onOpenRequirement(block.orphanIds[0], block.locationUids[0]);
  };

  const renderPathStep = (step: PathStep, isCurrent: boolean, keySuffix: string) => {
    if (!dataset) return null;
    if (step.kind === 'req') {
      const requirement = dataset.requirementById.get(step.id);
      const text = requirement ? `${requirement.id}` : step.id;
      return isCurrent ? (
        <span key={keySuffix} className={`focus-path-step is-current step-${requirement?.level.toLowerCase() ?? 'llr'}`} data-focus-path-step={step.id}>{text}</span>
      ) : (
        <button key={keySuffix} type="button" className={`focus-path-step step-${requirement?.level.toLowerCase() ?? 'llr'}`} data-focus-path-step={step.id} onClick={() => selectKey(`req:${step.id}`)} title={requirement?.title}>
          {text}
        </button>
      );
    }
    const block = dataset.codeById.get(step.id);
    if (!block) return null;
    return isCurrent ? (
      <span key={keySuffix} className="focus-path-step focus-path-code is-current" data-focus-path-step={block.id}>{codeLabel(block)}</span>
    ) : (
      <button key={keySuffix} type="button" className="focus-path-step focus-path-code" data-focus-path-step={block.id} onClick={() => selectKey(`code:${block.id}`)} title={block.signature}>
        {codeLabel(block)}
      </button>
    );
  };

  return (
    <main className="view focus-view" data-view="lineage" data-focus-ready={dataset ? 'true' : 'false'} data-focus-total-req={counts.requirements} data-focus-total-links={counts.links} data-focus-total-code={counts.codeBlocks} data-focus-scaled={counts.requirements > 1000 ? 'true' : 'false'}>
      <div className="focus-container">
        <header className="focus-heading">
          <div className="focus-heading-copy">
            <div className="focus-titleline">
              <h1>聚焦追溯</h1>
              <span className="focus-title-tag">检索优先 · 局部展开</span>
            </div>
            <p>先按编号、标题、正文关键词或代码符号找一条，再围绕它查看真实上下游与代码锚点。只为当前结果页和选中焦点构建视图。</p>
          </div>
          <div className="focus-metrics" aria-label="当前索引规模">
            <div className="focus-metric"><span>需求</span><strong data-focus-metric="req">{formatNumber(counts.requirements)}</strong><small>顶层 {formatNumber(counts.TOP)} · 高级 {formatNumber(counts.HLR)} · 低级 {formatNumber(counts.LLR)}</small></div>
            <div className="focus-metric"><span>追溯链接</span><strong data-focus-metric="links">{formatNumber(counts.links)}</strong><small>真实派生 / 细化关系</small></div>
            <div className="focus-metric"><span>代码位置</span><strong data-focus-metric="code">{formatNumber(counts.codeBlocks)}</strong><small>已标注 {formatNumber(counts.linkedCodeBlocks)} · 孤立 {formatNumber(counts.orphanCodeBlocks)}</small></div>
            <div className={`focus-metric ${decompositionGaps.length ? 'is-gap' : ''}`}><span>层间缺口</span><strong data-focus-metric="gaps">{formatNumber(decompositionGaps.length)}</strong><small>未分解到 LLR</small></div>
          </div>
        </header>

        <section className="focus-search-card" aria-label="检索需求或代码位置">
          <div className="focus-search-row">
            <div className="focus-search">
              <Icon name="search" size={18} />
              <input
                ref={searchRef}
                type="search"
                value={query}
                onChange={(event) => changeQuery(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') {
                    if (pageHits.length > 0) {
                      event.preventDefault();
                      const picked = pageHits[Math.min(highlight, pageHits.length - 1)];
                      selectKey(picked.key);
                    }
                  } else if (event.key === 'ArrowDown') {
                    if (pageHits.length > 0) {
                      event.preventDefault();
                      setHighlight((index) => (index + 1) % pageHits.length);
                    }
                  } else if (event.key === 'ArrowUp') {
                    if (pageHits.length > 0) {
                      event.preventDefault();
                      setHighlight((index) => (index - 1 + pageHits.length) % pageHits.length);
                    }
                  } else if (event.key === 'Escape') {
                    event.preventDefault();
                    if (query) changeQuery('');
                    else event.currentTarget.blur();
                  }
                }}
                placeholder="搜索需求 ID、中文标题/正文关键词、代码符号或文件名…"
                aria-label="检索需求编号、标题、正文关键词、代码符号或文件名"
                data-focus-search
                autoComplete="off"
                spellCheck={false}
              />
              {query ? (
                <button type="button" className="focus-search-clear" data-action="focus-clear-search" aria-label="清空检索" onClick={() => changeQuery('')}>
                  <Icon name="close" size={12} />
                </button>
              ) : (
                <kbd className="focus-slash">/</kbd>
              )}
            </div>
            <label className="focus-status-select">
              <span>状态</span>
              <select value={status} onChange={(event) => changeStatus(event.target.value as StatusFilter)} data-focus-status aria-label="按状态筛选">
                <option value="all">全部状态</option>
                <option value="covered">有代码锚点</option>
                <option value="gap">缺口 / 无代码</option>
                <option value="orphan">孤立引用</option>
              </select>
            </label>
          </div>
          <div className="focus-scope-row">
            <div className="focus-scope" role="group" aria-label="按层级或代码位置限定检索范围">
              {scopeOptions.map(([value, label, count]) => (
                <button key={value} type="button" className={`focus-scope-btn ${scope === value ? 'is-active' : ''}`} aria-pressed={scope === value} data-focus-scope={value} data-focus-scope-count={count} onClick={() => changeScope(value)}>
                  {label}<span>{formatNumber(count)}</span>
                </button>
              ))}
            </div>
            <span className="focus-search-hint"><span className="focus-keycap">↑↓</span> 选择 <span className="focus-keycap">Enter</span> 聚焦 <span className="focus-keycap">Esc</span> 清空 <span className="focus-keycap">/</span> 搜索</span>
          </div>
        </section>

        {decompositionGaps.length > 0 && (
          <div className="focus-gapbar" role="note" data-focus-gap-banner data-gap-count={decompositionGaps.length}>
            <span className="focus-gapbar-icon"><Icon name="warning" size={14} /></span>
            <strong>追溯缺口 {formatNumber(decompositionGaps.length)} 处{primaryDecomposeGaps.length > 0 ? ` · ${formatNumber(primaryDecomposeGaps.length)} 处尚未分解到 LLR` : ''}</strong>
            {primaryDecomposeGaps.slice(0, primaryDecomposeGaps.length <= 3 ? primaryDecomposeGaps.length : 2).map((gap) => (
              <button key={gap.requirementId} type="button" className="focus-gap-jump" data-gap-jump={gap.requirementId} onClick={() => { setStatus('all'); setScope('all'); setQuery(''); setPage(1); selectKey(`req:${gap.requirementId}`); }}>
                <code>{gap.requirementId}</code> 尚未分解到 LLR
                <Icon name="arrowRight" size={12} />
              </button>
            ))}
            {decompositionGaps.length > primaryDecomposeGaps.slice(0, 2).length && <span className="focus-gap-more">另有 {formatNumber(decompositionGaps.length - primaryDecomposeGaps.slice(0, 2).length)} 处其他追溯缺口，可用状态筛选「缺口 / 无代码」查看</span>}
            <span className="focus-gapbar-note">未分解到 LLR ≠ 代码缺陷，需需求负责人核实</span>
          </div>
        )}

        <div className="focus-workspace">
          <section className="focus-results-card" aria-label="检索结果">
            <header className="focus-results-head">
              <div className="focus-section-title">
                <span className="focus-kicker">检索结果</span>
                <span className="focus-results-context">{query.trim() ? `“${query.trim()}”` : scope !== 'all' ? scopeOptions.find(([value]) => value === scope)?.[1] : '全部索引'}</span>
              </div>
              <div className="focus-results-count" aria-live="polite" data-focus-results-total={totalHits} data-focus-page={safePage} data-focus-range={`${rangeStart}-${rangeEnd}`}>
                {startMode ? `已索引 ${formatNumber(counts.requirements)} 条需求 · ${formatNumber(counts.codeBlocks)} 个代码位置` : `共 ${formatNumber(totalHits)} 条${totalHits ? ` · 第 ${formatNumber(rangeStart)}–${formatNumber(rangeEnd)} 条` : ''}`}
              </div>
            </header>

            {startMode ? (
              <div className="focus-start" data-focus-start>
                <span className="focus-start-icon"><Icon name="locate" size={24} /></span>
                <strong>输入一条需求或代码位置，开始聚焦追溯</strong>
                {demo ? (
                  <p>可搜编号（如 <code>SSY-HLR-005</code>）、中文关键词（如 <code>看门狗</code>）、函数符号（如 <code>adm_alert_update</code>）或文件名。结果分页显示，不会把 {formatNumber(counts.requirements)} 条需求铺成一张图。</p>
                ) : (
                  <p>可搜编号（如 <code>{examples[0] ?? '需求编号'}</code>）、中文关键词、函数符号（如 <code>{examples[2] ?? '函数符号'}</code>）或文件名。结果分页显示，不会把 {formatNumber(counts.requirements)} 条需求铺成一张图。</p>
                )}
                <div className="focus-example-label">试试真实示例</div>
                <div className="focus-examples">
                  {examples.map((value, index) => (
                    <button key={value} type="button" className="focus-example" data-focus-example={value} onClick={() => chooseExample(value)}>
                      <span>{index === 2 ? '代码符号' : '需求编号'}</span><code>{value}</code><Icon name="arrowRight" size={12} />
                    </button>
                  ))}
                </div>
                <div className="focus-start-note"><Icon name="info" size={13} />也可直接选择上方的层级范围（如「低级需求」）浏览第一页；任意节点都只展开它自己的局部证据链。</div>
              </div>
            ) : totalHits === 0 ? (
              <div className="focus-no-results" role="status" data-focus-no-results>
                <span className="focus-empty-icon"><Icon name="search" size={22} /></span>
                <strong>没有找到匹配的需求或代码位置</strong>
                <p>已按当前关键词、层级范围与状态筛选检查。请换一个编号、中文词或函数名；系统不会为找不到的查询猜测关联。</p>
                <button type="button" className="btn btn-secondary btn-sm" onClick={clearSearch}>清除检索与筛选</button>
              </div>
            ) : (
              <>
                <div className="focus-result-list" role="list" aria-label={`检索结果第 ${safePage} 页`}>
                  {pageHits.map((hit, index) => {
                    const isHighlighted = index === Math.min(highlight, pageHits.length - 1);
                    const isSelected = selectedKey === hit.key;
                    if (hit.kind === 'req') {
                      const requirement = dataset!.requirementById.get(hit.id)!;
                      const st = requirementStatus(dataset!, requirement);
                      return (
                        <button
                          key={hit.key}
                          type="button"
                          role="listitem"
                          className={`focus-result-row ${isHighlighted ? 'is-highlighted' : ''} ${isSelected ? 'is-selected' : ''}`}
                          data-focus-result={hit.key}
                          data-focus-result-kind="req"
                          data-focus-result-id={hit.id}
                          aria-current={isSelected ? 'true' : undefined}
                          onClick={() => selectKey(hit.key)}
                        >
                          <span className={`focus-type-pill level-${requirement.level.toLowerCase()}`}>{LEVEL_SHORT[requirement.level]}</span>
                          <span className="focus-result-copy">
                            <span className="focus-result-titleline"><code>{requirement.id}</code><strong>{requirement.title}</strong></span>
                            <span className="focus-result-snippet">{snippetFor(requirement, query)}</span>
                          </span>
                          <span className={`focus-result-status status-${st.tone}`}>{st.label}</span>
                          <Icon name="chevronRight" size={14} />
                        </button>
                      );
                    }
                    const block = dataset!.codeById.get(hit.id)!;
                    const orphan = block.llrIds.length === 0;
                    return (
                      <button
                        key={hit.key}
                        type="button"
                        role="listitem"
                        className={`focus-result-row ${isHighlighted ? 'is-highlighted' : ''} ${isSelected ? 'is-selected' : ''} ${orphan ? 'is-orphan' : ''}`}
                        data-focus-result={hit.key}
                        data-focus-result-kind="code"
                        data-focus-result-id={block.id}
                        aria-current={isSelected ? 'true' : undefined}
                        onClick={() => selectKey(hit.key)}
                      >
                        <span className={`focus-type-pill ${orphan ? 'level-orphan' : 'level-code'}`}>{orphan ? '孤立' : '代码'}</span>
                        <span className="focus-result-copy">
                          <span className="focus-result-titleline"><code>{block.symbol}</code><strong className="focus-result-file">{block.file}:{block.anchorLine}</strong></span>
                          <span className="focus-result-snippet focus-code-satisfies">
                            {orphan ? `@satisfies ${block.orphanIds.join(', ')} · 编号未定义，不猜测归属` : block.llrIds.map((id) => `@satisfies ${id}`).join(' · ')}
                          </span>
                        </span>
                        <span className={`focus-result-status ${orphan ? 'status-danger' : 'status-ok'}`}>{orphan ? '孤立引用' : '函数块'}</span>
                        <Icon name="chevronRight" size={14} />
                      </button>
                    );
                  })}
                </div>
                <footer className="focus-pagination" data-focus-pagination>
                  <span className="focus-page-summary">第 {formatNumber(safePage)} / {formatNumber(pageCount)} 页 · 每页 {PAGE_SIZE} 条</span>
                  <div className="focus-page-actions">
                    <button type="button" className="focus-page-btn" data-action="focus-first-page" disabled={safePage <= 1} onClick={() => { setPage(1); setHighlight(0); }}>首页</button>
                    <button type="button" className="focus-page-btn" data-action="focus-prev-page" disabled={safePage <= 1} onClick={() => { setPage((value) => Math.max(1, value - 1)); setHighlight(0); }}>上一页</button>
                    <button type="button" className="focus-page-btn" data-action="focus-next-page" disabled={safePage >= pageCount} onClick={() => { setPage((value) => Math.min(pageCount, value + 1)); setHighlight(0); }}>下一页</button>
                    <button type="button" className="focus-page-btn" data-action="focus-last-page" disabled={safePage >= pageCount} onClick={() => { setPage(pageCount); setHighlight(0); }}>末页</button>
                  </div>
                </footer>
              </>
            )}
          </section>

          <aside className="focus-detail" aria-label="当前焦点的局部证据链" data-focus-detail={selectedKey ?? ''} data-focus-detail-kind={detail ? detail.kind : 'EMPTY'} ref={detailRef}>
            {!detail && (
              <div className="focus-detail-empty" data-focus-detail-empty>
                <span className="focus-detail-empty-icon"><Icon name="layers" size={24} /></span>
                <strong>尚未选择焦点</strong>
                <p>从左侧检索结果选择一条需求或代码位置；这里只展示它的身份、原文、上游路径、分页下游与关联代码位置，不渲染全量图谱。</p>
                <ul className="focus-detail-empty-list">
                  <li><span>1</span>检索或点示例，结果按相关度列出并分页</li>
                  <li><span>2</span>Enter 或点击某条结果，聚焦它的局部证据链</li>
                  <li><span>3</span>在详情里点击上下游项或代码位置，继续顺着真实链接切换焦点</li>
                </ul>
                {loadWarning && <p className="focus-load-warning"><Icon name="warning" size={13} />{loadWarning}</p>}
              </div>
            )}

            {detail && detail.kind === 'req' && (
              <>
                <header className="focus-detail-head">
                  <div className="focus-detail-kicker">
                    <span className={`focus-level-badge level-${detail.requirement.level.toLowerCase()}`}>{LEVEL_TEXT[detail.requirement.level]} · {detail.requirement.level}</span>
                    <code className="focus-detail-id">{detail.requirement.id}</code>
                    <span className={`focus-status-badge tone-${detail.statusInfo.tone}`} data-focus-status-label={detail.statusInfo.code}>{detail.statusInfo.label}</span>
                  </div>
                  <h2 className="focus-detail-title">{detail.requirement.title}</h2>
                  <div className="focus-text-wrap">
                    <p className={`focus-detail-text ${textExpanded ? 'is-expanded' : 'is-clamped'}`}>{detail.requirement.text}</p>
                    {detail.requirement.text.length > 130 && (
                      <button type="button" className="focus-text-toggle" data-action="focus-toggle-text" aria-expanded={textExpanded} onClick={() => setTextExpanded((value) => !value)}>
                        {textExpanded ? '收起原文' : `展开完整原文（${detail.requirement.text.length} 字）`}
                      </button>
                    )}
                  </div>
                  {detail.requirement.source?.module && (
                    <p className="focus-detail-source"><Icon name="file" size={12} />DOORS · {detail.requirement.source.module.split('/').pop()} · {detail.requirement.source.file ?? '快照'} 第 {detail.requirement.source.row ?? '—'} 行 · {detail.requirement.source.moduleVersion ?? ''}</p>
                  )}
                  {detail.statusInfo.code === 'decompose-gap' && (
                    <div className="focus-gap-card" data-focus-gap-card="decompose">
                      <div className="focus-gap-card-head"><Icon name="warning" size={14} /><strong>层间追溯缺口 · 尚未分解到 LLR</strong></div>
                      <p>该高级需求由 TOP 父需求派生，但当前快照中没有任何 HLR→LLR 链接。<strong>未分解到 LLR ≠ 代码缺陷</strong>：可能尚未分解、链接漏导或快照不完整，需由需求负责人核实；本页保持可上溯，不推断子需求或代码。</p>
                    </div>
                  )}
                  {detail.statusInfo.code === 'top-decompose-gap' && (
                    <div className="focus-gap-card" data-focus-gap-card="decompose">
                      <div className="focus-gap-card-head"><Icon name="warning" size={14} /><strong>层间追溯缺口 · 尚未分解到高级需求</strong></div>
                      <p>该顶层需求在当前快照中没有任何 TOP→HLR 链接。<strong>未分解到 HLR ≠ 代码缺陷</strong>：可能尚未分解、链接漏导或快照不完整；本页不推断高级/低级需求或代码实现。</p>
                    </div>
                  )}
                  {detail.statusInfo.code === 'upstream-gap' && (
                    <div className="focus-gap-card focus-gap-card-soft" data-focus-gap-card="upstream">
                      <div className="focus-gap-card-head"><Icon name="warning" size={14} /><strong>上游追溯缺口 · 未找到上级链接</strong></div>
                      <p>该需求在快照中存在，但没有任何来自上级需求的追溯链接。上游为空，不猜测或补造父需求；这不等于需求无效，也不等同于代码缺陷，请由需求负责人核实链接是否漏导。</p>
                    </div>
                  )}
                  {detail.statusInfo.code === 'gap' && detail.requirement.level === 'LLR' && (
                    <div className="focus-gap-card focus-gap-card-soft" data-focus-gap-card="code">
                      <div className="focus-gap-card-head"><Icon name="warning" size={14} /><strong>LLR → 代码缺口 · 未观测到有效代码锚点</strong></div>
                      <p>该低级需求已定义，但当前基础模型没有观测到指向它的有效 <code>@satisfies</code> 标注。这是需求到代码的覆盖缺口，不等同于软件缺陷；本页不推测实现。</p>
                    </div>
                  )}
                </header>

                <div className="focus-summary-metrics" data-focus-summary>
                  <div className="focus-stat" data-focus-stat="upstream"><span>上游</span><strong>{formatNumber(detail.upstreamCount)}</strong><small>直接父需求 {formatNumber(detail.directUpstreamCount)}</small></div>
                  <div className="focus-stat" data-focus-stat="downstream"><span>下游</span><strong>{formatNumber(detail.downstreamCount)}</strong><small>直接子需求 {formatNumber(detail.directDownstreamCount)}</small></div>
                  <div className="focus-stat" data-focus-stat="code"><span>关联代码</span><strong>{formatNumber(detail.codeCount)}</strong><small>可达函数块</small></div>
                  <div className="focus-stat" data-focus-stat="paths"><span>路径</span><strong>{formatNumber(detail.pathCount)}</strong><small>从顶层到当前焦点</small></div>
                </div>

                <section className="focus-section" data-focus-section="upstream">
                  <div className="focus-section-head"><h3>上游 <small>直接父需求与祖先路径</small></h3><em>{formatNumber(detail.directParents.length)} 个直接父 · {formatNumber(detail.pathCount)} 条路径</em></div>
                  {detail.directParents.length === 0 ? (
                    <p className="focus-empty-note">{detail.requirement.level === 'TOP' ? '已是顶层需求，无上游父需求；下方路径为自身。' : detail.statusInfo.code === 'upstream-gap' ? '无上游链接（追溯缺口）：上游为空，不猜测父需求。' : '未找到上游追溯链接。'}</p>
                  ) : (
                    <div className="focus-parent-list">
                      {parentSlice.map((item) => (
                        <button key={item.id} type="button" className="focus-rel-row" data-focus-parent={item.id} data-focus-link={item.linkId} onClick={() => selectKey(`req:${item.id}`)} title={item.requirement.title}>
                          <span className={`focus-type-pill level-${item.requirement.level.toLowerCase()}`}>{LEVEL_SHORT[item.requirement.level]}</span>
                          <span className="focus-rel-copy"><code>{item.requirement.id}</code><span>{item.requirement.title}</span></span>
                          <span className="focus-rel-link">{item.linkId}</span>
                          <Icon name="chevronRight" size={13} />
                        </button>
                      ))}
                    </div>
                  )}
                  {parentPages > 1 && (
                    <div className="focus-mini-pagination" data-focus-parent-pagination>
                      <span>父需求第 {parentPage} / {parentPages} 页</span>
                      <div><button type="button" className="focus-page-btn" disabled={parentPage <= 1} onClick={() => setParentPage((v) => Math.max(1, v - 1))}>上一页</button><button type="button" className="focus-page-btn" disabled={parentPage >= parentPages} onClick={() => setParentPage((v) => Math.min(parentPages, v + 1))}>下一页</button></div>
                    </div>
                  )}
                  <div className="focus-path-block" data-focus-path-block>
                    <div className="focus-subhead"><span>祖先路径 <small>面包屑可点，切换焦点</small></span><em>{formatNumber(detail.upstreamPathCount)} 条</em></div>
                    {detail.upstreamPaths.length === 0 ? (
                      <p className="focus-empty-note">暂无可展示的上游路径。</p>
                    ) : (
                      <>
                        <div className="focus-path-list">
                          {pathSlice.map((path, pathIndex) => {
                            const absoluteIndex = (pathPage - 1) * PATH_PAGE_SIZE + pathIndex;
                            const isLast = (step: PathStep) => {
                              const final = path[path.length - 1];
                              return Boolean(final && final.kind === step.kind && final.id === step.id);
                            };
                            return (
                              <div key={`${absoluteIndex}-${path.map((s) => s.id).join('>')}`} className="focus-path-row" data-focus-path>
                                {path.map((step, index) => (
                                  <Fragment key={`${index}-${step.id}`}>
                                    {index > 0 && <span className="focus-path-arrow" aria-hidden="true"> → </span>}
                                    {renderPathStep(step, isLast(step), `${absoluteIndex}-${index}-${step.id}`)}
                                  </Fragment>
                                ))}
                              </div>
                            );
                          })}
                        </div>
                        {detail.upstreamPathCount > detail.upstreamPaths.length && (
                          <p className="focus-path-cap">共 {formatNumber(detail.upstreamPathCount)} 条路径；为保持流畅仅列举前 {formatNumber(detail.upstreamPaths.length)} 条，其余可通过上下游逐层聚焦。</p>
                        )}
                        {pathPages > 1 && (
                          <div className="focus-mini-pagination" data-focus-path-pagination>
                            <span>路径第 {pathPage} / {pathPages} 页</span>
                            <div><button type="button" className="focus-page-btn" disabled={pathPage <= 1} onClick={() => setPathPage((v) => Math.max(1, v - 1))}>上一页</button><button type="button" className="focus-page-btn" disabled={pathPage >= pathPages} onClick={() => setPathPage((v) => Math.min(pathPages, v + 1))}>下一页</button></div>
                          </div>
                        )}
                      </>
                    )}
                  </div>
                </section>

                <section className="focus-section" data-focus-section="downstream">
                  <div className="focus-section-head"><h3>下游 <small>直接子需求 · 分页表格</small></h3><em>{formatNumber(detail.directDownstreamCount)} 个直接子 · 全部可达 {formatNumber(detail.downstreamCount)}</em></div>
                  {detail.directChildren.length === 0 ? (
                    <p className="focus-empty-note">{detail.requirement.level === 'LLR' ? '无下游需求 · 已到最低需求层，代码锚点见下方。' : detail.requirement.level === 'HLR' ? '无下游 LLR · 该高级需求尚未分解（层间缺口），不能推断实现。' : '无下游高级需求 · 该顶层需求未在当前快照中分解。'}</p>
                  ) : (
                    <>
                      <div className="focus-table-wrap">
                        <table className="focus-child-table" data-focus-child-table>
                          <thead><tr><th>ID</th><th>标题</th><th>状态</th><th className="is-num">代码锚点</th></tr></thead>
                          <tbody>
                            {childSlice.map((item) => {
                              const st = requirementStatus(dataset!, item.requirement);
                              const anchorCount = item.requirement.level === 'LLR' ? dataset!.codeByLlr.get(item.id)?.length ?? 0 : reachCode ? reachCode(item.id).length : 0;
                              return (
                                <tr key={item.id} data-focus-child={item.id} data-focus-link={item.linkId} onClick={() => selectKey(`req:${item.id}`)} tabIndex={0} onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); selectKey(`req:${item.id}`); } }} aria-label={`${item.id} ${item.requirement.title}，${st.label}，${anchorCount} 个代码锚点，点击聚焦`}>
                                  <td><code>{item.requirement.id}</code></td>
                                  <td><span className="focus-child-title">{item.requirement.title}</span></td>
                                  <td><span className={`focus-result-status status-${st.tone}`}>{st.label}</span></td>
                                  <td className="is-num"><span className="focus-anchor-count">{anchorCount}</span></td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                      <div className="focus-pagination focus-child-pagination" data-focus-child-pagination data-focus-child-total={detail.directChildren.length} data-focus-child-page={childPage}>
                        <span className="focus-page-summary">共 {formatNumber(detail.directChildren.length)} 个直接子项 · 第 {formatNumber((childPage - 1) * CHILD_PAGE_SIZE + 1)}–{formatNumber(Math.min(detail.directChildren.length, childPage * CHILD_PAGE_SIZE))} 条 · 第 {formatNumber(childPage)} / {formatNumber(childPages)} 页</span>
                        <div className="focus-page-actions">
                          <button type="button" className="focus-page-btn" data-action="focus-child-first" disabled={childPage <= 1} onClick={() => setChildPage(1)}>首页</button>
                          <button type="button" className="focus-page-btn" data-action="focus-child-prev" disabled={childPage <= 1} onClick={() => setChildPage((v) => Math.max(1, v - 1))}>上一页</button>
                          <button type="button" className="focus-page-btn" data-action="focus-child-next" disabled={childPage >= childPages} onClick={() => setChildPage((v) => Math.min(childPages, v + 1))}>下一页</button>
                          <button type="button" className="focus-page-btn" data-action="focus-child-last" disabled={childPage >= childPages} onClick={() => setChildPage(childPages)}>末页</button>
                        </div>
                      </div>
                    </>
                  )}
                </section>

                <section className="focus-section" data-focus-section="code">
                  <div className="focus-section-head"><h3>关联代码位置 <small>点击函数块继续聚焦，或直接进工作台看源码</small></h3><em>{formatNumber(detail.codeCount)} 个可达函数块</em></div>
                  {detail.directCode.length === 0 && detail.indirectCode.length === 0 ? (
                    <p className="focus-empty-note">{detail.requirement.level === 'LLR' ? '该 LLR 未观测到有效代码锚点（LLR→代码缺口），不推测实现。' : detail.requirement.level === 'HLR' ? '无关联代码：下游未分解到 LLR，不能推断代码实现。' : '无关联代码：下游没有可观测的实现锚点。'}</p>
                  ) : (
                    <>
                      {detail.requirement.level === 'LLR' && (
                        <div className="focus-subhead"><span>直接代码锚点 <small>由本 LLR 的 @satisfies 直接指向</small></span><em>{formatNumber(detail.directCode.length)}</em></div>
                      )}
                      {detail.requirement.level !== 'LLR' && (
                        <div className="focus-subhead"><span>经下游 LLR 可达的代码 <small>@satisfies 只直接标注 LLR，不跳层</small></span><em>{formatNumber(detail.indirectCode.length)}</em></div>
                      )}
                      <div className="focus-code-list" data-focus-code-list>
                        {codeSlice.map(({ block, relation }) => {
                          const llrForStudio = block.llrIds[Math.max(0, detail.directCode.findIndex((entry) => entry.block.llrIds.includes(block.llrIds[0]))) ] ?? block.llrIds[0];
                          return (
                            <div key={block.id} className="focus-code-row" data-focus-code={block.id} data-focus-code-relation={relation}>
                              <button type="button" className="focus-code-main" onClick={() => selectKey(`code:${block.id}`)} title={`${block.file}:${block.anchorLine} ${block.signature}`}>
                                <span className="focus-code-symbol">{block.symbol}</span>
                                <span className="focus-code-meta"><span>{block.file}:{block.anchorLine}</span>{block.llrIds.map((id) => <code key={id}>@satisfies {id}</code>)}</span>
                              </button>
                              <button type="button" className="focus-code-open" data-action="focus-open-code" onClick={() => openStudioForBlock(block)}>
                                源码 <Icon name="arrowUpRight" size={13} />
                              </button>
                            </div>
                          );
                        })}
                      </div>
                      {codePages > 1 && (
                        <div className="focus-mini-pagination" data-focus-code-pagination>
                          <span>代码位置第 {codePage} / {codePages} 页 · 每页 {CODE_PAGE_SIZE} 条</span>
                          <div><button type="button" className="focus-page-btn" disabled={codePage <= 1} onClick={() => setCodePage((v) => Math.max(1, v - 1))}>上一页</button><button type="button" className="focus-page-btn" disabled={codePage >= codePages} onClick={() => setCodePage((v) => Math.min(codePages, v + 1))}>下一页</button></div>
                        </div>
                      )}
                    </>
                  )}
                </section>

                <div className="focus-actions">
                  {detail.requirement.level === 'LLR' ? (
                    <button type="button" className="btn btn-primary btn-sm focus-open-studio" data-action="focus-open-studio" onClick={() => openStudioForLlr(detail.requirement.id)}>
                      在追溯工作台查看正文与源码 <Icon name="arrowRight" size={14} />
                    </button>
                  ) : (
                    <p className="focus-action-note"><Icon name="info" size={13} />代码 <code>@satisfies</code> 只直接指向 LLR。点选下游 LLR 后可在追溯工作台打开正文与源码；这张索引不会把高级/顶层需求直接当成代码锚点。</p>
                  )}
                </div>
              </>
            )}

            {detail && detail.kind === 'code' && detail.block && (
              <>
                <header className="focus-detail-head">
                  <div className="focus-detail-kicker">
                    <span className={`focus-level-badge ${detail.block.llrIds.length ? 'level-code' : 'level-orphan'}`}>{detail.block.llrIds.length ? '代码位置 · 函数块' : '代码位置 · 孤立引用'}</span>
                    <code className="focus-detail-id">{detail.block.llrIds.length ? `${detail.block.llrIds.length} 条 @satisfies` : '未定义引用'}</code>
                  </div>
                  <h2 className="focus-detail-title focus-code-title"><code>{detail.block.symbol}</code></h2>
                  <p className="focus-signature">{detail.block.signature}</p>
                  <p className="focus-detail-source"><Icon name="file" size={12} />{detail.block.file} · 函数锚点 L{detail.block.anchorLine} · <code>@satisfies</code> 行 {detail.block.tagLines.map((line) => `L${line}`).join(' / ')}</p>
                  <div className="focus-satisfies-row" aria-label="该代码函数块的 @satisfies 标注">
                    {detail.block.llrIds.map((id) => (
                      <button key={id} type="button" className="focus-sat-chip" data-focus-satisfies={id} onClick={() => selectKey(`req:${id}`)} title={`聚焦 ${id} 及其上下游`}>@satisfies <code>{id}</code></button>
                    ))}
                    {detail.block.orphanIds.map((id) => (
                      <span key={id} className="focus-sat-chip is-orphan">@satisfies <code>{id}</code><em>未定义 · 无法上溯</em></span>
                    ))}
                  </div>
                  {detail.block.llrIds.length === 0 && (
                    <div className="focus-gap-card focus-gap-card-danger" data-focus-gap-card="orphan">
                      <div className="focus-gap-card-head"><Icon name="warning" size={14} /><strong>孤立引用 · 需求编号未定义</strong></div>
                      <p><code>{detail.block.file}:{detail.block.tagLines[0]}</code> 的 <code>@satisfies {detail.block.orphanIds.join(', ')}</code> 指向的编号不在当前 DOORS 三层需求快照中（顶层/高级/低级均无定义）。</p>
                      <p>因此不能把它归入任何 LLR、HLR 或 TOP，也不会拼接或猜测到其他需求的链路。请先在追溯工作台核实孤立证据，再由人工确认是否为笔误、待补导快照或新增需求。</p>
                    </div>
                  )}
                </header>

                <div className="focus-summary-metrics" data-focus-summary>
                  <div className="focus-stat" data-focus-stat="upstream"><span>上游需求</span><strong>{formatNumber(detail.upstreamCount)}</strong><small>{detail.block.llrIds.length ? `直接标注 LLR ${formatNumber(detail.directUpstreamCount)}` : '未定义 · 无上游'}</small></div>
                  <div className="focus-stat" data-focus-stat="downstream"><span>下游</span><strong>0</strong><small>代码位置是链路末端</small></div>
                  <div className="focus-stat" data-focus-stat="code"><span>关联代码</span><strong>1</strong><small>当前函数块自身</small></div>
                  <div className="focus-stat" data-focus-stat="paths"><span>路径</span><strong>{formatNumber(detail.pathCount)}</strong><small>{detail.block.llrIds.length ? '从顶层到当前代码' : '孤立引用无路径'}</small></div>
                </div>

                <section className="focus-section" data-focus-section="upstream">
                  <div className="focus-section-head"><h3>上游需求 <small>@satisfies 直接标注的 LLR</small></h3><em>{formatNumber(detail.directUpstreamForCode.length)} 个直接 LLR</em></div>
                  {detail.directUpstreamForCode.length === 0 ? (
                    <p className="focus-empty-note has-warning">该函数块的 @satisfies 指向未定义编号，无法定位任何 LLR / HLR / TOP，链路在此中断；不猜测归属。</p>
                  ) : (
                    <div className="focus-parent-list">
                      {detail.directUpstreamForCode.map((item) => (
                        <button key={item.id} type="button" className="focus-rel-row" data-focus-upstream-llr={item.id} onClick={() => selectKey(`req:${item.id}`)} title={item.requirement.title}>
                          <span className="focus-type-pill level-llr">LLR</span>
                          <span className="focus-rel-copy"><code>{item.requirement.id}</code><span>{item.requirement.title}</span></span>
                          <Icon name="chevronRight" size={13} />
                        </button>
                      ))}
                    </div>
                  )}
                  <div className="focus-path-block" data-focus-path-block>
                    <div className="focus-subhead"><span>完整追溯路径 <small>代码 → @satisfies LLR → HLR → TOP，面包屑可点</small></span><em>{formatNumber(detail.upstreamPathCount)} 条</em></div>
                    {detail.upstreamPaths.length === 0 ? (
                      <p className="focus-empty-note has-warning">无可用上下游路径：链路在未定义的 {detail.block.orphanIds.join(', ') || '引用'} 处中断，不能上溯到 LLR / HLR / TOP。</p>
                    ) : (
                      <>
                        <div className="focus-path-list">
                          {pathSlice.map((path, pathIndex) => {
                            const absoluteIndex = (pathPage - 1) * PATH_PAGE_SIZE + pathIndex;
                            const final = path[path.length - 1];
                            return (
                              <div key={`${absoluteIndex}-${path.map((s) => s.id).join('>')}`} className="focus-path-row" data-focus-path>
                                {path.map((step, index) => (
                                  <Fragment key={`${index}-${step.id}`}>
                                    {index > 0 && <span className="focus-path-arrow" aria-hidden="true"> → </span>}
                                    {renderPathStep(step, final?.kind === step.kind && final.id === step.id, `${absoluteIndex}-${index}-${step.id}`)}
                                  </Fragment>
                                ))}
                              </div>
                            );
                          })}
                        </div>
                        {detail.upstreamPathCount > detail.upstreamPaths.length && <p className="focus-path-cap">共 {formatNumber(detail.upstreamPathCount)} 条路径；仅列举前 {formatNumber(detail.upstreamPaths.length)} 条。</p>}
                        {pathPages > 1 && (
                          <div className="focus-mini-pagination" data-focus-path-pagination>
                            <span>路径第 {pathPage} / {pathPages} 页</span>
                            <div><button type="button" className="focus-page-btn" disabled={pathPage <= 1} onClick={() => setPathPage((v) => Math.max(1, v - 1))}>上一页</button><button type="button" className="focus-page-btn" disabled={pathPage >= pathPages} onClick={() => setPathPage((v) => Math.min(pathPages, v + 1))}>下一页</button></div>
                          </div>
                        )}
                      </>
                    )}
                  </div>
                </section>

                {detail.siblingBlocks.length > 0 && (
                  <section className="focus-section" data-focus-section="siblings">
                    <div className="focus-section-head"><h3>共享 LLR 的其他代码位置 <small>同一需求的其他实现/标注位置</small></h3><em>{formatNumber(detail.siblingBlocks.length)} 个</em></div>
                    <div className="focus-code-list" data-focus-code-list>
                      {codeSlice.map(({ block }) => (
                        <div key={block.id} className="focus-code-row" data-focus-code={block.id} data-focus-code-relation="sibling">
                          <button type="button" className="focus-code-main" onClick={() => selectKey(`code:${block.id}`)} title={`${block.file}:${block.anchorLine} ${block.signature}`}>
                            <span className="focus-code-symbol">{block.symbol}</span>
                            <span className="focus-code-meta"><span>{block.file}:{block.anchorLine}</span>{block.llrIds.map((id) => <code key={id}>@satisfies {id}</code>)}</span>
                          </button>
                          <button type="button" className="focus-code-open" data-action="focus-open-code" onClick={() => openStudioForBlock(block)}>源码 <Icon name="arrowUpRight" size={13} /></button>
                        </div>
                      ))}
                    </div>
                    {codePages > 1 && (
                      <div className="focus-mini-pagination" data-focus-code-pagination>
                        <span>同 LLR 代码位置第 {codePage} / {codePages} 页</span>
                        <div><button type="button" className="focus-page-btn" disabled={codePage <= 1} onClick={() => setCodePage((v) => Math.max(1, v - 1))}>上一页</button><button type="button" className="focus-page-btn" disabled={codePage >= codePages} onClick={() => setCodePage((v) => Math.min(codePages, v + 1))}>下一页</button></div>
                      </div>
                    )}
                  </section>
                )}

                <div className="focus-actions">
                  {detail.block.llrIds.map((llrId) => (
                    <button key={llrId} type="button" className="btn btn-primary btn-sm focus-open-studio" data-action="focus-open-studio" data-for-llr={llrId} onClick={() => openStudioForLlr(llrId, detail.block ?? undefined)}>
                      在追溯工作台查看 {llrId} <Icon name="arrowRight" size={14} />
                    </button>
                  ))}
                  {detail.block.orphanIds.map((orphanId) => (
                    <button key={orphanId} type="button" className="btn btn-secondary btn-sm focus-open-studio" data-action="focus-open-studio-orphan" onClick={() => onOpenRequirement(orphanId, detail.block?.locationUids[0])}>
                      在工作台查看孤立引用 {orphanId} <Icon name="arrowRight" size={14} />
                    </button>
                  ))}
                </div>
              </>
            )}

            {detail && detail.kind === 'req' && (
              <div className="focus-back-row">
                <button type="button" className="text-btn" onClick={() => onNavigate('assurance')}>查看证据报告 <Icon name="arrowRight" size={12} /></button>
              </div>
            )}
          </aside>
        </div>

        <footer className="focus-foot">
          <span>
            {demo
              ? 'Quiet Precision · 合成演示数据，非真实航电软件，不构成适航或认证证据。'
              : 'Quiet Precision · 数据来自当前项目快照 · 本地导入，非认证证据，不构成适航或认证证据。'}
          </span>
          <span className="focus-foot-source">
            {demo ? '数据：冻结 R4 基础模型 + hierarchy overlay' : '数据：当前项目 extended 快照（base + hierarchy overlay）'}
            （{dataset?.meta.sourceLabel ?? '索引载入中'}）{dataset?.meta.scaled ? ' · 规模压测快照' : ''} · 仅局部展开，不绘制全量图谱
          </span>
        </footer>
      </div>
    </main>
  );
}
