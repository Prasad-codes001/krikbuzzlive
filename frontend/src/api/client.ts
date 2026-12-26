import axios, { AxiosError } from "axios";
import { API_BASE_URL } from "../config/env";
import {
  AdminUser,
  BallEvent,
  ChatMessage,
  HealthStatus,
  InningsSummary,
  LeaderboardEntry,
  MatchSummary,
  PredictionBucket,
  PredictionRecord,
  SimulatorAction,
  AuthUser,
} from "../types/krikbuzz";
import {
  normalizeBallsResponse,
  normalizeChatMessage,
  normalizeLeaderboard,
  normalizeMatchesList,
  normalizePredictionRecord,
  normalizeUserRole,
} from "./normalizers";

export const TOKEN_STORAGE_KEY = "krikbuzz_token";
export const USER_STORAGE_KEY = "krikbuzz_user";

export interface ApiErrorInfo {
  status: number;
  message: string;
  retryAfterSeconds?: number;
  raw?: unknown;
}

export class ApiError extends Error {
  status: number;
  retryAfterSeconds?: number;
  raw?: unknown;

  constructor(info: ApiErrorInfo) {
    super(info.message);
    this.name = "ApiError";
    this.status = info.status;
    this.retryAfterSeconds = info.retryAfterSeconds;
    this.raw = info.raw;
  }
}

export const http = axios.create({
  baseURL: API_BASE_URL || undefined,
  timeout: 15000,
  headers: {
    "Content-Type": "application/json",
  },
});

http.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_STORAGE_KEY);
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

function isHtmlResponse(text: string): boolean {
  const sample = text.trim().toLowerCase();
  return (
    sample.startsWith("<!doctype") ||
    sample.startsWith("<html") ||
    sample.includes("<head") ||
    sample.includes("<body") ||
    sample.includes("</html") ||
    sample.includes("<pre>")
  );
}

function stripTagsAndStacks(text: string): string {
  const withoutTags = text.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
  const firstLine = withoutTags.split(/\n\s*at\s+/)[0].trim();
  return firstLine.length > 220 ? `${firstLine.slice(0, 217)}…` : firstLine;
}

function extractErrorMessage(data: unknown, fallback: string, status?: number): string {
  if (typeof data === "string" && data.trim()) {
    if (isHtmlResponse(data)) {
      const preMatch = data.match(/<pre[^>]*>([\s\S]*?)<\/pre>/i);
      const detail = preMatch ? stripTagsAndStacks(preMatch[1]) : "";
      if (status === 404) {
        return detail
          ? `Endpoint unavailable (${detail}). Point REACT_APP_API_BASE_URL to the Krikbuzz Live backend.`
          : "API endpoint not found (HTTP 404). Point REACT_APP_API_BASE_URL to the Krikbuzz Live backend.";
      }
      return `Server returned an HTML error page (HTTP ${status ?? "error"})${detail ? ` — ${detail}` : ""}.`;
    }
    const clean = stripTagsAndStacks(data);
    if (clean) return clean;
  }
  if (data && typeof data === "object") {
    const rec = data as Record<string, unknown>;
    if (typeof rec.error === "string" && rec.error.trim()) return stripTagsAndStacks(rec.error);
    if (rec.error && typeof rec.error === "object" && typeof (rec.error as Record<string, unknown>).message === "string") {
      return stripTagsAndStacks(String((rec.error as Record<string, unknown>).message));
    }
    if (typeof rec.message === "string" && rec.message.trim()) return stripTagsAndStacks(rec.message);
    if (typeof rec.detail === "string" && rec.detail.trim()) return stripTagsAndStacks(rec.detail);
    if (Array.isArray(rec.detail) && rec.detail.length > 0) {
      const first = rec.detail[0] as Record<string, unknown>;
      if (typeof first?.msg === "string") return stripTagsAndStacks(first.msg);
    }
    if (typeof rec.reason === "string" && rec.reason.trim()) return stripTagsAndStacks(rec.reason);
  }
  return fallback;
}

