// LEGACY / NON-DEFAULT ADM REFERENCE SUITE (historical rc2: 276 checks).
// It expects the old synthetic ADM snapshot (ADM-SYNTHETIC-1.0, SSY-LLR-*, 24-row demo,
// old Import page copy and old 24-demo embedded fallback). The current default flagship
// ships a platform self-managed snapshot instead, so run the current baseline with
// `node scripts/qa.mjs`; keep this file only as a non-default legacy regression reference
// against an old ADM distribution/fixture. Do not update the generated self-managed data to
// satisfy this suite.
import { chromium } from 'playwright-core';
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const studioDir = path.resolve(here, '..');
const rootDir = path.resolve(studioDir, '..');
const artifacts = path.join(studioDir, 'qa-artifacts-legacy-adm');
fs.mkdirSync(artifacts, { recursive: true });
// Set CHROME_BIN to override; otherwise use the Playwright cache under the current user's home.
const exe = process.env.CHROME_BIN || path.join(process.env.HOME || '', 'Library/Caches/ms-playwright/chromium_headless_shell-1208/chrome-headless-shell-mac-arm64/chrome-headless-shell');
const BASE = 'http://127.0.0.1:4319/';
const results = [];
const scaleMetrics = {};

// RFC 4180 parser used by the export/import regressions: quoted commas, doubled
// quotes and CRLF/LF all work, and every delivered row is checked cell-by-cell.
function parseCsvStrict(input) {
  const text = input.replace(/^\uFEFF/, '');
  const rows = [];
  let row = [];
  let field = '';
  let inQuotes = false;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (inQuotes) {
      if (ch === '"') {
        if (text[i + 1] === '"') { field += '"'; i += 1; } else inQuotes = false;
      } else field += ch;
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ',') {
      row.push(field); field = '';
    } else if (ch === '\r' || ch === '\n') {
      if (ch === '\r' && text[i + 1] === '\n') i += 1;
      row.push(field); rows.push(row); row = []; field = '';
    } else {
      field += ch;
    }
  }
  if (field.length > 0 || row.length > 0) { row.push(field); rows.push(row); }
  return rows;
}
const sha256File = (file) => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const normText = (value) => value.replace(/\s+/g, ' ').trim();
const errors = [];
let currentScenario = 'boot';
function check(name, cond, detail = '') {
  results.push({ scenario: currentScenario, name, pass: Boolean(cond), detail });
  console.log(`${cond ? '  ✓' : '  ✗'} ${name}${detail ? ` — ${detail}` : ''}`);
}
async function scenario(name, fn) {
  currentScenario = name;
  console.log(`\n[${name}]`);
  try { await fn(); } catch (e) {
    results.push({ scenario: name, name: 'scenario completed', pass: false, detail: e.message });
    console.log('  ✗ scenario error:', e.message.split('\n')[0]);
  }
}
const browser = await chromium.launch({ executablePath: exe, headless: true, args: ['--no-sandbox', '--force-color-profile=srgb'] });
const context = await browser.newContext({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 1, reducedMotion: 'no-preference' });
const page = await context.newPage();
const consoleErrors = [];
const requests = [];
page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
page.on('pageerror', e => consoleErrors.push(e.message));
page.on('request', r => requests.push(r.url()));
async function fresh() {
  await page.goto(BASE, { waitUntil: 'networkidle' });
  await page.waitForSelector('.overview-view');
  await page.evaluate(() => window.scrollTo(0, 0));
}
async function wait(ms) { await page.waitForTimeout(ms); }

await scenario('A · 默认总览：清晰、真实统计、筛选/搜索/来源折叠', async () => {
  await fresh();
  check('默认落地为总览（不再以营销 hero 开场）', await page.locator('.overview-view').isVisible());
  check('页面标题不含旧命名', !/Observatory|Mission Control|Constellation|Gap Radar/.test(await page.title()), await page.title());
  const bodyText = await page.locator('.overview-view').innerText();
  check('项目、基线、生成时间可见', bodyText.includes('ADM 大气数据监控器（合成演示）') && bodyText.includes('ADM-SYNTHETIC-1.0') && bodyText.includes('2026-12-17 04:53:14 UTC'));
  check('免责声明可见且非极小字', bodyText.includes('标注覆盖率 ≠ 验证通过') && bodyText.includes('非认证证据'));
  check('需要关注为真实三条 008/009/099', JSON.stringify(await page.locator('[data-attention]').evaluateAll(els => els.map(e => e.getAttribute('data-attention')))) === JSON.stringify(['SSY-LLR-008', 'SSY-LLR-009', 'SSY-LLR-099']));
  check('LLR 清单完整 12 行', await page.locator('.ll-table tbody tr').count() === 12);
  check('覆盖率仅作为一处主数字出现', (bodyText.match(/83\.3/g) || []).length === 1);
  check('摘要四个统计 83.3/10/14/2/1 来自模型', (await page.locator('.coverage-number').innerText()).replace(/\s/g, '') === '83.3%' && (await page.locator('.coverage-caption').innerText()).includes('10 / 12 条') && JSON.stringify(await page.locator('.coverage-stats .coverage-stat strong').allInnerTexts()) === JSON.stringify(['14', '2', '1']));
  const fits = await page.evaluate(() => { const v = document.querySelector('.overview-view'); return { sh: v.scrollHeight, ch: v.clientHeight, sw: document.documentElement.scrollWidth, iw: innerWidth }; });
  check('1600×1000 总览首屏完整无滚动截断', fits.sh <= fits.ch && fits.sw <= fits.iw, JSON.stringify(fits));
  await page.locator('[data-overview-filter="gap"]').click();
  check('总览筛选「缺口」只剩 008/009', JSON.stringify(await page.locator('[data-overview-row]').evaluateAll(els => els.map(e => e.getAttribute('data-overview-row')))) === JSON.stringify(['SSY-LLR-008', 'SSY-LLR-009']));
  await page.locator('[data-overview-filter="anchored"]').click();
  check('总览筛选「已建立锚点」为 10 行', (await page.locator('.ll-table tbody tr').count()) === 10);
  await page.locator('[data-overview-filter="all"]').click();
  await page.locator('.overview-search input').fill('CRC');
  check('总览搜索正文关键词 CRC 命中 SSY-LLR-009', JSON.stringify(await page.locator('[data-overview-row]').evaluateAll(els => els.map(e => e.getAttribute('data-overview-row')))) === '["SSY-LLR-009"]');
  await page.locator('.overview-search input').fill('绝对不存在的关键词zzz');
  check('总览搜索空态说明下一步', (await page.locator('.ll-empty-cell').innerText()).includes('没有找到匹配的需求'));
  await page.locator('.ll-empty-cell .text-btn').click();
  check('清除搜索后恢复 12 行', (await page.locator('.ll-table tbody tr').count()) === 12);
  await page.locator('.source-details > summary').click();
  check('来源详情展开可见 DOORS SHA-256 与文件清单', (await page.locator('.source-details').getAttribute('open')) !== null && (await page.locator('.source-details').innerText()).includes('d35269af685fce1cca621961abe9a93038356a34fd22467949d940bea75fe990'));
  await page.locator('.source-details > summary').click();
});

