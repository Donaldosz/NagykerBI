// Who is logged in. The session itself is the HttpOnly cookie, which the page never sees; this only
// keeps the user the API last confirmed, and notices when the API says the session is gone.
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { apiMe, apiPost, onSessionProblem, type ApiError } from "./api/client";
import type { UserOut } from "./api/types";

type Status = "checking" | "anonymous" | "ready";
type Ended = "expired" | "logout" | null;   // why the last session ended (the login page says so)

interface AuthState {
  status: Status;
  user: UserOut | null;
  ended: Ended;
  login: (username: string, password: string) => Promise<UserOut>;
  logout: () => Promise<void>;
  changePassword: (current: string, next: string) => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>("checking");
  const [user, setUser] = useState<UserOut | null>(null);
  const [ended, setEnded] = useState<Ended>(null);

  useEffect(() => {
    apiMe<UserOut>()
      .then((me) => { setUser(me); setStatus("ready"); })
      .catch(() => { setUser(null); setStatus("anonymous"); });
  }, []);

  useEffect(() => {
    onSessionProblem((error: ApiError) => {
      if (error.code === "password_change_required") {
        setUser((current) => (current ? { ...current, must_change_password: true } : current));
        return;
      }
      setUser(null);
      setStatus("anonymous");
      setEnded("expired");
    });
    return () => onSessionProblem(null);
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const me = await apiPost<UserOut>("/auth/login", { username, password }, true);
    setUser(me);
    setStatus("ready");
    setEnded(null);
    return me;
  }, []);

  const logout = useCallback(async () => {
    try {
      await apiPost<void>("/auth/logout", undefined, true);
    } finally {
      setUser(null);
      setStatus("anonymous");
      setEnded("logout");
    }
  }, []);

  const changePassword = useCallback(async (current: string, next: string) => {
    await apiPost<void>("/auth/password", { current_password: current, new_password: next }, true);
    setUser(await apiMe<UserOut>());
  }, []);

  const value = useMemo(() => ({ status, user, ended, login, logout, changePassword }),
    [status, user, ended, login, logout, changePassword]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const state = useContext(AuthContext);
  if (!state) throw new Error("useAuth outside AuthProvider");
  return state;
}

/** Where to go after login: only a path on this site ("/vevo/1"), never "//other.site" or a URL. */
export function safeReturnPath(value: unknown): string {
  return typeof value === "string" && /^\/(?![/\\])/.test(value) ? value : "/";
}
