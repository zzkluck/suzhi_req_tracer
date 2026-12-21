import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { Icon, type IconName } from './Icon';

export interface PaletteCommand {
  id: string;
  group: string;
  title: string;
  subtitle?: string;
  keywords?: string;
  icon: IconName;
  accent?: 'cyan' | 'amber' | 'rose' | 'violet';
  shortcut?: string;
  run: () => void;
}

interface CommandPaletteProps {
  open: boolean;
  commands: PaletteCommand[];
  onClose: () => void;
}

export function CommandPalette({ open, commands, onClose }: CommandPaletteProps) {
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const listId = useId();

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return commands;
    return commands.filter((c) => `${c.group} ${c.title} ${c.subtitle ?? ''} ${c.keywords ?? ''}`.toLowerCase().includes(q));
  }, [commands, query]);

  useEffect(() => {
    if (open) {
      setQuery('');
      setActive(0);
      const handle = window.setTimeout(() => inputRef.current?.focus(), 30);
      return () => window.clearTimeout(handle);
    }
    return undefined;
  }, [open]);

  useEffect(() => setActive(0), [query]);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        setActive((a) => (filtered.length ? (a + 1) % filtered.length : 0));
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        setActive((a) => (filtered.length ? (a - 1 + filtered.length) % filtered.length : 0));
      } else if (e.key === 'Enter') {
        if (document.activeElement === inputRef.current || (document.activeElement as HTMLElement | null)?.closest?.('.palette')) {
          e.preventDefault();
          const cmd = filtered[active];
          if (cmd) {
            onClose();
            cmd.run();
          }
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, filtered, active, onClose]);

  useEffect(() => {
    if (!open) return;
    const el = listRef.current?.querySelector<HTMLElement>(`[data-index="${active}"]`);
    el?.scrollIntoView({ block: 'nearest' });
  }, [active, open]);

  if (!open) return null;

  return (
    <div className="palette-overlay" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="palette" role="dialog" aria-modal="true" aria-label="命令面板：搜索需求、异常或执行操作">
        <div className="palette-head">
          <span className="palette-search-icon">
            <Icon name="search" size={18} />
          </span>
          <input
            ref={inputRef}
            className="palette-input"
            type="text"
            value={query}
            placeholder="搜索 LLR 编号、标题、缺口或操作…"
            aria-label="搜索命令"
            aria-controls={listId}
            aria-expanded="true"
            role="combobox"
            aria-autocomplete="list"
            autoComplete="off"
            spellCheck={false}
            onChange={(e) => setQuery(e.target.value)}
          />
          <kbd className="palette-esc">ESC</kbd>
        </div>
        <div className="palette-meta">
          <span>SSY TraceWeave · 命令面板</span>
          <span>{filtered.length} 项结果</span>
        </div>
        <div className="palette-list" role="listbox" id={listId} aria-label="命令与搜索结果" ref={listRef}>
          {filtered.length === 0 && (
            <div className="palette-empty">
              <span className="palette-empty-icon"><Icon name="search" size={22} /></span>
              <div>没有找到与“{query}”匹配的需求、异常或操作。</div>
              <small>试试输入 LLR 编号（如 008）、ssy、缺口、导出 或 graph。</small>
            </div>
          )}
          {filtered.map((cmd, i) => {
            const isActive = i === active;
            return (
              <button
                key={cmd.id}
                type="button"
                role="option"
                id={`${listId}-opt-${i}`}
                data-index={i}
                aria-selected={isActive}
                tabIndex={-1}
                className={`palette-item accent-${cmd.accent ?? 'cyan'}${isActive ? ' is-active' : ''}`}
                onMouseEnter={() => setActive(i)}
                onMouseMove={() => { if (active !== i) setActive(i); }}
                onClick={() => { onClose(); cmd.run(); }}
              >
                <span className="palette-item-icon"><Icon name={cmd.icon} size={17} /></span>
                <span className="palette-item-copy">
                  <span className="palette-item-title">{cmd.title}</span>
                  {cmd.subtitle && <span className="palette-item-sub">{cmd.subtitle}</span>}
                </span>
                <span className="palette-item-group">{cmd.group}</span>
                {cmd.shortcut && <kbd>{cmd.shortcut}</kbd>}
                <span className="palette-item-enter" aria-hidden="true">↵</span>
              </button>
            );
          })}
        </div>
        <div className="palette-foot">
          <span><kbd>↑</kbd><kbd>↓</kbd> 选择</span>
          <span><kbd>↵</kbd> 打开</span>
          <span><kbd>esc</kbd> 关闭</span>
          <span className="palette-foot-brand">EVENT-DRIVEN · LOCAL ONLY</span>
        </div>
      </div>
    </div>
  );
}
