/** Local review markers. They live only in this browser's localStorage and are
 * explicit working notes — never approvals, sign-offs or DOORS write-backs. */
export type Disposition = 'pending' | 'confirmed' | 'proposed' | 'closed';

export const TRIAGE_STORAGE_KEY = 'traceweave.local-review-markers.v1';

export const DISPOSITIONS: Array<{
  value: Disposition;
  label: string;
  action: string;
  description: string;
  tone: 'neutral' | 'amber' | 'cyan' | 'mint';
}> = [
  { value: 'pending', label: '待评审', action: '待评审', description: '尚未形成评审结论；仅表示当前工作区状态。', tone: 'neutral' },
  { value: 'confirmed', label: '已确认问题', action: '确认问题', description: '评审人已确认该缺口或异常成立，需进入处置流程。', tone: 'amber' },
  { value: 'proposed', label: '处置建议已提出', action: '标记为已提出处置', description: '已提出补充实现、补标或基线修订单等建议，尚待责任人处理。', tone: 'cyan' },
  { value: 'closed', label: '本地已关闭', action: '标记为本地已关闭', description: '评审人已在本工作区关闭该条目；不构成合规批准或正式签署记录。', tone: 'mint' },
];

const META = new Map(DISPOSITIONS.map((d) => [d.value, d]));

export function dispositionMeta(value: Disposition | undefined) {
  return META.get(value ?? 'pending') ?? DISPOSITIONS[0];
}

export function isDisposition(v: unknown): v is Disposition {
  return v === 'pending' || v === 'confirmed' || v === 'proposed' || v === 'closed';
}
