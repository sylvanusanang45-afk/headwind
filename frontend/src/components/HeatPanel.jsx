import { useEffect, useMemo } from 'react';
import { LEVELS } from '../lib/risk';
import { fmtBrowser } from '../lib/format';

const STEP_MS = 450;

export default function HeatPanel({ result, route, hour, setHour, playing, setPlaying, showHeat, setShowHeat }) {
  const { heat } = result;
  const maxHour = heat.hours - 1;
  const baseMs = Date.parse(heat.base);

  useEffect(() => {
    if (!playing || !showHeat) return undefined;
    const id = setInterval(() => setHour((h) => (h >= maxHour ? 0 : h + 1)), STEP_MS);
    return () => clearInterval(id);
  }, [playing, showHeat, maxHour, setHour]);

  // Worst risk anywhere in the corridor, per hour: shows when the weather turns.
  const worstByHour = useMemo(() => {
    const worst = new Array(heat.hours).fill(0);
    for (const p of heat.points) {
      for (let h = 0; h < heat.hours; h++) {
        const lvl = p.s.charCodeAt(h) - 48;
        if (lvl > worst[h]) worst[h] = lvl;
      }
    }
    return worst;
  }, [heat]);

  const tripHours = Math.max(0, (Date.parse(route.eta) - baseMs) / 3600000);
  const tripPct = Math.min(100, (tripHours / maxHour) * 100);
  const peak = worstByHour[hour];

  return (
    <section className="heatpanel" aria-label="Forecast heatmap controls">
      <div className="heathead">
        <button
          type="button"
          className="play"
          onClick={() => setPlaying(!playing)}
          disabled={!showHeat}
          aria-label={playing ? 'Pause forecast animation' : 'Play forecast animation'}
        >
          {playing ? (
            <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M3 2h3v10H3zM8 2h3v10H8z" fill="currentColor" /></svg>
          ) : (
            <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M3 1.5v11l9-5.5z" fill="currentColor" /></svg>
          )}
        </button>
        <div className="heattime" aria-live="off">
          <b>{fmtBrowser(baseMs + hour * 3600000)}</b>
          <span>
            {hour === 0 ? 'at departure' : `${hour} h after departure`}
            {showHeat && peak > 0 && (
              <>
                {', worst in corridor: '}
                <em style={{ color: LEVELS[peak].color }}>{LEVELS[peak].label}</em>
              </>
            )}
          </span>
        </div>
        <label className="toggle">
          <input type="checkbox" checked={showHeat} onChange={(e) => { setShowHeat(e.target.checked); if (!e.target.checked) setPlaying(false); }} />
          Heatmap
        </label>
      </div>

      <div className={showHeat ? 'heattrack' : 'heattrack off'}>
        <div className="heatbars" aria-hidden="true">
          {worstByHour.map((lvl, h) => (
            <i key={h} style={{ background: LEVELS[lvl].color, opacity: lvl === 0 ? 0.35 : 0.9 }} />
          ))}
        </div>
        <div className="tripwin" style={{ width: `${tripPct}%` }} aria-hidden="true" />
        <input
          type="range"
          min="0"
          max={maxHour}
          step="1"
          value={hour}
          disabled={!showHeat}
          onChange={(e) => {
            setPlaying(false);
            setHour(Number(e.target.value));
          }}
          aria-label="Forecast hour after departure"
          aria-valuetext={`${hour} hours after departure, ${fmtBrowser(baseMs + hour * 3600000)}`}
        />
      </div>
      <div className="heatscale" aria-hidden="true">
        <span>Departure</span>
        <span>+12 h</span>
        <span>+24 h</span>
        <span>+36 h</span>
        <span>+48 h</span>
      </div>
      <p className="heatnote">
        The outlined span is your trip on {route.label}. The truck marker shows where it is at the selected hour; the heatmap shows
        conditions across all three corridors at that same hour, in your browser's time zone.
      </p>
    </section>
  );
}
