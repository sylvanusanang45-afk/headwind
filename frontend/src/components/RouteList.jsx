import MileBar from './MileBar';
import { fmtDuration, fmtLocal, fmtMiles } from '../lib/format';
import { LEVELS, worstLevel } from '../lib/risk';

export default function RouteList({ routes, recommendedId, selectedId, onSelect }) {
  const fastestId = routes.find((r) => r.tags.includes('fastest'))?.id;
  return (
    <ol className="routes">
      {routes.map((r) => {
        const total = r.drive_s + r.rest_s;
        const worst = worstLevel(r.summary.miles_by_level);
        const selected = r.id === selectedId;
        return (
          <li key={r.id}>
            <button type="button" className={selected ? 'route on' : 'route'} aria-pressed={selected} onClick={() => onSelect(r.id)}>
              <span className="shield" aria-hidden="true">{r.label.slice(-1)}</span>
              <span className="rbody">
                <span className="rtitle">
                  <b>{r.label}</b>
                  <span className="via">via {r.via}</span>
                </span>
                <span className="rstats">
                  <span><b>{fmtDuration(total)}</b>{r.rest_s > 0 && <small> incl. {fmtDuration(r.rest_s)} rest</small>}</span>
                  <span>{fmtMiles(r.distance_mi)}</span>
                  <span>Arrive {fmtLocal(r.eta, r.eta_utc_offset_s, r.eta_tz)}</span>
                </span>
                <MileBar miles={r.summary.miles_by_level} total={r.distance_mi} />
                <span className="rtags">
                  {r.id === recommendedId && <em className="tag rec">Recommended</em>}
                  {r.id === fastestId && <em className="tag">Fastest</em>}
                  {r.tags.includes('shortest') && <em className="tag">Shortest</em>}
                  {r.id !== fastestId && r.delay_vs_fastest_s >= 60 && (
                    <small>+{fmtDuration(r.delay_vs_fastest_s)} vs fastest</small>
                  )}
                  <small className="worst" style={{ color: worst >= 3 ? LEVELS[worst].color : undefined }}>
                    {worst === 0 ? 'Clear along the way' : `Worst: ${LEVELS[worst].label}`}
                  </small>
                </span>
              </span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}
