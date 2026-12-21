import { runTests } from '@vscode/test-electron';
import { existsSync, mkdtempSync, mkdirSync, statSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const candidates = [
  process.env.VSCODE_EXECUTABLE,
  '/tmp/vscode-shell-app/Visual Studio Code.app/Contents/MacOS/Code',
  '/Applications/Visual Studio Code.app/Contents/MacOS/Electron',
].filter(Boolean);
const executable = candidates.find((candidate) => existsSync(candidate));
if (!executable) {
  console.error('No VS Code executable found. Set VSCODE_EXECUTABLE or install VS Code stable; see README.');
  process.exit(2);
}

// The harness running this script may set this so Electron behaves like Node.
// The extension host must be a real Electron GUI process.
delete process.env.ELECTRON_RUN_AS_NODE;
delete process.env.ELECTRON_NO_ATTACH_CONSOLE;

const demoWorkspace = path.join(root, 'demo-workspace');
// macOS limits Unix domain socket paths to ~104 chars. The repository path is
// longer than that, so keep VS Code's profile under a short /tmp prefix.
const profile = mkdtempSync('/tmp/twsv-');
const userDataDir = path.join(profile, 'u');
const extensionsDir = path.join(profile, 'e');
mkdirSync(userDataDir);
mkdirSync(extensionsDir);
console.log(`[tw-shell runner] root=${root}`);
console.log(`[tw-shell runner] vscodeExecutablePath=${executable} (${statSync(executable).size} bytes)`);
console.log(`[tw-shell runner] demoWorkspace=${demoWorkspace}`);

try {
  const code = await runTests({
    vscodeExecutablePath: executable,
    extensionDevelopmentPath: root,
    extensionTestsPath: path.join(root, 'dist', 'test', 'integration.js'),
    launchArgs: [
      demoWorkspace,
      `--user-data-dir=${userDataDir}`,
      `--extensions-dir=${extensionsDir}`,
      '--disable-extensions',
      '--disable-gpu',
      '--disable-updates',
      '--skip-welcome',
      '--skip-release-notes',
      '--disable-workspace-trust',
    ],
    extensionTestsEnv: {
      TW_SHELL_ROOT: root,
    },
  });
  console.log(`[tw-shell runner] runTests exit code=${code}`);
  process.exit(typeof code === 'number' ? code : 0);
} catch (error) {
  console.error('[tw-shell runner] FAILED', error);
  process.exit(1);
}
