import { useState } from 'react';
import type { Requirement, ToastMessage, TraceModel } from '../types';
import {
  displayTimestamp,
  getLinkedLocations,
  getModelSources,
  isDemoModel,
  ordinalFromId,
  shortHash,
  triggerCsvDownload,
} from '../data/model';
import {
  boundedVerificationMessage,
  getVerificationIndex,
  triggerVerificationCsvDownload,
  type RequirementVerification,
} from '../data/verification';
import { BrandMark, Icon } from '../components/Icons';
import { CaseStatusBadge, OverallStatusChip, VerificationBadge, VerificationTrust } from '../components/Verification';

/** Keep the printable report bounded even when a huge run maps hundreds of tests. */
const REPORT_VERIFY_ROWS = 20;
const REPORT_VERIFY_TESTS_PER_ROW = 3;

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
  const modelSources = getModelSources(model);
  const snapshot = modelSources.doorsSnapshots[0];
  const isDemo = isDemoModel(model);
  const sourceRows = [
    ...modelSources.doorsSnapshots.map((item) => ({
      file: item.file,
      hash: item.sha256,
      kind: 'DOORS',
    })),
    ...modelSources.codeFiles.map((item) => ({
      file: item.file,
      hash: item.sha256,
      kind: (item.language ?? 'c').toUpperCase(),
    })),
    ...modelSources.markdownDocuments.map((item) => ({
      file: item.file,
      hash: item.sha256,
      kind: 'MD',
    })),
    ...modelSources.verificationFiles.map((item) => ({
      file: item.file,
      hash: item.sha256,
      kind: 'VERIFY',
    })),
  ];
  const matrixRows = stats.validLocations + stats.gaps + stats.orphanReferences;
  const toolName = model.tool?.name || 'TraceWeave';
  const toolVersion = model.tool?.version || '—';
  const projectName = model.project?.name || '未命名项目';
  const baseline = model.project?.baseline || '—';
  const generatedAt = displayTimestamp(model.generatedAt);
  const snapshotDate = model.project?.snapshotDate || '—';

  // Independent verification domain: summary + bounded attention rows. It never
  // changes the 20-column traceability matrix or any implementation coverage number.
  const verification = getVerificationIndex(model);
  const verifySummary = verification.summary;
  const verifyRun = verification.run;
  const requirementById = new Map(model.requirements.map((requirement) => [requirement.id, requirement] as const));
  const verifyAttention: Array<{ requirement: Requirement; record: RequirementVerification }> = [];
  for (const id of [
    ...verifySummary.failedRequirements,
    ...verifySummary.pendingRequirements,
    ...verifySummary.notRunRequirements,
  ]) {
    const requirement = requirementById.get(id);
    const record = verification.byRequirement.get(id);
    if (requirement && record) verifyAttention.push({ requirement, record });
  }
  const verifyAttentionShown = verifyAttention.slice(0, REPORT_VERIFY_ROWS);
  const verifyRunLabel = [
    verifyRun.producer || verifyRun.source,
    verifyRun.workflow,
    verifyRun.runId ? `#${verifyRun.runId}${verifyRun.runAttempt ? `.${verifyRun.runAttempt}` : ''}` : '',
  ]
    .filter(Boolean)
    .join(' · ');
  const verifyCommit = verifyRun.commit
    ? verifyRun.commit.length > 20
      ? shortHash(verifyRun.commit, 10, 6)
      : verifyRun.commit
    : '';

  const exportMatrix = () => {
    const filename = triggerCsvDownload(model);
    onNotify('追溯矩阵已导出', `${filename} · ${matrixRows} 行记录（含缺口与孤立引用）`, 'success');
  };

  const exportVerification = () => {
    const result = triggerVerificationCsvDownload(model);
    if (!result) {
      onNotify('CI 验证结果未采集', '当前快照没有可导出的 CI 验证结果；20 列追溯矩阵仍可单独导出。', 'info');
      return;
    }
    onNotify(
      'CI 验证 CSV 已导出',
      `${result.filename} · ${result.rows} 行记录（独立附件，不改变 20 列追溯矩阵）`,
      'success',
    );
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
            <button
              type="button"
              className="btn btn-secondary report-action-btn"
              onClick={exportVerification}
              disabled={!verification.collected}
              data-action="export-verification-csv"
              title={
                verification.collected
                  ? '导出独立的 CI 验证 CSV；原有 20 列追溯矩阵保持不变'
                  : '当前快照未采集 CI 验证结果，无可导出的验证数据'
              }
            >
              <Icon name="download" size={16} />
              导出 CI 验证 CSV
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
                <h2>{projectName}</h2>
                <p>需求—代码追溯证据摘要 <span>·</span> 生成于 {generatedAt}</p>
              </div>
              <div className="report-cover-baseline">
                <span>基线</span>
                <strong>{baseline}</strong>
                <small>{isDemo ? 'DO-178C Level C 风格 · 合成演示' : '本地导入 · 非认证证据'}</small>
              </div>
            </header>

            <dl className="report-meta-strip">
              <div>
                <dt>引擎</dt>
                <dd>{toolName} <span>v{toolVersion}</span></dd>
              </div>
              <div>
                <dt>DOORS 离线快照</dt>
                <dd>{snapshot ? <>{snapshot.module} <span>v{snapshot.moduleVersion}</span></> : '—'}</dd>
              </div>
              <div>
                <dt>快照日期</dt>
                <dd>{snapshotDate}</dd>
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
                <span>范围：{stats.requirements} 条 LLR · {modelSources.codeFiles.length} 个源码文件 · {stats.totalAnnotations} 条 @satisfies 标注</span>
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

            <section
              className="report-verification"
              aria-labelledby="report-verification-title"
              data-report-verification
              data-verification-state={verification.collected ? 'collected' : 'not-collected'}
            >
              <div className="report-section-head">
                <h3 id="report-verification-title">CI 验证结果（独立口径）</h3>
                <span>
                  {verification.collected
                    ? `@verifies · ${verifySummary.mappedRequirements} / ${verifySummary.totalRequirements} 条需求有映射 · 自报结果`
                    : '@verifies · 未采集'}
                </span>
              </div>

              {!verification.collected ? (
                <div className="report-verify-panel is-neutral" data-verification-empty="not-collected">
                  <div className="report-verify-top">
                    <span className="verify-empty-mark">未采集</span>
                    <p className="report-verify-empty-title">未采集 CI 验证结果</p>
                  </div>
                  <p className="report-verify-empty-copy">
                    {verification.present
                      ? verification.links.length > 0
                        ? `当前快照仅包含 ${verification.links.length} 条静态 @verifies 映射，尚未附带 CI 运行结果。`
                        : '当前快照标记为未采集 CI 验证结果：没有附带运行结果，也没有有效 @verifies 映射（可能存在无效或孤立的 @verifies 标注）。'
                      : '当前快照未包含 CI 验证结果（旧模型或尚未导入 CI 报告）。'}
                    未采集不等于通过；本报告不显示绿色通过状态或通过率。上方实现锚定与标注覆盖率口径不受影响。
                  </p>
                  <VerificationTrust compact />
                </div>
              ) : (
                <div className="report-verify-panel">
                  <div className="report-verify-top">
                    <OverallStatusChip status={verification.overallStatus} />
                    <span className="report-verify-run">
                      {verifyRunLabel || 'CI 报告'}
                      {verifyRun.repository ? (
                        <>
                          {' · '}
                          <code>{verifyRun.repository}</code>
                        </>
                      ) : null}
                      {verifyCommit ? (
                        <>
                          {' · '}commit <code title={verifyRun.commit}>{verifyCommit}</code>
                        </>
                      ) : null}
                      {verifyRun.reportedAt ? ` · ${displayTimestamp(verifyRun.reportedAt)}` : ''}
                      {verifyRun.reportSha256 ? (
                        <>
                          {' · '}报告摘要 <code title={verifyRun.reportSha256}>{shortHash(verifyRun.reportSha256, 12, 8)}</code>
                        </>
                      ) : null}
                    </span>
                  </div>

                  <div className="report-verify-stats">
                    <div className="report-verify-stat">
                      <span className="report-verify-stat-label">映射需求</span>
                      <div className="report-verify-stat-value">
                        {verifySummary.mappedRequirements}
                        <small>/ {verifySummary.totalRequirements} 条</small>
                      </div>
                      <span className="report-verify-stat-sub">存在 @verifies 映射或结果</span>
                    </div>
                    <div className="report-verify-stat">
                      <span className="report-verify-stat-label">通过（passed）</span>
                      <div className={`report-verify-stat-value ${verifySummary.passed > 0 ? 'is-passed' : 'is-zero'}`}>
                        {verifySummary.passed}
                        <small>条需求</small>
                      </div>
                      <span className="report-verify-stat-sub">仅全部映射用例 passed 才计入</span>
                    </div>
                    <div className="report-verify-stat">
                      <span className="report-verify-stat-label">失败</span>
                      <div className={`report-verify-stat-value ${verifySummary.failed > 0 ? 'is-failed' : 'is-zero'}`}>
                        {verifySummary.failed}
                        <small>条需求</small>
                      </div>
                      <span className="report-verify-stat-sub">含 failed / error 用例</span>
                    </div>
                    <div className="report-verify-stat">
                      <span className="report-verify-stat-label">待验证</span>
                      <div className={`report-verify-stat-value ${verifySummary.pending > 0 ? 'is-pending' : 'is-zero'}`}>
                        {verifySummary.pending}
                        <small>条需求</small>
                      </div>
                      <span className="report-verify-stat-sub">
                        {verifySummary.pendingNotRun > 0
                          ? `其中未运行 ${verifySummary.pendingNotRun}${verifySummary.pendingSkipped > 0 ? ` · 跳过 ${verifySummary.pendingSkipped}` : ''}`
                          : verifySummary.pendingSkipped > 0
                            ? `其中跳过 ${verifySummary.pendingSkipped}`
                            : '未运行 / 跳过不计通过'}
                      </span>
                    </div>
                    <div className="report-verify-stat">
                      <span className="report-verify-stat-label">未映射</span>
                      <div className={`report-verify-stat-value ${verifySummary.unmapped > 0 ? '' : 'is-zero'}`}>
                        {verifySummary.unmapped}
                        <small>条需求</small>
                      </div>
                      <span className="report-verify-stat-sub">无 @verifies 映射，不算通过</span>
                    </div>
                  </div>

                  <p className="report-verify-cases">
                    {verifySummary.casesTotal > 0 ? (
                      <>
                        <strong>用例 {verifySummary.casesTotal}</strong>
                        {'：'}通过 {verifySummary.casesPassed} · 失败 {verifySummary.casesFailed}
                        {verifySummary.casesError > 0 ? `（含错误 ${verifySummary.casesError}）` : ''} · 跳过 {verifySummary.casesSkipped}
                        {verifySummary.casesUnknown > 0 ? ` · 状态未知 ${verifySummary.casesUnknown}` : ''}
                        {verifySummary.unmappedCases > 0 ? ` · 未映射用例 ${verifySummary.unmappedCases}` : ''}
                        {'。'}仅 passed 计为通过；失败、待验证、未运行、跳过与未映射均不计为通过。
                      </>
                    ) : (
                      '本次 CI 报告未包含测试用例结果；不计为通过。'
                    )}
                  </p>

                  {verifyAttentionShown.length > 0 ? (
                    <>
                      <table className="report-verify-table">
                        <thead>
                          <tr>
                            <th className="rv-object">需关注需求</th>
                            <th className="rv-status">CI 验证状态</th>
                            <th>映射用例与执行结果（有界预览）</th>
                          </tr>
                        </thead>
                        <tbody>
                          {verifyAttentionShown.map(({ requirement, record }) => {
                            const previewTests = record.tests.slice(0, REPORT_VERIFY_TESTS_PER_ROW);
                            const remainingTests = record.tests.length - previewTests.length;
                            return (
                              <tr key={requirement.id} data-report-verification-row={requirement.id}>
                                <td className="rv-object report-verify-object">
                                  <strong>{requirement.id}</strong>
                                  <span>{requirement.title}</span>
                                </td>
                                <td className="rv-status">
                                  <VerificationBadge status={record.status} />
                                </td>
                                <td>
                                  <div className="report-verify-tests">
                                    {previewTests.map((test) => (
                                      <div key={test.key} className="report-verify-test">
                                        <CaseStatusBadge outcome={test.outcome} rawStatus={test.rawStatus} />
                                        <code title={test.testId}>{test.testId}</code>
                                        <span className="report-verify-test-name">{test.name}</span>
                                        {test.message && (
                                          <span className="report-verify-test-msg" title={test.message}>
                                            — {boundedVerificationMessage(test.message, 140).text}
                                          </span>
                                        )}
                                      </div>
                                    ))}
                                    {record.tests.length === 0 && (
                                      <span className="report-verify-test-msg">
                                        {record.summaryOnly ? '摘要给出状态，未提供逐用例明细。' : '无逐用例明细。'}
                                      </span>
                                    )}
                                    {remainingTests > 0 && (
                                      <span className="report-verify-test-msg">
                                        另有 {remainingTests} 个映射用例，逐用例耗时/消息见验证 CSV。
                                      </span>
                                    )}
                                  </div>
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                      {verifyAttention.length > verifyAttentionShown.length && (
                        <p className="report-verify-more">
                          仅预览前 {REPORT_VERIFY_ROWS} 条需关注需求（共 {verifyAttention.length} 条）；完整逐用例结果请导出 CI 验证 CSV。
                        </p>
                      )}
                    </>
                  ) : verifySummary.mappedRequirements === 0 ? (
                    <p className="report-verify-empty-copy" data-verification-empty="no-mapped-requirements">
                      本次报告已采集运行，但没有映射到需求的用例
                      {verifySummary.casesTotal > 0 ? `（另有 ${verifySummary.unmappedCases} 个未映射用例）` : ''}
                      ；不计为通过，也不换算通过率。
                    </p>
                  ) : (
                    <p className="report-verify-empty-copy" data-verification-empty="all-mapped-passed">
                      已映射需求在本次运行中全部通过（passed）；未映射的 {verifySummary.unmapped} 条需求仍不计为通过。
                    </p>
                  )}
                  <VerificationTrust />
                </div>
              )}
            </section>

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
                      <code className="report-source-hash" title={source.hash ? `SHA-256 ${source.hash}` : '未提供哈希'}>{source.hash ? shortHash(source.hash, 8, 6) : '—'}</code>
                    </li>
                  ))}
                </ul>
                {snapshot && (
                  <div className="report-dots-hash">
                    <span>DOORS SHA-256</span>
                    <code>{snapshot.sha256 || '未提供哈希'}</code>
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
              <span>{toolName} v{toolVersion} · {generatedAt}</span>
            </footer>
          </div>
        </article>

        <p className="overview-foot report-page-foot">
          口径：仅统计可解析到当前基线需求快照的有效 <code>@satisfies</code> 标注；缺口与孤立引用单列，不计入有效覆盖。CI 验证（<code>@verifies</code>）为独立口径，仅在上节与可选的验证 CSV 附件中展示，不参与标注覆盖率。导出文件与报告展示的内容均来自同一离线快照。
        </p>
      </div>
    </main>
  );
}
