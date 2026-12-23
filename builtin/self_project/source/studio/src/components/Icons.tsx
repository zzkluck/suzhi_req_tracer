import type { CSSProperties, ReactNode } from 'react';

export type IconName =
  | 'overview'
  | 'studio'
  | 'graph'
  | 'gaps'
  | 'shield'
  | 'search'
  | 'download'
  | 'printer'
  | 'arrowRight'
  | 'arrowLeft'
  | 'arrowUpRight'
  | 'chevronRight'
  | 'close'
  | 'copy'
  | 'check'
  | 'warning'
  | 'file'
  | 'anchor'
  | 'spark'
  | 'info'
  | 'locate'
  | 'layers'
  | 'eye'
  | 'slash'
  | 'sort'
  | 'expand'
  | 'import'
  | 'folder'
  | 'refresh'
  | 'lock'
  | 'lineage';

const paths: Record<IconName, ReactNode> = {
  overview: (
    <>
      <rect x="3.5" y="3.5" width="7" height="7" rx="1.6" />
      <rect x="13.5" y="3.5" width="7" height="7" rx="1.6" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1.6" />
      <rect x="13.5" y="13.5" width="7" height="7" rx="1.6" />
    </>
  ),
  studio: (
    <>
      <rect x="3" y="4" width="5" height="16" rx="1.2" />
      <rect x="12" y="4" width="9" height="7" rx="1.2" />
      <rect x="12" y="15" width="9" height="5" rx="1.2" />
      <path d="M8 9h4M8 14h2" />
    </>
  ),
  graph: (
    <>
      <circle cx="5.2" cy="6.2" r="2.1" />
      <circle cx="5.2" cy="17.8" r="2.1" />
      <circle cx="18.8" cy="12" r="2.3" />
      <path d="M7.3 6.9l9.3 4.2M7.2 17.1l9.4-4.2M5.2 8.3v7.4" />
    </>
  ),
  gaps: (
    <>
      <path d="M12 3.4l9.2 16H2.8l9.2-16z" />
      <path d="M12 9v4.8M12 16.7h.01" />
    </>
  ),
  shield: (
    <>
      <path d="M12 3l7.2 2.8v5.5c0 4.5-2.9 7.7-7.2 9.7-4.3-2-7.2-5.2-7.2-9.7V5.8L12 3z" />
      <path d="M8.7 12l2.2 2.2 4.4-4.6" />
    </>
  ),
  search: (
    <>
      <circle cx="10.8" cy="10.8" r="6.3" />
      <path d="M15.6 15.6L20.5 20.5" />
    </>
  ),
  download: (
    <>
      <path d="M12 3.5v11.2M7.8 10.8L12 15l4.2-4.2M4 16.6v2.7c0 .6.5 1.2 1.2 1.2h13.6c.7 0 1.2-.6 1.2-1.2v-2.7" />
    </>
  ),
  printer: (
    <>
      <path d="M7 8V3.8h10V8M7 17H4.6A1.6 1.6 0 013 15.4v-5.8A1.6 1.6 0 014.6 8h14.8A1.6 1.6 0 0121 9.6v5.8a1.6 1.6 0 01-1.6 1.6H17" />
      <rect x="7" y="13.5" width="10" height="6.7" rx=".8" />
      <path d="M17.6 11.2h.1" />
    </>
  ),
  arrowRight: <path d="M4 12h15M13.2 6.2L19 12l-5.8 5.8" />,
  arrowLeft: <path d="M20 12H5M10.8 6.2L5 12l5.8 5.8" />,
  arrowUpRight: <path d="M7 17L17 7M8.2 7H17v8.8" />,
  chevronRight: <path d="M9 5.5l6.5 6.5L9 18.5" />,
  close: <path d="M5.5 5.5l13 13M18.5 5.5l-13 13" />,
  copy: (
    <>
      <rect x="8.3" y="8.3" width="11.2" height="11.7" rx="2" />
      <path d="M15.6 5.5V4.8c0-1-.8-1.8-1.8-1.8H5.8C4.8 3 4 3.8 4 4.8v8.1c0 1 .8 1.8 1.8 1.8h.8" />
    </>
  ),
  check: <path d="M4.8 12.5l4.6 4.6L19.4 7" />,
  warning: (
    <>
      <path d="M12 3.6l9.1 16.2H2.9L12 3.6z" />
      <path d="M12 9.0v4.6M12 16.5h.01" />
    </>
  ),
  file: (
    <>
      <path d="M6 3.4h8l4.4 4.4v12.8H6V3.4z" />
      <path d="M13.8 3.7v4.4h4.4M9 12h6M9 15.6h4.3" />
    </>
  ),
  anchor: (
    <>
      <circle cx="12" cy="5" r="2.2" />
      <path d="M12 7.2V21M5 13H2.8c0 4.3 3.9 7.8 9.2 7.8s9.2-3.5 9.2-7.8H19M8.2 10.3h7.6" />
    </>
  ),
  spark: (
    <>
      <path d="M12 2.8l1.9 6.2 6.2 1.9-6.2 1.9L12 19l-1.9-6.2L3.9 10.9l6.2-1.9L12 2.8z" />
      <path d="M19 16.5v4M17 18.5h4" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 10.7v6M12 7.2h.01" />
    </>
  ),
  locate: (
    <>
      <circle cx="12" cy="12" r="6.2" />
      <circle cx="12" cy="12" r="1.4" fill="currentColor" stroke="none" />
      <path d="M12 1.8v4M12 18.2v4M1.8 12h4M18.2 12h4" />
    </>
  ),
  layers: (
    <>
      <path d="M12 3.2l9.2 4.9-9.2 4.9L2.8 8.1 12 3.2z" />
      <path d="M3.2 12.2L12 16.9l8.8-4.7M3.2 16.1L12 20.8l8.8-4.7" />
    </>
  ),
  eye: (
    <>
      <path d="M2.2 12S5.7 5.4 12 5.4 21.8 12 21.8 12 18.3 18.6 12 18.6 2.2 12 2.2 12z" />
      <circle cx="12" cy="12" r="2.7" />
    </>
  ),
  slash: (
    <>
      <circle cx="12" cy="12" r="8.8" />
      <path d="M5.8 5.8l12.4 12.4" />
    </>
  ),
  sort: <path d="M7 4.5v15M3.5 8L7 4.5 10.5 8M17 19.5v-15M13.5 16l3.5 3.5 3.5-3.5" />,
  expand: <path d="M8.5 3.8H3.8v4.7M15.5 3.8h4.7v4.7M20.2 15.5v4.7h-4.7M8.5 20.2H3.8v-4.7" />,
  import: (
    <>
      <path d="M12 3.2v11.1M8.1 10.6l3.9 3.9 3.9-3.9" />
      <path d="M4.2 15.7v2.9c0 .9.7 1.6 1.6 1.6h12.4c.9 0 1.6-.7 1.6-1.6v-2.9" />
    </>
  ),
  folder: <path d="M3.3 7.2c0-1 .8-1.8 1.8-1.8h4.2l2 2.3h7.6c1 0 1.8.8 1.8 1.8v7.3c0 1-.8 1.8-1.8 1.8H5.1c-1 0-1.8-.8-1.8-1.8V7.2z" />,
  refresh: (
    <>
      <path d="M19.6 8.2A8.1 8.1 0 005.1 6.1L3.3 8.2M4.4 15.8a8.1 8.1 0 0014.5 2.1l1.8-2.1" />
      <path d="M3.3 4.1v4.1h4.1M20.7 19.9v-4.1h-4.1" />
    </>
  ),
  lock: (
    <>
      <rect x="4.8" y="10.3" width="14.4" height="10.2" rx="2.1" />
      <path d="M8.2 10.3V7.7a3.8 3.8 0 017.6 0v2.6M12 14.3v2.4" />
    </>
  ),
  lineage: (
    <>
      <rect x="3" y="3.5" width="7" height="5" rx="1.2" />
      <rect x="14" y="15.5" width="7" height="5" rx="1.2" />
      <rect x="3" y="15.5" width="7" height="5" rx="1.2" />
      <path d="M6.5 8.5v7M17.5 15.5V12a1.5 1.5 0 00-1.5-1.5H6.5" />
    </>
  ),
};

