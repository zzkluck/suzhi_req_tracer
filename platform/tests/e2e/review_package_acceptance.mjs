#!/usr/bin/env node
/**
 * Real-browser acceptance for R6 "审阅与交付" (review package download).
 *
 * Unlike platform/console/tests/ui_check.mjs (mock server), this drives a real
 * traceweave_platform service seeded by real_acceptance.py full, in Chromium
 * via Playwright: selects the real ADM project, checks the actual review
 * delivery DOM (two ready evidence versions + baseline selectors), reads the
 * real hrefs before/after selecting compareTo, fetches those exact URLs with
 * the browser context and verifies the returned ZIP with stdlib Python, then
 * checks there were no console errors/page errors/external requests.
 *
 * Usage:
 *   node platform/tests/e2e/review_package_acceptance.mjs \
 *     --base-url http://127.0.0.1:4329 \
 *     --state /tmp/tw-run/state.json \
 *     [--artifacts-dir platform/tests/e2e/artifacts]
 *
 * Requires a running seeded real server, built studio/dist + npm ci in studio
 * (playwright-core), cached Playwright Chromium (or CHROMIUM_PATH), python3.
 */
import crypto from 'node:crypto';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '../../..');
const require = createRequire(import.meta.url);

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    if (!argv[i].startsWith('--')) continue;
    out[argv[i].slice(2)] = argv[i + 1];
    i++;
  }
  return out;
}
function loadPlaywright() {
  for (const p of [process.env.PLAYWRIGHT_CORE, path.join(REPO_ROOT, 'studio/node_modules/playwright-core')].filter(Boolean)) {
    if (fs.existsSync(p)) return require(p);
  }
  throw new Error('playwright-core not found; set PLAYWRIGHT_CORE');
}
function findChromium() {
  if (process.env.CHROMIUM_PATH && fs.existsSync(process.env.CHROMIUM_PATH)) return process.env.CHROMIUM_PATH;
  const cache = process.env.PLAYWRIGHT_BROWSERS_PATH || path.join(os.homedir(), 'Library/Caches/ms-playwright');
  if (!fs.existsSync(cache)) return undefined;
  for (const d of fs.readdirSync(cache).filter((x) => x.startsWith('chromium_headless_shell')).sort()) {
    for (const arch of ['chrome-headless-shell-mac-arm64', 'chrome-headless-shell-mac-x64', 'chrome-headless-shell-linux64', 'chrome-headless-shell-win64']) {
      const candidate = path.join(cache, d, arch, arch.includes('win') ? 'chrome-headless-shell.exe' : 'chrome-headless-shell');
      if (fs.existsSync(candidate)) return candidate;
    }
  }
  for (const d of fs.readdirSync(cache).filter((x) => x.startsWith('chromium-')).sort()) {
    for (const rel of [['chrome-mac-arm64', 'Google Chrome for Testing.app', 'Contents', 'MacOS', 'Google Chrome for Testing'], ['chrome-mac', 'Chromium.app', 'Contents', 'MacOS', 'Chromium'], ['chrome-linux', 'chrome'], ['chrome-linux64', 'chrome'], ['chrome-win', 'chrome.exe']]) {
      const candidate = path.join(cache, d, ...rel);
      if (fs.existsSync(candidate)) return candidate;
    }
  }
  return undefined;
}
const sha256 = (buf) => crypto.createHash('sha256').update(buf).digest('hex');

