export const fmtMiles = (mi) => `${Math.round(mi).toLocaleString('en-US')} mi`;

export function fmtDuration(seconds) {
  const mins = Math.round(seconds / 60);
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  if (!h) return `${m} min`;
  return m ? `${h} h ${m} min` : `${h} h`;
}

/**
 * Show a UTC instant as wall-clock time at a place, given that place's UTC offset.
 * Shifting the date and formatting in UTC avoids needing a time zone database in the browser.
 */
export function fmtLocal(iso, offsetS = 0, tz = '', { day = true } = {}) {
  const shifted = new Date(Date.parse(iso) + offsetS * 1000);
  const text = shifted.toLocaleString('en-US', {
    timeZone: 'UTC',
    weekday: day ? 'short' : undefined,
    hour: 'numeric',
    minute: '2-digit',
  });
  return tz ? `${text} ${tz}` : text;
}

/** Browser-local time, used for the forecast slider. */
export function fmtBrowser(ms) {
  return new Date(ms).toLocaleString('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit' });
}

const pad = (n) => String(n).padStart(2, '0');

/** Value for <input type="datetime-local">. */
export function toLocalInput(date) {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function defaultDeparture() {
  const d = new Date(Date.now() + 30 * 60 * 1000);
  d.setMinutes(Math.ceil(d.getMinutes() / 15) * 15, 0, 0);
  return toLocalInput(d);
}

export const fmtLbs = (n) => `${Number(n).toLocaleString('en-US')} lb`;
