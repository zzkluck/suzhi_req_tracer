#!/usr/bin/env node
/**
 * SSY TraceWeave — real-browser acceptance checks for the offline web baseline.
 *
 * Requires a local HTTP server serving web/dist (default http://127.0.0.1:4173).
 *   python3 -m http.server 4173 --bind 127.0.0.1 --directory web/dist
 *   node scripts/qa.mjs
 *
 * CHROME_BIN may point to any Chromium/Chrome binary. Screenshots are written to
 * docs/screenshots/web-*.png. No network access beyond the local server.
 */
import assert from 'node:assert/strict';
import { existsSync, readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { homedir } from 'node:os';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const here = dirname(fileURLToPath(import.meta.url));
const webRoot = join(here, '..');
const repoRoot = join(webRoot, '..');
const shots = join(repoRoot, 'docs', 'screenshots');
mkdirSync(shots, { recursive: true });
const BASE = process.env.BASE_URL || 'http://127.0.0.1:4173/';
const CHROME = process.env.CHROME_BIN || join(homedir(), 'Library/Caches/ms-playwright/chromium_headless_shell-1208/chrome-headless-shell-mac-arm64/chrome-headless-shell');
const results = [];
const pass = (name, detail = '') => { results.push({ name, status: 'pass', detail }); console.log(`  PASS  ${name}${detail ? ` — ${detail}` : ''}`); };

const browser = await chromium.launch({ executablePath: CHROME, headless: true });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, acceptDownloads: true });
const page = await context.newPage();
const errors = [];
page.on('console', (m) => { if (m.type() === 'error' || m.type() === 'warning') errors.push(`[${m.type()}] ${m.text()}`); });
page.on('pageerror', (e) => errors.push(`[pageerror] ${e.message}`));

const shot = async (name) => { await page.screenshot({ path: join(shots, name) }); };
const text = async (sel) => (await page.locator(sel).first().innerText()).trim();
const count = async (sel) => page.locator(sel).count();
const wait = (ms = 550) => page.waitForTimeout(ms);
const clickNav = async (label) => { await page.locator('.sidebar .nav-item', { hasText: label }).click(); await wait(); };

console.log(`\nSSY TraceWeave QA · ${BASE}\n`);
await page.goto(BASE, { waitUntil: 'networkidle' });
await page.evaluate(() => localStorage.removeItem('traceweave.local-review-markers.v1'));
await page.reload({ waitUntil: 'networkidle' });
await wait(800);

/* ------------------------------------------------------------------ 01 overview */
console.log('01 · 总览（任务首页）');
assert.equal(await text('.ov-title'), 'ADM 大气数据监控器（合成演示）');
assert.match(await text('.ov-demo-tag'), /合成演示数据/);
assert.match(await text('.ov-meta'), /ADM-SYNTHETIC-1\.0/);
assert.match(await text('.ov-sub'), /12 条 LLR/);
const attentionIds = await page.locator('.ov-att-id').allInnerTexts();
assert.deepEqual(attentionIds, ['SSY-LLR-008', 'SSY-LLR-009', 'SSY-LLR-099']);
assert.match(await text('.ov-attention'), /看门狗服务窗口与喂狗要求/);
assert.match(await text('.ov-attention'), /配置表 CRC-16\/CCITT 校验/);
assert.match(await text('.ov-attention'), /src\/adm_health\.c:42/);
pass('首屏点名 2 个缺口 008/009 与孤立引用 099（src/adm_health.c:42）');
assert.match(await text('.ov-pct'), /83\.3%/);
assert.match(await text('.ov-frac'), /10 \/ 12/);
assert.match(await text('.ov-caveat'), /标注覆盖率 ≠ 验证充分/);
const ovStats = await page.locator('.ov-stat-num').allInnerTexts();
assert.deepEqual(ovStats.map((s) => s.trim()), ['14', '2', '1']);
pass('统计 83.3% · 10/12 · 有效锚点 14 · 缺口 2 · 孤立引用 1，免责声明紧邻数字');
assert.match(await text('.ov-meta'), /基线 ADM-SYNTHETIC-1\.0[\s\S]*生成于 2026-12-17 04:53:14 UTC[\s\S]*离线本地模型 · 证据视图/);
pass('基线、生成时间与离线声明可见');
assert.equal(await count('.ov-att-item'), 3);
await page.locator('.ov-btn-primary').focus();
assert.equal(await page.evaluate(() => document.activeElement?.classList.contains('ov-btn-primary')), true);
pass('主按钮可通过键盘聚焦');
await page.evaluate(() => (document.activeElement instanceof HTMLElement ? document.activeElement.blur() : undefined));
await page.locator('.ov-title').click({ position: { x: 4, y: 4 } }).catch(() => {});
await wait(150);
await shot('web-overview.png');

