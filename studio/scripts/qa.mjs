// Current flagship baseline QA: platform self-managed default + independent CI verification.
//
// The historical 276-check ADM demo suite is preserved as scripts/qa-legacy-adm.mjs
// (non-default legacy reference). This suite serves the built studio/dist locally,
// never mutates generated data, and drives Chromium/Edge against deterministic
// self-managed fixtures injected through Playwright routing.
//
// Usage (from repo root or studio/):
//   node studio/scripts/qa.mjs
// Optional env:
//   CHROME_BIN=/path/to/chrome-or-edge   override browser executable
//   QA_FILTER=verification              only run scenario names containing this text
//
// Artifacts: studio/qa-artifacts/qa-report.json and qa-summary.json

import { chromium } from 'playwright-core';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const studioDir = path.resolve(here, '..');
const distDir = path.join(studioDir, 'dist');
const artifacts = path.join(studioDir, 'qa-artifacts');
fs.mkdirSync(artifacts, { recursive: true });

if (!fs.existsSync(path.join(distDir, 'index.html'))) {
  console.error('Missing dist/index.html. Rebuild studio first (lead/build agent).');
  process.exit(1);
}

function findBrowser() {
  const candidates = [
    process.env.CHROME_BIN,
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
    '/usr/bin/google-chrome',
  ].filter(Boolean);
  const found = candidates.find((candidate) => fs.existsSync(candidate));
  if (!found) throw new Error('No Chromium/Edge browser found; set CHROME_BIN.');
  return found;
}

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
};

function startStaticServer() {
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      try {
        const pathname = decodeURIComponent(new URL(req.url, 'http://127.0.0.1').pathname);
        const relative = pathname === '/' ? 'index.html' : pathname.replace(/^\/+/, '');
        const file = path.resolve(distDir, relative);
        if (!file.startsWith(path.resolve(distDir) + path.sep) && file !== path.resolve(distDir, 'index.html')) {
          res.writeHead(403); res.end('forbidden'); return;
        }
        if (!fs.existsSync(file) || !fs.statSync(file).isFile()) {
          res.writeHead(404); res.end('not found'); return;
        }
        res.writeHead(200, {
          'Content-Type': MIME[path.extname(file).toLowerCase()] || 'application/octet-stream',
          'Cache-Control': 'no-store',
        });
        fs.createReadStream(file).pipe(res);
      } catch (error) {
        res.writeHead(500); res.end(String(error));
      }
    });
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => resolve({ server, base: `http://127.0.0.1:${server.address().port}/` }));
  });
}

const results = [];
let currentScenario = 'boot';
function check(name, condition, detail = '') {
  results.push({ scenario: currentScenario, name, pass: Boolean(condition), detail });
  console.log(`${condition ? '  ✓' : '  ✗'} ${name}${detail ? ` — ${detail}` : ''}`);
}
const scenarioFilter = process.env.QA_FILTER || '';
async function scenario(name, fn) {
  if (scenarioFilter && !name.includes(scenarioFilter)) return;
  currentScenario = name;
  console.log(`\n[${name}]`);
  try {
    await fn();
  } catch (error) {
    results.push({ scenario: name, name: 'scenario completed', pass: false, detail: error.message });
    console.log('  ✗ scenario error:', error.message.split('\n')[0]);
  }
}

// ── Deterministic self-managed model fixture ───────────────────────────────
const REQ_IDS = ['REQ-1', 'REQ-2', 'REQ-3', 'REQ-4', 'REQ-5', 'REQ-6'];
const RUN = {
  schemaVersion: 'traceweave.verification-run/v1',
  reportSha256: 'a'.repeat(64),
  junitSha256: 'b'.repeat(64),
  metadataSha256: 'c'.repeat(64),
  sourceDigest: `sha256:${'d'.repeat(64)}`,
  commit: '1234567890abcdef1234567890abcdef12345678',
  repository: 'traceweave/self-managed',
  ref: 'refs/heads/main',
  producer: 'ci-self-report',
  workflow: 'self-ci',
  runId: '42',
  runAttempt: '1',
  job: 'linux-test',
  runnerOs: 'Linux',
  pythonVersion: '3.12',
  generatedAt: '2026-12-22T12:00:00Z',
};
const FAIL_MESSAGE =
  "=cmd|' /C calc'!A0 AssertionError: expected the self-reported verification failure to be red; " +
  'detail '.repeat(80) + 'TAIL_MARKER_SHOULD_NOT_BE_VISIBLE_IN_STUDIO_PREVIEW';

