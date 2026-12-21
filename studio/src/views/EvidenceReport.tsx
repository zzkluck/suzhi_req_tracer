import { useState } from 'react';
import type { ToastMessage, TraceModel } from '../types';
import {
  displayTimestamp,
  getLinkedLocations,
  isDemoModel,
  ordinalFromId,
  shortHash,
  triggerCsvDownload,
} from '../data/model';
import { BrandMark, Icon } from '../components/Icons';

/**
 * 证据报告 — a document-first, print-friendly evidence summary with explicit
 * provenance and an always-visible boundary statement beside the coverage number.
 */
export function EvidenceReport({
  model,
  onNotify,
}: {
  model: TraceModel;
  onNotify: (title: string, detail?: string, tone?: ToastMessage['tone']) => void;
}) {
  const [showFull, setShowFull] = useState(false);
  const { stats } = model;
  const snapshot = model.sources.doorsSnapshots[0];
  const isDemo = isDemoModel(model);
  const sourceRows = [
    ...model.sources.doorsSnapshots.map((item) => ({
      file: item.file,
      hash: item.sha256,
      kind: 'DOORS',
    })),
    ...model.sources.codeFiles.map((item) => ({
      file: item.file,
      hash: item.sha256,
      kind: (item.language ?? 'c').toUpperCase(),
    })),
    ...model.sources.markdownDocuments.map((item) => ({
      file: item.file,
      hash: item.sha256,
      kind: 'MD',
    })),
  ];
  const matrixRows = stats.validLocations + stats.gaps + stats.orphanReferences;

  const exportMatrix = () => {
    const filename = triggerCsvDownload(model);
    onNotify('追溯矩阵已导出', `${filename} · ${matrixRows} 行记录（含缺口与孤立引用）`, 'success');
  };

  const printReport = () => {
    setShowFull(true);
    window.setTimeout(() => window.print(), 160);
  };

  return (
    <main className="view report-view page-view" data-view="assurance">
      <div className="report-container">
        <header className="page-heading report-page-heading">
          <div className="page-heading-copy">
            <h1>证据报告</h1>
            <p>用于审阅与归档的追溯证据摘要。可导出完整矩阵，或打印为白底报告。</p>
          </div>
          <div className="report-actions">
            <button type="button" className="btn btn-secondary report-action-btn" onClick={printReport} data-action="print-report">
              <Icon name="printer" size={16} />
              打印证据报告
            </button>
            <button type="button" className="btn btn-primary report-action-btn" onClick={exportMatrix} data-action="export-csv">
              <Icon name="download" size={16} />
              导出追溯矩阵 CSV
            </button>
          </div>
        </header>

        <article className="report-sheet" aria-label="追溯证据报告">
          <div className="report-ribbon">
            <div className="report-ribbon-brand">
              <BrandMark size={24} />
              <span className="report-ribbon-name">SSY TraceWeave <em>溯织</em></span>
              <i aria-hidden="true" />
              <span className="report-ribbon-doc">追溯证据报告</span>
            </div>
            <div className="report-ribbon-right">
              <span className={`meta-chip ${isDemo ? 'meta-chip-demo' : 'meta-chip-real'}`}>{isDemo ? '合成演示数据' : '当前项目快照'}</span>
              <span className="report-ribbon-note">非认证证据 · {model.schemaVersion}</span>
            </div>
          </div>

          <div className="report-body">
            <header className="report-cover">
              <div className="report-cover-main">
                <h2>{model.project.name}</h2>
                <p>需求—代码追溯证据摘要 <span>·</span> 生成于 {displayTimestamp(model.generatedAt)}</p>
              </div>
              <div className="report-cover-baseline">
                <span>基线</span>
                <strong>{model.project.baseline}</strong>
                <small>{isDemo ? 'DO-178C Level C 风格 · 合成演示' : '本地导入 · 非认证证据'}</small>
              </div>
            </header>

            <dl className="report-meta-strip">
              <div>
                <dt>引擎</dt>
                <dd>{model.tool.name} <span>v{model.tool.version}</span></dd>
              </div>
              <div>
                <dt>DOORS 离线快照</dt>
                <dd>{snapshot ? <>{snapshot.module} <span>v{snapshot.moduleVersion}</span></> : '—'}</dd>
              </div>
              <div>
                <dt>快照日期</dt>
                <dd>{model.project.snapshotDate}</dd>
              </div>
              <div>
                <dt>Schema</dt>
                <dd>{model.schemaVersion}</dd>
              </div>
              <div>
                <dt>数据模式</dt>
                <dd>{isDemo ? <>合成演示 <span>demo: true</span></> : <>本地导入 <span>demo: false</span></>}</dd>
              </div>
            </dl>

            <section className="report-summary" aria-labelledby="report-summary-title">
              <div className="report-section-head">
                <h3 id="report-summary-title">结论摘要</h3>
                <span>范围：{stats.requirements} 条 LLR · {model.sources.codeFiles.length} 个源码文件 · {stats.totalAnnotations} 条 @satisfies 标注</span>
              </div>
              <div className="report-metrics">
                <div className="report-metric report-metric-primary">
                  <div className="report-metric-label">标注覆盖率</div>
                  <div className="report-metric-value">
                    {stats.coveragePct}<span>%</span>
                    <small>{stats.covered} / {stats.requirements} 条已建立代码锚点</small>
                  </div>
                  <div className="report-meter" aria-hidden="true"><i style={{ width: `${stats.coveragePct}%` }} /></div>
                </div>
                <div className="report-metric">
                  <div className="report-metric-label">已建立代码锚点</div>
                  <div className="report-metric-value report-value-success">{stats.covered}<span>条 LLR</span></div>
                  <div className="report-metric-sub">占全部需求的 {stats.coveragePct}%</div>
                </div>
                <div className="report-metric">
                  <div className="report-metric-label">有效代码锚点</div>
                  <div className="report-metric-value">{stats.validLocations}<span>处</span></div>
                  <div className="report-metric-sub">{stats.validLocations} 个可定位位置</div>
                </div>
                <div className="report-metric">
                  <div className="report-metric-label">缺口</div>
                  <div className="report-metric-value report-value-warning">{stats.gaps}<span>条需求</span></div>
                  <div className="report-metric-sub">未找到有效代码标注</div>
                </div>
                <div className="report-metric">
                  <div className="report-metric-label">孤立引用</div>
                  <div className="report-metric-value report-value-danger">{stats.orphanReferences}<span>条标注</span></div>
                  <div className="report-metric-sub">引用了未定义编号</div>
                </div>
              </div>
            </section>

            <div className="report-boundary">
              <Icon name="info" size={17} />
              <p>
                <strong>标注覆盖率 ≠ 验证通过，也不代表适航批准。</strong>
                覆盖率仅表示某一 LLR 在源码中存在可解析、可定位的 <code>@satisfies</code> 标注。
                标注是开发活动对追溯关系的声明，不证明实现正确、需求完整，也不替代独立验证与适航审查。
                {isDemo
                  ? '本报告由合成演示数据生成，不构成符合性、审定或认证证据。'
                  : '本报告由当前项目快照生成，为本地导入的非认证证据，不构成符合性、审定或认证证据。'}
              </p>
            </div>

            <div className="report-lower">
              <section className="report-issues" aria-labelledby="report-issues-title">
                <div className="report-section-head">
                  <h3 id="report-issues-title">缺口与孤立引用</h3>
                  <span>{stats.gaps + stats.orphanReferences} 项未闭合</span>
                </div>
                <table className="report-issue-table">
                  <thead>
                    <tr>
                      <th className="ri-type">类型</th>
                      <th className="ri-object">对象</th>
                      <th className="ri-reason">说明</th>
                    </tr>
                  </thead>
                  <tbody>
                    {model.gaps.map((gap) => (
                      <tr key={gap.requirementId}>
                        <td className="ri-type">
                          <span className="report-status report-status-gap"><Icon name="warning" size={13} />缺口</span>
                        </td>
                        <td className="ri-object">
                          <strong>{gap.requirementId}</strong>
                          <span>{gap.title}</span>
                        </td>
                        <td className="ri-reason">未找到有效的代码锚点</td>
                      </tr>
                    ))}
                    {model.orphans.map((orphan) => (
                      <tr key={orphan.requirementId}>
                        <td className="ri-type">
                          <span className="report-status report-status-orphan"><Icon name="slash" size={13} />孤立引用</span>
                        </td>
                        <td className="ri-object">
                          <strong>{orphan.requirementId}</strong>
                          <span>未在需求快照中定义</span>
                        </td>
                        <td className="ri-reason">
                          <code>{orphan.file}:{orphan.line}</code> 的 <code>@satisfies</code> 指向未定义编号
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>

                <button
                  type="button"
                  className="report-expand"
                  onClick={() => setShowFull((value) => !value)}
                  aria-expanded={showFull}
                  aria-controls="full-trace-matrix"
                >
                  <Icon name="chevronRight" size={14} className={showFull ? 'is-open' : ''} />
                  {showFull ? '收起完整需求—锚点清单' : '展开完整需求—锚点清单'}
                  <span>{stats.requirements} 条需求 · {stats.validLocations} 个有效锚点 · {stats.orphanReferences} 个孤立标注</span>
                </button>
                <div className="report-matrix-wrap" id="full-trace-matrix" hidden={!showFull}>
                    <table className="report-matrix">
                      <thead>
                        <tr>
                          <th>需求</th>
                          <th>标题</th>
                          <th>有效代码位置（文件:标记行）</th>
                        </tr>
                      </thead>
                      <tbody>
                        {model.requirements.map((requirement) => {
                          const locations = getLinkedLocations(model, requirement.id);
                          return (
                            <tr key={requirement.id}>
                              <td className="rm-id">{requirement.id}</td>
                              <td>{requirement.title}</td>
                              <td className="rm-locs">
                                {locations.length > 0
                                  ? locations.map((location) => (
                                      <code key={location.uid}>{location.file}:{location.tagLine}</code>
                                    ))
                                  : <span className="rm-gap">缺口 · 无有效锚点</span>}
                              </td>
                            </tr>
                          );
                        })}
                        {model.codeLocations
                          .filter((location) => location.status === 'orphan')
                          .map((location) => (
                            <tr key={location.uid} className="rm-orphan-row">
                              <td className="rm-id">{location.requirementId}</td>
                              <td>孤立引用 · 未在快照中定义</td>
                              <td className="rm-locs"><code>{location.file}:{location.tagLine}</code><span className="rm-gap">不计入有效锚点</span></td>
                            </tr>
                          ))}
                      </tbody>
                    </table>
                </div>
              </section>

              <section className="report-provenance" aria-labelledby="report-provenance-title">
                <div className="report-section-head">
                  <h3 id="report-provenance-title">来源与校验</h3>
                  <span>{sourceRows.length} 个输入文件 · 本地离线</span>
                </div>
                <ul className="report-source-list">
                  {sourceRows.map((source) => (
                    <li key={source.file}>
                      <span className={`report-source-kind ${source.kind === 'DOORS' ? 'kind-doors' : ''}`}>{source.kind}</span>
                      <code className="report-source-file">{source.file}</code>
                      <span className="report-source-dots" aria-hidden="true" />
                      <code className="report-source-hash" title={`SHA-256 ${source.hash}`}>{shortHash(source.hash, 8, 6)}</code>
                    </li>
                  ))}
                </ul>
                {snapshot && (
                  <div className="report-dots-hash">
                    <span>DOORS SHA-256</span>
                    <code>{snapshot.sha256}</code>
                  </div>
                )}
              </section>
            </div>

            <footer className="report-foot">
              <span>
                {isDemo
                  ? '合成演示 · 非真实航电软件 · 仅用于工具验证，不构成适航或认证证据'
                  : '当前项目快照 · 本地导入 · 非认证证据 · 不构成适航或认证证据'}
              </span>
              <span>{model.tool.name} v{model.tool.version} · {displayTimestamp(model.generatedAt)}</span>
            </footer>
          </div>
        </article>

        <p className="overview-foot report-page-foot">
          口径：仅统计可解析到当前基线需求快照的有效 <code>@satisfies</code> 标注；缺口与孤立引用单列，不计入有效覆盖。导出文件与报告展示的内容均来自同一离线快照。
        </p>
      </div>
    </main>
  );
}
