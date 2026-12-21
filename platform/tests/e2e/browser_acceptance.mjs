#!/usr/bin/env node
/**
 * Real-server browser acceptance for TraceWeave Platform Phase 1.
 *
 * Expects:
 *   --base-url        restarted real server seeded by real_acceptance.py (3 projects)
 *   --fresh-base-url  a second real server with a brand-new empty --data-dir
 *   --state           state.json written by real_acceptance.py
 *   --docs-dir        defaults to <repo>/platform/docs (screenshots are written there)
 *   --artifacts-dir   defaults to <script dir>/artifacts (JSON report)
 *
 * Checks real flagship hosting (/studio/{pid}/index.html on built studio/dist),
 * five-view navigation + lineage focus on SSY-LLR-003, real project console (/)
 * empty state + UI project creation + active CTA + real baseline diff view,
 * and zero unexpected console errors / page errors / external requests.
 * Playwright is loaded from studio/node_modules/playwright-core and the cached
 * Chromium headless shell is selected explicitly (version independent).
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '../../..');
const require = createRequire(import.meta.url);

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i].startsWith('--')) {
      const key = argv[i].slice(2);
      out[key] = argv[i + 1];
      i++;
    }
  }
  return out;
}

function loadPlaywright() {
  const candidates = [
    process.env.PLAYWRIGHT_CORE,
    path.join(REPO_ROOT, 'studio/node_modules/playwright-core'),
    path.join(__dirname, '../../../studio/node_modules/playwright-core'),
  ].filter(Boolean);
  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) return require(candidate);
  }
  throw new Error('playwright-core not found; set PLAYWRIGHT_CORE');
}

function findChromium() {
  if (process.env.CHROMIUM_PATH && fs.existsSync(process.env.CHROMIUM_PATH)) return process.env.CHROMIUM_PATH;
  const cache = process.env.PLAYWRIGHT_BROWSERS_PATH || path.join(os.homedir(), 'Library/Caches/ms-playwright');
  if (!fs.existsSync(cache)) return undefined;
  const dirs = fs.readdirSync(cache).filter((d) => d.startsWith('chromium_headless_shell')).sort();
  for (const dir of dirs) {
    for (const arch of ['chrome-headless-shell-mac-arm64', 'chrome-headless-shell-mac-x64', 'chrome-headless-shell-linux64', 'chrome-headless-shell-win64']) {
      const names = arch.includes('win') ? ['chrome-headless-shell.exe'] : ['chrome-headless-shell'];
      for (const name of names) {
        const candidate = path.join(cache, dir, arch, name);
        if (fs.existsSync(candidate)) return candidate;
      }
    }
  }
  const chromeDirs = fs.readdirSync(cache).filter((d) => d.startsWith('chromium-')).sort();
  for (const dir of chromeDirs) {
    const candidates = [
      ['chrome-mac-arm64', 'Google Chrome for Testing.app', 'Contents', 'MacOS', 'Google Chrome for Testing'],
      ['chrome-mac', 'Chromium.app', 'Contents', 'MacOS', 'Chromium'],
      ['chrome-linux', 'chrome'],
      ['chrome-linux64', 'chrome'],
      ['chrome-win', 'chrome.exe'],
    ];
    for (const rel of candidates) {
      const candidate = path.join(cache, dir, ...rel);
      if (fs.existsSync(candidate)) return candidate;
    }
  }
  return undefined;
}

const args = parseArgs(process.argv.slice(2));
if (!args['base-url'] || !args['fresh-base-url'] || !args.state) {
  console.error('Usage: node browser_acceptance.mjs --base-url URL --fresh-base-url URL --state STATE.json [--docs-dir DIR] [--artifacts-dir DIR]');
  process.exit(2);
}
const base = args['base-url'].replace(/\/$/, '');
const freshBase = args['fresh-base-url'].replace(/\/$/, '');
const docsDir = path.resolve(args['docs-dir'] || path.join(REPO_ROOT, 'platform/docs'));
const artifactsDir = path.resolve(args['artifacts-dir'] || path.join(__dirname, 'artifacts'));
fs.mkdirSync(docsDir, { recursive: true });
fs.mkdirSync(artifactsDir, { recursive: true });
const state = JSON.parse(fs.readFileSync(args.state, 'utf8'));
const ADM_NAME = state.projects.admArchive.name;
const ADM_PID = state.projects.admArchive.id;
const ADM_ACTIVE = state.projects.admArchive.evidenceRevisionId;
const ADM_SECOND = state.projects.admArchive.evidenceB;
const PATH_NAME = state.projects.admSourcePath.name;
const PATH_PID = state.projects.admSourcePath.id;
const ACME_NAME = state.projects.acme.name;
const ACME_PID = state.projects.acme.id;
const ADM_BASELINE = 'FLIGHT-ACCEPTANCE-A';
const PATH_BASELINE = 'Imported snapshot';
const ACME_BASELINE = 'ACME-B1';

const checks = [];
const norm = (value) => String(value == null ? '' : value).replace(/\s+/g, '').trim();
function check(name, ok, detail) {
  checks.push({ name, ok: !!ok, detail: detail === undefined ? null : String(detail).slice(0, 900) });
  process.stdout.write(`${ok ? 'PASS' : 'FAIL'}  ${name}${!ok && detail !== undefined ? ` — ${String(detail).slice(0, 500)}` : ''}\n`);
}

function instrument(page, bucket) {
  page.on('console', (msg) => {
    if (msg.type() === 'error') bucket.consoleErrors.push(msg.text());
  });
  page.on('pageerror', (err) => bucket.pageErrors.push(String(err)));
  page.on('request', (req) => bucket.requests.push(req.url()));
  page.on('requestfailed', (req) => bucket.failedRequests.push(`${req.url()} :: ${req.failure()?.errorText || ''}`));
  page.on('response', (resp) => {
    if (resp.status() >= 400) bucket.badResponses.push(`${resp.status()} ${resp.url()}`);
  });
}

function newBucket() {
  return { consoleErrors: [], pageErrors: [], requests: [], failedRequests: [], badResponses: [] };
}

function onlyLocal(bucket, origin) {
  return bucket.requests.filter((u) => !u.startsWith(origin + '/'));
}

async function run() {
  const { chromium } = loadPlaywright();
  const executablePath = findChromium();
  const browser = await chromium.launch({ headless: true, executablePath });
  const screenshots = {};
  const buckets = {};
  try {
    // ── 1. Real console on fresh server: empty state → create project via UI ──
    {
      const bucket = newBucket();
      buckets.consoleFresh = bucket;
      const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'zh-CN' });
      const page = await ctx.newPage();
      instrument(page, bucket);
      const resp = await page.goto(freshBase + '/', { waitUntil: 'networkidle', timeout: 30000 });
      check('console fresh: GET / -> 200 HTML', resp.status() === 200);
      await page.waitForFunction(() => {
        const e = document.querySelector('#empty-state');
        return e && !e.hidden && getComputedStyle(e).display !== 'none';
      }, null, { timeout: 10000 });
      const emptyText = await page.locator('#empty-state').innerText();
      check('console fresh: 空环境显示空状态（不预置 demo）', emptyText.includes('把真实项目接入 TraceWeave') && (await page.locator('.project-item').count()) === 0, emptyText.replace(/\s+/g, ' ').slice(0, 160));
      screenshots['preview-e2e-console-empty.png'] = path.join(docsDir, 'preview-e2e-console-empty.png');
      await page.screenshot({ path: screenshots['preview-e2e-console-empty.png'], fullPage: false });
      await page.locator('#empty-state [data-action="open-new-project"]').click();
      await page.waitForSelector('#new-project-dialog[open]', { timeout: 5000 });
      await page.locator('#np-name').fill('Console Browser Acceptance');
      await page.locator('#np-desc').fill('真实后端浏览器验收项目（空环境通过 UI 创建）');
      await page.locator('#np-submit').click();
      await page.waitForFunction(() => {
        const d = document.querySelector('#new-project-dialog');
        return d && !d.open;
      }, null, { timeout: 10000 });
      await page.waitForFunction(() => document.querySelector('#project-title')?.textContent === 'Console Browser Acceptance', null, { timeout: 10000 });
      const createdText = await page.locator('#workspace').innerText();
      check('console fresh: UI 新建真实项目成功并进入空工作区', (await page.locator('.project-item').count()) === 1 && createdText.includes('Console Browser Acceptance') && createdText.includes('尚未激活'), createdText.replace(/\s+/g, ' ').slice(0, 180));
      check('console fresh: 新项目三步均为空/待办且无 CTA', (await page.locator('#source-list .record').count()) === 0 && (await page.locator('#snapshot-list .record').count()) === 0 && (await page.locator('#evidence-list .record').count()) === 0 && (await page.locator('#open-studio-cta').count()) === 0 && (await page.locator('#active-panel').innerText()).includes('尚未激活'));
      const createdId = await page.locator('#project-id').innerText();
      const apiProjects = await (await fetch(freshBase + '/api/projects')).json();
      check('console fresh: 浏览器创建已持久化到真实后端 API', apiProjects.projects.length === 1 && apiProjects.projects[0].name === 'Console Browser Acceptance' && apiProjects.projects[0].id === createdId, createdId);
      await page.reload({ waitUntil: 'networkidle' });
      await page.waitForFunction(() => document.querySelector('#project-title')?.textContent === 'Console Browser Acceptance', null, { timeout: 10000 });
      check('console fresh: 刷新后保留选中项目与真实详情', (await page.locator('.project-item').count()) === 1 && (await page.locator('#project-desc').innerText()).includes('真实后端浏览器验收项目'));
      check('console fresh: 无非预期 console/page 错误', bucket.consoleErrors.length === 0 && bucket.pageErrors.length === 0 && bucket.failedRequests.length === 0 && bucket.badResponses.length === 0, JSON.stringify(bucket));
      const external = onlyLocal(bucket, freshBase);
      check('console fresh: 全部请求仅本地服务', external.length === 0, external.join(', '));
      await ctx.close();
    }

    // ── 2. Real console on seeded server: detail + active CTA + diff view ──
    {
      const bucket = newBucket();
      buckets.consoleSeeded = bucket;
      const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'zh-CN' });
      const page = await ctx.newPage();
      instrument(page, bucket);
      const resp = await page.goto(base + '/', { waitUntil: 'networkidle', timeout: 30000 });
      check('console seeded: GET / -> 200 HTML', resp.status() === 200);
      await page.waitForSelector('.project-item', { timeout: 10000 });
      await page.waitForFunction((n) => document.querySelectorAll('.project-item').length === n, 3, { timeout: 10000 });
      check('console seeded: 列出真实后端三个项目', (await page.locator('.project-item').count()) === 3);
      const admItem = page.locator('.project-item', { hasText: ADM_NAME });
      check('console seeded: 项目列表显示 ADM 真实项目', (await admItem.count()) === 1 && (await admItem.innerText()).includes('已生效'));
      await admItem.click();
      await page.waitForFunction((name) => document.querySelector('#project-title')?.textContent === name, ADM_NAME, { timeout: 10000 });
      await page.waitForSelector('#open-studio-cta', { timeout: 10000 });
      const cta = page.locator('#open-studio-cta');
      check('console seeded: 详情显示真实项目名/描述/项目 ID', (await page.locator('#project-title').innerText()) === ADM_NAME && (await page.locator('#project-desc').innerText()).includes('real data pipeline test') && (await page.locator('#project-id').innerText()) === ADM_PID);
      check('console seeded: active CTA href=/studio/{pid}/index.html', (await cta.getAttribute('href')) === `/studio/${ADM_PID}/index.html` && (await cta.getAttribute('target')) === '_blank' && ((await cta.getAttribute('rel')) || '').includes('noopener'), await cta.getAttribute('href'));
      check('console seeded: 版本列表/快照/源码为真实数量', (await page.locator('#evidence-list .record').count()) === 2 && (await page.locator('#snapshot-list .record').count()) === 2 && (await page.locator('#source-list .record').count()) === 1);
      const evListText = await page.locator('#evidence-list').innerText();
      check('console seeded: 展示真实 ADM 分层/覆盖率（12 需求，83.3%）', evListText.includes('83.3%') && evListText.includes('已覆盖 10 / 12 条需求') && evListText.includes('当前生效'), evListText.replace(/\s+/g, ' ').slice(0, 260));
      check('console seeded: 差异工作台默认选中 active→第二就绪版本', (await page.locator('#diff-from').inputValue()) === ADM_ACTIVE && (await page.locator('#diff-to').inputValue()) === ADM_SECOND, `${await page.locator('#diff-from').inputValue()} -> ${await page.locator('#diff-to').inputValue()}`);
      const apiBefore = await (await fetch(`${base}/api/projects/${ADM_PID}`)).json();
      await page.locator('#step-evidence').scrollIntoViewIfNeeded();
      await page.locator('#btn-compare-diff').click();
      await page.waitForSelector('#diff-workbench [data-diff-result]', { timeout: 15000 });
      await page.waitForTimeout(250);
      const diffText = await page.locator('#diff-workbench').innerText();
      check('console seeded: 真实 diff 摘要 1 项修改 / 3 个机器候选', /总变化 1 条/.test(diffText) && /疑似候选 3 条/.test(diffText) && diffText.includes('修改需求') && diffText.includes('总变化 totalChanges') && diffText.includes('疑似候选（未确认）'), diffText.replace(/\s+/g, ' ').slice(0, 360));
      check('console seeded: 真实 diff 明示只读/机器候选未确认/不是 invalid/不写回', diffText.includes('只读') && diffText.includes('机器候选未确认') && diffText.includes('不是 invalid') && diffText.includes('不计入总变化') && diffText.includes('不写回来源'));
      const details = page.locator('#diff-workbench details.diff-change');
      check('console seeded: 修改明细列出 SSY-LLR-003 与历史旧文/新文', (await details.count()) >= 1);
      await details.first().evaluate((el) => { el.open = true; });
      const changeText = await details.first().innerText();
      const newText = await details.first().locator('.diff-new pre').innerText();
      const oldText = await details.first().locator('.diff-old pre').innerText();
      check('console seeded: SSY-LLR-003 的旧/新正文完整且标出修订', changeText.includes('SSY-LLR-003') && changeText.includes('正文 text') && changeText.includes('旧值 old') && changeText.includes('新值 new') && newText.includes('【验收差异注入：修订】') && !oldText.includes('【验收差异注入：修订】') && oldText.includes('压力高度解算'), changeText.replace(/\s+/g, ' ').slice(0, 320));
      const suspectCards = page.locator('#diff-workbench .diff-suspect');
      check('console seeded: 真实 diff 显示 3 条未确认候选', (await suspectCards.count()) === 3, await suspectCards.count());
      const suspectTexts = await suspectCards.evaluateAll((els) => els.map((el) => el.innerText));
      check('console seeded: 每条候选标记未确认且无 invalid/批准按钮', suspectTexts.every((t) => t.includes('未确认') && !t.includes('invalid')) && (await page.locator('#diff-workbench .diff-suspects button').count()) === 0);
      await suspectCards.evaluateAll((els) => { for (const el of els) el.open = true; });
      const suspectAll = await page.locator('#diff-workbench .diff-suspects').innerText();
      check('console seeded: 候选包含层次链接/代码位置两类规则与 trigger 详情', suspectAll.includes('hierarchy-link-endpoint-substantive-change') && suspectAll.includes('code-location-requirement-substantive-change') && suspectAll.includes('实质变更字段') && suspectAll.includes('正文 text') && suspectAll.includes('@satisfies'), suspectAll.replace(/\s+/g, ' ').slice(0, 360));
      const apiAfter = await (await fetch(`${base}/api/projects/${ADM_PID}`)).json();
      check('console seeded: 查看差异前后 active 指针/审计/状态不变', apiAfter.active.evidenceRevisionId === ADM_ACTIVE && apiAfter.active.activatedAt === apiBefore.active.activatedAt && apiAfter.evidenceRevisions.filter((e) => e.isActive).length === 1 && apiAfter.audit.length === apiBefore.audit.length && apiAfter.evidenceRevisions.length === apiBefore.evidenceRevisions.length);
      await page.waitForTimeout(200);
      screenshots['preview-e2e-console.png'] = path.join(docsDir, 'preview-e2e-console.png');
      await page.screenshot({ path: screenshots['preview-e2e-console.png'], fullPage: false });
      screenshots['preview-e2e-console-full.png'] = path.join(docsDir, 'preview-e2e-console-full.png');
      await page.screenshot({ path: screenshots['preview-e2e-console-full.png'], fullPage: true });
      check('console seeded: 无非预期 console/page 错误/失败请求', bucket.consoleErrors.length === 0 && bucket.pageErrors.length === 0 && bucket.failedRequests.length === 0 && bucket.badResponses.length === 0, JSON.stringify(bucket));
      const external = onlyLocal(bucket, base);
      check('console seeded: 全部请求仅本地服务（无外部请求）', external.length === 0, external.join(', '));
      await ctx.close();
    }

    // ── 3. Real flagship hosted from studio/dist ─────────────────────────
    {
      const bucket = newBucket();
      buckets.flagship = bucket;
      const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'zh-CN' });
      const page = await ctx.newPage();
      instrument(page, bucket);
      const resp = await page.goto(`${base}/studio/${ADM_PID}/index.html`, { waitUntil: 'networkidle', timeout: 30000 });
      await page.waitForSelector('.overview-project', { timeout: 15000 });
      check('flagship: 托管页面 HTTP 200 且有应用标题', resp.status() === 200 && (await page.title()).includes('SSY TraceWeave'), await page.title());
      check('flagship: 总览显示真实项目名（动态模型）', (await page.locator('.overview-project').first().innerText()) === ADM_NAME, await page.locator('.overview-project').first().innerText());
      const pageModel = await page.evaluate(async () => {
        const r = await fetch('./trace-model.json', { cache: 'no-store' });
        const m = await r.json();
        return { ok: r.ok, name: m.project && m.project.name, demo: m.demo, requirements: m.stats && m.stats.requirements, coveragePct: m.stats && m.stats.coveragePct, generatedAt: m.generatedAt, schemaVersion: m.schemaVersion };
      });
      check('flagship: 运行时 trace-model.json 为 demo:false 真实 ADM 模型', pageModel.ok && pageModel.name === ADM_NAME && pageModel.demo === false && pageModel.requirements === 12 && pageModel.coveragePct === 83.3 && pageModel.schemaVersion === 'traceweave/v1', JSON.stringify(pageModel));
      check('flagship: 实际网络请求包含 ./trace-model.json 且未回退内嵌', bucket.requests.some((u) => u === `${base}/studio/${ADM_PID}/trace-model.json`) && !(await page.locator('body').innerText()).includes('运行时快照读取失败'));
      const bodyText = await page.locator('body').innerText();
      check('flagship: 总览展示真实 ADM 统计、需求编号与用户基线', bodyText.includes('12 条低层需求') && bodyText.includes('SSY-LLR-003') && bodyText.includes('SSY-LLR-008') && bodyText.includes('SSY-LLR-099') && bodyText.includes(ADM_BASELINE) && !bodyText.includes('ADM-SYNTHETIC'));
      const realHeaderPill = await page.locator('.snapshot-pill').innerText();
      check('flagship: demo:false 页头显示真实项目名+baseline，无合成演示徽标', (await page.locator('.demo-pill').count()) === 0 && realHeaderPill.includes(ADM_NAME) && realHeaderPill.includes(ADM_BASELINE), realHeaderPill);
      check('flagship: 真实模式总览无合成演示/DO-178C 风格文案，显示当前项目快照与本地导入边界', !bodyText.includes('合成演示') && !bodyText.includes('DO-178C Level C') && bodyText.includes('当前项目快照') && bodyText.includes('本地导入 · 非认证证据') && (await page.locator('.overview-foot').innerText()).includes('数据来自当前项目快照'), bodyText.slice(0, 320).replace(/\s+/g, ' '));
      const navs = await page.locator('.mainnav [data-nav]').evaluateAll((els) => els.map((e) => [e.getAttribute('data-nav'), e.textContent.trim()]));
      check('flagship: 五个主导航完整（总览/追溯工作台/覆盖与缺口/聚焦追溯/证据报告）', navs.length === 5 && JSON.stringify(navs.map((n) => n[0])) === JSON.stringify(['overview', 'studio', 'graph', 'lineage', 'assurance']) && navs.every((n) => n[1].length > 0), JSON.stringify(navs));
      screenshots['preview-e2e-flagship.png'] = path.join(docsDir, 'preview-e2e-flagship.png');
      await page.screenshot({ path: screenshots['preview-e2e-flagship.png'], fullPage: false });

      const views = [['studio', 'studio'], ['graph', 'coverage'], ['lineage', 'lineage'], ['assurance', 'assurance'], ['overview', 'overview']];
      for (const [nav, expected] of views) {
        await page.locator(`.mainnav [data-nav="${nav}"]`).click();
        await page.waitForFunction((v) => document.querySelector(`main[data-view="${v}"]`) !== null, expected, { timeout: 8000 });
        await page.waitForTimeout(180);
        const text = await page.locator(`main[data-view="${expected}"]`).innerText();
        check(`flagship: 导航 ${nav} 渲染 data-view=${expected} 且有真实内容`, text.length > 120, text.length);
        const demoChrome = text.includes('合成演示数据') || text.includes('DO-178C Level C') || text.includes('本页为合成演示') || text.includes('合成演示，非认证证据') || text.includes('合成演示 · 非真实航电软件');
        check(`flagship: 导航 ${nav} 真实模式无 Demo 合成标签`, !demoChrome && (await page.locator('.demo-pill, .meta-chip-demo').count()) === 0, text.slice(0, 160).replace(/\s+/g, ' '));
        if (nav === 'studio') check('flagship: 追溯工作台默认聚焦真实 SSY-LLR-003 并含代码位置', text.includes('SSY-LLR-003') && text.includes('压力高度 ISA 解算与四舍五入') && text.includes('adm_altitude_step'), text.slice(0, 200).replace(/\s+/g, ' '));
        if (nav === 'assurance') check('flagship: 证据报告显示真实项目名/覆盖率/基线，标注本地导入非认证', text.includes(ADM_NAME) && text.includes('83.3') && text.includes(ADM_BASELINE) && text.includes('本地导入') && text.includes('非认证证据') && !text.includes('合成演示'), text.slice(0, 260).replace(/\s+/g, ' '));
      }
      // Focused lineage: search a real requirement and open its local graph.
      await page.locator('.mainnav [data-nav="lineage"]').click();
      await page.waitForSelector('main[data-view="lineage"][data-focus-ready="true"]', { timeout: 10000 });
      const lineageSearch = page.locator('main[data-view="lineage"] input[aria-label^="检索需求编号"]');
      await lineageSearch.fill('SSY-LLR-003');
      await page.waitForSelector('[data-focus-result-kind="req"][data-focus-result-id="SSY-LLR-003"]', { timeout: 10000 });
      await page.locator('[data-focus-result-kind="req"][data-focus-result-id="SSY-LLR-003"]').click();
      await page.waitForSelector('[data-focus-detail="req:SSY-LLR-003"]', { timeout: 10000 });
      await page.waitForTimeout(250);
      const focusText = await page.locator('main[data-view="lineage"]').innerText();
      check('flagship: 聚焦追溯搜索并聚焦 SSY-LLR-003，展示局部证据链', focusText.includes('SSY-LLR-003') && focusText.includes('压力高度 ISA 解算与四舍五入') && (focusText.includes('adm_pressure_to_altitude_ft') || focusText.includes('adm_altitude_step')) && (await page.locator('[data-focus-detail="req:SSY-LLR-003"]').count()) === 1);
      const focusFooter = await page.locator('.focus-foot').innerText();
      check('flagship: 聚焦追溯真实模式页脚为当前项目快照（无合成演示）', !focusFooter.includes('合成演示') && focusFooter.includes('当前项目 extended 快照') && focusFooter.includes('数据来自当前项目快照'), focusFooter.replace(/\s+/g, ' ').slice(0, 300));
      screenshots['preview-e2e-flagship-lineage.png'] = path.join(docsDir, 'preview-e2e-flagship-lineage.png');
      await page.screenshot({ path: screenshots['preview-e2e-flagship-lineage.png'], fullPage: false });
      check('flagship: 无非预期 console/page 错误/失败请求/4xx-5xx', bucket.consoleErrors.length === 0 && bucket.pageErrors.length === 0 && bucket.failedRequests.length === 0 && bucket.badResponses.length === 0, JSON.stringify({ c: bucket.consoleErrors, p: bucket.pageErrors, f: bucket.failedRequests, r: bucket.badResponses }));
      const external = onlyLocal(bucket, base);
      check('flagship: 全部网络请求仅本地平台服务（无外部服务/字体/CDN）', external.length === 0, external.join(', '));
      check('flagship: 网络请求只访问本项目的 studio 资源', bucket.requests.every((u) => u === `${base}/studio/${ADM_PID}/index.html` || u.startsWith(`${base}/studio/${ADM_PID}/`)), [...new Set(bucket.requests)].join('\n'));
      await ctx.close();
    }

    // ── 4. Second project + non-SSY ACME overview (dynamic canvas check) ──
    {
      const bucket = newBucket();
      buckets.otherProjects = bucket;
      const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'zh-CN' });
      const page = await ctx.newPage();
      instrument(page, bucket);
      await page.goto(`${base}/studio/${PATH_PID}/index.html`, { waitUntil: 'networkidle', timeout: 30000 });
      await page.waitForSelector('.overview-project', { timeout: 15000 });
      check('flagship: 第二项目（sourcePath）总览显示自己的项目名', (await page.locator('.overview-project').first().innerText()) === PATH_NAME, await page.locator('.overview-project').first().innerText());
      const pathBody = await page.locator('body').innerText();
      check('flagship: sourcePath 项目使用中性默认基线 Imported snapshot 且无合成标签', pathBody.includes(PATH_BASELINE) && !pathBody.includes('ADM-SYNTHETIC') && !pathBody.includes('合成演示'), pathBody.slice(0, 240).replace(/\s+/g, ' '));
      await page.goto(`${base}/studio/${ACME_PID}/index.html`, { waitUntil: 'networkidle', timeout: 30000 });
      await page.waitForSelector('.overview-project', { timeout: 15000 });
      const acmeText = await page.locator('[data-view="overview"]').innerText();
      check('flagship: ACME 非 SSY 项目总览动态显示项目名与 ACME-SRS-* 需求', (await page.locator('.overview-project').first().innerText()) === ACME_NAME && acmeText.includes('ACME-SRS-001') && acmeText.includes('ACME-SRS-003') && acmeText.includes('3 条低层需求'), acmeText.replace(/\s+/g, ' ').slice(0, 300));
      const acmeModel = await page.evaluate(async () => (await (await fetch('./trace-model.json', { cache: 'no-store' })).json()));
      check('flagship: ACME 运行时模型无 SSY 且 demo:false', acmeModel.demo === false && JSON.stringify(acmeModel).includes('ACME-') && !JSON.stringify(acmeModel).includes('SSY'));
      const acmeBody = await page.locator('body').innerText();
      const acmePill = await page.locator('.snapshot-pill').innerText();
      check('flagship: ACME 页头显示自身项目名/ACME-B1 且总览无合成演示文案', acmePill.includes(ACME_NAME) && acmePill.includes(ACME_BASELINE) && (await page.locator('.demo-pill').count()) === 0 && acmeBody.includes(ACME_BASELINE) && !acmeBody.includes('合成演示') && !acmeBody.includes('DO-178C Level C'));
      screenshots['preview-e2e-flagship-acme.png'] = path.join(docsDir, 'preview-e2e-flagship-acme.png');
      await page.screenshot({ path: screenshots['preview-e2e-flagship-acme.png'], fullPage: false });
      // ACME non-SSY default: click Traced Workbench without route → must select ACME-SRS-001 itself.
      await page.locator('.mainnav [data-nav="studio"]').click();
      await page.waitForSelector('main[data-view="studio"]', { timeout: 10000 });
      await page.waitForTimeout(300);
      const acmeStudio = page.locator('main[data-view="studio"]');
      const acmeStudioText = await acmeStudio.innerText();
      const acmeReqId = (await page.locator('.evidence-card').getAttribute('data-requirement'));
      const acmeReqIdText = norm((await page.locator('.req-id').first().innerText()));
      const acmeCodeText = await page.locator('.code-panel').innerText();
      check('flagship: ACME 追溯工作台默认选中动态首个有锚点 LLR ACME-SRS-001（非 SSY-LLR-003）', acmeReqId === 'ACME-SRS-001' && acmeReqIdText === 'ACME-SRS-001' && acmeStudioText.includes('ACME-SRS-001') && acmeStudioText.includes('Increment') && !acmeStudioText.includes('未找到需求标识') && !acmeStudioText.includes('SSY-LLR-003'), `${acmeReqId} / ${acmeReqIdText} / ${acmeStudioText.slice(0, 240).replace(/\s+/g, ' ')}`);
      check('flagship: ACME 默认需求显示真实源码与 @satisfies 锚点 acme_next/src/engine.c', acmeCodeText.includes('acme_next') && acmeCodeText.includes('ACME-SRS-001') && acmeCodeText.includes('@satisfies') && !(await page.locator('.code-panel.is-empty').count()), acmeCodeText.slice(0, 260).replace(/\s+/g, ' '));
      check('flagship: ACME 工作台无错误合成标签与未找到标识', !acmeStudioText.includes('合成演示') && !acmeStudioText.includes('未找到') && (await page.locator('.demo-pill').count()) === 0);
      screenshots['preview-e2e-flagship-acme-studio.png'] = path.join(docsDir, 'preview-e2e-flagship-acme-studio.png');
      await page.screenshot({ path: path.join(docsDir, 'preview-e2e-flagship-acme-studio.png'), fullPage: false });
      const acmeViews = [['graph', 'coverage'], ['lineage', 'lineage'], ['assurance', 'assurance'], ['overview', 'overview'], ['studio', 'studio']];
      for (const [nav, expected] of acmeViews) {
        await page.locator(`.mainnav [data-nav="${nav}"]`).click();
        if (nav === 'lineage') await page.waitForSelector('main[data-view="lineage"][data-focus-ready="true"]', { timeout: 10000 });
        else await page.waitForSelector(`main[data-view="${expected}"]`, { timeout: 10000 });
        await page.waitForTimeout(200);
        const viewText = await page.locator(`main[data-view="${expected}"]`).innerText();
        const wholeText = await page.locator('body').innerText();
        const acmeDemoChrome = wholeText.includes('合成演示数据') || wholeText.includes('DO-178C Level C') || wholeText.includes('本页为合成演示') || wholeText.includes('合成演示，非认证证据');
        check(`flagship: ACME 导航 ${nav} 五视图正常且无错误合成/未找到 SSY 提示`, viewText.length > 80 && !acmeDemoChrome && !wholeText.includes('未找到需求标识 SSY-LLR-003') && (await page.locator('.demo-pill, .meta-chip-demo').count()) === 0, `${expected} len=${viewText.length} :: ${wholeText.slice(0, 160).replace(/\s+/g, ' ')}`);
        if (nav === 'lineage') check('flagship: ACME 聚焦追溯页动态显示 ACME 需求并可搜 ACME-SRS-001', viewText.includes('ACME-SRS-001') && !viewText.includes('SSY-LLR-001') && (await page.locator('[data-focus-example="ACME-SRS-001"]').count()) === 1, viewText.slice(0, 220).replace(/\s+/g, ' '));
        if (nav === 'assurance') check('flagship: ACME 证据报告显示 ACME 项目名与基线且非合成', viewText.includes(ACME_NAME) && viewText.includes(ACME_BASELINE) && !viewText.includes('合成演示') && viewText.includes('本地导入'));
      }
      check('flagship: 其他项目无非预期 console/page 错误/外部请求', bucket.consoleErrors.length === 0 && bucket.pageErrors.length === 0 && bucket.failedRequests.length === 0 && bucket.badResponses.length === 0 && onlyLocal(bucket, base).length === 0, JSON.stringify(bucket));
      await ctx.close();
    }
  } finally {
    await browser.close().catch(() => {});
  }

  const failed = checks.filter((c) => !c.ok);
  const report = {
    ok: failed.length === 0,
    ranAt: new Date().toISOString(),
    baseUrl: base,
    freshBaseUrl: freshBase,
    summary: { total: checks.length, passed: checks.length - failed.length, failed: failed.length },
    checks,
    buckets,
    screenshots: Object.fromEntries(Object.entries(screenshots).map(([name, file]) => [name, path.relative(REPO_ROOT, file)])),
  };
  fs.writeFileSync(path.join(artifactsDir, 'browser-acceptance-report.json'), JSON.stringify(report, null, 2) + '\n');
  process.stdout.write(`\nBROWSER_ACCEPTANCE ${report.ok ? 'PASS' : 'FAIL'} passed=${report.summary.passed} failed=${report.summary.failed} total=${report.summary.total}\n`);
  if (!report.ok) process.exitCode = 1;
}

run().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
