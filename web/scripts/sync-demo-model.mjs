#!/usr/bin/env node
/**
 * Refresh web/public/trace-model.json from the engine's final synthetic demo output.
 * Run only when you intend to restore the synthetic demo fixture; real integrations
 * should replace web/public/trace-model.json with their own verified model.
 */
import { copyFileSync, existsSync, mkdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const webRoot = join(dirname(fileURLToPath(import.meta.url)), '..');
const repoRoot = join(webRoot, '..');
const source = join(repoRoot, 'engine', 'build', 'demo', 'trace-model.json');
const target = join(webRoot, 'public', 'trace-model.json');
if (!existsSync(source)) {
  console.error(`[sync-demo] engine demo model not found: ${source}\n            Build the engine demo first, or keep the existing public/trace-model.json.`);
  process.exit(1);
}
const model = JSON.parse(readFileSync(source, 'utf8'));
if (model.schemaVersion !== 'traceweave/v1' || !Array.isArray(model.requirements)) {
  console.error('[sync-demo] source is not a traceweave/v1 model; refusing to overwrite.');
  process.exit(1);
}
mkdirSync(dirname(target), { recursive: true });
copyFileSync(source, target);
console.log(`[sync-demo] copied engine demo model → ${target}\n            stats: ${JSON.stringify(model.stats)} · demo=${model.demo === true}`);