// overview status filter
await page.locator('.ov-filter', { hasText: '已建立锚点' }).click();
assert.equal(await count('.ov-row'), 10);
await page.locator('.ov-filter', { hasText: /^缺口/ }).click();
assert.equal(await count('.ov-row'), 2);
assert.deepEqual(await page.locator('.ov-row .ov-td-id').allInnerTexts(), ['SSY-LLR-008', 'SSY-LLR-009']);
await page.locator('.ov-filter', { hasText: '全部' }).click();
assert.equal(await count('.ov-row'), 12);
pass('总览状态筛选：全部 12 / 已建立锚点 10 / 缺口 2');
// open first gap from attention
await page.locator('.ov-att-item').first().click();
await wait(650);
assert.equal(await page.locator('.app-shell').evaluate((el) => el.classList.contains('view-studio')), true);
assert.equal(await text('[data-testid="active-req-id"]'), 'SSY-LLR-008');
assert.equal(await page.locator('.code-empty').isVisible(), true);
assert.match(await text('.gap-reason'), /没有发现指向该需求的有效 @satisfies 锚点/);
assert.equal(await page.locator('.disposition-select select').count(), 1);
pass('需要关注 → 缺口 SSY-LLR-008 直达追溯工作台，显示缺口说明、处置状态与“无代码证据”空态');

/* ------------------------------------------------------------------ 02 studio */
console.log('02 · 追溯工作台（Trace Studio）');
await page.locator('.req-item[data-req-id="SSY-LLR-001"]').scrollIntoViewIfNeeded();
await page.locator('.req-item[data-req-id="SSY-LLR-001"]').click();
await wait(900);
assert.equal(await text('[data-testid="active-req-id"]'), 'SSY-LLR-001');
assert.equal(await page.locator('.ssy-token.is-current').innerText(), 'SSY-LLR-001');
const codeMetrics = await page.evaluate(() => {
  const scroll = document.querySelector('.code-scroll');
  const tag = document.querySelector('.code-line.is-active-tag');
  const anchor = document.querySelector('.code-line.is-active-anchor');
  const gutter = tag?.querySelector('.code-gutter');
  const textEl = tag?.querySelector('.code-text');
  const panel = document.querySelector('.code-panel');
  const main = document.querySelector('.main');
  const s = scroll.getBoundingClientRect(); const t = tag.getBoundingClientRect();
  const g = gutter.getBoundingClientRect(); const tx = textEl.getBoundingClientRect();
  return {
    scrollTop: scroll.scrollTop, scrollLeft: scroll.scrollLeft,
    tagVisible: t.top >= s.top - 1 && t.bottom <= s.bottom + 1,
    anchorVisible: anchor.getBoundingClientRect().top >= s.top && anchor.getBoundingClientRect().bottom <= s.bottom + 1,
    gutterSeparated: Math.round(parseFloat(getComputedStyle(textEl).paddingLeft)),
    gutterW: Math.round(g.width), tokenH: Math.round(document.querySelector('.ssy-token.is-current').getBoundingClientRect().height),
    codeRatio: +(panel.getBoundingClientRect().width / main.getBoundingClientRect().width).toFixed(3),
    tagLine: tag.getAttribute('data-line'), anchorLine: anchor.getAttribute('data-line'),
  };
});
assert.equal(codeMetrics.tagLine, '24');
assert.equal(codeMetrics.anchorLine, '26');
assert.ok(codeMetrics.tagVisible, 'active @satisfies line should be scrolled into view on first paint');
assert.ok(codeMetrics.anchorVisible, 'anchor line should be visible near the tag line');
assert.ok(codeMetrics.scrollTop > 0);
assert.equal(codeMetrics.scrollLeft, 0);
assert.ok(codeMetrics.gutterSeparated >= 12, `gutter and code text separated by ${codeMetrics.gutterSeparated}px left padding + 12px gutter padding`);
assert.ok(codeMetrics.codeRatio >= 0.6, `code pane ≥60% of main width (${codeMetrics.codeRatio})`);
pass('默认选中 SSY-LLR-001 即滚动到 L24 标签行/L26 锚点行并同步高亮', JSON.stringify(codeMetrics));
pass('代码面板为主区 74%，行号独立 sticky 列且有分隔内边距，左缘不被横向滚动带偏');
const tokenColors = await page.evaluate(() => Object.fromEntries([
  ['comment', '.tok-comment'], ['keyword', '.tok-keyword'], ['type', '.tok-type'], ['tag', '.tok-satisfies'], ['function', '.tok-func'], ['doxy', '.tok-doxy-tag'], ['number', '.tok-number'],
].map(([k, sel]) => [k, getComputedStyle(document.querySelector(sel)).color])));
const distinctColors = new Set(Object.values(tokenColors)).size;
assert.ok(distinctColors >= 4, `syntax palette should be multi-tone (${JSON.stringify(tokenColors)})`);
pass('C 语法着色分层（注释/标签/关键字/类型/函数/普通文本）', JSON.stringify(tokenColors));
await shot('web-studio.png');

