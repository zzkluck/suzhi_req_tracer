// Packager-only browser smoke for an extracted release copy (not shipped in the zip).
// Usage: node packaging/browser_smoke.mjs --page <abs path to studio/dist/index.html> --out <report.json> [--screenshot <png>]
// Uses the workspace's studio/node_modules/playwright-core + cached headless Chromium.
import { createRequire } from 'node:module';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(here, '..');
function arg(name, fallback = null) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && i + 1 < process.argv.length ? process.argv[i + 1] : fallback;
}
const pagePath = path.resolve(arg('page'));
const outPath = arg('out') ? path.resolve(arg('out')) : null;
const screenshotPath = arg('screenshot') ? path.resolve(arg('screenshot')) : null;
const viewport = { width: 1440, height: 900 };

const report = {
  schema: 'ssy-traceweave-browser-smoke/v1',
  startedAtUtc: new Date().toISOString(),
  target: 'studio/dist/index.html',
  via: 'file://',
  viewport,
  engine: 'playwright-core + cached headless Chromium (packager environment only)',
  ok: false,
  checks: [],
  consoleErrors: [],
  pageErrors: [],
  failedRequests: [],
  externalRequests: [],
  browserVersion: null,
  screenshot: screenshotPath ? path.basename(screenshotPath) : null,
};
function check(id, ok, detail) {
  report.checks.push({ id, ok: Boolean(ok), detail: String(detail).slice(0, 500) });
  return Boolean(ok);
}
function writeReportAndExit(code) {
  report.finishedAtUtc = new Date().toISOString();
  if (outPath) { fs.mkdirSync(path.dirname(outPath), { recursive: true }); fs.writeFileSync(outPath, JSON.stringify(report, null, 2) + '\n'); }
  console.log('BROWSER_SMOKE ' + (report.ok ? 'PASS' : 'FAIL') + ' :: ' + report.checks.map(c => (c.ok ? 'OK ' : 'FAIL ') + c.id).join(' | '));
  process.exit(code);
}

let chromium;
try {
  const requireFromStudio = createRequire(path.join(repoRoot, 'studio', 'qa.mjs'));
  ({ chromium } = requireFromStudio('playwright-core'));
} catch (e) {
  check('playwright.available', false, 'cannot load workspace playwright-core: ' + e.message);
  writeReportAndExit(2);
}
const exeCandidates = [
  process.env.TW_BROWSER_EXE,
  path.join(os.homedir(), 'Library/Caches/ms-playwright/chromium_headless_shell-1208/chrome-headless-shell-mac-arm64/chrome-headless-shell'),
  (() => { try { return chromium.executablePath(); } catch { return null; } })(),
].filter(Boolean);
const exe = exeCandidates.find(p => fs.existsSync(p));
if (!exe) {
  check('chromium.binary', false, 'no cached Chromium found; tried ' + exeCandidates.join(', '));
  writeReportAndExit(2);
}
if (!fs.existsSync(pagePath)) {
  check('page.exists', false, 'missing file ' + pagePath);
  writeReportAndExit(2);
}

