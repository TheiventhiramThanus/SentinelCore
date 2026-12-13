import { api, call } from "./client";
import type { NotificationItem } from "../demo-data";

export const notificationsService = {
  list: () => call(() => api.get<NotificationItem[]>("/notifications")),
  retry: (id: string) => call(() => api.post<{ ok: boolean }>(`/notifications/${id}/retry`)),
  retryAllFailed: () => call(() => api.post<{ retried: number }>("/notifications/retry-failed")),
  syncOfflineQueue: () => call(() => api.post<{ synced: number }>("/notifications/sync-queue")),
};
