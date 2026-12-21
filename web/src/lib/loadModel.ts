import { useCallback, useEffect, useState } from 'react';
import embeddedFixture from '../../public/trace-model.json';
import { normalizeModel, type TraceModel } from './model';

export type ModelOrigin = 'remote' | 'embedded';

export interface LoadedModel {
  status: 'loading' | 'ready' | 'error';
  model: TraceModel | null;
  origin: ModelOrigin | null;
  notice: string | null;
  error: string | null;
  reload: () => void;
}

const REMOTE_URL = (() => {
  try {
    return new URL('trace-model.json', document.baseURI).toString();
  } catch {
    return './trace-model.json';
  }
})();

/**
 * Load ./trace-model.json at runtime. Static HTTP servers serve it next to the
 * inlined index.html and it can be replaced without rebuilding the app. When
 * the file cannot be fetched (file:// double-click, strict CSP, server not
 * serving JSON) we fall back to the embedded copy of the same fixture so the
 * workspace still opens offline. Parse errors are surfaced in a non-blocking
 * notice and also fall back to the embedded copy.
 */
export function useTraceModel(): LoadedModel {
  const [reloadKey, setReloadKey] = useState(0);
  const [state, setState] = useState<Omit<LoadedModel, 'reload'>>({
    status: 'loading',
    model: null,
    origin: null,
    notice: null,
    error: null,
  });

  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 6000);

    const useEmbedded = (notice: string, error: string | null) => {
      try {
        const model = normalizeModel(embeddedFixture as unknown);
        if (!cancelled) {
          setState({ status: 'ready', model, origin: 'embedded', notice, error });
        }
      } catch (err) {
        if (!cancelled) {
          setState({
            status: 'error',
            model: null,
            origin: null,
            notice: null,
            error: `无法读取 trace-model.json，内嵌数据也无法解析：${err instanceof Error ? err.message : String(err)}`,
          });
        }
      }
    };

    (async () => {
      try {
        const response = await fetch(REMOTE_URL, {
          cache: 'no-store',
          signal: controller.signal,
          headers: { Accept: 'application/json' },
        });
        if (!response.ok) throw new Error(`HTTP ${response.status} ${response.statusText}`.trim());
        const text = await response.text();
        let parsed: unknown;
        try {
          parsed = JSON.parse(text);
        } catch {
          throw new Error('trace-model.json 不是有效的 JSON');
        }
        if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
          throw new Error('trace-model.json 顶层必须是对象');
        }
        const model = normalizeModel(parsed);
        if (!cancelled) {
          setState({ status: 'ready', model, origin: 'remote', notice: null, error: null });
        }
      } catch (err) {
        const rawMessage = err instanceof Error ? err.message : String(err);
        const isFileProtocol = window.location.protocol === 'file:';
        const reason = err instanceof DOMException && err.name === 'AbortError' ? '读取超时' : rawMessage;
        const notice = isFileProtocol
          ? '当前以 file:// 直接打开：正在使用内嵌的同版演示数据（SYNTHETIC DEMO · 合成演示数据）。'
          : `未能读取同目录的 trace-model.json（${reason}），当前显示内嵌的合成演示数据。`;
        useEmbedded(notice, null);
      } finally {
        window.clearTimeout(timer);
      }
    })();

    return () => {
      cancelled = true;
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [reloadKey]);

  const reload = useCallback(() => setReloadKey((k) => k + 1), []);
  return { ...state, reload };
}
