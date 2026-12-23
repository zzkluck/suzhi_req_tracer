import { useEffect, useMemo, useRef, useState } from 'react';
import type { TraceModel } from '../types';
import { defaultStudioTarget, getLinkedLocations, getOrphanLocations } from '../data/model';
import { Icon, type IconName } from './Icons';

interface CommandItem {
  id: string;
  group: string;
  label: string;
  hint: string;
  icon: IconName;
  keywords: string;
  run: () => void;
}

export function CommandPalette({
  open,
  model,
  onClose,
  onNavigate,
  onOpenRequirement,
  onExport,
  onPrint,
}: {
  open: boolean;
  model: TraceModel;
  onClose: () => void;
  onNavigate: (view: 'overview' | 'studio' | 'graph' | 'assurance' | 'import' | 'lineage') => void;
  onOpenRequirement: (requirementId: string, locationUid?: string) => void;
  onExport: () => void;
  onPrint: () => void;
}) {
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const items = useMemo<CommandItem[]>(() => {
    const navigation: CommandItem[] = [
      { id: 'nav-overview', group: '前往', label: '总览', hint: '项目状态与覆盖摘要', icon: 'overview', keywords: 'overview 首页 状态 摘要', run: () => onNavigate('overview') },
      { id: 'nav-studio', group: '前往', label: '追溯工作台', hint: '需求、正文、来源与代码证据', icon: 'studio', keywords: 'studio trace 需求 代码 双向', run: () => onNavigate('studio') },
      { id: 'nav-gaps', group: '前往', label: '覆盖与缺口', hint: `${model.gaps.length} 条缺口 · ${model.orphans.length} 条孤立引用`, icon: 'graph', keywords: 'coverage gap orphan 异常 孤立 缺口', run: () => onNavigate('graph') },
      { id: 'nav-report', group: '前往', label: '证据报告', hint: '审阅、打印与导出', icon: 'shield', keywords: 'report assurance evidence 导出 报告', run: () => onNavigate('assurance') },
      { id: 'nav-lineage', group: '前往', label: '聚焦追溯', hint: '检索需求/代码，局部展开上下游证据链', icon: 'lineage', keywords: 'lineage trace focus 聚焦追溯 检索 搜索 需求 上下游 证据链', run: () => onNavigate('lineage') },
      { id: 'nav-import', group: '前往', label: '旧 ADM 参考（非默认）', hint: '旧 ADM 合成 CMake 扫描与 DOORS 交接参考夹具；不读取当前项目', icon: 'import', keywords: 'legacy adm cmake doors 旧 ADM 参考 导入 项目 交接 onboarding', run: () => onNavigate('import') },
    ];
    const actions: CommandItem[] = [
      { id: 'action-export', group: '操作', label: '导出追溯矩阵 CSV', hint: `${model.stats.validLocations + model.stats.gaps + model.stats.orphanReferences} 行记录 · 含缺口与孤立引用`, icon: 'download', keywords: 'export csv download 导出 下载 矩阵', run: onExport },
      { id: 'action-print', group: '操作', label: '打印证据报告', hint: '白底打印版 · 含来源清单', icon: 'printer', keywords: 'print report 打印 报告 pdf', run: onPrint },
    ];
    const requirements: CommandItem[] = model.requirements.map((requirement) => {
      const count = getLinkedLocations(model, requirement.id).length;
      return {
        id: `req-${requirement.id}`,
        group: '需求',
        label: `${requirement.id}  ${requirement.title}`,
        hint: count > 0 ? `${count} 个代码位置` : '缺口 · 无有效标注',
        icon: count > 0 ? 'file' : 'warning',
        keywords: `${requirement.id} ${requirement.title} ${requirement.text}`.toLowerCase(),
        run: () => onOpenRequirement(requirement.id),
      };
    });
    const orphanItems: CommandItem[] = Array.from(
      new Set(model.codeLocations.filter((location) => location.status === 'orphan').map((location) => location.requirementId)),
    ).map((id) => ({
      id: `req-${id}`,
      group: '需求',
      label: `${id}  未定义引用（快照外）`,
      hint: '@satisfies 指向不存在的编号',
      icon: 'warning' as const,
      keywords: `${id} orphan 孤立 引用 未定义`,
      run: () => onOpenRequirement(id, getOrphanLocations(model, id)[0]?.uid),
    }));
    return [...navigation, ...actions, ...requirements, ...orphanItems];
  }, [model, onExport, onNavigate, onOpenRequirement, onPrint]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return items;
    // Best match first: the visible label outranks a hint or keyword hit, so
    // typing "导出" puts the export action above a page whose hint mentions it.
    return items
      .map((item, index) => {
        const label = item.label.toLowerCase();
        const hint = item.hint.toLowerCase();
        const rest = `${item.group} ${item.keywords}`.toLowerCase();
        const score = label.startsWith(needle) ? 0 : label.includes(needle) ? 1 : hint.includes(needle) ? 2 : rest.includes(needle) ? 3 : -1;
        return { item, index, score };
      })
      .filter((entry) => entry.score >= 0)
      .sort((a, b) => a.score - b.score || a.index - b.index)
      .map((entry) => entry.item);
  }, [items, query]);

  useEffect(() => {
    if (!open) return;
    setQuery('');
    setActive(0);
    const frame = window.requestAnimationFrame(() => inputRef.current?.focus());
    return () => window.cancelAnimationFrame(frame);
  }, [open]);

  useEffect(() => {
    setActive(0);
  }, [query]);

  useEffect(() => {
    if (!open || !listRef.current) return;
    const current = listRef.current.querySelector<HTMLElement>('[data-cmd-active="true"]');
    current?.scrollIntoView({ block: 'nearest' });
  }, [active, open]);

  if (!open) return null;

  const runItem = (item: CommandItem | undefined) => {
    if (!item) return;
    onClose();
    item.run();
  };

  return (
    <div
      className="command-overlay"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        className="command-panel"
        role="dialog"
        aria-modal="true"
        aria-label="搜索需求、文件或操作"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="command-search">
          <Icon name="search" size={19} />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'ArrowDown') {
                event.preventDefault();
                setActive((value) => (filtered.length ? (value + 1) % filtered.length : 0));
              } else if (event.key === 'ArrowUp') {
                event.preventDefault();
                setActive((value) => (filtered.length ? (value - 1 + filtered.length) % filtered.length : 0));
              } else if (event.key === 'Enter') {
                event.preventDefault();
                runItem(filtered[active]);
              } else if (event.key === 'Escape') {
                event.preventDefault();
                onClose();
              }
            }}
            placeholder="搜索需求编号、标题或操作…"
            aria-label="搜索需求编号、标题或操作"
            role="combobox"
            aria-expanded="true"
            aria-controls="command-results"
            aria-activedescendant={filtered[active] ? `command-${filtered[active].id}` : undefined}
            autoComplete="off"
            spellCheck={false}
          />
          <button type="button" className="command-esc" onClick={onClose} aria-label="关闭命令面板">
            Esc
          </button>
        </div>
        <div className="command-results" id="command-results" role="listbox" aria-label="命令与需求" ref={listRef}>
          {filtered.length === 0 ? (
            <div className="command-empty">
              <Icon name="search" size={22} />
              <strong>没有找到匹配项</strong>
              <span>试试需求编号（如 {defaultStudioTarget(model)?.requirementId ?? '需求编号'}）、标题，或“导出”等操作名称。</span>
            </div>
          ) : (
            filtered.map((item, index) => {
              const prev = filtered[index - 1];
              const showGroup = !prev || prev.group !== item.group;
              const isActive = index === active;
              return (
                <div key={item.id}>
                  {showGroup && <div className="command-group" role="presentation">{item.group}</div>}
                  <button
                    type="button"
                    id={`command-${item.id}`}
                    role="option"
                    aria-selected={isActive}
                    data-cmd-active={isActive ? 'true' : undefined}
                    className={`command-item ${isActive ? 'is-active' : ''} ${item.icon === 'warning' ? 'is-attention' : ''}`}
                    onMouseEnter={() => setActive(index)}
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => runItem(item)}
                  >
                    <span className="command-icon"><Icon name={item.icon} size={16} /></span>
                    <span className="command-label">{item.label}</span>
                    <span className="command-hint">{item.hint}</span>
                    {isActive && <span className="command-enter">↵</span>}
                  </button>
                </div>
              );
            })
          )}
        </div>
        <div className="command-foot">
          <span><kbd>↑</kbd><kbd>↓</kbd> 选择</span>
          <span><kbd>↵</kbd> 打开</span>
          <span><kbd>Esc</kbd> 关闭</span>
          <span className="command-foot-note">{filtered.length} 个结果 · 本地离线索引</span>
        </div>
      </section>
    </div>
  );
}
