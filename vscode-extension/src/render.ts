import { randomBytes } from 'node:crypto';
import {
  RELATION_LABELS,
  buildLinkTooltip,
  classifyCard,
  collectKnownIds,
  getIssuesFor,
  getOrphanIds,
  getOrphanReferences,
  getRequirementView,
  getRequirementViews,
  normalizeSearchText,
  plainSummary,
  shortDigest,
  type CardKind,
} from './presentation';
import { getStats } from './model';
import type { CodeLocation, ModelError, RequirementSource, TraceModel } from './types';

export interface RenderOptions {
  nonce?: string;
  themeClass?: string;
  digest?: string;
  modelPath?: string;
}

export type PanelView =
  | { kind: 'overview' }
  | { kind: 'requirement'; id: string };

const THEME_CLASSES = new Set(['vscode-light', 'vscode-dark', 'vscode-high-contrast', 'vscode-high-contrast-light']);

function makeNonce(options: RenderOptions): string {
  return options.nonce ?? randomBytes(16).toString('base64');
}

function themeClassOf(options: RenderOptions): string {
  return options.themeClass && THEME_CLASSES.has(options.themeClass) ? options.themeClass : 'vscode-light';
}

/** Escape every dynamic value before it enters HTML element text or attributes. */
export function escapeHtml(value: unknown): string {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => {
    switch (ch) {
      case '&': return '&amp;';
      case '<': return '&lt;';
      case '>': return '&gt;';
      case '"': return '&quot;';
      default: return '&#39;';
    }
  });
}

function display(value: unknown): string {
  return value === undefined || value === null || value === '' ? '—' : escapeHtml(value);
}

const SHIELD_SVG = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 4.5 6v5.4c0 4.6 3.1 8 7.5 9.6 4.4-1.6 7.5-5 7.5-9.6V6L12 3Z"/><path d="m8.8 12.1 2.2 2.2 4.2-4.5"/></svg>';
const GRID_SVG = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="3.5" width="7" height="7" rx="1.4"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.4"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.4"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.4"/></svg>';
const SEARCH_SVG = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="10.8" cy="10.8" r="6.5"/><path d="m16 16 4.5 4.5"/></svg>';
const RELOAD_SVG = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 11a8 8 0 0 0-14.6-3.6L4 9"/><path d="M4 4v5h5"/><path d="M4 13a8 8 0 0 0 14.6 3.6L20 15"/><path d="M20 20v-5h-5"/></svg>';
const CHECK_SVG = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7"/></svg>';
const ALERT_SVG = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4 2.8 20h18.4L12 4Z"/><path d="M12 10v4.5"/><circle cx="12" cy="17.2" r=".4" fill="currentColor"/></svg>';