function buildFixture(verificationMode = 'collected') {
  const requirements = REQ_IDS.map((id, index) => ({
    id,
    title: `自管理需求 ${id} 的示例标题`,
    text: `自管理示例需求 ${id} 的正文：用于验证实现锚定与 CI 验证两个口径相互独立。`,
    source: {
      kind: 'csv', module: 'SelfRequirements/LLR.csv', moduleVersion: '1.0', absoluteNumber: String(index + 1),
      objectId: `obj-${index + 1}`, status: 'Approved', modified: '2026-12-22', file: 'requirements/LLR.csv', row: index + 2,
    },
  }));
  const codeContents = {
    'src/demo.c': [
      '/* demo fixture for TraceWeave QA */',
      '/* @satisfies REQ-1 */',
      'int demo_anchor(void) { return 1; }',
      '',
      '/* @satisfies REQ-4 */',
      'int demo_not_run_anchor(void) { return 2; }',
      '',
    ].join('\n'),
  };
  const loc = (uid, requirementId, symbol, tagLine, anchorLine) => ({
    uid, requirementId, file: 'src/demo.c', symbol, signature: `int ${symbol}(void)`, anchorLine,
    commentStartLine: tagLine, commentEndLine: tagLine, endLine: anchorLine, tag: 'satisfies',
    tagLine, rawValue: `@satisfies ${requirementId}`, evidence: `@satisfies ${requirementId}`, status: 'linked',
  });
  const model = {
    schemaVersion: 'traceweave/v1',
    project: {
      id: 'qa-self', name: '平台自管理示例项目（QA 夹具）', englishName: 'Self-managed QA fixture',
      description: 'Deterministic self-managed fixture for verification UI QA; not certification evidence.',
      baseline: 'QA-SELF-1', snapshotDate: '2026-12-22', targetStandardProfile: 'DO-178C Level C style',
    },
    generatedAt: '2026-12-22T12:00:00Z',
    tool: { name: 'TraceWeave Engine', version: '0.2.0-qa' },
    sources: {
      doorsSnapshots: [],
      codeFiles: [{ file: 'src/demo.c', sha256: 'e'.repeat(64), language: 'c' }],
      markdownDocuments: [],
    },
    requirements,
    codeLocations: [
      loc('qa-loc-1', 'REQ-1', 'demo_anchor', 2, 3),
      loc('qa-loc-2', 'REQ-4', 'demo_not_run_anchor', 5, 6),
    ],
    issues: [],
    gaps: ['REQ-2', 'REQ-3', 'REQ-5', 'REQ-6'].map((requirementId) => ({
      requirementId, title: `自管理需求 ${requirementId} 的示例标题`, reason: 'no-code-anchor',
    })),
    orphans: [],
    stats: {
      requirements: 6, covered: 2, gaps: 4, coveragePct: 33.3, validLocations: 2,
      orphanReferences: 0, totalAnnotations: 2, issues: 0,
    },
    codeContents,
    demo: false,
  };

  const links = [
    { requirementId: 'REQ-1', file: 'tests/self_tests.cpp', symbol: 'SelfSuite.PassCase', signature: 'void SelfSuite_PassCase_Test::TestBody()', anchorLine: 12, tagLine: 10, testId: 't-pass-1', tag: '@verifies' },
    { requirementId: 'REQ-2', file: 'tests/self_tests.cpp', symbol: 'SelfSuite.FailCase', signature: 'void SelfSuite_FailCase_Test::TestBody()', anchorLine: 22, tagLine: 20, testId: 't-fail-1', tag: '@verifies' },
    { requirementId: 'REQ-2', file: 'tests/self_tests.cpp', symbol: 'SelfSuite.PassSibling', signature: 'void SelfSuite_PassSibling_Test::TestBody()', anchorLine: 32, tagLine: 30, testId: 't-pass-2', tag: '@verifies' },
    { requirementId: 'REQ-3', file: 'tests/self_tests.cpp', symbol: 'SelfSuite.SkipCase', signature: 'void SelfSuite_SkipCase_Test::TestBody()', anchorLine: 42, tagLine: 40, testId: 't-skip-1', tag: '@verifies' },
    { requirementId: 'REQ-4', file: 'tests/self_tests.cpp', symbol: 'SelfSuite.NotRunCase', signature: 'void SelfSuite_NotRunCase_Test::TestBody()', anchorLine: 52, tagLine: 50, testId: 't-notrun-1', tag: '@verifies' },
    { requirementId: 'REQ-6', file: 'tests/self_tests.cpp', symbol: 'SelfSuite.ErrorCase', signature: 'void SelfSuite_ErrorCase_Test::TestBody()', anchorLine: 62, tagLine: 60, testId: 't-error-1', tag: '@verifies' },
  ];
  const collectedCases = [
    { testId: 't-pass-1', suite: 'SelfSuite', classname: 'SelfSuite', name: 'PassCase', status: 'passed', durationSeconds: 0.025, message: '', requirementIds: ['REQ-1'] },
    { testId: 't-fail-1', suite: 'SelfSuite', classname: 'SelfSuite', name: 'FailCase', status: 'failed', durationSeconds: 1.5, message: FAIL_MESSAGE, requirementIds: ['REQ-2'] },
    { testId: 't-pass-2', suite: 'SelfSuite', classname: 'SelfSuite', name: 'PassSibling', status: 'passed', durationSeconds: 0.05, message: '', requirementIds: ['REQ-2'] },
    { testId: 't-skip-1', suite: 'SelfSuite', classname: 'SelfSuite', name: 'SkipCase', status: 'skipped', durationSeconds: 0.001, message: 'skipped: optional fixture unavailable', requirementIds: ['REQ-3'] },
    { testId: 't-error-1', suite: 'SelfSuite', classname: 'SelfSuite', name: 'ErrorCase', status: 'error', durationSeconds: 0.2, message: 'RuntimeError: harness aborted', requirementIds: ['REQ-6'] },
    { testId: 't-unannotated-pass', suite: 'SelfSuite', classname: 'SelfSuite', name: 'UnannotatedPass', status: 'passed', durationSeconds: 0.01, message: '', requirementIds: [] },
  ];
  const collectedSummary = {
    status: 'failed',
    mappedRequirements: ['REQ-1', 'REQ-2', 'REQ-3', 'REQ-4', 'REQ-6'],
    passedRequirements: ['REQ-1'], failedRequirements: ['REQ-2', 'REQ-6'], pendingRequirements: ['REQ-3', 'REQ-4'],
    testCasesTotal: 6, passed: 3, failed: 1, error: 1, skipped: 1, mappedCases: 5, unmappedCases: 1,
  };

  if (verificationMode === 'collected') {
    model.verification = { schemaVersion: 'traceweave.verification/v1', status: 'collected', links, cases: collectedCases, run: RUN, summary: collectedSummary };
  } else if (verificationMode === 'static-only') {
    model.verification = {
      schemaVersion: 'traceweave.verification/v1', status: 'not-collected', links, cases: [], run: null,
      summary: {
        status: 'not-collected', mappedRequirements: ['REQ-1', 'REQ-2', 'REQ-3', 'REQ-4', 'REQ-6'],
        passedRequirements: [], failedRequirements: [], pendingRequirements: ['REQ-1', 'REQ-2', 'REQ-3', 'REQ-4', 'REQ-6'],
        testCasesTotal: 0, passed: 0, failed: 0, error: 0, skipped: 0, mappedCases: 0, unmappedCases: 0,
      },
    };
  } else if (verificationMode === 'no-tests') {
    model.verification = {
      schemaVersion: 'traceweave.verification/v1', status: 'collected', links: [], cases: [collectedCases[5]], run: RUN,
      summary: {
        status: 'no-tests', mappedRequirements: [], passedRequirements: [], failedRequirements: [], pendingRequirements: [],
        testCasesTotal: 1, passed: 1, failed: 0, error: 0, skipped: 0, mappedCases: 0, unmappedCases: 1,
      },
    };
  }
  // 'old' mode: no verification key at all.
  return model;
}

