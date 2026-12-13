import { api, call } from "./client";
import type { EventLog } from "../demo-data";

export interface EventsQueryParams {
  search?: string;
  type?: string;
  date?: string;
  page?: number;
  pageSize?: number;
}

export const eventsService = {
  list: (params: EventsQueryParams = {}) =>
    call(() => api.get<{ items: EventLog[]; total: number }>("/events", { params })),
  getById: (id: string) => call(() => api.get<EventLog>(`/events/${id}`)),
  triggerTestEvent: (type: "known" | "unknown" | "uncertain" = "unknown") =>
    call(() =>
      api.post<{
        event: EventLog;
        sync: { firebaseSynced: number; telegramSynced: number; online: number };
      }>("/events/test-trigger", { type }),
    ),
  exportCsvUrl: (params: EventsQueryParams = {}) => {
    const query = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== "") {
        query.set(k, String(v));
      }
    }
    const qs = query.toString();
    return `${String(api.defaults.baseURL)}/events/export.csv${qs ? `?${qs}` : ""}`;
  },
};