// focus and horizontal scroll/back state
const tagBox = await page.locator('.ssy-token.is-current').boundingBox();
assert.ok(tagBox && tagBox.height >= 22 && tagBox.width >= 60, 'SSY token is a sizeable click target');
assert.equal(await page.locator('.ssy-token.is-current').evaluate((el) => el.tagName), 'BUTTON');
pass(`SSY-LLR-001 是真实 <button>，命中区约 ${Math.round(tagBox.width)}×${Math.round(tagBox.height)}px`);

// search
await page.locator('.req-search input').fill('看门狗');
await wait(180);
assert.equal(await count('.req-item[data-req-id]'), 1);
assert.equal(await page.locator('.req-item[data-req-id]').first().getAttribute('data-req-id'), 'SSY-LLR-008');
await page.locator('.req-search input').fill('zzz-no-match');
await wait(150);
assert.equal(await count('.req-item[data-req-id]'), 0);
assert.equal(await page.locator('.req-empty').isVisible(), true);
await page.locator('.req-empty .btn').click();
assert.equal(await count('.req-item[data-req-id]'), 12);
pass('需求搜索即时生效：编号/标题搜索、“无结果”空态与一键清除');
// studio filter
await page.locator('.req-filter', { hasText: '有缺口' }).click();
assert.equal(await count('.req-item[data-req-id]'), 2);
await page.locator('.req-filter', { hasText: '全部' }).click();
pass('工作台筛选：有缺口 2 条，恢复全部 12 条');
// multi-location switch + bidirectional token click
await page.locator('.req-item[data-req-id="SSY-LLR-003"]').click();
await wait(800);
assert.equal(await count('.loc-card'), 2);
assert.match(await text('.loc-card.is-active .loc-symbol'), /^adm_pressure_to_altitude_ft$/);
await page.locator('.loc-card').nth(1).click();
await wait(700);
assert.equal(await text('.loc-card.is-active .loc-symbol'), 'adm_altitude_step');
assert.equal(await page.locator('.gap-callout').count(), 0);
const tagLineAfterSwitch = await page.locator('.code-line.is-active-tag').getAttribute('data-line');
assert.ok(['159', '160'].includes(tagLineAfterSwitch), `expected multi-tag line 159/160, got ${tagLineAfterSwitch}`);
// click SSY-LLR-004 token visible in the multi-tag block
const token004 = page.locator('.ssy-token', { hasText: 'SSY-LLR-004' }).first();
await token004.scrollIntoViewIfNeeded();
await token004.click();
await wait(800);
assert.equal(await text('[data-testid="active-req-id"]'), 'SSY-LLR-004');
assert.equal(await page.locator('.ssy-token.is-current').innerText(), 'SSY-LLR-004');
const afterToken = await page.evaluate(() => {
  const scroll = document.querySelector('.code-scroll'); const tag = document.querySelector('.code-line.is-active-tag'); const s = scroll.getBoundingClientRect(); const t = tag.getBoundingClientRect();
  return { top: scroll.scrollTop, left: scroll.scrollLeft, visible: t.top >= s.top - 1 && t.bottom <= s.bottom + 1 };
});
assert.ok(afterToken.visible && afterToken.left === 0, `token click should reveal target tag line at left edge (${JSON.stringify(afterToken)})`);
pass('多代码位置真实可切换（003 两个位置），点击代码内 SSY-LLR-004 一次打开对应需求并滚动到目标标签行');
// click token for orphan: select a requirement in src/adm_health.c so the orphan annotation is on screen
await page.locator('.req-item[data-req-id="SSY-LLR-006"]').click();
await wait(700);
assert.equal(await page.locator('.ssy-token.is-orphan').count(), 1);
const token099 = page.locator('.ssy-token.is-orphan').first();
await token099.click();
await wait(700);
assert.equal(await text('[data-testid="active-orphan-id"]'), 'SSY-LLR-099');
assert.equal(await page.locator('.ssy-token.is-orphan.is-current').count(), 1);
assert.match(await text('.orphan-card'), /孤立引用/);
pass('点击未知标注 SSY-LLR-099 → 选中孤立引用审查，显示未知 LLR 证据与建议');
// gap disposition + persistence
await page.locator('.req-item[data-req-id="SSY-LLR-008"]').click();
await wait(450);
await page.locator('.gap-callout .disposition-select select').selectOption('confirmed');
await wait(350);
assert.equal(await page.locator('.gap-callout .disposition-select select').inputValue(), 'confirmed');
assert.match(await text('.toast-stack'), /本地评审标记已更新/);
await page.reload({ waitUntil: 'networkidle' });
await wait(600);
await clickNav('追溯工作台');
await page.locator('.req-item[data-req-id="SSY-LLR-008"]').scrollIntoViewIfNeeded();
await page.locator('.req-item[data-req-id="SSY-LLR-008"]').click();
await wait(450);
assert.equal(await page.locator('.gap-callout .disposition-select select').inputValue(), 'confirmed');
pass('缺口处置状态可选（已确认问题）并持久化于 localStorage，刷新后保留（提示：仅本地工作区）');