// ── Tiny RFC 4180 CSV parser (headers/cells only; no external packages) ────
function parseCsv(text) {
  const rows = [];
  let row = [];
  let field = '';
  let quoted = false;
  const input = text.replace(/^\uFEFF/, '');
  for (let i = 0; i < input.length; i += 1) {
    const ch = input[i];
    if (quoted) {
      if (ch === '"') {
        if (input[i + 1] === '"') { field += '"'; i += 1; } else quoted = false;
      } else field += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ',') { row.push(field); field = ''; }
    else if (ch === '\r' || ch === '\n') {
      if (ch === '\r' && input[i + 1] === '\n') i += 1;
      row.push(field); rows.push(row); row = []; field = '';
    } else field += ch;
  }
  if (field.length > 0 || row.length > 0) { row.push(field); rows.push(row); }
  return rows;
}

const MATRIX_HEADER = [
  'baseline', 'demo', 'generated_at', 'engine', 'engine_version', 'requirement_id', 'requirement_title',
  'doors_status', 'doors_module', 'module_version', 'absolute_number', 'object_id', 'annotation_uid',
  'source_file', 'symbol', 'tag_line', 'anchor_line', 'raw_satisfies', 'row_class', 'note',
];
const VERIFICATION_HEADER = [
  'requirement_id', 'requirement_title', 'requirement_verification_status', 'test_id', 'test_name',
  'case_status', 'duration_ms', 'message', 'note',
];

// ── Browser / server boot ──────────────────────────────────────────────────
const { server, base: BASE } = await startStaticServer();
const executablePath = findBrowser();
const browser = await chromium.launch({ executablePath, headless: true, args: ['--no-sandbox', '--force-color-profile=srgb'] });
const context = await browser.newContext({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 1, reducedMotion: 'no-preference', acceptDownloads: true });
const page = await context.newPage();
const consoleErrors = [];
page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()); });
page.on('pageerror', (error) => consoleErrors.push(error.message));

let fixture = null;
await page.route('**/trace-model.json', async (route) => {
  if (!fixture) return route.continue();
  await route.fulfill({ status: 200, contentType: 'application/json; charset=utf-8', body: JSON.stringify(fixture) });
});

// A same-document hash change (e.g. #/studio/REQ-3 -> #/studio/REQ-4) does NOT
// reload the page or re-fetch trace-model.json, so it would silently keep the
// previous scenario's routed fixture. Every fixture load uses a unique query
// string to force a real document navigation + fresh model fetch.
let navigationSeq = 0;
async function freshWith(model, hash = '') {
  fixture = model;
  navigationSeq += 1;
  await page.goto(`${BASE}?qa=${navigationSeq}${hash}`, { waitUntil: 'networkidle' });
  await page.waitForSelector('.app-shell', { timeout: 15000 });
  await page.waitForTimeout(80);
}
async function freshReal() {
  fixture = null;
  navigationSeq += 1;
  await page.goto(`${BASE}?qa=${navigationSeq}`, { waitUntil: 'networkidle' });
  await page.waitForSelector('.app-shell', { timeout: 15000 });
  await page.waitForTimeout(80);
}
const cleanText = async (locator) => (await locator.innerText()).replace(/\s+/g, ' ').trim();
const countOf = async (root, selector) => root.locator(selector).count();

const collected = buildFixture('collected');
const oldModel = buildFixture('old');
const staticOnly = buildFixture('static-only');
const noTests = buildFixture('no-tests');

// ── Scenarios ──────────────────────────────────────────────────────────────
await scenario('1 · 默认真实产物：平台自管理落地，不以旧 ADM 演示为主', async () => {
  await freshReal();
  check('默认落地为总览且加载真实 dist 快照', await page.locator('.overview-view').isVisible());
  const body = await cleanText(page.locator('.overview-view'));
  check('默认无旧 ADM 合成演示徽标/项目名', (await page.locator('.demo-pill, .meta-chip-demo').count()) === 0 && !body.includes('ADM 大气数据监控器（合成演示）'), body.slice(0, 120));
  check('总览默认显示 CI 验证卡片（有报告或有静态映射/未采集均为独立区域）', (await page.locator('[data-verification-card]').count()) === 1);
  check('旧 ADM onboarding 入口明确标为参考而非默认导入', (await page.locator('.import-trigger.is-legacy').count()) === 1 && (await cleanText(page.locator('.import-trigger'))).includes('旧 ADM 参考'));
  check('页脚持续声明非认证证据', body.includes('非认证证据') && body.includes('标注覆盖率 ≠ 验证通过'));
});

