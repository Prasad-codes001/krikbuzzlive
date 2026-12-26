import React, { useEffect, useState } from "react";
import {
  BrowserPushSubscription,
  deleteBrowserPushSubscription,
  fetchBrowserPushSubscription,
  fetchPushPublicKey,
  saveBrowserPushSubscription,
} from "../api/client";
import { useAuth } from "../context/AuthContext";

function decodeApplicationServerKey(value: string): Uint8Array {
  const normalized = value.replace(/-/g, "+").replace(/_/g, "/");
  const padded = normalized + "=".repeat((4 - (normalized.length % 4)) % 4);
  return Uint8Array.from(window.atob(padded), (character) => character.charCodeAt(0));
}

function toRequestBody(matchId: string, subscription: PushSubscription): BrowserPushSubscription {
  const json = subscription.toJSON();
  if (!json.endpoint || !json.keys?.p256dh || !json.keys.auth) {
    throw new Error("The browser returned an incomplete push subscription.");
  }
  return {
    matchId,
    endpoint: json.endpoint,
    keys: { p256dh: json.keys.p256dh, auth: json.keys.auth },
  };
}

export const WicketPushButton: React.FC<{ matchId: string }> = ({ matchId }) => {
  const { isAuthenticated } = useAuth();
  const [supported, setSupported] = useState(false);
  const [subscribed, setSubscribed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    let active = true;
    const checkSubscription = async () => {
      const available =
        "Notification" in window &&
        "serviceWorker" in navigator &&
        "PushManager" in window;
      if (!active) return;
      setSupported(available);
      if (!available) return;
      try {
        const registration = await navigator.serviceWorker.getRegistration();
        if (!registration) return;
        const [subscription, saved] = await Promise.all([
          registration.pushManager.getSubscription(),
          isAuthenticated ? fetchBrowserPushSubscription(matchId) : Promise.resolve(false),
        ]);
        if (active) setSubscribed(Boolean(subscription && saved));
      } catch {
        if (active) setMessage("Push notifications are not available in this browser context.");
      }
    };
    checkSubscription();
    return () => {
      active = false;
    };
  }, [isAuthenticated, matchId]);

  const toggleSubscription = async () => {
    if (!isAuthenticated) {
      setMessage("Sign in to enable wicket alerts.");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      const registration = await navigator.serviceWorker.ready;
      const current = await registration.pushManager.getSubscription();
      if (current && subscribed) {
        await deleteBrowserPushSubscription(toRequestBody(matchId, current));
        setSubscribed(false);
        setMessage("Wicket alerts disabled.");
        return;
      }

      const config = await fetchPushPublicKey();
      if (!config.enabled || !config.publicKey) {
        setMessage("Wicket alerts are not configured by this server.");
        return;
      }
      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        setMessage(permission === "denied" ? "Allow notifications in browser settings to receive wicket alerts." : "Notification permission was not granted.");
        return;
      }
      const createdSubscription = !current;
      const subscription = current || await registration.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: decodeApplicationServerKey(config.publicKey) as BufferSource,
        });
      try {
        await saveBrowserPushSubscription(toRequestBody(matchId, subscription));
      } catch (error) {
        if (createdSubscription) await subscription.unsubscribe();
        throw error;
      }
      setSubscribed(true);
      setMessage("Wicket alerts enabled for this browser.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not update push notification settings.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="row-wrap" style={{ gap: 6 }}>
      <button
        type="button"
        className="btn btn-sm"
        onClick={toggleSubscription}
        disabled={!supported || busy}
        aria-pressed={subscribed}
        title={!supported ? "Browser push is not supported here" : undefined}
      >
        {busy ? "Updating…" : subscribed ? "Disable wicket alerts" : "Enable wicket alerts"}
      </button>
      {message && <span className="text-xs text-muted" role="status">{message}</span>}
    </div>
  );
};
