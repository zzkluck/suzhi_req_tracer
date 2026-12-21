import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import {
  getSourceBaseDirs,
  getStats,
  loadModelFile,
  parseModelText,
  resolveConfiguredPath,
  resolveSourceFileFromBases,
} from '../../src/model';
import {
  buildCommandUri,
  buildHoverMarkdown,
  buildLinkTooltip,
  classifyCard,
  collectKnownIds,
  findModelIdTokens,
  getOrphanIds,
  getOrphanReferences,
  getRequirementView,
  getRequirementViews,
  jumpLineFor,
  lensLineFor,
  plainSummary,
  toZeroBasedLine,
} from '../../src/presentation';
import { escapeHtml, renderCardHtml, renderErrorHtml, renderOverviewHtml } from '../../src/render';
import type { TraceModel } from '../../src/types';

const ROOT = process.cwd();
const MODEL_FILE = path.join(ROOT, 'demo-workspace', '.traceweave', 'trace-model.json');
const ENGINE_MODEL_FILE = path.resolve(ROOT, '..', 'engine', 'build', 'demo', 'trace-model.json');
const REAL_DIGEST = '2edd708a7bc4b7aea0aecd1a55ba74f431a3bd6403d3f30fe546deb593c1db65';

const loaded = loadModelFile(MODEL_FILE);
if (!loaded.ok) throw new Error(`fixture failed to load: ${loaded.error.message}`);
const model: TraceModel = loaded.model;

function cloneModel(): TraceModel {
  return JSON.parse(JSON.stringify(model)) as TraceModel;
}

test('loads the bundled demo model and matches the engine final model except generatedAt', () => {
  assert.equal(loaded.ok, true);
  if (!loaded.ok) return;
  assert.equal(loaded.model.schemaVersion, 'traceweave/v1');
  assert.equal(loaded.model.demo, true);
  assert.equal(loaded.digest, REAL_DIGEST);
  assert.equal(loaded.bytes, readFileSync(path.join(ROOT, 'demo-workspace', '.traceweave', 'trace-model.json')).byteLength);

  // The bundled demo is an earlier snapshot of the engine's final demo. The
  // only permitted difference is the generation timestamp; everything the
  // viewer reads (schema, project identity, requirements, code locations,
  // issues, gaps, orphans, stats, tool metadata and embedded code contents)
  // must still match exactly, so drift in either fixture fails this test.
  const bundledRaw = JSON.parse(readFileSync(MODEL_FILE, 'utf8')) as Record<string, unknown>;
  const engineRaw = JSON.parse(readFileSync(ENGINE_MODEL_FILE, 'utf8')) as Record<string, unknown>;
  const { generatedAt: bundledGeneratedAt, ...bundledContent } = bundledRaw;
  const { generatedAt: engineGeneratedAt, ...engineContent } = engineRaw;
  for (const [label, generatedAt] of [['bundled', bundledGeneratedAt], ['engine', engineGeneratedAt]] as const) {
    assert.equal(typeof generatedAt, 'string', `${label} model must record generatedAt`);
    assert.ok(Number.isFinite(Date.parse(generatedAt as string)), `${label} generatedAt must be a parseable timestamp`);
  }
  assert.deepEqual(bundledContent, engineContent, 'bundled demo may differ from engine/build/demo/trace-model.json only in generatedAt');

  assert.deepEqual(getStats(loaded.model), {
    requirements: 12,
    covered: 10,
    gaps: 2,
    coveragePct: 83.3,
    validLocations: 14,
    orphanReferences: 1,
    totalAnnotations: 15,
    issues: 1,
  });
  assert.equal(loaded.model.requirements.length, 12);
  assert.equal(loaded.model.codeLocations.length, 15);
});

test('loads via the real file path and returns a sha256 digest of the raw bytes', () => {
  const raw = readFileSync(MODEL_FILE);
  const again = loadModelFile(MODEL_FILE);
  assert.equal(again.ok, true);
  if (!again.ok) return;
  assert.equal(again.digest, createHash('sha256').update(raw).digest('hex'));
  assert.equal(again.filePath, MODEL_FILE);
});

