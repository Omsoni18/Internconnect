import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, lastSessionUser, refreshSession, setAccessToken, setAuthLostHandler } from "./api";
import type { Me } from "./types";

interface AuthState {
  user: Me | null;
  ready: boolean;
  /** Store the result of any login endpoint ({access, user}). */
  acceptLogin: (data: { access: string; user: Me }) => void;
  logout: () => Promise<void>;
  reloadUser: () => Promise<Me | null>;
  setUser: (u: Me | null) => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);

  // Restore the session from the httpOnly refresh cookie on first load.
  useEffect(() => {
    setAuthLostHandler(() => setUser(null));
    refreshSession().then((ok) => {
      if (ok && lastSessionUser) setUser(lastSessionUser);
      setReady(true);
    });
  }, []);

  const acceptLogin = useCallback((data: { access: string; user: Me }) => {
    setAccessToken(data.access);
    setUser(data.user);
  }, []);

  const logout = useCallback(async () => {
    try {
      await api("/auth/logout/", { method: "POST" });
    } finally {
      setAccessToken(null);
      setUser(null);
    }
  }, []);

  const reloadUser = useCallback(async () => {
    try {
      const me = await api<Me>("/me/");
      setUser(me);
      return me;
    } catch {
      return null;
    }
  }, []);

  const value = useMemo(
    () => ({ user, ready, acceptLogin, logout, reloadUser, setUser }),
    [user, ready, acceptLogin, logout, reloadUser],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}

export function homeFor(user: Me | null): string {
  if (!user) return "/login";
  if (user.is_admin) return "/staff";
  if (!user.role) return "/onboarding";
  return user.role === "company" ? "/company/dashboard" : "/student/dashboard";
}