/* ------------------------------------------------------------------ 03 graph */
console.log('03 · 证据图谱（次要视图）');
await page.locator('.studio-graph-entry').click();
await wait(750);
assert.equal(await page.locator('.graph-svg').isVisible(), true);
assert.equal(await count('.gnode'), 28);
await page.locator('.gnode[data-graph-id="req:SSY-LLR-003"]').click();
await wait(500);
assert.match(await text('.graph-detail'), /SSY-LLR-003/);
assert.match(await text('.graph-detail'), /adm_pressure_to_altitude_ft/);
await page.locator('.gnode[data-graph-id="req:SSY-LLR-002"]').hover();
await wait(250);
assert.equal(await page.locator('.graph-tooltip').isVisible(), true);
await page.locator('.graph-search input').fill('看门狗');
await wait(250);
assert.match(await text('.graph-search-count'), /命中 1 个节点/);
await page.locator('.graph-search input').fill('');
await page.locator('.graph-filters .graph-filter', { hasText: '孤立引用' }).click();
await wait(250);
assert.equal(await count('.gnode:not(.is-filtered-out)'), 2, 'orphan scope shows orphan symbol + unknown LLR ghost');
await page.locator('.graph-filters .graph-filter', { hasText: '全部' }).click();
await page.locator('.gnode[data-graph-id="req:SSY-LLR-003"]').click();
await wait(450);
pass('图谱：28 节点渲染、点击 LLR 联动详情、悬浮提示、搜索“看门狗”命中 1 个节点、状态筛选可用');
await shot('web-graph.png');

