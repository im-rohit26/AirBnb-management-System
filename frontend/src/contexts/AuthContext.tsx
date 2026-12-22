import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiRequest, getAccessToken, setAuthTokens } from "@/lib/api";
import { clearQueryCache } from "@/lib/queryCache";
import { consumeBootUser } from "@/lib/routePrefetch";

const USER_CACHE_KEY = "pms_cached_user";

function readCachedUser(): AuthUser | null {
  if (!getAccessToken()) return null;
  try {
    const raw = localStorage.getItem(USER_CACHE_KEY);
    return raw ? (JSON.parse(raw) as AuthUser) : null;
  } catch {
    return null;
  }
}

export function writeCachedUser(user: AuthUser | null) {
  try {
    if (user) {
      localStorage.setItem(USER_CACHE_KEY, JSON.stringify(user));
    } else {
      localStorage.removeItem(USER_CACHE_KEY);
      sessionStorage.removeItem(USER_CACHE_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

export interface Permission {
  module: string;
  can_view: boolean;
  can_create: boolean;
  can_edit: boolean;
  can_delete: boolean;
  can_export: boolean;
}

export interface AuthUser {
  id: string;
  full_name: string;
  email: string;
  phone?: string;
  is_active: boolean;
  is_first_login: boolean;
  role: "super_admin" | "staff_admin" | string;
  role_display_name: string;
  permissions: Permission[];
}

interface AuthContextValue {
  user: AuthUser | null;
  loading: boolean;
  setSessionUser: (user: AuthUser, access: string, refresh: string) => void;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  can: (module: string, action?: "view" | "create" | "edit" | "delete" | "export") => boolean;
  isOwner: boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(() => readCachedUser());
  const [loading, setLoading] = useState<boolean>(() => Boolean(getAccessToken()) && !readCachedUser());

  const refreshUser = useCallback(async () => {
    if (!getAccessToken()) {
      writeCachedUser(null);
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const bootUserPromise = consumeBootUser();
      const me = (bootUserPromise ? await bootUserPromise : null) || (await apiRequest<AuthUser>("/auth/me"));
      writeCachedUser(me);
      setUser(me);
    } catch {
      setAuthTokens(null, null);
      writeCachedUser(null);
      clearQueryCache();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  const setSessionUser = useCallback((u: AuthUser, access: string, refresh: string) => {
    setAuthTokens(access, refresh);
    writeCachedUser(u);
    clearQueryCache();
    setUser(u);
    setLoading(false);
  }, []);

  const logout = useCallback(async () => {
    try {
      await apiRequest("/auth/logout", { method: "POST" });
    } catch {
      // ignore network error on logout
    } finally {
      setAuthTokens(null, null);
      writeCachedUser(null);
      clearQueryCache();
      setUser(null);
    }
  }, []);

  const can = useCallback(
    (module: string, action: "view" | "create" | "edit" | "delete" | "export" = "view") => {
      if (!user) return false;
      if (user.role === "super_admin") return true;
      const perm = user.permissions.find((p) => p.module === module);
      if (!perm) return false;
      return Boolean(perm[`can_${action}`]);
    },
    [user]
  );

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        setSessionUser,
        logout,
        refreshUser,
        can,
        isOwner: user?.role === "super_admin",
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
