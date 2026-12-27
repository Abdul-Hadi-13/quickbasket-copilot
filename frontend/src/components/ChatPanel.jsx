import React, { useEffect, useRef, useState } from "react";
import Icon from "./Icons.jsx";
import { api } from "../api.js";

const TOOL_LABELS = {
  get_order: "Order checked",
  find_products: "Products searched",
  check_refund: "Refund eligibility checked",
  issue_refund: "Refund recorded",
  create_ticket: "Ticket created",
};

const WELCOME = {
  id: "welcome",
  role: "assistant",
  text: "Hello! I'm QuickBasket support. Ask about your order status, delivery, products, or refunds — I'll verify with tools before answering.",
};

const SUGGESTIONS = [
  "Where is my order QB-1005?",
  "What is the status of order QB-1002?",
  "Show fresh milk products",
  "Can I refund damaged milk from QB-1001?",
];

const SUGGESTIONS_CUSTOMER = [
  "Where is my order QB-1001?",
  "What is the refund policy?",
  "Can I pay with card?",
  "I want to talk to a real person",
];

function money(amount) {
  const value = Number(amount || 0);
  return `PKR ${value.toLocaleString("en-PK")}`;
}

function newChatId() {
  return "chat-" + Math.random().toString(36).slice(2, 10);
}

