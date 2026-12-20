const BASE = (import.meta.env.VITE_API_URL || "/api").replace(
  /\/$/,
  ""
);

const TOKEN_KEY = "cwprs_token";
const USER_KEY = "cwprs_user";

export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (token) => localStorage.setItem(TOKEN_KEY, token);
export const clearSession = () => {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
};

async function request(path, { method = "GET", body, auth = true, blob = false } = {}) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";

  const token = getToken();
  if (auth && token) headers.Authorization = `Bearer ${token}`;

  let res;
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("Cannot reach the server. Is the backend running?");
  }

  if (res.status === 401 && auth) {
    if (token) {
      clearSession();
      throw new Error("Session expired. Please log in again.");
    }
  }

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") message = data.detail;
      else if (Array.isArray(data.detail))
        message = data.detail.map((d) => d.msg).join(", ");
    } catch {
      /* ignore */
    }
    throw new Error(message);
  }

  if (res.status === 204) return undefined;

  return blob ? res.blob() : res.json();
}

export const apiGet = (path) => request(path);
export const apiPut = (path, body) => request(path, { method: "PUT", body });
export const apiPatch = (path, body) => request(path, { method: "PATCH", body });
export const apiDelete = (path) => request(path, { method: "DELETE" });
export const apiPost = (path, body, auth = true) =>
  request(path, { method: "POST", body, auth });
export const apiBlob = (path) => request(path, { blob: true });

export async function apiUpload(path, formData) {
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  let res;
  try {
    res = await fetch(`${BASE}${path}`, { method: "POST", headers, body: formData });
  } catch {
    throw new Error("Cannot reach the server. Is the backend running?");
  }

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") message = data.detail;
      else if (Array.isArray(data.detail)) message = data.detail.map((item) => item.msg).join(", ");
    } catch { /* response did not contain JSON */ }
    if (res.status === 401 && !token) message = "Sign in to save snapshots to history.";
    throw new Error(message);
  }
  return res.json();
}
