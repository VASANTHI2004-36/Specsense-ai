const API_BASE = import.meta.env.VITE_API_BASE || "";

function authHeaders(token) {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function parseResponse(res) {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Request failed (${res.status})`);
  }
  return data;
}

export const api = {
  health: () => fetch(`${API_BASE}/api/health`).then(parseResponse),

  register: (payload) =>
    fetch(`${API_BASE}/api/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }).then(parseResponse),

  login: (payload) =>
    fetch(`${API_BASE}/api/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }).then(parseResponse),

  me: (token) =>
    fetch(`${API_BASE}/api/auth/me`, { headers: authHeaders(token) }).then(parseResponse),

  listDocs: (token) =>
    fetch(`${API_BASE}/api/docs`, { headers: authHeaders(token) }).then(parseResponse),

  uploadDoc: (token, file) => {
    const form = new FormData();
    form.append("file", file);
    return fetch(`${API_BASE}/api/docs/upload`, {
      method: "POST",
      headers: authHeaders(token),
      body: form,
    }).then(parseResponse);
  },

  deleteDoc: (token, docId) =>
    fetch(`${API_BASE}/api/docs/${docId}`, {
      method: "DELETE",
      headers: authHeaders(token),
    }).then(parseResponse),

  listHistory: (token) =>
    fetch(`${API_BASE}/api/history`, { headers: authHeaders(token) }).then(parseResponse),

  query: (token, question, topK = 4, documentIds = null) =>
    fetch(`${API_BASE}/api/query`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders(token) },
      body: JSON.stringify({
        question,
        top_k: topK,
        document_ids: documentIds && documentIds.length > 0 ? documentIds : null,
      }),
    }).then(parseResponse),
};
