// Password change: forced after a temporary password, or by choice from the top bar. The API ends
// every other session of the user and keeps this one.
import { useEffect, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { ApiError } from "../api/client";
import { safeReturnPath, useAuth } from "../auth";
import { PASSWORD_MIN } from "../config";
import { T, errorText } from "../strings";

export function PasswordPage() {
  const { user, changePassword } = useAuth();
  const navigate = useNavigate();
  const target = safeReturnPath((useLocation().state as { from?: unknown } | null)?.from);
  const forced = !!user?.must_change_password;
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { document.title = T.pageTitle(T.password.title); }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if ([...next].length < PASSWORD_MIN) return setError(T.password.tooShort(PASSWORD_MIN));
    if (next !== again) return setError(T.password.mismatch);
    setBusy(true);
    setError(null);
    try {
      await changePassword(current, next);
      navigate(target === "/jelszo" ? "/" : target, { replace: true, state: { passwordChanged: true } });
    } catch (cause) {
      setError(errorText(cause instanceof ApiError ? cause.code : "error"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="gate">
      <form className="gate-form" onSubmit={submit} noValidate>
        <p className="gate-app">{T.appName}</p>
        <h1>{T.password.title}</h1>
        {forced && <p className="notice" role="status">{T.password.forced}</p>}
        {error && <p className="notice notice-error" role="alert">{error}</p>}
        <input type="text" name="username" autoComplete="username" value={user?.username ?? ""} readOnly hidden />
        <label>
          {T.password.current}
          <input type="password" autoComplete="current-password" required autoFocus value={current}
                 onChange={(e) => setCurrent(e.target.value)} />
        </label>
        <label>
          {T.password.next}
          <input type="password" autoComplete="new-password" required value={next} aria-describedby="password-hint"
                 onChange={(e) => setNext(e.target.value)} />
        </label>
        <p id="password-hint" className="quiet">{T.password.hint(PASSWORD_MIN)}</p>
        <label>
          {T.password.again}
          <input type="password" autoComplete="new-password" required value={again}
                 onChange={(e) => setAgain(e.target.value)} />
        </label>
        <button type="submit" className="button" disabled={busy || !current || !next || !again}>{T.password.submit}</button>
        {!forced && <Link to={target} className="gate-back">{T.password.back}</Link>}
      </form>
    </main>
  );
}
