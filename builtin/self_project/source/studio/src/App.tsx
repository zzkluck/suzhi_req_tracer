import { useCallback, useEffect, useRef, useState } from 'react';
import type { ImportSession, StudioTarget, ToastMessage, TraceModel, ViewId } from './types';
import {
  defaultStudioTarget,
  hasKnowableRequirementId,
  loadSnapshot,
  triggerCsvDownload,
} from './data/model';
import { loadImportSession, saveImportSession } from './data/session';
import { Header } from './components/Header';
import { Icon } from './components/Icons';
import { CommandPalette } from './components/CommandPalette';
import { Overview } from './views/Overview';
import { Studio } from './views/Studio';
import { Coverage } from './views/Coverage';
import { EvidenceReport } from './views/EvidenceReport';
import { ProjectImport } from './views/ProjectImport';
import { Lineage, type LineageIntent } from './views/Lineage';

type CoverageFilter = 'all' | 'gap' | 'orphan';

interface AppRoute {
  view: ViewId;
  target?: StudioTarget;
  lineageId?: string;
}

const ROUTE_VIEWS = new Set<ViewId>(['overview', 'studio', 'graph', 'gaps', 'assurance', 'import', 'lineage']);

function safeDecode(value: string): string {
  try {
    return decodeURIComponent(value);
  } catch {
    return '';
  }
}

/** Encode the visible view (and reading position) into a refreshable, shareable hash. */
function routeToHash(route: AppRoute): string {
  if (route.view === 'studio' && route.target) {
    const uid = route.target.locationUid ? `/${encodeURIComponent(route.target.locationUid)}` : '';
    return `#/studio/${encodeURIComponent(route.target.requirementId)}${uid}`;
  }
  if (route.view === 'lineage' && route.lineageId) return `#/lineage/${encodeURIComponent(route.lineageId)}`;
  return `#/${route.view}`;
}

