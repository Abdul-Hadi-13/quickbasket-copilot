(() => {
  "use strict";

  const STORAGE_KEY = "qb_customer_session";
  const loginView = document.getElementById("login-view");
  const chatView = document.getElementById("chat-view");
  const loginForm = document.getElementById("login-form");
  const loginError = document.getElementById("login-error");
  const loginBtn = document.getElementById("login-btn");
  const customerIdInput = document.getElementById("customer-id");
  const last4Input = document.getElementById("last4");
  const messagesEl = document.getElementById("messages");
  const composer = document.getElementById("composer");
  const messageInput = document.getElementById("message-input");
  const sendBtn = document.getElementById("send-btn");
  const chatError = document.getElementById("chat-error");
  const newChatBtn = document.getElementById("new-chat-btn");
  const talkPersonBtn = document.getElementById("talk-person-btn");
  const logoutBtn = document.getElementById("logout-btn");
  const ticketsList = document.getElementById("tickets-list");
  const refreshTicketsBtn = document.getElementById("refresh-tickets-btn");
  const sessionPill = document.getElementById("session-pill");
  const sessionSubtext = document.getElementById("session-subtext");

  let session = loadSession();
  let chatId = makeChatId();
  let messages = [];
  let sending = false;
  let typingText = "typing...";

  function makeChatId() {
    return "chat-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 8);
  }

  function loadSession() {
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      const data = JSON.parse(raw);
      if (data && data.token && data.customer_id) return data;
    } catch (_e) {}
    return null;
  }

  function saveSession(data) {
    session = data;
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(data));
  }

  function clearSession() {
    session = null;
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
      .replace(/\"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function scrollMessages() {
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function renderMessages() {
    if (!messages.length) {
      messagesEl.innerHTML = `
        <div class="msg-row assistant">
          <div class="bubble">
            <span class="bubble-label">QuickBasket</span>
            <p>Hello! I'm QuickBasket support. Ask about your order status, delivery, products, or refunds — I'll verify with tools before answering.</p>
          </div>
        </div>`;
      return;
    }

    messagesEl.innerHTML = messages.map((m) => {
      const role = m.role === "user" ? "user" : (m.role === "system" ? "system" : "assistant");
      const label = role === "assistant" ? '<span class="bubble-label">QuickBasket</span>' : "";
      const body = `<p>${escapeHtml(m.text)}</p>`;
      const sources = (role === "assistant" && Array.isArray(m.sources) && m.sources.length)
        ? `<div class="sources"><span class="sources-label">Sources</span>${m.sources.map((s) => `<span class="source-pill">${escapeHtml(s)}</span>`).join("")}</div>`
        : "";
      const ticket = (role === "assistant" && m.ticket && m.ticket.ticket_id)
        ? `<div class="ticket-badge">Ticket <strong>${escapeHtml(m.ticket.ticket_id)}</strong> · Status: ${escapeHtml(m.ticket.status || "open")}</div>`
        : "";
      const errClass = m.isError ? " bubble-error" : "";
      return `<div class="msg-row ${role}"><div class="bubble${errClass}">${label}${body}${sources}${ticket}</div></div>`;
    }).join("");

    if (sending) {
      messagesEl.innerHTML += `
        <div class="msg-row assistant" id="typing-row">
          <div class="bubble">
            <div class="typing-wrap"><span class="typing"><i></i><i></i><i></i></span> ${escapeHtml(typingText)}</div>
          </div>
        </div>`;
    }

    scrollMessages();
  }

  function setChatEnabled(enabled) {
    messageInput.disabled = !enabled;
    sendBtn.disabled = !enabled;
    talkPersonBtn.disabled = !enabled;
    newChatBtn.disabled = !enabled;
    refreshTicketsBtn.disabled = !enabled;
  }

  function showLoggedOut(message) {
    chatView.classList.add("hidden");
    loginView.classList.remove("hidden");
    logoutBtn.classList.add("hidden");
    sessionPill.textContent = "Customer support";
    sessionSubtext.textContent = "Customer portal • protected by guardrails";
    setError(chatError, "");
    setError(loginError, message || "");
    setChatEnabled(false);
    ticketsList.innerHTML = `
      <div class="empty-state">
        <strong>Log in to see your tickets</strong>
        <p>Your ticket status and staff replies will appear here.</p>
      </div>`;
  }

  function showLoggedIn() {
    loginView.classList.add("hidden");
    chatView.classList.remove("hidden");
    logoutBtn.classList.remove("hidden");
    const name = session?.name || session?.customer_id || "Customer";
    sessionPill.textContent = name;
    sessionSubtext.textContent = "Logged in as " + name + " • protected by guardrails";
    setError(loginError, "");
    setChatEnabled(true);
  }

  async function apiRequest(path, options) {
    const opts = options || {};
    const headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    if (session && session.token) {
      headers["Authorization"] = "Bearer " + session.token;
    }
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
      err.data = data;
      throw err;
    }
    return data;
  }

  async function handleLogin(event) {
    event.preventDefault();
    setError(loginError, "");
    const customerId = customerIdInput.value.trim();
    const last4 = last4Input.value.trim();
    if (!customerId || !/^\d{4}$/.test(last4)) {
      setError(loginError, "Enter your customer ID and the last 4 phone digits.");
      return;
    }
    loginBtn.disabled = true;
    loginBtn.textContent = "Logging in...";
    try {
      const data = await apiRequest("/api/login", {
        method: "POST",
        body: JSON.stringify({ customer_id: customerId, last4: last4 }),
      });
      saveSession({ token: data.token, customer_id: data.customer_id, name: data.name });
      last4Input.value = "";
      showLoggedIn();
      resetChat();
      await loadTickets();
    } catch (err) {
      if (err.status === 401) {
        setError(loginError, err.message || "Wrong customer ID or digits.");
      } else {
        setError(loginError, err.message || "Login failed. Please try again.");
      }
    } finally {
      loginBtn.disabled = false;
      loginBtn.textContent = "Log in";
    }
  }

  function resetChat() {
    chatId = makeChatId();
    messages = [];
    setError(chatError, "");
    renderMessages();
  }

  async function loadTickets() {
    if (!session || !session.token) {
      return;
    }
    refreshTicketsBtn.disabled = true;
    try {
      const data = await apiRequest("/api/tickets", { method: "GET" });
      const items = Array.isArray(data?.tickets) ? data.tickets : [];
      renderTickets(items);
    } catch (err) {
      if (err.status === 401) {
        clearSession();
        showLoggedOut("Your session expired. Please log in again.");
        return;
      }
      ticketsList.innerHTML = `
        <div class="empty-state">
          <strong>Could not load tickets</strong>
          <p>${escapeHtml(err.message || "Please try again.")}</p>
        </div>`;
    } finally {
      refreshTicketsBtn.disabled = false;
    }
  }

  function renderTickets(items) {
    if (!items.length) {
      ticketsList.innerHTML = `
        <div class="empty-state">
          <strong>No tickets yet</strong>
          <p>When you ask for help or a person, your tickets will appear here.</p>
        </div>`;
      return;
    }

    ticketsList.innerHTML = items.map((t) => {
      const status = String(t.status || "open");
      const statusClass = status.toLowerCase().replace(/[^a-z_]/g, "");
      const reply = t.staff_reply
        ? `<div class="ticket-reply"><strong>Staff reply</strong>${escapeHtml(t.staff_reply)}</div>`
        : `<div class="ticket-reply"><strong>Staff reply</strong>No reply yet.</div>`;
      const meta = t.order_id ? `Order: ${escapeHtml(t.order_id)}` : "No order linked";
      return `
        <article class="ticket-item">
          <div class="ticket-top">
            <span class="ticket-id">${escapeHtml(t.ticket_id || "Ticket")}</span>
            <span class="ticket-status ${escapeHtml(statusClass)}">${escapeHtml(status.replace(/_/g, " "))}</span>
          </div>
          <p class="ticket-summary">${escapeHtml(t.summary || "")}</p>
          <div class="ticket-meta">${meta}</div>
          ${reply}
        </article>`;
    }).join("");
  }

  async function readSseStream(response, onEvent) {
    if (!response.body || !response.body.getReader) {
      throw new Error("Streaming unavailable");
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        let eventName = "message";
        const dataLines = [];
        for (const line of block.split("\n")) {
          if (line.startsWith("event:")) eventName = line.slice(6).trim();
          else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
        }
        if (dataLines.length) {
          let payload = null;
          try { payload = JSON.parse(dataLines.join("\n")); } catch (_e) { payload = null; }
          onEvent(eventName, payload);
        }
        boundary = buffer.indexOf("\n\n");
      }
    }
  }

  let streamAttemptId = null;

  async function chatViaStream(clean) {
    const response = await fetch("/api/chat/stream", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + session.token,
      },
      body: JSON.stringify({ chat_id: chatId, message: clean }),
    });
    if (response.status === 401 || response.status === 429) {
      const data = await response.json().catch(() => ({}));
      const err = new Error(data.detail || "Request failed.");
      err.status = response.status;
      throw err;
    }
    if (!response.ok) {
      throw new Error("Stream unavailable");
    }
    let final = null;
    let streamError = null;
    await readSseStream(response, (eventName, payload) => {
      if (eventName === "step" && payload && payload.message) {
        if (payload.attempt_id) streamAttemptId = payload.attempt_id;
        typingText = payload.message;
        renderMessages();
      } else if (eventName === "reply") {
        final = payload;
      } else if (eventName === "error") {
        streamError = new Error("Stream interrupted");
      }
    });
    if (streamError) throw streamError;
    if (!final) throw new Error("No final reply received");
    return final;
  }

  async function sendMessage(text) {
    const clean = String(text || "").trim();
    if (!clean || sending || !session) return;

    setError(chatError, "");
    messages.push({ role: "user", text: clean });
    sending = true;
    typingText = "Checking your question with our tools...";
    messageInput.value = "";
    messageInput.disabled = true;
    sendBtn.disabled = true;
    talkPersonBtn.disabled = true;
    renderMessages();

    try {
      let data;
      streamAttemptId = null;
      try {
        data = await chatViaStream(clean);
      } catch (streamErr) {
        if (streamErr.status === 401 || streamErr.status === 429) throw streamErr;
        const headers = streamAttemptId ? { "X-Attempt-Id": streamAttemptId } : {};
        data = await apiRequest("/api/chat", {
          method: "POST",
          headers,
          body: JSON.stringify({ chat_id: chatId, message: clean }),
        });
      }
      if (data && data.chat_id) chatId = data.chat_id;
      messages.push({
        role: "assistant",
        text: data?.reply || "I could not generate a reply. Please try again.",
        sources: Array.isArray(data?.sources) ? data.sources : [],
        ticket: data?.ticket || null,
      });
      renderMessages();
      if (data && data.ticket) {
        await loadTickets();
      }
    } catch (err) {
      if (err.status === 401) {
        clearSession();
        showLoggedOut("Your session expired. Please log in again.");
        return;
      }
      messages.push({
        role: "assistant",
        text: "Something went wrong. Please try again in a moment.",
        isError: true,
        sources: [],
        ticket: null,
      });
      setError(chatError, err.message || "Could not send message.");
      renderMessages();
    } finally {
      sending = false;
      typingText = "typing...";
      if (session) {
        setChatEnabled(true);
        messageInput.focus();
      } else {
        setChatEnabled(false);
      }
      renderMessages();
    }
  }

  async function handleLogout() {
    setError(chatError, "");
    try {
      if (session && session.token) {
        await apiRequest("/api/logout", { method: "POST" });
      }
    } catch (_err) {
      // Even if logout request fails, clear local session.
    } finally {
      clearSession();
      resetChat();
      customerIdInput.value = "";
      last4Input.value = "";
      showLoggedOut("");
    }
  }

  loginForm.addEventListener("submit", handleLogin);
  composer.addEventListener("submit", (event) => {
    event.preventDefault();
    sendMessage(messageInput.value);
  });
  newChatBtn.addEventListener("click", () => {
    if (!session) {
      showLoggedOut("Please log in to start a new chat.");
      return;
    }
    resetChat();
    messageInput.focus();
  });
  talkPersonBtn.addEventListener("click", () => {
    if (!session) {
      showLoggedOut("Please log in to contact support.");
      return;
    }
    sendMessage("I want to talk to a real person");
  });
  refreshTicketsBtn.addEventListener("click", loadTickets);
  logoutBtn.addEventListener("click", handleLogout);

  // initial state
  if (session) {
    showLoggedIn();
    renderMessages();
    loadTickets();
  } else {
    showLoggedOut("");
    renderMessages();
  }
})();