export function Icon({
  name,
  size = 18,
  className,
  strokeWidth = 1.5,
  style,
}: {
  name: IconName;
  size?: number;
  className?: string;
  strokeWidth?: number;
  style?: CSSProperties;
}) {
  return (
    <svg
      className={className}
      style={style}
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
    >
      {paths[name]}
    </svg>
  );
}

/** SSY TraceWeave mark: two linked traces woven into one unmistakable identity. */
export function BrandMark({ size = 32 }: { size?: number }) {
  return (
    <svg
      className="brand-mark"
      width={size}
      height={size}
      viewBox="0 0 36 36"
      fill="none"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="bm-bg" x1="2" y1="1" x2="34" y2="36" gradientUnits="userSpaceOnUse">
          <stop stopColor="#2D63E8" />
          <stop offset="1" stopColor="#173FA8" />
        </linearGradient>
        <linearGradient id="bm-fg" x1="8" y1="10" x2="29" y2="27" gradientUnits="userSpaceOnUse">
          <stop stopColor="#FFFFFF" />
          <stop offset="1" stopColor="#D5E3FF" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="34" height="34" rx="9" fill="url(#bm-bg)" />
      <rect x="1.5" y="1.5" width="33" height="33" rx="8.5" stroke="white" strokeOpacity=".17" />
      <g transform="rotate(-24 18 18)" stroke="url(#bm-fg)" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round">
        <path d="M15 11.5h-3.4a5 5 0 000 10H15" />
        <path d="M21 11.5h3.4a5 5 0 010 10H21" />
        <path d="M13 16.5h10" />
      </g>
    </svg>
  );
}
