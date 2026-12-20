/**
 * Centralized REST API client for Smart AI Assistant.
 * Uses Vite's /api proxy in development or VITE_API_BASE_URL in production.
 */

const API_BASE = import.meta.env.VITE_API_BASE_URL || "";
const TOKEN_KEY = "smart_ai_token";

let onUnauthorizedCallback = null;

export function setUnauthorizedHandler(fn) {
  onUnauthorizedCallback = fn;
}

export function getStoredToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token) {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

export function getApiBase() {
  return API_BASE;
}

async function request(path, options = {}) {
  const token = getStoredToken();
  const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
  const headers = {
    ...(!isFormData ? { "Content-Type": "application/json" } : {}),
    ...(options.headers || {}),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (response.status === 401 && !options.skipAuthRedirect) {
    setStoredToken(null);
    if (onUnauthorizedCallback) {
      onUnauthorizedCallback();
    }
  }

  let data = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await response.json();
  } else {
    const text = await response.text();
    data = text ? { detail: text } : null;
  }

  if (!response.ok) {
    const message =
      (Array.isArray(data?.detail)
        ? data.detail.map((d) => d.msg || JSON.stringify(d)).join("; ")
        : data?.detail) || `Request failed (${response.status})`;
    const error = new Error(message);
    error.status = response.status;
    error.data = data;
    throw error;
  }

  return data;
}

export const authApi = {
  guest: (guestId) =>
    request("/api/auth/guest", {
      method: "POST",
      body: JSON.stringify({ guest_id: guestId }),
    }),
  register: (payload) =>
    request("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
      skipAuthRedirect: true,
    }),
  login: (payload) =>
    request("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
      skipAuthRedirect: true,
    }),
  logout: () => request("/api/auth/logout", { method: "POST" }),
  me: () => request("/api/auth/me"),
  updateProfile: (payload) =>
    request("/api/auth/profile", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
};

export const tasksApi = {
  list: (params = {}) => {
    const qs = new URLSearchParams();
    if (params.status && params.status !== "all") qs.set("status", params.status);
    if (params.priority && params.priority !== "all") qs.set("priority", params.priority);
    if (params.search) qs.set("search", params.search);
    if (params.sort_by) qs.set("sort_by", params.sort_by);
    if (params.sort_dir) qs.set("sort_dir", params.sort_dir);
    const query = qs.toString();
    return request(`/api/tasks${query ? `?${query}` : ""}`);
  },
  create: (payload) =>
    request("/api/tasks", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  update: (id, payload) =>
    request(`/api/tasks/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  complete: (id) => request(`/api/tasks/${id}/complete`, { method: "POST" }),
  remove: (id) => request(`/api/tasks/${id}`, { method: "DELETE" }),
};

export const remindersApi = {
  list: (status = "all") => {
    const qs = status && status !== "all" ? `?status=${encodeURIComponent(status)}` : "";
    return request(`/api/reminders${qs}`);
  },
  create: (payload) =>
    request("/api/reminders", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  update: (id, payload) =>
    request(`/api/reminders/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deliver: (id) => request(`/api/reminders/${id}/deliver`, { method: "POST" }),
  snooze: (id, minutes = 10) =>
    request(`/api/reminders/${id}/snooze?minutes=${minutes}`, { method: "POST" }),
  complete: (id) => request(`/api/reminders/${id}/complete`, { method: "POST" }),
  remove: (id) => request(`/api/reminders/${id}`, { method: "DELETE" }),
  getAlerts: () => request("/api/reminders/alerts"),
  ackAlert: (id) => request(`/api/reminders/alerts/${id}/ack`, { method: "POST" }),
};

export const calendarApi = {
  getMonth: (year, month, tzOffsetMinutes, timezoneName) =>
    request(
      `/api/calendar/month?year=${year}&month=${month}&tz_offset_minutes=${tzOffsetMinutes}&timezone_name=${encodeURIComponent(timezoneName)}`
    ),
  getDay: (dateStr, tzOffsetMinutes, timezoneName) =>
    request(
      `/api/calendar/day?date=${encodeURIComponent(dateStr)}&tz_offset_minutes=${tzOffsetMinutes}&timezone_name=${encodeURIComponent(timezoneName)}`
    ),
  planDay: (dateStr, tzOffsetMinutes, timezoneName) =>
    request("/api/calendar/plan-day", {
      method: "POST",
      body: JSON.stringify({
        date: dateStr,
        timezone_offset_minutes: tzOffsetMinutes,
        timezone_name: timezoneName,
      }),
    }),
};

export const aiApi = {
  status: () => request("/api/ai/status"),
  configure: (payload) =>
    request("/api/ai/configure", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listConversations: () => request("/api/ai/conversations"),
  createConversation: () =>
    request("/api/ai/conversations", { method: "POST" }),
  getConversation: (id) => request(`/api/ai/conversations/${id}`),
  clearConversation: (id) =>
    request(`/api/ai/conversations/${id}/clear`, { method: "POST" }),
  deleteConversation: (id) =>
    request(`/api/ai/conversations/${id}`, { method: "DELETE" }),
  chat: (payload) =>
    request("/api/ai/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  transcribe: (audio) => {
    const formData = new FormData();
    const extension = audio.type.includes("ogg")
      ? "ogg"
      : audio.type.includes("mp4")
        ? "m4a"
        : "webm";
    formData.append("file", audio, `voice-command.${extension}`);
    return request("/api/ai/transcribe", {
      method: "POST",
      body: formData,
    });
  },
};

export const analyticsApi = {
  overview: (tzOffsetMinutes) =>
    request(`/api/analytics/overview?tz_offset_minutes=${tzOffsetMinutes}`),
};
