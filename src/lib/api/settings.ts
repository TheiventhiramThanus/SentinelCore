import { api, call } from "./client";
import type { SystemSettings } from "../demo-data";

export const settingsService = {
  get: () => call(() => api.get<SystemSettings>("/settings")),
  save: (body: SystemSettings) => call(() => api.put<SystemSettings>("/settings", body)),
  testIntegration: (name: "firebase" | "n8n" | "telegram") =>
    call(() =>
      api.post<{ ok: boolean; latencyMs: number; message: string }>(`/settings/test/${name}`),
    ),
};