// Independent stdlib inspection of the bytes actually returned to the browser
// context. No product imports or built-in package verifier are used here.
const PY_INSPECT = [
  'import json,re,sys,zipfile',
  'p=sys.argv[1]',
  'with zipfile.ZipFile(p) as z:',
  '    bad=z.testzip(); names=z.namelist(); m=json.loads(z.read("manifest.json")); html=z.read("summary.html").decode("utf-8")',
  '    def nonempty(n):',
  '        c=0',
  '        if isinstance(n,dict):',
  '            for k,v in n.items():',
  '                if k=="codeContents":',
  '                    c+= 1 if v!={} else 0',
  '                else: c+=nonempty(v)',
  '        elif isinstance(n,list):',
  '            for i in n: c+=nonempty(i)',
  '        return c',
  '    models={}',
  '    for name in ("trace-model.json","trace-model.extended.json","hierarchy-overlay.json"):',
  '        d=json.loads(z.read(name)); models[name]={"hasCodeContents":"codeContents" in d,"isEmpty":d.get("codeContents")=={},"nonempty":nonempty(d)}',
  '    diff=None',
  '    if "baseline-diff.json" in names:',
  '        d=json.loads(z.read("baseline-diff.json")); ch=d.get("requirements",{}).get("changed",[]); t=ch[0].get("changes",{}).get("text",{}) if ch else {}; items=d.get("suspectCandidates",{}).get("items",[])',
  '        diff={"schemaVersion":d.get("schemaVersion"),"summary":d.get("summary"),"changedIds":[x.get("id") for x in ch],"oldHasMarker":"【验收差异注入：修订】" in t.get("old",""),"newHasMarker":"【验收差异注入：修订】" in t.get("new",""),"suspectStatuses":[x.get("status") for x in items],"suspectOverall":d.get("suspectCandidates",{}).get("status")}',
  '    low=html.lower()',
  '    print(json.dumps({"bad":bad,"names":names,"manifest":{"schemaVersion":m.get("schemaVersion"),"projectName":m.get("project",{}).get("name"),"projectId":m.get("project",{}).get("id"),"baseline":m.get("project",{}).get("baseline"),"evidenceId":m.get("evidence",{}).get("id"),"isActive":m.get("evidence",{}).get("isActive"),"readOnly":m.get("readOnly"),"readOnlyAnalysis":m.get("readOnlyAnalysis"),"certified":m.get("certified"),"signed":m.get("signed"),"approval":m.get("approval"),"eSign":m.get("eSign"),"codeContentsOmitted":m.get("codeContentsOmitted"),"sourceTextIncluded":m.get("redaction",{}).get("codeContents",{}).get("sourceTextIncluded"),"entriesRemoved":m.get("redaction",{}).get("codeContents",{}).get("entriesRemoved"),"compareTo":m.get("compareTo")},"models":models,"html":{"hasProjectName":"ADM Real Input Acceptance" in html,"hasBaseline":"FLIGHT-ACCEPTANCE-A" in html,"hasNonCertified":"非认证" in html,"hasScript":"<script" in low,"hasSrcOrHref":bool(re.search(r"(?:src|href)\\s*=",low)),"hasExternal":bool(re.search(r"https?://|javascript:|@import|url\\s*\\(",low))},"diff":diff},ensure_ascii=False))',
].join('\n');

function inspectZip(tempDir, name, buf) {
  const file = path.join(tempDir, name);
  fs.writeFileSync(file, buf);
  return JSON.parse(execFileSync('python3', ['-c', PY_INSPECT, file], { encoding: 'utf8', maxBuffer: 1024 * 1024 }));
}

