import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1';

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 45000,
  headers: { 'Content-Type': 'application/json' },
});

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('novacart_access_token');
  if (token) config.headers.Authorization = `Bearer ${token}`;
  const sessionKey = localStorage.getItem('novacart_session_key');
  if (sessionKey) config.headers['X-Session-Key'] = sessionKey;
  return config;
});

let isRefreshing = false;
let failedQueue = [];

const flushQueue = (error, token = null) => {
  failedQueue.forEach(({ resolve, reject }) => (error ? reject(error) : resolve(token)));
  failedQueue = [];
};

apiClient.interceptors.response.use(
  (response) => {
    if (response.headers['x-session-key']) {
      localStorage.setItem('novacart_session_key', response.headers['x-session-key']);
    }
    return response;
  },
  async (error) => {
    const req = error.config;
    const isTransient = !error.response || [502, 503, 504].includes(error.response.status);

    // Retry GET requests once on cold-start network blip
    if (req?.method?.toLowerCase() === 'get' && isTransient && !req._coldStartRetry) {
      req._coldStartRetry = true;
      await new Promise((r) => setTimeout(r, 2000));
      return apiClient(req);
    }

    if (!error.response) {
      const netErr = new Error('Unable to reach the store server. Please try again in a moment.');
      netErr.isNetworkError = true;
      return Promise.reject(netErr);
    }

    // Refresh expired JWT once on 401
    if (error.response.status === 401 && !req._retry && !req.url?.includes('/auth/login/')) {
      if (isRefreshing) {
        return new Promise((resolve, reject) => failedQueue.push({ resolve, reject })).then((token) => {
          req.headers.Authorization = `Bearer ${token}`;
          return apiClient(req);
        });
      }

      req._retry = true;
      isRefreshing = true;
      const refresh = localStorage.getItem('novacart_refresh_token');
      if (!refresh) {
        isRefreshing = false;
        return Promise.reject(error);
      }

      try {
        const { data } = await axios.post(`${API_BASE_URL}/auth/refresh/`, { refresh });
        localStorage.setItem('novacart_access_token', data.access);
        apiClient.defaults.headers.common.Authorization = `Bearer ${data.access}`;
        flushQueue(null, data.access);
        req.headers.Authorization = `Bearer ${data.access}`;
        return apiClient(req);
      } catch (refreshErr) {
        flushQueue(refreshErr);
        localStorage.removeItem('novacart_access_token');
        localStorage.removeItem('novacart_refresh_token');
        localStorage.removeItem('novacart_user');
        window.dispatchEvent(new Event('novacart_auth_logout'));
        return Promise.reject(refreshErr);
      } finally {
        isRefreshing = false;
      }
    }

    return Promise.reject(error);
  }
);

export default apiClient;
