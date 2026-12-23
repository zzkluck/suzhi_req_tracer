import type {
  VerificationOutcome,
  VerificationRequirementStatus,
  VerificationTone,
} from '../data/verification';
import {
  VERIFICATION_TRUST_LINE,
  VERIFICATION_TRUST_LINE_SHORT,
  verificationOutcomeLabel,
  verificationRequirementLabel,
  verificationTone,
} from '../data/verification';
import { Icon } from './Icons';

const TONE_ICON: Record<VerificationTone, 'check' | 'close' | 'warning' | 'slash' | 'info'> = {
  passed: 'check',
  failed: 'close',
  pending: 'warning',
  skipped: 'slash',
  neutral: 'info',
};

/**
 * Per-requirement CI verdict chip. Neutral tones are deliberately used for
 * uncollected/unmapped/not-run so they can never be mistaken for a green pass.
 */
export function VerificationBadge({
  status,
  uncollected = false,
  className = '',
}: {
  status?: VerificationRequirementStatus;
  uncollected?: boolean;
  className?: string;
}) {
  const effective: VerificationRequirementStatus | 'uncollected' = uncollected || !status ? 'uncollected' : status;
  const tone: VerificationTone = effective === 'uncollected' ? 'neutral' : verificationTone(effective);
  const label =
    effective === 'uncollected'
      ? '验证未采集'
      : effective === 'unmapped'
        ? '未映射测试'
        : verificationRequirementLabel(effective);
  return (
    <span
      className={`verify-badge verify-tone-${tone} ${className}`}
      data-verification-badge={effective}
      data-verification-tone={tone}
    >
      <Icon name={effective === 'uncollected' ? 'slash' : TONE_ICON[tone]} size={11} strokeWidth={2} />
      {label}
    </span>
  );
}

/** Per-case result chip: passed green, failed/error red, skipped gray, pending amber. */
export function CaseStatusBadge({
  outcome,
  rawStatus = '',
}: {
  outcome: VerificationOutcome;
  rawStatus?: string;
}) {
  const tone = verificationTone(outcome);
  let label = verificationOutcomeLabel(outcome);
  if (outcome === 'failed' && /^error/i.test(rawStatus.trim())) label = '错误';
  return (
    <span
      className={`verify-case-badge verify-tone-${tone}`}
      data-case-status={outcome}
      data-verification-tone={tone}
      title={rawStatus ? `原始状态：${rawStatus}` : undefined}
    >
      <i aria-hidden="true" />
      {label}
    </span>
  );
}

/** Always-visible trust boundary for self-reported CI results. */
export function VerificationTrust({ compact = false, className = '' }: { compact?: boolean; className?: string }) {
  return (
    <p className={`verify-trust ${compact ? 'is-compact' : ''} ${className}`} data-verification-boundary>
      <Icon name="info" size={13} />
      <span>{compact ? VERIFICATION_TRUST_LINE_SHORT : VERIFICATION_TRUST_LINE}</span>
    </p>
  );
}

const OVERALL_LABEL = {
  passed: '整体通过',
  failed: '存在失败',
  incomplete: '待补全',
  'no-tests': '无用例映射',
  'not-collected': '未采集',
  unknown: '整体状态未知',
} as const;

export function overallStatusLabel(status: keyof typeof OVERALL_LABEL | string): string {
  return OVERALL_LABEL[status as keyof typeof OVERALL_LABEL] ?? OVERALL_LABEL.unknown;
}

export function overallStatusTone(status: string): VerificationTone {
  if (status === 'passed') return 'passed';
  if (status === 'failed') return 'failed';
  if (status === 'incomplete') return 'pending';
  return 'neutral';
}

export function OverallStatusChip({ status }: { status: string }) {
  const tone = overallStatusTone(status);
  return (
    <span
      className={`verify-overall verify-tone-${tone}`}
      data-overall-verification-status={status}
      data-verification-tone={tone}
    >
      <i aria-hidden="true" />
      {overallStatusLabel(status)}
    </span>
  );
}
