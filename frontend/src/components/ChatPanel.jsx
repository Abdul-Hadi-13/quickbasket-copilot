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
  text: "Assalam-o-Alaikum! Main QuickBasket support hoon. Order status, delivery, products ya refund ke liye poochein — main tool se verify karke jawab dunga. 🧺",
};

const SUGGESTIONS = [
  "Where is my order QB-1005?",
  "QB-1002 ka order status kya hai?",
  "Show fresh milk products",
  "Can I refund damaged milk from QB-1001?",
];

function money(amount) {
  const value = Number(amount || 0);
  return `PKR ${value.toLocaleString("en-PK")}`;
}

export default function ChatPanel({ token = "", staffMode = false, onDecision }) {
  const [messages, setMessages] = useState([WELCOME]);
  const [input, setInput] = useState("");
  const [threadId, setThreadId] = useState("");
  const [loading, setLoading] = useState(false);
  const [reasons, setReasons] = useState({});
  const [error, setError] = useState("");
  const scrollRef = useRef(null);

  useEffect(() => {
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
  }, []);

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
      const tid = await ensureThread();
      const result = await api.chat({ message: clean, thread_id: tid, role: staffMode ? "staff" : "customer" });
      if (result?.thread_id) setThreadId(result.thread_id);
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          text: result.reply || "I could not generate a reply. Please try again.",
          tool_steps: result.tool_steps || [],
          pending: result.pending_approval || null,
          blocked: Boolean(result.blocked),
        },
      ]);
    } catch (err) {
      setError(err.message || "Something went wrong. Please try again.");
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          text: "Thoda issue aa gaya. Please try again / Kuch mashroof tha, dobara koshish karein.",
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
      setError("Please add a reason / Zaroori hai ke reason likhein.");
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
            <h3>{staffMode ? "Staff support desk" : "QuickBasket care"}</h3>
            <p>
              <span className="live-dot" />
              Online · verifies with tools before answering
            </p>
          </div>
        </div>
        <button
          className="btn btn-ghost btn-sm"
          type="button"
          onClick={async () => {
            const data = await api.newChat();
            setThreadId(data.thread_id);
            setMessages([WELCOME]);
            setError("");
          }}
        >
          <Icon name="refresh" size={16} />
          New chat
        </button>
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

              {m.pending && (
                <div className="pending-inline">
                  <div className="pending-inline-head">
                    <Icon name="shield" size={17} />
                    <strong>Staff approval required</strong>
                  </div>
                  <p>Refund {m.pending.order_id} · {m.pending.sku} · {money(m.pending.amount)}</p>
                  {!staffMode ? (
                    <small>Staff ki manzoori zaroori hai. Refund abhi process nahi hua.</small>
                  ) : (
                    <div className="inline-decision">
                      <input
                        value={reasons[m.id] || ""}
                        onChange={(e) => setReasons((prev) => ({ ...prev, [m.id]: e.target.value }))}
                        placeholder="Approval reason / reason likhein"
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
              <small>Tools check kar rahe hain…</small>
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
          placeholder={staffMode ? "Staff message… (English / Roman Urdu)" : "Apna sawal likhein… (English / Roman Urdu)"}
          aria-label="Message"
        />
        <button className="send-btn" type="submit" disabled={loading || !input.trim()} aria-label="Send message">
          <Icon name="send" size={19} />
        </button>
      </form>
    </section>
  );
}
