import React, { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { BrandMark, IconAlert, IconCheck } from "../components/Icons";
import { useAuth } from "../context/AuthContext";

interface AuthPageProps {
  mode: "login" | "signup";
}

export const AuthPage: React.FC<AuthPageProps> = ({ mode }) => {
  const isSignup = mode === "signup";
  const navigate = useNavigate();
  const location = useLocation();
  const { isAuthenticated, login, signup } = useAuth();

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const from = (location.state as { from?: string } | null)?.from || "/";

  useEffect(() => {
    if (isAuthenticated) {
      navigate(from, { replace: true });
    }
  }, [isAuthenticated, from, navigate]);

  useEffect(() => {
    setError(null);
    setSuccess(null);
  }, [mode]);

  const validate = (): string | null => {
    if (isSignup && name.trim().length < 2) {
      return "Please enter your name (at least 2 characters).";
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      return "Please enter a valid email address.";
    }
    if (password.length < 6) {
      return "Password must be at least 6 characters.";
    }
    return null;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);

    const validationError = validate();
    if (validationError) {
      setError(validationError);
      return;
    }

    setSubmitting(true);
    try {
      if (isSignup) {
        const res = await signup(name, email, password);
        if (res.autoLoggedIn) {
          navigate(from, { replace: true });
        } else {
          setSuccess(res.message || "Account created. You can sign in now.");
          setTimeout(() => navigate("/login"), 1100);
        }
      } else {
        await login(email, password);
        navigate(from, { replace: true });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="row-wrap" style={{ gap: 8, marginBottom: 16 }}>
          <BrandMark size={24} />
          <span style={{ fontWeight: 700, fontSize: 15 }}>
            Krikbuzz <span className="brand-accent">Live</span>
          </span>
        </div>

        <h1 className="auth-title">{isSignup ? "Create fan account" : "Sign in"}</h1>
        <p className="auth-sub">
          {isSignup
            ? "Join live over predictions, climb match leaderboards, and chat with fans."
            : "Access your predictions, leaderboard standing, and match chat."}
        </p>

        <form onSubmit={handleSubmit} className="auth-form" noValidate>
          {error && (
            <div className="alert alert-error" role="alert">
              <IconAlert size={15} />
              <div className="alert-content">{error}</div>
            </div>
          )}

          {success && (
            <div className="alert alert-success" role="status">
              <IconCheck size={15} />
              <div className="alert-content">{success}</div>
            </div>
          )}

          {isSignup && (
            <div className="field">
              <label htmlFor="auth-name" className="field-label">
                Display name
              </label>
              <input
                id="auth-name"
                type="text"
                autoComplete="name"
                className="input"
                placeholder="Aarav Sharma"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
              />
            </div>
          )}

          <div className="field">
            <label htmlFor="auth-email" className="field-label">
              Email address
            </label>
            <input
              id="auth-email"
              type="email"
              autoComplete="email"
              className="input"
              placeholder="fan@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </div>

          <div className="field">
            <div className="row-between">
              <label htmlFor="auth-password" className="field-label">
                Password
              </label>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                style={{ padding: "2px 6px", fontSize: 11.5 }}
                onClick={() => setShowPassword((v) => !v)}
                aria-label={showPassword ? "Hide password" : "Show password"}
              >
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>
            <input
              id="auth-password"
              type={showPassword ? "text" : "password"}
              autoComplete={isSignup ? "new-password" : "current-password"}
              className="input"
              placeholder="Minimum 6 characters"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>

          <button type="submit" className="btn btn-primary btn-block" disabled={submitting} style={{ marginTop: 4 }}>
            {submitting
              ? isSignup
                ? "Creating account…"
                : "Signing in…"
              : isSignup
                ? "Create account"
                : "Sign in"}
          </button>
        </form>

        <div className="auth-footer">
          {isSignup ? (
            <>
              Already have an account? <Link to="/login">Sign in</Link>
            </>
          ) : (
            <>
              New to Krikbuzz Live? <Link to="/signup">Create an account</Link>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
