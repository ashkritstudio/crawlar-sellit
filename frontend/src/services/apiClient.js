const TOKEN_STORAGE_KEY = 'sellit_admin_token';
const POLL_INTERVAL_KEY = 'sellit_poll_interval_ms';

export function getApiBaseUrl() {
  const raw = import.meta.env.VITE_API_BASE_URL || '/api';
  return raw.replace(/\/+$/, '');
}

export function getStoredToken() {
  return localStorage.getItem(TOKEN_STORAGE_KEY) || '';
}

export function setStoredToken(token) {
  if (token) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export function getPollIntervalMs() {
  const raw = Number(localStorage.getItem(POLL_INTERVAL_KEY));
  return Number.isFinite(raw) && raw >= 2000 ? raw : 5000;
}

export function setPollIntervalMs(ms) {
  localStorage.setItem(POLL_INTERVAL_KEY, String(ms));
}

let unauthorizedHandler = null;
export function registerUnauthorizedHandler(fn) {
  unauthorizedHandler = fn;
}

export class ApiError extends Error {
  constructor(status, code, message, details = null) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function buildQueryString(params = {}) {
  const searchParams = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null && val !== '') {
      searchParams.set(key, String(val));
    }
  });
  const qs = searchParams.toString();
  return qs ? `?${qs}` : '';
}

export async function apiRequest(path, { method = 'GET', body, params, auth = true } = {}) {
  const url = `${getApiBaseUrl()}${path}${buildQueryString(params)}`;
  const headers = { Accept: 'application/json' };

  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (auth) {
    const token = getStoredToken();
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
  }

  const res = await fetch(url, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (res.status === 401 && auth && unauthorizedHandler) {
    unauthorizedHandler();
  }

  let payload = null;
  try {
    payload = await res.json();
  } catch {
    payload = null;
  }

  if (!res.ok) {
    const errObj = payload?.error || {};
    throw new ApiError(
      res.status,
      errObj.code || 'API_ERROR',
      errObj.message || `Request failed with HTTP ${res.status}`,
      errObj.details || null
    );
  }

  return payload?.data ?? payload;
}

export async function downloadAuthenticatedFile(path, params, fallbackFilename) {
  const url = `${getApiBaseUrl()}${path}${buildQueryString(params)}`;
  const token = getStoredToken();

  const res = await fetch(url, {
    method: 'GET',
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });

  if (res.status === 401 && unauthorizedHandler) {
    unauthorizedHandler();
    throw new ApiError(401, 'UNAUTHORIZED', 'Session expired. Please sign in again.');
  }

  if (!res.ok) {
    let message = `Export failed with HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      message = errJson?.error?.message || message;
    } catch {
      // ignore non-JSON body
    }
    throw new ApiError(res.status, 'EXPORT_FAILED', message);
  }

  const blob = await res.blob();
  const disposition = res.headers.get('content-disposition') || '';
  const match = /filename="?([^"]+)"?/i.exec(disposition);
  const filename = match?.[1] || fallbackFilename;

  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(objectUrl);
  return filename;
}
