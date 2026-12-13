import { api, call } from "./client";

export interface AuthSession {
  authenticated: boolean;
  needsSetup?: boolean;
  username: string;
  role: "admin" | "viewer";
}

export const authService = {
  setup: (username: string, password: string) =>
    call(() =>
      api.post<{ token: string; user: AuthSession }>("/auth/setup", { username, password }),
    ),
  login: (username: string, password: string) =>
    call(() =>
      api.post<{ token: string; user: AuthSession }>("/auth/login", { username, password }),
    ),
  logout: () => call(() => api.post<{ ok: boolean }>("/auth/logout")),
  session: () => call(() => api.get<AuthSession>("/auth/session")),
  changePassword: (currentPassword: string, newPassword: string) =>
    call(() => api.post<{ ok: boolean }>("/auth/password", { currentPassword, newPassword })),
};
