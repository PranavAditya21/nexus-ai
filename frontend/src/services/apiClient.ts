import type {
  AuthResponse,
  ChatMessage,
  ChatResponse,
  Conversation,
  DocumentItem,
  DocumentStatus,
  EvaluationRunItem,
  OverviewAnalytics,
  RetrievalAnalytics,
  User,
  Workspace,
} from "../types/api";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "/api/v1";

const ACCESS_KEY = "nexus_access_token";
const REFRESH_KEY = "nexus_refresh_token";

export function getStoredTokens() {
  return {
    accessToken: localStorage.getItem(ACCESS_KEY),
    refreshToken: localStorage.getItem(REFRESH_KEY),
  };
}

export function setStoredTokens(accessToken: string, refreshToken: string) {
  localStorage.setItem(ACCESS_KEY, accessToken);
  localStorage.setItem(REFRESH_KEY, refreshToken);
}

export function clearStoredTokens() {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function refreshAccessToken(): Promise<string | null> {
  const { refreshToken } = getStoredTokens();
  if (!refreshToken) return null;

  const res = await fetch(`${API_BASE}/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken }),
  });
  if (!res.ok) {
    clearStoredTokens();
    return null;
  }
  const data = (await res.json()) as { access_token: string; refresh_token: string };
  setStoredTokens(data.access_token, data.refresh_token);
  return data.access_token;
}

async function request<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const { accessToken } = getStoredTokens();
  const headers = new Headers(init.headers);
  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }
  if (!(init.body instanceof FormData) && !headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (res.status === 401 && retry) {
    const newAccess = await refreshAccessToken();
    if (newAccess) {
      return request<T>(path, init, false);
    }
  }

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const errBody = await res.json();
      if (errBody?.detail) detail = String(errBody.detail);
    } catch {
      // keep default message
    }
    throw new ApiError(detail, res.status);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  register: (email: string, password: string, full_name: string) =>
    request<AuthResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password, full_name }),
    }),

  login: (email: string, password: string) =>
    request<AuthResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  demoLogin: () =>
    request<AuthResponse>("/auth/demo", {
      method: "POST",
    }),

  me: () => request<User>("/auth/me"),

  checkBackendHealth: async (timeoutMs = 65000): Promise<boolean> => {
    const healthUrl = API_BASE.replace(/\/api\/v1\/?$/, "") + "/health";
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), timeoutMs);
    try {
      const res = await fetch(healthUrl, { signal: controller.signal });
      return res.ok;
    } catch {
      return false;
    } finally {
      window.clearTimeout(timer);
    }
  },

  listWorkspaces: () => request<{ items: Workspace[]; total: number }>("/workspaces"),
  createWorkspace: (name: string, description: string) =>
    request<Workspace>("/workspaces", {
      method: "POST",
      body: JSON.stringify({ name, description }),
    }),
  updateWorkspace: (id: string, name: string, description?: string) =>
    request<Workspace>(`/workspaces/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ name, description }),
    }),
  deleteWorkspace: (id: string) =>
    request<void>(`/workspaces/${id}`, { method: "DELETE" }),

  listDocuments: (workspaceId: string) =>
    request<{ items: DocumentItem[]; total: number }>(`/workspaces/${workspaceId}/documents`),
  uploadDocuments: (workspaceId: string, files: File[]) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    return request<DocumentItem[]>(`/workspaces/${workspaceId}/documents`, {
      method: "POST",
      body: form,
    });
  },
  importDocuments: (workspaceId: string, files: File[]) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    return request<DocumentItem[]>(`/workspaces/${workspaceId}/documents/import`, {
      method: "POST",
      body: form,
    });
  },
  getDocumentStatus: (documentId: string) =>
    request<DocumentStatus>(`/documents/${documentId}/status`),
  reprocessDocument: (documentId: string) =>
    request<DocumentItem>(`/documents/${documentId}/reprocess`, { method: "POST" }),
  deleteDocument: (documentId: string) =>
    request<void>(`/documents/${documentId}`, { method: "DELETE" }),
  fetchDocumentBytes: async (documentId: string): Promise<ArrayBuffer> => {
    const { accessToken } = getStoredTokens();
    const res = await fetch(`${API_BASE}/documents/${documentId}/file`, {
      headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
    });
    if (!res.ok) throw new ApiError("Unable to load PDF document", res.status);
    return res.arrayBuffer();
  },

  listConversations: (workspaceId?: string) =>
    request<{ items: Conversation[]; total: number }>(
      workspaceId ? `/conversations?workspace_id=${encodeURIComponent(workspaceId)}` : "/conversations"
    ),
  getConversationMessages: (conversationId: string) =>
    request<ChatMessage[]>(`/conversations/${conversationId}/messages`),
  deleteConversation: (conversationId: string) =>
    request<void>(`/conversations/${conversationId}`, { method: "DELETE" }),
  submitFeedback: (messageId: string, rating: 1 | -1) =>
    request(`/messages/${messageId}/feedback`, {
      method: "POST",
      body: JSON.stringify({ rating }),
    }),
  getSuggestions: (workspaceId: string) =>
    request<{ workspace_id: string; questions: string[] }>(`/workspaces/${workspaceId}/suggestions`),

  streamChat: async (
    payload: {
      workspace_id: string;
      question: string;
      conversation_id?: string | null;
      document_ids?: string[] | null;
      research_mode: "standard" | "comparison" | "deep";
      top_k: number;
      rerank_top_k: number;
    },
    handlers: {
      onStatus?: (stage: string, info: Record<string, unknown>) => void;
      onToken?: (token: string) => void;
      onDone?: (response: ChatResponse) => void;
    },
    signal?: AbortSignal
  ): Promise<void> => {
    let { accessToken } = getStoredTokens();
    const doFetch = (token: string | null) =>
      fetch(`${API_BASE}/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ ...payload, stream: true }),
        signal,
      });

    let res = await doFetch(accessToken);
    if (res.status === 401) {
      accessToken = await refreshAccessToken();
      if (accessToken) res = await doFetch(accessToken);
    }

    if (!res.ok || !res.body) {
      let detail = `Chat request failed (${res.status})`;
      try {
        const body = await res.json();
        if (body?.detail) detail = String(body.detail);
      } catch {
        // ignore
      }
      throw new ApiError(detail, res.status);
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() || "";

      for (const block of blocks) {
        if (!block.trim()) continue;
        let eventName = "message";
        let dataLine = "{}";
        for (const line of block.split("\n")) {
          if (line.startsWith("event: ")) eventName = line.slice(7).trim();
          else if (line.startsWith("data: ")) dataLine = line.slice(6).trim();
        }
        const parsed = JSON.parse(dataLine);
        if (eventName === "status") handlers.onStatus?.(parsed.stage, parsed);
        else if (eventName === "token") handlers.onToken?.(parsed.token || "");
        else if (eventName === "done") handlers.onDone?.(parsed as ChatResponse);
        else if (eventName === "error") throw new ApiError(String(parsed.detail || "Streaming error"), 500);
      }
    }
  },

  getOverviewAnalytics: () => request<OverviewAnalytics>("/analytics/overview"),
  getRetrievalAnalytics: () => request<RetrievalAnalytics>("/analytics/retrieval"),
  getEvaluationRuns: () => request<{ runs: EvaluationRunItem[] }>("/analytics/evaluation"),
  runEvaluationBenchmark: (workspaceId?: string) =>
    request<{ runs: EvaluationRunItem[] }>("/analytics/evaluate", {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId || null }),
    }),
};
