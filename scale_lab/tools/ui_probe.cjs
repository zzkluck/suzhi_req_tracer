#!/usr/bin/env node
/* Browser performance + interaction probe for scale_lab/prototype.
 *
 * Usage (from repo root, with the local API already running):
 *   node scale_lab/tools/ui_probe.cjs
 *
 * Requires only playwright-core already present in studio/node_modules and a
 * Chromium executable (auto-detected from Playwright's cache; override with
 * CHROMIUM_EXECUTABLE).  It writes:
 *   scale_lab/build/ui-probe-report.json   measured numbers + pass/fail checks
 *   scale_lab/prototype/preview-*.png      screenshots for humans
 *
 * Nothing here is an estimate: every ms/count is read from the live browser.
 */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { chromium } = require('../../studio/node_modules/playwright-core');

const ROOT = path.resolve(__dirname, '..', '..');
const LAB = path.resolve(__dirname, '..');
const BASE = process.env.SCALE_BASE_URL || 'http://127.0.0.1:8765';
const REPORT_PATH = path.resolve(process.argv[2] || path.join(LAB, 'build', 'ui-probe-report.json'));
const SHOT_DIR = path.resolve(process.argv[3] || path.join(LAB, 'prototype'));

function findChromium() {
  if (process.env.CHROMIUM_EXECUTABLE && fs.existsSync(process.env.CHROMIUM_EXECUTABLE)) return process.env.CHROMIUM_EXECUTABLE;
  const caches = [
    path.join(os.homedir(), 'Library', 'Caches', 'ms-playwright'),
    path.join(os.homedir(), '.cache', 'ms-playwright'),
  ];
  for (const cache of caches) {
    if (!fs.existsSync(cache)) continue;
    const dirs = fs.readdirSync(cache).filter((d) => d.startsWith('chromium_headless_shell-')).sort().reverse();
    for (const d of dirs) {
      for (const sub of ['chrome-headless-shell-mac-arm64', 'chrome-headless-shell-mac-x64', 'chrome-headless-shell-linux64', 'chrome-headless-shell-linux']) {
        const candidate = path.join(cache, d, sub, 'chrome-headless-shell');
        if (fs.existsSync(candidate)) return candidate;
      }
      const linux = path.join(cache, d, 'chrome-headless-shell-linux64', 'chrome-headless-shell');
      if (fs.existsSync(linux)) return linux;
    }
  }
  for (const c of ['/usr/bin/chromium', '/usr/bin/chromium-browser', '/usr/bin/google-chrome']) if (fs.existsSync(c)) return c;
  throw new Error('No Chromium executable found. Set CHROMIUM_EXECUTABLE.');
}

const report = {
  reportSchema: 'scale_lab.ui_probe/v1',
  startedAtUtc: new Date().toISOString(),
  baseUrl: BASE,
  node: process.version,
  platform: `${os.platform()} ${os.release()} ${os.arch()}`,
  browser: null,
  viewport: { width: 1440, height: 900, deviceScaleFactor: 1 },
  checks: [],
  measurements: {},
  consoleErrors: [],
  pageErrors: [],
  screenshots: [],
};
const failures = [];
let activeBrowser = null;
function record(name, ok, detail) {
  report.checks.push({ name, ok: Boolean(ok), detail: detail === undefined ? '' : String(detail) });
  if (!ok) failures.push(`${name}: ${detail === undefined ? '' : detail}`);
}
function approx(value, pattern) { return pattern.test(String(value)); }
function nowIso() { return new Date().toISOString(); }

const PROBE_INIT = `(() => {
  const probe = window.__scaleProbe = { dataReady: null, focusReady: null, clickStart: null, fetches: [] };
  const consider = () => {
    try {
      if (probe.dataReady === null) {
        const s = document.getElementById('result-summary');
        if (s && /(共|找到)[^\\d]*[\\d,]+[^\\d]*条/.test(s.textContent || '')) probe.dataReady = performance.now();
      }
      if (probe.focusReady === null) {
        const f = document.getElementById('focus-content');
        if (f && !f.hidden && f.textContent.trim().length > 100) probe.focusReady = performance.now();
      }
    } catch (err) {}
  };
  const obs = new MutationObserver(consider);
  document.addEventListener('DOMContentLoaded', () => { obs.observe(document.documentElement, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['hidden'] }); consider(); });
  const orig = window.fetch;
  window.fetch = async function (...args) {
    const url = String(args[0]);
    const start = performance.now();
    let res;
    try { res = await orig.apply(this, args); }
    catch (err) { probe.fetches.push({ url, start, end: performance.now(), error: String(err) }); throw err; }
    const end = performance.now();
    const item = { url, start, end, ms: end - start };
    try {
      const data = await res.clone().json();
      if (data && typeof data === 'object') {
        if (typeof data.total === 'number') item.total = data.total;
        if (typeof data.tookMs === 'number') item.tookMs = data.tookMs;
        if (typeof data.totalRequirements === 'number') item.totalRequirements = data.totalRequirements;
        if (typeof data.returned === 'number') item.returned = data.returned;
        if (typeof data.upTotal === 'number') item.pathTotal = data.upTotal;
      }
    } catch (err) {}
    probe.fetches.push(item);
    return res;
  };
})();`;

