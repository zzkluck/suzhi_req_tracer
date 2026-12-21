#!/usr/bin/env node
/* Quantify the "render everything at once" four-lane panorama on the 6k fixture.
 *
 *   node scale_lab/tools/legacy_full_probe.cjs
 *
 * The legacy-full.html page is a deliberately naive stress counterpart (not the
 * product UI). It fetches the real 12 MB fixture via Playwright route interception,
 * builds 6,000 lane cards + 14,559 SVG edge paths and mounts them in one shot.
 * We report measured DOM count, parse/build/mount/forced-layout/first-frame times and
 * Chromium/JS-heap metrics. This is an apples-to-apples order-of-magnitude baseline,
 * not a benchmark of the current studio Lineage implementation.
 */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { chromium } = require('../../studio/node_modules/playwright-core');
const LAB = path.resolve(__dirname, '..');
const BASE = process.env.SCALE_BASE_URL || 'http://127.0.0.1:8765';
const FIXTURE = path.resolve(process.env.SCALE_FIXTURE || path.join(LAB, 'build', 'trace-model.extended.json'));
const REPORT = path.resolve(process.argv[2] || path.join(LAB, 'build', 'legacy-full-dom-report.json'));
const SHOT = path.resolve(process.argv[3] || path.join(LAB, 'build', 'legacy-full-dom.png'));

function findChromium() {
  if (process.env.CHROMIUM_EXECUTABLE && fs.existsSync(process.env.CHROMIUM_EXECUTABLE)) return process.env.CHROMIUM_EXECUTABLE;
  for (const cache of [path.join(os.homedir(), 'Library', 'Caches', 'ms-playwright'), path.join(os.homedir(), '.cache', 'ms-playwright')]) {
    if (!fs.existsSync(cache)) continue;
    for (const d of fs.readdirSync(cache).filter((x) => x.startsWith('chromium_headless_shell-')).sort().reverse()) {
      for (const sub of ['chrome-headless-shell-mac-arm64', 'chrome-headless-shell-mac-x64', 'chrome-headless-shell-linux64']) {
        const c = path.join(cache, d, sub, 'chrome-headless-shell');
        if (fs.existsSync(c)) return c;
      }
    }
  }
  throw new Error('No Chromium executable found; set CHROMIUM_EXECUTABLE');
}

async function metrics(cdp) {
  const { metrics: list } = await cdp.send('Performance.getMetrics');
  const out = {};
  for (const m of list) out[m.name] = m.value;
  return out;
}

(async () => {
  const browser = await chromium.launch({ executablePath: findChromium(), headless: true });
  let report = { reportSchema: 'scale_lab.legacy_full_probe/v1', startedAtUtc: new Date().toISOString(), baseUrl: BASE, fixture: FIXTURE, fixtureBytes: fs.statSync(FIXTURE).size, browser: { version: browser.version(), headless: true }, viewport: { width: 1440, height: 900 }, runs: [], note: '旧式全量需求泳道（仅三列需求、不含代码列、精简卡片）简化压力页 legacy-full.html 的实测；不是当前 studio Lineage 生产实现基准，也不是完整四列图；真实产品节点和代码列会更多，因此这是全量渲染代价的下界。' };
  try {
    for (let i = 0; i < 3; i += 1) {
      const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', (e) => errors.push(String(e.message || e)));
      page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
      await page.route('**/full-fixture.json', (route) => route.fulfill({ status: 200, contentType: 'application/json; charset=utf-8', path: FIXTURE }));
      const cdp = await context.newCDPSession(page);
      await cdp.send('Performance.enable');
      const t0 = Date.now();
      await page.goto(BASE + '/legacy-full.html', { waitUntil: 'load', timeout: 120000 });
      await page.waitForFunction(() => window.__legacyBench && window.__legacyBench.done === true, null, { timeout: 180000 });
      const wallGotoToDoneMs = Date.now() - t0;
      const bench = await page.evaluate(() => window.__legacyBench);
      await page.waitForTimeout(250);
      const cdpMetrics = await metrics(cdp);
      const heap = await page.evaluate(() => performance.memory ? { usedMB: +(performance.memory.usedJSHeapSize / 1048576).toFixed(2), totalMB: +(performance.memory.totalJSHeapSize / 1048576).toFixed(2) } : null);
      // Interaction probe: type one character into a search-like field is absent in this
      // exhaustive layout; instead force a style recalc + layout after mutating a box.
      const relayout = await page.evaluate(() => {
        const el = document.querySelector('.card .title');
        const t = performance.now();
        if (el) el.textContent = (el.textContent || '') + ' ';
        document.body.getBoundingClientRect();
        return performance.now() - t;
      });
      if (i === 0) await page.screenshot({ path: SHOT, fullPage: false });
      const entry = { run: i + 1, wallGotoToDoneMs, bench, cdp: { JSHeapUsedSizeMB: +(cdpMetrics.JSHeapUsedSize / 1048576).toFixed(2), JSHeapTotalSizeMB: +(cdpMetrics.JSHeapTotalSize / 1048576).toFixed(2), Nodes: cdpMetrics.Nodes, JSEventListeners: cdpMetrics.JSEventListeners, LayoutCount: cdpMetrics.LayoutCount, RecalcStyleCount: cdpMetrics.RecalcStyleCount, LayoutDurationMs: +(cdpMetrics.LayoutDuration * 1000).toFixed(2), RecalcStyleDurationMs: +(cdpMetrics.RecalcStyleDuration * 1000).toFixed(2) }, heapAfter250ms: heap, singleTitleMutationForcedRelayoutMs: +relayout.toFixed(3), errors };
      report.runs.push(entry);
      await context.close();
    }
    report.finishedAtUtc = new Date().toISOString();
    fs.writeFileSync(REPORT, JSON.stringify(report, null, 2) + '\n');
    for (const r of report.runs) {
      const b = r.bench;
      console.log(`run ${r.run}: fetch=${b.fetchMs.toFixed(1)}ms parse=${b.parseMs.toFixed(1)}ms buildStrings=${b.buildStringsMs.toFixed(1)}ms mountSync=${b.mountSyncMs.toFixed(1)}ms forcedLayout=${b.forcedLayoutMs.toFixed(1)}ms secondFrameTotal=${b.timeToSecondFrameMs.toFixed(1)}ms dom=${b.domElements} cards=${b.cardElements} paths=${b.pathElements} canvasH=${b.canvasHeight} JSHeapUsed=${r.cdp.JSHeapUsedSizeMB}MB Nodes=${r.cdp.Nodes} relayout=${r.singleTitleMutationForcedRelayoutMs}ms errors=${r.errors.length}`);
    }
    console.log(`report=${REPORT} screenshot=${SHOT}`);
  } finally {
    await browser.close();
  }
})().catch((err) => { console.error(err && err.stack || err); process.exit(1); });
