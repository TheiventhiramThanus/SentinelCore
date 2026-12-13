import { api, call } from "./client";
import type { Detection } from "../demo-data";

export interface RecognitionStatus {
  engine: string;
  model: string;
  online: boolean;
  hasDeepface?: boolean;
  avgLatencyMs: number;
  threshold: number;
}

export interface RecognitionBox {
  x: number;
  y: number;
  w: number;
  h: number;
  label: string;
  state: Detection;
  confidence?: number;
  memberId?: string | null;
  memberName?: string | null;
}

export interface RecognitionFrameResult {
  timestamp: string;
  state: Detection;
  memberId: string | null;
  memberName: string | null;
  confidence: number | null;
  alarmActive?: boolean;
  latencyMs?: number;
  loggedEventId?: string | null;
  boxes: RecognitionBox[];
}

export const recognitionService = {
  status: () => call(() => api.get<RecognitionStatus>("/recognition/status")),
  latest: () => call(() => api.get<RecognitionFrameResult>("/recognition/latest")),
  models: () => call(() => api.get<string[]>("/recognition/models")),
  analyzeFrame: (frameDataUrl: string) =>
    call(() => api.post<RecognitionFrameResult>("/recognition/analyze-frame", { frameDataUrl })),
};
