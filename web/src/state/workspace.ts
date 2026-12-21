import { createContext, useContext } from 'react';
import type { ModelIndex, TraceModel } from '../lib/model';
import type { Disposition } from '../lib/triage';
import type { TriageMap } from '../lib/export';

export type ViewId = 'overview' | 'studio' | 'graph' | 'radar' | 'evidence';

export type StudioFocus =
  | { kind: 'requirement'; reqId: string; locationUid?: string | null }
  | { kind: 'orphan'; uid: string };

export type RadarFocus = { kind: 'gap' | 'orphan' | 'issue'; id: string };

export type GraphFocus = { kind: 'requirement' | 'location'; id: string };

export type ToastTone = 'info' | 'success' | 'warn' | 'error';

export interface ToastInput {
  message: string;
  detail?: string;
  tone?: ToastTone;
}

export interface WorkspaceContextValue {
  model: TraceModel;
  index: ModelIndex;
  view: ViewId;
  setView: (view: ViewId) => void;
  studioFocus: StudioFocus;
  setStudioFocus: (focus: StudioFocus) => void;
  radarFocus: RadarFocus | null;
  setRadarFocus: (focus: RadarFocus | null) => void;
  graphFocus: GraphFocus | null;
  setGraphFocus: (focus: GraphFocus | null) => void;
  openStudio: (reqId?: string, opts?: { locationUid?: string | null; orphanUid?: string }) => void;
  openRadar: (kind?: RadarFocus['kind'], id?: string) => void;
  openGraph: (focus?: GraphFocus | null) => void;
  triage: TriageMap;
  setDisposition: (id: string, disposition: Disposition) => void;
  resetTriage: () => void;
  notify: (input: ToastInput | string, tone?: ToastTone) => void;
  exportCsv: () => void;
  exportAuditJson: () => void;
  printReport: () => void;
  origin: 'remote' | 'embedded' | null;
}

export const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

export function useWorkspace(): WorkspaceContextValue {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) throw new Error('useWorkspace must be used inside <WorkspaceContext.Provider>');
  return ctx;
}