function assertJsonPayload(data: unknown, contentType: unknown, endpoint: string): void {
  const ct = String(contentType || "").toLowerCase();
  if (ct.includes("text/html") || (typeof data === "string" && isHtmlResponse(data))) {
    throw new ApiError({
      status: 502,
      message: `Expected JSON from ${endpoint}, but received HTML. Check REACT_APP_API_BASE_URL or backend routing.`,
    });
  }
  if (typeof data === "string" && data.trim() !== "") {
    try {
      JSON.parse(data);
    } catch {
      throw new ApiError({
        status: 502,
        message: `Received invalid JSON from ${endpoint}. Verify the backend matches the Krikbuzz Live contract.`,
      });
    }
  }
}

function toApiError(err: unknown): ApiError {
  if (err instanceof ApiError) return err;
  if (axios.isAxiosError(err)) {
    const axErr = err as AxiosError;
    const status = axErr.response?.status ?? 0;
    const isTimeout = axErr.code === "ECONNABORTED" || axErr.code === "ETIMEDOUT" || /timeout/i.test(axErr.message || "");
    const retryHeader = axErr.response?.headers?.["retry-after"];
    const parsedRetry = retryHeader ? Number(retryHeader) : undefined;
    const bodyRetry =
      axErr.response?.data && typeof axErr.response.data === "object"
        ? Number(
            (axErr.response.data as Record<string, unknown>).retryAfter ??
            (axErr.response.data as Record<string, unknown>).retry_after
          )
        : undefined;
    const retryAfterSeconds = Number.isFinite(parsedRetry)
      ? parsedRetry
      : Number.isFinite(bodyRetry)
        ? bodyRetry
        : undefined;

    const fallback = isTimeout
      ? "Request timed out. Verify the Krikbuzz Live backend is running and reachable."
      : status === 0
        ? "Cannot reach Krikbuzz Live backend. Check your network, CORS config, or REACT_APP_API_BASE_URL."
        : status === 404
          ? "Requested API endpoint was not found (HTTP 404). Verify backend URL and API contract."
          : status >= 500
            ? `Backend server error (HTTP ${status}). Try again shortly.`
            : axErr.message || `Request failed (HTTP ${status})`;

    return new ApiError({
      status,
      message: isTimeout ? fallback : extractErrorMessage(axErr.response?.data, fallback, status),
      retryAfterSeconds,
      raw: axErr.response?.data,
    });
  }
  return new ApiError({
    status: 0,
    message: err instanceof Error ? stripTagsAndStacks(err.message) : "Unexpected request error",
  });
}

// ---------- Health ----------
export async function fetchHealth(): Promise<HealthStatus> {
  try {
    const res = await http.get("/api/health");
    assertJsonPayload(res.data, res.headers?.["content-type"], "/api/health");
    if (!res.data || typeof res.data !== "object") {
      return { ok: false, status: "offline", error: "Unexpected response format from /api/health." };
    }
    const data = res.data as Record<string, unknown>;
    return {
      ok: true,
      status: String(data.status || "ok"),
      timestamp: typeof data.timestamp === "string" ? data.timestamp : undefined,
    };
  } catch (err) {
    const apiErr = toApiError(err);
    return { ok: false, status: "offline", error: apiErr.message };
  }
}

// ---------- Auth ----------
export interface AuthApiResponse {
  token?: string;
  user?: AuthUser;
  message?: string;
}

function extractAuthPayload(data: unknown): AuthApiResponse {
  if (!data || typeof data !== "object") return {};
  const rec = data as Record<string, unknown>;
  const token =
    typeof rec.token === "string"
      ? rec.token
      : typeof rec.access_token === "string"
        ? rec.access_token
        : typeof rec.accessToken === "string"
          ? rec.accessToken
          : typeof rec.jwt === "string"
            ? rec.jwt
            : undefined;

  const rawUser = rec.user && typeof rec.user === "object" ? (rec.user as Record<string, unknown>) : undefined;
  const user: AuthUser | undefined = rawUser
    ? {
        id: String(rawUser.id ?? rawUser.userId ?? rawUser.email ?? ""),
        name: String(rawUser.name ?? rawUser.username ?? rawUser.email ?? "Fan"),
        email: String(rawUser.email ?? ""),
        role: normalizeUserRole(rawUser.role),
        raw: rawUser,
      }
    : undefined;

  return {
    token,
    user,
    message: typeof rec.message === "string" ? rec.message : undefined,
  };
}

