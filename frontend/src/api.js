const API_BASE = import.meta.env.VITE_API_BASE_URL || "";

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") detail = body.detail;
      else if (Array.isArray(body?.detail)) detail = body.detail.map((d) => d.msg || String(d)).join(", ");
    } catch {
      // Keep the friendly fallback.
    }
    throw new Error(detail);
  }

  return response.json();
}

function authHeaders(token) {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export const api = {
  health: () => request("/api/health"),

  newChat: () => request("/api/chat/new", { method: "POST" }),

  chat: ({ message, thread_id, role = "customer" }) =>
    request("/api/chat", {
      method: "POST",
      body: JSON.stringify({ message, thread_id, role }),
    }),

  resume: ({ thread_id, approve, reason, token }) =>
    request("/api/chat/resume", {
      method: "POST",
      headers: authHeaders(token),
      body: JSON.stringify({ thread_id, approve, reason }),
    }),

  staffLogin: (password) =>
    request("/api/staff/login", {
      method: "POST",
      body: JSON.stringify({ password }),
    }),

  staffLogout: (token) =>
    request("/api/staff/logout", {
      method: "POST",
      headers: authHeaders(token),
    }),

  approvals: (token) => request("/api/approvals", { headers: authHeaders(token) }),

  logsSummary: (token) => request("/api/logs/summary", { headers: authHeaders(token) }),

  logs: (token, last = 20) => request(`/api/logs?last=${last}`, { headers: authHeaders(token) }),

  tickets: (token) => request("/api/tickets", { headers: authHeaders(token) }),

  refunds: (token) => request("/api/refunds", { headers: authHeaders(token) }),

  order: (token, orderId) => request(`/api/orders/${encodeURIComponent(orderId)}`, { headers: authHeaders(token) }),

  products: (token, query) => request(`/api/products?q=${encodeURIComponent(query)}`, { headers: authHeaders(token) }),
};