export default function ChatPanel({
  token = "",
  staffMode = false,
  onDecision,
  customerSession = null,
  onLogout = null,
  onAuthError = null,
}) {
  const [messages, setMessages] = useState([WELCOME]);
  const [input, setInput] = useState("");
  const [threadId, setThreadId] = useState("");
  const [chatId, setChatId] = useState(() => newChatId());
  const [loading, setLoading] = useState(false);
  const [reasons, setReasons] = useState({});
  const [error, setError] = useState("");
  const scrollRef = useRef(null);
  const customerMode = Boolean(customerSession?.token) && !staffMode;

  useEffect(() => {
    if (customerMode) return;
    let alive = true;
    api
      .newChat()
      .then((data) => {
        if (alive && data?.thread_id) setThreadId(data.thread_id);
      })
      .catch(() => {
        // Backend can create a thread on the first chat call.
      });
    return () => {
      alive = false;
    };
  }, [customerMode, customerSession?.token]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, loading]);

  async function ensureThread() {
    if (threadId) return threadId;
    const data = await api.newChat();
    setThreadId(data.thread_id);
    return data.thread_id;
  }

  async function send(text) {
    const clean = (text ?? input).trim();
    if (!clean || loading) return;
    setError("");
    setInput("");
    setMessages((prev) => [...prev, { id: `u-${Date.now()}`, role: "user", text: clean }]);
    setLoading(true);
    try {
      let result;
      if (customerMode) {
        result = await api.chatPhase2({
          message: clean,
          chat_id: chatId,
          token: customerSession.token,
        });
      } else {
        const tid = await ensureThread();
        result = await api.chat({
          message: clean,
          thread_id: tid,
          role: staffMode ? "staff" : "customer",
        });
        if (result?.thread_id) setThreadId(result.thread_id);
      }
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          text: result.reply || "I could not generate a reply. Please try again.",
          tool_steps: result.tool_steps || [],
          pending: result.pending_approval || null,
          blocked: Boolean(result.blocked),
          sources: result.sources || [],
          ticket: result.ticket || null,
        },
      ]);
    } catch (err) {
      const msg = err.message || "Something went wrong. Please try again.";
      if (customerMode && /invalid|missing|session|401/i.test(msg)) {
        onAuthError?.();
        return;
      }
      setError(msg);
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          text: "Something went wrong. Please try again in a moment.",
          isError: true,
        },
      ]);
    } finally {
      setLoading(false);
    }
  }

  async function decide(messageId, approve) {
    const reason = (reasons[messageId] || "").trim();
    if (!reason) {
      setError("Please add a reason before submitting.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const result = await api.resume({
        thread_id: threadId,
        approve,
        reason,
        token,
      });
      setMessages((prev) =>
        prev.map((m) => (m.id === messageId ? { ...m, pending: null } : m)),
      );
      setMessages((prev) => [
        ...prev,
        {
          id: `d-${Date.now()}`,
          role: "system",
          text: result.reply || (approve ? "Refund approved." : "Refund rejected."),
          approved: approve,
        },
      ]);
      setReasons((prev) => ({ ...prev, [messageId]: "" }));
      onDecision?.();
    } catch (err) {
      setError(err.message || "Could not submit the decision.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className={`chat-card ${staffMode ? "chat-card-staff" : ""}`}>
      <div className="chat-head">
        <div className="chat-head-title">
          <span className="chat-avatar">
            <Icon name={staffMode ? "terminal" : "chat"} size={22} />
          </span>
          <div>
            <h3>{staffMode ? "Staff support desk" : "QuickBasket Care"}</h3>
            <p>
              <span className="live-dot" />
              Online · verifies with tools before answering
            </p>
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          {customerMode && (
            <span className="count-pill" title="Logged in customer">
              <Icon name="user" size={13} /> {customerSession.name}
            </span>
          )}
          <button
            className="btn btn-ghost btn-sm"
            type="button"
            onClick={async () => {
              if (customerMode) {
                setChatId(newChatId());
                setMessages([WELCOME]);
                setError("");
                return;
              }
              const data = await api.newChat();
              setThreadId(data.thread_id);
              setMessages([WELCOME]);
              setError("");
            }}
          >
            <Icon name="refresh" size={16} />
            New chat
          </button>
          {customerMode && onLogout && (
            <button className="btn btn-ghost btn-sm" type="button" onClick={onLogout}>
              <Icon name="logout" size={15} /> Logout
            </button>
          )}
        </div>
      </div>

      <div className="messages" ref={scrollRef}>
        {messages.map((m) => (
          <div key={m.id} className={`msg-row ${m.role}`}>
            <div className={`bubble ${m.isError ? "bubble-error" : ""} ${m.role === "system" ? (m.approved ? "bubble-approved" : "bubble-rejected") : ""}`}>
              {m.role === "assistant" && !m.isError && (
                <span className="bubble-label">
                  <Icon name="spark" size={13} /> QuickBasket
                </span>
              )}
              <p>{m.text}</p>

              {!!m.tool_steps?.length && (
                <div className="tool-strip">
                  {m.tool_steps.map((step, idx) => (
                    <span className="tool-pill" key={`${step.tool}-${idx}`}>
                      <Icon name="check" size={12} strokeWidth={2.5} />
                      {TOOL_LABELS[step.tool] || step.tool}
                    </span>
                  ))}
                </div>
              )}

              {!!m.sources?.length && (
                <p style={{ marginTop: 8, fontSize: 12, opacity: 0.75 }}>
                  Sources: {m.sources.join(", ")}
                </p>
              )}
              {m.ticket?.ticket_id && (
                <p style={{ marginTop: 6, fontSize: 12, opacity: 0.8 }}>
                  <Icon name="ticket" size={12} /> Ticket {m.ticket.ticket_id} ({m.ticket.status || "open"})
                </p>
              )}

              {m.pending && (
                <div className="pending-inline">
                  <div className="pending-inline-head">
                    <Icon name="shield" size={17} />
                    <strong>Staff approval required</strong>
                  </div>
                  <p>Refund {m.pending.order_id} · {m.pending.sku} · {money(m.pending.amount)}</p>
                  {!staffMode ? (
                    <small>Staff approval is required before this refund is processed.</small>
                  ) : (
                    <div className="inline-decision">
                      <input
                        value={reasons[m.id] || ""}
                        onChange={(e) => setReasons((prev) => ({ ...prev, [m.id]: e.target.value }))}
                        placeholder="Reason for decision"
                        disabled={loading}
                      />
                      <div className="inline-actions">
                        <button className="btn btn-primary btn-xs" disabled={loading} onClick={() => decide(m.id, true)}>
                          <Icon name="check" size={14} /> Approve
                        </button>
                        <button className="btn btn-coral btn-xs" disabled={loading} onClick={() => decide(m.id, false)}>
                          <Icon name="x" size={14} /> Reject
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        ))}
        {loading && (
          <div className="msg-row assistant">
            <div className="bubble typing-bubble">
              <span className="typing"><i /><i /><i /></span>
              <small>Checking with tools…</small>
            </div>
          </div>
        )}
      </div>

      {!!SUGGESTIONS.length && !staffMode && messages.length <= 3 && (
        <div className="suggestions">
          {SUGGESTIONS.map((s) => (
            <button key={s} type="button" className="suggestion" onClick={() => send(s)} disabled={loading}>
              <Icon name="plus" size={13} /> {s}
            </button>
          ))}
        </div>
      )}

      {error && <p className="chat-error"><Icon name="alert" size={15} /> {error}</p>}

      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
      >
        <span className="composer-icon"><Icon name="chat" size={19} /></span>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={staffMode ? "Type a staff message…" : "Type your question…"}
          aria-label="Message"
        />
        <button className="send-btn" type="submit" disabled={loading || !input.trim()} aria-label="Send message">
          <Icon name="send" size={19} />
        </button>
      </form>
    </section>
  );
}
