import { api, call } from "./client";

export interface AnalyticsSummary {
  daily: { day: string; known: number; unknown: number }[];
  weekly: { week: string; detections: number }[];
  hourlyAlerts: { hour: string; alerts: number }[];
  delivery?: {
    firebase: { delivered: number; queued: number; failed: number };
    telegram: { delivered: number; queued: number; failed: number };
  };
  evaluation: {
    datasetLabel: string;
    model: string;
    recognitionAccuracyPct: number;
    falseAlarmRatePct: number;
    avgResponseTimeMs: number;
    truePositiveRatePct?: number;
    falseRejectRatePct?: number;
    evaluatedAt?: string;
  };
}

export const analyticsService = {
  summary: () => call(() => api.get<AnalyticsSummary>("/analytics/summary")),
  evaluation: () => call(() => api.get<AnalyticsSummary["evaluation"]>("/analytics/evaluation")),
};
