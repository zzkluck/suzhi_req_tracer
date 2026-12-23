import type { TraceModel, ViewId } from '../types';
import { BrandMark, Icon, type IconName } from './Icons';

export const NAV_ITEMS: Array<{
  id: ViewId;
  label: string;
  icon: IconName;
  activeOn?: ViewId[];
}> = [
  { id: 'overview', label: '总览', icon: 'overview' },
  { id: 'studio', label: '追溯工作台', icon: 'studio' },
  { id: 'graph', label: '覆盖与缺口', icon: 'graph', activeOn: ['graph', 'gaps'] },
  { id: 'lineage', label: '聚焦追溯', icon: 'lineage' },
  { id: 'assurance', label: '证据报告', icon: 'shield' },
];

export function Header({
  model,
  view,
  onNavigate,
  onOpenCommand,
}: {
  model: TraceModel;
  view: ViewId;
  onNavigate: (view: ViewId) => void;
  onOpenCommand: () => void;
}) {
  return (
    <header className="topbar">
      <div className="topbar-inner">
        <div className="topbar-left">
          <button
            type="button"
            className="brand"
            onClick={() => onNavigate('overview')}
            aria-label="SSY TraceWeave 溯织 — 返回总览"
          >
            <BrandMark size={32} />
            <span className="brand-copy">
              <span className="brand-name">
                SSY <strong>TraceWeave</strong>
              </span>
              <span className="brand-cn">溯织</span>
            </span>
          </button>

          <nav className="mainnav" aria-label="主导航">
            {NAV_ITEMS.map((item) => {
              const active = item.activeOn ? item.activeOn.includes(view) : view === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`navitem ${active ? 'is-active' : ''}`}
                  onClick={() => onNavigate(item.id)}
                  aria-current={active ? 'page' : undefined}
                  data-nav={item.id}
                  aria-label={item.label}
                >
                  <Icon name={item.icon} size={16} strokeWidth={1.7} />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        <div className="topbar-tools">
          <button
            type="button"
            className={`import-trigger is-legacy ${view === 'import' ? 'is-active' : ''}`}
            onClick={() => onNavigate('import')}
            aria-label="旧 ADM 合成示例（非默认参考）· CMake 与 DOORS 交接"
            aria-current={view === 'import' ? 'page' : undefined}
            title="旧 ADM 非默认参考夹具；不读取当前自管理项目数据"
            data-nav="import"
          >
            <Icon name="import" size={15} />
            <span>旧 ADM 参考</span>
          </button>
          <button
            type="button"
            className="cmd-trigger"
            onClick={onOpenCommand}
            aria-label="打开命令面板，搜索需求、文件或操作"
            aria-keyshortcuts="Meta+K Control+K"
            data-action="open-command"
          >
            <Icon name="search" size={15} />
            <span className="cmd-trigger-label">搜索需求、文件或操作</span>
            <kbd>⌘K</kbd>
          </button>
          <span className="offline-pill" title="数据与资源均在本地加载，不连接外部服务">
            <i className="offline-dot" aria-hidden="true" />
            本地离线
          </span>
          {model.demo === true ? (
            <span className="demo-pill" title="合成演示数据，非真实航电软件，不构成适航或认证证据">
              合成演示
            </span>
          ) : (
            <span
              className="snapshot-pill"
              title={`数据来自当前项目快照：${model.project.name} · 基线 ${model.project.baseline} · 本地导入，非认证证据`}
            >
              {model.project.name} · 基线 {model.project.baseline}
            </span>
          )}
        </div>
      </div>
    </header>
  );
}