await scenario('2 · 总览 CI 验证卡片：collected 统计、颜色语义与信任边界', async () => {
  await freshWith(collected);
  const card = page.locator('[data-verification-card]');
  check('卡片状态为 collected', (await card.getAttribute('data-verification-state')) === 'collected');
  const value = async (key) => (await cleanText(card.locator(`[data-verify-count="${key}"] strong`))).replace(/\s+/g, '');
  check('映射需求 5/6，通过 1，失败 2，待验证 2，未映射 1', (await cleanText(card.locator('[data-verify-count="mapped"]'))).replace(/\s/g, '').includes('5/6条LLR') && (await value('passed')) === '1' && (await value('failed')) === '2' && (await value('pending')) === '2' && (await value('unmapped')) === '1', `${await value('passed')}/${await value('failed')}/${await value('pending')}/${await value('unmapped')}`);
  check('仅通过计数为绿色，失败红、待验证琥珀、未映射非绿', (await card.locator('[data-verify-count="passed"]').getAttribute('class')).includes('is-passed') && (await card.locator('[data-verify-count="failed"]').getAttribute('class')).includes('is-failed') && (await card.locator('[data-verify-count="pending"]').getAttribute('class')).includes('is-pending') && !(await card.locator('[data-verify-count="unmapped"]').getAttribute('class')).includes('is-passed'));
  check('整体运行结论为 failed（红色）', (await card.locator('[data-overall-verification-status]').getAttribute('data-overall-verification-status')) === 'failed' && (await card.locator('[data-overall-verification-status]').getAttribute('class')).includes('verify-tone-failed'));
  const text = await cleanText(card);
  check('待验证子项标明未运行/跳过数与含错误说明', text.includes('未运行 1') && text.includes('其中错误 1'), text.match(/待验证.{0,40}/)?.[0] || '');
  check('卡片明示自报、不验证签发者/独立性、非 TQL-5 与不等同已通过', text.includes('CI 自报结果') && text.includes('不验证签发者或独立性') && text.includes('非 TQL-5'));
  check('卡片不显示 0% 通过率', !text.includes('0%'));
  check('运行来源/工作流/运行号/报告时间可见（提交短哈希在覆盖明细与报告中展示）', text.includes('ci-self-report') && text.includes('self-ci') && text.includes('#42') && text.includes('2026-12-22 12:00:00 UTC'), text.match(/ci-self-report.{0,70}/)?.[0] || '');
});

await scenario('3 · 旧模型/无报告：未采集为中性，不显示通过、绿色或 0%', async () => {
  await freshWith(oldModel);
  let card = page.locator('[data-verification-card]');
  let text = await cleanText(card);
  check('无 verification 的旧模型：卡片状态 not-collected', (await card.getAttribute('data-verification-state')) === 'not-collected');
  check('显示未采集且不渲染通过/失败/待验证计数', text.includes('未采集 CI 验证结果') && (await countOf(card, '[data-verify-count]')) === 0);
  check('卡片内无绿色通过/通过条样式，无 0% 文本', (await countOf(card, '.verify-tone-passed, .is-passed, .verify-seg-passed')) === 0 && !text.includes('0%'), text);
  check('未采集时实现锚定与原有覆盖率仍正常显示', (await countOf(page, '.coverage-number')) === 1 && (await cleanText(page.locator('.coverage-caption'))).includes('2 / 6 条'));

  await freshWith(staticOnly);
  card = page.locator('[data-verification-card]');
  text = await cleanText(card);
  check('仅有静态 @verifies 映射仍为未采集（不显示为已通过）', (await card.getAttribute('data-verification-state')) === 'not-collected' && text.includes('静态 @verifies 映射') && (await countOf(card, '.is-passed, .verify-tone-passed')) === 0 && !text.includes('0%'));
});

await scenario('4 · 无映射用例 no-tests：已采集也不显示绿色或通过率', async () => {
  await freshWith(noTests);
  const card = page.locator('[data-verification-card]');
  const text = await cleanText(card);
  check('状态 collected 但整体 no-tests 为中性', (await card.getAttribute('data-verification-state')) === 'collected' && (await card.locator('[data-overall-verification-status]').getAttribute('data-overall-verification-status')) === 'no-tests' && (await card.locator('[data-overall-verification-status]').getAttribute('class')).includes('verify-tone-neutral'));
  check('通过为 0 且不套用绿色，卡片内无通过色', (await cleanText(card.locator('[data-verify-count="passed"] strong'))) === '0' && !(await card.locator('[data-verify-count="passed"]').getAttribute('class')).includes('is-passed') && (await countOf(card, '.verify-tone-passed, .is-passed, .verify-seg-passed')) === 0);
  check('说明无映射需求不计为通过且无 0% 文本', text.includes('没有映射到需求的用例') && text.includes('不计为通过') && !text.includes('0%'));
});

await scenario('5 · 追溯工作台：passed 绿色、映射测试/耗时/消息校验', async () => {
  await freshWith(collected, '#/studio/REQ-1');
  await page.waitForSelector('.evidence-card[data-requirement="REQ-1"]');
  const badge = page.locator('.evidence-card .verify-badge');
  check('REQ-1 头部验证徽标为 passed 绿色', (await badge.getAttribute('data-verification-badge')) === 'passed' && (await badge.getAttribute('class')).includes('verify-tone-passed'));
  const section = page.locator('[data-verification-section]');
  const row = section.locator('[data-verification-test="t-pass-1"]');
  const text = await cleanText(section);
  check('验证区为独立 @verifies 口径且状态 passed', (await section.getAttribute('data-verification-state')) === 'passed' && text.includes('@verifies') && text.includes('不改写'));
  check('映射测试显示 testId/name/status/duration', (await cleanText(row.locator('.verify-test-id'))) === 't-pass-1' && (await cleanText(row.locator('.verify-test-name'))) === 'PassCase' && (await row.locator('[data-case-status="passed"]').count()) === 1 && (await cleanText(row.locator('.verify-test-duration'))) === '25 ms');
  check('实现锚点仍显示来自 @satisfies 的 demo_anchor', (await page.locator('.anchor-item').count()) === 1 && (await cleanText(page.locator('.anchor-list'))).includes('demo_anchor'));
  check('信任边界可见：CI 自报、非 TQL-5、不改变实现锚定', text.includes('CI 自报结果') && text.includes('非 TQL-5') && text.includes('不改写') && (await page.locator('.evidence-trust').innerText()).includes('不等于验证充分'));
});

