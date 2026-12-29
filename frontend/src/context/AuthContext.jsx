import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { authApi } from '../api/authApi.js';
import {
  clearAuthTokens,
  performSilentRefresh,
  registerSessionExpiredHandler,
  setAuthTokens,
} from '../api/client.js';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [initializing, setInitializing] = useState(true);

  const clearSession = useCallback(() => {
    clearAuthTokens();
    setUser(null);
  }, []);

  useEffect(() => {
    registerSessionExpiredHandler(clearSession);
    let mounted = true;
    (async () => {
      const refreshed = await performSilentRefresh();
      if (mounted && refreshed?.user) {
        setUser(refreshed.user);
      }
      if (mounted) {
        setInitializing(false);
      }
    })();
    return () => {
      mounted = false;
    };
  }, [clearSession]);

  const register = useCallback(async (payload) => {
    const data = await authApi.register(payload);
    setAuthTokens({ access: data.access_token, csrf: data.csrf_token });
    setUser(data.user);
    return data.user;
  }, []);

  const login = useCallback(async (payload) => {
    const data = await authApi.login(payload);
    setAuthTokens({ access: data.access_token, csrf: data.csrf_token });
    setUser(data.user);
    return data.user;
  }, []);

  const logout = useCallback(async () => {
    try {
      await authApi.logout();
    } catch {
      // Clear local session regardless of server response
    } finally {
      clearSession();
    }
  }, [clearSession]);

  const logoutAll = useCallback(async () => {
    await authApi.logoutAll();
    clearSession();
  }, [clearSession]);

  const refreshUser = useCallback(async () => {
    const me = await authApi.getMe();
    setUser(me);
    return me;
  }, []);

  const value = {
    user,
    initializing,
    isAuthenticated: Boolean(user),
    isAdmin: user?.role === 'admin',
    isContributor: user?.role === 'contributor' || user?.role === 'admin',
    register,
    login,
    logout,
    logoutAll,
    refreshUser,
    clearSession,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
