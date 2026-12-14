import { createContext, useContext, useEffect, useState, useCallback } from 'react';
import authApi from '../api/auth';

const AuthContext = createContext(null);

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(() => {
    try {
      const stored = localStorage.getItem('novacart_user');
      return stored ? JSON.parse(stored) : null;
    } catch {
      return null;
    }
  });

  const [accessToken, setAccessToken] = useState(() => localStorage.getItem('novacart_access_token'));
  const [loading, setLoading] = useState(true);

  const logout = useCallback(() => {
    localStorage.removeItem('novacart_access_token');
    localStorage.removeItem('novacart_refresh_token');
    localStorage.removeItem('novacart_user');
    setUser(null);
    setAccessToken(null);
  }, []);

  // Listen for forced logout event from axios interceptor
  useEffect(() => {
    const handleForcedLogout = () => logout();
    window.addEventListener('novacart_auth_logout', handleForcedLogout);
    return () => window.removeEventListener('novacart_auth_logout', handleForcedLogout);
  }, [logout]);

  // Verify and refresh profile on mount if token exists
  useEffect(() => {
    let isMounted = true;
    const initAuth = async () => {
      const token = localStorage.getItem('novacart_access_token');
      if (token) {
        try {
          const profileData = await authApi.getProfile();
          if (isMounted) {
            setUser(profileData);
            localStorage.setItem('novacart_user', JSON.stringify(profileData));
          }
        } catch (err) {
          // If token expired or network issue, fallback to stored user or logout if 401
          if (err.response?.status === 401) {
            logout();
          }
        }
      }
      if (isMounted) setLoading(false);
    };

    initAuth();
    return () => {
      isMounted = false;
    };
  }, [logout]);

  const login = async (email, password) => {
    const data = await authApi.login({ email, password });
    const { user: userData, tokens } = data;
    localStorage.setItem('novacart_access_token', tokens.access);
    localStorage.setItem('novacart_refresh_token', tokens.refresh);
    localStorage.setItem('novacart_user', JSON.stringify(userData));
    setUser(userData);
    setAccessToken(tokens.access);
    return userData;
  };

  const register = async (payload) => {
    const data = await authApi.register(payload);
    const { user: userData, tokens } = data;
    localStorage.setItem('novacart_access_token', tokens.access);
    localStorage.setItem('novacart_refresh_token', tokens.refresh);
    localStorage.setItem('novacart_user', JSON.stringify(userData));
    setUser(userData);
    setAccessToken(tokens.access);
    return userData;
  };

  const updateProfile = async (profilePayload) => {
    const data = await authApi.updateProfile(profilePayload);
    const updatedUser = data.user;
    localStorage.setItem('novacart_user', JSON.stringify(updatedUser));
    setUser(updatedUser);
    return updatedUser;
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        accessToken,
        isAuthenticated: !!user && !!accessToken,
        loading,
        login,
        register,
        logout,
        updateProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};

export default AuthContext;
