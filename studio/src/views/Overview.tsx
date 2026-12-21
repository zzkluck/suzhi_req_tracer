import { useMemo, useState } from 'react';
import type { ToastMessage, TraceModel, ViewId } from '../types';
import { defaultStudioTarget, displayTimestamp, getLinkedLocations, isDemoModel, shortHash } from '../data/model';
import { Icon } from '../components/Icons';

type OverviewFilter = 'all' | 'anchored' | 'gap';

/**
 * The landing page is a task dashboard, not a hero: what needs attention,
 * where the evidence stands, and one obvious way into the workbench.
 */
export function Overview({
  model,
  onNavigate,
  onOpenRequirement,
  onOpenCoverage,
  onNotify,
}: {
  model: TraceModel;
  onNavigate: (view: ViewId) => void;
  onOpenRequirement: (requirementId: string, locationUid?: string) => void;
  onOpenCoverage: (filter?: 'all' | 'gap' | 'orphan', focusId?: string) => void;
  onNotify: (title: string, detail?: string, tone?: ToastMessage['tone']) => void;
}) {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<OverviewFilter>('all');
  const { stats } = model;
  const snapshot = model.sources.doorsSnapshots[0];
  const isDemo = isDemoModel(model);
  const defaultRequirementId = defaultStudioTarget(model)?.requirementId;

  const rows = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return model.requirements.filter((requirement) => {
      const count = getLinkedLocations(model, requirement.id).length;
      const status: OverviewFilter = count > 0 ? 'anchored' : 'gap';
      if (filter !== 'all' && status !== filter) return false;
      if (!needle) return true;
      return (
        requirement.id.toLowerCase().includes(needle) ||
        requirement.title.toLowerCase().includes(needle) ||
        requirement.text.toLowerCase().includes(needle)
      );
    });
  }, [filter, model, query]);

  const copyHash = (hash: string, label: string) => {
    if (!navigator.clipboard?.writeText) {
      onNotify('无法访问剪贴板', hash, 'warning');
      return;
    }
    navigator.clipboard
      .writeText(hash)
      .then(() => onNotify('已复制 SHA-256', label, 'success'))
      .catch(() => onNotify('复制未成功', '请手动选择并复制哈希值。', 'warning'));
  };

  return (
    <main className="view overview-view page-view" data-view="overview">
      <div className="overview-container">
        <header className="overview-heading">
          <div className="overview-heading-main">
            <div className="overview-title-line">
              <h1>总览</h1>
              <span className="overview-title-divider" aria-hidden="true" />
              <span className="overview-project">{model.project.name}</span>
            </div>
            <div className="overview-badges">
              {isDemo ? (
                <>
                  <span className="meta-chip meta-chip-demo">合成演示数据</span>
                  <span className="meta-chip">基线 <strong>{model.project.baseline}</strong></span>
                  <span className="meta-plain">DO-178C Level C 风格 · 合成演示</span>
                </>
              ) : (
                <>
                  <span className="meta-chip meta-chip-real">当前项目快照</span>
                  <span className="meta-chip">基线 <strong>{model.project.baseline}</strong></span>
                  <span className="meta-plain">本地导入 · 非认证证据</span>
                </>
              )}
            </div>
            <p className="overview-desc">
              查看 {stats.requirements} 条低层需求（LLR）的代码证据覆盖情况，并处理尚未建立锚点的条目。
            </p>
          </div>
          <div className="overview-generated">
            <span>数据生成于 {displayTimestamp(model.generatedAt)}</span>
            <span>本地离线 · 非认证证据</span>
          </div>
        </header>

        <div className="overview-grid">
          <div className="overview-main">
            <section className="overview-card attention-card" aria-labelledby="attention-title">
              <header className="attention-head">
                <div className="card-title-group">
                  <h2 id="attention-title">需要关注</h2>
                  <span className="attention-count">{stats.gaps + stats.orphanReferences} 项待处理</span>
                </div>
                <span className="attention-hint">证据链尚未闭合，建议优先核对</span>
              </header>
              <div className="attention-list">
                {model.gaps.map((gap) => (
                  <button
                    key={gap.requirementId}
                    type="button"
                    className="attention-row attention-gap"
                    onClick={() => onOpenCoverage('gap', gap.requirementId)}
                    data-attention={gap.requirementId}
                  >
                    <span className="attention-icon attention-icon-gap" aria-hidden="true">
                      <Icon name="warning" size={17} />
                    </span>
                    <span className="attention-copy">
                      <span className="attention-line">
                        <span className="attention-type">缺口</span>
                        <strong className="attention-id">{gap.requirementId}</strong>
                        <span className="attention-name">{gap.title}</span>
                      </span>
                      <span className="attention-reason">未找到有效的代码锚点</span>
                    </span>
                    <span className="attention-action">
                      查看缺口
                      <Icon name="arrowRight" size={15} />
                    </span>
                  </button>
                ))}
                {model.orphans.map((orphan) => (
                  <button
                    key={orphan.requirementId}
                    type="button"
                    className="attention-row attention-orphan"
                    onClick={() => onOpenRequirement(orphan.requirementId, orphan.uid)}
                    data-attention={orphan.requirementId}
                  >
                    <span className="attention-icon attention-icon-orphan" aria-hidden="true">
                      <Icon name="slash" size={17} />
                    </span>
                    <span className="attention-copy">
                      <span className="attention-line">
                        <span className="attention-type attention-type-danger">孤立引用</span>
                        <strong className="attention-id">{orphan.requirementId}</strong>
                        <span className="attention-name">引用了基线中不存在的需求编号</span>
                      </span>
                      <span className="attention-reason">
                        <code>{orphan.file}:{orphan.line}</code>
                        <span>·</span>
                        <code>{orphan.symbol}</code>
                      </span>
                    </span>
                    <span className="attention-action attention-action-danger">
                      查看代码位置
                      <Icon name="arrowRight" size={15} />
                    </span>
                  </button>
                ))}
              </div>
            </section>

            <section className="overview-card ll-card" aria-labelledby="llr-list-title">
              <header className="ll-toolbar">
                <div className="card-title-group">
                  <h2 id="llr-list-title">低层需求（LLR）</h2>
                  <span className="ll-total">{stats.requirements} 条</span>
                </div>
                <div className="ll-tools">
                  <div className="seg-control" role="group" aria-label="按代码锚点状态筛选">
                    {(
                      [
                        ['all', '全部', stats.requirements],
                        ['anchored', '已建立锚点', stats.covered],
                        ['gap', '缺口', stats.gaps],
                      ] as const
                    ).map(([id, label, count]) => (
                      <button
                        key={id}
                        type="button"
                        className={`seg-btn ${filter === id ? 'is-active' : ''}`}
                        aria-pressed={filter === id}
                        onClick={() => setFilter(id)}
                        data-overview-filter={id}
                      >
                        {label}
                        <span>{count}</span>
                      </button>
                    ))}
                  </div>
                  <label className="overview-search">
                    <Icon name="search" size={15} />
                    <span className="sr-only">搜索需求编号、标题或正文</span>
                    <input
                      type="search"
                      value={query}
                      onChange={(event) => setQuery(event.target.value)}
                      placeholder="搜索编号、标题或正文"
                      autoComplete="off"
                      spellCheck={false}
                    />
                    {query && (
                      <button
                        type="button"
                        className="overview-search-clear"
                        aria-label="清除搜索"
                        onClick={() => setQuery('')}
                      >
                        <Icon name="close" size={12} />
                      </button>
                    )}
                  </label>
                </div>
              </header>
              <div className="ll-table-wrap">
                <table className="ll-table">
                  <thead>
                    <tr>
                      <th scope="col" className="col-id">需求编号</th>
                      <th scope="col">标题</th>
                      <th scope="col" className="col-anchors">代码锚点</th>
                      <th scope="col" className="col-status">状态</th>
                      <th scope="col" className="col-go"><span className="sr-only">操作</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((requirement) => {
                      const count = getLinkedLocations(model, requirement.id).length;
                      const anchored = count > 0;
                      return (
                        <tr key={requirement.id}>
                          <td className="col-id">
                            <button
                              type="button"
                              className="ll-id-link"
                              onClick={() => onOpenRequirement(requirement.id)}
                              data-overview-row={requirement.id}
                              aria-label={`打开 ${requirement.id} ${requirement.title}`}
                            >
                              {requirement.id}
                            </button>
                          </td>
                          <td className="col-title">
                            <button
                              type="button"
                              className="ll-title-link"
                              onClick={() => onOpenRequirement(requirement.id)}
                              tabIndex={-1}
                            >
                              {requirement.title}
                            </button>
                          </td>
                          <td className="col-anchors">
                            {anchored ? (
                              <span className="anchor-count">
                                <strong>{count}</strong> 处
                              </span>
                            ) : (
                              <span className="anchor-count anchor-count-none">—</span>
                            )}
                          </td>
                          <td className="col-status">
                            {anchored ? (
                              <span className="table-status table-status-ok">
                                <Icon name="check" size={13} strokeWidth={2} />
                                已建立锚点
                              </span>
                            ) : (
                              <span className="table-status table-status-gap">
                                <Icon name="warning" size={13} />
                                缺口
                              </span>
                            )}
                          </td>
                          <td className="col-go">
                            <button
                              type="button"
                              className="row-go"
                              aria-label={`在追溯工作台打开 ${requirement.id}`}
                              tabIndex={-1}
                              onClick={() => onOpenRequirement(requirement.id)}
                            >
                              <Icon name="arrowRight" size={15} />
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                    {rows.length === 0 && (
                      <tr>
                        <td colSpan={5} className="ll-empty-cell">
                          <strong>没有找到匹配的需求</strong>
                          <span>试试编号（如 {model.requirements[0]?.id ?? '需求编号'}）或标题关键词。</span>
                          <button
                            type="button"
                            className="text-btn"
                            onClick={() => {
                              setQuery('');
                              setFilter('all');
                            }}
                          >
                            清除搜索与筛选
                          </button>
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          </div>

          <aside className="overview-aside" aria-label="覆盖摘要与来源">
            <section className="overview-card coverage-card" aria-labelledby="coverage-title">
              <header className="coverage-head">
                <h2 id="coverage-title">覆盖摘要</h2>
                <span className="coverage-scope">基线 {model.project.baseline}</span>
              </header>
              <div className="coverage-primary">
                <div className="coverage-label">标注覆盖率</div>
                <div className="coverage-number">
                  {stats.coveragePct}
                  <span>%</span>
                </div>
                <div className="coverage-caption">
                  已建立代码锚点的 LLR 占比 · {stats.covered} / {stats.requirements} 条
                </div>
                <div
                  className="coverage-progress"
                  role="progressbar"
                  aria-label="标注覆盖率"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={stats.coveragePct}
                  aria-valuetext={`${stats.coveragePct}%，${stats.covered} / ${stats.requirements} 条 LLR 已建立代码锚点`}
                >
                  <i style={{ width: `${stats.coveragePct}%` }} />
                </div>
              </div>
              <div className="coverage-stats">
                <div className="coverage-stat">
                  <strong>{stats.validLocations}</strong>
                  <span>有效代码锚点</span>
                  <small>来自 {stats.totalAnnotations} 条标注</small>
                </div>
                <div className="coverage-stat coverage-stat-warning">
                  <strong>{stats.gaps}</strong>
                  <span>缺口</span>
                  <small>未找到有效标注</small>
                </div>
                <div className="coverage-stat coverage-stat-danger">
                  <strong>{stats.orphanReferences}</strong>
                  <span>孤立引用</span>
                  <small>编号未定义</small>
                </div>
              </div>
              <div className="coverage-boundary">
                <Icon name="info" size={15} />
                <p>
                  <strong>标注覆盖率 ≠ 验证通过。</strong>
                  标注仅说明声明了可追溯关系，不等于需求正确或已获适航批准。
                </p>
              </div>
              <div className="coverage-actions">
                <button
                  type="button"
                  className="btn btn-primary btn-block"
                  disabled={!defaultRequirementId}
                  onClick={() => defaultRequirementId && onOpenRequirement(defaultRequirementId)}
                  data-action="enter-studio"
                >
                  进入追溯工作台
                  <Icon name="arrowRight" size={16} />
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-block"
                  onClick={() => onOpenCoverage('all')}
                >
                  查看覆盖与缺口
                </button>
                <button
                  type="button"
                  className="text-btn coverage-report-link"
                  onClick={() => onNavigate('assurance')}
                >
                  查看证据报告
                  <Icon name="arrowRight" size={14} />
                </button>
              </div>
            </section>

                <details className="source-details">
              <summary>
                <span className="source-summary-main">
                  <Icon name="layers" size={16} />
                  来源详情
                </span>
                <span className="source-summary-meta">
                  {model.sources.doorsSnapshots.length} 份 DOORS 快照 · {model.sources.codeFiles.length} 个源码文件
                </span>
                <Icon name="chevronRight" size={15} className="source-chevron" />
              </summary>
              <div className="source-body">
                {snapshot ? (
                  <>
                <dl className="source-kv">
                  <div><dt>DOORS 模块</dt><dd>{snapshot.module} · v{snapshot.moduleVersion}</dd></div>
                  <div><dt>离线快照</dt><dd>{snapshot.file}</dd></div>
                  <div>
                    <dt>SHA-256</dt>
                    <dd className="source-hash">
                      {snapshot.sha256}
                      <button
                        type="button"
                        className="copy-mini"
                        aria-label="复制 DOORS 快照 SHA-256"
                        onClick={() => copyHash(snapshot.sha256, snapshot.file)}
                      >
                        <Icon name="copy" size={13} />
                      </button>
                    </dd>
                  </div>
                </dl>
                <details className="source-files">
                  <summary>{model.sources.codeFiles.length} 个源码文件与 SHA-256 <Icon name="chevronRight" size={13} /></summary>
                  <ul>
                    {model.sources.codeFiles.map((file) => (
                      <li key={file.file}>
                        <code>{file.file}</code>
                        <span title={file.sha256}>{shortHash(file.sha256, 8, 6)}</span>
                      </li>
                    ))}
                  </ul>
                </details>
                <p className="source-foot">
                  {model.tool.name} v{model.tool.version} · schema {model.schemaVersion} · 生成于 {displayTimestamp(model.generatedAt)}
                </p>
                  </>
                ) : (
                  <p className="source-foot">当前项目快照未包含 DOORS 来源条目。</p>
                )}
              </div>
            </details>
          </aside>
        </div>
        <footer className="overview-foot">
          {isDemo
            ? '本页为合成演示；DO-178C Level C 为风格参考，不主张符合性或认证。标注覆盖率 ≠ 验证通过。'
            : '数据来自当前项目快照；本地导入 · 非认证证据，不主张符合性或认证。标注覆盖率 ≠ 验证通过。'}
        </footer>
      </div>
    </main>
  );
}
