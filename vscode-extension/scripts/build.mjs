import { build } from 'esbuild';
import { existsSync, mkdirSync, rmSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
process.chdir(root);
const testsOnly = process.argv.includes('--tests-only');
const skipTests = process.argv.includes('--no-tests');

if (!testsOnly) {
  mkdirSync('dist', { recursive: true });
  await build({
    entryPoints: ['src/extension.ts'],
    outfile: 'dist/extension.js',
    bundle: true,
    platform: 'node',
    format: 'cjs',
    target: 'node18',
    external: ['vscode'],
    sourcemap: false,
    minify: false,
    legalComments: 'none',
    logLevel: 'info',
  });
}

if (!skipTests) {
  rmSync('dist/test', { recursive: true, force: true });
  mkdirSync('dist/test', { recursive: true });
  const common = {
    bundle: true,
    platform: 'node',
    format: 'cjs',
    target: 'node20',
    external: ['vscode'],
    sourcemap: false,
    logLevel: 'info',
  };
  if (existsSync('test/unit/suite.ts')) {
    await build({ ...common, entryPoints: ['test/unit/suite.ts'], outfile: 'dist/test/unit.test.js' });
  }
  if (existsSync('test/integration/suite.ts')) {
    await build({ ...common, entryPoints: ['test/integration/suite.ts'], outfile: 'dist/test/integration.js' });
  }
}
console.log(testsOnly ? 'built tests' : 'built dist/extension.js');