const BASE_CSS = `
:root { color-scheme: light dark; }
* { box-sizing: border-box; }
[hidden] { display: none !important; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0; padding: 0;
  font-family: var(--vscode-font-family, -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif);
  font-size: 13px; line-height: 1.6;
  background: var(--tw-bg); color: var(--tw-ink);
  --tw-bg: var(--vscode-editor-background, #ffffff);
  --tw-ink: var(--vscode-editor-foreground, #172033);
  --tw-muted: var(--vscode-descriptionForeground, #5c6b80);
  --tw-surface: var(--vscode-editorWidget-background, #f6f8fb);
  --tw-border: var(--vscode-panel-border, #d9e1ec);
  --tw-accent: #1d4ed8; --tw-accent-soft: #eef4ff; --tw-accent-border: #c7d9fb;
  --tw-ok: #13734a; --tw-ok-bg: #e9f7ef; --tw-ok-border: #bfe5d0;
  --tw-warn: #8a5300; --tw-warn-bg: #fff6e5; --tw-warn-border: #efd397;
  --tw-err: #a1281d; --tw-err-bg: #fef2f1; --tw-err-border: #f1c4be;
  --tw-code-bg: rgba(127, 127, 127, .10);
  --tw-shadow: 0 1px 2px rgba(16, 24, 40, .04), 0 6px 18px rgba(16, 24, 40, .045);
  --tw-blue: var(--vscode-textLink-foreground, #1d4ed8);
}
body.vscode-dark {
  --tw-ink: var(--vscode-editor-foreground, #e6eaf0);
  --tw-muted: var(--vscode-descriptionForeground, #9aa7b8);
  --tw-surface: var(--vscode-editorWidget-background, #20252d);
  --tw-border: var(--vscode-panel-border, #343c48);
  --tw-accent: #8fb2ff; --tw-accent-soft: rgba(88, 140, 255, .14); --tw-accent-border: rgba(120, 163, 255, .34);
  --tw-ok: #63d49b; --tw-ok-bg: rgba(46, 160, 103, .14); --tw-ok-border: rgba(82, 190, 137, .32);
  --tw-warn: #f0bd6a; --tw-warn-bg: rgba(204, 143, 38, .14); --tw-warn-border: rgba(230, 174, 79, .34);
  --tw-err: #ff9a8f; --tw-err-bg: rgba(217, 83, 79, .14); --tw-err-border: rgba(240, 131, 121, .32);
  --tw-code-bg: rgba(255, 255, 255, .075);
  --tw-shadow: 0 1px 2px rgba(0, 0, 0, .22), 0 8px 24px rgba(0, 0, 0, .18);
  --tw-blue: var(--vscode-textLink-foreground, #8fb2ff);
}
body.vscode-high-contrast, body.vscode-high-contrast-light {
  --tw-border: var(--vscode-contrastBorder, var(--vscode-panel-border, #6f6f6f));
  --tw-shadow: none;
  --tw-blue: var(--vscode-textLink-foreground, #1d4ed8);
}
.shell { min-height: 100vh; display: flex; flex-direction: column; }
.topbar {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 12px 24px; border-bottom: 1px solid var(--tw-border);
  background: var(--tw-bg); position: sticky; top: 0; z-index: 5;
}
.brand { display: flex; align-items: center; gap: 8px; min-width: 0; font-weight: 650; letter-spacing: .01em; }
.brand-mark { width: 28px; height: 28px; border-radius: 8px; display: inline-flex; align-items: center; justify-content: center; color: #fff; background: #1d4ed8; flex: none; }
body.vscode-dark .brand-mark { color: #0f1b33; background: #8fb2ff; }
.brand-name { font-size: 14px; }
.brand-divider { width: 1px; height: 14px; background: var(--tw-border); }
.brand-sub { font-size: 12px; font-weight: 500; color: var(--tw-muted); white-space: nowrap; }
.top-actions { display: flex; align-items: center; gap: 6px; }
.page { width: 100%; max-width: 920px; margin: 0 auto; padding: 22px 24px 30px; flex: 1; }
.demo-strip {
  display: flex; align-items: center; justify-content: center; gap: 8px; text-align: center;
  padding: 6px 16px; font-size: 11.5px; color: var(--tw-warn); background: var(--tw-warn-bg);
  border-bottom: 1px solid var(--tw-warn-border);
}
.demo-strip .dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; flex: none; }
.crumbs { display: flex; align-items: center; gap: 8px; margin-bottom: 14px; font-size: 12px; color: var(--tw-muted); }
.crumb-link { border: 0; padding: 0; background: none; color: var(--tw-blue); cursor: pointer; font: inherit; text-decoration: none; }
.crumb-link:hover { text-decoration: underline; }
.card, .hero, .meta-card, .toolbar, .error-card { background: var(--tw-surface); border: 1px solid var(--tw-border); border-radius: 12px; box-shadow: var(--tw-shadow); }
.hero { padding: 24px 26px 25px; position: relative; overflow: hidden; }
.hero::before { content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 4px; background: var(--tw-accent); opacity: .9; }
.hero.kind-gap::before { background: var(--tw-warn); }
.hero.kind-orphan::before, .hero.kind-unknown::before { background: var(--tw-err); }
.id-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 10px; }
.req-id { font-family: var(--vscode-editor-font-family, ui-monospace, SFMono-Regular, Menlo, Consolas, monospace); font-size: 12px; font-weight: 650; letter-spacing: .035em; color: var(--tw-muted); }
h1 { margin: 0 0 14px; font-size: 25px; font-weight: 680; line-height: 1.34; letter-spacing: -.01em; color: var(--tw-ink); overflow-wrap: anywhere; }
.req-text { margin: 0; font-size: 14px; line-height: 1.9; color: var(--tw-ink); white-space: pre-wrap; overflow-wrap: anywhere; }
.lead { margin: 0; font-size: 14px; line-height: 1.85; color: var(--tw-ink); }
.badge { display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 999px; font-size: 11.5px; font-weight: 600; line-height: 1.55; white-space: nowrap; border: 1px solid transparent; }
.badge-ok { color: var(--tw-ok); background: var(--tw-ok-bg); border-color: var(--tw-ok-border); }
.badge-warn { color: var(--tw-warn); background: var(--tw-warn-bg); border-color: var(--tw-warn-border); }
.badge-err { color: var(--tw-err); background: var(--tw-err-bg); border-color: var(--tw-err-border); }
.badge-neutral { color: var(--tw-muted); background: var(--tw-code-bg); border-color: var(--tw-border); }
.btn { display: inline-flex; align-items: center; justify-content: center; gap: 6px; border-radius: 7px; border: 1px solid var(--vscode-button-border, transparent); padding: 6px 11px; font: inherit; font-size: 12px; font-weight: 550; cursor: pointer; white-space: nowrap; color: var(--vscode-button-foreground, #fff); background: var(--vscode-button-background, #1d4ed8); }
.btn:hover { background: var(--vscode-button-hoverBackground, #1743b8); }
.btn:focus-visible, .filter-btn:focus-visible, .req-row:focus-visible, .stat-link:focus-visible, .crumb-link:focus-visible, .input:focus-visible { outline: 2px solid var(--vscode-focusBorder, var(--tw-accent)); outline-offset: 2px; }
.btn-ghost { background: transparent; color: var(--vscode-foreground, var(--tw-ink)); border-color: transparent; }
.btn-ghost:hover { background: var(--tw-code-bg); }
.btn-secondary { background: transparent; color: var(--tw-ink); border-color: var(--tw-border); }
.btn-secondary:hover { background: var(--tw-code-bg); }
.btn-secondary.is-active { color: var(--tw-accent); border-color: var(--tw-accent-border); background: var(--tw-accent-soft); }
.callout { display: flex; gap: 12px; align-items: flex-start; margin-top: 16px; padding: 13px 15px; border: 1px solid var(--tw-warn-border); border-radius: 10px; background: var(--tw-warn-bg); color: var(--tw-warn); }
.callout-err { border-color: var(--tw-err-border); background: var(--tw-err-bg); color: var(--tw-err); }
.callout-info { border-color: var(--tw-border); background: var(--tw-surface); color: var(--tw-muted); margin-top: 18px; }
.callout-mark { width: 22px; height: 22px; border-radius: 50%; border: 1.5px solid currentColor; display: inline-flex; align-items: center; justify-content: center; font-weight: 750; font-size: 13px; flex: none; margin-top: 1px; }
.callout strong { display: block; font-size: 13px; font-weight: 680; }
.callout p { margin: 3px 0 0; font-size: 12.5px; line-height: 1.7; color: var(--tw-warn); opacity: .95; }
.callout-err p { color: var(--tw-err); }
.callout-info strong { color: var(--tw-ink); }
.section { margin-top: 24px; }
.section-head { display: flex; align-items: baseline; gap: 8px; margin-bottom: 10px; }
h2 { margin: 0; font-size: 13px; font-weight: 680; letter-spacing: .01em; color: var(--tw-ink); }
.section-sub { font-size: 12px; color: var(--tw-muted); }
.count-pill { display: inline-flex; align-items: center; justify-content: center; min-width: 20px; padding: 0 6px; border-radius: 999px; font-size: 11px; line-height: 18px; font-weight: 600; background: var(--tw-code-bg); color: var(--tw-muted); }
.loc-list { display: flex; flex-direction: column; gap: 10px; }
.loc-card { background: var(--tw-surface); border: 1px solid var(--tw-border); border-radius: 10px; padding: 14px 16px; display: flex; align-items: center; gap: 14px; justify-content: space-between; }
.loc-main { min-width: 0; flex: 1; }
.loc-top { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; margin-bottom: 3px; }
.loc-index { font-family: var(--vscode-editor-font-family, ui-monospace, monospace); font-size: 10.5px; font-weight: 650; color: var(--tw-muted); background: var(--tw-code-bg); border-radius: 5px; padding: 1px 5px; }
code { font-family: var(--vscode-editor-font-family, ui-monospace, SFMono-Regular, Menlo, Consolas, monospace); }
.symbol { font-size: 13px; font-weight: 650; color: var(--tw-blue); overflow-wrap: anywhere; }
.signature { display: block; font-size: 11.5px; color: var(--tw-muted); white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.65; margin-bottom: 9px; }
.loc-meta { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.meta-chip { display: inline-flex; align-items: center; gap: 5px; padding: 1px 7px; border-radius: 5px; background: var(--tw-code-bg); color: var(--tw-muted); font-size: 11px; line-height: 1.7; max-width: 100%; overflow-wrap: anywhere; }
.meta-chip code { color: var(--tw-ink); font-size: 11px; }
.meta-chip .tag { color: var(--tw-blue); font-weight: 600; }
.empty-state { border: 1px dashed var(--tw-border); border-radius: 10px; padding: 22px 18px; text-align: center; color: var(--tw-muted); background: var(--tw-bg); }
.empty-state strong { display: block; color: var(--tw-ink); font-size: 13px; margin-bottom: 4px; }
.empty-state p { margin: 0 auto; max-width: 480px; font-size: 12px; line-height: 1.7; }
.meta-card { padding: 18px 20px 16px; }
.meta-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px 16px; margin: 0; }
.meta-item dt { font-size: 11px; color: var(--tw-muted); margin-bottom: 2px; letter-spacing: .015em; }
.meta-item dd { margin: 0; font-size: 12.5px; font-weight: 550; color: var(--tw-ink); overflow-wrap: anywhere; }
.meta-source-file { margin-top: 14px; padding-top: 13px; border-top: 1px solid var(--tw-border); display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 11.5px; color: var(--tw-muted); }
.meta-source-file code { color: var(--tw-ink); background: var(--tw-code-bg); padding: 2px 7px; border-radius: 5px; font-size: 11.5px; overflow-wrap: anywhere; }
.issue-box { margin-top: 10px; border: 1px solid var(--tw-err-border); background: var(--tw-err-bg); border-radius: 10px; padding: 11px 14px; font-size: 12px; color: var(--tw-err); }
.issue-box strong { font-weight: 680; }
.issue-box code { font-size: 11px; margin-right: 6px; }
.page-footer { margin-top: 24px; padding-top: 14px; border-top: 1px solid var(--tw-border); color: var(--tw-muted); font-size: 11.5px; line-height: 1.75; }
.page-footer .key { color: var(--tw-ink); font-weight: 650; }
.model-stamp { margin-top: 5px; font-family: var(--vscode-editor-font-family, ui-monospace, monospace); font-size: 10.5px; color: var(--tw-muted); overflow-wrap: anywhere; }
/* Overview */
.overview-hero { padding: 24px 26px 22px; }
.eyebrow { font-size: 10.5px; font-weight: 700; letter-spacing: .12em; color: var(--tw-accent); text-transform: uppercase; margin-bottom: 8px; }
.overview-hero h1 { font-size: 26px; margin-bottom: 8px; }
.overview-desc { margin: 0; color: var(--tw-muted); font-size: 12.5px; line-height: 1.8; max-width: 720px; }
.overview-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; margin-top: 13px; }
.stats-grid { display: grid; grid-template-columns: 1.35fr 1fr 1fr; gap: 12px; margin-top: 14px; }
.stat-card { background: var(--tw-surface); border: 1px solid var(--tw-border); border-radius: 11px; padding: 15px 16px 13px; display: flex; flex-direction: column; min-height: 132px; box-shadow: var(--tw-shadow); }
.stat-label { font-size: 11.5px; font-weight: 600; color: var(--tw-muted); display: flex; align-items: center; gap: 6px; }
.stat-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--tw-muted); }
.stat-ok .stat-dot { background: var(--tw-ok); } .stat-warn .stat-dot { background: var(--tw-warn); } .stat-err .stat-dot { background: var(--tw-err); }
.stat-number { font-size: 30px; line-height: 1.25; font-weight: 700; letter-spacing: -.02em; color: var(--tw-ink); margin-top: 3px; font-variant-numeric: tabular-nums; }
.stat-number .slash { font-size: 16px; font-weight: 500; color: var(--tw-muted); margin-left: 3px; }
.stat-ok .stat-number { color: var(--tw-ok); } .stat-warn .stat-number { color: var(--tw-warn); } .stat-err .stat-number { color: var(--tw-err); }
.stat-note { font-size: 11.5px; color: var(--tw-muted); line-height: 1.6; }
.stat-link { margin-top: auto; padding: 5px 0 0; align-self: flex-start; background: none; border: 0; color: var(--tw-blue); font: inherit; font-size: 11.5px; font-weight: 600; cursor: pointer; }
.stat-link:hover { text-decoration: underline; }
.progress { width: 100%; height: 5px; accent-color: var(--tw-ok); margin: 7px 0 5px; border-radius: 99px; display: block; }
.toolbar { margin-top: 16px; padding: 12px; display: flex; flex-wrap: wrap; align-items: center; gap: 9px; }
.search-wrap { flex: 1 1 210px; display: flex; align-items: center; gap: 7px; border: 1px solid var(--vscode-input-border, var(--tw-border)); background: var(--vscode-input-background, var(--tw-bg)); border-radius: 7px; padding: 0 9px; color: var(--tw-muted); min-height: 31px; }
.search-wrap:focus-within { border-color: var(--vscode-focusBorder, var(--tw-accent)); }
.input { flex: 1; min-width: 0; border: 0; outline: 0; padding: 6px 0; background: transparent; color: var(--vscode-input-foreground, var(--tw-ink)); font: inherit; font-size: 12px; }
.input::placeholder { color: var(--tw-muted); opacity: .9; }
.filters { display: flex; flex-wrap: wrap; gap: 4px; }
.filter-btn { border: 1px solid transparent; background: transparent; color: var(--tw-muted); padding: 4px 8px; border-radius: 6px; font: inherit; font-size: 11.5px; font-weight: 550; cursor: pointer; display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; }
.filter-btn:hover { background: var(--tw-code-bg); color: var(--tw-ink); }
.filter-btn .n { font-size: 10.5px; opacity: .8; font-variant-numeric: tabular-nums; }
.filter-btn.is-active { color: var(--tw-accent); background: var(--tw-accent-soft); border-color: var(--tw-accent-border); }
.req-list { margin-top: 18px; }
.group-head { display: flex; align-items: baseline; gap: 7px; margin: 0 2px 8px; }
.group-desc { margin: 0 2px 8px; font-size: 11.5px; color: var(--tw-muted); }
.rows { display: flex; flex-direction: column; gap: 7px; }
.req-row { width: 100%; text-align: left; display: flex; align-items: center; gap: 12px; justify-content: space-between; padding: 12px 14px; border: 1px solid var(--tw-border); border-radius: 10px; background: var(--tw-surface); color: var(--tw-ink); font: inherit; cursor: pointer; box-shadow: var(--tw-shadow); transition: border-color .12s ease; }
.req-row:hover { border-color: var(--tw-accent-border); }
.req-row[data-kind="gap"] { border-left: 3px solid var(--tw-warn); }
.req-row[data-kind="orphan"] { border-left: 3px solid var(--tw-err); }
.req-row-main { min-width: 0; display: flex; flex-direction: column; gap: 2px; flex: 1; }
.req-row-top { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.req-row-id { font-size: 11px; font-weight: 650; color: var(--tw-muted); letter-spacing: .03em; }
.req-row-anchors { font-size: 10.5px; color: var(--tw-muted); }
.req-row-title { font-size: 13px; font-weight: 620; line-height: 1.55; color: var(--tw-ink); overflow-wrap: anywhere; }
.req-row-summary { font-size: 11.5px; line-height: 1.65; color: var(--tw-muted); display: -webkit-box; -webkit-line-clamp: 1; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
.req-row-arrow { color: var(--tw-muted); font-size: 15px; flex: none; opacity: .7; }
.req-row:hover .req-row-arrow { color: var(--tw-accent); opacity: 1; }
.orphan-group { margin-top: 22px; }
.search-empty { margin-top: 18px; }
/* Error state */
.error-card { margin-top: 28px; padding: 28px 28px 26px; }
.error-mark { width: 36px; height: 36px; border-radius: 10px; background: var(--tw-warn-bg); color: var(--tw-warn); border: 1px solid var(--tw-warn-border); display: flex; align-items: center; justify-content: center; font-size: 19px; font-weight: 700; margin-bottom: 15px; }
.error-card h1 { font-size: 23px; margin-bottom: 10px; }
.error-message { margin: 0; font-size: 13px; line-height: 1.85; color: var(--tw-ink); overflow-wrap: anywhere; }
.error-detail { margin-top: 11px; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; font-size: 11px; color: var(--tw-muted); }
.error-detail code { background: var(--tw-code-bg); border-radius: 5px; padding: 2px 6px; overflow-wrap: anywhere; }
.error-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 18px; }
.fix-box { margin-top: 18px; padding: 14px 16px; background: var(--tw-surface); border: 1px solid var(--tw-border); border-radius: 10px; font-size: 12px; color: var(--tw-muted); line-height: 1.8; }
.fix-box strong { color: var(--tw-ink); font-weight: 650; }
.fix-box pre { margin: 8px 0 0; padding: 9px 11px; border-radius: 7px; background: var(--tw-code-bg); color: var(--tw-ink); font-family: var(--vscode-editor-font-family, ui-monospace, monospace); font-size: 11px; overflow-x: auto; line-height: 1.7; white-space: pre; }
@media (max-width: 680px) {
  .topbar { padding: 10px 15px; } .page { padding: 16px 14px 24px; }
  .hero, .overview-hero { padding: 19px 18px 20px; } h1 { font-size: 22px; } .overview-hero h1 { font-size: 22px; }
  .stats-grid { grid-template-columns: 1fr 1fr; } .stat-card:first-child { grid-column: 1 / -1; min-height: 105px; }
  .meta-grid { grid-template-columns: 1fr 1fr; } .loc-card { align-items: flex-start; flex-direction: column; gap: 10px; }
  .brand-divider, .brand-sub { display: none; } .req-text { font-size: 13px; }
  .error-card { padding: 21px 18px; }
}
@media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
`;

