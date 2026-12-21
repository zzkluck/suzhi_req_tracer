#!/usr/bin/env node
/**
 * SSY TraceWeave 项目中心 —— 真实浏览器端到端检查（Playwright + 本地 mock server）。
 *
 * 运行：
 *   node platform/console/tests/ui_check.mjs
 *
 * 依赖：主工作区 studio/node_modules/playwright-core 与已缓存的 Chromium（不提交 node_modules）。
 * 可通过环境变量覆盖：PLAYWRIGHT_CORE / CHROMIUM_PATH / PYTHON_BIN。
 *
 * 覆盖：空状态 → 新建项目（含客户端/服务端校验、重名 409）→ 刷新保留选中 →
 * 源码上传归档 & 服务器路径（真实 base64、任务进度、摘要、失败任务）→
 * 需求快照（缺文件、表头/行/列校验错误、成功、计数与哈希）→
 * 证据构建（进度、覆盖率、分层统计、模型下载链接）→ 激活失败 503 + 重试 → 激活成功 →
 * 顶部 CTA href/target、新标签打开 → 刷新保留 → 新建第二个项目并切换 →
 * 1280 与 390 无横向溢出、按钮高度、表单标签、reduced-motion、console/page error 与外部请求统计。
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import readline from 'node:readline';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const CONSOLE_DIR = path.resolve(__dirname, '..');
const DOCS_DIR = path.resolve(__dirname, '../../docs');
const ARTIFACTS_DIR = path.join(__dirname, 'artifacts');
const require = createRequire(import.meta.url);

fs.mkdirSync(DOCS_DIR, { recursive: true });
fs.mkdirSync(ARTIFACTS_DIR, { recursive: true });

function log(msg) { process.stdout.write(msg + '\n'); }

function loadPlaywright() {
  const candidates = [
    process.env.PLAYWRIGHT_CORE,
    path.resolve(__dirname, '../../../../../../studio/node_modules/playwright-core'),
    path.resolve(__dirname, '../../../studio/node_modules/playwright-core'),
    path.resolve(CONSOLE_DIR, 'node_modules/playwright-core'),
  ].filter(Boolean);
  for (const c of candidates) {
    if (fs.existsSync(c)) return require(c);
  }
  throw new Error('找不到 playwright-core。请设置 PLAYWRIGHT_CORE 指向主工作区 studio/node_modules/playwright-core。');
}

function findChromium() {
  if (process.env.CHROMIUM_PATH && fs.existsSync(process.env.CHROMIUM_PATH)) return process.env.CHROMIUM_PATH;
  const cache = process.env.PLAYWRIGHT_BROWSERS_PATH || path.join(os.homedir(), 'Library/Caches/ms-playwright');
  if (!fs.existsSync(cache)) return undefined;
  const dirs = fs.readdirSync(cache).filter((d) => d.startsWith('chromium')).sort().reverse();
  const rels = [
    ['chrome-mac-arm64', 'Google Chrome for Testing.app', 'Contents', 'MacOS', 'Google Chrome for Testing'],
    ['chrome-mac-x64', 'Google Chrome for Testing.app', 'Contents', 'MacOS', 'Google Chrome for Testing'],
    ['chrome-mac', 'Chromium.app', 'Contents', 'MacOS', 'Chromium'],
    ['chrome-mac-arm64', 'Chromium.app', 'Contents', 'MacOS', 'Chromium'],
    ['chrome-linux', 'chrome'],
    ['chrome-linux64', 'chrome'],
    ['chrome-win', 'chrome.exe'],
  ];
  for (const d of dirs) {
    for (const rel of rels) {
      const p = path.join(cache, d, ...rel);
      if (fs.existsSync(p)) return p;
    }
    // headless shell
    const shellRoot = path.join(cache, d);
    try {
      for (const sub of fs.readdirSync(shellRoot)) {
        for (const name of ['chrome-headless-shell', 'headless_shell.exe']) {
          const p = path.join(shellRoot, sub, name);
          if (fs.existsSync(p)) return p;
        }
      }
    } catch (e) { /* ignore */ }
  }
  return undefined;
}

async function startMock() {
  const python = process.env.PYTHON_BIN || 'python3';
  const child = spawn(python, [path.join(__dirname, 'mock_server.py'), '--port', '0'], { stdio: ['ignore', 'pipe', 'pipe'] });
  let stderr = '';
  child.stderr.on('data', (d) => { stderr += d.toString(); });
  const url = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('mock server 启动超时：' + stderr)), 10000);
    const rl = readline.createInterface({ input: child.stdout });
    rl.on('line', (line) => {
      const m = /^MOCK_SERVER_READY\s+(http:\/\/[^\s]+)/.exec(line.trim());
      if (m) { clearTimeout(timer); resolve(m[1].endsWith('/') ? m[1] : m[1] + '/'); }
    });
    child.on('exit', (code) => { clearTimeout(timer); reject(new Error(`mock server 提前退出（code=${code}）：${stderr}`)); });
  });
  return { child, url };
}

const checks = [];
const failures = [];
function check(name, ok, detail) {
  checks.push({ name, ok: !!ok, detail: detail === undefined ? null : String(detail) });
  if (ok) log(`  PASS  ${name}`);
  else { failures.push(name); log(`  FAIL  ${name}${detail !== undefined ? ' — ' + detail : ''}`); }
}

const baseUrl = (u) => new URL(u, baseArg).toString();
let baseArg = '';

async function noOverflow(page) {
  return page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth, bw: document.body.scrollWidth }));
}

async function overflowOffenders(page) {
  return page.evaluate(() => {
    const iw = window.innerWidth;
    const out = [];
    for (const el of document.querySelectorAll('body *')) {
      if (el.closest('.sr-only') || el.classList.contains('skip-link') || el.closest('dialog:not([open])')) continue;
      // Intentionally horizontally scrollable table: descendants are clipped by .cov-table-wrap, document itself must not overflow.
      if (el.closest('.cov-table-wrap')) continue;
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden' || cs.position === 'fixed') continue;
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0 && r.right > iw + 1) out.push(`${el.tagName.toLowerCase()}#${el.id}.${String(el.className).slice(0, 30)} right=${Math.round(r.right)}`);
    }
    return out.slice(0, 8);
  });
}

async function collectJobProgress(page, scope, doneFn, timeoutMs = 22000) {
  const seen = [];
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    const snap = await page.evaluate((sc) => {
      const el = document.querySelector(`[data-job-slot="${sc}"]`);
      if (!el || el.hidden) return null;
      const msg = el.querySelector('[data-job-message]');
      const pct = el.querySelector('[data-job-pct]');
      const bar = el.querySelector('[data-job-bar]');
      return { msg: msg ? msg.textContent : '', pct: pct ? pct.textContent : '', aria: bar ? bar.getAttribute('aria-valuenow') : '' };
    }, scope);
    if (snap) {
      const key = `${snap.msg}|${snap.pct}`;
      if (!seen.some((s) => s.key === key)) seen.push({ key, ...snap });
    }
    if (await doneFn()) break;
    await page.waitForTimeout(90);
  }
  return seen;
}

async function setReqFiles(page, files) {
  for (const role of ['top', 'high', 'low', 'links']) {
    const f = files[role];
    await page.locator(`#req-${role}`).setInputFiles({ name: f.name, mimeType: 'text/csv', buffer: Buffer.from(f.content, 'utf8') });
  }
}

async function getJson(url) {
  const res = await fetch(url);
  return { status: res.status, body: await res.json() };
}

