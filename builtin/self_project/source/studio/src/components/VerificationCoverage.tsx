import { useEffect, useMemo, useState } from 'react';
import type { ToastMessage, TraceModel } from '../types';
import {
  displayTimestamp,
  shortHash,
} from '../data/model';
import {
  getVerificationIndex,
  triggerVerificationCsvDownload,
  type RequirementVerification,
  type VerificationRequirementStatus,
} from '../data/verification';
import { Icon } from './Icons';
import { OverallStatusChip, VerificationBadge, VerificationTrust } from './Verification';

type VerificationFilter = 'all' | 'failed' | 'pending' | 'passed' | 'unmapped';

const VERIFICATION_PAGE_SIZE = 60;
const MAPPED_NAME_PREVIEW = 2;

const FILTERS: Array<{ id: VerificationFilter; label: string }> = [
  { id: 'all', label: '全部' },
  { id: 'failed', label: '失败' },
  { id: 'pending', label: '待验证' },
  { id: 'passed', label: '通过' },
  { id: 'unmapped', label: '未映射' },
];

const SEVERITY: Record<VerificationRequirementStatus, number> = {
  failed: 0,
  pending: 1,
  'not-run': 1,
  unmapped: 2,
  passed: 3,
};

interface VerificationRow {
  index: number;
  requirementId: string;
  title: string;
  record: RequirementVerification;
}

function matchesFilter(status: VerificationRequirementStatus, filter: VerificationFilter): boolean {
  if (filter === 'all') return true;
  if (filter === 'pending') return status === 'pending' || status === 'not-run';
  return status === filter;
}

/**
 * CI verification scope for 覆盖与缺口. It is intentionally a separate card and
 * data source from the implementation-anchor triage above: no `@verifies` case
 * ever changes `@satisfies` anchors, `covered`, gaps or `coveragePct`.
 * Rows are sorted and pages are bounded so large models render at most 60 rows.
 */
