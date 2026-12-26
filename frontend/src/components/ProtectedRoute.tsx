import React from "react";
import { Link, Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { IconLock } from "./Icons";

interface ProtectedRouteProps {
  children: React.ReactElement;
  requireAdmin?: boolean;
}

export const ProtectedRoute: React.FC<ProtectedRouteProps> = ({
  children,
  requireAdmin = false,
}) => {
  const { isAuthenticated, isAdmin, user } = useAuth();
  const location = useLocation();

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }

  if (requireAdmin && !isAdmin) {
    return (
      <div className="panel" style={{ maxWidth: 520, margin: "40px auto" }}>
        <div className="state-box">
          <div className="state-icon">
            <IconLock size={18} />
          </div>
          <h2 className="state-title">Admin access required</h2>
          <p className="state-desc">
            Your account ({user?.name || "fan"}) does not have the <code>admin</code> role.
            Simulator controls are restricted to authorized admins.
          </p>
          <Link to="/" className="btn btn-sm">
            Back to Matches
          </Link>
        </div>
      </div>
    );
  }

  return children;
};