test('derives linked, gap and orphan sets from the model, not hardcoded IDs', () => {
  const views = getRequirementViews(model);
  assert.equal(views.length, 12);
  assert.equal(views.filter((view) => view.state === 'linked').length, 10);
  assert.deepEqual(views.filter((view) => view.state === 'gap').map((view) => view.requirement.id), ['SSY-LLR-008', 'SSY-LLR-009']);
  assert.deepEqual(getOrphanIds(model), ['SSY-LLR-099']);
  assert.equal(classifyCard(model, 'SSY-LLR-001'), 'linked');
  assert.equal(classifyCard(model, 'SSY-LLR-008'), 'gap');
  assert.equal(classifyCard(model, 'SSY-LLR-099'), 'orphan');
  assert.equal(classifyCard(model, 'NOT-IN-MODEL'), 'unknown');
  assert.equal(getRequirementView(model, 'SSY-LLR-001')?.locations.length, 1);
  assert.equal(getRequirementView(model, 'SSY-LLR-005')?.locations.length, 2);
});

test('a different model with different IDs works without demo-specific branching', () => {
  const custom = cloneModel();
  custom.demo = false;
  custom.requirements = [{ id: 'CUSTOM-REQ-7', title: '自定义需求', text: '自定义正文\n第二行' }];
  custom.codeLocations = [{
    uid: 'u-1', requirementId: 'CUSTOM-REQ-7', file: 'src/custom.c', symbol: 'custom_fn', signature: 'void custom_fn(void)',
    anchorLine: 3, commentStartLine: 1, commentEndLine: 2, endLine: 4, tagLine: 2, tag: '@satisfies', rawValue: 'CUSTOM-REQ-7', evidence: '@satisfies CUSTOM-REQ-7', status: 'linked',
  }];
  custom.gaps = []; custom.orphans = []; custom.issues = []; custom.stats = undefined;
  assert.equal(classifyCard(custom, 'CUSTOM-REQ-7'), 'linked');
  assert.equal(classifyCard(custom, 'SSY-LLR-099'), 'unknown');
  assert.deepEqual(getStats(custom).covered, 1);
  assert.deepEqual(getStats(custom).gaps, 0);
  assert.equal(getStats(custom).coveragePct, 100);
  const html = renderCardHtml(custom, 'CUSTOM-REQ-7', { nonce: 'n' });
  assert.match(html, /CUSTOM-REQ-7/);
  assert.match(html, /自定义正文\n第二行/);
  assert.doesNotMatch(html, /合成演示数据/);
});

test('1-based model lines convert to 0-based editor lines with bounds checks', () => {
  assert.equal(toZeroBasedLine(1), 0);
  assert.equal(toZeroBasedLine(24), 23);
  assert.equal(toZeroBasedLine(-5), 0);
  assert.equal(toZeroBasedLine(Number.NaN), 0);
  assert.equal(lensLineFor(24, 155), 23);
  assert.equal(lensLineFor(0, 155), null);
  assert.equal(lensLineFor(156, 155), null);
  const loc = getRequirementView(model, 'SSY-LLR-001')?.locations[0];
  assert.ok(loc);
  if (!loc) return;
  assert.equal(loc.tagLine, 24);
  assert.equal(loc.anchorLine, 26);
  assert.equal(lensLineFor(loc.tagLine, 156), 23);
  assert.equal(jumpLineFor(loc, 156), 25);
  assert.equal(model.codeContents['src/adm_input.c']?.split('\n')[23], ' * @satisfies SSY-LLR-001');
  assert.equal(model.codeContents['src/adm_input.c']?.split('\n')[25], 'bool adm_timestamp_is_fresh(uint32_t now_ms, uint32_t sample_ms)');
});

test('multi-ID annotation lines retain one location per tag', () => {
  const atLine91 = model.codeLocations.filter((loc) => loc.file === 'src/adm_alert.c' && loc.tagLine === 91);
  assert.deepEqual(atLine91.map((loc) => loc.requirementId), ['SSY-LLR-005', 'SSY-LLR-011']);
  assert.equal(new Set(atLine91.map((loc) => loc.uid)).size, 2);
  assert.equal(model.codeContents['src/adm_alert.c']?.split('\n')[90], ' * @satisfies SSY-LLR-005, SSY-LLR-011');
  const spans = findModelIdTokens(model.codeContents['src/adm_alert.c']?.split('\n')[90] ?? '', collectKnownIds(model));
  assert.deepEqual(spans.map((span) => span.id), ['SSY-LLR-005', 'SSY-LLR-011']);
  const text = model.codeContents['src/adm_alert.c']?.split('\n')[90] ?? '';
  for (const span of spans) assert.equal(text.slice(span.start, span.end), span.id);
});