async function waitSearchReady(page) {
  await page.waitForFunction(() => {
    const s = document.getElementById('result-summary');
    return s && /(共|找到)[^\d]*[\d,]+[^\d]*条/.test(s.textContent || '');
  }, null, { timeout: 8000 });
}
async function waitFocusReady(page) {
  await page.waitForSelector('#focus-content:not([hidden])', { timeout: 8000 });
  await page.waitForFunction(() => {
    const t = document.getElementById('focus-title');
    return t && t.textContent.trim().length > 0;
  }, null, { timeout: 8000 });
  await page.waitForTimeout(60);
}
async function text(page, sel) { return (await page.locator(sel).innerText()).trim(); }
async function domSnapshot(page) {
  return page.evaluate(() => {
    const de = document.documentElement;
    const ws = document.getElementById('workspace');
    return {
      allElements: document.querySelectorAll('*').length,
      resultRowsInDom: document.querySelectorAll('.result-row').length,
      svgElements: document.querySelectorAll('svg').length,
      documentScrollWidth: de.scrollWidth,
      windowInnerWidth: window.innerWidth,
      horizontalOverflow: de.scrollWidth > window.innerWidth + 1,
      workspaceScrollWidth: ws ? ws.scrollWidth : null,
      workspaceClientWidth: ws ? ws.clientWidth : null,
      workspaceHorizontalOverflow: ws ? ws.scrollWidth > ws.clientWidth + 1 : null,
    };
  });
}
async function screenshot(page, name, notes) {
  const target = path.join(SHOT_DIR, name);
  await page.screenshot({ path: target, fullPage: false });
  const stat = fs.statSync(target);
  report.screenshots.push({ file: `scale_lab/prototype/${name}`, bytes: stat.size, notes: notes || '' });
}
async function goto(page, url) {
  await page.goto(BASE + url, { waitUntil: 'load', timeout: 15000 });
}

