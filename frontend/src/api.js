const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export function getToken() {
  return localStorage.getItem("ndr_ops_token") || "";
}

export function setToken(token) {
  if (token) localStorage.setItem("ndr_ops_token", token);
  else localStorage.removeItem("ndr_ops_token");
}

async function req(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}

export const api = {
  login: (email, password) =>
    req("/api/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  me: () => req("/api/auth/me"),
  brands: () => req("/api/ops/brands"),
  metrics: () => req("/api/ops/metrics"),
  listConversations: (filters = {}) => {
    const qs = new URLSearchParams(
      Object.entries(filters).filter(([, v]) => v && String(v).trim() !== "")
    ).toString();
    return req(`/api/ops/conversations${qs ? `?${qs}` : ""}`);
  },
  getConversation: (id) => req(`/api/ops/conversations/${id}`),
  setTakeover: (id, taken_over) =>
    req(`/api/ops/conversations/${id}/takeover`, {
      method: "POST",
      body: JSON.stringify({ taken_over }),
    }),
  opsReply: (id, text) =>
    req(`/api/ops/conversations/${id}/reply`, { method: "POST", body: JSON.stringify({ text }) }),
  opsRemind: (id) => req(`/api/ops/conversations/${id}/remind`, { method: "POST" }),
  pollNdrs: (tms_api_key = "") =>
    req("/api/ops/poll", { method: "POST", body: JSON.stringify(tms_api_key ? { tms_api_key } : {}) }),
  getChat: (id) => req(`/api/chat/${id}`),
  sendChat: (id, text) =>
    req(`/api/chat/${id}/messages`, { method: "POST", body: JSON.stringify({ text }) }),
};