export async function signupUser(payload: {
  name: string;
  email: string;
  password: string;
}): Promise<AuthApiResponse> {
  try {
    const res = await http.post("/api/auth/signup", payload);
    assertJsonPayload(res.data, res.headers?.["content-type"], "/api/auth/signup");
    return extractAuthPayload(res.data);
  } catch (err) {
    throw toApiError(err);
  }
}

export async function loginUser(payload: {
  email: string;
  password: string;
}): Promise<AuthApiResponse> {
  try {
    const res = await http.post("/api/auth/login", payload);
    assertJsonPayload(res.data, res.headers?.["content-type"], "/api/auth/login");
    return extractAuthPayload(res.data);
  } catch (err) {
    throw toApiError(err);
  }
}

// ---------- Matches & Ball Replay ----------
export async function fetchMatches(): Promise<MatchSummary[]> {
  try {
    const res = await http.get("/api/matches");
    assertJsonPayload(res.data, res.headers?.["content-type"], "/api/matches");
    return normalizeMatchesList(res.data);
  } catch (err) {
    throw toApiError(err);
  }
}

export async function fetchMatchBalls(
  matchId: string,
  since = 0
): Promise<{ balls: BallEvent[]; match?: MatchSummary | null; innings?: InningsSummary[] }> {
  const endpoint = `/api/matches/${encodeURIComponent(matchId)}/balls`;
  try {
    const res = await http.get(endpoint, {
      params: { since: Math.max(0, since) },
    });
    assertJsonPayload(res.data, res.headers?.["content-type"], endpoint);
    return normalizeBallsResponse(res.data, matchId);
  } catch (err) {
    throw toApiError(err);
  }
}

// ---------- Predictions ----------
export async function submitPrediction(
  matchId: string,
  payload: { over: number; bucket: PredictionBucket }
): Promise<PredictionRecord> {
  const endpoint = `/api/matches/${encodeURIComponent(matchId)}/predictions`;
  try {
    const res = await http.post(endpoint, payload);
    assertJsonPayload(res.data, res.headers?.["content-type"], endpoint);
    return normalizePredictionRecord(res.data, payload.over, payload.bucket);
  } catch (err) {
    throw toApiError(err);
  }
}

// ---------- Leaderboard ----------
export async function fetchLeaderboard(
  matchId: string,
  currentUser?: AuthUser | null
): Promise<LeaderboardEntry[]> {
  const endpoint = `/api/matches/${encodeURIComponent(matchId)}/leaderboard`;
  try {
    const res = await http.get(endpoint);
    assertJsonPayload(res.data, res.headers?.["content-type"], endpoint);
    return normalizeLeaderboard(res.data, currentUser);
  } catch (err) {
    throw toApiError(err);
  }
}

// ---------- Fan Chat ----------
export async function fetchMatchChat(
  matchId: string,
  currentUser?: AuthUser | null,
  limit: number = 100
): Promise<ChatMessage[]> {
  const endpoint = `/api/matches/${encodeURIComponent(matchId)}/chat`;
  try {
    const res = await http.get(endpoint, { params: { limit } });
    assertJsonPayload(res.data, res.headers?.["content-type"], endpoint);
    const data = res.data as Record<string, unknown> | unknown[] | undefined;
    const rawList = Array.isArray(data)
      ? data
      : Array.isArray((data as Record<string, unknown> | undefined)?.messages)
        ? ((data as Record<string, unknown>).messages as unknown[])
        : Array.isArray((data as Record<string, unknown> | undefined)?.chat)
          ? ((data as Record<string, unknown>).chat as unknown[])
          : [];
    return rawList
      .map((item) => normalizeChatMessage(item, currentUser))
      .filter((m): m is ChatMessage => Boolean(m));
  } catch (err) {
    throw toApiError(err);
  }
}