/**
 * Client script is static (no model data interpolated), nonce-protected and
 * communicates only through validated webview messages.
 */
const CLIENT_JS = `
(function () {
  var api = acquireVsCodeApi();
  function send(message) { api.postMessage(message); }
  document.addEventListener('click', function (event) {
    var el = event.target && event.target.closest ? event.target.closest('[data-action]') : null;
    if (!el) return;
    var action = el.getAttribute('data-action');
    if (action === 'open') {
      var id = el.getAttribute('data-id');
      if (id) send({ type: 'open', id: id });
    } else if (action === 'reveal') {
      var uid = el.getAttribute('data-uid');
      if (uid) send({ type: 'reveal', uid: uid });
    } else if (action === 'overview') {
      send({ type: 'overview' });
    } else if (action === 'reload') {
      send({ type: 'reload' });
    } else if (action === 'openSettings') {
      send({ type: 'openSettings' });
    } else if (action === 'filter') {
      var filter = el.getAttribute('data-filter');
      if (filter) setFilter(filter);
    }
  });
  var input = document.getElementById('tw-search');
  var rows = Array.prototype.slice.call(document.querySelectorAll('.req-row'));
  var filterButtons = Array.prototype.slice.call(document.querySelectorAll('.filter-btn'));
  var reqGroup = document.getElementById('tw-requirements');
  var orphanGroup = document.getElementById('tw-orphans');
  var empty = document.getElementById('tw-empty');
  var activeFilter = 'all';
  function apply() {
    if (!rows.length) return;
    var query = input ? input.value.trim().toLowerCase() : '';
    var visibleReqs = 0, visibleOrphans = 0;
    rows.forEach(function (row) {
      var kind = row.getAttribute('data-kind');
      var hay = row.getAttribute('data-search') || '';
      var matchesFilter = activeFilter === 'all' || kind === activeFilter;
      var matchesQuery = query === '' || hay.indexOf(query) !== -1;
      var show = matchesFilter && matchesQuery;
      row.hidden = !show;
      if (show) { if (kind === 'orphan') visibleOrphans += 1; else visibleReqs += 1; }
    });
    if (reqGroup) reqGroup.hidden = visibleReqs === 0;
    if (orphanGroup) orphanGroup.hidden = visibleOrphans === 0;
    if (empty) empty.hidden = (visibleReqs + visibleOrphans) > 0;
  }
  function setFilter(filter) {
    activeFilter = filter || 'all';
    filterButtons.forEach(function (button) {
      var on = button.getAttribute('data-filter') === activeFilter;
      button.classList.toggle('is-active', on);
      button.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    apply();
    if (input && activeFilter !== 'all') { try { input.focus({ preventScroll: true }); } catch (e) {} }
  }
  if (input) input.addEventListener('input', apply);
  window.addEventListener('message', function (event) {
    var msg = event.data;
    if (msg && msg.type === 'focusSearch' && input) input.focus();
  });
})();
`;