await scenario('6 · 追溯工作台：failed/error 红色、混合结果与有界消息', async () => {
  await freshWith(collected, '#/studio/REQ-2');
  await page.waitForSelector('.evidence-card[data-requirement="REQ-2"]');
  let badge = page.locator('.evidence-card .verify-badge');
  let section = page.locator('[data-verification-section]');
  const rows = section.locator('.verify-test-row');
  check('REQ-2 徽标 failed 红色（即使同需求有 passed 兄弟用例）', (await badge.getAttribute('data-verification-badge')) === 'failed' && (await badge.getAttribute('class')).includes('verify-tone-failed') && (await section.getAttribute('data-verification-state')) === 'failed');
  check('列出失败与通过两个映射测试（失败优先）', (await rows.count()) === 2 && (await rows.nth(0).getAttribute('data-case-status')) === 'failed' && (await rows.nth(1).getAttribute('data-case-status')) === 'passed');
  const failRow = section.locator('[data-verification-test="t-fail-1"]');
  const failText = await cleanText(failRow);
  check('失败用例红色徽标、耗时 1.5 s、有界错误消息', (await failRow.locator('.verify-case-badge').getAttribute('class')).includes('verify-tone-failed') && failText.includes('1.5 s') && failText.includes('AssertionError: expected the self-reported') && failText.includes('消息已按显示上限截断'));
  check('超长失败消息未整段渲染（有界预览，不含尾部标记）', !failText.includes('TAIL_MARKER_SHOULD_NOT_BE_VISIBLE_IN_STUDIO_PREVIEW') && failText.length < 800, String(failText.length));

  await freshWith(collected, '#/studio/REQ-6');
  await page.waitForSelector('.evidence-card[data-requirement="REQ-6"]');
  badge = page.locator('.evidence-card .verify-badge');
  section = page.locator('[data-verification-section]');
  const errorRow = section.locator('[data-verification-test="t-error-1"]');
  check('error 状态归入失败红色并标注错误', (await badge.getAttribute('data-verification-badge')) === 'failed' && (await errorRow.locator('.verify-case-badge').getAttribute('class')).includes('verify-tone-failed') && (await cleanText(errorRow.locator('.verify-case-badge'))).includes('错误'));
});

await scenario('7 · 追溯工作台：skipped/pending 灰/琥珀，未运行与未映射不误标', async () => {
  await freshWith(collected, '#/studio/REQ-3');
  await page.waitForSelector('.evidence-card[data-requirement="REQ-3"]');
  let badge = page.locator('.evidence-card .verify-badge');
  let section = page.locator('[data-verification-section]');
  check('REQ-3 仅跳过用例：需求待验证琥珀、用例跳过灰', (await badge.getAttribute('data-verification-badge')) === 'pending' && (await badge.getAttribute('class')).includes('verify-tone-pending') && (await section.locator('[data-verification-test="t-skip-1"] [data-case-status="skipped"]').count()) === 1 && (await section.locator('[data-verification-test="t-skip-1"] .verify-case-badge').getAttribute('class')).includes('verify-tone-skipped'));
  check('REQ-3 无失败/通过用例行', (await section.locator('[data-case-status="failed"], [data-case-status="passed"]').count()) === 0);

  await freshWith(collected, '#/studio/REQ-4');
  await page.waitForSelector('.evidence-card[data-requirement="REQ-4"]');
  badge = page.locator('.evidence-card .verify-badge');
  section = page.locator('[data-verification-section]');
  check('REQ-4 已映射但无运行结果：待验证、测试行未运行灰', (await badge.getAttribute('data-verification-badge')) === 'pending' && (await section.locator('[data-verification-test="t-notrun-1"]').getAttribute('data-case-status')) === 'not-run' && (await section.locator('[data-mapped-by="link"]').count()) === 1 && (await cleanText(section)).includes('未运行') && (await section.locator('[data-case-status="failed"], [data-case-status="passed"]').count()) === 0);

  await freshWith(collected, '#/studio/REQ-5');
  await page.waitForSelector('.evidence-card[data-requirement="REQ-5"]');
  badge = page.locator('.evidence-card .verify-badge');
  section = page.locator('[data-verification-section]');
  const text = await cleanText(section);
  check('REQ-5 无验证映射：徽标未映射中性灰，状态既非失败也非通过', (await badge.getAttribute('data-verification-badge')) === 'unmapped' && (await badge.getAttribute('class')).includes('verify-tone-neutral') && (await section.locator('[data-verification-empty="unmapped"]').count()) === 1 && (await section.locator('.verify-tone-passed, .verify-tone-failed').count()) === 0 && !text.includes('CI 用例通过') && !text.includes('CI 用例失败'));
  check('未映射说明明确不标为通过或失败，且实现锚点仍按缺口显示', text.includes('未映射到验证用例') && text.includes('不标记为失败') && (await page.locator('.anchor-gap-row').count()) === 1);
});

