import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  fetchAdminUsers,
  fetchMatches,
  triggerSimulator,
  updateAdminUserRole,
} from "../api/client";
import { useAuth } from "../context/AuthContext";
import {
  IconActivity,
  IconAlert,
  IconCheck,
  IconPause,
  IconPlay,
  IconRefresh,
  IconSearch,
  IconShield,
  IconStep,
  IconUser,
} from "../components/Icons";
import { AdminUser, MatchSummary, SimulatorAction } from "../types/krikbuzz";
import { formatTime, matchStatusLabel } from "../utils/format";

interface SimLog {
  id: string;
  time: string;
  matchId: string;
  action: SimulatorAction;
  ok: boolean;
  message: string;
  payload?: unknown;
}

export const AdminPage: React.FC = () => {
  const { user: currentUser } = useAuth();
  const [matches, setMatches] = useState<MatchSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<SimulatorAction | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [logs, setLogs] = useState<SimLog[]>([]);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [usersLoading, setUsersLoading] = useState(true);
  const [usersError, setUsersError] = useState<string | null>(null);
  const [userQuery, setUserQuery] = useState("");
  const [roleBusyId, setRoleBusyId] = useState<string | null>(null);
  const [userSuccess, setUserSuccess] = useState<string | null>(null);

  const loadMatches = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await fetchMatches();
      setMatches(list);
      setSelectedId((prev) => prev || list[0]?.id || "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to fetch matches.");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadUsers = useCallback(async () => {
    setUsersLoading(true);
    setUsersError(null);
    try {
      const list = await fetchAdminUsers();
      setUsers(list);
    } catch (err) {
      setUsersError(err instanceof Error ? err.message : "Failed to load users.");
    } finally {
      setUsersLoading(false);
    }
  }, []);

  useEffect(() => {
    loadMatches();
    loadUsers();
  }, [loadMatches, loadUsers]);

  const filteredUsers = useMemo(() => {
    const term = userQuery.trim().toLowerCase();
    if (!term) return users;
    return users.filter(
      (u) =>
        u.name.toLowerCase().includes(term) ||
        u.email.toLowerCase().includes(term) ||
        u.role.toLowerCase().includes(term)
    );
  }, [users, userQuery]);

  const adminCount = useMemo(() => users.filter((u) => u.role === "admin").length, [users]);

  const handleRoleChange = async (target: AdminUser, nextRole: "admin" | "fan") => {
    if (roleBusyId) return;
    const actionLabel = nextRole === "admin" ? "Promote" : "Demote";
    const confirmed = window.confirm(
      `${actionLabel} ${target.name} (${target.email}) ${nextRole === "admin" ? "to admin" : "to fan"}?`
    );
    if (!confirmed) return;
    setRoleBusyId(target.id);
    setUsersError(null);
    setUserSuccess(null);
    try {
      const res = await updateAdminUserRole(target.id, nextRole);
      setUserSuccess(res.message);
      await loadUsers();
    } catch (err) {
      setUsersError(err instanceof Error ? err.message : "Failed to update user role.");
    } finally {
      setRoleBusyId(null);
    }
  };

  const activeMatch = matches.find((m) => m.id === selectedId) || null;

  const runAction = async (action: SimulatorAction) => {
    if (!selectedId || busyAction) return;
    setBusyAction(action);
    setError(null);
    try {
      const res = await triggerSimulator(selectedId, action);
      setLogs((prev) => [
        {
          id: `${Date.now()}`,
          time: new Date().toISOString(),
          matchId: selectedId,
          action,
          ok: true,
          message: res.message,
          payload: res.data,
        },
        ...prev.slice(0, 19),
      ]);
      await loadMatches();
    } catch (err) {
      const msg = err instanceof Error ? err.message : `Failed to trigger "${action}"`;
      setError(msg);
      setLogs((prev) => [
        {
          id: `${Date.now()}`,
          time: new Date().toISOString(),
          matchId: selectedId,
          action,
          ok: false,
          message: msg,
        },
        ...prev.slice(0, 19),
      ]);
    } finally {
      setBusyAction(null);
    }
  };

  return (
    <div className="stack-md">
      <div className="page-header" style={{ marginBottom: 4 }}>
        <div>
          <h1 className="page-title row-wrap" style={{ gap: 8 }}>
            <IconShield size={20} className="text-green" />
            Admin Simulator Console
          </h1>
          <p className="page-subtitle">
            Control match simulation via <code className="mono">POST /api/matches/:id/simulate</code>.
          </p>
        </div>
        <button type="button" className="btn btn-sm" onClick={loadMatches} disabled={loading}>
          <IconRefresh size={14} />
          Refresh matches
        </button>
      </div>

      {error && (
        <div className="alert alert-error" role="alert">
          <IconAlert size={15} />
          <div className="alert-content">{error}</div>
        </div>
      )}

      <div className="admin-grid">
        <div className="panel">
          <div className="panel-header">
            <h2 className="panel-title">Simulator Controls</h2>
            {activeMatch && (
              <span
                className={`badge ${
                  activeMatch.status === "live"
                    ? "badge-live"
                    : activeMatch.status === "paused"
                      ? "badge-paused"
                      : activeMatch.status === "completed"
                        ? "badge-completed"
                        : "badge-upcoming"
                }`}
              >
                {matchStatusLabel(activeMatch.status)}
              </span>
            )}
          </div>

          <div className="panel-body stack-md">
            <div className="field">
              <label htmlFor="admin-match-select" className="field-label">
                Target match
              </label>
              <select
                id="admin-match-select"
                className="select"
                value={selectedId}
                onChange={(e) => setSelectedId(e.target.value)}
                disabled={loading || matches.length === 0}
              >
                {matches.length === 0 ? (
                  <option value="">No matches returned</option>
                ) : (
                  matches.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.title} — {matchStatusLabel(m.status)}
                    </option>
                  ))
                )}
              </select>
            </div>

            {activeMatch && (
              <div className="alert">
                <IconActivity size={15} />
                <div className="alert-content">
                  <strong>{activeMatch.title}</strong>
                  <div className="text-xs text-muted">
                    ID: <code className="mono">{activeMatch.id}</code>
                    {activeMatch.overs ? ` · Overs: ${activeMatch.overs}` : ""}
                    {activeMatch.scoreText ? ` · Score: ${activeMatch.scoreText}` : ""}
                  </div>
                </div>
                <Link
                  to={`/matches/${encodeURIComponent(activeMatch.id)}`}
                  className="btn btn-sm"
                >
                  Open
                </Link>
              </div>
            )}

            <div className="control-grid">
              <button
                type="button"
                className="btn btn-primary"
                disabled={!selectedId || busyAction !== null}
                onClick={() => runAction("start")}
              >
                <IconPlay size={14} />
                {busyAction === "start" ? "Starting…" : "Start"}
              </button>
              <button
                type="button"
                className="btn"
                disabled={!selectedId || busyAction !== null}
                onClick={() => runAction("resume")}
              >
                <IconPlay size={14} />
                {busyAction === "resume" ? "Resuming…" : "Resume"}
              </button>
              <button
                type="button"
                className="btn"
                disabled={!selectedId || busyAction !== null}
                onClick={() => runAction("pause")}
              >
                <IconPause size={14} />
                {busyAction === "pause" ? "Pausing…" : "Pause"}
              </button>
              <button
                type="button"
                className="btn"
                disabled={!selectedId || busyAction !== null}
                onClick={() => runAction("step")}
              >
                <IconStep size={14} />
                {busyAction === "step" ? "Stepping…" : "Step / Next ball"}
              </button>
            </div>

            <p className="text-xs text-muted" style={{ margin: 0 }}>
              Note: Each control sends <code>{"{ action }"}</code> directly to the backend. If the backend only supports a subset of actions, its response error is shown verbatim in the feedback log.
            </p>
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h2 className="panel-title">Command Feedback Log</h2>
            {logs.length > 0 && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setLogs([])}
              >
                Clear
              </button>
            )}
          </div>
          <div className="panel-body">
            {logs.length === 0 ? (
              <p className="text-xs text-muted" style={{ margin: 0 }}>
                No simulator commands sent in this session yet.
              </p>
            ) : (
              <div className="stack-sm">
                {logs.map((entry) => (
                  <div
                    key={entry.id}
                    className={`alert ${entry.ok ? "alert-success" : "alert-error"}`}
                    style={{ flexDirection: "column", gap: 4 }}
                  >
                    <div className="row-between" style={{ width: "100%" }}>
                      <span className="row-wrap" style={{ gap: 6, fontWeight: 600 }}>
                        {entry.ok ? <IconCheck size={13} /> : <IconAlert size={13} />}
                        <span className="mono">{entry.action.toUpperCase()}</span>
                        <span className="text-xs" style={{ fontWeight: 400 }}>
                          ({entry.matchId})
                        </span>
                      </span>
                      <span className="mono text-xs">{formatTime(entry.time)}</span>
                    </div>
                    <div className="text-xs">{entry.message}</div>
                    {entry.payload !== undefined && (
                      <pre className="log-pre" style={{ width: "100%", marginTop: 4 }}>
                        {JSON.stringify(entry.payload, null, 2)}
                      </pre>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      <section className="panel">
        <div className="panel-header" style={{ gap: 12, flexWrap: "wrap" }}>
          <div>
            <h2 className="panel-title row-wrap" style={{ gap: 7 }}>
              <IconUser size={16} /> User Management
            </h2>
            <p className="text-muted text-xs" style={{ margin: "4px 0 0" }}>
              Promote fans to admin or demote admins. Role changes apply immediately on the next request.
            </p>
          </div>
          <button
            type="button"
            className="btn btn-sm"
            onClick={loadUsers}
            disabled={usersLoading || Boolean(roleBusyId)}
          >
            <IconRefresh size={14} /> {usersLoading ? "Loading..." : "Refresh users"}
          </button>
        </div>
        <div className="panel-body stack-md">
          <div style={{ position: "relative", maxWidth: 420 }}>
            <span
              style={{
                position: "absolute",
                left: 12,
                top: "50%",
                transform: "translateY(-50%)",
                opacity: 0.6,
              }}
            >
              <IconSearch size={15} />
            </span>
            <input
              className="input"
              style={{ paddingLeft: 36 }}
              placeholder="Search users by name or email..."
              value={userQuery}
              onChange={(e) => setUserQuery(e.target.value)}
              aria-label="Search users"
            />
          </div>

          {usersError && (
            <div className="alert alert-error" role="alert">
              <IconAlert size={15} />
              <div className="alert-content">{usersError}</div>
            </div>
          )}
          {userSuccess && (
            <div className="alert alert-success" role="status">
              <IconCheck size={15} />
              <div className="alert-content">{userSuccess}</div>
            </div>
          )}

          {usersLoading ? (
            <p className="text-sm text-muted" style={{ margin: 0 }}>
              Loading users...
            </p>
          ) : filteredUsers.length === 0 ? (
            <p className="text-sm text-muted" style={{ margin: 0 }}>
              No users match this search.
            </p>
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>User</th>
                    <th>Email</th>
                    <th>Role</th>
                    <th>Joined</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredUsers.map((u) => {
                    const isSelf = u.id === currentUser?.id;
                    const isLastAdmin = u.role === "admin" && adminCount <= 1;
                    const demoteDisabled = roleBusyId !== null || isSelf || isLastAdmin;
                    return (
                      <tr key={u.id}>
                        <td>
                          <span className="row-wrap" style={{ gap: 6 }}>
                            <strong>{u.name}</strong>
                            {isSelf && <span className="badge badge-green">You</span>}
                          </span>
                        </td>
                        <td>{u.email}</td>
                        <td>
                          <span className={`badge ${u.role === "admin" ? "badge-green" : ""}`}>
                            {u.role}
                          </span>
                        </td>
                        <td className="text-muted text-xs">
                          {u.createdAt ? formatTime(u.createdAt) : "—"}
                        </td>
                        <td>
                          {u.role === "admin" ? (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              disabled={demoteDisabled}
                              title={
                                isSelf
                                  ? "You cannot demote your own admin account"
                                  : isLastAdmin
                                    ? "Cannot demote the last admin account"
                                    : "Demote to fan"
                              }
                              onClick={() => handleRoleChange(u, "fan")}
                            >
                              {roleBusyId === u.id ? "Updating..." : "Demote to fan"}
                            </button>
                          ) : (
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              disabled={roleBusyId !== null}
                              onClick={() => handleRoleChange(u, "admin")}
                            >
                              {roleBusyId === u.id ? "Updating..." : "Promote to admin"}
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>
    </div>
  );
};