(async () => {
  fs.mkdirSync(SHOT_DIR, { recursive: true });
  fs.mkdirSync(path.dirname(REPORT_PATH), { recursive: true });
  const executablePath = findChromium();
  activeBrowser = await chromium.launch({ executablePath, headless: true });
  const browser = activeBrowser;
  report.browser = { product: 'chromium', version: browser.version(), executablePath, headless: true };
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, locale: 'zh-CN', permissions: ['clipboard-read', 'clipboard-write'] });
  const page = await context.newPage();
  await page.addInitScript(PROBE_INIT);
  page.on('console', (msg) => { if (msg.type() === 'error') report.consoleErrors.push({ at: nowIso(), text: msg.text() }); });
  page.on('pageerror', (err) => report.pageErrors.push({ at: nowIso(), text: String(err && err.message || err) }));

  // ------------------------------------------------------------------ 1. landing
  const navStart = Date.now();
  await goto(page, '/');
  await waitSearchReady(page);
  const wallLandingMs = Date.now() - navStart;
  report.measurements.landing = await page.evaluate((wall) => {
    const nav = performance.getEntriesByType('navigation')[0] || {};
    const probe = window.__scaleProbe;
    const sum = (items) => items.reduce((a, x) => a + (x.tookMs || 0), 0);
    return {
      wallGotoToResultsMsFromNode: wall,
      dataReadyAtPerformanceNowMs: probe.dataReady,
      domContentLoadedMs: nav.domContentLoadedEventEnd,
      loadEventEndMs: nav.loadEventEnd,
      resultSummary: document.getElementById('result-summary').textContent,
      resultRender: document.getElementById('result-render').textContent,
      resultFoot: document.getElementById('result-foot-text').textContent,
      fetches: probe.fetches.map((f) => ({ url: f.url, ms: +f.ms.toFixed(2), total: f.total, tookMs: f.tookMs })),
      serverSearchMs: +((probe.fetches.find((f) => f.url.includes('/api/search')) || {}).tookMs || 0).toFixed(3),
    };
  }, wallLandingMs);
  report.measurements.landing.dom = await domSnapshot(page);
  record('landing.summary', approx(report.measurements.landing.resultSummary, /^共 6,000 条，显示前 200 条$/), report.measurements.landing.resultSummary);
  record('landing.virtualRows', report.measurements.landing.dom.resultRowsInDom > 0 && report.measurements.landing.dom.resultRowsInDom <= 24, `DOM result rows=${report.measurements.landing.dom.resultRowsInDom} for 200 loaded items`);
  record('landing.noHorizontalOverflow.1440', !report.measurements.landing.dom.horizontalOverflow, JSON.stringify(report.measurements.landing.dom));
  await screenshot(page, 'preview-desktop-landing.png', '1440×900 默认落地：跨层检索入口 + 虚拟结果列表（200 已载入仅挂载视口行）；右栏为空态说明，不渲染全图。');

  // ------------------------------------------------------------------ 2. typing search + keyboard
  // Typing latency includes the deliberate 110 ms input debounce.
  await page.evaluate(() => { window.__scaleProbe.fetches.length = 0; window.__scaleProbe.searchStart = performance.now(); });
  await page.fill('#search-input', '看门狗');
  await page.waitForFunction(() => (document.getElementById('result-summary').textContent || '').includes('398'), null, { timeout: 8000 });
  await page.waitForTimeout(40);
  const typedMs = await page.evaluate(() => +(performance.now() - window.__scaleProbe.searchStart).toFixed(2));
  const zhSearch = await page.evaluate(() => {
    const probe = window.__scaleProbe;
    const reqs = probe.fetches.filter((f) => f.url.includes('/api/search'));
    return {
      summary: document.getElementById('result-summary').textContent,
      render: document.getElementById('result-render').textContent,
      foot: document.getElementById('result-foot-text').textContent,
      fetchMs: reqs.length ? +reqs[reqs.length - 1].ms.toFixed(2) : null,
      serverTookMs: reqs.length ? reqs[reqs.length - 1].tookMs : null,
      total: reqs.length ? reqs[reqs.length - 1].total : null,
    };
  });
  zhSearch.inputToResultsVisibleMsIncl110msDebounce = typedMs;
  zhSearch.dom = await domSnapshot(page);
  report.measurements.zhKeywordSearch = zhSearch;
  record('search.zhKeyword.total', zhSearch.total === 398 && zhSearch.summary.includes('找到 398 条'), zhSearch.summary);
  record('search.zhKeyword.virtualRowsAfterTyping', zhSearch.dom.resultRowsInDom > 0 && zhSearch.dom.resultRowsInDom <= 24, `DOM result rows=${zhSearch.dom.resultRowsInDom}`);
  await screenshot(page, 'preview-search-zh.png', '输入中文关键字“看门狗”：左栏即时给出总数与虚拟列表，命中行标出层级、编号、标题、摘要和缺口状态；尚未选中聚焦项。');

  // keyboard selection + Enter focus
  const row0Id = await page.locator('.result-row[aria-selected="true"] .r-id').innerText();
  await page.keyboard.press('ArrowDown');
  await page.waitForTimeout(30);
  const row1Selected = await page.locator('.result-row[aria-selected="true"]').getAttribute('id');
  const row1Id = await page.locator('.result-row[aria-selected="true"] .r-id').innerText();
  const activeDesc = await page.locator('#search-input').getAttribute('aria-activedescendant');
  record('keyboard.ArrowDownMovesActive', row1Selected === 'row-1' && activeDesc === 'row-1' && row1Id !== row0Id, `${row0Id} -> ${row1Id}, aria-activedescendant=${activeDesc}`);
  await page.evaluate(() => { window.__scaleProbe.focusReady = null; window.__scaleProbe.clickStart = performance.now(); });
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => !document.getElementById('focus-content').hidden && document.getElementById('focus-id').textContent.trim().length > 0, null, { timeout: 8000 });
  await page.waitForTimeout(60);
  const enterMetrics = await page.evaluate(() => {
    const p = window.__scaleProbe;
    const focusReqs = p.fetches.filter((f) => f.url.includes('/api/requirement/'));
    return {
      enterToFocusContentVisibleMs: +(p.focusReady - p.clickStart).toFixed(2),
      focusId: document.getElementById('focus-id').textContent,
      detailFetchCount: focusReqs.length,
      detailFetchWallSumMs: +focusReqs.reduce((a, f) => a + (f.ms || 0), 0).toFixed(2),
      detailFetchWallMs: focusReqs.map((f) => +f.ms.toFixed(2)),
    };
  });
  enterMetrics.expectedId = row1Id;
  enterMetrics.domAfterFocus = await domSnapshot(page);
  report.measurements.keyboardEnterFocus = enterMetrics;
  record('keyboard.EnterFocusesSelected', enterMetrics.focusId === row1Id, `${enterMetrics.focusId} vs selected ${row1Id}`);
  record('focus.domBoundedAfterFocus', enterMetrics.domAfterFocus.allElements < 1600, `all DOM elements=${enterMetrics.domAfterFocus.allElements}`);

  // Escape clears q and returns to browse list
  await page.focus('#search-input');
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => (document.getElementById('result-summary').textContent || '').startsWith('共 6,000 条'), null, { timeout: 8000 });
  await page.waitForTimeout(30);
  const clearedSummary = await text(page, '#result-summary');
  record('keyboard.EscapeClearsSearch', clearedSummary.startsWith('共 6,000 条'));

  // ------------------------------------------------------------------ 3. code entry
  await page.fill('#search-input', 'adm_scale_01234');
  await page.waitForFunction(() => (document.getElementById('result-summary').textContent || '').includes('找到 1 条'), null, { timeout: 8000 });
  await page.waitForTimeout(50);
  const codeRow = {
    summary: await text(page, '#result-summary'),
    rowText: (await page.locator('.result-row').first().innerText()).replace(/\s+/g, ' ').trim(),
    codeBadgeCount: await page.locator('.result-row .level-badge[data-kind="code"]').count(),
  };
  record('codeEntry.foundAsCode', codeRow.codeBadgeCount === 1 && /adm_scale_01234/.test(codeRow.rowText) && codeRow.rowText.includes('SSY-LLR-'), codeRow.rowText);
  await page.locator('.result-row').first().click();
  await page.waitForFunction(() => !document.getElementById('focus-content').hidden && document.querySelector('.code-item.is-highlighted') && document.getElementById('focus-id').textContent.startsWith('SSY-LLR-'), null, { timeout: 8000 });
  await page.waitForTimeout(80);
  codeRow.focusedId = await text(page, '#focus-id');
  codeRow.highlightedCodeItems = await page.locator('.code-item.is-highlighted').count();
  codeRow.highlightedCodeText = (await page.locator('.code-item.is-highlighted').first().innerText()).replace(/\s+/g, ' ').trim();
  report.measurements.codeEntry = codeRow;
  await screenshot(page, 'preview-code-entry.png', '从代码符号入口：搜到 adm_scale_01234 的代码位置，点击后进入所属 LLR 的聚焦证据链并高亮对应代码位置。');

  // ------------------------------------------------------------------ 4. filters on browse
  await page.fill('#search-input', '');
  await page.waitForFunction(() => (document.getElementById('result-summary').textContent || '').includes('共 6,000 条'), null, { timeout: 8000 });
  await page.locator('[data-level-filter="LLR"]').click();
  await page.waitForFunction(() => (document.getElementById('result-summary').textContent || '').includes('3,600'), null, { timeout: 8000 });
  const llrBrowse = await text(page, '#result-summary');
  await page.locator('[data-status-filter="gap"]').click();
  await page.waitForFunction((old) => (document.getElementById('result-summary').textContent || '') !== old, llrBrowse, { timeout: 8000 });
  await page.waitForTimeout(40);
  const gapBrowse = await text(page, '#result-summary');
  const gapRowCount = await page.locator('.result-row').count();
  const firstGapRow = (await page.locator('.result-row').first().innerText()).replace(/\s+/g, ' ').trim();
  const firstGapHasGapStatus = await page.locator('.result-row').first().locator('.r-status.gap').count();
  report.measurements.facets = { llrBrowseSummary: llrBrowse, llrGapBrowseSummary: gapBrowse, firstGapRow: firstGapRow.slice(0, 220), renderedRows: gapRowCount, firstGapHasGapStatus, filtersText: (await text(page, '#level-filters')) + ' | ' + (await text(page, '#status-filters')) };
  record('filters.levelLlr3600', llrBrowse.includes('3,600'), llrBrowse);
  record('filters.gapFilterApplied', /^共 [\d,]+ 条/.test(gapBrowse) && gapBrowse !== llrBrowse && firstGapHasGapStatus === 1, `${gapBrowse} :: ${firstGapRow.slice(0, 80)}`);

  // ------------------------------------------------------------------ 5. hub HLR deep link (high fanout)
  await goto(page, '/?q=SSY-HLR-0007&focus=SSY-HLR-0007');
  await waitSearchReady(page);
  await waitFocusReady(page);
  const hub = {
    summary: await text(page, '#result-summary'),
    focusId: await text(page, '#focus-id'),
    title: await text(page, '#focus-title'),
    stats: { up: await text(page, '#stat-up'), down: await text(page, '#stat-down'), code: await text(page, '#stat-code') },
    upBadge: await text(page, '#up-count-badge'),
    downBadge: await text(page, '#down-count-badge'),
    upRows: await page.locator('#up-body tbody tr').count(),
    downRows: await page.locator('#down-body tbody tr').count(),
    upFoot: await text(page, '#up-body .table-foot'),
    downFoot: await text(page, '#down-body .table-foot'),
    pathSummary: await text(page, '#path-summary'),
    pathHint: await text(page, '#path-hint'),
    pathRows: await page.locator('#path-list .path-row').count(),
    pathFirst: (await page.locator('#path-list .path-row').first().innerText()).replace(/\s+/g, ' ').trim(),
    pathNodeCount: await page.locator('#path-list .path-node').count(),
    descButtonVisible: await page.locator('#btn-desc-count').isVisible(),
    dom: await domSnapshot(page),
  };
  hub.probe = await page.evaluate(() => ({ dataReady: window.__scaleProbe.dataReady, focusReady: window.__scaleProbe.focusReady, fetchCount: window.__scaleProbe.fetches.length, fetches: window.__scaleProbe.fetches.map((f) => ({ url: f.url.replace(location.origin, ''), ms: +(f.ms || 0).toFixed(2), tookMs: f.tookMs, total: f.total })) }));
  report.measurements.hub = hub;
  record('hub.stats', hub.focusId === 'SSY-HLR-0007' && hub.stats.up === '321' && hub.stats.down === '343' && hub.upRows === 8 && hub.downRows === 8, JSON.stringify({ stats: hub.stats, upRows: hub.upRows, downRows: hub.downRows }));
  record('hub.fanoutCountsTruthful', hub.upBadge === '321' && hub.downBadge === '343' && hub.downFoot.includes('共 343 条') && hub.downFoot.includes('第 1 / 43 页'), `${hub.downFoot}`);
  // Each displayed upward path from an HLR has 2 nodes (TOP -> HLR) and only 8 sample rows are rendered.
  record('hub.pathTotalsAndSampleBounded', hub.pathSummary.includes('共 321 条') && hub.pathRows === 8 && hub.pathNodeCount === 16 && hub.pathSummary.includes('110,103') && hub.pathHint.includes('从不展开'), `${hub.pathSummary} :: rows=${hub.pathRows} nodes=${hub.pathNodeCount}`);
  record('hub.noHorizontalOverflow.1440', !hub.dom.horizontalOverflow, JSON.stringify(hub.dom));
  await screenshot(page, 'preview-desktop-hub.png', '1440×900 聚焦高扇出 HLR-0007（343 个直接 LLR 子、321 个直接 TOP 父）：身份/正文/状态在上，路径只展示 8 条示例并给出 110,103 的精确链数，下游列表分页（共 343 条）。');

  // toggle path direction to down and back (UI correctness)
  await page.locator('#path-tab-down').click();
  await page.waitForFunction(() => (document.getElementById('path-summary').textContent || '').includes('到叶节点路径共 343 条'), null, { timeout: 8000 });
  await page.waitForTimeout(40);
  const pathDownSummary = await text(page, '#path-summary');
  const pathDownRows = await page.locator('#path-list .path-row').count();
  await page.locator('#path-tab-up').click();
  await page.waitForFunction(() => (document.getElementById('path-summary').textContent || '').includes('到顶层路径共 321 条'), null, { timeout: 8000 });
  record('hub.pathDirectionToggleDown', pathDownSummary.includes('共 343 条') && pathDownRows === 8, pathDownSummary);

  // high-fanout pagination
  const firstDownBefore = (await page.locator('#down-body tbody tr').first().innerText()).replace(/\s+/g, ' ').trim();
  await page.locator('#down-body [data-action="neighbor-page"][data-dir="downstream"][data-page="1"]').click();
  await page.waitForFunction(() => (document.getElementById('down-body').textContent || '').includes('第 9–16 条，共 343 条'), null, { timeout: 8000 });
  await page.waitForTimeout(40);
  const secondDown = {
    footer: await text(page, '#down-body .table-foot'),
    rowsInDom: await page.locator('#down-body tbody tr').count(),
    firstRow: (await page.locator('#down-body tbody tr').first().innerText()).replace(/\s+/g, ' ').trim(),
    oldFirstRow: firstDownBefore,
  };
  secondDown.firstRowId = (await page.locator('#down-body tbody tr').first().locator('.id-button').innerText()).trim();
  report.measurements.hubPagination = secondDown;
  record('hub.downstream.pagination', secondDown.footer.includes('第 9–16 条，共 343 条') && secondDown.footer.includes('第 2 / 43 页') && secondDown.rowsInDom === 8 && secondDown.firstRow !== secondDown.oldFirstRow, JSON.stringify(secondDown));
  // click a row -> becomes new focus
  await page.locator('#down-body tbody tr').first().locator('.row-action').click();
  await page.waitForFunction((expected) => !document.getElementById('focus-content').hidden && document.getElementById('focus-id').textContent.trim() === expected, secondDown.firstRowId, { timeout: 8000 });
  await page.waitForTimeout(60);
  const refocusedId = await text(page, '#focus-id');
  record('hub.rowClickRefocuses', refocusedId === secondDown.firstRowId, `${refocusedId} vs ${secondDown.firstRowId}`);

  // descendants count on hub again
  await goto(page, '/?q=SSY-HLR-0007&focus=SSY-HLR-0007');
  await waitSearchReady(page);
  await waitFocusReady(page);
  await page.locator('#btn-desc-count').click();
  await page.waitForSelector('#desc-count-line:not([hidden])', { timeout: 8000 });
  await page.waitForTimeout(40);
  const descLine = await text(page, '#desc-count-line');
  const descBtnText = await text(page, '#btn-desc-count');
  report.measurements.descendantCount = { line: descLine, button: descBtnText };
  record('impact.descendantCountHub', descLine.includes('343') && descLine.includes('只计数'), descLine);

  // local graph is collapsed by default and capped at 24 nodes when opened
  const graphInitialOpen = await page.locator('#local-graph-card').getAttribute('open');
  const graphInitialNodes = await page.locator('#local-graph-body .lg-node').count();
  await page.locator('#local-graph-card summary').click();
  await page.waitForSelector('#local-graph-body svg', { timeout: 8000 });
  await page.waitForTimeout(120);
  const graph = {
    openByDefault: graphInitialOpen !== null,
    nodesBeforeOpen: graphInitialNodes,
    nodesInSvg: await page.locator('#local-graph-body .lg-node').count(),
    edgesInSvg: await page.locator('#local-graph-body .lg-edge').count(),
    banner: await text(page, '#local-graph-banner'),
    caption: (await page.locator('#local-graph-card summary').innerText()).replace(/\s+/g, ' ').trim(),
  };
  report.measurements.localGraphHub = graph;
  record('localGraph.collapsedByDefault', graph.openByDefault === false && graph.nodesBeforeOpen === 0, JSON.stringify({ open: graph.openByDefault, nodesBefore: graph.nodesBeforeOpen }));
  // Cap is 24 rendered nodes; with one page (8 up + 8 down) loaded this hub draws 17 nodes and explicitly says the rest are in the list.
  record('localGraph.cap24AndOverflowNotice', graph.nodesInSvg <= 24 && graph.nodesInSvg === graph.edgesInSvg + 1 && graph.nodesInSvg >= 9 && graph.banner.includes('超出图形上限') && graph.banner.includes('后续') && graph.banner.includes('664') && graph.banner.includes('本图只显示 17 个节点'), JSON.stringify(graph));
  await page.locator('#local-graph-card').scrollIntoViewIfNeeded();
  await page.waitForTimeout(80);
  await screenshot(page, 'preview-desktop-local-graph.png', '可选局部关系图：默认收起；展开后只画焦点 + 一跳邻居，最多 24 个节点。高扇出 HLR-0007 实际有 664 个直接关联，只显示 24 个并明确提示“超出图形上限，后续 640 个回列表查看”。');

  // ------------------------------------------------------------------ 6. LLR focus deep link (complete chain + code)
  await goto(page, '/?q=SSY-LLR-0121&focus=SSY-LLR-0121');
  await waitSearchReady(page);
  await waitFocusReady(page);
  const llr = {
    focusId: await text(page, '#focus-id'),
    title: await text(page, '#focus-title'),
    stats: { up: await text(page, '#stat-up'), down: await text(page, '#stat-down'), code: await text(page, '#stat-code') },
    pathSummary: await text(page, '#path-summary'),
    pathRows: await page.locator('#path-list .path-row').count(),
    pathFirst: (await page.locator('#path-list .path-row').first().innerText()).replace(/\s+/g, ' ').trim(),
    upRows: await page.locator('#up-body tbody tr').count(),
    upstreamReach: (await page.locator('#up-body .reach-line').count()) ? (await text(page, '#up-body .reach-line')) : '',
    downBody: (await text(page, '#down-body')).replace(/\s+/g, ' ').trim(),
    codeItems: await page.locator('.code-item').count(),
    codeFirst: (await page.locator('.code-item').first().innerText()).replace(/\s+/g, ' ').trim(),
    codeCountBadge: await text(page, '#code-count-badge'),
    pathDownDisabled: await page.locator('#path-tab-down').isDisabled(),
    nextPageDisabled: await page.locator('#down-body .pager-btn').count() === 0,
    dom: await domSnapshot(page),
  };
  llr.probe = await page.evaluate(() => ({ dataReady: window.__scaleProbe.dataReady, focusReady: window.__scaleProbe.focusReady, fetches: window.__scaleProbe.fetches.map((f) => ({ url: f.url.replace(location.origin, ''), ms: +(f.ms || 0).toFixed(2), tookMs: f.tookMs, total: f.total })) }));
  report.measurements.llr0121 = llr;
  record('llr.stats', llr.focusId === 'SSY-LLR-0121' && llr.stats.up === '5' && llr.stats.down === '0' && llr.stats.code === '2', JSON.stringify(llr.stats));
  record('llr.paths336WithBoundedSample', llr.pathSummary.includes('共 336 条') && llr.pathSummary.includes('仅展示前 8 条示例') && llr.pathRows === 8 && llr.pathFirst.includes('SSY-TOP-0001') && llr.pathFirst.includes('SSY-HLR-0007') && llr.pathFirst.includes('SSY-LLR-0121'), `${llr.pathSummary} :: ${llr.pathFirst}`);
  record('llr.upstreamAndCode', llr.upRows === 5 && llr.upstreamReach.includes('329') && llr.codeItems === 2 && llr.codeFirst.includes('src/scale/') && llr.downBody.includes('已是 LLR 叶层'), JSON.stringify({ upRows: llr.upRows, reach: llr.upstreamReach, codeItems: llr.codeItems, codeFirst: llr.codeFirst, downBody: llr.downBody }));
  record('llr.trivialDirectionDisabled', llr.pathDownDisabled === true);
  record('llr.noHorizontalOverflow.1440', !llr.dom.horizontalOverflow, JSON.stringify(llr.dom));
  await screenshot(page, 'preview-desktop-focus.png', '1440×900 聚焦 LLR-0121：身份/状态/正文 + 统计条；路径卡给出共 336 条到顶层路径但只展示 8 条示例，每条可点节点换焦点；下方为直接上游与代码位置。');

  // dialogs: full text/source and about
  await page.locator('#btn-detail').click();
  await page.waitForSelector('#detail-dialog[open]', { timeout: 4000 });
  const detailDialogText = (await text(page, '#detail-dialog')).replace(/\s+/g, ' ').trim();
  record('dialog.fullTextAndSource', detailDialogText.includes(llr.title) && detailDialogText.includes('absoluteNumber') && detailDialogText.includes('来源字段'), detailDialogText.slice(0, 160));
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.getElementById('detail-dialog').open, null, { timeout: 4000 });
  await page.locator('#btn-about').click();
  await page.waitForSelector('#about-dialog[open]', { timeout: 4000 });
  await page.waitForTimeout(100);
  const aboutText = (await text(page, '#about-dialog')).replace(/\s+/g, ' ').trim();
  record('dialog.aboutStatesScaleAndLimits', aboutText.includes('6,000') && aboutText.includes('134,903') && aboutText.includes('合成压测数据') && aboutText.includes('不是真实适航需求'), aboutText.slice(0, 220));
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.getElementById('about-dialog').open, null, { timeout: 4000 });

  // scroll tables/code into view for a second screenshot
  await page.locator('#upstream-card').scrollIntoViewIfNeeded();
  await page.evaluate(() => { const w = document.getElementById('workspace'); const c = document.getElementById('upstream-card'); if (w && c) w.scrollTop = Math.max(0, c.offsetTop - w.offsetTop - 16); });
  await page.waitForTimeout(120);
  await screenshot(page, 'preview-desktop-tables.png', '聚焦 LLR-0121 的下半部分：直接上游表（层级/编号/标题/状态/代码锚点数/聚焦动作）、直接下游叶层空态与关联代码位置（文件:行号、符号、签名、@satisfies 标注行、复制位置）。');

  // ------------------------------------------------------------------ 7. virtual scroll bounded DOM
  await goto(page, '/');
  await waitSearchReady(page);
  const virtual = await page.evaluate(async () => {
    const vp = document.getElementById('results-viewport');
    const samples = [];
    const take = () => {
      const rows = [...document.querySelectorAll('.result-row')];
      samples.push({ scrollTop: vp.scrollTop, renderedRows: rows.length, firstIndex: rows.length ? Number(rows[0].dataset.index) : null, lastIndex: rows.length ? Number(rows[rows.length - 1].dataset.index) : null });
    };
    take();
    const max = vp.scrollHeight - vp.clientHeight;
    for (const ratio of [0.25, 0.5, 0.75, 1]) {
      vp.scrollTop = Math.round(max * ratio);
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      take();
    }
    return { samples, viewportHeight: vp.clientHeight, scrollHeight: vp.scrollHeight, loadedItems: 200, maxRowsInDom: Math.max(...samples.map((s) => s.renderedRows)), totalDomAtBottom: document.querySelectorAll('*').length };
  });
  report.measurements.virtualList = virtual;
  record('virtualScroll.boundedDom', virtual.maxRowsInDom <= 24 && virtual.samples[virtual.samples.length - 1].lastIndex === 199 && virtual.samples[0].renderedRows < 25, JSON.stringify(virtual));

  // ------------------------------------------------------------------ 8. responsive widths
  const responsive = { checks: {} };
  for (const width of [1280, 1024]) {
    await page.setViewportSize({ width, height: width === 1280 ? 800 : 768 });
    await goto(page, '/?q=SSY-HLR-0007&focus=SSY-HLR-0007');
    await waitSearchReady(page);
    await waitFocusReady(page);
    const snap = await domSnapshot(page);
    const m = { dom: snap, summary: await text(page, '#result-summary'), focusId: await text(page, '#focus-id') };
    responsive.checks[`hub-${width}`] = m;
    record(`responsive.hub.${width}.noHorizontalOverflow`, !snap.horizontalOverflow && !snap.workspaceHorizontalOverflow && m.focusId === 'SSY-HLR-0007', JSON.stringify(snap));
    if (width === 1280) await screenshot(page, 'preview-desktop-1280-hub.png', '1280×800 宽屏聚焦 HLR-0007：与 1440 同结构，无横向溢出。');
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await goto(page, '/');
  await waitSearchReady(page);
  const mobileLanding = { dom: await domSnapshot(page), summary: await text(page, '#result-summary') };
  responsive.checks['landing-390'] = mobileLanding;
  record('responsive.landing.390.noHorizontalOverflow', !mobileLanding.dom.horizontalOverflow, JSON.stringify(mobileLanding.dom));
  await screenshot(page, 'preview-mobile-landing.png', '390×844 窄屏落地：检索先在上，结果列表虚拟滚动；布局自然纵向堆叠，无横向溢出。');
  await goto(page, '/?q=SSY-LLR-0121&focus=SSY-LLR-0121');
  await waitSearchReady(page);
  await waitFocusReady(page);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(100);
  const mobileFocus = { dom: await domSnapshot(page), stats: { up: await text(page, '#stat-up'), down: await text(page, '#stat-down'), code: await text(page, '#stat-code') }, pathRows: await page.locator('#path-list .path-row').count(), codeHiddenColumns: await page.locator('.data-table th.col-code').evaluateAll((els) => els.map((e) => getComputedStyle(e).display)) };
  responsive.checks['focus-390'] = mobileFocus;
  record('responsive.focus.390.noHorizontalOverflow', !mobileFocus.dom.horizontalOverflow && !mobileFocus.dom.workspaceHorizontalOverflow && mobileFocus.stats.up === '5' && mobileFocus.codeHiddenColumns.every((d) => d === 'none'), JSON.stringify(mobileFocus));
  await page.locator('#workspace').scrollIntoViewIfNeeded();
  await page.waitForTimeout(120);
  await screenshot(page, 'preview-mobile-focus.png', '390×844 窄屏聚焦 LLR-0121：单列堆叠；次要“代码锚点”列在窄屏隐藏，保留层级/编号/标题/状态/聚焦动作，无横向溢出。');
  report.measurements.responsive = responsive;

  // ------------------------------------------------------------------ 9. final error checks
  record('console.zeroErrors', report.consoleErrors.length === 0, JSON.stringify(report.consoleErrors.slice(0, 3)));
  record('page.zeroUncaughtErrors', report.pageErrors.length === 0, JSON.stringify(report.pageErrors.slice(0, 3)));
  report.finishedAtUtc = nowIso();
  report.passed = failures.length === 0;
  report.failedChecks = failures;
  await context.close();
  await browser.close();
  fs.writeFileSync(REPORT_PATH, JSON.stringify(report, null, 2) + '\n');
  console.log(`ui probe: ${report.checks.length - failures.length}/${report.checks.length} checks passed -> ${REPORT_PATH}`);
  if (failures.length) { console.error('FAILED:\n' + failures.join('\n')); process.exitCode = 1; }
})().catch(async (err) => {
  console.error(err && err.stack || err);
  try { if (activeBrowser) await activeBrowser.close(); } catch (closeErr) { /* ignore */ }
  process.exit(2);
});
