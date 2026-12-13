const BASE = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");
const TOKEN_KEY = "resolveai_token";

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

async function req<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init.headers as Record<string, string> | undefined),
  };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      msg = data.detail || data.message || msg;
    } catch {
      /* ignore */
    }
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  health: () => req("/api/health"),
  demoUsers: () => req("/api/auth/demo-users"),
  login: (email: string, password: string) =>
    req<{ token: string; user: any }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  me: () => req("/api/auth/me"),
  users: () => req("/api/users"),

  cases: (params?: { status?: string; category?: string; q?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.category) qs.set("category", params.category);
    if (params?.q) qs.set("q", params.q);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return req(`/api/cases${suffix}`);
  },
  createCase: (payload: { title?: string; message: string; priority?: string }) =>
    req("/api/cases", { method: "POST", body: JSON.stringify(payload) }),
  caseDetail: (id: number) => req(`/api/cases/${id}`),
  postMessage: (id: number, content: string) =>
    req(`/api/cases/${id}/messages`, { method: "POST", body: JSON.stringify({ content }) }),
  retryAgent: (id: number) => req(`/api/cases/${id}/retry`, { method: "POST" }),
  addParticipant: (id: number, email: string, role_in_case = "stakeholder") =>
    req(`/api/cases/${id}/participants`, {
      method: "POST",
      body: JSON.stringify({ email, role_in_case }),
    }),
  overrideClassification: (id: number, category: string, rationale: string) =>
    req(`/api/cases/${id}/classification`, {
      method: "POST",
      body: JSON.stringify({ category, rationale }),
    }),
  validateResolution: (id: number, solved: boolean, comment = "") =>
    req(`/api/cases/${id}/validate`, {
      method: "POST",
      body: JSON.stringify({ solved, comment }),
    }),
  submitFeedback: (
    id: number,
    payload: { target: string; rating: number; correction?: string; comment?: string; message_id?: number }
  ) => req(`/api/cases/${id}/feedback`, { method: "POST", body: JSON.stringify(payload) }),
  editPrd: (id: number, content: Record<string, any>, change_note: string) =>
    req(`/api/cases/${id}/prd`, { method: "POST", body: JSON.stringify({ content, change_note }) }),
  decideApproval: (caseId: number, approvalId: number, status: string, comment = "") =>
    req(`/api/cases/${caseId}/approvals/${approvalId}`, {
      method: "POST",
      body: JSON.stringify({ status, comment }),
    }),
  resolveConflict: (caseId: number, conflictId: number, resolution: string) =>
    req(`/api/cases/${caseId}/conflicts/${conflictId}/resolve`, {
      method: "POST",
      body: JSON.stringify({ resolution }),
    }),
  reviewPr: (caseId: number, prId: number, action: "merge" | "reject", comment = "") =>
    req(`/api/cases/${caseId}/prs/${prId}/review`, {
      method: "POST",
      body: JSON.stringify({ action, comment }),
    }),

  tickets: () => req("/api/tickets"),
  updateTicket: (id: number, payload: { status?: string; blocker_note?: string; assignee_id?: number }) =>
    req(`/api/tickets/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),

  knowledge: (params?: { q?: string; kind?: string; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.q) qs.set("q", params.q);
    if (params?.kind) qs.set("kind", params.kind);
    if (params?.status) qs.set("status", params.status);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return req(`/api/knowledge${suffix}`);
  },
  createKnowledge: (payload: Record<string, any>) =>
    req("/api/knowledge", { method: "POST", body: JSON.stringify(payload) }),
  updateKnowledge: (id: number, payload: Record<string, any>) =>
    req(`/api/knowledge/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),

  notifications: () => req("/api/notifications"),
  markNotificationsRead: (ids?: number[]) =>
    req("/api/notifications/read", { method: "POST", body: JSON.stringify({ ids: ids || null }) }),

  observability: () => req("/api/observability"),
  runFollowups: (force = true) =>
    req("/api/followups/run", { method: "POST", body: JSON.stringify({ force }) }),

  sandboxStatus: () => req("/api/sandbox/status"),
  resetSandbox: () => req("/api/sandbox/reset", { method: "POST" }),
  patchSettings: (payload: Record<string, any>) =>
    req("/api/settings", { method: "PATCH", body: JSON.stringify(payload) }),

  scenarios: () => req("/api/scenarios"),
  evalCases: () => req("/api/evals/cases"),
  evalRuns: () => req("/api/evals/runs"),
  runEval: (mode: "deterministic" | "live", label = "") =>
    req("/api/evals/run", { method: "POST", body: JSON.stringify({ mode, label }) }),
};
