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

  customerLogin: (customer_id, last4) =>
    request("/api/login", {
      method: "POST",
      body: JSON.stringify({ customer_id, last4 }),
    }),

  customerLogout: (token) =>
    request("/api/logout", {
      method: "POST",
      headers: authHeaders(token),
    }),

  chatPhase2: ({ message, chat_id, token }) =>
    request("/api/chat", {
      method: "POST",
      headers: authHeaders(token),
      body: JSON.stringify({ chat_id, message }),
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

  staffCustomers: (token) => request("/api/staff/customers", { headers: authHeaders(token) }),

  staffCustomer: (token, customerId) =>
    request(`/api/staff/customers/${encodeURIComponent(customerId)}`, { headers: authHeaders(token) }),

  staffTickets: (token) => request("/api/staff/tickets", { headers: authHeaders(token) }),

  staffTicket: (token, ticketId) =>
    request(`/api/staff/tickets/${encodeURIComponent(ticketId)}`, { headers: authHeaders(token) }),
};
