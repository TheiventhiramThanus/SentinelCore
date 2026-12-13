import { api, call } from "./client";
import type { EventLog } from "../demo-data";
import type { Tone } from "@/components/sc/ui-bits";

export interface SystemOverview {
  localServiceOnline: boolean;
  internetOnline: boolean;
  lastSyncAt: string | null;
  performance: {
    cpuPct: number;
    cpuSub: string;
    memoryPct: number;
    memorySub: string;
    storagePct: number;
    storageSub: string;
    networkPct: number;
    networkSub: string;
  };
  health: { name: string; state: string; tone: Tone }[];
  stats: {
    registeredMembers: number;
    enrolledMembers: number;
    knownToday: number;
    unknownToday: number;
    alertsToday: number;
    pendingQueueCount: number;
    recentEvents: EventLog[];
  };
  camera: {
    cameraName: string;
    connected: boolean;
    monitoring: boolean;
    armed: boolean;
    alarmMuted: boolean;
    alarmActive: boolean;
  };
}

export const systemService = {
  overview: () => call(() => api.get<SystemOverview>("/system/overview")),
};
