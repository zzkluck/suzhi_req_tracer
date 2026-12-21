import { useMemo, useState } from 'react';
import { DispositionControl } from '../components/DispositionControl';
import { Icon, type IconName } from '../components/Icon';
import { SEVERITY_LABEL, type GapItem, type IssueItem, type OrphanItem } from '../lib/model';
import { dispositionMeta, type Disposition } from '../lib/triage';
import { useWorkspace } from '../state/workspace';

type FindingKind = 'gap' | 'orphan' | 'issue';
type RadarFilter = 'all' | FindingKind;

type Finding =
  | { kind: 'gap'; id: string; gap: GapItem }
  | { kind: 'orphan'; id: string; orphan: OrphanItem }
  | { kind: 'issue'; id: string; issue: IssueItem };

const triageTone = (d: Disposition): string => dispositionMeta(d).tone;

export function RadarView() {
  const { model, index, radarFocus, setRadarFocus, openStudio, openGraph, triage, resetTriage, notify } = useWorkspace();
  const [filter, setFilter] = useState<RadarFilter>('all');

  const allFindings = useMemo<Finding[]>(
    () => [
      ...model.gaps.map((gap) => ({ kind: 'gap' as const, id: gap.id, gap })),
      ...model.orphans.map((orphan) => ({ kind: 'orphan' as const, id: orphan.id, orphan })),
      ...model.issues.map((issue) => ({ kind: 'issue' as const, id: issue.id, issue })),
    ],
    [model.gaps, model.orphans, model.issues],
  );
  const visible = filter === 'all' ? allFindings : allFindings.filter((f) => f.kind === filter);
  const selected = visible.find((f) => f.kind === radarFocus?.kind && f.id === radarFocus?.id) ?? visible[0] ?? null;

  const actionable = allFindings.filter((f) => f.kind !== 'issue');
  const marked = actionable.filter((f) => (triage[f.id] ?? 'pending') !== 'pending').length;

  const counts: Record<RadarFilter, number> = {
    all: allFindings.length,
    gap: model.gaps.length,
    orphan: model.orphans.length,
    issue: model.issues.length,
  };

  const pickFilter = (next: RadarFilter) => {
    setFilter(next);
    const pool = next === 'all' ? allFindings : allFindings.filter((f) => f.kind === next);
    setRadarFocus(pool[0] ? { kind: pool[0].kind, id: pool[0].id } : null);
  };

  const pickFinding = (f: Finding) => setRadarFocus({ kind: f.kind, id: f.id });

  const filterTabs: Array<{ id: RadarFilter; label: string }> = [
    { id: 'all', label: '全部' },
    { id: 'gap', label: '追溯缺口' },
    { id: 'orphan', label: '孤立引用' },
    { id: 'issue', label: '引擎提示' },
  ];

  return (
    <div className="view radar-view" aria-labelledby="radar-title">
      <header className="radar-head">
        <div className="studio-title-block">
          <div className="eyebrow">缺口与异常处置</div>
          <h1 id="radar-title" className="studio-title">
            覆盖与缺口 <span className="studio-title-cn">缺口与异常清单</span>
          </h1>
        </div>
        <div className="radar-head-note">
          <Icon name="shieldAlert" size={15} />
          <span>
            这里专门呈现<strong>没有连上的证据</strong>：追溯缺口与孤立引用方向相反，必须分开审查。
          </span>
        </div>
      </header>

      <section className="radar-summary" aria-label="异常类别统计">
        <button
          type="button"
          className={`radar-summary-card tone-amber${filter === 'gap' ? ' is-active' : ''}`}
          aria-pressed={filter === 'gap'}
          onClick={() => pickFilter('gap')}
        >
          <span className="rsc-glow" aria-hidden="true" />
          <span className="rsc-icon"><Icon name="shieldAlert" size={21} /></span>
          <span className="rsc-main">
            <span className="eyebrow eyebrow-amber">TRACE GAPS · 需求侧缺失</span>
            <span className="rsc-title">追溯缺口</span>
            <span className="rsc-desc">DOORS 中存在 LLR，但扫描源码里没有有效 <code>@satisfies</code> 锚点指向它。</span>
          </span>
          <span className="rsc-number-wrap">
            <span className="rsc-number mono">{String(model.gaps.length).padStart(2, '0')}</span>
            <span className="rsc-unit">条 · 需处置</span>
          </span>
          <span className="rsc-foot">查看 {model.gaps.length} 条缺口 <Icon name="arrowRight" size={13} /></span>
        </button>

        <button
          type="button"
          className={`radar-summary-card tone-rose${filter === 'orphan' ? ' is-active' : ''}`}
          aria-pressed={filter === 'orphan'}
          onClick={() => pickFilter('orphan')}
        >
          <span className="rsc-glow" aria-hidden="true" />
          <span className="rsc-icon"><Icon name="alertOctagon" size={21} /></span>
          <span className="rsc-main">
            <span className="eyebrow eyebrow-rose">ORPHAN REFERENCES · 代码侧悬空</span>
            <span className="rsc-title">孤立引用</span>
            <span className="rsc-desc">代码中写了 <code>@satisfies</code>，但引用的 LLR 编号不在当前 DOORS 基线中。</span>
          </span>
          <span className="rsc-number-wrap">
            <span className="rsc-number mono">{String(model.orphans.length).padStart(2, '0')}</span>
            <span className="rsc-unit">处 · 需核对</span>
          </span>
          <span className="rsc-foot">查看 {model.orphans.length} 处孤立引用 <Icon name="arrowRight" size={13} /></span>
        </button>

        <button
          type="button"
          className={`radar-summary-card tone-violet rsc-observations${filter === 'issue' ? ' is-active' : ''}`}
          aria-pressed={filter === 'issue'}
          onClick={() => pickFilter('issue')}
        >
          <span className="rsc-glow" aria-hidden="true" />
          <span className="rsc-icon"><Icon name="spark" size={21} /></span>
          <span className="rsc-main">
            <span className="eyebrow">ENGINE OBSERVATIONS</span>
            <span className="rsc-title">引擎提示</span>
            <span className="rsc-desc">评审辅助观察，<strong>不计入</strong>缺口数或覆盖率统计，需要人工判断是否采纳。</span>
          </span>
          <span className="rsc-number-wrap">
            <span className="rsc-number mono">{String(model.issues.length).padStart(2, '0')}</span>
            <span className="rsc-unit">项 · 参考</span>
          </span>
          <span className="rsc-foot">查看 {model.issues.length} 项提示 <Icon name="arrowRight" size={13} /></span>
        </button>
      </section>

      <div className="radar-grid">
        <section className="panel radar-list-panel" aria-label="发现清单">
          <div className="radar-list-head">
            <div className="radar-list-title-row">
              <div>
                <div className="eyebrow">FINDINGS REGISTER · 发现清单</div>
                <h2 className="panel-title panel-title-sm">待审查的缺口与异常</h2>
              </div>
              <span className="radar-list-total mono">
                {visible.length}
                <span>/{allFindings.length}</span>
              </span>
            </div>
            <div className="radar-tabs" role="group" aria-label="按异常类别筛选">
              {filterTabs.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  className={`radar-tab tone-${t.id}${filter === t.id ? ' is-active' : ''}`}
                  aria-pressed={filter === t.id}
                  onClick={() => pickFilter(t.id)}
                >
                  {t.label}
                  <span className="mono">{counts[t.id]}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="radar-list" data-testid="radar-list">
            {visible.length === 0 && (
              <div className="empty-state radar-empty" role="status">
                <span className="empty-icon"><Icon name="radar" size={22} /></span>
                <div className="empty-title">这个类别下没有记录</div>
                <div className="empty-desc">没有记录并不等于验证充分——请结合需求、测试与评审证据独立判断。也可以切换到“全部”查看其他发现。</div>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => pickFilter('all')}>查看全部发现</button>
              </div>
            )}
            {visible.map((f) => {
              const isActive = selected?.kind === f.kind && selected?.id === f.id;
              const d = triage[f.id] ?? 'pending';
              const meta = dispositionMeta(d);
              if (f.kind === 'gap') {
                const g = f.gap;
                return (
                  <button
                    key={`gap-${g.id}`}
                    type="button"
                    className={`finding-item kind-gap sev-${g.severity}${isActive ? ' is-active' : ''}`}
                    onClick={() => pickFinding(f)}
                    aria-pressed={isActive}
                    data-finding-kind="gap"
                    data-finding-req={g.requirementId}
                    data-finding-id={g.id}
                  >
                    <span className="fi-rail" aria-hidden="true" />
                    <span className="fi-icon"><Icon name="shieldAlert" size={18} /></span>
                    <span className="fi-body">
                      <span className="fi-top">
                        <span className="fi-id mono">{g.requirementId}</span>
                        <span className="fi-kind-chip chip-amber">追溯缺口</span>
                        <span className="fi-sev">缺口 · DOORS 有 LLR</span>
                        <span className={`sev-pill sev-${g.severity}`}>
                          <span className="sev-dot" />{SEVERITY_LABEL[g.severity]}
                        </span>
                      </span>
                      <span className="fi-title">{g.title}</span>
                      <span className="fi-snippet">{g.reason}</span>
                      <span className="fi-foot">
                        <span className={`disposition-mini tone-${meta.tone}`}>
                          <span className="disp-dot" />
                          {meta.label}
                        </span>
                        <span className="fi-open">查看证据与建议 <Icon name="chevronRight" size={13} /></span>
                      </span>
                    </span>
                  </button>
                );
              }
              if (f.kind === 'orphan') {
                const o = f.orphan;
                return (
                  <button
                    key={`orphan-${o.id}`}
                    type="button"
                    className={`finding-item kind-orphan sev-${o.severity}${isActive ? ' is-active' : ''}`}
                    onClick={() => pickFinding(f)}
                    aria-pressed={isActive}
                    data-finding-kind="orphan"
                    data-finding-req={o.requirementId}
                    data-finding-id={o.id}
                  >
                    <span className="fi-rail" aria-hidden="true" />
                    <span className="fi-icon"><Icon name="alertOctagon" size={18} /></span>
                    <span className="fi-body">
                      <span className="fi-top">
                        <span className="fi-id mono">{o.requirementId}</span>
                        <span className="fi-kind-chip chip-rose">孤立引用</span>
                        <span className="fi-sev">代码 · 标注悬空</span>
                        <span className={`sev-pill sev-${o.severity}`}>
                          <span className="sev-dot" />{SEVERITY_LABEL[o.severity]}
                        </span>
                      </span>
                      <span className="fi-title">
                        代码标注引用了未知 LLR · <span className="mono">{o.symbol}</span>
                      </span>
                      <span className="fi-snippet">
                        @satisfies {o.rawValue} 出现在 {o.file}:{o.line}，但当前 DOORS 基线中不存在该编号。
                      </span>
                      <span className="fi-foot">
                        <span className={`disposition-mini tone-${meta.tone}`}>
                          <span className="disp-dot" />
                          {meta.label}
                        </span>
                        <span className="fi-open">核对引用证据 <Icon name="chevronRight" size={13} /></span>
                      </span>
                    </span>
                  </button>
                );
              }
              const issue = f.issue;
              return (
                <button
                  key={`issue-${issue.id}`}
                  type="button"
                  className={`finding-item kind-issue sev-${issue.severity}${isActive ? ' is-active' : ''}`}
                  onClick={() => pickFinding(f)}
                  aria-pressed={isActive}
                  data-finding-kind="issue"
                  data-finding-id={issue.id}
                >
                  <span className="fi-rail" aria-hidden="true" />
                  <span className="fi-icon"><Icon name="spark" size={18} /></span>
                  <span className="fi-body">
                    <span className="fi-top">
                      <span className="fi-id mono">{issue.id}</span>
                      <span className="fi-kind-chip chip-violet">引擎提示</span>
                      <span className="fi-sev">评审观察 · 不计入覆盖率</span>
                      <span className={`sev-pill sev-${issue.severity}`}>
                        <span className="sev-dot" />{SEVERITY_LABEL[issue.severity]}
                      </span>
                    </span>
                    <span className="fi-title">{issue.title}</span>
                    <span className="fi-snippet">{issue.detail || issue.evidence || '这是引擎生成的评审提示，请人工判断是否采纳。'}</span>
                    <span className="fi-foot">
                      <span className={`disposition-mini tone-${meta.tone}`}>
                        <span className="disp-dot" />
                        {meta.label}
                      </span>
                      <span className="fi-open">查看证据与建议 <Icon name="chevronRight" size={13} /></span>
                    </span>
                  </span>
                </button>
              );
            })}
          </div>

          <footer className="radar-list-foot">
            <span className="radar-marked">
              <Icon name="sliders" size={12} />
              本地评审标记：<strong className="mono">{marked}</strong> / {actionable.length} 项已标记
            </span>
            {marked > 0 && (
              <button
                type="button"
                className="link-btn link-btn-quiet"
                onClick={() => {
                  resetTriage();
                  notify({ message: '已重置本地评审标记', detail: '所有缺口与孤立引用恢复为“待评审”；不会影响模型数据。', tone: 'info' });
                }}
              >
                <Icon name="refresh" size={12} />
                重置本地标记
              </button>
            )}
          </footer>
        </section>

        <section className="panel radar-detail-panel" aria-label="选中发现的证据详情" data-testid="radar-detail">
          <div className="radar-detail-scroll" tabIndex={0}>
            {!selected && (
              <div className="empty-state radar-empty" role="status">
                <span className="empty-icon"><Icon name="radar" size={24} /></span>
                <div className="empty-title">当前模型没有缺口或异常记录</div>
                <div className="empty-desc">
                  这只是一个空清单，不是“合规”或“验证充分”的结论。请回到证据与审计核对模型来源、规则边界与人工评审范围。
                </div>
              </div>
            )}
            {selected?.kind === 'gap' && <GapDetail gap={selected.gap} />}
            {selected?.kind === 'orphan' && <OrphanDetail orphan={selected.orphan} />}
            {selected?.kind === 'issue' && <IssueDetail issue={selected.issue} />}
          </div>
        </section>
      </div>
    </div>
  );

  function reqLine(reqId: string): { title: string; moduleVersion: string; doorsStatus: string; modified: string } {
    const req = index.reqById.get(reqId);
    return {
      title: req?.title ?? '',
      moduleVersion: req?.moduleVersion ?? '',
      doorsStatus: req?.doorsStatus ?? '未标注',
      modified: req?.modified ?? '',
    };
  }

  function GapDetail({ gap }: { gap: GapItem }) {
    const req = reqLine(gap.requirementId);
    void req;
    return (
      <article className="rd-article">
        <header className="rd-head tone-amber">
          <div className="rd-head-glow" aria-hidden="true" />
          <span className="rd-head-icon"><Icon name="shieldAlert" size={25} /></span>
          <div className="rd-head-copy">
            <div className="eyebrow eyebrow-amber">TRACE GAP · 追溯缺口</div>
            <div className="rd-id-row">
              <h2 className="rd-id mono">{gap.requirementId}</h2>
              <span className="status-pill pill-gap"><Icon name="shieldAlert" size={13} />追溯缺口</span>
            </div>
            <h3 className="rd-title">{gap.title}</h3>
          </div>
          <span className={`sev-pill sev-${gap.severity} rd-sev`}><span className="sev-dot" />{SEVERITY_LABEL[gap.severity]}</span>
        </header>

        <div className="rd-body">
          <div className="rd-contrast">
            <div className="rd-contrast-item is-amber">
              <div className="rd-contrast-k"><Icon name="database" size={13} />DOORS 侧：需求存在</div>
              <p>对象 <strong className="mono">{gap.requirementId}</strong> 存在于基线快照中，状态为 <strong>{req.doorsStatus}</strong>。</p>
            </div>
            <div className="rd-contrast-arrow" aria-hidden="true"><Icon name="chevronRight" size={16} /></div>
            <div className="rd-contrast-item is-broken">
              <div className="rd-contrast-k"><Icon name="anchor" size={13} />代码侧：锚点缺失</div>
              <p>扫描范围内<strong>没有任何有效 <code>@satisfies</code> 标注</strong>指向该需求；有效锚点数 = <strong className="mono rd-amber-text">0</strong>。</p>
            </div>
          </div>

          <section className="rd-section-card is-evidence">
            <div className="rd-block-head">
              <span className="rd-block-title"><Icon name="info" size={14} />证据说明</span>
              <span className="rd-block-en mono">EVIDENCE</span>
            </div>
            <p className="rd-main-text">{gap.reason}</p>
            <dl className="rd-facts">
              <div><dt>需求标题</dt><dd>{req.title || gap.title}</dd></div>
              <div><dt>DOORS 对象状态</dt><dd>{req.doorsStatus}</dd></div>
              <div><dt>模块版本</dt><dd className="mono">{req.moduleVersion ? `v${req.moduleVersion}` : '—'}</dd></div>
              <div><dt>最近修改</dt><dd className="mono">{req.modified || '—'}</dd></div>
              <div><dt>有效 @satisfies 锚点</dt><dd className="mono rd-amber-text">0</dd></div>
              <div><dt>缺口类别</dt><dd className="mono">{gap.category || 'missing-anchor'}</dd></div>
            </dl>
            {gap.impact && (
              <div className="rd-impact"><Icon name="alertTriangle" size={13} /><span>{gap.impact}</span></div>
            )}
          </section>

          <section className="rd-next-card">
            <div className="rd-block-head">
              <span className="rd-block-title"><Icon name="arrowUpRight" size={14} />建议下一步</span>
              <span className="rd-block-en mono">RECOMMENDED NEXT STEP</span>
            </div>
            <p className="rd-main-text">{gap.recommendation}</p>
            <div className="rd-next-hint">
              <Icon name="info" size={12} />
              缺口不等于“没有实现”：也可能是实现位于其他单元、由供应方提供，或标签漏写。结论须由人工评审记录。
            </div>
          </section>

          <div className="rd-actions">
            <button type="button" className="btn btn-primary btn-sm btn-glow" onClick={() => openStudio(gap.requirementId)}>
              <Icon name="studio" size={14} />
              在追溯工作台中打开需求
              <Icon name="arrowRight" size={13} />
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => openGraph({ kind: 'requirement', id: gap.requirementId })}>
              <Icon name="graph" size={14} />
              在图谱中查看缺口节点
            </button>
          </div>

          <section className="rd-triage" aria-label="本地处置状态">
            <div className="rd-triage-head">
              <span className="eyebrow">LOCAL DISPOSITION · 处置状态</span>
              <span className="local-only-tag"><Icon name="lock" size={10} />仅本地工作区</span>
            </div>
            <DispositionControl targetId={gap.id} />
          </section>

          <footer className="rd-foot">
            <Icon name="shieldCheck" size={13} />
            本页仅呈现标注证据的缺口。处置标记不会写回 DOORS，也不是评审批准、电子签名或关闭记录。
          </footer>
        </div>
      </article>
    );
  }

  function OrphanDetail({ orphan }: { orphan: OrphanItem }) {
    const loc = orphan.location ?? index.locationByUid.get(orphan.uid);
    return (
      <article className="rd-article">
        <header className="rd-head tone-rose">
          <div className="rd-head-glow" aria-hidden="true" />
          <span className="rd-head-icon"><Icon name="alertOctagon" size={25} /></span>
          <div className="rd-head-copy">
            <div className="eyebrow eyebrow-rose">ORPHAN REFERENCE · 孤立引用</div>
            <div className="rd-id-row">
              <h2 className="rd-id mono is-rose">{orphan.requirementId}</h2>
              <span className="status-pill pill-orphan"><Icon name="alertOctagon" size={13} />孤立引用</span>
            </div>
            <h3 className="rd-title">代码标注引用了当前 DOORS 基线中不存在的 LLR</h3>
          </div>
          <span className={`sev-pill sev-${orphan.severity} rd-sev`}><span className="sev-dot" />{SEVERITY_LABEL[orphan.severity]}</span>
        </header>

        <div className="rd-body">
          <div className="rd-contrast">
            <div className="rd-contrast-item is-ghost">
              <div className="rd-contrast-k"><Icon name="database" size={13} />DOORS 侧：没有对应对象</div>
              <p><strong className="mono">{orphan.requirementId}</strong> 不在当前基线快照的 {model.stats.requirements} 个 LLR 对象中，无法归属到任何已批准需求。</p>
            </div>
            <div className="rd-contrast-arrow is-rose" aria-hidden="true"><Icon name="arrowLeft" size={16} /></div>
            <div className="rd-contrast-item is-orphan">
              <div className="rd-contrast-k"><Icon name="fileCode" size={13} />代码侧：标注悬空</div>
              <p>源文件 <strong className="mono">{orphan.file}:{orphan.line}</strong> 的符号 <strong className="mono">{orphan.symbol}</strong> 上存在 <code>@satisfies {orphan.rawValue}</code> 标注。</p>
            </div>
          </div>

          <div className="rd-direction-note">
            <span className="rd-direction-ic"><Icon name="branch" size={16} /></span>
            <div>
              <strong>与追溯缺口方向相反</strong>
              <p>缺口是“DOORS 有需求，但代码里找不到锚点”；孤立引用是“代码写了锚点，但 DOORS 里找不到需求”。孤立引用<strong>不计入有效锚点</strong>，也不增加覆盖率。</p>
            </div>
          </div>

          <section className="rd-section-card is-evidence is-rose">
            <div className="rd-block-head">
              <span className="rd-block-title"><Icon name="info" size={14} />引用证据</span>
              <span className="rd-block-en mono">CITATION EVIDENCE</span>
            </div>
            <p className="rd-main-text">{orphan.evidence}</p>
            <dl className="rd-facts">
              <div><dt>标注原始值</dt><dd className="mono rd-rose-text">{orphan.tag} {orphan.rawValue}</dd></div>
              <div><dt>代码位置</dt><dd className="mono">{orphan.file}:{orphan.line}</dd></div>
              <div><dt>所在函数 / 符号</dt><dd className="mono">{orphan.symbol}</dd></div>
              <div><dt>定位 UID</dt><dd className="mono">{orphan.uid}</dd></div>
              <div><dt>解析结果</dt><dd>DOORS 快照中无此对象</dd></div>
              <div><dt>类别</dt><dd className="mono">{orphan.category || 'unknown-llr'}</dd></div>
            </dl>
            {loc?.signature && <div className="rd-signature mono" title={loc.signature}>{loc.signature}</div>}
          </section>

          <section className="rd-next-card is-rose">
            <div className="rd-block-head">
              <span className="rd-block-title"><Icon name="arrowUpRight" size={14} />建议下一步</span>
              <span className="rd-block-en mono">RECOMMENDED NEXT STEP</span>
            </div>
            <p className="rd-main-text">{orphan.recommendation}</p>
            <div className="rd-next-hint">
              <Icon name="info" size={12} />
              常见原因：旧版或已作废的需求编号未同步清理；“近似编号”录入错误（如多写/少写一位）。请以受控需求基线为准核对。
            </div>
          </section>

          <div className="rd-actions">
            <button
              type="button"
              className="btn btn-primary btn-sm btn-glow"
              onClick={() => openStudio(undefined, { orphanUid: orphan.uid })}
            >
              <Icon name="studio" size={14} />
              在追溯工作台中审查源码
              <Icon name="arrowRight" size={13} />
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => openGraph({ kind: 'location', id: orphan.location?.uid ?? orphan.uid })}
            >
              <Icon name="graph" size={14} />
              在图谱中查看孤立节点
            </button>
          </div>

          <section className="rd-triage" aria-label="本地处置状态">
            <div className="rd-triage-head">
              <span className="eyebrow">LOCAL DISPOSITION · 处置状态</span>
              <span className="local-only-tag"><Icon name="lock" size={10} />仅本地工作区</span>
            </div>
            <DispositionControl targetId={orphan.id} />
          </section>

          <footer className="rd-foot">
            <Icon name="shieldCheck" size={13} />
            孤立引用属于代码标注治理问题：修复标签或更新基线前，该标注不能作为任何需求的有效追溯证据。
          </footer>
        </div>
      </article>
    );
  }

  function IssueDetail({ issue }: { issue: IssueItem }) {
    const iconName: IconName = issue.severity === 'minor' ? 'alertTriangle' : 'spark';
    const relatedReqId = model.requirements.find((r) => r.id === issue.requirementId)?.id ?? issue.requirementIds.find((id) => index.reqById.has(id)) ?? '';
    const relatedOrphan = model.orphans.find((o) => o.requirementId === issue.requirementId || o.uid === issue.requirementId || issue.requirementIds.includes(o.requirementId)) ?? null;
    return (
      <article className="rd-article">
        <header className="rd-head tone-violet">
          <div className="rd-head-glow" aria-hidden="true" />
          <span className="rd-head-icon"><Icon name={iconName} size={25} /></span>
          <div className="rd-head-copy">
            <div className="eyebrow">ENGINE OBSERVATION · 引擎提示</div>
            <div className="rd-id-row">
              <h2 className="rd-id rd-id-issue mono">{issue.id}</h2>
              <span className="status-pill pill-info"><Icon name="spark" size={13} />评审观察</span>
            </div>
            <h3 className="rd-title">{issue.title}</h3>
          </div>
          <span className={`sev-pill sev-${issue.severity} rd-sev`}><span className="sev-dot" />{SEVERITY_LABEL[issue.severity]}</span>
        </header>

        <div className="rd-body">
          <div className="rd-direction-note is-violet">
            <span className="rd-direction-ic"><Icon name="info" size={16} /></span>
            <div>
              <strong>这是提示，不是缺陷计数</strong>
              <p>引擎提示用于引导人工评审关注点，<strong>不改变</strong>缺口数、孤立引用数或标注覆盖率。它既不是不符合项，也不是自动生成的通过结论。</p>
            </div>
          </div>

          <section className="rd-section-card is-evidence is-violet">
            <div className="rd-block-head">
              <span className="rd-block-title"><Icon name="book" size={14} />观察详情</span>
              <span className="rd-block-en mono">OBSERVATION DETAIL</span>
            </div>
            <p className="rd-main-text">{issue.detail || '模型未提供该提示的详细说明。'}</p>
            {issue.evidence && (
              <div className="rd-quote">
                <span className="rd-quote-k">证据摘录 · EVIDENCE</span>
                <pre className="mono">{issue.evidence}</pre>
              </div>
            )}
            <dl className="rd-facts">
              <div><dt>提示类别</dt><dd className="mono">{issue.kind || 'observation'}</dd></div>
              <div><dt>关联需求</dt><dd className="mono">{issue.requirementIds.length > 0 ? issue.requirementIds.join(' · ') : '—'}</dd></div>
              {issue.file && <div><dt>相关源码位置</dt><dd className="mono">{issue.file}{issue.line ? `:${issue.line}` : ''}</dd></div>}
              <div><dt>计入覆盖率</dt><dd>否 · 仅作评审提示</dd></div>
            </dl>
          </section>

          <section className="rd-next-card is-violet">
            <div className="rd-block-head">
              <span className="rd-block-title"><Icon name="arrowUpRight" size={14} />建议下一步</span>
              <span className="rd-block-en mono">RECOMMENDED NEXT STEP</span>
            </div>
            <p className="rd-main-text">{issue.recommendation || '在人工评审中判断该提示是否适用，并记录结论与所需补充证据。'}</p>
          </section>

          <div className="rd-actions">
            {relatedReqId && (
              <button type="button" className="btn btn-primary btn-sm btn-glow" onClick={() => openStudio(relatedReqId)}>
                <Icon name="studio" size={14} />
                在追溯工作台中查看相关需求
                <Icon name="arrowRight" size={13} />
              </button>
            )}
            {!relatedReqId && relatedOrphan && (
              <button type="button" className="btn btn-primary btn-sm btn-glow" onClick={() => openStudio(undefined, { orphanUid: relatedOrphan.uid })}>
                <Icon name="studio" size={14} />
                在 Trace Studio 中审查对应孤立引用
                <Icon name="arrowRight" size={13} />
              </button>
            )}
            {!relatedReqId && relatedOrphan && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => openGraph({ kind: 'location', id: relatedOrphan.location?.uid ?? relatedOrphan.uid })}>
                <Icon name="graph" size={14} />
                在图谱中定位孤立节点
              </button>
            )}
            {relatedReqId && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => openGraph({ kind: 'requirement', id: relatedReqId })}>
                <Icon name="graph" size={14} />
                在图谱中定位相关节点
              </button>
            )}
          </div>

          <section className="rd-triage" aria-label="本地评审标记">
            <div className="rd-triage-head">
              <span className="eyebrow">LOCAL DISPOSITION · 本地评审标记</span>
              <span className="local-only-tag"><Icon name="lock" size={10} />仅本地工作区</span>
            </div>
            <DispositionControl targetId={issue.id} />
          </section>

          <footer className="rd-foot">
            <Icon name="shieldCheck" size={13} />
            引擎提示是自动扫描的辅助观察。是否采纳、如何补充验证证据，须由人工评审决定并留痕。
          </footer>
        </div>
      </article>
    );
  }
}
