import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1';

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 45000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request interceptor: attach JWT access token and guest session key
apiClient.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('novacart_access_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    const sessionKey = localStorage.getItem('novacart_session_key');
    if (sessionKey) {
      config.headers['X-Session-Key'] = sessionKey;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Response interceptor: capture session key and handle 401 token refresh automatically
let isRefreshing = false;
let failedQueue = [];

const processQueue = (error, token = null) => {
  failedQueue.forEach((prom) => {
    if (error) {
      prom.reject(error);
    } else {
      prom.resolve(token);
    }
  });
  failedQueue = [];
};

apiClient.interceptors.response.use(
  (response) => {
    const sessionKeyHeader = response.headers['x-session-key'];
    if (sessionKeyHeader) {
      localStorage.setItem('novacart_session_key', sessionKeyHeader);
    }
    return response;
  },
  async (error) => {
    const originalRequest = error.config;

    // Auto-retry idempotent GET requests once on cold-start network blip or 502/503/504
    const isTransient =
      !error.response || [502, 503, 504].includes(error.response.status);
    if (
      originalRequest &&
      originalRequest.method?.toLowerCase() === 'get' &&
      isTransient &&
      !originalRequest._coldStartRetry
    ) {
      originalRequest._coldStartRetry = true;
      await new Promise((resolve) => setTimeout(resolve, 2000));
      return apiClient(originalRequest);
    }

    // Network error (backend down / connection refused)
    if (!error.response) {
      const networkError = new Error('Unable to reach the store server. Please try again in a moment.');
      networkError.isNetworkError = true;
      return Promise.reject(networkError);
    }

    // If 401 Unauthorized and not already retrying
    if (error.response.status === 401 && !originalRequest._retry && !originalRequest.url?.includes('/auth/login/')) {
      if (isRefreshing) {
        return new Promise((resolve, reject) => {
          failedQueue.push({ resolve, reject });
        })
          .then((token) => {
            originalRequest.headers.Authorization = `Bearer ${token}`;
            return apiClient(originalRequest);
          })
          .catch((err) => Promise.reject(err));
      }

      originalRequest._retry = true;
      isRefreshing = true;

      const refreshToken = localStorage.getItem('novacart_refresh_token');
      if (!refreshToken) {
        isRefreshing = false;
        return Promise.reject(error);
      }

      try {
        const { data } = await axios.post(`${API_BASE_URL}/auth/refresh/`, {
          refresh: refreshToken,
        });

        const newAccessToken = data.access;
        localStorage.setItem('novacart_access_token', newAccessToken);
        apiClient.defaults.headers.common.Authorization = `Bearer ${newAccessToken}`;
        processQueue(null, newAccessToken);

        originalRequest.headers.Authorization = `Bearer ${newAccessToken}`;
        return apiClient(originalRequest);
      } catch (refreshErr) {
        processQueue(refreshErr, null);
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