test('token scanner recognizes orphan and ordinary IDs, ignores unknown or partial matches', () => {
  const ids = collectKnownIds(model);
  const italic = model.codeContents['src/adm_health.c']?.split('\n')[41] ?? '';
  assert.deepEqual(findModelIdTokens(italic, ids).map((span) => span.id), ['SSY-LLR-099']);
  assert.deepEqual(findModelIdTokens('@satisfies SSY-LLR-001', ids).map((span) => span.id), ['SSY-LLR-001']);
  assert.deepEqual(findModelIdTokens('SSY-LLR-0010 SSY-LLR-01 XXSSY-LLR-001 SSY-LLR-777', ids), []);
  assert.deepEqual(findModelIdTokens('', ids), []);
  assert.deepEqual(findModelIdTokens('SSY-LLR-001', []), []);
  // Two tokens on one line are scanned independently, including the orphan.
  assert.deepEqual(findModelIdTokens('@satisfies SSY-LLR-001, SSY-LLR-099', ids).map((span) => span.id), ['SSY-LLR-001', 'SSY-LLR-099']);
});

test('orphan references expose location, symbol and evidence from the model', () => {
  const refs = getOrphanReferences(model, 'SSY-LLR-099');
  assert.equal(refs.length, 1);
  assert.equal(refs[0]?.file, 'src/adm_health.c');
  assert.equal(refs[0]?.line, 42);
  assert.equal(refs[0]?.symbol, 'adm_fault_count_clear');
  assert.equal(refs[0]?.location?.uid, 'loc-0010');
  assert.equal(getOrphanReferences(model, 'SSY-LLR-001').length, 0);
});

test('command URIs encode the requirement ID and tooltips/hover reflect relation', () => {
  const uri = buildCommandUri('SSY-LLR-001');
  assert.ok(uri.startsWith('command:traceweave.openRequirement?'));
  const args = JSON.parse(decodeURIComponent(uri.slice(uri.indexOf('?') + 1))) as string[];
  assert.deepEqual(args, ['SSY-LLR-001']);
  assert.match(buildLinkTooltip(model, 'SSY-LLR-001'), /采样时间戳新鲜度判定/);
  assert.match(buildLinkTooltip(model, 'SSY-LLR-099'), /孤立引用/);
  const linkedHover = buildHoverMarkdown(model, 'SSY-LLR-001');
  assert.match(linkedHover, /采样时间戳新鲜度判定/);
  assert.match(linkedHover, /已锚定/);
  assert.match(linkedHover, /合成演示/);
  assert.match(linkedHover, /ADM 对每个采样执行/);
  const orphanHover = buildHoverMarkdown(model, 'SSY-LLR-099');
  assert.match(orphanHover, /孤立引用/);
  assert.match(orphanHover, /未找到对应需求/);
  assert.match(orphanHover, /src\/adm_health\.c:42/);
});

test('missing, unreadable and malformed model files return clear typed errors without throwing', () => {
  const missing = loadModelFile('/tmp/traceweave-no-such-model-8fb2c0.json');
  assert.equal(missing.ok, false);
  if (!missing.ok) {
    assert.equal(missing.error.code, 'missing');
    assert.match(missing.error.message, /找不到模型文件/);
    assert.match(missing.error.message, /traceweave\.modelPath/);
  }
  const empty = loadModelFile(undefined);
  assert.equal(empty.ok, false);
  if (!empty.ok) {
    assert.equal(empty.error.code, 'missing');
    assert.match(empty.error.message, /未找到模型文件/);
  }
  const dir = mkdtempSync(path.join(os.tmpdir(), 'tw-shell-dir-'));
  const unreadable = loadModelFile(dir);
  assert.equal(unreadable.ok, false);
  if (!unreadable.ok) assert.equal(unreadable.error.code, 'unreadable');
});

