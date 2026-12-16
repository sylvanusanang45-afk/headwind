// Order matches the backend's Risk enum (0..4).
export const LEVELS = [
  { key: 'low', label: 'Low', color: '#3a9d5d' },
  { key: 'moderate', label: 'Moderate', color: '#e2a900' },
  { key: 'high', label: 'High', color: '#ef7d17' },
  { key: 'severe', label: 'Severe', color: '#d03a2f' },
  { key: 'no_travel', label: 'No travel', color: '#1d1b2f' },
];

export const levelColor = (level) => LEVELS[level]?.color ?? '#999';
export const levelLabel = (level) => LEVELS[level]?.label ?? '';

export function hexToRgb(hex) {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/** Worst level that covers at least `minMiles` of the route (ignores sampling slivers). */
export function worstLevel(milesByLevel, minMiles = 1) {
  for (let i = LEVELS.length - 1; i >= 0; i--) {
    if ((milesByLevel[LEVELS[i].key] ?? 0) >= minMiles) return i;
  }
  return 0;
}
