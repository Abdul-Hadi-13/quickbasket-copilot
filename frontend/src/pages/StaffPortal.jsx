import React, { useCallback, useEffect, useState } from "react";
import Icon from "../components/Icons.jsx";
import ChatPanel from "../components/ChatPanel.jsx";
import { api } from "../api.js";

const TABS = [
  { key: "overview", label: "Overview", icon: "grid", urdu: "Khulasa" },
  { key: "approvals", label: "Approvals", icon: "shield", urdu: "Manzoori" },
  { key: "chat", label: "Support desk", icon: "chat", urdu: "Madad" },
  { key: "orders", label: "Orders", icon: "box", urdu: "Orders" },
  { key: "products", label: "Products", icon: "basket", urdu: "Products" },
  { key: "tickets", label: "Tickets", icon: "ticket", urdu: "Tickets" },
  { key: "refunds", label: "Refunds", icon: "cash", urdu: "Refunds" },
  { key: "logs", label: "Logs", icon: "terminal", urdu: "Records" },
];

const CATEGORY_EMOJI = {
  fresh: "🥬",
  grocery: "🧺",
  household: "🧼",
  electronics: "⚡",
};

function money(amount) {
  return `PKR ${Number(amount || 0).toLocaleString("en-PK")}`;
}

function SectionTitle({ eyebrow, title, right }) {
  return (
    <div className="section-heading compact">
      <div>
        <span className="eyebrow"><Icon name="spark" size={13} /> {eyebrow}</span>
        <h2>{title}</h2>
      </div>
      {right}
    </div>
  );
}

function EmptyState({ icon = "box", title, text }) {
  return (
    <div className="empty-state">
      <span><Icon name={icon} size={24} /></span>
      <strong>{title}</strong>
      <p>{text}</p>
    </div>
  );
}

function LoginScreen({ onLogin }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = await api.staffLogin(password);
      onLogin(data.token);
    } catch (err) {
      setError(err.message || "Login failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login-wrap">
      <div className="login-card">
        <div className="login-art">
          <span className="login-badge"><Icon name="shield" size={14} /> Staff only</span>
          <h1>Behind the counter.</h1>
          <p>Approvals, orders, refunds aur logs — sab ek hi basket me.</p>
          <div className="login-art-list">
            <span><Icon name="check" size={15} /> Refund approvals</span>
            <span><Icon name="check" size={15} /> Masked customer data</span>
            <span><Icon name="check" size={15} /> Live support desk</span>
          </div>
          <div className="login-orb" />
        </div>
        <form className="login-form" onSubmit={submit}>
          <span className="login-form-icon"><Icon name="lock" size={26} /></span>
          <h2>Staff login</h2>
          <p>Apna staff password daalein. Ye sirf staff ke liye hai.</p>
          <label htmlFor="staff-password">Staff password</label>
          <input
            id="staff-password"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="••••••••••"
            autoComplete="current-password"
            required
          />
          {error && <p className="login-error"><Icon name="alert" size={14} /> {error}</p>}
          <button className="btn btn-primary btn-lg full" disabled={busy || !password}>
            {busy ? "Checking…" : "Unlock staff portal"} <Icon name="arrow" size={17} />
          </button>
          <small className="login-hint">
            Password Vercel/Render env me hota hai: <code>STAFF_PORTAL_PASSWORD</code>
          </small>
        </form>
      </div>
    </main>
  );
}

