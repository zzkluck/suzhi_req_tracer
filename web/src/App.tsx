import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { BrandMark, Icon, type IconName } from './components/Icon';
import { CommandPalette, type PaletteCommand } from './components/CommandPalette';
import { Sidebar } from './components/Sidebar';
import { ToastStack, type ToastItem } from './components/ToastStack';
import { Topbar } from './components/Topbar';
import {
  exportAuditPackage,
  exportTraceMatrixCsv,
  loadTriageFromStorage,
  saveTriageToStorage,
} from './lib/export';
import { useTraceModel } from './lib/loadModel';
import { buildIndex, type ModelIndex } from './lib/model';
import { NAV_ITEMS } from './lib/nav';
import { dispositionMeta, type Disposition } from './lib/triage';
import {
  WorkspaceContext,
  type GraphFocus,
  type RadarFocus,
  type StudioFocus,
  type ToastInput,
  type ToastTone,
  type ViewId,
  type WorkspaceContextValue,
} from './state/workspace';
import { EvidenceView } from './views/EvidenceView';
import { GraphView } from './views/GraphView';
import { OverviewView } from './views/OverviewView';
import { RadarView } from './views/RadarView';
import { StudioView } from './views/StudioView';

export default function App() {
  const loaded = useTraceModel();
  const { model, origin, notice, error: loadError, reload } = loaded;
  // index is derived from model; keep the null check local so hooks below are unconditional.
  const builtIndex = useMemo<ModelIndex | null>(() => (model ? buildIndex(model) : null), [model]);
  const [view, setViewState] = useState<ViewId>('overview');
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [studioFocus, setStudioFocus] = useState<StudioFocus>({ kind: 'requirement', reqId: '', locationUid: null });
  const [radarFocus, setRadarFocus] = useState<RadarFocus | null>(null);
  const [graphFocus, setGraphFocus] = useState<GraphFocus | null>(null);
  const [triage, setTriage] = useState<Record<string, Disposition>>(() => loadTriageFromStorage());
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const toastSeq = useRef(1);
  const toastTimers = useRef<Map<number, number>>(new Map());
  const contentRef = useRef<HTMLElement>(null);

  // Default the studio to the first LLR once the model arrives.
  useEffect(() => {
    if (!model) return;
    setStudioFocus((prev) => {
      if (prev.kind === 'requirement' && !prev.reqId) {
        return { kind: 'requirement', reqId: model.requirements[0]?.id ?? '', locationUid: null };
      }
      return prev;
    });
  }, [model]);

  useEffect(() => {
    saveTriageToStorage(triage);
  }, [triage]);

  useEffect(() => {
    const timers = toastTimers.current;
    return () => {
      timers.forEach((t) => window.clearTimeout(t));
      timers.clear();
    };
  }, []);

  useEffect(() => {
    if (contentRef.current) contentRef.current.scrollTop = 0;
  }, [view]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && !e.altKey && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((open) => !open);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const dismissToast = useCallback((id: number) => {
    setToasts((list) => list.filter((t) => t.id !== id));
    const timer = toastTimers.current.get(id);
    if (timer) {
      window.clearTimeout(timer);
      toastTimers.current.delete(id);
    }
  }, []);

  const notify = useCallback((input: ToastInput | string, tone?: ToastTone) => {
    const payload: ToastInput = typeof input === 'string' ? { message: input, tone } : input;
    const finalTone: ToastTone = payload.tone ?? 'info';
    const id = toastSeq.current++;
    setToasts((list) => [...list.slice(-3), { id, message: payload.message, detail: payload.detail, tone: finalTone }]);
    const timer = window.setTimeout(() => {
      setToasts((list) => list.filter((t) => t.id !== id));
      toastTimers.current.delete(id);
    }, finalTone === 'error' || finalTone === 'warn' ? 5200 : 4300);
    toastTimers.current.set(id, timer);
  }, []);

  const setView = useCallback((next: ViewId) => {
    setViewState(next);
    setPaletteOpen(false);
  }, []);

  const openStudio = useCallback((reqId?: string, opts?: { locationUid?: string | null; orphanUid?: string }) => {
    if (opts?.orphanUid) {
      setStudioFocus({ kind: 'orphan', uid: opts.orphanUid });
    } else if (reqId) {
      setStudioFocus({ kind: 'requirement', reqId, locationUid: opts?.locationUid ?? null });
    }
    setViewState('studio');
    setPaletteOpen(false);
  }, []);

  const openRadar = useCallback((kind?: RadarFocus['kind'], id?: string) => {
    if (kind && id) setRadarFocus({ kind, id });
    setViewState('radar');
    setPaletteOpen(false);
  }, []);

  const openGraph = useCallback((focus?: GraphFocus | null) => {
    if (focus !== undefined) setGraphFocus(focus);
    setViewState('graph');
    setPaletteOpen(false);
  }, []);

  const exportCsv = useCallback(() => {
    if (!model || !builtIndex) return;
    try {
      const filename = exportTraceMatrixCsv(model, builtIndex, triage);
      notify({
        message: '追溯矩阵 CSV 已导出',
        detail: `${filename} · 含 ${model.requirements.length} 条需求行与 ${model.orphans.length} 条孤立引用行 · UTF-8 BOM`,
        tone: 'success',
      });
    } catch (err) {
      notify({ message: '导出 CSV 失败', detail: err instanceof Error ? err.message : String(err), tone: 'error' });
    }
  }, [model, builtIndex, triage, notify]);

  const exportAuditJson = useCallback(() => {
    if (!model) return;
    try {
      const filename = exportAuditPackage(model, triage);
      notify({
        message: '证据包 JSON 已导出',
        detail: `${filename} · 包含原始模型、派生统计、边界声明与本地评审标记`,
        tone: 'success',
      });
    } catch (err) {
      notify({ message: '导出证据包失败', detail: err instanceof Error ? err.message : String(err), tone: 'error' });
    }
  }, [model, triage, notify]);

  const printReport = useCallback(() => {
    window.print();
  }, []);

  const setDisposition = useCallback(
    (id: string, disposition: Disposition) => {
      setTriage((prev) => {
        const next = { ...prev };
        if (disposition === 'pending') delete next[id];
        else next[id] = disposition;
        return next;
      });
      const meta = dispositionMeta(disposition);
      notify({
        message: `本地评审标记已更新：${meta.label}`,
        detail:
          disposition === 'pending'
            ? '已恢复为“待评审”。仅当前浏览器本地状态，不写入 DOORS。'
            : '仅保存在当前浏览器本地工作区，不写入 DOORS，不构成评审批准、电子签名或正式关闭记录。',
        tone: disposition === 'confirmed' ? 'warn' : disposition === 'closed' ? 'success' : 'info',
      });
    },
    [notify],
  );

  const resetTriage = useCallback(() => setTriage({}), []);

  const paletteCommands = useMemo<PaletteCommand[]>(() => {
    if (!model || !builtIndex) return [];
    const commands: PaletteCommand[] = NAV_ITEMS.map((item) => ({
      id: `nav-${item.id}`,
      group: '视图',
      title: `前往${item.zh} · ${item.en}`,
      subtitle: item.hint,
      keywords: `${item.zh} ${item.en} ${item.id} go navigate 进入`,
      icon: item.icon,
      accent: 'cyan',
      run: () => setView(item.id),
    }));
    for (const req of model.requirements) {
      const linked = builtIndex.linkedByReq.get(req.id)?.length ?? 0;
      commands.push({
        id: `req-${req.id}`,
        group: '需求 LLR',
        title: `${req.id} · ${req.title}`,
        subtitle: `${linked > 0 ? `已锚定 · ${linked} 个代码位置` : '追溯缺口 · 0 个有效锚点'} · ${req.module}${req.moduleVersion ? ` v${req.moduleVersion}` : ''}`,
        keywords: `${req.id} ${req.title} ${req.text} ${req.module} requirement llr 需求`,
        icon: linked > 0 ? 'anchor' : 'shieldAlert',
        accent: linked > 0 ? 'cyan' : 'amber',
        run: () => openStudio(req.id),
      });
    }
    for (const gap of model.gaps) {
      commands.push({
        id: `gap-${gap.id}`,
        group: '需处置',
        title: `${gap.requirementId} · ${gap.title}`,
        subtitle: '追溯缺口 · 打开 Gap Radar 查看证据与建议',
        keywords: `${gap.requirementId} ${gap.title} ${gap.reason} gap 缺口 异常`,
        icon: 'shieldAlert',
        accent: 'amber',
        run: () => openRadar('gap', gap.id),
      });
    }
    for (const orphan of model.orphans) {
      commands.push({
        id: `orphan-${orphan.id}`,
        group: '需处置',
        title: `${orphan.requirementId} · ${orphan.symbol}`,
        subtitle: `孤立引用 · ${orphan.file}:${orphan.line} · 打开 Gap Radar 核对`,
        keywords: `${orphan.requirementId} ${orphan.symbol} ${orphan.file} ${orphan.rawValue} orphan 孤立引用 未解析`,
        icon: 'alertOctagon',
        accent: 'rose',
        run: () => openRadar('orphan', orphan.id),
      });
    }
    const actions: Array<{ id: string; title: string; subtitle: string; icon: IconName; accent: PaletteCommand['accent']; run: () => void }> = [
      { id: 'act-csv', title: '导出追溯矩阵 CSV', subtitle: '含需求行与孤立引用行 · UTF-8 BOM · 本地即时生成', icon: 'download', accent: 'cyan', run: exportCsv },
      { id: 'act-json', title: '导出证据包 JSON', subtitle: '原始模型 + 来源哈希 + 边界声明 + 本地评审标记', icon: 'layers', accent: 'violet', run: exportAuditJson },
      { id: 'act-print', title: '打印当前视图 / 另存为 PDF', subtitle: '使用浏览器原生打印，隐藏导航与操作控件', icon: 'printer', accent: 'violet', run: printReport },
    ];
    for (const a of actions) commands.push({ ...a, group: '操作', keywords: `${a.title} ${a.subtitle} action export print 导出 打印` });
    return commands;
  }, [model, builtIndex, setView, openStudio, openRadar, exportCsv, exportAuditJson, printReport]);

  if (loaded.status === 'loading' || !model || !builtIndex) {
    if (loaded.status === 'error' || loadError) {
      return <ModelErrorScreen message={loadError || '未知错误'} onRetry={reload} />;
    }
    return <BootScreen />;
  }

  const contextValue: WorkspaceContextValue = {
    model,
    index: builtIndex,
    view,
    setView,
    studioFocus,
    setStudioFocus,
    radarFocus,
    setRadarFocus,
    graphFocus,
    setGraphFocus,
    openStudio,
    openRadar,
    openGraph,
    triage,
    setDisposition,
    resetTriage,
    notify,
    exportCsv,
    exportAuditJson,
    printReport,
    origin,
  };

  return (
    <WorkspaceContext.Provider value={contextValue}>
      <div className={`app-shell view-${view}${model.demo ? ' is-demo' : ''}`}>
        <a className="skip-link" href="#main-content">
          跳到主要内容
        </a>
        <Sidebar />
        <div className="main">
          <Topbar onOpenPalette={() => setPaletteOpen(true)} />
          {notice && (
            <div className="model-notice" role="status">
              <Icon name="info" size={14} />
              <span>{notice}</span>
            </div>
          )}
          <main className="content" id="main-content" ref={contentRef} tabIndex={-1}>
            <div className="view-stage" key={view}>
              {view === 'overview' && <OverviewView />}
              {view === 'studio' && <StudioView />}
              {view === 'graph' && <GraphView />}
              {view === 'radar' && <RadarView />}
              {view === 'evidence' && <EvidenceView />}
            </div>
          </main>
        </div>
        <ToastStack toasts={toasts} onDismiss={dismissToast} />
        <CommandPalette open={paletteOpen} commands={paletteCommands} onClose={() => setPaletteOpen(false)} />
      </div>
    </WorkspaceContext.Provider>
  );
}

function BootScreen() {
  return (
    <div className="boot-screen" role="status" aria-live="polite" aria-label="正在载入离线证据工作台">
      <div className="boot-grid" aria-hidden="true" />
      <div className="boot-card">
        <div className="boot-mark">
          <BrandMark size={66} />
          <span className="boot-pulse" aria-hidden="true" />
        </div>
        <div className="boot-brand">SSY TraceWeave <span>溯织</span></div>
        <div className="boot-slogan">正在读取本地快照…</div>
        <div className="boot-bar" aria-hidden="true"><span /></div>
        <div className="boot-status mono">trace-model.json</div>
        <div className="boot-foot">离线运行 · 不连接外部网络 · 不上传数据</div>
      </div>
    </div>
  );
}

function ModelErrorScreen({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="boot-screen error-screen" role="alert">
      <div className="boot-grid" aria-hidden="true" />
      <div className="boot-card error-card">
        <div className="boot-mark"><BrandMark size={58} /></div>
        <div className="error-eyebrow mono">MODEL LOAD ERROR · 证据模型载入失败</div>
        <h1 className="error-title">无法读取本地证据模型</h1>
        <p className="error-text">{message}</p>
        <div className="error-help">
          <div><strong>如何恢复</strong></div>
          <ol>
            <li>确认 <code>trace-model.json</code> 与 <code>index.html</code> 位于同一目录，且是有效的 JSON。</li>
            <li>建议通过本地 HTTP 服务打开（例如 <code>python3 -m http.server</code>），而不是直接双击文件。</li>
            <li>如果模型来自引擎，请重新运行导出并核对文件未被截断。</li>
          </ol>
        </div>
        <button type="button" className="btn btn-primary btn-glow error-retry" onClick={onRetry}>
          <Icon name="refresh" size={15} />
          重新读取 trace-model.json
        </button>
        <div className="boot-foot">你的模型文件没有被修改，也没有任何数据离开本机。</div>
      </div>
    </div>
  );
}

