import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { configureAuth } from '../api/client';
import { authApi } from '../api/endpoints';
import type { TokenResponse, User } from '../api/types';

interface AuthState {
  user: User | null;
  /** True until the initial silent refresh has finished. */
  initializing: boolean;
  login: (email: string, password: string) => Promise<User>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

/**
 * Holds the access token in memory only (never localStorage). The refresh token lives in an
 * httpOnly cookie set by identity-service, so a page reload restores the session via /refresh.
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const tokenRef = useRef<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [initializing, setInitializing] = useState(true);

  const applyTokens = useCallback((t: TokenResponse) => {
    tokenRef.current = t.access_token;
    setUser(t.user);
  }, []);

  const clearSession = useCallback(() => {
    tokenRef.current = null;
    setUser(null);
    queryClient.clear();
  }, [queryClient]);

  // Refresh tokens rotate on every use and reuse revokes the whole family (FR-ID-04),
  // so concurrent callers (StrictMode double effects, parallel 401s) must share one request.
  const inflight = useRef<Promise<string | null> | null>(null);
  const refresh = useCallback((): Promise<string | null> => {
    if (!inflight.current) {
      inflight.current = authApi
        .refresh()
        .then((t) => {
          applyTokens(t);
          return t.access_token;
        })
        .catch(() => null)
        .finally(() => {
          inflight.current = null;
        });
    }
    return inflight.current;
  }, [applyTokens]);

  useEffect(() => {
    configureAuth({
      getToken: () => tokenRef.current,
      refresh,
      // RequireAuth redirects to /login once the user is cleared.
      onAuthFailure: clearSession,
    });
  }, [refresh, clearSession]);

  useEffect(() => {
    let cancelled = false;
    refresh().finally(() => {
      if (!cancelled) setInitializing(false);
    });
    return () => {
      cancelled = true;
    };
  }, [refresh]);

  const login = useCallback(
    async (email: string, password: string) => {
      const t = await authApi.login(email, password);
      queryClient.clear();
      applyTokens(t);
      return t.user;
    },
    [applyTokens, queryClient],
  );

  const logout = useCallback(async () => {
    try {
      await authApi.logout();
    } catch {
      // The session is cleared locally either way.
    }
    clearSession();
  }, [clearSession]);

  const value = useMemo(() => ({ user, initializing, login, logout }), [user, initializing, login, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>');
  return ctx;
}

/** Convenience: the logged-in user (routes guarantee it exists). */
export function useUser(): User {
  const { user } = useAuth();
  if (!user) throw new Error('No authenticated user');
  return user;
}
