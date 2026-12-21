import { CopyButton } from '../components/CopyButton';
import { Icon, type IconName } from '../components/Icon';
import { fileLanguageLabel, formatUtc, shortSha } from '../lib/model';
import { useWorkspace } from '../state/workspace';

interface RuleRow {
  code: string;
  title: string;
  formula: string;
  body: string;
  tone: 'cyan' | 'violet' | 'amber' | 'rose';
}

export function EvidenceView() {
  const { model, exportCsv, exportAuditJson, printReport } = useWorkspace();
  const { stats } = model;

  const rules: RuleRow[] = [
    {
      code: 'R1',
      title: '需求总体 · 纳入基线快照的全部 LLR 对象',
      formula: `N = ${stats.requirements}`,
      body: `统计范围为当前 trace-model 中 requirements 数组的全部对象（${stats.requirements} 条 LLR）。不按状态、标题或锚点情况预先过滤；没有正文或 DOORS 字段缺失不会让对象从分母消失。`,
      tone: 'violet',
    },
    {
      code: 'R2',
      title: '有效锚点 · 可解析到基线 LLR 的 @satisfies 标注值',
      formula: `${stats.validLocations} 处`,
      body: `源代码 Doxygen 注释块中，@satisfies 后每个能解析到基线 LLR 编号的值计 1 处有效锚点。同一注释块的多行独立标签分别计数；逗号分隔的多个编号各计 1 处。工具只校验“标签值 → LLR 编号”的解析关系，不评判实现语义。`,
      tone: 'cyan',
    },
    {
      code: 'R3',
      title: '已锚定 · 至少拥有 1 个有效锚点的 LLR 条数',
      formula: `C = ${stats.covered} 条`,
      body: `以 LLR 为粒度去重：只要存在至少 1 个有效锚点即计为已锚定（covered）。同一需求的多个代码位置不会重复增加 covered；没有有效锚点的需求进入缺口集合。`,
      tone: 'cyan',
    },
    {
      code: 'R4',
      title: '标注覆盖率 · 仅衡量标注证据的可解析覆盖',
      formula: `${stats.covered} ÷ ${stats.requirements} × 100% = ${stats.coveragePct.toFixed(1)}%`,
      body: `标注覆盖率 = 已锚定 LLR 条数 ÷ 基线 LLR 总条数 × 100%，保留 1 位小数（本模型：${stats.covered} ÷ ${stats.requirements} × 100% = ${stats.coveragePct.toFixed(3)}%，四舍五入为 ${stats.coveragePct.toFixed(1)}%）。它不衡量需求质量、代码语义正确性、测试充分性或结构覆盖率。`,
      tone: 'violet',
    },
    {
      code: 'R5',
      title: '缺口与孤立引用 · 两种方向相反的异常分别呈现',
      formula: `缺口 ${stats.gaps} · 孤立引用 ${stats.orphanReferences}`,
      body: `需求存在但没有有效锚点 → 追溯缺口（本模型 ${stats.gaps} 条）。标注值无法解析到基线 LLR → 孤立引用（本模型 ${stats.orphanReferences} 处），不计入有效锚点，也不会把任何需求计为已覆盖。总标注值 = 有效锚点 + 孤立引用 = ${stats.validLocations} + ${stats.orphanReferences} = ${stats.totalAnnotations}。`,
      tone: 'amber',
    },
  ];

  const manualReview: Array<{ k: string; title: string; text: string }> = [
    { k: '01', title: '需求本身是否正确、完整、无歧义且可验证？', text: '检查 LLR 的来源、派生关系、接口假设、边界条件与需求质量；工具不生成或批准需求。' },
    { k: '02', title: '代码行为是否在语义上满足需求？', text: '锚点只说明注释与函数的位置关联。共享调用路径、时序、异常分支与阈值语义需要人工评审及可追溯的测试证据。' },
    { k: '03', title: '验证是否充分？', text: '确认基于需求的测试覆盖正常、边界与异常场景，并达到项目计划要求的结构覆盖与独立性目标。' },
    { k: '04', title: '缺口、孤立引用与评审提示是否已处置并留痕？', text: '本地评审标记只是本浏览器中的工作草稿，不是电子签名或正式关闭记录；正式结论应进入受控评审与问题管理系统。' },
    { k: '05', title: '来源、构型与模型是否受控且可复现？', text: '核对 DOORS 快照、源码指纹、工具版本与生成时间是否与评审对象及构型基线一致，并保留独立校验证据。' },
  ];

  const exportCards: Array<{ id: string; title: string; en: string; icon: IconName; tone: string; desc: string; points: string[]; action: string; button: string; onClick: () => void }> = [
    {
      id: 'csv',
      title: '追溯矩阵 CSV',
      en: 'TRACE MATRIX · UTF-8 BOM',
      icon: 'download',
      tone: 'cyan',
      desc: '面向评审记录与表格复核的扁平矩阵，由当前模型即时生成，可直接用 Excel 打开。',
      points: ['每条 LLR 一行：需求正文、DOORS 来源、有效锚点、原始标注、缺口原因与处置建议', '孤立引用追加为独立记录行，不会在导出中消失', '包含本地评审标记、基线、引擎与导出时间等留痕字段'],
      action: '导出追溯矩阵 CSV',
      button: 'export-csv-evidence',
      onClick: exportCsv,
    },
    {
      id: 'json',
      title: '证据包 JSON',
      en: 'AUDIT PACKAGE · MACHINE READABLE',
      icon: 'layers',
      tone: 'violet',
      desc: '适合与评审材料一起归档的机器可读快照：保留原始模型、来源哈希与导出时的本地评审状态。',
      points: ['原始 trace-model 数据（含 codeContents 源码证据）完整内嵌', '附带派生统计、边界声明、导出时间戳与本地评审标记清单', '可被下游审计脚本或构型归档系统直接读取与校验'],
      action: '导出证据包 JSON',
      button: 'export-json-evidence',
      onClick: exportAuditJson,
    },
    {
      id: 'print',
      title: '打印 / 另存为 PDF',
      en: 'PRINT-FRIENDLY REPORT',
      icon: 'printer',
      tone: 'mint',
      desc: '调用浏览器原生打印，将当前“证据与审计”视图输出为浅色、适合纸质评审归档的报告。',
      points: ['隐藏侧栏、顶栏与操作按钮，仅保留证据正文', '浅色高对比打印样式，适合黑白与彩色打印', 'PDF 由浏览器生成；本工具不上传或留存打印副本'],
      action: '打印当前证据页',
      button: 'print-evidence',
      onClick: printReport,
    },
  ];

  return (
    <div className="view evidence-view" aria-labelledby="evidence-title">
      <header className="evidence-head">
        <div className="studio-title-block">
          <div className="eyebrow">EVIDENCE & AUDIT · 证据与审计</div>
          <h1 id="evidence-title" className="studio-title">
            证据报告 <span className="studio-title-cn">来源、规则与导出</span>
          </h1>
        </div>
        <div className="evidence-head-actions">
          <button type="button" className="btn btn-secondary btn-sm" onClick={exportAuditJson}>
            <Icon name="layers" size={14} />
            导出证据包 JSON
          </button>
          <button type="button" className="btn btn-primary btn-sm btn-glow" onClick={exportCsv}>
            <Icon name="download" size={14} />
            导出追溯矩阵 CSV
          </button>
        </div>
      </header>

      {/* ------------------------------------------------------------ INTERPRETATION BOUNDARY */}
      <section className="boundary-hero panel" aria-labelledby="boundary-title">
        <div className="boundary-hero-grid" aria-hidden="true" />
        <div className="boundary-hero-main">
          <div className="boundary-hero-mark">
            <Icon name="shieldCheck" size={28} />
          </div>
          <div className="boundary-hero-copy">
            <div className="eyebrow eyebrow-amber">READ ME FIRST · 解释边界</div>
            <h2 id="boundary-title" className="boundary-hero-title">
              标注覆盖率只是<em>证据视图</em>，不是合规结论
            </h2>
            <p className="boundary-hero-text">
              SSY TraceWeave 呈现 DOORS LLR 与源码 <code>@satisfies</code> 注释之间<strong>可解析的追溯关系</strong>，帮助评审人定位证据、缺口与未解析引用。它不能证明需求正确、实现一致或验证充分，也不构成 DO-178C 符合性、适航审定或认证证据。真实项目须由具备资质的人员完成独立评审、验证与构型管理。
            </p>
            <div className="boundary-nots" aria-label="标注覆盖率不能说明什么">
              <span><i>≠</i> 需求正确</span>
              <span><i>≠</i> 实现一致</span>
              <span><i>≠</i> 验证充分</span>
              <span><i>≠</i> 适航批准</span>
            </div>
          </div>
        </div>
        <div className="boundary-equation" aria-label={`本模型标注覆盖率：${stats.covered} 除以 ${stats.requirements} 等于 ${stats.coveragePct.toFixed(1)}%`}>
          <div className="be-eyebrow mono">COVERAGE EQUATION · 本模型</div>
          <div className="be-fraction">
            <div className="be-num">
              <div className="be-frac-top">
                <span className="be-big be-covered mono">{stats.covered}</span>
                <span className="be-label">已锚定 LLR</span>
              </div>
              <div className="be-frac-line" />
              <div className="be-frac-bottom">
                <span className="be-big mono">{stats.requirements}</span>
                <span className="be-label">基线 LLR 总数</span>
              </div>
            </div>
            <span className="be-times mono">× 100%</span>
            <span className="be-equal mono">=</span>
            <div className="be-result">
              <span className="be-pct mono">{stats.coveragePct.toFixed(1)}%</span>
              <span className="be-result-k">标注覆盖率</span>
            </div>
          </div>
          <div className="be-foot">
            <span><Icon name="anchor" size={11} /> {stats.validLocations} 处有效锚点</span>
            <span><Icon name="shieldAlert" size={11} /> {stats.gaps} 条缺口未计入分子</span>
          </div>
        </div>
      </section>

      <div className="evidence-main-grid">
        {/* ------------------------------------------------------------ LEFT: RULES + REVIEW */}
        <div className="evidence-col-left">
          <section className="panel rules-panel" aria-labelledby="rules-title">
            <header className="panel-head evidence-panel-head">
              <div className="panel-title-wrap">
                <div className="eyebrow">EXPLAINABLE RULES · 可解释规则</div>
                <h2 id="rules-title" className="panel-title panel-title-sm">标注覆盖率如何得出</h2>
              </div>
              <span className="hash-tag mono">traceweave/v1</span>
            </header>
            <div className="rules-list">
              {rules.map((r) => (
                <div className={`rule-row tone-${r.tone}`} key={r.code}>
                  <div className="rule-code-wrap">
                    <span className="rule-code mono">{r.code}</span>
                    <span className="rule-spine" aria-hidden="true" />
                  </div>
                  <div className="rule-copy">
                    <div className="rule-title">{r.title}</div>
                    <p className="rule-body">{r.body}</p>
                  </div>
                  <code className="rule-formula mono">{r.formula}</code>
                </div>
              ))}
            </div>
            <div className="rules-foot">
              <Icon name="info" size={13} />
              <span>
                规则对所有模型一致适用：分子、分母与列表均由同一份模型数据计算，统计与可点击条目一致。模型字段缺失时界面会明确说明，不补造证据。
              </span>
            </div>
          </section>

          <section className="panel manual-panel" aria-labelledby="manual-title">
            <header className="panel-head evidence-panel-head">
              <div className="panel-title-wrap">
                <div className="eyebrow">HUMAN REVIEW · 仍需人工评审</div>
                <h2 id="manual-title" className="panel-title panel-title-sm">工具不能替你回答的五个问题</h2>
              </div>
              <span className="manual-tag">
                <Icon name="lock" size={12} />
                独立评审
              </span>
            </header>
            <ol className="manual-list">
              {manualReview.map((m) => (
                <li key={m.k} className="manual-item">
                  <span className="manual-num mono">{m.k}</span>
                  <div className="manual-copy">
                    <div className="manual-q">{m.title}</div>
                    <p className="manual-a">{m.text}</p>
                  </div>
                  <span className="manual-open" aria-hidden="true">
                    <Icon name="circleDot" size={15} />
                  </span>
                </li>
              ))}
            </ol>
            <div className="manual-foot">
              <Icon name="shieldCheck" size={13} />
              本页是证据索引与沟通工具，不是符合性判定、适航批准或合规认证的替代物。
            </div>
          </section>
        </div>

        {/* ------------------------------------------------------------ RIGHT: PROVENANCE + ENGINE */}
        <aside className="evidence-col-right">
          <section className="panel provenance-panel" aria-labelledby="provenance-title">
            <header className="panel-head evidence-panel-head">
              <div className="panel-title-wrap">
                <div className="eyebrow">SOURCE PROVENANCE · 来源与完整性</div>
                <h2 id="provenance-title" className="panel-title panel-title-sm">模型来源、哈希与生成信息</h2>
              </div>
              <span className="hash-tag mono">SHA-256</span>
            </header>

            <dl className="ev-meta-grid">
              <div className="ev-meta-cell">
                <dt>模型 Schema</dt>
                <dd className="mono">{model.schemaVersion}</dd>
              </div>
              <div className="ev-meta-cell">
                <dt>项目基线</dt>
                <dd className="mono">{model.project.baseline}</dd>
              </div>
              <div className="ev-meta-cell">
                <dt>生成引擎</dt>
                <dd className="mono">{model.tool.name}{model.tool.version ? ` ${model.tool.version}` : ''}</dd>
              </div>
              <div className="ev-meta-cell">
                <dt>模型生成时间 · UTC</dt>
                <dd className="mono">{formatUtc(model.generatedAt)}</dd>
              </div>
              <div className="ev-meta-cell">
                <dt>数据性质</dt>
                <dd>
                  {model.demo ? (
                    <span className="ev-demo-tag"><span className="demo-pip" />SYNTHETIC DEMO · 合成演示数据</span>
                  ) : (
                    <span className="ev-real-tag"><Icon name="shieldCheck" size={12} />模型未标记为合成演示</span>
                  )}
                </dd>
              </div>
              <div className="ev-meta-cell">
                <dt>快照日期</dt>
                <dd className="mono">{model.project.snapshotDate || '—'}</dd>
              </div>
            </dl>
            {model.demo && (
              <div className="ev-demo-note">
                <Icon name="info" size={13} />
<span>当前模型由合成演示工程生成，仅用于展示工具能力，不代表真实机载软件，也不构成任何符合性、审定或认证证据。</span>
              </div>
            )}

            <div className="ev-source-section">
              <div className="ev-source-head">
                <span className="fp-ico fp-ico-doors"><Icon name="database" size={13} /></span>
                <span className="ev-source-title">DOORS 离线快照</span>
                <span className="fp-count mono">{String(model.sources.doorsSnapshots.length).padStart(2, '0')}</span>
              </div>
              <div className="ev-source-list">
                {model.sources.doorsSnapshots.length === 0 && <div className="fp-empty">模型未提供 DOORS 快照来源信息。</div>}
                {model.sources.doorsSnapshots.map((snap, i) => (
                  <div className="ev-source-card" key={`${snap.file}-${i}`}>
                    <div className="ev-source-card-top">
                      <div className="ev-source-card-name">
                        <div className="ev-source-file mono" title={snap.file}>{snap.file || '未命名 DOORS 快照'}</div>
                        <div className="ev-source-meta">
                          <span className="mono">{snap.module || '未标注模块'}</span>
                          <span className="ev-dot-sep" aria-hidden="true">·</span>
                          <span className="mono">v{snap.moduleVersion || '—'}</span>
                        </div>
                      </div>
                      <CopyButton text={snap.sha256 || ''} label="DOORS 快照完整 SHA-256" />
                    </div>
                    <div className="ev-hash-row">
                      <span className="ev-hash-k mono">SHA-256</span>
                      <code className={`ev-hash mono${snap.sha256 ? '' : ' is-empty'}`}>{snap.sha256 || '模型未提供内容哈希'}</code>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="ev-source-section ev-source-code">
              <div className="ev-source-head">
                <span className="fp-ico fp-ico-code"><Icon name="fileCode" size={13} /></span>
                <span className="ev-source-title">源码文件指纹</span>
                <span className="fp-count mono">{String(model.sources.codeFiles.length).padStart(2, '0')}</span>
                <span className="ev-source-head-note">SHA-256 · 完整摘要</span>
              </div>
              <div className="ev-file-list">
                {model.sources.codeFiles.length === 0 && <div className="fp-empty">模型未提供源码文件来源信息。</div>}
                {model.sources.codeFiles.map((f, i) => (
                  <div className="ev-file-row" key={`${f.file}-${i}`}>
                    <div className="ev-file-main">
                      <div className="ev-file-name-row">
                        <span className="ev-file-path mono" title={f.file}>{f.file}</span>
                        <span className="ev-file-lang mono">{fileLanguageLabel(f.language)}</span>
                      </div>
                      <code className={`ev-file-hash mono${f.sha256 ? '' : ' is-empty'}`} title={f.sha256 ? `完整 SHA-256：${f.sha256}` : '模型未提供 SHA-256'}>
                        {f.sha256 || '未提供内容哈希'}
                      </code>
                    </div>
                    <CopyButton text={f.sha256 || ''} label={`${f.file} 的 SHA-256`} />
                  </div>
                ))}
              </div>
              {model.sources.codeFiles.length > 0 && (
                <div className="ev-file-foot">
                  <Icon name="info" size={12} />
                  共 {model.sources.codeFiles.length} 个文件；短指纹仅用于界面快速比对（如 {shortSha(model.sources.codeFiles[0].sha256, 8)}），归档时请保留上方完整摘要。
                </div>
              )}
            </div>
          </section>

          <section className="panel engine-summary-panel" aria-label="当前模型摘要">
            <div className="engine-summary-title">
              <Icon name="terminal" size={14} />
              <span>当前模型计数摘要</span>
              <span className="mono engine-summary-en">MODEL SUMMARY</span>
            </div>
            <div className="engine-summary-grid">
              <div><span>需求 / 已锚定</span><strong className="mono">{stats.requirements} / {stats.covered}</strong></div>
              <div><span>有效锚点</span><strong className="mono">{stats.validLocations}</strong></div>
              <div><span>缺口</span><strong className="mono is-amber">{stats.gaps}</strong></div>
              <div><span>孤立引用</span><strong className="mono is-rose">{stats.orphanReferences}</strong></div>
              <div><span>总标注值</span><strong className="mono">{stats.totalAnnotations}</strong></div>
              <div><span>引擎提示</span><strong className="mono">{stats.issues}</strong></div>
            </div>
            <div className="engine-summary-note">以上为前端按归一化证据数组重新计算的数值；导出文件与界面使用同一口径。</div>
          </section>
        </aside>
      </div>

      {/* ------------------------------------------------------------ EXPORTS */}
      <section className="exports-section" aria-labelledby="exports-title">
        <div className="exports-head">
          <div className="panel-title-wrap">
            <div className="eyebrow">AUDITABLE EXPORTS · 导出与留档</div>
            <h2 id="exports-title" className="panel-title panel-title-sm">带走一份可复核的证据，而不是一张截图</h2>
          </div>
          <span className="exports-scope"><Icon name="lock" size={12} />全部在浏览器本地生成 · 不上传 · 不修改模型</span>
        </div>
        <div className="exports-grid">
          {exportCards.map((card) => (
            <article className={`export-card panel tone-${card.tone}`} key={card.id}>
              <div className="export-card-top">
                <span className="export-card-icon"><Icon name={card.icon} size={20} /></span>
                <div>
                  <div className="export-card-en mono">{card.en}</div>
                  <h3 className="export-card-title">{card.title}</h3>
                </div>
              </div>
              <p className="export-card-desc">{card.desc}</p>
              <ul className="export-card-points">
                {card.points.map((p, i) => (
                  <li key={i}>
                    <Icon name="check" size={12} />
                    <span>{p}</span>
                  </li>
                ))}
              </ul>
              <button type="button" className={`btn btn-sm export-card-btn ${card.id === 'csv' ? 'btn-primary btn-glow' : 'btn-secondary'}`} onClick={card.onClick} data-testid={card.button}>
                <Icon name={card.icon} size={14} />
                {card.action}
                <Icon name="arrowRight" size={13} />
              </button>
            </article>
          ))}
        </div>
        <div className="exports-footnote">
          <Icon name="shieldCheck" size={13} />
          <span>
            导出内容由当前页面的 trace-model 即时生成，文件名包含基线标识与本地时间戳。{model.demo ? '当前为合成演示数据（SYNTHETIC DEMO），导出件仅供工具演示。' : '导出件不构成批准记录；正式评审签署与构型归档应在受控系统中完成。'}
          </span>
        </div>
      </section>
    </div>
  );
}
