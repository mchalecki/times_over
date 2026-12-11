import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { api } from '../api/client';
import type { UserProfile } from '../types/api';

interface AuthContextValue {
  loading: boolean;
  googleOauthEnabled: boolean;
  devAuthEnabled: boolean;
  user: UserProfile | null;
  refreshAuth: () => Promise<void>;
  updateDisplayName: (displayName: string) => Promise<UserProfile>;
  logout: () => Promise<void>;
  devLogin: (email: string, displayName?: string) => Promise<UserProfile>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [loading, setLoading] = useState(true);
  const [googleOauthEnabled, setGoogleOauthEnabled] = useState(false);
  const [devAuthEnabled, setDevAuthEnabled] = useState(false);
  const [user, setUser] = useState<UserProfile | null>(null);

  const refreshAuth = useCallback(async () => {
    try {
      const status = await api.getAuthMe();
      setGoogleOauthEnabled(status.googleOauthEnabled);
      setDevAuthEnabled(status.devAuthEnabled);
      setUser(status.user);
    } catch {
      // Auth is strictly optional — never block anonymous gameplay if unavailable
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshAuth();
  }, [refreshAuth]);

  const updateDisplayName = useCallback(async (displayName: string) => {
    const updated = await api.updateProfile(displayName);
    setUser(updated);
    return updated;
  }, []);

  const logout = useCallback(async () => {
    await api.logout();
    setUser(null);
  }, []);

  const devLogin = useCallback(async (email: string, displayName?: string) => {
    const loggedIn = await api.devLogin(email, displayName);
    setUser(loggedIn);
    return loggedIn;
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      loading,
      googleOauthEnabled,
      devAuthEnabled,
      user,
      refreshAuth,
      updateDisplayName,
      logout,
      devLogin,
    }),
    [
      loading,
      googleOauthEnabled,
      devAuthEnabled,
      user,
      refreshAuth,
      updateDisplayName,
      logout,
      devLogin,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return ctx;
}