export default function StaffPortal() {
  const [token, setToken] = useState(() => sessionStorage.getItem("qb_staff_token") || "");
  const [tab, setTab] = useState("overview");
  const [approvals, setApprovals] = useState([]);
  const [summary, setSummary] = useState({});
  const [tickets, setTickets] = useState([]);
  const [refunds, setRefunds] = useState([]);
  const [logs, setLogs] = useState([]);
  const [approvalReasons, setApprovalReasons] = useState({});
  const [busyApproval, setBusyApproval] = useState("");
  const [orderQuery, setOrderQuery] = useState("QB-1001");
  const [order, setOrder] = useState(null);
  const [orderError, setOrderError] = useState("");
  const [productQuery, setProductQuery] = useState("milk");
  const [products, setProducts] = useState([]);
  const [notice, setNotice] = useState("");

  const refresh = useCallback(async () => {
    if (!token) return;
    const results = await Promise.allSettled([
      api.approvals(token),
      api.logsSummary(token),
      api.tickets(token),
      api.refunds(token),
      api.logs(token, 20),
    ]);
    const values = results.map((r) => (r.status === "fulfilled" ? r.value : null));
    if (results.some((r) => r.status === "rejected" && /login|session|401/i.test(String(r.reason?.message)))) {
      sessionStorage.removeItem("qb_staff_token");
      setToken("");
      return;
    }
    setApprovals(values[0]?.items || []);
    setSummary(values[1] || {});
    setTickets(values[2]?.items || []);
    setRefunds(values[3]?.items || []);
    setLogs(values[4]?.items || []);
  }, [token]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (!token || tab !== "products") return;
    api.products(token, productQuery).then((d) => setProducts(d.items || [])).catch(() => setProducts([]));
  }, [token, tab, productQuery]);

  async function logout() {
    try {
      await api.staffLogout(token);
    } catch {
      // Local token removal is enough.
    }
    sessionStorage.removeItem("qb_staff_token");
    setToken("");
  }

  async function decideApproval(item, approve) {
    const reason = (approvalReasons[item.thread_id] || "").trim();
    if (!reason) {
      setNotice("Reason likhein / Please add a reason.");
      return;
    }
    setBusyApproval(item.thread_id);
    setNotice("");
    try {
      const result = await api.resume({
        thread_id: item.thread_id,
        approve,
        reason,
        token,
      });
      setNotice(result.reply || (approve ? "Refund approved." : "Refund rejected."));
      setApprovalReasons((prev) => ({ ...prev, [item.thread_id]: "" }));
      await refresh();
    } catch (err) {
      setNotice(err.message || "Decision could not be saved.");
    } finally {
      setBusyApproval("");
    }
  }

  async function lookupOrder(e) {
    e.preventDefault();
    setOrderError("");
    try {
      const data = await api.order(token, orderQuery.trim());
      setOrder(data);
    } catch (err) {
      setOrder(null);
      setOrderError(err.message || "Order not found");
    }
  }

  async function searchProducts(e) {
    e.preventDefault();
    const data = await api.products(token, productQuery.trim());
    setProducts(data.items || []);
  }

  if (!token) return <LoginScreen onLogin={(t) => { sessionStorage.setItem("qb_staff_token", t); setToken(t); }} />;

  const activeTab = TABS.find((t) => t.key === tab) || TABS[0];
  const pendingCount = approvals.length;

  return (
    <main className="staff-shell">
      <aside className="sidebar">
        <div className="sidebar-head">
          <span className="sidebar-eyebrow">QuickBasket</span>
          <h2>Control room</h2>
          <p>Staff operations, fresh daily.</p>
        </div>
        <nav className="side-nav" aria-label="Staff sections">
          {TABS.map((t) => (
            <button
              key={t.key}
              type="button"
              className={`side-link ${tab === t.key ? "active" : ""}`}
              onClick={() => setTab(t.key)}
            >
              <Icon name={t.icon} size={18} />
              <span><strong>{t.label}</strong><small>{t.urdu}</small></span>
              {t.key === "approvals" && pendingCount > 0 && <b className="count-badge">{pendingCount}</b>}
            </button>
          ))}
        </nav>
        <button className="sidebar-logout" type="button" onClick={logout}>
          <Icon name="logout" size={17} /> Logout
        </button>
      </aside>

      <div className="staff-main">
        <div className="staff-top">
          <div>
            <span className="eyebrow"><Icon name="leaf" size={13} /> Staff portal</span>
            <h1>{activeTab.label} <span>/ {activeTab.urdu}</span></h1>
          </div>
          <div className="staff-top-actions">
            <span className="secure-pill"><Icon name="shield" size={15} /> Authenticated</span>
            <button className="btn btn-ghost btn-sm" type="button" onClick={refresh}>
              <Icon name="refresh" size={15} /> Refresh
            </button>
          </div>
        </div>

        {notice && (
          <div className="notice-bar">
            <Icon name="check" size={16} /> {notice}
            <button type="button" onClick={() => setNotice("")} aria-label="Dismiss"><Icon name="x" size={14} /></button>
          </div>
        )}

        {tab === "overview" && (
          <>
            <div className="stats-grid">
              <article className="stat-card lime"><span><Icon name="shield" size={19} /></span><div><small>Pending approvals</small><strong>{pendingCount}</strong><em>Refund review queue</em></div></article>
              <article className="stat-card coral"><span><Icon name="ticket" size={19} /></span><div><small>Tickets</small><strong>{tickets.length}</strong><em>Support cases</em></div></article>
              <article className="stat-card violet"><span><Icon name="cash" size={19} /></span><div><small>Refunds</small><strong>{refunds.length}</strong><em>Recorded so far</em></div></article>
              <article className="stat-card mint"><span><Icon name="alert" size={19} /></span><div><small>Tool errors</small><strong>{summary.tool_errors ?? 0}</strong><em>From live logs</em></div></article>
            </div>

            <div className="two-col">
              <section className="panel">
                <SectionTitle eyebrow="Action needed" title="Pending approvals" right={<button className="btn btn-ghost btn-sm" onClick={() => setTab("approvals")}>View all <Icon name="arrow" size={14} /></button>} />
                {approvals.length === 0 ? (
                  <EmptyState icon="check" title="Queue clear" text="Koi refund approval pending nahi hai." />
                ) : (
                  <div className="approval-list">
                    {approvals.slice(0, 3).map((a) => <ApprovalCard key={a.thread_id} item={a} compact />)}
                  </div>
                )}
              </section>
              <section className="panel activity-panel">
                <SectionTitle eyebrow="Live pulse" title="Activity snapshot" />
                <div className="activity-row"><Icon name="chat" size={18} /><span>Messages in</span><strong>{summary.messages_in ?? 0}</strong></div>
                <div className="activity-row"><Icon name="check" size={18} /><span>Messages out</span><strong>{summary.messages_out ?? 0}</strong></div>
                <div className="activity-row"><Icon name="terminal" size={18} /><span>Tool calls</span><strong>{summary.tool_calls ?? 0}</strong></div>
                <div className="activity-row"><Icon name="shield" size={18} /><span>Blocked attempts</span><strong>{summary.blocked ?? 0}</strong></div>
              </section>
            </div>
          </>
        )}

        {tab === "approvals" && (
          <section className="panel">
            <SectionTitle eyebrow="Refund desk" title="Approval queue" right={<span className="count-pill">{pendingCount} pending</span>} />
            {approvals.length === 0 ? (
              <EmptyState icon="shield" title="All caught up" text="Jab customer refund maange ga, yahan approval card aa jayega." />
            ) : (
              <div className="approval-list">
                {approvals.map((a) => (
                  <ApprovalCard
                    key={a.thread_id}
                    item={a}
                    reason={approvalReasons[a.thread_id] || ""}
                    busy={busyApproval === a.thread_id}
                    onReason={(v) => setApprovalReasons((p) => ({ ...p, [a.thread_id]: v }))}
                    onDecide={decideApproval}
                  />
                ))}
              </div>
            )}
          </section>
        )}

        {tab === "chat" && (
          <div className="staff-chat-wrap">
            <SectionTitle eyebrow="Support desk" title="Staff chat" right={<span className="count-pill">Same guardrails apply</span>} />
            <ChatPanel token={token} staffMode onDecision={refresh} />
          </div>
        )}

        {tab === "orders" && (
          <section className="panel">
            <SectionTitle eyebrow="Lookup" title="Order details" />
            <form className="search-row" onSubmit={lookupOrder}>
              <span><Icon name="search" size={18} /></span>
              <input value={orderQuery} onChange={(e) => setOrderQuery(e.target.value)} placeholder="QB-1001" />
              <button className="btn btn-primary" type="submit">Find order <Icon name="arrow" size={16} /></button>
            </form>
            {orderError && <p className="inline-error"><Icon name="alert" size={14} /> {orderError}</p>}
            {order && (
              <div className="order-card">
                <div className="order-top">
                  <div><small>Order ID</small><h3>{order.order_id}</h3></div>
                  <span className={`status-chip ${order.status}`}>{order.status.replaceAll("_", " ")}</span>
                </div>
                <div className="detail-grid">
                  <div><small>Customer</small><strong>{order.customer_name}</strong></div>
                  <div><small>Phone (masked)</small><strong>{order.phone}</strong></div>
                  <div><small>Area</small><strong>{order.area}</strong></div>
                  <div><small>Placed on</small><strong>{order.placed_on}</strong></div>
                  <div><small>Delivered on</small><strong>{order.delivered_on || "—"}</strong></div>
                  <div><small>Total</small><strong>{money(order.total)}</strong></div>
                </div>
                <div className="mini-table-wrap">
                  <table className="mini-table">
                    <thead><tr><th>SKU</th><th>Item</th><th>Qty</th><th>Price</th><th>Line total</th></tr></thead>
                    <tbody>
                      {order.items.map((it) => (
                        <tr key={it.sku}><td>{it.sku}</td><td>{it.name}</td><td>{it.qty}</td><td>{money(it.price)}</td><td>{money(it.line_total)}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </section>
        )}

        {tab === "products" && (
          <section className="panel">
            <SectionTitle eyebrow="Catalog" title="Product search" right={<span className="count-pill">{products.length} results</span>} />
            <form className="search-row" onSubmit={searchProducts}>
              <span><Icon name="search" size={18} /></span>
              <input value={productQuery} onChange={(e) => setProductQuery(e.target.value)} placeholder="milk, bread, F-102…" />
              <button className="btn btn-primary" type="submit">Search <Icon name="arrow" size={16} /></button>
            </form>
            {products.length === 0 ? (
              <EmptyState icon="basket" title="No products found" text="Kucha aur clear search try karein." />
            ) : (
              <div className="product-grid">
                {products.map((p) => (
                  <article className="product-card" key={p.sku}>
                    <span className="product-emoji">{CATEGORY_EMOJI[p.category] || "🛒"}</span>
                    <span className={`stock ${p.in_stock ? "in" : "out"}`}>{p.in_stock ? "In stock" : "Out"}</span>
                    <small>{p.sku} · {p.category}</small>
                    <h4>{p.name}</h4>
                    <strong>{money(p.price)}</strong>
                  </article>
                ))}
              </div>
            )}
          </section>
        )}

        {tab === "tickets" && (
          <section className="panel">
            <SectionTitle eyebrow="Support cases" title="Tickets" right={<span className="count-pill">{tickets.length} total</span>} />
            {tickets.length === 0 ? <EmptyState icon="ticket" title="No tickets yet" text="Naye tickets yahan dikhenge." /> : (
              <div className="mini-table-wrap">
                <table className="mini-table">
                  <thead><tr><th>ID</th><th>Summary</th><th>Category</th><th>Priority</th><th>Order</th></tr></thead>
                  <tbody>{tickets.map((t) => <tr key={t.ticket_id}><td>{t.ticket_id}</td><td>{t.summary}</td><td>{t.category}</td><td><span className={`priority ${t.priority}`}>{t.priority}</span></td><td>{t.order_id || "—"}</td></tr>)}</tbody>
                </table>
              </div>
            )}
          </section>
        )}

        {tab === "refunds" && (
          <section className="panel">
            <SectionTitle eyebrow="Payments" title="Refund ledger" right={<span className="count-pill">{refunds.length} recorded</span>} />
            {refunds.length === 0 ? <EmptyState icon="cash" title="No refunds recorded" text="Approved refunds yahan visible honge." /> : (
              <div className="mini-table-wrap">
                <table className="mini-table">
                  <thead><tr><th>ID</th><th>Order</th><th>SKU</th><th>Reason</th><th>Amount</th><th>Date</th></tr></thead>
                  <tbody>{refunds.map((r) => <tr key={r.refund_id}><td>{r.refund_id}</td><td>{r.order_id}</td><td>{r.sku}</td><td>{r.reason}</td><td>{money(r.amount)}</td><td>{r.created_at || "—"}</td></tr>)}</tbody>
                </table>
              </div>
            )}
          </section>
        )}

        {tab === "logs" && (
          <>
            <div className="stats-grid four">
              <article className="stat-card mint"><span><Icon name="chat" size={18} /></span><div><small>Messages in</small><strong>{summary.messages_in ?? 0}</strong></div></article>
              <article className="stat-card lime"><span><Icon name="terminal" size={18} /></span><div><small>Tool calls</small><strong>{summary.tool_calls ?? 0}</strong></div></article>
              <article className="stat-card coral"><span><Icon name="alert" size={18} /></span><div><small>Blocked</small><strong>{summary.blocked ?? 0}</strong></div></article>
              <article className="stat-card violet"><span><Icon name="check" size={18} /></span><div><small>Refunds approved</small><strong>{summary.refunds_approved ?? 0}</strong></div></article>
            </div>
            <section className="panel">
              <SectionTitle eyebrow="Observability" title="Recent log lines" right={<span className="count-pill">last {logs.length}</span>} />
              {logs.length === 0 ? <EmptyState icon="terminal" title="No logs" text="Log file abhi ban gaya to yahan lines dikhengi." /> : (
                <div className="log-list">
                  {logs.map((l, i) => (
                    <div className="log-row" key={`${l.time}-${i}`}>
                      <span className="log-time">{l.time || "—"}</span>
                      <span className={`log-event ${l.level === "ERROR" ? "error" : ""}`}>{l.event || "event"}</span>
                      <code>{JSON.stringify(l).slice(0, 180)}</code>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </>
        )}
      </div>
    </main>
  );
}

function ApprovalCard({ item, reason = "", busy = false, onReason, onDecide, compact = false }) {
  return (
    <article className="approval-card">
      <div className="approval-head">
        <span className="approval-icon"><Icon name="cash" size={19} /></span>
        <div><strong>Refund approval</strong><small>{item.thread_id?.slice(0, 10)}… · {item.tool}</small></div>
        <b>{money(item.amount)}</b>
      </div>
      <div className="approval-details">
        <div><small>Order</small><strong>{item.order_id || "—"}</strong></div>
        <div><small>SKU</small><strong>{item.sku || "—"}</strong></div>
        <div><small>Reason</small><strong>{item.reason || "—"}</strong></div>
      </div>
      {!compact && (
        <div className="approval-form">
          <input
            value={reason}
            onChange={(e) => onReason?.(e.target.value)}
            placeholder="Decision reason / manzoori ki wajah"
            disabled={busy}
          />
          <div className="approval-actions">
            <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => onDecide?.(item, true)}>
              <Icon name="check" size={15} /> Approve
            </button>
            <button className="btn btn-coral btn-sm" disabled={busy} onClick={() => onDecide?.(item, false)}>
              <Icon name="x" size={15} /> Reject
            </button>
          </div>
        </div>
      )}
    </article>
  );
}