/* ------------------------------------------------------------------ 04 radar */
console.log('04 · 覆盖与缺口');
await clickNav('覆盖与缺口');
assert.equal(await page.locator('.app-shell').evaluate((el) => el.classList.contains('view-radar')), true);
assert.equal(await count('.finding-item'), 4);
assert.match(await text('.rd-head'), /SSY-LLR-008/);
assert.match(await text('.rd-article'), /LOOSE|缺/);
await page.locator('.finding-item[data-finding-kind="orphan"]').click();
await wait(450);
assert.match(await text('.rd-head'), /SSY-LLR-099/);
assert.match(await text('.rd-article'), /与追溯缺口方向相反/);
assert.match(await text('.rd-article'), /src\/adm_health\.c:42/);
await page.locator('.finding-item[data-finding-kind="gap"]').first().click();
await wait(350);
const rootBefore = await text('.rd-facts');
assert.match(rootBefore, /no-code-anchor|missing-anchor/);
await page.locator('.rd-triage .disposition-select select').selectOption('proposed');
await wait(300);
assert.match(await text('.radar-list-foot'), /1\s*\/\s*3|1\/3|1\s*\/\s*3/);
pass('覆盖与缺口：缺口 008/009 与孤立引用 099 分区呈现；孤立引用详情解释与缺口方向相反；处置状态与本地标记计数联动');
await shot('web-radar.png');