await scenario('8 · 追溯工作台：旧模型/静态映射的未采集中性状态', async () => {
  await freshWith(oldModel, '#/studio/REQ-1');
  await page.waitForSelector('.evidence-card[data-requirement="REQ-1"]');
  let badge = page.locator('.evidence-card .verify-badge');
  let section = page.locator('[data-verification-section]');
  let text = await cleanText(section);
  check('旧模型头部徽标为验证未采集（中性）', (await badge.getAttribute('data-verification-badge')) === 'uncollected' && (await badge.getAttribute('class')).includes('verify-tone-neutral'));
  check('验证区显示未采集说明，无测试行/无通过失败色', text.includes('未采集 CI 验证结果') && (await section.locator('.verify-test-row').count()) === 0 && (await section.locator('.verify-tone-passed, .verify-tone-failed').count()) === 0);
  check('旧模型实现锚点与源码查看不受影响', (await page.locator('.anchor-item').count()) === 1 && (await page.locator('.code-line').count()) > 0);

  await freshWith(staticOnly, '#/studio/REQ-1');
  await page.waitForSelector('.evidence-card[data-requirement="REQ-1"]');
  badge = page.locator('.evidence-card .verify-badge');
  section = page.locator('[data-verification-section]');
  text = await cleanText(section);
  check('仅静态 @verifies 映射：未采集 + 映射测试显示未运行，不显示通过/失败', (await badge.getAttribute('data-verification-badge')) === 'uncollected' && (await section.locator('[data-verification-test="t-pass-1"]').getAttribute('data-case-status')) === 'not-run' && text.includes('仅有静态 @verifies 映射') && (await section.locator('.verify-tone-passed, .verify-tone-failed').count()) === 0);
});

await scenario('9 · 覆盖与缺口：实现锚定与 CI 验证双口径分离、筛选、分页与导出', async () => {
  await freshWith(collected, '#/graph');
  await page.waitForSelector('.coverage-view');
  const impl = page.locator('[data-coverage-scope="implementation"]');
  const ver = page.locator('[data-coverage-scope="verification"]');
  check('两个口径分属独立卡片/数据源', (await impl.count()) === 1 && (await ver.count()) === 1 && (await impl.innerText()).includes('实现锚定'));
  check('实现锚定口径保持原值：2/6 已建立、4 条缺口、无孤立', (await cleanText(page.locator('.distribution-head'))).includes('2 / 6 已建立') && (await impl.locator('[data-anomaly]').count()) === 4 && (await cleanText(page.locator('.triage-hint'))).includes('实现锚定'));
  check('CI 验证卡片 collected 且整体 failed', (await ver.getAttribute('data-verification-state')) === 'collected' && (await ver.locator('[data-overall-verification-status]').getAttribute('data-overall-verification-status')) === 'failed');
  const stat = async (key) => cleanText(ver.locator(`[data-verify-stat="${key}"] strong`)).then((s) => s.replace(/\s+/g, ''));
  check('验证汇总：映射 5/6、通过 1、失败 2、待验证 2、未映射 1', (await stat('mapped')) === '5/6' && (await stat('passed')) === '1' && (await stat('failed')) === '2' && (await stat('pending')) === '2' && (await stat('unmapped')) === '1', `${await stat('mapped')}/${await stat('passed')}/${await stat('failed')}/${await stat('pending')}/${await stat('unmapped')}`);
  check('通过计数为绿、失败红、待验证琥珀；不显示通过率', (await ver.locator('[data-verify-stat="passed"] strong').getAttribute('class')).includes('is-passed') && (await ver.locator('[data-verify-stat="failed"] strong').getAttribute('class')).includes('is-failed') && (await ver.locator('[data-verify-stat="pending"] strong').getAttribute('class')).includes('is-pending') && !(await cleanText(ver)).includes('%'));
  check('默认 6 行按失败→待验证→未映射→通过排序', (await ver.locator('[data-verification-row]').count()) === 6 && JSON.stringify(await ver.locator('[data-verification-row]').evaluateAll((els) => els.map((el) => el.getAttribute('data-verification-status')))) === JSON.stringify(['failed', 'failed', 'pending', 'pending', 'unmapped', 'passed']));
  await ver.locator('[data-verify-filter="failed"]').click();
  await page.waitForTimeout(60);
  check('筛选失败：仅 REQ-2 / REQ-6', JSON.stringify(await ver.locator('[data-verification-row]').evaluateAll((els) => els.map((el) => el.getAttribute('data-verification-row')))) === JSON.stringify(['REQ-2', 'REQ-6']));
  await ver.locator('[data-verify-filter="pending"]').click();
  await page.waitForTimeout(60);
  check('筛选待验证：含 skipped 的 REQ-3 与未运行的 REQ-4', JSON.stringify(await ver.locator('[data-verification-row]').evaluateAll((els) => els.map((el) => el.getAttribute('data-verification-row')))) === JSON.stringify(['REQ-3', 'REQ-4']));
  await ver.locator('[data-verify-filter="passed"]').click();
  await page.waitForTimeout(60);
  check('筛选通过：仅 REQ-1', JSON.stringify(await ver.locator('[data-verification-row]').evaluateAll((els) => els.map((el) => el.getAttribute('data-verification-row')))) === JSON.stringify(['REQ-1']));
  await ver.locator('[data-verify-filter="unmapped"]').click();
  await page.waitForTimeout(60);
  check('筛选未映射：仅 REQ-5', JSON.stringify(await ver.locator('[data-verification-row]').evaluateAll((els) => els.map((el) => el.getAttribute('data-verification-row')))) === JSON.stringify(['REQ-5']));
  const filterAll = ver.locator('[data-verify-filter="all"]');
  await filterAll.click();
  await page.waitForTimeout(60);
  const firstRow = ver.locator('[data-verification-row="REQ-2"]');
  check('验证行展示映射测试与用例计数', (await cleanText(firstRow)).includes('2 个测试') && (await cleanText(firstRow)).includes('通过 1') && (await cleanText(firstRow)).includes('失败 1'));
  check('信任边界在验证卡片底部可见', (await cleanText(ver)).includes('CI 自报结果') && (await cleanText(ver)).includes('未验证签发者、提交来源或测试独立性') && (await cleanText(ver)).includes('非 TQL-5'));
  check('覆盖明细的运行来源行包含来源/工作流/短提交', (await cleanText(ver)).includes('ci-self-report') && (await cleanText(ver)).includes('self-ci') && (await cleanText(ver)).includes('1234567890…345678'));
  const downloadPromise = page.waitForEvent('download');
  await ver.locator('[data-action="export-verification-csv"]').click();
  const download = await downloadPromise;
  const csvText = fs.readFileSync(await download.path(), 'utf8');
  const csvRows = parseCsv(csvText);
  check('验证 CSV 下载为独立附件命名', /_ci-verification\.csv$/.test(download.suggestedFilename()), download.suggestedFilename());
  check('验证 CSV 9 列，表头正确，7 行需求×用例记录', JSON.stringify(csvRows[0]) === JSON.stringify(VERIFICATION_HEADER) && csvRows.length === 8 && csvRows.slice(1).every((r) => r.length === 9), `${csvRows.length - 1} rows`);
  check('验证 CSV 含未映射需求说明并由 Formula 注入防护', csvRows.some((r) => r[0] === 'REQ-5' && r[2] === 'unmapped') && csvText.includes("'=cmd"), 'formula guard');
  await ver.locator('[data-verification-open="REQ-2"]').click();
  await page.waitForSelector('.evidence-card[data-requirement="REQ-2"]');
  check('从验证行进入工作台定位对应需求', (await page.locator('[data-view="studio"]').count()) === 1 && (await page.locator('.evidence-card .verify-badge').getAttribute('data-verification-badge')) === 'failed');
});