export async function postChatMessage(
  matchId: string,
  message: string,
  currentUser?: AuthUser | null
): Promise<{ message: ChatMessage | null; raw: unknown }> {
  const endpoint = `/api/matches/${encodeURIComponent(matchId)}/chat`;
  try {
    const res = await http.post(endpoint, { message });
    assertJsonPayload(res.data, res.headers?.["content-type"], endpoint);
    const data = res.data as Record<string, unknown> | undefined;
    const candidate = data?.chat ?? data?.message ?? data?.data ?? data;
    const normalized =
      typeof candidate === "object"
        ? normalizeChatMessage(candidate, currentUser)
        : null;
    return { message: normalized, raw: res.data };
  } catch (err) {
    throw toApiError(err);
  }
}

// ---------- Ask Match AI ----------
export interface AskResponse {
  answer: string;
  refused: boolean;
  sources: string[];
  raw: unknown;
  mode?: string;
  answerSource?: string;
  isLLM?: boolean;
  notice?: string;
  provider?: string;
  fallbackReason?: string;
}

export async function askMatchAI(matchId: string, question: string): Promise<AskResponse> {
  const endpoint = `/api/matches/${encodeURIComponent(matchId)}/ask`;
  try {
    const res = await http.post(endpoint, { question });
    assertJsonPayload(res.data, res.headers?.["content-type"], endpoint);
    const data = (res.data ?? {}) as Record<string, unknown>;
    const answer =
      typeof data.answer === "string"
        ? data.answer
        : typeof data.response === "string"
          ? data.response
          : typeof data.reply === "string"
            ? data.reply
            : typeof data.message === "string"
              ? data.message
              : typeof res.data === "string"
                ? res.data
                : "No answer returned by server.";

    const refused = Boolean(data.refused ?? data.unsupported ?? data.outOfScope ?? data.out_of_scope);
    const sourcesRaw = Array.isArray(data.sources)
      ? data.sources
      : Array.isArray(data.citations)
        ? data.citations
        : [];
    const sources = sourcesRaw.map((s) => (typeof s === "string" ? s : JSON.stringify(s)));

    return {
      answer,
      refused,
      sources,
      raw: res.data,
      mode: typeof data.mode === "string" ? data.mode : undefined,
      answerSource: typeof data.answerSource === "string" ? data.answerSource : undefined,
      isLLM: typeof data.isLLM === "boolean" ? data.isLLM : undefined,
      notice: typeof data.notice === "string" ? data.notice : undefined,
      provider: typeof data.provider === "string" ? data.provider : undefined,
      fallbackReason: typeof data.fallbackReason === "string" ? data.fallbackReason : undefined,
    };
  } catch (err) {
    throw toApiError(err);
  }
}

export interface PushPublicKeyResponse {
  enabled: boolean;
  publicKey: string | null;
}

export interface BrowserPushSubscription {
  matchId: string;
  endpoint: string;
  keys: { p256dh: string; auth: string };
}

export async function fetchPushPublicKey(): Promise<PushPublicKeyResponse> {
  try {
    const res = await http.get("/api/push/public-key");
    assertJsonPayload(res.data, res.headers?.["content-type"], "/api/push/public-key");
    return {
      enabled: Boolean(res.data?.enabled && res.data?.publicKey),
      publicKey: typeof res.data?.publicKey === "string" ? res.data.publicKey : null,
    };
  } catch (err) {
    throw toApiError(err);
  }
}

export async function fetchBrowserPushSubscription(matchId: string): Promise<boolean> {
  try {
    const res = await http.get("/api/push/subscribe", { params: { matchId } });
    assertJsonPayload(res.data, res.headers?.["content-type"], "/api/push/subscribe");
    return Boolean(res.data?.subscribed);
  } catch (err) {
    throw toApiError(err);
  }
}

