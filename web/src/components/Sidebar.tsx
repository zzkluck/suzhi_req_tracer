import { Icon, BrandMark } from './Icon';
import { NAV_ITEMS } from '../lib/nav';
import { useWorkspace } from '../state/workspace';

export function Sidebar() {
  const { view, setView, model } = useWorkspace();
  const actionable = model.gaps.length + model.orphans.length;
  const badgeFor = (id: string): string | null => {
    if (id === 'studio') return String(model.requirements.length);
    if (id === 'radar') return String(actionable);
    return null;
  };

  return (
    <aside className="sidebar" aria-label="主导航">
      <div className="brand">
        <BrandMark size={42} className="brand-mark" />
        <div className="brand-text">
          <div className="brand-name">
            TraceWeave<span className="brand-cn">溯织</span>
          </div>
          <div className="brand-sub">SSY · 离线追溯工具</div>
        </div>
      </div>
      <nav className="nav" aria-label="工作区视图">
        {NAV_ITEMS.map((item) => {
          const active = view === item.id;
          const badge = badgeFor(item.id);
          return (
            <button
              key={item.id}
              type="button"
              className={`nav-item${active ? ' is-active' : ''}`}
              aria-current={active ? 'page' : undefined}
              onClick={() => setView(item.id)}
              title={item.hint}
            >
              <span className="nav-icon">
                <Icon name={item.icon} size={19} />
              </span>
              <span className="nav-copy">
                <span className="nav-zh">{item.zh}</span>
                <span className="nav-en">{item.en}</span>
              </span>
              {badge !== null && (
                <span className={`nav-badge${item.id === 'radar' ? ' is-warn' : ''}`} aria-label={`${badge} 项`}>
                  {badge}
                </span>
              )}
              <span className="nav-active-beam" aria-hidden="true" />
            </button>
          );
        })}
      </nav>

      <div className="sidebar-spacer" />

      <div className="sidebar-context">
        <div className="ctx-eyebrow">
          <span className="ctx-pip" />
          当前基线 · BASELINE
        </div>
        <div className="ctx-baseline">{model.project.baseline}</div>
        <div className="ctx-project" title={model.project.name}>
          {model.project.name}
        </div>
        <div className="ctx-tags">
          <span>DO-178C</span>
          <span>Level C</span>
          <span>{model.requirements.length} LLR</span>
        </div>
      </div>

      <div className="sidebar-foot">
        <div className="offline-line">
          <span className="status-dot" aria-hidden="true" />
          <span>离线运行 · 数据不离开本机</span>
        </div>
        <div className="build-line">
          本地模型 · web 0.1.0
        </div>
      </div>
    </aside>
  );
}
