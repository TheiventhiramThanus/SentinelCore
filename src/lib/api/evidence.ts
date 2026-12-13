import { api, call } from "./client";
import type { Evidence } from "../demo-data";

export const evidenceService = {
  list: (date?: string) =>
    call(() => api.get<Evidence[]>("/evidence", { params: date ? { date } : undefined })),
  getById: (id: string) => call(() => api.get<Evidence>(`/evidence/${id}`)),
  imageUrl: (id: string) => `${String(api.defaults.baseURL)}/evidence/${id}/image`,
  downloadUrl: (id: string) => `${String(api.defaults.baseURL)}/evidence/${id}/download`,
  remove: (id: string) => call(() => api.delete<{ ok: boolean }>(`/evidence/${id}`)),
  purgeExpired: () => call(() => api.post<{ removed: number }>("/evidence/purge-expired")),
};
