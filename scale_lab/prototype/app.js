/* SSY TraceWeave · 规模压测原型（无依赖、纯静态 ES2020）
 * 设计范式：Search-First, Focused Traceability —— 全局入口是跨层检索；
 * 选中后只加载这一条需求、它的直接上下游一页、少量路径示例与代码位置。
 * 没有任何代码会一次渲染全图；200 条结果由虚拟列表只挂载视口内十几行。
 */
(() => {
  'use strict';

  const ROW_H = 76;
  const RESULT_FETCH_LIMIT = 200;
  const VIRTUAL_OVERSCAN = 4;
  const NEIGHBOR_PAGE_SIZE = 8;
  const PATH_SAMPLE_LIMIT = 8;
  const LOCAL_GRAPH_NODE_CAP = 24;
  const LOCAL_GRAPH_UP_CAP = 8;
  const LOCAL_GRAPH_DOWN_CAP = 15;
  const LEVEL_LABEL = { TOP: '顶层需求', HLR: '高级需求', LLR: '低级需求' };
  const LEVEL_SHORT = { TOP: '顶层', HLR: '高级', LLR: '低级' };
  const ICON = {
    check: '<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="m2.2 6.2 2.4 2.4 5.2-5.2" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    warn: '<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M6 1.4 11.1 10.6H.9L6 1.4Z" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linejoin="round"/><path d="M6 4.6v2.7M6 8.8v.2" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round"/></svg>',
    code: '<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="m5.6 4.2-3.8 3.8 3.8 3.8M10.4 4.2l3.8 3.8-3.8 3.8" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    search: '<svg width="26" height="26" viewBox="0 0 28 28" aria-hidden="true"><circle cx="12" cy="12" r="7.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="m17.8 17.8 6 6" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  };

  const $ = (id) => document.getElementById(id);
  const searchInput = $('search-input');
  const resultsViewport = $('results-viewport');
  const resultsInner = $('results-inner');

  const state = {
    q: '',
    level: '',
    status: 'all',
    facets: null,
    items: [],
    total: 0,
    reqTotal: 0,
    codeTotal: 0,
    activeIndex: 0,
    loading: false,
    hasLoaded: false,
    lastSearchMs: null,
    searchSeq: 0,
    searchTimer: 0,
    searchError: null,
    composing: false,
    focusId: null,
    focusSeq: 0,
    detail: null,
    ancestor: null,
    neighbors: {
      upstream: { page: 0, data: null, error: null, loading: false },
      downstream: { page: 0, data: null, error: null, loading: false },
    },
    paths: { dir: null, data: null, cache: {}, error: null },
    codeData: null,
    descData: null,
    descLoading: false,
    highlightCodeUid: null,
    health: null,
  };

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  }
  function fmt(n) { return Number(n || 0).toLocaleString('en-US'); }
  function clamp(n, lo, hi) { return Math.max(lo, Math.min(hi, n)); }
  function levelBadge(level, small) {
    const lv = LEVEL_SHORT[level] ? level : 'LLR';
    return `<span class="level-badge${small ? ' small' : ''}" data-level="${lv}">${esc(LEVEL_SHORT[lv] ? lv : level)}</span>`;
  }
  function gapShort(mask) {
    const parts = [];
    if (mask & 1) parts.push('无上游链接');
    if (mask & 2) parts.push('无下游链接');
    if (mask & 4) parts.push('无代码锚点');
    return parts.join(' · ');
  }
  function gapPills(mask) {
    if (!mask) return `<span class="status-pill ok">${ICON.check} 证据链完整</span>`;
    const parts = [];
    if (mask & 1) parts.push(['无上游溯源链接', '层间缺口']);
    if (mask & 2) parts.push(['无下游分解链接', '层间缺口']);
    if (mask & 4) parts.push(['无代码锚点', '代码缺口']);
    return parts.map(([text]) => `<span class="status-pill gap">${ICON.warn} ${text}</span>`).join('');
  }
  function statusMini(mask) {
    if (!mask) return `<span class="status-mini ok">${ICON.check}完整</span>`;
    return `<span class="status-mini gap" title="${esc(gapShort(mask))}">${ICON.warn}${esc(mask & 4 ? '代码缺口' : '有缺口')}</span>`;
  }
  function levelFromId(id) { const m = /^SSY-(TOP|HLR|LLR)-/.exec(String(id || '')); return m ? m[1] : 'LLR'; }

  async function api(path, params) {
    let url = path;
    if (params) {
      const qs = new URLSearchParams();
      Object.keys(params).forEach((k) => { if (params[k] !== undefined && params[k] !== null && params[k] !== '') qs.set(k, String(params[k])); });
      const text = qs.toString();
      if (text) url += '?' + text;
    }
    let response;
    try { response = await fetch(url, { headers: { Accept: 'application/json' } }); }
    catch (err) { throw new Error('无法连接本地只读索引服务。请确认已启动 scale_index serve，然后重试。'); }
    let data = null;
    try { data = await response.json(); } catch (err) { /* fallthrough */ }
    if (!response.ok) throw new Error((data && data.error && data.error.message) || `本地服务返回 HTTP ${response.status}`);
    return data;
  }

  function syncURL() {
    const url = new URL(window.location.href);
    if (state.q) url.searchParams.set('q', state.q); else url.searchParams.delete('q');
    if (state.focusId) url.searchParams.set('focus', state.focusId); else url.searchParams.delete('focus');
    if (state.level) url.searchParams.set('level', state.level); else url.searchParams.delete('level');
    window.history.replaceState(null, '', url);
  }

  // ======================================================================
  // Search rail
  // ======================================================================
  function renderFilters() {
    const f = state.facets;
    const levelCounts = f ? f.byLevel : null;
    const levels = [
      { id: '', label: '全部', count: f ? f.totalRequirements : null },
      { id: 'TOP', label: '顶层', count: levelCounts ? levelCounts.TOP : null },
      { id: 'HLR', label: '高级', count: levelCounts ? levelCounts.HLR : null },
      { id: 'LLR', label: '低级', count: levelCounts ? levelCounts.LLR : null },
      { id: 'CODE', label: '代码位置', count: null },
    ];
    $('level-filters').innerHTML = levels.map((lv) =>
      `<button type="button" class="filter-chip" data-level-filter="${lv.id}" aria-pressed="${state.level === lv.id ? 'true' : 'false'}">${esc(lv.label)}${lv.count !== null ? `<span class="cnt">${fmt(lv.count)}</span>` : ''}</button>`
    ).join('');
    const statuses = [
      { id: 'all', label: '全部状态', count: f ? f.totalRequirements : null },
      { id: 'complete', label: '完整', count: f ? f.byStatus.complete : null },
      { id: 'gap', label: '有缺口', count: f ? f.byStatus.gap : null },
    ];
    $('status-filters').innerHTML = statuses.map((st) =>
      `<button type="button" class="filter-chip" data-status-filter="${st.id}" aria-pressed="${state.status === st.id ? 'true' : 'false'}">${esc(st.label)}${st.count !== null ? `<span class="cnt">${fmt(st.count)}</span>` : ''}</button>`
    ).join('');
  }

  function resultRowHTML(item, index) {
    const selected = index === state.activeIndex;
    const common = `class="result-row" role="option" id="row-${index}" data-index="${index}" aria-selected="${selected ? 'true' : 'false'}" style="top:${index * ROW_H}px"`;
    if (item.type === 'code') {
      return `<div ${common}>
        <div class="r-top"><span class="level-badge small" data-kind="code">CODE</span><span class="r-title code-title">${esc(item.symbol)}</span></div>
        <div class="r-snippet mono">${esc(item.file)}<span style="color:var(--accent-ink)">:${esc(item.anchorLine)}</span></div>
        <div class="r-meta"><span class="r-status ok">${ICON.check}代码位置</span><span class="sep">·</span><span>关联 ${esc(item.requirementId)}${item.requirementTitle ? ' · ' + esc(item.requirementTitle) : ''}</span></div>
      </div>`;
    }
    const gap = item.gapMask || 0;
    return `<div ${common}>
      <div class="r-top">${levelBadge(item.level, true)}<span class="r-id mono">${esc(item.id)}</span><span class="r-title">${esc(item.title)}</span></div>
      <div class="r-snippet">${esc(item.snippet || '')}</div>
      <div class="r-meta">
        ${gap ? `<span class="r-status gap">${ICON.warn}${esc(gapShort(gap))}</span>` : `<span class="r-status ok">${ICON.check}完整</span>`}
        <span class="sep">·</span><span>上游 ${fmt(item.upCount)}</span><span class="sep">·</span><span>下游 ${fmt(item.downCount)}</span><span class="sep">·</span><span>代码 ${fmt(item.codeCount)}</span>
      </div>
    </div>`;
  }

  function renderResults() {
    const items = state.items;
    if (!items.length) {
      resultsInner.innerHTML = '';
      resultsInner.style.height = '0px';
      $('result-render').textContent = '';
      return;
    }
    const scrollTop = resultsViewport.scrollTop;
    const height = resultsViewport.clientHeight || 420;
    const start = Math.max(0, Math.floor(scrollTop / ROW_H) - VIRTUAL_OVERSCAN);
    const end = Math.min(items.length, Math.ceil((scrollTop + height) / ROW_H) + VIRTUAL_OVERSCAN);
    let html = '';
    for (let i = start; i < end; i += 1) html += resultRowHTML(items[i], i);
    resultsInner.style.height = `${items.length * ROW_H}px`;
    resultsInner.innerHTML = html;
    $('result-render').textContent = `DOM 行 ${end - start} / 已载入 ${items.length}`;
    if (state.activeIndex >= start && state.activeIndex < end) searchInput.setAttribute('aria-activedescendant', `row-${state.activeIndex}`);
    else searchInput.removeAttribute('aria-activedescendant');
  }

  let scrollFrame = 0;
  function onResultsScroll() {
    if (scrollFrame) return;
    scrollFrame = requestAnimationFrame(() => { scrollFrame = 0; renderResults(); });
  }

  function updateEmptyState() {
    const empty = $('results-empty');
    if (state.loading && !state.hasLoaded) { empty.hidden = true; return; }
    if (state.searchError) {
      empty.hidden = false;
      empty.innerHTML = `<div class="e-icon">${ICON.search}</div><strong>检索没有完成</strong><p>${esc(state.searchError)}</p><button type="button" class="text-link" id="btn-retry-search">重试</button>`;
      return;
    }
    if (state.items.length) { empty.hidden = true; return; }
    empty.hidden = false;
    if (state.level === 'CODE' && !state.q) {
      empty.innerHTML = `<div class="e-icon">${ICON.search}</div><strong>键入代码符号或文件名</strong><p>例如 <code class="mono">adm_scale_01234</code>、<code class="mono">adm_042.c</code>。命中的代码位置会标出所属 LLR，点击即进入该 LLR 的聚焦证据链。</p>`;
    } else if (state.q) {
      empty.innerHTML = `<div class="e-icon">${ICON.search}</div><strong>没有找到匹配的需求或代码位置</strong><p>检查编号拼写；试试更短的中文关键字，或清空层级 / 状态筛选。</p><button type="button" class="text-link" id="btn-reset-search">清空关键字与筛选</button>`;
    } else {
      empty.innerHTML = `<div class="e-icon">${ICON.search}</div><strong>这个筛选下暂时没有条目</strong><p>把状态切回“全部状态”，或选择其他层级。</p><button type="button" class="text-link" id="btn-reset-search">清空筛选</button>`;
    }
  }

  function renderSearchSummary() {
    const summary = $('result-summary');
    const foot = $('result-foot-text');
    if (state.loading && !state.hasLoaded) { summary.textContent = '正在读取本地索引…'; return; }
    if (state.searchError) { summary.textContent = '检索失败'; foot.textContent = ''; return; }
    const shown = state.items.length;
    const total = state.total;
    if (state.q) {
      summary.innerHTML = total > shown
        ? `找到 <strong>${fmt(total)}</strong> 条，显示前 ${fmt(shown)} 条`
        : `找到 <strong>${fmt(total)}</strong> 条`;
      const breakdown = (state.reqTotal && state.codeTotal) ? `需求 ${fmt(state.reqTotal)} · 代码位置 ${fmt(state.codeTotal)} · ` : '';
      summary.title = breakdown + `查询 ${state.lastSearchMs == null ? '—' : state.lastSearchMs.toFixed(1) + ' ms'}`;
    } else {
      summary.innerHTML = total > shown
        ? `共 <strong>${fmt(total)}</strong> 条，显示前 ${fmt(shown)} 条`
        : `共 <strong>${fmt(total)}</strong> 条`;
      summary.title = `查询 ${state.lastSearchMs == null ? '—' : state.lastSearchMs.toFixed(1) + ' ms'}`;
    }
    if (!total) { foot.textContent = state.level === 'CODE' && !state.q ? '代码位置检索' : '没有匹配项'; return; }
    const start = 1;
    const end = Math.min(shown, total);
    foot.textContent = `第 ${fmt(start)}–${fmt(end)} 条 · 本地查询 ${state.lastSearchMs == null ? '—' : state.lastSearchMs.toFixed(1) + ' ms'}`;
  }

  async function runSearch(options = {}) {
    clearTimeout(state.searchTimer);
    const seq = ++state.searchSeq;
    state.loading = true;
    state.searchError = null;
    renderSearchSummary();
    updateEmptyState();
    const params = { q: state.q, status: state.status, pageSize: RESULT_FETCH_LIMIT };
    if (state.level === 'CODE') params.scope = 'code';
    else { params.scope = 'all'; if (state.level) params.levels = state.level; }
    try {
      const [res, facets] = await Promise.all([
        api('/api/search', params),
        api('/api/facets', { q: state.q }),
      ]);
      if (seq !== state.searchSeq) return;
      state.loading = false;
      state.hasLoaded = true;
      state.items = res.items || [];
      state.total = res.total || 0;
      state.reqTotal = res.requirementTotal || 0;
      state.codeTotal = res.codeTotal || 0;
      state.lastSearchMs = res.tookMs != null ? res.tookMs : null;
      state.facets = facets;
      if (!options.keepActive) state.activeIndex = 0;
      state.activeIndex = clamp(state.activeIndex, 0, Math.max(0, state.items.length - 1));
      if (!options.keepScroll) resultsViewport.scrollTop = 0;
      renderFilters();
      renderSearchSummary();
      renderResults();
      updateEmptyState();
      syncURL();
    } catch (err) {
      if (seq !== state.searchSeq) return;
      state.loading = false;
      state.hasLoaded = true;
      state.items = [];
      state.total = 0;
      state.searchError = err.message || String(err);
      renderSearchSummary();
      renderResults();
      updateEmptyState();
    }
  }

  function resetSearchInput() {
    searchInput.value = '';
    state.q = '';
    $('search-clear').hidden = true;
    runSearch();
  }

  function focusResult(item) {
    if (!item) return;
    if (item.type === 'code') setFocus(item.requirementId, item.uid);
    else setFocus(item.id, null);
  }

  function moveActive(delta) {
    if (!state.items.length) return;
    const next = clamp(state.activeIndex + delta, 0, state.items.length - 1);
    if (next === state.activeIndex) return;
    state.activeIndex = next;
    const top = next * ROW_H;
    const viewTop = resultsViewport.scrollTop;
    const viewHeight = resultsViewport.clientHeight || 420;
    if (top < viewTop) resultsViewport.scrollTop = top;
    else if (top + ROW_H > viewTop + viewHeight) resultsViewport.scrollTop = top + ROW_H - viewHeight;
    renderResults();
  }

  // ======================================================================
  // Focus workspace
  // ======================================================================
  function defaultPathDirection(detail) {
    if (detail.level === 'TOP') return 'down';
    if (detail.level === 'LLR') return 'up';
    if (detail.gapMask & 1) return 'down';
    return 'up';
  }
  function pathTrivialDisabled(detail, dir) {
    if (dir === 'up') return detail.level === 'TOP' || Boolean(detail.gapMask & 1);
    return detail.level === 'LLR' || Boolean(detail.gapMask & 2);
  }
  function showFocusState(which) {
    $('focus-empty').hidden = which !== 'empty';
    $('focus-loading').hidden = which !== 'loading';
    $('focus-content').hidden = which !== 'content';
    if (which !== 'error') $('focus-error').hidden = true;
  }
  function showFocusError(message) {
    $('focus-loading').hidden = true;
    $('focus-content').hidden = true;
    $('focus-empty').hidden = true;
    const box = $('focus-error');
    box.hidden = false;
    box.innerHTML = `<strong>无法载入 ${esc(state.focusId || '该需求')} 的聚焦证据链</strong><p style="margin:4px 0 8px">${esc(message)}</p><button type="button" class="secondary-btn" data-action="retry-focus">重试</button>`;
  }

  function renderHeader(detail) {
    $('crumb-level').textContent = LEVEL_LABEL[detail.level] || detail.level;
    $('crumb-id').textContent = detail.id;
    $('focus-level-badge').textContent = detail.level;
    $('focus-level-badge').dataset.level = detail.level;
    $('focus-id').textContent = detail.id;
    $('focus-title').textContent = detail.title;
    $('focus-status-row').innerHTML = gapPills(detail.gapMask || 0) + `<span class="status-pill neutral">层级：${esc(LEVEL_LABEL[detail.level] || detail.level)}</span><span class="status-pill neutral">来源：DOORS 快照 · 合成</span>`;
    $('focus-text').textContent = detail.text;
    $('stat-up').textContent = fmt(detail.counts.upstream);
    $('stat-down').textContent = fmt(detail.counts.downstream);
    $('stat-code').textContent = fmt(detail.counts.code);
    const noteTitle = detail.level === 'TOP' ? '从顶层出发' : detail.level === 'HLR' ? '在分解层聚焦' : '在 LLR 层聚焦';
    $('stat-note-title').textContent = noteTitle;
    $('stat-note-text').textContent = '只载入当前焦点与直接邻域；路径给示例与精确计数，不展开全图。';
  }

  function renderPaths() {
    const detail = state.detail;
    if (!detail) return;
    const data = state.paths.data;
    if (!data) return;
    const dir = state.paths.dir;
    const upBtn = $('path-tab-up');
    const downBtn = $('path-tab-down');
    upBtn.innerHTML = `向上到顶层 <span class="seg-count">${fmt(data.upTotal)}</span>`;
    downBtn.innerHTML = `向下到叶节点 <span class="seg-count">${fmt(data.downTotal)}</span>`;
    upBtn.disabled = pathTrivialDisabled(detail, 'up');
    downBtn.disabled = pathTrivialDisabled(detail, 'down');
    upBtn.setAttribute('aria-pressed', dir === 'up' ? 'true' : 'false');
    downBtn.setAttribute('aria-pressed', dir === 'down' ? 'true' : 'false');
    const summary = $('path-summary');
    const list = $('path-list');
    const empty = $('path-empty');
    list.innerHTML = '';
    empty.hidden = true;
    empty.className = 'section-empty';

    let emptyTitle = '';
    let emptyText = '';
    if (dir === 'up' && pathTrivialDisabled(detail, 'up')) {
      if (detail.level === 'TOP') { emptyTitle = '已是顶层需求'; emptyText = '没有更高的上游层，本节点就是每条到顶链的起点。'; }
      else { emptyTitle = '未建立上游溯源链接'; emptyText = '这是层间缺口：没有有效的上层需求指向本节点。平台不推断、不按编号相似补链。“全部上游计数”为 0。'; }
    } else if (dir === 'down' && pathTrivialDisabled(detail, 'down')) {
      if (detail.level === 'LLR') { emptyTitle = '已是 LLR 叶层'; emptyText = '没有更低一层的需求；本节点的实现证据请查看下方“关联代码位置”。'; }
      else { emptyTitle = '未建立下游分解链接'; emptyText = '这是层间缺口：没有有效的下层需求由本节点分解而来。平台不伪造下游，也不凭标题猜测。'; }
    }
    if (emptyTitle) {
      empty.hidden = false;
      empty.className = 'section-empty' + (emptyTitle.includes('未建立') ? ' warn' : '');
      empty.innerHTML = `<strong>${esc(emptyTitle)}</strong>${esc(emptyText)}`;
      summary.innerHTML = '';
      $('path-hint').textContent = '路径只来自冻结的层间链接；缺口保持为缺口，不用推断补全。';
      return;
    }
    const total = data.total;
    const returned = data.returned;
    let summaryHTML = '';
    const dirWord = dir === 'up' ? '到顶层' : '到叶节点';
    if (total > returned) {
      summaryHTML += `<span>${dirWord}路径共 <strong>${fmt(total)}</strong> 条 · 仅展示前 <strong>${fmt(returned)}</strong> 条示例</span>`;
    } else {
      summaryHTML += `<span>${dirWord}路径共 <strong>${fmt(total)}</strong> 条 · 以下为全部</span>`;
    }
    const bothEnabled = !pathTrivialDisabled(detail, 'up') && !pathTrivialDisabled(detail, 'down');
    if (detail.level === 'HLR' && bothEnabled) {
      summaryHTML += `<span class="through-chip">经过本节点的完整 TOP→LLR→代码链计数基数：${fmt(data.upTotal)} × ${fmt(data.downTotal)} = ${fmt(data.throughTotal)} 条（需求层）</span>`;
    }
    summary.innerHTML = summaryHTML;
    $('path-hint').textContent = '先用精确计数回答“有多少”，只展示少量真实路径；完整路径集合从不展开，也不参与 DOM 渲染。';
    list.innerHTML = data.paths.slice(0, PATH_SAMPLE_LIMIT).map((p, idx) => {
      const ids = dir === 'up' ? [...p.ids].reverse() : [...p.ids];
      const nodes = ids.map((id) => {
        const lv = levelFromId(id);
        return `<button type="button" class="path-node" data-focus-id="${esc(id)}" aria-current="${id === detail.id ? 'true' : 'false'}" title="把焦点设到 ${esc(id)}"><span class="node-level">${esc(lv)}</span>${esc(id)}</button>`;
      }).join('<span class="path-arrow" aria-hidden="true">→</span>');
      return `<li class="path-row"><span class="path-index">#${String(idx + 1).padStart(2, '0')}</span><div class="path-nodes">${nodes}${p.endsAtGap ? '<span class="path-end-gap">止于未分解的 HLR · 层间缺口</span>' : ''}</div></li>`;
    }).join('');
  }

  function neighborEmptyHTML(direction, detail) {
    if (direction === 'upstream') {
      if (detail.level === 'TOP') return `<div class="section-empty"><strong>已是顶层需求</strong>没有更高一层的上游需求，本节点即到顶链的起点。</div>`;
      return `<div class="section-empty warn"><strong>未建立上游溯源链接</strong>这是层间缺口：当前焦点没有任何有效的上层需求指向它。平台如实显示为空，不按编号或标题推断父节点。</div>`;
    }
    if (detail.level === 'LLR') return `<div class="section-empty"><strong>已是 LLR 叶层</strong>没有更低一层的需求；实现证据请看下方“关联代码位置”。</div>`;
    return `<div class="section-empty warn"><strong>未建立下游分解链接</strong>这是层间缺口：本节点没有有效的下层分解子需求。平台不伪造下游，也不补全缺失链接。</div>`;
  }
  function reachByLevelText(byLevel) {
    return ['TOP', 'HLR', 'LLR'].filter((lv) => byLevel[lv]).map((lv) => `${lv} ${fmt(byLevel[lv])}`).join(' · ');
  }
  function renderReachLine() {
    const line = $('desc-count-line');
    const btn = $('btn-desc-count');
    const detail = state.detail;
    if (!detail) return;
    const canDesc = detail.level !== 'LLR' && detail.counts.downstream > 0;
    btn.hidden = !canDesc;
    btn.disabled = state.descLoading;
    btn.textContent = state.descLoading ? '正在计算…' : (state.descData ? '重新计算全部后代计数' : '计算全部后代计数');
    if (state.descData) {
      line.hidden = false;
      line.innerHTML = `影响范围（只计数，不递归展开）：全部后代去重共 <strong>${fmt(state.descData.total)}</strong> 个${reachByLevelText(state.descData.byLevel) ? `（${esc(reachByLevelText(state.descData.byLevel))}）` : ''}。这里用的是可达节点去重计数，不是路径条数。`;
    } else { line.hidden = true; line.innerHTML = ''; }
  }

  function renderTable(direction) {
    const detail = state.detail;
    const box = $(direction === 'upstream' ? 'up-body' : 'down-body');
    const slot = state.neighbors[direction];
    const labelId = direction === 'upstream' ? 'up-count-badge' : 'down-count-badge';
    if (!detail) return;
    if (slot.error) {
      box.innerHTML = `<div class="section-empty warn"><strong>载入直接${direction === 'upstream' ? '上游' : '下游'}失败</strong>${esc(slot.error)} <button type="button" class="text-link" data-action="retry-neighbors" data-dir="${direction}">重试</button></div>`;
      return;
    }
    const data = slot.data;
    if (!data) { box.innerHTML = `<div class="section-empty">正在载入…</div>`; return; }
    $(labelId).textContent = fmt(data.total);
    if (!data.total) {
      if (direction === 'upstream') $(labelId).textContent = '0';
      box.innerHTML = neighborEmptyHTML(direction, detail);
      return;
    }
    const rows = data.items.map((it) => `<tr>
      <td>${levelBadge(it.level, true)}</td>
      <td><button type="button" class="id-button" data-focus-id="${esc(it.id)}" title="聚焦 ${esc(it.id)}">${esc(it.id)}</button></td>
      <td class="cell-title"><button type="button" data-focus-id="${esc(it.id)}" title="${esc(it.title)}">${esc(it.title)}</button></td>
      <td>${statusMini(it.gapMask || 0)}</td>
      <td class="cell-code${it.codeCount ? ' has-code' : ''}" title="${it.codeCount ? '有效代码锚点 ' + it.codeCount + ' 个' : '没有有效代码锚点'}">${it.codeCount ? fmt(it.codeCount) : '—'}</td>
      <td class="cell-action"><button type="button" class="row-action" data-focus-id="${esc(it.id)}" aria-label="以 ${esc(it.id)} 为新焦点">聚焦 →</button></td>
    </tr>`).join('');
    const start = data.page * data.pageSize + 1;
    const end = data.page * data.pageSize + data.items.length;
    const pages = Math.max(1, Math.ceil(data.total / data.pageSize));
    let reach = '';
    if (direction === 'upstream' && state.ancestor) {
      reach = `<div class="reach-line">全部上游（传递去重）共 <strong>${fmt(state.ancestor.total)}</strong> 个${reachByLevelText(state.ancestor.byLevel) ? `（${esc(reachByLevelText(state.ancestor.byLevel))}）` : ''} <span class="muted">· 上方仅列直接父需求；更上层用路径示例或点击父节点继续追溯。</span></div>`;
    }
    box.innerHTML = `<div class="reach-wrap">${reach}</div>
      <div class="table-scroll"><table class="data-table" aria-label="${direction === 'upstream' ? '直接上游需求' : '直接下游需求'}列表">
        <thead><tr><th scope="col">层级</th><th scope="col">编号</th><th scope="col">标题</th><th scope="col">状态</th><th scope="col" class="col-code">代码锚点</th><th scope="col" class="col-action"><span class="sr-only">操作</span></th></tr></thead>
        <tbody>${rows}</tbody>
      </table></div>
      <div class="table-foot"><span>第 ${fmt(start)}–${fmt(end)} 条，共 ${fmt(data.total)} 条</span><span class="pager"><button type="button" class="pager-btn" data-action="neighbor-page" data-dir="${direction}" data-page="${data.page - 1}" ${data.page <= 0 ? 'disabled' : ''}>上一页</button><span class="pager-label">第 ${fmt(data.page + 1)} / ${fmt(pages)} 页</span><button type="button" class="pager-btn" data-action="neighbor-page" data-dir="${direction}" data-page="${data.page + 1}" ${data.page + 1 >= pages ? 'disabled' : ''}>下一页</button></span></div>`;
  }

  function renderCode() {
    const detail = state.detail;
    const box = $('code-body');
    const data = state.codeData;
    if (!detail) return;
    $('code-count-badge').textContent = fmt(detail.counts.code);
    if (!data) { box.innerHTML = `<div class="section-empty">正在载入…</div>`; return; }
    if (!data.total) {
      if (detail.level === 'LLR') {
        box.innerHTML = `<div class="section-empty warn"><strong>未找到有效的代码锚点</strong>这是代码缺口：本 LLR 没有通过的 <code>@satisfies</code> 代码位置。它可能与层间链接无关（上方路径仍可能存在）；平台不会用“看起来相关”的函数来填这个缺口。</div>`;
      } else {
        box.innerHTML = `<div class="section-empty"><strong>${esc(LEVEL_LABEL[detail.level] || detail.level)}不直接挂代码锚点</strong>代码位置只挂在 LLR 层。请沿着直接下游或完整链示例向下找到一个 LLR，再查看它的关联位置。</div>`;
      }
      return;
    }
    const rows = data.items.map((it) => `<div class="code-item${state.highlightCodeUid === it.uid ? ' is-highlighted' : ''}" data-code-uid="${esc(it.uid)}">
      <div class="code-main"><span class="code-icon">${ICON.code}</span><div><div class="code-loc">${esc(it.file)}<span class="line-no">:${esc(it.anchor_line)}</span></div><div class="code-symbol">${esc(it.symbol)} <span class="sig">${esc(it.signature)}</span></div></div></div>
      <div class="code-side"><span class="tag-chip">@satisfies · 标注行 ${esc(it.tag_line)}</span><button type="button" class="ghost-btn" data-action="copy-code" data-uid="${esc(it.uid)}">复制位置</button></div>
    </div>`).join('');
    const more = data.total > data.items.length ? `<div class="table-foot"><span>第 1–${fmt(data.items.length)} 条，共 ${fmt(data.total)} 个位置（本原型每页取前 25 个）</span><span></span></div>` : '';
    box.innerHTML = rows + more;
  }

  function renderLocalGraph() {
    const detail = state.detail;
    const body = $('local-graph-body');
    const banner = $('local-graph-banner');
    if (!detail) return;
    const up = state.neighbors.upstream.data;
    const down = state.neighbors.downstream.data;
    if (!up || !down) { body.innerHTML = '<div class="section-empty">正在载入邻域…</div>'; banner.textContent = ''; return; }
    const upShow = Math.min(up.items.length, LOCAL_GRAPH_UP_CAP, LOCAL_GRAPH_NODE_CAP - 1);
    const downShow = Math.min(down.items.length, LOCAL_GRAPH_DOWN_CAP, LOCAL_GRAPH_NODE_CAP - 1 - upShow);
    const upItems = up.items.slice(0, upShow);
    const downItems = down.items.slice(0, downShow);
    const shown = 1 + upItems.length + downItems.length;
    const hiddenUp = Math.max(0, up.total - upItems.length);
    const hiddenDown = Math.max(0, down.total - downItems.length);
    if (hiddenUp || hiddenDown) {
      banner.textContent = `超出图形上限：共 ${fmt(up.total + down.total)} 个直接关联，本图只显示 ${fmt(shown)} 个节点（上游 ${fmt(upItems.length)} / 下游 ${fmt(downItems.length)}）→ 后续 ${fmt(hiddenUp + hiddenDown)} 个不在图中，请在上方分页列表查看完整计数与条目。`;
    } else {
      banner.textContent = '';
    }
    if (!upItems.length && !downItems.length) {
      body.innerHTML = `<div class="section-empty"><strong>没有可画的一跳邻居</strong>这是一个孤立端点或层间缺口；图不伪造节点，请以上方文字与计数为准。</div>`;
      return;
    }
    const W = 920;
    const nodeW = 144, nodeH = 24, gap = 25, top = 46;
    const rows = Math.max(upItems.length, downItems.length, 1);
    const H = top + (rows - 1) * gap + nodeH + 22;
    const leftX = 14, rightX = W - 14 - nodeW;
    const centerW = 164;
    const centerX = Math.round((W - centerW) / 2);
    const centerY = top + ((rows - 1) * gap) / 2;
    const yOf = (i, count) => top + ((rows - count) / 2 + i) * gap;
    let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="焦点 ${esc(detail.id)} 与一跳邻居的局部关系示意，共显示 ${shown} 个节点">`;
    svg += `<text class="lg-col-label" x="${leftX}" y="22">直接上游 · 图中 ${upItems.length} / 共 ${fmt(up.total)}</text>`;
    svg += `<text class="lg-col-label" x="${rightX}" y="22" text-anchor="start">直接下游 · 图中 ${downItems.length} / 共 ${fmt(down.total)}</text>`;
    upItems.forEach((it, i) => {
      const y = yOf(i, upItems.length);
      svg += `<path class="lg-edge" d="M ${leftX + nodeW} ${y + nodeH / 2} C ${leftX + nodeW + 90} ${y + nodeH / 2}, ${centerX - 90} ${centerY + nodeH / 2}, ${centerX} ${centerY + nodeH / 2}"/>`;
    });
    downItems.forEach((it, i) => {
      const y = yOf(i, downItems.length);
      svg += `<path class="lg-edge" d="M ${centerX + centerW} ${centerY + nodeH / 2} C ${centerX + centerW + 90} ${centerY + nodeH / 2}, ${rightX - 90} ${y + nodeH / 2}, ${rightX} ${y + nodeH / 2}"/>`;
    });
    const node = (it, x, y, extraClass) => `<g class="lg-node${extraClass ? ' ' + extraClass : ''}" data-focus-id="${esc(it.id)}" role="button" tabindex="0" aria-label="设焦点到 ${esc(it.id)}"><rect x="${x}" y="${y}" width="${nodeW}" height="${nodeH}" rx="5"/><text x="${x + 9}" y="${y + 16}">${esc(it.id)}</text></g>`;
    upItems.forEach((it, i) => { svg += node(it, leftX, yOf(i, upItems.length), ''); });
    svg += `<g class="lg-node focus"><rect x="${centerX}" y="${centerY}" width="${centerW}" height="${nodeH}" rx="5"/><text x="${centerX + centerW / 2}" y="${centerY + 16}" text-anchor="middle">${esc(detail.id)} · 焦点</text></g>`;
    downItems.forEach((it, i) => { svg += node(it, rightX, yOf(i, downItems.length), ''); });
    svg += '</svg>';
    body.innerHTML = svg;
  }

  function renderFocus() {
    const detail = state.detail;
    if (!detail) return;
    renderHeader(detail);
    renderPaths();
    renderTable('upstream');
    renderTable('downstream');
    renderReachLine();
    renderCode();
    if ($('local-graph-card').open) renderLocalGraph();
    else { $('local-graph-body').innerHTML = ''; $('local-graph-banner').textContent = ''; }
    $('foot-fingerprint').textContent = `本地只读派生索引 · 当前焦点 ${detail.id} 及直接邻域按需载入 · 合成压测数据`;
  }

  async function setFocus(id, highlightUid) {
    if (!id) return;
    state.focusId = id;
    state.highlightCodeUid = highlightUid || null;
    state.detail = null;
    state.ancestor = null;
    state.codeData = null;
    state.descData = null;
    state.descLoading = false;
    state.paths = { dir: null, data: null, cache: {}, error: null };
    state.neighbors = {
      upstream: { page: 0, data: null, error: null, loading: false },
      downstream: { page: 0, data: null, error: null, loading: false },
    };
    syncURL();
    const seq = ++state.focusSeq;
    $('workspace').setAttribute('aria-busy', 'true');
    $('focus-loading-text').textContent = `正在载入 ${id} 的身份与直接邻域…`;
    showFocusState('loading');
    try {
      const base = `/api/requirement/${encodeURIComponent(id)}`;
      const detail = await api(base);
      const dir = defaultPathDirection(detail);
      const tasks = [
        api(`${base}/neighbors`, { direction: 'upstream', pageSize: NEIGHBOR_PAGE_SIZE, page: 0 }),
        api(`${base}/neighbors`, { direction: 'downstream', pageSize: NEIGHBOR_PAGE_SIZE, page: 0 }),
        api(`${base}/code-locations`, { pageSize: 25, page: 0 }),
        api(`${base}/paths`, { direction: dir, limit: PATH_SAMPLE_LIMIT, maxDepth: 8 }),
        detail.level !== 'TOP' ? api(`${base}/ancestors`) : Promise.resolve(null),
      ];
      const [up, down, codeData, pathData, ancestor] = await Promise.all(tasks);
      if (seq !== state.focusSeq) return;
      state.detail = detail;
      state.ancestor = ancestor;
      state.codeData = codeData;
      state.paths = { dir, data: pathData, cache: { [dir]: pathData }, error: null };
      state.neighbors.upstream = { page: 0, data: up, error: null, loading: false };
      state.neighbors.downstream = { page: 0, data: down, error: null, loading: false };
      state.paths.dir = dir;
      showFocusState('content');
      renderFocus();
      $('workspace').setAttribute('aria-busy', 'false');
      $('workspace').scrollTop = 0;
      if (state.highlightCodeUid) {
        const el = document.querySelector(`.code-item[data-code-uid="${CSS.escape(state.highlightCodeUid)}"]`);
        if (el) el.scrollIntoView({ block: 'center', behavior: 'auto' });
      }
    } catch (err) {
      if (seq !== state.focusSeq) return;
      $('workspace').setAttribute('aria-busy', 'false');
      showFocusError(err.message || String(err));
    }
  }

  async function goNeighborPage(direction, page) {
    const detail = state.detail;
    const slot = state.neighbors[direction];
    if (!detail || !slot || !slot.data || slot.loading) return;
    const pages = Math.max(1, Math.ceil(slot.data.total / slot.data.pageSize));
    const target = clamp(page, 0, pages - 1);
    if (target === slot.data.page) return;
    slot.loading = true;
    slot.error = null;
    const base = `/api/requirement/${encodeURIComponent(detail.id)}`;
    try {
      const res = await api(`${base}/neighbors`, { direction, page: target, pageSize: NEIGHBOR_PAGE_SIZE });
      if (state.detail !== detail) return;
      slot.data = res;
      slot.page = target;
      slot.loading = false;
      renderTable(direction);
      if ($('local-graph-card').open) renderLocalGraph();
    } catch (err) {
      slot.error = err.message || String(err);
      slot.loading = false;
      renderTable(direction);
    }
  }

  async function loadPaths(dir) {
    const detail = state.detail;
    if (!detail || state.paths.dir === dir || pathTrivialDisabled(detail, dir)) return;
    if (state.paths.cache[dir]) { state.paths.dir = dir; state.paths.data = state.paths.cache[dir]; renderPaths(); return; }
    try {
      const res = await api(`/api/requirement/${encodeURIComponent(detail.id)}/paths`, { direction: dir, limit: PATH_SAMPLE_LIMIT, maxDepth: 8 });
      if (state.detail !== detail) return;
      state.paths.cache[dir] = res;
      state.paths.dir = dir;
      state.paths.data = res;
      renderPaths();
    } catch (err) {
      $('path-summary').innerHTML = `<span style="color:var(--warn-ink)">路径载入失败：${esc(err.message || String(err))}</span>`;
    }
  }

  async function computeDescendants() {
    const detail = state.detail;
    if (!detail || state.descLoading) return;
    state.descLoading = true;
    renderReachLine();
    try {
      const res = await api(`/api/requirement/${encodeURIComponent(detail.id)}/descendants`);
      if (state.detail !== detail) return;
      state.descData = res;
      state.descLoading = false;
      renderReachLine();
    } catch (err) {
      state.descLoading = false;
      renderReachLine();
      $('desc-count-line').hidden = false;
      $('desc-count-line').style.color = 'var(--warn-ink)';
      $('desc-count-line').textContent = `全部后代计数失败：${err.message || String(err)}`;
    }
  }

  // ======================================================================
  // Clipboard, dialogs, toast
  // ======================================================================
  let toastTimer = 0;
  function toast(message) {
    const el = $('toast');
    el.textContent = message;
    el.classList.add('is-visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('is-visible'), 1800);
  }
  async function copyText(text, okMessage) {
    let ok = false;
    try { await navigator.clipboard.writeText(text); ok = true; }
    catch (err) {
      try {
        const ta = document.createElement('textarea');
        ta.value = text; ta.setAttribute('readonly', 'readonly'); ta.style.position = 'fixed'; ta.style.left = '-9999px';
        document.body.appendChild(ta); ta.select(); ok = document.execCommand('copy'); ta.remove();
      } catch (err2) { ok = false; }
    }
    toast(ok ? okMessage : `复制失败，请手动选取：${text}`);
  }
  function openDetailDialog() {
    const detail = state.detail;
    if (!detail) return;
    const src = detail.source || {};
    const fields = [
      ['kind', src.kind], ['module', src.module], ['moduleVersion', src.moduleVersion], ['status', src.status],
      ['absoluteNumber', src.absoluteNumber], ['objectId', src.objectId], ['modified', src.modified], ['file', src.file], ['row', src.row],
    ].filter(([, v]) => v !== undefined && v !== null && v !== '');
    $('detail-dialog-body').innerHTML = `
      <h3>需求正文 · ${esc(detail.id)}</h3>
      <div class="body-text">${esc(detail.text)}</div>
      <h3>层级与当前状态</h3>
      <p>${esc(LEVEL_LABEL[detail.level] || detail.level)}（${esc(detail.level)}）· ${gapPills(detail.gapMask || 0)}</p>
      <p>标题：${esc(detail.title)}</p>
      <h3>来源字段（canonical JSON 原值）</h3>
      <dl class="source-grid">${fields.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl>
      <h3>当前焦点载入范围</h3>
      <p>身份、正文与来源：1 条需求；直接上游：${fmt(detail.counts.upstream)} 条（每页 ${NEIGHBOR_PAGE_SIZE}）；直接下游：${fmt(detail.counts.downstream)} 条（每页 ${NEIGHBOR_PAGE_SIZE}）；关联代码位置：${fmt(detail.counts.code)} 个。未把其他 5,999 条需求接入本视图。</p>`;
    $('detail-dialog').showModal();
  }
  function openAboutDialog() {
    const h = state.health;
    const c = h ? h.counts : null;
    $('about-dialog-body').innerHTML = h ? `
      <p>这是验证“<strong>检索优先 + 聚焦证据链</strong>”的独立规模实验室原型：全局入口是跨层检索，不是全量树图。所有需求、链接与代码位置均为<strong>合成压测数据</strong>，只用于性能与交互验证，不是真实适航需求或认证证据。</p>
      <h3>当前数据规模</h3>
      <dl class="stat-list">
        <div><dt>需求总数</dt><dd>${fmt(c.requirements)}</dd></div>
        <div><dt>TOP / HLR / LLR</dt><dd>${fmt(c.TOP)} / ${fmt(c.HLR)} / ${fmt(c.LLR)}</dd></div>
        <div><dt>层间链接 links</dt><dd>${fmt(c.links)}</dd></div>
        <div><dt>代码位置 / 已链接</dt><dd>${fmt(c.codeLocations)} / ${fmt(c.linkedCodeLocations)}</dd></div>
        <div><dt>有缺口的需求</dt><dd>${fmt(c.gapRequirements)}</dd></div>
        <div><dt>完整需求</dt><dd>${fmt(c.completeRequirements)}</dd></div>
      </dl>
      <h3>为什么不是一张大图</h3>
      <ul>
        <li>全量数据是 6,000 个需求、${fmt(c.links)} 条边，只存 DAG 就有 <strong>134,903</strong> 条完整 TOP→HLR→LLR 链实例。这让“把图铺开”既画不下，也无法读。</li>
        <li>检索只取回一页（最多 200 条）并用虚拟列表：DOM 中通常只有十几行，真实行数以列表右上角 <code>DOM 行</code> 为准。</li>
        <li>选中后只取当前焦点、直接上下游各一页（${NEIGHBOR_PAGE_SIZE} 条/页）、最多 ${PATH_SAMPLE_LIMIT} 条路径示例与代码位置；全部后代计数只在点击后按需计算。</li>
        <li>局部关系图默认收起并只画一跳、最多 ${LOCAL_GRAPH_NODE_CAP} 个节点；超出时显示“超出图形上限”并引导回列表，不参与任何计数。</li>
      </ul>
      <h3>键盘与深链</h3>
      <p><code>↑</code> / <code>↓</code> 选择结果，<code>Enter</code> 聚焦，<code>/</code> 或 <code>⌘K</code> / <code>Ctrl K</code> 聚焦搜索框，<code>Esc</code> 清空搜索或关闭弹层。当前焦点与搜索词写入 URL 的 <code>focus</code> / <code>q</code> / <code>level</code> 参数，可刷新与转发。</p>
      <h3>本地只读索引</h3>
      <p>SQLite FTS5 分词器：<code>${esc(h.tokenizer)}</code> · 索引 ${fmt(Math.round(h.dbBytes / 1024 / 1024 * 10) / 10)} MiB · 原型 SQLite ${esc(h.sqliteVersion)}。索引是派生只读产物，canonical extended JSON 仍是权威源；源 SHA-256：<code style="overflow-wrap:anywhere">${esc(h.sourceSha256)}</code>。</p>
      <div class="note-box">原型边界：只读合成数据；代码位置只提供标注元数据，不渲染源码正文；无书签/导出；本机性能数字见 scale_lab/README.md，内网低端终端需复测。集成进旗舰时由 Studio 视图承担源码与报告。</div>
    ` : `<p>正在读取本地索引信息…</p><p>请确认已启动 <code>python3 -m scale_lab.scale_index serve</code>。</p>`;
    $('about-dialog').showModal();
  }

  // ======================================================================
  // Event wiring
  // ======================================================================
  function initStaticEvents() {
    const isMac = /Mac|iPhone|iPad/.test(navigator.platform || '');
    $('search-shortcut').textContent = isMac ? '⌘ K' : 'Ctrl K';

    searchInput.addEventListener('compositionstart', () => { state.composing = true; });
    searchInput.addEventListener('compositionend', () => {
      state.composing = false;
      state.q = searchInput.value;
      $('search-clear').hidden = !searchInput.value;
      clearTimeout(state.searchTimer);
      state.searchTimer = setTimeout(() => runSearch(), 90);
    });
    searchInput.addEventListener('input', () => {
      $('search-clear').hidden = !searchInput.value;
      if (state.composing) return;
      state.q = searchInput.value;
      clearTimeout(state.searchTimer);
      state.searchTimer = setTimeout(() => runSearch(), 110);
    });
    searchInput.addEventListener('keydown', (e) => {
      if (e.isComposing || state.composing) return;
      if (e.key === 'ArrowDown') { e.preventDefault(); moveActive(1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); moveActive(-1); }
      else if (e.key === 'Enter') {
        if (state.loading) return;
        const item = state.items[state.activeIndex];
        if (item) { e.preventDefault(); focusResult(item); }
      } else if (e.key === 'Escape') {
        if (searchInput.value || state.q) { e.preventDefault(); resetSearchInput(); }
        else searchInput.blur();
      }
    });
    $('search-clear').addEventListener('click', () => { resetSearchInput(); searchInput.focus(); });
    $('results-viewport').addEventListener('scroll', onResultsScroll, { passive: true });
    window.addEventListener('resize', () => { if (state.items.length) renderResults(); });
    resultsInner.addEventListener('click', (e) => {
      const row = e.target.closest('.result-row');
      if (!row) return;
      const index = Number(row.dataset.index);
      if (!Number.isInteger(index) || index < 0 || index >= state.items.length) return;
      state.activeIndex = index;
      renderResults();
      focusResult(state.items[index]);
    });
    $('results-empty').addEventListener('click', (e) => {
      if (e.target.closest('#btn-retry-search')) runSearch();
      else if (e.target.closest('#btn-reset-search')) {
        if (state.q) { searchInput.value = ''; state.q = ''; $('search-clear').hidden = true; }
        state.level = ''; state.status = 'all';
        runSearch();
      }
    });
    $('level-filters').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-level-filter]');
      if (!btn) return;
      state.level = btn.dataset.levelFilter;
      runSearch();
    });
    $('status-filters').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-status-filter]');
      if (!btn) return;
      state.status = btn.dataset.statusFilter;
      runSearch();
    });

    document.querySelectorAll('[data-try]').forEach((btn) => btn.addEventListener('click', () => {
      const q = btn.dataset.try;
      searchInput.value = q; state.q = q; $('search-clear').hidden = false;
      runSearch(); searchInput.focus();
    }));
    $('btn-open-example').addEventListener('click', () => {
      searchInput.value = 'SSY-LLR-0121'; state.q = 'SSY-LLR-0121'; $('search-clear').hidden = false;
      runSearch(); setFocus('SSY-LLR-0121', null);
    });

    document.addEventListener('keydown', (e) => {
      const target = e.target;
      const typing = target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable);
      if ((e.key === 'k' || e.key === 'K') && (e.metaKey || e.ctrlKey)) {
        e.preventDefault(); searchInput.focus(); searchInput.select();
      } else if (e.key === '/' && !typing && !document.querySelector('dialog[open]')) {
        e.preventDefault(); searchInput.focus(); searchInput.select();
      }
    });

    $('btn-copy-id').addEventListener('click', () => { if (state.detail) copyText(state.detail.id, `已复制编号 ${state.detail.id}`); });
    $('btn-detail').addEventListener('click', openDetailDialog);
    $('btn-about').addEventListener('click', openAboutDialog);
    $('btn-desc-count').addEventListener('click', computeDescendants);
    $('path-tab-up').addEventListener('click', () => loadPaths('up'));
    $('path-tab-down').addEventListener('click', () => loadPaths('down'));
    $('local-graph-card').addEventListener('toggle', () => {
      if ($('local-graph-card').open) renderLocalGraph();
      else { $('local-graph-body').innerHTML = ''; $('local-graph-banner').textContent = ''; }
    });
    $('local-graph-card').addEventListener('keydown', (e) => {
      if ((e.key === 'Enter' || e.key === ' ') && e.target.closest('.lg-node[data-focus-id]')) {
        e.preventDefault(); setFocus(e.target.closest('.lg-node[data-focus-id]').dataset.focusId, null);
      }
    });
    $('local-graph-card').addEventListener('click', (e) => {
      const node = e.target.closest('.lg-node[data-focus-id]');
      if (node) setFocus(node.dataset.focusId, null);
    });

    $('workspace').addEventListener('click', (e) => {
      const actionEl = e.target.closest('[data-action]');
      if (actionEl) {
        const action = actionEl.dataset.action;
        if (action === 'neighbor-page') { goNeighborPage(actionEl.dataset.dir, Number(actionEl.dataset.page)); return; }
        if (action === 'copy-code') {
          const uid = actionEl.dataset.uid;
          const it = state.codeData && state.codeData.items.find((c) => c.uid === uid);
          if (it) copyText(`${it.file}:${it.anchor_line}`, `已复制位置 ${it.file}:${it.anchor_line}`);
          return;
        }
        if (action === 'retry-focus') { if (state.focusId) setFocus(state.focusId, state.highlightCodeUid); return; }
        if (action === 'retry-neighbors') { goNeighborPage(actionEl.dataset.dir, state.neighbors[actionEl.dataset.dir].page); return; }
      }
      const focusEl = e.target.closest('[data-focus-id]');
      if (focusEl) { setFocus(focusEl.dataset.focusId, null); }
    });
    $('workspace').addEventListener('keydown', (e) => {
      if ((e.key === 'Enter' || e.key === ' ') && e.target.closest('.lg-node[data-focus-id]')) {
        e.preventDefault(); setFocus(e.target.closest('.lg-node[data-focus-id]').dataset.focusId, null);
      }
    });
    $('workspace').addEventListener('scroll', () => {}, { passive: true });

    document.querySelectorAll('dialog').forEach((dialog) => {
      dialog.addEventListener('click', (e) => {
        if (e.target === dialog) dialog.close();
        if (e.target.closest('[data-close-dialog]')) dialog.close();
      });
    });
  }

  async function loadHealth() {
    try {
      const h = await api('/api/health');
      state.health = h;
      if (h.counts && h.counts.requirements) $('data-chip').textContent = `合成压测数据 · ${fmt(h.counts.requirements)} 条需求`;
    } catch (err) { /* the search rail surfaces connectivity errors if the API is down */ }
  }

  async function init() {
    initStaticEvents();
    const params = new URLSearchParams(window.location.search);
    const level = (params.get('level') || '').toUpperCase();
    if (['TOP', 'HLR', 'LLR', 'CODE'].includes(level)) state.level = level;
    state.q = params.get('q') || '';
    searchInput.value = state.q;
    $('search-clear').hidden = !state.q;
    renderFilters();
    loadHealth();
    const focus = params.get('focus') || '';
    await Promise.all([runSearch(), focus ? setFocus(focus, null) : Promise.resolve()]);
    // If the page was opened with only ?focus=... the left list starts at the full browse list;
    // keep it that way (search-first: results are not silently filtered by the focused node).
  }

  document.addEventListener('DOMContentLoaded', init);
})();