test('broken JSON yields invalid-json with parser detail and no exception', () => {
  const result = parseModelText('{ "schemaVersion": "traceweave/v1", "requirements": [');
  assert.equal(result.ok, false);
  if (!result.ok) {
    assert.equal(result.error.code, 'invalid-json');
    assert.match(result.error.message, /无法解析 trace-model\.json/);
    assert.match(result.error.message, /JSON 格式损坏或不完整/);
    assert.ok(result.error.detail && result.error.detail.length > 0);
  }
});

test('unsupported schema versions are rejected with the supported version named', () => {
  const future = parseModelText(JSON.stringify({ schemaVersion: 'traceweave/v2', requirements: [], codeLocations: [] }));
  assert.equal(future.ok, false);
  if (!future.ok) {
    assert.equal(future.error.code, 'unsupported-schema');
    assert.match(future.error.message, /traceweave\/v2/);
    assert.match(future.error.message, /traceweave\/v1/);
  }
  const absent = parseModelText(JSON.stringify({ requirements: [], codeLocations: [] }));
  assert.equal(absent.ok, false);
  if (!absent.ok) assert.equal(absent.error.code, 'unsupported-schema');
});

test('structurally invalid models are rejected clearly (wrong top-level, arrays, lines)', () => {
  for (const bad of ['null', '[]', '"text"', '42']) {
    const result = parseModelText(bad);
    assert.equal(result.ok, false);
    if (!result.ok) assert.equal(result.error.code, 'invalid-shape');
  }
  const noReqs = parseModelText(JSON.stringify({ schemaVersion: 'traceweave/v1', requirements: 'x', codeLocations: [] }));
  assert.equal(noReqs.ok, false);
  if (!noReqs.ok) assert.match(noReqs.error.message, /requirements 必须是数组/);
  const badClone = cloneModel();
  (badClone.codeLocations[0] as unknown as { tagLine: unknown }).tagLine = '21';
  const badLine = parseModelText(JSON.stringify(badClone));
  assert.equal(badLine.ok, false);
  if (!badLine.ok) assert.match(badLine.error.message, /tagLine 必须是 ≥ 1 的整数行号/);
  const badText = parseModelText(JSON.stringify({ schemaVersion: 'traceweave/v1', requirements: [{ id: 'X', title: '', text: 't' }], codeLocations: [] }));
  assert.equal(badText.ok, false);
});

test('stats fall back consistently when the optional stats object is absent', () => {
  const noStats = cloneModel();
  noStats.stats = undefined;
  const stats = getStats(noStats);
  assert.equal(stats.requirements, 12);
  assert.equal(stats.covered, 10);
  assert.equal(stats.gaps, 2);
  assert.equal(stats.coveragePct, 83.3);
  assert.equal(stats.orphanReferences, 1);
  assert.equal(stats.totalAnnotations, 15);
  assert.equal(stats.validLocations, 14);
});

test('source path resolution tries explicit root, .traceweave parent, model dir and workspace', () => {
  const demo = path.join(ROOT, 'demo-workspace');
  const bases = getSourceBaseDirs(MODEL_FILE, '', [demo], os.homedir());
  assert.equal(bases[0], demo);
  const explicit = getSourceBaseDirs(MODEL_FILE, 'custom-src', [demo], os.homedir());
  assert.equal(explicit[0], path.join(demo, 'custom-src'));
  const resolved = resolveSourceFileFromBases('src/adm_input.c', bases);
  assert.equal(resolved, path.join(demo, 'src', 'adm_input.c'));
  assert.equal(resolveSourceFileFromBases('src/no-such-file.c', bases), undefined);
  assert.equal(resolveSourceFileFromBases('../outside.c', bases), undefined);
  assert.equal(resolveConfiguredPath('rel/path.json', [demo], os.homedir()), path.join(demo, 'rel', 'path.json'));
  assert.equal(resolveConfiguredPath('~/trace-model.json', [demo], '/home/example'), '/home/example/trace-model.json');
});

