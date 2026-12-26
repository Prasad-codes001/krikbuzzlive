import React from "react";
import { Link } from "react-router-dom";
import { FanChatPanel } from "../components/FanChatPanel";
import { IconAlert, IconArrowLeft, IconMessage, IconRefresh } from "../components/Icons";
import { useAuth } from "../context/AuthContext";
import { useMatchesCatalog } from "../hooks/useMatchesCatalog";
import { useMatchStream } from "../hooks/useMatchStream";

export const FanChatPage: React.FC = () => {
  const { user } = useAuth();
  const { matches, selectedId, setSelectedId, loading, error, reload } = useMatchesCatalog();

  const stream = useMatchStream({
    matchId: selectedId,
    currentUser: user,
    enabled: Boolean(selectedId),
  });

  return (
    <div className="stack-md">
      <div className="page-header" style={{ marginBottom: 4 }}>
        <div>
          <h1 className="page-title row-wrap" style={{ gap: 8 }}>
            <IconMessage size={20} className="text-green" />
            Fan Chat
          </h1>
          <p className="page-subtitle">
            Real-time match discussion with server moderation and rate-limit handling.
          </p>
        </div>

        <div className="row-wrap">
          {matches.length > 0 && (
            <>
              <label htmlFor="chat-match-select" className="sr-only">
                Select match
              </label>
              <select
                id="chat-match-select"
                className="select"
                style={{ width: "auto", minWidth: 220 }}
                value={selectedId}
                onChange={(e) => setSelectedId(e.target.value)}
              >
                {matches.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.title} ({m.status})
                  </option>
                ))}
              </select>
            </>
          )}
          <button type="button" className="btn btn-sm" onClick={reload} disabled={loading}>
            <IconRefresh size={14} />
            Refresh
          </button>
          {selectedId && (
            <Link to={`/matches/${encodeURIComponent(selectedId)}`} className="btn btn-sm">
              <IconArrowLeft size={14} />
              Match Centre
            </Link>
          )}
        </div>
      </div>

      {error && (
        <div className="alert alert-warn" role="status">
          <IconAlert size={15} />
          <div className="alert-content">
            <strong>Backend offline.</strong> {error} Chat posts to{" "}
            <code className="mono">POST /api/matches/:id/chat</code> and listens on{" "}
            <code className="mono">WS /ws</code>.
          </div>
        </div>
      )}

      <div className="panel">
        <FanChatPanel
          matchId={selectedId || "pending"}
          liveMessages={stream.liveChat}
          streamStatus={selectedId ? stream.streamStatus : "disconnected"}
          tall
        />
      </div>
    </div>
  );
};
