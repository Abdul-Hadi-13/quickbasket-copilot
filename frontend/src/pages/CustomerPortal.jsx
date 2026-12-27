import React, { useEffect, useState } from "react";
import Icon from "../components/Icons.jsx";
import ChatPanel from "../components/ChatPanel.jsx";
import { api } from "../api.js";

const PROMISES = [
  { icon: "shield", title: "Verified answers", text: "Every answer is checked with tools before it is sent." },
  { icon: "lock", title: "Private by default", text: "Phone and CNIC details are masked. Secrets are never shown." },
  { icon: "check", title: "Refund with care", text: "Refunds are issued only after staff approval and rule checks." },
];

const SESSION_KEY = "qb_customer_session";

function loadSession() {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const data = JSON.parse(raw);
    if (data?.token && data?.customer_id) return data;
  } catch {
    // ignore bad session
  }
  return null;
}

function CustomerLogin({ onLogin }) {
  const [customerId, setCustomerId] = useState("C-101");
  const [last4, setLast4] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = await api.customerLogin(customerId.trim(), last4.trim());
      onLogin(data);
    } catch (err) {
      setError(err.message || "Login failed. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-card" style={{ maxWidth: 980, margin: "0 auto" }}>
      <div className="login-art">
        <span className="login-badge"><Icon name="user" size={14} /> Customer login</span>
        <h1>Welcome back.</h1>
        <p>Log in to chat about your own orders safely. Your data stays private.</p>
        <div className="login-art-list">
          <span><Icon name="check" size={15} /> See your own orders</span>
          <span><Icon name="check" size={15} /> Ask about refunds & delivery</span>
          <span><Icon name="check" size={15} /> Protected by guardrails</span>
        </div>
        <div className="login-orb" />
      </div>
      <form className="login-form" onSubmit={submit}>
        <span className="login-form-icon"><Icon name="lock" size={26} /></span>
        <h2>Customer login</h2>
        <p>Enter your Customer ID and the last 4 digits of your phone number.</p>
        <label htmlFor="customer-id">Customer ID</label>
        <input
          id="customer-id"
          value={customerId}
          onChange={(e) => setCustomerId(e.target.value)}
          placeholder="C-101"
          autoComplete="username"
          required
        />
        <label htmlFor="customer-last4">Last 4 digits of phone</label>
        <input
          id="customer-last4"
          value={last4}
          onChange={(e) => setLast4(e.target.value.replace(/\D/g, "").slice(0, 4))}
          placeholder="4567"
          inputMode="numeric"
          autoComplete="one-time-code"
          required
        />
        {error && <p className="login-error"><Icon name="alert" size={14} /> {error}</p>}
        <button className="btn btn-primary btn-lg full" disabled={busy || !customerId.trim() || last4.trim().length !== 4}>
          {busy ? "Checking…" : "Login & start chat"} <Icon name="arrow" size={17} />
        </button>
        <small className="login-hint">Demo: <code>C-101</code> / <code>4567</code></small>
      </form>
    </div>
  );
}

export default function CustomerPortal() {
  const [session, setSession] = useState(() => loadSession());

  useEffect(() => {
    if (session) sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
    else sessionStorage.removeItem(SESSION_KEY);
  }, [session]);

  async function logout() {
    const token = session?.token;
    setSession(null);
    try {
      if (token) await api.customerLogout(token);
    } catch {
      // local logout is enough
    }
  }

  return (
    <main className="customer-shell">
      <section className="hero-grid">
        <div className="hero-copy-wrap">
          <span className="eyebrow"><Icon name="leaf" size={14} /> Fresh support, daily</span>
          <h1 className="hero-title">
            Grocery questions,
            <span> solved fresh.</span>
          </h1>
          <p className="hero-lead">
            Track an order, check delivery, search products, or request a refund with confidence.
            QuickBasket support verifies every answer with tools before replying.
          </p>
          <div className="hero-actions">
            <a className="btn btn-primary btn-lg" href="#chat">
              {session ? "Open chat" : "Login to chat"} <Icon name="arrow" size={18} />
            </a>
            <a className="btn btn-ghost btn-lg" href="#promises">
              How it works
            </a>
          </div>
          <div className="proof-row">
            <div className="avatar-stack">
              <span>A</span><span>B</span><span>S</span>
            </div>
            <div>
              <div className="stars"><Icon name="star" size={14} /><Icon name="star" size={14} /><Icon name="star" size={14} /><Icon name="star" size={14} /><Icon name="star" size={14} /></div>
              <small>Trusted support for every QuickBasket order</small>
            </div>
          </div>
        </div>

        <div className="hero-visual">
          <div className="glow-orb orb-one" />
          <div className="glow-orb orb-two" />
          <div className="market-card">
            <div className="market-card-top">
              <span className="market-badge"><Icon name="basket" size={15} /> Today's support basket</span>
              <span className="market-time"><Icon name="clock" size={14} /> Fast replies</span>
            </div>
            <div className="market-item">
              <span className="item-emoji">🥛</span>
              <div><strong>Fresh milk</strong><small>Order QB-1001 · delivered</small></div>
              <span className="item-status ok">Verified</span>
            </div>
            <div className="market-item">
              <span className="item-emoji">🚚</span>
              <div><strong>Delivery run</strong><small>Order QB-1005 · out for delivery</small></div>
              <span className="item-status running">Live</span>
            </div>
            <div className="market-item">
              <span className="item-emoji">🧾</span>
              <div><strong>Refund desk</strong><small>Staff approval before payment</small></div>
              <span className="item-status wait">Safe</span>
            </div>
            <div className="market-chat-preview">
              <span className="mini-bubble user">What's my refund status?</span>
              <span className="mini-bubble bot">Your refund request is waiting for staff review.</span>
            </div>
          </div>
          <div className="float-tag tag-truck"><Icon name="truck" size={16} /> Live tracking</div>
          <div className="float-tag tag-shield"><Icon name="shield" size={16} /> PII safe</div>
        </div>
      </section>

      <div className="fresh-strip" aria-hidden="true">
        <span>🥬 Fresh picks</span><span>🧺 Daily deals</span><span>🥛 Dairy</span>
        <span>🍞 Bakery</span><span>🧼 Household</span><span>⚡ Electronics</span>
        <span>🥬 Fresh picks</span><span>🧺 Daily deals</span><span>🥛 Dairy</span>
        <span>🍞 Bakery</span><span>🧼 Household</span><span>⚡ Electronics</span>
      </div>

      <section className="promise-grid" id="promises">
        {PROMISES.map((p) => (
          <article className="promise-card" key={p.title}>
            <span className="promise-icon"><Icon name={p.icon} size={21} /></span>
            <div>
              <h4>{p.title}</h4>
              <p>{p.text}</p>
            </div>
          </article>
        ))}
      </section>

      <section className="chat-section" id="chat">
        <div className="section-heading">
          <div>
            <span className="eyebrow"><Icon name="spark" size={14} /> Support counter</span>
            <h2>Ask a question and get a clear answer.</h2>
          </div>
          <p>{session ? `Logged in as ${session.name} · protected by guardrails` : "Customer portal · login required · protected by guardrails"}</p>
        </div>
        {session ? (
          <ChatPanel customerSession={session} onLogout={logout} onAuthError={() => setSession(null)} />
        ) : (
          <CustomerLogin onLogin={setSession} />
        )}
      </section>
    </main>
  );
}
