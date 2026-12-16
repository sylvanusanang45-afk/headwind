import { useEffect, useRef } from 'react';
import RiskBadge from './RiskBadge';
import { fmtLocal } from '../lib/format';

export default function CheckpointTable({ route, activeCp, onActive }) {
  const rows = useRef([]);

  useEffect(() => {
    if (activeCp != null) rows.current[activeCp]?.scrollIntoView({ block: 'nearest' });
  }, [activeCp]);

  return (
    <div className="cptable" tabIndex={0} aria-label={`Checkpoints for ${route.label}`}>
      <table>
        <thead>
          <tr>
            <th scope="col">Mile</th>
            <th scope="col">ETA (local)</th>
            <th scope="col">Risk</th>
            <th scope="col">Wind</th>
            <th scope="col">Rain</th>
            <th scope="col">Snow</th>
          </tr>
        </thead>
        <tbody>
          {route.checkpoints.map((c, i) => (
            <FragmentRow key={c.i} c={c} i={i} active={activeCp === i} onActive={onActive} rows={rows} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function FragmentRow({ c, i, active, onActive, rows }) {
  return (
    <>
      <tr
        ref={(el) => {
          rows.current[i] = el;
        }}
        className={active ? 'active' : ''}
        onClick={() => onActive(active ? null : i)}
      >
        <td>{c.mile}</td>
        <td>{fmtLocal(c.eta, c.utc_offset_s, c.tz)}</td>
        <td><RiskBadge level={c.level} /></td>
        <td>{c.wind.toFixed(0)} mph{c.gust - c.wind >= 8 && <small> gusts {c.gust.toFixed(0)}</small>}</td>
        <td>{c.rain.toFixed(2)}</td>
        <td>{c.snow.toFixed(2)}</td>
      </tr>
      {active && (
        <tr className="cp-detail">
          <td colSpan={6}>
            <b>{c.condition}</b>, {c.temp}°F.
            {c.reasons.length ? ` ${c.reasons.join('. ')}.` : ' Nothing above Low here.'}
            {c.beyond_forecast && ' This ETA is past the end of the forecast, so the last available hour is shown.'}
          </td>
        </tr>
      )}
    </>
  );
}
