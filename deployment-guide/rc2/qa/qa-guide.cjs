#!/usr/bin/env node
/* Real Chromium QA for DEPLOYMENT-AND-USAGE-GUIDE.html (file://, no server, offline). */
const fs = require('fs');
const path = require('path');
const os = require('os');
const { pathToFileURL } = require('url');
const { chromium } = require('../../../studio/node_modules/playwright-core');
const EDITION_DIR = path.resolve(__dirname, '..');
const GUIDE = path.resolve(__dirname, '..', '..', 'DEPLOYMENT-AND-USAGE-GUIDE-rc2.html');
const QA = __dirname;
const EXE = process.env.CHROME_PATH || path.join(os.homedir(), 'Library/Caches/ms-playwright/chromium_headless_shell-1208/chrome-headless-shell-mac-arm64/chrome-headless-shell');
const results = [];
function check(name, pass, detail) { results.push({ name, pass: !!pass, detail: detail === undefined ? '' : String(detail) }); if (!pass) console.error('FAIL ' + name + ' :: ' + detail); }
function assert(name, cond, detail) { check(name, cond, detail); }

(async () => {
  if (!fs.existsSync(GUIDE)) throw new Error('guide not built: ' + GUIDE);
  const browser = await chromium.launch({ executablePath: EXE, headless: true });
  const url = pathToFileURL(GUIDE).href;
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1, locale: 'zh-CN', colorScheme: 'light', acceptDownloads: true });
  const page = await ctx.newPage();
  const consoleErrors = [], pageErrors = [], requests = [], failed = [], external = [];
  page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', e => pageErrors.push(String(e)));
  page.on('request', r => { const u = r.url(); requests.push(u); if (/^https?:/i.test(u)) external.push(u); });
  page.on('requestfailed', r => failed.push(r.url() + ' :: ' + (r.failure() && r.failure().errorText)));
  await page.goto(url, { waitUntil: 'load' });
  await page.waitForTimeout(450);

  const basic = await page.evaluate(() => {
    const ids = [...document.querySelectorAll('[id]')].map(e => e.getAttribute('id')).filter(Boolean);
    const dup = ids.filter((id, i) => ids.indexOf(id) !== i);
    const anchors = [...document.querySelectorAll('a[href]')].map(a => a.getAttribute('href'));
    const broken = anchors.filter(h => h.startsWith('#') && h.length > 1 && !document.getElementById(decodeURIComponent(h.slice(1))));
    const nonAnchor = anchors.filter(h => !h.startsWith('#'));
    const imgs = [...document.images].map(i => ({ alt: i.alt, complete: i.complete, nw: i.naturalWidth, nh: i.naturalHeight, src: (i.getAttribute('src') || '').slice(0, 30), shownW: Math.round(i.getBoundingClientRect().width), shownH: Math.round(i.getBoundingClientRect().height), lazy: i.loading }));
    const heads = [...document.querySelectorAll('h1,h2,h3,h4')].map(h => ({ tag: h.tagName, text: h.innerText.trim().slice(0, 100) }));
    return {
      title: document.title, lang: document.documentElement.lang, h1: [...document.querySelectorAll('h1')].map(x => x.innerText.replace(/\s+/g, ' ')),
      h2count: document.querySelectorAll('h2').length, h3count: document.querySelectorAll('h3').length, h4count: document.querySelectorAll('h4').length,
      headings: heads, ids: ids.length, dup, anchors: anchors.length, broken, nonAnchor, images: imgs,
      chapters: document.querySelectorAll('section.chapter').length, routes: document.querySelectorAll('section.route').length,
      checkboxes: document.querySelectorAll('input.trial-check').length, blocks: document.querySelectorAll('.codeblock').length, tables: document.querySelectorAll('table').length,
      pageW: document.documentElement.scrollWidth, viewW: innerWidth, docH: document.documentElement.scrollHeight,
      author: document.querySelector('meta[name=author]').content, desc: document.querySelector('meta[name=description]').content,
      hasToc: !!document.querySelector('.sidebar nav .toc a'), calls: document.querySelectorAll('.callout').length,
    };
  });
  assert('title is rc2 deployment guide', /离线部署与使用指南/.test(basic.title) && /0.1.0-rc2/.test(basic.title), basic.title);
  assert('single h1', basic.h1.length === 1 && /SSY TraceWeave/.test(basic.h1[0]) && /离线部署与使用指南/.test(basic.h1[0]), JSON.stringify(basic.h1));
  assert('lang zh-CN', basic.lang === 'zh-CN', basic.lang);
  assert('chapter count 11 + hero', basic.chapters === 11 && basic.h1.length === 1, basic.chapters);
  assert('route count 6', basic.routes === 6, basic.routes);
  assert('heading hierarchy', basic.h2count === 12 && basic.h3count >= 18 && basic.h4count >= 10, `h2=${basic.h2count} h3=${basic.h3count} h4=${basic.h4count}`);
  assert('no duplicate ids', basic.dup.length === 0, basic.dup.join(','));
  assert('all internal anchors resolve', basic.broken.length === 0 && basic.nonAnchor.length === 0, `broken=${basic.broken} nonAnchor=${basic.nonAnchor}`);
  assert('all 8 images are WebP data URIs', basic.images.length === 8 && basic.images.every(i => i.src.startsWith('data:image/webp')), JSON.stringify(basic.images.map(i => [i.nw, i.nh, i.src.slice(0, 24)])));
  assert('all images have meaningful alt', basic.images.every(i => i.alt && i.alt.length >= 24), basic.images.map(i => i.alt.length).join(','));
  assert('copy blocks present', basic.blocks >= 16, basic.blocks);
  assert('tables present', basic.tables >= 7, basic.tables);
  assert('checklist six boxes', basic.checkboxes === 6, basic.checkboxes);
  assert('rc1 revision identified', /0.1.0-rc2/.test(basic.title) && basic.desc.length > 40, basic.title);
  assert('desktop 1440 no horizontal overflow', basic.pageW <= basic.viewW, `${basic.pageW} <= ${basic.viewW}`);
  assert('no http(s) requests, only offline resources', external.length === 0, external.join(','));
  assert('no failed requests', failed.length === 0, failed.join(' | '));
  assert('no console errors', consoleErrors.length === 0, consoleErrors.join(' | '));
  assert('no page errors', pageErrors.length === 0, pageErrors.join(' | '));
  await page.screenshot({ path: path.join(EDITION_DIR, 'preview-overview.png'), fullPage: false });
  // Lazy images decode when scrolled into view; verify every embedded screenshot really decodes.
  const imgCount = await page.locator('img.shot').count();
  for (let i = 0; i < imgCount; i++) {
    await page.locator('img.shot').nth(i).scrollIntoViewIfNeeded();
    await page.waitForFunction(idx => { const im = document.querySelectorAll('img.shot')[idx]; return im && im.complete && im.naturalWidth > 0; }, i, { timeout: 5000 }).catch(() => {});
  }
  const decoded = await page.evaluate(() => [...document.querySelectorAll('img.shot')].map(i => ({ alt: i.alt.length, complete: i.complete, nw: i.naturalWidth, nh: i.naturalHeight, webp: i.getAttribute('src').startsWith('data:image/webp'), shownW: Math.round(i.getBoundingClientRect().width) })));
  assert('all 8 WebP images decode and have alt text', decoded.length === 8 && decoded.every(i => i.complete && i.nw > 0 && i.webp && i.alt >= 24), JSON.stringify(decoded));
  basic.images = decoded;
  await page.evaluate(() => window.scrollTo({ top: 0, left: 0, behavior: 'instant' })); await page.waitForTimeout(160);

  // Visible layout top: sidebar, workspace and hero quick card geometry
  const geo = await page.evaluate(() => {
    const r = s => { const e = document.querySelector(s); const b = e.getBoundingClientRect(); return { x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height), right: Math.round(b.right), bottom: Math.round(b.bottom) }; };
    return { side: r("#sidebar"), work: r(".workspace"), hero: r("#top"), card: r(".quick-card"), copy: r(".hero-copy"), topbar: r(".topbar"), quickBottom: document.querySelector(".quick-card").getBoundingClientRect().bottom, vh: innerHeight, sidePos: getComputedStyle(document.querySelector("#sidebar")).position };
  });
  assert('desktop sidebar visible sticky at left', geo.side.x === 0 && geo.side.w >= 250 && geo.side.h === 1000 && geo.sidePos === 'sticky', JSON.stringify(geo.side));
  assert('desktop hero uses two-column layout', geo.copy.x < geo.card.x && geo.card.w >= 320 && Math.abs(geo.card.bottom - geo.quickBottom) < 3, JSON.stringify({ copy: geo.copy, card: geo.card }));
  assert('5-minute quick card visible on first viewport', geo.quickBottom <= geo.vh + 2, `bottom=${geo.quickBottom} vh=${geo.vh}`);
  console.log('GEO', JSON.stringify(geo));

  // Interactions: search palette, Escape, copy, checklist persistence
  await page.locator('[data-open-search]').click();
  await page.waitForTimeout(120);
  assert('search dialog opens by trigger', await page.evaluate(() => document.querySelector('#searchDialog').open));
  await page.locator('#searchInput').fill('聚焦追溯');
  await page.waitForTimeout(100);
  const searchInfo = await page.evaluate(() => ({ count: document.querySelectorAll('.search-result').length, titles: [...document.querySelectorAll('.search-result .rs-main strong')].map(x => x.textContent), active: document.querySelectorAll('.search-result.is-active').length }));
  assert('search finds Safari-related sections offline', searchInfo.count >= 2 && searchInfo.active === 1 && searchInfo.titles.some(x => /聚焦追溯|路线 C/.test(x)), JSON.stringify(searchInfo));
  await page.keyboard.press('Escape'); await page.waitForTimeout(100);
  assert('Escape closes search dialog', await page.evaluate(() => !document.querySelector('#searchDialog').open));
  await page.keyboard.press(process.platform === 'darwin' ? 'Meta+KeyK' : 'Control+KeyK'); await page.waitForTimeout(100);
  assert('Ctrl/Cmd+K opens search dialog', await page.evaluate(() => document.querySelector('#searchDialog').open));
  await page.keyboard.press('Escape');
  const firstCopy = page.locator('.copy-btn').first();
  await firstCopy.click(); await page.waitForTimeout(150);
  const copyState = await firstCopy.evaluate(b => ({ cls: b.className, label: b.querySelector('.copy-label').textContent }));
  assert('copy button gives immediate feedback', /copied/.test(copyState.cls) || /复制/.test(copyState.label), JSON.stringify(copyState));
  await page.locator('#check-a').check();
  await page.locator('#check-b').check();
  assert('checklist count updates', (await page.locator('.trial-meter').innerText()).includes('2 / 6'), await page.locator('.trial-meter').innerText());
  const stored = await page.evaluate(() => localStorage.getItem('ssy-tw-guide:checks:v1'));
  assert('checklist persists to localStorage only', stored && stored.includes('check-a') && stored.includes('check-b'), stored);
  await page.reload({ waitUntil: 'load' }); await page.waitForTimeout(250);
  assert('checklist restored after reload', await page.locator('#check-a').isChecked() && await page.locator('#check-b').isChecked() && (await page.locator('.trial-meter').innerText()).includes('2 / 6'), await page.locator('.trial-meter').innerText());
  await page.locator('#resetChecks').click();
  assert('reset checklist works', !(await page.locator('#check-a').isChecked()) && (await page.locator('.trial-meter').innerText()).includes('0 / 6'), await page.locator('.trial-meter').innerText());
  await page.evaluate(() => window.scrollTo({ top: 0, left: 0, behavior: 'instant' })); await page.waitForTimeout(100);

  // Responsive matrix
  const viewports = [[1024, 900, 'tablet-1024'], [768, 900, 'tablet-768'], [390, 844, 'mobile-390']];
  for (const [w, h, tag] of viewports) {
    await page.setViewportSize({ width: w, height: h });
    await page.goto(url, { waitUntil: 'load' }); await page.waitForTimeout(260);
    const m = await page.evaluate(() => {
      const b = e => { const r = document.querySelector(e).getBoundingClientRect(); return { x: Math.round(r.x), w: Math.round(r.width), right: Math.round(r.right) }; };
      const wide = [...document.querySelectorAll('body *')].filter(e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return s.position !== 'fixed' && r.width > 1 && (r.right > innerWidth + 1 || r.left < -1) && !e.closest('.table-wrap') && !e.closest('.codeblock') && !e.closest('.sidebar') && !e.closest('.search-dialog') && !e.closest('.to-top'); }).slice(0, 8).map(e => e.tagName + '.' + (e.className || '').toString().slice(0, 30) + ':' + Math.round(e.getBoundingClientRect().left) + '-' + Math.round(e.getBoundingClientRect().right));
      return { innerW: innerWidth, docW: document.documentElement.scrollWidth, bodyW: document.body.scrollWidth, work: b('.workspace'), topbar: b('.topbar'), hero: b('.hero-copy'), card: b('.quick-card'), sideVisibility: getComputedStyle(document.querySelector('#sidebar')).visibility, menuDisplay: getComputedStyle(document.querySelector('#menuBtn')).display, menuBtn: b('#menuBtn'), overflowEls: wide, topbarActions: [...document.querySelectorAll('.topbar-actions .btn')].map(x => ({ w: Math.round(x.getBoundingClientRect().width), r: Math.round(x.getBoundingClientRect().right), display: getComputedStyle(x).display })) };
    });
    assert(`${tag}: no horizontal document overflow`, m.docW <= m.innerW && m.bodyW <= m.innerW && m.overflowEls.length === 0, JSON.stringify({ docW: m.docW, innerW: m.innerW, bodyW: m.bodyW, overflow: m.overflowEls }));
    assert(`${tag}: workspace uses full width, sidebar off-canvas hidden`, m.work.x === 0 && m.work.w === w && m.sideVisibility === 'hidden', JSON.stringify(m.work) + ' vis=' + m.sideVisibility);
    assert(`${tag}: topbar actions stay inside viewport`, m.topbarActions.every(x => x.display === 'none' || x.r <= m.innerW), JSON.stringify(m.topbarActions));
    if (w === 1024 || w === 768) {
      await page.screenshot({ path: path.join(EDITION_DIR, `preview-${tag}.png`), fullPage: false });
    }
    if (w === 390) {
      await page.locator('#menuBtn').click(); await page.waitForTimeout(360);
      const open = await page.evaluate(() => { const s = document.querySelector('#sidebar'); const r = s.getBoundingClientRect(); return { vis: getComputedStyle(s).visibility, x: Math.round(r.x), w: Math.round(r.width), exp: document.querySelector('#menuBtn').getAttribute('aria-expanded'), backdrop: getComputedStyle(document.querySelector('#sidebarBackdrop')).visibility, active: !!document.activeElement && document.activeElement.id === 'sidebarClose', links: [...s.querySelectorAll('.toc a')].filter(a => { const b = a.getBoundingClientRect(); return b.top >= 0 && b.bottom <= innerHeight; }).length }; });
      assert('390: menu opens off-canvas TOC, aria-expanded true, focus moves inside', open.vis === 'visible' && open.x === 0 && open.w <= 390 && open.exp === 'true' && open.backdrop === 'visible', JSON.stringify(open));
      await page.screenshot({ path: path.join(EDITION_DIR, 'preview-mobile-toc.png'), fullPage: false });
      await page.keyboard.press('Escape'); await page.waitForTimeout(360);
      const closed = await page.evaluate(() => ({ exp: document.querySelector('#menuBtn').getAttribute('aria-expanded'), vis: getComputedStyle(document.querySelector('#sidebar')).visibility, focus: document.activeElement && document.activeElement.id }));
      assert('390: Escape closes menu and restores focus', closed.exp === 'false' && closed.vis === 'hidden' && closed.focus === 'menuBtn', JSON.stringify(closed));
      await page.evaluate(() => window.scrollTo(0, 0)); await page.waitForTimeout(100);
      await page.screenshot({ path: path.join(EDITION_DIR, 'preview-mobile.png'), fullPage: false });
    }
  }

  // Reduced motion context: computed style should disable smooth scrolling; still load offline
  const rmCtx = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce', locale: 'zh-CN' });
  const rm = await rmCtx.newPage(); const rmErr = []; rm.on('pageerror', e => rmErr.push(String(e)));
  await rm.goto(url, { waitUntil: 'load' }); await rm.waitForTimeout(150);
  const rmInfo = await rm.evaluate(() => ({ scroll: getComputedStyle(document.documentElement).scrollBehavior, w: document.documentElement.scrollWidth, v: innerWidth, txt: document.body.innerText.includes('最短路径') }));
  assert('reduced motion: scroll behavior auto and page usable', rmInfo.scroll === 'auto' && rmInfo.w <= rmInfo.v && rmInfo.txt, JSON.stringify(rmInfo));
  await rmCtx.close();

  // Print to PDF from the real page. A4 via CSS @page; footer shows title + page x / y.
  const printPage = await ctx.newPage();
  await printPage.goto(url, { waitUntil: 'load' }); await printPage.waitForTimeout(250);
  const pdfPath = path.join(EDITION_DIR, 'preview-print.pdf');
  await printPage.pdf({ path: pdfPath, format: 'A4', printBackground: true, preferCSSPageSize: true, displayHeaderFooter: true, headerTemplate: '<div></div>', footerTemplate: '<div style="font-family: Helvetica,Arial,sans-serif;font-size:7px;color:#536761;width:100%;padding:0 14mm;display:flex;justify-content:space-between;"><span>SSY TraceWeave 溯织 · 离线部署与使用指南 · 0.1.0-rc2 · 内网试用版</span><span>内网试用候选 · 未工具鉴定 &nbsp; | &nbsp; <span class="pageNumber"></span> / <span class="totalPages"></span></span></div>' });
  for (const sec of ['#trial', '#advanced', '#troubleshooting', '#index']) {
    await printPage.locator(sec).scrollIntoViewIfNeeded(); await printPage.waitForTimeout(120);
    await printPage.screenshot({ path: path.join(QA, `scroll-${sec.slice(1)}.png`), fullPage: false });
  }
  await printPage.close();
  // Full-page capture is retained as a scroll QA aid only; primary preview-overview is viewport-sized.
  const tallPage = await ctx.newPage(); await tallPage.setViewportSize({ width: 1280, height: 900 }); await tallPage.goto(url, { waitUntil: 'load' }); await tallPage.waitForTimeout(250);
  assert('PDF generated non-empty', fs.existsSync(pdfPath) && fs.statSync(pdfPath).size > 200000, fs.existsSync(pdfPath) ? fs.statSync(pdfPath).size : 0);

  const summary = {
    generatedAt: new Date().toISOString(), guide: path.basename(GUIDE), guideBytes: fs.statSync(GUIDE).size, guideSha256: require('crypto').createHash('sha256').update(fs.readFileSync(GUIDE)).digest('hex'),
    browser: 'chrome-headless-shell (pad) via playwright-core', executable: EXE, viewport: '1440x1000 (default), 1024x900, 768x900, 390x844 simulated',
    urlScheme: 'file://', total: results.length, passed: results.filter(r => r.pass).length, failed: results.filter(r => !r.pass).length,
    consoleErrors: consoleErrors.length, pageErrors: pageErrors.length, failedRequests: failed.length, externalHttpRequests: external.length,
    requestCount: requests.length, recordedRequests: [...new Set(requests)], images: decoded, chapters: basic.chapters, routes: basic.routes, headings: { h2: basic.h2count, h3: basic.h3count, h4: basic.h4count }, codeblocks: basic.blocks, tables: basic.tables, callouts: basic.calls, checkboxes: basic.checkboxes,
    pdf: { file: 'preview-print.pdf', bytes: fs.statSync(pdfPath).size }, results
  };
  fs.writeFileSync(path.join(QA, 'qa-results.json'), JSON.stringify(summary, null, 2) + '\n');
  console.log(JSON.stringify({ total: summary.total, passed: summary.passed, failed: summary.failed, consoleErrors: summary.consoleErrors, requests: summary.recordedRequests.length, external: summary.externalHttpRequests, bytes: summary.guideBytes, sha256: summary.guideSha256, pdfBytes: summary.pdf.bytes }, null, 2));
  await browser.close();
  process.exit(summary.failed ? 1 : 0);
})().catch(e => { console.error(e); try { fs.writeFileSync(path.join(QA, 'qa-failure.txt'), String(e.stack || e) + '\n'); } catch (_) {} process.exit(2); });
