import { useEffect, useMemo, useState } from 'react';
import type { ToastMessage, TraceModel, ViewId } from '../types';
import { getLinkedLocations, isDemoModel, ordinalFromId } from '../data/model';
import { Icon } from '../components/Icons';
import { VerificationCoverage } from '../components/VerificationCoverage';

type TriageFilter = 'all' | 'gap' | 'orphan';

interface AnomalyRow {
  key: string;
  kind: 'gap' | 'orphan';
  id: string;
  title: string;
  reason: string;
  detail: string;
  sourcePrimary: string;
  sourceSecondary: string;
  actionLabel: string;
  requirementId: string;
  locationUid?: string;
}

/**
 * 覆盖与缺口: a calm triage list. The two anomaly types are kept conceptually
 * separate — a missing annotation on a real LLR is not an undefined reference.
 */
export function Coverage({
  model,
  initialFilter = 'all',
  focusId,
  onOpenRequirement,
  onNavigate,
  onNotify,
}: {
  model: TraceModel;
  initialFilter?: TriageFilter;
  focusId?: string;
  onOpenRequirement: (requirementId: string, locationUid?: string) => void;
  onNavigate: (view: ViewId) => void;
  onNotify: (title: string, detail?: string, tone?: ToastMessage['tone']) => void;
}) {
  const [filter, setFilter] = useState<TriageFilter>(initialFilter);
  useEffect(() => setFilter(initialFilter), [initialFilter]);

  const anomalies = useMemo<AnomalyRow[]>(() => {
    const gaps: AnomalyRow[] = model.gaps.map((gap) => ({
      key: `gap-${gap.requirementId}`,
      kind: 'gap',
      id: gap.requirementId,
      title: gap.title,
      reason: '未找到有效的代码锚点',
      detail: '需求已进入 DOORS 快照，但没有可解析并链接到它的 @satisfies 标注。',
      sourcePrimary: '未定位到源码位置',
      sourceSecondary: `${Object.keys(model.codeContents).length} 个源码文件已检索 · 0 个匹配`,
      actionLabel: '查看需求',
      requirementId: gap.requirementId,
    }));
    const orphans: AnomalyRow[] = model.orphans.map((orphan) => ({
      key: `orphan-${orphan.requirementId}`,
      kind: 'orphan',
      id: orphan.requirementId,
      title: '引用了不存在的需求编号',
      reason: '源码标注无法闭合到任何已定义的需求',
      detail: '源码里声明了 @satisfies 关系，但该编号不在 DOORS 快照或已导入文档中。',
      sourcePrimary: `${orphan.file}:${orphan.line}`,
      sourceSecondary: orphan.symbol,
      actionLabel: '查看代码位置',
      requirementId: orphan.requirementId,
      locationUid: orphan.uid,
    }));
    return [...gaps, ...orphans];
  }, [model]);

  const counts = {
    all: anomalies.length,
    gap: anomalies.filter((item) => item.kind === 'gap').length,
    orphan: anomalies.filter((item) => item.kind === 'orphan').length,
  };
  const visible = anomalies.filter((item) => filter === 'all' || item.kind === filter);
  const { stats } = model;
  const isDemo = isDemoModel(model);
  const gapDefinitionIds = model.gaps.slice(0, 2).map((gap) => gap.requirementId).join(' · ') || '—';
  const orphanDefinitionId = model.orphans[0]?.requirementId ?? '—';

  return (
    <main className="view coverage-view page-view" data-view="coverage">
      <div className="coverage-page-container">
        <header className="page-heading">
          <div className="page-heading-copy">
            <h1>覆盖与缺口</h1>
            <p>
              实现锚定（<code>@satisfies</code>）：查看未建立代码锚点的需求（缺口）与孤立引用；CI 验证（<code>@verifies</code>）在下方的独立口径中单列，不改变这里的覆盖数值。
            </p>
          </div>
          <div className="page-heading-side">
            <span className="coverage-count-summary">
              <strong>{counts.all}</strong> 项待处理
              <i />
              基线 {model.project?.baseline || '—'}
            </span>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => onNavigate('assurance')}>
              查看证据报告
              <Icon name="arrowRight" size={14} />
            </button>
          </div>
        </header>

        <div className="coverage-page-grid">
          <div className="coverage-main">
          <section
            className="overview-card triage-card"
            aria-label="实现锚定异常清单"
            data-coverage-scope="implementation"
          >
            <div className="triage-toolbar">
              <div className="seg-control triage-seg" role="group" aria-label="按异常类型筛选">
                {(
                  [
                    ['all', '全部', counts.all, 'all'],
                    ['gap', '缺口', counts.gap, 'gap'],
                    ['orphan', '孤立引用', counts.orphan, 'orphan'],
                  ] as const
                ).map(([id, label, count, dot]) => (
                  <button
                    key={id}
                    type="button"
                    className={`seg-btn triage-seg-btn ${filter === id ? 'is-active' : ''}`}
                    aria-pressed={filter === id}
                    onClick={() => setFilter(id)}
                    data-triage-filter={id}
                  >
                    <i className={`triage-dot triage-dot-${dot}`} aria-hidden="true" />
                    {label}
                    <span>{count}</span>
                  </button>
                ))}
              </div>
              <span className="triage-hint">实现锚定（@satisfies）口径 · 缺口与孤立引用分别处置</span>
            </div>

            <div className="triage-table-wrap">
              <table className="triage-table">
                <thead>
                  <tr>
                    <th className="triage-col-type">类型</th>
                    <th className="triage-col-object">对象</th>
                    <th className="triage-col-reason">原因</th>
                    <th className="triage-col-source">来源 / 位置</th>
                    <th className="triage-col-action"><span className="sr-only">操作</span></th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((item) => (
                    <tr
                      key={item.key}
                      className={`triage-row triage-row-${item.kind} ${focusId === item.id ? 'is-focused' : ''}`}
                      data-anomaly={item.id}
                    >
                      <td className="triage-col-type">
                        <span className={`triage-type triage-type-${item.kind}`}>
                          <Icon name={item.kind === 'gap' ? 'warning' : 'slash'} size={14} />
                          {item.kind === 'gap' ? '缺口' : '孤立引用'}
                        </span>
                      </td>
                      <td className="triage-col-object">
                        <button
                          type="button"
                          className="triage-object-link"
                          onClick={() => onOpenRequirement(item.requirementId, item.locationUid)}
                        >
                          {item.id}
                        </button>
                        <div className="triage-object-title">{item.title}</div>
                      </td>
                      <td className="triage-col-reason">
                        <div className="triage-reason-main">{item.reason}</div>
                        <div className="triage-reason-detail">{item.detail}</div>
                      </td>
                      <td className="triage-col-source">
                        <div className={`triage-source-main ${item.kind === 'orphan' ? 'is-code' : ''}`}>{item.sourcePrimary}</div>
                        <div className="triage-source-secondary">{item.sourceSecondary}</div>
                      </td>
                      <td className="triage-col-action">
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm triage-action-btn"
                          onClick={() => onOpenRequirement(item.requirementId, item.locationUid)}
                          data-anomaly-action={item.id}
                        >
                          {item.actionLabel}
                          <Icon name="arrowRight" size={14} />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {visible.length === 0 && (
                    <tr>
                      <td colSpan={5} className="triage-empty">
                        <Icon name="check" size={22} />
                        <strong>当前筛选下没有条目</strong>
                        <span>切换上方类型查看全部异常。</span>
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
            <footer className="triage-foot">
              <span>共 {visible.length} 条 · 全量 {counts.all} 条</span>
              <span>缺口 ≠ 已确认的软件缺陷；仅表示当前快照中的追溯关系未闭合。</span>
            </footer>
          </section>

          <VerificationCoverage model={model} onOpenRequirement={onOpenRequirement} onNotify={onNotify} />
          </div>

          <aside className="coverage-aside" aria-label="口径与分布">
            <section className="overview-card definitions-card">
              <h2>两类异常的区别</h2>
              <div className="definition-item definition-gap">
                <span className="definition-icon"><Icon name="warning" size={16} /></span>
                <div>
                  <div className="definition-title">缺口 <span>{counts.gap} 条</span></div>
                  <p>需求已定义且状态为 Approved，但源码中没有指向它的有效 <code>@satisfies</code> 标注。</p>
                  <div className="definition-ids">{gapDefinitionIds}</div>
                </div>
              </div>
              <div className="definition-divider" />
              <div className="definition-item definition-orphan">
                <span className="definition-icon"><Icon name="slash" size={16} /></span>
                <div>
                  <div className="definition-title">孤立引用 <span>{counts.orphan} 条</span></div>
                  <p>源码标注引用的编号在快照中不存在，无法归属到任何一条 LLR，也不计入有效覆盖。</p>
                  <div className="definition-ids definition-ids-danger">{orphanDefinitionId} → 未定义</div>
                </div>
              </div>
            </section>

            <section className="overview-card distribution-card">
              <div className="distribution-head">
                <h2>LLR 锚点分布</h2>
                <span>{stats.covered} / {stats.requirements} 已建立</span>
              </div>
              <div className="coverage-cells" role="group" aria-label="12 条低层需求的代码锚点状态">
                {model.requirements.map((requirement) => {
                  const count = getLinkedLocations(model, requirement.id).length;
                  const anchored = count > 0;
                  return (
                    <button
                      key={requirement.id}
                      type="button"
                      className={`coverage-cell ${anchored ? 'is-anchored' : 'is-gap'}`}
                      title={`${requirement.id} ${requirement.title} · ${anchored ? `已建立 ${count} 个代码锚点` : '缺口：未找到有效代码标注'}`}
                      aria-label={`${requirement.id} ${requirement.title}，${anchored ? `已建立 ${count} 个代码锚点` : '缺口，未找到有效代码标注'}。打开追溯工作台。`}
                      onClick={() => onOpenRequirement(requirement.id)}
                    >
                      <span>{ordinalFromId(requirement.id)}</span>
                      <Icon name={anchored ? 'check' : 'warning'} size={13} strokeWidth={anchored ? 2 : 1.7} />
                    </button>
                  );
                })}
              </div>
              <div className="distribution-legend">
                <span><i className="legend-check"><Icon name="check" size={10} strokeWidth={2.2} /></i>已建立代码锚点</span>
                <span><i className="legend-warning"><Icon name="warning" size={10} /></i>缺口</span>
              </div>
              <p className="distribution-note">点击任一编号进入追溯工作台。编号顺序与 DOORS 快照一致，不代表执行顺序。</p>
            </section>

            <div className="coverage-boundary coverage-page-boundary">
              <Icon name="info" size={15} />
              <p>
                <strong>覆盖率与异常清单均基于当前离线快照。</strong>
                {isDemo
                  ? '结果为合成演示，不构成软件缺陷结论、验证通过或适航批准。'
                  : '数据来自当前项目快照，本地导入 · 非认证证据，不构成软件缺陷结论、验证通过或适航批准。'}
              </p>
            </div>
          </aside>
        </div>
        <footer className="overview-foot">
          {isDemo
            ? '本页为合成演示；DO-178C Level C 为风格参考，不主张符合性或认证。'
            : '本页数据来自当前项目快照；本地导入 · 非认证证据，不主张符合性或认证。'}
        </footer>
      </div>
    </main>
  );
}