function readRouteFromLocation(): AppRoute {
  const raw = window.location.hash.replace(/^#\/?/, '').split('?')[0];
  if (!raw) return { view: 'overview' };
  const segments = raw.split('/').map(safeDecode);
  const view = segments[0] as ViewId;
  if (!ROUTE_VIEWS.has(view)) return { view: 'overview' };
  if (view === 'studio') {
    const requirementId = segments[1] ?? '';
    const locationUid = segments[2] ?? '';
    if (/^[A-Za-z0-9_-]{1,64}$/.test(requirementId)) {
      return { view, target: { requirementId, ...(locationUid && /^[A-Za-z0-9_-]{1,64}$/.test(locationUid) ? { locationUid } : {}) } };
    }
    return { view };
  }
  if (view === 'lineage') {
    const lineageId = segments[1] ?? '';
    if (/^[A-Za-z0-9_.:-]{1,400}$/.test(lineageId)) return { view, lineageId };
  }
  return { view };
}

export function App() {
  const [model, setModel] = useState<TraceModel | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [bootWarning, setBootWarning] = useState<string | null>(null);
  const [initialRoute] = useState<AppRoute>(() => readRouteFromLocation());
  const [view, setView] = useState<ViewId>(initialRoute.view);
  const [target, setTarget] = useState<StudioTarget | null>(initialRoute.target ?? null);
  const [importSession, setImportSession] = useState<ImportSession>(() => loadImportSession());
  const [coverageIntent, setCoverageIntent] = useState<{ filter: CoverageFilter; focusId?: string }>({
    filter: 'all',
  });
  const [lineageIntent, setLineageIntent] = useState<LineageIntent | null>(
    initialRoute.view === 'lineage' && initialRoute.lineageId ? { id: initialRoute.lineageId, nonce: 0 } : null,
  );
  const [commandOpen, setCommandOpen] = useState(false);
  const [toasts, setToasts] = useState<ToastMessage[]>([]);
  const toastId = useRef(0);

  const notify = useCallback(
    (title: string, detail?: string, tone: ToastMessage['tone'] = 'info') => {
      const id = ++toastId.current;
      setToasts((previous) => [...previous.slice(-2), { id, title, detail, tone }]);
      window.setTimeout(
        () => setToasts((previous) => previous.filter((toast) => toast.id !== id)),
        tone === 'danger' ? 4600 : 3600,
      );
    },
    [],
  );

  useEffect(() => {
    let alive = true;
    loadSnapshot()
      .then((snapshot) => {
        if (!alive) return;
        setModel(snapshot.model);
        if (snapshot.warning) setBootWarning(snapshot.warning);
      })
      .catch((reason: unknown) => {
        if (alive) setLoadError(reason instanceof Error ? reason.message : String(reason));
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (bootWarning) notify('已载入内嵌快照', bootWarning, 'warning');
  }, [bootWarning, notify]);

  // Derive the workbench target from the loaded model: keep an explicit hash/
  // route target that exists in this snapshot, otherwise use a stable dynamic
  // default (legacy demo SSY-LLR-003 only when that row actually exists).
  useEffect(() => {
    if (!model) return;
    setTarget((previous) => {
      if (previous && hasKnowableRequirementId(model, previous.requirementId)) return previous;
      return defaultStudioTarget(model);
    });
  }, [model]);

  useEffect(() => {
    saveImportSession(importSession);
  }, [importSession]);

  const updateImportSession = useCallback((updater: (previous: ImportSession) => ImportSession) => {
    setImportSession((previous) => updater(previous));
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setCommandOpen((value) => !value);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const writeRoute = useCallback((route: AppRoute, mode: 'push' | 'replace' = 'push') => {
    const hash = routeToHash(route);
    if (window.location.hash === hash) return;
    try {
      if (mode === 'replace') window.history.replaceState(null, '', hash);
      else window.history.pushState(null, '', hash);
    } catch {
      window.location.hash = hash;
    }
  }, []);

  const applyRoute = useCallback((route: AppRoute) => {
    if (route.view === 'graph' || route.view === 'gaps') setCoverageIntent({ filter: 'all' });
    if (route.view === 'lineage') setLineageIntent(route.lineageId ? { id: route.lineageId, nonce: Date.now() } : null);
    if (route.view === 'studio' && route.target) setTarget(route.target);
    setView(route.view);
  }, []);

  // Browser Back/Forward moves between in-app views / requirements instead of
  // leaving the tool. A refresh restores view, selected requirement and anchor.
  useEffect(() => {
    if (!/^#\/(overview|studio|lineage|graph|gaps|assurance|import)(\/|$)/.test(window.location.hash)) {
      writeRoute({ view: initialRoute.view, target: initialRoute.target }, 'replace');
    }
    const onHistory = () => applyRoute(readRouteFromLocation());
    window.addEventListener('popstate', onHistory);
    window.addEventListener('hashchange', onHistory);
    return () => {
      window.removeEventListener('popstate', onHistory);
      window.removeEventListener('hashchange', onHistory);
    };
  }, [applyRoute, initialRoute, writeRoute]);

  const navigate = useCallback((next: ViewId) => {
    if (next === 'graph' || next === 'gaps') setCoverageIntent({ filter: 'all' });
    if (next === 'lineage') setLineageIntent(null);
    setView(next);
    writeRoute({ view: next, target: next === 'studio' ? target ?? undefined : undefined });
  }, [target, writeRoute]);

  const openLineage = useCallback((id?: string) => {
    const validId = typeof id === 'string' && /^[A-Za-z0-9_.:-]{1,400}$/.test(id)
      ? id
      : undefined;
    setLineageIntent({ id: validId, nonce: Date.now() });
    setView('lineage');
    writeRoute({ view: 'lineage', lineageId: validId });
  }, [writeRoute]);

  const openRequirement = useCallback((requirementId: string, locationUid?: string) => {
    const nextTarget: StudioTarget = { requirementId, ...(locationUid ? { locationUid } : {}) };
    setTarget(nextTarget);
    setView('studio');
    writeRoute({ view: 'studio', target: nextTarget });
  }, [writeRoute]);

  // Anchor / token clicks inside Studio replace the current history entry, so
  // refresh keeps the exact requirement + anchor without polluting Back.
  const updateStudioTarget = useCallback((next: StudioTarget) => {
    setTarget(next);
    if (window.location.hash.startsWith('#/studio')) writeRoute({ view: 'studio', target: next }, 'replace');
  }, [writeRoute]);

  const openCoverage = useCallback((filter: CoverageFilter = 'all', focusId?: string) => {
    setCoverageIntent({ filter, focusId });
    setView('graph');
    writeRoute({ view: 'graph' });
  }, [writeRoute]);

  const exportMatrix = useCallback(() => {
    if (!model) return;
    const filename = triggerCsvDownload(model);
    const rows = model.stats.validLocations + model.stats.gaps + model.stats.orphanReferences;
    notify('追溯矩阵已导出', `${filename} · ${rows} 行记录（含缺口与孤立引用）`, 'success');
  }, [model, notify]);

  const printFromPalette = useCallback(() => {
    navigate('assurance');
    window.setTimeout(() => window.print(), 280);
  }, [navigate]);

  if (loadError) {
    return (
      <div className="boot-screen">
        <div className="boot-card" role="alert">
          <span className="boot-error-code">读取失败</span>
          <h1>无法读取本地快照</h1>
          <p>{loadError}</p>
          <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>
            重新读取
          </button>
        </div>
      </div>
    );
  }

  if (!model) {
    return (
      <div className="boot-screen" role="status" aria-live="polite">
        <div className="boot-card boot-loading">
          <span className="boot-error-code">SSY TraceWeave 溯织</span>
          <h1>正在读取本地快照…</h1>
          <div className="boot-progress" aria-hidden="true"><i /></div>
          <p>校验 trace-model.json 的结构与来源摘要。</p>
        </div>
      </div>
    );
  }

  return (
    <div className={`app-shell ${model.demo === true ? 'is-demo' : 'is-real'}`}>
      <Header model={model} view={view} onNavigate={navigate} onOpenCommand={() => setCommandOpen(true)} />

      {view === 'overview' && (
        <Overview
          model={model}
          onNavigate={navigate}
          onOpenRequirement={openRequirement}
          onOpenCoverage={openCoverage}
          onNotify={notify}
        />
      )}
      {view === 'studio' && target && (
        <Studio
          model={model}
          target={target}
          onTargetChange={updateStudioTarget}
          onOpenLineage={openLineage}
          onOpenGaps={() => {
            const current = model.codeLocations.find((location) => location.uid === target.locationUid);
            openCoverage('gap', current?.requirementId ?? target.requirementId);
          }}
          onNotify={notify}
        />
      )}
      {view === 'studio' && !target && (
        <main className="view studio-view" data-view="studio" data-empty="true">
          <div className="overview-card" role="status" style={{ margin: '48px auto', maxWidth: 600, padding: 28 }}>
            <h1>追溯工作台</h1>
            <h2>当前项目快照没有可展示的需求</h2>
            <p>项目的模型已加载，但快照中没有需求条目（<code>requirements: []</code>）。请先导入需求快照并生成证据模型，再回到追溯工作台。</p>
          </div>
        </main>
      )}
      {(view === 'graph' || view === 'gaps') && (
        <Coverage
          model={model}
          initialFilter={coverageIntent.filter}
          focusId={coverageIntent.focusId}
          onOpenRequirement={openRequirement}
          onNavigate={navigate}
          onNotify={notify}
        />
      )}
      {view === 'assurance' && <EvidenceReport model={model} onNotify={notify} />}
      {view === 'import' && (
        <ProjectImport
          onOpenRequirement={openRequirement}
          onNavigate={navigate}
          onNotify={notify}
          session={importSession}
          onSessionChange={updateImportSession}
        />
      )}
      {view === 'lineage' && (
        <Lineage
          intent={lineageIntent}
          demo={model.demo === true}
          onOpenRequirement={openRequirement}
          onNavigate={navigate}
        />
      )}

      <CommandPalette
        open={commandOpen}
        model={model}
        onClose={() => setCommandOpen(false)}
        onNavigate={navigate}
        onOpenRequirement={openRequirement}
        onExport={exportMatrix}
        onPrint={printFromPalette}
      />

      <div className="toast-region" role="status" aria-live="polite" aria-atomic="false">
        {toasts.map((toast) => (
          <div key={toast.id} className={`toast toast-${toast.tone ?? 'info'}`}>
            <span className="toast-icon">
              <Icon
                name={toast.tone === 'success' ? 'check' : toast.tone === 'danger' || toast.tone === 'warning' ? 'warning' : 'info'}
                size={16}
              />
            </span>
            <div className="toast-copy">
              <strong>{toast.title}</strong>
              {toast.detail && <span>{toast.detail}</span>}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
