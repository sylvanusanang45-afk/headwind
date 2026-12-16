const BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '');

export class ApiError extends Error {}

function messageFrom(data) {
  if (!data) return null;
  if (typeof data.detail === 'string') return data.detail;
  if (typeof data === 'object') {
    return Object.entries(data)
      .map(([field, v]) => `${field}: ${Array.isArray(v) ? v.join(' ') : JSON.stringify(v)}`)
      .join(' ');
  }
  return null;
}

async function request(path, options = {}) {
  let res;
  try {
    res = await fetch(BASE + path, options);
  } catch (err) {
    if (err.name === 'AbortError') throw err;
    throw new ApiError('Could not reach the server. Check that the backend is running.');
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(messageFrom(data) || `The server returned an error (${res.status}).`);
  return data;
}

export const searchPlaces = (q, signal) =>
  request(`/api/geocode/?q=${encodeURIComponent(q)}`, { signal });

export const analyzeTrip = (payload, signal) =>
  request('/api/analyze/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  });