function htmlDocument(title: string, bodyClass: string, nonce: string, body: string, script = true): string {
  return `<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${nonce}'; script-src 'nonce-${nonce}'; base-uri 'none'; form-action 'none';">
<title>${escapeHtml(title)}</title>
<style nonce="${nonce}">${BASE_CSS}</style>
</head>
<body class="${bodyClass}">
${body}
${script ? `<script nonce="${nonce}">${CLIENT_JS}</script>` : ''}
</body>
</html>`;
}

function brandHeader(options: RenderOptions, withOverview: boolean): string {
  const overviewBtn = withOverview
    ? `<button type="button" class="btn btn-ghost" data-action="overview" title="查看全部需求">${GRID_SVG}<span>需求总览</span></button>`
    : '';
  return `<header class="topbar">
  <div class="brand"><span class="brand-mark">${SHIELD_SVG}</span><span class="brand-name">TraceWeave</span><span class="brand-divider"></span><span class="brand-sub">SSY 需求查看器 · 只读</span></div>
  <nav class="top-actions" aria-label="面板操作">${overviewBtn}<button type="button" class="btn btn-ghost" data-action="reload" title="重新读取 trace-model.json">${RELOAD_SVG}<span>重新加载</span></button></nav>
</header>
${options ? '' : ''}`;
}

