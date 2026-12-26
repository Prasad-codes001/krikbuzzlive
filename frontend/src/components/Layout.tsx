import React, { useEffect, useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { fetchHealth } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { HealthStatus } from "../types/krikbuzz";
import {
  BrandMark,
  IconActivity,
  IconList,
  IconLogOut,
  IconMessage,
  IconShield,
  IconSpark,
  IconTarget,
  IconTrophy,
  IconUser,
} from "./Icons";

export const Layout: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, isAuthenticated, isAdmin, logout } = useAuth();
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    let active = true;
    const check = async () => {
      const res = await fetchHealth();
      if (active) setHealth(res);
    };
    check();
    const timer = window.setInterval(check, 30000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  const matchPathMatch = location.pathname.match(/^\/matches\/([^/]+)/);
  const activeMatchId = matchPathMatch ? matchPathMatch[1] : null;
  const centreLink = activeMatchId ? `/matches/${activeMatchId}` : "/";

  return (
    <div className="app-shell">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="row-wrap" style={{ gap: 20 }}>
            <Link to="/" className="brand" aria-label="Krikbuzz Live home">
              <BrandMark size={22} />
              <span>
                Krikbuzz <span className="brand-accent">Live</span>
              </span>
            </Link>

            <nav className="nav-links" aria-label="Primary">
              <NavLink to="/" end className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}>
                <IconList size={15} />
                Matches
              </NavLink>
              {activeMatchId && (
                <NavLink
                  to={centreLink}
                  end
                  className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
                >
                  <IconActivity size={15} />
                  Centre
                </NavLink>
              )}
              <NavLink to="/predictions" className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}>
                <IconTarget size={15} />
                Predict
              </NavLink>
              <NavLink to="/leaderboard" className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}>
                <IconTrophy size={15} />
                Board
              </NavLink>
              <NavLink to="/chat" className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}>
                <IconMessage size={15} />
                Chat
              </NavLink>
              <NavLink
                to={activeMatchId ? `/matches/${activeMatchId}/ask` : "/ask"}
                className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
              >
                <IconSpark size={15} />
                Ask AI
              </NavLink>
              {isAdmin && (
                <NavLink
                  to="/admin"
                  className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
                >
                  <IconShield size={15} />
                  Admin
                </NavLink>
              )}
            </nav>
          </div>

          <div className="topbar-right">
            <span
              className="health-pill"
              title={health?.ok ? `API ${health.status}` : health?.error || "Checking API health"}
              role="status"
            >
              <span
                className={`status-dot ${
                  health === null ? "warn" : health.ok ? "ok" : "error"
                }`}
              />
              {health === null ? "API…" : health.ok ? "API Online" : "API Offline"}
            </span>

            {isAuthenticated && user ? (
              <>
                <Link to="/account" className="user-chip" title={user.email}>
                  <IconUser size={14} />
                  <span>{user.name}</span>
                  <span className={`role-badge ${user.role}`}>{user.role}</span>
                </Link>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="btn btn-ghost btn-sm"
                  aria-label="Sign out"
                >
                  <IconLogOut size={15} />
                  <span className="sr-only">Sign out</span>
                </button>
              </>
            ) : (
              <Link to="/login" className="btn btn-primary btn-sm">
                Sign in
              </Link>
            )}
          </div>
        </div>
      </header>

      <main className="main-content" id="main-content">
        {children}
      </main>

      <nav className="bottom-nav" aria-label="Mobile navigation">
        <NavLink to="/" end className={({ isActive }) => `bottom-nav-item${isActive ? " active" : ""}`}>
          <IconList size={18} />
          <span>Matches</span>
        </NavLink>
        <NavLink to="/predictions" className={({ isActive }) => `bottom-nav-item${isActive ? " active" : ""}`}>
          <IconTarget size={18} />
          <span>Predict</span>
        </NavLink>
        <NavLink to="/leaderboard" className={({ isActive }) => `bottom-nav-item${isActive ? " active" : ""}`}>
          <IconTrophy size={18} />
          <span>Board</span>
        </NavLink>
        <NavLink to="/chat" className={({ isActive }) => `bottom-nav-item${isActive ? " active" : ""}`}>
          <IconMessage size={18} />
          <span>Chat</span>
        </NavLink>
        <NavLink
          to={activeMatchId ? `/matches/${activeMatchId}/ask` : "/ask"}
          className={({ isActive }) => `bottom-nav-item${isActive ? " active" : ""}`}
        >
          <IconSpark size={18} />
          <span>AI</span>
        </NavLink>
      </nav>
    </div>
  );
};
