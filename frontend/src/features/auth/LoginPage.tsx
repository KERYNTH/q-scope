import { useState, type FormEvent } from "react";
import { Navigate, useLocation } from "react-router";
import { ApiError } from "../../api/client";
import { Alert } from "../../components/ui/Alert";
import { useAuth } from "./authContext";

function loginMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 429) {
      return "Too many attempts. Wait a few minutes, then try again.";
    }
    if (error.status === 401) return "Email or password is incorrect.";
    return error.message;
  }
  return "The server could not be reached. Try again in a moment.";
}

export function LoginPage() {
  const { user, expired, signIn } = useAuth();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (user) {
    const from = (location.state as { from?: string } | null)?.from;
    return <Navigate to={from ?? "/datasets"} replace />;
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signIn(email.trim(), password);
    } catch (caught) {
      setError(loginMessage(caught));
      setBusy(false);
    }
  }

  return (
    <div className="center-page">
      <form className="card" style={{ width: 380 }} onSubmit={onSubmit}>
        <h1>Sign in to Q-Scope</h1>
        <p className="muted">Use the account your administrator created.</p>
        {expired && !error && (
          <Alert tone="warn">Your session ended. Please sign in again.</Alert>
        )}
        {error && <Alert tone="error">{error}</Alert>}
        <div className="field">
          <label htmlFor="email">Email</label>
          <input
            id="email"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        <button className="btn btn-primary" type="submit" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </div>
  );
}