function demoStrip(model: TraceModel): string {
  return model.demo === true
    ? `<div class="demo-strip" role="note"><span class="dot"></span><span>合成演示数据 · 仅用于工具验证，不构成适航、符合性或认证证据</span></div>`
    : '';
}

function footer(model: TraceModel, options: RenderOptions): string {
  const digest = options.digest ? `sha256 ${shortDigest(options.digest)}… · ` : '';
  const generated = model.generatedAt ? ` · 模型生成于 ${escapeHtml(model.generatedAt)}` : '';
  return `<footer class="page-footer">
  <div><span class="key">口径说明：</span>标注覆盖 ≠ 验证通过。这里只读展示离线引擎最终产出的 canonical 模型；需求是否被实现、验证或批准，请以正式工程与评审结论为准。</div>
  <div class="model-stamp">trace-model.json · ${escapeHtml(model.schemaVersion)} · ${escapeHtml(digest)}${generated}</div>
</footer>`;
}

function badge(kind: CardKind | 'source'): string {
  if (kind === 'linked') return `<span class="badge badge-ok">${CHECK_SVG}${RELATION_LABELS.linked}</span>`;
  if (kind === 'gap') return `<span class="badge badge-warn">${ALERT_SVG}${RELATION_LABELS.gap}</span>`;
  if (kind === 'orphan') return `<span class="badge badge-err">${ALERT_SVG}${RELATION_LABELS.orphan}</span>`;
  if (kind === 'unknown') return `<span class="badge badge-neutral">${RELATION_LABELS.unknown}</span>`;
  return `<span class="badge badge-neutral">${escapeHtml(kind)}</span>`;
}

function gapCallout(): string {
  return `<div class="callout" role="status"><span class="callout-mark" aria-hidden="true">!</span><div><strong>需求存在但未找到代码锚点</strong><p>该需求已存在于需求快照中，但最终模型中没有任何有效的代码标注指向它。它计入标注覆盖缺口，不代表需求已被实现或验证。</p></div></div>`;
}

function locationCard(loc: CodeLocation, index: number, id: string): string {
  const lineNumber = loc.anchorLine;
  return `<div class="loc-card" data-location-uid="${escapeHtml(loc.uid)}">
  <div class="loc-main">
    <div class="loc-top"><span class="loc-index">${String(index + 1).padStart(2, '0')}</span><code class="symbol">${escapeHtml(loc.symbol)}</code></div>
    <code class="signature">${escapeHtml(loc.signature)}</code>
    <div class="loc-meta">
      <span class="meta-chip" title="模型 codeLocations[].file 与 anchorLine（函数声明行）">${escapeHtml(loc.file)}:<code>${escapeHtml(lineNumber)}</code></span>
      <span class="meta-chip" title="模型 codeLocations[].tagLine（标注所在行）">标注行 <code>L${escapeHtml(loc.tagLine)}</code></span>
      <span class="meta-chip" title="模型 codeLocations[].evidence">${escapeHtml(loc.evidence)}</span>
    </div>
  </div>
  <button type="button" class="btn btn-secondary" data-action="reveal" data-uid="${escapeHtml(loc.uid)}" data-req-id="${escapeHtml(id)}" title="在编辑器中打开 ${escapeHtml(loc.file)}:${escapeHtml(lineNumber)} 并临时高亮">跳转到代码位置 <span aria-hidden="true">→</span></button>
</div>`;
}

