import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { jwtDecode } from "jwt-decode";
import { AuthUser } from "../types/krikbuzz";
import { ApiError, fetchCurrentUser, loginUser, signupUser, TOKEN_STORAGE_KEY, USER_STORAGE_KEY } from "../api/client";
import { normalizeUserRole } from "../api/normalizers";

interface JwtPayload {
  sub?: string;
  id?: string;
  userId?: string;
  user_id?: string;
  name?: string;
  username?: string;
  email?: string;
  role?: string;
  exp?: number;
}

interface AuthContextValue {
  token: string | null;
  user: AuthUser | null;
  isAuthenticated: boolean;
  isAdmin: boolean;
  login: (email: string, password: string) => Promise<void>;
  signup: (name: string, email: string, password: string) => Promise<{ autoLoggedIn: boolean; message?: string }>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function isTokenExpired(token: string): boolean {
  try {
    const decoded = jwtDecode<JwtPayload>(token);
    if (!decoded.exp) return false;
    return decoded.exp * 1000 <= Date.now();
  } catch {
    return false;
  }
}

function userFromToken(token: string, fallbackUser?: AuthUser): AuthUser {
  try {
    const decoded = jwtDecode<JwtPayload>(token);
    return {
      id: fallbackUser?.id || String(decoded.userId || decoded.user_id || decoded.id || decoded.sub || ""),
      name: fallbackUser?.name || decoded.name || decoded.username || decoded.email || decoded.sub || "Fan",
      email: fallbackUser?.email || decoded.email || (decoded.sub?.includes("@") ? decoded.sub : ""),
      role: fallbackUser
        ? normalizeUserRole(fallbackUser.role)
        : normalizeUserRole(decoded.role),
      raw: fallbackUser?.raw,
    };
  } catch {
    return (
      fallbackUser || {
        id: "",
        name: "Fan",
        email: "",
        role: "fan",
      }
    );
  }
}

function readStoredAuth(): { token: string | null; user: AuthUser | null } {
  const token = localStorage.getItem(TOKEN_STORAGE_KEY);
  if (!token || isTokenExpired(token)) {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    localStorage.removeItem(USER_STORAGE_KEY);
    return { token: null, user: null };
  }
  let storedUser: AuthUser | undefined;
  try {
    const raw = localStorage.getItem(USER_STORAGE_KEY);
    if (raw) storedUser = JSON.parse(raw) as AuthUser;
  } catch {
    storedUser = undefined;
  }
  return { token, user: userFromToken(token, storedUser) };
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const initial = useMemo(() => readStoredAuth(), []);
  const [token, setToken] = useState<string | null>(initial.token);
  const [user, setUser] = useState<AuthUser | null>(initial.user);

  const persistSession = useCallback((nextToken: string, apiUser?: AuthUser) => {
    const resolved = userFromToken(nextToken, apiUser);
    localStorage.setItem(TOKEN_STORAGE_KEY, nextToken);
    localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(resolved));
    setToken(nextToken);
    setUser(resolved);
  }, []);

  const logout = useCallback(() => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    localStorage.removeItem(USER_STORAGE_KEY);
    setToken(null);
    setUser(null);
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await loginUser({ email: email.trim(), password });
      if (!res.token) {
        throw new Error("Server did not return a JWT token.");
      }
      persistSession(res.token, res.user);
    },
    [persistSession]
  );

  const signup = useCallback(
    async (name: string, email: string, password: string) => {
      const res = await signupUser({ name: name.trim(), email: email.trim(), password });
      if (res.token) {
        persistSession(res.token, res.user);
        return { autoLoggedIn: true, message: res.message };
      }
      return { autoLoggedIn: false, message: res.message };
    },
    [persistSession]
  );

  // Reconcile the stored role/profile with the database-backed source of truth.
  useEffect(() => {
    if (!token) return;
    let active = true;
    const syncUser = () => {
      fetchCurrentUser()
        .then((apiUser) => {
          if (!active) return;
          persistSession(token, apiUser);
        })
        .catch((err) => {
          if (!active) return;
          if (err instanceof ApiError && err.status === 401) {
            logout();
          }
        });
    };
    syncUser();
    window.addEventListener("focus", syncUser);
    return () => {
      active = false;
      window.removeEventListener("focus", syncUser);
    };
  }, [token, persistSession, logout]);

  // Sync logout/login across tabs
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === TOKEN_STORAGE_KEY || e.key === USER_STORAGE_KEY) {
        const next = readStoredAuth();
        setToken(next.token);
        setUser(next.user);
      }
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  // Proactive expiry check
  useEffect(() => {
    if (!token) return;
    const id = window.setInterval(() => {
      if (isTokenExpired(token)) {
        logout();
      }
    }, 30000);
    return () => window.clearInterval(id);
  }, [token, logout]);

  const value = useMemo<AuthContextValue>(
    () => ({
      token,
      user,
      isAuthenticated: Boolean(token && user),
      isAdmin: Boolean(token && user?.role === "admin"),
      login,
      signup,
      logout,
    }),
    [token, user, login, signup, logout]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