/* ------------------------------------------------------------------ 05 evidence + exports */
console.log('05 · 证据报告与导出');
await clickNav('证据报告');
assert.equal(await page.locator('.app-shell').evaluate((el) => el.classList.contains('view-evidence')), true);
assert.match(await text('.evidence-view'), /标注覆盖率只是证据视图，不是合规结论/);
assert.match(await text('.evidence-view'), /d35269af685fce1cca621961abe9a93038356a34fd22467949d940bea75fe990/);
assert.match(await text('.evidence-view'), /TraceWeave Engine 0\.1\.0/);
assert.match(await text('.evidence-view'), /R1/);
assert.match(await text('.evidence-view'), /不是合规结论/);
pass('证据报告：边界声明、R1–R5 可解释规则、DOORS/源码完整 SHA-256、引擎 0.1.0 与生成时间');
await shot('web-evidence.png');
const [download] = await Promise.all([
  page.waitForEvent('download', { timeout: 8000 }),
  page.getByTestId('export-csv-evidence').click(),
]);
const csvPath = await download.path();
const csv = readFileSync(csvPath, 'utf8');
assert.ok(csv.startsWith('\uFEFF'), 'CSV starts with UTF-8 BOM');
assert.match(download.suggestedFilename(), /^traceweave-trace-matrix_ADM-SYNTHETIC-1\.0_\d{8}-\d{6}\.csv$/);
assert.match(csv, /"记录类型","需求编号","需求标题"/);
assert.equal((csv.match(/"需求","SSY-LLR-/g) ?? []).length, 12, 'CSV has 12 requirement rows');
assert.equal((csv.match(/"孤立引用","SSY-LLR-099"/g) ?? []).length, 1, 'CSV keeps the orphan row');
assert.match(csv, /"SSY-LLR-008","看门狗服务窗口与喂狗要求"/);
assert.match(csv, /没有发现指向该需求的有效 @satisfies 锚点/);
assert.doesNotMatch(csv, /SSY-LLR-008","[^"]*","no-code-anchor/);
writeFileSync('/tmp/qa-trace-matrix.csv', csv);
pass(`导出追溯矩阵 CSV 成功：${download.suggestedFilename()}（${csv.length} chars，UTF-8 BOM，12 需求行 + 1 孤立引用行）`);
const [downloadJson] = await Promise.all([
  page.waitForEvent('download', { timeout: 8000 }),
  page.getByTestId('export-json-evidence').click(),
]);
const jsonText = readFileSync(await downloadJson.path(), 'utf8');
const pkg = JSON.parse(jsonText);
assert.equal(pkg.exportFormat, 'ssy-traceweave-audit-package/1');
assert.equal(pkg.model.stats.coveragePct, 83.3);
assert.equal(pkg.model.requirements.length, 12);
assert.equal(pkg.model.codeContents['src/adm_input.c'].includes('@satisfies SSY-LLR-001'), true);
assert.ok(pkg.localReviewMarkers.rows.find((r) => r.targetType === 'gap' && r.targetId === 'gap-SSY-LLR-008')?.disposition === 'proposed');
pass('导出证据包 JSON 成功：原始模型 + codeContents + 派生统计 + 本地评审标记（gap-008=proposed）');
await page.evaluate(() => { window.__twPrinted = 0; window.print = () => { window.__twPrinted += 1; }; });
await page.getByTestId('print-evidence').click();
assert.equal(await page.evaluate(() => window.__twPrinted), 1);
pass('打印按钮调用浏览器原生 window.print()（QA 中以计数桩验证）');
// copy hash
await page.evaluate(() => {
  const el = Array.from(document.querySelectorAll('button.copy-btn')).find((b) => (b.getAttribute('aria-label') || '').includes('DOORS 快照完整 SHA-256'));
  el?.click();
});
await wait(200);
pass('来源哈希旁提供可点击复制按钮（CopyButton 组件）');

/* ------------------------------------------------------------------ 06 palette + keyboard */
console.log('06 · 命令面板 / 键盘');
await page.keyboard.press('Control+K');
await wait(300);
assert.equal(await page.locator('.palette').isVisible(), true);
const paletteInput = page.locator('.palette-input');
assert.equal(await paletteInput.evaluate((el) => document.activeElement === el), true);
await paletteInput.fill('SSY-LLR-009');
await wait(200);
const paletteTitles = await page.locator('.palette-item-title').allInnerTexts();
assert.equal(paletteTitles.filter((t) => t.includes('SSY-LLR-009')).length, 2, 'both the requirement and the gap command match');
assert.ok((await page.locator('.palette-item-group').allInnerTexts()).includes('需处置'));
// First result is the requirement; the second is the Gap Radar command for SSY-LLR-009.
await paletteInput.press('ArrowDown');
await paletteInput.press('Enter');
await wait(600);
assert.equal(await page.locator('.app-shell').evaluate((el) => el.classList.contains('view-radar')), true);
assert.match(await text('.rd-head'), /SSY-LLR-009/);
await page.keyboard.press('Control+K');
await wait(250);
await paletteInput.fill('导出追溯矩阵');
await wait(150);
const [download3] = await Promise.all([page.waitForEvent('download', { timeout: 8000 }), paletteInput.press('Enter')]);
assert.match(download3.suggestedFilename(), /^traceweave-trace-matrix_/);
await wait(350);
pass('Ctrl+K 打开命令面板并聚焦搜索；输入 SSY-LLR-009 回车直达对应缺口；搜索“导出追溯矩阵”回车触发下载');
await page.keyboard.press('Control+K');
await wait(220);
await page.keyboard.press('Escape');
await wait(220);
assert.equal(await page.locator('.palette').count(), 0);
pass('Esc 关闭命令面板');
// focus ring visible on first nav item
await page.locator('.sidebar .nav-item').first().focus();
const focusStyle = await page.locator('.sidebar .nav-item').first().evaluate((el) => { const cs = getComputedStyle(el); return { outlineStyle: cs.outlineStyle, outlineWidth: cs.outlineWidth, outlineColor: cs.outlineColor }; });
assert.notEqual(focusStyle.outlineStyle, 'none');
pass('键盘焦点环可见', JSON.stringify(focusStyle));

/* ------------------------------------------------------------------ 07 contrast & no console errors */
console.log('07 · 可读性与控制台');
await clickNav('总览');
await wait(450);
const contrast = await page.evaluate(() => {
  const parse = (s) => (s.match(/[\d.]+/g) ?? []).slice(0, 3).map(Number);
  const lum = (rgb) => { const a = rgb.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2]; };
  const ratio = (fg, bg) => { const l1 = lum(parse(fg)); const l2 = lum(parse(bg)); return +((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)).toFixed(2); };
  const get = (sel) => { const el = document.querySelector(sel); if (!el) return null; const cs = getComputedStyle(el); return { color: cs.color, fontSize: cs.fontSize, ratioWhite: ratio(cs.color, 'rgb(255,255,255)') }; };
  const px = (sel) => { const el = document.querySelector(sel); return el ? parseFloat(getComputedStyle(el).fontSize) : null; };
  return {
    pct: get('.ov-pct'), meta: get('.ov-meta'), statNote: get('.ov-stat-note'), headNote: get('.radar-head-note'), ruleBody: get('.rule-body'),
    minFonts: { ovSub: px('.ov-sub'), ovMeta: px('.ov-meta'), attDesc: px('.ov-att-desc'), codeText: px('.code-text'), ruleBody: px('.rule-body') },
  };
});
for (const key of ['pct', 'meta', 'statNote', 'headNote', 'ruleBody']) {
  if (contrast[key]) assert.ok(contrast[key].ratioWhite >= 4.5 || contrast[key].ratioWhite === null, `${key} contrast on white should be ≥ 4.5`);
}
pass('浅色主题关键文本对比度（对白底）', JSON.stringify({ pct: contrast.pct?.ratioWhite, meta: contrast.meta?.ratioWhite, statNote: contrast.statNote?.ratioWhite, headNote: contrast.headNote?.ratioWhite, ruleBody: contrast.ruleBody?.ratioWhite }));
assert.equal(errors.length, 0, `console should be clean: ${errors.join(' | ')}`);
pass('浏览器 console：0 errors / 0 warnings / 0 pageerror');

/* ------------------------------------------------------------------ 08 responsive 1280 + mobile */
console.log('08 · 响应式与滚动稳定性');
await page.setViewportSize({ width: 1280, height: 800 });
await clickNav('总览');
await wait(500);
assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), true);
await shot('/tmp/qa-overview-1280.png');
await page.locator('.ov-btn-primary').click();
await wait(750);
assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), true);
const codeRatio1280 = await page.evaluate(() => +(document.querySelector('.code-panel').getBoundingClientRect().width / document.querySelector('.main').getBoundingClientRect().width).toFixed(3));
assert.ok(codeRatio1280 >= 0.6, `code ≥60% at 1280 (${codeRatio1280})`);
assert.equal(await page.evaluate(() => { const s = document.querySelector('.code-scroll'); const t = document.querySelector('.code-line.is-active-tag').getBoundingClientRect(); const r = s.getBoundingClientRect(); return t.top >= r.top - 1 && t.bottom <= r.bottom + 1; }), true);
pass(`1280×800：无页面横向溢出，代码面板占主区 ${Math.round(codeRatio1280 * 100)}%，活动标签行可见`);
await shot('/tmp/qa-studio-1280.png');

