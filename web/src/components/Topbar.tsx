import { BrandMark, Icon } from './Icon';
import { navById } from '../lib/nav';
import { useWorkspace } from '../state/workspace';

interface TopbarProps {
  onOpenPalette: () => void;
}

export function Topbar({ onOpenPalette }: TopbarProps) {
  const { view, model, exportCsv, printReport } = useWorkspace();
  const nav = navById(view);
  const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/i.test(navigator.platform || navigator.userAgent || '');

  return (
    <header className="topbar">
      <div className="topbar-left">
        <div className="topbar-mobile-brand" aria-hidden="true">
          <BrandMark size={30} />
          <span>TraceWeave</span>
        </div>
        <nav className="breadcrumb" aria-label="当前位置">
          <span className="crumb-root">SSY TraceWeave</span>
          <Icon name="chevronRight" size={12} />
          <span className="crumb-current">{nav.zh}</span>
          <span className="crumb-en">{nav.en}</span>
        </nav>
      </div>
      <div className="topbar-right">
        <span className="offline-chip" title="离线运行：不加载 CDN、远程字体、远程脚本或遥测，数据不离开本机。">
          <Icon name="wifiOff" size={13} />
          <span>离线</span>
        </span>
        {model.demo && (
          <span className="demo-pill" title="SYNTHETIC DEMO · 合成演示数据：仅用于展示工具能力，不是真实适航软件，也不构成符合性、审定或认证证据。">
            <span className="demo-pip" aria-hidden="true" />
            合成演示数据 <span className="demo-pill-zh">SYNTHETIC DEMO</span>
          </span>
        )}
        <button type="button" className="palette-trigger" onClick={onOpenPalette} aria-label="打开命令面板，搜索需求或执行操作" aria-haspopup="dialog">
          <Icon name="search" size={15} />
          <span className="palette-trigger-text">搜索需求或跳转…</span>
          <kbd>{isMac ? '⌘K' : 'Ctrl K'}</kbd>
        </button>
        <button type="button" className="btn btn-ghost btn-sm topbar-print" onClick={printReport} title="打印当前视图（浏览器打印 / 另存为 PDF）" aria-label="打印当前视图">
          <Icon name="printer" size={15} />
        </button>
        <button type="button" className="btn btn-ghost btn-sm topbar-export" onClick={exportCsv} title="导出追溯矩阵 CSV（UTF-8，含 BOM）">
          <Icon name="download" size={15} />
          <span>导出 CSV</span>
        </button>
      </div>
    </header>
  );
}
