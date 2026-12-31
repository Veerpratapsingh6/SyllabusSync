import axios from 'axios';

const baseURL = import.meta.env.VITE_API_BASE_URL || '/api/v1';

// Strictly in-memory token store (never localStorage or sessionStorage).
let accessToken = null;
let csrfToken = null;
let refreshPromise = null;
let onSessionExpired = null;
let sessionExpiredNotified = false;

export function setAuthTokens({ access, csrf }) {
  accessToken = access ?? null;
  if (access) {
    sessionExpiredNotified = false;
  }
  if (csrf !== undefined) {
    csrfToken = csrf ?? null;
  }
}

export function getAccessToken() {
  return accessToken;
}

export function getCsrfToken() {
  return csrfToken;
}

export function clearAuthTokens() {
  accessToken = null;
  csrfToken = null;
}

export function registerSessionExpiredHandler(handler) {
  onSessionExpired = handler;
}

export const apiClient = axios.create({
  baseURL,
  withCredentials: true,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
});

const rawAuthClient = axios.create({
  baseURL,
  withCredentials: true,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
});

function normalizeError(error) {
  const apiError = error.response?.data?.error;
  if (apiError) {
    return Object.assign(new Error(apiError.message || 'Request failed'), {
      code: apiError.code,
      status: error.response?.status,
      requestId: apiError.request_id,
      details: apiError.details,
    });
  }
  return error;
}

export async function performSilentRefresh() {
  if (refreshPromise) return refreshPromise;

  refreshPromise = (async () => {
    try {
      let currentCsrf = csrfToken;
      if (!currentCsrf) {
        const csrfRes = await rawAuthClient.get('/auth/csrf');
        currentCsrf = csrfRes.data?.csrf_token ?? null;
        if (!currentCsrf) {
          clearAuthTokens();
          return null;
        }
        csrfToken = currentCsrf;
      }

      const res = await rawAuthClient.post(
        '/auth/refresh',
        {},
        { headers: { 'X-CSRF-Token': currentCsrf } }
      );
      setAuthTokens({
        access: res.data.access_token,
        csrf: res.data.csrf_token,
      });
      return res.data;
    } catch {
      clearAuthTokens();
      return null;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

apiClient.interceptors.request.use((config) => {
  if (accessToken && !config.headers.Authorization) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }
  if (csrfToken && config.requiresCsrf) {
    config.headers['X-CSRF-Token'] = csrfToken;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    const status = error.response?.status;
    const url = originalRequest?.url || '';
    const isAuthAttempt =
      url.includes('/auth/login') ||
      url.includes('/auth/register') ||
      url.includes('/auth/refresh') ||
      url.includes('/auth/csrf');

    if (status === 401 && !originalRequest?._retry && !isAuthAttempt) {
      originalRequest._retry = true;
      const refreshed = await performSilentRefresh();
      if (refreshed?.access_token) {
        originalRequest.headers.Authorization = `Bearer ${refreshed.access_token}`;
        return apiClient(originalRequest);
      }
      if (onSessionExpired && !sessionExpiredNotified) {
        sessionExpiredNotified = true;
        onSessionExpired();
      }
    }
    return Promise.reject(normalizeError(error));
  }
);
