import { chromium } from 'playwright-core';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// 真实浏览器重拍最终交付截图（1600×1000，最终 dist 构建）。
// 运行：node studio/scripts/capture.mjs（需要 http://127.0.0.1:4319 已服务 studio/dist）
const here = path.dirname(fileURLToPath(import.meta.url));
const studioDir = path.resolve(here, '..');
const rootDir = path.resolve(studioDir, '..');
const exe = process.env.CHROME_BIN || path.join(process.env.HOME || '', 'Library/Caches/ms-playwright/chromium_headless_shell-1208/chrome-headless-shell-mac-arm64/chrome-headless-shell');
const out = new URL('../../docs/screenshots/', import.meta.url);
const BASE = 'http://127.0.0.1:4319/';
const browser = await chromium.launch({ executablePath: exe, headless: true, args: ['--no-sandbox', '--force-color-profile=srgb'] });
const context = await browser.newContext({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 1, reducedMotion: 'no-preference' });
const page = await context.newPage();
const errors = [];
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
page.on('pageerror', (e) => errors.push(e.message));
page.on('requestfailed', (r) => errors.push('REQFAIL ' + r.url()));
const wait = (ms) => page.waitForTimeout(ms);
const shot = async (name) => { await page.screenshot({ path: new URL(name, out).pathname }); };
const summary = {};

// ── existing four task views (fifth nav is now 聚焦追溯) ────────────────────
await page.goto(BASE, { waitUntil: 'networkidle' });
await page.waitForSelector('.overview-view'); await wait(350);
await shot('premium-overview.png');
summary.overview = await page.evaluate(() => ({ rows: document.querySelectorAll('.ll-table tbody tr').length, nav: [...document.querySelectorAll('.navitem')].map((e) => e.innerText.trim()), docOverflow: document.documentElement.scrollWidth > innerWidth }));
await page.locator('.navitem[data-nav="studio"]').click();
await page.waitForSelector('.code-panel:not(.is-empty)'); await wait(1050);
await shot('premium-studio.png');
summary.studio = await page.evaluate(() => ({
  requirement: document.querySelector('.evidence-card')?.getAttribute('data-requirement'), anchor: document.querySelector('.anchor-item.is-active')?.getAttribute('data-anchor'),
  tag: document.querySelector('.code-line.is-tag')?.innerText, ancestry: document.querySelector('.studio-ancestry')?.innerText.replace(/\s+/g, ' ').trim(),
  bodyFits: (() => { const b = document.querySelector('.evidence-body'); return b.scrollHeight <= b.clientHeight + 1; })(),
}));
await page.locator('.navitem[data-nav="graph"]').click(); await page.waitForSelector('.coverage-view'); await wait(350);
await shot('premium-graph.png');
summary.graph = await page.evaluate(() => ({ rows: [...document.querySelectorAll('.triage-row')].map((e) => e.getAttribute('data-anomaly')) }));
await page.locator('.navitem[data-nav="assurance"]').click(); await page.waitForSelector('.report-view'); await wait(350);
await shot('premium-assurance.png');
summary.report = await page.evaluate(() => ({ sources: document.querySelectorAll('.report-source-list li').length, issueRows: document.querySelectorAll('.report-issue-table tbody tr').length }));

// ── import / DOORS handoff (final build, tab-scoped local draft) ─────────────
await page.goto(BASE + '#/import', { waitUntil: 'networkidle' });
await page.waitForSelector('.import-view'); await wait(320);
await shot('premium-import-core.png');
summary.importCore = await page.evaluate(() => ({ preset: document.querySelector('.import-preset-card.is-selected')?.getAttribute('data-preset'), files: document.querySelectorAll('.import-file-row').length }));
await page.locator('[data-preset="adm-ext-diag"]').click(); await wait(300);
await shot('premium-import-ext-diag.png');
summary.importExt = await page.evaluate(() => ({ preset: document.querySelector('.import-preset-card.is-selected')?.getAttribute('data-preset'), files: document.querySelectorAll('.import-file-row').length }));
await page.locator('[data-action="go-handoff"]').first().click();
await page.waitForSelector('.import-handoff-stage'); await wait(280);
await page.locator('.import-unknown-item[data-unknown-id="SSY-LLR-013"] [data-disposition-value="new_requirement_candidate"]').check({ force: true }); await wait(180);
await page.locator('.import-unknown-item[data-unknown-id="SSY-LLR-099"] [data-disposition-value="suspect_typo"]').check({ force: true }); await wait(280);
await shot('premium-import-doors-handoff.png');
summary.importHandoff = await page.evaluate(() => ({ preset: document.querySelector('[data-handoff-preset][aria-pressed="true"]')?.getAttribute('data-handoff-preset'), candidates: [...document.querySelectorAll('.import-candidate-item')].map((e) => e.getAttribute('data-candidate-id')), draftNote: document.querySelector('[data-import-draft-note]')?.textContent?.trim() }));

