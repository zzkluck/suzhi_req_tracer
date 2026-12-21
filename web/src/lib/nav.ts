import type { IconName } from '../components/Icon';
import type { ViewId } from '../state/workspace';

export interface NavItem {
  id: ViewId;
  zh: string;
  en: string;
  icon: IconName;
  hint: string;
}

/** Primary navigation — four plain, task-oriented destinations. 证据图谱 is a secondary
 *  view opened from inside 追溯工作台 / 覆盖与缺口, not a fifth top-level concept. */
export const NAV_ITEMS: NavItem[] = [
  { id: 'overview', zh: '总览', en: '', icon: 'overview', hint: '项目基线、记分卡与待关注事项' },
  { id: 'studio', zh: '追溯工作台', en: '', icon: 'studio', hint: '逐条查看 LLR、代码证据与 @satisfies 双向跳转' },
  { id: 'radar', zh: '覆盖与缺口', en: '', icon: 'radar', hint: '缺口、孤立引用与引擎提示的清单及处置' },
  { id: 'evidence', zh: '证据报告', en: '', icon: 'evidence', hint: '来源指纹、可解释规则、导出与打印' },
];

const SECONDARY: Record<string, NavItem> = {
  graph: { id: 'graph', zh: '证据图谱', en: 'Evidence Graph', icon: 'graph', hint: '从工作台打开的辅助视图：需求与代码符号的连线总览' },
};

export const navById = (id: ViewId): NavItem =>
  NAV_ITEMS.find((n) => n.id === id) ?? SECONDARY[id] ?? NAV_ITEMS[0];
