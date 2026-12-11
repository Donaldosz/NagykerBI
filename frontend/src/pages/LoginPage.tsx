// Login. After it the user returns to the page they were on when the session ended (only a path on
// this site is accepted: safeReturnPath).
import { useEffect, useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";

import { ApiError } from "../api/client";
import { safeReturnPath, useAuth } from "../auth";
import { T, errorText } from "../strings";

type LoginState = { from?: unknown } | null;

export function LoginPage() {
  const { status, user, ended, login } = useAuth();
  const navigate = useNavigate();
  const state = useLocation().state as LoginState;
  const target = safeReturnPath(state?.from);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { document.title = T.pageTitle(T.login.title); }, []);

  if (status === "ready" && user) {
    return <Navigate to={user.must_change_password ? "/jelszo" : target} replace state={{ from: target }} />;
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const me = await login(username.trim(), password);
      setPassword("");
      navigate(me.must_change_password ? "/jelszo" : target, { replace: true, state: { from: target } });
    } catch (cause) {
      setError(errorText(cause instanceof ApiError ? cause.code : "error"));
      setPassword("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="gate">
      <form className="gate-form" onSubmit={submit} noValidate>
        <p className="gate-app">{T.appName}</p>
        <h1>{T.login.title}</h1>
        {ended && <p className="notice" role="status">{ended === "expired" ? T.login.expired : T.login.loggedOut}</p>}
        {error && <p className="notice notice-error" role="alert">{error}</p>}
        <label>
          {T.login.username}
          <input name="username" autoComplete="username" autoFocus required value={username}
                 onChange={(e) => setUsername(e.target.value)} />
        </label>
        <label>
          {T.login.password}
          <input name="password" type="password" autoComplete="current-password" required value={password}
                 onChange={(e) => setPassword(e.target.value)} />
        </label>
        <button type="submit" className="button" disabled={busy || !username || !password}>{T.login.submit}</button>
      </form>
    </main>
  );
}
