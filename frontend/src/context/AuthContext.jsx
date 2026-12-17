import { createContext, useContext, useEffect, useState, useCallback } from 'react';
import authApi from '../api/auth';

const AuthContext = createContext(null);

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem('novacart_user') || 'null');
    } catch {
      return null;
    }
  });
  const [accessToken, setAccessToken] = useState(() => localStorage.getItem('novacart_access_token'));
  const [loading, setLoading] = useState(true);

  const saveSession = ({ user: userData, tokens }) => {
    localStorage.setItem('novacart_access_token', tokens.access);
    localStorage.setItem('novacart_refresh_token', tokens.refresh);
    localStorage.setItem('novacart_user', JSON.stringify(userData));
    setUser(userData);
    setAccessToken(tokens.access);
    return userData;
  };

  const logout = useCallback(() => {
    localStorage.removeItem('novacart_access_token');
    localStorage.removeItem('novacart_refresh_token');
    localStorage.removeItem('novacart_user');
    setUser(null);
    setAccessToken(null);
  }, []);

  useEffect(() => {
    window.addEventListener('novacart_auth_logout', logout);
    return () => window.removeEventListener('novacart_auth_logout', logout);
  }, [logout]);

  useEffect(() => {
    let active = true;
    const token = localStorage.getItem('novacart_access_token');
    if (!token) {
      setLoading(false);
      return;
    }
    authApi.getProfile()
      .then((profile) => {
        if (!active) return;
        setUser(profile);
        localStorage.setItem('novacart_user', JSON.stringify(profile));
      })
      .catch((err) => {
        if (err.response?.status === 401) logout();
      })
      .finally(() => active && setLoading(false));
    return () => { active = false; };
  }, [logout]);

  const login = async (email, password) => saveSession(await authApi.login({ email, password }));
  const register = async (payload) => saveSession(await authApi.register(payload));
  const updateProfile = async (payload) => {
    const { user: updated } = await authApi.updateProfile(payload);
    localStorage.setItem('novacart_user', JSON.stringify(updated));
    setUser(updated);
    return updated;
  };

  return (
    <AuthContext.Provider value={{ user, accessToken, isAuthenticated: Boolean(user && accessToken), loading, login, register, logout, updateProfile }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within an AuthProvider');
  return ctx;
};

export default AuthContext;
