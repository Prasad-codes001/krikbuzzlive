import React, { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, postChatMessage } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { ChatMessage, StreamStatus } from "../types/krikbuzz";
import { formatTime } from "../utils/format";
import { IconAlert, IconMessage, IconSend } from "./Icons";

interface FanChatPanelProps {
  matchId: string;
  liveMessages: ChatMessage[];
  streamStatus: StreamStatus;
  tall?: boolean;
}

export const FanChatPanel: React.FC<FanChatPanelProps> = ({
  matchId,
  liveMessages,
  streamStatus,
  tall = false,
}) => {
  const { isAuthenticated, user } = useAuth();
  const [postedMessages, setPostedMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorKind, setErrorKind] = useState<"error" | "warn">("error");
  const [cooldown, setCooldown] = useState(0);
  const endRef = useRef<HTMLDivElement | null>(null);

  // Merge WS messages + server-acknowledged posted messages without duplicates
  const allMessages = React.useMemo(() => {
    const map = new Map<string, ChatMessage>();
    for (const m of liveMessages) map.set(m.id, m);
    for (const m of postedMessages) {
      if (!map.has(m.id)) map.set(m.id, m);
    }
    return Array.from(map.values()).sort(
      (a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime()
    );
  }, [liveMessages, postedMessages]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [allMessages.length]);

  useEffect(() => {
    if (cooldown <= 0) return;
    const id = window.setInterval(() => {
      setCooldown((c) => Math.max(0, c - 1));
    }, 1000);
    return () => window.clearInterval(id);
  }, [cooldown]);

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    const text = draft.trim();
    if (!text || sending || cooldown > 0) return;

    setSending(true);
    setError(null);
    try {
      const res = await postChatMessage(matchId, text, user);
      if (res.message) {
        setPostedMessages((prev) =>
          prev.some((m) => m.id === res.message!.id) ? prev : [...prev, res.message!]
        );
      }
      // Clear draft only after server confirms acceptance — never fake delivery
      setDraft("");
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 429) {
          const wait = err.retryAfterSeconds && err.retryAfterSeconds > 0 ? Math.ceil(err.retryAfterSeconds) : 5;
          setCooldown(wait);
          setErrorKind("warn");
          setError(`Rate limit reached. Wait ${wait}s before posting again. ${err.message}`);
        } else if (err.status === 400 || err.status === 403 || err.status === 422) {
          setErrorKind("error");
          setError(err.message);
        } else if (err.status === 401) {
          setErrorKind("error");
          setError("Please sign in to post in fan chat.");
        } else if (err.status === 503) {
          setErrorKind("warn");
          setError(`${err.message} Your draft was kept so you can retry.`);
        } else {
          setErrorKind("error");
          setError(err.message);
        }
      } else {
        setErrorKind("error");
        setError(err instanceof Error ? err.message : "Failed to send message.");
      }
    } finally {
      setSending(false);
    }
  };

  return (
    <div className={`stream-panel${tall ? " rail-height" : ""}`}>
      <div className="panel-header">
        <span className="panel-title">
          <IconMessage size={14} className="text-green" />
          Fan Chat
        </span>
        <span className="ws-indicator" style={{ fontSize: 10.5 }}>
          <span
            className={`status-dot ${
              streamStatus === "live"
                ? "live"
                : streamStatus === "connecting" || streamStatus === "reconnecting"
                  ? "warn"
                  : "error"
            }`}
          />
          {streamStatus === "live" ? "Live" : streamStatus}
        </span>
      </div>

      <div className="stream-messages" aria-live="polite">
        {allMessages.length === 0 ? (
          <div className="state-box" style={{ flex: 1 }}>
            <div className="state-icon">
              <IconMessage size={16} />
            </div>
            <h3 className="state-title">Quiet stands so far</h3>
            <p className="state-desc">
              Messages accepted by the backend appear here in real time.
            </p>
          </div>
        ) : (
          allMessages.map((m) => (
            <div key={m.id} className={`chat-msg${m.isSelf ? " self" : ""}`}>
              <div className="chat-msg-head">
                <span className="chat-msg-user">
                  {m.username}
                  {m.isSelf ? " (you)" : ""}
                </span>
                <span className="chat-msg-time">{formatTime(m.timestamp)}</span>
              </div>
              <div className="chat-msg-text">{m.message}</div>
            </div>
          ))
        )}
        <div ref={endRef} />
      </div>

      <div className="stream-composer">
        {(streamStatus === "reconnecting" || streamStatus === "disconnected" || streamStatus === "error") && (
          <div className="alert alert-warn" role="status">
            <IconAlert size={14} />
            <div className="alert-content">
              Live chat stream is {streamStatus}. Incoming messages may be delayed.
            </div>
          </div>
        )}

        {error && (
          <div className={`alert ${errorKind === "warn" ? "alert-warn" : "alert-error"}`} role="alert">
            <IconAlert size={14} />
            <div className="alert-content">{error}</div>
          </div>
        )}

        {!isAuthenticated ? (
          <div className="text-xs text-secondary" style={{ textAlign: "center", padding: "4px 0" }}>
            <Link to="/login" className="text-green" style={{ fontWeight: 600 }}>
              Sign in
            </Link>{" "}
            to join match discussion.
          </div>
        ) : (
          <form onSubmit={handleSend} className="composer-row">
            <label htmlFor={`chat-input-${matchId}`} className="sr-only">
              Chat message
            </label>
            <input
              id={`chat-input-${matchId}`}
              className="input"
              placeholder={cooldown > 0 ? `Slow mode: wait ${cooldown}s…` : "Discuss the match…"}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              disabled={sending || cooldown > 0}
              maxLength={400}
            />
            <button
              type="submit"
              className="btn btn-primary"
              disabled={!draft.trim() || sending || cooldown > 0}
              aria-label="Send message"
            >
              {sending ? <span className="spinner" style={{ width: 14, height: 14 }} /> : cooldown > 0 ? `${cooldown}s` : <IconSend size={15} />}
            </button>
          </form>
        )}
        {isAuthenticated && draft.length >= 300 && (
          <div className="mono text-xs text-muted" style={{ textAlign: "right" }}>
            {draft.length}/400
          </div>
        )}
      </div>
    </div>
  );
};