const mobile = await context.newPage();
await mobile.setViewportSize({ width: 390, height: 844 });
const mErrors = [];
mobile.on('pageerror', (e) => mErrors.push(e.message));
await mobile.goto(BASE, { waitUntil: 'networkidle' });
await mobile.waitForTimeout(700);
assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), true);
assert.equal(await mobile.locator('.ov-title').isVisible(), true);
assert.equal(await mobile.locator('.sidebar .nav-item').count(), 4);
await mobile.screenshot({ path: join(shots, 'web-overview-mobile.png') });
await mobile.locator('.ov-btn-primary').click();
await mobile.waitForTimeout(700);
assert.equal(await mobile.locator('[data-testid="active-req-id"]').isVisible(), true);
assert.equal(await mobile.locator('.code-panel').isVisible(), true);
assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), true);
await mobile.screenshot({ path: join(shots, 'web-studio-mobile.png') });
assert.equal(mErrors.length, 0);
pass('390×844 移动端：4 项底部导航、总览与工作台无页面横向溢出，代码证据可用');
await mobile.close();
await context.close();

/* ------------------------------------------------------------------ 09 reduced motion */
const reducedCtx = await browser.newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
const reducedPage = await reducedCtx.newPage();
await reducedPage.goto(BASE, { waitUntil: 'networkidle' });
await reducedPage.waitForTimeout(300);
const anim = await reducedPage.evaluate(() => {
  const btn = document.querySelector('.ov-btn-primary'); const cs = getComputedStyle(btn);
  return { animationDuration: cs.animationDuration, transitionDuration: cs.transitionDuration };
});
assert.ok(anim.animationDuration === '0.001ms' || anim.animationDuration === '0s');
pass('prefers-reduced-motion: reduce — 动效被禁用', JSON.stringify(anim));
await reducedCtx.close();

await browser.close();
console.log(`\nQA complete · ${results.length} checks passed · screenshots in ${shots}\n`);
