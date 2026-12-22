/* ==========================================================================
   SSY TraceWeave · 项目中心（平台控制台）
   零依赖静态 SPA。所有项目/任务/证据数据来自平台 HTTP API；localStorage
   只保存“上次选中的项目 id”，不作为数据源。
   ========================================================================== */
(() => {
  'use strict';

  const POLL_MS = 900;
  const STORAGE_KEY = 'traceweave.console.selectedProjectId';
  const COVERAGE_PAGE_SIZE = 5;
  const ROLES = ['top', 'high', 'low', 'links'];
  const ROLE_LABEL = {
    top: { full: '顶层需求 TOP', short: '顶层 TOP' },
    high: { full: '高级需求 HLR', short: '高级 HLR' },
    low: { full: '低级需求 LLR', short: '低级 LLR' },
    links: { full: '追溯链接 LINKS', short: '追溯链接' },
  };
  const ROLE_ORDER = { top: 0, high: 1, low: 2, links: 3 };
  const SOURCE_STATUS = {
    queued: { tone: 'running', label: '排队中' },
    running: { tone: 'running', label: '扫描中' },
    ready: { tone: 'success', label: '已就绪' },
    failed: { tone: 'danger', label: '失败' },
  };
  const SNAPSHOT_STATUS = {
    staged: { tone: 'neutral', label: '已暂存 · 待使用' },
    active: { tone: 'success', label: '当前基线' },
    superseded: { tone: 'neutral', label: '已被取代' },
    failed: { tone: 'danger', label: '校验失败' },
  };
  const EVIDENCE_STATUS = {
    queued: { tone: 'running', label: '排队中' },
    building: { tone: 'running', label: '构建中' },
    ready: { tone: 'neutral', label: '就绪' },
    failed: { tone: 'danger', label: '构建失败' },
  };
  const JOB_STATUS = { queued: '排队中', running: '进行中', succeeded: '成功', failed: '失败' };
  const LEVEL_FIELD_LABEL = { covered: '已覆盖', gaps: '缺口', traceGaps: '追溯缺口', issues: '问题', links: '链接', annotations: '标注' };

  const ICON_ALERT = '<svg viewBox="0 0 20 20" width="17" height="17" fill="none" aria-hidden="true"><path d="M10 3.2 2.6 16.2h14.8L10 3.2Z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/><path d="M10 8v3.6M10 14v.2" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>';
  const ICON_CHECK = '<svg viewBox="0 0 20 20" width="17" height="17" fill="none" aria-hidden="true"><circle cx="10" cy="10" r="7.2" stroke="currentColor" stroke-width="1.6"/><path d="m6.8 10.2 2.2 2.2 4.2-4.5" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const ICON_COPY = '<svg viewBox="0 0 16 16" width="13" height="13" fill="none" aria-hidden="true"><rect x="5.5" y="5.5" width="8" height="8" rx="1.6" stroke="currentColor" stroke-width="1.4"/><path d="M10.5 3.5v-.2A1.3 1.3 0 0 0 9.2 2H3.8A1.3 1.3 0 0 0 2.5 3.3v5.4A1.3 1.3 0 0 0 3.8 10h.2" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>';

  const state = {
    projects: [],
    projectsLoaded: false,
    listLoading: false,
    selectedId: null,
    detail: null,
    detailToken: 0,
    projectMeta: {},
    errors: {},
    submitting: { source: false, requirements: false, evidence: false, activate: null, snapshotActivate: null },
    sourceMode: 'upload',
    sourceFile: null,
    sourceInspect: { loading: false, loadingPreset: null, attempted: false, token: 0, root: null, resolved: null, resolvedPreset: null },
    reqFiles: { top: null, high: null, low: null, links: null },
    selection: { sourceId: null, snapshotId: null },
    selectionSig: { source: null, snapshot: null },
    tracked: new Map(),
    finishedJobs: new Set(),
    scopeJob: { source: null, evidence: null },
    pollTimer: null,
    lastSourcePayload: null,
    lastReqPayload: null,
    dialogSubmitting: false,
    diff: { fromId: null, toId: null, loading: false, result: null, error: null, loaded: null },
    coverage: {
      evidenceId: null, view: 'all', query: '', level: '', limit: COVERAGE_PAGE_SIZE, offset: 0,
      data: null, loading: false, error: null, loaded: null, seq: 0,
    },
    reviewBase: {},
  };

  // ── 小工具 ──────────────────────────────────────────────────────────────

  const $ = (id) => document.getElementById(id);

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function pad2(n) { return String(n).padStart(2, '0'); }

  function formatFullTime(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
  }

  function formatShortTime(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  }

  function formatRelative(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    const diff = Date.now() - d.getTime();
    if (diff < 0) return formatShortTime(iso);
    const min = Math.floor(diff / 60000);
    if (min < 1) return '刚刚';
    if (min < 60) return `${min} 分钟前`;
    const hr = Math.floor(min / 60);
    if (hr < 24) return `${hr} 小时前`;
    const day = Math.floor(hr / 24);
    if (day < 7) return `${day} 天前`;
    return formatShortTime(iso);
  }

  function formatBytes(n) {
    const num = Number(n);
    if (!isFinite(num) || num < 0) return '—';
    if (num < 1024) return `${num} B`;
    if (num < 1024 * 1024) return `${(num / 1024).toFixed(num < 10240 ? 1 : 0)} KB`;
    if (num < 1024 * 1024 * 1024) return `${(num / (1024 * 1024)).toFixed(1)} MB`;
    return `${(num / (1024 * 1024 * 1024)).toFixed(2)} GB`;
  }

  function fmtNum(v) {
    if (typeof v === 'number' && isFinite(v)) return v.toLocaleString('zh-CN');
    return esc(v == null ? '—' : v);
  }

  function shortId(id, max = 16) {
    const s = String(id == null ? '' : id);
    if (!s) return '—';
    return s.length <= max ? s : `${s.slice(0, max - 1)}…`;
  }

  function shortHash(hash, len = 12) {
    const s = String(hash == null ? '' : hash);
    if (!s) return '—';
    return s.length <= len ? s : `${s.slice(0, len)}…`;
  }

  function timeVal(iso) {
    const t = new Date(iso || 0).getTime();
    return isNaN(t) ? 0 : t;
  }

  function sortDesc(list) {
    return (Array.isArray(list) ? list.slice() : []).sort((a, b) => timeVal(b && b.createdAt) - timeVal(a && a.createdAt));
  }

  function safeHref(url) {
    if (typeof url !== 'string') return '#';
    const u = url.trim();
    if (u.startsWith('/') && !u.startsWith('//')) return u;
    if (/^https?:\/\//i.test(u)) return u;
    return '#';
  }

  function safeFilename(id) {
    return String(id == null ? '' : id).replace(/[^A-Za-z0-9._-]/g, '_');
  }

  function errorText(err) {
    if (err && typeof err.message === 'string' && err.message) return err.message;
    return '发生未知错误，请重试。';
  }

  // ── API 层 ──────────────────────────────────────────────────────────────

  class ApiError extends Error {
    constructor(message, code, details, status) {
      super(message);
      this.name = 'ApiError';
      this.code = code || 'ERROR';
      this.details = details == null ? null : details;
      this.status = status || 0;
    }
  }

  async function api(path, options = {}) {
    const method = options.method || 'GET';
    const hasBody = options.body !== undefined;
    let res;
    try {
      res = await fetch(path, {
        method,
        headers: hasBody ? { 'Content-Type': 'application/json', Accept: 'application/json' } : { Accept: 'application/json' },
        body: hasBody ? JSON.stringify(options.body) : undefined,
        cache: 'no-store',
        credentials: 'same-origin',
      });
    } catch (e) {
      throw new ApiError('无法连接到平台服务，请确认服务正在运行、网络正常后重试。', 'NETWORK_ERROR', null, 0);
    }
    let text = '';
    try { text = await res.text(); } catch (e) { text = ''; }
    let data = null;
    if (text) { try { data = JSON.parse(text); } catch (e) { data = null; } }
    if (!res.ok) {
      const err = data && typeof data === 'object' ? data.error : null;
      if (err && typeof err === 'object') {
        throw new ApiError(err.message || `请求失败（HTTP ${res.status}）。`, err.code || 'HTTP_ERROR', err.details, res.status);
      }
      if (typeof err === 'string' && err) throw new ApiError(err, 'HTTP_ERROR', null, res.status);
      throw new ApiError(`请求失败（HTTP ${res.status}${res.statusText ? ` ${res.statusText}` : ''}）。请稍后重试。`, 'HTTP_ERROR', null, res.status);
    }
    if (data === null) {
      throw new ApiError('服务端返回了无法解析的响应，请确认后端版本与前端一致后重试。', 'BAD_RESPONSE', null, res.status);
    }
    return data;
  }

  function formatErrorDetails(details) {
    if (details == null) return '';
    if (typeof details === 'string') return details;
    const lines = [];
    const pushIssue = (item) => {
      if (item == null) return;
      if (typeof item === 'string' || typeof item === 'number') { lines.push(String(item)); return; }
      if (Array.isArray(item)) { item.forEach(pushIssue); return; }
      if (typeof item === 'object') {
        const loc = [];
        if (item.file || item.filename) loc.push(String(item.file || item.filename));
        if (item.role) loc.push(String(item.role).toUpperCase());
        const row = item.row != null ? item.row : item.line;
        if (row != null) loc.push(`第 ${row} 行`);
        if (item.column != null) loc.push(`列「${item.column}」`);
        else if (item.field != null) loc.push(`字段「${item.field}」`);
        const msg = item.message || item.msg || item.reason || '';
        if (loc.length || msg) { lines.push(`${loc.length ? `${loc.join(' ')}：` : ''}${msg}`); return; }
      }
      try { lines.push(JSON.stringify(item)); } catch (e) { lines.push(String(item)); }
    };
    if (Array.isArray(details)) {
      pushIssue(details);
    } else if (typeof details === 'object') {
      let handled = false;
      for (const key of ['errors', 'issues', 'items', 'problems', 'violations']) {
        if (Array.isArray(details[key])) { pushIssue(details[key]); handled = true; }
      }
      if (!handled) {
        if (details.message || details.row != null || details.line != null || details.column != null || details.file) {
          pushIssue(details);
        } else {
          for (const [k, v] of Object.entries(details)) {
            if (v == null || v === '') continue;
            lines.push(`${k}: ${typeof v === 'object' ? JSON.stringify(v) : v}`);
          }
        }
      }
    } else {
      lines.push(String(details));
    }
    return lines.join('\n');
  }

  // ── 错误与提示 ──────────────────────────────────────────────────────────

  const ERROR_TITLES = { global: '加载失败', source: '源码操作失败', requirements: '需求快照操作失败', evidence: '证据模型操作失败' };

  function setError(scope, err, retry) {
    const message = errorText(err);
    const details = err && err.details != null ? formatErrorDetails(err.details) : '';
    state.errors[scope] = { message, details, retry: typeof retry === 'function' ? retry : null };
    renderErrors();
    announce(`操作失败：${message}`);
  }

  function showFormError(scope, message) {
    state.errors[scope] = { message, details: '', retry: null };
    renderErrors();
    announce(`无法提交：${message}`);
  }

  function clearError(scope) {
    if (state.errors[scope]) { delete state.errors[scope]; renderErrors(); }
  }

  function errorBannerHtml(scope, e) {
    const title = ERROR_TITLES[scope] || '操作失败';
    return `<div class="error-banner" data-error-scope="${esc(scope)}">
      <span class="error-banner-icon">${ICON_ALERT}</span>
      <div class="error-banner-body">
        <div class="error-banner-title">${esc(title)}</div>
        <div class="error-banner-msg">${esc(e.message)}</div>
        ${e.details ? `<pre class="error-banner-details" aria-label="错误详情">${esc(e.details)}</pre>` : ''}
      </div>
      <div class="error-banner-actions">
        ${e.retry ? `<button type="button" class="btn error-retry" data-action="retry-error" data-scope="${esc(scope)}">重试</button>` : ''}
        <button type="button" class="btn error-dismiss" data-action="dismiss-error" data-scope="${esc(scope)}">关闭</button>
      </div>
    </div>`;
  }

  function renderErrors() {
    const g = $('global-error');
    if (g) g.innerHTML = state.errors.global ? errorBannerHtml('global', state.errors.global) : '';
    for (const scope of ['source', 'requirements', 'evidence']) {
      const slot = document.querySelector(`[data-error-slot="${scope}"]`);
      if (slot) slot.innerHTML = state.errors[scope] ? errorBannerHtml(scope, state.errors[scope]) : '';
    }
  }

  function announce(message) {
    const el = $('sr-status');
    if (!el) return;
    el.textContent = '';
    window.setTimeout(() => { el.textContent = message; }, 40);
  }

  function toast(message, tone = 'success') {
    const box = $('toasts');
    if (!box) return;
    const div = document.createElement('div');
    div.className = `toast is-${tone}`;
    div.setAttribute('role', tone === 'error' ? 'alert' : 'status');
    div.innerHTML = `<span class="toast-icon">${tone === 'success' ? ICON_CHECK : ICON_ALERT}</span><span class="toast-msg">${esc(message)}</span><button type="button" class="toast-close" data-action="dismiss-toast" aria-label="关闭提示">×</button>`;
    box.appendChild(div);
    div._timer = window.setTimeout(() => removeToast(div), tone === 'error' ? 6500 : 4800);
    while (box.children.length > 4) removeToast(box.firstElementChild);
  }

  function removeToast(el) {
    if (!el) return;
    if (el._timer) window.clearTimeout(el._timer);
    el.remove();
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return true; }
    } catch (e) { /* 继续尝试回退方案 */ }
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed'; ta.style.top = '0'; ta.style.left = '-9999px'; ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      return ok;
    } catch (e) { return false; }
  }

  // ── 焦点保持的局部重绘 ──────────────────────────────────────────────────

  function replaceHTML(container, html) {
    if (!container || container.innerHTML === html) return;
    const active = document.activeElement;
    let key = null;
    if (active && container.contains(active)) {
      key = active.getAttribute('data-focus-key') || active.id || null;
    }
    container.innerHTML = html;
    if (key) {
      const target = Array.from(container.querySelectorAll('[data-focus-key]')).find((el) => el.getAttribute('data-focus-key') === key);
      if (target && target !== document.activeElement && !target.disabled) target.focus({ preventScroll: true });
    }
  }

  // ── localStorage：只记选中项目 id ───────────────────────────────────────

  function readStoredSelection() {
    try { return window.localStorage.getItem(STORAGE_KEY); } catch (e) { return null; }
  }

  function persistSelection(id) {
    try {
      if (id) window.localStorage.setItem(STORAGE_KEY, id);
      else window.localStorage.removeItem(STORAGE_KEY);
    } catch (e) { /* 隐私模式或存储不可用时忽略；数据仍以 API 为准 */ }
  }

  function parseHash() {
    const m = /^#\/projects\/([^/?#]+)/.exec(window.location.hash || '');
    if (!m) return null;
    try { return decodeURIComponent(m[1]); } catch (e) { return null; }
  }

  function writeHash(id) {
    try {
      const next = id ? `#/projects/${encodeURIComponent(id)}` : '#/';
      if (window.location.hash !== next) window.history.replaceState(null, '', next);
    } catch (e) { /* file:// 等环境忽略 */ }
  }

  // ── 项目列表与选择 ──────────────────────────────────────────────────────

  function deriveProjectBadge(detail) {
    const jobs = Array.isArray(detail.jobs) ? detail.jobs : [];
    if (jobs.some((j) => j.status === 'queued' || j.status === 'running')) return { label: '处理中', tone: 'running' };
    if (detail.active) return { label: '已生效', tone: 'active' };
    const evs = Array.isArray(detail.evidenceRevisions) ? detail.evidenceRevisions : [];
    if (evs.some((e) => e.status === 'ready')) return { label: '待激活', tone: 'idle' };
    if (evs.some((e) => e.status === 'queued' || e.status === 'building')) return { label: '处理中', tone: 'running' };
    const latestEv = sortDesc(evs)[0];
    if (latestEv && latestEv.status === 'failed') return { label: '失败', tone: 'failed' };
    const latestSrc = sortDesc(detail.sourceRevisions)[0];
    if (latestSrc && latestSrc.status === 'failed' && !evs.length) return { label: '失败', tone: 'failed' };
    return { label: '未配置', tone: 'idle' };
  }

  function renderProjects() {
    const list = $('project-list');
    if (!list) return;
    list.setAttribute('aria-busy', String(!state.projectsLoaded && state.listLoading));
    if (!state.projectsLoaded) {
      replaceHTML(list, `<p class="sidebar-note">${state.listLoading || !state.errors.global ? '正在读取项目…' : '暂时无法读取项目列表，请重试。'}</p>`);
      return;
    }
    if (!state.projects.length) {
      replaceHTML(list, '<p class="sidebar-note">还没有项目。点击「新建项目」开始接入真实工程。</p>');
      return;
    }
    const html = state.projects.map((p) => {
      const selected = p.id === state.selectedId;
      const meta = state.projectMeta[p.id] || (p.activeSummary ? { label: '已生效', tone: 'active' } : { label: '未配置', tone: 'idle' });
      return `<button type="button" class="project-item" data-action="select-project" data-project-id="${esc(p.id)}" aria-current="${selected ? 'true' : 'false'}" title="${esc(p.name)}" data-focus-key="project-${esc(p.id)}">
        <span class="project-item-top"><span class="project-item-name">${esc(p.name)}</span><span class="badge badge-${esc(meta.tone)}">${esc(meta.label)}</span></span>
        <span class="project-item-meta"><span title="${esc(formatFullTime(p.updatedAt))}">更新于 ${esc(formatRelative(p.updatedAt))}</span></span>
      </button>`;
    }).join('');
    replaceHTML(list, html);
  }

  async function refreshProjectStatuses() {
    const pending = state.projects.filter((p) => !p.activeSummary && !state.projectMeta[p.id]).slice(0, 12);
    if (!pending.length) return;
    await Promise.allSettled(pending.map(async (p) => {
      try {
        const detail = await api(`/api/projects/${encodeURIComponent(p.id)}`);
        state.projectMeta[p.id] = deriveProjectBadge(detail);
      } catch (e) {
        state.projectMeta[p.id] = { label: '未配置', tone: 'idle' };
      }
    }));
    renderProjects();
  }

  async function loadProjects(options = {}) {
    const silent = !!options.silent;
    if (!silent) { state.listLoading = true; renderProjects(); }
    try {
      const data = await api('/api/projects');
      const projects = Array.isArray(data && data.projects) ? data.projects : [];
      state.projects = projects;
      state.projectsLoaded = true;
      state.listLoading = false;
      clearError('global');
      const ids = new Set(projects.map((p) => p.id));
      const stored = readStoredSelection();
      const fromHash = parseHash();
      let next = null;
      if (state.selectedId && ids.has(state.selectedId)) next = state.selectedId;
      else if (fromHash && ids.has(fromHash)) next = fromHash;
      else if (stored && ids.has(stored)) next = stored;
      else if (projects.length) next = projects[0].id;
      if (next !== state.selectedId) {
        state.selectedId = next;
        state.detail = null;
        state.detailToken++;
        resetProjectTransient();
        state.selection = { sourceId: null, snapshotId: null };
        state.selectionSig = { source: null, snapshot: null };
      }
      persistSelection(next);
      writeHash(next);
      renderAll();
      if (next) loadDetail(next);
      refreshProjectStatuses();
    } catch (err) {
      state.listLoading = false;
      state.projectsLoaded = state.projects.length > 0 ? state.projectsLoaded : false;
      setError('global', err, () => loadProjects());
      renderAll();
    }
  }

  function selectProject(id) {
    if (!id) return;
    if (!state.projects.some((p) => p.id === id)) return;
    if (state.selectedId === id && state.detail) { renderAll(); return; }
    state.selectedId = id;
    state.detail = null;
    state.detailToken++;
    persistSelection(id);
    writeHash(id);
    resetProjectTransient();
    state.selection = { sourceId: null, snapshotId: null };
    state.selectionSig = { source: null, snapshot: null };
    delete state.errors.global;
    for (const scope of ['source', 'requirements', 'evidence']) delete state.errors[scope];
    renderErrors();
    renderAll();
    loadDetail(id);
  }

  function resetProjectTransient() {
    stopPoll();
    state.tracked.clear();
    state.finishedJobs.clear();
    state.scopeJob = { source: null, evidence: null };
    state.submitting = { source: false, requirements: false, evidence: false, activate: null, snapshotActivate: null };
    state.lastSourcePayload = null;
    state.lastReqPayload = null;
    state.diff = { fromId: null, toId: null, loading: false, result: null, error: null, loaded: null };
    state.coverage = { evidenceId: null, view: 'all', query: '', level: '', limit: COVERAGE_PAGE_SIZE, offset: 0, data: null, loading: false, error: null, loaded: null, seq: state.coverage.seq + 1 };
    state.reviewBase = {};
    resetSourceFileInput();
    resetRequirementForm();
    const pathEl = $('source-path'); if (pathEl) pathEl.value = '';
    const presetEl = $('source-preset'); if (presetEl) presetEl.value = '';
    const configEl = $('source-config-name'); if (configEl) configEl.value = '';
    const dispEl = $('source-display-name'); if (dispEl) dispEl.value = '';
    invalidateSourceInspection({ clearFields: true });
  }

  // ── 详情加载 ────────────────────────────────────────────────────────────

  async function loadDetail(pid, options = {}) {
    if (!pid) return;
    const silent = !!options.silent;
    const token = ++state.detailToken;
    if (!silent) {
      state.detailLoading = true;
      renderApp();
    }
    try {
      const detail = await api(`/api/projects/${encodeURIComponent(pid)}`);
      if (state.selectedId !== pid || token !== state.detailToken) return;
      state.detail = detail;
      state.detailLoading = false;
      state.projectMeta[pid] = deriveProjectBadge(detail);
      if (state.errors.global) { delete state.errors.global; renderErrors(); }
      syncJobsFromDetail(detail);
      reconcileSelections(detail);
      renderAll();
    } catch (err) {
      if (state.selectedId !== pid || token !== state.detailToken) return;
      state.detailLoading = false;
      setError('global', err, () => loadDetail(pid));
      renderAll();
    }
  }

  async function refreshDetailSilent() {
    const pid = state.selectedId;
    if (!pid) return;
    try {
      const detail = await api(`/api/projects/${encodeURIComponent(pid)}`);
      if (state.selectedId !== pid) return;
      state.detail = detail;
      state.detailLoading = false;
      state.projectMeta[pid] = deriveProjectBadge(detail);
      if (state.errors.global) { delete state.errors.global; renderErrors(); }
      syncJobsFromDetail(detail);
      reconcileSelections(detail);
      renderAll();
    } catch (err) {
      if (state.selectedId !== pid) return;
      setError('global', err, () => loadDetail(pid));
    }
  }

  function reconcileSelections(detail) {
    const readySources = sortDesc((detail.sourceRevisions || []).filter((s) => s.status === 'ready'));
    const validSnaps = sortDesc((detail.requirementSnapshots || []).filter((s) => s.status === 'staged' || s.status === 'active'));
    if (!state.selection.sourceId || !readySources.some((s) => s.id === state.selection.sourceId)) {
      state.selection.sourceId = readySources.length ? readySources[0].id : null;
    }
    if (!state.selection.snapshotId || !validSnaps.some((s) => s.id === state.selection.snapshotId)) {
      state.selection.snapshotId = validSnaps.length ? validSnaps[0].id : null;
    }
  }

  // ── 渲染：整体 ──────────────────────────────────────────────────────────

  function renderAll() {
    renderProjects();
    renderApp();
  }

  function renderApp() {
    const loadingEl = $('view-loading');
    const emptyEl = $('empty-state');
    const wsEl = $('workspace');
    if (!loadingEl || !emptyEl || !wsEl) return;
    const hasProjects = state.projectsLoaded && state.projects.length > 0;
    const detailReady = !!(hasProjects && state.selectedId && state.detail && state.detail.project && state.detail.project.id === state.selectedId);
    const loading = !state.projectsLoaded ? !state.errors.global : (!!state.selectedId && !detailReady && !state.errors.global);
    loadingEl.hidden = !loading;
    loadingEl.setAttribute('aria-busy', String(loading));
    emptyEl.hidden = !(state.projectsLoaded && state.projects.length === 0);
    wsEl.hidden = !detailReady;
    if (detailReady) renderDetail();
    renderErrors();
  }

  function setPill(id, tone, label) {
    const el = $(id);
    if (!el) return;
    el.className = `pill pill-${tone}`;
    el.textContent = label;
  }

  function syncButtons() {
    if (!state.detail) return;
    const srcJob = hasTrackedKind('source_scan');
    const btnS = $('btn-source-submit');
    if (btnS) {
      btnS.disabled = state.submitting.source || srcJob;
      btnS.textContent = state.submitting.source ? '正在提交…' : srcJob ? '扫描进行中…' : '开始扫描源码';
    }
    const btnR = $('btn-req-submit');
    if (btnR) {
      btnR.disabled = state.submitting.requirements;
      btnR.textContent = state.submitting.requirements ? '正在读取并校验…' : '保存并校验需求快照';
    }
    const evJob = hasTrackedKind('evidence_build');
    const btnE = $('btn-evidence-submit');
    if (btnE) {
      btnE.disabled = state.submitting.evidence || evJob || !state.selection.sourceId || !state.selection.snapshotId;
      btnE.textContent = state.submitting.evidence ? '正在提交…' : evJob ? '构建进行中…' : '生成追溯模型';
    }
  }

  function renderPills(detail) {
    if (hasTrackedKind('source_scan')) setPill('pill-source', 'running', '扫描中');
    else {
      const latest = sortDesc(detail.sourceRevisions)[0];
      if (!latest) setPill('pill-source', 'idle', '待输入');
      else if (latest.status === 'ready') setPill('pill-source', 'success', '已就绪');
      else if (latest.status === 'failed') setPill('pill-source', 'danger', '失败');
      else setPill('pill-source', 'running', latest.status === 'queued' ? '排队中' : '扫描中');
    }
    if (state.submitting.requirements) setPill('pill-requirements', 'running', '校验中');
    else {
      const snaps = detail.requirementSnapshots || [];
      if (!snaps.length) setPill('pill-requirements', 'idle', '待导入');
      else if (snaps.some((s) => s.status === 'active')) setPill('pill-requirements', 'success', '已导入 · 有基线');
      else setPill('pill-requirements', 'neutral', `已暂存 ${snaps.length} 份`);
    }
    if (hasTrackedKind('evidence_build')) setPill('pill-evidence', 'running', '构建中');
    else if (detail.active) setPill('pill-evidence', 'success', '已生效');
    else {
      const latest = sortDesc(detail.evidenceRevisions)[0];
      if (!latest) setPill('pill-evidence', 'idle', '待构建');
      else if (latest.status === 'ready') setPill('pill-evidence', 'warning', '待激活');
      else if (latest.status === 'failed') setPill('pill-evidence', 'danger', '构建失败');
      else setPill('pill-evidence', 'running', latest.status === 'queued' ? '排队中' : '构建中');
    }
  }

  function renderDetail() {
    const detail = state.detail;
    if (!detail || !detail.project) return;
    const p = detail.project;

    const title = $('project-title'); if (title) title.textContent = p.name || '未命名项目';
    const desc = $('project-desc'); if (desc) desc.textContent = p.description || '暂无项目描述。';
    const upd = $('project-updated'); if (upd) { upd.textContent = `最近更新 ${formatShortTime(p.updatedAt)}`; upd.title = formatFullTime(p.updatedAt); }
    const pidEl = $('project-id'); if (pidEl) { pidEl.textContent = p.id || ''; pidEl.title = p.id || ''; }
    const pidCopy = $('project-id-copy'); if (pidCopy) pidCopy.setAttribute('data-copy', p.id || '');
    document.title = `${p.name || '项目'} · SSY TraceWeave 项目中心`;

    renderActivePanel(detail);
    renderPills(detail);

    renderSourceList(detail);
    renderSnapshotList(detail);
    renderEvidenceList(detail);
    renderSelects(detail);

    renderJobSlot('source');
    renderJobSlot('evidence');
    syncButtons();
    renderAudit(detail);
  }

  function renderActivePanel(detail) {
    const panel = $('active-panel');
    if (!panel) return;
    const active = detail.active;
    if (!active) {
      const html = `<div class="active-empty">
        <span class="active-empty-icon" aria-hidden="true"><svg viewBox="0 0 20 20" width="18" height="18" fill="none"><path d="m10 2.8 7 3.5-7 3.5-7-3.5 7-3.5Z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="m3 10 7 3.5 7-3.5M3 13.5 10 17l7-3.5" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg></span>
        <div class="active-info">
          <div class="active-title-row"><span class="active-title">尚未激活证据版本</span><span class="pill pill-idle pill-plain">未生效</span></div>
          <p class="active-sub">完成下方三步并激活一个就绪版本后，这里会出现打开旗舰追溯平台的入口。</p>
        </div>
      </div>`;
      panel.className = 'active-panel';
      replaceHTML(panel, html);
      return;
    }
    const href = safeHref(active.studioUrl);
    const html = `<div class="active-inner">
      <div class="active-info">
        <div class="active-title-row"><span class="active-title">当前生效的证据版本</span><span class="pill pill-success">已生效</span></div>
        <p class="active-sub">证据模型 <code title="${esc(active.evidenceRevisionId)}">${esc(shortId(active.evidenceRevisionId))}</code> · 源码 <code title="${esc(active.sourceRevisionId || '')}">${esc(shortId(active.sourceRevisionId))}</code> · 需求快照 <code title="${esc(active.requirementSnapshotId || '')}">${esc(shortId(active.requirementSnapshotId))}</code></p>
        <div class="active-meta">
          <span>激活时间 ${esc(formatFullTime(active.activatedAt))}</span>
          <span>操作人 ${esc(active.actor || '本地用户')}</span>
        </div>
      </div>
      <div class="active-cta">
        <a class="btn btn-primary" id="open-studio-cta" href="${esc(href)}" target="_blank" rel="noopener" data-focus-key="open-studio-cta">打开旗舰追溯平台 <span aria-hidden="true">→</span></a>
      </div>
    </div>`;
    panel.className = 'active-panel is-active';
    replaceHTML(panel, html);
  }

  // ── 渲染：步骤 1 源码 ───────────────────────────────────────────────────

  function statHtml(label, value, cls = '') {
    return `<div class="stat ${cls}"><dt>${esc(label)}</dt><dd>${value}</dd></div>`;
  }

  function hashLine(label, hash, focusKey) {
    const h = String(hash == null ? '' : hash);
    if (!h) return '';
    return `<span class="hash-line"><span class="hash-label">${esc(label)}</span><code title="${esc(h)}">${esc(shortHash(h))}</code><button type="button" class="copy-btn" data-action="copy" data-copy="${esc(h)}" data-focus-key="${esc(focusKey)}" aria-label="复制${esc(label)}" title="复制完整哈希">${ICON_COPY}</button></span>`;
  }

  function renderSourceList(detail) {
    const box = $('source-list');
    if (!box) return;
    const srcs = sortDesc(detail.sourceRevisions);
    const count = $('source-count'); if (count) count.textContent = String(srcs.length);
    if (!srcs.length) {
      replaceHTML(box, '<div class="record-empty">还没有源码版本。上传归档或填写服务器路径后，这里会显示真实的 CMake 扫描结果。</div>');
      return;
    }
    const html = srcs.map((s) => {
      const st = SOURCE_STATUS[s.status] || { tone: 'neutral', label: s.status || '未知' };
      const name = s.displayName || s.filename || '未命名源码版本';
      const cls = s.status === 'failed' ? 'record is-failed' : 'record';
      const metaBits = [];
      if (s.filename && s.filename !== name) metaBits.push(`<span title="${esc(s.filename)}">${esc(s.filename)}</span>`);
      if (s.sizeBytes != null) metaBits.push(`<span>${esc(formatBytes(s.sizeBytes))}</span>`);
      metaBits.push(`<span title="${esc(formatFullTime(s.createdAt))}">${esc(formatShortTime(s.createdAt))}</span>`);
      let html = `<article class="${cls}" aria-label="源码版本 ${esc(name)}">
        <div class="record-top">
          <div class="record-title-wrap">
            <div class="record-title" title="${esc(name)}">${esc(name)}</div>
            <div class="record-sub">${metaBits.join('<span class="dot-sep">·</span>')}</div>
          </div>
          <div class="record-pills"><span class="pill pill-${st.tone}">${esc(st.label)}</span></div>
        </div>`;
      if (s.status === 'failed') {
        html += `<div class="record-error">${ICON_ALERT}<span>${esc(s.error || '源码扫描失败，服务端未返回具体原因。')}</span></div>
          <p class="record-hint">建议：确认 CMake preset 名称在该工程中存在、服务端已安装对应工具链与构建依赖，并检查归档是否包含完整的 CMakeLists.txt。</p>`;
      } else if (s.status === 'queued' || s.status === 'running') {
        html += '<p class="record-hint">后台正在执行 CMake configure 与源码扫描，进度与结果会自动刷新。</p>';
      }
      if (s.summary) {
        const sm = s.summary;
        const inc = sm.targetsIncluded != null ? fmtNum(sm.targetsIncluded) : '—';
        const tot = sm.targetsTotal != null ? `<small>/ ${fmtNum(sm.targetsTotal)} 总数</small>` : '';
        html += `<dl class="stat-grid" aria-label="源码扫描摘要">
          ${statHtml('纳入目标', `${inc}${tot}`)}
          ${statHtml('翻译单元', fmtNum(sm.translationUnits))}
          ${statHtml('头文件', fmtNum(sm.headers))}
          ${statHtml('生成文件', fmtNum(sm.generated))}
          ${statHtml('排除', fmtNum(sm.excluded))}
          ${statHtml('唯一源文件', fmtNum(sm.uniqueSourceFiles))}
        </dl>`;
      }
      if (s.preset || s.buildType || s.generator || s.cmakeVersion) {
        const items = [];
        if (s.preset) items.push(`<div><dt>preset</dt><dd><code>${esc(s.preset)}</code></dd></div>`);
        if (s.buildType) items.push(`<div><dt>构建类型</dt><dd>${esc(s.buildType)}</dd></div>`);
        if (s.generator) items.push(`<div><dt>生成器</dt><dd>${esc(s.generator)}</dd></div>`);
        if (s.cmakeVersion) items.push(`<div><dt>CMake 版本</dt><dd>${esc(s.cmakeVersion)}</dd></div>`);
        html += `<dl class="meta-grid">${items.join('')}</dl>`;
      }
      if (s.sha256) html += `<div class="record-sub">${hashLine('归档 SHA-256', s.sha256, `copy-src-${s.id}`)}</div>`;
      html += '</article>';
      return html;
    }).join('');
    replaceHTML(box, html);
  }

  // ── 渲染：步骤 2 需求快照 ───────────────────────────────────────────────

  function renderSnapshotList(detail) {
    const box = $('snapshot-list');
    if (!box) return;
    const snaps = sortDesc(detail.requirementSnapshots);
    const count = $('snapshot-count'); if (count) count.textContent = String(snaps.length);
    if (!snaps.length) {
      replaceHTML(box, '<div class="record-empty">还没有需求快照。四份 CSV 均可选（至少一份）：TOP/HLR/LLR 支持简化两列 ID,Content（兼容旧 DOORS 九列），links 保持 SourceID,TargetID,Relation；保存校验后这里会显示各角色计数与文件。省略角色计数为 0、不补造需求行；省略 LLR 仍可生成证据（LLR 覆盖/缺口按真实输入如实呈现），省略 links 不生成追溯边。</div>');
      return;
    }
    const html = snaps.map((snap) => {
      const st = SNAPSHOT_STATUS[snap.status] || { tone: 'neutral', label: snap.status || '未知' };
      const cls = `record ${snap.status === 'active' ? 'is-current' : ''} ${snap.status === 'failed' ? 'is-failed' : ''}`.trim();
      const c = snap.counts || {};
      const files = (Array.isArray(snap.files) ? snap.files.slice() : []).sort((a, b) => (ROLE_ORDER[a.role] ?? 9) - (ROLE_ORDER[b.role] ?? 9));
      const providedRoles = new Set(files.map((f) => f && f.role).filter((r) => ROLES.includes(r)));
      let html = `<article class="${cls}" aria-label="需求快照 ${esc(snap.label)}">
        <div class="record-top">
          <div class="record-title-wrap">
            <div class="record-title" title="${esc(snap.label)}">${esc(snap.label || '未命名快照')}</div>
            <div class="record-sub">
              ${snap.baseline ? `<span title="${esc(snap.baseline)}">基线：${esc(snap.baseline)}</span><span class="dot-sep">·</span>` : ''}
              <span title="${esc(formatFullTime(snap.createdAt))}">${esc(formatShortTime(snap.createdAt))}</span>
              <span class="dot-sep">·</span><code title="${esc(snap.id)}">${esc(shortId(snap.id))}</code>
            </div>
          </div>
          <div class="record-pills"><span class="pill pill-${st.tone}">${esc(st.label)}</span></div>
        </div>`;
      if (snap.status !== 'failed') {
        html += `<dl class="stat-grid" aria-label="需求快照计数">
          ${statHtml('顶层 TOP', fmtNum(c.top))}
          ${statHtml('高级 HLR', fmtNum(c.high))}
          ${statHtml('低级 LLR', fmtNum(c.low))}
          ${statHtml('追溯链接', fmtNum(c.links))}
        </dl>`;
      } else if (snap.error) {
        html += `<div class="record-error">${ICON_ALERT}<span>${esc(snap.error)}</span></div>`;
      }
      if (files.length) {
        html += `<div class="files-table" aria-label="快照文件">${files.map((f) => {
          const rl = ROLE_LABEL[f.role] || { short: f.role || '文件' };
          return `<div class="file-row">
            <span class="file-role">${esc(f.role || '—')}</span>
            <span class="file-name" title="${esc(f.filename || '')}">${esc(f.filename || '未命名文件')}</span>
            <span class="file-size">${esc(formatBytes(f.bytes != null ? f.bytes : f.sizeBytes))}</span>
            ${hashLine('SHA-256', f.sha256, `copy-snap-${snap.id}-${f.role || 'x'}`)}
          </div>`;
        }).join('')}</div>`;
      }
      if (snap.status !== 'failed' && providedRoles.size) {
        const omittedRoles = ROLES.filter((r) => !providedRoles.has(r));
        if (omittedRoles.length) {
          const notes = [`未提供：${omittedRoles.map((r) => ROLE_LABEL[r].full).join('、')}（计数为 0，不补造需求行）`];
          if (omittedRoles.includes('low')) notes.push('省略 LLR 仍可生成证据；LLR 覆盖/缺口等统计按真实输入如实呈现，0 条 LLR 不等于“无缺口”或验证通过');
          if (omittedRoles.includes('links')) notes.push('未提供追溯链接：不生成追溯边');
          html += `<p class="record-hint" data-omitted-roles="${esc(omittedRoles.join(' '))}">${esc(notes.join('；'))}。</p>`;
        }
      }
      if (snap.status === 'staged') {
        const busy = state.submitting.snapshotActivate === snap.id;
        html += `<div class="record-actions">
          <button type="button" class="btn btn-secondary" data-action="activate-snapshot" data-snapshot-id="${esc(snap.id)}" data-focus-key="activate-snapshot-${esc(snap.id)}" ${state.submitting.snapshotActivate ? 'disabled' : ''} title="仅把该快照设为需求基线；不会自动改变已生效的证据模型。">${busy ? '正在激活…' : '激活快照'}</button>
          <span class="record-hint">可选：把这份快照标记为当前需求基线。生成证据时仍以步骤 3 所选的快照为准。</span>
        </div>`;
      } else if (snap.status === 'superseded') {
        html += '<p class="record-hint">该快照已被更新的基线取代，但仍保留用于历史证据版本。</p>';
      }
      html += '</article>';
      return html;
    }).join('');
    replaceHTML(box, html);
  }

  // ── 渲染：步骤 3 证据 ───────────────────────────────────────────────────

  function renderSelects(detail) {
    const readySources = sortDesc((detail.sourceRevisions || []).filter((s) => s.status === 'ready'));
    const validSnaps = sortDesc((detail.requirementSnapshots || []).filter((s) => s.status === 'staged' || s.status === 'active'));
    const sourceOptions = readySources.map((s) => ({
      value: s.id,
      label: `${s.displayName || s.filename || s.id} · preset ${s.preset || 'auto'} · ${formatShortTime(s.createdAt)}`,
    }));
    const snapOptions = validSnaps.map((s) => {
      const c = s.counts || {};
      return { value: s.id, label: `${s.label || s.id}${s.baseline ? `（${s.baseline}）` : ''} · TOP ${c.top ?? '—'} / HLR ${c.high ?? '—'} / LLR ${c.low ?? '—'} / 链接 ${c.links ?? '—'}` };
    });
    applySelect('evidence-source', sourceOptions, state.selection.sourceId, 'source', '暂无就绪的源码版本，请先完成步骤 1');
    applySelect('evidence-snapshot', snapOptions, state.selection.snapshotId, 'snapshot', '暂无可用需求快照，请先完成步骤 2');
  }

  function applySelect(id, options, value, sigKey, emptyLabel) {
    const select = $(id);
    if (!select) return;
    const sig = JSON.stringify(options);
    if (state.selectionSig[sigKey] !== sig) {
      state.selectionSig[sigKey] = sig;
      select.innerHTML = options.length
        ? options.map((o) => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join('')
        : `<option value="" disabled>${esc(emptyLabel)}</option>`;
    }
    select.disabled = !options.length;
    if (value && options.some((o) => o.value === value)) select.value = value;
    else select.value = '';
  }

  // ── 审阅与交付：只读、可选的基线对比审阅质量包 ZIP ─────────────────────

  function reviewPackageUrl(pid, eid, baselineId) {
    const base = `/api/projects/${encodeURIComponent(pid)}/evidence-revisions/${encodeURIComponent(eid)}/review-package`;
    return baselineId ? `${base}?compareTo=${encodeURIComponent(baselineId)}` : base;
  }

  function reviewDeliveryHtml(detail, e, readyEvs) {
    const st = EVIDENCE_STATUS[e.status] || { label: e.status || '未知' };
    if (e.status !== 'ready') {
      return `<div class="delivery-box is-disabled" data-delivery-box data-evidence-id="${esc(e.id)}" aria-label="审阅与交付">
        <div class="delivery-head"><span class="delivery-title">审阅与交付</span><span class="pill pill-neutral">仅就绪版本可用</span></div>
        <p class="delivery-hint">当前证据版本状态为「${esc(st.label)}」，仅就绪（ready）证据可生成只读审阅质量包。</p>
        <button type="button" class="btn btn-secondary" disabled aria-disabled="true" data-review-package-disabled data-evidence-id="${esc(e.id)}" title="仅状态为 ready 的证据版本可下载审阅质量包">下载审阅质量包 ZIP</button>
      </div>`;
    }
    const pid = detail.project.id;
    const activeId = detail.active ? detail.active.evidenceRevisionId : null;
    const others = (readyEvs || []).filter((x) => x.id !== e.id);
    let baseline = state.reviewBase[e.id] || '';
    if (!others.some((x) => x.id === baseline)) baseline = '';
    state.reviewBase[e.id] = baseline || null;
    const url = reviewPackageUrl(pid, e.id, baseline);
    const selectId = `review-baseline-${safeFilename(e.id)}`;
    let compareControl = '';
    if (others.length) {
      const options = others.map((o) => `<option value="${esc(o.id)}"${o.id === baseline ? ' selected' : ''}>${esc(diffVersionLabel(o, activeId))}</option>`).join('');
      compareControl = `<div class="delivery-controls">
          <label class="delivery-field" for="${esc(selectId)}"><span>对比基线版本（可选）</span>
            <select id="${esc(selectId)}" data-review-baseline="${esc(e.id)}">
              <option value="">不对比（仅当前版本）</option>
              ${options}
            </select>
          </label>
        </div>`;
    }
    const compareHint = !others.length
      ? '目前只有一个就绪版本，仅可下载当前版本；出现第二个就绪版本后可选对比基线（不选则不含 baseline-diff.json）。'
      : (baseline
        ? `已选择对比基线：包内附加 baseline-diff.json（旧 ${shortId(baseline, 22)} → 新 ${shortId(e.id, 22)}），含需求旧/新正文，不含源代码正文。`
        : '未选择对比基线：包内只含当前证据版本，不含 baseline-diff.json。');
    return `<div class="delivery-box" data-delivery-box data-evidence-id="${esc(e.id)}" aria-label="审阅与交付">
      <div class="delivery-head"><span class="delivery-title">审阅与交付</span><span class="pill pill-neutral">只读 · 可校验 ZIP</span></div>
      <p class="delivery-hint delivery-notice">只读分析证据包；默认移除源代码正文（<code>codeContents</code>）；非认证、未签批、非电子签名、不写回。含脱敏模型、追踪矩阵 CSV、自包含离线摘要 HTML 与 <code>SHA256SUMS.txt</code>；可选附加版本差异 baseline-diff.json（含需求旧/新正文）。</p>
      ${compareControl}
      <div class="delivery-actions">
        <a class="btn btn-primary delivery-download" data-review-package data-evidence-id="${esc(e.id)}" href="${esc(url)}" download title="下载只读审阅质量包 ZIP；按需由服务端确定性生成，不修改生效版本、审计或原始证据">下载审阅质量包 ZIP</a>
        <span class="delivery-hint" data-review-compare-hint>${compareHint}</span>
      </div>
    </div>`;
  }

  function updateReviewPackageLink(eid, baseline) {
    const detail = state.detail;
    if (!detail || !detail.project) return;
    const pid = detail.project.id;
    const link = Array.from(document.querySelectorAll('a[data-review-package]')).find((a) => a.getAttribute('data-evidence-id') === eid);
    if (link) link.setAttribute('href', reviewPackageUrl(pid, eid, baseline));
    const hint = link && link.closest('[data-delivery-box]') ? link.closest('[data-delivery-box]').querySelector('[data-review-compare-hint]') : null;
    if (hint) {
      hint.textContent = baseline
        ? `已选择对比基线：包内附加 baseline-diff.json（旧 ${shortId(baseline, 22)} → 新 ${shortId(eid, 22)}），含需求旧/新正文，不含源代码正文。`
        : '未选择对比基线：包内只含当前证据版本，不含 baseline-diff.json。';
    }
  }

  function renderEvidenceList(detail) {
    const box = $('evidence-list');
    if (!box) return;
    const evs = sortDesc(detail.evidenceRevisions);
    const count = $('evidence-count'); if (count) count.textContent = String(evs.length);
    if (!evs.length) {
      replaceHTML(box, '<div class="record-empty">还没有证据模型版本。选择就绪的源码版本与需求快照后，点击「生成追溯模型」。</div>');
      return;
    }
    const srcById = new Map((detail.sourceRevisions || []).map((s) => [s.id, s]));
    const snapById = new Map((detail.requirementSnapshots || []).map((s) => [s.id, s]));
    const activeId = detail.active ? detail.active.evidenceRevisionId : null;
    const readyEvs = evs.filter((x) => x.status === 'ready');
    let html = evs.map((e) => {
      const isActive = !!e.isActive || activeId === e.id;
      const st = EVIDENCE_STATUS[e.status] || { tone: 'neutral', label: e.status || '未知' };
      const cls = `record ${isActive ? 'is-current' : ''} ${e.status === 'failed' ? 'is-failed' : ''}`.trim();
      const src = srcById.get(e.sourceRevisionId);
      const snap = snapById.get(e.requirementSnapshotId);
      const srcLabel = src ? (src.displayName || src.filename || src.id) : (e.sourceRevisionId || '—');
      const snapLabel = snap ? (snap.label || snap.id) : (e.requirementSnapshotId || '—');
      const busy = state.submitting.activate === e.id;
      const anyActivating = !!state.submitting.activate;
      let html = `<article class="${cls}" aria-label="证据模型版本 ${esc(e.id)}">
        <div class="record-top">
          <div class="record-title-wrap">
            <div class="record-title">证据模型 <span class="mono" title="${esc(e.id)}">${esc(shortId(e.id, 20))}</span></div>
            <div class="record-sub">
              <span title="${esc(formatFullTime(e.createdAt))}">${esc(formatShortTime(e.createdAt))}</span>
              <span class="dot-sep">·</span><span title="${esc(e.sourceRevisionId || '')}">源码：${esc(srcLabel)}</span>
              <span class="dot-sep">·</span><span title="${esc(e.requirementSnapshotId || '')}">快照：${esc(snapLabel)}</span>
            </div>
          </div>
          <div class="record-pills">
            <span class="pill pill-${st.tone}">${esc(st.label)}</span>
            ${isActive ? '<span class="pill pill-success">当前生效</span>' : ''}
          </div>
        </div>`;
      if (e.status === 'failed') {
        html += `<div class="record-error">${ICON_ALERT}<span>${esc(e.error || '证据模型构建失败，服务端未返回具体原因。')}</span></div>
          <p class="record-hint">建议：确认所选的源码版本与需求快照仍然可用，修正后重新点击「生成追溯模型」。</p>`;
      } else if (e.status === 'queued' || e.status === 'building') {
        html += '<p class="record-hint">后台正在构建追溯模型，完成后会自动刷新并显示覆盖率与分层统计。</p>';
      } else if (e.status === 'ready' && e.summary) {
        const s = e.summary;
        const pctRaw = Number(s.coveragePct);
        const pct = isFinite(pctRaw) ? Math.max(0, Math.min(100, pctRaw)) : 0;
        const pctText = `${pct.toFixed(1)}%`;
        const lv = s.levels || {};
        const gapsNum = Number(s.gaps);
        const orphanNum = Number(s.orphanReferences);
        const issuesNum = Number(s.issues);
        const noLlr = !(Number(s.requirements) > 0);
        html += `<div class="coverage" aria-label="覆盖率">
          <div class="coverage-head"><span class="coverage-label">需求覆盖率</span><span class="coverage-value">${esc(pctText)}<small>已覆盖 ${fmtNum(s.covered)} / ${fmtNum(s.requirements)} 条需求</small></span></div>
          <div class="coverage-bar" role="img" aria-label="需求覆盖率 ${esc(pctText)}"><span class="coverage-fill ${pct < 100 ? 'is-partial' : ''}" style="width:${pct}%"></span></div>
          <div class="coverage-note"><span>缺口 ${fmtNum(s.gaps)} 条</span><span>标注总数 ${fmtNum(s.totalAnnotations)}</span><span>问题 ${fmtNum(s.issues)} 项</span></div>
        </div>
        <dl class="stat-grid" aria-label="证据模型统计">
          ${statHtml('需求总数 requirements', fmtNum(s.requirements))}
          ${statHtml('已覆盖 covered', fmtNum(s.covered), gapsNum === 0 && Number(s.requirements) > 0 ? 'is-good' : '')}
          ${statHtml('缺口 gaps', fmtNum(s.gaps), gapsNum > 0 ? 'is-warn' : (noLlr ? '' : 'is-good'))}
          ${statHtml('有效位置 validLocations', fmtNum(s.validLocations))}
          ${statHtml('孤立引用 orphanReferences', fmtNum(s.orphanReferences), orphanNum > 0 ? 'is-warn' : '')}
          ${statHtml('标注总数 totalAnnotations', fmtNum(s.totalAnnotations))}
          ${statHtml('问题 issues', fmtNum(s.issues), issuesNum > 0 ? 'is-bad' : 'is-good')}
        </dl>
        ${noLlr ? '<p class="record-hint" data-no-llr-note>LLR 为 0 条（未提供或为空）：需求覆盖率与缺口仅按真实输入计为 0/0，不表示“无缺口”或验证通过；证据模型仍可生成与激活。</p>' : ''}
        ${renderLevels(lv)}`;
      }
      if (e.status === 'ready') {
        html += `<div class="record-actions">
          ${isActive
            ? '<span class="pill pill-success">当前生效</span>'
            : `<button type="button" class="btn btn-primary" data-action="activate-evidence" data-evidence-id="${esc(e.id)}" data-focus-key="activate-${esc(e.id)}" ${anyActivating ? 'disabled' : ''}>${busy ? '正在激活…' : '设为当前生效版本'}</button>`}
          <a class="btn btn-secondary" href="/api/projects/${encodeURIComponent(detail.project.id)}/evidence-revisions/${encodeURIComponent(e.id)}/model" download="trace-model-${esc(safeFilename(e.id))}.json">下载模型</a>
          ${isActive ? '' : '<span class="record-hint">激活后顶部会出现「打开旗舰追溯平台」入口。</span>'}
        </div>`;
      }
      html += reviewDeliveryHtml(detail, e, readyEvs);
      html += '</article>';
      return html;
    }).join('');
    html += diffWorkbenchHtml(detail, evs);
    html += coverageWorkbenchHtml(detail, evs);
    replaceHTML(box, html);
    syncCoverageLoad(readyEvs, activeId);
  }

  // ── 渲染：只读版本差异（机器候选未确认） ───────────────────────────────

  const DIFF_FIELD_LABEL = { title: '标题 title', text: '正文 text', status: '状态 status', level: '层级 level' };

  function diffTextValue(v) {
    if (v === null) return 'null';
    if (typeof v === 'string') return v === '' ? '（空字符串）' : v;
    try { return JSON.stringify(v); } catch (e) { return String(v); }
  }

  function diffStatHtml(label, value, cls = '') {
    return `<div class="diff-stat ${cls}"><dt>${esc(label)}</dt><dd>${fmtNum(value == null ? 0 : value)}</dd></div>`;
  }

  function diffVersionLabel(e, activeId) {
    const bits = [shortId(e.id, 20)];
    if (e.requirementLabel) bits.push(e.requirementLabel);
    bits.push(formatShortTime(e.createdAt));
    if ((e.isActive || e.id === activeId)) bits.push('当前生效');
    return bits.join(' · ');
  }

  function diffWorkbenchHtml(detail, evs) {
    const ready = evs.filter((e) => e.status === 'ready');
    const activeId = detail.active ? detail.active.evidenceRevisionId : null;
    const diff = state.diff;
    const ids = new Set(ready.map((e) => e.id));
    let from = diff.fromId && ids.has(diff.fromId) ? diff.fromId : '';
    let to = diff.toId && ids.has(diff.toId) ? diff.toId : '';
    if (!from) {
      const activeReady = ready.find((e) => e.isActive || e.id === activeId);
      from = activeReady ? activeReady.id : (ready.length >= 2 ? ready[ready.length - 1].id : '');
    }
    if (!to) {
      const other = ready.find((e) => e.id !== from);
      to = other ? other.id : from;
    }
    diff.fromId = from || null;
    diff.toId = to || null;

    let html = `<section class="diff-workbench" id="diff-workbench" aria-labelledby="diff-title">
      <header class="diff-head">
        <div>
          <h4 class="diff-title" id="diff-title">版本差异 · 基线对比</h4>
          <p class="diff-sub">只读对比两个已就绪的证据版本，不改变当前生效版本。机器候选未确认，仅作复核提示，不是 invalid，不写回来源。</p>
        </div>
        <span class="pill pill-neutral">只读</span>
      </header>`;
    if (ready.length < 2) {
      html += `<p class="diff-idle" data-diff-hint="need-two">需要两个已就绪（ready）的证据版本才能比较版本差异（当前 ${ready.length} 个）。完成第二次构建并等待就绪后，可在这里选择旧版本与新版本。</p></section>`;
      return html;
    }
    const optionsFor = (selectedId) => ready.map((e) => `<option value="${esc(e.id)}"${e.id === selectedId ? ' selected' : ''}>${esc(diffVersionLabel(e, activeId))}</option>`).join('');
    html += `<div class="diff-controls">
        <label class="diff-field" for="diff-from"><span>旧版本（from）</span><select id="diff-from"${diff.loading ? ' disabled' : ''}>${optionsFor(from)}</select></label>
        <span class="diff-arrow" aria-hidden="true">→</span>
        <label class="diff-field" for="diff-to"><span>新版本（to）</span><select id="diff-to"${diff.loading ? ' disabled' : ''}>${optionsFor(to)}</select></label>
        <button type="button" class="btn btn-secondary" id="btn-compare-diff" data-action="compare-diff" data-focus-key="compare-diff"${diff.loading ? ' disabled' : ''}>${diff.loading ? '正在比较…' : '比较版本差异'}</button>
      </div>`;
    if (diff.error) {
      const code = diff.error.code ? `（<code>${esc(diff.error.code)}</code>${diff.error.status ? ` · HTTP ${esc(diff.error.status)}` : ''}）` : '';
      html += `<div class="diff-error" role="alert"><strong>版本差异读取失败</strong>${code}：${esc(errorText(diff.error))}</div>`;
    } else if (diff.loading) {
      html += '<p class="diff-idle" role="status">正在读取只读差异…</p>';
    } else if (diff.result && diff.loaded && diff.loaded.from === from && diff.loaded.to === to) {
      html += renderDiffResult(diff.result, from, to);
    } else {
      html += '<p class="diff-idle">选择两个版本后点击「比较版本差异」。默认旧版本为当前生效版本，新版本为另一就绪版本；同一版本对比会得到零差异。</p>';
    }
    html += '</section>';
    return html;
  }

  function renderDiffSuspect(item) {
    const triggers = Array.isArray(item.triggers) ? item.triggers : [];
    let target;
    if (item.relationKind === 'hierarchy-link') {
      target = `${item.upstreamId || '?'} --${item.relation || '?'}--> ${item.downstreamId || '?'}`;
    } else if (item.relationKind === 'code-location') {
      const ref = item.codeLocationRef || {};
      target = `${item.requirementId || ref.requirementId || '?'} → ${ref.file || '?'} · ${ref.symbol || '?'}（${ref.tag || '?'}）`;
    } else {
      target = item.relationKey || '未命名关系';
    }
    const triggerHtml = triggers.map((t) => `<li>${esc(t.side || '—')} · <code>${esc(t.changedArtifactId || '—')}</code> · 实质变更字段：${esc((t.changedFields || []).map((f) => DIFF_FIELD_LABEL[f] || f).join('、') || '—')}</li>`).join('');
    return `<details class="diff-change diff-suspect">
        <summary><span class="pill pill-warning">未确认 · 机器候选</span> <code>${esc(target)}</code><span class="diff-suspect-rule">${esc(item.ruleId || '')}</span></summary>
        <div class="diff-suspect-body">
          <p>状态 <code>${esc(item.status || 'unconfirmed')}</code> · 规则 <code>${esc(item.ruleId || '—')}</code> · 候选序号 ${esc(item.id || '—')}</p>
          ${triggerHtml ? `<ul class="diff-triggers">${triggerHtml}</ul>` : ''}
        </div>
      </details>`;
  }

  function renderDiffResult(res, from, to) {
    const s = res.summary || {};
    const candidates = res.suspectCandidates || {};
    const items = Array.isArray(candidates.items) ? candidates.items : [];
    const req = res.requirements || {};
    const changed = Array.isArray(req.changed) ? req.changed : [];
    const added = Array.isArray(req.added) ? req.added : [];
    const removed = Array.isArray(req.removed) ? req.removed : [];
    const links = res.links || {};
    const addedLinks = Array.isArray(links.added) ? links.added : [];
    const removedLinks = Array.isArray(links.removed) ? links.removed : [];
    const changedLinks = Array.isArray(links.changed) ? links.changed : [];
    const locs = res.codeLocations || {};
    const addedLocs = Array.isArray(locs.added) ? locs.added : [];
    const removedLocs = Array.isArray(locs.removed) ? locs.removed : [];
    const changedLocs = Array.isArray(locs.changed) ? locs.changed : [];

    let html = `<div class="diff-result" data-diff-result="true">
      <p class="diff-pair">旧 <code>${esc(shortId(from, 22))}</code> → 新 <code>${esc(shortId(to, 22))}</code> · schema <code>${esc(res.schemaVersion || '—')}</code>${res.comparable === false ? ' · <strong>不可比较</strong>' : ''}</p>
      <dl class="diff-grid" aria-label="差异摘要">
        ${diffStatHtml('新增需求', s.requirementsAdded)}
        ${diffStatHtml('删除需求', s.requirementsRemoved)}
        ${diffStatHtml('修改需求', s.requirementsChanged)}
        ${diffStatHtml('新增链接', s.linksAdded)}
        ${diffStatHtml('删除链接', s.linksRemoved)}
        ${diffStatHtml('修改链接', s.linksChanged)}
        ${diffStatHtml('代码位置新增', s.codeLocationsAdded)}
        ${diffStatHtml('代码位置删除', s.codeLocationsRemoved)}
        ${diffStatHtml('代码位置修改', s.codeLocationsChanged)}
        ${diffStatHtml('总变化 totalChanges', s.totalChanges)}
        ${diffStatHtml('疑似候选（未确认）', s.suspectCandidateCount, 'is-suspect')}
      </dl>
      <p class="diff-note">总变化 ${fmtNum(s.totalChanges || 0)} 条；疑似候选 ${fmtNum(s.suspectCandidateCount || 0)} 条是机器候选未确认的只读复核提示，<strong>不计入总变化</strong>。</p>`;
    if (Number(s.totalChanges || 0) === 0 && !items.length) {
      html += '<p class="diff-empty">两版本之间未发现需求、链接或代码锚点的字段变化。</p>';
    }
    if (changed.length) {
      html += `<section class="diff-section" aria-label="修改的需求"><h5>修改的需求（${fmtNum(changed.length)}）</h5>`;
      for (const item of changed.slice(0, 50)) {
        const fields = Array.isArray(item.changedFields) ? item.changedFields : [];
        const changes = item.changes && typeof item.changes === 'object' ? item.changes : {};
        const rows = fields.map((f) => {
          const c = changes[f] && typeof changes[f] === 'object' ? changes[f] : {};
          return `<div class="diff-value-row">
              <span class="diff-value-label">${esc(DIFF_FIELD_LABEL[f] || f)}</span>
              <div class="diff-pair-values">
                <div class="diff-value diff-old"><span>旧值 old</span><pre>${esc(diffTextValue(c.old))}</pre></div>
                <div class="diff-value diff-new"><span>新值 new</span><pre>${esc(diffTextValue(c.new))}</pre></div>
              </div>
            </div>`;
        }).join('');
        html += `<details class="diff-change">
            <summary><code>${esc(item.id || '—')}</code> ${esc(item.title || '')}<span class="diff-field-tags">${fields.map((f) => `<span class="diff-field-tag">${esc(DIFF_FIELD_LABEL[f] || f)}</span>`).join('')}</span></summary>
            <div class="diff-value-grid">${rows}</div>
          </details>`;
      }
      if (changed.length > 50) html += `<p class="diff-more">仅显示前 50 条，共 ${fmtNum(changed.length)} 条修改；完整结果请调用差异 API JSON。</p>`;
      html += '</section>';
    }
    if (added.length || removed.length) {
      const listItems = (arr) => arr.slice(0, 30).map((x) => `<li><code>${esc(x.id || '—')}</code> ${esc(x.title || '')}</li>`).join('');
      html += `<details class="diff-raw"><summary>新增 / 删除需求明细（新增 ${fmtNum(added.length)} · 删除 ${fmtNum(removed.length)}）</summary><ul>${added.length ? `<li><strong>新增：</strong></li>${listItems(added)}` : ''}${removed.length ? `<li><strong>删除：</strong></li>${listItems(removed)}` : ''}</ul></details>`;
    }
    if (addedLinks.length || removedLinks.length || changedLinks.length || addedLocs.length || removedLocs.length || changedLocs.length) {
      const linkLine = (x) => `<li><code>${esc(x.upstreamId || x.requirementId || '—')} → ${esc(x.downstreamId || x.file || '—')}</code> ${esc(x.relation || x.relationKind || '')} <code>${esc(x.status || '')}</code></li>`;
      html += `<details class="diff-raw"><summary>链接与代码位置变更明细（链接 +${fmtNum(addedLinks.length)} / −${fmtNum(removedLinks.length)} / ~${fmtNum(changedLinks.length)} · 代码位置 +${fmtNum(addedLocs.length)} / −${fmtNum(removedLocs.length)} / ~${fmtNum(changedLocs.length)}）</summary><ul>${[...addedLinks, ...removedLinks, ...changedLinks, ...addedLocs, ...removedLocs, ...changedLocs].slice(0, 40).map(linkLine).join('')}</ul></details>`;
    }
    if (items.length) {
      html += `<section class="diff-section diff-suspects" aria-label="疑似候选（未确认）">
          <h5>疑似受影响关系 · 机器候选（${fmtNum(items.length)} 条，未确认）</h5>
          <p class="diff-disclaimer">机器候选未确认（<code>unconfirmed</code>）：仅基于两版显式关系与实质字段变更的只读复核提示，<strong>不是 invalid</strong>、不是缺陷或完整影响结论，不写回来源，不改变当前生效版本；是否受影响需人工复核。</p>
          ${items.slice(0, 50).map(renderDiffSuspect).join('')}
          ${items.length > 50 ? `<p class="diff-more">仅显示前 50 条，共 ${fmtNum(items.length)} 条候选。</p>` : ''}
        </section>`;
    }
    html += '</div>';
    return html;
  }

  async function compareDiff() {
    const detail = state.detail;
    if (!detail || !detail.project) return;
    const pid = detail.project.id;
    const fromSel = $('diff-from');
    const toSel = $('diff-to');
    const from = (fromSel && fromSel.value) || state.diff.fromId;
    const to = (toSel && toSel.value) || state.diff.toId;
    if (!from || !to) return;
    state.diff.fromId = from;
    state.diff.toId = to;
    state.diff.loading = true;
    state.diff.error = null;
    state.diff.result = null;
    state.diff.loaded = null;
    renderEvidenceList(detail);
    try {
      const res = await api(`/api/projects/${encodeURIComponent(pid)}/evidence-revisions/${encodeURIComponent(from)}/diff/${encodeURIComponent(to)}`);
      if (!state.detail || state.detail.project.id !== pid) return;
      state.diff.result = res;
      state.diff.loaded = { from, to };
    } catch (err) {
      if (!state.detail || state.detail.project.id !== pid) return;
      state.diff.error = err;
    } finally {
      state.diff.loading = false;
      if (state.detail && state.detail.project.id === pid) renderEvidenceList(state.detail);
    }
  }

  // ── 渲染：覆盖与缺口多口径只读工作台（R4） ─────────────────────────────

  const COVERAGE_VIEWS = [
    ['all', '全部'],
    ['annotated', '已标注'],
    ['gaps', '声明缺口'],
    ['orphan-references', '孤立引用'],
    ['traceability-gaps', '层间缺口'],
  ];
  const COVERAGE_LEVELS = [['', '全部层级'], ['LLR', 'LLR 低级'], ['HLR', 'HLR 高级'], ['TOP', 'TOP 顶层']];
  const COVERAGE_DISCLAIMER = '标注覆盖≠验证通过；只读分析，不是适航批准';

  function coverageKey(cov) {
    return JSON.stringify([cov.evidenceId, cov.view, cov.query, cov.level, cov.limit, cov.offset]);
  }

  function syncCoverageLoad(readyEvs, activeId) {
    const cov = state.coverage;
    const activeReady = readyEvs.find((e) => e.isActive || e.id === activeId);
    let wanted = cov.evidenceId && readyEvs.some((e) => e.id === cov.evidenceId) ? cov.evidenceId : null;
    if (!wanted) wanted = activeReady ? activeReady.id : (readyEvs.length ? readyEvs[0].id : null);
    if (wanted !== cov.evidenceId) {
      cov.evidenceId = wanted;
      cov.offset = 0;
      cov.data = null;
      cov.error = null;
      cov.loaded = null;
      cov.seq += 1;
    }
    if (!cov.evidenceId || cov.loading || cov.error || cov.loaded === coverageKey(cov)) return;
    // Deferred so rendering stays side-effect free and renders triggered by polling do not duplicate requests.
    setTimeout(() => { loadCoverage(); }, 0);
  }

  async function loadCoverage() {
    const detail = state.detail;
    const cov = state.coverage;
    if (!detail || !detail.project || !cov.evidenceId) return;
    const pid = detail.project.id;
    const key = coverageKey(cov);
    const seq = ++cov.seq;
    cov.loading = true;
    cov.error = null;
    if (cov.loaded !== key) cov.data = null;
    renderEvidenceList(detail);
    const params = new URLSearchParams();
    params.set('view', cov.view);
    if (cov.query) params.set('q', cov.query);
    if (cov.level) params.set('level', cov.level);
    params.set('limit', String(cov.limit));
    params.set('offset', String(cov.offset));
    try {
      const res = await api(`/api/projects/${encodeURIComponent(pid)}/evidence-revisions/${encodeURIComponent(cov.evidenceId)}/coverage?${params.toString()}`);
      if (state.coverage !== cov || seq !== cov.seq || !state.detail || state.detail.project.id !== pid || key !== coverageKey(cov)) return;
      cov.data = res;
      cov.loaded = key;
    } catch (err) {
      if (state.coverage !== cov || seq !== cov.seq || !state.detail || state.detail.project.id !== pid || key !== coverageKey(cov)) return;
      cov.error = err;
      cov.data = null;
      cov.loaded = null;
    } finally {
      if (state.coverage === cov && seq === cov.seq && state.detail && state.detail.project.id === pid) {
        cov.loading = false;
        renderEvidenceList(state.detail);
      }
    }
  }

  function coverageSet(patch) {
    const cov = state.coverage;
    const next = Object.assign({}, cov, patch);
    if (patch.view !== undefined || patch.query !== undefined || patch.level !== undefined || patch.evidenceId !== undefined) next.offset = 0;
    if (patch.offset !== undefined) next.offset = Math.max(0, patch.offset);
    next.data = null;
    next.error = null;
    next.loaded = null;
    next.loading = false;
    state.coverage = next;
    loadCoverage();
  }

  function coverageApplySearch() {
    const input = $('coverage-q');
    const levelSel = $('coverage-level');
    const q = (input ? input.value : state.coverage.query).trim();
    const level = levelSel ? (levelSel.value || '') : state.coverage.level;
    coverageSet({ query: q, level });
  }

  function coverageGoPage(delta) {
    const cov = state.coverage;
    const page = cov.data && cov.data.page ? cov.data.page : null;
    if (!page) return;
    if (delta > 0 && !page.hasMore) return;
    const nextOffset = Math.max(0, Number(cov.offset || 0) + delta * Number(cov.limit || COVERAGE_PAGE_SIZE));
    if (nextOffset === cov.offset) return;
    coverageSet({ offset: nextOffset });
  }

  function coverageStatHtml(kind, label, value, sub, extraClass = '') {
    return `<div class="cov-stat ${extraClass}" data-coverage-stat="${esc(kind)}">
        <dt>${esc(label)}</dt>
        <dd class="cov-stat-value">${esc(value)}</dd>
        <dd class="cov-stat-sub">${esc(sub)}</dd>
      </div>`;
  }

  function coverageAnchorsHtml(row) {
    const anchors = Array.isArray(row.anchors) ? row.anchors : [];
    if (!anchors.length) return '<span class="cov-muted">—</span>';
    const items = anchors.map((a) => `<li><code>${esc(a.file || '?')}</code>${a.line != null ? `:${esc(a.line)}` : ''} · <span>${esc(a.symbol || '?')}</span> <span class="cov-muted">${esc(a.evidence || '')}</span></li>`).join('');
    return `<details class="cov-anchor"><summary><b>${fmtNum(row.codeAnchorCount)}</b> 个有效锚点</summary><ul>${items}</ul></details>`;
  }

  function coverageBadgesHtml(row) {
    const badges = [];
    if (row.annotated) badges.push('<span class="pill pill-success">已标注</span>');
    else if (row.hasGap) badges.push('<span class="pill pill-warning">声明缺口</span>');
    else badges.push('<span class="pill pill-neutral">非 LLR · 不适用</span>');
    if (row.hierarchy && row.hierarchy.hasTraceabilityGap) {
      const kinds = (row.hierarchy.gapKinds || []).map((k) => k === 'missing-upstream' ? '缺上游' : k === 'missing-downstream' ? '缺下游' : k).join('、');
      badges.push(`<span class="pill pill-warning">层间缺口${kinds ? ` · ${esc(kinds)}` : ''}</span>`);
    }
    return badges.join(' ');
  }

  function coverageHierarchyHtml(row) {
    if (!row.hierarchy) return '<span class="cov-muted">未提供层间数据</span>';
    const up = Array.isArray(row.hierarchy.upstream) ? row.hierarchy.upstream : [];
    const down = Array.isArray(row.hierarchy.downstream) ? row.hierarchy.downstream : [];
    return `<span title="上游：${esc(up.join('、') || '无')}；下游：${esc(down.join('、') || '无')}">上游 ${fmtNum(up.length)} · 下游 ${fmtNum(down.length)}</span>`;
  }

  function coverageRowsHtml(data, view) {
    const rows = Array.isArray(data.rows) ? data.rows : [];
    if (!rows.length) {
      const msg = data.filters && data.filters.query
        ? '没有匹配当前搜索与筛选条件的需求行。可调整搜索词、层级或切换视图。'
        : '当前视图下没有需求行。';
      return `<p class="cov-empty" role="status">${esc(msg)}</p>`;
    }
    const body = rows.map((row) => `<tr data-coverage-row="${esc(row.id)}">
        <td><code>${esc(row.id)}</code></td>
        <td><span class="role-chip">${esc(row.level)}</span></td>
        <td class="cov-title-cell"><strong>${esc(row.title || '（无标题）')}</strong><div class="cov-meta">${row.status ? `状态：${esc(row.status)}` : '状态：未提供'}${row.module ? ` · 模块：${esc(row.module)}` : ''}</div></td>
        <td>${coverageBadgesHtml(row)}${row.gapReason ? `<div class="cov-meta">${esc(row.gapReason)}</div>` : ''}</td>
        <td>${coverageAnchorsHtml(row)}</td>
        <td>${coverageHierarchyHtml(row)}</td>
      </tr>`).join('');
    return `<div class="cov-table-wrap" tabindex="0" aria-label="覆盖与缺口需求明细">
        <table class="cov-table">
          <thead><tr><th scope="col">需求 ID</th><th scope="col">层级</th><th scope="col">需求标题 / 来源状态</th><th scope="col">标注口径</th><th scope="col">代码锚点（可下钻）</th><th scope="col">层间关系</th></tr></thead>
          <tbody>${body}</tbody>
        </table>
      </div>`;
  }

  function coverageOrphansHtml(data) {
    const groups = Array.isArray(data.orphanReferences) ? data.orphanReferences : [];
    if (!groups.length) {
      const q = data.filters && data.filters.query;
      return `<p class="cov-empty" role="status">${esc(q ? '没有匹配当前搜索的孤立引用。' : '该证据模型没有孤立引用（源码标注均指向已定义需求，或未发现未定义 ID）。')}</p>`;
    }
    return `<ul class="cov-ref-list">${groups.map((g) => {
      const refs = Array.isArray(g.references) ? g.references : [];
      return `<li class="cov-ref-item" data-coverage-orphan="${esc(g.id)}">
          <div class="cov-ref-head"><code class="cov-orphan-id">${esc(g.id)}</code> <span class="pill pill-warning">孤立引用 · ${fmtNum(g.referenceCount)} 处</span><span class="cov-meta">不是需求行；不计入覆盖、缺口或总需求数</span></div>
          <ul class="cov-anchor">${refs.map((r) => `<li><code>${esc(r.file || '?')}${r.line != null ? `:${esc(r.line)}` : ''}</code> · <span>${esc(r.symbol || '?')}</span> <span class="cov-muted">${esc(r.evidence || '')}</span></li>`).join('')}</ul>
        </li>`;
    }).join('')}</ul>`;
  }

  function coverageTraceGapsHtml(data) {
    const gaps = Array.isArray(data.traceabilityGaps) ? data.traceabilityGaps : [];
    const h = data.summary && data.summary.hierarchy ? data.summary.hierarchy : {};
    if (h.available === false) {
      return '<p class="cov-empty" role="status">未提供层间数据（当前模型为 base-only、缺失或空 overlay）。这不是零缺口，不改变 LLR 标注覆盖。</p>';
    }
    if (!gaps.length) {
      const q = data.filters && data.filters.query;
      return `<p class="cov-empty" role="status">${esc(q ? '没有匹配当前搜索/层级条件的层间缺口。' : '当前层间数据中未发现 trace gaps。')}</p>`;
    }
    return `<ul class="cov-ref-list">${gaps.map((g) => `<li class="cov-ref-item" data-coverage-tracegap="${esc(g.requirementId)}">
          <div class="cov-ref-head"><code>${esc(g.requirementId)}</code> <span class="role-chip">${esc(g.level || '')}</span> <span class="pill pill-warning">${esc(g.kind || g.missing || '层间缺口')}</span> <strong>${esc(g.title || '')}</strong></div>
          <p class="cov-gap-msg">${esc(g.message || '')}</p>
          <div class="cov-meta">原始原因：${esc(g.reason || '未提供')} · missing=<code>${esc(g.missing || '')}</code> · 只来自 hierarchy.traceGaps，不改变 LLR coveragePct</div>
        </li>`).join('')}</ul>`;
  }

  function coverageWorkbenchHtml(detail, evs) {
    const cov = state.coverage;
    const ready = evs.filter((e) => e.status === 'ready');
    let html = `<section class="coverage-workbench" id="coverage-workbench" aria-labelledby="coverage-title" data-coverage-workbench data-coverage-evidence-id="${esc(cov.evidenceId || '')}">
      <header class="cov-head">
        <div>
          <h4 class="diff-title" id="coverage-title">覆盖与缺口 · 多口径工作台</h4>
          <p class="cov-disclaimer" data-coverage-disclaimer><strong>${esc(COVERAGE_DISCLAIMER)}</strong>。不提供单一质量分或合规率；只读派生，不改当前生效版本、审计或来源。</p>
        </div>
        <span class="pill pill-neutral">只读</span>
      </header>`;
    if (!ready.length) {
      html += '<p class="diff-idle" data-coverage-hint="no-ready">还没有已就绪（ready）的证据版本。构建完成并等待状态变为就绪后，这里会显示标注覆盖、声明缺口、孤立引用、层间缺口与测试证据口径。</p></section>';
      return html;
    }
    const activeId = detail.active ? detail.active.evidenceRevisionId : null;
    if (!cov.evidenceId || !ready.some((e) => e.id === cov.evidenceId)) {
      const preferred = ready.find((e) => e.isActive || e.id === activeId) || ready[0];
      cov.evidenceId = preferred.id;
    }
    const evidenceSelect = ready.length > 1
      ? `<label class="cov-field" for="coverage-evidence"><span>证据版本</span><select id="coverage-evidence"${cov.loading ? ' disabled' : ''}>${ready.map((e) => `<option value="${esc(e.id)}"${e.id === cov.evidenceId ? ' selected' : ''}>${esc(diffVersionLabel(e, activeId))}</option>`).join('')}</select></label>`
      : `<span class="cov-evidence-fixed">证据版本 <code title="${esc(cov.evidenceId)}">${esc(shortId(cov.evidenceId, 22))}</code></span>`;
    const tabs = COVERAGE_VIEWS.map(([key, label]) => `<button type="button" class="cov-tab${cov.view === key ? ' is-active' : ''}" data-action="coverage-view" data-view="${esc(key)}" aria-pressed="${cov.view === key ? 'true' : 'false'}"${cov.loading ? ' disabled' : ''}>${esc(label)}</button>`).join('');
    const levelOptions = COVERAGE_LEVELS.map(([value, label]) => `<option value="${esc(value)}"${cov.level === value ? ' selected' : ''}>${esc(label)}</option>`).join('');
    html += `<div class="cov-controls">
        ${evidenceSelect}
        <div class="cov-tabs" role="group" aria-label="覆盖与缺口口径视图">${tabs}</div>
        <form class="cov-search" id="coverage-search-form" role="search" aria-label="搜索覆盖与缺口需求">
          <label class="sr-only" for="coverage-q">搜索需求 ID、标题或正文</label>
          <input type="search" id="coverage-q" maxlength="200" autocomplete="off" placeholder="搜索 ID / 标题 / 正文" value="${esc(cov.query)}"${cov.loading ? ' disabled' : ''}>
          <label class="sr-only" for="coverage-level">按需求层级筛选</label>
          <select id="coverage-level"${cov.loading ? ' disabled' : ''}>${levelOptions}</select>
          <button type="submit" class="btn btn-secondary" data-action="coverage-search"${cov.loading ? ' disabled' : ''}>搜索 / 筛选</button>
          <button type="button" class="btn btn-secondary" data-action="coverage-clear"${cov.loading ? ' disabled' : ''}>清空条件</button>
        </form>
      </div>`;
    if (cov.error) {
      const code = cov.error.code ? `（<code>${esc(cov.error.code)}</code>${cov.error.status ? ` · HTTP ${esc(cov.error.status)}` : ''}）` : '';
      html += `<div class="diff-error cov-error" role="alert" data-coverage-error><strong>覆盖与缺口读取失败</strong>${code}：${esc(errorText(cov.error))} <button type="button" class="btn btn-secondary" data-action="coverage-retry">重试</button></div></section>`;
      return html;
    }
    if (cov.loading && !cov.data) {
      html += '<p class="diff-idle" role="status" data-coverage-loading>正在读取只读覆盖与缺口工作台…</p></section>';
      return html;
    }
    if (!cov.data || cov.loaded !== coverageKey(cov)) {
      html += '<p class="diff-idle" role="status" data-coverage-loading>正在准备覆盖与缺口工作台…</p></section>';
      return html;
    }
    const data = cov.data;
    const s = data.summary || {};
    const llr = s.lowLevel || {};
    const h = s.hierarchy || {};
    const te = s.testEvidence || {};
    const pct = Number(llr.coveragePct);
    const pctText = `${(isFinite(pct) ? pct : 0).toFixed(1)}%`;
    const annotatedText = `${fmtNum(llr.annotated ?? 0)}/${fmtNum(llr.total ?? 0)} · ${pctText}`;
    const noLlr = !(Number(llr.total) > 0);
    const orphanIds = Number(s.orphanIds ?? 0);
    const orphanRefs = Number(s.orphanReferences ?? 0);
    const traceValue = h.available ? fmtNum(h.traceGaps ?? 0) : '未提供层间数据';
    const traceSub = h.available ? `层间追溯缺口 · 来自 hierarchy.traceGaps（不改变 LLR 覆盖）` : 'base-only / 无层间数据 · 不是零缺口';
    let testValue = '未采集/不适用';
    let testSub = '当前证据模型未包含测试执行投影 · 不显示通过率';
    if (te.status === 'available') {
      testValue = `${fmtNum(te.runs ?? 0)} 次运行 · ${fmtNum(te.cases ?? 0)} 用例`;
      testSub = `已接受运行 ${fmtNum(te.acceptedRuns ?? 0)} · 仅执行事实计数，不代表验证通过`;
    }
    html += `<p class="cov-source" data-coverage-source>来源模型：${esc(data.sourceModel && data.sourceModel.projectName ? data.sourceModel.projectName : '未命名项目')}${data.sourceModel && data.sourceModel.baseline ? ` · 基线 ${esc(data.sourceModel.baseline)}` : ''}${data.sourceModel && data.sourceModel.demo === true ? ' · 合成演示（非适航证据）' : ''} · schema <code>${esc(data.schemaVersion || '—')}</code>${cov.loading ? ' · 正在刷新…' : ''}</p>
      <dl class="cov-stats" aria-label="覆盖与缺口多口径摘要">
        ${coverageStatHtml('annotated', '代码标注覆盖（LLR）', annotatedText, noLlr ? 'LLR 为 0 条（未提供或为空）· 标注覆盖不适用 · 不代表验证通过' : '有效 @satisfies 锚点的 LLR · 口径 A · 不代表验证通过', noLlr ? 'is-unavailable' : 'is-primary')}
        ${coverageStatHtml('gaps', '声明缺口（LLR）', fmtNum(llr.gaps ?? 0), noLlr ? 'LLR 为 0 条 · 0 个声明缺口不等于无缺口或验证通过' : '无有效代码锚点的 LLR · 口径 B', noLlr ? 'is-unavailable' : '')}
        ${coverageStatHtml('orphans', '孤立引用', orphanIds === orphanRefs ? fmtNum(orphanIds) : `${fmtNum(orphanIds)} 个 ID / ${fmtNum(orphanRefs)} 处`, '需求快照未定义 ID · 口径 C · 非需求行，不计入覆盖', Number(s.orphanReferences) > 0 ? 'is-warn' : '')}
        ${coverageStatHtml('anchors', '有效锚点 / 全部标注', `${fmtNum(s.validLocations ?? 0)}/${fmtNum(s.totalAnnotations ?? 0)}`, '有效 @satisfies / 全部 codeLocations（含孤立）')}
        ${coverageStatHtml('trace-gaps', '层间缺口', traceValue, traceSub, h.available ? (Number(h.traceGaps) > 0 ? 'is-warn' : '') : 'is-unavailable')}
        ${coverageStatHtml('test-evidence', '测试 / 执行证据', testValue, testSub, te.status === 'available' ? '' : 'is-unavailable')}
      </dl>
      <p class="cov-footnote">已定义需求 ${fmtNum(s.totalRequirements ?? 0)} 条（TOP ${fmtNum((s.byLevel || {}).TOP ?? 0)} · HLR ${fmtNum((s.byLevel || {}).HLR ?? 0)} · LLR ${fmtNum((s.byLevel || {}).LLR ?? 0)}）；顶层 / 高级需求不参与 LLR 代码标注覆盖与声明缺口，层间缺口独立口径；模型问题 ${fmtNum(s.issues ?? 0)} 项。各口径独立，不合成单一分数。${noLlr ? ' LLR 为 0 条（未提供或为空）：代码标注覆盖与声明缺口统计不适用，不表示无缺口或验证通过。' : ''}</p>`;
    const view = data.filters ? data.filters.view : cov.view;
    if (view === 'orphan-references') {
      html += `<div class="cov-panel" data-coverage-panel="orphans"><h5>孤立引用（${fmtNum(orphanRefs)} 处 / ${fmtNum(orphanIds)} 个未定义 ID）</h5><p class="cov-panel-note">源码声明了却不在需求快照的 ID，独立列示，绝不算覆盖或缺口需求。${data.filters && data.filters.query ? `当前搜索：<code>${esc(data.filters.query)}</code>` : ''}</p>${coverageOrphansHtml(data)}</div>`;
    } else if (view === 'traceability-gaps') {
      html += `<div class="cov-panel" data-coverage-panel="traceability-gaps"><h5>层间追溯缺口${h.available ? `（${fmtNum(h.traceGaps ?? 0)} 条）` : ''}</h5><p class="cov-panel-note">仅来自层级追溯链接数据，不改变 LLR 标注覆盖率；无层间数据时显示未提供，不当作零缺口。${data.filters && data.filters.query ? `当前搜索：<code>${esc(data.filters.query)}</code>` : ''}</p>${coverageTraceGapsHtml(data)}</div>`;
    } else {
      const page = data.page || {};
      const returned = Number(page.returned ?? 0);
      const total = Number(page.total ?? 0);
      const offset = Number(page.offset ?? 0);
      const start = returned ? offset + 1 : 0;
      const end = offset + returned;
      html += `<div class="cov-panel" data-coverage-panel="rows"><h5>需求明细（当前条件共 ${fmtNum(total)} 条）</h5>
        ${coverageRowsHtml(data, view)}
        <div class="cov-pager" data-coverage-pager>
          <span class="cov-page-info">第 ${fmtNum(start)}–${fmtNum(end)} 条 · 每页 ${fmtNum(page.limit ?? cov.limit)} 条 · 共 ${fmtNum(total)} 条</span>
          <button type="button" class="btn btn-secondary" data-action="coverage-prev"${cov.loading || offset <= 0 ? ' disabled' : ''}>上一页</button>
          <button type="button" class="btn btn-secondary" data-action="coverage-next"${cov.loading || !page.hasMore ? ' disabled' : ''}>下一页</button>
        </div>
      </div>`;
    }
    const notes = Array.isArray(data.notes) ? data.notes : [];
    const limitations = Array.isArray(data.limitations) ? data.limitations : [];
    if (notes.length || limitations.length) {
      html += `<details class="cov-notes"><summary>口径说明与限制（${fmtNum(notes.length + limitations.length)} 条）</summary><ul>${notes.map((t) => `<li>${esc(t)}</li>`).join('')}${limitations.map((t) => `<li class="cov-limit">${esc(t)}</li>`).join('')}</ul></details>`;
    }
    html += '</section>';
    return html;
  }

  function renderLevels(levels) {
    if (!levels || typeof levels !== 'object') return '';
    const defs = [['top', '顶层', 'TOP'], ['high', '高级', 'HLR'], ['low', '低级', 'LLR'], ['links', '追溯链接', 'LINKS']];
    let chips = '';
    for (const [key, label, chip] of defs) {
      const v = levels[key];
      if (v == null) continue;
      let body = '';
      let gap = false;
      if (typeof v === 'number') {
        body = `<span><b>${fmtNum(v)}</b> 条需求</span>`;
      } else if (typeof v === 'object') {
        const entries = [];
        const req = v.requirements != null ? v.requirements : (v.total != null ? v.total : (v.count != null ? v.count : (v.nodes != null ? v.nodes : null)));
        const cov = v.covered != null ? v.covered : null;
        const gaps = v.gaps != null ? v.gaps : (v.uncovered != null ? v.uncovered : null);
        if (req != null) entries.push(`<span><b>${fmtNum(req)}</b> 总数</span>`);
        if (cov != null) entries.push(`<span><b>${fmtNum(cov)}</b> 已覆盖</span>`);
        if (gaps != null) { entries.push(`<span><b>${fmtNum(gaps)}</b> 缺口</span>`); gap = Number(gaps) > 0; }
        for (const [k, val] of Object.entries(v)) {
          if (['requirements', 'total', 'count', 'nodes', 'covered', 'gaps', 'uncovered'].includes(k) || typeof val !== 'number') continue;
          entries.push(`<span><b>${fmtNum(val)}</b> ${esc(LEVEL_FIELD_LABEL[k] || k)}</span>`);
        }
        body = entries.join('');
      }
      if (!body) continue;
      chips += `<div class="level-chip ${gap ? 'has-gap' : ''}"><dt>${esc(label)} <span class="role-chip">${chip}</span></dt><dd>${body}</dd></div>`;
    }
    for (const [key, label] of [['traceGaps', '追溯缺口'], ['issues', '层级问题']]) {
      const v = levels[key];
      if (v == null) continue;
      if (typeof v === 'object') {
        const entries = Object.entries(v).filter(([, val]) => typeof val === 'number').map(([k, val]) => `<span><b>${fmtNum(val)}</b> ${esc(LEVEL_FIELD_LABEL[k] || k)}</span>`);
        if (entries.length) chips += `<div class="level-chip ${Number(v.gaps || v.issues || 0) > 0 ? 'has-gap' : ''}"><dt>${esc(label)}</dt><dd>${entries.join('')}</dd></div>`;
      } else {
        chips += `<div class="level-chip ${Number(v) > 0 ? 'has-gap' : ''}"><dt>${esc(label)}</dt><dd><span><b>${fmtNum(v)}</b> 处</span></dd></div>`;
      }
    }
    if (!chips) return '';
    return `<dl class="level-grid" aria-label="分层统计">${chips}</dl>`;
  }

  function renderAudit(detail) {
    const box = $('audit-body');
    if (!box) return;
    const audit = Array.isArray(detail.audit) ? detail.audit : [];
    const jobs = Array.isArray(detail.jobs) ? detail.jobs : [];
    const auditHtml = audit.length
      ? `<ul class="audit-list">${audit.map((a) => {
          const hasDetail = a.detail && typeof a.detail === 'object' && Object.keys(a.detail).length > 0;
          return `<li><span class="audit-time" title="${esc(formatFullTime(a.ts))}">${esc(formatShortTime(a.ts))}</span><span class="audit-action">${esc(a.action || '')}</span><span class="audit-actor">${esc(a.actor || '本地用户')}</span>${hasDetail ? `<span class="audit-detail">${esc(JSON.stringify(a.detail))}</span>` : ''}</li>`;
        }).join('')}</ul>`
      : '<p class="audit-empty">暂无操作记录。</p>';
    const jobsHtml = jobs.length
      ? `<ul class="audit-list">${jobs.map((j) => {
          const errMsg = j.error ? (typeof j.error === 'string' ? j.error : (j.error.message || '')) : '';
          return `<li><span class="audit-time">${esc(formatShortTime(j.createdAt))}</span><span class="audit-action">${esc(j.kind === 'source_scan' ? '源码扫描' : '证据构建')}</span><span class="audit-actor">${esc(JOB_STATUS[j.status] || j.status || '')}${typeof j.progress === 'number' ? ` · ${Math.round(j.progress)}%` : ''}</span><span class="audit-detail">${esc(j.message || '')}${errMsg ? ` — ${esc(errMsg)}` : ''}</span></li>`;
        }).join('')}</ul>`
      : '<p class="audit-empty">暂无任务记录。</p>';
    replaceHTML(box, `<div><h3 class="audit-section-title">操作记录</h3>${auditHtml}</div><div><h3 class="audit-section-title">最近任务</h3>${jobsHtml}</div>`);
  }

  // ── 任务进度与轮询 ──────────────────────────────────────────────────────

  function scopeOfKind(kind) { return kind === 'source_scan' ? 'source' : 'evidence'; }

  function hasTrackedKind(kind) {
    for (const t of state.tracked.values()) if (t.kind === kind) return true;
    return false;
  }

  function trackJob(job) {
    if (!job || !job.id) return;
    const kind = job.kind === 'source_scan' || job.kind === 'evidence_build' ? job.kind : (String(job.id).includes('src') ? 'source_scan' : 'evidence_build');
    state.tracked.set(job.id, { id: job.id, kind, job });
    state.scopeJob[scopeOfKind(kind)] = job.id;
    schedulePoll();
    renderJobSlot(scopeOfKind(kind));
    if (state.detail) { renderPills(state.detail); syncButtons(); }
  }

  function syncJobsFromDetail(detail) {
    const jobs = Array.isArray(detail.jobs) ? detail.jobs : [];
    for (const j of jobs) {
      if ((j.status === 'queued' || j.status === 'running') && !state.tracked.has(j.id) && !state.finishedJobs.has(j.id)) {
        state.tracked.set(j.id, { id: j.id, kind: j.kind, job: j });
      }
    }
    for (const scope of ['source', 'evidence']) {
      const kind = scope === 'source' ? 'source_scan' : 'evidence_build';
      const active = Array.from(state.tracked.values()).filter((t) => t.kind === kind).sort((a, b) => timeVal(b.job.createdAt) - timeVal(a.job.createdAt));
      if (active.length) state.scopeJob[scope] = active[0].id;
      else if (state.scopeJob[scope] && !state.tracked.has(state.scopeJob[scope])) state.scopeJob[scope] = null;
    }
    if (state.tracked.size) schedulePoll();
  }

  function schedulePoll() {
    if (state.pollTimer != null || document.hidden || !state.tracked.size) return;
    state.pollTimer = window.setTimeout(pollTick, POLL_MS);
  }

  function stopPoll() {
    if (state.pollTimer != null) { window.clearTimeout(state.pollTimer); state.pollTimer = null; }
  }

  function resumePolling() {
    stopPoll();
    if (state.tracked.size) {
      state.pollTimer = window.setTimeout(pollTick, 60);
      announce('正在恢复任务进度轮询…');
    }
  }

  async function pollTick() {
    state.pollTimer = null;
    if (document.hidden) return;
    const entries = Array.from(state.tracked.values());
    if (!entries.length) return;
    const pid = state.selectedId;
    const results = await Promise.all(entries.map(async (t) => {
      try { return { t, job: await api(`/api/jobs/${encodeURIComponent(t.id)}`) }; }
      catch (err) { return { t, err }; }
    }));
    if (pid !== state.selectedId) return;
    const failures = results.filter((r) => r.err);
    if (failures.length) {
      const first = failures[0];
      const scope = scopeOfKind(first.t.kind);
      setError(scope, first.err, () => resumePolling());
      if (state.detail) { renderJobSlot(scope); }
      return;
    }
    const completed = [];
    for (const r of results) {
      const t = state.tracked.get(r.t.id);
      if (!t) continue;
      const job = r.job || {};
      t.job = job;
      if (job.status === 'succeeded' || job.status === 'failed') {
        state.tracked.delete(r.t.id);
        state.finishedJobs.add(r.t.id);
        const scope = scopeOfKind(t.kind);
        if (state.scopeJob[scope] === r.t.id) state.scopeJob[scope] = null;
        completed.push({ t, job });
      }
    }
    for (const { t, job } of completed) {
      const scope = scopeOfKind(t.kind);
      if (job.status === 'succeeded') {
        clearError(scope);
        const msg = t.kind === 'source_scan' ? '源码扫描完成，结果已更新。' : '追溯模型构建完成，可在步骤 3 中查看并激活。';
        toast(msg);
        announce(msg);
      } else {
        const errObj = job.error && typeof job.error === 'object' ? job.error : null;
        const msg = typeof job.error === 'string' && job.error ? job.error : (errObj && errObj.message) || '后台任务失败，服务端未返回具体原因。';
        const details = errObj && errObj.details != null ? formatErrorDetails(errObj.details) : '';
        state.errors[scope] = {
          message: msg,
          details,
          retry: t.kind === 'source_scan' ? () => submitSource({ retry: true }) : () => submitEvidence(),
        };
        renderErrors();
        announce(`后台任务失败：${msg}`);
      }
    }
    if (state.selectedId === pid) {
      if (state.detail) { renderDetail(); }
      await refreshDetailSilent();
    }
    if (state.tracked.size) schedulePoll();
  }

  function renderJobSlot(scope) {
    const slot = document.querySelector(`[data-job-slot="${scope}"]`);
    if (!slot) return;
    const id = state.scopeJob[scope];
    const t = id ? state.tracked.get(id) : null;
    if (!t) { slot.hidden = true; return; }
    const job = t.job || {};
    if (job.status === 'succeeded' || job.status === 'failed') { slot.hidden = true; return; }
    if (!slot.querySelector('[data-job-message]')) { slot.hidden = true; return; }
    slot.hidden = false;
    const pct = Math.max(0, Math.min(100, Number(job.progress) || 0));
    const msg = slot.querySelector('[data-job-message]');
    if (msg) msg.textContent = job.message || (job.status === 'queued' ? '已进入队列，等待后台处理…' : '后台处理中…');
    const pctEl = slot.querySelector('[data-job-pct]');
    if (pctEl) pctEl.textContent = `${Math.round(pct)}%`;
    const bar = slot.querySelector('[data-job-bar]');
    if (bar) {
      bar.setAttribute('aria-valuenow', String(Math.round(pct)));
      bar.setAttribute('aria-valuetext', `${Math.round(pct)}% · ${job.message || ''}`);
      const fill = slot.querySelector('.progress-fill');
      if (fill) fill.style.width = `${pct}%`;
    }
  }

  // ── 表单：步骤 1 源码 ───────────────────────────────────────────────────

  function switchSourceTab(mode, options = {}) {
    if (mode !== 'upload' && mode !== 'path') return;
    const changed = state.sourceMode !== mode;
    state.sourceMode = mode;
    for (const btn of document.querySelectorAll('[data-source-tab]')) {
      const on = btn.getAttribute('data-source-tab') === mode;
      btn.setAttribute('aria-selected', on ? 'true' : 'false');
      btn.tabIndex = on ? 0 : -1;
      if (on && options.focus) btn.focus();
    }
    const up = $('panel-upload'); const pa = $('panel-path');
    if (up) up.hidden = mode !== 'upload';
    if (pa) pa.hidden = mode !== 'path';
    if (changed) {
      invalidateSourceInspection({ clearFields: true });
      if (state.errors.source) clearError('source');
    }
  }

  function resetSourceFileInput() {
    state.sourceFile = null;
    const input = $('source-archive'); if (input) input.value = '';
    const dz = $('source-dropzone'); if (dz) dz.classList.remove('has-file', 'is-dragover');
    const meta = $('source-archive-meta'); if (meta) { meta.hidden = true; meta.innerHTML = ''; }
  }

  function onSourceFileChange(input) {
    invalidateSourceInspection({ clearFields: true });
    const file = input.files && input.files[0] ? input.files[0] : null;
    state.sourceFile = file;
    const dz = $('source-dropzone'); const meta = $('source-archive-meta');
    if (file) {
      if (dz) dz.classList.add('has-file');
      if (meta) { meta.hidden = false; meta.innerHTML = `<strong title="${esc(file.name)}">${esc(file.name)}</strong><span>${esc(formatBytes(file.size))}</span>`; }
    } else {
      if (dz) dz.classList.remove('has-file');
      if (meta) { meta.hidden = true; meta.innerHTML = ''; }
    }
    if (state.errors.source) clearError('source');
  }

  // ── 工程信息只读预检（source-inspections）────────────────────────────────

  function sourceOriginLabel(origin) {
    if (origin === 'archive') return '上传源码归档';
    if (origin === 'source_path') return '服务器本地路径';
    return origin ? String(origin) : '当前源码';
  }

  function configurationSourceLabel(source) {
    switch (source) {
      case 'preset-cache': return '候选来自预设 cacheVariables 中的 CMAKE_CONFIGURATION_TYPES';
      case 'generator-default': return '候选来自生成器默认值，实际可用性以真实 configure 为准';
      case 'single-config': return '构建类型来自单配置预设';
      case 'unknown': return '无法从预设或生成器推断候选配置';
      default: return '候选配置来源未说明';
    }
  }

  function normalizeInspection(raw) {
    const data = raw && typeof raw === 'object' ? raw : {};
    return {
      ...data,
      presets: Array.isArray(data.presets) ? data.presets.filter((p) => p && typeof p === 'object') : [],
      configurations: Array.isArray(data.configurations) ? data.configurations.filter((c) => c != null && c !== '').map((c) => String(c)) : [],
    };
  }

  function syncSourceInspectButton() {
    const btn = $('btn-source-inspect');
    if (!btn) return;
    const si = state.sourceInspect;
    btn.disabled = !!si.loading;
    btn.textContent = si.loading ? '正在读取…' : (si.attempted ? '重新读取' : '读取工程信息');
    btn.setAttribute('aria-busy', si.loading ? 'true' : 'false');
  }

  function invalidateSourceInspection(options = {}) {
    const si = state.sourceInspect;
    si.token++;
    si.loading = false;
    si.loadingPreset = null;
    si.attempted = false;
    si.root = null;
    si.resolved = null;
    si.resolvedPreset = null;
    if (options.clearFields) {
      const presetEl = $('source-preset'); if (presetEl) presetEl.value = '';
      const configEl = $('source-config-name'); if (configEl) configEl.value = '';
    }
    renderSourceInspection();
    syncSourceInspectButton();
  }

  function inspectionSummaryHtml(data) {
    const presetFile = data.presetFile && typeof data.presetFile === 'object' ? data.presetFile : {};
    const hasCMakeLists = data.hasCMakeLists === true;
    const presetError = data.presetError == null ? '' : String(data.presetError);
    const version = presetFile.version;
    const hasVersion = version != null && version !== '';
    const cmakePill = hasCMakeLists
      ? '<span class="pill pill-success">找到 CMakeLists.txt</span>'
      : '<span class="pill pill-danger">未找到 CMakeLists.txt</span>';
    let presetPill;
    if (presetError) presetPill = '<span class="pill pill-danger">CMakePresets.json 读取失败</span>';
    else if (presetFile.present === true) presetPill = `<span class="pill pill-neutral">CMakePresets.json${hasVersion ? ` · 版本 ${esc(version)}` : ' · 版本未知'}</span>`;
    else presetPill = '<span class="pill pill-idle">未找到 CMakePresets.json</span>';
    const meta = [];
    const originLabel = sourceOriginLabel(data.origin);
    const filename = data.filename == null ? '' : String(data.filename);
    meta.push(`<div><dt>来源</dt><dd>${esc(originLabel)}${filename ? ` · ${esc(filename)}` : ''}</dd></div>`);
    if (hasCMakeLists) meta.push(`<div><dt>CMakeLists 路径</dt><dd><code>${esc(data.cmakeListsPath || 'CMakeLists.txt')}</code></dd></div>`);
    if (data.cmakeMinimumRequired) meta.push(`<div><dt>CMake 最低版本</dt><dd><code>${esc(data.cmakeMinimumRequired)}</code></dd></div>`);
    if (data.unwrappedTopDirectory) meta.push(`<div><dt>已自动解包顶层目录</dt><dd><code>${esc(data.unwrappedTopDirectory)}</code></dd></div>`);
    const hints = [];
    if (!hasCMakeLists) hints.push('<p class="record-hint">未找到 CMakeLists.txt：请确认源码根层包含该文件，或工程位于归档的唯一顶层目录中；仍可查看预设信息。</p>');
    if (presetError) hints.push(`<div class="record-error">${ICON_ALERT}<span>CMakePresets.json 错误：${esc(presetError)}</span></div>`);
    else if (presetFile.present !== true) hints.push('<p class="record-hint">未找到 CMakePresets.json；可手动填写 CMake preset，或留空使用服务端默认配置。</p>');
    return `<div class="source-inspect-head">
        <div class="source-inspect-title">工程信息读取结果</div>
        <div class="source-inspect-pills">${cmakePill}${presetPill}</div>
      </div>
      <dl class="meta-grid">${meta.join('')}</dl>
      ${hints.join('')}`;
  }

  function inspectionPresetListHtml(data, si) {
    const presets = Array.isArray(data.presets) ? data.presets.filter((p) => p && typeof p === 'object') : [];
    if (!presets.length) {
      if (!data.presetError && data.presetFile && data.presetFile.present === true) {
        return '<p class="record-hint">CMakePresets.json 中没有可选的可见 configure preset；可手动填写 CMake preset。</p>';
      }
      return '';
    }
    const selectedName = si.loadingPreset || si.resolvedPreset || null;
    const buttons = [];
    for (const p of presets) {
      const name = p.name == null ? '' : String(p.name);
      if (!name) continue;
      const displayName = p.displayName == null ? '' : String(p.displayName);
      const description = p.description == null ? '' : String(p.description);
      const generator = p.generator == null ? '' : String(p.generator);
      const buildType = p.buildType == null ? '' : String(p.buildType);
      const architecture = p.architecture == null ? '' : String(p.architecture);
      const toolset = p.toolset == null ? '' : String(p.toolset);
      const presetError = p.error == null ? '' : String(p.error);
      const selected = selectedName === name;
      const disabled = si.loading || !!presetError;
      buttons.push(`<button type="button" class="source-inspect-option" data-action="select-source-preset" data-preset-name="${esc(name)}" aria-pressed="${selected ? 'true' : 'false'}" data-focus-key="inspect-preset-${esc(name)}"${disabled ? ' disabled' : ''}>
          <span class="source-inspect-option-head">
            <span class="source-inspect-option-name">${esc(name)}</span>
            ${displayName && displayName !== name ? `<span class="source-inspect-option-display">${esc(displayName)}</span>` : ''}
          </span>
          <span class="source-inspect-option-meta">
            <span>生成器：${esc(generator || '未指定（由 CMake 决定）')}</span>
            <span>构建类型：${esc(buildType || '—')}</span>
            ${architecture ? `<span>架构：${esc(architecture)}</span>` : ''}
            ${toolset ? `<span>工具集：${esc(toolset)}</span>` : ''}
          </span>
          ${description ? `<span class="source-inspect-option-desc">${esc(description)}</span>` : ''}
          ${presetError ? `<span class="source-inspect-option-error">预设不可用：${esc(presetError)}</span>` : ''}
        </button>`);
    }
    if (!buttons.length) return '';
    return `<div class="source-inspect-section">
        <h3 class="source-inspect-section-title">发现的预设 <span class="count-badge">${buttons.length}</span></h3>
        <p class="record-hint">点击一个预设，读取该预设的生成器与候选配置，并自动填入下方 CMake preset。</p>
        <div class="source-inspect-options" role="group" aria-label="发现的 CMake 预设">${buttons.join('')}</div>
      </div>`;
  }

  function inspectionResolvedHtml(data, si) {
    if (!si.resolvedPreset || !data) return '';
    const info = data.preset && typeof data.preset === 'object' ? data.preset : {};
    const presetName = info.name != null && info.name !== '' ? String(info.name) : String(si.resolvedPreset);
    const generator = data.generator != null && data.generator !== '' ? String(data.generator) : (info.generator != null && info.generator !== '' ? String(info.generator) : '');
    const buildType = data.buildType != null && data.buildType !== '' ? String(data.buildType) : (info.buildType != null && info.buildType !== '' ? String(info.buildType) : '');
    const isMulti = data.generatorMultiConfig === true;
    const configurations = Array.isArray(data.configurations) ? data.configurations.filter((c) => c != null && c !== '').map((c) => String(c)) : [];
    const configInput = $('source-config-name');
    const currentConfig = configInput ? configInput.value.trim() : '';
    const modePill = isMulti
      ? '<span class="pill pill-neutral">多配置生成器</span>'
      : `<span class="pill pill-neutral">${generator ? '单配置生成器' : '生成器未指定'}</span>`;
    const needPill = isMulti && data.requiresConfigurationSelection === true ? '<span class="pill pill-warning">需选择配置</span>' : '';
    const meta = [];
    meta.push(`<div><dt>生成器</dt><dd>${generator ? `<code>${esc(generator)}</code>` : '未指定（由 CMake 决定）'}</dd></div>`);
    if (buildType) meta.push(`<div><dt>构建类型</dt><dd><code>${esc(buildType)}</code></dd></div>`);
    if (info.architecture) meta.push(`<div><dt>架构</dt><dd>${esc(info.architecture)}</dd></div>`);
    if (info.toolset) meta.push(`<div><dt>工具集</dt><dd>${esc(info.toolset)}</dd></div>`);
    if (info.displayName && String(info.displayName) !== presetName) meta.push(`<div><dt>显示名</dt><dd>${esc(info.displayName)}</dd></div>`);
    let detailHtml;
    if (isMulti) {
      const configButtons = configurations.map((cfg) => {
        const on = cfg === currentConfig;
        return `<button type="button" class="btn btn-secondary btn-sm source-config-option" data-action="select-source-config" data-config-name="${esc(cfg)}" aria-pressed="${on ? 'true' : 'false'}" data-focus-key="inspect-config-${esc(cfg)}">${esc(cfg)}</button>`;
      }).join('');
      let hint;
      if (configurations.length) {
        hint = data.requiresConfigurationSelection === true
          ? '请点击候选配置或手动填写下方“多配置选择”。多配置工程需要显式选择配置，留空不会自动猜测。'
          : '请点击候选配置或手动填写下方“多配置选择”，显式确认本次扫描使用的配置。';
      } else {
        hint = '未能从预设或生成器推断候选配置；请手动填写工程实际配置名。多配置工程需要显式选择配置，留空不会自动猜测。';
      }
      detailHtml = `<div class="source-inspect-section">
          <h3 class="source-inspect-section-title">候选配置 <span class="count-badge">${configurations.length}</span></h3>
          ${configButtons ? `<div class="source-inspect-chips" role="group" aria-label="候选配置">${configButtons}</div>` : ''}
          <p class="record-hint">${esc(hint)}</p>
          ${configurations.length ? `<p class="record-hint">${esc(configurationSourceLabel(data.configurationsSource))}。</p>` : ''}
        </div>`;
    } else {
      const hint = generator
        ? '该预设使用单配置生成器：多配置选择可留空，单配置工程会忽略该字段。'
        : '未检测到多配置生成器：多配置选择可留空。';
      detailHtml = `<div class="source-inspect-section"><p class="record-hint">${esc(hint)}</p></div>`;
    }
    return `<div class="source-inspect-section">
        <div class="source-inspect-head">
          <h3 class="source-inspect-section-title">已选预设 <code>${esc(presetName)}</code></h3>
          <div class="source-inspect-pills">${modePill}${needPill}</div>
        </div>
        <dl class="meta-grid">${meta.join('')}</dl>
      </div>
      ${detailHtml}`;
  }

  function sourceInspectionHtml() {
    const si = state.sourceInspect;
    if (si.loading && !si.root) {
      return `<div class="source-inspect-head"><div class="source-inspect-title">工程信息读取结果</div></div>
        <div class="job-panel source-inspect-loading" role="status"><div class="job-head"><span class="spinner" aria-hidden="true"></span><span class="job-message">正在读取工程信息（不执行 CMake）…</span></div></div>`;
    }
    if (!si.root && !si.resolved) return '';
    const data = si.root || si.resolved;
    let html = inspectionSummaryHtml(data);
    html += inspectionPresetListHtml(data, si);
    if (si.resolved && si.resolvedPreset) html += inspectionResolvedHtml(si.resolved, si);
    if (si.loading && si.loadingPreset) {
      html += `<div class="job-panel source-inspect-loading" role="status"><div class="job-head"><span class="spinner" aria-hidden="true"></span><span class="job-message">正在读取预设「${esc(si.loadingPreset)}」的生成器与候选配置…</span></div></div>`;
    }
    return html;
  }

  function renderSourceInspection() {
    const panel = $('source-inspection');
    if (!panel) return;
    const html = sourceInspectionHtml();
    panel.setAttribute('aria-busy', state.sourceInspect.loading ? 'true' : 'false');
    if (!html) {
      panel.hidden = true;
      replaceHTML(panel, '');
      return;
    }
    panel.hidden = false;
    replaceHTML(panel, html);
  }

  function syncSourceConfigOptions() {
    const input = $('source-config-name');
    const value = input ? input.value.trim() : '';
    for (const btn of document.querySelectorAll('[data-action="select-source-config"]')) {
      const on = btn.getAttribute('data-config-name') === value;
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
      btn.classList.toggle('is-selected', on);
    }
  }

  function onSourcePresetInput(input) {
    const si = state.sourceInspect;
    if (state.errors.source) clearError('source');
    const value = input.value.trim();
    const configEl = $('source-config-name');
    if (si.loading && si.loadingPreset !== null && si.loadingPreset !== value) {
      si.token++;
      si.loading = false;
      si.loadingPreset = null;
      si.resolved = null;
      si.resolvedPreset = null;
      if (configEl) configEl.value = '';
      renderSourceInspection();
      syncSourceInspectButton();
      return;
    }
    if (si.loading) return;
    if (si.resolvedPreset !== value) {
      if (configEl) configEl.value = '';
      if (si.resolved) {
        si.resolved = null;
        si.resolvedPreset = null;
        renderSourceInspection();
      }
    }
  }

  function selectSourcePreset(name) {
    const value = typeof name === 'string' ? name.trim() : '';
    if (!value || state.sourceInspect.loading) return;
    const presetEl = $('source-preset');
    const configEl = $('source-config-name');
    const previousPreset = presetEl ? presetEl.value.trim() : '';
    if (configEl && previousPreset !== value) configEl.value = '';
    if (presetEl) presetEl.value = value;
    inspectSource({ preset: value });
  }

  function selectSourceConfig(name) {
    const value = typeof name === 'string' ? name : '';
    if (!value) return;
    const input = $('source-config-name');
    if (!input) return;
    input.value = value;
    syncSourceConfigOptions();
    if (state.errors.source) clearError('source');
    announce(`已选择配置 ${value}。`);
  }

  async function inspectSource(options = {}) {
    const si = state.sourceInspect;
    if (si.loading) return;
    const pid = state.selectedId;
    if (!pid) return;
    const requestedPreset = typeof options.preset === 'string' && options.preset.trim() ? options.preset.trim() : null;
    clearError('source');
    const body = {};
    if (state.sourceMode === 'upload') {
      const file = state.sourceFile;
      if (!file) { showFormError('source', '请先选择源码归档文件（.zip / .tar.gz / .tgz / .tar）后再读取工程信息。'); const archiveEl = $('source-archive'); if (archiveEl) archiveEl.focus(); return; }
      if (!/\.(zip|tar\.gz|tgz|tar)$/i.test(file.name)) { showFormError('source', '不支持的归档格式。请选择 .zip、.tar.gz、.tgz 或 .tar 文件后再读取工程信息。'); return; }
      if (file.size === 0) { showFormError('source', '所选归档是空文件，请重新选择后再读取工程信息。'); return; }
      if (file.size > 24 * 1024 * 1024) { showFormError('source', '归档超过 24 MiB 的浏览器上传上限，请改用「服务器本地路径」或减小归档体积后再读取工程信息。'); return; }
    } else {
      const pathEl = $('source-path');
      const path = pathEl ? pathEl.value.trim() : '';
      if (!path) { showFormError('source', '请填写服务器上的源码路径后再读取工程信息。'); if (pathEl) pathEl.focus(); return; }
      body.sourcePath = path;
    }
    const token = ++si.token;
    si.attempted = true;
    si.loading = true;
    si.loadingPreset = requestedPreset;
    si.resolved = null;
    si.resolvedPreset = null;
    if (!requestedPreset) si.root = null;
    syncSourceInspectButton();
    renderSourceInspection();
    announce(requestedPreset ? `正在读取预设「${requestedPreset}」的生成器与候选配置…` : '正在读取工程信息…');
    if (state.sourceMode === 'upload') {
      const file = state.sourceFile;
      try {
        body.archiveBase64 = await fileToBase64(file);
        body.archiveFilename = file.name;
      } catch (e) {
        if (token !== si.token || state.selectedId !== pid) return;
        si.loading = false;
        si.loadingPreset = null;
        renderSourceInspection();
        syncSourceInspectButton();
        showFormError('source', '读取本地归档失败，请重新选择文件后再试。');
        return;
      }
      if (token !== si.token || state.selectedId !== pid) return;
    }
    if (requestedPreset) body.preset = requestedPreset;
    try {
      const res = await api(`/api/projects/${encodeURIComponent(pid)}/source-inspections`, { method: 'POST', body });
      if (token !== si.token || state.selectedId !== pid) return;
      const inspection = res && res.inspection;
      if (!inspection || typeof inspection !== 'object') {
        throw new ApiError('服务端返回的工程信息格式异常，请确认后端版本与前端一致后重试。', 'BAD_RESPONSE', null, 0);
      }
      const data = normalizeInspection(inspection);
      si.loading = false;
      si.loadingPreset = null;
      si.attempted = true;
      if (requestedPreset) {
        if (!si.root) si.root = data;
        si.resolved = data;
        si.resolvedPreset = requestedPreset;
        const generator = data.generator || (data.preset && data.preset.generator) || '';
        if (data.generatorMultiConfig === true) {
          announce(data.configurations.length
            ? `已读取预设 ${requestedPreset}：多配置生成器，发现 ${data.configurations.length} 个候选配置，请选择配置。`
            : `已读取预设 ${requestedPreset}：多配置生成器，但未能推断候选配置，请手动填写配置名。`);
        } else {
          announce(`已读取预设 ${requestedPreset}：${generator ? '单配置生成器' : '未指定生成器'}，多配置选择可留空。`);
        }
      } else {
        si.root = data;
        si.resolved = null;
        si.resolvedPreset = null;
        const parts = [data.hasCMakeLists === true ? '找到 CMakeLists.txt' : '未找到 CMakeLists.txt'];
        if (data.presetError) parts.push('CMakePresets.json 读取失败');
        else if (data.presetFile && data.presetFile.present === true) parts.push(data.presets.length ? `发现 ${data.presets.length} 个预设` : '没有可选的可见预设');
        else parts.push('未找到 CMakePresets.json');
        announce(`工程信息读取完成：${parts.join('，')}。`);
      }
      renderSourceInspection();
      syncSourceInspectButton();
    } catch (err) {
      if (token !== si.token || state.selectedId !== pid) return;
      si.loading = false;
      si.loadingPreset = null;
      if (requestedPreset) {
        si.resolved = null;
        si.resolvedPreset = null;
      } else {
        si.root = null;
        si.resolved = null;
        si.resolvedPreset = null;
      }
      renderSourceInspection();
      syncSourceInspectButton();
      setError('source', err, () => inspectSource(requestedPreset ? { preset: requestedPreset } : {}));
    }
  }

  // 读取为文本时保留文件开头的 UTF-8 BOM（U+FEFF）：DOORS 九列 CSV 的严格校验要求 BOM，
  // 而 file.text() / FileReader.readAsText() 会按 Encoding 规范吞掉它，导致真实需求文件被误判。
  async function readFileText(file) {
    if (typeof file.arrayBuffer === 'function' && typeof TextDecoder === 'function') {
      const buf = await file.arrayBuffer();
      return new TextDecoder('utf-8', { ignoreBOM: true }).decode(buf);
    }
    return file.text();
  }

  function fileToBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(reader.error || new Error('read error'));
      reader.onload = () => {
        const s = String(reader.result || '');
        const i = s.indexOf(',');
        resolve(i >= 0 ? s.slice(i + 1) : s);
      };
      reader.readAsDataURL(file);
    });
  }

  async function submitSource(options = {}) {
    const retry = !!options.retry;
    if (state.submitting.source || hasTrackedKind('source_scan')) return;
    const pid = state.selectedId;
    if (!pid) return;
    let payload;
    if (retry && state.lastSourcePayload) {
      payload = state.lastSourcePayload;
    } else {
      clearError('source');
      const preset = $('source-preset').value.trim();
      const configName = $('source-config-name').value.trim();
      const displayName = $('source-display-name').value.trim();
      payload = {};
      if (preset) payload.preset = preset;
      if (configName) payload.configName = configName;
      if (displayName) payload.displayName = displayName;
      if (state.sourceMode === 'upload') {
        const file = state.sourceFile;
        if (!file) { showFormError('source', '请先选择源码归档文件（.zip / .tar.gz / .tgz / .tar）。'); $('source-archive').focus(); return; }
        if (!/\.(zip|tar\.gz|tgz|tar)$/i.test(file.name)) { showFormError('source', '不支持的归档格式。请选择 .zip、.tar.gz、.tgz 或 .tar 文件。'); return; }
        if (file.size === 0) { showFormError('source', '所选归档是空文件，请重新选择。'); return; }
        if (file.size > 24 * 1024 * 1024) { showFormError('source', '归档超过 24 MiB 的浏览器上传上限，请改用「服务器本地路径」或减小归档体积。'); return; }
        state.submitting.source = true;
        syncButtons();
        announce('正在读取归档文件…');
        try {
          payload.archiveBase64 = await fileToBase64(file);
          payload.archiveFilename = file.name;
        } catch (e) {
          state.submitting.source = false;
          if (state.selectedId === pid) { syncButtons(); showFormError('source', '读取本地文件失败，请重新选择文件后再试。'); }
          return;
        }
        if (state.selectedId !== pid) { state.submitting.source = false; return; }
      } else {
        const path = $('source-path').value.trim();
        if (!path) { showFormError('source', '请填写服务器上的源码目录或归档路径。'); $('source-path').focus(); return; }
        payload.sourcePath = path;
      }
      state.lastSourcePayload = payload;
    }
    state.submitting.source = true;
    syncButtons();
    try {
      const res = await api(`/api/projects/${encodeURIComponent(pid)}/source-imports`, { method: 'POST', body: payload });
      if (state.selectedId !== pid) return;
      clearError('source');
      toast('已提交源码扫描任务，后台正在执行 CMake configure 与扫描。');
      if (res && res.job) trackJob(res.job);
      if (!retry && state.sourceMode === 'upload') {
        resetSourceFileInput();
        invalidateSourceInspection({ clearFields: false });
      }
      await refreshDetailSilent();
    } catch (err) {
      if (state.selectedId !== pid) return;
      setError('source', err, () => submitSource({ retry: true }));
    } finally {
      state.submitting.source = false;
      if (state.selectedId === pid) { syncButtons(); if (state.detail) renderDetail(); }
    }
  }

  // ── 表单：步骤 2 需求快照 ───────────────────────────────────────────────

  function resetRequirementForm() {
    state.reqFiles = { top: null, high: null, low: null, links: null };
    const label = $('req-label'); if (label) label.value = '需求快照';
    const baseline = $('req-baseline'); if (baseline) baseline.value = '';
    for (const role of ROLES) {
      const input = $(`req-${role}`); if (input) input.value = '';
      const meta = $(`req-${role}-meta`);
      if (meta) { meta.textContent = '未选择文件'; meta.classList.remove('is-set'); meta.removeAttribute('title'); }
    }
  }

  function onReqFileChange(role, input) {
    if (!ROLES.includes(role)) return;
    const file = input.files && input.files[0] ? input.files[0] : null;
    state.reqFiles[role] = file;
    const meta = $(`req-${role}-meta`);
    if (meta) {
      if (file) { meta.textContent = `${file.name} · ${formatBytes(file.size)}`; meta.title = file.name; meta.classList.add('is-set'); }
      else { meta.textContent = '未选择文件'; meta.removeAttribute('title'); meta.classList.remove('is-set'); }
    }
    if (state.errors.requirements) clearError('requirements');
  }

  async function submitRequirements(options = {}) {
    const retry = !!options.retry;
    if (state.submitting.requirements) return;
    const pid = state.selectedId;
    if (!pid) return;
    let payload;
    if (retry && state.lastReqPayload) {
      payload = state.lastReqPayload;
    } else {
      clearError('requirements');
      const label = $('req-label').value.trim();
      if (!label) { showFormError('requirements', '请填写快照名称（例如「飞控基线 2026.12」）。'); $('req-label').focus(); return; }
      const selectedRoles = ROLES.filter((r) => state.reqFiles[r]);
      if (!selectedRoles.length) {
        showFormError('requirements', '请至少选择一份需求文件（顶层 TOP、高级 HLR、低级 LLR、追溯链接任选其一或几份）。');
        const firstInput = $('req-top'); if (firstInput) firstInput.focus();
        return;
      }
      state.submitting.requirements = true;
      syncButtons();
      announce('正在读取需求文件…');
      const files = {};
      try {
        for (const role of selectedRoles) {
          const f = state.reqFiles[role];
          const content = await readFileText(f);
          files[role] = { filename: f.name, content };
        }
      } catch (e) {
        state.submitting.requirements = false;
        if (state.selectedId === pid) { syncButtons(); showFormError('requirements', '读取本地需求文件失败，请确认文件仍然存在且可读后重试。'); }
        return;
      }
      if (state.selectedId !== pid) { state.submitting.requirements = false; return; }
      payload = { label, files };
      const baseline = $('req-baseline').value.trim();
      if (baseline) payload.baseline = baseline;
      state.lastReqPayload = payload;
    }
    state.submitting.requirements = true;
    syncButtons();
    try {
      const res = await api(`/api/projects/${encodeURIComponent(pid)}/requirement-snapshots`, { method: 'POST', body: payload });
      if (state.selectedId !== pid) return;
      clearError('requirements');
      const snapLabel = res && res.requirementSnapshot && res.requirementSnapshot.label ? res.requirementSnapshot.label : payload.label;
      toast(`需求快照「${snapLabel}」已保存并通过结构校验；保存校验不等于批准或验证通过，不会写回 DOORS，也尚未成为当前证据。`);
      if (!retry) { resetRequirementForm(); state.lastReqPayload = null; }
      await refreshDetailSilent();
    } catch (err) {
      if (state.selectedId !== pid) return;
      setError('requirements', err, () => submitRequirements({ retry: true }));
    } finally {
      state.submitting.requirements = false;
      if (state.selectedId === pid) { syncButtons(); if (state.detail) renderDetail(); }
    }
  }

  async function activateSnapshot(sid) {
    if (state.submitting.snapshotActivate) return;
    const pid = state.selectedId;
    if (!pid) return;
    clearError('requirements');
    state.submitting.snapshotActivate = sid;
    if (state.detail) renderDetail();
    try {
      await api(`/api/projects/${encodeURIComponent(pid)}/requirement-snapshots/${encodeURIComponent(sid)}/activate`, { method: 'POST', body: {} });
      if (state.selectedId !== pid) return;
      state.submitting.snapshotActivate = null;
      toast('需求快照已激活为当前基线。已生效的证据模型保持不变；如需采用，请重新构建并激活。');
      await refreshDetailSilent();
    } catch (err) {
      if (state.selectedId !== pid) return;
      state.submitting.snapshotActivate = null;
      setError('requirements', err, () => activateSnapshot(sid));
      if (state.detail) renderDetail();
    }
  }

  // ── 表单：步骤 3 证据 ───────────────────────────────────────────────────

  async function submitEvidence() {
    if (state.submitting.evidence || hasTrackedKind('evidence_build')) return;
    const pid = state.selectedId;
    if (!pid) return;
    clearError('evidence');
    const sourceRevisionId = state.selection.sourceId;
    const requirementSnapshotId = state.selection.snapshotId;
    if (!sourceRevisionId) { showFormError('evidence', '还没有扫描就绪的源码版本，请先完成步骤 1。'); return; }
    if (!requirementSnapshotId) { showFormError('evidence', '还没有可用的需求快照，请先完成步骤 2。'); return; }
    state.submitting.evidence = true;
    syncButtons();
    try {
      const res = await api(`/api/projects/${encodeURIComponent(pid)}/evidence-builds`, { method: 'POST', body: { sourceRevisionId, requirementSnapshotId } });
      if (state.selectedId !== pid) return;
      clearError('evidence');
      toast('已提交追溯模型构建任务，完成后可在此激活。');
      if (res && res.job) trackJob(res.job);
      await refreshDetailSilent();
    } catch (err) {
      if (state.selectedId !== pid) return;
      setError('evidence', err, () => submitEvidence());
    } finally {
      state.submitting.evidence = false;
      if (state.selectedId === pid) { syncButtons(); if (state.detail) renderDetail(); }
    }
  }

  async function activateEvidence(eid) {
    if (state.submitting.activate) return;
    const pid = state.selectedId;
    if (!pid) return;
    clearError('evidence');
    state.submitting.activate = eid;
    if (state.detail) renderDetail();
    try {
      await api(`/api/projects/${encodeURIComponent(pid)}/evidence-revisions/${encodeURIComponent(eid)}/activate`, { method: 'POST', body: {} });
      if (state.selectedId !== pid) return;
      state.submitting.activate = null;
      clearError('evidence');
      toast('已设为当前生效版本，顶部入口可打开旗舰追溯平台。');
      announce('证据版本已生效，可使用「打开旗舰追溯平台」查看。');
      await refreshDetailSilent();
      if (state.selectedId === pid) {
        const cta = $('open-studio-cta');
        if (cta) cta.focus({ preventScroll: true });
      }
    } catch (err) {
      if (state.selectedId !== pid) return;
      state.submitting.activate = null;
      setError('evidence', err, () => activateEvidence(eid));
      if (state.detail) renderDetail();
    }
  }

  // ── 新建项目对话框 ──────────────────────────────────────────────────────

  function showDialogError(message) {
    const box = $('new-project-error');
    if (!box) return;
    box.textContent = message;
    box.hidden = false;
  }

  function hideDialogError() {
    const box = $('new-project-error');
    if (box) { box.hidden = true; box.textContent = ''; }
  }

  function openNewProjectDialog() {
    const dlg = $('new-project-dialog');
    if (!dlg) return;
    const form = $('new-project-form'); if (form) form.reset();
    const adv = $('np-advanced'); if (adv) adv.open = false;
    hideDialogError();
    if (typeof dlg.showModal === 'function') {
      if (!dlg.open) dlg.showModal();
    } else {
      dlg.setAttribute('open', '');
    }
    window.setTimeout(() => { const name = $('np-name'); if (name) name.focus(); }, 30);
  }

  function closeNewProjectDialog() {
    const dlg = $('new-project-dialog');
    if (!dlg) return;
    if (typeof dlg.close === 'function' && dlg.open) dlg.close(); else dlg.removeAttribute('open');
  }

  async function submitNewProject(event) {
    if (event) event.preventDefault();
    if (state.dialogSubmitting) return;
    hideDialogError();
    const name = $('np-name').value.trim();
    const description = $('np-desc').value.trim();
    const idPattern = $('np-pattern').value.trim();
    if (!name) { showDialogError('请输入项目名称。'); $('np-name').focus(); return; }
    if (idPattern) {
      try { new RegExp(idPattern); }
      catch (err) {
        const adv = $('np-advanced'); if (adv) adv.open = true;
        showDialogError(`编号正则表达式无效：${err.message || '语法错误'}。请修正，或留空让平台自动推导。`);
        $('np-pattern').focus();
        return;
      }
    }
    const payload = { name };
    if (description) payload.description = description;
    if (idPattern) payload.idPattern = idPattern;
    state.dialogSubmitting = true;
    const btn = $('np-submit');
    if (btn) { btn.disabled = true; btn.textContent = '正在创建…'; }
    try {
      const res = await api('/api/projects', { method: 'POST', body: payload });
      const project = res && res.project;
      state.dialogSubmitting = false;
      if (btn) { btn.disabled = false; btn.textContent = '创建项目'; }
      closeNewProjectDialog();
      toast(`项目「${(project && project.name) || name}」已创建。`);
      if (project && project.id) {
        if (!state.projects.some((p) => p.id === project.id)) state.projects = [project, ...state.projects];
        state.projectsLoaded = true;
        selectProject(project.id);
        loadProjects({ silent: true });
      } else {
        await loadProjects();
      }
    } catch (err) {
      state.dialogSubmitting = false;
      if (btn) { btn.disabled = false; btn.textContent = '创建项目'; }
      showDialogError(errorText(err));
    }
  }

  // ── 事件绑定 ────────────────────────────────────────────────────────────

  function onDocumentClick(event) {
    const tab = event.target.closest && event.target.closest('[data-source-tab]');
    if (tab) { switchSourceTab(tab.getAttribute('data-source-tab')); return; }
    const target = event.target.closest && event.target.closest('[data-action]');
    if (!target) return;
    const action = target.getAttribute('data-action');
    if (action === 'open-new-project') { openNewProjectDialog(); }
    else if (action === 'close-dialog') { closeNewProjectDialog(); }
    else if (action === 'retry-error') {
      const scope = target.getAttribute('data-scope');
      const entry = state.errors[scope];
      if (entry && typeof entry.retry === 'function') { clearError(scope); entry.retry(); }
    } else if (action === 'dismiss-error') {
      clearError(target.getAttribute('data-scope'));
    } else if (action === 'copy') {
      const text = target.getAttribute('data-copy') || '';
      copyText(text).then((ok) => { if (ok) { toast('已复制到剪贴板。'); } else { toast('复制失败，请手动选择文本复制。', 'error'); } });
    } else if (action === 'select-project') {
      selectProject(target.getAttribute('data-project-id'));
    } else if (action === 'submit-source') {
      submitSource();
    } else if (action === 'inspect-source') {
      inspectSource();
    } else if (action === 'select-source-preset') {
      selectSourcePreset(target.getAttribute('data-preset-name') || '');
    } else if (action === 'select-source-config') {
      selectSourceConfig(target.getAttribute('data-config-name') || '');
    } else if (action === 'submit-requirements') {
      submitRequirements();
    } else if (action === 'submit-evidence') {
      submitEvidence();
    } else if (action === 'activate-evidence') {
      activateEvidence(target.getAttribute('data-evidence-id'));
    } else if (action === 'activate-snapshot') {
      activateSnapshot(target.getAttribute('data-snapshot-id'));
    } else if (action === 'compare-diff') {
      compareDiff();
    } else if (action === 'coverage-view') {
      event.preventDefault();
      if (state.coverage.loading) return;
      const view = target.getAttribute('data-view') || 'all';
      if (view !== state.coverage.view) coverageSet({ view });
    } else if (action === 'coverage-search') {
      event.preventDefault();
      if (state.coverage.loading) return;
      coverageApplySearch();
    } else if (action === 'coverage-clear') {
      event.preventDefault();
      if (state.coverage.loading) return;
      coverageSet({ view: 'all', query: '', level: '' });
    } else if (action === 'coverage-prev') {
      if (state.coverage.loading) return;
      coverageGoPage(-1);
    } else if (action === 'coverage-next') {
      if (state.coverage.loading) return;
      coverageGoPage(1);
    } else if (action === 'coverage-retry') {
      const cov = state.coverage;
      if (cov.loading) return;
      cov.error = null; cov.data = null; cov.loaded = null;
      loadCoverage();
    } else if (action === 'dismiss-toast') {
      const t = target.closest('.toast'); removeToast(t);
    }
  }

  function onDocumentChange(event) {
    const t = event.target;
    if (!t) return;
    if (t.id === 'source-archive') onSourceFileChange(t);
    else if (t.dataset && t.dataset.reqRole) onReqFileChange(t.dataset.reqRole, t);
    else if (t.id === 'evidence-source') { state.selection.sourceId = t.value || null; syncButtons(); }
    else if (t.id === 'evidence-snapshot') { state.selection.snapshotId = t.value || null; syncButtons(); }
    else if (t.id === 'diff-from') { state.diff.fromId = t.value || null; }
    else if (t.id === 'diff-to') { state.diff.toId = t.value || null; }
    else if (t.id === 'coverage-level') { if (!state.coverage.loading) coverageSet({ level: t.value || '' }); }
    else if (t.id === 'coverage-evidence') { if (!state.coverage.loading && t.value) coverageSet({ evidenceId: t.value }); }
    else if (t.dataset && t.dataset.reviewBaseline) {
      const eid = t.dataset.reviewBaseline;
      const baseline = t.value || '';
      state.reviewBase[eid] = baseline || null;
      updateReviewPackageLink(eid, baseline);
    }
  }

  function onDocumentKeydown(event) {
    const t = event.target;
    if (t && t.id === 'coverage-q' && event.key === 'Enter') {
      event.preventDefault();
      if (!state.coverage.loading) coverageApplySearch();
      return;
    }
    if (t && t.getAttribute && t.getAttribute('role') === 'tab' && t.hasAttribute('data-source-tab')) {
      const tabs = Array.from(document.querySelectorAll('[data-source-tab]'));
      const idx = tabs.indexOf(t);
      let next = null;
      if (event.key === 'ArrowRight') next = tabs[(idx + 1) % tabs.length];
      else if (event.key === 'ArrowLeft') next = tabs[(idx - 1 + tabs.length) % tabs.length];
      else if (event.key === 'Home') next = tabs[0];
      else if (event.key === 'End') next = tabs[tabs.length - 1];
      if (next) { event.preventDefault(); switchSourceTab(next.getAttribute('data-source-tab'), { focus: true }); }
    }
  }

  function onDocumentInput(event) {
    const t = event.target;
    if (!t || !t.id) return;
    if (t.id === 'source-path') {
      invalidateSourceInspection({ clearFields: true });
      if (state.errors.source) clearError('source');
    } else if (t.id === 'source-preset') {
      onSourcePresetInput(t);
    } else if (t.id === 'source-config-name') {
      syncSourceConfigOptions();
      if (state.errors.source) clearError('source');
    }
  }

  function bindEvents() {
    document.addEventListener('click', onDocumentClick);
    document.addEventListener('change', onDocumentChange);
    document.addEventListener('input', onDocumentInput);
    document.addEventListener('keydown', onDocumentKeydown);
    const form = $('new-project-form');
    if (form) form.addEventListener('submit', submitNewProject);
    document.addEventListener('submit', (event) => {
      if (event.target && event.target.id === 'coverage-search-form') {
        event.preventDefault();
        if (!state.coverage.loading) coverageApplySearch();
      }
    });
    const dlg = $('new-project-dialog');
    if (dlg) dlg.addEventListener('click', (e) => { if (e.target === dlg) closeNewProjectDialog(); });

    const dz = $('source-dropzone');
    if (dz) {
      ['dragenter', 'dragover'].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add('is-dragover'); }));
      ['dragleave', 'dragend'].forEach((ev) => dz.addEventListener(ev, () => dz.classList.remove('is-dragover')));
      dz.addEventListener('drop', (e) => {
        e.preventDefault();
        dz.classList.remove('is-dragover');
        const files = e.dataTransfer && e.dataTransfer.files;
        const input = $('source-archive');
        if (files && files.length && input) {
          try { input.files = files; } catch (err) { /* 某些浏览器不允许直接赋值 */ }
          onSourceFileChange(input);
        }
      });
    }

    document.addEventListener('visibilitychange', () => {
      if (document.hidden) { stopPoll(); }
      else if (state.tracked.size) { schedulePoll(); refreshDetailSilent(); }
    });
    window.addEventListener('pagehide', stopPoll);
    window.addEventListener('beforeunload', stopPoll);
    window.addEventListener('hashchange', () => {
      const id = parseHash();
      if (id && id !== state.selectedId && state.projects.some((p) => p.id === id)) selectProject(id);
    });
  }

  function init() {
    bindEvents();
    switchSourceTab('upload');
    renderSourceInspection();
    syncSourceInspectButton();
    renderErrors();
    renderApp();
    loadProjects();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
