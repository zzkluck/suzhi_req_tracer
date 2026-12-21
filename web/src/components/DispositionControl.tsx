import { useId } from 'react';
import { Icon } from './Icon';
import { DISPOSITIONS, dispositionMeta, isDisposition } from '../lib/triage';
import { useWorkspace } from '../state/workspace';

interface DispositionControlProps {
  /** Normalized id of the finding (gap / orphan / issue). */
  targetId: string;
  /** Compact hides the explanatory sentence (used where space is tight). */
  compact?: boolean;
}

/**
 * Local review marker selector. Writes only to this browser's localStorage;
 * never talks to DOORS and is never presented as an approval or signature.
 */
export function DispositionControl({ targetId, compact = false }: DispositionControlProps) {
  const { triage, setDisposition } = useWorkspace();
  const selectId = useId();
  const current = triage[targetId] ?? 'pending';
  const meta = dispositionMeta(current);

  return (
    <div className={`disposition-block${compact ? ' is-compact' : ''}`}>
      <div className="disposition-row">
        <label className="disposition-label" htmlFor={selectId}>
          <Icon name="sliders" size={14} />
          <span>处置状态</span>
          <span className="local-only-tag" title="仅保存在当前浏览器 localStorage，不写入 DOORS，不构成评审批准或电子签名。">
            <Icon name="lock" size={10} />
            本地评审标记
          </span>
        </label>
        <div className={`disposition-select tone-${meta.tone}`}>
          <span className="disp-dot" aria-hidden="true" />
          <select
            id={selectId}
            value={current}
            aria-label="本条目的处置状态（仅本地工作区）"
            onChange={(e) => {
              const next = e.target.value;
              if (isDisposition(next)) setDisposition(targetId, next);
            }}
          >
            {DISPOSITIONS.map((d) => (
              <option key={d.value} value={d.value}>
                {d.label}
              </option>
            ))}
          </select>
          <Icon name="chevronDown" size={13} className="disp-chevron" />
        </div>
      </div>
      {!compact && <div className="disposition-desc">{meta.description}</div>}
    </div>
  );
}
