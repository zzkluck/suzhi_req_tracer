import { useId } from 'react';
import { useCountUp, usePrefersReducedMotion } from '../lib/hooks';

interface CoverageRingProps {
  pct: number;
  covered: number;
  total: number;
  size?: number;
  duration?: number;
}

/**
 * Precision-instrument coverage gauge: tick bezel, dim full-scale track,
 * cyan→violet progress arc with a bright terminal marker. The percentage is
 * animated with a count-up unless the user asks for reduced motion.
 */
export function CoverageRing({ pct, covered, total, size = 208, duration = 1400 }: CoverageRingProps) {
  const uid = useId().replace(/[^a-zA-Z0-9]/g, '');
  const reduced = usePrefersReducedMotion();
  const safePct = Math.max(0, Math.min(100, Number.isFinite(pct) ? pct : 0));
  const animated = useCountUp(safePct, duration, 1);
  const cx = 110;
  const cy = 110;
  const r = 84;
  const circumference = 2 * Math.PI * r;
  const dash = (safePct / 100) * circumference;

  const ticks: Array<{ x1: number; y1: number; x2: number; y2: number; major: boolean }> = [];
  for (let i = 0; i < 72; i++) {
    const angle = (i * 5 - 90) * (Math.PI / 180);
    const major = i % 6 === 0;
    const r1 = major ? 98.5 : 101;
    const r2 = 105.5;
    ticks.push({
      x1: cx + Math.cos(angle) * r1,
      y1: cy + Math.sin(angle) * r1,
      x2: cx + Math.cos(angle) * r2,
      y2: cy + Math.sin(angle) * r2,
      major,
    });
  }
  const endAngle = (-90 + (safePct / 100) * 360) * (Math.PI / 180);
  const endX = cx + Math.cos(endAngle) * r;
  const endY = cy + Math.sin(endAngle) * r;

  return (
    <div
      className="coverage-ring"
      style={{ width: size, height: size }}
      role="img"
      aria-label={`标注覆盖率 ${safePct.toFixed(1)}%，${total} 条 LLR 中 ${covered} 条已建立代码锚点`}
    >
      <svg viewBox="0 0 220 220" width={size} height={size} aria-hidden="true">
        <defs>
          <linearGradient id={`${uid}-arc`} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#5fe9ff" />
            <stop offset="48%" stopColor="#5a9bff" />
            <stop offset="100%" stopColor="#a184ff" />
          </linearGradient>
          <radialGradient id={`${uid}-halo`} cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#4cbcff" stopOpacity="0.18" />
            <stop offset="58%" stopColor="#5b7dff" stopOpacity="0.07" />
            <stop offset="100%" stopColor="#5b7dff" stopOpacity="0" />
          </radialGradient>
          <filter id={`${uid}-glow`} x="-80%" y="-80%" width="260%" height="260%">
            <feGaussianBlur stdDeviation="3.2" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>
        <circle cx={cx} cy={cy} r="106" fill={`url(#${uid}-halo)`} />
        {/* tick bezel */}
        {ticks.map((t, i) => (
          <line
            key={i}
            x1={t.x1}
            y1={t.y1}
            x2={t.x2}
            y2={t.y2}
            stroke={t.major ? 'rgba(160,190,255,0.5)' : 'rgba(125,155,220,0.2)'}
            strokeWidth={t.major ? 1.25 : 0.8}
            strokeLinecap="round"
          />
        ))}
        {/* dim track */}
        <circle cx={cx} cy={cy} r={r} fill="none" stroke="rgba(120,152,235,0.12)" strokeWidth="10" />
        <circle cx={cx} cy={cy} r={r - 9} fill="none" stroke="rgba(120,152,235,0.065)" strokeWidth="0.8" strokeDasharray="1.5 5.5" />
        {/* progress arc */}
        <circle
          cx={cx}
          cy={cy}
          r={r}
          fill="none"
          stroke={`url(#${uid}-arc)`}
          strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={`${dash} ${circumference}`}
          transform={`rotate(-90 ${cx} ${cy})`}
          filter={`url(#${uid}-glow)`}
          style={{ transition: reduced ? 'none' : 'stroke-dasharray 180ms linear' }}
        />
        {safePct > 0.5 && (
          <g>
            <circle cx={endX} cy={endY} r="7.5" fill="#dffaff" opacity="0.22" style={{ filter: 'blur(2px)' }} />
            <circle cx={endX} cy={endY} r="3.4" fill="#f2fcff" stroke="#7cecff" strokeWidth="1.5" />
          </g>
        )}
        <circle cx={cx} cy={cy} r="68" fill="rgba(7,13,28,0.72)" stroke="rgba(124,158,240,0.12)" strokeWidth="0.8" />
      </svg>
      <div className="ring-center">
        <div className="ring-value" aria-hidden="true">
          {animated.toFixed(1)}
          <span className="ring-pct">%</span>
        </div>
        <div className="ring-caption">标注覆盖率</div>
        <div className="ring-formula">
          <span>{covered}</span> / {total} LLR 已锚定
        </div>
      </div>
    </div>
  );
}
