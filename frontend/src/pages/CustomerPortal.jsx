import React from "react";
import Icon from "../components/Icons.jsx";
import ChatPanel from "../components/ChatPanel.jsx";

const PROMISES = [
  { icon: "shield", title: "Verified answers", text: "Every answer is checked with tools before it is sent." },
  { icon: "lock", title: "Private by default", text: "Phone and CNIC details are masked. Secrets are never shown." },
  { icon: "check", title: "Refund with care", text: "Refunds are issued only after staff approval and rule checks." },
];

export default function CustomerPortal() {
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
              Start chat <Icon name="arrow" size={18} />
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
          <p>Customer portal · no login needed · protected by guardrails</p>
        </div>
        <ChatPanel />
      </section>
    </main>
  );
}
