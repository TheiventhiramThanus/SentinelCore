import { api, call } from "./client";

export interface CameraStatus {
  cameraName: string;
  connected: boolean;
  monitoring: boolean;
  armed: boolean;
  alarmMuted: boolean;
  fps: number;
  resolution: string;
}

export const cameraService = {
  status: () => call(() => api.get<CameraStatus>("/camera/status")),
  arm: (armed: boolean) => call(() => api.post<{ armed: boolean }>("/camera/arm", { armed })),
  monitor: (active: boolean) =>
    call(() => api.post<{ monitoring: boolean }>("/camera/monitor", { active })),
  setAlarmMute: (muted: boolean) =>
    call(() => api.post<{ muted: boolean }>("/camera/alarm/mute", { muted })),
  silenceAlarm: () => call(() => api.post<{ ok: boolean }>("/camera/alarm/silence")),
  streamUrl: () => `${String(api.defaults.baseURL)}/camera/stream`,
  snapshotUrl: () => `${String(api.defaults.baseURL)}/camera/snapshot`,
};
