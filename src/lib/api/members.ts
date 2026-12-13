import { api, call } from "./client";
import type { Member } from "../demo-data";

export interface CreateMemberPayload {
  name: string;
  relationship: string;
  notes?: string | undefined;
  sampleDataUrls: string[];
}

export const membersService = {
  list: () => call(() => api.get<Member[]>("/members")),
  getById: (id: string) => call(() => api.get<Member>(`/members/${id}`)),
  create: (form: FormData) => call(() => api.post<Member>("/members", form)),
  createWithSamples: (payload: CreateMemberPayload) =>
    call(() => api.post<Member>("/members", payload)),
  update: (id: string, body: Partial<Member>) =>
    call(() => api.patch<Member>(`/members/${id}`, body)),
  remove: (id: string) => call(() => api.delete<{ ok: boolean }>(`/members/${id}`)),
  addSamples: (id: string, form: FormData) =>
    call(() => api.post<{ samples: number }>(`/members/${id}/samples`, form)),
};
