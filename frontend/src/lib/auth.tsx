import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, token } from "./api";
import type { User } from "./types";

interface AuthCtx {
  user: User | null; loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, fullName: string, acceptTerms: boolean) => Promise<void>;
  logout: () => void; refresh: () => Promise<void>;
}
const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(!!token.get());

  const refresh = useCallback(async () => {
    if (!token.get()) { setUser(null); setLoading(false); return; }
    try { setUser(await api.get<User>("/auth/me")); } catch { token.clear(); setUser(null); } finally { setLoading(false); }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    const onExpired = () => { token.clear(); setUser(null); };
    window.addEventListener("mediscan:expired", onExpired);
    return () => window.removeEventListener("mediscan:expired", onExpired);
  }, []);

  const value = useMemo<AuthCtx>(() => ({
    user, loading, refresh,
    login: async (email, password) => {
      const r = await api.post<{ access_token: string }>("/auth/login", { email, password });
      token.set(r.access_token); await refresh();
    },
    register: async (email, password, fullName, acceptTerms) => {
      const r = await api.post<{ access_token: string }>("/auth/register", { email, password, full_name: fullName || null, accept_terms: acceptTerms });
      token.set(r.access_token); await refresh();
    },
    logout: () => { token.clear(); setUser(null); },
  }), [user, loading, refresh]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthCtx {
  const c = useContext(Ctx);
  if (!c) throw new Error("useAuth hors AuthProvider");
  return c;
}
