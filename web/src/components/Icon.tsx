import type { ReactNode, SVGProps } from 'react';

export type IconName =
  | 'overview'
  | 'studio'
  | 'graph'
  | 'radar'
  | 'evidence'
  | 'search'
  | 'command'
  | 'download'
  | 'arrowRight'
  | 'arrowUpRight'
  | 'arrowLeft'
  | 'chevronRight'
  | 'chevronDown'
  | 'shieldCheck'
  | 'shieldAlert'
  | 'link'
  | 'anchor'
  | 'fileCode'
  | 'database'
  | 'clock'
  | 'close'
  | 'check'
  | 'copy'
  | 'printer'
  | 'bolt'
  | 'layers'
  | 'zoomIn'
  | 'zoomOut'
  | 'fit'
  | 'info'
  | 'alertTriangle'
  | 'alertOctagon'
  | 'circleDot'
  | 'branch'
  | 'terminal'
  | 'sliders'
  | 'external'
  | 'spark'
  | 'lock'
  | 'filter'
  | 'list'
  | 'activity'
  | 'book'
  | 'compass'
  | 'wifiOff'
  | 'refresh'
  | 'folder';

const paths: Record<IconName, ReactNode> = {
  overview: (
    <>
      <rect x="3.5" y="3.5" width="7" height="7" rx="1.6" />
      <rect x="13.5" y="3.5" width="7" height="7" rx="1.6" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1.6" />
      <path d="M14 17h6M17 14v6" />
    </>
  ),
  studio: (
    <>
      <rect x="3" y="4" width="18" height="16" rx="2.4" />
      <path d="M3 9h18M9 9v11M14 13l2 2-2 2" />
    </>
  ),
  graph: (
    <>
      <circle cx="5.5" cy="6" r="2.2" />
      <circle cx="18.5" cy="5" r="2.2" />
      <circle cx="18.5" cy="18.5" r="2.2" />
      <circle cx="7" cy="18.5" r="2.2" />
      <path d="M7.6 6.4c3.6.6 6.4 2.4 8.8 3.2M7.7 6.8c2 4.6 5.5 9 8.6 10.6M9 18.1c2.2-4.4 4.3-8.8 7.4-11.2" />
      <circle cx="12.6" cy="12.2" r="1.6" fill="currentColor" stroke="none" />
    </>
  ),
  radar: (
    <>
      <path d="M12 3.2a8.8 8.8 0 1 0 8.8 8.8" />
      <path d="M12 7.2a4.8 4.8 0 1 0 4.8 4.8" />
      <path d="M12 12l6.2-6.2" />
      <circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none" />
      <path d="M16.5 3.8a8.8 8.8 0 0 1 3.7 3.7" />
    </>
  ),
  evidence: (
    <>
      <path d="M6 3.5h8l4 4V20a.8.8 0 0 1-.8.8H6a.8.8 0 0 1-.8-.8V4.3a.8.8 0 0 1 .8-.8z" />
      <path d="M14 3.5v4h4" />
      <path d="M8.4 13.2l2.2 2.2 4.6-4.6" />
    </>
  ),
  search: (
    <>
      <circle cx="11" cy="11" r="7" />
      <path d="M20 20l-3.6-3.6" />
    </>
  ),
  command: (
    <>
      <path d="M9 6.5H7a2 2 0 1 1 2-2v15a2 2 0 1 1-2-2h10a2 2 0 1 1-2 2v-15a2 2 0 1 1 2 2H7" />
    </>
  ),
  download: (
    <>
      <path d="M12 3.5v11M7.5 10.5L12 15l4.5-4.5" />
      <path d="M4.5 17v2.2a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1V17" />
    </>
  ),
  arrowRight: <path d="M4.5 12h15M13.5 6l6 6-6 6" />,
  arrowUpRight: <path d="M7 17L17 7M8 7h9v9" />,
  arrowLeft: <path d="M19.5 12h-15M10.5 6l-6 6 6 6" />,
  chevronRight: <path d="M9 5.5l6.5 6.5L9 18.5" />,
  chevronDown: <path d="M5.5 9l6.5 6.5L18.5 9" />,
  shieldCheck: (
    <>
      <path d="M12 2.8l7.5 3v5.6c0 4.6-3.1 8.2-7.5 9.8-4.4-1.6-7.5-5.2-7.5-9.8V5.8z" />
      <path d="M8.6 11.8l2.4 2.4 4.5-4.6" />
    </>
  ),
  shieldAlert: (
    <>
      <path d="M12 2.8l7.5 3v5.6c0 4.6-3.1 8.2-7.5 9.8-4.4-1.6-7.5-5.2-7.5-9.8V5.8z" />
      <path d="M12 7.6v4.8M12 15.8v.4" />
    </>
  ),
  link: (
    <>
      <path d="M10 13.8a4 4 0 0 0 5.7.2l2.6-2.6a4 4 0 0 0-5.6-5.7l-1.5 1.5" />
      <path d="M14 10.2a4 4 0 0 0-5.7-.2l-2.6 2.6a4 4 0 0 0 5.6 5.7l1.5-1.5" />
    </>
  ),
  anchor: (
    <>
      <circle cx="12" cy="5" r="2.2" />
      <path d="M12 7.2V21M5 13H3.5a8.5 8.5 0 0 0 17 0H19M8 10h8" />
    </>
  ),
  fileCode: (
    <>
      <path d="M6 3h8l4 4v14H6z" />
      <path d="M14 3v4h4M9.6 12l-1.8 2 1.8 2M14.4 12l1.8 2-1.8 2M12.8 11l-1.6 6" />
    </>
  ),
  database: (
    <>
      <ellipse cx="12" cy="5.5" rx="7.5" ry="2.8" />
      <path d="M4.5 5.5v6.3c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8V5.5M4.5 11.8v6.3c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8v-6.3" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="8.6" />
      <path d="M12 7.2V12l3.2 2" />
    </>
  ),
  close: <path d="M6 6l12 12M18 6L6 18" />,
  check: <path d="M4.8 12.6l4.5 4.5L19.2 7" />,
  copy: (
    <>
      <rect x="8.5" y="8.5" width="11.5" height="12" rx="1.8" />
      <path d="M15.5 8.5V5.3a1.8 1.8 0 0 0-1.8-1.8H5.8A1.8 1.8 0 0 0 4 5.3v9.4a1.8 1.8 0 0 0 1.8 1.8h2.7" />
    </>
  ),
  printer: (
    <>
      <path d="M7 8V3.5h10V8M7 17.5H4.8a1.3 1.3 0 0 1-1.3-1.3V9.8A1.3 1.3 0 0 1 4.8 8.5h14.4a1.3 1.3 0 0 1 1.3 1.3v6.4a1.3 1.3 0 0 1-1.3 1.3H17" />
      <rect x="7" y="14" width="10" height="6.5" rx="1" />
    </>
  ),
  bolt: <path d="M13.2 2.5L4.6 13.4h6.2l-1 8.1 8.6-11h-6.2z" />,
  layers: (
    <>
      <path d="M12 3l9 4.8-9 4.8-9-4.8z" />
      <path d="M3.5 12.2l8.5 4.6 8.5-4.6M3.5 16.6l8.5 4.6 8.5-4.6" />
    </>
  ),
  zoomIn: (
    <>
      <circle cx="10.5" cy="10.5" r="6.8" />
      <path d="M19.5 19.5l-4-4M10.5 7.8v5.4M7.8 10.5h5.4" />
    </>
  ),
  zoomOut: (
    <>
      <circle cx="10.5" cy="10.5" r="6.8" />
      <path d="M19.5 19.5l-4-4M7.8 10.5h5.4" />
    </>
  ),
  fit: (
    <>
      <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />
      <rect x="8" y="8" width="8" height="8" rx="1.4" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="8.8" />
      <path d="M12 11v5.4M12 7.6v.4" />
    </>
  ),
  alertTriangle: (
    <>
      <path d="M12 3.3l9.3 16.2H2.7z" />
      <path d="M12 9.2v4.8M12 16.8v.4" />
    </>
  ),
  alertOctagon: (
    <>
      <path d="M8 2.8h8l5.2 5.2v8L16 21.2H8L2.8 16V8z" />
      <path d="M12 7.8v5M12 15.8v.4" />
    </>
  ),
  circleDot: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <circle cx="12" cy="12" r="3" fill="currentColor" stroke="none" />
    </>
  ),
  branch: (
    <>
      <circle cx="6" cy="5" r="2.2" />
      <circle cx="6" cy="19" r="2.2" />
      <circle cx="18" cy="8" r="2.2" />
      <path d="M6 7.2v9.6M18 10.2c0 4-3 4.8-6.2 5.2-3 .4-5.8.4-5.8 1.4" />
    </>
  ),
  terminal: (
    <>
      <rect x="2.8" y="4.2" width="18.4" height="15.6" rx="2.3" />
      <path d="M7 9.2l3 2.8-3 2.8M12.6 15h4.2" />
    </>
  ),
  sliders: (
    <>
      <path d="M4 7h9M17 7h3M4 17h3M11 17h9M4 12h3M11 12h9" />
      <circle cx="15" cy="7" r="2" />
      <circle cx="9" cy="17" r="2" />
      <circle cx="7" cy="12" r="2" />
    </>
  ),
  external: <path d="M13.5 4.5h6v6M19.5 4.5L11 13M9.5 5.5H6a1.8 1.8 0 0 0-1.8 1.8V18A1.8 1.8 0 0 0 6 19.8h10.7a1.8 1.8 0 0 0 1.8-1.8v-3.5" />,
  spark: (
    <>
      <path d="M12 2.8l1.8 5.6 5.4 1.8-5.4 1.8L12 17.6l-1.8-5.6L4.8 10.2l5.4-1.8z" />
      <path d="M18.6 15.4l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7z" />
    </>
  ),
  lock: (
    <>
      <rect x="4.5" y="10" width="15" height="11" rx="2.2" />
      <path d="M8 10V7.3a4 4 0 0 1 8 0V10M12 14.2v2.8" />
    </>
  ),
  filter: <path d="M3.5 5h17l-6.5 7.7v5.8l-4 1.8v-7.6z" />,
  list: (
    <>
      <path d="M8.5 6.5h12M8.5 12h12M8.5 17.5h12" />
      <circle cx="4.2" cy="6.5" r="1" fill="currentColor" stroke="none" />
      <circle cx="4.2" cy="12" r="1" fill="currentColor" stroke="none" />
      <circle cx="4.2" cy="17.5" r="1" fill="currentColor" stroke="none" />
    </>
  ),
  activity: <path d="M2.8 12h4.4l2.3-7.2 4.2 14.4 2.5-7.2h5" />,
  book: (
    <>
      <path d="M3.5 5.2c3-.9 5.7-.4 8.5 1.2 2.8-1.6 5.5-2.1 8.5-1.2v13.6c-3-.9-5.7-.4-8.5 1.2-2.8-1.6-5.5-2.1-8.5-1.2z" />
      <path d="M12 6.4v13.6" />
    </>
  ),
  compass: (
    <>
      <circle cx="12" cy="12" r="8.8" />
      <path d="M15.8 8.2l-2.2 5.4-5.4 2.2 2.2-5.4z" />
    </>
  ),
  wifiOff: (
    <>
      <path d="M3 3l18 18M8.4 13.4a5.2 5.2 0 0 1 7.2 0M5.2 10.2a10 10 0 0 1 3.4-2.1M18.8 10.2a10 10 0 0 0-6.2-2.8M12 18.6v.4" />
    </>
  ),
  folder: <path d="M3 6.5A1.8 1.8 0 0 1 4.8 4.7h4.6l2 2.2h7.8A1.8 1.8 0 0 1 21 8.7v9.5a1.8 1.8 0 0 1-1.8 1.8H4.8A1.8 1.8 0 0 1 3 18.2z" />,
  refresh: (
    <>
      <path d="M20 11.5a8 8 0 0 0-14.7-3.8L3.6 9.8M4 4.6v5.2h5.2" />
      <path d="M4 12.5a8 8 0 0 0 14.7 3.8l1.7-2.1M20 19.4v-5.2h-5.2" />
    </>
  ),
};

