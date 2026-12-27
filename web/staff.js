(() => {
  "use strict";

  const STORAGE_KEY = "qb_staff_session";
  const loginView = document.getElementById("staff-login-view");
  const deskView = document.getElementById("staff-desk-view");
  const loginForm = document.getElementById("staff-login-form");
  const passwordInput = document.getElementById("staff-password");
  const loginBtn = document.getElementById("staff-login-btn");
  const loginError = document.getElementById("staff-login-error");
  const logoutBtn = document.getElementById("staff-logout-btn");
  const refreshBtn = document.getElementById("staff-refresh-btn");
  const ticketsEl = document.getElementById("staff-tickets");
  const countEl = document.getElementById("staff-count");
  const deskError = document.getElementById("staff-error");

  let token = loadToken();

  function loadToken() {
    try {
      const data = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || "null");
      return data && typeof data.token === "string" ? data.token : null;
    } catch (_e) {
      return null;
    }
  }

  function saveToken(value) {
    token = value;
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ token: value }));
  }

  function clearToken() {
    token = null;
    sessionStorage.removeItem(STORAGE_KEY);
  }

  function setError(el, text) {
    el.textContent = text || "";
  }

  function escapeHtml(text) {
    return String(text ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showLoggedOut(message) {
    deskView.classList.add("hidden");
    loginView.classList.remove("hidden");
    logoutBtn.classList.add("hidden");
    setError(loginError, message || "");
    setError(deskError, "");
    ticketsEl.innerHTML = "";
  }

  function showLoggedIn() {
    loginView.classList.add("hidden");
    deskView.classList.remove("hidden");
    logoutBtn.classList.remove("hidden");
    passwordInput.value = "";
    setError(loginError, "");
  }

  async function apiRequest(path, options) {
    const opts = options || {};
    const headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    if (token) headers["Authorization"] = "Bearer " + token;
    let response;
    try {
      response = await fetch(path, { ...opts, headers });
    } catch (_err) {
      throw new Error("Could not reach the server. Please try again.");
    }
    let data = null;
    const text = await response.text();
    if (text) {
      try { data = JSON.parse(text); } catch (_e) { data = { detail: text }; }
    }
    if (!response.ok) {
      const detail = (data && (data.detail || data.message)) || "Request failed.";
      const err = new Error(detail);
      err.status = response.status;
      throw err;
    }
    return data;
  }

  function statusOptions(current) {
    const statuses = ["open", "in_progress", "waiting_on_customer", "resolved", "closed"];
    return statuses.map((s) => `<option value="${s}"${s === current ? " selected" : ""}>${s.replace(/_/g, " ")}</option>`).join("");
  }

  function renderTickets(items) {
    countEl.textContent = items.length + " open " + (items.length === 1 ? "ticket" : "tickets");
    if (!items.length) {
      ticketsEl.innerHTML = `
        <div class="empty-state">
          <strong>No open tickets</strong>
          <p>New Phase 2 handovers will appear here, overdue first.</p>
        </div>`;
      return;
    }

    ticketsEl.innerHTML = items.map((t) => {
      const id = escapeHtml(t.ticket_id || "");
      const status = String(t.status || "open");
      const statusClass = status.toLowerCase().replace(/[^a-z_]/g, "");
      const priority = escapeHtml(t.priority || "normal");
      const overdue = t.overdue
        ? '<span class="sla-badge overdue">OVERDUE</span>'
        : `<span class="sla-badge">Due in ${escapeHtml(t.hours_left)}h</span>`;
      const sla = `${escapeHtml(t.target_hours)}h target • ${escapeHtml(t.due_at || "-")}`;
      const internal = t.internal_note
        ? `<div class="ticket-reply"><strong>Internal note</strong>${escapeHtml(t.internal_note)}</div>`
        : "";
      const reply = t.staff_reply
        ? `<div class="ticket-reply"><strong>Last staff reply</strong>${escapeHtml(t.staff_reply)}</div>`
        : "";
      const refund = t.category === "refund" || t.refund_id
        ? `<div class="staff-actions">
             <button class="btn btn-primary btn-sm" data-action="approve" data-ticket="${id}" type="button">Approve refund</button>
             <button class="btn btn-ghost btn-sm" data-action="reject" data-ticket="${id}" type="button">Reject refund</button>
           </div>`
        : "";
      return `
        <article class="ticket-item staff-ticket">
          <div class="ticket-top">
            <span class="ticket-id">${id} <small class="priority-tag">${priority}</small></span>
            <span class="ticket-status ${escapeHtml(statusClass)}">${escapeHtml(status.replace(/_/g, " "))}</span>
          </div>
          <p class="ticket-summary">${escapeHtml(t.summary || "")}</p>
          <div class="ticket-meta">${escapeHtml(t.customer_id || "")} • ${sla} ${overdue}</div>
          ${internal}${reply}
          <div class="staff-actions">
            <input class="staff-input" type="text" data-field="reply" data-ticket="${id}" placeholder="Write a reply..." aria-label="Reply to ${id}" />
            <button class="btn btn-primary btn-sm" data-action="reply" data-ticket="${id}" type="button">Reply</button>
          </div>
          <div class="staff-actions">
            <select class="staff-input" data-field="status" data-ticket="${id}" aria-label="Status for ${id}">${statusOptions(status)}</select>
            <button class="btn btn-ghost btn-sm" data-action="status" data-ticket="${id}" type="button">Set status</button>
          </div>
          ${refund}
        </article>`;
    }).join("");
  }

  async function loadTickets() {
    if (!token) return;
    refreshBtn.disabled = true;
    try {
      const data = await apiRequest("/api/staff/tickets", { method: "GET" });
      renderTickets(Array.isArray(data?.tickets) ? data.tickets : []);
    } catch (err) {
      if (err.status === 401) {
        clearToken();
        showLoggedOut("Your staff session expired. Please log in again.");
        return;
      }
      setError(deskError, err.message || "Could not load tickets.");
    } finally {
      refreshBtn.disabled = false;
    }
  }

  async function handleLogin(event) {
    event.preventDefault();
    setError(loginError, "");
    const password = passwordInput.value;
    if (!password) return;
    loginBtn.disabled = true;
    loginBtn.textContent = "Logging in...";
    try {
      const data = await apiRequest("/api/staff/login", {
        method: "POST",
        body: JSON.stringify({ password }),
      });
      saveToken(data.token);
      showLoggedIn();
      await loadTickets();
    } catch (err) {
      const msg = err.status === 401
        ? "Wrong staff password."
        : (err.status === 503 ? err.message : (err.message || "Login failed."));
      setError(loginError, msg);
    } finally {
      loginBtn.disabled = false;
      loginBtn.textContent = "Log in";
    }
  }

  async function handleAction(event) {
    const button = event.target.closest("button[data-action]");
    if (!button || !token) return;
    const action = button.dataset.action;
    const ticketId = button.dataset.ticket;
    const card = button.closest(".staff-ticket");
    setError(deskError, "");
    button.disabled = true;

    try {
      if (action === "reply") {
        const input = card.querySelector('[data-field="reply"]');
        const text = (input.value || "").trim();
        if (!text) throw new Error("Write a reply first.");
        await apiRequest(`/api/staff/tickets/${encodeURIComponent(ticketId)}/reply`, {
          method: "POST",
          body: JSON.stringify({ text }),
        });
      } else if (action === "status") {
        const select = card.querySelector('[data-field="status"]');
        await apiRequest(`/api/staff/tickets/${encodeURIComponent(ticketId)}/status`, {
          method: "POST",
          body: JSON.stringify({ status: select.value }),
        });
      } else if (action === "approve") {
        await apiRequest(`/api/staff/tickets/${encodeURIComponent(ticketId)}/approve`, { method: "POST" });
      } else if (action === "reject") {
        const reason = window.prompt("Reason for rejecting this refund:");
        if (!reason || !reason.trim()) return;
        await apiRequest(`/api/staff/tickets/${encodeURIComponent(ticketId)}/reject`, {
          method: "POST",
          body: JSON.stringify({ reason: reason.trim() }),
        });
      }
      await loadTickets();
    } catch (err) {
      if (err.status === 401) {
        clearToken();
        showLoggedOut("Your staff session expired. Please log in again.");
        return;
      }
      setError(deskError, err.message || "Action failed.");
    } finally {
      button.disabled = false;
    }
  }

  loginForm.addEventListener("submit", handleLogin);
  refreshBtn.addEventListener("click", loadTickets);
  logoutBtn.addEventListener("click", async () => {
    try {
      await apiRequest("/api/staff/logout", { method: "POST" });
    } catch (_err) {
      // Clear local session even when the backend is unreachable.
    }
    clearToken();
    showLoggedOut("");
  });
  ticketsEl.addEventListener("click", handleAction);

  if (token) {
    showLoggedIn();
    loadTickets();
  } else {
    showLoggedOut("");
  }
})();
