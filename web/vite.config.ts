import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { viteSingleFile } from 'vite-plugin-singlefile';

// SSY TraceWeave（溯织）— fully offline, relative-base build.
// The single-file plugin inlines JS/CSS into dist/index.html so that the
// prototype also opens directly from file:// (fetching ./trace-model.json over
// file:// falls back to the embedded copy of the same model). When served over
// a local HTTP server, ./trace-model.json is fetched at runtime and can be
// replaced without rebuilding.
export default defineConfig({
  base: './',
  plugins: [react(), viteSingleFile({ removeViteModuleLoader: true })],
  build: {
    target: 'es2020',
    cssCodeSplit: false,
    assetsInlineLimit: 100_000_000,
    chunkSizeWarningLimit: 4000,
    rollupOptions: { output: { inlineDynamicImports: true } },
  },
  server: { host: '127.0.0.1', port: 5173, strictPort: true },
  preview: { host: '127.0.0.1', port: 4173, strictPort: true },
});
