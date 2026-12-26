import React from "react";
import { Link, useNavigate } from "react-router-dom";
import { jwtDecode } from "jwt-decode";
import { IconLogOut, IconShield, IconTarget, IconTrophy, IconUser } from "../components/Icons";
import { useAuth } from "../context/AuthContext";
import { formatDateTime } from "../utils/format";

export const AccountPage: React.FC = () => {
  const { user, token, isAdmin, logout } = useAuth();
  const navigate = useNavigate();

  let expText = "No expiry claim in token";
  if (token) {
    try {
      const decoded = jwtDecode<{ exp?: number }>(token);
      if (decoded.exp) {
        expText = formatDateTime(new Date(decoded.exp * 1000).toISOString());
      }
    } catch {
      expText = "Unable to decode expiry";
    }
  }

  return (
    <div className="stack-md">
      <div className="page-header" style={{ marginBottom: 4 }}>
        <div>
          <h1 className="page-title row-wrap" style={{ gap: 8 }}>
            <IconUser size={20} className="text-green" />
            Account & Session
          </h1>
          <p className="page-subtitle">JWT session metadata and role-based access status.</p>
        </div>
        <button
          type="button"
          className="btn btn-danger btn-sm"
          onClick={() => {
            logout();
            navigate("/login");
          }}
        >
          <IconLogOut size={14} />
          Sign out
        </button>
      </div>

      <div className="panel">
        <div className="panel-header">
          <h2 className="panel-title">Signed-in Profile</h2>
          <span className={`role-badge ${user?.role || "fan"}`}>{user?.role || "fan"}</span>
        </div>
        <div className="details-grid">
          <div className="detail-cell">
            <div className="detail-label">Name</div>
            <div className="detail-value">{user?.name || "—"}</div>
          </div>
          <div className="detail-cell">
            <div className="detail-label">Email</div>
            <div className="detail-value">{user?.email || "—"}</div>
          </div>
          <div className="detail-cell">
            <div className="detail-label">User ID</div>
            <div className="detail-value mono">{user?.id || "—"}</div>
          </div>
          <div className="detail-cell">
            <div className="detail-label">Session Expires</div>
            <div className="detail-value mono">{expText}</div>
          </div>
        </div>
      </div>

      <div className="panel">
        <div className="panel-header">
          <h2 className="panel-title">Quick Access</h2>
        </div>
        <div className="panel-body row-wrap">
          <Link to="/predictions" className="btn btn-sm">
            <IconTarget size={14} />
            Over Predictions
          </Link>
          <Link to="/leaderboard" className="btn btn-sm">
            <IconTrophy size={14} />
            Leaderboard
          </Link>
          {isAdmin && (
            <Link to="/admin" className="btn btn-primary btn-sm">
              <IconShield size={14} />
              Admin Simulator
            </Link>
          )}
        </div>
      </div>
    </div>
  );
};
