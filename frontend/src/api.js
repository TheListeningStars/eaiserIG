const BASE = import.meta.env.VITE_API_BASE || "";

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail || detail;
    } catch {
      // non-JSON error body
    }
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.json();
}

export const api = {
  listReports: (params = {}) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v));
    return request(`/api/reports?${qs}`);
  },
  getReport: (id) => request(`/api/reports/${id}`),
  updateReport: (id, body) => request(`/api/reports/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  submitReport: (id) => request(`/api/reports/${id}/submit`, { method: "POST" }),
  stats: () => request("/api/stats"),
  simulate: (body) => request("/api/dev/simulate", { method: "POST", body: JSON.stringify(body) }),
  upload: async (file) => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(`${BASE}/api/dev/upload`, { method: "POST", body: form });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);
    return res.json();
  },
  conversation: (senderId) => request(`/api/dev/conversation/${encodeURIComponent(senderId)}`),
  resetConversation: (senderId) =>
    request(`/api/dev/conversation/${encodeURIComponent(senderId)}`, { method: "DELETE" }),
};

export const ISSUE_TYPES = [
  "pothole",
  "graffiti",
  "illegal dumping",
  "broken streetlight",
  "damaged traffic sign",
  "sidewalk damage",
  "flooding",
  "fallen tree",
  "abandoned vehicle",
  "other",
];

export const STATUSES = [
  "analyzing",
  "awaiting_location",
  "awaiting_confirmation",
  "pending_review",
  "submitted",
  "cancelled",
  "abandoned",
  "needs_location",
  "unsupported_area",
  "failed",
];
