import { useMemo, useState } from 'react';
import { Icon } from '../components/Icon';
import { formatUtc, SEVERITY_LABEL } from '../lib/model';
import { useWorkspace } from '../state/workspace';

type RegisterFilter = 'all' | 'covered' | 'gap';

/**
 * Task-first home page — Quiet Precision direction.
 * Answers three questions in order: which baseline am I looking at, what needs
 * attention now, and how much of the LLR baseline has a traceable code anchor.
 * Source fingerprints live in the evidence report; no decorative telemetry here.
 */
export function OverviewView() {
  const { model, index, openStudio, openRadar, setView } = useWorkspace();
  const { stats } = model;
  const [filter, setFilter] = useState<RegisterFilter>('all');
  const firstCovered = model.requirements.find((r) => (index.linkedByReq.get(r.id)?.length ?? 0) > 0)?.id ?? model.requirements[0]?.id;
  const firstGap = model.gaps[0];
  const attentionCount = model.gaps.length + model.orphans.length;

  const filtered = useMemo(() => {
    if (filter === 'all') return model.requirements;
    return model.requirements.filter((r) => ((index.linkedByReq.get(r.id)?.length ?? 0) > 0 ? 'covered' : 'gap') === filter);
  }, [filter, model.requirements, index]);

  const filters: Array<{ id: RegisterFilter; label: string; count: number }> = [
    { id: 'all', label: '全部', count: model.requirements.length },
    { id: 'covered', label: '已建立锚点', count: stats.covered },
    { id: 'gap', label: '缺口', count: stats.gaps },
  ];

  return (
    <div className="view ov-view" aria-labelledby="overview-title">
      <header className="ov-head">
        <div className="ov-title-row">
          <h1 id="overview-title" className="ov-title">
            {model.project.name}
          </h1>
          {model.demo && (
            <span className="ov-demo-tag" title="SYNTHETIC DEMO · 合成演示数据：仅用于展示工具能力，不是真实适航软件，也不构成符合性、审定或认证证据。">
              合成演示数据
            </span>
          )}
        </div>
        <p className="ov-sub">查看 {stats.requirements} 条 LLR 的代码证据覆盖情况。</p>
        <div className="ov-meta">
          <span>
            基线 <strong className="mono">{model.project.baseline}</strong>
          </span>
          <span className="ov-dot" aria-hidden="true" />
          <span>生成于 {formatUtc(model.generatedAt)}</span>
          <span className="ov-dot" aria-hidden="true" />
          <span>离线本地模型 · 证据视图</span>
        </div>
      </header>

      <section className="ov-attention" aria-labelledby="ov-attention-title">
        <div className="ov-att-head">
          <div className="ov-att-heading">
            <h2 id="ov-attention-title" className="ov-h2">
              需要关注
            </h2>
            <span className="ov-count-badge">{attentionCount} 项</span>
          </div>
          <a
            className="ov-text-link"
            href="#ov-register-title"
            onClick={(e) => {
              e.preventDefault();
              openRadar('gap', firstGap?.id);
            }}
          >
            查看全部缺口与孤立引用
            <Icon name="arrowRight" size={14} />
          </a>
        </div>
        <div className="ov-att-list">
          {model.gaps.length === 0 && model.orphans.length === 0 && (
            <div className="ov-att-empty">
              <Icon name="info" size={16} />
              <span>当前模型没有记录到缺口或孤立引用。没有记录不等于验证充分，仍须人工评审。</span>
            </div>
          )}
          {model.gaps.map((gap) => (
            <button
              key={gap.id}
              type="button"
              className="ov-att-item is-gap"
              onClick={() => openStudio(gap.requirementId)}
              aria-label={`查看缺口 ${gap.requirementId} ${gap.title} 的需求与代码证据`}
            >
              <span className="ov-att-icon">
                <Icon name="shieldAlert" size={18} />
              </span>
              <span className="ov-att-copy">
                <span className="ov-att-kicker">
                  <span className="status-pill pill-gap">
                    <Icon name="shieldAlert" size={13} />
                    缺口
                  </span>
                  <span className="mono ov-att-id">{gap.requirementId}</span>
                  <span className="ov-att-sev">{SEVERITY_LABEL[gap.severity]} · 需处置</span>
                </span>
                <span className="ov-att-title">{gap.title}</span>
                <span className="ov-att-desc">需求存在于 DOORS 基线，但扫描源码中没有指向它的有效 @satisfies 锚点。</span>
              </span>
              <span className="ov-att-action">
                查看需求
                <Icon name="arrowRight" size={14} />
              </span>
            </button>
          ))}
          {model.orphans.map((orphan) => (
            <button
              key={orphan.uid}
              type="button"
              className="ov-att-item is-orphan"
              onClick={() => openStudio(undefined, { orphanUid: orphan.uid })}
              aria-label={`查看孤立引用 ${orphan.requirementId}，位于 ${orphan.file} 第 ${orphan.line} 行`}
            >
              <span className="ov-att-icon">
                <Icon name="alertOctagon" size={18} />
              </span>
              <span className="ov-att-copy">
                <span className="ov-att-kicker">
                  <span className="status-pill pill-orphan">
                    <Icon name="alertOctagon" size={13} />
                    孤立引用
                  </span>
                  <span className="mono ov-att-id">{orphan.requirementId}</span>
                  <span className="ov-att-sev">需核对 · 标注悬空</span>
                </span>
                <span className="ov-att-title">
                  {orphan.file}:{orphan.line} 引用了不存在的需求编号
                </span>
                <span className="ov-att-desc">
                  代码符号 <span className="mono">{orphan.symbol}</span> 的 @satisfies 标注指向一个不在当前 DOORS 基线中的 LLR。
                </span>
              </span>
              <span className="ov-att-action">
                核对引用
                <Icon name="arrowRight" size={14} />
              </span>
            </button>
          ))}
        </div>
      </section>

      <section className="ov-stats" aria-label="标注覆盖情况">
        <div className="ov-coverage">
          <div className="ov-stat-label">标注覆盖率</div>
          <div className="ov-coverage-main">
            <span className="ov-pct mono">{stats.coveragePct.toFixed(1)}%</span>
            <span className="ov-frac">
              <strong className="mono">{stats.covered}</strong> / {stats.requirements} 条 LLR 已建立锚点
            </span>
          </div>
          <div
            className="ov-progress"
            role="progressbar"
            aria-label="标注覆盖率"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={stats.coveragePct}
          >
            <span className="ov-progress-fill" style={{ width: `${Math.max(0, Math.min(100, stats.coveragePct))}%` }} />
          </div>
          <p className="ov-caveat">
            <Icon name="info" size={15} />
            <span>
              <strong>标注覆盖率 ≠ 验证充分。</strong>它只说明存在可解析的 @satisfies 标签，不代表需求正确、实现一致或验证充分，也不构成合规结论。
            </span>
          </p>
        </div>
        <div className="ov-stat">
          <span className="ov-stat-label">有效代码锚点</span>
          <strong className="ov-stat-num mono">{stats.validLocations}</strong>
          <span className="ov-stat-note">处 · 共 {stats.totalAnnotations} 条 @satisfies 标注</span>
        </div>
        <div className="ov-stat">
          <span className="ov-stat-label">缺口</span>
          <strong className="ov-stat-num mono is-gap">{stats.gaps}</strong>
          <span className="ov-stat-note">条 LLR 尚未建立锚点</span>
        </div>
        <div className="ov-stat">
          <span className="ov-stat-label">孤立引用</span>
          <strong className="ov-stat-num mono is-orphan">{stats.orphanReferences}</strong>
          <span className="ov-stat-note">处 · 标注值不在当前基线</span>
        </div>
      </section>

      <div className="ov-actions">
        <button type="button" className="btn btn-primary ov-btn-primary" onClick={() => openStudio(firstCovered)}>
          进入追溯工作台
          <Icon name="arrowRight" size={16} />
        </button>
        <button type="button" className="btn btn-secondary" onClick={() => openRadar('gap', firstGap?.id)} disabled={!firstGap && model.orphans.length === 0}>
          <Icon name="radar" size={15} />
          查看缺口与孤立引用
        </button>
        <span className="ov-actions-hint">逐条查看 LLR 的需求正文、DOORS 来源与代码中的 @satisfies 锚点。</span>
      </div>

      <section className="ov-register panel" aria-labelledby="ov-reg-title">
        <div className="ov-reg-head">
          <div>
            <h2 id="ov-register-title" className="ov-h2">
              基线需求
            </h2>
            <p className="ov-reg-sub">点击任意需求进入追溯工作台，查看它的代码证据。</p>
          </div>
          <div className="ov-filters" role="group" aria-label="按锚定状态筛选需求">
            {filters.map((f) => (
              <button
                key={f.id}
                type="button"
                className={`ov-filter${filter === f.id ? ' is-active' : ''}`}
                aria-pressed={filter === f.id}
                onClick={() => setFilter(f.id)}
              >
                {f.label}
                <span className="mono">{f.count}</span>
              </button>
            ))}
          </div>
        </div>
        {filtered.length === 0 ? (
          <div className="empty-state ov-empty" role="status">
            <span className="empty-icon">
              <Icon name="search" size={22} />
            </span>
            <div className="empty-title">当前筛选条件下没有需求</div>
            <div className="empty-desc">请切换筛选查看其他需求；没有缺口并不自动意味着验证充分。</div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => setFilter('all')}>
              显示全部 {model.requirements.length} 条
            </button>
          </div>
        ) : (
          <div className="ov-table-wrap" tabIndex={0} aria-label="基线需求列表，可滚动">
            <table className="ov-table">
              <thead>
                <tr>
                  <th scope="col">需求编号</th>
                  <th scope="col">需求标题</th>
                  <th scope="col">锚点状态</th>
                  <th scope="col">有效代码锚点</th>
                  <th scope="col">
                    <span className="sr-only">操作</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((req) => {
                  const count = index.linkedByReq.get(req.id)?.length ?? 0;
                  const covered = count > 0;
                  return (
                    <tr key={req.id} className="ov-row" onClick={() => openStudio(req.id)}>
                      <td className="ov-td-id">
                        <span className="mono">{req.id}</span>
                      </td>
                      <td className="ov-td-title">{req.title}</td>
                      <td>
                        {covered ? (
                          <span className="status-pill pill-covered">
                            <Icon name="shieldCheck" size={13} />
                            已建立锚点
                          </span>
                        ) : (
                          <span className="status-pill pill-gap">
                            <Icon name="shieldAlert" size={13} />
                            缺口
                          </span>
                        )}
                      </td>
                      <td className="ov-td-count mono">{covered ? `${count} 处` : '—'}</td>
                      <td className="ov-td-open">
                        <button
                          type="button"
                          className="ov-open-btn"
                          aria-label={`打开 ${req.id} ${req.title}`}
                          onClick={(e) => {
                            e.stopPropagation();
                            openStudio(req.id);
                          }}
                        >
                          打开
                          <Icon name="chevronRight" size={14} />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <div className="ov-reg-foot">
          <span>
            显示 {filtered.length} / {model.requirements.length} 条 LLR
          </span>
          <button type="button" className="link-btn" onClick={() => setView('evidence')}>
            查看来源与生成信息
            <Icon name="arrowRight" size={13} />
          </button>
        </div>
      </section>
    </div>
  );
}
