import React from "react";
import { Link, NavLink } from "react-router-dom";
import Icon from "./Icons.jsx";

export function Brand() {
  return (
    <Link to="/" className="brand" aria-label="QuickBasket home">
      <span className="brand-mark">
        <Icon name="basket" size={23} strokeWidth={2} />
      </span>
      <span className="brand-copy">
        <strong>QuickBasket</strong>
        <small>fresh support mart</small>
      </span>
    </Link>
  );
}

export function TopHeader() {
  return (
    <header className="topbar">
      <div className="topbar-inner">
        <Brand />
        <nav className="topnav" aria-label="Main navigation">
          <NavLink to="/" end className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}>
            <Icon name="chat" size={17} />
            Customer Care
          </NavLink>
          <NavLink to="/staff" className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}>
            <Icon name="lock" size={16} />
            Staff Portal
          </NavLink>
        </nav>
        <div className="open-pill">
          <span className="pulse-dot" />
          Support open 24/7
        </div>
      </div>
    </header>
  );
}

export function Footer() {
  return (
    <footer className="footer">
      <div className="footer-inner">
        <span>© 2026 QuickBasket · Fresh help, every hour.</span>
        <span>Made for SMIT BootCamp 8.0 · English + Roman Urdu</span>
      </div>
    </footer>
  );
}