async function main() {
  const startedAt = new Date().toISOString();
  const { chromium } = loadPlaywright();
  const mock = await startMock();
  baseArg = mock.url;
  log(`mock server: ${mock.url}`);
  const executablePath = findChromium();
  log(`chromium: ${executablePath || '(playwright default)'}`);
  const browser = await chromium.launch({ executablePath, headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1, locale: 'zh-CN', colorScheme: 'light', reducedMotion: 'no-preference', acceptDownloads: true });
  const page = await context.newPage();
  page.setDefaultTimeout(12000);

  const unexpectedConsole = [];
  const expectedHttpConsole = [];
  const pageErrors = [];
  const externalRequests = [];
  const allRequests = [];
  page.on('console', (msg) => {
    if (msg.type() !== 'error') return;
    const text = msg.text();
    if (/^Failed to load resource: the server responded with a status of (400|409|422|503)\b/.test(text)) expectedHttpConsole.push(text);
    else unexpectedConsole.push(text);
  });
  page.on('pageerror', (err) => { pageErrors.push(String(err && err.stack ? err.stack : err)); });
  page.on('request', (req) => {
    const u = req.url();
    allRequests.push(u);
    try {
      const parsed = new URL(u);
      if ((parsed.protocol === 'http:' || parsed.protocol === 'https:') && !['127.0.0.1', 'localhost', '::1', '[::1]'].includes(parsed.hostname)) externalRequests.push(u);
    } catch (e) { /* data: 等非 URL 请求忽略 */ }
  });

  const screenshots = [];
  let pid = '';
  let pid2 = '';
  let eid = '';
  let seenUpload = [];
  let seenPath = [];
  let seenEvidence = [];
  const observedErrors = {};

  try {
    // ── 1. 空状态（1280） ────────────────────────────────────────────────
    log('\n[1] 空状态 1280');
    await page.goto(mock.url, { waitUntil: 'domcontentloaded' });
    await page.locator('#empty-state').waitFor({ state: 'visible' });
    const emptyTitle = await page.locator('#empty-title').innerText();
    const emptyText = await page.locator('#empty-state').innerText();
    check('空状态标题为「把真实项目接入 TraceWeave」', emptyTitle.includes('把真实项目接入 TraceWeave'), emptyTitle);
    check('空状态说明 3 个步骤', (await page.locator('.onboarding-step').count()) === 3 && ['输入源码', '导入需求', '生成并激活证据'].every((t) => emptyText.includes(t)));
    check('空环境不预置任何项目', (await page.locator('.project-item').count()) === 0 && (await page.locator('#project-list').innerText()).includes('还没有项目'));
    check('空状态时不渲染项目工作区', await page.locator('#workspace').isHidden());
    const ovEmpty = await noOverflow(page);
    check('1280 空状态无横向溢出', ovEmpty.sw <= ovEmpty.iw + 1, JSON.stringify(ovEmpty));
    const emptyShot = path.join(DOCS_DIR, 'preview-console-empty.png');
    await page.screenshot({ path: emptyShot, fullPage: true });
    screenshots.push(emptyShot);

    // 390 空状态
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(150);
    const ovEmpty390 = await noOverflow(page);
    check('390 空状态无横向溢出', ovEmpty390.sw <= ovEmpty390.iw + 1, JSON.stringify(ovEmpty390));
    await page.screenshot({ path: path.join(ARTIFACTS_DIR, 'mobile-empty.png'), fullPage: true });
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.waitForTimeout(120);

    // ── 2. 新建项目对话框 ────────────────────────────────────────────────
    log('\n[2] 新建项目对话框与校验');
    await page.locator('#empty-state [data-action="open-new-project"]').click();
    await page.locator('#new-project-dialog').waitFor({ state: 'visible' });
    check('新建项目对话框打开且标题正确', (await page.locator('#new-project-title').innerText()).includes('创建一个追溯项目'));
    await page.locator('#np-submit').click();
    await page.locator('#new-project-error').waitFor({ state: 'visible' });
    check('空名称客户端校验提示', (await page.locator('#new-project-error').innerText()).includes('请输入项目名称'));
    await page.locator('#np-name').fill('ADM 飞控核心');
    await page.locator('#np-desc').fill('飞控核心 CMake 工程与 DOORS 需求基线');
    await page.locator('#np-advanced summary').click();
    check('高级选项说明编号正则用途', (await page.locator('#np-pattern-hint').innerText()).includes('自动推导'));
    await page.locator('#np-pattern').fill('([');
    await page.locator('#np-submit').click();
    await page.waitForFunction(() => (document.querySelector('#new-project-error')?.textContent || '').includes('编号正则表达式无效'));
    check('非法 idPattern 正则给出明确错误', true);
    await page.locator('#np-pattern').fill('^ADM-[A-Z]+-\\d+$');
    await page.locator('#np-submit').click();
    await page.locator('#new-project-dialog').waitFor({ state: 'hidden' });
    await page.locator('#workspace').waitFor({ state: 'visible' });
    check('创建成功后自动选中新项目', (await page.locator('#project-title').innerText()) === 'ADM 飞控核心');
    check('项目描述与更新时间可见', (await page.locator('#project-desc').innerText()).includes('CMake 工程') && /最近更新 \d{4}-\d{2}-\d{2}/.test(await page.locator('#project-updated').innerText()));
    check('侧栏出现唯一选中项目', (await page.locator('.project-item').count()) === 1 && (await page.locator('.project-item').first().getAttribute('aria-current')) === 'true');
    const listAfterCreate = await getJson(baseUrl('api/projects'));
    pid = listAfterCreate.body.projects[0].id;
    check('API 列表含新项目且无 activeSummary', listAfterCreate.body.projects.length === 1 && listAfterCreate.body.projects[0].name === 'ADM 飞控核心' && listAfterCreate.body.projects[0].activeSummary === null);
    check('localStorage 记住选中项目 id', (await page.evaluate(() => localStorage.getItem('traceweave.console.selectedProjectId'))) === pid);
    check('初始三步均为待办状态', (await page.locator('#pill-source').innerText()).includes('待输入') && (await page.locator('#pill-requirements').innerText()).includes('待导入') && (await page.locator('#pill-evidence').innerText()).includes('待构建'));
    check('未激活时顶部不出现旗舰入口', (await page.locator('#open-studio-cta').count()) === 0 && (await page.locator('#active-panel').innerText()).includes('尚未激活'));
    check('创建成功 toast 提示', (await page.locator('#toasts').innerText()).includes('已创建'));

    // 重名 409
    await page.locator('#btn-new-project').click();
    await page.locator('#new-project-dialog').waitFor({ state: 'visible' });
    await page.locator('#np-name').fill('ADM 飞控核心');
    await page.locator('#np-submit').click();
    await page.waitForFunction(() => (document.querySelector('#new-project-error')?.textContent || '').includes('已存在名为'));
    observedErrors.duplicate = await page.locator('#new-project-error').innerText();
    check('重名 409 错误显示在对话框内', observedErrors.duplicate.includes('已存在名为「ADM 飞控核心」'), observedErrors.duplicate);
    await page.locator('#new-project-dialog .dialog-actions [data-action="close-dialog"]').click();
    await page.locator('#new-project-dialog').waitFor({ state: 'hidden' });

    // 刷新保留选中
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.locator('#workspace').waitFor({ state: 'visible' });
    check('刷新后仍选中上次项目并加载详情', (await page.locator('#project-title').innerText()) === 'ADM 飞控核心' && (await page.locator('.project-item').first().getAttribute('aria-current')) === 'true' && (await page.locator('#empty-state').isHidden()));

    // ── 3. 步骤 1：源码上传 + 服务器路径 + 失败 ──────────────────────────
    log('\n[3] 步骤 1 输入源码');
    await page.locator('#step-source').scrollIntoViewIfNeeded();
    check('源码输入提供上传与服务器路径两个选项', (await page.locator('[data-source-tab]').count()) === 2 && (await page.locator('#tab-upload').getAttribute('aria-selected')) === 'true');
    const zipBuf = Buffer.concat([Buffer.from([0x50, 0x4b, 0x03, 0x04]), Buffer.from('mock archive payload sensor-core v1')]);
    await page.locator('#source-archive').setInputFiles({ name: 'sensor-core.zip', mimeType: 'application/zip', buffer: zipBuf });
    check('选择归档后显示文件名与大小', (await page.locator('#source-archive-meta').innerText()).includes('sensor-core.zip') && (await page.locator('#source-archive-meta').innerText()).includes('B'));
    await page.locator('#source-preset').fill('sensor-core');
    await page.locator('#source-display-name').fill('传感器核心源码');
    await page.locator('#btn-source-submit').click();
    await page.waitForFunction(() => document.querySelector('#btn-source-submit')?.disabled === true);
    check('提交后按钮禁用防止重复提交', await page.locator('#btn-source-submit').isDisabled());
    seenUpload = await collectJobProgress(page, 'source', async () => page.evaluate(() => Array.from(document.querySelectorAll('#source-list .record')).some((r) => r.textContent.includes('传感器核心源码') && (r.querySelector('.pill')?.textContent || '').includes('已就绪'))));
    check('归档上传任务展示后台进度（queued → running → ready）', seenUpload.some((s) => /正在/.test(s.msg) && s.pct !== '0%' && s.pct !== ''), JSON.stringify(seenUpload));
    check('上传归档任务完成后出现就绪记录', await page.evaluate(() => Array.from(document.querySelectorAll('#source-list .record')).some((r) => r.textContent.includes('传感器核心源码') && r.textContent.includes('已就绪'))));
    let detail = (await getJson(baseUrl(`api/projects/${pid}`))).body;
    let upSrc = detail.sourceRevisions.find((s) => s.displayName === '传感器核心源码');
    check('mock 收到真实 base64 归档（名称/大小/哈希）', upSrc && upSrc.filename === 'sensor-core.zip' && upSrc.sizeBytes === zipBuf.length && upSrc.sha256.length === 64 && upSrc.summary && upSrc.summary.translationUnits === 42, JSON.stringify(upSrc && { filename: upSrc.filename, sizeBytes: upSrc.sizeBytes, status: upSrc.status }));
    check('归档任务完成后提交按钮恢复', !(await page.locator('#btn-source-submit').isDisabled()));

    // 失败任务（先切到服务器本地路径）
    await page.locator('#tab-path').click();
    await page.locator('#source-path').fill('/srv/traceweave/sources/missing-core');
    await page.locator('#source-preset').fill('missing-preset');
    await page.locator('#source-display-name').fill('缺失工具链的源码');
    await page.locator('#btn-source-submit').click();
    await page.waitForFunction(() => (document.querySelector('[data-error-slot="source"]')?.textContent || '').includes('CMake configure 失败'), null, { timeout: 20000 });
    await page.waitForFunction(() => document.querySelectorAll('#source-list .record').length === 2);
    observedErrors.sourceJob = await page.locator('[data-error-slot="source"]').innerText();
    check('失败任务显示服务端错误信息与重试按钮', observedErrors.sourceJob.includes('CMake configure 失败') && observedErrors.sourceJob.includes('重试'), observedErrors.sourceJob.slice(0, 140));
    const failedRecord = page.locator('#source-list .record', { hasText: '缺失工具链的源码' });
    const failedRecordText = await failedRecord.innerText();
    check('失败源码记录显示失败状态与排查建议', failedRecordText.includes('失败') && failedRecordText.includes('建议：确认 CMake preset') && failedRecordText.includes('CMake configure 失败'));
    await page.locator('[data-error-slot="source"] [data-action="dismiss-error"]').click();
    check('错误横幅可关闭', (await page.locator('[data-error-slot="source"] .error-banner').count()) === 0);

    await page.locator('#tab-path').click();
    check('切换到服务器本地路径面板', (await page.locator('#panel-path').isVisible()) && (await page.locator('#panel-upload').isHidden()) && (await page.locator('#tab-path').getAttribute('aria-selected')) === 'true');
    await page.locator('#source-path').fill('/srv/traceweave/sources/adm-core');
    await page.locator('#source-preset').fill('adm-core');
    await page.locator('#source-display-name').fill('ADM 飞控核心源码');
    await page.locator('#btn-source-submit').click();
    seenPath = await collectJobProgress(page, 'source', async () => page.evaluate(() => Array.from(document.querySelectorAll('#source-list .record')).some((r) => r.textContent.includes('ADM 飞控核心源码') && (r.querySelector('.pill')?.textContent || '').includes('已就绪'))));
    check('服务器路径任务展示后台进度', seenPath.some((s) => /正在/.test(s.msg)), JSON.stringify(seenPath));
    await page.waitForFunction(() => document.querySelectorAll('#source-list .record').length === 3 && Array.from(document.querySelectorAll('#source-list .record')).some((r) => r.textContent.includes('ADM 飞控核心源码') && (r.querySelector('.pill')?.textContent || '').includes('已就绪')));
    const latestSrcText = await page.locator('#source-list .record').first().innerText();
    check('最新源码记录显示 preset/生成器/CMake 版本', ['adm-core', 'Ninja', '3.29.6', '已就绪'].every((t) => latestSrcText.includes(t)), latestSrcText.replace(/\s+/g, ' ').slice(0, 220));
    const srcStatMap = await page.locator('#source-list .record').first().evaluate((el) => Object.fromEntries(Array.from(el.querySelectorAll('.stat')).map((s) => [s.querySelector('dt').textContent.trim(), s.querySelector('dd').textContent.replace(/\s+/g, ' ').trim()])));
    check('源码摘要：纳入目标 6/7、翻译单元 42、头文件 58、排除 1、唯一源文件 37', srcStatMap['纳入目标'] === '6/ 7 总数' || srcStatMap['纳入目标'] === '6 / 7 总数' || (srcStatMap['纳入目标'] || '').replace(/\s/g, '') === '6/7总数', JSON.stringify(srcStatMap));
    check('源码摘要其余统计正确', srcStatMap['翻译单元'] === '42' && srcStatMap['头文件'] === '58' && srcStatMap['生成文件'] === '3' && srcStatMap['排除'] === '1' && srcStatMap['唯一源文件'] === '37', JSON.stringify(srcStatMap));
    detail = (await getJson(baseUrl(`api/projects/${pid}`))).body;
    const pathSrc = detail.sourceRevisions.find((s) => s.displayName === 'ADM 飞控核心源码');
    check('服务器路径版本由 API 生成（preset 传给后端）', pathSrc && pathSrc.preset === 'adm-core' && pathSrc.status === 'ready' && pathSrc.generator === 'Ninja' && pathSrc.summary.targetsIncluded === 6 && pathSrc.summary.targetsTotal === 7);

    // ── 4. 步骤 2：需求快照 ──────────────────────────────────────────────
    log('\n[4] 步骤 2 导入需求快照');
    await page.locator('#step-requirements').scrollIntoViewIfNeeded();
    const reqStepText = await page.locator('#step-requirements').innerText();
    check('步骤 2 明示只保存校验、不写回 DOORS、不自动成为证据', reqStepText.includes('不会自动批准') && reqStepText.includes('不会写回 DOORS') && reqStepText.includes('不会成为当前证据'));
    check('四类文件均标注必需与格式提示', ['顶层需求', '高级需求', '低级需求', '追溯链接'].every((t) => reqStepText.includes(t)) && (reqStepText.match(/DOORS 九列 CSV/g) || []).length === 3 && reqStepText.includes('doors-trace-links-v1 CSV'));
    await page.locator('#btn-req-submit').click();
    await page.locator('[data-error-slot="requirements"] .error-banner').waitFor({ state: 'visible' });
    observedErrors.reqMissing = await page.locator('[data-error-slot="requirements"]').innerText();
    check('缺少需求文件时给出明确提示', observedErrors.reqMissing.includes('请选择全部四份需求文件') && observedErrors.reqMissing.includes('顶层需求 TOP'), observedErrors.reqMissing.slice(0, 160));
    check('客户端校验失败不产生快照', (await page.locator('#snapshot-list .record').count()) === 0);

    const goodTop = 'ID,Title,Type,Text,Parent\nTOP-001,系统需求,Top,顶层需求一,\nTOP-002,性能需求,Top,顶层需求二,\n';
    const goodHigh = 'ID,Title,Type,Text,Parent\nHLR-001,高级需求一,High,文本,TOP-001\nHLR-002,高级需求二,High,文本,TOP-001\nHLR-003,高级需求三,High,文本,TOP-002\n';
    const goodLow = 'ID,Title,Type,Text,Parent\nLLR-001,低级需求一,Low,文本,HLR-001\nLLR-002,低级需求二,Low,文本,HLR-002\nLLR-003,低级需求三,Low,文本,HLR-003\nLLR-004,低级需求四,Low,文本,HLR-003\n';
    const goodLinks = 'From,To,Type\nTOP-001,HLR-001,derives\nHLR-001,LLR-001,satisfies\n';
    const badHeaderTop = 'ID,Title,Type,Text\nTOP-001,系统需求,Top,顶层需求一\nTOP-002,性能需求,Top,顶层需求二\n';
    const badRowTop = 'ID,Title,Type,Text,Parent\nBAD_ROW,坏行,Top,缺少编号,\nTOP-002,性能需求,Top,顶层需求二,\n';

    await page.locator('#req-label').fill('飞控基线 2026.12');
    await page.locator('#req-baseline').fill('DOORS 基线 v2.4');
    await setReqFiles(page, {
      top: { name: 'top-requirements.csv', content: badHeaderTop },
      high: { name: 'high-requirements.csv', content: goodHigh },
      low: { name: 'low-requirements.csv', content: goodLow },
      links: { name: 'trace-links.csv', content: goodLinks },
    });
    check('选择四个文件后显示名称与大小', (await page.locator('#req-top-meta').innerText()).includes('top-requirements.csv') && (await page.locator('#req-links-meta').innerText()).includes('trace-links.csv'));
    await page.locator('#btn-req-submit').click();
    await page.waitForFunction(() => (document.querySelector('[data-error-slot="requirements"]')?.textContent || '').includes('需求快照校验失败'));
    observedErrors.reqHeader = await page.locator('[data-error-slot="requirements"]').innerText();
    check('表头列数不足的 422 指出文件/行/列', observedErrors.reqHeader.includes('需求快照校验失败') && observedErrors.reqHeader.includes('第 1 行') && observedErrors.reqHeader.includes('至少需要 5 列') && observedErrors.reqHeader.includes('top-requirements.csv'), observedErrors.reqHeader.slice(0, 260));
    check('422 校验失败不保存半成品快照', (await page.locator('#snapshot-list .record').count()) === 0);
    check('422 错误横幅带重试按钮', (await page.locator('[data-error-slot="requirements"] [data-action="retry-error"]').count()) === 1);

    await page.locator('#req-top').setInputFiles({ name: 'top-requirements.csv', mimeType: 'text/csv', buffer: Buffer.from(badRowTop, 'utf8') });
    await page.locator('#btn-req-submit').click();
    await page.waitForFunction(() => (document.querySelector('[data-error-slot="requirements"]')?.textContent || '').includes('需求编号'));
    observedErrors.reqRow = await page.locator('[data-error-slot="requirements"]').innerText();
    check('坏行 422 指出第 2 行与「需求编号」列', observedErrors.reqRow.includes('第 2 行') && observedErrors.reqRow.includes('需求编号'), observedErrors.reqRow.slice(0, 260));

    await page.locator('#req-top').setInputFiles({ name: 'top-requirements.csv', mimeType: 'text/csv', buffer: Buffer.from(goodTop, 'utf8') });
    await page.locator('#btn-req-submit').click();
    await page.waitForFunction(() => {
      const r = document.querySelector('#snapshot-list .record');
      return r && r.textContent.includes('飞控基线 2026.12') && r.textContent.includes('已暂存');
    }, null, { timeout: 8000 });
    check('校验通过后保存为已暂存需求快照', (await page.locator('#snapshot-list .record').count()) === 1 && (await page.locator('#pill-requirements').innerText()).includes('已暂存'));
    check('成功后错误横幅清除', (await page.locator('[data-error-slot="requirements"] .error-banner').count()) === 0);
    const snapText = await page.locator('#snapshot-list .record').first().innerText();
    const snapStatMap = await page.locator('#snapshot-list .record').first().evaluate((el) => Object.fromEntries(Array.from(el.querySelectorAll('.stat')).map((s) => [s.querySelector('dt').textContent.trim(), s.querySelector('dd').textContent.trim()])));
    check('快照显示 label / baseline / 计数 TOP 2 · HLR 3 · LLR 4 · 链接 2', snapText.includes('飞控基线 2026.12') && snapText.includes('DOORS 基线 v2.4') && snapStatMap['顶层 TOP'] === '2' && snapStatMap['高级 HLR'] === '3' && snapStatMap['低级 LLR'] === '4' && snapStatMap['追溯链接'] === '2', JSON.stringify(snapStatMap));
    const fileRows = page.locator('#snapshot-list .record .file-row');
    check('快照列出 4 个文件及短哈希（title 为完整哈希）', (await fileRows.count()) === 4 && (await fileRows.first().innerText()).includes('top-requirements.csv') && (await fileRows.first().locator('code').getAttribute('title')).length === 64 && (await fileRows.first().locator('code').innerText()).includes('…'));
    check('staged 快照提供次要「激活快照」按钮', (await page.locator('#snapshot-list [data-action="activate-snapshot"]').count()) === 1);
    detail = (await getJson(baseUrl(`api/projects/${pid}`))).body;
    const snap = detail.requirementSnapshots[0];
    check('API 保存的需求快照 staged 且 counts 完整', snap.status === 'staged' && snap.counts.top === 2 && snap.counts.high === 3 && snap.counts.low === 4 && snap.counts.links === 2 && snap.files.length === 4);
    check('表单成功提交后重置（label 恢复默认）', (await page.locator('#req-label').inputValue()) === '需求快照' && (await page.locator('#req-top-meta').innerText()).includes('未选择文件'));

    // ── 5. 步骤 3：生成证据模型 ──────────────────────────────────────────
    log('\n[5] 步骤 3 生成追溯模型');
    await page.locator('#step-evidence').scrollIntoViewIfNeeded();
    const srcOpts = await page.locator('#evidence-source option').allTextContents();
    const snapOpts = await page.locator('#evidence-snapshot option').allTextContents();
    check('源码下拉只列出就绪版本（默认最新 adm-core）', srcOpts.length === 2 && srcOpts[0].includes('ADM 飞控核心源码') && srcOpts[0].includes('adm-core') && !srcOpts.join(' ').includes('缺失工具链'), JSON.stringify(srcOpts));
    check('需求快照下拉列出可用快照及计数', snapOpts.length === 1 && snapOpts[0].includes('飞控基线 2026.12') && snapOpts[0].includes('TOP 2') && snapOpts[0].includes('HLR 3') && snapOpts[0].includes('LLR 4') && snapOpts[0].includes('链接 2'), JSON.stringify(snapOpts));
    check('就绪后「生成追溯模型」按钮可用', !(await page.locator('#btn-evidence-submit').isDisabled()));
    await page.locator('#btn-evidence-submit').click();
    await page.waitForFunction(() => document.querySelector('#btn-evidence-submit')?.disabled === true);
    check('提交构建后按钮禁用', await page.locator('#btn-evidence-submit').isDisabled());
    seenEvidence = await collectJobProgress(page, 'evidence', async () => page.evaluate(() => Array.from(document.querySelectorAll('#evidence-list .record')).some((r) => Array.from(r.querySelectorAll('.pill')).some((p) => p.textContent.trim() === '就绪'))));
    check('证据构建任务展示后台进度', seenEvidence.some((s) => /正在/.test(s.msg) && s.pct !== '0%'), JSON.stringify(seenEvidence));
    await page.waitForFunction(() => document.querySelectorAll('#evidence-list .record').length === 1 && document.querySelector('#evidence-list [data-action="activate-evidence"]'));
    detail = (await getJson(baseUrl(`api/projects/${pid}`))).body;
    eid = detail.evidenceRevisions[0].id;
    const evRec = detail.evidenceRevisions[0];
    check('API 证据版本 ready 且 summary 字段齐全', evRec.status === 'ready' && evRec.summary && evRec.summary.requirements === 9 && evRec.summary.covered === 8 && evRec.summary.gaps === 1 && evRec.summary.coveragePct === 88.9 && evRec.summary.levels.top === 2 && evRec.summary.levels.high === 3 && evRec.summary.levels.low === 4 && evRec.summary.levels.links === 2 && evRec.summary.levels.traceGaps === 1, JSON.stringify(evRec.summary));
    const evText = await page.locator('#evidence-list .record').first().innerText();
    check('证据卡片显示覆盖率与核心统计', ['88.9%', '已覆盖 8 / 9 条需求', '缺口 1 条', '标注总数 18', '问题 0 项', '需求总数 requirements', '已覆盖 covered', '缺口 gaps', '有效位置 validLocations', '孤立引用 orphanReferences', '标注总数 totalAnnotations', '问题 issues'].every((t) => evText.includes(t)), evText.replace(/\s+/g, ' ').slice(0, 300));
    const evStatMap = await page.locator('#evidence-list .record').first().evaluate((el) => Object.fromEntries(Array.from(el.querySelectorAll('.stat')).map((s) => [s.querySelector('dt').textContent.trim(), s.querySelector('dd').textContent.trim()])));
    check('证据统计数值正确（requirements 9 / covered 8 / gaps 1 / validLocations 10 / orphanReferences 1 / totalAnnotations 18 / issues 0）', evStatMap['需求总数 requirements'] === '9' && evStatMap['已覆盖 covered'] === '8' && evStatMap['缺口 gaps'] === '1' && evStatMap['有效位置 validLocations'] === '10' && evStatMap['孤立引用 orphanReferences'] === '1' && evStatMap['标注总数 totalAnnotations'] === '18' && evStatMap['问题 issues'] === '0', JSON.stringify(evStatMap));
    check('分层统计显示 top 2 / high 3 / low 4 / links 2 / traceGaps 1', (await page.locator('#evidence-list .level-chip').count()) >= 5 && evText.includes('追溯缺口'));
    const levelText = await page.locator('#evidence-list .level-grid').first().innerText();
    check('分层 chip 文案包含各层数量', ['顶层', 'TOP', '高级', 'HLR', '低级', 'LLR', '追溯链接', 'LINKS', '追溯缺口'].every((t) => levelText.includes(t)), levelText.replace(/\s+/g, ' ').slice(0, 200));
    const dl = page.locator('#evidence-list .record a[download]:not([data-review-package])');
    check('就绪版本提供模型下载链接', (await dl.count()) === 1 && (await dl.getAttribute('href')) === `/api/projects/${pid}/evidence-revisions/${eid}/model` && (await dl.innerText()).includes('下载模型'));
    const modelRes = await fetch(baseUrl(`api/projects/${pid}/evidence-revisions/${eid}/model`));
    check('模型下载接口返回 JSON', modelRes.status === 200 && (modelRes.headers.get('content-type') || '').includes('json'));
    // ── 6a. 审阅与交付：单就绪版本提供只读审阅质量包 ZIP 下载 ────────────────
    const pkgLinkOne = page.locator(`#evidence-list a[data-review-package][data-evidence-id="${eid}"]`);
    const pkgHrefOne = await pkgLinkOne.getAttribute('href');
    check('就绪证据卡出现「审阅与交付」与「下载审阅质量包 ZIP」链接', (await page.locator('#evidence-list [data-delivery-box]').count()) === 1 && (await pkgLinkOne.count()) === 1 && (await pkgLinkOne.innerText()).includes('下载审阅质量包 ZIP') && pkgHrefOne === `/api/projects/${pid}/evidence-revisions/${eid}/review-package` && (await pkgLinkOne.getAttribute('download')) !== null, pkgHrefOne);
    const deliveryTextOne = await page.locator('#evidence-list [data-delivery-box]').innerText();
    check('审阅与交付明示只读分析证据/移除 codeContents/非认证未签批不写回/包内容', ['审阅与交付', '只读分析证据包', '默认移除源代码正文', 'codeContents', '非认证', '未签批', '非电子签名', '不写回', '追踪矩阵 CSV', '自包含离线摘要 HTML', 'SHA256SUMS.txt'].every((t) => deliveryTextOne.includes(t)), deliveryTextOne.replace(/\s+/g, ' ').slice(0, 360));
    check('仅一个就绪版本时不显示对比基线选择器并说明原因', (await page.locator('#evidence-list select[data-review-baseline]').count()) === 0 && deliveryTextOne.includes('目前只有一个就绪版本'));
    const pkgFetchOne = await page.evaluate(async (href) => {
      const r = await fetch(href);
      const b = new Uint8Array(await r.arrayBuffer());
      return { status: r.status, ct: r.headers.get('content-type') || '', cd: r.headers.get('content-disposition') || '', magic: Array.from(b.slice(0, 2)), len: b.length };
    }, pkgHrefOne);
    check('mock：审阅质量包端点返回 attachment ZIP（PK 魔数、application/zip）', pkgFetchOne.status === 200 && pkgFetchOne.ct === 'application/zip' && /^attachment; filename="[A-Za-z0-9._-]+\.zip"$/.test(pkgFetchOne.cd) && pkgFetchOne.magic[0] === 0x50 && pkgFetchOne.magic[1] === 0x4b && pkgFetchOne.len > 100, JSON.stringify(pkgFetchOne));
    check('激活前顶部仍为未生效且无 CTA', (await page.locator('#open-studio-cta').count()) === 0 && (await page.locator('#active-panel').innerText()).includes('尚未激活') && (await page.locator('#pill-evidence').innerText()).includes('待激活'));

    // ── 6. 激活：失败 503 → 重试 → 成功 ──────────────────────────────────
    log('\n[6] 激活证据版本（失败重试 + 成功 + 打开旗舰入口）');
    let failOnce = true;
    const activatePattern = `**/api/projects/${pid}/evidence-revisions/${eid}/activate`;
    await page.route(activatePattern, async (route) => {
      if (failOnce) {
        failOnce = false;
        await route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ error: { code: 'SERVICE_UNAVAILABLE', message: '平台服务暂时不可用，请稍后重试。' } }) });
      } else {
        await route.continue();
      }
    });
    await page.locator('#evidence-list [data-action="activate-evidence"]').click();
    await page.waitForFunction(() => (document.querySelector('[data-error-slot="evidence"]')?.textContent || '').includes('平台服务暂时不可用'), null, { timeout: 6000 });
    observedErrors.activate503 = await page.locator('[data-error-slot="evidence"]').innerText();
    check('激活接口 503 显示中文错误横幅与重试按钮', observedErrors.activate503.includes('平台服务暂时不可用') && observedErrors.activate503.includes('重试'), observedErrors.activate503.slice(0, 140));
    detail = (await getJson(baseUrl(`api/projects/${pid}`))).body;
    check('激活失败后服务端 active 仍为空、页面无 CTA', detail.active === null && (await page.locator('#open-studio-cta').count()) === 0);
    check('激活失败后按钮恢复可用以便重试', !(await page.locator('#evidence-list [data-action="activate-evidence"]').isDisabled()));
    await page.locator('[data-error-slot="evidence"] [data-action="retry-error"]').click();
    await page.locator('#open-studio-cta').waitFor({ state: 'visible', timeout: 10000 });
    await page.unroute(activatePattern);
    check('重试后激活成功且错误横幅清除', (await page.locator('[data-error-slot="evidence"] .error-banner').count()) === 0 && (await page.locator('#active-panel.is-active').count()) === 1);
    const cta = page.locator('#open-studio-cta');
    check('主 CTA 文案为「打开旗舰追溯平台 →」', (await cta.innerText()).replace(/\s+/g, ' ').trim().includes('打开旗舰追溯平台') && (await cta.innerText()).includes('→'), await cta.innerText());
    check('主 CTA href = active.studioUrl（/studio/{pid}/index.html）', (await cta.getAttribute('href')) === `/studio/${pid}/index.html`, await cta.getAttribute('href'));
    check('主 CTA 新标签打开并带 rel=noopener', (await cta.getAttribute('target')) === '_blank' && ((await cta.getAttribute('rel')) || '').split(/\s+/).includes('noopener'));
    const activeText = await page.locator('#active-panel').innerText();
    check('顶部当前生效摘要显示证据版本/时间/操作人', activeText.includes('当前生效的证据版本') && activeText.includes('已生效') && activeText.includes('local-user') && activeText.includes(eid.slice(0, 12)) && /激活时间 \d{4}-\d{2}-\d{2}/.test(activeText), activeText.replace(/\s+/g, ' ').slice(0, 220));
    const evActiveText = await page.locator('#evidence-list .record').first().innerText();
    check('证据卡片标记当前生效并移除激活按钮', evActiveText.includes('当前生效') && (await page.locator('#evidence-list [data-action="activate-evidence"]').count()) === 0);
    check('步骤状态与侧栏徽标更新为已生效', (await page.locator('#pill-evidence').innerText()).includes('已生效') && (await page.locator('.project-item').first().innerText()).includes('已生效'));
    check('激活成功 toast 提示', (await page.locator('#toasts').innerText()).includes('已设为当前生效版本'));
    detail = (await getJson(baseUrl(`api/projects/${pid}`))).body;
    check('API active 指针、isActive、快照 active 状态一致', detail.active && detail.active.evidenceRevisionId === eid && detail.active.studioUrl === `/studio/${pid}/index.html` && detail.evidenceRevisions[0].isActive === true && detail.requirementSnapshots[0].status === 'active');
    const listApi = (await getJson(baseUrl('api/projects'))).body;
    check('API 项目列表 activeSummary 已更新', listApi.projects[0].activeSummary && listApi.projects[0].activeSummary.evidenceRevisionId === eid);

    // 真正点击 CTA 打开新标签
    const [studioPage] = await Promise.all([context.waitForEvent('page', { timeout: 6000 }), cta.click()]);
    await studioPage.waitForLoadState('domcontentloaded');
    const studioH1 = await studioPage.locator('h1').innerText();
    check('点击 CTA 在新标签打开旗舰界面地址', studioPage.url() === `${mock.url}studio/${pid}/index.html` && studioH1.includes('ADM 飞控核心'), `${studioPage.url()} · ${studioH1}`);
    await studioPage.close();

    // 刷新保留
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.locator('#open-studio-cta').waitFor({ state: 'visible', timeout: 10000 });
    check('刷新后保留选中项目与生效版本详情', (await page.locator('#project-title').innerText()) === 'ADM 飞控核心' && (await page.locator('#open-studio-cta').getAttribute('href')) === `/studio/${pid}/index.html` && (await page.locator('#evidence-list .record').count()) === 1 && (await page.locator('#source-list .record').count()) === 3 && (await page.locator('#snapshot-list .record').count()) === 1 && (await page.evaluate(() => localStorage.getItem('traceweave.console.selectedProjectId'))) === pid);

    // ── 6b. 只读版本差异工作台：单版本提示 → 第二版本 → 对比 → 候选 ─────
    log('\n[6b] 只读版本差异工作台（机器候选未确认）');
    await page.locator('#step-evidence').scrollIntoViewIfNeeded();
    check('仅一个就绪版本时提示需要两个版本且不显示比较按钮', (await page.locator('#diff-workbench [data-diff-hint="need-two"]').count()) === 1 && (await page.locator('#diff-workbench').innerText()).includes('需要两个已就绪') && (await page.locator('#btn-compare-diff').count()) === 0);
    const snapBRes = await fetch(baseUrl(`api/projects/${pid}/requirement-snapshots`), {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        label: '飞控基线 2026.12 B（修订）', baseline: 'DOORS 基线 v2.5',
        files: {
          top: { filename: 'top-requirements.csv', content: goodTop },
          high: { filename: 'high-requirements.csv', content: goodHigh },
          low: { filename: 'low-requirements.csv', content: goodLow },
          links: { filename: 'trace-links.csv', content: goodLinks },
        },
      }),
    });
    const snapB = snapBRes.status === 201 ? (await snapBRes.json()).requirementSnapshot : null;
    check('mock：第二需求快照已保存（staged）', snapBRes.status === 201 && !!snapB && snapB.status === 'staged');
    const evBuildBRes = await fetch(baseUrl(`api/projects/${pid}/evidence-builds`), {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ requirementSnapshotId: snapB.id }),
    });
    const evBuildB = evBuildBRes.status === 202 ? await evBuildBRes.json() : null;
    check('mock：第二证据构建已提交', evBuildBRes.status === 202 && !!evBuildB && evBuildB.job.kind === 'evidence_build');
    let jobB = null;
    for (let i = 0; i < 120; i++) {
      jobB = (await getJson(baseUrl(`api/jobs/${evBuildB.job.id}`))).body;
      if (jobB.status === 'succeeded' || jobB.status === 'failed') break;
      await new Promise((resolve) => setTimeout(resolve, 60));
    }
    check('mock：第二证据构建就绪（ready）', jobB && jobB.status === 'succeeded');
    const eidB = evBuildB.evidenceRevision.id;
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => document.querySelectorAll('#evidence-list .record').length === 2 && !!document.querySelector('#btn-compare-diff'), null, { timeout: 10000 });
    check('两个就绪版本后出现差异工作台与两个版本选择器', (await page.locator('#diff-workbench').count()) === 1 && (await page.locator('#diff-from option').count()) === 2 && (await page.locator('#diff-to option').count()) === 2 && (await page.locator('#diff-from').inputValue()) === eid && (await page.locator('#diff-to').inputValue()) === eidB, `${await page.locator('#diff-from').inputValue()} -> ${await page.locator('#diff-to').inputValue()}`);
    const wbIntro = await page.locator('#diff-workbench').innerText();
    check('差异工作台标明只读与机器候选边界', wbIntro.includes('只读') && wbIntro.includes('不是 invalid') && wbIntro.includes('不写回来源') && wbIntro.includes('机器候选未确认'));
    await page.locator('#btn-compare-diff').click();
    await page.waitForSelector('#diff-workbench [data-diff-result]', { timeout: 10000 });
    const diffText = await page.locator('#diff-workbench').innerText();
    check('差异结果展示修改需求/总变化 1/疑似候选 2 摘要', diffText.includes('修改需求') && diffText.includes('总变化 totalChanges') && diffText.includes('疑似候选（未确认）') && /总变化 1 条/.test(diffText) && /疑似候选 2 条/.test(diffText), diffText.replace(/\s+/g, ' ').slice(0, 360));
    check('差异结果明示候选不计入总变化且不是 invalid', diffText.includes('不计入总变化') && diffText.includes('不是 invalid'));
    await page.locator('#diff-workbench details.diff-change').first().evaluate((el) => { el.open = true; });
    const reqChangeText = await page.locator('#diff-workbench details.diff-change').first().innerText();
    check('修改需求展示 ID、字段与旧/新完整值', reqChangeText.includes('MOCK-LLR-001') && reqChangeText.includes('正文 text') && reqChangeText.includes('旧值 old') && reqChangeText.includes('新值 new') && reqChangeText.includes('旧基线正文：飞控基线 2026.12') && reqChangeText.includes('新基线正文：飞控基线 2026.12 B（修订）'), reqChangeText.replace(/\s+/g, ' ').slice(0, 300));
    const suspectCards = page.locator('#diff-workbench .diff-suspect');
    check('两条疑似候选都标记未确认机器候选', (await suspectCards.count()) === 2 && (await suspectCards.first().innerText()).includes('未确认') && (await suspectCards.nth(1).innerText()).includes('未确认') && !(await suspectCards.first().innerText()).includes('invalid'));
    await page.locator('#diff-workbench .diff-suspect').evaluateAll((els) => { for (const el of els) el.open = true; });
    const suspectAll = await page.locator('#diff-workbench .diff-suspects').innerText();
    check('候选展示层次链接与代码位置两类关系及触发字段', suspectAll.includes('MOCK-HLR-001 --refines--> MOCK-LLR-001') && suspectAll.includes('src/control.c') && suspectAll.includes('mock_enable_output') && suspectAll.includes('实质变更字段：正文 text'), suspectAll.replace(/\s+/g, ' ').slice(0, 320));
    check('候选区没有写回/批准/拒绝动作按钮', (await page.locator('#diff-workbench .diff-suspects button').count()) === 0);
    const apiDiffBefore = (await getJson(baseUrl(`api/projects/${pid}`))).body;
    await page.locator('#diff-to').selectOption(eid);
    await page.locator('#btn-compare-diff').click();
    await page.waitForFunction(() => { const el = document.querySelector('#diff-workbench [data-diff-result]'); return !!el && el.textContent.includes('两版本之间未发现'); }, null, { timeout: 10000 });
    const sameText = await page.locator('#diff-workbench').innerText();
    check('同版本对比显示零差异（总变化 0 / 无疑似候选）', /总变化 0 条/.test(sameText) && /疑似候选 0 条/.test(sameText) && sameText.includes('两版本之间未发现需求、链接或代码锚点的字段变化'));
    const apiDiffAfter = (await getJson(baseUrl(`api/projects/${pid}`))).body;
    check('查看差异不改 active 指针、生效版本与快照状态', apiDiffAfter.active.evidenceRevisionId === eid && apiDiffAfter.evidenceRevisions.filter((e) => e.isActive).length === 1 && apiDiffBefore.active.activatedAt === apiDiffAfter.active.activatedAt && apiDiffAfter.audit.length === apiDiffBefore.audit.length);

    // ── 6b-R4. 覆盖与缺口多口径只读工作台（真实 HTTP 过滤/分页；无单一质量分） ─
    log('\n[6b-R4] 覆盖与缺口多口径只读工作台');
    const covWorkbench = page.locator('#coverage-workbench');
    await page.waitForSelector('#coverage-workbench [data-coverage-stat="annotated"]', { timeout: 10000 });
    const covText = await covWorkbench.innerText();
    const covStat = async (kind) => {
      const loc = page.locator(`#coverage-workbench [data-coverage-stat="${kind}"]`);
      return { label: await loc.locator('dt').innerText(), value: await loc.locator('.cov-stat-value').innerText(), sub: await loc.locator('.cov-stat-sub').innerText() };
    };
    const csAnnotated = await covStat('annotated');
    const csGaps = await covStat('gaps');
    const csOrphans = await covStat('orphans');
    const csAnchors = await covStat('anchors');
    const csTrace = await covStat('trace-gaps');
    const csTest = await covStat('test-evidence');
    check('R4 覆盖工作台出现且固定免责声明：标注覆盖≠验证通过；只读分析，不是适航批准', (await covWorkbench.count()) === 1 && (await page.locator('[data-coverage-disclaimer]').innerText()).includes('标注覆盖≠验证通过；只读分析，不是适航批准') && covText.includes('不提供单一质量分或合规率') && covText.includes('只读'), (await page.locator('[data-coverage-disclaimer]').innerText()).slice(0, 160));
    check('R4 口径 A 标注覆盖独立显示 3/4 · 75.0%，副文案声明不代表验证通过', csAnnotated.value === '3/4 · 75.0%' && csAnnotated.label.includes('代码标注覆盖') && csAnnotated.sub.includes('不代表验证通过') && csAnnotated.sub.includes('@satisfies'), JSON.stringify(csAnnotated));
    check('R4 口径 B 声明缺口独立显示 1（不得与覆盖相加/相混）', csGaps.value === '1' && csGaps.label.includes('声明缺口') && csGaps.sub.includes('无有效代码锚点'), JSON.stringify(csGaps));
    check('R4 口径 C 孤立引用独立显示 1 且标注非需求行、不计入覆盖', csOrphans.value === '1' && csOrphans.sub.includes('非需求行') && csOrphans.sub.includes('不计入覆盖'), JSON.stringify(csOrphans));
    check('R4 有效锚点 / 全部标注分开口径显示 4/5', csAnchors.value === '4/5' && csAnchors.label.includes('有效锚点') && csAnchors.sub.includes('含孤立'), JSON.stringify(csAnchors));
    check('R4 口径 D 层间缺口独立显示 1 且不改变 LLR 覆盖', csTrace.value === '1' && csTrace.sub.includes('不改变 LLR 覆盖') && csTrace.sub.includes('hierarchy.traceGaps'), JSON.stringify(csTrace));
    check('R4 口径 E 测试证据显示未采集/不适用，不伪装 0%/100% 通过率', csTest.value === '未采集/不适用' && csTest.sub.includes('不显示通过率') && !/通过率\s*[:：]?\s*(0|100)%/.test(covText), JSON.stringify(csTest));
    check('R4 摘要显示 9 条已定义需求（TOP 2 · HLR 3 · LLR 4）且无单一质量分卡片', covText.includes('已定义需求 9 条') && covText.includes('TOP 2') && covText.includes('HLR 3') && covText.includes('LLR 4') && !/质量分\s*[:：]\s*\d/.test(covText) && !covText.includes('合规率：'));
    const covActions = await covWorkbench.locator('button').evaluateAll((els) => els.map((e) => e.getAttribute('data-action')));
    check('R4 工作台只有只读导航控件（视图/搜索/分页/清空），无激活/保存/处置按钮', covActions.every((a) => ['coverage-view', 'coverage-search', 'coverage-clear', 'coverage-prev', 'coverage-next', 'coverage-retry'].includes(a)), covActions.join(','));
    check('R4 五个视图标签与当前 all 选中状态', (await covWorkbench.locator('.cov-tab').allInnerTexts()).join('|') === '全部|已标注|声明缺口|孤立引用|层间缺口' && (await covWorkbench.locator('.cov-tab.is-active').getAttribute('data-view')) === 'all');
    check('R4 两个就绪版本时可选择证据版本，默认绑定当前生效版本', (await page.locator('#coverage-evidence option').count()) === 2 && (await page.locator('#coverage-evidence').inputValue()) === eid && (await covWorkbench.getAttribute('data-coverage-evidence-id')) === eid);
    check('R4 服务端分页第 1 页 5 条（TOP2+HLR3）并显示页码信息', (await covWorkbench.locator('[data-coverage-row]').count()) === 5 && (await covWorkbench.locator('[data-coverage-row]').evaluateAll((els) => els.map((e) => e.getAttribute('data-coverage-row')))).join(',') === 'MOCK-TOP-001,MOCK-TOP-002,MOCK-HLR-001,MOCK-HLR-002,MOCK-HLR-003' && covText.includes('当前条件共 9 条') && covText.includes('第 1–5 条 · 每页 5 条 · 共 9 条') && await covWorkbench.locator('[data-action="coverage-prev"]').isDisabled() && !(await covWorkbench.locator('[data-action="coverage-next"]').isDisabled()), covText.replace(/\s+/g, ' ').slice(0, 280));
    check('R4 非 LLR 行显示非 LLR·不适用且无代码锚点', (await covWorkbench.locator('[data-coverage-row="MOCK-TOP-001"]').innerText()).includes('非 LLR · 不适用') && (await covWorkbench.locator('[data-coverage-row="MOCK-HLR-001"]').innerText()).includes('非 LLR · 不适用'));
    check('R4 all 视图未把孤立引用混入需求表（99 不在 row 中）', (await covWorkbench.locator('[data-coverage-row="MOCK-LLR-099"]').count()) === 0 && (await covWorkbench.locator('[data-coverage-row]').count()) === 5);
    const covShot = path.join(DOCS_DIR, 'preview-console-coverage.png');
    await page.setViewportSize({ width: 1280, height: 1280 });
    await page.waitForTimeout(120);
    await page.evaluate(() => { const el = document.querySelector('#coverage-workbench'); if (el) window.scrollTo(0, Math.max(0, el.getBoundingClientRect().top + window.scrollY - 72)); });
    await page.waitForTimeout(180);
    const covBox = await covWorkbench.boundingBox();
    if (covBox) await page.screenshot({ path: covShot, clip: { x: Math.max(0, covBox.x), y: Math.max(0, covBox.y), width: Math.min(covBox.width, 1280), height: covBox.height } });
    screenshots.push(covShot);
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.waitForTimeout(150);
    // 翻页（服务端 offset/limit）
    await covWorkbench.locator('[data-action="coverage-next"]').click();
    await page.waitForFunction(() => document.querySelector('#coverage-workbench')?.textContent.includes('第 6–9 条 · 每页 5 条 · 共 9 条'), null, { timeout: 8000 });
    const page2Rows = await covWorkbench.locator('[data-coverage-row]').evaluateAll((els) => els.map((e) => e.getAttribute('data-coverage-row')));
    check('R4 下一页请求 offset=5：第 2 页为 4 条 LLR，上一页可用/下一页禁用', page2Rows.join(',') === 'MOCK-LLR-001,MOCK-LLR-002,MOCK-LLR-003,MOCK-LLR-004' && !(await covWorkbench.locator('[data-action="coverage-prev"]').isDisabled()) && await covWorkbench.locator('[data-action="coverage-next"]').isDisabled() && allRequests.some((u) => u.includes(`/evidence-revisions/${eid}/coverage?`) && u.includes('offset=5') && u.includes('limit=5')), page2Rows.join(','));
    const covRow3 = await covWorkbench.locator('[data-coverage-row="MOCK-LLR-001"]');
    check('R4 已标注 LLR 行显示已标注/锚点数量并支持下钻锚点文件符号', (await covRow3.innerText()).includes('已标注') && (await covRow3.locator('details.cov-anchor summary').innerText()).includes('2') && (await covRow3.locator('details.cov-anchor').evaluate((el) => { el.open = true; return el.innerText; })).includes('src/mock.c') && (await covRow3.locator('details.cov-anchor').innerText()).includes('mock_fn_1'));
    const covRow4 = await covWorkbench.locator('[data-coverage-row="MOCK-LLR-004"]');
    check('R4 声明缺口 LLR 行显示声明缺口徽标、no-code-anchor、无锚点', (await covRow4.innerText()).includes('声明缺口') && (await covRow4.innerText()).includes('no-code-anchor') && (await covRow4.locator('details.cov-anchor').count()) === 0);
    // 已标注 tab
    await covWorkbench.locator('.cov-tab[data-view="annotated"]').click();
    await page.waitForFunction(() => document.querySelector('#coverage-workbench .cov-tab.is-active')?.getAttribute('data-view') === 'annotated' && document.querySelectorAll('#coverage-workbench [data-coverage-row]').length === 3, null, { timeout: 8000 });
    check('R4 已标注视图只返回 3 条已标注 LLR，分页重置 offset=0', (await covWorkbench.locator('[data-coverage-row]').evaluateAll((els) => els.map((e) => e.getAttribute('data-coverage-row')))).join(',') === 'MOCK-LLR-001,MOCK-LLR-002,MOCK-LLR-003' && covText.includes('') && allRequests.some((u) => u.includes(`/evidence-revisions/${eid}/coverage?`) && u.includes('view=annotated') && u.includes('offset=0')));
    // 声明缺口 tab
    await covWorkbench.locator('.cov-tab[data-view="gaps"]').click();
    await page.waitForFunction(() => document.querySelector('#coverage-workbench .cov-tab.is-active')?.getAttribute('data-view') === 'gaps' && document.querySelectorAll('#coverage-workbench [data-coverage-row]').length === 1, null, { timeout: 8000 });
    check('R4 声明缺口视图只返回 MOCK-LLR-004 一条，不包含 HLR/TOP 或孤立引用', (await covWorkbench.locator('[data-coverage-row]').evaluateAll((els) => els.map((e) => e.getAttribute('data-coverage-row')))).join(',') === 'MOCK-LLR-004' && (await covWorkbench.locator('[data-coverage-panel="rows"]').innerText()).includes('当前条件共 1 条'));
    // 层级筛选（服务端 level）
    await covWorkbench.locator('.cov-tab[data-view="all"]').click();
    await page.waitForFunction(() => document.querySelectorAll('#coverage-workbench [data-coverage-row]').length === 5, null, { timeout: 8000 });
    await covWorkbench.locator('#coverage-level').selectOption('HLR');
    await page.waitForFunction(() => document.querySelectorAll('#coverage-workbench [data-coverage-row]').length === 3 && document.querySelector('#coverage-workbench [data-coverage-row]')?.getAttribute('data-coverage-row') === 'MOCK-HLR-001', null, { timeout: 8000 });
    check('R4 层级筛选 HLR 返回 3 条高级需求并重置分页', (await covWorkbench.locator('[data-coverage-row]').evaluateAll((els) => els.map((e) => e.getAttribute('data-coverage-row')))).join(',') === 'MOCK-HLR-001,MOCK-HLR-002,MOCK-HLR-003' && allRequests.some((u) => u.includes(`/evidence-revisions/${eid}/coverage?`) && u.includes('level=HLR')));
    await covWorkbench.locator('#coverage-level').selectOption('LLR');
    await page.waitForFunction(() => document.querySelectorAll('#coverage-workbench [data-coverage-row]').length === 4 && document.querySelector('#coverage-workbench [data-coverage-row]')?.getAttribute('data-coverage-row') === 'MOCK-LLR-001', null, { timeout: 8000 });
    check('R4 层级筛选 LLR 返回 4 条低级需求，摘要覆盖口径不随筛选改变', (await covWorkbench.locator('[data-coverage-row]').count()) === 4 && (await covStat('annotated')).value === '3/4 · 75.0%' && (await covStat('gaps')).value === '1');
    // 搜索 + 清空（服务端 q，含中文查询与提交）
    await covWorkbench.locator('[data-action="coverage-clear"]').click();
    await page.waitForFunction(() => document.querySelector('#coverage-workbench .cov-tab.is-active')?.getAttribute('data-view') === 'all' && document.querySelectorAll('#coverage-workbench [data-coverage-row]').length === 5 && document.querySelector('#coverage-level')?.value === '', null, { timeout: 8000 });
    check('R4 清空条件恢复全部视图与第一页', (await page.locator('#coverage-level').inputValue()) === '' && (await page.locator('#coverage-q').inputValue()) === '');
    await page.locator('#coverage-q').fill('高度解算');
    await covWorkbench.locator('[data-action="coverage-search"]').click();
    await page.waitForFunction(() => document.querySelectorAll('#coverage-workbench [data-coverage-row]').length === 1 && document.querySelector('#coverage-workbench [data-coverage-row]')?.getAttribute('data-coverage-row') === 'MOCK-LLR-002', null, { timeout: 8000 });
    check('R4 搜索中文标题「高度解算」服务端返回 1 条 MOCK-LLR-002', (await covWorkbench.locator('[data-coverage-row]').innerText()).includes('高度解算') && allRequests.some((u) => u.includes(`/evidence-revisions/${eid}/coverage?`) && u.includes('q=') && u.includes(encodeURIComponent('高度解算'))));
    await page.locator('#coverage-q').fill('  MOCK-LLR-004  ');
    await page.locator('#coverage-q').press('Enter');
    await page.waitForFunction(() => document.querySelectorAll('#coverage-workbench [data-coverage-row]').length === 1 && document.querySelector('#coverage-workbench [data-coverage-row]')?.getAttribute('data-coverage-row') === 'MOCK-LLR-004', null, { timeout: 8000 });
    check('R4 搜索大小写不敏感且去除首尾空白，回车触发服务端过滤', (await covWorkbench.locator('[data-coverage-row]').innerText()).includes('声明缺口'));
    await page.locator('#coverage-q').fill('zzz-no-match');
    await covWorkbench.locator('[data-action="coverage-search"]').click();
    await page.waitForFunction(() => (document.querySelector('#coverage-workbench [data-coverage-panel="rows"]')?.textContent || '').includes('没有匹配当前搜索与筛选条件的需求行'), null, { timeout: 8000 });
    check('R4 搜索无结果给出明确空状态且摘要仍保留全量计数', (await covWorkbench.locator('[data-coverage-row]').count()) === 0 && (await covStat('annotated')).value === '3/4 · 75.0%');
    await covWorkbench.locator('[data-action="coverage-clear"]').click();
    await page.waitForFunction(() => document.querySelectorAll('#coverage-workbench [data-coverage-row]').length === 5, null, { timeout: 8000 });
    // 孤立引用独立视图
    await covWorkbench.locator('.cov-tab[data-view="orphan-references"]').click();
    await page.waitForSelector('#coverage-workbench [data-coverage-panel="orphans"] [data-coverage-orphan="MOCK-LLR-099"]', { timeout: 8000 });
    const orphanPanelText = await covWorkbench.locator('[data-coverage-panel="orphans"]').innerText();
    check('R4 孤立引用独立面板列出来源文件/符号/行与原始证据，不产生需求行', (await covWorkbench.locator('[data-coverage-row]').count()) === 0 && (await covWorkbench.locator('[data-coverage-pager]').count()) === 0 && orphanPanelText.includes('MOCK-LLR-099') && orphanPanelText.includes('src/mock_orphan.c:42') && orphanPanelText.includes('mock_orphan_symbol') && orphanPanelText.includes('@satisfies MOCK-LLR-099') && orphanPanelText.includes('不是需求行') && orphanPanelText.includes('不计入覆盖、缺口或总需求数'), orphanPanelText.replace(/\s+/g, ' ').slice(0, 300));
    check('R4 孤立引用视图摘要仍显示独立的孤立引用 1 与 LLR 标注覆盖 3/4', (await covStat('orphans')).value === '1' && (await covStat('annotated')).value === '3/4 · 75.0%' && (await covStat('gaps')).value === '1');
    await page.locator('#coverage-q').fill('mock_orphan_symbol');
    await covWorkbench.locator('[data-action="coverage-search"]').click();
    await page.waitForFunction(() => (document.querySelector('#coverage-workbench [data-coverage-panel="orphans"]')?.textContent || '').includes('src/mock_orphan.c:42'), null, { timeout: 8000 });
    await page.locator('#coverage-q').fill('SSY-LLR-001');
    await covWorkbench.locator('[data-action="coverage-search"]').click();
    await page.waitForFunction(() => (document.querySelector('#coverage-workbench [data-coverage-panel="orphans"]')?.textContent || '').includes('没有匹配当前搜索的孤立引用'), null, { timeout: 8000 });
    check('R4 孤立引用视图可被搜索筛选，且无匹配空状态不隐藏摘要计数', (await covWorkbench.locator('[data-coverage-orphan]').count()) === 0 && (await covStat('orphans')).value === '1');
    await covWorkbench.locator('[data-action="coverage-clear"]').click();
    await page.waitForFunction(() => document.querySelectorAll('#coverage-workbench [data-coverage-row]').length === 5, null, { timeout: 8000 });
    // 层间缺口独立视图
    await covWorkbench.locator('.cov-tab[data-view="traceability-gaps"]').click();
    await page.waitForSelector('#coverage-workbench [data-coverage-panel="traceability-gaps"] [data-coverage-tracegap="MOCK-HLR-003"]', { timeout: 8000 });
    const tracePanelText = await covWorkbench.locator('[data-coverage-panel="traceability-gaps"]').innerText();
    check('R4 层间缺口独立面板显示 MOCK-HLR-003 kind/reason/message，不混入需求表', (await covWorkbench.locator('[data-coverage-row]').count()) === 0 && tracePanelText.includes('MOCK-HLR-003') && tracePanelText.includes('missing-downstream') && tracePanelText.includes('no-downstream-trace-link') && tracePanelText.includes('缺少下游追溯链接') && tracePanelText.includes('不改变 LLR coveragePct'), tracePanelText.replace(/\s+/g, ' ').slice(0, 320));
    check('R4 层间缺口视图下 LLR 标注覆盖/声明缺口/有效锚点保持 3/4·75.0% /1 /4/5', (await covStat('annotated')).value === '3/4 · 75.0%' && (await covStat('gaps')).value === '1' && (await covStat('anchors')).value === '4/5');
    await covWorkbench.locator('.cov-tab[data-view="all"]').click();
    await page.waitForFunction(() => document.querySelectorAll('#coverage-workbench [data-coverage-row]').length === 5, null, { timeout: 8000 });
    // 证据版本选择器：切换后向对应 revision 发起只读请求
    await page.locator('#coverage-evidence').selectOption(eidB);
    await page.waitForFunction((id) => document.querySelector('#coverage-workbench')?.getAttribute('data-coverage-evidence-id') === id && !document.querySelector('#coverage-workbench [data-coverage-loading]'), eidB, { timeout: 8000 });
    check('R4 切换证据版本后从新版本 coverage 端点读取，分页/筛选重置', (await covWorkbench.getAttribute('data-coverage-evidence-id')) === eidB && (await covWorkbench.locator('[data-coverage-row]').count()) === 5 && allRequests.some((u) => u.includes(`/evidence-revisions/${eidB}/coverage?`) && u.includes('view=all') && u.includes('limit=5') && u.includes('offset=0')));
    await page.locator('#coverage-evidence').selectOption(eid);
    await page.waitForFunction((id) => document.querySelector('#coverage-workbench')?.getAttribute('data-coverage-evidence-id') === id && !document.querySelector('#coverage-workbench [data-coverage-loading]'), eid, { timeout: 8000 });
    // 读取失败 → 错误横幅 + 重试（其他工作台仍可用）
    let failCoverageOnce = true;
    const coveragePattern = `**/api/projects/${pid}/evidence-revisions/*/coverage?**`;
    await page.route(coveragePattern, async (route) => {
      if (failCoverageOnce) {
        failCoverageOnce = false;
        await route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ error: { code: 'SERVICE_UNAVAILABLE', message: '覆盖读取暂时不可用，请重试。' } }) });
      } else {
        await route.continue();
      }
    });
    await covWorkbench.locator('.cov-tab[data-view="annotated"]').click();
    await page.waitForSelector('#coverage-workbench [data-coverage-error]', { timeout: 8000 });
    const covErrText = await covWorkbench.locator('[data-coverage-error]').innerText();
    check('R4 覆盖接口失败时显示可读错误（code/HTTP/消息）与重试按钮，不显示陈旧数据', covErrText.includes('覆盖与缺口读取失败') && covErrText.includes('SERVICE_UNAVAILABLE') && covErrText.includes('HTTP 503') && covErrText.includes('覆盖读取暂时不可用') && (await covWorkbench.locator('[data-coverage-error] [data-action="coverage-retry"]').count()) === 1 && (await covWorkbench.locator('[data-coverage-row]').count()) === 0 && (await page.locator('#diff-workbench').count()) === 1, covErrText.replace(/\s+/g, ' ').slice(0, 240));
    await covWorkbench.locator('[data-coverage-error] [data-action="coverage-retry"]').click();
    await page.waitForFunction(() => document.querySelectorAll('#coverage-workbench [data-coverage-row]').length === 3 && !document.querySelector('#coverage-workbench [data-coverage-error]'), null, { timeout: 8000 });
    check('R4 点击重试后重新请求并恢复已标注视图（3 条）', (await covWorkbench.locator('[data-coverage-row]').count()) === 3 && (await covWorkbench.locator('.cov-tab.is-active').getAttribute('data-view')) === 'annotated');
    await page.unroute(coveragePattern);
    // XSS：模型标题按不可信数据处理，只以文本呈现，不生成节点、不执行
    const covXssPayload = '<img src=x onerror="window.__coverageXss=1"><script>window.__coverageXss=2</script>';
    const covXssPattern = `**/api/projects/${pid}/evidence-revisions/${eid}/coverage?**`;
    await page.route(covXssPattern, async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      if (json.rows && json.rows.length) { json.rows[0].title = covXssPayload; json.rows[0].text = covXssPayload; }
      await route.fulfill({ status: 200, contentType: 'application/json; charset=utf-8', body: JSON.stringify(json) });
    });
    await covWorkbench.locator('.cov-tab[data-view="all"]').click();
    await page.waitForFunction((payload) => document.querySelector('#coverage-workbench [data-coverage-row="MOCK-TOP-001"] .cov-title-cell strong')?.textContent === payload, covXssPayload, { timeout: 8000 });
    const covXssState = await page.evaluate(() => ({ executed: window.__coverageXss || 0, imgs: document.querySelectorAll('#coverage-workbench img').length, scripts: document.querySelectorAll('#coverage-workbench script').length, title: document.querySelector('#coverage-workbench [data-coverage-row="MOCK-TOP-001"] .cov-title-cell strong')?.textContent || '' }));
    check('R4 恶意需求标题原样以纯文本显示（无 img/script 节点、无脚本执行）', covXssState.executed === 0 && covXssState.imgs === 0 && covXssState.scripts === 0 && covXssState.title === covXssPayload, JSON.stringify(covXssState));
    await page.unroute(covXssPattern);
    await covWorkbench.locator('[data-action="coverage-clear"]').click();
    await page.waitForFunction(() => document.querySelector('#coverage-workbench [data-coverage-row="MOCK-TOP-001"] .cov-title-cell strong')?.textContent === '模拟顶层需求 01：系统任务与边界', null, { timeout: 8000 });
    // 查看覆盖工作台不改 active、审计或证据状态
    const covBefore = (await getJson(baseUrl(`api/projects/${pid}`))).body;
    await covWorkbench.locator('.cov-tab[data-view="gaps"]').click();
    await page.waitForFunction(() => document.querySelectorAll('#coverage-workbench [data-coverage-row]').length === 1, null, { timeout: 8000 });
    const covAfter = (await getJson(baseUrl(`api/projects/${pid}`))).body;
    check('R4 读取覆盖/切换视图/搜索/翻页不改 active、审计或证据状态（后端只读）', covAfter.active.evidenceRevisionId === covBefore.active.evidenceRevisionId && covAfter.active.activatedAt === covBefore.active.activatedAt && covAfter.audit.length === covBefore.audit.length && JSON.stringify(covAfter.evidenceRevisions.map((e) => [e.id, e.status, e.isActive])) === JSON.stringify(covBefore.evidenceRevisions.map((e) => [e.id, e.status, e.isActive])));
    await covWorkbench.locator('.cov-tab[data-view="all"]').click();
    await page.waitForFunction(() => document.querySelectorAll('#coverage-workbench [data-coverage-row]').length === 5, null, { timeout: 8000 });
    const covFetchBad = await page.evaluate(async (url) => { const r = await fetch(url); return { status: r.status, body: await r.json() }; }, `/api/projects/${pid}/evidence-revisions/${eid}/coverage?view=bogus`);
    check('mock：coverage 端点与真实后端一致，非法 view 返回 400 VALIDATION_ERROR', covFetchBad.status === 400 && covFetchBad.body?.error?.code === 'VALIDATION_ERROR');
    const covFetchOk = await page.evaluate(async (url) => { const r = await fetch(url); return { status: r.status, body: await r.json() }; }, `/api/projects/${pid}/evidence-revisions/${eid}/coverage?view=gaps&limit=1`);
    check('mock：coverage 端点返回 schema traceweave.coverage-workbench/v1 与五口径 summary', covFetchOk.status === 200 && covFetchOk.body.schemaVersion === 'traceweave.coverage-workbench/v1' && covFetchOk.body.summary.lowLevel.coveragePct === 75 && covFetchOk.body.rows.length === 1 && covFetchOk.body.summary.testEvidence.status === 'not-collected' && covFetchOk.body.orphanReferences.length === 0);

    // ── 6c. 审阅与交付：两个就绪版本的对比基线选择（排除自身，编码 compareTo） ─
    log('\n[6c] 审阅与交付（可选对比基线版本 → compareTo）');
    const pkgBefore = (await getJson(baseUrl(`api/projects/${pid}`))).body;
    check('两个就绪版本各有「审阅与交付」与下载链接', (await page.locator('#evidence-list [data-delivery-box]:not(.is-disabled)').count()) === 2 && (await page.locator('#evidence-list a[data-review-package]').count()) === 2);
    const selFor = (target) => page.locator(`#evidence-list select[data-review-baseline="${target}"]`);
    const optsForE1 = await selFor(eid).locator('option').evaluateAll((els) => els.map((o) => o.value));
    const optsForE2 = await selFor(eidB).locator('option').evaluateAll((els) => els.map((o) => o.value));
    check('对比基线下拉存在于每个就绪卡并排除自身（首项为不对比）', (await page.locator('#evidence-list select[data-review-baseline]').count()) === 2 && optsForE1.length === 2 && optsForE1[0] === '' && optsForE1.includes(eidB) && !optsForE1.includes(eid) && optsForE2.length === 2 && optsForE2[0] === '' && optsForE2.includes(eid) && !optsForE2.includes(eidB), `${JSON.stringify(optsForE1)} | ${JSON.stringify(optsForE2)}`);
    const deliveryBoxOne = await page.locator(`#evidence-list [data-delivery-box][data-evidence-id="${eid}"]`).innerText();
    check('对比基线下拉标注「可选」并默认不对比', deliveryBoxOne.includes('对比基线版本（可选）') && deliveryBoxOne.includes('未选择对比基线') && deliveryBoxOne.includes('不含 baseline-diff.json'), deliveryBoxOne.replace(/\s+/g, ' ').slice(0, 240));
    const pkgLinkE1 = page.locator(`#evidence-list a[data-review-package][data-evidence-id="${eid}"]`);
    const pkgLinkE2 = page.locator(`#evidence-list a[data-review-package][data-evidence-id="${eidB}"]`);
    check('未选择基线时两个下载 href 均只指向当前版本（无 compareTo）', (await pkgLinkE1.getAttribute('href')) === `/api/projects/${pid}/evidence-revisions/${eid}/review-package` && (await pkgLinkE2.getAttribute('href')) === `/api/projects/${pid}/evidence-revisions/${eidB}/review-package`);
    await selFor(eid).selectOption(eidB);
    await page.waitForFunction((u) => document.querySelector(`#evidence-list a[data-review-package][data-evidence-id="${CSS.escape(u)}"]`)?.getAttribute('href')?.includes('compareTo='), eid, { timeout: 5000 });
    const hrefWithCompare = await pkgLinkE1.getAttribute('href');
    const boxAfterSelect = await page.locator(`#evidence-list [data-delivery-box][data-evidence-id="${eid}"]`).innerText();
    check('为当前版本选择另一 ready 版本后 href 编码 compareTo 且提示更新', hrefWithCompare === `/api/projects/${pid}/evidence-revisions/${eid}/review-package?compareTo=${encodeURIComponent(eidB)}` && boxAfterSelect.includes('已选择对比基线') && boxAfterSelect.includes('baseline-diff.json') && boxAfterSelect.includes('不含源代码正文'), hrefWithCompare);
    check('选择基线只影响当前卡的 href，另一卡仍无 query', (await pkgLinkE2.getAttribute('href')) === `/api/projects/${pid}/evidence-revisions/${eidB}/review-package` && (await selFor(eidB).inputValue()) === '');
    const pkgFetchCompare = await page.evaluate(async (href) => {
      const r = await fetch(href);
      const b = new Uint8Array(await r.arrayBuffer());
      return { status: r.status, ct: r.headers.get('content-type') || '', cd: r.headers.get('content-disposition') || '', magic: Array.from(b.slice(0, 2)) };
    }, hrefWithCompare);
    check('mock：带 compareTo 的审阅质量包仍返回 attachment ZIP', pkgFetchCompare.status === 200 && pkgFetchCompare.ct === 'application/zip' && pkgFetchCompare.cd.startsWith('attachment; filename="') && pkgFetchCompare.magic[0] === 0x50 && pkgFetchCompare.magic[1] === 0x4b, JSON.stringify(pkgFetchCompare));
    await selFor(eidB).selectOption(eid);
    await page.waitForFunction((u) => document.querySelector(`#evidence-list a[data-review-package][data-evidence-id="${CSS.escape(u)}"]`)?.getAttribute('href')?.includes('compareTo='), eidB, { timeout: 5000 });
    check('反向选择也排除自身并编码为旧→新 compareTo', (await pkgLinkE2.getAttribute('href')) === `/api/projects/${pid}/evidence-revisions/${eidB}/review-package?compareTo=${encodeURIComponent(eid)}` && (await selFor(eidB).locator('option').evaluateAll((els) => els.map((o) => o.value))).includes(eid));
    await selFor(eid).selectOption('');
    await selFor(eidB).selectOption('');
    check('选择回「不对比」后 href 恢复为仅当前版本端点', (await pkgLinkE1.getAttribute('href')) === `/api/projects/${pid}/evidence-revisions/${eid}/review-package` && (await pkgLinkE2.getAttribute('href')) === `/api/projects/${pid}/evidence-revisions/${eidB}/review-package`);
    const pkgAfter = (await getJson(baseUrl(`api/projects/${pid}`))).body;
    check('选择对比基线/读取质量包不改 active、审计或证据状态', pkgAfter.active.evidenceRevisionId === pkgBefore.active.evidenceRevisionId && pkgAfter.active.activatedAt === pkgBefore.active.activatedAt && pkgAfter.audit.length === pkgBefore.audit.length && JSON.stringify(pkgAfter.evidenceRevisions.map((e) => [e.id, e.status, e.isActive])) === JSON.stringify(pkgBefore.evidenceRevisions.map((e) => [e.id, e.status, e.isActive])));

    // ── 7. 第二个项目与切换 ─────────────────────────────────────────────
    log('\n[7] 新建第二个项目并切换');
    await page.locator('#btn-new-project').click();
    await page.locator('#new-project-dialog').waitFor({ state: 'visible' });
    await page.locator('#np-name').fill('空地协同验证');
    await page.locator('#np-submit').click();
    await page.locator('#new-project-dialog').waitFor({ state: 'hidden' });
    await page.waitForFunction(() => document.querySelector('#project-title')?.textContent === '空地协同验证', null, { timeout: 8000 });
    await page.waitForFunction(() => document.querySelector('#source-list .record-empty') !== null);
    check('新项目从空状态开始，不串用旧项目数据', (await page.locator('.project-item').count()) === 2 && (await page.locator('#source-list .record').count()) === 0 && (await page.locator('#evidence-list .record').count()) === 0 && (await page.locator('#snapshot-list .record').count()) === 0 && (await page.locator('#active-panel').innerText()).includes('尚未激活') && (await page.locator('#open-studio-cta').count()) === 0);
    const list2 = (await getJson(baseUrl('api/projects'))).body.projects;
    pid2 = list2.find((p) => p.name === '空地协同验证').id;
    check('切换到新项目后 localStorage 更新', (await page.evaluate(() => localStorage.getItem('traceweave.console.selectedProjectId'))) === pid2 && (await page.locator('#project-title').innerText()) === '空地协同验证');
    await page.locator('.project-item', { hasText: 'ADM 飞控核心' }).click();
    await page.locator('#open-studio-cta').waitFor({ state: 'visible', timeout: 10000 });
    check('切回第一个项目恢复其生效状态与入口', (await page.locator('#project-title').innerText()) === 'ADM 飞控核心' && (await page.locator('#open-studio-cta').getAttribute('href')) === `/studio/${pid}/index.html` && (await page.locator('#evidence-list .record').count()) === 2 && (await page.locator('.project-item[aria-current="true"]').innerText()).includes('ADM 飞控核心'));
    check('切换后 localStorage 与 hash 同步', (await page.evaluate(() => localStorage.getItem('traceweave.console.selectedProjectId'))) === pid && (await page.evaluate(() => location.hash)) === `#/projects/${pid}`);
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.locator('#open-studio-cta').waitFor({ state: 'visible', timeout: 10000 });
    check('再次刷新仍为切回后的项目', (await page.locator('#project-title').innerText()) === 'ADM 飞控核心' && (await page.locator('.project-item').count()) === 2);

    // ── 8. 桌面截图与可访问性 ───────────────────────────────────────────
    log('\n[8] 截图与可访问性/响应式检查');
    await page.waitForFunction(() => document.querySelector('#toasts').children.length === 0, null, { timeout: 9000 });
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(250);
    const ovReady = await noOverflow(page);
    check('1280 就绪页无横向溢出', ovReady.sw <= ovReady.iw + 1, JSON.stringify(ovReady));
    const readyShot = path.join(DOCS_DIR, 'preview-console-project-ready.png');
    await page.screenshot({ path: readyShot, fullPage: false });
    screenshots.push(readyShot);
    await page.screenshot({ path: path.join(ARTIFACTS_DIR, 'desktop-project-ready-full.png'), fullPage: true });

    const unlabeled = await page.evaluate(() => Array.from(document.querySelectorAll('input:not([type="hidden"]), select, textarea')).filter((el) => {
      const r = el.getBoundingClientRect();
      const visible = r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden' && !el.closest('[hidden]');
      if (!visible) return false;
      return !(el.labels && el.labels.length) && !el.getAttribute('aria-label') && !el.getAttribute('aria-labelledby');
    }).map((el) => el.id || el.name || el.tagName));
    check('所有可见表单控件都有标签关联', unlabeled.length === 0, unlabeled.join(','));
    const unnamedButtons = await page.evaluate(() => Array.from(document.querySelectorAll('button, a.btn')).filter((el) => {
      const r = el.getBoundingClientRect();
      if (!(r.width > 0 && r.height > 0) || el.closest('[hidden]')) return false;
      return !(el.getAttribute('aria-label') || el.textContent.trim() || el.title);
    }).length);
    check('所有可见按钮有可读名称', unnamedButtons === 0, `unnamed=${unnamedButtons}`);

    // ── 9. 390 移动端 ────────────────────────────────────────────────────
    log('\n[9] 390 移动端');
    await page.setViewportSize({ width: 390, height: 844 });
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(300);
    const ov390 = await noOverflow(page);
    check('390 就绪页无横向溢出', ov390.sw <= ov390.iw + 1, JSON.stringify(ov390));
    const offenders = await overflowOffenders(page);
    check('390 无元素超出视口右边界', offenders.length === 0, offenders.join(' | '));
    const btnHeights = await page.evaluate(() => Array.from(document.querySelectorAll('.btn, button')).filter((el) => {
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && !el.closest('[hidden]') && !el.closest('dialog:not([open])');
    }).map((el) => ({ text: (el.textContent || el.getAttribute('aria-label') || '').trim().slice(0, 14), h: Math.round(el.getBoundingClientRect().height) })));
    const tooSmall = btnHeights.filter((b) => b.h < 32);
    check('390 所有可见按钮高度 ≥ 32px', tooSmall.length === 0, JSON.stringify(tooSmall));
    const ctaH = Math.round((await page.locator('#open-studio-cta').boundingBox()).height);
    check('390 主 CTA 高度 ≥ 40px 且可点', ctaH >= 40, `cta height=${ctaH}`);
    const layoutMode = await page.evaluate(() => ({ layout: getComputedStyle(document.querySelector('.layout')).display, cols: getComputedStyle(document.querySelector('.layout')).gridTemplateColumns, sidebarW: Math.round(document.querySelector('.sidebar').getBoundingClientRect().width), mainW: Math.round(document.querySelector('#main').getBoundingClientRect().width) }));
    check('390 窄屏堆叠为单栏（侧栏与主区各占视口宽）', layoutMode.layout === 'block' && layoutMode.sidebarW <= 390 && layoutMode.mainW <= 390, JSON.stringify(layoutMode));
    await page.screenshot({ path: path.join(ARTIFACTS_DIR, 'mobile-project-ready.png'), fullPage: true });

    // 390 下滚动到步骤 1/2/3 截图并检查
    for (const [i, sel] of ['#step-source', '#step-requirements', '#step-evidence'].entries()) {
      await page.locator(sel).scrollIntoViewIfNeeded();
      await page.waitForTimeout(120);
      const o = await noOverflow(page);
      check(`390 滚动到步骤 ${i + 1} 仍无横向溢出`, o.sw <= o.iw + 1, JSON.stringify(o));
    }
    await page.evaluate(() => window.scrollTo(0, 0));

    // reduced motion
    await page.emulateMedia({ reducedMotion: 'reduce' });
    const dur = await page.evaluate(() => getComputedStyle(document.querySelector('.btn')).transitionDuration);
    check('prefers-reduced-motion 下动画/过渡近乎关闭', parseFloat(dur) < 0.01, dur);
    await page.emulateMedia({ reducedMotion: 'no-preference' });

    // 1280 双栏布局确认
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.waitForTimeout(150);
    const desktopLayout = await page.evaluate(() => ({ display: getComputedStyle(document.querySelector('.layout')).display, sidebarW: Math.round(document.querySelector('.sidebar').getBoundingClientRect().width), mainW: Math.round(document.querySelector('#main').getBoundingClientRect().width) }));
    check('1280 桌面为两栏（左项目列表约 284px + 右工作区）', desktopLayout.display === 'grid' && desktopLayout.sidebarW >= 270 && desktopLayout.sidebarW <= 300 && desktopLayout.mainW > 800, JSON.stringify(desktopLayout));

    // 快捷键/键盘可操作：Tab 焦点可见 & 标签页方向键
    await page.locator('#tab-upload').focus();
    await page.keyboard.press('ArrowRight');
    check('标签页支持方向键切换', (await page.locator('#tab-path').getAttribute('aria-selected')) === 'true' && (await page.evaluate(() => document.activeElement.id)) === 'tab-path');
    await page.keyboard.press('ArrowLeft');
    check('方向键切回上传标签', (await page.locator('#tab-upload').getAttribute('aria-selected')) === 'true');

    // ── 10. 审阅与交付负向：非 ready 证据只显示禁用按钮（无 href） ──────────
    log('\n[10] 审阅与交付负向（failed 证据不可下载）');
    const failSnapRes = await fetch(baseUrl(`api/projects/${pid}/requirement-snapshots`), {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        label: 'FAIL_BUILD 审阅负向', baseline: 'FAIL-BL',
        files: {
          top: { filename: 'top-requirements.csv', content: goodTop },
          high: { filename: 'high-requirements.csv', content: goodHigh },
          low: { filename: 'low-requirements.csv', content: goodLow },
          links: { filename: 'trace-links.csv', content: goodLinks },
        },
      }),
    });
    const failSnap = failSnapRes.status === 201 ? (await failSnapRes.json()).requirementSnapshot : null;
    const failBuildRes = await fetch(baseUrl(`api/projects/${pid}/evidence-builds`), {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ requirementSnapshotId: failSnap.id }),
    });
    const failBuild = failBuildRes.status === 202 ? await failBuildRes.json() : null;
    let failJob = null;
    for (let i = 0; i < 120; i++) {
      failJob = (await getJson(baseUrl(`api/jobs/${failBuild.job.id}`))).body;
      if (failJob.status === 'succeeded' || failJob.status === 'failed') break;
      await new Promise((resolve) => setTimeout(resolve, 60));
    }
    check('mock：第三证据构建按 FAIL_BUILD 约定失败（failed）', !!failSnap && failJob && failJob.status === 'failed');
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => document.querySelectorAll('#evidence-list .record').length === 3, null, { timeout: 10000 });
    const failedCard = page.locator('#evidence-list .record').filter({ hasText: '构建失败' }).first();
    const disabledPkgBtn = failedCard.locator('[data-review-package-disabled]');
    const failedBoxText = await failedCard.locator('[data-delivery-box]').innerText();
    check('failed 证据卡仅显示禁用的「下载审阅质量包 ZIP」按钮（无 href）', (await disabledPkgBtn.count()) === 1 && await disabledPkgBtn.isDisabled() && (await disabledPkgBtn.innerText()).includes('下载审阅质量包 ZIP') && (await failedCard.locator('a[data-review-package]').count()) === 0 && (await failedCard.locator('select[data-review-baseline]').count()) === 0, failedBoxText.replace(/\s+/g, ' ').slice(0, 200));
    check('非就绪证据卡说明仅 ready 可生成审阅质量包', failedBoxText.includes('仅就绪版本可用') && failedBoxText.includes('仅就绪（ready）') && failedBoxText.includes('当前证据版本状态为「构建失败」'), failedBoxText.replace(/\s+/g, ' ').slice(0, 220));
    check('两个就绪版本仍可下载，失败版本不产生可用链接', (await page.locator('#evidence-list a[data-review-package]').count()) === 2 && (await page.locator('#evidence-list [data-review-package-disabled]').count()) === 1 && (await page.locator('#evidence-list .delivery-download').count()) === 2);
  } catch (err) {
    failures.push('UNCAUGHT: ' + (err && err.message ? err.message : String(err)));
    log('\nUNCAUGHT ERROR: ' + (err && err.stack ? err.stack : err));
    try { await page.screenshot({ path: path.join(ARTIFACTS_DIR, 'failure.png'), fullPage: true }); } catch (e) { /* ignore */ }
  } finally {
    // 等待任何迟到的 console 事件落定
    await page.waitForTimeout(300);
    check('浏览器 console 无非预期错误（0）', unexpectedConsole.length === 0, unexpectedConsole.join(' || ').slice(0, 500));
    check('浏览器无未捕获 pageerror（0）', pageErrors.length === 0, pageErrors.join(' || ').slice(0, 500));
    check('无任何外部网络请求（0）', externalRequests.length === 0, externalRequests.slice(0, 5).join(', '));
    const passed = checks.filter((c) => c.ok).length;
    const failed = checks.length - passed;
    const report = {
      startedAt,
      finishedAt: new Date().toISOString(),
      baseUrl: mock.url,
      viewport: { desktop: '1280x900', mobile: '390x844' },
      summary: { total: checks.length, passed, failed: failed + failures.filter((f) => f.startsWith('UNCAUGHT')).length, result: failures.length === 0 ? 'PASS' : 'FAIL' },
      checks,
      console: { unexpectedErrors: unexpectedConsole, expectedHttpFailureLogs: expectedHttpConsole },
      pageErrors,
      externalRequests,
      requestCount: allRequests.length,
      observedErrors,
      jobProgress: { sourceUpload: seenUpload, sourcePath: seenPath, evidenceBuild: seenEvidence },
      screenshots,
    };
    fs.writeFileSync(path.join(ARTIFACTS_DIR, 'ui-check-report.json'), JSON.stringify(report, null, 2) + '\n');
    log(`\nUI_CHECK_RESULT ${report.summary.result} passed=${passed} failed=${report.summary.failed} total=${checks.length}`);
    log(`report: ${path.join(ARTIFACTS_DIR, 'ui-check-report.json')}`);
    await context.close().catch(() => {});
    await browser.close().catch(() => {});
    mock.child.kill('SIGTERM');
  }
  if (failures.length) process.exitCode = 1;
}

main().catch((err) => {
  console.error('FATAL', err);
  process.exitCode = 1;
});