export function VerificationCoverage({
  model,
  onOpenRequirement,
  onNotify,
}: {
  model: TraceModel;
  onOpenRequirement: (requirementId: string, locationUid?: string) => void;
  onNotify: (title: string, detail?: string, tone?: ToastMessage['tone']) => void;
}) {
  const verification = getVerificationIndex(model);
  const summary = verification.summary;
  const run = verification.run;
  const [filter, setFilter] = useState<VerificationFilter>('all');
  const [limit, setLimit] = useState(VERIFICATION_PAGE_SIZE);

  useEffect(() => {
    setFilter('all');
    setLimit(VERIFICATION_PAGE_SIZE);
  }, [model]);

  const rows = useMemo<VerificationRow[]>(() => {
    const list: VerificationRow[] = [];
    for (let index = 0; index < model.requirements.length; index += 1) {
      const requirement = model.requirements[index];
      const record = verification.byRequirement.get(requirement.id);
      if (!record) continue;
      list.push({ index, requirementId: requirement.id, title: requirement.title, record });
    }
    if (verification.collected) {
      list.sort((a, b) => SEVERITY[a.record.status] - SEVERITY[b.record.status] || a.index - b.index);
    }
    return list;
  }, [model, verification]);

  const filtered = useMemo(
    () => rows.filter((row) => matchesFilter(row.record.status, filter)),
    [rows, filter],
  );
  const visible = filtered.slice(0, limit);

  const counts: Record<VerificationFilter, number> = {
    all: summary.totalRequirements,
    failed: summary.failed,
    pending: summary.pending + summary.notRun,
    passed: summary.passed,
    unmapped: summary.unmapped,
  };

  const runLabel = [run.producer || run.source, run.workflow, run.runId ? `#${run.runId}` : ''].filter(Boolean).join(' · ');
  const commitShort = run.commit ? (run.commit.length > 20 ? shortHash(run.commit, 10, 6) : run.commit) : '';

  const exportCsv = () => {
    const result = triggerVerificationCsvDownload(model);
    if (!result) {
      onNotify('CI 验证结果未采集', '当前快照没有可导出的 CI 验证结果；20 列追溯矩阵仍可单独导出。', 'info');
      return;
    }
    onNotify('CI 验证 CSV 已导出', `${result.filename} · ${result.rows} 行记录（独立附件，不改变 20 列追溯矩阵）`, 'success');
  };

  const chooseFilter = (next: VerificationFilter) => {
    setFilter(next);
    setLimit(VERIFICATION_PAGE_SIZE);
  };

  return (
    <section
      id="ci-verification"
      className="overview-card verify-coverage-card"
      aria-labelledby="verify-coverage-title"
      data-coverage-scope="verification"
      data-verification-coverage
      data-verification-state={verification.collected ? 'collected' : 'not-collected'}
    >
      <header className="verify-cov-head">
        <div>
          <div className="verify-cov-title-row">
            <h2 id="verify-coverage-title">CI 验证（@verifies）</h2>
            <span className="verify-scope-chip">独立口径 · 自报结果</span>
          </div>
          <p className="verify-cov-sub">
            按需求汇总静态 <code>@verifies</code> 映射与 CI 用例状态；与上方“实现锚定（@satisfies）”分开统计，不改写覆盖缺口、缺口数或标注覆盖率。
          </p>
        </div>
        {verification.collected && (
          <div className="verify-cov-actions">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={exportCsv}
              data-action="export-verification-csv"
            >
              <Icon name="download" size={14} />
              导出验证 CSV
            </button>
          </div>
        )}
      </header>

      {!verification.collected ? (
        <div className="verify-cov-body verify-cov-empty">
          <div className="verify-empty" data-verification-empty="not-collected">
            <span className="verify-empty-mark">未采集</span>
            <p className="verify-empty-title">未采集 CI 验证结果</p>
            <p className="verify-empty-copy">
              {verification.present
                ? verification.links.length > 0
                  ? `当前快照仅包含 ${verification.links.length} 条静态 @verifies 映射，尚未附带 CI 运行结果。`
                  : '当前快照标记为未采集 CI 验证结果：没有附带运行结果，也没有有效 @verifies 映射（可能存在无效或孤立的 @verifies 标注）。'
                : '当前快照未包含 CI 验证结果（旧模型或尚未导入 CI 报告）。'}
            </p>
            <p className="verify-empty-note">
              未采集 ≠ 通过或失败；不显示绿色通过状态或通过率。实现锚定与覆盖率仍按上方口径独立计算。
            </p>
          </div>
          <VerificationTrust />
        </div>
      ) : (
        <>
          <div className="verify-cov-body">
            <div className="verify-cov-summary">
              <OverallStatusChip status={verification.overallStatus} />
              <span className="verify-cov-run">
                {runLabel || 'CI 报告'}
                {run.repository ? (
                  <>
                    {' · '}
                    <code>{run.repository}</code>
                  </>
                ) : null}
                {commitShort ? (
                  <>
                    {' · '}commit <code title={run.commit}>{commitShort}</code>
                  </>
                ) : null}
                {run.reportedAt ? ` · ${displayTimestamp(run.reportedAt)}` : ''}
              </span>
            </div>

            <div className="verify-cov-stats">
              <div className="verify-cov-stat" data-verify-stat="mapped">
                <strong>{summary.mappedRequirements}<small> / {summary.totalRequirements}</small></strong>
                <span>映射需求</span>
                <small>有 @verifies 映射或结果的需求</small>
              </div>
              <div className="verify-cov-stat" data-verify-stat="passed">
                <strong className={summary.passed > 0 ? 'is-passed' : 'is-zero'}>{summary.passed}</strong>
                <span>通过（passed）</span>
                <small>仅全部映射用例 passed 才计入</small>
              </div>
              <div className="verify-cov-stat" data-verify-stat="failed">
                <strong className={summary.failed > 0 ? 'is-failed' : 'is-zero'}>{summary.failed}</strong>
                <span>失败</span>
                <small>含 failed / error</small>
              </div>
              <div className="verify-cov-stat" data-verify-stat="pending">
                <strong className={summary.pending > 0 ? 'is-pending' : 'is-zero'}>{summary.pending}</strong>
                <span>待验证</span>
                <small>
                  {summary.pending > 0
                    ? `未运行 ${summary.pendingNotRun} · 跳过 ${summary.pendingSkipped}`
                    : '未运行 / 跳过不计通过'}
                </small>
              </div>
              <div className="verify-cov-stat" data-verify-stat="unmapped">
                <strong className={summary.unmapped > 0 ? '' : 'is-zero'}>{summary.unmapped}</strong>
                <span>未映射</span>
                <small>无 @verifies 映射，不算通过</small>
              </div>
            </div>

            <p className="verify-cov-case-line">
              {summary.casesTotal > 0 ? (
                <>
                  <strong>用例 {summary.casesTotal}</strong>
                  <span>通过 {summary.casesPassed}</span>
                  <span>失败 {summary.casesFailed}{summary.casesError > 0 ? `（含错误 ${summary.casesError}）` : ''}</span>
                  <span>跳过 {summary.casesSkipped}</span>
                  {summary.casesUnknown > 0 && <span>状态未知 {summary.casesUnknown}</span>}
                  {summary.unmappedCases > 0 && <span>未映射用例 {summary.unmappedCases}</span>}
                </>
              ) : (
                <span>本次 CI 报告未包含测试用例结果。</span>
              )}
            </p>

            <div className="verify-cov-toolbar">
              <div className="seg-control verify-filter-seg" role="group" aria-label="按 CI 验证状态筛选">
                {FILTERS.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className={`seg-btn ${filter === item.id ? 'is-active' : ''}`}
                    aria-pressed={filter === item.id}
                    onClick={() => chooseFilter(item.id)}
                    data-verify-filter={item.id}
                  >
                    {item.label}
                    <span>{counts[item.id]}</span>
                  </button>
                ))}
              </div>
              <span className="verify-filter-hint">仅 passed 计为通过 · 失败 / 待验证可筛选</span>
            </div>
          </div>

          <div className="verify-table-wrap">
            <table className="verify-table">
              <thead>
                <tr>
                  <th scope="col" className="verify-col-req">需求</th>
                  <th scope="col" className="verify-col-status">CI 验证状态</th>
                  <th scope="col" className="verify-col-tests">映射测试（@verifies）</th>
                  <th scope="col" className="verify-col-results">用例结果</th>
                  <th scope="col" className="verify-col-action"><span className="sr-only">操作</span></th>
                </tr>
              </thead>
              <tbody>
                {visible.map((row) => {
                  const { record } = row;
                  const previewNames = record.tests.slice(0, MAPPED_NAME_PREVIEW);
                  const extraNames = record.tests.length - previewNames.length;
                  return (
                    <tr
                      key={row.requirementId}
                      data-verification-row={row.requirementId}
                      data-verification-status={record.status}
                    >
                      <td className="verify-col-req">
                        <button
                          type="button"
                          className="verify-req-link"
                          onClick={() => onOpenRequirement(row.requirementId)}
                          aria-label={`在追溯工作台查看 ${row.requirementId} ${row.title}`}
                        >
                          {row.requirementId}
                        </button>
                        <span className="verify-req-title" title={row.title}>{row.title}</span>
                      </td>
                      <td className="verify-col-status">
                        <VerificationBadge status={record.status} />
                      </td>
                      <td className="verify-col-tests">
                        {record.total > 0 ? (
                          <>
                            <span className="verify-mapped-total">{record.total} 个测试</span>
                            <div className="verify-mapped-names">
                              {previewNames.map((test) => (
                                <span key={test.key} className="verify-mapped-name" title={`${test.testId} · ${test.name}`}>
                                  {test.testId}
                                </span>
                              ))}
                              {extraNames > 0 && (
                                <span className="verify-mapped-name is-more" title={record.tests.slice(MAPPED_NAME_PREVIEW).map((test) => test.testId).join(', ')}>
                                  +{extraNames}
                                </span>
                              )}
                            </div>
                          </>
                        ) : record.summaryOnly ? (
                          <span className="verify-result-detail">仅摘要状态，未提供逐用例明细</span>
                        ) : (
                          <span className="verify-result-detail">0 个映射测试</span>
                        )}
                      </td>
                      <td className="verify-col-results">
                        {record.total > 0 ? (
                          <div className="verify-result-counts">
                            <span className={`verify-result-chip ${record.passed > 0 ? 'is-passed' : 'is-neutral'}`}>通过 {record.passed}</span>
                            <span className={`verify-result-chip ${record.failed > 0 ? 'is-failed' : 'is-neutral'}`}>失败 {record.failed}</span>
                            <span className={`verify-result-chip ${record.skipped > 0 ? 'is-skipped' : 'is-neutral'}`}>跳过 {record.skipped}</span>
                            <span className="verify-result-chip is-neutral">未运行 {record.notRun}</span>
                            {record.pending > 0 && <span className="verify-result-chip is-pending">待定 {record.pending}</span>}
                            {record.unknown > 0 && <span className="verify-result-chip is-neutral">未知 {record.unknown}</span>}
                          </div>
                        ) : (
                          <span className="verify-result-detail">
                            {record.summaryOnly ? '报告摘要给出状态；无逐用例计数' : '无映射用例 · 不算通过，也不算失败'}
                          </span>
                        )}
                      </td>
                      <td className="verify-col-action">
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm verify-row-btn"
                          onClick={() => onOpenRequirement(row.requirementId)}
                          aria-label={`在追溯工作台查看 ${row.requirementId} 的验证映射`}
                          data-verification-open={row.requirementId}
                        >
                          查看
                          <Icon name="arrowRight" size={13} />
                        </button>
                      </td>
                    </tr>
                  );
                })}
                {visible.length === 0 && (
                  <tr>
                    <td colSpan={5} className="verify-table-empty">
                      <Icon name="info" size={20} />
                      <strong>当前筛选下没有需求</strong>
                      <span>切换上方状态筛选查看全部需求；未映射或未运行不代表失败。</span>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <footer className="verify-foot">
            <span>
              当前筛选 {filtered.length} 条 · 显示 {visible.length} 条 / 全部 {summary.totalRequirements} 条需求
            </span>
            {limit < filtered.length && (
              <div className="verify-foot-actions">
                <button
                  type="button"
                  className="btn btn-secondary btn-sm verify-more"
                  onClick={() => setLimit((value) => value + VERIFICATION_PAGE_SIZE)}
                  data-action="show-more-verification-rows"
                >
                  显示更多（剩余 {filtered.length - limit} 条）
                </button>
              </div>
            )}
          </footer>
          <VerificationTrust />
        </>
      )}
    </section>
  );
}
