// Real-browser acceptance for the self-contained delivery report.
// Run with: node delivery-report/qa.mjs   (uses the workspace's existing playwright-core)
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { fileURLToPath, pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
const { chromium } = require('../studio/node_modules/playwright-core');
const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');
const HTML = path.join(ROOT, 'delivery-report.html');
const URL = pathToFileURL(HTML).href;
const EXE = process.env.CHROME_BIN || path.join(os.homedir(), 'Library/Caches/ms-playwright/chromium_headless_shell-1208/chrome-headless-shell-mac-arm64/chrome-headless-shell');
const SHOTS = path.join(HERE, 'qa-shots');
fs.mkdirSync(SHOTS, { recursive: true });

const report = { startedAt: new Date().toISOString(), browser: EXE, file: HTML, viewports: {}, checks: [], console: [], pageErrors: [], requestFailures: [], network: [] };
const failures = [];
function check(name, ok, detail = '') {
  report.checks.push({ name, ok: !!ok, detail });
  if (!ok) failures.push(`${name}${detail ? ' — ' + detail : ''}`);
}

const browser = await chromium.launch({ executablePath: EXE, headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage'] });

async function newPage(viewport, options = {}) {
  const ctx = await browser.newContext({ viewport, deviceScaleFactor: 1, locale: 'zh-CN', colorScheme: 'light', ...options });
  const page = await ctx.newPage();
  page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') report.console.push({ type: m.type(), text: m.text(), viewport: viewport.width }); });
  page.on('pageerror', e => report.pageErrors.push({ message: String(e), viewport: viewport.width }));
  page.on('requestfailed', r => report.requestFailures.push({ url: r.url(), error: r.failure()?.errorText, viewport: viewport.width }));
  page.on('request', r => { const u = r.url(); if (!u.startsWith('file:') && !u.startsWith('data:') && !u.startsWith('blob:')) report.network.push(u); });
  await page.goto(URL, { waitUntil: 'load' });
  await page.waitForTimeout(250);
  return { ctx, page };
}

async function overflowInfo(page) {
  return page.evaluate(() => {
    const vw = document.documentElement.clientWidth;
    const excl = (el) => el.closest('.arch-scroll') || el.closest('dialog') || el.closest('.svg-sprite') || el.classList.contains('arch-svg');
    const offenders = [];
    for (const el of document.querySelectorAll('body *')) {
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden') continue;
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      if (excl(el)) continue;
      if (r.right > vw + 0.6 || r.left < -0.6) {
        offenders.push({ tag: el.tagName.toLowerCase(), cls: (el.className && el.className.baseVal !== undefined ? el.className.baseVal : el.className || '').toString().slice(0, 70), left: +r.left.toFixed(1), right: +r.right.toFixed(1), width: +r.width.toFixed(1), text: (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 36) });
        if (offenders.length >= 18) break;
      }
    }
    return { vw, docScrollWidth: document.documentElement.scrollWidth, bodyScrollWidth: document.body.scrollWidth, innerWidth: window.innerWidth, offenders };
  });
}

async function waitScrollStable(page, timeout = 8000) {
  const start = Date.now();
  let last = -1, stable = 0;
  while (Date.now() - start < timeout) {
    const y = await page.evaluate(() => Math.round(window.scrollY));
    if (y === last) stable += 1; else { stable = 0; last = y; }
    if (stable >= 3) return y;
    await page.waitForTimeout(90);
  }
  return last;
}

// ---------------- Desktop 1440 × 1000 ----------------
{
  const { ctx, page } = await newPage({ width: 1440, height: 1000 });
  await page.screenshot({ path: path.join(HERE, 'preview-overview.png') });
  const basic = await page.evaluate(() => ({
    title: document.title, lang: document.documentElement.lang, h1: document.querySelectorAll('h1').length,
    sections: [...document.querySelectorAll('section.chapter')].map(s => ({ id: s.id, h2: s.querySelector('h2')?.textContent.trim().slice(0, 46) })),
    imgs: [...document.images].map(i => ({ alt: i.alt, complete: i.complete, w: i.naturalWidth, h: i.naturalHeight })),
    links: [...document.querySelectorAll('a[href]')].map(a => ({ href: a.getAttribute('href'), text: a.textContent.trim().replace(/\s+/g, ' ').slice(0, 34) })),
    ids: [...document.querySelectorAll('[id]')].map(e => e.id),
    h2Count: document.querySelectorAll('h2').length,
    buttons: [...document.querySelectorAll('button')].map(b => ({ text: b.textContent.trim(), hidden: b.hidden, display: getComputedStyle(b).display })),
    printRunning: getComputedStyle(document.querySelector('.print-running')).display,
    railVisible: getComputedStyle(document.querySelector('.rail')).display !== 'none',
    pageHeight: document.documentElement.scrollHeight,
    bodyTextLength: document.body.innerText.length,
  }));
  report.pageBasics = basic;
  check('lang zh-CN', basic.lang === 'zh-CN');
  check('single h1', basic.h1 === 1);
  check('8 chapter sections present in order', JSON.stringify(basic.sections.map(s => s.id)) === JSON.stringify(['summary', 'register', 'paths', 'architecture', 'evidence', 'index', 'roadmap', 'appendix']), basic.sections.map(s => s.id).join(','));
  check('all 8 chapter h2 headings non-empty', basic.sections.every(s => s.h2 && s.h2.length > 5));
  check('5 screenshots embedded and decoded', basic.imgs.length === 5 && basic.imgs.every(i => i.complete && i.w > 0), JSON.stringify(basic.imgs.map(i => [i.w, i.h])));
  check('all images have descriptive alt text', basic.imgs.every(i => i.alt && i.alt.length > 20));
  check('no duplicate element IDs', new Set(basic.ids).size === basic.ids.length);
  const dup = basic.ids.filter((x, i) => basic.ids.indexOf(x) !== i); if (dup.length) check('duplicate IDs list', false, [...new Set(dup)].join(','));
  // anchors
  const anchorProblems = [];
  for (const a of basic.links) {
    const href = a.href;
    if (!href) { anchorProblems.push(`empty href (${a.text})`); continue; }
    if (href.startsWith('#')) { if (!basic.ids.includes(href.slice(1))) anchorProblems.push(`missing anchor ${href}`); continue; }
    if (/^(https?:|mailto:|tel:|javascript:)/i.test(href)) { anchorProblems.push(`unexpected external href ${href}`); continue; }
    const local = decodeURIComponent(href.split('#')[0].split('?')[0]);
    const abs = path.resolve(ROOT, local);
    if (!fs.existsSync(abs)) anchorProblems.push(`missing relative target ${href}`);
  }
  report.linkCount = basic.links.length;
  report.relativeLinkCount = basic.links.filter(l => l.href && !l.href.startsWith('#')).length;
  report.anchorCount = basic.links.filter(l => l.href && l.href.startsWith('#')).length;
  check('all internal anchors and relative href targets exist', anchorProblems.length === 0, anchorProblems.slice(0, 12).join(' | '));
  check('desktop 1440 print button visible; print-running hidden on screen', basic.buttons.some(b => b.text.includes('打印') && !b.hidden && b.display !== 'none') && basic.printRunning === 'none');
  check('desktop rail visible', basic.railVisible);
  check('no console errors/warnings on desktop', report.console.filter(c => c.type === 'error' || c.viewport === 1440).length === 0, JSON.stringify(report.console.slice(0, 3)));
  check('no page errors on desktop', report.pageErrors.length === 0);
  check('no failed requests', report.requestFailures.length === 0, JSON.stringify(report.requestFailures.slice(0, 3)));
  check('no external network requests', report.network.length === 0, report.network.join(','));

  // Overflow and screenshots for each section at 1440.
  report.viewports['1440'] = { overflow: await overflowInfo(page) };
  check('1440 no horizontal overflow', report.viewports['1440'].overflow.docScrollWidth <= 1440 && report.viewports['1440'].overflow.offenders.length === 0, JSON.stringify(report.viewports['1440'].overflow).slice(0, 400));

  // Click the real rail links and verify scrollspy + sticky offsets.
  await page.locator('.rail .toc a[href="#summary"]').click();
  await waitScrollStable(page); await page.waitForTimeout(160);
  let pos = await page.evaluate(() => ({ hash: location.hash, top: Math.round(document.getElementById('summary').getBoundingClientRect().top), active: document.querySelector('.rail .toc a[aria-current="true"]')?.getAttribute('href'), ctx: document.getElementById('topbarTitle').textContent }));
  check('rail click scrolls to summary and activates TOC', pos.hash === '#summary' && pos.top >= 55 && pos.top <= 90 && pos.active === '#summary', JSON.stringify(pos));
  for (const id of ['register', 'paths', 'architecture', 'evidence', 'index', 'roadmap', 'appendix']) {
    await page.locator(`.rail .toc a[href="#${id}"]`).click();
    await waitScrollStable(page); await page.waitForTimeout(160);
    pos = await page.evaluate((id) => ({ hash: location.hash, top: Math.round(document.getElementById(id).getBoundingClientRect().top), active: document.querySelector('.rail .toc a[aria-current="true"]')?.getAttribute('href'), ctx: document.getElementById('topbarTitle').textContent }), id);
    check(`rail click ${id} lands at section and activates TOC`, pos.hash === `#${id}` && pos.top >= 55 && pos.top <= 90 && pos.active === `#${id}`, JSON.stringify(pos));
    await page.locator(`#${id}`).screenshot({ path: path.join(SHOTS, `section-${id}-1440.png`) });
  }
  // Progress bar advanced near end.
  const prog = await page.evaluate(() => ({ transform: document.getElementById('progressBar').style.transform, y: window.scrollY }));
  check('reading progress bar updated on scroll', /scaleX\(0\.\d+\)/.test(prog.transform) && parseFloat(prog.transform.match(/[\d.]+/)[0]) > 0.05, JSON.stringify(prog));
  const fresh = await ctx.newPage();
  await fresh.goto(URL, { waitUntil: 'load' });
  await fresh.waitForTimeout(450);
  await fresh.screenshot({ path: path.join(HERE, 'preview-overview.png') });
  await fresh.close();

  // Interactions: stub window.print, click; click first copy button.
  await page.evaluate(() => { window.__printed = 0; window.print = () => { window.__printed += 1; }; });
  await page.locator('.btn-print').click();
  check('print button invokes window.print()', (await page.evaluate(() => window.__printed)) === 1);
  const copyBtn = page.locator('.copy-btn[data-copy-target="hashModel"]');
  await copyBtn.click();
  await page.waitForTimeout(250);
  const copyState = await page.evaluate(() => ({ label: document.querySelector('.copy-btn[data-copy-target="hashModel"] .copy-label').textContent, toast: document.getElementById('toast').textContent, visible: document.getElementById('toast').classList.contains('is-visible') }));
  check('copy hash button gives feedback (clipboard or explicit fallback)', (copyState.label === '已复制' || copyState.label === '请手动复制') && copyState.visible && copyState.toast.length > 0, JSON.stringify(copyState));
  check('no console errors after interactions', report.console.filter(c => c.type === 'error').length === 0, JSON.stringify(report.console.slice(0, 4)));
  await ctx.close();
}

// ---------------- 1024 × 1000 ----------------
{
  const { ctx, page } = await newPage({ width: 1024, height: 1000 });
  await page.screenshot({ path: path.join(HERE, 'preview-1024.png') });
  const ov = await overflowInfo(page);
  report.viewports['1024'] = { overflow: ov };
  check('1024 no horizontal overflow', ov.docScrollWidth <= 1024 && ov.offenders.length === 0, JSON.stringify(ov).slice(0, 500));
  const layout = await page.evaluate(() => ({ rail: getComputedStyle(document.querySelector('.rail')).display, railW: Math.round(document.querySelector('.rail').getBoundingClientRect().width), mainW: Math.round(document.querySelector('.main').getBoundingClientRect().width), btn: getComputedStyle(document.querySelector('.btn-print')).display }));
  report.viewports['1024'].layout = layout;
  for (const id of ['summary', 'register', 'architecture', 'evidence', 'roadmap']) {
    await page.locator(`#${id}`).scrollIntoViewIfNeeded(); await page.waitForTimeout(120);
    await page.locator(`#${id}`).screenshot({ path: path.join(SHOTS, `section-${id}-1024.png`) });
  }
  // Check each section's overflow by toggling scroll positions is not needed: doc scrollWidth is global. Check tables inside.
  const wide = await page.evaluate(() => [...document.querySelectorAll('table, .freeze-card, .model-snapshot')].map(t => { const cs = getComputedStyle(t); return { cls: t.className || t.tagName, sw: t.scrollWidth, cw: t.clientWidth, right: Math.round(t.getBoundingClientRect().right), ox: cs.overflowX }; }).filter(x => (x.sw > x.cw + 1 && x.ox === 'visible') || x.right > 1024));
  check('1024 tables/cards fit container without overflow', wide.length === 0, JSON.stringify(wide).slice(0, 500));
  await ctx.close();
}

// ---------------- 390 × 844 (mobile) ----------------
{
  const { ctx, page } = await newPage({ width: 390, height: 844 }, { isMobile: true, hasTouch: true });
  await page.screenshot({ path: path.join(HERE, 'preview-mobile.png') });
  const ov = await overflowInfo(page);
  report.viewports['390'] = { overflow: ov };
  check('390 no horizontal page overflow', ov.docScrollWidth <= 390 && ov.offenders.length === 0, JSON.stringify(ov).slice(0, 900));
  const mob = await page.evaluate(() => ({ rail: getComputedStyle(document.querySelector('.rail')).display, btnToc: getComputedStyle(document.querySelector('.btn-toc')).display, btnPrint: getComputedStyle(document.querySelector('.btn-print')).display, docW: document.documentElement.scrollWidth, topbarH: Math.round(document.querySelector('.topbar').getBoundingClientRect().height), coverH: Math.round(document.querySelector('.cover').getBoundingClientRect().height), font: getComputedStyle(document.body).fontFamily }));
  report.viewports['390'].layout = mob;
  check('390 rail hidden, mobile TOC button visible', mob.rail === 'none' && mob.btnToc !== 'none' && mob.btnPrint !== 'none');
  // open dialog
  await page.locator('.btn-toc').click();
  await page.waitForTimeout(200);
  let dlg = await page.evaluate(() => ({ open: document.getElementById('tocDialog').open, links: [...document.querySelectorAll('#tocDialog nav a')].map(a => a.getAttribute('href')) }));
  check('mobile TOC dialog opens with 8 links', dlg.open && dlg.links.length === 8, JSON.stringify(dlg));
  if (dlg.open) await page.screenshot({ path: path.join(HERE, 'preview-mobile-toc.png') });
  await page.locator('#tocDialog nav a[href="#evidence"]').click();
  await waitScrollStable(page); await page.waitForTimeout(180);
  dlg = await page.evaluate(() => ({ open: document.getElementById('tocDialog').open, hash: location.hash, top: Math.round(document.getElementById('evidence').getBoundingClientRect().top), scrollY: Math.round(window.scrollY) }));
  check('mobile TOC link navigates, closes dialog', !dlg.open && dlg.hash === '#evidence' && dlg.scrollY > 500 && dlg.top >= 40 && dlg.top <= 95, JSON.stringify(dlg));
  for (const id of ['register', 'architecture', 'evidence', 'index', 'roadmap', 'appendix']) {
    await page.locator(`#${id}`).scrollIntoViewIfNeeded(); await page.waitForTimeout(120);
    await page.locator(`#${id}`).screenshot({ path: path.join(SHOTS, `section-${id}-390.png`) });
  }
  const afterNavOverflow = await overflowInfo(page);
  check('390 no horizontal overflow after scrolling all sections', afterNavOverflow.docScrollWidth <= 390 && afterNavOverflow.offenders.length === 0, JSON.stringify(afterNavOverflow).slice(0, 600));
  check('mobile no console/page errors', report.console.filter(c => c.type === 'error').length === 0 && report.pageErrors.length === 0, JSON.stringify(report.console.slice(0, 5)));
  await ctx.close();
}

// ---------------- No-JS progressive fallback ----------------
{
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'zh-CN', javaScriptEnabled: false });
  const page = await ctx.newPage();
  await page.goto(URL, { waitUntil: 'load' });
  const state = await page.evaluate(() => ({ bodyTextLength: document.body.innerText.length, imgs: [...document.images].map(i => i.complete && i.naturalWidth > 0), jsButtonsVisible: [...document.querySelectorAll('.js-only')].filter(b => getComputedStyle(b).display !== 'none').length, sections: document.querySelectorAll('section.chapter').length, copyHidden: [...document.querySelectorAll('.copy-btn')].every(b => getComputedStyle(b).display === 'none') }));
  report.noJs = state;
  check('No-JS: all text and 5 images available; 8 sections; JS-only controls hidden', state.bodyTextLength > 20000 && state.imgs.length === 5 && state.imgs.every(Boolean) && state.sections === 8 && state.jsButtonsVisible === 0 && state.copyHidden, JSON.stringify(state));
  await ctx.close();
}

// ---------------- Print: PDF export + emulated print screenshot ----------------
{
  const { ctx, page } = await newPage({ width: 1440, height: 1000 });
  await page.emulateMedia({ media: 'print' });
  await page.waitForTimeout(180);
  // screenshot of print-emulated first page view for fallback / diagnostics
  await page.screenshot({ path: path.join(SHOTS, 'print-emulated-first-screen.png') });
  const printState = await page.evaluate(() => ({ bg: getComputedStyle(document.body).backgroundColor, rail: getComputedStyle(document.querySelector('.rail')).display, topbar: getComputedStyle(document.querySelector('.topbar')).display, printRun: getComputedStyle(document.querySelector('.print-running')).display, buttons: [...document.querySelectorAll('.btn')].filter(b => getComputedStyle(b).display !== 'none').length, coverBreak: getComputedStyle(document.querySelector('.cover')).pageBreakAfter || getComputedStyle(document.querySelector('.cover')).breakAfter || '', chapterBreak: getComputedStyle(document.querySelector('.chapter')).pageBreakBefore || getComputedStyle(document.querySelector('.chapter')).breakBefore || '', imgs: [...document.images].map(i => i.complete && i.naturalWidth > 0) }));
  report.printState = printState;
  check('print CSS hides rail/topbar/buttons, shows running header/footer, all images ready', printState.bg === 'rgb(255, 255, 255)' && printState.rail === 'none' && printState.topbar === 'none' && printState.printRun === 'flex' && printState.buttons === 0 && printState.imgs.every(Boolean), JSON.stringify(printState));
  await page.emulateMedia({ media: 'print' });
  await page.addStyleTag({ content: '@media print{.print-running{display:none !important}}' });
  const pdfPath = path.join(HERE, 'preview-print.pdf');
  await page.pdf({ path: pdfPath, format: 'A4', printBackground: true, preferCSSPageSize: true, displayHeaderFooter: true, margin: { top: '17mm', bottom: '17mm', left: '15mm', right: '15mm' }, headerTemplate: '<div style="font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:7px;color:#5f706a;width:100%;padding:0 15mm;display:flex;justify-content:space-between;align-items:center;"><span style="font-family:Georgia,\'Songti SC\',serif;color:#142723;font-size:8px;">SSY TraceWeave 溯织 · 交付评审报告</span><span>需求—代码双向追溯证据平台 · 工程原型 · 合成演示</span><span style="font-family:Menlo,Consolas,monospace;font-size:6.2px;">R4 FINAL · 2026-12-17</span></div>', footerTemplate: '<div style="font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:7px;color:#5f706a;width:100%;padding:0 15mm;display:flex;justify-content:space-between;align-items:center;"><span>内部评审材料 · 不构成适航符合性声明、验证结论或工具鉴定</span><span style="font-family:Menlo,Consolas,monospace;font-size:6.3px;">v1.0 · SSY / TW–DR–2026.12.17 &nbsp;·&nbsp; <span class="pageNumber"></span> / <span class="totalPages"></span></span></div>' });
  report.pdf = { path: pdfPath, bytes: fs.statSync(pdfPath).size };
  check('PDF exported with non-trivial size', report.pdf.bytes > 300000, String(report.pdf.bytes));
  await ctx.close();
}

await browser.close();
report.finishedAt = new Date().toISOString();
report.summary = { total: report.checks.length, passed: report.checks.filter(c => c.ok).length, failed: failures.length, failures };
fs.writeFileSync(path.join(HERE, 'qa-results.json'), JSON.stringify(report, null, 2) + '\n');
console.log(JSON.stringify({ summary: report.summary, console: report.console, pageErrors: report.pageErrors, failedRequests: report.requestFailures, network: report.network, viewports: Object.fromEntries(Object.entries(report.viewports).map(([k, v]) => [k, { overflow: v.overflow, layout: v.layout ? { mainW: v.layout.mainW, railW: v.layout.railW, btnToc: v.layout.btnToc, btnTocDisplay: v.layout.btnToc && v.layout.btnToc.display, coverH: v.layout.coverH } : undefined }])), pdf: report.pdf }, null, 2));
process.exit(failures.length ? 1 : 0);