function metadataCard(req: { source?: RequirementSource }): string {
  const s = req.source ?? {};
  const kindLabel = typeof s.kind === 'string' && s.kind.toLowerCase() === 'doors' ? 'DOORS 快照' : display(s.kind);
  const rowInfo = s.row !== undefined ? `:${String(s.row)}` : '';
  const fields: Array<[string, unknown]> = [
    ['来源类型', kindLabel],
    ['DOORS 模块', s.module],
    ['模块版本', s.moduleVersion],
    ['Absolute Number', s.absoluteNumber],
    ['Object ID', s.objectId],
    ['来源状态', s.status],
    ['快照时间', s.modified],
    ['快照日期', (req as { source?: RequirementSource }).source?.['snapshotDate']],
  ];
  const shown = fields.filter(([, value]) => value !== undefined && value !== null && value !== '');
  const grid = shown.map(([label, value]) => `<div class="meta-item"><dt>${escapeHtml(label)}</dt><dd>${display(value)}</dd></div>`).join('');
  const sourceFile = s.file
    ? `<div class="meta-source-file"><span>来源文件</span><code>${escapeHtml(s.file)}${escapeHtml(rowInfo)}</code></div>`
    : '';
  return `<section class="section" aria-labelledby="tw-meta-title">
  <div class="section-head"><h2 id="tw-meta-title">需求来源</h2><span class="section-sub">来自离线模型的需求快照 · 只读元数据</span></div>
  <div class="meta-card">
    ${grid ? `<dl class="meta-grid">${grid}</dl>` : '<div class="empty-state"><p>模型未提供该需求的来源元数据。</p></div>'}
    ${sourceFile}
  </div>
</section>`;
}

function issuesFor(model: TraceModel, id: string): string {
  const issues = getIssuesFor(model, id);
  if (issues.length === 0) return '';
  return issues.map((issue) => `<div class="issue-box" role="note">${issue.id ? `<code>${escapeHtml(issue.id)}</code>` : ''}<code>${escapeHtml(issue.code ?? 'ISSUE')}</code><strong>${escapeHtml(issue.severity ?? 'info')}</strong><div>${escapeHtml(issue.message)}</div>${issue.file ? `<div class="meta-stamp">${escapeHtml(issue.file)}${issue.line ? `:${escapeHtml(issue.line)}` : ''}</div>` : ''}</div>`).join('');
}

/** Render a requirement, gap, orphan reference or unknown-ID card. */
export function renderCardHtml(model: TraceModel, id: string, options: RenderOptions = {}): string {
  const nonce = makeNonce(options);
  const themeClass = themeClassOf(options);
  const kind = classifyCard(model, id);
  const view = getRequirementView(model, id);
  let content = '';

  if (view) {
    const req = view.requirement;
    const sourceStatus = req.source?.status ? `<span class="badge badge-neutral" title="来自需求快照的源状态，不等同于验证结论">来源 ${escapeHtml(req.source.status)}</span>` : '';
    const locsHtml = view.locations.length > 0
      ? `<div class="loc-list">${view.locations.map((loc, index) => locationCard(loc, index, id)).join('')}</div>`
      : `<div class="empty-state"><strong>尚无实现位置</strong><p>模型中没有任何 ${escapeHtml(id)} 的有效代码标注记录。当离线引擎发现新的 @satisfies 标注并重新生成 trace-model.json 后，这里会自动出现位置。</p></div>`;
    content = `<nav class="crumbs" aria-label="面包屑"><button type="button" class="crumb-link" data-action="overview">需求总览</button><span aria-hidden="true">/</span><span>${escapeHtml(id)}</span></nav>
<article class="hero kind-${kind}" aria-labelledby="tw-title">
  <div class="id-row"><span class="req-id">${escapeHtml(req.id)}</span>${badge(kind)}${sourceStatus}</div>
  <h1 id="tw-title">${escapeHtml(req.title)}</h1>
  <p class="req-text">${escapeHtml(req.text)}</p>
</article>
${kind === 'gap' ? gapCallout() : ''}
<section class="section" aria-labelledby="tw-locations-title">
  <div class="section-head"><h2 id="tw-locations-title">代码实现位置</h2><span class="count-pill">${view.locations.length} 处</span>${view.locations.length > 0 ? '<span class="section-sub">点击右侧按钮跳转到函数声明并临时高亮</span>' : ''}</div>
  ${locsHtml}
</section>
${metadataCard(req)}
${issuesFor(model, id)}`;
  } else if (kind === 'orphan') {
    const refs = getOrphanReferences(model, id);
    const refsHtml = refs.length > 0
      ? refs.map((ref, index) => ref.location
        ? locationCard(ref.location, index, id)
        : `<div class="loc-card"><div class="loc-main"><div class="loc-top"><span class="loc-index">${String(index + 1).padStart(2, '0')}</span><code class="symbol">${escapeHtml(ref.symbol ?? '（未知符号）')}</code></div><div class="loc-meta"><span class="meta-chip">${escapeHtml(ref.file)}:<code>${escapeHtml(ref.line)}</code></span>${ref.evidence ? `<span class="meta-chip">${escapeHtml(ref.evidence)}</span>` : ''}</div></div></div>`).join('')
      : '<div class="empty-state"><p>模型未提供该孤立引用的位置明细。</p></div>';
    content = `<nav class="crumbs" aria-label="面包屑"><button type="button" class="crumb-link" data-action="overview">需求总览</button><span aria-hidden="true">/</span><span>${escapeHtml(id)}</span></nav>
<article class="hero kind-orphan" aria-labelledby="tw-title">
  <div class="id-row"><span class="req-id">${escapeHtml(id)}</span>${badge('orphan')}</div>
  <h1 id="tw-title">未找到对应需求</h1>
  <p class="lead">此标识符出现在源代码的标注中，但最终模型的需求快照里没有定义它。它可能是拼写错误、过期引用，或尚未导入的需求。</p>
</article>
<div class="callout callout-err" role="status"><span class="callout-mark" aria-hidden="true">!</span><div><strong>孤立引用 · 未知标识符 ${escapeHtml(id)}</strong><p>该引用不指向任何已定义需求，不能计入标注覆盖。请核对源文件标注或需求导入快照。</p></div></div>
<section class="section" aria-labelledby="tw-ref-title">
  <div class="section-head"><h2 id="tw-ref-title">引用位置</h2><span class="count-pill">${refs.length} 处</span></div>
  <div class="loc-list">${refsHtml}</div>
</section>
${issuesFor(model, id)}`;
  } else {
    content = `<nav class="crumbs" aria-label="面包屑"><button type="button" class="crumb-link" data-action="overview">需求总览</button><span aria-hidden="true">/</span><span>${escapeHtml(id)}</span></nav>
<article class="hero kind-unknown" aria-labelledby="tw-title">
  <div class="id-row"><span class="req-id">${escapeHtml(id)}</span>${badge('unknown')}</div>
  <h1 id="tw-title">模型中没有这个标识符</h1>
  <p class="lead">既没有找到同 ID 的需求，也没有找到对应的代码标注或孤立引用。请检查模型是否已更新，或返回总览选择其他需求。</p>
</article>`;
  }

  const body = `<div class="shell">
${brandHeader(options, true)}
${demoStrip(model)}
<main class="page">${content}${footer(model, options)}</main>
</div>`;
  const title = view ? `${id} · ${view.requirement.title} — SSY TraceWeave` : `${id} · ${RELATION_LABELS[kind]} — SSY TraceWeave`;
  return htmlDocument(title, themeClass, nonce, body);
}