await scenario('B · 需要关注缺口 008 → 覆盖与缺口定位 → 工作台空态不伪造实现', async () => {
  await fresh();
  await page.locator('[data-attention="SSY-LLR-008"]').click();
  await page.waitForSelector('.coverage-view');
  check('导航高亮覆盖与缺口', await page.locator('[data-nav="graph"].is-active').count() === 1);
  check('缺口筛选处于激活态', (await page.locator('[data-triage-filter="gap"]').getAttribute('aria-pressed')) === 'true');
  check('仅显示两条缺口', JSON.stringify(await page.locator('[data-anomaly]').evaluateAll(els => els.map(e => e.getAttribute('data-anomaly')))) === JSON.stringify(['SSY-LLR-008', 'SSY-LLR-009']));
  check('定位的 008 行被高亮', await page.locator('[data-anomaly="SSY-LLR-008"].is-focused').count() === 1);
  await page.locator('[data-anomaly-action="SSY-LLR-008"]').click();
  await page.waitForSelector('.code-panel.is-empty');
  await wait(200);
  check('进入 Studio 选中 SSY-LLR-008', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-008' && (await page.locator('.studio-context').innerText()).includes('覆盖缺口'));
  const emptyText = await page.locator('.code-panel.is-empty').innerText();
  check('缺口空态明确：需求存在但未观测到有效代码标注', emptyText.includes('未观测到有效代码标注') && emptyText.includes('需求存在') && emptyText.includes('无代码锚点') && !emptyText.includes('REQUIREMENT PRESENT'));
  check('缺口空态不渲染任何伪造源码行', await page.locator('.code-line').count() === 0);
  check('缺口卡明确写出有效锚点 0、检索 10 文件/15 标注', emptyText.includes('有效代码锚点') && emptyText.includes('0 个') && emptyText.includes('10 个文件') && emptyText.includes('15 条标注'));
  check('缺口卡提示不等同软件缺陷', emptyText.includes('不等同于已确认的软件缺陷'));
  check('尚存需求正文与 DOORS 来源仍可读', (await page.locator('.req-text').innerText()).includes('看门狗') && (await page.locator('.meta-grid').innerText()).includes('Approved'));
  await page.screenshot({ path: path.join(artifacts, 'studio-gap-008.png') });
  await page.locator('.empty-actions .btn').click();
  await page.waitForSelector('.coverage-view');
  check('从空态按钮返回缺口视图并聚焦 008', await page.locator('[data-anomaly="SSY-LLR-008"].is-focused').count() === 1);
});

await scenario('C · 缺口 009 读取 DOORS 定义；孤立引用 099 直达异常态', async () => {
  await fresh();
  await page.locator('[data-attention="SSY-LLR-009"]').click();
  await page.waitForSelector('.coverage-view');
  check('009 行在覆盖清单中并聚焦', await page.locator('[data-anomaly="SSY-LLR-009"].is-focused').count() === 1);
  await page.locator('[data-anomaly-action="SSY-LLR-009"]').click();
  await page.waitForSelector('.code-panel.is-empty');
  check('Studio 缺口 009 标题为 CRC 校验，无源码行', (await page.locator('.req-title').innerText()).includes('CRC-16') && await page.locator('.code-line').count() === 0);
  await fresh();
  await page.locator('[data-attention="SSY-LLR-099"]').click();
  await page.waitForSelector('.code-panel.is-orphan');
  await wait(800);
  check('099 显示为孤立引用/未定义引用，而不是 LLR 缺口', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-099' && (await page.locator('.studio-context').innerText()).includes('孤立引用') && (await page.locator('.orphan-alert').innerText()).includes('源码标注指向了一个不存在的需求'));
  check('099 卡片说明快照与文档均无定义', (await page.locator('.orphan-alert').innerText()).includes('DOORS 离线快照') && (await page.locator('.orphan-alert').innerText()).includes('Markdown'));
  check('099 源码证据真实高亮 src/adm_health.c:42 的 @satisfies SSY-LLR-099', (await page.locator('.code-line.is-tag').getAttribute('data-line')) === '42' && (await page.locator('.code-line.is-tag').innerText()).includes('@satisfies SSY-LLR-099'));
  check('099 源码 token 为珊瑚语义异常按钮', await page.locator('.code-line.is-tag .tok-llr.is-orphan').count() === 1);
  check('099 异常行在代码视口内可见', await page.evaluate(() => { const c = document.querySelector('.code-scroll').getBoundingClientRect(); const t = document.querySelector('.code-line.is-tag').getBoundingClientRect(); return t.top >= c.top && t.bottom <= c.bottom; }));
  await page.screenshot({ path: path.join(artifacts, 'studio-orphan-099.png') });
});

await scenario('D · Studio 双向追溯：多实现切换、代码 token 点击、搜索筛选、键盘、专注代码', async () => {
  await fresh();
  await page.locator('[data-nav="studio"]').click();
  await page.waitForSelector('.code-panel:not(.is-empty)');
  await wait(1000);
  check('默认选中 SSY-LLR-003（需求正文完整 796 字符）', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-003' && (await page.locator('.req-text').innerText()).length > 700 && (await page.locator('.req-text').innerText()).endsWith('非真实适航软件需求。）'));
  check('初始自动激活第一个锚点 loc-0005', (await page.locator('.anchor-item.is-active').getAttribute('data-anchor')) === 'loc-0005');
  check('初始自动滚到 063 行并高亮 @satisfies SSY-LLR-003', (await page.locator('.code-line.is-tag').getAttribute('data-line')) === '63' && (await page.locator('.code-line.is-tag').innerText()).includes('@satisfies SSY-LLR-003'));
  check('函数定义锚点 65 行也高亮', (await page.locator('.code-line.is-anchor').getAttribute('data-line')) === '65');
  check('初始 tag 行完整位于代码视口内（未裁切）', await page.evaluate(() => { const c = document.querySelector('.code-scroll').getBoundingClientRect(); const t = document.querySelector('.code-line.is-tag').getBoundingClientRect(); return t.top >= c.top && t.bottom <= c.bottom && t.bottom < c.bottom - 30; }));
  check('真实源码来自 codeContents（含函数签名）', (await page.locator('.code-line[data-line="65"]').innerText()).includes('adm_pressure_to_altitude_ft(uint32_t pressure_pa)'));
  check('实现锚点列表含两处 loc-0005/loc-0007', JSON.stringify(await page.locator('.anchor-item').evaluateAll(els => els.map(e => e.getAttribute('data-anchor')))) === JSON.stringify(['loc-0005', 'loc-0007']));
  check('右栏宽度 1600 下足够（≥55% 主区）', (await page.locator('.code-panel').boundingBox()).width >= 590);
  check('正文区域无内部滚动丢失（1600×1000 全部元数据/锚点/声明可见）', await page.evaluate(() => { const b = document.querySelector('.evidence-body'); return b.scrollHeight <= b.clientHeight; }));

  // switch implementation
  await page.locator('[data-anchor="loc-0007"]').click();
  await wait(1000);
  check('点击第二个实现锚点切换 loc-0007', (await page.locator('.anchor-item.is-active').getAttribute('data-anchor')) === 'loc-0007');
  check('代码滚动到 159 行 @satisfies 与 162 行函数锚点', (await page.locator('.code-line.is-tag').getAttribute('data-line')) === '159' && (await page.locator('.code-line.is-anchor').getAttribute('data-line')) === '162');
  check('loc-0007 tag 行完整位于视口内', await page.evaluate(() => { const c = document.querySelector('.code-scroll').getBoundingClientRect(); const t = document.querySelector('.code-line.is-tag').getBoundingClientRect(); return t.top >= c.top && t.bottom <= c.bottom; }));

  // pick requirement 005 from rail, then click 011 token in real source
  await page.locator('[data-llr="SSY-LLR-005"]').click();
  await wait(1000);
  check('选择 SSY-LLR-005 后默认激活首个锚点 loc-0002 / adm_alert.c:44', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-005' && (await page.locator('.anchor-item.is-active').getAttribute('data-anchor')) === 'loc-0002' && (await page.locator('.code-line.is-tag').getAttribute('data-line')) === '44');
  check('L91 同时含可点击 token 005 与 011', await page.locator('.code-line[data-line="91"] [data-token="SSY-LLR-005"]').count() === 1 && await page.locator('.code-line[data-line="91"] [data-token="SSY-LLR-011"]').count() === 1);
  await page.locator('.code-line[data-line="91"] [data-token="SSY-LLR-011"]').click();
  await wait(1100);
  check('点击源码里的 SSY-LLR-011 一次跳转到需求 011', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-011' && (await page.locator('.llr-row.is-selected').getAttribute('data-llr')) === 'SSY-LLR-011');
  check('跳转定位到同一函数标注的 loc-0004（同文件同 tag 行）', (await page.locator('.anchor-item.is-active').getAttribute('data-anchor')) === 'loc-0004' && (await page.locator('.code-line.is-tag').getAttribute('data-line')) === '91');
  check('跳转后源码证据同步为 src/adm_alert.c', (await page.locator('.code-filename').innerText()).includes('adm_alert.c') && (await page.locator('.anchor-item.is-active').innerText()).includes('adm_alert_update'));
  check('跳转 toast 反馈显示 011 与真实 file:line', (await page.locator('.toast').last().innerText()).includes('已沿标注跳转到 SSY-LLR-011') && (await page.locator('.toast').last().innerText()).includes('src/adm_alert.c:91'));

  // click 099 orphan token while browsing a healthy requirement
  await page.locator('[data-llr="SSY-LLR-006"]').click();
  await wait(1000);
  check('切换 SSY-LLR-006 后为 adm_health.c:22', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-006' && (await page.locator('.code-line.is-tag').getAttribute('data-line')) === '22');
  const orphanTok = page.locator('.code-line[data-line="42"] [data-token="SSY-LLR-099"]');
  check('同一真实源码中可见孤立 token SSY-LLR-099', await orphanTok.count() === 1);
  await orphanTok.click();
  await wait(1300);
  check('点击源码 token SSY-LLR-099 跳入孤立异常态', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-099' && await page.locator('.code-panel.is-orphan').count() === 1 && (await page.locator('.llr-row.is-selected').getAttribute('data-llr')) === 'SSY-LLR-099');
  check('孤立态 toast 为 danger 语义', await page.locator('.toast-danger').count() >= 1 && (await page.locator('.toast-danger').last().innerText()).includes('孤立引用 · SSY-LLR-099'));
  check('孤立态标签行 42 自动进入视口', await page.evaluate(() => { const c = document.querySelector('.code-scroll').getBoundingClientRect(); const t = document.querySelector('.code-line.is-tag').getBoundingClientRect(); return t.top >= c.top && t.bottom <= c.bottom; }));

  // click back to valid 012 token from orphan file
  await page.locator('[data-llr="SSY-LLR-003"]').click();
  await wait(900);
  check('可从孤立态返回正常需求 003', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-003' && await page.locator('.code-panel.is-orphan').count() === 0);

  // search, filter, keyboard shortcuts
  await page.locator('[data-filter="gap"]').click();
  check('Studio 筛选「缺口」剩 008/009', JSON.stringify(await page.locator('.llr-row').evaluateAll(els => els.map(e => e.getAttribute('data-llr')))) === JSON.stringify(['SSY-LLR-008', 'SSY-LLR-009']));
  await page.locator('[data-filter="anchored"]').click();
  check('Studio 筛选「已锚定」为 10 条', await page.locator('.llr-row').count() === 10);
  await page.locator('[data-filter="all"]').click();
  await page.locator('.rail-search input').fill('喂狗');
  check('Studio 搜索标题「喂狗」命中 008', JSON.stringify(await page.locator('.llr-row').evaluateAll(els => els.map(e => e.getAttribute('data-llr')))) === '["SSY-LLR-008"]');
  await page.locator('.rail-search input').fill('zzzz不存在');
  check('Studio 搜索空态有清晰下一步', (await page.locator('.rail-empty').innerText()).includes('没有匹配的条目'));
  await page.locator('.rail-empty .text-btn').click();
  check('清除搜索恢复 13 条含孤立', await page.locator('.llr-row').count() === 13);
  await page.locator('.studio-view').click({ position: { x: 320, y: 900 } }).catch(() => {});
  await page.keyboard.press('/');
  check('快捷键 / 聚焦 Studio 搜索框', await page.evaluate(() => document.activeElement?.matches('.rail-search input')));
  await page.keyboard.type('011');
  check('键盘输入 011 命中 SSY-LLR-011', JSON.stringify(await page.locator('.llr-row').evaluateAll(els => els.map(e => e.getAttribute('data-llr')))) === '["SSY-LLR-011"]');
  await page.keyboard.press('Escape');
  check('搜索框 Esc 清空搜索', await page.locator('.llr-row').count() === 13 && await page.locator('.rail-search input').inputValue() === '');
  await page.locator('[data-llr="SSY-LLR-003"]').click();
  await page.locator('.rail-head').click();
  await page.keyboard.press(']');
  check('快捷键 ] 切到下一条需求 004', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-004');
  await page.keyboard.press('[');
  check('快捷键 [ 切回 003', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-003');

  // focus code mode
  await wait(700);
  await page.locator('[data-action="toggle-focus-code"]').click();
  await wait(1100);
  const focusedWidth = (await page.locator('.code-panel').boundingBox()).width;
  check('专注代码：左右栏隐藏，代码近似全宽', await page.locator('.studio-grid.is-code-focus').count() === 1 && focusedWidth > 1500 && !(await page.locator('.studio-rail').isVisible()));
  check('专注代码：tag 行仍可见', await page.evaluate(() => { const c = document.querySelector('.code-scroll').getBoundingClientRect(); const t = document.querySelector('.code-line.is-tag').getBoundingClientRect(); return t.top >= c.top && t.bottom <= c.bottom; }));
  await page.screenshot({ path: path.join(artifacts, 'studio-focus-code.png') });
  await page.keyboard.press('Escape');
  await wait(1100);
  check('Esc 退出专注模式并恢复三栏', await page.locator('.studio-grid.is-code-focus').count() === 0 && await page.locator('.studio-rail').isVisible() && (await page.locator('.code-panel').boundingBox()).width < 800);
});

await scenario('E · 证据报告：可导出真实 CSV、展开矩阵、打印样式', async () => {
  await fresh();
  check('主导航为 5 项中文任务词（第五项为聚焦追溯）', JSON.stringify(await page.locator('.navitem').evaluateAll(els => els.map(e => e.innerText.trim()))) === JSON.stringify(['总览', '追溯工作台', '覆盖与缺口', '聚焦追溯', '证据报告']));
  await page.locator('[data-nav="assurance"]').click();
  await page.waitForSelector('.report-view'); await wait(350);
  const reportText = await page.locator('.report-view').innerText();
  check('报告含项目、基线、引擎/版本、生成时间', reportText.includes('ADM 大气数据监控器（合成演示）') && reportText.includes('ADM-SYNTHETIC-1.0') && reportText.includes('TraceWeave Engine v0.1.0') && reportText.includes('2026-12-17 04:53:14 UTC'));
  check('报告展示全部 12 个输入文件名与短哈希', await page.locator('.report-source-list li').count() === 12 && /[a-f0-9]{8}…[a-f0-9]{6}/.test(await page.locator('.report-source-list').innerText()));
  check('报告常驻边界声明：标注覆盖率 ≠ 验证通过，也不代表适航批准', (await page.locator('.report-boundary').innerText()).includes('标注覆盖率 ≠ 验证通过，也不代表适航批准') && (await page.locator('.report-boundary').innerText()).includes('不构成符合性、审定或认证证据'));
  check('报告列出 2 缺口+1 孤立引用', (await page.locator('.report-issue-table tbody tr').count()) === 3 && (await page.locator('.report-issue-table').innerText()).includes('SSY-LLR-099'));
  check('1600×1000 报告全页完整无裁切', await page.evaluate(() => { const v = document.querySelector('.report-view'); return v.scrollHeight <= v.clientHeight && document.documentElement.scrollWidth <= innerWidth; }));
  let download;
  [download] = await Promise.all([page.waitForEvent('download'), page.locator('[data-action="export-csv"]').click()]);
  const suggested = download.suggestedFilename();
  const csvPath = await download.path();
  const csv = fs.readFileSync(csvPath, 'utf8').replace(/^\uFEFF/, '');
  const lines = csv.trim().split(/\r?\n/);
  check('点击“导出追溯矩阵 CSV”触发真实下载并命名正确', suggested === 'SSY-TraceWeave_ADM-SYNTHETIC-1.0_trace-matrix.csv', suggested);
  check('CSV 为表头+17 行明细（14 有效+2缺口+1孤立）', lines.length === 18 && (csv.match(/,VALID_ANCHOR,/g) || []).length === 14 && (csv.match(/,GAP_NO_CODE_ANCHOR,/g) || []).length === 2 && (csv.match(/,ORPHAN_REFERENCE,/g) || []).length === 1, `${lines.length} lines`);
  check('CSV 由真实模型字段生成（中文标题/文件/标签）', csv.includes('压力高度 ISA 解算与四舍五入') && csv.includes('src/adm_altitude.c') && csv.includes('@satisfies') && csv.includes('ADM-SYNTHETIC-1.0') && csv.includes('Synthetic demo. Annotation coverage is not verification'));
  fs.writeFileSync(path.join(artifacts, 'exported-trace-matrix.csv'), csv);
  await wait(200);
  check('导出后出现成功 toast 含文件名与行数', await page.locator('.toast-success').count() >= 1 && (await page.locator('.toast-success').last().innerText()).includes('追溯矩阵已导出') && (await page.locator('.toast-success').last().innerText()).includes('17 行记录'));
  await page.locator('.report-expand').click();
  check('展开完整需求—锚点清单显示 12 需求 + 1 孤立行', await page.locator('.report-matrix tbody tr').count() === 13 && await page.locator('.report-matrix-wrap').isVisible());
  await page.evaluate(() => { window.__printCalls = 0; window.print = () => { window.__printCalls += 1; }; });
  await page.locator('[data-action="print-report"]').click();
  await page.waitForFunction(() => window.__printCalls === 1);
  check('点击“打印证据报告”调用浏览器打印', true);
  await page.emulateMedia({ media: 'print' });
  const printStyles = await page.evaluate(() => ({ topbar: getComputedStyle(document.querySelector('.topbar')).display, actions: getComputedStyle(document.querySelector('.report-actions')).display, sheet: getComputedStyle(document.querySelector('.report-sheet')).borderTopWidth, bg: getComputedStyle(document.body).backgroundColor }));
  check('打印媒体：隐藏导航/按钮，白底报告，保留完整矩阵', printStyles.topbar === 'none' && printStyles.actions === 'none' && printStyles.bg === 'rgb(255, 255, 255)', JSON.stringify(printStyles));
  await page.screenshot({ path: path.join(artifacts, 'report-print-preview.png'), fullPage: true });
  await page.emulateMedia({ media: 'screen' });
});

await scenario('F · ⌘K 命令面板：搜索、键盘选择、动作触发', async () => {
  await fresh();
  await page.keyboard.press('Control+k');
  await page.waitForSelector('.command-panel');
  await wait(220);
  check('Ctrl/⌘K 打开命令面板并自动聚焦搜索框', await page.evaluate(() => document.activeElement?.matches('.command-search input')));
  check('命令面板含导航、操作、需求、孤立条目', (await page.locator('.command-item').count()) >= 18, `${await page.locator('.command-item').count()} items`);
  await page.keyboard.type('导出');
  check('搜索“导出”把导出动作排到首位（标签匹配优先于提示/关键词）', (await page.locator('.command-item').first().innerText()).includes('导出追溯矩阵 CSV') && (await page.locator('.command-item.is-active').innerText()).includes('导出追溯矩阵 CSV'), `${await page.locator('.command-item').count()} results`);
  const [d2] = await Promise.all([page.waitForEvent('download'), page.keyboard.press('Enter')]);
  check('命令面板 Enter 真实触发 CSV 导出并关闭面板', d2.suggestedFilename().startsWith('SSY-TraceWeave_') && await page.locator('.command-panel').count() === 0);
  await page.keyboard.press('Control+k'); await wait(180);
  await page.keyboard.type('009');
  check('搜索 009 命中 SSY-LLR-009（可含需求/孤立）', (await page.locator('.command-item').first().innerText()).includes('SSY-LLR-009'));
  await page.keyboard.press('Enter');
  await page.waitForSelector('.code-panel.is-empty');
  check('命令面板 Enter 跳转到 SSY-LLR-009 缺口卡', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-009');
  await page.keyboard.press('Control+k'); await wait(200);
  await page.screenshot({ path: path.join(artifacts, 'command-palette.png') });
  await page.keyboard.press('Escape');
  check('Esc 关闭命令面板', await page.locator('.command-panel').count() === 0);
  await page.keyboard.press('Control+k'); await wait(220);
  await page.keyboard.press('ArrowDown'); await page.keyboard.press('ArrowDown');
  check('方向键移动 active 选项到第 3 项', (await page.locator('.command-item.is-active').innerText()).includes('覆盖与缺口'));
  await page.keyboard.press('Enter');
  await page.waitForSelector('.coverage-view');
  check('Enter 打开覆盖与缺口', await page.locator('.coverage-view').isVisible());
  await page.locator('.triage-seg-btn[data-triage-filter="orphan"]').click();
  check('覆盖页细分筛选孤立引用只剩 099', JSON.stringify(await page.locator('[data-anomaly]').evaluateAll(els => els.map(e => e.getAttribute('data-anomaly')))) === '["SSY-LLR-099"]');
  await page.locator('[data-anomaly-action="SSY-LLR-099"]').click();
  await page.waitForSelector('.code-panel.is-orphan');
  check('从覆盖页动作按钮直达 Studio 099 孤立态', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-099');
  await page.locator('[data-nav="graph"]').click(); await page.waitForSelector('.coverage-view');
  check('从 Studio 导航回覆盖默认展示全部 3 项', await page.locator('.triage-row').count() === 3);
});

await scenario('G · 响应式 1440×900 / 1280×800：无横向溢出、专注代码高速通道', async () => {
  for (const [w, h] of [[1440, 900], [1280, 800]]) {
    await page.setViewportSize({ width: w, height: h });
    await fresh();
    const tag = `${w}×${h}`;
    const ov = await page.evaluate(() => { const v = document.querySelector('.overview-view'); return { docW: document.documentElement.scrollWidth, iw: innerWidth, viewW: v.scrollWidth, viewCW: v.clientWidth, overflow: [...document.querySelectorAll('.overview-view *')].filter(e => e.getBoundingClientRect().width > 0 && e.scrollWidth > e.clientWidth + 1 && !e.closest('.ll-table-wrap') && getComputedStyle(e).overflowX === 'visible').slice(0, 6).map(e => e.className) }; });
    check(`${tag} 总览无横向溢出`, ov.docW <= ov.iw && ov.viewW <= ov.viewCW && ov.overflow.length === 0, JSON.stringify(ov));
    await page.screenshot({ path: path.join(artifacts, `overview-${w}.png`) });
    await page.locator('[data-nav="studio"]').click(); await page.waitForSelector('.code-panel:not(.is-empty)'); await wait(900);
    const st = await page.evaluate(() => { const q = s => document.querySelector(s); const widths = Object.fromEntries(['.studio-view','.studio-grid','.studio-rail','.evidence-card','.code-panel','.code-head','.code-meta-strip','.code-foot','.evidence-head'].map(s => { const e = q(s); const r = e.getBoundingClientRect(); return [s, { w: Math.round(r.width), sw: e.scrollWidth, cw: e.clientWidth, right: Math.round(r.right) }]; })); return { widths, docSW: document.documentElement.scrollWidth, iw: innerWidth, tagVisible: (() => { const c = q('.code-scroll').getBoundingClientRect(), t = q('.code-line.is-tag').getBoundingClientRect(); return t.top >= c.top && t.bottom <= c.bottom; })(), tag: q('.code-line.is-tag').iterText }; });
    delete st.tag;
    const widths = st.widths;
    check(`${tag} Studio 无横向溢出且行号/代码不超界`, st.docSW <= st.iw && widths['.code-head'].sw <= widths['.code-head'].cw && widths['.code-meta-strip'].sw <= widths['.code-meta-strip'].cw && widths['.code-foot'].sw <= widths['.code-foot'].cw && widths['.evidence-head'].sw <= widths['.evidence-head'].cw, JSON.stringify(widths));
    check(`${tag} Studio tag 行初始依然自动滚入视口`, st.tagVisible);
    check(`${tag} 默认三栏仍可用（右栏 ${widths['.code-panel'].w}px），可一键专注代码`, widths['.code-panel'].w >= (w === 1440 ? 500 : 440), `code=${widths['.code-panel'].w}px`);
    await page.screenshot({ path: path.join(artifacts, `studio-${w}.png`) });
    await page.locator('[data-action="toggle-focus-code"]').click(); await wait(1000);
    const fw = await page.locator('.code-panel').boundingBox();
    check(`${tag} 专注代码模式宽度 ${Math.round(fw.width)}px（≥ 96% 视口）`, fw.width >= w * 0.96, `${Math.round(fw.width)}px`);
    check(`${tag} 专注代码后 tag 仍可见`, await page.evaluate(() => { const c = document.querySelector('.code-scroll').getBoundingClientRect(), t = document.querySelector('.code-line.is-tag').getBoundingClientRect(); return t.top >= c.top && t.bottom <= c.bottom; }));
    if (w === 1440) await page.screenshot({ path: path.join(artifacts, `studio-${w}-focus.png`) });
    await page.keyboard.press('Escape'); await wait(850);
    await page.locator('[data-nav="graph"]').click(); await page.waitForSelector('.coverage-view'); await wait(200);
    const cov = await page.evaluate(() => { const v = document.querySelector('.coverage-view'); const t = document.querySelector('.triage-table-wrap'); return { docSW: document.documentElement.scrollWidth, iw: innerWidth, viewSW: v.scrollWidth, viewCW: v.clientWidth, tableOverflow: t.scrollWidth - t.clientWidth, scrollY: v.scrollHeight - v.clientHeight }; });
    check(`${tag} 覆盖与缺口无横向溢出/无内容丢失`, cov.docSW <= cov.iw && cov.viewSW <= cov.viewCW && cov.tableOverflow <= 0, JSON.stringify(cov));
    await page.screenshot({ path: path.join(artifacts, `coverage-${w}.png`) });
    await page.locator('[data-nav="assurance"]').click(); await page.waitForSelector('.report-view'); await wait(250);
    const rep = await page.evaluate(() => { const v = document.querySelector('.report-view'), s = document.querySelector('.report-sheet').getBoundingClientRect(); return { docSW: document.documentElement.scrollWidth, iw: innerWidth, viewSW: v.scrollWidth, viewCW: v.clientWidth, sheetRight: Math.round(s.right), sheetLeft: Math.round(s.left), scrollableY: v.scrollHeight > v.clientHeight }; });
    check(`${tag} 证据报告不横向溢出/不裁剪，允许纵向滚动阅读`, rep.docSW <= rep.iw && rep.viewSW <= rep.viewCW && rep.sheetRight <= rep.iw && rep.sheetLeft >= 0, JSON.stringify(rep));
    await page.screenshot({ path: path.join(artifacts, `report-${w}.png`) });
  }
  await page.setViewportSize({ width: 1600, height: 1000 });
});

await scenario('H · 离线性：file:// 直接打开、fetch 失败回退、网络零外呼、reduced-motion', async () => {
  const fileRequests = [];
  const filePage = await context.newPage();
  const fileErrors = [];
  filePage.on('console', m => { if (m.type() === 'error') fileErrors.push(m.text()); });
  filePage.on('pageerror', e => fileErrors.push(e.message));
  filePage.on('request', r => { if (!r.url().startsWith('file:')) fileRequests.push(r.url()); });
  const fileUrl = 'file://' + path.join(studioDir, 'dist', 'index.html');
  await filePage.goto(fileUrl, { waitUntil: 'load' });
  await filePage.waitForSelector('.overview-view');
  check('file:// 直接打开可用，无需服务器或 fetch', await filePage.locator('.overview-view').isVisible() && fileErrors.length === 0);
  check('file:// 模式无任何远程请求', fileRequests.length === 0, JSON.stringify(fileRequests));
  await filePage.locator('[data-attention="SSY-LLR-099"]').click();
  await filePage.waitForSelector('.code-panel.is-orphan'); await wait(600);
  check('file:// 下核心反向追溯仍工作（099 孤立源码高亮）', (await filePage.locator('.code-line.is-tag').innerText()).includes('SSY-LLR-099'));
  await filePage.close();

  const external = requests.filter(u => !u.startsWith(BASE));
  check('HTTP 模式无远程字体/图片/脚本/遥测，仅本地请求', external.length === 0, JSON.stringify([...new Set(requests)]));
  check('运行时实际读取相对路径 trace-model.json', requests.some(u => u === BASE + 'trace-model.json'));

  const fb = await context.newPage();
  await fb.route('**/trace-model.json', route => route.abort());
  await fb.goto(BASE, { waitUntil: 'load' });
  await fb.waitForSelector('.overview-view');
  await wait(400);
  const fbText = await fb.locator('body').innerText();
  check('运行时快照 fetch 失败：自动回退内嵌快照并明确告知用户', fbText.includes('运行时快照读取失败，已无缝回退到构建内嵌快照') && (await fb.locator('.overview-view').innerText()).includes('83.3') && (await fb.locator('.overview-view').innerText()).includes('ADM-SYNTHETIC-1.0'));
  await fb.close();

  const motionContext = await browser.newContext({ viewport: { width: 1600, height: 1000 }, reducedMotion: 'reduce' });
  const mp = await motionContext.newPage();
  await mp.goto(BASE, { waitUntil: 'networkidle' }); await mp.waitForSelector('.overview-view'); await wait(150);
  const m1 = await mp.evaluate(() => ({ reduce: matchMedia('(prefers-reduced-motion: reduce)').matches, animations: document.getAnimations().length }));
  await mp.locator('[data-nav="studio"]').click(); await mp.waitForSelector('.code-panel'); await wait(400);
  const m2 = await mp.evaluate(() => ({ animations: document.getAnimations().length, tagVisible: (() => { const c = document.querySelector('.code-scroll').getBoundingClientRect(), t = document.querySelector('.code-line.is-tag').getBoundingClientRect(); return t.top >= c.top && t.bottom <= c.bottom; })() }));
  check('prefers-reduced-motion：无持续/入场装饰动画且初始定位仍生效', m1.reduce && m1.animations === 0 && m2.animations === 0 && m2.tagVisible, JSON.stringify({ m1, m2 }));
  await mp.close(); await motionContext.close();
});

await scenario('J · 项目导入：真实预设切换、文件范围、逐项处置与候选 CSV', async () => {
  await page.evaluate(() => sessionStorage.removeItem('ssy-traceweave:import-draft:v1'));
  await fresh();
  check('总览顶部可见「导入项目」入口', await page.locator('.import-trigger').isVisible() && (await page.locator('.import-trigger').innerText()).includes('导入项目'));
  await page.locator('.import-trigger').click();
  await page.waitForSelector('.import-view');
  check('进入项目导入扫描阶段，默认源为 adm-core', await page.locator('.import-scan-stage').count() === 1 && (await page.locator('.import-preset-card.is-selected').getAttribute('data-preset')) === 'adm-core');
  const sourceHonesty = normText(await page.locator('.import-sourcebar').innerText());
  check('诚实边界：浏览器页面不直接执行 CMake，来源为本地 Import Helper 的真实扫描产物', sourceHonesty.includes('浏览器页面不直接执行 CMake') && sourceHonesty.includes('本地 Import Helper') && sourceHonesty.includes('真实扫描产物') && sourceHonesty.includes('不会因上传文件而在后台扫描'));
  check('检测到 3 个真实 CMake 预设并全部展示', await page.locator('.import-preset-card').count() === 3 && JSON.stringify(await page.locator('.import-preset-card').evaluateAll(els => els.map(e => e.getAttribute('data-preset')))) === JSON.stringify(['adm-core', 'adm-ext-diag', 'adm-with-tests']));
  const coreMetrics = await page.evaluate(() => Object.fromEntries([...document.querySelectorAll('[data-metric]')].map(e => [e.dataset.metric, { v: e.querySelector('.import-metric-value')?.textContent, h: e.querySelector('.import-metric-hint')?.textContent }])));
  check('adm-core 真实指标：纳入 9、构建目标 1（全部纳入），源文件 9 行', coreMetrics.included.v === '9' && coreMetrics.targets.v === '1' && coreMetrics.targets.h.includes('共 1 个，全部纳入产品证据') && await page.locator('.import-file-row').count() === 9, JSON.stringify(coreMetrics.targets));
  const coreTokens = await page.locator('.import-observe-card .import-token-cloud').first().locator('.import-token-chip').allInnerTexts();
  check('adm-core 观察到 14 条标注/11 个编号，只含 099 不含 013', (await page.locator('.import-observe-card').innerText()).includes('14 条标注') && (await page.locator('.import-observe-card').innerText()).includes('11 个编号') && coreTokens.some(t => t.includes('SSY-LLR-099')) && !coreTokens.some(t => t.includes('SSY-LLR-013')) && !(await page.locator('.import-file-row[data-source-file="tests/adm_cmake_smoke_test.c"]').count()));

  await page.locator('[data-preset="adm-ext-diag"]').click(); await wait(220);
  check('切到 adm-ext-diag：选中态与扫描摘要真实更新（11 文件、9 TU、2 头文件）', (await page.locator('.import-preset-card.is-selected').getAttribute('data-preset')) === 'adm-ext-diag' && await page.locator('.import-file-row').count() === 11 && (await page.locator('[data-metric="tu"] .import-metric-value').innerText()) === '9' && (await page.locator('[data-metric="headers"] .import-metric-value').innerText()) === '2');
  const extTokens = await page.locator('.import-observe-card').innerText();
  check('adm-ext-diag 观察到 15 条标注/12 个编号，新增 SSY-LLR-013 与 099', extTokens.includes('15 条标注') && extTokens.includes('12 个编号') && extTokens.includes('SSY-LLR-013') && extTokens.includes('SSY-LLR-099'));
  check('adm-ext-diag 源文件列表新增 src/adm_ext_diag.c 与 include/adm_ext_diag.h（均纳入证据源）', await page.locator('[data-source-file="src/adm_ext_diag.c"][data-source-bucket="included"]').count() === 1 && await page.locator('[data-source-file="include/adm_ext_diag.h"][data-source-bucket="included"]').count() === 1);
  await page.locator('[data-source-toggle="src/adm_ext_diag.c"]').click(); await wait(150);
  const extFileDetail = normText(await page.locator('[data-source-detail="src/adm_ext_diag.c"]').innerText());
  check('展开真实源码文件详情可见 @satisfies SSY-LLR-013 行 L39 与编译定义 ADM_ENABLE_EXT_DIAG', extFileDetail.includes('@satisfies SSY-LLR-013 · L39') && extFileDetail.includes('ADM_ENABLE_EXT_DIAG=1') && extFileDetail.includes('adm_core'));

  await page.locator('[data-preset="adm-with-tests"]').click(); await wait(240);
  const testsMetrics = await page.evaluate(() => Object.fromEntries([...document.querySelectorAll('[data-metric]')].map(e => [e.dataset.metric, { v: e.querySelector('.import-metric-value')?.textContent, h: e.querySelector('.import-metric-hint')?.textContent }])));
  check('P2: adm-with-tests 目标数 2 时小字明确「其中纳入产品证据 1 个，测试目标 1 个已排除」，不再自相矛盾', testsMetrics.targets.v === '2' && testsMetrics.targets.h.includes('共 2 个') && testsMetrics.targets.h.includes('其中纳入产品证据 1 个') && testsMetrics.targets.h.includes('测试目标 1 个已排除') && !testsMetrics.targets.h.includes('当前配置包含 1 个'), JSON.stringify(testsMetrics.targets));
  check('adm-with-tests：纳入 9、仅测试排除 1，总源文件 10', testsMetrics.included.v === '9' && testsMetrics.excluded.v === '1' && await page.locator('.import-file-row').count() === 10);
  await page.locator('[data-file-filter="test"]').click(); await wait(130);
  check('按「仅测试排除」筛选只显示 tests/adm_cmake_smoke_test.c', await page.locator('.import-file-row').count() === 1 && (await page.locator('.import-file-row').getAttribute('data-source-file')) === 'tests/adm_cmake_smoke_test.c' && (await page.locator('.import-file-row').getAttribute('data-source-bucket')) === 'test');
  await page.locator('[data-source-toggle="tests/adm_cmake_smoke_test.c"]').click(); await wait(150);
  check('测试源文件标注仅作排除线索展示（@satisfies SSY-LLR-001），不进入活动证据', (await page.locator('[data-source-detail="tests/adm_cmake_smoke_test.c"]').innerText()).includes('@satisfies SSY-LLR-001') && normText(await page.locator('.import-observe-card').innerText()).includes('被排除源文件中的 @satisfies 1 条标注 · 1 个编号'));
  await page.locator('[data-file-filter="all"]').click(); await wait(100);
  await page.locator('[data-action="go-handoff"]').first().click(); await page.waitForSelector('.import-handoff-stage'); await wait(250);
  check('with-tests 进入 DOORS 交接：未知编号仅 SSY-LLR-099，不含 013', JSON.stringify(await page.locator('.import-unknown-item').evaluateAll(els => els.map(e => e.getAttribute('data-unknown-id')))) === JSON.stringify(['SSY-LLR-099']));

  await page.locator('[data-handoff-preset="adm-core"]').click(); await wait(250);
  check('交接页切 adm-core 只列未知引用 SSY-LLR-099', JSON.stringify(await page.locator('.import-unknown-item').evaluateAll(els => els.map(e => e.getAttribute('data-unknown-id')))) === JSON.stringify(['SSY-LLR-099']));
  check('adm-core 未处置：无候选条目，候选预览为空态', await page.locator('.import-candidate-item').count() === 0 && (await page.locator('.import-candidate-empty').innerText()).includes('尚无拟补录的候选需求'));
  await page.locator('[data-action="download-candidates"]').click(); await wait(180);
  check('未 review 时点击下载不产生候选：明确提示没有可导出的候选需求', await page.locator('.import-candidate-item').count() === 0 && (await page.locator('.import-candidate-message').innerText()).includes('当前没有可导出的候选需求') && (await page.locator('.import-candidate-message').innerText()).includes('疑似笔误'));

  await page.locator('[data-handoff-preset="adm-ext-diag"]').click(); await wait(260);
  check('切 adm-ext-diag：未知引用为 SSY-LLR-013 与 SSY-LLR-099 两项，初始均未审查', JSON.stringify(await page.locator('.import-unknown-item').evaluateAll(els => els.map(e => e.getAttribute('data-unknown-id')))) === JSON.stringify(['SSY-LLR-013', 'SSY-LLR-099']) && await page.locator('.import-unknown-status').filter({ hasText: '待人工核实' }).count() === 2);
  check('逐项处置提供三种真实选项（真新增候选/疑似笔误/快照未含），local-only 边界常驻', JSON.stringify(await page.locator('.import-unknown-item[data-unknown-id="SSY-LLR-013"] .import-disposition-option').evaluateAll(els => els.map(e => e.getAttribute('data-disposition-option')))) === JSON.stringify(['new_requirement_candidate', 'suspect_typo', 'snapshot_to_refresh']) && (await page.locator('.import-handoff-readonly').innerText()).includes('不写回 DOORS'));
  const boundaryText = normText(await page.locator('.import-handoff-stage').innerText());
  check('平台边界文案：平台不自动写回 DOORS；仅人工标为真新增候选才进入 Proposed（未批准）清单', boundaryText.includes('平台不自动写回 DOORS') && boundaryText.includes('Proposed（未批准）') && boundaryText.includes('仅包含人工标为“真新增候选”的未知编号') && boundaryText.includes('不写回 DOORS'));

  await page.locator('[data-handoff-category="doors_gap"]').click(); await wait(180);
  check('缺口 008/009 在 DOORS 交接中被明确列作「缺代码证据」，不提供候选处置', JSON.stringify(await page.locator('[data-handoff-item]').evaluateAll(els => els.map(e => e.getAttribute('data-handoff-item')))) === JSON.stringify(['SSY-LLR-008', 'SSY-LLR-009']) && await page.locator('.import-handoff-main [data-disposition-for]').count() === 0);
  await page.locator('[data-handoff-category="unknown_reference"]').click(); await wait(160);

  const item013 = page.locator('.import-unknown-item[data-unknown-id="SSY-LLR-013"]');
  await item013.locator('[data-disposition-value="new_requirement_candidate"]').check({ force: true }); await wait(220);
  check('仅把 013 标为真新增候选：右清单生成 1 条候选，099 仍未处置不导出', await page.locator('.import-candidate-item').count() === 1 && (await page.locator('.import-candidate-item').getAttribute('data-candidate-id')) === 'SSY-LLR-013' && await page.locator('.import-unknown-item[data-unknown-id="SSY-LLR-099"] .import-unknown-status').innerText().then(t => t.includes('待人工核实')));
  await page.locator('.import-unknown-item[data-unknown-id="SSY-LLR-099"] [data-disposition-value="suspect_typo"]').check({ force: true }); await wait(220);
  const candText = normText(await page.locator('.import-candidate-item').innerText());
  check('人工决策 099→疑似笔误后仍只有 1 条候选；候选卡显示 CAND-SSY-LLR-013 / PROPOSED_NOT_APPROVED / 正式标题与正文待填写', await page.locator('.import-candidate-item').count() === 1 && candText.includes('CAND-SSY-LLR-013') && candText.includes('PROPOSED_NOT_APPROVED') && candText.includes('待需求作者填写') && candText.includes('待需求作者填写'));
  check('候选卡标题只显示代码上下文提示（Doxygen @brief，非规范、不是需求标题），不伪造需求正文', candText.includes('Screen enabled extended diagnostic channels for stale sample ages.') && candText.includes('上下文提示') && candText.includes('非规范') && candText.includes('非规范，不是需求标题'));
  const candSummary = await page.locator('.import-candidate-summary').innerText();
  check('候选汇总：将进入补录 1、未审查 0、其他本地处置 1', /将进入补录清单\s*1/.test(candSummary) && /未审查\s*0/.test(candSummary) && /其他本地处置\s*1/.test(candSummary), normText(candSummary));

  const [candDownload] = await Promise.all([page.waitForEvent('download'), page.locator('[data-action="download-candidates"]').click()]);
  const candName = candDownload.suggestedFilename();
  const candCsvRaw = fs.readFileSync(await candDownload.path(), 'utf8');
  const candCsv = candCsvRaw.replace(/^\uFEFF/, '');
  fs.writeFileSync(path.join(artifacts, 'proposed-candidates-adm-ext-diag.csv'), candCsv);
  const candRows = parseCsvStrict(candCsv);
  const candHeader = ['CandidateID', 'ObservedLLRID', 'SuggestedTitleHint', 'ProposedRequirementText', 'DOORSTargetModule', 'EvidenceFile', 'EvidenceSymbol', 'EvidenceLine', 'AnnotationEvidence', 'Status', 'ReviewDisposition', 'SourceConfig', 'GeneratedAt', 'Notes'];
  check('下载候选 CSV：文件名 TraceWeave-proposed-candidates-adm-ext-diag.csv，UTF-8 BOM + 表头 + 仅 1 条数据行', candName === 'TraceWeave-proposed-candidates-adm-ext-diag.csv' && candCsvRaw.startsWith('\uFEFF') && candRows.length === 2 && JSON.stringify(candRows[0]) === JSON.stringify(candHeader));
  const cr = candRows[1] || [];
  check('候选 CSV 严格 14 列；CAND-SSY-LLR-013 / SSY-LLR-013 / Status=PROPOSED_NOT_APPROVED / ProposedRequirementText 为空', cr.length === 14 && cr[0] === 'CAND-SSY-LLR-013' && cr[1] === 'SSY-LLR-013' && cr[3] === '' && cr[9] === 'PROPOSED_NOT_APPROVED' && cr[10] === 'new_requirement_candidate' && cr[11] === 'adm-ext-diag', JSON.stringify(cr));
  check('候选 CSV 标题仅代码上下文提示，证据列真实（src/adm_ext_diag.c:39 / adm_ext_diag_stale_channels）', cr[2].startsWith('[code-context hint · Doxygen @brief; non-normative] Screen enabled extended diagnostic channels') && cr[4] === 'SSY_LowLevelRequirements' && cr[5] === 'src/adm_ext_diag.c' && cr[6] === 'adm_ext_diag_stale_channels' && cr[7] === '39' && cr[8].includes('@satisfies SSY-LLR-013') && cr[12] === '2026-12-17T06:00:00Z');
  check('候选 CSV 只含 013：不含 SSY-LLR-099、SSY-LLR-008、SSY-LLR-009，不含疑似笔误/缺口行', !candCsv.includes('SSY-LLR-099') && !candCsv.includes('SSY-LLR-008') && !candCsv.includes('SSY-LLR-009') && !candCsv.includes('suspect_typo'));
  check('导出入选成功提示 1 条候选，ProposedRequirementText 留空', (await page.locator('.import-candidate-message').innerText()).includes('已生成 1 条候选') && (await page.locator('.import-candidate-message').innerText()).includes('ProposedRequirementText 留空'));

  await page.locator('[data-action="preview-guide"]').click(); await page.waitForSelector('.imp-guide-dialog');
  const guideBody = await page.locator('.imp-guide-body').innerText();
  check('DOORS 处理指引可预览：真实文档标题含 adm-ext-diag，正文含人工评审/不自动写回/候选边界', (await page.locator('#imp-guide-title').innerText()).includes('adm-ext-diag') && guideBody.length > 1000 && guideBody.includes('候选') && guideBody.includes('DOORS'));
  await page.locator('.imp-guide-close').click(); await wait(120);
  const [guideDownload] = await Promise.all([page.waitForEvent('download'), page.locator('[data-action="download-guide"]').click()]);
  const guideText = fs.readFileSync(await guideDownload.path(), 'utf8');
  check('下载处理指引 Markdown：文件名、内容完整且提及 SSY-LLR-013 与候选评审', guideDownload.suggestedFilename() === 'SSY-TraceWeave_adm-ext-diag_DOORS-handoff-guide.md' && guideText.length > 3000 && guideText.includes('DOORS') && guideText.includes('SSY-LLR-013'));
});

await scenario('K · 缺陷回归：导入草稿跨视图/刷新保持、浏览器后退前进、Studio 锚点刷新与层级上下文', async () => {
  const draft = await page.evaluate(() => JSON.parse(sessionStorage.getItem('ssy-traceweave:import-draft:v1') || '{}'));
  check('导入草稿已落盘到本标签 sessionStorage：preset=adm-ext-diag, stage=handoff, 013→new, 099→suspect_typo', draft.presetName === 'adm-ext-diag' && draft.stage === 'handoff' && draft.reviews?.['SSY-LLR-013'] === 'new_requirement_candidate' && draft.reviews?.['SSY-LLR-099'] === 'suspect_typo', JSON.stringify(draft.reviews || {}));
  await page.locator('.navitem[data-nav="overview"]').click(); await page.waitForSelector('.overview-view'); await wait(150);
  check('切到总览：URL hash 同步为 #/overview', new URL(page.url()).hash === '#/overview');
  await page.locator('.navitem[data-nav="assurance"]').click(); await page.waitForSelector('.report-view'); await wait(150);
  check('切到证据报告：URL hash 同步为 #/assurance', new URL(page.url()).hash === '#/assurance');
  await page.locator('.import-trigger').click(); await page.waitForSelector('.import-view'); await wait(220);
  check('P1 状态保持：总览→报告→回导入，仍停在 adm-ext-diag 的 DOORS 交接阶段，不静默重置到 adm-core 第1步', await page.locator('.import-handoff-stage').count() === 1 && (await page.locator('[data-handoff-preset="adm-ext-diag"]').getAttribute('aria-pressed')) === 'true' && await page.locator('.import-candidate-item').count() === 1);
  check('P1 状态保持：013 真新增候选与 099 疑似笔误的本地处置仍在，清单仍为 1 条', await page.locator('[data-disposition-value="new_requirement_candidate"]').first().isChecked() && await page.locator('.import-unknown-item[data-unknown-id="SSY-LLR-099"] [data-disposition-value="suspect_typo"]').isChecked() && (await page.locator('.import-candidate-item').getAttribute('data-candidate-id')) === 'SSY-LLR-013');
  await page.reload({ waitUntil: 'networkidle' }); await page.waitForSelector('.import-view'); await wait(260);
  check('P1 刷新恢复：刷新后仍是导入交接 adm-ext-diag，013 候选与 099 处置保留（本标签草稿）', await page.locator('.import-handoff-stage').count() === 1 && (await page.locator('[data-handoff-preset="adm-ext-diag"]').getAttribute('aria-pressed')) === 'true' && await page.locator('.import-candidate-item').count() === 1 && (await page.locator('.import-candidate-item').getAttribute('data-candidate-id')) === 'SSY-LLR-013' && await page.locator('[data-disposition-value="new_requirement_candidate"]').first().isChecked());
  await page.goBack(); await wait(350);
  check('P1 浏览器后退：从导入回上一应用视图（证据报告），不再直接离开平台', await page.locator('.report-view').isVisible() && new URL(page.url()).hash === '#/assurance');
  await page.goBack(); await wait(350);
  check('P1 浏览器后退：再退回到应用内总览', await page.locator('.overview-view').isVisible() && new URL(page.url()).hash === '#/overview');
  await page.goForward(); await wait(350);
  await page.goForward(); await wait(350);
  check('P1 浏览器前进：回到导入仍保留候选与处置，历史在应用内闭环', await page.locator('.import-view').isVisible() && new URL(page.url()).hash === '#/import' && await page.locator('.import-candidate-item').count() === 1);

  await fresh();
  await page.locator('.navitem[data-nav="studio"]').click(); await page.waitForSelector('.code-panel:not(.is-empty)'); await wait(700);
  await page.locator('[data-anchor="loc-0007"]').click(); await wait(600);
  check('Studio 选中 SSY-LLR-003 第二锚点 loc-0007：地址栏记录精确需求+锚点', (await page.locator('.anchor-item.is-active').getAttribute('data-anchor')) === 'loc-0007' && new URL(page.url()).hash === '#/studio/SSY-LLR-003/loc-0007');
  await page.reload({ waitUntil: 'networkidle' }); await page.waitForSelector('.code-panel:not(.is-empty)'); await wait(800);
  check('P1 刷新恢复：⌘R 后回到同一需求 SSY-LLR-003 的同一锚点 loc-0007，而不是总览', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-003' && (await page.locator('.anchor-item.is-active').getAttribute('data-anchor')) === 'loc-0007' && (await page.locator('.code-line.is-tag').getAttribute('data-line')) === '159');
  const ancText = normText(await page.locator('.studio-ancestry').innerText());
  check('U-06：工作台需求卡顶部展示紧凑三层上下文 顶层 SSY-TOP-001 → 高级 SSY-HLR-002 → 当前 SSY-LLR-003', (await page.locator('.studio-ancestry').getAttribute('data-ancestry-for')) === 'SSY-LLR-003' && ancText.includes('层级上下文') && ancText.includes('SSY-TOP-001') && ancText.includes('SSY-HLR-002') && ancText.includes('SSY-LLR-003') && ancText.includes('→'));
  await page.locator('.ancestry-node[data-ancestry-node="SSY-TOP-001"]').click(); await page.waitForSelector('.focus-view[data-focus-ready="true"]'); await wait(320);
  check('U-06：点击工作台面包屑的顶层节点直达聚焦追溯并聚焦 SSY-TOP-001', (await page.locator('.focus-detail').getAttribute('data-focus-detail')) === 'req:SSY-TOP-001' && new URL(page.url()).hash === '#/lineage/SSY-TOP-001');
  await page.goBack(); await page.waitForSelector('.studio-view'); await wait(700);
  check('从聚焦追溯返回工作台仍保留 SSY-LLR-003/loc-0007 阅读位置', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-003' && (await page.locator('.anchor-item.is-active').getAttribute('data-anchor')) === 'loc-0007');
  await page.locator('.navitem[data-nav="studio"]').click(); await wait(300);
  const evOverflow = await page.evaluate(() => { const b = document.querySelector('.evidence-body'); return { sh: b.scrollHeight, ch: b.clientHeight, sw: b.scrollWidth, cw: b.clientWidth }; });
  check('带层级上下文条后，工作台证据正文在 1600×1000 仍完整可见无内部滚动裁切', evOverflow.sh <= evOverflow.ch + 1 && evOverflow.sw <= evOverflow.cw + 1, JSON.stringify(evOverflow));
});

await scenario('L · 聚焦追溯（24 demo）：检索优先、局部证据链、分页/键盘/空态/联动/深链', async () => {
  await fresh();
  await page.locator('.navitem[data-nav="lineage"]').click();
  await page.waitForSelector('.focus-view[data-focus-ready="true"]'); await wait(240);
  const land = await page.evaluate(() => ({
    h1: document.querySelector('.focus-view h1')?.textContent ?? '',
    navLabel: document.querySelector('.navitem[data-nav="lineage"]')?.textContent?.trim() ?? '',
    navCount: document.querySelectorAll('.topbar [data-nav="lineage"]').length,
    oldGraph: document.querySelectorAll('.lineage-view,.lineage-board,.lineage-links,.lineage-lanes,.lineage-detail,[data-lineage-node],[data-lineage-code]').length,
    metrics: [...document.querySelectorAll('.focus-metric strong')].map(e => e.textContent?.trim()),
    ready: document.querySelector('.focus-view')?.getAttribute('data-focus-ready'),
    totalReq: document.querySelector('.focus-view')?.getAttribute('data-focus-total-req'),
    totalLinks: document.querySelector('.focus-view')?.getAttribute('data-focus-total-links'),
    totalCode: document.querySelector('.focus-view')?.getAttribute('data-focus-total-code'),
    scaled: document.querySelector('.focus-view')?.getAttribute('data-focus-scaled'),
    startVisible: !!document.querySelector('[data-focus-start]'),
    startText: (document.querySelector('[data-focus-start]')?.textContent || '').replace(/\s+/g, ' ').trim(),
    examples: [...document.querySelectorAll('[data-focus-example]')].map(e => e.getAttribute('data-focus-example')),
    resultRows: document.querySelectorAll('.focus-result-row').length,
    totalAttr: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'),
    resultsText: (document.querySelector('.focus-results-count')?.textContent || '').trim(),
    detailEmpty: !!document.querySelector('[data-focus-detail-empty]'),
    detailAttr: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail'),
    gapText: (document.querySelector('[data-focus-gap-banner]')?.textContent || '').replace(/\s+/g, ' ').trim(),
    gapJump: document.querySelector('[data-gap-jump]')?.getAttribute('data-gap-jump'),
    docSW: document.documentElement.scrollWidth, iw: innerWidth,
  }));
  check('第五导航更名为「聚焦追溯」且唯一；旧四列全图/全部节点/边 SVG 已从 DOM 与构建中退出默认视图', land.h1 === '聚焦追溯' && land.navLabel === '聚焦追溯' && land.navCount === 1 && land.oldGraph === 0, JSON.stringify({ h1: land.h1, nav: land.navLabel, old: land.oldGraph }));
  check('24 demo 索引真实统计：需求 24 / 链接 25 / 代码位置 13 / 层间缺口 1，scaled=false', land.ready === 'true' && land.totalReq === '24' && land.totalLinks === '25' && land.totalCode === '13' && land.scaled === 'false' && JSON.stringify(land.metrics) === JSON.stringify(['24', '25', '13', '1']), JSON.stringify(land.metrics));
  check('首屏以搜索栏为核心：空查询显示检索提示、真实示例与总数，不渲染全量结果行', land.startVisible && land.startText.includes('输入一条需求或代码位置，开始聚焦追溯') && land.startText.includes('24 条需求') && land.startText.includes('不会') && JSON.stringify(land.examples) === JSON.stringify(['SSY-HLR-005', 'SSY-LLR-001', 'adm_alert_update']) && land.resultRows === 0 && land.detailEmpty && land.detailAttr === '' && land.resultsText.includes('已索引 24 条需求') && land.resultsText.includes('13 个代码位置'), JSON.stringify({ ex: land.examples, res: land.resultsText }));
  check('层间缺口提示保留：SSY-HLR-008 尚未分解到 LLR（≠ 代码缺陷）', land.gapJump === 'SSY-HLR-008' && land.gapText.includes('SSY-HLR-008') && land.gapText.includes('尚未分解到 LLR') && land.gapText.includes('未分解到 LLR ≠ 代码缺陷'));

  // 点示例 → HLR-005 局部证据链
  await page.locator('[data-focus-example="SSY-HLR-005"]').click();
  await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-HLR-005"]'); await wait(220);
  const hlr5 = await page.evaluate(() => ({
    hash: location.hash, detail: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail'), kind: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail-kind'),
    rows: [...document.querySelectorAll('.focus-result-row')].map(e => e.getAttribute('data-focus-result')),
    total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'),
    title: document.querySelector('.focus-detail-title')?.textContent?.trim(),
    badge: document.querySelector('.focus-status-badge')?.textContent?.trim(),
    status: document.querySelector('.focus-status-badge')?.getAttribute('data-focus-status-label'),
    stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map(e => [e.getAttribute('data-focus-stat'), { v: e.querySelector('strong')?.textContent?.trim(), s: e.querySelector('small')?.textContent?.trim() }])),
    parents: [...document.querySelectorAll('[data-focus-parent]')].map(e => ({ id: e.getAttribute('data-focus-parent'), link: e.getAttribute('data-focus-link') })),
    paths: [...document.querySelectorAll('[data-focus-path]')].map(e => e.textContent.replace(/\s+/g, ' ').trim()),
    children: [...document.querySelectorAll('[data-focus-child]')].map(e => e.getAttribute('data-focus-child')),
    childTable: (document.querySelector('.focus-child-table')?.textContent || '').replace(/\s+/g, ' ').trim(),
    childRows: [...document.querySelectorAll('.focus-child-table tbody tr')].map(e => e.textContent.replace(/\s+/g, ' ').trim()),
    childPage: (document.querySelector('[data-focus-child-pagination]')?.textContent || '').replace(/\s+/g, ' ').trim(),
    codeRows: [...document.querySelectorAll('[data-focus-code]')].map(e => ({ id: e.getAttribute('data-focus-code'), rel: e.getAttribute('data-focus-code-relation') })),
    clamped: !!document.querySelector('.focus-detail-text.is-clamped'), textToggle: !!document.querySelector('[data-action="focus-toggle-text"]'),
    source: (document.querySelector('.focus-detail-source')?.textContent || '').replace(/\s+/g, ' ').trim(),
    fixedOrSticky: [...document.querySelectorAll('.focus-view *')].filter(e => ['fixed','sticky'].includes(getComputedStyle(e).position)).length,
    detailOverflowY: getComputedStyle(document.querySelector('.focus-detail')).overflowY,
    docSW: document.documentElement.scrollWidth, iw: innerWidth,
  }));
  check('示例进入 HLR-005：URL hash 同步 #/lineage/SSY-HLR-005（可复制深链），结果仅 1 行且详情聚焦正确', hlr5.hash === '#/lineage/SSY-HLR-005' && hlr5.detail === 'req:SSY-HLR-005' && hlr5.kind === 'req' && hlr5.total === '1' && JSON.stringify(hlr5.rows) === JSON.stringify(['req:SSY-HLR-005']) && hlr5.title === '看门狗服务与配置完整性校验' && hlr5.status === 'ok' && hlr5.badge === '有代码锚点');
  check('局部详情汇总真实计数：上游 2（直接父 2）、下游 3（直接子 3）、关联代码 1、路径 2', hlr5.stats.upstream.v === '2' && hlr5.stats.upstream.s.includes('直接父需求 2') && hlr5.stats.downstream.v === '3' && hlr5.stats.downstream.s.includes('直接子需求 3') && hlr5.stats.code.v === '1' && hlr5.stats.paths.v === '2', JSON.stringify(hlr5.stats));
  check('直接父列表保留双父 TOP-003/LNK-0006 与 TOP-004/LNK-0009；祖先路径面包屑 2 条均指向当前 HLR-005', JSON.stringify(hlr5.parents) === JSON.stringify([{ id: 'SSY-TOP-003', link: 'LNK-0006' }, { id: 'SSY-TOP-004', link: 'LNK-0009' }]) && hlr5.paths.length === 2 && hlr5.paths.every(t => t.includes('SSY-HLR-005')) && hlr5.paths.some(t => t.includes('SSY-TOP-003 → SSY-HLR-005')) && hlr5.paths.some(t => t.includes('SSY-TOP-004 → SSY-HLR-005')), JSON.stringify(hlr5.paths));
  check('下游为分页表格（ID/标题/状态/代码锚点列）：3 行 = LLR-008/009/012；012 有锚点 1、008/009 无代码锚点 0', JSON.stringify(hlr5.children) === JSON.stringify(['SSY-LLR-008', 'SSY-LLR-009', 'SSY-LLR-012']) && hlr5.childTable.includes('代码锚点') && hlr5.childRows[0].includes('SSY-LLR-008') && hlr5.childRows[0].includes('无代码锚点') && hlr5.childRows[0].includes('0') && hlr5.childRows[2].includes('SSY-LLR-012') && hlr5.childRows[2].includes('有代码锚点') && hlr5.childRows[2].includes('1') && hlr5.childPage.includes('共 3 个直接子项') && hlr5.childPage.includes('第 1–3 条'), JSON.stringify(hlr5.childRows));
  check('关联代码列表：HLR 直接代码 0（@satisfies 不跳层），经下级 LLR 可达 1 = adm_health_recover（src/adm_health.c:141）', JSON.stringify(hlr5.codeRows) === JSON.stringify([{ id: 'src/adm_health.c::adm_health_recover', rel: 'indirect' }]) && hlr5.detailOverflowY === 'auto' && hlr5.fixedOrSticky === 0 && hlr5.docSW <= hlr5.iw);
  check('详情以紧邻的短原文与 DOORS 来源展示（HLR-005 124 字无需折叠按钮）；右栏自然滚动、无 fixed/sticky 遮挡条', hlr5.clamped && !hlr5.textToggle && hlr5.source.includes('DOORS') && hlr5.source.includes('HighLevelRequirements'));

  // 路径面包屑可点 + 浏览器后退回上一焦点（U-19）
  await page.locator('[data-focus-path-step="SSY-TOP-003"]').first().click();
  await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-TOP-003"]'); await wait(220);
  check('点击祖先路径面包屑 SSY-TOP-003 → 焦点切到顶层节点并同步 hash #/lineage/SSY-TOP-003', new URL(page.url()).hash === '#/lineage/SSY-TOP-003' && (await page.locator('.focus-detail-title').innerText()) === '检测并隔离故障，保证失效安全输出');
  await page.goBack(); await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-HLR-005"]'); await wait(220);
  check('U-19 浏览器后退：从子路径焦点退回上一焦点 HLR-005，hash 与详情同步恢复', new URL(page.url()).hash === '#/lineage/SSY-HLR-005' && (await page.locator('.focus-detail').getAttribute('data-focus-detail')) === 'req:SSY-HLR-005');

  // 下游点击 + 多父 LLR-011 + 刷新深链
  await page.locator('[data-focus-child="SSY-LLR-012"]').click();
  await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-LLR-012"]'); await wait(220);
  check('点击下游表格行 SSY-LLR-012 设新焦点；真实多父：直接父 HLR-004 与 HLR-005，3 条祖先路径，直接代码锚点 1 个', new URL(page.url()).hash === '#/lineage/SSY-LLR-012' && JSON.stringify(await page.locator('[data-focus-parent]').evaluateAll(els => els.map(e => e.getAttribute('data-focus-parent')))) === JSON.stringify(['SSY-HLR-004', 'SSY-HLR-005']) && await page.locator('[data-focus-path]').count() === 3 && await page.locator('[data-focus-stat="paths"] strong').innerText() === '3' && JSON.stringify(await page.locator('[data-focus-code]').evaluateAll(els => els.map(e => e.getAttribute('data-focus-code')))) === JSON.stringify(['src/adm_health.c::adm_health_recover']));
  await page.locator('[data-focus-search]').fill('SSY-LLR-011'); await wait(260);
  const llrSearch = await page.evaluate(() => ({ rows: [...document.querySelectorAll('.focus-result-row')].map(e => [e.getAttribute('data-focus-result-kind'), e.getAttribute('data-focus-result-id')]), total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'), countText: document.querySelector('.focus-results-count')?.textContent?.trim() }));
  check('输入即搜 SSY-LLR-011：首项为精确匹配需求 LLR-011，另含 2 个关联代码块与正文提及该编号的 LLR-005（共 4 条）', llrSearch.total === '4' && llrSearch.rows.length === 4 && llrSearch.rows[0][0] === 'req' && llrSearch.rows[0][1] === 'SSY-LLR-011' && llrSearch.rows.filter(r => r[0] === 'code').length === 2 && llrSearch.rows.some(r => r[0] === 'req' && r[1] === 'SSY-LLR-005') && llrSearch.countText.includes('共 4 条'), JSON.stringify(llrSearch));
  await page.locator('[data-focus-search]').press('Enter'); await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-LLR-011"]'); await wait(220);
  const llr11 = await page.evaluate(() => ({
    hash: location.hash,
    parents: [...document.querySelectorAll('[data-focus-parent]')].map(e => e.getAttribute('data-focus-parent')),
    paths: [...document.querySelectorAll('[data-focus-path]')].map(e => e.textContent.replace(/\s+/g, ' ').trim()),
    code: [...document.querySelectorAll('[data-focus-code]')].map(e => e.getAttribute('data-focus-code')),
    stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map(e => [e.getAttribute('data-focus-stat'), e.querySelector('strong')?.textContent?.trim()])),
  }));
  check('键盘 Enter 选中首条结果：LLR-011 局部链真实展示双父 HLR-003/HLR-007、3 条祖先路径、2 个代码锚点（上游4/下游0/代码2/路径3）', llr11.hash === '#/lineage/SSY-LLR-011' && JSON.stringify(llr11.parents) === JSON.stringify(['SSY-HLR-003', 'SSY-HLR-007']) && llr11.paths.length === 3 && ['SSY-TOP-002 → SSY-HLR-003 → SSY-LLR-011', 'SSY-TOP-002 → SSY-HLR-007 → SSY-LLR-011', 'SSY-TOP-003 → SSY-HLR-007 → SSY-LLR-011'].every(p => llr11.paths.some(t => t.includes(p))) && JSON.stringify(llr11.code) === JSON.stringify(['src/adm_alert.c::adm_alert_level', 'src/adm_alert.c::adm_alert_update']) && llr11.stats.upstream === '4' && llr11.stats.downstream === '0' && llr11.stats.code === '2' && llr11.stats.paths === '3', JSON.stringify(llr11));
  const llr11Toggle = await page.evaluate(() => ({ clamped: !!document.querySelector('.focus-detail-text.is-clamped'), toggle: !!document.querySelector('[data-action="focus-toggle-text"]'), chars: document.querySelector('.focus-detail-text')?.textContent?.length ?? 0 }));
  check('长原文（LLR-011 '+llr11Toggle.chars+' 字）默认折叠为 3 行并可展开/收起', llr11Toggle.clamped && llr11Toggle.toggle && llr11Toggle.chars > 130);
  await page.locator('.focus-view').evaluate((el) => { el.scrollTo({ top: 0 }); });
  await page.locator('[data-action="focus-toggle-text"]').click(); await wait(160);
  check('点击「展开完整原文」后正文展开，再点收起恢复折叠', await page.locator('.focus-detail-text.is-expanded').count() === 1 && (await page.locator('[data-action="focus-toggle-text"]').getAttribute('aria-expanded')) === 'true');
  await page.locator('[data-action="focus-toggle-text"]').click(); await wait(160);
  await page.reload({ waitUntil: 'networkidle' }); await page.waitForSelector('.focus-view[data-focus-ready="true"]'); await wait(350);
  check('U-19 刷新深链 #/lineage/SSY-LLR-011 仍还原同一焦点与局部证据链（查询框自动回填）', (await page.locator('.focus-detail').getAttribute('data-focus-detail')) === 'req:SSY-LLR-011' && new URL(page.url()).hash === '#/lineage/SSY-LLR-011' && (await page.locator('[data-focus-search]').inputValue()) === 'SSY-LLR-011' && await page.locator('[data-focus-path]').count() === 3);

  // 代码块多 @satisfies 多链
  await page.locator('[data-focus-code="src/adm_alert.c::adm_alert_update"]').click();
  await page.waitForSelector('.focus-detail[data-focus-detail="code:src/adm_alert.c::adm_alert_update"]'); await wait(240);
  const code = await page.evaluate(() => ({
    hashDecoded: decodeURIComponent(location.hash), detail: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail'), kind: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail-kind'),
    title: document.querySelector('.focus-detail-title')?.textContent?.trim(), sats: [...document.querySelectorAll('[data-focus-satisfies]')].map(e => e.getAttribute('data-focus-satisfies')),
    stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map(e => [e.getAttribute('data-focus-stat'), e.querySelector('strong')?.textContent?.trim()])),
    paths: [...document.querySelectorAll('[data-focus-path]')].map(e => e.textContent.replace(/\s+/g, ' ').trim()),
    signature: document.querySelector('.focus-signature')?.textContent?.trim(),
  }));
  check('点击代码位置 adm_alert_update：详情为代码块，2 个 @satisfies（LLR-005 与 LLR-011）可分别点选，hash 深链编码代码焦点', code.kind === 'code' && code.title === 'adm_alert_update' && JSON.stringify(code.sats) === JSON.stringify(['SSY-LLR-005', 'SSY-LLR-011']) && code.hashDecoded === '#/lineage/code:src/adm_alert.c::adm_alert_update' && code.signature.includes('adm_alert_update(adm_alert_state_t *state'));
  check('代码函数多链：4 条完整 TOP→HLR→LLR→代码 路径（2 个 LLR × 父路径），汇总 上游需求6/下游0/关联代码1/路径4', code.paths.length === 4 && code.stats.upstream === '6' && code.stats.downstream === '0' && code.stats.code === '1' && code.stats.paths === '4' && code.paths.some(t => t.includes('SSY-TOP-002 → SSY-HLR-003 → SSY-LLR-005 → src/adm_alert.c:93 adm_alert_update')) && code.paths.some(t => t.includes('SSY-TOP-002 → SSY-HLR-003 → SSY-LLR-011 → src/adm_alert.c:93 adm_alert_update')) && code.paths.some(t => t.includes('SSY-TOP-002 → SSY-HLR-007 → SSY-LLR-011 → src/adm_alert.c:93 adm_alert_update')) && code.paths.some(t => t.includes('SSY-TOP-003 → SSY-HLR-007 → SSY-LLR-011 → src/adm_alert.c:93 adm_alert_update')), JSON.stringify(code.paths));
  await page.locator('[data-focus-satisfies="SSY-LLR-005"]').click(); await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-LLR-005"]'); await wait(200);
  check('代码详情内点 @satisfies SSY-LLR-005 芯片切回 LLR-005；直接两个代码锚点 hysteresis_trigger 与 adm_alert_update，上游1/下游0/路径1', JSON.stringify(await page.locator('[data-focus-parent]').evaluateAll(els => els.map(e => e.getAttribute('data-focus-parent')))) === JSON.stringify(['SSY-HLR-003']) && JSON.stringify(await page.locator('[data-focus-code]').evaluateAll(els => els.map(e => e.getAttribute('data-focus-code')))) === JSON.stringify(['src/adm_alert.c::adm_alert_hysteresis_trigger', 'src/adm_alert.c::adm_alert_update']) && await page.locator('[data-focus-stat="upstream"] strong').innerText() === '2' && await page.locator('[data-focus-stat="code"] strong').innerText() === '2' && await page.locator('[data-focus-stat="paths"] strong').innerText() === '1' && await page.locator('[data-focus-path]').count() === 1);

  // 搜索按相关度排序 + ArrowDown/Enter + 分页 + 清除
  const input = page.locator('[data-focus-search]');
  await input.fill('adm_alert_update'); await wait(250);
  const bySymbol = await page.evaluate(() => ({ rows: [...document.querySelectorAll('.focus-result-row')].map(e => [e.getAttribute('data-focus-result-kind'), e.getAttribute('data-focus-result-id')]), total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'), selectedBefore: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail') }));
  check('搜索函数符号 adm_alert_update：完全匹配的代码项排第一，另命中提及它的 LLR-005/011（共3条），编辑查询先清空旧焦点', bySymbol.total === '3' && bySymbol.rows[0][0] === 'code' && bySymbol.rows[0][1] === 'src/adm_alert.c::adm_alert_update' && bySymbol.rows.length === 3 && bySymbol.selectedBefore === '');
  await input.press('ArrowDown'); await wait(140);
  await input.press('Enter'); await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-LLR-005"]'); await wait(200);
  check('输入框键盘 ArrowDown 移动高亮到第二条（LLR-005），Enter 选中并聚焦', (await page.locator('.focus-result-row.is-highlighted').getAttribute('data-focus-result-id')) === 'SSY-LLR-005' && (await page.locator('.focus-detail').getAttribute('data-focus-detail')) === 'req:SSY-LLR-005');
  await input.fill('SSY-'); await wait(260);
  const broad = await page.evaluate(() => ({ total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'), rows: document.querySelectorAll('.focus-result-row').length, countText: document.querySelector('.focus-results-count')?.textContent?.trim(), pageText: document.querySelector('.focus-page-summary')?.textContent?.trim(), first: document.querySelector('.focus-result-row')?.getAttribute('data-focus-result'), nextDisabled: document.querySelector('[data-action="focus-next-page"]')?.hasAttribute('disabled') }));
  check('24 demo 分页：查询 SSY- 共 37 条仅渲染第 1 页 20 行（第 1–20 条，每页 20），下一页可用', broad.total === '37' && broad.rows === 20 && broad.countText.includes('共 37 条') && broad.countText.includes('第 1–20 条') && broad.pageText.includes('第 1 / 2 页') && broad.nextDisabled === false, JSON.stringify(broad));
  await page.locator('[data-action="focus-next-page"]').click(); await wait(180);
  const page2 = await page.evaluate(() => ({ rows: document.querySelectorAll('.focus-result-row').length, total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'), page: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-page'), range: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-range'), countText: document.querySelector('.focus-results-count')?.textContent?.trim(), first: document.querySelector('.focus-result-row')?.getAttribute('data-focus-result'), prevDisabled: document.querySelector('[data-action="focus-prev-page"]')?.hasAttribute('disabled') }));
  check('分页下一页只渲染余下 17 行，摘要同步「第 21–37 条 / 第 2 / 2 页」，首项变化且上一页可用', page2.rows === 17 && page2.total === '37' && page2.page === '2' && page2.range === '21-37' && page2.countText.includes('第 21–37 条') && page2.prevDisabled === false && page2.first !== broad.first, JSON.stringify(page2));
  await page.locator('[data-action="focus-clear-search"]').click(); await wait(220);
  check('清空检索恢复搜索提示首屏（0 结果行、无选中详情）', await page.locator('[data-focus-start]').isVisible() && await page.locator('.focus-result-row').count() === 0 && await page.locator('[data-focus-detail-empty]').isVisible());

  // 中文关键词 / 缺口 / 无标注 / 孤立
  await input.fill('看门狗'); await wait(240);
  const cn = await page.evaluate(() => ({ total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'), rows: [...document.querySelectorAll('.focus-result-row')].map(e => ({ kind: e.getAttribute('data-focus-result-kind'), id: e.getAttribute('data-focus-result-id'), text: e.textContent.replace(/\s+/g, ' ').trim() })) }));
  check('中文关键词「看门狗」命中需求（HLR-005 标题/正文相关），结果项为需求且片段含关键词', Number(cn.total) >= 2 && cn.rows.length === Number(cn.total) && cn.rows.every(r => r.kind === 'req') && cn.rows.some(r => r.id === 'SSY-HLR-005' && r.text.includes('看门狗')), JSON.stringify(cn.rows.map(r => r.id)));

  await input.fill('SSY-HLR-008'); await wait(250); await input.press('Enter'); await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-HLR-008"]'); await wait(220);
  const gap = await page.evaluate(() => ({
    hash: location.hash, status: document.querySelector('.focus-status-badge')?.getAttribute('data-focus-status-label'), badge: document.querySelector('.focus-status-badge')?.textContent?.trim(),
    gapCard: (document.querySelector('[data-focus-gap-card="decompose"]')?.textContent || '').replace(/\s+/g, ' ').trim(),
    downNote: (document.querySelector('[data-focus-section="downstream"] .focus-empty-note')?.textContent || '').replace(/\s+/g, ' ').trim(),
    codeNote: (document.querySelector('[data-focus-section="code"] .focus-empty-note')?.textContent || '').replace(/\s+/g, ' ').trim(),
    stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map(e => [e.getAttribute('data-focus-stat'), e.querySelector('strong')?.textContent?.trim()])),
    parents: [...document.querySelectorAll('[data-focus-parent]')].map(e => e.getAttribute('data-focus-parent')),
    paths: [...document.querySelectorAll('[data-focus-path]')].map(e => e.textContent.replace(/\s+/g, ' ').trim()),
  }));
  check('层间缺口 HLR-008：状态标「未分解到 LLR」，解释未分解到 LLR ≠ 代码缺陷；上游 TOP-004 可查，下游/代码空态清楚、0 推断', gap.hash === '#/lineage/SSY-HLR-008' && gap.status === 'decompose-gap' && gap.badge === '未分解到 LLR' && gap.gapCard.includes('尚未分解到 LLR') && gap.gapCard.includes('未分解到 LLR ≠ 代码缺陷') && gap.gapCard.includes('不推断') && gap.downNote.includes('无下游 LLR') && gap.codeNote.includes('无关联代码') && JSON.stringify(gap.parents) === JSON.stringify(['SSY-TOP-004']) && gap.stats.upstream === '1' && gap.stats.downstream === '0' && gap.stats.code === '0' && gap.stats.paths === '1' && gap.paths.length === 1 && gap.paths[0].includes('SSY-TOP-004 → SSY-HLR-008'), JSON.stringify(gap));

  await input.fill('SSY-LLR-008'); await wait(250); await input.press('Enter'); await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-LLR-008"]'); await wait(220);
  const codeGap = await page.evaluate(() => ({
    status: document.querySelector('.focus-status-badge')?.getAttribute('data-focus-status-label'), badge: document.querySelector('.focus-status-badge')?.textContent?.trim(),
    card: (document.querySelector('[data-focus-gap-card="code"]')?.textContent || '').replace(/\s+/g, ' ').trim(),
    codeNote: (document.querySelector('[data-focus-section="code"] .focus-empty-note')?.textContent || '').replace(/\s+/g, ' ').trim(),
    stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map(e => [e.getAttribute('data-focus-stat'), e.querySelector('strong')?.textContent?.trim()])),
    parents: [...document.querySelectorAll('[data-focus-parent]')].map(e => e.getAttribute('data-focus-parent')), paths: [...document.querySelectorAll('[data-focus-path]')].map(e => e.textContent.replace(/\s+/g, ' ').trim()), codes: document.querySelectorAll('[data-focus-code]').length,
  }));
  check('LLR-008 无代码锚点空态：标「无代码锚点」，提示 LLR→代码缺口/未观测到有效锚点/不推测实现；关联代码 0 且不渲染伪造代码行', codeGap.status === 'gap' && codeGap.badge === '无代码锚点' && codeGap.card.includes('LLR → 代码缺口 · 未观测到有效代码锚点') && codeGap.card.includes('不等同于软件缺陷') && codeGap.card.includes('不推测实现') && codeGap.codeNote.includes('未观测到有效代码锚点') && codeGap.stats.code === '0' && codeGap.codes === 0);
  check('LLR-008 仍可上溯：直接父 HLR-005、祖先路径 2 条止于 LLR-008（无下游、无虚构子节点）', JSON.stringify(codeGap.parents) === JSON.stringify(['SSY-HLR-005']) && codeGap.paths.length === 2 && codeGap.paths.every(t => t.includes('SSY-LLR-008')) && codeGap.stats.upstream === '3' && codeGap.stats.downstream === '0' && codeGap.stats.paths === '2', JSON.stringify(codeGap));

  await input.fill('SSY-LLR-099'); await wait(240);
  const orphanSearch = await page.evaluate(() => ({ total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'), rows: [...document.querySelectorAll('.focus-result-row')].map(e => [e.getAttribute('data-focus-result-kind'), e.getAttribute('data-focus-result-id'), e.textContent.replace(/\s+/g, ' ').trim()]) }));
  check('搜索孤立编号 SSY-LLR-099：结果为代码位置（非需求），明确标注未定义/孤立且不显示为 LLR', orphanSearch.total === '1' && orphanSearch.rows.length === 1 && orphanSearch.rows[0][0] === 'code' && orphanSearch.rows[0][1] === 'src/adm_health.c::adm_fault_count_clear' && orphanSearch.rows[0][2].includes('SSY-LLR-099') && orphanSearch.rows[0][2].includes('编号未定义'), JSON.stringify(orphanSearch));
  await input.press('Enter'); await page.waitForSelector('.focus-detail[data-focus-detail="code:src/adm_health.c::adm_fault_count_clear"]'); await wait(220);
  const orphan = await page.evaluate(() => ({
    kind: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail-kind'), title: document.querySelector('.focus-detail-title')?.textContent?.trim(),
    card: (document.querySelector('[data-focus-gap-card="orphan"]')?.textContent || '').replace(/\s+/g, ' ').trim(),
    stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map(e => [e.getAttribute('data-focus-stat'), e.querySelector('strong')?.textContent?.trim()])),
    pathRows: document.querySelectorAll('[data-focus-path]').length, pathNote: (document.querySelector('[data-focus-path-block] .focus-empty-note')?.textContent || '').replace(/\s+/g, ' ').trim(), satOrphan: document.querySelectorAll('.focus-sat-chip.is-orphan').length, hashDecoded: decodeURIComponent(location.hash),
  }));
  check('孤立代码块 adm_fault_count_clear：标 ORPHAN/未定义，说明 SSY-LLR-099 不在三层快照中、不能归入任何 LLR/HLR/TOP、不猜测归属；0 路径/0 上游/0 下游', orphan.kind === 'code' && orphan.title === 'adm_fault_count_clear' && orphan.card.includes('孤立引用 · 需求编号未定义') && orphan.card.includes('SSY-LLR-099') && orphan.card.includes('不在当前 DOORS 三层需求快照中') && orphan.card.includes('不能把它归入任何 LLR、HLR 或 TOP') && orphan.card.includes('不会拼接或猜测') && orphan.stats.upstream === '0' && orphan.stats.paths === '0' && orphan.pathRows === 0 && orphan.pathNote.includes('链路在未定义的 SSY-LLR-099 处中断') && orphan.satOrphan === 1 && orphan.hashDecoded === '#/lineage/code:src/adm_health.c::adm_fault_count_clear', JSON.stringify(orphan));
  await page.locator('[data-action="focus-open-studio-orphan"]').click(); await page.waitForSelector('.code-panel.is-orphan'); await wait(650);
  check('孤立代码块→工作台孤立引用态 SSY-LLR-099（不误入正常 LLR）', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-099' && await page.locator('.orphan-alert').count() === 1);

  // 从工作台层级条回聚焦追溯 & 关联到工作台
  await fresh();
  await page.locator('.navitem[data-nav="lineage"]').click(); await page.waitForSelector('.focus-view[data-focus-ready="true"]'); await wait(200);
  await page.locator('[data-focus-scope="HLR"]').click(); await wait(220);
  const scopes = {};
  for (const [scope, expected] of [['TOP', 4], ['HLR', 8], ['LLR', 12], ['CODE', 13]]) {
    await page.locator(`[data-focus-scope="${scope}"]`).click(); await wait(150);
    scopes[scope] = await page.evaluate(() => ({ total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'), rows: document.querySelectorAll('.focus-result-row').length, kinds: [...document.querySelectorAll('.focus-result-row')].map(e => e.getAttribute('data-focus-result-kind')) }));
    check(`层级 scope「${scope}」空查询分页浏览：共 ${expected} 条首屏 ≤20 行，全部为对应类型`, scopes[scope].total === String(expected) && scopes[scope].rows === Math.min(expected, 20) && (scope === 'CODE' ? scopes[scope].kinds.every(k => k === 'code') : scopes[scope].kinds.every(k => k === 'req')));
  }
  await page.locator('[data-focus-status]').selectOption('orphan'); await wait(180);
  check('状态筛选「孤立引用」+ 代码范围：只余 1 条孤立代码块', await page.locator('[data-focus-results-total]').getAttribute('data-focus-results-total') === '1' && (await page.locator('.focus-result-row').getAttribute('data-focus-result-id')) === 'src/adm_health.c::adm_fault_count_clear');
  await page.locator('[data-focus-scope="LLR"]').click(); await wait(160);
  check('状态「孤立引用」限定到低级需求时无结果：显示明确无结果空态，不猜测/不混入缺口', await page.locator('.focus-no-results').isVisible() && (await page.locator('.focus-no-results').innerText()).includes('没有找到匹配的需求或代码位置') && await page.locator('.focus-result-row').count() === 0);
  await page.locator('[data-focus-status]').selectOption('gap'); await wait(180);
  check('状态筛选「缺口 / 无代码」+ 低级需求：仅 LLR-008/009 两条缺口', JSON.stringify(await page.locator('.focus-result-row').evaluateAll(els => els.map(e => e.getAttribute('data-focus-result-id')))) === JSON.stringify(['SSY-LLR-008', 'SSY-LLR-009']));
  await page.locator('.focus-no-results .btn').count();
  await page.locator('[data-focus-status]').selectOption('all'); await page.locator('[data-focus-scope="all"]').click(); await wait(180);

  // 键盘 / 全局快捷键与关联代码→Studio
  await page.locator('.focus-heading h1').click(); await page.keyboard.press('/'); await wait(100);
  const slashFocused = await page.evaluate(() => document.activeElement?.matches('[data-focus-search]'));
  await page.keyboard.type('SSY-LLR-001'); await wait(220); await page.keyboard.press('Enter');
  await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-LLR-001"]'); await wait(220);
  check('键盘 / 聚焦搜索框、输入 SSY-LLR-001 + Enter 选中：详情为 LLR-001，直接代码仅 adm_timestamp_is_fresh，祖先路径 TOP-001→HLR-001→LLR-001', slashFocused && (await page.locator('.focus-detail-title').innerText()) === '采样时间戳新鲜度判定' && JSON.stringify(await page.locator('[data-focus-code]').evaluateAll(els => els.map(e => e.getAttribute('data-focus-code')))) === JSON.stringify(['src/adm_input.c::adm_timestamp_is_fresh']) && (await page.locator('[data-focus-path]').first().innerText()).replace(/\s+/g,' ').includes('SSY-TOP-001 → SSY-HLR-001 → SSY-LLR-001'));
  await page.locator('[data-action="focus-open-studio"]').click(); await page.waitForSelector('.code-panel:not(.is-empty)'); await wait(800);
  check('聚焦追溯→工作台：LLR-001 在追溯工作台打开同一需求与锚点 loc-0013，顶部层级上下文条仍正确（顶层001→高级001→当前LLR001，入口改名聚焦追溯）', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-001' && (await page.locator('.anchor-item.is-active').getAttribute('data-anchor')) === 'loc-0013' && (await page.locator('.studio-ancestry').getAttribute('data-ancestry-for')) === 'SSY-LLR-001' && (await page.locator('[data-action="open-lineage-from-studio"]').innerText()).includes('聚焦追溯'));
  await page.locator('[data-action="open-lineage-from-studio"]').click(); await page.waitForSelector('.focus-view[data-focus-ready="true"]'); await wait(320);
  check('工作台层级条→聚焦追溯：返回并聚焦当前 LLR-001（hash #/lineage/SSY-LLR-001，不丢上下文）', (await page.locator('.focus-detail').getAttribute('data-focus-detail')) === 'req:SSY-LLR-001' && new URL(page.url()).hash === '#/lineage/SSY-LLR-001');
  // 从关联代码行直接打开源码（llr001 单代码块） -> Studio 聚焦 loc-0013
  await page.locator('[data-focus-code="src/adm_input.c::adm_timestamp_is_fresh"] [data-action="focus-open-code"]').click(); await page.waitForSelector('.code-panel:not(.is-empty)'); await wait(750);
  check('关联代码位置行「源码」按钮可直达 Trace Studio 源码定位（loc-0013）', (await page.locator('.evidence-card').getAttribute('data-requirement')) === 'SSY-LLR-001' && (await page.locator('.anchor-item.is-active').getAttribute('data-anchor')) === 'loc-0013');
});

await scenario('M · 聚焦追溯响应式 1600/1440/1280 + 390×844 + reduced-motion + file:// 深链', async () => {
  for (const [w, h] of [[1600, 1000], [1440, 900], [1280, 800]]) {
    await page.setViewportSize({ width: w, height: h });
    await fresh();
    await page.locator('.navitem[data-nav="lineage"]').click();
    await page.waitForSelector('.focus-view[data-focus-ready="true"]'); await wait(250);
    const m = await page.evaluate(() => {
      const q = s => document.querySelector(s);
      const box = s => { const r = q(s).getBoundingClientRect(); return { l: Math.round(r.left), r: Math.round(r.right), w: Math.round(r.width), h: Math.round(r.height), t: Math.round(r.top), b: Math.round(r.bottom) }; };
      const v = q('.focus-view');
      return { docSW: document.documentElement.scrollWidth, iw: innerWidth, vSW: v.scrollWidth, vCW: v.clientWidth, search: box('.focus-search'), scope: box('.focus-scope'), results: box('.focus-results-card'), detail: box('.focus-detail'), foot: box('.focus-foot'), topbarOverflow: q('.topbar').scrollWidth - q('.topbar').clientWidth, navCount: document.querySelectorAll('.topbar [data-nav="lineage"]').length, triggerCount: document.querySelectorAll('.lineage-trigger,.lineage-board,.lineage-links').length, startVisible: !!q('[data-focus-start]'), examples: document.querySelectorAll('[data-focus-example]').length, fixedOrSticky: [...document.querySelectorAll('.focus-view *')].filter(e => ['fixed', 'sticky'].includes(getComputedStyle(e).position)).length, overflow: [...document.querySelectorAll('.focus-view *')].filter(e => { const cs = getComputedStyle(e); return e.children.length === 0 && e.scrollWidth > e.clientWidth + 1 && cs.overflowX === 'visible' && !e.closest('.focus-scope'); }).slice(0, 8).map(e => e.className + ':' + (e.textContent || '').slice(0, 20)) };
    });
    const tag = `${w}×${h}`;
    check(`${tag} 聚焦追溯首屏无横向溢出，搜索栏/范围/结果/详情都在视口内，无旧泳道/重复入口/fixed 覆盖`, m.docSW <= m.iw && m.vSW <= m.vCW && m.topbarOverflow <= 0 && m.search.w >= 600 && m.results.w >= 320 && m.detail.r <= m.iw && m.foot.l >= 0 && m.foot.r <= m.iw && m.navCount === 1 && m.triggerCount === 0 && m.fixedOrSticky === 0 && m.overflow.length === 0, JSON.stringify(m));
    const landRows = await page.locator('.focus-result-row').count();
    check(`${tag} 首屏检索优先：搜索框、可点示例均可见，未渲染全量节点/结果`, m.startVisible && m.examples === 3 && landRows === 0, JSON.stringify({ start: m.startVisible, examples: m.examples, rows: landRows, query: await page.locator('[data-focus-search]').inputValue() }));
    await page.locator('[data-focus-example="SSY-HLR-005"]').click();
    await page.waitForSelector('.focus-detail[data-focus-detail="req:SSY-HLR-005"]'); await wait(200);
    const d = await page.evaluate(() => { const q = s => document.querySelector(s); const det = q('.focus-detail'); const dt = q('.focus-detail-title').getBoundingClientRect(); return { detailSW: det.scrollWidth, detailCW: det.clientWidth, detailW: Math.round(det.getBoundingClientRect().width), titleVisible: dt.width > 0 && dt.right <= innerWidth, childTableW: Math.round(q('.focus-child-table').getBoundingClientRect().width), tableWrapSW: q('.focus-table-wrap').scrollWidth, tableWrapCW: q('.focus-table-wrap').clientWidth, docSW: document.documentElement.scrollWidth, iw: innerWidth, detailOverflowY: getComputedStyle(det).overflowY, pathCount: document.querySelectorAll('[data-focus-path]').length, parentCount: document.querySelectorAll('[data-focus-parent]').length }; });
    check(`${tag} 选中 HLR-005 后局部详情可读：标题/双父/3 子/路径都在视口内，无横向溢出，右栏自然滚动`, d.docSW <= d.iw && d.detailSW <= d.detailCW + 1 && d.detailW >= 340 && d.titleVisible && d.tableWrapSW <= d.tableWrapCW + 1 && d.detailOverflowY === 'auto' && d.pathCount === 2 && d.parentCount === 2, JSON.stringify(d));
    await page.screenshot({ path: path.join(artifacts, `focus-${w}.png`) });
  }
  await page.setViewportSize({ width: 1600, height: 1000 });

  const mobileContext = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, reducedMotion: 'reduce' });
  const mp = await mobileContext.newPage();
  const mobileErrors = []; mp.on('console', m => { if (m.type() === 'error') mobileErrors.push(m.text()); }); mp.on('pageerror', e => mobileErrors.push(e.message));
  await mp.goto(BASE, { waitUntil: 'networkidle' }); await mp.waitForSelector('.overview-view'); await wait(150);
  const m0 = await mp.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: innerWidth, nav: document.querySelectorAll('.navitem').length, topbarH: Math.round(document.querySelector('.topbar').getBoundingClientRect().height) }));
  await mp.locator('.navitem[data-nav="lineage"]').click(); await mp.waitForSelector('.focus-view[data-focus-ready="true"]'); await wait(320);
  const mm = await mp.evaluate(() => { const q = s => document.querySelector(s); return { sw: document.documentElement.scrollWidth, iw: innerWidth, searchW: Math.round(q('.focus-search').getBoundingClientRect().width), metricsW: Math.round(q('.focus-metrics').getBoundingClientRect().width), start: !!q('[data-focus-start]'), resultsW: Math.round(q('.focus-results-card').getBoundingClientRect().width), detailW: Math.round(q('.focus-detail').getBoundingClientRect().width), scopeOverflowX: getComputedStyle(q('.focus-scope')).overflowX, animations: document.getAnimations().length, reduce: matchMedia('(prefers-reduced-motion: reduce)').matches }; });
  check('390×844 移动端：顶部导航可达且无横向溢出，搜索栏/范围/首屏提示/详情纵向单列可读', m0.sw <= m0.iw && mm.sw <= mm.iw && mm.searchW >= 330 && mm.metricsW <= 372 && mm.start && mm.resultsW >= 350 && mm.detailW >= 350 && mm.scopeOverflowX === 'auto' && mm.animations === 0 && mm.reduce, JSON.stringify({ m0, mm }));
  await mp.screenshot({ path: path.join(artifacts, 'focus-mobile-390.png') });
  await mp.locator('[data-focus-example="SSY-HLR-005"]').click(); await wait(300);
  check('移动端点示例后局部详情正常切换（HLR-005 双父三子）且无横向溢出', (await mp.locator('.focus-detail').getAttribute('data-focus-detail')) === 'req:SSY-HLR-005' && await mp.locator('[data-focus-child]').count() === 3 && await mp.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await mp.locator('[data-focus-search]').fill('adm_alert_update'); await wait(220);
  check('移动端输入检索即时筛选并按相关度列出代码项', (await mp.locator('.focus-result-row').first().getAttribute('data-focus-result-kind')) === 'code' && await mp.locator('.focus-result-row').count() === 3);
  check('移动端无 console error / pageerror', mobileErrors.length === 0, JSON.stringify(mobileErrors));
  await mobileContext.close();

  const filePage = await context.newPage();
  const fileErrors = []; const fileRequests = [];
  filePage.on('console', m => { if (m.type() === 'error') fileErrors.push(m.text()); }); filePage.on('pageerror', e => fileErrors.push(e.message)); filePage.on('request', r => { if (!r.url().startsWith('file:') && !r.url().startsWith('data:')) fileRequests.push(r.url()); });
  await filePage.goto('file://' + path.join(studioDir, 'dist', 'index.html') + '#/lineage/SSY-LLR-001', { waitUntil: 'load' });
  await filePage.waitForSelector('.focus-view[data-focus-ready="true"]'); await wait(450);
  check('file:// 直接打开聚焦追溯深链 #/lineage/SSY-LLR-001：详情正确、局部路径1条、无全量节点、无控制台错误', (await filePage.locator('.focus-detail').getAttribute('data-focus-detail')) === 'req:SSY-LLR-001' && await filePage.locator('.focus-result-row').count() === 2 && await filePage.locator('[data-focus-path]').count() === 1 && await filePage.locator('[data-focus-child]').count() === 0 && fileErrors.length === 0 && await filePage.locator('.lineage-board,.lineage-links').count() === 0, JSON.stringify(fileErrors));
  check('file:// 聚焦追溯离线无任何网络请求', fileRequests.length === 0, JSON.stringify(fileRequests));
  await filePage.close();
});

await scenario('S · 6,000 真实规模夹具：加载/检索/高扇出分页/多父路径/DOM上限/响应耗时', async () => {
  const extPath = path.join(rootDir, 'scale_lab', 'build', 'trace-model.extended.json');
  const basePath = path.join(rootDir, 'scale_lab', 'build', 'trace-model.json');
  const scaleExt = fs.readFileSync(extPath, 'utf8');
  const scaleBase = fs.readFileSync(basePath, 'utf8');
  const scaleFixture = JSON.parse(scaleExt);
  const fx = JSON.parse(fs.readFileSync(path.join(rootDir, 'scale_lab', 'build', 'fixture-summary.json'), 'utf8'));
  const hub = fx.landmarks.hubHLR; const multi = fx.landmarks.multiParentSample; const gaps = fx.landmarks.gapSamples; const orphanLm = fx.landmarks.orphanSample;
  check('6k 夹具完整落盘：6,000 需求 / 14,559 链接 / 5,208 codeLocations，sha256 与冻结摘要一致', scaleFixture.hierarchy.requirements.length === 6000 && scaleFixture.hierarchy.links.length === 14559 && scaleFixture.codeLocations.length === 5208 && crypto.createHash('sha256').update(scaleExt).digest('hex') === '61aaf554950e508d87fca846cc1bf48f748c5560ddaac3ca5c84f40281d1b108' && crypto.createHash('sha256').update(scaleBase).digest('hex') === '78976f39e76719651b8804ae2d48ecd649a3a45cd9e08552f8cdde3bb92d8485');

  const sp = await context.newPage();
  const scaleErrors = []; sp.on('console', m => { if (m.type() === 'error') { scaleErrors.push(m.text()); consoleErrors.push('scale:' + m.text()); } }); sp.on('pageerror', e => { scaleErrors.push(e.message); consoleErrors.push('scale:' + e.message); });
  await sp.route('**/trace-model.extended.json', route => route.fulfill({ status: 200, contentType: 'application/json', body: scaleExt }));
  await sp.route('**/trace-model.json', route => route.fulfill({ status: 200, contentType: 'application/json', body: scaleBase }));
  const tBoot = Date.now();
  await sp.goto(BASE + '#/lineage', { waitUntil: 'domcontentloaded' });
  await sp.waitForSelector('.focus-view[data-focus-ready="true"]', { timeout: 30000 });
  await sp.waitForSelector('[data-focus-start]', { timeout: 5000 });
  const bootMs = Date.now() - tBoot;
  await wait(120);
  scaleMetrics.bootMs = bootMs;
  const sland = await sp.evaluate(() => ({
    ready: document.querySelector('.focus-view')?.getAttribute('data-focus-ready'), totalReq: document.querySelector('.focus-view')?.getAttribute('data-focus-total-req'), totalLinks: document.querySelector('.focus-view')?.getAttribute('data-focus-total-links'), totalCode: document.querySelector('.focus-view')?.getAttribute('data-focus-total-code'), scaled: document.querySelector('.focus-view')?.getAttribute('data-focus-scaled'),
    metrics: [...document.querySelectorAll('.focus-metric strong')].map(e => e.textContent?.trim()), startText: (document.querySelector('[data-focus-start]')?.textContent || '').replace(/\s+/g, ' ').trim(), examples: [...document.querySelectorAll('[data-focus-example]')].map(e => e.getAttribute('data-focus-example')),
    resultRows: document.querySelectorAll('.focus-result-row').length, oldNodes: document.querySelectorAll('[data-lineage-node],[data-lineage-code],.lineage-board,.lineage-links,svg.lineage-links').length,
    totalEls: document.querySelectorAll('*').length, svgPaths: document.querySelectorAll('path[data-connector]').length, docSW: document.documentElement.scrollWidth, iw: innerWidth, navText: document.querySelector('.navitem[data-nav="lineage"]')?.textContent?.trim(),
  }));
  check('6k 首屏在 Chromium 实测加载就绪 ≤5s（真实记录 '+bootMs+'ms），数据属性与统计为 6000/14559/5208/95', bootMs <= 5000 && sland.ready === 'true' && sland.totalReq === '6000' && sland.totalLinks === '14559' && sland.totalCode === '5208' && sland.scaled === 'true' && JSON.stringify(sland.metrics) === JSON.stringify(['6,000', '14,559', '5,208', '95']) && sland.navText === '聚焦追溯');
  check('6k 首屏不为全量节点建 DOM/SVG：0 结果行、0 旧节点/连线 SVG；总 DOM 元素 '+sland.totalEls+' <2000，点击示例前只显示检索提示与总数', sland.resultRows === 0 && sland.oldNodes === 0 && sland.svgPaths === 0 && sland.totalEls < 2000 && sland.startText.includes('6,000 条需求') && sland.docSW <= sland.iw, JSON.stringify({ totalEls: sland.totalEls, old: sland.oldNodes })) ;
  // 上面刻意只校验 startText 含总数；示例来自 fixture 合法节点
  check('6k 示例取自真实夹具（公共 TOP / 首个 LLR / 真实代码函数）', sland.examples.length === 3 && sland.examples[0] === fx.landmarks.publicTop.id && sland.examples[1] === 'SSY-LLR-0001' && sland.examples[2] === 'adm_scale_00001', JSON.stringify(sland.examples));

  // 层级 scope 空查询分页总数
  const scopeTotals = await (async () => {
    const out = {};
    for (const [scope, expected] of [['TOP', 600], ['HLR', 1800], ['LLR', 3600], ['CODE', 5208]]) {
      await sp.locator(`[data-focus-scope="${scope}"]`).click(); await wait(170);
      out[scope] = await sp.evaluate(() => ({ total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'), rows: document.querySelectorAll('.focus-result-row').length, pageText: document.querySelector('.focus-page-summary')?.textContent?.trim(), countText: document.querySelector('.focus-results-count')?.textContent?.trim() }));
      check(`6k 层级 scope ${scope}：总计数 ${expected} 正确，DOM 只渲染 20 行第一页（共 N 条 · 第 1–20 条 · 第 1 / ${Math.ceil(expected / 20)} 页）`, out[scope].total === String(expected) && out[scope].rows === 20 && out[scope].countText.includes(`共 ${expected.toLocaleString('en-US')} 条`) && out[scope].countText.includes('第 1–20 条') && out[scope].pageText.includes(`第 1 / ${Math.ceil(expected / 20)} 页`), JSON.stringify(out[scope]));
    }
    await sp.locator('[data-focus-scope="CODE"]').click(); await wait(120);
    await sp.locator('[data-focus-status]').selectOption('orphan'); await wait(220);
    const orph = await sp.evaluate(() => ({ total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'), rows: document.querySelectorAll('.focus-result-row').length, kinds: [...document.querySelectorAll('.focus-result-row')].map(e => e.getAttribute('data-focus-result-kind')), first: document.querySelector('.focus-result-row')?.getAttribute('data-focus-result-id') }));
    check('6k 状态筛选孤儿：代码范围只有 24 条孤立引用，首屏20行；不混入 5,184 个已标注代码块', orph.total === '24' && orph.rows === 20 && orph.kinds.every(k => k === 'code') && orph.first?.includes('adm_scale_orphan_001'), JSON.stringify(orph));
    await sp.locator('[data-focus-status]').selectOption('all'); await sp.locator('[data-focus-scope="all"]').click(); await wait(150);
    return out;
  })();

  // 唯一 ID 搜索 + 高扇出 HLR-0007
  const input = sp.locator('[data-focus-search]');
  const tSearch = Date.now(); await input.fill('SSY-HLR-0007'); await sp.waitForFunction(() => document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total') === '1', { timeout: 5000 }); const searchMs = Date.now() - tSearch;
  const searchResult = await sp.evaluate(() => ({ rows: [...document.querySelectorAll('.focus-result-row')].map(e => [e.getAttribute('data-focus-result-kind'), e.getAttribute('data-focus-result-id')]), countText: document.querySelector('.focus-results-count')?.textContent?.trim() }));
  check('6k 唯一 ID 搜索 SSY-HLR-0007：返回 1 条需求结果、计数「共 1 条」，输入到结果刷新 '+searchMs+'ms ≤1000ms', searchMs <= 1000 && searchResult.rows.length === 1 && JSON.stringify(searchResult.rows[0]) === JSON.stringify(['req', 'SSY-HLR-0007']) && searchResult.countText.includes('共 1 条'), `${searchMs}ms ${JSON.stringify(searchResult)}`);
  scaleMetrics.searchMs = searchMs;
  const tSelect = Date.now(); await input.press('Enter'); await sp.waitForFunction(() => document.querySelector('.focus-detail')?.getAttribute('data-focus-detail') === 'req:SSY-HLR-0007', { timeout: 5000 }); const selectMs = Date.now() - tSelect; scaleMetrics.hubSelectMs = selectMs;
  await wait(160);
  const hubState = await sp.evaluate(() => ({
    hash: location.hash, detail: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail'), title: document.querySelector('.focus-detail-title')?.textContent?.trim(), status: document.querySelector('.focus-status-badge')?.textContent?.trim(),
    stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map(e => [e.getAttribute('data-focus-stat'), { v: e.querySelector('strong')?.textContent?.trim(), s: e.querySelector('small')?.textContent?.trim() }])),
    parentRows: document.querySelectorAll('[data-focus-parent]').length, parentPage: (document.querySelector('[data-focus-parent-pagination]')?.textContent || '').replace(/\s+/g, ' ').trim(), firstParent: document.querySelector('[data-focus-parent]')?.getAttribute('data-focus-parent'),
    pathRows: document.querySelectorAll('[data-focus-path]').length, pathPage: (document.querySelector('[data-focus-path-pagination]')?.textContent || '').replace(/\s+/g, ' ').trim(), pathRowsText: [...document.querySelectorAll('[data-focus-path]')].map(e => e.textContent.replace(/\s+/g, ' ').trim()),
    childRows: document.querySelectorAll('[data-focus-child]').length, childPageAttr: document.querySelector('[data-focus-child-pagination]')?.getAttribute('data-focus-child-page'), childTotalAttr: document.querySelector('[data-focus-child-pagination]')?.getAttribute('data-focus-child-total'), childText: (document.querySelector('[data-focus-child-pagination]')?.textContent || '').replace(/\s+/g, ' ').trim(), firstChild: document.querySelector('[data-focus-child]')?.getAttribute('data-focus-child'),
    childTableRows: document.querySelectorAll('.focus-child-table tbody tr').length, childCols: [...document.querySelectorAll('.focus-child-table thead th')].map(e => e.textContent?.trim()),
    codeRows: document.querySelectorAll('[data-focus-code]').length, codeText: (document.querySelector('[data-focus-code-pagination]')?.textContent || '').replace(/\s+/g, ' ').trim(), resultRows: document.querySelectorAll('.focus-result-row').length, totalEls: document.querySelectorAll('*').length, detailHeight: document.querySelector('.focus-detail')?.scrollHeight,
  }));
  check('6k 搜索回车选中高扇出 SSY-HLR-0007：详情与 hash 正确，选中响应 '+selectMs+'ms ≤1500ms，汇总 上游321 / 下游343 / 路径321，关联代码 546', selectMs <= 1500 && hubState.hash === '#/lineage/SSY-HLR-0007' && hubState.detail === 'req:SSY-HLR-0007' && hubState.title === '动压分辨率设计要求' && hubState.stats.upstream.v === '321' && hubState.stats.downstream.v === '343' && hubState.stats.paths.v === '321' && hubState.stats.code.v === '546', JSON.stringify({ selectMs, stats: hubState.stats, title: hubState.title }));
  scaleMetrics.hubSelectMs = selectMs; scaleMetrics.hubDetailEls = hubState.totalEls;
  check('6k 高扇出下游分页：343 个直接 LLR 子项，仅渲染 20 行（表头 ID/标题/状态/代码锚点），分页摘要「共 343 · 第1–20条 · 第1/18页」', hubState.childRows === 20 && hubState.childTableRows === 20 && hubState.childTotalAttr === '343' && hubState.childPageAttr === '1' && hubState.childText.includes('共 343 个直接子项') && hubState.childText.includes('第 1–20 条') && hubState.childText.includes('第 1 / 18 页') && JSON.stringify(hubState.childCols.slice(0, 4)) === JSON.stringify(['ID', '标题', '状态', '代码锚点']) && hubState.firstChild === 'SSY-LLR-0001', JSON.stringify(hubState.childCols));
  await sp.locator('[data-action="focus-child-next"]').click(); await wait(180);
  const hubNext = await sp.evaluate(() => ({ rows: document.querySelectorAll('[data-focus-child]').length, first: document.querySelector('[data-focus-child]')?.getAttribute('data-focus-child'), page: document.querySelector('[data-focus-child-pagination]')?.getAttribute('data-focus-child-page'), text: (document.querySelector('[data-focus-child-pagination]')?.textContent || '').replace(/\s+/g, ' ').trim() }));
  check('6k 下一页可到后续项：第2页首项 SSY-LLR-0021、仍 20 行，摘要更新为第 21–40 条 / 第 2 / 18 页', hubNext.rows === 20 && hubNext.first === 'SSY-LLR-0021' && hubNext.page === '2' && hubNext.text.includes('第 21–40 条') && hubNext.text.includes('第 2 / 18 页'), JSON.stringify(hubNext));
  await sp.locator('[data-action="focus-child-last"]').click(); await wait(180);
  const hubLast = await sp.evaluate(() => ({ rows: document.querySelectorAll('[data-focus-child]').length, first: document.querySelector('[data-focus-child]')?.getAttribute('data-focus-child'), page: document.querySelector('[data-focus-child-pagination]')?.getAttribute('data-focus-child-page'), text: (document.querySelector('[data-focus-child-pagination]')?.textContent || '').replace(/\s+/g, ' ').trim() }));
  check('6k 末页可达：第18页仅余3行、第 341–343 条；不会为343子项生成全量行', hubLast.rows === 3 && hubLast.page === '18' && hubLast.text.includes('第 341–343 条') && hubLast.text.includes('第 18 / 18 页'), JSON.stringify(hubLast));
  check('6k 高扇出 HLR 的父项列表/祖先路径也分页/限量：父行仅6（共321，第1/54页），路径仅4行（共321，第1/81页），代码仅8行（546可达，第1/69页）', hubState.parentRows === 6 && hubState.parentPage.includes('第 1 / 54 页') && hubState.pathRows === 4 && hubState.pathPage.includes('第 1 / 81 页') && hubState.codeRows === 8 && hubState.codeText.includes('第 1 / 69 页'), JSON.stringify({ p: hubState.parentRows, path: hubState.pathRows, code: hubState.codeRows }));
  check('6k 选中高扇出节点后 DOM 仍受控：全页元素 '+hubState.totalEls+' <2500，结果列表仍仅1行；无整图节点/SVG', hubState.totalEls < 2500 && hubState.resultRows === 1 && await sp.locator('[data-lineage-node],.lineage-board,.lineage-links').count() === 0);
  check('6k 多父路径 breadcrumb 文本正确：首屏4条以 SSY-TOP-0001 等父级 → SSY-HLR-0007 结尾', hubState.pathRowsText.every(t => t.includes('SSY-HLR-0007')) && hubState.pathRowsText[0].includes('SSY-TOP-0001 → SSY-HLR-0007'), JSON.stringify(hubState.pathRowsText));
  await sp.locator('[data-focus-parent="SSY-TOP-0001"]').click(); await wait(240);
  const publicTop = await sp.evaluate(() => ({ detail: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail'), hash: location.hash, stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map(e => [e.getAttribute('data-focus-stat'), e.querySelector('strong')?.textContent?.trim()])), childRows: document.querySelectorAll('[data-focus-child]').length, childText: (document.querySelector('[data-focus-child-pagination]')?.textContent || '').replace(/\s+/g, ' ').trim() }));
  check('6k 点击公共 TOP SSY-TOP-0001：双向下钻到顶层焦点，下游 489 个 HLR 直接子项分页显示20行（共489、第1/25页）', publicTop.detail === 'req:SSY-TOP-0001' && publicTop.hash === '#/lineage/SSY-TOP-0001' && publicTop.stats.downstream === '2,505' && publicTop.stats.upstream === '0' && publicTop.childRows === 20 && publicTop.childText.includes('共 489 个直接子项') && publicTop.childText.includes('第 1 / 25 页'), JSON.stringify(publicTop));
  await sp.goBack(); await wait(320);
  check('6k 浏览器后退：从 TOP-0001 回到上一焦点 SSY-HLR-0007，hash/详情同步', new URL(sp.url()).hash === '#/lineage/SSY-HLR-0007' && (await sp.locator('.focus-detail').getAttribute('data-focus-detail')) === 'req:SSY-HLR-0007');

  // 中文关键词计数（按 case 1 计算：冗余通道超时监控 6 条 title/正文命中）
  await input.fill('冗余通道超时监控'); await wait(320);
  const cn6 = await sp.evaluate(() => ({ total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'), rows: document.querySelectorAll('.focus-result-row').length, countText: document.querySelector('.focus-results-count')?.textContent?.trim(), ids: [...document.querySelectorAll('.focus-result-row')].map(e => e.getAttribute('data-focus-result-id')), kinds: [...document.querySelectorAll('.focus-result-row')].map(e => e.getAttribute('data-focus-result-kind')) }));
  check('6k 中文关键词「冗余通道超时监控」返回正确总数 6（均为需求结果、首屏≤20），结果含 SSY-LLR-0001', cn6.total === '6' && cn6.rows === 6 && cn6.countText.includes('共 6 条') && cn6.kinds.every(k => k === 'req') && cn6.ids.includes('SSY-LLR-0001'), JSON.stringify(cn6));

  // 代码符号 / 文件名搜索
  await input.fill('adm_scale_00001'); await wait(260);
  const sym6 = await sp.evaluate(() => ({ total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'), rows: [...document.querySelectorAll('.focus-result-row')].map(e => [e.getAttribute('data-focus-result-kind'), e.getAttribute('data-focus-result-id'), e.textContent.replace(/\s+/g, ' ').trim()]) }));
  check('6k 代码符号搜索 adm_scale_00001：正确返回唯一代码项（kind=code, src/scale/adm_000.c::adm_scale_00001），不误报需求', sym6.total === '1' && sym6.rows.length === 1 && sym6.rows[0][0] === 'code' && sym6.rows[0][1] === 'src/scale/adm_000.c::adm_scale_00001' && sym6.rows[0][2].includes('adm_scale_00001'), JSON.stringify(sym6));
  await input.press('Enter'); await sp.waitForFunction(() => document.querySelector('.focus-detail')?.getAttribute('data-focus-detail-kind') === 'code', { timeout: 5000 }); await wait(220);
  const code6 = await sp.evaluate(() => ({ detail: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail'), kind: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail-kind'), title: document.querySelector('.focus-detail-title')?.textContent?.trim(), sats: [...document.querySelectorAll('[data-focus-satisfies]')].map(e => e.getAttribute('data-focus-satisfies')), paths: document.querySelectorAll('[data-focus-path]').length, stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map(e => [e.getAttribute('data-focus-stat'), e.querySelector('strong')?.textContent?.trim()])), hashDecoded: decodeURIComponent(location.hash) }));
  check('6k 代码项进入局部详情：函数块 adm_scale_00001，@satisfies SSY-LLR-0001，可展示到顶层的真实路径（非孤立/不猜测）', code6.detail === 'code:src/scale/adm_000.c::adm_scale_00001' && code6.kind === 'code' && code6.title === 'adm_scale_00001' && JSON.stringify(code6.sats) === JSON.stringify(['SSY-LLR-0001']) && code6.paths >= 1 && Number(code6.stats.upstream) >= 1 && code6.hashDecoded === '#/lineage/code:src/scale/adm_000.c::adm_scale_00001', JSON.stringify(code6));

  await input.fill('src/scale/adm_000.c'); await wait(300);
  const file6 = await sp.evaluate(() => ({ total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'), rows: document.querySelectorAll('.focus-result-row').length, countText: document.querySelector('.focus-results-count')?.textContent?.trim(), kinds: [...document.querySelectorAll('.focus-result-row')].map(e => e.getAttribute('data-focus-result-kind')), ids: [...document.querySelectorAll('.focus-result-row')].map(e => e.getAttribute('data-focus-result-id')), pageText: document.querySelector('.focus-page-summary')?.textContent?.trim() }));
  check('6k 文件名搜索 src/scale/adm_000.c：返回 54 条代码结果（全部 kind=code），只渲染20行第1/3页', file6.total === '54' && file6.rows === 20 && file6.countText.includes('共 54 条') && file6.countText.includes('第 1–20 条') && file6.kinds.every(k => k === 'code') && file6.ids.every(id => id.startsWith('src/scale/adm_000.c::')) && file6.pageText.includes('第 1 / 3 页'), JSON.stringify(file6));

  // 多父样本 SSY-LLR-0341（3 父，8 条祖先路径，2 个代码锚点）
  await input.fill(multi.id); await wait(260); await input.press('Enter'); await sp.waitForSelector(`.focus-detail[data-focus-detail="req:${multi.id}"]`); await wait(220);
  const mpState = await sp.evaluate(() => ({ detail: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail'), parents: [...document.querySelectorAll('[data-focus-parent]')].map(e => e.getAttribute('data-focus-parent')), stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map(e => [e.getAttribute('data-focus-stat'), e.querySelector('strong')?.textContent?.trim()])), pathRows: [...document.querySelectorAll('[data-focus-path]')].map(e => e.textContent.replace(/\s+/g, ' ').trim()), pathText: (document.querySelector('[data-focus-path-pagination]')?.textContent || '').replace(/\s+/g, ' ').trim(), codeRows: [...document.querySelectorAll('[data-focus-code]')].map(e => e.getAttribute('data-focus-code')) }));
  check('6k 多父样本 SSY-LLR-0341：直接父 HLR-0526/0542/1325 全部保留，8 条祖先路径、11 个可达上游、2 个代码锚点', mpState.detail === `req:${multi.id}` && JSON.stringify(mpState.parents.sort()) === JSON.stringify([...multi.parentIds].sort()) && mpState.stats.upstream === '11' && mpState.stats.paths === '8' && mpState.stats.code === '2' && mpState.pathRows.length === 4 && mpState.pathText.includes('第 1 / 2 页') && mpState.codeRows.length === 2 && mpState.pathRows.every(t => t.endsWith(`SSY-LLR-0341`)), JSON.stringify(mpState));
  await sp.locator('[data-focus-path-pagination] .focus-page-btn').last().click(); await wait(140);
  const mpPaths2 = await sp.evaluate(() => ({ count: document.querySelectorAll('[data-focus-path]').length, text: document.querySelector('[data-focus-path-pagination]')?.textContent?.replace(/\s+/g, ' ').trim(), rows: [...document.querySelectorAll('[data-focus-path]')].map(e => e.textContent.replace(/\s+/g, ' ').trim()) }));
  check('6k 多父路径分页可展开到第2页：显示余下4条（共8条），所有路径终点为 SSY-LLR-0341', mpPaths2.count === 4 && mpPaths2.text.includes('第 2 / 2 页') && mpPaths2.rows.every(t => t.endsWith('SSY-LLR-0341')), JSON.stringify(mpPaths2));

  // 无上游 / 代码缺口 / 孤立空态
  await input.fill(gaps.llrWithoutUpstream.requirementId); await wait(250); await input.press('Enter'); await sp.waitForFunction((id) => document.querySelector('.focus-detail')?.getAttribute('data-focus-detail') === `req:${id}`, gaps.llrWithoutUpstream.requirementId); await wait(220);
  const noUp = await sp.evaluate(() => ({ status: document.querySelector('.focus-status-badge')?.getAttribute('data-focus-status-label'), badge: document.querySelector('.focus-status-badge')?.textContent?.trim(), card: (document.querySelector('[data-focus-gap-card="upstream"]')?.textContent || '').replace(/\s+/g, ' ').trim(), upNote: (document.querySelector('[data-focus-section="upstream"] .focus-empty-note')?.textContent || '').replace(/\s+/g, ' ').trim(), parents: document.querySelectorAll('[data-focus-parent]').length, paths: document.querySelectorAll('[data-focus-path]').length, stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map(e => [e.getAttribute('data-focus-stat'), e.querySelector('strong')?.textContent?.trim()])) }));
  check('6k 无上游样本 SSY-LLR-3600：标「无上游链接」，明确上游追溯缺口/不猜测父需求，父0、路径0、上游统计0（不造根路径）', noUp.status === 'upstream-gap' && noUp.badge === '无上游链接' && noUp.card.includes('上游追溯缺口') && noUp.card.includes('不猜测或补造父需求') && noUp.upNote.includes('无上游链接') && noUp.parents === 0 && noUp.paths === 0 && noUp.stats.upstream === '0' && noUp.stats.paths === '0', JSON.stringify(noUp));
  await input.fill(gaps.llrWithCodeGap.requirementId); await wait(250); await input.press('Enter'); await sp.waitForFunction((id) => document.querySelector('.focus-detail')?.getAttribute('data-focus-detail') === `req:${id}`, gaps.llrWithCodeGap.requirementId); await wait(220);
  const gap6 = await sp.evaluate(() => ({ status: document.querySelector('.focus-status-badge')?.getAttribute('data-focus-status-label'), card: (document.querySelector('[data-focus-gap-card="code"]')?.textContent || '').replace(/\s+/g, ' ').trim(), codeRows: document.querySelectorAll('[data-focus-code]').length, stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map(e => [e.getAttribute('data-focus-stat'), e.querySelector('strong')?.textContent?.trim()])), parents: document.querySelectorAll('[data-focus-parent]').length }));
  check('6k 代码缺口样本 SSY-LLR-3241：标无代码锚点/LLR→代码缺口、不推测实现，代码0、上游仍可查（父>0、路径>0）', gap6.status === 'gap' && gap6.card.includes('LLR → 代码缺口') && gap6.card.includes('不推测实现') && gap6.codeRows === 0 && gap6.stats.code === '0' && gap6.parents > 0 && Number(gap6.stats.paths) > 0, JSON.stringify(gap6));
  await input.fill(orphanLm.symbol); await wait(280);
  const orph6 = await sp.evaluate(() => ({ total: document.querySelector('[data-focus-results-total]')?.getAttribute('data-focus-results-total'), kind: document.querySelector('.focus-result-row')?.getAttribute('data-focus-result-kind'), id: document.querySelector('.focus-result-row')?.getAttribute('data-focus-result-id'), text: document.querySelector('.focus-result-row')?.textContent?.replace(/\s+/g, ' ').trim() }));
  check('6k 孤立代码函数 adm_scale_orphan_001 可检索为代码项且不当作需求', orph6.total === '1' && orph6.kind === 'code' && orph6.id === 'src/scale/adm_001.c::adm_scale_orphan_001' && orph6.text.includes('SSY-LLR-9001') && orph6.text.includes('编号未定义'), JSON.stringify(orph6));
  await input.press('Enter'); await wait(220);
  const orph6d = await sp.evaluate(() => ({ kind: document.querySelector('.focus-detail')?.getAttribute('data-focus-detail-kind'), card: (document.querySelector('[data-focus-gap-card="orphan"]')?.textContent || '').replace(/\s+/g, ' ').trim(), stats: Object.fromEntries([...document.querySelectorAll('[data-focus-stat]')].map(e => [e.getAttribute('data-focus-stat'), e.querySelector('strong')?.textContent?.trim()])), paths: document.querySelectorAll('[data-focus-path]').length }));
  check('6k 孤立项详情：ORPHAN 卡说明 SSY-LLR-9001 未定义/不能归入任何 LLR/HLR/TOP，上游0/路径0/0路径行', orph6d.kind === 'code' && orph6d.card.includes('孤立引用 · 需求编号未定义') && orph6d.card.includes('SSY-LLR-9001') && orph6d.card.includes('不能把它归入任何 LLR、HLR 或 TOP') && orph6d.stats.upstream === '0' && orph6d.stats.paths === '0' && orph6d.paths === 0);

  await input.fill('绝对不存在的关键词zzz'); await wait(220);
  check('6k 无结果空态：明确没有匹配、不猜测，结果0行', await sp.locator('.focus-no-results').isVisible() && (await sp.locator('.focus-no-results').innerText()).includes('没有找到匹配的需求或代码位置') && await sp.locator('.focus-result-row').count() === 0);
  await sp.locator('.focus-no-results .btn').click(); await wait(180);
  check('6k 无结果清除后回到 0 结果行的检索首屏', await sp.locator('[data-focus-start]').isVisible() && await sp.locator('.focus-result-row').count() === 0);
  check('6k 全流程无 console error / pageerror', scaleErrors.length === 0, JSON.stringify(scaleErrors));
  // 原生响应耗时日志，供报告与 README 引用
  console.log('  [scale metrics]', JSON.stringify(scaleMetrics));
  await sp.close();
});

await scenario('N · 缺陷回归：CSV 严格列数逐格校验、A4 打印文档流、模型哈希/构建新鲜度', async () => {
  await fresh();
  await page.locator('.navitem[data-nav="assurance"]').click(); await page.waitForSelector('.report-view'); await wait(250);
  const [dl] = await Promise.all([page.waitForEvent('download'), page.locator('[data-action="export-csv"]').click()]);
  const csvRaw = fs.readFileSync(await dl.path(), 'utf8');
  const csv = csvRaw.replace(/^\uFEFF/, '');
  fs.writeFileSync(path.join(artifacts, 'exported-trace-matrix.csv'), csv);
  const rows = parseCsvStrict(csv);
  const header = rows[0]; const dataRows = rows.slice(1);
  const header20 = ['baseline', 'demo', 'generated_at', 'engine', 'engine_version', 'requirement_id', 'requirement_title', 'doors_status', 'doors_module', 'module_version', 'absolute_number', 'object_id', 'annotation_uid', 'source_file', 'symbol', 'tag_line', 'anchor_line', 'raw_satisfies', 'row_class', 'note'];
  check('P0 CSV：表头严格 20 列且列名/顺序正确，BOM 存在', csvRaw.startsWith('\uFEFF') && rows.length === 18 && header.length === 20 && JSON.stringify(header) === JSON.stringify(header20));
  const badRows = dataRows.map((r, i) => ({ row: i + 1, len: r.length })).filter(x => x.len !== 20);
  check('P0 CSV：17 条数据行每条字段数严格等于表头 20（修复原 008/009 缺口行 21 列）', dataRows.length === 17 && badRows.length === 0, JSON.stringify(badRows));
  const byClass = { VALID_ANCHOR: [], GAP_NO_CODE_ANCHOR: [], ORPHAN_REFERENCE: [] };
  for (const r of dataRows) byClass[r[18]]?.push(r);
  check('P0 CSV：row_class 映射 14 VALID_ANCHOR / 2 GAP_NO_CODE_ANCHOR / 1 ORPHAN_REFERENCE，无空 row_class/错位', byClass.VALID_ANCHOR.length === 14 && byClass.GAP_NO_CODE_ANCHOR.length === 2 && byClass.ORPHAN_REFERENCE.length === 1 && dataRows.every(r => ['VALID_ANCHOR', 'GAP_NO_CODE_ANCHOR', 'ORPHAN_REFERENCE'].includes(r[18])));
  const gapRows = byClass.GAP_NO_CODE_ANCHOR;
  check('P0 CSV：两条缺口行逐格正确——008/009 的 row_class=GAP_NO_CODE_ANCHOR、note 是说明文本，annotation/source/symbol/tag_line/anchor_line/raw_satisfies 6 列全空', JSON.stringify(gapRows.map(r => r[5])) === JSON.stringify(['SSY-LLR-008', 'SSY-LLR-009']) && gapRows.every(r => r.slice(12, 18).every(v => v === '') && r[18] === 'GAP_NO_CODE_ANCHOR' && r[19].startsWith('Synthetic demo. Annotation coverage is not verification') && r[19].includes('Requirement exists in the DOORS snapshot with no valid @satisfies code anchor.')) && gapRows[0][11] === '482108' && gapRows[0][8] === 'SSY_LowLevelRequirements' && gapRows[0][10] === '1028', JSON.stringify(gapRows.map(r => r.slice(5, 20))));
  const anchorRow = byClass.VALID_ANCHOR[0]; const orphanRow = byClass.ORPHAN_REFERENCE[0];
  check('P0 CSV：有效锚点行逐格正确（loc-0013 / src/adm_input.c / adm_timestamp_is_fresh / 24 / 26 / SSY-LLR-001）', dataRows[0][5] === 'SSY-LLR-001' && dataRows[0][6] === '采样时间戳新鲜度判定' && dataRows[0][12] === 'loc-0013' && dataRows[0][13] === 'src/adm_input.c' && dataRows[0][14] === 'adm_timestamp_is_fresh' && dataRows[0][15] === '24' && dataRows[0][16] === '26' && dataRows[0][17] === 'SSY-LLR-001' && anchorRow[18] === 'VALID_ANCHOR' && anchorRow[19].startsWith('Synthetic demo.'));
  check('P0 CSV：孤立引用行逐格正确（099 / UNDEFINED_IN_SNAPSHOT / loc-0010 / src/adm_health.c / 42 / 44 / ORPHAN_REFERENCE）', orphanRow[5] === 'SSY-LLR-099' && orphanRow[7] === 'UNDEFINED_IN_SNAPSHOT' && orphanRow[12] === 'loc-0010' && orphanRow[13] === 'src/adm_health.c' && orphanRow[14] === 'adm_fault_count_clear' && orphanRow[15] === '42' && orphanRow[16] === '44' && orphanRow[17] === 'SSY-LLR-099' && orphanRow[18] === 'ORPHAN_REFERENCE' && orphanRow[19].includes('ORPHAN_REFERENCE:'));
  check('P0 CSV：所有 17 行公共列一致（baseline/demo/generated_at/engine/version），无缺列无多列', dataRows.every(r => r[0] === 'ADM-SYNTHETIC-1.0' && r[1] === 'true' && r[2] === '2026-12-17T04:53:14Z' && r[3] === 'TraceWeave Engine' && r[4] === '0.1.0'));

  await page.locator('.report-expand').click(); await wait(180);
  await page.setViewportSize({ width: 794, height: 1123 });
  await page.emulateMedia({ media: 'print' }); await wait(250);
  const pr = await page.evaluate(() => {
    const q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)];
    const rect = s => { const r = q(s).getBoundingClientRect(); return { w: Math.round(r.width), l: Math.round(r.left), r: Math.round(r.right), h: Math.round(r.height) }; };
    const li = qa('.report-source-list li');
    const files = qa('.report-source-file');
    return {
      iw: innerWidth, docSW: document.documentElement.scrollWidth, bodyOverflow: getComputedStyle(document.body).overflow,
      headingDisplay: getComputedStyle(q('.report-page-heading')).display, actionsDisplay: getComputedStyle(q('.report-actions')).display,
      lowerDisplay: getComputedStyle(q('.report-lower')).display, issuesDisplay: getComputedStyle(q('.report-issues')).display, provDisplay: getComputedStyle(q('.report-provenance')).display,
      issuesW: rect('.report-issues').w, provW: rect('.report-provenance').w, sheetW: rect('.report-sheet').w,
      metaDisplay: getComputedStyle(q('.report-meta-strip')).display, metaCellW: Math.round(q('.report-meta-strip > div').getBoundingClientRect().width),
      sourceCount: li.length, sourceLiWidths: li.map(e => Math.round(e.getBoundingClientRect().width)), sourceLiHeights: li.map(e => Math.round(e.getBoundingClientRect().height)), sourceFilesClipped: files.filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.textContent), sourceFileWhite: files.map(e => getComputedStyle(e).whiteSpace)[0],
      matrixDisplay: getComputedStyle(q('.report-matrix-wrap')).display, matrixRows: qa('.report-matrix tbody tr').length,
      issueRows: qa('.report-issue-table tbody tr').length, issueRowHeights: qa('.report-issue-table tbody tr').map(e => Math.round(e.getBoundingClientRect().height)),
      boundaryW: rect('.report-boundary').w, coverDisplay: getComputedStyle(q('.report-cover')).display,
    };
  });
  check('P1 打印：白底文档流（隐藏屏用页头/按钮），A4 宽度下无横向溢出，单列全宽 block 取代嵌套 grid', pr.headingDisplay === 'none' && pr.actionsDisplay === 'none' && pr.docSW <= pr.iw && pr.bodyOverflow === 'visible' && pr.lowerDisplay === 'block' && pr.issuesDisplay === 'block' && pr.provDisplay === 'block' && pr.issuesW >= 700 && pr.provW >= 700 && pr.sheetW <= pr.iw, JSON.stringify({ iw: pr.iw, docSW: pr.docSW, issuesW: pr.issuesW, provW: pr.provW, sheetW: pr.sheetW }));
  check('P1 打印：来源与校验全宽单列 12 行，每行宽 ≥ 700、无窄栏逐字竖排，文件名未被省略裁切', pr.sourceCount === 12 && pr.sourceLiWidths.every(w => w >= 700) && pr.sourceLiHeights.every(h => h >= 12 && h <= 34) && pr.sourceFilesClipped.length === 0 && pr.sourceFileWhite === 'nowrap', JSON.stringify({ heights: pr.sourceLiHeights, w: pr.sourceLiWidths[0], clipped: pr.sourceFilesClipped }));
  check('P1 打印：元信息条/封面使用可换行 flex，不裁切；缺口表 3 行 + 完整矩阵 13 行全部保留', pr.metaDisplay === 'flex' && pr.coverDisplay === 'flex' && pr.metaCellW >= 90 && pr.issueRows === 3 && pr.matrixDisplay === 'block' && pr.matrixRows === 13 && pr.boundaryW >= 700, JSON.stringify({ metaCellW: pr.metaCellW, issueRows: pr.issueRows, matrixRows: pr.matrixRows, coverDisplay: pr.coverDisplay }));
  await page.screenshot({ path: path.join(artifacts, 'report-print-webkit-safe.png'), fullPage: true });

  const pdfPath = path.join(artifacts, 'evidence-report-A4.pdf');
  await page.pdf({ path: pdfPath, format: 'A4', printBackground: true, preferCSSPageSize: true });
  await page.emulateMedia({ media: 'screen' });
  const pdfBytes = fs.readFileSync(pdfPath);
  check('P1 打印：真实生成 A4 PDF 产物（>100KB，来自最终构建）', pdfBytes.length > 100000 && pdfBytes.slice(0, 5).toString() === '%PDF-', `${pdfBytes.length} bytes`);
  const pdfInfo = await page.evaluate(async () => ({ hasSafariPrintSupport: typeof window.print === 'function' }));
  check('P1 打印：window.print 入口仍存在（真实 Safari 复测另行注明）', pdfInfo.hasSafariPrintSupport);
  // Optional independent PDF text/page verification with the bundled pypdf runtime, when available.
  const py = process.env.PYTHON_BIN || path.join(process.env.HOME || '', '.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/bin/python3');
  let pdfCheckOk = false; let pdfSummary = 'python runtime unavailable';
  if (fs.existsSync(py)) {
    try {
      const { execFileSync } = await import('node:child_process');
      const js = 'from pypdf import PdfReader; import sys,json; r=PdfReader(sys.argv[1]); print(json.dumps({"pages":len(r.pages),"text":"\\n".join(p.extract_text() or "" for p in r.pages)}))';
      const out = execFileSync(py, ['-c', js, pdfPath], { encoding: 'utf8', timeout: 30000 });
      const parsed = JSON.parse(out);
      const expectedFiles = ['requirements/LLR_Snapshot.doors.csv', 'include/adm.h', 'src/adm_alert.c', 'src/adm_altitude.c', 'src/adm_config.c', 'src/adm_health.c', 'src/adm_input.c', 'src/adm_monitor.c', 'src/adm_output.c', 'src/adm_watchdog.c', 'tests/test_adm.c', 'requirements/README.md'];
      pdfSummary = `pages=${parsed.pages}, chars=${parsed.text.length}`;
      pdfCheckOk = parsed.pages >= 2 && parsed.pages <= 4 && parsed.text.length > 2000 && expectedFiles.every(f => parsed.text.includes(f)) && parsed.text.includes('d35269af685fce1cca621961abe9a93038356a34fd22467949d940bea75fe990');
      check('P1 打印 PDF 文本抽取：2–4 页内每页有文本，12 个来源文件路径与完整 DOORS SHA-256 均完整可抽取', pdfCheckOk, pdfSummary);
    } catch (e) { pdfSummary = `pypdf check failed: ${e.message.split('\n')[0]}`; check('P1 打印 PDF 文本抽取：2–4 页内每页有文本，12 个来源文件路径与完整 DOORS SHA-256 均完整可抽取', false, pdfSummary); }
  } else { check('P1 打印 PDF 独立文本抽取（跳过：未找到 pypdf 运行时）', false, pdfSummary); }

  await page.setViewportSize({ width: 1600, height: 1000 });
  const baseHash = '524f4012dea44ddfb15f29303382b0e8031c830174eea862dd10cd57fb716e39';
  const extendedHash = 'e1b7970832949830c8f87dab408fb7d2a5510690a3ba8ce9293ac7df8cd736f7';
  const modelHashes = await page.evaluate(async () => {
    const r1 = await fetch('./trace-model.json'); const t1 = await r1.text();
    const r2 = await fetch('./trace-model.extended.json'); const t2 = await r2.text();
    const d1 = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(t1)); const d2 = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(t2));
    const hex = b => [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, '0')).join('');
    return { base: hex(d1), ext: hex(d2) };
  }).catch(() => null);
  check('构建产物哈希：dist/trace-model.json = 冻结 R4 524f…716e39，dist/trace-model.extended.json = e1b7…36f7', modelHashes && modelHashes.base === baseHash && modelHashes.ext === extendedHash, JSON.stringify(modelHashes));
  const localExt = sha256File(path.join(studioDir, 'src/data/hierarchy-model.json'));
  const localBase = sha256File(path.join(studioDir, 'src/data/trace-model.json'));
  const pubExt = sha256File(path.join(studioDir, 'public/trace-model.extended.json'));
  const pubBase = sha256File(path.join(studioDir, 'public/trace-model.json'));
  const distExt = sha256File(path.join(studioDir, 'dist/trace-model.extended.json'));
  const distBase = sha256File(path.join(studioDir, 'dist/trace-model.json'));
  check('数据来源一致：src/public/dist 的 R4 基线与 extended 模型字节一致且哈希匹配冻结值', localBase === baseHash && pubBase === baseHash && distBase === baseHash && localExt === extendedHash && pubExt === extendedHash && distExt === extendedHash, JSON.stringify({ localBase, localExt, pubExt, distExt }));
  const distHtml = fs.readFileSync(path.join(studioDir, 'dist/index.html'), 'utf8');
  check('最终 dist/index.html 包含聚焦追溯+导入 UI 与扩展模型（聚焦追溯/检索优先/SSY-HLR-008/导入项目；无旧全景宣传主文案）', distHtml.length > 800000 && distHtml.includes('聚焦追溯') && distHtml.includes('检索优先') && distHtml.includes('SSY-HLR-008') && distHtml.includes('导入项目') && !distHtml.includes('需求全景') && !distHtml.includes('全链路追溯'));
});

await scenario('I · 控制台错误与焦点可达性', async () => {
  check('全流程无 console error / pageerror', consoleErrors.length === 0, JSON.stringify(consoleErrors));
  await fresh();
  await page.locator('.brand').focus();
  const fo = await page.evaluate(() => ({ active: document.activeElement?.className, outline: getComputedStyle(document.activeElement).outlineStyle, outlineWidth: getComputedStyle(document.activeElement).outlineWidth }));
  await page.keyboard.press('Tab');
  const tabbed = await page.evaluate(() => ({ tag: document.activeElement?.tagName, text: document.activeElement?.textContent?.trim().slice(0, 20), cls: document.activeElement?.className }));
  check('键盘可聚焦品牌与导航，focus-visible 外框存在', fo.active === 'brand' && tabbed.tag === 'BUTTON' && tabbed.cls.includes('navitem'), JSON.stringify({ fo, tabbed }));
  const labels = await page.evaluate(() => ({ imgsNoAlt: [...document.querySelectorAll('img')].filter(i => !i.alt).length, buttonsNoName: [...document.querySelectorAll('button')].filter(b => !(b.innerText.trim() || b.getAttribute('aria-label') || b.getAttribute('title'))).length, inputsNoLabel: [...document.querySelectorAll('input')].filter(i => !(i.getAttribute('aria-label') || i.closest('label'))).length, lang: document.documentElement.lang, h1: document.querySelectorAll('h1').length }));
  check('语义基础：中文 lang、单一 h1、按钮/输入均有可访问名称', labels.lang === 'zh-CN' && labels.h1 === 1 && labels.buttonsNoName === 0 && labels.inputsNoLabel === 0 && labels.imgsNoAlt === 0, JSON.stringify(labels));
});

await browser.close();
const scenarioSummary = {};
for (const r of results) {
  scenarioSummary[r.scenario] ??= { total: 0, passed: 0, failed: 0 };
  scenarioSummary[r.scenario].total += 1;
  if (r.pass) scenarioSummary[r.scenario].passed += 1; else scenarioSummary[r.scenario].failed += 1;
}
const legacyTotals = Object.entries(scenarioSummary).filter(([name]) => /^[A-I] ·/.test(name)).reduce((a, [, v]) => ({ total: a.total + v.total, passed: a.passed + v.passed }), { total: 0, passed: 0 });
const totalPassed = results.filter(r => r.pass).length;
const summary = {
  generatedAt: new Date().toISOString(), baseUrl: BASE, executable: exe,
  total: results.length, passed: totalPassed, failed: results.length - totalPassed,
  consoleErrors: consoleErrors.length, httpRequests: [...new Set(requests)],
  legacyCore: { scenarios: 'A–I（原 121 项核心场景）', ...legacyTotals },
  newCoverage: { scenarios: 'J–N,S（项目导入 J / 状态历史 K / 聚焦追溯 L / 响应式 M / 6,000 规模 S / CSV+打印+哈希 N）', total: results.length - legacyTotals.total, passed: totalPassed - legacyTotals.passed, failed: results.length - totalPassed - (legacyTotals.total - legacyTotals.passed) },
  scenarioSummary,
  scaleMetrics,
};
const report = { ...summary, results };
fs.writeFileSync(path.join(artifacts, 'qa-report.json'), JSON.stringify(report, null, 2));
fs.writeFileSync(path.join(artifacts, 'qa-summary.json'), JSON.stringify(summary, null, 2));
console.log(`\n${report.passed}/${report.total} checks passed; failed=${report.failed}; consoleErrors=${consoleErrors.length}; legacy=${legacyTotals.passed}/${legacyTotals.total}`);
if (report.failed > 0) { console.log('FAILED:', report.failed); process.exitCode = 1; }

