import axios from "axios";

// Base URL of the local Flask service. Integration secrets (Firebase, n8n, Telegram) stay on that backend.
export const api = axios.create({
  baseURL: import.meta.env["VITE_SENTINEL_API_URL"] ?? "http://127.0.0.1:5000/api",
  timeout: 8000,
  withCredentials: true,
});

export class BackendUnavailableError extends Error {
  constructor() {
    super("Local SentinelCore service is not reachable");
  }
}

export class ApiRequestError extends Error {
  readonly status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function extractApiErrorMessage(data: unknown, fallback: string): string {
  if (typeof data === "object" && data !== null && "error" in data) {
    const errVal = data.error;
    if (typeof errVal === "string" && errVal.trim()) {
      return errVal;
    }
  }
  if (typeof data === "object" && data !== null && "message" in data) {
    const msgVal = data.message;
    if (typeof msgVal === "string" && msgVal.trim()) {
      return msgVal;
    }
  }
  return fallback;
}

export async function call<T>(fn: () => Promise<{ data: T }>): Promise<T> {
  try {
    const res = await fn();
    return res.data;
  } catch (err: unknown) {
    if (axios.isAxiosError(err) && err.response) {
      const msg = extractApiErrorMessage(
        err.response.data,
        `Request failed (${err.response.status})`,
      );
      throw new ApiRequestError(msg, err.response.status);
    }
    throw new BackendUnavailableError();
  }
}