await scenario('10 · 覆盖与缺口：旧模型/无映射仍为未采集或不通过，不改实现异常清单', async () => {
  await freshWith(oldModel, '#/graph');
  await page.waitForSelector('.coverage-view');
  let ver = page.locator('[data-coverage-scope="verification"]');
  let text = await cleanText(ver);
  check('旧模型验证卡片为未采集，不渲染筛选/表格/通过色', (await ver.getAttribute('data-verification-state')) === 'not-collected' && text.includes('未采集 CI 验证结果') && (await ver.locator('[data-verify-filter], [data-verification-row]').count()) === 0 && (await ver.locator('.verify-tone-passed, .is-passed').count()) === 0 && !text.includes('%'));
  check('旧模型实现异常清单仍为 4 条缺口', (await page.locator('[data-coverage-scope="implementation"] [data-anomaly]').count()) === 4);

  await freshWith(noTests, '#/graph');
  await page.waitForSelector('.coverage-view');
  ver = page.locator('[data-coverage-scope="verification"]');
  text = await cleanText(ver);
  check('no-tests：collected 但整体中性，通过为 0 不着绿色', (await ver.getAttribute('data-verification-state')) === 'collected' && (await ver.locator('[data-overall-verification-status]').getAttribute('data-overall-verification-status')) === 'no-tests' && (await ver.locator('[data-verify-stat="passed"] strong').getAttribute('class')).includes('is-zero') && (await ver.locator('.verify-tone-passed, .is-passed').count()) === 0);
  check('no-tests 说明用例未映射到需求，不计为通过', text.includes('无映射用例') && text.includes('不算通过'));
});

await scenario('11 · 证据报告：验证摘要/独立 CSV，20 列原矩阵保持不变', async () => {
  await freshWith(collected, '#/assurance');
  await page.waitForSelector('.report-view');
  const sec = page.locator('[data-report-verification]');
  let text = await cleanText(sec);
  check('报告含独立 CI 验证摘要区（collected）', (await sec.count()) === 1 && (await sec.getAttribute('data-verification-state')) === 'collected' && text.includes('CI 验证结果（独立口径）'));
  check('报告验证摘要：整体 failed、映射/通过/失败/待验证统计与信任边界', (await sec.locator('[data-overall-verification-status]').getAttribute('data-overall-verification-status')) === 'failed' && text.includes('映射需求') && text.includes('通过') && text.includes('失败') && text.includes('待验证') && text.includes('未映射') && text.includes('CI 自报结果') && text.includes('非 TQL-5'));
  check('报告验证摘要显示运行来源/工作流/短提交/报告摘要哈希', text.includes('ci-self-report') && text.includes('self-ci') && text.includes('1234567890…345678') && text.includes('报告摘要') && text.includes('aaaaaaaaaaaa…aaaaaaaa'));
  check('需关注表仅含失败/待验证需求（REQ-2/3/4/6），不含通过与未映射', JSON.stringify(await sec.locator('[data-report-verification-row]').evaluateAll((els) => els.map((el) => el.getAttribute('data-report-verification-row')))) === JSON.stringify(['REQ-2', 'REQ-6', 'REQ-3', 'REQ-4']));
  check('需关注表预览包含失败/跳过/错误/未运行用例标识与状态', text.includes('t-fail-1') && text.includes('t-skip-1') && text.includes('错误') && text.includes('未运行') && text.includes('已跳过'));

  const matrixDl = page.waitForEvent('download');
  await page.locator('[data-action="export-csv"]').click();
  const matrixDown = await matrixDl;
  const matrixRows = parseCsv(fs.readFileSync(await matrixDown.path(), 'utf8'));
  check('原追溯矩阵仍为 20 列兼容表头', JSON.stringify(matrixRows[0]) === JSON.stringify(MATRIX_HEADER), `${matrixRows[0].length} cols`);
  check('原矩阵仍按模型产生 6 行需求锚点/缺口记录', matrixRows.length === 7 && matrixRows.slice(1).every((row) => row.length === 20) && matrixRows.filter((row) => row[18] === 'VALID_ANCHOR').length === 2 && matrixRows.filter((row) => row[18] === 'GAP_NO_CODE_ANCHOR').length === 4);
  check('原矩阵不含验证用例列/CI 验证数据（独立附件）', !matrixRows[0].some((cell) => cell.includes('verification')) && !matrixRows.flat().some((cell) => cell === 't-fail-1'));

  const verDl = page.waitForEvent('download');
  await page.locator('[data-action="export-verification-csv"]').click();
  const verDown = await verDl;
  const verRows = parseCsv(fs.readFileSync(await verDown.path(), 'utf8'));
  // Adapter contract: message is bounded as slice(0, 600) + one ellipsis suffix (≤601
  // UTF-16 code units). The fixture message starts with '=' to exercise the spreadsheet
  // formula-injection guard, which prepends one apostrophe, so the parsed CSV cell is
  // at most 602 units and begins with "'=cmd". Keep bounded-message source/digest stable.
  check(
    '报告导出独立验证 CSV：9 列、7 条记录、含消息有界截断说明（≤601 消息字符 + 公式防护前缀）',
    /_ci-verification\.csv$/.test(verDown.suggestedFilename()) &&
      JSON.stringify(verRows[0]) === JSON.stringify(VERIFICATION_HEADER) &&
      verRows.length === 8 &&
      verRows.some((row) => row[0] === 'REQ-2' && row[3] === 't-fail-1' && row[5] === 'failed' && row[7].startsWith("'=cmd") && row[7].length <= 602 && row[7].endsWith('…')) &&
      verRows.some((row) => row[0] === 'REQ-5' && row[2] === 'unmapped') &&
      verRows.slice(1).every((row) => row[8].includes('CI self-reported')),
  );
});

