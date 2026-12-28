import axios from "axios";

// Default to a relative base so the app works behind nginx with an /api proxy.
// Set VITE_API_URL at build time (e.g. "https://api.example.com") to override.
const API_BASE = (import.meta.env.VITE_API_URL ?? "").trim().replace(/\/+$/, "");

const api = axios.create({
  baseURL: `${API_BASE}/api/v1`,
});

let refreshPromise = null;

function clearSessionAndRedirect(shouldRedirect = true) {
  localStorage.removeItem("token");
  localStorage.removeItem("refresh_token");
  if (shouldRedirect && typeof window !== "undefined" && window.location.pathname !== "/login") {
    window.location.href = "/login";
  }
}

// Attach JWT token to every request
api.interceptors.request.use((config) => {
  const token = localStorage.getItem("token");
  if (token) {
    config.headers = config.headers || {};
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Automatically refresh expired access tokens once on 401; deduplicate concurrent refreshes
api.interceptors.response.use(
  (res) => res,
  async (err) => {
    const status = err.response?.status;
    const originalRequest = err.config || {};
    const requestUrl = originalRequest.url || "";
    const isLoginRequest = requestUrl.includes("/auth/login");
    const isRefreshRequest = requestUrl.includes("/auth/refresh");

    if (status !== 401) {
      return Promise.reject(err);
    }

    if (isLoginRequest) {
      clearSessionAndRedirect(false);
      return Promise.reject(err);
    }

    if (isRefreshRequest || originalRequest._retry) {
      clearSessionAndRedirect(true);
      return Promise.reject(err);
    }

    const storedRefresh = localStorage.getItem("refresh_token");
    if (!storedRefresh) {
      clearSessionAndRedirect();
      return Promise.reject(err);
    }

    originalRequest._retry = true;
    try {
      if (!refreshPromise) {
        refreshPromise = axios
          .post(`${API_BASE}/api/v1/auth/refresh`, {
            refresh_token: storedRefresh,
          })
          .then((res) => {
            const { access_token, refresh_token } = res.data;
            localStorage.setItem("token", access_token);
            if (refresh_token) {
              localStorage.setItem("refresh_token", refresh_token);
            }
            return access_token;
          })
          .finally(() => {
            refreshPromise = null;
          });
      }
      const newAccessToken = await refreshPromise;
      originalRequest.headers = originalRequest.headers || {};
      originalRequest.headers.Authorization = `Bearer ${newAccessToken}`;
      return api.request(originalRequest);
    } catch {
      clearSessionAndRedirect();
      return Promise.reject(err);
    }
  }
);

export default api;
