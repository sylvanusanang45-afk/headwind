import { LEVELS } from '../lib/risk';

/** Stacked bar of how many miles fall in each risk level. */
export default function MileBar({ miles, total, legend = false }) {
  const sum = total || LEVELS.reduce((s, l) => s + (miles[l.key] ?? 0), 0) || 1;
  return (
    <>
      <span
        className="milebar"
        role="img"
        aria-label={LEVELS.map((l) => `${l.label} ${Math.round(miles[l.key] ?? 0)} miles`).join(', ')}
      >
        {LEVELS.map((l) =>
          (miles[l.key] ?? 0) > 0 ? (
            <span key={l.key} style={{ width: `${((miles[l.key] ?? 0) / sum) * 100}%`, background: l.color }} />
          ) : null,
        )}
      </span>
      {legend && (
        <ul className="milelegend">
          {LEVELS.map((l) => (
            <li key={l.key} className={(miles[l.key] ?? 0) < 0.5 ? 'zero' : ''}>
              <i style={{ background: l.color }} />
              {l.label} <b>{Math.round(miles[l.key] ?? 0).toLocaleString('en-US')}</b> mi
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