test('escapeHtml escapes text and attribute metacharacters', () => {
  assert.equal(escapeHtml('<script>alert("x&y")</script>'), '&lt;script&gt;alert(&quot;x&amp;y&quot;)&lt;/script&gt;');
  assert.equal(escapeHtml(`" onmouseover='x' & <b>`), '&quot; onmouseover=&#39;x&#39; &amp; &lt;b&gt;');
  assert.equal(escapeHtml(undefined), '');
  assert.equal(escapeHtml(0), '0');
});

test('requirement card shows ID, title, full text, source metadata, locations and status note', () => {
  const html = renderCardHtml(model, 'SSY-LLR-001', { nonce: 'fixed-nonce', digest: loaded.ok ? loaded.digest : '' });
  assert.match(html, /SSY-LLR-001/);
  assert.match(html, /采样时间戳新鲜度判定/);
  assert.match(html, /已锚定/);
  assert.ok(html.includes(escapeHtml(model.requirements[0]?.text ?? '__missing__')));
  assert.match(html, /代码实现位置/);
  assert.match(html, /adm_timestamp_is_fresh/);
  assert.match(html, /bool adm_timestamp_is_fresh\(uint32_t now_ms, uint32_t sample_ms\)/);
  assert.match(html, /src\/adm_input\.c/);
  assert.match(html, /@satisfies SSY-LLR-001/);
  assert.match(html, /data-action="reveal" data-uid="loc-0013"/);
  assert.match(html, /DOORS 模块/);
  assert.match(html, /SSY_LowLevelRequirements/);
  assert.match(html, /模块版本[\s\S]*C\.3/);
  assert.match(html, /Absolute Number[\s\S]*1021/);
  assert.match(html, /Object ID[\s\S]*482101/);
  assert.match(html, /来源状态[\s\S]*Approved/);
  assert.match(html, /requirements\/LLR_Snapshot\.doors\.csv:2/);
  assert.match(html, /标注覆盖 ≠ 验证通过/);
  assert.match(html, /合成演示数据/);
  assert.doesNotMatch(html, /需求存在但未找到代码锚点/);
  assert.match(html, /Content-Security-Policy" content="default-src 'none'; style-src 'nonce-fixed-nonce'; script-src 'nonce-fixed-nonce'/);
  assert.doesNotMatch(html, /unsafe-inline|unsafe-eval|https?:\/\//i);
});

test('gap card clearly says the requirement exists but has no code anchor', () => {
  const html = renderCardHtml(model, 'SSY-LLR-008', { nonce: 'n' });
  assert.match(html, /SSY-LLR-008/);
  assert.match(html, /看门狗服务窗口与喂狗要求/);
  assert.match(html, /标注缺口/);
  assert.match(html, /需求存在但未找到代码锚点/);
  assert.match(html, /尚无实现位置/);
  assert.doesNotMatch(html, /data-action="reveal"/);
  assert.equal((html.match(/class="loc-card"/g) ?? []).length, 0);
});

test('orphan card shows unknown/orphan status, reference locations and model issue', () => {
  const html = renderCardHtml(model, 'SSY-LLR-099', { nonce: 'n' });
  assert.match(html, /SSY-LLR-099/);
  assert.match(html, /孤立引用/);
  assert.match(html, /未找到对应需求/);
  assert.match(html, /孤立引用 · 未知标识符 SSY-LLR-099/);
  assert.match(html, /src\/adm_health\.c/);
  assert.match(html, /adm_fault_count_clear/);
  assert.match(html, /data-action="reveal" data-uid="loc-0010"/);
  assert.match(html, /ORPHAN_REFERENCE/);
  assert.match(html, /ISSUE-0001/);
  assert.doesNotMatch(html, /来源状态|DOORS 模块/);
});

test('unknown ID yields a safe explanatory card and escapes its identifier', () => {
  const html = renderCardHtml(model, '<img src=x onerror=alert(1)>', { nonce: 'n' });
  assert.doesNotMatch(html, /<img src=x/);
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.match(html, /模型中没有这个标识符/);
  assert.match(html, /未知标识/);
});

test('model-controlled HTML is escaped in requirement title, text, symbols and metadata', () => {
  const evil = cloneModel();
  evil.demo = false;
  evil.requirements = [{
    id: 'EVIL-001',
    title: '<img src=x onerror=alert(1)>',
    text: '</p><script>alert("xss")</script>\n第二段 & <b>bold</b>',
    source: { kind: 'doors', module: '<svg onload=alert(2)>', status: '" onmouseover="x', file: 'a"><script>alert(3)</script>' },
  }];
  evil.codeLocations = [{
    uid: 'u" onclick="x', requirementId: 'EVIL-001', file: 'x.c', symbol: '<i>sym</i>', signature: '<script>sig</script>',
    anchorLine: 2, commentStartLine: 1, commentEndLine: 1, endLine: 3, tagLine: 1, tag: '@satisfies', rawValue: 'EVIL-001', evidence: '<img src=y onerror=alert(4)>', status: 'linked',
  }];
  const html = renderCardHtml(evil, 'EVIL-001', { nonce: 'n' });
  assert.doesNotMatch(html, /<img src=x/);
  assert.doesNotMatch(html, /<script>alert/);
  assert.doesNotMatch(html, /<svg onload/);
  assert.doesNotMatch(html, /<i>sym<\/i>/);
  assert.doesNotMatch(html, /onmouseover="x"/);
  assert.doesNotMatch(html, /onclick="x"/);
  assert.ok(html.includes('&lt;img src=x onerror=alert(1)&gt;'));
  assert.ok(html.includes('&lt;/p&gt;&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;\n第二段 &amp; &lt;b&gt;bold&lt;/b&gt;'));
  assert.match(html, /&lt;svg onload=alert\(2\)&gt;/);
  // Markdown hover and tooltip also escape model text rather than interpreting HTML.
  const hover = buildHoverMarkdown(evil, 'EVIL-001');
  assert.doesNotMatch(hover, /<img|<script/);
  assert.match(hover, /&lt;img src=x/);
});

test('overview lists all requirements plus orphans, real stats, search and filters', () => {
  const html = renderOverviewHtml(model, { nonce: 'n' });
  for (const req of model.requirements) assert.match(html, new RegExp(req.id));
  assert.match(html, /SSY-LLR-099/);
  assert.match(html, /id="tw-search"/);
  assert.match(html, /data-filter="linked"/);
  assert.match(html, /data-filter="gap"/);
  assert.match(html, /data-filter="orphan"/);
  assert.equal((html.match(/data-action="open" data-kind="linked"/g) ?? []).length, 10);
  assert.equal((html.match(/data-action="open" data-kind="gap"/g) ?? []).length, 2);
  assert.equal((html.match(/data-action="open" data-kind="orphan"/g) ?? []).length, 1);
  assert.match(html, /标注覆盖率 83\.3% · 按需求条数计，≠ 验证通过率/);
  assert.match(html, /max="12" value="10"/);
  assert.match(html, /已锚定需求/);
  assert.match(html, /标注缺口/);
  assert.match(html, /孤立引用/);
  assert.match(html, /合成演示数据/);
  assert.match(html, /id="tw-empty" hidden/);
  assert.match(html, /标注覆盖/);
});

test('error view is readable, escaped and offers reload/settings actions', () => {
  const html = renderErrorHtml({ code: 'invalid-json', path: '/tmp/<bad>&x.json', message: '坏文件 <img src=x onerror=alert(1)>', detail: 'Unexpected token <' }, { nonce: 'n' });
  assert.match(html, /模型暂时不可用/);
  assert.match(html, /data-action="reload"/);
  assert.match(html, /data-action="openSettings"/);
  assert.match(html, /traceweave\.modelPath/);
  assert.match(html, /invalid-json/);
  assert.doesNotMatch(html, /<img src=x/);
  assert.ok(html.includes('坏文件 &lt;img src=x onerror=alert(1)&gt;'));
  assert.match(html, /Unexpected token &lt;/);
  assert.match(html, /<script nonce="n">/); // error-view buttons use the same nonce-protected client
});

test('plainSummary normalizes and truncates Unicode by code point', () => {
  assert.equal(plainSummary('  a\n\tb   c  ', 100), 'a b c');
  assert.equal(plainSummary('一二三四五六', 3), '一二三…');
  assert.equal(plainSummary('😀😀😀', 2), '😀😀…');
});