function requirementRow(view: ReturnType<typeof getRequirementViews>[number]): string {
  const req = view.requirement;
  const locs = view.locations;
  const search = normalizeSearchText([req.id, req.title, req.text, req.source?.module, req.source?.objectId].filter(Boolean).join(' '));
  const anchorText = locs.length > 0 ? `${locs.length} 处锚点 · 最新 ${locs[0]?.file}:${locs[0]?.anchorLine}` : '无代码锚点';
  const label = view.state === 'linked' ? `${CHECK_SVG}${RELATION_LABELS.linked}` : `${ALERT_SVG}${RELATION_LABELS.gap}`;
  return `<button type="button" class="req-row" data-action="open" data-kind="${view.state}" data-id="${escapeHtml(req.id)}" data-search="${escapeHtml(search)}" aria-label="查看 ${escapeHtml(req.id)} ${escapeHtml(req.title)}（${RELATION_LABELS[view.state]}）">
  <span class="req-row-main">
    <span class="req-row-top"><code class="req-row-id">${escapeHtml(req.id)}</code><span class="badge badge-${view.state === 'linked' ? 'ok' : 'warn'}">${label}</span><span class="req-row-anchors">${escapeHtml(anchorText)}</span></span>
    <span class="req-row-title">${escapeHtml(req.title)}</span>
    <span class="req-row-summary">${escapeHtml(plainSummary(req.text, 130))}</span>
  </span>
  <span class="req-row-arrow" aria-hidden="true">→</span>
</button>`;
}

/** Thin overview: all requirements, search and linked/gap/orphan filters. */
export function renderOverviewHtml(model: TraceModel, options: RenderOptions = {}): string {
  const nonce = makeNonce(options);
  const themeClass = themeClassOf(options);
  const stats = getStats(model);
  const views = getRequirementViews(model);
  const linkedViews = views.filter((view) => view.state === 'linked');
  const gapViews = views.filter((view) => view.state === 'gap');
  const orphanIds = getOrphanIds(model);
  const reqRows = views.map(requirementRow).join('');
  const orphanRows = orphanIds.map((id) => {
    const refs = getOrphanReferences(model, id);
    const where = refs.map((ref) => `${ref.file}:${ref.line}`).join(' · ');
    const search = normalizeSearchText([id, '孤立引用', where, ...refs.map((ref) => ref.symbol ?? '')].join(' '));
    return `<button type="button" class="req-row" data-action="open" data-kind="orphan" data-id="${escapeHtml(id)}" data-search="${escapeHtml(search)}" aria-label="查看孤立引用 ${escapeHtml(id)}">
  <span class="req-row-main">
    <span class="req-row-top"><code class="req-row-id">${escapeHtml(id)}</code><span class="badge badge-err">${ALERT_SVG}${RELATION_LABELS.orphan}</span><span class="req-row-anchors">${refs.length} 处引用</span></span>
    <span class="req-row-title">未找到对应需求</span>
    <span class="req-row-summary">引用位置：${escapeHtml(where || '模型未提供明细')}${refs[0]?.symbol ? ` · 符号 ${escapeHtml(refs[0].symbol)}` : ''}</span>
  </span>
  <span class="req-row-arrow" aria-hidden="true">→</span>
</button>`;
  }).join('');
  const project = model.project ?? {};
  const title = `${project.name ?? '需求总览'} — SSY TraceWeave`;
  const coveredClamped = Math.max(0, Math.min(stats.covered, stats.requirements, 100000));
  const totalPositive = Math.max(0, Math.min(stats.requirements, 100000));
  const orphanGroup = orphanIds.length > 0
    ? `<section class="orphan-group" id="tw-orphans" aria-labelledby="tw-orphan-title">
  <div class="group-head"><h2 id="tw-orphan-title">孤立引用</h2><span class="count-pill">${orphanIds.length}</span></div>
  <p class="group-desc">代码中存在标注，但需求快照里找不到对应定义；不计入标注覆盖。</p>
  <div class="rows">${orphanRows}</div>
</section>` : '';
  const body = `<div class="shell">
${brandHeader(options, false)}
${demoStrip(model)}
<main class="page">
  <section class="overview-hero card" aria-labelledby="tw-overview-title">
    <div class="eyebrow">Traceability overview · 只读模型视图</div>
    <h1 id="tw-overview-title">${escapeHtml(project.name ?? '需求追溯总览')}</h1>
    ${project.description ? `<p class="overview-desc">${escapeHtml(project.description)}</p>` : ''}
    <div class="overview-meta">
      ${project.baseline ? `<span class="badge badge-neutral">基线 ${escapeHtml(project.baseline)}</span>` : ''}
      ${project.snapshotDate ? `<span class="badge badge-neutral">快照 ${escapeHtml(project.snapshotDate)}</span>` : ''}
      ${model.tool?.name ? `<span class="badge badge-neutral">${escapeHtml(model.tool.name)}${model.tool.version ? ` ${escapeHtml(model.tool.version)}` : ''}</span>` : ''}
      ${model.generatedAt ? `<span class="badge badge-neutral">生成 ${escapeHtml(model.generatedAt)}</span>` : ''}
    </div>
  </section>
  <section class="stats-grid" aria-label="模型统计">
    <div class="stat-card stat-ok">
      <div class="stat-label"><span class="stat-dot"></span>已锚定需求</div>
      <div class="stat-number">${escapeHtml(stats.covered)}<span class="slash">/ ${escapeHtml(stats.requirements)}</span></div>
      <progress class="progress" max="${totalPositive || 1}" value="${coveredClamped}" aria-label="已锚定需求占比"></progress>
      <div class="stat-note">标注覆盖率 ${escapeHtml(stats.coveragePct)}% · 按需求条数计，≠ 验证通过率</div>
    </div>
    <div class="stat-card stat-warn">
      <div class="stat-label"><span class="stat-dot"></span>标注缺口</div>
      <div class="stat-number">${escapeHtml(stats.gaps)}</div>
      <div class="stat-note">有需求，但没有有效的代码锚点</div>
      <button type="button" class="stat-link" data-action="filter" data-filter="gap">只看缺口 →</button>
    </div>
    <div class="stat-card stat-err">
      <div class="stat-label"><span class="stat-dot"></span>孤立引用</div>
      <div class="stat-number">${escapeHtml(stats.orphanReferences)}</div>
      <div class="stat-note">有代码标注，但找不到对应需求</div>
      ${orphanIds.length > 0 ? '<button type="button" class="stat-link" data-action="filter" data-filter="orphan">只看孤立引用 →</button>' : '<div class="stat-note">当前模型无孤立引用</div>'}
    </div>
  </section>
  <section class="toolbar card" aria-label="搜索与筛选">
    <label class="search-wrap">${SEARCH_SVG}<input class="input" id="tw-search" type="search" placeholder="搜索编号、标题或正文，例如 高度 / CRC / SSY-LLR-008" aria-label="搜索需求编号、标题或正文" autocomplete="off" spellcheck="false"></label>
    <div class="filters" role="group" aria-label="按覆盖状态筛选">
      <button type="button" class="filter-btn is-active" data-action="filter" data-filter="all" aria-pressed="true">全部 <span class="n">${views.length + orphanIds.length}</span></button>
      <button type="button" class="filter-btn" data-action="filter" data-filter="linked" aria-pressed="false">已锚定 <span class="n">${linkedViews.length}</span></button>
      <button type="button" class="filter-btn" data-action="filter" data-filter="gap" aria-pressed="false">缺口 <span class="n">${gapViews.length}</span></button>
      ${orphanIds.length > 0 ? `<button type="button" class="filter-btn" data-action="filter" data-filter="orphan" aria-pressed="false">孤立引用 <span class="n">${orphanIds.length}</span></button>` : ''}
    </div>
  </section>
  <div class="req-list" id="tw-requirements">
    <div class="group-head"><h2>需求清单</h2><span class="count-pill">${views.length}</span><span class="section-sub">点击任意一条打开需求卡片</span></div>
    <div class="rows">${reqRows || '<div class="empty-state"><p>模型中没有需求记录。</p></div>'}</div>
  </div>
  ${orphanGroup}
  <div class="empty-state search-empty" id="tw-empty" hidden><strong>没有匹配的需求</strong><p>请换一个关键词，或切换上方的状态筛选。</p></div>
  ${footer(model, options)}
</main>
</div>`;
  return htmlDocument(title, themeClass, nonce, body);
}