interface IconProps extends Omit<SVGProps<SVGSVGElement>, 'name'> {
  name: IconName;
  size?: number;
  strokeWidth?: number;
}

export function Icon({ name, size = 18, strokeWidth = 1.7, className, ...rest }: IconProps) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      className={className ? `icon ${className}` : 'icon'}
      {...rest}
    >
      {paths[name]}
    </svg>
  );
}

/** Original SSY TraceWeave mark: two woven signal traces crossing inside a nav-beacon hexagon. */
export function BrandMark({ size = 38, className = '' }: { size?: number; className?: string }) {
  const id = `tw-mark-${size}`;
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" role="img" aria-label="SSY TraceWeave 溯织" className={className}>
      <defs>
        <linearGradient id={`${id}-bg`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#122447" />
          <stop offset="0.58" stopColor="#0b1430" />
          <stop offset="1" stopColor="#1a1740" />
        </linearGradient>
        <linearGradient id={`${id}-a`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#67ecff" />
          <stop offset="1" stopColor="#539aff" />
        </linearGradient>
        <linearGradient id={`${id}-b`} x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" stopColor="#8a7bff" />
          <stop offset="1" stopColor="#c291ff" />
        </linearGradient>
        <radialGradient id={`${id}-glow`} cx="0.5" cy="0.3" r="0.7">
          <stop offset="0" stopColor="#53d8ff" stopOpacity="0.35" />
          <stop offset="1" stopColor="#53d8ff" stopOpacity="0" />
        </radialGradient>
      </defs>
      <path d="M24 2.8l18.2 10.5v21.4L24 45.2 5.8 34.7V13.3z" fill={`url(#${id}-bg)`} stroke="rgba(132,164,255,.38)" strokeWidth="1.1" />
      <path d="M24 6l15.3 8.8v18.4L24 42 8.7 33.2V14.8z" fill={`url(#${id}-glow)`} />
      {/* woven signal traces */}
      <path d="M11.5 29.5c5.8-14.6 11.4-14.4 16.4-5.6 3 5.4 6 5 8.7-1.4" fill="none" stroke={`url(#${id}-a)`} strokeWidth="2.7" strokeLinecap="round" />
      <path d="M11.5 18.6c5.8 14.6 11.4 14.4 16.4 5.6 3-5.4 6-5 8.7 1.4" fill="none" stroke={`url(#${id}-b)`} strokeWidth="2.7" strokeLinecap="round" opacity="0.95" />
      {/* anchor nodes */}
      <circle cx="11.5" cy="29.5" r="2.2" fill="#081327" stroke="#67ecff" strokeWidth="1.6" />
      <circle cx="11.5" cy="18.6" r="2.2" fill="#081327" stroke="#a58bff" strokeWidth="1.6" />
      <circle cx="32.6" cy="22.2" r="1.8" fill="#d9f8ff" />
      <circle cx="36.6" cy="22.6" r="1.4" fill="#b7a6ff" />
      <path d="M24 9.4v4.2M24 34.4v4.2" stroke="rgba(142,174,255,.45)" strokeWidth="1.1" strokeLinecap="round" />
    </svg>
  );
}
