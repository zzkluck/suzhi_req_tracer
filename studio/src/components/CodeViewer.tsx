import { useEffect, useMemo, useRef, type ReactNode } from 'react';
import type { CodeLocation, Requirement, TraceModel } from '../types';
import { findRequirement, getModelIndex } from '../data/model';
import { Icon } from './Icons';

interface CodeViewerProps {
  model: TraceModel;
  requirement: Requirement;
  activeLocation?: CodeLocation;
  scrollSignal: number;
  onTokenClick: (token: string, fromLocationUid: string, lineNo: number) => void;
  onSelectLocation: (locationUid: string) => void;
  onCopyCoordinate: (location: CodeLocation) => void;
  onOpenGaps: () => void;
  focusMode: boolean;
  onToggleFocus: () => void;
}

const CODE_RE =
  /(\b(?:if|else|for|while|do|return|switch|case|break|continue|default|goto|sizeof|typedef|struct|enum|union|static|extern|const|volatile|inline|restrict)\b)|(\b(?:void|bool|char|short|int|long|float|double|signed|unsigned|size_t|uint8_t|uint16_t|uint32_t|uint64_t|int8_t|int16_t|int32_t|int64_t|adm_[a-z_]+_t)\b)|(\b(?:UINT32_C|UINT64_C|INT32_C|INT64_C|UINT8_C|true|false|NULL)\b)|(\b(?:0[xX][0-9A-Fa-f]+|\d+[uUlL]*)\b)|([A-Za-z_]\w*)(?=\s*\()|(\b[A-Z][A-Z0-9_]{2,}\b)/g;
const TOKEN_PATTERN = new WeakMap<TraceModel, RegExp>();

function commentTokenPattern(model: TraceModel): RegExp {
  const cached = TOKEN_PATTERN.get(model);
  if (cached) return cached;
  const escape = (value: string) => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const ids = Array.from(
    new Set([
      ...model.requirements.map((requirement) => requirement.id),
      ...model.codeLocations.map((location) => location.requirementId),
    ]),
  )
    .filter(Boolean)
    .sort((a, b) => b.length - a.length)
    .map(escape);
  // `@satisfies` and other @tags plus only requirement/orphan ids present in
  // the loaded snapshot are clickable — no ID prefix is hard-coded.
  const pattern = new RegExp(`(@[A-Za-z]+(?:\\[[^\\]]*\\])?${ids.length ? `|${ids.join('|')}` : ''})`, 'g');
  TOKEN_PATTERN.set(model, pattern);
  return pattern;
}

function highlightCode(text: string, keyBase: string, preprocessor: boolean): ReactNode[] {
  if (preprocessor) {
    return [
      <span key={`${keyBase}-pre`} className="tok-pre">
        {text}
      </span>,
    ];
  }
  const out: ReactNode[] = [];
  let last = 0;
  let match: RegExpExecArray | null;
  CODE_RE.lastIndex = 0;
  while ((match = CODE_RE.exec(text))) {
    if (match.index > last) {
      out.push(text.slice(last, match.index));
    }
    let cls = 'tok-macro';
    if (match[1]) cls = 'tok-key';
    else if (match[2]) cls = 'tok-type';
    else if (match[3]) cls = 'tok-const';
    else if (match[4]) cls = 'tok-num';
    else if (match[5]) cls = 'tok-fn';
    out.push(
      <span key={`${keyBase}-${match.index}`} className={cls}>
        {match[0]}
      </span>,
    );
    last = match.index + match[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function renderComment(
  text: string,
  keyBase: string,
  model: TraceModel,
  activeLocation: CodeLocation | undefined,
  onTokenClick: CodeViewerProps['onTokenClick'],
  lineNo: number,
): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let match: RegExpExecArray | null;
  const tokenPattern = commentTokenPattern(model);
  tokenPattern.lastIndex = 0;
  let seq = 0;
  while ((match = tokenPattern.exec(text))) {
    if (match.index > last) out.push(text.slice(last, match.index));
    const value = match[0];
    if (value.startsWith('@')) {
      out.push(
        <span
          key={`${keyBase}-d${seq}`}
          className={`tok-doxy ${value.startsWith('@satisfies') ? 'tok-satisfies' : ''}`}
        >
          {value}
        </span>,
      );
    } else {
      const valid = Boolean(findRequirement(model, value));
      const current = activeLocation?.requirementId === value;
      out.push(
        <button
          key={`${keyBase}-t${seq}`}
          type="button"
          className={`tok-llr ${valid ? '' : 'is-orphan'} ${current ? 'is-current' : ''}`}
          data-token={value}
          title={
            valid
              ? `跳转到 ${value} 的需求证据`
              : `${value} 未在需求快照中定义 · 孤立引用`
          }
          aria-label={
            valid
              ? `需求引用 ${value}，点击跳转到对应需求证据`
              : `未定义的引用 ${value}，点击检查孤立引用`
          }
          onClick={(event) => {
            event.stopPropagation();
            if (activeLocation) onTokenClick(value, activeLocation.uid, lineNo);
          }}
        >
          {value}
        </button>,
      );
    }
    last = match.index + value.length;
    seq += 1;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function renderSourceLine(
  line: string,
  lineNo: number,
  inBlock: boolean,
  model: TraceModel,
  activeLocation: CodeLocation | undefined,
  onTokenClick: CodeViewerProps['onTokenClick'],
): { nodes: ReactNode[]; inBlock: boolean } {
  const nodes: ReactNode[] = [];
  let i = 0;
  let commenting = inBlock;
  let seq = 0;
  const isPreprocessor = !inBlock && /^\s*#/.test(line);
  const keyBase = `l${lineNo}-${seq}`;

  while (i < line.length) {
    if (commenting) {
      const end = line.indexOf('*/', i);
      if (end === -1) {
        nodes.push(
          <span key={`${keyBase}-c${seq}`} className="tok-comment">
            {renderComment(line.slice(i), `${keyBase}-c${seq}`, model, activeLocation, onTokenClick, lineNo)}
          </span>,
        );
        i = line.length;
      } else {
        nodes.push(
          <span key={`${keyBase}-c${seq}`} className="tok-comment">
            {renderComment(line.slice(i, end + 2), `${keyBase}-c${seq}`, model, activeLocation, onTokenClick, lineNo)}
          </span>,
        );
        i = end + 2;
        commenting = false;
      }
    } else if (line.startsWith('/*', i)) {
      commenting = true;
    } else if (line.startsWith('//', i)) {
      nodes.push(
        <span key={`${keyBase}-c${seq}`} className="tok-comment">
          {renderComment(line.slice(i), `${keyBase}-c${seq}`, model, activeLocation, onTokenClick, lineNo)}
        </span>,
      );
      i = line.length;
    } else if (line[i] === '"' || line[i] === "'") {
      const quote = line[i];
      let j = i + 1;
      while (j < line.length && line[j] !== quote) {
        if (line[j] === '\\') j += 1;
        j += 1;
      }
      const jEnd = Math.min(j + 1, line.length);
      nodes.push(
        <span key={`${keyBase}-s${seq}`} className="tok-str">
          {line.slice(i, jEnd)}
        </span>,
      );
      i = jEnd;
    } else {
      let j = i;
      while (
        j < line.length &&
        !line.startsWith('/*', j) &&
        !line.startsWith('//', j) &&
        line[j] !== '"' &&
        line[j] !== "'"
      ) {
        j += 1;
      }
      if (j === i) j = i + 1;
      const text = line.slice(i, j);
      const parts = highlightCode(text, `${keyBase}-p${seq}`, isPreprocessor);
      nodes.push(...parts);
      i = j;
    }
    seq += 1;
  }
  return { nodes, inBlock: commenting };
}

/**
 * Real source text from codeContents, rendered read-only with line numbers.
 * Every SSY-LLR token in a comment is an actual button wired to the evidence state.
 */
export function CodeViewer({
  model,
  requirement,
  activeLocation,
  scrollSignal,
  onTokenClick,
  onSelectLocation,
  onCopyCoordinate,
  onOpenGaps,
  focusMode,
  onToggleFocus,
}: CodeViewerProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const lineRefs = useRef(new Map<number, HTMLDivElement>());
  const file = activeLocation?.file;
  const fileContent = file ? model.codeContents[file] ?? '' : '';
  const isOrphan = activeLocation?.status === 'orphan';

  const rendered = useMemo(() => {
    if (!fileContent) return { lines: [] as ReactNode[][], total: 0 };
    const rawLines = fileContent.split('\n');
    const lines: ReactNode[][] = [];
    let inBlock = false;
    rawLines.forEach((raw, index) => {
      const lineNo = index + 1;
      const result = renderSourceLine(raw, lineNo, inBlock, model, activeLocation, onTokenClick);
      inBlock = result.inBlock;
      lines.push(result.nodes);
    });
    return { lines, total: rawLines.length };
  }, [fileContent, model, activeLocation, onTokenClick]);

  useEffect(() => {
    if (!activeLocation) return;
    const container = scrollRef.current;
    const target = lineRefs.current.get(activeLocation.tagLine);
    if (!container || !target) return;
    const raf = window.requestAnimationFrame(() => {
      const containerRect = container.getBoundingClientRect();
      const targetRect = target.getBoundingClientRect();
      const targetTop = targetRect.top - containerRect.top + container.scrollTop;
      // Long Doxygen lines wrap, so measure the real DOM position rather than
      // guessing from line numbers. The live tag sits around 62% down the
      // viewport, leaving its comment context above and the function below.
      const rawOffset = Math.max(0, targetTop - container.clientHeight * 0.62);
      // Snap to a real line boundary so the first visible row is never cut in half.
      let snappedOffset: number | null = null;
      lineRefs.current.forEach((element) => {
        const top = element.getBoundingClientRect().top - containerRect.top + container.scrollTop;
        if (top >= rawOffset - 0.5 && (snappedOffset === null || top < snappedOffset)) {
          snappedOffset = top;
        }
      });
      const offset = snappedOffset ?? rawOffset;
      const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      container.scrollTo({ top: offset, behavior: reduce ? 'auto' : 'smooth' });
    });
    return () => window.cancelAnimationFrame(raf);
  }, [activeLocation?.uid, activeLocation?.tagLine, scrollSignal]);

  const modelIndex = getModelIndex(model);
  const anchorLocations = activeLocation
    ? modelIndex.allByRequirement.get(activeLocation.requirementId) ?? []
    : [];
  const activeIndex = activeLocation
    ? anchorLocations.findIndex((location) => location.uid === activeLocation.uid)
    : -1;
  const siblingLines = new Set(
    file
      ? (modelIndex.locationsByFile.get(file) ?? [])
          .filter((location) => location.uid !== activeLocation?.uid)
          .map((location) => location.tagLine)
      : [],
  );

  if (!activeLocation) {
    const filesScanned = Object.keys(model.codeContents).length;
    return (
      <section className="code-panel is-empty" aria-label="代码证据：未观测到标注">
        <header className="code-head">
          <div className="code-file">
            <span className="code-file-icon code-file-icon-empty">
              <Icon name="file" size={18} />
            </span>
            <div>
              <div className="micro-label">源码证据</div>
              <div className="code-empty-file">未定位到源码文件</div>
            </div>
          </div>
          <span className="code-mode code-mode-gap">
            <i />
            检索完成 · 无匹配
          </span>
        </header>
        <div className="code-empty-body">
          <div className="empty-scan" aria-hidden="true">
            <svg viewBox="0 0 360 224" fill="none">
              <defs>
                <radialGradient id="emptyGlow" cx=".5" cy=".5" r=".5">
                  <stop stopColor="#FFBD6D" stopOpacity=".17" />
                  <stop offset="1" stopColor="#FFBD6D" stopOpacity="0" />
                </radialGradient>
              </defs>
              <circle cx="180" cy="112" r="108" fill="url(#emptyGlow)" />
              <g stroke="#A6C9E3" opacity=".23">
                <line x1="10" y1="112" x2="350" y2="112" strokeDasharray="2 7" />
                <line x1="180" y1="4" x2="180" y2="220" strokeDasharray="2 7" />
                <ellipse cx="180" cy="112" rx="158" ry="88" />
                <ellipse cx="180" cy="112" rx="116" ry="54" strokeDasharray="1 6" />
                <ellipse cx="180" cy="112" rx="64" ry="27" strokeDasharray="3 5" />
                <circle cx="180" cy="112" r="89" strokeDasharray="1 8" />
              </g>
              <g stroke="#FFD090" strokeWidth="1.2">
                <circle cx="180" cy="112" r="24" fill="#0B1728" fillOpacity=".75" strokeDasharray="3 5" />
                <circle cx="180" cy="112" r="15" opacity=".55" />
                <path d="M180 88v-10M180 146v-10M156 112h-10M214 112h-10" opacity=".65" />
              </g>
              <circle cx="180" cy="112" r="3.3" fill="#FFD090" />
              <circle cx="126" cy="67" r="2.2" fill="#FFD090" opacity=".65" />
              <circle cx="249" cy="77" r="1.6" fill="#FFD090" opacity=".45" />
              <circle cx="237" cy="158" r="2" fill="#FFD090" opacity=".5" />
              <path d="M180 112L259 49" stroke="#FFCB82" strokeWidth=".75" opacity=".45" />
              <path d="M259 49h18M259 49v-12" stroke="#FFCB82" strokeWidth=".7" opacity=".4" />
              <text x="243" y="34" fill="#E7BF8B" fontSize="7" fontFamily="SF Mono, Menlo, monospace" letterSpacing="1.6">UNRESOLVED</text>
            </svg>
          </div>
          <div className="empty-kicker">
            <span />
            需求存在 · 无代码锚点
          </div>
          <h2>未观测到有效代码标注</h2>
          <p className="empty-lead">
            <strong>{requirement.id}</strong> 存在于 DOORS 离线快照中，
            但在 {filesScanned} 个源码文件的 {model.stats.totalAnnotations} 条 <code>@satisfies</code> 标注里，
            没有一条可解析并链接到这条需求。
          </p>
          <div className="empty-facts">
            <div>
              <span>需求来源</span>
              <strong>DOORS · {requirement.source.status === 'Approved' ? '已批准' : requirement.source.status || '未提供'}</strong>
            </div>
            <div>
              <span>有效代码锚点</span>
              <strong className="fact-gap">0 个</strong>
            </div>
            <div>
              <span>检索范围</span>
              <strong>{filesScanned} 个文件 · {model.stats.totalAnnotations} 条标注</strong>
            </div>
          </div>
          <p className="empty-note">
            <Icon name="info" size={14} />
            这是<strong>标注覆盖缺口</strong>，不等同于已确认的软件缺陷；需要补充实现并在源码中建立有效标注以闭合证据链。
          </p>
          <div className="empty-actions">
            <button type="button" className="btn btn-ghost btn-compact" onClick={onOpenGaps}>
              <Icon name="gaps" size={15} />
              查看缺口详情
              <Icon name="arrowRight" size={14} />
            </button>
            <span className="empty-hint">未生成占位实现 · 不伪造源码证据</span>
          </div>
        </div>
      </section>
    );
  }

  const total = rendered.total;
  const rangeLabel =
    typeof activeLocation.commentStartLine === 'number' && typeof activeLocation.endLine === 'number'
      ? `L${activeLocation.commentStartLine}–L${activeLocation.endLine}`
      : `L${activeLocation.tagLine ?? activeLocation.evidence ?? '?'}`;
  const dir = file!.includes('/') ? file!.slice(0, file!.lastIndexOf('/') + 1) : '';
  const base = file!.includes('/') ? file!.slice(file!.lastIndexOf('/') + 1) : file!;

  return (
    <section
      className={`code-panel ${isOrphan ? 'is-orphan' : ''}`}
      aria-label={`${file} 源码证据`}
      data-active-location={activeLocation.uid}
    >
      <header className="code-head">
        <div className="code-file">
          <span className="code-file-icon">
            <Icon name="file" size={18} />
          </span>
          <div className="code-file-copy">
            <div className="micro-label">
              源码证据
            </div>
            <div className="code-filename">
              <span className="code-dir">{dir}</span>
              <strong>{base}</strong>
            </div>
          </div>
        </div>
        <div className="code-head-actions">
          <button
            type="button"
            className="btn-locate focus-code-btn"
            aria-pressed={focusMode}
            aria-label={focusMode ? '退出专注代码，恢复三栏' : '专注代码，展开源码区域'}
            title={focusMode ? '退出专注代码（Esc）' : '专注代码（仅显示源码证据）'}
            onClick={onToggleFocus}
            data-action="toggle-focus-code"
          >
            <Icon name={focusMode ? 'close' : 'expand'} size={14} />
            <span className="focus-label">{focusMode ? '退出专注' : '专注代码'}</span>
          </button>
          <button
            type="button"
            className="icon-btn code-copy-btn"
            title="复制证据坐标 file:line"
            aria-label={`复制证据坐标 ${file}:${activeLocation.tagLine}`}
            onClick={() => onCopyCoordinate(activeLocation)}
          >
            <Icon name="copy" size={15} />
          </button>
          <button
            type="button"
            className="btn-locate"
            onClick={() => {
              const target = anchorLocations.find((loc) => loc.uid === activeLocation.uid);
              if (target) onSelectLocation(target.uid);
            }}
            title="重新定位到当前 @satisfies 标注行"
          >
            <Icon name="locate" size={14} />
            <span>定位标注</span>
            <span className="btn-locate-line">L{activeLocation.tagLine}</span>
          </button>
        </div>
      </header>

      <div className="code-meta-strip">
        <div className="code-crumb" title={activeLocation.signature || activeLocation.symbol}>
          <span className="crumb-tag">函数</span>
          <span className="crumb-symbol">{activeLocation.symbol}</span>
          <span className="crumb-args">
            {(activeLocation.signature || activeLocation.symbol || '')
              .replace(activeLocation.symbol || '', '')
              .trim()}
          </span>
        </div>
        <div className="code-location-pager" aria-label="当前需求的代码锚点">
          {anchorLocations.length > 1 && (
            <>
              <button
                type="button"
                className="pager-btn"
                aria-label="上一个实现锚点"
                onClick={() => {
                  const prev = anchorLocations[(Math.max(activeIndex, 0) - 1 + anchorLocations.length) % anchorLocations.length];
                  onSelectLocation(prev.uid);
                }}
              >
                <Icon name="chevronRight" size={12} style={{ transform: 'rotate(180deg)' }} />
              </button>
              <span className="pager-count">
                <strong>{String(Math.max(activeIndex, 0) + 1).padStart(2, '0')}</strong>
                <i>/</i>
                {String(anchorLocations.length).padStart(2, '0')}
              </span>
              <button
                type="button"
                className="pager-btn"
                aria-label="下一个实现锚点"
                onClick={() => {
                  const next = anchorLocations[(Math.max(activeIndex, 0) + 1) % anchorLocations.length];
                  onSelectLocation(next.uid);
                }}
              >
                <Icon name="chevronRight" size={12} />
              </button>
            </>
          )}
          <span className="code-mode">
            <i />
            {isOrphan ? '孤立标注' : '只读 · C11'}
          </span>
        </div>
      </div>

      <div
        className="code-scroll"
        ref={scrollRef}
        tabIndex={0}
        role="region"
        aria-label={`${file} 只读源码，第 ${activeLocation.commentStartLine ?? activeLocation.tagLine ?? '?'} 至 ${activeLocation.endLine ?? activeLocation.tagLine ?? '?'} 行为当前锚点`}
      >
        <div className="code-lines" role="presentation">
          {rendered.lines.map((nodes, index) => {
            const n = index + 1;
            const inCommentBlock =
              n >= (activeLocation.commentStartLine ?? activeLocation.tagLine ?? 0) &&
              n <= (activeLocation.commentEndLine ?? activeLocation.tagLine ?? 0);
            const isTag = n === activeLocation.tagLine;
            const isAnchor = n === (activeLocation.anchorLine ?? activeLocation.tagLine);
            const isBlock = inCommentBlock || isAnchor;
            const isSiblingTag = siblingLines.has(n);
            const classes = [
              'code-line',
              isBlock ? 'is-block' : '',
              isTag ? 'is-tag' : '',
              isAnchor ? 'is-anchor' : '',
              isSiblingTag ? 'is-sibling-tag' : '',
              isOrphan ? 'is-orphan-row' : '',
            ]
              .filter(Boolean)
              .join(' ');
            return (
              <div
                key={n}
                className={classes}
                data-line={n}
                ref={(el) => {
                  if (el) lineRefs.current.set(n, el);
                  else lineRefs.current.delete(n);
                }}
              >
                <span className="code-ln" aria-hidden="true">
                  {String(n).padStart(3, '0')}
                </span>
                <code className="code-text">{nodes.length ? nodes : '\u00a0'}</code>
              </div>
            );
          })}
        </div>
      </div>

      <footer className="code-foot">
        {isOrphan ? (
          <div className="code-foot-warn">
            <Icon name="warning" size={14} />
            <span>
              <strong>孤立标注</strong> · <code>{activeLocation.evidence}</code> 指向未在快照中定义的标识
            </span>
          </div>
        ) : (
          <div className="code-foot-hint">
            <span className="live-pip" aria-hidden="true" />
            {model.demo === true ? (
              <span>注释中的 <code>SSY-LLR</code> 标识可点击跳转</span>
            ) : (
              <span>注释中的需求编号标识可点击跳转</span>
            )}
          </div>
        )}
        <div className="code-foot-range">
          <span>{rangeLabel}</span>
          <i />
          <span>{total} 行</span>
        </div>
      </footer>
    </section>
  );
}
