"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, clearToken, getToken } from "@/lib/api";

type User = { id: string; email: string; full_name: string; onboarding_completed: boolean; oauth_provider?: string | null };
type AuthContextType = {
  user: User | null;
  loading: boolean;
  refreshUser: () => Promise<User | null>;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthContextType | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  async function refreshUser() {
    if (!getToken()) {
      setUser(null);
      setLoading(false);
      return null;
    }
    try {
      const next = await api<User>("/api/v1/auth/me");
      setUser(next);
      setLoading(false);
      return next;
    } catch {
      clearToken();
      setUser(null);
      setLoading(false);
      return null;
    }
  }

  async function logout() {
    try { await api("/api/v1/auth/logout", { method: "POST" }); } catch {}
    clearToken();
    setUser(null);
  }

  useEffect(() => { refreshUser(); }, []);
  return <AuthContext.Provider value={{ user, loading, refreshUser, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
