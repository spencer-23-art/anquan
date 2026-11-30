import type { CheckItem, RequiredPermit } from '#/api/fieldwork';
import { reactive } from 'vue';
import { defineStore } from 'pinia';

export interface Draft {
  title: string;
  sessionId: string;
  items: CheckItem[];
  permits: RequiredPermit[];
  sentItems: Record<number, string>;
  sentPermits: Record<number, string>;
}
interface AnalysisState {
  messages: Array<{ role: 'user' | 'assistant'; content: string }>;
  draft?: Draft;
  sessionId?: string;
  areaId?: number;
  providerId?: string;
  workPoint: string;
  processName: string;
  busy: boolean;
  sending: boolean;
}
export const useFieldAnalysis = defineStore('field-analysis', () => {
  const initial = (): AnalysisState => ({ messages: [], workPoint: '', processName: '', busy: false, sending: false });
  const modes = reactive({ safety: initial(), quality: initial() });
  function reset(mode: keyof typeof modes) { modes[mode] = initial(); }
  return { modes, reset, $reset: () => { reset('safety'); reset('quality'); } };
});