// ── new rc2: 聚焦追溯 / search-first local evidence chain (24 demo) ─────────
await page.goto(BASE + '#/lineage', { waitUntil: 'networkidle' });
await page.waitForSelector('.focus-view[data-focus-ready="true"]'); await wait(320);
await shot('premium-focus-search.png');
const readFocus = () => page.evaluate(() => ({
  detail: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail'), kind: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail-kind'),
  rows: document.querySelectorAll('.focus-result-row').length, total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'),
  parents: document.querySelectorAll('[data-focus-parent]').length, paths: document.querySelectorAll('[data-focus-path]').length, children: document.querySelectorAll('[data-focus-child]').length, codeRows: document.querySelectorAll('[data-focus-code]').length,
  stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map((e) => [e.getAttribute('data-focus-stat'), e.querySelector('strong')?.textContent?.trim()])),
  hash: decodeURIComponent(location.hash), verticalOverflow: document.documentElement.scrollWidth > innerWidth, oldGraphNodes: document.querySelectorAll('[data-lineage-node],.lineage-board,.lineage-links').length,
}));
summary.focusSearch = await readFocus();
summary.focusSearch.startVisible = await page.locator('[data-focus-start]').isVisible();
summary.focusSearch.examples = await page.locator('[data-focus-example]').evaluateAll((els) => els.map((e) => e.getAttribute('data-focus-example')));

await page.locator('[data-focus-example="SSY-HLR-005"]').click();
await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-HLR-005"]'); await wait(280);
await shot('premium-focus-evidence.png'); summary.focusEvidence = await readFocus();

const input = page.locator('[data-focus-search]');
await input.fill('SSY-LLR-011'); await wait(260); await input.press('Enter');
await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-LLR-011"]'); await wait(280);
await shot('premium-focus-llr.png'); summary.focusLlr = await readFocus();

await input.fill('adm_alert_update'); await wait(260); await input.press('Enter');
await page.waitForSelector('.focus-detail[data-focus-detail="code:src/adm_alert.c::adm_alert_update"]'); await wait(300);
await shot('premium-focus-code.png'); summary.focusCode = await readFocus();

await input.fill('SSY-HLR-008'); await wait(260); await input.press('Enter');
await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-HLR-008"]'); await wait(280);
await shot('premium-focus-gap.png'); summary.focusGap = await readFocus();

await input.fill('SSY-LLR-008'); await wait(260); await input.press('Enter');
await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-LLR-008"]'); await wait(280);
await shot('premium-focus-code-gap.png'); summary.focusCodeGap = await readFocus();

await input.fill('SSY-LLR-099'); await wait(260); await input.press('Enter');
await page.waitForSelector('.focus-detail[data-focus-detail="code:src/adm_health.c::adm_fault_count_clear"]'); await wait(280);
await shot('premium-focus-orphan.png'); summary.focusOrphan = await readFocus();

// ── 6k scale evidence screenshot: high-fanout HLR-0007, route-injected fixture ──
const sp = await context.newPage();
const scaleErrors = [];
sp.on('console', (m) => { if (m.type() === 'error') scaleErrors.push(m.text()); });
sp.on('pageerror', (e) => scaleErrors.push(e.message));
const scaleExt = fs.readFileSync(path.join(rootDir, 'scale_lab', 'build', 'trace-model.extended.json'), 'utf8');
const scaleBase = fs.readFileSync(path.join(rootDir, 'scale_lab', 'build', 'trace-model.json'), 'utf8');
await sp.route('**/trace-model.extended.json', (route) => route.fulfill({ status: 200, contentType: 'application/json', body: scaleExt }));
await sp.route('**/trace-model.json', (route) => route.fulfill({ status: 200, contentType: 'application/json', body: scaleBase }));
const t0 = Date.now();
await sp.goto(BASE + '#/lineage', { waitUntil: 'domcontentloaded' });
await sp.waitForSelector('.focus-view[data-focus-ready="true"]', { timeout: 30000 });
const bootMs = Date.now() - t0;
await sp.locator('[data-focus-search]').fill('SSY-HLR-0007');
await sp.waitForFunction(() => document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total') === '1', { timeout: 5000 });
await sp.locator('[data-focus-search]').press('Enter');
await sp.waitForFunction(() => document.querySelector('.focus-detail')?.getAttribute('data-focus-detail') === 'req:SSY-HLR-0007', { timeout: 5000 });
await sp.waitForTimeout(300);
await sp.screenshot({ path: new URL('premium-focus-scale-6000.png', out).pathname });
summary.scale = await sp.evaluate((ms) => ({
  bootMs: ms, detail: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail'), totalReq: document.querySelector('.focus-view')?.getAttribute('data-focus-total-req'),
  stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map((e) => [e.getAttribute('data-focus-stat'), e.querySelector('strong')?.textContent?.trim()])),
  parentRows: document.querySelectorAll('[data-focus-parent]').length, childRows: document.querySelectorAll('[data-focus-child]').length, codeRows: document.querySelectorAll('[data-focus-code]').length, domElements: document.querySelectorAll('*').length,
  childSummary: document.querySelector('[data-focus-child-pagination]')?.textContent?.replace(/\s+/g, ' ').trim(), pathSummary: document.querySelector('[data-focus-path-pagination]')?.textContent?.replace(/\s+/g, ' ').trim(),
  oldGraphNodes: document.querySelectorAll('[data-lineage-node],.lineage-board,.lineage-links').length,
}), bootMs);
summary.scale.errors = scaleErrors;
errors.push(...scaleErrors);
await sp.close();

summary.errors = errors;
summary.screenshots = fs.readdirSync(out.pathname).filter((f) => f.startsWith('premium-') && f.endsWith('.png')).sort();
fs.writeFileSync(new URL('../qa-artifacts/capture-summary.json', import.meta.url).pathname, JSON.stringify(summary, null, 2));
console.log(JSON.stringify(summary, null, 2));
await browser.close();
if (errors.length) process.exitCode = 1;