async function run() {
  const args = parseArgs(process.argv.slice(2));
  if (!args['base-url'] || !args.state) {
    console.error('Usage: node platform/tests/e2e/review_package_acceptance.mjs --base-url URL --state STATE.json [--artifacts-dir DIR]');
    process.exit(2);
  }
  const base = args['base-url'].replace(/\/$/, '');
  const artifactsDir = path.resolve(args['artifacts-dir'] || path.join(__dirname, 'artifacts'));
  fs.mkdirSync(artifactsDir, { recursive: true });
  const state = JSON.parse(fs.readFileSync(args.state, 'utf8'));
  const pid = state.projects.admArchive.id;
  const active = state.projects.admArchive.evidenceRevisionId;
  const second = state.projects.admArchive.evidenceB;
  const projectName = state.projects.admArchive.name;
  const baseline = 'FLIGHT-ACCEPTANCE-A';
  const checks = [];
  const check = (name, ok, detail) => {
    checks.push({ name, ok: !!ok, detail: detail === undefined ? null : String(detail).replace(/\s+/g, ' ').slice(0, 900) });
    process.stdout.write(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok || detail === undefined ? '' : ` :: ${String(detail).replace(/\s+/g, ' ').slice(0, 340)}`}\n`);
  };
  const bucket = { consoleErrors: [], pageErrors: [], requests: [], failedRequests: [], badResponses: [] };
  const { chromium } = loadPlaywright();
  const executablePath = findChromium();
  const browser = await chromium.launch({ headless: true, executablePath });
  const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), 'tw-review-browser-'));
  const report = { ok: false, ranAt: new Date().toISOString(), baseUrl: base, projectId: pid, activeEvidenceId: active, compareToEvidenceId: second, checks, bucket };
  let context;
  try {
    context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'zh-CN', acceptDownloads: true });
    const page = await context.newPage();
    page.on('console', (msg) => { if (msg.type() === 'error') bucket.consoleErrors.push(msg.text()); });
    page.on('pageerror', (err) => bucket.pageErrors.push(String(err)));
    page.on('request', (req) => bucket.requests.push(req.url()));
    page.on('requestfailed', (req) => bucket.failedRequests.push(`${req.url()} :: ${req.failure()?.errorText || ''}`));
    page.on('response', (resp) => { if (resp.status() >= 400) bucket.badResponses.push(`${resp.status()} ${resp.url()}`); });

    const resp = await page.goto(`${base}/`, { waitUntil: 'networkidle', timeout: 30000 });
    check('真实浏览器 GET / -> 200', resp.status() === 200, resp.status());
    await page.waitForSelector('.project-item', { timeout: 10000 });
    const admItem = page.locator('.project-item', { hasText: projectName });
    check('真实项目中心列出 ADM 项目', (await admItem.count()) === 1, await admItem.count());
    const apiBeforeDetail = await (await context.request.get(`${base}/api/projects/${pid}`)).body();
    const apiBeforeAudit = await (await context.request.get(`${base}/api/projects/${pid}/audit`)).body();
    await admItem.click();
    await page.waitForFunction((name) => document.querySelector('#project-title')?.textContent === name, projectName, { timeout: 10000 });
    await page.waitForFunction(({ active, second }) => {
      const links = Array.from(document.querySelectorAll('#evidence-list a[data-review-package]'));
      const ids = links.map((a) => a.getAttribute('data-evidence-id')).sort();
      return links.length === 2 && ids.includes(active) && ids.includes(second) && document.querySelectorAll('#evidence-list select[data-review-baseline]').length === 2;
    }, { active, second }, { timeout: 12000 });
    check('选中真实 ADM 项目并加载详情', (await page.locator('#project-title').innerText()) === projectName && (await page.locator('#project-id').innerText()) === pid && (await page.locator('#evidence-list .record').count()) === 2, await page.locator('#project-title').innerText());

    const boxes = page.locator('#evidence-list [data-delivery-box]');
    check('真实页面“审阅与交付”区两张 ready 证据卡均渲染', (await boxes.count()) === 2 && (await page.locator('#evidence-list [data-delivery-box] .delivery-title').allInnerTexts()).every((t) => t === '审阅与交付'), await boxes.count());
    const links = page.locator('#evidence-list a[data-review-package]');
    check('两张卡均实际显示可点击的「下载审阅质量包 ZIP」按钮', (await links.count()) === 2 && (await links.allInnerTexts()).every((t) => t.includes('下载审阅质量包 ZIP')) && (await links.evaluateAll((els) => els.every((a) => a.hasAttribute('download') && a.tagName === 'A'))), await links.allInnerTexts());
    const selects = page.locator('#evidence-list select[data-review-baseline]');
    check('≥2 个 ready 版本各出现「对比基线版本（可选）」下拉', (await selects.count()) === 2 && (await page.locator('#evidence-list .delivery-controls').allInnerTexts()).every((t) => t.includes('对比基线版本（可选）')), await selects.count());
    const notices = await page.locator('#evidence-list .delivery-notice').allInnerTexts();
    check('真实提示明示只读/移除 codeContents/非认证未签批非电子签名不写回/包内容', notices.length === 2 && notices.every((t) => ['只读分析证据包', '默认移除源代码正文', 'codeContents', '非认证', '未签批', '非电子签名', '不写回', '追踪矩阵 CSV', '自包含离线摘要 HTML', 'SHA256SUMS.txt', 'baseline-diff.json', '含需求旧/新正文'].every((w) => t.includes(w))), notices[0]);

    const linkOf = (eid) => page.locator(`#evidence-list a[data-review-package][data-evidence-id="${eid}"]`);
    const selectOf = (eid) => page.locator(`#evidence-list select[data-review-baseline="${eid}"]`);
    const hrefPlain = `/api/projects/${pid}/evidence-revisions/${active}/review-package`;
    const hrefSecondPlain = `/api/projects/${pid}/evidence-revisions/${second}/review-package`;
    const hrefCompare = `${hrefPlain}?compareTo=${encodeURIComponent(second)}`;
    check('初始两个 href 均无 query（不对比）', (await linkOf(active).getAttribute('href')) === hrefPlain && (await linkOf(second).getAttribute('href')) === hrefSecondPlain, `${await linkOf(active).getAttribute('href')} | ${await linkOf(second).getAttribute('href')}`);
    for (const [eid, own, other] of [[active, active, second], [second, second, active]]) {
      const opts = await selectOf(eid).locator('option').evaluateAll((els) => els.map((o) => o.value));
      check(`下拉选项排除自身 ${eid} 且可选另一 ready ${other}`, opts.length === 2 && opts[0] === '' && opts.includes(other) && !opts.includes(own), JSON.stringify(opts));
    }

    async function downloadAndCheck(label, href, expectedNames) {
      const r = await context.request.get(base + href);
      const h = r.headers();
      const buf = await r.body();
      const ct = (h['content-type'] || '').toLowerCase().split(';')[0].trim();
      const cd = h['content-disposition'] || '';
      const magic = buf.length >= 4 ? buf.subarray(0, 4).toString('hex') : '';
      check(`${label}: 浏览器上下文 GET 真实 href -> 200 application/zip attachment PK`, r.status() === 200 && ct === 'application/zip' && /^attachment; filename="TraceWeave-review-[A-Za-z0-9._-]+\.zip"$/.test(cd) && magic === '504b0304' && (h['cache-control'] || '').includes('no-store'), JSON.stringify({ status: r.status(), ct, cd, magic, cacheControl: h['cache-control'], bytes: buf.length }));
      const info = inspectZip(tempDir, `${label}.zip`, buf);
      check(`${label}: testzip 完整、条目集合正确、含真实项目/基线且 manifest 非认证/只读/未签名/已移除 codeContents`, info.bad === null && JSON.stringify([...info.names].sort()) === JSON.stringify([...expectedNames].sort()) && info.manifest.schemaVersion === 'traceweave.review-package/v1' && info.manifest.projectId === pid && info.manifest.projectName === projectName && info.manifest.baseline === baseline && info.manifest.evidenceId === active && info.manifest.isActive === true && info.manifest.readOnly === true && info.manifest.readOnlyAnalysis === true && info.manifest.certified === false && info.manifest.signed === false && info.manifest.approval === false && info.manifest.eSign === false && info.manifest.codeContentsOmitted === true && info.manifest.sourceTextIncluded === false && info.manifest.entriesRemoved > 0, JSON.stringify({ bad: info.bad, names: info.names, manifest: info.manifest }));
      check(`${label}: 解包后 base/extended codeContents 为空、overlay 不含非空 codeContents，HTML 含真实项目/基线/非认证且无 script/外链`, info.models['trace-model.json'].isEmpty === true && info.models['trace-model.extended.json'].isEmpty === true && info.models['hierarchy-overlay.json'].nonempty === 0 && (info.models['hierarchy-overlay.json'].hasCodeContents === false || info.models['hierarchy-overlay.json'].isEmpty === true) && info.models['trace-model.json'].nonempty === 0 && info.models['trace-model.extended.json'].nonempty === 0 && info.html.hasProjectName && info.html.hasBaseline && info.html.hasNonCertified && !info.html.hasScript && !info.html.hasSrcOrHref && !info.html.hasExternal, JSON.stringify({ models: info.models, html: info.html }));
      return { status: r.status(), bytes: buf.length, sha256: sha256(buf), info };
    }

    const plainNames = ['README.txt', 'SHA256SUMS.txt', 'audit-log.json', 'hierarchy-overlay.json', 'manifest.json', 'summary.html', 'trace-model.extended.json', 'trace-model.json', 'traceability-matrix.csv'];
    const dPlain = await downloadAndCheck('无 compareTo 下载', await linkOf(active).getAttribute('href'), plainNames);
    check('无 compareTo 包内无 baseline-diff.json/manifest.compareTo', dPlain.info.names.includes('baseline-diff.json') === false && dPlain.info.manifest.compareTo == null && dPlain.info.diff === null, JSON.stringify(dPlain.info.manifest.compareTo));

    await selectOf(active).selectOption(second);
    await page.waitForFunction(({ eid, expected }) => document.querySelector(`#evidence-list a[data-review-package][data-evidence-id="${CSS.escape(eid)}"]`)?.getAttribute('href') === expected, { eid: active, expected: hrefCompare }, { timeout: 5000 });
    const hrefAfter = await linkOf(active).getAttribute('href');
    const boxAfterSelect = await page.locator(`#evidence-list [data-delivery-box][data-evidence-id="${active}"]`).innerText();
    check('选择另一 ready 作为基线后下载 href 更新为编码的 compareTo 且提示更新', hrefAfter === hrefCompare && boxAfterSelect.includes('已选择对比基线') && boxAfterSelect.includes('baseline-diff.json') && boxAfterSelect.includes('含需求旧/新正文') && boxAfterSelect.includes('不含源代码正文'), hrefAfter);
    check('选择只影响当前卡，第二张卡仍无 query', (await linkOf(second).getAttribute('href')) === hrefSecondPlain && (await selectOf(second).inputValue()) === '', await linkOf(second).getAttribute('href'));
    await page.waitForTimeout(200);
    const screenshot = path.join(artifactsDir, 'review-package-console-real.png');
    await page.locator(`#evidence-list [data-delivery-box][data-evidence-id="${active}"]`).scrollIntoViewIfNeeded();
    await page.waitForTimeout(200);
    await page.screenshot({ path: screenshot, fullPage: false });
    report.screenshot = path.relative(REPO_ROOT, screenshot);

    const dCompare = await downloadAndCheck('带 compareTo 下载', hrefAfter, [...plainNames, 'baseline-diff.json']);
    const expectedSummary = { requirementsChanged: 1, suspectCandidateCount: 3, totalChanges: 1 };
    check('compareTo 包附 baseline-diff.json，旧=B 新=active，修改 SSY-LLR-003 且旧文含修订标记/新文不含', dCompare.info.diff && dCompare.info.diff.schemaVersion === 'traceweave.baseline-diff/v1' && dCompare.info.manifest.compareTo && dCompare.info.manifest.compareTo.baselineEvidenceRevisionId === second && dCompare.info.manifest.compareTo.currentEvidenceRevisionId === active && dCompare.info.manifest.compareTo.summary.requirementsChanged === 1 && dCompare.info.manifest.compareTo.summary.suspectCandidateCount === 3 && dCompare.info.manifest.compareTo.summary.totalChanges === 1 && dCompare.info.diff.summary.requirementsChanged === expectedSummary.requirementsChanged && dCompare.info.diff.summary.suspectCandidateCount === expectedSummary.suspectCandidateCount && dCompare.info.diff.summary.totalChanges === expectedSummary.totalChanges && JSON.stringify(dCompare.info.diff.changedIds) === JSON.stringify(['SSY-LLR-003']) && dCompare.info.diff.oldHasMarker === true && dCompare.info.diff.newHasMarker === false, JSON.stringify(dCompare.info.diff));
    check('3 条机器候选在真实 UI 下载的包内均 unconfirmed、整体 machine-candidates-unconfirmed', dCompare.info.diff && dCompare.info.diff.suspectOverall === 'machine-candidates-unconfirmed' && JSON.stringify(dCompare.info.diff.suspectStatuses) === JSON.stringify(['unconfirmed', 'unconfirmed', 'unconfirmed']), JSON.stringify(dCompare.info.diff?.suspectStatuses));
    check('带/不带 compareTo 的真实 ZIP 字节不同', dPlain.sha256 !== dCompare.sha256 && dCompare.info.names.includes('baseline-diff.json') && !dPlain.info.names.includes('baseline-diff.json'), `${dPlain.sha256} vs ${dCompare.sha256}`);
    report.downloads = { plain: { status: dPlain.status, bytes: dPlain.bytes, sha256: dPlain.sha256 }, compareTo: { status: dCompare.status, bytes: dCompare.bytes, sha256: dCompare.sha256 } };

    await selectOf(active).selectOption('');
    await page.waitForFunction(({ eid, expected }) => document.querySelector(`#evidence-list a[data-review-package][data-evidence-id="${CSS.escape(eid)}"]`)?.getAttribute('href') === expected, { eid: active, expected: hrefPlain }, { timeout: 5000 });
    const hintAfterReset = await page.locator(`#evidence-list [data-delivery-box][data-evidence-id="${active}"]`).innerText();
    check('切回不对比后真实 href 恢复无 query，提示恢复未选择基线', (await linkOf(active).getAttribute('href')) === hrefPlain && hintAfterReset.includes('未选择对比基线') && hintAfterReset.includes('不含 baseline-diff.json') && (await selectOf(active).inputValue()) === '', await linkOf(active).getAttribute('href'));

    const apiAfterDetail = await (await context.request.get(`${base}/api/projects/${pid}`)).body();
    const apiAfterAudit = await (await context.request.get(`${base}/api/projects/${pid}/audit`)).body();
    const beforeDetail = JSON.parse(apiBeforeDetail.toString('utf8'));
    const afterDetail = JSON.parse(apiAfterDetail.toString('utf8'));
    const beforeAudit = JSON.parse(apiBeforeAudit.toString('utf8')).audit;
    const afterAudit = JSON.parse(apiAfterAudit.toString('utf8')).audit;
    check('真实浏览器下载/切换前后 active、项目详情、审计逐字节不变（只读）', beforeDetail.active.evidenceRevisionId === active && afterDetail.active.evidenceRevisionId === active && beforeDetail.active.activatedAt === afterDetail.active.activatedAt && sha256(apiBeforeDetail) === sha256(apiAfterDetail) && sha256(apiBeforeAudit) === sha256(apiAfterAudit) && beforeAudit.length === afterAudit.length, JSON.stringify({ detailBefore: sha256(apiBeforeDetail).slice(0, 16), detailAfter: sha256(apiAfterDetail).slice(0, 16), auditCount: beforeAudit.length }));

    // Let any late browser event drain before evaluating the console/network bucket.
    await page.waitForTimeout(250);
    const external = bucket.requests.filter((u) => !u.startsWith(`${base}/`));
    check('真实浏览器 console error 0 / pageerror 0 / 外部请求 0', bucket.consoleErrors.length === 0 && bucket.pageErrors.length === 0 && external.length === 0 && bucket.failedRequests.length === 0, JSON.stringify({ consoleErrors: bucket.consoleErrors, pageErrors: bucket.pageErrors, external, failedRequests: bucket.failedRequests }));
    report.externalRequests = external;
    // Record local page requests and any non-200 page responses separately from browser-context API downloads.
    report.pageRequests = [...bucket.requests];
    check('真实项目中心页面无非预期失败或 4xx/5xx 响应', bucket.badResponses.length === 0, JSON.stringify(bucket.badResponses));
  } catch (err) {
    check('验收脚本未抛出未处理异常', false, err && err.stack ? err.stack : String(err));
  } finally {
    await context?.close().catch(() => {});
    await browser.close().catch(() => {});
    fs.rmSync(tempDir, { recursive: true, force: true });
  }
  const failed = checks.filter((c) => !c.ok);
  report.summary = { total: checks.length, passed: checks.length - failed.length, failed: failed.length };
  report.ok = failed.length === 0;
  const reportPath = path.join(artifactsDir, 'review-package-browser-report.json');
  fs.writeFileSync(reportPath, JSON.stringify(report, null, 2) + '\n');
  console.log(`\nREVIEW_PACKAGE_BROWSER ${report.ok ? 'PASS' : 'FAIL'} passed=${report.summary.passed} failed=${report.summary.failed} total=${report.summary.total}`);
  console.log(`report: ${reportPath}`);
  if (!report.ok) process.exitCode = 1;
}
run().catch((err) => { console.error(err); process.exitCode = 1; });