export async function saveBrowserPushSubscription(subscription: BrowserPushSubscription): Promise<void> {
  try {
    await http.post("/api/push/subscribe", subscription);
  } catch (err) {
    throw toApiError(err);
  }
}

export async function deleteBrowserPushSubscription(subscription: BrowserPushSubscription): Promise<void> {
  try {
    await http.delete("/api/push/subscribe", { data: subscription });
  } catch (err) {
    throw toApiError(err);
  }
}

export async function fetchCurrentUser(): Promise<AuthUser> {
  try {
    const res = await http.get("/api/auth/me");
    assertJsonPayload(res.data, res.headers?.["content-type"], "/api/auth/me");
    const rawUser =
      res.data && typeof res.data === "object" && (res.data as Record<string, unknown>).user
        ? ((res.data as Record<string, unknown>).user as Record<string, unknown>)
        : (res.data as Record<string, unknown>);
    return {
      id: String(rawUser?.id ?? ""),
      name: String(rawUser?.name ?? rawUser?.email ?? "Fan"),
      email: String(rawUser?.email ?? ""),
      role: normalizeUserRole(rawUser?.role),
      raw: rawUser,
    };
  } catch (err) {
    throw toApiError(err);
  }
}

// ---------- Admin Users ----------
function normalizeAdminUser(raw: unknown): AdminUser | null {
  if (!raw || typeof raw !== "object") return null;
  const rec = raw as Record<string, unknown>;
  const id = typeof rec.id === "string" ? rec.id : String(rec.id ?? "");
  if (!id) return null;
  return {
    id,
    name: String(rec.name ?? rec.email ?? "User"),
    email: String(rec.email ?? ""),
    role: normalizeUserRole(rec.role),
    createdAt: typeof rec.createdAt === "string" ? rec.createdAt : undefined,
  };
}

export async function fetchAdminUsers(search?: string): Promise<AdminUser[]> {
  const endpoint = "/api/admin/users";
  try {
    const res = await http.get(endpoint, {
      params: search && search.trim() ? { search: search.trim() } : undefined,
    });
    assertJsonPayload(res.data, res.headers?.["content-type"], endpoint);
    const rec = res.data as Record<string, unknown> | undefined;
    const list = Array.isArray(rec?.users) ? rec!.users : Array.isArray(res.data) ? res.data : [];
    return (list as unknown[]).map(normalizeAdminUser).filter((u): u is AdminUser => Boolean(u));
  } catch (err) {
    throw toApiError(err);
  }
}

export async function updateAdminUserRole(
  userId: string,
  role: "admin" | "fan"
): Promise<{ user: AdminUser | null; message: string; changed: boolean }> {
  const endpoint = `/api/admin/users/${encodeURIComponent(userId)}/role`;
  try {
    const res = await http.post(endpoint, { role });
    assertJsonPayload(res.data, res.headers?.["content-type"], endpoint);
    const rec = (res.data ?? {}) as Record<string, unknown>;
    return {
      user: normalizeAdminUser(rec.user),
      message: typeof rec.message === "string" ? rec.message : "Role updated.",
      changed: Boolean(rec.changed),
    };
  } catch (err) {
    throw toApiError(err);
  }
}

// ---------- Admin Simulator ----------
export async function triggerSimulator(
  matchId: string,
  action: SimulatorAction
): Promise<{ status: number; data: unknown; message: string }> {
  const endpoint = `/api/matches/${encodeURIComponent(matchId)}/simulate`;
  try {
    const res = await http.post(endpoint, { action });
    assertJsonPayload(res.data, res.headers?.["content-type"], endpoint);
    const data = res.data as Record<string, unknown> | undefined;
    const message =
      typeof data?.message === "string"
        ? data.message
        : typeof data?.status === "string"
          ? `Simulator status: ${data.status}`
          : `Action "${action}" accepted (${res.status}).`;
    return { status: res.status, data: res.data, message };
  } catch (err) {
    throw toApiError(err);
  }
}