let browser;
try {
  browser = await chromium.launch({ executablePath: exe, headless: true, args: ['--no-sandbox', '--force-color-profile=srgb'] });
  report.browserVersion = browser.version();
  const context = await browser.newContext({ viewport, reducedMotion: 'reduce' });
  const page = await context.newPage();
  page.on('console', m => { if (m.type() === 'error') report.consoleErrors.push(m.text().slice(0, 500)); });
  page.on('pageerror', e => report.pageErrors.push(String(e.message || e).slice(0, 500)));
  page.on('requestfailed', r => {
    const u = r.url();
    if (!u.startsWith('file:')) report.failedRequests.push(u.slice(0, 300) + ' :: ' + (r.failure()?.errorText || ''));
  });
  page.on('request', r => {
    const u = r.url();
    if (/^https?:/i.test(u) || /^wss?:/i.test(u)) report.externalRequests.push(u.slice(0, 300));
  });

  await page.goto(pathToFileURL(pagePath).href, { waitUntil: 'load', timeout: 45000 });
  await page.waitForTimeout(1200);
  const norm = async () => (await page.locator('body').innerText()).replace(/\s+/g, ' ');
  const clickNavExact = async (label) => {
    const loc = page.locator('button').filter({ hasText: new RegExp('^\\s*' + label + '\\s*$') });
    const n = await loc.count();
    if (n < 1) throw new Error('nav button not found: ' + label);
    await loc.first().click();
    await page.waitForTimeout(550);
  };
  const title = await page.title();
  let body = await norm();
  check('load.title', title.includes('TraceWeave'), 'title=' + title);
  check('overview.nav5', ['总览', '追溯工作台', '覆盖与缺口', '证据报告', '需求全景'].every(t => body.includes(t)), 'five nav labels present in body text');
  check('overview.facts', body.includes('83.3') && body.includes('SSY-LLR-008') && body.includes('SSY-LLR-009') && body.includes('SSY-LLR-099') && body.includes('12 条'),
    'overview shows 83.3 % declared coverage, 12 条, gaps 008/009 and orphan 099');
  check('overview.importEntry', await page.locator('button').filter({ hasText: '导入项目' }).count() >= 1, 'import button present');

  await clickNavExact('追溯工作台');
  body = await norm();
  check('nav.workbench', body.includes('需求、源码与标注') && body.includes('需求列表') && body.includes('SSY-LLR-003') && body.includes('已锚定'),
    'workbench opened with requirement list and current evidence SSY-LLR-003');
  await clickNavExact('覆盖与缺口');
  body = await norm();
  check('nav.gaps', body.includes('SSY-LLR-008') && body.includes('SSY-LLR-009') && body.includes('SSY-LLR-099') && body.includes('孤立引用'),
    'gaps & orphans view opened');
  await clickNavExact('证据报告');
  body = await norm();
  check('nav.report', body.includes('导出追溯矩阵 CSV') && body.includes('打印证据报告') && body.includes('SSY-LLR-099') && body.includes('合成演示数据'),
    'evidence report opened with export/print actions');
  await clickNavExact('需求全景');
  body = await norm();
  check('nav.panorama', body.includes('全链路追溯') && body.includes('24 条需求') && body.includes('顶层 4') && body.includes('高级 8') && body.includes('低级 12') && body.includes('SSY-HLR-008'),
    'requirement panorama opened (24 nodes: TOP 4 / HLR 8 / LLR 12)');
  check('panorama.scaleNoteCaptured', true, 'panorama is a prototype view validated on 24 nodes; 5k-6k scale navigation is not part of this build (see RELEASE-NOTES)');
  if (screenshotPath) { fs.mkdirSync(path.dirname(screenshotPath), { recursive: true }); await page.screenshot({ path: screenshotPath }); }
  await clickNavExact('总览');
  body = await norm();
  check('nav.backOverview', body.includes('需要关注') && body.includes('83.3') && body.includes('SSY-LLR-008'), 'returned to overview');
  const importBtn = page.locator('button').filter({ hasText: '导入项目' });
  await importBtn.first().click();
  await page.waitForTimeout(700);
  body = await norm();
  check('nav.import', body.includes('导入 CMake 项目') && body.includes('adm-core') && body.includes('adm-ext-diag') && body.includes('adm-with-tests') && body.includes('SSY-LLR-013'),
    'project import panel opened with three presets and SSY-LLR-013 candidate');
  check('console.noErrors', report.consoleErrors.length === 0, 'console errors: ' + report.consoleErrors.length);
  check('page.noErrors', report.pageErrors.length === 0, 'page errors: ' + report.pageErrors.length);
  check('network.noExternal', report.externalRequests.length === 0, 'external http(s)/ws requests: ' + report.externalRequests.length);
  check('network.noFailedNonFile', report.failedRequests.length === 0, 'failed non-file requests: ' + report.failedRequests.length);
  report.ok = report.checks.every(c => c.ok);
  report.finalTitle = await page.title();
  report.finalBodyLength = body.length;
  await context.close();
} catch (e) {
  check('browser.smoke.exception', false, String(e && e.stack || e).slice(0, 900));
  report.ok = false;
} finally {
  if (browser) { try { await browser.close(); } catch {} }
}
writeReportAndExit(report.ok ? 0 : 1);