await scenario('12 · 证据报告：旧模型/无映射为中性未采集，不提供验证 CSV', async () => {
  await freshWith(oldModel, '#/assurance');
  await page.waitForSelector('.report-view');
  let sec = page.locator('[data-report-verification]');
  let text = await cleanText(sec);
  check('旧模型报告验证区为未采集，不显示通过色/关注行', (await sec.getAttribute('data-verification-state')) === 'not-collected' && text.includes('未采集 CI 验证结果') && (await sec.locator('.verify-tone-passed, .is-passed').count()) === 0 && (await sec.locator('[data-report-verification-row]').count()) === 0 && !text.includes('0%'));
  check('未采集时禁用 CI 验证 CSV 导出，原 20 列矩阵导出仍可用', (await page.locator('[data-action="export-verification-csv"]').isDisabled()) && !(await page.locator('[data-action="export-csv"]').isDisabled()));

  await freshWith(noTests, '#/assurance');
  await page.waitForSelector('.report-view');
  sec = page.locator('[data-report-verification]');
  text = await cleanText(sec);
  check('no-tests 报告已采集但无映射：整体中性，无通过色，说明不计通过', (await sec.getAttribute('data-verification-state')) === 'collected' && (await sec.locator('[data-overall-verification-status]').getAttribute('data-overall-verification-status')) === 'no-tests' && (await sec.locator('.verify-tone-passed, .is-passed').count()) === 0 && text.includes('没有映射到需求的用例') && text.includes('不计为通过') && !text.includes('0%'));
});

await scenario('13 · 旧 ADM onboarding 参考页：明确非默认、不读取当前自管理数据', async () => {
  await freshWith(collected);
  await page.locator('.import-trigger').click();
  await page.waitForSelector('.import-view');
  const banner = page.locator('.import-legacy-banner');
  const text = await cleanText(banner);
  check('旧 ADM 入口带非默认参考横幅并声明不读取当前项目数据', (await banner.count()) === 1 && text.includes('非默认') && text.includes('不读取当前项目数据') && text.includes('旧 ADM'));
  check('旧 ADM 页面标题/来源栏/页脚均标注参考非默认', (await page.locator('.import-heading h1').innerText()).includes('旧 ADM 参考') && (await cleanText(page.locator('.import-page-foot'))).includes('非默认') && (await page.locator('.import-legacy-tag').count()) === 1);
  check('旧 ADM 仍为原有三预设参考夹具（回归参考保留，非删除）', (await page.locator('.import-preset-card').count()) === 3 && (await cleanText(page.locator('.import-helper-line'))).includes('非默认'));
  await page.locator('.import-back-overview').click();
  await page.waitForSelector('.overview-view');
  check('可从旧参考返回自管理总览', await page.locator('[data-verification-card]').isVisible());
});

await scenario('14 · 控制台与语义健康', async () => {
  check('全流程无 console error / pageerror', consoleErrors.length === 0, JSON.stringify(consoleErrors.slice(0, 3)));
  await freshWith(collected);
  const semantics = await page.evaluate(() => ({
    lang: document.documentElement.lang,
    h1: document.querySelectorAll('h1').length,
    unnamedButtons: [...document.querySelectorAll('button')].filter((b) => !(b.innerText.trim() || b.getAttribute('aria-label') || b.getAttribute('title'))).length,
    unlabeledInputs: [...document.querySelectorAll('input')].filter((i) => !(i.getAttribute('aria-label') || i.closest('label'))).length,
    verificationAria: document.querySelectorAll('[data-verification-card]').length,
  }));
  check('中文 lang、单一 h1、按钮/输入均有可访问名称', semantics.lang === 'zh-CN' && semantics.h1 === 1 && semantics.unnamedButtons === 0 && semantics.unlabeledInputs === 0, JSON.stringify(semantics));
});

await browser.close();
server.close();

const passed = results.filter((result) => result.pass).length;
const summary = {
  generatedAt: new Date().toISOString(),
  suite: 'self-managed + CI verification baseline',
  baseUrl: BASE,
  executable: executablePath,
  total: results.length,
  passed,
  failed: results.length - passed,
  consoleErrors: consoleErrors.length,
};
fs.writeFileSync(path.join(artifacts, 'qa-report.json'), JSON.stringify({ ...summary, results }, null, 2));
fs.writeFileSync(path.join(artifacts, 'qa-summary.json'), JSON.stringify(summary, null, 2));
console.log(`\n${passed}/${results.length} checks passed; failed=${results.length - passed}; consoleErrors=${consoleErrors.length}`);
if (results.length === 0) {
  console.error('No checks ran (check QA_FILTER).');
  process.exitCode = 1;
} else if (results.length !== passed) {
  process.exitCode = 1;
}