export function renderLoadingHtml(options: RenderOptions = {}): string {
  const nonce = makeNonce(options);
  const themeClass = themeClassOf(options);
  const body = `<div class="shell">${brandHeader(options, false)}<main class="page"><section class="error-card"><div class="eyebrow">TraceWeave</div><h1>正在加载模型…</h1><p class="error-message">正在读取离线引擎产出的 trace-model.json，请稍候。</p></section></main></div>`;
  return htmlDocument('正在加载模型 — SSY TraceWeave', themeClass, nonce, body, false);
}

/** Readable model-error view for the beside panel; plain text stays escaped. */
export function renderErrorHtml(error: ModelError, options: RenderOptions = {}): string {
  const nonce = makeNonce(options);
  const themeClass = themeClassOf(options);
  const attempted = error.path ? `<div class="error-detail"><span>位置</span><code>${escapeHtml(error.path)}</code></div>` : '';
  const detail = error.detail ? `<div class="error-detail"><span>诊断</span><code>${escapeHtml(error.detail)}</code></div>` : '';
  const body = `<div class="shell">
${brandHeader(options, false)}
<main class="page">
  <section class="error-card" role="alert" aria-labelledby="tw-error-title">
    <div class="error-mark" aria-hidden="true">!</div>
    <div class="eyebrow">Model unavailable · 只读模型不可用</div>
    <h1 id="tw-error-title">模型暂时不可用</h1>
    <p class="error-message">${escapeHtml(error.message)}</p>
    <div class="error-detail"><span>错误类型</span><code>${escapeHtml(error.code)}</code></div>
    ${attempted}${detail}
    <div class="error-actions">
      <button type="button" class="btn" data-action="reload">重新加载模型</button>
      <button type="button" class="btn btn-secondary" data-action="openSettings">打开模型路径设置</button>
    </div>
    <div class="fix-box">
      <strong>如何提供模型？</strong><br>
      扩展只读离线引擎最终产出的 trace-model.json，不自行解析源码、不连接 DOORS。在设置 <code>traceweave.modelPath</code> 中填写绝对路径，或打开包含模型的工作区，让扩展自动发现 <code>.traceweave/trace-model.json</code>。
      <pre>{
  "traceweave.modelPath": "/你的工作区/.traceweave/trace-model.json"
}</pre>
    </div>
  </section>
</main>
</div>`;
  return htmlDocument('模型不可用 — SSY TraceWeave', themeClass, nonce, body);
}

/** Pick the right document for a panel view. Used by the panel manager. */
export function renderPanelHtml(view: PanelView, model: TraceModel, options: RenderOptions = {}): string {
  return view.kind === 'overview' ? renderOverviewHtml(model, options) : renderCardHtml(model, view.id, options);
}

export { buildLinkTooltip, collectKnownIds };
