import { Fragment, useEffect, useMemo, useRef, type ReactNode } from 'react';
import { Icon } from './Icon';
import { usePrefersReducedMotion } from '../lib/hooks';
import { fileLanguageLabel, type RawCodeLocation } from '../lib/model';
import { tokenizeSource, type SyntaxToken } from '../lib/syntax';
import { useWorkspace } from '../state/workspace';

interface CodeEvidenceProps {
  /** The location whose tag line / anchor should be emphasised and scrolled to. */
  activeLoc: RawCodeLocation | null;
  /** Tabs: files relevant to the current selection. */
  openFiles: string[];
  onSelectFile: (file: string) => void;
  /** Fired when a visible SSY token inside a comment is activated. */
  onTokenClick: (token: string, location?: RawCodeLocation) => void;
}

const SSY_SPLIT = /(SSY-[A-Za-z0-9]+-\d+|@[A-Za-z][A-Za-z0-9_]*)/g;

export function CodeEvidence({ activeLoc, openFiles, onSelectFile, onTokenClick }: CodeEvidenceProps) {
  const { model, index } = useWorkspace();
  const reduced = usePrefersReducedMotion();
  const scrollRef = useRef<HTMLDivElement>(null);
  const file = activeLoc?.file ?? openFiles[0] ?? null;
  const content = file ? model.codeContents[file] : undefined;
  const hasSource = typeof content === 'string' && content.length > 0;

  const tokenLines = useMemo<SyntaxToken[][]>(() => {
    if (!hasSource || !content) return [];
    return tokenizeSource(content);
  }, [content, hasSource]);

  const rawLines = useMemo(() => (hasSource && content ? content.replace(/\r\n/g, '\n').split('\n') : []), [content, hasSource]);
  const fileLocations = useMemo(() => (file ? index.locationsByFile.get(file) ?? [] : []), [file, index]);

  const fileMeta = model.sources.codeFiles.find((f) => f.file === file);
  const language = fileLanguageLabel(fileMeta?.language || (file && /\.(c|h)$/i.test(file) ? 'c' : ''));

  // Evidence metadata indexed per rendered line.
  const lineMarks = useMemo(() => {
    const tag = new Map<number, RawCodeLocation[]>();
    const anchor = new Map<number, RawCodeLocation[]>();
    for (const loc of fileLocations) {
      if (loc.tagLine > 0) {
        if (!tag.has(loc.tagLine)) tag.set(loc.tagLine, []);
        tag.get(loc.tagLine)!.push(loc);
      }
      if (loc.anchorLine > 0) {
        if (!anchor.has(loc.anchorLine)) anchor.set(loc.anchorLine, []);
        anchor.get(loc.anchorLine)!.push(loc);
      }
    }
    return { tag, anchor };
  }, [fileLocations]);

  // Keep the active @satisfies tag line inside the viewport when the selection changes.
  useEffect(() => {
    if (!activeLoc || !file) return;
    const container = scrollRef.current;
    if (!container) return;
    const target = container.querySelector<HTMLElement>(`[data-line="${activeLoc.tagLine}"]`);
    if (!target) return;
    // Snap the scroll position to a full source line so the top edge never cuts a line of code in half.
    const rowHeight = target.offsetHeight || 22;
    const firstLine = container.querySelector<HTMLElement>('.code-line');
    const baseOffset = firstLine ? firstLine.offsetTop : 0;
    const rawTop = target.offsetTop - baseOffset - container.clientHeight * 0.31;
    const top = Math.max(0, baseOffset + Math.round(rawTop / rowHeight) * rowHeight);
    if (typeof container.scrollTo === 'function') {
      // Also return the horizontal viewport to the readable left edge (line numbers + indentation).
      container.scrollTo({ top, left: 0, behavior: reduced ? 'auto' : 'smooth' });
    } else {
      container.scrollTop = top;
      container.scrollLeft = 0;
    }
  }, [activeLoc?.uid, activeLoc?.tagLine, activeLoc?.anchorLine, file, reduced, hasSource]);

  const renderComment = (text: string, lineNo: number): ReactNode => {
    const parts = text.split(SSY_SPLIT);
    return parts.map((part, i) => {
      if (!part) return null;
      if (/^SSY-[A-Za-z0-9]+-\d+$/.test(part)) {
        const known = index.reqById.has(part);
        const candidates = model.codeLocations.filter((l) => l.requirementId === part);
        const atLine = candidates.find((l) => l.tagLine === lineNo && l.file === file);
        const location = atLine ?? candidates[0] ?? index.firstLinkedByReq.get(part);
        const isCurrent =
          !!activeLoc &&
          activeLoc.requirementId === part &&
          activeLoc.status === (known ? 'linked' : 'orphan') &&
          activeLoc.tagLine === lineNo &&
          activeLoc.file === file;
        return (
          <button
            key={`${lineNo}-${i}-${part}`}
            type="button"
            className={`ssy-token ${known ? 'is-linked' : 'is-orphan'}${isCurrent ? ' is-current' : ''}`}
            data-ssy={part}
            title={
              known
                ? `跳转到 ${part}${location?.symbol ? ` · ${location.symbol}` : ''}`
                : `${part} 不在当前 DOORS 基线中 · 点击审查孤立引用`
            }
            aria-label={
              known
                ? `跳转到需求 ${part}${location ? `，${location.symbol}` : ''}`
                : `孤立引用 ${part}，不在当前 DOORS 基线中，点击审查`
            }
            onClick={(e) => {
              e.stopPropagation();
              onTokenClick(part, location);
            }}
          >
            {part}
          </button>
        );
      }
      if (/^@[A-Za-z][A-Za-z0-9_]*$/.test(part)) {
        return (
          <span key={`${lineNo}-${i}`} className={`tok-doxy-tag${part === '@satisfies' ? ' tok-satisfies' : ''}`}>
            {part}
          </span>
        );
      }
      return <Fragment key={`${lineNo}-${i}`}>{part}</Fragment>;
    });
  };

  const renderSyntaxLine = (tokens: SyntaxToken[], lineNo: number): ReactNode =>
    tokens.map((token, i) => {
      if (token.type === 'comment') {
        return (
          <span key={`${lineNo}-${i}`} className="tok-comment">
            {renderComment(token.text, lineNo)}
          </span>
        );
      }
      if (token.type === 'plain') return <Fragment key={`${lineNo}-${i}`}>{token.text}</Fragment>;
      return (
        <span key={`${lineNo}-${i}`} className={`tok-${token.type}`}>
          {token.text}
        </span>
      );
    });

  const codePanelHead = (
    <div className="code-titlebar">
      <div className="window-dots" aria-hidden="true">
        <span />
        <span />
        <span />
      </div>
      <div className="code-title-main">
        <Icon name="terminal" size={14} />
        <span className="code-title-en">CODE EVIDENCE</span>
        <span className="code-title-slash">/</span>
        <span className="code-title-zh">源码证据视图</span>
      </div>
      <div className="code-title-right">
        <span className="code-mode-pill mono">C · DOXYGEN</span>
      </div>
    </div>
  );

  if (!file) {
    const files = model.sources.codeFiles;
    return (
      <section className="panel code-panel" aria-label="代码证据视图" data-testid="code-evidence">
        {codePanelHead}
        <div className="code-empty">
          <div className="code-empty-radar" aria-hidden="true">
            <span className="cer-ring cer-ring-1" />
            <span className="cer-ring cer-ring-2" />
            <span className="cer-ring cer-ring-3" />
            <span className="cer-cross cer-cross-h" />
            <span className="cer-cross cer-cross-v" />
            <span className="cer-icon">
              <Icon name="radar" size={34} />
            </span>
          </div>
          <div className="eyebrow code-empty-eyebrow">NO ANCHOR EVIDENCE · 未定位到锚点</div>
          <h3 className="code-empty-title">这段需求还没有可查看的代码证据</h3>
          <p className="code-empty-desc">
            扫描器在 <strong className="mono">{files.length}</strong> 个源码文件、<strong className="mono">{model.stats.totalAnnotations}</strong> 条{' '}
            <code>@satisfies</code> 标注中，没有找到指向当前选择的有效 Doxygen 标签行或函数定义锚点。因此这里不会显示代码——缺口本身就是需要处置的证据。
          </p>
          <div className="code-empty-facts">
            <div className="code-empty-fact">
              <span className="cef-k">DOORS 中该 LLR 状态</span>
              <span className="cef-v">存在（见中间需求卡片）</span>
            </div>
            <div className="code-empty-fact">
              <span className="cef-k">指向该 LLR 的有效锚点</span>
              <span className="cef-v cef-warn mono">0</span>
            </div>
            <div className="code-empty-fact">
              <span className="cef-k">处置入口</span>
              <span className="cef-v">“覆盖与缺口” → 缺口</span>
            </div>
          </div>
          <div className="code-empty-note">
            <Icon name="info" size={14} />
            <span>未找到标注并不自动意味着“没有实现”。请确认实现是否位于其他单元、是否由 BSP/供应方提供，或是否确实遗漏。</span>
          </div>
        </div>
      </section>
    );
  }

  const activeUid = activeLoc?.uid;
  const isOrphanActive = activeLoc?.status === 'orphan';

  return (
    <section className="panel code-panel" aria-label="代码证据视图" data-testid="code-evidence">
      {codePanelHead}
      <div className="code-tabbar" role="tablist" aria-label="当前选择的证据文件">
        {openFiles.map((f) => {
          const active = f === file;
          const base = f.split('/').pop() ?? f;
          return (
            <button
              key={f}
              type="button"
              role="tab"
              aria-selected={active}
              tabIndex={active ? 0 : -1}
              className={`code-tab${active ? ' is-active' : ''}`}
              title={f}
              onClick={() => onSelectFile(f)}
            >
              <Icon name="fileCode" size={13} />
              <span className="mono">{base}</span>
              {active && <span className="code-tab-dot" aria-hidden="true" />}
            </button>
          );
        })}
        <div className="code-tabbar-fill" />
        <span className="code-lang-chip mono">{language}</span>
      </div>
      <div className="code-breadcrumb">
        <div className="code-path">
          <Icon name="folder" size={13} />
          {file.split('/').map((seg, i, arr) => (
            <Fragment key={`${seg}-${i}`}>
              <span className={i === arr.length - 1 ? 'code-path-file mono' : 'code-path-dir mono'}>{seg}</span>
              {i < arr.length - 1 && <Icon name="chevronRight" size={11} />}
            </Fragment>
          ))}
        </div>
        <div className="code-breadcrumb-meta">
          {activeLoc && (
            <>
              <span className="mono">tag L{activeLoc.tagLine}</span>
              <span className="meta-slash">/</span>
              <span className="mono">anchor L{activeLoc.anchorLine}</span>
              <span className="meta-slash">/</span>
              <span className="mono">UTF-8</span>
            </>
          )}
        </div>
      </div>

      {hasSource ? (
        <div
          className={`code-scroll${isOrphanActive ? ' is-orphan-context' : ''}`}
          ref={scrollRef}
          tabIndex={0}
          role="region"
          aria-label={`${file} 源码，${rawLines.length} 行；高亮位于第 ${activeLoc?.tagLine ?? 0} 行与第 ${activeLoc?.anchorLine ?? 0} 行`}
        >
          <div className="code-body">
            {rawLines.map((raw, idx) => {
              const lineNo = idx + 1;
              const tagLocs = lineMarks.tag.get(lineNo) ?? [];
              const anchorLocs = lineMarks.anchor.get(lineNo) ?? [];
              const isActiveTag = !!activeLoc && activeLoc.tagLine === lineNo;
              const isActiveAnchor = !!activeLoc && activeLoc.anchorLine === lineNo;
              const hasOrphanTag = tagLocs.some((l) => l.status === 'orphan');
              const hasLinkedTag = tagLocs.some((l) => l.status === 'linked');
              const inDoc = !!activeLoc && activeLoc.commentStartLine > 0 && lineNo >= activeLoc.commentStartLine && lineNo <= activeLoc.commentEndLine;
              const inRange = !!activeLoc && lineNo >= activeLoc.anchorLine && lineNo <= activeLoc.endLine;
              const classes = ['code-line'];
              if (tagLocs.length) classes.push('is-tag-line');
              if (tagLocs.length && isActiveTag) classes.push('is-active-tag');
              if (hasOrphanTag) classes.push('is-orphan-tag');
              if (hasLinkedTag) classes.push('is-linked-tag');
              if (anchorLocs.length) classes.push('is-anchor-line');
              if (isActiveAnchor) classes.push('is-active-anchor');
              if (inDoc) classes.push('in-active-doc');
              if (inRange) classes.push('in-active-range');
              if (lineNo === 1) classes.push('is-first-line');
              const tokenLine = tokenLines[idx] ?? [{ type: 'plain', text: raw } as SyntaxToken];
              return (
                <div key={lineNo} className={classes.join(' ')} data-line={lineNo}>
                  <span className="code-gutter" aria-hidden="true">
                    {tagLocs.length > 0 && <span className={`gutter-mark gutter-mark-tag${hasOrphanTag ? ' is-orphan' : ''}`} />}
                    {anchorLocs.length > 0 && !tagLocs.length && <span className="gutter-mark gutter-mark-anchor" />}
                    <span className="code-lineno">{lineNo}</span>
                  </span>
                  <code className="code-text">{renderSyntaxLine(tokenLine, lineNo)}</code>
                </div>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="code-scroll code-scroll-fallback" ref={scrollRef} tabIndex={0} role="region" aria-label={`${file} 证据窗口（模型未提供源码正文）`}>
          <div className="code-fallback-note">
            <Icon name="info" size={14} />
            <span>模型未提供该文件的完整源码正文，以下为依据锚点元数据重建的<strong>证据窗口</strong>，不代表完整源码。</span>
          </div>
          <div className="code-body">
            {fileLocations.map((loc, i) => (
              <Fragment key={loc.uid}>
                <div className="code-fallback-gap" aria-hidden="true">
                  <span className="code-gutter">⋯</span>
                  <span className="code-gap-label">证据窗口 {String(i + 1).padStart(2, '0')} · {loc.symbol}</span>
                </div>
                <div className={`code-line is-tag-line${activeUid === loc.uid ? ' is-active-tag' : ''}${loc.status === 'orphan' ? ' is-orphan-tag' : ' is-linked-tag'}`} data-line={loc.tagLine}>
                  <span className="code-gutter" aria-hidden="true">
                    <span className={`gutter-mark gutter-mark-tag${loc.status === 'orphan' ? ' is-orphan' : ''}`} />
                    <span className="code-lineno">{loc.tagLine || '—'}</span>
                  </span>
                  <code className="code-text tok-comment">
                    {' * '}
                    {renderComment(`${loc.tag} ${loc.rawValue}`, loc.tagLine)}
                  </code>
                </div>
                <div className={`code-line is-anchor-line${activeUid === loc.uid ? ' is-active-anchor' : ''}`} data-line={loc.anchorLine}>
                  <span className="code-gutter" aria-hidden="true">
                    <span className="gutter-mark gutter-mark-anchor" />
                    <span className="code-lineno">{loc.anchorLine || '—'}</span>
                  </span>
                  <code className="code-text tok-type">{loc.signature || `${loc.symbol}(…);`}</code>
                </div>
              </Fragment>
            ))}
          </div>
        </div>
      )}

      <div className="code-status">
        <div className="code-status-row">
          <span className={`code-status-led ${isOrphanActive ? 'is-orphan' : 'is-linked'}`} aria-hidden="true" />
          <span className={`code-status-state mono ${isOrphanActive ? 'is-orphan' : 'is-linked'}`}>
            {isOrphanActive ? '孤立引用 · 未解析' : '@satisfies · 已建立锚点'}
          </span>
          {activeLoc && (
            <>
              <span className="code-status-sep" aria-hidden="true" />
              <span className="mono code-status-line">标签行 L{activeLoc.tagLine}</span>
              <Icon name="arrowRight" size={11} />
              <span className="mono code-status-line">锚点行 L{activeLoc.anchorLine}</span>
              <span className="code-status-sep optional" aria-hidden="true" />
              <span className="mono code-status-line optional">注释 L{activeLoc.commentStartLine}–{activeLoc.commentEndLine}</span>
            </>
          )}
          <span className="code-status-fill" />
          {activeLoc && (
            <span className="code-status-uid mono" title={`定位 UID：${activeLoc.uid}`}>
              uid {activeLoc.uid}
            </span>
          )}
        </div>
        {activeLoc && (
          <div className="code-evidence-line">
            <Icon name={isOrphanActive ? 'alertTriangle' : 'shieldCheck'} size={12} />
            <span title={activeLoc.evidence}>
              {activeLoc.evidence || '模型未提供该锚点的额外证据说明；请结合标签行与函数定义位置人工复核。'}
            </span>
          </div>
        )}
      </div>
    </section>
  );
}
